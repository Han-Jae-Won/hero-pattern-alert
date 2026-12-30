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

// 지금 가격이 매수가의 어디쯤인지 색깔 표시
function buyBadge(b) {
  if (!b) return '';
  if (b.state === 'zone') return `<span class="bstat zone" data-help="st_zone">매수 구간 · 1차 ${fmt.won(b.buy1)}</span>`;
  if (b.state === 'wait') return `<span class="bstat wait" data-help="st_wait">기다리기 · ${b.gap_b1 != null ? `${b.gap_b1}% 더 내려오면 ` : ''}1차 ${fmt.won(b.buy1)}</span>`;
  if (b.state === 'deep') return `<span class="bstat deep" data-help="st_deep">주의 · 3차 아래 · 손절 ${fmt.won(b.stop)}</span>`;
  return `<span class="bstat broken" data-help="st_broken">근거 깨짐 · 손절 ${fmt.won(b.stop)}</span>`;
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

// ------------------------------------------------------------------ 순위에 넣는 네 가지 (서버 webapp/signals.py 와 같은 식)
// 추천 점수 = 검색기 점수 60% + 주목도·테마·뉴스·재무 10점씩(sig.add). 확인하지 못했으면 절반인 20
const baseScore = (x) => (x.base_score != null ? x.base_score : x.score);
const sigScore = (x, sig) => Math.round((baseScore(x) * 0.6 + (sig ? sig.add : 20)) * 10) / 10;
function rankBySig(items, sigs) {
  return items.map((x) => { const sig = sigs[x.code] || x.sig || null; return { ...x, sig, base_score: baseScore(x), score: sigScore(x, sig) }; })
    .sort((a, b) => b.score - a.score).map((x, k) => ({ ...x, rank: k + 1 }));
}
// [열쇠, 이름, 한 마디, 자세한 값, 색(good·mid·low·none)]
function sigParts(sig) {
  if (!sig) return [];
  const { attention: a, theme: t, news: n, finance: f } = sig;
  const cls = (pt) => (pt == null ? 'none' : pt >= 7 ? 'good' : pt >= 4 ? 'mid' : 'low');
  const themeCls = !t.known ? 'none' : !t.rank ? 'low' : t.rank <= t.total * 0.2 ? 'good' : t.rank <= t.total * 0.5 ? 'mid' : 'low';
  return [
    ['attention', '주목도', { high: '높음', mid: '보통', low: '낮음' }[a.level] || '모름', a.seen ? `${a.met}/${a.seen}` : '', { high: 'good', mid: 'mid', low: 'low' }[a.level] || 'none'],
    ['theme', '테마', { good: '강함', mid: '보통', low: t.rank ? '약함' : '없음', none: '모름' }[themeCls], t.rank ? `${t.name} ${t.rank}위/${t.total}` : '', themeCls],
    ['news', '뉴스', n.pt == null ? '모름' : n.bad ? '조심' : n.pt >= 7 ? '많음' : n.recent ? '적음' : '없음', n.recent ? `7일 ${n.recent}건${n.more ? ' 이상' : ''}` : '', n.bad ? 'bad' : cls(n.pt)],
    ['finance', '재무', f.pt == null ? '모름' : { good: '좋음', mid: '보통', low: '약함' }[cls(f.pt)], f.seen ? `${f.met}/${f.seen}` : '', cls(f.pt)],
  ];
}
// 네 가지를 한 줄로. 누르면 [분석] 창 (analysis.js 가 data-analyze 를 받음)
function sigChips(x, full) {
  const l = sigParts(x.sig);
  if (!l.length) return '';
  return `<button type="button" class="sigs" data-analyze="${esc(x.code)}" data-name="${esc(x.name || '')}" title="누르면 자세한 분석">` +
    (x.sig.alert ? `<span class="sg bad">${esc(x.sig.alert)}</span>` : '') +
    l.map(([, name, word, more, c]) => `<span class="sg ${c}">${name} <b>${word}</b>${full && more ? ` <small>${esc(more)}</small>` : ''}</span>`).join('') + '</button>';
}

// ------------------------------------------------------------------ 이름 옆 작은 그래프 (최근 종가)
function sparkSvg(vals) {
  if (!vals || vals.length < 2) return '';
  const lo = Math.min(...vals), hi = Math.max(...vals), w = 56, h = 20, n = vals.length - 1;
  const pts = vals.map((v, k) => `${(k / n * (w - 4) + 2).toFixed(1)},${(h - 2 - (hi > lo ? (v - lo) / (hi - lo) : 0.5) * (h - 4)).toFixed(1)}`);
  const pct = (vals[n] / vals[0] - 1) * 100;
  return `<svg class="spark ${pct > 0 ? 'up' : pct < 0 ? 'down' : ''}" viewBox="0 0 ${w} ${h}" role="img" aria-label="최근 ${vals.length}거래일 ${fmt.pct(pct)}">` +
    `<polyline points="${pts.join(' ')}"/><circle cx="${pts[n].split(',')[0]}" cy="${pts[n].split(',')[1]}" r="2"/></svg>`;
}

// ------------------------------------------------------------------ 발견 당시 가격 대비 변화
// 발견 당시 가격(base)과 지금 가격(now)의 차이(diff)와 등락률(pct)
function priceDiff(base, now) {
  if (base == null || now == null || !(base > 0)) return null;
  const diff = now - base;
  return { diff: Math.round(diff), pct: Math.round(diff / base * 1000) / 10 };
}

// ------------------------------------------------------------------ 가격 마지막 확인 시각 · 오래된 정보 경고
// r: 조회 결과 { day, at }, nowMs: 비교할 시각(ms, 기본 현재). 24시간 이상 지났거나 기준일이 3일 이상 오래됐으면 stale=true
function staleStatus(r, nowMs = Date.now()) {
  if (!r) return null;
  const rawAt = r.at && /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}/.test(r.at) ? r.at.slice(0, 16) : '';
  let checkedMs = null;
  if (rawAt) {
    // r.at 은 KST(+09:00)
    const parsed = Date.parse(rawAt.replace(' ', 'T') + ':00+09:00');
    if (Number.isFinite(parsed)) checkedMs = parsed;
  } else if (r.day && /^\d{4}-\d{2}-\d{2}$/.test(r.day)) {
    const parsed = Date.parse(r.day + 'T15:30:00+09:00');
    if (Number.isFinite(parsed)) checkedMs = parsed;
  }
  const atText = rawAt ? `${fmt.md(rawAt.slice(0, 10))} ${rawAt.slice(11)}` : r.day ? `${fmt.md(r.day)} 장 마감` : '확인 시각 없음';
  let stale = false;
  let ageText = '';
  if (checkedMs != null) {
    const diffMin = Math.floor((nowMs - checkedMs) / 60000);
    if (diffMin >= 60 * 24) {
      const days = Math.floor(diffMin / (60 * 24));
      ageText = `${days}일 전`;
      stale = true;
    } else if (diffMin >= 60) {
      const hrs = Math.floor(diffMin / 60);
      ageText = `${hrs}시간 전`;
      stale = hrs >= 24;
    } else if (diffMin >= 1) {
      ageText = `${diffMin}분 전`;
    } else if (diffMin >= 0) {
      ageText = '방금';
    }
  }
  if (!stale && r.day && /^\d{4}-\d{2}-\d{2}$/.test(r.day)) {
    const dayMs = Date.parse(r.day + 'T15:30:00+09:00');
    if (Number.isFinite(dayMs) && nowMs - dayMs >= 4 * 24 * 3600 * 1000) stale = true;
  }
  return { atText, ageText, stale };
}

