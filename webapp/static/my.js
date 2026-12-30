// 기록 화면: 찜한 종목(stars.js) · 메모(memo.js) · 추천 성적표와 지난 추천(서버가 매일 채움) · 가상 매매 · 매매 일지(내가 적음)
const recEl = document.getElementById('record');
const jrEl = document.getElementById('journal');
const ppEl = document.getElementById('paper');
const needSetup = '<p class="empty">서버 설정이 없습니다. 목록 화면의 ⚙ 에서 설정하세요.</p>';

function showTab(t) {
  document.querySelectorAll('[data-tab]').forEach((b) => { b.classList.toggle('on', b.dataset.tab === t); b.setAttribute('aria-pressed', b.dataset.tab === t); });
  recEl.hidden = t !== 'record';
  jrEl.hidden = t !== 'journal';
  ppEl.hidden = t !== 'paper';
  StarView.el.hidden = t !== 'stars';
  MemoView.el.hidden = t !== 'memo';
  history.replaceState(null, '', '#' + t);
  if (t === 'record' && !rec) loadRecord();
  if (t === 'stars') StarView.open();
  if (t === 'memo') MemoView.draw();
  if (t === 'journal' || t === 'paper') { drawMine(); loadPrices(); }
}
function drawMine() { if (!jrEl.hidden) drawJournal(); if (!ppEl.hidden) drawPaper(); if (!StarView.el.hidden) StarView.draw(); if (!MemoView.el.hidden) MemoView.draw(); }
document.querySelector('.modes').addEventListener('click', (e) => { const b = e.target.closest('[data-tab]'); if (b) showTab(b.dataset.tab); });

function goChart(x) {
  const q = new URLSearchParams({ code: x.code, name: x.name || '', surge_day: x.surge_day || '' });
  if (x.mode === 'ma5') q.set('mode', 'ma5');
  if (x.pick_day) q.set('pick_day', x.pick_day);
  location.href = 'chart.html?' + q;
}

