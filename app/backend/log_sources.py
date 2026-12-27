# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Log-source catalogue + whitelist — the QRadar counterpart of EAC's
index_whitelist.py.

The whitelist (``RST_LOG_SOURCE_WHITELIST``, comma-separated names or ids,
fnmatch patterns allowed) bounds what the model may *mention* in a WHERE
clause and what the UI offers in pickers. It is a product-side guard on top of
the SEC token's security profile, not a replacement for it: an empty list means
"whatever the token can see".

The catalogue is cached for a few minutes; a Console with 3 000 log sources
answers this in ~1 s and the picker asks on every page.
"""

from __future__ import annotations

import fnmatch
import logging
import os
import re
import time
from typing import Any

from . import qradar_client
from .api_errors import ApiError

logger = logging.getLogger("rst.log_sources")

_CACHE: dict[str, Any] = {"at": 0.0, "items": []}
_TTL_S = float(os.environ.get("RST_LOG_SOURCE_CACHE_S", "") or 300)


def patterns() -> list[str]:
    raw = os.environ.get("RST_LOG_SOURCE_WHITELIST", "")
    return [p.strip() for p in raw.split(",") if p.strip()]


def is_allowed(name: str | None, ls_id: int | str | None = None) -> bool:
    pats = patterns()
    if not pats:
        return True
    for p in pats:
        if name and fnmatch.fnmatchcase(name, p):
            return True
        if ls_id is not None and str(ls_id) == p:
            return True
    return False


async def catalogue(force: bool = False) -> list[dict[str, Any]]:
    """All log sources the token can see, normalized; cached."""
    now = time.time()
    if not force and _CACHE["items"] and now - _CACHE["at"] < _TTL_S:
        return _CACHE["items"]
    if not qradar_client.configured():
        return []
    try:
        client = qradar_client.get_client()
        raw = await client.list_log_sources()
        types = {t["id"]: t.get("name") for t in await client.log_source_types() if isinstance(t, dict)}
    except Exception as e:  # noqa: BLE001
        logger.warning("log_source_catalogue_failed", extra={"error": str(e)[:200]})
        return _CACHE["items"]
    items = []
    for ls in raw:
        if not isinstance(ls, dict):
            continue
        items.append({
            "id": ls.get("id"),
            "name": ls.get("name"),
            "type": types.get(ls.get("type_id")) or ls.get("type_id"),
            "enabled": bool(ls.get("enabled", True)),
            "status": ((ls.get("status") or {}).get("status") if isinstance(ls.get("status"), dict)
                       else ls.get("status")),
            "average_eps": ls.get("average_eps"),
            "last_event_time": ls.get("last_event_time"),
            "internal": bool(ls.get("internal")),
            "auto_discovered": bool(ls.get("auto_discovered")),
            "sending_ip": ls.get("sending_ip"),
        })
    _CACHE.update(at=now, items=items)
    return items


def collector_ips() -> set[str]:
    """IPs that log sources send from (the syslog relay / collector). QRadar
    stamps them as destinationip on Linux / Snare events, so a Destination IP
    offense on one of these is really about the log source's host. Reads the
    cache only — call catalogue() first on paths that must be fresh."""
    return {str(ls["sending_ip"]) for ls in _CACHE["items"] if ls.get("sending_ip")}


async def allowed(force: bool = False) -> list[dict[str, Any]]:
    return [ls for ls in await catalogue(force) if is_allowed(ls.get("name"), ls.get("id"))]


async def allowed_names(limit: int = 40) -> list[str]:
    """Names to hand the model. When no whitelist is set, the busiest sources
    (by EPS) so the prompt stays short on big Consoles."""
    items = await allowed()
    items.sort(key=lambda x: float(x.get("average_eps") or 0), reverse=True)
    return [str(i["name"]) for i in items[:limit] if i.get("name")]


def reset() -> None:
    _CACHE.update(at=0.0, items=[])


# ─────────────────────────── enforcement ───────────────────────────
#
# ponytail: regex over the statement, not an AQL parser. Recognised references
# (``LOGSOURCENAME(logsourceid) = / LIKE / ILIKE / IN``, ``logsourceid = / IN``)
# only exist to give a friendly 403 naming the offending source; the actual
# guarantee is that the whitelist scope is AND-ed onto the whole WHERE no matter
# what the statement says, so ``... = 'A' OR 1=1`` cannot widen it. Log sources
# are an events concept — ``FROM flows`` (flowsourceid) passes untouched.

_REF_NAME = re.compile(
    r"LOGSOURCENAME\s*\(\s*logsourceid\s*\)\s*(=|I?LIKE|IN)\s*(\([^)]*\)|'(?:[^']|'')*')", re.I)
_REF_ID = re.compile(r"\blogsourceid\s*(=|IN)\s*(\([^)]*\)|\d+)", re.I)
_CLAUSE_END = re.compile(r"\b(GROUP\s+BY|HAVING|ORDER\s+BY|LIMIT\b|LAST\s+\d|START\s)", re.I)
_MAX_SCOPE_NAMES = 50


def _values(raw: str) -> list[str]:
    body = raw[1:-1] if raw.startswith("(") else raw
    out = []
    for v in body.split(","):
        v = v.strip()
        if v.startswith("'") and v.endswith("'"):
            v = v[1:-1].replace("''", "'")
        if v:
            out.append(v)
    return out


def _quote(name: str) -> str:
    return "'" + name.replace("'", "''") + "'"


async def enforce(aql: str) -> str:
    """Whitelist gate every Ariel search goes through (``QRadarClient.ariel_search``).

    No whitelist, or ``FROM flows`` → statement returned as is. A referenced
    source outside the whitelist → ``log_source_not_whitelisted``. Otherwise the
    whitelist is ALWAYS appended as ``WHERE (<cond>) AND LOGSOURCENAME(logsourceid)
    IN (...)`` (a duplicate predicate when the statement already scopes itself is
    harmless), or the call is rejected with ``reason=unbounded`` when the
    catalogue is unavailable, the statement has a subselect, or the whitelist
    expands to > 50 names (narrow ``RST_LOG_SOURCE_WHITELIST`` instead of
    handing Ariel a huge IN list).
    """
    pats = patterns()
    if not pats:
        return aql
    from . import aql as aql_mod
    masked = aql_mod.mask_quoted(aql_mod.strip_comments(aql))
    from_m = re.search(r"\bFROM\s+(\w+)", masked, re.I)
    sources = {m.group(1).lower() for m in re.finditer(r"\bFROM\s+(\w+)", masked, re.I)}
    if sources == {"flows"}:
        return aql
    items = await catalogue()
    by_id = {str(ls.get("id")): ls.get("name") for ls in items}

    for m in _REF_NAME.finditer(aql):
        for v in _values(m.group(2)):
            if m.group(1).upper().endswith("LIKE"):
                glob = v.replace("%", "*").replace("_", "?").lower()
                hits = [ls for ls in items
                        if fnmatch.fnmatchcase(str(ls.get("name") or "").lower(), glob)]
                bad = [ls["name"] for ls in hits if not is_allowed(ls.get("name"), ls.get("id"))]
                if not hits or bad:
                    raise ApiError("log_source_not_whitelisted", 403,
                                   name=bad[0] if bad else v, patterns=pats)
            elif not is_allowed(v):
                raise ApiError("log_source_not_whitelisted", 403, name=v, patterns=pats)
    for m in _REF_ID.finditer(masked):
        for v in _values(m.group(2)):
            if not is_allowed(by_id.get(v), v):
                raise ApiError("log_source_not_whitelisted", 403,
                               name=by_id.get(v) or v, patterns=pats)

    names = [str(ls["name"]) for ls in items
             if ls.get("name") and is_allowed(ls.get("name"), ls.get("id"))]
    if not names or not from_m or len(names) > _MAX_SCOPE_NAMES \
            or re.search(r"\bFROM\s*\(", masked, re.I):
        raise ApiError("log_source_not_whitelisted", 403, name="*", patterns=pats,
                       reason="unbounded")
    scope = "LOGSOURCENAME(logsourceid) IN (" + ", ".join(_quote(n) for n in names) + ")"
    end_m = _CLAUSE_END.search(masked, from_m.end())
    end = end_m.start() if end_m else len(aql)
    where_m = re.search(r"\bWHERE\b", masked[from_m.end():end], re.I)
    if where_m:
        ws = from_m.end() + where_m.end()
        cond = aql[ws:end].strip()
        return f"{aql[:ws]} {scope} AND ({cond}) {aql[end:]}".strip()
    return f"{aql[:end].rstrip()} WHERE {scope} {aql[end:]}".strip()
