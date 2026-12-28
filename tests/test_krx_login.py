"""KRX 로그인이 거절됐을 때 다시 두드리지 않고 이유를 알려 주는지: python -m pytest tests/test_krx_login.py"""
import json
import os
import sys
import types
from pathlib import Path

import pytest
import requests

os.environ["WEBAPP_TOKEN"] = "t"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from stock_db import SurgeError  # noqa: E402
from webapp import core  # noqa: E402

URL = "https://data.krx.co.kr/login"


@pytest.fixture
def krx(monkeypatch):
    """body: 로그인 주소가 돌려줄 글, calls: 로그인한 횟수"""
    state = types.SimpleNamespace(body="", calls=0)

    class Adapter(requests.adapters.BaseAdapter):
        def send(self, request, **kw):
            state.calls += 1
            r = requests.Response()
            r.status_code, r.url, r.request, r._content = 200, request.url, request, state.body.encode()
            return r

        def close(self):
            pass

    def login_krx(login_id, login_pw, session=None):         # pykrx 의 것과 같은 모양
        session.mount("https://", Adapter())
        return session.post(URL, data={"mbrId": login_id}).json().get("_error_code") == "CD001"

    auth = types.ModuleType("pykrx.website.comm.auth")
    auth.LOGIN_URL, auth.login_krx = URL, login_krx
    comm = types.ModuleType("pykrx.website.comm")
    comm.auth = auth
    for name, mod in (("pykrx", types.ModuleType("pykrx")), ("pykrx.website", types.ModuleType("pykrx.website")),
                      ("pykrx.website.comm", comm), ("pykrx.website.comm.auth", auth)):
        monkeypatch.setitem(sys.modules, name, mod)
    monkeypatch.setattr(core, "_LOGIN", {"at": 0.0, "why": ""})
    core.guard_login()
    state.login = lambda: auth.login_krx("id", "pw", requests.Session())
    return state


@pytest.mark.parametrize("body, said", [
    (json.dumps({"_error_code": "CD999", "_error_message": "비밀번호 오류"}), "CD999 비밀번호 오류"), ("<html>", "HTTP 200")])
def test_refused_login_is_not_repeated(krx, body, said):
    krx.body = body
    for _ in range(5):
        with pytest.raises(SurgeError) as e:
            krx.login()
        assert said in str(e.value)
    assert krx.calls == 1


def test_login_again_after_wait(krx):
    krx.body = json.dumps({"_error_code": "CD999"})
    with pytest.raises(SurgeError):
        krx.login()
    core._LOGIN["at"] -= core.LOGIN_WAIT + 1
    krx.body = json.dumps({"_error_code": "CD001"})
    assert krx.login() is True and krx.login() is True
    assert krx.calls == 3 and not core._LOGIN["why"]
