# 部署文档 — RST AI Copilot for QRadar

面向实施 / 运维。从零到可用的完整流程,已在干净 Linux 主机全链路验证。
本文是**权威部署指南**;专项细节链接到:
[`SSO.md`](SSO.md)（企业 SSO）· [`CONTENT-SIGNING.md`](CONTENT-SIGNING.md)（内容签名）·
[`BACKUP.md`](BACKUP.md)（备份）· [`LLM-PROVIDERS.md`](LLM-PROVIDERS.md)（多模型）。

---

## 1. 概览

- **形态**:仅 Docker。多服务栈;开源核心以 AGPL-3.0 授权,官方镜像里的企业版模块和许可校验已 Cython 编译,适用商业许可(`LICENSE-COMMERCIAL.md`)。
- **不带 QRadar**:连接客户**已有的 IBM QRadar 7.5+ Console**,通过授权服务 SEC Token 只读接入。
- **网关自有状态**（会话、Offense 副本、审计、通知配置、分析归档）放在数据卷上的一个 SQLite 文件里,不写客户 QRadar。
- **默认单副本、网关自带单账号登录**;多用户切 SSO(见 §12)。

```
分析师浏览器 ──HTTPS(443)──▶  Caddy 反代  ──HTTP(内网)──▶  AI 网关(FastAPI)
                             TLS + 登录                        │
                                                               ├─▶ 大模型端点(火山方舟 / 自建 LLM):443
                                                               ├─▶ 客户 QRadar Console:443（Ariel / Offenses / Rules / 日志源）
                                                               ├─▶ license.reallysec.com:443（激活/心跳,有许可时）
                                                               └─▶ github.com:443（每天查新版本 + 内容包,下载交付包）
```

容器:`rst-ai-copilot-for-qradar-gateway`、`rst-ai-copilot-for-qradar-caddy`。

> 对 QRadar **只读**,唯三写操作是分析师主动点下去的:给 Offense 加备注、关闭 Offense、
> 分配 / 标记 Offense。不写规则、参考数据或任何配置。

---

## 2. 前提

| 项 | 要求 |
|---|---|
| 主机 | Ubuntu 20.04/22.04/24.04（或等价 Linux:RHEL / CentOS / 麒麟 / 统信）,2 vCPU / 4 GB / 20 GB+ |
| 运行时 | Docker Engine 24+ 与 Docker Compose v2 |
| QRadar | 客户已有 **QRadar 7.5+ Console**,网关主机到其 **443** 端口可达 |
| Token | 一个**授权服务 SEC Token**,安全配置覆盖 Ariel、Offenses、Rules、Log Sources(见 §8) |
| LLM | `LLM_API_KEY` / `LLM_BASE_URL` / `LLM_MODEL`(火山方舟或任意 OpenAI 兼容端点) |
| 访问名 | 一个**域名**(勿用裸 IP 作 TLS SNI,见 §3) |
| License | 可选,企业版才需要;绑本机(§9)。不激活即为开源版 |

---

## 3. 防火墙:端口与域名

**入站**（放通到网关主机）：

| 端口 | 协议 | 来源 | 用途 |
|---|---|---|---|
| 443 | TCP | 分析师网段 | `https://<域名>/v2/` —— 唯一入口 |
| 80 | TCP | 分析师网段 | HTTP→HTTPS 跳转（可选） |

> 网关 8000 **不对外**——prod 栈里只在内部 Docker 网络,由 Caddy 反代。
> 云主机记得在**安全组**同步放通 443（本机 ufw/iptables 之外）。

**出站**（网关主机需能访问）：

| 目标 | 端口 | 用途 | 必需 |
|---|---|---|---|
| `license.reallysec.com` | 443 | 激活 + 心跳（有许可时） | 在线激活时（不能访问外网的主机走离线激活,§9;开源版不连） |
| `github.com`、`release-assets.githubusercontent.com` | 443 | 在线更新：每天检查一次新版本和内容包、下载交付包（所有版本） | 用在线更新时（离线激活的主机不连） |
| 大模型端点（如 `ark.cn-beijing.volces.com`） | 443 | 推理 | ✅ |
| 客户 QRadar Console | 443 | AQL/Ariel 查询、Offense、规则、日志源 | ✅ |

> 本产品**不连** Elasticsearch:9200 / Kibana:5601 —— 数据面只有客户 QRadar Console:443。

