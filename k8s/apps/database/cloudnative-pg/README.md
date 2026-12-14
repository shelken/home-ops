# CloudNativePG 运维与恢复指南

## 目录结构

| 子目录 | Flux Kustomization | 职责 |
| --- | --- | --- |
| `app/` | `cloudnative-pg` | CNPG Operator HelmRelease |
| `barman-cloud/` | `cloudnative-pg-barman-cloud` | Barman Cloud Plugin HelmRelease（S3 备份与恢复插件） |
| `cluster/` | `cloudnative-pg-cluster` | 主 PostgreSQL 集群与 `ObjectStore`（`cluster-test.yaml` 为恢复演练模板） |
| `immich/` | `cloudnative-pg-immich-cluster` | Immich 专用向量数据库集群与 `ObjectStore` |

## 业务数据库初始化

业务库统一在应用 HelmRelease 里通过 `ghcr.io/home-operations/postgres-init` initContainer 声明式建库建权；仅手工排障或补权时执行：

```sql
grant all privileges on database <dbname> to <user>;
```

## 手动触发一次性备份

> 例外操作：绕过 GitOps 直接创建 `Backup` CR，仅用于升级或重大变更前的临时备份

```bash
mise exec -- kubectl apply -n database -f - <<EOF
apiVersion: postgresql.cnpg.io/v1
kind: Backup
metadata:
  name: postgres-immediate-backup-$(date +%s)
spec:
  cluster:
    name: postgres
  method: plugin
  pluginConfiguration:
    name: barman-cloud.cloudnative-pg.io
EOF

mise exec -- kubectl get backups -n database
mise exec -- kubectl describe backup <backup-name> -n database
```

## 备份恢复流程

本仓库已全面采用 `barman-cloud` plugin 配合 `ObjectStore` CR 管理 WAL 归档与基础备份（配置见 `cluster/cluster.yaml`、`cluster/objectstore.yaml`）

1. 用临时 Cluster（可参考 `cluster/cluster-test.yaml`）配置 `bootstrap.recovery` 与 `externalClusters`（指向目标 `ObjectStore` 与 `serverName`）拉起恢复集群
2. 验证临时集群中的数据一致性与表完整性
3. 暂停原集群及依赖业务应用的 Flux Kustomization（`flux suspend ks`）；**勿删除 `cloudnative-pg` 或 `cloudnative-pg-barman-cloud` HelmRelease**（数据库实例是 `Cluster` CR 而非 HelmRelease）
4. 删除旧 `Cluster` CR 与临时 `Cluster`，将验证过的恢复配置合并回主 `Cluster`（注意推进新 `serverName` 避免与旧归档冲突，必要时临时设置 `cnpg.io/skipEmptyWalArchiveCheck: "enabled"`），恢复集群 Kustomization
5. 恢复业务应用的 Kustomization 并确认就绪
6. 如仅做单次演练恢复，确认就绪后清理临时配置并提交 Git（主声明保留 `bootstrap.recovery` 用于整集群重建时自动拉起）
