<p align="center">
  <img src="app/frontend/public/product-mark.svg" width="96" height="96" alt="RST AI Copilot for QRadar">
</p>

<h1 align="center">RST AI Copilot for QRadar</h1>

<p align="center">
  <b>Ask your QRadar® in plain language.</b><br>
  A self-hosted AI copilot for security operations on the IBM QRadar you already run:<br>
  AQL search, offense triage and investigation, rule designs. Open source, read-only, air-gap ready, your own model.
</p>

<p align="center">
  <a href="https://github.com/Reallysec/RST-AI-Copilot-for-QRadar/releases"><img src="https://img.shields.io/github/v/release/Reallysec/RST-AI-Copilot-for-QRadar?label=release&color=0060BE" alt="Latest release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-AGPL--3.0-0060BE" alt="License: AGPL-3.0"></a>
  <img src="https://img.shields.io/badge/IBM%20QRadar-7.5%2B-003D7A?logo=ibm&logoColor=white" alt="IBM QRadar 7.5+">
  <img src="https://img.shields.io/badge/deploy-Docker-2496ED?logo=docker&logoColor=white" alt="Deploy with Docker">
  <a href="https://reallysec.com/en/docs/qradar-ai-copilot"><img src="https://img.shields.io/badge/docs-reallysec.com-343741" alt="Documentation"></a>
</p>

<p align="center">
  <b>English</b> · <a href="README.zh-CN.md">简体中文</a> · <a href="https://reallysec.com/en/docs/qradar-ai-copilot">Docs</a> · <a href="https://github.com/Reallysec/RST-AI-Copilot-for-QRadar/releases">Download</a> · <a href="https://github.com/Reallysec/RST-AI-Copilot-for-QRadar/issues">Report an issue</a>
</p>

<p align="center">
  <img src=".github/assets/chat-query-aql.en.png" alt="Smart query: question, result table and the generated AQL" width="92%">
</p>

## Why RST AI Copilot for QRadar

- **Works with the QRadar you have.** One Docker gateway next to your existing Console. No new data store, no agents; it reads events, flows, offenses, rules and log sources through an authorized-service token.
- **Read-only by design.** Every generated query is validated as a read-only AQL `SELECT` before it runs. The only writes to QRadar are three analyst-initiated offense actions: add a note, close, assign.
- **Your data stays in your network.** Field masking runs before anything reaches the model. Point it at Volcengine Ark, any OpenAI-compatible endpoint, or a local vLLM / Ollama for fully air-gapped operation.
- **Every step is accountable.** Each login, query, model call and settings change is an audit event you can search.

## Quick start

