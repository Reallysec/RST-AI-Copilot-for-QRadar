<p align="center">
  <img src="app/frontend/public/product-mark.svg" width="96" height="96" alt="RST AI Copilot for QRadar">
</p>

<h1 align="center">RST AI Copilot for QRadar</h1>

<p align="center">
  <b>用自然语言问你的 QRadar®。</b><br>
  接在你已有的 IBM QRadar 上的私有化 AI 安全运营助手：<br>
  AQL 智能查询、Offense 研判与调查、规则设计。开源、只读、可离线部署，大模型由你自带。
</p>

<p align="center">
  <a href="https://github.com/Reallysec/RST-AI-Copilot-for-QRadar/releases"><img src="https://img.shields.io/github/v/release/Reallysec/RST-AI-Copilot-for-QRadar?label=release&color=0060BE" alt="最新版本"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-AGPL--3.0-0060BE" alt="许可证：AGPL-3.0"></a>
  <img src="https://img.shields.io/badge/IBM%20QRadar-7.5%2B-003D7A?logo=ibm&logoColor=white" alt="IBM QRadar 7.5+">
  <img src="https://img.shields.io/badge/deploy-Docker-2496ED?logo=docker&logoColor=white" alt="Docker 部署">
  <a href="https://reallysec.com/docs/qradar-ai-copilot"><img src="https://img.shields.io/badge/docs-reallysec.com-343741" alt="文档"></a>
</p>

<p align="center">
  <a href="README.md">English</a> · <b>简体中文</b> · <a href="https://reallysec.com/docs/qradar-ai-copilot">文档</a> · <a href="https://github.com/Reallysec/RST-AI-Copilot-for-QRadar/releases">下载</a> · <a href="https://github.com/Reallysec/RST-AI-Copilot-for-QRadar/issues">提交问题</a>
</p>

<p align="center">
  <img src=".github/assets/chat-query-aql.zh.png" alt="智能查询：问题、结果表和生成的 AQL" width="92%">
</p>

## 为什么选 RST AI Copilot for QRadar

- **直接用你现有的 QRadar。** 一个 Docker 网关，接在已有的 Console 旁边。不新建数据存储、不装采集端，通过授权服务 Token 读取事件、流、Offense、规则和日志源。
- **设计上只读。** 每条生成的查询在执行前都校验为只读的 AQL `SELECT`。对 QRadar 唯一的写操作是分析师手动发起的三个 Offense 动作：加备注、关闭、指派。
- **数据留在你的网络里。** 字段脱敏在数据发给模型之前完成。大模型可以接火山方舟、任意 OpenAI 兼容端点，或自建 vLLM / Ollama 实现完全离线。
- **每一步都可追溯。** 每次登录、查询、模型调用、设置变更都是一条可检索的审计事件。

## 快速开始

