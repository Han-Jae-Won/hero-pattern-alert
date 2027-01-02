// 차트 화면: 캔들(+급등일·고점·눌림·매수가·이평선) / 거래량 / OBV 세 칸.
// 1년치를 한 번 받아 두고 3M·6M·1Y 는 보이는 범위만 바꿈. ‹ › 로 조회 결과의 이전·다음 종목.
const LC = window.LightweightCharts;
const qs = new URLSearchParams(location.search);
let code = qs.get('code');
let name = qs.get('name') || '';
let surgeDay = qs.get('surge_day') || '';
let pickDay = qs.get('pick_day') || '';      // 추천한 날 (차트에 점으로 표시)
const focusPattern = qs.get('focus') === 'pattern';
const isMa5 = qs.get('mode') === 'ma5';      // 5일선 지지 검색기에서 연 차트
const UP = '#e53935', DOWN = '#1e88e5', SURGE = '#f59e0b', ZONE = '#10b981', OBVC = '#a855f7';
const PICK = '#3b82f6';
const STOP = '#f43f5e', SIGC = '#60a5fa';
const opt = {
  ma: localStorage.getItem('pb.optMa') !== '0',
  target: localStorage.getItem('pb.optTarget') === '1',
  zone: localStorage.getItem('pb.optZone') === '1',
};
const features = JSON.parse(localStorage.getItem('pb.features') || '{"fixed":false}');
let lastData = null;
const FETCH = 250;
const RIGHT = 3;      // 오른쪽 빈칸 (봉 수). 이름표가 마지막 캔들을 가리지 않게 보이는 봉이 많으면 더 넓게
let count = +(localStorage.getItem('pb.count2') || (window.innerWidth < 600 ? 35 : 120));
const kfmt = (v) => { const a = Math.abs(v); return a >= 1e8 ? (v / 1e8).toFixed(1) + '억' : a >= 1e4 ? Math.round(v / 1e4).toLocaleString('ko-KR') + '만' : Math.round(v).toLocaleString('ko-KR'); };
const KFMT = { type: 'custom', formatter: kfmt, minMove: 1 };
let chart = null;
let bars = 0;
let seq = 0;

const list = ResultList.get();
const listParams = ResultList.params();
const btnStar = document.getElementById('btnStar');
const btnRefresh = document.getElementById('btnRefresh');
const btnNaver = document.getElementById('btnNaver');
const memoInput = document.getElementById('memoInput');
const btnFixOne = document.getElementById('btnFixOne');

document.getElementById('btnBack').onclick = () => {
  if (window.opener && !IN_APP) window.close();
  else if (history.length > 1) history.back();
  else location.href = 'index.html';
};

function updateStarBtn() {
  const on = code ? Stars.has(code) : false;
  btnStar.textContent = on ? '★' : '☆';
  btnStar.classList.toggle('on', on);
}
function toggleStar() {
  if (!code) return;
  const on = Stars.toggle(code, { name, surge_day: surgeDay, mode: isMa5 ? 'ma5' : 'pb' });
  updateStarBtn();
  toast(on ? '★ 찜에 추가했습니다' : '찜에서 뺐습니다', 1400);
}
btnStar.onclick = toggleStar;

function syncMetaControls() {
  updateStarBtn();
  if (code) {
    btnNaver.href = naverUrl(code);
    const an = document.getElementById('btnAnalyze');
    an.dataset.analyze = code;
    an.dataset.name = name;
    memoInput.value = Memos.get(code);
  }
  btnFixOne.hidden = !features.fixed || !code;
}

let _memoTimer = null;
memoInput.addEventListener('input', () => {
  clearTimeout(_memoTimer);
  _memoTimer = setTimeout(() => { if (code) Memos.set(code, memoInput.value); }, 250);
});
memoInput.addEventListener('blur', () => {
  clearTimeout(_memoTimer);
  if (code) Memos.set(code, memoInput.value);
});

btnFixOne.onclick = async () => {
  if (!code) return;
  try {
    const r = await api('/api/fixed', { method: 'POST', body: JSON.stringify({ items: [{ code, name }] }) });
    toast(r.added ? `${name || code} 관심종목 등록 완료` : `${name || code} 이미 관심종목에 있습니다`);
  } catch (e) { toast(e.message, 3000); }
};

function setRange(n) {
  count = n;
  localStorage.setItem('pb.count2', count);
  document.querySelectorAll('.ranges button').forEach((x) => x.classList.toggle('on', +x.dataset.count === count));
  applyRange();
}

