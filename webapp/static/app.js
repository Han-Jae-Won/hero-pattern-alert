// 목록 화면: 조건 입력·프리셋 → 눌림목 조회 → 빠른 필터·정렬 → 종목 카드(매수구간·★찜·메모).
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
const dlgJump = document.getElementById('dlgJump');
let defaults = JSON.parse(localStorage.getItem('pb.defaults') || 'null');
let features = JSON.parse(localStorage.getItem('pb.features') || '{"fixed":true}');
let last = null;
let shown = [];
let busy = null;
let activeChip = localStorage.getItem('pb.chip') || 'all';

const NUM = ['surge_pct', 'days', 'drop_min', 'drop_max', 'min_days_after', 'max_days_after', 'vol_mult', 'vol_dry', 'obv_keep'];
const BOOL = ['obv_slope', 'keep_base'];

const PRESETS = {
  swing: {
    days: 15, surge_pct: 15, drop_min: 5, drop_max: 25, min_days_after: 2, max_days_after: 10,
    vol_mult: 2.0, vol_dry: 0.5, obv_keep: 0.7, obv_slope: false, keep_base: true,
  },
  wide: {
    days: 15, surge_pct: 12, drop_min: 3, drop_max: 30, min_days_after: 1, max_days_after: 10,
    vol_mult: 0, vol_dry: 0, obv_keep: 0, obv_slope: false, keep_base: true,
  },
};

function showStatus(msg, kind = '') {
  statusEl.hidden = !msg;
  statusEl.className = 'status ' + kind;
  statusEl.innerHTML = msg || '';
}

function updatePresetState() {
  const q = readForm();
  const match = (p) => p && NUM.every((k) => Number(q[k]) === Number(p[k])) && BOOL.every((k) => !!q[k] === !!p[k]);
  document.querySelectorAll('.presets button[data-preset]').forEach((b) => {
    const k = b.dataset.preset;
    const p = k === 'default' ? defaults : PRESETS[k];
    b.classList.toggle('on', !!match(p));
  });
}

function updateCondSummary() {
  const q = readForm();
  const parts = [];
  if (q.day) parts.push(q.day.slice(5));
  if (q.surge_pct) parts.push(`급등≥${q.surge_pct}%`);
  if (q.drop_min !== undefined || q.drop_max !== undefined) parts.push(`하락 ${q.drop_min ?? 0}~${q.drop_max ?? ''}%`);
  if (q.min_days_after !== undefined) parts.push(`${q.min_days_after}~${+q.max_days_after ? q.max_days_after : '∞'}일`);
  if (+q.vol_mult > 0) parts.push(`거래량${q.vol_mult}배`);
  if (+q.obv_keep > 0) parts.push(`OBV${Math.round(+q.obv_keep * 100)}%`);
  condSummary.textContent = parts.join(' · ');
  updatePresetState();
}

