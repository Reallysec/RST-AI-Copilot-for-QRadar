# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import asyncio
import json
import logging
import os
import re
from typing import Any

from openai import AsyncOpenAI

from .api_errors import ApiError, error_payload
from .llm_router import get_router
from .prompts import system_prompt, build_user_prompt
from . import aql as aql_mod
from . import output_lang
from . import llm_reasoning

_VALID_CONFIDENCE = {"low", "medium", "high"}

logger = logging.getLogger("rst.llm")


def nl2aql_reasoning() -> str | None:
    """NL→AQL 这一步要多少推理。默认 low：输出格式是死的（一条 AQL 字符串），
    要的是「看清字段、别猜值」，不是长链推理。2026-09-14 实测 ark-code-latest
    开思考首字 30s、个别 300s 不出字。`native` = 不传参数，按模型默认。"""
    v = os.environ.get("RST_NL2AQL_REASONING", "").strip().lower() or "low"
    if v in ("none", "low", "high"):
        return v
    return None


def first_token_timeout_s() -> float:
    """流式生成里「第一个正文字符」的硬上限。思考模型可以想很久；超过这个数
    就中止并告诉用户换个问法 / 重试，而不是转圈到网关超时。0 = 不限。"""
    try:
        v = float(os.environ.get("RST_LLM_FIRST_TOKEN_TIMEOUT_S", "45") or "45")
    except ValueError:
        return 45.0
    return v if v > 0 else 0.0


def _reasoning_delta(chunk: Any) -> str | None:
    """供应商吐的推理增量（豆包 / DeepSeek / Qwen 都放在 delta.reasoning_content）。
    没有就 None。"""
    try:
        d = chunk.choices[0].delta
    except (AttributeError, IndexError):
        return None
    for name in ("reasoning_content", "reasoning"):
        v = getattr(d, name, None)
        if isinstance(v, str) and v:
            return v
    return None


def _get_client() -> AsyncOpenAI:
    """Backward-compat shim — returns the FIRST enabled provider's client.

    Kept so legacy code that imported `_get_client` keeps working. New code
    should use `get_router().chat_completion(...)` for failover support.
    """
    router = get_router()
    enabled = next((p for p in router.providers if p.enabled), None)
    if not enabled:
        raise ApiError("llm_not_configured", 503)
    return router._get_client(enabled)


def parse_time_intent(payload: dict[str, Any]) -> dict[str, Any] | None:
    """从模型输出里取出 `time_intent`，形状不对就当没有。

    它决定「问题里的时间」和「界面上的筛选器」谁说了算，所以宁可判成没有（退回
    筛选器优先，也就是加这个字段之前的行为），也不要把一个半截的对象往下传。
    """
    raw = payload.get("time_intent")
    if not isinstance(raw, dict) or not raw.get("explicit"):
        return None
    out: dict[str, Any] = {"explicit": True}
    for key in ("text", "since", "until"):
        v = raw.get(key)
        if isinstance(v, str) and v.strip():
            out[key] = v.strip()
    # 没有 since 就没法同步筛选器，也没法说清「按问题里的时间」是哪一段 —— 这种
    # 半截的声明不如不要。
    return out if "since" in out else None


async def generate_aql(
    question: str,
    source: str,
    columns: list[dict[str, Any]],
    prior_turns: list[dict[str, Any]] | None = None,
    log_source_whitelist: list[str] | None = None,
    log_sources_hint: list[str] | None = None,
    examples: list[dict[str, Any]] | None = None,
    reasoning: str | None = None,
) -> tuple[str | None, str, str, str | None, dict[str, Any] | None]:
    """Returns (aql_or_none, explanation, confidence, confidence_reason, time_intent)."""
    router = get_router()
    messages = [
        {"role": "system", "content": system_prompt()},
        {"role": "user", "content": build_user_prompt(
            question, source, columns, prior_turns=prior_turns,
            log_source_whitelist=log_source_whitelist, log_sources_hint=log_sources_hint,
            examples=examples)},
    ]
    resp, provider = await router.chat_completion(
        messages=messages, temperature=0, reasoning=llm_reasoning.from_request(reasoning, nl2aql_reasoning()),
    )
    if not resp.choices:
        raise ValueError(output_lang.t("模型未返回内容,请重试。", "The model returned no content; try again."))
    raw = resp.choices[0].message.content or ""
    payload = await parse_or_retry(raw, messages)

    if "aql" not in payload:
        raise ValueError(f"LLM output missing 'aql' key. Raw: {raw[:500]}")
    aql = normalize_aql(payload["aql"])
    if aql is not None:
        aql = await repair_invalid_query(messages, aql)

    confidence = payload.get("confidence", "medium")
    if not isinstance(confidence, str) or confidence not in _VALID_CONFIDENCE:
        confidence = "medium"
    confidence_reason = payload.get("confidence_reason")
    if confidence_reason is not None and not isinstance(confidence_reason, str):
        confidence_reason = None
    return (aql, payload.get("explanation", ""), confidence, confidence_reason,
            parse_time_intent(payload))


