"""Daily reminders in Beijing time, independent of the lifetime of a web login."""

import json
from datetime import UTC, datetime, timedelta

from . import accounts, meter, monitor, sources
from .db import Problem, connect, now
from .models import Room

DAY = 86400
OFFSET = 8 * 3600


def day(t):
    return (t + OFFSET) // DAY


def next_time(t, daily, last_day=None):
    if not daily:
        return None
    hours, minutes = map(int, daily.split(":"))
    due = day(t) * DAY - OFFSET + hours * 3600 + minutes * 60
    return due + DAY if due <= t or last_day == day(t) else due


def address(row):
    return Room(**{k: row[k] for k in ("campus", "building", "floor", "number")})


def connected(db, c, u, room, t):
    row = sources.member_room(db, u, t)
    if not row or not sources.matches(row, room):
        return False
    if row["scope"].startswith("public:"):
        return sources.available(c, room) and row["scope"] == sources.scope(c, "public", room.floor)
    if (
        row["scope"].startswith("oauth:")
        and not db.execute(
            "SELECT 1 FROM meter_grants WHERE user=? AND room=?", (u["id"], row["id"])
        ).fetchone()
    ):
        return False
    return meter.active(db, c, row["id"], t)


def summary(db, c, u, t):
    plan = db.execute("SELECT * FROM plans WHERE user=?", (u["id"],)).fetchone()
    if not plan:
        return None
    room = address(plan)
    active = connected(db, c, u, room, t)
    return {
        "room": room.model_dump(),
        "daily": plan["daily"],
        "low_alert": bool(plan["low_alert"]),
        "connected": active,
        "next_at": plan["next_at"] if active and u["subscribed"] else None,
    }


def check_address(db, u, room, t):
    current = sources.member_room(db, u, t)
    if current and not sources.matches(current, room):
        raise Problem(409, "查询其他宿舍不会改变提醒。请先在我的宿舍解除原绑定。")
    return current


def bind_verified(db, c, u, room, t, mode, observed):
    current = check_address(db, u, room, t)
    scope = sources.scope(c, mode, room.floor)
    if current:
        if current["scope"] and current["scope"] != scope:
            raise Problem(409, "已有其他来源的绑定，请先解除原绑定。")
        return current["id"]
    # Include only the just-verified sample and later readings, never the dorm's prior history.
    rid = accounts.bind(db, c, u["id"], room.campus, room.building, room.number, t, scope)
    db.execute("UPDATE users SET joined=? WHERE id=?", (observed, u["id"]))
    return rid


def save(db, c, u, p, t):
    uid = u["id"]
    room = p.room
    current = check_address(db, u, room, t)
    if p.email_on and (not c.mail or not u["email"]):
        raise Problem(409, "请先用已验证的邮箱登录。")
    if not current and p.enabled and sources.available(c, room):
        public = sources.public_row(db, c, room)
        if public:
            hit = sources.cached(db, c, public, room, t, "public")
            if hit["state"] == "ok":
                bind_verified(db, c, u, room, t, "public", hit["observed"])
                u = accounts.user(db, uid)
                current = sources.member_room(db, u, t)
    old = db.execute("SELECT * FROM plans WHERE user=?", (uid,)).fetchone()
    last = old["last_day"] if old else None
    due = next_time(t, p.daily, last) if p.enabled else None
    db.execute(
        """INSERT OR REPLACE INTO plans(user,campus,building,floor,number,daily,next_at,last_day,low_alert)
           VALUES(?,?,?,?,?,?,?,?,?)""",
        (uid, room.campus, room.building, room.floor, room.number, p.daily, due, last, p.low_alert),
    )
    db.execute(
        """DELETE FROM outbox WHERE state!='sent' AND notice IN
               (SELECT id FROM notices WHERE user=? AND
                (kind='daily' OR (kind IN ('low','recovered') AND ?=0)))""",
        (uid, p.low_alert),
    )
    if not p.low_alert:
        db.execute("UPDATE users SET low=0 WHERE id=?", (uid,))
    if current:
        monitor.subscribe(db, c, accounts.user(db, uid), p.threshold, p.enabled, p.email_on, t)
    else:
        # A preference never establishes membership, authorizes a read or sends a message.
        db.execute(
            "UPDATE users SET threshold=?, subscribed=?, email_on=? WHERE id=?",
            (p.threshold, p.enabled, p.email_on, uid),
        )
    return summary(db, c, accounts.user(db, uid), t)


