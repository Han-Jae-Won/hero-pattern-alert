// 찜한 종목 화면 (기록의 첫 탭): 찜한 종목을 모두 모아 지금 가격과 매수 위치를 보여 줌. 알림을 꺼 둔 종목도 나온다.
const StarView = {
  el: document.getElementById('stars'),
  PAGE: 30,             // 시세를 한 번에 받는 종목 수
  codes: [],            // 화면에 있는 종목 (나중에 찜한 것부터)
  info: {},             // 종목별 시세 {close, pct, buy} 또는 {error}
  limit: 30,
  busy: false,
  again: null,          // 전체 갱신 중: {left: 아직 안 받은 종목, all, done, bad}
  at: '',               // 마지막으로 전체 갱신한 때 (HH:MM)
  open() {
    this.codes = [...Stars.all()].reverse();
    this.limit = this.PAGE;
    this.draw();
    this.load();
  },
  // 찜이 바뀌었을 때 (여기서 빼거나, 차트·다른 기기에서 바꾼 것)
  refresh() {
    if (this.el.hidden) return;
    this.codes = [...Stars.all()].reverse();
    this.draw();
    this.load();
  },
  // 전체 갱신: 아직 펼치지 않은 종목까지 모두, 저장해 둔 값 말고 지금 시세로. 받는 동안에는 전 값을 그대로 보여 줌
  renew() {
    if (this.again || !this.codes.length) return;
    if (!Settings.ready) { toast('⚙ 에서 서버 설정을 먼저 하세요'); return; }
    this.again = { left: new Set(this.codes), all: this.codes.length, done: 0, bad: 0 };
    this.progress();
    this.load();
  },
  progress() {
    const b = this.el.querySelector('[data-star-do=again]'), a = this.again;
    if (b) { b.disabled = !!a; b.innerHTML = a ? `<span class="spin"></span> 갱신 중 ${a.done}/${a.all}` : '↻ 전체 갱신'; }
  },
  async load() {
    if (this.busy || !Settings.ready) return;
    const todo = () => {
      const a = this.again;
      if (a) for (const c of a.left) { if (this.codes.includes(c)) return c; a.left.delete(c); a.all--; }      // 갱신하는 사이 찜에서 뺀 종목은 건너뜀
      return this.codes.slice(0, this.limit).find((c) => !this.info[c]);
    };
    if (!todo()) return;
    this.busy = true;
    const one = async () => {
      for (let c = todo(); c; c = todo()) {
        const fresh = !!this.again && this.again.left.delete(c), old = this.info[c];
        if (!old) this.info[c] = { wait: true };
        const m = Stars.meta()[c] || {}, q = new URLSearchParams({ count: 60 });
        if (m.name) q.set('name', m.name);
        if (m.mode === 'ma5') q.set('mode', 'ma5'); else if (m.surge_day) q.set('surge_day', m.surge_day);
        if (fresh) q.set('fresh', '1');
        try {
          const d = await api(`/api/chart/${encodeURIComponent(c)}?${q}`), l = d.candles, z = d.pullback || d.support, last = l[l.length - 1];
          this.info[c] = { name: d.name, day: last.time, close: last.close, pct: l.length > 1 ? (last.close / l[l.length - 2].close - 1) * 100 : null,
            buy: (z && z.buy) || null, spark: l.slice(-20).map((x) => x.close) };
        } catch (e) {
          this.info[c] = { ...(old || {}), error: e.message };
          if (fresh) this.again.bad++;
        }
        if (fresh) { this.again.done++; this.progress(); }
      }
    };
    await Promise.all([one(), one(), one(), one()]);
    this.busy = false;
    const a = this.again;
    this.again = null;
    if (a) this.at = new Date().toTimeString().slice(0, 5);
    this.draw();
    if (a && !this.el.hidden) toast(a.bad ? `${a.all}종목 가운데 ${a.bad}종목은 시세를 받지 못했습니다` : `${a.all}종목을 모두 갱신했습니다`, 2500);
  },
  item(code) {
    const m = Stars.meta()[code] || {}, r = this.info[code] || {};
    return { code, name: m.name || r.name || '', mode: m.mode || 'pb', surge_day: m.surge_day || '', close: r.close, buy: r.buy };
  },
  // 매수가에 가까운 순서. 시세를 다 받은 뒤에만 바꿔서 받는 동안 자리가 움직이지 않음
  order(code) {
    const b = (this.info[code] || {}).buy;
    if (!b) return 9000;
    return b.state === 'zone' ? 0 : b.state === 'wait' ? 1 + (b.gap_b1 ?? 50) : b.state === 'deep' ? 500 : 900;
  },
  remove(code) {
    const name = nameOf(this.item(code)), mute = Stars.muted(code);
    Stars.toggle(code);
    this.refresh();
    toast(`${name} 찜을 뺐습니다`, 5000, { label: '되돌리기', run: () => {
      if (!Stars.has(code)) Stars.toggle(code, {});
      if (mute) Stars.setMute(code, true);
      this.refresh();
    } });
  },
  row(code) {
    const x = this.item(code), r = this.info[code] || {}, off = Stars.muted(code), memo = Memos.get(code);
    const held = Journal.list().some((v) => !v.paper && !v.sell && v.code === code);
    const state = r.error ? `<span class="err">시세를 받지 못했어요</span> <button type="button" class="ghost small" data-star-do="retry">다시</button>`
      : r.close == null ? (Settings.ready ? '<span class="muted">시세 받는 중…</span>' : '') : r.buy ? buyBadge(r.buy) : '<span class="muted">지금은 매수가를 계산할 자리가 아니에요</span>';
    return `<li data-star="${esc(code)}"><div class="tr-top star-top"><b>${esc(nameOf(x))}</b>
        ${r.close == null ? '' : `<span class="star-px">${fmt.won(r.close)}원${pctTag(r.pct)}</span>`}
        <button type="button" class="star on" data-star-do="star" aria-label="찜에서 빼기" title="찜에서 빼기">★</button></div>
      <div class="star-row">${state}${sparkSvg(r.spark)}<span class="tag">${patternBrief(x.mode)[0]}</span>${held ? '<span class="tag surge">들고 있음</span>' : ''}</div>
      ${memo ? `<p class="memo-text">📝 ${esc(memo)}</p>` : ''}
      <div class="tr-acts"><button type="button" class="ghost small" data-star-do="chart">차트</button><button type="button" class="ghost small" data-star-do="log">매매 일지에 적기</button><button type="button" class="ghost small" data-star-do="memo">${memo ? '메모 고치기' : '메모'}</button>
        <button type="button" class="bell" data-star-do="bell" aria-pressed="${!off}" aria-label="이 종목 알림 ${off ? '켜기' : '끄기'}">${off ? '🔕' : '🔔'}</button></div></li>`;
  },
  draw() {
    if (!this.codes.length) {
      this.el.innerHTML = emptyBox('아직 찜한 종목이 없어요. 종목 목록이나 차트에서 ☆ 를 누르면 여기에 모여요.', '종목 찾으러 가기', 'find');
      return;
    }
    const l = this.codes.slice(0, this.limit), more = this.codes.length - l.length;
    if (!this.busy || this.again) l.sort((a, b) => this.order(a) - this.order(b));
    const days = l.map((c) => (this.info[c] || {}).day).filter(Boolean).sort(), zone = l.filter((c) => ((this.info[c] || {}).buy || {}).state === 'zone').length;
    this.el.innerHTML = `${Settings.ready ? '' : needSetup}<section class="panel rec-sec"><div class="star-head"><h2>찜한 종목 ${this.codes.length}</h2><button type="button" class="ghost small" data-star-do="again"></button></div>
        <p class="hint">${days.length ? `${fmt.md(days[days.length - 1])} 시세 · 매수 구간 ${zone}종목 · 매수가에 가까운 순서` : '매수가에 가까운 순서로 보여 줘요'}${this.at ? ` · ${this.at} 갱신` : ''}</p>
        <ul class="trades">${l.map((c) => this.row(c)).join('')}</ul>
        ${more ? `<button type="button" class="ghost" data-star-do="more">${more}종목 더 보기</button>` : ''}</section>${riskNote()}`;
    this.progress();
  },
};
StarView.el.addEventListener('click', (e) => {
  const b = e.target.closest('[data-star-do]');
  if (!b) return;
  const act = b.dataset.starDo, li = b.closest('[data-star]'), code = li && li.dataset.star, V = StarView;
  if (act === 'chart') { goChart(V.item(code)); return; }
  if (act === 'log') { Journal.edit(null, V.item(code)); return; }
  if (act === 'memo') { MemoBox.open(code, V.item(code).name, drawMine); return; }
  if (act === 'star') { V.remove(code); return; }
  if (act === 'bell') { const mute = !Stars.muted(code); Stars.setMute(code, mute); toast(mute ? '🔕 이 종목 알림을 껐습니다' : '🔔 이 종목 알림을 켰습니다', 1600); }
  else if (act === 'more') V.limit += V.PAGE;
  else if (act === 'retry') delete V.info[code];
  else if (act === 'again') { V.renew(); return; }
  V.load();
  V.draw();
});
