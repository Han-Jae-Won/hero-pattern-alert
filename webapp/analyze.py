"""종목 분석: 테마·업종 트렌드, 뉴스, 재무를 모으고 지금 주목받는 종목인지 조건별로 센다.

자료는 네이버 증권에서 받는다 (webapp/naver.py). 한 곳이 안 되어도 나머지는 보여 주고, 못 본 조건은 세지 않는다.
"""
from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor

from stock_db import norm_code
from webapp import core, naver
from webapp.fields import is_code

BARS = 250               # 차트 화면과 같은 개수 (받아 둔 일봉을 같이 씀)
TTL = 300                # 같은 종목을 다시 누르면 5분 동안 받아 둔 것
HOT_SEARCH = 100         # 검색 상위 몇 위까지 주목으로 볼지
NEWS_DAYS, NEWS_MIN = 7, 5
VALUE_MULT, VALUE_MIN = 1.5, 100      # 최근 5일 거래대금: 평소의 몇 배, 하루 몇 억원
THEME_TOP = 20           # 최근 1주 테마 순위 상위 몇 %
_CACHE: dict = {}


def _c(ok, name: str, now: str, need: str) -> dict:
    return {"ok": None if ok is None else bool(ok), "name": name, "now": now, "need": need}


# ------------------------------------------------------------------ 주가 흐름
def trend(bars: list[dict]) -> dict:
    """일봉으로 기간별 등락률, 이동평균 위치, 1년 최고가와 거리, 최근 거래대금."""
    close = bars[-1]["close"]
    back = {k: round((close / bars[-1 - n]["close"] - 1) * 100, 1) if len(bars) > n else None
            for k, n in (("d5", 5), ("d20", 20), ("d60", 60))}
    high = max(b["high"] for b in bars)
    val = [b["close"] * b["volume"] / 1e8 for b in bars]
    v5, base = val[-5:], val[-25:-5]
    avg5, avg = sum(v5) / len(v5), sum(base) / len(base) if base else 0

    def ma(n):
        return sum(b["close"] for b in bars[-n:]) / n if len(bars) >= n else None
    m20, m60 = ma(20), ma(60)
    if m20 is None or m60 is None:
        state, text = "flat", "거래일이 모자라 흐름을 판단하기 일러요"
    elif close >= m20 >= m60:
        state, text = "up", "오르는 흐름 (20일선이 60일선 위, 주가는 20일선 위)"
    elif close < m20 < m60:
        state, text = "down", "내리는 흐름 (20일선이 60일선 아래, 주가는 20일선 아래)"
    else:
        state, text = "flat", "방향이 섞여 있어요"
    return {**back, "state": state, "text": text, "high": high, "high_gap": round((1 - close / high) * 100, 1),
            "days": len(bars), "value5": round(avg5, 1), "value_mult": round(avg5 / avg, 1) if avg > 0 else None}


# ------------------------------------------------------------------ 재무
def finance_checks(rows: list[dict]) -> list[dict]:
    """확정된 연간 실적으로 보는 조건. rows 는 과거 → 최신, 추정치(est)는 빼고 본다."""
    done = [r for r in rows if not r["est"]]
    if not done:
        return []
    x, prev, out = done[-1], done[-2] if len(done) > 1 else None, []
    year = x["title"]

    def grow(key, label):
        a, b = prev and prev.get(key), x.get(key)
        if a is None or b is None:
            return
        now = f"{b:,.0f}억원" + (f" ({(b / a - 1) * 100:+.0f}%)" if a > 0 and b > 0 else "")
        out.append(_c(b > a, label, now, f"전년 {a:,.0f}억원보다 많음"))
    if x.get("op") is not None:
        out.append(_c(x["op"] > 0, "영업이익 흑자", f"{x['op']:,.0f}억원", f"{year} 흑자"))
    if x.get("net") is not None:
        out.append(_c(x["net"] > 0, "순이익 흑자", f"{x['net']:,.0f}억원", f"{year} 흑자"))
    grow("sales", "매출 늘어남")
    grow("op", "영업이익 늘어남")
    if x.get("debt") is not None:
        out.append(_c(x["debt"] <= 200, "부채비율", f"{x['debt']:,.0f}%", "200% 이하"))
    if x.get("roe") is not None:
        out.append(_c(x["roe"] >= 5, "ROE", f"{x['roe']:.1f}%", "5% 이상"))
    return out


