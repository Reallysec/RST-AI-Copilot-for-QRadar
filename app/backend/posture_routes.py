# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Posture / platform health routes.

/api/platform/checkup        deterministic QRadar deployment check-up (rules only)
/api/platform/interpret      check-up + AI cross-check reading
/api/posture/log-sources     the posture page's log-source health card
"""

from __future__ import annotations

import logging
import time
from typing import Any

from fastapi import APIRouter, Request

from . import audit, llm_cost, log_sources
from . import license_state as ls
from .api_errors import ApiError
from .auth import current_user
from .platform_ops import checks
from .platform_ops import interpret as interpret_mod

logger = logging.getLogger("rst.posture")
router = APIRouter(tags=["posture"])
llm_post = llm_cost.marker(router)


@router.get("/api/platform/checkup")
async def platform_checkup(request: Request) -> dict[str, Any]:
    user = current_user(request)
    start = time.perf_counter()
    try:
        report = await checks.run_all()
    except Exception as e:  # noqa: BLE001
        logger.exception("platform_checkup_failed")
        raise ApiError("platform_checkup_failed", 500, reason=e)
    duration_ms = int((time.perf_counter() - start) * 1000)
    audit.fire_and_forget(audit.write_event(
        "platform_checkup", index=None, user=user, license_status=ls.get_state()["status"],
        duration_ms=duration_ms,
        extra={"verdict": report.get("verdict"), "counts": report.get("counts"),
               "checks": [c.get("id") for c in report.get("checks", [])]},
    ))
    return report


@llm_post("/api/platform/interpret", rpm_env="RST_RATELIMIT_PLATFORM_INTERPRET", rpm=30.0)
async def platform_interpret(request: Request) -> dict[str, Any]:
    user = current_user(request)
    start = time.perf_counter()
    try:
        report = await checks.run_all()
    except Exception as e:  # noqa: BLE001
        logger.exception("platform_interpret_checks_failed")
        raise ApiError("platform_checkup_failed", 500, reason=e)
    reading = await interpret_mod.interpret(report)
    duration_ms = int((time.perf_counter() - start) * 1000)
    audit.fire_and_forget(audit.write_event(
        "platform_interpret", index=None, user=user, license_status=ls.get_state()["status"],
        duration_ms=duration_ms,
        extra={"verdict": report.get("verdict"), "degraded": reading.get("degraded")},
    ))
    return {"report": report, "interpretation": reading}


@router.get("/api/posture/log-sources")
async def posture_log_sources(refresh: bool = False) -> dict[str, Any]:
    """Counts for the posture card: how many sources, how many silent / errored,
    total EPS. Whitelist-filtered like every other picker."""
    items = await log_sources.allowed(force=refresh)
    now_ms = time.time() * 1000
    stale_h = 6
    enabled = [i for i in items if i.get("enabled") and not i.get("internal")]
    errored = [i for i in enabled if str(i.get("status") or "").upper() in ("ERROR", "DISCONNECTED", "WARN", "WARNING")]
    silent = []
    for i in enabled:
        try:
            if (now_ms - float(i.get("last_event_time"))) / 3_600_000 >= stale_h:
                silent.append(i)
        except (TypeError, ValueError):
            continue
    eps = sum(float(i.get("average_eps") or 0) for i in enabled)
    by_type: dict[str, int] = {}
    for i in enabled:
        by_type[str(i.get("type") or "?")] = by_type.get(str(i.get("type") or "?"), 0) + 1
    top_types = sorted(by_type.items(), key=lambda kv: -kv[1])[:8]
    return {
        "total": len(items), "enabled": len(enabled), "errored": len(errored), "silent": len(silent),
        "silent_hours": stale_h, "eps": round(eps, 1),
        "by_type": [{"key": k, "count": v} for k, v in top_types],
        "problem": [{"name": i.get("name"), "status": i.get("status"), "last_event_time": i.get("last_event_time")}
                    for i in (errored + silent)[:20]],
    }
