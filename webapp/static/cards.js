// 보여주기: 종목 카드 목록, 거르는 단추, 정렬.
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
  first_day: (a, b) => {
    const da = pickDayOf(a) || '', db = pickDayOf(b) || '';
    return db > da ? 1 : db < da ? -1 : (a.rank ?? 9999) - (b.rank ?? 9999);
  },
  first_day_asc: (a, b) => {
    const da = pickDayOf(a) || '9999-99-99', db = pickDayOf(b) || '9999-99-99';
    return da > db ? 1 : da < db ? -1 : (a.rank ?? 9999) - (b.rank ?? 9999);
  },
  buy_near: (a, b) => buyRank(a) - buyRank(b) || (a.rank ?? 9999) - (b.rank ?? 9999),
  pct: (a, b) => (b.pct ?? -999) - (a.pct ?? -999),
  pct_asc: (a, b) => (a.pct ?? 999) - (b.pct ?? 999),
  drop: (a, b) => b.drop - a.drop,
  drop_asc: (a, b) => a.drop - b.drop,
  vol: (a, b) => (b.vol_mult ?? -1) - (a.vol_mult ?? -1),
  obv: (a, b) => (b.obv_keep ?? -1) - (a.obv_keep ?? -1),
  hold: (a, b) => b.hold - a.hold || a.rank - b.rank,
  hold_asc: (a, b) => a.hold - b.hold || a.rank - b.rank,
  value: (a, b) => b.value - a.value,
};

function rankBadge(x) {
  if (!x.rank) return '';
  const cls = x.rank === 1 ? 'r1' : x.rank === 2 ? 'r2' : x.rank === 3 ? 'r3' : 'rn';
  const label = x.rank <= 3 ? `${x.rank}순위` : `${x.rank}위`;
  const sp = x.score_parts;
  const parts = sp && sp.hold != null ? `5일선 거리 ${sp.buy}/30 · 지지 ${sp.hold}/30 · OBV ${sp.obv}/20 · 거래량·20일선 ${sp.vol}/20`
    : sp ? `매수 ${x.score_parts.buy}/30 · 거래량 ${x.score_parts.vol}/25 · OBV ${x.score_parts.obv}/25 · 기타 ${x.score_parts.etc}/20` : '';
  const sc = x.score != null ? ` <small>${x.score}점</small>` : '';
  return `<span class="rk ${cls}" title="${esc(parts)}">${x.rank === 1 ? '★ ' : ''}${label}${sc}</span>`;
}

function buyBadge(b) {
  if (!b) return '';
  if (b.state === 'zone') return `<span class="bstat zone">매수 구간 · 1차 ${fmt.won(b.buy1)}</span>`;
  if (b.state === 'wait') return `<span class="bstat wait">기다리기 · ${b.gap_b1 != null ? `${b.gap_b1}% 더 내려오면 ` : ''}1차 ${fmt.won(b.buy1)}</span>`;
  if (b.state === 'deep') return `<span class="bstat deep">주의 · 3차 아래 · 손절 ${fmt.won(b.stop)}</span>`;
  return `<span class="bstat broken">근거 깨짐 · 손절 ${fmt.won(b.stop)}</span>`;
}

