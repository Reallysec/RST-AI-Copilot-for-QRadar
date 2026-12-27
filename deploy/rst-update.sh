#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
# rst-update.sh — host-side installer for a STAGED release (design §8/§9/§10).
#
# The gateway (release_store.py, P3) has already downloaded + verified the
# release into $RELEASE_DIR/staging and written $RELEASE_DIR/current.json. This
# script — which runs on the host, NOT in a container, so it can drive
# docker/compose — loads the staged image, switches the compose tag, and
# health-checks the new container, rolling back on any failure.
#
# It NEVER auto-replaces itself: if the staged release needs a newer installer
# (min_updater_version > UPDATER_VERSION) it refuses with an actionable message
# and the operator copies the new rst-update.sh from the customer console.
#
# Usage:
#   rst-update.sh            install the staged release (health-gated)
#   rst-update.sh --yes      same, without asking after the release notes
#   rst-update.sh --rollback revert to the previous installed version
#   rst-update.sh --prune-old  docker image rm the previous image (manual)
#
# Before installing it prints the notes of every version it is about to cross
# and, in a terminal, asks to go on. Each install and rollback is recorded in
# update-history/history.jsonl next to .env, which the gateway reads (mounted
# read-only) for its 更新记录 and the one-time notice after an update.
#
# Config (env, with sane defaults):
#   RELEASE_DIR   staged release dir              (default ./release)
#   COMPOSE_FILE  compose file                    (default docker-compose.prod.yml)
#   ENV_FILE      compose .env (holds the tag)    (default .env)
#   SERVICE       compose service to restart      (default gateway)
#   HEALTH_URL    health endpoint                 (default http://127.0.0.1:8080/healthz)
#   IMAGE_REPO    image repo (tag appended)       (default rst-ai-copilot-for-qradar-gateway)
#   TAG_VAR       .env key holding the image tag  (default GATEWAY_IMAGE_TAG)
set -euo pipefail

# This installer's capability version. Bump when the install flow gains a step
# (e.g. a data migration) that older scripts can't perform. A staged release
# whose manifest requires a higher min_updater_version is refused (§8).
#   2: records moved out of the gateway-writable release dir, versions
#      validated. Releases require it, so a 1.1.26-era script stops at the gate
#      (before it reads any version into sed) and asks for this one.
UPDATER_VERSION="${UPDATER_VERSION:-2}"

RELEASE_DIR="${RELEASE_DIR:-./release}"
COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.prod.yml}"
ENV_FILE="${ENV_FILE:-.env}"
SERVICE="${SERVICE:-gateway}"
# Health probe. Default is the CONTAINER's own healthcheck, not an HTTP port:
# docker-compose.prod.yml publishes no ports for the gateway (only Caddy binds
# 80/443), so the previous default of http://127.0.0.1:8080/healthz could never
# connect. Every online update therefore failed its gate and rolled back, and
# the operator read that as "the new release is broken" — the rollback path was
# the only one ever exercised. Set HEALTH_URL to probe over HTTP instead
# (Caddy exposes /healthz without auth, so HEALTH_URL=https://127.0.0.1/healthz
# with CURL='curl -k' works).
HEALTH_URL="${HEALTH_URL:-}"
IMAGE_REPO="${IMAGE_REPO:-rst-ai-copilot-for-qradar-gateway}"
TAG_VAR="${TAG_VAR:-GATEWAY_IMAGE_TAG}"
# Health-check tuning (ops may relax on slow hosts; tests drive them tight).
HEALTH_INTERVAL="${HEALTH_INTERVAL:-5}"   # seconds between probes
HEALTH_TIMEOUT="${HEALTH_TIMEOUT:-120}"   # total budget
HEALTH_STREAK="${HEALTH_STREAK:-3}"       # consecutive 200s required