function fillForm(p) {
  for (const k of NUM) if (p[k] != null) form.elements[k].value = p[k];
  for (const k of BOOL) if (p[k] != null) form.elements[k].checked = !!p[k];
  updateCondSummary();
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

document.querySelectorAll('.presets button').forEach((b) => {
  b.onclick = () => {
    const k = b.dataset.preset;
    const p = k === 'default' ? defaults : PRESETS[k];
    if (p) fillForm(p);
    saveForm();
    toast(`'${b.textContent}' 조건 적용`);
  };
});

async function connect() {
  if (!Settings.ready) { openSettings(); showStatus('먼저 ⚙ 에서 토큰을 넣으세요.', 'warn'); return false; }
  restoreForm();
  try {
    const r = await api('/api/ping', { timeout: 20000 });
    defaults = r.defaults;
    features = r.features || features;
    localStorage.setItem('pb.defaults', JSON.stringify(defaults));
    localStorage.setItem('pb.features', JSON.stringify(features));
    restoreForm();
    if (!last) showStatus('');
    checkAlerts();
    return true;
  } catch (e) {
    showStatus(esc(e.message), 'err');
    if (e.status === 401) openSettings();
    return false;
  }
}

// ★ 찜 종목 매수가 알림: 앱을 열 때·10분마다 찜 종목 시세를 받아 매수 구간 진입·1차 임박·손절선 이탈을 위에 보여 줌.
// 상태가 새로 바뀐 종목은 강조하고, 브라우저 알림을 켜 두면 알림도 띄움.
const alertsEl = document.getElementById('alerts');
const ALERT_TXT = { zone: ['zone', '매수 구간'], near: ['wait', '1차 임박'], deep: ['deep', '2차 아래'], broken: ['broken', '손절선 이탈'] };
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
  const p = last ? last.params : (defaults || {});
  const prev = JSON.parse(localStorage.getItem('pb.alertState') || '{}');
  const rows = [];
  let i = 0;
  async function worker() {
    while (i < codes.length) {
      const code = codes[i++];
      const m = meta[code] || {};
      const q = new URLSearchParams({ count: 60 });
      if (m.name) q.set('name', m.name);
      if (m.surge_day) q.set('surge_day', m.surge_day);
      for (const k of ['surge_pct', 'days', 'drop_min', 'drop_max']) if (p[k] != null) q.set(k, p[k]);
      try {
        const d = await api(`/api/chart/${encodeURIComponent(code)}?${q}`, { timeout: 30000 });
        const b = d.pullback && d.pullback.buy;
        rows.push({ code, name: d.name || m.name || code, surge_day: d.pullback ? d.pullback.surge_day : '', close: d.pullback ? d.pullback.close : null, b, kind: alertKind(b) });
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
  alertsEl.innerHTML = `<div class="alerts-head">★ 찜 알림 <span class="muted" style="font-weight:400">${total}종목 확인 · ${new Date().toTimeString().slice(0, 5)}</span>
      <span class="sp"></span>
      ${canAsk ? '<button type="button" class="ghost small" data-al="perm">🔔 알림 켜기</button>' : ''}
      <button type="button" class="ghost small" data-al="again" title="다시 확인">↻</button></div>` +
    (alertRows.length ? '<ul>' + alertRows.map((r, k) => {
      const [cls, label] = ALERT_TXT[r.kind];
      return `<li class="${r.fresh ? 'fresh' : ''}" data-al-i="${k}"><span class="bstat ${cls}">${label}</span>` +
        `<span class="nm">${esc(r.name)}</span>${r.fresh ? '<span class="new-badge">새 알림</span>' : ''}` +
        `<span class="px">현재 ${fmt.won(r.close)} · 1차 ${fmt.won(r.b.buy1)}</span></li>`;
    }).join('') + '</ul>' : '<div class="none">지금은 매수 구간·1차 임박·손절선 이탈인 찜 종목이 없습니다.</div>');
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
  if (r) openChart({ code: r.code, name: r.name, surge_day: r.surge_day });
});
// 화면을 켜 둔 동안 10분마다 다시 확인 (평일 장중 09:00~15:40 KST)
setInterval(() => {
  const k = new Date(Date.now() + 9 * 3600e3);
  const hm = k.getUTCHours() * 100 + k.getUTCMinutes();
  if (document.visibilityState === 'visible' && k.getUTCDay() % 6 !== 0 && hm >= 900 && hm <= 1540) checkAlerts();
}, 10 * 60 * 1000);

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
    Hist.save(last);
    ResultList.set(last.items, last.params);
    filterEl.value = '';
    activeChip = 'all';
    localStorage.setItem('pb.chip', 'all');
    if (last.items.length && window.innerWidth < 700) condBox.open = false;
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

function buyRank(x) {
  const b = x.buy;
  if (!b) return 9999;
  if (b.state === 'zone') return -100;
  if (b.state === 'wait') return b.gap_b1 ?? 50;
  if (b.state === 'deep') return 500 + Math.abs(b.gap_b1 ?? 0);
  return 900;
}

const SORTS = {
  rank: (a, b) => (a.rank ?? 9999) - (b.rank ?? 9999) || (b.score ?? -1) - (a.score ?? -1),
  recent: (a, b) => (b.surge_day > a.surge_day ? 1 : b.surge_day < a.surge_day ? -1 : b.pct - a.pct),
  buy_near: (a, b) => buyRank(a) - buyRank(b) || (a.rank ?? 9999) - (b.rank ?? 9999),
  pct: (a, b) => b.pct - a.pct,
  drop: (a, b) => b.drop - a.drop,
  drop_asc: (a, b) => a.drop - b.drop,
  vol: (a, b) => (b.vol_mult ?? -1) - (a.vol_mult ?? -1),
  obv: (a, b) => (b.obv_keep ?? -1) - (a.obv_keep ?? -1),
};
sortEl.value = localStorage.getItem('pb.sort2') || 'rank';
if (!SORTS[sortEl.value]) sortEl.value = 'rank';

function rankBadge(x) {
  if (!x.rank) return '';
  const cls = x.rank === 1 ? 'r1' : x.rank === 2 ? 'r2' : x.rank === 3 ? 'r3' : 'rn';
  const label = x.rank <= 3 ? `${x.rank}순위` : `${x.rank}위`;
  const parts = x.score_parts ? `매수 ${x.score_parts.buy}/30 · 거래량 ${x.score_parts.vol}/25 · OBV ${x.score_parts.obv}/25 · 기타 ${x.score_parts.etc}/20` : '';
  const sc = x.score != null ? ` <small>${x.score}점</small>` : '';
  return `<span class="rk ${cls}" title="${esc(parts)}">${x.rank === 1 ? '★ ' : ''}${label}${sc}</span>`;
}

function buyBadge(b) {
  if (!b) return '';
  if (b.state === 'zone') return `<span class="bstat zone">매수 구간 · 1차 ${fmt.won(b.buy1)}</span>`;
  if (b.state === 'wait') return `<span class="bstat wait">1차 ${fmt.won(b.buy1)}${b.gap_b1 != null ? ` · ${b.gap_b1}% 더 내려오면` : ''}</span>`;
  if (b.state === 'deep') return `<span class="bstat deep">2차 아래 · 손절 ${fmt.won(b.stop)}</span>`;
  return `<span class="bstat broken">손절선 이탈</span>`;
}

// 날짜별 조회 결과 종목 (최근 10일). 바로 전 조회일 목록에 없던 종목 = 새로 나온 종목
const Hist = {
  all() { try { return JSON.parse(localStorage.getItem('pb.hist') || '{}') || {}; } catch (_) { return {}; } },
  save(r) {
    if (!r || !r.day) return;
    const h = this.all();
    h[r.day] = r.items.map((x) => x.code);
    const keep = Object.keys(h).sort().slice(-10);
    localStorage.setItem('pb.hist', JSON.stringify(Object.fromEntries(keep.map((d) => [d, h[d]]))));
  },
  // { prevDay, codes:Set } 또는 null (비교할 이전 날짜가 없으면)
  newOf(r) {
    const h = this.all();
    const prev = Object.keys(h).filter((d) => d < r.day).sort().pop();
    if (!prev) return null;
    const old = new Set(h[prev]);
    return { prevDay: prev, codes: new Set(r.items.map((x) => x.code).filter((c) => !old.has(c))) };
  },
};

function hasReason(x, re) { return (x.reasons || []).some((t) => re.test(t)); }

function renderChips(items, seen, stars, fresh) {
  const defs = [
    ['all', '전체', () => true],
    ['buy', '매수구간', (x) => x.buy && (x.buy.state === 'zone' || (x.buy.state === 'wait' && x.buy.gap_b1 <= 3))],
    ...(fresh ? [['new', '🆕 새로', (x) => fresh.codes.has(x.code)]] : []),
    ['star', '★ 찜', (x) => stars.has(x.code)],
    ['unseen', '안 봄', (x) => !seen.has(x.code)],
    ['KOSPI', 'KOSPI', (x) => x.market === 'KOSPI'],
    ['KOSDAQ', 'KOSDAQ', (x) => x.market === 'KOSDAQ'],
  ];
  chipsEl.hidden = !items.length;
  chipsEl.innerHTML = defs.map(([k, label, fn]) => {
    const n = items.filter(fn).length;
    return `<button type="button" class="chip${activeChip === k ? ' on' : ''}" data-chip="${k}">${label} <b>${n}</b></button>`;
  }).join('');
  return Object.fromEntries(defs.map(([k, , fn]) => [k, fn]));
}

function render() {
  const r = last;
  if (!r) return;
  const notes = r.filter_notes && r.filter_notes.length ? ` · 제외: ${esc(r.filter_notes.join(', '))}` : '';
  const fr = Hist.newOf(r);
  const newTxt = fr ? ` · <span title="${esc(fr.prevDay)} 조회와 비교">새로 <b>${fr.codes.size}</b></span>` : '';
  showStatus(`<b>${esc(r.day)}</b> 기준 <b>${r.items.length}</b>종목${newTxt}${notes}` +
    ` <span class="muted">(${r.cached ? '방금 조회 결과' : r.seconds + '초'})</span>` +
    ` <span class="status-acts"><button type="button" class="ghost small" data-act="cond">조건 바꾸기</button>` +
    `<button type="button" class="ghost small" data-act="again">↻ 다시 조회</button></span>`);
  tools.hidden = !r.items.length;
  if (!r.items.length) {
    chipsEl.hidden = true;
    shown = [];
    results.innerHTML = '<p class="empty">조건에 맞는 종목이 없습니다. 프리셋(스윙 여유·넓게 보기)으로 조건을 넓혀 보세요.</p>';
    return;
  }
  const seen = Seen.all();
  const stars = Stars.all();
  const memos = Memos.all();
  const fresh = Hist.newOf(r);
  const chipFns = renderChips(r.items, seen, stars, fresh);
  const chipFn = chipFns[activeChip] || chipFns.all;

  const rawF = filterEl.value.trim();
  const btnClear = document.getElementById('btnFilterClear');
  if (btnClear) btnClear.hidden = !filterEl.value;
  const f = rawF.toLowerCase();
  shown = r.items.filter((x) => chipFn(x) && (!f || (x.name || '').toLowerCase().includes(f) ||
    x.code.includes(f) || (memos[x.code] || '').toLowerCase().includes(f)));
  shown.sort(SORTS[sortEl.value] || SORTS.rank);
  ResultList.set(shown, r.params);

  const anySeen = r.items.some((x) => seen.has(x.code));
  document.getElementById('btnClearSeen').hidden = !anySeen;

  const fixBtn = document.getElementById('btnFixAll');
  fixBtn.hidden = !features.fixed || !shown.length;
  const starredShown = shown.filter((x) => stars.has(x.code));
  if (starredShown.length && activeChip !== 'star') {
    fixBtn.textContent = `★ 찜 ${starredShown.length}개 등록`;
    fixBtn.onclick = () => addFixed(starredShown);
  } else {
    fixBtn.textContent = `표시 ${shown.length}개 관심종목`;
    fixBtn.onclick = () => addFixed(shown);
  }

  if (!shown.length) {
    const isCode = /^[0-9A-Za-z]{6}$/.test(rawF);
    results.innerHTML = `<p class="empty">찾는 종목이 없습니다.` +
      (isCode ? ` <button type="button" class="primary small" id="btnDirectCode">${esc(rawF.toUpperCase())} 차트 바로 열기</button>` : '') +
      `</p>`;
    const dc = document.getElementById('btnDirectCode');
    if (dc) dc.onclick = () => openChart({ code: rawF.toUpperCase(), name: '', surge_day: '' });
    return;
  }

  const heroTop = sortEl.value === 'rank' && shown[0] && shown[0].rank === 1;
  results.innerHTML = '<div class="cards">' + shown.map((x, i) => {
    const isStar = stars.has(x.code);
    const memo = memos[x.code] || '';
    const isFirst = heroTop && i === 0;
    const reasons = x.reasons && x.reasons.length ? `<div class="reasons">${x.reasons.map((t) => `<span>✓ ${esc(t)}</span>`).join('')}</div>` : '';
    return `
    <article class="card${seen.has(x.code) ? ' seen' : ''}${isStar ? ' starred' : ''}${isFirst ? ' top1' : ''}" data-i="${i}" tabindex="0" role="button">
      <div class="top">
        <span class="top-l">
          ${rankBadge(x)}
          <span class="name">${esc(x.name || x.code)}</span>
          ${fresh && fresh.codes.has(x.code) ? `<span class="new-badge" title="${esc(fresh.prevDay)} 조회 결과에 없던 종목">NEW</span>` : ''}
        </span>
        <span class="top-r">
          <span class="code">${esc(x.code)} · ${esc(x.market)}</span>
          <button type="button" class="star${isStar ? ' on' : ''}" data-star="${esc(x.code)}" aria-label="찜" title="찜">${isStar ? '★' : '☆'}</button>
        </span>
      </div>
      <div class="price">
        <span class="close">${fmt.won(x.close)}</span>
        <span class="drop">고가 ${fmt.won(x.high)} 대비 <b>-${x.drop}%</b></span>
      </div>
      ${x.buy ? `<div class="buy-row">${buyBadge(x.buy)}<span class="buy-r">${x.buy.rr ? `<span class="rr">손익비 1:${x.buy.rr}</span>` : ''}<button type="button" class="split-copy" data-split="${i}" title="종목명·코드·현재가·3분할 매수가 복사 후 공유">📤 3분할</button></span></div>` : ''}
      ${reasons}
      <div class="meta">
        <span class="tag surge">급등 ${fmt.md(x.surge_day)} ${fmt.pct(x.pct)}</span>
        <span class="tag">${x.after}일 경과</span>
        ${x.vol_mult != null && !hasReason(x, /거래량.*배/) ? `<span class="tag">거래량 ${x.vol_mult}배</span>` : ''}
        ${x.vol_dry != null && !hasReason(x, /건조/) ? `<span class="tag">조정 ${x.vol_dry}%</span>` : ''}
        ${x.obv_keep != null && !hasReason(x, /OBV.*유지/) ? `<span class="tag obv">OBV ${x.obv_keep}%</span>` : ''}
      </div>
      ${memo ? `<div class="card-memo">📝 ${esc(memo)}</div>` : ''}
    </article>`;
  }).join('') + '</div>';
}

statusEl.addEventListener('click', (e) => {
  const b = e.target.closest('button[data-act]');
  if (!b) return;
  if (b.dataset.act === 'again') search();
  else if (b.dataset.act === 'cond') {
    condBox.open = true;
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }
});

chipsEl.addEventListener('click', (e) => {
  const b = e.target.closest('button[data-chip]');
  if (!b) return;
  activeChip = b.dataset.chip;
  localStorage.setItem('pb.chip', activeChip);
  render();
});

filterEl.addEventListener('input', render);
document.getElementById('btnFilterClear').onclick = () => {
  filterEl.value = '';
  render();
  filterEl.focus();
};
filterEl.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') {
    if (filterEl.value) { filterEl.value = ''; render(); }
    else filterEl.blur();
  }
});
document.addEventListener('keydown', (e) => {
  if (e.key !== '/' || e.ctrlKey || e.metaKey || e.altKey) return;
  if (document.querySelector('dialog[open]')) return;
  const tag = (e.target && e.target.tagName) || '';
  if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
  if (tools.hidden) return;
  e.preventDefault();
  filterEl.focus();
  filterEl.select();
});
const btnTop = document.getElementById('btnTop');
window.addEventListener('scroll', () => { btnTop.hidden = window.scrollY < 320; }, { passive: true });
btnTop.onclick = () => window.scrollTo({ top: 0, behavior: 'smooth' });
sortEl.addEventListener('change', () => { localStorage.setItem('pb.sort2', sortEl.value); render(); });

