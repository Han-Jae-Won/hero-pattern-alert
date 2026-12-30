"""순위에 넣는 네 가지: 주목도, 테마·트렌드, 뉴스, 재무.

추천 점수(100) = 검색기 점수 60% + 네 가지 10점씩 40. 확인하지 못한 항목은 절반(5점)으로 둔다.
비율과 기준은 임의로 정한 값이라 수익과 관계있는지 아직 모른다 (추천 성적표에 add 로 따로 적어 나중에 비교).
전 종목 조회와 따로 돌린다: 조회 결과가 먼저 나오고, 나온 종목만 네이버에서 받아 순위를 고친다.
[분석] 창과 같은 자료·기준(analyze.py, naver.py)을 쓰되 순위에 필요한 것만 받는다.
"""
from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor

from webapp import analyze, core, naver
from webapp.fields import is_code

BASE = 0.6               # 검색기 점수의 비율
PART, UNKNOWN = 10, 5    # 항목마다 만점, 확인하지 못했을 때
MAX = 60                 # 한 번에 확인할 종목 수 (검색기 점수가 높은 순)
STOCKS, REQUESTS = 6, 10     # 동시에 확인할 종목 수, 동시에 보낼 요청 수 (너무 많으면 네이버가 끊음)
TTL = 1800
FIN_TTL = 86400          # 재무는 하루 동안 그대로 씀
OWN = ("뉴스", "강한 테마")     # 주목도 조건 여섯 가운데 따로 점수를 주는 둘 (두 번 세지 않게 뺌)
# 제목에 있으면 기사가 많아도 좋은 관심으로 보지 않는 말
BAD_NEWS = ("횡령", "배임", "상장폐지", "거래정지", "의견거절", "감사의견", "불성실공시", "유상증자", "관리종목", "회생절차", "분식회계", "부도")
BAD_OVER = ("무혐의", "해소", "철회", "거래재개", "거래 재개", "벗어나", "무죄")
_CACHE: dict = {}
_FIN: dict = {}


def _share(conds: list[dict]) -> tuple[int, int]:
    seen = [c["ok"] for c in conds if c["ok"] is not None]
    return sum(seen), len(seen)


def bad_title(titles: list[str]) -> str:
    return next((t for t in titles if any(w in t for w in BAD_NEWS) and not any(w in t for w in BAD_OVER)), "")


def points(tr: dict | None, th: dict | None, news: dict | None, fin: list[dict] | None, flow: dict | None, search: dict | None) -> dict:
    """받은 자료 → 항목별 점수(pt, 확인하지 못했으면 None)와 화면에 보여 줄 값."""
    att = analyze.attention(tr, th, news, flow, search)
    met, seen = _share([c for c in att["conds"] if c["name"] not in OWN])
    out = {"attention": {"pt": round(PART * met / seen, 1) if seen >= 2 else None, "level": att["level"], "met": att["met"], "seen": att["seen"]}}

    # 테마 6 (1주 상승률 상위 20% 6, 상위 절반 3) + 주가 흐름 4 (상승 4, 섞임 2)
    ranked = [t for t in (th or {}).get("themes") or [] if t.get("rank")]
    best = min(ranked, key=lambda t: t["rank"]) if ranked else None
    top = best and best["rank"] / best["total"] * 100
    s_theme = None if th is None else 6 if best and top <= analyze.THEME_TOP else 3 if best and top <= 50 else 0
    s_trend = {"up": 4, "flat": 2, "down": 0}[tr["state"]] if tr else None
    out["theme"] = {"pt": None if s_theme is None and s_trend is None else (3 if s_theme is None else s_theme) + (2 if s_trend is None else s_trend),
                    "name": best and best["name"], "rank": best and best["rank"], "total": best and best["total"],
                    "known": th is not None, "trend": tr and tr["state"]}

    bad = bad_title(news["titles"]) if news else ""
    out["news"] = {"pt": None if news is None else 0 if bad else PART if news["recent"] >= analyze.NEWS_MIN else 5 if news["recent"] else 0,
                   "recent": news and news["recent"], "more": bool(news and news["more"]), "bad": bad}

    checks = analyze.finance_checks(fin or [])
    met, seen = _share(checks)
    out["finance"] = {"pt": round(PART * met / seen, 1) if seen else None, "met": met, "seen": seen,
                      "bad": [c["name"] for c in checks if c["ok"] is False]}
    out["add"] = round(sum(UNKNOWN if v["pt"] is None else v["pt"] for v in out.values()), 1)
    return out


