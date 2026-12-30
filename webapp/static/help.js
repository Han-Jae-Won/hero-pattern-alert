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
  start: ['처음이에요', `
    <p><b>크게 오른 뒤 잠시 쉬는 종목(눌림목)</b>을 찾아서, 얼마에 사고 얼마에 팔지 알려 주는 앱이에요.</p>
    ${HELP_PIC}
    <h3>이렇게 쓰세요</h3>
    <ol>
      <li><b>오늘</b>에서 오늘의 3종목을 봐요.</li>
      <li><span class="bstat zone">매수 구간</span>이라고 적힌 종목을 눌러 차트를 봐요.</li>
      <li>마음에 들면 <b>☆</b>를 눌러 찜해요. 살 만한 가격이 되면 <b>오늘</b> 화면에 알려 줘요.</li>
    </ol>
    <h3>더 궁금할 때</h3>
    <ul>
      <li>화면에서 <b>점선 밑줄</b>이 있는 말이나 <b>?</b>를 누르면 뜻이 바로 나와요.</li>
      <li>위의 찾기 칸에 궁금한 말을 넣어도 돼요.</li>
    </ul>
    <p><button type="button" class="ghost small" data-help="signs">화면의 표시 뜻 보기</button> <button type="button" class="ghost small" data-help="where">어디에 있는지 찾기</button></p>
    <p class="hint">계산으로 고른 참고 자료예요. 수익을 보장하지 않으니 투자 판단은 직접 하세요.</p>`],
  signs: ['표시 뜻', ''],
  find: ['종목 찾기', `
    <h3>두 가지 방법으로 찾아요</h3>
    <dl>
      <dt>눌림목</dt><dd>이미 크게 오른 뒤 잠시 내려온 종목이에요. 조금 싸게 사려는 방법이에요.</dd>
      <dt>5일선 지지</dt><dd>아직 크게 오르지 않고 천천히 오르는 종목이에요. 미리 사려는 방법이에요.</dd>
    </dl>
    <p>두 방법 모두 <b>코스닥 종목만</b> 골라요. 코스피 종목은 빼요.</p>
    <h3>결과 보는 법</h3>
    <ol>
      <li><b>찾기</b>를 열면 마지막 장 마감 결과가 바로 나와요. 지금 가격으로 다시 찾으려면 <b>↻ 다시 조회</b>를 누르세요.</li>
      <li><b>1순위</b>부터 보되, 색깔 표시가 <span class="bstat zone">매수 구간</span>인지 함께 보세요.</li>
      <li>카드를 누르면 차트가 열려요.</li>
    </ol>
    <h3>더 알아보기</h3>
    <details><summary>순위는 어떻게 정해요?</summary><p>100점 만점 점수가 높은 순서예요. 차트 모양이 60점, <b>주목도·테마·뉴스·재무</b>가 10점씩이에요. 네 가지는 조금 늦게 확인돼서 순위가 한 번 바뀔 수 있어요. 점수 비율은 임의로 정한 값이에요.</p></details>
    <details><summary>위험한 종목은 빼고 보고 싶어요</summary><p><b>찾기</b> 위쪽에서 위험을 <b>낮음</b>이나 <b>보통</b>으로 고르세요. 추천 성적표와 슬랙·디스코드 알림은 이 선택과 관계없이 전부 다뤄요.</p></details>
    <details><summary>종목을 더 많이, 또는 더 적게 보고 싶어요</summary><p><b>조회 조건</b>을 눌러 펼치고 버튼 하나를 고른 뒤 파란 <b>조회</b> 버튼을 누르세요. <b>넓게 보기</b>는 많이 찾아요. 눌림목의 <b>단타 기본</b>은 며칠만 쉰 종목, <b>스윙 여유</b>는 10일까지 쉰 종목이에요. 5일선 지지의 <b>엄격하게</b>는 더 확실한 것만 찾아요.</p></details>
    <details><summary>카드에 숫자를 더 보고 싶어요</summary><p><b>자세히</b>를 누르세요. 급등한 날, 거래량 같은 숫자와 <b>매수가 복사</b>, <b>몇 주 살까</b>, <b>가상으로 담기</b> 버튼이 나와요. 한 번 더 누르면 간단해져요.</p></details>
    <details><summary>이 조건이 예전에는 잘 맞았나요?</summary><p><b>조회 조건</b> 안의 <b>과거 성적 확인</b>을 누르세요. 지금 조건으로 골랐던 종목이 그 뒤 올랐는지 내렸는지 세어 줘요.</p></details>`],
  chart: ['차트 보기', `
    ${HELP_PIC}
    <h3>이것만 보면 돼요</h3>
    <dl>
      <dt>초록 띠</dt><dd>살 만한 가격이에요. 가격이 이 띠 안에 있으면 <b>매수 구간</b>이에요.</dd>
      <dt>빨간 점선</dt><dd>손절가예요. 여기까지 내려오면 손해가 더 커지기 전에 파는 가격이에요.</dd>
      <dt>막대 색</dt><dd><b class="up">빨강</b>은 오른 날, <b class="down">파랑</b>은 내린 날, <b class="surge">주황</b>은 급등한 날이에요.</dd>
    </dl>
    <h3>좋은 모양인지 볼 때</h3>
    <dl>
      <dt>거래량</dt><dd>급등한 날 크게 늘고, 내려오는 동안 줄면 좋아요.</dd>
      <dt>보라 선 (OBV)</dt><dd>가격이 내려와도 이 선이 크게 꺾이지 않으면 좋아요.</dd>
      <dt>✓ · ✗ · …</dt><dd>맨 위 줄에 있어요. ✓는 좋음, ✗는 부족함, …는 더 지켜봐야 한다는 뜻이에요.</dd>
      <dt>파란 점 (추천)</dt><dd>이 앱이 처음 추천한 날이에요. 추천 목록에서 연 차트에만 나와요.</dd>
    </dl>
    <h3>눌러 보세요</h3>
    <ul>
      <li><b>맨 위 줄</b>: 쉬운 설명, 매수가 복사, 몇 주 살까, 매매 일지에 적기, 메모</li>
      <li><b>분석</b>: 테마, 뉴스, 재무를 모아 보기</li>
      <li><b>차트를 짚기</b>: 그날 가격 보기</li>
      <li><b>‹ ›</b>: 이전·다음 종목 (맨 위 줄을 옆으로 밀어도 돼요)</li>
      <li><b>35일·3M·6M·1Y</b>: 보는 기간 (3달·6달·1년)</li>
    </ul>`],
  record: ['기록', `
    <dl>
      <dt>★ 찜한 종목</dt><dd>☆를 누른 종목이 모두 모여요. 매수가에 가까운 종목이 위에 와요. <b>↻ 전체 갱신</b>을 누르면 지금 가격으로 바꿔요. ★를 누르면 찜에서 빠지고, 잘못 눌렀으면 아래에 나오는 <b>되돌리기</b>를 누르세요.</dd>
      <dt>매매 일지</dt><dd>실제로 산 종목을 적는 곳이에요. <b>＋ 매매 적기</b>로 산 날, 가격, 수량을 적고, 팔면 <b>팔았어요</b>를 누르세요. 여러 번 나눠 샀으면 평균 가격과 전체 수량으로 적으세요.</dd>
      <dt>메모</dt><dd><b>＋ 메모 쓰기</b>로 생각을 적어 두세요. 종목마다 하나씩 적을 수 있고, 종목 없이 적어도 돼요.</dd>
      <dt>가상 매매</dt><dd>돈을 쓰지 않고 산 것처럼 담아 보는 곳이에요. 담을 때의 마지막 시세로 적히고, 매매 일지 성적과 섞이지 않아요.</dd>
      <dt>추천 성적표</dt><dd>앱이 추천한 종목이 5일·10일·20일 뒤 얼마나 움직였는지 보여 줘요. 평일마다 자동으로 쌓여요. 아래쪽에 <b>지난 추천</b>도 있어요.</dd>
    </dl>
    <h3>더 알아보기</h3>
    <details><summary>성적표의 '대비'는 뭐예요?</summary><p>같은 기간 코스피·코스닥 지수보다 얼마나 나았는지예요. +면 시장보다 나았다는 뜻이에요.</p></details>
    <details><summary>같은 종목이 여러 날 추천되면요?</summary><p>같은 급등으로 여러 날 나온 종목은 처음 나온 날만 성적표에 적어요.</p></details>
    <details><summary>매매 일지에 적으면 뭐가 좋아요?</summary><p>어떤 이유로 샀을 때, 시장이 어땠을 때 잘됐는지 내 성적을 모아 보여 줘요. 끝난 매매는 판 달로 묶어 줘요.</p></details>`],
  where: ['어디에 있나요', `
    <h3>아래 메뉴 네 개</h3>
    <dl>
      <dt>🏠 오늘</dt><dd>시장 흐름, 찜 알림, 오늘의 3종목</dd>
      <dt>🔍 찾기</dt><dd>눌림목·5일선 지지 종목 목록</dd>
      <dt>✅ 종목 확인</dt><dd>궁금한 종목 하나를 넣어 확인</dd>
      <dt>📒 기록</dt><dd>찜한 종목, 매매 일지, 메모, 가상 매매, 추천 성적표</dd>
    </dl>
    <h3>찾는 것이 안 보일 때</h3>
    <dl>
      <dt>눌림목 · 5일선 지지 고르기</dt><dd><b>찾기</b> 맨 위 큰 버튼 두 개</dd>
      <dt>위험 낮음 · 보통 · 높음</dt><dd><b>찾기</b> 맨 위, 검색기 버튼 바로 아래</dd>
      <dt>단타 기본 · 스윙 여유 · 넓게 보기</dt><dd><b>찾기 → 조회 조건</b></dd>
      <dt>급등 %, 기준일 같은 숫자</dt><dd><b>찾기 → 조회 조건 → 세부 조건 직접 바꾸기</b></dd>
      <dt>종목 이름으로 찾기 · 두 종목 비교</dt><dd><b>찾기</b> 종목 목록 바로 위. <b>비교</b>를 누르고 종목 두 개를 누르세요.</dd>
      <dt>목록 복사</dt><dd><b>찾기 → 자세히</b></dd>
      <dt>분석</dt><dd>종목을 누르면 나오는 차트 바로 위 파란 버튼</dd>
      <dt>몇 주 살까 · 가상으로 담기 · 매수가 복사</dt><dd>차트 맨 위 줄을 눌러 펼치기</dd>
      <dt>종목별 알림 켜기·끄기 · 알림 받을 시간</dt><dd><b>오늘</b>의 찜 알림 맨 아래 줄. <b>기록 → 찜한 종목</b>의 🔔로도 켜고 꺼요.</dd>
      <dt>지난 추천</dt><dd><b>기록 → 추천 성적표</b> 아래쪽</dd>
      <dt>밝은 화면 · 토큰 · 알림 시험</dt><dd>맨 위 ⚙ 설정 (<b>기록</b> 화면에는 없어요)</dd>
    </dl>`],
  terms: ['용어 풀이', ''],
  faq: ['안 될 때', `
    <details><summary>종목이 하나도 안 나와요</summary><p>고장이 아니라 조건에 맞는 종목이 없는 날이에요. <b>넓게 보기</b>로 바꿔 다시 조회해 보세요.</p></details>
    <details><summary>조회가 오래 걸려요</summary><p>처음에는 전체 종목 가격을 새로 받아서 오래 걸려요. 바로 다시 조회하면 빨라요.</p></details>
    <details><summary>매일 직접 조회해야 하나요?</summary><p>아니요. 평일 오후 4시 30분쯤 자동으로 찾아 둬요. 앱을 열면 그 결과가 바로 나와요.</p></details>
    <details><summary>찜 알림은 언제 와요?</summary><p>앱을 열 때 확인하고, 평일 장중에 화면을 켜 두면 10분마다 다시 확인해요. 같은 종목의 같은 알림은 하루 한 번만 와요. 되풀이된 것은 <b>모아 보기</b>에 횟수로 적혀요.</p></details>
    <details><summary>목록에 없는 종목도 볼 수 있나요?</summary><p>아래 메뉴 <b>종목 확인</b>에 종목명이나 6자리 코드를 넣으세요. 안 맞는 조건이 무엇인지도 알려 줘요.</p></details>
    <details><summary>조건을 바꿨더니 이상해졌어요</summary><p><b>찾기 → 조회 조건 → 세부 조건 직접 바꾸기</b>에서 <b>기본값으로 되돌리기</b>를 누르세요.</p></details>
    <details><summary>'토큰'이나 '서버' 오류가 나와요</summary><p>인터넷 연결을 먼저 확인하고, ⚙ 설정에서 <b>연결 확인</b>을 눌러 보세요. 토큰은 내 서버에 들어가는 비밀번호예요.</p></details>
    <details><summary>글자가 어두워서 안 보여요</summary><p>⚙ 설정에서 <b>밝은 화면으로</b>를 누르세요.</p></details>`],
};

