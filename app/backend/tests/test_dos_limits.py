# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Limits that keep one request from stalling or exhausting the gateway or QRadar."""
import asyncio
import time

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from backend import aql, field_masking, investigate, qradar_client, rate_limit
from backend.api_errors import ApiError
from backend.body_limit import BodyLimitMiddleware
from backend.offenses import store
from backend.schemas import LoginRequest


# ─── masking: linear time, and a cut that leaves no half token ───

def test_masking_long_field_is_fast():
    for pattern in ("a.", "1.", "a ", "x@" ):
        doc = {"m": pattern * 1_000_000}
        t0 = time.perf_counter()
        field_masking.mask_doc(doc, mode="cloud")
        assert time.perf_counter() - t0 < 2, pattern


def test_email_still_masked():
    out = field_masking.mask_doc({"m": "mail alice@corp.example.com now"}, mode="cloud")["m"]
    assert "alice@" not in out and "corp.example.com" in out


def test_cut_drops_the_partial_token():
    s = "x " * (field_masking.MAX_FIELD_CHARS // 2 - 2) + "10.20.30.40" * 10
    out = field_masking.mask_doc({"m": s}, mode="cloud")["m"]
    assert out.endswith(field_masking.TRUNCATED)
    assert "10.20" not in out and len(out) <= field_masking.MAX_FIELD_CHARS + len(field_masking.TRUNCATED)


# ─── time-series buckets ───

def test_bucket_count_is_capped():
    lo = -62_000_000_000  # year ~0004
    hi = 253_000_000_000  # year ~9987
    starts = store.bucket_starts(lo, hi, 86_400, 0)
    assert len(starts) <= store.MAX_BUCKETS + 1
    assert starts[-1] <= time.time() + 86_400


def test_normal_window_keeps_every_bucket():
    hi = time.time()
    starts = store.bucket_starts(hi - 7 * 86_400, hi, 3_600, 0)
    assert 168 <= len(starts) <= 170


# ─── AQL time window ───

BODY = "SELECT sourceip FROM events"


@pytest.mark.parametrize("clause", ["LAST 90 DAYS", "LAST 1000 HOURS", "START 0 STOP 1789750000000",
                                    "START '2020-01-01 00:00' STOP '2026-01-01 00:00'"])
def test_long_window_refused_at_run(clause):
    with pytest.raises(ApiError) as e:
        aql.prepare(f"{BODY} {clause}", rows=10)
    assert e.value.code == "aql_window_too_long"


@pytest.mark.parametrize("clause", ["LAST 7 DAYS", "LAST 30 DAYS", "START 1789750000000 STOP 1789753600000"])
def test_normal_window_runs(clause):
    assert aql.prepare(f"{BODY} {clause}", rows=10)[0].endswith(clause)


def test_long_window_is_still_generated():
    # Generation keeps it (it can be opened in the Console); only running refuses.
    out, _ = aql.apply_window(f"{BODY} LAST 90 DAYS", None, None)
    assert out.endswith("LAST 90 DAYS")


def test_picker_window_over_cap_refused():
    with pytest.raises(ApiError):
        aql.prepare(BODY, rows=10, since="2020-01-01T00:00:00Z", until="2026-01-01T00:00:00Z")


def test_offense_event_span_capped():
    now_ms = int(time.time() * 1000)
    b = investigate.time_bounds_ms({"start_time": 0, "last_updated_time": now_ms}, 99_999_999)
    assert b["stop_ms"] - b["start_ms"] <= investigate.MAX_SPAN_MS


# ─── Ariel searches are cancelled when the wait ends early ───

class _Fake(qradar_client.QRadarClient):
    def __init__(self, fail_poll: bool):
        self.cancelled: list[str] = []
        self.fail_poll = fail_poll

    async def post(self, path, params=None, **kw):
        if path == "/api/ariel/searches":
            return {"search_id": "s1", "status": "EXECUTE"}
        self.cancelled.append(path)
        return {}

    async def get(self, path, params=None, **kw):
        if self.fail_poll:
            raise qradar_client.QRadarError(500, "boom")
        await asyncio.sleep(10)


def _no_scope(monkeypatch):
    from backend import log_sources

    async def same(q):
        return q
    monkeypatch.setattr(log_sources, "enforce", same)
    monkeypatch.setattr(qradar_client, "POLL_INTERVAL_S", 0)


def test_search_cancelled_when_poll_fails(monkeypatch):
    _no_scope(monkeypatch)
    c = _Fake(fail_poll=True)
    with pytest.raises(qradar_client.QRadarError):
        asyncio.run(c.ariel_search(BODY))
    assert c.cancelled == ["/api/ariel/searches/s1"]


def test_search_cancelled_when_request_goes_away(monkeypatch):
    _no_scope(monkeypatch)
    c = _Fake(fail_poll=False)

    async def run():
        task = asyncio.create_task(c.ariel_search(BODY))
        await asyncio.sleep(0.05)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    asyncio.run(run())
    assert c.cancelled == ["/api/ariel/searches/s1"]


# ─── request bodies ───

def _app():
    app = FastAPI()

    @app.post("/echo")
    async def echo(request: Request):
        return {"n": len(await request.body())}

    @app.post("/api/admin/content/import")
    async def big(request: Request):
        return {"n": len(await request.body())}

    app.add_middleware(BodyLimitMiddleware)
    return TestClient(app)


def test_oversized_body_refused(monkeypatch):
    monkeypatch.setenv("RST_MAX_BODY_BYTES", "1000")
    c = _app()
    assert c.post("/echo", content=b"x" * 999).json() == {"n": 999}
    r = c.post("/echo", content=b"x" * 1001)
    assert r.status_code == 413 and r.json()["code"] == "payload_too_large"


def test_chunked_body_cut_off(monkeypatch):
    monkeypatch.setenv("RST_MAX_BODY_BYTES", "1000")

    def chunks():
        for _ in range(5):
            yield b"x" * 400
    r = _app().post("/echo", content=chunks())
    assert r.status_code == 413


def test_content_import_gets_its_own_limit(monkeypatch):
    monkeypatch.setenv("RST_MAX_BODY_BYTES", "1000")
    assert _app().post("/api/admin/content/import", content=b"x" * 5000).json() == {"n": 5000}


def test_login_fields_bounded():
    with pytest.raises(ValueError):
        LoginRequest(username="admin", password="x" * 2000)


# ─── notification pushes are throttled ───

def test_notify_routes_have_buckets():
    rate_limit.reload()
    for path in ("/api/investigate-alert/notify", "/api/triage/escalate"):
        assert rate_limit._resolve_bucket(path) is not None
