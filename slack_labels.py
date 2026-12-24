"""슬랙 알림에 누른 👍/👎 를 학습용 라벨(captures/labels.csv)로 모은다.

  python slack_labels.py          최근 14일 알림의 채점 모으기

👍 = 패턴 맞음(1), 👎 = 아님(0), 둘 다 = 애매(2). 라벨링 도구로 직접 붙인 라벨은 바꾸지 않는다.
모은 라벨은 다음 모델 학습(train.bat)에 들어간다. 학습을 자동으로 하지는 않는다.
필요한 봇 권한: channels:history (비공개 채널은 groups:history), reactions:read → 추가한 뒤 Reinstall
"""
from __future__ import annotations

import datetime as dt
import logging
import re
import sys
import time
from pathlib import Path

import labels_io as L
from slack_clear import SIM_MARKS, bot_messages, call
from slack_notify import Slack

log = logging.getLogger("slack_labels")
BASE = Path(__file__).resolve().parent
KST = dt.timezone(dt.timedelta(hours=9))
GOOD, BAD = {"+1", "thumbsup"}, {"-1", "thumbsdown"}
NOTE = "슬랙 채점"
HINT = "맞는 패턴이면 👍, 아니면 👎 를 눌러 주세요. 학습 자료로 모읍니다."
SCOPE_HELP = "슬랙 채점을 읽을 권한이 없습니다. 슬랙 앱에 channels:history, reactions:read 를 추가하고 Reinstall 하세요 (README 4단계 12-3)."


def enabled(cfg: dict) -> bool:
    return (cfg.get("slack") or {}).get("labels", True) is not False


def label_of(m: dict) -> str:
    names = {str(r.get("name", "")).split("::")[0] for r in m.get("reactions") or []}
    good, bad = bool(names & GOOD), bool(names & BAD)
    return "2" if good and bad else "1" if good else "0" if bad else ""


def alert_key(m: dict) -> tuple[str, str, str] | None:
    """패턴 알림 글에서 (날짜, 봉, 종목코드). 다른 글이면 None."""
    text = m.get("text") or ""
    if any(k in text for k in SIM_MARKS):
        return None
    code = re.search(r"봉\] .*?\(([0-9A-Z]{6})\)", text.split("\n")[0])
    bar = re.search(r"날짜·시각:.*?(\d{2}):(\d{2})봉", text)
    if not code or not bar:
        return None
    day = dt.datetime.fromtimestamp(float(m["ts"]), KST).date().isoformat()
    return day, bar[1] + bar[2], code[1]


def collect(sl: Slack, root: Path, days: float = 14, base: Path = BASE) -> dict:
    """채점한 알림을 labels.csv 에 더한다. {'good','bad','unsure'} = 새로 붙이거나 바꾼 수."""
    from predict import read_predictions
    out = {"good": 0, "bad": 0, "unsure": 0}
    marks = {}
    for m in bot_messages(sl, call(sl, "auth.test", {}), False, days):
        key, lab = alert_key(m), label_of(m)
        if key and lab:
            marks[key] = lab
    if not marks:
        return out
    index = {(r.get("date"), r.get("bar"), r.get("code")): r for r in L.load_index(base, root)}
    best_x = {r["image"]: r.get("best_x", "") for r in read_predictions(root) if str(r.get("alert")) == "1"}
    labels = L.load_labels(root)
    for key, lab in marks.items():
        row = index.get(key)
        if not row:
            log.warning("채점한 알림의 캡처가 없습니다: %s", " ".join(key))
            continue
        old = labels.get(row["image"])
        if old and (old.get("note") != NOTE or old.get("label") == lab):
            continue
        x = best_x.get(row["image"], "")
        labels[row["image"]] = L.make_label(row["image"], lab, x, L.compute_for(base, row, x), NOTE)
        out[{"1": "good", "0": "bad", "2": "unsure"}[lab]] += 1
    if any(out.values()):
        L.save_labels(root, labels)
    return out


def summary(n: dict) -> str:
    if not any(n.values()):
        return ""
    return f"슬랙 채점 새로 모음: 👍 {n['good']}건, 👎 {n['bad']}건" + (f", 애매 {n['unsure']}건" if n["unsure"] else "")


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    from capture import load_config
    cfg = load_config(BASE / "config.yaml") or {}
    root = BASE / cfg.get("output_dir", "captures")
    t = time.time()
    try:
        n = collect(Slack.from_config(cfg), root)
    except PermissionError:
        print("labels.csv 를 엑셀에서 닫고 다시 실행하세요.")
        return 1
    except Exception as e:
        print(SCOPE_HELP if "missing_scope" in str(e) else f"슬랙 채점 모으기 실패: {e}")
        return 1
    print(summary(n) or "새로 채점한 알림이 없습니다.")
    labs = [r.get("label") for r in L.load_labels(root).values()]
    print(f"지금 라벨: 패턴 {labs.count('1')}장, 아님 {labs.count('0')}장 ({time.time() - t:.0f}초)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
