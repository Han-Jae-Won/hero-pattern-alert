"""알림 프로그램의 날짜·종료 알림·성적 기록 확인 (Windows·영웅문 필요 없음)"""
import datetime as dt
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import alert_results as R  # noqa: E402
import market_days as D  # noqa: E402

pytest.importorskip("PIL")
capture = pytest.importorskip("capture")
CFG = {"market_open": "09:00", "market_close": "15:30"}


@pytest.mark.parametrize("now, want", [
    ((2026, 12, 24, 20), "2026-12-28 09:10"),        # 성탄절·주말
    ((2026, 12, 30, 20), "2027-01-04 10:10"),        # 연말 휴장·신정, 새해 첫 거래일은 10시
    ((2027, 1, 4, 20), "2027-01-05 09:10"),
    ((2027, 2, 5, 20), "2027-02-10 09:10"),          # 설날
])
def test_next_run_skips_holidays(now, want):
    when, label = capture.next_run(dt.datetime(*now), CFG)
    assert f"{when:%Y-%m-%d %H:%M}" == want and label == want[-5:].replace(":", "")


def test_config_days():
    d = dt.date(2027, 4, 1)
    assert D.is_open(d) and not D.is_open(d, {"market_holidays": ["2027-04-01"]})
    assert not D.is_open(d, {"market_holidays": [d]})                       # yaml 이 날짜로 읽은 경우
    assert D.open_delay(d, {"market_late_open": ["2027-04-01"]}) == D.LATE_OPEN
    assert not D.is_open(dt.date(2028, 3, 1)) and D.is_open(dt.date(2028, 3, 2))


def test_end_report():
    alert = pytest.importorskip("alert")
    s = alert.DayStats()
    assert "처리한 봉이 없습니다" in s.text()
    s.rounds, s.judged, s.codes = 7, 14, {"a", "b"}
    assert "모두 판정했고 패턴이 없었습니다" in s.text() and "캡처 실패 없음" in s.text()
    s.capture_fail = {"가": 2}
    assert "빠진 판정" in s.text() and "2번 (가)" in s.text()


def bars(*closes, start=dt.date(2026, 12, 14)):
    return [dict(time=(start + dt.timedelta(days=k)).isoformat(), open=c, high=c + 5, low=c - 5, close=c, volume=1)
            for k, c in enumerate(closes)]


def test_results(tmp_path):
    (tmp_path / "alerts").mkdir()
    (tmp_path / "alerts" / "sent.json").write_text(json.dumps({"2026-12-14": {
        "_notes": ["x"],
        "005930": [{"name": "가", "pattern": "0910", "bar_no": 1, "price": ""}, {"pattern": "0910", "bar_no": 2, "price": 100}],
        "000001": [{"name": "나", "pattern": "0920", "bar_no": 1, "price": 900}],
        "000002": [{"name": "다", "pattern": "0920", "bar_no": 1, "price": ""}]}}), encoding="utf-8")
    data = bars(102, 104, 110, 106, 108, 95)
    R.update(tmp_path, lambda c: data[:3], dt.datetime(2026, 12, 16, 10))      # 오늘(16일) 봉은 아직 안 끝남
    a = R.load(tmp_path / "alert_results.csv")[0]
    assert (a["종목코드"], a["알림가"], a["당일종가%"], a["1일뒤%"], a["3일뒤%"], a["상태"]) == ("005930", "100", "2.0", "4.0", "", R.WAIT)
    rows = R.update(tmp_path, lambda c: data, dt.datetime(2026, 12, 21, 10))
    assert len(rows) == 3
    assert (rows[0]["5일뒤%"], rows[0]["5일최고%"], rows[0]["5일최저%"], rows[0]["상태"]) == ("-5.0", "15.0", "-10.0", R.DONE)
    assert [r["상태"] for r in rows[1:]] == [R.MISMATCH, R.NO_PRICE]
    assert "1건" in R.summary(rows) and "-5.0%" in R.summary(rows)
