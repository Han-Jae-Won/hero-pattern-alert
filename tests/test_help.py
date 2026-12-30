"""화면의 ? 가 가리키는 도움말이 모두 있는지: python -m pytest tests"""
import re
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "webapp" / "static"


def test_help_keys_exist():
    src = {p.name: p.read_text(encoding="utf-8") for p in STATIC.iterdir() if p.suffix in (".html", ".js")}
    keys = set(re.findall(r"^  (\w+): \['", src["help.js"], re.M))
    used = {k for s in src.values() for k in re.findall(r"""(?:data-help="|data-q="|helpMark\(')(\w+)""", s)}
    words = src["help.js"].split("const TERM_WORDS = ", 1)[1].split("];", 1)[0]
    used |= set(re.findall(r"', '(\w+)'\]", words))                 # 글 속에서 누를 수 있는 말
    assert used and used <= keys


def test_signs_have_help():
    """'표시 뜻' 탭의 표시와, 화면의 색깔 표시·찜 알림(st_ + 종류)이 누르면 나올 글을 갖고 있는지."""
    help_js = (STATIC / "help.js").read_text(encoding="utf-8")
    keys = set(re.findall(r"^  (\w+): \['", help_js, re.M))
    signs = set(re.findall(r"^    \['(\w+)', '", help_js.split("const HELP_SIGNS = ", 1)[1].split("\n];", 1)[0], re.M))
    alerts = (STATIC / "alerts.js").read_text(encoding="utf-8").split("const ALERT_TXT = {", 1)[1].split("};", 1)[0]
    kinds = {f"st_{k}" for k in re.findall(r"(\w+): \['", alerts)}
    assert len(kinds) == 4 and kinds <= signs
    assert signs <= keys
