# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Smart query — NL → AQL → Ariel → table. The QRadar counterpart of EAC's
/api/generate · /api/generate/stream · /api/execute · /api/explain-* routes.

Generation and execution are separate requests on purpose: the analyst sees the
AQL before it runs. Both paths funnel the statement through ``aql.prepare`` so
what the panel shows is exactly what Ariel executes.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from typing import Any

from fastapi import APIRouter, Request, Response
from fastapi.responses import StreamingResponse

from . import analysis_store, aql, audit, conversation, llm_cost, log_sources
from . import license_state as ls
from . import output_lang, qradar_client, response_cache, suggest_angles, user_state
from .api_errors import ApiError
from .auth import current_user
from .explain import explain_log, explain_result
from .llm import generate_aql, generate_aql_stream
from .prompts import prompt_version
from .schemas import (
    AppliedTimeWindow,
    ConsoleLinkRequest,
    ExecuteRequest,
    ExplainLogRequest,
    ExplainResultRequest,
    GenerateRequest,
    GenerateResponse,
    SuggestAnglesRequest,
)

logger = logging.getLogger("rst.query")
router = APIRouter()
llm_post = llm_cost.marker(router)

SOURCES = ("events", "flows")

# ─────────────────────────── helpers ───────────────────────────


def conv_owner(request: Request) -> str:
    return user_state.owner_for("history", current_user(request))


async def _load_prior_turns(conv_id: str | None, owner: str | None) -> tuple[list[dict], str | None]:
    if not conv_id:
        return [], None
    existing = await conversation.get(conv_id, owner=owner)
    if not existing:
        return [], None
    return conversation.turns_for_prompt(existing["turns"]), conv_id


def _check_source(source: str) -> str:
    s = (source or "events").strip().lower()
    if s not in SOURCES:
        raise ApiError("aql_bad_source", source=source)
    return s


_COLS: dict[str, tuple[float, list[dict[str, Any]]]] = {}
_COLS_TTL = float(os.environ.get("RST_ARIEL_SCHEMA_CACHE_S", "") or 900)

# Columns the prompt should always know about, even when the schema call fails
# (token without Ariel-admin rights on some Consoles). Descriptions are what the
# model reads; keep them short.
_FALLBACK_COLUMNS: dict[str, list[dict[str, Any]]] = {
    "events": [
        {"name": n, "description": d} for n, d in (
            ("starttime", "事件到达时间 epoch ms"), ("devicetime", "设备上报时间"), ("qid", "事件 ID，用 QIDNAME(qid)"),
            ("category", "低级类别，用 CATEGORYNAME(category)"), ("highlevelcategory", "高级类别"),
            ("logsourceid", "日志源，用 LOGSOURCENAME(logsourceid)"), ("devicetype", "日志源类型"),
            ("sourceip", "源 IP"), ("sourceport", "源端口"), ("destinationip", "目的 IP"), ("destinationport", "目的端口"),
            ("username", "用户名"), ("eventcount", "合并计数"), ("magnitude", "0-10"), ("severity", "0-10"),
            ("credibility", "0-10"), ("relevance", "0-10"), ("protocolid", "协议，用 PROTOCOLNAME"),
            ("payload", "原始报文，用 UTF8(payload)"), ("sourcemac", ""), ("destinationmac", ""),
            ("eventdirection", "L2L/L2R/R2L"), ("hasidentity", ""), ("domainid", ""), ("creeventlist", "触发规则，用 RULENAME"),
        )
    ],
    "flows": [
        {"name": n, "description": d} for n, d in (
            ("starttime", ""), ("firstpackettime", ""), ("lastpackettime", ""), ("sourceip", ""), ("destinationip", ""),
            ("sourceport", ""), ("destinationport", ""), ("protocolid", "用 PROTOCOLNAME"), ("applicationid", "用 APPLICATIONNAME"),
            ("sourcebytes", ""), ("destinationbytes", ""), ("sourcepackets", ""), ("destinationpackets", ""),
            ("flowsource", ""), ("flowdirection", ""), ("flowtype", ""), ("category", ""), ("qid", ""),
        )
    ],
}


async def ariel_columns(source: str) -> list[dict[str, Any]]:
    """Ariel column list for the prompt; cached, falls back to the built-in set."""
    now = time.time()
    hit = _COLS.get(source)
    if hit and now - hit[0] < _COLS_TTL:
        return hit[1]
    cols = _FALLBACK_COLUMNS.get(source, [])
    if qradar_client.configured():
        try:
            raw = await qradar_client.get_client().ariel_columns(source)
            known = {c["name"] for c in cols}
            merged = list(cols)
            for c in raw:
                if isinstance(c, dict) and c.get("name") and c["name"] not in known:
                    merged.append({"name": c["name"], "argument_type": c.get("argument_type"),
                                   "indexable": c.get("indexable")})
            cols = merged
            _COLS[source] = (now, cols)
        except Exception as e:  # noqa: BLE001
            logger.info("ariel_columns_failed", extra={"source": source, "error": str(e)[:200]})
    return cols


