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
