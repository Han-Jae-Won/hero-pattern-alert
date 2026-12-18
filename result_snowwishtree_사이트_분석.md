# snowwishtree.com (크리스마스 편지 트리) 사이트 분석

> 분석 대상: `https://snowwishtree.com`  
> 분석 기준일: 2026-12-15

---

## 1. 서비스 개요

- **서비스명**: 🎄 크리스마스 편지 트리 (`snowwishtree.com`)
- **서비스 성격**: 앱 설치·회원가입 없이 링크만으로 입장해 **트리에 편지를 걸고(12월 25일 공개) 겨울 마을을 돌아다니며 함께 즐기는 3D 웹 메타버스**
- **지원 환경**:
  - 모바일/데스크톱 반응형 웹
  - **PWA 지원** (`/manifest.webmanifest`, `display: standalone`, 192/512 아이콘 및 maskable 아이콘)
  - **한/영 다국어 지원** (`/` · `/en`, 브라우저 언어 · `localStorage` · `?lang=` 기반 자동 전환 및 리다이렉트)

---

## 2. 핵심 기능 및 콘텐츠

### 2-1. 방(트리) 구조
- **모두의 트리 (`/room/main`)**
  - 누구나 입장해 함께 꾸미고 노는 공개 마을
  - 채널당 최대 **60명**, 최대 **80개 채널(인스턴스)**로 분산 운영
- **우리의 트리 (`/room/<선택슬러그>-<비밀코드>`)**
  - 링크 끝의 비밀 코드가 입장 열쇠 역할을 하는 비공개 트리
  - 트리 테마 4종 선택 가능: `아무거나` / `하얀 눈꽃(white)` / `빨간 장식(green)` / `금빛 전구(snowy)`
  - 방문한 트리는 로그인 없이 기기 `localStorage`에 자동 기억
- **특수 모드**
  - **축하 편지 전용 모드 (`lettersOnly` / 웨딩 테마)**: 결혼 축하 등 편지 중심 방 구성
  - **크리스마스 점등 이벤트**: 크리스마스 이브 자정 점등 카운트다운 및 리허설 모드 지원

### 2-2. 편지 · 롤링페이퍼
- 트리 앞으로 이동해 오너먼트(소품)를 골라 편지 작성
- **12월 25일 공개 옵션**: 공개 전에는 작성자 본인도 내용을 열람할 수 없도록 잠금
- 편지 모아보기, 이름·내용 검색, 새 편지 알림, 내가 쓴 편지 삭제, 개별 편지 링크/카카오톡 공유
- **비속어 필터** 내장 및 필터 오판 시 사용자가 바로 제보할 수 있는 신고 기능 제공

### 2-3. 3D 겨울 마을 인터랙션 & 미니게임
- **이동 · 소통**
  - WASD / 방향키 / 바닥 터치 이동 (장소 선택 시 자동 길 안내 이동 포함), 달리기(`Shift`)
  - 6종 동작/이모트 (숫자키 `1~6`: 덩실덩실, 로봇춤, 어깨춤, 트위스트, 꽃받침, 꾸벅 인사 등)
  - 같은 채널 사용자 간 실시간 채팅 · 말풍선 · 특정 사용자 채팅 숨기기(차단)
  - **포토 모드**: 3초 카운트다운 촬영 후 이미지 저장 및 카카오톡 공유
  - 배경 캐롤 재생/음소거/곡 변경 (Web Audio API)
- **눈놀이**
  - **눈싸움**: 눈덩이 던지기 및 피격 시 일시 결빙 효과
  - **눈사람 만들기 & 꾸미기**: 눈을 굴려 키운 뒤 함께 쌓고 모자(신사모·털모자·산타모자)·목도리·당근 코·나뭇가지 팔·단추 꾸미기 (방당 최대 20개)
- **오두막 마을**
  - 빈 집터에 오두막 건설 (완성 1분 소요, 여러 명이 망치질하면 1회당 5초 단축 / 1인 하루 2채, 방당 최대 20채)
  - 오두막 내부 입장 및 가구 배치 (소파·책장·침대·피아노·트리 등, 벽 근처 자동 스냅 지원) 및 타인 오두막 구경
- **스노우힐 스키장**
  - 1단 곤돌라(중간 정상 13m, 18초) → 2단 곤돌라(꼭대기 24m) & 전망대
  - **스키 / 눈썰매** 활강 미니게임 (방향 전환·가속·브레이크 조작)
- **마을 명소 및 소품 체험**
  - **노천 온천**: 물에 몸 담그기·휴식·몸에 붙은 눈 녹기
  - **편백 사우나**: 벤치 착석·땀 빼기
  - **아이스 링크**: 얼음 위 미끄러지듯 달리기
  - **캠프파이어**: 군고구마·마시멜로 굽기 (방당 최대 8개)
  - **산타 카페 · 산타 상점**: 핫초코·카페라떼·딸기 케이크·진저쿠키·통닭 구이 등 무료 주문 및 루돌프 배달

