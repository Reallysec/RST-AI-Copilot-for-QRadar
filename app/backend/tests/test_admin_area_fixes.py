# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Admin-area regressions: QRadar test fallback, audit outcome/trend/kind, self
demotion and self password reset, provider field stripping, provider key
rename + encryption at rest, effective audit default."""
import asyncio
import json
from datetime import datetime, timedelta, timezone

import pytest
import yaml

from backend import audit, audit_routes, docstore, llm_router, main, settings
from backend.api_errors import ApiError
from backend.schemas import UserUpdateRequest


# ── QRadar connection test ─────────────────────────────────────────────


class _FakeClient:
    def __init__(self, url, token):
        self.url, self.token = url, token

    async def health(self):
        return {"version": "7.5"}

    async def get_range(self, *_a, **_kw):
        return []

    async def aclose(self):
        pass


@pytest.fixture
def qradar_env(monkeypatch):
    monkeypatch.setenv("QRADAR_URL", "https://saved.example")
    monkeypatch.setenv("QRADAR_SEC_TOKEN", "saved-token")
    monkeypatch.setattr(main, "require_admin", lambda r: None)
    seen = {}

    def _build(url, token, **_kw):
        seen["url"], seen["token"] = url, token
        return _FakeClient(url, token)

    monkeypatch.setattr(main.qradar_client, "build_client", _build)
    return seen


def test_qradar_test_cleared_fields_do_not_fall_back(qradar_env):
    r = asyncio.run(main.test_qradar_connection({"url": "", "token": "<set · 11 chars>"}, None))
    assert r["ok"] is False and r["code"] == "qradar_not_configured"
    r = asyncio.run(main.test_qradar_connection({"url": "https://x.example", "token": ""}, None))
    assert r["ok"] is False and r["code"] == "qradar_not_configured"


def test_qradar_test_sentinel_and_omitted_use_saved(qradar_env):
    # The saved token is only dialled at the saved Console, never at a new host.
    r = asyncio.run(main.test_qradar_connection({"url": "https://new.example", "token": "<set · 11 chars>"}, None))
    assert (r["ok"], r["code"]) == (False, "secret_reentry_required")
    r = asyncio.run(main.test_qradar_connection({"url": "https://saved.example/", "token": "<set · 11 chars>"}, None))
    assert r["ok"] is True
    assert qradar_env == {"url": "https://saved.example/", "token": "saved-token"}
    assert asyncio.run(main.test_qradar_connection({}, None))["ok"] is True
    assert qradar_env["url"] == "https://saved.example"


def test_qradar_test_failure_carries_code(qradar_env, monkeypatch):
    async def _boom(self):
        raise ApiError("qradar_unreachable", 502)

    monkeypatch.setattr(_FakeClient, "health", _boom)
    r = asyncio.run(main.test_qradar_connection({}, None))
    assert r["ok"] is False and r["code"] == "qradar_unreachable" and r["params"] == {}


# ── audit events: outcome aliases, trend buckets, kind=llm ─────────────


@pytest.fixture
def audit_db(tmp_path, monkeypatch):
    docstore.reset_for_tests(str(tmp_path / "t.db"))
    monkeypatch.setattr(audit_routes, "require_admin", lambda r: None)

    def put(i, ts, action="generate", outcome="success"):
        doc = {"@timestamp": ts.isoformat(), "action": action, "outcome": outcome}
        docstore._put(audit.KIND, f"e{i}", doc, owner=None, ts=ts.timestamp())
    return put


def test_failed_outcomes_are_one_bucket(audit_db):
    now = datetime.now(timezone.utc)
    for i, oc in enumerate(["fail", "failure", "error", "success"]):
        audit_db(i, now - timedelta(minutes=5 + i), outcome=oc)
    r = asyncio.run(audit_routes.audit_events(None, size=50))
    by = {o["key"]: o["count"] for o in r["summary"]["by_outcome"]}
    assert by == {"fail": 3, "success": 1}
    assert sum(b["failed"] for b in r["summary"]["over_time"]) == 3
    r = asyncio.run(audit_routes.audit_events(None, outcome="fail", size=50))
    assert r["total"] == 3


def test_trend_bucket_uses_rounded_origin(audit_db):
    # 7-day window → daily buckets starting at midnight. An event at 01:00 on
    # the last day must land in that day, not the one before.
    hi = datetime(2026, 9, 10, 12, 0, tzinfo=timezone.utc)
    lo = hi - timedelta(days=7)  # 2026-09-03 12:00 → buckets from 09-03 00:00
    ev = datetime(2026, 9, 10, 1, 0, tzinfo=timezone.utc)
    audit_db(1, ev)
    r = asyncio.run(audit_routes.audit_events(None, from_ts=lo.isoformat(), to_ts=hi.isoformat(), size=50))
    hit = [b for b in r["summary"]["over_time"] if b["count"]]
    assert [b["ts"] for b in hit] == ["2026-09-10T00:00:00+00:00"]


def test_kind_llm_keeps_model_calls_only(audit_db):
    now = datetime.now(timezone.utc)
    for i, act in enumerate(["generate", "execute", "login", "settings.save", "triage_batch"]):
        audit_db(i, now - timedelta(minutes=5 + i), action=act)
    r = asyncio.run(audit_routes.audit_events(None, kind="llm", size=50))
    assert r["total"] == 2
    assert {a["key"] for a in r["summary"]["by_action"]} == {"generate", "triage_batch"}


# ── users: self demotion / self password reset ─────────────────────────


@pytest.fixture
def users_env(monkeypatch):
    monkeypatch.setattr(main, "require_admin", lambda r: None)
    monkeypatch.setattr(main, "current_user", lambda r: {"username": "alice", "source": "password"})
    monkeypatch.setattr(main.user_db, "update_user", lambda *a, **kw: None)
    monkeypatch.setattr(main, "_users_payload", lambda: {"users": []})
    revoked, cookies = [], []
    monkeypatch.setattr(main.session_store, "revoke_all", lambda name: revoked.append(name))
    monkeypatch.setattr(main.session_auth, "set_session_cookie", lambda resp, req, name: cookies.append(name))
    return revoked, cookies


def test_cannot_demote_self(users_env):
    with pytest.raises(ApiError) as ei:
        asyncio.run(main.users_update("alice", UserUpdateRequest(role="analyst"), None))
    assert ei.value.code == "cannot_demote_self"


def test_reset_own_password_reissues_cookie(users_env):
    revoked, cookies = users_env
    resp = asyncio.run(main.users_update("alice", UserUpdateRequest(password="new-password-1"), None))
    assert revoked == ["alice"] and cookies == ["alice"]
    assert json.loads(resp.body) == {"users": []}


def test_reset_other_password_no_cookie(users_env):
    _, cookies = users_env
    out = asyncio.run(main.users_update("bob", UserUpdateRequest(password="new-password-1"), None))
    assert cookies == [] and out == {"users": []}


# ── /api/llm/providers field stripping ─────────────────────────────────


class _StubRouter:
    def status(self):
        return {"strategy": "failover", "providers": [{
            "id": "p", "enabled": True, "base_url": "https://x", "api_key_last4": "abcd",
            "last_error": "boom", "api_version": "", "total_calls": 3,
        }]}


@pytest.mark.parametrize("admin", [True, False])
def test_llm_providers_strips_for_non_admin(monkeypatch, admin):
    monkeypatch.setattr(main.llm_router, "get_router", lambda: _StubRouter())
    monkeypatch.setattr(main, "is_admin", lambda r: admin)
    p = asyncio.run(main.llm_providers_status(None))["providers"][0]
    assert p["enabled"] is True and p["total_calls"] == 3
    assert ("base_url" in p) is admin and ("api_key_last4" in p) is admin and ("last_error" in p) is admin


# ── provider save: rename keeps key, key encrypted, legacy plaintext read ──


def _entry(pid, **kw):
    return {"id": pid, "base_url": "https://llm.example/v1", "model": "m", "api_key": "", **kw}


def test_provider_rename_and_encryption(tmp_path, monkeypatch):
    cfg = tmp_path / "llm_providers.yml"
    monkeypatch.setenv("RST_LLM_CONFIG", str(cfg))
    monkeypatch.setenv("RST_SECRET_KEY_FILE", str(tmp_path / "key"))
    monkeypatch.delenv("RST_SECRET_KEY", raising=False)
    # Legacy plaintext file still loads.
    cfg.write_text(yaml.safe_dump({"providers": [_entry("old", api_key="sk-secret-1234")]}), encoding="utf-8")
    llm_router.reset()
    assert llm_router.get_router()._providers[0].api_key == "sk-secret-1234"

    with pytest.raises(ValueError):
        llm_router.save_providers([_entry("new")])  # rename without original_id
    st = llm_router.save_providers([_entry("new", original_id="old")])
    assert st["providers"][0]["api_key_last4"] == "1234"

    raw = yaml.safe_load(cfg.read_text(encoding="utf-8"))
    stored = raw["providers"][0]["api_key"]
    assert stored.startswith("enc:v1:") and "sk-secret" not in cfg.read_text(encoding="utf-8")
    assert not (tmp_path / "llm_providers.yml.tmp").exists()
    llm_router.reset()
    assert llm_router.get_router()._providers[0].api_key == "sk-secret-1234"
    llm_router.reset()


# ── effective audit default ────────────────────────────────────────────


@pytest.mark.parametrize("val", [None, ""])
def test_audit_enabled_default_on(monkeypatch, val):
    if val is None:
        monkeypatch.delenv("RST_AUDIT_ENABLED", raising=False)
    else:
        monkeypatch.setenv("RST_AUDIT_ENABLED", val)
    assert audit.is_enabled() is True
    assert settings.snapshot()["audit.enabled"] == "true"


def test_settings_save_failure_outcome_is_fail():
    src = open(main.__file__, encoding="utf-8").read()
    assert 'outcome="failure"' not in src
