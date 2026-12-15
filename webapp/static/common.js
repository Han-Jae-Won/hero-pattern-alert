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

async function api(path, opts = {}) {
  if (!Settings.server) throw new Error('서버 주소를 설정하세요');
  let res;
  try {
    res = await fetch(Settings.server + path, {
      ...opts,
      headers: { 'X-Token': Settings.token, 'Content-Type': 'application/json', ...(opts.headers || {}) },
    });
  } catch (e) {
    throw new Error('서버에 연결하지 못했습니다. 집 PC 서버가 켜져 있는지, Tailscale 이 연결됐는지 확인하세요.');
  }
  let body = null;
  try { body = await res.json(); } catch (_) { /* 본문 없음 */ }
  if (!res.ok) {
    const msg = body && body.detail ? (typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail)) : res.statusText;
    const err = new Error(msg || ('오류 ' + res.status));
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
