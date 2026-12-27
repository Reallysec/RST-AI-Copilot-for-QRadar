#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
# deploy.sh — one-command deployment for RST AI Copilot for QRadar
#
# Run on the customer target host from the project root after unpacking the
# delivery (compose files + .env.example + optional RST-AI-Copilot-for-QRadar-images*.tar.gz).
# Asks nothing on a fresh install: runs with stdin at /dev/null. Preflight →
# docker load → .env with machine-generated secrets only → compose up → prints
# the URL and the initial admin password. The QRadar connection and the LLM are
# configured in the web UI afterwards; a license is optional, Enterprise only.
#
# Re-run over an existing install it is the offline upgrade: before changing
# anything it prints the notes of every version between the running one and this
# bundle (docs/RELEASE-NOTES.md) and, in a terminal, asks to go on (--yes, or no
# terminal, goes on). The upgrade is recorded in update-history/history.jsonl,
# which the gateway reads (read-only) for its 更新记录.
#
# Target: bash 4+, Linux (Ubuntu / RHEL / CentOS / 麒麟 / 统信), Docker 24+,
# Compose v2. No internet required when images are bundled.

set -uo pipefail

# ───────────────────────────── 颜色 / 输出 ─────────────────────────────
if [ -t 1 ] && command -v tput >/dev/null 2>&1 && tput setaf 1 >/dev/null 2>&1; then
  C_RED=$(tput setaf 1); C_GREEN=$(tput setaf 2); C_YELLOW=$(tput setaf 3)
  C_BLUE=$(tput setaf 4); C_BOLD=$(tput bold);   C_RESET=$(tput sgr0)
else
  C_RED=''; C_GREEN=''; C_YELLOW=''; C_BLUE=''; C_BOLD=''; C_RESET=''
fi

say()    { printf '%s\n' "$*"; }
ok()     { printf '  %s✓%s %s\n' "$C_GREEN" "$C_RESET" "$*"; }
warn()   { printf '  %s!%s %s\n' "$C_YELLOW" "$C_RESET" "$*"; }
err()    { printf '  %s✗%s %s\n' "$C_RED"   "$C_RESET" "$*" >&2; }
fail()   { err "$*"; exit 1; }
banner() {
  local s='────────────────────────────────────────────────────────'
  printf '\n%s%s%s\n'  "$C_BLUE" "$s" "$C_RESET"
  printf '  %s%s%s\n' "$C_BOLD" "$*" "$C_RESET"
  printf '%s%s%s\n'   "$C_BLUE" "$s" "$C_RESET"
}

# ───────────────────────────── 工具函数 ─────────────────────────────
gen_hex_secret() {
  if command -v openssl >/dev/null 2>&1; then
    openssl rand -hex 32
  elif [ -r /dev/urandom ]; then
    od -A n -t x1 -N 32 /dev/urandom | tr -d ' \n'
  else
    fail "无 openssl 也无 /dev/urandom,无法生成密钥"
  fi
}

gen_admin_password() {  # 16 位,去掉 0/O/1/l/I 这些抄错率高的字符
  local alphabet='ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789' pw='' byte
  while [ "${#pw}" -lt 16 ]; do
    for byte in $(od -A n -t u1 -N 32 /dev/urandom); do
      [ "$byte" -lt 228 ] || continue   # 228 = 57*4,丢掉余数段免得前几个字符偏多
      pw+="${alphabet:$((byte % 57)):1}"
      [ "${#pw}" -ge 16 ] && break
    done
  done
  printf '%s' "$pw"
}

detect_site_addresses() {  # 默认路由出口 IP、hostname、localhost,去重,空格分隔
  local ip='' host='' out='' a
  if command -v ip >/dev/null 2>&1; then
    ip=$(ip -4 route get 1.1.1.1 2>/dev/null | sed -n 's/.* src \([0-9.]*\).*/\1/p' | head -1)
  fi
  [ -n "$ip" ] || ip=$(hostname -I 2>/dev/null | awk '{print $1}')
  host=$(hostname 2>/dev/null || true)
  for a in "$ip" "$host" localhost; do
    [ -n "$a" ] || continue
    case " $out " in *" $a "*) continue ;; esac
    out="${out:+$out }$a"
  done
  printf '%s' "$out"
}

host_tz_offset() {  # 主机时区偏移,如 +08:00;拿不到就按国内默认
  local z; z=$(date +%z 2>/dev/null)
  if [[ "$z" =~ ^[+-][0-9]{4}$ ]]; then printf '%s:%s' "${z:0:3}" "${z:3:2}"
  else printf '+08:00'; fi
}

