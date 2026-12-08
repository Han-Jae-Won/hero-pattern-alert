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


TIME_LIKE = re.compile(r"\d{1,2}[:.;시]\d{2}")     # 03:07:24, 15.20 처럼 시각


def _fix_code(t: str) -> str:
    t = t.strip().upper().replace("O", "0").replace("I", "1").replace("L", "1")
    if TIME_LIKE.search(t) or re.search(r"[,/]", t):    # 시각·날짜·가격(1,234)은 코드가 아님
        return ""
    t = re.sub(r"[^0-9A-Z]", "", t)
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
        texts = [t.strip() for t, _, _ in row]
        if any(t in HEADER_WORDS for t in texts):      # 머리줄·상태줄(접속시각 등)은 종목 줄이 아님
            continue
        codes = [_fix_code(t) for t in texts if CODE.match(_fix_code(t))]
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
             "편입", "이탈", "시간", "전일", "매수", "매도", "필드설정", "조회", "다음", "종목",
             "접속시각", "접속", "시각", "현재시각", "서버시간", "검색시간", "편입시간"}
HEADER_WORDS = NAME_SKIP


def verify_items(items: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """네이버 증권에서 코드로 이름을 찾아 진짜 종목만 남긴다.
    한 종목도 확인되지 않으면(인터넷 막힘 등) 이름이 머리말이 아닌 것만 그대로 둔다."""
    import price_ocr
    checked = [(c, price_ocr.name_by_code(c)) for c, _ in items]
    if any(n for _, n in checked):
        out = []
        for (c, n0), (_, n) in zip(items, checked):
            if n:
                out.append((c, n))
            else:
                log.info("  %s %s: 없는 종목코드라 뺌 (글자 인식 오류로 봄)", c, n0)
        return out
    if items and price_ocr.name_by_code("005930"):     # 인터넷은 되는데 하나도 없으면 모두 엉터리
        for c, n in items:
            log.info("  %s %s: 없는 종목코드라 뺌 (글자 인식 오류로 봄)", c, n)
        return []
    return [(c, n) for c, n in items if n not in NAME_SKIP]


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
        dump_controls(hwnd, kids)
        log.info("조건식 목록(콤보박스)을 못 찾음 → [0156] 에서 조건식을 직접 골라 두거나 "
                 "calibrate.bat 5번으로 조건식 목록 위치를 기록하세요")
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


def dump_controls(hwnd, kids=None) -> None:
    """[0156] 창 안 컨트롤 목록을 captures/condition_controls.txt 에 남긴다 (진단용)."""
    import win32gui
    try:
        if kids is None:
            kids = []
            win32gui.EnumChildWindows(hwnd, lambda c_, _: kids.append(c_), None)
        l, t, _, _ = win32gui.GetWindowRect(hwnd)
        lines = [f"창: {win32gui.GetWindowText(hwnd)} {win32gui.GetClassName(hwnd)}"]
        for k in kids:
            r = win32gui.GetWindowRect(k)
            lines.append(f"{win32gui.GetClassName(k):<28} vis={int(bool(win32gui.IsWindowVisible(k)))} "
                         f"({r[0]-l},{r[1]-t})~({r[2]-l},{r[3]-t}) '{win32gui.GetWindowText(k)[:30]}'")
        p = Path(__file__).resolve().parent / "captures" / "condition_controls.txt"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("\n".join(lines), encoding="utf-8")
        log.info("  컨트롤 목록 저장: %s", p)
    except Exception as e:
        log.info("  컨트롤 목록 저장 실패: %s", e)


def select_by_click(hwnd, cfg: dict) -> bool:
    """condition.combo_offset 이 있으면 그 자리(조건식 목록)를 눌러 펼치고 combo_index 번째를 고른다."""
    import time
    import pyautogui
    import win
    c = cfg.get("condition") or {}
    off = c.get("combo_offset")
    if not off:
        return False
    l, t, _, _ = win.window_rect(hwnd)
    win.click(l + int(off[0]), t + int(off[1]))
    time.sleep(0.8)
    pyautogui.press("home")
    for _ in range(max(0, int(c.get("combo_index", 1)) - 1)):
        pyautogui.press("down")
        time.sleep(0.1)
    pyautogui.press("enter")
    log.info("조건식 목록을 눌러 %s번째 조건식을 고름 (condition.combo_offset)", c.get("combo_index", 1))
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
        if (c.get("combo_offset") and select_by_click(hwnd, cfg)) or \
                (not c.get("combo_offset") and select_condition(hwnd, c.get("name", ""))):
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
        # 글자 인식으로 읽은 이름이 틀릴 수 있어, 코드로 네이버 증권 이름을 찾아 바꾸고
        # 없는 코드(시각 등을 코드로 잘못 읽은 것)는 뺀다 (코드만 보냄)
        items = verify_items(items)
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
