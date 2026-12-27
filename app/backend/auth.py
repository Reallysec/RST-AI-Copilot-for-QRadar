# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Shared-secret + admin-token auth middleware.

Two layers:

1. **SharedSecretMiddleware** — gates every `/api/*` request behind
   `X-RST-Gateway-Token: <secret>` when `RST_GATEWAY_SHARED_SECRET` is set.
   Health probes (`/healthz`, `/readyz`), license read endpoints
   (`/api/license/status`, `/api/license/activate`) and
   the SPA itself bypass — they need to work before the gateway is fully
   configured. **`/api/license/server-guid` is NOT in the bypass** anymore
   (Round 9-A) since the GUID is a binding key and leaking it weakens the
   license server's identity-binding lookup.

2. **`require_admin(request)`** — helper for routes that mutate
   security-sensitive config (`/api/settings`, `/api/llm/providers/save`).
   Requires `X-RST-Admin-Token` matching `RST_ADMIN_TOKEN`. If
   `RST_ADMIN_TOKEN` is unset, the gateway only accepts these calls from
   `127.0.0.1` / `::1` (so dev still works on the same host). Reject
   otherwise.

The split lets us keep "plugin-to-gateway" calls (shared secret) separate
from "operator changes config" (admin token) — two different threat
models, two different keys.

