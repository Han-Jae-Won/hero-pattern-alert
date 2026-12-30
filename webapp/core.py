"""시세: 설정 읽기, KRX 일별 시세 캐시, 종목 일봉·이름. 고르기(picks/)·알림(alerts.py)·보여주기(chart.py) 가 모두 이것을 쓴다."""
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
from stock_db import SurgeError, norm_code, scfg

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
PICK_MARKETS = ["KOSDAQ"]    # 종목을 고를 시장. 코스피는 뺌 (다시 넣으려면 config stock_db.markets: [KOSPI, KOSDAQ])


def load_cfg() -> dict:
    for name in ("config.yaml", "config.example.yaml"):
        p = BASE / name
        if p.exists():
            with open(p, encoding="utf-8") as f:
                return _with_markets(yaml.safe_load(f) or {})
    return _with_markets({})


def _with_markets(cfg: dict) -> dict:
    """시장을 따로 정하지 않았으면 PICK_MARKETS 로. stock_db 의 조회 함수(PC 프로그램과 같이 씀)도 이 값을 읽는다."""
    return {**cfg, "stock_db": {**scfg(cfg), "markets": scfg(cfg).get("markets") or PICK_MARKETS}}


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
    guard_login()
    return True


LOGIN_WAIT = 600         # KRX 로그인이 거절되면 이 시간(초) 동안 다시 로그인하지 않음
_LOGIN = {"at": 0.0, "why": ""}
_LOGIN_LOCK = threading.Lock()


def guard_login() -> None:
    """pykrx 는 로그인이 거절돼도 시세를 받을 때마다 다시 로그인해서, 조회 한 번에 수십 번 실패한다.
    한 번 거절되면 잠시 다시 로그인하지 않고 이유를 로그에 남긴다.
    오류로 올리면 안 된다: 시세는 로그인 없이도 받아지므로 (2026-12-28 확인) pykrx 가 그대로 이어서 받게 False 를 준다."""
    try:
        from pykrx.website.comm import auth
        login = auth.login_krx
    except (ImportError, AttributeError):
        return
    if hasattr(login, "__wrapped__"):
        return

    def wrapper(login_id, login_pw, session=None):
        import requests
        with _LOGIN_LOCK:
            if _LOGIN["why"] and time.time() - _LOGIN["at"] < LOGIN_WAIT:
                return False
            session, said = session or requests.Session(), {}

            def listen(resp, *a, **k):
                if resp.url.split("?")[0] == auth.LOGIN_URL:
                    try:
                        said.update(resp.json())
                    except ValueError:
                        said["_error_message"] = f"HTTP {resp.status_code}"
            session.hooks["response"].append(listen)
            try:
                ok = login(login_id, login_pw, session)
            except ValueError:                       # 로그인 주소가 JSON 이 아닌 답을 줌
                ok = False
            finally:
                session.hooks["response"].remove(listen)
            if ok:
                _LOGIN.update(at=0.0, why="")
                return True
            text = " ".join(str(said.get(k) or "") for k in ("_error_code", "_error_message")).strip()
            why = f"KRX 로그인이 거절됐습니다{f' ({text})' if text else ''}. data.krx.co.kr 에서 아이디·비밀번호를 확인하세요"
            _LOGIN.update(at=time.time(), why=why)
            logging.warning(why)
            return False
    wrapper.__wrapped__ = login
    auth.login_krx = wrapper

    build = auth.build_krx_session         # 로그인하기 전에 로그인 화면부터 두 번 여는 함수. 쉬는 동안은 이것도 건너뜀

    def session_or_none(*args, **kw):
        if _LOGIN["why"] and time.time() - _LOGIN["at"] < LOGIN_WAIT:
            return None
        return build(*args, **kw)
    auth.build_krx_session = session_or_none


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


# ------------------------------------------------------------------ 시세 미리 받기·조회 결과 보관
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


def now_text() -> str:
    """지금 (한국 시간). 추천한 때로 저장한다."""
    return dt.datetime.now(KST).strftime("%Y-%m-%d %H:%M")


SPARK = 20               # 목록의 작은 그래프에 쓸 종가 수


