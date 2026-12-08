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
  python stock_db.py add 2026-12-08 006920 065440:이루온   직접 등록 (이름은 '코드:이름', 생략 가능)
  python stock_db.py remove 2026-12-08 006920      지우기 (코드 없이 날짜만 주면 그날 전부)
  python stock_db.py copy 2026-12-05 2026-12-08    그날 종목을 다른 날짜로 복사
  python stock_db.py fixed                          고정 종목 보기 (날짜와 관계없이 매일, 종목 출처 fixed)
  python stock_db.py fixed add 006920 065440:이루온  고정 종목 추가 / fixed remove 006920 지우기

급등 조회는 네이버 증권 상승 종목 (오늘만, 장중이면 지금 기준, 키 필요 없음).
지난 날짜 종목은 직접 골라 등록하거나(add), 다른 날짜에서 복사(copy)합니다.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sqlite3
import sys
import urllib.request
from pathlib import Path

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
-- 고정 종목: 날짜와 관계없이 매일 판정 (종목 출처 fixed)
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
                if isinstance(it, dict):
                    code, name, pct, mk = it.get("code"), it.get("name", ""), it.get("pct"), it.get("market", "")
                else:
                    code, name = it[0], (it[1] if len(it) > 1 else "")
                    pct, mk = None, ""
                code = norm_code(code)
                if not re.fullmatch(r"[0-9A-Z]{6}", code):
                    raise ValueError(f"종목코드는 6자리: {code}")
                cur = c.execute("INSERT OR IGNORE INTO stocks (day, code, name, how, ref_day, pct, market, memo, "
                                "created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                                (day, code, name or "", how, ref_day, pct, mk, memo, now))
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

    # ---- 고정 종목 (날짜 무관)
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
        raise SurgeError("급등 조회는 오늘만 됩니다 (네이버). 지난 날짜는 종목을 직접 골라 등록하세요")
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
                        out[code] = dict(code=code, name=s.get("stockName", ""), pct=pct, market=mk)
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
        raise SurgeError(f"네이버 조회 실패: {first} / {e}")


def find_surge(day: str, cfg: dict | None = None, min_pct: float | None = None,
               source: str | None = None) -> tuple[list[dict], str]:
    """그날 min_pct% 이상 오른 종목 [(code,name,pct,market)], 쓴 출처. 지금은 네이버(오늘만)."""
    sc = scfg(cfg)
    pct = float(min_pct if min_pct is not None else (sc.get("surge_pct") or 15))
    return [x for x in surge_naver(norm_day(day), pct, cfg) if not _skip(x, sc)], "naver"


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
    """stock_source 값 → {'condition','watchlist','db','fixed'}. both = condition+watchlist. 'condition,db' 처럼 합칠 수 있음."""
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


def db_items(cfg: dict | None, src: set, day: str | None = None) -> list[tuple[str, str]]:
    """종목 출처 중 DB 쪽(db = 그 날짜 등록 종목, fixed = 고정 종목)을 합친 목록 (겹치면 한 번)."""
    out, seen = [], set()
    for code, name in (items_for_day(cfg, day) if "db" in src else []) + (fixed_items(cfg) if "fixed" in src else []):
        if code not in seen:
            seen.add(code)
            out.append((code, name))
    return out


# ------------------------------------------------------------------ CLI
def _print_rows(db: StockDB, day: str):
    rows = db.rows(day)
    print(f"{norm_day(day)} 등록 종목 {len(rows)}개 ({db.path})")
    for r in rows:
        extra = f"  {r['pct']:+.1f}% ({r['ref_day']})" if r["pct"] is not None else ""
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
    p.add_argument("day", nargs="?")
    p.add_argument("--pct", type=float)
    p.add_argument("--add", action="store_true", help="조회한 종목을 등록")
    p.add_argument("--to", help="등록할 날짜 (기본 = 조회 날짜, 'next' = 다음 평일)")
    p.add_argument("--replace", action="store_true", help="등록할 날짜의 기존 종목을 먼저 지움")
    p = sub.add_parser("add")
    p.add_argument("day")
    p.add_argument("codes", nargs="+", help="006920 또는 006920:모헨즈")
    p = sub.add_parser("remove")
    p.add_argument("day")
    p.add_argument("codes", nargs="*")
    p = sub.add_parser("fixed", help="고정 종목 (날짜 무관): fixed / fixed add 006920 / fixed remove 006920")
    p.add_argument("action", nargs="?", choices=["list", "add", "remove"], default="list")
    p.add_argument("codes", nargs="*")
    p = sub.add_parser("copy")
    p.add_argument("src")
    p.add_argument("dst")
    a = ap.parse_args(argv)
    db = StockDB.from_config(cfg)
    try:
        if a.cmd in (None, "list"):
            _print_rows(db, getattr(a, "day", None))
        elif a.cmd == "days":
            for d, n in db.days():
                print(f"  {d}  {n}종목")
        elif a.cmd == "surge":
            day = norm_day(a.day)
            lst, used = find_surge(day, cfg, a.pct)
            pct = a.pct if a.pct is not None else float(scfg(cfg).get("surge_pct") or 15)
            print(f"{day} {pct:g}% 이상 급등 {len(lst)}종목 (출처 {used})")
            for x in lst:
                print(f"  {x['code']} {x['name']:12s} {x['pct']:+.2f}%  {x.get('market', '')}")
            if a.add:
                to = (next_weekday(dt.date.fromisoformat(day)).isoformat() if str(a.to).lower() == "next"
                      else norm_day(a.to) if a.to else day)
                if a.replace:
                    print(f"  {to} 기존 {db.remove(to)}종목 지움")
                n, o = db.add(to, lst, how="surge", ref_day=day)
                print(f"→ {to} 판정 종목으로 등록: 새로 {n}, 이미 있음 {o}")
        elif a.cmd == "add":
            items = fill_names([tuple((c.split(":", 1) + [""])[:2]) for c in a.codes], db)
            n, o = db.add(a.day, items)
            print(f"{norm_day(a.day)} 등록: 새로 {n}, 이미 있음 {o}")
            _print_rows(db, a.day)
        elif a.cmd == "remove":
            print(f"{norm_day(a.day)} {db.remove(a.day, a.codes)}종목 지움")
        elif a.cmd == "fixed":
            if a.action == "add":
                n, o = db.fixed_add(fill_names([tuple((c.split(":", 1) + [""])[:2]) for c in a.codes], db))
                print(f"고정 종목 등록: 새로 {n}, 이미 있음 {o}")
            elif a.action == "remove":
                if not a.codes:
                    print("지울 종목코드를 주세요 (전부 지우기는 제어판에서)")
                    return 1
                print(f"고정 종목 {db.fixed_remove(a.codes)}개 지움")
            rows = db.fixed_rows()
            print(f"고정 종목 {len(rows)}개 (날짜와 관계없이 매일, 종목 출처에 fixed)")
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
