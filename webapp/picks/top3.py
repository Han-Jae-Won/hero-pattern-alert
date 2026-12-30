"""오늘의 3종목: 장 마감 자동 조회로 나온 두 검색기 후보 가운데 매수가에 가까운 것만 추천 점수순으로 셋.

추천 점수는 목록 순위와 같다 (signals.py: 검색기 점수 60 + 주목도·테마·뉴스·재무 10씩). 두 검색기에 다 나오면 5점을 더한다.
비율과 기준은 임의로 정한 값이라 수익과 관계있는지 아직 모른다. 고른 종목은 추천 성적표(record.py)에 따로 적어 나중에 확인한다.
"""
from __future__ import annotations

import logging

from webapp import market, signals

COUNT = 3
NEAR = 2.0               # 1차 매수가까지 이 % 안이면 후보
BOTH = 5
BLOCK = ("투자경고", "투자위험", "거래정지")
MODES = {"pb": "눌림목", "ma5": "5일선 지지"}


def candidates(daily: dict) -> list[dict]:
    """매수 구간이거나 1차 매수가에 가까운 종목. 두 검색기에 다 나온 종목은 점수가 높은 쪽 하나로."""
    got: dict[str, dict] = {}
    for mode in MODES:
        for x in (daily.get(mode) or {}).get("items") or []:
            b = x.get("buy")
            if not b or not (b["state"] == "zone" or (b["state"] == "wait" and b["gap_b1"] is not None and b["gap_b1"] <= NEAR)):
                continue
            old = got.get(x["code"])
            modes = [*(old["modes"] if old else []), mode]
            best = old if old and signals.total(old) >= signals.total(x) else {**x, "mode": mode}
            got[x["code"]] = {**best, "modes": modes}
    return sorted(got.values(), key=lambda x: -total(x))


def total(x: dict) -> float:
    return round(signals.total(x) + BOTH * (len(x["modes"]) > 1), 1)


def why(x: dict) -> str:
    out = ["두 검색기에 모두 나왔어요" if len(x["modes"]) > 1 else f"{MODES[x['mode']]} {x['rank']}위예요",
           "지금 매수 구간이에요" if x["buy"]["state"] == "zone" else f"1차 매수가까지 {x['buy']['gap_b1']}% 남았어요"]
    sig = x.get("sig")
    if sig:
        # 테마는 1주 상승률 상위 20% 안에 들어야 8점이 됨 (목록의 '강함' 과 같은 뜻)
        good = [n for n, k, lim in (("주목도", "attention", 7), ("테마·트렌드", "theme", 8), ("뉴스", "news", 7), ("재무", "finance", 7))
                if (sig[k]["pt"] or 0) >= lim]
        if good:
            out.append(f"{', '.join(good)} 점수가 높아요")
    return ". ".join(out) + "."


def caution(x: dict, mk: dict | None) -> str:
    """조심할 점: 중요한 것부터 둘까지."""
    b, sig, out = x["buy"], x.get("sig"), []
    if sig and sig["alert"]:
        out.append(f"거래소가 {sig['alert']} 종목으로 알렸어요")
    if sig and sig["news"]["bad"]:
        out.append("조심할 뉴스가 있어요")
    if mk and mk["state"] == "down":
        out.append(f"{market.NAMES.get(x['market'], x['market'])} 지수가 내리는 흐름이에요")
    if not sig:
        out.append("주목도·테마·뉴스·재무를 확인하지 못했어요")
    bad = sig["finance"]["bad"] if sig else []
    if "영업이익 흑자" in bad:
        out.append("지난해 영업이익이 적자예요")
    elif bad:
        out.append(f"재무에서 {bad[0]} 조건이 안 맞아요")
    if sig and sig["theme"]["trend"] == "down":
        out.append("주가가 내리는 흐름이에요")
    if b.get("rr") and b["rr"] < 1:
        out.append("지금 사면 얻을 폭보다 잃을 폭이 커요")
    if sig and sig["attention"]["level"] == "low":
        out.append("아직 주목이 적어요")
    if b.get("risk_pct"):
        out.append(f"손절가까지 {b['risk_pct']}% 내려갈 수 있어요")
    return ". ".join(out[:2]) + "." if out else ""


def build(cfg: dict | None, daily: dict, headers=None) -> dict:
    pool = candidates(daily)
    idx = market.load(cfg)
    if any(not x.get("sig") for x in pool):          # 장 마감 때 못 받았거나 이 기능이 생기기 전 결과
        try:
            sigs = signals.load([x for x in pool if not x.get("sig")], cfg, headers)
            pool = [{**x, "sig": x.get("sig") or sigs.get(x["code"])} for x in pool]
        except Exception as e:
            logging.warning("오늘의 3종목 자료 실패: %s", e)
    rows = []
    for x in pool:
        if x.get("sig") and x["sig"]["alert"] in BLOCK:
            continue
        rows.append({**{k: x.get(k) for k in ("code", "name", "market", "mode", "modes", "close", "buy", "sig")},
                     "spark": x.get("spark") or [], "surge_day": x.get("surge_day") or "", "start_day": x.get("start_day") or "",
                     "score": total(x), "base_score": signals.base_of(x),
                     "why": why(x), "caution": caution(x, market.state(idx.get(x["market"], []), daily["day"]))})
    rows.sort(key=lambda r: -r["score"])
    for k, r in enumerate(rows, 1):
        r["rank"] = k
    return {"items": rows[:COUNT], "pool": len(pool)}
