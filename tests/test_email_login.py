import re
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from buptpower import accounts, delivery
from buptpower.app import create
from buptpower.config import Settings
from buptpower.db import Problem, connect, now

SEND = "/api/auth/email/send"
VERIFY = "/api/auth/email/verify"
EMAIL = "test@bupt.edu.cn"


@pytest.fixture
def cfg(tmp_path):
    return Settings(
        tmp_path / "test.db",
        b"x" * 32,
        mode="local",
        smtp_host="smtp.invalid",
        sender="notify@example.org",
    )


def client(cfg):
    return TestClient(
        create(cfg, worker=False), base_url=cfg.origin, headers={"Origin": cfg.origin}
    )


def test_guest(cfg):
    c = replace(cfg, smtp_host="", sender="")
    h = client(c)
    assert h.get("/api/session").json() == {
        "mode": "local",
        "user": None,
        "mail": False,
        "login_domains": ["bupt.edu.cn"],
        "query": {
            "authorization": False,
            "private_feed": False,
            "guest_used": False,
            "plan": None,
            "public_campuses": [],
        },
    }
    assert h.post(SEND, json={"email": EMAIL}).status_code == 503
    assert h.post(VERIFY, json={"email": EMAIL, "code": "000000"}).status_code == 503
    assert h.post("/api/auth/local", json={"code": "ignored"}).status_code == 404
    assert h.post("/api/manual", json={"remaining": 1}).status_code == 401


def send(h, monkeypatch):
    mailbox = []
    monkeypatch.setattr(delivery, "send", lambda *args: mailbox.append(args))
    r = h.post(SEND, json={"email": EMAIL.upper()})
    assert r.json() == {"ok": True}
    assert mailbox[0][1] == EMAIL
    pin = re.search(r"\b[0-9]{6}\b", mailbox[0][3]).group()
    assert pin not in r.text
    return {"email": EMAIL, "code": pin}


def test_registration(cfg, monkeypatch):
    h = client(cfg)
    assert h.post(SEND, json={"email": "a@bupt.edu.cn.invalid"}).status_code == 422
    payload = send(h, monkeypatch)
    assert h.post(SEND, json={"email": EMAIL}).status_code == 429
    assert client(cfg).post(VERIFY, json=payload).status_code == 400
    with connect(cfg) as db:
        assert not db.execute("SELECT 1 FROM users").fetchone()
        assert db.execute("select length(hash) from login_pins").fetchone()[0] == 64
    assert h.post(VERIFY, json=payload).is_success
    assert h.post(VERIFY, json=payload).status_code == 400
    d = h.get("/api/session").json()
    assert d["room"] is None and d["user"]["email"] == EMAIL and not d["user"]["email_on"]
    assert h.post("/api/manual", json={"remaining": 1}).status_code == 403
    r = h.post("/api/binding", json={"campus": "西土城", "building": "学五楼", "number": "301"})
    with connect(cfg, True) as db:
        accounts.approve(db, cfg, r.json()["receipt"], now())
    assert h.get("/api/session").json()["room"]["number"] == "301"


def test_migrate_confirmed_member_only(cfg, monkeypatch):
    h = client(cfg)
    with connect(cfg, True) as db:
        uid = accounts.account(db, "legacy", "test", now())
        accounts.bind(db, cfg, uid, "西土城", "学一楼", "304", now())
        accounts.link_mailbox(db, cfg, uid, EMAIL)
        with pytest.raises(Problem):
            accounts.link_mailbox(db, cfg, uid, "new@bupt.edu.cn")
    payload = send(h, monkeypatch)
    assert h.post(VERIFY, json=payload).is_success
    assert h.get("/api/session").json()["room"]["number"] == "304"
    with connect(cfg) as db:
        assert db.execute("select count(*) from users").fetchone()[0] == 1


@pytest.mark.parametrize("failure", ["ttl", "attempts", "send"])
def test_invalid(cfg, monkeypatch, failure):
    h = client(cfg)
    if failure == "send":

        def fail(*args):
            raise ConnectionError

        monkeypatch.setattr(delivery, "send", fail)
        assert h.post(SEND, json={"email": EMAIL}).status_code == 502
        with connect(cfg) as db:
            assert not db.execute("SELECT 1 FROM login_pins").fetchone()
        return
    payload = send(h, monkeypatch)
    if failure == "ttl":
        with connect(cfg, True) as db:
            db.execute("UPDATE login_pins SET expires=0")
    else:
        wrong = "000000" if payload["code"] != "000000" else "000001"
        for _ in range(5):
            assert h.post(VERIFY, json={**payload, "code": wrong}).status_code == 400
    assert h.post(VERIFY, json=payload).status_code == 400
    assert not h.get("/api/session").json()["user"]
