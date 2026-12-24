// 첫 화면. 아래 메뉴로 셋을 오감: 오늘(시장·찜 알림·3종목) · 찾기(조건 → 조회 → 종목 카드) · 종목 확인.
// 검색기는 두 가지(MODES): 눌림목(pb) · 5일선 지지(ma5). 조건·결과·정렬을 따로 기억함.
const form = document.getElementById('form');
const condBox = document.getElementById('condBox');
const condSummary = document.getElementById('condSummary');
const statusEl = document.getElementById('status');
const chipsEl = document.getElementById('chips');
const results = document.getElementById('results');
const tools = document.getElementById('tools');
const filterEl = document.getElementById('filter');
const sortEl = document.getElementById('sort');
const dlg = document.getElementById('dlgSettings');
let features = JSON.parse(localStorage.getItem('pb.features') || '{"fixed":true}');
const lastBy = { pb: null, ma5: null };
let last = null;          // 지금 검색기의 결과 (= lastBy[mode])
let shown = [];
let busy = null;
let activeChip = localStorage.getItem('pb.chip') || 'all';

const PB_PRESETS = {
  swing: {
    days: 15, surge_pct: 15, drop_min: 5, drop_max: 25, min_days_after: 2, max_days_after: 10,
    vol_mult: 2.0, vol_dry: 0.5, obv_keep: 0.7, obv_slope: false, keep_base: true,
  },
  wide: {
    days: 15, surge_pct: 12, drop_min: 3, drop_max: 30, min_days_after: 1, max_days_after: 10,
    vol_mult: 0, vol_dry: 0, obv_keep: 0, obv_slope: false, keep_base: true,
  },
};
const MA5_PRESETS = {
  tight: {
    hold: 5, rise_days: 5, gap_max: 3, touch_min: 2, max_day: 10, vol_max: 1, value_min: 10, above_ma20: true, obv_sig: true,
  },
  wide: {
    hold: 3, rise_days: 2, gap_max: 7, touch_min: 0, max_day: 0, vol_max: 0, value_min: 5, above_ma20: false, obv_sig: false,
  },
};
// key: localStorage 이름 뒤에 붙임 (눌림목은 예전 이름 그대로)
const MODES = {
  pb: {
    key: '', path: '/api/pullback', button: '눌림목 조회', defaultsKey: 'defaults',
    num: ['surge_pct', 'days', 'drop_min', 'drop_max', 'min_days_after', 'max_days_after', 'vol_mult', 'vol_dry', 'obv_keep'],
    bool: ['obv_slope', 'keep_base'],
    presets: PB_PRESETS, presetNames: [['default', '단타 기본', '며칠만 짧게 쉰 종목'], ['swing', '스윙 여유', '10일까지 넉넉히'], ['wide', '넓게 보기', '조건을 풀어 많이']],
    sorts: [['rank', '추천 순위순'], ['buy_near', '매수가 가까운순'], ['recent', '최근 급등순'], ['pct', '급등률 높은순'],
      ['drop', '많이 눌린순'], ['drop_asc', '덜 눌린순'], ['vol', '거래량 배수순'], ['obv', 'OBV 유지율순']],
  },
  ma5: {
    key: '.ma5', path: '/api/ma5', button: '5일선 지지 조회', defaultsKey: 'defaults_ma5',
    num: ['hold', 'rise_days', 'gap_max', 'touch_min', 'max_day', 'vol_max', 'value_min'],
    bool: ['above_ma20', 'obv_sig'],
    presets: MA5_PRESETS, presetNames: [['default', '기본', '보통 기준'], ['tight', '엄격하게', '더 확실한 것만'], ['wide', '넓게 보기', '조건을 풀어 많이']],
    sorts: [['rank', '추천 순위순'], ['buy_near', '매수가 가까운순'], ['hold', '오래 지지한순'], ['hold_asc', '막 시작한순'],
      ['value', '거래대금 많은순']],
  },
};
let mode = localStorage.getItem('pb.mode') === 'ma5' ? 'ma5' : 'pb';
let M = MODES[mode];
const loadDefaults = (m) => JSON.parse(localStorage.getItem('pb.defaults' + MODES[m].key) || 'null');
let defaults = loadDefaults(mode);

// 아래 메뉴로 고른 화면. 주소 뒤 #find 처럼 적어 두어 차트를 보고 돌아와도 그 화면이 나옴
const VIEWS = ['today', 'find', 'check'];
let view = VIEWS.includes(location.hash.slice(1)) ? location.hash.slice(1) : 'today';
const viewTop = {};
function showView(v) {
  if (v !== view) viewTop[view] = window.scrollY;
  view = v;
  document.querySelectorAll('[data-pane]').forEach((p) => { p.hidden = p.dataset.pane !== v; });
  document.querySelectorAll('.tabbar [data-view]').forEach((a) => {
    a.classList.toggle('on', a.dataset.view === v);
    if (a.dataset.view === v) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
  });
  history.replaceState(null, '', '#' + v);
  document.getElementById('btnHelp').dataset.help = { today: 'start', find: 'find', check: 'where' }[v];
}
showView(view);
document.addEventListener('click', (e) => {
  const a = e.target.closest('a[data-view]');
  if (!a) return;
  e.preventDefault();
  const again = a.dataset.view === view;
  showView(a.dataset.view);
  window.scrollTo(0, again ? 0 : viewTop[view] || 0);
}, true);

function showStatus(msg, kind = '', el = statusEl) {
  el.hidden = !msg;
  el.className = 'status ' + kind;
  el.innerHTML = msg || '';
}
// 서버 연결 문제: 어느 화면에서나 맨 위에 보임
const showNotice = (msg, kind) => showStatus(msg, kind, document.getElementById('notice'));

function updatePresetState() {
  const q = readForm();
  const match = (p) => p && M.num.every((k) => Number(q[k]) === Number(p[k])) && M.bool.every((k) => !!q[k] === !!p[k]);
  document.querySelectorAll('.presets button[data-preset]').forEach((b) => {
    const k = b.dataset.preset;
    const p = k === 'default' ? defaults : M.presets[k];
    b.classList.toggle('on', !!match(p));
  });
}

// 지금 조건을 한 문장으로 (펼쳤을 때) · 고른 프리셋 이름만 (접었을 때)
function updateCondSummary() {
  const q = readForm();
  updatePresetState();
  const on = document.querySelector('.presets button.on');
  const name = on ? M.presetNames.find(([k]) => k === on.dataset.preset)[1] : defaults ? '직접 고친 조건' : '';
  condSummary.textContent = [q.day ? `${fmt.md(q.day)} 기준` : '', name].filter(Boolean).join(' · ');
  const parts = [];
  if (mode === 'ma5') {
    if (+q.hold) parts.push(`5일선을 ${q.hold}일 이상 지키고`);
    if (q.gap_max) parts.push(`5일선에서 ${q.gap_max}% 안쪽에 있는`);
  } else {
    if (q.surge_pct) parts.push(`하루 ${q.surge_pct}% 이상 오른 뒤`);
    if (q.min_days_after) parts.push(+q.max_days_after ? `${q.min_days_after}~${q.max_days_after}일 지났고` : `${q.min_days_after}일 이상 지났고`);
    if (q.drop_min && q.drop_max) parts.push(`고점에서 ${q.drop_min}~${q.drop_max}% 내려온`);
  }
  const extra = mode === 'ma5' ? q.obv_sig : +q.vol_mult > 0 || +q.vol_dry > 0 || +q.obv_keep > 0;
  document.getElementById('condText').innerHTML = (q.day ? `<b>${fmt.md(q.day)} 기준</b> <button type="button" class="mini" data-day-clear>최근 날짜로</button><br>` : '') +
    esc(parts.join(' ')) + ' 종목을 찾아요.' + (extra ? ' 거래량 흐름도 함께 봐요.' : '');
}
document.getElementById('condText').addEventListener('click', (e) => {
  if (e.target.closest('[data-day-clear]')) { form.elements.day.value = ''; saveForm(); updateCondSummary(); }
});

function fillForm(p) {
  for (const k of M.num) if (p[k] != null) form.elements[k].value = p[k];
  for (const k of M.bool) if (p[k] != null) form.elements[k].checked = !!p[k];
  updateCondSummary();
}

function readForm() {
  const q = {};
  if (form.elements.day.value) q.day = form.elements.day.value;
  for (const k of M.num) if (form.elements[k].value !== '') q[k] = form.elements[k].value;
  for (const k of M.bool) q[k] = form.elements[k].checked;
  return q;
}

