"""화면 배율(DPI) 설정: 다른 모듈보다 먼저 불러야 합니다.

멀티 모니터에서 모니터마다 배율이 다르면(예: 노트북 150% + 외부 모니터 100%)
'모니터별 DPI 인식(Per-Monitor v2)' 이어야 창 위치·캡처·마우스 좌표가 모두 실제 픽셀로 맞습니다.
pyautogui 는 불러올 때 '시스템 DPI 인식'으로 먼저 정해 버려서, 이 모듈을 그보다 먼저 불러 둡니다.
"""
from __future__ import annotations

import ctypes
import sys

_NAMES = {-1: "알 수 없음", 0: "인식 안 함(좌표 틀어짐)", 1: "시스템 배율만", 2: "모니터별 배율"}


def _set() -> None:
    if sys.platform != "win32":
        return
    u = ctypes.windll.user32
    try:   # Windows 10 1703+: PER_MONITOR_AWARE_V2 = -4
        if u.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return
    except Exception:
        pass
    try:   # Windows 8.1+: PROCESS_PER_MONITOR_DPI_AWARE = 2
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return
    except Exception:
        pass
    try:
        u.SetProcessDPIAware()
    except Exception:
        pass


def awareness() -> int:
    """지금 프로그램의 DPI 인식 수준: 0 없음, 1 시스템, 2 모니터별, -1 모름."""
    if sys.platform != "win32":
        return -1
    try:
        u = ctypes.windll.user32
        u.GetThreadDpiAwarenessContext.restype = ctypes.c_void_p
        ctx = u.GetThreadDpiAwarenessContext()
        u.GetAwarenessFromDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        return int(u.GetAwarenessFromDpiAwarenessContext(ctx))
    except Exception:
        pass
    try:
        v = ctypes.c_int(-1)
        ctypes.windll.shcore.GetProcessDpiAwareness(None, ctypes.byref(v))
        return v.value
    except Exception:
        return -1


def awareness_name() -> str:
    return _NAMES.get(awareness(), "알 수 없음")


_set()
