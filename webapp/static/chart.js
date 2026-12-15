// 차트 화면: 캔들(+급등일·고점·눌림 표시) / 거래량 / OBV 세 칸.
const LC = window.LightweightCharts;
const qs = new URLSearchParams(location.search);
const code = qs.get('code');
const UP = '#e53935', DOWN = '#1e88e5', SURGE = '#f59e0b', ZONE = '#10b981', OBVC = '#a855f7';
let count = +(localStorage.getItem('pb.count') || (window.innerWidth < 600 ? 60 : 120));
const kfmt = (v) => { const a = Math.abs(v); return a >= 1e8 ? (v / 1e8).toFixed(1) + '억' : a >= 1e4 ? Math.round(v / 1e4).toLocaleString('ko-KR') + '만' : Math.round(v).toLocaleString('ko-KR'); };
const KFMT = { type: 'custom', formatter: kfmt, minMove: 1 };
let chart = null;

document.getElementById('btnBack').onclick = () => {
  if (window.opener && !IN_APP) window.close();
  else if (history.length > 1) history.back();
  else location.href = 'index.html';
};
document.querySelectorAll('.ranges button').forEach((b) => {
  b.classList.toggle('on', +b.dataset.count === count);
  b.onclick = () => {
    count = +b.dataset.count;
    localStorage.setItem('pb.count', count);
    document.querySelectorAll('.ranges button').forEach((x) => x.classList.toggle('on', x === b));
    load();
  };
});

function setTitle(name) {
  document.getElementById('title').textContent = `${name || code} ${code}`;
  document.title = `${name || code} 차트`;
}
setTitle(qs.get('name'));

function info(d) {
  const p = d.pullback;
  const el = document.getElementById('info');
  if (!p) { el.innerHTML = '<span class="muted">최근 구간에 급등일이 없어 눌림 표시는 생략했습니다.</span>'; return; }
  el.innerHTML = [
    `<span class="tag surge">급등 ${fmt.md(p.surge_day)} ${fmt.pct(p.surge_pct)}</span>`,
    `<span class="tag">고점 ${fmt.won(p.high)} (${fmt.md(p.high_day)})</span>`,
    `<span class="tag zone">현재 ${fmt.won(p.close)} · 고가 대비 -${p.drop}%</span>`,
    `<span class="tag">${p.after}일 경과</span>`,
    p.vol_mult != null ? `<span class="tag">급등일 거래량 ${p.vol_mult}배</span>` : '',
    p.vol_dry != null ? `<span class="tag">조정 거래량 ${p.vol_dry}%</span>` : '',
    `<span class="tag muted">급등 전 종가 ${fmt.won(p.base)}</span>`,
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
    timeScale: { borderColor: '#334155', rightOffset: 3 },
    crosshair: { mode: LC.CrosshairMode.Normal },
    localization: { locale: 'ko-KR' },
  });
  const p = d.pullback;
  const pbDays = new Set(p ? p.pullback_days : []);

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
      markers.push({ time: p.high_day, position: 'aboveBar', shape: 'arrowDown', color: '#f8fafc', text: '고점' });
    }
    markers.sort((a, b) => (a.time < b.time ? -1 : 1));
    LC.createSeriesMarkers(candle, markers);
    candle.createPriceLine({ price: p.high, color: '#94a3b8', lineStyle: LC.LineStyle.Dotted, lineWidth: 1, title: '고점' });
    candle.createPriceLine({ price: p.zone_top, color: ZONE, lineStyle: LC.LineStyle.Dashed, lineWidth: 1, title: '눌림 상단' });
    candle.createPriceLine({ price: p.zone_bottom, color: ZONE, lineStyle: LC.LineStyle.Dashed, lineWidth: 1, title: '눌림 하단' });
    candle.createPriceLine({ price: p.base, color: '#64748b', lineStyle: LC.LineStyle.SparseDotted, lineWidth: 1, title: '급등 전' });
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

  const panes = chart.panes();
  panes[0].setStretchFactor(3);
  panes[1].setStretchFactor(1);
  panes[2].setStretchFactor(1.2);
  chart.timeScale().fitContent();
}

async function load() {
  const el = document.getElementById('info');
  el.innerHTML = '<span class="spin"></span> 불러오는 중…';
  const q = new URLSearchParams({ count });
  for (const k of ['surge_day', 'surge_pct', 'days', 'drop_min', 'drop_max']) if (qs.get(k)) q.set(k, qs.get(k));
  try {
    const d = await api(`/api/chart/${encodeURIComponent(code)}?${q}`);
    if (d.name) setTitle(d.name);
    info(d);
    draw(d);
  } catch (e) {
    el.innerHTML = `<span class="err">${esc(e.message)}</span>`;
  }
}

if (!code) document.getElementById('info').textContent = '종목코드가 없습니다';
else if (!Settings.ready) document.getElementById('info').innerHTML = '<span class="err">서버 설정이 없습니다. 목록 화면의 ⚙ 에서 설정하세요.</span>';
else load();