---

## 3. 기술 스택 및 아키텍처

| 계층 | 사용 기술 및 상세 구성 |
|---|---|
| **프론트엔드** | **Next.js (App Router + Turbopack)**, React, Tailwind CSS |
| **3D / 오디오 / 상태** | **Three.js + React Three Fiber (`r3f`)** (`InstancedMesh`, `CanvasTexture` 등 최적화), **Zustand**, Web Audio API |
| **호스팅 / CDN** | **Vercel** (서울 리전 `icn1` 엣지, 정적 프리렌더링 + 엣지 캐시 `HIT`) |
| **영구 데이터 / 백엔드** | **Supabase** (`@supabase/ssr`, `createBrowserClient`) + Next.js API (`/api/broadcast`, `/api/inquiry`) |
| **실시간 멀티플레이** | **Cloudflare Workers** (`christmas-tree-realtime.christmas-tree-realtime.workers.dev`) — `/list`, `/assign`, `/ws` WebSocket |
| **외부 연동** | **Kakao SDK** (`t1.kakaocdn.net`, `kapi.kakao.com`, `sharer.kakao.com`, `kakaolink:`) — 초대·편지·사진 공유 |

### 아키텍처 특징
1. **비로그인 기기 식별 + Supabase RPC 중심 설계**
   - 회원가입 없이 `localStorage`에 32자리 16진수 기기 ID를 생성해 `x-ct-device` 헤더로 전송
   - 클라이언트에서 테이블을 직접 조작하지 않고 `get_world`, `create_cabin`, `hammer_cabin`, `place_cabin_item`, `remove_cabin_item`, `get_cabin_items`, `create_snowman`, `grow_snowman`, `decorate_snowman`, `record_visit`, `submit_inquiry`, `admin_*` 등 **RPC 함수**를 통해 권한·개수 제한·어뷰징 방지를 서버 측에서 통제
2. **실시간 서버 분리 (Cloudflare Workers)**
   - 정적/DB 트래픽(Vercel + Supabase)과 실시간 위치·채팅·눈싸움(Cloudflare Workers WebSocket)을 분리
   - `/assign`으로 방별 채널 자동 배정(최대 80개 인스턴스), `/list`로 채널별 인원 조회

---

## 4. 보안 · SEO · 운영 설계 분석

### 4-1. 보안 헤더 (매우 우수)
- **`Content-Security-Policy`**: Supabase, Cloudflare Workers, Kakao 도메인만 명시적으로 허용한 화이트리스트 구성 (`object-src 'none'`, `frame-ancestors 'none'`, `upgrade-insecure-requests`)
- **`Strict-Transport-Security`**: `max-age=63072000; includeSubDomains` (2년 HSTS)
- **`X-Frame-Options`**: `DENY` (클릭재킹 차단)
- **`X-Content-Type-Options`**: `nosniff`
- **`Referrer-Policy`**: `no-referrer` (비공개 트리 URL의 외부 리퍼러 유출 차단)
- **`Permissions-Policy`**: `camera=(), microphone=(), geolocation=(), payment=(), usb=()` 전면 차단
- **`Cross-Origin-Opener-Policy`**: `same-origin-allow-popups` (카카오 공유 팝업 호환)
- **비공개 링크 보호**: 모든 방 경로(`/room/[roomId]`)에 HTTP 헤더 `X-Robots-Tag: noindex, nofollow, noarchive` 및 `<meta name="robots" content="noindex, nofollow">` 이중 적용

### 4-2. 트래픽 · 비용 방어 및 안정성 설계
- **자리비움 절전**: 일정 시간 활동이 없으면(`away`) 실시간 연결을 잠시 중단해 WebSocket/Worker 리소스 절감
- **Graceful Degradation (우아한 성능 저하)**: 실시간 서버가 부하(`busy`) 또는 월간 예산 한도(`budget`, `503`)에 도달해도 서비스 전체가 중단되지 않고 **실시간 이동만 잠시 쉬면서 편지 쓰기·읽기는 정상 동작**하도록 처리
- **어뷰징 제한**: 오두막 1인 하루 2채 제한, 눈사람 연속 생성 쿨다운(약 1분), 방당 오브젝트 상한(눈사람 20·오두막 20·캠프파이어 8) 적용

### 4-3. SEO 현황 및 보완 여지
- **잘 갖춰진 항목**:
  - 메인 페이지(`/`, `/en`) `hreflang` 설정, `robots.txt`(`Allow: /`) 제공
  - Open Graph / Twitter `summary_large_image` 카드(`1200×630`, `/og.jpg`) 및 초대 방 전용 OG 문구 분기
- **보완 여지**:
  - `/sitemap.xml`이 현재 `404` 상태이므로, 검색 노출을 강화하려면 `/`와 `/en`을 담은 경량 `sitemap.xml` 추가를 고려할 수 있음
