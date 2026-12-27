# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Offenses — live feed, detail, analyst actions, batch triage, investigation,
incident report. QRadar counterpart of EAC's alerts_routes.py + the
triage/investigate routes that used to live in main.py.

Paths keep EAC's ``/api/alerts…`` prefix on purpose: the feed page, the triage
page and the investigation dialog are shared components across the product
series, and the unified alert shape they render is what offenses/store.py
produces.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from . import analysis_store, audit, docstore, feature_unlock, llm_cost, output_lang, qradar_client
from . import license_state as ls
from .api_errors import ApiError
from .auth import current_user, effective_role, require_admin
from .field_masking import label_user_columns
from .investigate import CONTEXT_AQL, investigate_alert, time_bounds_ms
from .offenses import broker, ingest, store
from .query_routes import conv_owner
from .schemas import IncidentReportRequest, InvestigateRequest, OffenseActionRequest, TriageBatchRequest
from .triage import triage_alerts
from .feature_unlock import FeatureLocked

logger = logging.getLogger("rst.offenses")
router = APIRouter(tags=["offenses"])
llm_post = llm_cost.marker(router)

_SSE_PING_SECONDS = 15.0


def _sse(payload: dict) -> bytes:
    return ("data: " + json.dumps(payload, ensure_ascii=False) + "\n\n").encode("utf-8")


def _require_writer(request: Request) -> None:
    if effective_role(request) == "viewer":
        raise ApiError("read_only", 403)


# ─────────────────────────── feed ───────────────────────────


@router.get("/api/alerts")
async def list_alerts(limit: int = 50, severity: str | None = None, before: str | None = None,
                      rule: str | None = None, since: str | None = None, until: str | None = None,
                      status: str | None = None) -> dict[str, Any]:
    return {"alerts": await store.list_alerts(limit=limit, severity=severity, before=before, rule=rule,
                                              since=since, until=until, status=status)}


@router.get("/api/alerts/stats")
async def alerts_stats(rule: str | None = None, since: str | None = None,
                       until: str | None = None) -> dict[str, Any]:
    try:
        return await store.stats(rule=rule, since=since, until=until)
    except Exception as e:  # noqa: BLE001
        logger.warning("alerts_stats_failed", extra={"error": str(e)})
        raise ApiError("alerts_aggregate_failed", 502, reason=e) from e


@router.get("/api/alerts/stream")
async def stream_alerts(request: Request) -> StreamingResponse:
    """SSE feed of newly ingested / updated offenses (unmasked — operator UI)."""
    async def event_gen():
        q = broker.subscribe()
        try:
            yield ": connected\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    alert = await asyncio.wait_for(q.get(), timeout=_SSE_PING_SECONDS)
                    yield f"data: {json.dumps(alert, ensure_ascii=False)}\n\n"
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
        finally:
            broker.unsubscribe(q)

    return StreamingResponse(event_gen(), media_type="text/event-stream", headers={
        "Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"})


@router.get("/api/alerts/ingest/status")
async def ingest_status() -> dict[str, Any]:
    return await ingest.status()


@router.post("/api/alerts/sync")
async def sync_now(request: Request) -> dict[str, Any]:
    """Run one ingest tick right now (the page's refresh button)."""
    _require_writer(request)
    try:
        n = await ingest.tick()
    except Exception as e:  # noqa: BLE001
        raise qradar_client.friendly_error(e)
    return {"new": n, **(await ingest.status())}


