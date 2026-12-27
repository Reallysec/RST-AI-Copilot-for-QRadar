# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Mock QRadar Console — just enough REST API for local dev, e2e and docs shots.

    python -m uvicorn scripts.mock_qradar:app --port 8443

Then point the gateway at it: QRADAR_URL=http://localhost:8443 QRADAR_SEC_TOKEN=mock.

What it fakes (QRadar 7.5 / API 20.0 shapes):
  /api/system/about, /api/system/servers, /api/config/deployment/hosts
  /api/ariel/databases[/{db}], /api/ariel/searches (create → poll → results)
  /api/siem/offenses[/{id}], notes, closing reasons, offense types
  /api/analytics/rules, building_blocks
  /api/config/event_sources/log_source_management/log_sources, log_source_types
  /api/reference_data/sets

The Ariel "engine" is a toy: it recognises COUNT/GROUP BY vs plain SELECT and
answers with plausible synthetic rows. It exists so the UI has something to
render, not to validate AQL semantics. Rows are deterministic per statement so
screenshots are reproducible.
"""

from __future__ import annotations

import hashlib
import random
import re
import time
import uuid
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Request, Response

app = FastAPI(title="mock-qradar")

_START = time.time()
_NOW_MS = lambda: int(time.time() * 1000)  # noqa: E731

QIDS = [
    (5000475, "Authentication Failed", "User Login Failure", 3),
    (5000476, "Authentication Success", "User Login Success", 1),
    (4750001, "Firewall Deny", "Firewall Deny", 2),
    (4750002, "Firewall Permit", "Firewall Permit", 1),
    (5001234, "Multiple Login Failures for Single Username", "Brute Force", 7),
    (5001235, "Excessive Firewall Denies from Single Source", "Suspicious Activity", 6),
    (18000001, "Process Created", "Process Creation Success", 1),
    (28000005, "Malware Detected", "Virus Detected", 8),
]
LOG_SOURCES = [
    (63, "WinCollect @ DC01", 12, 42.0, True, "SUCCESS"),
    (64, "WinCollect @ FILE01", 12, 15.3, True, "SUCCESS"),
    (70, "PaloAlto-Perimeter", 206, 380.5, True, "SUCCESS"),
    (71, "Fortigate-Branch-SH", 260, 88.2, True, "WARN"),
    (80, "Linux OS @ web-01", 11, 4.1, True, "SUCCESS"),
    (81, "Linux OS @ web-02", 11, 3.9, True, "ERROR"),
    (90, "Cisco ASA @ core", 41, 120.0, True, "SUCCESS"),
    (91, "Proxy-Squid", 121, 60.7, True, "SUCCESS"),
    (95, "SIM Generic Log DSM-7", 42, 0.0, True, "NA"),
    (99, "Custom Rule Engine-8 :: qradar", 18, 0.5, True, "SUCCESS"),
]
RULES = [
    (100001, "Multiple Login Failures for Single Username", "EVENT", True, "SYSTEM"),
    (100002, "Excessive Firewall Denies from Single Source IP", "EVENT", True, "SYSTEM"),
    (100003, "Local: Admin Login Outside Business Hours", "EVENT", True, "USER"),
    (100004, "Malware Detected on Host", "EVENT", True, "SYSTEM"),
    (100005, "Communication to Known Bad Reputation IP", "FLOW", True, "SYSTEM"),
    (100006, "Local: Brute Force then Success", "EVENT", False, "USER"),
]
CLOSING_REASONS = [(1, "False-Positive, Tuned"), (2, "Non-Issue"), (3, "Policy Violation"), (4, "Confirmed Incident")]
OFFENSE_TYPES = [(0, "Source IP"), (1, "Destination IP"), (3, "Username"), (7, "Log Source"), (10, "Rule")]

_offenses: dict[int, dict[str, Any]] = {}
_notes: dict[int, list[dict[str, Any]]] = {}
_searches: dict[str, dict[str, Any]] = {}


def _ip(i: int, internal: bool = True) -> str:
    return f"10.1.{i % 200}.{(i * 7) % 250 + 1}" if internal else f"203.0.113.{i % 250 + 1}"


def _seed_offenses(n: int = 60) -> None:
    rnd = random.Random(7)
    now = _NOW_MS()
    for i in range(1, n + 1):
        rule = RULES[rnd.randrange(len(RULES))]
        start = now - rnd.randrange(60_000, 5 * 86_400_000)
        mag = rnd.choice([2, 3, 4, 5, 5, 6, 7, 7, 8, 9])
        otype = rnd.choice([0, 0, 0, 3, 1])
        source = _ip(i, internal=rnd.random() < 0.7) if otype in (0, 1) else f"user{i % 17}"
        _offenses[i] = {
            "id": i, "description": f"{rule[1]}\n containing {QIDS[rnd.randrange(len(QIDS))][1]}",
            "status": "OPEN" if rnd.random() < 0.8 else "CLOSED", "magnitude": mag,
            "severity": min(10, mag + 1), "credibility": rnd.randrange(3, 9), "relevance": rnd.randrange(3, 9),
            "offense_type": otype, "offense_source": source,
            "source_network": "Net-10-172-192.Net_10_0_0_0", "destination_networks": ["other"],
            "start_time": start, "last_updated_time": start + rnd.randrange(0, 3_600_000),
            "close_time": None, "event_count": rnd.randrange(3, 4000), "flow_count": rnd.randrange(0, 200),
            "device_count": rnd.randrange(1, 4), "category_count": 2,
            "categories": ["User Login Failure", "Brute Force"] if "Login" in rule[1] else ["Firewall Deny"],
            "assigned_to": rnd.choice([None, None, "analyst1"]), "inactive": False,
            "source_address_ids": [i], "local_destination_address_ids": [], "remote_destination_count": 1,
            "username_count": rnd.randrange(1, 6), "security_category_count": 1,
            "rules": [{"id": rule[0], "type": "CRE_RULE"}], "follow_up": False, "protected": False,
            "log_sources": [{"id": LOG_SOURCES[i % len(LOG_SOURCES)][0], "name": LOG_SOURCES[i % len(LOG_SOURCES)][1], "type_id": 12, "type_name": "Microsoft Windows Security Event Log"}],
            "domain_id": 0, "closing_reason_id": None, "closing_user": None,
        }
        _notes[i] = []


_seed_offenses()


def _auth(sec: str | None) -> None:
    if not sec:
        raise HTTPException(401, {"http_response": {"code": 401, "message": "Unauthorized"}, "code": 4, "description": "", "message": "missing SEC"})


def _range(rng: str | None, n: int) -> tuple[int, int]:
    m = re.match(r"items=(\d+)-(\d+)", rng or "")
    if not m:
        return 0, n - 1
    return int(m.group(1)), int(m.group(2))


def _paged(items: list, rng: str | None, response: Response) -> list:
    a, b = _range(rng, len(items))
    response.headers["Content-Range"] = f"items {a}-{min(b, len(items) - 1)}/{len(items)}"
    return items[a: b + 1]


def _filter(items: list[dict], expr: str | None) -> list[dict]:
    if not expr:
        return items
    out = items
    for cond in re.split(r"\s+and\s+", expr, flags=re.I):
        m = re.match(r"\s*(\w+)\s*(>=|<=|=|>|<)\s*(\S+)", cond)
        if not m:
            continue
        k, op, v = m.groups()
        v = v.strip("'\"")
        def ok(row: dict) -> bool:
            x = row.get(k)
            if x is None:
                return False
            try:
                xv, vv = float(x), float(v)
            except (TypeError, ValueError):
                xv, vv = str(x), v
            return {"=": xv == vv, ">": xv > vv, "<": xv < vv, ">=": xv >= vv, "<=": xv <= vv}[op]
        out = [r for r in out if ok(r)]
    return out


def _sort(items: list[dict], sort: str | None) -> list[dict]:
    if not sort:
        return items
    desc = sort.startswith("-")
    key = sort.lstrip("+-")
    return sorted(items, key=lambda r: (r.get(key) is None, r.get(key)), reverse=desc)


# ─────────────────────────── system ───────────────────────────

@app.get("/api/system/about")
def about(sec: str | None = Header(default=None, alias="SEC")):
    _auth(sec)
    return {"external_version": "7.5.0 UpdatePackage 9", "build_version": "2021.6.9.20240208", "release_name": "7.5.0", "fips_enabled": False}


@app.get("/api/system/servers")
def servers(sec: str | None = Header(default=None, alias="SEC")):
    _auth(sec)
    return [{"server_id": 53, "hostname": "qradar-console", "status": "ACTIVE", "version": "7.5.0"}]


@app.get("/api/config/deployment/hosts")
def hosts(sec: str | None = Header(default=None, alias="SEC")):
    _auth(sec)
    return [
        {"id": 53, "hostname": "qradar-console", "status": "Active", "appliance": {"type": "3199", "description": "All-in-One"},
         "components": ["ecs-ec", "ecs-ep", "ariel"], "average_eps": 715.3, "eps_allocation": 1000, "total_memory": 128, "cpus": 16, "version": "7.5.0"},
        {"id": 54, "hostname": "qradar-ep-01", "status": "Active", "appliance": {"type": "1699", "description": "Event Processor"},
         "components": ["ecs-ep", "ariel"], "average_eps": 2140.0, "eps_allocation": 2500, "total_memory": 64, "cpus": 8, "version": "7.5.0"},
    ]


@app.get("/api/config/deployment/license_pool_allocations")
def license_pool(sec: str | None = Header(default=None, alias="SEC")):
    _auth(sec)
    return [{"id": 1, "eps": {"allocated": 3500, "used": 2855.3}}]


# ─────────────────────────── ariel ───────────────────────────

@app.get("/api/ariel/databases")
def databases(sec: str | None = Header(default=None, alias="SEC")):
    _auth(sec)
    return ["events", "flows"]


@app.get("/api/ariel/databases/{db}")
def columns(db: str, sec: str | None = Header(default=None, alias="SEC")):
    _auth(sec)
    if db == "events":
        cols = ["starttime", "devicetime", "endtime", "qid", "category", "highlevelcategory", "logsourceid", "devicetype",
                "sourceip", "sourceport", "destinationip", "destinationport", "username", "eventcount", "magnitude",
                "severity", "credibility", "relevance", "protocolid", "payload", "sourcemac", "destinationmac",
                "eventdirection", "hasidentity", "domainid", "creeventlist", "Account Name", "Logon Type", "Process Name",
                "URL", "Bytes Sent", "Bytes Received"]
    elif db == "flows":
        cols = ["starttime", "firstpackettime", "lastpackettime", "sourceip", "destinationip", "sourceport", "destinationport",
                "protocolid", "applicationid", "sourcebytes", "destinationbytes", "sourcepackets", "destinationpackets",
                "flowsource", "flowdirection", "flowtype", "category", "qid"]
    else:
        raise HTTPException(404, {"http_response": {"code": 404, "message": "Not Found"}, "message": f"database {db} not found"})
    return {"columns": [{"name": c, "indexable": c in ("sourceip", "destinationip", "username", "qid", "logsourceid"),
                         "argument_type": "String" if c in ("username", "payload", "Account Name", "URL", "Process Name") else "Number"} for c in cols]}


_AQL_BAD = re.compile(r"\b(FROM\s+(?!events\b|flows\b|\()\w+|SELEC\b|WHER\b)", re.I)


def _rows_for(aql: str, limit: int) -> list[dict[str, Any]]:
    seed = int(hashlib.sha1(aql.encode()).hexdigest()[:8], 16)
    rnd = random.Random(seed)
    m_limit = re.search(r"\bLIMIT\s+(\d+)", aql, re.I)
    n = min(limit, int(m_limit.group(1)) if m_limit else 50)
    grouped = re.search(r"\bGROUP\s+BY\b", aql, re.I) or re.search(r"\b(COUNT|SUM|UNIQUECOUNT|AVG|MIN|MAX)\s*\(", aql, re.I)
    sel = re.search(r"SELECT\s+(.*?)\s+FROM\s", aql, re.I | re.S)
    raw_cols = [c.strip() for c in (sel.group(1) if sel else "*").split(",")] if sel else ["*"]
    names = []
    for c in raw_cols:
        m = re.search(r"\bAS\s+\"?([\w ]+)\"?\s*$", c, re.I)
        names.append(m.group(1).strip() if m else re.sub(r"\(.*", "", c).strip().strip('"'))
    if names == ["*"]:
        names = ["starttime", "qid", "category", "logsourceid", "sourceip", "sourceport", "destinationip", "destinationport", "username", "eventcount", "magnitude", "payload"]
    rows = []
    now = _NOW_MS()
    for i in range(n if not grouped else min(n, 20)):
        row: dict[str, Any] = {}
        for nm in names:
            low = nm.lower()
            if "time" in low and "count" not in low:
                row[nm] = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime((now - rnd.randrange(0, 86_400_000)) / 1000)) if "DATEFORMAT" in aql.upper() else now - rnd.randrange(0, 86_400_000)
            elif low in ("qid",):
                row[nm] = QIDS[rnd.randrange(len(QIDS))][0]
            elif "qidname" in low or low in ("event", "event_name", "name"):
                row[nm] = QIDS[rnd.randrange(len(QIDS))][1]
            elif "category" in low:
                row[nm] = QIDS[rnd.randrange(len(QIDS))][2]
            elif "logsourcename" in low or low in ("log_source", "logsource", "source"):
                row[nm] = LOG_SOURCES[rnd.randrange(len(LOG_SOURCES))][1]
            elif low == "logsourceid":
                row[nm] = LOG_SOURCES[rnd.randrange(len(LOG_SOURCES))][0]
            elif "sourceip" in low or low in ("src", "source_ip"):
                row[nm] = _ip(rnd.randrange(1, 300), internal=rnd.random() < 0.6)
            elif "destinationip" in low:
                row[nm] = _ip(rnd.randrange(1, 300), internal=rnd.random() < 0.4)
            elif "port" in low:
                row[nm] = rnd.choice([22, 80, 443, 445, 3389, 8080, 53, 23])
            elif "username" in low or low in ("user", "account name"):
                row[nm] = rnd.choice(["admin", "svc_backup", "j.doe", "root", "m.chen", "Administrator"])
            elif "magnitude" in low or "severity" in low:
                row[nm] = rnd.randrange(1, 10)
            elif "eventcount" in low:
                row[nm] = rnd.randrange(1, 50)
            elif "payload" in low:
                row[nm] = f"<134>Sep 18 10:{rnd.randrange(10,59)}:{rnd.randrange(10,59)} host sshd[{rnd.randrange(1000,9999)}]: Failed password for invalid user {rnd.choice(['admin','test','oracle'])} from {_ip(rnd.randrange(1,300), False)} port {rnd.randrange(1024,65000)} ssh2"
            elif "count" in low or low in ("cnt", "total", "failures", "events", "n", "users", "hits", "attempts"):
                row[nm] = max(1, int(rnd.expovariate(1 / 40))) if grouped else rnd.randrange(1, 20)
            elif "bytes" in low:
                row[nm] = rnd.randrange(1_000, 50_000_000)
            else:
                row[nm] = rnd.choice(["—", "n/a", str(rnd.randrange(0, 100))])
        rows.append(row)
    if grouped:
        key = next((k for k in names if "count" in k.lower() or k.lower() in ("cnt", "total", "failures", "events")), None)
        if key:
            rows.sort(key=lambda r: -r[key])
    return rows


@app.post("/api/ariel/searches")
def create_search(query_expression: str, sec: str | None = Header(default=None, alias="SEC")):
    _auth(sec)
    aql = query_expression.strip()
    if not re.match(r"^\s*SELECT\b", aql, re.I) or _AQL_BAD.search(aql):
        raise HTTPException(422, {"http_response": {"code": 422, "message": "Unprocessable Entity"}, "code": 1005,
                                  "description": f"The query could not be parsed: near '{aql[:40]}'", "message": "Invalid AQL"})
    sid = uuid.uuid4().hex
    rows = _rows_for(aql, 1000)
    total = len(rows) if re.search(r"\bGROUP\s+BY\b", aql, re.I) else len(rows) * random.Random(sid).randrange(1, 40)
    _searches[sid] = {"search_id": sid, "status": "EXECUTE", "progress": 0, "record_count": total, "rows": rows,
                      "created": time.time(), "query_string": aql}
    return {"search_id": sid, "status": "EXECUTE", "progress": 0, "record_count": 0}


@app.get("/api/ariel/searches/{sid}")
def search_status(sid: str, sec: str | None = Header(default=None, alias="SEC")):
    _auth(sec)
    s = _searches.get(sid)
    if not s:
        raise HTTPException(404, {"message": "search not found"})
    if s["status"] != "CANCELED" and time.time() - s["created"] > 0.8:
        s["status"] = "COMPLETED"; s["progress"] = 100
    return {k: v for k, v in s.items() if k != "rows"}


@app.post("/api/ariel/searches/{sid}")
def search_update(sid: str, status: str | None = None, sec: str | None = Header(default=None, alias="SEC")):
    _auth(sec)
    s = _searches.get(sid)
    if not s:
        raise HTTPException(404, {"message": "search not found"})
    if status == "CANCELED":
        s["status"] = "CANCELED"
    return {k: v for k, v in s.items() if k != "rows"}


@app.get("/api/ariel/searches/{sid}/results")
def search_results(sid: str, response: Response, range: str | None = Header(default=None), sec: str | None = Header(default=None, alias="SEC")):
    _auth(sec)
    s = _searches.get(sid)
    if not s:
        raise HTTPException(404, {"message": "search not found"})
    key = "flows" if re.search(r"\bFROM\s+flows\b", s["query_string"], re.I) else "events"
    return {key: _paged(s["rows"], range, response)}


# ─────────────────────────── offenses ───────────────────────────

@app.get("/api/siem/offenses")
def offenses(response: Response, filter: str | None = None, sort: str | None = None, fields: str | None = None,
             range: str | None = Header(default=None), sec: str | None = Header(default=None, alias="SEC")):
    _auth(sec)
    items = _sort(_filter(list(_offenses.values()), filter), sort or "-start_time")
    return _paged(items, range, response)


@app.get("/api/siem/offenses/{oid}")
def offense(oid: int, sec: str | None = Header(default=None, alias="SEC")):
    _auth(sec)
    o = _offenses.get(oid)
    if not o:
        raise HTTPException(404, {"message": "offense not found"})
    return o


@app.post("/api/siem/offenses/{oid}")
def offense_update(oid: int, status: str | None = None, closing_reason_id: int | None = None, assigned_to: str | None = None,
                   follow_up: bool | None = None, sec: str | None = Header(default=None, alias="SEC")):
    _auth(sec)
    o = _offenses.get(oid)
    if not o:
        raise HTTPException(404, {"message": "offense not found"})
    if status == "CLOSED":
        if closing_reason_id is None:
            raise HTTPException(422, {"message": "closing_reason_id is required"})
        o.update(status="CLOSED", closing_reason_id=closing_reason_id, close_time=_NOW_MS(), closing_user="mock")
    if assigned_to is not None:
        o["assigned_to"] = assigned_to
    if follow_up is not None:
        o["follow_up"] = follow_up
    o["last_updated_time"] = _NOW_MS()
    return o


@app.get("/api/siem/offenses/{oid}/notes")
def notes(oid: int, sec: str | None = Header(default=None, alias="SEC")):
    _auth(sec)
    return _notes.get(oid, [])


@app.post("/api/siem/offenses/{oid}/notes")
def add_note(oid: int, note_text: str, sec: str | None = Header(default=None, alias="SEC")):
    _auth(sec)
    n = {"id": len(_notes.setdefault(oid, [])) + 1, "note_text": note_text, "create_time": _NOW_MS(), "username": "mock-api"}
    _notes[oid].append(n)
    return n


@app.get("/api/siem/offense_closing_reasons")
def closing_reasons(sec: str | None = Header(default=None, alias="SEC")):
    _auth(sec)
    return [{"id": i, "text": t, "is_deleted": False, "is_reserved": i < 3} for i, t in CLOSING_REASONS]


@app.get("/api/siem/offense_types")
def offense_types(sec: str | None = Header(default=None, alias="SEC")):
    _auth(sec)
    return [{"id": i, "name": n, "property_name": n.lower().replace(" ", ""), "database_type": "EVENT"} for i, n in OFFENSE_TYPES]


@app.get("/api/siem/source_addresses")
def source_addresses(filter: str | None = None, sec: str | None = Header(default=None, alias="SEC")):
    _auth(sec)
    ids = [int(x) for x in re.findall(r"id=(\d+)", filter or "")]
    return [{"id": i, "source_ip": _ip(i), "magnitude": 5, "event_flow_count": 120} for i in ids]


# ─────────────────────────── rules ───────────────────────────

@app.get("/api/analytics/rules")
def rules(response: Response, filter: str | None = None, sort: str | None = None, range: str | None = Header(default=None), sec: str | None = Header(default=None, alias="SEC")):
    _auth(sec)
    if sort is not None:  # real Console (7.6 CE) rejects sort on this endpoint
        raise HTTPException(422, {"http_response": {"code": 422, "message": "Unprocessable Entity"}, "code": 8,
                                  "message": "The Parameter 'sort' is not supported by this endpoint."})
    items = [{"id": i, "name": n, "type": t, "enabled": e, "owner": "admin", "origin": o, "creation_date": _NOW_MS() - 86_400_000 * 30,
              "modification_date": _NOW_MS() - 86_400_000, "identifier": f"SYSTEM-{i}", "base_capacity": 0, "average_capacity": 0}
             for i, n, t, e, o in RULES]
    return _paged(_filter(items, filter), range, response)


@app.get("/api/analytics/rules/{rid}")
def rule(rid: int, sec: str | None = Header(default=None, alias="SEC")):
    _auth(sec)
    for i, n, t, e, o in RULES:
        if i == rid:
            return {"id": i, "name": n, "type": t, "enabled": e, "owner": "admin", "origin": o}
    raise HTTPException(404, {"message": "rule not found"})


@app.get("/api/analytics/building_blocks")
def building_blocks(response: Response, range: str | None = Header(default=None), sec: str | None = Header(default=None, alias="SEC")):
    _auth(sec)
    names = ["BB:HostDefinition: Vulnerability Scanners", "BB:HostDefinition: DNS Servers", "BB:CategoryDefinition: Authentication Success",
             "BB:CategoryDefinition: Authentication Failures", "BB:NetworkDefinition: Inbound Communication from Internet"]
    return _paged([{"id": 1000 + i, "name": n, "enabled": True, "owner": "admin", "origin": "SYSTEM"} for i, n in enumerate(names)], range, response)


# ─────────────────────────── log sources ───────────────────────────

@app.get("/api/config/event_sources/log_source_management/log_sources")
def log_sources(response: Response, range: str | None = Header(default=None), sec: str | None = Header(default=None, alias="SEC")):
    _auth(sec)
    now = _NOW_MS()
    items = []
    for i, (lid, name, tid, eps, enabled, st) in enumerate(LOG_SOURCES):
        stale = st in ("ERROR", "NA")
        items.append({"id": lid, "name": name, "description": "", "type_id": tid, "enabled": enabled,
                      "status": {"status": st, "last_updated": now, "messages": []},
                      "average_eps": eps, "last_event_time": now - (30 * 3_600_000 if stale else (i + 1) * 60_000),
                      "creation_date": now - 90 * 86_400_000, "modified_date": now - 86_400_000,
                      "auto_discovered": st == "NA", "gateway": False, "internal": name.startswith("Custom Rule Engine"),
                      "group_ids": [0], "target_event_collector_id": 7, "credibility": 5})
    return _paged(items, range, response)


@app.get("/api/config/event_sources/log_source_management/log_source_types")
def log_source_types(sec: str | None = Header(default=None, alias="SEC")):
    _auth(sec)
    return [{"id": 12, "name": "Microsoft Windows Security Event Log", "internal": False, "custom": False},
            {"id": 206, "name": "Palo Alto PA Series", "internal": False, "custom": False},
            {"id": 260, "name": "Fortinet FortiGate Security Gateway", "internal": False, "custom": False},
            {"id": 11, "name": "Linux OS", "internal": False, "custom": False},
            {"id": 41, "name": "Cisco Adaptive Security Appliance (ASA)", "internal": False, "custom": False},
            {"id": 121, "name": "Squid Web Proxy", "internal": False, "custom": False},
            {"id": 42, "name": "SIM Generic Log DSM", "internal": False, "custom": False},
            {"id": 18, "name": "Custom Rule Engine", "internal": True, "custom": False}]


@app.get("/api/config/event_sources/log_source_management/log_source_groups")
def log_source_groups(sec: str | None = Header(default=None, alias="SEC")):
    _auth(sec)
    return [{"id": 0, "name": "Other", "parent_id": None}]


@app.get("/api/reference_data/sets")
def reference_sets(sec: str | None = Header(default=None, alias="SEC")):
    _auth(sec)
    return [{"name": "Known_Scanners", "element_type": "IP", "number_of_elements": 12, "timeout_type": "FIRST_SEEN", "time_to_live": None},
            {"name": "Office_Networks", "element_type": "CIDR", "number_of_elements": 4, "timeout_type": "UNKNOWN", "time_to_live": None}]


@app.middleware("http")
async def _version_header(request: Request, call_next):
    resp = await call_next(request)
    resp.headers["Version"] = request.headers.get("Version", "20.0")
    return resp
