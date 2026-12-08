"""알림 기록 DB (SQLite, 추가 설치 없음): captures/alerts.db

한 패턴 = 한 행, 컬럼은 봉별(bar1_time, bar1_price, … bar6_image).
1봉째 알림 때 INSERT, 2~6봉째 알림 때 같은 행의 그 봉 컬럼을 UPDATE.
(프로그램을 중간에 켜서 2봉째부터 시작한 패턴은 그때 INSERT)

  python alert_db.py            오늘 기록 보기  (db_view.bat)
  python alert_db.py 2026-12-07  그날 기록
  python alert_db.py --csv      전체를 captures/alerts_db.csv 로 내보내기 (엑셀용)
  python alert_db.py --test     시험 알림 DB(captures/alerts_test.db, test_run·full_test 가 보낸 [시험] 알림) 보기
                                (--test --csv 는 captures/alerts_test_db.csv)
"""
from __future__ import annotations

import csv
import datetime as dt
import sqlite3
import sys
from pathlib import Path

BARS = 6
BAR_COLS = [("time", "TEXT"),        # 그 봉 시각 HHMM
            ("price", "INTEGER"),    # 현재가
            ("pct", "REAL"),         # 등락률 % (전일 대비)
            ("surge", "REAL"),       # 패턴 시점 대비 상승률 %
            ("score", "REAL"),       # 판정 점수
            ("sent_at", "TEXT"),     # 알림 보낸 시각
            ("image", "TEXT")]       # 알림 그림 경로

SCHEMA = (
    "CREATE TABLE IF NOT EXISTS alerts (\n"
    "    id INTEGER PRIMARY KEY AUTOINCREMENT,\n"
    "    day TEXT NOT NULL,            -- 2026-12-07\n"
    "    code TEXT NOT NULL,           -- 종목코드\n"
    "    name TEXT,                    -- 종목명\n"
    "    pattern_time TEXT NOT NULL,   -- 패턴 봉 시각 HHMM\n"
    "    last_bar_no INTEGER,          -- 마지막으로 알림 보낸 봉 (1~6)\n"
    "    channels TEXT,                -- 보낸 곳\n"
    + "".join(f"    bar{n}_{c} {t},\n" for n in range(1, BARS + 1) for c, t in BAR_COLS)
    + "    created_at TEXT, updated_at TEXT,\n"
    "    UNIQUE(day, code, pattern_time)\n);\n")


def add_minutes(hhmm: str, minutes: int) -> str:
    """'0950' + 20 → '1010'."""
    h, m = int(str(hhmm)[:2]), int(str(hhmm)[2:4])
    t = h * 60 + m + int(minutes)
    return f"{t // 60:02d}{t % 60:02d}"


def db_paths(cfg: dict | None) -> tuple[Path, Path]:
    """(운영 알림 DB, 시험 알림 DB) 경로. 시험 알림은 운영과 섞이지 않게 다른 파일."""
    base = Path(__file__).resolve().parent
    d = (cfg or {}).get("db") or {}
    return (base / str(d.get("path") or "captures/alerts.db"),
            base / str(d.get("test_path") or "captures/alerts_test.db"))


def _num(v, cast):
    try:
        return cast(v) if v not in ("", None) else None
    except (TypeError, ValueError):
        return None


class AlertDB:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._con() as c:
            c.executescript(SCHEMA)

    def _con(self):
        return sqlite3.connect(self.path, timeout=10)

    def record(self, *, day: str, code: str, name: str, pattern_time: str, bar: str, bar_no: int,
               score=None, price=None, pct=None, surge_pct=None, channels: str = "", image: str = "") -> str:
        """패턴 하나 = 한 행, 봉별 컬럼(bar1_~bar6_). 1봉째 = INSERT, 2~6봉째 = 그 봉 컬럼만 UPDATE
        (프로그램을 중간에 켜서 2봉째부터 시작한 패턴은 그때 INSERT). 'insert'/'update' 반환."""
        n = int(bar_no)
        if not 1 <= n <= BARS:
            raise ValueError(f"bar_no {n} 은 1~{BARS} 이어야 합니다")
        now = dt.datetime.now().isoformat(timespec="seconds")
        vals = {f"bar{n}_time": bar, f"bar{n}_price": _num(price, int), f"bar{n}_pct": _num(pct, float),
                f"bar{n}_surge": _num(surge_pct, float), f"bar{n}_score": _num(score, float),
                f"bar{n}_sent_at": now, f"bar{n}_image": image}
        with self._con() as c:
            row = c.execute("SELECT id FROM alerts WHERE day=? AND code=? AND pattern_time=?",
                            (day, code, pattern_time)).fetchone()
            if row is None:
                cols = ["day", "code", "name", "pattern_time", "last_bar_no", "channels", "created_at", "updated_at"]
                v = [day, code, name, pattern_time, n, channels, now, now]
                cols += list(vals)
                v += list(vals.values())
                c.execute(f"INSERT INTO alerts ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", v)
                return "insert"
            sets = ", ".join(f"{k}=?" for k in vals)
            c.execute(f"UPDATE alerts SET {sets}, last_bar_no=MAX(COALESCE(last_bar_no, 0), ?), channels=?, "
                      f"name=COALESCE(NULLIF(?, ''), name), updated_at=? WHERE id=?",
                      list(vals.values()) + [n, channels, name, now, row[0]])
            return "update"

    def rows(self, day: str | None = None) -> list[sqlite3.Row]:
        with self._con() as c:
            c.row_factory = sqlite3.Row
            if day:
                return c.execute("SELECT * FROM alerts WHERE day=? ORDER BY id", (day,)).fetchall()
            return c.execute("SELECT * FROM alerts ORDER BY id").fetchall()


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    base = Path(__file__).resolve().parent
    try:
        from capture import load_config
        cfg = load_config(base / "config.yaml") or {}
    except Exception:
        cfg = {}
    test = "--test" in argv
    argv = [x for x in argv if x != "--test"]
    db = AlertDB(db_paths(cfg)[1 if test else 0])
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    if "--csv" in argv:
        rows = db.rows()
        out = base / "captures" / ("alerts_test_db.csv" if test else "alerts_db.csv")
        with open(out, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            if rows:
                w.writerow(rows[0].keys())
                w.writerows([tuple(r) for r in rows])
        print(f"{len(rows)}행 → {out}")
        return 0
    day = argv[0] if argv else dt.date.today().isoformat()
    rows = db.rows(day)
    print(f"{day} {'시험 ' if test else ''}알림 기록 {len(rows)}건 ({db.path})")
    for r in rows:
        bars = []
        for n in range(1, BARS + 1):
            if r[f"bar{n}_time"]:
                sg = r[f"bar{n}_surge"]
                bars.append(f"{n}봉 {r[f'bar{n}_time']} {r[f'bar{n}_price'] or '-'}"
                            + (f"({sg:+.1f}%)" if sg is not None else ""))
        print(f"  {r['code']} {r['name'] or '':10s} 패턴 {r['pattern_time']}: " + " | ".join(bars))
    return 0


if __name__ == "__main__":
    sys.exit(main())
