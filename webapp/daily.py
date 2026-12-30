"""장 마감 뒤 자동 조회: 두 검색기를 기본 조건으로 조회하고 찜 종목 상태를 확인해 저장하고, 알림을 보낸다.

Vercel 이 평일 오후 4시 30분쯤 /api/cron/daily 를 부른다 (vercel.json 의 schedules, 환경변수 CRON_SECRET 필요).
5시부터 세 번 더 불러 실패한 조회와 못 보낸 알림만 다시 한다. 장중에는 15분마다 /api/cron/watch 로 찜 종목을 확인한다.
알림을 만들고 보내는 일은 alerts.py 가 한다. 받을 곳이 없으면 조회 결과만 저장한다.
"""
from __future__ import annotations

import datetime as dt
import logging

from webapp import alerts, core, naver, signals, store
from webapp.picks import ma5, pullback, record, top3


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


def only_picked(doc: dict | None, cfg: dict | None) -> dict | None:
    """저장해 둔 조회 결과에서 이제 고르지 않는 시장의 종목을 뺀다 (시장을 바꾸기 전에 저장한 결과).
    오늘의 3종목에 그런 종목이 있으면 비워서, 화면이 남은 후보로 다시 골라 달라고 하게 한다."""
    if not doc:
        return doc
    mks, out = core.markets(cfg), dict(doc)
    for k in ("pb", "ma5"):
        items = (doc.get(k) or {}).get("items") or []
        keep = [x for x in items if x["market"] in mks]
        if len(keep) < len(items):
            out[k] = {**doc[k], "items": [{**x, "rank": n} for n, x in enumerate(keep, 1)]}
    if any(x["market"] not in mks for x in (doc.get("top3") or {}).get("items") or []):
        out["top3"] = None
    return out


def _run(cfg: dict | None, headers=None) -> dict:
    """4시 30분에 한 번, 5시부터 몇 번 더 불린다. 앞에서 실패한 조회와 못 보낸 알림만 다시 한다."""
    day = core._today_kst().isoformat()
    if not core._final(day):
        return {"skipped": "장이 아직 끝나지 않았습니다"}
    if dt.date.fromisoformat(day).weekday() >= 5:
        return {"skipped": "주말"}
    can_store = store.available()
    docs = store.load_many(["daily", "record", "state", "watch", "ended"], headers) if can_store else {}
    doc, before = docs.get("daily"), None
    if not doc or doc.get("day") != day:
        before = doc
        doc = {"day": day, "pb": None, "ma5": None, "stars": [], "sent": []}
    # sent 가 없는 것은 이 기능이 생기기 전에 저장한 결과 (이미 보냄)
    sent = doc.setdefault("sent", [n for n, _ in alerts.channels(cfg)])
    todo = [k for k in ("pb", "ma5") if not doc.get(k) or doc[k].get("error")]
    unrecorded = can_store and not doc.get("recorded")
    if not todo and not unrecorded and all(n in sent for n, _ in alerts.channels(cfg)):
        return {"done": True, "skipped": "오늘은 이미 했습니다"}
    if todo:
        if not core.ensure_krx(cfg):
            raise RuntimeError("KRX 준비 실패")
        if not core.has_prices(day, cfg):
            return {"skipped": "휴장일이거나 오늘 시세가 아직 없습니다"}
        fixed = []
        for key in todo:
            try:
                doc[key] = {"pb": pullback, "ma5": ma5}[key].search(cfg, day, {})
                fixed.append(key)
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
        try:                                         # 주목도·테마·뉴스·재무를 넣은 순위. 못 받으면 검색기 점수 순서 그대로
            each = [doc[k]["items"][:signals.MAX] for k in fixed]
            sigs = {}
            for items in each:
                sigs.update(signals.load(items, cfg, headers))
            for k in fixed:
                doc[k] = signals.attach(doc[k], sigs)
        except Exception as e:
            logging.warning("순위에 넣을 자료 실패: %s", e)
        if fixed:
            # 새로 성공한 조회가 있으면 보냄. 앞 글을 모두 받았으면 빠졌던 검색기만 (같은 종목을 두 번 알리지 않게)
            had = [n for n, _ in alerts.channels(cfg)]
            doc["only"] = fixed if had and sent and all(n in sent for n in had) else None
            doc["sent"] = sent = []
            doc["stars"] = alerts.star_rows(cfg, docs.get("state")) if can_store else []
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
            docs["record"] = record.update(docs.get("record"), cfg, doc, before)
            store.save("record", docs["record"], headers)
            record.mark_first(docs["record"], doc)
            doc["recorded"], doc["record_error"] = True, None
        except Exception as e:
            logging.exception("추천 성적표 기록 실패")
            doc["recorded"], doc["record_error"] = False, str(e)
    if can_store and (todo or unrecorded):
        told = (docs.get("ended") or {}).get("told") or {}
        doc["ended"], now = alerts.ended_rows(doc["stars"], docs.get("state"), docs.get("record"), told, day)
        if now != told:
            store.save("ended", {"told": now}, headers)
            docs["ended"] = {"told": now}
        store.save("daily", doc, headers)
    watch = docs.get("watch") or {}
    log = (watch.get("log") or {}) if watch.get("day") == day else {}         # 장중에 이미 알린 찜 종목
    res = alerts.send(cfg, alerts.message(day, doc, doc["stars"], log, doc.get("only")), skip=sent)
    if res["sent"] and can_store:
        doc["sent"] = sent + res["sent"]
        store.save("daily", doc, headers)
    return {"day": day, "pb": len(doc["pb"]["items"]), "ma5": len(doc["ma5"]["items"]), "stars": len(doc["stars"]),
            "record_error": doc.get("record_error"), "notify": res}
