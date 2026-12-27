"""Loopback-only E2E fixture, excluded from the deployment image."""


def main():
    import os
    import re
    from dataclasses import replace
    from pathlib import Path

    import uvicorn

    from buptpower import delivery, meter
    from buptpower.app import create
    from buptpower.config import config
    from buptpower.db import now

    assert Path(os.environ["BP_DATA"]).as_posix().startswith(".cache/e2e-")
    c = replace(
        config(),
        smtp_host="smtp.invalid",
        sender="test@example.org",
        public_meter="https://open.invalid/read",
        public_campuses=("西土城",),
    )
    assert c.mode == "local" and c.origin == "http://127.0.0.1:18766"

    def capture(cfg, address, title, body, *, html=None):
        assert address.rsplit("@", 1)[1] in cfg.login_domains
        assert html and "BUPTPower" in html
        (cfg.db.parent / "test-mail").write_text(re.search(r"\b[0-9]{6}\b", body).group())

    def provider(url, **kwargs):
        assert url == c.public_meter
        params = kwargs["params"]
        if params["number"] == "307":
            return dict(params, remaining=8.16, observed=now() - 86400)
        return dict(
            params, remaining=0 if params["number"] == "308" else 7.16, observed=now() - 180
        )

    delivery.send = capture
    meter.request = provider
    app = create(c, worker=False)
    uvicorn.run(app, host="127.0.0.1", port=18766, access_log=False)


if __name__ == "__main__":
    main()
