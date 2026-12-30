"""종목 분석: 네이버 자료 읽기와 주목도·재무 조건 (가짜 응답, 인터넷 필요 없음)."""
import datetime as dt
import json

import pytest
from test_webapp import Clock  # noqa: F401  (WEBAPP_TOKEN 도 여기서 정해짐)

from webapp import analyze, core, naver, server, signals, store


def theme(no, name, rank, pct):
    return {"code": no, "name": name, "ranking": str(rank), "changeRate": pct,
            "topByChangeRate": [{"code": "000009", "name": "대장", "value": "9.9"}]}


def article(k, title, when, body=""):
    return {"officeId": "001", "articleId": f"{k:010d}", "officeName": "가짜일보", "datetime": when, "title": title, "body": body}


@pytest.fixture
def web(monkeypatch, tmp_path):
    """네이버 주소마다 돌려줄 응답. 값이 예외면 그 주소는 실패."""
    arts = [article(k, f"가짜전자 소식 {k}", "202612231000") for k in range(6)] + [article(7, "코스피 마감", "202612231000", "시황")] + \
        [article(8, "가짜전자 옛 소식", "202612011000")]
    pages = {
        "rankings/v2/domestic/themes?sortType=changeRate&size=100&period=daily": {"hasNext": False, "items": [theme("1", "보안주(정보)", 2, "1.5"), theme("2", "반도체", 1, "3")]},
        "rankings/v2/domestic/themes?sortType=changeRate&size=100&period=weekly": {"hasNext": False, "items": [theme("1", "보안주(정보)", 1, "7"), theme("2", "반도체", 2, "-1")]},
        "rankings/v2/domestic/themes?sortType=changeRate&size=100&period=monthly": {"hasNext": False, "items": [theme("1", "보안주(정보)", 1, "60"), theme("2", "반도체", 2, "5")]},
        "rankings/v2/domestic/industries": {"hasNext": False, "items": [theme("287", "소프트웨어", 1, "2")]},
        "theme/1/stocklist": {"hasNext": False, "items": [{"itemCode": "000001"}]},
        "cursor=b%3D": {"hasNext": False, "items": [{"itemCode": "000001"}]},
        "theme/2/stocklist": {"hasNext": True, "cursor": "b=", "items": [{"itemCode": "000002"}]},
        "detail/news": {"total": "8", "clusters": [{"items": [a]} for a in arts]},
        "news/search": {"items": [article(20, "증시 마감", "202612231000"), article(21, "보안주 강세", "202612221000")]},
        "finance/annual": {"financeInfo": {"trTitleList": [{"key": k, "title": f"{k[:4]}.12.", "isConsensus": c} for k, c in (("202412", "N"), ("202512", "N"), ("202612", "Y"))],
                                           "rowList": [{"title": t, "columns": {k: {"value": v} for k, v in zip(("202412", "202512", "202612"), vs)}}
                                                       for t, vs in (("매출액", ("1,000", "1,200", "1,500")), ("영업이익", ("-50", "80", "-")), ("부채비율", ("90", "250", "-")), ("유보율", ("1", "2", "3")))]}},
        "integration": {"industryCode": "287", "totalInfos": [{"code": "per", "value": "12.3배"}, {"code": "pbr", "value": "N/A"}],
                        "dealTrendInfos": [{"closePrice": "10,000", "foreignerPureBuyQuant": "+30,000", "organPureBuyQuant": "-10,000"}] * 6},
        "detail?codeType": {"marketAlertType": "01", "tradeStopYn": "N"},
        "type=popular": {"items": [{"itemCode": "000009", "ranking": "1"}, {"itemCode": "000001", "ranking": "2"}]},
    }

    def get(url, timeout=15):
        for k in sorted(pages, key=len, reverse=True):
            if k in url and not (k.startswith("theme/") and "cursor=" in url):
                if isinstance(pages[k], Exception):
                    raise pages[k]
                return json.dumps(pages[k]).encode()
        raise AssertionError(url)
    monkeypatch.setattr(core, "http_get", get)
    monkeypatch.setattr(store, "DIR", tmp_path / "store")
    monkeypatch.setattr(core.dt, "datetime", Clock)
    monkeypatch.setattr(Clock, "at", dt.datetime(2026, 12, 24, 10, 0, tzinfo=core.KST))
    monkeypatch.setattr(core, "daily", lambda code, count, cfg: (BARS, "가짜"))
    for mem in (naver._MEM, naver._INDEX, analyze._CACHE):
        mem.clear()
    yield pages
    for mem in (naver._MEM, naver._INDEX, analyze._CACHE):
        mem.clear()


BARS = [dict(time=f"d{k:03d}", open=1000 + k, high=1000 + k, low=1000 + k, close=1000 + k, volume=3e7 if k >= 95 else 1e7) for k in range(100)]