def _sse(payload: dict) -> bytes:
    return ("data: " + json.dumps(payload, ensure_ascii=False) + "\n\n").encode("utf-8")


def _window(aql_text: str | None, req_since: str | None, req_until: str | None,
            time_intent: dict | None) -> tuple[str | None, AppliedTimeWindow | None]:
    if aql_text is None:
        return None, None
    explicit = bool(time_intent and time_intent.get("explicit"))
    out, applied = aql.apply_window(aql_text, req_since, req_until, question_has_time=explicit)
    if explicit and applied.get("mode") == aql.MODE_QUESTION_WINS:
        applied["since"] = time_intent.get("since")
        applied["until"] = time_intent.get("until")
        applied["question_text"] = time_intent.get("text") or applied.get("question_text")
    return out, AppliedTimeWindow(**applied)


# ─────────────────────────── /api/sources ───────────────────────────


@router.get("/api/sources")
async def list_sources():
    """What the source picker shows: the two Ariel databases + the log sources
    the model may filter on."""
    ls_items = await log_sources.allowed()
    return {
        "sources": [{"name": s, "columns": len(await ariel_columns(s))} for s in SOURCES],
        "log_sources": ls_items,
        "whitelist": log_sources.patterns(),
    }


@router.get("/api/log-sources")
async def list_log_sources(refresh: bool = False):
    return {"log_sources": await log_sources.allowed(force=refresh), "whitelist": log_sources.patterns()}


# ─────────────────────────── /api/generate ───────────────────────────


async def _prompt_inputs(source: str) -> tuple[list[dict], list[str], list[str]]:
    columns = await ariel_columns(source)
    wl = log_sources.patterns()
    hints = await log_sources.allowed_names()
    return columns, (wl if wl else []), hints


@llm_post("/api/generate", rpm_env="RST_RATELIMIT_GENERATE", rpm=30.0, response_model=GenerateResponse)
async def generate(req: GenerateRequest, request: Request, response: Response):
    start = time.perf_counter()
    source = _check_source(req.source)
    owner = conv_owner(request)
    prior_turns, in_conv_id = await _load_prior_turns(req.conversation_id, owner)
    user = current_user(request)
    columns, wl, hints = await _prompt_inputs(source)

    cache_key = None
    cached = None
    if not prior_turns:
        cache_key = response_cache.make_key(
            "generate", req.question.strip(), source, response_cache.fingerprint(columns),
            response_cache.fingerprint(hints), prompt_version(), output_lang.current(),
        )
        cached = response_cache.get(cache_key)

    out_conv_id, turn_id = await conversation.open_turn(
        in_conv_id, {"question": req.question, "source": source}, owner=owner,
    )
    if cached is not None:
        aql_text, explanation, confidence, confidence_reason, time_intent = cached
        response.headers["X-Cache"] = "hit"
    else:
        try:
            aql_text, explanation, confidence, confidence_reason, time_intent = await generate_aql(
                req.question, source, columns, prior_turns=prior_turns,
                log_source_whitelist=wl, log_sources_hint=hints, reasoning=req.reasoning,
            )
        except Exception as e:
            await conversation.settle_turn(
                out_conv_id, turn_id, conversation.TURN_FAILED,
                {"error": {"code": "llm_generation_failed", "message": str(e)[:300]}}, owner=owner,
            )
            raise ApiError("llm_generation_failed", 500, reason=e)
        response.headers["X-Cache"] = "miss"
        if cache_key is not None and aql_text is not None:
            response_cache.set(cache_key, (aql_text, explanation, confidence, confidence_reason, time_intent))

    if aql_text is not None:
        try:
            aql_text = aql.validate(aql_text)
        except ApiError as e:
            await conversation.settle_turn(
                out_conv_id, turn_id, conversation.TURN_FAILED,
                {"error": {"code": "aql_validation_failed", "message": str(e)[:300]}}, owner=owner,
            )
            raise ApiError("aql_validation_failed", reason=e)

    aql_text, applied = _window(aql_text, req.since, req.until, time_intent)
    await conversation.settle_turn(
        out_conv_id, turn_id, conversation.TURN_DONE,
        {"aql": aql_text, "explanation": explanation}, owner=owner,
    )
    duration_ms = int((time.perf_counter() - start) * 1000)
    license_status = ls.get_state()["status"]
    audit.fire_and_forget(audit.write_event(
        "generate", index=source, user=user, license_status=license_status,
        prompt_version=prompt_version(), duration_ms=duration_ms,
        extra={"confidence": confidence, "aql_is_null": aql_text is None,
               "conversation_id": out_conv_id, "prior_turns_count": len(prior_turns)},
    ))
    return GenerateResponse(
        aql=aql_text, explanation=explanation, confidence=confidence,
        confidence_reason=confidence_reason, prompt_version=prompt_version(),
        conversation_id=out_conv_id, source=source, time_window=applied,
    )


