"""종목 하나를 직접 입력해 눌림목인지, 5일선 지지인지 확인.

조회(전 종목)와 같은 조건을 한 종목에 하나씩 대 보고, 어느 조건이 맞고 어느 조건이 안 맞는지 알려 준다.
눌림목 조건은 stock_db.find_pullback, 5일선 지지 조건은 ma5.matches 와 같아야 한다 (tests/test_check.py 가 비교).
"""
from __future__ import annotations

import json
import logging
import re
import time
from urllib.parse import quote

import stock_db
from stock_db import norm_code, pb_cfg
from webapp import core, market
from webapp.fields import typed_code, won
from webapp.picks import ma5
from webapp.picks import pullback as pb_pick

BARS = 250               # 차트 화면과 같은 개수 (받아 둔 일봉을 같이 씀)
MAX_CANDIDATES = 10
_LISTED: dict = {}       # KRX 상장 종목 목록 (하루 한 번)


# ------------------------------------------------------------------ 종목 찾기
def _naver_find(q: str) -> list[dict]:
    """네이버 증권 자동완성 (이름 일부로 찾기). 국내 주식만."""
    raw = json.loads(stock_db._get(f"https://ac.stock.naver.com/ac?q={quote(q)}&target=stock", timeout=5))
    return [{"code": str(x["code"]), "name": str(x.get("name") or ""), "market": str(x.get("typeCode") or "")}
            for x in raw.get("items") or []
            if x.get("nationCode", "KOR") == "KOR" and typed_code(str(x.get("code") or ""))]


def _krx_find(q: str, cfg: dict | None) -> list[dict]:
    """네이버가 안 될 때: KRX 상장 종목 목록에서 이름으로 찾기."""
    day = core._today_kst().isoformat()
    if _LISTED.get("day") != day:
        if not core.ensure_krx(cfg):
            return []
        from pykrx.website.krx.market.ticker import StockTicker
        df = StockTicker().listed
        mk = {"STK": "KOSPI", "KSQ": "KOSDAQ", "KNX": "KONEX"}
        _LISTED.update(day=day, rows=[{"code": str(c), "name": str(n), "market": mk.get(str(m), "")}
                                      for c, n, m in zip(df.index, df["종목"], df["시장"])])
    k = _plain(q)
    hit = [x for x in _LISTED["rows"] if k in _plain(x["name"])]
    return sorted(hit, key=lambda x: (not _plain(x["name"]).startswith(k), len(x["name"]), x["name"]))


def _plain(s: str) -> str:
    return re.sub(r"\s+", "", s).upper()


def find(q: str, cfg: dict | None) -> list[dict]:
    """입력한 글 → 종목 후보. 코드이거나 이름이 똑같은 종목이 있으면 그 하나만."""
    q = q.strip()
    if not q:
        raise ValueError("종목명이나 6자리 코드를 입력하세요")
    code = typed_code(q)
    if code:
        return [{"code": code, "name": "", "market": ""}]
    out, failed = [], 0
    for fn in (lambda: _naver_find(q), lambda: _krx_find(q, cfg)):
        try:
            out = fn()
        except Exception as e:
            failed += 1
            logging.warning("종목 찾기 실패: %s", e)
        if out:
            break
    if not out and failed == 2:
        raise stock_db.SurgeError("종목 이름을 찾는 곳에 연결하지 못했습니다. 6자리 종목코드로 입력해 보세요")
    same = [x for x in out if _plain(x["name"]) == _plain(q)]
    return same[:1] or out[:MAX_CANDIDATES]


# ------------------------------------------------------------------ 조건 하나씩
def _c(ok: bool, name: str, now: str, need: str) -> dict:
    return {"ok": bool(ok), "name": name, "now": now, "need": need}


def _num(v: float) -> str:
    return f"{v:g}"


