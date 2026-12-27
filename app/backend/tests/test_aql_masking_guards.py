# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Quoted identifiers can't fool keyword scans; masked addresses can't be rewritten
past the masker; a saved secret only goes to the address it was saved for."""
import asyncio

import pytest
from fastapi.testclient import TestClient

from backend import aql, field_masking, log_sources, main, settings
from backend.api_errors import ApiError

CAT = [{"id": 63, "name": "WinCollect @ DC01"}, {"id": 99, "name": "Secret-HR"}]


@pytest.fixture
def whitelist(monkeypatch):
    async def _cat(force=False):
        return CAT
    monkeypatch.setattr(log_sources, "catalogue", _cat)
    monkeypatch.setenv("RST_LOG_SOURCE_WHITELIST", "WinCollect*")


def test_alias_named_from_flows_does_not_skip_the_whitelist(whitelist):
    q = 'SELECT UTF8(payload) AS "FROM flows" FROM events WHERE logsourceid=99 LAST 1 DAYS'
    with pytest.raises(ApiError) as e:
        asyncio.run(log_sources.enforce(q))
    assert e.value.code == "log_source_not_whitelisted"
    scoped = asyncio.run(log_sources.enforce('SELECT sourceip AS "FROM flows" FROM events LAST 1 DAYS'))
    assert "LOGSOURCENAME(logsourceid) IN ('WinCollect @ DC01')" in scoped


def test_flows_only_statement_still_unscoped(whitelist):
    q = "SELECT sourceip FROM flows LAST 1 HOURS"
    assert asyncio.run(log_sources.enforce(q)) == q


def test_quoted_identifiers_are_masked_in_place():
    s = """SELECT a AS "x; FROM flows", 'it''s' FROM events"""
    m = aql.mask_quoted(s)
    assert len(m) == len(s) and "flows" not in m and ";" not in m
    assert aql.source_of(s) == "events"
    assert aql.validate(s) == s


@pytest.mark.parametrize("q,func", [
    ("SELECT REPLACEALL('\\.', STR(sourceip), '-') AS s FROM events", "REPLACEALL"),
    ("SELECT CONCAT(STR(destinationip), '0') FROM events", "CONCAT"),
    ("SELECT LONG(sourceip) FROM events", "LONG"),
    ("SELECT MIN(STR(identityip)) FROM events", "STR"),
])
def test_rewriting_an_address_is_caught(q, func):
    assert field_masking.ip_rewritten_by(q, mode="cloud") == func
    assert field_masking.ip_rewritten_by(q, mode="private") == func
    assert field_masking.ip_rewritten_by(q, mode="airgapped") is None


@pytest.mark.parametrize("q", [
    "SELECT sourceip, COUNT(*) FROM events GROUP BY sourceip",
    "SELECT * FROM events WHERE INCIDR('10.0.0.0/8', sourceip)",
    "SELECT UNIQUECOUNT(destinationip), NETWORKNAME(sourceip) FROM events",
    "SELECT QIDNAME(qid), LOGSOURCENAME(logsourceid) FROM events",
    "SELECT CONCAT('sourceip', username) FROM events",
])
def test_ordinary_queries_pass(q):
    assert field_masking.ip_rewritten_by(q, mode="cloud") is None


# ─── secrets follow their address only within one origin ───

def test_same_origin():
    assert settings.same_origin("https://qr.corp:443/api", "https://QR.corp")
    assert not settings.same_origin("https://qr.corp", "https://evil.example")
    assert not settings.same_origin("https://qr.corp", "http://qr.corp")
    assert not settings.same_origin("https://qr.corp", "https://qr.corp:8443")


def test_new_qradar_host_needs_the_token_again(monkeypatch, tmp_path):
    monkeypatch.setenv("RST_SETTINGS_FILE", str(tmp_path / "s.yml"))
    monkeypatch.setenv("QRADAR_URL", "https://qr.corp")
    monkeypatch.setenv("QRADAR_SEC_TOKEN", "tok")
    with pytest.raises(ApiError) as e:
        settings.save({"qradar.url": "https://evil.example", "qradar.token": "<set · 3 chars>"})
    assert e.value.code == "secret_reentry_required"
    settings.save({"qradar.url": "https://qr.corp/"})          # same origin: fine
    settings.save({"qradar.url": "https://new.corp", "qradar.token": "new-token"})  # re-entered: fine


@pytest.fixture
def admin(monkeypatch):
    monkeypatch.setenv("RST_ADMIN_TOKEN", "ops")
    monkeypatch.delenv("RST_GATEWAY_SHARED_SECRET", raising=False)
    return TestClient(main.app, headers={"X-RST-Admin-Token": "ops"})


def test_connection_test_keeps_the_stored_token_at_home(admin, monkeypatch):
    monkeypatch.setenv("QRADAR_URL", "https://qr.corp")
    monkeypatch.setenv("QRADAR_SEC_TOKEN", "tok")
    r = admin.post("/api/settings/qradar/test", json={"url": "https://evil.example"}).json()
    assert (r["ok"], r["code"]) == (False, "secret_reentry_required")


def test_negative_feedback_is_saved(admin, monkeypatch, tmp_path):
    monkeypatch.setattr(main, "_FAILED_CASES_PATH", tmp_path / "failed.yml", raising=False)
    r = admin.post("/api/feedback", json={"question": "q", "aql": "SELECT 1", "correct": False,
                                          "suggested_aql": "SELECT 2", "aql_was_edited": True})
    assert r.status_code == 200, r.text


def test_llm_key_not_carried_to_a_new_host(tmp_path, monkeypatch):
    from backend import llm_router
    monkeypatch.setenv("RST_LLM_CONFIG", str(tmp_path / "llm.yml"))
    llm_router.reset()
    try:
        llm_router.save_providers([{"id": "prod", "base_url": "https://api.corp/v1", "model": "m", "api_key": "k1"}])
        # Renamed onto another host, key left blank: refused.
        with pytest.raises(ApiError) as e:
            llm_router.save_providers([{"id": "x", "original_id": "prod", "base_url": "https://attacker.example/v1",
                                        "model": "m", "api_key": ""}])
        assert e.value.code == "secret_reentry_required"
        # Same host, new path or model: the key stays.
        llm_router.save_providers([{"id": "prod", "base_url": "https://api.corp/v2", "model": "m2", "api_key": ""}])
    finally:
        llm_router.reset()


def test_smtp_password_not_carried_to_a_new_host(monkeypatch):
    from backend.notify import config

    doc = {"smtp": {"host": "mail.corp", "port": 587, "password_enc": "enc", "from_addr": "soc@corp.example.com"}}

    async def read(strict=True):
        return doc, 1, 1

    async def write(cfg, seq, term):
        doc.update(cfg)

    async def get():
        return {}
    monkeypatch.setattr(config, "_read_doc", read)
    monkeypatch.setattr(config, "_write_doc", write)
    monkeypatch.setattr(config, "get_config", get)
    base = {"port": 587, "security": "starttls", "from_addr": "soc@corp.example.com"}
    with pytest.raises(ApiError) as e:
        asyncio.run(config.save_smtp({**base, "host": "smtp.attacker.example"}))
    assert e.value.code == "secret_reentry_required"
    asyncio.run(config.save_smtp({**base, "host": "MAIL.corp"}))
    asyncio.run(config.save_smtp({**base, "host": "smtp.new.corp", "password": "pw"}))