def _stream_error(e: ApiError) -> dict:
    """SSE error frame with the same code / params a REST error body carries."""
    return {"type": "error", "message": str(e.detail), "code": e.code, "params": e.params}


@llm_post("/api/generate/stream")
async def generate_stream(req: GenerateRequest, request: Request):
    """SSE frames: meta → thinking*/chunk* → done | error."""
    start = time.perf_counter()
    source = _check_source(req.source)
    owner = conv_owner(request)
    prior_turns, in_conv_id = await _load_prior_turns(req.conversation_id, owner)
    user = current_user(request)
    columns, wl, hints = await _prompt_inputs(source)
    out_conv_id, turn_id = await conversation.open_turn(
        in_conv_id, {"question": req.question, "source": source}, owner=owner,
    )

    async def _settle(status: str, fields: dict | None = None) -> None:
        try:
            await asyncio.shield(conversation.settle_turn(out_conv_id, turn_id, status, fields, owner=owner))
        except asyncio.CancelledError:
            pass
        except Exception:  # noqa: BLE001
            logger.warning("conversation_settle_failed", exc_info=True)

    async def event_stream():
        settled = False
        yield _sse({"type": "meta", "conversation_id": out_conv_id,
                    "prompt_version": prompt_version(), "source": source})
        try:
            async for ev in generate_aql_stream(
                req.question, source, columns, prior_turns=prior_turns,
                log_source_whitelist=wl, log_sources_hint=hints, reasoning=req.reasoning,
            ):
                if ev["type"] == "done":
                    final_aql = ev.get("aql")
                    validation_error = None
                    if final_aql is not None:
                        try:
                            final_aql = aql.validate(final_aql)
                        except ApiError as ve:
                            validation_error = str(ve)
                    final_aql, applied = _window(final_aql, req.since, req.until, ev.get("time_intent"))
                    duration_ms = int((time.perf_counter() - start) * 1000)
                    if final_aql is not None and validation_error is None:
                        await _settle(conversation.TURN_DONE, {"aql": final_aql, "explanation": ev.get("explanation", "")})
                    else:
                        await _settle(conversation.TURN_FAILED, {"error": {
                            "code": "aql_validation_failed" if validation_error else "no_aql",
                            "message": validation_error or ev.get("explanation") or ""}})
                    settled = True
                    yield _sse({
                        "type": "done", "aql": final_aql,
                        "explanation": ev.get("explanation", ""),
                        "confidence": ev.get("confidence", "medium"),
                        "confidence_reason": ev.get("confidence_reason"),
                        "validation_error": validation_error,
                        "duration_ms": duration_ms,
                        "output_chars": ev.get("output_chars"),
                        "usage": ev.get("usage"),
                        "conversation_id": out_conv_id,
                        "time_window": applied.model_dump() if applied else None,
                    })
                    audit.fire_and_forget(audit.write_event(
                        "generate", index=source, user=user, license_status=ls.get_state()["status"],
                        prompt_version=prompt_version(), duration_ms=duration_ms,
                        outcome="success" if validation_error is None else "fail", error=validation_error,
                        extra={"confidence": ev.get("confidence"), "aql_is_null": final_aql is None,
                               "conversation_id": out_conv_id, "prior_turns_count": len(prior_turns),
                               "stream": True, "usage": ev.get("usage"), "output_chars": ev.get("output_chars")},
                    ))
                elif ev["type"] == "error":
                    # Every error frame carries a code, so the en UI can render
                    # it in English (apiErrorMessage); uncoded ones from the
                    # LLM layer are wrapped as llm_generation_failed.
                    if not ev.get("code"):
                        ev = _stream_error(ApiError("llm_generation_failed", 502, reason=ev.get("message") or ""))
                    await _settle(conversation.TURN_FAILED, {"error": {
                        "code": ev["code"],
                        "message": str(ev.get("message") or "")[:300]}})
                    settled = True
                    yield _sse(ev)
                else:
                    yield _sse(ev)
        except (GeneratorExit, asyncio.CancelledError):
            if not settled:
                await _settle(conversation.TURN_ABORTED)
                settled = True
            raise
        except Exception as e:  # noqa: BLE001
            frame = _stream_error(e if isinstance(e, ApiError) else ApiError("llm_generation_failed", 502, reason=e))
            await _settle(conversation.TURN_FAILED, {"error": {"code": frame["code"], "message": frame["message"][:300]}})
            settled = True
            yield _sse(frame)
        finally:
            if not settled:
                await _settle(conversation.TURN_ABORTED)

    return StreamingResponse(event_stream(), media_type="text/event-stream", headers={
        "Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no", "Connection": "keep-alive"})


