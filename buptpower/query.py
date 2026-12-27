"""The web account controls quota and plans. It never substitutes for permission to read."""

import hmac
import json

import httpx
from fastapi import Request, Response
from fastapi.responses import RedirectResponse

from . import accounts, display, meter, models, monitor, plans, sources
from .db import Problem, connect, digest, now, rate, token

YEAR = 365 * 86400


def cookie(c):
    return ("__Host-" if c.secure else "") + "bp-visitor"


def visitor(c, req, t, res=None):
    raw = req.cookies.get(cookie(c), "")
    value, _, mac = raw.rpartition(".")
    until, _, nonce = value.partition(".")
    if not (
        until.isascii()
        and until.isdigit()
        and len(until) <= 12
        and int(until) > t
        and nonce
        and mac.isascii()
        and hmac.compare_digest(mac, digest(c, "visitor", value))
    ):
        if res is None:
            raise Problem(409, "请先打开首页并允许本站使用 Cookie。")
        value = f"{t + YEAR}.{token()}"
        raw = value + "." + digest(c, "visitor", value)
        res.set_cookie(cookie(c), raw, secure=c.secure, httponly=True, samesite="lax", max_age=YEAR)
    return digest(c, "spent", raw)


def used(db, key):
    return bool(db.execute("SELECT 1 FROM guest_queries WHERE hash=?", (key,)).fetchone())


def receipt_tag(c, req, owner, value):
    # This proof is bound to a single reading and this approved browser.
    # A new sample is never accessible on the strength of a previous lookup.
    data = [owner, req.cookies.get(display.cookie_name(c), ""), value]
    return digest(c, "view-receipt", json.dumps(data, sort_keys=True))


def previous(db, c, req, owner, t):
    proof = req.cookies.get(display.receipt_cookie(c), "")
    if len(proof) != 64 or not proof.isascii() or not used(db, owner):
        return None
    report = display.approved(db, c, req, t)
    if not report or report.state != "snapshot":
        return None
    value = sources.device_result(c, report, t)
    if value.get("single") and hmac.compare_digest(receipt_tag(c, req, owner, value), proof):
        return value
    return None


def context(db, c, req, res, u, t):
    owner = None if u else visitor(c, req, t, res)
    result = {
        "guest_used": bool(owner and used(db, owner)),
        "public_campuses": c.public_campuses if c.public_meter else [],
        "authorization": c.meter_enabled,
        "private_feed": display.FEED.parent.is_dir(),
        "plan": plans.summary(db, c, u, t) if u else None,
    }
    grant = display.grant_for(db, c, req, t) if result["private_feed"] else None
    if grant:
        # A stopped private trial remains manageable, but stays out of normal sign-in.
        result["device"] = True
        if grant["scope"]:
            report = display.approved(db, c, req, t)
            if not report or display.present(report, t)["state"] in {
                "paused",
                "finished",
                "login_timeout",
                "offline",
            }:
                result["device_inactive"] = True
        if owner and result["guest_used"] and previous(db, c, req, owner, t):
            result["receipt"] = True
    return result


