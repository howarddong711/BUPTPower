from . import meter, monitor


def dashboard(db, c, u, t):
    uid = u["id"]
    result = {
        "mode": c.mode,
        "mail": c.mail,
        "server_time": t,
        "interval": c.interval,
        "stale_after": c.stale_after,
        "user": {k: u[k] for k in ("nickname", "threshold", "joined", "expires", "email")},
        "room": None,
        "request": None,
        "readings": [],
        "notices": [],
    }
    result["user"].update({"subscribed": bool(u["subscribed"]), "email_on": bool(u["email_on"])})
    if not u["room"] or u["expires"] <= t:
        pending = db.execute(
            """SELECT receipt,campus,building,number FROM requests
                         WHERE user=? AND created>?""",
            (uid, t - 7 * 86400),
        ).fetchone()
        if pending:
            result["request"] = dict(pending)
        return result
    rid = u["room"]
    r = db.execute(
        """SELECT campus,building,number,last_success,last_attempt,next_due,state
                     FROM rooms WHERE id=?""",
        (rid,),
    ).fetchone()
    room = dict(r)
    room["subscribers"] = len(monitor.members(db, rid, t))
    room["issue"] = monitor.ERRORS.get(r["state"])
    room["automatic"] = meter.active(db, c, rid, t)
    room["can_authorize"] = c.meter_enabled
    room["authorized"] = bool(
        db.execute("SELECT 1 FROM meter_grants WHERE user=?", (uid,)).fetchone()
    )
    if not c.meter_enabled or (
        not room["automatic"] and room["state"] not in ("limited", "reauth", "room_mismatch")
    ):
        room["issue"] = None
        room["state"] = "demo" if c.mode == "demo" else "manual"
    result["room"] = room
    result["readings"] = [
        dict(row)
        for row in db.execute(
            """SELECT observed,remaining,source,timed,received
                    FROM readings WHERE room=? AND observed>=? ORDER BY observed DESC LIMIT 5000""",
            (rid, u["joined"]),
        ).fetchall()
    ][::-1]
    result["notices"] = [
        dict(row)
        for row in db.execute(
            """SELECT n.id,n.kind,n.title,n.body,n.created,n.seen,
             o.state AS delivery FROM notices n LEFT JOIN outbox o ON n.id=o.notice
             WHERE n.user=? ORDER BY n.id DESC LIMIT 50""",
            (uid,),
        )
    ]
    return result
