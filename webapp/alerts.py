"""알림 보내기: 무엇을 알릴지 정하고(alert_kind·star_rows), 글을 만들고(message·watch_message), 보낸다(send).

알림 프로그램과 같은 환경변수를 쓴다: DISCORD_WEBHOOK_URL (또는 DISCORD_BOT_TOKEN·DISCORD_CHANNEL_ID),
SLACK_BOT_TOKEN·SLACK_CHANNEL_ID. 둘 다 없으면 보내지 않는다.
"""
from __future__ import annotations

import datetime as dt
import logging
from concurrent.futures import ThreadPoolExecutor

import market_days
from webapp import chart, core, store
from webapp.fields import name_of, won
from webapp.picks.backtest import split3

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


def send(cfg: dict | None, text: str, skip: list[str] = ()) -> dict:
    """skip: 이미 받은 채널 (다시 보내지 않음)."""
    sent, failed = [], []
    for name, ch in channels(cfg):
        if name in skip:
            continue
        try:
            ch.send(text)
            sent.append(name)
        except Exception as e:
            logging.warning("%s 알림 실패: %s", name, e)
            failed.append(f"{name}: {e}")
    return {"sent": sent, "failed": failed}


def star_rows(cfg: dict | None, state: dict | None, day: str | None = None) -> list[dict]:
    """알릴 상태인 찜 종목. day 를 주면 마지막 시세가 그날 것인 종목만."""
    def one(item):
        code, m = item
        try:
            d = chart.build(code, cfg, 60, m.get("surge_day") or None, name=m.get("name") or None,
                           fresh=True, mode="ma5" if m.get("mode") == "ma5" else "pb")
        except Exception as e:
            logging.warning("찜 %s 확인 실패: %s", code, e)
            return None
        if day and d["candles"][-1]["time"] != day:
            return None
        z = d["pullback"] or d.get("support")
        kind = alert_kind(z and z["buy"])
        return kind and {"code": code, "name": d["name"], "kind": kind, "close": z["close"],
                         "buy1": z["buy"]["buy1"], "buy": z["buy"]}
    on = [(c, m) for c, m in ((state or {}).get("stars") or {}).items() if m.get("on")]
    with ThreadPoolExecutor(4) as ex:
        out = [r for r in ex.map(one, on) if r]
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
            pos = "" if not b else " · 매수 구간" if b["state"] == "zone" else f" · 1차 {won(b['buy1'])}"
            lines.append(f"{x['rank']}위 {name_of(x)} {won(x['close'])}{pos}")
    picks = (found.get("top3") or {}).get("items") or []
    if picks:
        lines.append("\n오늘의 3종목 (시험 중인 기준)")
        lines += [f"{x['rank']}. {name_of(x)} {won(x['close'])} · {x['why']} 조심: {x['caution']}" for x in picks]
    if stars:
        lines.append("\n★ 찜")
        lines += [f"{name_of(r)} {KINDS[r['kind']]} · 현재 {won(r['close'])} · 1차 {won(r['buy1'])}" for r in stars]
    return "\n".join(lines)


# ------------------------------------------------------------------ 장중 찜 종목 확인
def watch_message(rows: list[dict], at: str) -> str:
    lines = [f"[찜 매수 구간] {at}"]
    for r in rows:
        b1, b2, b3 = split3(r["buy"])
        lines += [f"\n★ {name_of(r)} ({r['code']}) 현재 {won(r['close'])}",
                  f"1차 {b1:,} · 2차 {b2:,} · 3차 {b3:,} · 손절 {won(r['buy']['stop'])}"]
    return "\n".join(lines)


def watch(cfg: dict | None, headers=None) -> dict:
    """장중 15분마다: 찜 종목이 매수 구간에 새로 들어오면 알린다. 같은 종목은 하루 한 번."""
    now = dt.datetime.now(core.KST)
    today = now.date()
    start = dt.datetime.combine(today, dt.time(9), core.KST) + market_days.open_delay(today, cfg)
    if not market_days.is_open(today, cfg) or not start <= now <= start.replace(hour=15, minute=45):
        return {"skipped": "장중이 아닙니다"}
    if not store.available() or not channels(cfg):
        return {"skipped": "저장소나 알림 받을 곳이 없습니다"}
    docs = store.load_many(["state", "watch"], headers)
    if not any(m.get("on") for m in ((docs["state"] or {}).get("stars") or {}).values()):
        return {"skipped": "찜 종목이 없습니다"}
    day = today.isoformat()
    old = docs["watch"] or {}
    told = old.get("told") or [] if old.get("day") == day else []
    was = old.get("zone") or []                  # 지난번(어제 포함)에 이미 매수 구간이던 종목
    zone = [r for r in star_rows(cfg, docs["state"], day) if r["kind"] == "zone"]
    new = [r for r in zone if r["code"] not in was and r["code"] not in told]
    res = send(cfg, watch_message(new, now.strftime("%H:%M"))) if new else {"sent": [], "failed": []}
    failed = {r["code"] for r in new} if new and not res["sent"] else set()     # 못 보냈으면 다음에 다시
    doc = {"day": day, "zone": sorted(r["code"] for r in zone if r["code"] not in failed),
           "told": sorted({*told, *(r["code"] for r in new)} - failed)}
    if {k: old.get(k) for k in doc} != doc:
        store.save("watch", doc, headers)
    return {"zone": len(zone), "new": len(new), "notify": res}
