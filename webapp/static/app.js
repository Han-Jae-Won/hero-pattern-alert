// 목록 화면: 조건 입력 → 눌림목 조회 → 종목 카드. 카드를 누르면 차트를 별도 창(휴대폰·앱은 전체 화면)으로.
const form = document.getElementById('form');
const statusEl = document.getElementById('status');
const results = document.getElementById('results');
const tools = document.getElementById('tools');
const filterEl = document.getElementById('filter');
const sortEl = document.getElementById('sort');
const dlg = document.getElementById('dlgSettings');
let defaults = JSON.parse(localStorage.getItem('pb.defaults') || 'null');   // 지난번 서버 기본값 (바로 화면 채우기)
let features = JSON.parse(localStorage.getItem('pb.features') || '{"fixed":true}');
let last = null;
let shown = [];          // 지금 화면에 보이는 (찾기·정렬 적용한) 종목
let busy = null;         // 조회 중이면 AbortController

const NUM = ['surge_pct', 'days', 'drop_min', 'drop_max', 'min_days_after', 'max_days_after', 'vol_mult', 'vol_dry', 'obv_keep'];
const BOOL = ['obv_slope', 'keep_base'];

function showStatus(msg, kind = '') {
  statusEl.hidden = !msg;
  statusEl.className = 'status ' + kind;
  statusEl.innerHTML = msg || '';
}

function fillForm(p) {
  for (const k of NUM) if (p[k] != null) form.elements[k].value = p[k];
  for (const k of BOOL) if (p[k] != null) form.elements[k].checked = !!p[k];
}

function readForm() {
  const q = {};
  if (form.elements.day.value) q.day = form.elements.day.value;
  for (const k of NUM) if (form.elements[k].value !== '') q[k] = form.elements[k].value;
  for (const k of BOOL) q[k] = form.elements[k].checked;
  return q;
}

function saveForm() { localStorage.setItem('pb.form', JSON.stringify(readForm())); }

function restoreForm() {
  if (defaults) fillForm(defaults);
  const saved = JSON.parse(localStorage.getItem('pb.form') || 'null');
  if (saved) { fillForm(saved); if (saved.day) form.elements.day.value = saved.day; }
}

function today() {
  const d = new Date(Date.now() + 9 * 3600e3);      // 한국 날짜
  return d.toISOString().slice(0, 10);
}
form.elements.day.max = today();

async function connect() {
  if (!Settings.ready) { openSettings(); showStatus('먼저 ⚙ 에서 토큰을 넣으세요.', 'warn'); return false; }
  restoreForm();                    // 서버를 기다리지 않고 지난번 값으로 바로
  try {
    const r = await api('/api/ping', { timeout: 20000 });
    defaults = r.defaults;
    features = r.features || features;
    localStorage.setItem('pb.defaults', JSON.stringify(defaults));
    localStorage.setItem('pb.features', JSON.stringify(features));
    restoreForm();
    if (!last) showStatus('');
    return true;
  } catch (e) {
    showStatus(esc(e.message), 'err');
    if (e.status === 401) openSettings();
    return false;
  }
}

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
    last = await api('/api/pullback?' + q, { timeout: 180000, signal: busy.signal });
    ResultList.set(last.items, last.params);
    filterEl.value = '';
    render();
    if (window.innerWidth < 700) statusEl.scrollIntoView({ behavior: 'smooth', block: 'start' });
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

const SORTS = {
  recent: (a, b) => (b.surge_day > a.surge_day ? 1 : b.surge_day < a.surge_day ? -1 : b.pct - a.pct),
  pct: (a, b) => b.pct - a.pct,
  drop: (a, b) => b.drop - a.drop,
  drop_asc: (a, b) => a.drop - b.drop,
  vol: (a, b) => (b.vol_mult ?? -1) - (a.vol_mult ?? -1),
  obv: (a, b) => (b.obv_keep ?? -1) - (a.obv_keep ?? -1),
};
sortEl.value = localStorage.getItem('pb.sort') || 'recent';

