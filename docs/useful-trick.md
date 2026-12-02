# 运维实用技巧

## CloudNativePG 立即备份

> 例外操作：该命令绕过 GitOps，直接创建一次性 `Backup` CR，仅用于升级或变更前的临时手动备份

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
```

查看备份状态：

```bash
mise exec -- kubectl get backups -n database
mise exec -- kubectl describe backup <backup-name> -n database
```

## Envoy Gateway 调试与控制台

参考上游文档：[Envoy Gateway Docs](https://gateway.envoyproxy.io/docs)

管理控制台端口转发（Envoy Gateway Admin Console）：

```bash
mise exec -- kubectl port-forward -n network deployment/envoy-gateway 19001:19000
```

查看 Envoy Proxy 实际运行配置（admin / `config_dump`）：

```bash
mise exec -- kubectl port-forward -n network deployment/envoy-external 19000:19000
```
