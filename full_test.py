"""전체 흐름 한 번에 시험 (시간 상관없이, 장 마감 뒤·주말에도).

  1) 영웅문 자동 실행·로그인 (이미 로그인돼 있으면 건너뜀)
  2) 조건검색 창 [0150] 자동으로 열기 (종목 출처에 condition 이 있을 때만. db 만이면 안 엶)
  3) 차트 창 [0600] 자동으로 열고 전체창(최대화)  - 기본: 주 모니터가 아닌 것 중 세로 해상도가 가장 작은 모니터로 옮김
  4) 멀티 모니터 점검: 모니터·배율·창 위치를 보여 주고, 전체 화면에 창 위치를 표시한 그림 저장
  5) 종목(출처: test_stock_source)마다 차트 바꿔 캡처 → 판정 → '🧪 [시험]' 알림 (test_run.py 와 같음)

  python full_test.py                    지금 바로
  python full_test.py --at 16:30         16시 30분까지 기다렸다가 (창을 켜 둔 채 자리 비워도 됨)
  python full_test.py --max 5            앞 5종목만
  python full_test.py --no-send          알림은 안 보내고 판정만
  python full_test.py --check            1~4 단계만 (캡처·알림 없이 창 열기·모니터 점검)
  python full_test.py --source watchlist 조건검색 대신 watchlist.txt 종목
  python full_test.py --source db        종목 DB 에 오늘 날짜로 등록한 종목 (--db-day 로 다른 날짜)

장중 알림 기록(sent.json)·알림 DB·오늘 조건검색 파일에는 남기지 않습니다.
"""
from __future__ import annotations

import dpi  # noqa: F401  멀티 모니터·화면 배율 좌표 (화면 모듈보다 먼저)

import argparse
import datetime as dt
import logging
import sys
import time
from pathlib import Path

from capture import load_config

BASE = Path(__file__).resolve().parent
log = logging.getLogger("full_test")


def is_admin() -> bool:
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return True


def wait_until(hm: str):
    h, m = (int(x) for x in hm.split(":"))
    now = dt.datetime.now()
    when = now.replace(hour=h, minute=m, second=0, microsecond=0)
    if when <= now:
        log.info("%s 은 이미 지났습니다. 바로 시작합니다.", hm)
        return
    log.info("%s 까지 기다립니다 (%.0f분). 이 창을 닫지 마세요.", when.strftime("%H:%M"),
             (when - now).total_seconds() / 60)
    while dt.datetime.now() < when:
        time.sleep(min(30, max(1, (when - dt.datetime.now()).total_seconds())))


def monitor_report(cfg: dict, marks: dict) -> list[str]:
    import win
    lines = [f"프로그램 배율 인식: {dpi.awareness_name()}"]
    mons = win.monitors()
    for m in mons:
        l, t, r, b = m["rect"]
        lines.append(f"모니터 {m['no']}{' (주)' if m['primary'] else ''}: {r - l}x{b - t}, "
                     f"배율 {m['scale']}%, 위치 ({l},{t})")
    sel = win.pick_monitor(cfg.get("chart_monitor", "auto"))
    lines.append(f"영웅문 둘 모니터: {sel if sel else '옮기지 않음'} (chart_monitor: {cfg.get('chart_monitor', 'auto')})")
    for name, h in marks.items():
        if h:
            l, t, r, b = win.window_rect(h)
            lines.append(f"{name}: 모니터 {win.monitor_no(h)}, ({l},{t})~({r},{b}) {r - l}x{b - t}")
        else:
            lines.append(f"{name}: 없음")
    scales = {m["scale"] for m in mons}
    if len(scales) > 1 and dpi.awareness() != 2:
        lines.append("⚠ 모니터마다 배율이 다른데 '모니터별 배율' 인식이 안 됨 → 좌표가 틀어질 수 있음. "
                     "차트를 주 모니터에 두거나 배율을 같게 맞추세요.")
    try:
        root = BASE / cfg.get("output_dir", "captures")
        root.mkdir(parents=True, exist_ok=True)
        colors = ["red", "cyan", "lime"]
        win.save_layout_image(root / "full_test_screens.png",
                              [(n, win.window_rect(h), colors[i % 3]) for i, (n, h) in enumerate(marks.items()) if h])
        lines.append(f"화면 배치 그림: {root / 'full_test_screens.png'}")
    except Exception as e:
        lines.append(f"화면 배치 그림 저장 실패: {e}")
    return lines


