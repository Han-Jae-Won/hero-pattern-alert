// 차트 화면: 캔들(+급등일·고점·눌림·매수가·이평선) / 거래량 / OBV 세 칸.
// 1년치를 한 번 받아 두고 3M·6M·1Y 는 보이는 범위만 바꿈. ‹ › 로 조회 결과의 이전·다음 종목.
const LC = window.LightweightCharts;
const qs = new URLSearchParams(location.search);
let code = qs.get('code');
let name = qs.get('name') || '';
let surgeDay = qs.get('surge_day') || '';
const isMa5 = qs.get('mode') === 'ma5';      // 5일선 지지 검색기에서 연 차트
const UP = '#e53935', DOWN = '#1e88e5', SURGE = '#f59e0b', ZONE = '#10b981', OBVC = '#a855f7';
const BUY = '#22c55e', STOP = '#f43f5e', MA5C = '#facc15', MA20C = '#38bdf8', MA60C = '#f472b6', SIGC = '#60a5fa';
const opt = {
  ma: localStorage.getItem('pb.optMa') !== '0',
  zone: localStorage.getItem('pb.optZone') === '1',
};
const features = JSON.parse(localStorage.getItem('pb.features') || '{"fixed":false}');
let lastData = null;
const FETCH = 250;
const RIGHT = window.innerWidth < 600 ? 9 : 6;
let count = +(localStorage.getItem('pb.count') || (window.innerWidth < 600 ? 60 : 120));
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
  localStorage.setItem('pb.count', count);
  document.querySelectorAll('.ranges button').forEach((x) => x.classList.toggle('on', +x.dataset.count === count));
  applyRange();
}

function applyRange() {
  if (!chart || !bars) return;
  const ts = chart.timeScale();
  if (count >= bars) ts.fitContent();
  else ts.setVisibleLogicalRange({ from: bars - count, to: bars - 1 + RIGHT });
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
  const rk = cur && cur.rank ? `<span class="rk ${cur.rank === 1 ? 'r1' : cur.rank === 2 ? 'r2' : cur.rank === 3 ? 'r3' : 'rn'}">${cur.rank <= 3 ? `${cur.rank}순위` : `${cur.rank}위`}${cur.score != null ? ` <small>${cur.score}점</small>` : ''}</span> ` : '';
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
  const rrLine = b.rr ? `<span class="rr-info">1차 기준 목표 +${b.reward_pct}% · 손절 -${b.risk_pct}% · <b>손익비 1 : ${b.rr}</b></span>` : '';
  el.className = 'buy ' + b.state;
  el.innerHTML = `
    <div class="state">
      <span>지금 위치 · <b>${esc(b.text)}</b></span>
      ${rrLine}
    </div>
    <div class="levels">
      <button type="button" class="lv b1" data-price="${b.buy1}" data-label="1차 매수가"><em>1차 매수</em>${fmt.won(b.buy1)} ${gap(b.buy1)}</button>
      <button type="button" class="lv b2" data-price="${b.buy2}" data-label="2차 매수가"><em>2차 매수</em>${fmt.won(b.buy2)} ${gap(b.buy2)}</button>
      <button type="button" class="lv st" data-price="${b.stop}" data-label="손절가"><em>손절</em>${fmt.won(b.stop)} ${gap(b.stop)}</button>
      <button type="button" class="lv tg" data-price="${b.target}" data-label="목표가"><em>목표</em>${fmt.won(b.target)} ${gap(b.target)}</button>
    </div>
    <button type="button" class="split-copy wide" data-split="1">📤 3분할 복사·공유 · ${buySplit3(b).map(fmt.won).join(' / ')}</button>
    <details class="rule"><summary>어떻게 정했나요? (가격을 누르면 복사됩니다)</summary>
      ${isMa5 ? '5일선을 1차, 5일선보다 1.5% 아래를 2차 매수가로 잡았습니다 (호가 단위로 내림). 5일선보다 3% 내려가면 지지가 깨진 것으로 보고 손절가, 최근 20일 고가를 목표가로 둡니다 (고가가 1차에서 5% 안쪽이면 +10%). 5일선은 매일 바뀌니 매수가도 매일 바뀝니다. 투자 판단은 직접 하세요.' : `급등 전날 종가에서 급등 뒤 고점까지 오른 폭을 기준으로, 그 폭의 38.2%만큼 내려온 값을 1차, 절반(50%) 내려온 값을 2차 매수가로 잡았습니다 (호가 단위로 내림).
      급등 전 종가를 깨면 급등분을 다 반납한 것이라 손절가, 급등 뒤 고점을 목표가로 둡니다. 투자 판단은 직접 하세요.`}
    </details>`;
}

