"""장 마감 뒤 자동 조회: 두 검색기를 기본 조건으로 조회하고 찜 종목 상태를 확인해 저장하고, 알림을 보낸다.

Vercel 이 평일 오후 4시 30분쯤 /api/cron/daily 를 부른다 (vercel.json 의 schedules, 환경변수 CRON_SECRET 필요).
5시부터 세 번 더 불러 실패한 조회와 못 보낸 알림만 다시 한다. 장중에는 15분마다 /api/cron/watch 로 찜 종목을 확인한다.
알림은 알림 프로그램과 같은 환경변수를 쓴다: DISCORD_WEBHOOK_URL (또는 DISCORD_BOT_TOKEN·DISCORD_CHANNEL_ID),
SLACK_BOT_TOKEN·SLACK_CHANNEL_ID. 둘 다 없으면 조회 결과만 저장한다.
"""
from __future__ import annotations

import datetime as dt
import logging
from concurrent.futures import ThreadPoolExecutor

import market_days
from webapp import core, ma5, naver, record, store, top3
from webapp.backtest import split3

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


def notify(cfg: dict | None, text: str, skip: list[str] = ()) -> dict:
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
            d = core.chart(code, cfg, 60, m.get("surge_day") or None, name=m.get("name") or None,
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
            pos = "" if not b else " · 매수 구간" if b["state"] == "zone" else f" · 1차 {b['buy1']:,}원"
            lines.append(f"{x['rank']}위 {x['name'] or x['code']} {x['close']:,}원{pos}")
    picks = (found.get("top3") or {}).get("items") or []
    if picks:
        lines.append("\n오늘의 3종목 (시험 중인 기준)")
        lines += [f"{x['rank']}. {x['name'] or x['code']} {x['close']:,}원 · {x['why']} 조심: {x['caution']}" for x in picks]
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
    if store.available() and not res.get("done"):       # 할 일이 없던 다시 확인은 앞 기록을 덮지 않음
        store.save("cron", {"at": at, **res}, headers)
    return res


def _run(cfg: dict | None, headers=None) -> dict:
    """4시 30분에 한 번, 5시부터 몇 번 더 불린다. 앞에서 실패한 조회와 못 보낸 알림만 다시 한다."""
    day = core._today_kst().isoformat()
    if not core._final(day):
        return {"skipped": "장이 아직 끝나지 않았습니다"}
    if dt.date.fromisoformat(day).weekday() >= 5:
        return {"skipped": "주말"}
    can_store = store.available()
    docs = store.load_many(["daily", "record", "state"], headers) if can_store else {}
    doc, before = docs.get("daily"), None
    if not doc or doc.get("day") != day:
        before = doc
        doc = {"day": day, "pb": None, "ma5": None, "stars": [], "sent": []}
    # sent 가 없는 것은 이 기능이 생기기 전에 저장한 결과 (이미 보냄)
    sent = doc.setdefault("sent", [n for n, _ in channels(cfg)])
    todo = [k for k in ("pb", "ma5") if not doc.get(k) or doc[k].get("error")]
    unrecorded = can_store and not doc.get("recorded")
    if not todo and not unrecorded and all(n in sent for n, _ in channels(cfg)):
        return {"done": True, "skipped": "오늘은 이미 했습니다"}
    if todo:
        if not core.ensure_krx(cfg):
            raise RuntimeError("KRX 준비 실패")
        if not core.has_prices(day, cfg):
            return {"skipped": "휴장일이거나 오늘 시세가 아직 없습니다"}
        fixed = False
        for key in todo:
            try:
                doc[key] = {"pb": core, "ma5": ma5}[key].search(cfg, day, {})
                fixed = True
            except Exception as e:
                logging.exception("자동 조회 실패")
                doc[key] = {"items": [], "error": str(e)}
        if all(doc[k].get("error") for k in ("pb", "ma5")):
            raise RuntimeError(doc["pb"]["error"])
        if can_store:
            try:
                naver.index(headers, refresh=True)   # [분석] 에 쓰는 테마별 종목 표
            except Exception as e:
                logging.warning("테마 표 만들기 실패: %s", e)
        if fixed:
            doc["sent"] = sent = []            # 새로 성공한 조회가 있으면 (다시) 보냄
            doc["stars"] = star_rows(cfg, docs.get("state")) if can_store else []
            try:
                doc["top3"] = top3.build(cfg, doc, headers)
            except Exception as e:
                logging.exception("오늘의 3종목 실패")
                doc["top3"] = {"items": [], "error": str(e)}
            unrecorded = can_store
    if unrecorded:                             # 추천 성적표. 실패해도 조회 결과와 알림은 나가고, 다음 재시도에서 다시 적음
        try:
            if not core.ensure_krx(cfg):
                raise RuntimeError("KRX 준비 실패")
            store.save("record", record.update(docs.get("record"), cfg, doc, before), headers)
            doc["recorded"], doc["record_error"] = True, None
        except Exception as e:
            logging.exception("추천 성적표 기록 실패")
            doc["recorded"], doc["record_error"] = False, str(e)
    if can_store and (todo or unrecorded):
        store.save("daily", doc, headers)
    res = notify(cfg, message(day, doc, doc["stars"]), skip=sent)
    if res["sent"] and can_store:
        doc["sent"] = sent + res["sent"]
        store.save("daily", doc, headers)
    return {"day": day, "pb": len(doc["pb"]["items"]), "ma5": len(doc["ma5"]["items"]), "stars": len(doc["stars"]),
            "record_error": doc.get("record_error"), "notify": res}


# ------------------------------------------------------------------ 장중 찜 종목 확인
def watch_message(rows: list[dict], at: str) -> str:
    lines = [f"[찜 매수 구간] {at}"]
    for r in rows:
        b1, b2, b3 = split3(r["buy"])
        lines += [f"\n★ {r['name'] or r['code']} ({r['code']}) 현재 {r['close']:,.0f}원",
                  f"1차 {b1:,} · 2차 {b2:,} · 3차 {b3:,} · 손절 {r['buy']['stop']:,}원"]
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
    res = notify(cfg, watch_message(new, now.strftime("%H:%M"))) if new else {"sent": [], "failed": []}
    failed = {r["code"] for r in new} if new and not res["sent"] else set()     # 못 보냈으면 다음에 다시
    doc = {"day": day, "zone": sorted(r["code"] for r in zone if r["code"] not in failed),
           "told": sorted({*told, *(r["code"] for r in new)} - failed)}
    if {k: old.get(k) for k in doc} != doc:
        store.save("watch", doc, headers)
    return {"zone": len(zone), "new": len(new), "notify": res}
