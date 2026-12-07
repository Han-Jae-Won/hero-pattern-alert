"""패턴 판정에 쓰는 특징값 계산 (Windows 전용 기능 없음, 어디서든 테스트 가능).

기준 위치 x (차트 전체 이미지의 가로 픽셀) 에서:
  p2_cyan      : 2번 패널 하늘색 영역 두께 (패널 높이 대비 0~1). 클수록 두껍다.
  p2_blue_drop : 2번 패널 파란 선이 최근 구간 최고점보다 얼마나 내려왔나 (0~1). 클수록 급락.
  p1_price_rise: 1번 패널 가격(봉)이 최근 구간 최저점보다 얼마나 올라왔나 (0~1). 클수록 급등.
  p2_cyan_prev : 기준 위치 직전 하루치(전일) 구간의 하늘색 평균 두께.
  p2_cyan_lead : 후일 구간 하늘색 평균 두께. 2번 패널 지표는 마지막 봉보다 오른쪽(앞)으로
                 더 그려지므로, 마지막 봉 오른쪽 ~ 하늘색 끝까지의 평균 두께를 잰다.
  (사용자 기준: "전일·후일 두꺼움" → p2_cyan_prev, p2_cyan_lead 가 둘 다 커야 패턴)
x 를 주지 않으면 1번 패널의 마지막 봉(최신 봉) 위치 기준.
"""
from __future__ import annotations

import numpy as np
from PIL import Image

from panels import Box, cyan_mask

BARS_PER_DAY = 39   # 10분봉 09:00~15:30
VISIBLE_BARS = 186  # 차트에 보이는 봉 개수 (영웅문 '186/900'의 앞 숫자)
WINDOW_PX = 60      # '최근 구간' 폭(픽셀). 샘플 기준 10분봉 약 11개(≈ 1시간 50분)
AVG_COLS = 3        # 기준 위치 주변 몇 열을 평균낼지


def _arr(img: Image.Image) -> np.ndarray:
    return np.asarray(img.convert("RGB")).astype(np.int16)


def blue_mask(a: np.ndarray) -> np.ndarray:
    """2번 패널의 진한 파란 선 (예: RGB 20,20,230). 하늘색 영역은 G가 커서 제외됨."""
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    return (b > 150) & (g < 110) & (r < 110)


def candle_mask(a: np.ndarray) -> np.ndarray:
    """1번 패널의 봉 (빨강 양봉 / 파랑 음봉)."""
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    red = (r > 160) & (g < 90) & (b < 70)
    blue = (b > 130) & (r < 80) & (g < 135) & (b - r > 80)
    return red | blue


def line_y(mask: np.ndarray, how: str = "median") -> np.ndarray:
    """열마다 마스크 픽셀의 y 위치 (없으면 nan)."""
    h, w = mask.shape
    out = np.full(w, np.nan)
    for x in range(w):
        ys = np.nonzero(mask[:, x])[0]
        if len(ys):
            out[x] = {"median": np.median, "top": np.min, "bottom": np.max}[how](ys)
    return out


def last_cyan_x(p2: np.ndarray) -> int:
    """2번 패널에서 하늘색이 있는 가장 오른쪽 열 (패널 기준)."""
    col = cyan_mask(p2).mean(axis=0)
    xs = np.nonzero(col > 0.02)[0]
    return int(xs[-1]) if len(xs) else p2.shape[1] - 1


def last_candle_x(p1: np.ndarray) -> int | None:
    """1번 패널에서 봉이 있는 가장 오른쪽 열 (패널 기준). 오른쪽 끝 가격표시 영역은 제외."""
    m = candle_mask(p1)
    w = m.shape[1]
    col = m[:, : int(w * 0.98)].sum(axis=0)
    xs = np.nonzero(col >= 2)[0]
    return int(xs[-1]) if len(xs) else None


def latest_bar_x(img: Image.Image, boxes: list[Box]) -> int:
    """최신 봉의 x (전체 이미지 기준)."""
    p1 = _arr(img.crop(boxes[0].as_tuple()))
    x = last_candle_x(p1)
    if x is not None:
        return x + boxes[0].left
    p2 = _arr(img.crop(boxes[1].as_tuple()))
    return last_cyan_x(p2) + boxes[1].left


