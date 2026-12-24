"""4단계: 캡처 → 패턴 판정 → Slack 알림 (주문 없음, 알림만).

  python alert.py                 장중 10분봉 마감마다: 관심종목 캡처 → 판정 → ★ 이면 Slack
  python alert.py --once          지금 한 바퀴만
  python alert.py --once --codes 006920,005930
  python alert.py --dry-run       Slack 으로 보내지 않고 화면에만 알림 내용 출력
  python alert.py --replay 2026-12-07   영웅문 없이, 그 날짜에 이미 캡처한 그림으로 판정·알림 시험
                                        (--dry-run 과 같이 쓰면 Slack 에도 안 보냄)

한 패턴은 패턴 봉(1봉째)부터 6봉째까지 봉마다 알립니다 (그 사이 7% 넘게 오르면 중단).
같은 종목에서 하루에 따라가는 패턴 수는 alert.max_patterns_per_code_per_day (기본 1).
보낸 기록: captures/alerts/sent.json   판정 기록: captures/predictions.csv (3단계와 같은 파일)
"""
from __future__ import annotations

import dpi  # noqa: F401  멀티 모니터·화면 배율 좌표 (화면 모듈보다 먼저)
import argparse
import csv
import datetime as dt
import json
import logging
import os
import sys
import time
from pathlib import Path

from PIL import Image

import alert_results
import labels_io as L
import market_days
import missed_results
import pattern_model as M
import predict as P
import price_ocr
import slack_labels
from capture import load_config, load_watchlist, next_run, parse_hm, run_round, safe
from alert_db import AlertDB
import stock_db
from stock_db import source_set
from discord_notify import Discord, DiscordError
from kakao_notify import Kakao, KakaoError
from slack_notify import Slack, SlackError

BASE = Path(__file__).resolve().parent
log = logging.getLogger("alert")


# ------------------------------------------------------------------ 보낸 기록 (당일 중복 방지)
class SentLog:
    def __init__(self, path: Path, keep_days: int = 14):
        self.path = path
        self.keep_days = keep_days
        try:
            self.data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            self.data = {}

    def entries(self, day: str, code: str) -> list[dict]:
        return list(self.data.get(day, {}).get(code, []))

    def has_note(self, day: str, key: str) -> bool:
        return key in self.data.get(day, {}).get("_notes", [])

    def add(self, day: str, code: str, info: dict):
        self.data.setdefault(day, {}).setdefault(code, []).append(info)
        self._save()

    def add_note(self, day: str, key: str):
        self.data.setdefault(day, {}).setdefault("_notes", []).append(key)
        self._save()

    def _save(self):
        cut = (dt.date.today() - dt.timedelta(days=self.keep_days)).isoformat()
        self.data = {d: v for d, v in self.data.items() if d >= cut}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)


# ------------------------------------------------------------------ 패턴 구분 (같은 패턴은 1~6봉째까지 봉마다 1번씩)
def pattern_time(bar: str, bar_no: int, bar_min: int = 10) -> str:
    """캡처 봉(HHMM)과 몇 봉째인지로 패턴 봉 시각(HHMM)을 구한다. 시각을 모르면 ''."""
    if not (bar and bar.isdigit() and len(bar) == 4):
        return ""
    t = int(bar[:2]) * 60 + int(bar[2:]) - (int(bar_no) - 1) * bar_min
    return f"{t // 60:02d}{t % 60:02d}"


def _mins(hhmm: str) -> int:
    return int(hhmm[:2]) * 60 + int(hhmm[2:])


def same_pattern(a: str, b: str, tol_min: int = 20) -> bool:
    if not a or not b:
        return a == b
    return abs(_mins(a) - _mins(b)) <= tol_min


