# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Server-side per-owner state store, backed by the SQLite docstore.

Gives the UI durable, cross-device (and, for shared kinds, cross-analyst) state
that would otherwise live only in each browser's localStorage:

  - triage cluster disposition (已处置 / 误报 / 升级) — TEAM-shared so a mark by
    one analyst is visible to the whole shift
  - persisted triage runs
  - query history, UI preferences (columns / default source / page size)
  - named saved queries

Document model (one doc per (owner, kind, key)), docstore kind = ``userstate``:
    id         = "{owner}::{kind}::{key}"   ← deterministic, so PUT is an upsert
    owner      — username, or "_shared" (no login), or "_team"
    kind       — one of ALLOWED_KINDS
    key        — caller-chosen id (cluster_id / query id / "ui" / ...)
    value      — any JSON shape
    updated_at / updated_by
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from . import docstore

logger = logging.getLogger("rst.user_state")

KIND = "userstate"

PERSONAL_KINDS = {"pref", "history", "saved_query"}
SHARED_KINDS = {"triage_status", "triage_result", "detection_rule", "alert_status"}
ALLOWED_KINDS = PERSONAL_KINDS | SHARED_KINDS

_SHARED_OWNER = "_team"
_ANON_OWNER = "_shared"


def owner_for(kind: str, user: dict[str, Any] | None) -> str:
    """Shared kinds → the team bucket; personal kinds → the username, or the
    anonymous bucket when login is off."""
    if kind in SHARED_KINDS:
        return _SHARED_OWNER
    name = (user or {}).get("username") if user else None
    return str(name) if name else _ANON_OWNER


def _doc_id(owner: str, kind: str, key: str) -> str:
    return f"{owner}::{kind}::{key}"


async def put(owner: str, kind: str, key: str, value: Any, updated_by: str | None) -> None:
    body = {
        "owner": owner,
        "kind": kind,
        "key": key,
        "value": value,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "updated_by": updated_by or None,
    }
    await docstore.put(KIND, _doc_id(owner, kind, key), body, owner=owner)


async def get(owner: str, kind: str, key: str) -> Any | None:
    doc = await docstore.get(KIND, _doc_id(owner, kind, key))
    return doc.get("value") if doc else None


async def delete(owner: str, kind: str, key: str) -> bool:
    return await docstore.delete(KIND, _doc_id(owner, kind, key))


async def list_items(owner: str, kind: str, *, size: int = 1000) -> list[dict[str, Any]]:
    rows = await docstore.query(KIND, owner=owner, eq={"kind": kind}, limit=max(1, min(size, 5000)))
    return [
        {"key": r.get("key"), "value": r.get("value"), "updated_at": r.get("updated_at"),
         "updated_by": r.get("updated_by")}
        for r in rows
    ]