function applyRange(focusDay = '') {
  if (!chart || !bars) return;
  const ts = chart.timeScale();
  if (count >= bars) { ts.fitContent(); return; }
  if (focusDay && lastData && lastData.candles) {
    const idx = lastData.candles.findIndex((c) => c.time === focusDay);
    if (idx >= 0) {
      // 누른 날짜가 왼쪽 끝에 붙지 않게, 보이는 구간 가운데쯤에 둔다.
      const from = Math.max(0, Math.min(idx - Math.floor(count / 2), bars - count));
      ts.setVisibleLogicalRange({ from, to: from + count - 1 + RIGHT });
      return;
    }
  }
  const from = bars - count;
  ts.setVisibleLogicalRange({ from, to: bars - 1 + Math.max(RIGHT, (bars - from) * 0.12) });
}
document.querySelectorAll('.ranges button').forEach((b) => {
  b.classList.toggle('on', +b.dataset.count === count);
  b.onclick = () => setRange(+b.dataset.count);
});

function currentRankItem() {
  const i = index();
  return i >= 0 ? list[i] : null;
}

function setTitle(n) {
  const cur = currentRankItem();
  const rk = cur && cur.rank ? `<span class="rk ${cur.rank === 1 ? 'r1' : cur.rank === 2 ? 'r2' : cur.rank === 3 ? 'r3' : 'rn'}">${cur.rank <= 3 ? `${cur.rank}순위` : `${cur.rank}위`}${cur.score != null ? ` <small>${Math.round(cur.score)}점</small>` : ''}</span> ` : '';
  document.getElementById('title').innerHTML = `${rk}<span class="t-name">${esc(n || code)}</span> <small class="muted">${esc(code)}</small>`;
  document.title = `${cur && cur.rank ? `[${cur.rank}순위] ` : ''}${n || code} 차트`;
}

// 추천 매수가 칸: 1차·2차 매수가, 손절가, 목표가(탭하면 가격 복사) + 손익비
function buyPanel(d) {
  const el = document.getElementById('buy');
  const z = d.pullback || d.support;
  const b = z && z.buy;
  el.hidden = !b;
  if (!b) return;
  const close = z.close;
  const gap = (v) => { const r = (v - close) / close * 100; return `<small>${r > 0 ? '+' : ''}${r.toFixed(1)}%</small>`; };
  const rrLine = b.rr ? `<span class="rr-info">지금 사면 목표 +${b.reward_pct}% · 손절 -${b.risk_pct}% · <b>손익비 1 : ${b.rr}</b> ${helpMark('rr')}</span>` : '';
  el.className = 'buy ' + b.state;
  el.innerHTML = `${d.provisional ? '<div class="provisional"><b class="term" role="button" tabindex="0" data-help="provisional">장중 잠정</b> 오늘 시세와 거래량은 장이 끝날 때까지 바뀌어요.</div>' : ''}
    <div class="state">
      <span>지금 위치 · <b>${esc(b.text)}</b></span>
      ${rrLine}
    </div>
    <div class="levels">
      ${buySplit3(b).map((v, k) => `<button type="button" class="lv b1" data-price="${v}" data-label="${k + 1}차 매수가"><em>${k + 1}차 매수</em>${fmt.won(v)} ${gap(v)}</button>`).join('')}
      <button type="button" class="lv st" data-price="${b.stop}" data-label="손절가"><em>손절</em>${fmt.won(b.stop)} ${gap(b.stop)}</button>
      <button type="button" class="lv tg" data-price="${b.target}" data-label="목표가"><em>목표</em>${fmt.won(b.target)} ${gap(b.target)}</button>
    </div>
    <button type="button" class="split-copy wide" data-split="1">📤 3분할 매수가 복사·공유</button>
    <div class="buy-acts"><button type="button" class="ghost small" data-size>몇 주 살까</button><button type="button" class="ghost small" data-paper>가상으로 담기</button><button type="button" class="ghost small" data-log>매매 일지에 적기</button></div>
    <details class="rule"><summary>어떻게 정했나요? (가격을 누르면 복사됩니다)</summary>
      ${isMa5 ? '5일선을 1차, 5일선보다 1.5% 아래를 3차, 그 가운데를 2차 매수가로 잡았습니다 (호가 단위로 내림). 5일선보다 3% 내려가면 지지가 깨진 것으로 보고 손절가, 최근 20일 고가를 목표가로 둡니다 (고가가 1차에서 5% 안쪽이면 +10%). 5일선은 매일 바뀌니 매수가도 매일 바뀝니다. 투자 판단은 직접 하세요.' : `급등 전날 종가에서 급등 뒤 고점까지 오른 폭을 기준으로, 그 폭의 38.2%만큼 내려온 값을 1차, 절반(50%) 내려온 값을 3차, 그 가운데를 2차 매수가로 잡았습니다 (호가 단위로 내림).
      급등 전 종가를 깨면 급등분을 다 반납한 것이라 손절가, 급등 뒤 고점을 목표가로 둡니다. 투자 판단은 직접 하세요.`}
    </details>${riskNote()}`;
}

