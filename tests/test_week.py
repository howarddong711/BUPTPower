"""A deterministic, offline week. Only the local scheduler is exercised."""

from buptpower import accounts, monitor
from buptpower.config import Settings
from buptpower.db import connect, init, now


def test_week_with_restarts_and_roommates(tmp_path):
    start = now() - 7 * 86400
    c = Settings(tmp_path / "week.db", b"w" * 32, mode="local")
    init(c)
    with connect(c, True) as db:
        ids = []
        for i in range(6):
            uid, _ = accounts.invite(db, c, "住户" + str(i), "西土城", "学五楼", "311", start)
            ids.append(uid)
            db.execute("UPDATE users SET threshold=? WHERE id=?", (5 + i * 2, uid))
        for i in range(2):
            accounts.code(db, c, ids[i], "pair", str(i), start + 600)
        devices = [monitor.pair(db, c, str(i), start)["device"] for i in range(2)]
    claims = 0
    for h in range(7 * 24):
        t = start + h * 3600
        if h % 24 == 0:
            init(c)
        with connect(c, True) as db:
            accounts.expire(db, c, t)
            monitor.maintain(db, c, t)
            # The first device goes offline halfway through the week.
            seen = devices if h < 84 else devices[1:]
            for secret in seen:
                device = monitor.device(db, c, secret, t)
                job = monitor.claim(db, c, device, t)
                if job["status"] != "collect":
                    continue
                claims += 1
                balance = 25 - h / 4 if h < 90 else 45 - (h - 90) / 4
                monitor.report(db, c, device, job["lease"], "ok", balance, t, t)
                assert monitor.claim(db, c, device, t)["status"] != "collect"
    assert claims == 56
    with connect(c) as db:
        assert db.execute("SELECT COUNT(*) FROM readings").fetchone()[0] == 56
        for uid in ids:
            kinds = [
                r[0]
                for r in db.execute("SELECT kind FROM notices WHERE user=? ORDER BY id", (uid,))
            ]
            assert kinds == ["low", "recovered"]
