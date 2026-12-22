"""컴퓨터를 켜면 자동으로: 영웅문 실행 → 로그인 → 차트·조건검색 화면이 뜰 때까지 대기 → 알림 시작.

  python autostart.py creds     저장된 로그인 정보 확인 (글자 수만)
  python autostart.py setup     로그인 정보 저장 (Windows 자격 증명 관리자에 암호화 저장, 파일에 안 남음)
  python autostart.py windows   지금 떠 있는 창 제목 보기 (로그인 창 제목 확인용)
  python autostart.py login     영웅문 실행·로그인만 시험
  python autostart.py diag      로그인 창 정보 보기 (입력칸·버튼, 저장된 정보 유무) → login_diag.bat
  python autostart.py try [1-4] 로그인 입력 방식 골라 시험 → login_try.bat
  python autostart.py check     아침 점검: 영웅문이 안 떠 있거나 접속이 끊겼으면 다시 실행·로그인,
                                알림(alert)이 안 돌고 있으면 시작 (작업 스케줄러가 평일 08:30에 실행)
  python autostart.py           전부 (작업 스케줄러가 부팅 후 이걸 실행)

작업 스케줄러 등록/해제: autostart_on.bat / autostart_off.bat (관리자 권한으로 실행)
"""
from __future__ import annotations

import dpi  # noqa: F401  멀티 모니터·화면 배율 좌표 (화면 모듈보다 먼저)
import getpass
import datetime as dt
import logging
import subprocess
import sys
import time
from pathlib import Path

import market_days
from capture import load_config

BASE = Path(__file__).resolve().parent
SERVICE = "hero_capture_kiwoom"
log = logging.getLogger("autostart")


def acfg(cfg: dict) -> dict:
    d = {"hero_exe": r"C:\KiwoomHero4\bin\nkministarter.exe",
         "login_window_keyword": "영웅문",
         "login_keys": ["{id}", "{tab}", "{pw}", "{tab}", "{cert}", "{enter}"],
         "wait_login_window": 120, "wait_after_login": 240, "boot_delay": 30,
         # 접속이 끊겼을 때 영웅문이 띄우는 안내 창 속 글자
         "disconnect_keywords": ["접속이 종료", "접속종료", "접속이 끊", "연결이 끊", "재접속", "통신이 끊"],
         # 다시 시작할 때 강제로 끝낼 영웅문 프로그램 이름
         "hero_process_names": ["nkmini.exe", "nkministarter.exe", "nkstarter.exe"]}
    d.update(cfg.get("autostart") or {})
    return d


# ------------------------------------------------------------------ 로그인 정보 (Windows 자격 증명 관리자)
def _backend() -> str:
    try:
        import keyring
        return type(keyring.get_keyring()).__name__
    except Exception as e:
        return f"keyring 없음 ({e})"


def _ask_form():
    """작은 Windows 입력 창(아이디·비밀번호·인증서 비밀번호). 창을 못 띄우면 None."""
    try:
        import tkinter as tk
    except Exception:
        return None
    res = {}
    try:
        root = tk.Tk()
    except Exception:
        return None
    root.title("로그인 정보 저장 (패턴 알림)")
    root.attributes("-topmost", True)
    tk.Label(root, text="Windows 자격 증명 관리자에 암호화해 저장합니다 (파일에 안 남음)").grid(
        row=0, column=0, columnspan=2, padx=10, pady=(10, 6))
    rows = [("아이디 (영웅문이 기억하면 비워도 됨)", "id", ""), ("비밀번호", "pw", "*"),
            ("인증서 비밀번호 (없으면 비움)", "cert", "*")]
    ents = {}
    for i, (label, key, show) in enumerate(rows, 1):
        tk.Label(root, text=label).grid(row=i, column=0, sticky="e", padx=(10, 4), pady=3)
        e = tk.Entry(root, width=28, show=show)
        e.grid(row=i, column=1, padx=(0, 10), pady=3)
        ents[key] = e
    msg = tk.Label(root, text="", fg="red")
    msg.grid(row=4, column=0, columnspan=2)

    def ok(_=None):
        if not ents["pw"].get():
            msg.config(text="비밀번호를 입력하세요")
            return
        res.update({k: e.get() for k, e in ents.items()})
        root.destroy()
    tk.Button(root, text="저장", width=10, command=ok).grid(row=5, column=0, columnspan=2, pady=(4, 10))
    root.bind("<Return>", ok)
    root.after(200, lambda: (root.focus_force(), ents["id"].focus_set()))
    root.after(300_000, root.destroy)       # 5분 동안 아무도 없으면 닫기 (자동 시작 중 멈춤 방지)
    root.mainloop()
    return res or None


