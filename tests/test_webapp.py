"""웹앱 계산 확인 (가짜 시세, 인터넷 필요 없음): python -m pytest tests"""
import datetime as dt
import os
import sys
import types
from pathlib import Path

import pandas as pd
import pytest

os.environ["WEBAPP_TOKEN"] = "t"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import stock_db  # noqa: E402
from webapp import backtest, core, daily, ma5, naver, server, store  # noqa: E402

TODAY = dt.date(2026, 12, 22)          # 화요일
EMPTY = pd.DataFrame()


class Clock(dt.datetime):
    at = dt.datetime(2026, 12, 22, 17, 0, tzinfo=core.KST)

    @classmethod
    def now(cls, tz=None):
        return cls.at


@pytest.fixture
def market(monkeypatch, tmp_path):
    """days: 날짜별 {코드: (시가, 고가, 저가, 종가, 등락률, 거래량)}"""
    frames: dict[str, dict] = {}

    def ohlcv(ymd, market="KOSPI"):
        rows = frames.get(ymd)
        if market != "KOSPI" or not rows:
            return EMPTY
        return pd.DataFrame.from_dict(rows, orient="index", columns=["시가", "고가", "저가", "종가", "등락률", "거래량"])

    stock = types.SimpleNamespace(get_market_ohlcv=ohlcv, get_market_fundamental=lambda *a, **k: EMPTY,
                                  get_market_ticker_name=lambda c: "가짜" + c[-1])
    mod = types.ModuleType("pykrx")
    mod.stock = stock
    monkeypatch.setitem(sys.modules, "pykrx", mod)
    monkeypatch.setattr(stock_db, "krx_login_env", lambda cfg: True)
    monkeypatch.setattr(stock_db, "quality_filter", lambda items, cfg, day: items)
    monkeypatch.setattr(core, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(store, "DIR", tmp_path / "store")
    monkeypatch.setattr(naver, "index", lambda headers=None, refresh=False: {})
    monkeypatch.setattr(core.dt, "datetime", Clock)
    monkeypatch.setattr(core, "_KRX_READY", [])
    monkeypatch.setattr(Clock, "at", dt.datetime(2026, 12, 22, 17, 0, tzinfo=core.KST))
    core.clear_cache()
    yield frames
    core.clear_cache()


def fill(frames, closes, vols, end=TODAY, code="000001"):
    """end 날에 끝나는 평일마다 한 줄씩 (closes, vols 는 과거 → 최신)."""
    d, days = end, []
    while len(days) < len(closes):
        if d.weekday() < 5:
            days.append(d)
        d -= dt.timedelta(days=1)
    prev = closes[0]
    for day, c, v in zip(reversed(days), closes, vols):
        frames.setdefault(day.strftime("%Y%m%d"), {})[code] = (prev, max(prev, c), min(prev, c), c, (c / prev - 1) * 100, v)
        prev = c


# ---------------------------------------------------------------- 손익비
def test_rr_depends_on_price():
    rr = [core.buy_plan(10000, 12000, c)["rr"] for c in (11500, 11200, 11000, 10500)]
    assert rr == [0.33, 0.67, 1.0, 3.0]
    assert core.buy_plan(10000, 12000, 9900)["rr"] is None        # 손절가 아래


def test_score_max_is_100():
    x = {"buy": {"state": "zone"}, "vol_mult": 9, "vol_dry": 10, "obv_keep": 100, "obv_slope": 6, "pct": 29, "after": 3}
    assert core.pullback_score(x)["score"] == 100


# ---------------------------------------------------------------- 장중 잠정
PB_CLOSE = [10000] * 13 + [12000, 11500, 11300]


@pytest.mark.parametrize("hour, prov", [(10, True), (17, False)])
def test_pullback_provisional(market, monkeypatch, hour, prov):
    monkeypatch.setattr(Clock, "at", dt.datetime(2026, 12, 22, hour, 0, tzinfo=core.KST))
    fill(market, PB_CLOSE, [100] * 13 + [1000, 300, 20])
    r = core.search({}, None, {"obv_keep": 0, "obv_slope": False})
    assert [x["code"] for x in r["items"]] == ["000001"]
    assert r["provisional"] is prov
    assert any(s.endswith("장중") for s in r["items"][0]["reasons"]) is prov


def test_provisional_result_is_recomputed_after_close(market, monkeypatch):
    fill(market, PB_CLOSE, [100] * 13 + [1000, 300, 20])
    monkeypatch.setattr(Clock, "at", dt.datetime(2026, 12, 22, 15, 55, tzinfo=core.KST))
    assert core.search({}, None, {})["provisional"]
    monkeypatch.setattr(Clock, "at", dt.datetime(2026, 12, 22, 16, 1, tzinfo=core.KST))
    r = core.search({}, None, {})
    assert not r["provisional"] and not r["cached"]


def test_no_prices_yet_is_not_provisional(market, monkeypatch):
    monkeypatch.setattr(Clock, "at", dt.datetime(2026, 12, 22, 8, 0, tzinfo=core.KST))
    fill(market, PB_CLOSE, [100] * 13 + [1000, 300, 20], end=dt.date(2026, 12, 21))
    assert core.search({}, None, {})["provisional"] is False


# ---------------------------------------------------------------- 과거 성적
BUY = {"buy1": 100, "buy2": 90, "stop": 80, "target": 120, "state": "wait"}


def bar(o, h, lo, c):
    return dict(open=o, high=h, low=lo, close=c)


@pytest.mark.parametrize("bars, result, ret, fills", [
    ([bar(105, 106, 99, 101), bar(101, 121, 100, 118)], "target", 20.0, 1),
    ([bar(105, 106, 88, 90), bar(90, 91, 79, 80)], "stop", -15.8, 3),           # 100·95·90 → 80
    ([bar(105, 106, 99, 101), bar(75, 78, 70, 72)], "stop", -25.0, 1),           # 갭 하락은 시가에
    ([bar(105, 106, 99, 101), bar(101, 125, 79, 110)], "stop", -15.8, 3),        # 같은 날 둘 다면 손절
    ([bar(105, 121, 99, 110), bar(110, 111, 105, 110)], "end", 10.0, 1),         # 산 날의 목표 도달은 안 셈
    ([bar(105, 121, 104, 119)], "missed", None, 0),
    ([bar(105, 110, 101, 105)], "nofill", None, 0),
    ([bar(97, 98, 96, 97), bar(97, 99, 96, 97)], "end", 0.0, 1),                 # 시가가 1차보다 낮으면 시가에
])
def test_simulate(bars, result, ret, fills):
    r = backtest.simulate(BUY, bars)
    assert (r["result"], r["ret"], r["fills"]) == (result, ret, fills)


def test_backtest_day(market):
    after = [11000, 11300, 12100, 12200, 12300]
    fill(market, PB_CLOSE + after, [100] * 13 + [1000, 300, 20] + [100] * 5)
    r = backtest.run_day({}, "pb", "2026-12-15", 5, {"obv_keep": 0, "obv_slope": False})
    assert [(x["code"], x["result"]) for x in r["items"]] == [("000001", "target")]
    assert backtest.run_day({}, "pb", "2026-12-13", 5, {})["holiday"]
    assert backtest.run_day({}, "pb", "2026-12-18", 5, {})["too_recent"]


def test_backtest_skips_split_adjusted(market):
    fill(market, [100, 100, 50], [1, 1, 1])
    ymd = TODAY.strftime("%Y%m%d")
    market[ymd]["000001"] = (50, 50, 50, 50, 0.0, 1)                # 2:1 액면분할: 등락률 0
    fwd = backtest.forward_days({}, "2026-12-21", 1)
    assert backtest.bars_after("000001", "KOSPI", 100, fwd) is None


# ---------------------------------------------------------------- 찜·메모 보관
def test_merge_latest_wins_and_keeps_deletes():
    a = {"stars": {"000001": {"t": 10, "on": True, "name": "가"}}, "memos": {"000001": {"t": 5, "text": "옛"}}}
    b = {"stars": {"000001": {"t": 20, "on": False}}, "memos": {"000001": {"t": 9, "text": "새"}, "bad": {"t": 1}}}
    for m in (store.merge(a, b), store.merge(b, a)):
        assert m["stars"]["000001"]["on"] is False
        assert {c: v["text"] for c, v in m["memos"].items()} == {"000001": "새"}


# ---------------------------------------------------------------- 서버·자동 조회
def test_server_and_daily(market, monkeypatch):
    from fastapi.testclient import TestClient
    fill(market, PB_CLOSE, [100] * 13 + [1000, 300, 20])
    c = TestClient(server.app)
    h = {"X-Token": "t"}
    assert c.post("/api/state", json={}).status_code == 401
    assert c.get("/api/cron/daily").status_code == 401
    assert c.get("/api/cron/daily", headers={"Authorization": "Bearer "}).status_code == 401
    doc = {"stars": {"000001": {"t": 1, "on": True, "name": "가짜1", "mode": "pb"}}, "memos": {}}
    assert c.post("/api/state", json=doc, headers=h).json()["stars"]["000001"]["on"] is True
    bars = [dict(time=f"2026-12-{d:02d}", open=p, high=p, low=p, close=p, volume=100.0)
            for d, p in zip(range(1, 23), [10000.0] * 19 + [12000.0, 11500.0, 11000.0])]
    monkeypatch.setattr(core, "_daily", lambda code, count, cfg: (bars, "가짜"))
    sent = []
    monkeypatch.setattr(daily, "channels", lambda cfg: [("시험", types.SimpleNamespace(send=sent.append))])
    monkeypatch.setenv("CRON_SECRET", "s")
    cron = {"Authorization": "Bearer s"}
    r = c.get("/api/cron/daily", headers=cron).json()
    assert r["notify"] == {"sent": ["시험"], "failed": []} and r["stars"] == 1
    assert "★ 찜" in sent[0] and "매수 구간" in sent[0]
    assert "skipped" in c.get("/api/cron/daily", headers=cron).json() and len(sent) == 1
    assert c.get("/api/daily", headers=h).json()["day"] == "2026-12-22"
    assert "skipped" in c.get("/api/daily", headers=h).json()["run"]          # 마지막 실행 기록


def test_blob_store_reads_newest_and_prunes(monkeypatch):
    files = {}
    fake = types.SimpleNamespace(
        put_blob=lambda p, body, **k: files.__setitem__(p, body),
        query_blobs=lambda prefix: [types.SimpleNamespace(pathname=p) for p in files if p.startswith(prefix)],
        get_blob=lambda p, access: types.SimpleNamespace(body=files[p]),
        delete_blob=lambda ps: [files.pop(p) for p in ps])
    monkeypatch.setenv("BLOB_READ_WRITE_TOKEN", "x")
    monkeypatch.setattr(store, "_blob", lambda headers: fake)
    assert store.load("state") is None
    for n in range(5):
        store.save("state", {"n": n})
    assert store.load("state") == {"n": 4} and len(files) == store.KEEP


def test_backtest_api(market):
    from fastapi.testclient import TestClient
    fill(market, PB_CLOSE, [100] * 13 + [1000, 300, 20])
    c, h = TestClient(server.app), {"X-Token": "t"}
    r = c.get("/api/backtest", params={"day": "2026-12-11", "mode": "ma5", "hold": "3", "obv_sig": "false"}, headers=h)
    assert r.status_code == 200, r.text


def test_ma5_rr_and_provisional_reason():
    b = ma5.plan(1000, 1040, 1200, False)
    assert b["rr"] == round((1200 - 1040) / (1040 - b["stop"]), 2)
