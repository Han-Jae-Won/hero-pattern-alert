// 서버 주소·토큰 설정과 API 호출 (목록 화면·차트 화면 공통)
// 앱(APK)에서 서버 주소를 따로 안 넣으면 쓰는 주소 (Vercel 배포)
const DEFAULT_SERVER = 'https://pullback-finder.vercel.app';
const IN_APP = !!(window.Capacitor && window.Capacitor.isNativePlatform && window.Capacitor.isNativePlatform());

const Settings = {
  get server() {
    const s = localStorage.getItem('pb.server');
    if (s) return s.replace(/\/+$/, '');
    // 서버가 직접 화면을 줄 때(브라우저)는 같은 주소
    return IN_APP ? DEFAULT_SERVER : location.origin;
  },
  set server(v) { localStorage.setItem('pb.server', (v || '').trim().replace(/\/+$/, '')); },
  get token() { return localStorage.getItem('pb.token') || ''; },
  set token(v) { localStorage.setItem('pb.token', (v || '').trim()); },
  get ready() { return !!(this.server && this.token); },
};

// 처음 접속 때 토큰 자동 입력
// 주소 뒤 #token=... 로 열면 저장하고 주소에서 지움 (# 뒤는 서버로 가지 않아 로그에 안 남음)
(function initToken() {
  const m = location.hash.match(/(?:^#|&)token=([^&]+)/);
  if (m) {
    Settings.token = decodeURIComponent(m[1]);
    const rest = location.hash.replace(/(^#|&)token=[^&]+/, '$1').replace(/^#&/, '#').replace(/&$/, '').replace(/^#$/, '');
    history.replaceState(null, '', location.pathname + location.search + rest);
  }
})();

// opts.timeout(ms, 기본 30초) 이 지나거나 opts.signal 이 취소되면 멈춤
async function api(path, opts = {}) {
  if (!Settings.server) throw new Error('서버 주소를 설정하세요');
  const { timeout = 30000, signal, ...rest } = opts;
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort('timeout'), timeout);
  if (signal) signal.addEventListener('abort', () => ctl.abort('cancel'), { once: true });
  let res;
  try {
    res = await fetch(Settings.server + path, {
      ...rest,
      signal: ctl.signal,
      headers: { 'X-Token': Settings.token, 'Content-Type': 'application/json', ...(rest.headers || {}) },
    });
  } catch (e) {
    clearTimeout(timer);
    if (ctl.signal.aborted) {
      const err = new Error(ctl.signal.reason === 'cancel' ? '취소했습니다' : `서버 응답이 ${Math.round(timeout / 1000)}초 넘게 없어 멈췄습니다. 잠시 뒤 다시 해 보세요.`);
      err.cancelled = ctl.signal.reason === 'cancel';
      throw err;
    }
    if (!navigator.onLine) throw new Error('인터넷에 연결돼 있지 않습니다.');
    throw new Error(/vercel\.app/.test(Settings.server)
      ? '서버에 연결하지 못했습니다. 인터넷 연결과 ⚙ 의 서버 주소를 확인하세요.'
      : '서버에 연결하지 못했습니다. 집 PC 서버가 켜져 있는지, Tailscale 이 연결됐는지 확인하세요.');
  }
  clearTimeout(timer);
  let body = null;
  try { body = await res.json(); } catch (_) { /* 본문 없음 */ }
  if (!res.ok) {
    const msg = body && body.detail ? (typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail)) : res.statusText;
    const err = new Error(res.status === 401 ? '토큰이 맞지 않습니다. ⚙ 설정에서 토큰을 확인하세요.' : (msg || ('오류 ' + res.status)));
    err.status = res.status;
    throw err;
  }
  return body;
}

// 조회 결과 목록 (차트 화면의 이전·다음 종목 이동 및 순위 표시용)
const ResultList = {
  get() { try { return JSON.parse(localStorage.getItem('pb.list') || '[]'); } catch (_) { return []; } },
  set(items, params) {
    localStorage.setItem('pb.list', JSON.stringify(items.map((x) => ({
      code: x.code, name: x.name, surge_day: x.surge_day,
      rank: x.rank ?? null, pick_day: x.pick_day || '', score: x.score ?? null, reasons: x.reasons || [], sig: x.sig || null,
    }))));
    localStorage.setItem('pb.params', JSON.stringify(params || {}));
  },
  params() { try { return JSON.parse(localStorage.getItem('pb.params') || '{}'); } catch (_) { return {}; } },
};
// 차트를 본 종목 (목록에서 흐리게 표시). 최근 300개
const Seen = {
  all() { try { return new Set(JSON.parse(localStorage.getItem('pb.seen') || '[]')); } catch (_) { return new Set(); } },
  add(code) { const s = [...this.all()].filter((c) => c !== code); s.push(code); localStorage.setItem('pb.seen', JSON.stringify(s.slice(-300))); },
  clear() { localStorage.removeItem('pb.seen'); },
};
// ★ 찜(즐겨찾기) 종목 — Vercel/로컬 모두 동작, 목록·차트 양방향 동기화
const Stars = {
  // 찜할 때 종목명·급등일도 같이 저장 (찜 알림에서 같은 기준으로 매수가 계산)
  meta() { try { return JSON.parse(localStorage.getItem('pb.starMeta') || '{}') || {}; } catch (_) { return {}; } },
  setMeta(code, m) { const a = this.meta(); a[code] = { ...(a[code] || {}), ...m }; localStorage.setItem('pb.starMeta', JSON.stringify(a)); },
  all() { try { return new Set(JSON.parse(localStorage.getItem('pb.stars') || '[]')); } catch (_) { return new Set(); } },
  has(code) { return this.all().has(code); },
  toggle(code, meta) {
    const s = this.all();
    const on = !s.has(code);
    if (on) s.add(code); else s.delete(code);
    if (on) this.setMeta(code, { ...meta, mute: false });
    localStorage.setItem('pb.stars', JSON.stringify([...s].slice(-500)));
    Sync.touch('stars', code);
    return on;
  },
  // 찜은 두고 알림만 끄고 켬
  muted(code) { return !!(this.meta()[code] || {}).mute; },
  setMute(code, mute) { this.setMeta(code, { mute }); Sync.touch('stars', code); },
  // 알림 받을 시간대 (HH:MM, 비우면 장중 전체)
  alertWindow(code) { const m = this.meta()[code] || {}; return { from: m.alertFrom || '', to: m.alertTo || '' }; },
  setAlertWindow(code, from, to) { this.setMeta(code, { alertFrom: from || '', alertTo: to || '' }); Sync.touch('stars', code); },
};
// 종목별 한 줄 메모 (차트 화면 입력 → 목록 카드 표시)
const Memos = {
  all() { try { return JSON.parse(localStorage.getItem('pb.memos') || '{}') || {}; } catch (_) { return {}; } },
  get(code) { return this.all()[code] || ''; },
  // 종목과 상관없는 메모는 종목코드 대신 note-… 로 적음
  isNote(key) { return key.startsWith('note-'); },
  newNote() { return 'note-' + Date.now().toString(36) + Math.random().toString(36).slice(2, 6).padEnd(4, '0'); },
  set(code, text) {
    const m = this.all();
    const t = (text || '').trim();
    if ((m[code] || '') === t) return;
    if (t) m[code] = t; else delete m[code];
    localStorage.setItem('pb.memos', JSON.stringify(m));
    Sync.touch('memos', code);
  },
};
// 찜·메모를 서버에 보관: 바꾼 시각을 종목마다 적어 두고, 앱을 열 때와 바꾼 직후에 서버 것과 합침 (나중에 바꾼 쪽이 남음).
// 앱을 지웠다 다시 설치하거나 다른 기기에서 열어도 그대로 나온다.
const Sync = {
  timer: null,
  onChange: null,          // 서버 것이 들어와 찜·메모가 바뀌었을 때
  get on() { try { return !!JSON.parse(localStorage.getItem('pb.features') || '{}').sync; } catch (_) { return false; } },
  times() {
    let t = null;
    try { t = JSON.parse(localStorage.getItem('pb.syncT') || 'null'); } catch (_) { /* 깨진 자료 */ }
    return { stars: (t && t.stars) || {}, memos: (t && t.memos) || {} };
  },
  touch(kind, code) {
    const t = this.times();
    t[kind][code] = Date.now();
    localStorage.setItem('pb.syncT', JSON.stringify(t));
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.run().catch(() => {}), 800);
  },
  // 이 기기의 찜·메모. 시각이 없는 예전 것은 1 (서버에 더 새로운 것이 있으면 서버를 따름)
  doc() {
    const t = this.times(), stars = Stars.all(), meta = Stars.meta(), memos = Memos.all();
    const d = { stars: {}, memos: {} };
    for (const c of new Set([...stars, ...Object.keys(t.stars)])) {
      const m = meta[c] || {};
      d.stars[c] = { t: t.stars[c] || 1, on: stars.has(c), name: m.name || '', surge_day: m.surge_day || '', mode: m.mode || '', mute: !!m.mute, alertFrom: m.alertFrom || '', alertTo: m.alertTo || '' };
    }
    for (const c of new Set([...Object.keys(memos), ...Object.keys(t.memos)])) d.memos[c] = { t: t.memos[c] || 1, text: memos[c] || '' };
    return d;
  },
  apply(server) {
    const mine = this.doc();       // 요청하는 사이 이 기기에서 바꾼 것은 지킴
    const newer = (k) => {
      const out = { ...(server[k] || {}) };
      for (const [c, v] of Object.entries(mine[k])) if (!out[c] || v.t > out[c].t) out[c] = v;
      return Object.entries(out).sort((a, b) => a[1].t - b[1].t);
    };
    const before = localStorage.getItem('pb.starMeta') + localStorage.getItem('pb.stars') + localStorage.getItem('pb.memos');
    const stars = newer('stars'), memos = newer('memos'), meta = Stars.meta();
    for (const [c, v] of stars) if (v.on) meta[c] = { name: v.name, surge_day: v.surge_day, mode: v.mode || 'pb', mute: !!v.mute, alertFrom: v.alertFrom || '', alertTo: v.alertTo || '' };
    localStorage.setItem('pb.starMeta', JSON.stringify(meta));
    localStorage.setItem('pb.stars', JSON.stringify(stars.filter(([, v]) => v.on).map(([c]) => c)));
    localStorage.setItem('pb.memos', JSON.stringify(Object.fromEntries(memos.filter(([, v]) => v.text).map(([c, v]) => [c, v.text]))));
    localStorage.setItem('pb.syncT', JSON.stringify({
      stars: Object.fromEntries(stars.map(([c, v]) => [c, v.t])), memos: Object.fromEntries(memos.map(([c, v]) => [c, v.t])) }));
    if (this.onChange && before !== localStorage.getItem('pb.starMeta') + localStorage.getItem('pb.stars') + localStorage.getItem('pb.memos')) this.onChange();
  },
  async run() {
    if (!this.on || !Settings.ready) return;
    this.apply(await api('/api/state', { method: 'POST', body: JSON.stringify(this.doc()), timeout: 20000 }));
  },
};

function todayKST() {
  return new Date(Date.now() + 9 * 3600e3).toISOString().slice(0, 10);
}
function prevWeekdayKST(fromIso) {
  const base = fromIso ? new Date(fromIso + 'T12:00:00Z') : new Date(Date.now() + 9 * 3600e3);
  base.setUTCDate(base.getUTCDate() - 1);
  while (base.getUTCDay() === 0 || base.getUTCDay() === 6) base.setUTCDate(base.getUTCDate() - 1);
  return base.toISOString().slice(0, 10);
}
function naverUrl(code) {
  return `https://finance.naver.com/item/main.naver?code=${encodeURIComponent(code)}`;
}

// 공유 창 열기: 앱(APK)은 Capacitor Share 플러그인, 휴대폰 브라우저는 Web Share API.
// 열었으면 true, 사용자가 닫았거나 못 열면 false.
async function shareText(text, title) {
  try {
    const cap = window.Capacitor;
    const plug = IN_APP && cap && ((cap.Plugins && cap.Plugins.Share) || (cap.registerPlugin && cap.registerPlugin('Share')));
    if (plug) {
      await plug.share({ title, text, dialogTitle: title });
      return true;
    }
    const touch = window.matchMedia && window.matchMedia('(pointer: coarse)').matches;
    if (touch && navigator.share) {
      await navigator.share({ title, text });
      return true;
    }
  } catch (_) { /* 취소 등 */ }
  return false;
}

// 3분할 매수가: 클립보드에 복사하고 곧바로 공유 창을 연다 (공유 못 하는 PC 는 복사만)
async function copySplit(name, code, close, b) {
  const text = buySplitText(name, code, close, b);
  if (!text) { toast('매수가가 없는 종목입니다', 1600); return; }
  const ok = await copyText(text);
  toast(ok ? `${name || code} 3분할 매수가 복사됨` : '복사 실패', 1600);
  await shareText(text, `${name || code} 3분할 매수가`);
}

async function copyText(text) {
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch (_) { /* fallback */ }
  try {
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.style.cssText = 'position:fixed;left:-9999px;top:0';
    document.body.appendChild(ta);
    ta.select();
    const ok = document.execCommand('copy');
    ta.remove();
    return ok;
  } catch (_) { return false; }
}

// 아래 메뉴: 화면을 옮길 때 기록을 쌓지 않아서, 뒤로 가기가 메뉴를 거꾸로 돌지 않음
document.addEventListener('click', (e) => {
  const a = e.target.closest('.tabbar a');
  if (!a || e.defaultPrevented || e.ctrlKey || e.metaKey || e.shiftKey) return;
  e.preventDefault();
  if (!a.classList.contains('on')) location.replace(a.href);
});

let _toastTimer = null;
// act: {label, run} 을 주면 글 옆에 단추를 붙임 (되돌리기 등)
function toast(msg, ms = 2000, act = null) {
  let el = document.getElementById('pbToast');
  if (!el) {
    el = document.createElement('div');
    el.id = 'pbToast';
    el.className = 'toast';
    document.body.appendChild(el);
  }
  el.textContent = msg;
  el.classList.toggle('act', !!act);
  if (act) {
    const b = document.createElement('button');
    b.type = 'button';
    b.textContent = act.label;
    b.onclick = () => { el.classList.remove('show'); act.run(); };
    el.append(b);
  }
  el.classList.add('show');
  clearTimeout(_toastTimer);
  _toastTimer = setTimeout(() => el.classList.remove('show'), ms);
}

// 화면 테마 (dark / light). <head> 의 한 줄 스크립트가 먼저 적용해 깜빡임 없음
const Theme = {
  get() { return localStorage.getItem('pb.theme') === 'light' ? 'light' : 'dark'; },
  apply() {
    const t = this.get();
    document.documentElement.dataset.theme = t;
    const m = document.querySelector('meta[name=theme-color]');
    if (m) m.content = t === 'light' ? '#ffffff' : '#111827';
    return t;
  },
  toggle() { localStorage.setItem('pb.theme', this.get() === 'light' ? 'dark' : 'light'); return this.apply(); },
};
Theme.apply();
