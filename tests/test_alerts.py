"""알림: 종목별로 끄기, 한 번만 보내고 모아 보여 주기, 추천이 끝났다는 소식 (가짜 시세)."""
import datetime as dt

import pytest

from test_webapp import PB_CLOSE, Channel, Clock, fill, market, store  # noqa: F401
from webapp import alerts, core, daily
from webapp.picks import ma5, record

VOLS = [100] * 13 + [1000, 300, 20]


@pytest.fixture
def world(market, monkeypatch):  # noqa: F811
    """now 의 값이 찜 종목(000001)의 마지막 시세. 급등 전 종가(손절가)는 10000원."""
    fill(market, PB_CLOSE, VOLS)
    ch, now = Channel(), {"day": 22, "price": 11100.0}

    def bars(code, count, cfg):
        days = [dt.date(2026, 11, 20) + dt.timedelta(days=k) for k in range(40)]
        days = [d for d in days if d <= dt.date(2026, 12, now["day"])]
        px = [10000.0] * (len(days) - 3) + [12000.0, 11900.0, now["price"]]
        return [dict(time=d.isoformat(), open=p, high=p, low=p, close=p, volume=100.0) for d, p in zip(days, px)], "가짜"
    monkeypatch.setattr(core, "_daily", bars)
    monkeypatch.setattr(alerts, "channels", lambda cfg: [("가", ch)])
    star()

    def at(h, m=0, day=22):
        now["day"] = day
        monkeypatch.setattr(Clock, "at", dt.datetime(2026, 12, day, h, m, tzinfo=core.KST))
        core.clear_cache()
    return ch, now, at


def star(**k):
    store.save("state", {"stars": {"000001": {"t": 1, "on": True, "name": "가짜1", "mode": "pb", "surge_day": "", **k}}, "memos": {}})


def test_muted_star_is_not_told(world):
    ch, _, at = world
    star(mute=True)
    at(10)
    assert "new" in alerts.watch({}) and ch.got == []
    at(17)
    daily.run({})
    assert "★ 찜" not in ch.got[0] and "추천이 끝난" not in ch.got[0]


def test_mute_is_kept_on_server():
    on = {"stars": {"000001": {"t": 5, "on": True, "mute": True}}}
    assert store.merge(on, {"stars": {"000001": {"t": 1, "on": True}}})["stars"]["000001"]["mute"] is True
    assert "mute" not in store.merge(on, {"stars": {"000001": {"t": 9, "on": True, "mute": False}}})["stars"]["000001"]


def test_repeats_are_collected_in_closing_message(world):
    ch, now, at = world
    for m, price in ((0, 11100.0), (15, 11800.0), (30, 11100.0), (45, 11800.0)):
        now["price"] = price
        at(10, m)
        alerts.watch({})
    now["price"] = 11100.0
    at(11)
    alerts.watch({})
    assert len(ch.got) == 1                                         # 세 번 들어왔지만 한 번만
    at(17)
    daily.run({})
    assert "★ 찜" not in ch.got[1] and "가짜1 10:00 알림 · 뒤로 2번 더 들어옴" in ch.got[1]


def test_ended_is_told_once(world):
    ch, now, at = world
    now["price"] = 9900.0
    at(17)
    daily.run({})
    assert "추천이 끝난 종목" in ch.got[0] and "가짜1 현재 9,900원 · 손절 10,000원" in ch.got[0]
    assert store.load("daily")["ended"][0]["code"] == "000001"
    told = store.load("ended")["told"]
    rows = [{"code": "000001", "name": "가짜1", "kind": "broken", "close": 9800, "buy": {"stop": 10000}, "surge_day": ""}]
    assert alerts.ended_rows(rows, store.load("state"), None, told, "2026-12-23")[0] == []         # 다음 날은 다시 안 보냄
    assert alerts.ended_rows([], {"stars": {}}, None, told, "2026-12-23")[1] == {}               # 찜에서 빼면 잊음


def test_ended_top3_pick(market):  # noqa: F811
    fill(market, PB_CLOSE + [9900], VOLS + [50])
    e = {"k": "top3", "day": "2026-12-21", "code": "000001", "name": "가짜1", "market": "KOSPI", "rank": 1, "score": 80, "close": 11300,
         "since": "s", "mk": None, "buy": {"buy1": 11200, "buy2": 11000, "stop": 10000, "target": 12000, "state": "wait"}, "bars": [], "r": {}, "m": {}, "res": None}
    doc = {**record.new_doc(), "items": [e]}
    record.follow(doc, {}, "2026-12-22", {})
    assert e["ended"] == "2026-12-22"
    rows = lambda state, day: alerts.ended_rows([], state, doc, {}, day)[0]  # noqa: E731
    assert [(r["code"], r["from"], r["close"]) for r in rows(None, "2026-12-22")] == [("000001", "2026-12-21", 9900)]
    assert rows(None, "2026-12-23") == [] and rows({"stars": {"000001": {"on": True, "mute": True}}}, "2026-12-22") == []


def test_retry_sends_only_what_was_missing(world, monkeypatch):
    ch, _, at = world
    real = ma5.search
    monkeypatch.setattr(ma5, "search", lambda *a: 1 / 0)
    at(17)
    daily.run({})
    monkeypatch.setattr(ma5, "search", real)
    daily.run({})
    assert "5일선 지지: 조회 실패" in ch.got[0] and "★ 찜" in ch.got[0]
    assert "빠졌던 것만" in ch.got[1] and "눌림목 1종목" not in ch.got[1] and "★ 찜" not in ch.got[1] and "5일선 지지" in ch.got[1]
    assert all(alerts.RISK_NOTE in t for t in ch.got)
