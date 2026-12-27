# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Refuse oversized request bodies before anything reads them.

FastAPI reads the whole body into memory and parses it before a handler, a
schema limit or the rate limiter gets a say, and nothing in front of the gateway
caps it either: one large POST to /api/auth/login (open before login) was
enough to run the container out of memory.

Plain ASGI rather than BaseHTTPMiddleware so the check happens while the body is
still streaming in: a declared Content-Length over the limit is refused at once,
and a chunked body is cut off as soon as it passes the limit.
"""
from __future__ import annotations

import json
import os

from .api_errors import error_payload

# Largest legitimate bodies: a triage batch of 1000 offenses (a few MB), and an
# offline content pack, which is why that one path gets its own limit.
DEFAULT_MAX_BYTES = 4 * 1024 * 1024
LARGE_PATHS = {"/api/admin/content/import": 32 * 1024 * 1024}


def _limit_for(path: str) -> int:
    if path in LARGE_PATHS:
        return LARGE_PATHS[path]
    try:
        return int(os.environ.get("RST_MAX_BODY_BYTES", "")) or DEFAULT_MAX_BYTES
    except ValueError:
        return DEFAULT_MAX_BYTES


class _TooLarge(Exception):
    pass


class BodyLimitMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = _limit_for(scope.get("path", ""))
        declared = dict(scope.get("headers") or []).get(b"content-length")
        if declared is not None:
            try:
                if int(declared) > limit:
                    await _refuse(send, limit)
                    return
            except ValueError:
                pass

        seen = 0
        started = False

        async def limited_receive():
            nonlocal seen
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > limit:
                    raise _TooLarge
            return message

        async def tracking_send(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracking_send)
        except _TooLarge:
            if not started:
                await _refuse(send, limit)


async def _refuse(send, limit: int) -> None:
    body = json.dumps(error_payload("payload_too_large", mb=max(1, limit // (1024 * 1024))),
                      ensure_ascii=False).encode("utf-8")
    await send({"type": "http.response.start", "status": 413,
                "headers": [(b"content-type", b"application/json"),
                            (b"content-length", str(len(body)).encode())]})
    await send({"type": "http.response.body", "body": body})
