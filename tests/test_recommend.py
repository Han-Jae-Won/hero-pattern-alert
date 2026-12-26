"""추천 판단이 그대로인지: 추천되는 경우와 안 되는 경우 (가짜 시세). 코드를 정리해도 이 결과가 바뀌면 안 된다.

기준 결과(tests/data/recommend.json)를 일부러 바꿀 때만: python -m pytest tests/test_recommend.py --save-picks
"""
import json
import random
from pathlib import Path

import pytest

from test_webapp import fill, market  # noqa: F401
from webapp import core
from webapp.picks import ma5, pullback

SAVED = Path(__file__).parent / "data" / "recommend.json"
REST = [10000] * 13 + [12000, 11300, 11400]       # 급등 → 하루 내림 → 조금 오름
QUIET = [100] * 13 + [1000, 30, 40]


def codes(search, over=None):
    return [x["code"] for x in search({}, None, over or {})["items"]]


@pytest.mark.parametrize("why, closes, vols, want", [
    ("급등 뒤 거래가 줄며 5% 쉼", REST, QUIET, True),
    ("급등한 날이 없음", [10000] * 13 + [10500, 10300, 10400], QUIET, False),
    ("급등했지만 아직 안 쉼", [10000] * 13 + [12000, 11900, 12200], QUIET, False),
    ("급등한 만큼 다 내려옴", [10000] * 13 + [12000, 9800, 9900], QUIET, False),
    ("급등한 다음 날이라 너무 이름", [10000] * 14 + [12000, 11300], [100] * 14 + [1000, 50], False),
    ("급등일 거래량이 평소와 같음", REST, [1000] * 14 + [30, 40], False),
    ("쉬는 동안에도 거래가 많음", REST, [100] * 13 + [1000, 700, 800], False),
])
def test_pullback_yes_or_no(market, why, closes, vols, want):  # noqa: F811
    fill(market, closes, vols)
    assert codes(pullback.search) == (["000001"] if want else []), why


UP = [round(10000 * 1.01 ** k) for k in range(30)]
MANY = [200000] * 30           # 하루 거래대금 20억원쯤


@pytest.mark.parametrize("why, closes, vols, want", [
    ("5일선 위에서 천천히 오름", UP, MANY, True),
    ("거래대금이 너무 적음", UP, [100] * 30, False),
    ("계속 내려감", UP[::-1], MANY, False),
    ("마지막 날 5일선을 깸", UP[:-1] + [round(UP[-2] * 0.93)], MANY, False),
    ("이미 하루에 크게 오름", UP[:-3] + [round(c * 1.2) for c in UP[-3:]], MANY, False),
])
def test_ma5_yes_or_no(market, why, closes, vols, want):  # noqa: F811
    fill(market, closes, vols)
    assert codes(ma5.search) == (["000001"] if want else []), why


LOOSE = {"max_days_after": 10, "obv_keep": 0.0, "obv_slope": False}      # 쉬는 종목이 여러 개 나오게


def snapshot(frames):
    """종목 300개로 만든 시장에서 두 검색기가 고른 종목·순위·점수·매수가."""
    rnd = random.Random(11)
    for k in range(1, 301):
        closes, vols, surge = [10000], [100000], rnd.randint(18, 27)
        for d in range(1, 30):
            hot = k % 2 and d == surge
            closes.append(round(closes[-1] * (rnd.uniform(1.15, 1.29) if hot else rnd.uniform(0.965, 1.03) if k % 2 else rnd.uniform(0.995, 1.02))))
            vols.append(rnd.randint(500000, 900000) if hot else rnd.randint(20000, 200000))
        fill(frames, closes, vols, code=f"{k:06d}")
    out = {}
    for name, search, over in (("pb", pullback.search, LOOSE), ("ma5", ma5.search, {})):
        out[name] = [{"code": x["code"], "rank": x["rank"], "score": x["score"], "reasons": x["reasons"],
                      "buy": {k: x["buy"][k] for k in ("buy1", "buy2", "stop", "target", "state")}}
                     for x in search({}, None, over)["items"]]
    return out


def test_same_picks_as_saved(market, request):  # noqa: F811
    got = snapshot(market)
    assert len(got["pb"]) > 3 and len(got["ma5"]) > 3
    if request.config.getoption("--save-picks"):
        rows = [f'"{k}": [\n' + ",\n".join(json.dumps(x, ensure_ascii=False) for x in v) + "\n]" for k, v in got.items()]
        SAVED.write_text("{" + ",\n".join(rows) + "}\n", encoding="utf-8")
    assert got == json.loads(SAVED.read_text(encoding="utf-8"))


def test_spark_and_time(market):  # noqa: F811
    """목록의 작은 그래프(최근 종가)와 추천한 때. 액면분할이 끼어도 그래프가 꺾이지 않는다."""
    fill(market, REST, QUIET)
    r = pullback.search({}, None, {})
    assert r["items"][0]["spark"][-3:] == [12000, 11300, 11400] and len(r["items"][0]["spark"]) == 15 and r["at"] == "2026-12-22 17:00"
    for ymd in sorted(market)[:-2]:                      # 마지막 이틀 전까지 값이 두 배였던 것으로 (2:1 분할)
        o, h, lo, c, pct, v = market[ymd]["000001"]
        market[ymd]["000001"] = (o * 2, h * 2, lo * 2, c * 2, pct, v)
    x = {"code": "000001", "market": "KOSPI"}
    core.clear_cache()
    core.add_spark({}, "2026-12-22", [x], 15)
    assert x["spark"][-3:] == [12000, 11300, 11400] and x["spark"][0] == 10000
    fill(market, UP, MANY, code="000002")
    core.clear_cache()
    assert ma5.search({}, None, {})["items"][0]["spark"] == UP[-20:]
