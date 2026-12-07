"""휴대폰/PC 스크린샷에서 영웅문 차트 창 부분만 찾아 잘라내는 모듈."""
from __future__ import annotations

import numpy as np
from PIL import Image


def _runs(mask, gap=3):
    runs, start, last = [], None, None
    for i, v in enumerate(mask):
        if v:
            if start is None:
                start = i
            elif i - last > gap:
                runs.append((start, last))
                start = i
            last = i
    if start is not None:
        runs.append((start, last))
    return runs


def find_chart_region(img: Image.Image, min_h: int = 200):
    """흰 배경 위에 놓인 차트 창(가장 큰 '빽빽한' 사각형)을 찾는다. 못 찾으면 None."""
    a = np.asarray(img.convert("RGB")).astype(np.int16)
    h, w, _ = a.shape
    nonwhite = a.min(-1) < 235
    rows = nonwhite.mean(1) > 0.5
    best = None
    # 차트 안에 거의 흰 줄이 몇십 줄 끼어 있어도 한 덩어리로 본다 (휴대폰 화면의 위아래 흰 여백은 훨씬 큼)
    for y0, y1 in _runs(rows, gap=40):
        # 단색 막대(휴대폰 하단 버튼줄 등)는 제외: 행 안의 밝기 편차가 거의 없음
        band = a[y0:y1 + 1].mean(-1)
        if y1 - y0 + 1 < min_h or band.std(1).mean() < 8:
            continue
        if best is None or (y1 - y0) > (best[1] - best[0]):
            best = (y0, y1)
    if best is None:
        return None
    y0, y1 = best
    # 가격축처럼 흰 바탕에 글자만 있는 열도 포함되도록 기준을 낮게 잡는다
    cols = nonwhite[y0:y1 + 1].mean(0) > 0.03
    cr = [r for r in _runs(cols, gap=15) if r[1] - r[0] > w * 0.3]
    if not cr:
        return None
    x0, x1 = max(cr, key=lambda r: r[1] - r[0])
    return (int(x0), int(y0), int(x1) + 1, int(y1) + 1)


def crop_chart(img: Image.Image) -> tuple[Image.Image, tuple | None]:
    """차트 창 부분을 잘라 돌려준다. 이미 창만 찍힌 이미지면 그대로."""
    box = find_chart_region(img)
    if box is None:
        return img.convert("RGB"), None
    x0, y0, x1, y1 = box
    W, H = img.size
    if x0 <= 2 and y0 <= 2 and x1 >= W - 2 and y1 >= H - 2:
        return img.convert("RGB"), None
    return img.convert("RGB").crop(box), box
