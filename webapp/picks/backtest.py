"""과거 성적 확인: 지난 날짜에 조회했다면 나왔을 추천 종목이, 그 뒤 목표가와 손절가 중 어디에 먼저 닿았는지.

화면이 하루씩 나눠 요청하고 (서버 시간 제한에 걸리지 않게) 화면에서 합친다.
따라 하는 방법은 추천 매수가와 같은 3분할:
  - 다음 거래일부터 값이 1차·2차·3차에 닿을 때마다 1/3씩 삼 (시가가 이미 그 아래면 시가에)
  - 손절가에 닿으면 전부 팜 (시가가 이미 그 아래면 시가에). 같은 날 목표가에도 닿았으면 손절로 봄 (나쁜 쪽으로 계산)
  - 목표가는 처음 산 다음 날부터 인정 (산 날은 어느 쪽이 먼저였는지 일봉으로 알 수 없음)
  - horizon 거래일이 지나면 마지막 종가에 팜
  - 수익률은 사고파는 비용(COST)을 뺀 값이다
같은 기간 시장(코스피·코스닥 지수)이 얼마나 움직였는지도 붙여, 조건이 좋았는지 장이 좋았는지 구분한다.
"""
from __future__ import annotations

import datetime as dt
import logging
from concurrent.futures import ThreadPoolExecutor

import stock_db
from webapp import core
from webapp.picks import ma5, pullback

HORIZON = 10
COST = 0.23             # 사고파는 비용 %: 증권거래세 0.20 (2026년, 코스피는 농어촌특별세 포함) + 증권사 수수료 약 0.015씩 두 번
RESULTS = ("target", "stop", "end", "missed", "nofill", "broken", "skip")


def split3(buy: dict) -> list[int]:
    """3분할 매수가 (common.js buySplit3 과 같음)."""
    return [buy["buy1"], core._down((buy["buy1"] + buy["buy2"]) / 2), buy["buy2"]]


def index_closes(market: str) -> dict[str, float]:
    """코스피·코스닥 지수의 날짜별 종가 (네이버 일봉, 다른 곳에서도 종목처럼 5분 보관)."""
    return {b["time"]: b["close"] for b in core.daily(market, 200, None)[0]}


def market_ret(closes: dict[str, float], days: list[str], first: int, last: int) -> float | None:
    """days[0] = 추천한 날. 처음 산 날(first) 전날 종가부터 판 날(last) 종가까지 지수 등락률 %."""
    a, b = closes.get(days[first - 1]), closes.get(days[last])
    return round((b / a - 1) * 100, 1) if a and b else None


def simulate(buy: dict, bars: list[dict]) -> dict:
    """bars: 추천 다음 거래일부터의 일봉 (과거 → 최신). 결과(result)와 수익률 %(ret, 안 샀으면 None), 걸린 거래일 수(days).
    target 목표 도달 · stop 손절 · end 기간 끝 · missed 사기 전에 목표 도달 · nofill 매수가에 안 옴 · broken 추천 때 이미 손절선 아래."""
    if buy["state"] == "broken":
        return {"result": "broken", "ret": None, "days": 0, "fills": 0}
    stop, target = buy["stop"], buy["target"]
    wait = split3(buy)
    fills: list[float] = []
    first = 0                                    # 처음 산 거래일 (1 = 추천 다음 날)
    done = lambda result, price, k: {  # noqa: E731
        "result": result, "ret": round((price / (sum(fills) / len(fills)) - 1) * 100, 1) if fills else None,
        "days": k, "fills": len(fills), "first": first}
    for k, b in enumerate(bars, 1):
        held = bool(fills)
        if held and b["open"] <= stop:
            return done("stop", b["open"], k)
        if held and b["open"] >= target:
            return done("target", b["open"], k)
        fills += [min(b["open"], v) for v in wait if b["low"] <= v]
        wait = [v for v in wait if b["low"] > v]
        first = first or (k if fills else 0)
        if fills and b["low"] <= stop:
            return done("stop", min(stop, b["open"]), k)
        if b["high"] >= target:
            if held:
                return done("target", target, k)
            if not fills:
                return done("missed", 0, k)
    return done("end", bars[-1]["close"], len(bars)) if fills else done("nofill", 0, len(bars))


