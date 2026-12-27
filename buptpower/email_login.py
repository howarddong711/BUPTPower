"""Passwordless login. Login codes and notification mailbox verification are separate."""

import hmac
import secrets

from fastapi import Request, Response

from . import accounts, delivery, models
from .db import Problem, connect, digest, now, rate, token

TTL = 600
RESEND = 60


def routes(app, c, remote, login, cookie):
    def require_mail():
        if not c.mail:
            raise Problem(503, "邮件服务尚未开放，可先直接查询电量。")

    @app.post("/api/auth/email/send")
    def send_pin(req: Request, res: Response, payload: models.LoginEmail):
        require_mail()
        address, subject = accounts.mailbox(c, payload.email)
        rate(c, "pin-ip:" + remote(req), 12, 900)
        rate(c, "pin-resend:" + subject, 1, RESEND)
        rate(c, "pin-target:" + subject, 5, 3600)
        rate(c, "pin-site", 200, 3600)
        issued = now()
        challenge = token()
        proof = digest(c, "login-proof", challenge)
        pin = f"{secrets.randbelow(1000000):06d}"
        key = digest(c, "login-pin", subject + ":" + proof + ":" + pin)
        with connect(c, True) as db:
            db.execute(
                "INSERT OR REPLACE INTO login_pins VALUES(?,?,?,?,0)",
                (subject, proof, key, issued + TTL),
            )
        try:
            delivery.send(
                c,
                address,
                "登录验证码",
                f"你的 BUPTPower 登录验证码为 {pin}，{TTL // 60} 分钟内有效。"
                "请在发起请求的浏览器中使用，不要向他人透露。若非本人操作，请忽略。",
                html=delivery.login_html(c, pin, TTL // 60),
            )
        except Exception as exc:
            with connect(c, True) as db:
                db.execute("DELETE FROM login_pins WHERE subject=? AND proof=?", (subject, proof))
            raise Problem(
                502,
                "验证码未能发出，请检查收件地址后再试。",
                retry_after=max(1, issued + RESEND - now()),
            ) from exc
        elapsed = max(0, now() - issued)
        remaining = max(0, TTL - elapsed)
        res.set_cookie(
            cookie, challenge, max_age=remaining, httponly=True, secure=c.secure, samesite="strict"
        )
        return {"ok": True, "expires_in": remaining, "resend_in": max(0, RESEND - elapsed)}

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
                   WHERE subject=? AND proof=? AND expires>? AND attempts<5 RETURNING hash,attempts""",
                (subject, proof, t),
            ).fetchone()
            valid = row and hmac.compare_digest(row["hash"], key)
            if valid:
                db.execute("DELETE FROM login_pins WHERE subject=?", (subject,))
                uid = accounts.email_user(db, c, address, t)
                login(db, req, res, uid, t)
        if not valid:
            if row and row["attempts"] < 5:
                raise Problem(400, f"验证码不正确，还可尝试 {5 - row['attempts']} 次。")
            raise Problem(400, "验证码已失效，请在当前浏览器重新获取。")
        res.delete_cookie(cookie, secure=c.secure, httponly=True, samesite="strict")
        return {"ok": True}
