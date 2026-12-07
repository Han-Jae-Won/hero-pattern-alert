"""클라우드 PC 를 하루 몇 시간만 켜 둘 때 쓰는 도구 (README_4단계_슬랙.md 14장).

  python cloud.py off            지금 안전하게 끄기: 알림 중지 → 영웅문 종료 → 1분 뒤 Windows 종료
  python cloud.py off --now      알림·영웅문 정리 후 바로 종료
  python cloud.py schedule       평일 cloud.off_time(기본 10:50)에 'off' 가 돌도록 작업 스케줄러 등록
  python cloud.py unschedule     위 등록 해제
  python cloud.py screen         화면 해상도를 cloud.screen(예: [1920, 1080])으로 맞추기

클라우드 PC 는 Windows 안에서 꺼지면(shutdown) '중지' 상태가 되어 컴퓨터 요금이 멈춥니다
(AWS EC2 기본값). 켜기는 클라우드 쪽 예약(EventBridge Scheduler)이 합니다.
"""
from __future__ import annotations

import datetime as dt
import logging
import re
import subprocess
import sys
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))

from capture import load_config  # noqa: E402

log = logging.getLogger("cloud")
TASK = "HeroPatternShutdown"


def ccfg(cfg: dict) -> dict:
    d = {"off_time": "10:50", "off_delay": 60, "screen": None}
    d.update(cfg.get("cloud") or {})
    return d


