"""영웅문 [0600] 키움종합차트 자동 캡처 (1단계).

관심종목을 차례로 띄워 10분봉 차트 창을 캡처하고,
전체 이미지 + 패널별(1번 가격, 2번, 3번) 이미지를 저장한다.

  python capture.py --once      지금 한 바퀴만 캡처
  python capture.py             장중(09:00~15:30) 10분봉 마감마다 반복
  python capture.py --once --codes 006920,005930   특정 종목만
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import logging
import re
import sys
import time
from pathlib import Path

import dpi  # noqa: F401  멀티 모니터·화면 배율 좌표 (다른 화면 모듈보다 먼저)
import yaml

import market_days
import panels

BASE = Path(__file__).resolve().parent
log = logging.getLogger("capture")


# ---------------------------------------------------------------- 설정/목록
def ensure_config(path: Path) -> Path:
    """config.yaml 이 없으면 config.example.yaml 을 복사해 만든다 (GitHub 에는 예시만 올라감)."""
    path = Path(path)
    ex = path.with_name("config.example.yaml")
    if not path.exists() and ex.exists():
        import shutil
        shutil.copyfile(ex, path)
        print(f"{path.name} 이 없어 {ex.name} 을 복사해 만들었습니다. 토큰 등은 {path.name} 에 넣으세요.")
    return path


def load_config(path: Path) -> dict:
    path = ensure_config(path)
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_watchlist(path: Path) -> list[tuple[str, str]]:
    items = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(maxsplit=1)
        code = parts[0]
        name = parts[1] if len(parts) > 1 else ""
        if re.fullmatch(r"[0-9A-Z]{6}", code):
            items.append((code, name))
        else:
            log.warning("종목코드 형식이 아님, 건너뜀: %s", line)
    return items


def safe(s: str) -> str:
    return re.sub(r'[\\/:*?"<>|\s]+', "_", s).strip("_")


# ---------------------------------------------------------------- 캡처 한 종목
_AUTO_BOX: dict = {}


def _grab(win, hwnd, cfg):
    if cfg.get("capture_method", "screen") == "printwindow":
        return win.capture_printwindow(hwnd)
    return win.capture_screen(hwnd)


def _find_code_box(img, y_max=70, x0=40, x1=320):
    """차트 맨 위 도구 줄에서 흰 종목코드 입력칸 가운데 (창 기준). 못 찾으면 None.
    도구 줄 = 맨 위에서 처음 나오는 긴 가로 테두리 두 줄 사이, 입력칸 = 그 안에서 왼쪽에서 처음 나오는 흰 칸."""
    import numpy as np
    a = np.asarray(img.convert("L")).astype(int)
    h, w = a.shape
    x1 = min(x1, w)
    dark_row = (a[:min(y_max, h), x0:x1] < 170).mean(axis=1)
    lines = [y for y in range(len(dark_row)) if dark_row[y] > 0.8]
    band = None
    for i, ya in enumerate(lines):
        for yb in lines[i + 1:]:
            if 14 <= yb - ya <= 34:
                band = (ya, yb)
                break
        if band:
            break
    if not band:
        return None
    ya, yb = band
    sub = a[ya + 2:yb - 1, x0:x1]
    vcol = (sub < 170).mean(axis=0) > 0.85            # 세로 칸막이
    edges = [x for x in range(sub.shape[1]) if vcol[x]]
    best = None
    for l, r in zip(edges, edges[1:]):
        if r - l < 35:
            continue
        white = (sub[:, l + 1:r] > 235).mean()
        if white > 0.4 and r - l <= 120:          # 왼쪽에서 처음 나오는 흰 입력칸 = 종목코드 칸
            best = (l, r)
            break
    if not best:
        return None
    return (x0 + (best[0] + best[1]) // 2, (ya + yb) // 2)


def _auto_code_box(img):
    """종목코드 입력칸 자리: 도구 줄의 흰 칸을 그림에서 찾고, 못 찾으면 예전 방식(패널 위 입력칸 줄)."""
    try:
        p = _find_code_box(img)
        if p:
            return p
        import price_ocr
        boxes = panels.split_panels(img)
        if not boxes:
            return None
        rows = price_ocr._tool_rows(img, boxes[0].top)
        if not rows:
            return None
        x0, x1 = price_ocr.TOOL_FIELDS["code"]
        return (int((x0 + x1) / 2), int((rows[0] + rows[1]) / 2))
    except Exception:
        return None


def _shown_code(img, cfg):
    """차트에 지금 떠 있는 (코드, 이름) 을 글자 인식으로. 못 읽으면 ("", "")."""
    try:
        import price_ocr
        t = price_ocr.read_title(img, panels.split_panels(img), cfg) or {}
        return (t.get("code") or "").upper(), (t.get("name") or "")
    except Exception:
        return "", ""


def _name_area(img, box):
    """도구 줄의 종목명 칸 부분 (종목코드 칸 오른쪽). 종목이 바뀔 때만 바뀌는 곳."""
    cx, cy = box if box else (130, 19)
    return img.convert("L").crop((cx + 45, max(0, cy - 12), min(img.width, cx + 230), cy + 12))


def _code_box_empty(img, box) -> bool:
    """종목코드 칸이 텅 비었는지 (잘못 입력돼 '종목오류'가 뜨면 칸이 비워짐). 칸 안이 거의 다 흰색이면 True."""
    import numpy as np
    if not box:
        return False
    cx, cy = box
    a = np.asarray(img.convert("RGB").crop((cx - 28, max(0, cy - 7), cx + 28, cy + 7))).astype(int)
    return a.size > 0 and float((a.min(axis=2) > 225).mean()) > 0.98


def _area_changed(a, b) -> bool:
    import numpy as np
    x, y = np.asarray(a).astype(int), np.asarray(b).astype(int)
    return x.shape == y.shape and float(np.abs(x - y).mean()) > 3.0


def _mark(img, pt, path):
    try:
        from PIL import ImageDraw
        m = img.convert("RGB").copy()
        d = ImageDraw.Draw(m)
        d.ellipse((pt[0] - 10, pt[1] - 10, pt[0] + 10, pt[1] + 10), outline=(255, 0, 0), width=3)
        m.save(path)
    except Exception:
        pass


def _switch(win, hwnd, cfg, code, name):
    """종목코드를 넣고 바뀌었는지 확인. 안 바뀌었으면 입력칸 자리를 바꿔 다시 넣는다.
    입력칸 자리: 차트 도구 줄의 흰 종목코드 칸을 그림에서 찾은 자리 → 설정값(code_box_offset) 차례.
    바뀜 판단: 차트 위쪽 글자 인식이 목표 코드·이름과 같거나, 종목명 칸 그림이 입력 전과 달라짐.
    → (그림, 상태) 상태: ok / unverified(확인 못 함) / fail"""
    img0 = _grab(win, hwnd, cfg)
    auto = _AUTO_BOX.get(img0.size) or _auto_code_box(img0)
    if auto:
        _AUTO_BOX[img0.size] = auto
    conf = tuple(int(v) for v in cfg["code_box_offset"])
    # 그림에서 입력칸을 찾았으면 다시 입력할 때도 그 자리 (설정값은 화면 배율이 바뀌면 차트 안을 누름)
    offs = [auto] if auto else [conf]
    if cfg.get("code_box_fixed"):            # 설정값만 쓰기
        offs = [conf]
    before = _name_area(img0, auto)
    tries = int(cfg.get("switch_retries", 2)) + 1
    img, got, got_name = img0, "", ""
    for i in range(tries):
        off = offs[min(i, len(offs) - 1)]
        old_title = win.window_title(hwnd)
        how = "type"
        if cfg.get("switch_mode", "type_code") == "type_code":
            how = ["slow", "paste", "type"][min(i, 2)]      # 빠른 입력은 '종목오류'가 잦아 천천히 먼저 (12-09 실PC)
            win.type_code(hwnd, off, code, cfg.get("press_enter", True), method=how)
        win.wait_title_change(hwnd, old_title, cfg.get("switch_timeout", 5.0))
        time.sleep(cfg.get("wait_after_switch", 1.5))
        img = _grab(win, hwnd, cfg)
        if cfg.get("verify_switch", True) is False:
            return img, "unverified"
        got, got_name = _shown_code(img, cfg)
        import difflib           # 글자 인식이 한두 글자 틀려도 (롯데시주 ↔ 롯데지주) 같은 이름으로
        same_name = bool(name and got_name and difflib.SequenceMatcher(
            None, got_name.replace(" ", ""), name.replace(" ", "")).ratio() >= 0.7)
        if _code_box_empty(img, off):
            _mark(img, off, BASE / cfg.get("output_dir", "captures") / "switch_click.png")
            log.warning("%s: 종목코드 칸이 비어 있음('종목오류') → 다시 입력 (%d/%d)", code, i + 1, tries)
            got, got_name = "", "종목오류"
            time.sleep(0.3)
            continue
        if got == code.upper() or same_name or _area_changed(before, _name_area(img, auto)):
            if i:
                log.info("%s: %d번째 입력에서 바뀜 (입력칸 위치 %s, 입력 방식 %s)", code, i + 1, off, how)
            if off != conf and not cfg.get("_box_noted"):
                cfg["_box_noted"] = True
                log.info("종목코드 입력칸을 그림에서 찾은 자리 %s 를 씀 (설정값 %s)", off, list(conf))
            return img, "ok"
        _mark(img0, off, BASE / cfg.get("output_dir", "captures") / "switch_click.png")
        log.warning("%s: 차트 종목명 칸이 그대로임 (%s %s) → 다시 입력 (%d/%d, 누른 자리 %s, 그림 captures\\switch_click.png)",
                    code, got or "?", got_name, i + 1, tries, off)
    return img, ("fail" if (got or got_name) else "unverified")


def capture_one(win, hwnd, cfg, code, name, out_dir: Path, bar_label: str, writer):
    img, state = _switch(win, hwnd, cfg, code, name)
    changed = state != "fail"
    if state == "fail":
        raise RuntimeError(f"종목 전환 실패: 차트가 {code} 로 안 바뀜 (calibrate.bat 1번으로 종목코드 입력칸 위치를 다시 기록해 주세요)")

    stem = f"{code}_{safe(name)}" if name else code
    full_path = out_dir / f"{stem}.png"
    img.save(full_path)

    boxes = panels.split_panels(img)
    method = "auto"
    if len(boxes) < 2:
        boxes = panels.boxes_from_ratios(img.size, cfg["fallback_panels"])
        method = "fallback"
        log.warning("%s: 패널 자동 분리 실패 → 설정 비율 사용", code)
    pdir = out_dir / "panels"
    pdir.mkdir(exist_ok=True)
    panel_paths = []
    for i, p in enumerate(panels.crop_panels(img, boxes), 1):
        pp = pdir / f"{stem}_p{i}.png"
        p.save(pp)
        panel_paths.append(str(pp.relative_to(BASE)))

    cyan = panels.measure_cyan(img.crop(boxes[1].as_tuple())) if len(boxes) >= 2 else {}

    now = dt.datetime.now()
    row = {
        "captured_at": now.isoformat(timespec="seconds"),
        "date": now.strftime("%Y-%m-%d"),
        "bar": bar_label,
        "code": code,
        "name": name,
        "image": str(full_path.relative_to(BASE)),
        "panels": ";".join(panel_paths),
        "panel_boxes": json.dumps(panels.boxes_to_dicts(boxes)),
        "panel_method": method,
        "switched": changed,
        "window_title": win.window_title(hwnd),
        "p2_cyan_last": cyan.get("cyan_last", ""),
        "p2_cyan_recent_max": cyan.get("cyan_recent_max", ""),
        "p2_cyan_recent_mean": cyan.get("cyan_recent_mean", ""),
    }
    writer.writerow(row)
    log.info("%s %s 저장 (패널 %d개, %s, 2번 하늘색 두께 %s)", code, name, len(boxes),
             method, cyan.get("cyan_last", "-"))
    return row


FIELDS = ["captured_at", "date", "bar", "code", "name", "image", "panels",
          "panel_boxes", "panel_method", "switched", "window_title",
          "p2_cyan_last", "p2_cyan_recent_max", "p2_cyan_recent_mean"]


def run_round(cfg, items, bar_label: str | None = None, collect: list | None = None,
              on_captured=None):
    """한 바퀴 캡처. collect 에 리스트를 주면 캡처한 종목의 index.csv 행을 담아 준다 (4단계 알림용).
    on_captured(row) 를 주면 종목 하나 캡처할 때마다 바로 부른다 (다음 종목 캡처 전에 판정·알림)."""
    import win  # Windows 전용 모듈은 실행 시점에 불러온다

    hwnd = win.find_chart_window(cfg["window_keyword"])
    if not hwnd and (cfg.get("screen_open") or {}).get("auto", True):
        log.info("차트 창이 없어 화면번호 %s 로 엽니다", win.screen_number(cfg["window_keyword"]))
        hwnd = win.open_screen(cfg, cfg["window_keyword"], log=log)
    if not hwnd:
        log.error("차트 창을 찾지 못함: 제목에 '%s' 가 들어간 창을 열어 두세요.", cfg["window_keyword"])
        return False
    mon = win.pick_monitor(cfg.get("chart_monitor", "auto"))
    if mon and win.move_to_monitor(hwnd, mon):
        log.debug("영웅문을 %d번 모니터로 옮겼습니다", mon)
    win.bring_to_front(hwnd)
    if cfg.get("chart_maximize", True):
        win.maximize(hwnd)      # 차트 창을 전체창으로 (조건검색 창을 읽은 뒤에도 다시 전체창)
    try:                        # 10분봉이 아니면 [분]→[10] 버튼 누르기
        import chart_period
        chart_period.ensure(win, hwnd, cfg)       # 결과는 ensure 가 기록
    except Exception as e:
        log.warning("차트 주기 확인 실패: %s", e)

    now = dt.datetime.now()
    bar_label = bar_label or now.strftime("%H%M")
    root = BASE / cfg.get("output_dir", "captures")
    out_dir = root / now.strftime("%Y-%m-%d") / bar_label
    out_dir.mkdir(parents=True, exist_ok=True)
    index = root / "index.csv"
    new = not index.exists()
    with open(index, "a", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        if new:
            writer.writeheader()
        for code, name in items:
            try:
                row = capture_one(win, hwnd, cfg, code, name, out_dir, bar_label, writer)
                f.flush()
                if collect is not None:
                    collect.append(row)
                if on_captured is not None:
                    try:
                        on_captured(row)
                    except Exception as e:  # 판정·알림 오류가 캡처를 멈추지 않도록
                        log.exception("%s 판정·알림 오류: %s", code, e)
            except Exception as e:  # 한 종목 실패가 전체를 멈추지 않도록
                if e.__class__.__name__ == "FailSafeException":
                    raise
                log.exception("%s 캡처 실패: %s", code, e)
    log.info("한 바퀴 완료: %s (%d종목)", out_dir, len(items))
    return True


# ---------------------------------------------------------------- 스케줄
def parse_hm(s: str) -> dt.time:
    h, m = s.split(":")
    return dt.time(int(h), int(m))


def next_run(now: dt.datetime, cfg) -> tuple[dt.datetime, str]:
    """다음 10분봉 마감 + 지연시간. 장 시간 밖이거나 쉬는 날이면 다음 장 시작 후 첫 봉."""
    bar = cfg.get("bar_minutes", 10)
    delay = dt.timedelta(seconds=cfg.get("delay_after_bar_close", 20))
    open_t, close_t = parse_hm(cfg["market_open"]), parse_hm(cfg["market_close"])
    day = now.date()
    for _ in range(20):
        if market_days.is_open(day, cfg):
            t = dt.datetime.combine(day, open_t) + market_days.open_delay(day, cfg) + dt.timedelta(minutes=bar)
            end = dt.datetime.combine(day, close_t)
            while t <= end:
                if t + delay > now:
                    return t + delay, t.strftime("%H%M")
                t += dt.timedelta(minutes=bar)
        day += dt.timedelta(days=1)
    raise RuntimeError("다음 실행 시각 계산 실패")


def main():
    ap = argparse.ArgumentParser(description="영웅문 차트 자동 캡처")
    ap.add_argument("--config", default=str(BASE / "config.yaml"))
    ap.add_argument("--once", action="store_true", help="지금 한 바퀴만 실행")
    ap.add_argument("--codes", help="쉼표로 구분한 종목코드 (watchlist 대신)")
    args = ap.parse_args()

    cfg = load_config(Path(args.config))
    root = BASE / cfg.get("output_dir", "captures")
    root.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.StreamHandler(sys.stdout),
                  logging.FileHandler(root / "capture.log", encoding="utf-8")],
    )

    if args.codes:
        items = [(c.strip(), "") for c in args.codes.split(",") if c.strip()]
    else:
        items = load_watchlist(BASE / cfg["watchlist_file"])
    if not items:
        log.error("캡처할 종목이 없습니다. watchlist.txt 를 확인하세요.")
        return 1
    log.info("종목 %d개: %s", len(items), ", ".join(c for c, _ in items))

    if args.once:
        return 0 if run_round(cfg, items) else 1

    log.info("반복 모드 시작 (중지: Ctrl+C 또는 마우스를 화면 왼쪽 위 구석으로)")
    while True:
        when, label = next_run(dt.datetime.now(), cfg)
        wait = (when - dt.datetime.now()).total_seconds()
        log.info("다음 캡처: %s (%s봉)", when.strftime("%m-%d %H:%M:%S"), label)
        while wait > 0:
            time.sleep(min(wait, 30))
            wait = (when - dt.datetime.now()).total_seconds()
        run_round(cfg, items, label)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        log.info("중지됨")
