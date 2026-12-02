# RustFS 对象存储

宿主机 `sakamoto` 上运行的 RustFS 独立对象存储实例，承接集群与宿主机的 S3 存储需求

- **配置定义**：nix-config `hosts/sakamoto/apps/compose.yaml`（服务 `rustfs`）
- **S3 API 端点**：
  - HTTPS（经内部代理，CNPG 使用）：`https://rustfs.${INTERNAL_DOMAIN}`
  - 明文直连（Kopiur 与 `task kopia:migrate-*` 使用，`disableTls: true`）：`sakamoto.lan:9000`
- **Web 控制台**：`https://rustfs-ui.${INTERNAL_DOMAIN}`（端口 `9001`）
- **健康检查**：`/health/ready`（HTTP 200；Gatus 探针见 `k8s/infra/common/observability/gatus/app/resources/outside/sakamoto.yaml`）

## 存储桶清单

| 存储桶 | 消费服务 | 用途 |
| --- | --- | --- |
| `cloudnative-pg` | CloudNativePG（`postgres`、`immich-db`） | 全量备份与 WAL 归档 |
| `kopiur` | Kopiur 集群卷备份 | 集群 PVC 每小时本地快照仓库 |
| `kopia-backup` | `task kopia:migrate-*` | 旧集群卷备份桶，仅作冷迁移源 |

## 运维与管理命令（`mc`）

RustFS 兼容 AWS S3v4 API 与 MinIO Client（`mc`）。在开发机执行 `mc` 时，**严禁执行 `mc alias list`** 以免终端回显密钥

### 配置别名

```bash
mc alias set sakamoto-rustfs https://rustfs.${INTERNAL_DOMAIN} <ACCESS_KEY> <SECRET_KEY>
mc ls sakamoto-rustfs/
```

### 创建桶、用户与最小权限策略

```bash
mc mb sakamoto-rustfs/$bucket_name
mc admin user add sakamoto-rustfs $user $password

cat <<EOF > policy.json
{
    "Version": "2012-10-17",
    "Statement": [
        {
            "Effect": "Allow",
            "Action": "s3:*",
            "Resource": [
                "arn:aws:s3:::$bucket_name/*",
                "arn:aws:s3:::$bucket_name"
            ]
        }
    ]
}
EOF

mc admin policy create sakamoto-rustfs $policy_name policy.json
mc admin policy attach sakamoto-rustfs $policy_name --user $user
rm -f policy.json
```

### 对象生命周期规则（ILM）

```bash
mc ilm rule add sakamoto-rustfs/$bucket_name --expire-days 7
mc ilm rule ls sakamoto-rustfs/$bucket_name
```
