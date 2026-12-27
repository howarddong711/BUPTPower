"""Transactional notification queue. Only the verification code is delivered immediately."""

from __future__ import annotations

import logging
import smtplib
import ssl
from email.message import EmailMessage

from . import plans, sources
from .accounts import expire
from .db import connect, now
from .monitor import maintain

log = logging.getLogger("buptpower")


def send(c, address, title, body, mid=None):
    if not c.mail:
        raise ValueError("没有配置邮件发送服务")
    message = EmailMessage()
    message["Subject"] = "BUPTPower · " + title
    message["From"] = c.sender
    message["To"] = address
    if mid:
        message["Message-ID"] = mid
    message.set_content(body + "\n\n" + c.origin + "\n\nBUPTPower · 如需退订，请进入「提醒设置」。")
    context = ssl.create_default_context()
    if c.smtp_tls == "ssl":
        server = smtplib.SMTP_SSL(c.smtp_host, c.smtp_port, context=context, timeout=12)
    else:
        server = smtplib.SMTP(c.smtp_host, c.smtp_port, timeout=12)
    with server:
        if c.smtp_tls == "starttls":
            server.starttls(context=context)
        if c.smtp_user:
            server.login(c.smtp_user, c.smtp_password)
        server.send_message(message)


def deliver_one(c, t, transport=send):
    if not c.mail:
        return False
    with connect(c, True) as db:
        row = db.execute(
            """SELECT o.*,n.title,n.body,n.kind,n.user,n.created FROM outbox o
            JOIN notices n ON n.id=o.notice
            WHERE (o.state='waiting' AND o.due<=?) OR (o.state='sending' AND o.claimed<?)
            ORDER BY o.due LIMIT 1""",
            (t, t - 300),
        ).fetchone()
        if not row:
            return False
        u = db.execute("SELECT * FROM users WHERE id=?", (row["user"],)).fetchone()
        obsolete = (
            not u
            or u["email"] != row["address"]
            or not u["email_on"]
            or not u["subscribed"]
            or not u["room"]
            or u["expires"] <= t
            or u["joined"] > row["created"]
            or (row["kind"] == "low" and not u["low"])
            or (row["kind"] == "recovered" and u["low"])
        )
        if not obsolete and row["kind"] == "daily":
            plan = db.execute("SELECT * FROM plans WHERE user=?", (u["id"],)).fetchone()
            obsolete = (
                not plan
                or not plan["daily"]
                or not plans.connected(db, c, u, plans.address(plan), t)
                or plans.day(t) != plans.day(row["created"])
                or t - row["created"] > 3600
                or not db.execute(
                    "SELECT 1 FROM readings WHERE room=? AND source='server' AND observed BETWEEN ? AND ?",
                    (u["room"], t - c.stale_after, t),
                ).fetchone()
            )
        if not obsolete and row["kind"] == "stale":
            obsolete = bool(
                db.execute(
                    "SELECT 1 FROM readings WHERE room=? AND observed>=?",
                    (u["room"], t - c.stale_after),
                ).fetchone()
            )
        if obsolete:
            db.execute("DELETE FROM outbox WHERE id=?", (row["id"],))
            return True
        db.execute(
            "UPDATE outbox SET state='sending',claimed=?,attempts=attempts+1 WHERE id=?",
            (t, row["id"]),
        )
    try:
        from .db import digest

        mid = digest(c, "mail", str(row["id"]))[:28]
        transport(c, row["address"], row["title"], row["body"], f"<{mid}@buptpower.local>")
        state = "sent"
        reason = None
    except Exception as error:
        state = "failed" if row["attempts"] >= 4 else "waiting"
        reason = type(error).__name__
        log.warning("邮件发送失败 %s，队列状态 %s", reason, state)
    with connect(c, True) as db:
        db.execute(
            """UPDATE outbox SET state=?,due=?,result=? WHERE id=? AND claimed=?""",
            (state, t + min(3600, 60 * 3 ** row["attempts"]), reason, row["id"], t),
        )
    return True


def tick(c):
    from . import meter

    t = now()
    with connect(c, True) as db:
        expire(db, c, t)
        if c.mode != "demo":
            maintain(db, c, t)
    if c.meter_enabled:
        meter.poll(c)
    if c.public_meter:
        sources.poll(c)
        plans.pending(c, now())
    if c.mode == "local":
        with connect(c, True) as db:
            plans.due(db, c, now())
    for _ in range(30):
        if not deliver_one(c, now()):
            break