document.getElementById('buy').addEventListener('click', async (e) => {
  if (e.target.closest('[data-size], [data-log], [data-paper]')) {
    const z = lastData.pullback || lastData.support;
    const x = { code, name, mode: isMa5 ? 'ma5' : 'pb', surge_day: lastData.pullback ? lastData.pullback.surge_day : '', close: z.close, buy: z.buy, pick_day: pickDay };
    if (qs.get('top3') === code) x.tags = [isMa5 ? '5일선 지지' : '눌림목', '오늘의 3종목'];
    if (e.target.closest('[data-paper]')) Journal.paper(x);
    else if (e.target.closest('[data-size]')) Size.open(x); else Journal.edit(null, x);
    return;
  }
  if (e.target.closest('button[data-split]')) {
    const z = lastData && (lastData.pullback || lastData.support);
    if (z) copySplit(name, code, z.close, z.buy);
    return;
  }
  const btn = e.target.closest('button[data-price]');
  if (!btn) return;
  const p = btn.dataset.price;
  const ok = await copyText(p);
  toast(ok ? `${btn.dataset.label} ${fmt.won(p)}원 복사됨` : '복사 실패', 1600);
});

const STATE_TXT = { zone: '매수 구간', wait: '기다리기', deep: '주의', broken: '근거 깨짐' };
// 매수 근거: 접으면 ✓/✗ 짧은 이름, 펼치면 쉬운 설명
function whyView(z) {
  const w = (z && z.why) || [];
  const [n, all] = [w.filter((x) => x.ok).length, w.filter((x) => x.ok != null).length];
  const mark = (x) => (x.ok == null ? ['wait', '…'] : x.ok ? ['ok', '✓'] : ['no', '✗']);
  document.getElementById('whyLine').innerHTML = w.length
    ? `<b>매수 근거 ${n}/${all}</b>${helpMark('why')}` + w.map((x) => `<span class="${mark(x)[0]}">${mark(x)[1]} ${termText(x.short)}</span>`).join('') : '';
  document.getElementById('whyList').innerHTML = w.map((x) => `<li class="${mark(x)[0]}"><i>${mark(x)[1]}</i><span>${termText(x.text)}</span></li>`).join('') +
    (z && z.buy ? `<li class="price"><i>₩</i>${isMa5
      ? `1차 ${fmt.won(z.buy.buy1)}원은 오늘의 5일선 값, 3차 ${fmt.won(z.buy.buy2)}원은 5일선보다 1.5% 아래, 2차는 그 가운데예요. 손절가 ${fmt.won(z.buy.stop)}원은 5일선보다 3% 아래예요.`
      : `1차 ${fmt.won(z.buy.buy1)}원은 급등으로 오른 폭에서 38%쯤, 3차 ${fmt.won(z.buy.buy2)}원은 절반쯤 내려온 값이고, 2차는 그 가운데예요. 손절가 ${fmt.won(z.buy.stop)}원은 급등 전 종가예요.`}</li>` : '');
}

// 차트 바로 위 큰 글자 근거 칸: 패턴명·날짜·가격·추천 이유를 한눈에 보고, 날짜 단추로 그 지점을 봄
function candleAt(d, day) {
  return day && d && d.candles ? d.candles.find((c) => c.time === day) : null;
}
function reasonPanel(d) {
  const el = document.getElementById('patternReason');
  if (!el || !d) return;
  const p = d.pullback, s = d.support, z = p || s;
  const pick = candleAt(d, pickDay);
  const points = [];
  if (p) {
    const surge = candleAt(d, p.surge_day);
    points.push({ day: p.surge_day, label: '급등일', text: `${fmt.md(p.surge_day)} ${fmt.pct(p.surge_pct)}${surge ? ` · 종가 ${fmt.won(surge.close)}원` : ''}` });
    points.push({ day: p.high_day, label: '고점', text: `${fmt.md(p.high_day)} · ${fmt.won(p.high)}원` });
  }
  if (s && s.start_day) {
    const start = candleAt(d, s.start_day);
    points.push({ day: s.start_day, label: '지지 시작', text: `${fmt.md(s.start_day)}${start ? ` · 종가 ${fmt.won(start.close)}원` : ''}` });
  }
  if (pick) points.push({ day: pickDay, label: '추천한 날', text: `${fmt.md(pickDay)} · 종가 ${fmt.won(pick.close)}원` });

  const title = p ? '눌림목 패턴' : s ? '5일선 지지 패턴' : '패턴 근거';
  const now = p
    ? `지금 ${fmt.won(p.close)}원 · 고점보다 ${p.drop}% 내려온 자리예요.`
    : s
      ? `지금 ${fmt.won(s.close)}원 · 5일선 ${fmt.won(s.ma5)}원보다 ${fmt.pct(s.gap)} 자리예요.`
      : '최근 구간에서 뚜렷한 패턴 근거를 찾지 못했어요.';
  const good = ((z && z.why) || []).filter((x) => x.ok).slice(0, 3);
  const reasons = good.length
    ? `<ul>${good.map((x) => `<li>✓ ${termText(x.text)}</li>`).join('')}</ul>`
    : '<p class="pattern-empty">아직 맞는 근거가 적어요. 위 매수 근거를 펼쳐 확인하세요.</p>';
  el.hidden = false;
  el.innerHTML = `<div class="pattern-head"><strong>${title}</strong><span>${now}</span></div>` +
    (points.length ? `<div class="pattern-points">${points.map((x) =>
      `<button type="button" data-focus-day="${esc(x.day)}"><em>${x.label}</em><span>${esc(x.text)}</span></button>`).join('')}</div>` : '') +
    reasons;
}
document.getElementById('patternReason').addEventListener('click', (e) => {
  const btn = e.target.closest('button[data-focus-day]');
  if (!btn || !chart || !lastData) return;
  document.querySelectorAll('#patternReason button[data-focus-day]').forEach((x) => {
    x.classList.toggle('on', x === btn);
    x.setAttribute('aria-pressed', x === btn ? 'true' : 'false');
  });
  applyRange(btn.dataset.focusDay);
  // 근거 칸이 길어 차트가 아래에 있을 수 있으니, 날짜를 누르면 차트 자리로 화면을 옮긴다.
  requestAnimationFrame(() => {
    document.querySelector('.chart-wrap').scrollIntoView({ behavior: 'smooth', block: 'start' });
  });
  toast(`${fmt.md(btn.dataset.focusDay)} 지점을 차트에서 보여줍니다`, 1400);
});