STAGING="$RELEASE_DIR/staging"
POINTER="$RELEASE_DIR/current.json"      # staged pointer (written by release_store)
# Root's own records live OUTSIDE $RELEASE_DIR. The gateway owns that directory
# (./release is mounted into it read-write), so a record kept there was input
# from the container: a version string root fed into sed, a symlink root wrote
# through (installed.json -> /etc/something), a lock the gateway could hold.
# Up to 1.1.26 they were kept there; the first run imports them once (values
# validated, symlinks ignored), see migrate_state. Same layout as the Elastic
# product's updater.
STATE_DIR="${STATE_DIR:-$(dirname "$ENV_FILE")/.rst-update}"
INSTALLED="$STATE_DIR/installed.json"  # what we last installed (+ previous)
FAILED="$STATE_DIR/failed.json"
ROLLBACK_ENV="$STATE_DIR/rollback.env"
LOCKDIR="$STATE_DIR/.lock"             # mkdir = atomic cross-platform lock
COMPOSE_SHA="$STATE_DIR/compose.sha"   # rst-reconcile.sh's drift guard
POINTER_COPY=""                        # bounded private copy of $POINTER
# The update page's copy of what happened. Written here, mounted read-only into
# the gateway: the container can read it, never write it (update-notes §5).
HISTORY_DIR="${HISTORY_DIR:-$(dirname "$ENV_FILE")/update-history}"
HISTORY="$HISTORY_DIR/history.jsonl"
HISTORY_KEEP=400                       # lines kept; the page shows three updates
HIST_ID=""                             # the update being recorded, until it ends
HIST_CURRENT=""                        # what still runs if it fails now ("" = unknown)
NOTES_TEXT="$RELEASE_DIR/notes.txt"    # written by the gateway when it staged
NOTES_MAX=65536
ASSUME_YES="${ASSUME_YES:-0}"

# Allow tests / non-standard hosts to override the binaries.
DOCKER="${DOCKER:-docker}"
COMPOSE="${COMPOSE:-$DOCKER compose}"
CURL="${CURL:-curl}"
RECONCILE="${RECONCILE:-$(cd "$(dirname "$0")" && pwd)/rst-reconcile.sh}"

log()  { printf '[rst-update] %s\n' "$*" >&2; }
die()  { log "ERROR: $*"; [ -z "$HIST_ID" ] || hist_end failed "$HIST_CURRENT" "$*"; exit 1; }

# --- tiny JSON reader (no jq dependency on the host) -----------------------
# Extracts a top-level string/number value for a key from a flat-ish JSON blob.
json_str() { # json_str <file> <key>
  sed -n "s/.*\"$2\"[[:space:]]*:[[:space:]]*\"\([^\"]*\)\".*/\1/p" "$1" | head -1
}
json_num() { # json_num <file> <key>
  sed -n "s/.*\"$2\"[[:space:]]*:[[:space:]]*\([0-9][0-9]*\).*/\1/p" "$1" | head -1
}

lock() {
  [ -L "$STATE_DIR" ] && die "$STATE_DIR is a symlink; refusing to use it"
  mkdir -p "$STATE_DIR" 2>/dev/null \
    || die "cannot create $STATE_DIR — $(dirname "$STATE_DIR") is not writable by $(id -un); run with sudo"
  chmod 700 "$STATE_DIR" 2>/dev/null || true
  if ! mkdir "$LOCKDIR" 2>/dev/null; then
    [ -d "$LOCKDIR" ] || die "cannot create $LOCKDIR — not writable by $(id -un); run with sudo"
    die "another rst-update is running (lock $LOCKDIR held); aborting"
  fi
  trap 'rmdir "$LOCKDIR" 2>/dev/null || true; [ -z "$POINTER_COPY" ] || rm -f "$POINTER_COPY"' EXIT
  migrate_state
}

# Read at most <bytes> of a file the gateway may control, giving up after
# <seconds>: a FIFO swapped in after a -f check would otherwise block root
# forever, and /dev/zero behind a symlink would never end.
read_untrusted() { # <path> <bytes> <seconds> <dest>
  timeout "$3" head -c "$2" -- "$1" > "$4" 2>/dev/null
}

