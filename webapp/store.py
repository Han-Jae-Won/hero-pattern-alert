"""찜·메모와 매일 자동 조회 결과를 서버에 보관 (작은 JSON 문서).

Vercel: 비공개 Blob 저장소 (프로젝트에 연결하면 환경변수가 자동으로 들어옴). 집 PC: captures/webapp_store/ 파일.
Blob 은 같은 이름에 덮어쓰면 한동안 예전 내용이 읽힐 수 있어서, 저장할 때마다 새 이름으로 쓰고 목록에서 가장 새것을 읽는다.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time

import stock_db
from webapp.fields import hhmm_to_min, is_code

DIR = stock_db.BASE / "captures" / "webapp_store"
KEEP = 3                 # 남겨 둘 지난 저장본 수
_LOCK = threading.Lock()


def _use_blob() -> bool:
    return bool(os.environ.get("BLOB_STORE_ID") or os.environ.get("BLOB_READ_WRITE_TOKEN"))


def available() -> bool:
    return _use_blob() or not os.environ.get("VERCEL")


def _blob(headers):
    from vercel.blob import sync
    from vercel.headers import set_headers
    if headers is not None:
        set_headers(headers)          # Vercel 이 요청마다 주는 인증(OIDC)을 읽게 함
    return sync


def load(name: str, headers=None) -> dict | None:
    if _use_blob():
        blob = _blob(headers)
        paths = sorted(b.pathname for b in blob.query_blobs(prefix=f"{name}/"))
        return json.loads(blob.get_blob(paths[-1], access="private").body) if paths else None
    p = DIR / f"{name}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def load_many(names: list[str], headers=None) -> dict[str, dict | None]:
    """여러 문서를 한 번에. 목록 조회(월 무료 횟수가 적음)를 한 번만 한다."""
    if not _use_blob():
        return {n: load(n) for n in names}
    blob = _blob(headers)
    paths = sorted(b.pathname for b in blob.query_blobs(prefix=""))
    out = {}
    for n in names:
        mine = [p for p in paths if p.startswith(f"{n}/")]
        out[n] = json.loads(blob.get_blob(mine[-1], access="private").body) if mine else None
    return out


def save(name: str, doc: dict, headers=None) -> None:
    body = json.dumps(doc, ensure_ascii=False).encode("utf-8")
    if _use_blob():
        blob = _blob(headers)
        blob.put_blob(f"{name}/{time.time_ns():020d}.json", body, access="private", content_type="application/json")
        old = sorted(b.pathname for b in blob.query_blobs(prefix=f"{name}/"))[:-KEEP]
        if old:
            blob.delete_blob(old)
        return
    DIR.mkdir(parents=True, exist_ok=True)
    tmp = DIR / f"{name}.tmp"
    tmp.write_bytes(body)
    tmp.replace(DIR / f"{name}.json")


# ------------------------------------------------------------------ 찜·메모 합치기
# 종목마다 마지막으로 바꾼 시각 t(ms) 를 같이 저장해서, 기기마다 다르면 나중에 바꾼 쪽을 따른다.
# 찜을 뺀 것(on: false)과 지운 메모(text: "")도 남겨 둬야 다른 기기에서 되살아나지 않는다.
_NOTE = re.compile(r"note-[0-9a-z]{6,20}")      # 종목과 상관없이 적은 메모


def _clean(doc) -> dict:
    out = {"stars": {}, "memos": {}}
    doc = doc if isinstance(doc, dict) else {}
    now = int(time.time() * 1000) + 60_000
    for kind in out:
        src = doc.get(kind)
        for code, v in list((src if isinstance(src, dict) else {}).items())[:2000]:
            if not isinstance(v, dict) or not (is_code(code) or kind == "memos" and _NOTE.fullmatch(str(code))):
                continue
            try:
                t = max(0, min(int(v.get("t") or 0), now))
            except (TypeError, ValueError):
                continue
            if kind == "stars":
                out[kind][code] = {"t": t, "on": bool(v.get("on")), **({"mute": True} if v.get("mute") else {}),       # mute: 찜은 두고 알림만 끔
                                   **{k: v[k].strip() for k in ("alertFrom", "alertTo") if hhmm_to_min(v.get(k)) is not None},
                                   **{k: str(v.get(k) or "")[:40] for k in ("name", "surge_day", "mode")}}
            else:
                out[kind][code] = {"t": t, "text": str(v.get("text") or "")[:500]}
    return out


def merge(a: dict | None, b: dict | None) -> dict:
    a, b = _clean(a), _clean(b)
    for kind in a:
        for code, v in b[kind].items():
            if code not in a[kind] or v["t"] > a[kind][code]["t"]:
                a[kind][code] = v
    return a


def _sync(name: str, merger, mine: dict, headers) -> dict:
    with _LOCK:
        saved = load(name, headers)
        out = merger(saved, mine)
        if out != saved:
            save(name, out, headers)
    return out


def sync_state(mine: dict, headers=None) -> dict:
    """기기의 찜·메모를 받아 서버 것과 합쳐 저장하고, 합친 것을 돌려준다."""
    return _sync("state", merge, mine, headers)


# ------------------------------------------------------------------ 매매 일지
# {"trades": {id: 한 건}}. paper 는 돈을 쓰지 않은 가상 매매. 찜과 같이 건마다 나중에 고친 쪽(t)을 따르고, 지운 것(on: false)도 남겨 둔다.
_TEXT = {"code": 6, "name": 40, "mode": 4, "surge_day": 10, "market": 5, "buy_day": 10, "sell_day": 10, "pick_day": 10, "why": 500, "review": 500}
_NUMS = ("buy", "qty", "stop", "target", "sell")


def _clean_trades(doc) -> dict:
    src = doc.get("trades") if isinstance(doc, dict) else None
    now, out = int(time.time() * 1000) + 60_000, {}
    for key, v in list((src if isinstance(src, dict) else {}).items())[:3000]:
        if not isinstance(v, dict) or not re.fullmatch(r"[0-9a-z]{6,24}", str(key)):
            continue
        try:
            t = max(0, min(int(v.get("t") or 0), now))
            if not v.get("on"):
                out[key] = {"t": t, "on": False}
                continue
            nums = {k: float(v[k]) if v.get(k) not in (None, "") else None for k in _NUMS}
        except (TypeError, ValueError):
            continue
        if any(n is not None and not 0 <= n < 1e12 for n in nums.values()) or not nums["buy"] or not nums["qty"]:
            continue
        tags = v.get("tags") if isinstance(v.get("tags"), list) else []
        out[key] = {"t": t, "on": True, **{k: str(v.get(k) or "")[:n] for k, n in _TEXT.items()}, **nums,
                    **({"paper": True} if v.get("paper") else {}), "tags": [str(x)[:20] for x in tags[:10]]}
    return {"trades": out}


def merge_trades(a: dict | None, b: dict | None) -> dict:
    a, b = _clean_trades(a), _clean_trades(b)
    for key, v in b["trades"].items():
        if key not in a["trades"] or v["t"] > a["trades"][key]["t"]:
            a["trades"][key] = v
    return a


def sync_journal(mine: dict, headers=None) -> dict:
    return _sync("journal", merge_trades, mine, headers)