document.getElementById('btnCopy').onclick = async () => {
  if (!shown.length) return;
  const text = shown.map((x) => `${x.code}:${x.name || ''}`).join(' ');
  const ok = await copyText(text);
  toast(ok ? `${shown.length}종목 복사 완료 (코드:종목명)` : '복사에 실패했습니다');
};

document.getElementById('btnClearSeen').onclick = () => {
  Seen.clear();
  render();
  toast('본 종목 표시를 초기화했습니다');
};

async function addFixed(items) {
  if (!items.length) return;
  if (!confirm(`${items.length}종목을 관심종목(매일 알림 판정)에 등록할까요?`)) return;
  try {
    const r = await api('/api/fixed', { method: 'POST', body: JSON.stringify({ items: items.map((x) => ({ code: x.code, name: x.name })) }) });
    toast(`관심종목 새로 ${r.added}개 등록 (기존 ${r.existing}개)`);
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
    const w = window.open(url, 'pb_chart', 'width=1100,height=780,menubar=no,toolbar=no');
    if (w) { w.focus(); render(); return; }
  }
  location.href = url;
}

results.addEventListener('click', (e) => {
  const cb = e.target.closest('button[data-split]');
  if (cb) {
    e.stopPropagation();
    const x = shown[+cb.dataset.split];
    if (x) copySplit(x.name, x.code, x.close, x.buy);
    return;
  }
  const sb = e.target.closest('button[data-star]');
  if (sb) {
    e.stopPropagation();
    const it = shown.find((x) => x.code === sb.dataset.star);
    const on = Stars.toggle(sb.dataset.star, it ? { name: it.name, surge_day: it.surge_day } : null);
    if (on) checkAlerts();
    render();
    toast(on ? '★ 찜에 추가했습니다' : '찜에서 뺐습니다', 1400);
    return;
  }
  const card = e.target.closest('.card');
  if (card && shown[+card.dataset.i]) openChart(shown[+card.dataset.i]);
});
results.addEventListener('keydown', (e) => {
  if (e.target.closest('button')) return;
  const card = e.target.closest('.card');
  if (card && e.key === 'Enter' && shown[+card.dataset.i]) openChart(shown[+card.dataset.i]);
});

