# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Offense investigation: take an offense, gather its events from Ariel, ask LLM
for a SOC-style structured analysis (timeline, attack chain, MITRE mapping,
recommendations).
"""

import logging
import re
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta, timezone
from typing import Any

from . import feature_unlock, llm_reasoning, output_lang, qradar_client
from .field_masking import mask_offense, name_scope, real_values
from .llm import parse_json
from .llm_router import get_router
from .prompts import investigate_system_prompt, build_investigate_prompt

logger = logging.getLogger("rst.investigate")

# Optional per-stage progress callback for the SSE streaming endpoint. When None
# (the default non-streaming callers), every emit is a no-op — behaviour is
# unchanged. Event shape: {"type":"stage","key","label","status","detail"?}.
ProgressCb = Callable[[dict[str, Any]], Awaitable[None]] | None


# English stage names by key; callers pass the Chinese label (the frontend shows `label` as is).
_STAGE_EN = {
    "context": "Fetching offense events",
    "retrieve": "Gathering evidence",
    "analyze": "AI analysis",
}


async def emit_stage(
    progress: ProgressCb, key: str, label: str, status: str, detail: str | None = None
) -> None:
    """Push one pipeline-stage marker to the progress sink, if any. Best-effort:
    a failing sink (client gone) must never break the investigation itself."""
    if progress is None:
        return
    label = output_lang.t(label, _STAGE_EN.get(key, label))
    evt: dict[str, Any] = {"type": "stage", "key": key, "label": label, "status": status}
    if detail is not None:
        evt["detail"] = detail
    try:
        await progress(evt)
    except Exception as e:  # noqa: BLE001
        logger.debug("progress emit failed (%s); ignoring", e)


_VALID_SEVERITY = {"info", "low", "medium", "high", "critical"}
_VALID_CONFIDENCE = {"low", "medium", "high"}

# Heuristic — find a "subject" entity to query for related logs.


async def investigate_alert(
    alert: dict[str, Any], window_minutes: int = 30, progress: ProgressCb = None,
    reasoning: str | None = None,
) -> dict[str, Any]:
    """Investigate an offense: gather its events, call LLM, normalize output.

    `alert` is the unified alert shape (offenses/store.normalize) or a raw
    QRadar offense document. `progress`, when given, receives a stage marker
    between each pipeline step so the SSE endpoint can render a live checklist.
    """
    alert_src = alert.get("_source") if isinstance(alert, dict) and "_source" in alert else alert
    if not isinstance(alert_src, dict):
        alert_src = {}

    await emit_stage(progress, "context", "拉取 Offense 关联事件", "active")
    context = await _gather_context(alert_src, window_minutes)
    await emit_stage(progress, "context", "拉取 Offense 关联事件", "done",
                     output_lang.t(f"{len(context)} 条", f"{len(context)} events"))

    view = {k: v for k, v in alert_src.items() if k != "raw"}
    scope = name_scope()
    masked_alert, masked_context = mask_offense(view, context, CONTEXT_AQL, scope)

    user_prompt = build_investigate_prompt(masked_alert, masked_context)
    rag_used = 0
    await emit_stage(progress, "analyze", "AI 分析中", "active")
    system_prompt = investigate_system_prompt()

    raw = ""
    try:
        resp, _provider = await get_router().chat_completion(
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0,
            reasoning=llm_reasoning.from_request(reasoning, "high"),  # Offense 调查：付费引擎
        )
        if not resp.choices:
            raise ValueError("model returned no choices")
        raw = resp.choices[0].message.content or ""
        payload = parse_json(raw)
        result = _normalize(payload, len(context))
        result["degraded"] = False
        result = post_check(result, masked_context, masked_alert, context)
        result["real_values"] = real_values(result, [view, *context], scope)
    except Exception as e:  # noqa: BLE001
        logger.warning(
            "investigate LLM call/output failed (%s); raw output (first 1500 chars): %s",
            e, raw[:1500],
        )
        result = _degraded_result(len(context))
    result["rag_chunks_used"] = rag_used
    return result


# ponytail: the paid engine writes its FP veto in Chinese. Translate it here for English
# users; move the English text into premium/alert_investigation_core.py when next touched.
_VETO = re.compile(r"^【已否决】模型判 FP（(?P<reason>.*)），但存在冲突证据：(?P<ev>.*)$", re.S)
_VETO_BARE = re.compile(r"^【已否决】存在与 FP 冲突的证据：(?P<ev>.*)$", re.S)


def localize_fp_veto(result: dict[str, Any]) -> dict[str, Any]:
    if output_lang.current() != "en":
        return result
    reason = result.get("false_positive_reason") or ""
    if m := _VETO.match(reason):
        result["false_positive_reason"] = (
            f"[Overruled] The model called this a false positive ({m['reason']}), "
            f"but there is conflicting evidence: {m['ev']}")
    elif m := _VETO_BARE.match(reason):
        result["false_positive_reason"] = f"[Overruled] Evidence conflicts with a false positive: {m['ev']}"
    return result


def post_check(
    result: dict[str, Any], evidence: list[dict[str, Any]], offense: dict[str, Any] | None,
    unmasked: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Deterministic pass over a parsed verdict: overrule an FP call that has
    counter-evidence, and drop affected_assets the evidence never mentioned.
    Both live in the premium engine; the single-step and agentic paths and the
    incident report all call this. `unmasked` holds the same rows before masking:
    the guard decides on those (a masked user name cannot hide a keyword from it)
    and quotes the masked ones."""
    core = feature_unlock.load_premium("alert_investigation")
    result = localize_fp_veto(core["apply_fp_guard"](result, evidence, unmasked))
    result = core["verify_entities"](result, evidence, offense)
    if result.get("unverified_entities"):
        logger.info("investigate_unverified_entities", extra={
            "entities": [a.get("id") for a in result["unverified_entities"]][:10],
        })
    return result


