# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Conversation state for multi-turn AQL generation.

One document per conversation in the SQLite docstore (kind=``conversation``):
``{id, owner, turns[], created_at, last_at}``. Survives gateway restarts; reads
filter out documents older than the TTL, a purge runs on every list.

轮次的生命周期：
    open_turn   问题发出去的那一刻就落一条 status=pending 的轮次；会话不存在时，
                会话和这第一轮**同一次写入**——结构上不再有「有壳没轮次」的空会话。
    settle_turn 流结束改 done（补 aql / explanation），出错改 failed（存 error），
                客户端断开改 aborted。失败也是历史：用户问过、答失败了，这一问
                要留着，能重试。
    reap_stale  网关中途挂掉会留下永远 pending 的轮次；启动时 + 定期把超过
                PENDING_STALE_S 的 pending 改成 failed(timeout)，顺手删掉老版本
                留下的 0 轮次空壳。
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
import uuid
from typing import Any

from . import docstore, user_db

logger = logging.getLogger("rst.conversation")

KIND = "conversation"
TURN_RETAIN = 4

TURN_PENDING = "pending"
TURN_DONE = "done"
TURN_FAILED = "failed"
TURN_ABORTED = "aborted"
TURN_STATUSES = (TURN_PENDING, TURN_DONE, TURN_FAILED, TURN_ABORTED)
# pending 超过这么久没人来 settle，就当网关当时挂了。生成本身有 45s 首字上限 +
# 180s 供应商超时，10 分钟够宽。
PENDING_STALE_S = 600

_lock = asyncio.Lock()


def new_id() -> str:
    return uuid.uuid4().hex


_owner_matches = user_db.owner_matches


def _ttl_seconds() -> float:
    try:
        days = float(os.environ.get("RST_CONVERSATION_TTL_DAYS", "").strip())
        if days > 0:
            return days * 86400
    except (TypeError, ValueError):
        pass
    return 7 * 86400


def _expired(entry: dict[str, Any]) -> bool:
    return time.time() - float(entry.get("last_at") or 0) > _ttl_seconds()


async def _save(entry: dict[str, Any]) -> None:
    await docstore.put(KIND, entry["id"], entry, owner=entry.get("owner"), ts=entry["last_at"])


# ─────────────────────────────── public async API ───────────────────────────────


async def get(conv_id: str, owner: str | None = None) -> dict[str, Any] | None:
    entry = await docstore.get(KIND, conv_id)
    if entry is None or _expired(entry):
        return None
    if not _owner_matches(entry.get("owner"), owner):
        return None
    return entry


async def get_or_create(conv_id: str | None, owner: str | None = None) -> tuple[str, dict[str, Any]]:
    if conv_id:
        existing = await get(conv_id, owner)
        if existing:
            return conv_id, existing
    now = time.time()
    entry = {"id": new_id(), "owner": owner, "turns": [], "last_at": now, "created_at": now}
    await _save(entry)
    return entry["id"], entry


async def append_turn(conv_id: str, turn: dict[str, Any], owner: str | None = None) -> None:
    """一步落一条已完成的轮次（非流式路径 / 测试）。等价于 open + settle(done)。"""
    record = {"turn_id": new_id(), "timestamp": time.time(), "status": TURN_DONE,
              "settled_at": time.time(), **turn}
    async with _lock:
        entry = await get(conv_id, owner)
        if not entry:
            return
        entry["turns"] = (entry["turns"] + [record])[-TURN_RETAIN:]
        entry["last_at"] = time.time()
        await _save(entry)