# ------------------------------------------------------------------ 주목도
def attention(tr: dict | None, themes: dict | None, news: dict | None, flow: dict | None, search: dict | None) -> dict:
    """주목받는지 보는 조건 여섯 개. 자료를 못 받은 조건은 ok=None 으로 두고 세지 않는다."""
    miss = "확인하지 못함"
    out = []
    need = f"{HOT_SEARCH}위 안"
    if search is None:
        out.append(_c(None, "검색 순위", miss, need))
    else:
        r = search.get("rank")
        out.append(_c(bool(r and r <= HOT_SEARCH), "검색 순위", f"{r}위" if r else f"{search['total']}위 밖", need))
    need = f"평소의 {VALUE_MULT:g}배, 하루 {VALUE_MIN}억원 이상"
    if tr is None or tr["value_mult"] is None:
        out.append(_c(None, "거래대금", miss, need))
    else:
        out.append(_c(tr["value_mult"] >= VALUE_MULT and tr["value5"] >= VALUE_MIN, "거래대금",
                      f"평소의 {tr['value_mult']:g}배, 하루 {tr['value5']:,.0f}억원", need))
    need = f"{NEWS_DAYS}일 동안 {NEWS_MIN}건 이상"
    if news is None:
        out.append(_c(None, "뉴스", miss, need))
    else:
        out.append(_c(news["recent"] >= NEWS_MIN, "뉴스", f"{news['recent']}건{' 이상' if news['more'] else ''}", need))
    need = f"1주 상승률 상위 {THEME_TOP}%"
    ranked = [t for t in (themes or {}).get("themes") or [] if t.get("rank")]
    if themes is None:
        out.append(_c(None, "강한 테마", miss, need))
    elif not ranked:
        out.append(_c(False, "강한 테마", "속한 테마 없음", need))
    else:
        t = min(ranked, key=lambda t: t["rank"])
        out.append(_c(t["rank"] <= t["total"] * THEME_TOP / 100, "강한 테마", f"{t['name']} {t['rank']}위/{t['total']}개", need))
    need = "최근 5일 합쳐서 순매수"
    if not flow or not flow["days"]:
        out.append(_c(None, "외국인·기관", miss, need))
    else:
        s = flow["foreign"] + flow["organ"]
        out.append(_c(s > 0, "외국인·기관", f"{abs(s):,.1f}억원 {'순매수' if s > 0 else '순매도'}", need))
    need = "10% 안"
    if tr is None:
        out.append(_c(None, "1년 최고가와 거리", miss, need))
    else:
        out.append(_c(tr["high_gap"] <= 10, "1년 최고가와 거리", f"-{tr['high_gap']}%", need))
    seen = [c for c in out if c["ok"] is not None]
    n = sum(c["ok"] for c in seen)
    share = n / len(seen) if seen else 0
    level = "unknown" if len(seen) < 3 else "high" if share >= 0.6 else "mid" if share >= 0.3 else "low"
    return {"level": level, "met": n, "seen": len(seen), "conds": out}


# ------------------------------------------------------------------ 모으기
def run(code: str, cfg: dict | None, name: str = "", headers=None) -> dict:
    code = norm_code(code)
    if not is_code(code):
        raise ValueError(f"종목코드가 이상합니다: {code}")
    hit = _CACHE.get(code)
    if hit and time.time() - hit[0] < TTL:
        return hit[1]
    name = name or core.stock_name(code, cfg)
    jobs = {"bars": lambda: core.daily(code, BARS, cfg)[0], "alert": lambda: naver.alert(code),
            "themes": lambda: naver.themes(code, headers), "news": lambda: naver.news(code, name, NEWS_DAYS),
            "finance": lambda: naver.finance(code), "summary": lambda: naver.summary(code), "search": lambda: naver.search_rank(code)}
    got, failed = {}, []
    with ThreadPoolExecutor(len(jobs)) as ex:
        futs = {k: ex.submit(fn) for k, fn in jobs.items()}
        for k, f in futs.items():
            try:
                got[k] = f.result()
            except Exception as e:
                logging.warning("분석 자료(%s %s) 실패: %s", code, k, e)
                got[k] = None
                failed.append(k)
    if not any(got[k] for k in ("bars", "themes", "news", "finance", "summary")):
        raise core.SurgeError("분석할 자료를 받지 못했습니다. 잠시 뒤 다시 해 보세요")
    bars, smry, th = got["bars"], got["summary"], got["themes"]
    tr = trend(bars) if bars else None
    theme_news = None
    if th and th["themes"]:
        try:
            theme_news = naver.theme_news(th["themes"][0]["name"])
        except Exception as e:
            logging.warning("테마 뉴스 실패: %s", e)
            failed.append("theme_news")
    fin = got["finance"]
    out = {"code": code, "name": name or code, "alert": got["alert"] or "", "failed": failed,
           "day": bars[-1]["time"] if bars else None, "close": bars[-1]["close"] if bars else None,
           "pct": round((bars[-1]["close"] / bars[-2]["close"] - 1) * 100, 2) if bars and len(bars) > 1 else None,
           "provisional": bool(bars) and core.is_provisional(bars[-1]["time"]),
           "attention": attention(tr, th, got["news"], (smry or {}).get("flow"), got["search"]),
           "trend": tr, "themes": th, "industry": (smry or {}).get("industry"), "news": got["news"], "theme_news": theme_news, "flow": (smry or {}).get("flow"),
           "finance": {"rows": fin, "checks": finance_checks(fin or []), "facts": (smry or {}).get("facts") or []}
           if fin is not None or smry else None}
    if not failed:
        if len(_CACHE) >= 200:
            _CACHE.clear()
        _CACHE[code] = (time.time(), out)
    return out
