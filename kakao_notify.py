"""4단계(선택): 카카오톡 '나에게 보내기'로 알림 (본인 카톡 '나와의 채팅'으로 옴).

카카오 메시지는 그림을 직접 붙일 수 없어서, 글 + '차트 보기' 버튼(링크)으로 보냅니다.
버튼은 Slack 을 같이 쓰면 Slack 채널(그림이 올라간 곳), 아니면 네이버 증권 종목 페이지로 갑니다.

처음 한 번:  kakao_login.bat  (python kakao_notify.py login)  → 브라우저 로그인 → 주소창 주소 붙여넣기
시험:        kakao_login.bat test   (python kakao_notify.py test)

토큰은 captures/kakao_token.json 에 저장되고 자동 갱신됩니다 (약 2달 동안 안 쓰면 다시 login).
"""
from __future__ import annotations

import json
import logging
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

log = logging.getLogger("kakao")
AUTH = "https://kauth.kakao.com/oauth/"
API = "https://kapi.kakao.com/v2/api/talk/memo/default/send"
MAX_TEXT = 200          # 카카오 텍스트 템플릿 글자 수 제한


class KakaoError(RuntimeError):
    pass


class Kakao:
    def __init__(self, cfg: dict, token_path: Path):
        k = cfg.get("kakao") or {}
        self.key = str(os.environ.get("KAKAO_REST_API_KEY") or k.get("rest_api_key") or "").strip()
        self.secret = str(os.environ.get("KAKAO_CLIENT_SECRET") or k.get("client_secret") or "").strip()
        self.redirect = str(k.get("redirect_uri") or "https://localhost").strip()
        self.link_url = str(k.get("link_url") or "").strip()
        self.token_path = token_path

    # ------------------------------------------------------------ HTTP
    def _post(self, url: str, data: dict, token: str | None = None) -> dict:
        body = urllib.parse.urlencode(data).encode()
        headers = {"Content-Type": "application/x-www-form-urlencoded;charset=utf-8"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        req = urllib.request.Request(url, data=body, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as e:
            try:
                err = json.loads(e.read().decode("utf-8"))
            except Exception:
                err = {}
            msg = err.get("msg") or err.get("error_description") or err.get("error") or ""
            code = err.get("code", err.get("error_code", ""))
            hint = ""
            if e.code == 401 or code in (-401, "KOE322"):
                hint = " - 토큰이 만료됐습니다. kakao_login.bat 을 다시 실행하세요."
            elif code == -402:
                hint = " - talk_message 동의가 없습니다. kakao_login.bat 을 다시 실행해 동의하세요."
            elif "redirect" in str(msg).lower():
                hint = " - Kakao Developers 에 등록한 Redirect URI 와 config 의 redirect_uri 가 같아야 합니다."
            raise KakaoError(f"HTTP {e.code} {code} {msg}{hint}".strip()) from e
        except urllib.error.URLError as e:
            raise KakaoError(f"인터넷 연결 실패 ({e.reason})") from e

    # ------------------------------------------------------------ 토큰
    def _load(self) -> dict:
        try:
            return json.loads(self.token_path.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _save(self, tok: dict):
        self.token_path.parent.mkdir(parents=True, exist_ok=True)
        self.token_path.write_text(json.dumps(tok, indent=1), encoding="utf-8")

    def login_url(self) -> str:
        q = {"client_id": self.key, "redirect_uri": self.redirect, "response_type": "code",
             "scope": "talk_message"}
        return AUTH + "authorize?" + urllib.parse.urlencode(q)

    def exchange(self, pasted: str):
        """로그인 후 주소창 주소(또는 code 값)로 토큰 발급."""
        pasted = pasted.strip()
        code = urllib.parse.parse_qs(urllib.parse.urlparse(pasted).query).get("code", [pasted])[0]
        data = {"grant_type": "authorization_code", "client_id": self.key,
                "redirect_uri": self.redirect, "code": code}
        if self.secret:
            data["client_secret"] = self.secret
        tok = self._post(AUTH + "token", data)
        self._save(self._stamp(tok, {}))

    @staticmethod
    def _stamp(new: dict, old: dict) -> dict:
        now = time.time()
        tok = dict(old)
        tok["access_token"] = new["access_token"]
        tok["access_expires_at"] = now + int(new.get("expires_in", 21599)) - 300
        if new.get("refresh_token"):       # 갱신 때는 만료가 가까울 때만 새로 줌
            tok["refresh_token"] = new["refresh_token"]
            tok["refresh_expires_at"] = now + int(new.get("refresh_token_expires_in", 5184000))
        return tok

    def access_token(self) -> str:
        if not self.key:
            raise KakaoError("config.yaml 의 kakao.rest_api_key 가 비어 있습니다.")
        tok = self._load()
        if not tok.get("refresh_token"):
            raise KakaoError("카카오 로그인이 아직 안 됐습니다. kakao_login.bat 을 실행하세요.")
        if time.time() < tok.get("access_expires_at", 0):
            return tok["access_token"]
        data = {"grant_type": "refresh_token", "client_id": self.key,
                "refresh_token": tok["refresh_token"]}
        if self.secret:
            data["client_secret"] = self.secret
        tok = self._stamp(self._post(AUTH + "token", data), tok)
        self._save(tok)
        left = (tok.get("refresh_expires_at", 0) - time.time()) / 86400
        if left < 7:
            log.warning("카카오 로그인 만료까지 %.0f일 남음. kakao_login.bat 을 다시 실행하세요.", left)
        return tok["access_token"]

    # ------------------------------------------------------------ 보내기
    def send(self, text: str, link: str = "", button: str = "차트 보기") -> None:
        text = text if len(text) <= MAX_TEXT else text[:MAX_TEXT - 1] + "…"
        url = link or "https://m.stock.naver.com"
        obj = {"object_type": "text", "text": text,
               "link": {"web_url": url, "mobile_web_url": url}, "button_title": button}
        res = self._post(API, {"template_object": json.dumps(obj, ensure_ascii=False)},
                         self.access_token())
        if res.get("result_code", 0) != 0:
            raise KakaoError(f"보내기 실패: {res}")

    def link_for(self, code: str, slack_team: str = "", slack_channel: str = "") -> str:
        if self.link_url:
            return self.link_url.format(code=code, team=slack_team, channel=slack_channel)
        if slack_team and slack_channel:
            return f"https://app.slack.com/client/{slack_team}/{slack_channel}"
        return f"https://m.stock.naver.com/domestic/stock/{code}/total" if code else "https://m.stock.naver.com"


def main(argv=None):
    import datetime as dt
    from capture import load_config

    argv = sys.argv[1:] if argv is None else argv
    base = Path(__file__).resolve().parent
    cfg = load_config(base / "config.yaml")
    k = Kakao(cfg, base / cfg.get("output_dir", "captures") / "kakao_token.json")
    try:
        if not argv or argv[0] == "login":
            if not k.key:
                print("먼저 config.yaml 의 kakao.rest_api_key 를 채우세요 (README_4단계_슬랙.md 참고).")
                return 1
            url = k.login_url()
            print("1) 아래 주소가 브라우저에서 열립니다. 카카오 로그인 → '카카오톡 메시지 전송' 동의.")
            print("   ", url)
            try:
                import webbrowser
                webbrowser.open(url)
            except Exception:
                pass
            print(f"2) 로그인 뒤 '사이트에 연결할 수 없음' 화면이 나와도 정상입니다.")
            print(f"   그때 주소창의 주소 전체({k.redirect}/?code=... 로 시작)를 복사해 아래에 붙여 넣으세요.")
            pasted = input("주소: ")
            k.exchange(pasted)
            print("로그인 완료. 시험 메시지를 보냅니다...")
        k.send(f"✅ 영웅문 패턴 알림 카카오 테스트 ({dt.datetime.now():%m-%d %H:%M})", k.link_for(""))
        print("보냄. 카카오톡 '나와의 채팅'을 확인하세요.")
        return 0
    except KakaoError as e:
        print("실패:", e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
