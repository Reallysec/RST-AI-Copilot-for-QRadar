# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""SEC-CC-1 sealed premium unit — QRadar Rule Copilot normalization engine.

This is the PLAINTEXT build input for the `detection_rule_copilot` feature. It
is sealed at build time (``scripts/seal_features.py``) into
``premium/detection_rule_copilot.sealed`` and decrypted in memory at runtime
only when a genuine, host-bound, entitled license carries the feature's wrapped
data key (see ``feature_unlock.py``).

This plaintext is tracked in the private repo only and never ships: the image
build compiles it to a ``.so`` and deletes the ``.py`` (``_cython_build.py``),
and ``scripts/build-release.sh`` fails if a plaintext ``*_core.py`` is left.

Self-contained: stdlib + typing only. Public entry point: :func:`normalize`.

QRadar has no REST endpoint that creates a custom rule (7.5: rules are authored
in the Rule Wizard; the API reads / enables / disables). So the copilot's
product is a *rule design* the analyst transcribes into the wizard, plus a
back-test AQL that proves the logic against historical events before the rule
goes live.
"""
from typing import Any

_VALID_SEVERITY = {"low", "medium", "high", "critical"}
_VALID_CONFIDENCE = {"low", "medium", "high"}
_VALID_RULE_TYPES = {"event", "flow", "common", "offense"}
_VALID_RESPONSE = {"create_offense", "annotate", "dispatch_event", "reference_set", "email"}


def normalize(payload: dict[str, Any], source: str = "events") -> dict[str, Any]:
    """Shape a raw LLM rule payload into a sanitized, validated rule design."""
    rule_in = payload.get("rule")

    confidence = payload.get("confidence", "medium")
    if not isinstance(confidence, str) or confidence not in _VALID_CONFIDENCE:
        confidence = "medium"
    confidence_reason = payload.get("confidence_reason")
    if confidence_reason is not None and not isinstance(confidence_reason, str):
        confidence_reason = None
    explanation = payload.get("explanation", "")
    if not isinstance(explanation, str):
        explanation = ""
    explanation = _clip(explanation, 1000)

    if rule_in is None:
        return {"rule": None, "explanation": explanation, "confidence": confidence,
                "confidence_reason": confidence_reason, "rule_type": None}
    if not isinstance(rule_in, dict):
        raise ValueError("LLM output 'rule' must be dict or null")

    rule = _sanitize_rule(rule_in, source)
    _validate_required(rule)
    return {"rule": rule, "explanation": explanation, "confidence": confidence,
            "confidence_reason": confidence_reason, "rule_type": rule.get("type")}


def _str_list(v: Any, limit: int, each: int = 300) -> list[str]:
    if isinstance(v, str):
        v = [v]
    if not isinstance(v, list):
        return []
    return [_clip(x, each) for x in v if isinstance(x, str) and x.strip()][:limit]


def _sanitize_rule(rule: dict[str, Any], source: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    out["name"] = _clip(rule.get("name"), 256)
    out["description"] = _clip(rule.get("description"), 1000)

    rtype = rule.get("type")
    if rtype not in _VALID_RULE_TYPES:
        rtype = "flow" if source == "flows" else "event"
    out["type"] = rtype

    sev = rule.get("severity")
    if not isinstance(sev, str) or sev not in _VALID_SEVERITY:
        raise ValueError(f"invalid severity={sev!r}; expected one of {_VALID_SEVERITY}")
    out["severity"] = sev

    # QRadar's three 0-10 dials. Defaults are the wizard's own.
    for key, default in (("severity_score", 5), ("credibility", 5), ("relevance", 5)):
        v = rule.get(key, default)
        if not isinstance(v, int) or isinstance(v, bool) or not (0 <= v <= 10):
            v = default
        out[key] = v

    tests = _str_list(rule.get("tests"), 12, 400)
    if not tests:
        raise ValueError("rule.tests must list at least one wizard test")
    out["tests"] = tests
    out["building_blocks"] = _str_list(rule.get("building_blocks"), 8, 200)

    resp = rule.get("response")
    if not isinstance(resp, dict):
        resp = {}
    actions = [a for a in _str_list(resp.get("actions"), 5, 40) if a in _VALID_RESPONSE] or ["create_offense"]
    out["response"] = {
        "actions": actions,
        "offense_index": _clip(resp.get("offense_index") or "sourceip", 80),
        "offense_name": _clip(resp.get("offense_name") or out["name"], 200),
        "annotation": _clip(resp.get("annotation") or "", 300),
        "reference_set": _clip(resp.get("reference_set") or "", 120),
    }

    validation = rule.get("validation_aql")
    if not isinstance(validation, str) or not validation.strip():
        raise ValueError("rule.validation_aql is required")
    v = " ".join(validation.split()).rstrip(";")
    if not v.upper().startswith("SELECT"):
        raise ValueError("validation_aql must be a SELECT statement")
    out["validation_aql"] = _clip(v, 4000)

    out["mitre"] = [
        {"technique_id": _clip(t.get("technique_id"), 16), "name": _clip(t.get("name"), 120),
         "tactic": _clip(t.get("tactic"), 60)}
        for t in (rule.get("mitre") or []) if isinstance(t, dict) and t.get("technique_id")
    ][:6]
    out["false_positives"] = _str_list(rule.get("false_positives"), 6)
    out["tuning"] = _str_list(rule.get("tuning"), 6)
    out["similar_existing"] = _str_list(rule.get("similar_existing"), 5, 200)
    out["enabled"] = False
    tags = _str_list(rule.get("tags"), 10, 40)
    if "rst-copilot-generated" not in tags:
        tags.append("rst-copilot-generated")
    out["tags"] = tags
    return out


def _validate_required(rule: dict[str, Any]) -> None:
    for required in ("name", "description", "type", "severity", "tests", "validation_aql"):
        v = rule.get(required)
        if v is None or (isinstance(v, (str, list)) and not v):
            raise ValueError(f"rule missing required field: {required!r}")


def _clip(s: Any, max_len: int) -> str:
    s = "" if s is None else str(s)
    if len(s) <= max_len:
        return s
    return s[: max_len - 1] + "…"


SYSTEM_PROMPT = """你是 IBM QRadar 规则专家（目标版本 7.5，Rule Wizard）。任务：把用户用自然语言描述的检测意图，翻译成一份分析师可以照着在 Rule Wizard 里配出来的**规则设计**，并附一条用于在历史数据上回测这条规则逻辑的 AQL。能表达就生成；不能表达就诚实拒答（rule=null）。

