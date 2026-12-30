"""추천 성적표·시장 상황·오늘의 3종목·매매 일지 (가짜 시세): python -m pytest tests"""
import datetime as dt

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from test_webapp import INDEX, PB_CLOSE, SIG, Clock, bar, fill, market, server, store  # noqa: F401

from webapp import core, daily, naver, signals
from webapp import market as mkt
from webapp.picks import ma5, pullback, record, top3

H = {"X-Token": "t"}
VOLS = [100] * 13 + [1000, 300, 20]
REAL_BARS = mkt.bars


def at(monkeypatch, day, hour=17):
    monkeypatch.setattr(Clock, "at", dt.datetime.combine(day, dt.time(hour), core.KST))
    core._RESULTS.clear()


def test_market_state():
    up = [{"time": f"{k:03d}", "close": 100 + k} for k in range(80)]
    assert mkt.state(up)["state"] == "up" and mkt.state(up[:59]) is None
    assert mkt.state([{**b, "close": 200 - b["close"] / 2} for b in up])["state"] == "down"
    assert mkt.state(up, "069")["close"] == 169
    assert mkt.state(up[:-1] + [{"time": "079", "close": 150}])["state"] == "flat"


def test_market_falls_back(monkeypatch):
    monkeypatch.setattr(mkt, "_CACHE", {})
    monkeypatch.setattr(naver, "_json", lambda url: 1 / 0)
    monkeypatch.setattr(core, "daily", lambda code, n, cfg: ([{"time": "a", "close": 1.0, "open": 2}], "x"))
    assert REAL_BARS("KOSPI") == [{"time": "a", "close": 1.0}]
    monkeypatch.setattr(mkt, "_CACHE", {})
    monkeypatch.setattr(naver, "_json", lambda url: [{"localTradedAt": f"2026-12-0{url[-1]}", "closePrice": "5,246.43"}])
    assert [b["time"] for b in REAL_BARS("KOSPI")] == ["2026-12-01", "2026-12-02", "2026-12-03"]


# ---------------------------------------------------------------- 성적표
def entry(**k):
    return {"k": "pb", "day": "d0", "code": "1", "name": "", "market": "KOSPI", "rank": 1, "score": 80, "close": 105, "since": "s",
            "mk": "up", "buy": {"buy1": 100, "buy2": 90, "stop": 80, "target": 120, "state": "wait"}, "bars": [], "r": {}, "m": {}, "res": None, **k}


def test_settle():
    closes = {f"d{k}": 1000 + 10 * k for k in range(21)}
    e = entry(bars=[["d1", 105, 106, 99, 101]] + [[f"d{k}", 101, 104, 100, 102] for k in range(2, 6)])
    record.settle(e, closes)
    assert e["r"] == {"5": -2.9} and e["m"] == {"5": 5.0} and e["res"]["result"] == "hold" and not e.get("done")
    e = entry(bars=[[f"d{k}", 105, 106, 104, 105] for k in range(1, 4)])
    record.settle(e, closes)
    assert e["res"]["result"] == "wait" and e["res"]["ret"] is None
    e = entry(bars=[["d1", 105, 106, 99, 101]] + [[f"d{k}", 101, 121, 100, 118] for k in range(2, 21)])
    record.settle(e, closes)
    assert e["done"] and e["bars"] == [] and set(e["r"]) == {"5", "10", "20"}
    assert (e["res"]["result"], e["res"]["ret"], e["res"]["days"], e["res"]["mkt"]) == ("target", 19.8, 2, 2.0)
    s = record.stat([e, entry(r={"5": -2.0}, m={"5": 1.0})])
    assert s["span"]["5"] == {"n": 2, "avg": 5.2, "win": 50, "diff": 2.2} and (s["target"], s["over"], s["ret"]) == (1, 1, 19.8)


