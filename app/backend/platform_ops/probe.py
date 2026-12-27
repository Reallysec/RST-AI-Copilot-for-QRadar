# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Named, read-only probes against the customer's QRadar deployment.

Design constraint, not an oversight: this module exposes NO generic
`call(method, path)` escape hatch. Every function below hits exactly one
hardcoded, read-only endpoint through the typed client. The function list IS
the whitelist.

Every function returns `(data, error)` and never raises. A customer's SEC
token commonly lacks the admin capabilities behind `/api/config/deployment/*`
or `/api/system/*`; treating that as a normal, reportable outcome (not a 500)
is the whole point of `checks.py` being able to degrade one check to UNKNOWN
without losing the rest.
"""

from __future__ import annotations

import logging
from typing import Any

from .. import output_lang, qradar_client

logger = logging.getLogger("rst.platform_ops")


def _friendly_error(e: Exception) -> str:
    err = qradar_client.friendly_error(e)
    return str(err.detail)


async def _probe(coro_factory):
    if not qradar_client.configured():
        return None, output_lang.t("尚未配置 QRadar 连接", "No QRadar connection is configured")
    try:
        return await coro_factory(qradar_client.get_client()), None
    except Exception as e:  # noqa: BLE001
        return None, _friendly_error(e)


async def about() -> tuple[dict | None, str | None]:
    return await _probe(lambda c: c.about())


async def deployment_hosts() -> tuple[list | None, str | None]:
    return await _probe(lambda c: c.deployment_hosts())


async def servers() -> tuple[list | None, str | None]:
    return await _probe(lambda c: c.servers())


async def log_sources() -> tuple[list | None, str | None]:
    return await _probe(lambda c: c.list_log_sources())


async def open_offense_count() -> tuple[int | None, str | None]:
    async def _count(c):
        # QRadar answers a 0-0 Range with a Content-Range header; we don't get
        # it back through .get_range, so ask for ids only, first 1000 is enough
        # to say "a lot".
        rows = await c.get_range("/api/siem/offenses", 0, 999,
                                 params={"filter": "status = OPEN", "fields": "id,start_time,assigned_to"})
        return rows or []
    return await _probe(_count)


async def license_pool() -> tuple[list | None, str | None]:
    async def _pool(c):
        return await c.get("/api/config/deployment/license_pool_allocations") or []
    return await _probe(_pool)


async def eps_last_hour() -> tuple[dict | None, str | None]:
    async def _eps(c):
        res = await c.ariel_search("SELECT SUM(eventcount) AS events FROM events LAST 60 MINUTES",
                                   max_rows=1, timeout_s=60)
        rows = res.get("rows") or []
        total = int((rows[0].get("events") if rows else 0) or 0)
        return {"events_last_hour": total, "eps": round(total / 3600, 1)}
    return await _probe(_eps)
