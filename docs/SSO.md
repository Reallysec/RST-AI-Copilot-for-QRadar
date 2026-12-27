# RST AI Copilot for QRadar — 企业 SSO 部署

读者:客户运维 / 实施工程师。

默认的 `docker-compose.prod.yml` 用网关自带的 `/v2` 表单登录(单账号)。
本文档介绍**企业 SSO** 形态:分析师用各自的企业账号登录,网关知道**每个用户是谁**
(审计可追溯到人;Offense 备注 / 关闭 / 分配等动作在网关审计里记到具体分析师,
在 QRadar 侧仍显示为 `QRADAR_SEC_TOKEN` 所属的授权服务账号)。

---

## 1. 架构(forward-auth)

```
分析师浏览器
   │  HTTPS
   ▼
Caddy(TLS 终结)
   │
   ▼
oauth2-proxy ──OIDC──► 企业 IdP(Entra / Okta / Keycloak …)
   │  注入已验证身份头 X-Forwarded-Email / User / Groups
   ▼
AI 网关
```

- **oauth2-proxy** 是一个成熟的 OIDC 反向代理。未登录的请求被重定向到 IdP;
  登录成功后,它把已验证身份作为请求头注入,转发给网关。
- **网关不自己实现登录**——它只信任 oauth2-proxy 注入的身份头。信任成立的前提:
  ① oauth2-proxy 会用会话里的已验证身份**覆盖**这些头,客户端无法伪造;
  ② 网关只在代理链内部可达(`SharedSecretMiddleware` 拒掉任何不带共享密钥的 `/api/*`)。
- 协议无关:网关只认身份头。换一个会注入身份头的前置代理,就能支持 SAML / LDAP
  (见 §6)。

文件:`docker-compose.sso.yml`、`Caddyfile.sso`、`keycloak/realm-rst.json`。

---

## 2. 快速开始 — 自带 Keycloak 演示

`docker-compose.sso.yml` 内置一个 Keycloak(`--profile bundled-idp`),开箱即可演示:

```bash
# 仓库检出内演示:compose 不再带 build:(交付包是 prebuilt 镜像、无 Dockerfile),
# 所以先自己构建一个 dev tag。
docker build -t rst-ai-copilot-for-qradar-gateway:dev .
# 许可指纹的两半,只生成一次,以后别重新生成
mkdir -p state && openssl rand -hex 16 > state/machine-id
(uuidgen 2>/dev/null || cat /proc/sys/kernel/random/uuid) | tr 'A-Z' 'a-z' > state/server_guid
{ echo "RST_GATEWAY_SHARED_SECRET=$(openssl rand -hex 32)"
  echo "OAUTH2_PROXY_COOKIE_SECRET=$(openssl rand -base64 32 | tr '+/' '-_')"
  echo "CADDY_SITE_ADDRESS=localhost"; } > .env
GATEWAY_IMAGE_TAG=dev docker compose -f docker-compose.sso.yml --profile bundled-idp up -d
```

浏览器打开 `https://localhost/`(Caddy 自签证书,首次需在浏览器里确认)→ 自动跳转 Keycloak 登录页。
测试账号:**analyst / analyst123**。登录后回到产品,右上角显示当前用户 + 登出。

必须经 Caddy 进入:共享密钥由 Caddy 注入,绕过它的请求能过 IdP 登录,但所有 `/api/*` 都会被拒(401)。
所以 oauth2-proxy 不在主机上发布端口。

点「登出」会先清掉 oauth2-proxy 的会话,再跳到 Keycloak 结束 IdP 会话(Keycloak 会问一次「是否登出」),
下次打开要重新输入口令。

> 自带 Keycloak 的 realm(`keycloak/realm-rst.json`)是**起步模板**:client secret、
> `redirectUris: ["*"]`、`sslRequired: none` 都是演示值。投产前务必收紧,或直接
> 改用客户已有 IdP(§3)。

---

## 3. 生产 — 对接客户 IdP

客户已有 IdP(Azure Entra ID / Okta / 自有 Keycloak)时,**不要**用 `--profile
bundled-idp`,改为让 oauth2-proxy 指向客户 IdP。

1. 在客户 IdP 注册一个 OIDC 应用(机密客户端 / confidential client):
   - 回调 URI:`https://<你的站点>/oauth2/callback`
   - 拿到 `client_id` / `client_secret` / `issuer_url`。
2. 在项目根 `.env` 填写:

