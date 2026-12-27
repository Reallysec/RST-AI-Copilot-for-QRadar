# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Operational report generator (daily / weekly / monthly).

NOT `incident_report.py` — that one renders one alert's incident report
(`ee/incident_report.py`, `/api/report/incident`). This module and the `report_*` helpers around it are
the periodic one (`/api/reports/*`).

Aggregates audit events + license stats + LLM router health into a
structured Markdown report. Runs on demand — no scheduler in this
release. Customer admins can hit POST /api/reports/generate from the
UI; if they want recurring delivery they can wrap it in their own cron
(e.g., a small bash script that POSTs to the gateway and emails the
result).

Future: APScheduler + per-period Markdown archive in ES.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from . import audit
from . import docstore
from . import license_state as ls
from . import llm_router
from . import output_lang
from . import report_agg
from . import report_render
from . import qradar_client
from .api_errors import ApiError

logger = logging.getLogger("rst.reports")


KIND = "report"  # docstore kind of the archive the scheduler writes (ee/report_scheduler.py)

PERIODS = {
    # label is a (zh, en) pair, resolved with output_lang.t at generate time.
    "daily": (("过去 24 小时", "Last 24 hours"), timedelta(days=1)),
    "weekly": (("过去 7 天", "Last 7 days"), timedelta(days=7)),
    "monthly": (("过去 30 天", "Last 30 days"), timedelta(days=30)),
}


async def generate(period: str = "daily", *, include_health: bool = False,
                   end: datetime | None = None,
                   start: datetime | None = None) -> dict[str, Any]:
    """Aggregate one report over the ``period``-long window ending at ``end``.

    ``end`` defaults to now (the on-demand case). The scheduler passes an
    explicit past instant when it catches up a boundary it missed while the
    gateway was down — without it, a report filed under Tuesday would contain
    Thursday's data.

    ``start`` 给的是任意区间（界面上的自定义时间范围）。给了它，``period`` 只用来
    决定图表的分桶粒度 —— 一个跨三十天的窗口按分钟分桶，出来的是一张画不出来的图。
    """
    if period not in PERIODS:
        raise ValueError(f"unknown period '{period}'; expected daily / weekly / monthly")

    label_pair, delta = PERIODS[period]
    label = output_lang.t(*label_pair)
    # `generated_at` is always the real wall clock — a catch-up report was in
    # fact produced now, and both the archive seed and the list view sort on it.
    # Only the aggregation WINDOW moves back.
    now = datetime.now(timezone.utc)
    window_end = end.astimezone(timezone.utc) if end else now
    if start is not None:
        window_start = start.astimezone(timezone.utc)
        if window_start >= window_end:
            raise ApiError("start_after_end")
        # 自定义区间自己报自己的标签 —— 沿用「过去 24 小时」会把一份九月三号的
        # 报告说成是过去 24 小时的，归档和投递里都是这一行字。
        # 按产品时区写 —— UTC 的「01:00」在东八区客户眼里是早上九点。
        from . import settings as gw_settings
        tz = gw_settings.product_tz()
        label = f"{window_start.astimezone(tz):%Y-%m-%d %H:%M} → {window_end.astimezone(tz):%Y-%m-%d %H:%M}"
        # 分桶粒度按跨度选，不按 period 选。
        span = window_end - window_start
        period = "daily" if span <= timedelta(days=2) else "weekly" if span <= timedelta(days=10) else "monthly"
        start_dt = window_start
    else:
        start_dt = window_end - delta
    start = start_dt
    start_iso, end_iso = start.isoformat(), window_end.isoformat()

    alerts = await report_agg.alerts_aggregate(start_iso, end_iso, report_render.bucket_interval(period))
    alerts["top_entities"] = await report_agg.enrich_entities(alerts["top_entities"])
    analysis = await report_agg.analysis_activity(start.timestamp(), window_end.timestamp())
    log_source_health = await report_agg.log_source_health()
    audit_summary = await report_agg.audit_summary(start_iso, end_iso)

    license_state = ls.get_state()

    sev = {r["severity"]: r["count"] for r in alerts["severity"]}
    exec_kpi = {
        "alerts_total": alerts["total"],
        "high_critical": sev.get("critical", 0) + sev.get("high", 0),
        "entities": len(alerts["top_entities"]),
        "analyzed": analysis["total"],
    }

    ctx = {
        "label": label, "generated_at": now.isoformat(),
        "start_at": start_iso, "end_at": end_iso,
        "license_status": license_state.get("status"),
        "alerts": alerts, "analysis": analysis, "log_sources": log_source_health, "audit": audit_summary,
    }
    markdown = report_render.assemble_markdown(ctx)

    # Which sources returned placeholder zeros because their fetch failed. Each
    # source degrades independently so the report never 500s; without surfacing
    # it, those zeros are indistinguishable from a genuinely quiet period.
    degraded = report_agg.collect_degraded(ctx)
    if degraded:
        logger.warning("report_degraded", extra={
            "period": period, "sources": [d["source"] for d in degraded]})

    health: dict[str, Any] | None = None
    if include_health:
        health = await health_snapshot()

    result: dict[str, Any] = {
        "period": period, "label": label, "generated_at": now.isoformat(),
        "start_at": start_iso, "end_at": end_iso, "markdown": markdown,
        "summary": {
            "exec": exec_kpi, "alerts": alerts, "analysis": analysis,
            "log_sources": log_source_health, "audit": audit_summary,
        },
        "degraded": degraded,
        "license_status": license_state.get("status"),
    }
    if health is not None:
        result["health"] = health
    return result


async def list_archived(period: str | None, limit: int) -> list[dict]:
    """Recent persisted reports (newest first), optionally filtered by period.
    Pending claim placeholders are excluded."""
    eq = {"period": period} if period in PERIODS else None
    try:
        rows = await docstore.query(KIND, eq=eq, limit=max(1, min(limit, 200)) + 20)
    except Exception:  # noqa: BLE001
        return []
    return [r for r in rows if r.get("status") != "pending"][: max(1, min(limit, 200))]


async def health_snapshot() -> dict[str, Any]:
    """System-health posture for the 巡检 report — no LLM, all from in-process
    state: QRadar reachability, license, audit status, providers."""
    probe = await qradar_client.ping()
    lic = ls.get_state()
    providers = [
        {
            "id": p["id"],
            "enabled": p["enabled"],
            "total_calls": p.get("total_calls", 0),
            "total_failures": p.get("total_failures", 0),
            "last_error": (p.get("last_error") or "")[:80],
        }
        for p in llm_router.get_router().status().get("providers", [])
    ]
    return {
        "qradar_reachable": bool(probe.get("ok")),
        "qradar_version": probe.get("version"),
        "license_status": lic.get("status"),
        "license_type": lic.get("license_type"),
        "audit_enabled": audit.is_enabled(),
        "providers": providers,
    }
