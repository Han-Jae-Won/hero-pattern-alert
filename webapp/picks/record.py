"""추천 성적표: 장 마감 자동 조회로 나온 종목을 그날 적어 두고, 5·10·20거래일 뒤 어떻게 됐는지 매일 채운다.

과거 성적 확인(backtest.py)은 지금 조건을 지난 날짜에 대 보는 것이고, 이쪽은 그날 실제로 보여 준 추천을 그대로 적는다.
한 줄(entry): k 검색기(pb·ma5·top3), day 추천한 날, close 그날 종가, buy 매수 계획, since 급등일·지지 시작일, mk 그날 시장 흐름,
  bars 추천 뒤 일봉 [날짜, 시, 고, 저, 종] (20일이 차면 지움), r·m 5·10·20일 뒤 종목·지수 등락률 %, res 3분할로 따라 샀을 때 결과.
같은 급등(지지)으로 여러 날 나온 종목은 처음 나온 날만 적는다.
"""
from __future__ import annotations

import datetime as dt
import logging

import stock_db
from webapp import core, market
from webapp.picks import backtest, ma5, pullback

SPANS = (5, 10, 20)
LAST = SPANS[-1]
TOP = 30                 # 검색기마다 하루에 적을 최대 종목 수
KEEP_DAYS = 400          # 이보다 오래된 추천은 지움
CATCH_UP = 3             # 자동 조회가 빠진 날을 나중에 채울 최대 날 수
MIN_N = 20               # 두 묶음을 비교해 말할 최소 종목 수
KINDS = {"top3": "오늘의 3종목", "pb": "눌림목", "ma5": "5일선 지지"}


def new_doc() -> dict:
    return {"last": None, "days": [], "items": []}


# ------------------------------------------------------------------ 적기
def add_day(doc: dict, daily: dict, idx: dict[str, list[dict]]) -> int:
    """자동 조회 결과(daily: day, pb, ma5, top3)를 적는다. 같은 날 다시 불러도 늘지 않는다."""
    day, n = daily["day"], 0
    if (daily.get("top3") or {}).get("items"):       # 재시도로 다시 고른 날은 마지막에 보여 준 셋만 남김
        doc["items"] = [e for e in doc["items"] if not (e["k"] == "top3" and e["day"] == day)]
    known = {(e["k"], e["code"], e["since"]) for e in doc["items"]}
    for k in KINDS:
        found = daily.get(k) or {}
        if found.get("error"):
            continue
        for x in (found.get("items") or [])[:TOP]:
            b = x.get("buy")
            since = x.get("surge_day") or x.get("start_day") or ""
            if not b or b["state"] == "broken" or (k, x["code"], since) in known:
                continue
            s = market.state(idx.get(x["market"], []), day)
            doc["items"].append({
                "k": k, "day": day, "code": x["code"], "name": x["name"], "market": x["market"], "rank": x["rank"],
                "score": x["score"], "base": x.get("base_score"), "add": (x.get("sig") or {}).get("add"), "close": x["close"], "since": since, "surge_day": x.get("surge_day") or "",
                "mode": x.get("mode") or k, "mk": s and s["state"],
                "buy": {f: b[f] for f in ("buy1", "buy2", "stop", "target", "state")}, "bars": [], "r": {}, "m": {}, "res": None})
            n += 1
    if day not in doc["days"]:
        doc["days"] = sorted([*doc["days"], day])
    doc["last"] = max(doc["last"] or day, day)
    return n


# ------------------------------------------------------------------ 뒤 성적 채우기
def settle(e: dict, closes: dict[str, float]) -> None:
    """모인 일봉(bars)으로 등락률과 매매 결과를 다시 계산한다."""
    base = closes.get(e["day"])
    for n in SPANS:
        if len(e["bars"]) >= n:
            d, c = e["bars"][n - 1][0], e["bars"][n - 1][4]
            e["r"][str(n)] = round((c / e["close"] - 1) * 100, 1)
            if base and closes.get(d):
                e["m"][str(n)] = round((closes[d] / base - 1) * 100, 1)
    rows = [dict(zip(("time", "open", "high", "low", "close"), b)) for b in e["bars"][:LAST]]
    if not rows:
        return
    sim = backtest.simulate(e["buy"], rows)
    full = len(rows) >= LAST
    if sim["result"] == "end" and not full:
        sim["result"] = "hold"                     # 샀고, 아직 목표·손절에 안 닿음
    elif sim["result"] == "nofill" and not full:
        sim["result"] = "wait"                     # 매수가에 아직 안 옴
    if sim["ret"] is not None:
        sim["ret"] = round(sim["ret"] - backtest.COST, 1)
        sim["mkt"] = backtest.market_ret(closes, [e["day"], *(b["time"] for b in rows)], sim["first"], sim["days"])
    e["res"] = {k: sim.get(k) for k in ("result", "ret", "days", "fills", "mkt")}
    if full:
        e["bars"] = []
        e["done"] = True


