"""영웅문 패턴 알림 제어판 (GUI): .bat 파일 대신 창 하나에서 실행·중지·시험·설정·로그 보기.

  gui.bat 더블클릭 (관리자 권한으로 자동 실행. 바로가기·확인 창 없애기는 '자동 시작·도구' 탭)

탭
  운영        알림 시작/중지/재시작, 영웅문 로그인 점검, 오늘 보낸 알림, 알림 DB
  시험        전체 흐름 시험(full_test), 한 바퀴 시험(test_run), 조건검색만, 알림 채널 시험, 그림 판정
  종목 DB     날짜별 판정 종목 등록 (오늘 급등 종목 조회 / 직접 등록 / 날짜 복사) + 관심종목, 출처 db / fixed
  설정        자주 바꾸는 config.yaml 값 (주석은 그대로 둠), 메모장으로 열기
  자동 시작·도구  예약 작업 켜기/끄기, 로그인 정보 저장, 보정(calibrate), 카카오 로그인, 학습 등
  로그 보기   alert.log·autostart.log·full_test.log·판정기록.txt 등을 실시간으로

아래 '실행 출력' 칸에는 이 창에서 시작한 작업의 출력이 나오고 [작업 중지] 로 멈춥니다.
알림 프로그램(alert.py)은 창 없이 따로 돌아서, 이 제어판을 닫아도 계속 돕니다.
추가 설치 없음 (tkinter 는 Python 기본).
"""
from __future__ import annotations

import dpi  # noqa: F401  모니터별 화면 배율 (글자가 흐리지 않게)

import datetime as dt
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

import market_days
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
CFG_PATH = BASE / "config.yaml"
START_FLAG = BASE / "gui_start.flag"     # gui.bat start 가 만들면 제어판이 알림 시작 (alert_start.sh)
START_DONE = BASE / "gui_start.done"

WIN = sys.platform == "win32"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
NEW_CONSOLE = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
NEW_GROUP = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)


def _python_exe() -> str:
    """pythonw.exe 로 떠 있어도 자식은 python.exe 로 (출력·콘솔이 있어야 함)."""
    exe = Path(sys.executable or "python")
    if exe.name.lower() == "pythonw.exe":
        p = exe.with_name("python.exe")
        if p.exists():
            return str(p)
    return str(exe)


PY = _python_exe()

SRC_CHOICES = ["condition", "watchlist", "both", "db", "fixed", "db,fixed",
               "condition,db", "condition,fixed", "condition,db,fixed", "star", "condition,star", "fixed,star",
               "condition,fixed,star", "condition,db,fixed,star"]   # 종목 출처 고르기
TEST_SRC_CFG = "설정대로"        # 시험 탭 종목 출처: config 의 test_stock_source 를 따름
TASK_ALERT = "HeroPatternAlert"
TASK_CHECK = "HeroPatternAlert_Check"
TASK_BOT = "HeroPatternBot"
TASK_GUI = "HeroPatternGUI"

# 설정 탭: 이름 → (종류, 설명, 고를 값)
SETTINGS = [
    ("stock_source", "choice", "운영 종목 출처 (db = 종목 DB 등록 종목, fixed = 관심종목, star = 검색기 찜)",
     SRC_CHOICES),
    ("test_stock_source", "choice", "시험 종목 출처 (빈칸 = 운영과 같음)",
     [""] + SRC_CHOICES),
    ("condition.name", "str", "조건식 이름 (비우면 내조건식 1번째)", None),
    ("condition.total_max", "int", "하루 판정 종목 수 (0=제한 없음)", None),
    ("condition.use_second", "bool", "모자라면 두 번째 조건식으로 채움", None),
    ("condition.read_time", "time", "조건검색 읽는 시각 (HH:MM)", None),
    ("alert.end_time", "time", "알림 끝내는 시각 (HH:MM, 비우면 장 마감까지)", None),
    ("alert.follow_after_end", "bool", "끝내는 시각 뒤에도 잡힌 패턴은 끝까지", None),
    ("stars.token", "str", "검색기 토큰 (출처 star = ★ 찜)", None),
    ("notify.channels", "list", "알림 채널 (쉼표로: slack,discord,kakao)", None),
    ("surge_max_pct", "num", "알림 중단 상승률 %", None),
    ("surge_bars", "int", "패턴 뒤 알림 봉 수", None),
    ("cyan_min", "num", "하늘색 두께 기준 (0~1)", None),
    ("blue_bottom_min", "num", "파란 선 바닥 기준 (0~1)", None),
    ("chart_monitor", "monitor", "영웅문 둘 모니터 (auto / 0=안 옮김 / 번호)", ["auto", "0", "1", "2", "3"]),
    ("autostart.login_method", "choice", "로그인 입력 방식", ["auto", "message", "click", "keys"]),
    ("db.enabled", "bool", "알림 DB 기록", None),
    ("db.test_enabled", "bool", "시험 알림을 시험 DB 에 기록", None),
    ("stock_db.surge_pct", "num", "급등 종목 기준 % (종목 DB)", None),
]

# 설정 탭 아래: 종목 DB 급등·눌림목 조회 기준 (config 에 없으면 프로그램 기본값을 보여 줌)
PB_SETTINGS = [
    ("stock_db.pullback.days", "int", "눌림목 찾는 기간 (거래일, 최대 20)", 10),
    ("stock_db.pullback.surge_pct", "num", "눌림목 급등 기준 %", 15),
    ("stock_db.pullback.min_days_after", "int", "급등 뒤 최소 거래일", 2),
    ("stock_db.pullback.max_days_after", "int", "급등 뒤 최대 거래일 (0=제한 없음)", 5),
    ("stock_db.pullback.drop_min", "num", "고가 대비 최소 하락 %", 5),
    ("stock_db.pullback.drop_max", "num", "고가 대비 최대 하락 %", 25),
    ("stock_db.pullback.keep_base", "bool", "급등 전날 종가 위만", True),
    ("stock_db.pullback.vol_mult", "num", "급등일 거래량 배수 이상 (0=안 봄)", 3.0),
    ("stock_db.pullback.base_days", "int", "평소 거래량 = 급등 전 며칠 평균", 5),
    ("stock_db.pullback.vol_dry", "num", "조정 거래량 ≤ 급등일의 (0~1, 0=안 봄)", 0.4),
    ("stock_db.pullback.obv_keep", "num", "OBV 유지율 이상 (0~1, 0=안 봄)", 0.9),
    ("stock_db.pullback.obv_slope", "bool", "OBV 기울기 0 이상", True),
    ("stock_db.pullback.obv_slope_days", "int", "OBV 기울기 볼 거래일", 3),
    ("stock_db.filters.min_price", "int", "최저 가격 원 (0=안 뺌)", 2000),
    ("stock_db.filters.exclude_managed", "bool", "관리종목 빼기", True),
    ("stock_db.filters.exclude_deficit", "bool", "적자(EPS<0) 빼기", True),
    ("stock_db.filters.apply_to_surge", "bool", "급등 조회에도 빼기 적용", True),
]


# ------------------------------------------------------------------ config
_IMPORT_LOCK = threading.Lock()


def load_cfg() -> dict:
    with _IMPORT_LOCK:          # 여러 스레드가 capture 를 동시에 처음 불러오면 'cannot import name' 오류가 남
        from capture import load_config
    return load_config(CFG_PATH) or {}


# install.bat(requirements.txt) 로 설치되는 것 중 제어판·알림에 꼭 필요한 것: 모듈 이름 → pip 이름
NEEDED = {"yaml": "PyYAML", "numpy": "numpy", "PIL": "Pillow", "pyautogui": "pyautogui", "win32gui": "pywin32"}


def missing_modules() -> list[str]:
    import importlib.util
    names = NEEDED if WIN else {k: v for k, v in NEEDED.items() if k not in ("win32gui", "pyautogui")}
    return [pip for mod, pip in names.items() if importlib.util.find_spec(mod) is None]


def startup_check(root: tk.Tk) -> bool:
    """라이브러리가 없는 Python 으로 열렸거나(gui.py 를 직접 더블클릭 등) 관리자가 아니면 gui.bat 으로 다시 열기.
    False 면 이 창은 닫는다."""
    miss = missing_modules()
    admin = is_admin()
    if not miss and (admin or not WIN):
        return True
    bat = BASE / "gui.bat"
    via_bat = os.environ.get("HERO_GUI_BAT") == "1"     # gui.bat 으로 열렸는데도 라이브러리가 없으면
    if miss and via_bat:
        if messagebox.askyesno(
                "라이브러리 없음",
                f"이 Python 에 필요한 라이브러리가 없습니다: {', '.join(miss)}\n({sys.executable})\n\n"
                "지금 install.bat 으로 설치할까요? (새 창, 끝나면 제어판을 다시 여세요)"):
            subprocess.Popen(["cmd", "/c", str(BASE / "install.bat")], cwd=str(BASE), creationflags=NEW_CONSOLE)
        return False
    why = []
    if miss:
        why.append(f"이 Python 에 라이브러리가 없음: {', '.join(miss)}\n  ({sys.executable})")
    if not admin:
        why.append("관리자 권한이 아님 (영웅문 클릭·입력이 막힘)")
    if WIN and bat.exists() and messagebox.askyesno(
            "gui.bat 으로 다시 열기",
            "제어판이 gui.bat 이 아닌 방법으로 열린 것 같습니다.\n\n" + "\n".join(why) +
            "\n\ngui.bat 으로 다시 열까요? (install.bat 과 같은 Python, 관리자 권한)"):
        os.startfile(str(bat))
        return False
    return not miss          # 라이브러리가 없으면 열어 봐야 오류만 나므로 닫음


def get_val(cfg: dict, key: str):
    v = cfg
    for k in key.split("."):
        v = v.get(k) if isinstance(v, dict) else None
    return v


def show_val(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, list):
        return ", ".join(str(x) for x in v)
    return str(v)


def fmt_val(kind: str, v: str) -> str:
    v = v.strip()
    if kind == "num":
        x = float(v)
        return str(int(x)) if x.is_integer() and "." not in v else str(x)
    if kind == "int":
        return str(int(v))
    if kind == "bool":
        if v.lower() not in ("true", "false"):
            raise ValueError("true 또는 false")
        return v.lower()
    if kind == "time":
        if v == "":
            return '""'
        if not re.fullmatch(r"\d{1,2}:\d{2}", v):
            raise ValueError("HH:MM 형식")
        return f'"{v}"'
    if kind == "list":
        return "[" + ", ".join(x.strip() for x in v.split(",") if x.strip()) + "]"
    if kind == "monitor":
        if v != "auto" and not v.isdigit():
            raise ValueError("auto 또는 숫자")
        return v
    if kind == "str":
        return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'
    if v == "" and kind == "choice":
        return '""'
    if not re.fullmatch(r"[A-Za-z_][A-Za-z_,]*", v):
        raise ValueError("영문 단어")
    return v


def stock_db_norm(s: str) -> str:
    import stock_db
    return stock_db.norm_day(s)


def set_config(key: str, value: str) -> None:
    if key.count(".") >= 2:                      # stock_db.pullback.vol_mult 같은 3단계 키
        set_config_nested(key, value)
        return
    from discord_bot import set_config as _set   # 주석을 지키며 한 줄만 바꿈 (!설정 과 같은 방식)
    _set(key, value)


def set_config_nested(key: str, value: str, path: Path | None = None) -> None:
    """config.yaml 에서 a.b.c 값을 주석을 지키며 한 줄만 바꾼다. 없는 단계(섹션)는 그 블록 끝에 만든다."""
    path = path or CFG_PATH
    lines = path.read_text(encoding="utf-8").splitlines()
    parts = key.split(".")
    start, end, indent = 0, len(lines), -1          # 지금 찾는 블록 [start, end), 부모 들여쓰기

    def ind(s: str) -> int:
        return len(s) - len(s.lstrip(" "))

    for depth, part in enumerate(parts):
        last = depth == len(parts) - 1
        idx = None
        child = None
        for i in range(start, end):
            t = lines[i]
            if not t.strip() or t.lstrip().startswith("#"):
                continue
            n = ind(t)
            if n <= indent:
                continue
            if child is None:
                child = n
            if n == child and re.match(rf"^\s*{re.escape(part)}:(\s|$)", t):
                idx = i
                break
        if child is None:
            child = indent + 2 if indent >= 0 else 0
        if idx is None:                              # 없으면 블록 끝(뒤 빈 줄 앞)에 새로
            at = end
            while at > start and (not lines[at - 1].strip() or lines[at - 1].lstrip().startswith("#")):
                at -= 1                              # 블록 뒤 빈 줄·다음 섹션 설명 주석 앞에
            new = " " * child + part + ":" + (f" {value}" if last else "")
            lines.insert(at, new)
            idx = at
            if last:
                break
        elif last:
            m = re.match(r"^(\s*[\w.]+:\s*)(.*?)(\s+#.*)?$", lines[idx])
            lines[idx] = f"{m.group(1)}{value}{m.group(3) or ''}" if m else lines[idx]
            if m and not m.group(1).endswith(" "):
                lines[idx] = lines[idx].replace(":", ": ", 1)
            break
        # 다음 단계: 이 줄 아래 블록
        indent = child
        start = idx + 1
        end = next((i for i in range(start, len(lines))
                    if lines[i].strip() and not lines[i].lstrip().startswith("#") and ind(lines[i]) <= indent),
                   len(lines))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


