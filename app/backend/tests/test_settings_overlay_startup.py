# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Settings saved in the web UI must be back in effect after a gateway restart."""

import os
import subprocess
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[2]


def test_gateway_start_applies_saved_settings(tmp_path):
    yml = tmp_path / "settings.yml"
    yml.write_text("qradar:\n  url: https://qradar.example.test\n", encoding="utf-8")
    env = {**os.environ, "RST_SETTINGS_FILE": str(yml), "QRADAR_URL": ""}

    out = subprocess.run(
        [sys.executable, "-c", "import os, backend.main; print(os.environ.get('QRADAR_URL', ''))"],
        cwd=APP_DIR, env=env, capture_output=True, text=True, timeout=120,
    )

    assert out.returncode == 0, out.stderr[-2000:]
    assert out.stdout.strip().splitlines()[-1] == "https://qradar.example.test"