**站点地址（域名或 IP）**：`CADDY_SITE_ADDRESS` 填分析师访问用的域名或 IP。

用**裸 IP**（如 `https://10.250.1.82/v2/`）也能用:浏览器直连 IP 字面量按 RFC 6066
不发 SNI,Caddy 靠全局 `default_sni` 兜底取证书（`CADDY_DEFAULT_SNI` 缺省回退到站点
地址）。deploy.sh 会自动写好;手工编辑 .env 时,`CADDY_SITE_ADDRESS` 若填了多个
空格分隔的地址,须另外把 `CADDY_DEFAULT_SNI` 设为其中一个（`default_sni` 只接受单值）。

自签名内部 CA 下,浏览器首次访问 IP 仍会弹证书警告,需分发根证书或手动信任。

长期推荐用**内网域名** + `CADDY_SITE_ADDRESS` 配域名:浏览器正常发 SNI,日后换受信
任证书也顺。无内网 DNS 时,给分析师主机加一条 hosts 记录 `<主机IP> copilot.corp.local`。

**前面再套一层反代**（已有统一入口时）:上游指向本产品 Caddy 的 HTTPS 端口即可。若前置
也是 Caddy 2.11+,须在 `reverse_proxy` 里加 `header_up Host {host}`,否则上游收到的 Host
不是站点地址,本产品 Caddy 匹配不到站点,只回空白页。示例:

```
copilot.example.com {
    reverse_proxy https://127.0.0.1:9443 {
        header_up Host {host}
        transport http {
            tls_insecure_skip_verify   # 上游是自签内部 CA 时
        }
    }
}
```

此时 `CADDY_SITE_ADDRESS` 填对外域名（`copilot.example.com`）。

---

## 4. 获取交付包

一体包 `RST-AI-Copilot-for-QRadar-<版本>.tar.gz` = 网关镜像 + 全部部署文件（compose、
Caddyfile、`.env.example`、`deploy.sh`、`deploy/` 更新脚本）。两条取包路径：

**A. 从 GitHub Release（运维标准）**
```bash
gh release download -R Reallysec/RST-AI-Copilot-for-QRadar -p 'RST-AI-Copilot-for-QRadar-*.tar.gz*'   # 最新版
sha256sum -c RST-AI-Copilot-for-QRadar-*.tar.gz.sha256   # 校验完整性
```

**B. 自行构建（有网 Linux 机,产品源码目录）**
```bash
scripts/build-release.sh            # → RST-AI-Copilot-for-QRadar-<版本>.tar.gz [+ .sha256]
```
> 打包/交付走 **Linux**。别从 Windows 工作树直接 tar —— autocrlf 会把 `.sh` 变 CRLF,
> Linux 上跑不了（仓库 `.gitattributes` 已强制 LF,`git clone`/Release 包正常）。

发版流程（厂商侧）：`git tag vX.Y.Z && git push origin vX.Y.Z` → CI 自动构建、打包、
生成 release notes、传 Release。

---

## 5. 安装 Docker（目标主机）

```bash
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER          # 退出重登生效
docker version && docker compose version
```

---

## 6. 一键部署

把交付包拷到目标主机,解压后进目录跑 `deploy.sh`：

```bash
tar xzf RST-AI-Copilot-for-QRadar-<版本>.tar.gz
cd RST-AI-Copilot-for-QRadar-<版本>
./deploy.sh
```

`deploy.sh` 交互引导（已实测流程）：

1. **预检** Docker + 生成 `state/machine-id` 和 `state/server_guid`（license 硬件指纹源,**永不重建**;老安装的 server_guid 会从 `gateway_state` 卷迁出,指纹不变）。
2. **自动 `docker load`** 包内镜像 tar（gateway + caddy）。
3. 选**认证方式**（1 = 网关自带 `/v2` 登录 / 2 = SSO）。
4. 填:LLM url/key/model、**QRadar Console url + SEC Token**、QRadar 版本（7.5 → API 20.0）、**访问域名**、管理员口令。
5. 自动生成内部密钥 + 管理员口令 bcrypt 哈希 → 写 `.env`（权限 600）。
6. `docker compose -f docker-compose.prod.yml up -d` + 等 healthy,打印访问地址 + 管理 token。

