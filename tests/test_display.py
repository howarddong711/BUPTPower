import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from buptpower import display
from buptpower.app import create
from buptpower.config import Settings
from buptpower.db import Problem, connect, now


def test_private_readonly_room(tmp_path, monkeypatch):
    c = Settings(tmp_path / "web.db", b"k" * 32, mode="local", origin="https://web.test")
    output = tmp_path / "only-result" / "reading.json"
    monkeypatch.setattr(display, "FEED", output)
    app = create(c, worker=False)

    def browser():
        return TestClient(app, base_url=c.origin, headers={"Origin": c.origin})

    a, b = browser(), browser()
    url = "/api/display"
    guest = {"state": "guest"}
    assert a.get(url).json() == guest
    assert a.post(url + "/request", json={}).status_code == 409
    output.parent.mkdir()
    room = ["西土城", "学五楼", "3楼", "5-301"]
    t = now()
    report = dict(
        state="login_window",
        room=room,
        heartbeat=t,
        latest=None,
        samples=0,
        received=None,
        next_check=None,
        ends=None,
    )

    def publish(**kw):
        report.update(kw)
        output.write_text(json.dumps(report))

    publish()
    reply = a.post(url + "/request", json={})
    ref = reply.json()["ref"]
    assert "HttpOnly" in reply.headers["set-cookie"]
    assert a.get(url).json()["state"] == "pending"
    assert b.get(url + "?ref=" + ref).json() == guest
    with connect(c, True) as db:
        display.approve(db, c, ref, t)
        with pytest.raises(Problem):
            display.approve(db, c, ref, t)
    assert a.get(url).json()["state"] == "login_window"
    publish(
        state="monitoring", latest=[t - 60, "9.12"], received=t, samples=1, next_check=t + 21600
    )
    a.get("/api/session")
    b.get("/api/session")
    target = dict(campus="西土城", building="学五楼", number="301", floor=3)
    assert b.post("/api/query", json=target).json() == {"state": "unconnected"}
    assert a.post("/api/query", json=dict(target, number="302")).json() == {"state": "unconnected"}
    assert a.get("/api/session").json()["query"]["guest_used"] is False
    with ThreadPoolExecutor(4) as pool:
        hits = list(pool.map(lambda _: a.post("/api/query", json=target).json(), range(8)))
    assert [v["remaining"] for v in hits if "remaining" in v] == [9.12]
    assert [v["state"] for v in hits].count("login_required") == 7
    assert a.get("/api/session").json()["query"]["guest_used"] is True
    assert "remaining" not in a.get(url).json()
    assert a.get(url).headers["cache-control"] == "no-store"
    assert b.get(url).json() == guest
    assert b.post(url + "/request", json={"room": room, "ref": ref}).json()["state"] == "pending"
    assert "remaining" not in b.get(url).json()
    publish(samples=2, latest=[t, "0"])
    assert a.post("/api/query", json=target).json() == {"state": "login_required"}
    assert "remaining" not in a.get(url).json()
    from buptpower import accounts

    with connect(c, True) as db:
        uid = accounts.email_user(db, c, "test@bupt.edu.cn", t)
        signed = accounts.new_session(db, c, uid, t)
    a.cookies.set("__Host-bp-local-mail", signed)
    assert a.post("/api/query", json=target).json()["remaining"] == 0
    assert a.post("/api/query", json=target).json()["remaining"] == 0
    assert a.get("/api/session").json()["readings"] == []
    assert a.get("/api/session").json()["room"] is None
    b.cookies.set("__Host-bp-local-mail", signed)
    assert b.post("/api/query", json=target).json() == {"state": "unconnected"}
    publish(heartbeat=t - 130)
    assert a.get(url).json()["state"] == "offline"
    publish(room=room[:-1] + ["5-302"])
    assert a.get(url).json() == {"state": "unavailable"}
    output.write_text("broken")
    assert a.get(url).json() == {"state": "unavailable"}
    publish(room=room, heartbeat=t)
    assert a.post(url + "/forget", json={}).json() == guest
    assert a.get(url).json() == guest
    with connect(c, True) as db, pytest.raises(Problem):
        display.approve(db, c, b.get(url).json()["ref"], t + 1850)


