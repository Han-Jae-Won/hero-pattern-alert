"""원격 제어판: 실제 PC(호스트 Windows)에서, 가상머신 안의 영웅문·알림을 조작한다.

  가상머신: remote_agent.bat 실행 (처음 한 번 remote_agent_setup.bat 을 관리자 권한으로)
  실제 PC : remote_gui.bat 실행 → 가상머신 주소·포트·토큰 넣고 [연결]

호스트↔가상머신 사이의 가상 네트워크만 쓰므로 회사 방화벽(인터넷)과 상관없음. 네트워크 설정은 README_4단계_슬랙.md 14장.
실제 PC 에는 Python 만 있으면 됨 (추가 설치 없음: tkinter + urllib).
연결 정보는 remote_gui.json (저장소에 올라가지 않음).
"""
from __future__ import annotations

import dpi  # noqa: F401  모니터별 화면 배율

import json
import queue
import re
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import tkinter as tk
from tkinter import messagebox, ttk

from gui import hide_monitor, simplify

BASE = Path(__file__).resolve().parent
PREFS = BASE / "remote_gui.json"
SRC_CHOICES = ["설정대로", "condition", "watchlist", "both", "db", "fixed", "db,fixed", "condition,db", "condition,star"]
LOG_NAMES = [("알림 로그", "alert"), ("작업 출력", "job"), ("로그인 로그", "autostart"),
             ("전체 시험 로그", "full_test"), ("알림 콘솔", "console")]


class ApiError(Exception):
    pass


