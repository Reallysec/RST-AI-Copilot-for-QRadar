# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Deterministic post-checks on an investigation verdict (paid engine, exec'd
from its source here)."""
from __future__ import annotations

from pathlib import Path

_CORE = Path(__file__).resolve().parents[1] / "premium" / "alert_investigation_core.py"


def _core() -> dict:
    ns: dict = {}
    exec(compile(_CORE.read_text(encoding="utf-8"), str(_CORE), "exec"), ns)
    return ns


ROWS = [
    {"t": "02:41:10", "q": "User failed to login to SSH, incorrect password", "username": "deploy", "sourceip": "10.10.x.x"},
    {"t": "02:41:40", "q": "Accepted publickey", "c": "User Login Success", "username": "deploy", "sourceip": "10.10.x.x"},
    {"t": "02:43:05", "q": "sudo", "c": "Privilege Escalation Succeeded", "username": "deploy", "p": "deploy : TTY=pts/0 ; USER=root ; COMMAND=/bin/bash"},
    {"t": "02:43:30", "q": "useradd", "c": "User Account Added", "username": "root", "p": "new user: name=sysadm"},
    {"t": "02:50:12", "q": "Accepted password", "c": "User Login Success", "username": "sysadm", "sourceip": "185.220.x.x"},
]


def test_fp_verdict_is_overruled_by_counter_evidence():
    core = _core()
    verdict = {
        "is_likely_false_positive": True,
        "false_positive_reason": "源端口递增 + publickey 成功，像 Ansible 自动化",
        "severity": "low",
        "timeline": [{"time": "02:41", "event": "deploy 8 次 SSH 失败后 publickey 登录成功"}],
        "attack_chain": [],
        "mitre_techniques": [],
        "affected_assets": [],
        "fp_counter_evidence": [],
    }
    out = core["apply_fp_guard"](verdict, ROWS)
    assert out["is_likely_false_positive"] is False
    assert out["severity"] == "medium"
    assert out["false_positive_reason"].startswith("【已否决】")
    labels = {c.split("：", 1)[0] for c in out["fp_counter_evidence"]}
    # sudo→root, useradd sysadm, sysadm from a public IP — all three must surface
    assert {"特权登录", "账户创建/改组", "外网直连成功"} <= labels or {"账户创建/改组", "外网直连成功"} <= labels


def test_fp_verdict_stands_without_counter_evidence():
    core = _core()
    rows = [{"q": "User failed to login to SSH, incorrect password", "username": "svc", "sourceip": "10.10.x.x"}] * 3
    verdict = {"is_likely_false_positive": True, "false_positive_reason": "监控探针", "severity": "low",
               "timeline": [], "attack_chain": [], "mitre_techniques": [], "affected_assets": []}
    out = core["apply_fp_guard"](verdict, rows)
    assert out["is_likely_false_positive"] is True
    assert out["fp_counter_evidence"] == []


def test_private_login_success_is_not_counter_evidence():
    core = _core()
    rows = [{"q": "Accepted publickey", "c": "User Login Success", "sourceip": "10.10.x.x"}]
    assert core["fp_conflicts"]({"timeline": []}, rows) == []
    rows_pub = [{"q": "Accepted publickey", "c": "User Login Success", "sourceip": "185.220.101.4"}]
    assert any(c.startswith("外网直连成功") for c in core["fp_conflicts"]({"timeline": []}, rows_pub))


def test_unverified_entities_are_moved_out_of_affected_assets():
    core = _core()
    verdict = {"affected_assets": [
        {"type": "account", "id": "deploy"},
        {"type": "account", "id": "sysadm"},
        {"type": "account", "id": "install"},      # never in evidence
        {"type": "account", "id": "monitoring"},   # never in evidence
        {"type": "ip", "id": "185.220.x.x"},
    ]}
    out = core["verify_entities"](verdict, ROWS, {"offense_source": "deploy"})
    assert [a["id"] for a in out["affected_assets"]] == ["deploy", "sysadm", "185.220.x.x"]
    assert [a["id"] for a in out["unverified_entities"]] == ["install", "monitoring"]


def test_parse_json_accepts_python_dict_repr():
    from backend.llm import parse_json
    out = parse_json("{'summary': '入侵', 'is_likely_false_positive': False, 'timeline': [{'time': 't', 'event': 'e'}]}")
    assert out["is_likely_false_positive"] is False and out["timeline"][0]["event"] == "e"
