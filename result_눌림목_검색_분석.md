# 눌림목 검색 기능 요약 및 상세 분석

> 대상 프로젝트: `hero-pattern-alert`  
> 분석 기준일: 2026-12-15

---

## 1. 기능 개요

**눌림목 검색(`pullback`)**은 최근 N거래일 안에 강하게 급등한 종목 중, **적정 폭의 가격 조정**을 거치면서 **거래량은 줄고 OBV(매집)는 유지되는 단타 눌림목 종목**을 KRX 일별 시세(`pykrx`)로 추출하는 기능입니다.

추출한 종목은 SQLite 종목 DB(`captures/stocks.db`)의 특정 날짜 판정 종목(`stocks`, `how='pullback'`)이나 매일 감시하는 관심종목(`fixed_stocks`)으로 등록해, 이후 차트 패턴 판정 및 실시간 알림(`alert.py`, `test_run.py`, `full_test.py`)의 대상 종목으로 연동합니다.

---

## 2. 관련 파일 및 역할

| 파일 | 관련 위치 | 역할 |
|---|---|---|
| `stock_db.py` | `pb_cfg` (L376~395), `find_pullback` (L398~504), `vol_text` (L507~520), `quality_filter` (L576~666), CLI `pullback` (L790~850) | 눌림목 핵심 알고리즘, KRX 시세 수집, 품질 필터링, DB 저장, CLI 실행 |
| `gui.py` | `PB_SETTINGS` (L91~110), 종목 DB 탭 UI (L1241~1273), `stocks_pullback` (L1375~1405), `_show_surge` (L1407~1420), `stocks_add_surge` (L1422~1436), 설정 탭 (L1584~1625) | 제어판 GUI 조회·결과 표시·DB/관심종목 등록 및 설정 편집(3단계 YAML 키 저장) |
| `config.example.yaml` / `config.yaml` | `stock_db.pullback.*`, `stock_db.filters.*`, `stock_db.exclude_*` | 눌림목 조건 및 필터 기준 설정 |
| `krx_login.bat` | 전체 (`python stock_db.py krx-login`) | KRX 정보데이터시스템 계정 저장 실행기 |
| `netcert.py` | `use_system_certs` | Windows 시스템 인증서 저장소 연동 (`truststore`, 보안 프로그램 HTTPS 검사 대응) |

---

## 3. 전체 동작 흐름

```text
[실행] GUI [눌림목 조회] 또는 CLI `python stock_db.py pullback`
   ↓
[인증] KRX 계정 로드 (환경변수 KRX_ID/KRX_PW → keyring `hero_pattern_krx`)
   ↓
[시세 수집] pykrx `get_market_ohlcv`로 (days + base_days) 거래일치 KOSPI/KOSDAQ 전 종목 수집
   ↓
[눌림목 조건 판정]
   ① 최근 days 거래일 내 급등일(>= surge_pct) 중 가장 최근 급등일 선택
   ② 급등 후 경과 거래일 범위 (min_days_after ~ max_days_after)
   ③ 급등 이후 고가 대비 하락률 (drop_min ~ drop_max)
   ④ 급등 전날 종가 위 유지 (keep_base)
   ⑤ 거래량 조건 (급등일 폭발 vol_mult, 조정일 감소 vol_dry)
   ⑥ OBV 조건 (상승분 유지율 obv_keep, 최근 기울기 obv_slope >= 0)
   ↓
[후처리 필터]
   - 종목명 조회 (`get_market_ticker_name`)
   - 우선주·스팩·ETF·ETN 제외 (`_skip`)
   - 저가주(2,000원 미만)·관리종목(네이버)·적자(KRX EPS < 0) 제외 (`quality_filter`)
   ↓
[정렬 및 활용]
   - (급등일, 급등률) 내림차순 정렬
   - `captures/stocks.db`의 `stocks`(how='pullback') 또는 `fixed_stocks`(관심종목)에 등록
   - `stock_source` / `test_stock_source`에 `db` 또는 `fixed` 포함 시 자동 판정·알림 대상 편입
```

---

## 4. 데이터 수집 및 인증 방식