async def generate_aql_stream(
    question: str,
    source: str,
    columns: list[dict[str, Any]],
    prior_turns: list[dict[str, Any]] | None = None,
    log_source_whitelist: list[str] | None = None,
    log_sources_hint: list[str] | None = None,
    examples: list[dict[str, Any]] | None = None,
    reasoning: str | None = None,
):
    """Streaming version of generate_aql. Yields a series of dicts:

      {type: "thinking", text: <delta>}          模型的推理增量（有就转发）
      {type: "chunk", text: <delta>, provider: <id>}
      {type: "done", aql, explanation, confidence, confidence_reason, time_intent, raw}
      {type: "error", message: <str>, code?: <str>}

    第一个正文字符有硬上限（first_token_timeout_s）：思考模型想过头时中止，
    error 带 code=llm_first_token_timeout，界面据此给「换个问法 / 重试」。
    The caller is responsible for serializing these to SSE frames.
    """
    router = get_router()
    user_prompt = build_user_prompt(
        question, source, columns, prior_turns=prior_turns,
        log_source_whitelist=log_source_whitelist, log_sources_hint=log_sources_hint,
        examples=examples,
    )
    rag_used = 0
    messages = [
        {"role": "system", "content": system_prompt()},
        {"role": "user", "content": user_prompt},
    ]

    accumulated: list[str] = []
    provider_id: str | None = None
    usage_obj: Any = None
    thinking_chars = 0

    agen = router.chat_completion_stream(
        messages=messages, temperature=0, reasoning=llm_reasoning.from_request(reasoning, nl2aql_reasoning()),
    )
    limit = first_token_timeout_s()
    deadline = asyncio.get_running_loop().time() + limit if limit else None
    try:
        while True:
            # 正文没出来之前每一步都套 deadline；出来了就不管了——写正文的速度
            # 不是这里要防的。
            if deadline is not None and not accumulated:
                remaining = deadline - asyncio.get_running_loop().time()
                if remaining <= 0:
                    raise asyncio.TimeoutError
                try:
                    provider, chunk = await asyncio.wait_for(agen.__anext__(), remaining)
                except StopAsyncIteration:
                    break
            else:
                try:
                    provider, chunk = await agen.__anext__()
                except StopAsyncIteration:
                    break
            provider_id = provider.id
            # The final usage-only chunk (empty choices) carries token counts.
            u = getattr(chunk, "usage", None)
            if u is not None:
                usage_obj = u
            think = _reasoning_delta(chunk)
            if think:
                thinking_chars += len(think)
                yield {"type": "thinking", "text": think}
            try:
                delta = chunk.choices[0].delta.content
            except (AttributeError, IndexError):
                delta = None
            if not delta:
                continue
            accumulated.append(delta)
            yield {"type": "chunk", "text": delta, "provider": provider_id}
    except asyncio.TimeoutError:
        await agen.aclose()
        logger.warning(
            "generate_aql_first_token_timeout",
            extra={"limit_s": limit, "thinking_chars": thinking_chars, "provider": provider_id},
        )
        body = error_payload("llm_first_token_timeout", limit_s=int(limit))
        yield {"type": "error", "message": body["detail"], "code": body["code"], "params": body["params"]}
        return
    except ApiError as e:  # e.g. llm_not_configured — keep the code for the UI
        yield {"type": "error", "message": str(e.detail), "code": e.code, "params": e.params}
        return
    except Exception as e:  # noqa: BLE001
        yield {"type": "error", "message": f"LLM streaming failed: {e}"}
        return

    raw = "".join(accumulated)
    try:
        # The retry is a plain (non-streamed) call: the text on screen is already
        # final, and the `done` frame below is what the UI actually consumes.
        payload = await parse_or_retry(raw, messages)
    except ValueError as e:
        yield {"type": "error", "message": f"LLM output is not parseable JSON: {e}"}
        return

    if "aql" not in payload:
        yield {"type": "error", "message": f"LLM output missing 'aql' key. Raw: {raw[:500]}"}
        return
    aql = normalize_aql(payload["aql"])
    if aql is not None:
        # The streamed text is already on screen; the `done` frame below carries
        # the authoritative AQL, so a repair here still reaches the operator.
        aql = await repair_invalid_query(messages, aql)

    confidence = payload.get("confidence", "medium")
    if not isinstance(confidence, str) or confidence not in _VALID_CONFIDENCE:
        confidence = "medium"
    confidence_reason = payload.get("confidence_reason")
    if confidence_reason is not None and not isinstance(confidence_reason, str):
        confidence_reason = None

    yield {
        "type": "done",
        "aql": aql,
        "explanation": payload.get("explanation", ""),
        "confidence": confidence,
        "confidence_reason": confidence_reason,
        "time_intent": parse_time_intent(payload),
        "provider": provider_id,
        "rag_used": rag_used,
        "raw_chars": len(raw),
        "output_chars": len(raw),
        "thinking_chars": thinking_chars,
        "usage": _usage_dict(usage_obj),
    }


