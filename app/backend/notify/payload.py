# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""中立投递事件 —— 生产者产它，渠道渲染它。

原来报告调度器和告警摄取直接产飞书卡片。接第二个平台时第一个炸的就是这里：钉钉
的 markdown、企业微信的 markdown、邮件的 HTML 谁也不认飞书的 card schema，而卡片
是在生产者那儿拼好的，等于每加一个渠道就要回去改一次生产者。

现在生产者只回答「发生了什么」：标题、严重度、若干条 (标签, 值)、正文、链接。
「长什么样」归渠道。

值一律是**已经格式化好的字符串**（`1,234`、`97%`），不是原始数字 —— 千分位和百分号
是内容的一部分，不该让四个渠道各写一遍。转义则相反，归渠道：飞书要转 lark_md 的
元字符，邮件要转 HTML 实体，规则不一样。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .. import output_lang

SEVERITY_ORDER = ["info", "low", "medium", "high", "critical"]


@dataclass(frozen=True)
class Payload:
    #: 'report' | 'alert' —— 生产者，不是渠道
    kind: str
    #: 事件主体（"过去 24 小时" / 规则名），渠道拿它拼自己的标题
    subject: str
    #: 完整标题（"安全巡检报告 · 过去 24 小时"）
    heading: str
    severity: str
    #: (标签, 值)，顺序即展示顺序
    fields: tuple[tuple[str, str], ...] = ()
    #: 正文全文。只有邮件用得上 —— IM 卡片有 ~30KB 上限，塞不进去。
    body_md: str = ""
    #: 产品内的完整链接，空表示不给按钮
    link: str = ""
    #: 值里含攻击者可控内容（规则名、主体值、建议）。渠道据此决定转义力度；
    #: 目前四个渠道都是无条件转义，留着是为了让这件事在数据里是显式的。
    untrusted: bool = False
    extra: dict[str, Any] = field(default_factory=dict)


def worst_severity(counts: dict[str, int] | None) -> str:
    """一份 {severity: n} 里最狠的那档。空 → info。"""
    if not counts:
        return "info"
    present = [s for s in SEVERITY_ORDER if counts.get(s)]
    return present[-1] if present else "info"


def _link(base_url: str, path: str) -> str:
    return f"{base_url.rstrip('/')}{path}" if base_url else ""


def from_report(report: dict[str, Any], *, base_url: str = "") -> Payload:
    t = output_lang.t
    label = report.get("label") or report.get("period") or t("巡检报告", "Scheduled report")
    summary = report.get("summary") or {}
    sec = report.get("security_triage") or {}
    # summary 是 {exec, alerts, analysis, log_sources, audit}；AI 调用的数在 audit 里。
    # success_rate 已经是百分数（98.5），不是比例。
    au = summary.get("audit") or {}
    ex = summary.get("exec") or {}
    rate = au.get("success_rate")
    alerts_total = ex.get("alerts_total", (summary.get("alerts") or {}).get("total", 0))

    fields: list[tuple[str, str]] = [
        (t("周期", "Period"), str(label)),
        (t("区间", "Range"), f"{report.get('start_at', '?')} → {report.get('end_at', '?')}"),
        (t("告警总数", "Offenses"), f"{alerts_total or 0:,}"),
        (t("高危及以上", "High / critical"), f"{ex.get('high_critical', 0) or 0:,}"),
        (t("AI 调用", "AI calls"), f"{au.get('total', 0) or 0:,}"),
        (t("成功率", "Success rate"),
         f"{rate:.1f}%" if isinstance(rate, (int, float)) and au.get("total") else "—"),
        (t("唯一用户", "Unique users"), str(au.get("unique_users", 0))),
    ]
    if sec:
        alerts, clusters, fp = (
            f"{sec.get('total_alerts', 0):,}", sec.get("total_clusters", 0), sec.get("likely_fp", 0),
        )
        fields.append((
            t("告警分诊", "Offense triage"),
            t(f"告警 {alerts} · 聚类 {clusters} · 疑似误报 {fp}",
              f"Alerts {alerts} · Clusters {clusters} · Likely false positives {fp}"),
        ))
    if report.get("license_status"):
        fields.append(("License", str(report["license_status"])))

    return Payload(
        kind="report",
        subject=str(label),
        heading=t(f"安全巡检报告 · {label}", f"Security report · {label}"),
        severity=worst_severity(sec.get("severity_counts")),
        fields=tuple(fields),
        body_md=str(report.get("markdown") or ""),
        link=_link(base_url, "/v2/reports"),
        extra={"end_at": report.get("end_at", "")},
    )


def from_alert(alert: dict[str, Any], *, base_url: str = "") -> Payload:
    t = output_lang.t
    severity = (alert.get("severity") or "info").lower()
    subject = (
        alert.get("rule_name") or alert.get("rule_id")
        or alert.get("attack_intent") or alert.get("title") or t("安全告警", "Security alert")
    )

    fields: list[tuple[str, str]] = [(t("严重度", "Severity"), severity.upper())]
    if alert.get("attack_intent"):
        fields.append((t("攻击意图", "Attack intent"), str(alert["attack_intent"])))
    subj_field, subj_value = alert.get("subject_field"), alert.get("subject_value")
    if subj_field or subj_value:
        fields.append((t("主体", "Subject"), f"{subj_field or '?'} = {subj_value or '?'}"))
    if alert.get("count"):
        c = alert["count"]
        fields.append((t("命中数", "Hits"), f"{int(c):,}" if str(c).isdigit() else str(c)))
    when = alert.get("last_seen") or alert.get("occurred_at") or alert.get("@timestamp")
    if when:
        fields.append((t("时间", "Time"), str(when)))
    if alert.get("summary"):
        fields.append((t("摘要", "Summary"), str(alert["summary"])))
    if alert.get("recommendation"):
        fields.append((t("建议", "Recommendation"), str(alert["recommendation"])))

    return Payload(
        kind="alert",
        subject=str(subject),
        heading=t(f"实时告警 · {subject}", f"Alert · {subject}"),
        severity=severity,
        fields=tuple(fields),
        # 告警去向是外部服务，规则名和主体值都可能是攻击者写进日志的东西。
        untrusted=True,
        link=_link(base_url, "/v2/triage"),
    )
