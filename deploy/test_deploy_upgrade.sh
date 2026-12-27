#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
# Tests for deploy.sh's offline-upgrade steps: the release notes it prints before
# changing anything, and the update-history record it writes. Sources deploy.sh's
# functions (everything above its main section); no docker needed.
# Run: bash deploy/test_deploy_upgrade.sh
set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
PASS=0; FAIL=0
ok()  { echo "PASS: $1"; PASS=$((PASS+1)); }
bad() { echo "FAIL: $1"; FAIL=$((FAIL+1)); }

FNS="$(mktemp)"
sed '/^# ───────────────────────────── main/,$d' "$HERE/../deploy.sh" > "$FNS"

sandbox() { # sandbox <running tag> <bundle version>
  local d; d="$(mktemp -d)"
  mkdir -p "$d/docs"
  cat > "$d/docs/RELEASE-NOTES.md" <<'EOF'
# Release Notes

---

## 1.3.0 — 2026-12-26

### Before you upgrade

Replace rst-update.sh first.

### Fixes

Fixed C.

<!-- zh -->

### 升级前请注意

先替换 rst-update.sh。

### 修复

修复了 C。

---

## 1.2.0 — 2026-12-20

Fixed B.

<!-- zh -->

修复了 B。

---

## 1.1.0 — 2026-12-10

Fixed A.

<!-- zh -->

修复了 A。
EOF
  [ -z "$1" ] || printf 'GATEWAY_IMAGE_TAG=%s\n' "$1" > "$d/.env"
  printf '    image: rst-ai-copilot-for-qradar-gateway:${GATEWAY_IMAGE_TAG:-%s}\n' "$2" > "$d/docker-compose.prod.yml"
  echo "$d"
}

# docker stub: the running gateway service of the compose file in use runs the
# tag in <dir>/running; nothing there = not running. compose.log records which
# compose file was asked.
STUB="$(mktemp -d)"
cat > "$STUB/docker" <<'EOF'
#!/usr/bin/env bash
if [ "$1" = compose ]; then
  echo "$3" >> compose.log
  [ -s running ] && echo cid-gateway
  exit 0
fi
[ "$1" = inspect ] && [ "${4:-}" = cid-gateway ] && [ -s running ] \
  && { echo "rst-ai-copilot-for-qradar-gateway:$(cat running)"; exit 0; }
exit 1
EOF
chmod +x "$STUB/docker"

in_box() { # in_box <dir> <commands>
  (cd "$1" && PATH="$STUB:$PATH" bash -c ". '$FNS'; $2" </dev/null 2>&1)
}

# --- 1. every skipped version, newest first, "before you upgrade" on top ------
d="$(sandbox 1.1.0 1.3.0)"
out="$(in_box "$d" upgrade_prompt)"
b="$(printf '%s\n' "$out" | grep -n '升级前请注意' | head -1 | cut -d: -f1)"
v3="$(printf '%s\n' "$out" | grep -n '── 1.3.0 ──' | cut -d: -f1)"
v2="$(printf '%s\n' "$out" | grep -n '── 1.2.0 ──' | cut -d: -f1)"
if [ -n "$b" ] && [ -n "$v3" ] && [ -n "$v2" ] && [ "$b" -lt "$v3" ] && [ "$v3" -lt "$v2" ] \
   && printf '%s' "$out" | grep -q '修复了 B' && ! printf '%s' "$out" | grep -q '修复了 A' \
   && [ "$(printf '%s\n' "$out" | grep -c '先替换 rst-update.sh')" -eq 1 ]; then
  ok "notes: 1.2.0 and 1.3.0 shown, 1.1.0 not, before-you-upgrade once and on top"
else
  bad "notes: wrong selection or order"; printf '%s\n' "$out"
fi

# --- 2. the upgrade is recorded: start, then end with the result ---------------
d="$(sandbox 1.1.0 1.3.0)"
echo 1.3.0 > "$d/running"
in_box "$d" 'upgrade_prompt >/dev/null; set_env_var GATEWAY_IMAGE_TAG 1.3.0; hist_end success' >/dev/null
H="$d/update-history/history.jsonl"
if [ "$(wc -l < "$H" 2>/dev/null)" = 2 ] \
   && head -1 "$H" | grep -q '"event":"start","from":"1.1.0","to":"1.3.0","method":"installer"' \
   && tail -1 "$H" | grep -q '"result":"success","current":"1.3.0"'; then
  ok "history: installer upgrade recorded"