需要一台 Linux 主机（Docker Engine 24+、Compose v2），能访问 QRadar 7.5+ Console 的 443 端口，一个授权服务 Token，一个 OpenAI 兼容的大模型端点，以及一个给分析师用的域名（[完整系统要求](https://reallysec.com/docs/qradar-ai-copilot/install/requirements)）。

一条命令安装：

```bash
curl -fsSL https://github.com/Reallysec/RST-AI-Copilot-for-QRadar/releases/latest/download/install.sh | sudo bash
```

脚本下载最新的交付包，校验 SHA-256，解压到 `/opt/rst-ai-copilot-for-qradar` 后执行 `deploy.sh`。不需要账号、注册或激活。离线主机可以在有网的机器上加 `--download-only` 下载，再把交付包拷过去。

也可以从 [Releases](https://github.com/Reallysec/RST-AI-Copilot-for-QRadar/releases) 手动下载交付包，然后：

```bash
sha256sum -c RST-AI-Copilot-for-QRadar-<版本>.tar.gz.sha256
tar xzf RST-AI-Copilot-for-QRadar-<版本>.tar.gz
cd RST-AI-Copilot-for-QRadar-<版本> && ./deploy.sh
```

`deploy.sh` 全程不提问：加载镜像、生成密钥和主机指纹，在 Caddy TLS 后面起整个栈，最后打印访问地址和随机生成的 `admin` 初始口令（同时写进 `initial-admin-password.txt`）。打开 `https://<域名>/v2/` 登录后，在「系统设置」填 QRadar Console 地址与 Token，在「AI 配置」添加大模型。自动识别的地址不对时，给 `install.sh` 或 `deploy.sh` 加 `--site <域名或IP>`。

升级、备份、SSO、Token 需要的 QRadar 权限、全部 `.env` 项：[安装文档](https://reallysec.com/docs/qradar-ai-copilot/install/deploy)。

不用官方安装包、从源码构建镜像：

```bash
docker build --build-arg BACKEND_STAGE=backend-plain -t rst-copilot .
```

## 功能

以下能力全部开源，不限用户数、查询量、Offense 数量和模型调用次数。模型由你自带。

- **智能查询**：自然语言生成 AQL，只读 `SELECT` 校验、Ariel 检索全流程、结果表、多轮追问、一键跳转 QRadar Console。
- **Offense 流**：轮询 `/api/siem/offenses`，逐条 AI 摘要、实时推送、处置状态，关闭 / 备注 / 指派写回 QRadar。
- **Offense 研判**：按规则和 Offense 来源聚类，由模型评级、判误报。
- **Offense 调查**：基于 `INOFFENSE()` 事件做一轮取证，给出时间线、MITRE ATT&CK 映射、受影响资产和处置建议。
- **规则设计**：Rule Wizard 测试项、响应、回测 AQL、ATT&CK 映射，并与现网规则查重；规则由你在 QRadar 里创建。
- **平台巡检**：AI 解读部署体检结果（主机、EPS 许可、日志源健康、Offense 积压）。
- **报表**：按需生成运营日报、周报、月报并存档。
- **安全态势**：态势总览、本地审计留痕。
- **账号**：本地用户，管理员、分析员、只读三种角色。
- **隐私控制**：日志源白名单、字段脱敏三档（云端 / 私有 / 离线）、按任务分级的推理强度。
- **通知**：飞书、钉钉、企业微信、Teams、Slack、邮件。

<table>
  <tr>
    <td width="50%"><img src=".github/assets/posture.zh.png" alt="安全态势"></td>
    <td width="50%"><img src=".github/assets/audit.zh.png" alt="审计日志"></td>
  </tr>
</table>

<table>
  <tr>
    <td width="50%"><img src=".github/assets/triage-result-table.zh.png" alt="批量研判队列"></td>
    <td width="50%"><img src=".github/assets/rules-result.zh.png" alt="生成的规则设计"></td>
  </tr>
</table>

## 企业版

适合想让 AI 多干些活，或需要接入公司现有体系的团队：

| | 开源版 | 企业版 |
|---|:---:|:---:|
| [功能](#功能)一节的全部能力 | ✅ | ✅ |
| **自主调查**：AI 多轮检索取证 | — | ✅ |
| **事件报告**和**定时报表** | — | ✅ |
| **单点登录**（OIDC）、**审计转发**到 SIEM（包括 QRadar 自身）、**多模型自动切换** | — | ✅ |
| **离线激活许可证**；更多授权节点另购 | — | ✅ |
| 授权 | AGPL-3.0 | 商业许可，无 AGPL 义务 |

官方安装包里已经带有编译后的企业版模块，默认锁定。管理员在「产品激活」页激活许可证即可解锁，不用重装，也不用迁移数据。[申请 14 天试用](https://console.reallysec.com) · [版本对比](EDITIONS.zh-CN.md)

<p align="center">
  <img src=".github/assets/alerts-investigate-1.zh.png" alt="Offense 调查报告" width="92%">
</p>

**我们的承诺：** 已经开源的功能不会移回企业版，开源版也不会加用户数、查询量、Offense 数量或模型调用量的限制。[全文](EDITIONS.zh-CN.md#开源承诺)

## 架构与数据边界

<p align="center">
  <img src=".github/assets/arch.zh.svg" alt="架构" width="92%">
</p>

- 入站只有分析师浏览器的 443。出站：大模型端点、你的 QRadar Console，以及每天向 GitHub 查一次新版本（`RST_UPDATE_CHECK=0` 可关闭）。只有在线激活的企业版许可证才会连接 `license.reallysec.com`。
- 对 QRadar 只读，只有分析师手动发起的三个 Offense 动作（备注、关闭、指派）例外。不写规则、参考数据或配置。
- 日志源白名单在 Token 自身安全配置文件之外，再限定模型能过滤的范围。
- 字段脱敏在数据发给模型之前完成；离线模式不出网。
- 每次登录、查询、模型调用、设置变更都是一条审计事件，企业版可转发到外部 SIEM（包括 QRadar 自身）。

## 支持的版本

| 组件 | 支持情况 |
|---|---|
| IBM QRadar | 7.5 及以上（REST API 20.0），在 7.6.0 FP1 社区版上验证。7.4（API 16.0）尚未测试 |
| 大模型端点 | 火山方舟、任意 OpenAI 兼容 API、自建 vLLM / Ollama |
| 主机 | Linux，Docker Engine 24+ 与 Docker Compose v2 |

## 支持

- **新版本和安全修复通知**：在本仓库点 Watch › Custom，勾选 Releases 和 Security alerts。
- **使用问题和缺陷**：提交 [issue](https://github.com/Reallysec/RST-AI-Copilot-for-QRadar/issues)。
- **安全漏洞**：请不要公开提 issue，按[安全策略](https://github.com/Reallysec/RST-AI-Copilot-for-QRadar/security/policy)报告。
- **参与贡献**：见[贡献指南](https://github.com/Reallysec/RST-AI-Copilot-for-QRadar/blob/main/CONTRIBUTING.md)。

## 许可证

本仓库的代码以 [GNU AGPL-3.0](LICENSE)（AGPL-3.0-only）授权。官方安装包里的企业版模块不开源，适用[商业许可](LICENSE-COMMERCIAL.md)；付费客户还可以依据商业许可使用核心部分，不承担 AGPL 义务。第三方组件见 [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md)。「RST」「Reallysec」「斯普朗克」和产品标识是[商标](https://github.com/Reallysec/RST-AI-Copilot-for-QRadar/blob/main/TRADEMARKS.md)。

## 商标

IBM 和 QRadar 是 International Business Machines Corporation 在全球多个司法管辖区注册的商标。RST AI Copilot for QRadar 是 Reallysec 的独立产品，与 IBM 无隶属关系，亦未获 IBM 赞助或认可。

© 安徽斯普朗克信息技术有限公司（Anhui Reallysec Information Technology Ltd.）
