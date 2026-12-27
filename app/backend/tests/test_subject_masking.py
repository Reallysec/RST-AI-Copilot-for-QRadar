# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""The offense subject sits under the generic key `subject_value`; it must be
masked by its offense-type name before any LLM prompt sees it."""
from backend import field_masking, triage
from backend.offenses import summarize


def test_mask_doc_masks_username_subject_by_type_name():
    out = field_masking.mask_doc({"subject_field": "Username", "subject_value": "svc_backup"}, mode="cloud")
    assert out["subject_value"] == "s***p"


def test_mask_doc_masks_ip_subject_and_airgapped_passes_through():
    doc = {"subject_field": "Source IP", "subject_value": "10.10.1.20"}
    assert field_masking.mask_doc(doc, mode="cloud")["subject_value"] == "10.10.x.x"
    assert field_masking.mask_doc(doc, mode="airgapped")["subject_value"] == "10.10.1.20"


def test_triage_payload_masks_subject_and_other_subjects(monkeypatch):
    monkeypatch.setattr(field_masking, "current_mode", lambda: "cloud")
    cluster = {"cluster_id": "c_1", "count": 3, "rule_id": "1", "rule_name": "r",
               "subject_field": "Username", "subject_value": "alice.admin",
               "_subjects": {"alice.admin", "bob.ops"},
               "_latest_src": {"subject_field": "Username", "subject_value": "alice.admin"}}
    p = triage._cluster_to_llm_payload(cluster)
    assert p["subject_value"] == "a***n"
    assert p["other_subjects"] == ["b***s"]
    assert "alice.admin" not in p["sample_offense"]


def test_summarize_payload_drops_raw_offense_source(monkeypatch):
    monkeypatch.setattr(field_masking, "current_mode", lambda: "cloud")
    p = summarize._payload({"rule_name": "r", "subject_field": "Username", "subject_value": "alice.admin",
                            "raw": {"offense_source": "alice.admin", "event_count": 4}})
    assert "alice.admin" not in str(p)
    assert p["subject"] == "Username=a***n"
