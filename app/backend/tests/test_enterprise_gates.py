# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""The Enterprise-only capabilities are gated in code, not only declared
(license_state.ENTERPRISE_FEATURES):

  * agentic_investigation — multi-round investigation; falls back to single-round
  * incident_report   — /api/report/incident
  * scheduled_reports — ee/report_scheduler
  * audit_forwarding, llm_failover, sso_oidc, offline_issuance

Without a license (or with one not in good standing) the install is the open
source edition: these are gated, everything else is free.

The gates degrade rather than fail: an unentitled install keeps answering on one
provider. SSO, audit forwarding and activation are tested in ee/. An offline `.lic` for an unentitled tier is
refused at activation (defence in depth over the licence server's own gate).
"""
import pytest

from backend import auth, license_state, llm_router


@pytest.fixture
def entitle(monkeypatch):
    """Control what the licence entitles, without a real licence payload."""
    def _set(*features):
        monkeypatch.setattr(license_state, "premium_entitled",
                            lambda f: f in features)
    return _set


def _provider(pid, enabled=True):
    return llm_router.Provider(
        id=pid, kind="openai", base_url="https://example/v1", api_key="k",
        model="m", enabled=enabled,
    )


def test_llm_failover_unentitled_keeps_one_provider(entitle):
    entitle()
    kept = llm_router._gate_failover([_provider("a"), _provider("b"), _provider("c")])
    assert [p.id for p in kept] == ["a"]


def test_llm_failover_unentitled_keeps_the_first_ENABLED_provider(entitle):
    """Dropping to a disabled provider would take the gateway off the air."""
    entitle()
    kept = llm_router._gate_failover([_provider("a", enabled=False), _provider("b")])
    assert [p.id for p in kept] == ["b"]


def test_llm_failover_entitled_keeps_the_whole_chain(entitle):
    entitle("llm_failover")
    kept = llm_router._gate_failover([_provider("a"), _provider("b")])
    assert [p.id for p in kept] == ["a", "b"]


def test_single_provider_is_never_gated(entitle):
    """One provider is not failover, so the gate must not touch it."""
    entitle()
    assert [p.id for p in llm_router._gate_failover([_provider("solo")])] == ["solo"]


def test_sso_compose_keeps_the_user_database_out():
    """deploy.sh writes RST_USER_DB_URL=…@userdb into .env, a service this stack
    does not run; reading it would leave nobody able to sign in after a lapse."""
    from pathlib import Path

    compose = Path(__file__).resolve().parents[3] / "docker-compose.sso.yml"
    if not compose.exists():
        pytest.skip("run from a full checkout")
    assert "      - RST_USER_DB_URL=\n" in compose.read_text(encoding="utf-8")


# ── ee/ — the open source tree has none ──────────────────────────────────────

def test_without_ee_it_is_an_install_nobody_activated(monkeypatch):
    import asyncio

    from backend import feature_unlock, heartbeat

    monkeypatch.undo()  # drop conftest's "everything entitled" stub
    monkeypatch.setattr(feature_unlock, "EE_INSTALLED", False)
    monkeypatch.setenv("RST_UPDATE_CHECK", "0")
    asyncio.run(license_state.initial_load())
    assert license_state.get_state()["status"] == "unactivated"
    assert license_state.edition() == "community"
    assert license_state.is_licensed() is license_state.is_offline() is False
    assert not any(map(license_state.premium_entitled, license_state.ENTERPRISE_FEATURES))
    assert feature_unlock.load_premium("alert_triage")  # the engines are free
    license_state.report_release_verify_failed("forged")  # nobody to tell
    assert asyncio.run(heartbeat.heartbeat_once()) is False


def test_without_ee_the_incident_report_answers_403(monkeypatch):
    import asyncio

    from backend import feature_unlock, offense_routes
    from backend.api_errors import ApiError

    monkeypatch.setattr(feature_unlock, "EE_INSTALLED", False)
    req = offense_routes.IncidentReportRequest(investigation={"alert_type": "T"})
    with pytest.raises(ApiError) as e:
        asyncio.run(offense_routes.incident_report_endpoint(req, None))
    assert (e.value.status_code, e.value.code) == (403, "incident_report_needs_enterprise")


def test_core_reaches_ee_only_through_load_ee():
    """A direct import would break the open source build at start-up."""
    import re
    from pathlib import Path

    backend = Path(auth.__file__).parent
    direct = re.compile(r"^\s*(from (\.+|backend\.)ee\b|from (\.+|backend) import .*\bee\b|import backend\.ee)", re.M)
    core = [p for p in backend.rglob("*.py") if not {"ee", "tests"} & set(p.relative_to(backend).parts)]
    assert [p.name for p in core if direct.search(p.read_text(encoding="utf-8"))] == []


@pytest.mark.parametrize("ee,flag,entitled,expected", [
    (True, "", True, True), (True, "0", True, False), (False, "", True, False),
    # Multi-round investigation is Enterprise: unlicensed, the single-round one answers.
    (True, "", False, False),
])
def test_investigation_is_single_step_without_the_agentic_module(monkeypatch, ee, flag, entitled, expected):
    import os
    from types import SimpleNamespace

    from backend import feature_unlock, offense_routes

    module = SimpleNamespace(agentic_enabled=lambda: os.environ["RST_AGENTIC_INVESTIGATE"] != "0")
    monkeypatch.setenv("RST_AGENTIC_INVESTIGATE", flag)
    monkeypatch.setattr(feature_unlock, "load_ee", lambda _name: module if ee else None)
    monkeypatch.setattr(license_state, "premium_entitled",
                        lambda f: entitled and f == "agentic_investigation")
    assert (offense_routes._agentic_module() is module) is expected


def test_incident_report_needs_the_entitlement(monkeypatch):
    import asyncio
    from types import SimpleNamespace

    from backend import feature_unlock, offense_routes
    from backend.api_errors import ApiError

    async def _report(**_k):
        return {"markdown": "# r", "investigation": {}}

    real_load_ee = feature_unlock.load_ee
    module = SimpleNamespace(generate_incident_report=_report)
    monkeypatch.setattr(feature_unlock, "load_ee",
                        lambda name: module if name == "incident_report" else real_load_ee(name))
    req = offense_routes.IncidentReportRequest(investigation={"alert_type": "T"})

    monkeypatch.setattr(license_state, "premium_entitled", lambda _f: False)
    with pytest.raises(ApiError) as e:
        asyncio.run(offense_routes.incident_report_endpoint(req, None))
    assert (e.value.status_code, e.value.code) == (403, "incident_report_needs_enterprise")

    monkeypatch.setattr(license_state, "premium_entitled", lambda f: f == "incident_report")
    monkeypatch.setattr(offense_routes, "current_user", lambda _r: None)
    assert asyncio.run(offense_routes.incident_report_endpoint(req, None))["markdown"] == "# r"


def test_scheduled_reports_need_the_entitlement(monkeypatch):
    from backend import feature_unlock

    scheduler = feature_unlock.load_ee("report_scheduler")
    if scheduler is None:
        pytest.skip("open source tree: no scheduler")
    licensing = feature_unlock.load_ee("licensing")
    monkeypatch.setattr(licensing, "premium_entitled", lambda _f: False)
    assert scheduler._due_periods(["daily"]) == []
    # Re-read every tick: activating a license needs no restart.
    monkeypatch.setattr(licensing, "premium_entitled", lambda f: f == "scheduled_reports")
    assert scheduler._due_periods(["daily"]) == ["daily"]


def test_archived_reports_are_readable_without_the_scheduler(monkeypatch):
    """Reports already archived stay readable in the open source build."""
    import asyncio

    from backend import docstore, feature_unlock, main

    async def rows(kind, eq=None, limit=0):
        assert (kind, eq) == ("report", {"period": "daily"})
        return [{"id": "a", "status": "complete"}, {"id": "b", "status": "pending"}]

    monkeypatch.setattr(feature_unlock, "EE_INSTALLED", False)
    monkeypatch.setattr(main, "require_admin", lambda _r: None)
    monkeypatch.setattr(docstore, "query", rows)
    body = asyncio.run(main.reports_history_endpoint(None, period="daily"))
    assert [r["id"] for r in body["reports"]] == ["a"]


def test_without_ee_sso_settings_leave_password_login_on(monkeypatch):
    """An .env carried over from an SSO install: no identity header is read, and
    nobody is locked out."""
    from fastapi.testclient import TestClient

    from backend import feature_unlock, main, session_auth

    monkeypatch.setattr(feature_unlock, "EE_INSTALLED", False)
    for k, v in {"RST_SSO_ENABLED": "true", "RST_SSO_ENFORCE": "true", "RST_GATEWAY_SHARED_SECRET": "s3cret",
                 "RST_RBAC_ADMIN_GROUPS": "soc-admins", "RST_TRUSTED_USER_HEADER": "X-User", "RST_USER_DB_URL": "",
                 "RST_ADMIN_PASSWORD_HASH": session_auth.hash_password("local-pass-1")}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("RST_ADMIN_USERNAME", raising=False)
    monkeypatch.delenv("RST_ADMIN_TOKEN", raising=False)
    client = TestClient(main.app, headers={
        "X-RST-Gateway-Token": "s3cret", "X-Forwarded-Email": "a@example.com",
        "X-Forwarded-Groups": "soc-admins", "X-User": "admin"})

    r = client.get("/api/settings")
    assert (r.status_code, r.json()["code"]) == (401, "login_required")
    assert client.get("/api/me").json()["is_admin"] is False
    assert client.post("/api/auth/login", json={"username": "admin", "password": "local-pass-1"}).status_code == 200
    assert client.get("/api/me").json()["is_admin"] is True


def test_without_ee_only_the_first_provider_is_used(monkeypatch):
    import asyncio

    from backend import audit, feature_unlock

    monkeypatch.setattr(feature_unlock, "EE_INSTALLED", False)
    router, called = llm_router.LLMRouter([_provider("a"), _provider("b")]), []

    def down(p):
        called.append(p.id)
        raise llm_router.ProviderFailed("down")

    async def complete(p, *_a):
        down(p)

    monkeypatch.setattr(router, "_complete_one", complete)
    with pytest.raises(llm_router.AllProvidersFailed):
        asyncio.run(router.chat_completion(messages=[]))
    assert called == ["a"]

    monkeypatch.setenv("RST_AUDIT_SYSLOG_URL", "tcp://siem.example:601")
    audit.reset_sinks()
    assert audit._get_sinks() == []
    audit.reset_sinks()
