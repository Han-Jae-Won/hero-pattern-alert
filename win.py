"""Windows 전용 도우미: 영웅문 차트 창 찾기, 앞으로 가져오기, 캡처, 키 입력."""
from __future__ import annotations

import dpi  # noqa: F401  반드시 pyautogui 보다 먼저 (멀티 모니터·배율 좌표)

import ctypes
import re
import time

import mss
import pyautogui
import win32con
import win32gui
import win32ui
from PIL import Image

# 화면 배율(125%, 150%)·멀티 모니터 좌표는 dpi.py 가 맞춘다 (모니터별 DPI 인식)
import win32api  # noqa: E402

pyautogui.FAILSAFE = True   # 마우스를 화면 왼쪽 위 구석으로 옮기면 즉시 중단
pyautogui.PAUSE = 0.05

WM_MDIACTIVATE = 0x0222


# 우리 프로그램 창(제어판·라벨링·로그인 정보 창 = tkinter, 검은 창 = 콘솔)은 영웅문 창 찾기에서 뺀다.
# 제목에 '영웅문' 이 들어가도 영웅문 본창·로그인 창으로 잘못 잡지 않게.
OWN_CLASSES = {"TkTopLevel", "TkChild", "Tk", "ConsoleWindowClass", "CASCADIA_HOSTING_WINDOW_CLASS"}


def is_own_window(h) -> bool:
    try:
        return win32gui.GetClassName(win32gui.GetAncestor(h, 2) or h) in OWN_CLASSES
    except Exception:
        return False


def top_windows() -> list:
    """최상위 창 목록 (우리 프로그램 창 제외)."""
    tops = []
    win32gui.EnumWindows(lambda h, _: tops.append(h), None)
    return [h for h in tops if not is_own_window(h)]


def _all_windows():
    """모든 최상위 창과 그 하위 창(MDI 자식 포함)의 핸들 목록 (우리 프로그램 창 제외)."""
    tops = top_windows()
    out = []
    for h in tops:
        out.append(h)
        try:
            win32gui.EnumChildWindows(h, lambda c, _: out.append(c), None)
        except Exception:
            pass
    return out


def find_chart_window(keyword: str):
    """제목에 keyword가 들어간 보이는 창 중 가장 큰 것."""
    best, best_area = None, 0
    for h in _all_windows():
        try:
            if not win32gui.IsWindowVisible(h):
                continue
            title = win32gui.GetWindowText(h)
        except Exception:
            continue
        if keyword in title:
            l, t, r, b = win32gui.GetWindowRect(h)
            area = (r - l) * (b - t)
            if area > best_area:
                best, best_area = h, area
    return best


def window_title(hwnd) -> str:
    return win32gui.GetWindowText(hwnd)


def window_rect(hwnd):
    return win32gui.GetWindowRect(hwnd)  # (left, top, right, bottom) 화면 좌표


def bring_to_front(hwnd):
    """영웅문 본창을 앞으로, 그 안의 차트(MDI 자식)를 활성화."""
    root = win32gui.GetAncestor(hwnd, 2)  # GA_ROOT
    try:
        if win32gui.IsIconic(root):
            win32gui.ShowWindow(root, win32con.SW_RESTORE)
    except Exception:
        pass
    try:
        # Alt 키를 한 번 눌러야 SetForegroundWindow가 막히지 않는 경우가 많다
        pyautogui.press("alt")
        win32gui.SetForegroundWindow(root)
    except Exception:
        pass
    if root != hwnd:
        # 영웅문이 관리자 권한이고 이 프로그램은 아니면 '액세스 거부' 가 날 수 있음 → 무시하고 계속
        try:
            parent = win32gui.GetParent(hwnd)
            if parent:
                win32gui.SendMessage(parent, WM_MDIACTIVATE, hwnd, 0)
            win32gui.BringWindowToTop(hwnd)
        except Exception:
            pass
    time.sleep(0.3)


def capture_screen(hwnd) -> Image.Image:
    l, t, r, b = window_rect(hwnd)
    with mss.mss() as sct:
        shot = sct.grab({"left": l, "top": t, "width": r - l, "height": b - t})
    return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")


