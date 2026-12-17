from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from buptpower import accounts, auth, delivery, models, monitor
from buptpower.app import create
from buptpower.config import Settings
from buptpower.db import Problem, connect, init, now


@pytest.fixture
def cfg(tmp_path):
    c = Settings(
        db=tmp_path / "power.db", key=b"k" * 32, mode="local", interval=3600, stale_after=7200
    )
    init(c)
    return c


def client(c):
    return TestClient(create(c, worker=False), base_url=c.origin, headers={"Origin": c.origin})


def members(c, n=1, room="101"):
    with connect(c, True) as db:
        return [
            accounts.invite(db, c, "同学" + str(i), "西土城", "学一楼", room, now() - 3600)
            for i in range(n)
        ]


def logged(c, code):
    http = client(c)
    assert http.post("/api/auth/local", json={"code": code}).is_success
    return http


def get(http):
    return http.get("/api/session").json()


def link(http):
    code = http.post("/api/device/pairing", json={}).json()["code"]
    paired = http.post("/api/agent/pair", json={"code": code})
    assert paired.json()["room"]["number"] == "101"
    assert http.post("/api/agent/pair", json={"code": code}).status_code == 403
    return {"Authorization": "Bearer " + paired.json()["device"]}


@pytest.mark.parametrize("trusted", [True, False])
def test_only_trusted_proxy_can_separate_login_rate_limits(cfg, trusted):
    c = replace(cfg, trusted_proxy="127.0.0.1" if trusted else "")
    http = TestClient(
        create(c, worker=False),
        base_url=c.origin,
        client=("127.0.0.1", 50000),
        headers={"Origin": c.origin},
    )

    def attempt(ip):
        return http.post(
            "/api/auth/local", json={"code": "invalid-code"}, headers={"X-Real-IP": ip}
        ).status_code

    for _ in range(10):
        assert attempt("192.0.2.1") == 401
    assert attempt("192.0.2.1") == 429
    assert attempt("192.0.2.2") == (401 if trusted else 429)
    with pytest.raises(ValueError):
        replace(cfg, trusted_proxy="*").validate()


def test_same_dorm_with_official_prefix(cfg):
    def room(campus, number):
        return models.Binding(campus=campus, building="学五楼", number=number)

    with connect(cfg, True) as db:
        for number in ("5-305", "305"):
            info = room("西土城", number)
            accounts.invite(db, cfg, "同学", info.campus, info.building, info.number, now())
        assert db.execute("SELECT count(*) FROM rooms").fetchone()[0] == 1
        assert db.execute("SELECT number FROM rooms").fetchone()[0] == "305"
    assert room("沙河", "5-305").number == "5-305"
    assert room("西土城", "5-003").number == "003"
    with pytest.raises(ValueError):
        room("西土城", "6-305")


def test_demo_personal_and_private(cfg):
    c = replace(cfg, mode="demo", db=cfg.db.with_name("demo.db"))
    a, b = client(c), client(c)
    for h in (a, b):
        assert h.post("/api/auth/demo", json={}).status_code == 200
    assert a.post("/api/demo", json={"action": "low"}).is_success
    assert get(a)["notices"][0]["kind"] == "low"
    assert len(get(b)["notices"]) == 1
    assert a.post("/api/demo", json={"action": "switch"}).is_success
    assert get(a)["user"]["threshold"] == 5
    assert get(a)["notices"] == []
    assert a.post("/api/demo", json={"action": "switch"}).is_success
    assert get(a)["notices"][0]["kind"] == "low"
    assert a.post("/api/demo", json={"action": "recover"}).is_success
    assert get(a)["notices"][0]["kind"] == "recovered"
    assert a.post("/api/demo", json={"action": "stale"}).is_success
    assert get(a)["notices"][0]["kind"] == "stale"
    assert a.post("/api/demo", json={"action": "reset"}).is_success
    assert get(a)["readings"][-1]["remaining"] == 36.48
    assert a.post("/api/device/pairing", json={}).status_code == 404
    assert not get(a)["mail"]


def test_one_read_four_subscribers_no_cross_room(cfg):
    group = members(cfg, 4)
    users = [logged(cfg, key) for _, key in group]
    outside = logged(cfg, members(cfg, 1, "102")[0][1])
    for i, h in enumerate(users):
        assert h.post(
            "/api/preferences",
            json={"threshold": 10 if i < 2 else 5, "subscribed": True, "email_on": False},
        ).is_success
    authz = link(users[0])
    another = link(users[1])

    def poll(i):
        return (
            users[i % 2].post("/api/agent/claim", headers=[authz, another][i % 2], json={}).json()
        )

    with ThreadPoolExecutor(max_workers=6) as pool:
        replies = list(pool.map(poll, range(12)))
    leases = [r["lease"] for r in replies if r["status"] == "collect"]
    assert len(leases) == 1
    payload = {"status": "ok", "lease": leases[0], "remaining": 8, "observed": now()}
    assert users[1].post("/api/agent/report", headers=another, json=payload).status_code == 409
    assert users[0].post("/api/agent/report", headers=authz, json=payload).json() == {
        "outcome": "new"
    }
    assert users[0].post("/api/agent/report", headers=authz, json=payload).status_code == 409
    assert [len(get(h)["notices"]) for h in users] == [1, 1, 0, 0]
    assert all(len(get(h)["readings"]) == 1 for h in users)
    assert get(outside)["readings"] == [] and get(outside)["notices"] == []
    assert "email" not in get(users[0])["room"]
    assert get(users[0])["room"]["subscribers"] == 4
    assert users[0].post("/api/leave", json={}).is_success
    assert get(users[0])["user"] is None
    assert users[0].post("/api/agent/claim", json={}, headers=authz).status_code == 401
    assert get(users[1])["room"]["subscribers"] == 3
    assert poll(1)["status"] == "waiting"


