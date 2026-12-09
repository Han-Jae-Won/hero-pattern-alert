"""관심종목 자동 선정: 영웅문 [0150] 조건검색 화면에서 조건식을 골라 [검색] 을 누르고, 결과 목록을 캡처해서 종목을 읽습니다.
(예전 방식 [0156] 조건검색실시간 창은 condition.keep_0156: true 일 때만 씁니다.)

  [0150] 순서: condition.name 이 들어간 조건식 이름을 글자 인식으로 찾아 클릭 → '검색' 버튼 클릭 → 결과 표('종목명' 머리줄 아래) 읽기
  자동으로 못 찾으면 calibrate.bat 5번(조건식 위치), 6번(검색 버튼 위치)으로 기록해 두세요.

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


ROW_Y: dict[str, float] = {}        # 코드 못 읽은 줄의 세로 위치 (표 그림 기준)
GRID_OFF = [0, 0]                   # 표 그림이 창 그림에서 잘린 위치
CODE_COL: list[int] = []            # 종목코드 칸 x 범위 (창 그림 기준)
NUMLIKE = re.compile(r"^[+\-]?[\d,.]+%?$")


def _codes_in(t: str) -> list[str]:
    """한 단어에서 종목코드 후보. '369,930000210' 처럼 거래량과 코드가 붙어 읽힌 것도 뒤 6자리로 떼어냄."""
    t = t.strip()
    c = _fix_code(t)
    if CODE.match(c):
        return [c]
    if "," in t:
        seg = re.sub(r"[^0-9A-Za-z]", "", t.split(",")[-1]).upper()
        if len(seg) == 9 and CODE.match(seg[3:]):      # 거래량 끝 3자리 + 코드 6자리
            return [seg[3:]]
    return []


def parse_words(words: list[tuple[str, float, float]], max_n: int = 40) -> list[tuple[str, str]]:
    """(단어, x 중심, y 중심) 목록 → [(코드, 이름)] (위에서 아래 순서, 중복 제거).
    코드를 못 읽은 줄도 숫자 칸이 3개 이상이면 종목 줄로 보고 ("", 이름) 으로 돌려준다 (이름으로 코드 찾기)."""
    rows: list[list[tuple[str, float, float]]] = []
    for w in sorted(words, key=lambda t: (t[2], t[1])):
        if rows and abs(rows[-1][0][2] - w[2]) < 8:
            rows[-1].append(w)
        else:
            rows.append([w])
    out, seen = [], set()
    for row in rows:
        row = sorted(row, key=lambda r: r[1])
        texts = [t.strip() for t, _, _ in row]
        if any(t in HEADER_WORDS for t in texts):      # 머리줄·상태줄(접속시각 등)은 종목 줄이 아님
            continue
        codes = [c for t in texts for c in _codes_in(t)]
        hn = [t for t in texts if HANGUL.search(t)]
        name = hn[0] if hn else ""
        if not codes:
            nums = sum(1 for t in texts if NUMLIKE.match(t))
            first = texts[0] if texts else ""
            if nums >= 3 and first and not NUMLIKE.match(first) and first not in NAME_SKIP:
                key = "name:" + first
                if key not in seen:
                    seen.add(key)
                    out.append(("", first))     # 이름은 맨 왼쪽 칸 (DL 처럼 영문 이름 포함)
                    ROW_Y[first] = sum(w[2] for w in row) / len(row)
            continue
        code = codes[0]
        if code in seen:
            continue
        seen.add(code)
        out.append((code, name))
        if len(out) >= max_n:
            break
    return out


NAME_SKIP = {"종목명", "종목코드", "현재가", "등락률", "대비", "거래량", "조건검색", "조건식", "검색", "실시간",
             "편입", "이탈", "시간", "전일", "매수", "매도", "필드설정", "조회", "다음", "종목",
             "접속시각", "접속", "시각", "현재시각", "서버시간", "검색시간", "편입시간"}
HEADER_WORDS = NAME_SKIP


def read_code_cell(full: Image.Image, y: float) -> str:
    """종목코드 칸의 한 칸(y 줄)만 잘라 크게 읽는다. 못 읽으면 ""."""
    if not CODE_COL or full is None:
        return ""
    cx0, cx1 = CODE_COL
    for scale, thr in ((4, 170), (5, 150), (3, 190)):
        cell = full.crop((cx0, int(y) - 12, cx1, int(y) + 12))
        txt = "".join(t for t, _, _ in _ocr_words(cell, scale, r"\d", thr))
        c = _fix_code(re.sub(r"\s", "", txt))
        if len(c) > 6:
            c = c[-6:]
        if CODE.match(c):
            return c
    return ""


def fill_codes(items: list[tuple[str, str]], full: Image.Image | None = None) -> list[tuple[str, str]]:
    """코드를 못 읽은 줄은 그 줄의 코드 칸만 다시 읽고, 그래도 없으면 이름으로 네이버 증권에서 찾는다 (이름만 보냄)."""
    out, seen = [], {c for c, _ in items if c}
    for c, n in items:
        if c:
            out.append((c, n))
            continue
        code, exact, how = "", "", ""
        if n in ROW_Y:
            code = read_code_cell(full, ROW_Y[n] + GRID_OFF[1])
            how = "코드 칸 다시 읽어"
        if not code:
            code, exact = price_ocr.code_by_name(n)
            how = "이름으로"
        if not code:
            code, exact = price_ocr.code_by_name_fuzzy(n)
            how = "비슷한 이름으로"
        if code and code not in seen:
            seen.add(code)
            out.append((code, exact or n))
            log.info("  코드 못 읽은 줄 '%s' → %s %s %s 찾음", n, how, code, exact)
        elif not code:
            log.info("  코드 못 읽은 줄 '%s' 의 코드를 이름으로도 못 찾음", n)
    return out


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
            elif re.search(r"[A-Z]", c) and HANGUL.search(n0 or ""):
                out.append((c, n0))          # 영문이 들어간 새 코드(0035S0 등)는 네이버에 없을 수 있어 그대로 둠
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


def cond_keyword(cfg: dict) -> str:
    """조건검색 화면 제목 글자. 기본 [0150]. 예전 설정 [0156] 은 keep_0156: true 가 아니면 [0150] 으로 바꿔 씀."""
    c = cfg.get("condition") or {}
    kw = str(c.get("window_keyword") or "[0150]")
    if "0156" in kw and not c.get("keep_0156"):
        kw = "[0150]"
    return kw


def _ocr(img: Image.Image, scale: int = 2):
    """→ (단어 목록, 줄 목록). 각 항목 (글자, x 중심, y 중심), 창 기준 좌표."""
    big = img.convert("RGB").resize((img.width * scale, img.height * scale), Image.LANCZOS)
    res = price_ocr.ocr_raw(big, need=r"[가-힣]")
    words, lines = [], []
    if res is None:
        return words, lines
    for line in price_ocr._get(res, "lines", []) or []:
        ws = []
        for w in price_ocr._get(line, "words", []) or []:
            r = price_ocr._get(w, "bounding_rect", {}) or {}
            x0, y0 = float(price_ocr._get(r, "x", 0)), float(price_ocr._get(r, "y", 0))
            x1 = x0 + float(price_ocr._get(r, "width", 0))
            y1 = y0 + float(price_ocr._get(r, "height", 0))
            ws.append((str(price_ocr._get(w, "text", "")).strip(), x0 / scale, y0 / scale, x1 / scale, y1 / scale))
        for t, x0, y0, x1, y1 in ws:
            words.append((t, (x0 + x1) / 2, (y0 + y1) / 2))
        if ws:
            text = "".join(t for t, *_ in ws)
            lines.append((text, (min(w[1] for w in ws) + max(w[3] for w in ws)) / 2,
                          (min(w[2] for w in ws) + max(w[4] for w in ws)) / 2))
    return words, lines


def _is_admin() -> bool:
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return True


def condition_specs(cfg: dict) -> list[tuple[str, int]]:
    """검색할 조건식 차례. (이름, 내조건식 탭 안 순번 0부터) 목록.
    condition.names 가 있으면 그대로(이름 또는 "#2" 같은 순번), 없으면 [name 또는 첫 조건식, 두 번째 조건식]."""
    c = cfg.get("condition") or {}
    names = c.get("names")
    if isinstance(names, str):
        names = [n.strip() for n in names.split(",")]
    if not names:
        names = [str(c.get("name") or "#1")]
        if c.get("use_second", True) is not False:
            names.append("#2")
    out = []
    for n in names:
        n = str(n or "").strip()
        m = re.fullmatch(r"#(\d+)", n)
        out.append(("", int(m.group(1)) - 1) if m else (n, 0))
    return [x for i, x in enumerate(out) if x not in out[:i]]


def total_limit(cfg: dict) -> int:
    """하루 판정할 총 종목 수 (조건식 여러 개를 합친 수). 0 = 제한 없음."""
    c = cfg.get("condition") or {}
    lim = int(c.get("total_max", 50) or 0)
    mx = int(c.get("max_stocks") or 0)
    if mx > 0:
        lim = min(lim, mx) if lim > 0 else mx
    return lim


def find_search_button(img):
    """[0150] 위 줄의 분홍(빨간 테두리) [검색] 버튼 가운데를 그림에서 찾는다. 못 찾으면 None."""
    import numpy as np
    a = np.asarray(img.convert("RGB")).astype(int)[:60]
    m = (a[:, :, 0] > 235) & (a[:, :, 1] > 170) & (a[:, :, 1] < 230) & (a[:, :, 2] > 170) & (a[:, :, 2] < 230)
    col = m.sum(axis=0) >= 10
    best, run, start = None, 0, 0
    for x, v in enumerate(list(col) + [False]):
        if v:
            if run == 0: start = x
            run += 1
        else:
            if run >= 40 and (best is None or run > best[1] - best[0]):
                best = (start, x)
            run = 0
    if not best: return None
    ys = np.nonzero(m[:, best[0]:best[1]].any(axis=1))[0]
    return ((best[0] + best[1]) // 2, int((ys.min() + ys.max()) // 2))


def _find_name(lines, name: str):
    """OCR 줄에서 조건식 이름 줄을 찾는다. 글자가 조금 틀려도(유사도 0.6↑) 찾음. 없으면 None."""
    import difflib
    name = _nospace(name)
    if not name:
        return None
    exact = [ln for ln in lines if name in _nospace(ln[0])]
    if exact:
        return exact[0]
    best = max(((difflib.SequenceMatcher(None, name, _nospace(ln[0])).ratio(), ln) for ln in lines
                if HANGUL.search(ln[0])), default=(0, None), key=lambda x: x[0])
    return best[1] if best[0] >= 0.6 else None


def run_search(win, hwnd, cfg: dict, name=None, idx: int = 0, use_offset: bool = True) -> str:
    """[0150] 에서 조건식을 고르고 [검색] 을 누른다. 결과 문장을 돌려준다.
    name 이 None 이면 condition.name. 이름이 비면 내조건식 탭의 idx 번째(0부터) 조건식.
    누른 자리는 captures/condition_clicks.png 에 빨간 원으로 남긴다."""
    import time
    c = cfg.get("condition") or {}
    l, t, _, _ = win.window_rect(hwnd)
    if name is None:
        name = str(c.get("name") or "")
    shown = name
    name = str(name).replace(" ", "")
    img = win.capture_screen(hwnd)
    words, lines = _ocr(img)
    msg = []
    if not _is_admin():
        log.warning("관리자 권한이 아니라 영웅문(관리자) 창 클릭이 막힐 수 있습니다 → .bat 을 관리자 권한으로 실행하세요")
    pts: list[tuple[int, int, str]] = []
    _click0 = win.click
    _win0 = win          # 아래에서 win 을 _W 로 바꾸므로 원래 모듈을 따로 잡아 둠 (안 그러면 무한 재귀)
    # 내조건식 목록은 한 번 누르면 골라지기만 하고, 두 번 눌러야 그 조건식을 불러옴 (12-09 실PC: 한 번 누르면 두 조건식 결과가 같았음)
    dbl = c.get("double_click", True) is not False

    class _W:            # 누른 자리 기록용
        def __getattr__(self, k):
            return getattr(_win0, k)

        def click(self, x, y, tag=""):
            pts.append((x - l, y - t, tag))
            log.info("  클릭 화면좌표 (%d,%d) = 창 안 (%d,%d)", x, y, x - l, y - t)
            _click0(x, y)
    win = _W()
    off = c.get("condition_offset") if use_offset else None

    def click_offset():
        win.click(l + int(off[0]), t + int(off[1]))
        if dbl:
            time.sleep(0.1)
            win.click(l + int(off[0]), t + int(off[1]))
        msg.append("조건식 클릭(설정 위치)")

    if name:
        # 이름이 화면에 보이면 이름을 누른다 (설정 위치가 어긋나 빈 곳을 누르는 일 방지). 못 찾을 때만 설정 위치
        hit = _find_name(lines, name)
        tab = [w for w in words if w[0] == "내조건식"]
        if not hit and tab:
            win.click(l + int(tab[0][1]), t + int(tab[0][2]))      # 왼쪽 '내조건식' 탭을 먼저 연다
            time.sleep(1.0)
            words, lines = _ocr(win.capture_screen(hwnd))
            hit = _find_name(lines, name)
        if hit:
            win.click(l + int(hit[1]), t + int(hit[2]))
            if dbl:
                time.sleep(0.1)
                win.click(l + int(hit[1]), t + int(hit[2]))
            msg.append(f"조건식 '{hit[0]}' 클릭")
        elif off:
            click_offset()
        else:
            msg.append(f"조건식 '{shown}' 을 화면에서 못 찾음 (calibrate.bat 5번)")
    elif off:
        click_offset()
    else:
        # 이름이 없으면 '내조건식' 탭 아래 첫 번째 조건식
        tab = [w for w in words if w[0] == "내조건식"]
        if tab and idx > 0:            # 두 번째 이후는 탭을 먼저 눌러 목록을 확실히 펼침
            win.click(l + int(tab[0][1]), t + int(tab[0][2]))
            time.sleep(1.0)
            words, lines = _ocr(win.capture_screen(hwnd))
            tab = [w for w in words if w[0] == "내조건식"] or tab
        first = []
        if tab:
            tx, ty = tab[0][1], tab[0][2]
            first = sorted([ln for ln in lines if ty + 30 < ln[2] < ty + 400 and ln[1] < tx + 40
                            and HANGUL.search(ln[0]) and ln[0] not in NAME_SKIP], key=lambda ln: ln[2])
        if len(first) > idx:
            win.click(l + int(first[idx][1]), t + int(first[idx][2]))
            if dbl:
                time.sleep(0.1)
                win.click(l + int(first[idx][1]), t + int(first[idx][2]))
            msg.append(f"내조건식 {idx + 1}번째 조건식 '{first[idx][0]}' 클릭")
        elif idx > 0:
            msg.append(f"내조건식 {idx + 1}번째 조건식을 못 찾음 (조건식이 {len(first)}개)")
            log.info("조건검색: %s", msg[-1])
            return "없음"
        else:
            msg.append("condition.name 이 비어 있어 지금 골라진 조건식으로 검색")
    time.sleep(1.0)
    # [검색] 버튼은 화면에서 (분홍 버튼 그림 → 글자) 먼저 찾는다 (설정 위치는 화면 배율이 바뀌면 표 안을 누르게 됨). 못 찾을 때만 설정 위치
    if msg and "클릭" in msg[0]:                    # 조건식을 누른 뒤 화면이 바뀌었을 수 있어 다시 읽음
        words, lines = _ocr(win.capture_screen(hwnd))
    btns = [w for w in words if w[0] in ("검색", "조건검색", "검색실행")]
    exact = [w for w in btns if w[0] in ("검색", "검색실행")] or btns
    anchor = [w for w in words if w[0] in ("다음", "초기화")]    # [검색] 은 [다음]·[초기화] 와 같은 줄
    pix = find_search_button(win.capture_screen(hwnd))      # 분홍 [검색] 버튼을 그림으로 먼저
    if pix:
        win.click(l + int(pix[0]), t + int(pix[1]))
        msg.append(f"검색 버튼 클릭(분홍 버튼 {pix})")
    elif exact and anchor:
        b = min(exact, key=lambda w: abs(w[2] - anchor[0][2]) + abs(w[1] - anchor[0][1]) / 1000)
    elif exact:
        b = min(exact, key=lambda w: w[2])          # 맨 위 줄 버튼
    if pix:
        pass
    elif exact:
        win.click(l + int(b[1]), t + int(b[2]))
        msg.append(f"'{b[0]}' 버튼 클릭")
    elif c.get("search_button_offset"):
        off2 = c["search_button_offset"]
        win.click(l + int(off2[0]), t + int(off2[1]))
        msg.append("검색 클릭(설정 위치)")
    else:
        msg.append("'검색' 버튼을 못 찾음 (calibrate.bat 6번)")
    time.sleep(float(c.get("wait_after_search", 3.0)))
    try:
        from PIL import ImageDraw
        mark = img.convert("RGB").copy()
        d = ImageDraw.Draw(mark)
        for x, y, _ in pts:
            d.ellipse((x - 12, y - 12, x + 12, y + 12), outline=(255, 0, 0), width=3)
        p = Path(__file__).resolve().parent / "captures" / (
            "condition_clicks.png" if idx == 0 and use_offset else f"condition_clicks_{idx + 1}.png")
        mark.save(p)
        msg.append(f"누른 자리 그림 {p.name}")
    except Exception:
        pass
    out = ", ".join(msg)
    log.info("조건검색: %s", out)
    return out


def _has_digits(img: Image.Image) -> bool:
    big = img.convert("RGB").resize((img.width * 2, img.height * 2), Image.LANCZOS)
    res = price_ocr.ocr_raw(big)
    return bool(res is not None and any(re.search(r"\d", str(price_ocr._get(ln, "text", "")))
                                        for ln in (price_ocr._get(res, "lines", []) or [])))


def _nospace(t: str) -> str:
    return re.sub(r"\s+", "", t)


FOOT_KEYS = ("관심저장", "조건만족", "검색결과", "전체검색", "비교분석", "성과검증")
PANEL_KEYS = ("내조건식", "추천식", "분류별", "가나다순", "리스트", "편집")


def _foot_y(words, lines, hy) -> float | None:
    ys = [ln[2] for ln in lines if ln[2] > hy + 20 and any(k in _nospace(ln[0]) for k in FOOT_KEYS)]
    ys += [w[2] for w in words if w[2] > hy + 20 and any(k in _nospace(w[0]) for k in FOOT_KEYS)]
    return min(ys) if ys else None


def _table_left(words, head, width: int) -> int:
    """결과 표 왼쪽 끝. 머리줄에 '종목명' 이 안 읽혀도 종목명 칸이 잘리지 않게
    왼쪽 조건식 목록(내조건식 탭 등)의 오른쪽 끝을 쓰고, 없으면 첫 머리칸에서 한 칸만큼 더 왼쪽."""
    panel = [w[1] for w in words if any(k in _nospace(w[0]) for k in PANEL_KEYS) and w[1] < width * 0.3]
    if panel:
        return int(max(panel) + 45)
    first = min((w[1] for w in head), default=0)
    has_name = any("종목명" in _nospace(w[0]) for w in head)
    return int(max(0, first - (60 if has_name else 60 + width * 0.15)))


def grid_crop(img: Image.Image, words=None, lines=None) -> Image.Image:
    """결과 표의 머리줄('종목명'·'종목코드') 아래, 아래쪽 버튼 줄 위만 잘라낸다. 못 찾으면 그대로."""
    if words is None:
        words, lines = _ocr(img)
    # 글자 사이가 벌어진 머리줄('종 목 명')도 찾도록 줄 단위로, 띄어쓰기 없이 비교
    hs = [ln for ln in lines if ("종목명" in _nospace(ln[0]) or "종목코드" in _nospace(ln[0]))]
    hs += [(w[0], w[1], w[2]) for w in words if w[0] in ("종목명", "종목코드")]
    if not hs:
        return img
    y = min(h[2] for h in hs)
    row = [w for w in words if abs(w[2] - y) < 8]
    x = _table_left(words, row, img.width)
    fy = _foot_y(words, lines, y)
    bottom = int(fy) - 12 if fy else img.height
    GRID_OFF[:] = [x, int(y) + 10]
    return img.crop((x, int(y) + 10, img.width, max(int(y) + 20, bottom)))


def _prep(img: Image.Image, scale: int = 3, thr: int = 170) -> Image.Image:
    """확대 + 흑백: 선택 줄의 하늘색 바탕·줄무늬 바탕은 흰색, 검정·빨강·파랑 글자는 검정으로."""
    big = img.convert("L").resize((img.width * scale, img.height * scale), Image.LANCZOS)
    return big.point(lambda v: 255 if v > thr else 0).convert("RGB")


def _ocr_words(img: Image.Image, scale: int, need, thr: int = 170) -> list[tuple[str, float, float]]:
    res = price_ocr.ocr_raw(_prep(img, scale, thr), need=need)
    out = []
    for line in (price_ocr._get(res, "lines", []) or []) if res is not None else []:
        for w in price_ocr._get(line, "words", []) or []:
            r = price_ocr._get(w, "bounding_rect", {}) or {}
            x = float(price_ocr._get(r, "x", 0)) + float(price_ocr._get(r, "width", 0)) / 2
            y = float(price_ocr._get(r, "y", 0)) + float(price_ocr._get(r, "height", 0)) / 2
            out.append((str(price_ocr._get(w, "text", "")).strip(), x / scale, y / scale))
    return out


def _vline(img: Image.Image, x0: int, x1: int, y0: int, y1: int) -> int | None:
    """x0~x1 사이에서 표의 세로 칸막이 선(위아래로 길게 이어진 회색 선) x 위치. 없으면 None."""
    import numpy as np
    a = np.asarray(img.convert("L").crop((x0, y0, x1, y1))).astype(int)
    if a.size == 0:
        return None
    frac = (a < 230).mean(axis=0)
    i = int(frac.argmax())
    return x0 + i if frac[i] > 0.6 else None


def read_columns(full: Image.Image, words, lines, dump: Path | None = None) -> list[tuple[str, str]] | None:
    """머리줄에서 '종목코드'·'종목명' 칸 위치를 찾아 그 칸만 잘라 따로 읽는다. 칸을 못 찾으면 None."""
    hs = [w for w in words if "코드" in w[0] or "종목명" in _nospace(w[0])]
    if not hs:
        return None
    hy = min(w[2] for w in hs)
    head = sorted([w for w in words if abs(w[2] - hy) < 8], key=lambda w: w[1])
    code_h = [w for w in head if "코드" in w[0]]
    if not code_h:       # 머리칸이 '코 드' 처럼 갈라져 읽혔으면 줄 단위로
        code_h = [(ln[0], ln[1], ln[2]) for ln in lines if "종목코드" in _nospace(ln[0]) and abs(ln[2] - hy) < 8]
    if not code_h:       # 그래도 없으면 이미 읽힌 코드들의 x 위치(중앙값)
        xs = sorted(w[1] for w in words if w[2] > hy and CODE.match(_fix_code(w[0])))
        if not xs:
            return None
        code_h = [("종목코드", xs[len(xs) // 2], hy)]
        head = sorted(head + code_h, key=lambda w: w[1])
    fy = _foot_y(words, lines, hy)
    y0, y1 = int(hy) + 12, (int(fy) - 12 if fy else full.height)

    def bounds(w):
        if w not in head:
            return int(max(0, w[1] - 90)), int(min(full.width, w[1] + 90))
        i = head.index(w)
        left = (head[i - 1][1] + w[1]) / 2 if i > 0 else w[1] - 90
        right = (head[i + 1][1] + w[1]) / 2 if i + 1 < len(head) else w[1] + 90
        return int(max(0, left)), int(min(full.width, right))

    cx0, cx1 = bounds(code_h[0])
    v = _vline(full, cx0, int(code_h[0][1]) - 20, y0, y1)   # 거래량 칸 숫자가 섞이지 않게 칸막이 선 오른쪽부터
    if v:
        cx0 = v + 2
    CODE_COL[:] = [cx0, cx1]
    ccrop = full.crop((cx0, y0, cx1, y1))
    cw = _ocr_words(ccrop, 3, r"\d")
    name_h = [w for w in head if "종목명" in _nospace(w[0])]
    if name_h:
        nx0, nx1 = bounds(name_h[0])
    else:                    # '종목명' 머리칸이 안 읽히면 표 왼쪽 끝 ~ 첫 머리칸 왼쪽 경계
        nx0 = _table_left(words, head, full.width)
        nx1 = bounds(head[0])[0] if head else nx0 + 200
    nw = _ocr_words(full.crop((nx0, y0, max(nx0 + 20, nx1), y1)), 3, None)
    if dump:
        try:
            ccrop.save(dump.with_name("condition_codes.png"))
            dump.write_text("\n".join(f"code {t} y={y:.0f}" for t, _, y in cw) + "\n" +
                            "\n".join(f"name {t} y={y:.0f}" for t, _, y in nw), encoding="utf-8")
        except Exception:
            pass
    rows: list[tuple[float, str]] = []
    for t, _, y in sorted(cw, key=lambda w: w[2]):
        c = _fix_code(re.sub(r"\s", "", t))
        if len(c) > 6:                     # 앞 칸 숫자가 붙었으면 뒤 6자리
            c = c[-6:]
        if CODE.match(c) and all(abs(y - ry) > 8 for ry, _ in rows):
            rows.append((y, c))
    out = []
    for y, c in rows:
        ns = [t for t, _, ny in nw if abs(ny - y) < 10 and t]
        out.append((c, " ".join(ns)))
    return out


def result_count(words, lines) -> int | None:
    """아래쪽 '검색결과 22' 의 숫자. 못 읽으면 None."""
    for key in ("검색결과", "조건만족종목"):
        lab = [w for w in words if _nospace(w[0]) == key] or [ln for ln in lines if key in _nospace(ln[0])]
        if not lab:
            continue
        lx, ly = lab[0][1], lab[0][2]
        nums = [w for w in words if abs(w[2] - ly) < 10 and w[1] > lx and re.fullmatch(r"\d{1,4}", w[0])]
        if nums:
            return int(min(nums, key=lambda w: w[1])[0])
    return None


def load_condition_items(cfg: dict, chart_hwnd=None) -> list[tuple[str, str]]:
    """조건검색 창([0150])을 찾아 검색하고 캡처해서 종목 목록을 돌려준다. 못 읽으면 []."""
    import win
    c = cfg.get("condition") or {}
    kw = cond_keyword(cfg)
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
    root = Path(__file__).resolve().parent / cfg.get("output_dir", "captures")
    root.mkdir(parents=True, exist_ok=True)
    lim = total_limit(cfg)
    if "0150" not in kw:          # 예전 [0156] 방식: 조건식 하나만
        try:
            if (c.get("combo_offset") and select_by_click(hwnd, cfg)) or \
                    (not c.get("combo_offset") and select_condition(hwnd, c.get("name", ""))):
                import time
                time.sleep(float(c.get("wait_after_open", 3.0)))
        except Exception as e:
            log.info("조건식 자동 선택 건너뜀: %s", e)
        items = _read_results(win, hwnd, cfg, root, "")
        if chart_hwnd:
            win.bring_to_front(chart_hwnd)
        return items[:lim] if lim > 0 else items
    specs = condition_specs(cfg)
    items: list[tuple[str, str]] = []
    for i, (name, idx) in enumerate(specs):
        if lim > 0 and len(items) >= lim:
            break
        label = name or f"내조건식 {idx + 1}번째"
        if i > 0:
            log.info("종목 %d개 < %d개 → %d번째 조건식(%s)으로 더 찾습니다", len(items), lim, i + 1, label)
        try:
            r = run_search(win, hwnd, cfg, name=name if (name or i > 0) else None, idx=idx, use_offset=(i == 0))
        except Exception as e:
            log.info("조건식 자동 선택·검색 건너뜀: %s", e)
            r = ""
        if r == "없음":
            continue
        got = _read_results(win, hwnd, cfg, root, "" if i == 0 else f"_{i + 1}")
        have = {cd for cd, _ in items}
        add = [(cd, n) for cd, n in got if cd not in have]
        if i > 0 and got and not add:
            log.warning("%d번째 조건식 결과가 앞 조건식과 똑같습니다 → 조건식이 안 바뀌었을 수 있음 (그림 condition_clicks_%d.png)",
                        i + 1, i + 1)
        if i > 0:
            log.info("%d번째 조건식에서 %d종목 (겹치지 않는 새 종목 %d개)", i + 1, len(got), len(add))
        items += add
    if chart_hwnd:
        win.bring_to_front(chart_hwnd)
    if lim > 0 and len(items) > lim:
        log.info("조건검색 종목 %d개 중 앞 %d개만 판정 (condition.total_max)", len(items), lim)
        items = items[:lim]
    if len(specs) > 1:
        log.info("조건검색 최종 %d종목", len(items))
    return items


def _read_results(win, hwnd, cfg: dict, root: Path, suffix: str) -> list[tuple[str, str]]:
    """지금 [0150] 화면의 검색 결과 표를 읽어 (코드, 이름) 목록을 돌려준다."""
    c = cfg.get("condition") or {}
    img = win.capture_screen(hwnd)
    img.save(root / f"condition_last{suffix}.png")
    mx = 0                                   # 개수 제한은 load_condition_items 에서 합친 뒤에
    full = img
    ROW_Y.clear()
    GRID_OFF[:] = [0, 0]
    CODE_COL.clear()
    fw, fl = _ocr(full)
    total = result_count(fw, fl)
    if total == 0:
        log.warning("검색결과 0종목 (조건에 맞는 종목 없음)")
        return []
    img = grid_crop(full, fw, fl)
    if img is not full:
        img.save(root / f"condition_grid{suffix}.png")
        if not any(w[0] for w in _ocr(img)[0]) and not _has_digits(img):
            log.warning("검색 결과 표가 비어 있습니다 (조건에 맞는 종목이 없거나 검색이 안 됨). 그림: %s",
                        root / f"condition_last{suffix}.png")
            return []
    else:
        log.info("결과 표 머리줄('종목명'·'종목코드')을 못 찾아 창 전체를 읽습니다")
    items = read_list(img, mx if mx > 0 else 10_000)
    try:                     # 종목코드 칸만 잘라 따로 읽은 결과와 합침 (줄 통째 인식에서 빠진 종목 보충)
        col = read_columns(full, fw, fl, root / f"condition_words{suffix}.txt")
    except Exception as e:
        col = None
        log.info("종목코드 칸 따로 읽기 실패: %s", e)
    if col:
        have = {c for c, _ in items if c}
        names = {n for c, n in items if not c}
        add = [(c, n) for c, n in col if c not in have]
        if add:
            log.info("종목코드 칸에서 %d종목 더 읽음: %s", len(add), ", ".join(c for c, _ in add))
        # 코드 칸에서 찾은 종목의 이름은 이름만 있던 줄에서 지움 (중복 방지)
        items = [(c, n) for c, n in items if c or n not in {x for _, x in add}] + add
        del names
    if not items:
        log.info("종목코드 칸이 안 보여 종목명으로 읽어 코드를 찾습니다")
        items = read_by_names(img, mx if mx > 0 else 10_000)
    if any(not c for c, _ in items):
        items = fill_codes(items, full)
    if items and (cfg.get("condition") or {}).get("name_lookup", True) is not False:
        # 글자 인식으로 읽은 이름이 틀릴 수 있어, 코드로 네이버 증권 이름을 찾아 바꾸고
        # 없는 코드(시각 등을 코드로 잘못 읽은 것)는 뺀다 (코드만 보냄)
        items = verify_items(items)
    if total and len(items) < total:
        log.warning("검색결과 %d종목 중 %d종목만 읽음 (빠진 종목은 condition_grid.png 확인, 결과가 많으면 창을 늘려 한 화면에 보이게)",
                    total, len(items))
    elif total:
        log.info("검색결과 %d종목 모두 읽음", total)
    if not items:
        log.warning("조건검색 목록에서 종목코드를 못 읽음 ([필드설정]에서 종목코드 칸을 켜 주세요). "
                    "그림: %s", root / f"condition_last{suffix}.png")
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