// 캔들 뒤에 매수 구간(초록 띠)과 손절선을 그림. 가격 이름표는 오른쪽 축에 (캔들을 가리지 않게)
class PlanLayer {
  constructor(series, b, light) { this.s = series; this.b = b; this.light = light; }
  updateAllViews() {}
  paneViews() {
    const draw = (target) => target.useMediaCoordinateSpace(({ context: c, mediaSize: { width } }) => {
      const mid = this.s.priceToCoordinate(buySplit3(this.b)[1]);
      const [y1, y2, ys] = [this.b.buy1, this.b.buy2, this.b.stop].map((v) => this.s.priceToCoordinate(v));
      if (y1 == null || y2 == null || ys == null) return;
      c.fillStyle = this.light ? 'rgba(22,163,74,.2)' : 'rgba(34,197,94,.26)';
      c.fillRect(0, y1, width, Math.max(3, y2 - y1));
      c.fillStyle = this.light ? '#16a34a' : '#22c55e';      // 1차·2차·3차 가는 선
      for (const y of [y1, mid, y2]) c.fillRect(0, y - 0.5, width, 1);
      c.strokeStyle = STOP; c.lineWidth = 1; c.setLineDash([5, 4]);
      c.beginPath(); c.moveTo(0, ys); c.lineTo(width, ys); c.stroke(); c.setLineDash([]);
    });
    return [{ zOrder: () => 'bottom', renderer: () => ({ draw }) }];
  }
}

// 접힌 두 줄: 지금 판단·가격 + 매수 근거 (누르면 자세히)
function summary(d) {
  const p = d.pullback, z = p || d.support, b = z && z.buy;
  const el = document.getElementById('sumLine');
  whyView(z);
  if (b) {
    el.innerHTML = `<span class="bstat ${b.state}">${STATE_TXT[b.state]}</span>` +
      buySplit3(b).map((v, k) => `<span class="k">${k + 1}차 <b class="g">${fmt.won(v)}</b></span>`).join('') +
      `<span class="k">손절 <b class="r">${fmt.won(b.stop)}</b></span>`;
  } else if (p) {
    el.innerHTML = `급등 ${fmt.md(p.surge_day)} ${fmt.pct(p.surge_pct)} · 고가 대비 -${p.drop}%`;
  } else {
    el.innerHTML = '<span class="muted">최근 구간에 급등일이 없어 눌림 표시는 생략했습니다.</span>';
  }
}

