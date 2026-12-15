// 차트 화면: 캔들(+급등일·고점·눌림 표시) / 거래량 / OBV 세 칸.
// 1년치를 한 번 받아 두고 3M·6M·1Y 는 보이는 범위만 바꿈. ‹ › 로 조회 결과의 이전·다음 종목.
const LC = window.LightweightCharts;
const qs = new URLSearchParams(location.search);
let code = qs.get('code');
let name = qs.get('name') || '';
let surgeDay = qs.get('surge_day') || '';
const UP = '#e53935', DOWN = '#1e88e5', SURGE = '#f59e0b', ZONE = '#10b981', OBVC = '#a855f7';
const BUY = '#22c55e', STOP = '#f43f5e', MA5C = '#facc15', MA20C = '#38bdf8';
const opt = {
  ma: localStorage.getItem('pb.optMa') !== '0',          // 기본 켬
  zone: localStorage.getItem('pb.optZone') === '1',      // 기본 끔 (매수가 선과 겹쳐 복잡)
};
let lastData = null;
const FETCH = 250;               // 한 번에 받는 거래일 (1Y)
const RIGHT = window.innerWidth < 600 ? 9 : 6;   // 오른쪽 빈칸 (가격선 이름표가 최근 캔들을 가리지 않게)
let count = +(localStorage.getItem('pb.count') || (window.innerWidth < 600 ? 60 : 120));
const kfmt = (v) => { const a = Math.abs(v); return a >= 1e8 ? (v / 1e8).toFixed(1) + '억' : a >= 1e4 ? Math.round(v / 1e4).toLocaleString('ko-KR') + '만' : Math.round(v).toLocaleString('ko-KR'); };
const KFMT = { type: 'custom', formatter: kfmt, minMove: 1 };
let chart = null;
let bars = 0;
let seq = 0;                     // 빠르게 넘길 때 늦게 온 응답 무시

const list = ResultList.get();
const listParams = ResultList.params();

document.getElementById('btnBack').onclick = () => {
  if (window.opener && !IN_APP) window.close();
  else if (history.length > 1) history.back();
  else location.href = 'index.html';
};

function applyRange() {
  if (!chart || !bars) return;
  const ts = chart.timeScale();
  if (count >= bars) ts.fitContent();
  else ts.setVisibleLogicalRange({ from: bars - count, to: bars - 1 + RIGHT });
}
document.querySelectorAll('.ranges button').forEach((b) => {
  b.classList.toggle('on', +b.dataset.count === count);
  b.onclick = () => {
    count = +b.dataset.count;
    localStorage.setItem('pb.count', count);
    document.querySelectorAll('.ranges button').forEach((x) => x.classList.toggle('on', x === b));
    applyRange();
  };
});

function setTitle(n) {
  document.getElementById('title').innerHTML = `${esc(n || code)} <small class="muted">${esc(code)}</small>`;
  document.title = `${n || code} 차트`;
}

// 추천 매수가 칸: 1차·2차 매수가, 손절가, 목표가와 지금 위치
function buyPanel(d) {
  const el = document.getElementById('buy');
  const b = d.pullback && d.pullback.buy;
  el.hidden = !b;
  if (!b) return;
  const close = d.pullback.close;
  const gap = (v) => { const r = (v - close) / close * 100; return `<small>${r > 0 ? '+' : ''}${r.toFixed(1)}%</small>`; };
  el.className = 'buy ' + b.state;
  el.innerHTML = `
    <div class="state">지금 위치 · <b>${esc(b.text)}</b></div>
    <div class="levels">
      <span class="lv b1"><em>1차 매수</em>${fmt.won(b.buy1)} ${gap(b.buy1)}</span>
      <span class="lv b2"><em>2차 매수</em>${fmt.won(b.buy2)} ${gap(b.buy2)}</span>
      <span class="lv st"><em>손절</em>${fmt.won(b.stop)} ${gap(b.stop)}</span>
      <span class="lv tg"><em>목표</em>${fmt.won(b.target)} ${gap(b.target)}</span>
    </div>
    <details class="rule"><summary>어떻게 정했나요?</summary>
      급등 전날 종가에서 급등 뒤 고점까지 오른 폭을 기준으로, 그 폭의 38.2%만큼 내려온 값을 1차, 절반(50%) 내려온 값을 2차 매수가로 잡았습니다 (호가 단위로 내림).
      급등 전 종가를 깨면 급등분을 다 반납한 것이라 손절가, 급등 뒤 고점을 목표가로 둡니다. 투자 판단은 직접 하세요.
    </details>`;
}

