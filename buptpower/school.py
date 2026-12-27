"""Optional CAS identity check for the public website, independent of email and meter grants."""

from fastapi import Request, Response
from fastapi.responses import RedirectResponse

from . import auth
from .db import Problem, connect, digest, now, rate, token

# Store a short-lived confirmation, never a school ID, CAS ticket or reusable campus credential.
CONFIRM_TTL = 3600
FLOW_COOKIE = "__Host-bp-school-flow"
CHECK_COOKIE = "__Host-bp-school-check"


def fingerprint(c, value):
    return digest(c, "school-check", c.origin + "|" + c.cas + "|" + value)


def status(db, c, req, t):
    if c.school_login != "enabled":
        return {"state": c.school_login}
    check = req.cookies.get(CHECK_COOKIE)
    if check:
        row = db.execute(
            "SELECT expires FROM flows WHERE hash=? AND expires>?", (fingerprint(c, check), t)
        ).fetchone()
        if row:
            return {"state": "verified", "expires": row[0]}
    return {"state": "available"}


def forget(db, c, req, res):
    if c.mode != "local":
        return
    value = req.cookies.get(CHECK_COOKIE)
    if value:
        db.execute("DELETE FROM flows WHERE hash=?", (fingerprint(c, value),))
    for name in (CHECK_COOKIE, FLOW_COOKIE):
        if value or req.cookies.get(name):
            res.delete_cookie(name, secure=True, httponly=True, samesite="lax")


def binding(c, session):
    return digest(c, "school-flow", c.origin + "|" + c.cas + "|" + session)


def callback(c, req, session, state, ticket):
    res = RedirectResponse("/?school=failed", 303)
    res.delete_cookie(FLOW_COOKIE, secure=True, httponly=True, samesite="lax")
    if c.school_login != "enabled":
        res.headers["location"] = "/?school=unavailable"
        return res
    proof = req.cookies.get(FLOW_COOKIE, "")
    if not proof or not state or len(state) > 128:
        return res
    with connect(c, True) as db:
        if not auth.consume(db, c, now(), state, proof, binding(c, session)):
            return res
    try:
        auth.validate(c, state, ticket)
    except Problem:
        return res
    value = token()
    with connect(c, True) as db:
        old = req.cookies.get(CHECK_COOKIE)
        if old:
            db.execute("DELETE FROM flows WHERE hash=?", (fingerprint(c, old),))
        db.execute(
            "INSERT INTO flows(hash,expires) VALUES(?,?)",
            (fingerprint(c, value), now() + CONFIRM_TTL),
        )
    res.set_cookie(
        CHECK_COOKIE, value, secure=True, httponly=True, samesite="lax", max_age=CONFIRM_TTL
    )
    res.headers["location"] = "/?school=verified"
    return res


def routes(app, c, remote, raw):
    @app.post("/api/auth/school")
    def start(req: Request, res: Response):
        if c.school_login != "enabled":
            raise Problem(409, "北邮统一认证暂未开通。")
        rate(c, "school-cas:" + remote(req), 15, 300)
        with connect(c, True) as db:
            url, proof = auth.begin(db, c, now(), binding(c, raw(req)))
        res.set_cookie(FLOW_COOKIE, proof, secure=True, httponly=True, samesite="lax", max_age=300)
        return {"url": url}

    @app.post("/api/auth/school/forget")
    def remove(req: Request, res: Response):
        with connect(c, True) as db:
            forget(db, c, req, res)
        return {"ok": True}
