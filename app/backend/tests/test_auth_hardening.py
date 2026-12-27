# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Client IP comes from our own proxy only; login budgets resist lockout."""
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from starlette.datastructures import Headers

from backend import auth, main, session_auth


def _req(headers, peer="203.0.113.9"):
    return SimpleNamespace(headers=Headers(headers), client=SimpleNamespace(host=peer))


# ─── client IP ───

def test_forwarding_headers_ignored_without_proxy_secret(monkeypatch):
    monkeypatch.delenv("RST_GATEWAY_SHARED_SECRET", raising=False)
    assert auth.client_ip_from_request(_req({"X-Forwarded-For": "127.0.0.1"})) == "203.0.113.9"
    assert auth.client_ip_from_request(_req({"X-RST-Client-IP": "127.0.0.1"})) == "203.0.113.9"


def test_forwarding_headers_ignored_with_wrong_secret(monkeypatch):
    monkeypatch.setenv("RST_GATEWAY_SHARED_SECRET", "s3cret")
    r = _req({"X-RST-Gateway-Token": "nope", "X-Forwarded-For": "127.0.0.1"})
    assert auth.client_ip_from_request(r) == "203.0.113.9"


def test_caddy_client_ip_used_through_the_proxy(monkeypatch):
    monkeypatch.setenv("RST_GATEWAY_SHARED_SECRET", "s3cret")
    # Behind oauth2-proxy the last X-Forwarded-For hop is Caddy's container.
    r = _req({"X-RST-Gateway-Token": "s3cret", "X-RST-Client-IP": "198.51.100.7 s3cret",
              "X-Forwarded-For": "198.51.100.7, 172.18.0.5"}, peer="172.18.0.6")
    assert auth.client_ip_from_request(r) == "198.51.100.7"
    r = _req({"X-RST-Gateway-Token": "s3cret", "X-Forwarded-For": "1.1.1.1, 198.51.100.7"}, peer="172.18.0.6")
    assert auth.client_ip_from_request(r) == "198.51.100.7"


def test_forged_loopback_does_not_unlock_factory_password(monkeypatch):
    monkeypatch.delenv("RST_GATEWAY_SHARED_SECRET", raising=False)
    monkeypatch.delenv("RST_ADMIN_PASSWORD_HASH", raising=False)
    monkeypatch.delenv("RST_ALLOW_DEFAULT_PASSWORD", raising=False)
    monkeypatch.setenv("RST_USER_DB_URL", "")
    session_auth._reset_throttle_for_tests()
    c = TestClient(main.app, client=("203.0.113.9", 50000))
    r = c.post("/api/auth/login", json={"username": "admin", "password": "Admin@123"},
               headers={"X-Forwarded-For": "127.0.0.1"})
    assert (r.status_code, r.json()["code"]) == (403, "default_password_refused")


# ─── login budgets ───

@pytest.fixture
def fresh():
    session_auth._reset_throttle_for_tests()
    yield
    session_auth._reset_throttle_for_tests()


def test_one_source_cannot_lock_the_account_for_everyone(fresh):
    for _ in range(10):
        session_auth.record_failure("198.51.100.1", "admin")
    assert session_auth.throttled("198.51.100.1", "admin")
    assert not session_auth.throttled("198.51.100.2", "admin")


def test_spread_out_guessing_still_hits_the_account_budget(fresh):
    for i in range(100):
        session_auth.record_failure(f"10.0.{i // 250}.{i % 250}", "admin")
    assert session_auth.throttled("198.51.100.2", "admin")


def test_a_good_login_keeps_the_account_count(fresh):
    for i in range(99):
        session_auth.record_failure(f"10.0.{i // 250}.{i % 250}", "admin")
    session_auth.clear_failures("198.51.100.2", "admin")
    session_auth.record_failure("10.9.9.9", "admin")
    assert session_auth.throttled("198.51.100.3", "admin")