1. **데이터 출처**: KRX 정보데이터시스템(`pykrx`) 일별 전 종목 OHLCV (`stock.get_market_ohlcv(YYYYMMDD, market=mk)`)
   - 대상 시장: `stock_db.markets` (기본 `["KOSPI", "KOSDAQ"]`)
   - 오늘 급등 조회(`find_surge`)는 네이버 증권을 쓰지만, **눌림목 조회(`find_pullback`)는 항상 KRX(`pykrx`)를 사용**합니다.
2. **KRX 계정 관리 (`krx_login_env`, `save_krx_login`)**:
   - `data.krx.co.kr` 무료 계정 필요 (`krx_login.bat` 또는 제어판 종목 DB 탭 `[KRX 계정]` 버튼으로 저장)
   - 비밀번호는 파일에 평문 저장하지 않고 `keyring`을 통해 **Windows 자격 증명 관리자**(서비스명 `hero_pattern_krx`)에 암호화 저장 후 실행 시 `KRX_ID`/`KRX_PW` 환경변수로 주입합니다.
3. **거래일 수집 로직**:
   - 기준일(`end_day`)이 주말이면 직전 평일(`prev_weekday`)로 보정합니다.
   - 급등 전 평균 거래량 및 OBV 계산을 위해 총 **`need = days + base_days`** 거래일(기본 `10 + 5 = 15` 거래일)을 역순 탐색합니다.
   - 공휴일·휴장일은 `종가.sum() > 0` 여부로 자동 건너뛰며, 최대 `need + 15`회까지 시도합니다.
   - 마지막 거래일(`last_day`)에 거래가 있었던(`종가 > 0`) 종목만 판정 대상으로 삼습니다.

---

## 5. 눌림목 판정 조건 및 수식 (단타 기본값)

### 5-1. 핵심 조건 상세

| 단계 | 설정 키 (`stock_db.pullback.*`) | 기본값 | 판정 수식 및 의미 |
|---|---|---:|---|
| **탐색 기간** | `days` | `10` (최대 20) | 최근 `days` 거래일 구간(`window`) 안에서 급등일을 탐색 |
| **급등 기준** | `surge_pct` | `15` (%) | `등락률 >= surge_pct`인 날 중 **가장 최근 급등일(`i`)** 선택 |
| **조정 기간** | `min_days_after`<br>`max_days_after` | `2`<br>`5` (`0`=무제한) | 급등일 이후 경과 거래일 `after = (마지막 인덱스) - i`가 `min_days_after <= after <= max_days_after` |
| **하락 폭 (눌림)** | `drop_min`<br>`drop_max` | `5` (%)<br>`25` (%) | 급등일~최근일 최고가 `high = max(고가[i:])` 기준<br>`drop = (high - close) / high * 100`<br>`drop_min <= drop <= drop_max` |
| **기준선 유지** | `keep_base` | `true` | 급등 전날 종가 역산 `base = close[i] / (1 + pct[i] / 100)`<br>`close > base` (급등분 전액 반납 종목 제외) |
| **급등일 거래량** | `vol_mult`<br>`base_days` | `3.0` (`0`=끔)<br>`5` (일) | `mult = vol[i] / mean(급등 직전 base_days일 거래량)`<br>`mult >= vol_mult` (평소 대비 거래량 폭발 확인) |
| **조정 거래량** | `vol_dry` | `0.4` (`0`=끔) | `dry = mean(vol[i+1:]) / vol[i]`<br>`dry <= vol_dry` (조정 기간 거래량 40% 이하 감소 확인) |
| **OBV 유지율** | `obv_keep` | `0.9` (`0`=끔) | 수집 시작일 OBV=0 기준 누적(종가 상승 `+vol`, 하락 `-vol`)<br>`o0 = obv[i-1]`, `gain = max(obv[i:]) - o0`<br>`keep = (obv[-1] - o0) / gain >= obv_keep` (매집 90% 이상 유지) |
| **OBV 기울기** | `obv_slope`<br>`obv_slope_days` | `true`<br>`3` (일) | 급등 다음 날 이후 최근 `obv_slope_days`일 OBV의 최소제곱 선형회귀 기울기를 급등일 거래량 대비 `%`로 정규화(`slope / vol[i] * 100`)<br>`slope >= 0` (조정 중 매집 유지/유입 확인) |