def _ask_console(prompt: str, secret: bool) -> str:
    """콘솔에서 한 글자씩 읽기 (비밀번호는 * 로 보여 줌). getpass 가 안 되는 창 대비."""
    try:
        import msvcrt
    except Exception:
        return getpass.getpass(prompt) if secret else input(prompt)
    print(prompt, end="", flush=True)
    buf = []
    while True:
        ch = msvcrt.getwch()
        if ch in ("\r", "\n"):
            print()
            return "".join(buf)
        if ch == "\x03":
            raise KeyboardInterrupt
        if ch == "\b":
            if buf:
                buf.pop()
                print("\b \b", end="", flush=True)
            continue
        if ch in ("\x00", "\xe0"):          # 화살표 등 특수키는 무시
            msvcrt.getwch()
            continue
        buf.append(ch)
        print("*" if secret else ch, end="", flush=True)


def setup():
    import keyring
    print("영웅문 로그인 정보를 Windows 자격 증명 관리자에 저장합니다 (화면에 안 보이고 파일에도 안 남습니다).")
    print("작은 입력 창이 뜹니다. 안 보이면 작업 표시줄에서 '영웅문 로그인 정보 저장' 창을 찾아 주세요.")
    f = _ask_form()
    if f is None:
        print("입력 창을 못 띄워 여기서 입력합니다. 비밀번호는 * 로 보입니다.")
        f = {"id": _ask_console("아이디 (영웅문이 기억하면 Enter): ", False).strip(),
             "pw": _ask_console("비밀번호: ", True),
             "cert": _ask_console("인증서 비밀번호 (없으면 Enter): ", True)}
    uid, pw, cert = f.get("id", "").strip(), f.get("pw", ""), f.get("cert", "")
    if not pw:
        print("❌ 비밀번호가 비어 있어 저장하지 않았습니다. 다시 실행하세요.")
        return 1
    for k, v in (("id", uid), ("pw", pw), ("cert", cert)):
        if v:
            keyring.set_password(SERVICE, k, v)
        else:
            try:
                keyring.delete_password(SERVICE, k)
            except Exception:
                pass
    print("\n저장 확인:", creds_status())
    print("지우려면: python autostart.py forget")
    return 0


def creds_status() -> str:
    """저장된 정보 요약 (글자 수만, 내용은 안 보여 줌)."""
    try:
        import keyring
        c = {k: keyring.get_password(SERVICE, k) or "" for k in ("id", "pw", "cert")}
    except Exception as e:
        return f"읽기 실패: {e} (저장소 {_backend()})"
    return (f"아이디 {len(c['id'])}글자, 비밀번호 {len(c['pw'])}글자, 인증서 비밀번호 {len(c['cert'])}글자 "
            f"(저장소 {_backend()})")


def forget():
    import keyring
    for k in ("id", "pw", "cert"):
        try:
            keyring.delete_password(SERVICE, k)
        except Exception:
            pass
    print("저장된 로그인 정보를 지웠습니다.")


def creds() -> dict:
    import keyring
    c = {k: keyring.get_password(SERVICE, k) or "" for k in ("id", "pw", "cert")}
    if not c["pw"]:
        print("\n저장된 영웅문 비밀번호가 없습니다 (" + creds_status() + "). 지금 저장합니다.")
        setup()
        c = {k: keyring.get_password(SERVICE, k) or "" for k in ("id", "pw", "cert")}
    if not c["pw"]:
        raise RuntimeError("로그인 정보가 없습니다 (" + creds_status() + "). autostart_setup.bat 을 먼저 실행하세요.")
    return c


# ------------------------------------------------------------------ 창
def list_windows():
    import win
    import win32gui
    for h in win._all_windows():
        try:
            if win32gui.IsWindowVisible(h) and win32gui.GetParent(h) == 0:
                t = win32gui.GetWindowText(h)
                if t.strip():
                    print(f"  {t}")
        except Exception:
            pass


