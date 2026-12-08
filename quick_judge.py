"""빠른 판정: 차트 그림을 끌어다 놓으면 급락마다 규칙 판정표를 보여 줍니다 (judge.bat).

  python quick_judge.py 그림.png [...]
  python quick_judge.py 그림.png --axis 87:20000,279:14000   가격축을 직접 지정 (y픽셀:가격)
  python quick_judge.py                 그림 파일 없이 실행하면 클립보드에 복사한 그림을 판정
  python quick_judge.py --send [그림]   패턴이면 실제 알림 채널(Slack/카카오)로 '[시뮬 테스트]' 알림 전송 (sim.bat)

규칙 (config.yaml 값 사용)
  1) 파란 선 급락이 2번 패널 바닥까지 (blue_bottom_min)
  2) 당일(패턴 봉~지금) 하늘색 두께 cyan_min 이상 (cyan_mode: prev_lead 면 전일·후일)
  3) 패턴 봉부터 1~6봉째(surge_bars)까지 봉마다 알림, 패턴 시점 대비 surge_max_pct % 넘게 오르면 중단
결과 그림: captures/quick_judge/  (빨간 선 = 패턴 맞는 급락, 회색 선 = 아닌 급락)
"""
from __future__ import annotations

import argparse
import logging
import os
import re
import sys
from pathlib import Path

from PIL import Image, ImageDraw

import panels
import pattern_model as M
import price_ocr
import screenshot_crop
from capture import load_config

BASE = Path(__file__).resolve().parent


def parse_axis(s: str):
    pts = []
    for part in s.split(","):
        y, v = part.split(":")
        pts.append((float(y), float(v.replace(",", ""))))
    return price_ocr.fit_axis(pts + [((pts[0][0] + pts[-1][0]) / 2, (pts[0][1] + pts[-1][1]) / 2)])


def judge_drop(ch: M.Chart, x: int, cfg: dict, axis, model=None) -> dict:
    n_bars = int(cfg.get("surge_bars") or 6)
    max_pct = float(cfg.get("surge_max_pct") or 7)
    bmin = float(cfg.get("blue_bottom_min") or 0.90)
    cmin = float(cfg.get("cyan_min") or 0.30)
    f = ch.feats(x)
    prev, lead = f.get("p2_cyan_prev", ""), f.get("p2_cyan_lead", "")
    bottom = ch.blue_bottom_within(x, n_bars)
    rises = [ch.rise_pct_within(x, k, axis) for k in range(1, n_bars + 1)] if axis else []
    fails = []
    if bottom == bottom and bottom < bmin:
        fails.append(f"바닥 {bottom:.0%} < {bmin:.0%}")
    today = [ch.cyan_today(x, k) for k in range(1, n_bars + 1)]   # k봉째 시점의 당일 두께
    if str(cfg.get("cyan_mode", "today")) == "prev_lead":
        for v, ko in ((prev, "전일"), (lead, "후일")):
            if v != "" and float(v) < cmin:
                fails.append(f"두께 {ko} {float(v):.0%} < {cmin:.0%}")
        today_ok = [True] * n_bars
    else:
        today_ok = [not (t == t and t < cmin) for t in today]
        if not today_ok[0]:
            fails.append(f"당일 두께 {today[0]:.0%} < {cmin:.0%}")
    # 장중처럼 봉마다 따로 판정: 두께가 그 봉까지 cyan_min 이상이면 알림, surge_max_pct% 넘게 오르면 그 뒤로는 중단
    bars, stopped = [], False
    for k in range(n_bars):
        r = rises[k] if rises else float("nan")
        if r == r and r > max_pct:
            stopped = True
        if not stopped and today_ok[k] and (not rises or r == r):
            bars.append(k + 1)
    if fails and today_ok and any(today_ok) and not any("바닥" in f for f in fails) and "prev_lead" != str(cfg.get("cyan_mode", "today")):
        fails = [f for f in fails if not f.startswith("당일 두께")]   # 뒤쪽 봉에서 두께가 채워지면 그 봉부터 알림
    if not bars and not fails:
        k0 = next((k for k in range(n_bars) if today_ok[k]), None)
        over = next((k for k in range(n_bars) if rises and rises[k] == rises[k] and rises[k] > max_pct), None)
        if k0 is not None and over is not None and over <= k0:
            if k0 == 0:
                fails.append(f"1봉째부터 {rises[0]:+.1f}% (> {max_pct:g}%)")
            else:
                fails.append(f"두께가 {k0 + 1}봉째에야 {cmin:.0%}인데 그 전에 {over + 1}봉째 {rises[over]:+.1f}% (> {max_pct:g}%)")
        else:
            fails.append("알림 갈 봉 없음")
    alerts = len(bars) if rises else None
    score = None
    if model is not None:
        score = model.score_parts(M.feat_vector(f), ch.profile(x))[0]
    return {"x": x, "bottom": bottom, "prev": prev, "lead": lead, "rises": rises, "today": today,
            "alerts": alerts, "bars": bars, "fails": fails, "score": score}