function info(d) {
  summary(d);
  buyPanel(d);
  reasonPanel(d);
  const p = d.pullback;
  const el = document.getElementById('info');
  const s = d.support;
  if (s) {
    el.innerHTML = [
      s.hold ? `<span class="tag zone">${fmt.md(s.start_day)}부터 ${s.hold}일째 지지</span>` : '<span class="tag">지금은 5일선 아래</span>',
      `<span class="tag">5일선 ${fmt.won(s.ma5)} · 현재 ${fmt.pct(s.gap)}</span>`,
      `<span class="tag">5일선 터치 ${s.touch}번</span>`,
      `<span class="tag">20일선 ${s.above_ma20 ? '위' : '아래'}</span>`,
      `<span class="tag obv">OBV 신호선 ${s.obv_up ? '위' : '아래'}</span>`,
      s.vol_ratio != null ? `<span class="tag">최근 거래량 ${s.vol_ratio}%</span>` : '',
    ].join('');
    return;
  }
  if (!p) { el.innerHTML = ''; return; }
  el.innerHTML = [
    `<span class="tag surge">급등 ${fmt.md(p.surge_day)} ${fmt.pct(p.surge_pct)}</span>`,
    `<span class="tag">고점 ${fmt.won(p.high)} (${fmt.md(p.high_day)})</span>`,
    `<span class="tag zone">현재 ${fmt.won(p.close)} · 고가 대비 -${p.drop}%</span>`,
    `<span class="tag">${p.after}일 경과</span>`,
    p.vol_mult != null ? `<span class="tag">급등일 거래량 ${p.vol_mult}배</span>` : '',
    p.vol_dry != null ? `<span class="tag">조정 거래량 ${p.vol_dry}%</span>` : '',
  ].join('');
}

