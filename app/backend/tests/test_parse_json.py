# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""parse_json: what models get wrong must not cost the whole answer."""
import pytest

from backend.llm import parse_json


@pytest.mark.parametrize("raw,expected", [
    (r'{"s": "opened \\fs01\finance\payroll.xlsx", "ok": false}', r"opened \\fs01\finance\payroll.xlsx"),
    (r'{"s": "ran C:\Windows\temp\a.exe\nthen \"quit\"", "ok": false}', 'ran C:\\Windows\\temp\\a.exe\nthen "quit"'),
    (r'{"s": "CORP\jdoe 登录", "ok": false}', r"CORP\jdoe 登录"),
    (r'{"s": "\\nas01\payroll\\", "ok": false}', r"\\nas01\payroll" + "\\\\"),
    (r'{"s": "C:\users\x", "ok": false}', r"C:\users\x"),
])
def test_unescaped_windows_paths(raw, expected):
    assert parse_json(raw) == {"s": expected, "ok": False}


def test_correctly_escaped_strings_next_to_a_bad_one_are_untouched():
    raw = r'{"bad": "D:\payroll", "good": "\\\\fs01\\share\tx\u4e2d", "list": ["a\\b"]}'
    assert parse_json(raw) == {"bad": r"D:\payroll", "good": "\\\\fs01\\share\tx中", "list": [r"a\b"]}


def test_valid_json_is_never_rewritten():
    assert parse_json(r'{"s": "a\tb\\c"}') == {"s": "a\tb\\c"}


@pytest.mark.parametrize("raw", [
    '```json\n{"p": "D:\\payroll", "x": {"y": 1}\n```',       # fenced, last brace missing
    '结论：{"p": "D:\\payroll", "x": {"y": 1}} 以上。',
])
def test_bad_backslash_on_top_of_another_defect(raw):
    assert parse_json(raw) == {"p": r"D:\payroll", "x": {"y": 1}}


def test_text_after_a_complete_object():
    assert parse_json('{"a": {"b": 1}}\n{"a": ') == {"a": {"b": 1}}
    assert parse_json('{"a": 1} 说明 }') == {"a": 1}


def test_hopeless_output_is_still_an_error():
    with pytest.raises(ValueError):
        parse_json(r"no json here \p")
    with pytest.raises(ValueError):
        parse_json(r'["D:\payroll"]')  # not an object: the caller's retry must run
