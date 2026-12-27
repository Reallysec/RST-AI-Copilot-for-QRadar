# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Write-back must keep the QRadar offense type name.

``normalize()`` without ``type_names`` stores offense type 0 as ``type 0``.
Adding a note used to do exactly that, and the detail sheet then said
「主体 · type 0」 until something else rewrote the row.
"""
import asyncio
import os
import tempfile
import time

import pytest

from backend import docstore, qradar_client
from backend.offenses import ingest, store

RAW = {
    "id": 23,
    "offense_type": 0,
    "offense_source": "10.1.23.162",
    "description": "Excessive Firewall Denies from Single Source IP",
    "magnitude": 5,
    "start_time": 1789757418019,
    "rules": [{"id": 100002}],
    "status": "OPEN",
}


@pytest.fixture
def isolated(monkeypatch):
    docstore.reset_for_tests(os.path.join(tempfile.mkdtemp(), "t.db"))
    saved_rules, saved_types, saved_at = dict(ingest._rule_names), dict(ingest._type_names), ingest._names_at
    ingest._rule_names.clear()
    ingest._type_names.clear()
    ingest._names_at = 0
    ingest._names_inflight = None
    monkeypatch.setattr(qradar_client, "configured", lambda: False)
    yield
    ingest._rule_names.clear()
    ingest._rule_names.update(saved_rules)
    ingest._type_names.clear()
    ingest._type_names.update(saved_types)
    ingest._names_at = saved_at
    ingest._names_inflight = None
    docstore.reset_for_tests()


def test_missing_type_names_is_the_placeholder():
    named = store.normalize(RAW, rule_names={100002: "Excessive Firewall Denies from Single Source IP"})
    assert named["subject_field"] == "type 0"
    assert named["subject_value"] == "10.1.23.162"


def test_normalize_live_uses_cached_type_name(isolated):
    ingest._type_names[0] = "Source IP"
    ingest._rule_names[100002] = "Excessive Firewall Denies from Single Source IP"

    async def run():
        alert = await ingest.normalize_live(RAW)
        assert alert["subject_field"] == "Source IP"
        assert alert["subject_value"] == "10.1.23.162"
        assert alert["rule_name"] == "Excessive Firewall Denies from Single Source IP"

    asyncio.run(run())


def test_normalize_live_refreshes_an_empty_cache(isolated, monkeypatch):
    async def fake_refresh(force: bool = False) -> None:
        assert force is True
        ingest._type_names[0] = "Source IP"

    monkeypatch.setattr(qradar_client, "configured", lambda: True)
    monkeypatch.setattr(ingest, "_refresh_names", fake_refresh)

    async def run():
        alert = await ingest.normalize_live(dict(RAW))
        assert alert["subject_field"] == "Source IP"

    asyncio.run(run())


def test_repair_rewrites_a_stored_placeholder_and_keeps_the_summary(isolated):
    ingest._type_names[0] = "Source IP"

    async def run():
        bad = store.normalize(RAW)
        assert bad["subject_field"] == "type 0"
        bad["summary"] = "kept"
        assert await store.store_alert(bad)

        fixed = await ingest.repair_stored_subject(bad)
        assert fixed["subject_field"] == "Source IP"
        assert fixed["subject_value"] == "10.1.23.162"
        assert fixed["summary"] == "kept"

        stored = await store.get_alert("23")
        assert stored is not None
        assert stored["subject_field"] == "Source IP"

        listed = await store.list_alerts(limit=10)
        row = next(item for item in listed if item["alert_id"] == "23")
        assert row["subject_field"] == "Source IP"
        assert "raw" not in row

    asyncio.run(run())


def test_refresh_does_not_replace_a_resolved_subject_with_a_placeholder():
    fresh = {"subject_field": "type 0", "subject_value": "10.1.23.162", "status": "OPEN"}
    existing = {"subject_field": "Source IP", "subject_value": "10.1.23.162", "status": "OPEN"}
    ingest.keep_resolved_subject(fresh, existing)
    assert fresh["subject_field"] == "Source IP"
    assert "subject_field" in ingest._REFRESH_FIELDS


def test_cold_rule_cache_does_not_replace_a_resolved_rule_name():
    fresh = {
        "rule_name": "Excessive Firewall Denies from Single Source IP",
        "rule_names": [],
        "subject_field": "Source IP",
        "subject_value": "10.1.23.162",
    }
    existing = {
        "rule_name": "Real Rule",
        "rule_names": ["Real Rule"],
        "subject_field": "Source IP",
        "subject_value": "10.1.23.162",
    }
    ingest.keep_resolved_labels(fresh, existing)
    assert fresh["rule_name"] == "Real Rule"
    assert fresh["rule_names"] == ["Real Rule"]

    renamed = {
        "rule_name": "Renamed",
        "rule_names": ["Renamed"],
        "subject_field": "Source IP",
        "subject_value": "10.1.23.162",
    }
    ingest.keep_resolved_labels(renamed, existing)
    assert renamed["rule_name"] == "Renamed"


def test_repair_keeps_the_rule_name_when_the_rule_catalogue_is_empty(isolated):
    ingest._type_names[0] = "Source IP"

    async def run():
        bad = store.normalize(RAW, rule_names={100002: "Real Rule"})
        assert bad["subject_field"] == "type 0"
        assert bad["rule_name"] == "Real Rule"
        assert await store.store_alert(bad)
        fixed = await ingest.repair_stored_subject(await store.get_alert("23"))
        assert fixed["subject_field"] == "Source IP"
        assert fixed["rule_name"] == "Real Rule"
        assert fixed["rule_names"] == ["Real Rule"]

    asyncio.run(run())


def test_empty_catalogue_is_not_retried_for_every_row(isolated, monkeypatch):
    calls = {"n": 0}

    async def fake_refresh(force: bool = False) -> None:
        calls["n"] += 1
        assert force is True
        ingest._names_at = time.time()

    monkeypatch.setattr(qradar_client, "configured", lambda: True)
    monkeypatch.setattr(ingest, "_refresh_names", fake_refresh)

    async def run():
        await ingest.normalize_live(dict(RAW))
        await ingest.normalize_live(dict(RAW))
        assert calls["n"] == 1

    asyncio.run(run())


def test_concurrent_callers_share_one_refresh(isolated, monkeypatch):
    calls = {"n": 0}

    async def slow_refresh(force: bool = False) -> None:
        calls["n"] += 1
        await asyncio.sleep(0.05)
        ingest._type_names[0] = "Source IP"
        ingest._names_at = time.time()

    monkeypatch.setattr(qradar_client, "configured", lambda: True)
    monkeypatch.setattr(ingest, "_refresh_names", slow_refresh)

    async def run():
        rows = await asyncio.gather(*(ingest.normalize_live(dict(RAW)) for _ in range(5)))
        assert calls["n"] == 1
        assert all(r["subject_field"] == "Source IP" for r in rows)

    asyncio.run(run())


def test_repair_on_read_does_not_wait_for_qradar(isolated, monkeypatch):
    release = None

    async def stuck_refresh(force: bool = False) -> None:
        await release.wait()
        ingest._type_names[0] = "Source IP"
        ingest._names_at = time.time()

    monkeypatch.setattr(qradar_client, "configured", lambda: True)
    monkeypatch.setattr(ingest, "_refresh_names", stuck_refresh)

    async def run():
        nonlocal release
        release = asyncio.Event()
        bad = store.normalize(RAW)
        assert await store.store_alert(bad)

        # Cold cache, console hanging: the list comes back as stored, at once.
        listed = await asyncio.wait_for(store.list_alerts(limit=10), timeout=1)
        assert next(r for r in listed if r["alert_id"] == "23")["subject_field"] == "type 0"

        # Once the background refresh lands, the next read repairs the row.
        release.set()
        await ingest._names_inflight
        listed = await store.list_alerts(limit=10)
        assert next(r for r in listed if r["alert_id"] == "23")["subject_field"] == "Source IP"

    asyncio.run(run())
