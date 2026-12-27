# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Audit log — best-effort write of every gateway action to the gateway's own
SQLite docstore (kind=``audit``). Enabled by default; the admin can turn it
off with ``RST_AUDIT_ENABLED=false``.

Schema (one document per action):
    {
      "@timestamp": "2026-...",
      "action": "generate|execute|explain_log|investigate_alert|field_dict|console_link|feedback",
      "user": {"username": "...", "roles": [...]} | null,   ← from plugin proxy header
      "source_ip": "203.0.113.7" | absent,                  ← client IP (who/where)
      "index": "SELECT sourceip, magnitude FROM events LAST 24 HOURS",
      "license_status": "valid|expiring|...",
      "prompt_version": "v3-2026-04-30" | null,
      "duration_ms": 1234,
      "outcome": "success|fail",
      "error": "..."  (if outcome=fail),
      "extra": {...}   (action-specific fields, e.g. confidence / hits)
    }

The writer is a fire-and-forget asyncio task — never raises into the user's
request path. Audit failure is logged at WARN level only.
"""

import asyncio
import contextvars
import logging
import os
from datetime import datetime, timezone
from typing import Any

from . import docstore, feature_unlock

logger = logging.getLogger("rst.audit")

KIND = "audit"

# Request source IP — set per-request by the gateway's outermost middleware and
# read by `write_event`. A ContextVar is task-safe: `asyncio.create_task` (used
# by `fire_and_forget`) copies the current context, so the audit task sees the
# IP of the request that scheduled it.
_request_ip: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "rst_audit_request_ip", default=None
)


def set_request_ip(ip: str | None) -> None:
    """Record the current request's client IP for inclusion in audit events."""
    _request_ip.set(ip or None)

# Lazily-initialized list of optional fan-out sinks (syslog/webhook).
# Built on first ``write_event`` call from env vars. ``reset_sinks()`` clears
# it so config reloads / tests can rebuild from a fresh env.
_sinks: list[Any] | None = None


def _get_sinks() -> list[Any]:
    """Forwarding to an external SIEM is ``ee/audit_sinks.py``; without it there are
    no sinks and the local record is all there is."""
    global _sinks
    if _sinks is None:
        ee = feature_unlock.load_ee("audit_sinks")
        _sinks = ee.load_sinks_from_env() if ee is not None else []
    return _sinks


def reset_sinks() -> None:
    """Clear the cached sink list so the next ``write_event`` rebuilds it.

    Used by tests and any future config-reload path.
    """
    global _sinks
    _sinks = None


def _enabled() -> bool:
    # `or`, not a get() default: compose passes `RST_AUDIT_ENABLED=${...:-}`, so
    # "unset" arrives as an empty string and must still mean the default (on).
    return (os.environ.get("RST_AUDIT_ENABLED") or "true").strip().lower() in ("1", "true", "yes")


def is_enabled() -> bool:
    return _enabled()


def retention_days() -> int:
    try:
        return max(1, int(os.environ.get("RST_AUDIT_RETENTION_DAYS", "180")))
    except ValueError:
        return 180


async def purge_expired() -> int:
    """Drop events older than the retention window. Called from the lifespan sweeper."""
    import time
    return await docstore.delete_where(KIND, until=time.time() - retention_days() * 86400)


async def write_event(
    action: str,
    *,
    index: str | None = None,
    user: dict[str, Any] | None = None,
    license_status: str | None = None,
    prompt_version: str | None = None,
    duration_ms: int | None = None,
    outcome: str = "success",
    error: str | None = None,
    extra: dict[str, Any] | None = None,
) -> None:
    """Best-effort write. Never raises."""
    if not _enabled():
        return
    body: dict[str, Any] = {
        "@timestamp": datetime.now(timezone.utc).isoformat(),
        "action": action,
        "outcome": outcome,
    }
    if index is not None:
        body["index"] = index
    if user is not None:
        body["user"] = user
    if license_status is not None:
        body["license_status"] = license_status
    if prompt_version is not None:
        body["prompt_version"] = prompt_version
    if duration_ms is not None:
        body["duration_ms"] = duration_ms
    if error is not None:
        body["error"] = error[:1000]
    if extra:
        body["extra"] = extra
    src_ip = _request_ip.get()
    if src_ip:
        body["source_ip"] = src_ip

    import uuid
    doc_id: str | None = uuid.uuid4().hex
    body["id"] = doc_id
    try:
        owner = (user or {}).get("username") if isinstance(user, dict) else None
        await docstore.put(KIND, doc_id, body, owner=owner)
    except Exception as e:  # noqa: BLE001
        doc_id = None
        logger.warning("audit_write_failed", extra={"action": action, "error": str(e)})

    # Fan-out to optional sinks (syslog / webhook). Each sink
    # already swallows its own errors; ``return_exceptions=True`` is belt-and-
    # braces so a sink that *does* raise can't leak into the caller.
    sinks = _get_sinks()
    if sinks:
        try:
            results = await asyncio.gather(
                *(s.write(body) for s in sinks),
                return_exceptions=True,
            )
        except Exception as e:  # noqa: BLE001
            logger.warning(
                "audit_fanout_failed",
                extra={"action": action, "error": str(e)},
            )
        else:
            # 送不到的那些留个名字。本地那条记录才是本体，所以事件本身没丢 ——
            # 丢的是「转发到客户 SIEM」这一次投递，而如果没有任何痕迹，事后没人
            # 答得出「哪些没转出去」，也就无从重放。
            failed = [
                s.kind for s, ok in zip(sinks, results) if isinstance(ok, BaseException) or ok is False
            ]
            if failed:
                await _mark_forward_failed(doc_id, failed, action)


# Strong refs to in-flight audit tasks. asyncio keeps only a WEAK ref to a task,
# so without this a fire-and-forget write can be garbage-collected mid-flight
# and silently lost (see the CPython asyncio.create_task docs).
_pending_tasks: set[asyncio.Task] = set()


def fire_and_forget(coro: "asyncio.coroutines.Coroutine") -> None:
    """Schedule an audit write without awaiting. Use inside route handlers."""
    try:
        task = asyncio.create_task(coro)
    except RuntimeError:
        # No running loop (shouldn't happen in normal request handling).
        logger.warning("audit_no_running_loop")
        return
    _pending_tasks.add(task)
    task.add_done_callback(_pending_tasks.discard)


async def _mark_forward_failed(doc_id: str | None, kinds: list[str], action: str) -> None:
    """在审计记录上标出哪些转发目标没送到。只在转发失败时才多这一次写入。"""
    logger.warning(
        "audit_forward_failed", extra={"action": action, "sinks": ",".join(kinds)}
    )
    if not doc_id:
        return
    try:
        doc = await docstore.get(KIND, doc_id)
        if doc is not None:
            doc["forward_failed"] = kinds
            await docstore.put(KIND, doc_id, doc, owner=doc.get("user", {}).get("username") if isinstance(doc.get("user"), dict) else None)
    except Exception as e:  # noqa: BLE001
        logger.debug("audit_forward_mark_failed", extra={"error": str(e)})