else
  bad "history: record wrong: $(cat "$H" 2>/dev/null)"
fi

# --- 3. a run that dies midway is recorded as failed, no rollback --------------
d="$(sandbox 1.1.0 1.3.0)"
echo 1.1.0 > "$d/running"
# .env already names the new version (start_stack writes it before compose up);
# the record must say what the container runs, not what .env says.
in_box "$d" 'trap on_exit EXIT; upgrade_prompt >/dev/null; set_env_var GATEWAY_IMAGE_TAG 1.3.0; fail boom' >/dev/null
tail -1 "$d/update-history/history.jsonl" 2>/dev/null | grep -q '"result":"failed","current":"1.1.0","reason":"deploy.sh 中途退出(exit 1);不会自动回滚"' \
  && ok "history: failure recorded, still 1.1.0" || bad "history: failure not recorded"

# --- 4. fresh install and a plain re-run record nothing ------------------------
d="$(sandbox '' 1.3.0)"
in_box "$d" upgrade_prompt >/dev/null
e="$(sandbox 1.3.0 1.3.0)"
in_box "$e" upgrade_prompt >/dev/null
[ ! -f "$d/update-history/history.jsonl" ] && [ ! -f "$e/update-history/history.jsonl" ] \
  && ok "history: nothing for a fresh install or a same-version re-run" || bad "history: spurious record"

# --- 5. no notes file: says so and goes on ------------------------------------
d="$(sandbox 1.1.0 1.3.0)"; rm "$d/docs/RELEASE-NOTES.md"
out="$(in_box "$d" 'upgrade_prompt; echo "went on"')"
printf '%s' "$out" | grep -q '没有取到更新说明' && printf '%s' "$out" | grep -q 'went on' \
  && ok "notes: missing file reported, upgrade not blocked" || bad "notes: missing-file path wrong"

# --- 6. stack came up on the old image: not a successful upgrade --------------
d="$(sandbox 1.1.0 1.3.0)"
echo 1.1.0 > "$d/running"
in_box "$d" 'upgrade_prompt >/dev/null; healthy=1
  now_tag="$(running_gateway_tag)"
  if [ "$now_tag" != "$HIST_TO" ]; then hist_end failed "still $now_tag"; else hist_end success; fi' >/dev/null
tail -1 "$d/update-history/history.jsonl" | grep -q '"result":"failed","current":"1.1.0"' \
  && ok "history: old image still running is a failure" || bad "history: old image recorded as success"
grep -q 'now_tag" != "$HIST_TO"' "$HERE/../deploy.sh" \
  && ok "deploy.sh compares the running tag with the target" || bad "deploy.sh no longer checks the running tag"

# --- 7. an SSO deployment asks its own compose file ---------------------------
d="$(sandbox 1.1.0 1.3.0)"
echo 'OIDC_ISSUER_URL=https://idp.example' >> "$d/.env"
echo 1.3.0 > "$d/running"
[ "$(in_box "$d" running_gateway_tag)" = 1.3.0 ] && grep -qx 'docker-compose.sso.yml' "$d/compose.log" \
  && ok "running version read from the SSO stack's gateway service" || bad "wrong stack asked"

# --- 8. nothing running: the version is left empty, not guessed ---------------
d="$(sandbox 1.1.0 1.3.0)"
[ -z "$(in_box "$d" running_gateway_tag)" ] && ok "no running gateway: empty" || bad "guessed a version"

# --- 9. --notes prints the notes and changes nothing ---------------------------
d="$(sandbox 1.1.0 1.3.0)"
out="$(cd "$d" && PATH="$STUB:$PATH" bash "$HERE/../deploy.sh" --notes </dev/null 2>&1)"
if printf '%s' "$out" | grep -q '修复了 B' && [ ! -e "$d/update-history/history.jsonl" ] \
   && grep -qx 'GATEWAY_IMAGE_TAG=1.1.0' "$d/.env" && [ ! -e "$d/state" ]; then
  ok "--notes: notes printed, nothing changed"
else
  bad "--notes: wrong"; printf '%s\n' "$out" | tail -5
fi

rm -rf "$FNS" "$STUB"
echo "-----"
echo "deploy.sh upgrade: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
