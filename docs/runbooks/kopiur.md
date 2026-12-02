# Kopiur 备份与恢复

集群 PVC 备份使用 [Kopiur](https://github.com/home-operations/kopiur) + Kopia（决策见 [ADR-0008](../adr/0008-kopiur-cloud-snapshotreplication.md)）：

- 本地仓库 `sakamoto`：宿主机 RustFS 的 `kopiur` 桶，每小时备份，用于细粒度回滚
- 云端仓库 `yun139`：通过 rclone 后端写入集群 OpenList WebDAV（`/dav/kopiur` → 139 网盘，靠 `atomicWrites` 绕过 WebDAV 改名静默失败），由集群级 SnapshotReplication `sakamoto-to-cloud` 每天同步本地最新快照

依赖组件：Longhorn（CSI 驱动）与 `kopiur-system`（控制器、ClusterRepository 与 Web 控制台）

## 添加新应用

在应用的 `ks.yaml` 引入 `components/kopiur/backup` 并配置 `postBuild.substitute`（可选变量与默认值以 [`k8s/components/kopiur/backup/snapshotpolicy.yaml`](../../k8s/components/kopiur/backup/snapshotpolicy.yaml) 为准，常用覆盖项包括 `KOPIUR_CACHE_CAPACITY` 默认 `3Gi`、`KOPIUR_CACHE_STORAGECLASS` 默认 `longhorn-cache`、`KOPIUR_PUID`/`KOPIUR_PGID`）：

```yaml
apiVersion: kustomize.toolkit.fluxcd.io/v1
kind: Kustomization
metadata:
  name: &app my-app
  namespace: &namespace default
spec:
  components:
    - ../../../../components/kopiur/backup
  dependsOn:
    - name: kopiur-repository
      namespace: kopiur-system
  postBuild:
    substitute:
      APP: *app
      KOPIUR_CAPACITY: 2Gi
```

组件自动生成 PVC（`IfNotPresent` 保护存量数据卷）、本地 SnapshotPolicy、SnapshotSchedule 与 Restore CR

## 云端副本

集群级单一资源位于 [`k8s/infra/common/kopiur-system/kopiur/replication/snapshotreplication.yaml`](../../k8s/infra/common/kopiur-system/kopiur/replication/snapshotreplication.yaml)（`sakamoto-to-cloud`）。执行 `task kopiur:replicate` 可绕过每日窗口手动触发复制，成功后顺延下一个自动窗口

## 恢复

正常恢复由声明驱动：PVC 的 `dataSourceRef` 绑定同名 `Restore`，从 `fromPolicy` 拉取最新快照。PVC 缺失时由 Flux 重建并通过 volume populator 注入数据

`task kopiur:snapshots` 与 `task kopiur:status` 用于查看状态

### 本地仓库不可用时切到云端

没有 `${APP}-cloud` 策略可切。在该应用的 `ks.yaml` 里给 `Restore` 打补丁，数据源指向 `yun139`：

- `source.identity` 填 `应用名@命名空间:/pvc/应用名`，并显式指定 `spec.repository` 为 `yun139`
- `policy.onMissingSnapshot` 设为 `Fail`，防止身份未命中时建出空卷
- Kustomize patch 选择器只按 `kind: Restore` 写（Flux 先构建再替换 `${APP}`，按 `name` 选不中）
- 临时把 `kopiur-repository` 的 `wait` 改为 `false`，本地仓库恢复后还原

> 注：新云端 `SnapshotReplication` 恢复路径尚未做全流程演练

恢复注意事项：

- 删除 Kustomization 不会清除仓库快照：快照默认保留在仓库中，后续由 Catalog 接管为 `adopted`
- 恢复初期若停留在 `MissingRecordedIdentity` 属正常等待（约 5 分钟），待 Catalog 接管完成后即开始拉取，不会产生空卷
- OpenList 自身的云端副本依赖 OpenList 读取；若集群与宿主机同时损坏，需临时用 VPS 上的 OpenList 实例经 tailnet WebDAV 读取云端仓库

## 查看快照与数据

查看本地快照与 Web 控制台：

```bash
task kopiur:snapshots           # 全量
task kopiur:snapshots APP=plex  # 按应用过滤
```

集群内提供三个内部 Web 控制台（均挂在 `envoy-internal`）：

- `https://kopia.<INTERNAL_DOMAIN>`：本地仓库 Kopia WebUI
- `https://kopia-cloud.<INTERNAL_DOMAIN>`：云端 139 仓库 Kopia WebUI
- `https://kopiur.<INTERNAL_DOMAIN>`：Kopiur 控制台

查看云端复制快照（均位于 `kopiur-system`）：

```bash
mise exec -- kubectl -n kopiur-system get snapshot -l kopiur.home-operations.com/origin=replicated
```

临时挂载 PVC 查看数据：

```bash
# 跨任意命名空间查看（依赖 krew browse-pvc）
task browse-pvc namespace=<ns> claim=<app-name>

# default 命名空间快速挂载（kube-run 仅作用于当前默认 namespace）
task kube-run pvc=<app-name>
```

> 另见 [`.taskfile/kopia.yaml`](../../.taskfile/kopia.yaml)：`task kopia:list` / `task kopia:full` 用于 VPS `/data/docker` 与宿主机的数据同步；`migrate-active` / `migrate-inactive` 为历史 `kopia-backup` 桶冷迁移任务
