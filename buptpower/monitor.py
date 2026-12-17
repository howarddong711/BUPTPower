"""One lease per room. All mutations happen inside a short SQLite write transaction."""

from __future__ import annotations

import secrets

from .accounts import require_room, user
from .db import Problem, digest, token

ERRORS = {
    "reauth": "学校登录已过期，请重新登录后恢复采集。",
    "limited": "学校页面提示访问受限，已暂停采集，请按页面提示等待。",
    "unavailable": "采集器未能读取电量，请检查查电页面。",
    "room_mismatch": "页面房间与绑定宿舍不符，已停止此设备。",
    "timeout": "采集任务未按时返回。",
}


def members(db, rid, t):
    return db.execute(
        """SELECT * FROM users WHERE room=? AND expires>? AND subscribed=1""", (rid, t)
    ).fetchall()


def notice(db, u, kind, title, body, t):
    nid = db.execute(
        "INSERT INTO notices(user,kind,title,body,created) VALUES(?,?,?,?,?) RETURNING id",
        (u["id"], kind, title, body, t),
    ).fetchone()[0]
    if u["email_on"] and u["email"] and u["subscribed"] and u["expires"] > t:
        db.execute("INSERT INTO outbox(notice,address,due) VALUES(?,?,?)", (nid, u["email"], t))


def evaluate(db, u, value, t):
    if not u["subscribed"]:
        return
    low = value <= u["threshold"]
    if low == bool(u["low"]):
        return
    if low:
        notice(
            db,
            u,
            "low",
            "宿舍电量偏低",
            f"剩余 {value:g} 度，已达到你设置的 {u['threshold']:g} 度提醒线。请到学校页面核对并及时充值。",
            t,
        )
    else:
        notice(
            db,
            u,
            "recovered",
            "电量已恢复",
            f"剩余 {value:g} 度，已高于你的 {u['threshold']:g} 度提醒线。",
            t,
        )
    db.execute("UPDATE users SET low=? WHERE id=?", (low, u["id"]))


def latest(db, rid):
    return db.execute(
        "SELECT * FROM readings WHERE room=? ORDER BY observed DESC LIMIT 1", (rid,)
    ).fetchone()


def subscribe(db, c, u, threshold, subscribed, email_on, t):
    rid = require_room(u, t)
    if email_on and (not c.mail or not u["email"]):
        raise Problem(400, "请先配置邮件服务并验证收件地址。")
    if not email_on or not subscribed:
        db.execute(
            """DELETE FROM outbox WHERE state!='sent' AND notice IN
                  (SELECT id FROM notices WHERE user=?)""",
            (u["id"],),
        )
    db.execute(
        """UPDATE users SET threshold=?,subscribed=?,email_on=?,
        low=CASE WHEN ? THEN low ELSE 0 END WHERE id=?""",
        (threshold, subscribed, email_on, subscribed, u["id"]),
    )
    row = latest(db, rid)
    if row and row["observed"] >= max(u["joined"], t - c.stale_after):
        evaluate(db, user(db, u["id"]), row["remaining"], t)


def save_reading(db, c, rid, value, at, t, source, timed=True):
    if not (0 <= value <= 100000) or not (t - 86400 * 90 <= at <= t):
        raise Problem(422, "请检查电量和更新时间，不能使用未来的时间。")
    prev = latest(db, rid)
    outcome = "new"
    if prev and source == "browser" and not timed and prev["remaining"] == value:
        # A repeated value with no meter timestamp cannot confirm a newer sample.
        outcome = "duplicate"
    elif prev and prev["observed"] >= at:
        if prev["observed"] == at and prev["remaining"] != value:
            raise Problem(409, "同一时间已有不同读数，请核对学校显示的更新时间。")
        outcome = "duplicate" if prev["observed"] == at else "older"
    else:
        db.execute(
            """INSERT INTO readings(room,observed,received,remaining,source,timed)
            VALUES(?,?,?,?,?,?)""",
            (rid, at, t, value, source, timed),
        )
    if source != "manual":
        db.execute(
            """UPDATE rooms SET last_attempt=?, last_success=?, failures=0, last_issue=NULL,
           state='ok' WHERE id=?""",
            (t, t, rid),
        )
    # An old successful HTTP response must never clear a stale-reading warning.
    if outcome == "new" and at >= t - c.stale_after:
        for u in members(db, rid, t):
            if at >= u["joined"]:
                evaluate(db, u, value, t)
    return outcome


def pair(db, c, value, t):
    row = db.execute(
        "SELECT * FROM codes WHERE kind='pair' AND hash=? AND expires>?",
        (digest(c, "pair", value), t),
    ).fetchone()
    if not row:
        raise Problem(403, "配对码无效或已过期，请重新生成。")
    u = user(db, row["user"])
    rid = require_room(u, t)
    from .accounts import unpair

    unpair(db, u["id"])
    raw = token()
    db.execute(
        "INSERT INTO devices(user,hash,created,seen) VALUES(?,?,?,?)",
        (u["id"], digest(c, "device", raw), t, t),
    )
    r = db.execute("SELECT campus,building,number FROM rooms WHERE id=?", (rid,)).fetchone()
    return {"device": raw, "room": dict(r)}