def _finance(code: str) -> list[dict]:
    hit = _FIN.get(code)
    if hit and time.time() - hit[0] < FIN_TTL:
        return hit[1]
    rows = naver.finance(code)
    _FIN[code] = (time.time(), rows)
    return rows


def _one(code: str, name: str, cfg: dict | None, headers, pool: ThreadPoolExecutor) -> dict | None:
    jobs = {"bars": lambda: core.daily(code, analyze.BARS, cfg)[0], "themes": lambda: naver.themes(code, headers),
            "news": lambda: naver.news(code, name or core.stock_name(code, cfg), analyze.NEWS_DAYS, enough=analyze.NEWS_MIN),
            "finance": lambda: _finance(code), "flow": lambda: naver.summary(code, with_industry=False)["flow"],
            "search": lambda: naver.search_rank(code), "alert": lambda: naver.alert(code)}
    got, failed = {}, []
    for k, f in {k: pool.submit(fn) for k, fn in jobs.items()}.items():
        try:
            got[k] = f.result()
        except Exception as e:
            logging.warning("순위 자료(%s %s) 실패: %s", code, k, e)
            got[k] = None
            failed.append(k)
    if not any(got[k] is not None for k in ("bars", "news", "finance", "flow")):
        return None
    sig = {"at": core.now_text(), **points(got["bars"] and analyze.trend(got["bars"]), got["themes"], got["news"], got["finance"], got["flow"], got["search"]),
           "alert": got["alert"] or ""}
    if not failed:
        _CACHE[code] = (time.time(), sig)
    return sig


def load(items: list[dict], cfg: dict | None, headers=None) -> dict[str, dict]:
    """{종목코드: 네 가지}. 하나도 받지 못한 종목은 빠진다. items 는 앞에서부터 MAX 개까지."""
    todo, out = {}, {}
    for x in items:
        code = str(x.get("code") or "")
        if not is_code(code) or code in out or code in todo or len(out) + len(todo) >= MAX:
            continue
        hit = _CACHE.get(code)
        if hit and time.time() - hit[0] < TTL:
            out[code] = hit[1]
        else:
            todo[code] = str(x.get("name") or "")[:40]
    if not todo:
        return out
    if len(_CACHE) > 1000:
        _CACHE.clear()
    if len(_FIN) > 3000:
        _FIN.clear()

    def quiet(fn):
        try:
            fn()
        except Exception as e:
            logging.warning("순위 공통 자료 실패: %s", e)
    # 모든 종목이 같이 쓰는 순위표를 먼저 한 번씩 (종목마다 따로 받지 않게)
    shared = [lambda: naver.index(headers), lambda: naver.search_rank(""), *(lambda p=p: naver.ranking("themes", p) for p in ("daily", "weekly", "monthly"))]
    with ThreadPoolExecutor(len(shared)) as ex:
        list(ex.map(quiet, shared))
    with ThreadPoolExecutor(REQUESTS) as pool, ThreadPoolExecutor(STOCKS) as ex:
        for code, sig in zip(todo, ex.map(lambda c: _one(c, todo[c], cfg, headers, pool), todo)):
            if sig:
                out[code] = sig
    return out


def base_of(x: dict) -> float:
    """검색기가 매긴 점수 (네 가지를 넣기 전)."""
    return x["base_score"] if x.get("base_score") is not None else x["score"]


def total(x: dict) -> float:
    """추천 점수. 화면의 fields.js sigScore 와 같은 식."""
    sig = x.get("sig")
    return round(base_of(x) * BASE + (sig["add"] if sig else UNKNOWN * 4), 1)


def attach(res: dict, sigs: dict[str, dict]) -> dict:
    """조회 결과에 네 가지를 붙이고 순위를 다시 매긴 새 결과. 하나도 받지 못했으면 그대로 (조회 캐시의 원본은 고치지 않음)."""
    if not any(x["code"] in sigs for x in res["items"]):
        return res
    items = [{**x, "base_score": base_of(x), "sig": sigs.get(x["code"])} for x in res["items"]]
    for x in items:
        x["score"] = total(x)
    items.sort(key=lambda x: -x["score"])          # 같은 점수는 검색기 순서대로
    for k, x in enumerate(items, 1):
        x["rank"] = k
    return {**res, "items": items, "sig": "done"}