function render() {
  const r = last;
  if (!r) return;
  const notes = r.filter_notes && r.filter_notes.length ? ` · 제외: ${esc(r.filter_notes.join(', '))}` : '';
  showStatus(`<b>${esc(r.day)}</b> 기준 <b>${r.items.length}</b>종목${notes}` +
    ` <span class="muted">(${r.cached ? '방금 조회 결과' : r.seconds + '초'})</span>`);
  tools.hidden = !r.items.length;
  const fixBtn = document.getElementById('btnFixAll');
  fixBtn.hidden = !features.fixed;
  fixBtn.onclick = () => addFixed(r.items);
  if (!r.items.length) { shown = []; results.innerHTML = '<p class="empty">조건에 맞는 종목이 없습니다. 조건을 넓혀 보세요.</p>'; return; }
  const f = filterEl.value.trim().toLowerCase();
  shown = r.items.filter((x) => !f || (x.name || '').toLowerCase().includes(f) || x.code.includes(f));
  shown.sort(SORTS[sortEl.value] || SORTS.recent);
  ResultList.set(shown, r.params);
  const seen = Seen.all();
  if (!shown.length) { results.innerHTML = '<p class="empty">찾는 종목이 없습니다.</p>'; return; }
  results.innerHTML = '<div class="cards">' + shown.map((x, i) => `
    <article class="card${seen.has(x.code) ? ' seen' : ''}" data-i="${i}" tabindex="0" role="button">
      <div class="top">
        <span class="name">${esc(x.name || x.code)}</span>
        <span class="code">${esc(x.code)} · ${esc(x.market)}</span>
      </div>
      <div class="price">
        <span class="close">${fmt.won(x.close)}</span>
        <span class="drop">고가 ${fmt.won(x.high)} 대비 <b>-${x.drop}%</b></span>
      </div>
      <div class="meta">
        <span class="tag surge">급등 ${fmt.md(x.surge_day)} ${fmt.pct(x.pct)}</span>
        <span class="tag">${x.after}일 경과</span>
        ${x.vol_mult != null ? `<span class="tag">거래량 ${x.vol_mult}배</span>` : ''}
        ${x.vol_dry != null ? `<span class="tag">조정 ${x.vol_dry}%</span>` : ''}
        ${x.obv_keep != null ? `<span class="tag obv">OBV ${x.obv_keep}%</span>` : ''}
        ${x.obv_slope != null ? `<span class="tag obv">기울기 ${x.obv_slope > 0 ? '+' : ''}${x.obv_slope}</span>` : ''}
      </div>
    </article>`).join('') + '</div>';
}

filterEl.addEventListener('input', render);
sortEl.addEventListener('change', () => { localStorage.setItem('pb.sort', sortEl.value); render(); });

async function addFixed(items) {
  if (!confirm(`${items.length}종목을 관심종목(매일 알림 판정)에 등록할까요?`)) return;
  try {
    const r = await api('/api/fixed', { method: 'POST', body: JSON.stringify({ items: items.map((x) => ({ code: x.code, name: x.name })) }) });
    showStatus(`관심종목 새로 ${r.added}개 등록 (이미 있던 ${r.existing}개)`);
  } catch (e) { showStatus(esc(e.message), 'err'); }
}

function openChart(x) {
  const p = last ? last.params : {};
  Seen.add(x.code);
  const q = new URLSearchParams({ code: x.code, name: x.name || '', surge_day: x.surge_day || '',
    surge_pct: p.surge_pct ?? '', days: p.days ?? '', drop_min: p.drop_min ?? '', drop_max: p.drop_max ?? '' });
  const url = 'chart.html?' + q;
  const wide = window.matchMedia('(min-width: 900px) and (pointer: fine)').matches;
  if (!IN_APP && wide) {
    // PC 브라우저: 차트 창 하나를 다시 씀 (창 안에서 ‹ › 로 다음 종목)
    const w = window.open(url, 'pb_chart', 'width=1100,height=780,menubar=no,toolbar=no');
    if (w) { w.focus(); render(); return; }
  }
  location.href = url;   // 휴대폰·앱: 전체 화면 차트 (← 로 돌아옴)
}

results.addEventListener('click', (e) => {
  const card = e.target.closest('.card');
  if (card && shown[+card.dataset.i]) openChart(shown[+card.dataset.i]);
});
results.addEventListener('keydown', (e) => {
  const card = e.target.closest('.card');
  if (card && e.key === 'Enter' && shown[+card.dataset.i]) openChart(shown[+card.dataset.i]);
});
// 차트 창에서 본 종목 표시 (PC 별도 창)
window.addEventListener('storage', (e) => { if (e.key === 'pb.seen' && last) render(); });

function openSettings() {
  dlg.querySelector('[name=server]').value = Settings.server;
  dlg.querySelector('[name=token]').value = Settings.token;
  document.getElementById('testMsg').textContent = '';
  if (!dlg.open) dlg.showModal();
}

document.getElementById('btnSettings').onclick = openSettings;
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
dlg.addEventListener('close', () => {
  if (dlg.returnValue !== 'save') return;
  Settings.server = dlg.querySelector('[name=server]').value;
  Settings.token = dlg.querySelector('[name=token]').value;
  connect();
});
document.getElementById('btnReset').onclick = () => {
  if (defaults) fillForm(defaults);
  form.elements.day.value = '';
  localStorage.removeItem('pb.form');
};
document.getElementById('btnCancel').onclick = () => busy && busy.abort();
form.addEventListener('submit', search);

// 차트에서 돌아왔을 때 마지막 결과 다시 보여 주기 (서버 연결 확인을 기다리지 않음)
const cachedResult = sessionStorage.getItem('pb.last');
window.addEventListener('pagehide', () => { if (last) sessionStorage.setItem('pb.last', JSON.stringify(last)); });
if (cachedResult) {
  try { last = JSON.parse(cachedResult); restoreForm(); render(); } catch (_) { last = null; }
}
// 뒤로 가기로 돌아오면(bfcache) 본 종목 표시만 새로
window.addEventListener('pageshow', (e) => { if (e.persisted && last) render(); });
connect();
