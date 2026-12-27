# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Offense ingest tail — polls ``/api/siem/offenses`` and feeds the shared
handle_new_offense path (store → SSE → notify).

Two cursors, both in the docstore (kind=``cursor``):

* ``offense_ingest.start_time``      — new offenses: ``start_time >= cursor``.
* ``offense_ingest.last_updated``    — refresh: offenses whose
  ``last_updated_time`` advanced (status changed, event count grew, assigned,
  closed, or the subject / rule label changed) get their stored copy updated
  and an ``update`` frame on the stream.

Always-on loop; ``tick()`` no-ops until QRadar is configured and
``RST_OFFENSE_INGEST_ENABLED`` is not "0", so the GUI can flip it at runtime.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import time
from datetime import datetime, timezone
from typing import Any

from .. import docstore, log_sources, qradar_client
from . import broker, store
from .summarize import summarize as summarize_offense

logger = logging.getLogger("rst.offenses.ingest")

CURSOR_KIND = "cursor"
_CURSOR_ID = "offense_ingest"
_BATCH = 100
_MAX_PAGES_PER_TICK = 10
_RULE_CACHE_S = 900.0

_task: asyncio.Task | None = None
_rule_names: dict[int, str] = {}
_type_names: dict[int, str] = {}
_names_at = 0.0
_names_inflight: asyncio.Task | None = None
# After a catalogue attempt that still left a cache empty, wait this long
# before trying again. force=True bypasses the 900s TTL, so without this a
# list of ``type N`` rows would re-download the catalogues — and wait out
# their timeout — once per row.
_NAMES_MISS_S = 30.0
# A stored ``type 12`` is the fallback normalize() uses when the offense-type
# catalogue was not passed in. It is not a name an analyst can act on.
_TYPE_PLACEHOLDER = re.compile(r"^type \d+$")
# What a refresh is allowed to overwrite. Subject and rule sit here so a
# recovered type name is persisted the next time QRadar touches the offense,
# not only when status or magnitude move.
_REFRESH_FIELDS = (
    "status", "event_count", "assigned_to", "magnitude",
    "subject_field", "subject_value", "rule_name",
)


def enabled() -> bool:
    return (os.environ.get("RST_OFFENSE_INGEST_ENABLED", "1").strip().lower()
            not in ("0", "false", "no", "off")) and qradar_client.configured()


def _interval() -> float:
    try:
        v = float(os.environ.get("RST_OFFENSE_INGEST_INTERVAL_SECONDS", "30"))
        return v if v >= 10 else 30.0
    except (TypeError, ValueError):
        return 30.0


def min_magnitude() -> int:
    try:
        return max(0, min(10, int(os.environ.get("RST_OFFENSE_MIN_MAGNITUDE", "0") or 0)))
    except ValueError:
        return 0


def summary_concurrency() -> int:
    try:
        v = int(os.environ.get("RST_OFFENSE_INGEST_CONCURRENCY", "4"))
    except (TypeError, ValueError):
        return 4
    return v if 1 <= v <= 32 else 4


def _cold_start_ms() -> int:
    """Lower bound for the first tick. Default 7d — offenses live for days,
    not minutes like Elastic alerts, so a 24h window misses most of the open
    backlog. ``RST_OFFENSE_INGEST_LOOKBACK`` (``6h`` / ``30d``) overrides."""
    raw = os.environ.get("RST_OFFENSE_INGEST_LOOKBACK", "").strip()
    secs = 7 * 86400
    m = re.fullmatch(r"(\d+)([smhdw])", raw)
    if m:
        secs = int(m.group(1)) * {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}[m.group(2)]
    elif raw:
        logger.warning("offense_ingest_lookback_invalid", extra={"value": raw})
    return int((time.time() - secs) * 1000)


# ─────────────────────────── name caches ───────────────────────────


async def _refresh_names(force: bool = False) -> None:
    global _names_at
    if not force and _rule_names and time.time() - _names_at < _RULE_CACHE_S:
        return
    client = qradar_client.get_client()
    try:
        rules = await client.list_rules(end=4999)
        _rule_names.clear()
        _rule_names.update({r["id"]: r.get("name") for r in rules if isinstance(r, dict) and r.get("id") is not None})
    except Exception as e:  # noqa: BLE001
        logger.info("rule_names_refresh_failed", extra={"error": str(e)[:200]})
    try:
        types = await client.offense_types()
        _type_names.clear()
        _type_names.update({t["id"]: t.get("name") for t in types if isinstance(t, dict) and t.get("id") is not None})
    except Exception as e:  # noqa: BLE001
        logger.info("offense_types_refresh_failed", extra={"error": str(e)[:200]})
    _names_at = time.time()


