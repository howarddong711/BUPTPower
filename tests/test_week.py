"""A deterministic, offline week. Only the local scheduler is exercised."""

from buptpower import accounts, meter, monitor
from buptpower.config import Settings
from buptpower.db import connect, init, now


def test_week_with_restarts_and_roommates(tmp_path):
    start = now() - 7 * 86400
    c = Settings(
        tmp_path / "week.db",
        b"w" * 32,
        mode="local",
        origin="https://site.test",
        meter_authorize="https://source.test/auth",
        meter_token="https://source.test/token",
        meter_url="https://source.test/reading",
        meter_client="site",
    )
    init(c)
    with connect(c, True) as db:
        ids = []
        for i in range(6):
            uid = accounts.account(db, str(i), "住户" + str(i), start)
            accounts.bind(db, c, uid, "西土城", "学五楼", "311", start)
            ids.append(uid)
            db.execute("UPDATE users SET threshold=? WHERE id=?", (5 + i * 2, uid))
        for uid in ids[:2]:
            meter.grant(
                db, c, uid, accounts.user(db, uid)["room"], b'["fake",null]', start + 800000
            )
    claims = 0
    for h in range(7 * 24):
        t = start + h * 3600
        if h % 24 == 0:
            init(c)
        with connect(c, True) as db:
            accounts.expire(db, c, t)
            monitor.maintain(db, c, t)
            if h == 84:
                db.execute("DELETE FROM meter_grants WHERE user=?", (ids[0],))
            job = meter.claim(db, c, t)
            if job:
                assert job["user"] == ids[int(h >= 84)]
                assert meter.claim(db, c, t) is None
                claims += 1
                balance = 25 - h / 4 if h < 90 else 45 - (h - 90) / 4
                reading = meter.Reading(
                    campus="西土城", building="学五楼", number="311", remaining=balance, observed=t
                )
                meter.complete(db, c, job, t, reading)
                assert meter.claim(db, c, t) is None
    assert claims == 56
    with connect(c) as db:
        assert db.execute("SELECT COUNT(*) FROM readings").fetchone()[0] == 56
        for uid in ids:
            kinds = [
                r[0]
                for r in db.execute("SELECT kind FROM notices WHERE user=? ORDER BY id", (uid,))
            ]
            assert kinds == ["low", "recovered"]