def _usage_dict(u: Any) -> dict | None:
    """Normalize an OpenAI usage object to a plain dict, or None if absent."""
    if u is None:
        return None
    try:
        return {
            "prompt_tokens": getattr(u, "prompt_tokens", None),
            "completion_tokens": getattr(u, "completion_tokens", None),
            "total_tokens": getattr(u, "total_tokens", None),
        }
    except Exception:  # noqa: BLE001
        return None


def _normalize_punct(s: str) -> str:
    """Full-width punctuation LLMs slip into JSON structure."""
    return (
        s
        .replace("，", ",")
        .replace("：", ":")
        .replace("；", ";")
        .replace("“", '"').replace("”", '"')
        .replace("‘", "'").replace("’", "'")
    )


def _balance(text: str) -> str:
    """Close whatever the model left open — an unterminated string, then any
    still-open `[` / `{` in reverse order. Only ever appends.

    The single most common defect in the eval corpus: the model omits the brace
    that closes `dsl`, so the output ends one `}` short and json.loads reports
    "Expecting ',' delimiter" at exactly the last character. 51 of 72 eval
    failures were this; balancing recovers 46 of them.
    """
    stack: list[str] = []
    in_str = False
    esc = False
    for ch in text:
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch in "{[":
            stack.append(ch)
        elif ch in "}]":
            if stack and stack[-1] == ("{" if ch == "}" else "["):
                stack.pop()
    out = text
    if in_str:
        out += '"'
    for ch in reversed(stack):
        out += "}" if ch == "{" else "]"
    return out


_JSON_STRING = re.compile(r'"(?:[^"\\]|\\.)*(?:"|\Z)', re.S)
_BAD_ESCAPE = re.compile(r'(?<!\\)(?:\\\\)*\\(?!["\\/bfnrt]|u[0-9a-fA-F]{4})')


def _escape_backslashes(text: str) -> str:
    """Double the backslashes in every string that has an escape JSON does not know.

    A Windows path copied as is (``\\\\fs01\\finance\\payroll.xlsx``) makes the whole answer
    invalid. Such a string was not escaped at all, so ``\\f`` in it is a path too, not
    a form feed. Quotes, newlines and \\uXXXX stay escapes; other strings are left alone.
    """
    def fix(m: re.Match[str]) -> str:
        if not _BAD_ESCAPE.search(m.group(0)):
            return m.group(0)
        return re.sub(r'\\\\|\\(?!["n]|u[0-9a-fA-F]{4})', lambda b: b.group(0) * 2, m.group(0))
    return _JSON_STRING.sub(fix, text)


