# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Offense store — normalize QRadar offenses into the product's unified alert
shape and keep them in the SQLite docstore (kind=``offense``).

The unified shape is the one EAC's alert feed renders, so the page is shared:

    alert_id        str(offense.id)
    rule_id         first rule id (offense.rules[0].id) or ""
    rule_name       first rule name (resolved from /api/analytics/rules) or the
                    offense description's first line
    severity        info|low|medium|high|critical  ← magnitude 0-10
    @timestamp      offense.start_time (ISO)
    subject_field / subject_value   offense_type name / offense_source
    origin          "poll"
    summary         one sentence from summarize()
    raw             the offense document as QRadar returned it

Offense-specific fields ride alongside (``offense_id, magnitude, status,
event_count, flow_count, last_updated_time, assigned_to, closed …``) so the
QRadar-flavoured detail dialog has everything without a second round-trip.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any

from .. import docstore, log_sources, qradar_client

logger = logging.getLogger("rst.offenses.store")

KIND = "offense"
_SEVERITIES = ("info", "low", "medium", "high", "critical")


# Rows are scoped to the configured Console: doc id is `<console_key>:<offense_id>`
# (so #23 on the mock and #23 on production are two rows) and the owner column
# holds the console_key (so list / stats / purge filter by it). Rows from before
# this scheme have a NULL owner and belong to no Console — invisible until purged.
def scope() -> str:
    return qradar_client.console_key()


def doc_id(alert_id: str | int) -> str:
    return f"{scope()}:{alert_id}"


def severity_from_magnitude(mag: Any) -> str:
    try:
        m = float(mag)
    except (TypeError, ValueError):
        return "info"
    if m >= 9:
        return "critical"
    if m >= 7:
        return "high"
    if m >= 5:
        return "medium"
    if m >= 3:
        return "low"
    return "info"


def _iso(ms: Any) -> str | None:
    try:
        return datetime.fromtimestamp(int(ms) / 1000, tz=timezone.utc).isoformat()
    except (TypeError, ValueError, OSError):
        return None


def normalize(offense: dict[str, Any], *, rule_names: dict[int, str] | None = None,
              type_names: dict[int, str] | None = None, origin: str = "poll") -> dict[str, Any]:
    rules = [r for r in (offense.get("rules") or []) if isinstance(r, dict)]
    first_rule_id = rules[0].get("id") if rules else None
    names = rule_names or {}
    resolved = [names.get(r.get("id")) for r in rules if names.get(r.get("id"))]
    desc = str(offense.get("description") or "").strip()
    # 没有名字就留空 —— 「未命名」由界面按查看者语言补，存进库的中文兜底英文界面也会看到。
    rule_name = resolved[0] if resolved else (desc.splitlines()[0][:120] if desc else "")
    otype = offense.get("offense_type")
    type_name = (type_names or {}).get(otype) or (f"type {otype}" if otype is not None else None)
    subject_field, subject_value = type_name, str(offense.get("offense_source") or "")
    # Destination IP (type 1) offenses on syslog-fed sources point at the
    # collector, not the host: Linux / Snare events carry the sender as
    # destinationip. Show the log source instead so the analyst is not sent
    # to investigate their own relay. The raw offense keeps the IP.
    if otype == 1 and subject_value in log_sources.collector_ips():
        hosts = [str(ls.get("name")) for ls in (offense.get("log_sources") or [])
                 if isinstance(ls, dict) and ls.get("type_name") != "EventCRE" and ls.get("name")]
        if hosts:
            subject_field, subject_value = "log_source", ", ".join(hosts[:2])
    start = offense.get("start_time")
    return {
        "alert_id": str(offense.get("id")),
        "offense_id": offense.get("id"),
        "rule_id": str(first_rule_id) if first_rule_id is not None else "",
        "rule_name": rule_name,
        "rule_names": resolved,
        "severity": severity_from_magnitude(offense.get("magnitude")),
        "magnitude": offense.get("magnitude"),
        "@timestamp": _iso(start) or datetime.now(timezone.utc).isoformat(),
        "start_time": start,
        "last_updated_time": offense.get("last_updated_time"),
        "subject_field": subject_field,
        "subject_value": subject_value,
        "description": desc,
        "status": offense.get("status"),
        "assigned_to": offense.get("assigned_to"),
        "follow_up": bool(offense.get("follow_up")),
        "event_count": offense.get("event_count"),
        "flow_count": offense.get("flow_count"),
        "device_count": offense.get("device_count"),
        "username_count": offense.get("username_count"),
        "categories": offense.get("categories") or [],
        "source_network": offense.get("source_network"),
        "destination_networks": offense.get("destination_networks") or [],
        "log_sources": [ls.get("name") for ls in (offense.get("log_sources") or []) if isinstance(ls, dict)],
        "origin": origin,
        "summary": "",
        "ingested_at": datetime.now(timezone.utc).isoformat(),
        "raw": offense,
    }


