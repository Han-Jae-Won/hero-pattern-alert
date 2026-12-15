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

const fmt = {
  won: (v) => (v == null ? '-' : Math.round(v).toLocaleString('ko-KR')),
  pct: (v, sign = true) => (v == null ? '-' : (sign && v > 0 ? '+' : '') + Number(v).toFixed(1) + '%'),
  md: (d) => (d ? d.slice(5).replace('-', '/') : ''),
};

function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

// 조회 결과 목록 (차트 화면의 이전·다음 종목 이동용)
const ResultList = {
  get() { try { return JSON.parse(localStorage.getItem('pb.list') || '[]'); } catch (_) { return []; } },
  set(items, params) { localStorage.setItem('pb.list', JSON.stringify(items.map((x) => ({ code: x.code, name: x.name, surge_day: x.surge_day })))); localStorage.setItem('pb.params', JSON.stringify(params || {})); },
  params() { try { return JSON.parse(localStorage.getItem('pb.params') || '{}'); } catch (_) { return {}; } },
};
// 차트를 본 종목 (목록에서 흐리게 표시). 최근 300개
const Seen = {
  all() { try { return new Set(JSON.parse(localStorage.getItem('pb.seen') || '[]')); } catch (_) { return new Set(); } },
  add(code) { const s = [...this.all()].filter((c) => c !== code); s.push(code); localStorage.setItem('pb.seen', JSON.stringify(s.slice(-300))); },
};
