# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Findings from the automated review of the step-7 audit fixes."""
import asyncio
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from starlette.datastructures import Headers

from backend import aql, auth, main, settings
from backend.api_errors import ApiError
from backend.field_masking import MODE_CLOUD, ip_rewritten_by


def _req(headers, peer="172.18.0.6"):
    return SimpleNamespace(headers=Headers(headers), client=SimpleNamespace(host=peer))


# --- client IP: the address must come with the secret ------------------------

def test_bare_client_ip_header_from_an_old_caddyfile_is_ignored(monkeypatch):
    monkeypatch.setenv("RST_GATEWAY_SHARED_SECRET", "s3cret")
    # Old Caddyfile: injects the token, passes the client's own header through.
    r = _req({"X-RST-Gateway-Token": "s3cret", "X-RST-Client-IP": "127.0.0.1",
              "X-Forwarded-For": "198.51.100.7"})
    assert auth.client_ip_from_request(r) == "198.51.100.7"


def test_client_ip_with_the_wrong_secret_is_ignored(monkeypatch):
    monkeypatch.setenv("RST_GATEWAY_SHARED_SECRET", "s3cret")
    r = _req({"X-RST-Gateway-Token": "s3cret", "X-RST-Client-IP": "127.0.0.1 guess"})
    assert auth.client_ip_from_request(r) == "172.18.0.6"


def test_signed_client_ip_must_be_an_address(monkeypatch):
    monkeypatch.setenv("RST_GATEWAY_SHARED_SECRET", "s3cret")
    r = _req({"X-RST-Gateway-Token": "s3cret", "X-RST-Client-IP": "evil s3cret"})
    assert auth.client_ip_from_request(r) == "172.18.0.6"


# --- masking guard -------------------------------------------------------------

@pytest.mark.parametrize("q", [
    'SELECT LONG("sourceip") FROM events',
    'SELECT REPLACEALL(\'\\.\', STR("destinationip"), \'-\') FROM events',
    "SELECT REPLACEALL('\\.', '10.20.30.40', '-') AS x FROM events",
    "SELECT CONCAT('ip=', 'fe80::1') FROM events",
])
def test_quoted_columns_and_resolved_literals_are_caught(q):
    assert ip_rewritten_by(q, MODE_CLOUD) is not None


@pytest.mark.parametrize("q", [
    "SELECT sourceip FROM events WHERE sourceip IN (SELECT destinationip FROM events LAST 1 HOURS)",
    "SELECT * FROM events WHERE sourceip IN ('10.1.1.1', '10.1.1.2')",
    "SELECT * FROM events WHERE NOT (sourceip = '10.1.1.1')",
    "SELECT * FROM events WHERE INCIDR('10.0.0.0/8', sourceip)",
])
def test_filters_that_do_not_rewrite_pass(q):
    assert ip_rewritten_by(q, MODE_CLOUD) is None


# --- cleared address -----------------------------------------------------------

def test_clearing_the_address_does_not_let_the_secret_follow_a_new_one(monkeypatch):
    monkeypatch.setenv("QRADAR_URL", "")
    monkeypatch.setenv("QRADAR_SEC_TOKEN", "saved-token")
    with pytest.raises(ApiError) as e:
        settings._require_secret_with_new_origin({"qradar.url": "https://attacker.example"})
    assert e.value.code == "secret_reentry_required"
    settings._require_secret_with_new_origin(
        {"qradar.url": "https://attacker.example", "qradar.token": "new-token"})


# --- time window ---------------------------------------------------------------

@pytest.mark.parametrize("clause", [
    "START '2026/01/01 00:00' STOP '2026/03/01 00:00'",
    "START '2026:01:01-00:00:00' STOP '2026:03:01-00:00:00'",
    "START '2026-01-01T00:00:00Z' STOP '2026-03-01T00:00:00Z'",
])
def test_other_ariel_time_formats_are_measured(clause):
    with pytest.raises(ApiError) as e:
        aql.check_window(f"SELECT * FROM events {clause}")
    assert e.value.code == "aql_window_too_long"


def test_unreadable_or_misplaced_time_clause_is_refused():
    for q in ("SELECT * FROM events START 'next tuesday' STOP 'now'",
              "SELECT * FROM events LAST 90 DAYS LIMIT 10",
              "SELECT * FROM events LAST 2 WEEKS"):
        with pytest.raises(ApiError) as e:
            aql.check_window(q)
        assert e.value.code == "aql_window_unreadable", q