set_env_var() {  # set_env_var KEY VALUE —— 改写 .env 里这一行,没有就追加(不用 sed -i,BSD 不兼容)
  local key="$1" val="$2" tmp
  tmp="$(mktemp)"
  if grep -qE "^$key=" .env; then
    awk -v k="$key" -v v="$val" 'index($0, k"=") == 1 { print k"="v; next } { print }' .env > "$tmp"
  else
    cat .env > "$tmp"; printf '%s=%s\n' "$key" "$val" >> "$tmp"
  fi
  cat "$tmp" > .env; rm -f "$tmp"
}

compose_default_tag() {  # docker-compose.prod.yml 里 image: 的默认 tag,即这个包的版本
  sed -n 's/.*rst-ai-copilot-for-qradar-gateway:\${GATEWAY_IMAGE_TAG:-\([^}]*\)}.*/\1/p' docker-compose.prod.yml | head -1
}

gateway_image() {  # 刚 load 的 tag,否则回落到包自带的默认 tag
  printf 'rst-ai-copilot-for-qradar-gateway:%s' "${LOADED_GATEWAY_TAG:-$(compose_default_tag)}"
}

admin_password_hash() {  # 用网关镜像自己算 scrypt hash,和登录时的算法一致
  docker run --rm -e PW="$1" "$(gateway_image)" \
    python -c 'import os,sys; from backend.session_auth import hash_password; sys.stdout.write(hash_password(os.environ["PW"]))'
}

escape_compose_dollars() {  # bcrypt has $; compose needs them doubled
  printf '%s' "$1" | sed 's/\$/\$\$/g'
}

# ───────────────────────────── 全局状态(供 start_stack 用) ─────────────────────────────
ENV_ACTION=''      # create | keep
SITE_ARG="${RST_SITE_ADDRESS:-}"   # --site / RST_SITE_ADDRESS:覆盖自动探测的访问地址
SITE_ADDR=''
ADMIN_PW=''        # 只有新建 .env 时才有,安装结束打印一次
LOADED_GATEWAY_TAG=''   # gateway image tag captured from `docker load` (§ pin GATEWAY_IMAGE_TAG)
PW_FILE='initial-admin-password.txt'
ASSUME_YES=0
NOTES_ONLY=0
NOTES_MD='docs/RELEASE-NOTES.md'
HISTORY_DIR='update-history'
HISTORY="$HISTORY_DIR/history.jsonl"
HIST_ID=''
HIST_TO=''

# ───────────────────────────── 更新说明 / 更新记录 ─────────────────────────────
valid_version() { printf '%s' "$1" | grep -Eq '^[0-9]+(\.[0-9]+){0,3}([-+][0-9A-Za-z.]{1,32})?$'; }
ver_gt() { [ "$1" != "$2" ] && [ "$(printf '%s\n%s\n' "$1" "$2" | sort -V | tail -1)" = "$1" ]; }
now_iso() { date -u +%Y-%m-%dT%H:%M:%SZ; }
json_text() { printf '%s' "$1" | LC_ALL=C tr -d '\000-\037\177"\\' | head -c 300; }

notes_section() { # notes_section <version> —— 这一版在 RELEASE-NOTES.md 里的正文
  awk -v v="$1" '
    /^## / { if (on) exit; split($0, a, " "); if (a[2] == v) { on = 1; next } }
    on && /^---[[:space:]]*$/ { exit }
    on { print }' "$NOTES_MD"
}
notes_zh() { # 中文那一半(<!-- zh --> 之后);没有中文就用整段
  awk '/^<!-- zh -->/ { zh = 1; next } { all = all $0 "\n"; if (zh) z = z $0 "\n" }
       END { printf "%s", (z != "" ? z : all) }'
}
notes_before() { awk '/^### 升级前请注意[[:space:]]*$/ { on = 1; next } on && /^##/ { exit } on { print }'; }
notes_rest()   { awk '/^### 升级前请注意[[:space:]]*$/ { skip = 1; next } skip && /^##/ { skip = 0 } !skip { print }'; }
no_controls()  { LC_ALL=C tr -d '\000-\010\013-\037\177'; }

