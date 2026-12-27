# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Fixed user-facing backend text follows the UI language (output_lang.t)."""
import asyncio
import contextvars

from backend import offense_routes, output_lang


def _run_in(lang, fn):
    def run():
        output_lang.set_for_request(lang)
        return fn()

    return contextvars.Context().run(run)


def test_escalation_notice_follows_language(monkeypatch):
    from backend.notify import outbox

    sent = []

    async def fake_dispatch(alert, _key):
        sent.append(alert)
        return 1

    class _Req:
        async def json(self):
            return {"cluster": {"priority_rank": 2}}

    monkeypatch.setattr(outbox, "dispatch_alert", fake_dispatch)

    _run_in("en", lambda: asyncio.run(offense_routes.triage_escalate(_Req())))
    _run_in("zh", lambda: asyncio.run(offense_routes.triage_escalate(_Req())))

    assert sent[0]["rule_name"] == "[Escalated #2] Offense cluster"
    assert sent[0]["recommendation"] == "Escalated by an analyst. On-call, please follow up."
    assert sent[1]["rule_name"] == "[升级 #2] Offense 聚类"
    assert sent[1]["recommendation"] == "已由分析员升级，请值班跟进。"
