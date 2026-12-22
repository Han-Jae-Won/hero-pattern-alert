"""눌림목 웹앱의 계산 부분: 설정 읽기, KRX 일별 시세 캐시, 종목 차트 데이터(캔들·거래량·OBV·눌림 구간).

눌림목 판정 자체는 기존 stock_db.find_pullback 을 그대로 쓴다 (제어판·명령줄과 같은 결과).
"""
from __future__ import annotations

import datetime as dt
import logging
import pickle
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import yaml

import stock_db
from stock_db import SurgeError, norm_code, pb_cfg, scfg

BASE = stock_db.BASE
CACHE_DIR = BASE / "captures" / "webapp_cache"
KST = dt.timezone(dt.timedelta(hours=9))
FINAL_HOUR = 16          # 이 시각(한국 시간) 뒤에는 그날 시세를 확정된 것으로 보고 캐시

_LOCK = threading.Lock()  # find_pullback 은 한 번에 하나씩 (stock_db.LAST_FILTER 를 같이 씀)
_RESULTS: dict = {}       # 같은 조건 다시 조회 → 10분 동안 바로 돌려줌
RESULT_TTL = 600
_MEM: dict = {}           # KRX 하루치 시세 메모리 캐시: 파일 경로 → (받은 시각, DataFrame, 확정 여부)
MEM_TTL = 300             # 아직 확정 안 된 오늘 시세는 5분만
MEM_MAX = 240             # 날짜·시장 240개 (과거 성적 확인은 두 달 넘게 씀)
PREFETCH_WORKERS = 4      # KRX 시세를 동시에 받을 개수
_CHARTS: dict = {}        # 종목 일봉: (code, count) → (받은 시각, bars, 출처)
CHART_TTL = 300


def load_cfg() -> dict:
    for name in ("config.yaml", "config.example.yaml"):
        p = BASE / name
        if p.exists():
            with open(p, encoding="utf-8") as f:
                return yaml.safe_load(f) or {}
    return {}


def wcfg(cfg: dict | None) -> dict:
    return (cfg or {}).get("webapp") or {}


# ------------------------------------------------------------------ KRX 일별 시세 캐시
def _final(day: str) -> bool:
    """그날 시세가 다 나왔는지 (지난 날짜, 또는 오늘 장 마감 정리 뒤)."""
    now = dt.datetime.now(KST)
    today = now.date().isoformat()
    return day < today or (day == today and now.hour >= FINAL_HOUR)


def is_provisional(last_day: str) -> bool:
    """마지막 시세가 아직 끝나지 않은 오늘 것인지 (장중 = 거래량·종가가 더 바뀜)."""
    return last_day == _today_kst().isoformat() and not _final(last_day)


def frame(day: str, market: str):
    """그날 그 시장 전 종목 시세 (캐시 사용). 휴일이거나 아직 시세가 없으면 None."""
    from pykrx import stock
    df = stock.get_market_ohlcv(day.replace("-", ""), market=market)
    return None if df is None or df.empty or float(df["종가"].sum()) <= 0 else df


def has_prices(day: str, cfg: dict | None) -> bool:
    return any(frame(day, mk) is not None for mk in markets(cfg))


def _cached(fn, kind: str):
    """pykrx 의 전 종목 하루치 함수(fn(YYYYMMDD, market=..)) 를 날짜·시장별 파일 캐시로 감싼다.
    한 번 받은 지난 날짜는 다시 KRX 에 묻지 않아서 조건만 바꿔 다시 조회할 때 빠르다."""
    def wrapper(*args, **kw):
        simple = len(args) == 1 and set(kw) <= {"market"} and re.fullmatch(r"\d{8}", str(args[0]))
        if not simple:
            return fn(*args, **kw)
        ymd = str(args[0])
        day = f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:]}"
        market = str(kw.get("market", "KOSPI")).upper()
        path = CACHE_DIR / f"{kind}_{market}_{ymd}.pkl"
        hit = _MEM.get(path)
        if hit and (hit[2] or time.time() - hit[0] < MEM_TTL):
            return hit[1]
        if path.exists():
            try:
                with open(path, "rb") as f:
                    df = pickle.load(f)
                _remember(path, df, True)
                return df
            except Exception:
                path.unlink(missing_ok=True)
        df = fn(*args, **kw)
        ok = df is not None and not df.empty
        if ok and kind == "ohlcv":
            ok = float(df["종가"].sum()) > 0
        final = _final(day)
        if df is not None:     # 휴일·오늘 장중 자료는 5분만 (KRX 가 잠깐 빈 자료를 줘도 오래 남지 않게)
            _remember(path, df, final and ok)
        if ok and final:
            CACHE_DIR.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            with open(tmp, "wb") as f:
                pickle.dump(df, f)
            tmp.replace(path)
        return df
    wrapper.__wrapped__ = fn
    return wrapper


