"""관심종목 자동 선정: 영웅문 [0156] 조건검색실시간 화면의 결과 목록을 캡처해서 종목코드를 읽습니다.

  python condition_list.py      지금 화면에서 읽은 종목 목록 보기 (condition_test.bat)

준비 (영웅문)
  1) [0150] 조건검색에서 조건을 만들고 [조건저장]
  2) [0156] 조건검색실시간 화면을 열고 그 조건 선택
  3) [필드설정] 에서 '종목코드' 칸이 보이게 (종목명도 같이 두면 알림에 이름이 나옴)
  4) [0156] 창이 차트 창([0600])을 가리지 않게 옆에 두기
  5) 결과가 많으면 [0156] 창을 세로로 늘려 모든 종목이 한 화면에 보이게 (스크롤해야 보이는 종목은 못 읽음)
글자 인식은 price_ocr 와 같은 Windows OCR(winocr)을 씁니다.
"""
from __future__ import annotations

import dpi  # noqa: F401  멀티 모니터·화면 배율 좌표 (화면 모듈보다 먼저)
import logging
import re
import sys
from pathlib import Path

from PIL import Image

import price_ocr

log = logging.getLogger("condition")
CODE = re.compile(r"^(\d{6}|\d{4}[A-Z]\d)$")   # 005930, 0009K0
HANGUL = re.compile(r"[가-힣]")


def _fix_code(t: str) -> str:
    t = t.strip().upper().replace("O", "0").replace("I", "1").replace("L", "1")
    t = re.sub(r"[^0-9A-Z]", "", t)
    # 영문이 들어간 코드는 5번째 자리만 영문. 나머지 자리의 영문은 숫자로 잘못 읽은 것으로 보고 버림
    return t


def parse_words(words: list[tuple[str, float, float]], max_n: int = 40) -> list[tuple[str, str]]:
    """(단어, x 중심, y 중심) 목록 → [(코드, 이름)] (위에서 아래 순서, 중복 제거)."""
    rows: list[list[tuple[str, float, float]]] = []
    for w in sorted(words, key=lambda t: (t[2], t[1])):
        if rows and abs(rows[-1][0][2] - w[2]) < 6:
            rows[-1].append(w)
        else:
            rows.append([w])
    out, seen = [], set()
    for row in rows:
        codes = [_fix_code(t) for t, _, _ in row if CODE.match(_fix_code(t))]
        if not codes:
            continue
        code = codes[0]
        if code in seen:
            continue
        seen.add(code)
        name = " ".join(t for t, _, _ in sorted(row, key=lambda r: r[1]) if HANGUL.search(t)).strip()
        out.append((code, name.split()[0] if name else ""))
        if len(out) >= max_n:
            break
    return out


NAME_SKIP = {"종목명", "종목코드", "현재가", "등락률", "대비", "거래량", "조건검색", "조건식", "검색", "실시간",
             "편입", "이탈", "시간", "전일", "매수", "매도", "필드설정", "조회", "다음", "종목"}


def parse_names(words: list[tuple[str, float, float]], max_n: int = 40) -> list[str]:
    """종목코드 칸이 없을 때: 줄마다 맨 왼쪽 한글(종목명)만 모은다 (위→아래, 중복 제거)."""
    rows: list[list[tuple[str, float, float]]] = []
    for w in sorted(words, key=lambda t: (t[2], t[1])):
        if rows and abs(rows[-1][0][2] - w[2]) < 6:
            rows[-1].append(w)
        else:
            rows.append([w])
    out = []
    for row in rows:
        hs = [t.strip() for t, _, _ in sorted(row, key=lambda r: r[1]) if HANGUL.search(t)]
        hs = [h for h in hs if len(h) >= 2 and h not in NAME_SKIP and price_ocr._name_ok(h)]
        if hs and hs[0] not in out:
            out.append(hs[0])
        if len(out) >= max_n:
            break
    return out


def _words(img: Image.Image, scale: int):
    big = img.convert("RGB").resize((img.width * scale, img.height * scale), Image.LANCZOS)
    res = price_ocr.ocr_raw(big, need=r"[가-힣]")
    if res is None:
        return []
    words = []
    for line in price_ocr._get(res, "lines", []) or []:
        for w in price_ocr._get(line, "words", []) or []:
            r = price_ocr._get(w, "bounding_rect", {}) or {}
            x = float(price_ocr._get(r, "x", 0)) + float(price_ocr._get(r, "width", 0)) / 2
            y = float(price_ocr._get(r, "y", 0)) + float(price_ocr._get(r, "height", 0)) / 2
            words.append((price_ocr._get(w, "text", ""), x / scale, y / scale))
    return words


def read_by_names(img: Image.Image, max_n: int = 40, scale: int = 2) -> list[tuple[str, str]]:
    """종목코드 칸이 없을 때 종목명으로 읽고, 이름으로 네이버 증권에서 코드를 찾는다 (이름만 보냄)."""
    out = []
    for n in parse_names(_words(img, scale), max_n):
        code, exact = price_ocr.code_by_name(n)
        if code:
            out.append((code, exact or n))
        else:
            log.info("  종목명 '%s' 의 코드를 못 찾음", n)
    return out


def read_list(img: Image.Image, max_n: int = 40, scale: int = 2) -> list[tuple[str, str]]:
    """조건검색 창 그림 → [(코드, 이름)]."""
    big = img.convert("RGB").resize((img.width * scale, img.height * scale), Image.LANCZOS)
    res = price_ocr.ocr_raw(big)
    if res is None:
        return []
    words = []
    for line in price_ocr._get(res, "lines", []) or []:
        for w in price_ocr._get(line, "words", []) or []:
            r = price_ocr._get(w, "bounding_rect", {}) or {}
            x = float(price_ocr._get(r, "x", 0)) + float(price_ocr._get(r, "width", 0)) / 2
            y = float(price_ocr._get(r, "y", 0)) + float(price_ocr._get(r, "height", 0)) / 2
            words.append((price_ocr._get(w, "text", ""), x / scale, y / scale))
    return parse_words(words, max_n)


