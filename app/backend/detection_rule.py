# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Rule Copilot: take a natural-language description of a detection intent and
produce a QRadar rule design (Rule Wizard tests + response + back-test AQL).

QRadar 7.5 exposes no API to create custom rules, so nothing here writes to the
Console. The analyst transcribes the design into the wizard; the back-test AQL
runs through the ordinary read-only /api/execute path.

SEC-CC-1: the normalization engine and the authoring brief live in the sealed
core (``premium/detection_rule_copilot.sealed``); see feature_unlock.py.
"""

import logging
from typing import Any

from . import feature_unlock, llm_reasoning, output_lang
from .llm import lift_contract_keys, parse_json
from .llm_router import get_router
from .prompts import build_detection_rule_prompt, detection_rule_system_prompt

logger = logging.getLogger("rst.detection_rule")

FEATURE = "detection_rule_copilot"


async def generate_detection_rule(
    question: str,
    columns: list[dict[str, Any]],
    existing_rules: list[str] | None = None,
    rule_type_hint: str | None = None,
    reasoning: str | None = None,
) -> dict[str, Any]:
    core = feature_unlock.load_premium(FEATURE)
    normalize = core["normalize"]

    user_prompt = build_detection_rule_prompt(question, columns, existing_rules, rule_type_hint)
    resp, _provider = await get_router().chat_completion(
        messages=[
            {"role": "system", "content": detection_rule_system_prompt()},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0,
        # 规则设计：输出结构固定，low 15s 出齐 tests/response/AQL/MITRE；用户开关可覆盖
        reasoning=llm_reasoning.from_request(reasoning, "low"),
    )
    if not resp.choices:
        raise RuntimeError(output_lang.t("模型未返回内容,请重试。", "The model returned no content; try again."))
    raw = resp.choices[0].message.content or ""
    try:
        payload = parse_json(raw)
    except ValueError as e:
        raise RuntimeError(output_lang.t(f"模型输出无法解析,请重试: {e}", f"Could not parse the model output; try again: {e}"))
    if not isinstance(payload, dict):
        raise RuntimeError(output_lang.t("模型返回格式异常,请重试。", "The model returned an unexpected format; try again."))
    payload = lift_contract_keys(payload, "rule")
    result = normalize(payload, "events")
    if isinstance(result, dict):
        result["rag_chunks_used"] = 0
    return result