def compute(img: Image.Image, boxes: list[Box], x: int | None = None,
            window_px: int = WINDOW_PX) -> dict:
    """차트 전체 이미지 + 패널 박스로 특징값 계산. x 는 전체 이미지 기준 픽셀."""
    if len(boxes) < 2:
        return {}
    b1, b2 = boxes[0], boxes[1]
    p1 = _arr(img.crop(b1.as_tuple()))
    p2 = _arr(img.crop(b2.as_tuple()))
    h1, h2 = p1.shape[0], p2.shape[0]

    if x is None:
        x = latest_bar_x(img, boxes)
    xp = int(x) - b2.left
    xp = max(0, min(xp, p2.shape[1] - 1))
    lo = max(0, xp - window_px)
    a0, a1 = max(0, xp - AVG_COLS + 1), xp + 1

    # 1) 하늘색 두께
    thick = cyan_mask(p2).sum(axis=0) / max(h2, 1)
    cyan = float(thick[a0:a1].mean())
    day_px = max(10, int(p2.shape[1] * BARS_PER_DAY / VISIBLE_BARS))
    pv = thick[max(0, xp - day_px): max(1, xp - 2)]
    cyan_prev = float(pv.mean()) if len(pv) else float("nan")
    lx = last_cyan_x(p2)
    lb = latest_bar_x(img, boxes) - b2.left  # 마지막 봉 (후일 구간 시작)
    fw = thick[min(lb + 1, lx): lx + 1] if lx > lb else thick[max(0, lx - AVG_COLS + 1): lx + 1]
    cyan_lead = float(fw.mean())

    # 2) 파란 선 급락: 지금 y - 최근 구간 최고점 y (아래로 갈수록 y 증가)
    by = line_y(blue_mask(p2)[:, lo:a1])
    if np.all(np.isnan(by)):
        drop = float("nan")
    else:
        now = np.nanmean(by[-AVG_COLS:]) if not np.all(np.isnan(by[-AVG_COLS:])) else np.nan
        drop = float((now - np.nanmin(by)) / h2) if not np.isnan(now) else float("nan")

    # 3) 가격 상승: 최근 구간 최저점(봉 아래끝) - 지금 봉 윗끝
    x1 = xp + b2.left - b1.left
    lo1 = max(0, x1 - window_px)
    cm = candle_mask(p1)[:, lo1:x1 + 1]
    top = line_y(cm, "top")
    bot = line_y(cm, "bottom")
    if np.all(np.isnan(top)):
        rise = float("nan")
    else:
        recent_top = top[-AVG_COLS * 2:]
        now_top = np.nanmin(recent_top) if not np.all(np.isnan(recent_top)) else np.nan
        rise = float((np.nanmax(bot) - now_top) / h1) if not np.isnan(now_top) else float("nan")

    r = lambda v: round(v, 3) if v == v else ""
    return {"x_used": int(xp + b2.left), "p2_cyan": r(cyan),
            "p2_blue_drop": r(drop), "p1_price_rise": r(rise),
            "p2_cyan_prev": r(cyan_prev), "p2_cyan_lead": r(cyan_lead)}


FEATURE_NAMES = ["p2_cyan", "p2_blue_drop", "p1_price_rise", "p2_cyan_prev", "p2_cyan_lead"]
# 패턴일 때 값이 커야 하는 특징(+1) / 작아야 하는 특징(-1)
FEATURE_SIGN = {"p2_cyan": +1, "p2_blue_drop": +1, "p1_price_rise": -1, "p2_cyan_prev": +1,
                "p2_cyan_lead": +1}
FEATURE_KO = {"p2_cyan": "2번 하늘색 두께(기준 위치)", "p2_blue_drop": "2번 파란 선 급락폭",
              "p1_price_rise": "1번 가격 상승폭", "p2_cyan_prev": "2번 하늘색 두께(전일)",
              "p2_cyan_lead": "2번 하늘색 두께(후일)"}