function draw(d) {
  const box = document.getElementById('chart');
  if (chart) { chart.remove(); chart = null; }
  const L = Theme.get() === 'light';
  const MAS = [['ma5', L ? '#d97706' : '#facc15', '5일'], ['ma20', L ? '#a21caf' : '#e879f9', '20일'], ['ma60', L ? '#475569' : '#94a3b8', '60일']];
  const C = L ? { bg: '#ffffff', text: '#334155', line: '#cbd5e1', grid: '#eef2f7' }
    : { bg: '#0b1220', text: '#cbd5e1', line: '#334155', grid: '#1e293b' };
  chart = LC.createChart(box, {
    autoSize: true,
    layout: { background: { color: C.bg }, textColor: C.text, fontSize: 12, attributionLogo: false,
      panes: { separatorColor: C.line, enableResize: true } },
    grid: { vertLines: { color: C.grid }, horzLines: { color: C.grid } },
    rightPriceScale: { borderColor: C.line, scaleMargins: { top: 0.1, bottom: 0.1 } },
    timeScale: { borderColor: C.line, rightOffset: RIGHT,
      tickMarkFormatter: (t) => { const s = typeof t === 'string' ? t : `${t.year}-${t.month}-${t.day}`; const [, m, dd] = s.split('-'); return `${+m}/${+dd}`; } },
    crosshair: { mode: LC.CrosshairMode.Normal },
    localization: { locale: 'ko-KR' },
  });
  const p = d.pullback;
  const plan = (p || d.support || {}).buy;
  const pbDays = new Set(p ? p.pullback_days : []);
  bars = d.candles.length;

  // 1) 캔들
  const candle = chart.addSeries(LC.CandlestickSeries, {
    priceLineVisible: false,
    // 매수 구간·손절선이 화면 밖으로 나가지 않게 세로 범위를 넓힘
    autoscaleInfoProvider: (orig) => {
      const r = orig();
      if (r && r.priceRange && plan) {
        r.priceRange.minValue = Math.min(r.priceRange.minValue, plan.stop);
        r.priceRange.maxValue = Math.max(r.priceRange.maxValue, plan.buy1);
      }
      return r;
    },
    upColor: UP, downColor: DOWN, borderUpColor: UP, borderDownColor: DOWN, wickUpColor: UP, wickDownColor: DOWN,
    priceFormat: { type: 'custom', minMove: 1, formatter: (v) => Math.round(v).toLocaleString('ko-KR') },
  }, 0);
  candle.setData(d.candles.map((c) => (c.time === (p && p.surge_day) ? { ...c, color: SURGE, borderColor: SURGE, wickColor: SURGE } : c)));

  if (plan) {
    candle.attachPrimitive(new PlanLayer(candle, plan, L));
    buySplit3(plan).forEach((v, k) => candle.createPriceLine({ price: v, color: ['#15803d', '#16803c', '#166534'][k], lineVisible: false, title: `${k + 1}차` }));
    candle.createPriceLine({ price: plan.stop, color: STOP, lineVisible: false, title: '손절' });
    if (opt.target) candle.createPriceLine({ price: plan.target, color: '#94a3b8', lineStyle: LC.LineStyle.Dotted, lineWidth: 1, title: '목표' });
  }
  const marks = [];
  if (p) {
    const surgeCandle = candleAt(d, p.surge_day);
    marks.push({ time: p.surge_day, position: 'belowBar', shape: 'arrowUp', color: SURGE,
      text: `급등 ${fmt.md(p.surge_day)} ${fmt.pct(p.surge_pct)}${surgeCandle ? ` ${fmt.won(surgeCandle.close)}원` : ''}` });
    if (opt.zone || !p.buy) {
      candle.createPriceLine({ price: p.zone_top, color: ZONE, lineStyle: LC.LineStyle.SparseDotted, lineWidth: 1, title: '눌림 상단', axisLabelVisible: false });
      candle.createPriceLine({ price: p.zone_bottom, color: ZONE, lineStyle: LC.LineStyle.SparseDotted, lineWidth: 1, title: '눌림 하단', axisLabelVisible: false });
    }
  }
  // 추천이 나온 자리: 점과 발견한 날짜 표시 (그날 봉이 없으면 표시하지 않음)
  const pickCandle = candleAt(d, pickDay);
  if (pickCandle) marks.push({ time: pickDay, position: 'belowBar', shape: 'circle', color: PICK,
    text: `추천 ${fmt.md(pickDay)} ${fmt.won(pickCandle.close)}원` });
  const s5 = d.support;
  if (s5) {
    const supportCandle = candleAt(d, s5.start_day);
    if (s5.hold) marks.push({ time: s5.start_day, position: 'belowBar', shape: 'arrowUp', color: ZONE,
      text: `지지 시작 ${fmt.md(s5.start_day)}${supportCandle ? ` ${fmt.won(supportCandle.close)}원` : ''}` });
    else marks.push({ time: d.candles[bars - 1].time, position: 'aboveBar', shape: 'arrowDown', color: STOP, text: '5일선 아래' });
  }
  // 화면에 보이는 구간의 최고가·최저가 표시 (증권사 차트처럼). 밀거나 확대하면 다시 계산
  const markApi = LC.createSeriesMarkers(candle, []);
  let hiLo = '';
  const showHiLo = (r) => {
    const from = Math.max(0, Math.ceil(r ? r.from : 0)), to = Math.min(bars - 1, Math.floor(r ? r.to : bars - 1));
    if (to < from) return;
    let hi = from, lo = from;
    for (let k = from; k <= to; k++) {
      if (d.candles[k].high > d.candles[hi].high) hi = k;
      if (d.candles[k].low < d.candles[lo].low) lo = k;
    }
    if (hiLo === `${hi},${lo}`) return;
    hiLo = `${hi},${lo}`;
    const tag = (k, v) => `${k === hi ? '최고' : '최저'} ${fmt.won(v)}`;
    markApi.setMarkers([...marks,
      { time: d.candles[hi].time, position: 'aboveBar', shape: 'arrowDown', size: 0.5, color: UP, text: tag(hi, d.candles[hi].high) },
      { time: d.candles[lo].time, position: 'belowBar', shape: 'arrowUp', size: 0.5, color: DOWN, text: tag(lo, d.candles[lo].low) },
    ].sort((a, b) => (a.time < b.time ? -1 : a.time > b.time ? 1 : 0)));
  };
  chart.timeScale().subscribeVisibleLogicalRangeChange(showHiLo);
  if (opt.ma) {
    for (const [key, color] of MAS) {
      if (!d[key] || !d[key].length) continue;
      const s = chart.addSeries(LC.LineSeries, { color, lineWidth: key === 'ma5' ? 2 : 1, priceLineVisible: false, lastValueVisible: false,
        crosshairMarkerVisible: false }, 0);
      s.setData(d[key]);
    }
  }

  // 2) 거래량
  const vol = chart.addSeries(LC.HistogramSeries, {
    priceFormat: KFMT, priceLineVisible: false, lastValueVisible: false,
  }, 1);
  vol.setData(d.volume.map((v) => ({
    time: v.time, value: v.value,
    color: p && v.time === p.surge_day ? SURGE : pbDays.has(v.time) ? (v.up ? 'rgba(229,57,53,.45)' : 'rgba(30,136,229,.45)') : (v.up ? UP : DOWN),
  })));

  // 3) OBV
  const obv = chart.addSeries(LC.LineSeries, {
    color: OBVC, lineWidth: 2, priceFormat: KFMT, priceLineVisible: false,
  }, 2);
  obv.setData(d.obv);
  if (d.obv_sig) {
    chart.addSeries(LC.LineSeries, { color: SIGC, lineWidth: 1, priceFormat: KFMT, priceLineVisible: false,
      lastValueVisible: false, crosshairMarkerVisible: false }, 2).setData(d.obv_sig);
  }
  if (p) {
    LC.createSeriesMarkers(obv, [{ time: p.surge_day, position: 'inBar', shape: 'circle', color: SURGE, size: 0.6 }]);
  }

  const maAt = Object.fromEntries(MAS.map(([k]) => [k, new Map((d[k] || []).map((x) => [x.time, x.value]))]));
  const byTime = new Map(d.candles.map((c, k) => [c.time, k]));
  const showOhlc = (k) => {
    const c = d.candles[k];
    if (!c) return;
    const prev = k > 0 ? d.candles[k - 1].close : null;
    const ch = prev ? (c.close / prev - 1) * 100 : null;
    const cls = ch > 0 ? 'up' : ch < 0 ? 'down' : '';
    document.getElementById('ohlc').innerHTML =
      `<div><b>${fmt.md(c.time)}</b> <b class="${cls}">${fmt.won(c.close)}${ch != null ? ` (${fmt.pct(ch)})` : ''}</b>` +
      ` <span class="hl">시 ${fmt.won(c.open)} 고 ${fmt.won(c.high)} 저 ${fmt.won(c.low)}</span></div>` +
      `<div>${opt.ma ? MAS.map(([key, color, label]) => (maAt[key].has(c.time) ? `<span style="color:${color}">■</span>${label} ${fmt.won(maAt[key].get(c.time))} ` : '')).join('') : ''}</div>`;
    volTitle.applyOptions({ lines: [{ text: `거래량 ${kfmt(d.volume[k].value)}`, color: C.text, fontSize: 12 }] });
    obvTitle.applyOptions({ lines: [{ text: `OBV ${kfmt(d.obv[k].value)}${d.obv_sig ? '  (파란 선 = 신호선)' : ''}`, color: C.text, fontSize: 12 }] });
  };
  const paneTitle = (i) => LC.createTextWatermark(chart.panes()[i], { horzAlign: 'left', vertAlign: 'top', lines: [] });
  const volTitle = paneTitle(1), obvTitle = paneTitle(2);
  showOhlc(d.candles.length - 1);
  chart.subscribeCrosshairMove((param) => {
    const k = param && param.time != null ? byTime.get(param.time) : undefined;
    showOhlc(k == null ? d.candles.length - 1 : k);
  });

  const panes = chart.panes();
  panes[0].setStretchFactor(3);
  panes[1].setStretchFactor(1);
  panes[2].setStretchFactor(1);
  const focusDay = focusPattern ? (p && p.surge_day ? p.surge_day : (s5 && s5.start_day ? s5.start_day : pickDay)) : '';
  applyRange(focusDay);
  showHiLo(chart.timeScale().getVisibleLogicalRange());
}