def _remember(path, df, final: bool):
    if len(_MEM) >= MEM_MAX and path not in _MEM:
        _MEM.pop(min(_MEM, key=lambda k: _MEM[k][0]), None)
    _MEM[path] = (time.time(), df, final)


_KRX_READY: list = []
_KRX_LOCK = threading.Lock()


def ensure_krx(cfg: dict | None) -> bool:
    """처음 KRX 를 쓸 때 한 번만: 로그인 환경변수 + 캐시 설치 (pykrx 는 import 할 때 로그인해서 느림).
    서버가 켜질 때 하지 않아서 화면·차트·연결 확인은 KRX 로그인을 기다리지 않는다."""
    if _KRX_READY:
        return _KRX_READY[0]
    with _KRX_LOCK:
        if not _KRX_READY:
            try:
                _KRX_READY.append(install_cache(cfg))
            except Exception as e:
                logging.warning("KRX 캐시 준비 실패: %s", e)
                return False
    return _KRX_READY[0]


def install_cache(cfg: dict | None = None) -> bool:
    """pykrx.stock 의 일별 전 종목 함수에 캐시를 씌운다 (stock_db 는 그대로). pykrx 가 없으면 False.
    pykrx 는 import 할 때 KRX_ID·KRX_PW 로 로그인하므로 계정을 먼저 환경변수에 넣는다."""
    stock_db.krx_login_env(cfg)
    try:
        from pykrx import stock
    except ImportError:
        return False
    for name, kind in (("get_market_ohlcv", "ohlcv"), ("get_market_fundamental", "fund")):
        fn = getattr(stock, name)
        if not hasattr(fn, "__wrapped__"):
            setattr(stock, name, _cached(fn, kind))
    return True


def clear_cache() -> int:
    n = 0
    if CACHE_DIR.exists():
        for p in CACHE_DIR.glob("*.pkl"):
            p.unlink(missing_ok=True)
            n += 1
    _RESULTS.clear()
    _MEM.clear()
    _CHARTS.clear()
    return n


# ------------------------------------------------------------------ 눌림목 조회
PARAM_KEYS = ("days", "surge_pct", "drop_min", "drop_max", "keep_base", "min_days_after", "max_days_after",
              "vol_mult", "base_days", "vol_dry", "obv_keep", "obv_slope", "obv_slope_days")


def defaults(cfg: dict | None) -> dict:
    p = pb_cfg(cfg)
    return {k: p[k] for k in PARAM_KEYS}


def prefetch(cfg: dict | None, day: str | None, p: dict) -> None:
    """find_pullback 이 하루씩 차례로 받는 KRX 시세(거래일 × 시장)를 미리 동시에 받아 캐시에 넣는다.
    처음 조회 시간이 몇 배 줄어든다. 실패해도 괜찮다 (find_pullback 이 다시 받으며 오류를 알려 줌)."""
    if not ensure_krx(cfg):
        return
    from pykrx import stock
    d = dt.date.fromisoformat(stock_db.norm_day(day))
    if d.weekday() >= 5:
        d = stock_db.prev_weekday(d)
    dates = []
    for _ in range(p["days"] + p["base_days"] + 2):      # 휴일 몇 개 여유
        dates.append(d.strftime("%Y%m%d"))
        d = stock_db.prev_weekday(d)
    jobs = [(ymd, mk) for ymd in dates for mk in markets(cfg)]
    fetch = lambda j: stock.get_market_ohlcv(j[0], market=j[1])  # noqa: E731
    try:
        fetch(jobs[0])         # 첫 요청은 혼자 (로그인 세션을 만들거나 새로 고침)
    except Exception as e:
        logging.warning("시세 미리 받기 실패: %s", e)
        return
    fund = []
    if stock_db.fcfg(cfg).get("deficit"):
        fund = [(dates[0], mk) for mk in markets(cfg)]       # 적자 확인용 기본 지표 (EPS)
    with ThreadPoolExecutor(PREFETCH_WORKERS) as ex:
        futs = [ex.submit(fetch, j) for j in jobs[1:]]
        futs += [ex.submit(lambda j: stock.get_market_fundamental(j[0], market=j[1]), j) for j in fund]
        for f in futs:
            try:
                f.result()
            except Exception as e:
                logging.warning("시세 미리 받기 일부 실패: %s", e)


