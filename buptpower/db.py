from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from .config import Settings


class Problem(Exception):
    def __init__(self, status: int, message: str, *, retry_after: int | None = None):
        self.retry_after = retry_after
        self.status = status
        self.message = message
        super().__init__(message)


def now() -> int:
    return int(time.time())


def token() -> str:
    return secrets.token_urlsafe(32)


def digest(c: Settings, kind: str, value: str) -> str:
    return hmac.new(c.key, (kind + ":" + value).encode(), hashlib.sha256).hexdigest()


@contextmanager
def connect(c: Settings, write=False):
    # Each request owns its connection. FastAPI can resume a sync dependency on another worker.
    db = sqlite3.connect(c.db, timeout=8, isolation_level=None, check_same_thread=False)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    try:
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def init(c: Settings):
    c.validate()
    with connect(c) as db:
        db.executescript(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))
        db.execute("BEGIN IMMEDIATE")
        stamp = digest(c, "database", c.mode)
        db.execute("INSERT OR IGNORE INTO meta VALUES('instance',?)", (stamp,))
        if db.execute("SELECT value FROM meta WHERE key='instance'").fetchone()[0] != stamp:
            raise RuntimeError("数据目录与模式或密钥不匹配，请恢复原来的 server.key 或 BP_SECRET")
        if "address" not in {
            row["name"] for row in db.execute("PRAGMA table_info(email_accounts)")
        }:
            # Do not infer login identity from an old notification address.
            # A successful verification will fill this field for existing users.
            db.execute("ALTER TABLE email_accounts ADD COLUMN address TEXT")


def rate(c: Settings, key: str, maximum: int, window: int):
    # A rejected request must not roll back the separate attempt counter.
    t = now()
    with connect(c, True) as db:
        row = db.execute(
            """INSERT INTO limits VALUES(?,?,1)
          ON CONFLICT(key) DO UPDATE SET
            count=CASE WHEN start<=? THEN 1 ELSE count+1 END,
            start=CASE WHEN start<=? THEN excluded.start ELSE start END
          RETURNING count,start""",
            (digest(c, "limit", key), t, t - window, t - window),
        ).fetchone()
    if row[0] > maximum:
        wait = max(1, row["start"] + window - t)
        raise Problem(429, f"操作太频繁，请在 {wait} 秒后重试。", retry_after=wait)
