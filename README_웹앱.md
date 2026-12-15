# 눌림목 검색기 웹앱 (휴대폰 앱 + 브라우저)

집 PC 에서 서버를 켜 두면, 휴대폰 앱(APK)이나 브라우저에서 눌림목 종목을 조회하고 차트를 볼 수 있습니다.
눌림목 판정은 제어판 [눌림목 조회] 와 같은 `stock_db.find_pullback` 을 그대로 씁니다 (같은 조건이면 같은 결과).

```text
[휴대폰 앱] ──Tailscale(내 기기끼리만)──▶ [집 PC: webapp_server.bat] ──▶ KRX(pykrx) · 네이버 차트
```

## 화면

- **목록**: 기준일과 조건(급등 %, 하락 폭, 경과일, 거래량·OBV)을 넣고 [눌림목 조회]. 종목 카드에 급등일, 고가 대비 하락률, 거래량 배수, OBV 유지율이 나옵니다.
  [전부 관심종목 등록] 은 `fixed_stocks` 에 넣어 알림 프로그램이 매일 판정하게 합니다.
- **차트**: 종목을 누르면 PC 브라우저에서는 새 창, 휴대폰·앱에서는 전체 화면으로 열립니다.
  - 캔들 (상승 빨강, 하락 파랑, **급등일 주황**), 급등일 ▲·고점 ▼·현재 ● 표시
  - 가로선: 고점, 눌림 상단·하단(고가 대비 하락 최소·최대 %), 급등 전 종가
  - 거래량 (급등일 주황, 조정 기간은 흐리게 = 거래량이 줄었는지 확인)
  - OBV (급등일 점)
  - 3M / 6M / 1Y 기간 버튼

## 0. Vercel 서버 (기본, PC 필요 없음)

서버가 Vercel(서울 리전)에 올라가 있어서 PC 를 켜 두거나 Tailscale 을 설정하지 않아도 됩니다.

- 주소: <https://pullback-finder.vercel.app> (앱에는 기본으로 들어가 있음, 토큰만 입력)
- Vercel 프로젝트 `pullback-finder` → Settings → Environment Variables
  - `WEBAPP_TOKEN` 접속 토큰 (앱 ⚙ 에 같은 값)
  - `KRX_ID`, `KRX_PW` KRX 정보데이터시스템 계정 (눌림목 조회에 필요). 넣은 뒤 Deployments 에서 Redeploy
- main 에 올리면 자동 배포됩니다.
- Vercel 에서는 **관심종목 등록이 안 됩니다** (알림 프로그램 DB 가 집 PC 에 있음). 버튼도 숨겨집니다.
- KRX 시세 캐시는 서버 인스턴스가 살아 있는 동안만 유지되어, 한동안 안 쓰다가 조회하면 처음처럼 30초쯤 걸립니다.

아래 1~2 는 집 PC 에서 서버를 돌릴 때만 필요합니다.

## 1. 집 PC 준비 (한 번)

1. KRX 계정이 저장돼 있어야 합니다 (`krx_login.bat`, 제어판 눌림목 조회와 같음).
2. `webapp_setup.bat` 을 **마우스 오른쪽 버튼 → 관리자 권한으로 실행**
   - 필요한 라이브러리 설치 (fastapi, uvicorn)
   - Windows 방화벽에 8770 포트 열기
   - 로그인할 때 서버 자동 시작 (작업 스케줄러 `PullbackFinderWeb`)
   - 마지막에 **접속 토큰**을 보여 줍니다
3. 지금 바로 켜려면 `webapp_server.bat`. 창에 주소와 토큰이 나옵니다.

```text
  주소   http://100.101.102.103:8770  ← Tailscale (휴대폰 앱에 이 주소)
  토큰   Ab3k...
```

- 토큰은 `captures/webapp.json` 에 저장됩니다. 다시 보기: `webapp_server.bat --token`, 새로 만들기: `webapp_server.bat --new-token`
- 포트 바꾸기: `config.yaml` 의 `webapp.port` (바꾼 뒤 `webapp_setup.bat` 다시 실행)
- PC 가 절전 모드로 들어가면 접속이 안 됩니다. 전원 옵션에서 절전을 끄거나 길게 두세요.

## 2. Tailscale (휴대폰 → 집 PC 연결)

공유기 포트를 열지 않고, 내 기기끼리만 연결됩니다. 개인 사용은 무료입니다.

1. 집 PC: <https://tailscale.com/download> 에서 Windows 용 설치 → 로그인
2. 휴대폰: Play 스토어에서 **Tailscale** 설치 → **같은 계정**으로 로그인 → 연결 켜기
3. PC 의 Tailscale 주소(100.x.x.x)는 서버 창이나 Tailscale 아이콘에서 확인

## 3. APK 받기

1. GitHub 저장소 → **Actions** 탭 → **Android APK** → **Run workflow**
   (`webapp/static` 이나 `app/` 이 바뀌어 main 에 올라가면 자동으로도 만들어집니다)
2. 끝나면 실행 화면 아래 **Artifacts → pullback-finder-apk** 를 받아 압축을 풀면 `pullback-finder.apk`
3. 휴대폰에서 APK 열기 → "출처를 알 수 없는 앱 설치" 허용 → 설치