def pullback(bars: list[dict], p: dict) -> dict:
    """눌림목 조건을 하나씩. 급등일이 없으면 나머지는 볼 수 없어서 그 조건만."""
    pct = [0.0] + [(b["close"] / a["close"] - 1) * 100 for a, b in zip(bars, bars[1:])]
    n = len(bars)
    lo = max(1, n - p["days"])
    need = f"최근 {p['days']}거래일 안에 하루 {_num(p['surge_pct'])}% 이상"
    # 등락률은 KRX 처럼 소수 둘째 자리까지 (딱 15% 인 날이 계산 오차로 빠지지 않게)
    idx = [k for k in range(lo, n) if round(pct[k], 2) >= p["surge_pct"]]
    if not idx:
        k = max(range(lo, n), key=lambda k: pct[k], default=None)
        now = "시세가 모자람" if k is None else f"가장 많이 오른 날 {_md(bars[k])} {pct[k]:+.1f}%"
        return {"match": False, "surge_day": "", "buy": None, "conds": [_c(False, "급등", now, need)]}
    i = idx[-1]
    after = n - 1 - i
    high = max(b["high"] for b in bars[i:])
    close, base, sv = bars[-1]["close"], bars[i - 1]["close"], bars[i]["volume"]
    drop = (high - close) / high * 100 if high else 0
    conds = [_c(True, "급등", f"{_md(bars[i])} {pct[i]:+.1f}%", need)]
    top = p["max_days_after"]
    conds.append(_c(after >= p["min_days_after"] and (not top or after <= top), "급등 뒤 지난 날", f"{after}거래일",
                    f"{p['min_days_after']}~{top}거래일" if top else f"{p['min_days_after']}거래일 이상"))
    conds.append(_c(p["drop_min"] <= drop <= p["drop_max"], "고점에서 내려온 폭", f"{drop:.1f}%",
                    f"{_num(p['drop_min'])}~{_num(p['drop_max'])}%"))
    if p["keep_base"]:
        conds.append(_c(close > base, "급등 전날 종가 위", won(close), f"{won(base)}보다 위"))
    prev = [b["volume"] for b in bars[max(0, i - p["base_days"]):i] if b["volume"] > 0]
    mult = sv / (sum(prev) / len(prev)) if prev and sv > 0 else None
    if p["vol_mult"] > 0 and mult is not None:
        conds.append(_c(mult >= p["vol_mult"], "급등일 거래량", f"평소의 {mult:.1f}배", f"{_num(p['vol_mult'])}배 이상"))
    aft = [b["volume"] for b in bars[i + 1:]]
    dry = sum(aft) / len(aft) / sv if aft and sv > 0 else None
    if p["vol_dry"] > 0 and dry is not None:
        conds.append(_c(dry <= p["vol_dry"], "내려올 때 거래량", f"급등일의 {dry * 100:.0f}%", f"{_num(round(p['vol_dry'] * 100, 1))}% 이하"))
    ob = core.obv(bars[i - 1:])           # 급등 전날 = 0, ob[1] = 급등일
    gain = max(ob[1:])
    keep = ob[-1] / gain if gain > 0 else None
    if p["obv_keep"] > 0 and keep is not None:
        conds.append(_c(keep >= p["obv_keep"], "OBV 유지", f"{keep * 100:.0f}% 남음", f"{_num(round(p['obv_keep'] * 100, 1))}% 이상"))
    ys = ob[2:][-p["obv_slope_days"]:]
    if p["obv_slope"] and len(ys) >= 2 and sv > 0:
        mx, my = (len(ys) - 1) / 2, sum(ys) / len(ys)
        up = sum((k - mx) * (y - my) for k, y in enumerate(ys)) >= 0
        conds.append(_c(up, "OBV 흐름", "꺾이지 않음" if up else "내려가는 중", "꺾이지 않음"))
    return {"match": all(c["ok"] for c in conds), "surge_day": bars[i]["time"], "conds": conds,
            "buy": pb_pick.buy_plan(base, high, close)}


def _md(bar: dict) -> str:
    return bar["time"][5:].replace("-", "/")