document.getElementById('buy').addEventListener('click', async (e) => {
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

// 접힌 한 줄: 추천 매수가 요약 (누르면 자세히)
function summary(d) {
  const p = d.pullback, z = p || d.support, b = z && z.buy;
  const el = document.getElementById('sumLine');
  if (b) {
    el.innerHTML = `<i class="dot ${b.state}"></i><span class="k">매수</span> <b class="g">${fmt.won(b.buy1)}</b>·<b class="g">${fmt.won(b.buy2)}</b>` +
      ` <span class="k">손절</span> <b class="r">${fmt.won(b.stop)}</b> <span class="k">목표</span> <b>${fmt.won(b.target)}</b>` +
      (b.rr ? ` <span class="k">R:R</span> <b>1:${b.rr}</b>` : '');
  } else if (p) {
    el.innerHTML = `급등 ${fmt.md(p.surge_day)} ${fmt.pct(p.surge_pct)} · 고가 대비 -${p.drop}%`;
  } else {
    el.innerHTML = '<span class="muted">최근 구간에 급등일이 없어 눌림 표시는 생략했습니다.</span>';
  }
}

function info(d) {
  summary(d);
  buyPanel(d);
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
  const C = L ? { bg: '#ffffff', text: '#334155', line: '#cbd5e1', grid: '#eef2f7' }
    : { bg: '#0b1220', text: '#cbd5e1', line: '#334155', grid: '#1e293b' };
  chart = LC.createChart(box, {
    autoSize: true,
    layout: { background: { color: C.bg }, textColor: C.text, fontSize: 11, attributionLogo: false,
      panes: { separatorColor: C.line, enableResize: true } },
    grid: { vertLines: { color: C.grid }, horzLines: { color: C.grid } },
    rightPriceScale: { borderColor: C.line },
    timeScale: { borderColor: C.line, rightOffset: RIGHT },
    crosshair: { mode: LC.CrosshairMode.Normal },
    localization: { locale: 'ko-KR' },
  });
  const p = d.pullback;
  const pbDays = new Set(p ? p.pullback_days : []);
  bars = d.candles.length;

  // 1) 캔들
  const candle = chart.addSeries(LC.CandlestickSeries, {
    upColor: UP, downColor: DOWN, borderUpColor: UP, borderDownColor: DOWN, wickUpColor: UP, wickDownColor: DOWN,
    priceFormat: { type: 'custom', minMove: 1, formatter: (v) => Math.round(v).toLocaleString('ko-KR') },
  }, 0);
  candle.setData(d.candles.map((c) => (c.time === (p && p.surge_day) ? { ...c, color: SURGE, borderColor: SURGE, wickColor: SURGE } : c)));

  if (p) {
    const markers = [
      { time: p.surge_day, position: 'belowBar', shape: 'arrowUp', color: SURGE, text: `급등 ${fmt.pct(p.surge_pct)}` },
      { time: d.candles[d.candles.length - 1].time, position: 'belowBar', shape: 'circle', color: ZONE, text: `눌림 -${p.drop}%` },
    ];
    if (p.high_day !== d.candles[d.candles.length - 1].time) {
      markers.push({ time: p.high_day, position: 'aboveBar', shape: 'arrowDown', color: L ? '#0f172a' : '#f8fafc', text: p.buy ? '' : '고점' });
    }
    markers.sort((a, b) => (a.time < b.time ? -1 : 1));
    LC.createSeriesMarkers(candle, markers);
    const b = p.buy;
    candle.createPriceLine({ price: p.high, color: '#94a3b8', lineStyle: LC.LineStyle.Dotted, lineWidth: 1, title: b ? '목표' : '고점' });
    if (b) {
      candle.createPriceLine({ price: b.buy1, color: BUY, lineStyle: LC.LineStyle.Solid, lineWidth: 2, title: '1차' });
      candle.createPriceLine({ price: b.buy2, color: BUY, lineStyle: LC.LineStyle.Dashed, lineWidth: 2, title: '2차' });
      candle.createPriceLine({ price: b.stop, color: STOP, lineStyle: LC.LineStyle.Dashed, lineWidth: 1, title: '손절' });
    }
    if (opt.zone || !b) {
      candle.createPriceLine({ price: p.zone_top, color: ZONE, lineStyle: LC.LineStyle.SparseDotted, lineWidth: 1, title: '눌림 상단', axisLabelVisible: false });
      candle.createPriceLine({ price: p.zone_bottom, color: ZONE, lineStyle: LC.LineStyle.SparseDotted, lineWidth: 1, title: '눌림 하단', axisLabelVisible: false });
    }
  }
  const s5 = d.support;
  if (s5) {
    const lastT = d.candles[bars - 1].time;
    const mk = s5.touch_days.filter((t) => t !== s5.start_day)
      .map((t) => ({ time: t, position: 'belowBar', shape: 'circle', color: ZONE, size: 0.6 }));
    if (s5.hold) mk.push({ time: s5.start_day, position: 'belowBar', shape: 'arrowUp', color: ZONE, text: `지지 ${s5.hold}일` });
    else mk.push({ time: lastT, position: 'aboveBar', shape: 'arrowDown', color: STOP, text: '5일선 아래' });
    mk.sort((a, b) => (a.time < b.time ? -1 : 1));
    LC.createSeriesMarkers(candle, mk);
    const b = s5.buy;
    candle.createPriceLine({ price: b.target, color: '#94a3b8', lineStyle: LC.LineStyle.Dotted, lineWidth: 1, title: '목표' });
    candle.createPriceLine({ price: b.buy1, color: BUY, lineStyle: LC.LineStyle.Solid, lineWidth: 2, title: '1차' });
    candle.createPriceLine({ price: b.buy2, color: BUY, lineStyle: LC.LineStyle.Dashed, lineWidth: 2, title: '2차' });
    candle.createPriceLine({ price: b.stop, color: STOP, lineStyle: LC.LineStyle.Dashed, lineWidth: 1, title: '손절' });
  }
  if (opt.ma) {
    for (const [key, color] of [['ma5', MA5C], ['ma20', MA20C], ['ma60', MA60C]]) {
      if (!d[key] || !d[key].length) continue;
      const s = chart.addSeries(LC.LineSeries, { color, lineWidth: isMa5 && key === 'ma5' ? 2 : 1, priceLineVisible: false, lastValueVisible: false,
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

  const byTime = new Map(d.candles.map((c, k) => [c.time, k]));
  const showOhlc = (k) => {
    const c = d.candles[k];
    if (!c) return;
    const prev = k > 0 ? d.candles[k - 1].close : null;
    const ch = prev ? (c.close / prev - 1) * 100 : null;
    const cls = ch > 0 ? 'up' : ch < 0 ? 'down' : '';
    document.getElementById('ohlc').innerHTML =
      `<b>${c.time.slice(2).replaceAll('-', '.')}</b> 시 ${fmt.won(c.open)} 고 ${fmt.won(c.high)} 저 ${fmt.won(c.low)} ` +
      `종 <b class="${cls}">${fmt.won(c.close)}${ch != null ? ` (${fmt.pct(ch)})` : ''}</b>` +
      ` · 거래량 ${kfmt(d.volume[k].value)} · OBV ${kfmt(d.obv[k].value)}`;
  };
  showOhlc(d.candles.length - 1);
  chart.subscribeCrosshairMove((param) => {
    const k = param && param.time != null ? byTime.get(param.time) : undefined;
    showOhlc(k == null ? d.candles.length - 1 : k);
  });

  const panes = chart.panes();
  panes[0].setStretchFactor(3);
  panes[1].setStretchFactor(1);
  panes[2].setStretchFactor(1.2);
  applyRange();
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

async function load(fresh = false) {
  const my = ++seq;
  const el = document.getElementById('sumLine');
  setTitle(name);
  syncMetaControls();
  updateNav();
  el.innerHTML = `<span class="spin"></span> ${fresh ? '최신 시세 불러오는 중…' : '불러오는 중…'}`;
  try {
    const d = await api(chartUrl(code, name, surgeDay, fresh), { timeout: 30000 });
    if (my !== seq) return;
    if (d.name) { name = d.name; setTitle(name); }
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
  code = x.code; name = x.name || ''; surgeDay = x.surge_day || '';
  const q = new URLSearchParams(location.search);
  q.set('code', code); q.set('name', name); q.set('surge_day', surgeDay);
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
for (const [id, key, ls] of [['optMa', 'ma', 'pb.optMa'], ['optZone', 'zone', 'pb.optZone']]) {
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
  if (e.ctrlKey || e.metaKey || e.altKey) return;
  const tag = (e.target && e.target.tagName) || '';
  if (tag === 'INPUT' || tag === 'TEXTAREA') {
    if (e.key === 'Escape') e.target.blur();
    return;
  }
  if (e.key === 'ArrowLeft') go(-1);
  else if (e.key === 'ArrowRight') go(1);
  else if (e.key === 'Escape') document.getElementById('btnBack').click();
  else if (e.key === 's' || e.key === 'S') toggleStar();
  else if (e.key === 'r' || e.key === 'R') { if (code) load(true); }
  else if (e.key === '1') setRange(60);
  else if (e.key === '2') setRange(120);
  else if (e.key === '3') setRange(250);
});

window.addEventListener('storage', (e) => {
  if (e.key === 'pb.stars') updateStarBtn();
  else if (e.key === 'pb.memos' && code && document.activeElement !== memoInput) memoInput.value = Memos.get(code);
});

if (!code) document.getElementById('sumLine').textContent = '종목코드가 없습니다';
else if (!Settings.ready) document.getElementById('sumLine').innerHTML = '<span class="err">서버 설정이 없습니다. 목록 화면의 ⚙ 에서 설정하세요.</span>';
else load();