def rule_names() -> dict[int, str]:
    return dict(_rule_names)


def type_names() -> dict[int, str]:
    return dict(_type_names)


async def _refresh_names_once() -> None:
    global _names_at
    try:
        await _refresh_names(force=True)
    except Exception as e:  # noqa: BLE001 — e.g. get_client() on a half-saved config
        logger.info("names_refresh_failed", extra={"error": str(e)[:200]})
        _names_at = time.time()


def _names_refresh() -> asyncio.Task | None:
    """The catalogue refresh to wait on, if one is due.

    Joins the refresh already in flight, so concurrent callers share one pair
    of console calls instead of each starting their own while the first is
    still waiting out a timeout. None when both caches are filled, QRadar is
    not configured, or the last attempt is younger than ``_NAMES_MISS_S``.
    """
    global _names_inflight
    if _names_inflight is not None and not _names_inflight.done():
        return _names_inflight
    if (_rule_names and _type_names) or not qradar_client.configured():
        return None
    if _names_at and time.time() - _names_at < _NAMES_MISS_S:
        return None
    _names_inflight = asyncio.create_task(_refresh_names_once())
    return _names_inflight


async def normalize_live(raw: dict[str, Any], *, wait: bool = True) -> dict[str, Any]:
    """Normalize one live offense with both name caches.

    Write-back and on-demand fetch used to pass only rule names. A real
    offense type — including id 0, Source IP — was then stored as ``type 0``
    and the next poll would not put the name back. With ``wait`` (paths that
    are already talking to QRadar) a cold cache is refreshed first so the
    first action after boot does not relabel the subject. ``wait=False`` is
    for local reads: the refresh starts in the background and this call uses
    whatever the caches hold now.
    """
    task = _names_refresh()
    if task is not None and wait:
        await asyncio.shield(task)
    return store.normalize(raw, rule_names=_rule_names, type_names=_type_names)


async def repair_stored_subject(alert: dict[str, Any]) -> dict[str, Any]:
    """Rewrite a stored ``type N`` subject from the offense we already saved.

    Returns the same dict when there is nothing to repair. This runs on list
    and detail reads, so it never waits on QRadar: with a cold cache the row
    is returned as stored and repaired on a later read, once the background
    refresh has filled the caches.
    """
    field = str(alert.get("subject_field") or "")
    raw = alert.get("raw")
    if not _TYPE_PLACEHOLDER.fullmatch(field) or not isinstance(raw, dict):
        return alert
    try:
        fresh = await normalize_live(raw, wait=False)
    except Exception as e:  # noqa: BLE001
        logger.info("subject_repair_failed", extra={"error": str(e)[:200]})
        return alert
    keep_resolved_labels(fresh, alert)
    if not fresh.get("subject_field") or fresh.get("subject_field") == field:
        return alert
    if _TYPE_PLACEHOLDER.fullmatch(str(fresh.get("subject_field") or "")):
        return alert
    for key in ("summary", "ingested_at", "summary_skipped", "origin"):
        if key in alert:
            fresh[key] = alert[key]
    try:
        await store.update_alert(fresh)
    except Exception as e:  # noqa: BLE001
        logger.info("subject_repair_save_failed", extra={"error": str(e)[:200]})
        return alert
    logger.info("subject_repaired", extra={
        "alert_id": alert.get("alert_id"), "subject_field": fresh.get("subject_field"),
    })
    return fresh


def keep_resolved_subject(fresh: dict[str, Any], existing: dict[str, Any]) -> None:
    """Don't let a cold name cache replace a resolved subject with ``type N``."""
    new = str(fresh.get("subject_field") or "")
    old = str(existing.get("subject_field") or "")
    if _TYPE_PLACEHOLDER.fullmatch(new) and old and not _TYPE_PLACEHOLDER.fullmatch(old):
        fresh["subject_field"] = existing.get("subject_field")
        fresh["subject_value"] = existing.get("subject_value")


