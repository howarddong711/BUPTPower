"""Optional OAuth 2.0 PKCE source. No campus passwords or browser sessions."""

import base64
import hashlib
import json
from email.utils import parsedate_to_datetime
from urllib.parse import urlencode

import httpx
from cryptography.fernet import Fernet, InvalidToken
from fastapi import Request
from fastapi.responses import RedirectResponse

from . import accounts, monitor
from .db import Problem, connect, digest, now, token
from .models import Binding, Level


class Reading(Binding):
    remaining: Level
    observed: int


class Failure(Exception):
    def __init__(self, kind, wait=0):
        self.kind = kind
        self.wait = wait


def cipher(c, uid, rid):
    context = json.dumps(
        [uid, rid, c.origin, c.meter_authorize, c.meter_token, c.meter_url, c.meter_client]
    )
    key = bytes.fromhex(digest(c, "meter", context))
    return Fernet(base64.urlsafe_b64encode(key))


def retry_seconds(raw, t):
    """Honor both standard Retry-After forms. A missing value never shortens the pause."""
    value = raw.strip()
    if value.isascii() and value.isdecimal() and len(value) <= 12:
        return max(86400, int(value))
    try:
        deadline = parsedate_to_datetime(value)
        if deadline.tzinfo is not None:
            return max(86400, int(deadline.timestamp()) - t)
    except (ValueError, OverflowError, TypeError, OSError):
        pass
    return 86400


def request(url, **kwargs):
    with (
        httpx.Client(follow_redirects=False, timeout=8, trust_env=False) as client,
        client.stream("POST" if "data" in kwargs else "GET", url, **kwargs) as r,
    ):
        if r.status_code == 429:
            retry = r.headers.get("retry-after", "")
            raise Failure("limited", retry_seconds(retry, now()))
        if r.status_code in (400, 401, 403):
            raise Failure("reauth")
        if r.status_code != 200:
            raise Failure("unavailable")
        body = bytearray()
        for part in r.iter_bytes():
            body.extend(part)
            if len(body) > 32768:
                raise Failure("unavailable")
        value = json.loads(body)
        if not isinstance(value, dict):
            raise Failure("unavailable")
        return value


def exchange(c, data, t):
    answer = request(c.meter_token, data={**data, "client_id": c.meter_client})
    access, refresh, ttl = (
        answer.get("access_token"),
        answer.get("refresh_token", data.get("refresh_token")),
        answer.get("expires_in"),
    )
    if (
        str(answer.get("token_type")).lower() != "bearer"
        or type(ttl) is not int
        or not 60 <= ttl <= 31536000
        or not isinstance(access, str)
        or not access
        or (refresh is not None and not isinstance(refresh, str))
    ):
        raise Failure("reauth")
    return json.dumps([access, refresh]).encode(), t + ttl


def grant(db, c, uid, rid, secret, expires):
    encrypted = cipher(c, uid, rid).encrypt(secret)
    db.execute(
        "INSERT OR REPLACE INTO meter_grants VALUES(?,?,?,?,?)",
        (uid, rid, encrypted, expires, token()),
    )
    db.execute(
        """UPDATE rooms SET state='waiting',last_issue=NULL
                  WHERE id=? AND state IN ('reauth','room_mismatch')""",
        (rid,),
    )


def authorize_url(c, callback, state, proof):
    verifier = digest(c, "verifier", proof)
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    )
    return (
        c.meter_authorize
        + "?"
        + urlencode(
            {
                "client_id": c.meter_client,
                "redirect_uri": callback,
                "response_type": "code",
                "scope": "electricity.read",
                "state": state,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
            }
        )
    )


def detach_if_delegated(db, uid):
    # OAuth-only membership ends with that person's grant. Independently verified
    # (legacy) membership can continue to use a roommate's scheduled readings.
    row = db.execute(
        """SELECT r.id FROM rooms r JOIN users u ON u.room=r.id
                      WHERE u.id=? AND r.scope LIKE 'oauth:%'""",
        (uid,),
    ).fetchone()
    if not row:
        return
    db.execute(
        "DELETE FROM outbox WHERE state!='sent' AND notice IN (SELECT id FROM notices WHERE user=?)",
        (uid,),
    )
    db.execute("UPDATE users SET room=NULL,joined=NULL,expires=NULL,low=0 WHERE id=?", (uid,))
    db.execute(
        "DELETE FROM rooms WHERE id=? AND NOT EXISTS(SELECT 1 FROM users WHERE room=?)",
        (row["id"], row["id"]),
    )