def test_daily_records_and_follows(market, monkeypatch):  # noqa: F811
    days = [dt.date(2026, 12, d) for d in (15, 16, 17, 18, 21, 22)]
    after = [11100, 11000, 11200, 11300, 11400]
    fill(market, [10000] * 13 + [12000, 11250, 11300] + after, [100] * 13 + [1000, 50, 20] + [20] * 5)
    # 기록 기능이 생기기 전에 저장된 15일 결과
    at(monkeypatch, days[0])
    store.save("daily", {"day": "2026-12-15", "pb": pullback.search({}, "2026-12-15", {}), "ma5": {"items": []}, "stars": [], "sent": []})
    c = TestClient(server.app)
    r = c.get("/api/record", headers=H).json()
    assert r["days"] == 1 and r["kinds"]["pb"]["all"]["n"] == 1 and store.load("record") is None      # 보여 주기만 함
    monkeypatch.setattr(ma5, "search", lambda *a: {"items": []})
    at(monkeypatch, days[1])
    daily.run({})
    doc = store.load("record")
    assert doc["days"] == ["2026-12-15", "2026-12-16"] and doc["last"] == "2026-12-16"
    first = next(e for e in doc["items"] if e["day"] == "2026-12-15")
    assert first["mk"] == "up" and [b[0] for b in first["bars"]] == ["2026-12-16"]
    assert daily.run({})["done"]
    # 17·18일은 자동 조회가 빠짐 → 21일에 채움. 같은 급등은 다시 적지 않음
    at(monkeypatch, days[4])
    daily.run({})
    doc = store.load("record")
    assert doc["days"] == [d.isoformat() for d in days[:5]]
    assert sum(e["k"] == "pb" for e in doc["items"]) == 1
    at(monkeypatch, days[5])
    daily.run({})
    r = c.get("/api/record", headers=H).json()
    x = r["kinds"]["pb"]["items"][0]
    assert x["r"]["5"] == round((11400 / 11300 - 1) * 100, 1) and x["seen"] == 5
    assert x["m"]["5"] == round(7 / INDEX_AT("2026-12-15") * 100, 1)
    assert r["kinds"]["top3"]["all"]["n"] == 1 and "bars" not in x
    assert (x["now"], x["now_day"], x["last"]) == (x["r"]["5"], "2026-12-22", 11400)          # 추천한 뒤 지금까지


def test_mark_first():
    x = {"code": "1", "surge_day": "s"}
    record.mark_first({"items": [entry(day="2026-12-18")]}, {"pb": {"items": [x]}, "ma5": None})
    assert x["first_day"] == "2026-12-18"


def INDEX_AT(day):
    return next(b["close"] for b in INDEX if b["time"] == day)


def test_follow_stops_on_split(market):  # noqa: F811
    fill(market, PB_CLOSE, VOLS)
    market["20261222"]["000001"] = (5000, 5000, 5000, 5000, 0.0, 10)       # 기준가가 반으로 (액면분할)
    doc = {**record.new_doc(), "items": [entry(code="000001", day="2026-12-21", close=11500)]}
    record.follow(doc, {}, "2026-12-22", {})
    assert doc["items"][0]["res"]["result"] == "skip" and doc["items"][0]["done"]


def test_record_failure_keeps_daily_and_retries(market, monkeypatch):  # noqa: F811
    fill(market, PB_CLOSE, VOLS)
    real = record.update
    monkeypatch.setattr(record, "update", lambda *a: 1 / 0)
    assert daily.run({})["record_error"] and store.load("daily")["day"] == "2026-12-22"
    assert TestClient(server.app).get("/api/record", headers=H).json()["error"]
    monkeypatch.setattr(record, "update", real)
    assert daily.run({})["record_error"] is None and store.load("record")["days"] == ["2026-12-22"]


# ---------------------------------------------------------------- 오늘의 3종목
def cand(code, score, state="zone", gap=0.0, **k):
    return {"code": code, "name": "가" + code, "market": "KOSPI", "score": score, "rank": 1, "close": 100,
            "buy": {"state": state, "gap_b1": gap, "rr": 2.0, "risk_pct": 5.0}, **k}


def test_top3(monkeypatch):
    found = {"day": "2026-12-22", "pb": {"items": [cand("1", 90), cand("2", 99, "wait", 5.0), cand("3", 70, "wait", 1.5), cand("4", 95, "broken"), cand("6", 60)]},
             "ma5": {"items": [cand("3", 80), cand("5", 88)]}}
    assert [(x["code"], x["mode"], len(x["modes"])) for x in top3.candidates(found)] == \
        [("1", "pb", 1), ("3", "ma5", 2), ("5", "ma5", 1), ("6", "pb", 1)]
    monkeypatch.setattr(mkt, "load", lambda cfg: {"KOSPI": [{"time": f"{k:03d}", "close": 200 - k} for k in range(80)]})

    monkeypatch.setattr(signals, "load", lambda items, cfg, headers=None: {
        x["code"]: {**SIG, "alert": "투자경고" if x["code"] == "1" else ""} for x in items if x["code"] != "6"})
    r = top3.build({}, found)
    assert [x["code"] for x in r["items"]] == ["3", "5", "6"] and [x["rank"] for x in r["items"]] == [1, 2, 3]
    x = r["items"][0]
    assert x["score"] == 78.0 and "테마·트렌드, 뉴스 점수가 높아요" in x["why"] and "두 검색기" in x["why"]
    assert x["caution"].startswith("코스피 지수가 내리는") and "확인하지 못했어요" in r["items"][2]["caution"]


