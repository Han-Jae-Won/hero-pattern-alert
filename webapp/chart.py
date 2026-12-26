"""보여주기: 차트 화면에 줄 자료 (캔들·거래량·OBV·이동평균 + 눌림 구간이나 5일선 지지 정보)."""
from __future__ import annotations

from stock_db import norm_code, pb_cfg
from webapp import core
from webapp.fields import is_code
from webapp.picks import ma5, pullback


def ma(bars: list[dict], n: int) -> list[dict]:
    out, s = [], 0.0
    for k, b in enumerate(bars):
        s += b["close"]
        if k >= n:
            s -= bars[k - n]["close"]
        if k >= n - 1:
            out.append({"time": b["time"], "value": round(s / n, 2)})
    return out


def build(code: str, cfg: dict | None, count: int = 120, surge_day: str | None = None,
          over: dict | None = None, name: str | None = None, fresh: bool = False, mode: str = "pb") -> dict:
    """mode="ma5" 면 눌림 구간 대신 5일선 지지 정보(support)와 OBV 신호선을 준다."""
    code = norm_code(code)
    if not is_code(code):
        raise ValueError(f"종목코드가 이상합니다: {code}")
    count = max(30, min(int(count or 120), 500))
    p = pb_cfg(cfg)
    p.update({k: v for k, v in (over or {}).items() if k in pullback.PARAM_KEYS and v is not None})
    bars, src = core.daily(code, count, cfg, fresh=fresh)
    ob = core.obv(bars)
    provisional = core.is_provisional(bars[-1]["time"])
    if mode == "ma5":
        extra = {"pullback": None, **ma5.chart_extra(bars, provisional)}
    else:
        extra = {"pullback": pullback.zone(bars, p, surge_day, provisional)}
    extra["provisional"] = provisional
    return {"code": code, "name": name or core.stock_name(code, cfg), "source": src,
            "candles": [{k: b[k] for k in ("time", "open", "high", "low", "close")} for b in bars],
            "volume": [{"time": b["time"], "value": b["volume"],
                        "up": k > 0 and b["close"] >= bars[k - 1]["close"]} for k, b in enumerate(bars)],
            "obv": [{"time": b["time"], "value": ob[k]} for k, b in enumerate(bars)],
            "ma5": ma(bars, 5), "ma20": ma(bars, 20), "ma60": ma(bars, 60), **extra}
