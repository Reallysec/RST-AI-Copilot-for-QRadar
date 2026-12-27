# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""QRadar REST client — the one place that talks to the customer's Console.

Target: QRadar 7.5.x, REST API ``Version: 20.0`` (override with
``QRADAR_API_VERSION``). Auth is an authorized-service SEC token; the token's
security profile bounds what the gateway can see, on top of our own log-source
whitelist.

Read-only by design, with three deliberate exceptions the UI exposes as
explicit analyst actions: close an offense, add an offense note, assign an
offense. Nothing here writes rules, reference data or configuration.

Ariel searches are asynchronous in QRadar (create → poll → fetch results);
``ariel_search`` hides that lifecycle behind one awaitable and cancels the
server-side search on timeout so we don't leave work running on the Console.

Errors surface as :class:`ApiError` with ``qradar_*`` codes (see api_errors.py)
so every page shows the same, translated failure text.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import time
from typing import Any
from urllib.parse import quote, urlparse

import httpx

from .api_errors import ApiError

logger = logging.getLogger("rst.qradar")

DEFAULT_API_VERSION = "20.0"
# Ariel searches over a wide window can legitimately take a minute; the UI shows
# progress meanwhile. Hard cap so a runaway query can't pin a request forever.
SEARCH_TIMEOUT_S = float(os.environ.get("RST_AQL_TIMEOUT_SECONDS", "") or 120)
POLL_INTERVAL_S = 0.6
HTTP_TIMEOUT_S = 30.0

_client: "QRadarClient | None" = None