def test_ordinary_windows_still_pass():
    for q in ("SELECT * FROM events LAST 7 DAYS",
              "SELECT * FROM events START '2026/01/01 00:00' STOP '2026/01/02 00:00'",
              "SELECT LAST(sourceip) FROM events GROUP BY qid LAST 1 HOURS",
              "SELECT * FROM events WHERE payload ILIKE '%LAST 5 rows%'",
              "SELECT * FROM events"):
        aql.check_window(q)


# --- /readyz -----------------------------------------------------------------

def _probe(monkeypatch, result, delay=0.0, calls=None):
    async def _ping():
        if calls is not None:
            calls.append(1)
        await asyncio.sleep(delay)
        return result
    monkeypatch.setattr(main.qradar_client, "ping", _ping)
    monkeypatch.setattr(main, "_ready_cache", None)


def test_forged_sso_identity_does_not_unlock_readyz_details(monkeypatch):
    monkeypatch.setenv("RST_GATEWAY_SHARED_SECRET", "s3cret")
    monkeypatch.setattr(main, "current_user", lambda r: {"username": "x", "source": "sso"})
    _probe(monkeypatch, {"ok": True, "version": "7.5.0 UP9"})
    c = TestClient(main.app)
    assert "qradar_version" not in c.get("/readyz").json()
    monkeypatch.setattr(main, "_ready_cache", None)
    body = c.get("/readyz", headers={"X-RST-Gateway-Token": "s3cret"}).json()
    assert body["qradar_version"] == "7.5.0 UP9"


def test_concurrent_readyz_calls_share_one_probe(monkeypatch):
    calls = []
    _probe(monkeypatch, {"ok": True}, delay=0.05, calls=calls)

    async def burst():
        class _R:
            headers = Headers({})
            client = None
            cookies = {}
        monkeypatch.setattr(main, "current_user", lambda r: None)
        await asyncio.gather(*(main.readyz(_R()) for _ in range(8)))
    monkeypatch.setattr(main, "_ready_lock", asyncio.Lock())
    asyncio.run(burst())
    assert len(calls) == 1


# --- second review round -------------------------------------------------------

def test_parenthesis_inside_a_quoted_name_does_not_end_the_scan():
    assert ip_rewritten_by('SELECT CONCAT("a)b", sourceip) FROM events', MODE_CLOUD) == "CONCAT"
    assert ip_rewritten_by("SELECT CONCAT('x)', '10.20.30.40') FROM events", MODE_CLOUD) == "CONCAT"


@pytest.mark.parametrize("clause,ok", [
    ("START PARSEDATETIME('90 days ago')", False),
    ("START PARSEDATETIME('2 hours ago') STOP PARSEDATETIME('now')", True),
    ("START '2026/01/01-00:00:00' STOP '2026/01/02-00:00:00'", True),
    ("START '2026/01/01-00:00:00' STOP '2026/03/02-00:00:00'", False),
    ("START '2026-01-01 00:00z' STOP '2026-01-02 00:00Z'", True),
])
def test_more_ariel_window_forms_are_measured(clause, ok):
    q = f"SELECT * FROM events {clause}"
    if ok:
        aql.check_window(q)
    else:
        with pytest.raises(ApiError) as e:
            aql.check_window(q)
        assert e.value.code == "aql_window_too_long"


def test_start_without_stop_runs_to_now(monkeypatch):
    from datetime import datetime, timedelta, timezone
    recent = (datetime.now(timezone.utc) - timedelta(hours=3)).strftime("%Y-%m-%d %H:%M")
    aql.check_window(f"SELECT * FROM events START '{recent}'")
    with pytest.raises(ApiError):
        aql.check_window("SELECT * FROM events START '2020-01-01 00:00'")


def test_unknown_parsedatetime_text_is_refused():
    with pytest.raises(ApiError) as e:
        aql.check_window("SELECT * FROM events START PARSEDATETIME('last christmas')")
    assert e.value.code == "aql_window_unreadable"


def test_non_ascii_secret_headers_do_not_crash(monkeypatch):
    monkeypatch.setenv("RST_GATEWAY_SHARED_SECRET", "s3cret")
    r = _req({"X-RST-Gateway-Token": "s3cret", "X-RST-Client-IP": "127.0.0.1 sécret",
              "X-Forwarded-For": "198.51.100.7"})
    assert auth.client_ip_from_request(r) == "198.51.100.7"
    r = _req({"X-RST-Gateway-Token": "sécret"})
    assert auth._via_proxy(r) is False
    monkeypatch.setattr(main, "current_user", lambda r: {"username": "x", "source": "sso"})
    _probe(monkeypatch, {"ok": True, "version": "v"})
    resp = TestClient(main.app).get("/readyz", headers={"X-RST-Gateway-Token": "s\xe9cret".encode("latin-1")})
    assert resp.status_code == 200 and "qradar_version" not in resp.json()
