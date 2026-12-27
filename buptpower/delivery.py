"""Transactional notification queue. Only the verification code is delivered immediately."""

from __future__ import annotations

import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from html import escape
from urllib.parse import urlsplit

from . import plans, sources
from .accounts import expire
from .db import connect, now
from .monitor import maintain

log = logging.getLogger("buptpower")


def login_html(c, pin, minutes):
    site = escape(urlsplit(c.origin).netloc)
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"></head>
<body style="margin:0;background:#f3f6fb;color:#162744;font:15px/1.75 sans-serif">
<div style="display:none;max-height:0;overflow:hidden">请在发起请求的浏览器中输入验证码，{minutes} 分钟内有效。若非本人操作，请忽略。</div>
<div style="padding:24px 12px">
<div style="max-width:460px;margin:auto;background:white;padding:28px;border-radius:16px;border:1px solid #e0e8f4">
<div style="font-size:21px;font-weight:bold">BUPT<span style="color:#225fee">Power</span></div>
<h1 style="font-size:21px;margin:24px 0 6px">邮箱登录验证码</h1>
<p style="margin:0">请在刚才打开的 {site} 页面输入下方验证码。</p>
<div style="margin:20px 0;padding:15px 0 15px 7px;font:bold 30px/1.5 monospace;text-align:center;letter-spacing:7px;color:#174bc8;background:#edf4ff;border-radius:12px">{escape(pin)}</div>
<p>验证码 {minutes} 分钟内有效，重新发送后请使用最新一封邮件中的验证码。请勿向他人透露。</p>
<p style="margin-bottom:0;font-size:13px;color:#62728c">该验证码仅用于登录 BUPTPower。若非本人操作，请忽略此邮件。</p>
</div></div></body></html>"""


def reminder_html(c, title, body):
    text = "<br>".join(escape(line) for line in body.splitlines())
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"></head>
<body style="margin:0;background:#f3f6fb;color:#162744;font:15px/1.75 sans-serif">
<div style="padding:24px 12px">
<div style="max-width:460px;margin:auto;background:white;padding:28px;border-radius:16px;border:1px solid #e0e8f4">
<div style="font-size:21px;font-weight:bold">BUPT<span style="color:#225fee">Power</span></div>
<h1 style="font-size:21px;margin:24px 0 12px">{escape(title)}</h1>
<p style="padding:14px 18px;background:#f3f7ff;border-radius:12px;color:#16396b">{text}</p>
<a href="{escape(c.origin)}" style="display:inline-block;padding:9px 20px;color:white;text-decoration:none;background:#225fee;border-radius:9px">查看电量和提醒</a>
<p style="font-size:13px;color:#62728c;margin:24px 0 0">你在 BUPTPower 开启了邮件推送。可在网站的「提醒设置」中修改时间、关闭邮件或暂停提醒。</p>
</div></div></body></html>"""


def send(c, address, title, body, mid=None, *, html=None):
    if not c.mail:
        raise ValueError("没有配置邮件发送服务")
    message = EmailMessage()
    message["Subject"] = "BUPTPower · " + title
    message["From"] = c.sender
    message["To"] = address
    message["Date"] = formatdate(localtime=False)
    message["Message-ID"] = mid or make_msgid(domain=urlsplit(c.origin).hostname)
    footer = "\n\nBUPTPower · 如需退订，请进入「提醒设置」。" if mid else ""
    message.set_content(body + "\n\n" + c.origin + footer)
    if mid:
        html = html or reminder_html(c, title, body)
        if c.smtp_host.lower() == "smtp.resend.com":
            message["Resend-Idempotency-Key"] = mid.strip("<>").partition("@")[0]
    if html:
        message.add_alternative(html, subtype="html")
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
        if not obsolete and row["kind"] in ("low", "recovered"):
            # Do not retry an old threshold alert after its underlying reading went stale.
            obsolete = (
                t - row["created"] > c.stale_after
                or not db.execute(
                    "SELECT 1 FROM readings WHERE room=? AND observed BETWEEN ? AND ?",
                    (u["room"], max(u["joined"], t - c.stale_after), t),
                ).fetchone()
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