def device(db, c, raw, t):
    d = db.execute(
        """SELECT d.*,u.room,u.expires FROM devices d JOIN users u ON u.id=d.user
        WHERE d.hash=? AND u.room IS NOT NULL AND u.expires>?""",
        (digest(c, "device", raw), t),
    ).fetchone()
    if not d:
        raise Problem(401, "采集授权无效，请重新配对。")
    db.execute("UPDATE devices SET seen=? WHERE id=?", (t, d["id"]))
    return d


def active(db, rid, t):
    return db.execute(
        """SELECT d.* FROM devices d JOIN users u ON u.id=d.user
        WHERE u.room=? AND u.expires>? AND d.state='ready' AND d.seen>=?
        ORDER BY d.created,d.id LIMIT 1""",
        (rid, t, t - 900),
    ).fetchone()


def release(db, rid):
    db.execute(
        "UPDATE rooms SET lease_hash=NULL,lease_device=NULL,lease_until=NULL WHERE id=?", (rid,)
    )


def claim(db, c, d, t):
    rid = d["room"]
    r = db.execute("SELECT * FROM rooms WHERE id=?", (rid,)).fetchone()
    if d["state"] != "ready":
        return {"status": d["state"]}
    if not members(db, rid, t):
        return {"status": "paused"}
    primary = active(db, rid, t)
    if not primary or primary["id"] != d["id"]:
        return {"status": "standby"}
    if r["lease_hash"] or t < r["next_due"] or r["state"] == "limited":
        return {
            "status": "limited" if r["state"] == "limited" else "waiting",
            "next": r["next_due"],
        }
    lease = token()
    db.execute(
        """UPDATE rooms SET next_due=?,lease_device=?,lease_hash=?,lease_until=?,
           state='collecting',last_attempt=? WHERE id=?""",
        (t + c.interval, d["id"], digest(c, "lease", lease), t + 180, t, rid),
    )
    return {"status": "collect", "lease": lease, "expires": t + 180, "next": t + c.interval}


def fail(db, c, r, kind, t):
    rid = r["id"]
    count = r["failures"] + 1
    delay = min(86400, c.interval * (2 ** min(count - 1, 3)))
    if kind == "limited":
        delay = max(delay, 86400)
    if kind in ("reauth", "room_mismatch"):
        d = db.execute("SELECT * FROM devices WHERE id=?", (r["lease_device"],)).fetchone()
        if d:
            db.execute("UPDATE devices SET state=? WHERE id=?", (kind, d["id"]))
            notice(db, user(db, d["user"]), "auth", "需要检查采集授权", ERRORS[kind], t)
    db.execute(
        """UPDATE rooms SET failures=?,state=?,last_issue=?,next_due=MAX(next_due,?)
               WHERE id=?""",
        (count, kind, kind, t + delay, rid),
    )
    release(db, rid)


def report(db, c, d, lease, status, value, observed, t):
    r = db.execute("SELECT * FROM rooms WHERE id=?", (d["room"],)).fetchone()
    if (
        r["lease_device"] != d["id"]
        or not r["lease_hash"]
        or r["lease_until"] <= t
        or not secrets.compare_digest(r["lease_hash"], digest(c, "lease", lease))
    ):
        raise Problem(409, "该采集任务已结束。")
    if status == "limited":
        fail(db, c, r, status, t)
        return status
    if not members(db, d["room"], t):
        release(db, d["room"])
        db.execute("UPDATE rooms SET state='waiting' WHERE id=?", (d["room"],))
        return "paused"
    if status != "ok":
        fail(db, c, r, status, t)
        return status
    if value is None:
        raise Problem(422, "缺少电量。")
    outcome = save_reading(
        db,
        c,
        d["room"],
        value,
        observed if observed is not None else t,
        t,
        "browser",
        observed is not None,
    )
    release(db, d["room"])
    return outcome


def maintain(db, c, t):
    for r in db.execute("SELECT * FROM rooms WHERE lease_until<=?", (t,)).fetchall():
        fail(db, c, r, "timeout", t)
    # Only once for a stale period. A newer reading makes the previous notice ineligible.
    for r in db.execute(
        """SELECT r.id,MAX(v.observed) AS last FROM rooms r
       JOIN readings v ON v.room=r.id GROUP BY r.id HAVING last<?""",
        (t - c.stale_after,),
    ).fetchall():
        for u in members(db, r["id"], t):
            sent = db.execute(
                "SELECT 1 FROM notices WHERE user=? AND kind='stale' AND created>=?",
                (u["id"], r["last"]),
            ).fetchone()
            if not sent and r["last"] >= u["joined"]:
                notice(
                    db,
                    u,
                    "stale",
                    "电量数据已过期",
                    "近期没有收到新读数，请打开学校查电页面核对，并检查采集设备。",
                    t,
                )