**手动备选**（不走交互,交付包是**预构建镜像**,无 Dockerfile,**切勿 `--build`**）：
```bash
docker load -i RST-AI-Copilot-for-QRadar-images-*.tar               # 记下加载出的 gateway tag
cp .env.example .env                                             # 填必填项（见 §16),GATEWAY_IMAGE_TAG=<tag>
mkdir -p state && openssl rand -hex 16 > state/machine-id \
  && cat /proc/sys/kernel/random/uuid > state/server_guid && chmod 644 state/*
docker compose -f docker-compose.prod.yml up -d
```
> `state/machine-id` 与 `state/server_guid` 是容器硬件指纹的两半,**必须是文件**(644,
> 网关以 uid 10001 运行需可读)。缺任一个,docker 会在该处 bind-mount 一个**目录**,
> 激活报「no hardware identifier available」/ 网关起不来 —— 都不是 license 本身的问题。

---

## 7. 冒烟验证

```bash
curl -k https://copilot.corp.local/healthz     # → {"status":"ok"}
curl -k https://copilot.corp.local/readyz      # 看 qradar / qradar_version / license
```

- `/healthz` = 进程存活。
- `/readyz` 就绪时返回 `{"status":"ready","qradar":"ok","qradar_version":"20.0", ...}`。
- 若返回 `503 {"status":"not_ready","qradar":"<原因>"}`：确认 `QRADAR_URL` / `QRADAR_SEC_TOKEN` 正确、Console 443 可达、`QRADAR_API_VERSION` 与 QRadar 版本匹配、证书校验设置正确（§8）。
- `qradar_configured:false` 表示还没配 QRadar,登录后走设置向导即可,属预期。

---

## 8. QRadar 授权服务与安全配置

本产品**不自带 QRadar**:连客户现网 Console,只读 events / flows / offenses / rules /
日志源,写操作只有分析师点下去的「加备注 / 关闭 / 分配 Offense」。

**创建 Token**:在 QRadar 控制台 **Admin → Authorized Services** 新建一个授权服务,
拿到 SEC Token,填 `QRADAR_SEC_TOKEN`;`QRADAR_URL` 填 Console 地址（`https://qradar.corp.local`）。

**安全配置（Security Profile）决定网关能看到哪些日志源与 Offense** —— 建议**单独建一个
只带 Ariel / Offenses / Rules / Log Sources 读权限**的服务,把可见范围收到最小:

| 能力 | 用途 |
|---|---|
| Ariel（AQL） | NL→AQL 智能查询、Offense 调查取证（只读 SELECT） |
| Offenses | Offense 拉取、AI 摘要、关闭 / 备注 / 分配 |
| Rules | 规则副驾:回测、重复检测、ATT&CK 映射 |
| Log Sources | 日志源健康、平台体检、可查范围 |

**API 版本**:QRadar 7.5 → `QRADAR_API_VERSION=20.0`;7.4 → `16.0`。

**证书**:默认校验（`RST_QRADAR_VERIFY_CERTS=true`）。Console 多为自签证书:把签发它的
CA 的 PEM 放进 `./certs/qradar-ca.pem`,`deploy.sh` 发现它会自动写
`RST_QRADAR_CA_CERT=/certs/qradar-ca.pem`（设了 CA 路径即自动开校验）;手工部署自己写这一行。
> ⚠️ **安全**:设 `false` 关掉校验时,SEC Token 走的是未验证的 TLS 通道,网关到 Console
> 路径上的中间人可截取 Token 并读改查询/Offense 数据。网关启动会打印一条
> `qradar_tls_verify_disabled` 告警。只在拿不到 CA、且网段可信时这么做。
> 升级不改已有 `.env`:老部署里写着 `false` 的照旧不校验,要开就按上面放 CA。

**日志源白名单**:在 Token 安全配置之上再收一层 —— `RST_LOG_SOURCE_WHITELIST` 逗号分隔
日志源名或 id,支持 `*` 通配,空 = Token 能看到的全部。这是模型可提及 / 界面可选的边界:

```bash
RST_LOG_SOURCE_WHITELIST=WinCollect @ *,PaloAlto-*,63
```

---

## 9. License 激活（企业版,绑本机）

不激活就是开源版,功能照常可用,不用同意任何协议。要用企业版功能时,管理员浏览器开
`https://copilot.corp.local/v2/` 登录 → License 页。激活前要勾选同意
《企业版商业许可协议》(`LICENSE-COMMERCIAL.md`,每个交付包里都有);同意记录留在网关数据卷
(`/app/state/license_acceptances.jsonl`),管理员可从 `GET /api/admin/license/acceptances` 导出。

