// 도움말 창 (목록·차트 화면 공통). 화면의 data-help 가 붙은 것을 누르면 열림.
// 열쇠가 HELP_TABS 에 있으면 그 탭, HELP_TERMS 에 있으면 그 용어 하나만 짧게 보여 줌.
const HELP_PIC = `<svg class="help-pic" viewBox="0 0 320 190" role="img" aria-label="눌림목 예시 그림: 급등한 뒤 고점에서 내려와 매수 구간에 들어온 모습">
  <rect x="0" y="82" width="262" height="24" class="p-zone"/>
  <line x1="0" y1="24" x2="262" y2="24" class="p-target"/><line x1="0" y1="140" x2="262" y2="140" class="p-stop"/>
  <line x1="0" y1="82" x2="262" y2="82" class="p-buy"/><line x1="0" y1="94" x2="262" y2="94" class="p-buy"/><line x1="0" y1="106" x2="262" y2="106" class="p-buy"/>
  <g class="p-up"><path d="M22 140v14M50 136v12M106 24v44"/><rect x="16" y="144" width="12" height="7"/><rect x="44" y="138" width="12" height="7"/><rect x="100" y="34" width="12" height="30"/></g>
  <g class="p-surge"><path d="M78 52v90"/><rect x="72" y="58" width="12" height="82"/></g>
  <g class="p-down"><path d="M134 34v28M162 48v28M190 62v30M218 78v24"/><rect x="128" y="40" width="12" height="18"/><rect x="156" y="54" width="12" height="18"/><rect x="184" y="68" width="12" height="20"/><rect x="212" y="84" width="12" height="13"/></g>
  <g class="p-txt"><text x="268" y="28">목표</text><text x="268" y="84" class="g">1차</text><text x="268" y="98" class="g">2차</text><text x="268" y="112" class="g">3차</text><text x="268" y="144" class="r">손절</text>
  <text x="78" y="172" text-anchor="middle">① 급등</text><text x="176" y="172" text-anchor="middle">② 쉬면서 내려옴</text><text x="106" y="16" text-anchor="middle">고점</text><text x="236" y="126" text-anchor="middle" class="g">③ 여기서 삼</text></g>
</svg>`;