// 차트 창에서 본 종목·찜·메모 바뀐 것 바로 반영 (PC 별도 창)
window.addEventListener('storage', (e) => {
  if ((e.key === 'pb.seen' || e.key === 'pb.stars' || e.key === 'pb.memos') && last) render();
});

// 종목 차트 바로 열기 다이얼로그
document.getElementById('btnJump').onclick = () => {
  if (!Settings.ready) { openSettings(); return; }
  const inp = dlgJump.querySelector('[name=code]');
  inp.value = '';
  dlgJump.showModal();
  setTimeout(() => inp.focus(), 50);
};
document.getElementById('jumpForm').addEventListener('submit', (e) => {
  if (e.submitter && e.submitter.value === 'cancel') return;
  const raw = dlgJump.querySelector('[name=code]').value.trim().toUpperCase();
  if (!/^[0-9A-Z]{6}$/.test(raw)) {
    e.preventDefault();
    toast('종목코드 6자리를 입력하세요 (예: 005930)');
    return;
  }
  dlgJump.close();
  openChart({ code: raw, name: '', surge_day: '' });
});

function openSettings() {
  dlg.querySelector('[name=server]').value = Settings.server;
  dlg.querySelector('[name=token]').value = Settings.token;
  document.getElementById('testMsg').textContent = '';
  if (!dlg.open) dlg.showModal();
}

