"""기준에 걸려 알리지 않은 패턴이 그 뒤 얼마나 올랐는지 기록: captures/missed_results.csv

두께·바닥·상승률·점수 기준이 너무 빡빡한지, 알린 패턴(alert_results.csv)의 성적과 비교해 확인한다.
탈락 기록은 판정할 때마다 쌓이는 captures/predictions.csv 에서 가져오므로, 이 기능이 생기기 전 것도 나온다.
탈락 때 가격은 그때 캡처한 그림에서 읽는다. 뒤 시세 계산은 alert_results.py 와 같다.

  python missed_results.py       지금 채우고 알린 패턴과 비교해 보기
"""
from __future__ import annotations

import csv
import datetime as dt
import logging
import sys
from pathlib import Path

import alert_results as R

log = logging.getLogger("missed")
BASE = Path(__file__).resolve().parent
PRICE = "탈락때가격"
FIELDS = ["날짜", "종목코드", "종목명", "패턴시각", "봉", "탈락이유", "점수", "두께", "바닥", "패턴뒤상승%", PRICE,
          "당일종가%", "1일뒤%", "3일뒤%", "5일뒤%", "5일최고%", "5일최저%", "상태", "그림"]
KEEP_DAYS = 40            # 이보다 오래된 탈락은 새로 넣지 않음 (네이버 일봉을 40개만 받음)
ENOUGH = 20               # 이보다 적으면 우연일 수 있다고 알림
SHORT = {"두께": "두께 부족", "바닥": "바닥까지 안 내려옴", "상승": "이미 많이 오름", "점수": "점수 낮음"}


def _num(v) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def failed(r: dict, cfg: dict) -> dict[str, bool]:
    """걸린 기준마다 '아깝게'(기준에 거의 닿음)였는지. 급락이 없었거나 6봉이 지난 것은 빈 dict."""
    n = _num(r.get("bar_no"))
    if n is None or n > int(cfg.get("surge_bars") or 6):
        return {}
    out = {}
    score, thr = _num(r.get("score")), _num(r.get("threshold"))
    if score is not None and thr is not None and score < thr:
        out["점수"] = score >= thr - 0.1
    v, lim = _num(r.get("blue_bottom")), _num(cfg.get("blue_bottom_min", 0.90))
    if v is not None and lim is not None and v < lim:
        out["바닥"] = v >= lim - 0.05
    v, lim = _num(r.get("cyan_today")), _num(cfg.get("cyan_min", 0.30))
    if str(cfg.get("cyan_mode", "today")) == "prev_lead":
        if "두께 부족" in (r.get("reason") or ""):
            out["두께"] = False
    elif v is not None and lim is not None and v < lim:
        out["두께"] = v >= lim - 0.05
    v, lim = _num(r.get("surge_pct")), float(cfg.get("surge_max_pct") or 7)
    if v is not None and v > lim:
        out["상승"] = v <= lim + 3
    elif v is None and "이미 급등" in (r.get("reason") or ""):
        out["상승"] = False
    return out


def pick(preds: list[dict], cfg: dict, today: str) -> list[dict]:
    """탈락한 패턴마다 한 줄: 걸린 기준이 가장 적었던 (같으면 가장 이른) 봉. 한 번이라도 알림 기준을 넘은 패턴은 뺀다."""
    from alert import pattern_time, same_pattern
    since = (dt.date.fromisoformat(today) - dt.timedelta(days=KEEP_DAYS)).isoformat()
    groups: dict[tuple, list[dict]] = {}
    for r in preds:
        day, code, bar = r.get("date") or "", r.get("code") or "", r.get("bar") or ""
        # 오늘 것은 아직 다음 봉에서 알림이 될 수 있어 내일 넣는다
        if since <= day < today and len(code) == 6 and len(bar) == 4 and bar.isdigit() and _num(r.get("bar_no")):
            groups.setdefault((day, code), []).append(r)
    out = []
    for (day, code), rows in sorted(groups.items()):
        found: list[dict] = []           # 패턴마다 {pt, best, alerted}
        for r in sorted(rows, key=lambda r: r["bar"]):
            hit = str(r.get("alert")) == "1"
            why = failed(r, cfg)
            if not hit and not why:
                continue
            n = int(_num(r["bar_no"]))
            pt = pattern_time(r["bar"], n)
            g = next((g for g in found if same_pattern(g["pt"], pt)), None)
            if g is None:
                g = {"pt": pt, "best": None, "alerted": False}
                found.append(g)
            g["alerted"] |= hit
            if not hit and (g["best"] is None or len(why) < len(g["best"][1])):
                g["best"] = (r, why, n)
        for g in found:
            if g["alerted"]:
                continue
            r, why, n = g["best"]
            near = len(why) == 1 and all(why.values())
            out.append({**dict.fromkeys(FIELDS, ""), "날짜": day, "종목코드": code, "종목명": r.get("name", ""),
                        "패턴시각": g["pt"], "봉": n, "탈락이유": "+".join(why) + (" (아깝게)" if near else ""),
                        "점수": r.get("score", ""), "두께": r.get("cyan_today", ""), "바닥": r.get("blue_bottom", ""),
                        "패턴뒤상승%": r.get("surge_pct", ""), "그림": r.get("image", "")})
    return out