const HELP_TABS = {
  start: ['시작하기', `
    <p>이 앱은 <b>크게 오른 뒤 잠시 쉬는 종목(눌림목)</b>을 찾아, 어디서 나눠 사고 어디서 팔지 가격까지 계산해 줘요.</p>
    ${HELP_PIC}
    <h3>3단계로 쓰기</h3>
    <ol>
      <li>아래 메뉴 <b>오늘</b>에서 오늘의 3종목을 봐요. 더 보고 싶으면 그 아래 <b>눌림목</b>이나 <b>5일선 지지</b>를 눌러요.</li>
      <li><b>찾기</b>에는 장 마감 결과가 바로 나와요. <b>1순위</b>부터 보세요. <span class="bstat zone">매수 구간</span>이면 지금 살 만한 가격대, <span class="bstat wait">기다리기</span>면 아직 더 내려와야 해요.</li>
      <li>카드를 눌러 <b>차트</b>를 확인하고, 마음에 들면 <b>☆ 찜</b>해 두세요.</li>
    </ol>
    <h3>궁금한 종목이 있을 때</h3>
    <p>아래 메뉴 <b>종목 확인</b>에 종목명이나 코드를 넣으면 눌림목인지, 5일선 지지인지 바로 알려 줘요. 조건은 두 검색기에 지금 맞춰 둔 조건을 그대로 써요.</p>
    <h3>검색기 두 가지</h3>
    <p><b>오늘</b> 화면의 <b>종목 더 찾기</b>나 <b>찾기</b> 화면 맨 위에서 골라요.</p>
    <ul>
      <li><b>눌림목</b>: 이미 크게 오른 뒤, 거래가 줄면서 내려온 종목</li>
      <li><b>5일선 지지</b>: 아직 크게 오르기 전, 5일 평균 가격 위에서 천천히 오르는 종목</li>
    </ul>
    <p>코스닥 종목만 골라요. 코스피 종목은 빼요.</p>
    <p class="hint">계산으로 고른 참고 자료예요. 수익을 보장하지 않으니 투자 판단은 직접 하세요.</p>`],
  where: ['어디에 있나요', `
    <p>화면 맨 아래 메뉴 네 개로 나뉘어 있어요.</p>
    <dl>
      <dt>🏠 오늘</dt><dd>코스피·코스닥 흐름, 찜 알림, 오늘의 3종목, 눌림목·5일선 지지 바로 가기</dd>
      <dt>🔍 찾기</dt><dd>눌림목·5일선 지지 고르기, 조회 조건, 종목 목록, 과거 성적 확인</dd>
      <dt>✅ 종목 확인</dt><dd>종목명이나 코드를 넣어 눌림목인지, 5일선 지지인지 확인</dd>
      <dt>📒 기록</dt><dd>찜한 종목 모아 보기, 매매 일지, 메모, 가상 매매, 추천 성적표와 지난 추천</dd>
    </dl>
    <h3>찾는 것이 안 보일 때</h3>
    <dl>
      <dt>눌림목 · 5일선 지지 고르기</dt><dd><b>찾기</b> 맨 위 큰 버튼 두 개예요. <b>오늘</b> 화면의 <b>종목 더 찾기</b>에서 눌러도 돼요.</dd>
      <dt>단타 기본 · 스윙 여유 · 넓게 보기</dt><dd><b>찾기</b>에서 <b>조회 조건</b> 줄을 눌러 펼치세요. 5일선 지지에서는 기본 · 엄격하게 · 넓게 보기예요.</dd>
      <dt>급등 %, 기준일 같은 숫자</dt><dd><b>찾기</b> → <b>조회 조건</b> → <b>세부 조건 직접 바꾸기</b></dd>
      <dt>분석</dt><dd>종목을 눌러 나오는 차트 바로 위 파란 버튼이에요.</dd>
      <dt>몇 주 살까 · 가상으로 담기 · 매수가 복사 · 메모</dt><dd>차트에서 맨 위 줄을 눌러 펼치세요.</dd>
      <dt>종목 이름으로 찾기 · 두 종목 비교</dt><dd><b>찾기</b>의 종목 목록 바로 위에 있어요. <b>비교</b>를 누르고 종목 두 개를 누르세요.</dd>
      <dt>위험 낮음 · 보통 · 높음</dt><dd><b>찾기</b> 맨 위, 검색기 버튼 바로 아래예요.</dd>
      <dt>종목별 알림 켜기·끄기</dt><dd><b>오늘</b>의 찜 알림에서 <b>종목별 알림 켜기·끄기</b>를 펼치거나, <b>찾기</b> 목록에서 찜한 종목의 🔔 를 누르세요.</dd>
      <dt>찜한 종목 · 매매 일지</dt><dd><b>기록</b> 맨 위 버튼이에요. 매매를 적으려면 <b>매매 일지</b>에서 <b>＋ 매매 적기</b>를 누르세요.</dd>
      <dt>메모</dt><dd><b>기록 → 메모</b>에서 <b>＋ 메모 쓰기</b>를 누르세요. 차트, 찾기 목록, 찜한 종목에서 적은 메모도 여기에 모여요.</dd>
      <dt>지난 추천 · 가상 매매</dt><dd><b>기록</b>에 있어요. 지난 추천은 <b>추천 성적표</b> 아래쪽이에요.</dd>
      <dt>목록 복사</dt><dd><b>찾기</b>에서 <b>자세히</b>를 누르면 나와요.</dd>
      <dt>밝은 화면 · 토큰 · 알림 시험</dt><dd>맨 위 ⚙ 설정에 있어요.</dd>
    </dl>`],
  find: ['찾기', `
    <h3>1. 검색기 고르기</h3>
    <p>맨 위 큰 버튼 두 개 중 하나를 눌러요. 파란 테두리가 지금 고른 쪽이에요.</p>
    <dl>
      <dt>눌림목</dt><dd>하루에 크게 오른 뒤, 거래가 줄면서 잠시 내려온 종목이에요. 이미 한 번 오른 종목을 조금 싸게 사려는 방법이에요.</dd>
      <dt>5일선 지지</dt><dd>아직 크게 오르지 않고, 5일 평균 가격 위에서 천천히 오르는 종목이에요. 오르기 전에 미리 사려는 방법이에요.</dd>
    </dl>
    <h3>2. 결과 보기</h3>
    <p>따로 누르지 않아도 마지막 장 마감 결과가 나와요. 지금 시세로 다시 찾으려면 <b>↻ 다시 조회</b>를 누르세요.</p>
    <h3>위험 정도 고르기</h3>
    <p><b>낮음</b>은 손절가까지 5% 안쪽인 종목만, <b>보통</b>은 10% 안쪽까지, <b>높음</b>은 모두 보여 줘요. 고른 것은 이 기기에 기억돼요. 추천 성적표와 슬랙·디스코드 알림은 위험 정도와 관계없이 전부 다뤄요.</p>
    <h3>3. 조건 바꾸기 (안 해도 돼요)</h3>
    <p><b>조회 조건</b> 줄을 눌러 펼치고, 세 버튼 가운데 하나를 고른 뒤 파란 <b>조회</b> 버튼을 눌러요. 조건은 두 검색기가 따로 기억해요.</p>
    <dl>
      <dt>눌림목</dt><dd><b>단타 기본</b>은 며칠만 짧게 쉰 종목, <b>스윙 여유</b>는 10일까지 넉넉히, <b>넓게 보기</b>는 조건을 풀어 많이 찾아요.</dd>
      <dt>5일선 지지</dt><dd><b>기본</b>은 보통 기준, <b>엄격하게</b>는 더 확실한 것만, <b>넓게 보기</b>는 조건을 풀어 많이 찾아요.</dd>
    </dl>
    <p>결과의 색깔 표시와 버튼은 위의 <b>목록 보기</b> 탭에 있어요.</p>`],
  card: ['목록 보기', `
    <h3>색깔 표시</h3>
    <dl>
      <dt><span class="bstat zone">매수 구간</span></dt><dd>지금 가격이 매수가 근처예요.</dd>
      <dt><span class="bstat wait">기다리기</span></dt><dd>1차 매수가까지 적힌 %만큼 더 내려와야 해요.</dd>
      <dt><span class="bstat deep">주의</span></dt><dd>3차 매수가보다 더 내려와 손절가에 가까워요.</dd>
      <dt><span class="bstat broken">근거 깨짐</span></dt><dd>손절가 아래로 내려갔거나 받쳐 주던 5일선이 무너졌어요. 새로 사지 않는 자리예요.</dd>
    </dl>
    <h3>순위와 점수</h3>
    <p>점수가 높은 순서예요. 검색기 점수(가격 위치, 거래량, OBV 등) 60점에 <b>주목도·테마·뉴스·재무</b>를 10점씩 더해 100점 만점으로 매겨요. 조회하면 검색기 점수 순서가 먼저 나오고, 네 가지를 확인한 뒤 순위가 한 번 바뀔 수 있어요. 비율은 임의로 정한 값이에요. 1순위라도 <b>기다리기</b>일 수 있으니 색깔 표시를 함께 보세요.</p>
    <h3>주목도 · 테마 · 뉴스 · 재무</h3>
    <p>카드 아래 한 줄이에요. 초록은 좋음, 노랑은 보통, 회색은 약하거나 모름, 주황은 조심이에요. 누르면 자세한 <b>분석</b>이 열려요.</p>
    <dl>
      <dt>주목도</dt><dd>검색 순위, 거래대금, 외국인·기관 매매, 1년 최고가와 거리로 점수를 매겨요. 글자는 뉴스와 테마까지 여섯 가지로 봐요.</dd>
      <dt>테마</dt><dd>속한 테마가 1주 동안 많이 올랐는지 봐요. 점수에는 이 종목의 주가 흐름도 들어가요.</dd>
      <dt>뉴스</dt><dd>7일 동안 5건 이상이면 많음이에요. 제목에 횡령, 유상증자 같은 말이 있으면 <b>조심</b>으로 표시하고 0점이에요. 기사 내용이 좋은지까지는 판단하지 못해요.</dd>
      <dt>재무</dt><dd>흑자, 매출과 이익 증가, 부채비율, ROE 가운데 맞는 비율이에요.</dd>
    </dl>
    <h3>버튼</h3>
    <dl>
      <dt>☆</dt><dd>찜. 앱을 열 때마다 찜한 종목이 매수가에 왔는지 <b>오늘</b> 화면에 알려 줘요. 옆의 🔔 를 누르면 찜은 두고 그 종목 알림만 꺼요.</dd>
      <dt>이름 옆 작은 그래프</dt><dd>최근 20거래일쯤의 종가예요. 처음보다 올랐으면 빨강, 내렸으면 파랑이에요.</dd>
      <dt>점선 밑줄이 있는 말</dt><dd>누르면 쉬운 설명이 아래에서 올라와요.</dd>
      <dt>비교</dt><dd>종목 두 개를 골라 목록에 있는 값을 나란히 봐요.</dd>
      <dt>자세히</dt><dd>카드는 처음에 가격과 매수 위치만 보여 줘요. <b>자세히</b>를 누르면 급등일, 거래량 같은 숫자와 목록 복사, 아래 버튼들이 나와요. 한 번 더 누르면 간단한 화면이에요.</dd>
      <dt>📤 매수가 복사</dt><dd>1차·2차·3차 매수가를 복사해요. 휴대폰에서는 공유 창도 열려요. 차트 맨 위 줄을 펼쳐도 있어요.</dd>
      <dt>분석</dt><dd>그 종목의 테마와 주가 흐름, 뉴스, 재무를 모아 지금 주목받는지 알려 줘요. 차트 바로 위 파란 버튼과 내 종목 확인에도 있어요.</dd>
      <dt>몇 주 살까</dt><dd>한 번에 잃어도 되는 금액을 넣으면 손절가에 맞춰 몇 주를 살지 알려 줘요. 차트 맨 위 줄을 펼쳐도 있어요.</dd>
      <dt>과거 성적 확인</dt><dd><b>찾기</b>의 조회 조건 안에 있어요. 지금 조건으로 골랐던 종목이 그 뒤 올랐는지 내렸는지 세어 봐요.</dd>
    </dl>`],
  chart: ['차트 보기', `
    ${HELP_PIC}
    <h3>위에서부터</h3>
    <dl>
      <dt>맨 위 두 줄</dt><dd>지금 판단과 매수가, 그 이유예요. 누르면 쉬운 설명과 매수가 복사, 몇 주 살까, 매매 일지에 적기, 메모가 펼쳐져요. ✓ 좋음, ✗ 부족함, … 더 지켜봐야 함.</dd>
      <dt>주목도 · 테마 · 뉴스 · 재무 줄</dt><dd>이 종목이 관심을 받는지 한눈에 보는 줄이에요. 누르면 <b>분석</b>이 열려요.</dd>
      <dt>📊 분석</dt><dd>차트 바로 위 파란 버튼이에요. 주목도, 테마·트렌드, 뉴스, 재무를 모아 보여 줘요.</dd>
      <dt>캔들</dt><dd>하루 가격이에요. <b class="up">빨강</b>은 오른 날, <b class="down">파랑</b>은 내린 날, <b class="surge">주황</b>은 급등한 날이에요.</dd>
      <dt>초록 띠</dt><dd>매수 구간이에요. 위에서부터 1차·2차·3차 매수가예요.</dd>
      <dt>파란 점</dt><dd><b>추천</b>이라고 적힌 점이 추천이 처음 나온 날이에요. 추천 목록이나 지난 추천에서 연 차트에만 나와요.</dd>
      <dt>빨간 점선</dt><dd>손절가예요.</dd>
      <dt>거래량</dt><dd>급등한 날 크게 늘고, 내려오는 동안 줄어드는 모양이 좋아요.</dd>
      <dt>OBV (보라 선)</dt><dd>가격은 내려와도 이 선이 크게 꺾이지 않으면 좋아요.</dd>
    </dl>
    <h3>움직이기</h3>
    <ul>
      <li>차트를 손가락으로 짚으면 그날 가격이 위에 나와요.</li>
      <li>‹ › 를 누르거나 맨 위 줄을 좌우로 밀면 이전·다음 종목이에요.</li>
      <li>35일·3M·6M·1Y 로 보는 기간을 바꿔요 (M은 달, Y는 해).</li>
      <li>펼친 화면에서 가격을 누르면 그 가격이 복사돼요.</li>
    </ul>`],
  record: ['기록', `
    <h3>찜한 종목</h3>
    <p>☆ 를 눌러 둔 종목이 모두 나와요. 지금 가격이 매수가의 어디쯤인지 보여 주고, 매수가에 가까운 종목이 위로 와요. <b>↻ 전체 갱신</b>을 누르면 찜한 종목 모두의 가격과 매수 위치를 지금 시세로 다시 받아요. ★ 를 누르면 찜에서 빠지고 목록에서 바로 사라져요. 잘못 눌렀으면 아래에 나오는 <b>되돌리기</b>를 누르세요.</p>
    <h3>메모</h3>
    <p>종목마다 메모 하나를 적을 수 있고, 종목을 고르지 않고 생각만 적어도 돼요. 나중에 고친 것이 위로 와요.</p>
    <h3>오늘의 3종목</h3>
    <p>평일 장 마감 뒤 두 검색기 결과에서 매수가에 가까운 종목을 모아, 목록과 같은 추천 점수(검색기 60점 + 주목도·테마·뉴스·재무 10점씩)로 셋을 골라요. 고르는 기준은 <b>임의로 정한 값</b>이라 실제로 맞는지는 추천 성적표로 확인하는 중이에요.</p>
    <h3>추천 성적표</h3>
    <ul>
      <li>평일 장 마감 뒤 앱이 찾은 종목을 적고, 5일·10일·20일 뒤 얼마나 움직였는지 자동으로 채워요. 앱을 열지 않아도 쌓여요.</li>
      <li>작은 글씨 <b>대비</b>가 +면 같은 기간 코스피·코스닥 지수보다 나았다는 뜻이에요. 장이 좋아서 오른 것과 구분하려고 봐요.</li>
      <li>같은 급등으로 여러 날 나온 종목은 처음 나온 날만 적어요.</li>
      <li>조회 조건 안의 <b>과거 성적 확인</b>은 지금 조건을 지난 날짜에 대 보는 것이고, 성적표는 그날 실제로 나온 종목의 결과예요.</li>
    </ul>
    <h3>지난 추천</h3>
    <p>추천 성적표 아래쪽에 날짜순으로 있어요. 추천한 날 값과 지금까지 바뀐 폭을 보여 주고, <b>가상으로 담기</b>를 누르면 가상 매매에 적혀요.</p>
    <h3>가상 매매</h3>
    <p>돈을 쓰지 않고 산 것처럼 적어 두는 곳이에요. 담은 값은 추천한 날 값이 아니라 <b>담을 때의 마지막 시세</b>예요. 매매 일지 성적과는 섞이지 않아요.</p>
    <h3>매매 일지</h3>
    <ul>
      <li><b>＋ 매매 적기</b>를 누르고 종목을 고른 뒤 산 날, 가격, 수량을 적어요.</li>
      <li>차트 맨 위 줄을 펼쳐 나오는 <b>몇 주 살까</b>에서 <b>매매 일지에 적기</b>를 누르면 가격과 수량이 채워져요.</li>
      <li>팔았으면 <b>팔았어요</b>를 눌러 판 가격을 적으세요. 산 이유별, 시장 흐름별로 내 성적을 보여 주고, 끝난 매매는 판 달로 묶어 보여 줘요.</li>
      <li>여러 번 나눠 샀으면 평균 가격과 전체 수량으로 적으세요.</li>
    </ul>`],
  terms: ['용어 풀이', ''],
  faq: ['안 될 때', `
    <details><summary>눌림목, 5일선 지지는 어디서 골라요?</summary><p>아래 메뉴 <b>찾기</b> 맨 위의 큰 버튼 두 개예요. <b>오늘</b> 화면의 <b>종목 더 찾기</b>에서도 바로 갈 수 있어요.</p></details>
    <details><summary>종목이 하나도 안 나와요</summary><p>조건에 맞는 종목이 없는 날이에요. <b>넓게 보기</b>로 바꿔 다시 조회해 보세요. 종목이 늘어나는 대신 조건은 느슨해져요.</p></details>
    <details><summary>조회가 오래 걸려요</summary><p>처음 조회할 때는 전체 종목 시세를 새로 받아서 오래 걸려요. 곧이어 다시 조회하면 빨라요. 5일선 지지는 30일치를 받아서 더 걸려요.</p></details>
    <details><summary>'장중 잠정'이 뭐예요?</summary><p>장이 끝나기 전이라 오늘 가격과 거래량이 계속 바뀐다는 뜻이에요. 장이 끝난 뒤 다시 조회하면 결과가 달라질 수 있어요.</p></details>
    <details><summary>매일 직접 조회해야 하나요?</summary><p>평일 오후 4시 30분쯤 서버가 기본 조건으로 한 번 조회해 둬요. 앱을 열어 <b>찾기</b>로 가면 그 결과가 바로 나와요.</p></details>
    <details><summary>찜 알림은 언제 확인하나요?</summary><p>앱을 열 때 확인하고, 평일 장중에 화면을 켜 두면 10분마다 다시 확인해요. 같은 종목이 같은 상태로 여러 번 바뀌면 하루 한 번만 알리고, 나머지는 <b>모아 보기</b>에 횟수로 적어요. 슬랙·디스코드로 받으면 되풀이된 횟수는 장 마감 글에 한 줄로 와요. 손절가 아래로 내려오면 추천이 끝났다고 한 번 알려요.</p></details>
    <details><summary>목록에 없는 종목도 볼 수 있나요?</summary><p>아래 메뉴 <b>종목 확인</b>에 종목명이나 6자리 코드를 넣으세요. 눌림목인지, 5일선 지지인지와 안 맞는 조건을 알려 주고, 차트도 열 수 있어요.</p></details>
    <details><summary>조건을 바꿨더니 이상해졌어요</summary><p>조회 조건의 <b>세부 조건 직접 바꾸기</b>를 펴고 <b>기본값으로 되돌리기</b>를 누르면 처음 조건으로 돌아가요.</p></details>
    <details><summary>'토큰'이나 '서버' 오류가 나와요</summary><p>인터넷 연결을 먼저 확인하고, ⚙ 설정에서 <b>연결 확인</b>을 눌러 보세요. 토큰은 내 서버에 들어가는 비밀번호예요.</p></details>
    <details><summary>글자가 어두워서 안 보여요</summary><p>⚙ 설정에서 <b>밝은 화면으로</b>를 누르세요.</p></details>`],
};

