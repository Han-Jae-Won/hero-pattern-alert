"""3단계: 패턴 판정 모델 (학습·판정 공용 모듈). numpy 만 사용, Windows 전용 기능 없음.

두 가지 모델을 함께 씁니다.
  1) 특징값 모델 : 2단계 features.py 의 숫자 5개 (하늘색 두께 전일/후일/시점, 파란 선 급락폭, 가격 상승폭)
                   → 로지스틱 회귀 (규칙 기반 기준값을 '부드럽게' 학습한 것)
  2) 모양 모델   : 기준 위치 직전 하루치 구간의 '모양' (하늘색 두께 곡선, 파란 선 높이 곡선, 가격 곡선)을
                   24칸으로 줄인 72개 숫자 → 로지스틱 회귀 + 가장 비슷한 라벨 예시 찾기
점수 = 두 모델 확률의 가중 평균 (0~1). 샘플이 적어도 동작하도록 규제를 강하게 걸고,
클릭 위치를 몇 픽셀씩 밀어 보는 방식으로 학습 데이터를 늘립니다.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
from PIL import Image

import features
from panels import Box, cyan_mask

N_PROF = 24                     # 모양 곡선을 몇 칸으로 줄일지
SHIFTS = (-4, -2, 0, 2, 4)      # 학습 때 기준 위치를 밀어 보는 폭(px)
MODEL_VERSION = 1
STD_FLOOR = 0.02                # 값이 0~1 범위라 0.02 미만 차이는 잡음으로 봄


# ------------------------------------------------------------------ 이미지 → 숫자
def day_px(boxes: list[Box]) -> int:
    w = boxes[1].right - boxes[1].left
    return max(10, int(w * features.BARS_PER_DAY / features.VISIBLE_BARS))


def bar_px(boxes: list[Box]) -> float:
    return (boxes[1].right - boxes[1].left) / features.VISIBLE_BARS


def _interp(v: np.ndarray, fill: float = 0.0) -> np.ndarray:
    v = v.astype(float)
    ok = ~np.isnan(v)
    if not ok.any():
        return np.full_like(v, fill)
    idx = np.arange(len(v))
    return np.interp(idx, idx[ok], v[ok])


def _resample(v: np.ndarray, n: int = N_PROF) -> np.ndarray:
    """길이가 제각각인 곡선을 n칸 평균으로 줄인다."""
    if len(v) == 0:
        return np.zeros(n)
    edges = np.linspace(0, len(v), n + 1)
    out = np.empty(n)
    for i in range(n):
        a, b = int(edges[i]), max(int(edges[i + 1]), int(edges[i]) + 1)
        out[i] = v[a:min(b, len(v))].mean() if a < len(v) else v[-1]
    return out


class Chart:
    """한 장의 차트 이미지 + 패널 박스. 마스크를 한 번만 계산해 여러 위치를 빠르게 잰다."""

    def __init__(self, img: Image.Image, boxes: list[Box]):
        if len(boxes) < 2:
            raise ValueError("패널을 2개 이상 찾지 못했습니다")
        self.img = img.convert("RGB")
        self.boxes = boxes
        b1, b2 = boxes[0], boxes[1]
        p1 = np.asarray(self.img.crop(b1.as_tuple())).astype(np.int16)
        p2 = np.asarray(self.img.crop(b2.as_tuple())).astype(np.int16)
        self.h1, self.h2 = p1.shape[0], p2.shape[0]
        cm2 = cyan_mask(p2)
        self.thick = cm2.sum(axis=0) / max(self.h2, 1)
        # 하늘색 '범위' 두께: 하늘색 맨 윗점 ~ 패널 바닥 (가운데를 지나가는 파란 선·세로선에 덜 흔들림)
        self.ext = np.where(cm2.any(axis=0), (self.h2 - np.argmax(cm2, axis=0)) / max(self.h2, 1), np.nan)
        self.blue_y = features.line_y(features.blue_mask(p2)) / self.h2
        cm = features.candle_mask(p1)
        self.c_top = features.line_y(cm, "top") / self.h1
        self.c_bot = features.line_y(cm, "bottom") / self.h1
        self.off1 = b2.left - b1.left       # 2번 패널 x → 1번 패널 x
        self.day_px = day_px(boxes)
        self.latest_x = features.latest_bar_x(self.img, boxes)  # 전체 이미지 기준
        self._feat_cache: dict[int, dict] = {}

    # 2단계와 똑같은 특징값
    def feats(self, x: int | None) -> dict:
        key = -1 if x is None else int(x)
        if key not in self._feat_cache:
            self._feat_cache[key] = features.compute(self.img, self.boxes, x)
        return self._feat_cache[key]

    def profile(self, x: int) -> np.ndarray:
        """기준 위치 x(전체 이미지 픽셀) 직전 하루치 구간의 모양 → 72개 숫자."""
        xp = int(x) - self.boxes[1].left
        xp = max(1, min(xp, len(self.thick) - 1))
        lo = max(0, xp - self.day_px)
        cyan = _resample(self.thick[lo:xp + 1])
        by = _interp(self.blue_y[lo:xp + 1], fill=0.5)
        blue = _resample(by - by.min())                  # 0 = 구간 최고점, 클수록 아래로 떨어짐
        x1 = xp + self.off1
        lo1 = max(0, x1 - self.day_px)
        top = _interp(self.c_top[lo1:x1 + 1], fill=0.5)
        bot = _interp(self.c_bot[lo1:x1 + 1], fill=0.5)
        price = _resample(bot.max() - top)               # 0 = 구간 최저, 클수록 가격 높음
        return np.concatenate([cyan, blue, price])

    def price_rise_since(self, x: int) -> float:
        """기준 위치 x 이후 지금(최신 봉)까지 가격이 얼마나 올랐나 (패널 높이 대비)."""
        a = int(x) - self.boxes[1].left + self.off1
        b = int(self.latest_x) - self.boxes[0].left
        if b <= a:
            return 0.0
        bot = self.c_bot[max(0, a - 3):a + 1]
        top = self.c_top[a:b + 1]
        if np.all(np.isnan(bot)) or np.all(np.isnan(top)):
            return float("nan")
        return float(np.nanmax(bot) - np.nanmin(top))


    def rise_pct_within(self, x: int, n_bars: int, axis: tuple[float, float]) -> float:
        """기준 위치 x 부터 n_bars 봉 안에 가격이 몇 % 올랐나 (가격축 식 axis: 가격 = a*y + b).
        기준 가격 = x 직전 몇 px 봉 윗부분 가격, 비교 = 그 뒤 n_bars 봉 안의 가장 높은 가격."""
        a_, b_ = axis
        top0 = self.boxes[0].top
        a = int(x) - self.boxes[0].left
        b = min(int(self.latest_x) - self.boxes[0].left, a + int(round(n_bars * bar_px(self.boxes))))
        if b <= a:
            return 0.0
        # 기준 가격은 봉 '윗부분'으로 잡는다 (아래쪽 '최고 27,350 (10:00)' 같은 글자가 봉으로 잡혀
        # 기준이 너무 낮아지는 것을 막음 → 상승률을 약간 작게 재는 쪽)
        base = self.c_top[max(0, a - 3):a + 1]
        bp = max(2, int(round(bar_px(self.boxes))))
        if np.all(np.isnan(base)):      # 작은 봉이 안 잡힌 경우: 조금 앞, 그래도 없으면 바로 뒤 첫 봉
            base = self.c_top[max(0, a - 3 * bp):a + 1]
        if np.all(np.isnan(base)):
            nxt = self.c_top[a:a + bp + 1]
            base = nxt[~np.isnan(nxt)][:2] if not np.all(np.isnan(nxt)) else nxt
        top = self.c_top[a:b + 1]
        if np.all(np.isnan(base)) or np.all(np.isnan(top)):
            return float("nan")
        # 차트 아래 '최고 22,150 (11:30)' 글자가 봉으로 잡혀 기준이 크게 낮아지는 것을 막음:
        # 가장 높은 봉보다 패널 높이 10% 넘게 아래인 값은 버리고 중간값
        base = np.asarray(base, dtype=float)
        base = base[~np.isnan(base)]
        base = base[base <= base.min() + 0.10]
        p0 = a_ * (top0 + np.median(base) * self.h1) + b_
        p1 = a_ * (top0 + np.nanmin(top) * self.h1) + b_
        if p0 <= 0:
            return float("nan")
        return float((p1 / p0 - 1) * 100)


    def cyan_today(self, x: int, n_bars: int | None = None) -> float:
        """당일 하늘색 두께: 패턴 봉 x 부터 지금(최신 봉)까지 2번 패널 하늘색 범위 두께 평균 (패널 높이 대비).
        n_bars 를 주면 그 봉 수까지만. 하루치를 넘지 않음."""
        a = int(x) - self.boxes[1].left
        end = int(self.latest_x) - self.boxes[1].left
        span = self.day_px if n_bars is None else max(1, int(round(n_bars * bar_px(self.boxes))))
        b = min(end, a + span)
        seg = self.ext[max(0, a):max(a, b) + 1]
        if len(seg) == 0 or np.all(np.isnan(seg)):
            return float("nan")
        return float(np.nanmean(seg))

    def drop_points(self, lo_x: int, hi_x: int, min_jump: float = 0.15) -> list[int]:
        """lo_x~hi_x(전체 이미지 x) 안에서 2번 패널 파란 선이 4px 안에 min_jump(패널 높이 대비) 넘게
        떨어진 곳들의 x. 급락 하나당 가장 가파른 지점 하나."""
        by = _interp(self.blue_y, fill=np.nan) if not np.all(np.isnan(self.blue_y)) else self.blue_y
        L = self.boxes[1].left
        a, b = max(1, int(lo_x) - L), min(len(by) - 4, int(hi_x) - L)
        if b <= a:
            return []
        j = by[a + 3:b + 3] - by[a - 1:b - 1]          # 아래로 갈수록 y 증가
        out, i = [], 0
        while i < len(j):
            if j[i] >= min_jump:
                k = i
                while k + 1 < len(j) and j[k + 1] >= min_jump * 0.5:
                    k += 1
                best = i + int(np.argmax(j[i:k + 1]))
                out.append(a + best + 2 + L)
                i = k + 1
            else:
                i += 1
        return out

    def blue_bottom_within(self, x: int, n_bars: int) -> float:
        """기준 위치 x 부터 n_bars 봉 안에 2번 패널 파란 선이 가장 낮게 내려간 위치 (0=위, 1=바닥)."""
        a = int(x) - self.boxes[1].left
        b = min(int(self.latest_x) - self.boxes[0].left - self.off1,
                a + int(round(n_bars * bar_px(self.boxes))))
        seg = self.blue_y[max(0, a - 2):max(a, b) + 1]
        if len(seg) == 0 or np.all(np.isnan(seg)):
            return float("nan")
        return float(np.nanmax(seg))


def feat_vector(f: dict) -> np.ndarray:
    return np.array([float(f[k]) if f.get(k, "") not in ("", None) else np.nan
                     for k in features.FEATURE_NAMES])


# ------------------------------------------------------------------ 로지스틱 회귀 (numpy)
def _sigmoid(z):
    return 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))


class LogReg:
    def __init__(self, l2: float = 1.0):
        self.l2 = l2
        self.mean = self.std = self.w = None
        self.b = 0.0

    def fit(self, X, y, sw=None, iters=3000, lr=0.1):
        X = np.asarray(X, float)
        y = np.asarray(y, float)
        sw = np.ones(len(y)) if sw is None else np.asarray(sw, float)
        self.mean = np.nanmean(X, axis=0)
        self.mean = np.where(np.isnan(self.mean), 0, self.mean)
        Xf = np.where(np.isnan(X), self.mean, X)
        self.std = Xf.std(axis=0)
        self.std = np.maximum(self.std, STD_FLOOR)  # 거의 안 변하는 값이 과하게 커지지 않게
        Z = np.clip((Xf - self.mean) / self.std, -5, 5)
        # 패턴/아님 개수가 달라도 균형 있게
        pos, neg = sw[y == 1].sum(), sw[y == 0].sum()
        cw = np.where(y == 1, 0.5 / max(pos, 1e-9), 0.5 / max(neg, 1e-9)) * sw
        w = np.zeros(Z.shape[1])
        b = 0.0
        for _ in range(iters):
            p = _sigmoid(Z @ w + b)
            g = cw * (p - y)
            w -= lr * (Z.T @ g + self.l2 * w / len(y))
            b -= lr * g.sum()
        self.w, self.b = w, float(b)
        return self

    def z(self, X):
        X = np.atleast_2d(np.asarray(X, float))
        X = np.where(np.isnan(X), self.mean, X)
        return np.clip((X - self.mean) / self.std, -5, 5)

    def predict(self, X):
        return _sigmoid(self.z(X) @ self.w + self.b)

    def to_dict(self):
        return {"l2": self.l2, "mean": self.mean.tolist(), "std": self.std.tolist(),
                "w": self.w.tolist(), "b": self.b}

    @classmethod
    def from_dict(cls, d):
        m = cls(d["l2"])
        m.mean, m.std, m.w, m.b = (np.array(d["mean"]), np.array(d["std"]),
                                   np.array(d["w"]), float(d["b"]))
        return m


# ------------------------------------------------------------------ 합친 모델
class PatternModel:
    def __init__(self, feat: LogReg, prof: LogReg, weight_feat: float = 0.5,
                 threshold: float = 0.5, threshold_no_miss: float | None = None,
                 price_gate: float = 0.3, examples: list | None = None, meta: dict | None = None):
        self.feat, self.prof = feat, prof
        self.weight_feat = weight_feat
        self.threshold = threshold
        self.threshold_no_miss = threshold_no_miss
        self.price_gate = price_gate
        self.examples = examples or []   # [{"image", "label", "name", "prof": [...]}]
        self.meta = meta or {}

    def score_parts(self, fv: np.ndarray, pv: np.ndarray) -> tuple[float, float, float]:
        pf = float(self.feat.predict(fv)[0])
        pp = float(self.prof.predict(pv)[0])
        return self.weight_feat * pf + (1 - self.weight_feat) * pp, pf, pp

    def nearest(self, pv: np.ndarray, k: int = 1) -> list[dict]:
        """모양이 가장 비슷한 라벨 예시 (표준화한 72개 숫자의 거리)."""
        if not self.examples:
            return []
        z = self.prof.z(pv)[0]
        out = []
        for e in self.examples:
            d = float(np.sqrt(np.mean((self.prof.z(np.array(e["prof"]))[0] - z) ** 2)))
            out.append({**{k2: e[k2] for k2 in ("image", "label", "name")}, "dist": round(d, 3)})
        return sorted(out, key=lambda r: r["dist"])[:k]

    def save(self, path: Path):
        d = {"version": MODEL_VERSION, "meta": self.meta, "weight_feat": self.weight_feat,
             "threshold": self.threshold, "threshold_no_miss": self.threshold_no_miss,
             "price_gate": self.price_gate, "feature_names": features.FEATURE_NAMES,
             "n_prof": N_PROF, "visible_bars": features.VISIBLE_BARS,
             "feat": self.feat.to_dict(), "prof": self.prof.to_dict(), "examples": self.examples}
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(path)

    @classmethod
    def load(cls, path: Path) -> "PatternModel":
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        if d.get("feature_names") != features.FEATURE_NAMES:
            raise ValueError("features.py 의 특징 목록이 바뀌었습니다. train.bat 으로 다시 학습하세요.")
        return cls(LogReg.from_dict(d["feat"]), LogReg.from_dict(d["prof"]), d["weight_feat"],
                   d["threshold"], d.get("threshold_no_miss"), d["price_gate"],
                   d.get("examples"), d.get("meta"))


def nan_safe(v):
    return "" if v is None or (isinstance(v, float) and math.isnan(v)) else round(float(v), 3)
