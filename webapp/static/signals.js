// 순위에 넣는 네 가지(주목도·테마·뉴스·재무): 조회 결과를 먼저 보여 준 뒤 따로 받아 순위를 고침 (조회가 기다리지 않게).
// 점수 식과 표시 글은 fields.js (sigScore, rankBySig, sigChips). 서버는 webapp/signals.py
const Signals = {
  FRESH: 60 * 60e3,        // 이 시간 안에 확인한 것은 다시 받지 않음
  busy: new Map(),         // 조회 결과 → 받는 중인 요청
  all() { try { return JSON.parse(localStorage.getItem('pb.sig') || '{}') || {}; } catch (_) { return {}; } },
  save(sigs) {
    const a = Object.entries({ ...this.all(), ...sigs }).sort((x, y) => (x[1].at < y[1].at ? 1 : -1)).slice(0, 200);
    try { localStorage.setItem('pb.sig', JSON.stringify(Object.fromEntries(a))); } catch (_) { /* 저장 공간이 없으면 다음에 다시 받음 */ }
  },
  fresh(sig) { return !!sig && Date.now() - Date.parse(sig.at.replace(' ', 'T') + ':00+09:00') < this.FRESH; },
  async get(items) {
    const r = await api('/api/signals', { method: 'POST', body: JSON.stringify({ items: items.map((x) => ({ code: x.code, name: x.name || '' })) }), timeout: 120000 });
    this.save(r.sigs);
    return r.sigs;
  },
  // r: 조회 결과. dailyDoc: 장 마감 자동 조회 결과 (같은 날이면 그때 확인한 것을 그대로 씀). 바뀌면 done()
  async fill(r, dailyDoc, done) {
    if (!r || !r.items.length || r.sig === 'done' || this.busy.has(r)) return;
    // 네 가지는 지금 값뿐이라, 지난 날짜 조회에 넣으면 그날 알 수 없던 것으로 순위를 매기게 됨
    if (r.day < prevWeekdayKST(todayKST()) && !(dailyDoc && dailyDoc.day && r.day >= dailyDoc.day)) { r.sig = 'old'; return; }
    const saved = this.all(), known = {};
    if (dailyDoc && dailyDoc.day === r.day && !r.provisional) {
      for (const m of ['pb', 'ma5']) for (const x of (dailyDoc[m] && dailyDoc[m].items) || []) if (x.sig) known[x.code] = x.sig;
    }
    for (const x of r.items) if (!known[x.code] && this.fresh(saved[x.code])) known[x.code] = saved[x.code];
    const need = r.items.slice(0, 60).filter((x) => !known[x.code]);
    if (need.length) {
      this.busy.set(r, true);
      r.sig = '';
      done();
      try { Object.assign(known, await this.get(need)); } catch (_) { /* 아래에서 안내 */ }
      this.busy.delete(r);
    }
    if (Object.keys(known).length) { r.items = rankBySig(r.items, known); r.sig = 'done'; } else r.sig = 'fail';
    done();
  },
  note(r) {
    if (this.busy.has(r)) return '<div class="sig-note"><span class="spin"></span> 주목도·테마·뉴스·재무를 확인하는 중이에요. 끝나면 순위가 바뀔 수 있어요.</div>';
    if (r.sig === 'fail') return '<div class="sig-note">주목도·테마·뉴스·재무를 받지 못해 검색기 점수로만 순위를 매겼어요. <button type="button" class="ghost small" data-act="sig">다시 받기</button></div>';
    if (r.sig === 'old') return '<div class="sig-note">지난 날짜라 주목도·테마·뉴스·재무는 빼고 검색기 점수로만 순위를 매겼어요.</div>';
    return '';
  },
};
// 지금 보는 결과의 네 가지를 채움. 다른 검색기로 옮겼으면 화면은 그대로 두고 결과만 고쳐 둠
function fillSignals() {
  const r = last;
  Signals.fill(r, daily, () => { if (r === last) render(); });
}