def _today_kst() -> dt.date:
    return dt.datetime.now(KST).date()


def pullback_score(x: dict) -> dict:
    """눌림목 추천 점수(0~100)와 근거 요약.
    매수 위치·타이밍(30) + 거래량 수급·건조(25) + OBV 유지·기울기(25) + 탄력·경과일(15) = 95점을 100점으로 환산.
    손익비는 매수 위치와 같은 값에서 나와서 (고점·급등 전 종가·현재가) 점수에 따로 넣지 않는다."""
    reasons: list[str] = []
    # 1) 매수 위치·타이밍 (30)
    b = x.get("buy") or {}
    st = b.get("state")
    gap = b.get("gap_b1")
    if st == "zone":
        s_buy = 30
        reasons.append("매수 구간 진입")
    elif st == "wait":
        if gap is not None and gap <= 2.0:
            s_buy = 25
            reasons.append("1차 매수가 임박")
        elif gap is not None and gap <= 5.0:
            s_buy = 20
        elif gap is not None and gap <= 10.0:
            s_buy = 14
        else:
            s_buy = 8
    elif st == "deep":
        s_buy = 12
    elif st == "broken":
        s_buy = 0
    else:
        s_buy = 10

    # 2) 거래량 수급·건조 (25 = 급등배수 12 + 조정건조 13)
    vm = x.get("vol_mult")
    if vm is None:
        s_vm = 6
    elif vm >= 8:
        s_vm = 12
        reasons.append(f"강한 거래량({vm}배)")
    elif vm >= 5:
        s_vm = 10
        reasons.append(f"거래량 {vm}배")
    elif vm >= 3:
        s_vm = 8
    elif vm >= 2:
        s_vm = 5
    else:
        s_vm = 2

    vd = x.get("vol_dry")
    if vd is None:
        s_vd = 6
    elif vd <= 20:
        s_vd = 13
        reasons.append(f"거래량 건조({vd}%)")
    elif vd <= 30:
        s_vd = 11
    elif vd <= 40:
        s_vd = 9
    elif vd <= 55:
        s_vd = 6
    else:
        s_vd = 2

    # 3) OBV 유지·기울기 (25 = 유지율 15 + 기울기 10)
    ok = x.get("obv_keep")
    if ok is None:
        s_ok = 7
    elif ok >= 100:
        s_ok = 15
        reasons.append("OBV 100%↑ 유지")
    elif ok >= 95:
        s_ok = 13
        reasons.append(f"OBV {ok}% 유지")
    elif ok >= 90:
        s_ok = 11
    elif ok >= 80:
        s_ok = 8
    elif ok >= 70:
        s_ok = 5
    else:
        s_ok = 2

    os_ = x.get("obv_slope")
    if os_ is None:
        s_os = 5
    elif os_ >= 5:
        s_os = 10
        reasons.append("OBV 상승 전환")
    elif os_ > 0:
        s_os = 8
    elif os_ == 0:
        s_os = 5
    elif os_ >= -3:
        s_os = 3
    else:
        s_os = 0

    # 4) 탄력·경과일 (15 = 급등률 8 + 경과일 7)
    pct = x.get("pct") or 0
    s_pct = 8 if pct >= 28 else 6 if pct >= 22 else 5 if pct >= 18 else 4 if pct >= 15 else 2

    aft = x.get("after")
    if aft is not None and 2 <= aft <= 4:
        s_aft = 7
    elif aft in (1, 5):
        s_aft = 5
    elif aft is not None and aft <= 7:
        s_aft = 3
    else:
        s_aft = 1

    total = s_buy + s_vm + s_vd + s_ok + s_os + s_pct + s_aft
    return {
        "score": round(total * 100 / 95),
        "reasons": reasons[:3],
        "parts": {"buy": s_buy, "vol": s_vm + s_vd, "obv": s_ok + s_os, "etc": s_pct + s_aft},
    }