show_upgrade_notes() { # show_upgrade_notes <from> <to>
  local from="$1" to="$2" v b any_before='' list=()
  if [ ! -f "$NOTES_MD" ]; then
    warn "没有取到更新说明"
  else
    while IFS= read -r v; do
      valid_version "$v" || continue
      ver_gt "$v" "$to" && continue
      if [ -n "$from" ]; then ver_gt "$v" "$from" || continue; elif [ "$v" != "$to" ]; then continue; fi
      list+=("$v")
    done < <(sed -n 's/^## \([0-9][^ ]*\).*/\1/p' "$NOTES_MD" | sort -rV)
    if [ "${#list[@]}" -eq 0 ]; then
      warn "没有取到更新说明"
    else
      for v in "${list[@]}"; do
        b="$(notes_section "$v" | notes_zh | notes_before)"
        [ -n "${b//[[:space:]]/}" ] || continue
        [ -n "$any_before" ] || { say ""; say "${C_BOLD}${C_YELLOW}升级前请注意${C_RESET}"; any_before=1; }
        say "  [$v]"; printf '%s\n' "$b" | no_controls
      done
      for v in "${list[@]}"; do
        say ""; say "${C_BOLD}── $v ──${C_RESET}"
        notes_section "$v" | notes_zh | notes_rest | no_controls
      done
    fi
  fi
  say ""
  if [ "$ASSUME_YES" != 1 ] && [ -t 0 ]; then
    local answer
    printf '从 %s 更新到 %s，继续吗？[y/N] ' "${from:-当前版本}" "$to"
    read -r answer || answer=''
    case "$answer" in y|Y|yes|YES) ;; *) say "已取消,没有做任何改动。"; exit 1 ;; esac
  fi
}

hist_append() { # 记录给网页看:网关只读挂载,容器写不了
  { [ -L "$HISTORY_DIR" ] || [ -L "$HISTORY" ]; } && { warn "$HISTORY 是符号链接,不写更新记录"; return 0; }
  mkdir -p "$HISTORY_DIR" 2>/dev/null && chmod 755 "$HISTORY_DIR" 2>/dev/null || true
  local tmp; tmp="$(mktemp "$HISTORY_DIR/.h.XXXXXX" 2>/dev/null)" || { warn "写不了 $HISTORY_DIR,不记录这次升级"; return 0; }
  { [ -f "$HISTORY" ] && tail -n 399 "$HISTORY"; printf '%s\n' "$1"; } > "$tmp"
  chmod 644 "$tmp"; mv -f "$tmp" "$HISTORY"
}
hist_start() { # hist_start <from> <to>
  valid_version "$1" || set -- '' "$2"
  HIST_ID="$(date -u +%Y%m%dT%H%M%SZ)-$$"
  HIST_TO="$2"
  hist_append "{\"id\":\"$HIST_ID\",\"event\":\"start\",\"from\":\"$1\",\"to\":\"$2\",\"method\":\"installer\",\"operator\":\"$(json_text "${SUDO_USER:-$(id -un)}")\",\"started_at\":\"$(now_iso)\"}"
}
# 真正在跑的网关版本:看容器,不看 .env —— start_stack 在 compose up 之前就把 .env
# 改成了新版本,失败时 .env 里的并不是在跑的那个。拿不到就留空,页面不乱说。
# 问的是这次启动的那套 compose 里、正在运行的 gateway 服务,不按容器名猜:SSO 和
# 普通部署各有一个,旧版本还有旧名字,停着的旧容器也不该算数。
running_gateway_tag() {
  local f='docker-compose.prod.yml' id img
  grep -qE '^OIDC_ISSUER_URL=.' .env 2>/dev/null && f='docker-compose.sso.yml'
  id="$(docker compose -f "$f" ps -q --status running gateway 2>/dev/null | head -1)"
  [ -n "$id" ] || return 0
  img="$(docker inspect --format '{{.Config.Image}}' "$id" 2>/dev/null)" || return 0
  printf '%s' "${img##*:}"
}
hist_end() { # hist_end <success|failed> [reason]
  local id="$HIST_ID" cur; HIST_ID=''
  cur="$(running_gateway_tag)"
  valid_version "$cur" || cur=''
  hist_append "{\"id\":\"$id\",\"event\":\"end\",\"result\":\"$1\",\"current\":\"$cur\",\"reason\":\"$(json_text "${2:-}")\",\"finished_at\":\"$(now_iso)\"}"
}
on_exit() {
  local rc=$?
  [ -n "$HIST_ID" ] && [ "$rc" -ne 0 ] && hist_end failed "deploy.sh 中途退出(exit $rc);不会自动回滚"
  return "$rc"
}

# 重跑在已有安装上 = 离线升级:先给说明、问一句,再记下这次升级。
upgrade_prompt() {
  [ -f .env ] || return 0
  local from to
  from="$(sed -n 's/^GATEWAY_IMAGE_TAG=//p' .env | tail -1)"
  to="$(compose_default_tag)"
  valid_version "$to" || return 0
  [ "$from" = "$to" ] && return 0
  banner "更新说明:从 ${from:-当前版本} 更新到 $to"
  show_upgrade_notes "$from" "$to"
  hist_start "$from" "$to"
}