function chartUrl(c, n, sd, fresh = false) {
  const q = new URLSearchParams({ count: FETCH });
  if (n) q.set('name', n);
  if (sd) q.set('surge_day', sd);
  if (fresh) q.set('fresh', '1');
  if (isMa5) q.set('mode', 'ma5');
  for (const k of ['surge_pct', 'days', 'drop_min', 'drop_max']) {
    const v = qs.get(k) || listParams[k];
    if (v != null && v !== '') q.set(k, v);
  }
  return `/api/chart/${encodeURIComponent(c)}?${q}`;
}

// 주목도·테마·뉴스·재무 한 줄: 목록에서 확인한 것이 있으면 그대로, 없으면 차트와 따로 받음
async function drawSigs() {
  const el = document.getElementById('sigs'), my = code, cur = currentRankItem();
  const show = (sig) => { el.hidden = !sig; el.innerHTML = sig ? sigChips({ code: my, name, sig }, window.innerWidth >= 700) : ''; };
  const have = Signals.all()[my];
  const sig = Signals.fresh(have) ? have : cur && cur.sig;
  if (sig) { show(sig); return; }
  el.hidden = false;
  el.innerHTML = '<span class="muted"><span class="spin"></span> 주목도·테마·뉴스·재무 확인 중…</span>';
  let got = null;
  try { got = (await Signals.get([{ code: my, name }]))[my]; } catch (_) { /* 아래에서 감춤. 분석 버튼은 그대로 있음 */ }
  if (my === code) show(got);
}

async function load(fresh = false) {
  const my = ++seq;
  const el = document.getElementById('sumLine');
  setTitle(name);
  syncMetaControls();
  updateNav();
  drawSigs();
  el.innerHTML = `<span class="spin"></span> ${fresh ? '최신 시세 불러오는 중…' : '불러오는 중…'}`;
  try {
    const d = await api(chartUrl(code, name, surgeDay, fresh), { timeout: 30000 });
    if (my !== seq) return;
    if (d.name) { name = d.name; setTitle(name); document.getElementById('btnAnalyze').dataset.name = name; }
    lastData = d;
    info(d);
    draw(d);
    Seen.add(code);
    if (fresh) toast('시세를 새로고침했습니다', 1500);
    else prefetchNext();
  } catch (e) {
    if (my !== seq) return;
    el.innerHTML = `<span class="err">${esc(e.message)}</span> <button type="button" class="ghost small" id="btnRetry">다시</button>`;
    document.getElementById('btnRetry').onclick = () => load(fresh);
  }
}

btnRefresh.onclick = () => { if (code) load(true); };

