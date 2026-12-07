"""라벨로부터 '두껍다'(및 급락·급등) 기준값 정하기.

  python find_threshold.py

captures/labels.csv 에서 '패턴 맞음(1)'과 '아님(0)'만 사용합니다 (애매(2)는 제외).
각 이미지의 특징값을 라벨 붙일 때 찍은 위치 기준으로 다시 계산한 뒤,
특징마다 패턴/아님을 가장 잘 가르는 기준값을 찾습니다.

결과
  화면 출력                 : 특징별 기준값, 맞힌 비율, 분포
  captures/thresholds.yaml  : 기준값 (3·4단계에서 읽어 씀)
  captures/threshold_report.csv : 라벨된 이미지별 특징값 (엑셀로 열어 확인)
"""
from __future__ import annotations

import csv
import datetime as dt
import math
import sys
from pathlib import Path

import yaml

import features
import labels_io as L
from capture import load_config

BASE = Path(__file__).resolve().parent
MIN_EACH = 5


def confusion(vals, ys, thr, sign):
    tp = fp = tn = fn = 0
    for v, y in zip(vals, ys):
        pred = v >= thr if sign > 0 else v <= thr
        if pred and y: tp += 1
        elif pred and not y: fp += 1
        elif not pred and y: fn += 1
        else: tn += 1
    return tp, fp, tn, fn


def best_threshold(vals, ys, sign):
    """Youden J(= 패턴 맞힌 비율 - 아님을 잘못 잡은 비율)가 최대인 기준값."""
    uniq = sorted(set(vals))
    cands = [(a + b) / 2 for a, b in zip(uniq, uniq[1:])] or uniq
    P = sum(ys); N = len(ys) - P
    best = None
    for t in cands:
        tp, fp, tn, fn = confusion(vals, ys, t, sign)
        j = tp / P - fp / N
        # 같은 점수면 오탐이 적은 쪽
        key = (j, -fp)
        if best is None or key > best[0]:
            best = (key, t, (tp, fp, tn, fn))
    return best[1], best[2]


def hist(vals, ys, lo, hi, bins=10):
    if hi - lo < 1e-9:
        return f"    모든 값이 {lo:.3f} 로 같음 (이 특징으로는 구분 불가)"
    lines = []
    step = (hi - lo) / bins or 1
    for k in range(bins):
        a = lo + k * step
        b = a + step
        inb = [(v, y) for v, y in zip(vals, ys) if (a <= v < b) or (k == bins - 1 and v == b)]
        pos = sum(1 for _, y in inb if y)
        neg = len(inb) - pos
        lines.append(f"    {a:5.2f}~{b:5.2f} | 패턴 {'●' * pos:<20s} 아님 {'○' * neg}")
    return "\n".join(lines)