def _env(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def configured() -> bool:
    return bool(_env("QRADAR_URL") and _env("QRADAR_SEC_TOKEN"))


def base_url() -> str:
    return _env("QRADAR_URL").rstrip("/")


def console_key() -> str:
    """Identity of the configured Console for local state (offenses, cursors,
    analyses). Offense ids are only unique per Console, so anything keyed by
    them must be scoped or a mock's #23 collides with production's #23.

    sha1 of the normalised URL (scheme+host+port, lower-case), 12 hex chars.
    ponytail: URL, not server_guid — no API call, works against the mock.
    Two hostnames for one Console are two scopes; live with it."""
    p = urlparse(base_url().lower())
    ident = f"{p.scheme}://{p.hostname or ''}:{p.port or ''}"
    return hashlib.sha1(ident.encode()).hexdigest()[:12]


def console_offense_url(offense_id: int | str) -> str:
    """Deep link to the offense summary page in the Console UI."""
    return (f"{base_url()}/console/do/sem/offensesummary?appName=Sem"
            f"&pageId=OffenseSummary&summaryId={offense_id}")


def console_aql_url(aql: str) -> str:
    """Deep link that opens Log Activity with the AQL pre-filled and executed."""
    return (f"{base_url()}/console/do/ariel/arielSearch?appName=EventViewer&pageId=EventList"
            f"&dispatch=performSearch&value(timeRangeType)=aqlTime&value(searchMode)=AQL"
            f"&value(aql)={quote(aql, safe='')}")


class QRadarError(Exception):
    """Raw transport/HTTP failure; ``to_api_error`` maps it for the API layer."""

    def __init__(self, status: int | None, message: str, code: int | None = None,
                 description: str | None = None):
        super().__init__(message)
        self.status = status
        self.message = message
        self.code = code
        self.description = description

    def to_api_error(self) -> ApiError:
        # Ariel puts the useful part in `message` ('Field "starttime" must appear in
        # the GROUP BY clause…') and a generic line in `description` ('…contains
        # invalid AQL syntax'). Keep both: the agent can only fix what it is told.
        reason = "; ".join(dict.fromkeys(x for x in (self.message, self.description) if x))
        if self.status is None:
            return ApiError("qradar_unreachable", 502)
        if self.status == 401:
            return ApiError("qradar_auth_failed", 502)
        if self.status == 403:
            return ApiError("qradar_forbidden", 502, reason=reason)
        if self.status == 422:
            return ApiError("qradar_aql_error", 400, reason=reason)
        return ApiError("qradar_request_failed", 502, reason=f"HTTP {self.status}: {reason}"[:400])


class QRadarClient:
    def __init__(self, url: str, token: str, *, api_version: str = DEFAULT_API_VERSION,
                 verify: bool | str = True):
        self.url = url.rstrip("/")
        self.api_version = api_version
        self._http = httpx.AsyncClient(
            base_url=self.url,
            headers={
                "SEC": token,
                "Version": api_version,
                "Accept": "application/json",
                "User-Agent": "rst-qradar-ai-copilot",
            },
            verify=verify,
            timeout=httpx.Timeout(HTTP_TIMEOUT_S, connect=10.0),
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    # ─────────────────────────── transport ───────────────────────────

    async def request(self, method: str, path: str, *, params: dict[str, Any] | None = None,
                      headers: dict[str, str] | None = None, json: Any = None,
                      timeout: float | None = None) -> Any:
        try:
            resp = await self._http.request(method, path, params=params, headers=headers,
                                            json=json, timeout=timeout)
        except httpx.TimeoutException as e:
            raise QRadarError(None, f"timeout: {e}") from e
        except httpx.HTTPError as e:
            raise QRadarError(None, str(e)) from e
        if resp.status_code >= 400:
            code = desc = None
            msg = resp.text[:400]
            try:
                body = resp.json()
                if isinstance(body, dict):
                    code = body.get("code")
                    desc = body.get("description") or body.get("message")
                    msg = body.get("message") or msg
            except ValueError:
                pass
            raise QRadarError(resp.status_code, str(msg), code, desc)
        if resp.status_code == 204 or not resp.content:
            return None
        return resp.json()

    async def get(self, path: str, **kw) -> Any:
        return await self.request("GET", path, **kw)

    async def post(self, path: str, **kw) -> Any:
        return await self.request("POST", path, **kw)

    async def get_range(self, path: str, start: int, end: int, **kw) -> Any:
        """QRadar paginates with an HTTP ``Range: items=a-b`` header (inclusive)."""
        headers = {**(kw.pop("headers", None) or {}), "Range": f"items={start}-{end}"}
        return await self.request("GET", path, headers=headers, **kw)

    # ─────────────────────────── system ───────────────────────────

    async def about(self) -> dict[str, Any]:
        return await self.get("/api/system/about") or {}

    async def health(self) -> dict[str, Any]:
        t0 = time.perf_counter()
        about = await self.about()
        return {
            "ok": True,
            "version": about.get("external_version") or about.get("release_name"),
            "build": about.get("build_version"),
            "fips": about.get("fips_enabled"),
            "latency_ms": int((time.perf_counter() - t0) * 1000),
            "api_version": self.api_version,
        }

    async def servers(self) -> list[dict[str, Any]]:
        return await self.get("/api/system/servers") or []

    async def deployment_hosts(self) -> list[dict[str, Any]]:
        return await self.get("/api/config/deployment/hosts", params={
            "fields": "id,hostname,status,appliance,components,average_eps,eps_allocation,"
                      "total_memory,cpus,version,private_ip,primary_server_id"}) or []

    # ─────────────────────────── ariel ───────────────────────────

    async def ariel_databases(self) -> list[str]:
        return await self.get("/api/ariel/databases") or []

    async def ariel_columns(self, database: str = "events") -> list[dict[str, Any]]:
        body = await self.get(f"/api/ariel/databases/{database}") or {}
        return body.get("columns") or []

    async def ariel_search(self, aql: str, *, max_rows: int = 200,
                           timeout_s: float = SEARCH_TIMEOUT_S,
                           on_progress=None) -> dict[str, Any]:
        """Run one AQL statement to completion and return the first ``max_rows``.

        Returns ``{"search_id", "rows", "total", "took_ms", "columns", "truncated"}``.
        """
        from . import log_sources  # local: log_sources imports this module
        aql = await log_sources.enforce(aql)
        t0 = time.perf_counter()
        created = await self.post("/api/ariel/searches", params={"query_expression": aql})
        search_id = created.get("search_id") if isinstance(created, dict) else None
        if not search_id:
            raise QRadarError(502, "ariel search did not return a search_id")
        deadline = t0 + timeout_s
        status = created.get("status")
        info: dict[str, Any] = created
        # Whatever ends the wait early (the timeout, a poll that fails, the client
        # going away and the request task being cancelled), the search is
        # cancelled on the Console too: left running it keeps a search slot busy.
        try:
            while status not in ("COMPLETED", "CANCELED", "ERROR"):
                if time.perf_counter() > deadline:
                    raise ApiError("qradar_timeout", 504, seconds=int(timeout_s))
                await asyncio.sleep(POLL_INTERVAL_S)
                info = await self.get(f"/api/ariel/searches/{search_id}") or {}
                status = info.get("status")
                if on_progress:
                    try:
                        on_progress(info)
                    except Exception:  # noqa: BLE001
                        pass
        except BaseException:
            try:
                await asyncio.shield(self.cancel_search(search_id))
            except BaseException:  # noqa: BLE001 - best effort; the original error wins
                pass
            raise
        if status != "COMPLETED":
            msgs = info.get("error_messages") or []
            detail = "; ".join(str(m.get("message") or m) for m in msgs) if msgs else status
            raise QRadarError(422 if status == "ERROR" else 502, detail, description=detail)
        total = int(info.get("record_count") or 0)
        rows: list[dict[str, Any]] = []
        if total > 0 and max_rows > 0:
            body = await self.get_range(f"/api/ariel/searches/{search_id}/results", 0, max_rows - 1,
                                        timeout=timeout_s) or {}
            # {"events": [...]} / {"flows": [...]} — one key, whatever the FROM was.
            for v in body.values():
                if isinstance(v, list):
                    rows = v
                    break
        columns = list(rows[0].keys()) if rows else []
        return {
            "search_id": search_id,
            "aql": aql,
            "rows": rows,
            "total": total,
            "columns": columns,
            "truncated": total > len(rows),
            "took_ms": int((time.perf_counter() - t0) * 1000),
        }

    async def cancel_search(self, search_id: str) -> None:
        try:
            await self.post(f"/api/ariel/searches/{search_id}", params={"status": "CANCELED"})
        except Exception as e:  # noqa: BLE001
            logger.debug("ariel_cancel_failed", extra={"search_id": search_id, "error": str(e)})

    # ─────────────────────────── offenses ───────────────────────────

    OFFENSE_FIELDS = (
        "id,description,status,magnitude,severity,credibility,relevance,"
        "offense_type,offense_source,source_network,destination_networks,"
        "start_time,last_updated_time,close_time,event_count,flow_count,"
        "device_count,category_count,categories,assigned_to,inactive,"
        "source_address_ids,local_destination_address_ids,remote_destination_count,"
        "username_count,security_category_count,rules,follow_up,protected,"
        "log_sources,domain_id,closing_reason_id,closing_user"
    )

    async def list_offenses(self, *, filter_expr: str | None = None, sort: str = "-start_time",
                            start: int = 0, end: int = 49,
                            fields: str | None = None) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"fields": fields or self.OFFENSE_FIELDS, "sort": sort}
        if filter_expr:
            params["filter"] = filter_expr
        return await self.get_range("/api/siem/offenses", start, end, params=params) or []

    async def get_offense(self, offense_id: int | str) -> dict[str, Any] | None:
        try:
            return await self.get(f"/api/siem/offenses/{offense_id}",
                                  params={"fields": self.OFFENSE_FIELDS})
        except QRadarError as e:
            if e.status == 404:
                return None
            raise

    async def offense_notes(self, offense_id: int | str) -> list[dict[str, Any]]:
        return await self.get(f"/api/siem/offenses/{offense_id}/notes") or []

    async def add_offense_note(self, offense_id: int | str, text: str) -> dict[str, Any]:
        return await self.post(f"/api/siem/offenses/{offense_id}/notes",
                               params={"note_text": text[:2000]}) or {}

    async def close_offense(self, offense_id: int | str, closing_reason_id: int) -> dict[str, Any]:
        return await self.post(f"/api/siem/offenses/{offense_id}", params={
            "status": "CLOSED", "closing_reason_id": closing_reason_id,
            "fields": self.OFFENSE_FIELDS}) or {}

    async def set_offense_follow_up(self, offense_id: int | str, follow_up: bool) -> dict[str, Any]:
        return await self.post(f"/api/siem/offenses/{offense_id}", params={
            "follow_up": "true" if follow_up else "false", "fields": self.OFFENSE_FIELDS}) or {}

    async def assign_offense(self, offense_id: int | str, username: str) -> dict[str, Any]:
        return await self.post(f"/api/siem/offenses/{offense_id}", params={
            "assigned_to": username, "fields": self.OFFENSE_FIELDS}) or {}

    async def closing_reasons(self) -> list[dict[str, Any]]:
        return await self.get("/api/siem/offense_closing_reasons") or []

    async def offense_types(self) -> list[dict[str, Any]]:
        return await self.get("/api/siem/offense_types") or []

    async def source_addresses(self, ids: list[int]) -> list[dict[str, Any]]:
        if not ids:
            return []
        expr = " or ".join(f"id={int(i)}" for i in ids[:50])
        return await self.get("/api/siem/source_addresses", params={
            "filter": expr, "fields": "id,source_ip,magnitude,event_flow_count,first_event_flow_seen,last_event_flow_seen"}) or []

    async def local_destination_addresses(self, ids: list[int]) -> list[dict[str, Any]]:
        if not ids:
            return []
        expr = " or ".join(f"id={int(i)}" for i in ids[:50])
        return await self.get("/api/siem/local_destination_addresses", params={
            "filter": expr, "fields": "id,local_destination_ip,magnitude,event_flow_count"}) or []

    # ─────────────────────────── rules ───────────────────────────

    RULE_FIELDS = "id,name,type,enabled,owner,origin,base_capacity,base_host_id,average_capacity,capacity_timestamp,creation_date,modification_date,identifier,linked_rule_identifier"

    async def list_rules(self, *, start: int = 0, end: int = 999,
                         filter_expr: str | None = None) -> list[dict[str, Any]]:
        # /analytics/rules rejects `sort` ("not supported by this endpoint",
        # QRadar 7.6 CE 2026-09-19) — sort client-side.
        params: dict[str, Any] = {"fields": self.RULE_FIELDS}
        if filter_expr:
            params["filter"] = filter_expr
        rows = await self.get_range("/api/analytics/rules", start, end, params=params) or []
        return sorted(rows, key=lambda r: str(r.get("name") or "").lower())

    async def get_rule(self, rule_id: int | str) -> dict[str, Any] | None:
        try:
            return await self.get(f"/api/analytics/rules/{rule_id}")
        except QRadarError as e:
            if e.status == 404:
                return None
            raise

    async def list_building_blocks(self, *, start: int = 0, end: int = 999) -> list[dict[str, Any]]:
        return await self.get_range("/api/analytics/building_blocks", start, end, params={
            "fields": "id,name,enabled,owner,origin,identifier,creation_date,modification_date"}) or []

    # ─────────────────────────── log sources ───────────────────────────

    LOG_SOURCE_FIELDS = ("id,name,description,type_id,enabled,status,average_eps,last_event_time,"
                         "creation_date,modified_date,auto_discovered,gateway,internal,group_ids,"
                         "target_event_collector_id,credibility,sending_ip")

    async def list_log_sources(self, *, start: int = 0, end: int = 4999) -> list[dict[str, Any]]:
        return await self.get_range("/api/config/event_sources/log_source_management/log_sources",
                                    start, end, params={"fields": self.LOG_SOURCE_FIELDS}) or []

    async def log_source_types(self) -> list[dict[str, Any]]:
        return await self.get("/api/config/event_sources/log_source_management/log_source_types",
                              params={"fields": "id,name,internal,custom"}) or []

    async def log_source_groups(self) -> list[dict[str, Any]]:
        return await self.get("/api/config/event_sources/log_source_management/log_source_groups",
                              params={"fields": "id,name,parent_id"}) or []

    # ─────────────────────────── reference data ───────────────────────────

    async def reference_sets(self) -> list[dict[str, Any]]:
        return await self.get("/api/reference_data/sets", params={
            "fields": "name,element_type,number_of_elements,timeout_type,time_to_live"}) or []


# ─────────────────────────── singleton ───────────────────────────


def _verify_option() -> bool | str:
    ca = _env("RST_QRADAR_CA_CERT")
    if ca:
        return ca
    raw = _env("RST_QRADAR_VERIFY_CERTS").lower()
    # Security note: TLS verification is OPT-IN, not the default. QRadar Consoles
    # almost always ship a self-signed cert, so verifying by default would break
    # the common on-prem deployment on first connect. The tradeoff is that the
    # SEC token rides an unverified channel unless the operator turns verification
    # on (RST_QRADAR_VERIFY_CERTS=1, plus RST_QRADAR_CA_CERT for a self-signed
    # Console). get_client() logs a loud warning whenever it is left off.
    return raw in ("1", "true", "yes")


def get_client() -> QRadarClient:
    """Process-wide client; raises ``qradar_not_configured`` when unset."""
    global _client
    if _client is None:
        if not configured():
            raise ApiError("qradar_not_configured", 503)
        verify = _verify_option()
        if verify is False:
            logger.warning(
                "qradar_tls_verify_disabled: QRadar TLS certificate verification is OFF — "
                "the SEC token is sent over an unverified TLS channel and can be captured by "
                "a man-in-the-middle on the path to the Console. Set RST_QRADAR_VERIFY_CERTS=1 "
                "(and RST_QRADAR_CA_CERT=<ca.pem> for a self-signed Console) to enable it."
            )
        _client = QRadarClient(
            base_url(), _env("QRADAR_SEC_TOKEN"),
            api_version=_env("QRADAR_API_VERSION") or DEFAULT_API_VERSION,
            verify=verify,
        )
    return _client


def reset_client() -> QRadarClient | None:
    global _client
    old, _client = _client, None
    return old


def build_client(url: str, token: str, *, api_version: str | None = None,
                 verify: bool | str | None = None) -> QRadarClient:
    """Throwaway client for the settings-page connection test (not the singleton)."""
    return QRadarClient(url, token, api_version=api_version or DEFAULT_API_VERSION,
                        verify=_verify_option() if verify is None else verify)


async def ping() -> dict[str, Any]:
    """Health probe used by /readyz and the posture page: never raises."""
    if not configured():
        return {"ok": False, "reason": "not_configured"}
    try:
        return await get_client().health()
    except QRadarError as e:
        return {"ok": False, "reason": e.message, "status": e.status}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "reason": str(e)[:200]}


def friendly_error(e: Exception) -> ApiError:
    """Normalize anything raised while talking to QRadar into an ApiError."""
    if isinstance(e, ApiError):
        return e
    if isinstance(e, QRadarError):
        return e.to_api_error()
    if isinstance(e, asyncio.TimeoutError):
        return ApiError("qradar_timeout", 504, seconds=int(SEARCH_TIMEOUT_S))
    return ApiError("qradar_request_failed", 502, reason=str(e)[:300])