def capture_printwindow(hwnd) -> Image.Image:
    l, t, r, b = window_rect(hwnd)
    w, h = r - l, b - t
    hwnd_dc = win32gui.GetWindowDC(hwnd)
    mfc_dc = win32ui.CreateDCFromHandle(hwnd_dc)
    save_dc = mfc_dc.CreateCompatibleDC()
    bmp = win32ui.CreateBitmap()
    bmp.CreateCompatibleBitmap(mfc_dc, w, h)
    save_dc.SelectObject(bmp)
    ctypes.windll.user32.PrintWindow(hwnd, save_dc.GetSafeHdc(), 2)  # PW_RENDERFULLCONTENT
    info = bmp.GetInfo()
    data = bmp.GetBitmapBits(True)
    img = Image.frombuffer("RGB", (info["bmWidth"], info["bmHeight"]), data, "raw", "BGRX", 0, 1)
    win32gui.DeleteObject(bmp.GetHandle())
    save_dc.DeleteDC()
    mfc_dc.DeleteDC()
    win32gui.ReleaseDC(hwnd, hwnd_dc)
    return img


def _set_clipboard(text: str) -> bool:
    try:
        import win32clipboard
        win32clipboard.OpenClipboard()
        try:
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardText(text, win32con.CF_UNICODETEXT)
        finally:
            win32clipboard.CloseClipboard()
        return True
    except Exception:
        return False


def type_code(hwnd, offset, code: str, press_enter: bool = True, method: str = "slow"):
    """차트 창의 종목코드 입력칸을 클릭하고 코드를 입력.
    method: type = 빠르게 입력(기본) / slow = 한 글자씩 천천히 / paste = 클립보드 붙여넣기"""
    l, t, _, _ = window_rect(hwnd)
    x, y = l + offset[0], t + offset[1]
    click(x, y)
    time.sleep(0.25 if method == "type" else 0.5)
    pyautogui.hotkey("ctrl", "a")
    pyautogui.press("end")                      # 전체 선택이 안 되는 입력칸도 있어 끝에서 지움
    for _ in range(8):
        pyautogui.press("backspace")
    if method == "paste" and _set_clipboard(code):
        pyautogui.hotkey("ctrl", "v")
        time.sleep(0.3)
    elif method in ("slow", "paste"):
        for ch in code:
            pyautogui.press(ch)
            time.sleep(0.12)
        time.sleep(0.2)
    else:
        pyautogui.typewrite(code, interval=0.05)
    if press_enter:
        pyautogui.press("enter")


def wait_title_change(hwnd, old_title: str, timeout: float) -> bool:
    """종목이 바뀌면 창 제목(시장·외국인보유 등)이 바뀌므로 그것으로 전환 완료를 확인."""
    end = time.time() + timeout
    while time.time() < end:
        if window_title(hwnd) != old_title:
            return True
        time.sleep(0.1)
    return False


def mouse_pos():
    return pyautogui.position()


WM_MDIMAXIMIZE = 0x0225


def maximize(hwnd):
    """영웅문 본창과 그 안의 차트 창(MDI 자식)을 최대화(전체창)."""
    root = win32gui.GetAncestor(hwnd, 2)  # GA_ROOT
    try:
        win32gui.ShowWindow(root, win32con.SW_MAXIMIZE)
    except Exception:
        pass
    if root != hwnd:
        parent = win32gui.GetParent(hwnd)
        try:
            if parent:
                win32gui.SendMessage(parent, WM_MDIMAXIMIZE, hwnd, 0)
            else:
                win32gui.ShowWindow(hwnd, win32con.SW_MAXIMIZE)
        except Exception:
            try:
                win32gui.ShowWindow(hwnd, win32con.SW_MAXIMIZE)
            except Exception:
                pass
    time.sleep(0.8)   # 차트가 새 크기로 다시 그려질 때까지


# ------------------------------------------------------------------ 멀티 모니터
MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP = 0x0002, 0x0004


def click(x: int, y: int):
    """화면 좌표 (x, y) 클릭. 보조 모니터(왼쪽·위쪽이면 음수 좌표)에서도 정확히 누르도록
    pyautogui 대신 SetCursorPos 로 옮긴 뒤 그 자리에서 누른다."""
    ctypes.windll.user32.SetCursorPos(int(x), int(y))
    time.sleep(0.05)
    ctypes.windll.user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(0.03)
    ctypes.windll.user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)


def _monitor_dpi(hmon) -> int:
    try:
        x, y = ctypes.c_uint(), ctypes.c_uint()
        ctypes.windll.shcore.GetDpiForMonitor(ctypes.c_void_p(int(hmon)), 0, ctypes.byref(x), ctypes.byref(y))
        return int(x.value)
    except Exception:
        return 96


def monitors() -> list[dict]:
    """모니터 목록. no 는 1부터 (주 모니터가 1번), rect/work 는 가상 화면 좌표 (l, t, r, b)."""
    out = []
    for hmon, _, _ in win32api.EnumDisplayMonitors(None, None):
        info = win32api.GetMonitorInfo(hmon)
        out.append({"handle": int(hmon), "rect": tuple(info["Monitor"]), "work": tuple(info["Work"]),
                    "primary": bool(info.get("Flags", 0) & 1), "device": info.get("Device", ""),
                    "scale": round(_monitor_dpi(hmon) / 96 * 100)})
    out.sort(key=lambda m: (not m["primary"], m["rect"][0], m["rect"][1]))
    for i, m in enumerate(out, 1):
        m["no"] = i
    return out


