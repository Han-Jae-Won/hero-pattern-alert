"""눌림목 검색기 웹 서버 (집 PC 에서 실행). 휴대폰 앱·브라우저가 여기에 접속한다.

  webapp_server.bat                 실행 (처음이면 필요한 라이브러리 설치)
  python -m webapp.server           같은 것 (저장소 폴더에서)
  python -m webapp.server --token   접속 토큰만 다시 보기

config.yaml (없으면 기본값)
  webapp:
    port: 8770        # 받을 포트
    host: 0.0.0.0     # 127.0.0.1 로 두면 이 PC 에서만

API (모든 /api 요청에 X-Token 헤더 필요, 응답 JSON)
  GET  /api/ping                      연결 확인 + 기본 조건
  GET  /api/pullback?day=&surge_pct=..  눌림목 조회 (조건을 안 주면 config 의 stock_db.pullback)
  GET  /api/ma5?day=&hold=..          5일선 지지 조회 (기본 조건은 webapp/picks/ma5.py 의 PARAMS)
  GET  /api/check?q=이름·코드            종목 하나가 눌림목인지·5일선 지지인지 (조건은 두 조회와 같은 이름)
  GET  /api/analyze/{code}            종목 분석 (주목도, 테마·트렌드, 뉴스, 재무)
  POST /api/signals {"items":[{"code","name"}]}   순위에 넣는 주목도·테마·뉴스·재무 (60종목까지)
  GET  /api/chart/{code}?count=120&surge_day=   캔들·거래량·OBV·눌림 구간 (mode=ma5 면 5일선 지지)
  POST /api/fixed {"items":[{"code","name"}]}   관심종목(fixed_stocks) 등록
  POST /api/cache/clear               받아 둔 KRX 시세 지우기
  GET  /api/backtest?day=&mode=&horizon=   그날 추천 종목의 뒤 성적 (하루치, 조건은 조회와 같은 이름)
  POST /api/state {"stars","memos"}   찜·메모를 서버 것과 합쳐 돌려줌
  POST /api/journal {"trades"}        매매 일지를 서버 것과 합쳐 돌려줌
  GET  /api/daily                     마지막 장 마감 자동 조회 결과 (오늘의 3종목 top3 포함)
  POST /api/top3                      마지막 자동 조회 결과에 오늘의 3종목이 없으면 지금 골라 저장
  GET  /api/record                    추천 성적표
  GET  /api/market                    코스피·코스닥 흐름
  POST /api/notify/test               알림 채널로 시험 글 보내기
  GET  /api/cron/daily                장 마감 자동 조회 (Vercel 예약 실행, X-Token 대신 CRON_SECRET)
  GET  /api/cron/watch                장중 찜 종목 확인 (위와 같음)
화면은 / (webapp/static) 에서 제공.
"""
from __future__ import annotations

import argparse
import hmac
import json
import logging
import os
import secrets
import socket
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi import Body, Depends, FastAPI, Header, HTTPException, Query, Request, Response  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402

from stock_db import SurgeError  # noqa: E402
from webapp import alerts, analyze, chart as chart_data, core, daily, market, signals, store  # noqa: E402
from webapp.picks import backtest, check, ma5, pullback as pb_pick, record, top3  # noqa: E402

STATIC = Path(__file__).resolve().parent / "static"
TOKEN_FILE = ROOT / "captures" / "webapp.json"


def get_token() -> str:
    """접속 토큰 (captures/webapp.json, 처음 실행 때 만듦)."""
    try:
        t = json.loads(TOKEN_FILE.read_text(encoding="utf-8")).get("token")
        if t:
            return t
    except Exception:
        pass
    t = secrets.token_urlsafe(18)
    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    TOKEN_FILE.write_text(json.dumps({"token": t}, ensure_ascii=False, indent=1), encoding="utf-8")
    return t


ON_VERCEL = bool(os.environ.get("VERCEL"))
# Vercel: 토큰과 KRX 계정은 프로젝트 환경변수 (WEBAPP_TOKEN, KRX_ID, KRX_PW). 집 PC: captures/webapp.json
TOKEN = os.environ.get("WEBAPP_TOKEN", "")
if ON_VERCEL:
    core.CACHE_DIR = Path("/tmp/webapp_cache")     # Vercel 은 /tmp 만 쓸 수 있음 (인스턴스가 살아 있는 동안만)
