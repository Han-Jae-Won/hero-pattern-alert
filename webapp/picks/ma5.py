"""5일선 지지 검색기: 종가가 며칠째 5일 이동평균선을 깨지 않고, 5일선도 같이 올라가는 종목.

급등 전에 5일선을 타고 조용히 오르는 모양을 찾는다 (눌림목은 급등 '뒤' 조정, 이쪽은 급등 '앞' 단계).
조회(전 종목)와 차트(한 종목)가 같은 support_info 로 계산한다.
"""
from __future__ import annotations

import datetime as dt
import time

import netcert
import stock_db
from stock_db import SurgeError, norm_code, scfg
from webapp import core
from webapp.fields import won

BARS = 30                # 전 종목 시세를 받을 거래일 수 (20일선 + 지지일). 조건을 바꿔도 같아서 캐시를 그대로 씀
HOLD_TOL = 0.5           # 종가가 5일선보다 이 % 까지 아래면 지지로 봄 (호가 한두 칸 차이)
TOUCH = 1.5              # 저가가 5일선 위 이 % 안까지 내려오면 '5일선 터치'
ZONE = 1.0               # 현재가가 5일선 위 이 % 안이면 매수 구간
BUY2, STOP = 1.5, 3.0    # 3차 매수가(buy2)·손절가: 5일선 아래 %
TARGET_MIN, TARGET_PCT = 5.0, 10.0   # 20일 고가가 1차보다 5% 넘게 위면 그 값, 아니면 +10%
OBV_SIG = 9              # OBV 신호선 (9일 평균)

PARAMS = {"hold": 5, "rise_days": 3, "gap_max": 5.0, "touch_min": 1, "max_day": 15.0,
          "vol_max": 0.0, "value_min": 10.0, "above_ma20": True, "obv_sig": True}


def defaults(cfg: dict | None) -> dict:
    """기본 조건 (config webapp.ma5 로 하나씩 바꿀 수 있음)."""
    over = core.wcfg(cfg).get("ma5") or {}
    return {k: type(v)(over[k]) if over.get(k) is not None else v for k, v in PARAMS.items()}


def sma(vals: list[float], n: int) -> list[float | None]:
    out, s = [], 0.0
    for k, v in enumerate(vals):
        s += v
        if k >= n:
            s -= vals[k - n]
        out.append(s / n if k >= n - 1 else None)
    return out


def plan(ma5: float, close: float, target_high: float, falling: bool) -> dict:
    """추천 매수가: buy1(1차) = 5일선, buy2(3차) = 5일선 -1.5%, 화면의 2차는 가운데 값, 손절 = 5일선 -3%, 목표 = 최근 20일 고가 (너무 가까우면 +10%)."""
    b1, b2, stop = (core._down(ma5 * (1 - p / 100)) for p in (0, BUY2, STOP))
    target = int(round(target_high))
    if target < b1 * (1 + TARGET_MIN / 100):
        target = core._down(b1 * (1 + TARGET_PCT / 100))
    gap = round((close - b1) / close * 100, 1)
    if close <= stop or (falling and close < b1):
        state, text = "broken", "5일선 이탈 · 지지 깨짐"
    elif close < b2:
        state, text = "deep", "5일선 아래 · 손절가 가까움"
    elif close <= ma5 * (1 + ZONE / 100):
        state, text, gap = "zone", "지금 매수 구간 (5일선 근처)", 0.0
    else:
        state, text = "wait", f"5일선까지 {gap}% 더 내려오면"
    return {"buy1": b1, "buy2": b2, "stop": stop, "target": target, "state": state, "text": text,
            "gap_b1": gap, **core.now_rr(close, target, stop)}