def support(bars: list[dict], p: dict) -> dict:
    """5일선 지지 조건을 하나씩."""
    x = ma5.support_info(bars)
    if not x:
        return {"match": False, "buy": None, "conds": [_c(False, "시세", f"{len(bars)}거래일", "20거래일 이상")]}
    conds = [_c(x["hold"] >= p["hold"], "5일선 지킨 날", f"{x['hold']}일째", f"{p['hold']}일 이상")]
    if p["rise_days"]:
        conds.append(_c(x["rise_days"] >= p["rise_days"], "5일선 오른 날", f"{x['rise_days']}일 연속", f"{p['rise_days']}일 이상"))
    conds.append(_c(x["gap"] <= p["gap_max"], "5일선과 거리", f"{x['gap']:+.1f}%", f"+{_num(p['gap_max'])}% 이하"))
    if p["touch_min"]:
        conds.append(_c(x["touch"] >= p["touch_min"], "5일선 터치", f"{x['touch']}번", f"{p['touch_min']}번 이상"))
    if p["max_day"]:
        conds.append(_c(x["max_day"] < p["max_day"], "하루 최대 상승", f"{x['max_day']:+.1f}%", f"{_num(p['max_day'])}% 미만"))
    if p["vol_max"] and x["vol_ratio"] is not None:
        conds.append(_c(x["vol_ratio"] <= p["vol_max"] * 100, "최근 거래량", f"평소의 {x['vol_ratio']}%", f"{_num(round(p['vol_max'] * 100, 1))}% 이하"))
    if p["value_min"]:
        conds.append(_c(x["value"] >= p["value_min"], "하루 거래대금", f"{x['value']:,.1f}억원", f"{_num(p['value_min'])}억원 이상"))
    if p["above_ma20"]:
        conds.append(_c(x["above_ma20"], "20일선", "위" if x["above_ma20"] else "아래", "위"))
    if p["obv_sig"]:
        conds.append(_c(x["obv_up"], "OBV 신호선", "위" if x["obv_up"] else "아래", "위"))
    if bars[-1]["volume"] <= 0:
        conds.append(_c(False, "거래", "마지막 날 거래 없음", "거래가 있음"))
    return {"match": all(c["ok"] for c in conds), "conds": conds, "buy": x["buy"]}


def _market_of(code: str) -> str:
    """코드로 입력했을 때 어느 시장 종목인지. 못 찾으면 빈 글."""
    try:
        return next((x["market"] for x in _naver_find(code) if x["code"] == code), "")
    except Exception as e:
        logging.warning("%s 시장 확인 실패: %s", code, e)
        return ""


def excluded(cfg: dict | None, code: str, name: str, close: float, day: str, full: bool, mk: str = "") -> tuple[list[str], list[str]]:
    """조회에서 빼는 종목인지: (빼는 이유, 확인하지 못한 것). full 이 아니면 KRX 에 물어야 하는 것은 건너뜀."""
    f, why, unknown = stock_db.fcfg(cfg), [], []
    if not mk:
        unknown.append("코스피")
    elif mk not in core.markets(cfg):
        why.append(f"{market.NAMES.get(mk, mk)} 종목")
    if stock_db._skip({"name": name}, stock_db.scfg(cfg)):
        why.append("스팩·ETF·ETN·우선주")
    if f["min_price"] > 0 and close < f["min_price"]:
        why.append(f"{won(f['min_price'])} 미만")
    if full and (f["managed"] or f["deficit"]):
        core.ensure_krx(cfg)
        for on, label, fn in ((f["managed"], "관리종목", lambda: stock_db.managed_codes(cfg)),
                              (f["deficit"], "적자", lambda: stock_db.deficit_codes(cfg, day))):
            if not on:
                continue
            try:
                if code in fn():
                    why.append(label)
            except Exception as e:
                logging.warning("%s 확인 실패: %s", label, e)
                unknown.append(label)
    return why, unknown


# ------------------------------------------------------------------ 확인
def run(q: str, cfg: dict | None, over: dict | None = None) -> dict:
    """후보가 여럿이면 {"candidates"}, 하나면 두 검색기의 판정."""
    over = {k: v for k, v in (over or {}).items() if v is not None}
    found = find(q, cfg)
    if len(found) != 1:
        return {"candidates": found}
    t0 = time.time()
    code = norm_code(found[0]["code"])
    bars, _src = core.daily(code, BARS, cfg)
    name = found[0]["name"] or core.stock_name(code, cfg)
    mk = found[0]["market"] or _market_of(code)
    p = pb_cfg(cfg)
    p.update({k: v for k, v in over.items() if k in pb_pick.PARAM_KEYS})
    p["days"] = max(1, min(p["days"], 20))
    m = ma5.defaults(cfg)
    m.update({k: v for k, v in over.items() if k in ma5.PARAMS})
    m["hold"], m["rise_days"] = max(1, min(m["hold"], 15)), max(0, min(m["rise_days"], 15))      # ma5.search 와 같은 범위
    pb, s5 = pullback(bars, p), support(bars, m)
    last = bars[-1]
    why, unknown = excluded(cfg, code, name, last["close"], last["time"], pb["match"] or s5["match"], mk)
    return {"code": code, "name": name, "market": mk, "day": last["time"], "close": last["close"],
            "pct": round((last["close"] / bars[-2]["close"] - 1) * 100, 2) if len(bars) > 1 else None,
            "provisional": core.is_provisional(last["time"]), "pb": pb, "ma5": s5,
            "excluded": why, "unknown": unknown, "seconds": round(time.time() - t0, 1)}
