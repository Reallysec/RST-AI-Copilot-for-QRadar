# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""在线更新检查：所有版本都直接问 GitHub Releases，不经过许可服务器。

release_store.latest_offer / latest_content_token 负责取数据；这里钉住
license_state 这一层：什么时候问、失败时怎么收、离线激活的机器不出网、
心跳循环里每天只问一次、内容包新了才装，以及验签失败要当入侵信号上报。
"""
from __future__ import annotations

import asyncio
import base64
import json
import sys
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

_APP = Path(__file__).resolve().parent.parent.parent  # .../app
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

from backend import content_store  # noqa: E402
from backend import license_state as ls  # noqa: E402
from backend import release_store  # noqa: E402

STALE = {"version": "1.1.27", "manifest_url": "https://x/stale", "artifacts": []}
FRESH = {"version": "9.9.9", "manifest_url": "https://x/fresh", "artifacts": []}
_REAL_LATEST_CONTENT_TOKEN = release_store.latest_content_token


@pytest.fixture(autouse=True)
def _setup(monkeypatch, tmp_path):
    monkeypatch.setattr(ls, "is_offline", lambda: False)
    monkeypatch.setattr(ls, "_available_release", STALE)
    monkeypatch.setattr(ls, "_release_checked_at", None)
    monkeypatch.setattr(ls, "_release_attempted", None)
    monkeypatch.setattr(release_store, "latest_content_token", lambda: None)
    monkeypatch.setenv("RST_CONTENT_DIR", str(tmp_path / "content"))
    content_store.reload()
    yield
    content_store.reload()


# ── releases ──

def test_download_click_checks_github_now(monkeypatch):
    monkeypatch.setattr(release_store, "latest_offer", lambda: FRESH)
    assert asyncio.run(ls.check_for_update()) == FRESH
    assert ls.release_checked()


def test_licensed_and_community_use_the_same_check(monkeypatch):
    for license_id in (None, "LIC-TEST"):
        monkeypatch.setattr(ls, "get_license_id", lambda lid=license_id: lid)
        monkeypatch.setattr(ls, "_available_release", STALE)
        monkeypatch.setattr(release_store, "latest_offer", lambda: FRESH)
        assert asyncio.run(ls.check_for_update()) == FRESH


def test_up_to_date_clears_the_offer(monkeypatch):
    monkeypatch.setattr(release_store, "latest_offer", lambda: None)
    assert asyncio.run(ls.check_for_update()) is None


def test_offline_install_does_not_phone_out(monkeypatch):
    monkeypatch.setattr(ls, "is_offline", lambda: True)

    def boom():
        raise AssertionError("offline-activated installs must not reach GitHub")

    monkeypatch.setattr(release_store, "latest_offer", boom)
    monkeypatch.setattr(release_store, "latest_content_token", boom)
    assert asyncio.run(ls.check_for_update()) == STALE


def test_failure_is_quiet_keeps_the_offer_and_is_throttled(monkeypatch):
    calls = []

    def boom():
        calls.append(1)
        raise OSError("no route to host")  # air-gapped host, or the tag is not signed yet

    monkeypatch.setattr(release_store, "latest_offer", boom)
    assert asyncio.run(ls.check_for_update(max_age_seconds=86400)) == STALE
    # The heartbeat loop ticks every 5 minutes while unactivated; GitHub is asked once a day.
    assert asyncio.run(ls.check_for_update(max_age_seconds=86400)) == STALE
    assert len(calls) == 1
    assert not ls.release_checked()


def test_bad_release_signature_is_reported(monkeypatch):
    reported = []

    def forged():
        raise release_store.ManifestVerifyError("manifest signature/verify failed")

    monkeypatch.setattr(release_store, "latest_offer", forged)
    monkeypatch.setattr(ls, "report_release_verify_failed", lambda reason: reported.append(reason))
    assert asyncio.run(ls.check_for_update()) == STALE
    assert reported and "signature" in reported[0]


# ── content packs (the 'content' prerelease) ──

def _key_pair(tmp_path, monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub = tmp_path / "content_pub.pem"
    pub.write_bytes(key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    monkeypatch.setenv("RST_CONTENT_PUBLIC_KEY_PATH", str(pub))
    monkeypatch.delenv("RST_CONTENT_PUBLIC_KEY", raising=False)
    return key


def _pack(priv, version, body="GitHub prompt"):
    pack = {"app_id": "rst_qradar_ai_copilot", "pack_version": version, "created_at": "",
            "assets": {"prompt.explain.system": {"kind": "prompt", "body": body}}}
    pj = json.dumps(pack, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    pb = base64.b64encode(pj.encode()).decode()
    sig = priv.sign(pb.encode(), padding.PSS(mgf=padding.MGF1(hashes.SHA256()),
                    salt_length=padding.PSS.MAX_LENGTH), hashes.SHA256())
    return pb + "." + base64.b64encode(sig).decode()


@pytest.fixture
def no_release(monkeypatch):
    monkeypatch.setattr(release_store, "latest_offer", lambda: None)


def test_new_content_pack_is_applied(tmp_path, monkeypatch, no_release):
    priv = _key_pair(tmp_path, monkeypatch)
    token = _pack(priv, "2026-10-01.1")
    monkeypatch.setattr(release_store, "latest_content_token", lambda: token)
    asyncio.run(ls.check_for_update())
    st = content_store.status()
    assert st["active_version"] == "2026-10-01.1"
    assert st["source"] == "github" and st["applied_by"] is None
    assert st["auto_apply"] is True
    assert content_store.get("prompt.explain.system", "default") == "GitHub prompt"


def test_auto_apply_off_skips_fetch_and_apply(tmp_path, monkeypatch, no_release):
    monkeypatch.setenv("RST_CONTENT_AUTO_APPLY", "off")
    fetched = []
    monkeypatch.setattr(release_store, "latest_content_token", lambda: fetched.append(1))
    monkeypatch.setattr(content_store, "apply", lambda *a, **k: pytest.fail("applied"))
    asyncio.run(ls.check_for_update())
    assert fetched == []
    assert content_store.status()["auto_apply"] is False


def test_same_content_pack_is_a_no_op(tmp_path, monkeypatch, no_release):
    priv = _key_pair(tmp_path, monkeypatch)
    token = _pack(priv, "2026-10-01.1")
    content_store.apply(token, actor="admin", source="offline")
    applied = []
    monkeypatch.setattr(content_store, "apply", lambda *a, **k: applied.append(1))
    monkeypatch.setattr(release_store, "latest_content_token", lambda: token)
    asyncio.run(ls.check_for_update())
    assert applied == []
    assert content_store.status()["source"] == "offline"


def test_no_content_release_is_a_no_op(tmp_path, monkeypatch, no_release):
    import httpx
    _key_pair(tmp_path, monkeypatch)
    # The real fetcher against a 404 (no 'content' prerelease yet).
    monkeypatch.setattr(release_store, "latest_content_token", _REAL_LATEST_CONTENT_TOKEN)
    monkeypatch.setattr(httpx, "get", lambda url, **kw: httpx.Response(
        404, request=httpx.Request("GET", url)))
    reported = []
    monkeypatch.setattr(ls, "report_release_verify_failed", lambda reason: reported.append(reason))
    asyncio.run(ls.check_for_update())
    assert content_store.status()["active_version"] is None
    assert reported == []


def test_forged_content_pack_is_rejected_and_reported(tmp_path, monkeypatch, no_release):
    _key_pair(tmp_path, monkeypatch)
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setattr(release_store, "latest_content_token",
                        lambda: _pack(other, "2026-10-01.1"))
    reported = []
    monkeypatch.setattr(ls, "report_release_verify_failed", lambda reason: reported.append(reason))
    asyncio.run(ls.check_for_update())
    assert content_store.status()["active_version"] is None
    assert len(reported) == 1 and "content pack" in reported[0] and "signature" in reported[0]


def test_content_fetch_failure_is_quiet(tmp_path, monkeypatch, no_release):
    def boom():
        raise OSError("no route to host")

    monkeypatch.setattr(release_store, "latest_content_token", boom)
    reported = []
    monkeypatch.setattr(ls, "report_release_verify_failed", lambda reason: reported.append(reason))
    asyncio.run(ls.check_for_update())
    assert content_store.status()["active_version"] is None
    assert reported == []


@pytest.mark.parametrize("value", ["0", "false", "off", "NO"])
def test_update_check_switch_stops_every_request(monkeypatch, value):
    """RST_UPDATE_CHECK=0：程序版本和内容包都不问，心跳循环和手动入口一样。"""
    called = []
    monkeypatch.setattr(release_store, "latest_offer", lambda: called.append("release"))
    monkeypatch.setattr(release_store, "latest_content_token", lambda: called.append("content"))
    monkeypatch.setenv("RST_UPDATE_CHECK", value)
    asyncio.run(ls.check_for_update())
    asyncio.run(ls.check_for_update(max_age_seconds=86400))
    assert called == []
    assert not ls.release_checked()


@pytest.mark.parametrize("value", ["", "1", "true"])
def test_update_check_is_on_by_default(monkeypatch, value):
    monkeypatch.setenv("RST_UPDATE_CHECK", value)
    assert ls.update_check_enabled()


def test_release_endpoints_say_the_check_is_off(monkeypatch):
    from backend import main

    monkeypatch.setattr(main, "require_admin", lambda request: None)
    monkeypatch.setenv("RST_UPDATE_CHECK", "0")
    assert asyncio.run(main.release_status_endpoint(None))["check_disabled"] is True
    with pytest.raises(main.ApiError) as e:
        asyncio.run(main.release_download_endpoint(None))
    assert e.value.status_code == 409
    monkeypatch.setenv("RST_UPDATE_CHECK", "1")
    assert asyncio.run(main.release_status_endpoint(None))["check_disabled"] is False


def test_a_release_image_trusts_the_embedded_keys_only(monkeypatch):
    from backend import signed_token
    monkeypatch.setenv("RST_CONTENT_PUBLIC_KEY", "-----BEGIN PUBLIC KEY-----swapped")
    monkeypatch.setattr(signed_token, "EMBEDDED_KEYS", [b"vendor", b"release"])
    assert content_store._public_pems() == [b"vendor", b"release"]


@pytest.mark.parametrize("token", ["", "abc", "a.b.c", "é.AAAA", "AAAA.!", "AAAA.AAAA"])
def test_malformed_tokens_are_refused(token):
    from backend import signed_token
    with pytest.raises(signed_token.SignedTokenError):
        signed_token.verify_token(token, content_store._public_pems())
