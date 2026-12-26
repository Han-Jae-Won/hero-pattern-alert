// 찜 알림: 무엇을 알릴지 정하고 오늘 화면에 보여 줌. 서버가 보내는 알림은 webapp/alerts.py.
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
