"""디스코드 명령봇: 원격 화면 없이 디스코드 채팅으로 이 PC(클라우드 VM)의 알림 프로그램을 제어.

추가 설치 없음(urllib). 디스코드 채널을 몇 초마다 읽어(REST) '!명령' 을 실행하고 답합니다.
명령은 config.yaml discord_bot.allowed_user_ids 에 적은 사용자만 쓸 수 있습니다.

  python discord_bot.py        봇 실행 (discord_bot.bat, autostart_on.bat 이 로그인 때 자동 실행 등록)

명령 (!도움 으로 목록):
  !상태            알림 프로그램·영웅문 실행 여부, 오늘 알림 수
  !시작 / !중지 / !재시작   알림 프로그램(alert.py)
  !시험 [종목수]   test_run (장 마감 뒤 한 바퀴 시험, [시험] 알림)
  !전체시험 [종목수]  full_test (영웅문 로그인 → 조건검색·차트 창 열기 → 판정·알림, 시간 무관)
  !점검            full_test --check (창 열기·모니터 점검만)
  !화면            지금 PC 화면 캡처를 보냄
  !로그 [줄수]     alert.log 마지막 줄
  !알림            오늘 보낸 알림 목록
  !설정            바꿀 수 있는 설정값 보기
  !설정 이름 값    설정 바꾸기 (예: !설정 surge_max_pct 8) → 알림 프로그램이 돌고 있으면 재시작
  !재로그인        영웅문 접속 점검·재로그인 (autostart check 와 같음)
  !업데이트        git pull 후 알림 프로그램 재시작
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))

import market_days  # noqa: E402
from capture import load_config  # noqa: E402
from discord_notify import API, UA, Discord  # noqa: E402

log = logging.getLogger("discord_bot")
CFG_PATH = BASE / "config.yaml"
PY = sys.executable or "python"

# !설정 으로 바꿀 수 있는 값: 이름 → (종류, 설명)
SETTABLE = {
    "surge_max_pct": ("num", "알림 중단 상승률 %"),
    "surge_bars": ("int", "패턴 뒤 알림 봉 수"),
    "cyan_min": ("num", "하늘색 두께 기준 (0~1)"),
    "blue_bottom_min": ("num", "파란 선 바닥 기준 (0~1)"),
    "alert_threshold": ("num", "모델 점수 기준 (비우면 학습값)"),
    "stock_source": ("word", "운영 종목 출처: watchlist / condition / both / db / fixed(관심종목) / star(검색기 찜) / condition,db,fixed"),
    "test_stock_source": ("word", "시험 종목 출처 (비우면 운영과 같음)"),
    "notify.channels": ("list", "알림 채널 (예: slack,discord)"),
    "condition.read_time": ("time", "조건검색 읽는 시각 (HH:MM)"),
    "condition.max_stocks": ("int", "최대 종목 수 (0=전부)"),
    "alert.end_time": ("time", "알림 끝내는 시각 (HH:MM)"),
    "condition.total_max": ("int", "조건식 합친 하루 판정 종목 수 (기본 50, 0=제한 없음)"),
    "condition.use_second": ("bool", "첫 조건식 종목이 모자라면 두 번째 조건식으로 채움"),
    "db.enabled": ("bool", "알림 DB 기록 (true/false)"),
}


# ------------------------------------------------------------------ 디스코드 REST
class Bot:
    def __init__(self, cfg: dict):
        d = cfg.get("discord") or {}
        b = cfg.get("discord_bot") or {}
        self.token = os.environ.get("DISCORD_BOT_TOKEN") or d.get("bot_token") or ""
        self.channel = str(os.environ.get("DISCORD_COMMAND_CHANNEL_ID") or b.get("channel_id")
                           or os.environ.get("DISCORD_CHANNEL_ID") or d.get("channel_id") or "")
        self.allowed = {str(x).strip() for x in (b.get("allowed_user_ids") or []) if str(x).strip()}
        self.poll = float(b.get("poll_seconds", 3))
        if not self.token or not self.channel:
            raise SystemExit("config.yaml 의 discord.bot_token 과 discord_bot.channel_id(또는 discord.channel_id)를 채우세요.")
        if not self.allowed:
            raise SystemExit("config.yaml 의 discord_bot.allowed_user_ids 에 본인 디스코드 사용자 ID 를 넣으세요 "
                             "(아무나 명령하지 못하게). 내 프로필 우클릭 > 사용자 ID 복사.")
        self.out = Discord(self.token, self.channel)
        self.me = ""
        self.busy = None

    def _get(self, path: str):
        req = urllib.request.Request(API + path, headers={"Authorization": f"Bot {self.token}", "User-Agent": UA})
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode("utf-8"))

    def say(self, text: str, image: Path | None = None):
        for i in range(0, max(len(text), 1), 1900):       # 2000자 제한
            try:
                self.out.send(text[i:i + 1900], image if i == 0 else None)
            except Exception as e:
                log.error("답장 실패: %s", e)

    def run(self):
        self.me = self._get("/users/@me")["id"]
        msgs = self._get(f"/channels/{self.channel}/messages?limit=1")
        last = msgs[0]["id"] if msgs else "0"            # 봇 켜기 전 글은 무시
        self.say(f"🤖 명령봇 시작 ({dt.datetime.now():%m-%d %H:%M}). `!도움` 으로 명령 목록")
        log.info("명령봇 시작 (채널 %s)", self.channel)
        while True:
            try:
                new = self._get(f"/channels/{self.channel}/messages?after={last}&limit=20")
                for m in sorted(new, key=lambda m: int(m["id"])):
                    last = m["id"]
                    self.handle(m)
            except urllib.error.HTTPError as e:
                log.warning("디스코드 읽기 실패 HTTP %s", e.code)
                time.sleep(30 if e.code == 429 else 10)
                if e.code in (401, 403):
                    log.error("토큰·권한 문제 (README 13장). 봇에 '메시지 기록 보기' 권한과 Message Content Intent 가 필요합니다.")
            except Exception as e:
                log.warning("디스코드 읽기 오류: %s", e)
                time.sleep(10)
            time.sleep(self.poll)

    def handle(self, m: dict):
        author = (m.get("author") or {})
        text = (m.get("content") or "").strip()
        if author.get("id") == self.me or author.get("bot") or not text.startswith("!"):
            return
        if author.get("id") not in self.allowed:
            log.warning("허용 안 된 사용자 %s 의 명령 무시: %s", author.get("id"), text[:40])
            return
        cmd, *args = text[1:].split()
        log.info("명령: %s %s", cmd, args)
        fn = COMMANDS.get(cmd.lower())
        if not fn:
            self.say(f"모르는 명령 `{cmd}`. `!도움` 을 보세요.")
            return
        def go():
            try:
                fn(self, args)
            except Exception as e:
                log.exception("명령 실패")
                self.say(f"❌ `{cmd}` 실패: {e}")
        if fn in LONG:                                   # 오래 걸리는 명령은 따로 돌려 봇은 계속 답함
            if self.busy and self.busy.is_alive():
                self.say("앞 명령(시험·재로그인)이 아직 진행 중입니다.")
                return
            self.busy = threading.Thread(target=go, daemon=True)
            self.busy.start()
        else:
            go()


# ------------------------------------------------------------------ 알림 프로그램 관리
def root_dir() -> Path:
    return BASE / (load_config(CFG_PATH).get("output_dir") or "captures")


def alert_pid() -> int | None:
    p = root_dir() / "alert.pid"
    if not p.exists():
        return None
    try:
        pid = int(p.read_text().strip())
    except ValueError:
        return None
    r = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True,
                       encoding="cp949", errors="replace")
    return pid if str(pid) in r.stdout else None


def start_alert() -> str:
    if alert_pid():
        return "이미 실행 중"
    flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
    subprocess.Popen([PY, str(BASE / "alert.py")], cwd=str(BASE), creationflags=flags)
    for _ in range(20):
        time.sleep(1)
        if alert_pid():
            return "시작함"
    return "시작 명령은 보냈지만 아직 확인 안 됨 (!로그 로 확인)"


def stop_alert() -> str:
    pid = alert_pid()
    if not pid:
        return "실행 중이 아님"
    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
    (root_dir() / "alert.pid").unlink(missing_ok=True)
    return "중지함"


def market_busy(cfg: dict) -> bool:
    now = dt.datetime.now()
    hm = now.strftime("%H:%M")
    return market_days.is_open(now.date(), cfg) and str(cfg.get("market_open", "09:00")) <= hm <= str(cfg.get("market_close", "15:30"))


def today_alerts() -> list[str]:
    p = root_dir() / "alerts" / "sent.json"
    if not p.exists():
        return []
    data = json.loads(p.read_text(encoding="utf-8")).get(dt.date.today().isoformat()) or {}
    out = []
    for code, ents in data.items():
        if code == "_notes":
            continue
        for e in ents if isinstance(ents, list) else [ents]:
            out.append(f"{code} 패턴 {e.get('pattern', '')} {e.get('bar_no', '')}봉째 "
                       f"{str(e.get('sent_at', ''))[11:16]} {e.get('price', '')} {e.get('pct', '')}".strip())
    return out


# ------------------------------------------------------------------ config.yaml 한 줄 바꾸기 (주석 유지)
def fmt_value(kind: str, v: str) -> str:
    if kind == "num":
        return str(float(v))
    if kind == "int":
        return str(int(v))
    if kind == "bool":
        if v.lower() not in ("true", "false"):
            raise ValueError("true 또는 false")
        return v.lower()
    if kind == "time":
        if not re.fullmatch(r"\d{1,2}:\d{2}", v):
            raise ValueError("HH:MM 형식")
        return f'"{v}"'
    if kind == "list":
        return "[" + ", ".join(x.strip() for x in v.split(",") if x.strip()) + "]"
    if not re.fullmatch(r"[A-Za-z_][A-Za-z_,]*", v):
        raise ValueError("영문 단어")
    return v


def set_config(key: str, value: str) -> None:
    lines = CFG_PATH.read_text(encoding="utf-8").splitlines()
    if "." in key:
        sec, sub = key.split(".", 1)
        start = next((i for i, l in enumerate(lines) if re.match(rf"^{sec}:\s*(#.*)?$", l)), None)
        if start is None:
            lines += ["", f"{sec}:", f"  {sub}: {value}"]
        else:
            end = next((i for i in range(start + 1, len(lines))
                        if lines[i].strip() and not lines[i].startswith((" ", "\t", "#"))), len(lines))
            idx = next((i for i in range(start + 1, end) if re.match(rf"^\s+{sub}:", lines[i])), None)
            if idx is None:
                lines.insert(start + 1, f"  {sub}: {value}")
            else:
                lines[idx] = _replace_val(lines[idx], value)
    else:
        idx = next((i for i, l in enumerate(lines) if re.match(rf"^{key}:", l)), None)
        if idx is None:
            lines.append(f"{key}: {value}")
        else:
            lines[idx] = _replace_val(lines[idx], value)
    CFG_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _replace_val(line: str, value: str) -> str:
    m = re.match(r"^(\s*[\w.]+:\s*)(.*?)(\s+#.*)?$", line)
    return f"{m.group(1)}{value}{m.group(3) or ''}" if m else line


def get_config(cfg: dict, key: str):
    v = cfg
    for k in key.split("."):
        v = (v or {}).get(k) if isinstance(v, dict) else None
    return v


# ------------------------------------------------------------------ 명령
def c_help(bot, args):
    bot.say(__doc__.split("명령 (!도움 으로 목록):")[1].strip().replace("  !", "!"))


def c_status(bot, args):
    cfg = load_config(CFG_PATH)
    pid = alert_pid()
    try:
        import win
        hero = "로그인됨 (차트 창 있음)" if win.find_chart_window(cfg["window_keyword"]) else "차트 창 없음"
        import autostart
        msg = autostart.disconnected(cfg)
        if msg:
            hero += f", 끊김 안내 창: {msg}"
    except Exception as e:
        hero = f"확인 실패 ({e})"
    n = len(today_alerts())
    cond = root_dir() / f"condition_{dt.date.today().isoformat()}.txt"
    bot.say(f"📊 상태 {dt.datetime.now():%m-%d %H:%M}\n"
            f"• 알림 프로그램: {'실행 중 (PID ' + str(pid) + ')' if pid else '꺼짐'}\n"
            f"• 영웅문: {hero}\n"
            f"• 오늘 조건검색 목록: {'읽음' if cond.exists() else '아직'}\n"
            f"• 오늘 알림: {n}건")


def c_start(bot, args):
    bot.say("▶ 알림 프로그램: " + start_alert())


def c_stop(bot, args):
    bot.say("⏹ 알림 프로그램: " + stop_alert())


def c_restart(bot, args):
    stop_alert()
    time.sleep(2)
    bot.say("🔁 알림 프로그램: " + start_alert())


def c_test(bot, args):
    cfg = load_config(CFG_PATH)
    if alert_pid() and market_busy(cfg):
        bot.say("장중에 알림 프로그램이 돌고 있어 시험하지 않습니다 (화면을 같이 씁니다). `!중지` 뒤에 하세요.")
        return
    n = args[0] if args and args[0].isdigit() else "0"
    bot.say(f"🧪 시험 시작 ({'전 종목' if n == '0' else n + '종목'}). 끝나면 요약이 옵니다.")
    r = subprocess.run([PY, str(BASE / "test_run.py"), "--max", n], cwd=str(BASE), capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=3600)
    tail = "\n".join((r.stdout or "").strip().splitlines()[-15:])
    bot.say(f"시험 끝 (코드 {r.returncode})\n```\n{tail[-1700:]}\n```")


def c_full(bot, args, check=False):
    cfg = load_config(CFG_PATH)
    if alert_pid() and market_busy(cfg):
        bot.say("장중에 알림 프로그램이 돌고 있어 시험하지 않습니다 (화면을 같이 씁니다). `!중지` 뒤에 하세요.")
        return
    n = args[0] if args and args[0].isdigit() else "0"
    cmd = [PY, str(BASE / "full_test.py")] + (["--check"] if check else ["--max", n])
    bot.say("🧪 " + ("점검" if check else "전체 흐름 시험") + " 시작. 끝나면 결과가 옵니다.")
    r = subprocess.run(cmd, cwd=str(BASE), capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=5400)
    tail = "\n".join((r.stdout or "").strip().splitlines()[-20:])
    bot.say(f"끝 (코드 {r.returncode})\n```\n{tail[-1700:]}\n```")


def c_check(bot, args):
    c_full(bot, args, check=True)


def c_screen(bot, args):
    from PIL import ImageGrab
    p = root_dir() / "bot_screen.png"
    img = ImageGrab.grab(all_screens=True)
    img.thumbnail((1920, 1920))
    img.save(p)
    bot.say(f"🖥 화면 {img.width}x{img.height}", p)


def c_log(bot, args):
    n = int(args[0]) if args and args[0].isdigit() else 20
    p = root_dir() / "alert.log"
    if not p.exists():
        bot.say("alert.log 가 아직 없습니다.")
        return
    lines = p.read_text(encoding="utf-8", errors="replace").splitlines()[-min(n, 60):]
    bot.say("```\n" + "\n".join(lines)[-1800:] + "\n```")


def c_alerts(bot, args):
    a = today_alerts()
    bot.say("📨 오늘 알림\n" + ("\n".join(a[-40:]) if a else "없음"))


def c_config(bot, args):
    cfg = load_config(CFG_PATH)
    if not args:
        bot.say("⚙ 설정 (바꾸기: `!설정 이름 값`)\n" + "\n".join(
            f"• `{k}` = {get_config(cfg, k)}  — {d}" for k, (_, d) in SETTABLE.items()))
        return
    if len(args) < 2 or args[0] not in SETTABLE:
        bot.say("사용법: `!설정 이름 값`. 바꿀 수 있는 이름은 `!설정` 으로 보세요.")
        return
    key, raw = args[0], " ".join(args[1:])
    try:
        val = fmt_value(SETTABLE[key][0], raw)
    except ValueError as e:
        bot.say(f"값이 이상합니다 ({e}).")
        return
    old = get_config(cfg, key)
    set_config(key, val)
    load_config(CFG_PATH)                         # 문법 확인
    msg = f"✅ `{key}`: {old} → {get_config(load_config(CFG_PATH), key)}"
    if alert_pid():
        stop_alert()
        time.sleep(2)
        msg += f"\n알림 프로그램 재시작: {start_alert()}"
    bot.say(msg)


def c_relogin(bot, args):
    bot.say("🔄 영웅문 접속 점검 중... (몇 분 걸릴 수 있음)")
    import autostart
    ok = autostart.ensure_login(load_config(CFG_PATH), "디스코드 명령")
    bot.say("영웅문: " + ("정상/재로그인 성공" if ok else "❌ 재로그인 실패 (`!화면` 으로 확인)"))


def c_update(bot, args):
    r = subprocess.run(["git", "pull", "--ff-only"], cwd=str(BASE), capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    out = (r.stdout + r.stderr).strip()[-1500:]
    msg = f"⬇ git pull (코드 {r.returncode})\n```\n{out}\n```"
    if r.returncode == 0 and alert_pid():
        stop_alert()
        time.sleep(2)
        msg += f"\n알림 프로그램 재시작: {start_alert()}"
    msg += "\n명령봇 자체를 새 코드로 바꾸려면 PC를 다시 켜거나 `!봇재시작`."
    bot.say(msg)


def c_bot_restart(bot, args):
    bot.say("🤖 명령봇을 다시 시작합니다.")
    flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
    subprocess.Popen([PY, str(BASE / "discord_bot.py")], cwd=str(BASE), creationflags=flags)
    os._exit(0)


COMMANDS = {
    "도움": c_help, "help": c_help,
    "상태": c_status, "status": c_status,
    "시작": c_start, "start": c_start,
    "중지": c_stop, "stop": c_stop,
    "재시작": c_restart, "restart": c_restart,
    "시험": c_test, "test": c_test,
    "전체시험": c_full, "fulltest": c_full,
    "점검": c_check, "check": c_check,
    "화면": c_screen, "screen": c_screen,
    "로그": c_log, "log": c_log,
    "알림": c_alerts, "alerts": c_alerts,
    "설정": c_config, "config": c_config,
    "재로그인": c_relogin, "relogin": c_relogin,
    "업데이트": c_update, "update": c_update,
    "봇재시작": c_bot_restart,
}

LONG = {c_test, c_relogin, c_full, c_check}


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    root = root_dir()
    root.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.StreamHandler(sys.stdout),
                                  logging.FileHandler(root / "discord_bot.log", encoding="utf-8")])
    pid_file = root / "discord_bot.pid"          # 제어판(gui.py)이 실행 여부·중지에 씀
    pid_file.write_text(str(os.getpid()), encoding="utf-8")
    import atexit
    atexit.register(lambda: pid_file.unlink(missing_ok=True))
    Bot(load_config(CFG_PATH)).run()


if __name__ == "__main__":
    main()