def main(argv=None):
    ap = argparse.ArgumentParser(description="전체 흐름 한 번에 시험 (시간 무관)")
    ap.add_argument("--at", metavar="HH:MM", help="이 시각까지 기다렸다가 시작")
    ap.add_argument("--max", type=int, default=0, help="최대 종목 수 (0 = 전부)")
    ap.add_argument("--no-send", action="store_true", help="알림을 보내지 않고 판정만")
    ap.add_argument("--check", action="store_true", help="창 열기·모니터 점검만 (캡처·판정·알림 없음)")
    ap.add_argument("--source",
                    help="종목 가져올 곳 (안 주면 config 의 test_stock_source, 비었으면 stock_source). "
                         "condition / watchlist / both / db(종목 DB 그 날짜 종목) / fixed(고정 종목) / condition,db,fixed 처럼 합치기. "
                         "조건검색(condition)이 없으면 조건검색 창은 열지 않음")
    ap.add_argument("--db-day", help="--source db 일 때 종목 DB 날짜 (안 주면 오늘)")
    ap.add_argument("--codes", help="쉼표로 구분한 종목코드 (조건검색 대신)")
    ap.add_argument("--bar", help="오늘 급락 기준 마지막 봉 HHMM (기본: 장 마감 뒤·주말 1530)")
    ap.add_argument("--follow", action="store_true",
                    help="장중에 패턴이 잡힌 종목을 10분봉마다 다시 판정해 6봉째까지 봉마다 알림")
    if argv is None:
        argv = sys.argv[1:]
    if argv[:1] == ["@task"]:     # full_test_run.bat → 예약 작업으로 실행될 때: 옵션은 파일에서
        f = BASE / "captures" / "full_test_args.txt"
        argv = f.read_text(encoding="utf-8", errors="ignore").split() if f.exists() else []
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    cfg = load_config(BASE / "config.yaml")
    root = BASE / cfg.get("output_dir", "captures")
    root.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.StreamHandler(sys.stdout),
                                  logging.FileHandler(root / "full_test.log", encoding="utf-8")])
    if not is_admin():
        log.warning("관리자 권한이 아닙니다. 영웅문이 관리자 권한이면 클릭·입력이 막힐 수 있습니다. "
                    "full_test.bat 을 마우스 오른쪽 클릭 > 관리자 권한으로 실행 하세요.")
    if a.at:
        wait_until(a.at)

    import autostart
    import win
    steps: list[str] = []
    chart_kw = cfg["window_keyword"]
    import condition_list
    import stock_db
    cond_kw = condition_list.cond_keyword(cfg)
    if not a.source:
        a.source = stock_db.test_source(cfg)
    use_cond = "condition" in stock_db.source_set(a.source) and not a.codes
    log.info("종목 출처(시험): %s%s", a.source, "" if use_cond else " → 조건검색 창은 열지 않음")

    # 1) 영웅문 실행·로그인
    log.info("[1/5] 영웅문 실행·로그인")
    if autostart.logged_in(cfg):
        steps.append("1 로그인: 이미 로그인돼 있음")
    else:
        ok = False
        for i in range(2):
            try:
                ok = autostart.login(cfg)
            except Exception as e:
                log.exception("로그인 오류: %s", e)
            if ok:
                break
            time.sleep(30)
        if not ok and not autostart.logged_in(cfg):
            steps.append("1 로그인: ❌ 실패 (captures\\autostart.log 참고)")
            return finish(cfg, a, steps, 1)
        steps.append("1 로그인: 자동 실행·로그인 완료")

    # 영웅문 본창을 먼저 정한 모니터로 (조건검색·차트 둘 다 그 모니터에서 열리도록)
    mon = win.pick_monitor(cfg.get("chart_monitor", "auto"))
    main_w = win.find_main_window(cfg, [chart_kw, cond_kw])
    moved = bool(mon and main_w and win.move_to_monitor(main_w, mon))
    if main_w and cfg.get("chart_maximize", True):
        win.maximize(main_w)
    if moved:
        log.debug("영웅문을 %d번 모니터로 옮김", mon)

    # 2) 조건검색 창
    log.info("[2/5] 조건검색 창 %s", cond_kw)
    had = bool(win.find_chart_window(cond_kw))
    if use_cond:
        h_cond = win.open_screen(cfg, cond_kw, log=log)
        steps.append("2 조건검색 창: " + ("이미 열려 있음" if had else ("자동으로 엶" if h_cond else
                     "❌ 못 엶 (calibrate.bat 에서 2번 '화면번호 입력칸' 위치를 정해 주세요)")))
    else:
        h_cond = None
        steps.append(f"2 조건검색 창: 안 엶 (종목 출처 {a.codes and '--codes' or a.source})")
    if h_cond and not had:
        time.sleep(float((cfg.get("condition") or {}).get("wait_after_open", 3.0)))

    # 3) 차트 창 + 전체창
    log.info("[3/5] 차트 창 %s 열고 전체창", chart_kw)
    had = bool(win.find_chart_window(chart_kw))
    h_chart = win.open_screen(cfg, chart_kw, log=log)
    if not h_chart:
        steps.append("3 차트 창: ❌ 못 엶 (calibrate.bat 2번으로 화면번호 입력칸 위치 지정)")
        steps += monitor_report(cfg, {"조건검색 " + cond_kw: h_cond} if use_cond else {})
        return finish(cfg, a, steps, 1)
    if mon and win.move_to_monitor(h_chart, mon):     # 차트가 따로 뜬 창이면 그것도 옮김
        moved = True
        log.debug("차트를 %d번 모니터로 옮김", mon)
    win.bring_to_front(h_chart)
    if cfg.get("chart_maximize", True):
        win.maximize(h_chart)
    try:
        import chart_period
        period = chart_period.ensure(win, h_chart, cfg)
    except Exception as e:
        period = f"확인 실패 {e}"
    steps.append("3 차트 창: " + ("이미 열려 있음" if had else "자동으로 엶") + f", 주기: {period}" +
                 (f", 모니터 {mon}" + ("로 옮김" if moved else "") if mon else "") +
                 (", 전체창" if cfg.get("chart_maximize", True) else ""))

    # 4) 멀티 모니터 점검 (캡처 전에 창 위치 기록)
    log.debug("[4/5] 모니터·창 위치 점검")
    marks = {"차트 " + chart_kw: h_chart}
    if use_cond:
        marks["조건검색 " + cond_kw] = win.find_chart_window(cond_kw)
    rep = monitor_report(cfg, marks)
    for line in rep:
        log.debug("  %s", line)
    try:
        img = win.capture_screen(h_chart)
        img.save(root / "full_test_chart.png")
        import panels
        n = len(panels.split_panels(img))
        steps.append(f"4 화면 점검: 차트 캡처 {img.width}x{img.height}, 패널 {n}개" +
                     (" (가격+지표)" if n == 2 else "") +
                     ("" if n >= 2 else " ⚠ (가격·지표 패널을 못 나눔, captures\\full_test_chart.png 확인)"))
    except Exception as e:
        steps.append(f"4 화면 점검: ❌ 차트 캡처 실패 {e}")
    # 모니터·배율·창 위치 줄은 점검만(--check) 일 때만 요약에 넣고, 평소엔 경고(⚠)만
    steps += ["   " + x for x in rep if a.check or "⚠" in x]

    if a.check:
        steps.append("5 판정·알림: 건너뜀 (--check)")
        return finish(cfg, a, steps, 0)

    # 5) 시험 판정·알림 (test_run 그대로)
    log.info("[5/5] 종목마다 캡처 → 판정 → [시험] 알림")
    import test_run
    args = ["--source", a.source] + (["--db-day", a.db_day] if a.db_day else [])
    if a.codes:
        args += ["--codes", a.codes]
    if a.max:
        args += ["--max", str(a.max)]
    if a.no_send:
        args.append("--no-send")
    if a.bar:
        args += ["--bar", a.bar]
    if a.follow:
        args.append("--follow")
    rc = test_run.main(args)
    steps.append("5 판정·알림: " + ("완료 (위 '[시험] 끝' 요약 참고)" if rc == 0 else "❌ 실패 (위 로그 참고)"))
    return finish(cfg, a, steps, rc)


def finish(cfg, a, steps, rc):
    text = f"🧪 [시험] 전체 흐름 점검 ({dt.datetime.now():%m-%d %H:%M})\n" + "\n".join(steps)
    print("\n" + "=" * 60 + "\n" + text + "\n" + "=" * 60)
    if not a.no_send:
        try:
            import quick_judge
            quick_judge.send_sim(cfg, text, None)
        except Exception as e:
            log.warning("점검 결과 알림 실패: %s", e)
    return rc


if __name__ == "__main__":
    sys.exit(main())
