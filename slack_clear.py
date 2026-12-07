"""Slack 알림 채널에서 이 봇이 보낸 메시지(그림 포함)를 지웁니다 (slack_clear.bat).

  python slack_clear.py            무엇을 지울지 물어봄 (1=시뮬 테스트·시험만, 2=봇 알림 전부)
  python slack_clear.py --sim      시뮬 테스트 메시지만
  python slack_clear.py --all      봇이 보낸 메시지 전부 (알림·시작 안내·시뮬 테스트)
  python slack_clear.py --all --days 3   최근 3일 것만
  python slack_clear.py --all --yes      확인 질문 없이 (예약 작업용)

추가로 필요한 봇 권한: channels:history (공개 채널), groups:history (비공개 채널)
  → api.slack.com/apps → 앱 → OAuth & Permissions → Bot Token Scopes 에 추가 → Reinstall.
사람이 직접 쓴 메시지는 봇 토큰으로 지울 수 없습니다 (Slack 규칙).
지운 메시지는 되살릴 수 없습니다.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from capture import load_config
from slack_notify import Slack, SlackError

BASE = Path(__file__).resolve().parent
SIM_MARKS = ("[시뮬 테스트]", "[시험]")   # sim.bat, test_run.bat 이 보낸 시험 알림


def call(sl: Slack, method: str, data: dict) -> dict:
    """너무 빨리 지우면 Slack 이 잠시 막으므로 기다렸다가 다시."""
    for i in range(6):
        try:
            return sl._call(method, data)
        except SlackError as e:
            if "ratelimited" in str(e) or "잠시 막았" in str(e):
                time.sleep(3 * (i + 1))
                continue
            raise
    raise SlackError(f"{method}: Slack 이 계속 막습니다. 잠시 뒤 다시 실행하세요.")


def bot_messages(sl: Slack, me: dict, sim_only: bool, days: float | None) -> list[dict]:
    oldest = str(time.time() - days * 86400) if days else None
    out, cursor = [], None
    while True:
        res = call(sl, "conversations.history",
                   {"channel": sl.channel, "limit": 200, "cursor": cursor, "oldest": oldest})
        for m in res.get("messages", []):
            mine = (m.get("user") == me.get("user_id")) or (me.get("bot_id") and m.get("bot_id") == me["bot_id"])
            if not mine:
                continue
            if sim_only and not any(k in (m.get("text") or "") for k in SIM_MARKS):
                continue
            out.append(m)
        cursor = (res.get("response_metadata") or {}).get("next_cursor")
        if not cursor:
            return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--sim", action="store_true", help="시뮬 테스트 메시지만")
    g.add_argument("--all", action="store_true", help="봇이 보낸 메시지 전부")
    ap.add_argument("--days", type=float, help="최근 N일 것만")
    ap.add_argument("--yes", action="store_true", help="확인 질문 없이 바로 지우기")
    a = ap.parse_args(argv)

    cfg = load_config(BASE / "config.yaml")
    sl = Slack.from_config(cfg)
    try:
        me = call(sl, "auth.test", {})
    except SlackError as e:
        print("Slack 연결 실패:", e)
        return 1
    sim_only = a.sim
    if not (a.sim or a.all):
        print("무엇을 지울까요?\n  1 = 시뮬 테스트·[시험] 메시지만\n  2 = 이 봇이 보낸 메시지 전부 (장중 알림 포함)\n  그 외 = 취소")
        ch = input("번호: ").strip()
        if ch not in ("1", "2"):
            print("취소했습니다.")
            return 0
        sim_only = ch == "1"

    try:
        msgs = bot_messages(sl, me, sim_only, a.days)
    except SlackError as e:
        print("메시지 목록을 못 읽었습니다:", e)
        if "missing_scope" in str(e):
            print("→ 봇 권한에 channels:history(공개 채널) 또는 groups:history(비공개 채널)를 추가하고 "
                  "앱을 Reinstall 하세요 (README 4단계 10장).")
        return 1
    nfiles = sum(len(m.get("files") or []) for m in msgs)
    kind = "시뮬 테스트" if sim_only else "봇이 보낸"
    rng = f"최근 {a.days:g}일 " if a.days else ""
    print(f"\n{rng}{kind} 메시지 {len(msgs)}개 (그림 {nfiles}개)를 찾았습니다.")
    if not msgs:
        return 0
    if not a.yes:
        if input("정말 지울까요? 되살릴 수 없습니다. (y/n): ").strip().lower() not in ("y", "yes", "ㅛ"):
            print("취소했습니다.")
            return 0

    done = fail = 0
    for i, m in enumerate(msgs, 1):
        try:
            for f in m.get("files") or []:
                try:
                    call(sl, "files.delete", {"file": f.get("id")})
                except SlackError as e:
                    if "file_not_found" not in str(e) and "file_deleted" not in str(e):
                        print("  그림 삭제 실패:", e)
            call(sl, "chat.delete", {"channel": sl.channel, "ts": m["ts"]})
            done += 1
        except SlackError as e:
            if "message_not_found" in str(e):
                done += 1          # 그림을 지우면서 같이 지워진 경우
            else:
                fail += 1
                print("  삭제 실패:", e)
        if i % 10 == 0:
            print(f"  {i}/{len(msgs)}")
        time.sleep(1.2)            # Slack 삭제 속도 제한(분당 약 50개)
    print(f"\n지움 {done}개, 실패 {fail}개.")
    return 0 if not fail else 1


if __name__ == "__main__":
    sys.exit(main())