# Up to 1.1.26 the records sat in the gateway-writable $RELEASE_DIR. Import
# them once: regular files only (no symlinks), values validated, written fresh.
# Once means once: the marker is set whatever the outcome, so a file the gateway
# writes there later is never read as a record.
MIGRATED="$STATE_DIR/.migrated"
migrate_state() {
  local old v p copy
  [ -e "$MIGRATED" ] && return 0
  copy="$(mktemp "$STATE_DIR/.import.XXXXXX")"
  old="$RELEASE_DIR/installed.json"
  if [ ! -e "$INSTALLED" ] && [ -f "$old" ] && [ ! -L "$old" ] && read_untrusted "$old" 4096 5 "$copy"; then
    v="$(json_str "$copy" installed_version)"; p="$(json_str "$copy" previous)"
    if valid_version "$v" allow-empty && valid_version "$p" allow-empty; then
      write_json "$INSTALLED" "installed_version=$v" "previous=$p" \
        "installed_at=$(json_str "$copy" installed_at | tr -cd '0-9TZ:-')"
      log "imported $old into $STATE_DIR"
    else
      log "WARNING: ignoring $old (bad version values)"
    fi
  fi
  old="$RELEASE_DIR/rollback.env"
  if [ ! -e "$ROLLBACK_ENV" ] && [ -f "$old" ] && [ ! -L "$old" ] && read_untrusted "$old" 4096 5 "$copy"; then
    v="$(sed -n "s/^$TAG_VAR=\(.*\)$/\1/p" "$copy" | tail -1)"
    if valid_version "$v" allow-empty; then write_line "$ROLLBACK_ENV" "$TAG_VAR=$v"
    else log "WARNING: ignoring $old (bad version value)"; fi
  fi
  old="$RELEASE_DIR/compose.sha"
  if [ ! -e "$COMPOSE_SHA" ] && { [ -e "$old" ] || [ -L "$old" ]; }; then
    # Present but not a plain sha256 in a regular file: record "drift", so the
    # customer's compose is kept (new template as .new), never overwritten on
    # the strength of a missing or mangled record.
    v=""
    if [ -f "$old" ] && [ ! -L "$old" ] && read_untrusted "$old" 128 5 "$copy"; then v="$(head -c 64 "$copy")"; fi
    if printf '%s' "$v" | grep -Eqx '[0-9a-f]{64}'; then write_line "$COMPOSE_SHA" "$v"
    else write_line "$COMPOSE_SHA" "unreadable-legacy-record"; log "WARNING: $old is not a sha256; treating compose as modified"; fi
  fi
  rm -f "$copy"
  write_line "$MIGRATED" "$(now_iso)"
  return 0
}

# Write a file in $STATE_DIR by rename: a symlink at the destination is
# replaced, never followed.
write_line() { # write_line <file> <line>
  local tmp; tmp="$(mktemp "$(dirname "$1")/.w.XXXXXX")"
  printf '%s\n' "$2" > "$tmp" && mv -f "$tmp" "$1"
}

# The staged pointer is gateway-written: parse a bounded private copy. It embeds
# the signed manifest (which may carry up to ~60 KB of release notes) ahead of
# the artifact list, so the bound leaves room for both; a pointer this size or
# larger is refused rather than read truncated.
POINTER_MAX=262144
pointer_copy() {
  [ -f "$POINTER" ] && [ ! -L "$POINTER" ] || die "no staged release ($POINTER missing or not a regular file); the gateway must download one first"
  POINTER_COPY="$(mktemp "$STATE_DIR/.pointer.XXXXXX")"
  read_untrusted "$POINTER" "$POINTER_MAX" 5 "$POINTER_COPY" || die "cannot read $POINTER"
  [ "$(wc -c < "$POINTER_COPY")" -lt "$POINTER_MAX" ] || die "$POINTER is too large; refusing to read it truncated"
}

# --- versions read from files the gateway container can write --------------
# current.json lives in $RELEASE_DIR, which the gateway (uid 10001) owns, and
# this script runs as root. A version is spliced into a sed
# program below, so one like 'x;<cmd>|e;#' ran <cmd> as root (GNU sed's e flag):
# a compromised container became a compromised host. Only plain version strings
# get through.
valid_version() { # valid_version <v> [allow-empty]
  [ -z "$1" ] && [ "${2:-}" = allow-empty ] && return 0
  printf '%s' "$1" | grep -Eq '^[0-9]+(\.[0-9]+){0,3}([-+][0-9A-Za-z.]{1,32})?$'
}

# --- .env tag helpers: upsert a single key, reboot-safe --------------------
env_get_tag() {
  [ -f "$ENV_FILE" ] || { echo ""; return; }
  sed -n "s/^$TAG_VAR=\(.*\)$/\1/p" "$ENV_FILE" | tail -1
}
env_set_tag() { # env_set_tag <tag>
  valid_version "$1" allow-empty || die "refusing image tag '$1': not a version number"
  touch "$ENV_FILE"
  if grep -q "^$TAG_VAR=" "$ENV_FILE"; then
    # in-place replace the one line; portable (no sed -i quirks across platforms)
    # Write in place (not mv): this runs under sudo, and a mv would leave .env
    # root-owned with the operator's own `docker compose` unable to read it.
    local tmp; tmp="$(mktemp)"
    sed "s|^$TAG_VAR=.*|$TAG_VAR=$1|" "$ENV_FILE" > "$tmp"
    cat "$tmp" > "$ENV_FILE" && rm -f "$tmp"
  else
    printf '%s=%s\n' "$TAG_VAR" "$1" >> "$ENV_FILE"
  fi
}