def follow(doc: dict, cfg: dict | None, day: str, idx: dict[str, list[dict]]) -> None:
    """진행 중인 추천마다 day 까지 빠진 거래일의 일봉을 붙인다."""
    todo = [e for e in doc["items"] if not e.get("done")]
    at = lambda e: e["bars"][-1][0] if e["bars"] else e["day"]  # noqa: E731
    start = min((at(e) for e in todo), default=day)
    fwd, d = [], dt.date.fromisoformat(start)
    mks = sorted({*core.markets(cfg), *(e["market"] for e in todo)})     # 이제 고르지 않는 시장의 지난 추천도 끝까지 채움
    while True:
        d = stock_db.next_weekday(d)
        if d.isoformat() > day:
            break
        frames = {mk: core.frame(d.isoformat(), mk) for mk in mks}
        got = [f is not None for f in frames.values()]
        if any(got):
            if not all(got):                       # 한 시장만 비면 그 시장 종목을 거래정지로 잘못 보게 됨
                raise stock_db.SurgeError(f"{d} 시세가 한 시장만 왔습니다")
            fwd.append((d.isoformat(), frames))
    closes = {mk: {b["time"]: b["close"] for b in rows} for mk, rows in idx.items()}
    for e in todo:
        mine = [x for x in fwd if x[0] > at(e)][:LAST - len(e["bars"])]
        if not mine:
            continue
        got = backtest.bars_after(e["code"], e["market"], e["bars"][-1][4] if e["bars"] else e["close"], mine)
        if got is None:                            # 거래정지·액면분할: 더 비교할 수 없음
            e.update(done=True, bars=[], res={"result": "skip", "ret": None, "days": 0, "fills": 0, "mkt": None})
            continue
        gone = next((b["time"] for b in got if b["close"] <= e["buy"]["stop"]), None)
        if gone and not e.get("ended"):
            e["ended"] = gone                      # 종가가 손절가까지 내려옴 = 추천한 근거가 사라진 날
        e["bars"] += [[b["time"], b["open"], b["high"], b["low"], b["close"]] for b in got]
        settle(e, closes.get(e["market"], {}))


def mark_first(doc: dict, daily: dict) -> None:
    """자동 조회 결과의 종목마다 처음 추천한 날(first_day)과 발견 당시 가격(first_close)을 붙인다."""
    first = {(e["k"], e["code"], e["since"]): (e["day"], e.get("close")) for e in doc["items"]}
    for k in KINDS:
        for x in (daily.get(k) or {}).get("items") or []:
            hit = first.get((x.get("mode") or k, x["code"], x.get("surge_day") or x.get("start_day") or ""))
            if hit:
                x["first_day"] = hit[0]
                if hit[1] is not None:
                    x["first_close"] = hit[1]


def missed_days(doc: dict, cfg: dict | None, day: str) -> list[str]:
    """마지막으로 적은 날과 day 사이에 자동 조회가 빠진 거래일."""
    out = []
    if doc["last"]:
        d = stock_db.next_weekday(dt.date.fromisoformat(doc["last"]))
        while d.isoformat() < day:
            if core.has_prices(d.isoformat(), cfg):
                out.append(d.isoformat())
            d = stock_db.next_weekday(d)
    return out[-CATCH_UP:]


def update(doc: dict | None, cfg: dict | None, daily: dict, before: dict | None = None) -> dict:
    """오늘 결과를 적고 지난 추천의 성적을 채운다. before: 아직 적지 않은 지난 자동 조회 결과 (기록 기능이 생기기 전 것)."""
    doc = doc or new_doc()
    idx = market.load(cfg)
    if before and before.get("day") and before["day"] < daily["day"] and before["day"] not in doc["days"]:
        add_day(doc, before, idx)
    for d in missed_days(doc, cfg, daily["day"]):
        try:
            add_day(doc, {"day": d, "pb": pullback.search(cfg, d, {}), "ma5": ma5.search(cfg, d, {})}, idx)
        except Exception as e:
            logging.warning("%s 추천을 나중에 적지 못함: %s", d, e)
    add_day(doc, daily, idx)
    follow(doc, cfg, daily["day"], idx)
    old = (dt.date.fromisoformat(daily["day"]) - dt.timedelta(days=KEEP_DAYS)).isoformat()
    doc["items"] = [e for e in doc["items"] if e["day"] >= old]
    doc["days"] = [d for d in doc["days"] if d >= old]
    return doc


