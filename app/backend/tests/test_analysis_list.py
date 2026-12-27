# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Keyword search over the analysis archive: `total` counts every match, so it
must not shrink when the list is paged with the `before` cursor (加载更多 hid
itself while matches remained)."""

import asyncio
import os
import tempfile
import time

import pytest

from backend import analysis_store, docstore, qradar_client


@pytest.fixture(autouse=True)
def _tmp_db(monkeypatch):
    docstore.reset_for_tests(os.path.join(tempfile.mkdtemp(), "t.db"))
    monkeypatch.setenv("QRADAR_URL", "http://mock:8443")
    yield
    docstore.reset_for_tests()


async def _seed(n: int, title: str, base: float) -> None:
    for i in range(n):
        ts = base + i
        await docstore.put(analysis_store.KIND, f"{title}-{i}", {
            "id": f"{title}-{i}", "kind": "investigation", "created_at": ts,
            "owner": "u", "console_key": qradar_client.console_key(),
            "title": f"{title} {i}", "summary": "", "severity": "low",
        }, owner="u", ts=ts)


def test_keyword_total_ignores_cursor():
    async def run():
        base = time.time() - 1000
        await _seed(5, "brute", base)
        await _seed(3, "other", base + 100)

        first = await analysis_store.list_records(None, 2, None, "u", q="brute")
        assert first["total"] == 5
        assert [r["id"] for r in first["records"]] == ["brute-4", "brute-3"]

        cursor = first["records"][-1]["created_at"]
        second = await analysis_store.list_records(None, 2, cursor, "u", q="brute")
        assert second["total"] == 5
        assert [r["id"] for r in second["records"]] == ["brute-2", "brute-1"]

        third = await analysis_store.list_records(None, 2, second["records"][-1]["created_at"], "u", q="brute")
        assert third["total"] == 5
        assert [r["id"] for r in third["records"]] == ["brute-0"]
    asyncio.run(run())
