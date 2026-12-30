"""직접 입력한 종목 확인: 전 종목 조회와 판정이 같은지 (가짜 시세)."""
import random

import pytest

from test_webapp import PB_CLOSE, fill, market  # noqa: F401
import stock_db
from webapp import core, server
from webapp.picks import check, ma5, pullback


def bars_of(frames, code):
    return [dict(time=f"{d[:4]}-{d[4:6]}-{d[6:]}", open=r[0], high=r[1], low=r[2], close=r[3], volume=float(r[5]))
            for d, rows in sorted(frames.items()) if (r := rows.get(code))]


@pytest.fixture
def one(market, monkeypatch):  # noqa: F811
    monkeypatch.setattr(core, "_daily", lambda code, count, cfg: (bars_of(market, code), "가짜"))
    monkeypatch.setattr(core, "stock_name", lambda code, cfg: "가짜" + code[-1])
    monkeypatch.setattr(check, "_market_of", lambda code: "KOSPI")          # 가짜 시장은 KOSPI 하나 (test_webapp 의 market)
    monkeypatch.setattr(stock_db, "managed_codes", lambda cfg: set())
    monkeypatch.setattr(stock_db, "deficit_codes", lambda cfg, day: set())
    return market


PB_SETS = [{}, {"obv_keep": 0.7, "obv_slope": False, "vol_mult": 2.0, "vol_dry": 0.5, "max_days_after": 10, "days": 15},
           {"vol_mult": 0.0, "vol_dry": 0.0, "obv_keep": 0.0, "obv_slope": False, "min_days_after": 1, "drop_min": 3.0}]
MA_SETS = [{}, {"hold": 3, "rise_days": 2, "gap_max": 7.0, "touch_min": 0, "max_day": 0.0, "value_min": 0.0,
                "above_ma20": False, "obv_sig": False}, {"vol_max": 1.0, "value_min": 0.0}]


def test_same_verdict_as_search(one):
    rnd = random.Random(7)
    codes = [f"{k:06d}" for k in range(1, 401)]
    for k, code in enumerate(codes):
        closes, vols = [10000], [100000]
        surge = rnd.randint(18, 28)
        for d in range(1, 30):
            up = rnd.uniform(1.14, 1.29) if k % 2 and d == surge else rnd.uniform(0.965, 1.03) if k % 2 else rnd.uniform(0.995, 1.02)
            closes.append(round(closes[-1] * up))
            vols.append(rnd.randint(500000, 900000) if k % 2 and d == surge else rnd.randint(50000, 300000))
        fill(one, closes, vols, code=code)
    for kind, sets, search in (("pb", PB_SETS, pullback.search), ("ma5", MA_SETS, ma5.search)):
        for over in sets:
            want = {x["code"] for x in search({}, None, over)["items"]}
            got = {c for c in codes if check.run(c, {}, over)[kind]["match"]}
            assert want and got == want, (kind, over)


def test_no_surge_says_so(one):
    fill(one, [10000 + k * 10 for k in range(30)], [1000] * 30)
    r = check.run("000001", {})
    assert not r["pb"]["match"] and [c["name"] for c in r["pb"]["conds"]] == ["급등"]
    assert "가장 많이 오른 날" in r["pb"]["conds"][0]["now"]


def test_excluded_reasons(one, monkeypatch):
    fill(one, PB_CLOSE, [100] * 13 + [1000, 300, 20])
    over = {"obv_keep": 0.0, "obv_slope": False}
    monkeypatch.setattr(stock_db, "managed_codes", lambda cfg: {"000001"})

    def fail(cfg, day):
        raise RuntimeError("막힘")
    monkeypatch.setattr(stock_db, "deficit_codes", fail)
    r = check.run("000001", {}, over)
    assert r["pb"]["match"] and r["excluded"] == ["관리종목"] and r["unknown"] == ["적자"]