# ------------------------------------------------------------------ 안전 종료
def safe_off(cfg: dict, now: bool = False) -> int:
    c = ccfg(cfg)
    delay = 5 if now else int(c["off_delay"])
    try:
        import alert
        alert.Alerter(cfg).notify(f":zzz: 클라우드 PC 를 끕니다 ({dt.datetime.now():%H:%M}). 다음 예약 시각에 다시 켜집니다.",
                                  kakao_text="💤 클라우드 PC 끔")
    except Exception as e:
        log.warning("끄기 알림 실패 (무시): %s", e)
    try:
        import discord_bot
        log.info("알림 프로그램: %s", discord_bot.stop_alert())
    except Exception as e:
        log.warning("알림 프로그램 중지 실패 (무시): %s", e)
    try:
        import autostart
        autostart.kill_hero(cfg)
    except Exception as e:
        log.warning("영웅문 종료 실패 (무시): %s", e)
    log.info("%d초 뒤 Windows 를 끕니다 (취소: shutdown /a)", delay)
    r = subprocess.run(["shutdown", "/s", "/t", str(delay), "/c", "hero-pattern-alert: 예약 종료"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        log.error("shutdown 실패: %s %s", r.stdout, r.stderr)
        return 1
    return 0


# ------------------------------------------------------------------ 작업 스케줄러
def schedule(cfg: dict) -> int:
    t = str(ccfg(cfg)["off_time"]).strip()
    if not re.fullmatch(r"\d{1,2}:\d{2}", t):
        print(f"cloud.off_time 형식이 이상합니다: {t!r} (예: \"10:50\")")
        return 1
    t = t.zfill(5)
    bat = BASE / "cloud_off.bat"
    r = subprocess.run(["schtasks", "/Create", "/TN", TASK, "/TR", f'"{bat}"',
                        "/SC", "WEEKLY", "/D", "MON,TUE,WED,THU,FRI", "/ST", t, "/RL", "HIGHEST", "/F"],
                       capture_output=True, text=True)
    print(r.stdout or r.stderr)
    if r.returncode != 0:
        print("등록 실패: cloud_off_on.bat 을 마우스 오른쪽 버튼 - 관리자 권한으로 실행 하세요.")
        return 1
    print(f"등록 완료: 평일 {t} 에 알림·영웅문을 정리하고 Windows 를 끕니다.")
    return 0


def unschedule() -> int:
    r = subprocess.run(["schtasks", "/Delete", "/TN", TASK, "/F"], capture_output=True, text=True)
    print(r.stdout or r.stderr)
    return 0 if r.returncode == 0 else 1


# ------------------------------------------------------------------ 화면 해상도
def set_screen(cfg: dict) -> bool:
    """클라우드 PC 는 원격 접속 없이 켜지면 기본 해상도(작게)로 뜰 수 있어 캡처 좌표가 어긋난다.
    cloud.screen 이 있으면 그 크기로 맞춘다. 실패해도 계속 진행."""
    size = ccfg(cfg).get("screen")
    if not size:
        return True
    try:
        w, h = int(size[0]), int(size[1])
    except Exception:
        log.warning("cloud.screen 형식이 이상합니다: %r (예: [1920, 1080])", size)
        return False
    import ctypes
    from ctypes import wintypes as W

    class DEVMODEW(ctypes.Structure):
        _fields_ = [("dmDeviceName", W.WCHAR * 32), ("dmSpecVersion", W.WORD), ("dmDriverVersion", W.WORD),
                    ("dmSize", W.WORD), ("dmDriverExtra", W.WORD), ("dmFields", W.DWORD),
                    ("dmPositionX", W.LONG), ("dmPositionY", W.LONG),
                    ("dmDisplayOrientation", W.DWORD), ("dmDisplayFixedOutput", W.DWORD),
                    ("dmColor", W.SHORT), ("dmDuplex", W.SHORT), ("dmYResolution", W.SHORT),
                    ("dmTTOption", W.SHORT), ("dmCollate", W.SHORT), ("dmFormName", W.WCHAR * 32),
                    ("dmLogPixels", W.WORD), ("dmBitsPerPel", W.DWORD), ("dmPelsWidth", W.DWORD),
                    ("dmPelsHeight", W.DWORD), ("dmDisplayFlags", W.DWORD), ("dmDisplayFrequency", W.DWORD),
                    ("dmICMMethod", W.DWORD), ("dmICMIntent", W.DWORD), ("dmMediaType", W.DWORD),
                    ("dmDitherType", W.DWORD), ("dmReserved1", W.DWORD), ("dmReserved2", W.DWORD),
                    ("dmPanningWidth", W.DWORD), ("dmPanningHeight", W.DWORD)]

    u32 = ctypes.windll.user32
    dm = DEVMODEW()
    dm.dmSize = ctypes.sizeof(DEVMODEW)
    if not u32.EnumDisplaySettingsW(None, -1, ctypes.byref(dm)):    # ENUM_CURRENT_SETTINGS
        log.warning("현재 해상도를 읽지 못했습니다")
        return False
    if (dm.dmPelsWidth, dm.dmPelsHeight) == (w, h):
        log.info("화면 해상도 이미 %dx%d", w, h)
        return True
    old = (dm.dmPelsWidth, dm.dmPelsHeight)
    dm.dmPelsWidth, dm.dmPelsHeight = w, h
    dm.dmFields = 0x80000 | 0x100000                                  # DM_PELSWIDTH | DM_PELSHEIGHT
    rc = u32.ChangeDisplaySettingsW(ctypes.byref(dm), 1)              # CDS_UPDATEREGISTRY
    if rc != 0:
        log.warning("해상도 %dx%d 로 바꾸지 못했습니다 (코드 %d, 지금 %dx%d). 지원 안 되는 크기일 수 있습니다.",
                    w, h, rc, *old)
        return False
    log.info("화면 해상도 %dx%d → %dx%d", *old, w, h)
    time.sleep(2)
    return True


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    cfg = load_config(BASE / "config.yaml")
    root = BASE / cfg.get("output_dir", "captures")
    root.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.StreamHandler(sys.stdout),
                                  logging.FileHandler(root / "cloud.log", encoding="utf-8")])
    cmd = argv[0] if argv else ""
    if cmd == "off":
        return safe_off(cfg, now="--now" in argv)
    if cmd == "schedule":
        return schedule(cfg)
    if cmd == "unschedule":
        return unschedule()
    if cmd == "screen":
        return 0 if set_screen(cfg) else 1
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main())
