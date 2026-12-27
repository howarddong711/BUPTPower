import base64
import hashlib
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from buptpower import accounts, meter
from buptpower.app import create
from buptpower.config import Settings
from buptpower.db import connect, now


def test_http_limits_no_redirect(monkeypatch):
    original = httpx.Client

    def provider(req):
        if req.url.path == "/redirect":
            return httpx.Response(302, headers={"location": "https://example.org/"})
        if req.url.path == "/quota":
            return httpx.Response(429, headers={"retry-after": "172800"})
        raise AssertionError("unexpected redirect")

    monkeypatch.setattr(
        httpx, "Client", lambda **kw: original(transport=httpx.MockTransport(provider), **kw)
    )
    with pytest.raises(meter.Failure) as limited:
        meter.request("https://source.test/quota")
    assert limited.value.wait == 172800
    with pytest.raises(meter.Failure) as redirect:
        meter.request("https://source.test/redirect")
    assert redirect.value.kind == "unavailable"


@pytest.fixture
def live(tmp_path, monkeypatch):
    c = Settings(
        tmp_path / "meter.db",
        b"x" * 32,
        mode="local",
        origin="https://site.test",
        meter_authorize="https://source.test/auth",
        meter_token="https://source.test/token",
        meter_url="https://source.test/reading",
        meter_client="example",
    )
    app = create(c, worker=False)
    h = TestClient(app, base_url=c.origin, headers={"Origin": c.origin})
    with connect(c, True) as db:
        uid = accounts.account(db, "member", "同学", now())
        accounts.bind(db, c, uid, "西土城", "学五楼", "305", now() - 3600)
        code = accounts.new_session(db, c, uid, now())
    h.cookies.set("__Host-bp-local-mail", code, domain="site.test", path="/")
    data = h.post("/api/meter/start", json={}).json()
    q = parse_qs(urlsplit(data["url"]).query)
    assert q["code_challenge_method"] == ["S256"]

    def exchange(url, data):
        assert url == c.meter_token
        hsh = hashlib.sha256(data["code_verifier"].encode()).digest()
        assert base64.urlsafe_b64encode(hsh).decode().rstrip("=") == q["code_challenge"][0]
        return {
            "token_type": "Bearer",
            "access_token": "private-sample",
            "refresh_token": "refresh",
            "expires_in": 3600,
        }

    monkeypatch.setattr(meter, "request", exchange)
    path = "/api/meter/callback?code=sample&state=" + q["state"][0]
    assert h.get(path + "bad", follow_redirects=False).headers["location"] == "/?meter=failed"
    assert h.get(path, follow_redirects=False).headers["location"] == "/?meter=ready"
    assert h.get(path, follow_redirects=False).headers["location"] == "/?meter=failed"
    assert "private-sample" not in h.get("/api/session").text
    with connect(c) as db:
        assert b"private-sample" not in db.execute("SELECT secret FROM meter_grants").fetchone()[0]
    return c, h


def test_refresh_and_concurrency(live, monkeypatch):
    c, h = live
    with connect(c, True) as db:
        db.execute("UPDATE meter_grants SET expires=0")
    calls = []

    def read(url, **kwargs):
        calls.append(url)
        if url == c.meter_token:
            assert kwargs["data"]["refresh_token"] == "refresh"
            return {"token_type": "Bearer", "access_token": "renewed", "expires_in": 3600}
        assert kwargs["headers"]["Authorization"] == "Bearer renewed"
        return dict(**kwargs["params"], remaining=7.1, observed=now())

    monkeypatch.setattr(meter, "request", read)
    assert h.post("/api/manual", json={"remaining": 3}).status_code == 409
    with ThreadPoolExecutor(5) as pool:
        list(pool.map(meter.poll, [c] * 10))
    assert calls == [c.meter_token, c.meter_url]
    view = h.get("/api/session").json()
    assert len(view["readings"]) == 1 and view["readings"][0]["source"] == "server"
    assert view["notices"][0]["kind"] == "low"


@pytest.mark.parametrize("kind", ["reauth", "room_mismatch", "limited", "unavailable"])
def test_source_errors(live, monkeypatch, kind):
    c, h = live

    def failed(*args, **kwargs):
        if kind == "room_mismatch":
            return {
                "campus": "西土城",
                "building": "学五楼",
                "number": "306",
                "remaining": 3,
                "observed": now(),
            }
        if kind == "unavailable":
            raise httpx.ReadTimeout("read")
        raise meter.Failure(kind, 86400 if kind == "limited" else 0)

    monkeypatch.setattr(meter, "request", failed)
    t = now()
    meter.poll(c)
    d = h.get("/api/session").json()
    assert d["readings"] == [] and d["room"]["state"] == kind
    assert d["room"]["authorized"] == (kind in ("limited", "unavailable"))
    if kind == "limited":
        assert d["room"]["next_due"] >= t + 86400
        assert h.post("/api/meter/resume", json={}).status_code == 409
        with connect(c, True) as db:
            assert meter.claim(db, c, t + 90000) is None


def test_unsubscribe_and_revoke(live):
    c, h = live

    def prefs(enabled):
        assert h.post(
            "/api/preferences", json={"threshold": 5, "subscribed": enabled, "email_on": False}
        ).is_success

    prefs(False)
    with connect(c, True) as db:
        assert not meter.claim(db, c, now())
    prefs(True)
    with connect(c, True) as db:
        job = meter.claim(db, c, now())
    assert h.post("/api/meter/revoke", json={}).is_success
    with connect(c, True) as db:
        meter.complete(
            db,
            c,
            job,
            now(),
            meter.Reading(
                campus="西土城", building="学五楼", number="305", remaining=5, observed=now()
            ),
        )
        assert not meter.claim(db, c, now() + 86400)
    assert not h.get("/api/session").json()["readings"]


def test_retry_after_dates_and_seconds_respect_larger_wait():
    from email.utils import formatdate

    from buptpower.meter import retry_seconds

    t = 1800000000
    assert retry_seconds(" 128000 ", t) == 128000
    assert retry_seconds(formatdate(t + 2 * 86400, usegmt=True), t) == 2 * 86400
    for value in ("", "not a datetime", "60", "-60", formatdate(t - 42, usegmt=True)):
        assert retry_seconds(value, t) == 86400