def _ts(alert: dict[str, Any]) -> float:
    try:
        return datetime.fromisoformat(str(alert["@timestamp"])).timestamp()
    except (KeyError, ValueError, TypeError):
        return time.time()


async def exists(alert_id: str) -> bool:
    return bool(alert_id) and await docstore.get(KIND, doc_id(alert_id)) is not None


async def store_alert(alert: dict[str, Any]) -> bool:
    """Insert; returns False when the id is already present (dedup)."""
    aid = alert.get("alert_id") or ""
    if not aid or await exists(aid):
        return False
    await docstore.put(KIND, doc_id(aid), alert, owner=scope(), ts=_ts(alert))
    return True


async def update_alert(alert: dict[str, Any]) -> None:
    await docstore.put(KIND, doc_id(alert["alert_id"]), alert, owner=scope(), ts=_ts(alert))


def _strip_raw(a: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in a.items() if k != "raw"}


async def _present(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Repair ``type N`` subjects from the stored raw offense, then drop raw."""
    from . import ingest

    out = []
    for row in rows:
        out.append(await ingest.repair_stored_subject(row))
    return [_strip_raw(r) for r in out]


async def get_alert(alert_id: str) -> dict[str, Any] | None:
    return await docstore.get(KIND, doc_id(alert_id))


def _iso_ts(v: str | None) -> float | None:
    if not v:
        return None
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()
    except ValueError:
        return None


async def list_alerts(limit: int = 50, severity: str | None = None, *, before: str | None = None,
                      rule: str | None = None, since: str | None = None, until: str | None = None,
                      status: str | None = None) -> list[dict[str, Any]]:
    """Newest-first with optional filters; ``before`` is the infinite-scroll cursor."""
    eq: dict[str, Any] = {}
    if severity in _SEVERITIES:
        eq["severity"] = severity
    if status:
        eq["status"] = status.upper()
    lo = _iso_ts(since)
    hi = _iso_ts(before) or (_iso_ts(until) + 0.001 if _iso_ts(until) else None)
    n = max(1, min(limit, 200))
    if not rule:
        rows = await docstore.query(KIND, owner=scope(), since=lo, until=hi, eq=eq or None, limit=n)
        return await _present(rows)
    # rule 是子串过滤，SQL 做不了 json 上的 ILIKE 又不失索引；在内存里筛。一页筛完不够
    # n 条就接着翻，直到凑满或翻到底 —— 只拉一次的话，返回不满 n 条，前端会以为到底了
    # 不再加载下一页。
    needle = rule.lower()
    fetch = n * 5
    out: list[dict[str, Any]] = []
    for page in range(_RULE_SCAN_MAX_PAGES):
        rows = await docstore.query(KIND, owner=scope(), since=lo, until=hi, eq=eq or None,
                                    limit=fetch, offset=page * fetch)
        out.extend(r for r in rows if _rule_matches(r, needle))
        if len(out) >= n or len(rows) < fetch:
            break
    return await _present(out[:n])


#: 规则过滤最多翻几页（每页 n*5 条）—— 防止一个谁都不匹配的词把整张表扫一遍。
_RULE_SCAN_MAX_PAGES = 50


def _rule_matches(r: dict[str, Any], needle: str) -> bool:
    """列表和统计共用的规则过滤：规则名、规则 id、全部规则名任一包含即算。"""
    return (needle in str(r.get("rule_name") or "").lower()
            or needle in str(r.get("rule_id") or "").lower()
            or any(needle in str(x).lower() for x in r.get("rule_names") or []))


def _tz_offset(ts: float) -> int:
    """产品时区在 ``ts`` 时的 UTC 偏移（秒）。按天分桶要对齐本地零点，不是 UTC 零点
    —— 否则东八区的刻度是「11/20 08:00」。"""
    from .. import settings as gw_settings

    off = datetime.fromtimestamp(ts, tz=gw_settings.product_tz()).utcoffset()
    return int(off.total_seconds()) if off else 0


def bucket_floor(ts: float, step: int, offset: int) -> int:
    """``ts`` 所在桶的起点，桶边界对齐到偏移 ``offset`` 的本地时间。"""
    return int((ts + offset) // step) * step - offset


# 时间轴最多这么多个桶。since / until 由请求方给，不设上限时「公元 1 年到 9999 年」
# 按天切是三百多万个桶，一个请求就能把容器内存吃光。
MAX_BUCKETS = 10_000


def bucket_starts(lo: float, hi: float, step: int, offset: int) -> range:
    """[lo, hi] 里各个桶的起点；晚于现在的不切，超过 MAX_BUCKETS 只留最近的。"""
    hi = min(hi, time.time() + step)
    end = int(hi) + 1
    start = bucket_floor(lo, step, offset)
    if (end - start) // step > MAX_BUCKETS:
        start = bucket_floor(end - MAX_BUCKETS * step, step, offset)
    return range(start, end, step)


def _bucket_step(since: str | None, until: str | None) -> int:
    lo = _iso_ts(since)
    hi = _iso_ts(until) or time.time()
    if lo is None:
        return 3600
    hours = (hi - lo) / 3600
    if hours <= 0:
        return 3600
    if hours <= 3:
        return 300
    if hours <= 48:
        return 3600
    return 86400


async def stats(*, rule: str | None = None, since: str | None = None,
                until: str | None = None) -> dict[str, Any]:
    """Counts over the whole filtered window: severity mix, top rules, arrival rate."""
    lo = _iso_ts(since) or (time.time() - 86400)
    hi = _iso_ts(until) or time.time()
    rows = await docstore.query(KIND, owner=scope(), since=lo, until=hi + 0.001, limit=20_000)
    if rule:
        needle = rule.lower()
        rows = [r for r in rows if _rule_matches(r, needle)]
    step = _bucket_step(since, until)
    off = _tz_offset(lo)
    buckets: dict[int, int] = {t: 0 for t in bucket_starts(lo, hi, step, off)}
    by_sev: dict[str, int] = {}
    by_rule: dict[str, int] = {}
    by_status: dict[str, int] = {}
    for r in rows:
        t = bucket_floor(_ts(r), step, off)
        if t in buckets:
            buckets[t] += 1
        by_sev[r.get("severity") or "info"] = by_sev.get(r.get("severity") or "info", 0) + 1
        by_rule[r.get("rule_name") or "?"] = by_rule.get(r.get("rule_name") or "?", 0) + 1
        by_status[r.get("status") or "?"] = by_status.get(r.get("status") or "?", 0) + 1
    top_rules = sorted(by_rule.items(), key=lambda kv: -kv[1])[:10]
    return {
        "total": len(rows),
        "by_severity": [{"key": k, "count": v} for k, v in sorted(by_sev.items(), key=lambda kv: -kv[1])],
        "by_rule": [{"key": k, "count": v} for k, v in top_rules],
        "by_status": [{"key": k, "count": v} for k, v in by_status.items()],
        "over_time": [{"ts": datetime.fromtimestamp(t, tz=timezone.utc).isoformat(), "count": c}
                      for t, c in buckets.items()],
    }


async def open_alerts(limit: int = 500) -> list[dict[str, Any]]:
    return await docstore.query(KIND, owner=scope(), eq={"status": "OPEN"}, limit=limit)
