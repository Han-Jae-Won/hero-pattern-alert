"""네이버 증권에서 종목 분석 자료 받기: 테마·업종 순위, 뉴스, 재무, 수급, 검색 순위 (키 필요 없음).

공개 화면이 쓰는 비공식 주소라 예고 없이 바뀔 수 있다. 바뀌면 그 부분만 "자료를 받지 못했어요" 로 나온다.
종목이 어느 테마에 드는지 바로 알려 주는 주소가 없어서, 테마마다 종목 목록을 받아 거꾸로 찾는 표를 만들어 보관한다.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote

import stock_db
from webapp import core, store

NEW, MOBILE = "https://stock.naver.com/api", "https://m.stock.naver.com/api"
RANK_TTL = 300           # 순위는 5분
INDEX_DAYS = 7           # 테마별 종목 표는 일주일마다 새로 (장 마감 자동 조회 때)
INDEX_WORKERS = 8
MAX_THEMES = 5           # 화면에 보여 줄 테마 수
NEWS_PAGES = 5           # 한 쪽에 20건 (네이버 최대)
NEWS_SHOW = 6
FACTS = (("marketValue", "시가총액"), ("per", "PER"), ("pbr", "PBR"), ("dividendYieldRatio", "배당수익률"),
         ("foreignRate", "외국인 비율"))
ROWS = {"매출액": "sales", "영업이익": "op", "당기순이익": "net", "영업이익률": "opm", "ROE": "roe", "부채비율": "debt"}
ALERTS = {"01": "투자주의", "02": "투자경고", "03": "투자위험"}
_MEM: dict = {}
_INDEX: dict = {}
_INDEX_LOCK = threading.Lock()


def _json(url: str, timeout: float = 12):
    return json.loads(core.http_get(url, timeout=timeout))


def _num(v) -> float | None:
    """'2,677' → 2677.0, '-'·'N/A'·없음 → None"""
    try:
        return float(re.sub(r"[,+%\s]", "", str(v)))
    except ValueError:
        return None


def _mem(key: str, fn):
    hit = _MEM.get(key)
    if hit and time.time() - hit[0] < RANK_TTL:
        return hit[1]
    v = fn()
    _MEM[key] = (time.time(), v)
    return v


def _pages(path: str) -> list[dict]:
    out, cursor = [], None
    for _ in range(10):
        d = _json(f"{NEW}/{path}" + (f"&cursor={quote(cursor, safe='')}" if cursor else ""))
        out += d["items"]
        cursor = d.get("cursor")
        if not d.get("hasNext") or not cursor:
            break
    return out


# ------------------------------------------------------------------ 테마·업종
def ranking(kind: str, period: str) -> dict[str, dict]:
    """코드 → 순위 한 줄. kind: themes·industries, period: daily·weekly·monthly (등락률 높은 순)."""
    return _mem(f"{kind}/{period}", lambda: {str(x["code"]): x for x in _pages(
        f"stockSecurity/rankings/v2/domestic/{kind}?sortType=changeRate&size=100&period={period}")})


def _members(no: str) -> list[str]:
    return [x["itemCode"] for x in _pages(f"domestic/market/theme/{no}/stocklist?sortType=marketCap&sortDirection=desc&size=100")]


def build_index() -> dict:
    """{"at": 만든 때, "codes": {종목코드: [테마 번호]}}. 테마 하나라도 못 받으면 저장하지 않게 오류를 낸다."""
    nos = list(ranking("themes", "daily"))
    if not nos:
        raise stock_db.SurgeError("테마 목록이 비어 있습니다")
    codes: dict[str, list] = {}
    with ThreadPoolExecutor(INDEX_WORKERS) as ex:
        for no, members in zip(nos, ex.map(_members, nos)):
            for c in members:
                codes.setdefault(c, []).append(no)
    return {"at": time.time(), "codes": codes}


def index(headers=None, refresh: bool = False) -> dict:
    """테마별 종목 표. refresh 면 오래된 것을 새로 만든다 (못 만들면 있던 것을 그대로)."""
    with _INDEX_LOCK:
        if not _INDEX and store.available():
            try:
                _INDEX.update(store.load("themes", headers) or {})
            except Exception as e:
                logging.warning("테마 표 읽기 실패: %s", e)
        if _INDEX and not (refresh and time.time() - _INDEX["at"] > INDEX_DAYS * 86400):
            return _INDEX
        try:
            new = build_index()
        except Exception:
            if _INDEX:
                logging.exception("테마 표를 새로 만들지 못해 있던 것을 씁니다")
                return _INDEX
            raise
        _INDEX.clear()
        _INDEX.update(new)
        if store.available():
            try:
                store.save("themes", new, headers)
            except Exception as e:
                logging.warning("테마 표 저장 실패: %s", e)
        return _INDEX


def themes(code: str, headers=None) -> dict:
    """종목이 든 테마를 최근 한 달 많이 오른 순서로."""
    nos = index(headers)["codes"].get(code, [])
    if not nos:
        return {"themes": [], "count": 0}
    day, week, month = (ranking("themes", p) for p in ("daily", "weekly", "monthly"))
    out = []
    for no in nos:
        d, w, m = day.get(no), week.get(no), month.get(no)
        if not d:
            continue
        out.append({"no": no, "name": d["name"], "pct": _num(d["changeRate"]), "w1": w and _num(w["changeRate"]),
                    "m1": m and _num(m["changeRate"]), "rank": w and int(w["ranking"]), "total": len(week),
                    "leaders": [{"code": s["code"], "name": s["name"], "pct": _num(s["value"])}
                                for s in (d.get("topByChangeRate") or [])[:3]]})
    out.sort(key=lambda t: -(t["m1"] if t["m1"] is not None else -999))
    return {"themes": out[:MAX_THEMES], "count": len(out)}


def industry(no: str) -> dict | None:
    d = ranking("industries", "daily").get(str(no))
    m = ranking("industries", "monthly").get(str(no))
    return {"name": d["name"], "pct": _num(d["changeRate"]), "m1": m and _num(m["changeRate"])} if d else None


# ------------------------------------------------------------------ 뉴스
def _article(x: dict) -> dict:
    t = str(x.get("datetime") or "")
    return {"title": x["title"], "press": x.get("officeName") or "", "at": f"{t[4:6]}/{t[6:8]} {t[8:10]}:{t[10:12]}" if len(t) >= 12 else "",
            "url": f"https://n.news.naver.com/mnews/article/{x['officeId']}/{x['articleId']}"}


def _plain(s: str) -> str:
    return re.sub(r"\s+", "", s).upper()


def _news_page(code: str, page: int) -> dict:
    return _json(f"{NEW}/domestic/detail/news?itemCode={code}&page={page}&pageSize=20")


def news(code: str, name: str, days: int, enough: int = 0) -> dict:
    """종목 뉴스. 시황 기사도 섞여 오므로, 제목이나 앞부분에 종목명이 나온 기사만 세고 제목에 나온 것을 먼저 보여 준다.
    enough 를 주면 첫 쪽만으로 그 건수가 차거나 기간이 끝날 때 나머지 쪽은 받지 않는다 (순위 매길 때)."""
    if enough:
        first = _news_page(code, 1)
        got = _count_news([first], name, days)
        if got["recent"] >= enough or not got["more"]:
            return got
        with ThreadPoolExecutor(NEWS_PAGES - 1) as ex:
            return _count_news([first, *ex.map(lambda p: _news_page(code, p), range(2, NEWS_PAGES + 1))], name, days)
    with ThreadPoolExecutor(NEWS_PAGES) as ex:
        return _count_news(list(ex.map(lambda p: _news_page(code, p), range(1, NEWS_PAGES + 1))), name, days)


def _count_news(pages: list[dict], name: str, days: int) -> dict:
    got = {}                # 받는 사이 새 기사가 들어와 겹친 것은 한 번만
    for d in pages:
        for c in d.get("clusters") or []:
            if c.get("items"):
                got.setdefault((c["items"][0]["officeId"], c["items"][0]["articleId"]), c["items"][0])
    arts = list(got.values())
    since = (dt.datetime.now(core.KST) - dt.timedelta(days=days)).strftime("%Y%m%d%H%M")
    key = _plain(name)
    title = [x for x in arts if key and key in _plain(x["title"])]
    body = [x for x in arts if key and x not in title and key in _plain(x.get("body") or "")]
    recent = sum(str(x.get("datetime") or "") >= since for x in title + body)
    rest = [x for x in arts if x not in title and x not in body]
    # 받은 기사가 모두 기간 안이면 더 있을 수 있음
    more = bool(arts) and str(arts[-1].get("datetime") or "") >= since and int(pages[0].get("total") or 0) > len(arts)
    return {"items": [_article(x) for x in (title + body + rest)[:NEWS_SHOW]], "recent": recent, "more": more,
            "titles": [x["title"] for x in title if str(x.get("datetime") or "") >= since]}


def theme_news(theme: str) -> dict:
    """테마 이름으로 찾은 뉴스. 괄호 안 설명은 빼고 찾는다: 보안주(정보) → 보안주"""
    q = re.sub(r"\(.*?\)", "", theme).split("/")[0].strip() or theme
    d = _json(f"{NEW}/domestic/news/search?query={quote(q)}&page=1&pageSize=20")
    arts = d.get("items") or []
    arts.sort(key=lambda x: _plain(q) not in _plain(x["title"]))
    return {"query": q, "items": [_article(x) for x in arts[:4]]}


# ------------------------------------------------------------------ 재무·수급·검색
def finance(code: str) -> list[dict]:
    """연간 실적 (과거 → 최신, 금액은 억원). est 는 증권사 추정치."""
    info = (_json(f"{MOBILE}/stock/{code}/finance/annual") or {}).get("financeInfo") or {}
    rows = {ROWS[r["title"]]: r["columns"] for r in info.get("rowList") or [] if r["title"] in ROWS}
    out = []
    for t in info.get("trTitleList") or []:
        x = {k: _num((c.get(t["key"]) or {}).get("value")) for k, c in rows.items()}
        if any(v is not None for v in x.values()):
            out.append({"title": t["title"].rstrip("."), "est": t.get("isConsensus") == "Y", **x})
    return out


def summary(code: str, with_industry: bool = True) -> dict:
    """시가총액·PER 같은 값, 업종(with_industry), 최근 5거래일 외국인·기관 순매수 (억원, 그날 종가로 계산)."""
    d = _json(f"{MOBILE}/stock/{code}/integration")
    info = {x["code"]: x["value"] for x in d.get("totalInfos") or []}
    flow = {"days": 0, "foreign": 0.0, "organ": 0.0}
    for x in (d.get("dealTrendInfos") or [])[:5]:
        p, f, o = (_num(x.get(k)) for k in ("closePrice", "foreignerPureBuyQuant", "organPureBuyQuant"))
        if None in (p, f, o):
            continue
        flow["days"] += 1
        flow["foreign"] += p * f / 1e8
        flow["organ"] += p * o / 1e8
    ind = None
    if with_industry and d.get("industryCode"):
        try:
            ind = industry(d["industryCode"])
        except Exception as e:
            logging.warning("업종 순위 실패: %s", e)
    flow = {**flow, "foreign": round(flow["foreign"], 1), "organ": round(flow["organ"], 1)}
    return {"facts": [{"name": n, "value": info[k]} for k, n in FACTS if info.get(k) not in (None, "", "N/A", "-")],
            "flow": flow, "industry": ind}


def alert(code: str) -> str:
    """거래소 시장경보 (투자주의·경고·위험)와 거래정지. 없으면 빈 글자."""
    d = _json(f"{NEW}/domestic/detail/{code}/detail?codeType=KRX")
    return "거래정지" if d.get("tradeStopYn") == "Y" else ALERTS.get(str(d.get("marketAlertType") or ""), "")


def search_rank(code: str) -> dict:
    """네이버 증권 인기 종목 100위 안의 순위."""
    items = _mem("popular", lambda: _json(f"{NEW}/stockSecurity/aggregate/domesticStock?type=popular&exchangeType=KRX&size=100")["items"])
    if not items:
        raise stock_db.SurgeError("인기 종목 목록이 비어 있습니다")
    return {"rank": next((int(x["ranking"]) for x in items if x["itemCode"] == code), None), "total": len(items)}