def keep_resolved_labels(fresh: dict[str, Any], existing: dict[str, Any]) -> None:
    """Keep a resolved subject and rule name when this pass could not resolve them.

    An empty ``rule_names`` means the rule catalogue was missing and
    ``normalize`` used the offense description. That fallback must not
    overwrite a name that was resolved earlier.
    """
    keep_resolved_subject(fresh, existing)
    if not fresh.get("rule_names") and existing.get("rule_name"):
        fresh["rule_name"] = existing.get("rule_name")
        if existing.get("rule_names"):
            fresh["rule_names"] = existing.get("rule_names")


# ─────────────────────────── shared ingest path ───────────────────────────


async def handle_new_offense(alert: dict[str, Any], *, summarize: bool = True) -> bool:
    """Store (deduped) → stream → dispatch. Returns True if new."""
    if await store.exists(alert.get("alert_id") or ""):
        return False
    if summarize and not alert.get("summary"):
        alert["summary"] = await summarize_offense(alert)
    elif not alert.get("summary"):
        alert["summary_skipped"] = True
    if not await store.store_alert(alert):
        return False
    broker.publish({**alert, "raw": None, "event": "new"})
    try:
        from ..notify import outbox
        await outbox.dispatch_alert(alert, alert.get("alert_id") or "")
    except Exception as e:  # noqa: BLE001
        logger.warning("offense_dispatch_failed", extra={"error": str(e)})
    return True


# ─────────────────────────── cursors ───────────────────────────


def _cursor_id() -> str:
    # One cursor per Console — see store.scope().
    return f"{_CURSOR_ID}:{store.scope()}"


async def _load_cursor() -> dict[str, Any]:
    return await docstore.get(CURSOR_KIND, _cursor_id()) or {}


async def _save_cursor(cur: dict[str, Any]) -> None:
    cur["updated_at"] = datetime.now(timezone.utc).isoformat()
    try:
        await docstore.put(CURSOR_KIND, _cursor_id(), cur, owner=store.scope())
    except Exception as e:  # noqa: BLE001
        logger.warning("cursor_save_failed", extra={"error": str(e)})


# ─────────────────────────── tick ───────────────────────────


async def _paged(client: Any, filter_expr: str, sort: str) -> tuple[list[dict[str, Any]], bool]:
    """All rows matching ``filter_expr`` in ``sort`` order, walked with the
    ``Range`` header up to ``_MAX_PAGES_PER_TICK``. Second value is True when
    the cap was hit with more waiting (the next tick resumes from the cursor)."""
    rows: list[dict[str, Any]] = []
    for page in range(_MAX_PAGES_PER_TICK):
        batch = await client.list_offenses(
            filter_expr=filter_expr, sort=sort,
            start=page * _BATCH, end=(page + 1) * _BATCH - 1)
        rows.extend(o for o in batch if isinstance(o, dict))
        if len(batch) < _BATCH:
            return rows, False
    return rows, True