def support_info(bars: list[dict]) -> dict | None:
    """마지막 날 기준 5일선 지지 상태. bars: 과거 → 최신, time·high·low·close·volume."""
    if len(bars) < 20:
        return None
    closes = [b["close"] for b in bars]
    m5, m20 = sma(closes, 5), sma(closes, 20)
    n = len(bars)
    # 지지일: 마지막 날부터 거꾸로, 종가가 5일선 위인 날이 며칠 이어지는지
    hold = 0
    while n - 1 - hold >= 4 and closes[n - 1 - hold] >= m5[n - 1 - hold] * (1 - HOLD_TOL / 100):
        hold += 1
    rise = 0
    while n - 2 - rise >= 4 and m5[n - 1 - rise] > m5[n - 2 - rise]:
        rise += 1
    run = range(n - hold, n)
    touch = [k for k in run if (bars[k]["low"] or closes[k]) <= m5[k] * (1 + TOUCH / 100)]
    ob = core.obv(bars)
    sig = sma(ob, OBV_SIG)
    vol = [b["volume"] for b in bars]
    before = [v for v in vol[-25:-5] if v > 0]
    last5 = vol[-5:]
    ma, close = m5[-1], closes[-1]
    return {"hold": hold, "rise_days": rise, "start_day": bars[n - hold]["time"] if hold else None,
            "touch": len(touch), "touch_days": [bars[k]["time"] for k in touch],
            "ma5": round(ma, 1), "ma20": round(m20[-1], 1), "close": close,
            "gap": round((close / ma - 1) * 100, 1), "above_ma20": close >= m20[-1],
            "max_day": round(max(((closes[k] / closes[k - 1] - 1) * 100 for k in run if k > 0), default=0), 1),
            "gain": round((close / closes[n - hold - 1] - 1) * 100, 1) if 0 < hold < n else 0.0,
            "vol_ratio": round(sum(last5) / 5 / (sum(before) / len(before)) * 100) if before else None,
            "value": round(sum(c * v for c, v in zip(closes[-5:], last5)) / 5 / 1e8, 1),
            "obv_up": ob[-1] >= sig[-1],
            "high": max(b["high"] for b in bars[-20:]),
            "buy": plan(ma, close, max(b["high"] for b in bars[-20:]), rise == 0)}


def why(x: dict, provisional: bool = False) -> list[dict]:
    """차트에 보여 줄 매수 근거: ok(충족 여부, None = 기다리는 중), short(한 줄 이름), text(쉬운 설명)."""
    b, md = x["buy"], (x["start_day"] or "")[5:].replace("-", "/")
    near = b["state"] == "zone"
    if near:
        pos = ("매수가 근처", f"지금 값이 5일선({won(b['buy1'])}) 바로 옆이에요.")
    elif b["state"] == "wait":
        pos = (f"매수가까지 {b['gap_b1']}%", f"지금은 5일선보다 {x['gap']}% 위예요. {won(b['buy1'])} 근처까지 내려오길 기다리는 자리예요.")
    else:
        pos = ("5일선 아래", f"지금 값이 5일선({won(b['buy1'])})보다 아래예요. {won(b['stop'])}까지 내려가면 손절 자리예요.")
    vr = x["vol_ratio"]
    return [
        {"ok": x["hold"] >= PARAMS["hold"], "short": f"5일선 지지 {x['hold']}일",
         "text": f"{md}부터 {x['hold']}거래일 동안 종가가 5일선을 지켰어요." if x["hold"] else "마지막 종가가 5일선 아래예요."},
        {"ok": x["rise_days"] >= PARAMS["rise_days"], "short": "5일선 상승" if x["rise_days"] else "5일선 꺾임",
         "text": f"5일선이 {x['rise_days']}일 연속 올라가고 있어요." if x["rise_days"] else "5일선이 더 올라가지 않고 있어요."},
        {"ok": x["touch"] >= PARAMS["touch_min"], "short": f"5일선 확인 {x['touch']}번",
         "text": f"지지 기간에 값이 5일선 근처까지 내려왔다가 지켜 낸 날이 {x['touch']}번 있어요." if x["touch"]
         else "아직 5일선까지 내려와 지지를 확인한 날이 없어요."},
        {"ok": x["above_ma20"], "short": "20일선 위" if x["above_ma20"] else "20일선 아래",
         "text": f"한 달 평균 값(20일선 {won(x['ma20'])})보다 {'위' if x['above_ma20'] else '아래'}예요."},
        {"ok": x["obv_up"], "short": "OBV 상승" if x["obv_up"] else "OBV 약함",
         "text": "OBV가 신호선 위예요. 최근 오른 날의 거래량이 내린 날보다 많았다는 뜻이에요." if x["obv_up"]
         else "OBV가 신호선 아래예요. 최근 내린 날의 거래량이 더 많았다는 뜻이에요."},
        *([] if vr is None else [{"ok": (None if provisional else True) if vr <= 150 else False,
          "short": ("거래량 장중 확인" if provisional else "거래량 안정") if vr <= 150 else "거래량 급증",
          "text": f"최근 5일 평균 거래량이 그 앞 20일 평균의 {vr}%예요." + ((" 오늘 거래량이 아직 다 쌓이지 않아서 장이 끝난 뒤 다시 봐야 해요." if provisional else "") if vr <= 150
                                                       else " 이미 움직임이 시작됐을 수 있어요.")}]),
        {"ok": None if b["state"] == "wait" else near, "short": pos[0], "text": pos[1]},
    ]


