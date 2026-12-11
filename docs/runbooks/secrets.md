# 密钥管理

## 工具与鉴权

- `mise.toml` 提供 `task`、`bws`（Bitwarden Secrets Manager CLI）并注入 `BWS_PROJECT_ID`
- `task secret:*` 通过 `.taskfile/scripts/with-bws.sh` 自动注入 `BWS_ACCESS_TOKEN`：若当前 shell 未设置该变量，会自动调用 `op read` 从 1Password 读取

## 集群引导 Secret

`task secret:bootstrap CLUSTER=<cluster>`（必传 `CLUSTER`，如 `CLUSTER=home`）依据 [`bootstrap/resources.yaml`](../../bootstrap/resources.yaml) 创建自举所需的 namespace 与 K8s Secret（`external-secrets/bitwarden-access-token`、`flux-system/git-token-auth`），占位符 `bws://<name>[/<json_key>]`（支持 `${CLUSTER}` 等环境变量展开）由 [`scripts/secret-inject.py`](../../scripts/secret-inject.py) 解析注入。各集群使用独立的 BWS Machine Account Token（存于 `bitwarden-access-token` 的 JSON 键下），冷备边缘集群仅授予必需 Secret 的只读权限

全集群 `postBuild` 全局变量 Secret `cluster-secrets` 由各命名空间的 [`ExternalSecret`](../../k8s/components/common/cluster-secrets.yaml) 从 BWS `cluster-secrets` 拉取，自举基座（`cert-manager`、`external-secrets`、`bitwarden-sdk-server`、`bitwarden-store`）通过标签 `cluster-secrets.flux/disabled: "true"` 跳过该变量注入以避免冷启动死锁

通配 TLS 证书（主域与第二域两张证书，见 `k8s/apps/common/network/certificates/export/certificate.yaml`）不经 `bootstrap/resources.yaml` 创建，由 `certificates/export` 与 `certificates/import` 链路通过 PushSecret / ExternalSecret 同步

## Bitwarden Secrets Manager 与 ESO 约束

集群内所有 ExternalSecret 与 PushSecret 统一使用 ClusterSecretStore `bitwarden-store`

BWS provider 硬约束：

- `remoteRef.key` 为 secret 名；`property` 与 `version` 会被忽略，取到的始终为整段值。消费 JSON 字段时必须用 `dataFrom.extract` 提取整段 JSON，再通过 `target.template.data` 映射
- 不支持 `dataFrom.find`
- `bitwarden-store` 状态为 `Ready` 只说明 store 校验通过，不代表实际拉取可用，以具体 ExternalSecret 同步成功为准
- 同一 BWS 项目内出现同名 secret 会导致 ESO 报错；`scripts/secret-inject.py` 与 `scripts/secret-store.py` 检测到同名 secret 时也会直接中止

## 常用任务

完整任务定义与参数见 [`.taskfile/secret.yaml`](../../.taskfile/secret.yaml)：

```bash
# 自举下发（必传 CLUSTER）
task secret:bootstrap CLUSTER=home

# BWS secret 读写（JSON 对象按键管理，除查看外不回显值）
task secret:show [key=<name>]
task secret:keys secret=<name>
task secret:set-key secret=<name> key=<k> value=<v>
task secret:edit secret=<name>
task secret:delete-key secret=<name> key=<k>
task secret:delete [key=<name>]

# 轮换与 OIDC 初始化
task secret:rotate-flux-token CLUSTER=home
task secret:init-authelia-oidc-client secret=<name> key=<k> client=<id>
```

## 参考

- [External Secrets Docs](https://external-secrets.io/latest/introduction/overview/)
- [Bitwarden Secrets Manager provider](https://external-secrets.io/latest/provider/bitwarden-secrets-manager/)