### 5-2. 품질 필터 (`_skip` 및 `stock_db.filters.*`)

눌림목 조건을 통과한 종목에 대해 아래 필터를 순차 적용합니다.

| 필터 항목 | 설정 키 | 기본값 | 동작 방식 |
|---|---|---:|---|
| **우선주 제외** | `stock_db.exclude_preferred` | `true` | 종목명 끝 정규식 `\d?우[A-C]?$\|\(전환\)$` 매칭 시 제외 |
| **스팩/ETF/ETN 제외** | `stock_db.exclude_words` | `["스팩", "ETN", "KODEX", "TIGER", ...]` | 종목명에 해당 키워드 포함 시 제외 |
| **저가주 제외** | `stock_db.filters.min_price` | `2000` (원, `0`=끔) | 마지막 종가 `close < min_price` 제외 |
| **관리종목 제외** | `stock_db.filters.exclude_managed` | `true` | 네이버 증권 `finance.naver.com/sise/management.naver` 크롤링(당일 메모리 캐시) |
| **적자 종목 제외** | `stock_db.filters.exclude_deficit` | `true` | KRX `get_market_fundamental`의 `EPS < 0` 제외 (자료 없으면 최대 6평일 역탐색) |

> 관리종목·적자 조회 중 네트워크/인증 오류가 발생해도 전체 조회를 중단하지 않고 해당 필터만 건너뛰며, 사유와 제외 건수는 `LAST_FILTER`를 통해 GUI 출력창/콘솔에 표시됩니다.

---

## 6. 사용 방법 (CLI & GUI)

### 6-1. 명령줄(CLI)
```bash
# 기본값(config.yaml)으로 오늘 기준 눌림목 조회만
python stock_db.py pullback

# 특정 기준일 + 옵션 지정
python stock_db.py pullback 2026-12-14 --days 10 --pct 15 --drop-min 5 --drop-max 25

# 조회 결과를 오늘(또는 다음 평일) 판정 종목으로 바로 등록
python stock_db.py pullback --add
python stock_db.py pullback --add --to next
```

### 6-2. 제어판 GUI (`gui.py`)
1. **종목 DB 탭**:
   - `조회 날짜`(`오늘`/`어제`/직접 입력)와 `기준 %` 입력 후 **`[눌림목 조회]`** 클릭 (백그라운드 스레드 실행)
   - 결과 표에 `코드 / 종목명 / 등락률 / 현재가 / 급등일·눌림·거래량·OBV` 출력
   - **`[선택 등록]`** 또는 **`[전부 등록]`**: 맨 위 `날짜`(판정할 날)의 `stocks` 테이블에 `how="pullback"`으로 저장 (각 종목의 실제 `surge_day`가 `ref_day`로, 고가·하락률·거래량·OBV 요약이 `memo`로 기록됨)
   - **`[전부 → 관심종목]`**: `fixed_stocks` 테이블에 중복 없이 일괄 추가
2. **설정 탭**:
   - 하단 **「종목 DB 급등·눌림목 조회 기준」** 섹션(`PB_SETTINGS`, 총 17개 항목)에서 기간·하락 폭·거래량·OBV·필터 기준을 바로 수정·저장 가능 (`config.yaml` 기존 주석 유지)

---

## 7. 반환 데이터 및 DB 저장 구조

### 7-1. `find_pullback()` 반환 딕셔너리
```python
{
  "code": "006920",       # 6자리 종목코드
  "name": "모헨즈",        # 종목명
  "pct": 21.5,            # 급등일 등락률 (%)
  "surge_day": "2026-12-10",
  "high": 5400,           # 급등일 이후 최고가
  "close": 4850,          # 기준일 종가
  "drop": 10.2,           # 고가 대비 하락률 (%)
  "after": 2,             # 급등일 이후 경과 거래일
  "market": "KOSDAQ",
  "vol_mult": 4.2,        # 급등일 거래량 배수
  "vol_dry": 32,          # 조정 기간 거래량 비율 (%)
  "obv_keep": 95,         # OBV 유지율 (%)
  "obv_slope": 1.8        # OBV 최근 기울기 (급등일 거래량 대비 %)
}
```
- **정렬 기준**: `(surge_day, pct)` 내림차순 (최근 급등일 우선, 동일 급등일이면 급등률 높은 순)

