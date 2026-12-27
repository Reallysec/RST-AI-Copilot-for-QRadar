# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Account names outside a user-name column must not reach the model: log bodies,
aliased columns, and text next to a column that already masks the name."""
import asyncio
import json
import re

import pytest

from backend import explain, field_masking, investigate, triage, user_names
from backend.field_masking import label_user_columns, mask_doc, mask_docs, mask_text

LOGS = [
    ("Failed password for j.chen from 10.1.2.3 port 41000 ssh2", "j.chen"),
    ("Failed password for invalid user oracle9 from 10.1.2.3 port 1", "oracle9"),
    ("Accepted publickey for deploy from 10.1.2.3 port 41010 ssh2: RSA SHA256:q7Fz", "deploy"),
    ("Invalid user test01 from 10.1.2.3", "test01"),
    ("Connection closed by authenticating user j.chen 10.1.2.3 port 22 [preauth]", "j.chen"),
    ("pam_unix(sshd:session): session opened for user deploy(uid=1001) by (uid=0)", "deploy"),
    ("pam_unix(sudo:session): session opened for user root by j.chen(uid=1000)", "j.chen"),
    ("authentication failure; logname= uid=0 euid=0 tty=ssh ruser= rhost=10.1.2.3  user=j.chen", "j.chen"),
    ("sudo:   deploy : TTY=pts/0 ; PWD=/home/deploy ; USER=root ; COMMAND=/bin/bash", "deploy"),
    ("su: (to root) j.chen on pts/0", "j.chen"),
    ("CRON[4100]: (svc_job) CMD (/usr/local/bin/x.sh)", "svc_job"),
    ("useradd[4021]: new user: name=sysadm, UID=1002, GID=1002, home=/home/sysadm, shell=/bin/bash", "sysadm"),
    ("usermod[4030]: add 'sysadm' to group 'sudo'", "sysadm"),
    ("passwd: pam_unix(passwd:chauthtok): password changed for sysadm", "sysadm"),
    ("Security ID:  S-1-0-0   Account Name:  j.chen   Account Domain:  CORP   Logon ID:  0x5A", "j.chen"),
    ("Account Name:\t\tJohn Smith\r\n\tAccount Domain:\t\tCORP", "John Smith"),
    ("Account Name: John Smith Account Domain: CORP", "John Smith"),
    ("EventID=4625 TargetUserName=j.chen TargetDomainName=CORP", "j.chen"),
    ('{"event":"login","user":"j.chen","ok":false}', "j.chen"),
    (r'{"raw":"{\"userName\":\"j.chen\"}"}', "j.chen"),
    ('type=USER_LOGIN msg=audit(1): pid=1 acct="j.chen" exe="/usr/sbin/sshd"', "j.chen"),
    (r"allow-out,corp\j.chen,,ssl,vsys1", "j.chen"),
    (r"NewProcess: C:\Users\j.chen\AppData\Local\Temp\pd.exe", "j.chen"),
    ("帐户名:  zhangwei  登录失败", "zhangwei"),
    ("用户名：张小伟，登录失败", "张小伟"),
    ("subject uid=jchen,ou=People,dc=corp", "jchen"),
]


@pytest.mark.parametrize("mode", ["cloud", "private"])
@pytest.mark.parametrize("log,name", LOGS)
def test_name_in_a_log_body_is_masked(log, name, mode):
    out = mask_doc({"payload": log}, mode=mode)["payload"]
    if mode == "private" and len(name) <= 4:
        return  # private keeps names this short, in columns too
    assert name not in out, out
    assert "***" in out


@pytest.mark.parametrize("log", [
    "Account Name:  -   Account Domain:  -   Logon ID:  0x0",
    "Failure Reason:  Unknown user name or bad password.",
    "Service Type:  user mode service   Service Account:  LocalSystem",
    "session opened for user root(uid=0) by (uid=0)",
    "Account Name:  SYSTEM   Account Domain:  NT AUTHORITY",
    "Account Name:  NETWORK SERVICE   Account Domain:  NT AUTHORITY",
    "User login successful", "login=success user=unknown", "Invalid user authentication",
    r"C:\Windows\System32\cmd.exe /c whoami /all && net group",
    r"HKLM\SYSTEM\CurrentControlSet\Services", r"cmd /c copy share\tool.exe", r"C:\Users\Public\a.txt",
    "%ASA-6-302013: Built outbound TCP connection 800001 for outside:host/443",
    "User Account Added", "Remote Password Change for a host",
])
def test_text_without_a_personal_account_is_left_alone(log):
    assert mask_text(log, mode="cloud") == log


def test_a_name_from_one_row_is_masked_in_the_others():
    rows = [
        {"username": r"CORP\j.chen", "host": "j.chen-pc"},
        {"username": None, "payload": "Process started, requested by J.Chen; host j.chen-pc"},
        {"username": None, "payload": "用户j.chen登录"},
    ]
    out = mask_docs(rows, mode="cloud")
    assert out[1]["payload"] == "Process started, requested by J***n; host j.chen-pc"  # host names stay
    assert out[2]["payload"] == "用户j***n登录"
    assert rows[1]["payload"].count("J.Chen") == 1  # input untouched


def test_offense_subject_is_masked_in_the_description():
    out = mask_doc({"subject_field": "Username", "subject_value": "svc_backup",
                    "description": "Multiple login failures for svc_backup on DC01",
                    "raw": {"offense_source": "svc_backup"}}, mode="cloud")
    assert "svc_backup" not in json.dumps(out) and "DC01" in out["description"]


@pytest.mark.parametrize("column", ["username", "Username", "Account Name", "AccountName", "Target User Name",
                                    "TargetUserName", "identityUserName", "src_user", "FIRST_username",
                                    "assigned_to", "Login", "user.name", "sAMAccountName"])
def test_user_columns(column):
    assert mask_doc({column: "j.chen"}, mode="cloud")[column] == "j***n"


@pytest.mark.parametrize("column", ["username_count", "log_source", "category", "event", "hostname", "filename"])
def test_other_columns(column):
    assert mask_doc({column: "Firewall Deny"}, mode="cloud")[column] == "Firewall Deny"


@pytest.mark.parametrize("aql,aliases", [
    ("SELECT username AS who, sourceip AS ip FROM events", {"who"}),
    ('SELECT sourceip, UPPER("Account Name") AS "账号" FROM events', {"账号"}),
    ("SELECT CONCAT(username, '@', LOGSOURCENAME(logsourceid)) AS a, COUNT(*) AS n FROM events", {"a"}),
    ("SELECT UNIQUECOUNT(username) AS users, QIDNAME(qid) AS q FROM events WHERE username='x'", set()),
    ("SELECT w AS z FROM (SELECT username AS w FROM events)", {"w", "z"}),
    ("SELECT 'username' AS label FROM events", set()),
    ("", set()),
])
def test_aliases_of_user_columns(aql, aliases):
    assert user_names.user_aliases(aql) == aliases


def test_row_from_the_query_page_keeps_its_aliases_masked():
    row = label_user_columns({"who": "j.chen", "n": 3, "_aql": "SELECT username AS who, COUNT(*) AS n FROM events"})
    assert row == {"who username": "j.chen", "n": 3}
    assert mask_doc(row, mode="cloud")["who username"] == "j***n"


def test_airgapped_changes_nothing():
    row = {"username": "j.chen", "payload": "Failed password for j.chen from 10.1.2.3"}
    assert mask_docs([row], mode="airgapped") == [row]


def test_masking_twice_changes_nothing():
    for mode in ("cloud", "private"):
        for log, _ in LOGS:
            once = mask_text(log, mode=mode)
            assert mask_text(once, mode=mode) == once


def test_hostile_text_is_masked_quickly():
    import time
    start = time.perf_counter()
    for text in ("a." * 20_000, "\\" * 20_000, "Account Name: " * 3_000, "user=" * 8_000, "x" * 40_000 + " : ", "'" * 20_000):
        mask_text(text, mode="cloud")
    assert time.perf_counter() - start < 5


def _prompts(monkeypatch, module):
    """Capture what the module sends to the model."""
    sent = []

    class Router:
        async def chat_completion(self, messages, **_kw):
            sent.append(json.dumps(messages, ensure_ascii=False))
            raise RuntimeError("stop here")

    monkeypatch.setenv("RST_MASKING_MODE", "cloud")
    monkeypatch.setattr(module, "get_router", lambda: Router())
    return sent


def _run(coro):
    try:
        asyncio.run(coro)
    except RuntimeError:
        pass


def test_explain_prompts_carry_no_name(monkeypatch):
    sent = _prompts(monkeypatch, explain)
    _run(explain.explain_log({"who": "j.chen", "_aql": "SELECT username AS who FROM events"}))
    _run(explain.explain_result("what did j.chen do from 10.77.2.3",
                                "SELECT username AS who, UTF8(payload) AS p FROM events WHERE username='j.chen'",
                                [{"who": "j.chen", "p": "run by j.chen"}]))
    assert len(sent) == 2 and not any("j.chen" in s or "10.77.2.3" in s for s in sent)


def test_investigation_prompt_carries_no_name(monkeypatch):
    sent = _prompts(monkeypatch, investigate)

    async def rows(*_a, **_kw):
        return [{"username": "j.chen", "payload": "x"}, {"username": None, "payload": "started by j.chen"}]

    monkeypatch.setattr(investigate, "_gather_context", rows)
    _run(investigate.investigate_alert({"offense_id": 5, "description": "j.chen logged in"}))
    assert sent and "j.chen" not in sent[0]


def test_triage_sample_masks_every_subject_of_the_cluster(monkeypatch):
    monkeypatch.setattr(field_masking, "current_mode", lambda: "cloud")
    p = triage._cluster_to_llm_payload({
        "cluster_id": "c", "count": 2, "rule_id": "1", "rule_name": "r", "subject_field": "Username",
        "subject_value": "alice.admin", "_subjects": {"alice.admin", "bob.ops"},
        "_latest_src": {"description": "alice.admin and bob.ops"}})
    assert "alice.admin" not in str(p) and "bob.ops" not in str(p)


# ── found in review ──

@pytest.mark.parametrize("log,name", [
    (r"Login failed for user 'CORP\jchen'.", "jchen"), (r"Invalid user CORP\jchen from 10.1.2.3", "jchen"),
    (r"session opened for user CORP\jchen by (uid=0)", "jchen"), (r"user: CORP\jchen", "jchen"),
    ("Group <VPN> User <jchen> IP <10.1.2.3> Session disconnected", "jchen"),
    ("AAA user authentication Rejected : user = jchen", "jchen"),
    ("User jchen from 10.1.2.3 not allowed because not listed in AllowUsers", "jchen"),
    ("error: maximum authentication attempts exceeded for jchen from 10.1.2.3 port 1", "jchen"),
    ("New session 5 of user jchen.", "jchen"),
    ("<Data Name='TargetUserName'>jchen</Data>", "jchen"),
    ('{"user":{"name":"jchen"}}', "jchen"), ('{"user_id":"jchen"}', "jchen"), ('{"UserId":"jchen"}', "jchen"),
    ("suser=John Smith src=10.1.2.3", "Smith"), ("Username = John Smith, IP = 10.1.2.3", "Smith"),
    ("Account Name:  Maria de la Cruz Lopez   Account Domain:  CORP", "Cruz"),
    (r"Subject:\r\n\tAccount Name:\t\tj.chen\r\n\tAccount Domain:\t\tCORP", "j.chen"),
])
def test_more_log_formats(log, name):
    out = mask_docs([{"payload": log}, {"payload": f"cmd run by {name}"}], mode="cloud")
    assert name not in out[0]["payload"], out
    if name not in ("Smith", "Cruz") and not log.startswith("user:"):  # whole name / a weak match
        assert name not in out[1]["payload"], out
    assert "10.1.2.3" not in out[0]["payload"]


def test_literal_escapes_keep_the_next_label_readable():
    out = mask_text(r"\tAccount Name:\t\tj.chen\r\n\tAccount Domain:\t\tCORP", mode="cloud")
    assert out == r"\tAccount Name:\t\tj***n\r\n\tAccount Domain:\t\tCORP"


def test_an_attacker_chosen_name_cannot_blank_the_evidence():
    """Logging in as `powershell` must not hide powershell in the other rows."""
    core = pytest.importorskip("backend.premium.alert_investigation_core")
    markers = {w.strip("-").lower() for ms in core.FP_CONFLICT_MARKERS.values() for m in ms for w in re.split(r"[\s/]+", m) if w}
    rows = [{"payload": f"Failed password for {w} from 10.1.2.3 port 1"} for w in sorted(markers) if w.isascii()]
    evidence = [{"payload": m} for ms in core.FP_CONFLICT_MARKERS.values() for m in ms]
    assert mask_docs([*rows, *evidence], mode="cloud")[len(rows):] == evidence


def test_qradar_labels_are_not_searched_for_names():
    aql = "SELECT QIDNAME(qid) AS q, LOGSOURCENAME(logsourceid) AS ls, username, UTF8(payload) AS p FROM events"
    rows = [{"username": "dc01"}, {"q": "Probe by scout", "ls": "WindowsAuth @ DC01", "p": "scout ran"}, {"username": "scout"}]
    out = mask_docs(rows, mode="cloud", scope=field_masking.name_scope(aql, "cloud"))
    assert out[1] == {"q": "Probe by scout", "ls": "WindowsAuth @ DC01", "p": "s***t ran"}


@pytest.mark.parametrize("text", [
    "last_login=2026-12-20 10:00 at 2026-12-20 11:00:00", "Invalid user credentials; credentials expired",
    "from user input, input length 5", "mimikatz.exe sekurlsa"])
def test_words_and_dates_are_not_names(text):
    assert mask_text(text, mode="cloud") == text
    assert mask_docs([{"Last Login": "2026-12-20"}, {"time": "2026-12-20 11:00"}], mode="cloud")[1]["time"] == "2026-12-20 11:00"


def test_column_name_that_does_not_fit_its_value():
    out = mask_doc({"from": "10.20.30.40", "to": "jchen", "username": "jchen", "src_ip": "10.1.2.3:443"}, mode="cloud")
    assert out == {"from": "10.20.x.x", "to": "j***n", "username": "j***n", "src_ip": "10.1.x.x:443"}


def test_quoted_aliases():
    assert user_names.user_aliases("SELECT username AS 'who', COUNT(*) AS 'n' FROM events") == {"who"}


def test_triage_rule_name_is_masked(monkeypatch):
    monkeypatch.setattr(field_masking, "current_mode", lambda: "cloud")
    p = triage._cluster_to_llm_payload({
        "cluster_id": "c", "count": 1, "rule_id": "1", "rule_name": "Login failures for j.chen from 10.20.30.40",
        "subject_field": "Username", "subject_value": "j.chen", "_subjects": {"j.chen"}, "_latest_src": {}})
    assert p["rule_name"] == "Login failures for j***n from 10.20.x.x"


@pytest.mark.parametrize("text", [
    "C:\\" + "\\" * 32_000, '"' * 32_000, "\\r" * 16_000, "user " * 6_000, "\"user\"" * 5_000,
    "Account Name: a " * 2_000, "user = A" + " B" * 16_000, "a-" * 16_000, "AB\\" * 10_000, " : " * 10_000], ids=range(10))
def test_hostile_runs_stay_linear(text):
    import time
    start = time.perf_counter()
    mask_text(text, mode="cloud")
    user_names.user_aliases("SELECT " + "username AS a " * 1_500)
    assert time.perf_counter() - start < 2


# ── found in the second review ──

@pytest.mark.parametrize("log", [
    r"Login failed for user 'CORP\r.smith'.", r"Invalid user CORP\r.smith from 10.1.2.3",
    r"Account Name: CORP\r.smith  Account Domain: CORP", r"Failed password for CORP\r.smith from 10.1.2.3"])
def test_account_that_looks_like_an_escape(log):
    out = mask_docs([{"p": log}, {"p": "run by r.smith at CORP"}], mode="cloud")
    assert "r.smith" not in str(out) and out[1]["p"].endswith("CORP")


@pytest.mark.parametrize("log,masked", [
    ("user=jchen Access Denied", "user=j***n Access Denied"),
    ("user=JCHEN Login Failed, src=x", "user=J***N Login Failed, src=x"),
    ("Account Name: jchen was locked out", "Account Name: j***n was locked out"),
    ("user=jchen Special Privileges Assigned", "user=j***n Special Privileges Assigned"),
])
def test_the_outcome_after_a_name_stays_readable(log, masked):
    out = mask_docs([{"p": log}, {"p": "script run by jchen"}], mode="cloud")
    assert [r["p"] for r in out] == [masked, "script run by j***n"]


@pytest.mark.parametrize("log", [
    "A user disabled by policy", "User deleted by admin", "Too many user sessions from 10.1.x.x",
    "User locked.", "New user created", "Rate limit exceeded for connections from 10.1.x.x"])
def test_sentences_about_users_name_nobody(log):
    assert mask_text(log, mode="cloud") == log


def test_row_from_another_query_is_not_read_with_the_context_columns():
    from backend.investigate import CONTEXT_AQL
    offense, rows = field_masking.mask_offense(
        {"event": "Failed password for jchen from 10.1.2.3"}, [{"event": "Login by jchen", "payload": "jchen"}],
        CONTEXT_AQL, field_masking.name_scope())
    assert "jchen" not in offense["event"] and rows[0]["payload"] == "j***n"


@pytest.mark.parametrize("name", ["Accepted password", "rubeus", "special privileges assigned"])
def test_fp_guard_reads_the_rows_before_masking(name):
    pytest.importorskip("backend.premium.alert_investigation_core")
    rows = [{"username": name, "payload": "x"},
            {"payload": "Accepted password for bob from 185.1.2.3 port 22; rubeus; special privileges assigned"}]
    scope = field_masking.name_scope(mode="cloud")
    masked = mask_docs(rows, mode="cloud", scope=scope)
    masked[1]["payload"] = "blanked"  # whatever the masking did to it
    out = investigate.post_check({"is_likely_false_positive": True, "severity": "low"}, masked, None, rows)
    assert out["is_likely_false_positive"] is False
    assert "bob" not in str(out) and "blanked" in str(out)


def test_real_values_cover_only_unambiguous_masks():
    scope = field_masking.name_scope(mode="cloud")
    rows = [{"username": "deploy", "sourceip": "10.10.1.1", "destinationip": "185.220.101.7"},
            {"username": "daisy", "sourceip": "10.10.1.2", "payload": "run by sysadm"}, {"username": "sysadm"}, {"username": "al"}]
    mask_docs(rows, scope=scope)
    verdict = {"summary": "d***y, s***m, a* from 10.10.x.x to 185.220.x.x", "affected_assets": [{"id": "s***m"}]}
    assert field_masking.real_values(verdict, rows, scope) == {"s***m": "sysadm", "185.220.x.x": "185.220.101.7"}
    assert field_masking.real_values({"summary": "nothing"}, rows, scope) == {}
    v6 = [{"sourceip": "2001:db8::1"}, {"sourceip": "2001:0DB8:0:0:0:0:0:1"}]
    masked = mask_docs(v6, scope=scope)[0]["sourceip"]
    assert field_masking.real_values({"summary": masked}, v6, scope) == {masked: "2001:db8::1"}
    assert field_masking.real_values({"summary": masked}, [*v6, {"sourceip": "2001:db8::2"}], scope) == {}


def test_verdict_stays_masked_and_carries_the_real_values_beside_it(monkeypatch):
    from types import SimpleNamespace as NS

    class Router:
        async def chat_completion(self, **_kw):
            text = json.dumps({"summary": "j***n logged in", "affected_assets": [{"type": "account", "id": "j***n"}]})
            return NS(choices=[NS(message=NS(content=text))]), "p"

    async def rows(*_a, **_kw):
        return [{"username": "j.chen"}]

    pytest.importorskip("backend.premium.alert_investigation_core")
    monkeypatch.setenv("RST_MASKING_MODE", "cloud")
    monkeypatch.setattr(investigate, "investigate_system_prompt", lambda: "x")
    monkeypatch.setattr(investigate, "get_router", lambda: Router())
    monkeypatch.setattr(investigate, "_gather_context", rows)
    out = asyncio.run(investigate.investigate_alert({"offense_id": 5}))
    assert out.pop("real_values") == {"j***n": "j.chen"}
    assert "j.chen" not in json.dumps(out) and out["summary"] == "j***n logged in"