def test_single_result_scoped_to_approved_device_and_quota(tmp_path, monkeypatch):
    from buptpower import meter

    c = Settings(
        tmp_path / "web.db",
        b"k" * 32,
        mode="local",
        origin="https://web.test",
        public_meter="https://unused.test/meter",
    )
    target = tmp_path / "private" / "reading.json"
    target.parent.mkdir()
    monkeypatch.setattr(display, "FEED", target)
    monkeypatch.setattr(
        meter, "request", lambda *a, **kw: pytest.fail("private lookup must not call provider")
    )
    app = create(c, worker=False)
    a, b = [TestClient(app, base_url=c.origin, headers={"Origin": c.origin}) for _ in range(2)]
    t = now()
    report = dict(
        room=["西土城", "学五楼", "3楼", "5-301"],
        state="snapshot",
        heartbeat=t,
        received=t,
        latest=[t - 6, "5.234"],
        next_check=None,
        ends=t + 1800,
        samples=1,
    )

    def publish(**kwargs):
        target.write_text(json.dumps({**report, **kwargs}))

    publish()
    endpoint = "/api/query/device"
    for h in (a, b):
        info = h.get("/api/session").json()
        assert not info["query"].get("device")
        assert h.post(endpoint, json={}).json() == {"state": "unavailable"}
    ref = a.post("/api/display/request", json={}).json()["ref"]
    assert "room" not in a.get("/api/display").json()
    assert a.post(endpoint, json={}).json() == {"state": "unavailable"}
    with connect(c, True) as db:
        display.approve(db, c, ref, t)
    assert a.get("/api/session").json()["query"]["device"]
    assert b.post(endpoint, json={}).json() == {"state": "unavailable"}
    for state, fields in [
        ("finished", dict(ends=t - 1)),
        ("stale", dict(latest=[t - c.stale_after - 60, "5.234"])),
        ("stale", dict(latest=[t - c.stale_after, "5.234"])),
        ("stale", dict(received=t - 10)),
        ("unavailable", dict(room=["西土城", "学五楼", "3楼", "5-302"])),
        ("unavailable", dict(samples=0)),
        ("unavailable", dict(ends=None)),
        ("unavailable", dict(next_check=t + 1000)),
        ("unavailable", dict(latest=[t + 600, 1])),
        ("login_timeout", dict(state="login_timeout")),
        ("login_window", dict(state="login_window")),
        ("unavailable", dict(latest=None)),
    ]:
        publish(**fields)
        assert a.post(endpoint, json={}).json() == {"state": state}
        assert not a.get("/api/display").json().get("ready")
        assert not a.get("/api/session").json()["query"]["guest_used"]
    publish()
    view = a.get("/api/display").json()
    assert view["ready"] and "room" not in view and "remaining" not in view
    assert not a.get("/api/session").json()["query"]["guest_used"]
    result = a.post(endpoint, json={}).json()
    assert result["source"] == "private" and result["single"] and result["next_at"] is None
    assert result["room"]["number"] == "301" and result["remaining"] == 5.234
    assert a.post("/api/query", json=result["room"]).json() == {"state": "login_required"}
    assert a.post(endpoint, json={}).json() == {"state": "login_required"}
    reopen = endpoint + "/receipt"
    assert a.get("/api/session").json()["query"]["receipt"]
    assert b.post(reopen, json={}).json() == {"state": "finished"}
    assert a.post(reopen, json={}).json() == result
    publish(latest=[t - 4, "4.912"])
    assert "receipt" not in a.get("/api/session").json()["query"]
    assert a.post(reopen, json={}).json() == {"state": "finished"}
    publish()
    assert a.post("/api/display/forget", json={}).is_success
    assert a.post(reopen, json={}).json() == {"state": "finished"}
    assert not b.get("/api/session").json()["query"]["guest_used"]
    with connect(c) as db:
        for k in ("users", "plans", "readings", "rooms", "notices", "outbox"):
            assert not db.execute("SELECT 1 FROM " + k).fetchone()