function saveForm() { localStorage.setItem('pb.form' + M.key, JSON.stringify({ ...readForm(), savedOn: todayKST() })); }

function restoreForm() {
  if (defaults) fillForm(defaults);
  const saved = JSON.parse(localStorage.getItem('pb.form' + M.key) || 'null');
  if (saved) { fillForm(saved); form.elements.day.value = (saved.savedOn === todayKST() && saved.day) || ''; }      // 기준일은 고른 날에만 기억 (다음 날 옛 날짜로 조회하지 않게)
  updateCondSummary();
}

form.elements.day.max = todayKST();
form.addEventListener('input', updateCondSummary);
form.addEventListener('change', updateCondSummary);

document.getElementById('btnDayToday').onclick = () => { form.elements.day.value = todayKST(); updateCondSummary(); };
document.getElementById('btnDayPrev').onclick = () => {
  form.elements.day.value = prevWeekdayKST(form.elements.day.value || todayKST());
  updateCondSummary();
};

document.getElementById('presets').addEventListener('click', (e) => {
  const b = e.target.closest('button[data-preset]');
  if (!b) return;
  const p = b.dataset.preset === 'default' ? defaults : M.presets[b.dataset.preset];
  if (p) fillForm(p);
  saveForm();
  toast(`'${b.firstChild.textContent}' 조건 적용`);
});

// 검색기 바꾸기: 조건 칸·프리셋·정렬을 바꾸고, 그 검색기의 지난 결과를 다시 보여 줌
function applyMode() {
  M = MODES[mode];
  defaults = loadDefaults(mode);
  last = lastBy[mode];
  document.querySelectorAll('#findModes button').forEach((b) => {
    b.classList.toggle('on', b.dataset.mode === mode);
    b.setAttribute('aria-pressed', b.dataset.mode === mode);
  });
  document.querySelectorAll('[data-mode-box]').forEach((f) => { f.hidden = f.disabled = f.dataset.modeBox !== mode; });
  document.getElementById('presets').innerHTML = M.presetNames
    .map(([k, label, desc]) => `<button type="button" data-preset="${k}">${label}<small>${desc}</small></button>`).join('');
  document.getElementById('btnSearch').textContent = M.button;
  sortEl.innerHTML = M.sorts.map(([k, label]) => `<option value="${k}">${label}</option>`).join('');
  const s = localStorage.getItem('pb.sort2' + M.key);
  sortEl.value = M.sorts.some(([k]) => k === s) ? s : 'rank';
  restoreForm();
}
function setMode(m) {
  if (m === mode) return;
  if (busy) { toast('조회가 끝난 뒤 바꿔 주세요'); return; }
  saveForm();
  mode = m;
  localStorage.setItem('pb.mode', mode);
  filterEl.value = '';
  activeChip = 'all';
  applyMode();
  btReset();
  if (last) render(); else if (!showDaily()) { condBox.open = true; showEmpty(); }
}
document.getElementById('findModes').addEventListener('click', (e) => { const b = e.target.closest('button[data-mode]'); if (b) setMode(b.dataset.mode); });
// 오늘 화면의 [눌림목] [5일선 지지]: 찾기 화면으로 가면서 그 검색기를 고름
document.getElementById('goModes').addEventListener('click', (e) => {
  const b = e.target.closest('button[data-go]');
  if (!b) return;
  setMode(b.dataset.go);
  showView('find');
  window.scrollTo(0, 0);
});

async function connect() {
  if (!Settings.ready) { openSettings(); showNotice('먼저 ⚙ 에서 토큰을 넣으세요.', 'warn'); return false; }
  restoreForm();
  try {
    const r = await api('/api/ping', { timeout: 20000 });
    for (const m of Object.values(MODES)) {
      if (r[m.defaultsKey]) localStorage.setItem('pb.defaults' + m.key, JSON.stringify(r[m.defaultsKey]));
    }
    defaults = loadDefaults(mode);
    features = r.features || features;
    localStorage.setItem('pb.features', JSON.stringify(features));
    restoreForm();
    showNotice('');
    Sync.run().catch(() => {}).then(checkAlerts);      // 서버에 보관한 찜·메모를 먼저 받음
    checkDaily();
    drawMarket();
    Journal.sync().catch(() => {});
    return true;
  } catch (e) {
    showNotice(esc(e.message), 'err');
    if (e.status === 401) openSettings();
    return false;
  }
}

Sync.onChange = () => { if (last) render(); };

// 장 마감 뒤 서버가 자동으로 조회해 둔 결과: 화면의 결과보다 새것이면 바로 볼 수 있게 안내
const dailyEl = document.getElementById('daily');
let daily = null;
async function checkDaily() {
  const none = document.getElementById('todayEmpty');
  none.hidden = true;
  if (features.sync) try { daily = await api('/api/daily', { timeout: 20000 }); } catch (_) { /* 아래에서 안내 */ }
  none.hidden = !!(daily && daily.day);
  document.querySelectorAll('#goModes [data-go]').forEach((b) => {
    const r = daily && daily[b.dataset.go];
    b.querySelector('.go-n').textContent = r && !r.error ? `${r.items.length}종목` : '';
  });
  const bad = runProblem(daily && daily.run), badEl = document.getElementById('runBad');
  badEl.hidden = !bad;
  badEl.textContent = bad;
  if (last || busy || condBox.contains(document.activeElement) || !showDaily()) renderDaily();      // 아직 조회한 것이 없으면 장 마감 결과를 바로 보여 줌
  checkTop3();
}
// 코스피·코스닥 흐름 한 줄
async function drawMarket() {
  const el = document.getElementById('market');
  let m;
  try { m = await Market.get(); } catch (_) { el.hidden = true; return; }
  const down = m.items.filter((x) => x.state === 'down').map((x) => x.name);
  el.hidden = false;
  el.innerHTML = `<div class="mk-row">${m.items.map((x) => `<span class="mk"><b>${esc(x.name)}</b><span class="bstat ${DIR_TXT[x.state][0]}">${DIR_TXT[x.state][1]}</span>` +
    `<span class="mk-n">${pctTag(x.pct)}</span></span>`).join('')}${helpMark('market')}</div>` +
    (down.length ? `<p>${down.join('·')} 지수가 내리는 흐름이에요. 사더라도 적게, 손절가는 꼭 지키세요.</p>` : '');
}
// 오늘의 3종목: 자동 조회가 골라 둔 것. 아직 없으면 (기능이 생기기 전 결과) 서버에 골라 달라고 함
const top3El = document.getElementById('top3');
let top3 = null;
async function checkTop3() {
  if (!daily || !daily.day) return;
  top3 = daily.top3;
  if (!top3 || top3.error) {
    top3El.hidden = false;
    top3El.innerHTML = '<p class="check-msg"><span class="spin"></span> 오늘의 3종목을 고르는 중…</p>';
    try { top3 = (await api('/api/top3', { method: 'POST', timeout: 200000 })).top3; } catch (e) {
      top3El.innerHTML = `<h2>오늘의 3종목</h2><p class="check-msg err">${esc(e.message)}</p>`;
      return;
    }
  }
  renderTop3();
}
function renderTop3() {
  if (!top3) return;
  const l = top3.items;
  top3El.hidden = false;
  top3El.innerHTML = `<details${localStorage.getItem('pb.top3Fold') ? '' : ' open'}><summary><h2>오늘의 3종목 ${helpMark('top3')}<small class="muted">${fmt.md(daily.day)} 장 마감 기준</small></h2></summary>
    <p class="t3-warn">아직 시험 중인 기준이에요. <a href="my.html#record">성적 보기</a></p>` +
    (l.length ? `<ol>${l.map((x, i) => `<li><button type="button" class="t3-main" data-t3="${i}"><span class="t3-h"><b>${x.rank}. ${esc(x.name || x.code)}</b><span>${fmt.won(x.close)}원</span></span>
      <span class="t3-b">${buyBadge(x.buy)}</span>
      <span class="t3-why"><i class="ok">✓</i>${esc(x.why)}</span>${x.caution ? `<span class="t3-why"><i class="no">!</i>${esc(x.caution)}</span>` : ''}</button>
      ${detail ? `<div class="t3-acts"><button type="button" class="ghost small" data-t3-size="${i}">몇 주 살까</button><button type="button" class="ghost small" data-analyze="${esc(x.code)}" data-name="${esc(x.name || '')}">분석</button></div>` : ''}</li>`).join('')}</ol>`
      : '<p class="check-msg">매수가에 가까운 종목이 없어서 고르지 않았어요. 쉬는 것도 방법이에요.</p>') +
    (l.length && l.length < 3 ? `<p class="hint">조건에 맞는 종목이 ${l.length}개뿐이에요.</p>` : '') + '</details>';
  top3El.firstChild.addEventListener('toggle', (e) => { if (e.target.open) localStorage.removeItem('pb.top3Fold'); else localStorage.setItem('pb.top3Fold', '1'); });
}
top3El.addEventListener('click', (e) => {
  const s = e.target.closest('[data-t3-size]'), c = e.target.closest('[data-t3]');
  if (s) { const x = top3.items[+s.dataset.t3Size]; Size.open({ ...x, tags: [x.mode === 'ma5' ? '5일선 지지' : '눌림목', '오늘의 3종목'] }); }
  else if (c) { const x = top3.items[+c.dataset.t3]; openChart(x, x.mode, true); }
});
// 마지막 자동 조회가 실패했거나 알림을 못 보냈으면 그 내용
function runProblem(run) {
  if (!run) return '';
  if (run.error) return `자동 조회 실패 (${run.at}): ${run.error}`;
  const failed = (run.notify && run.notify.failed) || [];
  return failed.length ? `장 마감 알림을 못 보냈어요 (${run.at}): ${failed.join(', ')}` : '';
}
function renderDaily() {
  const r = daily && daily[mode];
  const newer = r && !r.error && (!last || last.day < r.day || (last.day === r.day && last.provisional));
  dailyEl.hidden = !newer;
  if (newer) {
    dailyEl.innerHTML = `<span><b>${fmt.md(r.day)} 장 마감 결과</b>가 있어요 · ${r.items.length}종목 <span class="muted">(기본 조건)</span></span>` +
      '<button type="button" class="primary small">보기</button>';
  }
}
function showDaily() {
  const r = daily && daily[mode];
  if (!r || r.error) return false;
  last = lastBy[mode] = { ...daily[mode], auto: true };
  Hist.save(last);
  filterEl.value = '';
  activeChip = 'all';
  if (last.items.length && window.innerWidth < 700) condBox.open = false;
  render();
  return true;
}
dailyEl.addEventListener('click', (e) => { if (e.target.closest('button') && !busy) showDaily(); });

