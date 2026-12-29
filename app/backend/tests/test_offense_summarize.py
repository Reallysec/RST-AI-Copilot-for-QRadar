# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""One-sentence offense summary: token budget and empty replies (no live LLM)."""
import asyncio
import logging
from types import SimpleNamespace

from backend.offenses import summarize


def test_thinking_models_get_room_and_an_empty_summary_is_logged(monkeypatch, caplog):
    """关不掉推理的模型先花 token 思考：额度太小正文就是空的，而且以前没有任何日志。"""
    monkeypatch.delenv("RST_ALERT_SUMMARY", raising=False)
    monkeypatch.delenv("RST_ALERT_SUMMARY_MIN_SEVERITY", raising=False)
    # configure_logging (run by other tests) stops "rst" records from reaching caplog
    monkeypatch.setattr(logging.getLogger("rst"), "propagate", True)
    seen = {}

    class _Router:
        content = ""

        async def chat_completion(self, **kw):
            seen.update(kw)
            choice = SimpleNamespace(message=SimpleNamespace(content=self.content), finish_reason="length")
            return SimpleNamespace(choices=[choice]), None

    router = _Router()
    monkeypatch.setattr(summarize, "get_router", lambda: router)
    alert = {"rule_name": "x", "severity": "high"}

    with caplog.at_level("WARNING", logger="rst.offenses.summarize"):
        assert asyncio.run(summarize.summarize(alert)) == ""
    assert seen["max_tokens"] >= 4096
    empty = [r for r in caplog.records if r.getMessage() == "offense_summary_empty"]
    assert [r.finish_reason for r in empty] == ["length"]

    # 思考占掉大半额度、正文只剩半句时也要留日志。
    router.content = "互联网"
    with caplog.at_level("WARNING", logger="rst.offenses.summarize"):
        assert asyncio.run(summarize.summarize(alert)) == "互联网"
    assert "offense_summary_truncated" in caplog.text

    # 英文一句话超过 80 个字符也不截断。
    router.content = "Repeated failed SSH logins against web-prod-01 from one external address suggest a brute force."
    assert asyncio.run(summarize.summarize(alert)) == router.content
