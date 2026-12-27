from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from buptpower import accounts, delivery, meter, plans, sources
from buptpower.app import create
from buptpower.config import Settings
from buptpower.db import connect, now

ROOM = {"campus": "西土城", "building": "学五楼", "number": "301", "floor": 3}
PLAN = dict(room=ROOM, threshold=10, enabled=True, low_alert=True, email_on=True, daily="08:00")


@pytest.fixture
def site(tmp_path):
    return Settings(
        tmp_path / "website.db",
        b"x" * 32,
        mode="local",
        origin="https://site.test",
        smtp_host="example.invalid",
        sender="notify@example.org",
    )


def client(site, address=None):
    h = TestClient(
        create(site, worker=False),
        base_url=site.origin,
        headers={"Origin": site.origin},
        follow_redirects=False,
    )
    if address:
        with connect(site, True) as db:
            uid = accounts.email_user(db, site, address, now())
            h.cookies.set("__Host-bp-local-mail", accounts.new_session(db, site, uid, now()))
    return h


def public(c):
    return replace(c, public_meter="https://open.test/read", public_campuses=("西土城",))


def authorized(c):
    return replace(
        c,
        meter_authorize="https://school.test/login",
        meter_token="https://school.test/token",
        meter_url="https://school.test/read",
        meter_client="test",
    )


def query(h, room=ROOM):
    response = h.post("/api/query", json=room)
    assert response.is_success, response.text
    return response.json()


def session(h):
    return h.get("/api/session").json()


def test_no_source_saves_no_readings_or_identity(site):
    h = client(site)
    assert h.post("/api/query", json=ROOM).status_code == 409
    assert not session(h)["query"]["guest_used"]
    assert query(h) == {"state": "unconnected"}
    assert h.post("/api/query", json=dict(ROOM, floor=4)).status_code == 422
    assert h.post("/api/query", json=dict(ROOM, url="bad")).status_code == 422
    assert h.post("/api/plan", json=PLAN).status_code == 401
    assert not session(h)["query"]["guest_used"]
    assert h.post("/api/query/authorize", json={"room": ROOM}).status_code == 404
    h = client(site, "one@bupt.edu.cn")
    assert query(h) == {"state": "unconnected"}
    for value in ("24:00", "08:60", "8:30", "19:00:01"):
        assert h.post("/api/plan", json=dict(PLAN, daily=value)).status_code == 422
    resp = h.post("/api/plan", json=PLAN)
    assert resp.json() == dict(
        room=ROOM, low_alert=True, daily="08:00", connected=False, next_at=None
    )
    assert session(h)["query"]["plan"] == resp.json() and not session(h)["room"]
    assert not session(client(site, "two@bupt.edu.cn"))["query"]["plan"]
    delivery.tick(site)
    with connect(site) as db:
        for table in ("readings", "rooms", "outbox", "meter_grants", "guest_queries"):
            assert db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0


def test_public_query_single_flight_and_one_guest_success(site, monkeypatch):
    c = public(site)
    calls = []

    def provider(url, **kwargs):
        assert url == c.public_meter and kwargs == dict(params=ROOM)
        calls.append(1)
        return dict(ROOM, observed=now() - 60, remaining=0)

    monkeypatch.setattr(meter, "request", provider)
    a, b = client(c), client(c)
    for h in (a, b):
        assert not session(h)["query"]["guest_used"]
        assert query(h, dict(ROOM, campus="沙河")) == {"state": "unconnected"}
    with ThreadPoolExecutor(6) as pool:
        hits = list(pool.map(lambda _: query(a), range(6)))
    assert [r["remaining"] for r in hits if "remaining" in r] == [0]
    assert query(a) == {"state": "login_required"}
    assert query(b, dict(ROOM, number="5-301"))["remaining"] == 0
    assert session(a)["query"]["guest_used"]
    a.cookies.clear()
    a.cookies.set("__Host-bp-visitor", "fake.invalid")
    assert a.post("/api/query", json=ROOM).status_code == 409
    member = client(c, "test@bupt.edu.cn")
    for _ in range(3):
        assert query(member)["remaining"] == 0
    assert len(calls) == 1
    assert session(member)["room"] is None


