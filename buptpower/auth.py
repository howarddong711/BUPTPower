"""CAS service tickets are validated server-side for this exact callback only."""

from __future__ import annotations

from urllib.parse import urlencode
from xml.etree.ElementTree import ParseError

import httpx
from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException

from .db import Problem, digest, token

NS = "{http://www.yale.edu/tp/cas}"


def service(c, state):
    return f"{c.origin}/api/auth/callback?{urlencode({'state': state})}"


def begin(db, c, t, binding=""):
    state = token()
    proof = token()
    db.execute(
        "INSERT INTO flows VALUES(?,?)",
        (digest(c, "flow", binding + "|" + proof + "." + state), t + 300),
    )
    return c.cas + "/login?" + urlencode({"service": service(c, state)}), proof


def consume(db, c, t, state, proof, binding=""):
    row = db.execute(
        "DELETE FROM flows WHERE hash=? AND expires>? RETURNING hash",
        (digest(c, "flow", binding + "|" + proof + "." + state), t),
    ).fetchone()
    return bool(row)


def validate(c, state, ticket):
    if not ticket or len(ticket) > 2048 or not ticket.startswith("ST-"):
        raise Problem(401, "学校未返回有效票据。")
    try:
        with (
            httpx.Client(follow_redirects=False, timeout=10, trust_env=False) as client,
            client.stream(
                "GET",
                c.cas + "/serviceValidate",
                params={"service": service(c, state), "ticket": ticket},
            ) as response,
        ):
            if response.status_code != 200:
                raise Problem(502, "统一认证验证服务暂不可用。")
            data = bytearray()
            for chunk in response.iter_bytes():
                if len(data) + len(chunk) > 65536:
                    raise Problem(502, "认证响应超过大小限制。")
                data.extend(chunk)
        root = ElementTree.fromstring(bytes(data), forbid_dtd=True)
    except (httpx.HTTPError, ParseError, DefusedXmlException) as e:
        raise Problem(502, "无法验证学校登录结果，请稍后再试。") from e
    ids = root.findall(f"{NS}authenticationSuccess/{NS}user")
    if (
        root.tag != NS + "serviceResponse"
        or len(ids) != 1
        or root.find(NS + "authenticationFailure") is not None
    ):
        raise Problem(401, "统一认证没有确认你的身份。")
    subject = (ids[0].text or "").strip()
    if not 1 <= len(subject) <= 128:
        raise Problem(401, "登录身份无效。")
    return digest(c, "cas", subject)
