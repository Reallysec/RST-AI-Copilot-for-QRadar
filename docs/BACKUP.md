# 备份与恢复

网关的全部可写状态在 state 卷（容器内 `/app/state`）：

| 文件 | 内容 |
|---|---|
| `copilot.db` | SQLite：会话、Offense 副本与同步游标、审计事件、通知配置与投递队列、分析归档、报告归档、用户偏好 |
| `settings.yml` | 系统设置页写入的覆盖值（QRadar 连接、日志源白名单、审计转发；敏感值 Fernet 加密） |
| `llm_providers.yml` | 模型供应商配置（API key 加密） |
| `.rst_secret_key` | 上面两处密文的密钥。丢了密文就解不开，重填即可 |
| `license.key` / `server_guid` / `machine-id` | 许可与主机指纹。**machine-id 永远不要重新生成**，换文件 = 换机器，许可要重激活 |

用户表（多账号 / 角色）在 compose 自带的 Postgres `userdb` 卷里，不在 state 卷。

## 备份

```bash
bash scripts/backup.sh ./backups      # state 卷整包 + failed_cases.yaml
docker exec rst-ai-copilot-for-qradar-userdb pg_dump -U rst rst_users > backups/users.sql
```

`copilot.db` 开着 WAL；`tar` 整卷时同时带上 `copilot.db-wal`（脚本已包含整个目录）。要一份一致的单文件副本用 `sqlite3 copilot.db ".backup copilot-$(date +%F).db"`。

QRadar 侧的数据（事件、Offense、规则）不归网关备份：网关里的 Offense 只是副本，删了会在下一次同步按 `RST_OFFENSE_INGEST_LOOKBACK` 重新拉。

## 恢复

```bash
bash scripts/restore.sh backups/gateway-state-<ts>.tar.gz
```

恢复到另一台机器时 `machine-id` 会变，许可需要在「产品激活」页重新激活一次（联系销售换绑）。
