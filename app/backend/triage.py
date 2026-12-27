# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Offense batch triage: cluster open offenses by (rule, offense_source), ask
the LLM to score + rank + recommend per cluster, return a prioritized list.
"""

import asyncio
import json
import logging
import os
from typing import Any


from . import feature_unlock, llm_reasoning
from . import qradar_client
from .offenses import store as offense_store
from .field_masking import mask_doc, mask_subject, mask_text, name_scope
from .llm import parse_json
from .llm_router import get_router
from .prompts import triage_system_prompt, build_triage_prompt
from .api_errors import ApiError

logger = logging.getLogger("rst.triage")

FEATURE = "alert_triage"

# SEC-CC-1: the clustering, score merge, ranking and the scoring prompt are the
# sealed core (premium/alert_triage.sealed). This file is the open shell —
# fetch, mask, call the model, assemble the response.


def _llm_chunk_size() -> int:
    """每次送模型的聚类数。RST_TRIAGE_LLM_CHUNK,默认 4。"""
    try:
        return max(1, int(os.environ.get("RST_TRIAGE_LLM_CHUNK", "4")))
    except ValueError:
        return 4


def _llm_concurrency() -> int:
    """同时在飞的评分请求数。RST_TRIAGE_LLM_CONCURRENCY,默认 3。"""
    try:
        return max(1, int(os.environ.get("RST_TRIAGE_LLM_CONCURRENCY", "3")))
    except ValueError:
        return 3


def _core() -> dict:
    return feature_unlock.load_premium(FEATURE)


async def triage_alerts(
    alerts: list[dict[str, Any]] | None = None,
    *,
    window_minutes: int = 24 * 60,
    max_alerts: int = 100,
    max_clusters_to_llm: int = 30,
    reasoning: str | None = None,
) -> dict[str, Any]:
    """Triage a batch of offenses. Either pass `alerts` (unified alert shape)
    directly, or let it pull OPEN offenses from the store / QRadar for the window."""
    window_total: int | None = None
    if alerts is None:
        alerts, window_total = await _fetch_alerts(window_minutes, max_alerts)

    if not isinstance(alerts, list):
        raise ApiError("alerts_not_list")
    if len(alerts) > max_alerts:
        raise ApiError("too_many_alerts", n=len(alerts), cap=max_alerts)

    # Unlock BEFORE any ES or LLM spend: an unentitled host must fail here,
    # not after it has paid for the fetch.
    core = _core()
    clusters = core["cluster_alerts"](alerts)
    total_clusters = len(clusters)

    sorted_clusters = sorted(clusters, key=lambda c: c["count"], reverse=True)
    to_score = sorted_clusters[:max_clusters_to_llm]
    skipped = sorted_clusters[max_clusters_to_llm:]
    truncated = len(skipped) > 0

    sampled = len(alerts)
    total_alerts = window_total if window_total is not None else sampled
    alerts_truncated = total_alerts > sampled

    if not to_score:
        return {
            "total_alerts": total_alerts,
            "sampled_alerts": sampled,
            "alerts_truncated": alerts_truncated,
            "total_clusters": 0,
            "scored_clusters": 0,
            "truncated": False,
            "clusters": [],
            "rag_chunks_used": 0,
        }

    llm_input = [_cluster_to_llm_payload(c) for c in to_score]
    # 一次把 30 个聚类塞给模型,耗时随聚类数线性涨(冷启动实测 ark-code-latest
    # 约 30 s / 聚类,6 个就顶到 180 s 超时,重试三次 = 9 分钟后降级)。分成小批
    # 并发打,每一批都在超时以内;哪一批失败只降级哪一批。
    chunk_size = _llm_chunk_size()
    chunks = [llm_input[i:i + chunk_size] for i in range(0, len(llm_input), chunk_size)]
    sem = asyncio.Semaphore(_llm_concurrency())

    async def _score_chunk(chunk: list[dict[str, Any]]) -> tuple[dict[str, dict[str, Any]], int, str | None]:
        user_prompt = build_triage_prompt(chunk)
        rag_used = 0
        try:
            async with sem:
                resp, _provider = await get_router().chat_completion(
                    messages=[
                        {"role": "system", "content": triage_system_prompt()},
                        {"role": "user", "content": user_prompt},
                    ],
                    temperature=0,
                    # 告警分诊：固定 JSON 评分格式，low 够用（high 在 ark 上 100s+）；用户开关可覆盖
                    reasoning=llm_reasoning.from_request(reasoning, "low"),
                )
            raw = resp.choices[0].message.content or ""
            try:
                return core["index_llm_scores"](parse_json(raw)), rag_used, None
            except Exception as e:  # noqa: BLE001 — unparseable reply → this chunk degrades
                logger.warning(f"triage LLM JSON parse failed: {e}")
                return {}, rag_used, f"LLM 返回的内容无法解析为 JSON({str(e)[:120]})"
        except Exception as e:  # noqa: BLE001 — timeout / outage → this chunk degrades
            logger.warning(f"triage LLM call failed: {e}")
            msg = str(e)
            if "timed out" in msg.lower() or "timeout" in msg.lower():
                return {}, rag_used, "LLM 评分超时"
            return {}, rag_used, f"LLM 评分失败({msg[:120]})"

    # The LLM scoring step is best-effort: a timeout / outage / unparseable
    # reply must NOT discard the clustering work the analyst already paid for.
    # On failure we degrade to a volume-ranked list (severity unknown) plus a
    # `degraded` flag, so the operator still sees what's noisy and can retry.
    degraded_reason: str | None = None
    scored_by_id: dict[str, dict[str, Any]] = {}
    rag_used = 0
    failures: list[str] = []
    for scores, used, err in await asyncio.gather(*(_score_chunk(c) for c in chunks)):
        scored_by_id.update(scores)
        rag_used = max(rag_used, used)
        if err:
            failures.append(err)
    if failures:
        first = failures[0]
        if len(failures) == len(chunks):
            degraded_reason = f"{first}。以下为按告警数量排序的聚类(未含 AI 严重度/建议),可稍后重试评分。"
        else:
            degraded_reason = (
                f"{first}:{len(chunks)} 批评分里 {len(failures)} 批失败,那些聚类只按告警数量排序、"
                "未含 AI 严重度/建议,其余照常。可稍后重试。"
            )

    out_clusters = [core["merge_cluster"](c, scored_by_id.get(c["cluster_id"])) for c in to_score]
    out_clusters = core["renormalize_ranks"](out_clusters)
    out_clusters.sort(key=lambda c: c["priority_rank"])

    result: dict[str, Any] = {
        "total_alerts": total_alerts,
        # The clustering, severity split, FP estimate and ranking below describe
        # `sampled_alerts`, NOT total_alerts, whenever these differ.
        "sampled_alerts": sampled,
        "alerts_truncated": alerts_truncated,
        "total_clusters": total_clusters,
        "scored_clusters": len(scored_by_id),
        "truncated": truncated or alerts_truncated,
        "degraded": degraded_reason is not None,
        "clusters": out_clusters,
        # Surface KB influence (like explain/investigate do) so a different result
        # after a KB edit isn't mysterious — the ranking was RAG-augmented.
        "rag_chunks_used": rag_used,
    }
    if degraded_reason:
        result["degraded_reason"] = degraded_reason
    if truncated:
        result["skipped_clusters"] = [
            {"cluster_id": c["cluster_id"], "count": c["count"], "reason": "exceeded LLM batch cap"}
            for c in skipped
        ]
    return result


async def _fetch_alerts(window_minutes: int, max_alerts: int) -> tuple[list[dict[str, Any]], int]:
    """OPEN offenses started within the window, newest first.

    Reads our own store first (already normalized + summarized); when the
    store is empty (ingest off / cold start) falls back to QRadar directly.
    """
    import time
    since_ms = int((time.time() - window_minutes * 60) * 1000)
    rows = [a for a in await offense_store.open_alerts(limit=5000)
            if int(a.get("start_time") or 0) >= since_ms]
    if not rows and qradar_client.configured():
        try:
            raw = await qradar_client.get_client().list_offenses(
                filter_expr=f"status = OPEN and start_time > {since_ms}", sort="-start_time",
                start=0, end=max(0, min(max_alerts, 1000) - 1))
        except Exception as e:  # noqa: BLE001
            raise qradar_client.friendly_error(e)
        from .offenses import ingest as offense_ingest
        rows = [await offense_ingest.normalize_live(o) for o in raw if isinstance(o, dict)]
    rows.sort(key=lambda a: int(a.get("start_time") or 0), reverse=True)
    total = len(rows)
    sample = rows[:max_alerts]
    return [{"_id": a.get("alert_id"), "_source": a} for a in sample], total


def _cluster_to_llm_payload(cluster: dict[str, Any]) -> dict[str, Any]:
    latest = dict(cluster.get("_latest_src") or {})
    latest.pop("raw", None)  # the normalized view carries what the model needs
    scope = name_scope()
    if scope.is_user(str(cluster["subject_field"])):
        for name in cluster["_subjects"]:
            scope.add(str(name))
    masked = mask_doc(latest, scope=scope)
    sample_json = json.dumps(masked, ensure_ascii=False)[:1500]
    sf = cluster["subject_field"]
    others = sorted(s for s in cluster["_subjects"] if s != cluster["subject_value"])[:3]
    return {
        "cluster_id": cluster["cluster_id"],
        "count": cluster["count"],
        "rule_id": cluster["rule_id"],
        "rule_name": mask_text(cluster.get("rule_name") or "", scope=scope),  # may be the offense description
        "subject_field": sf,
        "subject_value": mask_subject(sf, cluster["subject_value"]),
        "sample_offense": sample_json,
        "other_subjects": [mask_subject(sf, s) for s in others],
    }
