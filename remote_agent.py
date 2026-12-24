"""원격 에이전트: 가상머신(영웅문·알림이 도는 Windows) 안에서 돌며, 실제 PC 의 원격 제어판(remote_gui.py)
명령을 받는다. 같은 PC 안의 가상 네트워크(호스트 ↔ 가상머신)만 쓰므로 회사 방화벽·인터넷과 상관없음.

  remote_agent.bat            (가상머신에서, 관리자 권한으로 자동 실행)
  remote_agent_setup.bat      (가상머신에서 한 번: 방화벽 포트 열기 + 로그인 때 자동 시작)

config.yaml
  remote:
    port: 8765        # 받을 포트
    token: ""         # 비밀 열쇠. 비우면 처음 켤 때 만들어 저장 (원격 제어판에 같은 값 입력)

HTTP (모든 요청에 X-Token 헤더 필요, 응답은 JSON)
  GET  /status                    알림·영웅문·작업 상태
  POST /alert/start|stop|restart  start = 영웅문 자동 로그인 → 알림 시작 (제어판 F5 와 같음)
  POST /job  {"name":..,"args":[..]}  login / full_test / check / test_run / condition / windows / slack_test
  POST /job/stop
  GET  /log?name=alert|job|autostart|console&pos=N   N 바이트부터 새 내용 (pos 없으면 끝 부분)
  GET  /config                    설정 목록(설정 탭과 같은 키)
  POST /config {"key":..,"value":..}
  GET  /alerts                    오늘 보낸 알림
  GET  /screen?w=1600             화면 그림(PNG, 가로 w 로 줄임)
추가 설치 없음 (표준 라이브러리 + 기존 모듈).
"""
from __future__ import annotations

import gui  # noqa: F401  (dpi 먼저, 제어판과 같은 도우미 함수 재사용)

import datetime as dt
import hmac
import io
import json
import logging
import os
import re
import secrets
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from gui import (BASE, NEW_GROUP, NO_WINDOW, PY, SETTINGS, WIN, fmt_val, get_val, hero_state, kill_tree,
                 load_cfg, read_pid, root_dir, set_config, show_val)

VERSION = 1
DEFAULT_PORT = 8765
log = logging.getLogger("remote")

# 원격에서 실행할 수 있는 작업: 이름 → (제목, 스크립트, 고정 인자, 받는 옵션)
TEST_OPTS = {"--max": r"\d{1,4}", "--no-send": None, "--source": r"[a-z,]{1,40}", "--codes": r"[0-9A-Za-z,]{1,400}",
             "--bar": r"\d{4}", "--follow": None, "--db-day": r"\d{4}-\d{2}-\d{2}"}
JOBS = {
    "login": ("영웅문 로그인", "autostart.py", ["login"], {}),
    "windows": ("열린 창 목록", "autostart.py", ["windows"], {}),
    "full_test": ("전체 흐름 시험", "full_test.py", [], dict(TEST_OPTS, **{"--at": r"\d{1,2}:\d{2}"})),
    "check": ("창·모니터 점검", "full_test.py", ["--check"], {"--no-send": None}),
    "test_run": ("한 바퀴 시험", "test_run.py", [], TEST_OPTS),
    "condition": ("조건검색 읽기", "condition_list.py", [], {}),
    "slack_test": ("Slack 시험", "slack_notify.py", [], {}),
}
LOGS = {"alert": "alert.log", "job": "remote_job.log", "autostart": "autostart.log",
        "console": "alert_console.log", "full_test": "full_test.log"}


def check_args(name: str, args: list) -> list[str]:
    """허용한 옵션·값 모양만 통과 (아무 명령이나 실행되지 않게)."""
    allowed = JOBS[name][3]
    out: list[str] = []
    i = 0
    args = [str(a) for a in (args or [])]
    while i < len(args):
        a = args[i]
        if a not in allowed:
            raise ValueError(f"허용되지 않은 옵션: {a}")
        pat = allowed[a]
        if pat is None:
            out.append(a)
            i += 1
            continue
        if i + 1 >= len(args) or not re.fullmatch(pat, args[i + 1]):
            raise ValueError(f"{a} 값 형식이 틀림")
        out += [a, args[i + 1]]
        i += 2
    return out


