"""시장 상황: 코스피·코스닥 지수가 오르는 흐름인지 내리는 흐름인지 (기준은 [분석] 의 주가 흐름과 같음).

up   지수가 20일선 위, 20일선이 60일선 위
down 지수가 20일선 아래, 20일선이 60일선 아래
flat 그 밖 (방향이 섞임)
"""
from __future__ import annotations

import logging
import time

from webapp import core, naver

NAMES = {"KOSPI": "코스피", "KOSDAQ": "코스닥"}
PAGES = 3                # 60거래일씩. 60일선과 20거래일 뒤 비교까지 넉넉히
TTL = 300
_CACHE: dict = {}


def _naver_index(mk: str) -> list[dict]:
    rows = []
    for page in range(1, PAGES + 1):
        rows += naver._json(f"{naver.MOBILE}/index/{mk}/price?pageSize=60&page={page}")
    out = {}
    for x in rows:
        c = naver._num(x["closePrice"])
        if c:
            out[x["localTradedAt"][:10]] = c
    return [{"time": d, "close": out[d]} for d in sorted(out)]


def bars(mk: str) -> list[dict]:
    """지수 일봉의 날짜·종가 (과거 → 최신)."""
    hit = _CACHE.get(mk)
    if hit and time.time() - hit[0] < TTL:
        return hit[1]
    try:
        got = _naver_index(mk)
        if not got:
            raise core.SurgeError("지수 자료가 비어 있습니다")
    except Exception as e:
        logging.warning("%s 지수를 다른 주소로 다시 받음: %s", mk, e)
        got = [{"time": b["time"], "close": b["close"]} for b in core.daily(mk, 200, None)[0]]
    _CACHE[mk] = (time.time(), got)
    return got


def state(rows: list[dict], day: str | None = None) -> dict | None:
    """day(없으면 마지막 날)까지의 지수로 본 흐름. 60일이 안 되면 None."""
    c = [b["close"] for b in rows if not day or b["time"] <= day]
    if len(c) < 60:
        return None
    now, m20, m60 = c[-1], sum(c[-20:]) / 20, sum(c[-60:]) / 60
    return {"state": "up" if now >= m20 >= m60 else "down" if now < m20 < m60 else "flat",
            "close": now, "pct": round((now / c[-2] - 1) * 100, 2), "d5": round((now / c[-6] - 1) * 100, 1),
            "d20": round((now / c[-21] - 1) * 100, 1), "ma20_gap": round((now / m20 - 1) * 100, 1)}


def load(cfg: dict | None) -> dict[str, list[dict]]:
    """{시장: 지수 일봉}. 못 받은 시장은 빼고 돌려준다. 종목을 고르지 않는 시장도 넣는다 (장 분위기와 지난 추천의 비교에 씀)."""
    out = {}
    for mk in NAMES:
        try:
            out[mk] = bars(mk)
        except Exception as e:
            logging.warning("%s 지수를 못 받음: %s", mk, e)
    return out


def overview(cfg: dict | None) -> dict:
    items = []
    for mk, rows in load(cfg).items():
        s = state(rows)
        if s:
            items.append({"market": mk, "name": NAMES.get(mk, mk), "day": rows[-1]["time"],
                          "provisional": core.is_provisional(rows[-1]["time"]), **s})
    if not items:
        raise core.SurgeError("코스피·코스닥 지수를 받지 못했습니다")
    return {"items": items}
