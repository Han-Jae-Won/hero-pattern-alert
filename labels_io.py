"""라벨 저장/불러오기. captures/labels.csv 를 captures/index.csv 의 image 칸으로 연결한다.

labels.csv 칸:
  image        index.csv 의 image 와 같은 값 (연결 키)
  label        1 = 패턴 맞음, 0 = 아님, 2 = 애매 (학습·임계값 계산에서 제외)
  pattern_x    패턴 기준 위치 (차트 전체 이미지의 가로 픽셀). 비어 있으면 최신 봉 기준
  note         메모
  labeled_at   라벨 붙인 시각
  x_used, p2_cyan, p2_blue_drop, p1_price_rise, p2_cyan_lead
               라벨 붙일 때 계산한 특징값 (find_threshold.py 가 다시 계산하므로 참고용)
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import os
from pathlib import Path

from PIL import Image

import features
from panels import Box

LABEL_FIELDS = ["image", "label", "pattern_x", "note", "labeled_at", "x_used"] + features.FEATURE_NAMES
LABEL_KO = {"1": "패턴 맞음", "0": "아님", "2": "애매"}


def read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def load_index(base: Path, root: Path) -> list[dict]:
    """index.csv 행 중 이미지 파일이 실제로 있는 것만. 같은 이미지는 마지막 행만."""
    rows = {}
    for r in read_csv(root / "index.csv"):
        img = r.get("image") or ""
        if not (base / img).exists() and (root / img).exists():
            # 3단계까지의 capture.py 는 경로를 captures 폴더 기준으로 적었음 → 프로그램 폴더 기준으로 맞춤
            r["image"] = str((root / img).relative_to(base))
            r["panels"] = ";".join(str((root / p).relative_to(base)) if p and (root / p).exists() else p
                                   for p in (r.get("panels") or "").split(";"))
        if (base / r["image"]).exists():
            rows[r["image"]] = r
    return list(rows.values())


def load_labels(root: Path) -> dict[str, dict]:
    return {r["image"]: r for r in read_csv(root / "labels.csv")}


def save_labels(root: Path, labels: dict[str, dict]):
    path = root / "labels.csv"
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=LABEL_FIELDS, extrasaction="ignore")
        w.writeheader()
        for r in labels.values():
            w.writerow(r)
    os.replace(tmp, path)


def boxes_of(row: dict) -> list[Box]:
    try:
        return [Box(**d) for d in json.loads(row.get("panel_boxes") or "[]")]
    except Exception:
        return []


def compute_for(base: Path, row: dict, pattern_x: str | int | None, img: Image.Image | None = None) -> dict:
    img = img or Image.open(base / row["image"]).convert("RGB")
    x = int(float(pattern_x)) if pattern_x not in (None, "") else None
    return features.compute(img, boxes_of(row), x)


def make_label(image: str, label: str, pattern_x, feats: dict, note: str = "") -> dict:
    d = {"image": image, "label": label,
         "pattern_x": "" if pattern_x in (None, "") else int(float(pattern_x)),
         "note": note, "labeled_at": dt.datetime.now().isoformat(timespec="seconds")}
    d.update(feats)
    return d
