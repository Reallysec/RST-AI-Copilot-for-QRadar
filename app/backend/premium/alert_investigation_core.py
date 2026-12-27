# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Alert investigation — the single-shot analyst prompt and the checks on its verdict.
The agentic prompt and its tool are in ``ee/agentic_prompts.py``.

SEC-CC-1 sealed core — the part of this feature that is the product's IP.
Ships ENCRYPTED as ``premium/alert_investigation.sealed``; this plaintext lives only in
the build vault (``premium_src/``, git- and docker-ignored) and is exec'd from
the decrypted blob at runtime by ``feature_unlock.load_premium``.

RULES FOR THIS FILE
  * stdlib only — it is exec'd in an isolated namespace, ``backend.*`` is not
    importable from here. Anything it needs from the shell is passed in.
  * pure: no I/O, no ES, no LLM calls. The shell does the plumbing.
  * every public name here is the contract the shell reads out of the
    namespace dict; renaming one is an API change for the shell.
"""

from typing import Any


def system_prompt(json_only: str, output_discipline: str) -> str:
    return (
    """你是 SOC 高级分析师。给定一条 QRadar Offense（含 magnitude、offense_source、触发规则、类别）以及构成该 Offense 的关联事件（AQL INOFFENSE 拉取），输出**事件调查结论**。

"""
    + json_only
    + """

{
  "summary": "1-2 句中文总结这次事件的本质",
  "alert_type": "推断的告警类型，如：暴力破解、SQL 注入、横向移动、可疑外联、内网扫描、SSRF、Webshell 上传、账号泄漏、异常登录、unknown",
  "severity": "info | low | medium | high | critical",
  "is_likely_false_positive": true | false,
  "false_positive_reason": "若判定 FP，给出具体理由；否则空字符串",
  "fp_counter_evidence": ["与 FP 判定相冲突的证据（同一来源/账号在窗口内的特权登录、账户创建、外网直连、审计清除等）；为空才允许 is_likely_false_positive=true"],
  "timeline": [
    {"time": "ISO timestamp 或相对描述", "event": "中文事件描述"}
  ],
  "attack_chain": [
    {"phase": "MITRE 战术阶段（中文，如 初始访问 / 执行 / 持久化 / 权限提升 / 凭证访问 / 发现 / 横向移动 / 收集 / C2 / 数据泄漏 / 影响）", "evidence": "对应这阶段的具体证据日志/字段值"}
  ],
  "mitre_techniques": [
    {"id": "T1234（真实编号，不会就别编）", "name": "技术名英文", "evidence": "支撑证据"}
  ],
  "affected_assets": [
    {"type": "host | user | ip | domain | url | account", "id": "实体值"}
  ],
  "recommended_actions": ["按优先级降序的处置建议（中文，可执行）"],
  "confidence": "low | medium | high"
}