# ------------------------------------------------------------------ 프로세스·Windows 상태
def run_quiet(cmd: list[str], timeout: float = 20) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, encoding="cp949" if WIN else "utf-8",
                          errors="replace", timeout=timeout, creationflags=NO_WINDOW, cwd=str(BASE))


def is_admin() -> bool:
    if not WIN:
        return True
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def pid_alive(pid: int) -> bool:
    if not WIN:
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    try:
        r = run_quiet(["tasklist", "/FI", f"PID eq {pid}", "/NH"], 10)
        return str(pid) in r.stdout
    except Exception:
        return False


def kill_tree(pid: int) -> None:
    if WIN:
        run_quiet(["taskkill", "/PID", str(pid), "/T", "/F"])
    else:
        try:
            os.kill(pid, 9)
        except OSError:
            pass


def root_dir(cfg: dict | None = None) -> Path:
    try:
        cfg = cfg if cfg is not None else load_cfg()
    except Exception:
        cfg = {}
    return BASE / (cfg.get("output_dir") or "captures")


def read_pid(name: str) -> int | None:
    p = root_dir() / name
    try:
        pid = int(p.read_text().strip())
    except Exception:
        return None
    return pid if pid_alive(pid) else None


def task_exists(name: str) -> bool:
    if not WIN:
        return False
    try:
        return run_quiet(["schtasks", "/Query", "/TN", name], 15).returncode == 0
    except Exception:
        return False


def top_window_titles() -> list[str]:
    if not WIN:
        return []
    import ctypes
    from ctypes import wintypes
    u = ctypes.windll.user32
    out: list[str] = []
    proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(h, _):
        if u.IsWindowVisible(h):
            n = u.GetWindowTextLengthW(h)
            if n:
                b = ctypes.create_unicode_buffer(n + 1)
                u.GetWindowTextW(h, b, n + 1)
                out.append(b.value)
        return True
    u.EnumWindows(proto(cb), 0)
    return out


def hero_state(cfg: dict) -> str:
    titles = top_window_titles()
    if not WIN:
        return "알 수 없음 (Windows 아님)"
    main_kw = get_val(cfg, "autostart.main_window_keyword") or "영웅문"
    if not any(main_kw in t for t in titles):
        return "꺼짐"
    # 차트 창은 영웅문 본창 안(MDI)이라 위 목록에 안 나올 수 있어 win 모듈로 확인
    try:
        import win
        if win.find_chart_window(cfg.get("window_keyword", "[0600]")):
            return "실행 중 (차트 창 있음)"
    except Exception:
        pass
    return "실행 중"


# ------------------------------------------------------------------ 화면
ANSI = re.compile(r"\x1b\[([0-9;]*)m")

# ---- 간단히 보기: 로그 줄을 사람이 읽기 쉽게 (원본 로그 파일은 그대로, 화면 표시만)
TS_LINE = re.compile(r"^(?:\d{4}-\d{2}-\d{2} )?(\d{2}:\d{2}:\d{2})(?:,\d+)? (DEBUG|INFO|WARNING|ERROR|CRITICAL) (.*)$", re.S)
NOISY = ("저장 (패널", "입력칸", "클릭 화면좌표", "컨트롤 목록", "입력에서 바뀜", "연결 확인", "알림 기준 점수",
         "알림 채널:", "알림 기록 DB", "디스코드 사용", "HTTP Request", "가격축 읽기", "현재가 읽기 실패",
         "종목 읽기 일부", "다시 입력 (", "자동 분리 실패", "화면번호 입력칸")


MONITOR_LINE = re.compile(r"모니터|배율 인식|배율 \d+%")


def hide_monitor(line: str) -> bool:
    """모니터·화면 배율 관련 줄은 제어판 로그에서 숨김 (경고·오류 줄은 보임). 원본 로그 파일은 그대로."""
    return bool(MONITOR_LINE.search(line)) and not any(k in line for k in ("⚠", "❌", " WARNING ", " ERROR "))


def simplify(line: str) -> str | None:
    """'2026-12-09 09:10:01,123 INFO 메시지' → '09:10:01  메시지'. 세부 줄(들여쓴 줄·좌표·연결 확인 등)과
    오류 추적(Traceback) 중간 줄은 숨김. None = 보이지 않음."""
    s = line.rstrip("\n")
    m = TS_LINE.match(s)
    if m:
        hm, lvl, msg = m.groups()
        if lvl == "DEBUG":
            return None
        if lvl == "INFO" and ((msg.startswith(" ") and "★" not in msg) or any(k in msg for k in NOISY)):
            return None
        mark = {"WARNING": "⚠ ", "ERROR": "❌ ", "CRITICAL": "❌ "}.get(lvl, "")
        msg = " ".join(msg.split())
        if len(msg) > 140:                       # 긴 종목 목록 등은 줄여서 (자세히 에서 전체)
            msg = msg[:137] + "…"
        return f"{hm}  {mark}{msg}\n"
    if not s.strip() or s.startswith(("Traceback", "  File ", "    ")):
        return None
    return line


