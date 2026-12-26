"""종목 이름·가격·코드를 다듬고 검사하는 공통 규칙. 화면의 static/fields.js 와 같은 규칙이다."""
from __future__ import annotations

import re

CODE = re.compile(r"[0-9A-Z]{6}")


def is_code(s) -> bool:
    """종목코드 모양인지 (숫자·영문 대문자 6자리)."""
    return bool(CODE.fullmatch(str(s)))


def typed_code(s: str) -> str | None:
    """사람이 넣은 글이 종목코드면 그 코드. 종목명과 헷갈리지 않게 숫자로 시작하는 것만 코드로 본다."""
    s = s.strip().upper()
    return s if is_code(s) and s[0].isdigit() else None


def name_of(x: dict) -> str:
    """보여 줄 종목 이름. 이름을 못 받았으면 코드."""
    return x.get("name") or x["code"]


def won(v: float) -> str:
    return f"{v:,.0f}원"


def price_diff(base: float | None, now: float | None) -> dict | None:
    """발견 당시 가격(base)과 지금 가격(now)의 차이(diff)와 등락률(pct)."""
    if base is None or now is None or base <= 0:
        return None
    diff = now - base
    return {"diff": round(diff), "pct": round(diff / base * 100, 1)}


def _hhmm_to_min(s: str | None) -> int | None:
    if not s or not isinstance(s, str):
        return None
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", s.strip())
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    return h * 60 + mi if 0 <= h <= 23 and 0 <= mi <= 59 else None


def in_alert_window(now_hhmm: str, start: str | None = None, end: str | None = None) -> bool:
    """현재 시각(HH:MM)이 종목별 알림 받을 시간대(start~end) 안인지 확인."""
    cur = _hhmm_to_min(now_hhmm)
    s, e = _hhmm_to_min(start), _hhmm_to_min(end)
    if cur is None or (s is None and e is None):
        return True
    if s is None:
        return cur <= e
    if e is None:
        return cur >= s
    if s <= e:
        return s <= cur <= e
    return cur >= s or cur <= e

