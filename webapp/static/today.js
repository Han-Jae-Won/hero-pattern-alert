// 오늘 화면: 시장 흐름, 오늘의 3종목, 장 마감 자동 조회 결과 받기.
// 장 마감 뒤 서버가 자동으로 조회해 둔 결과: 화면의 결과보다 새것이면 바로 볼 수 있게 안내
const dailyEl = document.getElementById('daily');
let daily = null;
async function checkDaily() {
  const none = document.getElementById('todayEmpty');
  none.hidden = true;
  if (features.sync) try { daily = await api('/api/daily', { timeout: 20000 }); } catch (_) { /* 아래에서 안내 */ }
  none.hidden = !!(daily && daily.day);
  document.querySelectorAll('#goModes [data-go]').forEach((b) => {
    const r = daily && daily[b.dataset.go];
    b.querySelector('.go-n').textContent = r && !r.error ? `${r.items.length}종목` : '';
  });
  const bad = runProblem(daily && daily.run), badEl = document.getElementById('runBad');
  badEl.hidden = !bad;
  badEl.textContent = bad;
  if (last || busy || condBox.contains(document.activeElement) || !showDaily()) { renderDaily(); if (!busy) fillSignals(); }      // 아직 조회한 것이 없으면 장 마감 결과를 바로 보여 줌
  checkTop3();
}
// 코스피·코스닥 흐름 한 줄
async function drawMarket() {
  const el = document.getElementById('market');
  let m;
  try { m = await Market.get(); } catch (_) { el.hidden = true; return; }
  const down = m.items.filter((x) => x.state === 'down').map((x) => x.name);
  el.hidden = false;
  el.innerHTML = `<div class="mk-row">${m.items.map((x) => `<span class="mk"><b>${esc(x.name)}</b><span class="bstat ${DIR_TXT[x.state][0]}">${DIR_TXT[x.state][1]}</span>` +
    `<span class="mk-n">${pctTag(x.pct)}</span></span>`).join('')}${helpMark('market')}</div>` +
    (down.length ? `<p>${down.join('·')} 지수가 내리는 흐름이에요. 사더라도 적게, 손절가는 꼭 지키세요.</p>` : '');
}
// 오늘의 3종목: 자동 조회가 골라 둔 것. 아직 없으면 (기능이 생기기 전 결과) 서버에 골라 달라고 함
const top3El = document.getElementById('top3');
let top3 = null;
async function checkTop3() {
  if (!daily || !daily.day) return;
  top3 = daily.top3;
  if (!top3 || top3.error) {
    top3El.hidden = false;
    top3El.innerHTML = '<p class="check-msg"><span class="spin"></span> 오늘의 3종목을 고르는 중…</p>';
    try { top3 = (await api('/api/top3', { method: 'POST', timeout: 200000 })).top3; } catch (e) {
      top3El.innerHTML = `<h2>오늘의 3종목</h2><p class="check-msg err">${esc(e.message)}</p>`;
      return;
    }
  }
  renderTop3();
}
function renderTop3() {
  if (!top3) return;
  const l = top3.items;
  top3El.hidden = false;
  top3El.innerHTML = `<details${localStorage.getItem('pb.top3Fold') ? '' : ' open'}><summary><h2>오늘의 3종목 ${helpMark('top3')}<small class="muted">${fmt.md(daily.day)} 장 마감 기준</small></h2></summary>
    <p class="t3-warn">아직 시험 중인 기준이에요. <a href="my.html#record">성적 보기</a></p>` +
    (l.length ? `<ol>${l.map((x, i) => `<li><button type="button" class="t3-main" data-t3="${i}"><span class="t3-h"><b>${x.rank}. ${esc(nameOf(x))}</b>${sparkSvg(x.spark)}<span>${fmt.won(x.close)}원</span></span>
      <span class="t3-b">${buyBadge(x.buy)}</span>
      <span class="pick-line">${pickWhen(daily, x.first_day)} · ${termText(x.why)}</span>${riskOk(x, riskCap) ? '' : `<span class="t3-why"><i class="no">!</i>고른 위험(${RISKS[riskCap]})보다 위험한 종목이에요</span>`}${x.caution ? `<span class="t3-why"><i class="no">!</i><span>${termText(x.caution)}</span></span>` : ''}</button>${sigChips(x, detail)}
      ${detail ? `<div class="t3-acts"><button type="button" class="ghost small" data-t3-size="${i}">몇 주 살까</button><button type="button" class="ghost small" data-analyze="${esc(x.code)}" data-name="${esc(x.name || '')}">분석</button></div>` : ''}</li>`).join('')}</ol>`
      : emptyBox('오늘은 매수가에 가까운 종목이 없어서 고르지 않았어요.', '다른 종목 둘러보기', 'find')) +
    (l.length && l.length < 3 ? `<p class="hint">조건에 맞는 종목이 ${l.length}개뿐이에요.</p>` : '') + (l.length ? riskNote() : '') + '</details>' + endedNote();
  top3El.firstChild.addEventListener('toggle', (e) => { if (e.target.open) localStorage.removeItem('pb.top3Fold'); else localStorage.setItem('pb.top3Fold', '1'); });
}
// 마지막 장 마감에 손절가 아래로 내려온 지난 추천
function endedNote() {
  const l = daily.ended || [];
  return l.length ? `<div class="ended"><b>추천이 끝난 종목</b> 손절가 아래로 내려와 추천한 근거가 사라졌어요.<ul>${l.map((x) =>
    `<li>${esc(nameOf(x))} <span class="muted">${x.from ? `${fmt.md(x.from)} 추천 · ` : '★ 찜 · '}현재 ${fmt.won(x.close)} · 손절 ${fmt.won(x.stop)}</span></li>`).join('')}</ul></div>` : '';
}
top3El.addEventListener('click', (e) => {
  const s = e.target.closest('[data-t3-size]'), c = e.target.closest('[data-t3]');
  if (s) { const x = top3.items[+s.dataset.t3Size]; Size.open({ ...x, pick_day: x.first_day || daily.day, tags: [x.mode === 'ma5' ? '5일선 지지' : '눌림목', '오늘의 3종목'] }); }
  else if (c) { const x = top3.items[+c.dataset.t3]; openChart({ ...x, pick_day: x.first_day || daily.day }, x.mode, true); }
});
// 마지막 자동 조회가 실패했거나 알림을 못 보냈으면 그 내용
function runProblem(run) {
  if (!run) return '';
  if (run.error) return `자동 조회 실패 (${run.at}): ${run.error}`;
  const failed = (run.notify && run.notify.failed) || [];
  return failed.length ? `장 마감 알림을 못 보냈어요 (${run.at}): ${failed.join(', ')}` : '';
}
function renderDaily() {
  const r = daily && daily[mode];
  const newer = r && !r.error && (!last || last.day < r.day || (last.day === r.day && last.provisional));
  dailyEl.hidden = !newer;
  if (newer) {
    dailyEl.innerHTML = `<span><b>${fmt.md(r.day)} 장 마감 결과</b>가 있어요 · ${r.items.length}종목 <span class="muted">(기본 조건)</span></span>` +
      '<button type="button" class="primary small">보기</button>';
  }
}
function showDaily() {
  const r = daily && daily[mode];
  if (!r || r.error) return false;
  last = lastBy[mode] = { ...daily[mode], auto: true };
  Hist.save(last);
  filterEl.value = '';
  activeChip = 'all';
  if (last.items.length && window.innerWidth < 700) condBox.open = false;
  render();
  fillSignals();
  return true;
}
dailyEl.addEventListener('click', (e) => { if (e.target.closest('button') && !busy) showDaily(); });
