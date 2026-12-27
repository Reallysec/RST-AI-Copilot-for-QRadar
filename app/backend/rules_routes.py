# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Rule copilot routes: generate a rule design from NL, browse the Console's
existing rules and building blocks for context / duplicate checks."""

from __future__ import annotations

import logging
import time
from typing import Any

from fastapi import APIRouter, Request

from . import audit, llm_cost, qradar_client
from . import license_state as ls
from .api_errors import ApiError
from .auth import current_user
from .detection_rule import generate_detection_rule
from .query_routes import ariel_columns
from .schemas import DetectionRuleRequest

logger = logging.getLogger("rst.rules")
router = APIRouter(tags=["rules"])
llm_post = llm_cost.marker(router)

_RULES_CACHE: dict[str, Any] = {"at": 0.0, "items": []}
_RULES_TTL_S = 600.0


async def existing_rules(force: bool = False) -> list[dict[str, Any]]:
    if not force and _RULES_CACHE["items"] and time.time() - _RULES_CACHE["at"] < _RULES_TTL_S:
        return _RULES_CACHE["items"]
    if not qradar_client.configured():
        return []
    try:
        items = await qradar_client.get_client().list_rules(end=4999)
    except Exception as e:  # noqa: BLE001
        logger.info("rules_list_failed", extra={"error": str(e)[:200]})
        return _RULES_CACHE["items"]
    _RULES_CACHE.update(at=time.time(), items=[r for r in items if isinstance(r, dict)])
    return _RULES_CACHE["items"]


@router.get("/api/rules")
async def list_rules(q: str | None = None, enabled: bool | None = None, origin: str | None = None,
                     limit: int = 200, refresh: bool = False) -> dict[str, Any]:
    rows = await existing_rules(force=refresh)
    if q:
        needle = q.lower()
        rows = [r for r in rows if needle in str(r.get("name") or "").lower()]
    if enabled is not None:
        rows = [r for r in rows if bool(r.get("enabled")) == enabled]
    if origin:
        rows = [r for r in rows if str(r.get("origin") or "").upper() == origin.upper()]
    return {"total": len(rows), "rules": rows[: max(1, min(limit, 1000))]}


@router.get("/api/rules/building-blocks")
async def list_building_blocks() -> dict[str, Any]:
    try:
        return {"building_blocks": await qradar_client.get_client().list_building_blocks()}
    except Exception as e:  # noqa: BLE001
        raise qradar_client.friendly_error(e)


@router.get("/api/rules/{rule_id}")
async def get_rule(rule_id: int) -> dict[str, Any]:
    try:
        rule = await qradar_client.get_client().get_rule(rule_id)
    except Exception as e:  # noqa: BLE001
        raise qradar_client.friendly_error(e)
    if rule is None:
        raise ApiError("rule_not_found", 404, id=rule_id)
    return rule


@llm_post("/api/detection-rule/generate", rpm_env="RST_RATELIMIT_DETECTION_RULE", rpm=30.0)
async def detection_rule_generate(req: DetectionRuleRequest, request: Request):
    if not req.question or not req.question.strip():
        raise ApiError("question_empty")
    user = current_user(request)
    start = time.perf_counter()
    columns = await ariel_columns("events")
    names = [str(r.get("name")) for r in await existing_rules() if r.get("name") and r.get("enabled")]
    # 只给模型看最像的：按问题里的词粗筛，全量 1000+ 条会撑爆提示词。
    words = [w.lower() for w in req.question.replace(",", " ").split() if len(w) > 2]
    hinted = [n for n in names if any(w in n.lower() for w in words)][:60] or names[:30]
    try:
        result = await generate_detection_rule(
            req.question, columns, hinted, req.rule_type_hint, reasoning=req.reasoning)
    except ValueError as e:
        raise ApiError("detection_rule_rejected", 422, reason=e)
    except Exception as e:  # noqa: BLE001
        raise ApiError("detection_rule_failed", 500, reason=e)
    duration_ms = int((time.perf_counter() - start) * 1000)
    audit.fire_and_forget(audit.write_event(
        "detection_rule_generate", index="events", user=user, license_status=ls.get_state()["status"],
        prompt_version=None, duration_ms=duration_ms,
        extra={"rule_type": result.get("rule_type"), "confidence": result.get("confidence"),
               "refused": result.get("rule") is None},
    ))
    return result