def matches(x: dict, p: dict) -> bool:
    return (x["hold"] >= p["hold"] and x["rise_days"] >= p["rise_days"] and x["gap"] <= p["gap_max"]
            and x["touch"] >= p["touch_min"]
            and (not p["max_day"] or x["max_day"] < p["max_day"])
            and (not p["vol_max"] or x["vol_ratio"] is None or x["vol_ratio"] <= p["vol_max"] * 100)
            and x["value"] >= p["value_min"]
            and (not p["above_ma20"] or x["above_ma20"]) and (not p["obv_sig"] or x["obv_up"]))


def score(x: dict) -> dict:
    """추천 점수(0~100): 5일선과 거리 30 + 지지일·터치 30 + OBV 20 + 거래량·20일선 20."""
    def step(v, table, rest):
        return next((s for lim, s in table if v <= lim), rest)
    reasons = []
    s_buy = step(x["gap"], ((1, 30), (2, 25), (3, 20), (4, 14), (5, 9)), 4)
    if x["gap"] <= 2:
        reasons.append(f"5일선 바로 위(+{max(x['gap'], 0)}%)")
    s_hold = step(-x["hold"], ((-7, 18), (-5, 15), (-4, 11), (-3, 8)), 3) + min(x["touch"], 3) * 4
    if x["hold"] >= 5:
        reasons.append(f"{x['hold']}일째 지지")
    if x["touch"] >= 2:
        reasons.append(f"5일선 터치 {x['touch']}번")
    s_obv = 20 if x["obv_up"] else 5
    if x["obv_up"]:
        reasons.append("OBV 신호선 위")
    vr = x["vol_ratio"]
    s_vol = 6 if vr is None else step(vr, ((60, 12), (100, 10), (150, 7)), 3)
    if vr is not None and vr <= 60:
        reasons.append(f"거래량 조용({vr}%)")
    s_vol += 8 if x["above_ma20"] else 0
    return {"score": s_buy + s_hold + s_obv + s_vol, "reasons": reasons[:3],
            "score_parts": {"buy": s_buy, "hold": s_hold, "obv": s_obv, "vol": s_vol}}