async def tick() -> int:
    """One pass: new offenses since the start_time cursor, then a refresh of
    offenses updated since the last_updated cursor. Returns count of new.

    Both cursors are INCLUSIVE (``>=``), deliberately. With ``>`` a group of
    offenses sharing one millisecond that straddles a page boundary is lost
    forever once the cursor advances past it. ``>=`` re-reads the boundary
    millisecond each tick; ``store_alert`` dedups new ones by id and the
    refresh path only writes when a tracked field actually changed.
    """
    if not enabled():
        return 0
    client = qradar_client.get_client()
    await _refresh_names()
    await log_sources.catalogue()  # collector_ips() for store.normalize
    cur = await _load_cursor()
    start_cursor = int(cur.get("start_time") or _cold_start_ms())
    upd_cursor = int(cur.get("last_updated") or start_cursor)
    floor = min_magnitude()

    new_count = 0
    max_start = start_cursor
    sem = asyncio.Semaphore(summary_concurrency())

    async def _one(off: dict[str, Any]) -> bool:
        async with sem:
            alert = store.normalize(off, rule_names=_rule_names, type_names=_type_names)
            return await handle_new_offense(alert)

    # Cold start pulls only what is still OPEN: a week of already-closed
    # offenses is a week of LLM summaries nobody reads. Once tailing, take
    # everything so a quick open-and-close still shows up.
    new_filter = f"start_time >= {start_cursor}" + ('' if cur.get("start_time") else ' and status = "OPEN"')
    try:
        fresh_rows, capped = await _paged(client, new_filter, "+start_time")
    except Exception as e:  # noqa: BLE001
        logger.warning("offense_poll_failed", extra={"error": str(e)[:200]})
        return 0
    kept = [o for o in fresh_rows if float(o.get("magnitude") or 0) >= floor]
    results = await asyncio.gather(*(_one(o) for o in kept), return_exceptions=True)
    for r in results:
        if isinstance(r, BaseException):
            logger.warning("offense_ingest_item_failed", extra={"error": str(r)[:200]})
        elif r:
            new_count += 1
    for o in fresh_rows:
        max_start = max(max_start, int(o.get("start_time") or 0))
    if capped:
        # Visible, because silently capped ingestion looks like a quiet SIEM.
        logger.warning("offense_ingest_page_cap_reached",
                       extra={"pages": _MAX_PAGES_PER_TICK, "new": new_count})

    # Refresh: anything touched since the last refresh cursor.
    max_upd = upd_cursor
    try:
        touched, capped = await _paged(client, f"last_updated_time >= {upd_cursor}", "+last_updated_time")
    except Exception as e:  # noqa: BLE001
        touched, capped = [], False
        logger.info("offense_refresh_failed", extra={"error": str(e)[:200]})
    updated = 0
    for o in touched:
        max_upd = max(max_upd, int(o.get("last_updated_time") or 0))
        existing = await store.get_alert(str(o.get("id")))
        if existing is None:
            continue
        fresh = store.normalize(o, rule_names=_rule_names, type_names=_type_names)
        fresh["summary"] = existing.get("summary", "")
        fresh["ingested_at"] = existing.get("ingested_at")
        keep_resolved_labels(fresh, existing)
        if any(fresh.get(k) != existing.get(k) for k in _REFRESH_FIELDS):
            await store.update_alert(fresh)
            broker.publish({**fresh, "raw": None, "event": "update"})
            updated += 1
    if capped:
        logger.warning("offense_refresh_page_cap_reached",
                       extra={"pages": _MAX_PAGES_PER_TICK, "updated": updated})

    if max_start != start_cursor or max_upd != upd_cursor:
        await _save_cursor({"start_time": max_start, "last_updated": max(max_upd, max_start)})
    if new_count or updated:
        logger.info("offense_ingest_tick", extra={"new": new_count, "updated": updated})
    return new_count


async def status() -> dict[str, Any]:
    cur = await _load_cursor()
    return {
        "enabled": enabled(),
        "configured": qradar_client.configured(),
        "interval": _interval(),
        "min_magnitude": min_magnitude(),
        "cursor_start_time": cur.get("start_time"),
        "cursor_last_updated": cur.get("last_updated"),
        "cursor_updated_at": cur.get("updated_at"),
        "rule_names_cached": len(_rule_names),
        "summary_concurrency": summary_concurrency(),
    }


async def _log_scope() -> None:
    """Say which Console this store serves; warn about leftovers from other
    Consoles (URL changed, mock → production) rather than silently mixing them."""
    if not qradar_client.configured():
        return
    key = store.scope()
    logger.info("offense_store_scope", extra={"console_key": key, "url": qradar_client.base_url()})
    try:
        others = [o for o in await docstore.owners(store.KIND) if o != key]
        if others:
            n = await docstore.count(store.KIND, owner_not=key)
            logger.warning("offense_store_other_consoles",
                           extra={"keys": [o or "legacy" for o in others], "count": n,
                                  "hint": "POST /api/alerts/purge?scope=other"})
    except Exception as e:  # noqa: BLE001
        logger.info("offense_store_scope_check_failed", extra={"error": str(e)[:200]})


async def _loop() -> None:
    logger.info("offense_ingest_started", extra={"interval_s": _interval()})
    await _log_scope()
    while True:
        try:
            await tick()
            await asyncio.sleep(_interval())
        except asyncio.CancelledError:
            break
        except Exception:  # noqa: BLE001
            logger.exception("offense_ingest_loop_error")
            await asyncio.sleep(_interval())


def start() -> None:
    global _task
    if _task is None or _task.done():
        _task = asyncio.create_task(_loop())


async def stop() -> None:
    global _task
    if _task and not _task.done():
        _task.cancel()
        try:
            await _task
        except asyncio.CancelledError:
            pass
    _task = None