# --notes:只打印这个包相对于在跑版本的更新说明,什么都不改。
print_notes_only() {
  local from='' to
  [ -f .env ] && from="$(sed -n 's/^GATEWAY_IMAGE_TAG=//p' .env | tail -1)"
  to="$(compose_default_tag)"
  valid_version "$to" || fail "读不出这个包的版本(docker-compose.prod.yml)"
  [ "$from" = "$to" ] && from=''
  banner "更新说明:从 ${from:-当前版本} 更新到 $to"
  ASSUME_YES=1 show_upgrade_notes "$from" "$to"
}

# ───────────────────────────── 步骤 ─────────────────────────────
preflight() {
  banner "[1/5] 预检"
  command -v docker >/dev/null 2>&1 || fail "未找到 docker。请装 Docker Engine 24+。"
  local dv
  dv=$(docker version --format '{{.Server.Version}}' 2>/dev/null) || \
    fail "docker daemon 不可达。确认 Docker 已起来,且当前用户能访问 docker socket(可能要 sudo 或加入 docker 组)。"
  ok "Docker $dv"

  docker compose version >/dev/null 2>&1 || \
    fail "未找到 docker compose v2(旧版 docker-compose 不支持)。"
  ok "Compose $(docker compose version --short 2>/dev/null)"

  local f
  for f in docker-compose.prod.yml docker-compose.sso.yml Caddyfile .env.example; do
    [ -f "$f" ] && ok "$f" || fail "缺失:$f(确认在项目根目录运行)"
  done

  # ── machine-id —— 容器硬件指纹源(license 激活要用) ────────────────────────
  # 这个文件挂进容器作 /etc/machine-id;slim 镜像里它是空的,docker veth 的 MAC
  # 又被 SDK 当作随机地址拒掉,不挂进去就 "no hardware identifier available"。
  # 千万别二次生成 —— 文件变 = 硬件指纹变 = license 要重激活。
  mkdir -p state
  if [ ! -s state/machine-id ]; then
    if command -v openssl >/dev/null 2>&1; then
      openssl rand -hex 16 > state/machine-id
    else
      head -c 16 /dev/urandom | od -A n -t x1 -N 16 | tr -d ' \n' > state/machine-id
    fi
    ok "生成 state/machine-id(容器硬件指纹源)"
  else
    ok "复用已有 state/machine-id"
  fi
  # 更新记录的目录要在 compose up 之前就有:不然 docker 替它建成 root 的目录。
  mkdir -p "$HISTORY_DIR" && chmod 755 "$HISTORY_DIR" 2>/dev/null || true

  # 644 而不是 600:脚本通常以 root 跑,网关进程却是 uid 10001,600 会让它读不到
  # /etc/machine-id → "no hardware identifier available",license 永远激活不了。
  # 这个值不是秘密(只要求不变),所以可读没关系。老安装也顺手修掉。
  chmod 644 state/machine-id

  # ── server_guid —— 指纹的另一半 ──────────────────────────────────────────
  # 硬件指纹 = machine-id + server_guid。1.1.21 前 server_guid 只存在 gateway_state
  # 卷里(容器首启自动生成),卷一丢(down -v / 换 compose 项目名)指纹就变、license
  # 全失效,而 ./state/machine-id 还好好的 —— 两半寿命不同步。现在和 machine-id
  # 放一起,卷可以丢,./state 不能丢。老安装先把卷里的原值抄出来,别生成新的。
  if [ ! -s state/server_guid ]; then
    # exec 优先:docker cp 落到 WSL / Docker Desktop 的 bind 目录会报 mount 错;
    # cp 兜底:容器已经停了 exec 不了,cp 还能从停着的容器里拿。
    local c
    # 1.1.16 之前的容器用旧名。
    for c in rst-ai-copilot-for-qradar-gateway rst-ai-copilot-for-qradar-sso-gateway \
             rst-qradar-ai-copilot-gateway rst-qradar-ai-copilot-sso-gateway; do
      docker exec "$c" cat /app/state/server_guid > state/server_guid 2>/dev/null         || docker cp "$c:/app/state/server_guid" state/server_guid >/dev/null 2>&1
      [ -s state/server_guid ] && break
    done
    if [ -s state/server_guid ]; then
      ok "server_guid 从旧 gateway_state 卷迁出(指纹不变)"
    else
      if command -v uuidgen >/dev/null 2>&1; then uuidgen | tr 'A-Z' 'a-z' > state/server_guid
      else cat /proc/sys/kernel/random/uuid > state/server_guid; fi
      ok "生成 state/server_guid(容器指纹另一半)"
    fi
  else
    ok "复用已有 state/server_guid"
  fi
  chmod 644 state/server_guid
}