def test_restart_and_source_age(cfg):
    uid, code = members(cfg)[0]
    http = logged(cfg, code)
    t = now()
    for stamp, level, outcome in [
        (t - 5, 8, "new"),
        (t - 5, 8, "duplicate"),
        (t - 10, 22, "older"),
        (t - 4, 7, "new"),
        (t - 3, 19, "new"),
    ]:
        r = http.post("/api/manual", json={"observed": stamp, "remaining": level})
        assert r.json()["outcome"] == outcome
    assert [n["kind"] for n in get(http)["notices"]] == ["recovered", "low"]
    assert http.post("/api/manual", json={"observed": t - 3, "remaining": 3}).status_code == 409
    for bad in (
        {"remaining": -1},
        {"remaining": True},
        {"remaining": "12"},
        {"remaining": 2, "observed": t + 500},
    ):
        assert http.post("/api/manual", json=bad).status_code == 422
    with connect(cfg, True) as db:
        monitor.maintain(db, cfg, t + 7500)
        monitor.maintain(db, cfg, t + 8000)
    second = logged(cfg, code)
    assert len(get(second)["readings"]) == 3
    assert [n["kind"] for n in get(second)["notices"]].count("stale") == 1
    assert second.post("/api/seen", json={}).is_success
    assert not any(n["seen"] == 0 for n in get(second)["notices"])
    assert second.post("/api/auth/logout", json={}).is_success
    assert get(second)["user"] is None


@pytest.mark.parametrize("reason", ["reauth", "limited", "timeout", "room_mismatch", "unavailable"])
def test_failed_lease_and_takeover(cfg, reason):
    a, b = [logged(cfg, key) for _, key in members(cfg, 2)]
    first = link(a)
    link(b)
    task = a.post("/api/agent/claim", json={}, headers=first).json()
    if reason == "timeout":
        with connect(cfg, True) as db:
            monitor.maintain(db, cfg, now() + 240)
    else:
        assert a.post(
            "/api/agent/report", json={"lease": task["lease"], "status": reason}, headers=first
        ).is_success
    assert get(b)["room"]["state"] == reason
    with connect(cfg, True) as db:
        devices = db.execute(
            "SELECT d.*,u.room FROM devices d JOIN users u ON u.id=d.user ORDER BY d.id"
        ).fetchall()
        assert monitor.claim(db, cfg, devices[1], now())["status"] != "collect"
        later = now() + 90000
        db.execute("UPDATE devices SET seen=?", (later,))
        if reason == "limited":
            assert monitor.claim(db, cfg, devices[0], later)["status"] == "limited"
            assert monitor.claim(db, cfg, devices[1], later)["status"] != "collect"
        elif reason in ("room_mismatch", "reauth"):
            assert monitor.claim(db, cfg, devices[1], later)["status"] == "collect"
        else:
            assert monitor.claim(db, cfg, devices[0], later)["status"] == "collect"


def test_no_subscribers_no_sampling(cfg):
    h = logged(cfg, members(cfg)[0][1])
    authz = link(h)
    assert h.post(
        "/api/preferences", json={"subscribed": False, "threshold": 9, "email_on": False}
    ).is_success
    assert h.post("/api/agent/claim", json={}, headers=authz).json() == {"status": "paused"}
    assert h.post("/api/device/revoke", json={}).is_success
    assert h.post("/api/agent/claim", json={}, headers=authz).status_code == 401


def test_mail_verification_queue_retry_cancel(cfg, monkeypatch):
    c = replace(cfg, smtp_host="smtp.invalid", sender="power@example.org")
    h = logged(c, members(c)[0][1])
    mail = []
    monkeypatch.setattr(delivery, "send", lambda *args: mail.append(args))
    assert h.post("/api/email/send", json={"email": "alice@example.org"}).is_success
    pin = mail[0][3].split(" ")[1].split("，")[0]
    assert (
        h.post(
            "/api/email/verify", json={"code": "999999" if pin != "999999" else "123456"}
        ).status_code
        == 400
    )
    assert h.post("/api/email/verify", json={"code": pin}).is_success
    assert h.post("/api/email/verify", json={"code": pin}).status_code == 400
    assert h.post("/api/manual", json={"remaining": 1, "observed": now() - 100}).is_success
    t = now()

    def fail(*args):
        raise ConnectionError()

    assert delivery.deliver_one(c, t, fail)
    assert not delivery.deliver_one(c, t + 5, fail)
    assert delivery.deliver_one(c, t + 61, lambda *args: mail.append(args))
    assert mail[-1][1] == "alice@example.org"
    assert not delivery.deliver_one(c, t + 62, fail)
    assert h.post("/api/manual", json={"remaining": 23}).is_success
    assert h.post(
        "/api/preferences", json={"subscribed": False, "threshold": 10, "email_on": True}
    ).is_success
    assert not delivery.deliver_one(c, t + 65, fail)


