# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Loader for the four AI engines' cores (triage, investigation, detection
rules, platform ops), and for the Enterprise modules in ``ee/``.

Each engine core lives in ``premium/`` and is imported on first use. They used
to be licensed (Professional); since the Professional tier was folded into the
open source edition they load unconditionally.

The Enterprise features (``license_state.ENTERPRISE_FEATURES``) live in ``ee/``
and check the license themselves: a route that reaches one without the
entitlement gets :class:`FeatureLocked`, which main.py answers with a 403.
"""
from __future__ import annotations

import importlib
import importlib.util
from types import ModuleType


class FeatureLocked(Exception):
    """The license does not include this Enterprise feature; main.py answers 403."""


# feature id -> engine module under backend.premium
_FEATURES = {
    "detection_rule_copilot": "detection_rule_core",
    "alert_triage": "alert_triage_core",
    "alert_investigation": "alert_investigation_core",
    "platform_ops_copilot": "platform_ops_core",
}


def _find_ee() -> bool:
    # origin is None for a namespace package, i.e. a leftover directory with no
    # __init__ (an ``ee/__pycache__`` after the sources were removed).
    spec = importlib.util.find_spec(f"{__package__}.ee")
    return spec is not None and spec.origin is not None


# The open source tree has no ``ee/``. Settled once per process: the entitlement
# check reads it on every request.
EE_INSTALLED = _find_ee()


def load_ee(module: str) -> ModuleType | None:
    """``backend.ee.<module>``, or None in the open source build.

    Only the whole package may be missing. A module missing or failing to import
    inside an installed ``ee/`` is a broken build and raises."""
    if not EE_INSTALLED:
        return None
    return importlib.import_module(f"{__package__}.ee.{module}")


def load_premium(feature: str) -> dict:
    """The engine's namespace."""
    return vars(importlib.import_module(f"{__package__}.premium.{_FEATURES[feature]}"))