@router.post("/api/alerts/purge")
async def purge(request: Request, scope: str = "other") -> dict[str, Any]:
    """Drop locally stored offenses / ingest cursors / analyses. ``scope=other``
    removes rows from Consoles other than the configured one (URL changed, mock
    → production; legacy rows with no Console count as "other"); ``scope=all``
    wipes this Console too, next tick re-syncs from the lookback window."""
    require_admin(request)
    if scope not in ("other", "all"):
        raise ApiError("invalid_request", 400, reason="scope must be other|all")
    key = store.scope()
    sel = {"owner_not": key} if scope == "other" else {}
    removed = {
        "offense": await docstore.delete_where(store.KIND, **sel),
        "cursor": await docstore.delete_where(ingest.CURSOR_KIND, **sel),
        # analysis rows keep the Console in the doc (owner is the analyst).
        "analysis": await docstore.delete_where(
            analysis_store.KIND, **({"ne": {"console_key": key}} if scope == "other" else {})),
    }
    audit.fire_and_forget(audit.write_event(
        "offense_purge", index="offenses", user=current_user(request),
        extra={"scope": scope, "console_key": key, "removed": removed},
    ))
    return {"ok": True, "scope": scope, "console_key": key, "removed": removed}


@router.get("/api/alerts/closing-reasons")
async def closing_reasons() -> dict[str, Any]:
    try:
        return {"reasons": await qradar_client.get_client().closing_reasons()}
    except Exception as e:  # noqa: BLE001
        raise qradar_client.friendly_error(e)


# ─────────────────────────── detail + actions ───────────────────────────


async def _load(alert_id: str) -> dict[str, Any]:
    alert = await store.get_alert(alert_id)
    if alert is not None:
        return await ingest.repair_stored_subject(alert)
    if qradar_client.configured():
        # Not ingested (older than the lookback, or ingest off) — fetch live.
        try:
            raw = await qradar_client.get_client().get_offense(alert_id)
        except Exception as e:  # noqa: BLE001
            raise qradar_client.friendly_error(e)
        if raw is not None:
            alert = await ingest.normalize_live(raw)
    if alert is None:
        raise ApiError("alert_not_found", 404)
    return alert


@router.get("/api/alerts/{alert_id}/console-link")
async def alert_console_link(alert_id: str) -> dict[str, Any]:
    if not qradar_client.configured():
        raise ApiError("qradar_not_configured", 503)
    return {"url": qradar_client.console_offense_url(alert_id)}


@router.get("/api/alerts/{alert_id}/events")
async def alert_events(alert_id: str, limit: int = 50, window_minutes: int = 30) -> dict[str, Any]:
    """Events that contributed to the offense (AQL INOFFENSE), unmasked for the UI."""
    alert = await _load(alert_id)
    try:
        oid = int(alert_id)
    except (TypeError, ValueError):
        raise ApiError("alert_not_found", 404)  # offense ids are numeric; a non-numeric path segment is no offense
    b = time_bounds_ms(alert, window_minutes)
    aql = CONTEXT_AQL.format(oid=oid, n=max(1, min(limit, 500)), start=b["start_ms"], stop=b["stop_ms"])
    try:
        res = await qradar_client.get_client().ariel_search(aql, max_rows=limit)
    except Exception as e:  # noqa: BLE001
        raise qradar_client.friendly_error(e)
    return {**res, "aql": aql}


# Offense ids are numbers. Typed as int so nothing else (`..`, `?`, `#`) can
# reach the QRadar path these are formatted into.
@router.get("/api/alerts/{alert_id}/notes")
async def alert_notes(alert_id: int) -> dict[str, Any]:
    try:
        return {"notes": await qradar_client.get_client().offense_notes(alert_id)}
    except Exception as e:  # noqa: BLE001
        raise qradar_client.friendly_error(e)


