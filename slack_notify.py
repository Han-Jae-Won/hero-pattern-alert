"""4단계: Slack 으로 알림 보내기 (봇 토큰 방식, 추가 설치 없음).

Incoming Webhook 은 글만 보낼 수 있고 이미지를 올릴 수 없어서 봇 토큰(xoxb-...)을 씁니다.
이미지는 Slack 의 새 업로드 방식(files.getUploadURLExternal → 업로드 → files.completeUploadExternal)으로 올립니다.
(옛 files.upload 는 Slack 이 없앴습니다.)

필요한 봇 권한(Bot Token Scopes): chat:write, files:write  (메시지 지우기 slack_clear.bat 은 channels:history 또는 groups:history 추가)
봇을 알림 채널에 초대해야 합니다: 채널에서  /invite @봇이름

  python slack_notify.py              설정 확인 + 테스트 글 1개
  python slack_notify.py 그림.png      테스트 글 + 그림 1장
"""
from __future__ import annotations

import json
import logging
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

log = logging.getLogger("slack")
API = "https://slack.com/api/"

# Slack 오류 코드 → 한글 안내
HINTS = {
    "invalid_auth": "토큰이 틀렸습니다. xoxb- 로 시작하는 Bot User OAuth Token 을 그대로 넣었는지 확인하세요.",
    "not_authed": "토큰이 비어 있습니다. config.yaml 의 slack.bot_token 을 채우세요.",
    "account_inactive": "토큰이 취소됐거나 앱이 삭제됐습니다. 앱을 다시 설치하고 새 토큰을 넣으세요.",
    "token_revoked": "토큰이 취소됐습니다. 앱을 다시 설치하고 새 토큰을 넣으세요.",
    "channel_not_found": "채널 ID 가 틀렸거나 봇이 볼 수 없는 채널입니다. 채널 ID(C로 시작)를 확인하고 봇을 초대하세요.",
    "not_in_channel": "봇이 채널에 없습니다. 알림 채널에서  /invite @봇이름  을 입력하세요.",
    "missing_scope": "봇 권한이 부족합니다. chat:write, files:write 를 추가하고 앱을 다시 설치(Reinstall)하세요.",
    "ratelimited": "Slack 이 잠시 막았습니다(너무 자주 보냄). 잠시 뒤 다시 시도됩니다.",
}


class SlackError(RuntimeError):
    pass


class Slack:
    def __init__(self, token: str, channel_id: str, timeout: float = 20.0):
        self.token = (token or "").strip()
        self.channel = (channel_id or "").strip()
        self.timeout = timeout
        self.team_id = ""

    @classmethod
    def from_config(cls, cfg: dict) -> "Slack":
        s = cfg.get("slack") or {}
        token = os.environ.get("SLACK_BOT_TOKEN") or s.get("bot_token") or ""
        channel = os.environ.get("SLACK_CHANNEL_ID") or s.get("channel_id") or ""
        return cls(str(token), str(channel))

    # ------------------------------------------------------------ 기본 호출
    def _call(self, method: str, data: dict) -> dict:
        if not self.token:
            raise SlackError(HINTS["not_authed"])
        body = urllib.parse.urlencode({k: v for k, v in data.items() if v is not None}).encode()
        req = urllib.request.Request(API + method, data=body, headers={
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/x-www-form-urlencoded; charset=utf-8",
        })
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                res = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 429:
                raise SlackError(HINTS["ratelimited"]) from e
            raise SlackError(f"{method}: HTTP {e.code}") from e
        except urllib.error.URLError as e:
            raise SlackError(f"{method}: 인터넷 연결 실패 ({e.reason})") from e
        if not res.get("ok"):
            err = res.get("error", "unknown")
            raise SlackError(f"{method}: {err} - {HINTS.get(err, '')}".rstrip(" -"))
        return res

    def check(self) -> str:
        """토큰 확인. 봇 이름을 돌려준다."""
        if not self.channel:
            raise SlackError("채널 ID 가 비어 있습니다. config.yaml 의 slack.channel_id 를 채우세요.")
        if not self.channel[:1] in "CGD":
            raise SlackError(f"채널 ID 형식이 아닙니다: {self.channel} (#이름 말고 C로 시작하는 ID)")
        res = self._call("auth.test", {})
        self.team_id = res.get("team_id", "")
        return f"{res.get('user', '?')} @ {res.get('team', '?')}"

    # ------------------------------------------------------------ 보내기
    def post_text(self, text: str) -> dict:
        return self._call("chat.postMessage", {"channel": self.channel, "text": text})

    def post_image(self, path: Path, text: str, title: str | None = None) -> dict:
        """그림 1장 + 글을 채널에 올린다."""
        path = Path(path)
        data = path.read_bytes()
        up = self._call("files.getUploadURLExternal",
                        {"filename": path.name, "length": str(len(data))})
        req = urllib.request.Request(up["upload_url"], data=data, method="POST",
                                     headers={"Content-Type": "application/octet-stream"})
        try:
            with urllib.request.urlopen(req, timeout=max(self.timeout, 60)) as r:
                if r.status != 200:
                    raise SlackError(f"그림 업로드 실패: HTTP {r.status}")
        except urllib.error.URLError as e:
            raise SlackError(f"그림 업로드 실패: {e}") from e
        files = json.dumps([{"id": up["file_id"], "title": title or path.stem}], ensure_ascii=False)
        return self._call("files.completeUploadExternal",
                          {"files": files, "channel_id": self.channel, "initial_comment": text})

    def send(self, text: str, image: Path | None = None) -> str:
        """그림이 있으면 그림과 함께, 그림 업로드가 실패하면 글만이라도 보낸다. 보낸 방식을 돌려준다."""
        if image and Path(image).exists():
            try:
                self.post_image(Path(image), text)
                return "그림+글"
            except SlackError as e:
                log.warning("그림 업로드 실패, 글만 보냅니다: %s", e)
        self.post_text(text)
        return "글"


def main(argv=None):
    import datetime as dt
    from capture import load_config

    argv = sys.argv[1:] if argv is None else argv
    base = Path(__file__).resolve().parent
    cfg = load_config(base / "config.yaml")
    sl = Slack.from_config(cfg)
    try:
        print("봇:", sl.check())
        print("채널:", sl.channel)
        img = Path(argv[0]) if argv else None
        how = sl.send(f"✅ 영웅문 패턴 알림 테스트 ({dt.datetime.now():%Y-%m-%d %H:%M:%S})", img)
        print(f"보냄 ({how}). Slack 채널을 확인하세요.")
        return 0
    except SlackError as e:
        print("실패:", e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
