// 첫 화면을 켜는 곳: 아래 메뉴(오늘·찾기·종목 확인), 서버 연결, 지난 결과 되살리기. 다른 파일을 다 읽은 뒤 마지막에 읽음.
// 고르기 picks.js · 알림 alerts.js · 보여주기 cards.js·today.js · 종목 확인 check.js · 설정 settings.js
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