```bash
OIDC_ISSUER_URL=https://login.microsoftonline.com/<tenant>/v2.0   # IdP 的 issuer
OIDC_CLIENT_ID=<client id>
OIDC_CLIENT_SECRET=<client secret>
OAUTH2_PROXY_SKIP_OIDC_DISCOVERY=false        # 真实 IdP 用标准 discovery
OAUTH2_PROXY_COOKIE_SECRET=<openssl rand -base64 32 | tr '+/' '-_'>
OAUTH2_PROXY_REDIRECT_URL=https://<你的站点>/oauth2/callback
# 登出时要跳去的 IdP 主机(带端口就写 host:port);不填则登出后下次打开会自动登录回去
OAUTH2_PROXY_WHITELIST_DOMAINS=login.microsoftonline.com
# IdP 的登出(end-session)地址;Keycloak 不用填(默认按 OIDC_ISSUER_URL 拼出),
# 其他 IdP 填它的地址,最多带一个查询参数
OIDC_LOGOUT_URL=https://login.microsoftonline.com/<tenant>/oauth2/v2.0/logout
CADDY_SITE_ADDRESS=<你的站点>
RST_GATEWAY_SHARED_SECRET=<openssl rand -hex 32>
```

3. 启动(不带 `--profile bundled-idp`,Keycloak 不会启动):

```bash
# 先用 ./deploy.sh 装好(它会加载镜像、把 GATEWAY_IMAGE_TAG 写进 .env),再填上面的变量,然后换成 SSO 的 compose:
docker compose -f docker-compose.prod.yml down      # 不要加 -v
docker compose -f docker-compose.sso.yml up -d
# 之后重跑 ./deploy.sh 时,.env 里有 OIDC_ISSUER_URL 就沿用 SSO 的 compose。
# SSO 用单独的状态卷:换过来后用本地管理员登录(见 §5),重新激活许可证、重配 QRadar 连接和大模型。
```

---

## 4. 关键环境变量

| 变量 | 说明 |
|---|---|
| `OIDC_ISSUER_URL` | IdP 的 OIDC issuer |
| `OIDC_CLIENT_ID` / `OIDC_CLIENT_SECRET` | 在 IdP 注册的客户端凭据 |
| `OAUTH2_PROXY_SKIP_OIDC_DISCOVERY` | 真实 IdP 设 `false`(标准发现);自带 Keycloak 演示用 `true`(分离 URL,见 compose 注释) |
| `OAUTH2_PROXY_COOKIE_SECRET` | 会话 cookie 加密密钥,`openssl rand -base64 32 \| tr '+/' '-_'` |
| `OAUTH2_PROXY_REDIRECT_URL` | `https://<站点>/oauth2/callback`,须与 IdP 注册一致 |
| `OAUTH2_PROXY_COOKIE_SECURE` / `OAUTH2_PROXY_REVERSE_PROXY` | compose 默认 `true`(始终在 Caddy 的 HTTPS 后面),一般不用改 |
| `OAUTH2_PROXY_WHITELIST_DOMAINS` | 登出时允许跳转的 IdP 主机,带端口写 `host:port`;默认 `localhost:18081`(自带 Keycloak) |
| `OIDC_LOGOUT_URL` | IdP 的登出地址。默认按 `OIDC_ISSUER_URL` 拼 Keycloak 的 `/protocol/openid-connect/logout`;其他 IdP 必填,最多带一个查询参数 |
| `RST_SSO_LOGOUT_URL` | 网关:前端「登出」链接,默认 `/oauth2/sign_out?rd=<OIDC_LOGOUT_URL>`,一般不用改 |
| `RST_SSO_ENABLED` | 网关:`true` 时前端显示用户+登出(compose 已设) |
| `RST_SSO_ENFORCE` | 网关:`true` 时所有受控 `/api/*` 必须带已验证身份,否则 401(compose 默认 `true`) |
| `RST_SSO_USER_HEADER` / `RST_SSO_GROUPS_HEADER` | 可选:网关读取身份的请求头名,设了就**取代**默认的 `X-Forwarded-Email` / `X-Forwarded-User` 与 `X-Forwarded-Groups`。前置代理用别的头名时(如 nginx `auth_request` 的 `X-Auth-Request-*`)必须设,且该代理必须覆盖客户端自带的同名头 |

---

## 5. 网关如何用身份

- **审计**:每条审计事件的 `user` 字段来自 SSO 身份(可信)——追溯到具体的人。
- **`/api/me`**:前端调它显示当前登录用户与登出链接(`RST_SSO_LOGOUT_URL`:先清 oauth2-proxy 会话,再结束 IdP 会话)。
- **强制**:`RST_SSO_ENFORCE=true` 时,缺身份的受控 `/api/*` 直接 401 —— 防止
  代理配置漏注入身份头导致"匿名"调用。
- **许可证失效时**(到期超过宽限期、被吊销、心跳长期失败):SSO 停用。用户仍要先过
  IdP,然后网关要求本地账号登录,只有 `.env` 里的 `RST_ADMIN_USERNAME` /
  `RST_ADMIN_PASSWORD_HASH` 能进。管理员用它登录、重新激活,SSO 随即恢复。首次激活
  也是这样登录,所以请确认这个口令已设置并有人保管。
