// 메모: 쓰는 창(MemoBox, 목록·기록 화면 공통)과 기록 화면의 메모 탭(MemoView). 보관은 common.js 의 Memos.
const MemoBox = {
  dlg: null,
  // key: 종목코드나 note-…, 비우면 새 메모. done: 저장하거나 지운 뒤
  open(key, name, done) {
    if (!this.dlg) this.build();
    this.done = done;
    this.isNew = !key;
    this.text.value = '';
    this.loaded = '';
    this.use(key, name);
    this.dlg.showModal();
    if (key) this.text.focus();
  },
  build() {
    const d = this.dlg = formDialog('memo-box', '메모');
    d.querySelector('.help-body').innerHTML = `<form novalidate><p class="trade-name"></p><div class="trade-pick"></div>
      <label>메모<textarea rows="4" maxlength="500" placeholder="예: 실적 발표 보고 다시 확인하기"></textarea></label>
      <div class="actions"><button type="button" class="ghost" data-memo-del>지우기</button><button type="submit" class="primary">저장</button></div></form>`;
    this.text = d.querySelector('textarea');
    this.picker = stockPicker(d.querySelector('.trade-pick'), '어떤 종목인가요? (안 골라도 돼요)', (x) => { Names.set(x.code, x.name); this.use(x.code, x.name); });
    d.querySelector('form').addEventListener('submit', (e) => { e.preventDefault(); this.save(this.text.value); });
    d.addEventListener('click', (e) => {
      if (e.target.closest('[data-memo-repick]')) { this.use('', ''); return; }
      const b = e.target.closest('[data-memo-del]');
      if (b && !b.dataset.sure) { b.dataset.sure = '1'; b.textContent = '정말 지우기'; } else if (b) this.save('');
    });
  },
  // 메모를 붙일 종목. 이미 적어 둔 메모가 있으면 불러오고, 새로 친 글은 그 아래에 둠
  use(key, name) {
    const typed = this.text.value.startsWith(this.loaded) ? this.text.value.slice(this.loaded.length).trim() : this.text.value.trim();
    this.key = key;
    this.loaded = key ? Memos.get(key) : '';
    this.text.value = [this.loaded, typed].filter(Boolean).join('\n');
    const stock = key && !Memos.isNote(key), p = this.dlg.querySelector('.trade-name'), del = this.dlg.querySelector('[data-memo-del]');
    p.hidden = !stock;
    p.innerHTML = stock ? `<b>${esc(name || key)}</b> <span class="muted">${esc(key)}</span>${this.isNew ? ' <button type="button" class="link" data-memo-repick>다른 종목</button>' : ''}` : '';
    if (key) this.picker.close(); else this.picker.open();
    del.hidden = !this.loaded; del.textContent = '지우기'; delete del.dataset.sure;
  },
  save(text) {
    if (!text.trim() && !this.loaded) { toast('메모를 적어 주세요'); this.text.focus(); return; }
    Memos.set(this.key || Memos.newNote(), text);
    this.dlg.close();
    toast(text.trim() ? '메모를 저장했습니다' : '메모를 지웠습니다', 1500);
    if (this.done) this.done();
  },
};

// 메모에는 종목코드만 있어서, 이름은 아는 곳에서 찾고 없으면 서버에 한 번 물어 기억해 둠
const Names = {
  asked: new Set(),
  all() { try { return JSON.parse(localStorage.getItem('pb.names') || '{}') || {}; } catch (_) { return {}; } },
  set(code, name) { if (name) localStorage.setItem('pb.names', JSON.stringify({ ...this.all(), [code]: name })); },
  get(code) {
    const at = (l) => (l.find((x) => x.code === code && x.name) || {}).name;
    return (Stars.meta()[code] || {}).name || this.all()[code] || at(Journal.list()) || at(ResultList.get()) || '';
  },
  async fill(codes, done) {
    const l = codes.filter((c) => !this.get(c) && !this.asked.has(c)).slice(0, 20);
    if (!l.length || !Settings.ready) return;
    l.forEach((c) => this.asked.add(c));
    await Promise.all(l.map(async (c) => {
      try { const r = (await api('/api/find?' + new URLSearchParams({ q: c }), { timeout: 20000 })).items[0]; if (r) this.set(c, r.name); } catch (_) { /* 이름 없이 코드로 보여 줌 */ }
    }));
    done();
  },
};

const MemoView = {
  el: document.getElementById('memo'),
  draw() {
    const t = Sync.times().memos, l = Object.entries(Memos.all()).sort((a, b) => (t[b[0]] || 0) - (t[a[0]] || 0));      // 나중에 고친 것부터
    if (!l.length) {
      this.el.innerHTML = emptyBox('아직 적은 메모가 없어요. 종목을 골라 적거나, 종목 없이 생각만 적어도 돼요.', '＋ 첫 메모 쓰기', 'memo');
      return;
    }
    const day = (ms) => (ms > 1e12 ? new Date(ms + 9 * 3600e3).toISOString().slice(0, 10) : '');
    this.el.innerHTML = `<button type="button" class="primary log-new" data-empty="memo">＋ 메모 쓰기</button>
      <section class="panel rec-sec"><h2>메모 ${l.length}</h2><ul class="trades">${l.map(([key, text]) => {
        const note = Memos.isNote(key);
        return `<li data-memo="${esc(key)}"><div class="tr-top"><b>${note ? '메모' : `${Stars.has(key) ? '★ ' : ''}${esc(Names.get(key) || key)}`}</b><small class="muted">${fmt.md(day(t[key]))}</small></div>
          <p class="memo-text">${esc(text)}</p>
          <div class="tr-acts"><button type="button" class="ghost small" data-memo-do="edit">고치기</button>${note ? '' : '<button type="button" class="ghost small" data-memo-do="chart">차트</button>'}</div></li>`;
      }).join('')}</ul></section>`;
    Names.fill(l.map(([k]) => k).filter((k) => !Memos.isNote(k)), () => { if (!this.el.hidden) this.draw(); });
  },
};
if (MemoView.el) MemoView.el.addEventListener('click', (e) => {
  const b = e.target.closest('[data-memo-do]');
  if (!b) return;
  const key = b.closest('[data-memo]').dataset.memo, name = Memos.isNote(key) ? '' : Names.get(key), m = Stars.meta()[key] || {};
  if (b.dataset.memoDo === 'chart') goChart({ code: key, name, mode: m.mode, surge_day: m.surge_day });
  else MemoBox.open(key, name, () => MemoView.draw());
});