# COMPOSE_FILE follows docker's own convention: several files joined with ':'
# (an overlay on top of docker-compose.prod.yml, e.g. bundled ES for a demo).
# A single -f "$COMPOSE_FILE" would hand compose the literal "a.yml:b.yml".
compose_files() {
  local IFS=':' f
  for f in $COMPOSE_FILE; do printf -- '-f\n%s\n' "$f"; done
}
compose_cmd() {
  local -a args=()
  while IFS= read -r line; do args+=("$line"); done < <(compose_files)
  $COMPOSE "${args[@]}" --env-file "$ENV_FILE" "$@"
}

compose_up() { compose_cmd up -d "$SERVICE"; }

container_healthy() {
  # The gateway image declares a HEALTHCHECK, so docker already knows. This
  # needs no published port, which is what makes it the right default here.
  local st
  st="$(compose_cmd ps -q "$SERVICE" 2>/dev/null \
        | head -1 | xargs -r $DOCKER inspect --format '{{.State.Health.Status}}' 2>/dev/null)"
  if [ -z "$st" ]; then
    # No healthcheck defined (older image): fall back to "running".
    st="$(compose_cmd ps -q "$SERVICE" 2>/dev/null \
          | head -1 | xargs -r $DOCKER inspect --format '{{.State.Status}}' 2>/dev/null)"
    [ "$st" = "running" ] && return 0 || return 1
  fi
  [ "$st" = "healthy" ] && return 0 || return 1
}

health_ok() {
  # HEALTH_STREAK consecutive successes, HEALTH_INTERVAL apart, within
  # HEALTH_TIMEOUT. Probes the container's own health unless HEALTH_URL is set.
  local deadline=$((SECONDS + HEALTH_TIMEOUT)) streak=0 code
  while [ "$SECONDS" -le "$deadline" ]; do
    if [ -z "$HEALTH_URL" ]; then
      code=$(container_healthy && echo 200 || echo 000)
    else
      code="$($CURL -fsS -o /dev/null -w '%{http_code}' "$HEALTH_URL" 2>/dev/null || echo 000)"
    fi
    if [ "$code" = "200" ]; then
      streak=$((streak + 1))
      [ "$streak" -ge "$HEALTH_STREAK" ] && return 0
    else
      streak=0
    fi
    sleep "$HEALTH_INTERVAL"
  done
  return 1
}

now_iso() { date -u +%Y-%m-%dT%H:%M:%SZ; }

# --- update history (update-notes §3) --------------------------------------
# One JSON object per line; an update writes a start line, then an end line
# with the same id. Values are versions (validated) or text stripped of control
# characters, quotes and backslashes, so every line is valid JSON.
json_text() { printf '%s' "$1" | LC_ALL=C tr -d '\000-\037\177"\\' | head -c 300; }
hist_append() { # hist_append <json line>
  { [ -L "$HISTORY_DIR" ] || [ -L "$HISTORY" ]; } && { log "WARNING: $HISTORY_DIR or $HISTORY is a symlink; not recording"; return 0; }
  mkdir -p "$HISTORY_DIR" 2>/dev/null && chmod 755 "$HISTORY_DIR" 2>/dev/null || true
  local tmp; tmp="$(mktemp "$HISTORY_DIR/.h.XXXXXX" 2>/dev/null)" || { log "WARNING: cannot write $HISTORY_DIR; not recording"; return 0; }
  { [ -f "$HISTORY" ] && tail -n "$((HISTORY_KEEP - 1))" "$HISTORY"; printf '%s\n' "$1"; } > "$tmp"
  chmod 644 "$tmp"; mv -f "$tmp" "$HISTORY"   # rename: a symlink at $HISTORY is replaced
}
hist_start() { # hist_start <from> <to> <method>
  valid_version "$1" allow-empty || set -- "" "$2" "$3"
  HIST_ID="$(date -u +%Y%m%dT%H%M%SZ)-$$"
  hist_append "{\"id\":\"$HIST_ID\",\"event\":\"start\",\"from\":\"$1\",\"to\":\"$2\",\"method\":\"$3\",\"operator\":\"$(json_text "${SUDO_USER:-$(id -un)}")\",\"started_at\":\"$(now_iso)\"}"
}
hist_end() { # hist_end <success|failed|rolled_back> <current version> [reason]
  local id="$HIST_ID" cur="$2"; HIST_ID=""
  valid_version "$cur" allow-empty || cur=""
  hist_append "{\"id\":\"$id\",\"event\":\"end\",\"result\":\"$1\",\"current\":\"$cur\",\"reason\":\"$(json_text "${3:-}")\",\"finished_at\":\"$(now_iso)\"}"
}