// ★ 찜 종목 매수가 알림: 앱을 열 때·10분마다 찜 종목 시세를 받아 매수 구간 진입·1차 임박·손절선 이탈을 위에 보여 줌.
// 상태가 새로 바뀐 종목은 강조하고, 브라우저 알림을 켜 두면 알림도 띄움.
const alertsEl = document.getElementById('alerts');
const ALERT_TXT = { zone: ['zone', '매수 구간'], near: ['wait', '1차 임박'], deep: ['deep', '3차 아래'], broken: ['broken', '손절선 이탈'] };
let alertBusy = false;
let alertRows = [];
function alertKind(b) {
  if (!b) return null;
  if (b.state === 'zone' || b.state === 'deep' || b.state === 'broken') return b.state;
  if (b.state === 'wait' && b.gap_b1 != null && b.gap_b1 <= 2) return 'near';
  return null;
}
async function checkAlerts() {
  if (alertBusy || !Settings.ready) return;
  const codes = [...Stars.all()].slice(-30);
  if (!codes.length) { alertsEl.hidden = true; return; }
  alertBusy = true;
  const meta = Stars.meta();
  const p = (lastBy.pb ? lastBy.pb.params : loadDefaults('pb')) || {};
  const prev = JSON.parse(localStorage.getItem('pb.alertState') || '{}');
  const rows = [];
  let i = 0;
  async function worker() {
    while (i < codes.length) {
      const code = codes[i++];
      const m = meta[code] || {};
      const q = new URLSearchParams({ count: 60 });
      if (m.name) q.set('name', m.name);
      if (m.mode === 'ma5') q.set('mode', 'ma5');
      else {
        if (m.surge_day) q.set('surge_day', m.surge_day);
        for (const k of ['surge_pct', 'days', 'drop_min', 'drop_max']) if (p[k] != null) q.set(k, p[k]);
      }
      try {
        const d = await api(`/api/chart/${encodeURIComponent(code)}?${q}`, { timeout: 30000 });
        const z = d.pullback || d.support;
        const b = z && z.buy;
        rows.push({ code, name: d.name || m.name || code, mode: m.mode || 'pb', surge_day: d.pullback ? d.pullback.surge_day : '', close: z ? z.close : null, b, kind: alertKind(b) });
      } catch (_) { /* 이 종목은 건너뜀 */ }
    }
  }
  try {
    await Promise.all([worker(), worker(), worker(), worker()]);
  } finally { alertBusy = false; }
  const order = { zone: 0, near: 1, deep: 2, broken: 3 };
  alertRows = rows.filter((r) => r.kind).sort((a, b) => order[a.kind] - order[b.kind]);
  const now = {};
  const fresh = [];
  for (const r of rows) {
    now[r.code] = r.kind || '';
    if (r.kind && prev[r.code] !== r.kind && (r.kind === 'zone' || r.kind === 'near' || r.kind === 'broken')) { r.fresh = true; fresh.push(r); }
  }
  localStorage.setItem('pb.alertState', JSON.stringify(now));
  renderAlerts(rows.length);
  if (fresh.length) notifyAlerts(fresh);
}
function renderAlerts(total) {
  const canAsk = !IN_APP && 'Notification' in window && Notification.permission === 'default';
  alertsEl.hidden = false;
  alertsEl.innerHTML = `<div class="alerts-head">★ 찜 알림 <span class="muted" style="font-weight:400">${total}종목${alertRows.length ? '' : ' · 매수가에 온 종목 없음'} · ${new Date().toTimeString().slice(0, 5)}</span>
      <span class="sp"></span>
      ${canAsk ? '<button type="button" class="ghost small" data-al="perm">🔔 알림 켜기</button>' : ''}
      <button type="button" class="ghost small" data-al="again" title="다시 확인">↻</button></div>` +
    (alertRows.length ? '<ul>' + alertRows.map((r, k) => {
      const [cls, label] = ALERT_TXT[r.kind];
      return `<li class="${r.fresh ? 'fresh' : ''}" data-al-i="${k}"><span class="bstat ${cls}">${label}</span>` +
        `<span class="nm">${esc(r.name)}</span>${r.fresh ? '<span class="new-badge">새 알림</span>' : ''}` +
        `<span class="px">현재 ${fmt.won(r.close)} · 1차 ${fmt.won(r.b.buy1)}</span></li>`;
    }).join('') + '</ul>' : '');
}
function notifyAlerts(list) {
  const body = list.map((r) => `${r.name}: ${ALERT_TXT[r.kind][1]} (현재 ${fmt.won(r.close)})`).join('\n');
  toast(`★ ${list[0].name} ${ALERT_TXT[list[0].kind][1]}${list.length > 1 ? ` 외 ${list.length - 1}` : ''}`, 3000);
  try {
    if (!IN_APP && 'Notification' in window && Notification.permission === 'granted' && document.visibilityState !== 'visible') {
      new Notification('눌림목 검색기 · 찜 알림', { body, icon: 'icon.svg', tag: 'pb-alert' });
    }
  } catch (_) { /* 알림 못 띄움 */ }
}
alertsEl.addEventListener('click', async (e) => {
  const b = e.target.closest('button[data-al]');
  if (b) {
    if (b.dataset.al === 'again') checkAlerts();
    else if (b.dataset.al === 'perm') { await Notification.requestPermission(); renderAlerts(Stars.all().size); }
    return;
  }
  const li = e.target.closest('li[data-al-i]');
  const r = li && alertRows[+li.dataset.alI];
  if (r) openChart({ code: r.code, name: r.name, surge_day: r.surge_day }, r.mode);
});
// 화면을 켜 둔 동안 10분마다 다시 확인 (평일 장중 09:00~15:40 KST)
setInterval(() => {
  const k = new Date(Date.now() + 9 * 3600e3);
  const hm = k.getUTCHours() * 100 + k.getUTCMinutes();
  if (document.visibilityState === 'visible' && k.getUTCDay() % 6 !== 0 && hm >= 900 && hm <= 1540) checkAlerts();
}, 10 * 60 * 1000);

