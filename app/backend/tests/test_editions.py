# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Open source / Enterprise: no user limit, free reports, Enterprise-only entitlements."""
import asyncio

import pytest

from backend import license_state, main
from backend.schemas import UserCreateRequest


@pytest.fixture
def unlicensed(monkeypatch):
    monkeypatch.setattr(license_state, "premium_entitled", lambda _f: False)
    monkeypatch.setattr(license_state, "is_licensed", lambda: False)
    monkeypatch.setattr(main, "require_admin", lambda _r: None)


def test_open_source_has_no_user_limit(monkeypatch, unlicensed):
    """Ten enabled accounts and no license: an eleventh is still created."""
    created = []
    users = [{"username": f"u{i}", "disabled": False} for i in range(10)]
    monkeypatch.setattr(main.user_db, "list_users", lambda: users)
    monkeypatch.setattr(main.user_db, "create_user", lambda *a: created.append(a[0]))
    body = asyncio.run(main.users_create(
        UserCreateRequest(username="u10", password="long-enough", role="analyst"), None))
    assert created == ["u10"]
    assert "seats" not in body


def test_reports_are_free(monkeypatch, unlicensed):
    async def archived(period, limit):
        return [{"id": "a"}]

    monkeypatch.setattr(main.gw_reports, "list_archived", archived)
    assert asyncio.run(main.reports_history_endpoint(None))["reports"] == [{"id": "a"}]


def test_only_an_admin_may_dial_a_qradar_console(monkeypatch):
    """The test endpoint falls back to the stored SEC token and dials a caller-
    chosen URL, so an analyst must not reach it."""
    class NotAdmin(Exception):
        pass

    def deny(_r):
        raise NotAdmin
    monkeypatch.setattr(main, "require_admin", deny)
    with pytest.raises(NotAdmin):
        asyncio.run(main.test_qradar_connection({"url": "https://attacker.example"}, None))


def test_status_reports_edition_and_entitlements(monkeypatch):
    monkeypatch.setattr(license_state, "premium_entitled", lambda f: f == "incident_report")
    body = asyncio.run(main.license_status())
    assert body["edition"] in {"community", "trial", "enterprise"}
    # Only the Enterprise features are entitlements; the engines and reports are free.
    assert body["entitled"] == {f: f == "incident_report" for f in license_state.ENTERPRISE_FEATURES}
    assert "max_users" not in body