def main():
    cfg = load_config(BASE / "config.yaml")
    root = BASE / cfg.get("output_dir", "captures")
    index = {r["image"]: r for r in L.load_index(BASE, root)}
    labels = L.load_labels(root)

    data = []
    for img, lab in labels.items():
        if lab["label"] not in ("0", "1") or img not in index:
            continue
        try:
            f = L.compute_for(BASE, index[img], lab.get("pattern_x"))
        except Exception as e:
            print("특징 계산 실패:", img, e)
            continue
        data.append((img, int(lab["label"]), lab.get("pattern_x", ""), f))

    P = sum(d[1] for d in data)
    N = len(data) - P
    print(f"라벨: 패턴 {P}개, 아님 {N}개 (애매·파일없음 제외)")
    if P == 0 or N == 0:
        print("패턴 맞음과 아님이 각각 1개 이상 있어야 합니다.")
        return 1
    if P < MIN_EACH or N < MIN_EACH:
        print(f"※ 각각 {MIN_EACH}개 이상 모이면 기준값이 더 믿을 만해집니다. 지금 결과는 참고용입니다.")

    with open(root / "threshold_report.csv", "w", newline="", encoding="utf-8-sig") as fo:
        w = csv.writer(fo)
        w.writerow(["image", "label", "pattern_x", "x_used"] + features.FEATURE_NAMES)
        for img, y, px, f in data:
            w.writerow([img, y, px, f.get("x_used", "")] + [f.get(k, "") for k in features.FEATURE_NAMES])

    out = {"created_at": dt.datetime.now().isoformat(timespec="seconds"),
           "n_pattern": P, "n_not": N, "window_px": features.WINDOW_PX, "features": {}}
    for k in features.FEATURE_NAMES:
        sign = features.FEATURE_SIGN[k]
        pairs = [(f[k], y) for _, y, _, f in data if f.get(k, "") != "" and not math.isnan(float(f[k]))]
        if len({y for _, y in pairs}) < 2:
            print(f"\n[{features.FEATURE_KO[k]}] 값이 없어 건너뜀")
            continue
        vals = [float(v) for v, _ in pairs]
        ys = [y for _, y in pairs]
        thr, (tp, fp, tn, fn) = best_threshold(vals, ys, sign)
        pos_vals = [v for v, y in pairs if y]
        safe_thr = min(pos_vals) if sign > 0 else max(pos_vals)  # 패턴을 하나도 놓치지 않는 기준
        stp, sfp, stn, sfn = confusion(vals, ys, safe_thr, sign)
        op = "이상" if sign > 0 else "이하"
        print(f"\n[{features.FEATURE_KO[k]}] ({k})  패턴일 때 값이 {'커야' if sign > 0 else '작아야'} 함")
        j = tp / (tp + fn) - fp / (fp + tn)
        verdict = "잘 가름" if j >= 0.6 else ("조금 가름" if j >= 0.2 else "거의 못 가름 → 이 특징은 기준으로 쓰지 않는 게 좋음")
        print(f"  추천 기준값 {thr:.3f} {op}: 패턴 {tp}/{tp + fn} 맞힘, 아님 {fp}/{fp + tn} 잘못 잡음  [{verdict}]")
        print(f"  안 놓치는 기준값 {safe_thr:.3f} {op}: 패턴 {stp}/{stp + sfn} 맞힘, 아님 {sfp}/{sfp + stn} 잘못 잡음")
        print(hist(vals, ys, min(vals), max(vals)))
        out["features"][k] = {"name": features.FEATURE_KO[k], "op": ">=" if sign > 0 else "<=",
                              "threshold": round(thr, 3), "threshold_no_miss": round(safe_thr, 3),
                              "tp": tp, "fp": fp, "tn": tn, "fn": fn,
                              "separation": round(j, 3), "use": j >= 0.2}

    # 쓸 만한 조건(use=True)을 모두 만족할 때(AND) 결과
    core = [k for k in features.FEATURE_NAMES if out["features"].get(k, {}).get("use")]
    if core:
        tp = fp = tn = fn = 0
        for _, y, _, f in data:
            ok = True
            for k in core:
                v = f.get(k, "")
                if v == "" or math.isnan(float(v)):
                    ok = False
                    break
                t = out["features"][k]["threshold"]
                ok &= float(v) >= t if features.FEATURE_SIGN[k] > 0 else float(v) <= t
            tp += ok and y; fp += ok and not y; fn += (not ok) and y; tn += (not ok) and not y
        names = ", ".join(features.FEATURE_KO[k] for k in core)
        print(f"\n[쓸 만한 조건 모두 만족 = 알림] ({names}) 패턴 {tp}/{tp + fn} 맞힘, 아님 {fp}/{fp + tn} 잘못 잡음")
        out["combined_rule"] = {"features": core, "tp": tp, "fp": fp, "tn": tn, "fn": fn}

    with open(root / "thresholds.yaml", "w", encoding="utf-8") as fo:
        yaml.safe_dump(out, fo, allow_unicode=True, sort_keys=False)
    print(f"\n저장: {root / 'thresholds.yaml'}\n      {root / 'threshold_report.csv'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
