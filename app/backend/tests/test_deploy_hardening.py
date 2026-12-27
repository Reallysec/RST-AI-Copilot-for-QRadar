# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Step-7 audit, part 4: audit destinations, /readyz for anonymous callers,
and report Markdown built from QRadar values."""
import asyncio

import pytest
from fastapi.testclient import TestClient

from backend import main, report_render, settings
from backend.api_errors import ApiError


@pytest.mark.parametrize("host", [
    "127.1", "0.0.0.0", "2130706433", "0x7f000001", "[::]", "::ffff:127.0.0.1",
    "localhost.", "169.254.169.254", "224.0.0.1",
])
def test_webhook_host_refuses_every_spelling_of_loopback_and_metadata(host):
    with pytest.raises(ApiError):
        settings._check_webhook_host(host)


@pytest.mark.parametrize("host", ["10.1.2.3", "172.20.0.5", "192.168.1.9", "siem.corp.example"])
def test_webhook_host_allows_private_siems_and_names(host):
    settings._check_webhook_host(host)


def test_syslog_url_gets_the_same_host_check():
    with pytest.raises(ApiError):
        settings._validate_sink_urls({"audit.syslog_url": "udp://127.1:514"})
    settings._validate_sink_urls({"audit.syslog_url": "udp://10.0.0.5:514"})


def test_send_time_check_catches_names_that_resolve_to_loopback(monkeypatch):
    monkeypatch.delenv("RST_AUDIT_WEBHOOK_ALLOWLIST", raising=False)
    assert asyncio.run(settings.blocked_destination("localhost")) is not None


def test_send_time_check_trusts_the_allowlist(monkeypatch):
    monkeypatch.setenv("RST_AUDIT_WEBHOOK_ALLOWLIST", "localhost")
    assert asyncio.run(settings.blocked_destination("localhost")) is None


@pytest.fixture
def ready_probe(monkeypatch):
    monkeypatch.setattr(main, "_ready_cache", None)

    def _set(result):
        async def _ping():
            return result
        monkeypatch.setattr(main.qradar_client, "ping", _ping)
        monkeypatch.setattr(main, "_ready_cache", None)
    return _set


def test_readyz_anonymous_gets_no_version_or_error_text(ready_probe):
    c = TestClient(main.app)
    ready_probe({"ok": True, "version": "7.5.0 UP9"})
    body = c.get("/readyz").json()
    assert body["status"] == "ready" and "qradar_version" not in body

    ready_probe({"ok": False, "reason": "Cannot connect to qradar.corp.internal:443"})
    r = c.get("/readyz")
    assert r.status_code == 503
    assert "corp.internal" not in r.text and "qradar_configured" in r.text


def test_readyz_signed_in_user_still_sees_details(ready_probe, monkeypatch):
    monkeypatch.setattr(main, "current_user", lambda r: {"username": "admin", "source": "session"})
    ready_probe({"ok": True, "version": "7.5.0 UP9"})
    assert TestClient(main.app).get("/readyz").json()["qradar_version"] == "7.5.0 UP9"


def test_readyz_probes_qradar_once_for_a_burst(monkeypatch):
    calls = []

    async def _ping():
        calls.append(1)
        return {"ok": True}
    monkeypatch.setattr(main.qradar_client, "ping", _ping)
    monkeypatch.setattr(main, "_ready_cache", None)
    c = TestClient(main.app)
    for _ in range(5):
        c.get("/readyz")
    assert len(calls) == 1


def test_report_text_cannot_become_an_image_link_or_new_block():
    s = report_render._md_text("x\n# Owned ![a](https://evil/?d=1) <img> | y")
    assert "\n" not in s and "](" not in s.replace("\\](", "")
    import re
    for raw in (r"!\[", r"<img", r" \| "):
        assert not re.search(r"(?<!\\)" + raw, s), raw


def test_report_code_cell_cannot_close_itself_or_the_table():
    s = report_render._md_code("a`b|c\nd")
    assert s.count("`") == 2 and "\\|" in s and "\n" not in s


def test_report_entities_table_escapes_asset_names():
    ctx = {"alerts": {"top_entities": [{"value": "10.0.0.1", "field": "sourceip", "count": 3,
                                        "business_name": "![x](https://evil/?d=1)",
                                        "criticality": None}]}}
    out = "\n".join(report_render._section_entities(ctx))
    assert "![x](" not in out