load_images_if_present() {
  banner "[2/5] 镜像"
  shopt -s nullglob
  local tarballs=( RST-AI-Copilot-for-QRadar-images*.tar.gz RST-AI-Copilot-for-QRadar-images*.tgz RST-AI-Copilot-for-QRadar-images*.tar \
                   copilot-images*.tar.gz copilot-images*.tgz copilot-images*.tar )   # 后 3 个:旧命名兼容
  shopt -u nullglob
  if [ "${#tarballs[@]}" -eq 0 ]; then
    ok "未发现离线镜像包(将使用主机已有镜像或在线拉取)"
    return 0
  fi
  # Load every bundle found, not just the first glob match: the documented
  # upgrade unpacks the new tarball over the same directory, so the old
  # images-1.1.20.tar is still there and sorts before images-1.1.21.tar —
  # loading only [0] re-loaded the OLD image and printed 部署完成 on it.
  local t load_out all_out=''
  for t in "${tarballs[@]}"; do
    say "发现离线包 ${C_BOLD}$t${C_RESET},加载中..."
    if [[ "$t" =~ \.(gz|tgz)$ ]]; then
      load_out=$(gunzip -c "$t" | docker load) || fail "docker load 失败"
    else
      load_out=$(docker load < "$t") || fail "docker load 失败"
    fi
    say "$load_out"
    all_out+="$load_out"$'\n'
  done
  # Capture the newest gateway image tag from the load output so start_stack can
  # pin GATEWAY_IMAGE_TAG in .env — the compose image defaults to :-1.1.0, so
  # without this a 1.1.3 bundle would still start the 1.1.0 tag (wrong/missing image).
  # Only "Loaded image:" lines: an unpack error line also names the image
  # ("Error unpacking image …gateway:1.1.18: apply layer error …") and parsing
  # it yielded the tag "1.1.18:" → `docker run` failed with "invalid reference format".
  LOADED_GATEWAY_TAG=$(printf '%s\n' "$all_out" \
    | sed -n 's/^Loaded image: rst-ai-copilot-for-qradar-gateway:\([^ ]*\)$/\1/p' | sort -V | tail -1)
  ok "镜像加载完毕${LOADED_GATEWAY_TAG:+(gateway tag: $LOADED_GATEWAY_TAG)}"
}

check_existing_env() {
  banner "[3/5] 现状"
  if [ -f .env ]; then
    ENV_ACTION='keep'
    ok "已存在 .env,保留(重跑只升级/重启,不改配置)"
    if [ -n "$SITE_ARG" ]; then
      set_env_var CADDY_SITE_ADDRESS "$SITE_ARG"
      set_env_var CADDY_DEFAULT_SNI "${SITE_ARG%% *}"
      ok "访问地址改为 $SITE_ARG"
    fi
    # 没有 CADDY_DEFAULT_SNI 的旧 .env:compose 拿整串访问地址当 default_sni /
    # fallback_sni,填了多个名字时 Caddy 起不来。补成第一个名字。
    if ! grep -qE '^CADDY_DEFAULT_SNI=.' .env; then
      local site_now
      site_now=$(grep -E '^CADDY_SITE_ADDRESS=' .env | tail -1 | cut -d= -f2- || true)
      if [ "${site_now% *}" != "$site_now" ]; then
        set_env_var CADDY_DEFAULT_SNI "${site_now%% *}"
        ok "补上 CADDY_DEFAULT_SNI=${site_now%% *}"
      fi
    fi
  else
    ENV_ACTION='create'
    ok "未发现 .env,将新建"
  fi
}