function setBusy(on) {
  document.getElementById('btnSearch').disabled = on;
  document.getElementById('btnCancel').hidden = !on;
}

async function search(ev) {
  ev && ev.preventDefault();
  if (busy) return;
  if (!Settings.ready) { openSettings(); return; }
  saveForm();
  const q = new URLSearchParams(readForm());
  busy = new AbortController();
  setBusy(true);
  const t0 = Date.now();
  const tick = () => {
    const s = Math.round((Date.now() - t0) / 1000);
    showStatus(`<span class="spin"></span> KRX 시세를 받아 계산하는 중… <b>${s}초</b>` +
      ` <span class="muted">(서버가 쉬고 있었으면 처음엔 오래 걸리고, 다음부터는 빠름)</span>`);
  };
  tick();
  const timer = setInterval(tick, 1000);
  try {
    last = lastBy[mode] = await api(M.path + '?' + q, { timeout: 180000, signal: busy.signal });
    Hist.save(last);
    ResultList.set(last.items, last.params);
    filterEl.value = '';
    activeChip = 'all';
    localStorage.setItem('pb.chip', 'all');
    if (last.items.length && window.innerWidth < 700) condBox.open = false;
    render();
    if (window.innerWidth < 700 && view === 'find') window.scrollTo({ top: 0, behavior: 'smooth' });
  } catch (e) {
    showStatus(esc(e.message) + (e.cancelled ? '' : ' <button type="button" class="ghost small" id="btnRetry">다시 조회</button>'), e.cancelled ? 'warn' : 'err');
    const rb = document.getElementById('btnRetry');
    if (rb) rb.onclick = () => search();
  } finally {
    clearInterval(timer);
    busy = null;
    setBusy(false);
  }
}

function buyRank(x) {
  const b = x.buy;
  if (!b) return 9999;
  if (b.state === 'zone') return -100;
  if (b.state === 'wait') return b.gap_b1 ?? 50;
  if (b.state === 'deep') return 500 + Math.abs(b.gap_b1 ?? 0);
  return 900;
}

const SORTS = {
  rank: (a, b) => (a.rank ?? 9999) - (b.rank ?? 9999) || (b.score ?? -1) - (a.score ?? -1),
  recent: (a, b) => (b.surge_day > a.surge_day ? 1 : b.surge_day < a.surge_day ? -1 : b.pct - a.pct),
  buy_near: (a, b) => buyRank(a) - buyRank(b) || (a.rank ?? 9999) - (b.rank ?? 9999),
  pct: (a, b) => b.pct - a.pct,
  drop: (a, b) => b.drop - a.drop,
  drop_asc: (a, b) => a.drop - b.drop,
  vol: (a, b) => (b.vol_mult ?? -1) - (a.vol_mult ?? -1),
  obv: (a, b) => (b.obv_keep ?? -1) - (a.obv_keep ?? -1),
  hold: (a, b) => b.hold - a.hold || a.rank - b.rank,
  hold_asc: (a, b) => a.hold - b.hold || a.rank - b.rank,
  value: (a, b) => b.value - a.value,
};

function rankBadge(x) {
  if (!x.rank) return '';
  const cls = x.rank === 1 ? 'r1' : x.rank === 2 ? 'r2' : x.rank === 3 ? 'r3' : 'rn';
  const label = x.rank <= 3 ? `${x.rank}순위` : `${x.rank}위`;
  const sp = x.score_parts;
  const parts = sp && sp.hold != null ? `5일선 거리 ${sp.buy}/30 · 지지 ${sp.hold}/30 · OBV ${sp.obv}/20 · 거래량·20일선 ${sp.vol}/20`
    : sp ? `매수 ${x.score_parts.buy}/30 · 거래량 ${x.score_parts.vol}/25 · OBV ${x.score_parts.obv}/25 · 기타 ${x.score_parts.etc}/20` : '';
  const sc = x.score != null ? ` <small>${x.score}점</small>` : '';
  return `<span class="rk ${cls}" title="${esc(parts)}">${x.rank === 1 ? '★ ' : ''}${label}${sc}</span>`;
}

function buyBadge(b) {
  if (!b) return '';
  if (b.state === 'zone') return `<span class="bstat zone">매수 구간 · 1차 ${fmt.won(b.buy1)}</span>`;
  if (b.state === 'wait') return `<span class="bstat wait">기다리기 · ${b.gap_b1 != null ? `${b.gap_b1}% 더 내려오면 ` : ''}1차 ${fmt.won(b.buy1)}</span>`;
  if (b.state === 'deep') return `<span class="bstat deep">주의 · 3차 아래 · 손절 ${fmt.won(b.stop)}</span>`;
  return `<span class="bstat broken">근거 깨짐 · 손절 ${fmt.won(b.stop)}</span>`;
}

// 날짜별 조회 결과 종목 (최근 10일). 바로 전 조회일 목록에 없던 종목 = 새로 나온 종목
const Hist = {
  all() { try { return JSON.parse(localStorage.getItem('pb.hist' + M.key) || '{}') || {}; } catch (_) { return {}; } },
  save(r) {
    if (!r || !r.day) return;
    const h = this.all();
    h[r.day] = r.items.map((x) => x.code);
    const keep = Object.keys(h).sort().slice(-10);
    localStorage.setItem('pb.hist' + M.key, JSON.stringify(Object.fromEntries(keep.map((d) => [d, h[d]]))));
  },
  // { prevDay, codes:Set } 또는 null (비교할 이전 날짜가 없으면)
  newOf(r) {
    const h = this.all();
    const prev = Object.keys(h).filter((d) => d < r.day).sort().pop();
    if (!prev) return null;
    const old = new Set(h[prev]);
    return { prevDay: prev, codes: new Set(r.items.map((x) => x.code).filter((c) => !old.has(c))) };
  },
};

function ma5Tags(x) {
  return [
    hasReason(x, /지지$/) ? '' : `<span class="tag zone">${x.hold}일째 지지</span>`,
    hasReason(x, /터치/) ? '' : `<span class="tag">터치 ${x.touch}번</span>`,
    `<span class="tag surge">지지 기간 ${fmt.pct(x.gain)}</span>`,
    `<span class="tag">거래대금 ${fmt.won(x.value)}억</span>`,
    x.vol_ratio != null && !hasReason(x, /거래량/) ? `<span class="tag">거래량 ${x.vol_ratio}%</span>` : '',
    hasReason(x, /OBV/) ? '' : `<span class="tag obv">OBV ${x.obv_up ? '신호선 위' : '신호선 아래'}</span>`,
  ].join('');
}

// 간단히 보기(기본): 카드의 숫자 표시·시장 구분·목록 복사 버튼을 감추고, 추천 이유를 쉬운 말로
let detail = localStorage.getItem('pb.detail') === '1';
const btnDetail = document.getElementById('btnDetail');
function applyDetail() {
  btnDetail.textContent = detail ? '간단히' : '자세히';
  btnDetail.setAttribute('aria-pressed', detail);
  tools.classList.toggle('easy', !detail);
}
applyDetail();
btnDetail.onclick = () => {
  detail = !detail;
  localStorage.setItem('pb.detail', detail ? '1' : '0');
  if (!detail) filterEl.value = '';      // 휴대폰에서는 찾기 칸이 [자세히] 에만 있음
  applyDetail();
  render();
  renderTop3();
};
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
function reasonText(t) {
  const m = !detail && EASY_REASONS.find(([re]) => re.test(t));
  return m ? t.replace(m[0], m[1]) : t;
}

function hasReason(x, re) { return (x.reasons || []).some((t) => re.test(t)); }

function renderChips(items, seen, stars, fresh) {
  const defs = [
    ['all', '전체', () => true],
    ['buy', '매수구간', (x) => x.buy && (x.buy.state === 'zone' || (x.buy.state === 'wait' && x.buy.gap_b1 <= 3))],
    ...(fresh ? [['new', '🆕 새로', (x) => fresh.codes.has(x.code)]] : []),
    ['star', '★ 찜', (x) => stars.has(x.code)],
    ['unseen', '안 봄', (x) => !seen.has(x.code)],
    ...(detail ? [['KOSPI', 'KOSPI', (x) => x.market === 'KOSPI'], ['KOSDAQ', 'KOSDAQ', (x) => x.market === 'KOSDAQ']] : []),
  ];
  if (!defs.some(([k]) => k === activeChip)) activeChip = 'all';
  chipsEl.hidden = !items.length;
  chipsEl.innerHTML = defs.map(([k, label, fn]) => {
    const n = items.filter(fn).length;
    if (!detail && !n && k !== activeChip) return '';
    return `<button type="button" class="chip${activeChip === k ? ' on' : ''}" data-chip="${k}">${label} <b>${n}</b></button>`;
  }).join('');
  return Object.fromEntries(defs.map(([k, , fn]) => [k, fn]));
}