def test_local_isolation_and_inputs(cfg):
    code = members(cfg)[0][1]
    h = client(cfg)
    assert h.post("/api/auth/demo", json={}).status_code == 404
    assert h.post("/api/manual", json={"remaining": 1}).status_code == 401
    assert h.get("/api/session", headers={"host": "attacker.invalid"}).status_code == 400
    assert (
        h.post(
            "/api/auth/local", json={"code": code}, headers={"Origin": "https://other.invalid"}
        ).status_code
        == 403
    )
    assert h.post("/api/auth/local", content="invalid").status_code == 415
    assert h.post("/api/auth/local", json={"code": code, "password": "never"}).status_code == 422
    assert h.post("/api/auth/local", json={"code": code}).is_success
    assert h.get("/api/session").headers["Cache-Control"] == "no-store"
    assert h.post("/api/manual", json={"remaining": 1, "room": 123}).status_code == 422
    assert h.post("/api/device/pairing", json={}).is_success
    for _ in range(8):
        h.post("/api/auth/local", json={"code": "invalid-code"})
    assert h.post("/api/auth/local", json={"code": code}).is_success
    assert h.post("/api/auth/local", json={"code": code}).status_code == 429


def test_membership_expiry_removes_stale_data(cfg):
    uid, key = members(cfg)[0]
    h = logged(cfg, key)
    device = link(h)
    assert h.post("/api/manual", json={"remaining": 7}).is_success
    with connect(cfg, True) as db:
        accounts.expire(db, cfg, now() + cfg.membership_days * 86400)
        for table in ("devices", "rooms", "readings", "sessions", "notices"):
            assert not db.execute(f"SELECT 1 FROM {table}").fetchone()
    assert h.post("/api/agent/claim", headers=device, json={}).status_code == 401
    assert h.post("/api/auth/local", json={"code": key}).status_code == 401


def test_cas_single_use_flow_and_review(cfg, monkeypatch):
    c = replace(
        cfg,
        mode="campus",
        db=cfg.db.with_name("campus.db"),
        origin="https://power.example.org",
        cas="https://auth.example.org/cas",
    )
    h = client(c)
    start = h.get("/api/auth/cas", follow_redirects=False)
    service = parse_qs(urlsplit(start.headers["location"]).query)["service"][0]
    calls = []

    def validate(c, state, ticket):
        calls.append(ticket)
        return "test-identity"

    monkeypatch.setattr(auth, "validate", validate)
    callback = service + "&ticket=ST-test-only"
    assert client(c).get(callback, follow_redirects=False).headers["location"] == "/?login=failed"
    assert h.get(callback, follow_redirects=False).headers["location"] == "/"
    assert h.get(callback, follow_redirects=False).headers["location"] == "/?login=failed"
    assert calls == ["ST-test-only"]
    assert get(h)["room"] is None
    assert h.post("/api/device/pairing", json={}).status_code == 403
    receipt = h.post(
        "/api/binding", json={"campus": "西土城", "building": "学一楼", "number": "101"}
    ).json()["receipt"]
    assert get(h)["request"]["receipt"] == receipt
    with connect(c, True) as db:
        accounts.approve(db, c, receipt, now())
        with pytest.raises(Problem):
            accounts.approve(db, c, receipt, now())
    assert get(h)["room"]["number"] == "101"
    assert h.post("/api/manual", json={"remaining": 3}).status_code == 404


def test_cas_xml_without_network(cfg, monkeypatch):
    xml = '<cas:serviceResponse xmlns:cas="http://www.yale.edu/tp/cas"><cas:authenticationSuccess><cas:user>example</cas:user></cas:authenticationSuccess></cas:serviceResponse>'
    data = iter([xml, xml.replace("Success", "Failure"), "<a/>", "<!DOCTYPE a>" + xml, "z" * 65537])

    class FakeTransport:
        status_code = 200

        def __init__(self, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def stream(self, method, url, params):
            assert params["service"] == cfg.origin + "/api/auth/callback?state=test"
            return self

        def iter_bytes(self):
            yield next(data).encode()

    monkeypatch.setattr(auth.httpx, "Client", FakeTransport)
    assert len(auth.validate(cfg, "test", "ST-demo")) == 64
    for _ in range(4):
        with pytest.raises(Problem):
            auth.validate(cfg, "test", "ST-demo")


def test_guard_mode_key_and_origin(cfg):
    with pytest.raises(RuntimeError):
        init(replace(cfg, key=b"b" * 32))
    for kv in (
        {"mode": "campus"},
        {"interval": 10},
        {"origin": "http://example.com"},
        {"key": b"bad"},
    ):
        with pytest.raises(ValueError):
            replace(cfg, **kv).validate()
