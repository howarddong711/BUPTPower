"""Loopback-only E2E fixture, excluded from the deployment image."""


def main():
    import os
    import re
    from dataclasses import replace
    from pathlib import Path

    import uvicorn

    from buptpower import accounts, delivery
    from buptpower.app import create
    from buptpower.config import config
    from buptpower.db import connect, now

    assert Path(os.environ["BP_DATA"]).as_posix().startswith(".cache/e2e-")
    c = replace(config(), smtp_host="smtp.invalid", sender="test@example.org")
    assert c.mode == "local" and c.origin == "http://127.0.0.1:18766"

    def capture(cfg, address, title, body):
        assert address in {"a@bupt.edu.cn", "b@bupt.edu.cn", "new@bupt.edu.cn"}
        (cfg.db.parent / "test-mail").write_text(re.search(r"\b[0-9]{6}\b", body).group())

    delivery.send = capture
    app = create(c, worker=False)
    with connect(c, True) as db:
        for email in ("a@bupt.edu.cn", "b@bupt.edu.cn"):
            uid = accounts.email_user(db, c, email, now())
            accounts.bind(db, c, uid, "西土城", "学五楼", "306", now() - 60)
    uvicorn.run(app, host="127.0.0.1", port=18766, access_log=False)


if __name__ == "__main__":
    main()
