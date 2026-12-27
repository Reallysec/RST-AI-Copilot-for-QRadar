# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""RST AI Copilot for QRadar — gateway (FastAPI).

Platform routes (auth, users, settings, license, LLM providers, audit, state,
content packs) are shared with the Elastic sibling product almost line for
line; the QRadar domain lives in the routers mounted at the bottom:

    query_routes.py     NL → AQL, execute, explain, conversations
    offense_routes.py   offense ingest tail + live feed + triage + investigation
    rules_routes.py     rule copilot
    posture_routes.py   posture / log-source health / platform check-up
    notify_routes.py    outbound channels (shared)
"""

import asyncio
import json
import logging
import hmac
import os
import re
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")
load_dotenv(Path(__file__).resolve().parent.parent.parent / ".env")

import yaml
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from . import audit, analysis_store, conversation, docstore, feature_unlock, heartbeat, field_masking
from . import license_state as ls
from . import llm_cost, llm_router, metrics, output_lang, user_state
from . import settings as gw_settings
from . import auth as auth_mod

# Overlay settings.yml onto os.environ before the remaining modules read env.
# Without this, everything saved in 系统设置 (QRadar URL / token, masking,
# audit…) was written to the state volume but ignored on the next start, so a
# restart silently dropped the QRadar connection.
gw_settings.apply_overlay()
from . import reports as gw_reports
from . import content_store, release_notes, release_store, qradar_client
from . import session_auth, session_store, user_db
from .notify import config as notify_config
from .notify import outbox as notify_outbox
from .notify_routes import router as notify_router
from .offenses import ingest as offense_ingest
from .offense_routes import router as offense_router
from .query_routes import router as query_router
from .rules_routes import router as rules_router
from .posture_routes import router as posture_router
from .audit_routes import router as audit_router
from .auth import (
    SharedSecretMiddleware,
    client_ip_from_request,
    current_user,
    effective_role,
    is_admin,
    log_posture as log_auth_posture,
    require_admin,
    sso_enabled,
)
from .body_limit import BodyLimitMiddleware
from .csrf import OriginCheckMiddleware
from .feature_unlock import FeatureLocked
from .logging_config import configure_logging
from .signed_token import SignedTokenError
from .rate_limit import RateLimitMiddleware
from .api_errors import ApiError, error_body
from .schemas import (
    FeedbackRequest,
    LLMProvidersSaveRequest,
    LoginRequest,
    PasswordChangeRequest,
    ReportRequest,
    UserCreateRequest,
    UserUpdateRequest,
)

configure_logging()
logger = logging.getLogger("rst.api")

_FAILED_CASES_PATH = Path(__file__).parent.parent / "eval" / "failed_cases.yaml"
_FAILED_CASES_LOCK = asyncio.Lock()


async def bootstrap_state() -> None:
    """Everything that has to run once at startup against our own store.
    Every step is best-effort and logged; nothing here may stop the gateway
    from serving the settings page a fresh install is configured from."""
    try:
        docstore.connect()
    except Exception:  # noqa: BLE001
        logger.exception("docstore_open_failed")
    try:
        await conversation.reap_stale()
    except Exception:  # noqa: BLE001
        logger.warning("conversation_reap_failed", exc_info=True)
    try:
        await audit.purge_expired()
    except Exception:  # noqa: BLE001
        logger.warning("audit_purge_failed", exc_info=True)
    try:
        n = await notify_config.migrate_plaintext_webhook_urls()
        if n:
            logger.warning("webhook_urls_encrypted", extra={"count": n})
    except Exception:  # noqa: BLE001
        logger.warning("webhook_url_migration_failed", exc_info=True)


USER_DB_INIT_ATTEMPTS = 45
USER_DB_INIT_INTERVAL = 2.0


async def _init_user_db() -> None:
    """Create/seed the user table, retrying while the bundled Postgres boots.

    compose starts gateway and userdb together; on a first start Postgres is
    still running initdb when the gateway comes up, so a single try failed,
    the table was never created and every login answered bad_credentials
    until someone restarted the gateway (seen on a fresh one-click install).
    """
    for attempt in range(USER_DB_INIT_ATTEMPTS):
        try:
            await asyncio.to_thread(user_db.init)
            user_db.invalidate()
            return
        except Exception:  # noqa: BLE001
            if attempt == 0:
                logger.warning("user_db_init_failed_retrying", exc_info=True)
            await asyncio.sleep(USER_DB_INIT_INTERVAL)
    logger.error("user_db_init_failed")


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        await ls.initial_load()
    except Exception:  # noqa: BLE001
        logger.exception("license_initial_load_failed")
    log_auth_posture()
    heartbeat.start()
    user_db_task = asyncio.create_task(_init_user_db())
    await bootstrap_state()
    report_scheduler = feature_unlock.load_ee("report_scheduler")
    if report_scheduler is not None:
        report_scheduler.start()
    elif os.environ.get("RST_REPORT_SCHEDULE", "").strip():
        logger.warning("report_schedule_ignored — RST_REPORT_SCHEDULE is set, but scheduled "
                       "reports are an Enterprise module this build does not include")
    notify_outbox.start()
    offense_ingest.start()
    yield
    user_db_task.cancel()
    await offense_ingest.stop()
    await notify_outbox.stop()
    if report_scheduler is not None:
        await report_scheduler.stop()
    await heartbeat.stop()
    old = qradar_client.reset_client()
    if old is not None:
        await old.aclose()


app = FastAPI(title="RST AI Copilot for QRadar", lifespan=lifespan)

# 会花掉一次 LLM 调用的路由用 @llm_post 而不是 @app.post 声明：额度闸和限流桶
# 都从这份登记读（见 llm_cost.py），不再靠两张手工维护的枚举表。
llm_post = llm_cost.marker(app)


@app.exception_handler(ApiError)
async def _api_error_handler(request: Request, exc: ApiError) -> JSONResponse:
    """把错误码和参数带进响应体。

    不装这个 handler 的话 FastAPI 会按普通 HTTPException 处理，只回 detail ——
    错误码原地丢失，前端又只剩中文可显示。

    「还没配」（LLM / QRadar）在路由里常被 `except Exception` 包成 500 的
    xxx_failed；顺着异常链找回原来那条 503，管理员才看得到该去哪里填。
    """
    if exc.status_code >= 500:
        inner: BaseException | None = exc
        while inner is not None:
            if isinstance(inner, ApiError) and inner.code.endswith("_not_configured"):
                exc = inner
                break
            inner = inner.__cause__ or inner.__context__
    return JSONResponse(
        status_code=exc.status_code, content=error_body(exc), headers=exc.headers
    )


@app.exception_handler(FeatureLocked)
async def _feature_locked_handler(request: Request, exc: FeatureLocked) -> JSONResponse:
    """企业版功能没有许可：没激活、已过期、吊销、无效，或 license 不含这项。
    ``ee/`` 里的入口自己再查一遍许可（``licensing.require``），可能在任意深度
    抛出这个异常；一处兜住，比在每条路由里各写一遍 try/except 少漏。

    Fail SAFE：这项能力关掉，产品其余部分照常。
    """
    logger.warning(
        "premium_feature_locked",
        extra={"path": request.url.path, "error": str(exc)},
    )
    # rstlic phrases it as "'<feature>' locked: ..." — lift the id for the message.
    m = re.match(r"'([a-z_]+)' locked", str(exc))
    err = ApiError("feature_needs_enterprise", 403, feature=m.group(1) if m else "enterprise feature")
    return JSONResponse(status_code=403, content=error_body(err))

# Middleware execution order (CORS outermost → handler):
#   request → CORS → BodyLimit → OriginCheck → RateLimit → SharedSecret → handler
# add_middleware inserts at position 0, so add inner-first.
#
# OriginCheck sits outside RateLimit so a cross-site flood is rejected before it
# can spend the operator's own per-IP budget.
# No license middleware: a missing, invalid, expired or revoked license never
# blocks a route; the install runs as the open source edition and only the
# Enterprise features (license_state.ENTERPRISE_FEATURES) check the license.
app.add_middleware(SharedSecretMiddleware)
app.add_middleware(RateLimitMiddleware)
app.add_middleware(OriginCheckMiddleware)
# Outermost of ours: an oversized body is refused before anything reads it.
app.add_middleware(BodyLimitMiddleware)
# CORS: default deny. The SPA is served by this gateway and dev goes through
# Vite's proxy, so both are same-origin and need no CORS at all — `*` was
# granting every site on the internet read access to responses this gateway
# produces. Set RST_CORS_ORIGINS (comma-separated) only for a genuinely
# separate front-end host.
#
# Credentials stay off: with the session cookie now carrying auth, allowing
# them alongside a wildcard would be the difference between "another site can
# call the API anonymously" and "another site can call it AS the logged-in
# operator".
_cors_origins = [o.strip() for o in os.environ.get("RST_CORS_ORIGINS", "").split(",") if o.strip()]
if _cors_origins:
    if "*" in _cors_origins:
        logger.warning(
            "cors_wildcard — RST_CORS_ORIGINS contains '*', so any site can read "
            "this gateway's responses. Name the front-end origins instead."
        )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
        allow_credentials=False,
    )


# ─────────────────────────── Metrics (P1-A) ───────────────────────────
# Prometheus scrape target. The middleware records request count + latency
# keyed on the matched route TEMPLATE (not the raw path) so id-bearing URLs
# like /api/conversations/{id} don't blow up label cardinality.


@app.middleware("http")
async def _record_metrics(request: Request, call_next):
    start = time.perf_counter()
    # Stash the client IP so audit events — written as fire-and-forget tasks
    # that inherit this context — can record who/where.
    audit.set_request_ip(client_ip_from_request(request))
    # Same mechanism for the model's output language (see output_lang).
    output_lang.set_for_request(request.cookies.get(output_lang.COOKIE))
    # A handler raising a bare (non-HTTP) exception would otherwise skip the
    # counters below, so unhandled 500s never appear in rst_http_requests_total
    # {status=~"5.."} — the exact series operators alert on. Record a 500 for the
    # raising path, then re-raise so the framework still returns its 500 response.
    try:
        response = await call_next(request)
        status_code = response.status_code
    except Exception:
        route = request.scope.get("route")
        path = getattr(route, "path", None) or "<unmatched>"
        if path != "/metrics":
            metrics.http_requests.labels(request.method, path, "500").inc()
            metrics.http_latency.labels(request.method, path).observe(
                time.perf_counter() - start
            )
        raise
    route = request.scope.get("route")
    path = getattr(route, "path", None) or "<unmatched>"
    if path != "/metrics":  # don't self-instrument the scrape
        metrics.http_requests.labels(
            request.method, path, str(status_code)
        ).inc()
        metrics.http_latency.labels(request.method, path).observe(
            time.perf_counter() - start
        )
    return response


def _metrics_scrape_allowed(request: Request) -> bool:
    """未配 RST_METRICS_TOKEN 时一律放行（保持既有行为）；配了就必须带对。"""
    token = os.environ.get("RST_METRICS_TOKEN", "").strip()
    if not token:
        return True
    provided = request.headers.get("x-rst-metrics-token", "")
    if not provided:
        auth_header = request.headers.get("authorization", "")
        if auth_header.lower().startswith("bearer "):
            provided = auth_header[7:].strip()
    if auth_mod.secret_equals(provided, token):
        return True
    admin = os.environ.get("RST_ADMIN_TOKEN", "").strip()
    return bool(admin) and auth_mod.secret_equals(
        request.headers.get("X-RST-Admin-Token", ""), admin
    )


@app.get("/metrics")
def metrics_endpoint(request: Request):
    """Prometheus scrape endpoint.

    不在 /api/* 下面，所以共享密钥闸和登录闸都不管它 —— 客户的 Prometheus 在内网
    直接抓。这在有 Caddy 挡在前面的部署上没问题，但本产品也发不挂 Caddy 的局域网
    形态，那时它就是个谁都能读的口子（路由使用量 + license 状态）。

    设了 RST_METRICS_TOKEN 就要求带上（`Authorization: Bearer <token>` 或
    `X-RST-Metrics-Token`），RST_ADMIN_TOKEN 同样认 —— 运维手上本来就有它。
    两个都不设时维持原状：Prometheus 的配置不用改，升级不会突然抓不到。
    """
    if not _metrics_scrape_allowed(request):
        # 抓取端是 Prometheus，不是人：401 不带 WWW-Authenticate 的话，客户端只知道
        # 被拒了、不知道该带什么。正文里的中文是给翻日志的运维看的。
        raise ApiError(
            "metrics_token_required", 401,
            headers={"WWW-Authenticate": 'Bearer realm="rst-metrics"'},
        )
    status = ls.get_state().get("status")
    metrics.license_usable.set(
        1.0 if status in (ls.STATUS_VALID, ls.STATUS_EXPIRING, ls.STATUS_GRACE)
        else 0.0
    )
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


# ─────────────────────────── Conversations ───────────────────────────


def _conv_owner(request: Request) -> str:
    """Owner bucket for a conversation: the SSO user, or a shared default in
    demo/single-user mode (no SSO). Conversations are personal state."""
    return user_state.owner_for("history", current_user(request))


@app.get("/api/conversations/{conv_id}")
async def get_conversation_endpoint(conv_id: str, request: Request):
    entry = await conversation.get(conv_id, owner=_conv_owner(request))
    if not entry:
        raise ApiError("conversation_not_found", 404)
    return entry


@app.delete("/api/conversations/{conv_id}")
async def delete_conversation_endpoint(conv_id: str, request: Request):
    deleted = await conversation.delete(conv_id, owner=_conv_owner(request))
    if not deleted:
        # Missing or owned by someone else — 404 (matches GET) instead of a
        # 200 {ok:false} that a client has to special-case.
        raise ApiError("conversation_not_found", 404)
    return {"ok": True}


# ─────────────────────────── Analysis archive ───────────────────────────


@app.get("/api/analysis")
async def analysis_list_endpoint(
    request: Request,
    kind: str | None = None,
    limit: int = 30,
    before: float | None = None,
    q: str | None = None,
    since: float | None = None,
):
    limit = max(1, min(limit, 100))
    return await analysis_store.list_records(
        kind, limit, before, owner=_conv_owner(request), q=q, since=since
    )


@app.get("/api/analysis/{rec_id}")
async def analysis_detail_endpoint(rec_id: str, request: Request):
    rec = await analysis_store.get_record(rec_id, owner=_conv_owner(request))
    if not rec:
        raise ApiError("analysis_record_not_found", 404)
    return rec


# ─────────────────────────── /api/feedback ───────────────────────────


@app.post("/api/feedback")
async def feedback(req: FeedbackRequest, request: Request):
    # ponytail: 差评只落 failed_cases.yaml（eval 回归用）；沉淀到知识库的
    # solutions / corrections 链路等 KB 进二期时一起接。
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "question": req.question,
        "source": req.source,
        "aql": req.aql,
        "correct": req.correct,
        "comment": req.comment,
        "suggested_aql": req.suggested_aql,
        "prompt_version": req.prompt_version,
        "aql_was_edited": req.aql_was_edited,
    }
    if req.correct and not req.comment and req.suggested_aql is None:
        logger.info(
            "feedback_positive",
            extra={"source": req.source, "prompt_version": req.prompt_version},
        )
        return {"status": "logged"}

    async with _FAILED_CASES_LOCK:
        try:
            data = _load_failed_cases()
            cases = data.setdefault("cases", [])
            cases.append(record)
            # Bound the file: an unauthenticated feedback loop must not grow it
            # without limit (each write rewrites the whole file → O(n) per POST).
            if len(cases) > _FAILED_CASES_MAX:
                del cases[: len(cases) - _FAILED_CASES_MAX]
            _atomic_write_yaml(data)
        except Exception as e:
            # The path and OS error stay in the log: this endpoint answers anyone.
            logger.exception("feedback_persist_failed")
            raise ApiError("feedback_persist_failed", 500, reason=type(e).__name__) from e

    logger.info(
        "feedback_correction" if req.correct else "feedback_negative",
        extra={
            "source": req.source,
            "prompt_version": req.prompt_version,
            "has_comment": bool(req.comment),
            "has_suggested": req.suggested_aql is not None,
            "aql_was_edited": bool(req.aql_was_edited),
        },
    )
    return {"status": "saved"}


_FAILED_CASES_MAX = 5000  # keep the most-recent N; older corrections age out


def _load_failed_cases() -> dict:
    if not _FAILED_CASES_PATH.exists():
        return {"cases": []}
    try:
        with open(_FAILED_CASES_PATH, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
    except Exception as e:
        # Do NOT swallow a parse error into an empty dict: the very next append
        # would _atomic_write_yaml an empty file over the real data, silently
        # destroying every prior correction. Surface it instead so the caller
        # 500s and the operator fixes/removes the file — data stays intact.
        raise RuntimeError(
            f"failed_cases store at {_FAILED_CASES_PATH} is unreadable/corrupt: {e}"
        )
    if not isinstance(data, dict):
        data = {}
    if "cases" not in data or not isinstance(data["cases"], list):
        data["cases"] = []
    return data


def _atomic_write_yaml(data: dict) -> None:
    _FAILED_CASES_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = _FAILED_CASES_PATH.with_suffix(_FAILED_CASES_PATH.suffix + ".tmp")
    with open(tmp_path, "w", encoding="utf-8", newline="\n") as f:
        yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False)
    os.replace(tmp_path, _FAILED_CASES_PATH)


# ─────────────────────────── Health ───────────────────────────


@app.get("/healthz")
@app.get("/api/health")
async def healthz():
    """Liveness probe — most LB / ingress controllers default to /api/health
    or /health, so we accept both paths for the same payload."""
    return {"status": "ok"}


# /readyz is open to anyone (uptime monitors, and the UI before login), so one
# QRadar probe answers every caller for a few seconds instead of each request
# dialling the Console.
_READY_TTL_S = 5.0
_ready_cache: tuple[float, dict] | None = None
_ready_lock = asyncio.Lock()


@app.get("/readyz")
async def readyz(request: Request):
    # `qradar_configured` separates "never set up" from "set up but currently
    # down": the first gets the setup dialog, the second a banner. That is all an
    # anonymous caller gets; the Console's version and the error text (host
    # names, DNS errors) are for signed-in users.
    global _ready_cache
    configured = {"qradar_configured": qradar_client.configured()}
    # Under the lock, so callers that arrive while a probe is in flight wait
    # for it instead of each dialling QRadar.
    async with _ready_lock:
        if _ready_cache is None or time.monotonic() - _ready_cache[0] > _READY_TTL_S:
            probe = await qradar_client.ping()
            _ready_cache = (time.monotonic(), probe)
    probe = _ready_cache[1]
    # An identity from SSO headers counts only on a request that came through
    # our proxy: Caddy sends /readyz straight to the gateway, past oauth2-proxy,
    # so there a forged X-Forwarded-Email would have read as signed in.
    user = current_user(request)
    detailed = user is not None and (
        user.get("source") not in ("sso", "proxy-header") or auth_mod._via_proxy(request))
    if not probe.get("ok"):
        detail = {"status": "not_ready", **configured}
        if detailed:
            detail["qradar"] = probe.get("reason", "down")
        raise HTTPException(status_code=503, detail=detail)
    body = {"status": "ready", "qradar": "ok", **configured}
    if detailed:
        body["qradar_version"] = probe.get("version")
    return body


# ─────────────────────────── License ───────────────────────────


@app.get("/api/license/status")
async def license_status():
    # edition / entitled are what the UI locks on; it reads them, never derives them.
    # Only the Enterprise features are entitlements; the rest is free.
    entitled = {f: ls.premium_entitled(f) for f in ls.ENTERPRISE_FEATURES}
    return {**ls.get_state(), "edition": ls.edition(), "entitled": entitled,
            # The open source build has nothing to activate; the page offers no form.
            "can_activate": feature_unlock.EE_INSTALLED}


# Activation, deactivation and the host fingerprint; absent in the open source build.
if (_license_routes := feature_unlock.load_ee("license_routes")) is not None:
    app.include_router(_license_routes.router)


# ─────────────────────────── /api/me (SSO identity) ───────────────────────────


@app.get("/api/me")
async def whoami(request: Request):
    """Current end-user identity + whether this user has admin privilege.
    The SPA uses `is_admin` to show/hide admin UI (Provider / Settings save)
    without having to wait for a 403 round-trip."""
    # `current_user()` now answers under password login too, so the display-only
    # identity that used to be assembled here is gone: there is one identity,
    # and it is the same one that picks the state bucket and lands in audit.
    # The migration worry that kept them apart — an existing deployment's
    # history appearing to vanish the day it turns on login — is handled where
    # it belongs, by the shared-bucket fallback in user_state.
    u = current_user(request)
    return {
        "authenticated": u is not None,
        "user": u,
        "sso_enabled": sso_enabled(),
        # The SPA reads these two to decide whether to render the login page at
        # all. With login off it must not: a login form no backend accepts is
        # worse than none, it implies a protection that is not there.
        "login_enabled": session_auth.login_enabled(),
        "is_admin": is_admin(request),
        # The live role, so the SPA can hide what this user cannot do. Hiding
        # is a courtesy, not the control: every one of those actions is refused
        # again by the backend. None means the deployment has no role opinion
        # about this caller (ops token, or a proxy-header identity with no
        # account) — the SPA treats that as "show everything and let the
        # backend answer", which is what it did before roles existed.
        "role": effective_role(request),
        "multi_user": user_db.enabled(),
        "logout_url": os.environ.get("RST_SSO_LOGOUT_URL", "/oauth2/sign_out"),
    }


# ───────────────────────── password login (single operator) ─────────────────


@app.post("/api/auth/login")
async def auth_login(req: LoginRequest, request: Request):
    """Exchange the operator password for a session cookie.

    404 when password login is not configured, so a deployment running SSO or
    Basic Auth does not advertise a second way in.
    """
    if not session_auth.login_enabled():
        raise ApiError("password_login_disabled", 404)

    ip = client_ip_from_request(request) or "unknown"

    # Refuse a remote login while the shipped password is still in place. The
    # check is before the throttle and before credential verification: it is a
    # statement about the deployment, not about this attempt, so it must not
    # depend on the caller getting the password right.
    if session_auth.default_password_blocks(ip):
        logger.warning("login_refused_default_password", extra={"client_ip": ip})
        raise ApiError("default_password_refused", 403)

    if session_auth.throttled(ip, req.username):
        raise ApiError("login_throttled", 429)

    if not session_auth.verify_credentials(req.username, req.password):
        session_auth.record_failure(ip, req.username)
        logger.warning("login_failed", extra={"client_ip": ip})
        # One message for both halves — telling the caller the account name
        # was right would hand them half the credential.
        raise ApiError("bad_credentials", 401)

    session_auth.clear_failures(ip, req.username)
    logger.info("login_ok", extra={"client_ip": ip})
    resp = JSONResponse({"ok": True})
    # Issue for the stored account name rather than whatever casing/padding the
    # form sent, so the identity that reaches audit and the state buckets is one
    # value and not one per typo.
    account = user_db.get(req.username) or {}
    username = str(account.get("username") or session_auth.username())
    session_auth.set_session_cookie(resp, request, username)
    # The cookie is not on this request yet, so current_user() would return
    # None here — attribute the event to the account we just issued for.
    audit.fire_and_forget(audit.write_event("login", user={"username": username}))
    return resp


@app.post("/api/auth/password")
async def auth_change_password(req: PasswordChangeRequest, request: Request):
    """Change your own password. Not an admin operation — everyone has one.

    Exempt from the read-only gate on purpose: a viewer must be able to rotate
    their own credential. Requires the current password, so a borrowed session
    cannot be used to lock the real owner out.

    Every other session this account holds is dropped, because changing a
    password is what you do when you think someone else has it. The one making
    the change gets a fresh cookie so it does not sign itself out.
    """
    user = current_user(request)
    name = str((user or {}).get("username") or "")
    if not name or (user or {}).get("source") != "password":
        raise ApiError("password_change_not_supported", 403)
    # Same budgets as login: a borrowed session must not get unlimited guesses at
    # the current password (the one thing standing between it and a takeover).
    ip = client_ip_from_request(request) or "unknown"
    if session_auth.throttled(ip, name):
        raise ApiError("login_throttled", 429)
    if not session_auth.verify_credentials(name, req.current_password):
        session_auth.record_failure(ip, name)
        raise ApiError("current_password_wrong", 401)
    if len(req.new_password) < 8:
        raise ApiError("password_too_short")

    new_hash = session_auth.hash_password(req.new_password)
    if user_db.enabled():
        try:
            user_db.update_user(name, password_hash=new_hash)
        except ApiError:
            raise
        except ValueError as e:
            raise ApiError("invalid_request", reason=e)
    else:
        # Single-account deployment: the hash lives in the environment and only
        # the operator can change it. Say so instead of pretending to succeed.
        raise ApiError("password_in_env_only")
    session_store.revoke_all(name)
    resp = JSONResponse({"ok": True})
    session_auth.set_session_cookie(resp, request, name)
    return resp


# ─────────────────────────── user management ───────────────────────────
#
# Admin-only, and additionally useless without RST_USER_DB_URL — `user_db`
# refuses every write with a message saying so, which is a better answer than
# hiding the endpoints and leaving the operator to guess.


def _users_payload() -> dict:
    return {"users": user_db.list_users(), "roles": list(user_db.ROLES),
            "multi_user": user_db.enabled()}


async def _users_payload_off_loop() -> dict:
    """用户表的读写都是同步 psycopg，而这几条都是 async 路由 —— 直接调会把
    整个事件循环卡在一次数据库往返上，不只是这一个请求。写完紧接着读更是
    必中：每个写都 `invalidate()`，所以后面那次 `list_users()` 一定是冷读。"""
    return await asyncio.to_thread(_users_payload)


@app.get("/api/users")
async def users_list(request: Request):
    require_admin(request)
    return await _users_payload_off_loop()


@app.post("/api/users")
async def users_create(req: UserCreateRequest, request: Request):
    require_admin(request)
    if len(req.password) < 8:
        raise ApiError("password_min_length")
    try:
        await asyncio.to_thread(
            user_db.create_user, req.username, session_auth.hash_password(req.password), req.role
        )
    except ApiError:
        raise
    except ValueError as e:
        raise ApiError("invalid_request", reason=e)
    logger.info("user_created", extra={"username": req.username, "role": req.role})
    return await _users_payload_off_loop()


@app.patch("/api/users/{username}")
async def users_update(username: str, req: UserUpdateRequest, request: Request):
    """Change a role, suspend an account, or reset a password.

    Suspending drops that account's live sessions, and so does resetting its
    password. A role change deliberately does not: authorisation reads the live
    role on every request, so a demotion is already in force on the demoted
    user's next click. Signing them out as well would only make the change look
    like it needed a re-login, which is the behaviour this phase set out to
    avoid.
    """
    require_admin(request)
    me = str((current_user(request) or {}).get("username") or "")
    is_self = username.strip() == me
    if req.disabled and is_self:
        raise ApiError("cannot_disable_self")
    # An admin who demotes themselves loses this very page on the next click,
    # and with nobody else to promote them back it is a lock-out.
    if is_self and req.role is not None and req.role != "admin":
        raise ApiError("cannot_demote_self")
    if req.password is not None and len(req.password) < 8:
        raise ApiError("password_min_length")
    try:
        await asyncio.to_thread(
            user_db.update_user,
            username,
            password_hash=(
                session_auth.hash_password(req.password) if req.password is not None else None
            ),
            role=req.role,
            disabled=req.disabled,
        )
    except ApiError:
        raise
    except ValueError as e:
        raise ApiError("invalid_request", reason=e)
    if req.disabled or req.password is not None:
        session_store.revoke_all(username.strip())
    logger.info("user_updated", extra={"username": username})
    payload = await _users_payload_off_loop()
    if is_self and req.password is not None:
        # Same as /api/auth/password: revoke_all just dropped the session making
        # this request, so hand it a fresh cookie or the next click is a 401.
        resp = JSONResponse(payload)
        session_auth.set_session_cookie(resp, request, me)
        return resp
    return payload


@app.delete("/api/users/{username}")
async def users_delete(username: str, request: Request):
    require_admin(request)
    me = str((current_user(request) or {}).get("username") or "")
    if username.strip() == me:
        raise ApiError("cannot_delete_self")
    try:
        await asyncio.to_thread(user_db.delete_user, username)
    except ApiError:
        raise
    except ValueError as e:
        raise ApiError("invalid_request", reason=e)
    session_store.revoke_all(username.strip())
    logger.info("user_deleted", extra={"username": username})
    return await _users_payload_off_loop()


@app.post("/api/auth/logout")
async def auth_logout(request: Request):
    # Withdraw the session server-side, not just the cookie. Deleting the cookie
    # asks the browser to forget a credential that kept working for the rest of
    # its TTL — which made "sign out" untrue on any device that had copied it.
    user = current_user(request)
    session_auth.revoke_session(request)
    audit.fire_and_forget(audit.write_event("logout", user=user))
    resp = JSONResponse({"ok": True})
    session_auth.clear_session_cookie(resp)
    return resp


# ─────────────────────────── LLM Providers (v1.0) ───────────────────────────


# Connection details a non-admin has no use for: where the provider lives, the
# tail of its key, and raw upstream errors (which can echo URLs and headers).
_LLM_ADMIN_ONLY_FIELDS = ("base_url", "api_key_last4", "last_error", "api_version")


@app.get("/api/llm/providers")
async def llm_providers_status(request: Request):
    """Returns the configured LLM providers + per-provider health stats.

    Readable by everyone (the reports page shows per-provider call stats), but
    connection details are stripped for non-admins.
    """
    st = llm_router.get_router().status()
    if not is_admin(request):
        st["providers"] = [
            {k: v for k, v in p.items() if k not in _LLM_ADMIN_ONLY_FIELDS}
            for p in st.get("providers", [])
        ]
    return st


@app.post("/api/llm/reload")
async def llm_providers_reload(request: Request):
    """Re-read llm_providers.yml from disk. Useful after editing config in place."""
    require_admin(request)
    llm_router.reset()
    return llm_router.get_router().status()


@app.post("/api/llm/providers/save")
async def llm_providers_save(req: LLMProvidersSaveRequest, request: Request):
    """Write llm_providers.yml from UI input and reload the router.

    Empty api_key means "keep existing"; pass a non-empty value to rotate.
    Requires admin auth (RST_ADMIN_TOKEN or localhost in dev mode).
    """
    require_admin(request)
    if not req.providers:
        raise ApiError("providers_empty")
    try:
        result = llm_router.save_providers(req.providers)
        return result
    except ApiError:
        raise
    except ValueError as e:
        raise ApiError("invalid_request", reason=e)
    except Exception as e:  # noqa: BLE001
        raise ApiError("save_failed", 500, reason=e)


# ─────────────────────────── /api/conversations list (Round 6) ───────────────────────────


@app.get("/api/conversations")
async def list_conversations_endpoint(request: Request, limit: int = 30, offset: int = 0):
    if limit <= 0 or limit > 200:
        raise ApiError("limit_out_of_range")
    if offset < 0:
        raise ApiError("offset_negative")
    return await conversation.list_all(limit=limit, offset=offset, owner=_conv_owner(request))


# ─────────────────────────── /api/feedback/failed-cases (Round 6) ───────────────────────────


@app.get("/api/feedback/failed-cases")
async def list_failed_cases_endpoint(request: Request, limit: int = 50, offset: int = 0):
    require_admin(request)
    async with _FAILED_CASES_LOCK:
        data = _load_failed_cases()
    cases = data.get("cases") or []
    # Newest last in the file (we append) — return in reverse for UI.
    rev = list(reversed(cases))
    page = rev[offset : offset + limit]
    return {"total": len(cases), "cases": page}


@app.delete("/api/feedback/failed-cases/{idx}")
async def delete_failed_case_endpoint(idx: int, request: Request):
    require_admin(request)
    async with _FAILED_CASES_LOCK:
        data = _load_failed_cases()
        cases = data.get("cases") or []
        # Idx is in the reversed (UI) order; map back.
        real_idx = len(cases) - 1 - idx
        if real_idx < 0 or real_idx >= len(cases):
            raise ApiError("failed_case_not_found", 404, idx=idx)
        cases.pop(real_idx)
        data["cases"] = cases
        try:
            _atomic_write_yaml(data)
        except Exception as e:  # noqa: BLE001
            raise ApiError("persist_failed", 500, reason=e)
        return {"ok": True, "remaining": len(cases)}


# ─────────────────────────── /api/state (Wave 2 — per-owner state) ───────────────────────────
#
# Generic durable store for UI state that used to live in localStorage: triage
# disposition (team-shared), query history, UI prefs, saved queries. Kind decides
# the owner bucket (see user_state.owner_for). ES write perms required; failures
# surface a friendly error and the frontend falls back to localStorage.


def _check_kind(kind: str) -> None:
    if kind not in user_state.ALLOWED_KINDS:
        raise ApiError(
            "state_kind_unknown",
            kind=kind,
            allowed=", ".join(sorted(user_state.ALLOWED_KINDS)),
        )


@app.get("/api/state/{kind}")
async def list_state(kind: str, request: Request):
    _check_kind(kind)
    owner = user_state.owner_for(kind, current_user(request))
    try:
        items = await user_state.list_items(owner, kind)
    except Exception as e:  # noqa: BLE001
        raise ApiError("persist_failed", 500, reason=e)
    return {"items": items}


@app.get("/api/state/{kind}/{key}")
async def get_state(kind: str, key: str, request: Request):
    _check_kind(kind)
    owner = user_state.owner_for(kind, current_user(request))
    try:
        value = await user_state.get(owner, kind, key)
    except Exception as e:  # noqa: BLE001
        raise ApiError("persist_failed", 500, reason=e)
    return {"key": key, "value": value}


@app.put("/api/state/{kind}/{key}")
async def put_state(kind: str, key: str, request: Request):
    _check_kind(kind)
    user = current_user(request)
    owner = user_state.owner_for(kind, user)
    updated_by = (user or {}).get("username") if user else None
    try:
        value = await request.json()
    except Exception:
        raise ApiError("body_not_json")
    try:
        await user_state.put(owner, kind, key, value, updated_by)
    except Exception as e:  # noqa: BLE001
        raise ApiError("persist_failed", 500, reason=e)
    return {"ok": True}


@app.delete("/api/state/{kind}/{key}")
async def delete_state(kind: str, key: str, request: Request):
    _check_kind(kind)
    owner = user_state.owner_for(kind, current_user(request))
    try:
        ok = await user_state.delete(owner, kind, key)
    except Exception as e:  # noqa: BLE001
        raise ApiError("persist_failed", 500, reason=e)
    return {"ok": ok}


# ─────────────────────────── /api/reports/generate (Round 6) ───────────────────────────


@llm_post("/api/reports/generate", rpm_env="RST_RATELIMIT_REPORTS_GENERATE", rpm=6.0)
async def generate_report_endpoint(req: ReportRequest, request: Request):
    require_admin(request)

    # 时间解析放在 try 外面：放进去的话它抛的 400 会被下面那个兜底的
    # `except Exception` 抓住，再包成一句「report generation failed: 400: …」，
    # 客户看到的就是一个假的 500。
    def _parse(v: str | None, what: str) -> datetime | None:
        if not v:
            return None
        try:
            return datetime.fromisoformat(v.replace("Z", "+00:00"))
        except ValueError:
            raise ApiError("invalid_time", what=what, value=repr(v))

    start_at, end_at = _parse(req.start, "start"), _parse(req.end, "end")
    try:
        return await gw_reports.generate(period=req.period, start=start_at, end=end_at)
    except ApiError:
        raise
    except ValueError as e:
        raise ApiError("invalid_request", reason=e)
    except Exception as e:  # noqa: BLE001
        raise ApiError("report_generation_failed", 500, reason=e)


@app.get("/api/reports/history")
async def reports_history_endpoint(request: Request, period: str | None = None, limit: int = 30):
    """Reports produced by the automated scheduler (archived in ES)."""
    require_admin(request)
    return {"reports": await gw_reports.list_archived(period, limit)}


# ─────────────────────── /api/admin/content (signed content packs) ───────────────────────
# Online prompt / template delivery. Packs are RSA-PSS signed (license wire
# format); apply/rollback are admin-gated, verified fail-closed, and audited.


@app.get("/api/admin/content/status")
async def content_status_endpoint(request: Request):
    require_admin(request)
    return content_store.status()


@app.post("/api/admin/content/import")
async def content_import_endpoint(req: dict, request: Request):
    require_admin(request)
    token = (req.get("token") or "").strip()
    if not token:
        raise ApiError("content_token_required")
    user = current_user(request)
    actor = ((user or {}).get("username") if user else None) or "admin"
    try:
        st = content_store.apply(token, actor=actor, source="offline")
    except SignedTokenError as e:
        # Verification / version / compatibility rejection — a client problem.
        raise ApiError("content_pack_rejected", reason=e)
    except Exception as e:  # noqa: BLE001
        # Internal failure (e.g. disk write) — not the pack's fault; 500 so it
        # isn't mislabeled to the admin as "pack rejected".
        raise ApiError("content_pack_apply_failed", 500, reason=e)
    audit.fire_and_forget(audit.write_event(
        "content_apply", user=user, extra={"version": st.get("active_version"), "source": "offline"}
    ))
    return st


@app.post("/api/admin/content/rollback/{version}")
async def content_rollback_endpoint(version: str, request: Request):
    require_admin(request)
    user = current_user(request)
    actor = ((user or {}).get("username") if user else None) or "admin"
    try:
        st = content_store.rollback(version, actor=actor)
    except SignedTokenError as e:
        # Version not in archive / anti-rollback — a client problem.
        raise ApiError("rollback_failed", reason=e)
    except Exception as e:  # noqa: BLE001
        raise ApiError("rollback_server_error", 500, reason=e)
    audit.fire_and_forget(audit.write_event(
        "content_rollback", user=user, extra={"version": version}
    ))
    return st


# ─────────────────────── /api/admin/release (image/artifact updates) ───────────────────────
# Online image delivery (P3). The gateway finds a newer signed release on GitHub
# (daily, and again on download); an auditor triggers the download, which
# verifies the signed manifest + every artifact sha256 and stages them (install
# is rst-update.sh).


@app.get("/api/admin/release/status")
async def release_status_endpoint(request: Request):
    require_admin(request)
    st = release_store.status()
    # The newer release the last GitHub check found.
    st["available"] = ls.get_available_release()
    # 「已是最新」只有在真的问过更新源之后才成立。一次都没查成功过的网关
    # 根本没和更新源通过话 —— 冷装机第一天就显示「已是最新」是误导。
    st["checked"] = ls.release_checked()
    st["check_disabled"] = not ls.update_check_enabled()
    # Notes for every version between this one and the newest release that is
    # either staged or on offer, newest first. A staged pointer can still name
    # the version now running (after an install) or an older one than the offer.
    available = st["available"] or {}
    running = release_notes.ver_key(release_store.APP_VERSION)
    newer = [v for v in (st.get("staged_version"), available.get("version"))
             if release_notes.valid_version(v) and release_notes.ver_key(v) > running]
    target = max(newer, key=release_notes.ver_key) if newer else None
    st["upgrade_notes"] = None
    if target:
        extra = list(st.get("release_notes") or []) + \
            release_notes.from_manifest(available.get("release_notes"))
        st["upgrade_notes"] = {
            "from": release_store.APP_VERSION, "to": target,
            "entries": release_notes.between(release_store.APP_VERSION, target, extra),
        }
    st.pop("release_notes", None)
    if isinstance(st["available"], dict):
        st["available"] = {k: v for k, v in st["available"].items() if k != "release_notes"}
    return st


@app.get("/api/admin/release/history")
async def release_history_endpoint(request: Request):
    """更新记录: the last three updates the host scripts recorded."""
    require_admin(request)
    staged = release_store.status().get("release_notes") or []
    return release_notes.history_view(release_store.APP_VERSION, staged)


@app.get("/api/admin/release/notice")
async def release_notice_endpoint(request: Request):
    """The one-time 「已从 X 更新到 Y」 notice, until an admin dismisses it."""
    require_admin(request)
    return {"notice": release_notes.notice(release_store.APP_VERSION)}


@app.post("/api/admin/release/notice/ack")
async def release_notice_ack_endpoint(req: dict, request: Request):
    require_admin(request)
    notice_id = req.get("id") if isinstance(req, dict) else None
    current = release_notes.notice(release_store.APP_VERSION)
    if current and notice_id == current["id"]:
        user = current_user(request)
        name = (user or {}).get("username") or (user or {}).get("email") or ""
        release_notes.ack_notice(notice_id, str(name))
        audit.fire_and_forget(audit.write_event(
            "release_notice_ack", user=user, extra={"version": current["to"]}))
    return {"ok": True}


@app.post("/api/admin/release/download")
async def release_download_endpoint(request: Request):
    require_admin(request)
    if not ls.update_check_enabled():
        raise ApiError("update_check_disabled", 409)
    release = await ls.check_for_update()
    if not release:
        raise ApiError("no_release_to_download")
    user = current_user(request)
    try:
        st = await asyncio.to_thread(
            lambda: release_store.download_and_stage(
                release, on_verify_failed=ls.report_release_verify_failed))
    except release_store.ReleaseError as e:
        # Manifest rejected / sha mismatch / disk / updater-too-old — the
        # download failed cleanly and nothing was installed.
        raise ApiError("release_download_failed", reason=e)
    except Exception as e:  # noqa: BLE001
        raise ApiError("release_download_server_error", 500, reason=e)
    audit.fire_and_forget(audit.write_event(
        "release_staged", user=user, extra={"version": st.get("staged_version")}
    ))
    return st


# ─────────────────────────── /api/settings (Round 5) ───────────────────────────


@app.get("/api/settings")
async def get_settings(request: Request):
    """Effective gateway settings; sensitive values masked.

    读也要管理员。POST 早就有 require_admin，GET 一直没有 —— 于是「管理员才能
    写的配置，只读角色能读」。里面有 audit.webhook_url 这类对 Slack / 飞书 /
    企业微信来说 URL 本身即凭据的值，以及 ES 的地址和用户名。
    """
    require_admin(request)
    return {"settings": gw_settings.snapshot(mask_sensitive=True)}


@app.post("/api/settings")
async def save_settings(req: dict, request: Request):
    """Save settings → write yaml → patch os.environ → reset modules.

    Requires admin auth (RST_ADMIN_TOKEN or localhost in dev mode) — these
    settings (audit sinks, masking mode, index whitelist) are security-
    sensitive and shouldn't be reachable from arbitrary network clients.

    Body shape: flat keys (audit.enabled) or nested ({audit: {enabled: true}}).
    Sensitive sentinel values <set · N chars> are ignored.
    """
    require_admin(request)
    if not isinstance(req, dict) or not req:
        raise ApiError("body_empty")

    # Audited BEFORE the change, not after, and that ordering is the point:
    # audit.enabled and audit.webhook_url are themselves settings, so a save
    # that switches auditing off would have nowhere to report itself once it
    # had been applied. Writing first means the disable is recorded by the sink
    # it disables. Key NAMES only — the values include secrets.
    keys = gw_settings.changed_keys(req)
    user = current_user(request)
    await audit.write_event("settings.save", user=user, extra={"keys": keys})
    try:
        new_state = gw_settings.save(req)
    except ApiError:
        raise
    except ValueError as e:
        await audit.write_event(
            "settings.save", user=user, outcome="fail", error=str(e), extra={"keys": keys}
        )
        raise ApiError("invalid_request", reason=e)
    except Exception as e:  # noqa: BLE001
        await audit.write_event(
            "settings.save", user=user, outcome="fail", error=str(e), extra={"keys": keys}
        )
        raise ApiError("save_failed", 500, reason=e)

    # Re-pointing at another Console invalidates the cached catalogues.
    if any(k.startswith("qradar.") or k == "log_source_whitelist" for k in keys):
        from . import log_sources
        log_sources.reset()
    return {"settings": new_state}


@app.post("/api/settings/qradar/test")
async def test_qradar_connection(req: dict, request: Request):
    """Dial a candidate QRadar Console without saving anything.

    The settings UI calls this before POST /api/settings. Blank / omitted
    fields fall back to what is configured now, and the `<set · N chars>`
    sentinel means "keep the stored token" — so an admin can re-test an existing
    connection without retyping it. Admin-only even though nothing is persisted:
    the stored-token fallback plus a caller-chosen `url` would otherwise let an
    analyst send the Console's SEC token to a host they control.
    """
    require_admin(request)
    if not isinstance(req, dict):
        raise ApiError("body_empty")

    def _opt(key: str) -> str | None:
        v = req.get(key)
        if not isinstance(v, str) or not v.strip():
            return None
        return v.strip()

    def _sentinel(v: str | None) -> bool:
        return bool(v) and v.startswith("<set ·") and v.endswith("chars>")

    def _field(key: str, saved: str) -> str:
        # Omitted → what is configured now. The masked placeholder → the stored
        # value. An explicit "" is what the admin typed: test THAT, so clearing
        # the field cannot report a connection that saving would delete.
        if key not in req:
            return saved
        v = _opt(key)
        return saved if _sentinel(v) else (v or "")

    def _fail(e: ApiError, status: int | None = None) -> dict:
        return {"ok": False, "status": status or e.status_code, "error": e.detail,
                "code": e.code, "params": e.params}

    url = _field("url", qradar_client.base_url())
    token = _field("token", os.environ.get("QRADAR_SEC_TOKEN", "").strip())
    if not url or not token:
        return _fail(ApiError("qradar_not_configured"), 400)
    stored_token = "token" not in req or _sentinel(_opt("token"))
    if stored_token and not gw_settings.same_origin(url, qradar_client.base_url()):
        return _fail(ApiError("secret_reentry_required", what="QRadar SEC token"), 400)
    verify = req.get("verify_certs")
    client = qradar_client.build_client(
        url, token, api_version=_opt("api_version"),
        verify=_opt("ca_cert") or (bool(verify) if isinstance(verify, bool) else None),
    )
    try:
        health = await client.health()
        # Which of the four API families this token may read. A token that can
        # see offenses but not Ariel makes a very confusing first day.
        perms: dict[str, bool] = {}
        for name, path in (
            ("ariel", "/api/ariel/databases"),
            ("offenses", "/api/siem/offense_types"),
            ("rules", "/api/analytics/rules"),
            ("log_sources", "/api/config/event_sources/log_source_management/log_source_types"),
        ):
            try:
                await client.get_range(path, 0, 0, timeout=8)
                perms[name] = True
            except Exception:  # noqa: BLE001
                perms[name] = False
        return {"ok": True, "version": health.get("version"), "build": health.get("build"),
                "latency_ms": health.get("latency_ms"), "permissions": perms}
    except Exception as e:  # noqa: BLE001
        return _fail(qradar_client.friendly_error(e))
    finally:
        await client.aclose()


# ─────────────────────────── Field Masking ───────────────────────────


@app.get("/api/masking/info")
async def masking_info():
    """Returns the active masking mode + the modes the current license can switch to."""
    return {
        "current_mode": field_masking.current_mode(),
        "available_modes": field_masking.available_modes(),
    }


# ─────────────────────────── Routers ───────────────────────────

app.include_router(query_router)
app.include_router(offense_router)
app.include_router(rules_router)
app.include_router(posture_router)
app.include_router(audit_router)
app.include_router(notify_router)


# ─────────────────────────── Static ───────────────────────────

# React + Geist UI. The legacy /static vanilla HTML was retired on 2026-04-30.
# Build with `cd app/frontend && npm run build`. SPA deep links fall back to
# index.html so /triage etc. don't 404 on refresh.
_dist = Path(__file__).parent.parent / "frontend" / "dist"
if _dist.is_dir():
    _assets = _dist / "assets"
    if _assets.is_dir():
        app.mount(
            "/v2/assets",
            StaticFiles(directory=str(_assets)),
            name="ui_assets",
        )

    @app.get("/", include_in_schema=False)
    async def _root_redirect():
        # Legacy "/" used to serve vanilla HTML; now redirect to the React app.
        from fastapi.responses import RedirectResponse
        return RedirectResponse(url="/v2/", status_code=307)

    # Accept HEAD as well — health probes, reverse proxies and curl -I expect it
    # and return 405 on a GET-only route, which broke a few real ops setups.
    @app.api_route("/v2", methods=["GET", "HEAD"], include_in_schema=False)
    async def _v2_root():
        return FileResponse(_dist / "index.html")

    # Resolved once: every request is checked for containment against this.
    _dist_root = _dist.resolve()

    @app.api_route("/v2/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    async def _v2_spa(path: str):
        """Serve a built SPA asset, else index.html for client-side routing.

        SECURITY: `path` is attacker-controlled and `_dist / path` alone is an
        arbitrary file read. Two distinct escapes, both confirmed against a
        running gateway before this guard existed:

          /v2/..%2f..%2f.env                → .env  (ES_PASSWORD, LLM_API_KEY)
          /v2//etc/passwd                   → no '..' needed at all: pathlib
                                              DISCARDS the left operand when the
                                              right one is absolute, so
                                              `_dist / "/etc/passwd"` is just
                                              `/etc/passwd`.

        Starlette percent-decodes the path param, so filtering the raw string
        for ".." is not enough either. Resolve, then require containment —
        that closes traversal, absolute-path replacement, and symlinks out of
        the tree in one check. This route is not under /api/, so the shared-
        secret middleware never sees it; the guard has to live here.
        """
        candidate = (_dist / path).resolve()
        if candidate.is_file() and candidate.is_relative_to(_dist_root):
            return FileResponse(candidate)
        return FileResponse(_dist / "index.html")