// 접힌 한 줄: 추천 매수가 요약 (누르면 자세히)
function summary(d) {
  const p = d.pullback, b = p && p.buy;
  const el = document.getElementById('sumLine');
  if (b) {
    el.innerHTML = `<i class="dot ${b.state}"></i><span class="k">매수</span> <b class="g">${fmt.won(b.buy1)}</b>·<b class="g">${fmt.won(b.buy2)}</b>` +
      ` <span class="k">손절</span> <b class="r">${fmt.won(b.stop)}</b> <span class="k">목표</span> <b>${fmt.won(b.target)}</b>`;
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
  chart = LC.createChart(box, {
    autoSize: true,
    layout: { background: { color: '#0b1220' }, textColor: '#cbd5e1', fontSize: 11, attributionLogo: false,
      panes: { separatorColor: '#334155', enableResize: true } },
    grid: { vertLines: { color: '#1e293b' }, horzLines: { color: '#1e293b' } },
    rightPriceScale: { borderColor: '#334155' },
    timeScale: { borderColor: '#334155', rightOffset: RIGHT },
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
      markers.push({ time: p.high_day, position: 'aboveBar', shape: 'arrowDown', color: '#f8fafc', text: p.buy ? '' : '고점' });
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
  if (opt.ma) {
    for (const [key, color] of [['ma5', MA5C], ['ma20', MA20C]]) {
      if (!d[key] || !d[key].length) continue;
      const s = chart.addSeries(LC.LineSeries, { color, lineWidth: 1, priceLineVisible: false, lastValueVisible: false,
        crosshairMarkerVisible: false }, 0);
      s.setData(d[key]);
    }
  }

  // 2) 거래량 (급등일 주황, 조정 기간은 흐리게 = 거래량 마름 확인)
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
  if (p) {
    LC.createSeriesMarkers(obv, [{ time: p.surge_day, position: 'inBar', shape: 'circle', color: SURGE, size: 0.6 }]);
  }

  // 손가락·마우스가 가리키는 날의 시세 (없으면 마지막 날)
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

function chartUrl(c, n, sd) {
  const q = new URLSearchParams({ count: FETCH });
  if (n) q.set('name', n);
  if (sd) q.set('surge_day', sd);
  for (const k of ['surge_pct', 'days', 'drop_min', 'drop_max']) {
    const v = qs.get(k) || listParams[k];
    if (v != null && v !== '') q.set(k, v);
  }
  return `/api/chart/${encodeURIComponent(c)}?${q}`;
}

async function load() {
  const my = ++seq;
  const el = document.getElementById('sumLine');
  setTitle(name);
  updateNav();
  el.innerHTML = '<span class="spin"></span> 불러오는 중…';
  try {
    const d = await api(chartUrl(code, name, surgeDay), { timeout: 30000 });
    if (my !== seq) return;
    if (d.name) { name = d.name; setTitle(name); }
    lastData = d;
    info(d);
    draw(d);
    Seen.add(code);
    prefetchNext();
  } catch (e) {
    if (my !== seq) return;
    el.innerHTML = `<span class="err">${esc(e.message)}</span> <button type="button" class="ghost small" id="btnRetry">다시</button>`;
    document.getElementById('btnRetry').onclick = load;
  }
}

// ‹ › 이전·다음 종목 (조회 결과 순서). 페이지를 다시 읽지 않고 차트만 바꿈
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
// 다음 종목 차트를 미리 받아 둠 (서버가 5분 동안 캐시하라고 알려 줘서 넘기면 바로 뜸)
function prefetchNext() {
  const x = list[index() + 1];
  if (!x) return;
  setTimeout(() => api(chartUrl(x.code, x.name, x.surge_day), { timeout: 30000 }).catch(() => {}), 300);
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
    if (lastData) {          // 보던 범위 그대로 다시 그림
      const range = chart && chart.timeScale().getVisibleLogicalRange();
      draw(lastData);
      if (range) chart.timeScale().setVisibleLogicalRange(range);
    }
  };
}
document.getElementById('btnPrev').onclick = () => go(-1);
document.getElementById('btnNext').onclick = () => go(1);
document.addEventListener('keydown', (e) => {
  if (e.ctrlKey || e.metaKey || e.altKey) return;
  if (e.key === 'ArrowLeft') go(-1);
  else if (e.key === 'ArrowRight') go(1);
  else if (e.key === 'Escape') document.getElementById('btnBack').click();
});

if (!code) document.getElementById('sumLine').textContent = '종목코드가 없습니다';
else if (!Settings.ready) document.getElementById('sumLine').innerHTML = '<span class="err">서버 설정이 없습니다. 목록 화면의 ⚙ 에서 설정하세요.</span>';
else load();