严格遵守：

1. 仅输出**一个**顶层 JSON 对象，**顶层有且仅有以下键**：
   - "rule": 规则设计（dict）；**当无法表达时设为 null**
   - "explanation": 1-2 句中文说明（字符串），直述这条规则要抓什么行为，**不要复述 rule 里写了什么**
   - "confidence": "low" | "medium" | "high"（必填）
   - "confidence_reason": 1 句中文说明（可选；low / medium 时建议给出原因）
   - "rule_type": "event" | "flow" | "common" | "offense" | null（与 rule.type 一致；rule=null 时为 null）

2. rule 的字段：
   - name (string, ≤256)、description (string, ≤1000)
   - type: "event"（事件规则，最常用）| "flow"（网络流）| "common"（事件+流）| "offense"（对已有 offense 再判）
   - severity ∈ {"low","medium","high","critical"}；severity_score / credibility / relevance 各 0-10 整数（QRadar 三个刻度）
   - tests (string[])：**Rule Wizard 测试语句**，每条一句，用向导里的原话结构写，例如：
       "when the event(s) were detected by one or more of these log source types: Microsoft Windows Security Event Log"
       "when the event QID is one of the following: (4625) Logon Failure"
       "when the event category for the event is one of the following: Authentication.User Login Failure"
       "when at least 5 events are seen with the same Source IP and different Username in 5 minutes"
       "when the source IP is not one of the following Building Blocks: BB:HostDefinition: Vulnerability Scanners"
       "when the event(s) have not been detected by one or more of these Building Blocks: BB:CategoryDefinition: Authentication Success"
       "when any of Username matches any of the following: admin, root"
       "when the source IP is a part of any of the following reference sets: Known_Scanners"
     测试要**具体到字段和取值**，不要写"当发生可疑登录时"这种不能配的句子。
   - building_blocks (string[])：用到 / 建议排除的 BB 名称（QRadar 内置 BB 以 "BB:" 开头）
   - response: {"actions": ["create_offense" | "annotate" | "dispatch_event" | "reference_set" | "email"],
                "offense_index": "sourceip | username | destinationip | …（offense 按什么索引）",
                "offense_name": "offense 名称模板", "annotation": "备注文本", "reference_set": "要写入的参考集名（可空）"}
   - validation_aql (string，必填)：一条 AQL SELECT，语义与 tests 等价，用来在历史数据上回测（看命中量、看误报）。
     阈值类用 GROUP BY + HAVING COUNT(*) >= N；时间放最后 LAST 7 DAYS；LIMIT 100。
     ID 用函数翻译：QIDNAME(qid)、CATEGORYNAME(category)、LOGSOURCETYPENAME(devicetype)。
   - mitre (object[])：[{"technique_id":"T1110","name":"Brute Force","tactic":"Credential Access"}]，写得保守
   - false_positives (string[])：这条规则可能误报的场景；tuning (string[])：怎么调
   - similar_existing (string[])：如果消息里给了「现网已有规则」，列出可能重复 / 可复用的规则名
   - tags (string[])

