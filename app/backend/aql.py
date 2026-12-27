# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""AQL guardrails: read-only check, cost caps, and the UI time window.

AQL is a query language — there is no DDL — so "read-only" here means: one
statement, it is a SELECT, and it reads ``events`` or ``flows``. What we cap is
cost: an unbounded ``SELECT * FROM events`` over an unbounded window is how an
analyst takes down a busy Console during an incident.

Grammar we rely on (QRadar 7.5 AQL):

    SELECT ... FROM events|flows [WHERE ...] [GROUP BY ...] [HAVING ...]
    [ORDER BY ...] [LIMIT n] [LAST n MINUTES|HOURS|DAYS | START t STOP t]

The time clause is the *last* thing in the statement, after LIMIT. Both
``apply_limit`` and ``apply_window`` respect that ordering.

Time window semantics mirror EAC's ``time_window.py``: the picker in the UI is
the single source of truth — a window the model wrote gets *replaced*, one the
question stated explicitly wins and is reported back so the picker syncs.
"""

from __future__ import annotations

import os
import re
from datetime import datetime, timezone
from typing import Any

from .api_errors import ApiError

MODE_ADDED = "added"
MODE_REPLACED = "replaced"
MODE_QUESTION_WINS = "question_wins"

_DEFAULT_MAX_ROWS = int(os.environ.get("RST_AQL_MAX_ROWS", "") or 1000)
_DEFAULT_WINDOW_MIN = int(os.environ.get("RST_AQL_DEFAULT_WINDOW_MINUTES", "") or 60)
_MAX_LEN = 20_000
# Longest time range one statement may search. Ariel scans the whole range, and
# `START 0 STOP <now>` (or LAST 9999 DAYS) from any user tied up the Console.
_MAX_WINDOW_DAYS = int(os.environ.get("RST_AQL_MAX_WINDOW_DAYS", "") or 31)
_UNIT_MS = {"MINUTE": 60_000, "HOUR": 3_600_000, "DAY": 86_400_000}
_TIME_FORMATS = tuple(
    f"{d}{sep}{t}" if t else d
    for d in ("%Y-%m-%d", "%Y/%m/%d", "%Y:%m:%d")
    for sep, t in ((" ", "%H:%M:%S"), (" ", "%H:%M"), ("T", "%H:%M:%S"), ("T", "%H:%M"),
                   ("-", "%H:%M:%S"), ("-", "%H:%M"), ("", ""))
)
# A time value in START / STOP: a literal, epoch ms, or PARSEDATETIME('...').
_TIME_VALUE = r"(?:'[^']*'|\d+|PARSEDATETIME\s*\(\s*'[^']*'\s*\))"
_RELATIVE = re.compile(r"^\s*(\d+)\s*(second|minute|hour|day|week|month|year)s?\s+ago\s*$", re.I)
_RELATIVE_MS = {"second": 1_000, "minute": 60_000, "hour": 3_600_000, "day": 86_400_000,
                "week": 7 * 86_400_000, "month": 30 * 86_400_000, "year": 365 * 86_400_000}

_COMMENT = re.compile(r"--[^\n]*|/\*.*?\*/", re.S)
_STRING = re.compile(r"'(?:[^']|'')*'")
# Literals and double-quoted identifiers. An alias such as `AS "FROM flows"` is
# text a keyword scan must not see: it made the log-source whitelist take an
# events query for a flows one and pass it unscoped.
_QUOTED = re.compile(r"'(?:[^']|'')*'|\"(?:[^\"]|\"\")*\"")
_TIME_CLAUSE = re.compile(
    r"\s+(LAST\s+\d+\s+(?:MINUTES?|HOURS?|DAYS?)|START\s+" + _TIME_VALUE
    + r"(?:\s+STOP\s+" + _TIME_VALUE + r")?)\s*$",
    re.I,
)
_LIMIT = re.compile(r"\bLIMIT\s+(\d+)\b", re.I)
_FROM = re.compile(r"\bFROM\s+(\(|[A-Za-z_][\w.]*)", re.I)
_SOURCES = {"events", "flows"}


def strip_comments(aql: str) -> str:
    return _COMMENT.sub(" ", aql)


def _mask_strings(sql: str) -> str:
    """Blank out string literals so keyword scans don't match inside them."""
    return _STRING.sub(lambda m: "'" + " " * (len(m.group(0)) - 2) + "'", sql)


def mask_quoted(sql: str) -> str:
    """_mask_strings plus double-quoted identifiers, for scans of keywords
    (FROM, LIMIT, ;) rather than of column names. Same length as the input."""
    return _QUOTED.sub(lambda m: m.group(0)[0] + " " * (len(m.group(0)) - 2) + m.group(0)[0], sql)