function render() {
  const r = last;
  if (!r) return;
  const notes = r.filter_notes && r.filter_notes.length ? ` · 제외: ${esc(r.filter_notes.join(', '))}` : '';
  const how = r.auto ? '장 마감 자동 조회 · 기본 조건' : !detail ? '' : r.cached ? '방금 조회 결과' : r.seconds + '초';
  const fr = Hist.newOf(r);
  const newTxt = fr ? ` · <span title="${esc(fr.prevDay)} 조회와 비교">새로 <b>${fr.codes.size}</b></span>` : '';
  showStatus(`<b>${fmt.md(r.day)}</b> 기준 <b>${r.items.length}</b>종목${newTxt}${detail ? notes : ''}` +
    (how ? ` <span class="muted">(${how})</span>` : '') +
    ` <span class="status-acts">${detail ? '<button type="button" class="ghost small" data-act="cond">조건 바꾸기</button>' : ''}` +
    `<button type="button" class="ghost small" data-act="again">↻ 다시 조회</button></span>` +
    (r.provisional ? `<div class="provisional"><b>장중 잠정</b> 오늘 거래량이 아직 다 쌓이지 않아, 장이 끝나면 빠지는 종목이 있을 수 있어요.` +
      ` <button type="button" class="ghost small" data-act="prev">직전 거래일 마감으로 보기</button></div>` : ''));
  renderDaily();
  tools.hidden = !r.items.length;
  if (!r.items.length) {
    chipsEl.hidden = true;
    shown = [];
    results.innerHTML = '<p class="empty">조건에 맞는 종목이 없어요. <button type="button" class="primary small" id="btnWide">넓게 보기로 다시 조회</button></p>';
    document.getElementById('btnWide').onclick = () => { fillForm(M.presets.wide); search(); };
    return;
  }
  const seen = Seen.all();
  const stars = Stars.all();
  const memos = Memos.all();
  const fresh = Hist.newOf(r);
  const chipFns = renderChips(r.items, seen, stars, fresh);
  const chipFn = chipFns[activeChip] || chipFns.all;

  const rawF = filterEl.value.trim();
  const btnClear = document.getElementById('btnFilterClear');
  if (btnClear) btnClear.hidden = !filterEl.value;
  const f = rawF.toLowerCase();
  shown = r.items.filter((x) => chipFn(x) && (!f || (x.name || '').toLowerCase().includes(f) ||
    x.code.includes(f) || (memos[x.code] || '').toLowerCase().includes(f)));
  shown.sort(SORTS[sortEl.value] || SORTS.rank);
  ResultList.set(shown, r.params);

  const anySeen = r.items.some((x) => seen.has(x.code));
  document.getElementById('btnClearSeen').hidden = !anySeen;

  const fixBtn = document.getElementById('btnFixAll');
  fixBtn.hidden = !features.fixed || !shown.length;
  const starredShown = shown.filter((x) => stars.has(x.code));
  if (starredShown.length && activeChip !== 'star') {
    fixBtn.textContent = `★ 찜 ${starredShown.length}개 등록`;
    fixBtn.onclick = () => addFixed(starredShown);
  } else {
    fixBtn.textContent = `표시 ${shown.length}개 관심종목`;
    fixBtn.onclick = () => addFixed(shown);
  }

  if (!shown.length) {
    results.innerHTML = '<p class="empty">찾는 종목이 없습니다.' +
      (rawF ? ` <button type="button" class="primary small" id="btnDirect">'${esc(rawF)}' 직접 확인하기</button>` : '') + '</p>';
    const dc = document.getElementById('btnDirect');
    if (dc) dc.onclick = () => { checkEl.q.value = rawF; checkStock(rawF); showView('check'); window.scrollTo(0, 0); };
    return;
  }

  const isMa5 = mode === 'ma5';
  const heroTop = sortEl.value === 'rank' && shown[0] && shown[0].rank === 1;
  results.innerHTML = '<div class="cards">' + shown.map((x, i) => {
    const isStar = stars.has(x.code);
    const memo = memos[x.code] || '';
    const isFirst = heroTop && i === 0;
    const reasons = x.reasons && x.reasons.length ? `<div class="reasons">${x.reasons.map((t) => `<span>✓ ${esc(reasonText(t))}</span>`).join('')}</div>` : '';
    const top = `<div class="top">
        <span class="top-l">
          ${rankBadge(x)}
          <span class="name">${esc(x.name || x.code)}</span>
          ${fresh && fresh.codes.has(x.code) ? `<span class="new-badge" title="${esc(fresh.prevDay)} 조회 결과에 없던 종목">NEW</span>` : ''}
        </span>
        <span class="top-r">
          ${detail ? `<span class="code">${esc(x.code)} · ${esc(x.market)}</span>` : ''}
          <button type="button" class="star${isStar ? ' on' : ''}" data-star="${esc(x.code)}" aria-label="찜" title="찜">${isStar ? '★' : '☆'}</button>
        </span>
      </div>`;
    const memoRow = memo ? `<div class="card-memo">📝 ${esc(memo)}</div>` : '';
    const attrs = `class="card${detail ? '' : ' easy'}${seen.has(x.code) ? ' seen' : ''}${isStar ? ' starred' : ''}${isFirst ? ' top1' : ''}" data-i="${i}" tabindex="0" role="button"`;
    // 간단히: 순위·이름·가격·매수 위치·이유 한 줄만. 나머지는 눌러서 차트에서
    if (!detail) {
      const why = (x.reasons || []).filter((t) => !/^매수 구간/.test(t)).map((t) => esc(reasonText(t))).join(' · ');
      return `<article ${attrs}>${top}<div class="easy-row"><span class="close">${fmt.won(x.close)}</span>${buyBadge(x.buy)}</div>` +
        `${why ? `<div class="easy-why">${why}</div>` : ''}${memoRow}</article>`;
    }
    return `
    <article ${attrs}>
      ${top}
      <div class="price">
        <span class="close">${fmt.won(x.close)}</span>
        ${isMa5 ? `<span class="drop">오늘 ${fmt.pct(x.pct)} · 5일선 ${fmt.won(x.ma5)} 대비 <b class="ma5">${fmt.pct(x.gap)}</b></span>`
    : `<span class="drop">고가 ${fmt.won(x.high)} 대비 <b>-${x.drop}%</b></span>`}
      </div>
      ${x.buy ? `<div class="buy-row">${buyBadge(x.buy)}<span class="buy-r">${x.buy.rr ? `<span class="rr" title="손익비 1:${x.buy.rr}">지금 사면 목표 +${x.buy.reward_pct}% · 손절 -${x.buy.risk_pct}% · 손익비 1:${x.buy.rr}</span>` : ''}<button type="button" class="split-copy" data-split="${i}" title="종목명·코드·현재가·3분할 매수가 복사 후 공유">📤 매수가 복사</button></span></div>` : ''}
      ${reasons}
      <div class="card-acts"><button type="button" class="ghost small ana-btn" data-analyze="${esc(x.code)}" data-name="${esc(x.name || '')}">분석 <span class="muted">테마·뉴스·재무</span></button>
        ${x.buy && x.buy.state !== 'broken' ? `<button type="button" class="ghost small" data-size="${i}">몇 주 살까</button>` : ''}</div>
      <div class="meta">${isMa5 ? ma5Tags(x) : `
        <span class="tag surge">급등 ${fmt.md(x.surge_day)} ${fmt.pct(x.pct)}</span>
        <span class="tag">${x.after}일 경과</span>
        ${x.vol_mult != null && !hasReason(x, /거래량.*배/) ? `<span class="tag">거래량 ${x.vol_mult}배</span>` : ''}
        ${x.vol_dry != null && !hasReason(x, /건조/) ? `<span class="tag">조정 ${x.vol_dry}%</span>` : ''}
        ${x.obv_keep != null && !hasReason(x, /OBV.*유지/) ? `<span class="tag obv">OBV ${x.obv_keep}%</span>` : ''}`}
      </div>
      ${memoRow}
    </article>`;
  }).join('') + '</div>';
}

