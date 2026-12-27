# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Report headings and labels follow the UI language at render time (see output_lang)."""
import contextvars

from backend import output_lang, report_agg, report_render

CTX = {
    "alerts": {"total": 3, "severity": [{"severity": "high", "count": 3, "pct": 100}],
               "top_entities": [], "degraded": None},
    "analysis": {"total": 1},
    "log_sources": {"degraded": "boom"},
}

def _render_in(lang, fn):
    def run():
        output_lang.set_for_request(lang)
        return fn()

    return contextvars.Context().run(run)


def test_ops_report_sections_in_english():
    md = "\n".join(_render_in("en", lambda: report_render._section_exec(CTX)
                              + report_render._section_log_sources(CTX)))
    assert "## 1. Executive summary" in md
    assert "- **Total offenses**: 3" in md
    assert "## 7. Log source health" in md
    assert "do not reflect reality" in md
    assert not any("一" <= ch <= "鿿" for ch in md)


def test_ops_report_sections_in_chinese():
    md = "\n".join(_render_in("zh", lambda: report_render._section_exec(CTX)))
    assert "## 一、高管摘要" in md
    assert "- **Offense 总数**：3" in md


def test_degraded_source_label_follows_language():
    en = _render_in("en", lambda: report_agg.collect_degraded(CTX))
    zh = _render_in("zh", lambda: report_agg.collect_degraded(CTX))
    assert en == [{"source": "log_sources", "label": "Log sources", "reason": "boom"}]
    assert zh[0]["label"] == "日志源"


def test_appendix_success_rate_is_already_a_percentage():
    """report_agg 给的 success_rate 已是 98.5（百分数）；再 ×100 会写成 9850.0%。"""
    md = "\n".join(_render_in("en", lambda: report_render._section_appendix(
        {"audit": {"total": 200, "success_rate": 98.5, "degraded": None}})))
    assert "98.5%" in md and "9850" not in md