write_env() {
  [ "$ENV_ACTION" = 'keep' ] && return 0
  banner "[4/5] 生成 .env"

  SITE_ADDR="${SITE_ARG:-$(detect_site_addresses)}"
  [ -n "$SITE_ADDR" ] || SITE_ADDR=localhost
  ok "访问地址: $SITE_ADDR(用 --site 改)"

  local gateway_secret admin_token userdb_pw admin_hash qradar_ca=''
  gateway_secret=$(gen_hex_secret); ok "RST_GATEWAY_SHARED_SECRET"
  admin_token=$(gen_hex_secret);    ok "RST_ADMIN_TOKEN"
  # compose 里 userdb 服务是常驻的,POSTGRES_PASSWORD 是硬性要求。
  userdb_pw=$(gen_hex_secret);      ok "RST_USER_DB_PASSWORD"
  # 出厂密码 Admin@123 只允许从网关本机登录,经 Caddy 进来的都算远程会被拒,
  # 所以这里生成一个随机口令,装完打印出来。
  ADMIN_PW=$(gen_admin_password)
  admin_hash=$(admin_password_hash "$ADMIN_PW") || fail "算不出管理员口令 hash(网关镜像加载了吗?)"
  ok "RST_ADMIN_PASSWORD_HASH"
  # 自签证书的 Console:CA 的 PEM 预先放进 ./certs/qradar-ca.pem 就自动用上;
  # 也可以装完在「系统设置」里改。
  [ -f certs/qradar-ca.pem ] && qradar_ca='/certs/qradar-ca.pem'

  umask 077
  {
    echo "# Generated by deploy.sh on $(date '+%Y-%m-%d %H:%M:%S')"
    echo "# 只放机器生成的东西。QRadar 连接、大模型、license 都在网页里配:"
    echo "#   系统设置(QRadar)· AI 配置(大模型)· 产品激活(license,企业版才需要)"
    echo "# 下面留空的键是给升级对账(deploy/rst-reconcile.sh)看的,留空即可。"
    echo ""
    echo "# ── 网关认证 ──"
    echo "RST_GATEWAY_SHARED_SECRET=$gateway_secret"
    echo "RST_ADMIN_TOKEN=$admin_token"
    echo "# scrypt hash 里有 \$,compose 读 .env 会当变量展开,所以写成 \$\$。登录后在「账号」里改口令。"
    echo "RST_ADMIN_PASSWORD_HASH=$(escape_compose_dollars "$admin_hash")"
    echo ""
    echo "# ── 用户表(compose 自带的 Postgres;多账号 / 三档角色靠它)──"
    echo "RST_USER_DB_PASSWORD=$userdb_pw"
    echo "RST_USER_DB_URL=postgresql://rst:$userdb_pw@userdb:5432/rst_users"
    echo ""
    echo "RST_TIMEZONE=$(host_tz_offset)"
    echo ""
    echo "# ── Caddy (HTTPS) ── 改地址:./deploy.sh --site '<域名或IP>'"
    echo "CADDY_SITE_ADDRESS=$SITE_ADDR"
    echo "CADDY_DEFAULT_SNI=${SITE_ADDR%% *}"
    echo ""
    echo "# ── 网页里配置(这里留空)──"
    echo "QRADAR_URL="
    echo "QRADAR_SEC_TOKEN="
    echo "RST_QRADAR_VERIFY_CERTS=true"
    if [ -n "$qradar_ca" ]; then echo "RST_QRADAR_CA_CERT=$qradar_ca"; fi
    echo "LLM_API_KEY="
    echo "LLM_BASE_URL="
    echo "LLM_MODEL="
  } > .env
  chmod 600 .env
  printf '%s\n' "$ADMIN_PW" > "$PW_FILE"
  chmod 600 "$PW_FILE"
  umask 022
  ok ".env 写入完毕(权限 600)"
}

