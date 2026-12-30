// 찜 알림: 무엇을 알릴지 정하고 오늘 화면에 보여 줌. 서버가 보내는 알림은 webapp/alerts.py.
// ★ 찜 종목 매수가 알림: 앱을 열 때·10분마다 찜 종목 시세를 받아 매수 구간 진입·1차 임박·손절선 이탈을 위에 보여 줌.
// 상태가 새로 바뀐 종목은 강조하고, 브라우저 알림을 켜 두면 알림도 띄움.
const alertsEl = document.getElementById('alerts');
// [색, 화면 글]. 누르면 나오는 도움말은 help.js 의 st_ + 종류
const ALERT_TXT = { zone: ['zone', '매수 구간'], near: ['wait', '1차 임박'], deep: ['deep', '3차 아래'], broken: ['broken', '손절선 이탈'] };
let alertBusy = false;
let alertRows = [];
let alertCount = 0;      // 알림을 켠 찜 종목 수
let alertOpts = false;   // [종목별 알림] 을 펴 두었는지
// 오늘 알린 것. 같은 종목·같은 상태는 하루 한 번만 알리고, 다시 바뀐 것은 횟수만 세어 모아 보여 줌
const AlertLog = {
  get() {
    let l = null;
    try { l = JSON.parse(localStorage.getItem('pb.alertLog') || 'null'); } catch (_) { /* 깨진 자료 */ }
    return l && l.day === todayKST() ? l : { day: todayKST(), rows: {} };
  },
  // 처음이면 true
  add(r) {
    const l = this.get(), k = r.code + ':' + r.kind, at = new Date().toTimeString().slice(0, 5), old = l.rows[k];
    l.rows[k] = old ? { ...old, again: old.again + 1, last: at } : { name: r.name, code: r.code, kind: r.kind, at, again: 0 };
    localStorage.setItem('pb.alertLog', JSON.stringify(l));
    return !old;
  },
};
function alertKind(b) {
  if (!b) return null;
  if (b.state === 'zone' || b.state === 'deep' || b.state === 'broken') return b.state;
  if (b.state === 'wait' && b.gap_b1 != null && b.gap_b1 <= 2) return 'near';
  return null;
}
async function checkAlerts() {
  if (alertBusy || !Settings.ready) return;
  const nowK = new Date(Date.now() + 9 * 3600e3);
  const nowHHMM = `${String(nowK.getUTCHours()).padStart(2, '0')}:${String(nowK.getUTCMinutes()).padStart(2, '0')}`;
  const codes = [...Stars.all()].filter((c) => {
    if (Stars.muted(c)) return false;
    const w = Stars.alertWindow(c);
    return inAlertWindow(nowHHMM, w.from, w.to);
  }).slice(-30);
  if (!codes.length) { alertRows = []; renderAlerts(0); return; }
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
        rows.push({ code, name: d.name || m.name || code, mode: m.mode || 'pb', surge_day: d.pullback ? d.pullback.surge_day : (m.surge_day || ''), pick_day: m.pick_day || '', close: z ? z.close : null, b, kind: alertKind(b) });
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
    if (r.kind && prev[r.code] !== r.kind && (r.kind === 'zone' || r.kind === 'near' || r.kind === 'broken') && AlertLog.add(r)) { r.fresh = true; fresh.push(r); }
  }
  localStorage.setItem('pb.alertState', JSON.stringify(now));
  renderAlerts(rows.length);
  if (fresh.length) notifyAlerts(fresh);
}
function renderAlerts(total = alertCount) {
  alertCount = total;
  const stars = [...Stars.all()], meta = Stars.meta();
  if (!stars.length) { alertsEl.hidden = true; return; }
  const again = Object.values(AlertLog.get().rows).filter((r) => r.again);
  const canAsk = !IN_APP && 'Notification' in window && Notification.permission === 'default';
  alertsEl.hidden = false;
  alertsEl.innerHTML = `<div class="alerts-head">★ 찜 알림 <span class="muted" style="font-weight:400">${total ? `${total}종목${alertRows.length ? '' : ' · 매수가에 온 종목 없음'} · ${new Date().toTimeString().slice(0, 5)}` : '모두 꺼 둠/시간 외'}</span>
      <span class="sp"></span>
      ${canAsk ? '<button type="button" class="ghost small" data-al="perm">🔔 알림 켜기</button>' : ''}
      <a class="small-txt" href="my.html#stars">모두 보기</a>
      <button type="button" class="ghost small" data-al="again" title="다시 확인">↻</button></div>` +
    (alertRows.length ? '<ul>' + alertRows.map((r, k) => {
      const [cls, label] = ALERT_TXT[r.kind];
      return `<li class="${r.fresh ? 'fresh' : ''}" data-al-i="${k}"><span class="bstat ${cls}" data-help="${'st_' + r.kind}">${label}</span>` +
        `<span class="nm">${esc(r.name)}</span>${r.fresh ? '<span class="new-badge" data-help="new_alert">새 알림</span>' : ''}` +
        `<span class="px">현재 ${fmt.won(r.close)} · 1차 ${fmt.won(r.b.buy1)}</span></li>`;
    }).join('') + '</ul>' : '') +
    (again.length ? `<details class="al-more"><summary>오늘 되풀이된 알림 ${again.reduce((s, r) => s + r.again, 0)}번 모아 보기</summary><ul class="al-log">${again.map((r) =>
      `<li><b>${esc(r.name)}</b> ${ALERT_TXT[r.kind][1]} · ${r.at} 알림 · 뒤로 ${r.again}번 더 (마지막 ${r.last})</li>`).join('')}</ul></details>` : '') +
    `<details class="al-more al-set"${alertOpts ? ' open' : ''}><summary>종목별 알림 켜기·끄기 · 받을 시간대</summary>${stars.reverse().map((c) => {
      const w = Stars.alertWindow(c);
      return `<div class="al-item"><label class="al-row"><span>${esc((meta[c] || {}).name || c)}</span><input type="checkbox" role="switch" class="sw-on" data-mute="${esc(c)}"${Stars.muted(c) ? '' : ' checked'}></label>` +
        `<div class="al-win"><span class="muted">받을 시간</span>` +
        `<input type="time" data-win-from="${esc(c)}" value="${esc(w.from)}" aria-label="${esc((meta[c] || {}).name || c)} 알림 시작 시각"> ~ ` +
        `<input type="time" data-win-to="${esc(c)}" value="${esc(w.to)}" aria-label="${esc((meta[c] || {}).name || c)} 알림 끝 시각">` +
        `${w.from || w.to ? `<button type="button" class="mini" data-win-clear="${esc(c)}">전체</button>` : '<span class="muted small-txt">장중 전체</span>'}</div></div>`;
    }).join('')}</details>`;
  alertsEl.querySelector('.al-set').addEventListener('toggle', (e) => { alertOpts = e.target.open; });
}
// 알림 끄기: 찜은 그대로 두고 이 화면과 서버(슬랙·디스코드) 알림에서만 뺌
function setMute(code, mute) {
  Stars.setMute(code, mute);
  if (mute) { alertRows = alertRows.filter((r) => r.code !== code); renderAlerts(Math.max(0, alertCount - 1)); } else checkAlerts();
  if (last) render();
  toast(mute ? '🔕 이 종목 알림을 껐습니다' : '🔔 이 종목 알림을 켰습니다', 1600);
}
alertsEl.addEventListener('change', (e) => {
  if (e.target.dataset.mute) { setMute(e.target.dataset.mute, !e.target.checked); return; }
  const code = e.target.dataset.winFrom || e.target.dataset.winTo;
  if (code) {
    const row = e.target.closest('.al-win');
    const from = row.querySelector(`[data-win-from="${code}"]`).value;
    const to = row.querySelector(`[data-win-to="${code}"]`).value;
    Stars.setAlertWindow(code, from, to);
    toast(from || to ? `알림 시간대 ${from || '시작'} ~ ${to || '끝'} 저장` : '장중 전체 시간으로 설정', 1600);
    renderAlerts();
  }
});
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
  const wc = e.target.closest('button[data-win-clear]');
  if (wc) {
    Stars.setAlertWindow(wc.dataset.winClear, '', '');
    toast('장중 전체 시간으로 설정했습니다', 1500);
    renderAlerts();
    return;
  }
  const b = e.target.closest('button[data-al]');
  if (b) {
    if (b.dataset.al === 'again') checkAlerts();
    else if (b.dataset.al === 'perm') { await Notification.requestPermission(); renderAlerts(); }
    return;
  }
  const li = e.target.closest('li[data-al-i]');
  const r = li && alertRows[+li.dataset.alI];
  if (r) {
    const pickDay = r.pick_day || r.surge_day || '';
    openChart({ code: r.code, name: r.name, surge_day: r.surge_day, pick_day: pickDay, focus: true }, r.mode);
  }
});
// 화면을 켜 둔 동안 10분마다 다시 확인 (평일 장중 09:00~15:40 KST)
setInterval(() => {
  const k = new Date(Date.now() + 9 * 3600e3);
  const hm = k.getUTCHours() * 100 + k.getUTCMinutes();
  if (document.visibilityState === 'visible' && k.getUTCDay() % 6 !== 0 && hm >= 900 && hm <= 1540) checkAlerts();
}, 10 * 60 * 1000);
