"""3단계: 학습한 모델로 차트가 목표 패턴인지 판정 (4단계 Slack 알림이 이 모듈을 씀).

  python predict.py                    오늘 캡처 중 종목별 가장 최근 것 판정
  python predict.py --date 2026-02-27  그 날짜 캡처 판정
  python predict.py --all              index.csv 의 모든 캡처 판정 (라벨 확인용)
  python predict.py 파일.png [...]     이미지 파일 직접 판정 (패널 자동 분리)
  python predict.py 파일.png --at 780  특정 위치(가로 픽셀)의 점수만 보기

판정 방법 ("오늘 기준")
  1) 오늘 봉 구간(09:00 ~ 캡처 시각, 가져온 스크린샷은 마지막 하루치)을 3px 간격으로 훑으며
     각 위치를 '패턴 시점'으로 보고 점수(0~1)를 잰다 → 가장 높은 위치 = 후보 시점
  2) 후보 시점 이후 지금까지 가격이 price_gate 보다 많이 올랐으면 '이미 급등'으로 알림 안 함
  3) 점수 ≥ 기준 점수 이고 아직 급등 전이면 알림 대상
결과  captures/predictions.csv (누적), 알림 대상은 captures/alerts/날짜/ 에 표시한 그림 저장
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import sys
from pathlib import Path

from PIL import Image, ImageDraw

import features
import labels_io as L
import panels
import pattern_model as M
import screenshot_crop
from capture import load_config

BASE = Path(__file__).resolve().parent
MODEL_PATH = BASE / "models" / "pattern_model.json"
STEP_PX = 3
PRED_FIELDS = ["run_at", "date", "bar", "code", "name", "image", "alert", "reason", "score",
               "score_feat", "score_shape", "threshold", "best_x", "rise_since", "price_gate",
               "bar_no", "surge_pct", "blue_bottom", "cyan_today",
               "nearest", "nearest_dist"] + features.FEATURE_NAMES


def read_predictions(root: Path) -> list[dict]:
    """predictions.csv 전체. 칸이 늘기 전에 만든 파일은 첫 줄(제목)이 예전 것이라, 칸 수로 새 줄을 알아본다."""
    path = root / "predictions.csv"
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = csv.reader(f)
        head = next(rows, [])
        return [dict(zip(PRED_FIELDS if len(r) == len(PRED_FIELDS) else head, r)) for r in rows if r]


def today_start_x(ch: M.Chart, bar: str, late_min: int = 0) -> int:
    """오늘 첫 봉의 x. bar 가 'HHMM'(캡처 시각)이면 그만큼, 아니면 하루치.
    late_min: 장이 9시보다 늦게 연 날(새해 첫 거래일 등) 늦은 분."""
    n = None
    if bar and bar.isdigit() and len(bar) == 4:
        mins = int(bar[:2]) * 60 + int(bar[2:]) - 9 * 60 - late_min
        n = max(1, mins // 10)
    if n is None:
        return int(ch.latest_x - ch.day_px)
    return int(ch.latest_x - n * M.bar_px(ch.boxes))


def _no_drop(ch: M.Chart, thr: float, gate: float) -> dict:
    out = {"alert": 0, "reason": "오늘 급락 없음", "score": 0.0, "score_feat": 0.0, "score_shape": 0.0,
           "threshold": thr, "best_x": int(ch.latest_x), "rise_since": "", "price_gate": gate,
           "surge_pct": "", "blue_bottom": "", "cyan_today": "", "bar_no": "", "nearest": "", "nearest_dist": ""}
    out.update({k: "" for k in features.FEATURE_NAMES})
    return out


class RuleModel:
    """학습 모델(models/pattern_model.json)이 없을 때 쓰는 '규칙만' 판정.
    점수는 늘 1 (통과)로 두고, 사용자 규칙(바닥·두께·6봉·상승률)만 본다. sim.bat/test_run 과 같은 기준."""
    rule_only = True
    threshold = 0.0

    def __init__(self, price_gate: float = 0.3):
        self.price_gate = price_gate

    def score_parts(self, fv, prof):
        return 1.0, 1.0, 1.0

    def nearest(self, prof, k: int = 1):
        return []


def load_model(path: Path = MODEL_PATH):
    """학습 모델이 있으면 그것을, 없으면 규칙 판정(RuleModel)을 돌려준다."""
    if Path(path).exists():
        try:
            return M.PatternModel.load(path)
        except Exception as e:
            print(f"모델 파일을 못 읽어 규칙 판정으로 합니다: {e}")
    return RuleModel()


def judge(model, ch: M.Chart, bar: str = "", cfg: dict | None = None,
          at: int | None = None, late_min: int = 0) -> dict:
    """차트 한 장 판정. 돌려주는 dict 는 predictions.csv 한 줄."""
    cfg = cfg or {}
    if getattr(model, "rule_only", False) and at is None:
        # 규칙 판정: 오늘 급락 자리마다 규칙을 따져, 알림인 것 중 가장 최근 급락을 고른다
        lo = max(today_start_x(ch, bar, late_min), ch.boxes[1].left + 5)
        drops = ch.drop_points(lo - 3, int(ch.latest_x))
        if not drops:
            out = _no_drop(ch, 0.0, float(cfg.get("price_gate") or model.price_gate))
            out["rule_only"] = 1
            return out
        res = [judge(model, ch, bar, cfg, at=d, late_min=late_min) for d in drops]
        hit = [r for r in res if r["alert"]]
        out = max(hit, key=lambda r: r["best_x"]) if hit else res[-1]
        out["rule_only"] = 1
        return out
    thr = float(cfg.get("alert_threshold") or model.threshold)
    gate = float(cfg.get("price_gate") or model.price_gate)
    drops = []
    if at is not None:
        xs = [int(at)]
    else:
        lo = max(today_start_x(ch, bar, late_min), ch.boxes[1].left + 5)
        if cfg.get("fast_drop_scan", True) is not False:
            # 빠른 판정: 오늘 구간에서 파란 선이 급락한 곳 주변만 모델로 본다. 급락이 없으면 바로 '아님'.
            drops = ch.drop_points(lo - 3, int(ch.latest_x))
            if not drops:
                return _no_drop(ch, thr, gate)
            xs = sorted({d + o for d in drops for o in (-3, 0, 3, 6) if lo - 3 <= d + o <= ch.latest_x})
        else:
            xs = list(range(lo, int(ch.latest_x) + 1, STEP_PX))
            if not xs or xs[-1] != int(ch.latest_x):
                xs.append(int(ch.latest_x))
    best = None
    for x in xs:
        s, sf, sp = model.score_parts(M.feat_vector(ch.feats(x)), ch.profile(x))
        if best is None or s > best[0]:
            best = (s, sf, sp, x)
    s, sf, sp, x = best
    rise = ch.price_rise_since(x)
    near = model.nearest(ch.profile(x))
    # 사용자 규칙: 패턴 시점부터 10분봉 N개(기본 6) 안에 X%(기본 10) 넘게 오르면 패턴 불일치
    n_bars = int(cfg.get("surge_bars") or 6)
    max_pct = float(cfg.get("surge_max_pct") or 7)
    surge = float("nan")
    if cfg.get("surge_rule", True) is not False:
        if not hasattr(ch, "_axis"):
            import price_ocr
            ch._axis = price_ocr.read_axis(ch.img, ch.boxes, cfg)
        if ch._axis:
            surge = ch.rise_pct_within(x, n_bars, ch._axis)
    # 사용자 규칙: 하늘색 영역 두께 ≥ cyan_min
    #   cyan_mode: today (기본) = 당일(패턴 봉 ~ 지금) 두께만, prev_lead = 전일·후일 모두
    cmin = cfg.get("cyan_min", 0.30)
    fx = ch.feats(x)
    thin = []
    cyan_day = ch.cyan_today(x)
    if cmin not in (None, "", False):
        if str(cfg.get("cyan_mode", "today")) == "prev_lead":
            for k, ko in (("p2_cyan_prev", "전일"), ("p2_cyan_lead", "후일")):
                v = fx.get(k, "")
                if v != "" and float(v) < float(cmin):
                    thin.append(f"{ko} {float(v):.0%}")
        elif cyan_day == cyan_day and cyan_day < float(cmin):
            thin.append(f"당일 {cyan_day:.0%}")
    # 사용자 규칙: 파란 선 급락이 2번 패널 바닥(아래 blue_bottom_min 이상)까지 내려와야 함
    bmin = cfg.get("blue_bottom_min", 0.90)
    bottom = ch.blue_bottom_within(x, n_bars)
    # 패턴 시점이 몇 번째 봉 전인가 (패턴 봉 = 1봉째). 1~N봉째까지 봉마다 알림.
    bar_no = int(round((ch.latest_x - x) / M.bar_px(ch.boxes))) + 1
    if s < thr:
        alert, reason = False, "점수 낮음"
    elif bmin not in (None, "", False) and bottom == bottom and bottom < float(bmin):
        alert, reason = False, f"급락이 바닥까지 안 내려옴 ({bottom:.0%} < {float(bmin):.0%})"
    elif thin:
        alert, reason = False, f"하늘색 두께 부족 ({', '.join(thin)} < {float(cmin):.0%})"
    elif bar_no > n_bars:
        alert, reason = False, f"패턴 뒤 {n_bars}봉 지남 ({bar_no}봉째)"
    elif surge == surge and surge > max_pct:
        alert, reason = False, f"{n_bars}봉 내 {surge:.1f}% 상승 (불일치)"
    elif surge != surge and rise == rise and rise > gate:
        # 가격축을 못 읽어 %를 모를 때만 예전 픽셀 기준 사용
        alert, reason = False, "이미 급등"
    else:
        alert, reason = True, "패턴"
    out = {"alert": int(alert), "reason": reason, "score": round(s, 3),
           "score_feat": round(sf, 3), "score_shape": round(sp, 3), "threshold": thr,
           "best_x": x, "rise_since": M.nan_safe(rise), "price_gate": gate,
           "surge_pct": "" if surge != surge else round(surge, 2),
           "surge_bars": n_bars, "surge_max_pct": max_pct, "bar_no": bar_no,
           "blue_bottom": "" if bottom != bottom else round(bottom, 3),
           "cyan_today": "" if cyan_day != cyan_day else round(cyan_day, 3),
           "nearest": near[0]["name"] + (" (패턴)" if near[0]["label"] else " (아님)") if near else "",
           "nearest_dist": near[0]["dist"] if near else ""}
    out.update({k: ch.feats(x).get(k, "") for k in features.FEATURE_NAMES})
    return out


def draw(ch: M.Chart, res: dict, start_x: int) -> Image.Image:
    im = ch.img.copy()
    d = ImageDraw.Draw(im)
    b1, b3 = ch.boxes[0], ch.boxes[-1]
    d.rectangle((start_x, b1.top, ch.latest_x, b3.bottom), outline="#ffcc00", width=2)
    x = int(res["best_x"])
    d.line((x, b1.top, x, b3.bottom), fill="#ff0000", width=2)
    d.rectangle((b1.left + 4, b1.top + 4, b1.left + 230, b1.top + 22), fill="white")
    d.text((b1.left + 8, b1.top + 6), f"score {res['score']:.2f}  rise {res['rise_since']}",
           fill="#d00000")
    return im


def rows_to_judge(root: Path, a) -> list[dict]:
    rows = L.load_index(BASE, root)
    if a.all:
        return rows
    day = a.date or dt.date.today().isoformat()
    latest = {}
    for r in rows:
        if r.get("date") == day:
            latest[r.get("code") or r["image"]] = r   # index.csv 는 시간순 → 마지막이 최신
    return list(latest.values())


def load_chart_from_file(path: Path) -> tuple[M.Chart, dict]:
    img, _ = screenshot_crop.crop_chart(Image.open(path))
    boxes = panels.split_panels(img)
    row = {"image": str(path), "date": "", "bar": "", "code": "", "name": path.stem}
    return M.Chart(img, boxes), row


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="*")
    ap.add_argument("--date")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--at", type=int, help="이 가로 픽셀 위치의 점수만 (파일 1장일 때)")
    ap.add_argument("--draw", action="store_true", help="알림 아닌 것도 표시 그림 저장")
    a = ap.parse_args(argv)

    cfg = load_config(BASE / "config.yaml")
    root = BASE / cfg.get("output_dir", "captures")
    if not MODEL_PATH.exists():
        print("학습 모델이 없어 규칙(바닥·두께·상승률)만으로 판정합니다. (train.bat 으로 학습하면 점수도 봄)")
    model = load_model()

    jobs = []
    if a.files:
        for fpath in a.files:
            try:
                jobs.append(load_chart_from_file(Path(fpath)))
            except Exception as e:
                print(f"실패 {fpath}: {e}")
    else:
        for r in rows_to_judge(root, a):
            try:
                jobs.append((M.Chart(Image.open(BASE / r["image"]), L.boxes_of(r)), r))
            except Exception as e:
                print(f"실패 {r['image']}: {e}")
    if not jobs:
        print("판정할 캡처가 없습니다 (날짜를 확인하거나 --all 을 써 보세요).")
        return 1

    run_at = dt.datetime.now().isoformat(timespec="seconds")
    pred_path = root / "predictions.csv"
    new = not pred_path.exists()
    root.mkdir(parents=True, exist_ok=True)
    n_alert = 0
    with open(pred_path, "a", newline="", encoding="utf-8-sig") as fo:
        w = csv.DictWriter(fo, fieldnames=PRED_FIELDS, extrasaction="ignore")
        if new:
            w.writeheader()
        for ch, r in jobs:
            res = judge(model, ch, r.get("bar", ""), cfg, a.at)
            res.update({k: r.get(k, "") for k in ("date", "bar", "code", "name", "image")})
            res["run_at"] = run_at
            w.writerow(res)
            name = " ".join(x for x in (r.get("code"), r.get("name")) if x) or Path(r["image"]).stem
            flag = "★ 알림" if res["alert"] else f"  -  ({res['reason']})"
            print(f"{flag}  {name}  점수 {res['score']:.2f} (특징 {res['score_feat']:.2f}, "
                  f"모양 {res['score_shape']:.2f})  시점 x={res['best_x']}  그 뒤 상승 {res['rise_since']}"
                  f"  | 비슷한 예: {res['nearest']}")
            if res["alert"] or a.draw:
                n_alert += res["alert"]
                out = root / "alerts" / (r.get("date") or "files")
                out.mkdir(parents=True, exist_ok=True)
                stem = f"{r.get('bar', '')}_{Path(r['image']).stem}".strip("_")
                draw(ch, res, max(today_start_x(ch, r.get("bar", "")), ch.boxes[1].left)
                     ).save(out / f"{stem}.png")
    print(f"\n{len(jobs)}장 판정, 알림 대상 {n_alert}장. 결과: {pred_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
