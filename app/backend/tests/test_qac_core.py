# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Smallest checks that fail if the QRadar domain layer breaks:
AQL guardrails, the SQLite docstore, offense normalization, QRadar error mapping."""

import asyncio
import os
import tempfile

import pytest

from backend import aql, docstore, log_sources
from backend.api_errors import ApiError
from backend.offenses import store as offense_store
from backend.qradar_client import QRadarError


@pytest.fixture(autouse=True)
def _tmp_db(monkeypatch):
    path = os.path.join(tempfile.mkdtemp(), "t.db")
    docstore.reset_for_tests(path)
    yield
    docstore.reset_for_tests()


# ─── aql ───

def test_validate_accepts_select_and_rejects_everything_else():
    q = "SELECT sourceip, COUNT(*) FROM events GROUP BY sourceip LAST 1 HOURS"
    assert aql.validate(q) == q
    for bad, code in [
        ("DELETE FROM events", "aql_not_select"),
        ("SELECT * FROM users", "aql_bad_source"),
        ("SELECT 1 FROM events; SELECT 2 FROM events", "aql_multiple_statements"),
        ("", "aql_empty"),
    ]:
        with pytest.raises(ApiError) as e:
            aql.validate(bad)
        assert e.value.code == code
    # a semicolon inside a string literal is data, not a second statement
    assert aql.validate("SELECT * FROM events WHERE payload ILIKE '%a;b%'")


def test_prepare_injects_limit_before_time_clause_and_caps_rows():
    out, applied = aql.prepare("SELECT * FROM events LAST 2 HOURS", rows=50)
    assert out == "SELECT * FROM events LIMIT 50 LAST 2 HOURS"
    assert applied["mode"] is None
    out, _ = aql.prepare("SELECT * FROM flows LIMIT 99999", rows=10)
    assert "LIMIT 1000" in out and out.endswith("MINUTES")


def test_window_picker_replaces_model_clause_unless_question_said_time():
    q = "SELECT * FROM events LAST 1 HOURS"
    out, ap = aql.apply_window(q, "2026-09-18T00:00:00Z", "2026-09-18T01:00:00Z")
    assert out.endswith("START 1789689600000 STOP 1789693200000") and ap["mode"] == "replaced"
    out, ap = aql.apply_window(q, "2026-09-18T00:00:00Z", None, question_has_time=True)
    assert out == q and ap["mode"] == "question_wins"


# ─── docstore ───

def test_docstore_roundtrip_and_filters():
    async def run():
        await docstore.put("k", "a", {"x": 1, "kind": "t"}, owner="u1", ts=10)
        await docstore.put("k", "b", {"x": 2, "kind": "t"}, owner="u2", ts=20)
        assert await docstore.get("k", "a") == {"x": 1, "kind": "t"}
        assert [d["x"] for d in await docstore.query("k")] == [2, 1]
        assert [d["x"] for d in await docstore.query("k", owner="u1")] == [1]
        assert await docstore.count("k", since=15) == 1
        assert await docstore.delete("k", "a") and not await docstore.delete("k", "a")
        assert await docstore.delete_where("k", until=100) == 1
    asyncio.run(run())


# ─── offenses ───

def test_normalize_offense_maps_magnitude_and_rule_names():
    raw = {"id": 42, "description": "Brute force\n containing Auth Failed", "status": "OPEN", "magnitude": 8,
           "offense_type": 0, "offense_source": "10.1.2.3", "start_time": 1789689600000,
           "rules": [{"id": 7, "type": "CRE_RULE"}], "log_sources": [{"id": 1, "name": "DC01"}]}
    a = offense_store.normalize(raw, rule_names={7: "Multiple Login Failures"}, type_names={0: "Source IP"})
    assert a["alert_id"] == "42" and a["severity"] == "high"
    assert a["rule_name"] == "Multiple Login Failures" and a["rule_id"] == "7"
    assert a["subject_field"] == "Source IP" and a["subject_value"] == "10.1.2.3"
    assert a["@timestamp"].startswith("2026-09-18T00:00:00")
    assert a["log_sources"] == ["DC01"]
    # no rule catalogue → first line of the description stands in
    b = offense_store.normalize(raw)
    assert b["rule_name"] == "Brute force"


def test_offense_store_dedups_and_lists_newest_first():
    async def run():
        for i, mag in ((1, 2), (2, 9)):
            raw = {"id": i, "description": "x", "status": "OPEN", "magnitude": mag, "offense_type": 0,
                   "offense_source": "1.1.1.1", "start_time": 1789689600000 + i * 1000, "rules": []}
            assert await offense_store.store_alert(offense_store.normalize(raw))
        assert not await offense_store.store_alert(offense_store.normalize(raw))
        rows = await offense_store.list_alerts(limit=10)
        assert [r["alert_id"] for r in rows] == ["2", "1"] and "raw" not in rows[0]
        assert [r["alert_id"] for r in await offense_store.list_alerts(severity="critical")] == ["2"]
    asyncio.run(run())


# ─── qradar errors ───

def test_qradar_error_maps_to_api_codes():
    assert QRadarError(None, "timeout").to_api_error().code == "qradar_unreachable"
    assert QRadarError(401, "x").to_api_error().code == "qradar_auth_failed"
    assert QRadarError(403, "x").to_api_error().code == "qradar_forbidden"
    e = QRadarError(422, "Invalid AQL", 1005, "parse error near FROM").to_api_error()
    assert e.code == "qradar_aql_error" and "parse error" in e.detail
    # Real Ariel 422: the specific cause is in `message`, `description` is generic.
    e = QRadarError(422, 'Field "starttime" must appear in the GROUP BY clause or be used in an aggregate function',
                    1005, "The query_expression contains invalid AQL syntax.").to_api_error()
    assert "GROUP BY" in e.detail and "invalid AQL syntax" in e.detail


# ─── offense ingest cursors ───

def test_ingest_pages_through_boundary_ms_and_advances_cursor(monkeypatch):
    """205 offenses, last 10 sharing one start_time ms straddling the page
    boundary; refresh finds a status change on a later tick."""
    from backend.offenses import ingest

    rows = {i: {"id": i, "description": "x", "status": "OPEN", "magnitude": 5, "offense_type": 0,
                "offense_source": "1.1.1.1", "rules": [],
                "start_time": 1_000 + (min(i, 195) * 10), "last_updated_time": 1_000 + (min(i, 195) * 10)}
            for i in range(1, 206)}

    class FakeClient:
        calls: list[tuple[str, int]] = []

        async def list_offenses(self, *, filter_expr, sort, start, end, fields=None):
            self.calls.append((filter_expr, start))
            key, _, val = filter_expr.partition(" >= ")
            val = val.split(" and ")[0]
            hit = sorted((r for r in rows.values() if r[key] >= int(val)), key=lambda r: r[key])
            return hit[start:end + 1]

    fake = FakeClient()
    monkeypatch.setattr(ingest.qradar_client, "get_client", lambda: fake)
    monkeypatch.setattr(ingest.qradar_client, "configured", lambda: True)
    monkeypatch.setattr(ingest, "_refresh_names", _noop)
    monkeypatch.setattr(ingest, "_cold_start_ms", lambda: 0)
    monkeypatch.setattr(ingest, "summarize_offense", _summary)
    monkeypatch.setattr(ingest, "_BATCH", 100)

    async def run():
        assert await ingest.tick() == 205
        cur = await ingest._load_cursor()
        assert cur["start_time"] == 1_000 + 195 * 10
        # 3 pages for new (100+100+5) + 3 for refresh, all with >= filters
        assert [c[1] for c in fake.calls] == [0, 100, 200, 0, 100, 200]
        assert all(" >= " in c[0] for c in fake.calls)
        # second tick: boundary ms re-read, nothing new; a close is picked up
        rows[205]["status"] = "CLOSED"; rows[205]["last_updated_time"] = 99_999
        assert await ingest.tick() == 0
        assert (await offense_store.get_alert("205"))["status"] == "CLOSED"
        assert (await ingest._load_cursor())["last_updated"] == 99_999
    asyncio.run(run())


async def _noop(*a, **k):
    return None


async def _summary(alert):
    return "s"


# ─── log-source whitelist enforcement ───

def test_whitelist_enforced_on_every_ariel_search(monkeypatch):
    cat = [{"id": 63, "name": "WinCollect @ DC01"}, {"id": 70, "name": "PaloAlto-Perimeter"},
           {"id": 99, "name": "Secret-HR"}]

    async def _cat(force=False):
        return cat
    monkeypatch.setattr(log_sources, "catalogue", _cat)
    run = lambda q: asyncio.run(log_sources.enforce(q))  # noqa: E731

    q = "SELECT * FROM events WHERE LOGSOURCENAME(logsourceid) = 'Secret-HR' LAST 1 HOURS"
    monkeypatch.delenv("RST_LOG_SOURCE_WHITELIST", raising=False)
    assert run(q) == q  # no whitelist → untouched

    monkeypatch.setenv("RST_LOG_SOURCE_WHITELIST", "WinCollect*, PaloAlto-Perimeter")
    for bad in [
        q,
        "SELECT * FROM events WHERE logsourceid = 99",
        "SELECT * FROM events WHERE logsourceid IN (63, 99)",
        "SELECT * FROM events WHERE LOGSOURCENAME(logsourceid) ILIKE 'Secret%'",
        "SELECT * FROM events WHERE LOGSOURCENAME(logsourceid) IN ('WinCollect @ DC01', 'Secret-HR')",
    ]:
        with pytest.raises(ApiError) as e:
            run(bad)
        assert e.value.code == "log_source_not_whitelisted"
        assert "Secret-HR" in str(e.value) or "99" in str(e.value)

    ok = "SELECT * FROM events WHERE LOGSOURCENAME(logsourceid) ILIKE 'wincollect%' AND sourceip = '1.1.1.1'"
    scope = "LOGSOURCENAME(logsourceid) IN ('WinCollect @ DC01', 'PaloAlto-Perimeter')"
    # allowed references pass the friendly check but still get the scope AND-ed on
    assert run(ok) == ok.replace("WHERE ", f"WHERE {scope} AND (") + ")"
    assert run("SELECT * FROM events WHERE logsourceid = 63") ==         f"SELECT * FROM events WHERE {scope} AND (logsourceid = 63)"

    # every events statement gets the whitelist appended, inside the existing WHERE
    assert run("SELECT sourceip FROM events GROUP BY sourceip LAST 1 HOURS") == \
        f"SELECT sourceip FROM events WHERE {scope} GROUP BY sourceip LAST 1 HOURS"
    assert run("SELECT * FROM events WHERE a = 1 OR b = 2 ORDER BY x LIMIT 5") == \
        f"SELECT * FROM events WHERE {scope} AND (a = 1 OR b = 2) ORDER BY x LIMIT 5"
    assert run("SELECT * FROM flows") == "SELECT * FROM flows"  # log sources are an events concept

    # can't scope: subselect, or catalogue empty
    with pytest.raises(ApiError):
        run("SELECT * FROM (SELECT * FROM events) LAST 1 HOURS")
    cat.clear()
    with pytest.raises(ApiError):
        run("SELECT * FROM events")


def test_reasoning_family_and_ark_params():
    from backend import llm_reasoning as r
    ark = "https://ark.cn-beijing.volces.com/api/coding/v3"
    # 方舟上的第三方模型不能收豆包参数；豆包 / ark-* 按 reasoning_effort 翻译
    assert r.detect_family(ark, "kimi-k2.7-code") == "unknown"
    assert r.detect_family(ark, "deepseek-v4-flash") == "deepseek"
    assert r.detect_family(ark, "ark-code-latest") == "ark"
    assert r.detect_family(ark, "ep-123") == "ark"
    assert r.params_for("ark", "ark-code-latest", "none") == {"reasoning_effort": "minimal"}
    assert r.params_for("ark", "doubao-seed-2.1-turbo", "high") == {"reasoning_effort": "high"}
    assert r.params_for("unknown", "kimi-k2.7-code", "high") == {}


def test_reasoning_from_request_overrides_step_default():
    from backend import llm_reasoning as r
    # 用户开关：on → high，off → none，不传 → 这一步自己的默认档
    assert r.from_request("on", "low") == "high"
    assert r.from_request("off", "high") == "none"
    assert r.from_request(None, "low") == "low"
    # provider 级覆盖仍压过用户开关
    assert r.resolve("off", r.from_request("on", "low")) == "none"
    assert r.resolve("auto", r.from_request("on", "low")) == "high"


# ─── triage clusters ───

def test_triage_cluster_keeps_numeric_rule_id_and_rule_name():
    from backend import triage
    from backend.premium import alert_triage_core as core
    raw = {"id": 4, "description": "Lateral movement", "rules": [{"id": 7, "type": "CRE_RULE"}],
           "magnitude": 6, "offense_type": 0, "offense_source": "10.10.20.57", "start_time": 1758200000000}
    a = offense_store.normalize(raw, rule_names={7: "Lateral Movement Detected"})
    cl = core.cluster_alerts([{"_id": "4", "_source": a}])[0]
    assert cl["rule_id"] == "7" and cl["rule_name"] == "Lateral Movement Detected"
    assert triage._cluster_to_llm_payload(cl)["rule_name"] == "Lateral Movement Detected"
    assert core.merge_cluster(cl, None)["rule_name"] == "Lateral Movement Detected"


# ─── investigation timeline time split ───

def test_timeline_time_range_is_not_read_as_utc_offset():
    from backend.investigate import _split_timeline_time
    # "-21:05" here is the end of a range, not an offset; before, ":47" leaked into the event.
    assert _split_timeline_time("2026-09-28 21:05:36-21:05:47") == ("2026-09-28 21:05:36", "21:05:47")
    assert _split_timeline_time("2026-09-28T21:05:36+08:00") == ("2026-09-28T21:05:36+08:00", "")
    assert _split_timeline_time("2026-09-28T21:05:36+08:00 ~ 2026-09-28T21:06:00+08:00")[0] == "2026-09-28T21:05:36+08:00"
    assert _split_timeline_time("after 20:16:59") == ("", "after 20:16:59")


def test_timeline_range_end_goes_to_time_end_not_event():
    from backend.investigate import _normalize
    tl = _normalize({"timeline": [
        {"time": "2026-10-08 19:15:34 ~ 19:15:57", "event": "12 failures"},
        {"time": "2026-10-08T19:16:03+08:00 ~ 2026-10-08T19:46:03+08:00", "event": "quiet"},
        {"time": "2026-10-08 19:16:03 (approx.)", "event": "login"},
    ]}, 0)["timeline"]
    assert tl[0] == {"time": "2026-10-08 19:15:34", "time_end": "19:15:57", "event": "12 failures"}
    assert tl[1]["time_end"] == "19:46:03+08:00" and tl[1]["event"] == "quiet"
    # Not a time: still folded into the event text, nothing lost.
    assert "time_end" not in tl[2] and "(approx.)" in tl[2]["event"]


def test_llm_env_without_base_url_is_unconfigured(monkeypatch):
    from backend import llm_router
    monkeypatch.setenv("LLM_API_KEY", "k")
    monkeypatch.setenv("LLM_MODEL", "m")
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    assert llm_router._from_env().providers == []
    monkeypatch.setenv("LLM_BASE_URL", "https://api.example/v1")
    assert [p.base_url for p in llm_router._from_env().providers] == ["https://api.example/v1"]