def _degraded_result(context_count: int) -> dict[str, Any]:
    """Structurally-valid fallback when the LLM output can't be parsed.

    Mirrors `_normalize`'s shape so the frontend renders normally. Carries no
    raw model output — only a generic, user-facing explanation.
    """
    result = _normalize({}, context_count)
    result["degraded"] = True
    result["summary"] = "模型本次输出无法解析,未能生成调查结论。请重试,或换一条告警再试。"
    return result


def offense_id_of(alert_src: dict[str, Any]) -> int | None:
    for k in ("offense_id", "alert_id", "id"):
        v = alert_src.get(k)
        try:
            if v is not None and str(v).strip():
                return int(v)
        except (TypeError, ValueError):
            continue
    return None


# Longest window an offense's event search may cover. The offense dict and the
# window can both come from the request, and Ariel scans the whole range: a
# start_time of 0 searched from 1970.
MAX_PAD_MINUTES = 7 * 24 * 60
MAX_SPAN_MS = 31 * 24 * 3600 * 1000


def time_bounds_ms(alert_src: dict[str, Any], window_minutes: int) -> dict[str, int]:
    """START/STOP (epoch ms) around the offense's own lifetime — not `now`.
    An offense opened yesterday must pull yesterday's events. The span is capped
    at MAX_SPAN_MS, keeping the most recent part (the search is newest-first)."""
    window_minutes = max(1, min(int(window_minutes), MAX_PAD_MINUTES))
    start = alert_src.get("start_time") or (alert_src.get("raw") or {}).get("start_time")
    last = alert_src.get("last_updated_time") or (alert_src.get("raw") or {}).get("last_updated_time")
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    try:
        s = int(start)
    except (TypeError, ValueError):
        s = now_ms - window_minutes * 60_000
    try:
        e = int(last) if last else s
    except (TypeError, ValueError):
        e = s
    pad = window_minutes * 60_000
    stop = min(now_ms, max(e, s) + pad)
    return {"start_ms": max(0, s - pad, stop - MAX_SPAN_MS), "stop_ms": stop}


CONTEXT_AQL = (
    "SELECT DATEFORMAT(starttime,'yyyy-MM-dd HH:mm:ss') AS time, QIDNAME(qid) AS event, "
    "CATEGORYNAME(category) AS category, LOGSOURCENAME(logsourceid) AS log_source, "
    "sourceip, sourceport, destinationip, destinationport, username, eventcount, magnitude, "
    "UTF8(payload) AS payload FROM events WHERE INOFFENSE({oid}) "
    "ORDER BY starttime DESC LIMIT {n} START {start} STOP {stop}"
)


async def _gather_context(alert_src: dict[str, Any], window_minutes: int, top_n: int = 12) -> list[dict[str, Any]]:
    """Events that contributed to the offense (AQL INOFFENSE). Best-effort."""
    oid = offense_id_of(alert_src)
    if oid is None or not qradar_client.configured():
        return []
    b = time_bounds_ms(alert_src, window_minutes)
    aql = CONTEXT_AQL.format(oid=oid, n=top_n, start=b["start_ms"], stop=b["stop_ms"])
    try:
        res = await qradar_client.get_client().ariel_search(aql, max_rows=top_n, timeout_s=60)
    except Exception as e:  # noqa: BLE001
        logger.debug("offense context query failed: %s", e)
        return []
    rows = res.get("rows") or []
    for r in rows:
        p = r.get("payload")
        if isinstance(p, str) and len(p) > 600:
            r["payload"] = p[:600] + "…"
    return rows


def _get_nested(obj: dict[str, Any], path: str) -> Any:
    cur: Any = obj
    for p in path.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(p)
    return cur


