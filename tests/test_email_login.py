import re
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from buptpower import accounts, delivery
from buptpower.app import create
from buptpower.config import DEFAULT_LOGIN_DOMAINS, Settings, login_domains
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
        "login_domains": ["qq.com", "163.com", "gmail.com", "bupt.edu.cn", "bupt.cn"],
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


def send(h, monkeypatch, address=EMAIL):
    mailbox = []
    monkeypatch.setattr(delivery, "send", lambda *args, **kwargs: mailbox.append(args))
    r = h.post(SEND, json={"email": f" {address.upper()} "})
    assert r.json()["ok"] and 0 < r.json()["expires_in"] <= 600
    assert 0 < r.json()["resend_in"] <= 60
    assert mailbox[0][1] == address
    pin = re.search(r"\b[0-9]{6}\b", mailbox[0][3]).group()
    assert pin not in r.text
    return {"email": address, "code": pin}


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

        def fail(*args, **kwargs):
            raise ConnectionError

        monkeypatch.setattr(delivery, "send", fail)
        reply = h.post(SEND, json={"email": EMAIL})
        assert reply.status_code == 502
        assert 0 < int(reply.headers["retry-after"]) <= 60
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


def test_all_domains_are_independent(cfg, monkeypatch):
    for index, domain in enumerate(DEFAULT_LOGIN_DOMAINS):
        h = client(cfg)
        address = f"test@{domain}"
        payload = send(h, monkeypatch, address)
        with connect(cfg) as db:
            assert db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == index
        assert h.post(VERIFY, json=payload).is_success
        user = h.get("/api/session").json()["user"]
        assert user["login_email"] == user["email"] == address
        assert not user["email_on"] and user["sessions"] == 1
        assert 14 * 86400 - 10 <= user["session_until"] - now() <= 14 * 86400
    with connect(cfg) as db:
        assert db.execute("SELECT COUNT(*) FROM email_accounts").fetchone()[0] == 5
        assert db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 5
        assert not db.execute("SELECT 1 FROM outbox").fetchone()


def test_address_and_domain_validation(cfg, monkeypatch):
    h = client(cfg)
    monkeypatch.setattr(delivery, "send", lambda *args, **kwargs: pytest.fail("unexpected send"))
    for invalid in [
        "a@sub.gmail.com",
        "a@gmail.com.invalid",
        "a@notqq.com",
        "a@foxmail.com",
        "a@@qq.com",
        "a@ｑｑ.com",
        "a@bupt.edu.cn.",
        "Name <a@qq.com>",
        "中文@163.com",
        "a\nb@bupt.cn",
        "a@bupt.cn,b@qq.com",
        None,
    ]:
        assert h.post(SEND, json={"email": invalid}).status_code == 422
        assert h.post(VERIFY, json={"email": invalid, "code": "012345"}).status_code == 422
    domains = login_domains(" QQ.com , bupt.cn,QQ.com, ")
    assert domains == ("qq.com", "bupt.cn")
    custom = client(replace(cfg, login_domains=domains))
    assert custom.get("/api/session").json()["login_domains"] == list(domains)
    assert custom.post(SEND, json={"email": "a@gmail.com"}).status_code == 422
    for invalid in ["", "*.qq.com", "bupt", "a..b.com", "@qq.com", "-example.org"]:
        with pytest.raises(ValueError):
            replace(cfg, login_domains=login_domains(invalid)).validate()


def permit_resend(cfg):
    with connect(cfg, True) as db:
        db.execute("UPDATE limits SET start=start-61")


def test_resend_and_single_use(cfg, monkeypatch):
    h, other = client(cfg), client(cfg)
    old = send(h, monkeypatch)
    r = h.post(SEND, json={"email": EMAIL})
    assert r.status_code == 429 and 0 < int(r.headers["Retry-After"]) <= 60
    permit_resend(cfg)
    new = send(other, monkeypatch)
    assert h.post(VERIFY, json=old).status_code == 400
    assert other.post(VERIFY, json=new).is_success
    assert other.post(VERIFY, json=new).status_code == 400
    with connect(cfg) as db:
        assert not db.execute("SELECT 1 FROM login_pins").fetchone()
        assert db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 1


def test_logout_other_sessions_only(cfg, monkeypatch):
    h, second, unrelated = client(cfg), client(cfg), client(cfg)
    url = "/api/auth/logout-others"
    assert h.post(url, json={}).status_code == 401
    assert h.post(VERIFY, json=send(h, monkeypatch)).is_success
    assert unrelated.post(VERIFY, json=send(unrelated, monkeypatch, "test@bupt.cn")).is_success
    permit_resend(cfg)
    assert second.post(VERIFY, json=send(second, monkeypatch)).is_success
    assert h.get("/api/session").json()["user"]["sessions"] == 2
    assert h.post(url, json={}).is_success
    assert h.get("/api/session").json()["user"]["sessions"] == 1
    assert second.get("/api/session").json()["user"] is None
    assert unrelated.get("/api/session").json()["user"]["login_email"] == "test@bupt.cn"
    assert h.post("/api/auth/logout", json={}).is_success
    assert h.get("/api/session").json()["user"] is None


def test_existing_account_reverified_without_overwriting_alert_email(cfg, monkeypatch):
    h = client(cfg)
    assert h.post(VERIFY, json=send(h, monkeypatch)).is_success
    with connect(cfg, True) as db:
        db.execute("ALTER TABLE email_accounts DROP COLUMN address")
        db.execute("UPDATE users SET email='different@163.com'")
    second = client(cfg)
    assert h.get("/api/session").json()["user"]["login_email"] is None
    permit_resend(cfg)
    payload = send(second, monkeypatch)
    assert h.get("/api/session").json()["user"]["login_email"] is None
    assert second.post(VERIFY, json=payload).is_success
    user = second.get("/api/session").json()["user"]
    assert user["login_email"] == EMAIL and user["email"] == "different@163.com"
    assert user["sessions"] == 2
    with connect(cfg) as db:
        assert db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1