// 용어: [이름, 설명]. 순서대로 '용어 풀이' 탭에 나옴
const HELP_TERMS = {
  pullback: ['눌림목', '크게 오른 주식이 잠시 쉬면서 내려온 자리예요. 다시 오르기 전에 조금 싸게 살 기회로 봐요. 다시 오르지 않고 계속 내려가는 경우도 있어요.'],
  support: ['5일선 지지', '값이 내려와도 최근 5일 평균 가격(5일선) 근처에서 다시 버티는 모양이에요. 며칠째 버티면 받쳐 주는 힘이 있다고 봐요. 5일선 아래로 떨어지면 이 모양이 깨진 거예요.'],
  risk: ['위험 정도', '지금 사서 손절가에 팔면 잃는 폭으로 나눴어요. 5%까지는 낮음, 10%까지는 보통, 그보다 크면 높음이에요. 3차 매수가 아래로 내려온 종목은 폭이 작아도 높음이에요. 낮음이라고 손실이 안 나는 것은 아니에요.'],
  surge: ['급등', '하루에 크게 오른 것이에요. 기본 조건은 하루 15% 이상이에요. 숫자를 올리면 더 세게 오른 종목만 나와요.'],
  drop: ['고점에서 하락 (고가 대비)', '급등 뒤 가장 높았던 가격에서 지금까지 내려온 폭이에요. 너무 적으면 아직 비싸고, 너무 크면 힘이 빠진 것으로 봐요.'],
  after: ['경과일', '급등한 날부터 지난 거래일 수예요. 주말과 쉬는 날은 세지 않아요. 최대를 0으로 두면 제한이 없어요.'],
  split: ['1차·2차·3차 매수가', '한 번에 다 사지 않고 세 번에 나눠 사는 가격이에요. 눌림목은 급등으로 오른 폭의 38%쯤 내려온 값이 1차, 절반 내려온 값이 3차, 그 가운데가 2차예요. 5일선 지지는 5일선이 1차, 5일선보다 1.5% 아래가 3차예요.'],
  stop: ['손절가', '손해가 더 커지기 전에 파는 가격이에요. 눌림목은 급등 전날 종가, 5일선 지지는 5일선보다 3% 아래예요.'],
  target: ['목표가', '이익을 보고 팔 가격이에요. 눌림목은 급등 뒤 최고가예요. 5일선 지지는 최근 20일 최고가이고, 그 값이 너무 가까우면 1차 매수가보다 10% 위예요.'],
  rr: ['손익비', '지금 사서 목표가에 팔 때의 이익을, 손절가에 팔 때의 손해로 나눈 값이에요. 1:2면 이익이 손해의 2배예요. 1보다 작으면 얻을 것보다 잃을 것이 커요.'],
  why: ['매수 근거', '좋은 눌림목(또는 5일선 지지)의 조건을 몇 개나 갖췄는지 센 거예요. 5/6이면 6개 가운데 5개가 맞아요. 누르면 하나씩 설명이 나와요.'],
  volume: ['거래량', '그날 사고판 주식 수예요. 급등한 날 많을수록 관심이 컸다는 뜻이에요.'],
  volmult: ['급등일 거래량 배수', '급등한 날 거래량이 평소의 몇 배인지예요. 3이면 평소의 3배 이상인 종목만 나와요. 0이면 보지 않아요.'],
  voldry: ['조정 거래량', '내려오는 동안의 하루 평균 거래량이 급등일의 얼마인지예요. 0.4면 40% 이하인 종목만 나와요. 적을수록 급하게 파는 사람이 적다고 봐요. 0이면 보지 않아요.'],
  obv: ['OBV', '오른 날 거래량은 더하고 내린 날 거래량은 빼서 쌓은 선이에요. 가격이 내려와도 이 선이 버티면 산 사람들이 아직 들고 있다고 짐작해요. 실제 누가 샀는지 보여 주는 값은 아니에요.'],
  obvkeep: ['OBV 유지율', '급등 때 쌓인 OBV가 지금 얼마나 남았는지예요. 0.9면 90% 이상 남은 종목만 나와요. 0이면 보지 않아요.'],
  obvsig: ['OBV 신호선', 'OBV의 9일 평균이에요. OBV가 이 선보다 위면 최근 사는 힘이 조금 더 세다고 봐요.'],
  base: ['급등 전날 종가', '급등하기 바로 전날의 마지막 가격이에요. 이보다 내려가면 오른 만큼을 다 잃은 거라 눌림목으로 보지 않아요.'],
  ma5: ['5일선', '최근 5거래일 종가의 평균을 이은 선이에요. 값이 이 선 위에 머물면 짧은 흐름이 좋다고 봐요. 20일선은 약 한 달, 60일선은 약 석 달 평균이에요.'],
  touch: ['5일선 터치', '하루 중 가격이 5일선 가까이(1.5% 안) 내려온 날이에요. 그러고도 종가가 선을 지켰다면 받쳐 주는 힘이 있다고 봐요.'],
  attention: ['주목도', '검색 순위, 거래대금, 뉴스, 테마 순위, 외국인·기관 매매, 1년 최고가와 거리 여섯 가지를 봐요. 여섯 가운데 넷 이상 맞으면 주목받는 종목으로 봐요. 관심이 많다는 뜻이지 오른다는 뜻은 아니에요.'],
  theme: ['테마', '같은 이야깃거리로 함께 움직이는 종목 묶음이에요. 보안주, 반도체 같은 것이에요. 테마 전체가 오르는 날에는 속한 종목도 같이 오르기 쉽고, 식을 때도 같이 내려가기 쉬워요.'],
  value: ['거래대금', '하루 동안 사고판 금액이에요. 너무 적으면 원하는 가격에 사고팔기 어려워요.'],
  market: ['시장 흐름', '코스피·코스닥 지수가 20일 평균보다 위이고 20일 평균이 60일 평균보다 위면 상승, 둘 다 아래면 하락, 그 밖은 섞임이에요. 시장이 내릴 때는 좋아 보이는 종목도 같이 내려가기 쉬워요.'],
  top3: ['오늘의 3종목', '매수가에 가까운 후보를 목록과 같은 점수(검색기 60점, 주목도·테마·뉴스·재무 10점씩)로 셋을 골라요. 두 검색기에 모두 나오면 5점을 더해요. 투자경고·위험 종목은 빼요. 이 비율은 임의로 정한 값이라 아직 맞는지 몰라요.'],
  spans: ['며칠 뒤 등락률', '추천한 날 종가에 샀다고 보고 5·10·20거래일 뒤 종가와 비교한 평균이에요. 세금과 수수료는 빼지 않았어요. 작은 글씨 <b>대비</b>는 같은 기간 지수가 움직인 폭을 뺀 값이에요.'],
  follow: ['따라 샀다면', '다음 거래일부터 1차·2차·3차 매수가에 닿을 때마다 3분의 1씩 사고, 목표가나 손절가에 닿으면 판 것으로 계산해요. 같은 날 둘 다 닿으면 손절로 봐요. 20거래일이 지나면 그날 종가에 판 것으로 봐요.'],
  day: ['기준일', '어느 날 시세로 찾을지예요. 비워 두면 가장 최근 거래일이에요.'],
};

