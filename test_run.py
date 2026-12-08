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

import dpi  # noqa: F401  멀티 모니터·화면 배율 좌표 (화면 모듈보다 먼저)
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
    if now.weekday() >= 5 or hm >= 1530:     # 주말이면 차트 마지막 날(금요일) 하루 전체
        return "1530"
    if hm < 910:
        return ""
    m = (now.hour * 60 + now.minute) // 10 * 10
    return f"{m // 60:02d}{m % 60:02d}"


def items_for_test(cfg: dict, codes: str | None, source: str | None = None) -> list[tuple[str, str]]:
    names = dict(load_watchlist(BASE / cfg["watchlist_file"]))
    if codes:
        return [(c.strip(), names.get(c.strip(), "")) for c in codes.split(",") if c.strip()]
    src = str(source or cfg.get("stock_source", "watchlist")).lower()
    out = []
    if src in ("condition", "both"):
        import condition_list
        import win
        print("조건검색 창을 읽습니다 (시험이라 오늘 목록 파일에는 저장하지 않음)...")
        out = condition_list.load_condition_items(cfg, win.find_chart_window(cfg["window_keyword"]))
        print(f"  조건검색 {len(out)}종목")
    if src in ("watchlist", "both") or (src == "condition" and not out):
        if src == "condition":
            print("  조건검색 종목을 못 읽어 watchlist.txt 종목으로 대신 시험합니다.")
        out += [it for it in names.items() if it[0] not in {c for c, _ in out}]
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="장 마감 뒤 실제 영웅문으로 한 바퀴 시험")
    ap.add_argument("--codes", help="쉼표로 구분한 종목코드 (조건검색 대신)")
    ap.add_argument("--max", type=int, default=0, help="최대 종목 수 (0 = 전부)")
    ap.add_argument("--no-send", action="store_true", help="알림을 보내지 않고 판정만")
    ap.add_argument("--source", choices=["watchlist", "condition", "both"],
                    help="종목 가져올 곳 (안 주면 config 의 stock_source)")
    ap.add_argument("--bar", help="오늘 급락 기준 마지막 봉 HHMM (안 주면 지금 시각으로 계산, 장 마감 뒤·주말은 1530)")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    import quick_judge
    cfg = load_config(BASE / "config.yaml")
    items = items_for_test(cfg, a.codes, a.source)
    if a.max > 0:
        items = items[:a.max]
    if not items:
        print("시험할 종목이 없습니다. 조건검색 창([0150])에 종목이 보이는지, 또는 --codes 로 지정하세요.")
        return 1
    bar = a.bar or last_bar(dt.datetime.now())
    print(f"시험 시작: {len(items)}종목, 오늘 급락 기준 마지막 봉 {bar or '하루치'}\n"
          "  (시험 중에는 마우스·키보드를 쓰지 마세요)")

    hits, done = [], []
    from collections import Counter
    reasons: Counter = Counter()
    failed_judge: list[str] = []
    flog = BASE / cfg.get("output_dir", "captures") / dt.datetime.now().strftime("%Y-%m-%d") / "test" / "판정기록.txt"
    flog.parent.mkdir(parents=True, exist_ok=True)
    with open(flog, "a", encoding="utf-8") as f:
        f.write(f"\n===== 시험 {dt.datetime.now():%Y-%m-%d %H:%M} (패턴 아닌 종목 판정 내용) =====\n")

    def on_captured(row):
        p = BASE / row["image"]
        done.append(row.get("code", ""))
        args = ([str(p), "--tag", "[시험]", "--quiet-fail", str(flog)] + (["--today", bar] if bar else [])
                + ([] if a.no_send else ["--send"]))
        try:
            quick_judge.main(args)
            hits.extend(quick_judge.LAST_HITS)
            why = []
            for _, rs in quick_judge.LAST_REASONS:
                reasons.update(rs)
                why += rs
            tag = "★ 패턴" if quick_judge.LAST_HITS else ("아님: " + ", ".join(dict.fromkeys(why)) if why else "")
            print(f"[{len(done)}/{len(items)}] {row.get('code', '')} {row.get('name', '')}  {tag}", flush=True)
        except Exception as e:
            failed_judge.append(row.get("code", ""))
            log.exception("판정 실패 %s: %s", p.name, e)

    ok = run_round(cfg, items, "test", on_captured=on_captured)
    if not ok:
        print("영웅문 차트 창([0600])을 못 찾았습니다. 영웅문에 로그인하고 차트 창을 열어 두세요.")
        return 1
    summary = (f"🧪 [시험] 끝 ({dt.datetime.now():%m-%d %H:%M}): {len(done)}/{len(items)}종목 캡처, "
               f"패턴 {len(hits)}종목" + (": " + ", ".join(hits) if hits else ""))
    stats = [f"  전체 {len(items)}종목 · 캡처 {len(done)} · 패턴 {len(hits)}"]
    if len(done) < len(items):
        stats.append(f"  캡처 실패(종목 전환 등) {len(items) - len(done)}")
    if failed_judge:
        stats.append(f"  판정 오류 {len(failed_judge)}")
    if reasons:
        stats.append("  탈락 사유(종목 수, 한 종목에 여러 사유 가능): "
                     + ", ".join(f"{k} {v}" for k, v in reasons.most_common()))
    stats.append(f"  패턴 아닌 종목의 판정 내용: {flog}")
    print("\n" + summary + "\n" + "\n".join(stats))
    summary += "\n" + "\n".join(stats[:-1])
    if not a.no_send:
        quick_judge.send_sim(cfg, summary, None)
    return 0


if __name__ == "__main__":
    sys.exit(main())
