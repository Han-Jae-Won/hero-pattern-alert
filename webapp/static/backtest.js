// 과거 성적 확인.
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
