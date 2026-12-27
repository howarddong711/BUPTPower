import os
import sqlite3
import subprocess
import sys
from dataclasses import replace

import pytest

from buptpower import accounts, delivery, monitor
from buptpower.config import Settings
from buptpower.db import connect, init, now


def test_install_restart_backup_and_revoke(tmp_path):
    env = {
        **os.environ,
        "BP_MODE": "local",
        "BP_ORIGIN": "http://127.0.0.1:8766",
        "BP_DATA": str(tmp_path),
        "PYTHONUTF8": "1",
        "BP_SECRET": "",
        "BP_SMTP_HOST": "",
        "BP_SMTP_FROM": "",
    }

    def cli(*args, stdin=None):
        return subprocess.run(
            [sys.executable, "-m", "buptpower", *args],
            env=env,
            capture_output=True,
            input=stdin,
            encoding="utf8",
            check=True,
            timeout=15,
        ).stdout

    cli("tick")
    c = Settings(
        tmp_path / "local/power.sqlite3", (tmp_path / "local/server.key").read_bytes(), mode="local"
    )
    with connect(c, True) as db:
        uid = accounts.account(db, "old-account", "测试成员", now())
        accounts.bind(db, c, uid, "西土城", "学五楼", "305", now())
    record = cli("link-email", "1", "--verified", stdin="test@bupt.edu.cn\n")
    assert "成员 #1" in record
    assert "测试成员" in cli("members")
    cli("tick")
    backup = tmp_path / "copy.sqlite3"
    cli("backup", str(backup))
    db = sqlite3.connect(backup)
    try:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1
    finally:
        db.close()
    assert record.strip().splitlines()[-1].encode() not in backup.read_bytes()
    cli("revoke", "1", "--confirm")
    assert "测试成员" not in cli("members")


def test_same_untimed_value_does_not_renew_age(tmp_path):
    c = Settings(tmp_path / "app.db", b"x" * 32, mode="local")
    init(c)
    t = now()
    with connect(c, True) as db:
        uid = accounts.account(db, "member", "测试", t - 100000)
        accounts.bind(db, c, uid, "西土城", "学五楼", "101", t - 100000)
        rid = accounts.user(db, uid)["room"]
        assert monitor.save_reading(db, c, rid, 8, t - 46000, t - 46000, "server", False) == "new"
        assert monitor.save_reading(db, c, rid, 8, t, t, "server", False) == "duplicate"
        monitor.maintain(db, c, t)
        assert monitor.latest(db, rid)["observed"] == t - 46000
        assert db.execute("SELECT COUNT(*) FROM notices WHERE kind='stale'").fetchone()[0] == 1


@pytest.mark.parametrize("tls", ["ssl", "starttls"])
def test_mail_message_envelope(tmp_path, monkeypatch, tls):
    c = Settings(
        tmp_path / "test.db",
        b"s" * 32,
        mode="local",
        smtp_host="smtp.example.org",
        smtp_user="test",
        sender="notify@example.org",
        smtp_tls=tls,
    )
    steps = []

    class Fake:
        def __init__(self, *args, **kwargs):
            steps.append("ssl" if "context" in kwargs else "plain")

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def starttls(self, context):
            steps.append("starttls")

        def login(self, *args):
            steps.append("login")

        def send_message(self, m):
            steps.append("send")
            assert m["To"] == "user@example.org"
            assert m["Date"] and m["Message-ID"]
            if m.is_multipart():
                assert m.get_content_type() == "multipart/alternative"
                assert "012345" not in m["Subject"]
                for part in ("plain", "html"):
                    body = m.get_body(preferencelist=(part,)).get_content()
                    assert "012345" in body and "退订" not in body
            else:
                assert "电量测试" in m.get_content()
            assert "BUPTPower" in m["Subject"]

    for key in ["SMTP_SSL", "SMTP"]:
        monkeypatch.setattr(delivery.smtplib, key, Fake)
    delivery.send(c, "user@example.org", "电量提醒", "电量测试")
    assert steps[-3:] == [tls, "login", "send"]
    delivery.send(
        c,
        "user@example.org",
        "登录验证码",
        "验证码 012345",
        html=delivery.login_html(c, "012345", 10),
    )
    assert steps[-3:] == [tls, "login", "send"]
    with pytest.raises(ValueError):
        delivery.send(replace(c, mode="demo"), "user@example.org", "演示", "演示")


def test_alert_mail_headers_and_escaped_alternative(tmp_path, monkeypatch):
    from unittest.mock import Mock

    c = Settings(
        tmp_path / "site.sqlite",
        b"x" * 32,
        mode="local",
        origin="https://site.test",
        smtp_host="smtp.resend.com",
        sender="BUPTPower <alerts@example.org>",
    )
    conn = Mock()
    conn.__enter__ = Mock(return_value=conn)
    conn.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(delivery.smtplib, "SMTP_SSL", lambda *a, **kw: conn)
    delivery.send(
        c,
        "sample@example.net",
        "电量提醒",
        "剩余 1 度\n隐私 <标注>",
        mid="<delivery-005@site.test>",
    )
    msg = conn.send_message.call_args.args[0]
    assert msg["Resend-Idempotency-Key"] == "delivery-005"
    assert "退订" in msg.get_body(preferencelist=("plain",)).get_content()
    html = msg.get_body(preferencelist=("html",)).get_content()
    assert "隐私 &lt;标注&gt;" in html and "剩余 1 度" in html and "https://site.test" in html
    delivery.send(c, "sample@example.net", "登录验证码", "仅本地模拟")
    assert "Resend-Idempotency-Key" not in conn.send_message.call_args.args[0]
