# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""The report's problem-source table lists a source that is both errored and
silent once, not twice (seen on a real QRadar 7.6 lab, 2026-10-02)."""
import asyncio

from backend import report_agg


def test_errored_and_silent_source_listed_once(monkeypatch):
    items = [
        {"id": 1, "name": "PaSeries @ fw-pan", "enabled": True, "status": "ERROR", "last_event_time": 0},
        {"id": 2, "name": "Linux OS @ web01", "enabled": True, "status": "SUCCESS", "last_event_time": 0},
        {"id": 3, "name": "ok", "enabled": True, "status": "SUCCESS", "last_event_time": 9e15},
    ]

    async def allowed():
        return items

    monkeypatch.setattr(report_agg.log_sources, "allowed", allowed)
    out = asyncio.run(report_agg.log_source_health())
    assert [p["name"] for p in out["problem"]] == ["PaSeries @ fw-pan", "Linux OS @ web01"]
    assert (out["errored"], out["silent"]) == (1, 2)
