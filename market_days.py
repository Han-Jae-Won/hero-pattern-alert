"""한국 증시가 쉬는 날과 10시에 여는 날.

날짜표는 인터넷 없이 쓰려고 넣어 둔 것이다. 해가 바뀌면 HOLIDAYS 에 다음 해를 더한다.
임시 공휴일·수능일처럼 나중에 정해지는 날은 config.yaml 에 적는다.
  market_holidays: ["2027-04-01"]     # 추가로 쉬는 날
  market_late_open: ["2027-11-18"]    # 10시에 여는 날 (새해 첫 거래일은 자동)
"""
from __future__ import annotations

import datetime as dt
import logging

log = logging.getLogger("market_days")

HOLIDAYS = {
    2026: {"12-25": "성탄절", "12-31": "연말 휴장"},          # 2026년은 12월부터만
    2027: {"01-01": "신정", "02-08": "설날", "02-09": "설날 대체공휴일", "03-01": "삼일절",
           "05-03": "노동절 대체공휴일", "05-05": "어린이날", "05-13": "부처님오신날", "07-19": "제헌절 대체공휴일",
           "08-16": "광복절 대체공휴일", "09-14": "추석", "09-15": "추석", "09-16": "추석",
           "10-04": "개천절 대체공휴일", "10-11": "한글날 대체공휴일", "12-27": "성탄절 대체공휴일",
           "12-31": "연말 휴장"},
}
# 표에 없는 해: 날짜가 늘 같은 휴일만 (설날·추석·대체공휴일은 모름)
FIXED = {"01-01": "신정", "03-01": "삼일절", "05-01": "노동절", "05-05": "어린이날", "08-15": "광복절",
         "10-03": "개천절", "10-09": "한글날", "12-25": "성탄절", "12-31": "연말 휴장"}
LATE_OPEN = dt.timedelta(hours=1)
_WARNED: set[int] = set()


def _dates(cfg: dict | None, key: str) -> set[str]:
    v = (cfg or {}).get(key) or []
    return {str(x).strip() for x in (v if isinstance(v, (list, tuple)) else str(v).split(","))}


def holiday(day: dt.date, cfg: dict | None = None) -> str:
    """평일인데 장이 쉬면 그 이유, 아니면 ''."""
    if day.isoformat() in _dates(cfg, "market_holidays"):
        return "휴장일"
    if day.year not in HOLIDAYS and day.year > min(HOLIDAYS) and day.year not in _WARNED:
        _WARNED.add(day.year)
        log.warning("%d년 휴장일 표가 없습니다. 설날·추석·대체공휴일을 config.yaml 의 market_holidays 에 적으세요.", day.year)
    return HOLIDAYS.get(day.year, FIXED).get(day.strftime("%m-%d"), "")


def is_open(day: dt.date, cfg: dict | None = None) -> bool:
    return day.weekday() < 5 and not holiday(day, cfg)


def open_delay(day: dt.date, cfg: dict | None = None) -> dt.timedelta:
    """평소(9시)보다 늦게 여는 만큼: 새해 첫 거래일과 market_late_open 은 1시간."""
    if day.isoformat() in _dates(cfg, "market_late_open"):
        return LATE_OPEN
    if day.month == 1 and is_open(day, cfg) and \
            not any(is_open(dt.date(day.year, 1, d), cfg) for d in range(1, day.day)):
        return LATE_OPEN
    return dt.timedelta(0)
