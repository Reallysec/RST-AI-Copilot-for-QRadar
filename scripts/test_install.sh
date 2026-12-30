#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
# Tests for install.sh's download path (--download-only; no docker, no network).
# GitHub Releases is replaced by a local file:// tree in the same layout
# (<base>/download/v<version>/<file>) through RST_RELEASES_URL.
# Run: bash scripts/test_install.sh
set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
SCRIPT="$HERE/install.sh"
PASS=0; FAIL=0
ok()  { echo "PASS: $1"; PASS=$((PASS+1)); }
bad() { echo "FAIL: $1"; FAIL=$((FAIL+1)); }

T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
# The fixtures use small version numbers; only the legacy-name test sits before the cutoff.
export RST_LEGACY_STEM_BEFORE=1.0.0
mk() {  # version
  local d="$T/rel/download/v$1" a="RST-AI-Copilot-for-QRadar-$1.tar.gz"
  mkdir -p "$d"; echo "bundle $1" > "$d/$a"
  (cd "$d" && sha256sum "$a" > "$a.sha256")
}
mk 1.0.0; mk 1.0.1
root="$(cd "$T/rel" && (pwd -W 2>/dev/null || pwd))"   # Git Bash curl wants D:/..., Linux /tmp/...
REL="file:///${root#/}"

run() {  # workdir, args... -> output in $out, status in $rc
  local w="$1"; shift; mkdir -p "$w"
  out="$(cd "$w" && "$@" 2>&1)"; rc=$?
}

run "$T/w1" env RST_RELEASES_URL="$REL" bash "$SCRIPT" --version 1.0.1 --download-only
[ "$rc" = 0 ] && [ -f "$T/w1/RST-AI-Copilot-for-QRadar-1.0.1.tar.gz" ] && [ -f "$T/w1/RST-AI-Copilot-for-QRadar-1.0.1.tar.gz.sha256" ] \
  && ok "--version downloads and verifies the archive" || bad "--version ($out)"

run "$T/w2" env RST_RELEASES_URL="$REL" bash "$SCRIPT" --version v1.0.0 --download-only
[ "$rc" = 0 ] && [ -f "$T/w2/RST-AI-Copilot-for-QRadar-1.0.0.tar.gz" ] \
  && ok "--version accepts a leading v" || bad "--version v ($out)"

run "$T/w3" env RST_RELEASES_URL="$REL" bash "$SCRIPT" --version 9.9.9 --download-only
[ "$rc" != 0 ] && ! ls "$T/w3"/* >/dev/null 2>&1 \
  && ok "unknown version fails and leaves nothing" || bad "unknown version ($out)"

run "$T/w4" env RST_RELEASES_URL="$REL" bash "$SCRIPT" --download-only
[ "$rc" != 0 ] && echo "$out" | grep -q 'cannot resolve the latest release' \
  && ok "unresolvable latest fails with a message" || bad "latest ($out)"

echo tampered >> "$T/rel/download/v1.0.1/RST-AI-Copilot-for-QRadar-1.0.1.tar.gz"
run "$T/w5" env RST_RELEASES_URL="$REL" bash "$SCRIPT" --version 1.0.1 --download-only
[ "$rc" != 0 ] && ! [ -f "$T/w5/RST-AI-Copilot-for-QRadar-1.0.1.tar.gz" ] \
  && ok "checksum mismatch fails and leaves no archive" || bad "checksum ($out)"

# A release from before the rename (here: before the 1.0.0 cutoff): its GitHub asset carries the new
# name, but the archive still unpacks into the old directory, so the hint names that one.
mk 0.9.0
run "$T/w8" env RST_RELEASES_URL="$REL" bash "$SCRIPT" --version 0.9.0 --download-only
[ "$rc" = 0 ] && [ -f "$T/w8/RST-AI-Copilot-for-QRadar-0.9.0.tar.gz" ] && echo "$out" | grep -q 'cd RST-Qradar-AI-Copilot-0.9.0 ' \
  && ok "pre-rename version: new archive name downloaded, old unpack directory named" || bad "legacy unpack directory ($out)"

run "$T/w6" bash "$SCRIPT" --edition commercial --download-only
[ "$rc" = 2 ] && echo "$out" | grep -q 'unknown option: --edition' \
  && ok "--edition is gone (one bundle, the license decides)" || bad "--edition ($out)"

# Full install path with docker/root stubbed: the bundle's deploy.sh just records its args
# and stdin, so this checks --site reaches deploy.sh and nothing waits on a terminal.
mkb() {  # version: a real archive whose deploy.sh prints what it was given
  local d="$T/rel/download/v$1" a="RST-AI-Copilot-for-QRadar-$1.tar.gz" s="$T/src/RST-AI-Copilot-for-QRadar-$1"
  mkdir -p "$d" "$s"
  printf '#!/usr/bin/env bash\necho "DEPLOY_ARGS=[$*]"\n[ -t 0 ] && echo STDIN_TTY || echo STDIN_NOT_TTY\n' > "$s/deploy.sh"
  tar czf "$d/$a" -C "$T/src" "RST-AI-Copilot-for-QRadar-$1"
  (cd "$d" && sha256sum "$a" > "$a.sha256")
}
mkb 2.0.0
STUB="$T/stub"; mkdir -p "$STUB"
printf '#!/bin/sh\necho 0\n' > "$STUB/id"
printf '#!/bin/sh\necho Linux\n' > "$STUB/uname"
printf '#!/bin/sh\nexit 0\n' > "$STUB/docker"
chmod +x "$STUB"/*

run "$T/w7" env PATH="$STUB:$PATH" RST_RELEASES_URL="$REL" bash "$SCRIPT" --version 2.0.0 --dir "$T/inst7" --site "copilot.corp.local 10.0.0.5" </dev/null
[ "$rc" = 0 ] && echo "$out" | grep -qF 'DEPLOY_ARGS=[--site copilot.corp.local 10.0.0.5]' \
  && ok "--site is passed through to deploy.sh" || bad "--site passthrough ($out)"
echo "$out" | grep -q STDIN_NOT_TTY && ! echo "$out" | grep -q '/dev/tty' \
  && ok "runs without a terminal (no /dev/tty)" || bad "no-tty install ($out)"

run "$T/w8" env PATH="$STUB:$PATH" RST_RELEASES_URL="$REL" bash "$SCRIPT" --version 2.0.0 --dir "$T/inst8" </dev/null
[ "$rc" = 0 ] && echo "$out" | grep -qF 'DEPLOY_ARGS=[]' \
  && ok "no --site: deploy.sh gets no arguments" || bad "no --site ($out)"

grep -qE 'GH_TOKEN|-Community|COS|--mirror' "$SCRIPT" \
  && bad "install.sh still references a token, the Community repo or a mirror" || ok "GitHub public repo only"

echo "---"; echo "PASS=$PASS FAIL=$FAIL"
[ "$FAIL" = 0 ]