def test_top3_api_fills_missing(market):  # noqa: F811
    c = TestClient(server.app)
    assert c.post("/api/top3", headers=H).json()["day"] is None
    store.save("daily", {"day": "2026-12-22", "pb": {"items": [cand("000001", 90)]}, "ma5": {"items": []}, "stars": [], "sent": ["가"]})
    assert c.post("/api/top3", headers=H).json()["top3"]["items"][0]["code"] == "000001"
    saved = c.get("/api/daily", headers=H).json()
    assert saved["top3"]["pool"] == 1 and saved["sent"] == ["가"]


# ---------------------------------------------------------------- 코스피 종목 빼기
def test_only_kosdaq_by_default():
    assert core.markets({}) == core.markets(core.load_cfg()) == ["KOSDAQ"]
    assert core.load_cfg()["stock_db"]["markets"] == ["KOSDAQ"]           # stock_db.find_pullback 이 읽는 값
    assert core.markets({"stock_db": {"markets": ["kospi", "kosdaq"]}}) == ["KOSPI", "KOSDAQ"]


def test_saved_kospi_is_hidden(market, monkeypatch):  # noqa: F811
    monkeypatch.setattr(core, "PICK_MARKETS", ["KOSDAQ"])
    c = TestClient(server.app)
    items = [cand("000001", 90), cand("000002", 80, market="KOSDAQ", rank=2)]
    top = [{**x, "mode": "pb", "modes": ["pb"]} for x in items]
    store.save("daily", {"day": "2026-12-22", "pb": {"items": items}, "ma5": {"error": "x", "items": []}, "top3": {"items": top}})
    store.save("record", {"last": "2026-12-22", "days": ["2026-12-22"], "items": [entry(day="2026-12-22", surge_day="", mode="pb"), entry(day="2026-12-22", code="2", market="KOSDAQ", surge_day="", mode="pb")]})
    got = c.get("/api/daily", headers=H).json()
    assert [(x["code"], x["rank"]) for x in got["pb"]["items"]] == [("000002", 1)] and got["top3"] is None
    assert [x["code"] for x in c.post("/api/top3", headers=H).json()["top3"]["items"]] == ["000002"]
    assert [x["code"] for x in c.get("/api/daily", headers=H).json()["top3"]["items"]] == ["000002"]
    assert [x["code"] for x in c.get("/api/record", headers=H).json()["kinds"]["pb"]["items"]] == ["2"]
    assert len(store.load("record")["items"]) == 2 and len(store.load("daily")["pb"]["items"]) == 2       # 저장한 기록은 그대로


def test_old_kospi_pick_is_still_followed(market, monkeypatch):  # noqa: F811
    monkeypatch.setattr(core, "PICK_MARKETS", ["KOSDAQ"])
    row = {"시가": 105, "고가": 106, "저가": 104, "종가": 105, "등락률": 0.0}
    monkeypatch.setattr(core, "frame", lambda d, mk: pd.DataFrame([row], index=["1" if mk == "KOSPI" else "2"]))
    doc = {"last": None, "days": [], "items": [entry(day="2026-12-21"), entry(day="2026-12-21", code="2", market="KOSDAQ")]}
    record.follow(doc, {}, "2026-12-22", {})
    assert [len(e["bars"]) for e in doc["items"]] == [1, 1]


# ---------------------------------------------------------------- 매매 일지
def trade(**k):
    return {"t": 10, "on": True, "code": "005930", "name": "가", "buy": 100, "qty": 3, "buy_day": "2026-12-22", "tags": ["눌림목"], **k}


def test_journal_sync(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "DIR", tmp_path)
    c = TestClient(server.app)
    assert c.post("/api/journal", json={}).status_code == 401
    post = lambda **t: c.post("/api/journal", json={"trades": t}, headers=H).json()["trades"]  # noqa: E731
    assert post(aaaaaa=trade())["aaaaaa"]["sell"] is None
    assert post(aaaaaa=trade(t=20, sell="110"), bbbbbb=trade())["aaaaaa"]["sell"] == 110
    r = post(aaaaaa=trade(t=5), bbbbbb={"t": 30, "on": False}, **{"나쁜": trade()}, cccccc=trade(buy="x"), dddddd=trade(qty=0), eeeeee=trade(buy=float("1e13")))
    assert set(r) == {"aaaaaa", "bbbbbb"} and r["aaaaaa"]["sell"] == 110 and r["bbbbbb"] == {"t": 30, "on": False}
    assert set(post()) == {"aaaaaa", "bbbbbb"}
    assert post(ffffff=trade(paper=True, pick_day="2026-12-21"))["ffffff"]["paper"] is True and "paper" not in post()["aaaaaa"]


@pytest.mark.parametrize("path", ["/api/market", "/api/record", "/api/daily"])
def test_need_token(path):
    assert TestClient(server.app).get(path).status_code == 401
