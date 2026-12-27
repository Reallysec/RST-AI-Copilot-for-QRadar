# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Without the llm_failover entitlement extra providers are kept, listed as locked."""

from backend import license_state, llm_router


def test_unentitled_extra_provider_is_listed_locked_and_keeps_its_key(tmp_path, monkeypatch):
    monkeypatch.setenv("RST_LLM_CONFIG", str(tmp_path / "llm.yml"))
    monkeypatch.setattr(license_state, "premium_entitled", lambda feature: feature != "llm_failover")
    llm_router.reset()
    a = {"id": "a", "base_url": "http://x/v1", "model": "m"}
    b = {"id": "b", "base_url": "http://y/v1", "model": "m2"}

    st = llm_router.save_providers([{**a, "api_key": "k1"}, {**b, "api_key": "k2"}])
    assert [(p["id"], p.get("locked", False)) for p in st["providers"]] == [("a", False), ("b", True)]
    assert [p.id for p in llm_router.get_router().providers] == ["a"]

    # Re-saving with empty keys ("keep current") must not fail for the locked one.
    st = llm_router.save_providers([{**a, "api_key": ""}, {**b, "api_key": ""}])
    assert [p["id"] for p in st["providers"]] == ["a", "b"]
    llm_router.reset()