def wait_window(keyword: str, timeout: float, top_only: bool = True):
    import win
    import win32gui
    end = time.time() + timeout
    while time.time() < end:
        for h in win._all_windows():
            try:
                if not win32gui.IsWindowVisible(h):
                    continue
                if top_only and win32gui.GetParent(h) != 0:
                    continue
                if keyword in win32gui.GetWindowText(h):
                    return h
            except Exception:
                pass
        time.sleep(1)
    return None


def hero_running(cfg: dict) -> bool:
    """이미 로그인된 영웅문(차트 창)이 있으면 True."""
    import win
    return bool(win.find_chart_window(cfg["window_keyword"]))


def _dialog_texts(h) -> str:
    import win32gui
    out = [win32gui.GetWindowText(h)]
    try:
        win32gui.EnumChildWindows(h, lambda c, _: out.append(win32gui.GetWindowText(c)), None)
    except Exception:
        pass
    return " ".join(t for t in out if t)


def disconnected(cfg: dict) -> str:
    """영웅문이 '접속이 종료되었습니다' 같은 안내 창을 띄웠으면 그 글을, 아니면 '' 를 돌려준다."""
    import win32gui
    keys = [k for k in acfg(cfg)["disconnect_keywords"] if k]
    tops = []
    win32gui.EnumWindows(lambda h, _: tops.append(h), None)
    for h in tops:
        try:
            if not win32gui.IsWindowVisible(h) or win32gui.GetClassName(h) != "#32770":
                continue                    # 메시지 상자(대화상자)만 본다
            text = _dialog_texts(h)
        except Exception:
            continue
        if any(k in text for k in keys):
            return " ".join(text.split())[:120]
    return ""


def kill_hero(cfg: dict):
    """영웅문을 강제로 끝낸다 (접속이 끊긴 채 남아 있을 때)."""
    for name in acfg(cfg)["hero_process_names"]:
        r = subprocess.run(["taskkill", "/IM", name, "/F", "/T"], capture_output=True)
        if r.returncode == 0:
            log.info("영웅문 프로그램 종료: %s", name)
    time.sleep(5)


def ensure_login(cfg: dict, why: str = "") -> bool:
    """영웅문이 정상(차트 창 있음, 끊김 안내 없음)이면 그대로, 아니면 끄고 다시 실행·로그인."""
    msg = disconnected(cfg)
    if hero_running(cfg) and not msg:
        log.info("영웅문 정상 (차트 창 있음)")
        return True
    log.warning("영웅문 다시 시작: %s", msg or why or "차트 창 없음")
    kill_hero(cfg)
    for i in range(3):
        try:
            if login(cfg):
                return True
        except Exception as e:
            log.exception("로그인 중 오류: %s", e)
        log.warning("로그인 재시도 %d/2 (1분 뒤)", i + 1)
        time.sleep(60)
    return False


def find_hero_exe(configured: str):
    """설정 경로에 없으면 흔한 설치 위치(C:~Z: 드라이브의 KiwoomHero4 등)에서 찾는다."""
    p = Path(configured)
    if p.exists():
        return p
    names = [p.name or "nkministarter.exe", "nkministarter.exe", "nkstarter.exe"]
    dirs = ["KiwoomHero4\\bin", "Kiwoom\\KiwoomHero4\\bin", "Program Files (x86)\\KiwoomHero4\\bin",
            "Program Files\\KiwoomHero4\\bin"]
    import string
    for d in string.ascii_uppercase[2:]:
        root = Path(f"{d}:\\")
        if not root.exists():
            continue
        for sub in dirs:
            for n in names:
                c = root / sub / n
                if c.exists():
                    log.info("영웅문 실행 파일을 찾았습니다: %s (config 의 hero_exe 를 이 경로로 바꾸면 더 빠름)", c)
                    return c
    return None