def add_spark(cfg: dict | None, last_day: str, items: list[dict], days: int) -> None:
    """목록의 작은 그래프: 조회할 때 받아 둔 시세에서 종목마다 최근 종가를 꺼내 붙인다 (새로 받지 않게 days 거래일까지만).
    액면분할처럼 기준가가 바뀐 날 앞은 등락률에 맞춰 고친다 (ma5._series 와 같은 방법)."""
    if not items:
        return
    d, tries, got = dt.date.fromisoformat(last_day), 0, 0
    back: dict[str, list[float]] = {x["code"]: [] for x in items}          # 최신 → 과거
    scale = dict.fromkeys(back, 1.0)
    pct = dict.fromkeys(back, None)
    while got < min(days, SPARK) and tries < days + 15:
        tries += 1
        frames = {mk: frame(d.isoformat(), mk) for mk in {x["market"] for x in items}} if d.weekday() < 5 else {}
        got += any(f is not None for f in frames.values())
        for x in items:
            f, c = frames.get(x["market"]), x["code"]
            if f is None or c not in f.index or float(f.at[c, "종가"]) <= 0:
                continue
            close, line = float(f.at[c, "종가"]), back[c]
            if line and pct[c] is not None and pct[c] > -100:
                want = line[-1] / (1 + pct[c] / 100)             # 다음 날 등락률로 본 이날 종가
                if abs(want / (close * scale[c]) - 1) > 0.02:
                    scale[c] = want / close
            line.append(close * scale[c])
            pct[c] = float(f.at[c, "등락률"])
        d = stock_db.prev_weekday(d)
    for x in items:
        x["spark"] = [round(v) for v in reversed(back[x["code"]])]


def stale(res: dict) -> bool:
    """장중에 만든 결과인데 이제 장이 끝났으면 다시 계산해야 함."""
    return bool(res.get("provisional")) and _final(res["day"])


def remember_result(key, res: dict) -> None:
    if len(_RESULTS) >= 100:
        _RESULTS.pop(min(_RESULTS, key=lambda k: _RESULTS[k][0]), None)
    _RESULTS[key] = (time.time(), res)


# ------------------------------------------------------------------ 네이버 요청
_HTTP: list = []


def http_get(url: str, timeout: float = 15) -> bytes:
    """네이버 자료 받기. 연결을 이어서 다시 쓴다: 종목 수십 개를 한꺼번에 볼 때 요청마다 새로 연결하면 몇 배 느리고 중간에 끊긴다."""
    if not _HTTP:
        import requests
        s = requests.Session()
        s.headers["User-Agent"] = stock_db.UA
        s.mount("https://", requests.adapters.HTTPAdapter(pool_maxsize=16, max_retries=1))
        _HTTP.append(s)
    r = _HTTP[0].get(url, timeout=timeout)
    r.raise_for_status()
    return r.content


# ------------------------------------------------------------------ 종목 일봉
def _naver_daily(code: str, count: int) -> list[dict]:
    """네이버 증권 차트 자료 (일봉, 수정주가). 키 필요 없음."""
    url = f"https://fchart.stock.naver.com/sise.nhn?symbol={code}&timeframe=day&count={count}&requestType=0"
    xml = http_get(url).decode("euc-kr", "replace")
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


def now_rr(close: float, target: float, stop: float) -> dict:
    """지금 값에 샀을 때: 목표가까지 오를 폭 %, 손절가까지 내릴 폭 %, 손익비 (오를 폭 ÷ 내릴 폭).
    손절가 아래거나 목표가 위면 셋 다 None."""
    if not stop < close < target:
        return {"reward_pct": None, "risk_pct": None, "rr": None}
    return {"reward_pct": round((target - close) / close * 100, 1), "risk_pct": round((close - stop) / close * 100, 1),
            "rr": round((target - close) / (close - stop), 2)}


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


def add_fixed(cfg: dict | None, items: list[dict]) -> tuple[int, int]:
    """관심종목(fixed_stocks)에 추가: 알림 프로그램이 매일 보는 종목."""
    db = stock_db.StockDB.from_config(cfg)
    return db.fixed_add([(norm_code(x["code"]), str(x.get("name") or "")) for x in items], memo="웹앱 눌림목")


def markets(cfg: dict | None) -> list[str]:
    """종목을 고를 시장 (찜·일지·차트에는 쓰지 않음)."""
    return [str(m).upper() for m in (scfg(cfg).get("markets") or PICK_MARKETS)]
