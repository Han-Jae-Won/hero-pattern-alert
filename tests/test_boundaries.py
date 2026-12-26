"""패턴 판정·매수가·등락률 계산의 빈 입력과 경계값 테스트 (리팩토링 전 기준선)."""
from webapp.picks import ma5, pullback


def _bar(day: str, close: float, high: float | None = None, low: float | None = None, volume: float = 1000.0) -> dict:
    return {
        "time": day,
        "open": close,
        "high": close if high is None else high,
        "low": close if low is None else low,
        "close": close,
        "volume": volume,
    }


def _flat_bars(n: int, start: float = 10000.0, step: float = 0.0, volume: float = 1000.0) -> list[dict]:
    return [_bar(f"2026-10-{i + 1:02d}", start + i * step, volume=volume) for i in range(n)]


# ------------------------------------------------------------------ 빈 데이터 / 부족한 데이터
def test_pullback_zone_empty_or_short():
    p = pullback.defaults(None)
    assert pullback.zone([], p) is None
    assert pullback.zone([_bar("2026-10-01", 10000)], p) is None


def test_ma5_support_info_empty_or_short():
    assert ma5.support_info([]) is None
    assert ma5.support_info(_flat_bars(19)) is None


def test_ma5_support_info_minimum_20_bars():
    bars = _flat_bars(20, start=10000.0, step=100.0)
    info = ma5.support_info(bars)
    assert info is not None
    assert info["close"] == bars[-1]["close"]
    assert info["above_ma20"] is True
    assert info["hold"] >= 5


# ------------------------------------------------------------------ buy_plan 경계값
def test_buy_plan_invalid_base_or_range():
    assert pullback.buy_plan(0, 12000, 11000) is None
    assert pullback.buy_plan(-100, 12000, 11000) is None
    assert pullback.buy_plan(10000, 10000, 10000) is None
    assert pullback.buy_plan(10000, 9000, 9500) is None


def test_buy_plan_exact_boundaries():
    # base=10000, high=20000 -> rng=10000
    # b1 = 20000 - 3820 = 16180, b2 = 20000 - 5000 = 15000, stop = 10000
    b = pullback.buy_plan(10000, 20000, 16180)
    assert b["state"] == "zone"
    assert b["gap_b1"] == 0.0

    # b1 바로 위 -> wait
    b_wait = pullback.buy_plan(10000, 20000, 16190)
    assert b_wait["state"] == "wait"
    assert b_wait["gap_b1"] > 0

    # b2 정중앙 경계 -> zone
    b_b2 = pullback.buy_plan(10000, 20000, 15000)
    assert b_b2["state"] == "zone"

    # b2 바로 아래 -> deep
    b_deep = pullback.buy_plan(10000, 20000, 14990)
    assert b_deep["state"] == "deep"

    # stop 정확히 일치 -> broken
    b_stop = pullback.buy_plan(10000, 20000, 10000)
    assert b_stop["state"] == "broken"

    # stop 바로 위 -> deep
    b_above_stop = pullback.buy_plan(10000, 20000, 10010)
    assert b_above_stop["state"] == "deep"


# ------------------------------------------------------------------ ma5.matches 경계값
def test_ma5_matches_exact_thresholds():
    p = {
        "hold": 5, "rise_days": 3, "gap_max": 5.0, "touch_min": 1,
        "max_day": 15.0, "vol_max": 1.0, "value_min": 10.0,
        "above_ma20": True, "obv_sig": True,
    }
    base = {
        "hold": 5, "rise_days": 3, "gap": 5.0, "touch": 1,
        "max_day": 14.9, "vol_ratio": 100, "value": 10.0,
        "above_ma20": True, "obv_up": True,
    }
    assert ma5.matches(base, p) is True
    assert ma5.matches({**base, "hold": 4}, p) is False
    assert ma5.matches({**base, "rise_days": 2}, p) is False
    assert ma5.matches({**base, "gap": 5.1}, p) is False
    assert ma5.matches({**base, "touch": 0}, p) is False
    # max_day 는 미만(<) 조건
    assert ma5.matches({**base, "max_day": 15.0}, p) is False
    assert ma5.matches({**base, "vol_ratio": 101}, p) is False
    assert ma5.matches({**base, "vol_ratio": None}, p) is True
    assert ma5.matches({**base, "value": 9.9}, p) is False
    assert ma5.matches({**base, "above_ma20": False}, p) is False
    assert ma5.matches({**base, "obv_up": False}, p) is False


# ------------------------------------------------------------------ ma5.plan 경계값
def test_ma5_plan_boundaries():
    # ma5=10000 -> b1=10000, b2=9850, stop=9700
    assert ma5.plan(10000, 9700, 12000, False)["state"] == "broken"
    assert ma5.plan(10000, 9990, 12000, True)["state"] == "broken"  # 5일선 하락 중 & 5일선 아래
    assert ma5.plan(10000, 9840, 12000, False)["state"] == "deep"
    assert ma5.plan(10000, 10100, 12000, False)["state"] == "zone"  # 정확히 +1.0% 경계
    assert ma5.plan(10000, 10110, 12000, False)["state"] == "wait"
    # 20일 고가가 1차보다 5% 안쪽이면 목표가 = 1차 * 1.10
    assert ma5.plan(10000, 10000, 10400, False)["target"] == 11000
    assert ma5.plan(10000, 10000, 10600, False)["target"] == 10600


# ------------------------------------------------------------------ 공통 함수 & 발견가 연결
def test_price_diff_and_alert_window():
    from webapp import fields
    from webapp.picks import record

    assert fields.price_diff(10000, 10500) == {"diff": 500, "pct": 5.0}
    assert fields.price_diff(10000, 9200) == {"diff": -800, "pct": -8.0}
    assert fields.price_diff(0, 10000) is None
    assert fields.price_diff(None, 10000) is None

    assert fields.in_alert_window("09:30", "", "") is True
    assert fields.in_alert_window("09:30", "09:00", "10:00") is True
    assert fields.in_alert_window("10:01", "09:00", "10:00") is False
    assert fields.in_alert_window("14:30", "14:00", None) is True
    assert fields.in_alert_window("13:59", "14:00", None) is False

    doc = {"items": [{"k": "pb", "code": "005930", "since": "2026-12-20", "day": "2026-12-22", "close": 70000}]}
    daily = {"pb": {"items": [{"code": "005930", "surge_day": "2026-12-20", "close": 73500}]}}
    record.mark_first(doc, daily)
    item = daily["pb"]["items"][0]
    assert item["first_day"] == "2026-12-22"
    assert item["first_close"] == 70000