document.getElementById('btnSettings').onclick = openSettings;
const btnTheme = document.getElementById('btnTheme');
const themeIcon = () => { btnTheme.textContent = Theme.get() === 'light' ? '🌙' : '☀'; };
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
document.getElementById('btnReset').onclick = () => {
  if (defaults) fillForm(defaults);
  form.elements.day.value = '';
  localStorage.removeItem('pb.form');
  updateCondSummary();
  toast('기본값으로 되돌렸습니다');
};
document.getElementById('btnCancel').onclick = () => busy && busy.abort();
form.addEventListener('submit', search);

const cachedResult = sessionStorage.getItem('pb.last');
window.addEventListener('pagehide', () => { if (last) sessionStorage.setItem('pb.last', JSON.stringify(last)); });
if (cachedResult) {
  try {
    last = JSON.parse(cachedResult);
    restoreForm();
    if (last && last.items && last.items.length && window.innerWidth < 700) condBox.open = false;
    render();
  } catch (_) { last = null; }
}
if (!last) {
  results.innerHTML = `<div class="guide">
    <b>이렇게 쓰세요</b>
    <ol>
      <li>위에서 <b>단타 기본 · 스윙 여유 · 넓게 보기</b> 중 하나를 고르고 <b>눌림목 조회</b>를 누릅니다.</li>
      <li>추천 순위가 높은 종목부터 카드로 나옵니다. <span class="bstat zone">매수 구간</span>이면 지금 1차~2차 매수가 사이입니다.</li>
      <li>카드를 누르면 캔들·거래량·OBV 차트가 열립니다. 차트 위쪽을 좌우로 밀면 이전·다음 종목으로 넘어갑니다.</li>
      <li>☆ 를 눌러 찜하면, 앱을 열 때마다 찜 종목이 <b>매수 구간·1차 임박·손절선 이탈</b>인지 위에 알려 줍니다. <b>📤 3분할</b>로 매수가를 복사·공유합니다.</li>
      <li>전날 조회에 없던 종목은 <span class="new-badge">NEW</span> 로 표시됩니다. 오른쪽 위 ☀ 로 밝은 화면으로 바꿀 수 있습니다.</li>
    </ol>
  </div>`;
}
window.addEventListener('pageshow', (e) => { if (e.persisted && last) render(); });
connect();
