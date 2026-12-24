---
name: secrets
description: 在 home-ops 中读写 Bitwarden Secrets Manager (BWS) 密钥、编写 ExternalSecret/PushSecret、通过 1Password 授权注入 BWS_ACCESS_TOKEN，以及自举与轮换密钥。Use when 读写或新增 BWS secret、编写 ExternalSecret 映射 JSON 字段、遇到 BWS_ACCESS_TOKEN 未设置，或执行 bootstrap / 轮换 Flux token / 初始化 Authelia OIDC client 时。
---

# Secrets (`bws` / Bitwarden Secrets Manager)

## 1. 工具与 1Password 鉴权

- `mise.toml` 提供 `task`、`bws` 并注入 `BWS_PROJECT_ID`
- 当前 shell 未设置 `BWS_ACCESS_TOKEN` 时，**不要直接让用户手工 export**：通过 `.taskfile/scripts/with-bws.sh`（以及所有 `task secret:*`）会自动调用 `op read` 弹出 1Password 授权注入
- 批量写入多个键时，在外层套一次 `with-bws.sh` 可只触发 1 次 1Password 授权：
  ```bash
  mise exec -- bash .taskfile/scripts/with-bws.sh python3 scripts/secret-store.py <子命令> ...
  ```

## 2. BWS 与 ESO 硬约束

集群内所有 `ExternalSecret` 与 `PushSecret` 统一使用 ClusterSecretStore `bitwarden-store`：

- `remoteRef.key` 为 secret 名；`property` 与 `version` 会被忽略，取到的始终为整段值。消费 JSON 字段必须用 `dataFrom.extract` 提取整段 JSON，再通过 `target.template.data` 映射
- 不支持 `dataFrom.find`
- `bitwarden-store` 状态为 `Ready` 只说明 store 校验通过，不代表实际拉取可用，以具体 `ExternalSecret` 同步成功为准
- 同一 BWS 项目内出现同名 secret 会导致 ESO 报错；`scripts/secret-inject.py` 与 `scripts/secret-store.py` 检测到同名 secret 时直接中止
- 拼进数据库连接 URI 的密码字段在 `target.template.data` 中使用 `{{ urlquery .KEY }}` 转义

## 3. 常用命令

完整任务定义见 `.taskfile/secret.yaml`：

```bash
# 自举下发
task secret:bootstrap

# BWS JSON secret 读写（除 show 外不回显值）
task secret:show [key=<name>]
task secret:keys secret=<name>
task secret:set-key secret=<name> key=<k> value=<v>
task secret:edit secret=<name>
task secret:delete-key secret=<name> key=<k>
task secret:delete [key=<name>]

# 轮换与 OIDC 初始化
task secret:rotate-flux-token
task secret:init-authelia-oidc-client secret=<name> key=<k> client=<id>
```

## 4. 集群引导与特殊链路

- `task secret:bootstrap` 依据 `bootstrap/resources.yaml` 创建 `home` 集群自举所需 namespace 与 K8s Secret（`external-secrets/bitwarden-access-token`、`flux-system/git-token-auth`），占位符 `bws://<name>[/<json_key>]` 由 `scripts/secret-inject.py` 解析注入
- 全集群 `postBuild` 全局变量 Secret `cluster-secrets` 由各命名空间的 `k8s/components/common/cluster-secrets.yaml` 从 BWS `cluster-secrets` 拉取；自举基座（`cert-manager`、`external-secrets`、`bitwarden-sdk-server`、`bitwarden-store`）通过标签 `cluster-secrets.flux/disabled: "true"` 跳过以避免冷启动死锁
- 通配 TLS 证书（主域与第二域两张证书，见 `k8s/apps/network/certificates/export/certificate.yaml`）不经 `bootstrap/resources.yaml` 创建，由 `certificates/export` 与 `certificates/import` 链路通过 PushSecret / ExternalSecret 同步

## 5. 安全守则

- 不在对话、日志或仓库中打印/提交任何 secret 值（仅 `keys` 可确认键名）
- 新增多字段 secret 时，写入前先用 `secret-store.py list` 检查是否已存在同名条目，避免误覆盖
- 本地临时凭据文件固定 `chmod 600`，成功写入 BWS 并校验键名后立即删除
- 删除整个 secret 或关键键前必须先获用户确认

## 6. 参考

- [External Secrets Docs](https://external-secrets.io/latest/introduction/overview/)
- [Bitwarden Secrets Manager provider](https://external-secrets.io/latest/provider/bitwarden-secrets-manager/)