statusEl.addEventListener('click', (e) => {
  const b = e.target.closest('button[data-act]');
  if (!b) return;
  if (b.dataset.act === 'again') search();
  else if (b.dataset.act === 'prev') { form.elements.day.value = prevWeekdayKST(todayKST()); updateCondSummary(); search(); }
  else if (b.dataset.act === 'cond') {
    condBox.open = true;
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }
});

chipsEl.addEventListener('click', (e) => {
  const b = e.target.closest('button[data-chip]');
  if (!b) return;
  activeChip = b.dataset.chip;
  localStorage.setItem('pb.chip', activeChip);
  render();
});

filterEl.addEventListener('input', render);
document.getElementById('btnFilterClear').onclick = () => {
  filterEl.value = '';
  render();
  filterEl.focus();
};
filterEl.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') {
    if (filterEl.value) { filterEl.value = ''; render(); }
    else filterEl.blur();
  }
});
document.addEventListener('keydown', (e) => {
  if (e.key !== '/' || e.ctrlKey || e.metaKey || e.altKey) return;
  if (document.querySelector('dialog[open]')) return;
  const tag = (e.target && e.target.tagName) || '';
  if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
  if (tools.hidden || view !== 'find' || !filterEl.offsetParent) return;
  e.preventDefault();
  filterEl.focus();
  filterEl.select();
});
const btnTop = document.getElementById('btnTop');
window.addEventListener('scroll', () => { btnTop.hidden = window.scrollY < 320; }, { passive: true });
btnTop.onclick = () => window.scrollTo({ top: 0, behavior: 'smooth' });
sortEl.addEventListener('change', () => { localStorage.setItem('pb.sort2' + M.key, sortEl.value); render(); });

document.getElementById('btnCopy').onclick = async () => {
  if (!shown.length) return;
  const text = shown.map((x) => `${x.code}:${x.name || ''}`).join(' ');
  const ok = await copyText(text);
  toast(ok ? `${shown.length}종목 복사 완료 (코드:종목명)` : '복사에 실패했습니다');
};

document.getElementById('btnClearSeen').onclick = () => {
  Seen.clear();
  render();
  toast('본 종목 표시를 초기화했습니다');
};

async function addFixed(items) {
  if (!items.length) return;
  if (!confirm(`${items.length}종목을 관심종목(매일 알림 판정)에 등록할까요?`)) return;
  try {
    const r = await api('/api/fixed', { method: 'POST', body: JSON.stringify({ items: items.map((x) => ({ code: x.code, name: x.name })) }) });
    toast(`관심종목 새로 ${r.added}개 등록 (기존 ${r.existing}개)`);
  } catch (e) { showStatus(esc(e.message), 'err'); }
}

function openChart(x, m = mode, top3 = false) {
  const p = (lastBy.pb && lastBy.pb.params) || {};
  Seen.add(x.code);
  const q = new URLSearchParams({ code: x.code, name: x.name || '', surge_day: x.surge_day || '',
    surge_pct: p.surge_pct ?? '', days: p.days ?? '', drop_min: p.drop_min ?? '', drop_max: p.drop_max ?? '' });
  if (m === 'ma5') q.set('mode', 'ma5');
  if (top3) q.set('top3', x.code);      // 일지에 적을 때 산 이유로 '오늘의 3종목' 이 골라지게
  const url = 'chart.html?' + q;
  const wide = window.matchMedia('(min-width: 900px) and (pointer: fine)').matches;
  if (!IN_APP && wide) {
    const w = window.open(url, 'pb_chart', 'width=1100,height=780,menubar=no,toolbar=no');
    if (w) { w.focus(); render(); return; }
  }
  location.href = url;
}

results.addEventListener('click', (e) => {
  const cb = e.target.closest('button[data-split]');
  if (cb) {
    e.stopPropagation();
    const x = shown[+cb.dataset.split];
    if (x) copySplit(x.name, x.code, x.close, x.buy);
    return;
  }
  const zb = e.target.closest('button[data-size]');
  if (zb) { Size.open({ ...shown[+zb.dataset.size], mode }); return; }
  const sb = e.target.closest('button[data-star]');
  if (sb) {
    e.stopPropagation();
    const it = shown.find((x) => x.code === sb.dataset.star);
    const on = Stars.toggle(sb.dataset.star, it ? { name: it.name, surge_day: it.surge_day || '', mode } : null);
    if (on) checkAlerts();
    render();
    toast(on ? '★ 찜에 추가했습니다' : '찜에서 뺐습니다', 1400);
    return;
  }
  const card = e.target.closest('.card');
  if (card && shown[+card.dataset.i]) openChart(shown[+card.dataset.i]);
});
results.addEventListener('keydown', (e) => {
  if (e.target.closest('button')) return;
  const card = e.target.closest('.card');
  if (card && e.key === 'Enter' && shown[+card.dataset.i]) openChart(shown[+card.dataset.i]);
});

// 차트 창에서 본 종목·찜·메모 바뀐 것 바로 반영 (PC 별도 창)
window.addEventListener('storage', (e) => {
  if ((e.key === 'pb.seen' || e.key === 'pb.stars' || e.key === 'pb.memos') && last) render();
  if (e.key === 'pb.stars') renderCheck();
});

// 내 종목 확인: 종목명·코드를 직접 넣으면 눌림목·5일선 지지 조건을 하나씩 대 보고 결과를 보여 줌
const checkEl = { form: document.getElementById('checkForm'), q: document.getElementById('checkQ'), go: document.getElementById('btnCheck'),
  out: document.getElementById('checkOut'), recent: document.getElementById('checkRecent') };