// ------------------------------------------------------------------ 한 번에 복사 (이름 · 현재가 · 추천 이유)
function pickCopyText(x, easy = true) {
  const lines = [`${nameOf(x)}${x.code ? ` (${x.code})` : ''}`];
  const pct = x.pct != null ? ` (${fmt.pct(x.pct)})` : '';
  lines.push(`현재가 ${fmt.won(x.close)}원${pct}`);
  const pd = priceDiff(x.first_close, x.close);
  if (pd) lines.push(`발견 대비 ${pd.diff >= 0 ? '+' : ''}${fmt.won(pd.diff)}원 (${fmt.pct(pd.pct)})`);
  const why = reasonLine(x, easy);
  if (why) lines.push(`추천 이유: ${why}`);
  return lines.join('\n');
}

// ------------------------------------------------------------------ 패턴 한 줄 쉬운 뜻
const PATTERN_BRIEF = {
  pb: ['눌림목', '크게 오른 뒤 잠시 쉬는 자리', 'pullback'],
  ma5: ['5일선 지지', '5일 평균 가격 위에서 버티는 자리', 'support'],
};
const patternBrief = (m) => PATTERN_BRIEF[m === 'ma5' ? 'ma5' : 'pb'];

// ------------------------------------------------------------------ 종목별 알림 시간대 (webapp/fields.py in_alert_window 와 같음)
function hhmmToMin(s) {
  if (!s || typeof s !== 'string') return null;
  const m = s.trim().match(/^(\d{1,2}):(\d{2})$/);
  if (!m) return null;
  const h = +m[1], mi = +m[2];
  return h >= 0 && h <= 23 && mi >= 0 && mi <= 59 ? h * 60 + mi : null;
}
function inAlertWindow(nowHHMM, start, end) {
  const cur = hhmmToMin(nowHHMM), s = hhmmToMin(start), e = hhmmToMin(end);
  if (cur == null || (s == null && e == null)) return true;
  if (s == null) return cur <= e;
  if (e == null) return cur >= s;
  return s <= e ? cur >= s && cur <= e : cur >= s || cur <= e;
}

// 비어 있는 자리: 왜 비었는지 한 문장 + 다음에 할 일 단추 하나 (act 는 누른 쪽에서 data-empty 로 받음)
const emptyBox = (why, label, act) => `<div class="empty"><p>${why}</p><button type="button" class="primary" data-empty="${act}">${label}</button></div>`;
const riskNote = () => `<p class="risk-note">${RISK_NOTE}</p>`;
if (typeof module !== 'undefined') {
  module.exports = {
    fmt, esc, nameOf, buyBadge, buySplit3, buySplitText, pickWhen, easyReason, reasonLine,
    sigScore, rankBySig, sigParts, sigChips, lossPct, riskOf, riskOk, sparkSvg, priceDiff, staleStatus, pickCopyText, patternBrief, inAlertWindow,
  };
}
