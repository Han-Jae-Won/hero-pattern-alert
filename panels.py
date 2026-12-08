"""차트 이미지에서 패널(1번 가격, 2번, 3번 ...) 영역을 자동으로 찾아 잘라내는 모듈.

영웅문 [0600] 키움종합차트는 패널 사이에 얇은 회색 가로 구분선이 있고,
오른쪽 가격축 앞에 회색 세로 구분선이 있다. 이 선들을 찾아 패널을 나눈다.
Windows 전용 기능이 없어서 어디서든 테스트할 수 있다.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict

import numpy as np
from PIL import Image, ImageDraw


@dataclass
class Box:
    left: int
    top: int
    right: int
    bottom: int

    def as_tuple(self):
        return (self.left, self.top, self.right, self.bottom)


def _gray_mask(arr: np.ndarray, max_brightness: int = 205, tol: int = 18) -> np.ndarray:
    """무채색(회색)이면서 어두운 픽셀 = 구분선 후보."""
    r, g, b = arr[..., 0], arr[..., 1], arr[..., 2]
    return (np.abs(r - g) < tol) & (np.abs(g - b) < tol) & (arr.mean(-1) < max_brightness)


def _group(indices, gap=2):
    """연속된 인덱스를 묶어 (시작, 끝) 목록으로."""
    groups = []
    for i in indices:
        if groups and i - groups[-1][1] <= gap:
            groups[-1][1] = i
        else:
            groups.append([i, i])
    return [tuple(g) for g in groups]


def find_plot_right(arr: np.ndarray, min_ratio: float = 0.9) -> int:
    """오른쪽 가격축 앞 세로 구분선의 x. 못 찾으면 이미지 폭의 92%."""
    h, w, _ = arr.shape
    body = arr[int(h * 0.15): int(h * 0.9)]
    ratio = _gray_mask(body).mean(axis=0)
    # 오른쪽 30% 안에서, 가장자리 테두리(맨 끝 10px)는 제외
    cands = [x for x in range(int(w * 0.7), w - 10) if ratio[x] >= min_ratio]
    return cands[-1] if cands else int(w * 0.92)


def find_separators(arr: np.ndarray, right: int, min_ratio: float = 0.5,
                    max_thickness: int = 4) -> list[tuple[int, int]]:
    """패널 사이 가로 구분선의 y 범위 목록."""
    left = 8
    band = arr[:, left:right]
    ratio = _gray_mask(band).mean(axis=1)
    rows = [y for y, v in enumerate(ratio) if v >= min_ratio]
    seps = []
    for y0, y1 in _group(rows, gap=1):
        # 구분선은 얇아야 한다 (회색 채움 영역 같은 두꺼운 덩어리는 제외)
        if y1 - y0 + 1 <= max_thickness:
            seps.append((y0, y1))
    return seps


def find_separators_edge(arr: np.ndarray, right: int, min_ratio: float = 0.85,
                         min_diff: int = 20) -> list[tuple[int, int]]:
    """흐릿한(축소·JPEG) 스크린샷용: 가로 전체에 걸친 밝기 경계 줄을 구분선으로 본다.
    회색 구분선이 다른 색과 섞여 회색으로 안 보일 때만 쓰는 예비 방법."""
    br = arr[:, 8:right].mean(-1)
    ratio = np.zeros(len(br))
    ratio[1:-1] = (np.abs(br[2:] - br[:-2]) >= min_diff).mean(axis=1)
    rows = [y for y, v in enumerate(ratio) if v >= min_ratio]
    return [g for g in _group(rows, gap=3) if g[1] - g[0] + 1 <= 8]


def split_panels(img: Image.Image, top_skip_ratio: float = 0.08,
                 min_panel_h: int = 60) -> list[Box]:
    """차트 창 캡처 이미지를 받아 패널 박스 목록(위에서 아래로)을 돌려준다.
    회색 구분선 방식이 우선이고, 패널 3개를 다 못 찾으면 밝기 경계 방식으로 더 많이 찾을 때만 그것을 쓴다."""
    boxes = _split_with(img, find_separators, top_skip_ratio, min_panel_h)
    if len(boxes) < 3:
        alt = _split_with(img, find_separators_edge, top_skip_ratio, min_panel_h)
        if len(alt) > len(boxes):
            boxes = alt
    return merge_to(boxes, PANEL_COUNT)


PANEL_COUNT = 3   # 영웅문 차트 패널 수 (가격 / 2번 / 3번)


def merge_to(boxes: list[Box], n: int) -> list[Box]:
    """패널 안의 진한 가로줄을 구분선으로 잘못 봐서 패널이 n개보다 많으면, 가장 낮은 칸을 위 칸(맨 위면 아래 칸)에 합친다."""
    boxes = list(boxes)
    while len(boxes) > n:
        i = min(range(len(boxes)), key=lambda k: boxes[k].bottom - boxes[k].top)
        j = i - 1 if i > 0 else i + 1
        a, b = sorted((i, j))
        boxes[a] = Box(boxes[a].left, boxes[a].top, boxes[a].right, boxes[b].bottom)
        del boxes[b]
    return boxes


def _split_with(img: Image.Image, finder, top_skip_ratio: float = 0.08,
                min_panel_h: int = 60) -> list[Box]:
    """차트 창 캡처 이미지를 받아 패널 박스 목록(위에서 아래로)을 돌려준다.

    top_skip_ratio: 창 맨 위 제목줄/툴바 영역(대략 높이의 8%)은 패널 탐색에서 제외.
    """
    arr = np.asarray(img.convert("RGB")).astype(np.int16)
    h, w, _ = arr.shape
    right = find_plot_right(arr)
    seps = finder(arr, right)
    top_limit = int(h * top_skip_ratio)
    # 창 높이가 작으면(멀티 모니터 작은 화면) 툴바 밑 구분선이 8% 안에 들어갈 수 있어 따로 기억해 둔다
    tool_seps = [s for s in seps if 40 <= s[0] <= top_limit]
    seps = [s for s in seps if s[0] > top_limit]
    if not seps:
        return []

    # 첫 패널의 위쪽 경계: 툴바 아래 첫 번째 구분선 (툴바/시세줄 밑 선)
    # 마지막 구분선 아래는 날짜축이므로 패널이 아니다.
    edges = [s for s in seps]
    # 차트 창 제목·툴바 없이 패널만 잘라 찍은 그림: 맨 위 구분선이 없으므로 이미지 맨 위를 경계로 본다
    if edges[0][0] > h * 0.25:
        edges.insert(0, tool_seps[-1] if tool_seps else (-1, 0))
    boxes = []
    for (a0, a1), (b0, b1) in zip(edges, edges[1:]):
        top, bottom = a1 + 1, b0
        if bottom - top >= min_panel_h:
            boxes.append(Box(8, top, right, bottom))
    return boxes


def crop_panels(img: Image.Image, boxes: list[Box]) -> list[Image.Image]:
    return [img.crop(b.as_tuple()) for b in boxes]


def draw_debug(img: Image.Image, boxes: list[Box]) -> Image.Image:
    """찾은 패널 경계를 색칠해서 보여주는 확인용 이미지."""
    out = img.convert("RGB").copy()
    d = ImageDraw.Draw(out)
    colors = ["#ff00ff", "#00aa00", "#ff8800", "#0000ff", "#aa0000"]
    for i, b in enumerate(boxes):
        c = colors[i % len(colors)]
        d.rectangle(b.as_tuple(), outline=c, width=3)
        d.text((b.left + 6, b.top + 4), f"panel {i + 1}", fill=c)
    return out


def boxes_to_dicts(boxes):
    return [asdict(b) for b in boxes]


def boxes_from_ratios(img_size, ratios) -> list[Box]:
    """자동 탐지가 실패할 때 config의 비율값으로 패널을 정한다.
    ratios: [[top, bottom], ...] (창 높이 대비 0~1), 가로는 left_ratio~right_ratio."""
    w, h = img_size
    out = []
    for item in ratios["panels"]:
        t, b = item
        out.append(Box(int(w * ratios.get("left", 0.0)), int(h * t),
                       int(w * ratios.get("right", 0.93)), int(h * b)))
    return out


# ---------------------------------------------------------------- 2번 패널 하늘색 영역 두께
def cyan_mask(arr: np.ndarray) -> np.ndarray:
    """하늘색(예: RGB 6,197,253) 픽셀. 파란 선(0,0,255 계열)과 배경 하늘색 줄무늬는 제외."""
    r, g, b = arr[..., 0], arr[..., 1], arr[..., 2]
    return (r < 90) & (g > 150) & (b > 200)


def measure_cyan(panel: Image.Image, recent_cols: int = 40) -> dict:
    """2번 패널의 하늘색 영역 두께를 열(x)마다 재서 요약.

    thickness = 그 열에서 하늘색 픽셀 수 / 패널 높이 (0~1).
    last  : 가장 오른쪽(최신 봉) 열의 두께
    recent_max / recent_mean : 최신 recent_cols 열의 최대·평균
    """
    arr = np.asarray(panel.convert("RGB")).astype(np.int16)
    h = arr.shape[0]
    col = cyan_mask(arr).sum(axis=0) / max(h, 1)
    xs = np.nonzero(col > 0.02)[0]
    if len(xs) == 0:
        return {"cyan_last": 0.0, "cyan_recent_max": 0.0, "cyan_recent_mean": 0.0,
                "cyan_last_x": -1}
    last_x = int(xs[-1])
    lo = max(0, last_x - recent_cols + 1)
    seg = col[lo:last_x + 1]
    return {"cyan_last": round(float(col[last_x]), 3),
            "cyan_recent_max": round(float(seg.max()), 3),
            "cyan_recent_mean": round(float(seg.mean()), 3),
            "cyan_last_x": last_x}


if __name__ == "__main__":
    # 사용법: python panels.py 캡처.png  → 캡처_panels.png 확인 이미지 생성
    import sys
    from pathlib import Path

    p = Path(sys.argv[1])
    im = Image.open(p)
    bx = split_panels(im)
    for i, b in enumerate(bx, 1):
        print(f"panel {i}: {b}")
    if len(bx) >= 2:
        print("panel 2 cyan:", measure_cyan(im.crop(bx[1].as_tuple())))
    draw_debug(im, bx).save(p.with_name(p.stem + "_panels.png"))
