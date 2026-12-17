from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from buptpower import accounts, auth, delivery, models, monitor
from buptpower.app import create
from buptpower.config import Settings
from buptpower.db import Problem, connect, init, now, token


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
        people = []
        for i in range(n):
            uid = accounts.account(db, token(), "同学" + str(i), now())
            accounts.bind(db, c, uid, "西土城", "学一楼", room, now() - 3600)
            people.append((uid, accounts.new_session(db, c, uid, now())))
        return people


def logged(c, code):
    http = client(c)
    http.cookies.set("bp-local-mail", code, domain="127.0.0.1", path="/")
    return http


def get(http):
    return http.get("/api/session").json()


@pytest.mark.parametrize("trusted", [True, False])
def test_only_trusted_proxy_can_separate_login_rate_limits(cfg, trusted):
    c = replace(
        cfg,
        smtp_host="smtp.invalid",
        sender="test@example.org",
        trusted_proxy="127.0.0.1" if trusted else "",
    )
    http = TestClient(
        create(c, worker=False),
        base_url=c.origin,
        client=("127.0.0.1", 50000),
        headers={"Origin": c.origin},
    )

    def attempt(ip):
        return http.post(
            "/api/auth/email/verify",
            json={"code": "123456", "email": "abc@bupt.edu.cn"},
            headers={"X-Real-IP": ip},
        ).status_code

    for _ in range(10):
        assert attempt("192.0.2.1") == 400
    assert attempt("192.0.2.1") == 429
    assert attempt("192.0.2.2") == (400 if trusted else 429)
    with pytest.raises(ValueError):
        replace(
            cfg, smtp_host="smtp.invalid", sender="test@example.org", trusted_proxy="*"
        ).validate()


def test_same_dorm_with_official_prefix(cfg):
    def room(campus, number):
        return models.Binding(campus=campus, building="学五楼", number=number)

    with connect(cfg, True) as db:
        for number in ("5-305", "305"):
            info = room("西土城", number)
            uid = accounts.account(db, token(), "同学", now())
            accounts.bind(db, cfg, uid, info.campus, info.building, info.number, now())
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

    def save(_):
        return (
            users[0]
            .post("/api/manual", json={"remaining": 8, "observed": timestamp})
            .json()["outcome"]
        )

    timestamp = now()
    with ThreadPoolExecutor(max_workers=6) as pool:
        replies = list(pool.map(save, range(12)))
    assert replies.count("new") == 1 and replies.count("duplicate") == 11
    assert [len(get(h)["notices"]) for h in users] == [1, 1, 0, 0]
    assert all(len(get(h)["readings"]) == 1 for h in users)
    assert get(outside)["readings"] == [] and get(outside)["notices"] == []
    assert "email" not in get(users[0])["room"]
    assert get(users[0])["room"]["subscribers"] == 4
    assert users[0].post("/api/leave", json={}).is_success
    assert get(users[0])["user"] is None
    assert get(users[1])["room"]["subscribers"] == 3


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


def test_removed_client_endpoints(cfg):
    h = logged(cfg, members(cfg)[0][1])
    assert h.get("/collector.zip").status_code == 404
    for path in ("device/pairing", "agent/pair", "agent/claim", "agent/report", "meter/start"):
        assert h.post("/api/" + path, json={}).status_code == 404
    assert not get(h)["room"]["automatic"]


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
    assert h.post("/api/auth/local", json={"code": code}).status_code == 404
    assert (
        h.post(
            "/api/auth/email/send", json={"email": "user@bupt.edu.cn", "password": "never"}
        ).status_code
        == 422
    )
    h = logged(cfg, code)
    assert h.get("/api/session").headers["Cache-Control"] == "no-store"
    assert h.post("/api/manual", json={"remaining": 1, "room": 123}).status_code == 422


def test_membership_expiry_removes_stale_data(cfg):
    uid, key = members(cfg)[0]
    h = logged(cfg, key)

    assert h.post("/api/manual", json={"remaining": 7}).is_success
    with connect(cfg, True) as db:
        accounts.expire(db, cfg, now() + cfg.membership_days * 86400)
        for table in ("meter_grants", "rooms", "readings", "sessions", "notices"):
            assert not db.execute(f"SELECT 1 FROM {table}").fetchone()

    assert get(h)["user"] is None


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
    assert h.post("/api/manual", json={"remaining": 3}).status_code == 403
    receipt = h.post(
        "/api/binding", json={"campus": "西土城", "building": "学一楼", "number": "101"}
    ).json()["receipt"]
    assert get(h)["request"]["receipt"] == receipt
    with connect(c, True) as db:
        accounts.approve(db, c, receipt, now())
        with pytest.raises(Problem):
            accounts.approve(db, c, receipt, now())
    assert get(h)["room"]["number"] == "101"
    assert h.post("/api/manual", json={"remaining": 3}).is_success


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