// ‹ › 이전·다음 종목 (조회 결과 순서)
function index() { return list.findIndex((x) => x.code === code); }
function updateNav() {
  const i = index();
  const on = i >= 0 && list.length > 1;
  document.getElementById('btnPrev').hidden = !on;
  document.getElementById('btnNext').hidden = !on;
  document.getElementById('pos').textContent = on ? `${i + 1}/${list.length}` : '';
  if (on) {
    document.getElementById('btnPrev').disabled = i === 0;
    document.getElementById('btnNext').disabled = i === list.length - 1;
  }
}
function go(step) {
  const i = index();
  const x = list[i + step];
  if (i < 0 || !x) return;
  code = x.code; name = x.name || ''; surgeDay = x.surge_day || ''; pickDay = x.pick_day || '';
  const q = new URLSearchParams(location.search);
  q.set('code', code); q.set('name', name); q.set('surge_day', surgeDay); q.set('pick_day', pickDay);
  history.replaceState(null, '', '?' + q);
  load();
}
function prefetchNext() {
  const x = list[index() + 1];
  if (!x) return;
  setTimeout(() => api(chartUrl(x.code, x.name, x.surge_day), { timeout: 30000 }).catch(() => {}), 300);
}
if (isMa5) {      // 눌림 범위·급등일 대신 OBV 신호선
  document.getElementById('optZone').closest('label').hidden = true;
  document.getElementById('kSurge').hidden = true;
  document.getElementById('kSig').hidden = false;
}
const sumEl = document.getElementById('sum');
sumEl.open = localStorage.getItem('pb.sumOpen') === '1';
sumEl.addEventListener('toggle', () => localStorage.setItem('pb.sumOpen', sumEl.open ? '1' : '0'));
for (const [id, key, ls] of [['optMa', 'ma', 'pb.optMa'], ['optZone', 'zone', 'pb.optZone'], ['optTarget', 'target', 'pb.optTarget']]) {
  const box = document.getElementById(id);
  box.checked = opt[key];
  box.onchange = () => {
    opt[key] = box.checked;
    localStorage.setItem(ls, box.checked ? '1' : '0');
    if (lastData) {
      const range = chart && chart.timeScale().getVisibleLogicalRange();
      draw(lastData);
      if (range) chart.timeScale().setVisibleLogicalRange(range);
    }
  };
}
// 휴대폰: 차트 위쪽(제목·요약 줄)을 좌우로 밀면 이전·다음 종목 (차트 안은 확대·이동용이라 제외)
(function swipeNav() {
  let x0 = null, y0 = 0;
  for (const el of [document.querySelector('.bar'), document.getElementById('sum')]) {
    el.addEventListener('touchstart', (e) => {
      if (e.touches.length !== 1) { x0 = null; return; }
      x0 = e.touches[0].clientX; y0 = e.touches[0].clientY;
    }, { passive: true });
    el.addEventListener('touchend', (e) => {
      if (x0 == null) return;
      const dx = e.changedTouches[0].clientX - x0, dy = e.changedTouches[0].clientY - y0;
      x0 = null;
      if (Math.abs(dx) < 60 || Math.abs(dx) < Math.abs(dy) * 1.5) return;
      const i = index();
      const step = dx < 0 ? 1 : -1;
      if (i < 0 || !list[i + step]) { toast(i < 0 ? '조회 결과 목록에서 연 종목이 아닙니다' : (step > 0 ? '마지막 종목입니다' : '첫 종목입니다'), 1200); return; }
      go(step);
    }, { passive: true });
  }
})();
document.getElementById('btnPrev').onclick = () => go(-1);
document.getElementById('btnNext').onclick = () => go(1);
document.addEventListener('keydown', (e) => {
  if (e.ctrlKey || e.metaKey || e.altKey || document.querySelector('dialog[open]')) return;
  const tag = (e.target && e.target.tagName) || '';
  if (tag === 'INPUT' || tag === 'TEXTAREA') {
    if (e.key === 'Escape') e.target.blur();
    return;
  }
  if (e.key === 'ArrowLeft') go(-1);
  else if (e.key === 'ArrowRight') go(1);
  else if (e.key === 'Escape') document.getElementById('btnBack').click();
  else if (e.key === 's' || e.key === 'S') toggleStar();
  else if (e.key === 'a' || e.key === 'A') document.getElementById('btnAnalyze').click();
  else if (e.key === 'r' || e.key === 'R') { if (code) load(true); }
  else if (e.key === '1') setRange(35);
  else if (e.key === '2') setRange(60);
  else if (e.key === '3') setRange(120);
  else if (e.key === '4') setRange(250);
});

window.addEventListener('storage', (e) => {
  if (e.key === 'pb.stars') updateStarBtn();
  else if (e.key === 'pb.memos' && code && document.activeElement !== memoInput) memoInput.value = Memos.get(code);
});

if (!code) document.getElementById('sumLine').textContent = '종목코드가 없습니다';
else if (!Settings.ready) document.getElementById('sumLine').innerHTML = '<span class="err">서버 설정이 없습니다. 목록 화면의 ⚙ 에서 설정하세요.</span>';
else load();
