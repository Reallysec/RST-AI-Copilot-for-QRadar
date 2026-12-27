# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""A model that emits both START/STOP and LAST must not reach Ariel that way."""
from backend import aql

BODY = "SELECT sourceip, COUNT(*) FROM events GROUP BY sourceip LIMIT 100"


def test_both_clauses_keep_absolute():
    both = f"{BODY} START 1789750000000 STOP 1789753600000 LAST 60 MINUTES"
    body, clause = aql.split_time_clause(both)
    assert body == BODY and clause == "START 1789750000000 STOP 1789753600000"
    out, applied = aql.apply_window(both, None, None)
    assert out == f"{BODY} START 1789750000000 STOP 1789753600000"
    assert applied["mode"] is None
    # reversed order too
    assert aql.split_time_clause(f"{BODY} LAST 2 HOURS START 1 STOP 2")[1] == "START 1 STOP 2"


def test_single_or_no_clause_untouched():
    assert aql.apply_window(f"{BODY} LAST 2 HOURS", None, None)[0] == f"{BODY} LAST 2 HOURS"
    assert aql.apply_window(f"{BODY} START 1 STOP 2", None, None)[0] == f"{BODY} START 1 STOP 2"
    out, applied = aql.apply_window(BODY, None, None)
    assert out.startswith(BODY) and applied["mode"] == "added"


def test_question_wins_normalizes_double_clause():
    both = f"{BODY} START 1 STOP 2 LAST 60 MINUTES"
    out, applied = aql.apply_window(both, "2026-09-18T00:00:00Z", None, question_has_time=True)
    assert out == f"{BODY} START 1 STOP 2" and applied["mode"] == "question_wins"
