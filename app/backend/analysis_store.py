# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Analysis archive — persist investigation & triage results for later review.

SQLite docstore (kind=``analysis``), best-effort: a store hiccup degrades to
"not recorded", never a failed analysis response. Owner isolation and TTL
mirror conversation.py.
"""

import logging
import os
import time
import uuid
from typing import Any

from . import docstore, output_lang, qradar_client, user_db

logger = logging.getLogger("rst.analysis")

SEVERITY_ORDER = ["info", "low", "medium", "high", "critical"]


KIND = "analysis"


def _ttl_seconds() -> float:
    try:
        days = float(os.environ.get("RST_ANALYSIS_TTL_DAYS", "").strip())
        if days > 0:
            return days * 86400
    except (TypeError, ValueError):
        pass
    return 30 * 86400


# 归属判定在 `user_db` 里 —— 这两个存储各写过一份一模一样的，而那一份要知道
# 「这个部署配没配用户表」才能决定空 owner 放不放行。
_owner_matches = user_db.owner_matches


def _clip(s: Any, n: int) -> str:
    return (str(s) if s is not None else "")[:n]


def _max_severity(sevs: list[Any]) -> str:
    best = "info"
    for s in sevs:
        if s in SEVERITY_ORDER and SEVERITY_ORDER.index(s) > SEVERITY_ORDER.index(best):
            best = s
    return best


def _derive(kind: str, doc: dict) -> dict:
    if not isinstance(doc, dict):
        doc = {}
    if kind == "triage":
        clusters = doc.get("clusters") if isinstance(doc.get("clusters"), list) else []
        total = doc.get("total_clusters")
        n = total if isinstance(total, int) else len(clusters)
        top = clusters[0] if clusters else {}
        return {
            "title": output_lang.t(f"{n} 个 cluster 分诊", f"Triage of {n} clusters"),
            "summary": _clip(top.get("recommendation"), 400),
            "severity": _max_severity([c.get("severity") for c in clusters if isinstance(c, dict)]),
            "subject": {"type": "triage", "value": f"{n} clusters"},
        }
    if kind == "result_explain":
        # A query-result interpretation. `log_type` is the model's one-line
        # verdict on the result set ("认证失败统计", "无攻击相关有效信号"), which
        # is the most useful thing to show in an archive list.
        sev = doc.get("severity")
        return {
            "title": _clip(doc.get("log_type"), 40) or output_lang.t("查询结果解读", "Result interpretation"),
            "summary": _clip(doc.get("summary"), 400),
            "severity": sev if sev in SEVERITY_ORDER else "info",
            "subject": {"type": "query", "value": _clip(doc.get("question"), 120)},
        }
    # investigation
    assets = doc.get("affected_assets") if isinstance(doc.get("affected_assets"), list) else []
    first = assets[0] if assets and isinstance(assets[0], dict) else {}
    sev = doc.get("severity")
    return {
        "title": _clip(doc.get("alert_type") or doc.get("summary"), 40) or "unknown",
        "summary": _clip(doc.get("summary"), 400),
        "severity": sev if sev in SEVERITY_ORDER else "info",
        "subject": {"type": _clip(first.get("type"), 20) or "unknown",
                    "value": _clip(first.get("id"), 120)},
    }


# 建索引时把 payload 定成「存下来但不索引」。
#
# 之前这个索引是靠动态映射长出来的：ES 从前几条记录里推出
# payload.timeline.time 是 date，之后模型只要写一个时间区间
# （"...23:49:17Z ~ 23:50:05Z"），整条记录就被 document_parsing_exception 拒掉，
# 日志里一行 WARNING，界面上调查结果照常显示 —— 归档里却什么都没有。
#
# payload 是给人看的原始结论，没有任何地方按它的内部字段检索（列表和详情读的是
# 外层那几个 derived 字段），所以 enabled: false 是它本来就该有的形状：怎么写都
# 不会再有映射冲突。告警存储对 raw 用的是同一招。


async def record(kind: str, doc: dict, owner: str | None = None) -> str | None:
    from .field_masking import current_mode

    rec_id = uuid.uuid4().hex
    derived = _derive(kind, doc)
    record_doc = {
        "id": rec_id,
        "kind": kind,
        "created_at": time.time(),
        "owner": owner,
        # Which Console the analysed offenses / query came from; list and
        # purge filter on it (see offenses/store.py).
        "console_key": qradar_client.console_key(),
        "masking_mode": current_mode(),
        "degraded": bool(doc.get("degraded")) if isinstance(doc, dict) else False,
        "payload": doc,
        **derived,
    }
    try:
        await docstore.put(KIND, rec_id, record_doc, owner=owner, ts=record_doc["created_at"])
    except Exception as e:  # noqa: BLE001
        logger.warning(f"analysis record failed ({kind}): {e}")
        return None
    return rec_id


_SUMMARY_FIELDS = ("id", "kind", "created_at", "title", "summary", "severity", "subject")


def _summary(src: dict) -> dict:
    return {k: src.get(k) for k in _SUMMARY_FIELDS}


def _expired(created_at: Any) -> bool:
    try:
        return (time.time() - float(created_at)) > _ttl_seconds()
    except (TypeError, ValueError):
        return False


def _before(created_at: Any, cursor: float) -> bool:
    """Same `ts < before` cut the docstore applies (records are stored with ts=created_at)."""
    try:
        return float(created_at) < cursor
    except (TypeError, ValueError):
        return False


async def list_records(
    kind: str | None,
    limit: int,
    before: float | None,
    owner: str | None,
    q: str | None = None,
    since: float | None = None,
) -> dict:
    # TTL 是硬下界：过期的记录一律不返回，`since` 只能在它之上再收窄，不能放宽。
    floor = time.time() - _ttl_seconds()
    if since is not None:
        floor = max(floor, since)
    kw: dict[str, Any] = {"since": floor, "until": before, "eq": {"console_key": qradar_client.console_key()}}
    if owner is not None:
        kw["owner"] = owner
    if kind:
        kw["eq"]["kind"] = kind
    try:
        if q and q.strip():
            # 关键词只打 title + summary —— 归档列表上能看见的就是这两样。
            # ponytail: Python 端 substring 过滤，先拉 2000 条；全文检索等量上来再说。
            # `total` is the whole match count, NOT just what lies past the
            # `before` cursor — otherwise it shrinks on every 加载更多 and the
            # button disappears while matches remain. So fetch without `until`
            # and apply the cursor afterwards.
            needles = [w.lower() for w in q.split() if w.strip()]
            rows = await docstore.query(KIND, limit=2000, **{k: v for k, v in kw.items() if k != "until"})
            rows = [r for r in rows if all(
                n in f"{r.get('title') or ''} {r.get('summary') or ''}".lower() for n in needles)]
            total = len(rows)
            if before is not None:
                rows = [r for r in rows if _before(r.get("created_at"), before)]
            rows = rows[:limit]
        else:
            rows = await docstore.query(KIND, limit=limit, **kw)
            total = await docstore.count(KIND, **{k: v for k, v in kw.items() if k != "until"})
    except Exception as e:  # noqa: BLE001
        logger.warning(f"analysis list failed: {e}")
        return {"total": 0, "records": []}
    return {"total": total, "records": [_summary(r) for r in rows]}


async def get_record(rec_id: str, owner: str | None = None) -> dict | None:
    try:
        src = await docstore.get(KIND, rec_id)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"analysis get failed ({rec_id}): {e}")
        return None
    if not src:
        return None
    if not _owner_matches(src.get("owner"), owner):
        return None
    if _expired(src.get("created_at")):
        return None
    return src