def _rank_key(x: dict) -> tuple:
    st_pri = {"zone": 0, "wait": 1, "deep": 2, "broken": 3}.get((x.get("buy") or {}).get("state"), 2)
    return (
        -int(x.get("score") or 0),
        st_pri,
        -(x.get("obv_keep") if x.get("obv_keep") is not None else -1),
        x.get("vol_dry") if x.get("vol_dry") is not None else 999,
        -(x.get("pct") or 0),
    )


def search(cfg: dict | None, day: str | None, over: dict) -> dict:
    over = {k: v for k, v in over.items() if k in PARAM_KEYS and v is not None}
    if "days" in over:
        over["days"] = max(1, min(int(over["days"]), 20))
    day = stock_db.norm_day(day) if day else None
    today_iso = _today_kst().isoformat()
    key = (day or today_iso, tuple(sorted(over.items())))
    hit = _RESULTS.get(key)
    if hit and time.time() - hit[0] < RESULT_TTL and not stale(hit[1]):
        return {**hit[1], "cached": True}
    t0 = time.time()
    p = pb_cfg(cfg)
    p.update(over)
    with _LOCK:
        prefetch(cfg, day, p)
        items = stock_db.find_pullback(cfg, day, **over)
        notes = list(stock_db.LAST_FILTER)
        target = day or today_iso
        provisional = is_provisional(target) and has_prices(target, cfg)
    for x in items:
        x["summary"] = stock_db.vol_text(x)
        if x.get("base"):
            x["buy"] = buy_plan(x["base"], x["high"], x["close"])
        sc = pullback_score(x)
        x["score"] = sc["score"]
        x["reasons"] = [r + " · 장중" if provisional and r.startswith("거래량 건조") else r for r in sc["reasons"]]
        x["score_parts"] = sc["parts"]
    items.sort(key=_rank_key)
    for idx, x in enumerate(items, 1):
        x["rank"] = idx
    params = defaults(cfg)
    params.update(over)
    res = {"day": day or today_iso, "params": params, "items": items, "filter_notes": notes,
           "seconds": round(time.time() - t0, 1), "cached": False, "provisional": provisional}
    remember_result(key, res)
    return res


def stale(res: dict) -> bool:
    """장중에 만든 결과인데 이제 장이 끝났으면 다시 계산해야 함."""
    return bool(res.get("provisional")) and _final(res["day"])


def remember_result(key, res: dict) -> None:
    if len(_RESULTS) >= 100:
        _RESULTS.pop(min(_RESULTS, key=lambda k: _RESULTS[k][0]), None)
    _RESULTS[key] = (time.time(), res)


# ------------------------------------------------------------------ 종목 차트
def _naver_daily(code: str, count: int) -> list[dict]:
    """네이버 증권 차트 자료 (일봉, 수정주가). 키 필요 없음."""
    url = f"https://fchart.stock.naver.com/sise.nhn?symbol={code}&timeframe=day&count={count}&requestType=0"
    xml = stock_db._get(url).decode("euc-kr", "replace")
    out = []
    for d in re.findall(r'<item data="([^"]+)"', xml):
        p = d.split("|")
        if len(p) < 6 or not p[0].isdigit():
            continue
        o, h, lo, c, v = (float(x or 0) for x in p[1:6])
        if c <= 0:
            continue
        out.append(dict(time=f"{p[0][:4]}-{p[0][4:6]}-{p[0][6:8]}", open=o, high=h, low=lo, close=c, volume=v))
    return out


def _krx_daily(code: str, count: int, cfg: dict | None) -> list[dict]:
    """네이버가 안 될 때: KRX(pykrx) 종목별 일봉."""
    if not stock_db.krx_login_env(cfg) or not ensure_krx(cfg):
        raise SurgeError("KRX 계정이 없습니다")
    from pykrx import stock
    end = _today_kst()
    start = end - dt.timedelta(days=int(count * 1.6) + 20)
    df = stock.get_market_ohlcv(start.strftime("%Y%m%d"), end.strftime("%Y%m%d"), code)
    out = []
    for idx, r in df.iterrows():
        if float(r["종가"]) <= 0:
            continue
        out.append(dict(time=idx.strftime("%Y-%m-%d"), open=float(r["시가"]), high=float(r["고가"]),
                        low=float(r["저가"]), close=float(r["종가"]), volume=float(r["거래량"])))
    return out[-count:]


