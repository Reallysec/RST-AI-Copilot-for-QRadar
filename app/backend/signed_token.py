# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Signature check for what the gateway downloads: release manifests and content
packs.

Wire format: ``base64(json) "." base64(RSA-PSS / SHA-256 over the first part)``.
License tokens use the same format, but ``ee/`` verifies those with its own code
and its own copy of the key.
"""
from __future__ import annotations

import base64
import json
import logging
from typing import Any, Iterable

from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

logger = logging.getLogger("rst.signed_token")

# A release image has the license key and the release key compiled in here
# (_cython_build.embed_public_keys rewrites the next line) and trusts those alone.
# Empty in a source checkout and in the open source build: keys/*.pem count.
EMBEDDED_KEYS: list[bytes] = []  # RELEASE_EMBED_ANCHOR


class SignedTokenError(Exception):
    """The token is malformed, or no trusted key signed it."""


def verify_token(token: str, public_pems: Iterable[bytes]) -> Any:
    """The decoded payload, once any one of the keys verifies the signature."""
    payload_b64, dot, sig_b64 = (token or "").strip().partition(".")
    if not dot or "." in sig_b64:
        raise SignedTokenError("token must be 'base64.base64'")
    try:
        message = payload_b64.encode("ascii")
        sig = base64.b64decode(sig_b64)
    except ValueError as e:
        raise SignedTokenError(f"token is not base64: {e}") from e
    for pem in public_pems:
        # One bad key in a rotation list must not block the others.
        try:
            key = serialization.load_pem_public_key(pem)
        except (ValueError, UnsupportedAlgorithm):
            key = None
        if not isinstance(key, rsa.RSAPublicKey):
            logger.warning("skipping unusable public key")
            continue
        try:
            # AUTO: signers differ in salt length (local files use the maximum,
            # KMS backends the hash length).
            key.verify(sig, message,
                       padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.AUTO),
                       hashes.SHA256())
        except InvalidSignature:
            continue
        try:
            return json.loads(base64.b64decode(payload_b64))
        except ValueError as e:
            raise SignedTokenError(f"payload is not valid JSON: {e}") from e
    raise SignedTokenError("RSA-PSS signature verification failed")