Standalone UI at the gateway origin won't work when the secret is enforced
(the JS client has no way to know the secret). In production deployments the
static UI should be disabled or fronted by a reverse proxy that injects the
header.
"""

import hmac
import logging
import os
from typing import Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse
from . import feature_unlock
from .api_errors import ApiError, error_payload
from .user_state import PERSONAL_KINDS

from .session_auth import (
    login_enabled,
    session_identity,
    session_valid,
    using_default_password,
)

logger = logging.getLogger("rst.auth")

SHARED_SECRET_HEADER = "X-RST-Gateway-Token"
ADMIN_TOKEN_HEADER = "X-RST-Admin-Token"

# Public read-only license endpoints — bypass shared-secret since the UI
# needs them before the operator configures anything.
# NOTE: license/activate + license/reload are NOT here anymore — when a shared
# secret is configured they must carry it (they mutate licensing state, so a
# direct/unauthenticated caller must not reach them).
_BYPASS_PATHS = {
    "/healthz",
    "/readyz",
    "/api/license/status",
    "/api/me",
}
# NOTE: /api/license/server-guid intentionally NOT in bypass — GUID is a
# binding key. The activation page hits it from same origin and will need
# the shared secret in production.

# Reachable without a session when password login is on. Deliberately short:
# the login form itself, the probe the SPA uses to decide whether to show it,
# and the health probes an orchestrator calls before anyone has logged in.
# License endpoints are NOT here — activating a license is an operator action,
# and the operator has the password.
_LOGIN_EXEMPT_PATHS = {
    "/healthz",
    "/readyz",
    "/api/me",
    "/api/auth/login",
    "/api/auth/logout",
}

_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})

# 每人自己的界面状态（查询历史、偏好、保存的查询、分诊标记）走
# PUT/DELETE /api/state/...。按方法判会把它们一并拦掉，于是只读账号连自己的主题和
# 语言都存不下来 —— 而这既不是共享状态，也没有别人看得见：和白名单里那几条
# 「落一条 owner 隔离的记录」是同一性质。
#
# 只豁免 user_state.PERSONAL_KINDS 那几种。/api/state/ 整个前缀曾经一起豁免，
# 结果只读账号能 PUT /api/state/alert_status/…，把一条告警替全班标成「已处置」
# —— 那是 SHARED_KINDS（_team 桶），是团队事实，不是个人偏好。
# 别的写接口照旧按方法拦，新加的路由默认仍然是拦住的。
_WRITE_EXEMPT_PREFIXES = tuple(sorted(f"/api/state/{k}/" for k in PERSONAL_KINDS))

# The POSTs a read-only account must still be able to make: get in, get out and
# change its own password. Everything else that changes state is somebody else's job.
_WRITE_EXEMPT_PATHS = {
    "/api/auth/login",
    "/api/auth/logout",
    "/api/auth/password",
}

# POSTs that are read operations wearing a POST because the query goes in the
# body: ask a question, run the search, look something up. Without them
# "read-only" degrades to "can do nothing at all" — the whole query surface
# and both explain dialogs are POSTs. Everything they persist is
# the caller's own trace (conversation turns, analysis records — all
# owner-scoped) or the audit log, which every read writes anyway.
_READ_ONLY_POST_PATHS = {
    "/api/generate",
    "/api/generate/stream",
    "/api/execute",
    "/api/console-link",
    "/api/explain-log",
    "/api/explain-result",
    # 「再想几个角度」只出问句，不碰数据。
    "/api/suggest-angles",
    "/api/platform/interpret",
    # 调查 / 分诊那一类是同样的读语义：只读告警、跑一轮分析、落一条 owner 隔离的
    # 记录。少了它们，viewer 在告警页点「调查」直接 403 —— 而这正是只读账号最该
    # 能做的事（看懂发生了什么），不是改动。
    "/api/investigate-alert",
    "/api/investigate-alert/stream",
    "/api/triage/batch",
    "/api/detection-rule/generate",
    "/api/report/incident",
}


def _shared_secret() -> str:
    return os.environ.get("RST_GATEWAY_SHARED_SECRET", "").strip()


def _admin_token() -> str:
    return os.environ.get("RST_ADMIN_TOKEN", "").strip()


def _has_admin_token(request: Request) -> bool:
    """True when the caller presents the configured ops token.

    This is the machine door. Ops curl, CI and scheduled jobs authenticate with
    RST_ADMIN_TOKEN and have no way to hold a browser session, so the login gate
    lets them past on this alone. Note it is NOT the same as passing the shared
    secret: Caddy injects that into browser traffic too, so honouring it would
    hand every browser a way around the login page.
    """
    token = _admin_token()
    if not token:
        return False
    return secret_equals(request.headers.get(ADMIN_TOKEN_HEADER, ""), token)


class SharedSecretMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: Callable):
        path = request.url.path

        # Static files / non-API paths pass through.
        if not path.startswith("/api/"):
            return await call_next(request)

        # Shared-secret gate — only when a secret is configured, and only for
        # paths not in the read-only bypass set.
        secret = _shared_secret()
        if secret and path not in _BYPASS_PATHS:
            provided = request.headers.get(SHARED_SECRET_HEADER, "")
            # Constant-time compare — avoids leaking the secret via response timing.
            if not secret_equals(provided, secret):
                return JSONResponse(
                    status_code=401,
                    content={
                        "detail": (
                            "Missing or invalid shared secret. "
                            "Set the X-RST-Gateway-Token header to the value of "
                            "RST_GATEWAY_SHARED_SECRET on the gateway."
                        ),
                    },
                )

        # SSO enforcement — when RST_SSO_ENFORCE is on, every gated /api/* call
        # must carry a verified identity from the forward-auth proxy. This is
        # checked independently of the shared secret so it is NOT short-circuited
        # by the no-secret path: an anonymous request must still be rejected.
        # Health + license endpoints stay reachable so the gateway can boot and
        # a lapsed license can be re-activated before any identity exists.
        sso = _sso()
        if sso is not None and sso.blocks(request, path):
            return JSONResponse(
                status_code=401,
                content=error_payload("sso_identity_required"),
            )

        # Password login — when RST_ADMIN_PASSWORD_HASH is configured, a gated
        # /api/* call must carry a valid session cookie. Checked independently
        # of the shared secret for the same reason SSO enforcement is: the
        # shared secret authenticates the proxy chain, this authenticates the
        # human, and passing one must not stand in for the other.
        if (
            login_enabled()
            and path not in _LOGIN_EXEMPT_PATHS
            and not session_valid(request)
            and not _has_admin_token(request)
        ):
            return JSONResponse(
                status_code=401,
                content=error_payload("login_required"),
            )

        # Read-only role gate. Deliberately by HTTP method rather than by
        # decorating each mutating route: there are 49 of them, hanging a guard
        # on every one is a checklist that only has to be missed once, and the
        # next route somebody adds would default to unguarded. By method the
        # default is safe and new routes inherit it.
        if (
            request.method.upper() not in _SAFE_METHODS
            and path not in _WRITE_EXEMPT_PATHS
            and not path.startswith(_WRITE_EXEMPT_PREFIXES)
            and path not in _READ_ONLY_POST_PATHS
            and effective_role(request) == "viewer"
        ):
            return JSONResponse(
                status_code=403,
                content=error_payload("read_only"),
            )
        return await call_next(request)


def is_admin(request: Request) -> bool:
    """Return True if this request is entitled to admin operations.

    There are exactly two deployment shapes, because `login_enabled()` is
    defined as `not sso_enabled()`:

      * SSO on  — RBAC only. The user must be in one of RST_RBAC_ADMIN_GROUPS.
        The ops token is NOT honored: an SSO deployment has committed to
        identity-based auth, and a static shared token is the opposite of that.
      * SSO off — password login. A valid session, or the ops token for callers
        that cannot hold a cookie (curl / CI).

    Three further branches used to follow — shared secret grants admin, ops
    token grants admin, unconfigured demo grants admin. They were unreachable:
    every path through the two cases above returns first. The security review
    read them as live policy and filed "shared secret is equivalent to admin"
    as a finding, which is the real cost of dead code inside an authorization
    function. Deleted rather than annotated, so the next reader sees the rule
    that is actually enforced.

    What the shared secret does is unchanged and is a different question:
    SharedSecretMiddleware decides whether a request may be *made at all*. It
    authenticates the proxy chain. It does not say who is calling — and it no
    longer looks like it does.
    """
    return effective_role(request) == "admin"


def effective_role(request: Request) -> str | None:
    """The live role behind this request: "admin", "analyst", "viewer", or None.

    None means "no role opinion" — an unauthenticated request, or one of the two
    identity shapes that carry no role (the ops token under SSO, a
    trusted-proxy-header user with no matching account). It is not a role and
    must never be treated as one; every check here asks for a specific role.

    Live is the important word. The session record carries the role it was
    issued with, and reading *that* would mean a demotion or a suspension sat
    dormant until the session expired. The role comes from `user_db` on every
    request instead; it is a dict lookup off a cached table, not a query.
    """
    if not sso_enabled() and _has_admin_token(request):
        # Ops token: machine callers (curl / CI) that cannot hold a cookie.
        # Still refused under SSO — that deployment committed to identity-based
        # auth, and a static shared token is the opposite of that.
        return "admin"
    user = current_user(request)
    sso = _sso() if sso_enabled() else None
    if not user:
        return sso.default_role() if sso else None
    if user.get("source") == "sso":
        if sso is None:
            return None
        return sso.role_from_groups([str(g) for g in (user.get("roles") or [])]) or sso.default_role()
    if user.get("source") == "proxy-header" and sso is not None:
        from . import user_db
        return user_db.role_of(str(user.get("username") or "")) or sso.default_role()
    # Password session, or a trusted-proxy-header identity. Both name an
    # account; only accounts in the user table have a role. A header identity
    # that matches no account keeps the pre-role behaviour (authenticated,
    # unrestricted apart from the admin checks), which is what that mode did
    # before roles existed.
    from . import user_db

    return user_db.role_of(str(user.get("username") or ""))


def require_admin(request: Request) -> None:
    """Guard for security-sensitive mutating endpoints. Raises 403 with a
    deployment-mode-specific message when is_admin() is False."""
    if is_admin(request):
        return

    # Signed in, just not an administrator. Worth its own message: the other
    # branches all say some variant of "log in", which is wrong advice for
    # somebody who is already logged in and would send them round the login
    # page looking for a permission it cannot give them.
    role = effective_role(request)
    if role in ("analyst", "viewer"):
        raise ApiError("admin_role_required", 403, role=role)

    if sso_enabled():
        raise ApiError("admin_group_required", 403)
    if _admin_token():
        raise ApiError("admin_session_or_token_required", 403)
    raise ApiError("admin_login_required", 403)


# Caddy writes the address it accepted the connection from here (Caddyfile,
# Caddyfile.sso). X-Forwarded-For is not enough: behind oauth2-proxy its last
# entry is Caddy's own container, and every user shared one rate-limit budget.
CLIENT_IP_HEADER = "x-rst-client-ip"


def secret_equals(provided: str, expected: str) -> bool:
    """Constant-time compare of a header value with a secret. On bytes:
    `hmac.compare_digest` raises TypeError for a str with non-ASCII characters,
    and header values are whatever the caller sent."""
    return hmac.compare_digest(provided.encode("utf-8", "surrogateescape"),
                               expected.encode("utf-8", "surrogateescape"))


def _via_proxy(request: Request) -> bool:
    """True when the request came through our own proxy: it carries the shared
    secret that only Caddy injects."""
    secret = _shared_secret()
    return bool(secret) and secret_equals(request.headers.get(SHARED_SECRET_HEADER, ""), secret)


def _signed_client_ip(request: Request) -> str | None:
    """`X-RST-Client-IP: <ip> <shared secret>`, as Caddy writes it.

    The secret rides in the same header because the token header alone only
    proves the request passed a proxy that adds it, not that the proxy also
    replaced this one: a Caddyfile from before this header existed (it is
    bind-mounted from the host and updates do not replace it) passed a client's
    own `X-RST-Client-IP: 127.0.0.1` straight through. A bare IP is ignored.
    """
    import ipaddress

    ip, _, tag = request.headers.get(CLIENT_IP_HEADER, "").strip().partition(" ")
    secret = _shared_secret()
    if not (secret and tag and secret_equals(tag.strip(), secret)):
        return None
    try:
        return str(ipaddress.ip_address(ip))
    except ValueError:
        return None


def client_ip_from_request(request: Request) -> str | None:
    """Client IP for login checks, rate limits and audit.

    Forwarding headers are read only from a request that came through Caddy
    (see _via_proxy). Read from anyone, `X-Forwarded-For: 127.0.0.1` on a
    gateway port reached directly made a remote caller look local, which
    unlocked the factory password, and a rotating value escaped the per-IP
    login budget. Otherwise the TCP peer.
    """
    if _via_proxy(request):
        ip = _signed_client_ip(request)
        if ip:
            return ip
        xff = request.headers.get("x-forwarded-for", "")
        parts = [p.strip() for p in xff.split(",") if p.strip()]
        if parts:
            return parts[-1]
    if request.client:
        return request.client.host
    return None


def _sso():
    """``ee/sso.py``, or None in a build without it. Loading it does not turn SSO
    on: that still takes the configuration and the license."""
    return feature_unlock.load_ee("sso")


def log_posture() -> None:
    """Startup messages about who can get in. The lifespan calls this once the license is
    loaded: before that SSO always looks unlicensed, and every line here depends on it."""
    if login_enabled() and using_default_password():
        logger.warning(
            "DEFAULT PASSWORD IN USE — this deployment still accepts the "
            "shipped credential (admin / Admin@123), which is published in "
            "the docs and therefore known to anyone who can reach this "
            "gateway. Generate a hash with `python -m backend.session_auth "
            "'<new-password>'` and set RST_ADMIN_PASSWORD_HASH in .env. "
            "Changing it also signs out every existing session."
        )
    elif login_enabled():
        logger.info(
            "password_login_enabled — gated /api/* calls require a session "
            "cookie from /api/auth/login."
        )
    else:
        logger.info(
            "password_login_disabled — RST_SSO_ENABLED is on, so SSO owns "
            "identity and the password account is not accepted."
        )
    # The DEMO MODE banner claims there is NO authentication — a configured
    # password is authentication, so it must not fire in that case.
    if not login_enabled() and not _shared_secret() and not _admin_token():
        logger.warning(
            "DEMO MODE — both RST_GATEWAY_SHARED_SECRET and RST_ADMIN_TOKEN "
            "are unset. The gateway has NO authentication; every endpoint "
            "(including admin) is open to anyone who reaches it. OK for an "
            "isolated dev / Docker Desktop / single-user box; NEVER expose "
            "this configuration to a LAN or the internet. Set both vars and "
            "front with Caddy for production."
        )
    elif not _shared_secret():
        logger.warning(
            "shared_secret_unset — RST_GATEWAY_SHARED_SECRET is not set. "
            "Gateway runs with no shared-secret auth. OK for dev; set this in production."
        )
    elif not _admin_token():
        logger.warning(
            "admin_token_unset — RST_ADMIN_TOKEN is not set; ops curl/CI from "
            "outside the proxy chain has no way to call admin endpoints. UI access "
            "still works via the shared-secret proxy chain."
        )
    sso = _sso()
    if sso is not None:
        sso.log_posture()
    elif os.environ.get("RST_SSO_ENABLED", "").strip().lower() in ("1", "true", "yes"):
        logger.warning(
            "sso_not_included — RST_SSO_ENABLED is set, but SSO is an Enterprise "
            "module this build does not include; password login stays on."
        )


def sso_enabled() -> bool:
    """True when SSO owns identity (in this build, configured and licensed).
    False means password login, see ``session_auth.login_enabled``."""
    sso = _sso()
    return sso is not None and sso.enabled()


def current_user(request: Request) -> dict[str, object] | None:
    """End-user identity for audit / display.

    Primary source is an identity a trusted proxy vouches for (``ee/sso.py``);
    without that module no identity header is ever read.

    Last comes the password session. Until now this function returned None in
    that mode, which is why audit records went out with no user at all and why
    every analyst's history, prefs and saved queries landed in one `_shared`
    bucket. Nothing else in the backend consumes identity — this is the single
    point all thirty call sites go through — so teaching it about password
    sessions is what makes the rest of the product multi-user aware.

    Existing single-user deployments keep their data: see the shared-bucket
    fallback in `user_state`.

    The legacy, spoofable `X-Kibana-User` path was removed (Kibana plugin track
    abandoned 2026-04-30).
    """
    sso = _sso()
    return (sso.identity(request) if sso is not None else None) or session_identity(request)
