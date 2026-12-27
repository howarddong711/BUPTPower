"""Read-only data sources. A public provider must be explicitly configured by the operator."""

from __future__ import annotations

import re

import httpx

from . import display, meter, monitor
from .db import Problem, connect, digest, now, token
from .models import Level, Room


class Sample(Room):
    remaining: Level
    observed: int


def available(c, room):
    return bool(c.public_meter and room.campus in c.public_campuses)


def scope(c, mode, floor):
    target = c.public_meter if mode == "public" else c.meter_url
    return f"{mode}:{digest(c, mode, target)}:{floor}"


def matches(row, room):
    return all(row[k] == getattr(room, k) for k in ("campus", "building", "number")) and (
        not row["scope"] or row["scope"].endswith(f":{room.floor}")
    )


def member_room(db, u, t):
    if u and u["room"] and u["expires"] > t:
        return db.execute("SELECT * FROM rooms WHERE id=?", (u["room"],)).fetchone()


def private_room(report):
    if report:
        campus, building, floor, number = report.room
        m = re.fullmatch(r"([0-9]{1,2})(?:楼|层)?", floor)
        if m:
            try:
                return Room(campus=campus, building=building, floor=int(m[1]), number=number)
            except ValueError:
                pass


def answer(room, source, value, observed, received, next_at=None):
    return {
        "state": "ok",
        "room": room.model_dump(),
        "source": source,
        "remaining": value,
        "observed": observed,
        "received": received,
        "next_at": next_at,
    }


def private(db, c, req, room, t):
    report = display.approved(db, c, req, t)
    if not report or private_room(report) != room:
        return None
    return device_result(c, report, t)


def device_result(c, report, t):
    """The host may publish either a running feed or a time-bounded single reading."""
    room = private_room(report)
    if not room:
        return {"state": "unavailable"}
    view = display.present(report, t)
    if view["state"] == "snapshot":
        if not report.ends or report.samples != 1 or report.next_check is not None:
            return {"state": "unavailable"}
    elif view["state"] not in ("monitoring", "checking"):
        return {"state": view["state"]}
    if view["remaining"] is None or not report.samples:
        return {"state": "unavailable" if view["state"] == "snapshot" else "pending"}
    if not (t - c.stale_after <= view["observed"] <= t and 0 < view["received"] <= t):
        return {"state": "stale"}
    result = answer(
        room, "private", view["remaining"], view["observed"], view["received"], view["next_check"]
    )
    if view["state"] == "snapshot":
        if view["received"] < view["observed"] or view["observed"] <= t - c.stale_after:
            return {"state": "stale"}
        result.update(single=True, valid_until=min(report.ends, view["observed"] + c.stale_after))
    return result


def pause(db, c, url, t, delay):
    db.execute(
        """INSERT INTO source_pauses VALUES(?,?)
           ON CONFLICT(source) DO UPDATE SET until=MAX(until,excluded.until)""",
        (digest(c, "provider", url), t + max(delay, 86400)),
    )


def paused(db, c, url, t):
    return bool(
        db.execute(
            "SELECT 1 FROM source_pauses WHERE source=? AND until>?",
            (digest(c, "provider", url), t),
        ).fetchone()
    )


def checked(c, room, raw, t):
    reading = Sample.model_validate(raw)
    if any(getattr(reading, k) != v for k, v in room.model_dump().items()):
        raise meter.Failure("room_mismatch")
    if reading.observed > t:
        raise meter.Failure("unavailable")
    if reading.observed < t - c.stale_after:
        raise meter.Failure("stale")
    return reading


def cached(db, c, row, room, t, source, joined=0):
    current = monitor.latest(db, row["id"])
    if (
        current
        and current["source"] == "server"
        and max(t - c.stale_after, joined) <= current["observed"] <= t
    ):
        return answer(
            room,
            source,
            current["remaining"],
            current["observed"],
            current["received"],
            row["next_due"],
        )
    if row["state"] == "collecting" and (row["lease_until"] or 0) > t:
        return {"state": "pending"}
    if row["state"] in {"limited", "room_mismatch", "reauth", "unavailable", "stale"}:
        return {"state": row["state"]}
    return {"state": "stale" if current else "pending"}


def public_row(db, c, room):
    return db.execute(
        """SELECT * FROM rooms WHERE scope=? AND campus=? AND building=? AND number=?""",
        (scope(c, "public", room.floor), room.campus, room.building, room.number),
    ).fetchone()


def lookup_public(c, room, background=False):
    """One short lease per room, regardless of callers. Never hold a DB lock over the network."""
    if not available(c, room):
        return {"state": "unconnected"}
    t = now()
    with connect(c, True) as db:
        row = public_row(db, c, room)
        if row and (row["next_due"] > t or (row["lease_until"] or 0) > t):
            return cached(db, c, row, room, t, "public")
        if paused(db, c, c.public_meter, t):
            return {"state": "limited"}
        if background and (not row or not monitor.members(db, row["id"], t)):
            return {"state": "inactive"}
        if not row:
            db.execute(
                "INSERT INTO rooms(scope,campus,building,number) VALUES(?,?,?,?)",
                (scope(c, "public", room.floor), room.campus, room.building, room.number),
            )
            row = public_row(db, c, room)
        rid = row["id"]
        lease = token()
        db.execute(
            """UPDATE rooms SET state='collecting',lease_hash=?,lease_until=?,
               last_attempt=?,next_due=? WHERE id=?""",
            (lease, t + 90, t, t + c.interval, rid),
        )
    failure = reading = None
    try:
        raw = meter.request(c.public_meter, params=room.model_dump())
        reading = checked(c, room, raw, now())
    except meter.Failure as exc:
        failure = exc
    except (ValueError, httpx.HTTPError, RecursionError):
        failure = meter.Failure("unavailable")
    t = now()
    with connect(c, True) as db:
        if failure and failure.kind == "limited":
            pause(db, c, c.public_meter, t, failure.wait)
        if not db.execute(
            """UPDATE rooms SET lease_hash=NULL, lease_until=NULL
               WHERE id=? AND lease_hash=? AND lease_until>?""",
            (rid, lease, t),
        ).rowcount:
            return {"state": "unavailable"}
        if reading:
            try:
                monitor.save_reading(db, c, rid, reading.remaining, reading.observed, t, "server")
            except Problem:
                failure = meter.Failure("unavailable")
        if failure:
            delay = max(failure.wait, min(86400, c.interval * 2 ** min(row["failures"], 3)))
            db.execute(
                """UPDATE rooms SET state=?,last_issue=?,next_due=?,failures=failures+1 WHERE id=?""",
                (failure.kind, failure.kind, t + delay, rid),
            )
        return cached(db, c, public_row(db, c, room), room, t, "public")


def poll(c):
    t = now()
    with connect(c) as db:
        if paused(db, c, c.public_meter, t):
            return
        rows = db.execute(
            """SELECT r.* FROM rooms r WHERE scope LIKE ? AND next_due<=?
            AND EXISTS(SELECT 1 FROM users u WHERE u.room=r.id AND u.expires>? AND u.subscribed=1)
            ORDER BY next_due,id LIMIT 8""",
            (scope(c, "public", "%"), t, t),
        ).fetchall()
    for row in rows:
        room = Room(
            campus=row["campus"],
            building=row["building"],
            number=row["number"],
            floor=int(row["scope"].rsplit(":", 1)[-1]),
        )
        lookup_public(c, room, background=True)
