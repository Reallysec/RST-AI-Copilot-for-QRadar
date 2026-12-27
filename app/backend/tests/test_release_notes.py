# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Update-notes standard: notes before an update, the update history, the
one-time notice after an update, and the manifest's release_notes."""
from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_APP = Path(__file__).resolve().parent.parent.parent  # .../app
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

from backend import main, release_notes, release_store  # noqa: E402

NOTES = """# Release Notes

---

## 1.3.0 — 2026-12-26

### Before you upgrade

Replace rst-update.sh first.

### Fixes

Fixed C.

<!-- zh -->

### 升级前请注意

先替换 rst-update.sh。

### 修复

修复了 C。

---

## 1.2.0 — 2026-12-20

Fixed B.

<!-- zh -->

修复了 B。

---

## 1.1.0 — 2026-12-10

Fixed A, English only.
"""


@pytest.fixture
def notes(tmp_path, monkeypatch):
    f = tmp_path / "RELEASE-NOTES.md"
    f.write_text(NOTES, encoding="utf-8")
    monkeypatch.setenv("RST_RELEASE_NOTES_FILE", str(f))
    monkeypatch.setenv("RST_UPDATE_HISTORY_FILE", str(tmp_path / "history.jsonl"))
    monkeypatch.setenv("RST_UPDATE_NOTICE_ACK", str(tmp_path / "ack.json"))
    monkeypatch.setattr(release_notes, "_bundled", None)
    return tmp_path


