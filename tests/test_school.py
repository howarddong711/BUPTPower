"""Offline tests for the optional school sign-in, without mail or school requests."""

from dataclasses import replace
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from buptpower import auth, school
from buptpower.config import Settings
from buptpower.db import connect, now
from tests.test_query import client, session


@pytest.fixture
def cfg(tmp_path):
    return Settings(
        tmp_path / "test.sqlite3",
        b"e" * 32,
        mode="local",
        origin="https://site.test",
        cas="https://school.test/cas",
        school_login="enabled",
    )


def test_site_before_registration(cfg):
    h = client(replace(cfg, school_login="pending", cas=""))
    state = session(h)
    assert state["query"]["school"] == {"state": "pending"}
    assert not state["query"]["authorization"] and not state["user"]
    assert h.post("/api/auth/school", json={}).status_code == 409
    assert h.get("/api/auth/cas").status_code == 404
    assert h.get("/api/auth/callback").headers["location"] == "/?school=unavailable"
    for inactive in (
        replace(cfg, cas=""),
        replace(cfg, origin="http://127.0.0.1:8765"),
        replace(cfg, cas="http://school.test"),
        replace(cfg, school_login="invalid"),
        replace(cfg, mode="demo"),
    ):
        with pytest.raises(ValueError):
            inactive.validate()


def test_cancelled_login_goes_back_to_home(cfg):
    h = client(cfg)
    assert session(h)["query"]["school"] == {"state": "available"}
    start = h.post("/api/auth/school", json={})
    assert start.status_code == 200
    page = urlsplit(start.json()["url"])
    assert (page.scheme, page.netloc, page.path) == ("https", "school.test", "/cas/login")
    service = parse_qs(page.query)["service"][0]
    target = urlsplit(service)
    assert (target.netloc, target.path) == ("site.test", "/api/auth/callback")
    assert list(parse_qs(target.query)) == ["state"]
    back = h.get(service)
    assert back.status_code == 303 and back.headers["location"] == "/?school=failed"
    state = session(h)
    assert state["query"]["school"]["state"] == "available"
    assert not state["query"]["guest_used"] and not state["user"]


@pytest.mark.parametrize("member", [None, "example@bupt.cn"])
def test_local_cas_interoperability_without_network(cfg, monkeypatch, member):
    h = client(cfg, member)
    initial = session(h)
    start = h.post("/api/auth/school", json={})
    service = parse_qs(urlsplit(start.json()["url"]).query)["service"][0]
    requests = []

    def school_reply(request):
        assert request.url.host == "school.test"
        assert request.url.path == "/cas/serviceValidate"
        assert request.url.params["service"] == service
        requests.append(request.method)
        return httpx.Response(
            200,
            text=(
                '<cas:serviceResponse xmlns:cas="http://www.yale.edu/tp/cas">'
                "<cas:authenticationSuccess><cas:user>sample-student</cas:user>"
                "</cas:authenticationSuccess></cas:serviceResponse>"
            ),
        )

    fixture = httpx.MockTransport(school_reply)
    monkeypatch.setattr(
        auth,
        "httpx",
        SimpleNamespace(
            Client=lambda **kwargs: httpx.Client(transport=fixture, **kwargs),
            HTTPError=httpx.HTTPError,
        ),
    )
    result = h.get(service + "&ticket=ST-test-only")
    assert result.status_code == 303 and result.headers["location"] == "/?school=verified"
    assert requests == ["GET"]
    info = session(h)
    assert info["user"] == initial["user"]
    assert info["query"]["school"]["state"] == "verified"
    assert not info["query"]["authorization"] and not info["query"]["guest_used"]
    assert "sample-student" not in str(info)
    assert h.post("/api/auth/school/forget", json={}).is_success
    final = session(h)
    assert final["query"] == initial["query"] and final["user"] == initial["user"]
    with connect(cfg) as db:
        for name in ("flows", "rooms", "readings", "meter_grants", "guest_queries"):
            assert not db.execute("SELECT 1 FROM " + name).fetchone()


def test_expiry_does_not_consume_guest_quota(cfg, monkeypatch):
    h = client(cfg)
    session(h)
    start = h.post("/api/auth/school", json={})
    service = parse_qs(urlsplit(start.json()["url"]).query)["service"][0]
    monkeypatch.setattr(school, "now", lambda: now() + 360)
    assert h.get(service).headers["location"] == "/?school=failed"
    assert not session(h)["query"]["guest_used"]
