"""눌림목 고르기: 조회·점수·추천 매수가, 한 종목의 눌림 구간과 매수 근거.

눌림목 판정 자체는 기존 stock_db.find_pullback 을 그대로 쓴다 (제어판·명령줄과 같은 결과).
"""
from __future__ import annotations

import logging
import time

import stock_db
from stock_db import pb_cfg
from webapp import core
from webapp.fields import won

PARAM_KEYS = ("days", "surge_pct", "drop_min", "drop_max", "keep_base", "min_days_after", "max_days_after",
              "vol_mult", "base_days", "vol_dry", "obv_keep", "obv_slope", "obv_slope_days")


def defaults(cfg: dict | None) -> dict:
    p = pb_cfg(cfg)
    return {k: p[k] for k in PARAM_KEYS}


# ------------------------------------------------------------------ 추천 매수가
BUY1, BUY2 = 0.382, 0.5      # 급등분(급등 전 종가 → 고점)에서 되돌림 비율


def buy_plan(base: float, high: float, close: float) -> dict | None:
    """추천 매수가: 급등으로 오른 폭(급등 전 종가 → 급등 뒤 고점)의 38.2% 되돌림을 buy1(화면의 1차), 50% 되돌림을 buy2(화면의 3차)로.
    화면의 2차는 그 가운데 값 (common.js buySplit3).
    손절가는 급등 전 종가 (여기를 깨면 급등분을 다 반납 = 눌림목 조건 keep_base 깨짐), 목표가는 급등 뒤 고점."""
    rng = high - base
    if base <= 0 or rng <= 0:
        return None
    b1, b2 = core._down(high - rng * BUY1), core._down(high - rng * BUY2)
    stop, target = core._down(base), int(round(high))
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
            "gap_b1": gap, **core.now_rr(close, target, stop),
            "rule": f"급등분 {round(BUY1 * 100, 1)}%·{round(BUY2 * 100)}% 되돌림, 손절 = 급등 전 종가, 목표 = 고점"}


# ------------------------------------------------------------------ 점수·조회
def score(x: dict) -> dict:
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
    today_iso = core._today_kst().isoformat()
    key = (day or today_iso, tuple(sorted(over.items())))
    hit = core._RESULTS.get(key)
    if hit and time.time() - hit[0] < core.RESULT_TTL and not core.stale(hit[1]):
        return {**hit[1], "cached": True}
    t0 = time.time()
    p = pb_cfg(cfg)
    p.update(over)
    with core._LOCK:
        core.prefetch(cfg, day, p)
        items = stock_db.find_pullback(cfg, day, **over)
        notes = list(stock_db.LAST_FILTER)
        target = day or today_iso
        try:
            core.add_spark(cfg, target, items, p["days"] + p["base_days"])
        except Exception as e:                 # 작은 그래프가 없어도 추천은 보여 줌
            logging.warning("작은 그래프 만들기 실패: %s", e)
        provisional = core.is_provisional(target) and core.has_prices(target, cfg)
    for x in items:
        x["summary"] = stock_db.vol_text(x)
        if x.get("base"):
            x["buy"] = buy_plan(x["base"], x["high"], x["close"])
        sc = score(x)
        x["score"] = sc["score"]
        x["reasons"] = [r + " · 장중" if provisional and r.startswith("거래량 건조") else r for r in sc["reasons"]]
        x["score_parts"] = sc["parts"]
    items.sort(key=_rank_key)
    for idx, x in enumerate(items, 1):
        x["rank"] = idx
    params = defaults(cfg)
    params.update(over)
    res = {"day": day or today_iso, "params": params, "items": items, "filter_notes": notes,
           "seconds": round(time.time() - t0, 1), "cached": False, "provisional": provisional, "at": core.now_text()}
    core.remember_result(key, res)
    return res


# ------------------------------------------------------------------ 한 종목 (차트)
def zone(bars: list[dict], p: dict, surge_day: str | None = None, provisional: bool = False) -> dict | None:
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
    ob = core.obv(bars[i - 1:])         # 급등 전날 = 0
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
    z["why"] = why(z, p, provisional)
    return z


def why(z: dict, p: dict, provisional: bool = False) -> list[dict]:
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
                "text": f"급등 전 종가({won(z['base'])})보다 {'위예요. 급등한 만큼을 다 내주지 않았어요.' if ok else '아래예요. 급등한 만큼을 다 내줬어요.'}"})
    if b:
        text = {"zone": f"지금 값이 매수 구간({b['buy2']:,}~{won(b['buy1'])}) 안이에요.",
                "wait": f"매수 구간이 시작되는 {won(b['buy1'])}까지 {b['gap_b1']}% 더 내려오길 기다리는 자리예요.",
                "deep": f"매수 구간({won(b['buy2'])}) 아래로 내려왔어요. {won(b['stop'])}이 손절 자리예요.",
                "broken": f"손절가({won(b['stop'])}) 아래로 내려갔어요."}[b["state"]]
        short = {"zone": "매수 구간 안", "wait": f"매수가까지 {b['gap_b1']}%", "deep": "매수 구간 아래", "broken": "손절가 아래"}[b["state"]]
        out.append({"ok": None if b["state"] == "wait" else b["state"] == "zone", "short": short, "text": text})
    return out