class Agent:
    def __init__(self):
        self.lock = threading.Lock()
        self.job: subprocess.Popen | None = None
        self.job_name = ""
        self.job_started = 0.0
        self.job_rc: int | None = None
        self.last_msg = ""

    # -------------------------------------------------------- 작업
    def job_running(self) -> bool:
        return bool(self.job and self.job.poll() is None)

    def run_job(self, name: str, args: list | None = None, then=None) -> str:
        with self.lock:
            if self.job_running():
                raise RuntimeError(f"'{self.job_name}' 이(가) 아직 실행 중입니다. 끝나거나 [작업 중지] 뒤에 다시.")
            title, script, fixed, _ = JOBS[name]
            a = fixed + check_args(name, args or [])
            root = root_dir()
            root.mkdir(parents=True, exist_ok=True)
            fh = open(root / LOGS["job"], "a", encoding="utf-8")
            fh.write(f"\n===== {title}  ({dt.datetime.now():%H:%M:%S})  python {script} {' '.join(a)}\n")
            fh.flush()
            env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
            self.job = subprocess.Popen([PY, "-u", str(BASE / script), *a], cwd=str(BASE), stdout=fh,
                                        stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, env=env,
                                        creationflags=NO_WINDOW)
            fh.close()
            self.job_name, self.job_started, self.job_rc = title, time.time(), None
            log.info("작업 시작: %s %s", title, a)
            threading.Thread(target=self._wait, args=(self.job, title, then), daemon=True).start()
            return title

    def _wait(self, p: subprocess.Popen, title: str, then):
        rc = p.wait()
        took = time.time() - self.job_started
        self.job_rc = rc
        try:
            with open(root_dir() / LOGS["job"], "a", encoding="utf-8") as fh:
                fh.write(f"===== 끝: {title} (종료 코드 {rc}, {took:.0f}초)\n")
        except OSError:
            pass
        log.info("작업 끝: %s rc=%s", title, rc)
        if then:
            try:
                then(rc)
            except Exception as e:
                log.exception("작업 뒤 처리 실패: %s", e)

    def stop_job(self) -> str:
        if not self.job_running():
            return "실행 중인 작업이 없습니다."
        kill_tree(self.job.pid)
        try:
            with open(root_dir() / LOGS["job"], "a", encoding="utf-8") as fh:
                fh.write(f"\n[중지] {self.job_name}\n")
        except OSError:
            pass
        return f"작업 중지: {self.job_name}"

    # -------------------------------------------------------- 알림
    def start_alert_now(self) -> str:
        if read_pid("alert.pid"):
            return "알림은 이미 실행 중입니다."
        root = root_dir()
        root.mkdir(parents=True, exist_ok=True)
        if not WIN:
            return "(Windows 에서만 실행)"
        con = open(root / LOGS["console"], "a", encoding="utf-8")
        con.write(f"\n===== {dt.datetime.now():%Y-%m-%d %H:%M:%S} 원격 제어판에서 시작\n")
        con.flush()
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
        subprocess.Popen([PY, "-u", str(BASE / "alert.py")], cwd=str(BASE), stdout=con, stderr=subprocess.STDOUT,
                         stdin=subprocess.DEVNULL, env=env, creationflags=NO_WINDOW | NEW_GROUP)
        con.close()
        log.info("알림 시작")
        return "알림 시작"

    def start_alert(self) -> str:
        """영웅문 자동 로그인(이미 돼 있으면 건너뜀) → 성공하면 알림 시작 (제어판 F5 와 같은 흐름)."""
        if read_pid("alert.pid"):
            return "알림은 이미 실행 중입니다."

        def after(rc):
            if rc == 0:
                self.last_msg = self.start_alert_now()
            else:
                self.last_msg = "로그인 실패라 알림은 시작하지 않았습니다 (autostart.log 확인)."
                with open(root_dir() / LOGS["job"], "a", encoding="utf-8") as fh:
                    fh.write(self.last_msg + "\n")
        self.run_job("login", then=after)
        return "영웅문 로그인 → 알림 시작"

    def stop_alert(self) -> str:
        pid = read_pid("alert.pid")
        if not pid:
            return "알림이 실행 중이 아닙니다."
        kill_tree(pid)
        (root_dir() / "alert.pid").unlink(missing_ok=True)
        log.info("알림 중지 PID %s", pid)
        return f"알림 중지 (PID {pid})"

    def restart_alert(self) -> str:
        self.stop_alert()
        time.sleep(2)
        return self.start_alert_now()

    # -------------------------------------------------------- 조회
    def status(self) -> dict:
        try:
            cfg = load_cfg()
        except Exception:
            cfg = {}
        try:
            hero = hero_state(cfg)
        except Exception as e:
            hero = f"확인 실패 ({e})"
        running = self.job_running()
        return {"version": VERSION, "time": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "host": socket.gethostname(), "alert_pid": read_pid("alert.pid"), "hero": hero,
                "job": self.job_name, "job_running": running,
                "job_secs": int(time.time() - self.job_started) if running else None,
                "job_rc": None if running else self.job_rc, "message": self.last_msg}

    @staticmethod
    def read_log(name: str, pos: int | None, limit: int = 200_000) -> dict:
        if name not in LOGS:
            raise ValueError("로그 이름")
        p = root_dir() / LOGS[name]
        if not p.exists():
            return {"pos": 0, "size": 0, "text": "", "reset": pos is None}
        size = p.stat().st_size
        reset = pos is None or pos < 0 or pos > size        # 처음이거나 파일이 새로 만들어짐 → 끝 부분부터
        start = max(0, size - 6000) if reset else pos
        start = max(start, size - limit)
        with open(p, "rb") as fh:
            fh.seek(start)
            data = fh.read(size - start)
        if reset and start:                                 # 잘린 첫 줄 버림
            skip = data.find(b"\n") + 1
            data, start = data[skip:], start + skip
        cut = data.rfind(b"\n") + 1                         # 줄 끝까지만 (반쪽 줄은 다음에)
        return {"pos": start + cut, "size": size, "text": data[:cut].decode("utf-8", errors="replace"),
                "reset": reset}

    @staticmethod
    def config_list() -> list[dict]:
        cfg = load_cfg()
        return [{"key": k, "kind": kind, "desc": desc, "choices": ch if isinstance(ch, list) else None,
                 "value": show_val(get_val(cfg, k))} for k, kind, desc, ch in SETTINGS]

    def config_set(self, key: str, value: str) -> str:
        spec = next((s for s in SETTINGS if s[0] == key), None)
        if not spec:
            raise ValueError(f"바꿀 수 없는 키: {key}")
        v = fmt_val(spec[1], value)
        cfg_path = BASE / "config.yaml"
        before = cfg_path.read_text(encoding="utf-8")
        set_config(key, v)
        try:
            load_cfg()
        except Exception as e:
            cfg_path.write_text(before, encoding="utf-8")
            raise ValueError(f"설정 파일 문법 오류라 되돌림: {e}")
        shown = "(가림)" if key.endswith("token") else v
        log.info("설정 %s = %s", key, shown)
        msg = f"{key} = {shown} 저장"
        if read_pid("alert.pid"):
            msg += " (알림이 돌고 있으면 재시작해야 적용)"
        return msg

    @staticmethod
    def alerts() -> list[str]:
        p = root_dir() / "alerts" / "sent.json"
        if not p.exists():
            return []
        data = json.loads(p.read_text(encoding="utf-8")).get(dt.date.today().isoformat()) or {}
        rows = []
        for code, ents in data.items():
            if code == "_notes":
                continue
            for e in ents if isinstance(ents, list) else [ents]:
                rows.append(f"{str(e.get('sent_at', ''))[11:16]}  {code} {e.get('name', '')}  "
                            f"패턴 {e.get('pattern', '')}  {e.get('bar_no', '')}봉째  "
                            f"{e.get('price', '')} {e.get('pct', '')}")
        return sorted(rows)

    @staticmethod
    def screen(width: int) -> bytes:
        from PIL import ImageGrab
        img = ImageGrab.grab(all_screens=True)
        if width and img.width > width:
            img = img.resize((width, round(img.height * width / img.width)))
        b = io.BytesIO()
        img.save(b, "PNG", optimize=False)
        return b.getvalue()