def read_price(image: str, cfg: dict, index: dict) -> int:
    """탈락 때 캡처에서 현재가를 읽는다. 못 읽으면 0."""
    from PIL import Image

    import labels_io as L
    import panels
    import price_ocr
    path = BASE / image
    if not image or not path.exists():
        return 0
    img = Image.open(path).convert("RGB")
    boxes = L.boxes_of(index.get(image, {})) or panels.split_panels(img)
    return R._price(price_ocr.read_quote(img, boxes, cfg).get("price"))


def update(root: Path, cfg: dict, fetch=R.fetch_daily, price=None, now: dt.datetime | None = None,
           limit: int | None = None) -> list[dict]:
    """limit: 한 번에 가격을 읽을 탈락 수 (최근 것부터). 나머지는 다음에 이어서 한다."""
    from predict import read_predictions
    now = now or dt.datetime.now()
    path = root / "missed_results.csv"
    rows = R.load(path)
    have = {(r["날짜"], r["종목코드"], r["패턴시각"]) for r in rows}
    new = [r for r in pick(read_predictions(root), cfg, now.date().isoformat())
           if (r["날짜"], r["종목코드"], r["패턴시각"]) not in have]
    if new and price is None:
        import labels_io as L
        index = {r["image"]: r for r in L.load_index(BASE, root)}
        price = lambda image: read_price(image, cfg, index)  # noqa: E731
    for r in sorted(new, key=lambda r: r["날짜"], reverse=True)[:limit]:
        try:
            p = price(r["그림"])
        except Exception as e:
            log.warning("%s 탈락 때 가격 읽기 실패: %s", r["종목코드"], e)
            p = 0
        r[PRICE], r["상태"] = p or "", R.WAIT if p else R.NO_PRICE
        rows.append(r)
    rows.sort(key=lambda r: (r["날짜"], r["패턴시각"], r["종목코드"]))
    R.fill_all(rows, fetch, now, PRICE)
    R.write(path, rows, FIELDS)
    return rows


def _stat(rows: list[dict]) -> tuple[int, float, float, int]:
    n = len(rows)
    avg = lambda k: sum(float(r[k]) for r in rows) / n  # noqa: E731
    return n, avg("5일뒤%"), avg("5일최고%"), sum(float(r["5일뒤%"]) > 0 for r in rows)


def groups(sent: list[dict], missed: list[dict]) -> list[tuple[str, list[dict]]]:
    done = lambda rows: [r for r in rows if r["상태"] == R.DONE]  # noqa: E731
    sent, missed = done(sent), done(missed)
    out = [("알린 패턴", sent), ("탈락 전체", missed)]
    for k, name in SHORT.items():
        only = [r for r in missed if r["탈락이유"].split(" ")[0] == k]
        out += [(f"{name}만 걸림", only), ("  그중 아깝게", [r for r in only if "아깝게" in r["탈락이유"]])]
    out.append(("기준 두 개 넘게 걸림", [r for r in missed if "+" in r["탈락이유"]]))
    return [(t, r) for t, r in out if r]


def table(sent: list[dict], missed: list[dict]) -> str:
    gs = groups(sent, missed)
    if not gs:
        return "아직 5거래일이 지난 기록이 없습니다."
    lines = ["5거래일 뒤 성적 (알림·탈락 때 가격 대비)"]
    for title, rows in gs:
        n, a5, hi, up = _stat(rows)
        lines.append(f"  {title}: {n}건 · 5일 뒤 평균 {a5:+.1f}% · 5일 안 최고 평균 {hi:+.1f}% · 오른 것 {up}건"
                     + ("  (아직 적어서 우연일 수 있음)" if n < ENOUGH else ""))
    lines.append("'아깝게'가 알린 패턴보다 꾸준히 좋으면 그 기준을 조금 풀어 볼 만합니다.")
    return "\n".join(lines)


def summary(rows: list[dict], last: int = 50) -> str:
    done = [r for r in rows if r["상태"] == R.DONE][-last:]
    if not done:
        return ""
    n, a5, hi, up = _stat(done)
    return f"탈락한 패턴 {n}건의 5거래일 뒤: 평균 {a5:+.1f}%, 오른 것 {up}건 (5일 안 최고 평균 {hi:+.1f}%)"


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    from capture import load_config
    cfg = load_config(BASE / "config.yaml") or {}
    root = BASE / cfg.get("output_dir", "captures")
    print("탈락한 패턴의 가격과 뒤 시세를 채우는 중입니다. 처음에는 몇 분 걸릴 수 있습니다.")
    try:
        sent, rows = R.update(root), update(root, cfg)
    except PermissionError as e:
        print(f"{Path(e.filename2 or e.filename or 'csv').name} 을 엑셀에서 닫고 다시 실행하세요.")
        return 1
    for r in rows[-30:]:
        print(f"  {r['날짜']} {r['종목코드']} {r['종목명']} {r['패턴시각']} {r['탈락이유']} | 5일 {r['5일뒤%'] or '-'} · "
              f"최고 {r['5일최고%'] or '-'} ({r['상태']})")
    print("\n" + table(sent, rows))
    print(f"기록 {len(rows)}건: {root / 'missed_results.csv'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
