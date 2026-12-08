"""차트 주기를 10분봉으로 자동 맞추기.

차트 창 맨 위 버튼 줄의 [분] 과 [10] 버튼을 글자 인식으로 찾아, 눌려 있지 않으면 누릅니다.
눌린 버튼은 진한 회색 바탕이라 밝기로 확인합니다.
글자 인식으로 못 찾으면 calibrate.bat 4번으로 [10] 버튼 위치를 기록해 두세요 (chart_period.button_offset).
"""
from __future__ import annotations

import logging
import time

import numpy as np
from PIL import Image

log = logging.getLogger("period")
_CACHE: dict = {}


def _bright(img: Image.Image, x: int, y: int, r: int = 8) -> float:
    a = np.asarray(img.convert("L")).astype(int)
    h, w = a.shape
    x0, x1, y0, y1 = max(0, x - r), min(w, x + r + 1), max(0, y - r), min(h, y + r + 1)
    if x1 <= x0 or y1 <= y0:
        return 255.0
    return float(np.median(a[y0:y1, x0:x1]))


def is_selected(img: Image.Image, pos) -> bool:
    """버튼 바탕이 진하면 눌린 상태."""
    return _bright(img, int(pos[0]), int(pos[1])) < 175


def find_buttons(img: Image.Image, label: str = "10") -> dict:
    """맨 위 버튼 줄에서 '분' 과 label 버튼 가운데 좌표 (차트 창 기준). 못 찾으면 빈 dict."""
    import price_ocr
    h = min(img.height, 34)
    crop = img.convert("RGB").crop((0, 0, img.width, h))
    sc = 3
    big = crop.resize((crop.width * sc, crop.height * sc), Image.LANCZOS)
    res = price_ocr.ocr_raw(big, need=r"\d")
    if res is None:
        return {}
    words = []
    for line in price_ocr._get(res, "lines", []) or []:
        for wd in price_ocr._get(line, "words", []) or []:
            r = price_ocr._get(wd, "bounding_rect", {}) or {}
            x = (float(price_ocr._get(r, "x", 0)) + float(price_ocr._get(r, "width", 0)) / 2) / sc
            y = (float(price_ocr._get(r, "y", 0)) + float(price_ocr._get(r, "height", 0)) / 2) / sc
            words.append((str(price_ocr._get(wd, "text", "")).strip(), x, y))
    out = {}
    mins = [w for w in words if w[0] == "분"]
    if mins:
        out["min"] = (int(mins[0][1]), int(mins[0][2]))
    after = out["min"][0] if "min" in out else 0
    cands = [w for w in words if w[0] == label and w[1] > after]
    if cands:
        c = min(cands, key=lambda w: w[1])
        out["btn"] = (int(c[1]), int(c[2]))
    return out


def ensure(win, hwnd, cfg: dict) -> str:
    """10분봉이 아니면 [분]→[10] 을 누른다. 결과 문장을 돌려준다."""
    pc = cfg.get("chart_period") or {}
    if pc.get("auto", True) is False:
        return "꺼짐 (chart_period.auto: false)"
    label = str(pc.get("label", "10"))
    img = win.capture_screen(hwnd)
    pos = {}
    if pc.get("button_offset"):
        pos["btn"] = tuple(int(v) for v in pc["button_offset"])
        if pc.get("minute_offset"):
            pos["min"] = tuple(int(v) for v in pc["minute_offset"])
    else:
        key = (img.width, label)
        pos = _CACHE.get(key) or {}
        for i in range(3):          # 전체창으로 막 바꾼 직후엔 버튼 줄이 덜 그려져 있을 수 있어 몇 번 다시 봄
            if i:
                time.sleep(1.0)
                img = win.capture_screen(hwnd)
            pos = pos or find_buttons(img, label)
            if pos.get("btn"):
                _CACHE[key] = pos
                break
    if not pos.get("btn"):
        try:
            img.crop((0, 0, img.width, min(img.height, 40))).save(
                __import__("pathlib").Path(__file__).resolve().parent / "captures" / "period_toolbar.png")
        except Exception:
            pass
        log.info("차트 주기: [%s] 버튼을 못 찾음 (captures\\period_toolbar.png)", label)
        return f"[{label}] 버튼을 못 찾음 (calibrate.bat 4번으로 위치 기록)"
    if is_selected(img, pos["btn"]) and ("min" not in pos or is_selected(img, pos["min"])):
        log.info("차트 주기: 이미 %s분봉", label)
        return f"이미 {label}분봉"
    l, t, _, _ = win.window_rect(hwnd)
    if pos.get("min") and not is_selected(img, pos["min"]):
        win.click(l + pos["min"][0], t + pos["min"][1])
        time.sleep(1.0)
    win.click(l + pos["btn"][0], t + pos["btn"][1])
    time.sleep(float(pc.get("wait_after_click", 2.0)))
    ok = is_selected(win.capture_screen(hwnd), pos["btn"])
    msg = f"{label}분봉으로 바꿈" if ok else f"[{label}] 을 눌렀지만 확인 못함"
    log.info("차트 주기: %s", msg)
    return msg
