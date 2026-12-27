# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Notification templates follow the output language (see output_lang)."""
import contextvars

from backend import output_lang
from backend.notify import dingtalk, email, feishu
from backend.notify.payload import from_alert, from_report

ALERT = {"severity": "high", "rule_name": "SSH brute force", "attack_intent": "Brute force",
         "count": 12}
REPORT = {"label": "daily",
          "summary": {"exec": {"alerts_total": 42, "high_critical": 7},
                      "alerts": {"total": 42},
                      "audit": {"total": 5, "success_rate": 98.5, "unique_users": 2}},
          "security_triage": {"total_alerts": 3, "total_clusters": 1, "likely_fp": 0},
          "end_at": "2026-09-28T00:00:00"}


def _in(lang, fn):
    def run():
        output_lang.set_for_request(lang)
        return fn()
    return contextvars.Context().run(run)


def test_alert_payload_labels_follow_language():
    en = _in("en", lambda: from_alert(ALERT, base_url="https://rst"))
    zh = _in("zh", lambda: from_alert(ALERT, base_url="https://rst"))
    assert en.heading == "Alert · SSH brute force"
    assert [k for k, _ in en.fields][:3] == ["Severity", "Attack intent", "Hits"]
    assert zh.heading == "实时告警 · SSH brute force"
    assert [k for k, _ in zh.fields][:3] == ["严重度", "攻击意图", "命中数"]


def test_fallback_title_follows_language():
    assert _in("en", lambda: from_alert({}).subject) == "Security alert"
    assert _in("zh", lambda: from_alert({}).subject) == "安全告警"


def test_feishu_card_in_english():
    card = _in("en", lambda: feishu.render(from_alert(ALERT, base_url="https://rst")))
    text = str(card)
    assert "**Severity**: HIGH" in text and "View in RST" in text
    assert "严重度" not in text and "在产品中查看" not in text


def test_dingtalk_in_chinese():
    body = _in("zh", lambda: dingtalk.render(from_alert(ALERT, base_url="https://rst")))
    assert "**攻击意图**：Brute force" in body["markdown"]["text"]
    assert "[在产品中查看](https://rst/v2/triage)" in body["markdown"]["text"]


def test_report_email_subject_and_body():
    en = _in("en", lambda: email.render(from_report(REPORT, base_url="https://rst")))
    assert en["subject"] == "[RST] daily scheduled report · 2026-09-28"
    assert "Success rate" in en["text"] and "View in console: https://rst/v2/reports" in en["text"]
    zh = _in("zh", lambda: email.render(from_report(REPORT, base_url="https://rst")))
    assert zh["subject"] == "[RST] daily巡检报告 · 2026-09-28"
    assert "成功率" in zh["text"]


def test_report_card_reads_the_nested_summary():
    """summary 现在是 {exec, alerts, audit, ...}；按老的扁平字段读，卡片全是 0 / —。"""
    fields = dict(_in("en", lambda: from_report(REPORT)).fields)
    assert fields["Offenses"] == "42"
    assert fields["High / critical"] == "7"
    assert fields["AI calls"] == "5"
    assert fields["Success rate"] == "98.5%"
    assert fields["Unique users"] == "2"