@router.post("/api/alerts/{alert_id}/actions")
async def alert_actions(alert_id: int, req: OffenseActionRequest, request: Request) -> dict[str, Any]:
    """The three writes the product makes to QRadar, all analyst-initiated:
    add a note, close (needs closing_reason_id), assign / follow-up flag."""
    _require_writer(request)
    user = current_user(request)
    client = qradar_client.get_client()
    done: list[str] = []
    try:
        if req.note:
            who = (user or {}).get("username") or "copilot"
            await client.add_offense_note(alert_id, f"[RST Copilot · {who}] {req.note}")
            done.append("note")
        if req.assigned_to:
            await client.assign_offense(alert_id, req.assigned_to)
            done.append("assign")
        if req.follow_up is not None:
            await client.set_offense_follow_up(alert_id, req.follow_up)
            done.append("follow_up")
        if req.closing_reason_id is not None:
            await client.close_offense(alert_id, req.closing_reason_id)
            done.append("close")
        raw = await client.get_offense(alert_id)
    except Exception as e:  # noqa: BLE001
        err = qradar_client.friendly_error(e)
        # What did reach QRadar before the failure is still a change to the
        # Console, and it must be in the audit trail.
        audit.fire_and_forget(audit.write_event(
            "offense_action", index="offenses", user=user, outcome="failure",
            extra={"offense_id": alert_id, "actions": done, "closing_reason_id": req.closing_reason_id,
                   "error": err.code},
        ))
        raise ApiError("offense_update_failed", err.status_code, reason=err.detail)
    fresh = None
    if raw is not None:
        existing = await store.get_alert(str(alert_id))
        fresh = await ingest.normalize_live(raw)
        if existing:
            fresh["summary"] = existing.get("summary", "")
            fresh["ingested_at"] = existing.get("ingested_at")
            ingest.keep_resolved_labels(fresh, existing)
            await store.update_alert(fresh)
            broker.publish({**fresh, "raw": None, "event": "update"})
    audit.fire_and_forget(audit.write_event(
        "offense_action", index="offenses", user=user,
        extra={"offense_id": alert_id, "actions": done, "closing_reason_id": req.closing_reason_id},
    ))
    return {"ok": True, "actions": done, "alert": {k: v for k, v in (fresh or {}).items() if k != "raw"}}


@router.get("/api/alerts/{alert_id}")
async def get_alert(alert_id: str) -> dict[str, Any]:
    return await _load(alert_id)


# ─────────────────────────── investigation ───────────────────────────


async def _resolve_offense(req: InvestigateRequest | IncidentReportRequest) -> dict[str, Any]:
    if req.offense:
        return label_user_columns(req.offense)  # may be a row from the query page
    if req.offense_id is not None:
        return await _load(str(req.offense_id))
    raise ApiError("alert_empty")


def _record_investigation(request: Request, result: dict, user, agentic: bool, start: float) -> None:
    duration_ms = int((time.perf_counter() - start) * 1000)
    license_status = ls.get_state()["status"]
    audit.fire_and_forget(audit.write_event(
        "investigate_alert", index="offenses", user=user, license_status=license_status,
        duration_ms=duration_ms,
        extra={"agentic": agentic, "alert_type": result.get("alert_type"), "severity": result.get("severity"),
               "is_likely_fp": result.get("is_likely_false_positive"), "context_count": result.get("context_count"),
               "techniques": len(result.get("mitre_techniques") or [])},
    ))
    audit.fire_and_forget(analysis_store.record("investigation", result, owner=conv_owner(request)))


def _agentic_module():
    """The multi-round engine, or None when it is switched off, not in this
    build (open source) or not licensed: multi-round investigation is
    Enterprise, and without it the single-step investigation answers, never a 403."""
    ee = feature_unlock.load_ee("agentic_investigate")
    if ee is None or not ee.agentic_enabled():
        return None
    return ee if ls.premium_entitled("agentic_investigation") else None


@llm_post("/api/investigate-alert", rpm_env="RST_RATELIMIT_INVESTIGATE", rpm=30.0)
async def investigate_alert_endpoint(req: InvestigateRequest, request: Request):
    offense = await _resolve_offense(req)
    user = current_user(request)
    start = time.perf_counter()
    agentic = _agentic_module()
    try:
        if agentic:
            result = await agentic.agentic_investigate_alert(
                offense, window_minutes=req.window_minutes, reasoning=req.reasoning)
        else:
            result = await investigate_alert(
                offense, window_minutes=req.window_minutes, reasoning=req.reasoning)
    except FeatureLocked:
        raise
    except Exception as e:  # noqa: BLE001
        raise ApiError("investigation_failed", 500, reason=e)
    _record_investigation(request, result, user, agentic is not None, start)
    return result


