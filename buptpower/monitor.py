"""One lease per room. All mutations happen inside a short SQLite write transaction."""

from __future__ import annotations

from .accounts import require_room, user
from .db import Problem

ERRORS = {
    "reauth": "自动查电授权已失效，请重新授权。",
    "limited": "查询受限，已暂停自动更新。请遵循数据源的限制。",
    "unavailable": "暂时无法从数据源获取读数，稍后会自动重试。",
    "room_mismatch": "数据源的房间与绑定宿舍不符，授权已停用。",
    "stale": "最近一次电量已过期，请等待新读数。",
    "timeout": "查询任务未按时返回。",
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
    if u["email_on"] and u["email"] and u["subscribed"] and u["expires"] and u["expires"] > t:
        db.execute("INSERT INTO outbox(notice,address,due) VALUES(?,?,?)", (nid, u["email"], t))


def evaluate(db, u, value, t):
    if (
        not u["subscribed"]
        or db.execute("SELECT 1 FROM plans WHERE user=? AND low_alert=0", (u["id"],)).fetchone()
    ):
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
    if prev and source == "server" and not timed and prev["remaining"] == value:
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


def maintain(db, c, t):
    db.execute(
        """UPDATE rooms SET lease_hash=NULL,lease_until=NULL,state='timeout',last_issue='timeout'
        WHERE lease_until<=? AND state='collecting'""",
        (t,),
    )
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
                    "近期没有收到新读数，请打开学校查电页面核对。",
                    t,
                )