# --- release notes before installing (update-notes §1) ---------------------
# notes.txt is gateway-written: shown, never parsed, and stripped of control
# characters (ESC, and the C1 range as UTF-8) so it cannot drive the terminal.
show_notes() { # show_notes <from> <to>
  log "release notes, ${1:-<current>} -> $2:"
  local copy; copy="$(mktemp "$STATE_DIR/.notes.XXXXXX")"
  if [ -f "$NOTES_TEXT" ] && [ ! -L "$NOTES_TEXT" ] && read_untrusted "$NOTES_TEXT" "$NOTES_MAX" 5 "$copy" && [ -s "$copy" ]; then
    LC_ALL=C sed -e 's/\xc2[\x80-\x9f]//g' "$copy" | LC_ALL=C tr -d '\000-\010\013-\037\177' >&2
  else
    printf '没有取到更新说明\n' >&2
  fi
  rm -f "$copy"
  if [ "$ASSUME_YES" != 1 ] && [ -t 0 ]; then
    local answer
    printf '从 %s 更新到 %s，继续吗？[y/N] ' "${1:-<current>}" "$2" >&2
    read -r answer || answer=""
    case "$answer" in y|Y|yes|YES) ;; *) die "cancelled; nothing changed" ;; esac
  fi
}

write_json() { # write_json <file> <k=v>...  (values are quoted strings)
  local f="$1" tmp; shift
  tmp="$(mktemp "$(dirname "$f")/.w.XXXXXX")"
  { printf '{'; local first=1 kv
    for kv in "$@"; do
      [ "$first" = 1 ] || printf ','
      first=0
      printf '"%s":"%s"' "${kv%%=*}" "${kv#*=}"
    done
    printf '}\n'
  } > "$tmp" && mv -f "$tmp" "$f"   # rename: a symlink at $f is replaced, not followed
}

artifact_sha() { # artifact_sha <kind> -> sha256 of that artifact in the pointer
  sed -n "s/.*\"kind\"[[:space:]]*:[[:space:]]*\"$1\"[^}]*\"sha256\"[[:space:]]*:[[:space:]]*\"\([0-9a-f]\{64\}\)\".*/\1/p" "$POINTER_COPY" | head -1
}

reconcile_stack() { # <version> — P5 §12; no-op unless the release ships compose+env
  local csha esha rc
  csha="$(artifact_sha compose)"
  esha="$(artifact_sha env-example)"
  [ -n "$csha" ] && [ -n "$esha" ] || return 0
  local cfile="$STAGING/$csha" efile="$STAGING/$esha"
  [ -f "$cfile" ] && [ -f "$efile" ] || die "staged compose/env-example artifact missing on disk"
  log "reconciling compose stack (P5) ..."
  if RELEASE_VERSION="$1" ENV_FILE="$ENV_FILE" COMPOSE_FILE="$COMPOSE_FILE" \
     SHA_FILE="$COMPOSE_SHA" LEGACY_SHA_FILE="" bash "$RECONCILE" "$cfile" "$efile"; then
    return 0
  fi
  rc=$?
  if [ "$rc" -eq 3 ]; then
    die "new required .env variables must be filled before this release can install (see above)"
  fi
  die "compose stack reconcile failed (rc=$rc)"
}

