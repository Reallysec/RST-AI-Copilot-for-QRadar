# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""RST_LOG_SOURCE_WHITELIST is AND-ed onto every events statement — no bypass."""
import asyncio

import pytest

from backend import log_sources
from backend.api_errors import ApiError

CAT = [{"id": 63, "name": "WinCollect @ DC01"}, {"id": 70, "name": "PaloAlto-Perimeter"},
       {"id": 99, "name": "Secret-HR"}]
SCOPE = "LOGSOURCENAME(logsourceid) IN ('WinCollect @ DC01', 'PaloAlto-Perimeter')"


@pytest.fixture
def run(monkeypatch):
    async def _cat(force=False):
        return CAT
    monkeypatch.setattr(log_sources, "catalogue", _cat)
    monkeypatch.setenv("RST_LOG_SOURCE_WHITELIST", "WinCollect*, PaloAlto-Perimeter")
    return lambda q: asyncio.run(log_sources.enforce(q))


def test_or_bypass_is_wrapped(run):
    q = "SELECT * FROM events WHERE LOGSOURCENAME(logsourceid) = 'WinCollect @ DC01' OR 1=1 LAST 1 HOURS"
    assert run(q) == (
        f"SELECT * FROM events WHERE {SCOPE} AND "
        "(LOGSOURCENAME(logsourceid) = 'WinCollect @ DC01' OR 1=1) LAST 1 HOURS")


def test_legal_reference_still_scoped(run):
    q = "SELECT * FROM events WHERE logsourceid = 63"
    assert run(q) == f"SELECT * FROM events WHERE {SCOPE} AND (logsourceid = 63)"


def test_illegal_reference_rejected(run):
    for bad in ["SELECT * FROM events WHERE logsourceid = 99",
                "SELECT * FROM events WHERE LOGSOURCENAME(logsourceid) ILIKE 'Secret%'"]:
        with pytest.raises(ApiError) as e:
            run(bad)
        assert e.value.code == "log_source_not_whitelisted"


def test_flows_untouched(run):
    q = "SELECT sourceip FROM flows GROUP BY sourceip LAST 1 HOURS"
    assert run(q) == q


def test_insert_positions(run):
    assert run("SELECT sourceip FROM events GROUP BY sourceip LAST 1 HOURS") == \
        f"SELECT sourceip FROM events WHERE {SCOPE} GROUP BY sourceip LAST 1 HOURS"
    assert run("SELECT * FROM events LAST 5 MINUTES") == f"SELECT * FROM events WHERE {SCOPE} LAST 5 MINUTES"
    assert run("SELECT * FROM events") == f"SELECT * FROM events WHERE {SCOPE}"


def test_unbounded_rejected(run, monkeypatch):
    with pytest.raises(ApiError) as e:
        run("SELECT * FROM (SELECT * FROM events) LAST 1 HOURS")
    assert e.value.params.get("reason") == "unbounded"
    big = [{"id": i, "name": f"WinCollect @ {i}"} for i in range(51)]

    async def _cat(force=False):
        return big
    monkeypatch.setattr(log_sources, "catalogue", _cat)
    with pytest.raises(ApiError) as e:
        run("SELECT * FROM events")
    assert e.value.params.get("reason") == "unbounded"