**在线**：
1. 粘贴 license key,勾选同意协议。
2. 激活 → 首次激活自动绑定本机 → 状态 `valid`(需要出站 `license.reallysec.com:443`)。

**离线**：
1. 复制 **主机指纹（Host Fingerprint,64 位十六进制）**。
2. 厂商 `issue-offline --fingerprint <指纹> --features ... --with-keyring` 签发。
3. License 页“离线激活”上传 token 文件,勾选同意协议 → 本地校验+解锁,全程不联网。

> ⚠️ **永不重建 `state/machine-id` / `state/server_guid`** —— 换文件 = 换硬件,license 要重激活。
> 命令行等价:`curl -k -u analyst:<口令> https://.../api/license/server-guid`（或 `.../host-fingerprint`）。

---

## 10. 访问

```
https://copilot.corp.local/v2/
```
用 `admin` + 口令在 `/v2` 表单登录。首次自签证书需在浏览器接受（生产请换客户自有证书,改 Caddyfile）。

> 出厂密码 `admin / Admin@123` 已写在文档里,只允许从网关所在机器登录,经 Caddy 进来的
> 一律被拒;生产环境务必用 `RST_ADMIN_PASSWORD_HASH` 定死口令（§16）。网关每次启动会就此告警,直到你改掉。

---

## 11. 在线更新 / 回滚

在线更新分两段（签名 + 健康门控）：

1. **网关侧**（下载暂存）：网关每天去公开仓库 GitHub Releases 查一次新版本（所有版本同一条路,
   不经过 license 服务器;离线激活的主机不出网）→ License/更新页触发下载,或
   `POST /api/admin/release/download`（点下载时会再查一次）。`release_store` 验签 + 交付包 sha256,
   从交付包里取出镜像和 `rst-update.sh`,fail-closed 写入 `./release/staging`。
   同一次检查也会取公开仓库 `content` 预发布里的签名内容包,比当前新才验签应用。
   设 `RST_CONTENT_AUTO_APPLY=0` 可关闭这一步（不再请求 GitHub），内容包只走管理页离线导入。
   设 `RST_UPDATE_CHECK=0` 则完全不联系更新源（程序版本和内容包都不查），只用离线包升级。
2. **主机侧**（安装）：
   ```bash
   ./deploy/rst-update.sh              # 载暂存镜像 → 切 GATEWAY_IMAGE_TAG → 健康探测
   ./deploy/rst-update.sh --rollback   # 回上一版
   ```
   `/healthz` 连续 3 次 200 才算成功,否则**自动回滚**。license 状态在 `state/` +
   `gateway_state` 卷,不丢。

### 11.1 从 1.1.15 及以前升级（一次性手动）

1.1.16 起交付包、镜像和容器统一改名为 `RST-AI-Copilot-for-QRadar` /
`rst-ai-copilot-for-qradar-*`。1.1.15 及以前的网关按旧文件名下载,**在线更新会失败（下载报 404）**,
需要手动升级一次,之后照常在线更新:

```bash
curl -fsSL https://github.com/Reallysec/RST-AI-Copilot-for-QRadar/releases/latest/download/install.sh | sudo bash
```

install 脚本发现老目录 `/opt/rst-qradar-ai-copilot` 里有 `.env` 就**原地升级**,不会换到新目录
`/opt/rst-ai-copilot-for-qradar`。离线主机:把新交付包解压到原目录,再在原目录执行 `./deploy.sh`。

- **不要**把老目录改名或搬到新目录:compose 项目名取自目录名,数据卷跟着它;`state/` 里还有
  server_guid 和 machine-id,换目录等于数据像丢了、主机指纹也变了,许可要重新激活。
- 升级时 compose 会删掉旧名容器、按新名重建,数据卷不变。之后 `docker exec` 等命令用新容器名
  `rst-ai-copilot-for-qradar-gateway`。

---

## 12. 多用户

两条路,按客户有没有 IdP 选一条。**不要同时开** —— 开了 SSO 就由 IdP 说了算,
网关自带的密码登录会在启动时被拒绝。

### 12.1 客户没有 IdP：网关自己管账号

账号存在一个**独立 Postgres** 里。不写客户的 QRadar —— 对客户 QRadar 的
只读承诺不因为要管人就作废。prod compose 自带 `userdb` 服务备用:

```bash
# .env
RST_USER_DB_PASSWORD=<32 位随机串>
RST_USER_DB_URL=postgresql://rst:<同上>@userdb:5432/rst_users
```