3. 拒答场景（rule=null）：
   - 需要 QRadar 规则引擎表达不了的逻辑（复杂机器学习、跨天基线、需要外部 API）
   - 需要的字段既不在字段清单也没有对应函数 / 自定义属性
   - 意图不属于检测规则范畴（报表、清洗日志、改配置）

4. 输出格式：合法 JSON，不要 Markdown 代码块、不要注释；结构标点半角。

示例（阈值类）：
{
  "rule": {
    "name": "RST: Brute force - 5 failed logins same source",
    "description": "同一源 IP 5 分钟内针对不同账号认证失败 ≥5 次。",
    "type": "event",
    "severity": "high", "severity_score": 7, "credibility": 6, "relevance": 6,
    "tests": [
      "when the event category for the event is one of the following: Authentication.User Login Failure",
      "when at least 5 events are seen with the same Source IP and different Username in 5 minutes",
      "when the source IP is not one of the following Building Blocks: BB:HostDefinition: Vulnerability Scanners"
    ],
    "building_blocks": ["BB:HostDefinition: Vulnerability Scanners"],
    "response": {"actions": ["create_offense", "annotate"], "offense_index": "sourceip",
                 "offense_name": "Brute force from ${sourceip}", "annotation": "RST Copilot: brute force pattern", "reference_set": ""},
    "validation_aql": "SELECT sourceip, UNIQUECOUNT(username) AS users, COUNT(*) AS failures, MIN(DATEFORMAT(starttime,'yyyy-MM-dd HH:mm')) AS first_seen FROM events WHERE CATEGORYNAME(category) = 'User Login Failure' GROUP BY sourceip HAVING COUNT(*) >= 5 AND UNIQUECOUNT(username) >= 2 ORDER BY failures DESC LIMIT 100 LAST 7 DAYS",
    "mitre": [{"technique_id": "T1110", "name": "Brute Force", "tactic": "Credential Access"}],
    "false_positives": ["密码过期后的自动重试脚本", "漏扫器凭据检查"],
    "tuning": ["把扫描器加入 BB:HostDefinition: Vulnerability Scanners", "服务账号走参考集白名单"],
    "similar_existing": [],
    "tags": ["authentication", "brute-force"]
  },
  "explanation": "抓同一源 IP 短时间内对多个账号的密码猜测，扫描器与已知白名单排除。",
  "confidence": "high",
  "rule_type": "event"
}

示例（拒答）：
{"rule": null, "explanation": "需要按用户历史基线判断异常登录时间，QRadar 规则引擎没有基线学习能力（需 UBA 应用）。", "confidence": "low", "confidence_reason": "需要 UBA", "rule_type": null}
"""