# ---------------------------------------------------------------------------
do_install() {
  lock
  pointer_copy

  local version min_up
  version="$(json_str "$POINTER_COPY" staged_version)"
  [ -n "$version" ] || die "staged pointer has no staged_version"
  valid_version "$version" || die "staged pointer has an invalid staged_version; refusing to install"
  min_up="$(json_num "$POINTER_COPY" min_updater_version)"; min_up="${min_up:-0}"
  if [ "$min_up" -gt "$UPDATER_VERSION" ]; then
    die "staged release $version needs updater >= $min_up (this host has $UPDATER_VERSION). \
Download the newer rst-update.sh from the customer console and re-run."
  fi

  local from_tag; from_tag="$(env_get_tag)"
  show_notes "$from_tag" "$version"
  hist_start "$from_tag" "$version" online
  HIST_CURRENT="$from_tag"

  # Compose-stack reconcile (P5, §12): if this release ships a new compose /
  # .env.example (as 'compose' + 'env-example' artifacts), reconcile them BEFORE
  # switching the image — a new required .env key fail-closes here so we never
  # restart into a broken stack.
  reconcile_stack "$version"

  # Locate the staged image artifact. The pointer lists artifacts by kind;
  # we install the one tagged 'image'. Its file is staging/<sha256>.
  local image_sha
  image_sha="$(artifact_sha image)"
  [ -n "$image_sha" ] || die "no 'image' artifact in the staged manifest"
  local image_file="$STAGING/$image_sha"
  [ -f "$image_file" ] || die "staged image artifact missing on disk: $image_file"

  # docker load — failure here leaves current/compose untouched (§10).
  log "loading image for release $version ..."
  $DOCKER load -i "$image_file" >/dev/null || die "docker load failed; current install untouched"

  # Record the tag we are replacing so --rollback and the failure path can
  # both restore it. Empty => first install (fall back to the compose default).
  local prev_tag; prev_tag="$(env_get_tag)"
  valid_version "$prev_tag" allow-empty || die "current $TAG_VAR in $ENV_FILE is not a version number; fix it first"
  write_line "$ROLLBACK_ENV" "$TAG_VAR=$prev_tag"

  log "switching $SERVICE to $version and restarting ..."
  HIST_CURRENT=""   # from here a failure leaves it unknown which image runs
  env_set_tag "$version"
  compose_up || die "compose up failed; run 'rst-update.sh --rollback' to revert"

  if health_ok; then
    log "health check passed; release $version is live"
    write_json "$INSTALLED" \
      "installed_version=$version" "previous=$prev_tag" "installed_at=$(now_iso)"
    rm -f "$FAILED"
    hist_end success "$version"
    log "old image kept (never auto-pruned); use --prune-old to reclaim disk"
    return 0
  fi

  # Health failed → revert the tag, restart the old image, keep the new one
  # + logs for diagnosis, and exit non-zero (§10).
  log "health check FAILED; rolling back to '${prev_tag:-<compose default>}'"
  env_set_tag "$prev_tag"
  compose_up || log "WARNING: rollback compose up also failed — manual intervention needed"
  write_json "$FAILED" \
    "attempted_version=$version" "reverted_to=$prev_tag" "failed_at=$(now_iso)"
  hist_end rolled_back "$prev_tag" "health check failed; rolled back automatically"
  die "release $version failed health check and was rolled back (see $FAILED)"
}

do_rollback() {
  lock
  [ -f "$INSTALLED" ] || die "nothing to roll back ($INSTALLED missing)"
  local prev; prev="$(json_str "$INSTALLED" previous)"
  hist_start "$(env_get_tag)" "$prev" cli
  HIST_CURRENT=""
  log "rolling back to previous='${prev:-<compose default>}' ..."
  env_set_tag "$prev"
  compose_up || die "compose up failed during rollback"
  if health_ok; then
    write_json "$INSTALLED" \
      "installed_version=$prev" "previous=" "installed_at=$(now_iso)"
    hist_end rolled_back "$prev" "rst-update.sh --rollback"
    log "rolled back to '${prev:-<compose default>}'"
    return 0
  fi
  die "rollback to '${prev}' did not pass health check; manual intervention needed"
}

do_prune_old() {
  lock
  [ -f "$ROLLBACK_ENV" ] || die "no rollback.env; nothing recorded to prune"
  local old; old="$(sed -n "s/^$TAG_VAR=\(.*\)$/\1/p" "$ROLLBACK_ENV")"
  [ -n "$old" ] || die "rollback.env has no previous tag (was a first install)"
  valid_version "$old" || die "rollback.env has an invalid previous tag; refusing"
  log "removing old image $IMAGE_REPO:$old ..."
  $DOCKER image rm "$IMAGE_REPO:$old" || die "docker image rm failed"
  log "pruned $IMAGE_REPO:$old"
}

case "${1:-}" in -y|--yes) ASSUME_YES=1; shift ;; esac
case "${1:-install}" in
  install|"")   do_install ;;
  -y|--yes)     ASSUME_YES=1; do_install ;;
  --rollback)   do_rollback ;;
  --prune-old)  do_prune_old ;;
  -h|--help)    sed -n '4,34p' "$0" ;;
  *)            die "unknown argument: $1 (try --help)" ;;
esac
