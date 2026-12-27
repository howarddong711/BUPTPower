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
