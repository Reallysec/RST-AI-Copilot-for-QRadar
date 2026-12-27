# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Release notes and update history for the update page (update-notes standard).

Three sources, all read-only here:

* ``docs/RELEASE-NOTES.md``, baked into the image: every version up to this one,
  so the update history and the post-update notice work offline.
* ``release_notes`` in a signed manifest: versions newer than this image, for the
  notes shown before an update.
* ``history.jsonl``, written by the host scripts (``deploy.sh``,
  ``rst-update.sh``) into a directory mounted read-only here. One JSON object
  per line; an update writes a ``start`` line and later an ``end`` line with the
  same id.

This module has no package imports, so ``scripts/release_notes.py`` and
``scripts/sign_release.sh`` load it by path to parse the notes the same way.
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

ZH_MARK = "<!-- zh -->"
BEFORE_EN = "Before you upgrade"
BEFORE_ZH = "升级前请注意"
NOTE_KEYS = ("version", "published_at", "notes_zh", "notes_en")
RELEASES_URL = "https://github.com/Reallysec/RST-AI-Copilot-for-QRadar/releases"

_VERSION = re.compile(r"^[0-9]+(\.[0-9]+){0,3}([-+][0-9A-Za-z.]{1,32})?$")
_HEADING = re.compile(r"^## ([0-9][^\s]*)(?:\s+[—-]+\s+(\d{4}-\d{2}-\d{2}))?.*$", re.M)
_NOTE_MAX = 20_000          # characters per language per version
_NOTES_MAX = 60             # versions taken from a manifest
_HISTORY_MAX = 1_000_000    # bytes read from history.jsonl
_FIELD_MAX = 300
RESULTS = ("success", "failed", "rolled_back", "in_progress", "incomplete")
METHODS = ("online", "offline", "installer", "cli")
_STALE = timedelta(hours=2)  # a start with no end after this is "incomplete"


def valid_version(v: Any) -> bool:
    return isinstance(v, str) and bool(_VERSION.match(v))


def ver_key(v: str) -> tuple[int, ...]:
    out: list[int] = []
    for part in str(v or "").split("+")[0].split("-")[0].split("."):
        out.append(int(part) if part.isdigit() else 0)
    return tuple(out)


# ── parsing docs/RELEASE-NOTES.md ────────────────────────────────────────────

def parse(text: str) -> list[dict[str, str]]:
    """Every ``## <version> — <date>`` section, newest first as written. A
    section holds English, then Chinese after a ``<!-- zh -->`` line."""
    heads = list(_HEADING.finditer(text))
    out: list[dict[str, str]] = []
    for i, m in enumerate(heads):
        version = m.group(1)
        if not valid_version(version):
            continue
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        body = text[m.end():end]
        body = re.split(r"^---\s*$", body, maxsplit=1, flags=re.M)[0]
        en, _, zh = (p.strip() for p in body.partition(ZH_MARK))
        out.append({
            "version": version,
            "published_at": f"{m.group(2)}T00:00:00Z" if m.group(2) else "",
            "notes_zh": zh,
            "notes_en": en,
        })
    return out


def split_before(notes: str, heading: str) -> tuple[str, str]:
    """(the ``### <heading>`` subsection, the notes without it)."""
    m = re.search(rf"^###\s+{re.escape(heading)}\s*$", notes, re.M)
    if not m:
        return "", notes
    rest = notes[m.end():]
    stop = re.search(r"^#{2,3}\s", rest, re.M)
    sub = rest[: stop.start()] if stop else rest
    remaining = notes[: m.start()] + (rest[stop.start():] if stop else "")
    return sub.strip(), remaining.strip()


# ── the notes this gateway knows ─────────────────────────────────────────────

def _notes_file() -> Path:
    raw = os.environ.get("RST_RELEASE_NOTES_FILE", "").strip()
    if raw:
        return Path(raw)
    here = Path(__file__).resolve().parent
    for p in (here.parent / "docs" / "RELEASE-NOTES.md", here.parent.parent / "docs" / "RELEASE-NOTES.md"):
        if p.is_file():
            return p
    return here.parent / "docs" / "RELEASE-NOTES.md"


_bundled: Optional[list[dict[str, str]]] = None


def bundled() -> list[dict[str, str]]:
    global _bundled
    if _bundled is None:
        try:
            _bundled = parse(_notes_file().read_text(encoding="utf-8"))
        except OSError:
            _bundled = []
    return _bundled


def from_manifest(raw: Any) -> list[dict[str, str]]:
    """The manifest's ``release_notes``, keeping only well-formed entries."""
    if not isinstance(raw, list):
        return []
    out = []
    for e in raw[:_NOTES_MAX]:
        if not isinstance(e, dict) or not valid_version(e.get("version")):
            continue
        item = {k: e.get(k) if isinstance(e.get(k), str) else "" for k in NOTE_KEYS}
        item["notes_zh"] = item["notes_zh"][:_NOTE_MAX]
        item["notes_en"] = item["notes_en"][:_NOTE_MAX]
        item["published_at"] = item["published_at"][:40]
        out.append(item)
    return out


def _index(*sources: Iterable[dict[str, str]]) -> dict[str, dict[str, str]]:
    idx: dict[str, dict[str, str]] = {}
    for src in sources:
        for e in src:
            idx.setdefault(e["version"], e)
    return idx


