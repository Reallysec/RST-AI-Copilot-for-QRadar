# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Aggregations behind the operational report — offenses, analysis activity,
log-source health, audit. All from the gateway's own SQLite store (+ the
log-source catalogue); each source degrades independently so the report never
500s, and says so via ``degraded``.

ponytail: Python-side aggregation over ≤20k docs per window; move to SQL when
a deployment's offense volume proves that wrong.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from . import audit as audit_mod
from . import docstore, log_sources, output_lang
from .offenses import store as offense_store

logger = logging.getLogger("rst.report_agg")

SEV_ORDER = ["critical", "high", "medium", "low", "info"]
# (zh, en) pairs, resolved with output_lang.t when a report is rendered.
SOURCE_LABELS = {
    "alerts": ("Offense", "Offense"),
    "analysis": ("分析活动", "Analysis activity"),
    "log_sources": ("日志源", "Log sources"),
    "audit": ("审计", "Audit"),
}


def collect_degraded(ctx: dict) -> list[dict]:
    out = []
    for key, label in SOURCE_LABELS.items():
        src = ctx.get(key) or {}
        if isinstance(src, dict) and src.get("degraded"):
            out.append({"source": key, "label": output_lang.t(*label), "reason": src["degraded"]})
    return out


def _reason(e: Exception) -> str:
    return str(e)[:160]


def _iso_ts(v: str) -> float:
    d = datetime.fromisoformat(v.replace("Z", "+00:00"))
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()


def _interval_s(interval: str) -> int:
    n, unit = int(interval[:-1] or 1), interval[-1]
    return n * {"m": 60, "h": 3600, "d": 86400}[unit]


# ─────────────────────────── offenses ───────────────────────────


def _empty_alerts(degraded: str | None = None) -> dict:
    return {
        "total": 0, "timeline": [], "by_origin": {"poll": 0, "webhook": 0},
        "severity": [{"severity": s, "count": 0, "pct": 0.0} for s in SEV_ORDER],
        "top_rules": [], "top_entities": [], "by_status": {}, "degraded": degraded,
    }


async def alerts_aggregate(start_iso: str, end_iso: str, interval: str) -> dict:
    try:
        lo, hi = _iso_ts(start_iso), _iso_ts(end_iso)
        rows = await docstore.query(offense_store.KIND, owner=offense_store.scope(), since=lo, until=hi + 0.001, limit=20_000)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"alerts_aggregate failed: {e}")
        return _empty_alerts(_reason(e))

    step = _interval_s(interval)
    # 按天的桶对齐产品时区的零点（东八区不再出现「11/20 08:00」这样的刻度）。
    off = offense_store._tz_offset(lo)
    buckets = {t: 0 for t in offense_store.bucket_starts(lo, hi, step, off)}
    sev_raw: dict[str, int] = {}
    rules: dict[str, dict] = {}
    entities: dict[str, dict] = {}
    status: dict[str, int] = {}
    for r in rows:
        t = offense_store.bucket_floor(offense_store._ts(r), step, off)
        if t in buckets:
            buckets[t] += 1
        s = r.get("severity") or "info"
        sev_raw[s] = sev_raw.get(s, 0) + 1
        rn = r.get("rule_name") or "?"
        ru = rules.setdefault(rn, {"rule_name": rn, "count": 0, "_sev": {}})
        ru["count"] += 1
        ru["_sev"][s] = ru["_sev"].get(s, 0) + 1
        sv = r.get("subject_value") or ""
        if sv:
            en = entities.setdefault(sv, {"value": sv, "field": r.get("subject_field") or "", "count": 0})
            en["count"] += 1
        st = str(r.get("status") or "?")
        status[st] = status.get(st, 0) + 1

    total = len(rows)
    severity = []
    for s in SEV_ORDER:
        c = sev_raw.get(s, 0)
        severity.append({"severity": s, "count": c, "pct": round(c / total * 100, 1) if total else 0.0})
    top_rules = sorted(rules.values(), key=lambda x: -x["count"])[:10]
    for ru in top_rules:
        ru["severity"] = max(ru.pop("_sev").items(), key=lambda kv: kv[1])[0]
    top_entities = sorted(entities.values(), key=lambda x: -x["count"])[:10]
    return {
        "total": total,
        "timeline": [{"ts": datetime.fromtimestamp(t, tz=timezone.utc).isoformat(), "count": c}
                     for t, c in buckets.items()],
        "by_origin": {"poll": total, "webhook": 0},
        "severity": severity, "top_rules": top_rules, "top_entities": top_entities,
        "by_status": status, "degraded": None,
    }


async def enrich_entities(entities: list[dict]) -> list[dict]:
    """No asset ledger in v1; offenses already carry offense_source. Pass-through."""
    return entities


# ─────────────────────────── analysis ───────────────────────────


def _empty_analysis(degraded: str | None = None) -> dict:
    return {"total": 0, "by_kind": {"triage": 0, "investigation": 0},
            "high_ratio": 0.0, "top_topics": [], "degraded": degraded}


