"""화면의 ? 가 가리키는 도움말이 모두 있는지: python -m pytest tests"""
import re
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "webapp" / "static"


def test_help_keys_exist():
    src = {f: (STATIC / f).read_text(encoding="utf-8") for f in ("index.html", "chart.html", "my.html", "app.js", "chart.js", "my.js", "help.js")}
    keys = set(re.findall(r"^  (\w+): \['", src["help.js"], re.M))
    used = {k for s in src.values() for k in re.findall(r"""(?:data-help="|data-q="|helpMark\(')(\w+)""", s)}
    assert used and used <= keys