# KRX 로그인·캐시 설치는 처음 눌림목을 조회할 때 (core.ensure_krx). 서버 시작이 빨라진다.


def need_token(x_token: str = Header(default="")):
    if not TOKEN or not hmac.compare_digest(x_token.encode(), TOKEN.encode()):
        raise HTTPException(401, "토큰이 맞지 않습니다 (앱 설정의 토큰을 서버 창에 나온 값으로)")


app = FastAPI(title="눌림목 검색기", docs_url=None, redoc_url=None)
# 앱(APK) 안의 화면은 출처가 http://localhost 라서 다른 출처 요청을 허용 (토큰으로 보호)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET", "POST"],
                   allow_headers=["X-Token", "Content-Type"])


@app.exception_handler(SurgeError)
async def _surge_err(_req: Request, e: SurgeError):
    return JSONResponse({"detail": str(e)}, status_code=502)


@app.exception_handler(Exception)
async def _any_err(_req: Request, e: Exception):
    logging.exception("처리 실패")
    return JSONResponse({"detail": f"서버 오류: {type(e).__name__}: {e}"}, status_code=500)


@app.get("/api/ping", dependencies=[Depends(need_token)])
def ping():
    cfg = core.load_cfg()
    return {"ok": True, "defaults": pb_pick.defaults(cfg), "defaults_ma5": ma5.defaults(cfg),
            "markets": core.markets(cfg),
            "server": "vercel" if ON_VERCEL else "pc", "features": {"fixed": not ON_VERCEL, "sync": store.available(),
                                                                      "notify": [n for n, _ in alerts.channels(cfg)]}}


@app.get("/api/pullback", dependencies=[Depends(need_token)])
def pullback(day: str | None = None, days: int | None = None, surge_pct: float | None = None,
             drop_min: float | None = None, drop_max: float | None = None, keep_base: bool | None = None,
             min_days_after: int | None = None, max_days_after: int | None = None,
             vol_mult: float | None = None, vol_dry: float | None = None, obv_keep: float | None = None,
             obv_slope: bool | None = None):
    over = dict(days=days, surge_pct=surge_pct, drop_min=drop_min, drop_max=drop_max, keep_base=keep_base,
                min_days_after=min_days_after, max_days_after=max_days_after, vol_mult=vol_mult,
                vol_dry=vol_dry, obv_keep=obv_keep, obv_slope=obv_slope)
    try:
        return pb_pick.search(core.load_cfg(), day or None, over)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/ma5", dependencies=[Depends(need_token)])
def ma5_support(day: str | None = None, hold: int | None = None, rise_days: int | None = None,
                gap_max: float | None = None, touch_min: int | None = None, max_day: float | None = None,
                vol_max: float | None = None, value_min: float | None = None,
                above_ma20: bool | None = None, obv_sig: bool | None = None):
    over = dict(hold=hold, rise_days=rise_days, gap_max=gap_max, touch_min=touch_min, max_day=max_day,
                vol_max=vol_max, value_min=value_min, above_ma20=above_ma20, obv_sig=obv_sig)
    try:
        return ma5.search(core.load_cfg(), day or None, over)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/chart/{code}", dependencies=[Depends(need_token)])
def chart(response: Response, code: str, count: int = Query(120, ge=30, le=500), surge_day: str | None = None,
          surge_pct: float | None = None, days: int | None = None,
          drop_min: float | None = None, drop_max: float | None = None, name: str | None = None,
          fresh: bool = False, mode: str = Query("pb", pattern="^(pb|ma5)$")):
    over = dict(surge_pct=surge_pct, days=days, drop_min=drop_min, drop_max=drop_max)
    try:
        d = chart_data.build(code, core.load_cfg(), count, surge_day or None, over, name=name, fresh=fresh, mode=mode)
        response.headers["Cache-Control"] = "no-store" if fresh else "private, max-age=300"
        return d
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/fixed", dependencies=[Depends(need_token)])
def fixed(items: list[dict] = Body(..., embed=True)):
    if ON_VERCEL:
        raise HTTPException(501, "관심종목 등록은 집 PC 서버에서만 됩니다 (알림 프로그램의 DB 가 PC 에 있음)")
    try:
        new, old = core.add_fixed(core.load_cfg(), items)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"added": new, "existing": old}


