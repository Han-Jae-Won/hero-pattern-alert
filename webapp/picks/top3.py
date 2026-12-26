"""오늘의 3종목: 장 마감 자동 조회로 나온 두 검색기 후보를 [분석] 의 주목도·재무와 합쳐 셋으로 줄인다.

합산 점수(100) = 검색기 추천 점수 60 + 주목도 20 + 재무 20. 두 검색기에 다 나오면 5점을 더한다.
비율과 기준은 임의로 정한 값이라 수익과 관계있는지 아직 모른다. 고른 종목은 추천 성적표(record.py)에 따로 적어 나중에 확인한다.
"""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor

from webapp import analyze, market

COUNT = 3
POOL = 8                 # 분석까지 해 볼 후보 수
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
            best = old if old and old["score"] >= x["score"] else {**x, "mode": mode}
            got[x["code"]] = {**best, "modes": modes}
    return sorted(got.values(), key=lambda x: -(x["score"] + BOTH * (len(x["modes"]) > 1)))[:POOL]


def total(x: dict, a: dict | None) -> tuple[float, dict]:
    """(합산 점수, 항목별 점수). 확인하지 못한 항목은 절반으로 둔다."""
    att = a and a["attention"]
    fin = [c["ok"] for c in ((a or {}).get("finance") or {}).get("checks") or [] if c["ok"] is not None]
    s = {"search": round(x["score"] * 0.6, 1),
         "attention": round(20 * att["met"] / att["seen"], 1) if att and att["level"] != "unknown" else 10,
         "finance": round(20 * sum(fin) / len(fin), 1) if fin else 10,
         "both": BOTH if len(x["modes"]) > 1 else 0}
    return round(sum(s.values()), 1), s


def why(x: dict, a: dict | None) -> str:
    out = ["두 검색기에 모두 나왔어요" if len(x["modes"]) > 1 else f"{MODES[x['mode']]} {x['rank']}위예요",
           "지금 매수 구간이에요" if x["buy"]["state"] == "zone" else f"1차 매수가까지 {x['buy']['gap_b1']}% 남았어요"]
    att = a and a["attention"]
    if att and att["level"] in ("high", "mid"):
        out.append(f"주목 조건 {att['seen']}개 중 {att['met']}개가 맞아요")
    fin = [c["ok"] for c in ((a or {}).get("finance") or {}).get("checks") or [] if c["ok"] is not None]
    if fin and sum(fin) * 2 >= len(fin):
        out.append(f"재무 조건 {len(fin)}개 중 {sum(fin)}개가 맞아요")
    return ". ".join(out) + "."


def caution(x: dict, a: dict | None, mk: dict | None) -> str:
    """조심할 점: 중요한 것부터 둘까지."""
    b, out = x["buy"], []
    if a and a["alert"]:
        out.append(f"거래소가 {a['alert']} 종목으로 알렸어요")
    if mk and mk["state"] == "down":
        out.append(f"{market.NAMES.get(x['market'], x['market'])} 지수가 내리는 흐름이에요")
    if a is None:
        out.append("테마·뉴스·재무를 확인하지 못했어요")
    bad = [c["name"] for c in ((a or {}).get("finance") or {}).get("checks") or [] if c["ok"] is False]
    if "영업이익 흑자" in bad:
        out.append("지난해 영업이익이 적자예요")
    elif bad:
        out.append(f"재무에서 {bad[0]} 조건이 안 맞아요")
    if a and a["trend"] and a["trend"]["state"] == "down":
        out.append("주가가 내리는 흐름이에요")
    if b.get("rr") and b["rr"] < 1:
        out.append("지금 사면 얻을 폭보다 잃을 폭이 커요")
    if a and a["attention"]["level"] == "low":
        out.append("아직 주목이 적어요")
    if b.get("risk_pct"):
        out.append(f"손절가까지 {b['risk_pct']}% 내려갈 수 있어요")
    return ". ".join(out[:2]) + "." if out else ""


def build(cfg: dict | None, daily: dict, headers=None) -> dict:
    pool = candidates(daily)
    idx = market.load(cfg)

    def look(x):
        try:
            return analyze.run(x["code"], cfg, x["name"], headers)
        except Exception as e:
            logging.warning("오늘의 3종목 분석 실패(%s): %s", x["code"], e)
            return None
    with ThreadPoolExecutor(3) as ex:
        looked = list(zip(pool, ex.map(look, pool)))
    rows = []
    for x, a in looked:
        if a and a["alert"] in BLOCK:
            continue
        score, parts = total(x, a)
        rows.append({**{k: x.get(k) for k in ("code", "name", "market", "mode", "modes", "close", "buy")},
                     "spark": x.get("spark") or [], "surge_day": x.get("surge_day") or "", "start_day": x.get("start_day") or "", "score": score, "parts": parts,
                     "why": why(x, a), "caution": caution(x, a, market.state(idx.get(x["market"], []), daily["day"]))})
    rows.sort(key=lambda r: -r["score"])
    for k, r in enumerate(rows, 1):
        r["rank"] = k
    return {"items": rows[:COUNT], "pool": len(pool)}
