# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Offense / cursor / analysis rows are scoped to the configured Console
(``qradar_client.console_key()``): a mock's offense #23 must not surface, or
collide, once QRADAR_URL points at production."""

import asyncio
import os
import tempfile

import pytest

from backend import analysis_store, docstore, qradar_client
from backend.offenses import ingest, store


@pytest.fixture(autouse=True)
def _tmp_db(monkeypatch):
    docstore.reset_for_tests(os.path.join(tempfile.mkdtemp(), "t.db"))
    monkeypatch.setenv("QRADAR_SEC_TOKEN", "x")
    yield
    docstore.reset_for_tests()


def _alert(i: int) -> dict:
    return {"alert_id": str(i), "offense_id": i, "status": "OPEN", "severity": "low",
            "@timestamp": "2026-09-19T00:00:00+00:00", "rule_name": "r"}


def test_console_key_normalises_url(monkeypatch):
    monkeypatch.setenv("QRADAR_URL", "https://Console.example:443/")
    a = qradar_client.console_key()
    monkeypatch.setenv("QRADAR_URL", "https://console.example:443")
    assert qradar_client.console_key() == a and len(a) == 12
    monkeypatch.setenv("QRADAR_URL", "http://localhost:8443")
    assert qradar_client.console_key() != a


def test_two_consoles_do_not_see_each_other(monkeypatch):
    async def run():
        monkeypatch.setenv("QRADAR_URL", "http://mock:8443")
        assert await store.store_alert(_alert(23))
        await ingest._save_cursor({"start_time": 1})
        await analysis_store.record("triage", {"clusters": []}, owner="u")

        monkeypatch.setenv("QRADAR_URL", "https://prod.example")
        assert await store.get_alert("23") is None
        assert await store.list_alerts() == [] and await store.open_alerts() == []
        assert await ingest._load_cursor() == {}
        assert (await analysis_store.list_records(None, 10, None, "u"))["total"] == 0
        # same id on the second Console is a distinct row, not an overwrite
        assert await store.store_alert(_alert(23))
        assert (await store.get_alert("23"))["offense_id"] == 23
        assert await docstore.count(store.KIND) == 2

        monkeypatch.setenv("QRADAR_URL", "http://mock:8443")
        assert [a["offense_id"] for a in await store.list_alerts()] == [23]
        assert (await ingest._load_cursor())["start_time"] == 1
    asyncio.run(run())


def test_purge_other_keeps_current_console(monkeypatch):
    async def run():
        monkeypatch.setenv("QRADAR_URL", "http://mock:8443")
        await store.store_alert(_alert(1))
        await ingest._save_cursor({"start_time": 1})
        await analysis_store.record("triage", {"clusters": []}, owner="u")
        # legacy row from before scoping: bare id, NULL owner
        await docstore.put(store.KIND, "7", _alert(7))

        monkeypatch.setenv("QRADAR_URL", "https://prod.example")
        await store.store_alert(_alert(2))
        await analysis_store.record("triage", {"clusters": []}, owner="u")
        key = store.scope()
        others = sorted(o or "legacy" for o in await docstore.owners(store.KIND) if o != key)
        assert others == sorted(["legacy", _key("http://mock:8443", monkeypatch)])

        removed = {
            "offense": await docstore.delete_where(store.KIND, owner_not=key),
            "cursor": await docstore.delete_where(ingest.CURSOR_KIND, owner_not=key),
            "analysis": await docstore.delete_where(analysis_store.KIND, ne={"console_key": key}),
        }
        assert removed == {"offense": 2, "cursor": 1, "analysis": 1}
        assert [a["offense_id"] for a in await store.list_alerts()] == [2]
        assert (await analysis_store.list_records(None, 10, None, "u"))["total"] == 1
    asyncio.run(run())


def _key(url: str, monkeypatch) -> str:
    cur = os.environ["QRADAR_URL"]
    monkeypatch.setenv("QRADAR_URL", url)
    k = qradar_client.console_key()
    monkeypatch.setenv("QRADAR_URL", cur)
    return k


def _ruled(i: int, rule: str, ts: str = "2026-09-19T00:00:00+00:00", **kw) -> dict:
    return {**_alert(i), "rule_name": rule, "@timestamp": ts, **kw}


def test_rule_filter_keeps_paging_until_limit(monkeypatch):
    """规则过滤以前只拉 n*5 行再筛，匹配稀疏时返回不满 n 条，前端就当成到底了。"""
    async def run():
        monkeypatch.setenv("QRADAR_URL", "http://mock:8443")
        for i in range(60):  # 3 matches buried under 57 newer non-matches
            ts = f"2026-09-19T00:{59 - i:02d}:00+00:00"
            await store.store_alert(_ruled(i, "brute force" if i >= 57 else "other", ts))
        got = await store.list_alerts(limit=2, rule="brute")
        assert [a["offense_id"] for a in got] == [57, 58]
        assert len(await store.list_alerts(limit=50, rule="brute")) == 3
    asyncio.run(run())


def test_stats_rule_filter_matches_like_the_list(monkeypatch):
    async def run():
        monkeypatch.setenv("QRADAR_URL", "http://mock:8443")
        await store.store_alert(_ruled(1, "x", rule_id="100123"))
        await store.store_alert(_ruled(2, "x", rule_names=["x", "SSH brute force"]))
        await store.store_alert(_ruled(3, "unrelated"))
        kw = {"since": "2026-09-18T00:00:00+00:00", "until": "2026-09-20T00:00:00+00:00"}
        assert (await store.stats(rule="100123", **kw))["total"] == 1
        assert (await store.stats(rule="ssh", **kw))["total"] == 1
        assert len(await store.list_alerts(rule="ssh")) == 1
    asyncio.run(run())


def test_daily_buckets_align_to_product_midnight(monkeypatch):
    async def run():
        monkeypatch.setenv("QRADAR_URL", "http://mock:8443")
        monkeypatch.setenv("RST_TIMEZONE", "+08:00")
        await store.store_alert(_ruled(1, "r", "2026-09-19T17:00:00+00:00"))  # 09-20 01:00 CST
        s = await store.stats(since="2026-09-15T00:00:00+00:00", until="2026-09-20T12:00:00+00:00")
        hit = [b for b in s["over_time"] if b["count"]]
        assert hit == [{"ts": "2026-09-19T16:00:00+00:00", "count": 1}]  # = 09-20 00:00 CST
    asyncio.run(run())


def test_unnamed_offense_keeps_name_empty_for_the_ui_to_localize():
    assert store.normalize({"id": 9, "rules": []})["rule_name"] == ""
