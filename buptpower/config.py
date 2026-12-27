from __future__ import annotations

import os
import re
import secrets
from dataclasses import dataclass
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_LOGIN_DOMAINS = ("qq.com", "163.com", "gmail.com", "bupt.edu.cn", "bupt.cn")
_DOMAIN = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")


def login_domains(value: str) -> tuple[str, ...]:
    """Keep the operator's order for the domain suggestions on the login form."""
    return tuple(dict.fromkeys(item.strip().lower() for item in value.split(",") if item.strip()))


def _origin(url: str, *, secure: bool = True, allow_path: bool = False) -> str:
    url = url.rstrip("/")
    p = urlsplit(url)
    if (
        p.scheme not in (("https",) if secure else ("https", "http"))
        or not p.hostname
        or p.username
        or p.password
        or p.query
        or p.fragment
        or (p.path and not allow_path)
        or any(c.isspace() for c in url)
    ):
        raise ValueError("无效的站点地址，请检查协议和域名")
    return url


@dataclass(frozen=True)
class Settings:
    db: Path
    key: bytes
    mode: str = "demo"
    origin: str = "http://127.0.0.1:8765"
    interval: int = 10800
    stale_after: int = 28800
    cas: str = ""
    school_login: str = "off"
    login_domains: tuple[str, ...] = DEFAULT_LOGIN_DOMAINS
    smtp_host: str = ""
    smtp_port: int = 465
    smtp_user: str = ""
    smtp_password: str = ""
    sender: str = ""
    smtp_tls: str = "ssl"
    membership_days: int = 180
    meter_authorize: str = ""
    meter_token: str = ""
    meter_url: str = ""
    meter_client: str = ""
    public_meter: str = ""
    public_campuses: tuple[str, ...] = ("西土城", "沙河")
    trusted_proxy: str = ""
    static: Path = ROOT / "web" / "dist"

    @property
    def secure(self) -> bool:
        return self.origin.startswith("https://")

    @property
    def mail(self) -> bool:
        return self.mode != "demo" and bool(self.smtp_host and self.sender)

    @property
    def meter_enabled(self):
        return self.mode != "demo" and bool(self.meter_url)

    def validate(self):
        endpoints = (self.meter_authorize, self.meter_token, self.meter_url)
        if any(endpoints) or self.meter_client:
            if not all(endpoints) or not self.meter_client or not self.secure:
                raise ValueError("自动查电需要完整的授权配置和 HTTPS 站点")
            for endpoint in endpoints:
                _origin(endpoint, allow_path=True)

        if self.public_meter:
            _origin(self.public_meter, allow_path=True)
            if (
                self.mode != "local"
                or not self.public_campuses
                or not set(self.public_campuses) <= {"西土城", "沙河"}
            ):
                raise ValueError("请核对免认证电量源的运行模式与校区范围")
        if self.trusted_proxy:
            ip_address(self.trusted_proxy)
        if self.mode not in {"demo", "local", "campus"}:
            raise ValueError("BP_MODE 应为 demo / local / campus")
        _origin(self.origin, secure=self.mode == "campus")
        if self.school_login not in {"off", "pending", "enabled"}:
            raise ValueError("BP_SCHOOL_LOGIN 应为 off / pending / enabled")
        if self.school_login != "off" and self.mode != "local":
            raise ValueError("BP_SCHOOL_LOGIN 仅适用于 local 网站")
        if self.mode == "campus" or self.school_login == "enabled":
            if not self.secure:
                raise ValueError("学校统一认证需要 HTTPS 站点")
            _origin(self.cas, allow_path=True)
        if not self.secure and urlsplit(self.origin).hostname not in {
            "127.0.0.1",
            "localhost",
            "::1",
        }:
            raise ValueError("非本机访问必须配置 HTTPS")
        if len(self.key) < 32:
            raise ValueError("BP_SECRET 至少需要 32 字节")
        if not 1800 <= self.interval <= 86400 or self.stale_after < self.interval:
            raise ValueError("采集间隔需为 30 至 1440 分钟，过期时间不能小于间隔")
        if self.smtp_tls not in {"ssl", "starttls"} or not 1 <= self.membership_days <= 365:
            raise ValueError("不支持的邮件传输方式或成员有效期")
        if not self.login_domains or any(
            len(d) > 253 or not _DOMAIN.fullmatch(d) for d in self.login_domains
        ):
            raise ValueError("请配置允许登录的邮箱域名，多个域名用逗号分隔")
        if bool(self.smtp_host) != bool(self.sender) or any(c in self.sender for c in "\r\n"):
            raise ValueError("SMTP 主机和发件人必须一起配置")
        return self


def config() -> Settings:
    load_dotenv(ROOT / ".env")
    get = os.environ.get
    mode = get("BP_MODE", "demo")
    if mode not in {"demo", "local", "campus"}:
        raise ValueError("未知的运行模式")
    path = Path(get("BP_DATA", str(ROOT / "var"))) / mode
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    secret = get("BP_SECRET", "")
    if not secret:
        keyfile = path / "server.key"
        if not keyfile.exists():
            with os.fdopen(os.open(keyfile, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
                f.write(secrets.token_hex(32))
        secret = keyfile.read_text().strip()
    return Settings(
        db=path / "power.sqlite3",
        key=secret.encode(),
        mode=mode,
        origin=get("BP_ORIGIN", "http://127.0.0.1:8765").rstrip("/"),
        interval=int(get("BP_INTERVAL_MINUTES", "180")) * 60,
        stale_after=int(get("BP_STALE_MINUTES", "480")) * 60,
        membership_days=int(get("BP_MEMBERSHIP_DAYS", "180")),
        meter_authorize=get("BP_METER_AUTHORIZE", ""),
        meter_token=get("BP_METER_TOKEN_URL", ""),
        meter_url=get("BP_METER_URL", ""),
        meter_client=get("BP_METER_CLIENT_ID", ""),
        public_meter=get("BP_PUBLIC_METER_URL", "").strip(),
        public_campuses=tuple(
            x.strip() for x in get("BP_PUBLIC_CAMPUSES", "西土城,沙河").split(",") if x.strip()
        ),
        trusted_proxy=get("BP_TRUSTED_PROXY", "").strip(),
        cas=get("BP_CAS_BASE", "").rstrip("/"),
        school_login=get("BP_SCHOOL_LOGIN", "off").strip().lower(),
        login_domains=login_domains(get("BP_LOGIN_DOMAINS", ",".join(DEFAULT_LOGIN_DOMAINS))),
        smtp_host=get("BP_SMTP_HOST", ""),
        smtp_port=int(get("BP_SMTP_PORT", "465")),
        smtp_user=get("BP_SMTP_USER", ""),
        smtp_password=get("BP_SMTP_PASSWORD", ""),
        smtp_tls=get("BP_SMTP_TLS", "ssl"),
        sender=get("BP_SMTP_FROM", ""),
    ).validate()