async def open_turn(conv_id: str | None, turn: dict[str, Any], owner: str | None = None) -> tuple[str, str]:
    """问题发出去：落一条 pending 轮次。会话不存在（或不是自己的）就连会话一起建。
    返回 (conv_id, turn_id)。"""
    record = {"turn_id": new_id(), "timestamp": time.time(), "status": TURN_PENDING, **turn}
    async with _lock:
        entry = await get(conv_id, owner) if conv_id else None
        if entry is None:
            now = time.time()
            entry = {"id": new_id(), "owner": owner, "turns": [], "last_at": now, "created_at": now}
        entry["turns"] = (entry["turns"] + [record])[-TURN_RETAIN:]
        entry["last_at"] = time.time()
        await _save(entry)
        return entry["id"], record["turn_id"]


async def settle_turn(conv_id: str, turn_id: str, status: str, fields: dict[str, Any] | None = None,
                      owner: str | None = None) -> None:
    """把一条 pending 轮次收尾：done / failed / aborted，附带 aql / error 等字段。
    找不到轮次（会话过期、被删）就算了——收尾失败不该让请求失败。"""
    if status not in TURN_STATUSES:
        raise ValueError(f"bad turn status {status!r}")
    patch = {**(fields or {}), "status": status, "settled_at": time.time()}
    async with _lock:
        entry = await get(conv_id, owner)
        if not entry:
            return
        for t in entry["turns"]:
            if t.get("turn_id") == turn_id:
                t.update(patch)
                entry["last_at"] = time.time()
                await _save(entry)
                return


def turns_for_prompt(turns: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """给模型看的历史：只要成功且有 AQL 的轮次。失败 / 中断的问题没有可延续的
    查询，喂进去只会让模型把上一轮的错误当上下文。"""
    return [t for t in turns if t.get("status", TURN_DONE) == TURN_DONE and t.get("aql")]


def _stale_patch() -> dict[str, Any]:
    return {
        "status": TURN_FAILED,
        "settled_at": time.time(),
        "error": {"code": "turn_reaped", "message": "网关未能完成这一轮（可能在生成时重启了）"},
    }


async def reap_stale() -> dict[str, int]:
    """pending 超时 → failed(timeout)；0 轮次的空壳 → 删；过期会话 → 删。"""
    timed_out = empties = 0
    cutoff = time.time() - PENDING_STALE_S
    await docstore.delete_where(KIND, until=time.time() - _ttl_seconds())
    async with _lock:
        for entry in await docstore.query(KIND, limit=10_000):
            if not entry.get("turns"):
                await docstore.delete(KIND, entry["id"])
                empties += 1
                continue
            changed = False
            for t in entry["turns"]:
                if t.get("status") == TURN_PENDING and float(t.get("timestamp") or 0) < cutoff:
                    t.update(_stale_patch())
                    timed_out += 1
                    changed = True
            if changed:
                await _save(entry)
    return {"timed_out": timed_out, "empties": empties}


async def delete(conv_id: str, owner: str | None = None) -> bool:
    if owner is not None and await get(conv_id, owner) is None:
        return False
    return await docstore.delete(KIND, conv_id)


def _summary(e: dict[str, Any]) -> dict[str, Any]:
    turns = e.get("turns") or []
    return {
        "id": e["id"],
        "created_at": e["created_at"],
        "last_at": e["last_at"],
        "turn_count": len(turns),
        "first_question": (turns[0].get("question") if turns else None),
        "last_status": (turns[-1].get("status", TURN_DONE) if turns else None),
    }


async def list_all(limit: int = 30, offset: int = 0, owner: str | None = None) -> dict[str, Any]:
    cutoff = time.time() - _ttl_seconds()
    await docstore.delete_where(KIND, until=cutoff)
    # 无用户表的部署 owner 全是 None：不能按 owner=None 过滤（那是「不过滤」），
    # 交给 owner_matches 在内存里判。
    kw = {"owner": owner} if owner else {}
    rows = await docstore.query(KIND, since=cutoff, limit=limit, offset=offset, **kw)
    total = await docstore.count(KIND, since=cutoff, **kw)
    rows = [e for e in rows if _owner_matches(e.get("owner"), owner)]
    return {"total": total, "conversations": [_summary(e) for e in rows]}
