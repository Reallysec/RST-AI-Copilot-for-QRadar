# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""一键安装后 LLM / QRadar 都还没配：接口要回 503 + xxx_not_configured，
而不是 500，也不能被路由的 `except Exception` 包成 xxx_failed。"""
import asyncio
import json

import pytest

from backend.api_errors import ApiError
from backend.llm_router import LLMRouter
from backend.main import _api_error_handler


def test_router_without_providers_raises_llm_not_configured():
    with pytest.raises(ApiError) as ei:
        asyncio.run(LLMRouter([]).chat_completion(messages=[]))
    assert ei.value.status_code == 503
    assert ei.value.code == "llm_not_configured"


def _render(exc: ApiError) -> tuple[int, dict]:
    resp = asyncio.run(_api_error_handler(None, exc))
    return resp.status_code, json.loads(resp.body)


def test_handler_unwraps_not_configured_from_wrapped_500():
    try:
        try:
            raise ApiError("llm_not_configured", 503)
        except Exception as e:
            raise ApiError("triage_failed", 500, reason=e)
    except ApiError as wrapped:
        status, body = _render(wrapped)
    assert status == 503
    assert body["code"] == "llm_not_configured"


def test_handler_leaves_other_500s_alone():
    try:
        try:
            raise RuntimeError("boom")
        except Exception as e:
            raise ApiError("triage_failed", 500, reason=e)
    except ApiError as wrapped:
        status, body = _render(wrapped)
    assert status == 500
    assert body["code"] == "triage_failed"