@llm_post("/api/investigate-alert/stream")
async def investigate_alert_stream(req: InvestigateRequest, request: Request):
    offense = await _resolve_offense(req)
    user = current_user(request)
    start = time.perf_counter()
    agentic = _agentic_module()
    queue: asyncio.Queue = asyncio.Queue()

    async def _progress(evt: dict) -> None:
        await queue.put(evt)

    async def _run() -> None:
        try:
            if agentic:
                result = await agentic.agentic_investigate_alert(
                    offense, window_minutes=req.window_minutes, progress=_progress,
                    reasoning=req.reasoning)
            else:
                result = await investigate_alert(
                    offense, window_minutes=req.window_minutes, progress=_progress,
                    reasoning=req.reasoning)
        except Exception as e:  # noqa: BLE001
            logger.exception("investigate_stream_failed", extra={"offense_id": req.offense_id})
            err = e if isinstance(e, ApiError) else ApiError("investigation_failed", 500, reason=e)
            await queue.put({"type": "error", "message": str(err.detail), "code": err.code, "params": err.params})
            return
        _record_investigation(request, result, user, agentic is not None, start)
        await queue.put({"type": "result", "result": result})

    async def event_stream():
        task = asyncio.create_task(_run())
        try:
            yield b": connected\n\n"
            while True:
                try:
                    evt = await asyncio.wait_for(queue.get(), timeout=15.0)
                except asyncio.TimeoutError:
                    if await request.is_disconnected():
                        break
                    yield b": ping\n\n"
                    continue
                yield _sse(evt)
                if evt.get("type") in ("result", "error"):
                    break
        finally:
            if not task.done():
                task.cancel()

    return StreamingResponse(event_stream(), media_type="text/event-stream", headers={
        "Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no", "Connection": "keep-alive"})


@router.post("/api/investigate-alert/notify")
async def investigate_alert_notify(request: Request):
    body = await request.json()
    inv = body.get("investigation") if isinstance(body, dict) else None
    if not isinstance(inv, dict) or not inv:
        raise ApiError("investigation_empty")
    assets = inv.get("affected_assets") or []
    subj_field = subj_value = None
    if assets and isinstance(assets[0], dict):
        subj_field = assets[0].get("type")
        subj_value = assets[0].get("id")
    actions = inv.get("recommended_actions") or []
    alert = {
        "severity": inv.get("severity", "info"),
        "rule_name": inv.get("alert_type") or output_lang.t("调查结论", "Investigation findings"),
        "attack_intent": inv.get("alert_type"),
        "subject_field": subj_field,
        "subject_value": subj_value,
        "recommendation": actions[0] if actions else inv.get("summary"),
    }
    from .notify import outbox
    try:
        n = await outbox.dispatch_alert(alert, f"investigate:{int(time.time() * 1000)}")
    except Exception as e:  # noqa: BLE001
        raise ApiError("push_failed", 500, reason=e)
    return {"dispatched": n}


# ─────────────────────────── triage ───────────────────────────


@llm_post("/api/triage/batch", rpm_env="RST_RATELIMIT_TRIAGE_BATCH", rpm=6.0)
async def triage_batch_endpoint(req: TriageBatchRequest, request: Request):
    user = current_user(request)
    start = time.perf_counter()
    try:
        result = await triage_alerts(
            req.offenses, window_minutes=req.window_minutes, max_alerts=req.max_offenses,
            max_clusters_to_llm=req.max_clusters_to_llm, reasoning=req.reasoning,
        )
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001
        msg = str(e)
        if "timed out" in msg.lower() or "timeout" in msg.lower():
            raise ApiError("llm_timeout", 504, reason=msg)
        raise ApiError("triage_failed", 500, reason=e)
    duration_ms = int((time.perf_counter() - start) * 1000)
    audit.fire_and_forget(audit.write_event(
        "triage_batch", index="offenses", user=user, license_status=ls.get_state()["status"],
        duration_ms=duration_ms,
        extra={"total_alerts": result.get("total_alerts"), "total_clusters": result.get("total_clusters"),
               "scored_clusters": result.get("scored_clusters"), "truncated": result.get("truncated")},
    ))
    audit.fire_and_forget(analysis_store.record("triage", result, owner=conv_owner(request)))
    return result