def parse_json(text: str) -> dict:
    raw = text
    text = text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()

    # 1) strict
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # 2) slice to first {...}
    start = text.find("{")
    end = text.rfind("}")
    candidate = text[start : end + 1] if start >= 0 and end > start else text
    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        pass

    # 2b) a complete object followed by more text ("Extra data"): the first complete
    #     object is the answer.
    if start >= 0:
        try:
            obj, _end = json.JSONDecoder().raw_decode(text[start:])
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            pass

    # 3) normalize common full-width punctuation that LLMs slip in
    normalized = _normalize_punct(candidate)
    try:
        return json.loads(normalized)
    except json.JSONDecodeError:
        pass

    # 4) close what the model left open. Balance `text`, not `candidate` — the
    #    slice in step 2 cuts at the LAST `}`, which throws away the tail when
    #    the missing brace is the outermost one.
    for repaired in (_balance(text), _balance(_normalize_punct(text))):
        try:
            return json.loads(repaired)
        except json.JSONDecodeError as e:
            last = e

    # 4b) unescaped backslashes, possibly on top of any defect above
    escaped = _escape_backslashes(text)
    if escaped != text:
        try:
            obj = parse_json(escaped)
            if isinstance(obj, dict):
                return obj
        except ValueError:
            pass

    # 5) a Python dict repr ({'k': 'v', 'flag': False}) — ark-code-latest did
    #    this on a long investigation verdict (2026-09-19). Literals only, so
    #    literal_eval is safe; anything that isn't a dict is still an error.
    try:
        import ast
        obj = ast.literal_eval(candidate)
        if isinstance(obj, dict):
            return obj
    except (ValueError, SyntaxError, MemoryError, RecursionError):
        pass
    raise ValueError(
        f"Cannot parse LLM output as JSON ({last}). "
        f"Raw output (first 1500 chars):\n{raw[:1500]}"
    )


_CONTRACT_KEYS = ("explanation", "confidence", "confidence_reason")
def lift_contract_keys(payload: dict, container: str) -> dict:
    """Kept for the rule copilot (`rule` container is a dict). For `aql` the
    container is a string, so there is nothing to lift; a dict here means the
    model wrapped the statement — unwrap `{"aql": {"aql": "..."}}` shapes."""
    inner = payload.get(container)
    if not isinstance(inner, dict):
        return payload
    for key in _CONTRACT_KEYS:
        if isinstance(inner.get(key), str):
            payload.setdefault(key, inner.pop(key))
    if isinstance(inner.get("time_intent"), dict) and "explicit" in inner["time_intent"]:
        payload.setdefault("time_intent", inner.pop("time_intent"))
    if container == "aql":
        nested = inner.get("aql") or inner.get("query") or inner.get("statement")
        payload[container] = nested if isinstance(nested, str) else None
    elif not inner:
        payload[container] = None
    return payload


def normalize_aql(value: Any) -> str | None:
    """Strip fences / trailing semicolons the model adds; None stays None."""
    if value is None or not isinstance(value, str):
        return None
    text = value.strip()
    if text.startswith("```"):
        text = "\n".join(ln for ln in text.splitlines() if not ln.startswith("```")).strip()
    text = " ".join(text.split()).rstrip(";").strip()
    return text or None


# ── One corrective round-trip ───────────────────────────────────────────────


def _correction_timeout() -> float:
    """Wall-clock budget for a corrective round-trip, in seconds.

    A provider's own timeout (llm_providers.yml `timeout_s`, default 180s)
    applies per call, so a correction inheriting it would double the worst-case
    wait on /api/generate. A correction re-asks a question the model has already
    answered once — it should come back fast or not at all.
    """
    try:
        v = float(os.environ.get("RST_LLM_CORRECTION_TIMEOUT_S", "").strip())
    except ValueError:
        return 45.0
    return v if v > 0 else 45.0


async def _correct(
    messages: list[dict[str, Any]], instruction: str, prior_output: str
) -> dict | None:
    """Re-ask the model once, showing it what it produced and what was wrong.

    Returns the parsed payload, or None if anything at all goes wrong — every
    caller keeps whatever it already had, so a correction can never turn a
    working response into a failed one.
    """
    try:
        resp, _ = await get_router().chat_completion(
            messages=[
                *messages,
                # Without its own output in the context the model corrects blind
                # and tends to reproduce the same mistake.
                {"role": "assistant", "content": prior_output[:8000]},
                {"role": "user", "content": instruction},
            ],
            temperature=0,
            reasoning="low",  # 纠错重问：输出格式已定，只要它照着改
            timeout=_correction_timeout(),
        )
        raw = resp.choices[0].message.content or "" if resp.choices else ""
        return lift_contract_keys(parse_json(raw), "aql")
    except Exception as e:  # noqa: BLE001
        logger.warning("llm correction round-trip failed", extra={"error": str(e)[:200]})
        return None


