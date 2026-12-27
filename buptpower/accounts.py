"""Access and housing are distinct. Only an operator can approve a real room."""

from __future__ import annotations

import secrets
import sqlite3

from .config import Settings
from .db import Problem, digest, token

DAY = 86400


def user(db, uid):
    u = db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if not u:
        raise Problem(401, "请重新登录。")
    return u


def require_room(u, t):
    if not u["room"] or u["expires"] <= t:
        raise Problem(403, "请先核验当前住宿关系。")
    return u["room"]


def new_session(db, c: Settings, uid: int, t: int) -> str:
    value = token()
    db.execute(
        "INSERT INTO sessions VALUES(?,?,?)", (digest(c, "session", value), uid, t + 14 * DAY)
    )
    return value


def logged_in(db, c: Settings, session: str, t: int):
    r = db.execute(
        """SELECT u.*,s.expires AS session_until FROM sessions s JOIN users u ON u.id=s.user
        WHERE s.hash=? AND s.expires>?""",
        (digest(c, "session", session), t),
    ).fetchone()
    if not r:
        raise Problem(401, "请先登录，或重新验证身份。")
    return r


def account(db, subject, name, t):
    db.execute(
        "INSERT OR IGNORE INTO users(subject,nickname,created) VALUES(?,?,?)", (subject, name, t)
    )
    return db.execute("SELECT id FROM users WHERE subject=?", (subject,)).fetchone()[0]


def leave(db, uid):
    u = user(db, uid)
    db.execute("DELETE FROM meter_grants WHERE user=?", (uid,))
    db.execute("DELETE FROM meter_flows WHERE user=?", (uid,))
    db.execute("DELETE FROM requests WHERE user=?", (uid,))
    db.execute("DELETE FROM lookup_flows WHERE user=?", (uid,))
    db.execute("DELETE FROM plans WHERE user=?", (uid,))
    db.execute("DELETE FROM notices WHERE user=?", (uid,))
    db.execute("DELETE FROM codes WHERE user=?", (uid,))
    db.execute(
        "UPDATE users SET room=NULL,joined=NULL,expires=NULL,low=0,subscribed=0 WHERE id=?", (uid,)
    )
    if u["room"]:
        db.execute(
            "DELETE FROM rooms WHERE id=? AND scope NOT LIKE 'public:%' AND NOT EXISTS (SELECT 1 FROM users WHERE room=?)",
            (u["room"], u["room"]),
        )


def bind(db, c, uid, campus, building, number, t, scope=""):
    if user(db, uid)["room"]:
        leave(db, uid)
    db.execute(
        "INSERT OR IGNORE INTO rooms(campus,building,number,scope) VALUES(?,?,?,?)",
        (campus, building, number, scope),
    )
    rid = db.execute(
        "SELECT id FROM rooms WHERE campus=? AND building=? AND number=? AND scope=?",
        (campus, building, number, scope),
    ).fetchone()[0]
    db.execute(
        "UPDATE users SET room=?,joined=?,expires=?,low=0,subscribed=1 WHERE id=?",
        (rid, t, t + c.membership_days * DAY, uid),
    )
    db.execute("DELETE FROM requests WHERE user=?", (uid,))
    return rid


def mailbox(c, email):
    address = str(email).strip().lower()
    if (
        c.mode != "local"
        or address.rsplit("@", 1)[-1] not in c.login_domains
        or not address.isascii()
    ):
        raise Problem(422, "此邮箱暂不支持，请选择 " + "、".join(c.login_domains) + "。")
    return address, digest(c, "login-email", address)


def link_mailbox(db, c, uid, email):
    address, subject = mailbox(c, email)
    user(db, uid)
    if db.execute(
        "SELECT 1 FROM email_accounts WHERE user=? OR subject=?", (uid, subject)
    ).fetchone():
        raise Problem(409, "账号或邮箱已有绑定，不会自动合并。")
    db.execute(
        "INSERT INTO email_accounts(user,subject,address) VALUES(?,?,?)", (uid, subject, address)
    )
    db.execute("UPDATE users SET email=COALESCE(email, ?) WHERE id=?", (address, uid))
    db.execute("DELETE FROM login_pins WHERE subject=?", (subject,))
    db.execute("DELETE FROM sessions WHERE user=?", (uid,))


def email_user(db, c, email, t):
    address, subject = mailbox(c, email)
    found = db.execute(
        "UPDATE email_accounts SET address=? WHERE subject=? RETURNING user", (address, subject)
    ).fetchone()
    if found:
        return found[0]
    uid = account(db, subject, "同学", t)
    link_mailbox(db, c, uid, address)
    return uid