def login(cfg: dict, method: str | None = None) -> bool:
    import win
    a = acfg(cfg)
    if hero_running(cfg):
        log.info("영웅문이 이미 실행 중입니다.")
        return True
    exe = find_hero_exe(a["hero_exe"])
    if not exe:
        log.error("영웅문 실행 파일이 없습니다: %s (다른 드라이브의 KiwoomHero4 도 찾아봤지만 없음). "
                  "바탕화면 영웅문 아이콘 > 오른쪽 클릭 > 속성 > '대상' 칸의 경로를 "
                  "config.yaml 의 autostart.hero_exe 에 적어 주세요.", a["hero_exe"])
        return False
    c = creds()                         # 영웅문을 띄우기 전에 저장된 로그인 정보부터 확인
    h = wait_login_form(dict(a, wait_login_window=2))     # 로그인 창이 이미 떠 있으면 다시 실행하지 않음
    if h:
        log.info("이미 떠 있는 로그인 창을 사용합니다")
    else:
        log.info("영웅문 실행: %s", exe)
        subprocess.Popen([str(exe)], cwd=str(exe.parent))
        h = wait_login_form(a)
    if not h:
        log.error("로그인 창을 못 찾음 (제목에 '%s', 입력칸 2개 이상). login_diag.bat 으로 창 정보를 확인하세요.",
                  a["login_window_keyword"])
        return False
    time.sleep(2)                       # 로그인 창이 다 그려질 때까지
    mon = win.pick_monitor(cfg.get("chart_monitor", "auto"))
    if mon and win.center_on_monitor(h, mon):   # 로그인 창도 영웅문을 둘 모니터로
        log.debug("로그인 창을 %d번 모니터로 옮김", mon)
        time.sleep(0.5)
    enter_login(h, c, a, str(method or a.get("login_method", "auto")))
    log.info("로그인 입력 완료, 차트 창(%s)이 뜨기를 기다립니다 (최대 %d초)...",
             cfg["window_keyword"], a["wait_after_login"])
    deadline = time.time() + a["wait_after_login"]
    if wait_logged_in(cfg, h, a["wait_after_login"]):
        log.info("로그인 확인 (영웅문 본창)")
        time.sleep(10)                  # 저장된 화면·시세가 다 뜰 때까지
        try:                            # 본창도 같은 모니터로 옮겨 전체창
            main_w = win.find_main_window(cfg, [cfg["window_keyword"]])
            if main_w and mon and win.move_to_monitor(main_w, mon):
                log.debug("영웅문 본창을 %d번 모니터로 옮김", mon)
            if main_w and cfg.get("chart_maximize", True):
                win.maximize(main_w)
        except Exception as e:
            log.warning("본창 옮기기 실패: %s", e)
        auto = (cfg.get("screen_open") or {}).get("auto", True)
        deadline = max(deadline, time.time() + 60)
        while True:
            if hero_running(cfg):
                log.info("차트 창 확인. 로그인 성공")
                return True
            if time.time() > deadline:
                break
            if auto:                    # 저장된 화면에 차트가 없으면 [0600] 직접 열기
                win.open_screen(cfg, cfg["window_keyword"], log=log)
            time.sleep(5)
    log.error("로그인 뒤 차트 창이 안 뜸. 영웅문 [기능 > 종합환경설정 > 기본환경]에서 "
              "'종료시 모든 가상화면상의 화면 저장하기'를 켜고, 차트·조건검색 화면을 연 채로 종료해 두세요. "
              "로그인 자체가 안 됐다면 키보드 보안 때문일 수 있습니다 (README 참고).")
    return False


def logged_in(cfg: dict, login_hwnd=None) -> bool:
    """차트 창이 있거나, 로그인 창이 사라지고 영웅문 본창이 떠 있으면 True."""
    import win
    import win32gui
    if hero_running(cfg):
        return True
    if login_hwnd:
        try:
            if win32gui.IsWindow(login_hwnd) and win32gui.IsWindowVisible(login_hwnd):
                return False
        except Exception:
            pass
    m = win.find_main_window(cfg)
    return bool(m and m != login_hwnd)


def wait_logged_in(cfg: dict, login_hwnd, timeout: float) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        if logged_in(cfg, login_hwnd):
            return True
        time.sleep(2)
    return False


def _notice(cfg: dict, text: str, kakao_text: str | None = None):
    try:
        import alert
        alert.Alerter(cfg).notify(text, kakao_text=kakao_text)
    except Exception as e:
        log.warning("알림 전송 실패: %s", e)


def _fail_notice(cfg: dict):
    _notice(cfg, ":x: 영웅문 자동 로그인 실패. PC를 확인하세요.", "❌ 영웅문 자동 로그인 실패")