# ------------------------------------------------------------------ 집계
def _mean(v: list[float]) -> float | None:
    return round(sum(v) / len(v), 1) if v else None


def stat(items: list[dict]) -> dict:
    """한 묶음의 성적. span: 5·10·20일 뒤 (n 종목 수, avg 평균, win 오른 비율, diff 같은 기간 지수보다)."""
    span = {}
    for n in map(str, SPANS):
        l = [e for e in items if n in e["r"]]
        span[n] = {"n": len(l), "avg": _mean([e["r"][n] for e in l]),
                   "win": round(sum(e["r"][n] > 0 for e in l) / len(l) * 100) if l else None,
                   "diff": _mean([e["r"][n] - e["m"][n] for e in l if n in e["m"]])}
    res = [e["res"] for e in items if e["res"]]
    over = [r for r in res if r["result"] in ("target", "stop", "end")]
    count = lambda k: sum(r["result"] == k for r in res)  # noqa: E731
    return {"n": len(items), "span": span, "target": count("target"), "stop": count("stop"), "end": count("end"),
            "hold": count("hold"), "wait": count("wait"), "missed": count("missed"), "nofill": count("nofill"), "skip": count("skip"),
            "ret": _mean([r["ret"] for r in over]), "over": len(over)}


def groups(items: list[dict]) -> list[dict]:
    """조건별로 나눈 성적: 추천 점수, 추천할 때 가격 위치, 시장 흐름."""
    def halves(l, key, name):
        ranked = sorted(l, key=lambda e: -key(e))
        half = (len(ranked) + 1) // 2
        return [(f"{name} 높은 절반", ranked[:half]), (f"{name} 낮은 절반", ranked[half:])]
    # 네 가지(add)를 넣기 전에 적은 추천도 있어서, 검색기 점수(base)와 네 가지 점수를 따로 비교
    base = lambda e: e["score"] if e.get("base") is None else e["base"]  # noqa: E731
    out = [("점수", halves(items, base, "점수")),
           ("주목도·테마·뉴스·재무", halves([e for e in items if e.get("add") is not None], lambda e: e["add"], "합친 점수")),
           ("추천할 때 위치", [("매수 구간", [e for e in items if e["buy"]["state"] == "zone"]),
                         ("기다리기", [e for e in items if e["buy"]["state"] == "wait"]),
                         ("주의 (3차 아래)", [e for e in items if e["buy"]["state"] == "deep"])]),
           ("시장 흐름", [(t, [e for e in items if e["mk"] == s]) for s, t in (("up", "상승"), ("flat", "섞임"), ("down", "하락"))])]
    return [{"title": t, "rows": [{"name": n, **stat(l)} for n, l in rows if l]} for t, rows in out]


def now_of(e: dict) -> dict:
    """추천한 날 종가에서 지금까지: 마지막으로 확인한 날·종가·등락률 %. 20일이 차면 그날 등락률만."""
    if e["bars"]:
        day, close = e["bars"][-1][0], e["bars"][-1][4]
        return {"now": round((close / e["close"] - 1) * 100, 1), "now_day": day, "last": close}
    return {"now": e["r"].get(str(LAST)), "now_day": None, "last": None if e.get("done") else e["close"]}


def report(doc: dict | None) -> dict:
    """성적표 화면에 보낼 내용."""
    doc = doc or new_doc()
    kinds = {}
    for k, title in KINDS.items():
        mine = [e for e in doc["items"] if e["k"] == k]
        kinds[k] = {"title": title, "all": stat(mine), "groups": groups(mine),
                    "items": [{**{f: e[f] for f in ("day", "code", "name", "rank", "score", "close", "surge_day", "mode", "r", "m", "res", "buy")}, **now_of(e),
                               "seen": LAST if e.get("done") else len(e["bars"])}
                              for e in sorted(mine, key=lambda e: (e["day"], -e["rank"]), reverse=True)[:100]]}
    return {"days": len(doc["days"]), "first": doc["days"][0] if doc["days"] else None, "last": doc["last"],
            "min_n": MIN_N, "kinds": kinds}