def test_other_market_is_excluded(one, monkeypatch):
    fill(one, PB_CLOSE, [100] * 13 + [1000, 300, 20])
    monkeypatch.setattr(core, "markets", lambda cfg: ["KOSDAQ"])
    r = check.run("000001", {})
    assert r["market"] == "KOSPI" and r["excluded"] == ["코스피 종목"]
    monkeypatch.setattr(check, "_market_of", lambda code: "")
    r = check.run("000001", {})
    assert r["excluded"] == [] and r["unknown"] == ["코스피"]


def test_find(monkeypatch):
    items = [{"code": "005930", "name": "삼성전자", "market": "KOSPI"}, {"code": "005935", "name": "삼성전자우", "market": "KOSPI"}]
    monkeypatch.setattr(check, "_naver_find", lambda q: items)
    assert [x["code"] for x in check.find("삼성", {})] == ["005930", "005935"]
    assert [x["code"] for x in check.find(" 삼성 전자 ", {})] == ["005930"]
    assert check.find("0001a0", {})[0]["code"] == "0001A0"

    def down(*a):
        raise OSError("막힘")
    monkeypatch.setattr(check, "_naver_find", down)
    monkeypatch.setitem(check._LISTED, "day", core._today_kst().isoformat())
    monkeypatch.setitem(check._LISTED, "rows", items)
    assert check.find("전자우", {})[0]["code"] == "005935"
    monkeypatch.setattr(check, "_krx_find", down)
    with pytest.raises(stock_db.SurgeError):
        check.find("삼성", {})


def test_naver_find_keeps_domestic(monkeypatch):
    raw = ('{"items":[{"code":"005930","name":"삼성전자","typeCode":"KOSPI","nationCode":"KOR"},'
           '{"code":"SSNLF","name":"Samsung","typeCode":"OTC","nationCode":"USA"}]}').encode()
    monkeypatch.setattr(stock_db, "_get", lambda url, timeout=15: raw)
    assert check._naver_find("삼성") == [{"code": "005930", "name": "삼성전자", "market": "KOSPI"}]


def test_api(one):
    from fastapi.testclient import TestClient
    fill(one, [10000] * 10 + PB_CLOSE, [100] * 23 + [1000, 300, 20])
    c, h = TestClient(server.app), {"X-Token": "t"}
    assert c.get("/api/check", params={"q": "000001"}).status_code == 401
    assert c.get("/api/check", params={"q": " "}, headers=h).status_code == 400
    r = c.get("/api/check", params={"q": "000001", "obv_keep": "0", "obv_slope": "false", "hold": "3"}, headers=h).json()
    assert r["pb"]["match"] and r["name"] == "가짜1" and r["pb"]["surge_day"] == "2026-12-18"
    assert not any(x["name"] == "OBV 유지" for x in r["pb"]["conds"])
    assert r["ma5"]["conds"][0]["need"] == "3일 이상"


def test_find_api(one, monkeypatch):
    """매매 일지에서 종목 고르기: 이름은 후보로, 코드는 이름을 채워서, 없는 코드는 빈 목록."""
    from fastapi.testclient import TestClient
    c, h = TestClient(server.app), {"X-Token": "t"}
    assert c.get("/api/find", params={"q": "가"}).status_code == 401
    assert c.get("/api/find", params={"q": " "}, headers=h).status_code == 400
    monkeypatch.setattr(check, "_naver_find", lambda q: [{"code": "000001", "name": "가나", "market": ""}, {"code": "000002", "name": "가다", "market": ""}])
    assert [x["code"] for x in c.get("/api/find", params={"q": "가"}, headers=h).json()["items"]] == ["000001", "000002"]
    monkeypatch.setattr(core, "stock_name", lambda code, cfg: {"000001": "가나"}.get(code, ""))
    assert c.get("/api/find", params={"q": "000001"}, headers=h).json() == {"items": [{"code": "000001", "name": "가나"}]}
    assert c.get("/api/find", params={"q": "999999"}, headers=h).json() == {"items": []}
