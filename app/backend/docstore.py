# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""SQLite-backed JSON document store — the gateway's own state.

EAC (Elastic AI Copilot) kept its state in `.rst_copilot_*` Elasticsearch
indices because the customer already ran ES. A QRadar customer does not, so
every store that used to be "one ES index per kind" is one *kind* here:

    docs(kind, id, owner, ts, doc)

`doc` is the JSON body. `owner` and `ts` are duplicated out of the body because
every store filters/sorts on exactly those two; anything else is filtered via
`json_extract`. One file, WAL mode, a single connection guarded by a lock —
one gateway process writes it.

ponytail: single-process store; if we ever run replicas, swap this module for
Postgres behind the same six functions.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Iterable

logger = logging.getLogger("rst.docstore")

_conn: sqlite3.Connection | None = None
_lock = threading.RLock()


def db_path() -> Path:
    env = os.environ.get("RST_STATE_DB", "").strip()
    if env:
        return Path(env)
    # Same convention as the license / secret files: `app/state/` in dev,
    # `/app/state/` (a volume) in the container.
    return Path(__file__).resolve().parent.parent / "state" / "copilot.db"


_SCHEMA = """
CREATE TABLE IF NOT EXISTS docs (
  kind  TEXT NOT NULL,
  id    TEXT NOT NULL,
  owner TEXT,
  ts    REAL NOT NULL,
  doc   TEXT NOT NULL,
  PRIMARY KEY (kind, id)
);
CREATE INDEX IF NOT EXISTS docs_kind_ts ON docs(kind, ts);
CREATE INDEX IF NOT EXISTS docs_kind_owner_ts ON docs(kind, owner, ts);
"""


def connect() -> sqlite3.Connection:
    global _conn
    with _lock:
        if _conn is None:
            path = db_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute("PRAGMA busy_timeout=5000")
            conn.executescript(_SCHEMA)
            _conn = conn
            logger.info("docstore opened %s", path)
        return _conn


def reset_for_tests(path: str | None = None) -> None:
    """Close the connection; tests point `RST_STATE_DB` at a temp file first."""
    global _conn
    with _lock:
        if _conn is not None:
            _conn.close()
            _conn = None
        if path is not None:
            os.environ["RST_STATE_DB"] = path


# ─────────────────────────────── sync core ───────────────────────────────


def _put(kind: str, doc_id: str, doc: dict[str, Any], *, owner: str | None, ts: float | None) -> None:
    body = json.dumps(doc, ensure_ascii=False, default=str)
    with _lock:
        connect().execute(
            "INSERT INTO docs(kind,id,owner,ts,doc) VALUES(?,?,?,?,?) "
            "ON CONFLICT(kind,id) DO UPDATE SET owner=excluded.owner, ts=excluded.ts, doc=excluded.doc",
            (kind, doc_id, owner, ts if ts is not None else time.time(), body),
        )


def _get(kind: str, doc_id: str) -> dict[str, Any] | None:
    with _lock:
        row = connect().execute("SELECT doc FROM docs WHERE kind=? AND id=?", (kind, doc_id)).fetchone()
    return json.loads(row[0]) if row else None


def _delete(kind: str, doc_id: str) -> bool:
    with _lock:
        cur = connect().execute("DELETE FROM docs WHERE kind=? AND id=?", (kind, doc_id))
    return cur.rowcount > 0


def _where(
    kind: str,
    owner: str | None,
    since: float | None,
    until: float | None,
    eq: dict[str, Any] | None,
    owner_not: str | None = None,
    ne: dict[str, Any] | None = None,
) -> tuple[str, list[Any]]:
    sql = ["kind=?"]
    args: list[Any] = [kind]
    if owner is not None:
        sql.append("owner=?")
        args.append(owner)
    if owner_not is not None:
        # IS NOT so legacy rows with a NULL owner count as "not this one".
        sql.append("owner IS NOT ?")
        args.append(owner_not)
    if since is not None:
        sql.append("ts>=?")
        args.append(since)
    if until is not None:
        sql.append("ts<?")
        args.append(until)
    for k, v in (eq or {}).items():
        # `$.a.b` paths; values compared as JSON scalars (json_extract returns
        # SQL text/int/real, so bools become 0/1).
        if isinstance(v, bool):
            v = int(v)
        sql.append(f"json_extract(doc, '$.{k}') = ?")
        args.append(v)
    for k, v in (ne or {}).items():
        # IS NOT: a doc without the field (NULL) also counts as "not equal".
        sql.append(f"json_extract(doc, '$.{k}') IS NOT ?")
        args.append(int(v) if isinstance(v, bool) else v)
    return " AND ".join(sql), args