@pytest.mark.parametrize("kind", ["room_mismatch", "stale", "unavailable", "limited"])
def test_bad_data_and_limits(site, monkeypatch, kind):
    c = public(site)
    calls = []

    def provider(*args, **kwargs):
        calls.append(1)
        if kind == "limited":
            raise meter.Failure("limited", 90000)
        if kind == "room_mismatch":
            return dict(ROOM, observed=now(), remaining=20, number="302")
        if kind == "stale":
            return dict(ROOM, observed=now() - 30000, remaining=2)
        return dict(ROOM, observed=now(), remaining=-1)

    monkeypatch.setattr(meter, "request", provider)
    h = client(c)
    session(h)
    assert query(h) == {"state": kind}
    assert query(h) == {"state": kind}
    assert not session(h)["query"]["guest_used"]
    if kind == "limited":
        assert query(h, dict(ROOM, number="302")) == {"state": "limited"}
    assert len(calls) == 1
    with connect(c) as db:
        assert not db.execute("SELECT 1 FROM readings").fetchone()


def test_public_plan_no_manual_override_and_delivery(site, monkeypatch):
    c = public(site)
    base = now()
    hits = []

    def provider(url, **kw):
        hits.append(kw["params"])
        return dict(
            ROOM,
            observed=base - 15 if len(hits) == 1 else base + 10801,
            remaining=8 if len(hits) == 1 else 20,
        )

    monkeypatch.setattr(meter, "request", provider)
    time = base
    monkeypatch.setattr(sources, "now", lambda: time)
    a, b = client(c, "first@bupt.edu.cn"), client(c, "second@bupt.edu.cn")
    assert query(a)["remaining"] == 8
    from datetime import UTC, datetime

    daily = datetime.fromtimestamp(base + 28800 + 120, UTC).strftime("%H:%M")
    p = dict(PLAN, daily=daily)
    x = a.post("/api/plan", json=p).json()
    assert x["connected"] and base < x["next_at"] <= base + 120
    assert b.post("/api/plan", json=dict(p, low_alert=False)).is_success
    assert a.post("/api/manual", json={"remaining": 99}).status_code == 409
    assert a.post("/api/plan", json=dict(p, room=dict(ROOM, number="302"))).status_code == 409
    assert session(a)["room"]["subscribers"] == 2 and session(a)["room"]["automatic"]
    assert len(session(a)["notices"]) == 1 and not session(b)["notices"]
    assert session(a)["readings"][-1]["remaining"] == 8
    due = x["next_at"]
    with connect(c, True) as db:
        plans.due(db, c, due - 1)
        assert db.execute("select count(*) from notices where kind='daily'").fetchone()[0] == 0
        plans.due(db, c, due)
        plans.due(db, c, due + 60)
        assert db.execute("select count(*) from notices where kind='daily'").fetchone()[0] == 2
    sent = []
    assert b.post("/api/plan", json=dict(p, enabled=False)).is_success
    while delivery.deliver_one(c, due, lambda *args: sent.append(args)):
        pass
    assert len(sent) == 2 and all(call[1] == "first@bupt.edu.cn" for call in sent)
    assert any("剩余 8 度" in call[3] and "简报" in call[2] for call in sent)
    assert a.post("/api/auth/logout", json={}).is_success
    time = base + 10803
    sources.poll(c)
    sources.poll(c)
    assert len(hits) == 2
    assert session(b)["readings"][-1]["remaining"] == 20
    assert b.post("/api/plan/remove", json={}).is_success
    assert not session(b)["room"] and not session(b)["query"]["plan"]
    assert session(client(c, "first@bupt.edu.cn"))["room"]["subscribers"] == 1


def test_clock_midnight_and_no_duplicates():
    midnight = 36000 * 86400 - 28800
    assert plans.next_time(midnight - 1, "00:00") == midnight
    assert plans.next_time(midnight, "00:00") == midnight + 86400
    assert plans.next_time(midnight, "00:15", 36000) == midnight + 86400 + 900
    assert plans.next_time(midnight, "23:59") == midnight + 86340


def auth_start(h, monitor=False):
    payload = dict(room=ROOM, monitor=monitor)
    url = h.post("/api/query/authorize", json=payload).json()["url"]
    args = parse_qs(urlsplit(url).query)
    assert args["code_challenge_method"] == ["S256"]
    return args["redirect_uri"][0] + "?code=sample&state=" + args["state"][0]


