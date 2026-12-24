// [분석] 창 (목록·내 종목 확인·차트 화면 공통): 주목도 → 테마·트렌드 → 뉴스 → 재무 순서.
// data-analyze="코드" data-name="종목명" 이 붙은 버튼을 누르면 열림.
const ATT_TXT = {
  high: ['yes', '주목받는 종목이에요'], mid: ['warn', '조금 주목받고 있어요'],
  low: ['no', '지금은 주목이 적어요'], unknown: ['no', '자료가 모자라 판단하지 못했어요'],
};
const ANA_FAIL = '<p class="hint">자료를 받지 못했어요. 잠시 뒤 다시 눌러 보세요.</p>';

const Analysis = {
  dlg: null,
  seq: 0,
  build() {
    const d = document.createElement('dialog');
    d.className = 'help ana';
    d.setAttribute('aria-labelledby', 'anaTitle');
    d.innerHTML = '<div class="help-head"><h2 id="anaTitle"></h2><button type="button" class="icon" data-ana-close aria-label="분석 닫기">✕</button></div>' +
      '<nav class="help-tabs" aria-label="분석 목차">' +
      [['att', '주목도'], ['theme', '테마·트렌드'], ['news', '뉴스'], ['fin', '재무']].map(([k, t]) => `<button type="button" class="chip" data-ana-go="${k}">${t}</button>`).join('') +
      '</nav><div class="help-body" tabindex="-1" aria-live="polite"></div>';
    d.addEventListener('click', (e) => {
      if (e.target === d || e.target.closest('[data-ana-close]')) { d.close(); return; }
      const go = e.target.closest('[data-ana-go]');
      if (go) { const s = d.querySelector(`#ana-${go.dataset.anaGo}`); if (s) s.scrollIntoView({ block: 'start', behavior: 'smooth' }); return; }
      if (e.target.closest('[data-ana-retry]')) this.open(this.code, this.name);
    });
    d.addEventListener('close', () => { this.seq++; });
    document.body.appendChild(d);
    this.dlg = d;
  },
  async open(code, name) {
    if (!this.dlg) this.build();
    const d = this.dlg, body = d.querySelector('.help-body'), my = ++this.seq;
    this.code = code; this.name = name;
    d.querySelector('#anaTitle').textContent = `${name || code} 분석`;
    d.querySelector('.help-tabs').hidden = true;
    body.innerHTML = '<p class="check-msg"><span class="spin"></span> 테마, 뉴스, 재무를 모으는 중…</p>';
    if (!d.open) d.showModal();
    setTimeout(() => {
      const m = my === this.seq && body.querySelector('.spin');
      if (m) m.parentNode.insertAdjacentHTML('beforeend', '<br><small class="muted">테마별 종목 표를 처음 만들 때는 1분쯤 걸려요. 다음부터는 빨라요.</small>');
    }, 8000);
    try {
      const r = await api(`/api/analyze/${encodeURIComponent(code)}?` + new URLSearchParams({ name: name || '' }), { timeout: 120000 });
      if (my !== this.seq) return;
      d.querySelector('#anaTitle').textContent = `${r.name} 분석`;
      d.querySelector('.help-tabs').hidden = false;
      body.innerHTML = anaView(r);
      body.scrollTop = 0;
    } catch (e) {
      if (my === this.seq) body.innerHTML = `<p class="check-msg err">${esc(e.message)}</p><button type="button" class="ghost small" data-ana-retry>다시 분석</button>`;
    }
  },
};