def _present(e: dict[str, str]) -> dict[str, str]:
    before_zh, zh = split_before(e.get("notes_zh", ""), BEFORE_ZH)
    before_en, en = split_before(e.get("notes_en", ""), BEFORE_EN)
    return {"version": e["version"], "published_at": e.get("published_at", ""),
            "notes_zh": zh, "notes_en": en, "before_zh": before_zh, "before_en": before_en}


def between(lo: str, hi: str, extra: Iterable[dict[str, str]] = ()) -> list[dict[str, str]]:
    """Notes for every version after ``lo`` up to and including ``hi``, newest
    first. ``lo`` empty or unknown means everything up to ``hi``."""
    lo_k, hi_k = ver_key(lo) if lo else (), ver_key(hi)
    idx = _index(bundled(), extra)
    picked = [e for v, e in idx.items() if ver_key(v) <= hi_k and (not lo or ver_key(v) > lo_k)]
    picked.sort(key=lambda e: ver_key(e["version"]), reverse=True)
    return [_present(e) for e in picked]


def recent(upto: str, n: int = 3) -> list[dict[str, str]]:
    """This version and the ones before it, ``n`` in all."""
    return between("", upto)[:n]


def plain_text(entries: list[dict[str, str]]) -> str:
    """Notes for a terminal (rst-update.sh shows this before installing)."""
    lines: list[str] = []
    before = [(e["version"], e["before_zh"] or e["before_en"]) for e in entries]
    before = [(v, b) for v, b in before if b]
    if before:
        lines.append(f"== {BEFORE_ZH} ==")
        for v, b in before:
            lines += [f"[{v}]", b, ""]
    for e in entries:
        date = e["published_at"][:10]
        lines.append(f"== {e['version']}{'  ' + date if date else ''} ==")
        lines += [e["notes_zh"] or e["notes_en"] or "（没有说明）", ""]
    return "\n".join(lines).strip() + "\n"


# ── update history written by the host scripts ───────────────────────────────

def history_file() -> Path:
    raw = os.environ.get("RST_UPDATE_HISTORY_FILE", "").strip()
    return Path(raw) if raw else Path("/app/update-history/history.jsonl")


def _clean(v: Any) -> str:
    if not isinstance(v, str):
        return ""
    return "".join(c for c in v if c.isprintable())[:_FIELD_MAX]


def _ts(v: str) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(v.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None


def read_history(now: Optional[datetime] = None) -> list[dict[str, str]]:
    """Every update the host scripts recorded, newest first."""
    try:
        with open(history_file(), "rb") as fh:
            raw = fh.read(_HISTORY_MAX)
    except OSError:
        return []
    ops: dict[str, dict[str, str]] = {}
    for line in raw.decode("utf-8", "replace").splitlines():
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if not isinstance(rec, dict):
            continue
        rid = _clean(rec.get("id"))
        if not rid:
            continue
        op = ops.setdefault(rid, {"id": rid})
        for k in ("from", "to", "current"):
            if k in rec and (rec[k] == "" or valid_version(rec[k])):
                op[k] = rec[k]
        for k in ("operator", "reason", "started_at", "finished_at"):
            if k in rec:
                op[k] = _clean(rec[k])
        if rec.get("method") in METHODS:
            op["method"] = rec["method"]
        if rec.get("result") in RESULTS:
            op["result"] = rec["result"]
        elif rec.get("event") == "start":
            op.setdefault("result", "in_progress")
    now = now or datetime.now(timezone.utc)
    out = []
    for op in ops.values():
        if not valid_version(op.get("to")):
            continue
        if op.get("result", "in_progress") == "in_progress":
            started = _ts(op.get("started_at", ""))
            op["result"] = "in_progress" if started and now - started < _STALE else "incomplete"
        out.append(op)
    out.sort(key=lambda o: o.get("finished_at") or o.get("started_at") or "", reverse=True)
    return out


def history_view(running: str, extra: Iterable[dict[str, str]] = (), n: int = 3) -> dict[str, Any]:
    """The update page's 更新记录: the last ``n`` updates with the notes of
    every version each one spans, or, with no records yet, the notes of this
    version and the ones before it (no times, no results: nothing made up)."""
    extra = list(extra)
    records = []
    for op in read_history()[:n]:
        records.append({**op, "notes": between(op.get("from", ""), op["to"], extra)})
    return {
        "running_version": running,
        "records": records,
        "fallback": [] if records else recent(running, n),
        "releases_url": RELEASES_URL,
    }


# ── the one-time notice after an update ──────────────────────────────────────

def _ack_file() -> Path:
    raw = os.environ.get("RST_UPDATE_NOTICE_ACK", "").strip()
    if raw:
        return Path(raw)
    return Path(__file__).resolve().parent.parent / "state" / "update-notice-ack.json"


def notice(running: str) -> Optional[dict[str, Any]]:
    """The latest successful update, if it was into the running version and no
    admin has dismissed it. A later failed or rolled-back attempt does not hide
    it. A fresh install has no record, so no notice."""
    op = next((h for h in read_history() if h.get("result") == "success"), None)
    if op is None or op.get("to") != running:
        return None
    try:
        acked = json.loads(_ack_file().read_text(encoding="utf-8")).get("id")
    except (OSError, ValueError, AttributeError):
        acked = None
    if acked == op["id"]:
        return None
    return {"id": op["id"], "from": op.get("from", ""), "to": op["to"],
            "notes": between(op.get("from", ""), op["to"])}


def ack_notice(notice_id: str, user: str) -> None:
    p = _ack_file()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps({"id": _clean(notice_id), "by": _clean(user),
                               "at": datetime.now(timezone.utc).isoformat()}), encoding="utf-8")
    os.replace(tmp, p)