def test_upstream_guest_independent_from_account(site, monkeypatch):
    c = authorized(site)
    hits = []

    def provider(url, **kw):
        hits.append(url)
        if url == c.meter_token:
            assert kw["data"]["grant_type"] == "authorization_code"
            return dict(access_token="sample", token_type="Bearer", expires_in=3600)
        assert kw == {"headers": {"Authorization": "Bearer sample"}, "params": ROOM}
        return dict(ROOM, remaining=9.125, observed=now() - 600)

    monkeypatch.setattr(meter, "request", provider)
    guest, other = client(c), client(c)
    for h in (guest, other):
        session(h)
        assert query(h) == {"state": "authorization_required"}
    assert guest.post("/api/query/authorize", json=dict(room=ROOM, monitor=True)).status_code == 401
    cb = auth_start(guest)
    assert other.get(cb).headers["location"] == "/?lookup=failed" and not hits
    assert guest.get(cb).headers["location"] == "/?lookup=ready"
    assert guest.get(cb).headers["location"] == "/?lookup=failed"
    assert other.post("/api/query/result", json={}).status_code == 409
    assert guest.post("/api/query/result", json={}).json()["remaining"] == 9.125
    assert guest.post("/api/query/result", json={}).status_code == 409
    assert query(guest) == {"state": "login_required"}
    assert not session(guest)["user"]
    with connect(c) as db:
        for table in ("users", "readings", "rooms", "meter_grants", "lookup_flows"):
            assert not db.execute(f"select * from {table}").fetchone()
    assert hits == [c.meter_token, c.meter_url]


def test_provider_requires_opt_in_and_authorized_room(site, monkeypatch):
    c = authorized(site)
    sample = dict(ROOM, remaining=19.82, observed=now() - 300)

    def provider(url, **kw):
        if url == c.meter_token:
            return dict(access_token="sample", token_type="Bearer", expires_in=3600)
        return sample

    monkeypatch.setattr(meter, "request", provider)
    a, b = client(c, "person@bupt.edu.cn"), client(c, "second@bupt.edu.cn")
    assert a.get(auth_start(a)).headers["location"] == "/?lookup=ready"
    assert a.post("/api/query/result", json={}).json()["remaining"] == 19.82
    assert not session(a)["room"]
    sample["number"] = "302"
    assert a.get(auth_start(a, True)).headers["location"] == "/?lookup=room_mismatch"
    assert not session(a)["room"]
    sample["number"] = "301"
    assert not a.post("/api/plan", json=PLAN).json()["connected"]
    assert a.get(auth_start(a, True)).headers["location"] == "/?lookup=ready"
    assert a.post("/api/query/result", json={}).json()["room"] == ROOM
    assert session(a)["query"]["plan"]["connected"]
    assert query(a)["remaining"] == 19.82
    assert query(a, dict(ROOM, number="302")) == {"state": "authorization_required"}
    assert query(b) == {"state": "authorization_required"}
    assert not session(b)["room"]
    assert b.get(auth_start(b, True)).headers["location"] == "/?lookup=ready"
    assert session(a)["room"]["subscribers"] == 2
    assert b.post("/api/meter/revoke", json={}).is_success
    assert not session(b)["room"] and not session(b)["readings"]
    assert session(a)["room"]["subscribers"] == 1
    assert query(b) == {"state": "authorization_required"}
    assert query(a)["remaining"] == 19.82
    callback = auth_start(a, True)
    assert a.post("/api/auth/logout", json={}).is_success
    assert a.get(callback).headers["location"] == "/?lookup=failed"


def test_waiting_subscribers_attach_once_to_a_new_public_source(site, monkeypatch):
    c = public(site)
    a, b = client(site, "a@bupt.edu.cn"), client(site, "b@bupt.edu.cn")
    for h in (a, b):
        assert not h.post("/api/plan", json=dict(PLAN, email_on=False)).json()["connected"]
    calls = []

    def provider(url, **kw):
        calls.append(kw["params"])
        return dict(ROOM, observed=now() - 30, remaining=3)

    monkeypatch.setattr(meter, "request", provider)
    delivery.tick(c)
    delivery.tick(c)
    assert calls == [ROOM]
    for h in (client(c, "a@bupt.edu.cn"), client(c, "b@bupt.edu.cn")):
        d = session(h)
        assert d["room"]["subscribers"] == 2
        assert d["query"]["plan"]["connected"]
        assert [n["kind"] for n in d["notices"]] == ["low"]
        assert query(h)["remaining"] == 3
    assert len(calls) == 1


def test_no_daily_with_stale_data_and_resume_after_reboot(site, monkeypatch):
    c = public(site)
    h = client(c, "daily@bupt.edu.cn")
    t = now()
    monkeypatch.setattr(meter, "request", lambda *a, **k: dict(ROOM, observed=t - 30, remaining=30))
    assert query(h)["remaining"] == 30
    assert h.post("/api/plan", json=PLAN).json()["connected"]
    with connect(c, True) as db:
        db.execute("update plans set next_at=?", (t,))
        db.execute("update readings set observed=?", (t - c.stale_after - 1,))
        plans.due(db, c, t)
        assert not db.execute("select 1 from notices").fetchone()
        db.execute("update readings set observed=?", (t - 30,))
        plans.due(db, c, t)
    with connect(c, True) as db:
        plans.due(db, c, t + 5)
        assert db.execute("select count(*) from notices where kind='daily'").fetchone()[0] == 1
    sent = []
    assert delivery.deliver_one(c, t + 3800, lambda *a: sent.append(a))
    assert not sent


