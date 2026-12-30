// 매수 수량 계산 창과 매매 일지 (목록·차트·기록 화면 공통)
const COST_PCT = 0.23;       // 사고파는 비용 % (webapp/picks/backtest.py 의 COST 와 같음)
const DIR_TXT = { up: ['zone', '상승'], down: ['broken', '하락'], flat: ['wait', '섞임'] };
const pctTag = (v) => (v == null ? '-' : `<b class="${v > 0 ? 'up' : v < 0 ? 'down' : ''}">${fmt.pct(v)}</b>`);

// 손절가까지 내려가도 정한 금액만 잃게 하는 수량. 3분할 매수가에 같은 수량씩 삼. 이미 그 값 아래면 지금 값에 사는 것으로 봄.
function sizePlan(close, b, risk, budget) {
  const split = buySplit3(b);
  if (!split || !(risk > 0) || b.state === 'broken') return null;
  const px = split.map((v) => Math.min(v, close));
  const lossEach = px.reduce((s, v) => s + v - b.stop + v * COST_PCT / 100, 0);     // 세 번에 한 주씩 샀을 때 손절 손해
  const costEach = px.reduce((s, v) => s + v, 0);
  if (lossEach <= 0) return null;
  const byRisk = Math.floor(risk / lossEach);
  const each = budget > 0 ? Math.min(byRisk, Math.floor(budget / costEach)) : byRisk;
  const avg = costEach / 3;
  return { px, each, qty: each * 3, avg, cost: each * costEach, loss: Math.round(each * lossEach), capped: each < byRisk,
    gain: Math.round(each * 3 * (b.target - avg - avg * COST_PCT / 100)), minRisk: Math.ceil(lossEach) };
}

function formDialog(cls, title) {
  const d = document.createElement('dialog');
  d.className = 'help sheet ' + cls;
  d.innerHTML = `<div class="help-head"><h2>${title}</h2><button type="button" class="icon" data-close aria-label="닫기">✕</button></div><div class="help-body"></div>`;
  d.setAttribute('aria-label', title);
  d.addEventListener('click', (e) => { if (e.target === d || e.target.closest('[data-close]')) d.close(); });
  document.body.appendChild(d);
  return d;
}
const numOf = (el) => Number(String(el.value).replace(/[^\d.]/g, '')) || 0;
// 금액 칸: 치는 동안 쉼표를 넣어 줌
function moneyInput(el) {
  el.addEventListener('input', () => { const n = numOf(el); el.value = n ? n.toLocaleString('ko-KR') : ''; });
}

// 종목 고르는 칸: 찜한 종목을 먼저 보여 주고, 없으면 이름으로 찾음. 고르면 onPick(종목)
function stockPicker(box, label, onPick) {
  let cands = [], seq = 0;
  box.hidden = true;
  box.innerHTML = `<label>${label}<input type="text" placeholder="종목명 또는 코드" maxlength="40" autocomplete="off" enterkeyhint="search"></label>
    <button type="button" class="ghost" data-find>찾기</button><div class="trade-cand" aria-live="polite"></div>`;
  const q = box.querySelector('input'), out = box.querySelector('.trade-cand');
  const show = (l, title) => {
    cands = l;
    out.innerHTML = l.length ? `<small class="muted">${title}</small>${l.map((x, i) => `<button type="button" class="chip" data-cand="${i}">${esc(nameOf(x))}</button>`).join('')}` : '';
  };
  const choose = (x) => { seq++; onPick(x); };
  const find = async () => {
    const text = q.value.trim(), my = ++seq;
    if (!text) { q.focus(); return; }
    out.innerHTML = '<small class="muted"><span class="spin"></span> 찾는 중…</small>';
    let l;
    try { l = (await api('/api/find?' + new URLSearchParams({ q: text }), { timeout: 20000 })).items; } catch (e) {
      if (my === seq) out.innerHTML = `<small class="err">${esc(e.message)}</small>`;
      return;
    }
    if (my !== seq) return;      // 기다리는 사이 다른 종목을 골랐거나 다시 찾음
    if (l.length === 1) choose(l[0]);
    else if (l.length) show(l, '어느 종목인가요?');
    else out.innerHTML = `<small class="err">'${esc(text)}' 종목을 찾지 못했어요. 이름을 줄이거나 6자리 코드를 넣어 보세요.</small>`;
  };
  q.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); find(); } });
  box.addEventListener('click', (e) => {
    const c = e.target.closest('[data-cand]');
    if (c) choose(cands[+c.dataset.cand]); else if (e.target.closest('[data-find]')) find();
  });
  return {
    open() {
      const meta = Stars.meta();
      seq++;
      box.hidden = false;
      q.value = '';
      show([...Stars.all()].reverse().slice(0, 8).map((code) => { const m = meta[code] || {}; return { code, name: m.name || '', mode: m.mode || '', surge_day: m.surge_day || '' }; }), '찜한 종목에서 고르기');
    },
    close() { seq++; box.hidden = true; },
  };
}