# ------------------------------------------------------------------ 메시지
def late_minutes(day: str, cfg: dict) -> int:
    """그날 장이 9시보다 늦게 연 분 (새해 첫 거래일 60)."""
    try:
        return int(market_days.open_delay(dt.date.fromisoformat(day), cfg).total_seconds() // 60)
    except ValueError:
        return 0


def bar_text(bar: str) -> str:
    return f"{bar[:2]}:{bar[2:]}봉" if bar and bar.isdigit() and len(bar) == 4 else (bar or "-")


def make_message(row: dict, res: dict, quote: dict | None = None) -> str:
    name, code = row.get("name") or "", row.get("code") or ""
    title = f"{name} ({code})" if name and code else (name or code or Path(row["image"]).stem)
    cap = (row.get("captured_at") or "").replace("T", " ")
    n, nmax = res.get("bar_no", 1), res.get("surge_bars", 6)
    head = ":rotating_light: *패턴 감지*" if n == 1 else f":repeat: *패턴 {n}봉째*"
    pt = res.get("pattern_time", "")
    lines = [
        f"{head} [{n}/{nmax}봉] {title}" + (f"  {quote['price']:,}원 {quote['pct']:+.2f}%" if quote else ""),
        f"• 날짜·시각: *{price_ocr.date_text(row.get('date', ''))} {bar_text(row.get('bar', ''))}*"
        + (f" (캡처 {cap[11:19]})" if cap else ""),
        f"• 현재가: *{price_ocr.quote_text(quote)}*" if quote else "• 현재가: (읽지 못함)",
    ]
    if res.get("rule_only"):
        lines.append("• 판정: 규칙(바닥·두께·상승률)")
    else:
        lines.append(f"• 점수: *{res['score']:.2f}* (기준 {float(res['threshold']):.2f}) · 특징 {res['score_feat']:.2f} · 모양 {res['score_shape']:.2f}")
    if res.get("surge_pct", "") == "":   # %를 못 읽었을 때만 픽셀 기준 표시
        lines.append(f"• 패턴 시점 이후 가격 상승(픽셀): {res['rise_since']} (급등 차단 {float(res['price_gate']):.2f})")
    lines.append(f"• 패턴 봉: {bar_text(pt) if pt else '-'} (지금 {n}봉째, {nmax}봉째까지 봉마다 알림)")
    if res.get("surge_pct", "") != "":
        lines.append(f"• 패턴 시점 뒤 상승률: {float(res['surge_pct']):+.1f}% "
                     f"({res.get('surge_max_pct', 7):g}% 넘으면 알림 중단)")
    if res.get("nearest"):
        lines.append(f"• 비슷한 예: {res['nearest']}")
    lines.append("_자동 판정 알림입니다. 주문은 하지 않습니다._")
    return "\n".join(lines)


def make_kakao_text(row: dict, res: dict, quote: dict | None = None) -> str:
    """카카오용 짧은 글 (200자 제한)."""
    name, code = row.get("name") or "", row.get("code") or ""
    n, nmax = res.get("bar_no", 1), res.get("surge_bars", 6)
    lines = [("🚨 패턴 감지" if n == 1 else "🔁 패턴") + f" [{n}/{nmax}봉]",
             f"{name} ({code})" if name else code]
    if quote:
        lines.append(price_ocr.quote_text(quote))
    pt = res.get("pattern_time", "")
    lines.append(f"{price_ocr.date_text(row.get('date', ''))} {bar_text(row.get('bar', ''))}")
    lines.append(("규칙 판정" if res.get("rule_only") else f"점수 {res['score']:.2f}")
                 + (f" · 패턴봉 {bar_text(pt)}" if pt else ""))
    if res.get("surge_pct", "") != "":
        lines.append(f"패턴 뒤 {float(res['surge_pct']):+.1f}% ({float(res.get('surge_max_pct', 7)):g}%↑ 중단)")
    return "\n".join(lines)


class NotifyError(RuntimeError):
    pass


class DayStats:
    """오늘 판정·실패·알림 수 (종료 알림에 넣음)."""
    def __init__(self):
        self.rounds = 0                       # 처리한 봉 수
        self.judged = 0                       # 판정한 횟수 (종목 × 봉)
        self.codes: set[str] = set()          # 판정한 종목
        self.no_window = 0                    # 차트 창을 못 찾은 봉
        self.empty = 0                        # 종목이 하나도 없던 봉
        self.capture_fail: dict[str, int] = {}
        self.judge_fail: dict[str, int] = {}
        self.sent = 0
        self.sent_codes: set[str] = set()
        self.send_fail = 0

    def text(self) -> str:
        if not self.rounds:
            return "오늘은 처리한 봉이 없습니다."

        def fails(d):
            top = sorted(d, key=lambda c: -d[c])
            return f"{sum(d.values())}번 ({', '.join(top[:5])}{f' 외 {len(top) - 5}종목' if len(top) > 5 else ''})"
        lines = [f"판정 {len(self.codes)}종목 · {self.rounds}봉 (모두 {self.judged}번)",
                 "캡처 실패 " + (fails(self.capture_fail) if self.capture_fail else "없음")]
        if self.judge_fail:
            lines.append("판정 실패 " + fails(self.judge_fail))
        if self.no_window:
            lines.append(f"차트 창을 못 찾은 봉 {self.no_window}개")
        if self.empty:
            lines.append(f"종목 목록이 비어 있던 봉 {self.empty}개 (조건검색 확인)")
        lines.append(f"알림 {self.sent}건 ({len(self.sent_codes)}종목)" if self.sent else "알림 0건")
        if self.send_fail:
            lines.append(f"전송 실패 {self.send_fail}건")
        trouble = self.capture_fail or self.judge_fail or self.no_window or self.empty or self.send_fail
        if not self.judged:
            lines.append("→ 한 번도 판정하지 못했습니다. 영웅문과 로그를 확인하세요.")
        elif not self.sent:
            lines.append("→ 알린 패턴은 없지만 빠진 판정이 있습니다." if trouble else "→ 모두 판정했고 패턴이 없었습니다.")
        return "\n".join(lines)


# ------------------------------------------------------------------ 판정 + 알림
class Alerter:
    def __init__(self, cfg: dict, dry_run: bool = False):
        self.cfg = cfg
        self.root = BASE / cfg.get("output_dir", "captures")
        self.acfg = cfg.get("alert") or {}
        # 종목당 하루에 따라갈 패턴 수 (한 패턴은 1~6봉째까지 봉마다 알림)
        self.max_per_day = int(self.acfg.get("max_patterns_per_code_per_day")
                               or self.acfg.get("max_per_code_per_day") or 1)
        self.dry = dry_run
        self.model = P.load_model(P.MODEL_PATH)
        self.sent = SentLog(self.root / "alerts" / "sent.json")
        self.stats = DayStats()
        ch = (cfg.get("notify") or {}).get("channels") or ["slack"]
        self.channels = [str(c).strip().lower() for c in (ch if isinstance(ch, list) else str(ch).split(","))]
        bad = [c for c in self.channels if c not in ("slack", "kakao", "discord")]
        if bad:
            raise NotifyError(f"notify.channels 에 모르는 값: {bad} (slack, kakao, discord 중에서)")
        self.slack = Slack.from_config(cfg) if (not dry_run and "slack" in self.channels) else None
        self.kakao = (Kakao(cfg, self.root / "kakao_token.json")
                      if (not dry_run and "kakao" in self.channels) else None)
        self.discord = Discord.from_config(cfg) if (not dry_run and "discord" in self.channels) else None
        self.hint = "\n_" + slack_labels.HINT + "_" if slack_labels.enabled(cfg) else ""
        self.send_image = (cfg.get("slack") or {}).get("send_image", True) is not False
        dbc = cfg.get("db") or {}
        self.db = (AlertDB(BASE / str(dbc.get("path") or "captures/alerts.db"))
                   if dbc.get("enabled", False) is True and not dry_run else None)

    def check_slack(self):
        if self.slack:
            who = self.slack.check()
            log.info("Slack 연결 확인: %s, 채널 %s", who, self.slack.channel)
        if self.kakao:
            self.kakao.access_token()      # 로그인 안 됐으면 여기서 KakaoError
            log.info("카카오 연결 확인 (나에게 보내기)")
        if self.discord:
            log.info("디스코드 사용 (%s)", "웹훅" if self.discord.webhook else f"봇, 채널 {self.discord.channel}")
        if self.db:
            log.info("알림 기록 DB: %s", self.db.path)
        log.info("알림 채널: %s", ", ".join(self.channels))

    def notify(self, text: str, image: Path | None = None, kakao_text: str | None = None,
               code: str = "") -> str:
        """설정한 채널로 보낸다. 하나라도 성공하면 성공으로 보고, 모두 실패하면 NotifyError."""
        if self.dry:
            log.info("[보내지 않음 --dry-run] 채널 %s\n%s%s%s", ",".join(self.channels), text,
                     f"\n그림: {image}" if image else "",
                     f"\n[카카오]\n{kakao_text}" if kakao_text and "kakao" in self.channels else "")
            return "dry-run"
        done, errs = [], []
        if self.slack:
            try:
                done.append("Slack " + self.slack.send(text + (self.hint if code else ""), image if self.send_image else None))
            except SlackError as e:
                errs.append(f"Slack: {e}")
        if self.kakao:
            try:
                link = self.kakao.link_for(code, getattr(self.slack, "team_id", "") if self.slack else "",
                                           self.slack.channel if self.slack else "")
                self.kakao.send(kakao_text or text, link)
                done.append("카카오")
            except KakaoError as e:
                errs.append(f"카카오: {e}")
        if self.discord:
            try:
                done.append("디스코드 " + self.discord.send(text, image if self.send_image else None))
            except DiscordError as e:
                errs.append(f"디스코드: {e}")
        for e in errs:
            log.error("전송 실패 %s", e)
        if not done:
            raise NotifyError("; ".join(errs) or "보낼 채널이 없습니다")
        return ", ".join(done)

    def notify_once_a_day(self, key: str, text: str):
        """창을 못 찾음 같은 문제는 하루 한 번만 알린다."""
        day = dt.date.today().isoformat()
        if (self.acfg.get("notify_errors", True) is False) or self.sent.has_note(day, key):
            return
        try:
            self.notify(text, kakao_text=text)
            self.sent.add_note(day, key)
        except NotifyError as e:
            log.error("알림 전송 실패: %s", e)

    def open_patterns(self, day: str, bar: str) -> list[tuple[str, str]]:
        """오늘 알린 패턴 중 bar 봉에 아직 6봉째가 지나지 않은 종목 (끝내는 시각 뒤에 이어서 볼 것)."""
        last, step = int(self.cfg.get("surge_bars") or 6), int(self.cfg.get("bar_minutes", 10))
        out = []
        for code, ents in (self.sent.data.get(day) or {}).items():
            if code == "_notes":
                continue
            left = [e for e in ents if e.get("pattern") and (_mins(bar) - _mins(e["pattern"])) // step < last]
            if left:
                out.append((code, next((e["name"] for e in ents if e.get("name")), "")))
        return out

    def process(self, rows: list[dict], known_only: bool = False) -> int:
        """캡처 행들을 판정하고 ★ 이면 Slack 으로 보낸다. 보낸 개수를 돌려준다.
        known_only: 이미 알린 패턴만 이어서 알리고 새 패턴은 알리지 않음."""
        if not rows:
            return 0
        run_at = dt.datetime.now().isoformat(timespec="seconds")
        pred_path = self.root / "predictions.csv"
        new = not pred_path.exists()
        n_sent = 0
        with open(pred_path, "a", newline="", encoding="utf-8-sig") as fo:
            w = csv.DictWriter(fo, fieldnames=P.PRED_FIELDS, extrasaction="ignore")
            if new:
                w.writeheader()
            for r in rows:
                label = " ".join(x for x in (r.get("code"), r.get("name")) if x) or r.get("image", "")
                try:
                    ch = M.Chart(Image.open(BASE / r["image"]), L.boxes_of(r))
                    late = late_minutes(r.get("date", ""), self.cfg)
                    res = P.judge(self.model, ch, r.get("bar", ""), self.cfg, late_min=late)
                except Exception as e:
                    log.warning("%s 판정 실패: %s", label, e)
                    self.stats.judge_fail[label] = self.stats.judge_fail.get(label, 0) + 1
                    continue
                self.stats.judged += 1
                self.stats.codes.add(r.get("code") or r["image"])
                res.update({k: r.get(k, "") for k in ("date", "bar", "code", "name", "image")})
                res["run_at"] = run_at
                w.writerow(res)
                fo.flush()
                if not res["alert"]:
                    log.info("  -  %s 점수 %.2f (%s)", label, res["score"], res["reason"])
                    continue
                day = r.get("date") or dt.date.today().isoformat()
                key = r.get("code") or r["image"]
                n = int(res.get("bar_no") or 1)
                pt = pattern_time(r.get("bar", ""), n)
                res["pattern_time"] = pt
                ents = self.sent.entries(day, key)
                same = [e for e in ents if same_pattern(e.get("pattern", ""), pt)]
                if same:
                    if max(int(e.get("bar_no", 1)) for e in same) >= n:
                        log.info("★ %s %d봉째 → 이미 보냄, 건너뜀", label, n)
                        continue
                elif known_only:
                    log.info("★ %s 새 패턴(%s) → 끝내는 시각이 지나 건너뜀", label, pt)
                    continue
                else:
                    pats = {e.get("pattern", "") for e in ents}
                    if len(pats) >= self.max_per_day:
                        log.info("★ %s 새 패턴(%s) → 오늘 이미 패턴 %d개 알림, 건너뜀", label, pt, len(pats))
                        continue
                out = self.root / "alerts" / day
                out.mkdir(parents=True, exist_ok=True)
                img_path = out / f"{r.get('bar', '')}_{safe(Path(r['image']).stem)}.png".lstrip("_")
                start = max(P.today_start_x(ch, r.get("bar", ""), late), ch.boxes[1].left)
                P.draw(ch, res, start).save(img_path)
                quote = price_ocr.read_quote(ch.img, ch.boxes, self.cfg)
                text = make_message(r, res, quote)
                try:
                    how = self.notify(text, img_path, make_kakao_text(r, res, quote), r.get("code", ""))
                except NotifyError as e:
                    # 기록하지 않으므로 다음 봉에 다시 시도된다
                    log.error("★ %s 알림 전송 실패 (다음 봉에 다시 시도): %s", label, e)
                    self.stats.send_fail += 1
                    continue
                if not self.dry:
                    self.sent.add(day, key, {"name": r.get("name", ""), "bar": r.get("bar", ""), "pattern": pt, "bar_no": n,
                                             "score": res["score"],
                                             "price": quote.get("price", ""), "pct": quote.get("pct", ""),
                                             "sent_at": dt.datetime.now().isoformat(timespec="seconds"),
                                             "image": str(img_path.relative_to(BASE))})
                if self.db:
                    try:
                        op = self.db.record(day=day, code=r.get("code") or key, name=r.get("name", ""),
                                            pattern_time=pt, bar=r.get("bar", ""), bar_no=n, score=res["score"],
                                            price=quote.get("price"), pct=quote.get("pct"),
                                            surge_pct=res.get("surge_pct"), channels=how,
                                            image=str(img_path.relative_to(BASE)))
                        log.info("  DB %s (%s %s 패턴 %s, %d봉째)", op, r.get("code"), r.get("name", ""), pt, n)
                    except Exception as e:      # DB 문제로 알림이 멈추지 않게
                        log.error("  DB 기록 실패: %s", e)
                n_sent += 1
                self.stats.sent += 1
                self.stats.sent_codes.add(key)
                log.info("★ %s %d봉째 점수 %.2f → 알림 (%s)", label, n, res["score"], how)
        return n_sent


# ------------------------------------------------------------------ 종목 목록
_COND_CACHE: dict = {}
_COND_FORCE = [False]       # 장중에 다시 켰을 때: 오늘 저장한 목록 대신 지금 바로 조건검색을 다시 읽음


def prepare_windows(cfg: dict, use_cond: bool) -> None:
    """운영 시작 때 full_test 2~3단계와 같게: 영웅문을 정한 모니터로 옮겨 전체창, 조건검색 창·차트 창 열고 전체창."""
    import condition_list
    import win
    chart_kw = cfg["window_keyword"]
    cond_kw = condition_list.cond_keyword(cfg)
    maxi = cfg.get("chart_maximize", True)
    mon = win.pick_monitor(cfg.get("chart_monitor", "auto"))
    main_w = win.find_main_window(cfg, [chart_kw, cond_kw])
    if not main_w:
        log.warning("영웅문 본창을 못 찾아 창 정리를 건너뜁니다 (영웅문이 로그인돼 있는지 확인)")
        return
    if mon and win.move_to_monitor(main_w, mon):
        log.debug("영웅문을 %d번 모니터로 옮김", mon)
    if maxi:
        win.maximize(main_w)
    if use_cond:
        had = bool(win.find_chart_window(cond_kw))
        h = win.open_screen(cfg, cond_kw, log=log)
        if h:
            if not had:
                time.sleep(float((cfg.get("condition") or {}).get("wait_after_open", 3.0)))
            if maxi:
                win.maximize(h)
            log.info("조건검색 창 %s: %s, 전체창", cond_kw, "이미 열려 있음" if had else "자동으로 엶")
    had = bool(win.find_chart_window(chart_kw))
    h = win.open_screen(cfg, chart_kw, log=log)
    if not h:
        log.warning("차트 창 %s 을 못 엶 (calibrate.bat 2번 화면번호 입력칸 위치)", chart_kw)
        return
    if mon:
        win.move_to_monitor(h, mon)
    win.bring_to_front(h)
    if maxi:
        win.maximize(h)
    try:
        import chart_period
        period = chart_period.ensure(win, h, cfg)
    except Exception as e:
        period = f"확인 실패 {e}"
    log.info("차트 창 %s: %s, 전체창, 주기 %s", chart_kw, "이미 열려 있음" if had else "자동으로 엶", period)


def uses_condition(cfg: dict) -> bool:
    return "condition" in source_set(cfg.get("stock_source", "condition"))


def condition_read_at(cfg: dict, day: dt.date):
    """그날 조건검색을 읽는 시각 (condition.read_time, 기본 09:05). 비우면 None = 첫 바퀴에 읽음."""
    t = str((cfg.get("condition") or {}).get("read_time", "09:05") or "").strip()
    if not t:
        return None
    h, m = t.split(":")[:2]
    return dt.datetime.combine(day, dt.time(int(h), int(m))) + market_days.open_delay(day, cfg)


def condition_read_today(cfg: dict) -> bool:
    return _COND_CACHE.get("day") == dt.date.today().isoformat()


def _condition_items(cfg: dict) -> list[tuple[str, str]]:
    """조건검색 결과. condition.refresh: once(기본) = 하루 한 번만 읽고 그날은 그 목록 유지,
    every_bar = 10분봉마다 다시 읽음. 하루 목록은 captures/condition_날짜.txt 에 저장(재시작해도 유지)."""
    c = cfg.get("condition") or {}
    once = str(c.get("refresh", "once")).lower() != "every_bar"
    day = dt.date.today().isoformat()
    path = BASE / cfg.get("output_dir", "captures") / f"condition_{day}.txt"
    force = _COND_FORCE[0]
    _COND_FORCE[0] = False
    if once and not force:
        if _COND_CACHE.get("day") == day:
            return list(_COND_CACHE["items"])
        if path.exists():
            items = load_watchlist(path)
            if items:
                _COND_CACHE.update(day=day, items=items)
                log.info("오늘 조건검색 목록 사용 (%d종목, %s)", len(items), path.name)
                return list(items)
        rt = condition_read_at(cfg, dt.date.today())
        if rt and dt.datetime.now() < rt:
            log.info("조건검색은 %s 에 읽습니다 (아직 이른 시각)", rt.strftime("%H:%M"))
            return []
    try:
        import condition_list
        import win
        items = condition_list.load_condition_items(cfg, win.find_chart_window(cfg["window_keyword"]))
    except Exception as e:
        log.warning("조건검색 목록 읽기 실패: %s", e)
        items = []
    if not items and force and path.exists():
        items = load_watchlist(path)
        if items:
            log.info("지금 다시 읽기 실패 → 오늘 앞서 읽은 목록 사용 (%d종목, %s)", len(items), path.name)
    if items and once:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("# 오늘 조건검색 결과 (지우면 다음 바퀴에 다시 읽음)\n" +
                        "\n".join(f"{c_} {n}".strip() for c_, n in items) + "\n", encoding="utf-8")
        _COND_CACHE.update(day=day, items=items)
        log.info("조건검색 목록 %d종목 읽음 → 오늘은 이 목록 유지 (%s)", len(items), path.name)
    return items

def current_items(cfg: dict) -> list[tuple[str, str]]:
    """stock_source 에 따라 이번 바퀴 종목 목록.
    watchlist = watchlist.txt / condition = 영웅문 [0150] 조건검색 결과 / both = 둘 합침
    db = 종목 DB 에 오늘 날짜로 등록한 종목 / fixed = 관심종목(날짜 무관) (stock_db.py, 제어판 '종목 DB' 탭)
    star = 눌림목 검색기에서 ★ 찜한 종목 (star_items.py).
    'condition,db,fixed' 처럼 합칠 수 있음."""
    src = source_set(cfg.get("stock_source", "condition"))
    wl = load_watchlist(BASE / cfg["watchlist_file"]) if "watchlist" in src else []
    cond = _condition_items(cfg) if "condition" in src else []
    reg = stock_db.db_items(cfg, src)
    seen, out = set(), []
    for code, name in reg + cond + wl:
        if code not in seen:
            seen.add(code)
            out.append((code, name))
    return out


def replay_rows(root: Path, day: str) -> list[list[dict]]:
    """그 날짜 캡처를 봉 순서대로 묶어 돌려준다 (실제 장중처럼 한 봉씩 처리해 보기)."""
    rows = [r for r in L.load_index(BASE, root)
            if r.get("date") == day and (r.get("bar") or "").isdigit()]   # 가져온 스크린샷(import) 제외
    by_bar: dict[str, list[dict]] = {}
    for r in rows:
        by_bar.setdefault(r.get("bar", ""), []).append(r)
    return [by_bar[b] for b in sorted(by_bar)]


_MUTEX = None


def single_instance() -> bool:
    """반복 모드 알림이 PC 에 하나만 돌게 한다 (부팅 때 + 아침 점검 때 겹쳐 실행돼도)."""
    global _MUTEX
    try:
        import win32api
        import win32event
        import winerror
    except ImportError:
        return True
    _MUTEX = win32event.CreateMutex(None, False, "HeroPatternAlert_alert")
    return win32api.GetLastError() != winerror.ERROR_ALREADY_EXISTS


def main(argv=None):
    ap = argparse.ArgumentParser(description="영웅문 차트 패턴 Slack 알림")
    ap.add_argument("--config", default=str(BASE / "config.yaml"))
    ap.add_argument("--once", action="store_true", help="지금 한 바퀴만")
    ap.add_argument("--codes", help="쉼표로 구분한 종목코드 (watchlist 대신)")
    ap.add_argument("--dry-run", action="store_true", help="Slack 으로 보내지 않음")
    ap.add_argument("--replay", metavar="YYYY-MM-DD", help="이미 캡처한 날짜로 시험 (영웅문 필요 없음)")
    a = ap.parse_args(argv)

    cfg = load_config(Path(a.config))
    root = BASE / cfg.get("output_dir", "captures")
    root.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.StreamHandler(sys.stdout),
                  logging.FileHandler(root / "alert.log", encoding="utf-8")])

    if not P.MODEL_PATH.exists():
        log.warning("학습 모델(models/pattern_model.json)이 없어 규칙(바닥·두께·6봉·상승률)만으로 판정합니다. "
                    "sim.bat·test_run 과 같은 기준입니다. (train.bat 으로 학습하면 점수도 함께 봄)")
    try:
        al = Alerter(cfg, a.dry_run)
        al.check_slack()
    except (SlackError, KakaoError, NotifyError) as e:
        log.error("알림 설정 문제: %s", e)
        log.error("config.yaml 의 notify / slack / kakao 부분을 확인하거나, 우선 --dry-run 으로 실행해 보세요.")
        return 1
    log.info("알림 기준 점수 %.2f, 급등 차단(픽셀, %%를 못 읽을 때만) %.2f, 종목당 하루 패턴 %d개",
             float(cfg.get("alert_threshold") or al.model.threshold),
             float(cfg.get("price_gate") or al.model.price_gate), al.max_per_day)

    if a.replay:
        groups = replay_rows(root, a.replay)
        if not groups:
            log.error("%s 날짜 캡처가 index.csv 에 없습니다.", a.replay)
            return 1
        total = 0
        for g in groups:
            log.info("--- %s %s (%d종목)", a.replay, bar_text(g[0].get("bar", "")), len(g))
            total += al.process(g)
        log.info("시험 끝: 알림 %d건", total)
        return 0

    src: set = set()
    if a.codes:
        names = dict(load_watchlist(BASE / cfg["watchlist_file"]))
        items = [(c.strip(), names.get(c.strip(), "")) for c in a.codes.split(",") if c.strip()]
    else:
        src = source_set(cfg.get("stock_source", "condition"))
        log.info("종목 출처: %s%s", ",".join(sorted(src)), "" if src != {"watchlist"} else
                 " (조건검색 종목으로 하려면 config.yaml 의 stock_source: condition — full_test 와 같게)")
        if "fixed" in src:
            log.info("관심종목 %d개 (%s)", len(stock_db.fixed_items(cfg)), stock_db.db_path(cfg))
        if "db" in src:
            n_reg = len(stock_db.items_for_day(cfg))
            log.info("종목 DB 오늘(%s) 등록 %d종목 (%s)%s", dt.date.today().isoformat(), n_reg,
                     stock_db.db_path(cfg), "" if n_reg else
                     " — 제어판 '종목 DB' 탭이나 stock_db.py 로 등록하면 다음 바퀴부터 들어갑니다")
        if not a.once:
            try:
                prepare_windows(cfg, "condition" in src)
            except Exception as e:
                if e.__class__.__name__ == "FailSafeException":
                    raise
                log.exception("창 정리 실패 (계속): %s", e)
            now = dt.datetime.now()
            rt = condition_read_at(cfg, now.date()) if "condition" in src else None
            if rt and market_days.is_open(now.date(), cfg) and rt <= now <= dt.datetime.combine(now.date(), parse_hm(cfg["market_close"])):
                _COND_FORCE[0] = True           # 읽는 시각(09:05)이 지난 뒤 다시 켬 → 지금 바로 조건검색부터
                log.info("조건검색 읽는 시각(%s)이 지나 지금 바로 다시 읽습니다", rt.strftime("%H:%M"))
        items = current_items(cfg)
    if not items:
        if src & {"condition", "db", "fixed", "star"}:
            log.warning("지금 판정할 종목이 없습니다 (조건검색 결과·종목 DB 등록 없음). 종목이 생기면 그때부터 캡처합니다.")
        else:
            log.error("캡처할 종목이 없습니다. watchlist.txt 를 확인하세요.")
            return 1
    log.info("종목 %d개: %s", len(items), ", ".join(c for c, _ in items))

    def one_round(label=None, only=None):
        """only: 끝내는 시각 뒤에 이어서 볼 종목 (이미 알린 패턴만 알림)."""
        nonlocal items
        if only is not None:
            items = only
        elif not a.codes:
            new = current_items(cfg)
            # 조건검색에서 빠졌어도 오늘 알림을 보낸 패턴(6봉째 전)은 계속 따라간다
            day = dt.date.today().isoformat()
            have = {c for c, _ in new}
            for code, ents in (al.sent.data.get(day) or {}).items():
                if code != "_notes" and code not in have and ents and \
                        max(int(e.get("bar_no", 1)) for e in ents) < int(cfg.get("surge_bars") or 6):
                    new.append((code, ""))
            if new and new != items:
                log.info("관심종목 변경: %d개 → %d개 (%s)", len(items), len(new),
                         ", ".join(c for c, _ in new[:10]) + (" ..." if len(new) > 10 else ""))
                items = new
        rows: list[dict] = []
        sent = [0]
        t0 = dt.datetime.now()

        def on_captured(row):           # 종목마다 캡처 직후 바로 판정·알림 (한 바퀴 다 돌 때까지 안 기다림)
            sent[0] += al.process([row], known_only=only is not None)

        ok = run_round(cfg, items, label, collect=rows, on_captured=on_captured)
        al.stats.rounds += 1
        if not ok:
            al.stats.no_window += 1
            al.notify_once_a_day("no_window", "⚠️ 영웅문 차트 창([0600])을 찾지 못해 캡처를 못 했습니다. "
                                              "영웅문과 차트 창이 열려 있는지 확인하세요.")
            return
        if not items:
            al.stats.empty += 1
        got = {r.get("code") for r in rows}
        for c, n in items:
            if c not in got:
                k = n or c
                al.stats.capture_fail[k] = al.stats.capture_fail.get(k, 0) + 1
        if len(rows) < len(items):
            log.warning("캡처 실패 %d종목 (capture.log 확인)", len(items) - len(rows))
        took = (dt.datetime.now() - t0).total_seconds()
        log.info("판정 %d종목, 알림 %d건, 걸린 시간 %.0f초", len(rows), sent[0], took)
        if took > 9 * 60:
            log.warning("한 바퀴가 9분을 넘었습니다. 종목 수를 줄이거나 wait_after_switch 를 줄이세요.")

    if a.once:
        one_round()
        return 0

    if not single_instance():
        log.info("알림이 이미 실행 중이라 이번 실행은 끝냅니다.")
        return 0
    pid_file = root / "alert.pid"          # 디스코드 명령봇(!상태·!중지)이 본다
    pid_file.write_text(str(os.getpid()), encoding="utf-8")
    import atexit
    atexit.register(lambda: pid_file.unlink(missing_ok=True))
    if (cfg.get("slack") or {}).get("notify_start", True) is not False:
        try:
            msg = f"패턴 알림 시작 ({dt.datetime.now():%m-%d %H:%M}, 관심종목 {len(items)}개)"
            why = market_days.holiday(dt.date.today(), cfg)
            if why:
                msg += f" · 오늘은 휴장일({why})이라 {next_run(dt.datetime.now(), cfg)[0]:%m-%d %H:%M} 봉부터 봅니다"
            al.notify(":white_check_mark: " + msg, kakao_text="✅ " + msg)
        except NotifyError as e:
            log.warning("시작 알림 실패: %s", e)
    log.info("반복 모드 시작 (중지: Ctrl+C 또는 마우스를 화면 왼쪽 위 구석으로)")
    end_s = str((cfg.get("alert") or {}).get("end_time") or "").strip()
    end_t = parse_hm(end_s) if end_s else None
    if end_t:
        log.info("알림은 평일 %s 까지만 돌고 끝납니다 (config alert.end_time)", end_s)

    def end_dt(day):              # 10시에 여는 날은 끝내는 시각도 1시간 뒤로
        return dt.datetime.combine(day, end_t) + market_days.open_delay(day, cfg)

    def extra_results():
        """탈락한 패턴의 성적과 슬랙 채점. 실패해도 종료 알림은 나간다."""
        out = ""
        try:
            past = missed_results.summary(missed_results.update(root, cfg, limit=30))
            out += "\n" + past if past else ""
        except PermissionError:
            log.warning("missed_results.csv 가 열려 있어 탈락 성적을 못 적었습니다 (엑셀을 닫으면 다음에 채움)")
        except Exception as e:
            log.warning("탈락 성적 기록 실패: %s", e)
        if al.slack and slack_labels.enabled(cfg):
            try:
                got = slack_labels.summary(slack_labels.collect(al.slack, root))
                out += "\n" + got if got else ""
            except Exception as e:
                log.warning("슬랙 채점 모으기 실패: %s", e)
                if "missing_scope" in str(e):
                    out += "\n" + slack_labels.SCOPE_HELP
        return out

    def day_report(head):
        """오늘 판정·실패·알림 수와 지난 알림의 성적을 알린다."""
        msg = head + "\n" + al.stats.text()
        al.stats = DayStats()
        if not a.dry_run:
            try:
                past = alert_results.summary(alert_results.update(root))
                msg += "\n" + past if past else ""
            except PermissionError:
                log.warning("alert_results.csv 가 열려 있어 성적을 못 적었습니다 (엑셀을 닫으면 다음에 채움)")
            except Exception as e:
                log.warning("알림 뒤 성적 기록 실패: %s", e)
            msg += extra_results()
        log.info(msg)
        if (cfg.get("slack") or {}).get("notify_start", True) is not False:
            try:
                al.notify(":stop_sign: " + msg, kakao_text="⏹ " + msg)
            except NotifyError as e:
                log.warning("종료 알림 실패: %s", e)

    def finish():
        day_report(f"패턴 알림 종료 ({dt.datetime.now():%m-%d %H:%M}, 설정한 종료 시각 {end_dt(dt.date.today()):%H:%M})")
        return 0

    # 장중에 늦게 켰으면 다음 봉까지 기다리지 않고, 마지막으로 마감된 봉으로 지금 바로 한 바퀴
    # (판정은 오늘 봉 전체를 보므로 1봉째 패턴도 잡힘)
    now = dt.datetime.now()
    bar_m = int(cfg.get("bar_minutes", 10))
    last_when, last_label = next_run(now - dt.timedelta(minutes=bar_m), cfg)
    if last_when.date() == now.date() and last_when <= now and \
            (not end_t or last_label <= end_dt(now.date()).strftime("%H%M")):
        log.info("늦게 시작 → 지난 봉 %s 부터 지금 바로 처리", bar_text(last_label))
        try:
            one_round(last_label)
        except Exception as e:
            if e.__class__.__name__ == "FailSafeException":
                raise
            log.exception("지난 봉 처리 중 오류 (다음 봉에 계속): %s", e)

    while True:
        now = dt.datetime.now()
        # end_time 봉(예 10:10)까지는 처리하고, 그 봉 처리 뒤(또는 그 뒤에 켜면) 끝냄
        grace = dt.timedelta(seconds=int(cfg.get("delay_after_bar_close", 20)) + 60)
        when, label = next_run(now, cfg)
        same_day = when.date() == now.date()
        follow = None                 # 끝내는 시각 뒤에 이어서 볼 종목
        if end_t and ((market_days.is_open(now.date(), cfg) and now > end_dt(now.date()) + grace)
                      or (same_day and label > end_dt(now.date()).strftime("%H%M"))):
            if same_day and al.acfg.get("follow_after_end", True) is not False:
                follow = al.open_patterns(now.date().isoformat(), label)
            if not follow:
                return finish()
            log.info("끝내는 시각이 지났지만 알린 패턴이 6봉째 전이라 이어서 봄: %s", ", ".join(n or c for c, n in follow))
        if when.date() != now.date() and al.stats.rounds:       # end_time 없이 계속 돌 때: 장이 끝나면 하루 정리
            day_report(f"오늘 판정 끝 ({now:%m-%d %H:%M})")
        # 조건검색은 장 시작 뒤 첫 봉 전에 따로 먼저 읽는다 (condition.read_time, 기본 09:05)
        rt = condition_read_at(cfg, when.date()) if uses_condition(cfg) and not a.codes else None
        if rt and dt.datetime.now() < rt < when and \
                str((cfg.get("condition") or {}).get("refresh", "once")).lower() != "every_bar":
            log.info("조건검색 읽기: %s", rt.strftime("%m-%d %H:%M"))
            wait = (rt - dt.datetime.now()).total_seconds()
            while wait > 0:
                time.sleep(min(wait, 30))
                wait = (rt - dt.datetime.now()).total_seconds()
            try:
                try:
                    prepare_windows(cfg, True)
                except Exception as e:
                    if e.__class__.__name__ == "FailSafeException":
                        raise
                    log.warning("창 정리 실패 (계속): %s", e)
                got = current_items(cfg)
                if condition_read_today(cfg):
                    items = got
                    log.info("조건검색 %d종목 미리 읽음 (첫 봉에 바로 사용)", len(got))
                else:
                    log.warning("조건검색 목록이 비어 있어 첫 봉에 다시 읽습니다.")
            except Exception as e:
                log.exception("조건검색 미리 읽기 실패 (첫 봉에 다시 시도): %s", e)
            continue
        wait = (when - dt.datetime.now()).total_seconds()
        log.info("다음 캡처: %s (%s)", when.strftime("%m-%d %H:%M:%S"), bar_text(label))
        while wait > 0:
            time.sleep(min(wait, 30))
            wait = (when - dt.datetime.now()).total_seconds()
        try:
            one_round(label, only=follow)
        except Exception as e:
            if e.__class__.__name__ == "FailSafeException":
                raise
            log.exception("이번 봉 처리 중 오류 (다음 봉에 계속): %s", e)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        log.info("중지됨")