// ------------------------------------------------------------------ 추천 성적표
let rec = null;
let kind = sessionStorage.getItem('pb.recKind') || 'top3';
const RES_TXT = { target: '목표 도달', stop: '손절', end: '20일 끝', hold: '보유 중', wait: '매수가 기다림', missed: '사기 전 목표 도달', nofill: '매수가에 안 옴', skip: '확인 불가' };
async function loadRecord() {
  if (!Settings.ready) { recEl.innerHTML = needSetup; return; }
  recEl.innerHTML = '<p class="check-msg"><span class="spin"></span> 성적표를 불러오는 중…</p>';
  try { rec = await api('/api/record', { timeout: 40000 }); drawRecord(); } catch (e) {
    recEl.innerHTML = `<p class="check-msg err">${esc(e.message)}</p><button type="button" class="ghost" data-rec-retry>다시</button>`;
  }
}
// 두 묶음의 10일 뒤 성적을 비교한 한 문장. 종목이 모자라면 말하지 않음
function insight(k) {
  const out = [];
  for (const g of k.groups) {
    const l = g.rows.filter((r) => r.span[10].n >= rec.min_n && r.span[10].diff != null).sort((a, b) => b.span[10].diff - a.span[10].diff);
    if (l.length > 1 && l[0].span[10].diff - l[l.length - 1].span[10].diff >= 1) {
      out.push(`<li><b>${esc(g.title)}</b>: ${esc(l[0].name)} 쪽이 ${esc(l[l.length - 1].name)} 쪽보다 10일 뒤 ${(l[0].span[10].diff - l[l.length - 1].span[10].diff).toFixed(1)}%p 나았어요.</li>`);
    }
  }
  const n = k.all.span[10].n;
  if (n < rec.min_n * 2) return `<p class="hint">10일이 지난 종목이 ${n}개예요. 묶음마다 ${rec.min_n}개가 넘으면 어떤 조건이 나았는지 여기에 알려 줘요.</p>`;
  return out.length ? `<ul class="rec-ins">${out.join('')}</ul>` : '<p class="hint">지금까지는 조건에 따라 뚜렷한 차이가 없어요.</p>';
}
function spanRow(name, s) {
  const cell = (n) => { const v = s.span[n]; return `<td>${v.n ? `${pctTag(v.avg)}<small>대비 ${v.diff == null ? '-' : fmt.pct(v.diff)}</small>` : '<span class="muted">-</span>'}</td>`; };
  return `<tr><th>${esc(name)}<small>${s.n}종목</small></th>${[5, 10, 20].map(cell).join('')}</tr>`;
}
const PAST_DAYS = 5;
// 지난 추천을 날짜별로 묶어: 추천한 때, 지금까지 바뀐 값, 5·10·20일 뒤
function pastList(items) {
  const days = [...new Set(items.map((x) => x.day))];
  const html = days.map((d) => `<h3>${fmt.md(d)} (${'일월화수목금토'[new Date(d + 'T00:00:00Z').getUTCDay()]}) 장 마감 추천</h3><ul class="bt-list">${items.map((x, i) => (x.day !== d ? '' : `<li data-rec="${i}" tabindex="0" role="button">
      <span><b>${esc(nameOf(x))}</b> <span class="muted">${x.rank}위 · ${Math.round(x.score)}점</span><small>${fmt.won(x.close)}원${x.last && x.now != null ? ` → ${fmt.md(x.now_day)} ${fmt.won(x.last)}원` : ''}</small>
        <small>${x.res ? `${RES_TXT[x.res.result]}${x.res.ret != null ? ' ' + fmt.pct(x.res.ret) : ''}` : '다음 거래일부터 확인'}</small>
        ${x.last ? (Journal.held(x.code) ? '<span class="tag">가상으로 담음</span>' : `<button type="button" class="ghost small" data-pick="${i}">가상으로 담기</button>`) : ''}</span>
      <span class="rec-r"><span class="rec-now"><small class="muted">${x.last ? '지금까지' : '20일 뒤'}</small>${pctTag(x.now)}</span>${[5, 10, 20].map((n) => `<span><small class="muted">${n}일</small>${pctTag(x.r[n])}</span>`).join('')}</span></li>`)).join('')}</ul>`);
  const old = html.slice(PAST_DAYS).join('');      // 오래된 날은 접어 둠
  return html.slice(0, PAST_DAYS).join('') + (old ? `<details class="ana-more"><summary>그 전 ${days.length - PAST_DAYS}일 더 보기</summary>${old}</details>` : '');
}
const SPAN_HEAD = '<tr><th></th><th>5일 뒤</th><th>10일 뒤</th><th>20일 뒤</th></tr>';
function drawRecord() {
  const k = rec.kinds[kind] || rec.kinds.pb, a = k.all;
  const chips = `<div class="chips">${Object.entries(rec.kinds).map(([id, v]) => `<button type="button" class="chip${id === kind ? ' on' : ''}" data-kind="${id}">${v.title} <b>${v.all.n}</b></button>`).join('')}</div>`;
  const when = rec.first ? `<p class="hint">${fmt.md(rec.first)}부터 거래일 ${rec.days}일 기록 · 마지막 ${fmt.md(rec.last)}. 평일 장 마감 뒤 자동으로 채워져요.</p>` : '';
  const err = rec.error ? `<div class="provisional"><b>기록 실패</b> ${esc(rec.error)}. 다음 자동 조회 때 다시 적어요.</div>` : '';
  if (!a.n) {
    recEl.innerHTML = err + chips + `${emptyBox('아직 적힌 추천이 없어요. 평일 오후 4시 30분쯤 자동 조회가 끝나면 그날 나온 종목부터 쌓여요.', '지금 종목 찾아보기', 'find')}` + when;
    return;
  }
  const c = (t, n, cls = '') => `<span><small class="muted">${t}</small><b class="${cls}">${n}</b></span>`;
  recEl.innerHTML = `${err}${chips}${when}<p class="hint"><a href="#past" data-past>지난 추천 ${k.items.length}개 날짜순으로 보기 ↓</a></p>
    <section class="panel rec-sec"><h2>추천한 날 종가에서 얼마나 움직였나 ${helpMark('spans')}</h2>
      <div class="bt-scroll"><table class="bt rec">${SPAN_HEAD}${spanRow('전체', a)}
        <tr><th>오른 비율</th>${[5, 10, 20].map((n) => `<td>${a.span[n].win == null ? '-' : `${a.span[n].win}% <small>${a.span[n].n}종목 중</small>`}</td>`).join('')}</tr></table></div><p class="hint">작은 글씨 <b>대비</b>는 같은 기간 코스피·코스닥 지수보다 얼마나 나았는지예요.</p></section>
    <section class="panel rec-sec"><h2>매수가·손절가·목표가를 따랐다면 ${helpMark('follow')}</h2>
      <div class="rec-nums">${c('목표 도달', a.target, 'up')}${c('손절', a.stop, 'down')}${c('20일 끝', a.end)}${c('보유 중', a.hold)}${c('매수가 기다림', a.wait)}${c('못 삼', a.missed + a.nofill)}</div>
      <p class="hint">${a.over ? `끝난 매매 ${a.over}건 평균 ${pctTag(a.ret)} (세금·수수료 뺀 값)` : '아직 끝난 매매가 없어요.'}${a.skip ? ` · 거래정지 등으로 확인 못 한 ${a.skip}종목은 뺐어요.` : ''}</p></section>
    <section class="panel rec-sec"><h2>어떤 조건이 맞았나</h2>${insight(k)}
      <details><summary>조건별 숫자 보기</summary>${k.groups.map((g) => `<h3>${esc(g.title)}</h3><div class="bt-scroll"><table class="bt rec">${SPAN_HEAD}${g.rows.map((r) => spanRow(r.name, r)).join('')}</table></div>`).join('')}</details></section>
    <section class="panel rec-sec" id="past"><h2>지난 추천</h2><p class="hint">추천한 날 종가와 견준 값이에요. 이름을 누르면 차트에 추천한 자리가 표시돼요.</p>${pastList(k.items)}</section>
    <p class="hint">종목 수가 적을 때는 우연일 수 있어요. 지난 결과가 앞으로도 이어진다는 뜻은 아니에요.</p>`;
}
recEl.addEventListener('click', (e) => {
  const b = e.target.closest('[data-kind]');
  if (b) { kind = b.dataset.kind; sessionStorage.setItem('pb.recKind', kind); drawRecord(); return; }
  if (e.target.closest('[data-rec-retry]')) { loadRecord(); return; }
  if (e.target.closest('[data-past]')) { e.preventDefault(); document.getElementById('past').scrollIntoView({ behavior: 'smooth' }); return; }
  const pick = e.target.closest('[data-pick]');
  if (pick) { const x = rec.kinds[kind].items[+pick.dataset.pick]; Journal.paper({ ...x, close: x.last, pick_day: x.day }); drawRecord(); return; }
  const li = e.target.closest('[data-rec]');
  if (li) { const x = rec.kinds[kind].items[+li.dataset.rec]; goChart({ ...x, pick_day: x.day }); }
});
recEl.addEventListener('keydown', (e) => { if (e.key === 'Enter' && e.target.dataset.rec) e.target.click(); });