def _series(cfg: dict | None, end_day: str | None) -> tuple[str, dict[str, tuple[str, list[dict]]]]:
    """최근 BARS 거래일 전 종목 일봉: (마지막 거래일, {코드: (시장, bars)}).
    KRX 일별 시세는 수정주가가 아니라서, 등락률로 계산한 전날 기준가와 실제 전날 종가가 다르면(액면분할·무상증자) 앞쪽을 맞춘다."""
    if not stock_db.krx_login_env(cfg):
        raise SurgeError("KRX 계정이 없습니다. data.krx.co.kr 무료 회원가입 뒤 KRX_ID·KRX_PW (집 PC 는 krx_login.bat) 로 저장하세요")
    try:
        from pykrx import stock
    except ImportError:
        raise SurgeError("pykrx 가 설치되지 않았습니다")
    d = dt.date.fromisoformat(stock_db.norm_day(end_day))
    if d.weekday() >= 5:
        d = stock_db.prev_weekday(d)
    days, tries = [], 0
    try:
        while len(days) < BARS and tries < BARS + 15:
            tries += 1
            frames = {mk: stock.get_market_ohlcv(d.strftime("%Y%m%d"), market=mk) for mk in core.markets(cfg)}
            if any(f is not None and not f.empty and float(f["종가"].sum()) > 0 for f in frames.values()):
                days.append((d.isoformat(), frames))
            d = stock_db.prev_weekday(d)
    except Exception as e:
        raise SurgeError(netcert.CERT_HINT if netcert.is_cert_error(e) else f"KRX(pykrx) 조회 실패: {e}")
    if not days:
        raise SurgeError("KRX 시세를 하나도 못 받았습니다")
    out: dict[str, tuple[str, list[dict]]] = {}
    for day, frames in reversed(days):
        for mk, f in frames.items():
            if f is None or f.empty:
                continue
            for code, h, lo, c, pct, v in zip(f.index, f["고가"], f["저가"], f["종가"], f["등락률"], f["거래량"]):
                c = float(c)
                if c <= 0:
                    continue
                bars = out.setdefault(str(code), (mk, []))[1]
                if bars and float(pct) > -100:
                    ratio = c / (1 + float(pct) / 100) / bars[-1]["close"]
                    if abs(ratio - 1) > 0.02:
                        for b in bars:
                            for k in ("high", "low", "close"):
                                b[k] *= ratio
                            b["volume"] /= ratio
                # 거래정지일은 고가·저가가 0
                bars.append(dict(time=day, high=float(h) or c, low=float(lo) or c, close=c, volume=float(v or 0)))
    return days[0][0], out


def search(cfg: dict | None, day: str | None, over: dict) -> dict:
    p = defaults(cfg)
    p.update({k: v for k, v in over.items() if k in PARAMS and v is not None})
    p["hold"] = max(1, min(p["hold"], 15))
    p["rise_days"] = max(0, min(p["rise_days"], 15))
    day = stock_db.norm_day(day) if day else None
    today = core._today_kst().isoformat()
    key = ("ma5", day or today, tuple(sorted(p.items())))
    hit = core._RESULTS.get(key)
    if hit and time.time() - hit[0] < core.RESULT_TTL and not core.stale(hit[1]):
        return {**hit[1], "cached": True}
    t0 = time.time()
    with core._LOCK:             # quality_filter 가 stock_db.LAST_FILTER 를 같이 씀
        core.prefetch(cfg, day, {"days": BARS, "base_days": 0})
        last_day, series = _series(cfg, day)
        items = []
        for code, (mk, bars) in series.items():
            if bars[-1]["time"] != last_day or bars[-1]["volume"] <= 0:
                continue
            x = support_info(bars)
            if x and matches(x, p):
                x.pop("touch_days")
                x.update(code=norm_code(code), name="", market=mk, close=int(x["close"]), high=int(round(x["high"])),
                         spark=[round(b["close"]) for b in bars[-core.SPARK:]],
                         pct=round((bars[-1]["close"] / bars[-2]["close"] - 1) * 100, 1))
                items.append(x)
        from pykrx import stock
        for x in items:
            try:
                x["name"] = str(stock.get_market_ticker_name(x["code"]) or "")
            except Exception:
                pass
        sc = scfg(cfg)
        items = stock_db.quality_filter([x for x in items if not stock_db._skip(x, sc)], cfg, last_day)
        notes = list(stock_db.LAST_FILTER)
    provisional = core.is_provisional(last_day)
    for x in items:
        x.update(score(x))
        if provisional:
            x["reasons"] = [r + " · 장중" if r.startswith("거래량 조용") else r for r in x["reasons"]]
    items.sort(key=lambda x: (-x["score"], x["gap"], -x["value"]))
    for k, x in enumerate(items, 1):
        x["rank"] = k
    res = {"mode": "ma5", "day": last_day, "params": p, "items": items,
           "filter_notes": notes, "seconds": round(time.time() - t0, 1), "cached": False,
           "provisional": provisional, "at": core.now_text()}
    core.remember_result(key, res)
    return res


def chart_extra(bars: list[dict], provisional: bool = False) -> dict:
    """차트 화면용: 지지 상태 + OBV 신호선."""
    sig = sma(core.obv(bars), OBV_SIG)
    s = support_info(bars)
    if s:
        s["why"] = why(s, provisional)
    return {"support": s,
            "obv_sig": [{"time": b["time"], "value": s} for b, s in zip(bars, sig) if s is not None]}
