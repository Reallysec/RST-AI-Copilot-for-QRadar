# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Inline <think> reasoning (MiniMax M2.x, DeepSeek-R1 on vLLM/Ollama) must not
reach free-text output or streamed lines."""
from types import SimpleNamespace

from openai.types.chat.chat_completion_chunk import ChatCompletionChunk

from backend.llm_router import _strip_think, _ThinkSplitter


def _resp(text):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))])


def _chunk(text):
    return ChatCompletionChunk.model_validate({
        "id": "x", "object": "chat.completion.chunk", "created": 0, "model": "m",
        "choices": [{"index": 0, "delta": {"content": text}}],
    })


def test_strip_think_removes_closed_and_unclosed_blocks():
    assert _strip_think(_resp("<think>\nplan</think>\n\nSummary.")).choices[0].message.content == "Summary."
    assert _strip_think(_resp("<think>cut off mid-thought")).choices[0].message.content == ""
    assert _strip_think(_resp("a < b, no tags")).choices[0].message.content == "a < b, no tags"


def test_splitter_moves_think_to_reasoning_across_chunk_boundaries():
    sp = _ThinkSplitter()
    content, thinking = [], []
    for t in ["<thi", "nk>\nlet me", "</th", "ink>\n\n第一条 a<b\n", "第二条"]:
        d = sp.apply(_chunk(t)).choices[0].delta
        content.append(d.content or "")
        thinking.append(getattr(d, "reasoning_content", None) or "")
    assert "".join(content) == "\n\n第一条 a<b\n第二条"
    assert "".join(thinking) == "\nlet me"
