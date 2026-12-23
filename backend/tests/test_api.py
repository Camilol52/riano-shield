"""Speech-to-text fallback: provider order and errors, with the network mocked."""
import base64

import httpx
import pytest
from fastapi.testclient import TestClient

from shield import api, config

client = TestClient(api.app)


def post(lang="es"):
    return client.post(f"/api/stt?lang={lang}", files={"audio": ("a.webm", b"sound", "audio/webm")})


@pytest.fixture
def keys(monkeypatch):
    def set_(groq="", token="", account=""):
        monkeypatch.setattr(config, "GROQ_API_KEY", groq)
        monkeypatch.setattr(config, "CLOUDFLARE_API_TOKEN", token)
        monkeypatch.setattr(config, "CLOUDFLARE_ACCOUNT_ID", account)
    return set_


def test_stt_without_keys_says_so(keys):
    keys()
    assert post().status_code == 503


def test_stt_cloudflare(keys, monkeypatch):
    keys(token="t", account="acc")
    seen = {}

    def fake(url, **kw):
        seen.update(url=url, **kw["json"])
        return httpx.Response(200, json={"result": {"text": " hola Sofía "}}, request=httpx.Request("POST", url))

    monkeypatch.setattr(api.httpx, "post", fake)
    r = post()
    assert r.status_code == 200 and r.json() == {"text": "hola Sofía"}
    assert "/accounts/acc/" in seen["url"] and seen["language"] == "es" and base64.b64decode(seen["audio"]) == b"sound"


def test_stt_falls_back_to_cloudflare_when_groq_fails(keys, monkeypatch):
    keys(groq="g", token="t", account="acc")

    def fake(url, **kw):
        ok = "cloudflare" in url
        return httpx.Response(200 if ok else 500, json={"result": {"text": "ok"}} if ok else {}, request=httpx.Request("POST", url))

    monkeypatch.setattr(api.httpx, "post", fake)
    assert post("en").json() == {"text": "ok"}
