# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Shared test fixtures."""
import os

import pytest

# 网关每天去 GitHub Releases 查一次新版本和内容包（所有版本都查）。lifespan 起的
# 心跳循环在测试里也会跑到那一步 —— 指到本机一个没人监听的端口，立刻失败，不出网。
os.environ.setdefault("RST_UPDATE_URL", "http://127.0.0.1:9")
# main.py overlays settings.yml onto the environment at import; keep a developer's
# app/settings.yml out of the suite.
os.environ.setdefault(
    "RST_SETTINGS_FILE",
    os.path.join(os.environ.get("TMPDIR") or os.environ.get("TEMP") or "/tmp", "rst-test-settings.yml"),
)


@pytest.fixture(autouse=True)
def enterprise_entitled(monkeypatch):
    """The suite runs unactivated, which is the open source edition. Entitle the
    Enterprise features by default so their routes can be exercised; tests about
    the gates themselves patch this back."""
    from backend import feature_unlock, license_state
    # ee/ asks its own module, the core asks license_state.
    for module in filter(None, (license_state, feature_unlock.load_ee("licensing"))):
        monkeypatch.setattr(module, "premium_entitled", lambda feature: True)
        monkeypatch.setattr(module, "is_licensed", lambda: True)