class Handler(BaseHTTPRequestHandler):
    agent: Agent = None          # type: ignore[assignment]
    token: str = ""
    server_version = "HeroRemote/1"

    def log_message(self, fmt, *args):     # 기본 stderr 출력 대신 로그 (DEBUG)
        log.debug("%s %s", self.client_address[0], fmt % args)

    def _send(self, code: int, obj=None, body: bytes | None = None, ctype="application/json; charset=utf-8"):
        if body is None:
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _auth(self) -> bool:
        got = self.headers.get("X-Token", "")
        if self.token and hmac.compare_digest(got.encode(), self.token.encode()):
            return True
        log.warning("토큰 틀림: %s %s", self.client_address[0], self.path)
        time.sleep(1)                       # 마구 대입 늦추기
        self._send(401, {"error": "토큰이 틀립니다 (가상머신 config.yaml 의 remote.token 과 같게)"})
        return False

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if n > 100_000:
            raise ValueError("요청이 너무 큼")
        raw = self.rfile.read(n) if n else b"{}"
        return json.loads(raw.decode("utf-8") or "{}")

    def do_GET(self):
        if not self._auth():
            return
        u = urlparse(self.path)
        q = {k: v[-1] for k, v in parse_qs(u.query).items()}
        a = self.agent
        try:
            if u.path == "/status":
                self._send(200, a.status())
            elif u.path == "/log":
                pos = int(q["pos"]) if q.get("pos", "") not in ("", None) else None
                self._send(200, a.read_log(q.get("name", "alert"), pos))
            elif u.path == "/config":
                self._send(200, {"items": a.config_list()})
            elif u.path == "/alerts":
                self._send(200, {"rows": a.alerts()})
            elif u.path == "/screen":
                w = int(q.get("w") or 1600)
                self._send(200, body=a.screen(max(200, min(w, 4000))), ctype="image/png")
            else:
                self._send(404, {"error": "없는 주소"})
        except Exception as e:
            log.warning("GET %s 실패: %s", u.path, e)
            self._send(400, {"error": str(e)})

    def do_POST(self):
        if not self._auth():
            return
        path = urlparse(self.path).path
        a = self.agent
        try:
            body = self._body()
            if path == "/alert/start":
                msg = a.start_alert()
            elif path == "/alert/start_now":
                msg = a.start_alert_now()
            elif path == "/alert/stop":
                msg = a.stop_alert()
            elif path == "/alert/restart":
                msg = a.restart_alert()
            elif path == "/job":
                name = body.get("name", "")
                if name not in JOBS:
                    raise ValueError(f"없는 작업: {name}")
                msg = a.run_job(name, body.get("args") or []) + " 시작"
            elif path == "/job/stop":
                msg = a.stop_job()
            elif path == "/config":
                msg = a.config_set(str(body.get("key", "")), str(body.get("value", "")))
            else:
                self._send(404, {"error": "없는 주소"})
                return
            a.last_msg = msg
            self._send(200, {"ok": True, "message": msg})
        except Exception as e:
            log.warning("POST %s 실패: %s", path, e)
            self._send(400, {"error": str(e)})


