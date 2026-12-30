// 종목 고르기: 검색기 두 가지(MODES: 눌림목 pb · 5일선 지지 ma5)의 조건 칸과 조회. 결과는 cards.js 가 보여 줌.
// 조건·결과·정렬을 검색기마다 따로 기억함.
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
    sorts: [['rank', '추천 순위순'], ['pct', '등락률 높은순'], ['pct_asc', '등락률 낮은순'], ['first_day', '최근 발견순'],
      ['first_day_asc', '오래된 발견순'], ['buy_near', '매수가 가까운순'], ['recent', '최근 급등순'],
      ['drop', '많이 눌린순'], ['drop_asc', '덜 눌린순'], ['vol', '거래량 배수순'], ['obv', 'OBV 유지율순']],
  },
  ma5: {
    key: '.ma5', path: '/api/ma5', button: '5일선 지지 조회', defaultsKey: 'defaults_ma5',
    num: ['hold', 'rise_days', 'gap_max', 'touch_min', 'max_day', 'vol_max', 'value_min'],
    bool: ['above_ma20', 'obv_sig'],
    presets: MA5_PRESETS, presetNames: [['default', '기본', '보통 기준'], ['tight', '엄격하게', '더 확실한 것만'], ['wide', '넓게 보기', '조건을 풀어 많이']],
    sorts: [['rank', '추천 순위순'], ['pct', '등락률 높은순'], ['pct_asc', '등락률 낮은순'], ['first_day', '최근 발견순'],
      ['first_day_asc', '오래된 발견순'], ['buy_near', '매수가 가까운순'], ['hold', '오래 지지한순'], ['hold_asc', '막 시작한순'],
      ['value', '거래대금 많은순']],
  },
};
let mode = localStorage.getItem('pb.mode') === 'ma5' ? 'ma5' : 'pb';
let M = MODES[mode];
const loadDefaults = (m) => JSON.parse(localStorage.getItem('pb.defaults' + MODES[m].key) || 'null');
let defaults = loadDefaults(mode);

function updatePresetState() {
  const q = readForm();
  const match = (p) => p && M.num.every((k) => Number(q[k]) === Number(p[k])) && M.bool.every((k) => !!q[k] === !!p[k]);
  document.querySelectorAll('.presets button[data-preset]').forEach((b) => {
    const k = b.dataset.preset;
    const p = k === 'default' ? defaults : M.presets[k];
    b.classList.toggle('on', !!match(p));
  });
}

// 위험 정도: 고른 정도보다 위험한 종목은 목록에서 감춤 (두 검색기에 같이 씀. 조회 조건과 성적 기록은 그대로)
let riskCap = localStorage.getItem('pb.riskCap') in RISKS ? localStorage.getItem('pb.riskCap') : 'high';
function setRisk(v) {
  riskCap = v;
  localStorage.setItem('pb.riskCap', v);
  drawRisk();
  updateCondSummary();
  if (last) render();
  renderTop3();
}
function drawRisk() {
  document.querySelectorAll('#riskPick button').forEach((b) => { b.classList.toggle('on', b.dataset.risk === riskCap); b.setAttribute('aria-pressed', b.dataset.risk === riskCap); });
}
document.getElementById('riskPick').addEventListener('click', (e) => { const b = e.target.closest('[data-risk]'); if (b) setRisk(b.dataset.risk); });
drawRisk();

// 지금 조건을 한 문장으로 (펼쳤을 때) · 고른 프리셋 이름만 (접었을 때)
function updateCondSummary() {
  const q = readForm();
  updatePresetState();
  const on = document.querySelector('.presets button.on');
  const name = on ? M.presetNames.find(([k]) => k === on.dataset.preset)[1] : defaults ? '직접 고친 조건' : '';
  condSummary.textContent = [q.day ? `${fmt.md(q.day)} 기준` : '', name, riskCap === 'high' ? '' : `위험 ${RISKS[riskCap]}${riskCap === 'mid' ? '까지' : '만'}`].filter(Boolean).join(' · ');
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
    termText(parts.join(' ')) + ' 종목을 찾아요.' + (extra ? ' 거래량 흐름도 함께 봐요.' : '');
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
  if (last) { render(); fillSignals(); } else if (!showDaily()) { condBox.open = true; showEmpty(); }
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
    fillSignals();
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