You need a Linux host with Docker Engine 24+ and Compose v2, network access to a QRadar 7.5+ Console on 443, an authorized-service token, an OpenAI-compatible LLM endpoint, and a hostname for the analysts ([full requirements](https://reallysec.com/en/docs/qradar-ai-copilot/install/requirements)).

Install with one command:

```bash
curl -fsSL https://github.com/Reallysec/RST-AI-Copilot-for-QRadar/releases/latest/download/install.sh | sudo bash
```

The script downloads the latest bundle, checks its SHA-256, unpacks it into `/opt/rst-ai-copilot-for-qradar` and runs `deploy.sh`. No account, registration or activation is needed. On an air-gapped host, run it elsewhere with `--download-only` and carry the bundle over.

Or download the bundle from [Releases](https://github.com/Reallysec/RST-AI-Copilot-for-QRadar/releases) yourself:

```bash
sha256sum -c RST-AI-Copilot-for-QRadar-<version>.tar.gz.sha256
tar xzf RST-AI-Copilot-for-QRadar-<version>.tar.gz
cd RST-AI-Copilot-for-QRadar-<version> && ./deploy.sh
```

`deploy.sh` asks nothing: it loads the images, generates secrets and the host fingerprint, starts the stack behind Caddy TLS and prints the address and a random initial `admin` password (also saved to `initial-admin-password.txt`). Open `https://<hostname>/v2/`, sign in, and set the QRadar Console and token under **Settings** and the LLM under **AI settings**. Pass `--site <hostname or IP>` to `install.sh` or `deploy.sh` if the detected address is wrong.

Upgrade, backup, SSO, the token's QRadar permissions and every `.env` key: [installation docs](https://reallysec.com/en/docs/qradar-ai-copilot/install/deploy).

To build the image from this source instead of installing the official bundle:

```bash
docker build --build-arg BACKEND_STAGE=backend-plain -t rst-copilot .
```

## Features

Everything below is open source, with no limit on users, queries, offenses or model calls. You bring your own model.

- **Smart query**: natural language to AQL, read-only `SELECT` validation, Ariel search lifecycle, result tables, multi-turn follow-ups, a deep link into the QRadar Console.
- **Offense feed**: offenses polled from `/api/siem/offenses`, an AI summary per offense, a live stream, dispositions, and close / note / assign written back to QRadar.
- **Offense triage**: clusters offenses by rule and offense source, with model-scored severity and false-positive verdicts.
- **Offense investigation**: one round of evidence from the offense's `INOFFENSE()` events, then a timeline, MITRE ATT&CK mapping, affected assets and actions.
- **Rule designs**: Rule Wizard tests, response, back-test AQL, ATT&CK mapping and a duplicate check against live rules. You create the rule in QRadar.
- **Platform checkup**: an AI reading of the deployment check (hosts, EPS licence, log-source health, offense backlog).
- **Reports**: daily, weekly and monthly operations reports, generated on demand and archived.
- **Posture**: security posture overview and a local audit trail.
- **Accounts**: local users with administrator, analyst and read-only roles.
- **Privacy controls**: log-source whitelist, field masking (cloud / private / air-gapped) and per-task reasoning levels.
- **Notifications**: Feishu, DingTalk, WeCom, Teams, Slack and email.

<table>
  <tr>
    <td width="50%"><img src=".github/assets/posture.en.png" alt="Security posture"></td>
    <td width="50%"><img src=".github/assets/audit.en.png" alt="Audit log"></td>
  </tr>
</table>

<table>
  <tr>
    <td width="50%"><img src=".github/assets/triage-result-table.en.png" alt="Batch triage queue"></td>
    <td width="50%"><img src=".github/assets/rules-result.en.png" alt="Generated rule design"></td>
  </tr>
</table>

## Enterprise edition

For teams that want the AI to do more of the legwork, or that have to fit into an organisation:

| | Open source | Enterprise |
|---|:---:|:---:|
| Everything under [Features](#features) | ✅ | ✅ |
| **Autonomous investigation**: the AI gathers evidence over several rounds | — | ✅ |
| **Incident reports** and **scheduled reports** | — | ✅ |
| **Single sign-on** (OIDC), **audit forwarding** to a SIEM (including QRadar itself), **failover** between models | — | ✅ |
| **Offline license activation**; more licensed nodes, sold separately | — | ✅ |
| License | AGPL-3.0 | Commercial, no AGPL obligations |

The official bundle already contains the Enterprise modules, compiled and locked. An administrator unlocks them on the **License** page: no reinstall, no data migration. [Start a 14-day trial](https://console.reallysec.com) · [Compare the editions](EDITIONS.md)

<p align="center">
  <img src=".github/assets/alerts-investigate-1.en.png" alt="Offense investigation report" width="92%">
</p>

**Our commitment:** we will never move a feature that is open source back into Enterprise, and we will never cap users, queries, offenses or model calls in the open source edition. [Full text](EDITIONS.md#open-source-commitment)

## Architecture and data boundary

<p align="center">
  <img src=".github/assets/arch.en.svg" alt="Architecture" width="92%">
</p>

- Ingress: the analyst browser on 443 only. Egress: the LLM endpoint, your QRadar Console, and a daily check for new releases on GitHub (`RST_UPDATE_CHECK=0` turns it off). Only an online-activated Enterprise license contacts `license.reallysec.com`.
- Read-only on QRadar apart from three analyst-initiated offense actions (note, close, assign). No rule, reference-data or configuration writes.
- The log-source whitelist bounds what the model may filter on, on top of the token's own security profile.
- Field masking runs before anything reaches the model; in air-gapped mode nothing leaves the network.
- Every login, query, model call and settings change is an audit event, which the Enterprise edition can forward to an external SIEM (including QRadar itself).

## Supported versions

| Component | Supported |
|---|---|
| IBM QRadar | 7.5 and later (REST API 20.0), verified on 7.6.0 FP1 Community Edition. 7.4 (API 16.0) has not been tested yet |
| LLM endpoint | Volcengine Ark, any OpenAI-compatible API, self-hosted vLLM / Ollama |
| Host | Linux with Docker Engine 24+ and Docker Compose v2 |

## Support

- **New versions and security fixes**: choose Watch › Custom on this repository and tick Releases and Security alerts.
- **Questions and bugs**: open an [issue](https://github.com/Reallysec/RST-AI-Copilot-for-QRadar/issues).
- **Security vulnerabilities**: do not open a public issue; follow the [security policy](https://github.com/Reallysec/RST-AI-Copilot-for-QRadar/security/policy).
- **Contributing**: see the [contributing guide](https://github.com/Reallysec/RST-AI-Copilot-for-QRadar/blob/main/CONTRIBUTING.md).

## License

The code in this repository is licensed under the [GNU AGPL-3.0](LICENSE) (AGPL-3.0-only). The Enterprise modules in the official bundle are not open source; they are covered by the [commercial license](LICENSE-COMMERCIAL.md), which also lets paying customers use the core without the AGPL's obligations. Third-party components: [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md). "RST", "Reallysec", "斯普朗克" and the product logos are [trademarks](https://github.com/Reallysec/RST-AI-Copilot-for-QRadar/blob/main/TRADEMARKS.md).

## Trademarks

IBM and QRadar are trademarks of International Business Machines Corporation, registered in many jurisdictions worldwide. RST AI Copilot for QRadar is an independent product of Reallysec and is not affiliated with, sponsored or endorsed by IBM.

© Anhui Reallysec Information Technology Ltd.
