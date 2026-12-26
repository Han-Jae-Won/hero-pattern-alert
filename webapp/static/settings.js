// 설정 창.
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