def request_bind(db, uid, campus, building, number, t):
    u = user(db, uid)
    if u["room"] and u["expires"] > t:
        raise Problem(409, "更换房间前请先解除当前绑定。")
    if u["room"]:
        leave(db, uid)
    receipt = secrets.token_hex(6).upper()
    db.execute(
        "INSERT OR REPLACE INTO requests VALUES(?,?,?,?,?,?)",
        (uid, receipt, campus, building, number, t),
    )
    return receipt


def approve(db, c, receipt, t):
    r = db.execute(
        "SELECT * FROM requests WHERE receipt=? AND created>?", (receipt.upper(), t - 7 * DAY)
    ).fetchone()
    if not r or c.mode not in ("campus", "local"):
        raise Problem(404, "没有有效的待核验申请。")
    bind(db, c, r["user"], r["campus"], r["building"], r["number"], t)
    return r["user"]


def expire(db, c, t):
    for r in db.execute(
        "SELECT id FROM users WHERE room IS NOT NULL AND expires<=?", (t,)
    ).fetchall():
        leave(db, r["id"])
    for table in (
        "sessions",
        "codes",
        "flows",
        "meter_flows",
        "login_pins",
        "room_displays",
        "guest_queries",
        "lookup_flows",
    ):
        db.execute(f"DELETE FROM {table} WHERE expires<=?", (t,))
    db.execute("DELETE FROM requests WHERE created<=?", (t - 7 * DAY,))
    db.execute("DELETE FROM source_pauses WHERE until<=?", (t,))
    db.execute(
        """DELETE FROM rooms WHERE scope LIKE 'public:%' AND next_due<? AND
                NOT EXISTS (SELECT 1 FROM users WHERE room=rooms.id)""",
        (t - DAY,),
    )
    db.execute("DELETE FROM limits WHERE start<?", (t - 2 * DAY,))
    db.execute("DELETE FROM readings WHERE received<?", (t - 90 * DAY,))
    db.execute("DELETE FROM notices WHERE created<?", (t - 90 * DAY,))
    if c.mode == "demo":
        db.execute("""DELETE FROM rooms WHERE NOT EXISTS(
            SELECT 1 FROM users u JOIN sessions s ON u.id=s.user WHERE u.room=rooms.id)""")
        db.execute("DELETE FROM users WHERE room IS NULL")


def code(db, c, uid, kind, value, until, extra=""):
    db.execute(
        "INSERT OR REPLACE INTO codes(kind,user,hash,extra,expires) VALUES(?,?,?,?,?)",
        (kind, uid, digest(c, kind, value), extra, until),
    )


def demo(db: sqlite3.Connection, c: Settings, t: int) -> int:
    """One private synthetic room per preview. No school traffic or mail."""
    if c.mode != "demo":
        raise Problem(403, "仅演示模式可用。")
    scope = token()
    uid = account(db, token(), "小邮", t)
    # A day includes four observations; generate backwards from a known current reading.
    start = t - 31 * DAY
    rid = bind(db, c, uid, "西土城", "学五楼", "512", start, scope)
    for name, limit in [("小林", 5), ("小周", 15)]:
        other = account(db, token(), name, t)
        bind(db, c, other, "西土城", "学五楼", "512", start, scope)
        db.execute("UPDATE users SET threshold=? WHERE id=?", (limit, other))
    db.execute("UPDATE users SET expires=? WHERE room=?", (t + c.membership_days * DAY, rid))
    remaining = 36.48
    latest = t - 300
    daily = [4.02, 3.62, 5.25, 3.88, 4.44, 4.68, 2.96, 3.37, 4.19, 5.65, 4.03, 3.87, 4.25, 5.03]
    for i in range(121):
        at = latest - i * 21600
        db.execute(
            "INSERT INTO readings(room,observed,received,remaining,source,timed) VALUES(?,?,?,?,?,1)",
            (rid, at, at, round(remaining, 2), "demo"),
        )
        remaining += daily[(i // 4) % len(daily)] * [0.32, 0.20, 0.10, 0.38][i % 4]
        if i in (13, 42, 71, 95):
            remaining -= [30, 30, 30, 25][(13, 42, 71, 95).index(i)]
    db.execute(
        "UPDATE rooms SET last_success=?,last_attempt=?,next_due=?,state='ok' WHERE id=?",
        (latest, latest, latest + c.interval, rid),
    )
    db.execute(
        """INSERT INTO notices(user,kind,title,body,created,seen)
      VALUES(?,?,?,?,?,1)""",
        (uid, "info", "已开启电量提醒", "当电量降至 10 度及以下时，会在这里通知你。", t - 3 * DAY),
    )
    return uid
