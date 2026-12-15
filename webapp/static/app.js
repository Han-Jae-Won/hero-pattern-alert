// 목록 화면: 조건 입력 → 눌림목 조회 → 종목 카드. 카드를 누르면 차트를 별도 창(휴대폰·앱은 전체 화면)으로.
const form = document.getElementById('form');
const statusEl = document.getElementById('status');
const results = document.getElementById('results');
const dlg = document.getElementById('dlgSettings');
let defaults = null;
let features = { fixed: true };
let last = null;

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

async function connect() {
  if (!Settings.ready) { openSettings(); showStatus('먼저 서버 주소와 토큰을 설정하세요.', 'warn'); return false; }
  try {
    const r = await api('/api/ping');
    defaults = r.defaults;
    features = r.features || features;
    const saved = JSON.parse(localStorage.getItem('pb.form') || 'null');
    fillForm(defaults);
    if (saved) { fillForm(saved); if (saved.day) form.elements.day.value = saved.day; }
    showStatus('');
    return true;
  } catch (e) {
    showStatus(esc(e.message), 'err');
    if (e.status === 401) openSettings();
    return false;
  }
}

async function search(ev) {
  ev && ev.preventDefault();
  saveForm();
  const q = new URLSearchParams(readForm());
  const btn = document.getElementById('btnSearch');
  btn.disabled = true;
  showStatus('<span class="spin"></span> KRX 시세를 받아 계산하는 중… (처음엔 30초쯤, 다음부터는 빠름)');
  try {
    last = await api('/api/pullback?' + q);
    render(last);
  } catch (e) {
    showStatus(esc(e.message), 'err');
  } finally {
    btn.disabled = false;
  }
}

function render(r) {
  const notes = r.filter_notes && r.filter_notes.length ? ` · 제외: ${esc(r.filter_notes.join(', '))}` : '';
  showStatus(`<b>${esc(r.day)}</b> 기준 <b>${r.items.length}</b>종목${notes}` +
    ` <span class="muted">(${r.cached ? '방금 조회 결과' : r.seconds + '초'})</span>`);
  if (!r.items.length) { results.innerHTML = '<p class="empty">조건에 맞는 종목이 없습니다. 조건을 넓혀 보세요.</p>'; return; }
  results.innerHTML = (features.fixed ? `<div class="tools"><button id="btnFixAll" class="ghost">전부 관심종목 등록</button></div>` : '') +
    '<div class="cards">' + r.items.map((x, i) => `
    <article class="card" data-i="${i}" tabindex="0">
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
  if (features.fixed) document.getElementById('btnFixAll').onclick = () => addFixed(r.items);
}

async function addFixed(items) {
  if (!confirm(`${items.length}종목을 관심종목(매일 알림 판정)에 등록할까요?`)) return;
  try {
    const r = await api('/api/fixed', { method: 'POST', body: JSON.stringify({ items: items.map((x) => ({ code: x.code, name: x.name })) }) });
    showStatus(`관심종목 새로 ${r.added}개 등록 (이미 있던 ${r.existing}개)`);
  } catch (e) { showStatus(esc(e.message), 'err'); }
}

function openChart(x) {
  const p = last ? last.params : {};
  const q = new URLSearchParams({ code: x.code, name: x.name || '', surge_day: x.surge_day || '',
    surge_pct: p.surge_pct ?? '', days: p.days ?? '', drop_min: p.drop_min ?? '', drop_max: p.drop_max ?? '' });
  const url = 'chart.html?' + q;
  const wide = window.matchMedia('(min-width: 900px) and (pointer: fine)').matches;
  if (!IN_APP && wide) {
    // PC 브라우저: 종목마다 별도 창
    const w = window.open(url, 'chart_' + x.code, 'width=1100,height=780,menubar=no,toolbar=no');
    if (w) { w.focus(); return; }
  }
  location.href = url;   // 휴대폰·앱: 전체 화면 차트 (← 로 돌아옴)
}

results.addEventListener('click', (e) => {
  const card = e.target.closest('.card');
  if (card && last) openChart(last.items[+card.dataset.i]);
});
results.addEventListener('keydown', (e) => {
  const card = e.target.closest('.card');
  if (card && e.key === 'Enter' && last) openChart(last.items[+card.dataset.i]);
});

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
  try { await api('/api/ping'); msg.textContent = '✓ 연결됐습니다'; }
  catch (e) { msg.textContent = '✗ ' + e.message; [Settings.server, Settings.token] = old; }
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
form.addEventListener('submit', search);

// 차트에서 돌아왔을 때 마지막 결과 다시 보여 주기
const cachedResult = sessionStorage.getItem('pb.last');
window.addEventListener('pagehide', () => { if (last) sessionStorage.setItem('pb.last', JSON.stringify(last)); });
connect().then((ok) => {
  if (ok && cachedResult) { last = JSON.parse(cachedResult); render(last); }
});