새 버전으로 덮어 설치가 안 되면 (서명 키가 바뀐 경우) 앱을 지우고 다시 설치하세요. 서버 주소와 토큰만 다시 넣으면 됩니다.
항상 덮어 설치되게 하려면 키를 만들어 저장소 Secrets 에 넣습니다 (`.github/workflows/android-apk.yml` 맨 위 설명).

## 4. 앱 첫 실행

⚙ 설정에 **토큰**을 넣고 (집 PC 서버를 쓸 때는 **서버 주소** `http://100.x.x.x:8770` 도) [연결 확인] → [저장].

PC 에서는 브라우저로 `http://127.0.0.1:8770` 을 열면 같은 화면이 나옵니다 (⚙ 에 토큰만 넣으면 됨).

## 속도

- 첫 조회는 KRX 에서 15거래일 × 2시장 시세를 받아야 해서 오래 걸립니다. 4개씩 동시에 받아서 예전(30초쯤)보다 몇 배 빠릅니다.
- 받은 시세는 메모리와 `captures/webapp_cache/` 에 남아서, 조건만 바꿔 다시 조회하면 바로 끝납니다.
  오늘 시세는 오후 4시 이후에 저장합니다 (장중에는 5분마다 새로 받음).
- 같은 조건을 10분 안에 다시 누르면 바로 보여 줍니다.
- KRX 로그인은 처음 조회할 때 합니다. 그래서 서버가 쉬다가 깨어날 때 화면·차트가 KRX 로그인을 기다리지 않습니다.
- Vercel 에서는 화면 파일(webapp/static)을 함수 대신 CDN 이 바로 줍니다 (`pyproject.toml` 의 `tool.vercel.fastapi.static`).
- 차트는 1년치를 한 번 받아 두고 3M·6M·1Y 는 보이는 범위만 바꿉니다. 같은 종목 차트는 5분 동안 휴대폰에 남고, 다음 종목 차트는 미리 받아 둡니다.

## 추천 매수가 (차트 화면 위쪽)

급등 전날 종가 → 급등 뒤 고점까지 오른 폭을 기준으로 잡습니다 (호가 단위로 내림).

| 값 | 기준 |
|---|---|
| 1차 매수 | 오른 폭의 38.2% 되돌림 |
| 2차 매수 | 오른 폭의 50% 되돌림 |
| 손절 | 급등 전날 종가 (깨면 급등분을 다 반납 = 눌림목 조건 깨짐) |
| 목표 | 급등 뒤 고점 |

지금 값이 어디에 있는지(1차까지 남은 %, 매수 구간, 손절가 근처, 이탈)도 보여 줍니다. 참고용이며 투자 판단은 직접 하세요.
비율은 `webapp/core.py` 의 `BUY1`, `BUY2` 로 바꿀 수 있습니다.

## 편의 기능

- 조회 중 걸린 시간 표시, [취소] 버튼, 실패하면 [다시 조회]
- 결과 찾기(종목명·코드)와 정렬 (최근 급등, 급등률, 하락 폭, 거래량 배수, OBV 유지율). 정렬은 기억합니다.
- 차트를 본 종목은 목록에서 흐리게 "봄" 표시
- 차트 화면 ‹ › (PC 는 ← → 키) 로 목록의 이전·다음 종목. PC 브라우저에서는 차트 창 하나를 다시 씀
- 차트에 손가락·마우스를 대면 그날 시가·고가·저가·종가·등락률·거래량·OBV 표시
- 이동평균선 5일·20일 (켜고 끄기), 눌림 범위 선 (기본 끔)
- 앱을 열면 지난번 조건과 결과를 서버 응답을 기다리지 않고 바로 보여 줌

## 파일

| 파일 | 하는 일 |
|---|---|
| `webapp/server.py` | 웹 서버 (FastAPI). API 와 화면 제공, 토큰 확인 |
| `webapp/core.py` | KRX 시세 캐시, 눌림목 조회(`stock_db.find_pullback`), 차트 자료(네이버 일봉, 안 되면 KRX), OBV·눌림 구간 계산 |
| `webapp/static/` | 화면 (목록 `index.html`, 차트 `chart.html`). 차트 라이브러리 TradingView Lightweight Charts 5.4 포함 |
| `app/` | 안드로이드 앱 설정 (Capacitor). `webapp/static` 을 앱 안에 넣음 |
| `.github/workflows/android-apk.yml` | APK 자동 빌드 |
| `webapp_server.bat` / `webapp_setup.bat` | 서버 실행 / 처음 설정 |

## API (토큰은 `X-Token` 헤더)

| 요청 | 내용 |
|---|---|
| `GET /api/ping` | 연결 확인, 기본 조건 |
| `GET /api/pullback?day=2026-12-14&surge_pct=15&drop_min=5…` | 눌림목 조회. 안 준 조건은 `config.yaml` 의 `stock_db.pullback` |
| `GET /api/chart/{code}?count=120&surge_day=2026-12-10` | 캔들·거래량·OBV·눌림 구간 |
| `POST /api/fixed` `{"items":[{"code":"006920","name":"모헨즈"}]}` | 관심종목 등록 |
| `POST /api/cache/clear` | 저장한 KRX 시세 지우기 |