def routes(app, c, me, raw):
    callback = c.origin + "/api/meter/callback"

    @app.post("/api/meter/revoke")
    def revoke(req: Request):
        with connect(c, True) as db:
            uid = me(db, req, now())["id"]
            db.execute("DELETE FROM lookup_flows WHERE user=?", (uid,))
            detach_if_delegated(db, uid)
            db.execute("DELETE FROM meter_grants WHERE user=?", (uid,))
            db.execute("DELETE FROM meter_flows WHERE user=?", (uid,))
        return {"ok": True}

    if not c.meter_enabled:
        return

    @app.post("/api/meter/start")
    def start(req: Request):
        t = now()
        state = token()
        proof = digest(c, "meter-flow", raw(req) + "." + state)
        with connect(c, True) as db:
            u = me(db, req, t)
            rid = accounts.require_room(u, t)
            if db.execute("SELECT scope FROM rooms WHERE id=?", (rid,)).fetchone()[0]:
                raise Problem(409, "请在首页选择宿舍重新查询。")
            db.execute(
                "INSERT OR REPLACE INTO meter_flows VALUES(?,?,?,?)", (u["id"], rid, proof, t + 300)
            )
        return {"url": authorize_url(c, callback, state, proof)}

    @app.get("/api/meter/callback")
    def finish(req: Request, state: str = "", code: str = ""):
        failed = RedirectResponse("/?meter=failed", 303)
        if not state or len(state) > 128 or not code or len(code) > 2048:
            return failed
        proof = digest(c, "meter-flow", raw(req) + "." + state)
        try:
            with connect(c, True) as db:
                u = me(db, req, now())
                rid = accounts.require_room(u, now())
                if not db.execute(
                    """UPDATE meter_flows SET hash='pending:' || hash
                        WHERE hash=? AND expires>? AND user=? AND room=? RETURNING user""",
                    (proof, now(), u["id"], rid),
                ).fetchone():
                    return failed
            secret, expires = exchange(
                c,
                {
                    "code": code,
                    "redirect_uri": callback,
                    "grant_type": "authorization_code",
                    "code_verifier": digest(c, "verifier", proof),
                },
                now(),
            )
            with connect(c, True) as db:
                current = me(db, req, now())
                if current["id"] != u["id"] or accounts.require_room(current, now()) != rid:
                    return failed
                # A new authorization, cancellation or logout during exchange wins.
                if not db.execute(
                    "DELETE FROM meter_flows WHERE user=? AND hash=? AND expires>? RETURNING user",
                    (u["id"], "pending:" + proof, now()),
                ).fetchone():
                    return failed
                grant(db, c, u["id"], rid, secret, expires)
        except (Problem, ValueError, Failure, httpx.HTTPError):
            return failed
        return RedirectResponse("/?meter=ready", 303)

    @app.post("/api/meter/resume")
    def resume(req: Request):
        with connect(c, True) as db:
            t = now()
            u = me(db, req, t)
            rid = accounts.require_room(u, t)
            if not db.execute(
                """UPDATE rooms SET state='waiting',last_issue=NULL,failures=0
                WHERE id=? AND next_due<=? AND state='limited'
                AND EXISTS(SELECT 1 FROM meter_grants WHERE user=? AND room=?)""",
                (rid, t, u["id"], rid),
            ).rowcount:
                raise Problem(409, "仍在限流期或没有有效授权。")
        return {"ok": True}


def active(db, c, rid, t):
    return c.meter_enabled and bool(
        db.execute(
            """SELECT 1 FROM meter_grants g JOIN users u ON u.id=g.user AND u.room=g.room
           WHERE g.room=? AND u.expires>? AND u.subscribed=1""",
            (rid, t),
        ).fetchone()
    )