def _combo_items(cb) -> list[str]:
    import ctypes
    u = ctypes.windll.user32
    n = u.SendMessageW(cb, 0x0146, 0, 0)            # CB_GETCOUNT
    out = []
    for i in range(max(0, min(n, 200))):
        ln = u.SendMessageW(cb, 0x0149, i, 0)       # CB_GETLBTEXTLEN
        buf = ctypes.create_unicode_buffer(max(ln, 0) + 1)
        u.SendMessageW(cb, 0x0148, i, buf)          # CB_GETLBTEXT
        out.append(buf.value)
    return out


def select_condition(hwnd, name: str = "") -> bool:
    """[0156] 창의 조건식 목록(콤보박스)이 비어 있으면 조건식을 고른다: name 이 들어간 것, 없으면 첫 번째.
    이미 골라져 있으면 그대로. 고르면 True."""
    import ctypes
    import win32gui
    u = ctypes.windll.user32
    kids = []
    win32gui.EnumChildWindows(hwnd, lambda c_, _: kids.append(c_), None)
    combos = [k for k in kids if win32gui.IsWindowVisible(k) and "combo" in win32gui.GetClassName(k).lower()]
    if not combos:
        log.info("조건식 목록(콤보박스)을 못 찾음 → [0156] 에서 조건식을 직접 골라 두세요")
        return False
    cb = min(combos, key=lambda k: (win32gui.GetWindowRect(k)[1], win32gui.GetWindowRect(k)[0]))  # 맨 위 왼쪽
    cur = u.SendMessageW(cb, 0x0147, 0, 0)          # CB_GETCURSEL
    items = _combo_items(cb)
    if not items:
        log.info("조건식 목록이 비어 있음 → [0150] 조건검색에서 조건식을 만들어 저장하세요")
        return False
    if cur >= 0 and (not name or name in items[cur]):
        log.info("조건식: %s", items[cur])
        return False
    idx = next((i for i, t in enumerate(items) if name and name in t), 0)
    u.SendMessageW(cb, 0x014E, idx, 0)              # CB_SETCURSEL
    parent = win32gui.GetParent(cb)
    cid = u.GetDlgCtrlID(cb)
    u.SendMessageW(parent, 0x0111, (1 << 16) | (cid & 0xFFFF), cb)   # WM_COMMAND, CBN_SELCHANGE
    log.info("조건식 자동 선택: %s (목록 %d개)", items[idx], len(items))
    return True


def load_condition_items(cfg: dict, chart_hwnd=None) -> list[tuple[str, str]]:
    """[0156] 창을 찾아 캡처하고 종목 목록을 돌려준다. 못 읽으면 []."""
    import win
    c = cfg.get("condition") or {}
    kw = c.get("window_keyword", "[0156]")
    hwnd = win.find_chart_window(kw)
    if not hwnd and (cfg.get("screen_open") or {}).get("auto", True):
        log.info("조건검색 창이 없어 화면번호 %s 로 엽니다", win.screen_number(kw))
        hwnd = win.open_screen(cfg, kw, log=log)
        if hwnd:
            import time
            time.sleep(float(c.get("wait_after_open", 3.0)))   # 조건 결과가 채워질 때까지
    if not hwnd:
        log.warning("조건검색 창을 못 찾음: 제목에 '%s' 가 들어간 창을 열어 두세요.", kw)
        return []
    win.bring_to_front(hwnd)
    try:
        if select_condition(hwnd, c.get("name", "")):
            import time
            time.sleep(float(c.get("wait_after_open", 3.0)))   # 조건 결과가 채워질 때까지
    except Exception as e:
        log.info("조건식 자동 선택 건너뜀: %s", e)
    img = win.capture_screen(hwnd)
    if chart_hwnd:
        win.bring_to_front(chart_hwnd)
    root = Path(__file__).resolve().parent / cfg.get("output_dir", "captures")
    root.mkdir(parents=True, exist_ok=True)
    img.save(root / "condition_last.png")
    mx = int(c.get("max_stocks") or 0)          # 0 = 화면에 보이는 종목 모두
    items = read_list(img, mx if mx > 0 else 10_000)
    if not items:
        log.info("종목코드 칸이 안 보여 종목명으로 읽어 코드를 찾습니다")
        items = read_by_names(img, mx if mx > 0 else 10_000)
    if items and (cfg.get("condition") or {}).get("name_lookup", True) is not False:
        # 글자 인식으로 읽은 이름이 틀릴 수 있어, 코드로 네이버 증권 이름을 찾아 바꾼다 (코드만 보냄)
        import price_ocr
        items = [(c, price_ocr.name_by_code(c) or n) for c, n in items]
    if not items:
        log.warning("조건검색 목록에서 종목코드를 못 읽음 ([필드설정]에서 종목코드 칸을 켜 주세요). "
                    "그림: %s", root / "condition_last.png")
    return items


def main():
    from capture import load_config
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    base = Path(__file__).resolve().parent
    cfg = load_config(base / "config.yaml")
    items = load_condition_items(cfg)
    print(f"\n읽은 종목 {len(items)}개:")
    for code, name in items:
        print(f"  {code} {name}")
    print("\n캡처한 그림: captures\\condition_last.png  (틀린 코드가 있으면 이 그림을 보내 주세요)")
    return 0 if items else 1


if __name__ == "__main__":
    sys.exit(main())