const Size = {
  dlg: null,
  open(x) {          // x: {code, name, mode, close, buy, market, surge_day}
    if (!x.buy) { toast('매수가가 없는 종목입니다'); return; }
    if (!this.dlg) this.build();
    this.x = x;
    this.body.querySelector('.size-name').innerHTML = `<b>${esc(nameOf(x))}</b> 현재 ${fmt.won(x.close)}원 · 손절 ${fmt.won(x.buy.stop)}원`;
    this.draw();
    this.dlg.showModal();
  },
  build() {
    this.dlg = formDialog('size', '몇 주 살까요?');
    this.body = this.dlg.querySelector('.help-body');
    const won = (k) => { const n = +localStorage.getItem(k); return n ? n.toLocaleString('ko-KR') : ''; };
    this.body.innerHTML = `<p class="size-name"></p>
      <label>한 번에 잃어도 되는 금액 (원)<input name="risk" inputmode="numeric" placeholder="예: 100,000" autocomplete="off" value="${won('pb.risk')}"></label>
      <label>이 종목에 쓸 최대 금액 (원, 비워도 돼요)<input name="budget" inputmode="numeric" placeholder="예: 3,000,000" autocomplete="off" value="${won('pb.budget')}"></label>
      <div class="size-out" aria-live="polite"></div>`;
    for (const k of ['risk', 'budget']) {
      const el = this.body.querySelector(`[name=${k}]`);
      moneyInput(el);
      el.addEventListener('input', () => { localStorage.setItem('pb.' + k, numOf(el)); this.draw(); });
    }
    this.body.addEventListener('click', (e) => {
      if (!e.target.closest('[data-size-log]')) return;
      const { x, plan } = this;
      this.dlg.close();
      Journal.edit(null, { ...x, price: plan.px[0], qty: plan.each });
    });
  },
  draw() {
    const { x } = this, out = this.body.querySelector('.size-out');
    const risk = numOf(this.body.querySelector('[name=risk]')), budget = numOf(this.body.querySelector('[name=budget]'));
    if (x.buy.state === 'broken') { out.innerHTML = '<div class="provisional">이미 손절가 아래라 새로 사지 않는 자리예요. 수량을 계산하지 않아요.</div>'; return; }
    if (!risk) { out.innerHTML = '<p class="hint">금액을 넣으면 손절가에 팔아도 그만큼만 잃는 수량을 알려 줘요.</p>'; return; }
    const p = this.plan = sizePlan(x.close, x.buy, risk, budget);
    if (!p || !p.each) {
      out.innerHTML = p && p.capped ? '<div class="provisional">쓸 최대 금액이 적어서 세 번에 한 주씩도 살 수 없어요.</div>'
        : `<div class="provisional">이 금액으로는 세 번에 한 주씩도 살 수 없어요. 한 주씩 사려면 잃어도 되는 금액이 ${p ? fmt.won(p.minRisk) : '-'}원은 되어야 해요.</div>`;
      return;
    }
    out.innerHTML = `<p class="size-total">모두 <b>${fmt.won(p.qty)}주</b> <span class="muted">세 번에 나눠 ${fmt.won(p.each)}주씩</span></p>
      <table class="bt"><tr><th></th><th>가격</th><th>수량</th><th>금액</th></tr>
      ${p.px.map((v, k) => `<tr><th>${k + 1}차${x.close < buySplit3(x.buy)[k] ? ' (지금 값)' : ''}</th><td>${fmt.won(v)}</td><td>${fmt.won(p.each)}주</td><td>${fmt.won(v * p.each)}</td></tr>`).join('')}
      <tr><th>합계</th><td>${fmt.won(p.avg)}</td><td>${fmt.won(p.qty)}주</td><td>${fmt.won(p.cost)}</td></tr></table>
      <div class="size-res"><span>손절가에 팔면 <b class="down">-${fmt.won(p.loss)}원</b></span><span>목표가에 팔면 <b class="up">${p.gain < 0 ? '' : '+'}${fmt.won(p.gain)}원</b></span></div>
      ${p.capped ? '<p class="hint">쓸 최대 금액에 맞춰 수량을 줄였어요.</p>' : ''}
      <p class="hint">세 번 모두 샀을 때 기준이고 세금·수수료 약 ${COST_PCT}%를 넣었어요. 값이 손절가를 건너뛰어 떨어지면 더 잃을 수 있어요.</p>
      <button type="button" class="ghost small" data-size-log>샀으면 매매 일지에 적기</button>`;
  },
};