async def analysis_activity(start_epoch: float, end_epoch: float) -> dict:
    try:
        rows = await docstore.query("analysis", eq={"console_key": offense_store.scope()}, since=start_epoch, until=end_epoch + 0.001, limit=20_000)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"analysis_activity failed: {e}")
        return _empty_analysis(_reason(e))
    total = len(rows)
    by_kind = {"triage": 0, "investigation": 0}
    topics: dict[str, int] = {}
    high = 0
    for r in rows:
        k = r.get("kind")
        if k in by_kind:
            by_kind[k] += 1
        if r.get("severity") in ("high", "critical"):
            high += 1
        t = r.get("title")
        if t:
            topics[t] = topics.get(t, 0) + 1
    top_topics = [k for k, _ in sorted(topics.items(), key=lambda kv: -kv[1])[:5]]
    return {"total": total, "by_kind": by_kind, "high_ratio": round(high / total, 2) if total else 0.0,
            "top_topics": top_topics, "degraded": None}


# ─────────────────────────── log sources ───────────────────────────


def _empty_log_sources(degraded: str | None = None) -> dict:
    return {"total": 0, "enabled": 0, "errored": 0, "silent": 0, "eps": 0.0, "problem": [], "degraded": degraded}


async def log_source_health() -> dict:
    try:
        items = await log_sources.allowed()
    except Exception as e:  # noqa: BLE001
        return _empty_log_sources(_reason(e))
    if not items:
        return _empty_log_sources(output_lang.t(
            "未取到日志源目录（未配置 QRadar 或 Token 无权限）",
            "Log source catalog unavailable (QRadar not configured or the token lacks permission)"))
    now_ms = datetime.now(timezone.utc).timestamp() * 1000
    enabled = [i for i in items if i.get("enabled") and not i.get("internal")]
    errored = [i for i in enabled if str(i.get("status") or "").upper() in ("ERROR", "DISCONNECTED", "WARN", "WARNING")]
    silent = []
    for i in enabled:
        try:
            if (now_ms - float(i.get("last_event_time"))) / 3_600_000 >= 6:
                silent.append(i)
        except (TypeError, ValueError):
            continue
    # An errored source is usually silent too; list it once.
    unique = list({id(i): i for i in errored + silent}.values())
    problem = [{"name": i.get("name"), "status": i.get("status") or "silent"} for i in unique[:10]]
    return {"total": len(items), "enabled": len(enabled), "errored": len(errored), "silent": len(silent),
            "eps": round(sum(float(i.get("average_eps") or 0) for i in enabled), 1),
            "problem": problem, "degraded": None}


# ─────────────────────────── audit ───────────────────────────


def empty_audit(degraded: str | None = None) -> dict[str, Any]:
    return {"total": 0, "success": 0, "fail": 0, "success_rate": 0.0, "unique_users": 0,
            "unique_indexes": 0, "avg_duration_ms": None, "by_action": [], "top_indexes": [],
            "top_users": [], "degraded": degraded}


async def audit_summary(start_iso: str, end_iso: str) -> dict[str, Any]:
    try:
        lo, hi = _iso_ts(start_iso), _iso_ts(end_iso)
        rows = await docstore.query(audit_mod.KIND, since=lo, until=hi + 0.001, limit=50_000)
    except Exception as e:  # noqa: BLE001
        return empty_audit(_reason(e))
    total = len(rows)
    success = sum(1 for r in rows if r.get("outcome") == "success")
    fail = sum(1 for r in rows if r.get("outcome") in ("fail", "error"))
    actions: dict[str, dict] = {}
    indexes: dict[str, int] = {}
    users: dict[str, int] = {}
    durations = []
    for r in rows:
        a = actions.setdefault(r.get("action") or "—", {"action": r.get("action") or "—", "count": 0, "success": 0, "fail": 0})
        a["count"] += 1
        if r.get("outcome") == "success":
            a["success"] += 1
        elif r.get("outcome") in ("fail", "error"):
            a["fail"] += 1
        if r.get("index"):
            indexes[r["index"]] = indexes.get(r["index"], 0) + 1
        u = r.get("user")
        name = u.get("username") if isinstance(u, dict) else None
        if name:
            users[name] = users.get(name, 0) + 1
        d = r.get("duration_ms")
        if isinstance(d, (int, float)):
            durations.append(float(d))
    return {
        "total": total, "success": success, "fail": fail,
        "success_rate": round(success / total * 100, 1) if total else 0.0,
        "unique_users": len(users), "unique_indexes": len(indexes),
        "avg_duration_ms": round(sum(durations) / len(durations)) if durations else None,
        "by_action": sorted(actions.values(), key=lambda x: -x["count"])[:20],
        "top_indexes": [{"index": k, "count": v} for k, v in sorted(indexes.items(), key=lambda kv: -kv[1])[:10]],
        "top_users": [{"user": k, "count": v} for k, v in sorted(users.items(), key=lambda kv: -kv[1])[:10]],
        "degraded": None,
    }