@router.post("/api/triage/escalate")
async def triage_escalate(request: Request):
    body = await request.json()
    cluster = body.get("cluster") if isinstance(body, dict) else None
    if not isinstance(cluster, dict) or not cluster:
        raise ApiError("cluster_empty")
    intent = cluster.get("attack_intent") or cluster.get("rule_id") or output_lang.t("Offense 聚类", "Offense cluster")
    rank = cluster.get("priority_rank")
    count = cluster.get("count")
    alert = {
        "severity": cluster.get("severity", "info"),
        "rule_name": (
            output_lang.t(f"[升级 #{rank}] {intent}", f"[Escalated #{rank}] {intent}") if rank is not None
            else output_lang.t(f"[升级] {intent}", f"[Escalated] {intent}")
        ),
        "attack_intent": cluster.get("attack_intent"),
        "subject_field": cluster.get("subject_field"),
        "subject_value": cluster.get("subject_value"),
        "recommendation": cluster.get("recommendation")
        or (
            output_lang.t(f"{count} 个 Offense，已由分析员升级，请值班跟进。",
                          f"{count} offenses escalated by an analyst. On-call, please follow up.") if count
            else output_lang.t("已由分析员升级，请值班跟进。", "Escalated by an analyst. On-call, please follow up.")
        ),
    }
    from .notify import outbox
    try:
        n = await outbox.dispatch_alert(alert, f"escalate:{cluster.get('cluster_id') or 'x'}:{int(time.time() * 1000)}")
    except Exception as e:  # noqa: BLE001
        raise ApiError("push_failed", 500, reason=e)
    return {"dispatched": n}


# ─────────────────────────── incident report ───────────────────────────


@llm_post("/api/report/incident", rpm_env="RST_RATELIMIT_REPORT_INCIDENT", rpm=6.0)
async def incident_report_endpoint(req: IncidentReportRequest, request: Request):
    if req.offense is None and req.offense_id is None and req.investigation is None:
        raise ApiError("incident_input_required")
    # Enterprise; absent from the open source build.
    ee = feature_unlock.load_ee("incident_report")
    if ee is None or not ls.premium_entitled("incident_report"):
        raise ApiError("incident_report_needs_enterprise", 403)
    user = current_user(request)
    start = time.perf_counter()
    try:
        result = await ee.generate_incident_report(
            alert=req.offense, alert_id=req.offense_id, investigation=req.investigation,
            window_minutes=req.window_minutes, include_evidence=req.include_evidence,
            evidence_limit=req.evidence_limit,
        )
    except (ApiError, FeatureLocked):
        raise
    except ValueError as e:
        raise ApiError("invalid_request", reason=e)
    except Exception as e:  # noqa: BLE001
        raise ApiError("incident_report_failed", 500, reason=e)
    duration_ms = int((time.perf_counter() - start) * 1000)
    inv = result.get("investigation") or {}
    audit.fire_and_forget(audit.write_event(
        "incident_report", index="offenses", user=user, license_status=ls.get_state()["status"],
        duration_ms=duration_ms,
        extra={"offense_id": req.offense_id, "alert_type": inv.get("alert_type"), "severity": inv.get("severity"),
               "evidence_count": result.get("evidence_count"), "markdown_chars": len(result.get("markdown") or "")},
    ))
    return result
