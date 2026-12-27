# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Cython compile step — runs ONLY inside the Docker image build.

Compiles the Enterprise modules (``ee/``, licensing included) and the core
modules that load them into native ``.so`` extensions, then deletes the plaintext
``.py`` source. The shipped image therefore cannot have its license check patched
out without native-binary reverse engineering.

The source tree under ``app/`` stays plaintext Python: local development,
the eval suite and the Playwright E2E suite all run against the readable
source. Only the Docker image is obfuscated.

Invoked by the Dockerfile's ``compiler`` stage:

    python backend/_cython_build.py

Requires Cython, setuptools and a C toolchain — all build-time only (see
app/requirements-build.txt). See docs/SECURITY.md for the threat model and
the boundary of what this does and does not protect.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

from setuptools import Extension, setup
from Cython.Build import cythonize

HERE = Path(__file__).resolve().parent

# Modules compiled to native .so. main.py is included on purpose: it decides
# which Enterprise routes check the license, so as plaintext one edited line
# would disable that.
TARGETS = [
    "main.py",
    "license_state.py",
    "heartbeat.py",
    # Signature check and trust anchor for updates and content packs.
    "signed_token.py",
    # The engines, their loader, and the modules holding the edition checks.
    "feature_unlock.py",
    "auth.py",
    "llm_router.py",
    "premium/alert_investigation_core.py",
    "premium/alert_triage_core.py",
    "premium/detection_rule_core.py",
    "premium/platform_ops_core.py",
    # Every Enterprise module, licensing and its SDK included; none in a tree
    # without ee/ (open source build).
    *sorted(p.relative_to(HERE).as_posix() for p in HERE.glob("ee/*.py")
            if p.name != "__init__.py"),
]


def _ext_name(t: str) -> str:
    """"premium/x.py" -> "premium.x", so --inplace drops the .so in premium/."""
    return Path(t).with_suffix("").as_posix().replace("/", ".")

# binding=True is REQUIRED: FastAPI introspects route-handler signatures
# (inspect.signature + annotations) to build request models. Cython's
# non-binding functions are not introspectable, so FastAPI would fail to
# wire up the routes. language_level=3 refuses Python-2 idioms.
# annotation_typing=False: by default Cython enforces builtin annotations and
# accepts the exact type only. output_lang.t() returns a str subclass, so a
# compiled ``-> str`` returning it raised "Expected str, got Text", in the image
# but never in the tests (plain Python). Up to 1.1.22 that broke every read of
# the license state once it carried a translated error.
COMPILER_DIRECTIVES = {
    "language_level": "3",
    "binding": True,
    "always_allow_keywords": True,
    "embedsignature": False,
    "annotation_typing": False,
}


APP_ID = "rst_qradar_ai_copilot"
LICENSE_ANCHOR = "TRUSTED_PUBLIC_KEYS: dict[str, list[PemInput]] = {}  # RSTLIC_EMBED_ANCHOR"
RELEASE_ANCHOR = "EMBEDDED_KEYS: list[bytes] = []  # RELEASE_EMBED_ANCHOR"


def _read_public_pem(name: str) -> str:
    path = HERE.parent / "keys" / name
    pem = path.read_text(encoding="ascii").strip() if path.is_file() else ""
    if not pem.startswith("-----BEGIN PUBLIC KEY-----"):
        print(f"FAIL: keys/{name} is missing or not a PEM public key", file=sys.stderr)
        raise SystemExit(2)
    return pem + "\n"


def _embed(name: str, anchor: str, line: str) -> None:
    src = HERE / name
    text = src.read_text(encoding="utf-8")
    if text.count(anchor) != 1:
        print(f"FAIL: embed anchor not found in {name}", file=sys.stderr)
        raise SystemExit(2)
    src.write_text(text.replace(anchor, line), encoding="utf-8")


def embed_public_keys() -> None:
    """Bake the public keys in before compiling, so the shipped image trusts those
    only (the PEM files on disk are then ignored). Updates and content packs accept
    the license key (it signed them up to 1.1.22) and the release key; licenses
    accept the license key alone. The sources are deleted after compiling, so the
    edit never reaches git."""
    license_pem, release_pem = _read_public_pem("license_public.pem"), _read_public_pem("release_public.pem")
    keys = [license_pem.encode("ascii"), release_pem.encode("ascii")]
    _embed("signed_token.py", RELEASE_ANCHOR, f"EMBEDDED_KEYS: list[bytes] = {keys!r}")
    if (HERE / "ee").is_dir():
        _embed("ee/rstlic_trusted_keys.py", LICENSE_ANCHOR,
               f"TRUSTED_PUBLIC_KEYS: dict[str, list[PemInput]] = { {APP_ID: [license_pem]}!r}")


def main() -> None:
    # build_ext --inplace drops each <module>.<abi>.so next to its source,
    # which means "in the current working directory" for loose (non-package)
    # files — so run from the backend/ directory.
    os.chdir(HERE)
    os.environ.setdefault("SETUPTOOLS_USE_DISTUTILS", "stdlib")

    missing = [t for t in TARGETS if not (HERE / t).is_file()]
    if missing:
        print(f"FAIL: target source(s) not found: {missing}", file=sys.stderr)
        raise SystemExit(2)

    embed_public_keys()

    sys.argv = [sys.argv[0], "build_ext", "--inplace"]
    # Bare-stem Extension names ("main", not "backend.main"). backend/ has an
    # __init__.py, so passing plain paths would make Cython auto-name each
    # extension "backend.<stem>" — and `build_ext --inplace` would then drop
    # the .so into a nested backend/backend/ directory. A bare name keeps
    # --inplace placing each .so directly next to its source. The runtime
    # dotted name (backend.<stem>) is assigned by the import system, so the
    # relative imports inside the compiled modules still resolve correctly.
    extensions = [Extension(_ext_name(t), [str(HERE / t)]) for t in TARGETS]
    setup(
        name="rst_copilot_obfuscated",
        ext_modules=cythonize(
            extensions,
            compiler_directives=COMPILER_DIRECTIVES,
            quiet=False,
            nthreads=0,
        ),
        script_args=sys.argv[1:],
    )

    # Confirm every target produced a .so BEFORE deleting any source — a
    # failed compile must leave the tree intact so the build fails loudly.
    produced: list[str] = []
    for t in TARGETS:
        stem = Path(t).stem
        sos = sorted((HERE / t).parent.glob(f"{stem}*.so"))
        if not sos:
            print(f"FAIL: Cython produced no .so for {t}", file=sys.stderr)
            raise SystemExit(2)
        produced.extend(p.name for p in sos)

    # Strip the plaintext source and the Cython .c intermediate of every
    # compiled module — defence-in-depth: ship exactly one artefact.
    for t in TARGETS:
        (HERE / t).unlink(missing_ok=True)
        (HERE / t).with_suffix(".c").unlink(missing_ok=True)

    build_dir = HERE / "build"
    if build_dir.is_dir():
        shutil.rmtree(build_dir)
    for egg_info in HERE.glob("*.egg-info"):
        shutil.rmtree(egg_info, ignore_errors=True)

    print(f"[cython-build] compiled + stripped {len(TARGETS)} module(s):")
    for name in produced:
        print(f"  - {name}")

    # The build script itself is build-time only — don't ship it in the image.
    (HERE / "_cython_build.py").unlink(missing_ok=True)


if __name__ == "__main__":
    main()
