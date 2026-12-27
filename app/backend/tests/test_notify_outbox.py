# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Outbox: delivery errors are shown in the viewer's language."""
import asyncio
import contextvars

from backend import output_lang
from backend.notify import outbox
from backend.notify.errors import ChannelError


def test_delivery_error_is_stored_in_both_languages_and_listed_in_the_viewers(monkeypatch):
    """投递错误写入时按 RST_OUTPUT_LANG 定死，英文界面看到中文。现在两份都存，列表按查看者语言挑。"""
    calls = []

    async def fake_send(*_a, **_k):
        raise ChannelError(output_lang.t("钉钉请求失败", "DingTalk request failed"))

    async def fake_finish(doc_id, src, **kw):
        calls.append(kw)

    monkeypatch.setattr(outbox.channels, "send", fake_send)
    monkeypatch.setattr(outbox, "_finish", fake_finish)
    monkeypatch.setattr(outbox.secret_box, "decrypt", lambda _v: "")
    asyncio.run(outbox._deliver({"_id": "d1", "_source": {"channel": "dingtalk", "body": {}}}))
    assert calls[0]["error"] == "钉钉请求失败" and calls[0]["error_en"] == "DingTalk request failed"

    rows = [{"id": "a", "last_error": "钉钉请求失败", "last_error_en": "DingTalk request failed"},
            {"id": "b", "last_error": "老记录"}]

    async def fake_query(*_a, **_k):
        return rows

    monkeypatch.setattr(outbox.docstore, "query", fake_query)

    def listed(lang):
        def run():
            output_lang.set_for_request(lang)
            out = asyncio.run(outbox.list_deliveries())
            assert all("last_error_en" not in d for d in out)
            return [d["last_error"] for d in out]
        return contextvars.Context().run(run)

    assert listed("en") == ["DingTalk request failed", "老记录"]
    assert listed("zh") == ["钉钉请求失败", "老记录"]