const TERM_PICS = {
  pullback: HELP_PIC,
  support: `<svg class="help-pic" viewBox="0 0 320 150" role="img" aria-label="5일선 지지 예시 그림: 주가가 5일 평균선 위에서 천천히 오르는 모습">
    <path d="M18 118 Q90 100 160 80 T302 42" fill="none" stroke="#facc15" stroke-width="2.5"/>
    <g class="p-up">
      <rect x="44" y="96" width="12" height="14"/><rect x="92" y="84" width="12" height="16"/>
      <rect x="140" y="68" width="12" height="18"/><rect x="188" y="58" width="12" height="16"/>
      <rect x="236" y="42" width="12" height="18"/>
    </g>
    <g class="p-down"><rect x="68" y="90" width="12" height="12"/><rect x="164" y="66" width="12" height="11"/></g>
    <g class="p-txt"><text x="160" y="136" text-anchor="middle">5일선(노란 선) 위에서 내려올 때마다 버팀</text></g>
  </svg>`,
  surge: `<svg class="help-pic" viewBox="0 0 320 140" role="img" aria-label="급등 예시 그림: 하루에 거래량과 함께 크게 오른 모습">
    <g class="p-down"><rect x="44" y="88" width="14" height="14"/><rect x="74" y="90" width="14" height="12"/></g>
    <g class="p-surge"><path d="M126 24v78"/><rect x="118" y="30" width="16" height="68"/></g>
    <g class="p-up"><rect x="164" y="36" width="14" height="18"/><rect x="194" y="42" width="14" height="14"/></g>
    <g class="p-txt"><text x="126" y="124" text-anchor="middle">하루 +15% 이상 급등</text></g>
  </svg>`,
  obv: `<svg class="help-pic" viewBox="0 0 320 140" role="img" aria-label="OBV 예시 그림: 가격은 내려와도 OBV 선은 높게 유지되는 모습">
    <path d="M24 96 L96 42 L180 68 L280 58" fill="none" stroke="#94a3b8" stroke-width="2" stroke-dasharray="4 3"/>
    <path d="M24 102 L96 36 L180 42 L280 34" fill="none" stroke="#a855f7" stroke-width="2.5"/>
    <g class="p-txt"><text x="24" y="128">가격(점선): 내려옴</text><text x="180" y="128" fill="#a855f7">OBV(보라 선): 버팀</text></g>
  </svg>`,
  voldry: `<svg class="help-pic" viewBox="0 0 320 140" role="img" aria-label="조정 거래량 감소 예시 그림: 급등일 뒤 거래량 막대가 크게 줄어든 모습">
    <rect x="34" y="90" width="18" height="22" fill="#64748b"/>
    <rect x="68" y="24" width="22" height="88" fill="#f59e0b"/>
    <rect x="108" y="80" width="18" height="32" fill="#3b82f6"/>
    <rect x="142" y="92" width="18" height="20" fill="#3b82f6"/>
    <rect x="176" y="98" width="18" height="14" fill="#3b82f6"/>
    <rect x="210" y="100" width="18" height="12" fill="#3b82f6"/>
    <g class="p-txt"><text x="79" y="130" text-anchor="middle">급등일</text><text x="178" y="130" text-anchor="middle">내려올 때 거래 줄어듦</text></g>
  </svg>`,
};

