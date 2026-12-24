"""탈락 성적·슬랙 채점·찜 가져오기·끝내는 시각 뒤 이어 보기 (Windows·영웅문·인터넷 필요 없음)"""
import csv
import datetime as dt
import json
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

pytest.importorskip("PIL")
pytest.importorskip("numpy")
import alert  # noqa: E402
import alert_results as R  # noqa: E402
import labels_io as L  # noqa: E402
import missed_results as X  # noqa: E402
import predict as P  # noqa: E402
import slack_labels as S  # noqa: E402
import star_items  # noqa: E402

BASE_ROW = dict(date="2026-12-14", code="005930", name="가", alert=0, reason="", score=1, threshold=0, bar_no=1,
                surge_pct=1, blue_bottom=0.95, cyan_today=0.5)


def preds(root, *rows, head=None):
    with open(root / "predictions.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(head or P.PRED_FIELDS)
        for r in rows:
            r = {**BASE_ROW, **r}
            r.setdefault("image", f"{r['code']}_{r['bar']}.png")
            w.writerow([r.get(k, "") for k in P.PRED_FIELDS])


# ---------------------------------------------------------------- 1. 탈락 성적
def test_failed_reasons():
    f = lambda **k: X.failed({**BASE_ROW, **k}, {})  # noqa: E731
    assert f() == {}
    assert f(cyan_today=0.28) == {"두께": True} and f(cyan_today=0.2) == {"두께": False}
    assert f(blue_bottom=0.5, surge_pct=8) == {"바닥": False, "상승": True}
    assert f(score=0.45, threshold=0.5) == {"점수": True}
    assert f(cyan_today=0.1, bar_no=7) == {} and f(bar_no="", cyan_today="") == {}
    assert f(surge_pct="", reason="이미 급등") == {"상승": False}


def test_missed_flow(tmp_path):
    preds(tmp_path,
          dict(bar="0910", cyan_today=0.2, blue_bottom=0.6), dict(bar="0920", bar_no=2, cyan_today=0.28),    # 두께만 아깝게
          dict(code="000001", bar="0910", blue_bottom=0.6), dict(code="000001", bar="0920", bar_no=2, alert=1),   # 결국 알림
          dict(code="000002", bar="0910", bar_no="", reason="오늘 급락 없음", cyan_today=""),
          dict(code="000003", date="2026-12-21", bar="0910", cyan_today=0.2),                               # 오늘 것은 내일
          head=P.PRED_FIELDS[:-4])                                                                            # 옛 제목 줄
    asked = []
    data = [dict(time=(dt.date(2026, 12, 14) + dt.timedelta(days=k)).isoformat(), open=c, high=c + 5, low=c - 5, close=c, volume=1)
            for k, c in enumerate((100, 104, 110, 106, 108, 120))]
    run = lambda: X.update(tmp_path, {}, lambda c: data, lambda i: asked.append(i) or 100, dt.datetime(2026, 12, 21, 11))  # noqa: E731
    rows = run()
    assert [(r["종목코드"], r["패턴시각"], r["탈락이유"], r["봉"], r["5일뒤%"], r["상태"]) for r in rows] == \
        [("005930", "0910", "두께 (아깝게)", 2, "20.0", R.DONE)]
    assert len(run()) == 1 and asked == ["005930_0920.png"]              # 가격은 한 번만 읽음
    t = X.table([], rows)
    assert "두께 부족만 걸림: 1건" in t and "그중 아깝게: 1건 · 5일 뒤 평균 +20.0%" in t


def test_missed_limit_and_no_price(tmp_path):
    preds(tmp_path, *[dict(code=f"00000{k}", bar="0910", cyan_today=0.2) for k in range(5)])
    now = dt.datetime(2026, 12, 15, 10)
    assert len(X.update(tmp_path, {}, lambda c: [], lambda i: 0, now, limit=2)) == 2
    rows = X.update(tmp_path, {}, lambda c: [], lambda i: 0, now)
    assert len(rows) == 5 and {r["상태"] for r in rows} == {R.NO_PRICE}


# ---------------------------------------------------------------- 2. 슬랙 채점
def slack_msg(code, bar, *names, extra=""):
    row = dict(BASE_ROW, code=code, bar=bar, image="x.png", captured_at="")
    res = dict(bar_no=1, surge_bars=6, score=1.0, rule_only=True, surge_pct=1.0, rise_since=0, price_gate=0.3)
    ts = dt.datetime(2026, 12, 14, int(bar[:2]), int(bar[2:]), 30, tzinfo=S.KST).timestamp()
    return {"ts": str(ts), "text": extra + alert.make_message(row, res, {"price": 100, "pct": 1.0, "change": 1}),
            "reactions": [{"name": n, "users": ["U"]} for n in names]}


def test_slack_labels(tmp_path, monkeypatch):
    rows = [("005930", "0910"), ("000001", "0920"), ("000002", "0930"), ("000003", "0940"), ("000004", "0950")]
    msgs = [slack_msg("005930", "0910", "+1::skin-tone-3"), slack_msg("000001", "0920", "-1"),
            slack_msg("000002", "0930", "eyes"), slack_msg("000003", "0940", "thumbsup"),
            slack_msg("000004", "0950", "+1", extra="[시험] "), {"ts": "1", "text": "패턴 알림 종료", "reactions": [{"name": "+1"}]}]
    monkeypatch.setattr(S, "bot_messages", lambda *a: msgs)
    monkeypatch.setattr(S, "call", lambda *a: {})
    monkeypatch.setattr(L, "load_index", lambda b, r: [dict(date="2026-12-14", bar=b_, code=c, image=f"{c}_{b_}.png") for c, b_ in rows])
    seen = []
    monkeypatch.setattr(L, "compute_for", lambda base, row, x: seen.append(x) or {})
    preds(tmp_path, *[dict(code=c, bar=b, alert=1, best_x=700) for c, b in rows])
    L.save_labels(tmp_path, {"000003_0940.png": L.make_label("000003_0940.png", "0", 5, {}, "직접")})
    assert S.collect(None, tmp_path) == {"good": 1, "bad": 1, "unsure": 0}
    labs = L.load_labels(tmp_path)
    assert {k: v["label"] for k, v in labs.items()} == {"000003_0940.png": "0", "005930_0910.png": "1", "000001_0920.png": "0"}
    assert labs["005930_0910.png"]["pattern_x"] == "700" and seen == ["700", "700"]
    assert not any(S.collect(None, tmp_path).values())                   # 다시 모아도 그대로
    msgs[1]["reactions"].append({"name": "+1"})
    assert S.collect(None, tmp_path)["unsure"] == 1


# ---------------------------------------------------------------- 3. 찜
def test_stars(tmp_path, monkeypatch):
    monkeypatch.setattr(star_items, "BASE", tmp_path)
    monkeypatch.setattr(star_items, "_TRIED", {})
    state = {"stars": {"005930": {"on": True, "name": "가", "t": 1}, "000001": {"on": False, "t": 9}, "000002": {"on": True, "t": 5}}}
    got = []

    def fetch(cfg):
        got.append(1)
        if state is None:
            raise star_items.StarError("끊김")
        return star_items.parse(state)
    monkeypatch.setattr(star_items, "fetch", fetch)
    want = [("000002", ""), ("005930", "가")]
    assert star_items.items({}) == want and star_items.items({}) == want and len(got) == 1
    p = tmp_path / "captures" / "stars.json"
    p.write_text(json.dumps({"day": "2020-01-01", "items": want}), encoding="utf-8")
    state = None
    star_items._TRIED.clear()
    assert star_items.items({}) == want                                  # 못 받으면 지난번 목록
    import stock_db
    assert stock_db.db_items({}, {"star"}) == want


def test_stars_from_server(tmp_path, monkeypatch):
    """실제 검색기 서버 코드에 빈 내용을 보내면 저장된 찜이 그대로 온다."""
    from test_webapp import server, store
    from fastapi.testclient import TestClient
    monkeypatch.setattr(store, "DIR", tmp_path)
    monkeypatch.setattr(server, "TOKEN", "t")
    doc = {"stars": {"005930": {"t": 1, "on": True, "name": "가", "mode": "pb", "surge_day": ""}}, "memos": {}}
    store.save("state", doc)
    c = TestClient(server.app)
    r = c.post("/api/state", content=b'{"stars":{},"memos":{}}', headers={"X-Token": "t", "Content-Type": "application/json"})
    assert star_items.parse(r.json()) == [("005930", "가")] and store.load("state") == doc


# ---------------------------------------------------------------- 4. 끝내는 시각 뒤 이어 보기
@pytest.mark.parametrize("follow, want", [
    (True, ["0910", "0920", "0930", "0940", "0950", "1000", "1010", "1020", "1030", "1040", "1050"]),
    (False, ["0910", "0920", "0930", "0940", "0950", "1000", "1010"]),
])
def test_follow_after_end(tmp_path, monkeypatch, follow, want):
    class Clock(dt.datetime):
        at = dt.datetime(2026, 12, 22, 8, 50)

        @classmethod
        def now(cls, tz=None):
            return cls.at

    class Day(dt.date):
        @classmethod
        def today(cls):
            return dt.date(2026, 12, 22)
    fake = types.SimpleNamespace(**{k: getattr(dt, k) for k in ("time", "timedelta", "timezone")}, datetime=Clock, date=Day)
    monkeypatch.setattr(alert, "dt", fake)
    monkeypatch.setattr(alert.time, "sleep", lambda s: setattr(Clock, "at", Clock.at + dt.timedelta(seconds=max(s, 1))))
    monkeypatch.setattr(alert, "BASE", tmp_path)
    cfg = {"market_open": "09:00", "market_close": "15:30", "stock_source": "fixed", "watchlist_file": "w.txt",
           "alert": {"end_time": "10:10", "follow_after_end": follow}}
    monkeypatch.setattr(alert, "load_config", lambda p: cfg)
    monkeypatch.setattr(alert, "prepare_windows", lambda *a: None)
    monkeypatch.setattr(alert, "current_items", lambda c: [("005930", "가"), ("000001", "나")])
    monkeypatch.setattr(alert, "single_instance", lambda: True)
    monkeypatch.setattr(alert.SentLog, "_save", lambda self: None)
    sent, rounds, reports = [], [], []
    monkeypatch.setattr(alert.Alerter, "check_slack", lambda self: None)
    monkeypatch.setattr(alert.Alerter, "notify", lambda self, text, *a, **k: reports.append(text) or "x")

    def run_round(cfg, items, label, collect, on_captured):
        rounds.append((label, [c for c, _ in items]))
        for c, n in items:
            row = dict(date="2026-12-22", bar=label, code=c, name=n, image=f"{c}_{label}.png")
            collect.append(row)
            on_captured(row)
        return True
    monkeypatch.setattr(alert, "run_round", run_round)

    # 005930 은 10:00 에 패턴, 000001 은 10:20 부터 새 패턴 (끝난 뒤라 알리면 안 됨)
    def judge(model, ch, bar, cfg, late_min=0):
        start = {"005930": 600, "000001": 620}[ch]
        n = (int(bar[:2]) * 60 + int(bar[2:]) - start) // 10 + 1
        return dict(alert=int(1 <= n <= 6), reason="", score=1.0, score_feat=1, score_shape=1, threshold=0, bar_no=n, best_x=1,
                    surge_pct=1.0, rise_since=0, price_gate=.3, rule_only=1)
    monkeypatch.setattr(alert.P, "judge", judge)
    monkeypatch.setattr(alert.P, "today_start_x", lambda *a: 0)
    monkeypatch.setattr(alert.P, "draw", lambda *a: types.SimpleNamespace(save=lambda p: None))
    monkeypatch.setattr(alert.price_ocr, "read_quote", lambda *a: {})
    monkeypatch.setattr(alert.Image, "open", lambda p: Path(p).stem.split("_")[0])
    monkeypatch.setattr(alert.L, "boxes_of", lambda r: [])

    class Chart(str):
        boxes = [None, types.SimpleNamespace(left=0)]
        img = None
    monkeypatch.setattr(alert.M, "Chart", lambda img, boxes: Chart(img))
    old = alert.Alerter.process
    monkeypatch.setattr(alert.Alerter, "process", lambda self, rows, known_only=False: (
        lambda n: sent.extend([(rows[0]["code"], rows[0]["bar"])] * n) or n)(old(self, rows, known_only)))
    monkeypatch.setattr(alert, "alert_results", types.SimpleNamespace(update=lambda r: [], summary=lambda r: ""))
    monkeypatch.setattr(alert, "missed_results", types.SimpleNamespace(update=lambda *a, **k: [], summary=lambda r: "탈락 요약"))
    assert alert.main([]) == 0
    assert [r[0] for r in rounds] == want
    assert [s[1] for s in sent if s[0] == "005930"] == [b for b in want if b >= "1000"]
    assert not [s for s in sent if s[0] == "000001"]
    assert all(items == ["005930"] for b, items in rounds if b > "1010")
    assert "패턴 알림 종료" in reports[-1] and "탈락 요약" in reports[-1]