def forward_days(cfg: dict | None, day: str, horizon: int) -> list[tuple[str, dict]]:
    """day 다음 거래일부터 horizon 개의 (날짜, {시장: 시세}). 장이 안 끝난 오늘은 뺌."""
    want, d = [], dt.date.fromisoformat(day)
    for _ in range(horizon + 8):                 # 휴일 여유
        d = stock_db.next_weekday(d)
        if not core._final(d.isoformat()):
            break
        want.append(d.isoformat())
    mks = core.markets(cfg)
    with ThreadPoolExecutor(core.PREFETCH_WORKERS) as ex:
        got = list(ex.map(lambda j: core.frame(*j), [(x, mk) for x in want for mk in mks]))
    out = []
    for i, x in enumerate(want):
        frames = {mk: got[i * len(mks) + k] for k, mk in enumerate(mks)}
        if any(f is not None for f in frames.values()):
            out.append((x, frames))
    return out[:horizon]


def bars_after(code: str, market: str, close: float, fwd: list[tuple[str, dict]]) -> list[dict] | None:
    """추천 뒤 일봉. 거래정지·상장폐지나 액면분할·무상증자(기준가가 바뀜)가 끼면 None (비교할 수 없음)."""
    out, prev = [], close
    for day, frames in fwd:
        f = frames.get(market)
        if f is None or code not in f.index:
            return None
        r = f.loc[code]
        o, h, lo, c, pct = (float(r[k]) for k in ("시가", "고가", "저가", "종가", "등락률"))
        if min(o, h, lo, c) <= 0 or pct <= -100 or abs(c / (1 + pct / 100) / prev - 1) > 0.02:
            return None
        out.append(dict(time=day, open=o, high=h, low=lo, close=c))
        prev = c
    return out


def run_day(cfg: dict | None, mode: str, day: str, horizon: int, over: dict) -> dict:
    day = stock_db.norm_day(day)
    horizon = max(3, min(int(horizon or HORIZON), 20))
    if not core._final(day):
        raise ValueError("이미 끝난 거래일만 확인할 수 있습니다")
    if not stock_db.krx_login_env(cfg) or not core.ensure_krx(cfg):
        raise stock_db.SurgeError("KRX 계정이 없습니다")
    empty = {"day": day, "horizon": horizon, "items": []}
    try:
        if dt.date.fromisoformat(day).weekday() >= 5 or not core.has_prices(day, cfg):
            return {**empty, "holiday": True}
        fwd = forward_days(cfg, day, horizon)
    except Exception as e:
        raise stock_db.SurgeError(f"KRX(pykrx) 조회 실패: {e}")
    if len(fwd) < horizon:
        return {**empty, "too_recent": True}
    res = (ma5 if mode == "ma5" else pullback).search(cfg, day, over)
    items, idx = [], {}
    for mk in {x["market"] for x in res["items"] if x.get("buy")}:
        try:
            idx[mk] = index_closes(mk)
        except Exception as e:                   # 지수를 못 받아도 종목 성적은 보여 줌
            logging.warning("%s 지수를 못 받음: %s", mk, e)
    days = [day] + [d for d, _ in fwd]
    for x in res["items"]:
        if not x.get("buy"):
            continue
        bars = bars_after(x["code"], x["market"], x["close"], fwd)
        sim = simulate(x["buy"], bars) if bars else {"result": "skip", "ret": None, "days": 0, "fills": 0}
        first = sim.pop("first", 0)
        sim["mkt"] = None
        if sim["ret"] is not None:
            sim["ret"] = round(sim["ret"] - COST, 1)
            sim["mkt"] = market_ret(idx.get(x["market"], {}), days, first, sim["days"])
        items.append({"code": x["code"], "name": x["name"], "rank": x["rank"], "score": x["score"],
                      "surge_day": x.get("surge_day") or "", "since": x.get("surge_day") or x.get("start_day") or "", **sim})
    return {**empty, "items": items}