class App:
    G1_TITLE = "급등 종목 조회 (오늘 = 네이버, 지난 날짜 = KRX 계정)"

    def __init__(self, root: tk.Tk):
        self.root = root
        self.q: queue.Queue = queue.Queue()
        self.job: subprocess.Popen | None = None
        self.job_name = ""
        self.job_then = None
        self.big: tk.Text | None = None
        self.big_win = None
        self.mini = None                 # 알림 시작 뒤 작은 진행 창
        self.mini_lines: list = []
        self.mini_next = ""
        from collections import deque
        self.buf: deque = deque(maxlen=20000)     # 실행 출력 원본 줄 (간단히/자세히 바꿀 때 다시 그림)
        self.detail = tk.BooleanVar(value=True)      # 기본 자세히 (F8 로 간단히/자세히)
        self.alert_pos: int | None = None          # alert.log 를 실행 출력 칸에 이어 붙이는 위치
        self.alert_follow_until = 0.0
        self.job_started = 0.0
        self.status: dict = {}
        self.tail_path: Path | None = None
        self.tail_pos = 0
        self.vars: dict[str, tk.StringVar] = {}

        root.title("패턴 알림 제어판" + ("" if is_admin() else "  (관리자 아님)"))
        # 기본 1360x1060, 화면(주 모니터)보다 크면 화면에 맞춤
        gw = min(1360, root.winfo_screenwidth() - 40)
        gh = min(1060, root.winfo_screenheight() - 80)
        root.geometry(f"{gw}x{gh}")
        root.minsize(900, 600)
        try:
            ttk.Style().theme_use("vista" if WIN else "clam")
        except tk.TclError:
            pass
        self.font = ("맑은 고딕", 10) if WIN else ("TkDefaultFont", 10)
        self.mono = ("맑은 고딕", 9) if WIN else ("TkFixedFont", 9)
        ttk.Style().configure(".", font=self.font)
        ttk.Style().configure("Big.TButton", font=(self.font[0], 11, "bold"), padding=6)

        self._status_bar()
        # tk.PanedWindow: 칸마다 최소 높이를 줄 수 있어, 화면 배율·창 크기와 상관없이 탭이 사라지지 않음
        # (ttk.PanedWindow + sashpos 는 Windows 에서 창이 그려지기 전에 불려 탭 칸이 0 이 되던 문제)
        pane = tk.PanedWindow(root, orient=tk.VERTICAL, sashwidth=7, sashrelief=tk.RAISED, bd=0)
        pane.pack(fill=tk.BOTH, expand=True, padx=6, pady=(0, 6))
        self.nb = ttk.Notebook(pane)
        pane.add(self.nb, minsize=260, stretch="always")
        self._tab_run()
        self._tab_test()
        self._tab_stocks()
        self._tab_settings()
        self._tab_tools()
        self._tab_logs()
        pane.add(self._output_frame(pane), minsize=220, height=400, stretch="always")   # 최대화하면 같이 커짐

        root.protocol("WM_DELETE_WINDOW", self.on_close)
        self._mon = None            # 최대화 전 창이 있던 모니터 (최대화를 그 모니터에서 하도록)
        self._last_state = "normal"
        root.bind("<Configure>", self._on_configure, add="+")
        root.after(100, self.pump)
        root.after(500, self.refresh_status)
        root.after(1000, self.tail_tick)
        root.after(1500, self.alert_tick)
        root.after(1200, self.start_flag_tick)
        self._bind_keys(root)
        self._global_hotkeys()
        if not is_admin() and WIN:
            self.out("⚠ 관리자 권한이 아닙니다. 영웅문(관리자)에 클릭·입력이 막힐 수 있으니 gui.bat 으로 여세요.\n", "err")
        self.out(f"제어판 시작 ({BASE})\n", "dim")

    # ---------------------------------------------------------- 위: 상태 줄
    def _status_bar(self):
        f = ttk.Frame(self.root, padding=(8, 6))
        f.pack(fill=tk.X)
        self.st_alert = ttk.Label(f, text="알림: 확인 중…", font=(self.font[0], 11, "bold"))
        self.st_alert.pack(side=tk.LEFT, padx=(0, 18))
        self.st_hero = ttk.Label(f, text="영웅문: …")
        self.st_hero.pack(side=tk.LEFT, padx=(0, 18))
        self.st_auto = ttk.Label(f, text="자동 시작: …")
        self.st_auto.pack(side=tk.LEFT, padx=(0, 18))
        self.st_bot = ttk.Label(f, text="명령봇: …")
        self.st_bot.pack(side=tk.LEFT, padx=(0, 18))
        ttk.Button(f, text="새로고침", command=lambda: self.refresh_status(force=True)).pack(side=tk.RIGHT)
        self.st_time = ttk.Label(f, text="")
        self.st_time.pack(side=tk.RIGHT, padx=8)

    def refresh_status(self, force: bool = False):
        def work():
            s = {}
            try:
                cfg = load_cfg()
            except Exception as e:
                cfg = {}
                s["cfg_err"] = str(e)
            s["alert"] = read_pid("alert.pid")
            s["bot"] = read_pid("discord_bot.pid")
            try:
                s["hero"] = hero_state(cfg)
            except Exception as e:
                s["hero"] = f"확인 실패 ({e})"
            now = time.time()
            if force or now - self.status.get("_tasks_at", 0) > 60:
                s["tasks"] = {n: task_exists(n) for n in (TASK_ALERT, TASK_CHECK, TASK_BOT, TASK_GUI)}
                s["_tasks_at"] = now
            self.q.put(("status", s))
        threading.Thread(target=work, daemon=True).start()
        if not force:
            self.root.after(5000, self.refresh_status)

    def show_status(self, s: dict):
        self.status.update(s)
        if self.mini is not None:
            self._mini_draw()
        pid = self.status.get("alert")
        self.st_alert.configure(text=f"● 알림 실행 중 (PID {pid})" if pid else "○ 알림 꺼짐",
                                foreground="#0a7d2c" if pid else "#b00020")
        self.st_hero.configure(text="영웅문: " + str(self.status.get("hero", "")))
        t = self.status.get("tasks") or {}
        self.st_auto.configure(text="자동 시작: " + ("켜짐" if t.get(TASK_ALERT) else "꺼짐") +
                               (" (+08:30 점검)" if t.get(TASK_CHECK) else ""))
        self.st_bot.configure(text="명령봇: " + ("실행 중" if self.status.get("bot") else "꺼짐") +
                              (" / 자동 시작" if t.get(TASK_BOT) else ""))
        self.st_time.configure(text=dt.datetime.now().strftime("%H:%M:%S"))
        if hasattr(self, "task_labels"):
            for n, lab in self.task_labels.items():
                lab.configure(text="등록됨" if t.get(n) else "없음",
                              foreground="#0a7d2c" if t.get(n) else "#666")
        if s.get("cfg_err"):
            self.out(f"config.yaml 읽기 오류: {s['cfg_err']}\n", "err")

    # ---------------------------------------------------------- 아래: 실행 출력
    def _output_frame(self, parent):
        f = ttk.Frame(parent)
        top = ttk.Frame(f)
        top.pack(fill=tk.X, pady=(4, 2))
        self.job_label = ttk.Label(top, text="실행 출력 (작업 없음)", font=(self.font[0], 10, "bold"))
        self.job_label.pack(side=tk.LEFT)
        ttk.Button(top, text="지우기", command=self.clear_out).pack(side=tk.RIGHT)
        ttk.Button(top, text="⛶ 로그 크게 보기 (F7)", command=self.big_log).pack(side=tk.RIGHT, padx=6)
        ttk.Checkbutton(top, text="자세히 (F8)", variable=self.detail, command=self.rerender).pack(side=tk.RIGHT, padx=6)
        self.stop_btn = ttk.Button(top, text="■ 작업 중지 (시험 등)", command=self.stop_job, state=tk.DISABLED)
        self.stop_btn.pack(side=tk.RIGHT, padx=6)
        self.text_out = self._text(f)
        return f

    def _text(self, parent) -> tk.Text:
        box = ttk.Frame(parent)
        box.pack(fill=tk.BOTH, expand=True)
        t = tk.Text(box, wrap=tk.WORD, font=self.mono, height=8, bg="#1e1e1e", fg="#dcdcdc", insertbackground="white",
                    undo=False)
        sb = ttk.Scrollbar(box, command=t.yview)
        t.configure(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        t.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        t.tag_configure("red", foreground="#ff5c5c")
        t.tag_configure("err", foreground="#ff5c5c")
        t.tag_configure("warn", foreground="#f0c674")
        t.tag_configure("star", foreground="#7ee787", font=(self.mono[0], self.mono[1], "bold"))
        t.tag_configure("dim", foreground="#8a8a8a")
        t.tag_configure("head", foreground="#79c0ff")
        return t

    def write(self, t: tk.Text, line: str, tag: str | None = None, follow: bool = True):
        """ANSI 빨강(quick_judge 통과 수치)과 ERROR/WARNING/★ 줄 색을 입혀 넣는다."""
        base = tag
        if base is None:
            if " ERROR " in line or "Traceback" in line or "❌" in line:
                base = "err"
            elif " WARNING " in line or "⚠" in line:
                base = "warn"
            elif "★" in line or "✅" in line:
                base = "star"
            elif line.startswith(("=====", "[", "---")):
                base = "head"
        at_end = t.yview()[1] > 0.999
        pos, cur = 0, base
        for m in ANSI.finditer(line):
            if m.start() > pos:
                t.insert(tk.END, line[pos:m.start()], cur or ())
            codes = m.group(1).split(";")
            if any(c in ("31", "91") for c in codes):
                cur = "red"
            elif "0" in codes or m.group(1) == "":
                cur = base
            pos = m.end()
        t.insert(tk.END, line[pos:], cur or ())
        n = int(t.index("end-1c").split(".")[0])
        if n > 20000:
            t.delete("1.0", f"{n - 15000}.0")
        if follow and at_end:
            t.see(tk.END)

    # ---------------------------------------------------------- 작은 진행 창 (알림 시작 뒤)
    MINI_N = 8

    def mini_mode(self, kind: str = "alert"):
        """제어판은 최소화하고, 화면 오른쪽 아래에 항상 위 작은 창: 상태·다음 캡처·최근 진행 줄(최신이 맨 위).
        kind: alert = 알림(운영), job = 시험 등 제어판 작업."""
        if self.mini is not None:
            if getattr(self, "mini_kind", "alert") == kind:
                try:
                    self.mini.deiconify()
                    self.mini.lift()
                    self._mini_draw()
                    return
                except tk.TclError:
                    pass
            try:
                self.mini.destroy()
            except tk.TclError:
                pass
            self.mini = None
        self.mini_kind = kind
        w = tk.Toplevel(self.root)
        w.title("패턴 알림 - 진행")
        w.attributes("-topmost", True)
        w.configure(bg="#1e1e1e")
        top = tk.Frame(w, bg="#1e1e1e")
        top.pack(fill=tk.X, padx=6, pady=(6, 2))
        self.mini_head = tk.Label(top, text="● 알림 시작 중…", fg="#7ee787", bg="#1e1e1e",
                                  font=(self.font[0], 11, "bold"), anchor="w")
        self.mini_head.pack(side=tk.LEFT, fill=tk.X, expand=True)
        btns = tk.Frame(w, bg="#1e1e1e")
        btns.pack(fill=tk.X, padx=6, pady=(0, 4))
        if kind == "job":
            ttk.Button(btns, text="■ 시험 중지", command=self.stop_job).pack(side=tk.LEFT)
        else:
            ttk.Button(btns, text="■ 알림 중지 (F6)", command=self.stop_alert).pack(side=tk.LEFT)
        ttk.Button(btns, text="⛶ 로그", command=self.big_log).pack(side=tk.LEFT, padx=4)
        ttk.Button(btns, text="제어판 열기", command=self.mini_close).pack(side=tk.RIGHT)
        self.mini_list = tk.Text(w, height=self.MINI_N, width=64, wrap=tk.NONE, font=self.mono,
                                 bg="#1e1e1e", fg="#dcdcdc", bd=0, highlightthickness=0)
        self.mini_list.pack(fill=tk.BOTH, expand=True, padx=6, pady=(0, 6))
        for tg, col in (("err", "#ff5c5c"), ("warn", "#f0c674"), ("star", "#7ee787"), ("dim", "#8a8a8a")):
            self.mini_list.tag_configure(tg, foreground=col)
        self.mini = w
        self.mini_lines, self.mini_next = [], ""
        if kind == "job":
            self.root.after(1000, self._mini_tick)
        for line, _ in list(self.buf)[-40:]:          # 방금 전 줄들로 채움
            self._mini_feed(line, redraw=False)
        self._mini_draw()
        self._bind_keys(w)
        w.protocol("WM_DELETE_WINDOW", self.mini_close)
        # 오른쪽 아래 (제어판이 있는 모니터)
        w.update_idletasks()
        ww, wh = w.winfo_reqwidth(), w.winfo_reqheight()
        try:
            _, (l, t, r, b) = self._monitor_work(self._hwnd()) if WIN else (None, (0, 0, w.winfo_screenwidth(), w.winfo_screenheight()))
        except Exception:
            l, t, r, b = 0, 0, w.winfo_screenwidth(), w.winfo_screenheight()
        w.geometry(f"+{max(l, r - ww - 16)}+{max(t, b - wh - 48)}")
        self.root.iconify()                          # 제어판은 최소화

    def mini_close(self):
        """작은 창을 닫고 제어판을 다시 띄움 (알림은 계속 돎)."""
        if self.mini is not None:
            try:
                self.mini.destroy()
            except tk.TclError:
                pass
        self.mini = None
        self.root.deiconify()
        self.root.lift()

    def _mini_feed(self, line: str, redraw: bool = True):
        s = simplify(line)
        if s is None or hide_monitor(line):
            return
        s = s.strip()
        m = re.search(r"다음 캡처: (?:\d{2}-\d{2} )?(\d{2}:\d{2})", s)
        if m:
            self.mini_next = m.group(1)
        self.mini_lines.insert(0, s)                 # 최신이 맨 위
        del self.mini_lines[self.MINI_N:]
        if redraw:
            self._mini_draw()

    def _mini_tick(self):
        """시험 작은 창: 걸린 시간 갱신 (작업이 끝나면 멈춤)."""
        if self.mini is None or getattr(self, "mini_kind", "") != "job":
            return
        self._mini_draw()
        if self.job and self.job.poll() is None:
            self.root.after(1000, self._mini_tick)

    def _mini_draw(self):
        try:
            if getattr(self, "mini_kind", "alert") == "job":
                run = bool(self.job and self.job.poll() is None)
                took = int(time.time() - self.job_started) if self.job_started else 0
                head = (f"● {self.job_name} 실행 중 ({took // 60}분 {took % 60}초)" if run else
                        f"○ {self.job_name} 끝" + (f" (종료 코드 {self.job.returncode})" if self.job else ""))
                ok = run or (self.job is not None and self.job.returncode == 0)
                self.mini_head.configure(text=head, fg="#7ee787" if run else ("#79c0ff" if ok else "#ff5c5c"))
            else:
                run = bool(self.status.get("alert") or time.time() < self.alert_follow_until)
                self.mini_head.configure(
                    text=("● 알림 실행 중" if run else "○ 알림 꺼짐") + (f"  ·  다음 캡처 {self.mini_next}" if self.mini_next else ""),
                    fg="#7ee787" if run else "#ff5c5c")
            t = self.mini_list
            t.configure(state=tk.NORMAL)
            t.delete("1.0", tk.END)
            for i, s in enumerate(self.mini_lines):
                tag = "err" if "❌" in s else "warn" if "⚠" in s else "star" if "★" in s else ("" if i == 0 else "dim")
                t.insert(tk.END, s + "\n", tag or ())
            t.configure(state=tk.DISABLED)
        except tk.TclError:
            self.mini = None

    def _shown(self, line: str) -> str | None:
        if hide_monitor(line):
            return None
        return line if self.detail.get() else simplify(line)

    def out(self, line: str, tag: str | None = None):
        self.buf.append((line, tag))
        if self.mini is not None:
            self._mini_feed(line)
        disp = self._shown(line)
        if disp is None:
            return
        self.write(self.text_out, disp, tag)
        if self.big is not None:
            try:
                self.write(self.big, disp, tag)
            except tk.TclError:
                self.big = None

    def _render(self, t: tk.Text):
        t.delete("1.0", tk.END)
        for line, tag in self.buf:
            disp = self._shown(line)
            if disp is not None:
                self.write(t, disp, tag, follow=False)
        t.see(tk.END)

    def rerender(self):
        self._render(self.text_out)
        self.load_log()
        if self.big is not None:
            try:
                self._render(self.big)
            except tk.TclError:
                self.big = None

    def clear_out(self):
        self.buf.clear()
        self.text_out.delete("1.0", tk.END)
        if self.big is not None:
            try:
                self.big.delete("1.0", tk.END)
            except tk.TclError:
                self.big = None

    def big_log(self):
        """실행 출력만 따로 큰 창으로 (같은 모니터에서 최대화, 출력이 실시간으로 이어짐)."""
        if self.big is not None:
            try:
                self.big_win.deiconify()
                self.big_win.lift()
                return
            except tk.TclError:
                self.big = None
        w = tk.Toplevel(self.root)
        w.title("실행 출력 - 패턴 알림 제어판")
        bar = ttk.Frame(w, padding=(6, 4))
        bar.pack(fill=tk.X)
        ttk.Label(bar, text="실행 출력 (실시간)", font=(self.font[0], 11, "bold")).pack(side=tk.LEFT)
        ttk.Button(bar, text="닫기", command=w.destroy).pack(side=tk.RIGHT)
        ttk.Button(bar, text="지우기", command=self.clear_out).pack(side=tk.RIGHT, padx=4)
        ttk.Button(bar, text="■ 작업 중지 (시험 등)", command=self.stop_job).pack(side=tk.RIGHT, padx=4)
        ttk.Button(bar, text="■ 알림 중지 (F6)", style="Big.TButton", command=self.stop_alert).pack(side=tk.RIGHT, padx=10)
        ttk.Checkbutton(bar, text="자세히 (F8)", variable=self.detail, command=self.rerender).pack(side=tk.RIGHT, padx=8)
        t = self._text(w)
        t.configure(font=(self.mono[0], self.mono[1] + 2))
        self._render(t)
        self.big, self.big_win = t, w
        self._bind_keys(w)
        # 제어판이 있는 모니터에서 최대화
        w.geometry(f"900x600+{self.root.winfo_rootx() + 20}+{self.root.winfo_rooty() + 20}")
        w.update_idletasks()
        try:
            w.state("zoomed")
        except tk.TclError:
            w.attributes("-zoomed", True)

        def closed(_e=None):
            self.big = None
        w.bind("<Destroy>", lambda e: closed() if e.widget is w else None)

    # ---------------------------------------------------------- 작업 실행
    def run_job(self, title: str, script: str, args: list[str] | None = None, confirm_busy: bool = False,
                then=None):
        """스크립트를 창 없이 실행하고 출력을 아래 칸에 보여 준다 (한 번에 하나). then(종료코드) 는 끝난 뒤."""
        if self.job and self.job.poll() is None:
            messagebox.showwarning("작업 중", f"'{self.job_name}' 이(가) 아직 실행 중입니다.\n끝나거나 [작업 중지] 뒤에 다시 누르세요.")
            return
        if confirm_busy and self.status.get("alert") and self._market_busy():
            if not messagebox.askyesno("알림 실행 중", "장중에 알림 프로그램이 돌고 있습니다.\n"
                                       "시험이 같은 영웅문 차트를 움직여 알림 캡처와 겹칠 수 있습니다.\n그래도 할까요?"):
                return
        args = args or []
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
        cmd = [PY, "-u", str(BASE / script), *args]
        self.text_out.insert(tk.END, "\n")
        self.out(f"===== {title}  ({dt.datetime.now():%H:%M:%S})  python {script} {' '.join(args)}\n", "head")
        try:
            self.job = subprocess.Popen(cmd, cwd=str(BASE), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                        stdin=subprocess.DEVNULL, env=env, creationflags=NO_WINDOW)
        except Exception as e:
            self.out(f"실행 실패: {e}\n", "err")
            self.job = None
            return
        self.job_name, self.job_started, self.job_then = title, time.time(), then
        self.job_label.configure(text=f"실행 중: {title}")
        self.stop_btn.configure(state=tk.NORMAL)
        threading.Thread(target=self._reader, args=(self.job,), daemon=True).start()
        return True

    def _reader(self, p: subprocess.Popen):
        for raw in iter(p.stdout.readline, b""):
            self.q.put(("out", raw.decode("utf-8", errors="replace").replace("\r\n", "\n")))
        rc = p.wait()
        self.q.put(("end", rc))

    def stop_job(self):
        if self.job and self.job.poll() is None:
            self.out(f"\n[중지] {self.job_name}\n", "warn")
            kill_tree(self.job.pid)

    def console(self, bat: str, *args: str):
        """입력이 필요한 도구는 따로 검은 창(bat)으로 (번호 고르기, 카운트다운 등)."""
        if not WIN:
            self.out(f"(Windows 에서만) {bat}\n", "warn")
            return
        subprocess.Popen(["cmd", "/c", str(BASE / bat), *args], cwd=str(BASE), creationflags=NEW_CONSOLE)
        self.out(f"새 창에서 실행: {bat} {' '.join(args)}\n", "dim")

    def pump(self):
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == "out":
                    self.out(val)
                elif kind == "end":
                    took = time.time() - self.job_started
                    self.out(f"===== 끝: {self.job_name} (종료 코드 {val}, {took:.0f}초)\n",
                             "head" if val == 0 else "err")
                    self.job_label.configure(text=f"실행 출력 (마지막: {self.job_name})")
                    self.stop_btn.configure(state=tk.DISABLED)
                    self.refresh_status(force=True)
                    then, self.job_then = self.job_then, None
                    if then:
                        then(val)
                elif kind == "status":
                    self.show_status(val)
                elif kind == "msg":
                    self.out(val[0], val[1])
                elif kind == "alerts":
                    self._fill_alerts(val)
                elif kind == "call":
                    val()
                elif kind == "hotkey":
                    self.on_hotkey(val)
        except queue.Empty:
            pass
        self.root.after(100, self.pump)

    def bg(self, fn, done_msg: str | None = None):
        """오래 걸리는 짧은 명령(schtasks 등)을 화면이 멈추지 않게."""
        def work():
            try:
                r = fn()
                if r:
                    self.q.put(("msg", (str(r) + "\n", None)))
                elif done_msg:
                    self.q.put(("msg", (done_msg + "\n", None)))
            except Exception as e:
                self.q.put(("msg", (f"오류: {e}\n", "err")))
            self.refresh_status(force=True)
        threading.Thread(target=work, daemon=True).start()

    def _market_busy(self) -> bool:
        try:
            cfg = load_cfg()
        except Exception:
            cfg = {}
        now = dt.datetime.now()
        hm = now.strftime("%H:%M")
        return market_days.is_open(now.date(), cfg) and str(cfg.get("market_open", "09:00")) <= hm <= str(cfg.get("market_close", "15:30"))

    # ---------------------------------------------------------- 탭: 운영
    def _tab_run(self):
        f = ttk.Frame(self.nb, padding=10)
        self.nb.add(f, text="  운영  ")
        g = ttk.LabelFrame(f, text="알림 프로그램 (alert.py)", padding=10)
        g.pack(fill=tk.X)
        ttk.Button(g, text="▶ 알림 시작 (F5)", style="Big.TButton", command=self.morning_check).pack(side=tk.LEFT, padx=4)
        ttk.Button(g, text="■ 알림 중지 (F6)", style="Big.TButton", command=self.stop_alert).pack(side=tk.LEFT, padx=4)
        ttk.Button(g, text="↻ 재시작", command=self.restart_alert).pack(side=tk.LEFT, padx=4)
        ttk.Button(g, text="알림 로그 보기", command=lambda: self.open_log("alert.log")).pack(side=tk.LEFT, padx=16)
        ttk.Label(g, text="시작 = 영웅문 자동 로그인 → 알림. 창 없이 따로 돌아 제어판을 닫아도 계속 돕니다.\n"
                          "단축키: 제어판에서 F5 시작 / F6 중지 / F7 로그 크게 보기 / F8 로그 간단히·자세히,\n"
                          "어디서나 Ctrl+Alt+F5 시작 / Ctrl+Alt+F6 중지", foreground="#555").pack(side=tk.LEFT, padx=10)

        g2 = ttk.LabelFrame(f, text="영웅문", padding=10)
        g2.pack(fill=tk.X, pady=8)
        ttk.Button(g2, text="영웅문 실행·로그인", command=lambda: self.run_job("영웅문 로그인", "autostart.py", ["login"])
                   ).pack(side=tk.LEFT, padx=4)
        ttk.Button(g2, text="영웅문 로그인 → 알림 시작", command=self.morning_check).pack(side=tk.LEFT, padx=4)
        ttk.Button(g2, text="열린 창 목록", command=lambda: self.run_job("창 목록", "autostart.py", ["windows"])
                   ).pack(side=tk.LEFT, padx=4)

        g3 = ttk.LabelFrame(f, text="오늘 보낸 알림", padding=10)
        g3.pack(fill=tk.BOTH, expand=True)
        bar = ttk.Frame(g3)
        bar.pack(fill=tk.X)
        ttk.Button(bar, text="새로고침", command=self.load_alerts).pack(side=tk.LEFT)
        ttk.Button(bar, text="알림 DB (오늘)", command=lambda: self.run_job("알림 DB", "alert_db.py")).pack(side=tk.LEFT, padx=4)
        ttk.Button(bar, text="알림 DB → CSV", command=lambda: self.run_job("알림 DB CSV", "alert_db.py", ["--csv"])
                   ).pack(side=tk.LEFT, padx=4)
        ttk.Button(bar, text="알림 뒤 성적", command=lambda: self.run_job("알림 뒤 성적", "alert_results.py")
                   ).pack(side=tk.LEFT, padx=4)
        ttk.Button(bar, text="탈락 종목과 비교", command=lambda: self.run_job("탈락 종목과 비교", "missed_results.py")
                   ).pack(side=tk.LEFT, padx=4)
        ttk.Button(bar, text="시험 알림 DB (오늘)", command=lambda: self.run_job("시험 알림 DB", "alert_db.py", ["--test"])
                   ).pack(side=tk.LEFT, padx=4)
        ttk.Button(bar, text="오늘 캡처 폴더", command=self.open_today).pack(side=tk.LEFT, padx=4)
        self.alerts_list = tk.Listbox(g3, height=6, font=self.mono)
        self.alerts_list.pack(fill=tk.BOTH, expand=True, pady=(6, 0))
        self.root.after(1500, self.load_alerts)

    def start_alert(self):
        if self.status.get("alert") or read_pid("alert.pid"):
            self.out("알림은 이미 실행 중입니다.\n", "warn")
            return
        root = root_dir()
        root.mkdir(parents=True, exist_ok=True)
        if not WIN:
            self.out("(Windows 에서만 실행)\n", "warn")
            return
        con = open(root / "alert_console.log", "a", encoding="utf-8")
        con.write(f"\n===== {dt.datetime.now():%Y-%m-%d %H:%M:%S} 제어판에서 시작\n")
        con.flush()
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
        subprocess.Popen([PY, "-u", str(BASE / "alert.py")], cwd=str(BASE), stdout=con, stderr=subprocess.STDOUT,
                         stdin=subprocess.DEVNULL, env=env, creationflags=NO_WINDOW | NEW_GROUP)
        con.close()
        try:
            self.alert_pos = (root / "alert.log").stat().st_size      # 이번 실행부터의 줄만 이어 붙임
        except OSError:
            self.alert_pos = 0
        self.alert_follow_until = time.time() + 60
        self.out("알림 시작 → 제어판은 작은 진행 창으로 바뀝니다 (최근 진행 상황이 위에).\n", "star")
        self.mini_mode()
        self.root.after(3000, lambda: self.refresh_status(force=True))

    def stop_alert(self, quiet: bool = False, confirm: bool = True) -> bool:
        pid = read_pid("alert.pid")
        if not pid:
            if not quiet:
                self.out("알림이 실행 중이 아닙니다.\n", "warn")
            return False
        if not quiet and confirm and not messagebox.askyesno("알림 중지", f"알림 프로그램(PID {pid})을 중지할까요?"):
            return False
        kill_tree(pid)
        (root_dir() / "alert.pid").unlink(missing_ok=True)
        self.out(f"알림 중지 (PID {pid})\n", "warn")
        self.refresh_status(force=True)
        return True

    def restart_alert(self):
        self.stop_alert(quiet=True)
        self.root.after(2000, self.start_alert)

    def morning_check(self):
        """영웅문 자동 로그인(이미 로그인돼 있으면 건너뜀) → 끝나면 알림 시작. PC 로그인 때 자동 시작과 같은 흐름."""
        if read_pid("alert.pid"):
            self.out("알림이 이미 실행 중이라 로그인 점검만 합니다.\n", "dim")
            self.run_job("영웅문 로그인", "autostart.py", ["login"])
            return
        def after(rc):
            if rc == 0:
                self.start_alert()
            else:
                self.out("로그인 실패라 알림은 시작하지 않았습니다 (autostart.log 확인).\n", "err")
        self.run_job("영웅문 로그인", "autostart.py", ["login"], then=after)

    def load_alerts(self):
        def work():
            try:
                p = root_dir() / "alerts" / "sent.json"
                data = {}
                if p.exists():
                    data = json.loads(p.read_text(encoding="utf-8")).get(dt.date.today().isoformat()) or {}
                rows = []
                for code, ents in data.items():
                    if code == "_notes":
                        continue
                    for e in ents if isinstance(ents, list) else [ents]:
                        rows.append(f"{str(e.get('sent_at', ''))[11:16]}  {code} {e.get('name', '')}  "
                                    f"패턴 {e.get('pattern', '')}  {e.get('bar_no', '')}봉째  "
                                    f"{e.get('price', '')} {e.get('pct', '')}")
                self.q.put(("alerts", sorted(rows) or ["(오늘 보낸 알림 없음)"]))
            except Exception as e:
                self.q.put(("alerts", [f"읽기 실패: {e}"]))
        threading.Thread(target=work, daemon=True).start()

    def _fill_alerts(self, rows):
        self.alerts_list.delete(0, tk.END)
        for r in rows:
            self.alerts_list.insert(tk.END, r)

    def open_today(self):
        p = root_dir() / dt.date.today().isoformat()
        self.open_path(p if p.exists() else root_dir())

    def open_path(self, p: Path):
        try:
            if WIN:
                os.startfile(str(p))
            else:
                self.out(f"열기: {p}\n", "dim")
        except Exception as e:
            self.out(f"열기 실패 {p}: {e}\n", "err")

    # ---------------------------------------------------------- 탭: 시험
    def _tab_test(self):
        f = ttk.Frame(self.nb, padding=10)
        self.nb.add(f, text="  시험  ")
        o = ttk.LabelFrame(f, text="시험 옵션", padding=10)
        o.pack(fill=tk.X)
        self.t_max = tk.StringVar(value="0")
        self.t_nosend = tk.BooleanVar(value=False)
        self.t_source = tk.StringVar(value=TEST_SRC_CFG)
        self.t_codes = tk.StringVar()
        self.t_bar = tk.StringVar()
        self.t_at = tk.StringVar()
        r = 0
        ttk.Label(o, text="최대 종목 수 (0=전부)").grid(row=r, column=0, sticky="w")
        ttk.Spinbox(o, from_=0, to=200, textvariable=self.t_max, width=6).grid(row=r, column=1, sticky="w", padx=6)
        ttk.Checkbutton(o, text="알림 안 보냄 (판정만)", variable=self.t_nosend).grid(row=r, column=2, sticky="w", padx=12)
        ttk.Label(o, text="종목 출처").grid(row=r, column=3, sticky="e")
        ttk.Combobox(o, textvariable=self.t_source,
                     values=[TEST_SRC_CFG] + SRC_CHOICES,
                     width=17, state="readonly").grid(row=r, column=4, sticky="w", padx=6)
        r += 1
        ttk.Label(o, text="종목코드 (쉼표, 비우면 출처대로)").grid(row=r, column=0, sticky="w", pady=4)
        ttk.Entry(o, textvariable=self.t_codes, width=28).grid(row=r, column=1, columnspan=2, sticky="w", padx=6)
        ttk.Label(o, text="기준 봉 HHMM (비우면 자동)").grid(row=r, column=3, sticky="e")
        ttk.Entry(o, textvariable=self.t_bar, width=8).grid(row=r, column=4, sticky="w", padx=6)
        r += 1
        ttk.Label(o, text="시작 시각 HH:MM (전체 시험만, 비우면 바로)").grid(row=r, column=0, sticky="w")
        ttk.Entry(o, textvariable=self.t_at, width=8).grid(row=r, column=1, sticky="w", padx=6)
        self.t_dbday = tk.StringVar()
        ttk.Label(o, text="종목 DB 날짜 (출처 db, 비우면 오늘)").grid(row=r, column=3, sticky="e")
        ttk.Entry(o, textvariable=self.t_dbday, width=11).grid(row=r, column=4, sticky="w", padx=6)
        r += 1
        ttk.Label(o, text="보낸 [시험] 알림은 운영 알림 DB 와 따로 시험 알림 DB(captures/alerts_test.db)에 기록합니다.",
                  foreground="#555").grid(row=r, column=0, columnspan=5, sticky="w", pady=(4, 0))

        b = ttk.LabelFrame(f, text="영웅문으로 시험 (관리자 권한 필요)", padding=10)
        b.pack(fill=tk.X, pady=8)
        ttk.Button(b, text="▶ 전체 흐름 시험", style="Big.TButton", command=lambda: self.test_full(False)).grid(row=0, column=0, padx=4, sticky="we")
        ttk.Label(b, text="로그인 → 조건검색·차트 창 열기 → 모니터 점검 → 판정·[시험] 알림 (full_test)").grid(row=0, column=1, sticky="w")
        ttk.Button(b, text="창·모니터 점검만", command=lambda: self.test_full(True)).grid(row=1, column=0, padx=4, pady=3, sticky="we")
        ttk.Label(b, text="1~4단계만, 캡처·판정 없이 (full_test --check)").grid(row=1, column=1, sticky="w")
        ttk.Button(b, text="한 바퀴 시험", command=self.test_round).grid(row=2, column=0, padx=4, sticky="we")
        ttk.Label(b, text="창은 열려 있다고 보고 종목마다 캡처 → 판정 → [시험] 알림 (test_run, 판정기록.txt)").grid(row=2, column=1, sticky="w")
        ttk.Button(b, text="조건검색만 읽기", command=lambda: self.run_job("조건검색 읽기", "condition_list.py", confirm_busy=True) and self.mini_mode("job")
                   ).grid(row=3, column=0, padx=4, pady=3, sticky="we")
        ttk.Label(b, text="[0150] 조건식 검색 결과 종목 목록만 (condition_test)").grid(row=3, column=1, sticky="w")

        c = ttk.LabelFrame(f, text="알림 채널·그림 판정 (영웅문 필요 없음)", padding=10)
        c.pack(fill=tk.X)
        ttk.Button(c, text="Slack 시험", command=lambda: self.run_job("Slack 시험", "slack_notify.py")).pack(side=tk.LEFT, padx=4)
        ttk.Button(c, text="디스코드 시험", command=lambda: self.run_job("디스코드 시험", "discord_notify.py")).pack(side=tk.LEFT, padx=4)
        ttk.Button(c, text="카카오 시험", command=lambda: self.run_job("카카오 시험", "kakao_notify.py", ["test"])).pack(side=tk.LEFT, padx=4)
        ttk.Separator(c, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=10)
        self.j_send = tk.BooleanVar(value=False)
        ttk.Button(c, text="차트 그림 판정…", command=self.judge_files).pack(side=tk.LEFT, padx=4)
        ttk.Checkbutton(c, text="패턴이면 [시뮬] 알림 보내기", variable=self.j_send).pack(side=tk.LEFT, padx=4)

    def _test_args(self, full: bool) -> list[str] | None:
        a: list[str] = []
        try:
            n = int(self.t_max.get() or 0)
        except ValueError:
            messagebox.showerror("옵션", "최대 종목 수는 숫자로")
            return None
        if n:
            a += ["--max", str(n)]
        if self.t_nosend.get():
            a.append("--no-send")
        src = self.t_source.get()
        if src != TEST_SRC_CFG:                 # '설정대로' 면 config 의 test_stock_source (비면 stock_source)
            a += ["--source", src]
        else:
            try:
                import stock_db
                src = stock_db.test_source(load_cfg())
            except Exception:
                src = ""
        dbday = self.t_dbday.get().strip()
        if dbday and "db" in src.split(","):
            try:
                import stock_db
                a += ["--db-day", stock_db.norm_day(dbday)]
            except ValueError as e:
                messagebox.showerror("옵션", str(e))
                return None
        codes = re.sub(r"\s+", "", self.t_codes.get())
        if codes:
            a += ["--codes", codes]
        bar = self.t_bar.get().strip()
        if bar:
            if not re.fullmatch(r"\d{4}", bar):
                messagebox.showerror("옵션", "기준 봉은 HHMM 네 자리 (예 1530)")
                return None
            a += ["--bar", bar]
        at = self.t_at.get().strip()
        if full and at:
            if not re.fullmatch(r"\d{1,2}:\d{2}", at):
                messagebox.showerror("옵션", "시작 시각은 HH:MM (예 16:30)")
                return None
            a += ["--at", at]
        return a

    def test_full(self, check: bool):
        a = self._test_args(True)
        if a is None:
            return
        if check:
            a = ["--check"] + [x for x in a if x == "--no-send"]
        if self.run_job("창·모니터 점검" if check else "전체 흐름 시험", "full_test.py", a, confirm_busy=True):
            self.mini_mode("job")

    def test_round(self):
        a = self._test_args(False)
        if a is not None and self.run_job("한 바퀴 시험", "test_run.py", a, confirm_busy=True):
            self.mini_mode("job")

    def pick_and_run(self, title: str, script: str):
        files = filedialog.askopenfilenames(title=title + ": 차트 그림 고르기", initialdir=str(root_dir()),
                                            filetypes=[("그림", "*.png *.jpg *.jpeg *.bmp"), ("모든 파일", "*.*")])
        if files:
            self.run_job(title, script, list(files))

    def judge_files(self):
        files = filedialog.askopenfilenames(title="판정할 차트 그림", initialdir=str(root_dir()),
                                            filetypes=[("그림", "*.png *.jpg *.jpeg *.bmp"), ("모든 파일", "*.*")])
        if files:
            self.run_job("그림 판정", "quick_judge.py", list(files) + (["--send"] if self.j_send.get() else []))

    # ---------------------------------------------------------- 탭: 종목 DB
    def _tab_stocks(self):
        import stock_db
        f = ttk.Frame(self.nb, padding=10)
        self.nb.add(f, text="  종목 DB  ")
        top = ttk.Frame(f)
        top.pack(fill=tk.X)
        ttk.Label(top, text="날짜").pack(side=tk.LEFT)
        self.s_day = tk.StringVar(value=dt.date.today().isoformat())
        e = ttk.Entry(top, textvariable=self.s_day, width=11)
        e.pack(side=tk.LEFT, padx=4)
        e.bind("<Return>", lambda _e: self.stocks_load())
        ttk.Button(top, text="◀", width=3, command=lambda: self.stocks_shift(-1)).pack(side=tk.LEFT)
        ttk.Button(top, text="▶", width=3, command=lambda: self.stocks_shift(1)).pack(side=tk.LEFT)
        ttk.Button(top, text="오늘", command=lambda: self.stocks_goto(dt.date.today())).pack(side=tk.LEFT, padx=4)
        ttk.Button(top, text="다음 평일", command=lambda: self.stocks_goto(stock_db.next_weekday(dt.date.today()))
                   ).pack(side=tk.LEFT)
        ttk.Button(top, text="보기", command=self.stocks_load).pack(side=tk.LEFT, padx=8)
        self.s_src = ttk.Label(top, text="", foreground="#555")
        self.s_src.pack(side=tk.LEFT, padx=12)

        body = ttk.Frame(f)
        body.pack(fill=tk.BOTH, expand=True, pady=6)
        # 왼쪽: 등록된 날짜
        lf = ttk.LabelFrame(body, text="등록된 날짜", padding=4)
        lf.pack(side=tk.LEFT, fill=tk.Y)
        self.s_days = tk.Listbox(lf, width=18, font=self.mono, exportselection=False)
        self.s_days.pack(fill=tk.Y, expand=True)
        self.s_days.bind("<<ListboxSelect>>", self._stocks_pick_day)
        # 가운데: 그 날짜 등록 종목 (위) + 관심종목 (아래)
        mid = ttk.Frame(body)
        mid.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=6)
        mf = self.s_mf = ttk.LabelFrame(mid, text="이 날짜의 판정 종목 (출처 db)", padding=4)
        mf.pack(fill=tk.BOTH, expand=True)
        cols = ("code", "name", "how", "pct")
        self.s_tree = ttk.Treeview(mf, columns=cols, show="headings", height=4, selectmode="extended")
        for c, t, w in zip(cols, ("코드", "종목명", "등록", "등락률"), (70, 140, 110, 70)):
            self.s_tree.heading(c, text=t)
            self.s_tree.column(c, width=w, anchor="w" if c in ("name", "how") else "center")
        self.s_tree.pack(fill=tk.BOTH, expand=True)
        mb = ttk.Frame(mf)
        mb.pack(fill=tk.X, pady=(4, 0))
        ttk.Button(mb, text="선택 지우기", command=self.stocks_remove).pack(side=tk.LEFT)
        ttk.Button(mb, text="이 날짜 전부 지우기", command=lambda: self.stocks_remove(all_=True)).pack(side=tk.LEFT, padx=4)
        ttk.Button(mb, text="선택 → 관심종목", command=self.fixed_from_selection).pack(side=tk.LEFT, padx=4)
        ttk.Button(mb, text="전부 → 관심종목", command=lambda: self.fixed_from_selection(all_=True)).pack(side=tk.LEFT)
        ttk.Label(mb, text="복사해 올 날짜").pack(side=tk.LEFT, padx=(12, 2))
        self.s_copy = tk.StringVar()
        ttk.Entry(mb, textvariable=self.s_copy, width=11).pack(side=tk.LEFT)
        ttk.Button(mb, text="→ 이 날짜로 복사", command=self.stocks_copy).pack(side=tk.LEFT, padx=4)
        ff = self.s_ff = ttk.LabelFrame(mid, text="관심종목 (날짜와 관계없이 매일, 출처 fixed)", padding=4)
        ff.pack(fill=tk.X, pady=(6, 0))
        self.f_tree = ttk.Treeview(ff, columns=("code", "name"), show="headings", height=3, selectmode="extended")
        for c, t, w in (("code", "코드", 70), ("name", "종목명", 160)):
            self.f_tree.heading(c, text=t)
            self.f_tree.column(c, width=w, anchor="w" if c == "name" else "center")
        self.f_tree.pack(fill=tk.X)
        fb = ttk.Frame(ff)
        fb.pack(fill=tk.X, pady=(4, 0))
        self.f_codes = tk.StringVar()
        ttk.Entry(fb, textvariable=self.f_codes, width=24).pack(side=tk.LEFT)
        ttk.Button(fb, text="관심종목 추가", command=self.fixed_add).pack(side=tk.LEFT, padx=4)
        ttk.Button(fb, text="선택 지우기", command=self.fixed_remove).pack(side=tk.LEFT)
        ttk.Button(fb, text="MD 파일로 저장…", command=self.fixed_save_md).pack(side=tk.LEFT, padx=(12, 4))
        ttk.Button(fb, text="알림으로 보내기", command=self.fixed_send).pack(side=tk.LEFT)
        # 오른쪽: 등록하기
        rf = ttk.Frame(body)
        rf.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        g1 = self.s_g1 = ttk.LabelFrame(rf, text=self.G1_TITLE, padding=6)
        g1.pack(fill=tk.BOTH, expand=True)
        r1 = ttk.Frame(g1)
        r1.pack(fill=tk.X)
        ttk.Label(r1, text="조회 날짜").pack(side=tk.LEFT)
        self.s_qday = tk.StringVar(value=dt.date.today().isoformat())
        ttk.Entry(r1, textvariable=self.s_qday, width=11).pack(side=tk.LEFT, padx=4)
        ttk.Button(r1, text="오늘", width=5,
                   command=lambda: self.s_qday.set(dt.date.today().isoformat())).pack(side=tk.LEFT)
        ttk.Button(r1, text="어제", width=5,
                   command=lambda: self.s_qday.set(stock_db.prev_weekday(dt.date.today()).isoformat())
                   ).pack(side=tk.LEFT, padx=(2, 10))
        ttk.Label(r1, text="기준 %").pack(side=tk.LEFT)
        self.s_pct = tk.StringVar(value="15")
        ttk.Entry(r1, textvariable=self.s_pct, width=5).pack(side=tk.LEFT, padx=4)
        ttk.Label(r1, text="이상").pack(side=tk.LEFT)
        r1b = ttk.Frame(g1)
        r1b.pack(fill=tk.X, pady=(4, 0))
        ttk.Button(r1b, text="급등 조회 (그날)", command=self.stocks_surge).pack(side=tk.LEFT)
        ttk.Button(r1b, text="눌림목 조회 (그날까지 최근 10거래일)", command=self.stocks_pullback).pack(side=tk.LEFT, padx=4)
        ttk.Button(r1b, text="KRX 계정", command=lambda: self.console("krx_login.bat")).pack(side=tk.LEFT, padx=4)
        self.s_res = ttk.Treeview(g1, columns=("code", "name", "pct", "price", "note"), show="headings", height=5,
                                  selectmode="extended")
        for c, t, w in (("code", "코드", 60), ("name", "종목명", 100), ("pct", "등락률", 60), ("price", "현재가", 68),
                        ("note", "급등일·눌림·거래량·OBV", 380)):
            self.s_res.heading(c, text=t)
            self.s_res.column(c, width=w, anchor="w" if c in ("name", "note") else "e" if c == "price" else "center")
        self.s_res.pack(fill=tk.BOTH, expand=True, pady=4)
        r2 = ttk.Frame(g1)
        r2.pack(fill=tk.X)
        ttk.Button(r2, text="선택 등록", command=lambda: self.stocks_add_surge(False)).pack(side=tk.LEFT)
        ttk.Button(r2, text="전부 등록", command=lambda: self.stocks_add_surge(True)).pack(side=tk.LEFT, padx=4)
        ttk.Button(r2, text="전부 → 관심종목", command=self.fixed_from_found).pack(side=tk.LEFT, padx=4)
        ttk.Label(r2, text="→ 맨 위 '날짜'(판정할 날)에 등록. 예: 조회 날짜 [어제] + 맨 위 [오늘]",
                  foreground="#555").pack(side=tk.LEFT, padx=6)
        g2 = ttk.LabelFrame(rf, text="종목 직접 등록", padding=6)
        g2.pack(fill=tk.X, pady=(6, 0))
        self.s_codes = tk.StringVar()
        ttk.Entry(g2, textvariable=self.s_codes, width=34).pack(side=tk.LEFT)
        ttk.Button(g2, text="등록", command=self.stocks_add_manual).pack(side=tk.LEFT, padx=4)
        ttk.Label(g2, text="006920 065440:이루온  (쉼표·띄어쓰기)", foreground="#555").pack(side=tk.LEFT, padx=4)
        self.s_found: list[dict] = []
        self.root.after(400, self.stocks_load)

    def _sdb(self):
        import stock_db
        return stock_db, stock_db.StockDB.from_config(load_cfg())

    def _sday(self) -> str | None:
        import stock_db
        try:
            d = stock_db.norm_day(self.s_day.get())
        except ValueError as e:
            messagebox.showerror("날짜", str(e))
            return None
        self.s_day.set(d)
        return d

    def stocks_goto(self, d: dt.date):
        self.s_day.set(d.isoformat())
        self.stocks_load()

    def stocks_shift(self, n: int):
        d = self._sday()
        if d:
            self.stocks_goto(dt.date.fromisoformat(d) + dt.timedelta(days=n))

    def _stocks_pick_day(self, _e=None):
        sel = self.s_days.curselection()
        if sel:
            self.s_day.set(self.s_days.get(sel[0]).split()[0])
            self.stocks_load()

    def stocks_load(self):
        d = self._sday()
        if not d:
            return
        try:
            sdb, db = self._sdb()
            cfg = load_cfg()
            rows, days = db.rows(d), db.days()
        except Exception as e:
            self.out(f"종목 DB 읽기 실패: {e}\n", "err")
            return
        self.s_tree.delete(*self.s_tree.get_children())
        for r in rows:
            how = {"surge": f"급등 {r['ref_day'] or ''}", "manual": "직접", "copy": f"복사 {r['ref_day'] or ''}",
                   "pullback": f"눌림 {r['ref_day'] or ''}"
                   }.get(r["how"], r["how"] or "")
            self.s_tree.insert("", tk.END, iid=r["code"], values=(r["code"], r["name"] or "", how,
                               "" if r["pct"] is None else f"{r['pct']:+.1f}%"))
        self.s_days.delete(0, tk.END)
        for day, n in days:
            self.s_days.insert(tk.END, f"{day}  {n:>3}")
            if day == d:
                self.s_days.selection_set(tk.END)
        if not getattr(self, "_s_pct_set", False):
            self._s_pct_set = True
            self.s_pct.set(show_val((cfg.get("stock_db") or {}).get("surge_pct") or 15))
        fixed = db.fixed_rows()
        self.f_tree.delete(*self.f_tree.get_children())
        for r in fixed:
            self.f_tree.insert("", tk.END, iid=r["code"], values=(r["code"], r["name"] or ""))
        self.s_mf.configure(text=f"이 날짜의 판정 종목 (출처 db) — {len(rows)}건")
        self.s_ff.configure(text=f"관심종목 (날짜와 관계없이 매일, 출처 fixed) — {len(fixed)}건")
        run_s, test_s = str(cfg.get("stock_source", "condition")), sdb.test_source(cfg)
        use = bool((sdb.source_set(run_s) | sdb.source_set(test_s)) & {"db", "fixed", "star"})
        self.s_src.configure(text=f"{d}: {len(rows)}종목, 관심종목 {len(fixed)}개.  종목 출처: 운영 = {run_s}, 시험 = {test_s}"
                             + ("" if use else "  (쓰려면 설정 탭에서 운영/시험 종목 출처에 db 또는 fixed(관심종목) 를)"),
                             foreground="#555" if use else "#b35900")

    def stocks_surge(self):
        try:
            pct = float(self.s_pct.get())
        except ValueError:
            messagebox.showerror("급등 조회", "기준 %는 숫자로")
            return
        try:
            qday = stock_db_norm(self.s_qday.get())
        except ValueError as e:
            messagebox.showerror("급등 조회", str(e))
            return
        self.s_qday.set(qday)
        self.s_res.delete(*self.s_res.get_children())
        self.s_found, self.s_found_day = [], qday
        self.out(f"{qday} {pct:g}% 이상 급등 종목 조회 중…\n", "dim")

        def work():
            try:
                sdb, _ = self._sdb()
                lst, src = sdb.find_surge(qday, load_cfg(), pct)
                self.q.put(("call", lambda: self._show_surge(lst, pct, qday, src)))
            except Exception as e:
                self.q.put(("msg", (f"급등 조회 실패: {e}\n", "err")))
        threading.Thread(target=work, daemon=True).start()

    def stocks_pullback(self):
        import stock_db
        try:
            cfg = load_cfg()
            p = stock_db.pb_cfg(cfg)
            qday = stock_db_norm(self.s_qday.get())
        except ValueError as e:
            messagebox.showerror("눌림목 조회", str(e))
            return
        try:
            pct = float(self.s_pct.get())
        except ValueError:
            pct = p["surge_pct"]
        self.s_res.delete(*self.s_res.get_children())
        self.s_found, self.s_found_day = [], ""
        self.out(f"눌림목 조회 중 ({qday} 기준 최근 {p['days']}거래일, {pct:g}% 이상 급등 뒤 고가 대비 "
                 f"{p['drop_min']:g}~{p['drop_max']:g}% 하락, 급등 전 종가 위, 급등 뒤 {p['min_days_after']}~"
                 f"{p['max_days_after'] or p['days']}거래일"
                 + (f", 급등일 거래량 {p['vol_mult']:g}배↑" if p["vol_mult"] > 0 else "")
                 + (f", 조정 거래량 {p['vol_dry'] * 100:g}%↓" if p["vol_dry"] > 0 else "")
                 + (f", OBV 유지 {p['obv_keep'] * 100:g}%↑" if p["obv_keep"] > 0 else "")
                 + (", OBV 기울기 0↑" if p["obv_slope"] else "")
                 + f"). KRX 에서 {p['days']}일치 받는 중…\n", "dim")

        def work():
            try:
                lst = stock_db.find_pullback(cfg, qday, surge_pct=pct)
                self.q.put(("call", lambda: self._show_surge(lst, pct, "", "krx 눌림목")))
            except Exception as e:
                self.q.put(("msg", (f"눌림목 조회 실패: {e}\n", "err")))
        threading.Thread(target=work, daemon=True).start()

    def _show_surge(self, lst: list[dict], pct: float, qday: str = "", src: str = ""):
        import stock_db
        self.s_found, self.s_found_day = lst, qday
        self.s_res.delete(*self.s_res.get_children())
        self.s_g1.configure(text=f"{self.G1_TITLE} — 조회 {len(lst)}건")
        for x in lst:
            note = (f"{x['surge_day'][5:]} 뒤 {x['after']}일, 고가 -{x['drop']:.1f}%, {stock_db.vol_text(x)}"
                    if "drop" in x else qday)
            price = f"{x['close']:,}" if x.get("close") else ""
            self.s_res.insert("", tk.END, iid=x["code"], values=(x["code"], x["name"], f"{x['pct']:+.2f}%", price, note))
        extra = ", ".join(stock_db.LAST_FILTER)
        self.out(f"{qday or '최근'} {pct:g}% 이상 급등 {len(lst)}종목 (출처 {src}, 스팩·ETF·우선주 뺌"
                 + (f", {extra}" if extra else "") + "). "
                 "골라서 [선택 등록] 또는 [전부 등록]\n", "star")

    def stocks_add_surge(self, all_: bool):
        d = self._sday()
        if not d:
            return
        sel = set(self.s_res.selection())
        items = [x for x in self.s_found if all_ or x["code"] in sel]
        if not items:
            messagebox.showinfo("등록", "먼저 [조회] 하고 종목을 고르세요." if not all_ else "조회된 종목이 없습니다.")
            return
        _, db = self._sdb()
        ref = getattr(self, "s_found_day", "") or dt.date.today().isoformat()
        how = "pullback" if items and "drop" in items[0] else "surge"
        n, o = db.add(d, items, how=how, ref_day=ref)
        self.out(f"{d} 판정 종목 등록 ({ref} 급등): 새로 {n}" + (f", 중복 {o}건은 등록 안 함" if o else "") + "\n", "star")
        self.stocks_load()

    def stocks_add_manual(self):
        d = self._sday()
        if not d:
            return
        toks = [t for t in re.split(r"[\s,]+", self.s_codes.get().strip()) if t]
        if not toks:
            return
        self.s_codes.set("")

        def work():           # 이름 찾기(네이버)가 느릴 수 있어 화면이 멈추지 않게
            try:
                sdb, db = self._sdb()
                items = sdb.fill_names([tuple(t.partition(":")[::2]) for t in toks], db)
                n, o = db.add(d, items, how="manual")
                self.q.put(("msg", (f"{d} 직접 등록: 새로 {n}" + (f", 중복 {o}건은 등록 안 함" if o else "") + "\n", "star")))
            except Exception as e:
                self.q.put(("msg", (f"등록 실패: {e}\n", "err")))
            self.q.put(("call", self.stocks_load))
        threading.Thread(target=work, daemon=True).start()

    def fixed_add(self):
        toks = [t for t in re.split(r"[\s,]+", self.f_codes.get().strip()) if t]
        if not toks:
            return
        self.f_codes.set("")

        def work():
            try:
                sdb, db = self._sdb()
                n, o = db.fixed_add(sdb.fill_names([tuple(t.partition(":")[::2]) for t in toks], db))
                self.q.put(("msg", (f"관심종목 추가: 새로 {n}" + (f", 중복 {o}건은 등록 안 함" if o else "") + "\n", "star")))
            except Exception as e:
                self.q.put(("msg", (f"관심종목 추가 실패: {e}\n", "err")))
            self.q.put(("call", self.stocks_load))
        threading.Thread(target=work, daemon=True).start()

    def fixed_from_selection(self, all_: bool = False):
        sel = list(self.s_tree.get_children() if all_ else self.s_tree.selection())
        if not sel:
            messagebox.showinfo("관심종목", "이 날짜에 판정 종목이 없습니다." if all_ else
                                "위 표에서 관심종목으로 둘 종목을 고르세요.")
            return
        self._fixed_add_items([(c, self.s_tree.set(c, "name")) for c in sel], "판정 종목")

    def fixed_from_found(self):
        if not getattr(self, "s_found", None):
            messagebox.showinfo("관심종목", "먼저 급등·눌림목 [조회] 를 하세요.")
            return
        self._fixed_add_items([(x["code"], x.get("name", "")) for x in self.s_found], "조회 종목")

    def _fixed_add_items(self, items: list[tuple[str, str]], what: str):
        """관심종목에 넣기. 이미 있는 코드(고정 표 PK)는 새로 넣지 않고 건수만 알림."""
        _, db = self._sdb()
        n, o = db.fixed_add(items)
        self.out(f"{what} {len(items)}건 → 관심종목: 새로 {n}" + (f", 중복 {o}건은 등록 안 함" if o else "") + "\n",
                 "star")
        self.stocks_load()

    def fixed_save_md(self):
        """관심종목을 Markdown 파일로 PC 에 저장 (저장할 곳을 고름)."""
        import stock_db as sdb
        try:
            cfg = load_cfg()
        except Exception:
            cfg = {}
        p = filedialog.asksaveasfilename(title="관심종목 MD 파일 저장", initialdir=str(root_dir(cfg)),
                                         initialfile=f"관심종목_{dt.date.today():%Y%m%d}.md", defaultextension=".md",
                                         filetypes=[("Markdown", "*.md"), ("모든 파일", "*.*")])
        if not p:
            return
        try:
            out = sdb.export_fixed_md(cfg, p)
        except Exception as e:
            self.out(f"관심종목 MD 저장 실패: {e}\n", "err")
            return
        self.out(f"관심종목 {len(self.f_tree.get_children())}개 → {out}\n", "star")
        if messagebox.askyesno("관심종목 MD 저장", f"저장했습니다.\n{out}\n\n폴더를 열까요?"):
            self.open_path(Path(out).parent)

    def fixed_send(self):
        n = len(self.f_tree.get_children())
        if not messagebox.askyesno("관심종목 보내기", f"관심종목 {n}개 목록을 알림 채널(설정 notify.channels)로 보낼까요?"):
            return
        self.run_job("관심종목 보내기", "stock_db.py", ["fixed", "send"])

    def fixed_remove(self):
        codes = list(self.f_tree.selection())
        if not codes:
            return
        _, db = self._sdb()
        n = db.fixed_remove(codes)
        self.out(f"관심종목 {n}개 지움\n", "warn")
        self.stocks_load()

    def stocks_remove(self, all_: bool = False):
        d = self._sday()
        if not d:
            return
        _, db = self._sdb()
        if all_:
            if not messagebox.askyesno("지우기", f"{d} 등록 종목을 전부 지울까요?"):
                return
            n = db.remove(d)
        else:
            codes = list(self.s_tree.selection())
            if not codes:
                return
            n = db.remove(d, codes)
        self.out(f"{d} {n}종목 지움\n", "warn")
        self.stocks_load()

    def stocks_copy(self):
        d = self._sday()
        if not d:
            return
        sdb, db = self._sdb()
        try:
            src = sdb.norm_day(self.s_copy.get())
        except ValueError as e:
            messagebox.showerror("복사", str(e))
            return
        n, o = db.copy(src, d)
        self.out(f"{src} → {d} 복사: 새로 {n}, 이미 있음 {o}\n", "star")
        self.stocks_load()

    # ---------------------------------------------------------- 탭: 설정
    def _tab_settings(self):
        f = ttk.Frame(self.nb, padding=10)
        self.nb.add(f, text="  설정  ")
        b = ttk.Frame(f)                 # 버튼 줄은 맨 아래 고정 (창이 낮아도 가려지지 않게 먼저 자리 잡음)
        b.pack(side=tk.BOTTOM, fill=tk.X, pady=(6, 0))
        g = ttk.LabelFrame(f, text="config.yaml 자주 바꾸는 값 (주석·다른 값은 그대로)", padding=(10, 4))
        g.pack(fill=tk.X)
        for i, (key, kind, desc, choices) in enumerate(SETTINGS):
            row, col = i % 7, (i // 7) * 3
            ttk.Label(g, text=desc).grid(row=row, column=col, sticky="w", pady=1)
            v = tk.StringVar()
            self.vars[key] = v
            if kind == "bool":
                w = ttk.Combobox(g, textvariable=v, values=["true", "false"], width=16, state="readonly")
            elif choices:
                w = ttk.Combobox(g, textvariable=v, values=choices, width=16,
                                 state="normal" if kind == "monitor" else "readonly")
            else:
                w = ttk.Entry(g, textvariable=v, width=24 if kind in ("str", "list") else 18)
            w.grid(row=row, column=col + 1, sticky="w", padx=(6, 24))
        g2 = ttk.LabelFrame(f, text="종목 DB 급등·눌림목 조회 기준 (빈 config 면 기본값 표시)", padding=(10, 4))
        g2.pack(fill=tk.X, pady=(6, 0))
        for i, (key, kind, desc, _d) in enumerate(PB_SETTINGS):
            row, col = i % 5, (i // 5) * 2
            ttk.Label(g2, text=desc).grid(row=row, column=col, sticky="w", pady=1)
            v = tk.StringVar()
            self.vars[key] = v
            w = (ttk.Combobox(g2, textvariable=v, values=["true", "false"], width=7, state="readonly")
                 if kind == "bool" else ttk.Entry(g2, textvariable=v, width=8))
            w.grid(row=row, column=col + 1, sticky="w", padx=(4, 16))
        ttk.Button(b, text="저장", style="Big.TButton", command=self.save_settings).pack(side=tk.LEFT, padx=4)
        ttk.Button(b, text="다시 읽기", command=self.load_settings).pack(side=tk.LEFT, padx=4)
        ttk.Button(b, text="config.yaml 메모장으로 열기", command=self.edit_config).pack(side=tk.LEFT, padx=16)
        ttk.Button(b, text="watchlist.txt 열기", command=lambda: self.notepad(BASE / "watchlist.txt")).pack(side=tk.LEFT, padx=4)
        ttk.Label(b, text="나머지 값은 메모장으로. 저장 때 알림이 돌면 재시작할지 묻습니다.",
                  foreground="#555").pack(side=tk.LEFT, padx=8)
        self.root.after(300, self.load_settings)

    def load_settings(self):
        try:
            cfg = load_cfg()
        except Exception as e:
            self.out(f"config.yaml 읽기 실패: {e}\n", "err")
            return
        self.loaded: dict[str, str] = {}
        for key, *_ in SETTINGS:
            self.loaded[key] = show_val(get_val(cfg, key))
            self.vars[key].set(self.loaded[key])
        for key, _k, _d, default in PB_SETTINGS:
            v = get_val(cfg, key)
            self.loaded[key] = show_val(default if v is None else v)
            self.vars[key].set(self.loaded[key])

    def save_settings(self):
        try:
            cfg = load_cfg()
        except Exception as e:
            messagebox.showerror("설정", f"config.yaml 읽기 실패: {e}")
            return
        changes = []
        loaded = getattr(self, "loaded", {})
        for key, kind, desc, _ in SETTINGS + PB_SETTINGS:
            new = self.vars[key].get().strip()
            if new == loaded.get(key, show_val(get_val(cfg, key))):
                continue
            try:
                changes.append((key, fmt_val(kind, new), show_val(get_val(cfg, key)), new))
            except ValueError as e:
                messagebox.showerror("설정", f"{desc} ({key}) 값이 이상합니다: {e}")
                return
        if not changes:
            self.out("바뀐 설정이 없습니다.\n", "dim")
            return
        backup = CFG_PATH.read_text(encoding="utf-8")
        try:
            for key, val, *_ in changes:
                set_config(key, val)
            load_cfg()                              # 문법 확인
        except Exception as e:
            CFG_PATH.write_text(backup, encoding="utf-8")
            messagebox.showerror("설정", f"저장 실패, 되돌렸습니다: {e}")
            return
        for key, _, old, new in changes:
            shown = f"{old or '(없음)'} → {new}" if not key.endswith("token") else "바꿈"      # 토큰은 로그에 안 남김
            self.out(f"설정 {key}: {shown}\n", "star")
        self.load_settings()
        if read_pid("alert.pid") and messagebox.askyesno("설정 저장", "알림 프로그램이 돌고 있습니다.\n새 설정으로 재시작할까요?"):
            self.restart_alert()

    def edit_config(self):
        try:
            load_cfg()                               # 없으면 예시에서 만들어 둠
        except Exception:
            pass
        self.notepad(CFG_PATH)

    def notepad(self, p: Path):
        if WIN:
            subprocess.Popen(["notepad.exe", str(p)])
        else:
            self.out(f"열기: {p}\n", "dim")

    # ---------------------------------------------------------- 탭: 자동 시작·도구
    def _tab_tools(self):
        f = ttk.Frame(self.nb, padding=10)
        self.nb.add(f, text="  자동 시작·도구  ")
        a = ttk.LabelFrame(f, text="Windows 예약 작업", padding=10)
        a.pack(fill=tk.X)
        self.task_labels = {}
        rows = [
            (TASK_ALERT, "PC 로그인 때 영웅문 자동 시작·로그인 → 알림 (+ 평일 08:30 접속 점검)",
             self.autostart_on, lambda: self.task_off([TASK_ALERT, TASK_CHECK])),
            (TASK_BOT, "PC 로그인 때 디스코드 명령봇 자동 시작",
             self.bot_auto_on, lambda: self.task_off([TASK_BOT])),
            (TASK_GUI, "제어판을 관리자 확인 창(UAC) 없이 열기 (gui.bat 이 이 작업으로 엶)",
             self.gui_task_on, lambda: self.task_off([TASK_GUI])),
        ]
        for i, (name, desc, on, off) in enumerate(rows):
            ttk.Label(a, text=desc).grid(row=i, column=0, sticky="w", pady=3)
            lab = ttk.Label(a, text="…", width=8)
            lab.grid(row=i, column=1, padx=8)
            self.task_labels[name] = lab
            ttk.Button(a, text="켜기", command=on).grid(row=i, column=2, padx=3)
            ttk.Button(a, text="끄기", command=off).grid(row=i, column=3, padx=3)
        ttk.Button(a, text="바탕화면에 제어판 바로가기 만들기", command=self.make_shortcut
                   ).grid(row=len(rows), column=0, sticky="w", pady=(8, 0))

        b = ttk.LabelFrame(f, text="영웅문 로그인 정보", padding=10)
        b.pack(fill=tk.X, pady=8)
        ttk.Button(b, text="로그인 정보 저장 (창이 뜸)", command=lambda: self.run_job("로그인 정보 저장", "autostart.py", ["setup"])
                   ).pack(side=tk.LEFT, padx=4)
        ttk.Button(b, text="저장 여부 확인", command=lambda: self.run_job("로그인 정보 확인", "autostart.py", ["creds"])
                   ).pack(side=tk.LEFT, padx=4)
        ttk.Button(b, text="로그인 창 진단", command=lambda: self.run_job("로그인 창 진단", "autostart.py", ["diag"])
                   ).pack(side=tk.LEFT, padx=4)
        ttk.Button(b, text="입력 방식 시험 (새 창)", command=lambda: self.console("login_try.bat")).pack(side=tk.LEFT, padx=4)

        c = ttk.LabelFrame(f, text="도구 (번호를 고르거나 마우스를 쓰는 것은 새 창에서)", padding=10)
        c.pack(fill=tk.X)
        tools = [
            ("위치 보정 (calibrate)", lambda: self.console("calibrate.bat")),
            ("카카오 로그인", lambda: self.console("kakao_login.bat")),
            ("Slack 메시지 지우기", lambda: self.console("slack_clear.bat")),
            ("명령봇 실행 (새 창)", lambda: self.console("discord_bot.bat")),
            ("명령봇 중지", self.stop_bot),
            ("라벨링 도구", lambda: self.run_job("라벨링 도구", "label_tool.py")),
            ("슬랙 채점 모으기", lambda: self.run_job("슬랙 채점 모으기", "slack_labels.py")),
            ("검색기 찜 확인", lambda: self.run_job("검색기 찜 확인", "star_items.py")),
            ("모델 학습", lambda: self.run_job("모델 학습", "train.py")),
            ("임계값 계산", lambda: self.run_job("임계값 계산", "find_threshold.py")),
            ("현재가 읽기 시험…", lambda: self.pick_and_run("현재가 읽기", "price_ocr.py")),
            ("프로그램 업데이트 (git pull)", self.git_pull),
            ("라이브러리 설치 (install)", lambda: self.console("install.bat")),
            ("프로그램 폴더 열기", lambda: self.open_path(BASE)),
        ]
        for i, (t, fn) in enumerate(tools):
            ttk.Button(c, text=t, command=fn).grid(row=i // 6, column=i % 6, padx=3, pady=3, sticky="we")
        for i in range(6):
            c.columnconfigure(i, weight=1)

    def _schtasks(self, args: list[str]) -> str:
        if not WIN:
            return "(Windows 에서만)"
        r = run_quiet(["schtasks", *args], 30)
        msg = (r.stdout + r.stderr).strip()
        if r.returncode != 0 and not is_admin():
            msg += "\n→ 관리자 권한이 필요합니다. 제어판을 gui.bat 으로 다시 여세요."
        return msg

    def autostart_on(self):
        def go():
            m1 = self._schtasks(["/Create", "/TN", TASK_ALERT, "/TR", f'"{BASE / "autostart_run.bat"}"',
                                 "/SC", "ONLOGON", "/RL", "HIGHEST", "/F"])
            m2 = self._schtasks(["/Create", "/TN", TASK_CHECK, "/TR", f'"{BASE / "autostart_check.bat"}"',
                                 "/SC", "WEEKLY", "/D", "MON,TUE,WED,THU,FRI", "/ST", "08:30", "/RL", "HIGHEST", "/F"])
            return m1 + "\n" + m2
        self.bg(go)
        # 등록만 하고 끝내지 않고 바로 영웅문 자동 로그인 → 알림 시작 (이미 로그인돼 있으면 로그인은 건너뜀)
        self.out("자동 시작 등록 + 지금 바로 영웅문 자동 로그인 → 알림 시작\n", "star")
        self.morning_check()

    def bot_auto_on(self):
        self.bg(lambda: self._schtasks(["/Create", "/TN", TASK_BOT, "/TR", f'"{BASE / "discord_bot.bat"}"',
                                        "/SC", "ONLOGON", "/RL", "HIGHEST", "/F"]))

    def gui_task_on(self):
        self.bg(lambda: self._schtasks(["/Create", "/TN", TASK_GUI, "/TR", f'"{BASE / "gui.bat"}"',
                                        "/SC", "ONCE", "/ST", "00:00", "/RL", "HIGHEST", "/IT", "/F"]))

    def task_off(self, names: list[str]):
        if not messagebox.askyesno("예약 작업 끄기", "예약 작업을 지울까요?\n" + "\n".join(names)):
            return
        self.bg(lambda: "\n".join(self._schtasks(["/Delete", "/TN", n, "/F"]) for n in names))

    def make_shortcut(self):
        if not WIN:
            self.out("(Windows 에서만)\n", "warn")
            return
        ps = ("$d=[Environment]::GetFolderPath('Desktop');"
              "$s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d '영웅문 패턴 알림.lnk'));"
              f"$s.TargetPath='{BASE / 'gui.bat'}';$s.WorkingDirectory='{BASE}';"
              "$s.WindowStyle=7;$s.IconLocation='imageres.dll,109';$s.Save()")

        def go():
            r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                               encoding="cp949", errors="replace", creationflags=NO_WINDOW)
            return "바탕화면에 '영웅문 패턴 알림' 바로가기를 만들었습니다." if r.returncode == 0 else \
                "바로가기 만들기 실패: " + (r.stderr or r.stdout)
        self.bg(go)

    def stop_bot(self):
        pid = read_pid("discord_bot.pid")
        if not pid:
            self.out("명령봇이 실행 중이 아닙니다 (또는 이번 업데이트 전에 켠 봇이라 PID 를 모름).\n", "warn")
            return
        kill_tree(pid)
        (root_dir() / "discord_bot.pid").unlink(missing_ok=True)
        self.out(f"명령봇 중지 (PID {pid})\n", "warn")
        self.refresh_status(force=True)

    def git_pull(self):
        def go():
            r = subprocess.run(["git", "pull", "--ff-only"], cwd=str(BASE), capture_output=True, text=True,
                               encoding="utf-8", errors="replace", creationflags=NO_WINDOW)
            msg = (r.stdout + r.stderr).strip()
            if r.returncode == 0:
                msg += "\n업데이트 끝. 알림이 돌고 있으면 [재시작], 제어판은 닫았다 다시 여세요."
            return msg
        self.bg(go)

    # ---------------------------------------------------------- 탭: 로그 보기
    def log_choices(self) -> dict[str, Path]:
        root = root_dir()
        today = dt.date.today().isoformat()
        ch = {
            "알림 (alert.log)": root / "alert.log",
            "알림 화면 출력 (alert_console.log)": root / "alert_console.log",
            "자동 시작·로그인 (autostart.log)": root / "autostart.log",
            "전체 시험 (full_test.log)": root / "full_test.log",
            "캡처 (capture.log)": root / "capture.log",
            "명령봇 (discord_bot.log)": root / "discord_bot.log",
            f"오늘 판정기록 ({today})": root / today / "test" / "판정기록.txt",
        }
        try:
            for d in sorted((p for p in root.iterdir() if p.is_dir() and re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.name)),
                            reverse=True)[:7]:
                if d.name != today and (d / "test" / "판정기록.txt").exists():
                    ch[f"판정기록 ({d.name})"] = d / "test" / "판정기록.txt"
        except Exception:
            pass
        return ch

    def _tab_logs(self):
        f = ttk.Frame(self.nb, padding=6)
        self.nb.add(f, text="  로그 보기  ")
        self.log_tab = f
        bar = ttk.Frame(f)
        bar.pack(fill=tk.X, pady=(0, 4))
        self.log_sel = tk.StringVar()
        self.log_combo = ttk.Combobox(bar, textvariable=self.log_sel, width=40, state="readonly",
                                      postcommand=lambda: self.log_combo.configure(values=list(self.log_choices())))
        self.log_combo.pack(side=tk.LEFT)
        self.log_combo.bind("<<ComboboxSelected>>", lambda e: self.load_log())
        self.follow = tk.BooleanVar(value=True)
        ttk.Checkbutton(bar, text="실시간 따라가기", variable=self.follow).pack(side=tk.LEFT, padx=10)
        ttk.Label(bar, text="찾기").pack(side=tk.LEFT, padx=(10, 2))
        self.find_var = tk.StringVar()
        e = ttk.Entry(bar, textvariable=self.find_var, width=16)
        e.pack(side=tk.LEFT)
        e.bind("<Return>", lambda ev: self.find_next())
        ttk.Button(bar, text="다음", command=self.find_next).pack(side=tk.LEFT, padx=2)
        ttk.Button(bar, text="폴더 열기", command=lambda: self.open_path(root_dir())).pack(side=tk.RIGHT)
        ttk.Button(bar, text="메모장", command=lambda: self.tail_path and self.notepad(self.tail_path)).pack(side=tk.RIGHT, padx=4)
        ttk.Button(bar, text="다시 읽기", command=self.load_log).pack(side=tk.RIGHT)
        self.log_text = self._text(f)
        self.log_text.tag_configure("found", background="#5a4a00")
        self.log_sel.set("알림 (alert.log)")
        self.root.after(400, self.load_log)

    def open_log(self, fname: str):
        for k, p in self.log_choices().items():
            if p.name == fname:
                self.log_sel.set(k)
                break
        self.nb.select(self.log_tab)
        self.load_log()

    def load_log(self):
        p = self.log_choices().get(self.log_sel.get())
        self.tail_path, self.tail_pos = p, 0
        self.log_text.delete("1.0", tk.END)
        if not p or not p.exists():
            self.write(self.log_text, f"(아직 파일 없음: {p})\n", "dim")
            return
        size = p.stat().st_size
        start = max(0, size - 400_000)                   # 마지막 약 400KB
        with open(p, "rb") as fh:
            fh.seek(start)
            data = fh.read()
        self.tail_pos = start + len(data)
        text = data.decode("utf-8", errors="replace")
        if start:
            text = text.split("\n", 1)[-1]
        for line in text.splitlines(True):
            disp = self._shown(line)            # 간단히 보기 (아래 실행 출력 칸의 '자세히' 와 같이)
            if disp is not None:
                self.write(self.log_text, disp, follow=False)
        self.log_text.see(tk.END)

    # ---------------------------------------------------------- 단축키
    def _bind_keys(self, w):
        """제어판·크게 보기 창에 포커스가 있을 때: F5 알림 시작, F6 알림 중지, F7 로그 크게 보기."""
        w.bind("<F5>", lambda e: self.morning_check())
        w.bind("<F6>", lambda e: self.stop_alert())
        w.bind("<F7>", lambda e: self.big_log())
        w.bind("<F8>", lambda e: self.toggle_detail())

    def toggle_detail(self):
        self.detail.set(not self.detail.get())
        self.rerender()

    def _global_hotkeys(self):
        """어느 창에 있든 Ctrl+Alt+F5 시작 / Ctrl+Alt+F6 중지 (Windows RegisterHotKey).
        영웅문·Windows 가 잘 안 쓰는 조합. 다른 프로그램이 이미 쓰면 등록 실패만 알림."""
        if not WIN:
            return

        def loop():
            import ctypes
            from ctypes import wintypes
            u = ctypes.windll.user32
            MOD = 0x0002 | 0x0001 | 0x4000          # CTRL | ALT | NOREPEAT
            keys = {1: (0x74, "start"), 2: (0x75, "stop")}   # VK_F5, VK_F6
            bad = [n for i, (vk, n) in keys.items() if not u.RegisterHotKey(None, i, MOD, vk)]
            if bad:
                self.q.put(("msg", (f"전역 단축키 등록 실패 (다른 프로그램이 사용 중): "
                                    f"{', '.join('Ctrl+Alt+F5' if b == 'start' else 'Ctrl+Alt+F6' for b in bad)}\n", "warn")))
            msg = wintypes.MSG()
            while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == 0x0312 and msg.wParam in keys:     # WM_HOTKEY
                    self.q.put(("hotkey", keys[msg.wParam][1]))
        threading.Thread(target=loop, daemon=True).start()

    def on_hotkey(self, what: str):
        if what == "start":
            self.out("[Ctrl+Alt+F5] 알림 시작\n", "head")
            self.morning_check()
        elif what == "stop":
            self.out("[Ctrl+Alt+F6] 알림 중지\n", "head")
            self.stop_alert(confirm=False)

    def start_flag_tick(self):
        """alert_start.sh / alert_start.bat (= gui.bat start) 가 남긴 표시 파일이 있으면 바로 알림 시작 (F5 와 같음).
        제어판이 이미 열려 있어도 이 표시를 보고 시작한다."""
        try:
            if START_FLAG.exists():
                age = time.time() - START_FLAG.stat().st_mtime
                START_FLAG.replace(START_DONE)       # 늦게 뜬 두 번째 제어판이 '이미 열림' 창을 안 띄우게 남김
                if age < 180:                        # 오래된 표시(예: 실패하고 남은 것)는 무시
                    self.out("바깥에서 '알림 시작' 요청 → 영웅문 로그인 → 알림 시작\n", "star")
                    self.morning_check()
        except Exception as e:
            self.out(f"시작 요청 처리 실패: {e}\n", "err")
        self.root.after(1000, self.start_flag_tick)

    def alert_tick(self):
        """알림이 돌고 있으면 alert.log 새 줄을 실행 출력 칸(과 크게 보기 창)에 이어 붙인다."""
        try:
            if self.status.get("alert") or time.time() < self.alert_follow_until:
                p = root_dir() / "alert.log"
                if p.exists():
                    size = p.stat().st_size
                    if self.alert_pos is None or size < self.alert_pos:     # 제어판을 열 때 이미 돌고 있었음
                        self.alert_pos = max(0, size - 4000)
                        with open(p, "rb") as fh:
                            fh.seek(self.alert_pos)
                            head = fh.read()
                        self.alert_pos += (head.find(b"\n") + 1) if self.alert_pos else 0
                    if size > self.alert_pos:
                        with open(p, "rb") as fh:
                            fh.seek(self.alert_pos)
                            data = fh.read()
                        cut = data.rfind(b"\n") + 1
                        if cut:
                            self.alert_pos += cut
                            for line in data[:cut].decode("utf-8", errors="replace").splitlines(True):
                                self.out(line)
        except Exception:
            pass
        self.root.after(1000, self.alert_tick)

    def tail_tick(self):
        try:
            p = self.tail_path
            if p and self.follow.get() and p.exists():
                size = p.stat().st_size
                if size < self.tail_pos:                  # 새 파일로 바뀜
                    self.load_log()
                elif size > self.tail_pos:
                    with open(p, "rb") as fh:
                        fh.seek(self.tail_pos)
                        data = fh.read()
                    cut = data.rfind(b"\n") + 1           # 줄이 다 써진 데까지만
                    if cut:
                        self.tail_pos += cut
                        for line in data[:cut].decode("utf-8", errors="replace").splitlines(True):
                            disp = self._shown(line)
                            if disp is not None:
                                self.write(self.log_text, disp)
            elif p and not p.exists() and self.tail_pos:
                self.tail_pos = 0
        except Exception:
            pass
        self.root.after(1000, self.tail_tick)

    def find_next(self):
        word = self.find_var.get()
        t = self.log_text
        t.tag_remove("found", "1.0", tk.END)
        if not word:
            return
        start = t.index(tk.INSERT + "+1c")
        pos = t.search(word, start, stopindex=tk.END, nocase=True) or t.search(word, "1.0", stopindex=tk.END, nocase=True)
        if pos:
            end = f"{pos}+{len(word)}c"
            t.tag_add("found", pos, end)
            t.mark_set(tk.INSERT, end)
            t.see(pos)
            self.follow.set(False)

    # ---------------------------------------------------------- 닫기
    # ---------------------------------------------------------- 최대화를 지금 모니터에서
    def _hwnd(self):
        import ctypes
        return ctypes.windll.user32.GetParent(self.root.winfo_id()) or self.root.winfo_id()

    def _monitor_work(self, hwnd):
        """창이 걸친 모니터의 작업 영역 (l, t, r, b) 와 모니터 핸들."""
        import ctypes
        from ctypes import wintypes

        class MI(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                        ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]
        u = ctypes.windll.user32
        u.MonitorFromWindow.restype = ctypes.c_void_p
        hm = u.MonitorFromWindow(wintypes.HWND(hwnd), 2)      # MONITOR_DEFAULTTONEAREST
        mi = MI()
        mi.cbSize = ctypes.sizeof(MI)
        u.GetMonitorInfoW(ctypes.c_void_p(hm), ctypes.byref(mi))
        r = mi.rcWork
        return hm, (r.left, r.top, r.right, r.bottom)

    def _on_configure(self, event):
        if event.widget is not self.root or not WIN:
            return
        try:
            state = self.root.state()
            if state == "normal":
                self._mon = self._monitor_work(self._hwnd())
            elif state == "zoomed" and self._last_state != "zoomed" and self._mon:
                hm, _ = self._monitor_work(self._hwnd())
                if hm != self._mon[0]:              # 다른 모니터에서 최대화됨 → 원래 모니터로 옮겨 다시 최대화
                    l, t, r, b = self._mon[1]
                    self.root.state("normal")
                    self.root.geometry(f"+{l + 20}+{t + 20}")
                    self.root.update_idletasks()
                    self.root.state("zoomed")
                    state = "zoomed"
            self._last_state = state
        except Exception:
            pass

    def on_close(self):
        if self.job and self.job.poll() is None:
            if not messagebox.askyesno("닫기", f"'{self.job_name}' 이(가) 실행 중입니다.\n중지하고 닫을까요?"):
                return
            kill_tree(self.job.pid)
        self.root.destroy()


def single_instance() -> bool:
    if not WIN:
        return True
    import ctypes
    global _MUTEX
    _MUTEX = ctypes.windll.kernel32.CreateMutexW(None, False, "HeroPatternAlert_gui")
    return ctypes.windll.kernel32.GetLastError() != 183      # ERROR_ALREADY_EXISTS


def main():
    root = tk.Tk()
    root.withdraw()
    if not startup_check(root):
        root.destroy()
        return
    if not single_instance():
        try:                                         # 열려 있는 제어판이 표시를 보고 알림을 시작함
            if START_FLAG.exists() or time.time() - START_DONE.stat().st_mtime < 60:
                return
        except OSError:
            pass
        messagebox.showinfo("패턴 알림 제어판", "제어판이 이미 열려 있습니다 (작업 표시줄 확인).")
        return
    root.deiconify()
    try:
        App(root)
    except Exception:
        err = traceback.format_exc()
        try:
            (BASE / "captures").mkdir(exist_ok=True)
            (BASE / "captures" / "gui_error.log").write_text(err, encoding="utf-8")
        except Exception:
            pass
        root.withdraw()
        messagebox.showerror("제어판 오류", err[-1500:])
        return
    root.mainloop()


if __name__ == "__main__":
    main()
