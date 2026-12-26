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