# ------------------------------------------------------------------ 로그인 창 입력
def login_controls(h):
    """로그인 창 안의 보이는 입력칸(Edit)과 버튼 목록 (화면 위→아래, 왼→오른쪽 순)."""
    import win32gui
    kids = []
    win32gui.EnumChildWindows(h, lambda c, _: kids.append(c), None)
    edits, buttons = [], []
    for c in kids:
        try:
            if not win32gui.IsWindowVisible(c):
                continue
            cls = win32gui.GetClassName(c)
            r = win32gui.GetWindowRect(c)
            item = (c, cls, win32gui.GetWindowText(c), r, bool(win32gui.IsWindowEnabled(c)))
        except Exception:
            continue
        if "edit" in cls.lower():
            edits.append(item)
        elif "button" in cls.lower():
            buttons.append(item)
    key = lambda it: (it[3][1] // 8, it[3][0])
    return sorted(edits, key=key), sorted(buttons, key=key)


def wait_login_form(a: dict):
    """제목에 login_window_keyword 가 있고 입력칸이 2개 이상인 창 (버전 확인 창 등은 건너뜀)."""
    import win32gui
    end = time.time() + a["wait_login_window"]
    last = None
    import win
    while time.time() < end:
        for x in win.top_windows():             # 제어판 등 우리 창은 빼고
            try:
                if win32gui.IsWindowVisible(x) and a["login_window_keyword"] in win32gui.GetWindowText(x):
                    last = x
                    if len(login_controls(x)[0]) >= 2:
                        log.info("로그인 창: %s", win32gui.GetWindowText(x))
                        return x
            except Exception:
                pass
        time.sleep(1)
    if last:
        log.warning("제목이 맞는 창은 있지만 입력칸이 2개 미만: %s", win32gui.GetWindowText(last))
        return last
    return None


def _esc_keys(v: str) -> str:
    """pywinauto type_keys 특수문자 이스케이프."""
    return "".join("{%s}" % ch if ch in "{}+^%~()" else ch for ch in v)


def _post_chars(hwnd, v: str, delay: float = 0.03):
    import win32api
    import win32con
    win32api.SendMessage(hwnd, win32con.WM_SETFOCUS, 0, 0)
    for ch in v:
        win32api.PostMessage(hwnd, win32con.WM_CHAR, ord(ch), 0)
        time.sleep(delay)


def _get_text(hwnd) -> str:
    """다른 프로그램 입력칸의 실제 글자 (WM_GETTEXT)."""
    import ctypes
    n = _text_len(hwnd)
    if n <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(n + 1)
    ctypes.windll.user32.SendMessageW(hwnd, 0x000D, n + 1, buf)   # WM_GETTEXT
    return buf.value


def _text_len(hwnd) -> int:
    try:
        import win32gui
        return int(win32gui.SendMessage(hwnd, 0x000E, 0, 0))    # WM_GETTEXTLENGTH
    except Exception:
        return -1


def _put_text(win, hwnd, rect, v: str, m: str):
    import win32con
    import win32gui
    l, t, r, b = rect
    if m in ("auto", "settext"):            # 글자 통째로 넣기
        win32gui.SendMessage(hwnd, win32con.WM_SETTEXT, 0, "")
        time.sleep(0.1)
        win32gui.SendMessage(hwnd, win32con.WM_SETTEXT, 0, v)
    elif m == "message":                    # 한 글자씩 (첫 글자가 빠지지 않게 포커스 후 잠깐 기다림)
        win32gui.SendMessage(hwnd, win32con.WM_SETTEXT, 0, "")
        win32gui.SendMessage(hwnd, win32con.WM_SETFOCUS, 0, 0)
        time.sleep(0.3)
        _post_chars(hwnd, v, delay=0.08)
        time.sleep(0.3)
    else:                                   # click: 입력칸 클릭 후 천천히 키 입력
        win.click((l + r) // 2, (t + b) // 2)
        time.sleep(0.5)
        try:
            from pywinauto.keyboard import send_keys
            send_keys("{END}+{HOME}{BACKSPACE}", pause=0.05)
            time.sleep(0.3)
            send_keys(_esc_keys(v), pause=0.08, with_spaces=True)
        except Exception:
            import pyautogui
            pyautogui.press("end")
            pyautogui.hotkey("shift", "home")
            pyautogui.press("backspace")
            time.sleep(0.3)
            pyautogui.write(v, interval=0.08)


def enter_login(h, c: dict, a: dict, method: str):
    """method: auto(=settext) 글자 통째로 넣기 / message 창 메시지로 한 글자씩 /
    click 입력칸 클릭 후 키 입력 / keys login_keys 순서대로 키 입력.
    아이디 칸이 이미 채워져(아이디 저장) 있거나 비활성이면 건너뜀. 끝나면 '로그인' 버튼 클릭(없으면 Enter)."""
    import win
    import win32con
    import win32gui
    win.bring_to_front(h)
    edits, buttons = login_controls(h)
    log.info("로그인 입력 방식: %s (입력칸 %d개, 버튼 %d개)", method, len(edits), len(buttons))
    if method == "keys" or len(edits) < 2:
        if len(edits) < 2:
            log.info("입력칸을 못 찾아 키 입력 방식으로 (login_keys)")
        type_keys(a["login_keys"], c)
        return
    fields = [("id", edits[0]), ("pw", edits[1])] + ([("cert", edits[2])] if len(edits) >= 3 else [])
    for key, (hwnd, cls, text, rect, enabled) in fields:
        v = c.get(key) or ""
        if not v:
            continue
        if key == "id" and (not enabled or _get_text(hwnd).strip() == v):
            log.info("아이디 칸: 이미 채워져 있거나 비활성이라 건너뜀")
            continue
        name = {"id": "아이디", "pw": "비밀번호", "cert": "인증서 비밀번호"}[key]
        if key == "id" or method == "auto":
            order = [method] + [m for m in ("auto", "message", "click") if m != method]
        else:
            # 방식을 정해 두었으면 비밀번호 칸은 그 방식만 (다른 방식으로 바꾸며 칸을 비우면 친 비밀번호가 지워짐)
            order = [method, method]
        for m in order:                       # 칸에 글자 수가 맞게 들어갈 때까지 방식을 바꿔 가며
            _put_text(win, hwnd, rect, v, m)
            time.sleep(0.3)
            got = _text_len(hwnd)
            txt = _get_text(hwnd) if key == "id" else None
            ok = (txt == v) if key == "id" else (got == len(v) or got <= 0 or method != "auto" and m == order[-1])
            log.info("%s 칸 입력 [%s] (%d글자 넣음, 칸 글자 수 %s%s)", name, m, len(v), got,
                     "" if key != "id" else (", 일치" if ok else f", 다름: '{txt}'"))
            if ok:
                break
        time.sleep(0.3)
    press_login(h, a, method, edits, buttons)


SKIP_BTN = ("취소", "종료", "닫기", "찾기", "설정", "등록", "관리", "모의", "공지", "도움", "Cancel", "Exit", "Close")


def pick_login_button(edits, buttons):
    """'로그인' 글자가 있는 버튼, 없으면 입력칸 오른쪽·아래에 있는 가장 큰 버튼 (취소·종료 등 제외)."""
    named = [b for b in buttons if any(k in b[2] for k in ("로그인", "접속", "Login", "LOGIN", "확인"))]
    if named:
        return named[0]
    cand = [b for b in buttons if not any(k in b[2] for k in SKIP_BTN)]
    if edits:
        el, et = min(e[3][0] for e in edits), min(e[3][1] for e in edits)
        cand = [b for b in cand if b[3][0] >= el and b[3][1] >= et] or cand
    if not cand:
        return None
    return max(cand, key=lambda b: (b[3][2] - b[3][0]) * (b[3][3] - b[3][1]))


def _gone(h) -> bool:
    import win32gui
    try:
        return not (win32gui.IsWindow(h) and win32gui.IsWindowVisible(h))
    except Exception:
        return True


def press_login(h, a, method, edits, buttons):
    """로그인 버튼 누르기. 안 넘어가면 다른 방법을 차례로: 버튼 클릭 → 버튼 메시지 → 비밀번호 칸 Enter → 키보드 Enter."""
    import pyautogui
    import win
    import win32api
    import win32con
    import win32gui
    off = a.get("login_button_offset")
    btn = pick_login_button(edits, buttons)
    tries = []
    if off:
        l0, t0, _, _ = win.window_rect(h)
        tries.append(("설정 위치(login_button_offset) 클릭", lambda: win.click(l0 + int(off[0]), t0 + int(off[1]))))
    if btn:
        l, t, r, b = btn[3]
        tries.append((f"'{btn[2] or '글자 없는'}' 버튼 클릭", lambda: win.click((l + r) // 2, (t + b) // 2)))
        tries.append(("버튼 메시지(BM_CLICK)", lambda: win32gui.PostMessage(btn[0], win32con.BM_CLICK, 0, 0)))
    if len(edits) >= 2:
        pw = edits[1][0]
        tries.append(("비밀번호 칸에 Enter 메시지", lambda: (
            win32api.PostMessage(pw, win32con.WM_KEYDOWN, win32con.VK_RETURN, 0),
            win32api.PostMessage(pw, win32con.WM_KEYUP, win32con.VK_RETURN, 0))))
    tries.append(("키보드 Enter", lambda: (win.bring_to_front(h), pyautogui.press("enter"))))
    for name, fn in tries:
        if _gone(h):
            return
        log.info("로그인 누르기: %s", name)
        try:
            fn()
        except Exception as e:
            log.info("  실패: %s", e)
        for _ in range(8):              # 4초 안에 로그인 창이 닫히면 성공
            time.sleep(0.5)
            if _gone(h):
                log.info("로그인 창이 닫혔습니다 (%s)", name)
                return
    log.warning("로그인 창이 닫히지 않았습니다. calibrate.bat 3번으로 로그인 버튼 위치를 정해 주세요.")


def diag(cfg: dict):
    """로그인 창 정보 보기 (입력은 안 함): 창 제목·입력칸·버튼 목록과 그림을 captures 에 저장."""
    import win
    import win32gui
    a = acfg(cfg)
    root = BASE / cfg.get("output_dir", "captures")
    out = []
    try:
        out.append("저장된 로그인 정보: " + creds_status())
    except Exception as e:
        out.append(f"저장된 로그인 정보: 읽기 실패 {e}")
    if logged_in(cfg):
        out.append("영웅문이 이미 로그인돼 있습니다. 영웅문을 끄고 다시 실행하세요.")
    else:
        h = None
        for x in win._all_windows():
            try:
                if win32gui.GetParent(x) == 0 and win32gui.IsWindowVisible(x) and \
                        a["login_window_keyword"] in win32gui.GetWindowText(x):
                    h = x
                    break
            except Exception:
                pass
        if not h:
            exe = find_hero_exe(a["hero_exe"])
            out.append(f"영웅문 실행 파일: {exe or '못 찾음'}")
            if exe:
                subprocess.Popen([str(exe)], cwd=str(exe.parent))
                h = wait_login_form(a)
        if not h:
            out.append(f"로그인 창 못 찾음 (제목에 '{a['login_window_keyword']}'). 지금 떠 있는 창:")
            tops = []
            win32gui.EnumWindows(lambda x, _: tops.append(x), None)
            out += ["  " + win32gui.GetWindowText(x) for x in tops
                    if win32gui.IsWindowVisible(x) and win32gui.GetWindowText(x).strip()]
        else:
            time.sleep(2)
            out.append(f"로그인 창: '{win32gui.GetWindowText(h)}' 클래스 {win32gui.GetClassName(h)} "
                       f"위치 {win32gui.GetWindowRect(h)} 모니터 {win.monitor_no(h)}")
            edits, buttons = login_controls(h)
            out.append(f"입력칸 {len(edits)}개 (위→아래):")
            for i, (x, cls, text, r, en) in enumerate(edits, 1):
                shown = text if i == 1 else ("(글자 있음)" if text else "")
                out.append(f"  {i}. {cls} {r} {'사용 가능' if en else '비활성'} {shown}")
            out.append(f"버튼 {len(buttons)}개: " + ", ".join(f"'{b[2]}'" for b in buttons))
            try:
                win.bring_to_front(h)
                win.capture_screen(h).save(root / "login_diag.png")
                out.append(f"그림: {root / 'login_diag.png'}")
            except Exception as e:
                out.append(f"그림 저장 실패: {e}")
    text = "\n".join(out)
    print("\n" + text)
    (root / "login_diag.txt").write_text(text, encoding="utf-8")
    print(f"\n결과 파일: {root / 'login_diag.txt'}  (이 내용을 보내 주세요. 비밀번호는 들어 있지 않습니다)")


def fill_edits(h, c: dict) -> bool:
    """로그인 창의 입력칸(Edit)에 글자를 직접 넣는다. 입력칸을 못 찾으면 False (키 입력 방식으로)."""
    try:
        from pywinauto import Application
        dlg = Application(backend="win32").connect(handle=h).window(handle=h)
        edits = [e for e in dlg.descendants(class_name="Edit") if e.is_visible() and e.is_enabled()]
        if len(edits) < 2:
            return False
        edits[0].set_edit_text(c["id"])
        edits[1].set_edit_text(c["pw"])
        if len(edits) >= 3 and c["cert"]:
            edits[2].set_edit_text(c["cert"])
        time.sleep(0.3)
        dlg.set_focus()
        dlg.type_keys("{ENTER}")
        return True
    except Exception as e:
        log.info("입력칸 직접 입력 실패 (%s) → 키 입력 방식으로", e)
        return False


def type_keys(keys: list, c: dict):
    import pyautogui
    for k in keys:
        if k == "{tab}":
            pyautogui.press("tab")
        elif k == "{enter}":
            pyautogui.press("enter")
        elif k in ("{id}", "{pw}", "{cert}"):
            v = c[k.strip("{}")]
            if v:
                pyautogui.hotkey("ctrl", "a")
                time.sleep(0.3)             # 첫 글자가 빠지지 않게
                pyautogui.write(v, interval=0.06)
        elif k.startswith("{sleep"):
            time.sleep(float(k[6:-1] or 1))
        time.sleep(0.2)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    cfg = load_config(BASE / "config.yaml")
    root = BASE / cfg.get("output_dir", "captures")
    root.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.StreamHandler(sys.stdout),
                                  logging.FileHandler(root / "autostart.log", encoding="utf-8")])
    cmd = argv[0] if argv else "all"
    if cmd == "setup":
        return setup()
    if cmd == "creds":
        print("저장된 로그인 정보:", creds_status())
        return 0
    if cmd == "forget":
        forget()
        return 0
    if cmd == "windows":
        list_windows()
        return 0
    if cmd == "diag":
        diag(cfg)
        return 0
    if cmd == "try":
        print("로그인 입력 방식을 골라 시험합니다 (영웅문을 끈 상태에서):")
        print("  1 = 글자 통째로 넣기 (기본)")
        print("  2 = 창 메시지로 한 글자씩 보내기")
        print("  3 = 입력칸 클릭 후 키 입력")
        print("  4 = 탭·엔터 순서 키 입력 (login_keys)")
        m = {"1": "auto", "2": "message", "3": "click", "4": "keys"}.get(
            (argv[1] if len(argv) > 1 else input("번호 [1]: ")).strip() or "1", "auto")
        ok = login(cfg, method=m)
        print("\n결과:", "성공 ✅" if ok else "실패 ❌",
              f"→ 성공한 번호를 config.yaml 의 autostart.login_method: {m} 로 적으세요." if ok else
              "(다른 번호로 다시 해 보세요. 영웅문은 끄고)")
        return 0 if ok else 1
    if cmd == "check":
        log.info("아침 점검 시작")
        why = market_days.holiday(dt.date.today(), cfg)
        if why:
            log.info("오늘은 휴장일(%s)이라 영웅문과 알림을 켜지 않습니다", why)
            if (cfg.get("slack") or {}).get("notify_start", True) is not False:
                _notice(cfg, f"오늘은 휴장일({why})이라 패턴 알림을 쉽니다.")
            return 0
        ok = ensure_login(cfg, "아침 점검")
        if not ok:
            _fail_notice(cfg)
            return 1
        import alert
        return alert.main([])           # 알림이 이미 돌고 있으면 바로 끝난다
    if cmd == "all":
        d = int(acfg(cfg)["boot_delay"])
        log.info("부팅 직후라 %d초 기다립니다 (네트워크·보안 프로그램 준비)", d)
        time.sleep(d)
    ok = False
    for i in range(3):                  # 실패하면 두 번 더
        try:
            ok = login(cfg)
        except Exception as e:
            log.exception("로그인 중 오류: %s", e)
        if ok:
            break
        log.warning("로그인 재시도 %d/2 (1분 뒤)", i + 1)
        time.sleep(60)
    if not ok:
        _fail_notice(cfg)
        return 1
    if cmd == "login":
        return 0
    import alert
    return alert.main([])


if __name__ == "__main__":
    sys.exit(main())
