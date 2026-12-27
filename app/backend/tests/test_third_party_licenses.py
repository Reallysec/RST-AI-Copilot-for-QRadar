# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Guard: no strong-copyleft or source-available component ships in the product.

The official image carries the AGPL core together with the Enterprise modules, which
are licensed only under the commercial license (LICENSE-COMMERCIAL.md). A GPL / AGPL /
SSPL dependency would put those modules under its terms too, and BUSL / Commons
Clause / non-commercial licenses forbid selling it. THIRD-PARTY-NOTICES.md is
generated from the real image (scripts/build_notices.py), so scanning its
tables catches a new dependency the moment the notices are regenerated.
LGPL (psycopg, used unmodified as a separate package) and MPL are fine.
"""
import pathlib
import re

NOTICES = pathlib.Path(__file__).resolve().parents[3] / "THIRD-PARTY-NOTICES.md"
FORBIDDEN = re.compile(r"(?<![L])\b(A?GPL|SSPL|BUSL|Commons Clause|CC-BY-NC|Elastic License)", re.I)


def _table_licenses():
    header = None
    for line in NOTICES.read_text(encoding="utf-8").splitlines():
        if not line.startswith("|"):
            header = None
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if header is None:
            header = cells
            continue
        if set(line) <= set("|- "):
            continue
        if "License" in header:
            yield cells[0], cells[header.index("License")]


def test_notices_list_licenses():
    rows = list(_table_licenses())
    assert len(rows) > 50, "THIRD-PARTY-NOTICES.md tables not found or empty"


def test_no_copyleft_or_source_available_components():
    bad = [f"{name}: {lic}" for name, lic in _table_licenses() if FORBIDDEN.search(lic)]
    assert not bad, "license not allowed in a commercially sold product: " + "; ".join(bad)