### 7-2. SQLite `stocks` 테이블 저장 형식 (`captures/stocks.db`)
- `how`: `"pullback"`
- `ref_day`: 종목별 `surge_day` (급등일)
- `pct`: 급등일 등락률
- `memo`: `"고가 5,400→4,850 -10.2% 거래량 급등일 4.2배, 조정 32% / OBV 유지 95%, 기울기 +1.8"`
- `UNIQUE(day, code)` 제약으로 중복 등록 방지 (이미 있으면 비어 있는 이름·등락률·시장만 보완)

---

## 8. 코드 분석 시 확인된 특이사항 및 개선 포인트

1. **결측치/계산 불가 시 통과(관대 처리) 정책** (`stock_db.py:465-490`):
   - `vol_mult`, `vol_dry`, `obv_keep`, `obv_slope` 계산 중 분모가 0이거나 표본이 부족해 `None`이 되는 경우(예: 신규 상장 직후, 급등 이후 OBV 순증 `gain <= 0`, `len(ys) < 2`), 해당 조건을 실패 처리하지 않고 통과시킵니다.
   - 특히 `gain <= 0`(급등일 포함 이후 OBV가 급등 전날보다 높아진 적이 없는 경우)일 때 `keep = None`으로 통과할 수 있으므로, 엄격한 매집 필터가 필요하면 `None` 시 제외 처리 검토가 가능합니다.
2. **조회당 KRX API 호출 횟수 및 캐시 부재** (`stock_db.py:418-423`):
   - 1회 조회 시 `(days + base_days) × 2시장` = 기본 **30회 일별 OHLCV API 호출** + 종목명 조회 + 관리종목 2회 + EPS 2회 호출이 매번 새로 발생합니다.
   - 조건값만 바꿔 반복 조회할 때 일별 OHLCV를 메모리나 로컬 파일에 날짜별로 캐시하면 체감 속도를 크게 개선할 수 있습니다.
3. **GUI ↔ 설정 값 미세 불일치**:
   - `gui.py:1258` 버튼 라벨은 `"눌림목 조회 (그날까지 최근 10거래일)"`로 고정되어 있으나, 실제로는 `config.yaml`의 `stock_db.pullback.days` 값을 사용합니다.
   - `gui.py:1397` 진행 메시지는 `"{p['days']}일치 받는 중…"`으로 출력되나 실제로는 `days + base_days` 거래일을 조회합니다.
   - 종목 DB 탭의 `기준 %` 입력칸(`s_pct`)은 `stock_db.surge_pct`로 초기화되어 눌림목 조회 시 `surge_pct=pct`로 오버라이드되므로, `stock_db.pullback.surge_pct`를 별도로 다르게 설정해도 GUI 입력칸 값이 우선 적용됩니다.
   - `gui.py:1432-1435`에서 눌림목 종목을 등록할 때 실제 DB에는 각 종목의 `surge_day`가 정상 저장되지만, 하단 출력 로그에는 `s_found_day`가 비어 있어 오늘 날짜로 표시됩니다.
4. **CLI 오버라이드 옵션 범위**:
   - `python stock_db.py pullback`은 `--days`, `--pct`, `--drop-min`, `--drop-max`만 CLI 인자로 받으며, `min_days_after`, `max_days_after`, 거래량(`vol_mult`, `vol_dry`), OBV(`obv_keep`, `obv_slope`)는 `config.yaml` 수정이 필요합니다.
5. **수정주가(권리락·액면분할) 미반영 가능성**:
   - KRX 일별 원시 OHLCV 기준이며 급등 전날 종가를 `close / (1 + pct / 100)`로 역산하므로, 급등 직후 권리락·무상증자·액면분할이 발생한 종목은 고가 대비 하락률(`drop`)이 왜곡될 수 있습니다.