# ─────────────────────────── /api/execute ───────────────────────────


@llm_post("/api/execute", quota=False, rpm_env="RST_RATELIMIT_EXECUTE", rpm=30.0)
async def execute(req: ExecuteRequest, request: Request):
    """Run one AQL statement. Response: {aql, columns, rows, total, truncated,
    took_ms, search_id, time_window}. Rows are masked per RST_MASKING_MODE only
    when they go to the model — the analyst sees real values here."""
    start = time.perf_counter()
    user = current_user(request)
    text, applied = aql.prepare(req.aql, rows=req.rows, since=req.since, until=req.until,
                                question_has_time=req.question_has_time)
    source = aql.source_of(text)
    try:
        result = await qradar_client.get_client().ariel_search(text, max_rows=req.rows)
    except Exception as e:  # noqa: BLE001
        raise qradar_client.friendly_error(e)
    duration_ms = int((time.perf_counter() - start) * 1000)
    audit.fire_and_forget(audit.write_event(
        "execute", index=source, user=user, duration_ms=duration_ms,
        extra={"aql_len": len(text), "rows": len(result["rows"]), "total": result["total"],
               "search_id": result["search_id"]},
    ))
    return {**result, "aql": result.get("aql", text), "source": source, "aggregate": aql.is_aggregate(text),
            "time_window": applied if applied.get("mode") else None}


@router.post("/api/console-link")
async def console_link(req: ConsoleLinkRequest):
    """Deep link into the Console's Log Activity with the AQL pre-filled."""
    text = aql.validate(req.aql)
    if not qradar_client.configured():
        raise ApiError("qradar_not_configured", 503)
    return {"url": qradar_client.console_aql_url(text)}


# ─────────────────────────── explain ───────────────────────────


@llm_post("/api/explain-log", rpm_env="RST_RATELIMIT_EXPLAIN_LOG", rpm=30.0)
async def explain_log_endpoint(req: ExplainLogRequest, request: Request):
    if not req.doc:
        raise ApiError("doc_empty")
    user = current_user(request)
    start = time.perf_counter()
    try:
        result = await explain_log(req.doc, req.source)
    except Exception as e:  # noqa: BLE001
        raise ApiError("explain_log_failed", 500, reason=e)
    duration_ms = int((time.perf_counter() - start) * 1000)
    audit.fire_and_forget(audit.write_event(
        "explain_log", index=req.source, user=user, license_status=ls.get_state()["status"],
        duration_ms=duration_ms,
        extra={"log_type": result.get("log_type"), "severity": result.get("severity"),
               "confidence": result.get("confidence")},
    ))
    return result


@llm_post("/api/explain-result", rpm_env="RST_RATELIMIT_EXPLAIN_RESULT", rpm=30.0)
async def explain_result_endpoint(req: ExplainResultRequest, request: Request):
    if not req.aql:
        raise ApiError("aql_empty")
    if not req.rows and not req.total:
        raise ApiError("nothing_to_explain")
    user = current_user(request)
    start = time.perf_counter()
    try:
        result = await explain_result(question=req.question, aql=req.aql, rows=req.rows,
                                      total=req.total, source=req.source)
    except Exception as e:  # noqa: BLE001
        raise ApiError("explain_result_failed", 500, reason=e)
    duration_ms = int((time.perf_counter() - start) * 1000)
    audit.fire_and_forget(analysis_store.record(
        "result_explain", {**result, "question": req.question, "aql": req.aql}, owner=conv_owner(request)))
    audit.fire_and_forget(audit.write_event(
        "explain_result", index=req.source, user=user, license_status=ls.get_state()["status"],
        duration_ms=duration_ms,
        extra={"severity": result.get("severity"), "confidence": result.get("confidence")},
    ))
    return result


@llm_post("/api/suggest-angles", rpm_env="RST_RATELIMIT_SUGGEST_ANGLES", rpm=30.0)
async def suggest_angles_endpoint(req: SuggestAnglesRequest):
    names = await log_sources.allowed_names(limit=30)

    async def event_stream():
        yield b": connected\n\n"
        try:
            async for text in suggest_angles.suggest(req.question, names, req.existing, req.lang):
                yield _sse({"type": "angle", "text": text})
            yield _sse({"type": "done"})
        except Exception as e:  # noqa: BLE001
            logger.warning("suggest_angles failed: %s", e)
            yield _sse({"type": "error", "message": ApiError("suggest_angles_failed", 500, reason=e).detail})

    return StreamingResponse(event_stream(), media_type="text/event-stream", headers={
        "Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no", "Connection": "keep-alive"})
