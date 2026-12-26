// 종목 이름·가격·추천 이유를 다듬는 공통 규칙 (모든 화면에서 맨 먼저 읽음). 서버의 webapp/fields.py 와 같은 규칙이다.
// 화면이나 저장소를 건드리지 않는 계산만 둔다 (tests/fields.test.js 가 따로 불러 확인).
const fmt = {
  won: (v) => (v == null ? '-' : Math.round(v).toLocaleString('ko-KR')),
  pct: (v, sign = true) => (v == null ? '-' : (sign && v > 0 ? '+' : '') + Number(v).toFixed(1) + '%'),
  md: (d) => (d ? d.slice(5).replace('-', '/') : ''),
};

function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

const nameOf = (x) => x.name || x.code;
const RISK_NOTE = '수익이 보장되지 않고 손실이 날 수 있어요. 투자 판단은 직접 하세요.';

// 한국 주식 호가 단위 (core.tick 과 같음)
function krxTick(price) {
  for (const [lim, t] of [[2000, 1], [5000, 5], [20000, 10], [50000, 50], [200000, 100], [500000, 500]]) {
    if (price < lim) return t;
  }
  return 1000;
}

// 3분할 매수가: [1차 = buy1, 2차 = 가운데(호가 단위로 내림), 3차 = buy2]. 화면·복사 모두 이 값을 씀
function buySplit3(b) {
  if (!b || !b.buy1 || !b.buy2) return null;
  const mid = (b.buy1 + b.buy2) / 2;
  const t = krxTick(mid);
  return [b.buy1, Math.floor(mid / t) * t, b.buy2];
}

// 클립보드용 글: 종목명·코드·현재가·3분할 매수가
function buySplitText(name, code, close, b) {
  const s = buySplit3(b);
  if (!s) return '';
  return [
    `${name || code} (${code})`,
    `현재가 ${fmt.won(close)}원`,
    `1차 매수 ${fmt.won(s[0])}원`,
    `2차 매수 ${fmt.won(s[1])}원`,
    `3차 매수 ${fmt.won(s[2])}원`,
  ].join('\n');
}

// ------------------------------------------------------------------ 추천한 때와 이유
// r: 조회 결과 {day, at}. first: 처음 추천한 날 (있으면)
function pickWhen(r, first) {
  if (first && first < r.day) return `${fmt.md(first)}부터 추천`;
  return `${fmt.md(r.day)} ${r.at && r.at.slice(0, 10) === r.day ? r.at.slice(11) : '장 마감'} 추천`;
}
// 어려운 이유를 쉬운 말로
const EASY_REASONS = [
  [/^강한 거래량\((.+?)배\)/, '급등일 거래량 $1배'],
  [/^거래량 ([\d.]+)배/, '급등일 거래량 $1배'],
  [/^거래량 건조\(.+?\)/, '내려올 때 거래 줄어듦'],
  [/^OBV 100%↑ 유지/, '산 물량 그대로'],
  [/^OBV (.+?)% 유지/, '산 물량 $1% 남음'],
  [/^OBV 상승 전환/, '사는 힘 늘어남'],
  [/^5일선 터치 (\d+)번/, '5일선에서 $1번 버팀'],
  [/^(\d+)일째 지지/, '$1일째 5일선 지킴'],
  [/^OBV 신호선 위/, '사는 힘이 더 셈'],
  [/^거래량 조용\(.+?\)/, '아직 거래 조용함'],
];
function easyReason(t) {
  const m = EASY_REASONS.find(([re]) => re.test(t));
  return m ? t.replace(m[0], m[1]) : t;
}
// 이유 한 줄. 매수 구간은 색깔 표시로 따로 나오니, 다른 이유가 없을 때만 적음
function reasonLine(x, easy) {
  const all = x.reasons || [], rest = all.filter((t) => !/^매수 구간/.test(t));
  return (rest.length ? rest : all).map((t) => (easy ? easyReason(t) : t)).join(' · ');
}

// ------------------------------------------------------------------ 위험 정도
// 지금 사서 손절가에 팔면 잃는 폭으로 나눔. 3차 매수가 아래로 내려온 종목은 폭이 작아도 높음
const RISKS = { low: '낮음', mid: '보통', high: '높음' };
const RISK_MAX = { low: 5, mid: 10 };
function lossPct(x) {
  return x.buy && x.close > 0 ? Math.max(0, (x.close - x.buy.stop) / x.close * 100) : null;
}
function riskOf(x) {
  const v = lossPct(x);
  if (v == null || x.buy.state === 'deep' || x.buy.state === 'broken') return 'high';
  return v <= RISK_MAX.low ? 'low' : v <= RISK_MAX.mid ? 'mid' : 'high';
}
// 고른 위험(cap)까지 보여 줄 종목인지
const riskOk = (x, cap) => Object.keys(RISKS).indexOf(riskOf(x)) <= Object.keys(RISKS).indexOf(cap in RISKS ? cap : 'high');

// ------------------------------------------------------------------ 이름 옆 작은 그래프 (최근 종가)
function sparkSvg(vals) {
  if (!vals || vals.length < 2) return '';
  const lo = Math.min(...vals), hi = Math.max(...vals), w = 56, h = 20, n = vals.length - 1;
  const pts = vals.map((v, k) => `${(k / n * (w - 4) + 2).toFixed(1)},${(h - 2 - (hi > lo ? (v - lo) / (hi - lo) : 0.5) * (h - 4)).toFixed(1)}`);
  const pct = (vals[n] / vals[0] - 1) * 100;
  return `<svg class="spark ${pct > 0 ? 'up' : pct < 0 ? 'down' : ''}" viewBox="0 0 ${w} ${h}" role="img" aria-label="최근 ${vals.length}거래일 ${fmt.pct(pct)}">` +
    `<polyline points="${pts.join(' ')}"/><circle cx="${pts[n].split(',')[0]}" cy="${pts[n].split(',')[1]}" r="2"/></svg>`;
}

// 비어 있는 자리: 왜 비었는지 한 문장 + 다음에 할 일 단추 하나 (act 는 누른 쪽에서 data-empty 로 받음)
const emptyBox = (why, label, act) => `<div class="empty"><p>${why}</p><button type="button" class="primary" data-empty="${act}">${label}</button></div>`;
const riskNote = () => `<p class="risk-note">${RISK_NOTE}</p>`;
if (typeof module !== 'undefined') module.exports = { fmt, esc, nameOf, buySplit3, buySplitText, pickWhen, easyReason, reasonLine, lossPct, riskOf, riskOk, sparkSvg };