def monitor_no(hwnd) -> int:
    """창이 가장 많이 걸쳐 있는 모니터 번호 (못 찾으면 0)."""
    try:
        h = int(win32api.MonitorFromWindow(hwnd, 2))  # MONITOR_DEFAULTTONEAREST
    except Exception:
        return 0
    for m in monitors():
        if m["handle"] == h:
            return m["no"]
    return 0


def pick_monitor(setting) -> int:
    """config chart_monitor 값 → 모니터 번호.
    auto(기본) = 주 모니터가 아닌 것 중 세로 해상도가 가장 작은 모니터, 모니터가 하나면 그 모니터.
    0 = 옮기지 않음, 1·2… = 그 번호."""
    s = str(setting if setting is not None else "auto").strip().lower()
    if s in ("", "auto", "작은", "small"):
        mons = monitors()
        if len(mons) <= 1:
            return 1 if mons else 0
        others = [m for m in mons if not m["primary"]]

        def height(m):
            return m["rect"][3] - m["rect"][1]
        return min(others, key=lambda m: (height(m), m["no"]))["no"]
    try:
        return int(s)
    except ValueError:
        return 0


def move_to_monitor(hwnd, no: int) -> bool:
    """영웅문 본창을 no 번 모니터로 옮긴다 (최대화 상태면 풀었다가 옮김). 0 이면 그대로."""
    if not no:
        return False
    mons = monitors()
    if not 1 <= no <= len(mons):
        return False
    root = win32gui.GetAncestor(hwnd, 2)
    if monitor_no(root) == no:
        return False
    l, t, r, b = mons[no - 1]["work"]
    win32gui.ShowWindow(root, win32con.SW_RESTORE)
    time.sleep(0.3)
    w = min(r - l, 1600)
    h = min(b - t, 1000)
    win32gui.SetWindowPos(root, 0, l + 20, t + 20, w, h, win32con.SWP_NOZORDER)
    time.sleep(0.5)
    return True