_RED, _RESET = "\033[91m", "\033[0m"


def _color_on() -> bool:
    """검은 창(콘솔)일 때만 색. Windows 10 이상은 가상 터미널 모드를 켜야 색이 나온다."""
    if not getattr(sys.stdout, "isatty", lambda: False)():
        return False
    if os.name == "nt":
        try:
            import ctypes
            k = ctypes.windll.kernel32
            h = k.GetStdHandle(-11)
            m = ctypes.c_uint32()
            if k.GetConsoleMode(h, ctypes.byref(m)):
                k.SetConsoleMode(h, m.value | 0x0004)     # ENABLE_VIRTUAL_TERMINAL_PROCESSING
        except Exception:
            return False
    return True


def red(text: str, ok: bool) -> str:
    """조건을 통과한 값은 빨간색 (콘솔에서만)."""
    return f"{_RED}{text}{_RESET}" if ok and _COLOR else text


_COLOR = False


def _font(size: int = 15):
    from PIL import ImageFont
    for f in ("malgun.ttf", "C:/Windows/Fonts/malgun.ttf", "NanumGothic.ttf",
              "/usr/share/fonts/truetype/nanum/NanumGothic.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except Exception:
            continue
    return None


def draw_values(dr, x: int, y: int, parts: list[tuple[str, bool]], font) -> None:
    """판정 그림에 수치를 쓴다: 조건 통과 = 빨강, 아님 = 회색."""
    if font is None:
        return
    cx = x + 4
    for txt, ok in parts:
        col = "#ff0000" if ok else "#666666"
        dr.rectangle((cx - 1, y - 1, cx + dr.textlength(txt, font=font) + 1, y + font.size + 2), fill="#ffffff")
        dr.text((cx, y), txt, fill=col, font=font)
        cx += int(dr.textlength(txt + " ", font=font))


def clipboard_files(out: Path) -> list[str]:
    """클립보드의 그림(캡처 도구로 복사) 또는 복사한 그림 파일을 판정할 파일 목록으로."""
    try:
        from PIL import ImageGrab
        got = ImageGrab.grabclipboard()
    except Exception as e:
        print(f"클립보드를 읽지 못했습니다: {e}")
        return []
    if isinstance(got, Image.Image):
        import datetime as dt
        f = out / f"clip_{dt.datetime.now():%Y%m%d_%H%M%S}.png"
        got.convert("RGB").save(f)
        print(f"클립보드 그림을 저장했습니다: {f}")
        return [str(f)]
    if isinstance(got, list):
        return [str(x) for x in got if str(x).lower().endswith((".png", ".jpg", ".jpeg", ".bmp"))]
    print("클립보드에 그림이 없습니다. 차트를 캡처 도구(Win+Shift+S)로 복사한 뒤 다시 실행하세요.")
    return []


def known_names() -> dict:
    """watchlist.txt·조건검색 저장 목록에서 코드 → 이름."""
    out = {}
    files = [BASE / "watchlist.txt"] + sorted((BASE / "captures").glob("condition_*.txt"))
    for f in files:
        try:
            for line in f.read_text(encoding="utf-8").splitlines():
                p = line.split("#")[0].split()
                if len(p) >= 2:
                    out.setdefault(p[0], " ".join(p[1:]))
        except Exception:
            pass
    return out


_TITLE: dict = {}


MEMO = BASE / "captures" / "quick_judge" / "종목_기억.txt"


def _memo() -> dict:
    out = {}
    try:
        for line in MEMO.read_text(encoding="utf-8").splitlines():
            p = line.split("\t")
            if len(p) >= 3:
                out[p[0]] = (p[1], p[2])
    except OSError:
        pass
    return out


def _remember(fpath, code: str, name: str) -> None:
    MEMO.parent.mkdir(parents=True, exist_ok=True)
    with open(MEMO, "a", encoding="utf-8") as f:
        f.write(f"{Path(fpath).name}\t{code}\t{name}\n")


def lookup(text: str) -> tuple[str, str]:
    """사용자가 친 코드 또는 이름 → (코드, 이름)."""
    text = (text or "").strip()
    m = price_ocr.CODE_RE.search(text.upper())
    if m:
        code = m.group(1)
        return code, known_names().get(code) or price_ocr.name_by_code(code) or ""
    if text:
        for c, n in known_names().items():
            if n.replace(" ", "") == text.replace(" ", ""):
                return c, n
        cd, nm = price_ocr.code_by_name(text)
        if cd:
            return cd, nm
        return "", text
    return "", ""


def resolve_title(img, boxes, cfg: dict, fpath=None, ask: bool = False) -> dict:
    """종목 찾기 순서 (글자 인식에만 기대지 않도록):
    1) 전에 이 그림에 입력해 둔 종목 (captures/quick_judge/종목_기억.txt)
    2) 파일 이름에 든 종목코드 (예: 에임드바이오_0009K0.jpg)
    3) 그림 글자 인식 → 코드가 읽히면 목록·네이버로 이름 / 이름만 읽히면 목록·네이버 검색으로 확인
    4) 그래도 없고 ask 면 화면에서 코드나 이름을 물어보고 기억해 둔다."""
    if fpath is not None:
        mm = _memo().get(Path(fpath).name)
        if mm:
            t = {"code": mm[0], "name": mm[1], "src": "기억"}
            _TITLE["t"] = t
            return t
        m = price_ocr.CODE_RE.search(Path(fpath).stem.upper())
        if m:
            code = m.group(1)
            t = {"code": code, "name": known_names().get(code) or price_ocr.name_by_code(code) or "", "src": "파일 이름"}
            t.update({k: v for k, v in price_ocr.read_title(img, boxes, cfg).items() if k == "month_day"})
            _TITLE["t"] = t
            return t
    t = _resolve_ocr(img, boxes, cfg)
    if ask and fpath is not None and not (t.get("code") and t.get("name")):
        try:
            got = input(f"\n  ▶ {Path(fpath).name}: 종목을 못 읽었습니다. 종목코드나 종목명을 입력하세요 (엔터=건너뜀): ")
        except EOFError:
            got = ""
        code, name = lookup(got)
        if code or name:
            t.update(code=code, name=name, src="입력")
            _remember(fpath, code, name)
            print("    → 기억해 둡니다. 다음부터 이 그림은 묻지 않습니다.")
    _TITLE["t"] = t
    return t


def _resolve_ocr(img, boxes, cfg: dict) -> dict:
    """그림에서 종목코드·이름을 읽고, 코드만 읽혔으면 watchlist·조건검색 목록 → 네이버 증권 순으로 이름을 찾는다."""
    t = dict(price_ocr.read_title(img, boxes, cfg))
    code = t.get("code", "")
    if code:
        nm = known_names().get(code) or price_ocr.name_by_code(code)
        if nm:
            t["name_ocr"], t["name"] = t.get("name", ""), nm
        elif t.get("name"):
            # 코드는 읽었지만 이름 확인(네이버)이 안 됨 → 그림에서 읽은 이름은 틀릴 수 있다고 표시
            t["name_ocr"], t["name"] = t["name"], t["name"] + "?"
    elif t.get("name"):
        # 코드를 못 읽었으면 차트에서 읽은 한글 이름이 깨졌을 수 있음 → 확인된 이름만 쓴다
        #  1) 아는 종목(watchlist·조건검색 목록) 이름과 충분히 비슷하면 그 종목
        #  2) 네이버 증권 종목 검색에 그 이름이 정확히 있으면 그 종목(코드도 얻음)
        #  3) 아니면 '못 읽음'
        import difflib
        names = known_names()
        cands = [t["name"]] + [n for n in (t.get("name_box"),) if n and n != t["name"]]
        hit = None
        for nm in cands:
            best = max(names.items(), key=lambda kv: difflib.SequenceMatcher(None, nm, kv[1]).ratio(),
                       default=None)
            if best and difflib.SequenceMatcher(None, nm, best[1]).ratio() >= 0.6:
                hit = best
                break
            cd, full = price_ocr.code_by_name(nm)
            if cd:
                hit = (cd, full)
                break
        t["name_ocr"] = t["name"]
        t["code"], t["name"] = hit if hit else ("", "")
    return t


def stock_title(img, boxes, cfg: dict, fpath) -> str:
    """'케이엔더블유 (105330) 7,010원 ▲1,350 (+23.85%) · 파일명'. 못 읽으면 파일명만."""
    t = _TITLE.get("t") or resolve_title(img, boxes, cfg, fpath)
    code, name = t.get("code", ""), t.get("name", "")
    head = f"{name} ({code})" if name and code else (name or code)
    q = price_ocr.quote_text(_TITLE["quote"] if "quote" in _TITLE else price_ocr.read_quote(img, boxes, cfg))
    parts = [p for p in (head, q) if p]
    title = (" ".join(parts) + f"  · {Path(fpath).name}") if parts else Path(fpath).name
    return title + "\n날짜: " + chart_date(t, fpath)


def chart_date(t: dict, fpath) -> str:
    """차트 날짜: 도구 줄 날짜 칸(월/일) → 파일 이름의 20261207 같은 날짜 → 파일 수정 날짜."""
    import datetime as dt
    import re
    today = dt.date.today()
    if t.get("month_day"):
        m, d = t["month_day"]
        try:
            day = dt.date(today.year, m, d)
            if day > today:
                day = dt.date(today.year - 1, m, d)
            return price_ocr.date_text(day) + " (차트 날짜 칸)"
        except ValueError:
            pass
    mm = re.search(r"(20\d{2})[-_.]?(\d{2})[-_.]?(\d{2})", Path(fpath).name)
    if mm:
        try:
            return price_ocr.date_text(dt.date(*map(int, mm.groups()))) + " (파일 이름, 받은 날짜일 수 있음)"
        except ValueError:
            pass
    try:
        return price_ocr.date_text(dt.datetime.fromtimestamp(Path(fpath).stat().st_mtime)) + " (파일 날짜)"
    except OSError:
        return "알 수 없음"


LAST_HITS: list = []      # 마지막 main() 에서 알림 보낸 종목 (test_run 집계용)
LAST_LIVE: list = []      # 패턴 급락마다 (지금 몇 봉째, 지금 봉에 알림이 가는지) — test_run --follow 용


def send_sim(cfg: dict, text: str, image: Path) -> None:
    """config 의 알림 채널로 시험 알림을 보낸다 (sent.json 에는 기록 안 함)."""
    from slack_notify import Slack
    ch = (cfg.get("notify") or {}).get("channels") or ["slack"]
    ch = [str(c).strip().lower() for c in (ch if isinstance(ch, list) else str(ch).split(","))]
    slack = None
    if "slack" in ch:
        try:
            slack = Slack.from_config(cfg)
            print("  → Slack 전송:", slack.send(text, image))
        except Exception as e:
            print("  → Slack 전송 실패:", e)
    if "discord" in ch:
        try:
            from discord_notify import Discord
            print("  → 디스코드 전송:", Discord.from_config(cfg).send(text, image))
        except Exception as e:
            print("  → 디스코드 전송 실패:", e)
    if "kakao" in ch:
        try:
            from kakao_notify import Kakao
            k = Kakao(cfg, BASE / cfg.get("output_dir", "captures") / "kakao_token.json")
            k.send(text[:200], k.link_for("", getattr(slack, "team_id", "") if slack else "",
                                          slack.channel if slack else ""))
            print("  → 카카오 전송: 완료")
        except Exception as e:
            print("  → 카카오 전송 실패:", e)


def record_test_db(path: Path, db_hits: list, a, tt: dict, n_bars: int, image: Path) -> None:
    """보낸 [시험] 알림을 시험 알림 DB 에 기록 (운영 alerts.db 와 같은 형식, 다른 파일).
    --live(따라가기)면 지금 봉 하나, 아니면 패턴 뒤 지금까지 알림이 갔을 봉들을 1봉째 INSERT, 나머지 UPDATE."""
    import datetime as dt
    from alert_db import AlertDB, add_minutes
    try:
        db = AlertDB(path)
        code = a.code or tt.get("code") or Path(image).stem
        name = a.name or tt.get("name") or ""
        day = dt.date.today().isoformat()
        quote = _TITLE.get("quote") or {}
        for x, now_bar, r in db_hits:
            pt = add_minutes(a.today, -10 * (now_bar - 1)) if a.today else f"x{x}"
            bars = [now_bar] if a.live else [b for b in r["bars"] if b <= min(now_bar, n_bars)] or [min(now_bar, n_bars)]
            for b in sorted(bars):
                rise = r["rises"][b - 1] if r["rises"] and b <= len(r["rises"]) else None
                db.record(day=day, code=code, name=name, pattern_time=pt,
                          bar=add_minutes(pt, 10 * (b - 1)) if a.today else "", bar_no=min(b, 6),
                          score=r.get("score"), price=quote.get("price") if b == now_bar else None,
                          pct=quote.get("pct") if b == now_bar else None,
                          surge_pct=None if rise is None or rise != rise else round(rise, 2),
                          channels="시험", image=str(image))
        print(f"  → 시험 알림 DB 기록: {path.name} ({code} {name})")
    except Exception as e:
        print(f"  → 시험 알림 DB 기록 실패: {e}")


LAST_REASONS: list = []      # --quiet-fail 때 패턴이 아닌 종목별 탈락 사유 [(이름, [사유…])]


def main(argv=None):
    global _COLOR
    _COLOR = _color_on()
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="*", help="차트 그림 (없으면 클립보드 그림)")
    ap.add_argument("--send", action="store_true", help="패턴이면 실제 알림 채널로 [시뮬 테스트] 알림 전송")
    ap.add_argument("--ask", action="store_true", help="종목을 못 읽으면 화면에서 코드·이름을 물어봄 (sim.bat)")
    ap.add_argument("--axis", help="가격축 직접 지정 '87:20000,279:14000' (y픽셀:가격, 2개 이상)")
    ap.add_argument("--tag", default="[시뮬 테스트]", help="알림 앞에 붙일 표시 (test_run 은 '[시험]')")
    ap.add_argument("--quiet-fail", metavar="FILE", help="패턴이 아닌 종목의 판정 내용은 검은 창 대신 이 파일에 남김 (test_run)")
    ap.add_argument("--today", metavar="HHMM", help="오늘 급락만 본다 (HHMM = 마지막 봉 시각, 예 1530)")
    ap.add_argument("--db", metavar="FILE", help="보낸 [시험] 알림을 이 SQLite 파일(시험 알림 DB)에 기록 (test_run)")
    ap.add_argument("--code", help="종목코드 (글자 인식 대신, test_run 이 넘김)")
    ap.add_argument("--name", help="종목명 (글자 인식 대신)")
    ap.add_argument("--live", action="store_true",
                    help="장중처럼 '지금 봉'에 알림이 가는 패턴만 패턴으로 침 (test_run --follow)")
    a = ap.parse_args(argv)
    LAST_HITS.clear()
    LAST_LIVE.clear()
    cfg = load_config(BASE / "config.yaml")
    out = BASE / cfg.get("output_dir", "captures") / "quick_judge"
    out.mkdir(parents=True, exist_ok=True)
    mp = BASE / "models" / "pattern_model.json"
    model = M.PatternModel.load(mp) if mp.exists() else None
    n_bars = int(cfg.get("surge_bars") or 6)
    files = a.files or clipboard_files(out)
    if not files:
        return 1
    LAST_REASONS.clear()
    buf: list[str] = []
    quiet = Path(a.quiet_fail) if a.quiet_fail else None
    plog = logging.getLogger("price")
    old_level = plog.level
    if quiet:
        plog.setLevel(logging.WARNING)       # 글자 인식 진단 줄도 검은 창에는 안 찍음

    def say(*args, **kw):
        buf.append(" ".join(str(x) for x in args))

    def flush(hit: bool, reasons: set, label: str):
        """패턴이면 검은 창에, 아니면(--quiet-fail) 파일에만 남긴다."""
        text = "\n".join(buf)
        if hit or not quiet:
            print(text)
        else:
            try:
                quiet.parent.mkdir(parents=True, exist_ok=True)
                with open(quiet, "a", encoding="utf-8") as f:
                    f.write(re.sub(r"\x1b\[[0-9;]*m", "", text) + "\n")
            except Exception as e:
                print(f"판정 기록 파일 쓰기 실패: {e}")
            LAST_REASONS.append((label, sorted(reasons) or ["알 수 없음"]))
        buf.clear()

    for fpath in files:
        name = Path(fpath).name
        buf.clear()
        reasons: set[str] = set()
        try:
            raw = Image.open(fpath).convert("RGB")
            img, _ = screenshot_crop.crop_chart(raw)
            boxes = panels.split_panels(img)
            if len(boxes) < 2 and img.size != raw.size:   # 잘라내기가 틀렸으면(흰 바탕이 많은 차트) 원본 그대로
                img, boxes = raw, panels.split_panels(raw)
            ch = M.Chart(img, boxes)
        except Exception as e:
            say(f"\n■ {name}: 읽기 실패 ({e})")
            flush(False, {"그림 읽기 실패"}, name)
            continue
        axis = parse_axis(a.axis) if a.axis else price_ocr.read_axis(img, boxes, cfg)
        lo = boxes[1].left + 15
        if a.today:
            import predict
            lo = max(lo, predict.today_start_x(ch, a.today))
        drops = [d for d in ch.drop_points(lo, ch.latest_x)]
        _TITLE.clear()
        tt = resolve_title(img, boxes, cfg, fpath, ask=a.ask)
        _TITLE["quote"] = price_ocr.read_quote(img, boxes, cfg)
        tdbg = price_ocr.save_title_debug(out, Path(fpath).stem)
        name = f"{name}  [종목: {(tt.get('name') or '') + ' ' + (tt.get('code') or '') if (tt.get('name') or tt.get('code')) else '못 읽음'}]"
        if not (tt.get("code") and tt.get("name") and _TITLE.get("quote")) and tdbg:
            name += f"\n   (종목·현재가 읽기 확인 파일: {tdbg} — 같은 폴더 _title.png, _quote.png 와 함께 보내 주세요)"
        name += f"  {chart_date(tt, fpath)}"
        say(f"\n■ {name}   급락 {len(drops)}곳")
        if not axis:
            why = price_ocr.LAST_AXIS.get("why") or "알 수 없음"
            dbg = price_ocr.save_axis_debug(out, Path(fpath).stem)
            say(f"   ⚠ 가격축 못 읽음 ({why}) → 상승률 생략. --axis 로 직접 지정 가능"
                  + (f"\n     원인 확인 파일: {dbg} (같은 폴더의 *_axis*.png 와 함께 보내 주세요)" if dbg else ""))
        im = img.copy()
        dr = ImageDraw.Draw(im)
        FONT = _font()
        hits = []
        db_hits = []        # 시험 알림 DB 에 남길 패턴 (x, 지금 몇 봉째, 판정 결과)
        for x in drops:
            r = judge_drop(ch, x, cfg, axis, model)
            ok = not r["fails"]
            now_bar = int(round((ch.latest_x - x) / M.bar_px(boxes))) + 1   # 지금이 패턴 뒤 몇 봉째
            if ok:
                LAST_LIVE.append((now_bar, now_bar in r["bars"]))
            if ok and a.live and not (now_bar <= n_bars and now_bar in r["bars"]):
                ok = False
                r["fails"] = [f"지금 {now_bar}봉째라 알림 없음"]
            rs = " ".join(f"{k}봉{v:+.0f}%" for k, v in enumerate(r["rises"], 1) if v == v)
            verdict = (f"★ 패턴 {now_bar}봉째 알림" if ok and a.live
                       else f"★ 패턴 → 알림 봉: {', '.join(f'{b}봉째' for b in r['bars'])}" if ok and r["alerts"] is not None
                       else f"★ 패턴 (상승률 미확인, 두께 통과 봉: {', '.join(map(str, r['bars']))})" if ok
                       else "✗ 아님: " + ", ".join(r["fails"]))
            sc = f" 점수 {r['score']:.2f}" if r["score"] is not None else ""
            bmin = float(cfg.get("blue_bottom_min") or 0.90)
            cmin = float(cfg.get("cyan_min") or 0.30)
            pmax = float(cfg.get("surge_max_pct") or 7)
            b_ok = r["bottom"] == r["bottom"] and r["bottom"] >= bmin
            t_ok = [t == t and t >= cmin for t in r["today"]]
            r_ok = [v == v and v <= pmax for v in r["rises"]]
            rs_c = " ".join(red(f"{k}봉{v:+.0f}%", r_ok[k - 1]) for k, v in enumerate(r["rises"], 1) if v == v)
            say(f"  x={x:4d}  바닥 {red(format(r['bottom'], '.0%'), b_ok)}  당일 두께 "
                  f"{red(format(r['today'][0], '.0%'), t_ok[0])}(1봉)~{red(format(r['today'][-1], '.0%'), t_ok[-1])}(6봉)"
                  f"{sc}\n          {rs_c}\n          {verdict}")
            parts = [(f"바닥 {r['bottom']:.0%}", b_ok), (f"두께 {r['today'][0]:.0%}~{r['today'][-1]:.0%}", t_ok[0] or t_ok[-1])]
            parts += [(f"{k}봉{v:+.0f}%", r_ok[k - 1]) for k, v in enumerate(r["rises"], 1) if v == v]
            draw_values(dr, x, (boxes[1].top if len(boxes) > 1 else boxes[0].top) + 4, parts, FONT)
            if not ok:
                for f_ in r["fails"]:
                    reasons.add("바닥 미달" if f_.startswith("바닥") else "두께 부족" if "두께" in f_ and ">" not in f_
                                else "상승률 초과" if ">" in f_ else "알림 갈 봉 없음")
            if ok:
                db_hits.append((x, now_bar, r))
                hits.append(f"급락 x={x}: 바닥 {r['bottom']:.0%}, 당일 두께 {r['today'][0]:.0%}"
                            + (f"\n  상승률 {rs}" if rs else "")
                            + f"\n  {verdict}")
            col = "#ff0000" if ok else "#888888"
            dr.line((x, boxes[0].top, x, boxes[-1].bottom), fill=col, width=2)
            if ok and r["bars"]:
                x2 = x + int(max(r["bars"]) * M.bar_px(boxes))
                dr.rectangle((x, boxes[0].top + 2, x2, boxes[0].bottom - 2), outline="#ffcc00", width=2)
        jpath = out / f"{Path(fpath).stem}_judge.png"
        im.save(jpath)
        if hits:
            LAST_HITS.append(f"{tt.get('name') or ''} {tt.get('code') or ''}".strip() or Path(fpath).stem)
        if a.send:
            if hits:
                note = "" if axis else f"\n⚠ 가격축 못 읽음({price_ocr.LAST_AXIS.get('why') or '?'}) → 상승률 7% 규칙 미적용"
                title = stock_title(img, boxes, cfg, fpath)
                send_sim(cfg, f"🧪 {a.tag} {title}\n" + "\n".join(hits) + note, jpath)
                if a.db:
                    record_test_db(Path(a.db), db_hits, a, tt, n_bars, jpath)
            else:
                say("  → 패턴이 없어 알림을 보내지 않습니다.")
        if not drops:
            reasons.add("오늘 급락 없음")
        flush(bool(hits), reasons, name)
    plog.setLevel(old_level)
    if not a.quiet_fail:
        print(f"\n표시 그림: {out}  (빨간 선 = 패턴, 노란 상자 = 알림 가는 봉 {n_bars}개 중)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