start_stack() {
  banner "[5/5] 启动"

  local compose_file='docker-compose.prod.yml'
  local -a profiles=()

  # SSO 只能手工配(要客户 IdP 的信息):.env 里有 OIDC_ISSUER_URL 就是 SSO 部署。
  if grep -qE '^OIDC_ISSUER_URL=.' .env; then compose_file='docker-compose.sso.yml'; fi
  SITE_ADDR=$(grep -E '^CADDY_SITE_ADDRESS=' .env | tail -1 | cut -d= -f2- || true)

  # Every image the compose file starts must already be on this host; otherwise
  # `compose up` goes to Docker Hub and an air-gapped customer gets
  # "registry-1.docker.io: i/o timeout" with no hint of why. Check first, and say
  # exactly which image is missing.
  local -a missing=()
  local img
  while IFS= read -r img; do
    [ -n "$img" ] || continue
    docker image inspect "$img" >/dev/null 2>&1 || missing+=("$img")
  done < <(docker compose -f "$compose_file" "${profiles[@]}" config --images 2>/dev/null)
  if [ "${#missing[@]}" -gt 0 ]; then
    warn "以下镜像本机没有: ${missing[*]}"
    say "  尝试在线拉取;离线主机请索取包含全部镜像的交付包,"
    say "  或在有网的机器上 docker pull 后 docker save,再在本机 docker load。"
    for img in "${missing[@]}"; do docker pull "$img" </dev/null || fail "镜像拉取失败: $img"; done
  fi

  # Pin the image tag to the loaded bundle version. compose defaults to
  # :-1.1.0, so without this a newer bundle would still run the 1.1.0 tag.
  #
  # The tag must be UPDATED, not just written when absent. Writing it only when
  # missing meant the normal upgrade — unpack the new bundle over the same
  # directory, run ./deploy.sh, answer "保留现有 .env" so you don't re-enter the
  # LLM key and QRadar token — loaded the new image, skipped the already-present
  # key, started the OLD version, and printed 部署完成. The customer then
  # reported bugs fixed in the new release as still present.
  if [ -n "$LOADED_GATEWAY_TAG" ]; then
    local cur_tag
    cur_tag="$(sed -n 's/^GATEWAY_IMAGE_TAG=//p' .env 2>/dev/null | tail -1)"
    if [ -z "$cur_tag" ]; then
      echo "GATEWAY_IMAGE_TAG=$LOADED_GATEWAY_TAG" >> .env
      ok "写入 GATEWAY_IMAGE_TAG=$LOADED_GATEWAY_TAG"
    elif [ "$cur_tag" != "$LOADED_GATEWAY_TAG" ]; then
      set_env_var GATEWAY_IMAGE_TAG "$LOADED_GATEWAY_TAG"
      ok "GATEWAY_IMAGE_TAG: $cur_tag → $LOADED_GATEWAY_TAG"
    fi
  fi

  # 换了 Caddyfile(新交付包、手工改)运行中的 caddy 不会重读:compose 的配置哈希
  # 看不到绑定挂载的文件内容,up -d 不重建它。在容器里 cat 比对也不可靠 —— cp 覆盖
  # 是原地写,容器里已经是新内容,caddy 却还在用旧配置。把文件指纹写进 .env 再传给
  # caddy 的环境变量,文件一变 compose 就自己重建 caddy。
  local caddyfile='Caddyfile'
  [ "$compose_file" = 'docker-compose.sso.yml' ] && caddyfile='Caddyfile.sso'
  if [ -f "$caddyfile" ]; then
    set_env_var RST_CADDYFILE_SHA "$(sha256sum "$caddyfile" | cut -c1-16)"
  fi

  say ""
  say "${C_BOLD}启动${C_RESET}: docker compose -f $compose_file ${profiles[*]} up -d"
  if ! docker compose -f "$compose_file" "${profiles[@]}" up -d </dev/null; then
    fail "docker compose up 失败 —— 查 'docker compose logs'"
  fi

  # ── wait for healthy ──
  say ""
  say "等待服务 healthy(最多 90s)..."
  local i healthy=0
  for i in $(seq 1 45); do
    local statuses bad total
    statuses=$(docker compose -f "$compose_file" "${profiles[@]}" ps \
      --format '{{.Service}} {{.Health}} {{.State}}' 2>/dev/null)
    total=$(printf '%s\n' "$statuses" | grep -c . || true)
    bad=$(printf '%s\n' "$statuses" \
      | awk 'NF >= 3 && ($3 != "running" || ($2 != "healthy" && $2 != ""))' | wc -l)
    if [ "$total" -gt 0 ] && [ "$bad" = '0' ]; then healthy=1; break; fi
    sleep 2
  done
  if [ "$healthy" = '1' ]; then
    ok "全部服务 running / healthy"
  else
    warn "部分服务尚未 healthy —— 查 'docker compose -f $compose_file logs'"
  fi

  if [ -n "$HIST_ID" ]; then
    # 成功 = 真的跑上了目标版本。没加载到新镜像(包里没带镜像)时 compose 照样能起来,
    # 跑的却还是旧版本,那不算升级成功。
    local now_tag; now_tag="$(running_gateway_tag)"
    if [ "$now_tag" != "$HIST_TO" ]; then hist_end failed "网关仍在运行 ${now_tag:-未知版本},没有切到 $HIST_TO(离线包里有镜像吗?)"
    elif [ "$healthy" = '1' ]; then hist_end success
    else hist_end success "服务尚未全部 healthy"; fi
  fi

  # ── final summary ──
  banner "${C_GREEN}部署完成${C_RESET}"
  say ""
  # State the version actually running. "部署完成" used to be printed even when
  # the tag hadn't moved, so an upgrade that silently kept the old image looked
  # identical to one that worked.
  local running_tag
  running_tag="$(docker inspect --format '{{.Config.Image}}' rst-ai-copilot-for-qradar-gateway 2>/dev/null)"
  say "${C_BOLD}运行版本${C_RESET}: ${running_tag:-未知}"
  say ""
  say "${C_BOLD}访问地址${C_RESET}:"
  # SITE_ADDR is a space-separated list (IP, hostname, localhost): one URL each.
  local addr
  for addr in ${SITE_ADDR:-<CADDY_SITE_ADDRESS>}; do say "    https://$addr/v2/"; done
  say ""
  if [ "$compose_file" = 'docker-compose.prod.yml' ]; then
    say "${C_BOLD}登录${C_RESET}:"
    if [ -n "$ADMIN_PW" ]; then
      say "    账号 admin    初始口令 ${C_BOLD}${ADMIN_PW}${C_RESET}"
      say "    (同时写在 $(pwd)/$PW_FILE,权限 600)"
      say "    登录后请在「账号」里改口令,改完删掉这个文件。"
    elif [ -f "$PW_FILE" ]; then
      say "    账号 admin,初始口令见 $(pwd)/$PW_FILE(若已在「账号」里改过,以新口令为准)"
    elif grep -qE '^RST_ADMIN_PASSWORD_HASH=.' .env 2>/dev/null; then
      say "    账号 admin,口令是之前设的那个"
    else
      say "    .env 里没有 RST_ADMIN_PASSWORD_HASH —— 出厂密码只能从网关本机登录,浏览器进不来。"
      say "    补一个:docker exec rst-ai-copilot-for-qradar-gateway python -m backend.session_auth '<口令>',"
      say "    把输出写进 .env(\$ 要双写成 \$\$),然后 docker compose up -d"
    fi
    say ""
  fi
  say "${C_BOLD}接下来在网页里配置${C_RESET}(管理员登录后):"
  say "    1. 系统设置 → 填 QRadar Console 地址与 SEC Token,测试连接"
  say "    2. AI 配置 → 添加大模型服务"
  say "    3. 产品激活:可选,企业版才需要 / License: optional, Enterprise only"
  say "    浏览器会提示自签证书,接受即可;生产请换客户自有证书(改 Caddyfile)。"
  say "    访问地址不对:./deploy.sh --site '<域名或IP>'"
  say ""
  say "${C_BOLD}排障${C_RESET}:"
  say "    docker compose -f $compose_file ps"
  say "    docker compose -f $compose_file logs gateway caddy"
  say ""
}