let checked = null;      // 지금 보여 주는 결과
let checkSeq = 0;
const Recent = {
  all() { try { return JSON.parse(localStorage.getItem('pb.checks') || '[]'); } catch (_) { return []; } },
  add(code, name) { localStorage.setItem('pb.checks', JSON.stringify([{ code, name }, ...this.all().filter((x) => x.code !== code)].slice(0, 6))); },
};
function renderRecent() {
  const l = Recent.all();
  checkEl.recent.hidden = !l.length;
  checkEl.recent.innerHTML = '<span class="muted">최근</span>' + l.map((x) => `<button type="button" class="chip" data-check="${esc(x.code)}">${esc(x.name || x.code)}</button>`).join('');
}
// 두 검색기의 지금 조건 (보고 있지 않은 검색기는 마지막에 저장한 조건)
function condsOf(m) {
  const src = m === mode ? readForm() : JSON.parse(localStorage.getItem('pb.form' + MODES[m].key) || 'null') || {};
  return Object.fromEntries([...MODES[m].num, ...MODES[m].bool].filter((k) => src[k] != null && src[k] !== '').map((k) => [k, src[k]]));
}
async function checkStock(q) {
  q = q.trim();
  if (!q) { toast('종목명이나 6자리 코드를 입력하세요'); checkEl.q.focus(); return; }
  if (!Settings.ready) { openSettings(); return; }
  const my = ++checkSeq;
  checked = null;
  checkEl.go.disabled = true;
  checkEl.out.innerHTML = '<p class="check-msg"><span class="spin"></span> 확인하는 중…</p>';
  try {
    const r = await api('/api/check?' + new URLSearchParams({ ...condsOf('pb'), ...condsOf('ma5'), q }), { timeout: 60000 });
    if (my !== checkSeq) return;
    if (r.candidates) {
      checkEl.out.innerHTML = r.candidates.length
        ? `<p class="check-msg">어느 종목인가요?</p><div class="check-cand">${r.candidates.map((x) => `<button type="button" class="ghost" data-check="${esc(x.code)}">${esc(x.name)} <small class="muted">${esc(x.code)} ${esc(x.market)}</small></button>`).join('')}</div>`
        : `<p class="check-msg">'${esc(q)}' 종목을 찾지 못했어요. 이름을 줄여 보거나 6자리 코드를 넣어 보세요.</p>`;
      return;
    }
    checked = r;
    Recent.add(r.code, r.name);
    renderRecent();
    renderCheck();
  } catch (e) {
    if (my === checkSeq) checkEl.out.innerHTML = `<p class="check-msg err">${esc(e.message)}</p>`;
  } finally {
    if (my === checkSeq) checkEl.go.disabled = false;
  }
}
function checkBlock(k, title) {
  const v = checked[k], bad = v.conds.filter((c) => !c.ok);
  const row = (c) => `<li class="${c.ok ? 'ok' : 'no'}"><i>${c.ok ? '✓' : '✗'}</i><span><b>${esc(c.name)}</b> ${esc(c.now)} <small class="muted">기준 ${esc(c.need)}</small></span></li>`;
  const head = !v.match ? (k === 'pb' && !v.surge_day ? '아니에요 · 최근 급등한 날이 없어요' : `아니에요 · 조건 ${v.conds.length}개 중 ${bad.length}개가 안 맞아요`)
    : checked.excluded.length ? '조건은 맞지만 조회에서 빼는 종목이에요' : `맞아요 · 조건 ${v.conds.length}개를 모두 갖췄어요`;
  const cls = !v.match ? 'no' : checked.excluded.length ? 'warn' : 'yes';
  return `<div class="check-block ${cls}">
    <div class="check-head"><b>${title}</b><span>${head}</span></div>
    ${v.match && v.buy ? `<div class="check-buy">${buyBadge(v.buy)}</div>` : ''}
    ${bad.length ? `<ul class="check-list">${bad.map(row).join('')}</ul>` : ''}
    ${bad.length < v.conds.length ? `<details><summary>맞은 조건 ${v.conds.length - bad.length}개 보기</summary><ul class="check-list">${v.conds.filter((c) => c.ok).map(row).join('')}</ul></details>` : ''}
    <button type="button" class="ghost small" data-check-chart="${k}">${title} 차트 보기</button>
  </div>`;
}
function renderCheck() {
  const r = checked;
  if (!r) return;
  const on = Stars.has(r.code);
  const notes = [r.excluded.length ? `조회에서 빼는 이유: ${esc(r.excluded.join(', '))}` : '',
    r.unknown.length ? `${esc(r.unknown.join('·'))} 여부는 확인하지 못했어요.` : ''].filter(Boolean);
  checkEl.out.innerHTML = `<div class="check-top"><span class="name">${esc(r.name || r.code)}</span>
      <span class="muted">${esc(r.code)}${r.market ? ' · ' + esc(r.market) : ''}</span>
      <button type="button" class="star${on ? ' on' : ''}" data-check-star aria-label="찜" title="찜">${on ? '★' : '☆'}</button>
      <button type="button" class="icon" data-check-close aria-label="결과 닫기" title="닫기">✕</button></div>
    <p class="check-msg"><b>${fmt.won(r.close)}</b>원 ${r.pct != null ? `(${fmt.pct(r.pct)})` : ''} <span class="muted">${fmt.md(r.day)} 시세 · 지금 조회 조건 기준</span></p>
    ${r.provisional ? '<div class="provisional"><b>장중 잠정</b> 장이 끝나면 결과가 달라질 수 있어요.</div>' : ''}
    ${notes.map((t) => `<p class="hint">${t}</p>`).join('')}
    <button type="button" class="primary small ana-btn" data-analyze="${esc(r.code)}" data-name="${esc(r.name || '')}">분석 보기 · 테마·뉴스·재무</button>
    <div class="check-blocks">${checkBlock('pb', '눌림목')}${checkBlock('ma5', '5일선 지지')}</div>`;
}
checkEl.form.addEventListener('submit', (e) => { e.preventDefault(); checkEl.q.blur(); checkStock(checkEl.q.value); });
document.querySelector('.check').addEventListener('click', (e) => {
  const b = e.target.closest('button');
  if (!b) return;
  if (b.dataset.check) { checkEl.q.value = b.firstChild.textContent.trim(); checkStock(b.dataset.check); return; }
  if (!checked) return;
  const surge = checked.pb.surge_day || '';
  if (b.dataset.checkChart) openChart({ code: checked.code, name: checked.name, surge_day: b.dataset.checkChart === 'pb' ? surge : '' }, b.dataset.checkChart);
  else if ('checkClose' in b.dataset) { checked = null; checkEl.q.value = ''; checkEl.out.innerHTML = ''; }
  else if ('checkStar' in b.dataset) {
    const m = checked.ma5.match && !checked.pb.match ? 'ma5' : 'pb';
    const on = Stars.toggle(checked.code, { name: checked.name, surge_day: m === 'pb' ? surge : '', mode: m });
    renderCheck();
    if (last) render();
    if (on) checkAlerts();
    toast(on ? '★ 찜에 추가했습니다' : '찜에서 뺐습니다', 1400);
  }
});
// 차트를 보고 돌아왔을 때 결과가 그대로 있게
window.addEventListener('pagehide', () => { if (checked) sessionStorage.setItem('pb.checked', JSON.stringify(checked)); else sessionStorage.removeItem('pb.checked'); });
try {
  checked = JSON.parse(sessionStorage.getItem('pb.checked') || 'null');
  if (checked) { checkEl.q.value = checked.name || checked.code; renderCheck(); }
} catch (_) { checked = null; }
renderRecent();

function openSettings() {
  dlg.querySelector('[name=server]').value = Settings.server;
  dlg.querySelector('[name=token]').value = Settings.token;
  document.getElementById('testMsg').textContent = '';
  const ch = features.notify || [];
  document.getElementById('notifyInfo').textContent = ch.length
    ? `장 마감 결과와, 장중에 찜 종목이 매수 구간에 들어온 것을 ${ch.join('·')}(으)로 보냅니다.`
    : '알림을 받을 곳이 아직 없습니다. 서버 환경변수에 SLACK_BOT_TOKEN 과 SLACK_CHANNEL_ID 를 넣으면 슬랙으로 받습니다.';
  const run = daily && daily.run;
  document.getElementById('runInfo').textContent = !run ? '' : `마지막 자동 조회: ${run.at} · ` +
    (run.error ? `실패 (${run.error})` : run.skipped ? run.skipped : `눌림목 ${run.pb}종목, 5일선 지지 ${run.ma5}종목` +
      (runProblem(run) ? ' · 알림 못 보냄' : run.notify && run.notify.sent.length ? ` · ${run.notify.sent.join('·')} 전송` : ''));
  document.getElementById('btnNotify').hidden = !ch.length;
  if (!dlg.open) dlg.showModal();
}

document.getElementById('btnSettings').onclick = openSettings;
const btnTheme = document.getElementById('btnTheme');
const themeIcon = () => { btnTheme.textContent = Theme.get() === 'light' ? '🌙 어두운 화면으로' : '☀ 밝은 화면으로'; };
themeIcon();
btnTheme.onclick = () => { const t = Theme.toggle(); themeIcon(); toast(t === 'light' ? '밝은 화면' : '어두운 화면', 1000); };
// 설정 창 제목을 누르면 서버에서 토큰을 받아 바로 저장·연결 (혼자 쓰는 서버용 숨은 기능)
document.getElementById('settingsTitle').onclick = async () => {
  const msg = document.getElementById('testMsg');
  const server = (dlg.querySelector('[name=server]').value || Settings.server).trim().replace(/\/+$/, '');
  try {
    const res = await fetch(server + '/api/quick-token', { cache: 'no-store' });
    const t = res.ok ? (await res.json()).token : '';
    if (!t) throw new Error();
    Settings.server = server;
    Settings.token = t;
    dlg.close();
    toast('토큰을 넣었습니다');
    connect();
  } catch { msg.textContent = '✗ 토큰을 받지 못했습니다'; }
};
document.getElementById('btnTest').onclick = async () => {
  const msg = document.getElementById('testMsg');
  const old = [Settings.server, Settings.token];
  Settings.server = dlg.querySelector('[name=server]').value;
  Settings.token = dlg.querySelector('[name=token]').value;
  msg.textContent = '확인 중…';
  try { await api('/api/ping', { timeout: 20000 }); msg.textContent = '✓ 연결됐습니다'; }
  catch (e) { msg.textContent = '✗ ' + e.message; }
  finally { [Settings.server, Settings.token] = old; }
};
document.getElementById('btnNotify').onclick = async () => {
  const msg = document.getElementById('testMsg');
  msg.textContent = '알림 보내는 중…';
  try {
    const r = await api('/api/notify/test', { method: 'POST', timeout: 40000 });
    msg.textContent = r.failed.length ? `✗ ${r.failed.join(', ')}` : `✓ ${r.sent.join('·')}(으)로 보냈습니다`;
  } catch (e) { msg.textContent = '✗ ' + e.message; }
};
document.getElementById('btnClearCache').onclick = async () => {
  const msg = document.getElementById('testMsg');
  if (!Settings.ready) { msg.textContent = '먼저 토큰을 저장하세요'; return; }
  msg.textContent = '캐시 비우는 중…';
  try {
    const r = await api('/api/cache/clear', { method: 'POST', timeout: 15000 });
    msg.textContent = `✓ 캐시를 비웠습니다 (파일 ${r.removed}개 삭제)`;
    toast('서버 캐시를 비웠습니다');
  } catch (e) { msg.textContent = '✗ ' + e.message; }
};
dlg.addEventListener('close', () => {
  if (dlg.returnValue !== 'save') return;
  Settings.server = dlg.querySelector('[name=server]').value;
  Settings.token = dlg.querySelector('[name=token]').value;
  connect();
});
document.getElementById('btnReset').onclick = () => {
  if (defaults) fillForm(defaults);
  form.elements.day.value = '';
  localStorage.removeItem('pb.form' + M.key);
  updateCondSummary();
  toast('기본값으로 되돌렸습니다');
};
document.getElementById('btnCancel').onclick = () => busy && busy.abort();
form.addEventListener('submit', search);
form.addEventListener('invalid', () => { document.getElementById('condMore').open = true; }, true);      // 접어 둔 칸이 틀렸으면 펴서 보여 줌

