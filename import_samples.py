"""기존에 모아 둔 차트 스크린샷(휴대폰/PC)을 라벨링 대상으로 가져오기.

  python import_samples.py 폴더_또는_파일 [...]

- 흰 배경에 놓인 차트 창 부분을 자동으로 찾아 잘라냅니다 (휴대폰 화면 캡처도 가능).
- captures/imported/ 에 PNG로 저장하고, 패널 1~3을 잘라 captures/imported/panels/ 에 저장합니다.
- captures/index.csv 에 1단계 캡처와 같은 형식으로 한 줄씩 추가합니다 (bar 칸 = "import").
- 이미 가져온 파일(같은 이름)은 건너뜁니다.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import sys
from pathlib import Path

from PIL import Image

import panels
import screenshot_crop
from capture import FIELDS, load_config, safe

BASE = Path(__file__).resolve().parent
EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".webp"}


def iter_files(args):
    for a in args:
        p = Path(a)
        if p.is_dir():
            for f in sorted(p.rglob("*")):
                if f.suffix.lower() in EXTS:
                    yield f
        elif p.suffix.lower() in EXTS and p.exists():
            yield p
        else:
            print("건너뜀(이미지 아님):", p)


def existing_images(index: Path) -> set[str]:
    if not index.exists():
        return set()
    with open(index, encoding="utf-8-sig", newline="") as f:
        return {r["image"] for r in csv.DictReader(f)}


def main(argv):
    if not argv:
        print(__doc__)
        return 1
    cfg = load_config(BASE / "config.yaml")
    root = BASE / cfg.get("output_dir", "captures")
    out = root / "imported"
    (out / "panels").mkdir(parents=True, exist_ok=True)
    index = root / "index.csv"
    seen = existing_images(index)
    new_file = not index.exists()

    n_ok = n_skip = 0
    with open(index, "a", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new_file:
            w.writeheader()
        for src in iter_files(argv):
            stem = "imp_" + safe(src.stem)
            dst = out / f"{stem}.png"
            rel = str(dst.relative_to(BASE))
            if rel in seen:
                n_skip += 1
                continue
            try:
                img = Image.open(src)
                chart, box = screenshot_crop.crop_chart(img)
            except Exception as e:
                print(f"실패 {src.name}: {e}")
                continue
            boxes = panels.split_panels(chart)
            method = "auto"
            if len(boxes) < 2:
                boxes = panels.boxes_from_ratios(chart.size, cfg["fallback_panels"])
                method = "fallback"
            chart.save(dst)
            ppaths = []
            for i, p in enumerate(panels.crop_panels(chart, boxes), 1):
                pp = out / "panels" / f"{stem}_p{i}.png"
                p.save(pp)
                ppaths.append(str(pp.relative_to(BASE)))
            cyan = panels.measure_cyan(chart.crop(boxes[1].as_tuple()))
            mtime = dt.datetime.fromtimestamp(src.stat().st_mtime)
            w.writerow({
                "captured_at": dt.datetime.now().isoformat(timespec="seconds"),
                "date": mtime.strftime("%Y-%m-%d"),
                "bar": "import",
                "code": "", "name": "",
                "image": rel,
                "panels": ";".join(ppaths),
                "panel_boxes": json.dumps(panels.boxes_to_dicts(boxes)),
                "panel_method": method,
                "switched": "",
                "window_title": f"import:{src.name}",
                "p2_cyan_last": cyan.get("cyan_last", ""),
                "p2_cyan_recent_max": cyan.get("cyan_recent_max", ""),
                "p2_cyan_recent_mean": cyan.get("cyan_recent_mean", ""),
            })
            seen.add(rel)
            n_ok += 1
            crop_note = "차트 부분 잘라냄" if box else "그대로 사용"
            print(f"가져옴 {src.name} → {dst.name} ({crop_note}, 패널 {len(boxes)}개 {method})")
    print(f"\n완료: {n_ok}개 추가, {n_skip}개는 이미 있어서 건너뜀. 이제 label.bat 으로 라벨을 붙이세요.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