```bash
docker compose -f docker-compose.prod.yml up -d userdb gateway caddy
```

客户自己有 Postgres 的话,把 `RST_USER_DB_URL` 指过去,别起 `userdb` 服务。

首次启动会建表,并把 `RST_ADMIN_USERNAME` / `RST_ADMIN_PASSWORD_HASH` 这个
账号写成第一个管理员 —— 所以从单账号部署升上来的,原来的口令照旧能进,不
需要另想一套凭据。**没有迁移脚本,也不需要执行任何 SQL。**

之后管理员在 `/api/users` 增删账号、改角色、停用。停用和改角色**立即生效**,
被改的人不用重新登录。

### 12.2 客户有 IdP：SSO

改用 `docker-compose.sso.yml`（Caddy → oauth2-proxy + IdP → 网关）。设
`RST_SSO_ENABLED=true` + `RST_SSO_ENFORCE=true` + `RST_GATEWAY_SHARED_SECRET`,
在 IdP 注册 OIDC client,回调 URI 填 `https://<站点>/oauth2/callback`。账号
由 IdP 管,`RST_USER_DB_URL` 不起作用。完整配置见 [`SSO.md`](SSO.md)。

许可证失效时 SSO 停用,退回本地管理员口令登录,见 [`SSO.md`](SSO.md) §5。

### 12.3 三档角色

| 角色 | 能做什么 |
|---|---|
| `admin` 管理员 | 全部,含用户管理、设置、Provider、日志源白名单等管理操作 |
| `analyst` 分析员 | 除管理操作外的全部,含查询、执行、调查、归档、保存,以及三项 Offense 写操作 |
| `viewer` 只读 | 只读。除登录 / 登出 / 改自己口令外,任何写请求一律 403 |

只读是**按 HTTP 方法**在网关拦的,不是逐个接口挂的开关 —— 所以对每一个写接口
都成立,包括以后新增的。

SSO 部署下角色来自 IdP 组:

```bash
RST_RBAC_ADMIN_GROUPS=soc-admins
RST_RBAC_ANALYST_GROUPS=soc-l1,soc-l2
RST_RBAC_VIEWER_GROUPS=auditors
```

一个人在多个组里,取最高的那一档。一个组都不在 = 不给角色,行为跟启用角色前
一样(能写,不能管)。要真正落实只读,把组写进 `RST_RBAC_VIEWER_GROUPS`;
或者设 `RST_RBAC_DEFAULT_ROLE=viewer`(也可以是 `analyst`),让不在任何映射组里
的人默认只读。填了别的值按 `viewer` 处理。

---

## 13. 备份

纳入备份：
- `./state/`（machine-id + server_guid —— 指纹的两半,丢了 license 要重激活）
- `gateway_state` 卷（网关状态 SQLite `copilot.db`:会话、Offense 副本、审计、通知配置、分析归档 —— 全在这一个文件里,备份 = 拷文件）
- `userdb_data` 卷（**账号表**,启用 12.1 时;丢了等于所有人退回只剩首管理员）

> 客户 QRadar 的数据由客户按其自身策略备份,不在本产品备份范围内。

脚本:`scripts/backup.sh` / `scripts/restore.sh`。详见 [`BACKUP.md`](BACKUP.md)。

---

## 14. 可选模块

- **平台体检 / 平台运维副驾**（读部署健康:主机、EPS 许可、日志源健康、Offense 积压,
  由模型给出研判）：开源版即有,无需单独部署,配好 QRadar 即用。阈值见 §16 附录。
- **内容签名**（专用 key 签内容包/在线发布）：默认不启用,基础产品用镜像内置
  license 公钥回落即可。启用见 [`CONTENT-SIGNING.md`](CONTENT-SIGNING.md)。

---

## 15. 故障排查

