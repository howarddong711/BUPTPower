"""Passwordless login. Login codes and notification mailbox verification are separate."""

import hmac
import secrets

from fastapi import Request, Response

from . import accounts, delivery, models
from .db import Problem, connect, digest, now, rate, token

TTL = 600


def routes(app, c, remote, login, cookie):
    def require_mail():
        if not c.mail:
            raise Problem(503, "邮件服务尚未开放，可先直接查询电量。")

    @app.post("/api/auth/email/send")
    def send_pin(req: Request, res: Response, payload: models.Email):
        require_mail()
        address, subject = accounts.mailbox(c, payload.email)
        rate(c, "pin-ip:" + remote(req), 12, 900)
        rate(c, "pin-resend:" + subject, 1, 60)
        rate(c, "pin-target:" + subject, 5, 3600)
        rate(c, "pin-site", 200, 3600)
        challenge = token()
        proof = digest(c, "login-proof", challenge)
        pin = f"{secrets.randbelow(1000000):06d}"
        key = digest(c, "login-pin", subject + ":" + proof + ":" + pin)
        with connect(c, True) as db:
            db.execute(
                "INSERT OR REPLACE INTO login_pins VALUES(?,?,?,?,0)",
                (subject, proof, key, now() + TTL),
            )
        try:
            delivery.send(
                c,
                address,
                "登录验证码",
                f"登录验证码 {pin}，10 分钟内有效。请在发起请求的浏览器中使用。若非本人操作，请忽略。",
            )
        except Exception as exc:
            with connect(c, True) as db:
                db.execute("DELETE FROM login_pins WHERE subject=? AND proof=?", (subject, proof))
            raise Problem(502, "验证码未能发出，请稍后重试。") from exc
        res.set_cookie(
            cookie, challenge, max_age=TTL, httponly=True, secure=c.secure, samesite="strict"
        )
        return {"ok": True}

    @app.post("/api/auth/email/verify")
    def verify(req: Request, res: Response, payload: models.LoginPin):
        require_mail()
        address, subject = accounts.mailbox(c, payload.email)
        rate(c, "pin-verify:" + remote(req), 10, 300)
        proof = digest(c, "login-proof", req.cookies.get(cookie, ""))
        key = digest(c, "login-pin", subject + ":" + proof + ":" + payload.code)
        t = now()
        with connect(c, True) as db:
            row = db.execute(
                """UPDATE login_pins SET attempts=attempts+1
                   WHERE subject=? AND proof=? AND expires>? AND attempts<5 RETURNING hash""",
                (subject, proof, t),
            ).fetchone()
            valid = row and hmac.compare_digest(row["hash"], key)
            if valid:
                db.execute("DELETE FROM login_pins WHERE subject=?", (subject,))
                uid = accounts.email_user(db, c, address, t)
                login(db, req, res, uid, t)
        if not valid:
            raise Problem(400, "验证码错误或已失效，请在发送验证码的浏览器中登录。")
        res.delete_cookie(cookie, secure=c.secure, httponly=True, samesite="strict")
        return {"ok": True}