const anaPct = (v) => (v == null ? '-' : `<b class="${v > 0 ? 'up' : v < 0 ? 'down' : ''}">${fmt.pct(v)}</b>`);
const anaUrl = (u) => (/^https:\/\//.test(u || '') ? esc(u) : '');
function anaConds(list) {
  return `<ul class="check-list">${list.map((c) => `<li class="${c.ok == null ? 'wait' : c.ok ? 'ok' : 'no'}"><i>${c.ok == null ? '…' : c.ok ? '✓' : '✗'}</i>` +
    `<span><b>${esc(c.name)}</b> ${esc(c.now)} <small class="muted">기준 ${esc(c.need)}</small></span></li>`).join('')}</ul>`;
}
function anaNews(items) {
  return `<ul class="ana-news">${items.map((n) => {
    const u = anaUrl(n.url), t = `<b>${esc(n.title)}</b><small class="muted">${esc([n.press, n.at].filter(Boolean).join(' · '))}</small>`;
    return `<li>${u ? `<a href="${u}" target="_blank" rel="noopener">${t}</a>` : t}</li>`;
  }).join('')}</ul>`;
}
function anaTheme(r) {
  const t = r.trend, th = r.themes;
  let h = '';
  if (t) {
    h += `<p><span class="bstat ${{ up: 'zone', down: 'broken', flat: 'wait' }[t.state]}">${{ up: '상승', down: '하락', flat: '횡보' }[t.state]}</span> ${esc(t.text)}</p>
      <div class="ana-nums"><span>1주 ${anaPct(t.d5)}</span><span>1달 ${anaPct(t.d20)}</span><span>3달 ${anaPct(t.d60)}</span></div>`;
  }
  const ind = r.industry;
  if (ind) h += `<p class="ana-ind">업종 <b>${esc(ind.name)}</b> 오늘 ${anaPct(ind.pct)}${ind.m1 != null ? ` · 1달 ${anaPct(ind.m1)}` : ''}</p>`;
  if (!th) return h + ANA_FAIL;
  if (!th.themes.length) return h + '<p class="hint">네이버 증권 테마에 들어 있지 않은 종목이에요.</p>';
  return h + `<ul class="ana-themes">${th.themes.map((x) => `<li><div class="ana-th"><b>${esc(x.name)}</b>${x.rank ? `<small class="muted">1주 상승 ${x.rank}위 / ${x.total}개</small>` : ''}</div>
      <div class="ana-nums"><span>오늘 ${anaPct(x.pct)}</span>${x.w1 != null ? `<span>1주 ${anaPct(x.w1)}</span>` : ''}${x.m1 != null ? `<span>1달 ${anaPct(x.m1)}</span>` : ''}</div>
      ${x.leaders && x.leaders.length ? `<p class="hint">오늘 많이 오른 종목: ${x.leaders.map((s) => `${esc(s.name)} ${fmt.pct(s.pct)}`).join(', ')}</p>` : ''}</li>`).join('')}</ul>${th.count > th.themes.length ? `<p class="hint">테마 ${th.count}개 가운데 최근 한 달 많이 오른 ${th.themes.length}개예요.</p>` : ''}`;
}
function anaFinance(f) {
  if (!f) return ANA_FAIL;
  const won = (v) => (v == null ? '-' : `<span class="${v < 0 ? 'down' : ''}">${fmt.won(v)}</span>`);
  const p1 = (v) => (v == null ? '-' : Number(v).toFixed(1) + '%');
  const rows = f.rows || [];
  const line = (label, k, fn) => (rows.some((r) => r[k] != null) ? `<tr><th scope="row">${label}</th>${rows.map((r) => `<td>${fn(r[k])}</td>`).join('')}</tr>` : '');
  return (f.facts.length ? `<div class="ana-facts">${f.facts.map((x) => `<span><small class="muted">${esc(x.name)}</small><b>${esc(x.value)}</b></span>`).join('')}</div>` : '') +
    (f.checks.length ? anaConds(f.checks) : '') +
    (rows.length ? `<div class="ana-scroll"><table class="ana-table"><thead><tr><th scope="col">억원</th>${rows.map((r) => `<th scope="col">${esc(r.title)}${r.est ? '<small>추정</small>' : ''}</th>`).join('')}</tr></thead><tbody>
      ${line('매출', 'sales', won)}${line('영업이익', 'op', won)}${line('순이익', 'net', won)}${line('영업이익률', 'opm', p1)}${line('ROE', 'roe', p1)}${line('부채비율', 'debt', p1)}</tbody></table></div>`
      : '<p class="hint">연간 실적 자료가 없어요. ETF나 새로 상장한 종목일 수 있어요.</p>');
}
function anaView(r) {
  const a = r.attention, [cls, txt] = ATT_TXT[a.level];
  const newsUrl = `https://stock.naver.com/domestic/stock/${encodeURIComponent(r.code)}/news`;
  const n = r.news, tn = r.theme_news;
  return `${r.close != null ? `<p class="check-msg"><b>${fmt.won(r.close)}</b>원 ${r.pct != null ? `(${fmt.pct(r.pct)})` : ''} <span class="muted">${fmt.md(r.day)} 시세${r.provisional ? ' · 장중 잠정' : ''}</span></p>` : ''}
    ${r.alert ? `<div class="provisional"><b>${esc(r.alert)}</b> 거래소가 조심하라고 알린 종목이에요.</div>` : ''}
    <section id="ana-att"><h3>주목받는 종목인가요? ${helpMark('attention')}</h3>
      <div class="check-block ${cls}"><div class="check-head"><b>${txt}</b><span>조건 ${a.seen}개 중 ${a.met}개가 맞아요</span></div>${anaConds(a.conds)}</div></section>
    <section id="ana-theme"><h3>테마·트렌드 ${helpMark('theme')}</h3>${anaTheme(r)}</section>
    <section id="ana-news"><h3>뉴스</h3>
      ${!n ? ANA_FAIL : n.items.length ? anaNews(n.items) : '<p class="hint">최근 뉴스가 없어요.</p>'}
      <a class="ana-more" href="${newsUrl}" target="_blank" rel="noopener">네이버 증권에서 더 보기</a>
      ${tn && tn.items.length ? `<h4>${esc(tn.query)} 테마 뉴스</h4>${anaNews(tn.items)}` : ''}</section>
    <section id="ana-fin"><h3>재무</h3>${anaFinance(r.finance)}</section>
    <p class="hint">자료: 네이버 증권. 자동으로 모은 참고 자료라 틀리거나 늦을 수 있어요. 투자 판단은 직접 하세요.</p>`;
}

// 카드 누르기(차트 열기)보다 먼저 받음
document.addEventListener('click', (e) => {
  const b = e.target.closest && e.target.closest('[data-analyze]');
  if (!b) return;
  e.preventDefault();
  e.stopPropagation();
  Analysis.open(b.dataset.analyze, b.dataset.name);
}, true);