- 用户的 IdP **组**经 `groups` claim 进入身份的 `roles`,写进审计。
  > 组 → 角色:`RST_RBAC_ADMIN_GROUPS` / `RST_RBAC_ANALYST_GROUPS` /
  > `RST_RBAC_VIEWER_GROUPS`(compose 已透传);不在任何映射组里的人默认能写、不能管,
  > 设 `RST_RBAC_DEFAULT_ROLE=viewer` 可改为默认只读。只有管理员组能改设置 / LLM
  > provider;判定模型见 `SECURITY.md` §2.1。按功能 / 日志源的细粒度权限未做。

---

## 6. 传统 AD 域(LDAP 用户联邦)

分析师用 **AD/LDAP 域账号**登录:Keycloak 通过**用户联邦**对接目录,登录时做
LDAP 绑定校验,再正常出 OIDC 给 oauth2-proxy —— 网关与 oauth2-proxy 不变。

**自带演示**:`--profile bundled-idp` 内置一个 OpenLDAP(`keycloak/ldap-seed.ldif`
种子),`realm-rst.json` 已配好 LDAP 联邦。演示账号:**analyst.ldap / Ldap123!**
(该账号只在 LDAP 里、Keycloak 中没有,登录成功即证明联邦生效)。

**对接客户真实目录**:改 `realm-rst.json` 里 `components` → `corp-ad-ldap` 的
`config`,或在 Keycloak 管理台 → User Federation 配置。**微软 AD** 的关键差异:

| 字段 | OpenLDAP(演示) | 微软 Active Directory |
|---|---|---|
| `vendor` | `other` | `ad` |
| `connectionUrl` | `ldap://openldap:389` | `ldaps://dc.corp.local:636`(建议 LDAPS) |
| `usernameLDAPAttribute` | `uid` | `sAMAccountName`(或 `userPrincipalName`) |
| `rdnLDAPAttribute` | `uid` | `cn` |
| `uuidLDAPAttribute` | `entryUUID` | `objectGUID` |
| `userObjectClasses` | `inetOrgPerson, organizationalPerson` | `person, organizationalPerson, user` |
| `bindDn` | `cn=admin,dc=rst,dc=local` | 一个 AD 服务账号的 DN |

> 组 → 角色:再加一个 `group-ldap-mapper`,把 AD 安全组映射进 `groups` claim,
> 随 OIDC 进入审计的 `roles`。

---

## 7. 传统 SSO(SAML 2.0 身份代理)

客户已有 **SAML 2.0 IdP**(ADFS / 其他)时,Keycloak 作为 **SAML SP** 做身份代理:
SAML 登录 → Keycloak 校验断言 → 转成 OIDC 给 oauth2-proxy —— 下游链路不变。

**自带演示**:`realm-saml-idp.json` 是一个充当"客户 SAML IdP"的 Keycloak realm,
`realm-rst.json` 的 `identityProviders` 已配好对它的代理。登录页会多出一个
**「Corp SAML 登录」** 按钮。演示账号:**saml.user / Saml123!**。

**对接客户真实 SAML IdP**:Keycloak 管理台 → Identity Providers → 添加 SAML v2.0
→ **从客户 IdP 的元数据 URL/文件导入**(自动填好 SSO URL、实体 ID、签名证书)。
生产务必:`validateSignature: true` + 导入 IdP 签名证书;按客户断言里的属性名配好
`email` / 姓名的 identity-provider 属性映射。

> ADFS 既讲 SAML 也讲 WS-Fed —— 走 SAML 接入即可,配置同上。

---

## 8. 排错

| 现象 | 排查 |
|---|---|
| 登录后仍循环跳转 IdP | `OAUTH2_PROXY_REDIRECT_URL` 与 IdP 注册的回调 URI 不一致;cookie 域/`COOKIE_SECURE` 与实际 scheme 不符 |
| 登录成功但右上角不显示用户 | `/api/me` 看 `authenticated`;若 `false`,代理未注入身份头 —— 查 oauth2-proxy 的 `pass-user-headers`,或用 `RST_SSO_USER_HEADER` 指定头名 |
| oauth2-proxy 启动报 OIDC discovery 失败 | `OIDC_ISSUER_URL` 不可达或 issuer 不匹配;自带 Keycloak 注意 `KC_HOSTNAME` 与 issuer 一致 |
| 受控接口 401 "缺少已验证身份" | `RST_SSO_ENFORCE=true` 但请求未经 SSO 代理;确认走的是 oauth2-proxy 入口 |
| 点了登出,再打开又自动登录 | 只清了 oauth2-proxy 的会话,IdP 会话还在。oauth2-proxy 日志有 `domain / port not in whitelist` 时,把 IdP 主机(`host:port`)加进 `OAUTH2_PROXY_WHITELIST_DOMAINS`;非 Keycloak 的 IdP 还要设 `OIDC_LOGOUT_URL` |
| 能登录,但页面上所有数据都 401 "Missing or invalid shared secret" | 没经 Caddy 进入(共享密钥由 Caddy 注入);用 `https://<CADDY_SITE_ADDRESS>/` 打开 |