// 날짜별 조회 결과 종목 (최근 10일). 바로 전 조회일 목록에 없던 종목 = 새로 나온 종목
const Hist = {
  all() { try { return JSON.parse(localStorage.getItem('pb.hist' + M.key) || '{}') || {}; } catch (_) { return {}; } },
  save(r) {
    if (!r || !r.day) return;
    const h = this.all();
    h[r.day] = r.items.map((x) => x.code);
    const keep = Object.keys(h).sort().slice(-10);
    localStorage.setItem('pb.hist' + M.key, JSON.stringify(Object.fromEntries(keep.map((d) => [d, h[d]]))));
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

function ma5Tags(x) {
  return [
    hasReason(x, /지지$/) ? '' : ['zone', `${x.hold}일째 지지`],
    hasReason(x, /터치/) ? '' : ['', `터치 ${x.touch}번`],
    ['surge', `지지 기간 ${fmt.pct(x.gain)}`],
    ['', `거래대금 ${fmt.won(x.value)}억`],
    x.vol_ratio != null && !hasReason(x, /거래량/) ? ['', `거래량 ${x.vol_ratio}%`] : '',
    hasReason(x, /OBV/) ? '' : ['obv', `OBV ${x.obv_up ? '신호선 위' : '신호선 아래'}`],
  ].filter(Boolean).map(([c, s]) => `<span class="tag ${c}">${termText(s)}</span>`).join('');
}

// 간단히 보기(기본): 카드의 숫자 표시·시장 구분·목록 복사 버튼을 감추고, 추천 이유를 쉬운 말로
let detail = localStorage.getItem('pb.detail') === '1';
const btnDetail = document.getElementById('btnDetail');
function applyDetail() {
  btnDetail.textContent = detail ? '간단히' : '자세히';
  btnDetail.setAttribute('aria-pressed', detail);
  tools.classList.toggle('easy', !detail);
}
applyDetail();
btnDetail.onclick = () => {
  detail = !detail;
  localStorage.setItem('pb.detail', detail ? '1' : '0');
  applyDetail();
  render();
  renderTop3();
};
// 처음 추천한 날·발견가: 자동 조회 기록에 있으면 그 값, 없으면 빈 값
function firstDay(x) {
  if (x.first_day) return x.first_day;
  const d = ((daily && daily[mode] && daily[mode].items) || []).find((y) => y.code === x.code && (y.surge_day || '') === (x.surge_day || ''));
  return (d && d.first_day) || '';
}
function firstCloseOf(x) {
  if (x.first_close != null) return x.first_close;
  const d = ((daily && daily[mode] && daily[mode].items) || []).find((y) => y.code === x.code && (y.surge_day || '') === (x.surge_day || ''));
  return d && d.first_close != null ? d.first_close : null;
}
const pickDayOf = (x) => { const f = firstDay(x); return f && f < last.day ? f : last.day; };

function hasReason(x, re) { return (x.reasons || []).some((t) => re.test(t)); }

const nearBuy = (x) => !!x.buy && (x.buy.state === 'zone' || (x.buy.state === 'wait' && x.buy.gap_b1 <= 3));
function renderChips(items, seen, stars, fresh) {
  const defs = [
    ['all', '전체', () => true],
    ['buy', '매수구간', nearBuy],
    ['wait', '기다리기', (x) => x.buy && x.buy.state === 'wait' && !nearBuy(x)],
    ...(fresh ? [['new', '🆕 새로', (x) => fresh.codes.has(x.code)]] : []),
    ['star', '★ 찜', (x) => stars.has(x.code)],
    ['unseen', '안 봄', (x) => !seen.has(x.code)],
    ['KOSPI', '코스피', (x) => x.market === 'KOSPI'],
    ['KOSDAQ', '코스닥', (x) => x.market === 'KOSDAQ'],
  ];
  if (!defs.some(([k]) => k === activeChip)) activeChip = 'all';
  chipsEl.hidden = !items.length;
  chipsEl.innerHTML = defs.map(([k, label, fn]) => {
    const n = items.filter(fn).length;
    if (!detail && !n && k !== activeChip) return '';
    return `<button type="button" class="chip${activeChip === k ? ' on' : ''}" data-chip="${k}">${label} <b>${n}</b></button>`;
  }).join('');
  return Object.fromEntries(defs.map(([k, , fn]) => [k, fn]));
}

function render() {
  const r = last;
  if (!r) return;
  const notes = r.filter_notes && r.filter_notes.length ? ` · 제외: ${esc(r.filter_notes.join(', '))}` : '';
  const items = r.items.filter((x) => riskOk(x, riskCap)), hid = r.items.length - items.length;
  const how = r.auto ? '장 마감 자동 조회 · 기본 조건' : !detail ? '' : r.cached ? '방금 조회 결과' : r.seconds + '초';
  const fr = Hist.newOf(r);
  const newTxt = fr ? ` · <span title="${esc(fr.prevDay)} 조회와 비교">새로 <b>${fr.codes.size}</b></span>` : '';
  const st = staleStatus(r);
  const checkedBar = st ? `<div class="checked-bar${st.stale ? ' stale' : ''}">` +
    `<span>${st.stale ? '⚠️ 오래된 정보 · ' : '🕒 '}가격 마지막 확인 <b>${esc(st.atText)}</b>${st.ageText ? ` <small>(${esc(st.ageText)})</small>` : ''}</span>` +
    (st.stale ? `<button type="button" class="ghost small" data-act="again">↻ 최신 가격 확인</button>` : '') +
    `</div>` : '';
  showStatus(checkedBar +
    `<b>${fmt.md(r.day)}</b> 기준 <b>${r.items.length}</b>종목${newTxt}${detail ? notes : ''}` +
    (hid && items.length ? ` · <button type="button" class="link" data-act="risk">위험해서 감춘 ${hid}종목 보기</button>` : '') +
    (how ? ` <span class="muted">(${how})</span>` : '') +
    ` <span class="status-acts">${detail ? '<button type="button" class="ghost small" data-act="cond">조건 바꾸기</button>' : ''}` +
    `<button type="button" class="ghost small" data-act="again">↻ 다시 조회</button></span>` +
    (r.provisional ? `<div class="provisional"><b>장중 잠정</b> 오늘 거래량이 아직 다 쌓이지 않아, 장이 끝나면 빠지는 종목이 있을 수 있어요.` +
      ` <button type="button" class="ghost small" data-act="prev">직전 거래일 마감으로 보기</button></div>` : ''));
  renderDaily();
  tools.hidden = !r.items.length;
  if (!r.items.length) {
    chipsEl.hidden = true;
    shown = [];
    const wide = M.num.every((k) => Number((r.params || {})[k]) === Number(M.presets.wide[k]));      // 이미 넓게 찾았으면 다른 검색기로
    const none = mode === 'ma5' ? '이날은 5일선을 지키며 천천히 오르는 종목이 없었어요.' : '이날은 크게 오른 뒤 쉬고 있는 종목이 없었어요.';
    results.innerHTML = wide ? emptyBox(`${none} 조건을 넓혀도 나오지 않았어요.`, mode === 'ma5' ? '눌림목 보기' : '5일선 지지 보기', 'mode')
      : emptyBox(`${none} 고장이 아니라 조건에 맞는 종목이 없는 날이에요.`, '조건을 넓혀 다시 찾기', 'wide');
    return;
  }
  if (!items.length) {
    chipsEl.hidden = tools.hidden = true;
    shown = [];
    results.innerHTML = emptyBox(`찾은 ${hid}종목이 모두 고른 위험(${RISKS[riskCap]})보다 위험해서 감췄어요.`, '위험한 종목도 보기', 'risk');
    return;
  }
  const seen = Seen.all();
  const stars = Stars.all();
  const memos = Memos.all();
  const fresh = Hist.newOf(r);
  const chipFns = renderChips(items, seen, stars, fresh);
  const chipFn = chipFns[activeChip] || chipFns.all;

  const rawF = filterEl.value.trim();
  const btnClear = document.getElementById('btnFilterClear');
  if (btnClear) btnClear.hidden = !filterEl.value;
  const f = rawF.toLowerCase();
  shown = items.filter((x) => chipFn(x) && (!f || (x.name || '').toLowerCase().includes(f) ||
    x.code.includes(f) || (memos[x.code] || '').toLowerCase().includes(f)));
  shown.sort(SORTS[sortEl.value] || SORTS.rank);
  ResultList.set(shown.map((x) => ({ ...x, pick_day: pickDayOf(x) })), r.params);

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
    results.innerHTML = rawF ? emptyBox(`추천 목록에 '${esc(rawF)}' 종목이 없어요. 조건에 맞지 않아 빠졌을 수 있어요.`, '이 종목 직접 확인하기', 'direct')
      : emptyBox('이 단추에 맞는 종목이 지금은 없어요.', '전체 보기', 'all');
    return;
  }

  const isMa5 = mode === 'ma5';
  const [patName, patDesc, patKey] = patternBrief(mode);
  const heroTop = sortEl.value === 'rank' && shown[0] && shown[0].rank === 1;
  results.innerHTML = '<div class="cards">' + shown.map((x, i) => {
    const isStar = stars.has(x.code);
    const isSeen = seen.has(x.code);
    const memo = memos[x.code] || '';
    const isFirst = heroTop && i === 0;
    const fDay = firstDay(x);
    const fClose = firstCloseOf(x);
    const pd = priceDiff(fClose, x.close);
    const pctCls = x.pct > 0 ? 'up' : x.pct < 0 ? 'down' : '';
    const why = reasonLine(x, !detail);
    // 토스증권 스타일: 1줄 = 순위·이름·새 추천 · 현재가·등락률 / 2줄 = 추천 이유 한 줄
    const off = isStar && Stars.muted(x.code);
    const top = `<div class="top toss-top">
        <span class="top-l">
          ${rankBadge(x)}
          <span class="name">${esc(nameOf(x))}</span>
          ${!isSeen ? '<span class="new-badge fresh-badge">새 추천</span>' : ''}
        </span>
        <span class="top-r toss-px">
          <span class="close">${fmt.won(x.close)}원</span>
          ${x.pct != null ? `<span class="chg ${pctCls}">${fmt.pct(x.pct)}</span>` : ''}
          ${isStar ? `<button type="button" class="bell" data-bell="${esc(x.code)}" aria-pressed="${!off}" aria-label="이 종목 알림 ${off ? '켜기' : '끄기'}" title="이 종목 알림 ${off ? '켜기' : '끄기'}">${off ? '🔕' : '🔔'}</button>` : ''}
          <button type="button" class="star${isStar ? ' on' : ''}" data-star="${esc(x.code)}" aria-label="찜" title="찜">${isStar ? '★' : '☆'}</button>
        </span>
      </div>`;
    const whyLine = `<div class="pick-line">${why ? termText(why) : `<span class="term" role="button" tabindex="0" data-help="${patKey}">${patName}</span>: ${patDesc}`} · <span class="muted">${pickWhen(r, fDay)}</span></div>`;
    const diffLine = pd ? `<span class="diff-chip ${pd.diff > 0 ? 'up' : pd.diff < 0 ? 'down' : ''}">발견 ${fmt.won(fClose)} → 현재 ${pd.diff >= 0 ? '+' : ''}${fmt.won(pd.diff)}원 (${fmt.pct(pd.pct)})</span>`
      : (fDay && fDay === r.day ? '<span class="diff-chip muted">오늘 발견 기준가</span>' : '');
    const risk = `<span class="risk ${riskOf(x)}" data-help="risk">위험 ${RISKS[riskOf(x)]}</span>`;
    const quickBtns = `<span class="quick-acts">` +
      `<button type="button" class="ghost small" data-copy-pick="${i}" title="종목 이름·현재가·추천 이유 복사">복사</button>` +
      `<button type="button" class="ghost small" data-memo-btn="${i}" title="짧은 메모 남기기">${memo ? '메모 수정' : '메모'}</button>` +
      `</span>`;
    const memoRow = memo ? `<div class="card-memo">📝 ${esc(memo)}</div>` : '';
    const attrs = `class="card${detail ? '' : ' easy'}${isSeen ? ' seen' : ''}${isStar ? ' starred' : ''}${isFirst ? ' top1' : ''}${Compare.on && Compare.has(x) ? ' cmp-on' : ''}" data-i="${i}" tabindex="0" role="button"`;
    // 간단히: 맨 위 한 줄(이름·현재가·등락률) → 바로 아래 추천 이유 → 매수 위치·발견가 대비·복사/메모
    if (!detail) {
      return `<article ${attrs}>${top}${whyLine}<div class="easy-row">${buyBadge(x.buy)}${risk}${diffLine}${sparkSvg(x.spark)}${quickBtns}</div>${memoRow}</article>`;
    }
    return `
    <article ${attrs}>
      ${top}${whyLine}
      <div class="price">
        <span class="term pat-tag" role="button" tabindex="0" data-help="${patKey}">${patName}</span>
        <span class="muted pat-desc">${patDesc}</span>
        ${diffLine}
        ${sparkSvg(x.spark)}
        <span class="drop">${isMa5 ? `5일선 ${fmt.won(x.ma5)} 대비 <b class="ma5">${fmt.pct(x.gap)}</b>`
    : `고가 ${fmt.won(x.high)} 대비 <b>-${x.drop}%</b>`}</span>
      </div>
      ${x.buy ? `<div class="buy-row">${buyBadge(x.buy)}${risk}<span class="buy-r">${x.buy.rr ? `<span class="rr" title="손익비 1:${x.buy.rr}">지금 사면 목표 +${x.buy.reward_pct}% · 손절 -${x.buy.risk_pct}% · ${termText('손익비')} 1:${x.buy.rr}</span>` : ''}<button type="button" class="split-copy" data-split="${i}" title="종목명·코드·현재가·3분할 매수가 복사 후 공유">📤 매수가 복사</button></span></div>` : ''}
      <div class="card-acts">${quickBtns}<button type="button" class="ghost small ana-btn" data-analyze="${esc(x.code)}" data-name="${esc(x.name || '')}">분석 <span class="muted">테마·뉴스·재무</span></button>
        ${x.buy && x.buy.state !== 'broken' ? `<button type="button" class="ghost small" data-size="${i}">몇 주 살까</button>` : ''}
        <button type="button" class="ghost small" data-paper="${i}">가상으로 담기</button></div>
      <div class="meta">${isMa5 ? ma5Tags(x) : `
        <span class="tag">${esc(x.code)} · ${esc(x.market)}</span>
        <span class="tag surge">${termText('급등')} ${fmt.md(x.surge_day)} ${fmt.pct(x.pct)}</span>
        <span class="tag">${x.after}일 경과</span>
        ${x.vol_mult != null && !hasReason(x, /거래량.*배/) ? `<span class="tag">${termText('거래량')} ${x.vol_mult}배</span>` : ''}
        ${x.vol_dry != null && !hasReason(x, /건조/) ? `<span class="tag">조정 ${x.vol_dry}%</span>` : ''}
        ${x.obv_keep != null && !hasReason(x, /OBV.*유지/) ? `<span class="tag obv">${termText('OBV')} ${x.obv_keep}%</span>` : ''}`}
      </div>
      ${memoRow}
    </article>`;
  }).join('') + '</div>' + riskNote();
}
// 빈 자리 단추
document.addEventListener('click', (e) => {
  const b = e.target.closest('[data-empty]');
  if (!b) return;
  const act = b.dataset.empty, q = filterEl.value.trim();
  if (act === 'wide') { fillForm(M.presets.wide); search(); }
  else if (act === 'mode') setMode(mode === 'ma5' ? 'pb' : 'ma5');
  else if (act === 'risk') setRisk('high');
  else if (act === 'all') { activeChip = 'all'; localStorage.setItem('pb.chip', 'all'); render(); }
  else if (act === 'search') search();
  else if (act === 'direct') { checkEl.q.value = q; checkStock(q); showView('check'); window.scrollTo(0, 0); }
  else if (act === 'find') { showView('find'); window.scrollTo(0, 0); }
});

statusEl.addEventListener('click', (e) => {
  const b = e.target.closest('button[data-act]');
  if (!b) return;
  if (b.dataset.act === 'again') search();
  else if (b.dataset.act === 'risk') setRisk('high');
  else if (b.dataset.act === 'prev') { form.elements.day.value = prevWeekdayKST(todayKST()); updateCondSummary(); search(); }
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
  if (tools.hidden || view !== 'find' || !filterEl.offsetParent) return;
  e.preventDefault();
  filterEl.focus();
  filterEl.select();
});
const btnTop = document.getElementById('btnTop');
window.addEventListener('scroll', () => { btnTop.hidden = window.scrollY < 320; }, { passive: true });
btnTop.onclick = () => window.scrollTo({ top: 0, behavior: 'smooth' });
sortEl.addEventListener('change', () => { localStorage.setItem('pb.sort2' + M.key, sortEl.value); render(); });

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

function openChart(x, m = mode, top3 = false) {
  const p = (lastBy.pb && lastBy.pb.params) || {};
  Seen.add(x.code);
  const q = new URLSearchParams({ code: x.code, name: x.name || '', surge_day: x.surge_day || '',
    surge_pct: p.surge_pct ?? '', days: p.days ?? '', drop_min: p.drop_min ?? '', drop_max: p.drop_max ?? '' });
  if (m === 'ma5') q.set('mode', 'ma5');
  if (x.pick_day) q.set('pick_day', x.pick_day);
  if (x.focus) q.set('focus', 'pattern');
  if (top3) q.set('top3', x.code);      // 일지에 적을 때 산 이유로 '오늘의 3종목' 이 골라지게
  const url = 'chart.html?' + q;
  const wide = window.matchMedia('(min-width: 900px) and (pointer: fine)').matches;
  if (!IN_APP && wide) {
    const w = window.open(url, 'pb_chart', 'width=1100,height=780,menubar=no,toolbar=no');
    if (w) { w.focus(); render(); return; }
  }
  location.href = url;
}

results.addEventListener('click', (e) => {
  const cp = e.target.closest('button[data-copy-pick]');
  if (cp) {
    e.stopPropagation();
    const x = shown[+cp.dataset.copyPick];
    if (x) {
      copyText(pickCopyText({ ...x, first_close: firstCloseOf(x) }, !detail)).then((ok) => {
        toast(ok ? `${nameOf(x)} 이름·현재가·추천 이유 복사됨` : '복사 실패', 1800);
      });
    }
    return;
  }
  const mb = e.target.closest('button[data-memo-btn]');
  if (mb) {
    e.stopPropagation();
    const x = shown[+mb.dataset.memoBtn];
    if (!x) return;
    const prev = Memos.get(x.code);
    const next = prompt(`${nameOf(x)} 짧은 메모 (비우면 삭제)`, prev);
    if (next === null) return;
    Memos.set(x.code, next);
    render();
    toast(next.trim() ? '메모를 저장했습니다' : '메모를 지웠습니다', 1500);
    return;
  }
  const cb = e.target.closest('button[data-split]');
  if (cb) {
    e.stopPropagation();
    const x = shown[+cb.dataset.split];
    if (x) copySplit(x.name, x.code, x.close, x.buy);
    return;
  }
  const zb = e.target.closest('button[data-size]');
  if (zb) { Size.open({ ...shown[+zb.dataset.size], mode }); return; }
  const pb = e.target.closest('button[data-paper]');
  if (pb) { const x = shown[+pb.dataset.paper]; Journal.paper({ ...x, mode, pick_day: pickDayOf(x) }); return; }
  const bell = e.target.closest('button[data-bell]');
  if (bell) { setMute(bell.dataset.bell, !Stars.muted(bell.dataset.bell)); return; }
  const sb = e.target.closest('button[data-star]');
  if (sb) {
    e.stopPropagation();
    const it = shown.find((x) => x.code === sb.dataset.star);
    const on = Stars.toggle(sb.dataset.star, it ? { name: it.name, surge_day: it.surge_day || '', mode } : null);
    if (on) checkAlerts(); else renderAlerts();
    render();
    toast(on ? '★ 찜에 추가했습니다' : '찜에서 뺐습니다', 1400);
    return;
  }
  const card = e.target.closest('.card');
  if (card && shown[+card.dataset.i]) openCard(shown[+card.dataset.i]);
});
function openCard(x) {
  if (Compare.on) Compare.pick(x); else openChart({ ...x, pick_day: pickDayOf(x) });
}
results.addEventListener('keydown', (e) => {
  if (e.target.closest('button')) return;
  const card = e.target.closest('.card');
  if (card && e.key === 'Enter' && shown[+card.dataset.i]) openCard(shown[+card.dataset.i]);
});

// 차트 창에서 본 종목·찜·메모 바뀐 것 바로 반영 (PC 별도 창)
window.addEventListener('storage', (e) => {
  if ((e.key === 'pb.seen' || e.key === 'pb.stars' || e.key === 'pb.memos') && last) render();
  if (e.key === 'pb.stars') renderCheck();
});
