"""장 마감 뒤 자동 조회: 두 검색기를 기본 조건으로 조회하고 찜 종목 상태를 확인해 저장하고, 알림을 보낸다.

Vercel 이 평일 오후 4시 30분쯤 /api/cron/daily 를 부른다 (vercel.json 의 schedules, 환경변수 CRON_SECRET 필요).
알림은 알림 프로그램과 같은 환경변수를 쓴다: DISCORD_WEBHOOK_URL (또는 DISCORD_BOT_TOKEN·DISCORD_CHANNEL_ID),
SLACK_BOT_TOKEN·SLACK_CHANNEL_ID. 둘 다 없으면 조회 결과만 저장한다.
"""
from __future__ import annotations

import datetime as dt
import logging

from webapp import core, ma5, naver, store

TOP = 5
KINDS = {"zone": "매수 구간", "near": "1차 임박", "deep": "3차 아래", "broken": "손절선 이탈"}


def alert_kind(buy: dict | None) -> str | None:
    """알릴 상태 (app.js alertKind 와 같음)."""
    if not buy:
        return None
    if buy["state"] != "wait":
        return buy["state"]
    return "near" if buy["gap_b1"] is not None and buy["gap_b1"] <= 2 else None


def channels(cfg: dict | None) -> list:
    out = []
    try:
        from discord_notify import Discord
        out.append(("디스코드", Discord.from_config(cfg or {})))
    except Exception:            # 설정 없음
        pass
    from slack_notify import Slack
    s = Slack.from_config(cfg or {})
    if s.token and s.channel:
        out.append(("슬랙", s))
    return out


def notify(cfg: dict | None, text: str) -> dict:
    sent, failed = [], []
    for name, ch in channels(cfg):
        try:
            ch.send(text)
            sent.append(name)
        except Exception as e:
            logging.warning("%s 알림 실패: %s", name, e)
            failed.append(f"{name}: {e}")
    return {"sent": sent, "failed": failed}


def star_rows(cfg: dict | None, state: dict | None) -> list[dict]:
    out = []
    for code, m in ((state or {}).get("stars") or {}).items():
        if not m.get("on"):
            continue
        try:
            d = core.chart(code, cfg, 60, m.get("surge_day") or None, name=m.get("name") or None,
                           fresh=True, mode="ma5" if m.get("mode") == "ma5" else "pb")
        except Exception as e:
            logging.warning("찜 %s 확인 실패: %s", code, e)
            continue
        z = d["pullback"] or d.get("support")
        kind = alert_kind(z and z["buy"])
        if kind:
            out.append({"code": code, "name": d["name"], "kind": kind, "close": z["close"], "buy1": z["buy"]["buy1"]})
    return sorted(out, key=lambda r: list(KINDS).index(r["kind"]))


def message(day: str, found: dict, stars: list[dict]) -> str:
    lines = [f"[눌림목 검색기] {day[5:].replace('-', '/')} 장 마감 결과"]
    for title, res in (("눌림목", found["pb"]), ("5일선 지지", found["ma5"])):
        if res.get("error"):
            lines.append(f"\n{title}: 조회 실패 ({res['error']})")
            continue
        lines.append(f"\n{title} {len(res['items'])}종목")
        for x in res["items"][:TOP]:
            b = x.get("buy")
            pos = "" if not b else " · 매수 구간" if b["state"] == "zone" else f" · 1차 {b['buy1']:,}원"
            lines.append(f"{x['rank']}위 {x['name'] or x['code']} {x['close']:,}원{pos}")
    if stars:
        lines.append("\n★ 찜")
        lines += [f"{r['name'] or r['code']} {KINDS[r['kind']]} · 현재 {r['close']:,.0f}원 · 1차 {r['buy1']:,}원" for r in stars]
    return "\n".join(lines)


def run(cfg: dict | None, headers=None) -> dict:
    """자동 조회 한 번. 언제 돌았고 어떻게 끝났는지도 저장해 설정 화면에서 볼 수 있게 한다."""
    at = dt.datetime.now(core.KST).strftime("%Y-%m-%d %H:%M")
    try:
        res = _run(cfg, headers)
    except Exception as e:
        if store.available():
            store.save("cron", {"at": at, "error": str(e)}, headers)
        raise
    if store.available():
        store.save("cron", {"at": at, **res}, headers)
    return res


def _run(cfg: dict | None, headers=None) -> dict:
    day = core._today_kst().isoformat()
    if not core._final(day):
        return {"skipped": "장이 아직 끝나지 않았습니다"}
    if dt.date.fromisoformat(day).weekday() >= 5:
        return {"skipped": "주말"}
    can_store = store.available()
    before = store.load("daily", headers) if can_store else None
    if before and before.get("day") == day:       # 같은 날 두 번 불려도 알림은 한 번만
        return {"skipped": "오늘은 이미 했습니다"}
    if not core.ensure_krx(cfg):
        raise RuntimeError("KRX 준비 실패")
    if not core.has_prices(day, cfg):
        return {"skipped": "휴장일이거나 오늘 시세가 아직 없습니다"}
    found = {}
    for key, mod in (("pb", core), ("ma5", ma5)):
        try:
            found[key] = mod.search(cfg, day, {})
        except Exception as e:
            logging.exception("자동 조회 실패")
            found[key] = {"items": [], "error": str(e)}
    if all(r.get("error") for r in found.values()):
        raise RuntimeError(found["pb"]["error"])
    if can_store:
        try:
            naver.index(headers, refresh=True)       # [분석] 에 쓰는 테마별 종목 표
        except Exception as e:
            logging.warning("테마 표 만들기 실패: %s", e)
    stars = star_rows(cfg, store.load("state", headers)) if can_store else []
    if can_store:
        store.save("daily", {"day": day, **found, "stars": stars}, headers)
    return {"day": day, "pb": len(found["pb"]["items"]), "ma5": len(found["ma5"]["items"]), "stars": len(stars),
            "notify": notify(cfg, message(day, found, stars))}