def validate(aql: str) -> str:
    """Return the normalized statement or raise ``ApiError``."""
    if not isinstance(aql, str) or not aql.strip():
        raise ApiError("aql_empty")
    if len(aql) > _MAX_LEN:
        raise ApiError("aql_validation_failed", reason=f"statement longer than {_MAX_LEN} chars")
    text = strip_comments(aql).strip().rstrip(";").strip()
    masked = mask_quoted(text)
    if ";" in masked:
        raise ApiError("aql_multiple_statements")
    if not re.match(r"^\s*SELECT\b", masked, re.I):
        raise ApiError("aql_not_select")
    for m in _FROM.finditer(masked):
        src = m.group(1)
        if src == "(":
            continue  # subselect: its own FROM is checked by this same loop
        if src.lower() not in _SOURCES:
            raise ApiError("aql_bad_source", source=src)
    return text


def source_of(aql: str) -> str:
    """'events' or 'flows' — the outermost FROM."""
    for m in _FROM.finditer(mask_quoted(strip_comments(aql))):
        if m.group(1) != "(":
            return m.group(1).lower()
    return "events"


def split_time_clause(aql: str) -> tuple[str, str | None]:
    """→ (statement without trailing time clause(s), the clause or None).

    Models sometimes emit both ``START … STOP …`` and ``LAST n …`` (Ariel 400s
    on that, real Console 2026-09-19). Strip every trailing clause; keep the
    absolute one when both are present, else the last relative one."""
    body, clauses = aql.rstrip(), []
    while (m := _TIME_CLAUSE.search(body)):
        clauses.append(m.group(1))
        body = body[: m.start()].rstrip()
    if not clauses:
        return body, None
    absolute = [c for c in clauses if c.upper().startswith("START")]
    return body, absolute[0] if absolute else clauses[0]


def has_limit(aql: str) -> bool:
    return bool(_LIMIT.search(_mask_strings(aql)))


def is_aggregate(aql: str) -> bool:
    masked = _mask_strings(strip_comments(aql))
    return bool(re.search(r"\bGROUP\s+BY\b", masked, re.I)) or bool(
        re.search(r"\b(COUNT|SUM|AVG|MIN|MAX|UNIQUECOUNT|FIRST|LAST)\s*\(", masked, re.I)
        and not re.search(r"\bSELECT\s+\*", masked, re.I)
    )


def apply_limit(aql: str, rows: int, *, max_rows: int = _DEFAULT_MAX_ROWS) -> str:
    """Make sure the statement carries a LIMIT no larger than ``max_rows``.

    An explicit LIMIT the model or the analyst wrote is respected (capped);
    otherwise the UI's row count is injected before the time clause.
    """
    rows = max(1, min(int(rows or max_rows), max_rows))
    body, when = split_time_clause(aql)
    m = _LIMIT.search(_mask_strings(body))
    if m:
        n = min(int(m.group(1)), max_rows)
        body = body[: m.start()] + f"LIMIT {n}" + body[m.end():]
    else:
        body = f"{body} LIMIT {rows}"
    return f"{body} {when}" if when else body


def _to_epoch_ms(value: str | None, what: str) -> int | None:
    if value is None or not str(value).strip():
        return None
    s = str(value).strip()
    if s.isdigit():
        n = int(s)
        return n if n > 10**11 else n * 1000
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        raise ApiError("invalid_time", what=what, value=s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.timestamp() * 1000)


