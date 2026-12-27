from __future__ import annotations

import asyncio
import hmac
import logging
import secrets
from contextlib import asynccontextmanager, suppress
from ipaddress import ip_address
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import accounts, auth, delivery, display, email_login, meter, models, monitor, query, school
from .config import Settings
from .db import Problem, connect, digest, init, now, rate
from .views import dashboard


def create(c: Settings, worker=True):
    init(c)
    cookie = ("__Host-bp-" if c.secure else "bp-") + c.mode
    if c.mode == "local":
        cookie += "-mail"
    flow_cookie = cookie + "-login"

    async def background():
        while True:
            try:
                await asyncio.to_thread(delivery.tick, c)
            except Exception as e:
                logging.getLogger("buptpower").error("后台处理异常 %s", type(e).__name__)
            await asyncio.sleep(30)

    @asynccontextmanager
    async def lifespan(_):
        task = asyncio.create_task(background()) if worker else None
        yield
        if task:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    app = FastAPI(
        title="BUPTPower", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None
    )

    @app.exception_handler(Problem)
    async def on_error(req, exc):
        headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after else {}
        return JSONResponse({"detail": exc.message}, status_code=exc.status, headers=headers)

    @app.exception_handler(RequestValidationError)
    async def bad_input(req, exc):
        if req.url.path.startswith("/api/auth/email/"):
            return JSONResponse({"detail": "请检查邮箱地址和验证码格式。"}, status_code=422)
        return JSONResponse({"detail": "输入格式不正确，请检查数值和必填项。"}, status_code=422)

    @app.middleware("http")
    async def secure(req: Request, call_next):
        path = req.url.path
        origin = req.headers.get("origin")
        host = req.headers.get("host", "").lower()
        if host != urlsplit(c.origin).netloc.lower():
            return JSONResponse({"detail": "站点地址与 BP_ORIGIN 不符。"}, status_code=400)
        if req.method not in {"GET", "HEAD"}:
            if origin != c.origin:
                return JSONResponse({"detail": "请从本站操作。"}, status_code=403)
            if req.headers.get("content-type", "").split(";")[0] != "application/json":
                return JSONResponse({"detail": "必须使用 JSON。"}, status_code=415)
            size = req.headers.get("content-length", "")
            if not size.isdecimal() or len(size) > 6 or int(size) > 8192:
                return JSONResponse({"detail": "请求体过大或长度未知。"}, status_code=413)
        r = await call_next(req)
        r.headers.update(
            {
                "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; form-action 'self'",
                "X-Content-Type-Options": "nosniff",
                "X-Frame-Options": "DENY",
                "Referrer-Policy": "no-referrer",
                "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
                "Cache-Control": "no-store"
                if not path.startswith("/assets/")
                else "public, max-age=31536000, immutable",
            }
        )
        if c.secure:
            r.headers["Strict-Transport-Security"] = "max-age=31536000"
        return r

    def only(*modes):
        if c.mode not in modes:
            raise Problem(404, "此模式没有这项功能。")

    def remote(req):
        peer = req.client.host if req.client else "unknown"
        if c.trusted_proxy and peer == c.trusted_proxy:
            values = req.headers.getlist("x-real-ip")
            if len(values) == 1 and "%" not in values[0]:
                with suppress(ValueError):
                    return str(ip_address(values[0]))
        return peer

    def raw(req):
        return req.cookies.get(cookie, "")

    def login(db, req, res, uid, t):
        school.forget(db, c, req, res)
        db.execute("DELETE FROM sessions WHERE hash=?", (digest(c, "session", raw(req)),))
        res.set_cookie(
            cookie,
            accounts.new_session(db, c, uid, t),
            httponly=True,
            secure=c.secure,
            samesite="lax",
            max_age=14 * 86400,
        )

    def me(db, req, t):
        return accounts.logged_in(db, c, raw(req), t)

    def tx(req: Request):
        t = now()
        with connect(c, True) as db:
            yield db, me(db, req, t), t

    @app.get("/api/health")
    def health():
        with connect(c) as db:
            db.execute("SELECT 1 FROM meta").fetchone()
        return {"ok": True}

    @app.get("/api/session")
    def session(req: Request, res: Response):
        t = now()
        with connect(c) as db:
            try:
                u = me(db, req, t)
            except Problem as exc:
                if exc.status != 401:
                    raise
                u = None
            result = (
                dashboard(db, c, u, t)
                if u
                else {
                    "mode": c.mode,
                    "user": None,
                    "mail": c.mail,
                    "login_domains": c.login_domains if c.mode == "local" else [],
                }
            )
            if c.mode == "local":
                result["query"] = query.context(db, c, req, res, u, t)
                if c.school_login != "off":
                    result["query"]["school"] = school.status(db, c, req, t)
                if u:
                    account = db.execute(
                        """SELECT address, (SELECT COUNT(*) FROM sessions WHERE user=? AND expires>?) AS devices
                           FROM email_accounts WHERE user=?""",
                        (u["id"], t, u["id"]),
                    ).fetchone()
                    result["user"].update(
                        login_email=account["address"] if account else None,
                        sessions=account["devices"] if account else 1,
                        session_until=u["session_until"],
                    )
            return result

    @app.post("/api/auth/demo")
    def preview(req: Request, res: Response):
        only("demo")
        rate(c, "preview:" + remote(req), 30, 600)
        t = now()
        with connect(c, True) as db:
            uid = accounts.demo(db, c, t)
            login(db, req, res, uid, t)
        return {"ok": True}

    if c.mode == "local":
        school.routes(app, c, remote, raw)
        display.routes(app, c, remote)
        query.routes(app, c, remote, me, raw)
        email_login.routes(app, c, remote, login, cookie + "-otp")

    @app.get("/api/auth/cas")
    def cas_login(req: Request):
        only("campus")
        rate(c, "cas:" + remote(req), 30, 300)
        with connect(c, True) as db:
            url, proof = auth.begin(db, c, now())
        r = RedirectResponse(url, 303)
        r.set_cookie(flow_cookie, proof, secure=True, httponly=True, samesite="lax", max_age=300)
        return r

    @app.get("/api/auth/callback")
    def callback(req: Request, state: str = "", ticket: str = ""):
        if c.mode == "local" and c.school_login != "off":
            return school.callback(c, req, raw(req), state, ticket)
        only("campus")
        proof = req.cookies.get(flow_cookie, "")
        with connect(c, True) as db:
            good = auth.consume(db, c, now(), state, proof)
        res = RedirectResponse("/", 303)
        res.delete_cookie(flow_cookie, secure=True, httponly=True)
        try:
            if not good:
                raise Problem(401, "登录请求已失效。")
            subject = auth.validate(c, state, ticket)
        except Problem:
            res.headers["location"] = "/?login=failed"
            return res
        t = now()
        with connect(c, True) as db:
            uid = accounts.account(db, subject, "北邮同学", t)
            login(db, req, res, uid, t)
        return res

    @app.post("/api/auth/logout")
    def logout(req: Request, res: Response):
        with connect(c, True) as db:
            school.forget(db, c, req, res)
            db.execute("DELETE FROM sessions WHERE hash=?", (digest(c, "session", raw(req)),))
            db.execute(
                "DELETE FROM lookup_flows WHERE owner=?", (digest(c, "lookup-session", raw(req)),)
            )
        res.delete_cookie(cookie, secure=c.secure, httponly=True)
        return {"ok": True}

    @app.post("/api/auth/logout-others")
    def logout_others(req: Request):
        only("local")
        with connect(c, True) as db:
            uid = me(db, req, now())["id"]
            db.execute(
                "DELETE FROM sessions WHERE user=? AND hash<>?",
                (uid, digest(c, "session", raw(req))),
            )
            db.execute(
                "DELETE FROM lookup_flows WHERE user=? AND owner<>?",
                (uid, digest(c, "lookup-session", raw(req))),
            )
        return {"ok": True}

    @app.post("/api/binding")
    async def bind(p: models.Binding, ctx=Depends(tx, scope="function")):
        only("campus", "local")
        db, u, t = ctx
        return {"receipt": accounts.request_bind(db, u["id"], p.campus, p.building, p.number, t)}

    @app.post("/api/leave")
    async def leave(req: Request, res: Response, ctx=Depends(tx, scope="function")):
        only("campus", "local")
        db, u, _ = ctx
        school.forget(db, c, req, res)
        accounts.leave(db, u["id"])
        db.execute("DELETE FROM users WHERE id=?", (u["id"],))
        res.delete_cookie(cookie, secure=c.secure, httponly=True)
        return {"ok": True}

    @app.post("/api/preferences")
    async def preferences(p: models.Prefs, ctx=Depends(tx, scope="function")):
        db, u, t = ctx
        monitor.subscribe(db, c, u, p.threshold, p.subscribed, p.email_on, t)
        return {"ok": True}

    @app.post("/api/seen")
    async def seen(ctx=Depends(tx, scope="function")):
        db, u, _ = ctx
        db.execute("UPDATE notices SET seen=1 WHERE user=?", (u["id"],))
        return {"ok": True}

    @app.post("/api/email/send")
    def send_email(req: Request, p: models.Email):
        if not c.mail:
            raise Problem(409, "本实例未启用邮件。")
        t = now()
        with connect(c) as db:
            u = me(db, req, t)
            accounts.require_room(u, t)
        rate(c, "mail-user:" + str(u["id"]), 3, 900)
        rate(c, "mail-target:" + p.email.lower(), 4, 3600)
        pin = f"{secrets.randbelow(1000000):06d}"
        with connect(c, True) as db:
            u = me(db, req, t)
            accounts.code(db, c, u["id"], "email", str(u["id"]) + ":" + pin, t + 600, p.email)
        try:
            delivery.send(
                c, p.email, "验证接收邮箱", f"验证码为 {pin}，10 分钟内有效。若非本人操作，请忽略。"
            )
        except Exception as exc:
            raise Problem(502, "邮件未成功发出，请检查 SMTP 设置。") from exc
        return {"ok": True}

    @app.post("/api/email/verify")
    def verify_email(req: Request, p: models.Pin):
        t = now()
        with connect(c, True) as db:
            u = me(db, req, t)
            accounts.require_room(u, t)
            row = db.execute(
                "SELECT * FROM codes WHERE kind='email' AND user=? AND expires>? AND attempts<5",
                (u["id"], t),
            ).fetchone()
            valid = row and hmac.compare_digest(
                row["hash"], digest(c, "email", str(u["id"]) + ":" + p.code)
            )
            if valid:
                db.execute(
                    "UPDATE users SET email=?,email_on=1 WHERE id=?", (row["extra"], u["id"])
                )
                db.execute("DELETE FROM codes WHERE kind='email' AND user=?", (u["id"],))
            else:
                db.execute(
                    "UPDATE codes SET attempts=attempts+1 WHERE user=? AND kind='email'", (u["id"],)
                )
        if not valid:
            raise Problem(400, "验证码错误或已失效。")
        return {"ok": True}

    @app.post("/api/manual")
    async def entry(p: models.Entry, ctx=Depends(tx, scope="function")):
        only("local", "campus", "demo")
        db, u, t = ctx
        rid = accounts.require_room(u, t)
        automatic = db.execute("SELECT scope FROM rooms WHERE id=?", (rid,)).fetchone()[0]
        if automatic.startswith(("public:", "oauth:")) or meter.active(db, c, rid, t):
            raise Problem(409, "宿舍已启用自动更新，不能同时手动写入。")
        if p.observed is not None and p.observed < u["joined"]:
            raise Problem(422, "只能录入绑定后的读数。若学校未显示更新时间，请留空。")
        return {
            "outcome": monitor.save_reading(
                db,
                c,
                rid,
                round(p.remaining, 3),
                p.observed if p.observed is not None else t,
                t,
                "demo" if c.mode == "demo" else "manual",
                bool(p.observed),
            )
        }

    @app.post("/api/demo")
    async def exercise(
        req: Request, res: Response, p: models.DemoAction, ctx=Depends(tx, scope="function")
    ):
        only("demo")
        db, u, t = ctx
        rid = accounts.require_room(u, t)
        if p.action == "switch":
            ids = [
                r[0] for r in db.execute("SELECT id FROM users WHERE room=? ORDER BY id", (rid,))
            ]
            login(db, req, res, ids[(ids.index(u["id"]) + 1) % len(ids)], t)
        elif p.action == "reset":
            db.execute("DELETE FROM users WHERE room=?", (rid,))
            db.execute("DELETE FROM rooms WHERE id=?", (rid,))
            login(db, req, res, accounts.demo(db, c, t), t)
        elif p.action == "stale":
            db.execute(
                "DELETE FROM readings WHERE room=? AND observed>=?", (rid, t - c.stale_after)
            )
            db.execute(
                "UPDATE rooms SET last_success=?,last_attempt=? WHERE id=?",
                (t - c.stale_after - 60, t, rid),
            )
            monitor.maintain(db, c, t)
        else:
            # Synthetic action buttons can be pressed within the same wall-clock second.
            prev = monitor.latest(db, rid)
            if prev and prev["observed"] == t:
                db.execute("DELETE FROM readings WHERE room=? AND observed=?", (rid, t))
            monitor.save_reading(db, c, rid, 8 if p.action == "low" else 38, t, t, "demo")
        return {"ok": True}

    meter.routes(app, c, me, raw)

    if (c.static / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=c.static / "assets"), name="assets")

    @app.get("/")
    def index():
        if not (c.static / "index.html").is_file():
            raise Problem(503, "前端尚未构建，请运行 npm --prefix web run build。")
        return FileResponse(c.static / "index.html")

    @app.get("/logo.svg")
    def logo():
        return FileResponse(c.static / "logo.svg")

    return app
