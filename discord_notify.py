"""디스코드로 알림 보내기 (선택, notify.channels 에 discord). 추가 설치 없음(urllib).

두 방법 중 하나:
  1) 봇 토큰 + 채널 ID  (discord.bot_token, discord.channel_id)  ← 디스코드 봇
  2) 웹훅 주소          (discord.webhook_url)                     ← 봇 없이 더 간단
그림(차트)도 같이 올립니다. 글은 2000자까지.

  python discord_notify.py              연결 확인 + 테스트 글 (discord_test.bat)
  python discord_notify.py 그림.png      테스트 글 + 그림
"""
from __future__ import annotations

import json
import os
import re
import sys
import uuid
import urllib.error
import urllib.request
from pathlib import Path

API = "https://discord.com/api/v10"
UA = "DiscordBot (https://github.com, 1.0) hero-pattern-alert"

HINTS = {
    401: "봇 토큰이 틀렸습니다. Developer Portal > Bot > Reset Token 으로 받은 토큰을 그대로 넣으세요.",
    403: "봇이 그 채널에 글을 쓸 권한이 없습니다. 봇을 서버에 초대할 때 'Send Messages', 'Attach Files' 권한을 주고, 채널 권한도 확인하세요.",
    404: "채널 ID(또는 웹훅 주소)가 틀렸습니다. 디스코드 설정 > 고급 > 개발자 모드를 켜고 채널 우클릭 > 채널 ID 복사.",
    429: "디스코드가 잠시 막았습니다(너무 자주 보냄). 잠시 뒤 다시 시도됩니다.",
}

# Slack 형식 글 → 디스코드 형식
EMOJI = {":rotating_light:": "🚨", ":repeat:": "🔁", ":white_check_mark:": "✅", ":warning:": "⚠️",
         ":x:": "❌", ":test_tube:": "🧪"}


def to_discord(text: str) -> str:
    for k, v in EMOJI.items():
        text = text.replace(k, v)
    text = re.sub(r"(?<![*\w])\*([^*\n]+)\*(?![*\w])", r"**\1**", text)      # *굵게* → **굵게**
    text = re.sub(r"(?<![_\w])_([^_\n]+)_(?![_\w])", r"*\1*", text)          # _기울임_ → *기울임*
    return text[:2000]


class DiscordError(RuntimeError):
    pass


class Discord:
    def __init__(self, bot_token: str = "", channel_id: str = "", webhook_url: str = "", timeout: float = 20.0):
        self.token = (bot_token or "").strip()
        self.channel = (channel_id or "").strip()
        self.webhook = (webhook_url or "").strip()
        self.timeout = timeout
        if not self.webhook and not (self.token and self.channel):
            raise DiscordError("config.yaml 의 discord.bot_token + discord.channel_id (또는 discord.webhook_url) 를 채우세요.")

    @classmethod
    def from_config(cls, cfg: dict) -> "Discord":
        d = cfg.get("discord") or {}
        return cls(os.environ.get("DISCORD_BOT_TOKEN") or d.get("bot_token") or "",
                   os.environ.get("DISCORD_CHANNEL_ID") or str(d.get("channel_id") or ""),
                   os.environ.get("DISCORD_WEBHOOK_URL") or d.get("webhook_url") or "")

    def _url(self) -> str:
        return (self.webhook + ("&" if "?" in self.webhook else "?") + "wait=true") if self.webhook \
            else f"{API}/channels/{self.channel}/messages"

    def _post(self, body: bytes, ctype: str) -> dict:
        headers = {"Content-Type": ctype, "User-Agent": UA}
        if not self.webhook:
            headers["Authorization"] = f"Bot {self.token}"
        req = urllib.request.Request(self._url(), data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                raw = r.read()
                return json.loads(raw.decode("utf-8")) if raw else {}
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:200]
            raise DiscordError(f"HTTP {e.code} {HINTS.get(e.code, '')} {detail}".strip()) from e
        except urllib.error.URLError as e:
            raise DiscordError(f"인터넷 연결 실패 ({e.reason})") from e

    def send(self, text: str, image: Path | None = None) -> str:
        payload = {"content": to_discord(text), "allowed_mentions": {"parse": []}}
        if not image or not Path(image).exists():
            self._post(json.dumps(payload).encode("utf-8"), "application/json")
            return "글"
        b = uuid.uuid4().hex
        name = Path(image).name.encode("ascii", "replace").decode().replace("?", "_")
        parts = [
            f"--{b}\r\nContent-Disposition: form-data; name=\"payload_json\"\r\n"
            f"Content-Type: application/json\r\n\r\n".encode() + json.dumps(payload).encode("utf-8") + b"\r\n",
            f"--{b}\r\nContent-Disposition: form-data; name=\"files[0]\"; filename=\"{name}\"\r\n"
            f"Content-Type: image/png\r\n\r\n".encode() + Path(image).read_bytes() + b"\r\n",
            f"--{b}--\r\n".encode(),
        ]
        try:
            self._post(b"".join(parts), f"multipart/form-data; boundary={b}")
            return "그림+글"
        except DiscordError:
            self._post(json.dumps(payload).encode("utf-8"), "application/json")   # 그림 실패 시 글만
            return "글(그림 실패)"


def main(argv=None) -> int:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from capture import load_config
    argv = sys.argv[1:] if argv is None else argv
    base = Path(__file__).resolve().parent
    try:
        d = Discord.from_config(load_config(base / "config.yaml"))
        how = d.send("✅ 영웅문 패턴 알림 테스트 (디스코드)", Path(argv[0]) if argv else None)
        print("디스코드 전송 성공:", how)
        return 0
    except DiscordError as e:
        print("디스코드 전송 실패:", e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
