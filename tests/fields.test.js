// 이름·가격·추천 이유·위험 규칙 확인: node --test tests/fields.test.js
const test = require('node:test');
const assert = require('node:assert/strict');
const F = require('../webapp/static/fields.js');

const stock = (close, stop, state = 'wait') => ({ close, buy: { stop, state } });

test('이름이 없으면 코드로, 특수문자는 안전하게', () => {
  assert.equal(F.nameOf({ code: '005930' }), '005930');
  assert.equal(F.esc('<b a="1">&'), '&lt;b a=&quot;1&quot;&gt;&amp;');
  assert.equal(F.esc(null), '');
});

test('3분할 매수가: 2차는 가운데를 호가 단위로 내림', () => {
  assert.deepEqual(F.buySplit3({ buy1: 10260, buy2: 10040 }), [10260, 10150, 10040]);
  assert.deepEqual(F.buySplit3({ buy1: 1999, buy2: 1990 }), [1999, 1994, 1990]);
  assert.equal(F.buySplit3(null), null);
  assert.match(F.buySplitText('가짜', '000001', 10149, { buy1: 10260, buy2: 10040 }), /2차 매수 10,150원/);
});

test('추천한 때', () => {
  assert.equal(F.pickWhen({ day: '2026-12-24', at: '2026-12-24 16:31' }), '12/24 16:31 추천');
  assert.equal(F.pickWhen({ day: '2026-12-24', at: '2026-12-26 10:00' }), '12/24 장 마감 추천');
  assert.equal(F.pickWhen({ day: '2026-12-24' }, '2026-12-21'), '12/21부터 추천');
});

test('추천 이유는 쉬운 말로, 매수 구간은 다른 이유가 없을 때만', () => {
  assert.equal(F.reasonLine({ reasons: ['매수 구간 안', '강한 거래량(9.7배)'] }, true), '급등일 거래량 9.7배');
  assert.equal(F.reasonLine({ reasons: ['매수 구간 안'] }, true), '매수 구간 안');
  assert.equal(F.reasonLine({}, true), '');
});

test('네 가지를 넣은 순위: 확인하지 못한 종목은 절반(20점), 두 번 넣어도 같음', () => {
  const sig = (add) => ({ add });
  const once = F.rankBySig([{ code: 'a', score: 90, rank: 1 }, { code: 'b', score: 80, rank: 2 }, { code: 'c', score: 70, rank: 3 }], { a: sig(5), b: sig(35) });
  assert.deepEqual(once.map((x) => [x.code, x.score, x.rank]), [['b', 83, 1], ['c', 62, 2], ['a', 59, 3]]);
  assert.deepEqual(F.rankBySig(once, {}).map((x) => x.score), [83, 62, 59]);
});

test('네 가지 표시: 모르는 것과 조심할 뉴스를 구분', () => {
  const sig = { alert: '', attention: { level: 'high', met: 5, seen: 6 }, theme: { known: true, rank: 3, total: 100, name: '<반도체>' },
    news: { pt: 0, recent: 9, bad: '횡령' }, finance: { pt: null, met: 0, seen: 0 } };
  assert.deepEqual(F.sigParts(sig).map((p) => [p[1], p[2], p[4]]), [['주목도', '높음', 'good'], ['테마', '강함', 'good'], ['뉴스', '조심', 'bad'], ['재무', '모름', 'none']]);
  assert.match(F.sigChips({ code: '000001', sig }, true), /&lt;반도체&gt; 3위\/100/);
  assert.equal(F.sigChips({ code: '000001' }), '');
});

test('위험 정도: 손절가까지 5%·10% 에서 나뉨', () => {
  assert.equal(F.riskOf(stock(10000, 9500)), 'low');
  assert.equal(F.riskOf(stock(10000, 9400)), 'mid');
  assert.equal(F.riskOf(stock(10000, 8900)), 'high');
  assert.equal(F.riskOf(stock(10000, 9900, 'deep')), 'high');      // 3차 아래는 폭이 작아도 높음
  assert.equal(F.riskOf({ close: 10000 }), 'high');                 // 매수가를 모르면 높음
  assert.equal(F.riskOk(stock(10000, 9400), 'low'), false);
  assert.equal(F.riskOk(stock(10000, 9400), 'mid'), true);
  assert.equal(F.riskOk(stock(10000, 8000), 'high'), true);
});

test('작은 그래프: 값이 두 개는 있어야 하고 오르내림을 구분', () => {
  assert.equal(F.sparkSvg([1]), '');
  assert.match(F.sparkSvg([100, 110]), /spark up/);
  assert.match(F.sparkSvg([110, 100]), /spark down/);
  assert.doesNotMatch(F.sparkSvg([100, 100]), /NaN/);
});

test('발견 당시 가격 대비 차이 및 등락률', () => {
  assert.deepEqual(F.priceDiff(10000, 10500), { diff: 500, pct: 5.0 });
  assert.deepEqual(F.priceDiff(10000, 9500), { diff: -500, pct: -5.0 });
  assert.deepEqual(F.priceDiff(10000, 10000), { diff: 0, pct: 0 });
  assert.equal(F.priceDiff(0, 10000), null);
  assert.equal(F.priceDiff(null, 10000), null);
  assert.equal(F.priceDiff(10000, null), null);
});

test('가격 마지막 확인 시각과 오래된 정보 판정', () => {
  const freshNow = Date.parse('2026-12-26T17:00:00+09:00');
  const s1 = F.staleStatus({ day: '2026-12-26', at: '2026-12-26 16:30' }, freshNow);
  assert.equal(s1.stale, false);
  assert.equal(s1.atText, '12/26 16:30');
  assert.equal(s1.ageText, '30분 전');

  const oldNow = Date.parse('2026-12-28T17:00:00+09:00');
  const s2 = F.staleStatus({ day: '2026-12-26', at: '2026-12-26 16:30' }, oldNow);
  assert.equal(s2.stale, true);
  assert.equal(s2.ageText, '2일 전');

  const fallback = F.staleStatus({ day: '2026-12-26' }, freshNow);
  assert.equal(fallback.atText, '12/26 장 마감');
  assert.equal(F.staleStatus(null), null);
});

test('추천 종목 원클릭 복사 글 (이름·현재가·추천 이유)', () => {
  const txt = F.pickCopyText({ code: '005930', name: '삼성전자', close: 75000, pct: 2.5, first_close: 70000, reasons: ['강한 거래량(5배)'] }, true);
  assert.match(txt, /삼성전자 \(005930\)/);
  assert.match(txt, /현재가 75,000원 \(\+2\.5%\)/);
  assert.match(txt, /발견 대비 \+5,000원 \(\+7\.1%\)/);
  assert.match(txt, /추천 이유: 급등일 거래량 5배/);
});

test('종목별 알림 시간대 확인', () => {
  assert.equal(F.inAlertWindow('09:30', '', ''), true);
  assert.equal(F.inAlertWindow('09:30', '09:00', '10:00'), true);
  assert.equal(F.inAlertWindow('10:01', '09:00', '10:00'), false);
  assert.equal(F.inAlertWindow('15:00', '14:00', ''), true);
  assert.equal(F.inAlertWindow('13:59', '14:00', ''), false);
});

test('패턴 한 줄 쉬운 뜻', () => {
  assert.equal(F.patternBrief('pb')[0], '눌림목');
  assert.equal(F.patternBrief('ma5')[0], '5일선 지지');
});