// ------------------------------------------------------------------ 매매 일지
const TRADE_TAGS = ['눌림목', '5일선 지지', '오늘의 3종목', '뉴스·테마', '실적', '급하게 따라 삼', '느낌'];
const Journal = {
  dlg: null,
  onChange: null,
  all() { try { return JSON.parse(localStorage.getItem('pb.journal') || '{}') || {}; } catch (_) { return {}; } },
  list() { return Object.entries(this.all()).filter(([, v]) => v.on).map(([id, v]) => ({ id, ...v })); },
  put(id, v) {
    const a = this.all();
    a[id] = { ...v, t: Date.now() };
    localStorage.setItem('pb.journal', JSON.stringify(a));
    if (this.onChange) this.onChange();
    return this.sync().catch(() => toast('이 기기에는 적었어요. 서버 보관은 다음에 다시 해요', 3000));
  },
  // 찜과 같은 방식: 서버 것과 합치고, 요청하는 사이 이 기기에서 고친 것은 지킴
  async sync() {
    if (!Sync.on || !Settings.ready) return;
    const got = (await api('/api/journal', { method: 'POST', body: JSON.stringify({ trades: this.all() }), timeout: 20000 })).trades;
    const mine = this.all();
    for (const [id, v] of Object.entries(mine)) if (!got[id] || v.t > got[id].t) got[id] = v;
    localStorage.setItem('pb.journal', JSON.stringify(got));
    if (this.onChange) this.onChange();
  },
  // 가상 매매: 돈을 쓰지 않고 한 주 산 것처럼 적음. 지난 값으로 유리하게 적지 않게 산 값은 늘 마지막 시세
  paper(x) {
    if (!x.close) { toast('시세가 없는 종목입니다'); return; }
    if (this.held(x.code)) { toast('이미 가상으로 담은 종목입니다. 기록 → 가상 매매에 있어요', 2500); return; }
    const id = Date.now().toString(36) + Math.random().toString(36).slice(2, 6).padEnd(4, '0');
    this.put(id, { on: true, paper: true, code: x.code, name: x.name || '', mode: x.mode || '', surge_day: x.surge_day || '', market: '', pick_day: x.pick_day || '',
      buy_day: todayKST(), buy: x.close, qty: 1, stop: x.buy ? x.buy.stop : null, target: x.buy ? x.buy.target : null, sell: null, sell_day: '', why: '', review: '', tags: [] });
    toast(`${nameOf(x)} ${fmt.won(x.close)}원에 가상으로 담았습니다`, 2500);
  },
  held(code) { return this.list().find((v) => v.paper && !v.sell && v.code === code); },
  ret(v, price = v.sell) { return price && v.buy ? (price / v.buy - 1) * 100 - COST_PCT : null; },
  build() {
    const d = this.dlg = formDialog('trade', '매매 일지');
    d.querySelector('.help-body').innerHTML = `<form class="trade-form" novalidate>
      <p class="trade-name"></p>
      <div class="trade-pick"></div>
      <div class="grid2">
        <label>산 날<input type="date" name="buy_day" required></label>
        <label>수량 (주)<input name="qty" inputmode="numeric" autocomplete="off" required></label>
        <label>산 가격 (평균)<input name="buy" inputmode="decimal" autocomplete="off" required></label>
        <label>손절가<input name="stop" inputmode="decimal" autocomplete="off"></label>
      </div>
      <fieldset class="tags"><legend>산 이유</legend>${TRADE_TAGS.map((t) => `<label class="chip"><input type="checkbox" name="tags" value="${t}">${t}</label>`).join('')}</fieldset>
      <label>한 줄로 적기<textarea name="why" rows="2" maxlength="500" placeholder="예: 거래량이 줄면서 1차 매수가에 왔음"></textarea></label>
      <details class="trade-sell"><summary>팔았으면 적기</summary>
        <div class="grid2"><label>판 날<input type="date" name="sell_day"></label>
          <label>판 가격 (평균)<input name="sell" inputmode="decimal" autocomplete="off"></label></div>
        <label>돌아보기<textarea name="review" rows="2" maxlength="500" placeholder="예: 손절가를 지켰음, 너무 일찍 팔았음"></textarea></label>
      </details>
      <p class="err trade-err" role="alert"></p>
      <div class="actions"><button type="button" class="ghost" data-trade-del>지우기</button><button type="submit" class="primary">저장</button></div>
    </form>`;
    const f = this.form = d.querySelector('form');
    for (const k of ['qty', 'buy', 'stop', 'sell']) moneyInput(f.elements[k]);
    f.elements.sell.addEventListener('input', () => { if (numOf(f.elements.sell) && !f.elements.sell_day.value) f.elements.sell_day.value = todayKST(); });
    f.addEventListener('submit', (e) => { e.preventDefault(); this.save(); });
    this.picker = stockPicker(f.querySelector('.trade-pick'), '어떤 종목을 샀나요?', (x) => this.choose(x));
    f.addEventListener('click', (e) => { if (e.target.closest('[data-trade-repick]')) this.pick(); });
    d.querySelector('[data-trade-del]').onclick = (e) => {
      const b = e.currentTarget;
      if (!b.dataset.sure) { b.dataset.sure = '1'; b.textContent = '정말 지우기'; return; }
      this.put(this.id, { on: false });
      d.close();
      toast('일지에서 지웠습니다');
    };
  },
  pick() {
    this.v = { ...this.v, code: '', name: '' };
    this.form.querySelector('.trade-name').hidden = true;
    this.picker.open();
  },
  choose(x) {
    this.v = { ...this.v, code: x.code, name: x.name || '', mode: x.mode || '', surge_day: x.surge_day || '' };
    this.form.querySelector('.trade-err').textContent = '';
    this.drawName(true);
  },
  drawName(repick) {
    const p = this.form.querySelector('.trade-name');
    p.hidden = false;
    p.innerHTML = `<b>${esc(nameOf(this.v))}</b> <span class="muted">${esc(this.v.code)}</span>${repick ? ' <button type="button" class="link" data-trade-repick>다른 종목</button>' : ''}`;
    this.picker.close();
  },
  // id 가 있으면 고치기, 없으면 x(종목)로 새로 적기. x 에 종목이 없으면 창에서 고름
  edit(id, x = {}) {
    if (!this.dlg) this.build();
    const v = id ? this.all()[id] : { code: x.code, name: x.name || '', mode: x.mode || '', surge_day: x.surge_day || '', market: '', target: x.buy ? x.buy.target : null,
      buy_day: todayKST(), buy: x.price || x.close, qty: x.qty || '', stop: x.buy ? x.buy.stop : '', tags: x.tags || (x.mode ? [x.mode === 'ma5' ? '5일선 지지' : '눌림목'] : []) };
    const f = this.form, set = (k, n) => { f.elements[k].value = n ? Number(n).toLocaleString('ko-KR') : ''; };
    this.id = id || Date.now().toString(36) + Math.random().toString(36).slice(2, 6).padEnd(4, '0');
    this.v = v;
    f.reset();
    f.querySelector('.trade-err').textContent = '';
    if (v.code) this.drawName(false); else this.pick();
    for (const k of ['buy', 'qty', 'stop', 'sell']) set(k, v[k]);
    for (const k of ['buy_day', 'sell_day', 'why', 'review']) f.elements[k].value = v[k] || '';
    f.querySelectorAll('[name=tags]').forEach((c) => { c.checked = (v.tags || []).includes(c.value); });
    f.querySelector('.trade-sell').open = !!(v.sell || x.selling);
    const del = f.querySelector('[data-trade-del]');
    del.hidden = !id; del.textContent = '지우기'; delete del.dataset.sure;
    this.dlg.showModal();
    // 산 날의 시장 흐름도 같이 적어 둠 (오늘 산 것만)
    if (!id) Market.get().then((m) => { this.marketNow = m; }).catch(() => {});
  },
  save() {
    const f = this.form, err = f.querySelector('.trade-err'), e = f.elements, n = (k) => numOf(e[k]) || null;
    const v = { ...this.v, on: true, buy_day: e.buy_day.value, buy: n('buy'), qty: n('qty'), stop: n('stop'), sell: n('sell'),
      sell_day: e.sell_day.value, why: e.why.value.trim(), review: e.review.value.trim(), tags: [...f.querySelectorAll('[name=tags]:checked')].map((c) => c.value) };
    err.textContent = !v.code ? '종목을 골라 주세요. 이름을 넣고 [찾기]를 누르면 돼요.' : !v.buy_day || !v.buy || !v.qty ? '산 날, 수량, 산 가격을 넣어 주세요.'
      : v.sell_day && !v.sell ? '판 가격을 넣어 주세요.' : v.sell_day && v.sell_day < v.buy_day ? '판 날이 산 날보다 빨라요.' : '';
    if (err.textContent) return;
    if (v.sell && !v.sell_day) v.sell_day = todayKST();
    if (!v.market && v.buy_day === todayKST() && this.marketNow) v.market = this.marketNow.items.map((x) => x.state).reduce((a, b) => (a === b ? a : 'flat'));
    this.put(this.id, v);
    this.dlg.close();
    toast('매매 일지에 적었습니다');
  },
};

// 코스피·코스닥 흐름 (화면을 여는 동안 한 번만 받음)
const Market = {
  p: null,
  get() { return this.p || (this.p = api('/api/market', { timeout: 20000 }).catch((e) => { this.p = null; throw e; })); },
};