class Api:
    def __init__(self):
        self.base = ""
        self.token = ""

    def set(self, host: str, port: str, token: str):
        self.base = f"http://{host.strip()}:{int(port)}"
        self.token = token.strip()

    def call(self, method: str, path: str, body: dict | None = None, timeout: float = 10, raw=False):
        if not self.base:
            raise ApiError("연결 정보가 없습니다")
        data = json.dumps(body or {}).encode("utf-8") if method == "POST" else None
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers={"X-Token": self.token, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                b = r.read()
                return b if raw else json.loads(b.decode("utf-8"))
        except urllib.error.HTTPError as e:
            try:
                msg = json.loads(e.read().decode("utf-8")).get("error", "")
            except Exception:
                msg = ""
            raise ApiError(msg or f"HTTP {e.code}")
        except (urllib.error.URLError, OSError) as e:
            reason = getattr(e, "reason", e)
            raise ApiError(f"연결 안 됨: {reason}")


class RemoteApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.api = Api()
        self.q: queue.Queue = queue.Queue()
        self.connected = False
        self.log_name = "alert"
        self.log_pos: int | None = None
        self.detail = tk.BooleanVar(value=True)
        self.buf: list[str] = []
        self.busy_log = False
        self.busy_status = False
        self.shot = None
        prefs = self._load_prefs()

        root.title("패턴 알림 원격 제어판 (가상머신)")
        root.geometry(prefs.get("geometry") or "1180x860")
        try:
            self.font = ("Malgun Gothic", 10)
            root.option_add("*Font", self.font)
        except tk.TclError:
            self.font = ("TkDefaultFont", 10)
        self.mono = ("Consolas", 10)
        st = ttk.Style()
        st.configure("Big.TButton", font=(self.font[0], 11, "bold"), padding=(12, 6))

        # ---- 연결
        c = ttk.LabelFrame(root, text="가상머신 연결", padding=8)
        c.pack(fill=tk.X, padx=8, pady=(8, 4))
        self.v_host = tk.StringVar(value=prefs.get("host", ""))
        self.v_port = tk.StringVar(value=str(prefs.get("port", 8765)))
        self.v_token = tk.StringVar(value=prefs.get("token", ""))
        ttk.Label(c, text="주소").pack(side=tk.LEFT)
        ttk.Entry(c, textvariable=self.v_host, width=18).pack(side=tk.LEFT, padx=(4, 10))
        ttk.Label(c, text="포트").pack(side=tk.LEFT)
        ttk.Entry(c, textvariable=self.v_port, width=6).pack(side=tk.LEFT, padx=(4, 10))
        ttk.Label(c, text="토큰").pack(side=tk.LEFT)
        ttk.Entry(c, textvariable=self.v_token, width=22, show="•").pack(side=tk.LEFT, padx=(4, 10))
        ttk.Button(c, text="연결", command=self.connect).pack(side=tk.LEFT)
        self.conn_label = ttk.Label(c, text="연결 안 됨", foreground="#b00")
        self.conn_label.pack(side=tk.LEFT, padx=12)

        # ---- 상태
        s = ttk.Frame(root, padding=(10, 2))
        s.pack(fill=tk.X)
        self.st_alert = ttk.Label(s, text="알림: -", font=(self.font[0], 11, "bold"))
        self.st_alert.pack(side=tk.LEFT)
        self.st_hero = ttk.Label(s, text="영웅문: -")
        self.st_hero.pack(side=tk.LEFT, padx=20)
        self.st_job = ttk.Label(s, text="작업: -")
        self.st_job.pack(side=tk.LEFT, padx=10)
        self.st_time = ttk.Label(s, text="", foreground="#666")
        self.st_time.pack(side=tk.RIGHT)

        pw = tk.PanedWindow(root, orient=tk.VERTICAL, sashwidth=6)
        pw.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)
        self.nb = ttk.Notebook(pw)
        pw.add(self.nb, minsize=230)
        self._tab_run()
        self._tab_test()
        self._tab_settings()
        self._tab_screen()

        # ---- 로그
        lf = ttk.Frame(pw)
        pw.add(lf, minsize=200, height=prefs.get("log_height", 380))
        bar = ttk.Frame(lf)
        bar.pack(fill=tk.X)
        ttk.Label(bar, text="로그").pack(side=tk.LEFT)
        self.v_log = tk.StringVar(value=LOG_NAMES[0][0])
        cb = ttk.Combobox(bar, textvariable=self.v_log, values=[n for n, _ in LOG_NAMES], state="readonly", width=14)
        cb.pack(side=tk.LEFT, padx=6)
        cb.bind("<<ComboboxSelected>>", lambda e: self.switch_log())
        ttk.Checkbutton(bar, text="자세히 (F8)", variable=self.detail, command=self.rerender).pack(side=tk.LEFT, padx=8)
        ttk.Button(bar, text="■ 작업 중지", command=lambda: self.post("/job/stop")).pack(side=tk.RIGHT)
        ttk.Button(bar, text="지우기", command=self.clear_log).pack(side=tk.RIGHT, padx=4)
        self.text = tk.Text(lf, wrap=tk.NONE, font=self.mono, bg="#1e1e1e", fg="#dcdcdc", insertbackground="#fff")
        ys = ttk.Scrollbar(lf, command=self.text.yview)
        self.text.configure(yscrollcommand=ys.set)
        ys.pack(side=tk.RIGHT, fill=tk.Y)
        self.text.pack(fill=tk.BOTH, expand=True)
        for tg, col in (("err", "#ff5c5c"), ("warn", "#f0c674"), ("star", "#7ee787"), ("head", "#79c0ff"),
                        ("dim", "#8a8a8a")):
            self.text.tag_configure(tg, foreground=col)

        root.bind("<F5>", lambda e: self.alert_start())
        root.bind("<F6>", lambda e: self.alert_stop())
        root.bind("<F8>", lambda e: (self.detail.set(not self.detail.get()), self.rerender()))
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.pump()
        if self.v_host.get() and self.v_token.get():
            root.after(300, self.connect)

    # ------------------------------------------------------------ 저장
    def _load_prefs(self) -> dict:
        try:
            return json.loads(PREFS.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _save_prefs(self):
        try:
            PREFS.write_text(json.dumps({"host": self.v_host.get().strip(), "port": self.v_port.get().strip(),
                                         "token": self.v_token.get().strip(),
                                         "geometry": self.root.geometry()}, ensure_ascii=False, indent=1),
                             encoding="utf-8")
        except OSError:
            pass

    def close(self):
        self._save_prefs()
        self.root.destroy()

    # ------------------------------------------------------------ 백그라운드 호출
    def bg(self, fn, done=None, err=None):
        def work():
            try:
                r = fn()
                if done:
                    self.q.put(("call", lambda: done(r)))
            except Exception as e:
                self.q.put(("call", (lambda e=e: err(e)) if err else (lambda e=e: self.out(f"❌ {e}\n", "err"))))
        threading.Thread(target=work, daemon=True).start()

    def pump(self):
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == "call":
                    val()
        except queue.Empty:
            pass
        self.root.after(100, self.pump)

    def post(self, path: str, body: dict | None = None, after=None):
        if not self.connected:
            messagebox.showwarning("연결", "먼저 가상머신에 연결하세요.")
            return

        def done(r):
            self.out(f"→ {r.get('message', 'OK')}\n", "star")
            self.status_tick(once=True)
            if after:
                after()
        self.bg(lambda: self.api.call("POST", path, body), done)

    # ------------------------------------------------------------ 연결·상태
    def connect(self):
        try:
            self.api.set(self.v_host.get(), self.v_port.get(), self.v_token.get())
        except ValueError:
            messagebox.showerror("연결", "포트는 숫자로")
            return
        self.conn_label.configure(text="연결 중…", foreground="#666")

        def ok(st):
            first = not self.connected
            self.connected = True
            self.conn_label.configure(text=f"연결됨: {st.get('host', '')}", foreground="#070")
            self._save_prefs()
            self.show_status(st)
            self.switch_log()
            self.load_settings()
            self.load_alerts()
            if first:
                self.status_tick()
                self.log_tick()

        def bad(e):
            self.connected = False
            self.conn_label.configure(text=f"연결 실패: {e}", foreground="#b00")
            self.out(f"❌ 연결 실패: {e}\n   가상머신에서 remote_agent.bat 이 돌고 있는지, 주소(ipconfig)·포트·토큰·방화벽을 확인하세요."
                     " (README_4단계_슬랙.md 14장)\n", "err")
        self.bg(lambda: self.api.call("GET", "/status", timeout=5), ok, bad)

    def show_status(self, st: dict):
        pid = st.get("alert_pid")
        self.st_alert.configure(text=f"알림: 실행 중 (PID {pid})" if pid else "알림: 꺼짐",
                                foreground="#070" if pid else "#b00")
        self.st_hero.configure(text=f"영웅문: {st.get('hero', '-')}")
        if st.get("job_running"):
            self.st_job.configure(text=f"작업: {st.get('job')} 실행 중 ({st.get('job_secs', 0)}초)", foreground="#06c")
        elif st.get("job"):
            self.st_job.configure(text=f"작업: 마지막 {st.get('job')} (종료 코드 {st.get('job_rc')})", foreground="#555")
        else:
            self.st_job.configure(text="작업: 없음", foreground="#555")
        self.st_time.configure(text=f"가상머신 시각 {st.get('time', '')}")

    def status_tick(self, once: bool = False):
        if self.connected and not self.busy_status:
            self.busy_status = True

            def ok(st):
                self.busy_status = False
                if self.conn_label.cget("text").startswith("끊김"):
                    self.conn_label.configure(text=f"연결됨: {st.get('host', '')}", foreground="#070")
                self.show_status(st)

            def bad(e):
                self.busy_status = False
                self.conn_label.configure(text=f"끊김: {e}", foreground="#b00")
            self.bg(lambda: self.api.call("GET", "/status", timeout=8), ok, bad)
        if not once:
            self.root.after(3000, self.status_tick)

    # ------------------------------------------------------------ 로그
    def switch_log(self):
        self.log_name = dict(LOG_NAMES).get(self.v_log.get(), "alert")
        self.log_pos = None
        self.clear_log()

    def clear_log(self):
        self.buf = []
        self.text.delete("1.0", tk.END)

    def log_tick(self):
        if self.connected and not self.busy_log:
            self.busy_log = True
            name, pos = self.log_name, self.log_pos

            def ok(r):
                self.busy_log = False
                if name != self.log_name:
                    return
                if r.get("reset") and pos is not None:
                    self.out("----- (로그 파일이 새로 시작됨)\n", "dim")
                self.log_pos = r.get("pos", 0)
                for line in (r.get("text") or "").splitlines(True):
                    self.out(line)

            def bad(_e):
                self.busy_log = False
            q = f"/log?name={name}" + (f"&pos={pos}" if pos is not None else "")
            self.bg(lambda: self.api.call("GET", q, timeout=8), ok, bad)
        self.root.after(1500, self.log_tick)

    @staticmethod
    def tag_of(line: str) -> str | None:
        if any(k in line for k in ("❌", " ERROR ", "Traceback", "실패")):
            return "err"
        if any(k in line for k in ("⚠", " WARNING ")):
            return "warn"
        if "★" in line or "알림 보냄" in line:
            return "star"
        if line.startswith("====="):
            return "head"
        return None

    def out(self, line: str, tag: str | None = None):
        self.buf.append(line)
        if len(self.buf) > 5000:
            self.buf = self.buf[-4000:]
        self._render(line, tag)

    def _render(self, line: str, tag: str | None = None):
        if hide_monitor(line):
            return
        if not self.detail.get():
            line = simplify(line)
            if line is None:
                return
        at_end = self.text.yview()[1] > 0.98
        self.text.insert(tk.END, line, tag or self.tag_of(line))
        n = int(self.text.index("end-1c").split(".")[0])
        if n > 4000:
            self.text.delete("1.0", f"{n - 3000}.0")
        if at_end:
            self.text.see(tk.END)

    def rerender(self):
        self.text.delete("1.0", tk.END)
        for line in self.buf:
            self._render(line)
        self.text.see(tk.END)

    # ------------------------------------------------------------ 탭: 운영
    def _tab_run(self):
        f = ttk.Frame(self.nb, padding=10)
        self.nb.add(f, text="  운영  ")
        g = ttk.LabelFrame(f, text="알림 프로그램 (가상머신 안)", padding=10)
        g.pack(fill=tk.X)
        ttk.Button(g, text="▶ 알림 시작 (F5)", style="Big.TButton", command=self.alert_start).pack(side=tk.LEFT, padx=4)
        ttk.Button(g, text="■ 알림 중지 (F6)", style="Big.TButton", command=self.alert_stop).pack(side=tk.LEFT, padx=4)
        ttk.Button(g, text="↻ 재시작", command=lambda: self.post("/alert/restart")).pack(side=tk.LEFT, padx=4)
        ttk.Label(g, text="시작 = 영웅문 자동 로그인 → 알림 (가상머신 제어판의 F5 와 같음)", foreground="#555"
                  ).pack(side=tk.LEFT, padx=10)
        g2 = ttk.LabelFrame(f, text="영웅문", padding=10)
        g2.pack(fill=tk.X, pady=8)
        ttk.Button(g2, text="영웅문 실행·로그인", command=lambda: self.job("login")).pack(side=tk.LEFT, padx=4)
        ttk.Button(g2, text="열린 창 목록", command=lambda: self.job("windows")).pack(side=tk.LEFT, padx=4)
        ttk.Button(g2, text="Slack 시험", command=lambda: self.job("slack_test")).pack(side=tk.LEFT, padx=4)
        g3 = ttk.LabelFrame(f, text="오늘 보낸 알림", padding=10)
        g3.pack(fill=tk.BOTH, expand=True)
        ttk.Button(g3, text="새로고침", command=self.load_alerts).pack(anchor="w")
        self.alerts_list = tk.Listbox(g3, height=5, font=self.mono)
        self.alerts_list.pack(fill=tk.BOTH, expand=True, pady=(6, 0))

    def alert_start(self):
        self.v_log.set(LOG_NAMES[1][0])           # 로그인 출력부터 보이게, 알림이 뜨면 알림 로그로
        self.switch_log()
        self.post("/alert/start", after=lambda: self.root.after(1000, self._follow_alert_start))

    def _follow_alert_start(self, tries: int = 0):
        """로그인이 끝나 알림이 뜨면 알림 로그로 바꿈 (최대 3분 기다림)."""
        def ok(st):
            if st.get("alert_pid"):
                self.v_log.set(LOG_NAMES[0][0])
                self.switch_log()
            elif st.get("job_running") and tries < 90:
                self.root.after(2000, lambda: self._follow_alert_start(tries + 1))
        self.bg(lambda: self.api.call("GET", "/status"), ok, lambda e: None)

    def alert_stop(self):
        if self.connected and messagebox.askyesno("알림 중지", "가상머신의 알림 프로그램을 중지할까요?"):
            self.post("/alert/stop")

    def job(self, name: str, args: list[str] | None = None):
        def after():
            self.v_log.set(LOG_NAMES[1][0])
            self.switch_log()
        self.post("/job", {"name": name, "args": args or []}, after=after)

    def load_alerts(self):
        if not self.connected:
            return

        def ok(r):
            self.alerts_list.delete(0, tk.END)
            for row in r.get("rows") or ["(오늘 보낸 알림 없음)"]:
                self.alerts_list.insert(tk.END, row)
        self.bg(lambda: self.api.call("GET", "/alerts"), ok)

    # ------------------------------------------------------------ 탭: 시험
    def _tab_test(self):
        f = ttk.Frame(self.nb, padding=10)
        self.nb.add(f, text="  시험  ")
        o = ttk.LabelFrame(f, text="옵션", padding=8)
        o.pack(fill=tk.X)
        self.t_max = tk.StringVar(value="0")
        self.t_src = tk.StringVar(value=SRC_CHOICES[0])
        self.t_codes = tk.StringVar()
        self.t_bar = tk.StringVar()
        self.t_dbday = tk.StringVar()
        self.t_at = tk.StringVar()
        self.t_nosend = tk.BooleanVar(value=False)
        self.t_follow = tk.BooleanVar(value=False)
        ttk.Label(o, text="최대 종목 수 (0=전부)").grid(row=0, column=0, sticky="w")
        ttk.Entry(o, textvariable=self.t_max, width=6).grid(row=0, column=1, sticky="w", padx=6)
        ttk.Label(o, text="종목 출처").grid(row=0, column=2, sticky="e")
        ttk.Combobox(o, textvariable=self.t_src, values=SRC_CHOICES, width=14).grid(row=0, column=3, sticky="w", padx=6)
        ttk.Checkbutton(o, text="알림 보내지 않기", variable=self.t_nosend).grid(row=0, column=4, sticky="w", padx=6)
        ttk.Checkbutton(o, text="6봉까지 추적(--follow)", variable=self.t_follow).grid(row=0, column=5, sticky="w")
        ttk.Label(o, text="종목코드 (쉼표)").grid(row=1, column=0, sticky="w", pady=4)
        ttk.Entry(o, textvariable=self.t_codes, width=28).grid(row=1, column=1, columnspan=2, sticky="w", padx=6)
        ttk.Label(o, text="기준 봉 HHMM").grid(row=1, column=3, sticky="e")
        ttk.Entry(o, textvariable=self.t_bar, width=8).grid(row=1, column=4, sticky="w", padx=6)
        ttk.Label(o, text="시작 시각 HH:MM (전체 시험만)").grid(row=2, column=0, sticky="w")
        ttk.Entry(o, textvariable=self.t_at, width=8).grid(row=2, column=1, sticky="w", padx=6)
        ttk.Label(o, text="종목 DB 날짜").grid(row=2, column=3, sticky="e")
        ttk.Entry(o, textvariable=self.t_dbday, width=11).grid(row=2, column=4, sticky="w", padx=6)

        b = ttk.LabelFrame(f, text="가상머신의 영웅문으로 시험", padding=10)
        b.pack(fill=tk.X, pady=8)
        rows = [("▶ 전체 흐름 시험", "full_test", "로그인 → 조건검색·차트 창 → 모니터 점검 → 판정·[시험] 알림"),
                ("창·모니터 점검만", "check", "캡처·판정 없이 창 열기·배치만"),
                ("한 바퀴 시험", "test_run", "창은 열려 있다고 보고 종목마다 캡처 → 판정 → [시험] 알림"),
                ("조건검색만 읽기", "condition", "[0150] 조건식 검색 결과 종목 목록만")]
        for i, (label, name, desc) in enumerate(rows):
            ttk.Button(b, text=label, command=lambda n=name: self.test(n)).grid(row=i, column=0, padx=4, pady=2, sticky="we")
            ttk.Label(b, text=desc).grid(row=i, column=1, sticky="w", padx=6)

    def test(self, name: str):
        a: list[str] = []
        if name in ("full_test", "test_run"):
            mx = self.t_max.get().strip() or "0"
            if not mx.isdigit():
                messagebox.showerror("옵션", "최대 종목 수는 숫자로")
                return
            if mx != "0":
                a += ["--max", mx]
            if self.t_nosend.get():
                a.append("--no-send")
            if self.t_follow.get():
                a.append("--follow")
            src = self.t_src.get().strip()
            if src and src != SRC_CHOICES[0]:
                a += ["--source", src]
            codes = re.sub(r"\s+", "", self.t_codes.get())
            if codes:
                a += ["--codes", codes]
            bar = self.t_bar.get().strip()
            if bar:
                if not re.fullmatch(r"\d{4}", bar):
                    messagebox.showerror("옵션", "기준 봉은 HHMM 네 자리 (예 1530)")
                    return
                a += ["--bar", bar]
            day = self.t_dbday.get().strip()
            if day:
                a += ["--db-day", day]
            at = self.t_at.get().strip()
            if name == "full_test" and at:
                a += ["--at", at]
        elif name == "check" and self.t_nosend.get():
            a.append("--no-send")
        self.job(name, a)

    # ------------------------------------------------------------ 탭: 설정
    def _tab_settings(self):
        f = ttk.Frame(self.nb, padding=10)
        self.nb.add(f, text="  설정  ")
        bar = ttk.Frame(f)
        bar.pack(fill=tk.X)
        ttk.Button(bar, text="다시 읽기", command=self.load_settings).pack(side=tk.LEFT)
        ttk.Label(bar, text="가상머신 config.yaml 의 값. 두 번 클릭해 바꾸기 (알림이 돌고 있으면 재시작해야 적용)",
                  foreground="#555").pack(side=tk.LEFT, padx=10)
        self.tree = ttk.Treeview(f, columns=("key", "value", "desc"), show="headings", height=8)
        for col, w, t in (("key", 230, "키"), ("value", 200, "값"), ("desc", 520, "설명")):
            self.tree.heading(col, text=t)
            self.tree.column(col, width=w, anchor="w")
        ys = ttk.Scrollbar(f, command=self.tree.yview)
        self.tree.configure(yscrollcommand=ys.set)
        ys.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.pack(fill=tk.BOTH, expand=True, pady=(6, 0))
        self.tree.bind("<Double-1>", self.edit_setting)
        self.settings: dict[str, dict] = {}

    def load_settings(self):
        if not self.connected:
            return

        def ok(r):
            self.tree.delete(*self.tree.get_children())
            self.settings = {it["key"]: it for it in r.get("items", [])}
            for it in r.get("items", []):
                self.tree.insert("", tk.END, iid=it["key"], values=(it["key"], it["value"], it["desc"]))
        self.bg(lambda: self.api.call("GET", "/config"), ok)

    def edit_setting(self, _e=None):
        sel = self.tree.selection()
        if not sel:
            return
        it = self.settings.get(sel[0])
        if not it:
            return
        w = tk.Toplevel(self.root)
        w.title("설정 바꾸기")
        w.transient(self.root)
        ttk.Label(w, text=f"{it['key']}\n{it['desc']}", padding=10, justify=tk.LEFT).pack(anchor="w")
        v = tk.StringVar(value=it["value"])
        if it.get("choices") or it["kind"] == "bool":
            ch = it.get("choices") or ["true", "false"]
            ent = ttk.Combobox(w, textvariable=v, values=ch, width=40)
        else:
            ent = ttk.Entry(w, textvariable=v, width=44)
        ent.pack(padx=10, fill=tk.X)
        ent.focus_set()

        def save(_e=None):
            w.destroy()
            self.post("/config", {"key": it["key"], "value": v.get()}, after=self.load_settings)
        bb = ttk.Frame(w, padding=10)
        bb.pack(fill=tk.X)
        ttk.Button(bb, text="저장", command=save).pack(side=tk.RIGHT)
        ttk.Button(bb, text="취소", command=w.destroy).pack(side=tk.RIGHT, padx=6)
        w.bind("<Return>", save)
        w.bind("<Escape>", lambda e: w.destroy())

    # ------------------------------------------------------------ 탭: 화면
    def _tab_screen(self):
        f = ttk.Frame(self.nb, padding=6)
        self.nb.add(f, text="  화면  ")
        bar = ttk.Frame(f)
        bar.pack(fill=tk.X)
        ttk.Button(bar, text="가상머신 화면 보기", command=self.load_screen).pack(side=tk.LEFT)
        self.auto_shot = tk.BooleanVar(value=False)
        ttk.Checkbutton(bar, text="10초마다", variable=self.auto_shot, command=self.screen_tick).pack(side=tk.LEFT, padx=8)
        self.shot_label = ttk.Label(bar, text="", foreground="#666")
        self.shot_label.pack(side=tk.LEFT, padx=8)
        self.canvas = tk.Canvas(f, bg="#222", highlightthickness=0)
        self.canvas.pack(fill=tk.BOTH, expand=True, pady=(6, 0))

    def load_screen(self):
        if not self.connected:
            messagebox.showwarning("연결", "먼저 가상머신에 연결하세요.")
            return
        w = max(400, self.canvas.winfo_width())

        def ok(png):
            try:
                self.shot = tk.PhotoImage(data=png)          # Tk 8.6 은 PNG 를 바로 읽음
            except tk.TclError as e:
                self.shot_label.configure(text=f"그림 표시 실패: {e}")
                return
            self.canvas.delete("all")
            self.canvas.create_image(0, 0, image=self.shot, anchor="nw")
            self.shot_label.configure(text=time.strftime("%H:%M:%S 화면"))
        self.bg(lambda: self.api.call("GET", f"/screen?w={w}", timeout=20, raw=True), ok,
                lambda e: self.shot_label.configure(text=f"화면 못 받음: {e}"))

    def screen_tick(self):
        if getattr(self, "_shot_loop", False):          # 이미 돌고 있음 (체크를 껐다 켬)
            return
        if self.auto_shot.get():
            self._shot_loop = True

            def loop():
                if not self.auto_shot.get():
                    self._shot_loop = False
                    return
                if self.connected and self.nb.index("current") == 3:
                    self.load_screen()
                self.root.after(10000, loop)
            loop()


def main():
    root = tk.Tk()
    RemoteApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