def routes(app, c, remote, me, raw):
    callback = c.origin + "/api/query/callback"

    def identity(db, req, t):
        try:
            u = me(db, req, t)
        except Problem as exc:
            if exc.status != 401:
                raise
            u = None
        if u:
            return u, digest(c, "lookup-session", raw(req))
        return None, visitor(c, req, t)

    def finish(db, req, owner, result, t, res=None):
        u, current = identity(db, req, t)
        if owner != current:
            raise Problem(409, "账号状态已变化，请刷新页面。")
        if (
            result["state"] == "ok"
            and not u
            and not db.execute(
                "INSERT OR IGNORE INTO guest_queries VALUES(?,?)", (owner, t + YEAR)
            ).rowcount
        ):
            return {"state": "login_required"}
        if not u and res is not None and result.get("single"):
            res.set_cookie(
                display.receipt_cookie(c),
                receipt_tag(c, req, owner, result),
                secure=c.secure,
                httponly=True,
                samesite="strict",
                max_age=max(0, result["valid_until"] - t),
            )
        return result

    @app.post("/api/query")
    def lookup(req: Request, res: Response, room: models.Room):
        rate(c, "query-ip:" + remote(req), 90, 300)
        t = now()
        with connect(c) as db:
            u, owner = identity(db, req, t)
            if not u and used(db, owner):
                return {"state": "login_required"}
            result = sources.private(db, c, req, room, t)
            row = sources.member_room(db, u, t)
            if (
                not result
                and row
                and sources.matches(row, room)
                and not row["scope"].startswith("public:")
            ):
                if plans.connected(db, c, u, room, t):
                    result = sources.cached(db, c, row, room, t, "authorized", u["joined"])
                    if result["state"] == "reauth" and c.meter_enabled:
                        result = None
                elif row["state"] == "limited":
                    result = {"state": "limited"}
        if not result and sources.available(c, room):
            result = sources.lookup_public(c, room)
            if result["state"] == "reauth":
                result = None
        with connect(c, True) as db:
            if result is None:
                state = "unconnected"
                if c.meter_enabled:
                    state = (
                        "limited"
                        if sources.paused(db, c, c.meter_url, now())
                        else "authorization_required"
                    )
                return {"state": state}
            if result["state"] == "ok" and result["source"] == "private":
                result = sources.private(db, c, req, room, now()) or {"state": "unavailable"}
            if result["state"] == "ok" and result["source"] == "public" and u:
                plans.activate(db, c, room, result, now(), u["id"])
            return finish(db, req, owner, result, now(), res)

    @app.post("/api/query/device")
    def device_lookup(req: Request, res: Response):
        # Only the approved room, never query a provider or fall back to a different source.
        rate(c, "query-ip:" + remote(req), 90, 300)
        t = now()
        with connect(c, True) as db:
            u, owner = identity(db, req, t)
            if not u and used(db, owner):
                return {"state": "login_required"}
            report = display.approved(db, c, req, t)
            if not report:
                return {"state": "unavailable"}
            return finish(db, req, owner, sources.device_result(c, report, t), t, res)

    @app.post("/api/query/device/receipt")
    def view_previous(req: Request):
        rate(c, "query-ip:" + remote(req), 90, 300)
        t = now()
        with connect(c) as db:
            u, owner = identity(db, req, t)
            if not u:
                value = previous(db, c, req, owner, t)
                if value:
                    return value
        return {"state": "finished"}

    @app.post("/api/plan/state")
    def switch_plan(req: Request, payload: models.PlanState):
        t = now()
        with connect(c, True) as db:
            return plans.switch(db, c, me(db, req, t), payload, t)

    @app.post("/api/plan")
    def save_plan(req: Request, p: models.Plan):
        t = now()
        with connect(c, True) as db:
            return plans.save(db, c, me(db, req, t), p, t)

    @app.post("/api/plan/remove")
    def remove_plan(req: Request):
        with connect(c, True) as db:
            u = me(db, req, now())
            accounts.leave(db, u["id"])
            db.execute(
                "DELETE FROM lookup_flows WHERE owner=?", (digest(c, "lookup-session", raw(req)),)
            )
        return {"ok": True}

    if not c.meter_enabled:
        return

    @app.post("/api/query/authorize")
    def begin(req: Request, payload: models.Authorization):
        rate(c, "authorize:" + remote(req), 15, 900)
        t = now()
        with connect(c, True) as db:
            u, owner = identity(db, req, t)
            if not u and (payload.monitor or used(db, owner)):
                raise Problem(401, "请先登录 BUPTPower。")
            if sources.paused(db, c, c.meter_url, t):
                raise Problem(429, "数据源限制查询，已暂停。")
            if payload.monitor:
                plans.check_address(db, u, payload.room, t)
                saved = db.execute("SELECT * FROM plans WHERE user=?", (u["id"],)).fetchone()
                if saved and plans.address(saved) != payload.room:
                    raise Problem(409, "请先核对提醒计划中的宿舍，或只查询这一次。")
            state = token()
            proof = digest(c, "lookup", owner + "." + state)
            db.execute(
                """INSERT OR REPLACE INTO lookup_flows(owner,proof,room,monitor,expires,user)
                   VALUES(?,?,?,?,?,?)""",
                (
                    owner,
                    proof,
                    payload.room.model_dump_json(),
                    payload.monitor,
                    t + 300,
                    u["id"] if u else None,
                ),
            )
        return {"url": meter.authorize_url(c, callback, state, proof)}

    @app.get("/api/query/callback")
    def callback_page(req: Request, state: str = "", code: str = ""):
        failed = RedirectResponse("/?lookup=failed", 303)
        if not state or len(state) > 128 or not code or len(code) > 2048:
            return failed
        try:
            t = now()
            with connect(c, True) as db:
                u, owner = identity(db, req, t)
                proof = digest(c, "lookup", owner + "." + state)
                row = db.execute(
                    """UPDATE lookup_flows SET proof='pending:' || proof
                       WHERE owner=? AND proof=? AND expires>? RETURNING *""",
                    (owner, proof, t),
                ).fetchone()
                if not row or (not u and (row["monitor"] or used(db, owner))):
                    return failed
                if sources.paused(db, c, c.meter_url, t):
                    return RedirectResponse("/?lookup=limited", 303)
            room = models.Room.model_validate_json(row["room"])
            secret, expires = meter.exchange(
                c,
                {
                    "code": code,
                    "redirect_uri": callback,
                    "grant_type": "authorization_code",
                    "code_verifier": digest(c, "verifier", proof),
                },
                now(),
            )
            access, _ = json.loads(secret)
            raw_result = meter.request(
                c.meter_url, headers={"Authorization": "Bearer " + access}, params=room.model_dump()
            )
            t = now()
            sample = sources.checked(c, room, raw_result, t)
            with connect(c, True) as db:
                u, current = identity(db, req, t)
                if owner != current or (not u and (row["monitor"] or used(db, owner))):
                    return failed
                result = sources.answer(room, "authorized", sample.remaining, sample.observed, t)
                if not db.execute(
                    """UPDATE lookup_flows SET result=?,expires=? WHERE proof=? AND owner=? AND expires>?""",
                    (json.dumps(result), t + 120, "pending:" + proof, owner, t),
                ).rowcount:
                    return failed
                if row["monitor"]:
                    existing = db.execute("SELECT * FROM plans WHERE user=?", (u["id"],)).fetchone()
                    if existing and plans.address(existing) != room:
                        raise Problem(409, "提醒计划中的宿舍已变更。")
                    rid = plans.bind_verified(db, c, u, room, t, "oauth", sample.observed)
                    if existing and not u["subscribed"]:
                        db.execute("UPDATE users SET subscribed=0 WHERE id=?", (u["id"],))
                    meter.grant(db, c, u["id"], rid, secret, expires)
                    db.execute(
                        "UPDATE rooms SET next_due=MAX(next_due,?) WHERE id=?",
                        (t + c.interval, rid),
                    )
                    monitor.save_reading(db, c, rid, sample.remaining, sample.observed, t, "server")
            return RedirectResponse("/?lookup=ready", 303)
        except meter.Failure as exc:
            if exc.kind == "limited":
                with connect(c, True) as db:
                    sources.pause(db, c, c.meter_url, now(), exc.wait)
                return RedirectResponse("/?lookup=limited", 303)
            if exc.kind in {"stale", "room_mismatch"}:
                return RedirectResponse("/?lookup=" + exc.kind, 303)
            return failed
        except (ValueError, Problem, httpx.HTTPError, RecursionError):
            return failed

    @app.post("/api/query/result")
    def result(req: Request):
        t = now()
        with connect(c, True) as db:
            _, owner = identity(db, req, t)
            row = db.execute(
                """DELETE FROM lookup_flows WHERE owner=? AND result IS NOT NULL AND expires>?
                   RETURNING result""",
                (owner, t),
            ).fetchone()
            if not row:
                raise Problem(409, "此次查询已完成或超时，请重新查询。")
            value = json.loads(row["result"])
            if value["observed"] < t - c.stale_after:
                return {"state": "stale"}
            return finish(db, req, owner, value, t)