def ensure_token(cfg: dict) -> str:
    tok = str(get_val(cfg, "remote.token") or "").strip()
    if tok:
        return tok
    tok = secrets.token_urlsafe(12)
    set_config("remote.token", f'"{tok}"')
    return tok


def local_ips() -> list[str]:
    ips: set[str] = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))          # 실제로 보내지 않음, 기본 경로의 내 주소만 확인
        ips.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    return sorted(i for i in ips if not i.startswith("127."))


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    import argparse
    ap = argparse.ArgumentParser(description="원격 에이전트 (가상머신 안에서)")
    ap.add_argument("--port", type=int)
    ap.add_argument("--bind", default=None, help="받을 주소 (기본 0.0.0.0 = 모든 네트워크)")
    args = ap.parse_args()

    cfg = load_cfg()
    root = root_dir(cfg)
    root.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.FileHandler(root / "remote_agent.log", encoding="utf-8"),
                                  logging.StreamHandler(sys.stdout)])
    port = args.port or int(get_val(cfg, "remote.port") or DEFAULT_PORT)
    bind = args.bind or str(get_val(cfg, "remote.bind") or "0.0.0.0")
    Handler.agent = Agent()
    Handler.token = ensure_token(cfg)
    try:
        srv = ThreadingHTTPServer((bind, port), Handler)
    except OSError as e:
        log.error("포트 %s 를 열 수 없음: %s (이미 에이전트가 돌고 있나요?)", port, e)
        sys.exit(1)
    srv.daemon_threads = True
    (root / "remote_agent.pid").write_text(str(os.getpid()))
    gui_admin = gui.is_admin()
    print("=" * 60)
    print(" 원격 에이전트 실행 중 (이 창을 닫으면 원격 제어가 끊깁니다)")
    print(f"  이 가상머신 주소 : {', '.join(local_ips()) or '(ipconfig 로 확인)'}")
    print(f"  포트             : {port}")
    print(f"  토큰             : {Handler.token}")
    print("  → 실제 PC 의 remote_gui.bat 에 주소·포트·토큰을 넣고 [연결]")
    if not gui_admin:
        print("  ⚠ 관리자 권한이 아닙니다: 영웅문 클릭이 막힐 수 있어요 (remote_agent.bat 으로 실행)")
    print("=" * 60)
    log.info("원격 에이전트 시작 %s:%s", bind, port)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
