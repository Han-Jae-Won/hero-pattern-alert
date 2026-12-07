"""3단계: 라벨로 패턴 판정 모델 학습.

  python train.py                 학습 + 성능 확인 + models/pattern_model.json 저장
  python train.py --no-auto-neg   '자동 아님 예시'를 쓰지 않음

입력  captures/index.csv (캡처 기록, 패널 좌표) + captures/labels.csv (2단계 라벨)
      라벨 1(패턴)·0(아님)만 사용, 2(애매)는 제외. 클릭한 시점(pattern_x)이 있으면 그 위치 기준.
출력  models/pattern_model.json      4단계 알림·predict.py 가 읽는 모델
      captures/train_report.csv      이미지별 '하나 빼고 학습' 점수 (엑셀로 확인)

샘플이 적을 때를 위한 장치
  - 클릭 위치를 ±2, ±4px 밀어 본 것도 같은 라벨로 학습 (클릭이 조금 어긋나도 괜찮게)
  - 자동 아님 예시: 패턴(1) 이미지에서 시점을 클릭했다면, 그보다 하루·이틀 전 위치와
    (가격이 이미 오른 뒤의) 최신 봉 위치를 '아님'으로 약하게(가중치 0.5) 추가
  - 성능은 '하나 빼고 학습(leave-one-out)'으로 잼: 이미지 한 장을 빼고 학습한 모델이 그 장을 맞히는지
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image

import features
import labels_io as L
import pattern_model as M
from capture import load_config

BASE = Path(__file__).resolve().parent
MODEL_PATH = BASE / "models" / "pattern_model.json"
AUTO_NEG_W = 0.5
L2_FEAT, L2_PROF = 1.0, 20.0


def display_name(row: dict) -> str:
    n = " ".join(x for x in (row.get("code", ""), row.get("name", "")) if x)
    if not n:
        n = row.get("window_title", "").replace("import:", "") or Path(row["image"]).stem
    return f"{n} {row.get('date', '')} {row.get('bar', '')}".strip()


def build_samples(base: Path, index: dict, labels: dict, auto_neg: bool):
    """학습 표본 만들기. 돌려주는 값: 표본 목록, 이미지별 원래 위치 표본(평가·예시용)."""
    samples, originals = [], []
    for img_rel, lab in labels.items():
        if lab.get("label") not in ("0", "1") or img_rel not in index:
            continue
        row = index[img_rel]
        try:
            ch = M.Chart(Image.open(base / img_rel), L.boxes_of(row))
        except Exception as e:
            print(f"  건너뜀 {img_rel}: {e}")
            continue
        y = int(lab["label"])
        px = lab.get("pattern_x", "")
        x0 = int(float(px)) if px not in ("", None) else int(ch.latest_x)
        name = display_name(row)
        for s in M.SHIFTS:
            x = x0 + s
            samples.append({"group": img_rel, "y": y, "w": 1.0 / len(M.SHIFTS), "auto": False,
                            "fv": M.feat_vector(ch.feats(x)), "pv": ch.profile(x)})
        originals.append({"group": img_rel, "y": y, "x": x0, "name": name,
                          "fv": M.feat_vector(ch.feats(x0)), "pv": ch.profile(x0),
                          "f": ch.feats(x0)})
        if auto_neg and y == 1 and px not in ("", None):
            left_limit = ch.boxes[1].left + ch.day_px // 2
            for k in (1, 2):
                x = x0 - k * ch.day_px
                if x > left_limit:
                    samples.append({"group": img_rel, "y": 0, "w": AUTO_NEG_W, "auto": True,
                                    "fv": M.feat_vector(ch.feats(x)), "pv": ch.profile(x)})
            fl = ch.feats(None)
            rise = fl.get("p1_price_rise", "")
            if ch.latest_x - x0 > 5 * M.bar_px(ch.boxes) and rise != "" and float(rise) >= 0.3:
                samples.append({"group": img_rel, "y": 0, "w": AUTO_NEG_W, "auto": True,
                                "fv": M.feat_vector(fl), "pv": ch.profile(ch.latest_x)})
    return samples, originals


def fit(samples):
    X1 = np.array([s["fv"] for s in samples])
    X2 = np.array([s["pv"] for s in samples])
    y = np.array([s["y"] for s in samples])
    w = np.array([s["w"] for s in samples])
    return M.LogReg(L2_FEAT).fit(X1, y, w), M.LogReg(L2_PROF).fit(X2, y, w)


def loo(samples, originals):
    """이미지 한 장씩 빼고 학습 → 그 장의 점수."""
    out = []
    for o in originals:
        tr = [s for s in samples if s["group"] != o["group"]]
        if len({s["y"] for s in tr}) < 2:
            out.append(None)
            continue
        f, p = fit(tr)
        out.append((float(f.predict(o["fv"])[0]), float(p.predict(o["pv"])[0])))
    return out


def youden(scores, ys):
    P = sum(ys); N = len(ys) - P
    best = (-9, 0.5)
    u = sorted(set(scores))
    for t in [(a + b) / 2 for a, b in zip(u, u[1:])] or u:   # 두 점수 사이 중간값
        tp = sum(1 for s, y in zip(scores, ys) if s >= t and y)
        fp = sum(1 for s, y in zip(scores, ys) if s >= t and not y)
        j = tp / P - fp / N
        if j > best[0] + 1e-9:
            best = (j, t)
    return best[1]


def count(scores, ys, t):
    tp = sum(1 for s, y in zip(scores, ys) if s >= t and y)
    fp = sum(1 for s, y in zip(scores, ys) if s >= t and not y)
    return tp, fp


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-auto-neg", action="store_true")
    a = ap.parse_args(argv)

    cfg = load_config(BASE / "config.yaml")
    root = BASE / cfg.get("output_dir", "captures")
    index = {r["image"]: r for r in L.load_index(BASE, root)}
    labels = L.load_labels(root)
    print("특징값 계산 중...")
    samples, originals = build_samples(BASE, index, labels, not a.no_auto_neg)
    P = sum(o["y"] for o in originals)
    N = len(originals) - P
    n_auto = sum(1 for s in samples if s["auto"])
    print(f"라벨: 패턴 {P}장, 아님 {N}장 (+ 자동 아님 예시 {n_auto}개)")
    if P == 0 or (N == 0 and n_auto == 0):
        print("패턴(1)과 아님(0) 예시가 각각 1개 이상 필요합니다. label.bat 으로 라벨을 더 붙여 주세요.")
        return 1
    if P < 5 or N < 5:
        print("※ 패턴·아님 각각 5장 미만이라 아래 성능은 참고용입니다 (목표: 패턴 20장, 아님 50장).")

    # 1) 성능 확인: 하나 빼고 학습
    lo = loo(samples, originals)
    ev = [(o, r) for o, r in zip(originals, lo) if r is not None]
    weight = 0.5
    thr, thr_nomiss = 0.5, None
    if ev:
        ys = [o["y"] for o, _ in ev]
        if len(ev) >= 20 and 0 < sum(ys) < len(ys):
            # 표본이 충분하면 두 모델 비중을 성능으로 고름
            def acc(wf):
                sc = [wf * f + (1 - wf) * p for _, (f, p) in ev]
                t = youden(sc, ys)
                tp, fp = count(sc, ys, t)
                return tp / sum(ys) - fp / (len(ys) - sum(ys))
            weight = max((0.25, 0.5, 0.75), key=acc)
        comb = [weight * f + (1 - weight) * p for _, (f, p) in ev]
        print("\n[하나 빼고 학습한 결과] (그 장을 학습에 안 쓰고 맞혀 본 점수)")
        for (o, (f, p)), c in zip(ev, comb):
            mark = "패턴" if o["y"] else "아님"
            print(f"  {mark}  점수 {c:.2f} (특징 {f:.2f}, 모양 {p:.2f})  {o['name']}")
        if 0 < sum(ys) < len(ys):
            if sum(ys) >= 3 and len(ys) - sum(ys) >= 3:
                thr = round(youden(comb, ys), 3)
            pos = [c for c, y in zip(comb, ys) if y]
            thr_nomiss = round(max(0.05, min(pos) - 0.05), 3)  # 가장 낮은 패턴 점수보다 조금 아래
            for name, t in (("추천 기준", thr), ("안 놓치는 기준", thr_nomiss)):
                tp, fp = count(comb, ys, t)
                print(f"  {name} 점수 {t:.2f} 이상 → 패턴 {tp}/{sum(ys)} 맞힘, "
                      f"아님 {fp}/{len(ys) - sum(ys)} 잘못 잡음")
    else:
        print("\n(이미지가 너무 적어 '하나 빼고 학습' 평가는 건너뜀)")

    # 2) 가격 '아직 안 오름' 기준: 패턴 예시들의 시점 가격 상승폭보다 조금 여유 있게
    pr = [float(o["f"]["p1_price_rise"]) for o in originals
          if o["y"] == 1 and o["f"].get("p1_price_rise", "") != ""]
    price_gate = round(float(np.clip((max(pr) if pr else 0.2) + 0.1, 0.15, 0.5)), 3)

    # 3) 전체로 다시 학습해서 저장
    f, p = fit(samples)
    examples = [{"image": o["group"], "label": o["y"], "name": o["name"],
                 "prof": [round(v, 4) for v in o["pv"].tolist()]} for o in originals]
    meta = {"created_at": dt.datetime.now().isoformat(timespec="seconds"),
            "n_pattern": P, "n_not": N, "n_auto_neg": n_auto,
            "window_px": features.WINDOW_PX, "bars_per_day": features.BARS_PER_DAY}
    model = M.PatternModel(f, p, weight, thr, thr_nomiss, price_gate, examples, meta)
    model.save(MODEL_PATH)

    with open(root / "train_report.csv", "w", newline="", encoding="utf-8-sig") as fo:
        w = csv.writer(fo)
        w.writerow(["image", "name", "label", "x", "loo_score", "loo_feat", "loo_shape"]
                   + features.FEATURE_NAMES)
        for o, r in zip(originals, lo):
            c = "" if r is None else round(weight * r[0] + (1 - weight) * r[1], 3)
            w.writerow([o["group"], o["name"], o["y"], o["x"], c,
                        "" if r is None else round(r[0], 3), "" if r is None else round(r[1], 3)]
                       + [o["f"].get(k, "") for k in features.FEATURE_NAMES])

    # 특징값 모델이 무엇을 중요하게 봤는지
    print("\n[특징값 모델이 본 중요도] (+ 클수록 패턴, - 작을수록 패턴)")
    for k, wt in sorted(zip(features.FEATURE_NAMES, f.w), key=lambda t: -abs(t[1])):
        print(f"  {features.FEATURE_KO[k]:<22s} {wt:+.2f}")
    print(f"\n알림 기준 점수 {thr:.2f} 이상 + 그 뒤 가격 상승폭 {price_gate:.2f} 이하 (패널 높이 대비)")
    print(f"저장: {MODEL_PATH}\n      {root / 'train_report.csv'}")
    print("다음: predict.bat 으로 오늘 캡처를 판정해 보세요.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