window.addEventListener('pagehide', () => {
  for (const [m, r] of Object.entries(lastBy)) if (r) sessionStorage.setItem('pb.last' + MODES[m].key, JSON.stringify(r));
});
for (const m of Object.keys(MODES)) {
  try { lastBy[m] = JSON.parse(sessionStorage.getItem('pb.last' + MODES[m].key) || 'null'); } catch (_) { /* 깨진 자료 */ }
}
applyMode();
if (last) {
  try {
    if (last.items && last.items.length && window.innerWidth < 700) condBox.open = false;
    render();
  } catch (_) { last = lastBy[mode] = null; }
}
// 과거 성적 확인: 지금 조건으로 지난 날짜마다 조회했다면 나왔을 종목이 그 뒤 어떻게 됐는지 하루씩 받아 합침
const btEl = { box: document.getElementById('btBox'), out: document.getElementById('btOut'), go: document.getElementById('btGo'), stop: document.getElementById('btStop') };
let btCtl = null;
let btItems = [];
function btReset() { if (btCtl) btCtl.abort(); btEl.out.innerHTML = ''; }
// 끝난 거래일이 horizon 개 뒤에 있는 평일 n 개 (오래된 날부터. 휴일은 서버가 걸러 줌)
function btDays(n, horizon) {
  const out = [];
  let d = todayKST();
  for (let i = 0; i < n + horizon; i++) { d = prevWeekdayKST(d); if (i >= horizon) out.push(d); }
  return out.reverse();
}
function btStat(items) {
  const n = (...k) => items.filter((x) => k.includes(x.result)).length;
  const done = items.filter((x) => x.ret != null);
  // 시장과의 차이는 지수를 받은 종목끼리만 비교
  const both = done.filter((x) => x.mkt != null);
  const mean = (l, f) => (l.length ? l.reduce((s, x) => s + f(x), 0) / l.length : null);
  return { mkt: mean(both, (x) => x.mkt), diff: mean(both, (x) => x.ret - x.mkt), all: items.length, bought: done.length, target: n('target'), stop: n('stop'), end: n('end'),
    avg: done.length ? done.reduce((s, x) => s + x.ret, 0) / done.length : null };
}
const BT_TXT = { target: '목표 도달', stop: '손절', end: '기간 끝', missed: '사기 전 목표 도달', nofill: '매수가에 안 옴', broken: '손절선 아래라 안 삼', skip: '확인 불가' };
function btRender(note) {
  // 같은 급등(지지)으로 여러 날 나온 종목은 처음 나온 날만 셈
  const seen = new Set();
  const items = btItems.filter((x) => { const k = x.code + x.since; if (seen.has(k)) return false; seen.add(k); return true; });
  const byScore = [...items].sort((a, b) => b.score - a.score);
  const half = Math.ceil(byScore.length / 2);
  const rows = [['전체', items], ['1~3순위', items.filter((x) => x.rank <= 3)], ['점수 높은 절반', byScore.slice(0, half)], ['점수 낮은 절반', byScore.slice(half)]];
  const pct = (v) => (v == null ? '-' : `<b class="${v > 0 ? 'up' : v < 0 ? 'down' : ''}">${fmt.pct(v)}</b>`);
  btEl.out.innerHTML = `<p class="hint">${note}</p>` + (items.length ? `<div class="bt-scroll"><table class="bt">
    <tr><th></th><th>수익률</th><th>시장</th><th>차이</th><th>추천</th><th>매수</th><th>목표</th><th>손절</th><th>기간 끝</th></tr>
    ${rows.map(([t, l]) => { const s = btStat(l); return `<tr><th>${t}</th><td>${pct(s.avg)}</td><td>${pct(s.mkt)}</td><td>${pct(s.diff)}</td><td>${s.all}</td><td>${s.bought}</td><td>${s.target}</td><td>${s.stop}</td><td>${s.end}</td></tr>`; }).join('')}
  </table></div>
  <p class="hint">3분할 매수가에 닿은 만큼만 산 것으로 계산했어요. 같은 날 목표와 손절에 모두 닿으면 손절로 봐요. 수익률은 세금·수수료 약 0.23%를 뺀 평균이고, 시장은 같은 기간 코스피·코스닥 지수가 움직인 폭이에요. <b>차이</b>가 +면 시장보다 나았다는 뜻이고, 종목 수가 적으면 우연일 수 있어요.</p>
  <details><summary>종목별 결과 ${items.length}개</summary><ul class="bt-list">${[...items].reverse().map((x) =>
    `<li data-code="${esc(x.code)}" data-name="${esc(x.name)}" data-surge="${esc(x.surge_day)}"><span>${fmt.md(x.day)} <b>${esc(x.name || x.code)}</b> <span class="muted">${x.rank}위</span></span><span>${BT_TXT[x.result]}${x.ret != null ? ' ' + pct(x.ret) : ''}</span></li>`).join('')}</ul></details>` : '');
}
btEl.go.onclick = async () => {
  if (btCtl) return;
  if (busy) { toast('조회가 끝난 뒤 눌러 주세요'); return; }
  if (!Settings.ready) { openSettings(); return; }
  const horizon = +document.getElementById('btHold').value;
  const days = btDays(+document.getElementById('btSpan').value, horizon);
  const cond = readForm();
  delete cond.day;
  const m = mode;
  const ctl = btCtl = new AbortController();
  btItems = [];
  btEl.go.disabled = true;
  btEl.stop.hidden = false;
  let done = 0, traded = 0, err = '';
  try {
    for (const day of days) {
      btRender(`<span class="spin"></span> ${fmt.md(day)} 확인 중… ${done}/${days.length}일`);
      const r = await api('/api/backtest?' + new URLSearchParams({ ...cond, mode: m, day, horizon }), { timeout: 280000, signal: ctl.signal });
      done++;
      if (!r.holiday && !r.too_recent) { traded++; btItems.push(...r.items.map((x) => ({ ...x, day }))); }
    }
  } catch (e) { err = e.cancelled ? '중간에 멈췄어요. ' : esc(e.message) + ' '; }
  btCtl = null;
  btEl.go.disabled = false;
  btEl.stop.hidden = true;
  if (m !== mode) return;
  btRender(`${err}${fmt.md(days[0])}~${fmt.md(days[Math.max(done - 1, 0)])} 거래일 ${traded}일 확인${btItems.length ? '' : ' · 조건에 맞은 종목이 없어요'}`);
};
btEl.stop.onclick = () => btCtl && btCtl.abort();
btEl.out.addEventListener('click', (e) => {
  const li = e.target.closest('li[data-code]');
  if (li) openChart({ code: li.dataset.code, name: li.dataset.name, surge_day: li.dataset.surge });
});

// 아직 조회하지 않은 검색기의 안내
function showEmpty() {
  showStatus('');
  renderDaily();
  tools.hidden = chipsEl.hidden = true;
  shown = [];
  results.innerHTML = `<p class="empty">조건은 그대로 두고 <b>${M.button}</b>를 누르면 돼요.${mode === 'ma5' ? '<br>첫 조회는 눌림목보다 오래 걸려요.' : ''}</p>`;
}
if (!last) showEmpty();
window.addEventListener('pageshow', (e) => { if (e.persisted && last) render(); });
connect();