| 症状 | 排查 |
|---|---|
| 打不开 `/v2/` | `docker compose -f docker-compose.prod.yml logs caddy gateway`;确认入站 443、`CADDY_SITE_ADDRESS` 用域名 |
| HTTPS 握手失败（裸 IP,TLS internal error） | 确认 caddy 传入了 `CADDY_DEFAULT_SNI`（多地址站点须显式设为其一）;`docker restart rst-ai-copilot-for-qradar-caddy` 生效（`admin off`,reload 不可用） |
| `/readyz` `not_ready` / `qradar` 非 ok | `QRADAR_URL` / `QRADAR_SEC_TOKEN` 是否正确、Console 443 是否可达、`QRADAR_API_VERSION` 是否匹配版本、自签证书是否误开了校验（§8） |
| 激活报“无法连接 license 服务器” | 出站到 `license.reallysec.com:443` 是否放通;不能访问外网的主机走离线激活（§9） |
| 查询报错 / 空 | QRadar 连通?Token 安全配置 / `RST_LOG_SOURCE_WHITELIST` 是否漏了目标日志源;LLM key/endpoint 是否正确 |
| Offense 看不到 / 拉不全 | Token 安全配置是否覆盖 Offenses;`RST_OFFENSE_INGEST_LOOKBACK` 回看窗口、`RST_OFFENSE_MIN_MAGNITUDE` 阈值 |
| 更新后异常 | `./deploy/rst-update.sh --rollback` 回滚 |
| license 突然失效 | 是否重建过 `state/machine-id` / `state/server_guid`?（换文件=换硬件） |

---

## 16. 附录:`.env` 关键项

```bash
# —— LLM（必填）——
LLM_API_KEY=<key>
LLM_BASE_URL=https://ark.cn-beijing.volces.com/api/v3
LLM_MODEL=<model 或 endpoint id>

# —— 客户 QRadar Console（必填,本栈不带 QRadar）——
QRADAR_URL=https://qradar.corp.local
QRADAR_SEC_TOKEN=<Admin → Authorized Services 生成的 SEC Token>
QRADAR_API_VERSION=20.0                  # 7.5 → 20.0;7.4 → 16.0
RST_QRADAR_VERIFY_CERTS=true             # 拿不到 CA 才设 false(Token 走未校验的 TLS)
# RST_QRADAR_CA_CERT=/certs/qradar-ca.pem  # 自签 Console:CA 的 PEM 放 ./certs 并取消注释
RST_LOG_SOURCE_WHITELIST=WinCollect @ *,PaloAlto-*   # 安全:模型只能查这些日志源;空=Token 可见全部

# —— AQL 执行预算（可选,不设走默认）——
# RST_AQL_TIMEOUT_SECONDS=120            # 单条 AQL 执行预算(秒)
# RST_AQL_MAX_ROWS=1000                  # 行数硬上限
# RST_AQL_DEFAULT_WINDOW_MINUTES=60      # 没写时间时的默认窗口(分钟)

# —— Offense 同步（配好 QRadar 后默认开）——
# RST_OFFENSE_INGEST_ENABLED=1
# RST_OFFENSE_INGEST_INTERVAL_SECONDS=30
# RST_OFFENSE_INGEST_LOOKBACK=7d         # 首次同步回看多久
# RST_OFFENSE_MIN_MAGNITUDE=0            # 低于此 magnitude(0-10)的 Offense 不入库不推送

# —— 网关自有状态（SQLite,gateway_state 卷）——
# RST_STATE_DB=/app/state/copilot.db
RST_AUDIT_ENABLED=true                   # 安全产品,建议开
# RST_AUDIT_RETENTION_DAYS=180

# —— 网关认证（必填,各 32+ 随机串）——
RST_GATEWAY_SHARED_SECRET=<openssl rand -hex 32>
RST_ADMIN_TOKEN=<openssl rand -hex 32>

# —— Caddy 反代（必填）——
CADDY_SITE_ADDRESS=copilot.corp.local    # 域名或 IP 均可
# CADDY_DEFAULT_SNI=                      # 留空回退到站点地址;站点填多个地址时设为其一(裸 IP 访问必需)
# 登录走网关自带 /v2 表单(默认 admin / Admin@123);生产改口令用下面的
# RST_ADMIN_PASSWORD_HASH,Caddy 不再有 Basic Auth 弹窗。
RST_ADMIN_PASSWORD_HASH=<docker compose exec gateway python -m backend.session_auth 'PWD'>

# —— 平台体检阈值（可选）——
# RST_PLATFORM_EPS_WARN_PCT=85
# RST_PLATFORM_EPS_FAIL_PCT=100
# RST_PLATFORM_STALE_WARN_H=6
# RST_PLATFORM_OFFENSE_WARN=200
```

> `deploy.sh` 会自动生成密钥 + bcrypt 哈希 + machine-id;手动填时以上为最小集。
> 更多可选项（多模型故障转移、通知渠道、运营报告、SSO）见 `.env.example` 内联注释与各专项文档。