// '표시 뜻' 탭: [묶음 제목, [[HELP_TERMS 열쇠, 화면에 나오는 모양], ...]]. 화면에서 그 표시를 눌러도 같은 글이 나옴
const HELP_SIGNS = [
  ['새로 나온 것', [
    ['new_alert', '<span class="new-badge">새 알림</span>'],
    ['new_pick', '<span class="new-badge fresh-badge">새 추천</span>'],
    ['new_list', '🆕 새로']]],
  ['지금 사도 되는 가격인지', [
    ['st_zone', '<span class="bstat zone">매수 구간</span>'],
    ['st_wait', '<span class="bstat wait">기다리기</span>'],
    ['st_near', '<span class="bstat wait">1차 임박</span>'],
    ['st_deep', '<span class="bstat deep">주의 · 3차 아래</span>'],
    ['st_broken', '<span class="bstat broken">근거 깨짐 · 손절선 이탈</span>']]],
  ['가격을 언제 확인했는지', [
    ['provisional', '장중 잠정'],
    ['stale', '⚠️ 오래된 정보']]],
  ['그 밖의 표시', [
    ['star', '☆ ★ 🔔 🔕'],
    ['found', '발견 → 현재'],
    ['spark', '이름 옆 작은 그래프'],
    ['sigs', '주목도 · 테마 · 뉴스 · 재무']]],
];

