"""날짜별 판정 종목 DB (SQLite, 추가 설치 없음): captures/stocks.db

날짜마다 판정할 종목을 등록해 두고, stock_source 에 db 가 있으면 운영(alert)·시험(test_run, full_test)이
그 날짜의 등록 종목을 판정합니다. 등록 방법은 두 가지:
  1) 특정 날짜에 N% 이상 급등한 종목을 조회해 등록 (stock_db.surge_pct, 기본 15)
  2) 종목을 직접 골라 등록

  python stock_db.py                               오늘 등록 종목 보기
  python stock_db.py list 2026-12-08               그날 등록 종목
  python stock_db.py days                          등록된 날짜와 종목 수
  python stock_db.py surge                         오늘 15% 이상 급등 종목 조회만 (등록 안 함)
  python stock_db.py surge --add                   조회해서 오늘 판정 종목으로 등록
  python stock_db.py surge --add --to next       오늘 급등 종목을 다음 평일 판정 종목으로 등록 (장 마감 뒤)
  python stock_db.py surge --pct 20               기준 바꾸기 (기본 stock_db.surge_pct)
  python stock_db.py surge yesterday --add --to today   어제(직전 평일) 급등 종목을 오늘 판정 종목으로 (KRX 계정)
  python stock_db.py surge 2026-12-05                지난 날짜 조회 (KRX)
  python stock_db.py krx-login                       KRX 계정 저장 (krx_login.bat)
  python stock_db.py pullback                        최근 10거래일 안 급등 뒤 눌림목 조회 (--add 로 오늘 등록)
  python stock_db.py add 2026-12-08 006920 065440:이루온   직접 등록 (이름은 '코드:이름', 생략 가능)
  python stock_db.py remove 2026-12-08 006920      지우기 (코드 없이 날짜만 주면 그날 전부)
  python stock_db.py copy 2026-12-05 2026-12-08    그날 종목을 다른 날짜로 복사
  python stock_db.py fixed                          관심종목 보기 (날짜와 관계없이 매일, 종목 출처 fixed)
  python stock_db.py fixed add 006920 065440:이루온  관심종목 추가 / fixed remove 006920 지우기
  python stock_db.py fixed md [파일.md]              관심종목을 MD 파일로 저장 (기본 captures/관심종목_날짜.md)
  python stock_db.py fixed send                     관심종목 목록을 알림 채널(notify.channels)로 보내기

급등 조회 출처 (stock_db.surge_source, 기본 auto)
  오늘      = 네이버 증권 상승 종목 (키 필요 없음, 장중이면 지금 기준)
  지난 날짜  = KRX 정보데이터시스템 (pykrx, 무료 계정 필요: krx_login.bat 로 저장. 장 마감 뒤 그날 것도 됨)
              → 공공데이터포털 주식시세 (stock_db.datago_key 있을 때, 다음 영업일 13시 이후)
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sqlite3
import sys
import urllib.request
from pathlib import Path

import netcert

netcert.use_system_certs()       # KRX·네이버 조회가 Windows 인증서 저장소를 쓰게 (보안 프로그램 HTTPS 검사 대비)

BASE = Path(__file__).resolve().parent

SCHEMA = """
CREATE TABLE IF NOT EXISTS stocks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    day TEXT NOT NULL,          -- 판정할 날짜 2026-12-08
    code TEXT NOT NULL,         -- 종목코드 6자리
    name TEXT,                  -- 종목명
    how TEXT,                   -- surge(급등 조회) / manual(직접) / copy
    ref_day TEXT,               -- 급등 조회한 날짜 (how=surge)
    pct REAL,                   -- 그날 등락률 % (how=surge)
    market TEXT,                -- KOSPI / KOSDAQ
    memo TEXT,
    created_at TEXT,
    UNIQUE(day, code)
);
CREATE INDEX IF NOT EXISTS stocks_day ON stocks(day);
-- 관심종목: 날짜와 관계없이 매일 판정 (종목 출처 fixed)
CREATE TABLE IF NOT EXISTS fixed_stocks (
    code TEXT PRIMARY KEY,      -- 종목코드 6자리
    name TEXT,
    memo TEXT,
    created_at TEXT
);
"""

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"


class SurgeError(RuntimeError):
    pass


def norm_day(s: str | dt.date | None) -> str:
    """'2026-12-08', '20261208', '12-08', 'today', 'yesterday'(직전 평일) → '2026-12-08'."""
    today = dt.date.today()
    if s is None or s == "" or str(s).lower() in ("today", "오늘"):
        return today.isoformat()
    if isinstance(s, dt.date):
        return s.isoformat()
    s = str(s).strip()
    if s.lower() in ("yesterday", "어제", "prev", "전일"):
        return prev_weekday(today).isoformat()
    m = re.fullmatch(r"(\d{4})[-./]?(\d{1,2})[-./]?(\d{1,2})", s)
    if m:
        return dt.date(*map(int, m.groups())).isoformat()
    m = re.fullmatch(r"(\d{1,2})[-./](\d{1,2})", s)
    if m:
        return dt.date(today.year, *map(int, m.groups())).isoformat()
    raise ValueError(f"날짜 형식을 모르겠습니다: {s} (예 2026-12-08)")


def prev_weekday(d: dt.date) -> dt.date:
    d -= dt.timedelta(days=1)
    while d.weekday() >= 5:
        d -= dt.timedelta(days=1)
    return d


def next_weekday(d: dt.date) -> dt.date:
    d += dt.timedelta(days=1)
    while d.weekday() >= 5:
        d += dt.timedelta(days=1)
    return d


def norm_code(c: str) -> str:
    c = str(c).strip().upper()
    if c.startswith("A") and len(c) == 7:
        c = c[1:]
    return c


def scfg(cfg: dict | None) -> dict:
    return (cfg or {}).get("stock_db") or {}


def db_path(cfg: dict | None) -> Path:
    return BASE / str(scfg(cfg).get("path") or "captures/stocks.db")


# ------------------------------------------------------------------ DB
class StockDB:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._con() as c:
            c.executescript(SCHEMA)

    @classmethod
    def from_config(cls, cfg: dict | None) -> "StockDB":
        return cls(db_path(cfg))

    def _con(self):
        con = sqlite3.connect(self.path, timeout=10)
        con.row_factory = sqlite3.Row
        return con

    def add(self, day: str, items, how: str = "manual", ref_day: str = "", memo: str = "") -> tuple[int, int]:
        """items = [(code, name)] 또는 [dict(code, name, pct, market)]. 이미 있으면 이름·등락률만 채움.
        (새로 넣은 수, 이미 있던 수) 반환."""
        day = norm_day(day)
        now = dt.datetime.now().isoformat(timespec="seconds")
        new = old = 0
        with self._con() as c:
            for it in items:
                rd, mm = ref_day, memo
                if isinstance(it, dict):
                    code, name, pct, mk = it.get("code"), it.get("name", ""), it.get("pct"), it.get("market", "")
                    rd = it.get("surge_day") or it.get("ref_day") or ref_day
                    if it.get("drop") is not None:
                        mm = f"고가 {it.get('high', 0):,}→{it.get('close', 0):,} -{it['drop']}% {vol_text(it)}".strip()
                else:
                    code, name = it[0], (it[1] if len(it) > 1 else "")
                    pct, mk = None, ""
                code = norm_code(code)
                if not re.fullmatch(r"[0-9A-Z]{6}", code):
                    raise ValueError(f"종목코드는 6자리: {code}")
                cur = c.execute("INSERT OR IGNORE INTO stocks (day, code, name, how, ref_day, pct, market, memo, "
                                "created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                                (day, code, name or "", how, rd, pct, mk, mm, now))
                if cur.rowcount:
                    new += 1
                else:
                    old += 1
                    c.execute("UPDATE stocks SET name=COALESCE(NULLIF(?, ''), name), pct=COALESCE(?, pct), "
                              "market=COALESCE(NULLIF(?, ''), market) WHERE day=? AND code=?",
                              (name or "", pct, mk, day, code))
        return new, old

    def remove(self, day: str, codes: list[str] | None = None) -> int:
        day = norm_day(day)
        with self._con() as c:
            if codes:
                return sum(c.execute("DELETE FROM stocks WHERE day=? AND code=?", (day, norm_code(x))).rowcount
                           for x in codes)
            return c.execute("DELETE FROM stocks WHERE day=?", (day,)).rowcount

    def rows(self, day: str) -> list[sqlite3.Row]:
        with self._con() as c:
            return c.execute("SELECT * FROM stocks WHERE day=? ORDER BY id", (norm_day(day),)).fetchall()

    def items(self, day: str) -> list[tuple[str, str]]:
        return [(r["code"], r["name"] or "") for r in self.rows(day)]

    def days(self, limit: int = 60) -> list[tuple[str, int]]:
        with self._con() as c:
            return [(r[0], r[1]) for r in c.execute(
                "SELECT day, COUNT(*) FROM stocks GROUP BY day ORDER BY day DESC LIMIT ?", (limit,))]

    # ---- 관심종목 (날짜 무관)
    def fixed_add(self, items, memo: str = "") -> tuple[int, int]:
        now = dt.datetime.now().isoformat(timespec="seconds")
        new = old = 0
        with self._con() as c:
            for code, name in items:
                code = norm_code(code)
                if not re.fullmatch(r"[0-9A-Z]{6}", code):
                    raise ValueError(f"종목코드는 6자리: {code}")
                if c.execute("INSERT OR IGNORE INTO fixed_stocks (code, name, memo, created_at) VALUES (?,?,?,?)",
                             (code, name or "", memo, now)).rowcount:
                    new += 1
                else:
                    old += 1
                    c.execute("UPDATE fixed_stocks SET name=COALESCE(NULLIF(?, ''), name) WHERE code=?",
                              (name or "", code))
        return new, old

    def fixed_remove(self, codes: list[str] | None = None) -> int:
        with self._con() as c:
            if codes:
                return sum(c.execute("DELETE FROM fixed_stocks WHERE code=?", (norm_code(x),)).rowcount
                           for x in codes)
            return c.execute("DELETE FROM fixed_stocks").rowcount

    def fixed_rows(self) -> list[sqlite3.Row]:
        with self._con() as c:
            return c.execute("SELECT * FROM fixed_stocks ORDER BY created_at, code").fetchall()

    def fixed_items(self) -> list[tuple[str, str]]:
        return [(r["code"], r["name"] or "") for r in self.fixed_rows()]

    def copy(self, src: str, dst: str) -> tuple[int, int]:
        return self.add(dst, [dict(code=r["code"], name=r["name"], pct=r["pct"], market=r["market"])
                              for r in self.rows(src)], how="copy", ref_day=norm_day(src))


# ------------------------------------------------------------------ 급등 종목 조회
def _get(url: str, timeout: float = 15) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def surge_naver(day: str, min_pct: float, cfg: dict | None = None) -> list[dict]:
    """네이버 증권 상승 종목 (오늘만). 모바일 JSON → 안 되면 PC 페이지(sise_rise)."""
    if norm_day(day) != dt.date.today().isoformat():
        raise SurgeError("네이버는 오늘 급등 종목만 조회됩니다 (지난 날짜는 krx)")
    out: dict[str, dict] = {}
    try:
        for mk in ("KOSPI", "KOSDAQ"):
            for page in range(1, 11):
                data = json.loads(_get(f"https://m.stock.naver.com/api/stocks/up/{mk}?page={page}&pageSize=100"))
                lst = data.get("stocks") if isinstance(data, dict) else data
                if not lst:
                    break
                low = False
                for s in lst:
                    pct = float(str(s.get("fluctuationsRatio", "0")).replace(",", "").replace("+", ""))
                    code = norm_code(s.get("itemCode") or s.get("reutersCode") or "")
                    if pct >= min_pct and re.fullmatch(r"[0-9A-Z]{6}", code):
                        out[code] = dict(code=code, name=s.get("stockName", ""), pct=pct, market=mk,
                                         close=_int(s.get("closePrice")))
                    low = low or pct < min_pct
                if low:               # 등락률 높은 순이라 기준 아래가 나오면 그만
                    break
        return sorted(out.values(), key=lambda x: -x["pct"])
    except Exception as e:
        first = e
    try:
        for sosok, mk in (("0", "KOSPI"), ("1", "KOSDAQ")):
            html = _get(f"https://finance.naver.com/sise/sise_rise.naver?sosok={sosok}").decode("cp949", "replace")
            for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S):
                m = re.search(r'code=([0-9A-Z]{6})"[^>]*>([^<]+)</a>', tr)
                p = re.search(r"([+-]?\d+(?:\.\d+)?)%", tr)
                if m and p and float(p.group(1)) >= min_pct:
                    out[m.group(1)] = dict(code=m.group(1), name=m.group(2).strip(), pct=float(p.group(1)), market=mk)
        return sorted(out.values(), key=lambda x: -x["pct"])
    except Exception as e:
        if netcert.is_cert_error(first) or netcert.is_cert_error(e):
            raise SurgeError(netcert.CERT_HINT)
        raise SurgeError(f"네이버 조회 실패: {first} / {e}")


KRX_SERVICE = "hero_pattern_krx"


def krx_login_env(cfg: dict | None) -> bool:
    """KRX 정보데이터시스템 계정을 pykrx 가 읽는 환경변수(KRX_ID·KRX_PW)로. 계정은 krx_login.bat 로 저장
    (Windows 자격 증명 관리자) 또는 config stock_db.krx_id. 계정이 있으면 True."""
    if os.environ.get("KRX_ID") and os.environ.get("KRX_PW"):
        return True
    sc = scfg(cfg)
    kid = str(sc.get("krx_id") or "")
    pw = ""
    try:
        import keyring
        kid = kid or (keyring.get_password(KRX_SERVICE, "id") or "")
        pw = keyring.get_password(KRX_SERVICE, "pw") or ""
    except Exception:
        pass
    if kid and pw:
        os.environ["KRX_ID"], os.environ["KRX_PW"] = kid, pw
        return True
    return False


def surge_krx(day: str, min_pct: float, cfg: dict | None = None) -> list[dict]:
    """지난 날짜(또는 장 마감 뒤 오늘): pykrx 로 KRX 전 종목 그날 등락률. KRX 계정 필요 (무료 가입)."""
    if not krx_login_env(cfg):
        raise SurgeError("KRX 계정이 없습니다. data.krx.co.kr 무료 회원가입 뒤 krx_login.bat (제어판 종목 DB 탭 "
                         "[KRX 계정 저장]) 으로 아이디·비밀번호를 저장하세요")
    try:
        from pykrx import stock
    except ImportError:
        raise SurgeError("pykrx 가 설치되지 않았습니다: install.bat 다시 실행 (또는 python -m pip install pykrx)")
    bas = norm_day(day).replace("-", "")
    out = []
    try:
        for mk in [str(m).upper() for m in (scfg(cfg).get("markets") or ["KOSPI", "KOSDAQ"])]:
            df = stock.get_market_ohlcv(bas, market=mk)
            if df is None or df.empty or "등락률" not in df.columns:
                continue
            for code, row in df[df["등락률"] >= min_pct].iterrows():
                try:
                    name = stock.get_market_ticker_name(str(code)) or ""
                except Exception:
                    name = ""
                out.append(dict(code=norm_code(str(code)), name=str(name), pct=round(float(row["등락률"]), 2),
                                market=mk, close=_int(row.get("종가"))))
    except Exception as e:
        raise SurgeError(netcert.CERT_HINT if netcert.is_cert_error(e) else f"KRX(pykrx) 조회 실패: {e} (KRX 계정·인터넷 확인)")
    if not out and dt.date.fromisoformat(norm_day(day)).weekday() >= 5:
        raise SurgeError(f"{norm_day(day)} 은 주말이라 시세가 없습니다")
    return sorted(out, key=lambda x: -x["pct"])


def surge_datago(day: str, min_pct: float, cfg: dict | None = None) -> list[dict]:
    """공공데이터포털 '금융위원회_주식시세정보' (무료 서비스키 stock_db.datago_key). 기준일 다음 영업일 13시 이후 반영."""
    import urllib.parse
    sc = scfg(cfg)
    key = str(sc.get("datago_key") or "").strip()
    if not key:
        raise SurgeError("공공데이터포털 서비스키(stock_db.datago_key)가 없습니다")
    url = str(sc.get("datago_url") or
              "https://apis.data.go.kr/1160100/service/GetStockSecuritiesInfoService/getStockPriceInfo")
    markets = {str(m).upper() for m in (sc.get("markets") or ["KOSPI", "KOSDAQ"])}
    out, page, total = [], 1, 0
    while True:
        q = urllib.parse.urlencode({"serviceKey": urllib.parse.unquote(key), "resultType": "json",
                                    "basDt": norm_day(day).replace("-", ""), "numOfRows": 1000, "pageNo": page})
        try:
            raw = _get(f"{url}?{q}", timeout=30)
            body = (json.loads(raw).get("response") or {}).get("body") or {}
        except Exception as e:
            raise SurgeError(f"공공데이터 조회 실패: {e}")
        items = (body.get("items") or {}).get("item") or []
        items = [items] if isinstance(items, dict) else items
        for it in items:
            try:
                pct = float(it.get("fltRt"))
            except (TypeError, ValueError):
                continue
            mk = str(it.get("mrktCtg", "")).upper()
            if pct >= min_pct and mk in markets:
                out.append(dict(code=norm_code(it.get("srtnCd", "")), name=it.get("itmsNm", ""), pct=pct, market=mk))
        total = int(body.get("totalCount") or 0)
        if not items or page * 1000 >= total:
            break
        page += 1
    if total == 0:
        raise SurgeError(f"{norm_day(day)} 시세가 아직 없습니다 (공공데이터는 다음 영업일 13시 이후 반영)")
    return sorted(out, key=lambda x: -x["pct"])


SOURCES = {"naver": surge_naver, "krx": surge_krx, "datago": surge_datago}


def pb_cfg(cfg: dict | None) -> dict:
    """눌림목 기준 (config stock_db.pullback). 기본: 최근 10거래일 안에 하루 15% 이상 급등,
    지금 종가가 급등 뒤 고가보다 5~25% 내려와 있고, 급등 전날 종가보다는 위 (급등분을 다 반납하지 않음)."""
    p = scfg(cfg).get("pullback") or {}
    return {"days": min(int(p.get("days") or 10), 20),
            "surge_pct": float(p.get("surge_pct") or scfg(cfg).get("surge_pct") or 15),
            "drop_min": float(p.get("drop_min", 5)), "drop_max": float(p.get("drop_max", 25)),
            "keep_base": p.get("keep_base", True) is not False,
            # 단타 기본: 급등 뒤 2~5거래일 지난 짧은 조정만
            "min_days_after": int(p.get("min_days_after", 2)),
            "max_days_after": int(p.get("max_days_after", 5) or 0),
            # 거래량: 급등일 거래량이 급등 전 base_days 일 평균의 vol_mult 배 이상 (0 = 안 봄)
            "vol_mult": float(p.get("vol_mult", 3.0) or 0), "base_days": max(int(p.get("base_days", 5) or 5), 1),
            # 거래량: 급등 뒤 조정 기간 하루 평균 거래량이 급등일의 vol_dry 배 이하 (0 = 안 봄)
            "vol_dry": float(p.get("vol_dry", 0.4) or 0),
            # OBV: 급등으로 늘어난 OBV(급등 전날 → 급등 뒤 최고)를 지금 obv_keep 비율 이상 유지 (0 = 안 봄)
            "obv_keep": float(p.get("obv_keep", 0.9) or 0),
            # OBV: 최근 obv_slope_days 거래일(급등 다음 날부터) OBV 직선(회귀) 기울기가 0 이상 = 조정 중에도 매집 유지
            "obv_slope": p.get("obv_slope", True) is not False,
            "obv_slope_days": max(int(p.get("obv_slope_days", 3) or 3), 2)}


def find_pullback(cfg: dict | None = None, end_day: str | None = None, **over) -> list[dict]:
    """최근 N거래일(기본 10) 안에 급등한 뒤 눌림목인 종목. KRX(pykrx) 일별 전 종목 시세로 계산.
    결과: code, name, pct(급등일 등락률), surge_day, high(급등 뒤 고가), close(마지막 종가), drop(고가 대비 %),
    after(급등 뒤 지난 거래일 수), market."""
    p = pb_cfg(cfg)
    p.update({k: v for k, v in over.items() if v is not None})
    if not krx_login_env(cfg):
        raise SurgeError("KRX 계정이 없습니다. data.krx.co.kr 무료 회원가입 뒤 [KRX 계정 저장] 으로 저장하세요")
    try:
        from pykrx import stock
    except ImportError:
        raise SurgeError("pykrx 가 설치되지 않았습니다: install.bat 다시 실행 (또는 python -m pip install pykrx)")
    markets = [str(m).upper() for m in (scfg(cfg).get("markets") or ["KOSPI", "KOSDAQ"])]
    d = dt.date.fromisoformat(norm_day(end_day))
    if d.weekday() >= 5:
        d = prev_weekday(d)
    days: list[tuple[str, dict]] = []       # 최신 → 과거, (날짜, {시장: DataFrame})
    tries = 0
    try:
        need = p["days"] + p["base_days"]       # 급등 전 평균 거래량·OBV 시작용으로 며칠 더
        while len(days) < need and tries < need + 15:
            tries += 1
            frames = {mk: stock.get_market_ohlcv(d.strftime("%Y%m%d"), market=mk) for mk in markets}
            if any(f is not None and not f.empty and float(f["종가"].sum()) > 0 for f in frames.values()):
                days.append((d.isoformat(), frames))
            d = prev_weekday(d)
    except Exception as e:
        raise SurgeError(netcert.CERT_HINT if netcert.is_cert_error(e) else f"KRX(pykrx) 조회 실패: {e}")
    if not days:
        raise SurgeError("KRX 시세를 하나도 못 받았습니다")
    days.reverse()                          # 과거 → 최신
    last_day = days[-1][0]
    window = {d_ for d_, _ in days[-p["days"]:]}     # 급등일을 찾는 최근 N거래일
    out = []
    for mk in markets:
        series: dict[str, list] = {}        # code → [(day, 시가, 고가, 종가, 등락률, 거래량)]
        for day, frames in days:
            f = frames.get(mk)
            if f is None or f.empty:
                continue
            for code, r in f.iterrows():
                if float(r["종가"]) > 0:
                    series.setdefault(str(code), []).append((day, float(r["시가"]), float(r["고가"]),
                                                             float(r["종가"]), float(r["등락률"]),
                                                             float(r.get("거래량", 0) or 0)))
        for code, rows in series.items():
            if rows[-1][0] != last_day:
                continue
            # 가장 최근 급등일 (그 뒤로 min_days_after 이상 지나야 눌림)
            idx = [i for i, r in enumerate(rows) if r[4] >= p["surge_pct"] and r[0] in window]
            if not idx:
                continue
            i = idx[-1]
            after = len(rows) - 1 - i
            if after < p["min_days_after"] or (p["max_days_after"] and after > p["max_days_after"]):
                continue
            high = max(r[2] for r in rows[i:])
            close = rows[-1][3]
            drop = (high - close) / high * 100 if high else 0
            base = rows[i][3] / (1 + rows[i][4] / 100)       # 급등 전날 종가
            if not (p["drop_min"] <= drop <= p["drop_max"]):
                continue
            if p["keep_base"] and close <= base:
                continue
            # 거래량: 급등일에 크게 늘고(vol_mult), 조정 기간엔 줄어야(vol_dry) 눌림목
            sv = rows[i][5]
            prev = [r[5] for r in rows[max(0, i - p["base_days"]):i] if r[5] > 0]
            mult = sv / (sum(prev) / len(prev)) if prev and sv > 0 else None
            if p["vol_mult"] > 0 and mult is not None and mult < p["vol_mult"]:
                continue
            aft = [r[5] for r in rows[i + 1:]]
            dry = (sum(aft) / len(aft)) / sv if aft and sv > 0 else None
            if p["vol_dry"] > 0 and dry is not None and dry > p["vol_dry"]:
                continue
            # OBV (받은 기간 처음을 0 으로): 오르면 +거래량, 내리면 -거래량
            obv = [0.0]
            for k in range(1, len(rows)):
                ch = rows[k][3] - rows[k - 1][3]
                obv.append(obv[-1] + (rows[k][5] if ch > 0 else -rows[k][5] if ch < 0 else 0))
            o0 = obv[i - 1] if i > 0 else obv[i] - sv          # 급등 전날 OBV
            gain = max(obv[i:]) - o0
            keep = (obv[-1] - o0) / gain if gain > 0 else None
            if p["obv_keep"] > 0 and keep is not None and keep < p["obv_keep"]:
                continue
            ys = obv[i + 1:][-p["obv_slope_days"]:]
            slope = None
            if len(ys) >= 2 and sv > 0:
                n = len(ys)
                mx, my = (n - 1) / 2, sum(ys) / n
                slope = sum((k - mx) * (y - my) for k, y in enumerate(ys)) / sum((k - mx) ** 2 for k in range(n))
                slope = slope / sv * 100          # 하루 기울기, 급등일 거래량 대비 %
            if p["obv_slope"] and slope is not None and slope < 0:
                continue
            out.append(dict(code=norm_code(code), name="", pct=round(rows[i][4], 2), surge_day=rows[i][0],
                            base=int(round(base)), high=int(high), close=int(close), drop=round(drop, 1),
                            after=after, market=mk,
                            vol_mult=None if mult is None else round(mult, 1),
                            vol_dry=None if dry is None else round(dry * 100),
                            obv_keep=None if keep is None else round(keep * 100),
                            obv_slope=None if slope is None else round(slope, 1)))
    sc = scfg(cfg)
    for x in out:
        try:
            x["name"] = str(stock.get_market_ticker_name(x["code"]) or "")
        except Exception:
            pass
    out = quality_filter([x for x in out if not _skip(x, sc)], cfg, last_day)
    return sorted(out, key=lambda x: (x["surge_day"], x["pct"]), reverse=True)


def vol_text(x: dict) -> str:
    """'거래량 급등일 3.2배, 조정 38%' (급등 전 평균 대비 / 급등일 대비 조정 기간 평균)."""
    parts = []
    if x.get("vol_mult") is not None:
        parts.append(f"급등일 {x['vol_mult']:g}배")
    if x.get("vol_dry") is not None:
        parts.append(f"조정 {x['vol_dry']}%")
    s = ("거래량 " + ", ".join(parts)) if parts else ""
    o = []
    if x.get("obv_keep") is not None:
        o.append(f"유지 {x['obv_keep']}%")
    if x.get("obv_slope") is not None:
        o.append(f"기울기 {x['obv_slope']:+g}")
    return (s + (" / " if s and o else "") + ("OBV " + ", ".join(o) if o else "")).strip()


def find_surge(day: str, cfg: dict | None = None, min_pct: float | None = None,
               source: str | None = None) -> tuple[list[dict], str]:
    """그날 min_pct% 이상 오른 종목 [(code,name,pct,market)], 쓴 출처.
    오늘 = 네이버 (키 필요 없음, 장중이면 지금 기준) / 지난 날짜 = KRX(pykrx, 계정) → 공공데이터(키 있을 때)."""
    sc = scfg(cfg)
    day = norm_day(day)
    pct = float(min_pct if min_pct is not None else (sc.get("surge_pct") or 15))
    src = str(source or sc.get("surge_source") or "auto").lower()
    if src != "auto":
        if src not in SOURCES:
            raise SurgeError(f"조회 출처는 auto / naver / krx / datago 중 하나: {src}")
        order = [src]
    elif day == dt.date.today().isoformat():
        order = ["naver"]
    else:
        order = ["krx"] + (["datago"] if sc.get("datago_key") else [])
    errs = []
    for s in order:
        try:
            lst = [x for x in SOURCES[s](day, pct, cfg) if not _skip(x, sc)]
            if fcfg(cfg)["apply_to_surge"]:
                lst = quality_filter(lst, cfg, day)
            else:
                LAST_FILTER[:] = []
            return lst, s
        except SurgeError as e:
            errs.append(str(e) if len(order) == 1 else f"{s}: {e}")
    raise SurgeError("\n  ".join(errs))


def save_krx_login() -> int:
    """krx_login.bat: KRX 정보데이터시스템 아이디·비밀번호를 Windows 자격 증명 관리자에 저장."""
    import getpass
    import keyring
    print("KRX 정보데이터시스템(data.krx.co.kr) 계정 (지난 날짜 급등 종목 조회용, 무료 회원가입)")
    kid = input("아이디: ").strip()
    pw = getpass.getpass("비밀번호 (입력해도 화면에 안 보임): ")
    if not kid or not pw:
        print("비어 있어 저장하지 않았습니다.")
        return 1
    keyring.set_password(KRX_SERVICE, "id", kid)
    keyring.set_password(KRX_SERVICE, "pw", pw)
    print("저장했습니다. 시험: python stock_db.py surge yesterday")
    return 0


def _int(v) -> int | None:
    try:
        return int(float(str(v).replace(",", "")))
    except (TypeError, ValueError):
        return None


def fcfg(cfg: dict | None) -> dict:
    """조회 결과에서 뺄 종목 (config stock_db.filters). 기본: 관리종목·2,000원 미만·적자(EPS<0) 빼기."""
    f = scfg(cfg).get("filters") or {}
    return {"managed": f.get("exclude_managed", True) is not False,
            "min_price": int(f.get("min_price", 2000) or 0),
            "deficit": f.get("exclude_deficit", True) is not False,
            "apply_to_surge": f.get("apply_to_surge", True) is not False}


LAST_FILTER: list[str] = []      # 마지막 quality_filter 가 뺀 내용 (제어판·명령줄 표시용)
_MANAGED: dict = {}


def _managed_krx(cfg: dict | None) -> set[str]:
    """KRX 정보데이터시스템 [20012] 관리종목 현황 (KOSPI·KOSDAQ). KRX 계정 필요."""
    if not krx_login_env(cfg):
        raise SurgeError("KRX 계정 없음")
    from pykrx.website.krx.krxio import KrxWebIo

    class _Managed(KrxWebIo):
        @property
        def bld(self):
            return "dbms/MDC/STAT/issue/MDCSTAT21401"

        def fetch(self, mktId: str = "ALL"):
            return self.read(mktId=mktId, share="1", money="1", csvxls_isNo="false")

    res = _Managed().fetch("ALL")
    rows = res.get("output") or res.get("OutBlock_1") or []
    codes = set()
    for r in rows:
        c = str(r.get("ISU_SRT_CD") or r.get("ISU_CD") or "").strip()
        if len(c) == 12 and c.startswith("KR"):      # 표준코드 KR7xxxxxx00x → 단축코드
            c = c[3:9]
        c = norm_code(c)
        if re.fullmatch(r"[0-9A-Z]{6}", c):
            codes.add(c)
    if not codes:
        raise SurgeError("KRX 관리종목 목록이 비었습니다")
    return codes


def _managed_naver() -> set[str]:
    """네이버 증권 관리종목 목록 (KOSPI·KOSDAQ). 해외·클라우드 서버에서는 막힐 수 있음."""
    codes: set[str] = set()
    for sosok in ("0", "1"):
        html = _get(f"https://finance.naver.com/sise/management.naver?sosok={sosok}").decode("cp949", "replace")
        codes |= set(re.findall(r"code=([0-9A-Z]{6})", html))
    if not codes:
        raise SurgeError("네이버 관리종목 목록이 비었습니다")
    return codes


def managed_codes(cfg: dict | None = None) -> set[str]:
    """관리종목 코드. KRX 관리종목 현황(계정 있을 때) → 안 되면 네이버 증권. 하루 한 번만 받음."""
    today = dt.date.today().isoformat()
    if _MANAGED.get("day") == today:
        return _MANAGED["codes"]
    errs = []
    for fn in (lambda: _managed_krx(cfg), _managed_naver):
        try:
            codes = fn()
            _MANAGED.update(day=today, codes=codes)
            return codes
        except Exception as e:
            errs.append(str(e))
    raise SurgeError("관리종목 목록을 못 받았습니다 (" + "; ".join(errs) + ")")


def deficit_codes(cfg: dict | None, day: str) -> set[str]:
    """적자 종목 = KRX 기본 지표의 EPS 가 0 보다 작은 종목 (최근 결산 순이익 적자). 그날 자료가 없으면 앞 평일."""
    if not krx_login_env(cfg):
        raise SurgeError("KRX 계정이 없어 적자 확인을 건너뜀")
    from pykrx import stock
    d = dt.date.fromisoformat(norm_day(day))
    if d.weekday() >= 5:
        d = prev_weekday(d)
    for _ in range(6):
        out, got = set(), False
        for mk in [str(m).upper() for m in (scfg(cfg).get("markets") or ["KOSPI", "KOSDAQ"])]:
            df = stock.get_market_fundamental(d.strftime("%Y%m%d"), market=mk)
            if df is None or df.empty or "EPS" not in df.columns:
                continue
            got = True
            out |= {norm_code(str(c)) for c, v in df["EPS"].items() if float(v) < 0}
        if got:
            return out
        d = prev_weekday(d)
    raise SurgeError("KRX 기본 지표(EPS)를 못 받아 적자 확인을 건너뜀")


def quality_filter(lst: list[dict], cfg: dict | None, day: str) -> list[dict]:
    """관리종목·저가·적자 종목 빼기 (stock_db.filters 로 하나씩 끄기). 확인을 못 한 기준은 건너뛰고 LAST_FILTER 에 적음."""
    f = fcfg(cfg)
    notes: list[str] = []
    out = lst
    if f["min_price"] > 0:
        keep = [x for x in out if x.get("close") is None or x["close"] >= f["min_price"]]
        if len(keep) < len(out):
            notes.append(f"{f['min_price']:,}원 미만 {len(out) - len(keep)}")
        out = keep
    if f["managed"] and out:
        try:
            bad = managed_codes(cfg)
            keep = [x for x in out if x["code"] not in bad]
            if len(keep) < len(out):
                notes.append(f"관리종목 {len(out) - len(keep)}")
            out = keep
        except Exception as e:
            notes.append(netcert.CERT_HINT if netcert.is_cert_error(e) else f"관리종목 확인 실패({e})")
    if f["deficit"] and out:
        try:
            bad = deficit_codes(cfg, day)
            keep = [x for x in out if x["code"] not in bad]
            if len(keep) < len(out):
                notes.append(f"적자 {len(out) - len(keep)}")
            out = keep
        except Exception as e:
            notes.append(str(e) if isinstance(e, SurgeError) else f"적자 확인 실패({e})")
    LAST_FILTER[:] = notes
    return out


def _skip(x: dict, sc: dict) -> bool:
    """스팩·ETF·ETN·우선주 빼기 (stock_db.exclude_words, exclude_preferred)."""
    name = x.get("name", "")
    if sc.get("exclude_preferred", True) is not False and re.search(r"\d?우[A-C]?$|\(전환\)$", name):
        return True
    words = sc.get("exclude_words")
    if words is None:
        words = ["스팩", "ETN", "KODEX", "TIGER", "KBSTAR", "RISE", "ACE", "SOL", "HANARO", "ARIRANG", "KOSEF", "PLUS"]
    return any(w and w in name for w in words)


# ------------------------------------------------------------------ 종목 출처에서 쓰기
def source_set(src) -> set[str]:
    """stock_source 값 → {'condition','watchlist','db','fixed','star'}. both = condition+watchlist. 'condition,db' 처럼 합칠 수 있음."""
    s = str(src or "condition").lower().replace("+", ",").replace(" ", "")
    out = set()
    for p in s.split(","):
        if p == "both":
            out |= {"condition", "watchlist"}
        elif p:
            out.add(p)
    return out or {"condition"}


def test_source(cfg: dict | None) -> str:
    """시험(test_run·full_test·제어판 시험)에 쓸 종목 출처: test_stock_source, 비었으면 운영과 같은 stock_source."""
    cfg = cfg or {}
    return str(cfg.get("test_stock_source") or cfg.get("stock_source") or "condition")


def items_for_day(cfg: dict | None, day: str | None = None) -> list[tuple[str, str]]:
    try:
        return StockDB.from_config(cfg).items(norm_day(day))
    except Exception:
        return []


def fixed_items(cfg: dict | None) -> list[tuple[str, str]]:
    try:
        return StockDB.from_config(cfg).fixed_items()
    except Exception:
        return []


def star_items(cfg: dict | None) -> list[tuple[str, str]]:
    import star_items as S
    return S.items(cfg)


def naver_url(code: str) -> str:
    return f"https://finance.naver.com/item/main.naver?code={code}"


def fixed_markdown(rows) -> str:
    """관심종목 표 → Markdown (코드·종목명(네이버 링크)·메모·등록일)."""
    now = dt.datetime.now()
    out = [f"# 관심종목 ({len(rows)}개)", "", f"{now:%Y-%m-%d %H:%M} 기준 · 종목 출처 `fixed` (날짜와 관계없이 매일 판정)", ""]
    if not rows:
        out.append("(등록된 관심종목 없음)")
    else:
        out += ["| # | 코드 | 종목명 | 메모 | 등록일 |", "|---:|---|---|---|---|"]
        for i, r in enumerate(rows, 1):
            name = (r["name"] or "").replace("|", "/")
            memo = (r["memo"] or "").replace("|", "/").replace("\n", " ")
            out.append(f"| {i} | {r['code']} | [{name or r['code']}]({naver_url(r['code'])}) | {memo} | "
                       f"{str(r['created_at'] or '')[:10]} |")
    return "\n".join(out) + "\n"


def fixed_text(rows) -> str:
    """알림으로 보낼 관심종목 글 (Slack·디스코드·카카오 공통으로 쓸 수 있게 단순하게)."""
    lines = [f"⭐ 관심종목 {len(rows)}개 ({dt.datetime.now():%m-%d %H:%M})"]
    lines += [f"• {r['code']} {r['name'] or ''}" + (f"  ({r['memo']})" if r["memo"] else "") for r in rows]
    if not rows:
        lines.append("(등록된 관심종목 없음)")
    return "\n".join(lines)


def export_fixed_md(cfg: dict | None, path: str | Path | None = None) -> Path:
    rows = StockDB.from_config(cfg).fixed_rows()
    if path:
        p = Path(path)
    else:
        root = BASE / ((cfg or {}).get("output_dir") or "captures")
        p = root / f"관심종목_{dt.date.today():%Y%m%d}.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(fixed_markdown(rows), encoding="utf-8")
    return p


def send_fixed(cfg: dict) -> int:
    """관심종목 목록을 config notify.channels 로 보낸다 (시험 알림과 같은 경로, 알림 기록에는 안 남김)."""
    rows = StockDB.from_config(cfg).fixed_rows()
    import quick_judge
    quick_judge.send_sim(cfg, fixed_text(rows), None)
    return len(rows)


def db_items(cfg: dict | None, src: set, day: str | None = None) -> list[tuple[str, str]]:
    """종목 출처 중 등록한 것(db = 그 날짜 등록 종목, fixed = 관심종목, star = 검색기 ★ 찜)을 합친 목록 (겹치면 한 번)."""
    out, seen = [], set()
    for code, name in (items_for_day(cfg, day) if "db" in src else []) + (
            fixed_items(cfg) if "fixed" in src else []) + (star_items(cfg) if "star" in src else []):
        if code not in seen:
            seen.add(code)
            out.append((code, name))
    return out


# ------------------------------------------------------------------ CLI
def _print_rows(db: StockDB, day: str):
    rows = db.rows(day)
    print(f"{norm_day(day)} 등록 종목 {len(rows)}개 ({db.path})")
    for r in rows:
        extra = (f"  {r['pct']:+.1f}%" + (f" ({r['ref_day']})" if r["ref_day"] else "")) if r["pct"] is not None else ""
        print(f"  {r['code']} {r['name'] or '':12s} [{r['how']}]{extra}")


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    from capture import load_config
    cfg = load_config(BASE / "config.yaml") or {}
    ap = argparse.ArgumentParser(description="날짜별 판정 종목 DB")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("list")
    p.add_argument("day", nargs="?")
    sub.add_parser("days")
    p = sub.add_parser("surge")
    p.add_argument("day", nargs="?", help="조회 날짜 (기본 오늘, yesterday = 직전 평일, 2026-12-07)")
    p.add_argument("--pct", type=float)
    p.add_argument("--source", choices=["auto", "naver", "krx", "datago"])
    p.add_argument("--add", action="store_true", help="조회한 종목을 등록")
    p.add_argument("--to", help="등록할 날짜 (기본 = 조회 날짜, 'next' = 다음 평일)")
    p.add_argument("--replace", action="store_true", help="등록할 날짜의 기존 종목을 먼저 지움")
    sub.add_parser("krx-login", help="KRX 계정 저장 (지난 날짜 조회용)")
    p = sub.add_parser("pullback", help="최근 N거래일 안에 급등한 뒤 눌림목인 종목 (KRX)")
    p.add_argument("day", nargs="?", help="기준 날짜 (기본 오늘 = 마지막 거래일)")
    p.add_argument("--days", type=int)
    p.add_argument("--pct", type=float, help="급등 기준 %%")
    p.add_argument("--drop-min", type=float)
    p.add_argument("--drop-max", type=float)
    p.add_argument("--add", action="store_true")
    p.add_argument("--to", help="등록할 날짜 (기본 오늘, next = 다음 평일)")
    p = sub.add_parser("add")
    p.add_argument("day")
    p.add_argument("codes", nargs="+", help="006920 또는 006920:모헨즈")
    p = sub.add_parser("remove")
    p.add_argument("day")
    p.add_argument("codes", nargs="*")
    p = sub.add_parser("fixed", help="관심종목 (날짜 무관): fixed / fixed add 006920 / fixed remove 006920 / "
                                     "fixed md [파일] / fixed send")
    p.add_argument("action", nargs="?", choices=["list", "add", "remove", "md", "send"], default="list")
    p.add_argument("codes", nargs="*")
    p = sub.add_parser("copy")
    p.add_argument("src")
    p.add_argument("dst")
    a = ap.parse_args(argv)
    if a.cmd == "krx-login":
        return save_krx_login()
    db = StockDB.from_config(cfg)
    try:
        if a.cmd in (None, "list"):
            _print_rows(db, getattr(a, "day", None))
        elif a.cmd == "days":
            for d, n in db.days():
                print(f"  {d}  {n}종목")
        elif a.cmd == "surge":
            day = norm_day(a.day)
            lst, used = find_surge(day, cfg, a.pct, a.source)
            pct = a.pct if a.pct is not None else float(scfg(cfg).get("surge_pct") or 15)
            print(f"{day} {pct:g}% 이상 급등 {len(lst)}종목 (출처 {used})"
                  + (f"  뺀 종목: {', '.join(LAST_FILTER)}" if LAST_FILTER else ""))
            for x in lst:
                print(f"  {x['code']} {x['name']:12s} {x['pct']:+.2f}%  "
                      f"{(format(x['close'], ',') + '원') if x.get('close') else '-':>10s}  {x.get('market', '')}")
            if a.add:
                to = (next_weekday(dt.date.fromisoformat(day)).isoformat() if str(a.to).lower() == "next"
                      else norm_day(a.to) if a.to else day)
                if a.replace:
                    print(f"  {to} 기존 {db.remove(to)}종목 지움")
                n, o = db.add(to, lst, how="surge", ref_day=day)
                print(f"→ {to} 판정 종목으로 등록: 새로 {n}, 이미 있음 {o}")
        elif a.cmd == "pullback":
            lst = find_pullback(cfg, a.day, days=a.days, surge_pct=a.pct, drop_min=a.drop_min, drop_max=a.drop_max)
            p = pb_cfg(cfg)
            print(f"최근 {a.days or p['days']}거래일 안 {a.pct or p['surge_pct']:g}% 이상 급등 뒤 고가 대비 "
                  f"{a.drop_min if a.drop_min is not None else p['drop_min']:g}~"
                  f"{a.drop_max if a.drop_max is not None else p['drop_max']:g}% 눌림: {len(lst)}종목"
                  + (f"  뺀 종목: {', '.join(LAST_FILTER)}" if LAST_FILTER else ""))
            for x in lst:
                print(f"  {x['code']} {x['name']:12s} {x['surge_day']} {x['pct']:+.1f}%  고가 {x['high']:,} → "
                      f"{x['close']:,} (-{x['drop']:.1f}%, {x['after']}일 지남)  {vol_text(x)}")
            if a.add:
                to = (next_weekday(dt.date.today()).isoformat() if str(a.to).lower() == "next" else norm_day(a.to))
                n, o = db.add(to, lst, how="pullback", ref_day=lst[0]["surge_day"] if lst else "")
                print(f"→ {to} 판정 종목으로 등록: 새로 {n}, 이미 있음 {o}")
        elif a.cmd == "add":
            items = fill_names([tuple((c.split(":", 1) + [""])[:2]) for c in a.codes], db)
            n, o = db.add(a.day, items)
            print(f"{norm_day(a.day)} 등록: 새로 {n}, 이미 있음 {o}")
            _print_rows(db, a.day)
        elif a.cmd == "remove":
            print(f"{norm_day(a.day)} {db.remove(a.day, a.codes)}종목 지움")
        elif a.cmd == "fixed":
            if a.action == "md":
                p = export_fixed_md(cfg, a.codes[0] if a.codes else None)
                print(f"관심종목 {len(db.fixed_rows())}개 → {p}")
                return 0
            if a.action == "send":
                print(f"관심종목 {send_fixed(cfg)}개 보내기 끝 (채널별 결과는 위 줄)")
                return 0
            if a.action == "add":
                n, o = db.fixed_add(fill_names([tuple((c.split(":", 1) + [""])[:2]) for c in a.codes], db))
                print(f"관심종목 등록: 새로 {n}, 이미 있음 {o}")
            elif a.action == "remove":
                if not a.codes:
                    print("지울 종목코드를 주세요 (전부 지우기는 제어판에서)")
                    return 1
                print(f"관심종목 {db.fixed_remove(a.codes)}개 지움")
            rows = db.fixed_rows()
            print(f"관심종목 {len(rows)}개 (날짜와 관계없이 매일, 종목 출처에 fixed)")
            for r in rows:
                print(f"  {r['code']} {r['name'] or ''}")
        elif a.cmd == "copy":
            n, o = db.copy(a.src, a.dst)
            print(f"{norm_day(a.src)} → {norm_day(a.dst)} 복사: 새로 {n}, 이미 있음 {o}")
    except (SurgeError, ValueError) as e:
        print(f"오류: {e}")
        return 1
    return 0


def _known_names() -> dict:
    """watchlist·조건검색 목록에서 아는 종목 이름 (직접 등록 때 이름 비면 채움)."""
    try:
        import quick_judge
        return {k: v for k, v in quick_judge.known_names().items()}
    except Exception:
        return {}


def fill_names(items: list[tuple[str, str]], db: "StockDB | None" = None) -> list[tuple[str, str]]:
    """이름이 빈 종목은 watchlist·조건검색 목록 → 종목 DB 다른 날짜 → 네이버 순으로 찾아 채움 (못 찾으면 빈칸)."""
    items = [(norm_code(c), n) for c, n in items]
    if all(n for _, n in items):
        return items
    names = _known_names()
    if db is not None:
        try:
            with db._con() as c:
                for r in c.execute("SELECT code, name FROM stocks WHERE name != '' UNION ALL "
                                   "SELECT code, name FROM fixed_stocks WHERE name != ''"):
                    names.setdefault(r[0], r[1])
        except Exception:
            pass
    out = []
    for code, name in items:
        name = name or names.get(code, "")
        if not name:
            try:
                name = json.loads(_get(f"https://m.stock.naver.com/api/stock/{code}/basic", timeout=5)
                                  ).get("stockName", "") or ""
            except Exception:
                name = ""
        out.append((code, name))
    return out


if __name__ == "__main__":
    sys.exit(main())