def test_all_parts(web):
    r = analyze.run("000001", {}, "가짜전자")
    assert r["failed"] == [] and r["alert"] == "투자주의" and r["industry"] == {"name": "소프트웨어", "pct": 2.0, "m1": 2.0}
    assert [t["name"] for t in r["themes"]["themes"]] == ["보안주(정보)", "반도체"]        # 한 달 많이 오른 순, 둘째 쪽 종목도
    assert r["theme_news"]["query"] == "보안주" and r["theme_news"]["items"][0]["title"] == "보안주 강세"
    assert r["news"]["recent"] == 6 and not r["news"]["more"]                           # 시황·옛 기사는 세지 않음
    assert r["news"]["items"][0]["url"] == "https://n.news.naver.com/mnews/article/001/0000000000"
    assert r["flow"] == {"days": 5, "foreign": 15.0, "organ": -5.0}
    assert r["finance"]["facts"] == [{"name": "PER", "value": "12.3배"}]
    assert r["trend"]["state"] == "up" and r["trend"]["value_mult"] == 3.0
    a = r["attention"]
    assert a["level"] == "high" and (a["met"], a["seen"]) == (5, 6)       # 테마가 둘뿐이라 1위도 상위 20% 는 아님


def test_finance_uses_confirmed_year(web):
    rows = naver.finance("000001")
    assert [x["est"] for x in rows] == [False, False, True] and rows[2]["op"] is None
    c = {x["name"]: x for x in analyze.finance_checks(rows)}
    assert c["매출 늘어남"]["ok"] and "+20%" in c["매출 늘어남"]["now"]
    assert c["영업이익 늘어남"]["ok"] and "%" not in c["영업이익 늘어남"]["now"]              # 적자에서 흑자는 % 를 안 씀
    assert not c["부채비율"]["ok"] and "순이익 흑자" not in c
    assert analyze.finance_checks([]) == []


def test_part_failure_is_not_counted(web):
    web["type=popular"] = web["detail/news"] = OSError("막힘")
    r = analyze.run("000001", {}, "가짜전자")
    assert set(r["failed"]) == {"news", "search"} and r["news"] is None
    a = r["attention"]
    assert a["seen"] == 4 and [c["name"] for c in a["conds"] if c["ok"] is None] == ["검색 순위", "뉴스"]
    web["type=popular"] = {"items": [{"itemCode": "000009", "ranking": "1"}]}
    assert analyze.run("000001", {}, "가짜전자")["failed"] == ["news"]      # 실패한 결과는 기억하지 않음


def test_index_is_kept_and_refreshed(web, monkeypatch):
    first = naver.index()["at"]
    naver._INDEX.clear()
    monkeypatch.setattr(naver, "build_index", lambda: pytest.fail("보관한 표를 써야 함"))
    assert naver.index()["at"] == first and naver.index(refresh=True)["at"] == first
    naver._INDEX["at"] = first - 8 * 86400

    def broken():
        raise OSError("막힘")
    monkeypatch.setattr(naver, "build_index", broken)
    assert naver.index(refresh=True)["codes"]                                # 못 만들면 있던 것
    monkeypatch.setattr(naver, "build_index", lambda: {"at": first + 1, "codes": {}})
    assert naver.index(refresh=True)["at"] == first + 1


def test_signals(web, monkeypatch):
    """순위에 넣는 네 가지: 뉴스·테마는 주목도에서 두 번 세지 않고, 못 받은 항목은 절반."""
    signals._CACHE.clear()
    signals._FIN.clear()
    s = signals.load([{"code": "000001", "name": "가짜전자"}, {"code": "../x"}], {})["000001"]
    assert s["attention"] == {"pt": 10.0, "level": "high", "met": 5, "seen": 6}         # 검색·거래대금·수급·최고가 넷 다 맞음
    assert (s["theme"]["pt"], s["theme"]["rank"], s["theme"]["trend"]) == (7, 1, "up")      # 테마 둘 중 1위 = 상위 절반 3 + 상승 4
    assert (s["news"]["pt"], s["news"]["recent"], s["alert"]) == (10, 6, "투자주의")
    assert (s["finance"]["met"], s["finance"]["seen"]) == (3, 4) and s["finance"]["bad"] == ["부채비율"]
    assert s["add"] == 34.5
    signals._CACHE.clear()
    signals._FIN.clear()
    web["detail/news"] = web["finance/annual"] = OSError("막힘")
    s = signals.load([{"code": "000001", "name": "가짜전자"}], {})["000001"]
    assert s["news"]["pt"] is None and s["finance"]["pt"] is None and s["add"] == 27 and not signals._CACHE


def test_bad_news_title():
    assert signals.bad_title(["가짜전자 신제품", "가짜전자 대표 횡령 혐의"]) == "가짜전자 대표 횡령 혐의"
    assert signals.bad_title(["가짜전자 유상증자 철회", "가짜전자 상장폐지 우려 해소"]) == ""


def test_attach_reranks_without_touching_original():
    res = {"day": "d", "items": [{"code": "1", "score": 90, "rank": 1}, {"code": "2", "score": 80, "rank": 2}, {"code": "3", "score": 70, "rank": 3}]}
    out = signals.attach(res, {"1": {"add": 5}, "2": {"add": 35}})
    assert [(x["code"], x["score"], x["base_score"], x["rank"]) for x in out["items"]] == [("2", 83.0, 80, 1), ("3", 62.0, 70, 2), ("1", 59.0, 90, 3)]
    assert res["items"][0]["score"] == 90 and [x["score"] for x in signals.attach(out, {"1": {"add": 5}, "2": {"add": 35}})["items"]] == [83.0, 62.0, 59.0]
    assert signals.attach(res, {}) is res


def test_bad_code_and_route():
    with pytest.raises(ValueError):
        analyze.run("../etc", {})
    assert any(getattr(r, "path", "") == "/api/analyze/{code}" for r in server.app.routes)