def _conds(req: Request, kinds: dict) -> dict:
    """주소의 조건 값을 기본값과 같은 자료형으로 (숫자가 아니면 ValueError)."""
    over = {}
    for k, v in kinds.items():
        s = req.query_params.get(k)
        if s:
            over[k] = s.lower() == "true" if isinstance(v, bool) else type(v)(s)
    return over


@app.get("/api/check", dependencies=[Depends(need_token)])
def check_one(req: Request, q: str = Query(max_length=40)):
    try:
        return check.run(q, core.load_cfg(), _conds(req, {**pb_pick.defaults({}), **ma5.PARAMS}))
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/find", dependencies=[Depends(need_token)])
def find_stock(q: str = Query(max_length=40)):
    """종목명이나 코드 → 종목 후보 (매매 일지에 직접 적을 때). 시세는 받지 않아 빠르다."""
    cfg = core.load_cfg()
    try:
        found = check.find(q, cfg)
    except ValueError as e:
        raise HTTPException(400, str(e))
    items = [{"code": x["code"], "name": x["name"] or core.stock_name(x["code"], cfg)} for x in found]
    return {"items": [x for x in items if x["name"]]}


@app.get("/api/analyze/{code}", dependencies=[Depends(need_token)])
def analyze_one(req: Request, code: str, name: str = Query(default="", max_length=40)):
    try:
        return analyze.run(code, core.load_cfg(), name, req.headers)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/signals", dependencies=[Depends(need_token)])
def signals_of(req: Request, items: list[dict] = Body(..., embed=True)):
    return {"sigs": signals.load(items, core.load_cfg(), req.headers)}


@app.get("/api/backtest", dependencies=[Depends(need_token)])
def backtest_day(req: Request, day: str, mode: str = Query("pb", pattern="^(pb|ma5)$"), horizon: int = backtest.HORIZON):
    try:
        over = _conds(req, ma5.PARAMS if mode == "ma5" else pb_pick.defaults({}))
        return backtest.run_day(core.load_cfg(), mode, day, horizon, over)
    except ValueError as e:
        raise HTTPException(400, str(e))


def need_store():
    if not store.available():
        raise HTTPException(501, "서버에 저장소가 연결돼 있지 않습니다")


@app.post("/api/state", dependencies=[Depends(need_token), Depends(need_store)])
def state(req: Request, doc: dict = Body(...)):
    return store.sync_state(doc, req.headers)


@app.get("/api/daily", dependencies=[Depends(need_token), Depends(need_store)])
def daily_last(req: Request):
    docs = store.load_many(["daily", "cron"], req.headers)
    return {**(daily.only_picked(docs["daily"], core.load_cfg()) or {}), "run": docs["cron"]}


@app.post("/api/journal", dependencies=[Depends(need_token), Depends(need_store)])
def journal(req: Request, doc: dict = Body(...)):
    return store.sync_journal(doc, req.headers)


@app.post("/api/top3", dependencies=[Depends(need_token), Depends(need_store)])
def top3_now(req: Request):
    cfg = core.load_cfg()
    doc = daily.only_picked(store.load("daily", req.headers), cfg)
    if not doc:
        return {"day": None, "top3": None}
    if not doc.get("top3") or doc["top3"].get("error"):
        doc["top3"] = top3.build(cfg, doc, req.headers)
        now = store.load("daily", req.headers)       # 고르는 사이 자동 조회가 새 결과를 저장했으면 덮지 않음
        if now and now["day"] == doc["day"]:
            store.save("daily", {**now, "top3": doc["top3"]}, req.headers)
    return {"day": doc["day"], "top3": doc["top3"]}


