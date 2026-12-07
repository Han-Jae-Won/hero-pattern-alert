"""장 마감 뒤에도 실제 영웅문으로 전 과정을 시험한다 (시간 제한 무시, 한 바퀴만).

  조건검색(또는 watchlist) 읽기 → 종목마다 차트 바꿔 캡처 → 오늘 급락마다 1~6봉째 규칙 판정
  → 패턴이면 '🧪 [시험]' 알림을 실제 채널(Slack/디스코드/카카오)로 보냄.

  python test_run.py                 지금 한 바퀴 (test_run.bat)
  python test_run.py --codes 006920,065440   이 종목만
  python test_run.py --max 5         앞에서 5종목만
  python test_run.py --no-send       알림은 보내지 않고 판정만

장중 알림 기록(sent.json)·알림 DB·오늘 조건검색 파일(condition_날짜.txt)에는 남기지 않습니다.
캡처 그림은 captures/날짜/test/, 판정 그림은 captures/quick_judge/ 에 저장됩니다.
"""
from __future__ import annotations

import argparse
import datetime as dt
import logging
import sys
from pathlib import Path

from capture import load_config, load_watchlist, run_round

BASE = Path(__file__).resolve().parent
log = logging.getLogger("test_run")


def last_bar(now: dt.datetime) -> str:
    """지금 화면 차트의 마지막 10분봉 시각 (장 마감 뒤면 1530, 장 전이면 None = 하루치)."""
    hm = now.hour * 100 + now.minute
    if hm >= 1530:
        return "1530"
    if hm < 910:
        return ""
    m = (now.hour * 60 + now.minute) // 10 * 10
    return f"{m // 60:02d}{m % 60:02d}"


def items_for_test(cfg: dict, codes: str | None) -> list[tuple[str, str]]:
    names = dict(load_watchlist(BASE / cfg["watchlist_file"]))
    if codes:
        return [(c.strip(), names.get(c.strip(), "")) for c in codes.split(",") if c.strip()]
    src = str(cfg.get("stock_source", "watchlist")).lower()
    out = []
    if src in ("condition", "both"):
        import condition_list
        import win
        print("조건검색 창을 읽습니다 (시험이라 오늘 목록 파일에는 저장하지 않음)...")
        out = condition_list.load_condition_items(cfg, win.find_chart_window(cfg["window_keyword"]))
        print(f"  조건검색 {len(out)}종목")
    if src in ("watchlist", "both"):
        out += [it for it in names.items() if it[0] not in {c for c, _ in out}]
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="장 마감 뒤 실제 영웅문으로 한 바퀴 시험")
    ap.add_argument("--codes", help="쉼표로 구분한 종목코드 (조건검색 대신)")
    ap.add_argument("--max", type=int, default=0, help="최대 종목 수 (0 = 전부)")
    ap.add_argument("--no-send", action="store_true", help="알림을 보내지 않고 판정만")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    import quick_judge
    cfg = load_config(BASE / "config.yaml")
    items = items_for_test(cfg, a.codes)
    if a.max > 0:
        items = items[:a.max]
    if not items:
        print("시험할 종목이 없습니다. 조건검색 창([0156])에 종목이 보이는지, 또는 --codes 로 지정하세요.")
        return 1
    bar = last_bar(dt.datetime.now())
    print(f"시험 시작: {len(items)}종목, 오늘 급락 기준 마지막 봉 {bar or '하루치'}\n"
          "  (시험 중에는 마우스·키보드를 쓰지 마세요)")

    hits, done = [], []

    def on_captured(row):
        p = BASE / row["image"]
        done.append(row.get("code", ""))
        args = [str(p), "--tag", "[시험]"] + (["--today", bar] if bar else []) + ([] if a.no_send else ["--send"])
        try:
            quick_judge.main(args)
            hits.extend(quick_judge.LAST_HITS)
        except Exception as e:
            log.exception("판정 실패 %s: %s", p.name, e)

    ok = run_round(cfg, items, "test", on_captured=on_captured)
    if not ok:
        print("영웅문 차트 창([0600])을 못 찾았습니다. 영웅문에 로그인하고 차트 창을 열어 두세요.")
        return 1
    summary = (f"🧪 [시험] 끝 ({dt.datetime.now():%m-%d %H:%M}): {len(done)}/{len(items)}종목 캡처, "
               f"패턴 {len(hits)}종목" + (": " + ", ".join(hits) if hits else ""))
    print("\n" + summary)
    if not a.no_send:
        quick_judge.send_sim(cfg, summary, None)
    return 0


if __name__ == "__main__":
    sys.exit(main())
