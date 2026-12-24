"""눌림목 검색기에서 ★ 찜한 종목을 알림 종목으로 가져온다 (종목 출처 star).

config.yaml
  stars:
    url: https://pullback-finder.vercel.app    # 검색기 주소. 비우면 이 PC 의 검색기 서버가 저장한 찜
    token: ""                                  # 검색기 ⚙ 설정의 토큰

하루에 한 번 받아 captures/stars.json 에 둔다. 못 받으면 지난번에 받은 목록을 쓴다.

  python star_items.py     지금 받아 보기
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import sys
import urllib.error
import urllib.request
from pathlib import Path

import netcert

netcert.use_system_certs()

log = logging.getLogger("stars")
BASE = Path(__file__).resolve().parent
RETRY = dt.timedelta(minutes=9)      # 실패하면 다음 봉에 다시
URL = "https://pullback-finder.vercel.app"
_TRIED: dict = {}


class StarError(RuntimeError):
    pass


def _path(cfg: dict) -> Path:
    return BASE / cfg.get("output_dir", "captures") / "stars.json"


def parse(state: dict | None) -> list[tuple[str, str]]:
    stars = (state or {}).get("stars") or {}
    on = [(c, m) for c, m in stars.items() if isinstance(m, dict) and m.get("on") and len(c) == 6]
    return [(c, m.get("name") or "") for c, m in sorted(on, key=lambda x: -int(x[1].get("t") or 0))]


def fetch(cfg: dict) -> list[tuple[str, str]]:
    s = cfg.get("stars") or {}
    url, token = str(s.get("url", URL) or "").strip().rstrip("/"), str(s.get("token") or "").strip()
    if not url:
        p = BASE / "captures" / "webapp_store" / "state.json"
        return parse(json.loads(p.read_text(encoding="utf-8"))) if p.exists() else []
    if not token:
        raise StarError("config.yaml 의 stars.token 이 비어 있습니다 (검색기 ⚙ 설정의 토큰)")
    # 빈 내용을 보내면 서버에 있는 찜을 그대로 돌려준다 (찜을 바꾸지 않음)
    req = urllib.request.Request(url + "/api/state", data=b'{"stars":{},"memos":{}}', method="POST",
                                 headers={"X-Token": token, "Content-Type": "application/json", "User-Agent": "hero-pattern-alert"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return parse(json.loads(r.read().decode("utf-8")))
    except urllib.error.HTTPError as e:
        raise StarError({401: "토큰이 맞지 않습니다", 501: "검색기 서버에 찜 저장소가 연결돼 있지 않습니다"}.get(e.code, f"HTTP {e.code}")) from e
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        raise StarError(f"검색기에 연결하지 못함 ({e})") from e


def items(cfg: dict | None) -> list[tuple[str, str]]:
    """오늘 쓸 찜 종목. 오늘 이미 받았으면 그 목록."""
    cfg = cfg or {}
    path, now = _path(cfg), dt.datetime.now()
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        old = [(c, n) for c, n in saved["items"]]
    except (OSError, ValueError, KeyError, TypeError):
        saved, old = {}, []
    if saved.get("day") == now.date().isoformat() or now - _TRIED.get(path, dt.datetime.min) < RETRY:
        return old
    _TRIED[path] = now
    try:
        got = fetch(cfg)
    except (StarError, OSError, ValueError) as e:
        log.warning("찜 종목을 못 받음: %s%s", e, f" → 지난번({saved['day']}) 목록 {len(old)}종목 사용" if old else "")
        return old
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"day": now.date().isoformat(), "items": got}, ensure_ascii=False), encoding="utf-8")
    log.info("찜 종목 %d개 받음", len(got))
    return got


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    from capture import load_config
    cfg = load_config(BASE / "config.yaml") or {}
    try:
        got = fetch(cfg)
    except StarError as e:
        print("찜 종목을 못 받았습니다:", e)
        return 1
    print(f"찜 {len(got)}종목")
    for c, n in got:
        print(f"  {c} {n}")
    from stock_db import source_set
    if "star" not in source_set(cfg.get("stock_source")):
        print("알림에 쓰려면 config.yaml 의 stock_source 에 star 를 넣으세요 (예: condition,star).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