@app.get("/api/record", dependencies=[Depends(need_token), Depends(need_store)])
def record_report(req: Request):
    cfg = core.load_cfg()
    docs = store.load_many(["record", "daily"], req.headers)
    doc, last = docs["record"] or record.new_doc(), daily.only_picked(docs["daily"], cfg)
    if last and last["day"] not in doc["days"]:      # 아직 적지 않은 마지막 조회 결과도 같이 보여 줌 (저장은 다음 자동 조회 때)
        record.add_day(doc, last, market.load(cfg))
    doc = {**doc, "items": [e for e in doc["items"] if e["market"] in core.markets(cfg)]}     # 기록은 남겨 두고 보여 주지만 않음
    return {**record.report(doc), "error": (last or {}).get("record_error")}


@app.get("/api/market", dependencies=[Depends(need_token)])
def market_now():
    return market.overview(core.load_cfg())


@app.post("/api/notify/test", dependencies=[Depends(need_token)])
def notify_test():
    return alerts.send(core.load_cfg(), "[눌림목 검색기] 알림 시험입니다. 평일 장 마감 뒤 조회 결과를 여기로 보냅니다.")


def need_cron(authorization: str = Header(default="")):
    secret = os.environ.get("CRON_SECRET", "")
    if not secret or not hmac.compare_digest(authorization.encode(), f"Bearer {secret}".encode()):
        raise HTTPException(401, "예약 실행 전용입니다")


@app.get("/api/cron/daily", include_in_schema=False)
def cron_daily(req: Request, _=Depends(need_cron)):
    return daily.run(core.load_cfg(), req.headers)


@app.get("/api/cron/watch", include_in_schema=False)
def cron_watch(req: Request, _=Depends(need_cron)):
    return alerts.watch(core.load_cfg(), req.headers)


@app.post("/api/cache/clear", dependencies=[Depends(need_token)])
def cache_clear():
    return {"removed": core.clear_cache()}


@app.get("/api/quick-token", include_in_schema=False)
def quick_token():
    """설정 창 제목을 누르면 토큰을 자동으로 넣어 주는 기능 (혼자 쓰는 서버라서).
    이 주소를 아는 사람은 토큰을 얻을 수 있으니, 막으려면 이 함수를 지운다."""
    return JSONResponse({"token": TOKEN}, headers={"Cache-Control": "no-store"})


app.mount("/", StaticFiles(directory=STATIC, html=True), name="static")


def addresses() -> list[str]:
    """이 PC 의 IP (Tailscale 은 100.x.x.x)."""
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except Exception:
        pass
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ips.add(s.getsockname()[0])
    except Exception:
        pass
    ips.discard("127.0.0.1")
    return sorted(ips, key=lambda ip: (not ip.startswith("100."), ip))


def main(argv=None) -> int:
    global TOKEN
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="눌림목 검색기 웹 서버")
    ap.add_argument("--port", type=int)
    ap.add_argument("--host")
    ap.add_argument("--token", action="store_true", help="접속 토큰만 보여 주고 끝")
    ap.add_argument("--new-token", action="store_true", help="토큰을 새로 만들기 (예전 토큰은 못 씀)")
    ap.add_argument("--show-port", action="store_true", help="쓸 포트만 보여 주고 끝 (webapp_setup.bat 용)")
    a = ap.parse_args(argv)
    cfg = core.load_cfg()
    w = core.wcfg(cfg)
    port = int(a.port or w.get("port") or 8770)
    if a.show_port:
        print(port)
        return 0
    if a.new_token:
        TOKEN_FILE.unlink(missing_ok=True)
    TOKEN = get_token()
    if a.token or a.new_token:
        print(TOKEN)
        return 0
    host = str(a.host or w.get("host") or "0.0.0.0")
    cache = core.install_cache(cfg)
    print("=" * 60)
    print(" 눌림목 검색기 서버")
    print("=" * 60)
    for ip in addresses():
        tag = "  ← Tailscale (휴대폰 앱에 이 주소)" if ip.startswith("100.") else ""
        print(f"  주소   http://{ip}:{port}{tag}")
    print(f"  이 PC  http://127.0.0.1:{port}")
    print(f"  토큰   {TOKEN}")
    print(f"  KRX 시세 캐시 {'켬' if cache else '끔 (pykrx 없음)'}: {core.CACHE_DIR}")
    print("  끄려면 이 창을 닫거나 Ctrl+C")
    print("=" * 60)
    import uvicorn
    uvicorn.run(app, host=host, port=port, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