// 용어: [이름, 설명]. 순서대로 '용어 풀이' 탭에 나옴 (HELP_SIGNS 에 있는 것은 '표시 뜻' 탭에)
const HELP_TERMS = {
  new_alert: ['새 알림', '찜한 종목의 상태가 <b>방금 바뀌었다</b>는 뜻이에요. 살 만한 가격에 들어왔거나(매수 구간), 거의 다 왔거나(1차 임박), 손절가 아래로 내려갔을 때(손절선 이탈) 붙어요. 무엇이 바뀌었는지는 바로 앞 색깔 표시에 적혀 있어요. 다음에 다시 확인하면 사라져요.'],
  new_pick: ['새 추천', '아직 <b>열어 보지 않은</b> 추천 종목이에요. 차트를 한 번 열면 사라져요. 오늘 처음 추천됐다는 뜻은 아니에요.'],
  new_list: ['🆕 새로', '바로 전 조회일 목록에는 없다가 이번에 들어온 종목이에요. 누르면 그 종목만 볼 수 있어요.'],
  st_zone: ['매수 구간', '지금 가격이 <b>살 만한 가격대</b>에 있어요. 한 번에 사지 말고 1차·2차·3차로 나눠 사는 가격을 함께 보세요. 꼭 오른다는 뜻은 아니에요.'],
  st_wait: ['기다리기', '아직 비싸요. 적힌 %만큼 더 내려오면 1차 매수가예요. ☆로 찜해 두면 가격이 왔을 때 알려 줘요.'],
  st_near: ['1차 임박', '1차 매수가까지 <b>2% 안쪽</b>으로 남았어요. 곧 살 만한 가격이 될 수 있으니 지켜보세요.'],
  st_deep: ['주의 (3차 아래)', '살 만한 가격대보다 더 내려왔어요. 손절가에 가까워서 새로 사기에는 조심할 자리예요.'],
  st_broken: ['근거 깨짐 (손절선 이탈)', '손절가 아래로 내려갔거나, 받쳐 주던 5일선이 무너졌어요. 추천한 이유가 사라진 거라 <b>새로 사지 않는 자리</b>예요.'],
  provisional: ['장중 잠정', '장이 아직 끝나지 않아 오늘 가격과 거래량이 계속 바뀌는 중이에요. 장이 끝난 뒤 다시 조회하면 결과가 달라질 수 있어요.'],
  stale: ['오래된 정보', '가격을 확인한 지 오래됐어요. 옆의 <b>최신 가격 확인</b>을 누르면 지금 가격으로 다시 찾아요.'],
  star: ['찜과 종 모양', '☆를 누르면 ★로 바뀌고 찜한 종목이 돼요. 🔔는 그 종목의 알림이 켜져 있다는 뜻이고, 누르면 🔕로 바뀌어 찜은 그대로 두고 알림만 꺼요.'],
  found: ['발견 → 현재', '앱이 처음 추천한 날의 마지막 가격과 지금 가격을 견준 거예요. +면 추천한 뒤 올랐다는 뜻이에요.'],
  spark: ['작은 그래프', '최근 20거래일쯤의 가격이에요. 처음보다 올랐으면 빨강, 내렸으면 파랑이에요.'],
  sigs: ['주목도 · 테마 · 뉴스 · 재무', '사람들이 관심을 두는 종목인지 보는 네 가지예요. 초록은 좋음, 노랑은 보통, 회색은 약하거나 모름, 주황은 조심이에요. 뉴스의 <b>조심</b>은 제목에 횡령, 유상증자 같은 말이 있다는 뜻이에요. 누르면 자세한 분석이 열려요.'],
  pullback: ['눌림목', '크게 오른 주식이 잠시 쉬면서 내려온 자리예요. 다시 오르기 전에 조금 싸게 살 기회로 봐요. 다시 오르지 않고 계속 내려가는 경우도 있어요.'],
  support: ['5일선 지지', '가격이 내려와도 최근 5일 평균 가격(5일선) 근처에서 다시 버티는 모양이에요. 여러 날 버틸수록 받쳐 주는 힘이 있다고 봐요. 5일선 아래로 떨어지면 이 모양이 깨진 거예요.'],
  risk: ['위험 정도', '지금 샀다가 손절가에 팔면 얼마나 잃는지예요. 5%까지는 낮음, 10%까지는 보통, 그보다 크면 높음이에요. 3차 매수가 아래로 내려온 종목은 항상 높음이에요. 낮음이라고 손실이 안 나는 것은 아니에요.'],
  surge: ['급등', '하루에 크게 오른 것이에요. 기본 조건은 하루 15% 이상이에요. 숫자를 올리면 더 세게 오른 종목만 나와요.'],
  drop: ['고점에서 하락 (고가 대비)', '급등 뒤 가장 비쌌던 가격에서 얼마나 내려왔는지예요. 10,000원까지 올랐다가 지금 9,000원이면 10%예요. 너무 적으면 아직 비싸고, 너무 크면 힘이 빠진 것으로 봐요.'],
  after: ['경과일', '급등한 날부터 지난 거래일 수예요. 주말과 쉬는 날은 세지 않아요. 최대를 0으로 두면 제한이 없어요.'],
  split: ['1차·2차·3차 매수가', '한 번에 다 사지 않고 세 번에 나눠 사는 가격이에요. 10,000원에서 12,000원으로 급등했다면 1차는 11,200원쯤, 3차는 11,000원, 2차는 그 가운데예요. 5일선 지지는 5일선이 1차, 5일선보다 1.5% 아래가 3차예요.'],
  stop: ['손절가', '손해가 더 커지기 전에 파는 가격이에요. 눌림목은 급등하기 전날의 마지막 가격, 5일선 지지는 5일선보다 3% 아래예요.'],
  target: ['목표가', '이익을 보고 팔 가격이에요. 눌림목은 급등 뒤 최고가예요. 5일선 지지는 최근 20일 최고가이고, 그 값이 너무 가까우면 1차 매수가보다 10% 위예요.'],
  rr: ['손익비', '벌 수 있는 돈과 잃을 수 있는 돈을 견준 값이에요. 1:2면 목표가에 팔 때 버는 돈이 손절가에 팔 때 잃는 돈의 2배예요. 1:1보다 작으면 얻을 것보다 잃을 것이 커요.'],
  why: ['매수 근거', '좋은 모양의 조건을 몇 개나 갖췄는지 센 거예요. 5/6이면 6개 가운데 5개가 맞아요. 누르면 하나씩 설명이 나와요.'],
  volume: ['거래량', '그날 사고판 주식 수예요. 급등한 날 많을수록 관심이 컸다는 뜻이에요.'],
  volmult: ['급등일 거래량 배수', '급등한 날 거래량이 평소의 몇 배인지예요. 3이면 평소의 3배 이상인 종목만 나와요. 0이면 보지 않아요.'],
  voldry: ['조정 거래량', '내려오는 동안의 하루 평균 거래량이 급등일의 얼마인지예요. 0.4면 40% 이하인 종목만 나와요. 적을수록 급하게 파는 사람이 적다고 봐요. 0이면 보지 않아요.'],
  obv: ['OBV', '사는 힘이 남아 있는지 짐작하는 선이에요. 오른 날 거래량은 더하고 내린 날 거래량은 빼서 그려요. 가격이 내려와도 이 선이 버티면, 산 사람들이 아직 들고 있다고 짐작해요. 실제로 누가 샀는지 보여 주는 값은 아니에요.'],
  obvkeep: ['OBV 유지율', '급등 때 쌓인 OBV가 지금 얼마나 남았는지예요. 0.9면 90% 이상 남은 종목만 나와요. 0이면 보지 않아요.'],
  obvsig: ['OBV 신호선', 'OBV의 9일 평균이에요. OBV가 이 선보다 위면 최근 사는 힘이 조금 더 세다고 봐요.'],
  base: ['급등 전날 종가', '급등하기 바로 전날의 마지막 가격이에요. 이보다 내려가면 오른 만큼을 다 잃은 거라 눌림목으로 보지 않아요.'],
  ma5: ['5일선', '최근 5거래일 종가의 평균을 이은 선이에요. 값이 이 선 위에 머물면 짧은 흐름이 좋다고 봐요. 20일선은 약 한 달, 60일선은 약 석 달 평균이에요.'],
  touch: ['5일선 터치', '하루 중 가격이 5일선 가까이(1.5% 안) 내려온 날이에요. 그러고도 종가가 선을 지켰다면 받쳐 주는 힘이 있다고 봐요.'],
  attention: ['주목도', '사람들이 얼마나 관심을 두는지예요. 검색 순위, 거래대금, 뉴스, 테마 순위, 외국인·기관 매매, 1년 최고가와 거리 여섯 가지 가운데 넷 이상 맞으면 주목받는 종목으로 봐요. 오른다는 뜻은 아니에요.'],
  theme: ['테마', '같은 이야깃거리로 함께 움직이는 종목 묶음이에요. 보안주, 반도체 같은 것이에요. 테마 전체가 오르는 날에는 속한 종목도 같이 오르기 쉽고, 식을 때도 같이 내려가기 쉬워요.'],
  value: ['거래대금', '하루 동안 사고판 금액이에요. 너무 적으면 원하는 가격에 사고팔기 어려워요.'],
  market: ['시장 흐름', '코스피·코스닥 지수가 20일 평균보다 위이고 20일 평균이 60일 평균보다 위면 상승, 둘 다 아래면 하락, 그 밖은 섞임이에요. 시장이 내릴 때는 좋아 보이는 종목도 같이 내려가기 쉬워요.'],
  top3: ['오늘의 3종목', '매수가에 가까운 코스닥 종목 가운데 점수가 높은 셋이에요. 차트 모양이 60점, 주목도·테마·뉴스·재무가 10점씩이고, 두 검색기에 모두 나오면 5점을 더해요. 투자경고·위험 종목은 빼요. 점수 비율은 임의로 정한 값이라 아직 맞는지 몰라요.'],
  spans: ['며칠 뒤 등락률', '추천한 날 종가에 샀다고 보고 5·10·20거래일 뒤 종가와 비교한 평균이에요. 세금과 수수료는 빼지 않았어요. 작은 글씨 <b>대비</b>는 같은 기간 지수가 움직인 폭을 뺀 값이에요.'],
  follow: ['따라 샀다면', '다음 거래일부터 1차·2차·3차 매수가에 닿을 때마다 3분의 1씩 사고, 목표가나 손절가에 닿으면 판 것으로 계산해요. 같은 날 둘 다 닿으면 손절로 봐요. 20거래일이 지나면 그날 종가에 판 것으로 봐요.'],
  check: ['종목 확인', '궁금한 종목의 이름이나 6자리 코드를 넣으면 눌림목인지, 5일선 지지인지 알려 줘요. 안 맞으면 어떤 조건이 부족한지도 나와요. 조건은 <b>찾기</b>에서 맞춰 둔 것을 그대로 써요.'],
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
      '<div class="help-find"><input type="search" placeholder="궁금한 말 찾기 (예: 새 알림)" aria-label="도움말에서 찾기" autocomplete="off" enterkeyhint="search"></div>' +
      `<nav class="help-tabs" aria-label="도움말 목차">${Object.entries(HELP_TABS).map(([k, [t]]) => `<button type="button" class="chip" data-help="${k}">${t}</button>`).join('')}</nav>` +
      '<div class="help-body" tabindex="-1"></div>';
    d.addEventListener('click', (e) => { if (e.target === d || e.target.closest('[data-help-close]')) d.close(); });
    d.querySelector('.help-find input').addEventListener('input', (e) => { if (e.target.value.trim()) this.find(e.target.value); else this.open(this.tab); });
    document.body.appendChild(d);
    this.dlg = d;
  },
  tab: 'start',
  index: null,       // 찾기에 쓰는 [제목, 설명] 목록
  signs() {
    return HELP_SIGNS.map(([title, l]) => `<h3>${title}</h3><dl>${l.map(([k, look]) => `<dt>${look}</dt><dd>${HELP_TERMS[k][1]}</dd>`).join('')}</dl>`).join('');
  },
  // 표시 뜻에 있는 것은 빼고
  terms() {
    const signs = new Set(HELP_SIGNS.flatMap(([, l]) => l.map(([k]) => k)));
    return `<dl>${Object.entries(HELP_TERMS).filter(([k]) => !signs.has(k)).map(([, [t, s]]) => `<dt>${t}</dt><dd>${s}</dd>`).join('')}</dl>`;
  },
  // 띄어쓰기는 보지 않고, 제목에 있는 것을 먼저 보여 줌
  find(q) {
    if (!this.index) {
      const box = document.createElement('template');
      box.innerHTML = this.signs() + this.terms() + Object.values(HELP_TABS).map(([, h]) => h).join('');
      this.index = [...box.content.querySelectorAll('dt, summary')].map((t) => [t.innerHTML, t.nextElementSibling.innerHTML,
        t.textContent, t.nextElementSibling.textContent].map((x, k) => (k < 2 ? x : x.replace(/\s/g, '').toLowerCase())));
    }
    const w = q.replace(/\s/g, '').toLowerCase();
    const hit = [...this.index.filter((x) => x[2].includes(w)), ...this.index.filter((x) => !x[2].includes(w) && x[3].includes(w))];
    const body = this.dlg.querySelector('.help-body');
    body.innerHTML = hit.length ? `<dl>${hit.slice(0, 20).map(([t, s]) => `<dt>${t}</dt><dd>${s}</dd>`).join('')}</dl>`
      : `<p>'${esc(q.trim())}'에 대한 설명이 없어요. 더 짧은 말로 찾아 보세요.</p>`;
    body.scrollTop = 0;
    this.mark('');
  },
  mark(tab) {
    this.dlg.querySelectorAll('.help-tabs button').forEach((b) => {
      b.classList.toggle('on', b.dataset.help === tab);
      if (b.dataset.help === tab) b.setAttribute('aria-current', 'true'); else b.removeAttribute('aria-current');
    });
  },
  open(key) {
    if (!this.dlg) this.build();
    const d = this.dlg, body = d.querySelector('.help-body');
    const term = HELP_TERMS[key];
    const tab = term ? '' : HELP_TABS[key] ? key : 'start';
    d.classList.toggle('one', !!term);
    d.querySelector('#helpTitle').textContent = term ? term[0] : '도움말';
    const pic = TERM_PICS[key] || '';
    const sign = HELP_SIGNS.some(([, l]) => l.some(([k]) => k === key));
    body.innerHTML = term ? `${pic}<p>${term[1]}</p><button type="button" class="ghost small" data-help="${sign ? 'signs' : 'terms'}">${sign ? '다른 표시 뜻 보기' : '다른 용어 보기'}</button>`
      : tab === 'terms' ? this.terms() : tab === 'signs' ? this.signs() : HELP_TABS[tab][1];
    if (tab) { this.tab = tab; d.querySelector('.help-find input').value = ''; }
    this.mark(tab);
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