def _query(
    kind: str,
    *,
    owner: str | None = None,
    since: float | None = None,
    until: float | None = None,
    eq: dict[str, Any] | None = None,
    order: str = "desc",
    limit: int = 100,
    offset: int = 0,
    owner_not: str | None = None,
    ne: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    where, args = _where(kind, owner, since, until, eq, owner_not, ne)
    direction = "ASC" if order == "asc" else "DESC"
    with _lock:
        rows = connect().execute(
            f"SELECT doc FROM docs WHERE {where} ORDER BY ts {direction}, id {direction} LIMIT ? OFFSET ?",
            (*args, limit, offset),
        ).fetchall()
    return [json.loads(r[0]) for r in rows]


def _count(
    kind: str,
    *,
    owner: str | None = None,
    since: float | None = None,
    until: float | None = None,
    eq: dict[str, Any] | None = None,
    owner_not: str | None = None,
    ne: dict[str, Any] | None = None,
) -> int:
    where, args = _where(kind, owner, since, until, eq, owner_not, ne)
    with _lock:
        row = connect().execute(f"SELECT COUNT(*) FROM docs WHERE {where}", args).fetchone()
    return int(row[0])


def _delete_where(kind: str, *, owner: str | None = None, until: float | None = None,
                  eq: dict[str, Any] | None = None, owner_not: str | None = None,
                  ne: dict[str, Any] | None = None) -> int:
    where, args = _where(kind, owner, None, until, eq, owner_not, ne)
    with _lock:
        cur = connect().execute(f"DELETE FROM docs WHERE {where}", args)
    return cur.rowcount


def _owners(kind: str) -> list[str | None]:
    with _lock:
        rows = connect().execute("SELECT DISTINCT owner FROM docs WHERE kind=?", (kind,)).fetchall()
    return [r[0] for r in rows]


# ─────────────────────────────── async facade ───────────────────────────────
#
# Every caller is an `async def`; SQLite calls are sub-millisecond on this
# volume, so we run them on the default executor only to keep the event loop
# honest under a burst of audit writes.


async def _run(fn, *a, **kw):
    return await asyncio.get_running_loop().run_in_executor(None, lambda: fn(*a, **kw))


async def put(kind: str, doc_id: str, doc: dict[str, Any], *, owner: str | None = None,
              ts: float | None = None) -> None:
    await _run(_put, kind, doc_id, doc, owner=owner, ts=ts)


async def get(kind: str, doc_id: str) -> dict[str, Any] | None:
    return await _run(_get, kind, doc_id)


async def delete(kind: str, doc_id: str) -> bool:
    return await _run(_delete, kind, doc_id)


async def query(kind: str, **kw) -> list[dict[str, Any]]:
    return await _run(_query, kind, **kw)


async def count(kind: str, **kw) -> int:
    return await _run(_count, kind, **kw)


async def delete_where(kind: str, **kw) -> int:
    return await _run(_delete_where, kind, **kw)


async def owners(kind: str) -> list[str | None]:
    return await _run(_owners, kind)


async def put_many(kind: str, docs: Iterable[tuple[str, dict[str, Any], str | None, float | None]]) -> None:
    def _many():
        with _lock:
            conn = connect()
            conn.execute("BEGIN")
            try:
                for doc_id, doc, owner, ts in docs:
                    _put(kind, doc_id, doc, owner=owner, ts=ts)
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
    await _run(_many)


if __name__ == "__main__":  # ponytail: self-check
    import tempfile

    reset_for_tests(os.path.join(tempfile.mkdtemp(), "t.db"))
    _put("k", "a", {"x": 1, "flag": True}, owner="u1", ts=10)
    _put("k", "b", {"x": 2, "flag": False}, owner="u2", ts=20)
    assert _get("k", "a") == {"x": 1, "flag": True}
    assert [d["x"] for d in _query("k")] == [2, 1]
    assert [d["x"] for d in _query("k", order="asc")] == [1, 2]
    assert _query("k", owner="u1")[0]["x"] == 1
    assert _query("k", eq={"flag": True})[0]["x"] == 1
    assert _count("k", since=15) == 1
    assert _delete("k", "a") and not _delete("k", "a")
    assert _delete_where("k", until=100) == 1 and _count("k") == 0
    print("docstore ok")