// ------------------------------------------------------------------ 매매 일지
const prices = {};        // 들고 있는 종목의 최근 종가
async function loadPrices() {
  if (!Settings.ready) return;
  const codes = [...new Set(Journal.list().filter((v) => !v.sell && !!v.paper === !ppEl.hidden).map((v) => v.code))].filter((c) => !(c in prices)).slice(0, 30);
  await Promise.all(codes.map(async (c) => {
    try { const d = await api(`/api/chart/${encodeURIComponent(c)}?count=60`); prices[c] = d.candles[d.candles.length - 1].close; } catch (_) { /* 이 종목은 현재가 없이 */ }
  }));
  if (codes.length) drawMine();
}
function jStat(l) {
  const r = l.map((v) => Journal.ret(v)), up = r.filter((x) => x > 0), dn = r.filter((x) => x <= 0);
  const mean = (a) => (a.length ? a.reduce((s, x) => s + x, 0) / a.length : null);
  return { n: l.length, win: l.length ? Math.round(up.length / l.length * 100) : null, avg: mean(r), up: mean(up), dn: mean(dn),
    won: l.reduce((s, v) => s + v.buy * v.qty * Journal.ret(v) / 100, 0) };
}
function drawJournal() {
  const all = Journal.list().filter((v) => !v.paper), open = all.filter((v) => !v.sell).sort((a, b) => (a.buy_day < b.buy_day ? 1 : -1));
  const done = all.filter((v) => v.sell).sort((a, b) => (a.sell_day < b.sell_day ? 1 : -1));
  if (!all.length) {
    jrEl.innerHTML = `${emptyBox('아직 적은 매매가 없어요. 실제로 산 종목을 적어 두면 어떤 이유로 샀을 때 잘됐는지 볼 수 있어요.', '＋ 첫 매매 적기', 'log')}<div class="guide"><b>이렇게도 적을 수 있어요</b><ol><li><b>찜한 종목</b>이나 차트에서 <b>매매 일지에 적기</b>를 누르면 종목이 채워져요.</li>
      <li>산 이유를 골라 두면, 팔고 나서 어떤 이유로 샀을 때 잘됐는지 볼 수 있어요.</li></ol></div>`;
    return;
  }
  const s = jStat(done), c = (t, v) => `<span><small class="muted">${t}</small>${v}</span>`;
  const by = (title, keys, pick, label = (k) => k) => {
    const rows = keys.map((k) => [label(k), jStat(done.filter((v) => pick(v, k)))]).filter(([, x]) => x.n);
    return rows.length ? `<h3>${title}</h3><table class="bt"><tr><th></th><th>매매</th><th>이긴 비율</th><th>평균</th></tr>${rows.sort((a, b) => b[1].avg - a[1].avg)
      .map(([t, x]) => `<tr><th>${esc(t)}</th><td>${x.n}</td><td>${x.win}%</td><td>${pctTag(x.avg)}</td></tr>`).join('')}</table>` : '';
  };
  // 끝난 매매는 판 달로 묶고, 최근 두 달만 펴 둠
  const months = [...new Set(done.map((v) => v.sell_day.slice(0, 7)))];
  const wonTag = (n) => `<b class="${n > 0 ? 'up' : n < 0 ? 'down' : ''}">${n > 0 ? '+' : ''}${fmt.won(n)}원</b>`;
  const monthBox = (m, i) => {
    const l = done.filter((v) => v.sell_day.startsWith(m)), x = jStat(l);
    return `<details class="tr-month"${i < 2 ? ' open' : ''}><summary>${+m.slice(0, 4)}년 ${+m.slice(5)}월 <span class="muted">${x.n}건 · 이긴 비율 ${x.win}%</span> ${wonTag(x.won)}</summary><ul class="trades">${l.map(row).join('')}</ul></details>`;
  };
  const known = open.length && open.every((v) => prices[v.code]);
  const heldWon = known ? open.reduce((s2, v) => s2 + v.buy * v.qty * Journal.ret(v, prices[v.code]) / 100, 0) : 0;
  const late = done.filter((v) => v.stop && v.sell < v.stop * 0.99);
  const row = (v) => {
    const now = v.sell || prices[v.code], r = Journal.ret(v, now), under = !v.sell && v.stop && now && now <= v.stop;
    return `<li data-trade="${v.id}"><div class="tr-top"><b>${esc(nameOf(v))}</b><span>${r == null ? '' : pctTag(r)}</span></div>
      <div class="muted">${fmt.md(v.buy_day)} ${fmt.won(v.buy)}원 ${fmt.won(v.qty)}주${v.sell ? ` → ${fmt.md(v.sell_day)} ${fmt.won(v.sell)}원` : now ? ` · 지금 ${fmt.won(now)}원` : ''}</div>
      ${under ? '<div class="err">손절가 아래로 내려왔어요.</div>' : ''}
      ${(v.tags || []).length ? `<div class="meta">${v.tags.map((t) => `<span class="tag">${esc(t)}</span>`).join('')}</div>` : ''}
      ${v.why ? `<p>${esc(v.why)}</p>` : ''}${v.review ? `<p>돌아보기: ${esc(v.review)}</p>` : ''}
      <div class="tr-acts">${v.sell ? '' : '<button type="button" class="primary small" data-do="sell">팔았어요</button>'}<button type="button" class="ghost small" data-do="edit">고치기</button><button type="button" class="ghost small" data-do="chart">차트</button></div></li>`;
  };
  jrEl.innerHTML = '<button type="button" class="primary log-new" data-empty="log">＋ 매매 적기</button>' + (done.length ? `<section class="panel rec-sec"><h2>내 성적</h2>
      <div class="rec-nums">${c('끝난 매매', `<b>${s.n}</b>`)}${c('이긴 비율', `<b>${s.win}%</b>`)}${c('평균', pctTag(s.avg))}${c('이겼을 때', pctTag(s.up))}${c('졌을 때', pctTag(s.dn))}${c('번 돈 (원)', `<b class="${s.won > 0 ? 'up' : s.won < 0 ? 'down' : ''}">${s.won > 0 ? '+' : ''}${fmt.won(s.won)}</b>`)}</div>
      ${late.length ? `<div class="provisional"><b>손절이 늦었던 매매 ${late.length}건</b> 정해 둔 손절가보다 낮은 값에 팔았어요.</div>` : ''}
      ${by('산 이유별', TRADE_TAGS, (v, t) => (v.tags || []).includes(t))}${by('산 날의 시장', ['up', 'flat', 'down'], (v, k) => v.market === k, (k) => DIR_TXT[k][1])}
      <p class="hint">세금·수수료 약 ${COST_PCT}%를 뺀 값이에요.${done.length < 20 ? ' 매매가 20건보다 적으면 우연일 수 있어요.' : ''}</p></section>` : '') +
    (open.length ? `<section class="panel rec-sec"><h2>들고 있는 종목 ${open.length}</h2>${known ? `<p class="hint">지금 값에 모두 팔면 ${wonTag(heldWon)}</p>` : ''}<ul class="trades">${open.map(row).join('')}</ul></section>` : '') +
    (done.length ? `<section class="panel rec-sec"><h2>끝난 매매 ${done.length}</h2>${months.map(monthBox).join('')}</section>` : '');
}
// ------------------------------------------------------------------ 가상 매매
function drawPaper() {
  const all = Journal.list().filter((v) => v.paper).sort((a, b) => (a.id < b.id ? 1 : -1)), open = all.filter((v) => !v.sell), done = all.filter((v) => v.sell);
  if (!all.length) {
    ppEl.innerHTML = emptyBox('아직 가상으로 담은 종목이 없어요. 돈을 쓰지 않고 골라 두면 내 선택이 맞았는지 나중에 볼 수 있어요.', '지난 추천에서 고르기', 'record');
    return;
  }
  const mean = (l) => { const r = l.filter((x) => x != null); return r.length ? r.reduce((s, x) => s + x, 0) / r.length : null; };
  const c = (t, v) => `<span><small class="muted">${t}</small>${v}</span>`;
  const row = (v) => {
    const now = v.sell || prices[v.code], hit = v.sell || !now ? '' : v.stop && now <= v.stop ? '손절가 아래로 내려왔어요.' : v.target && now >= v.target ? '목표가에 닿았어요.' : '';
    return `<li data-trade="${v.id}"><div class="tr-top"><b>${esc(nameOf(v))}</b><span>${pctTag(Journal.ret(v, now))}</span></div>
      <div class="muted">${v.pick_day ? `${fmt.md(v.pick_day)} 추천 · ` : ''}${fmt.md(v.buy_day)} ${fmt.won(v.buy)}원에 담음${v.sell ? ` → ${fmt.md(v.sell_day)} ${fmt.won(v.sell)}원에 정리` : now ? ` · 지금 ${fmt.won(now)}원` : ''}</div>
      ${hit ? `<div>${hit}</div>` : ''}
      <div class="tr-acts">${v.sell ? '' : `<button type="button" class="primary small" data-paper-do="sell"${now ? '' : ' disabled'}>지금 값에 판 것으로</button>`}<button type="button" class="ghost small" data-paper-do="chart">차트</button><button type="button" class="ghost small" data-paper-do="del">지우기</button></div></li>`;
  };
  const wins = done.filter((v) => Journal.ret(v) > 0).length;
  ppEl.innerHTML = `<section class="panel rec-sec"><h2>내 선택의 결과</h2><div class="rec-nums">${c('담고 있는 종목', `<b>${open.length}</b>`)}${c('담은 것 평균', pctTag(mean(open.map((v) => Journal.ret(v, prices[v.code])))))}${c('정리한 것 평균', pctTag(mean(done.map((v) => Journal.ret(v)))))}</div>
      <p class="hint">${done.length ? `정리한 ${done.length}건 가운데 ${wins}건이 올랐어요. ` : ''}실제 돈이 아니에요. 한 주씩 산 것으로 보고 세금·수수료 약 ${COST_PCT}%를 뺐어요. 매매 일지 성적에는 넣지 않아요.</p></section>
    ${open.length ? `<section class="panel rec-sec"><h2>담고 있는 종목</h2><ul class="trades">${open.map(row).join('')}</ul></section>` : ''}
    ${done.length ? `<section class="panel rec-sec"><h2>정리한 종목</h2><ul class="trades">${done.map(row).join('')}</ul></section>` : ''}${riskNote()}`;
}
ppEl.addEventListener('click', (e) => {
  const b = e.target.closest('[data-paper-do]');
  if (!b) return;
  const id = b.closest('[data-trade]').dataset.trade, v = Journal.all()[id];
  if (b.dataset.paperDo === 'chart') goChart(v);
  else if (b.dataset.paperDo === 'sell') Journal.put(id, { ...v, sell: prices[v.code], sell_day: todayKST() });
  else if (!b.dataset.sure) { b.dataset.sure = '1'; b.textContent = '정말 지우기'; }
  else Journal.put(id, { on: false });
});
document.addEventListener('click', (e) => {
  const b = e.target.closest('[data-empty]');
  if (!b) return;
  if (b.dataset.empty === 'record') showTab('record'); else if (b.dataset.empty === 'log') Journal.edit(null, {}); else if (b.dataset.empty === 'memo') MemoBox.open('', '', drawMine); else location.replace('index.html#find');
});
jrEl.addEventListener('click', (e) => {
  const b = e.target.closest('[data-do]');
  if (!b) return;
  const id = b.closest('[data-trade]').dataset.trade;
  if (b.dataset.do === 'chart') goChart(Journal.all()[id]);
  else Journal.edit(id, { selling: b.dataset.do === 'sell' });
});
Journal.onChange = drawMine;
Sync.onChange = () => { StarView.refresh(); drawMine(); };
showTab(['stars', 'journal', 'memo', 'paper', 'record'].includes(location.hash.slice(1)) ? location.hash.slice(1) : 'stars');
Sync.run().catch(() => {});
window.addEventListener('pageshow', (e) => { if (e.persisted) { drawMine(); StarView.refresh(); } });
Journal.sync().then(() => { if (!jrEl.hidden || !ppEl.hidden) loadPrices(); }).catch(() => {});