_ISO_PREFIX = re.compile(
    # The offset must not be followed by `:dd`: in a range "21:05:36-21:05:47" the
    # "-21:05" is the second time, not a UTC-21:05 offset.
    r"^\s*(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2})?(\.\d+)?(Z|[+-]\d{2}:?\d{2}(?![:\d]))?)"
)
# What is left after the start time when the model wrote a range: just the end time.
_TIME_END = re.compile(r"(\d{4}-\d{2}-\d{2}[T ])?\d{2}:\d{2}(:\d{2})?(\.\d+)?(Z|[+-]\d{2}:?\d{2})?")


def _split_timeline_time(raw: object) -> tuple[str, str]:
    """(能当日期用的那一段, 剩下的说明文字)。

    认不出日期就整串当说明文字返回，时间留空 —— 空串 ES 收得下，非日期字符串收不下。
    """
    text = str(raw or "").strip()
    if not text:
        return "", ""
    m = _ISO_PREFIX.match(text)
    if not m:
        return "", _clip(text, 80)
    ts = m.group(1)
    rest = text[m.end():].strip(" \t~-–—>至到")
    return ts, _clip(rest, 80)


def _normalize(payload: dict[str, Any], context_count: int) -> dict[str, Any]:
    out: dict[str, Any] = {
        "summary": _clip(payload.get("summary"), 600),
        "alert_type": _clip(payload.get("alert_type") or "unknown", 80),
        "severity": "info",
        "is_likely_false_positive": bool(payload.get("is_likely_false_positive", False)),
        "false_positive_reason": _clip(payload.get("false_positive_reason") or "", 400),
        "fp_counter_evidence": [
            _clip(str(x), 200) for x in (payload.get("fp_counter_evidence") or [])
            if isinstance(payload.get("fp_counter_evidence"), list) and x is not None and str(x).strip()
        ][:12],
        "timeline": [],
        "attack_chain": [],
        "mitre_techniques": [],
        "affected_assets": [],
        "recommended_actions": [],
        "confidence": "medium",
        "context_count": context_count,
    }

    sev = payload.get("severity")
    if isinstance(sev, str) and sev in _VALID_SEVERITY:
        out["severity"] = sev
    conf = payload.get("confidence")
    if isinstance(conf, str) and conf in _VALID_CONFIDENCE:
        out["confidence"] = conf

    tl = payload.get("timeline")
    if isinstance(tl, list):
        for item in tl[:8]:
            if isinstance(item, dict):
                ts, extra = _split_timeline_time(item.get("time", ""))
                event = _clip(item.get("event", ""), 300)
                if extra and _TIME_END.fullmatch(extra):
                    # 「19:15:34 ~ 19:15:57」：结尾时间单独存，界面在时间那行显示成区间。
                    # 原来塞进事件文字成了「（19:15:57）12 次登录失败」，像两个时间打架。
                    same_day = extra.startswith(ts[:11]) and len(extra) > 11
                    out["timeline"].append({"time": ts, "time_end": extra[11:] if same_day else extra, "event": event})
                    continue
                if extra:
                    # 「23:49:17Z ~ 23:50:05Z」这种区间：前半截当时间，后半截并进
                    # 事件描述，免得为了让 ES 收下就把信息丢了。
                    event = _clip(f"（{extra}）{event}", 300)
                out["timeline"].append({"time": ts, "event": event})

    ac = payload.get("attack_chain")
    if isinstance(ac, list):
        for item in ac[:8]:
            if isinstance(item, dict):
                out["attack_chain"].append({
                    "phase": _clip(item.get("phase", ""), 80),
                    "evidence": _clip(item.get("evidence", ""), 400),
                })

    mt = payload.get("mitre_techniques")
    if isinstance(mt, list):
        for item in mt[:10]:
            if isinstance(item, dict):
                out["mitre_techniques"].append({
                    "id": _clip(item.get("id", ""), 20),
                    "name": _clip(item.get("name", ""), 80),
                    "evidence": _clip(item.get("evidence", ""), 300),
                })

    aa = payload.get("affected_assets")
    if isinstance(aa, list):
        for item in aa[:10]:
            if isinstance(item, dict):
                out["affected_assets"].append({
                    "type": _clip(item.get("type", ""), 20),
                    "id": _clip(item.get("id", ""), 200),
                })

    ra = payload.get("recommended_actions")
    if isinstance(ra, list):
        out["recommended_actions"] = [
            _clip(str(x), 300) for x in ra[:6] if x is not None and str(x).strip()
        ]

    return out


def _clip(s: Any, max_len: int) -> str:
    s = "" if s is None else str(s)
    if len(s) <= max_len:
        return s
    return s[: max_len - 1] + "…"