def switch(db, c, u, payload, t):
    """Suspend a user's deliveries while retaining the chosen schedule, channels and threshold."""
    uid = u["id"]
    plan = db.execute("SELECT * FROM plans WHERE user=?", (uid,)).fetchone()
    if not plan or address(plan) != payload.room:
        raise Problem(409, "提醒宿舍已变更，请刷新后再操作。")
    if payload.enabled and not (plan["daily"] or plan["low_alert"]):
        raise Problem(409, "请先在提醒设置中选择一种提醒。")
    if bool(u["subscribed"]) == payload.enabled:
        return summary(db, c, u, t)
    if payload.enabled and u["email_on"] and not (c.mail and u["email"]):
        raise Problem(409, "邮箱暂不可用，请在提醒设置中改为仅接收站内消息。")
    next_at = next_time(t, plan["daily"], plan["last_day"]) if payload.enabled else None
    db.execute("UPDATE plans SET next_at=? WHERE user=?", (next_at, uid))
    db.execute("UPDATE users SET subscribed=? WHERE id=?", (payload.enabled, uid))
    current = accounts.user(db, uid)
    if not payload.enabled:
        db.execute(
            """DELETE FROM outbox WHERE state!='sent' AND notice IN
               (SELECT id FROM notices WHERE user=?)""",
            (uid,),
        )
    elif connected(db, c, current, payload.room, t):
        last = monitor.latest(db, u["room"])
        if (
            last
            and last["source"] == "server"
            and max(u["joined"], t - c.stale_after) <= last["observed"] <= t
        ):
            monitor.evaluate(db, current, last["remaining"], t)
    return summary(db, c, current, t)


def activate(db, c, room, result, t, uid=None):
    """Attach opt-in pending plans only to the exact explicitly public source."""
    if result["state"] != "ok" or result["source"] != "public" or not sources.available(c, room):
        return
    users = db.execute(
        """SELECT u.* FROM users u JOIN plans p ON p.user=u.id
             WHERE u.room IS NULL AND u.subscribed=1 AND (? IS NULL OR u.id=?)
             AND p.campus=? AND p.building=? AND p.floor=? AND p.number=?""",
        (uid, uid, room.campus, room.building, room.floor, room.number),
    ).fetchall()
    for u in users:
        bind_verified(db, c, u, room, t, "public", result["observed"])
        monitor.evaluate(db, accounts.user(db, u["id"]), result["remaining"], t)


def pending(c, t):
    # A saved plan may precede the first public reading. Never use a private
    # browser report or another person's grant to activate such a plan.
    with connect(c) as db:
        if sources.paused(db, c, c.public_meter, t):
            return
        rooms = db.execute(
            """SELECT DISTINCT p.campus,p.building,p.floor,p.number
            FROM plans p JOIN users u ON p.user=u.id
            LEFT JOIN rooms r ON r.scope=? || p.floor AND r.campus=p.campus
                AND r.building=p.building AND r.number=p.number
            WHERE u.room IS NULL AND u.subscribed=1 AND p.campus IN (SELECT value FROM json_each(?))
                AND (r.id IS NULL OR r.next_due<=? OR r.state='ok')
            ORDER BY p.campus,p.building,p.number LIMIT 8""",
            (sources.scope(c, "public", ""), json.dumps(c.public_campuses), t),
        ).fetchall()
    for item in rooms:
        room = address(item)
        result = sources.lookup_public(c, room)
        with connect(c, True) as db:
            activate(db, c, room, result, now())


def due(db, c, t):
    items = db.execute(
        """SELECT p.* FROM plans p JOIN users u ON u.id=p.user
        WHERE p.next_at<=? AND u.subscribed=1 AND u.expires>? AND u.room IS NOT NULL""",
        (t, t),
    ).fetchall()
    for plan in items:
        u = accounts.user(db, plan["user"])
        daily = plan["daily"]
        if not daily:
            continue
        if day(plan["next_at"]) != day(t):
            # A restart may skip an old report, never send yesterday's report as today's.
            db.execute(
                "UPDATE plans SET next_at=? WHERE user=?",
                (next_time(t, daily, plan["last_day"]), u["id"]),
            )
            continue
        if plan["last_day"] == day(t) or t - plan["next_at"] > 3600:
            db.execute("UPDATE plans SET next_at=? WHERE user=?", (next_time(t, daily), u["id"]))
            continue
        room = address(plan)
        if not connected(db, c, u, room, t):
            continue
        latest = monitor.latest(db, u["room"])
        if (
            not latest
            or latest["source"] != "server"
            or not (max(u["joined"], t - c.stale_after) <= latest["observed"] <= t)
        ):
            continue
        at = datetime.fromtimestamp(latest["observed"], UTC) + timedelta(hours=8)
        monitor.notice(
            db,
            u,
            "daily",
            "每日电量简报",
            f"{room.campus} · {room.building} {room.number} 剩余 {latest['remaining']:g} 度。"
            f"\n电表更新时间 {at:%m 月 %d 日 %H:%M}（北京时间）。",
            t,
        )
        db.execute(
            "UPDATE plans SET next_at=?, last_day=? WHERE user=?",
            (next_time(t, daily, day(t)), day(t), u["id"]),
        )