_REPARSE_PROMPT = """上一次输出不是合法 JSON，无法解析。

报错：{error}

请重新输出**完整**的 JSON，沿用同样的输出契约：只有一个顶层对象，顶层键为
aql / explanation / confidence / confidence_reason。不要用 ``` 包裹，不要输出 JSON 以外的
任何文字，并确认每一个 {{、[、" 都已闭合。"""


async def parse_or_retry(raw: str, messages: list[dict[str, Any]]) -> dict:
    """Parse the model's output, re-asking once if it is beyond repair.

    `parse_json` recovers the common truncations; what reaches the retry is
    output no amount of appending fixes. The original parse error is raised when
    the retry doesn't help, so the operator still sees the first failure rather
    than a second, less representative one.
    """
    try:
        return lift_contract_keys(parse_json(raw), "aql")
    except ValueError as first:
        payload = await _correct(messages, _REPARSE_PROMPT.format(error=str(first)[:400]), raw)
        if payload is None:
            raise first
        logger.info("llm output reparsed after retry")
        return payload


# ── AQL pre-flight ──────────────────────────────────────────────────────────
#
# Generation and execution are separate requests by design — the analyst reviews
# the AQL before it runs — so nothing downstream can feed a QRadar parse error
# back to the model. Ariel validates the statement when the search is *created*
# (HTTP 422 with the parser message) before executing anything, so a create +
# immediate cancel is a near-free syntax check. Our own validator runs first;
# it catches the cheap mistakes without a round-trip.

_REPAIR_PROMPT = """上一次生成的 AQL 无法通过 QRadar 校验。

报错：{error}

请修正后重新输出**完整**的 JSON（沿用同样的输出契约）。AQL 的硬规则：
1. 子句顺序：SELECT … FROM events|flows [WHERE] [GROUP BY] [HAVING] [ORDER BY] [LIMIT] 然后**最后**才是 LAST n MINUTES|HOURS|DAYS 或 START … STOP …
2. 只能 FROM events 或 flows；没有 JOIN
3. 字符串单引号；含空格的自定义属性名用双引号
4. GROUP BY 后 SELECT 里的非聚合列必须出现在 GROUP BY 里
5. 函数名照清单写（QIDNAME、LOGSOURCENAME、CATEGORYNAME、DATEFORMAT…），不要发明函数
真的表达不了就换成近似查询，并在 explanation 注明是近似。"""


async def _aql_parse_error(aql: str) -> str | None:
    """QRadar's verdict on whether the statement parses. None = fine or unknown.
    Any failure to reach QRadar also returns None: a probe outage must never
    block generation."""
    try:
        aql_mod.validate(aql)
    except Exception as e:  # noqa: BLE001 — ApiError carries the message
        return str(e)
    try:
        from . import qradar_client
        if not qradar_client.configured():
            return None
        client = qradar_client.get_client()
        # LIMIT 1 over one minute: cheapest statement that still parses the same.
        probe = aql_mod.apply_limit(aql_mod.split_time_clause(aql)[0], 1) + " LAST 1 MINUTES"
        created = await client.post("/api/ariel/searches", params={"query_expression": probe},
                                    timeout=8)
        sid = created.get("search_id") if isinstance(created, dict) else None
        if sid:
            await client.cancel_search(sid)
    except Exception as e:  # noqa: BLE001
        status = getattr(e, "status", None)
        if isinstance(status, int) and 400 <= status < 500:
            return getattr(e, "description", None) or str(e)
        return None
    return None


async def repair_invalid_query(messages: list[dict[str, Any]], aql: str) -> str:
    """One corrective LLM round-trip when QRadar says the AQL won't parse.
    Returns the repaired statement, or the original when there is nothing to
    fix, the retry fails, or the retry comes back just as broken."""
    error = await _aql_parse_error(aql)
    if error is None:
        return aql
    payload = await _correct(
        messages, _REPAIR_PROMPT.format(error=error[:400]),
        json.dumps({"aql": aql}, ensure_ascii=False),
    )
    if payload is None:
        return aql
    candidate = normalize_aql(payload.get("aql"))
    if not candidate:
        return aql
    if await _aql_parse_error(candidate) is not None:
        return aql
    logger.info("aql repaired after QRadar validation error", extra={"qradar_error": error[:200]})
    return candidate