def daily(code: str, count: int, cfg: dict | None, fresh: bool = False) -> tuple[list[dict], str]:
    key = (code, count)
    hit = None if fresh else _CHARTS.get(key)
    if hit and time.time() - hit[0] < CHART_TTL:
        return hit[1], hit[2]
    bars, src = _daily(code, count, cfg)
    if len(_CHARTS) >= 200:
        _CHARTS.clear()
    _CHARTS[key] = (time.time(), bars, src)
    return bars, src


def _daily(code: str, count: int, cfg: dict | None) -> tuple[list[dict], str]:
    errs = []
    for src, fn in (("naver", lambda: _naver_daily(code, count)), ("krx", lambda: _krx_daily(code, count, cfg))):
        try:
            bars = fn()
            if bars:
                return bars, src
            errs.append(f"{src}: 자료 없음")
        except Exception as e:
            errs.append(f"{src}: {e}")
    raise SurgeError("일봉을 못 받았습니다 (" + "; ".join(errs) + ")")


def obv(bars: list[dict]) -> list[float]:
    out = [0.0]
    for k in range(1, len(bars)):
        ch = bars[k]["close"] - bars[k - 1]["close"]
        v = bars[k]["volume"]
        out.append(out[-1] + (v if ch > 0 else -v if ch < 0 else 0))
    return out


def tick(price: float) -> int:
    """한국 주식 호가 단위 (2023년 1월부터, 코스피·코스닥 같음)."""
    for lim, t in ((2000, 1), (5000, 5), (20000, 10), (50000, 50), (200000, 100), (500000, 500)):
        if price < lim:
            return t
    return 1000


