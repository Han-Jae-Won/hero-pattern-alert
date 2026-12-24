"""알림을 보낸 패턴이 그 뒤 얼마나 올랐는지 기록: captures/alert_results.csv (엑셀로 열림)

알림가(그 패턴의 첫 알림 때 현재가) 대비 당일 종가, 1·3·5거래일 뒤 종가, 다음 날부터 5거래일 동안의 최고·최저를 %로 적는다.
시세는 네이버 일봉(수정주가). 알림 프로그램이 끝날 때마다 채우고, 5거래일이 지난 줄은 더 바꾸지 않는다.

  python alert_results.py        지금 채우고 보기
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import logging
import os
import sys
from pathlib import Path

log = logging.getLogger("results")
BASE = Path(__file__).resolve().parent
FIELDS = ["날짜", "종목코드", "종목명", "패턴시각", "알림가", "당일종가%", "1일뒤%", "3일뒤%", "5일뒤%",
          "5일최고%", "5일최저%", "상태"]
HOLD = 5
DONE, WAIT, NO_PRICE, MISMATCH = "완료", "진행 중", "알림가 못 읽음", "가격 안 맞음"


def fetch_daily(code: str) -> list[dict]:
    from webapp.core import _naver_daily
    return _naver_daily(code, 40)


def _price(v) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def load(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8-sig") as f:
        # 엑셀에서 저장하면 005930 이 5930 으로 바뀌므로 되돌림
        return [{**r, "종목코드": r["종목코드"].zfill(6), "패턴시각": r["패턴시각"].zfill(4) if r["패턴시각"] else ""}
                for r in csv.DictReader(f)]


def add_sent(rows: list[dict], sent: dict) -> None:
    """보낸 기록(sent.json)에서 아직 없는 패턴을 더한다."""
    have = {(r["날짜"], r["종목코드"], r["패턴시각"]) for r in rows}
    for day in sorted(sent):
        for code, ents in sent[day].items():
            if code == "_notes" or len(code) != 6:
                continue
            first: dict[str, dict] = {}          # 패턴마다 가장 이른 알림 (현재가를 읽은 것 먼저)
            for e in sorted(ents, key=lambda e: (not _price(e.get("price")), int(e.get("bar_no", 1)))):
                first.setdefault(e.get("pattern", ""), e)
            for pt, e in first.items():
                if (day, code, pt) in have:
                    continue
                p = _price(e.get("price"))
                rows.append({**dict.fromkeys(FIELDS, ""), "날짜": day, "종목코드": code, "종목명": e.get("name", ""),
                             "패턴시각": pt, "알림가": p or "", "상태": WAIT if p else NO_PRICE})


def fill(row: dict, bars: list[dict], now: dt.datetime, price: str = "알림가") -> None:
    """bars: 과거 → 최신 일봉. 끝나지 않은 오늘 봉은 쓰지 않는다. price: 기준 가격이 든 칸."""
    today = now.date().isoformat()
    bars = [b for b in bars if b["time"] < today or (b["time"] == today and now.hour >= 16)]
    i = next((k for k, b in enumerate(bars) if b["time"] == row["날짜"]), None)
    if i is None:
        return
    base = float(row[price])
    if not bars[i]["low"] * 0.99 <= base <= bars[i]["high"] * 1.01:
        row["상태"] = MISMATCH             # 글자 인식이 틀렸거나, 그 뒤 액면분할 등으로 시세가 조정됨
        return
    pct = lambda v: f"{(v / base - 1) * 100:.1f}"  # noqa: E731
    after = bars[i + 1:i + 1 + HOLD]
    row["당일종가%"] = pct(bars[i]["close"])
    for n in (1, 3, 5):
        if len(after) >= n:
            row[f"{n}일뒤%"] = pct(after[n - 1]["close"])
    if after:
        row["5일최고%"] = pct(max(b["high"] for b in after))
        row["5일최저%"] = pct(min(b["low"] or b["close"] for b in after))
    if len(after) == HOLD:
        row["상태"] = DONE


def fill_all(rows: list[dict], fetch, now: dt.datetime, price: str = "알림가") -> None:
    got: dict[str, list[dict]] = {}
    for r in rows:
        if r["상태"] != WAIT:
            continue
        code = r["종목코드"]
        if code not in got:
            try:
                got[code] = fetch(code)
            except Exception as e:
                log.warning("%s 시세를 못 받아 다음에 다시 채웁니다: %s", code, e)
                got[code] = []
        fill(r, got[code], now, price)


def write(path: Path, rows: list[dict], fields: list[str]) -> None:
    if not rows:
        return
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, path)                  # 엑셀에서 열어 두면 여기서 PermissionError


def update(root: Path, fetch=fetch_daily, now: dt.datetime | None = None) -> list[dict]:
    path = root / "alert_results.csv"
    rows = load(path)
    try:
        sent = json.loads((root / "alerts" / "sent.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        sent = {}
    add_sent(rows, sent)
    fill_all(rows, fetch, now or dt.datetime.now())
    write(path, rows, FIELDS)
    return rows


def summary(rows: list[dict], last: int = 20) -> str:
    done = [r for r in rows if r["상태"] == DONE][-last:]
    if not done:
        return ""
    avg = lambda k: sum(float(r[k]) for r in done) / len(done)  # noqa: E731
    up = sum(float(r["5일뒤%"]) > 0 for r in done)
    return (f"지난 알림 {len(done)}건의 5거래일 뒤: 평균 {avg('5일뒤%'):+.1f}%, 오른 것 {up}건 "
            f"(5일 안 최고 평균 {avg('5일최고%'):+.1f}%)")


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    from capture import load_config
    root = BASE / (load_config(BASE / "config.yaml") or {}).get("output_dir", "captures")
    try:
        rows = update(root)
    except PermissionError:
        print("alert_results.csv 를 엑셀에서 닫고 다시 실행하세요.")
        return 1
    for r in rows[-30:]:
        print(f"  {r['날짜']} {r['종목코드']} {r['종목명']} 알림가 {r['알림가'] or '-'} | 당일 {r['당일종가%'] or '-'} · "
              f"1일 {r['1일뒤%'] or '-'} · 3일 {r['3일뒤%'] or '-'} · 5일 {r['5일뒤%'] or '-'} · "
              f"최고 {r['5일최고%'] or '-'} · 최저 {r['5일최저%'] or '-'} ({r['상태']})")
    print(summary(rows) or "아직 5거래일이 지난 알림이 없습니다.")
    print(f"기록 {len(rows)}건: {root / 'alert_results.csv'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
