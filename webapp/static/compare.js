// 두 종목 비교: 목록에 이미 있는 값만 나란히 보여 줌 (새로 받지 않음)
const Compare = {
  on: false,
  picked: [],
  dlg: null,
  has(x) { return this.picked.some((y) => y.code === x.code); },
  start(on) {
    this.on = on;
    this.picked = [];
    this.bar();
    if (last) render();
  },
  pick(x) {
    this.picked = this.has(x) ? this.picked.filter((y) => y.code !== x.code) : [...this.picked, x].slice(-2);
    this.bar();
    render();
    if (this.picked.length === 2) this.open(...this.picked);
  },
  bar() {
    const el = document.getElementById('cmpBar'), b = document.getElementById('btnCompare');
    b.setAttribute('aria-pressed', this.on);
    b.classList.toggle('on', this.on);
    el.hidden = !this.on;
    results.classList.toggle('comparing', this.on);      // 고르는 동안에는 용어 설명 대신 종목이 골라지게
    if (this.on) el.firstElementChild.textContent = this.picked.length ? `${this.picked.map(nameOf).join(', ')} 골랐어요. ${this.picked.length < 2 ? '하나 더 누르세요.' : ''}` : '비교할 종목 두 개를 누르세요.';
  },
  // [이름, 보여 줄 값, 견줄 수(없으면 안 견줌), 클수록 좋으면 1 작을수록 좋으면 -1]
  rows(ma5, p, q) {
    const b = (x, k, f = (v) => v) => (x.buy && x.buy[k] != null ? f(x.buy[k]) : null);
    const up = (x) => (x.spark && x.spark.length > 1 ? (x.spark[x.spark.length - 1] / x.spark[0] - 1) * 100 : null);
    const pct = (v) => (v == null ? '-' : fmt.pct(v, false));
    return [
      ['추천 순위', (x) => `${x.rank}위 (${Math.round(x.score)}점)`, (x) => x.score, 1],
      ...sigParts(p.sig || q.sig).map(([, name], k) => [name, (x) => { const s = sigParts(x.sig)[k]; return s ? `${s[2]}${s[3] ? ` <small class="muted">${esc(s[3])}</small>` : ''}` : '-'; }]),
      ['최근 흐름', (x) => `${sparkSvg(x.spark)} ${pctTag(up(x))}`],
      ['현재가', (x) => fmt.won(x.close) + '원'],
      ['지금 위치', (x) => buyBadge(x.buy)],
      ['1차 매수가까지', (x) => (nearZone(x) ? '와 있음' : pct(b(x, 'gap_b1'))), (x) => (nearZone(x) ? 0 : x.buy && x.buy.state === 'wait' ? b(x, 'gap_b1') : null), -1],
      ['목표가까지', (x) => (b(x, 'reward_pct') == null ? '-' : '+' + pct(b(x, 'reward_pct'))), (x) => b(x, 'reward_pct'), 1],
      ['손절가까지', (x) => (lossPct(x) == null ? '-' : '-' + pct(lossPct(x))), lossPct, -1],
      ['손익비', (x) => (b(x, 'rr') == null ? '-' : `1:${b(x, 'rr')}`), (x) => b(x, 'rr'), 1],
      ['위험', (x) => RISKS[riskOf(x)]],
      ...(ma5 ? [['5일선 지킨 날', (x) => `${x.hold}일`, (x) => x.hold, 1], ['5일선 터치', (x) => `${x.touch}번`, (x) => x.touch, 1],
        ['거래대금', (x) => `${fmt.won(x.value)}억`, (x) => x.value, 1]]
        : [['급등', (x) => `${fmt.md(x.surge_day)} ${fmt.pct(x.pct)}`], ['급등일 거래량', (x) => (x.vol_mult == null ? '-' : `${x.vol_mult}배`), (x) => x.vol_mult, 1],
          ['조정 거래량', (x) => (x.vol_dry == null ? '-' : `${x.vol_dry}%`), (x) => x.vol_dry, -1], ['OBV 유지율', (x) => (x.obv_keep == null ? '-' : `${x.obv_keep}%`), (x) => x.obv_keep, 1]]),
      ['추천 이유', (x) => termText(reasonLine(x, true)) || '-'],
    ];
  },
  open(p, q) {
    if (!this.dlg) {
      this.dlg = formDialog('cmp', '두 종목 비교');
      this.dlg.addEventListener('close', () => this.start(false));
      this.dlg.addEventListener('click', (e) => { const c = e.target.closest('[data-cmp]'); if (c) { const x = this.pair[+c.dataset.cmp]; openChart({ ...x, pick_day: pickDayOf(x) }); } });
    }
    this.pair = [p, q];
    const n = [0, 0];
    const body = this.rows(mode === 'ma5', p, q).map(([t, show, val, dir]) => {
      const v = val ? [val(p), val(q)] : [];
      const win = val && v[0] != null && v[1] != null && Math.abs(v[0] - v[1]) > NEAR * Math.max(Math.abs(v[0]), Math.abs(v[1])) ? ((v[0] - v[1]) * dir > 0 ? 0 : 1) : -1;
      if (win >= 0) n[win]++;
      return `<tr><th>${termText(t)}</th>${[p, q].map((x, k) => `<td class="${win === k ? 'win' : ''}">${show(x)}</td>`).join('')}</tr>`;
    }).join('');
    const lead = n[0] === n[1] ? '숫자로는 두 종목이 비슷해요.' : `<b>${esc(nameOf(n[0] > n[1] ? p : q))}</b> 쪽에 나은 숫자(✓)가 더 많아요 (${Math.max(...n)}개 대 ${Math.min(...n)}개).`;
    this.dlg.querySelector('.help-body').innerHTML = `<p>${lead}</p><table class="bt cmp-t"><tr><th></th>${[p, q].map((x) => `<th>${esc(nameOf(x))}</th>`).join('')}</tr>${body}
      <tr><th></th>${[0, 1].map((k) => `<td><button type="button" class="ghost small" data-cmp="${k}">차트 보기</button></td>`).join('')}</tr></table>
      <p class="hint">✓는 그 항목의 숫자가 나은 쪽이에요. 차이가 아주 작으면 붙이지 않아요. 많다고 꼭 오르는 것은 아니에요.</p>${riskNote()}`;
    this.dlg.showModal();
  },
};
const NEAR = 0.03;      // 차이가 3%도 안 되면 비슷한 것으로 봄
const nearZone = (x) => !!x.buy && x.buy.state === 'zone';
document.getElementById('btnCompare').onclick = () => Compare.start(!Compare.on);
document.querySelector('#cmpBar button').onclick = () => Compare.start(false);