def _history(tmp: Path, *records: dict) -> None:
    (tmp / "history.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records), encoding="utf-8")


def _op(rid, frm, to, result="success", method="installer", at="2026-12-24T10:00:00Z"):
    return [
        {"id": rid, "event": "start", "from": frm, "to": to, "method": method,
         "operator": "ops", "started_at": at},
        {"id": rid, "event": "end", "result": result, "current": to if result == "success" else frm,
         "reason": "" if result == "success" else "health check failed", "finished_at": at},
    ]


# ── parsing ──────────────────────────────────────────────────────────────────

def test_parse_splits_languages_and_dates(notes):
    entries = release_notes.bundled()
    assert [e["version"] for e in entries] == ["1.3.0", "1.2.0", "1.1.0"]
    assert entries[1] == {"version": "1.2.0", "published_at": "2026-12-20T00:00:00Z",
                          "notes_zh": "修复了 B。", "notes_en": "Fixed B."}
    assert entries[2]["notes_zh"] == ""


def test_before_you_upgrade_is_pulled_out(notes):
    [e] = release_notes.between("1.2.0", "1.3.0")
    assert e["before_zh"] == "先替换 rst-update.sh。"
    assert e["before_en"] == "Replace rst-update.sh first."
    assert "升级前请注意" not in e["notes_zh"] and "修复了 C" in e["notes_zh"]


def test_between_covers_every_skipped_version_newest_first(notes):
    got = release_notes.between("1.1.0", "1.3.0")
    assert [e["version"] for e in got] == ["1.3.0", "1.2.0"]
    assert release_notes.between("1.3.0", "1.3.0") == []


def test_manifest_notes_fill_in_newer_versions(notes):
    raw = [{"version": "1.4.0", "published_at": "2027-01-01T00:00:00Z",
            "notes_zh": "新增 D", "notes_en": "New D", "kind": "image"},
           {"version": "x;rm -rf", "notes_zh": "bad"}, "junk"]
    extra = release_notes.from_manifest(raw)
    assert extra == [{"version": "1.4.0", "published_at": "2027-01-01T00:00:00Z",
                      "notes_zh": "新增 D", "notes_en": "New D"}]
    got = release_notes.between("1.2.0", "1.4.0", extra)
    assert [e["version"] for e in got] == ["1.4.0", "1.3.0"]


def test_plain_text_puts_before_you_upgrade_first(notes):
    text = release_notes.plain_text(release_notes.between("1.1.0", "1.3.0"))
    assert text.index("升级前请注意") < text.index("== 1.3.0") < text.index("== 1.2.0")


def test_the_real_release_notes_parse():
    """docs/RELEASE-NOTES.md itself: every section has both languages or at
    least one, and the newest is the gateway's own version."""
    text = (_APP.parent / "docs" / "RELEASE-NOTES.md").read_text(encoding="utf-8")
    entries = release_notes.parse(text)
    assert entries and all(e["notes_zh"] or e["notes_en"] for e in entries)
    assert release_notes.ver_key(entries[0]["version"]) >= release_notes.ver_key("1.1.26")


# ── history ──────────────────────────────────────────────────────────────────

def test_history_merges_start_and_end_newest_first(notes):
    _history(notes, *_op("a", "1.1.0", "1.2.0", at="2026-12-20T10:00:00Z"),
             *_op("b", "1.2.0", "1.3.0", result="rolled_back", method="online",
                  at="2026-12-24T10:00:00Z"))
    hist = release_notes.read_history()
    assert [h["id"] for h in hist] == ["b", "a"]
    assert hist[0]["result"] == "rolled_back" and hist[0]["current"] == "1.2.0"
    assert hist[0]["method"] == "online" and hist[0]["reason"] == "health check failed"


def test_history_start_without_end(notes):
    now = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)
    recent = (now - timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
    _history(notes, {"id": "old", "event": "start", "from": "1.1.0", "to": "1.2.0",
                     "method": "installer", "started_at": "2026-12-01T00:00:00Z"},
             {"id": "new", "event": "start", "from": "1.2.0", "to": "1.3.0",
              "method": "installer", "started_at": recent})
    hist = {h["id"]: h["result"] for h in release_notes.read_history(now)}
    assert hist == {"old": "incomplete", "new": "in_progress"}


def test_history_ignores_garbage(notes):
    (notes / "history.jsonl").write_text(
        'not json\n[1]\n{"id":"x","to":"1.2.0;id","event":"start"}\n'
        '{"id":"y","event":"start","from":"1.1.0","to":"1.2.0","method":"evil",'
        '"operator":"a\\u001b[31mb","started_at":"2026-12-24T10:00:00Z"}\n'
        '{"id":"y","event":"end","result":"pwned","finished_at":"2026-12-24T10:01:00Z"}\n',
        encoding="utf-8")
    [h] = release_notes.read_history()
    assert h["id"] == "y" and "method" not in h and "\x1b" not in h["operator"]
    assert h["result"] == "incomplete"


def test_history_view_last_three_with_notes(notes):
    recs = []
    for i, (a, b) in enumerate([("1.0.0", "1.1.0"), ("1.1.0", "1.2.0"),
                                ("1.2.0", "1.2.1"), ("1.0.0", "1.3.0")]):
        recs += _op(f"r{i}", a, b, at=f"2026-12-2{i}T10:00:00Z")
    _history(notes, *recs)
    view = release_notes.history_view("1.3.0")
    assert [r["id"] for r in view["records"]] == ["r3", "r2", "r1"]
    assert [e["version"] for e in view["records"][0]["notes"]] == ["1.3.0", "1.2.0", "1.1.0"]
    assert view["fallback"] == []
    assert view["releases_url"].endswith("/RST-AI-Copilot-for-QRadar/releases")


def test_history_view_without_records_shows_recent_versions_only(notes):
    view = release_notes.history_view("1.2.0")
    assert view["records"] == []
    assert [e["version"] for e in view["fallback"]] == ["1.2.0", "1.1.0"]


# ── notice after an update ───────────────────────────────────────────────────

def test_notice_once_for_everyone(notes):
    _history(notes, *_op("u1", "1.1.0", "1.3.0"))
    n = release_notes.notice("1.3.0")
    assert n["from"] == "1.1.0" and [e["version"] for e in n["notes"]] == ["1.3.0", "1.2.0"]
    release_notes.ack_notice("u1", "alice")
    assert release_notes.notice("1.3.0") is None


def test_later_failed_attempt_does_not_hide_the_notice(notes):
    _history(notes, *_op("u1", "1.1.0", "1.2.0", at="2026-12-20T10:00:00Z"),
             *_op("u2", "1.2.0", "1.3.0", result="rolled_back", at="2026-12-24T10:00:00Z"))
    assert release_notes.notice("1.2.0")["id"] == "u1"


def test_no_notice_for_fresh_install_failure_or_other_version(notes):
    assert release_notes.notice("1.3.0") is None
    _history(notes, *_op("u1", "1.2.0", "1.3.0", result="rolled_back"))
    assert release_notes.notice("1.2.0") is None
    _history(notes, *_op("u2", "1.1.0", "1.2.0"))
    assert release_notes.notice("1.3.0") is None


# ── endpoints ────────────────────────────────────────────────────────────────

@pytest.fixture
def admin(monkeypatch, notes):
    monkeypatch.setenv("RST_ADMIN_TOKEN", "ops")
    monkeypatch.delenv("RST_GATEWAY_SHARED_SECRET", raising=False)
    monkeypatch.setenv("RST_RELEASE_DIR", str(notes / "release"))
    monkeypatch.setattr(release_store, "APP_VERSION", "1.1.0")
    return TestClient(main.app, headers={"X-RST-Admin-Token": "ops"})


def test_status_carries_notes_for_the_offer(admin, monkeypatch):
    offer = {"version": "1.4.0", "manifest_url": "m", "artifacts": [],
             "release_notes": [{"version": "1.4.0", "published_at": "", "notes_zh": "新增 D",
                                "notes_en": "New D"}]}
    monkeypatch.setattr(main.ls, "get_available_release", lambda: offer)
    st = admin.get("/api/admin/release/status").json()
    up = st["upgrade_notes"]
    assert up["from"] == "1.1.0" and up["to"] == "1.4.0"
    assert [e["version"] for e in up["entries"]] == ["1.4.0", "1.3.0", "1.2.0"]
    assert "release_notes" not in st["available"]


def test_status_notes_go_to_the_newest_of_staged_and_offer(admin, notes, monkeypatch):
    rel = notes / "release"
    rel.mkdir()
    # A pointer left over from the install that brought this version.
    (rel / "current.json").write_text(json.dumps({"staged_version": "1.1.0"}), encoding="utf-8")
    monkeypatch.setattr(main.ls, "get_available_release",
                        lambda: {"version": "1.3.0", "manifest_url": "m", "artifacts": []})
    up = admin.get("/api/admin/release/status").json()["upgrade_notes"]
    assert up["to"] == "1.3.0"
    (rel / "current.json").write_text(json.dumps({"staged_version": "1.2.0"}), encoding="utf-8")
    assert admin.get("/api/admin/release/status").json()["upgrade_notes"]["to"] == "1.3.0"


def test_status_without_an_offer_has_no_notes(admin, monkeypatch):
    monkeypatch.setattr(main.ls, "get_available_release", lambda: None)
    assert admin.get("/api/admin/release/status").json()["upgrade_notes"] is None


def test_history_and_notice_endpoints(admin, notes, monkeypatch):
    monkeypatch.setattr(release_store, "APP_VERSION", "1.3.0")
    _history(notes, *_op("u1", "1.1.0", "1.3.0"))
    view = admin.get("/api/admin/release/history").json()
    assert view["records"][0]["id"] == "u1"
    n = admin.get("/api/admin/release/notice").json()["notice"]
    assert n["id"] == "u1"
    admin.post("/api/admin/release/notice/ack", json={"id": "other"})
    assert admin.get("/api/admin/release/notice").json()["notice"] is not None
    admin.post("/api/admin/release/notice/ack", json={"id": "u1"})
    assert admin.get("/api/admin/release/notice").json()["notice"] is None


def test_release_endpoints_need_admin(notes):
    c = TestClient(main.app)
    for path in ("/api/admin/release/history", "/api/admin/release/notice"):
        assert c.get(path).status_code in (401, 403)
    assert c.post("/api/admin/release/notice/ack", json={"id": "x"}).status_code in (401, 403)


# ── signing side ─────────────────────────────────────────────────────────────
# scripts/release_notes.py is vendor tooling, not in the community export.
signing = pytest.mark.skipif(not (_APP.parent / "scripts" / "release_notes.py").is_file(),
                             reason="vendor release tooling not present")


@signing
def test_manifest_notes_fit_the_token_limit():
    script = _APP.parent / "scripts" / "release_notes.py"
    out = subprocess.run([sys.executable, str(script), "--manifest-notes", "1.1.26"],
                         capture_output=True, text=True, encoding="utf-8", check=True).stdout
    notes = json.loads(out)
    assert notes[0]["version"] == "1.1.26"
    assert all(set(e) == set(release_notes.NOTE_KEYS) for e in notes)
    sys.path.insert(0, str(script.parent))
    try:
        import release_notes as rn_script  # scripts/release_notes.py
    finally:
        sys.path.pop(0)
    probe = {"app_id": "rst_qradar_ai_copilot", "release_version": "1.1.26",
             "min_updater_version": 2, "min_upgrade_from": "",
             "artifacts": [{"kind": "bundle", "sha256": "0" * 64, "size": 10**12 - 1}],
             "created_at": "2026-12-24T00:00:00+00:00", "release_notes": notes}
    assert rn_script.token_size(probe) <= rn_script.TOKEN_MAX


@signing
def test_manifest_notes_drop_oldest_when_over(monkeypatch):
    sys.path.insert(0, str(_APP.parent / "scripts"))
    try:
        import release_notes as rn_script
    finally:
        sys.path.pop(0)
    monkeypatch.setattr(rn_script, "TOKEN_MAX", 6000)
    notes = rn_script.manifest_notes("1.1.26")
    assert notes and notes[0]["version"] == "1.1.26" and len(notes) < 10
    monkeypatch.setattr(rn_script, "TOKEN_MAX", 100)
    assert rn_script.manifest_notes("1.1.26") == []


def test_staging_writes_notes_for_the_host_script(notes, monkeypatch):
    monkeypatch.setenv("RST_RELEASE_DIR", str(notes / "release"))
    (notes / "release").mkdir()
    monkeypatch.setattr(release_store, "APP_VERSION", "1.1.0")
    release_store._write_notes_text("1.4.0", {"release_notes": [
        {"version": "1.4.0", "published_at": "", "notes_zh": "新增 D", "notes_en": ""}]})
    text = (notes / "release" / "notes.txt").read_text(encoding="utf-8")
    assert text.startswith("从 1.1.0 更新到 1.4.0")
    assert text.index("== 1.4.0") < text.index("== 1.3.0") < text.index("== 1.2.0")