def claim(db, c, t):
    from .sources import paused

    if not c.meter_enabled or paused(db, c, c.meter_url, t):
        return None
    row = db.execute(
        """SELECT r.id,r.campus,r.building,r.number,r.scope,g.user,g.secret,g.expires,g.revision
        FROM rooms r JOIN meter_grants g ON r.id=g.room
        JOIN users u ON g.user=u.id AND u.room=r.id
        WHERE u.expires>? AND u.subscribed=1 AND r.state!='limited'
          AND r.next_due<=? AND (r.lease_until IS NULL OR r.lease_until<=?)
        ORDER BY r.next_due,r.id,g.user LIMIT 1""",
        (t, t, t),
    ).fetchone()
    if not row:
        return None
    lease = token()
    db.execute(
        """UPDATE rooms SET next_due=?,lease_hash=?,lease_until=?,
       state='collecting',last_attempt=? WHERE id=?""",
        (t + c.interval, lease, t + 180, t, row["id"]),
    )
    return dict(row, lease=lease)


def valid(db, job, t):
    return db.execute(
        """SELECT 1 FROM meter_grants g JOIN users u ON u.id=g.user AND u.room=g.room
      JOIN rooms r ON r.id=g.room WHERE g.revision=? AND g.user=? AND g.room=?
      AND u.subscribed=1 AND u.expires>? AND r.lease_hash=? AND r.lease_until>?""",
        (job["revision"], job["user"], job["id"], t, job["lease"], t),
    ).fetchone()


def fetch(c, job, t):
    box = cipher(c, job["user"], job["id"])
    try:
        access, refresh = json.loads(box.decrypt(job["secret"]))
    except InvalidToken as exc:
        raise Failure("reauth") from exc
    if job["expires"] <= t + 30:
        if not refresh:
            raise Failure("reauth")
        secret, expires = exchange(c, {"grant_type": "refresh_token", "refresh_token": refresh}, t)
        access, _ = json.loads(secret)
        with connect(c, True) as db:
            if not valid(db, job, t):
                raise Failure("reauth")
            db.execute(
                "UPDATE meter_grants SET secret=?,expires=? WHERE revision=?",
                (box.encrypt(secret), expires, job["revision"]),
            )
    room = {k: job[k] for k in ("campus", "building", "number")}
    if job.get("scope", "").startswith("oauth:"):
        from .sources import Room, checked

        label = Room(**room, floor=int(job["scope"].rsplit(":", 1)[-1]))
        result = request(
            c.meter_url, headers={"Authorization": "Bearer " + access}, params=label.model_dump()
        )
        return checked(c, label, result, now())
    result = request(c.meter_url, headers={"Authorization": "Bearer " + access}, params=room)
    reading = Reading.model_validate(result)
    if any(getattr(reading, k) != v for k, v in room.items()):
        raise Failure("room_mismatch")
    return reading


def complete(db, c, job, t, reading=None, failure=None):
    rid = job["id"]
    r = db.execute(
        "SELECT * FROM rooms WHERE id=? AND lease_hash=?", (rid, job["lease"])
    ).fetchone()
    if not r:
        return
    accepted = valid(db, job, t)
    db.execute(
        "UPDATE rooms SET lease_hash=NULL,lease_until=NULL,state='waiting' WHERE id=?", (rid,)
    )
    if not accepted and (not failure or failure.kind != "limited"):
        return
    if reading is not None:
        try:
            monitor.save_reading(db, c, rid, reading.remaining, reading.observed, t, "server")
            return
        except Problem:
            failure = Failure("unavailable")
    kind = failure.kind
    delay = max(failure.wait, min(86400, c.interval * 2 ** min(3, r["failures"])))
    if kind == "limited":
        from .sources import pause

        pause(db, c, c.meter_url, t, delay)
    if kind in ("reauth", "room_mismatch"):
        db.execute("DELETE FROM meter_grants WHERE revision=?", (job["revision"],))
        detach_if_delegated(db, job["user"])
        monitor.notice(
            db, accounts.user(db, job["user"]), "auth", "请检查查电授权", monitor.ERRORS[kind], t
        )
    db.execute(
        """UPDATE rooms SET state=?,last_issue=?,failures=failures+1,
                 next_due=MAX(next_due,?) WHERE id=?""",
        (kind, kind, t + delay, rid),
    )


def poll(c):
    for _ in range(8):
        with connect(c, True) as db:
            job = claim(db, c, now())
        if not job:
            break
        reading = failure = None
        try:
            reading = fetch(c, job, now())
        except Failure as exc:
            failure = exc
        except (ValueError, httpx.HTTPError, RecursionError):
            failure = Failure("unavailable")
        with connect(c, True) as db:
            complete(db, c, job, now(), reading, failure)