def _down(price: float) -> int:
    t = tick(price)
    return int(price // t * t)


BUY1, BUY2 = 0.382, 0.5      # 급등분(급등 전 종가 → 고점)에서 되돌림 비율


def now_rr(close: float, target: float, stop: float) -> dict:
    """지금 값에 샀을 때: 목표가까지 오를 폭 %, 손절가까지 내릴 폭 %, 손익비 (오를 폭 ÷ 내릴 폭).
    손절가 아래거나 목표가 위면 셋 다 None."""
    if not stop < close < target:
        return {"reward_pct": None, "risk_pct": None, "rr": None}
    return {"reward_pct": round((target - close) / close * 100, 1), "risk_pct": round((close - stop) / close * 100, 1),
            "rr": round((target - close) / (close - stop), 2)}


def buy_plan(base: float, high: float, close: float) -> dict | None:
    """추천 매수가: 급등으로 오른 폭(급등 전 종가 → 급등 뒤 고점)의 38.2% 되돌림을 buy1(화면의 1차), 50% 되돌림을 buy2(화면의 3차)로.
    화면의 2차는 그 가운데 값 (common.js buySplit3).
    손절가는 급등 전 종가 (여기를 깨면 급등분을 다 반납 = 눌림목 조건 keep_base 깨짐), 목표가는 급등 뒤 고점."""
    rng = high - base
    if base <= 0 or rng <= 0:
        return None
    b1, b2 = _down(high - rng * BUY1), _down(high - rng * BUY2)
    stop, target = _down(base), int(round(high))
    if close > b1:
        gap = round((close - b1) / close * 100, 1)
        state, text = "wait", f"1차 매수가까지 {gap}% 더 내려오면"
    elif close >= b2:
        gap = 0.0
        state, text = "zone", "지금 매수 구간 (1차~3차 사이)"
    elif close > stop:
        gap = round((close - b1) / close * 100, 1)
        state, text = "deep", "3차 매수가 아래 · 손절가 가까움"
    else:
        gap = round((close - b1) / close * 100, 1)
        state, text = "broken", "손절가(급등 전 종가) 아래 · 눌림목 깨짐"
    # 손익비는 현재가 기준. 매수가·손절가·목표가는 모두 급등 폭의 고정 비율이라, 1차 매수가 기준이면 모든 종목이 1:0.62 로 같음
    return {"buy1": b1, "buy2": b2, "stop": stop, "target": target, "state": state, "text": text,
            "gap_b1": gap, **now_rr(close, target, stop),
            "rule": f"급등분 {round(BUY1 * 100, 1)}%·{round(BUY2 * 100)}% 되돌림, 손절 = 급등 전 종가, 목표 = 고점"}


def ma(bars: list[dict], n: int) -> list[dict]:
    out, s = [], 0.0
    for k, b in enumerate(bars):
        s += b["close"]
        if k >= n:
            s -= bars[k - n]["close"]
        if k >= n - 1:
            out.append({"time": b["time"], "value": round(s / n, 2)})
    return out


def pullback_zone(bars: list[dict], p: dict, surge_day: str | None = None, provisional: bool = False) -> dict | None:
    """차트에 그릴 눌림 정보. surge_day 가 없으면 최근 days 거래일 안의 마지막 급등일을 찾는다."""
    if len(bars) < 2:
        return None
    pct = [None] + [(bars[k]["close"] / bars[k - 1]["close"] - 1) * 100 for k in range(1, len(bars))]
    i = None
    if surge_day:
        i = next((k for k, b in enumerate(bars) if b["time"] == surge_day), None)
    if i is None:
        lo = max(1, len(bars) - p["days"])
        cand = [k for k in range(lo, len(bars)) if pct[k] is not None and pct[k] >= p["surge_pct"]]
        if not cand:
            return None
        i = cand[-1]
    if i == 0:
        return None
    hk = max(range(i, len(bars)), key=lambda k: bars[k]["high"])
    high = bars[hk]["high"]
    close = bars[-1]["close"]
    base = bars[i - 1]["close"]
    prev = [b["volume"] for b in bars[max(0, i - p["base_days"]):i] if b["volume"] > 0]
    sv = bars[i]["volume"]
    aft = [b["volume"] for b in bars[i + 1:]]
    ob = obv(bars[i - 1:])         # 급등 전날 = 0
    gain = max(ob[1:])
    keep = round(ob[-1] / gain * 100) if gain > 0 else None
    z = {"surge_day": bars[i]["time"], "surge_pct": round(pct[i], 2), "base": base,
            "high": high, "high_day": bars[hk]["time"], "close": close,
            "drop": round((high - close) / high * 100, 1) if high else 0,
            "after": len(bars) - 1 - i,
            "zone_top": round(high * (1 - p["drop_min"] / 100)),
            "zone_bottom": round(high * (1 - p["drop_max"] / 100)),
            "vol_mult": round(sv / (sum(prev) / len(prev)), 1) if prev and sv else None,
            "vol_dry": round(sum(aft) / len(aft) / sv * 100) if aft and sv else None,
            "pullback_days": [b["time"] for b in bars[i + 1:]],
            "obv_keep": keep, "buy": buy_plan(base, high, close)}
    z["why"] = pullback_why(z, p, provisional)
    return z


def pullback_why(z: dict, p: dict, provisional: bool = False) -> list[dict]:
    """차트에 보여 줄 매수 근거: ok(충족 여부, None = 기다리는 중), short(한 줄 이름), text(쉬운 설명). 기준은 기본 조건과 같음."""
    b, md = z["buy"], z["surge_day"][5:].replace("-", "/")
    vm, dry, keep = z["vol_mult"], z["vol_dry"], z["obv_keep"]
    out = [{"ok": z["surge_pct"] >= p["surge_pct"], "short": f"급등 {z['surge_pct']:+.0f}%",
            "text": f"{md}에 하루 {z['surge_pct']:+.1f}% 움직였어요."}]
    if vm is not None:
        ok = vm >= (p["vol_mult"] or 3)
        out.append({"ok": ok, "short": f"급등일 거래량 {vm}배",
                    "text": f"급등한 날 거래량이 평소의 {vm}배예요." + (" 큰 매수세가 들어왔다는 뜻이에요." if ok else " 힘이 약한 편이에요.")})
    if dry is not None:
        ok = dry <= (p["vol_dry"] or 0.4) * 100
        if ok and provisional:
            out.append({"ok": None, "short": "조정 거래량 장중 확인",
                        "text": f"내려오는 동안 하루 거래량이 급등일의 {dry}%예요. 오늘 거래량이 아직 다 쌓이지 않아서 장이 끝난 뒤 다시 봐야 해요."})
        else:
            out.append({"ok": ok, "short": "조정 거래량 감소" if ok else "조정 거래량 많음",
                        "text": f"내려오는 동안 하루 거래량이 급등일의 {dry}%예요." + (" 파는 사람이 적다는 뜻이에요." if ok else " 파는 물량이 아직 많아요.")})
    if keep is not None:
        ok = keep >= (p["obv_keep"] or 0.9) * 100
        out.append({"ok": ok, "short": "OBV 유지" if ok else "OBV 감소",
                    "text": f"급등 때 쌓인 OBV의 {keep}%가 남아 있어요." + (" 산 물량이 빠져나가지 않았다는 뜻이에요." if ok else " 산 물량이 일부 빠져나갔어요.")})
    ok = z["close"] > z["base"]
    out.append({"ok": ok, "short": "급등 전 가격 위" if ok else "급등 전 가격 아래",
                "text": f"급등 전 종가({z['base']:,.0f}원)보다 {'위예요. 급등한 만큼을 다 내주지 않았어요.' if ok else '아래예요. 급등한 만큼을 다 내줬어요.'}"})
    if b:
        text = {"zone": f"지금 값이 매수 구간({b['buy2']:,}~{b['buy1']:,}원) 안이에요.",
                "wait": f"매수 구간이 시작되는 {b['buy1']:,}원까지 {b['gap_b1']}% 더 내려오길 기다리는 자리예요.",
                "deep": f"매수 구간({b['buy2']:,}원) 아래로 내려왔어요. {b['stop']:,}원이 손절 자리예요.",
                "broken": f"손절가({b['stop']:,}원) 아래로 내려갔어요."}[b["state"]]
        short = {"zone": "매수 구간 안", "wait": f"매수가까지 {b['gap_b1']}%", "deep": "매수 구간 아래", "broken": "손절가 아래"}[b["state"]]
        out.append({"ok": None if b["state"] == "wait" else b["state"] == "zone", "short": short, "text": text})
    return out


_NAMES: dict[str, str] = {}


def stock_name(code: str, cfg: dict | None) -> str:
    if code in _NAMES:
        return _NAMES[code]
    name = ""
    try:      # 네이버 (빠름, 계정 필요 없음) → KRX
        import json
        name = str(json.loads(stock_db._get(f"https://m.stock.naver.com/api/stock/{code}/basic", timeout=5)
                              ).get("stockName") or "")
    except Exception:
        pass
    if not name:
        try:
            if ensure_krx(cfg):
                from pykrx import stock
                name = str(stock.get_market_ticker_name(code) or "")
        except Exception:
            pass
    if name:
        _NAMES[code] = name
    return name


def chart(code: str, cfg: dict | None, count: int = 120, surge_day: str | None = None,
          over: dict | None = None, name: str | None = None, fresh: bool = False, mode: str = "pb") -> dict:
    """mode="ma5" 면 눌림 구간 대신 5일선 지지 정보(support)와 OBV 신호선을 준다."""
    code = norm_code(code)
    if not re.fullmatch(r"[0-9A-Z]{6}", code):
        raise ValueError(f"종목코드가 이상합니다: {code}")
    count = max(30, min(int(count or 120), 500))
    p = pb_cfg(cfg)
    p.update({k: v for k, v in (over or {}).items() if k in PARAM_KEYS and v is not None})
    bars, src = daily(code, count, cfg, fresh=fresh)
    ob = obv(bars)
    provisional = is_provisional(bars[-1]["time"])
    if mode == "ma5":
        from webapp import ma5
        extra = {"pullback": None, **ma5.chart_extra(bars, provisional)}
    else:
        extra = {"pullback": pullback_zone(bars, p, surge_day, provisional)}
    extra["provisional"] = provisional
    return {"code": code, "name": name or stock_name(code, cfg), "source": src,
            "candles": [{k: b[k] for k in ("time", "open", "high", "low", "close")} for b in bars],
            "volume": [{"time": b["time"], "value": b["volume"],
                        "up": k > 0 and b["close"] >= bars[k - 1]["close"]} for k, b in enumerate(bars)],
            "obv": [{"time": b["time"], "value": ob[k]} for k, b in enumerate(bars)],
            "ma5": ma(bars, 5), "ma20": ma(bars, 20), "ma60": ma(bars, 60), **extra}


def add_fixed(cfg: dict | None, items: list[dict]) -> tuple[int, int]:
    """관심종목(fixed_stocks)에 추가: 알림 프로그램이 매일 보는 종목."""
    db = stock_db.StockDB.from_config(cfg)
    return db.fixed_add([(norm_code(x["code"]), str(x.get("name") or "")) for x in items], memo="웹앱 눌림목")


def markets(cfg: dict | None) -> list[str]:
    return [str(m).upper() for m in (scfg(cfg).get("markets") or ["KOSPI", "KOSDAQ"])]
