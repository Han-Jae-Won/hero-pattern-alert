// 종목 확인 화면.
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
  checkEl.recent.innerHTML = '<span class="muted">최근</span>' + l.map((x) => `<button type="button" class="chip" data-check="${esc(x.code)}">${esc(nameOf(x))}</button>`).join('');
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
  const row = (c) => `<li class="${c.ok ? 'ok' : 'no'}"><i>${c.ok ? '✓' : '✗'}</i><span><b>${termText(c.name)}</b> ${esc(c.now)} <small class="muted">기준 ${esc(c.need)}</small></span></li>`;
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
  checkEl.out.innerHTML = `<div class="check-top"><span class="name">${esc(nameOf(r))}</span>
      <span class="muted">${esc(r.code)}${r.market ? ' · ' + esc(r.market) : ''}</span>
      <button type="button" class="star${on ? ' on' : ''}" data-check-star aria-label="찜" title="찜">${on ? '★' : '☆'}</button>
      <button type="button" class="icon" data-check-close aria-label="결과 닫기" title="닫기">✕</button></div>
    <p class="check-msg"><b>${fmt.won(r.close)}</b>원 ${r.pct != null ? `(${fmt.pct(r.pct)})` : ''} <span class="muted">${fmt.md(r.day)} 시세 · 지금 조회 조건 기준</span></p>
    ${r.provisional ? '<div class="provisional"><b>장중 잠정</b> 장이 끝나면 결과가 달라질 수 있어요.</div>' : ''}
    ${notes.map((t) => `<p class="hint">${t}</p>`).join('')}
    <button type="button" class="primary small ana-btn" data-analyze="${esc(r.code)}" data-name="${esc(r.name || '')}">분석 보기 · 테마·뉴스·재무</button>
    <div class="check-blocks">${checkBlock('pb', '눌림목')}${checkBlock('ma5', '5일선 지지')}</div>${riskNote()}`;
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