const Help = {
  dlg: null,
  build() {
    const d = document.createElement('dialog');
    d.className = 'help';
    d.setAttribute('aria-labelledby', 'helpTitle');
    d.innerHTML = '<div class="help-head"><h2 id="helpTitle"></h2><button type="button" class="icon" data-help-close aria-label="도움말 닫기">✕</button></div>' +
      `<nav class="help-tabs" aria-label="도움말 목차">${Object.entries(HELP_TABS).map(([k, [t]]) => `<button type="button" class="chip" data-help="${k}">${t}</button>`).join('')}</nav>` +
      '<div class="help-body" tabindex="-1"></div>';
    d.addEventListener('click', (e) => { if (e.target === d || e.target.closest('[data-help-close]')) d.close(); });
    document.body.appendChild(d);
    this.dlg = d;
  },
  open(key) {
    if (!this.dlg) this.build();
    const d = this.dlg, body = d.querySelector('.help-body');
    const term = HELP_TERMS[key];
    const tab = term ? '' : HELP_TABS[key] ? key : 'start';
    d.classList.toggle('one', !!term);
    d.querySelector('#helpTitle').textContent = term ? term[0] : '도움말';
    const pic = TERM_PICS[key] || '';
    body.innerHTML = term ? `${pic}<p>${term[1]}</p><button type="button" class="ghost small" data-help="terms">다른 용어 보기</button>`
      : tab === 'terms' ? `<dl>${Object.values(HELP_TERMS).map(([t, s]) => `<dt>${t}</dt><dd>${s}</dd>`).join('')}</dl>` : HELP_TABS[tab][1];
    d.querySelectorAll('.help-tabs button').forEach((b) => {
      b.classList.toggle('on', b.dataset.help === tab);
      if (b.dataset.help === tab) b.setAttribute('aria-current', 'true'); else b.removeAttribute('aria-current');
    });
    if (!d.open) d.showModal();
    body.scrollTop = 0;
    const on = d.querySelector('.help-tabs .on');
    if (on) on.scrollIntoView({ block: 'nearest', inline: 'center' });
  },
};

