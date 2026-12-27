# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Platform check-up and its fallback reading follow the analyst's UI language."""
import asyncio
import contextvars

from backend import output_lang
from backend.platform_ops import checks, interpret, probe


def _run_in(lang, coro_fn):
    def run():
        output_lang.set_for_request(lang)
        return asyncio.run(coro_fn())

    return contextvars.Context().run(run)


def _console_down(monkeypatch):
    async def about():
        return {}, "timeout"

    monkeypatch.setattr(probe, "about", about)


def test_run_all_console_down_en(monkeypatch):
    _console_down(monkeypatch)
    report = _run_in("en", checks.run_all)
    first, second = report["checks"][0], report["checks"][1]
    assert first["title"] == "Console connection and version"
    assert first["summary"] == "Console unreachable: timeout"
    assert second["title"] == "Managed hosts"
    assert second["summary"] == "Could not check: Console unreachable"


def test_run_all_console_down_zh(monkeypatch):
    _console_down(monkeypatch)
    report = _run_in("zh", checks.run_all)
    assert report["checks"][0]["title"] == "Console 连接与版本"
    assert report["checks"][1]["summary"] == "无法检查：Console 不可达"


def test_interpret_healthy_and_fallback_en():
    healthy = _run_in("en", lambda: interpret.interpret({"checks": [{"verdict": "ok"}]}))
    assert healthy["conclusion"] == "Every check passed; nothing needs attention."

    fb = contextvars.Context().run(lambda: (output_lang.set_for_request("en"),
                                            interpret._fallback([{"verdict": "fail", "title": "x"}]))[1])
    assert fb["conclusion"].startswith("1 failing, 0 to watch")
    assert fb["actions"][0]["how"] == "Verify against the check details above."