def _clause_ms(token: str, now_ms: int | None = None) -> int | None:
    token = token.strip()
    if token.isdigit():
        return int(token)
    now_ms = now_ms if now_ms is not None else int(datetime.now(timezone.utc).timestamp() * 1000)
    m = re.match(r"PARSEDATETIME\s*\(\s*'([^']*)'\s*\)$", token, re.I)
    if m:
        expr = m.group(1).strip()
        if expr.lower() == "now":
            return now_ms
        rel = _RELATIVE.match(expr)
        if rel:
            return now_ms - int(rel.group(1)) * _RELATIVE_MS[rel.group(2).lower()]
        token = f"'{expr}'"
    value = token.strip("'").strip()
    if value[-1:] in ("Z", "z"):
        value = value[:-1]
    for fmt in _TIME_FORMATS:
        try:
            dt = datetime.strptime(value, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        return int(dt.timestamp() * 1000)
    return None


def window_span_ms(clause: str | None) -> int | None:
    """How long a trailing time clause reaches back, or None when it can't tell."""
    if not clause:
        return None
    m = re.match(r"LAST\s+(\d+)\s+(MINUTE|HOUR|DAY)S?$", clause.strip(), re.I)
    if m:
        return int(m.group(1)) * _UNIT_MS[m.group(2).upper()]
    m = re.match(r"START\s+(" + _TIME_VALUE + r")(?:\s+STOP\s+(" + _TIME_VALUE + r"))?$",
                 clause.strip(), re.I)
    if m:
        now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
        start = _clause_ms(m.group(1), now_ms)
        stop = _clause_ms(m.group(2), now_ms) if m.group(2) else now_ms  # STOP defaults to now
        if start is not None and stop is not None:
            return stop - start
    return None


def check_window(aql: str) -> str:
    """Refuse a statement whose time clause reaches back further than the cap.
    Only where a statement is run: a generated one may still say "last 90 days"
    and be opened in the Console.

    Fails closed: a time clause it cannot measure (a format Ariel takes but this
    does not read, or one that is not at the end) is refused, not let through
    uncapped."""
    body, clause = split_time_clause(aql)
    if re.search(r"\b(?:LAST\s+\d+|START|STOP)\b", mask_quoted(strip_comments(body)), re.I):
        raise ApiError("aql_window_unreadable")
    if clause is None:
        return aql
    span = window_span_ms(clause)
    if span is None:
        raise ApiError("aql_window_unreadable")
    if span > _MAX_WINDOW_DAYS * _UNIT_MS["DAY"]:
        raise ApiError("aql_window_too_long", days=_MAX_WINDOW_DAYS)
    return aql


def apply_window(aql: str, since: str | None, until: str | None,
                 *, question_has_time: bool = False) -> tuple[str, dict[str, Any]]:
    """Attach the UI time window. Returns (aql, applied) where ``applied`` is
    what the response reports back: ``{since, until, mode, unsupported}``.

    * No picker window → keep whatever the statement has; add ``LAST N MINUTES``
      when it has nothing, because an AQL without a time clause defaults to
      *now only* in Ariel, which is never what the analyst meant.
    * Picker window and the question said a time (``question_has_time``) → the
      model's clause wins, mode ``question_wins``.
    * Otherwise the picker replaces the model's clause.
    """
    body, existing = split_time_clause(aql)
    since_ms = _to_epoch_ms(since, "since")
    until_ms = _to_epoch_ms(until, "until")
    applied: dict[str, Any] = {"since": since, "until": until, "mode": None, "unsupported": False}

    if since_ms is None and until_ms is None:
        if existing:
            return f"{body} {existing}", applied
        applied["mode"] = MODE_ADDED
        return f"{body} LAST {_DEFAULT_WINDOW_MIN} MINUTES", applied

    if existing and question_has_time:
        applied["mode"] = MODE_QUESTION_WINS
        applied["question_text"] = existing
        return f"{body} {existing}", applied

    if since_ms is None:
        since_ms = until_ms - _DEFAULT_WINDOW_MIN * 60_000
    if until_ms is None:
        until_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    if since_ms >= until_ms:
        raise ApiError("start_after_end")
    applied["mode"] = MODE_REPLACED if existing else MODE_ADDED
    return f"{body} START {since_ms} STOP {until_ms}", applied


def prepare(aql: str, *, rows: int, since: str | None = None, until: str | None = None,
            question_has_time: bool = False) -> tuple[str, dict[str, Any]]:
    """Everything /api/execute does to a statement before it hits Ariel."""
    text = validate(aql)
    text, applied = apply_window(text, since, until, question_has_time=question_has_time)
    check_window(text)
    text = apply_limit(text, rows)
    return text, applied


if __name__ == "__main__":  # ponytail: self-check
    q = "SELECT sourceip, COUNT(*) FROM events WHERE logsourceid=5 GROUP BY sourceip ORDER BY COUNT(*) DESC LAST 2 HOURS"
    assert validate(q) == q
    assert source_of(q) == "events"
    assert split_time_clause(q)[1] == "LAST 2 HOURS"
    assert apply_limit(q, 50).endswith("DESC LIMIT 50 LAST 2 HOURS")
    assert apply_limit("SELECT * FROM flows LIMIT 99999", 50) == "SELECT * FROM flows LIMIT 1000"
    out, ap = apply_window("SELECT * FROM events", None, None)
    assert out.endswith(f"LAST {_DEFAULT_WINDOW_MIN} MINUTES") and ap["mode"] == "added"
    out, ap = apply_window(q, "2026-09-18T00:00:00Z", "2026-09-18T01:00:00Z")
    assert "START 1789689600000 STOP 1789693200000" in out and ap["mode"] == "replaced"
    out, ap = apply_window(q, "2026-09-18T00:00:00Z", None, question_has_time=True)
    assert ap["mode"] == "question_wins" and out == q
    assert is_aggregate(q) and not is_aggregate("SELECT * FROM events")
    for bad, code in [("DELETE FROM events", "aql_not_select"), ("SELECT * FROM users", "aql_bad_source"),
                      ("SELECT 1 FROM events; SELECT 2 FROM events", "aql_multiple_statements"), ("", "aql_empty")]:
        try:
            validate(bad)
            raise AssertionError(bad)
        except ApiError as e:
            assert e.code == code, (bad, e.code)
    assert validate("SELECT * FROM events WHERE payload ILIKE '%a;b%'")  # ; inside string ok
    print("aql ok")
