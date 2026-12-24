"""장 마감 뒤에도 실제 영웅문으로 전 과정을 시험한다 (시간 제한 무시, 한 바퀴만).

  조건검색(또는 watchlist) 읽기 → 종목마다 차트 바꿔 캡처 → 오늘 급락마다 1~6봉째 규칙 판정
  → 패턴이면 '🧪 [시험]' 알림을 실제 채널(Slack/디스코드/카카오)로 보냄.

  python test_run.py                 지금 한 바퀴 (test_run.bat)
  python test_run.py --codes 006920,065440   이 종목만
  python test_run.py --max 5         앞에서 5종목만
  python test_run.py --no-send       알림은 보내지 않고 판정만
  python test_run.py --source db     종목 DB 에 오늘 날짜로 등록한 종목 (--db-day 2026-12-05 로 다른 날짜)
  python test_run.py --follow        (장중) 패턴이 잡힌 종목은 10분봉마다 다시 캡처·판정해 6봉째까지 봉마다 알림

장중 알림 기록(sent.json)·운영 알림 DB·오늘 조건검색 파일(condition_날짜.txt)에는 남기지 않습니다.
보낸 [시험] 알림은 운영 DB 와 따로 시험 알림 DB(db.test_path, 기본 captures/alerts_test.db)에 기록합니다.
캡처 그림은 captures/날짜/test/, 판정 그림은 captures/quick_judge/ 에 저장됩니다.
"""
from __future__ import annotations

import dpi  # noqa: F401  멀티 모니터·화면 배율 좌표 (화면 모듈보다 먼저)
import argparse
import datetime as dt
import logging
import sys
from pathlib import Path

import market_days
from capture import load_config, load_watchlist, run_round

BASE = Path(__file__).resolve().parent
log = logging.getLogger("test_run")


def last_bar(now: dt.datetime) -> str:
    """지금 화면 차트의 마지막 10분봉 시각 (장 마감 뒤면 1530, 장 전이면 None = 하루치)."""
    hm = now.hour * 100 + now.minute
    if not market_days.is_open(now.date()) or hm >= 1530:     # 쉬는 날이면 차트 마지막 날 하루 전체
        return "1530"
    if hm < 910:
        return ""
    m = (now.hour * 60 + now.minute) // 10 * 10
    return f"{m // 60:02d}{m % 60:02d}"


def items_for_test(cfg: dict, codes: str | None, source: str | None = None,
                   db_day: str | None = None) -> list[tuple[str, str]]:
    names = dict(load_watchlist(BASE / cfg["watchlist_file"]))
    if codes:
        return [(c.strip(), names.get(c.strip(), "")) for c in codes.split(",") if c.strip()]
    import stock_db
    src = stock_db.source_set(source or stock_db.test_source(cfg))
    print(f"종목 출처(시험): {','.join(sorted(src))}")
    out = []
    if "db" in src:
        day = stock_db.norm_day(db_day)
        out = stock_db.items_for_day(cfg, day)
        print(f"  종목 DB {day} 등록 {len(out)}종목" + ("" if out else
              " (제어판 '종목 DB' 탭이나 stock_db.py 로 등록하세요)"))
    if "fixed" in src:
        fx = stock_db.fixed_items(cfg)
        print(f"  관심종목 {len(fx)}개")
        out += [it for it in fx if it[0] not in {c for c, _ in out}]
    if "star" in src:
        st = stock_db.star_items(cfg)
        print(f"  검색기 찜 {len(st)}개")
        out += [it for it in st if it[0] not in {c for c, _ in out}]
    if "condition" in src:
        import condition_list
        import win
        print("조건검색 창을 읽습니다 (시험이라 오늘 목록 파일에는 저장하지 않음)...")
        cond = condition_list.load_condition_items(cfg, win.find_chart_window(cfg["window_keyword"]))
        print(f"  조건검색 {len(cond)}종목")
        out += [it for it in cond if it[0] not in {c for c, _ in out}]
    if "watchlist" in src or (src == {"condition"} and not out):
        if "watchlist" not in src:
            print("  조건검색 종목을 못 읽어 watchlist.txt 종목으로 대신 시험합니다.")
        out += [it for it in names.items() if it[0] not in {c for c, _ in out}]
    return out


TEST_DB: Path | None = None


def test_db_path(cfg: dict) -> Path | None:
    """시험 알림 DB (운영 alerts.db 와 다른 파일). db.test_enabled: false 면 기록 안 함."""
    if ((cfg.get("db") or {}).get("test_enabled", True)) is False:
        return None
    from alert_db import db_paths
    return db_paths(cfg)[1]


