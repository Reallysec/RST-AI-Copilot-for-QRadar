# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Every path auth.py exempts must be a route this gateway declares.

The exemption sets were copied from the Elastic sibling and kept its
/api/alerts/ingest, /api/settings/es/test, /api/field-dict and /api/kb/search
long after QRadar had no such routes. A dead entry is harmless only until
someone adds a route with that name and silently inherits the exemption."""
import re
from pathlib import Path

from backend import auth

BACKEND = Path(__file__).resolve().parents[1]
SETS = ("_BYPASS_PATHS", "_LOGIN_EXEMPT_PATHS",
        "_WRITE_EXEMPT_PATHS", "_READ_ONLY_POST_PATHS")


def test_exempt_paths_are_declared_routes():
    src = "".join(p.read_text(encoding="utf-8") for p in BACKEND.rglob("*.py")
                  if "tests" not in p.parts and p.name != "auth.py")
    # @app.post("/x"), @router.get("/x"), @llm_post("/x", ...)
    declared = set(re.findall(r'@\w+(?:\.\w+)?\(\s*"(/[^"]+)"', src))
    dead = {name: sorted(set(getattr(auth, name)) - declared) for name in SETS}
    if (sso := auth._sso()) is not None:
        dead["sso"] = sorted(sso._EXEMPT_PATHS - declared)
    assert not any(dead.values()), dead
