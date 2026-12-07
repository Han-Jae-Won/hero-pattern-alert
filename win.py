"""Windows 전용 도우미: 영웅문 차트 창 찾기, 앞으로 가져오기, 캡처, 키 입력."""
from __future__ import annotations

import ctypes
import time

import mss
import pyautogui
import win32con
import win32gui
import win32ui
from PIL import Image

# 화면 배율(125%, 150%)이 있어도 좌표가 실제 픽셀과 맞도록
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

pyautogui.FAILSAFE = True   # 마우스를 화면 왼쪽 위 구석으로 옮기면 즉시 중단
pyautogui.PAUSE = 0.05

WM_MDIACTIVATE = 0x0222


def _all_windows():
    """모든 최상위 창과 그 하위 창(MDI 자식 포함)의 핸들 목록."""
    tops = []
    win32gui.EnumWindows(lambda h, _: tops.append(h), None)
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
    if win32gui.IsIconic(root):
        win32gui.ShowWindow(root, win32con.SW_RESTORE)
    try:
        # Alt 키를 한 번 눌러야 SetForegroundWindow가 막히지 않는 경우가 많다
        pyautogui.press("alt")
        win32gui.SetForegroundWindow(root)
    except Exception:
        pass
    if root != hwnd:
        parent = win32gui.GetParent(hwnd)
        if parent:
            win32gui.SendMessage(parent, WM_MDIACTIVATE, hwnd, 0)
        win32gui.BringWindowToTop(hwnd)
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


def type_code(hwnd, offset, code: str, press_enter: bool = True):
    """차트 창의 종목코드 입력칸을 클릭하고 코드를 입력."""
    l, t, _, _ = window_rect(hwnd)
    x, y = l + offset[0], t + offset[1]
    pyautogui.click(x, y)
    time.sleep(0.15)
    pyautogui.hotkey("ctrl", "a")
    pyautogui.press("backspace")
    pyautogui.typewrite(code, interval=0.03)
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
            win32gui.ShowWindow(hwnd, win32con.SW_MAXIMIZE)
    time.sleep(0.8)   # 차트가 새 크기로 다시 그려질 때까지
