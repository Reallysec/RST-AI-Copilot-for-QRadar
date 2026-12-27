# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Startup must keep trying to create the user table while Postgres boots."""

import asyncio

from backend import main


def test_user_db_init_retries_until_db_is_up(monkeypatch):
    calls = {"init": 0, "invalidate": 0}

    def fake_init():
        calls["init"] += 1
        if calls["init"] < 3:
            raise ConnectionError("postgres still starting")

    monkeypatch.setattr(main.user_db, "init", fake_init)
    monkeypatch.setattr(main.user_db, "invalidate", lambda: calls.__setitem__("invalidate", calls["invalidate"] + 1))
    monkeypatch.setattr(main, "USER_DB_INIT_INTERVAL", 0)

    asyncio.run(main._init_user_db())

    assert calls == {"init": 3, "invalidate": 1}


def test_user_db_init_gives_up_after_the_limit(monkeypatch):
    calls = {"init": 0}

    def always_fail():
        calls["init"] += 1
        raise ConnectionError("down")

    monkeypatch.setattr(main.user_db, "init", always_fail)
    monkeypatch.setattr(main, "USER_DB_INIT_INTERVAL", 0)
    monkeypatch.setattr(main, "USER_DB_INIT_ATTEMPTS", 4)

    asyncio.run(main._init_user_db())

    assert calls["init"] == 4
