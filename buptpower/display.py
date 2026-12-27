"""One read-only room feed per deployment. Only explicitly approved browsers can view it."""

import json
import secrets
from pathlib import Path

from fastapi import Request, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .db import Problem, connect, digest, now, rate, token
from .models import Level, Name

FEED = Path("/run/buptpower-reading/reading.json")
LIFE = 7 * 86400


class Report(BaseModel):
    model_config = ConfigDict(extra="forbid")
    room: tuple[Name, Name, Name, Name]
    state: str = Field(max_length=60)
    heartbeat: int
    next_check: int | None
    received: int | None
    latest: tuple[int, Level] | None
    samples: int = Field(ge=0)
    ends: int | None


def read():
    try:
        with FEED.open("rb") as f:
            raw = f.read(4097)
        if len(raw) > 4096:
            return None
        return Report.model_validate_json(raw)
    except (OSError, ValidationError):
        return None


def scope(c, report):
    return digest(c, "screen-room", json.dumps(report.room))


def approve(db, c, ref, t):
    report = read()
    if c.mode != "local" or report is None:
        raise Problem(409, "暂无可绑定的监控数据源。")
    row = db.execute(
        """UPDATE room_displays SET scope=?, expires=? WHERE ref=?
        AND scope IS NULL AND expires>? RETURNING ref""",
        (scope(c, report), t + LIFE, ref.strip().upper(), t),
    ).fetchone()
    if not row:
        raise Problem(404, "申请已失效或已处理。")


def present(r, t):
    active = r.state in {"login_window", "selecting", "checking", "monitoring"}
    if active and not t - 120 <= r.heartbeat <= t + 30:
        phase = "offline"
    elif active or r.state in {
        "limited",
        "finished",
        "snapshot",
        "reauth",
        "login_timeout",
        "room_unverified",
        "stale",
        "no_new_result",
    }:
        phase = r.state
    else:
        phase = "paused"
    if r.ends is not None and t >= r.ends and (active or phase == "snapshot"):
        phase = "finished"
    latest = (
        r.latest
        if r.latest and 0 < r.latest[0] <= t + 300 and r.received and r.received <= t + 30
        else None
    )
    return {
        "state": phase,
        "campus": r.room[0],
        "building": r.room[1],
        "room": r.room[3],
        "remaining": latest[1] if latest else None,
        "observed": latest[0] if latest else None,
        "received": r.received if latest else None,
        "samples": r.samples if latest else 0,
        "stale": bool(latest and t - latest[0] > 28800),
        "next_check": r.next_check if phase == "monitoring" and r.next_check != r.ends else None,
    }


def cookie_name(c):
    return ("__Host-" if c.secure else "") + "power-view"


def receipt_cookie(c):
    return cookie_name(c) + "-receipt"


def grant_for(db, c, req, t):
    raw = req.cookies.get(cookie_name(c))
    if raw:
        return db.execute(
            "SELECT * FROM room_displays WHERE hash=? AND expires>?",
            (digest(c, "display", raw), t),
        ).fetchone()


def approved(db, c, req, t):
    grant = grant_for(db, c, req, t)
    if grant and grant["scope"]:
        report = read()
        if report and scope(c, report) == grant["scope"]:
            return report


def routes(app, c, remote):
    cookie = cookie_name(c)

    def key(req):
        return digest(c, "display", req.cookies.get(cookie, ""))

    @app.get("/api/display")
    def view(req: Request):
        # Status only. All readings, including this private feed, go through /api/query.
        t = now()
        with connect(c) as db:
            grant = grant_for(db, c, req, t)
            if not grant:
                return {"state": "guest"}
            if not grant["scope"]:
                return {"state": "pending", "ref": grant["ref"], "expires": grant["expires"]}
            report = approved(db, c, req, t)
            if not report:
                return {"state": "unavailable"}
            from .sources import device_result

            result = device_result(c, report, t)
            view = {"state": present(report, t)["state"], "expires": grant["expires"]}
            if result["state"] == "ok":
                view["ready"] = True
            elif result["state"] in ("stale", "finished", "unavailable"):
                view["state"] = result["state"]
            return view

    @app.post("/api/display/request")
    def request(req: Request, res: Response):
        rate(c, "screen:" + remote(req), 6, 900)
        if not FEED.parent.is_dir():
            raise Problem(409, "当前站点还没有接入自动查电服务。")
        secret = token()
        ref = secrets.token_hex(6).upper()
        t = now()
        with connect(c, True) as db:
            db.execute("DELETE FROM room_displays WHERE expires<=?", (t,))
            if db.execute("SELECT 1 FROM room_displays WHERE hash=?", (key(req),)).fetchone():
                raise Problem(409, "当前浏览器已有申请，请刷新页面。")
            db.execute(
                "INSERT INTO room_displays(hash,ref,expires) VALUES(?,?,?)",
                (digest(c, "display", secret), ref, t + 1800),
            )
        res.set_cookie(
            cookie, secret, max_age=LIFE + 1800, secure=c.secure, httponly=True, samesite="strict"
        )
        return {"state": "pending", "ref": ref, "expires": t + 1800}

    @app.post("/api/display/forget")
    def forget(req: Request, res: Response):
        with connect(c, True) as db:
            db.execute("DELETE FROM room_displays WHERE hash=?", (key(req),))
        res.delete_cookie(cookie, secure=c.secure, httponly=True, samesite="strict")
        res.delete_cookie(receipt_cookie(c), secure=c.secure, httponly=True, samesite="strict")
        return {"state": "guest"}