def id_args(row: dict) -> list[str]:
    """quick_judge 에 넘길 시험 DB·종목 정보 (캡처할 때 바꾼 종목코드가 글자 인식보다 정확)."""
    out = ["--db", str(TEST_DB)] if TEST_DB else []
    if row.get("code"):
        out += ["--code", str(row["code"])]
    if row.get("name"):
        out += ["--name", str(row["name"])]
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="장 마감 뒤 실제 영웅문으로 한 바퀴 시험")
    ap.add_argument("--codes", help="쉼표로 구분한 종목코드 (조건검색 대신)")
    ap.add_argument("--max", type=int, default=0, help="최대 종목 수 (0 = 전부)")
    ap.add_argument("--no-send", action="store_true", help="알림을 보내지 않고 판정만")
    ap.add_argument("--source", help="종목 가져올 곳: condition / watchlist / both / db / fixed=관심종목, 합치려면 condition,db,fixed "
                                     "(안 주면 config 의 test_stock_source, 비었으면 stock_source)")
    ap.add_argument("--db-day", help="--source db 일 때 쓸 종목 DB 날짜 (안 주면 오늘, 예 2026-12-05)")
    ap.add_argument("--follow", action="store_true",
                    help="장중에 패턴이 잡힌 종목을 10분봉마다 다시 캡처·판정해 6봉째까지 봉마다 알림 (운영 alert 처럼)")
    ap.add_argument("--bar", help="오늘 급락 기준 마지막 봉 HHMM (안 주면 지금 시각으로 계산, 장 마감 뒤·주말은 1530)")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    import quick_judge
    cfg = load_config(BASE / "config.yaml")
    global TEST_DB
    TEST_DB = test_db_path(cfg)
    if TEST_DB:
        print(f"보낸 [시험] 알림은 시험 알림 DB 에 기록: {TEST_DB}")
    items = items_for_test(cfg, a.codes, a.source, a.db_day)
    if a.max > 0:
        items = items[:a.max]
    if not items:
        print("시험할 종목이 없습니다. 조건검색 창([0150])에 종목이 보이는지, 종목 DB 에 그 날짜 종목이 있는지, "
              "또는 --codes 로 지정하세요.")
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

    follow: dict[str, str] = {}
    n_bars = int(cfg.get("surge_bars") or 6)

    def still_live() -> bool:
        """방금 판정에서 아직 6봉째 전이고 지금 봉에 알림이 간 패턴이 있으면 True (다음 봉도 따라감)."""
        return any(n < n_bars and live for n, live in quick_judge.LAST_LIVE)

    def on_captured(row):
        p = BASE / row["image"]
        done.append(row.get("code", ""))
        args = ([str(p), "--tag", "[시험]", "--quiet-fail", str(flog)] + (["--today", bar] if bar else [])
                + ([] if a.no_send else ["--send"]) + id_args(row))
        try:
            quick_judge.main(args)
            hits.extend(quick_judge.LAST_HITS)
            why = []
            for _, rs in quick_judge.LAST_REASONS:
                reasons.update(rs)
                why += rs
            if a.follow and still_live():
                follow[row.get("code", "")] = row.get("name", "")
            tag = "★ 패턴" if quick_judge.LAST_HITS else ("아님: " + ", ".join(dict.fromkeys(why)) if why else "")
            print(f"[{len(done)}/{len(items)}] {row.get('code', '')} {row.get('name', '')}  {tag}", flush=True)
        except Exception as e:
            failed_judge.append(row.get("code", ""))
            log.exception("판정 실패 %s: %s", p.name, e)

    ok = run_round(cfg, items, "test", on_captured=on_captured)
    if not ok:
        print("영웅문 차트 창([0600])을 못 찾았습니다. 영웅문에 로그인하고 차트 창을 열어 두세요.")
        return 1
    if a.follow:
        follow_bars(cfg, a, follow, quick_judge, still_live)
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


def follow_bars(cfg: dict, a, follow: dict, quick_judge, still_live) -> None:
    """--follow: 패턴 종목만 10분봉 마감마다 다시 캡처·판정·알림. 6봉째가 지나거나 7% 넘게 오르면 그 종목은 끝."""
    import time
    from capture import next_run
    if not follow:
        print("\n따라갈 패턴 없음 (지금 봉에 알림이 가는 6봉째 전 패턴이 없음. 장 마감 뒤면 새 봉이 없어 따라가지 않음)")
        return
    today = dt.date.today()
    while follow:
        when, label = next_run(dt.datetime.now(), cfg)
        if when.date() != today:
            print("\n장 마감이라 따라가기를 끝냅니다.")
            return
        print(f"\n따라가기 {len(follow)}종목 ({', '.join(f'{c} {n}' for c, n in follow.items())}) "
              f"→ 다음 봉 {label[:2]}:{label[2:]} (캡처 {when:%H:%M:%S})", flush=True)
        while (w := (when - dt.datetime.now()).total_seconds()) > 0:
            time.sleep(min(w, 30))
        keep: dict[str, str] = {}

        def on_cap(row):
            args = [str(BASE / row["image"]), "--tag", "[시험]", "--today", label, "--live"] + \
                   ([] if a.no_send else ["--send"]) + id_args(row)
            try:
                quick_judge.main(args)
            except Exception as e:
                log.exception("판정 실패 %s: %s", row.get("code"), e)
                return
            if still_live():
                keep[row.get("code", "")] = row.get("name", "")
            else:
                print(f"  {row.get('code', '')} {row.get('name', '')}: 따라가기 끝 (6봉째 지남 또는 상승률 초과)")
        run_round(cfg, list(follow.items()), "test", on_captured=on_cap)
        follow.clear()
        follow.update(keep)
    print("\n따라갈 종목이 없어 끝냅니다.")


if __name__ == "__main__":
    sys.exit(main())