# ───────────────────────────── main ─────────────────────────────
usage() {
  cat <<USAGE
deploy.sh — 一键部署 RST AI Copilot for QRadar(全程不提问)

用法: ./deploy.sh [--site "<域名或IP> ..."] [--yes] [--notes] [--help]

  --site  分析师访问用的域名或 IP(可多个,空格分隔)。不给就自动取
          出口 IP、主机名和 localhost。也可用环境变量 RST_SITE_ADDRESS。
          已部署过时用它改地址,其余配置不动。
  --yes   升级时不再询问(更新说明照样打印)。不在终端里运行时也不询问。
  --notes 只打印这个包相对于在跑版本的更新说明,不做任何改动。

流程:预检 → 加载离线镜像 → 生成 .env(仅机器生成的密钥)→ 启动 → 打印地址与初始口令。
重跑:保留已有 .env,只升级镜像并 up -d。升级前先列出跳过的各版本说明并确认。
QRadar 连接、大模型在网页里配置;license 可选,企业版才需要。

要求(目标主机):
  • bash 4+
  • Docker Engine 24+ 与 Docker Compose v2
  • 同目录下有 docker-compose.prod.yml / docker-compose.sso.yml / Caddyfile / .env.example

离线交付:若同目录有 RST-AI-Copilot-for-QRadar-images*.tar.gz / .tgz / .tar,自动 docker load。
USAGE
}

while [ $# -gt 0 ]; do
  case "$1" in
    -h|--help) usage; exit 0 ;;
    --site)    SITE_ARG="${2:-}"; [ -n "$SITE_ARG" ] || fail "--site 需要一个域名或 IP"; shift 2 ;;
    --site=*)  SITE_ARG="${1#--site=}"; shift ;;
    -y|--yes)  ASSUME_YES=1; shift ;;
    --notes)   NOTES_ONLY=1; shift ;;
    *)         usage >&2; fail "未知参数: $1" ;;
  esac
done

banner "${C_BOLD}RST AI Copilot for QRadar${C_RESET} — 一键部署(包版本 $(compose_default_tag))"

if [ "$NOTES_ONLY" = 1 ]; then print_notes_only; exit 0; fi
trap on_exit EXIT
preflight
upgrade_prompt
load_images_if_present
check_existing_env
write_env
start_stack