def center_on_monitor(hwnd, no: int) -> bool:
    """창 크기는 그대로 두고 no 번 모니터 가운데로 옮긴다 (로그인 창 등). 이미 그 모니터면 그대로."""
    if not no:
        return False
    mons = monitors()
    if not 1 <= no <= len(mons) or monitor_no(hwnd) == no:
        return False
    l, t, r, b = mons[no - 1]["work"]
    wl, wt, wr, wb = win32gui.GetWindowRect(hwnd)
    w, h = wr - wl, wb - wt
    x, y = l + max(0, (r - l - w) // 2), t + max(0, (b - t - h) // 2)
    win32gui.SetWindowPos(hwnd, 0, x, y, 0, 0, win32con.SWP_NOZORDER | 0x0001)   # SWP_NOSIZE
    time.sleep(0.3)
    return True


def visible_text_windows():
    """보이는 모든 창 (핸들, 제목, 클래스, 화면 좌표)."""
    out = []
    for h in _all_windows():
        try:
            if win32gui.IsWindowVisible(h):
                out.append((h, win32gui.GetWindowText(h), win32gui.GetClassName(h), win32gui.GetWindowRect(h)))
        except Exception:
            pass
    return out


# ------------------------------------------------------------------ 영웅문 본창 / 화면 열기
def find_main_window(cfg: dict, hint_keywords=()):
    """로그인된 영웅문 본창. 차트·조건검색 창이 있으면 그 최상위 창, 없으면
    제목에 main_window_keyword(기본 '영웅문')가 들어간 큰 최상위 창 (작은 로그인 창·대화상자 제외)."""
    for kw in hint_keywords:
        h = find_chart_window(kw)
        if h:
            return win32gui.GetAncestor(h, 2)
    kw = (cfg.get("screen_open") or {}).get("main_window_keyword", "영웅문")
    best, area = None, 0
    for h in top_windows():
        try:
            if not win32gui.IsWindowVisible(h) or win32gui.GetClassName(h) == "#32770":
                continue
            if kw not in win32gui.GetWindowText(h):
                continue
            l, t, r, b = win32gui.GetWindowRect(h)
        except Exception:
            continue
        if win32gui.IsIconic(h):
            l, t, r, b = 0, 0, 1000, 700   # 최소화된 본창도 후보
        if (r - l) >= 700 and (b - t) >= 400 and (r - l) * (b - t) > area:
            best, area = h, (r - l) * (b - t)
    return best


def screen_number(keyword: str) -> str:
    """'[0600]' → '0600'."""
    m = re.search(r"\d{4}", keyword or "")
    return m.group(0) if m else ""


def find_screen_box(root):
    """본창 위쪽 도구 줄의 '화면번호 입력칸' 자동 찾기: 위쪽 150px 안의 작은 입력칸(Edit/ComboBox) 중 가장 왼쪽."""
    l0, t0, _, _ = win32gui.GetWindowRect(root)
    cands = []
    kids = []
    try:
        win32gui.EnumChildWindows(root, lambda c, _: kids.append(c), None)
    except Exception:
        pass
    for c in kids:
        try:
            if not win32gui.IsWindowVisible(c):
                continue
            cls = win32gui.GetClassName(c).lower()
            if "edit" not in cls and "combo" not in cls:
                continue
            l, t, r, b = win32gui.GetWindowRect(c)
        except Exception:
            continue
        if 0 <= t - t0 <= 150 and 20 <= r - l <= 160 and 10 <= b - t <= 40:
            cands.append((t - t0 > 0, l, t, c, (l, t, r, b)))
    if not cands:
        return None
    cands.sort(key=lambda x: (x[2], x[1]))
    l, t, r, b = cands[0][4]
    return (l + r) // 2 - l0, (t + b) // 2 - t0


def open_screen(cfg: dict, keyword: str, timeout: float = 20.0, log=None):
    """영웅문 화면번호 입력칸에 번호(예 0600)를 넣어 화면을 연다. 열린 창 핸들 또는 None."""
    h = find_chart_window(keyword)
    if h:
        return h
    num = screen_number(keyword)
    so = cfg.get("screen_open") or {}
    root = find_main_window(cfg, [cfg.get("window_keyword", "[0600]"),
                                  (cfg.get("condition") or {}).get("window_keyword", "[0150]"), "[0150]"])
    if not num or not root:
        if log:
            log.warning("화면 %s 열기 실패: %s", keyword, "번호 없음" if not num else "영웅문 본창 못 찾음")
        return None
    bring_to_front(root)
    off = so.get("box_offset")
    how = "설정값(screen_open.box_offset)"
    if not off:
        off = find_screen_box(root)
        how = "자동 찾기"
    l, t, _, _ = window_rect(root)
    if off:
        if log:
            log.info("화면번호 입력칸(%s) %s 에 %s 입력", how, list(off), num)
        click(l + int(off[0]), t + int(off[1]))
        time.sleep(0.2)
        pyautogui.hotkey("ctrl", "a")
        pyautogui.press("backspace")
    else:
        # 입력칸을 못 찾으면 본창에 바로 숫자 입력 (영웅문은 화면번호 칸으로 들어가는 경우가 많음)
        if log:
            log.info("화면번호 입력칸을 못 찾아 본창에 바로 %s 입력 (안 되면 calibrate.bat 2번)", num)
    pyautogui.typewrite(num, interval=0.05)
    pyautogui.press("enter")
    end = time.time() + timeout
    while time.time() < end:
        h = find_chart_window(keyword)
        if h:
            time.sleep(float(so.get("wait_after_open", 2.0)))   # 화면이 다 그려질 때까지
            return h
        time.sleep(0.5)
    if log:
        log.warning("화면 %s 이 %d초 안에 안 열림", keyword, timeout)
    return None


def save_layout_image(path, marks: list[tuple[str, tuple, str]]):
    """모든 모니터를 한 장으로 찍고 창 위치를 상자로 표시 (멀티 모니터 확인용). marks = [(이름, rect, 색)]."""
    from PIL import ImageDraw
    with mss.mss() as sct:
        mon = sct.monitors[0]   # 가상 화면 전체
        shot = sct.grab(mon)
    img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
    d = ImageDraw.Draw(img)
    for m in monitors():
        l, t, r, b = m["rect"]
        d.rectangle([l - mon["left"], t - mon["top"], r - mon["left"] - 1, b - mon["top"] - 1],
                    outline="yellow", width=6)
        d.text((l - mon["left"] + 12, t - mon["top"] + 12), f"모니터 {m['no']}", fill="yellow")
    for name, (l, t, r, b), color in marks:
        d.rectangle([l - mon["left"], t - mon["top"], r - mon["left"], b - mon["top"]], outline=color, width=5)
        d.text((l - mon["left"] + 10, b - mon["top"] - 30), name, fill=color)
    if img.width > 3000:
        img = img.resize((img.width // 2, img.height // 2))
    img.save(path)
    return path