要求：
- timeline 按时间升序，最多 8 条
- attack_chain 按 MITRE 战术顺序排列
- mitre_techniques 必须用真实 ATT&CK 编号 + 英文名；不确定就不要列
- false_positive 判定要谨慎，给具体理由（如：扫描器 user-agent 已加白名单、非业务时段管理员合法运维等）
- **判 FP 前必须核对**：同一来源 IP / 同一账号在时间窗内有无特权登录（4672 / Admin Login）、账户创建或改组（useradd / 4720 / 4728）、从外网 IP 直连成功、审计日志清除（1102）、可疑进程（powershell -enc / procdump / rundll32 comsvcs / PSEXESVC）。有任一项就填进 fp_counter_evidence 且 **不得** 判 FP
- 源端口递增、publickey 登录成功、命令行工具的 user-agent 都是任何客户端的正常表现，**不构成**「自动化 / 运维」证据
- 用户名、IP、主机名、进程名必须**逐字**来自 Offense 字段或证据行，不得推测、补全或举例；证据里没有的实体不要写进 affected_assets / timeline / summary
- 上下文日志为空时仍可分析告警本身，但应在 confidence 上反映这一点
- 如用户消息以 "Reference materials:" 段开头，那是来自客户知识库的检索结果（Runbook / SOP / 资产说明）。优先用其中的处置流程和业务背景指导 attack_chain / recommended_actions；若与告警事实冲突，以告警事实为准。
- 数组条数上限：attack_chain ≤ 8、mitre_techniques ≤ 6、affected_assets ≤ 10、recommended_actions ≤ 6
"""
    + output_discipline
)


# ── Post-checks on the model's verdict (pure; the shell calls them after parsing) ──

import re as _re

# `x` octets: field masking renders IPs as 10.10.x.x — the prefix is all _is_private needs.
_IP_RE = _re.compile(r"\b(?:[\dx]{1,3}\.){3}[\dx]{1,3}\b")

# Keyword sets the FP guard and the report caveat both key on. Matched against
# QIDNAME / CATEGORYNAME / payload text in evidence rows and against the
# model's own timeline / attack_chain text — so it works whether the shell hands
# us raw rows or only the verdict.
FP_CONFLICT_MARKERS: dict[str, tuple[str, ...]] = {
    "特权登录": ("Admin Login Successful", "4672", "special privileges", "特权登录", "Root Login"),
    "账户创建/改组": ("User Account Added", "User Added To Group", "useradd", "usermod", "4720", "4728", "4732", "新建账号", "新用户"),
    "外网直连成功": ("Accepted password", "Accepted publickey", "User Login Success"),
    "审计清除": ("Audit Log Cleared", "1102", "4719", "审计日志清除", "rm -rf /var/log"),
    "可疑进程": ("powershell", "-enc", "procdump", "lsass", "comsvcs", "MiniDump", "PSEXESVC", "psexec", "rundll32"),
}
_PRIVATE_PREFIXES = ("10.", "192.168.")


def _is_private(ip: str) -> bool:
    if ip.startswith(_PRIVATE_PREFIXES):
        return True
    if ip.startswith("172."):
        try:
            return 16 <= int(ip.split(".")[1]) <= 31
        except ValueError:
            return False
    return False


def fp_conflicts(investigation: dict[str, Any], evidence_rows: list[dict[str, Any]] | None = None,
                 unmasked_rows: list[dict[str, Any]] | None = None) -> list[str]:
    """High-risk facts that contradict an FP verdict, as short Chinese lines.
    Sources: the verdict's own timeline / attack_chain / mitre evidence text and
    (optionally) the evidence rows the model saw; `unmasked_rows`, the same rows
    before masking, are searched in their place. Deterministic, no LLM."""
    texts: list[str] = []
    for item in investigation.get("timeline") or []:
        if isinstance(item, dict):
            texts.append(f"{item.get('time', '')} {item.get('event', '')}")
    for item in investigation.get("attack_chain") or []:
        if isinstance(item, dict):
            texts.append(f"{item.get('phase', '')} {item.get('evidence', '')}")
    for item in investigation.get("mitre_techniques") or []:
        if isinstance(item, dict):
            texts.append(str(item.get("evidence", "")))
    searched = list(texts)
    shown = evidence_rows or []
    real = unmasked_rows if unmasked_rows is not None and len(unmasked_rows) == len(shown) else shown
    for row, real_row in zip(shown, real):
        if isinstance(row, dict) and isinstance(real_row, dict):
            texts.append(" ".join(str(v) for v in row.values() if v is not None))
            searched.append(" ".join(str(v) for v in real_row.values() if v is not None))

    out: list[str] = []
    seen: set[str] = set()
    for text, search in zip(texts, searched):
        low = search.lower()
        for label, markers in FP_CONFLICT_MARKERS.items():
            if not any(m.lower() in low for m in markers):
                continue
            if label == "外网直连成功":
                # a login success only conflicts when the source is a public IP
                if not any(not _is_private(ip) for ip in _IP_RE.findall(search)):
                    continue
            key = f"{label}|{text[:120]}"
            if key in seen:
                continue
            seen.add(key)
            out.append(f"{label}：{text.strip()[:160]}")
    return out[:12]


def apply_fp_guard(investigation: dict[str, Any], evidence_rows: list[dict[str, Any]] | None = None,
                   unmasked_rows: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """An FP verdict stands only with no counter-evidence. The model's own
    fp_counter_evidence list plus fp_conflicts() both count. Flips the flag,
    keeps the model's reason in the verdict so the analyst sees why it was
    overruled. Mutates and returns `investigation`."""
    counter = [str(x) for x in (investigation.get("fp_counter_evidence") or []) if str(x).strip()]
    counter += [c for c in fp_conflicts(investigation, evidence_rows, unmasked_rows) if c not in counter]
    investigation["fp_counter_evidence"] = counter[:12]
    if investigation.get("is_likely_false_positive") and counter:
        investigation["is_likely_false_positive"] = False
        reason = investigation.get("false_positive_reason") or ""
        investigation["false_positive_reason"] = (
            f"【已否决】模型判 FP（{reason}），但存在冲突证据：{counter[0]}" if reason
            else f"【已否决】存在与 FP 冲突的证据：{counter[0]}"
        )
        if investigation.get("severity") in ("info", "low"):
            investigation["severity"] = "medium"
    return investigation


def verify_entities(investigation: dict[str, Any], evidence_rows: list[dict[str, Any]], offense: dict[str, Any] | None = None) -> dict[str, Any]:
    """Move affected_assets whose id never appears in the evidence (rows the
    model actually saw, plus the offense record) into `unverified_entities`.
    Exact substring match on the concatenated evidence text; case-insensitive.
    ponytail: a bag-of-text check, not entity resolution — enough to catch
    invented account names; a masked IP compares against the masked text the
    model saw, so it is consistent by construction."""
    parts: list[str] = []
    for row in evidence_rows or []:
        if isinstance(row, dict):
            parts.append(" ".join(str(v) for v in row.values() if v is not None))
    if offense:
        parts.append(" ".join(str(v) for v in offense.values() if v is not None))
    haystack = "\n".join(parts).lower()

    kept: list[dict[str, Any]] = []
    unverified: list[dict[str, Any]] = []
    for asset in investigation.get("affected_assets") or []:
        if not isinstance(asset, dict):
            continue
        ident = str(asset.get("id") or "").strip()
        if not ident or ident.lower() in haystack:
            kept.append(asset)
        else:
            unverified.append(asset)
    investigation["affected_assets"] = kept
    investigation["unverified_entities"] = unverified
    return investigation