// 글 속의 어려운 말을 누르면 설명이 올라오게 감쌈 (글은 여기서 esc 처리). 긴 말이 먼저 맞도록 순서대로
const TERM_WORDS = [['OBV 유지율', 'obvkeep'], ['OBV 신호선|신호선|사는 힘', 'obvsig'], ['OBV|산 물량', 'obv'], ['5일선 지지', 'support'], ['5일선 터치|터치', 'touch'], ['5일선|20일선|60일선', 'ma5'],
  ['눌림목', 'pullback'], ['급등일 거래량', 'volmult'], ['조정 거래량|내려올 때 거래량?', 'voldry'], ['거래대금', 'value'], ['거래량', 'volume'], ['급등 전 종가|급등 전날 종가', 'base'], ['급등', 'surge'],
  ['손익비', 'rr'], ['손절가|손절', 'stop'], ['목표가', 'target'], ['1차 매수가|매수 구간', 'split'], ['주목 조건', 'attention'], ['위험(?=$)', 'risk']];
const TERM_RE = new RegExp(TERM_WORDS.map(([w]) => `(${w})`).join('|'), 'g');
function termText(text) {
  const seen = new Set();
  return esc(text).replace(TERM_RE, (m, ...g) => {
    const key = TERM_WORDS[g.findIndex((x) => x !== undefined)][1];
    if (seen.has(key)) return m;            // 한 글에서 같은 말은 처음 것만
    seen.add(key);
    return `<span class="term" role="button" tabindex="0" data-help="${key}">${m}</span>`;
  });
}

// 화면 글 안에 넣는 작은 ? (label·summary 안에서도 되게 button 이 아닌 span)
function helpMark(key) {
  return `<span class="q" role="button" tabindex="0" data-help="${key}" aria-label="${HELP_TERMS[key][0]} 설명">?</span>`;
}
document.querySelectorAll('[data-q]').forEach((el) => el.insertAdjacentHTML('beforeend', helpMark(el.dataset.q)));

// 접기·카드 누르기보다 먼저 받아서, ? 를 눌렀을 때 뒤의 것이 같이 눌리지 않게
function onHelp(e) {
  const b = e.target.closest && e.target.closest('[data-help]');
  if (!b || (e.type === 'keydown' && (b.tagName === 'BUTTON' || (e.key !== 'Enter' && e.key !== ' ')))) return;
  e.preventDefault();
  e.stopPropagation();
  Help.open(b.dataset.help);
}
document.addEventListener('click', onHelp, true);
document.addEventListener('keydown', onHelp, true);
