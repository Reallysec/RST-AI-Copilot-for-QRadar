# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""GET /api/audit/events — read the gateway's own audit log (SQLite docstore).

Same response shape as EAC (events + summary{over_time, by_action, by_outcome,
by_user, duration_p50/p95}) so the audit page renders unchanged.

ponytail: summary is computed in Python over the filtered set (capped at
50k events per query). Audit volume is "one row per AI call"; if a customer
ever exceeds that in a window, move the aggregation into SQL.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Request

from . import audit, docstore
from .api_errors import ApiError
from .auth import require_admin

router = APIRouter()

_SCAN_CAP = 50_000

# Failed outcomes have been written under three spellings over time ("fail" is
# the canonical one; "failure" and "error" exist in older rows). Readers treat
# them as one bucket so the KPI, the trend and the filter agree.
_FAIL_OUTCOMES = ("fail", "failure", "error")

# Actions that are one model call each — what `kind=llm` keeps. The AI ops card
# reads call volume and latency from here; counting execute (an Ariel search),
# logins, settings saves and offense actions made both numbers meaningless.
# Older action names are kept so pre-rename rows still count.
LLM_ACTIONS = frozenset({
    "generate", "explain_log", "explain_result", "investigate_alert",
    "triage_batch", "incident_report", "detection_rule_generate",
    "platform_interpret", "suggest_angles",
    # legacy names
    "explain", "investigate", "triage", "detection_rule", "detection_rule_copilot",
})


def _parse(v: str | None) -> datetime | None:
    if not v:
        return None
    try:
        d = datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _interval(lo: datetime | None, hi: datetime) -> timedelta:
    if lo is None:
        return timedelta(hours=1)
    hours = (hi - lo).total_seconds() / 3600
    if hours <= 0:
        return timedelta(hours=1)
    if hours <= 3:
        return timedelta(minutes=5)
    if hours <= 48:
        return timedelta(hours=1)
    return timedelta(days=1)


def _pct(values: list[float], p: float) -> float | None:
    if not values:
        return None
    values = sorted(values)
    k = (len(values) - 1) * p / 100
    f, c = int(k), min(int(k) + 1, len(values) - 1)
    return values[f] + (values[c] - values[f]) * (k - f)


@router.get("/api/audit/events")
async def audit_events(
    request: Request,
    from_ts: str | None = None,
    to_ts: str | None = None,
    action: str | None = None,
    user: str | None = None,
    target_index: str | None = None,
    outcome: str | None = None,
    kind: str | None = None,
    size: int = 50,
    offset: int = 0,
):
    require_admin(request)
    if size <= 0 or size > 500:
        raise ApiError("size_out_of_range")
    if offset < 0:
        raise ApiError("offset_negative")

    now = datetime.now(timezone.utc)
    lo = _parse(from_ts) or (now - timedelta(hours=24))
    hi = _parse(to_ts) or now
    eq: dict = {}
    if action:
        eq["action"] = action
    fail_filter = bool(outcome) and outcome in _FAIL_OUTCOMES
    if outcome and not fail_filter:
        eq["outcome"] = outcome
    if target_index:
        eq["index"] = target_index
    kw = {"since": lo.timestamp(), "until": hi.timestamp() + 0.001, "eq": eq or None}
    if user:
        kw["owner"] = user
    rows = await docstore.query(audit.KIND, limit=_SCAN_CAP, **kw)
    if fail_filter:
        rows = [r for r in rows if r.get("outcome") in _FAIL_OUTCOMES]
    if kind == "llm":
        rows = [r for r in rows if r.get("action") in LLM_ACTIONS]

    total = len(rows)
    page = rows[offset: offset + size]

    step = _interval(lo, hi)
    buckets: dict[datetime, dict] = {}
    t = lo.replace(second=0, microsecond=0)
    if step >= timedelta(hours=1):
        t = t.replace(minute=0)
    if step >= timedelta(days=1):
        t = t.replace(hour=0)
    origin = t  # bucket keys start here, so indices must be counted from here too
    while t <= hi:
        buckets[t] = {"ts": t.isoformat(), "count": 0, "failed": 0}
        t += step
    by_action: Counter = Counter()
    by_outcome: Counter = Counter()
    by_user: Counter = Counter()
    durations: list[float] = []
    bucket_keys = list(buckets)
    for r in rows:
        ts = _parse(r.get("@timestamp"))
        if ts is not None and buckets:
            idx = int((ts - origin).total_seconds() // step.total_seconds())
            key = bucket_keys[max(0, min(idx, len(bucket_keys) - 1))]
            b = buckets.get(key)
            if b is not None:
                b["count"] += 1
                if r.get("outcome") in _FAIL_OUTCOMES:
                    b["failed"] += 1
        by_action[r.get("action") or "?"] += 1
        oc = r.get("outcome") or "?"
        by_outcome["fail" if oc in _FAIL_OUTCOMES else oc] += 1
        u = r.get("user")
        by_user[(u or {}).get("username") if isinstance(u, dict) else (u or "-")] += 1
        d = r.get("duration_ms")
        if isinstance(d, (int, float)):
            durations.append(float(d))

    def top(c: Counter, n: int) -> list[dict]:
        return [{"key": k, "count": v} for k, v in c.most_common(n)]

    return {
        "total": total,
        "events": page,
        "summary": {
            "over_time": list(buckets.values()),
            "by_action": top(by_action, 20),
            "by_outcome": top(by_outcome, 10),
            "by_user": top(by_user, 10),
            "duration_p50_ms": _pct(durations, 50),
            "duration_p95_ms": _pct(durations, 95),
        },
        "audit_index": "state/copilot.db#audit",
        "audit_enabled": audit.is_enabled(),
    }