def test_oauth_expiry_and_cross_session_revocation(site, monkeypatch):
    c = authorized(site)
    a = client(c, "owner@bupt.edu.cn")
    b = client(c, "owner@bupt.edu.cn")
    t = now()

    def provider(url, **kw):
        if url == c.meter_token:
            return dict(access_token="temp", token_type="Bearer", expires_in=70)
        return dict(ROOM, remaining=15, observed=t)

    monkeypatch.setattr(meter, "request", provider)
    cb = auth_start(a, True)
    assert b.post("/api/meter/revoke", json={}).is_success
    assert a.get(cb).headers["location"] == "/?lookup=failed"
    assert a.get(auth_start(a, True)).headers["location"] == "/?lookup=ready"
    assert a.post("/api/plan", json=PLAN).json()["connected"]
    monkeypatch.setattr(meter, "now", lambda: t + c.interval + 100)
    meter.poll(c)
    d = session(a)
    assert not d["room"] and not d["query"]["plan"]["connected"]
    assert d["notices"][0]["kind"] == "auth"
    assert query(a)["state"] == "authorization_required"
    with connect(c) as db:
        assert not db.execute("select 1 from meter_grants").fetchone()


def test_pause_and_resume_does_not_change_roommates_or_schedule(site, monkeypatch):
    c = public(site)
    t = now()
    calls = []

    def public_read(*args, **kwargs):
        calls.append(1)
        return dict(ROOM, remaining=4.75, observed=t - 60)

    monkeypatch.setattr(meter, "request", public_read)
    a, b = client(c, "first@bupt.cn"), client(c, "second@163.com")
    assert query(a)["remaining"] == 4.75
    for h in a, b:
        assert h.post("/api/plan", json=dict(PLAN, daily="17:27", threshold=6.8)).is_success
    url = "/api/plan/state"
    assert client(c).post(url, json={"room": ROOM, "enabled": False}).status_code == 401
    assert a.post(url, json={"room": dict(ROOM, number="302"), "enabled": False}).status_code == 409
    for _ in range(2):
        assert a.post(url, json={"room": ROOM, "enabled": False}).json()["next_at"] is None
    first = session(a)
    assert not first["user"]["subscribed"] and first["user"]["email_on"]
    assert first["user"]["threshold"] == 6.8 and first["query"]["plan"]["daily"] == "17:27"
    assert first["query"]["plan"]["low_alert"] and first["room"]["subscribers"] == 1
    assert session(b)["user"]["subscribed"] and session(b)["query"]["plan"]["next_at"]
    with connect(c) as db:
        assert db.execute("SELECT address FROM outbox").fetchall()[0][0] == "second@163.com"
        assert db.execute("SELECT COUNT(*) FROM outbox").fetchone()[0] == 1
    for _ in range(2):
        assert a.post(url, json={"room": ROOM, "enabled": True}).json()["next_at"] > t
    assert session(a)["room"]["subscribers"] == 2
    assert len(session(a)["notices"]) == 1
    assert len(calls) == 1


def test_pause_pending_plan_blocks_activation(site, monkeypatch):
    h = client(site, "user@qq.com")
    assert h.post("/api/plan", json=PLAN).is_success
    url = "/api/plan/state"
    assert h.post(url, json={"room": ROOM, "enabled": False}).is_success
    requested = []

    def fixture(*a, **kw):
        requested.append(1)
        return dict(ROOM, remaining=45, observed=now() - 30)

    monkeypatch.setattr(meter, "request", fixture)
    c = public(site)
    plans.pending(c, now())
    assert not requested
    assert h.post(url, json={"room": ROOM, "enabled": True}).is_success
    plans.pending(c, now())
    assert len(requested) == 1 and session(h)["room"]["number"] == "301"
    assert h.post("/api/plan/remove", json={}).is_success
    assert h.post(url, json={"room": ROOM, "enabled": True}).status_code == 409


def test_prevent_delayed_low_alert_when_reading_expires(site, monkeypatch):
    c = public(site)
    t = now()
    h = client(c, "user@bupt.cn")
    monkeypatch.setattr(
        meter, "request", lambda *a, **kw: dict(ROOM, remaining=0, observed=t - c.stale_after + 240)
    )
    assert query(h)["remaining"] == 0
    assert h.post("/api/plan", json=PLAN).is_success
    sent = []
    assert delivery.deliver_one(c, t + 300, lambda *args: sent.append(args))
    assert not sent
    with connect(c) as db:
        assert not db.execute("SELECT 1 FROM outbox").fetchone()
