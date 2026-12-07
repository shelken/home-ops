---
date: 2026-12-07
status: accepted
---

# 多集群同仓平等目录结构与命名空间归属约定

本仓库以同一 Git 仓库管理多个独立集群（当前为 `home` 与 `edge`）。`k8s/apps/common/` 只存放集群无关的纯资源本体，不含 `ks.yaml`，也不按集群或监控拆出 `base/`、`-base` 后缀目录。各集群在 `k8s/apps/<cluster>/` 下平等维护各自的 `ks.yaml`：无差异模块直指 `common/`，有差异模块指向同目录 `app/` 下的标准 Kustomize overlay。命名空间与子 `Kustomization` 归属沿用 `home` 既有机制并与上游 `onedr0p/home-ops` 对齐：集群顶层 `k8s/apps/<cluster>/kustomization.yaml` 引入 `components/cluster-settings/<cluster>` 统一注入集群变量，每个命名空间目录的 `kustomization.yaml` 声明 `namespace: <ns>`、引入 `components/common`（自动生成 `Namespace`、`cluster-settings`、`ExternalSecret/cluster-secrets` 与 `github-status` Alert），并直接列出 `./<app>/ks.yaml`，不为单个 `ks.yaml` 额外套 4 行 `kustomization.yaml` 壳。子级 `ks.yaml` 不手写 `metadata.namespace`，由父级 `namespace:` 自动注入，跨命名空间 `dependsOn` 显式写明 `namespace`

## Considered Options

- 在 `k8s/apps/common/` 为共享模块拆出 `base/`、`store-base/`、`sdk-server-base/`：通用本体退居 `-base`，`app/` 沦为 `home` 专属带监控版，目录碎裂且把 `home` 隐式设为特权集群
- 在 `k8s/apps/<cluster>/` 下完整复制共享基础设施清单：消除 `-base` 目录，但同一套 `HelmRelease`、`OCIRepository` 与 `values.yaml` 在多集群重复维护，容易配置漂移
- 在 `common/` 保留单一 `ks.yaml` 并用 Kustomize JSON patch 覆写 `spec.path`：打开 `ks.yaml` 看不到真实同步路径，差异越多补丁越难维护
- 在 `apps.yml` 用 JSON patch 把子级 `Kustomization` 统一改写到 `flux-system` 并手写集群级 `namespaces.yaml`：虽减少 `components/common` 实例化次数，但与 `home` 现行结构和上游模式分裂，改变 `dependsOn` 与 `Alert` 命名空间语义，若推广到 `home` 还需冒 `prune: true` 风险迁移线上存量资源

## Consequences

- `home` 与 `edge` 在 `k8s/clusters/<cluster>/apps.yml`、顶层 `kustomization.yaml`、`<ns>/kustomization.yaml` 与跨命名空间 `dependsOn` 上完全对称，新增集群直接复用同一结构
- 受 Flux 要求 `postBuild.substituteFrom` 与 `Alert` 必须与 `Kustomization` 同命名空间的约束，每个启用的命名空间各自包含一份 `components/common` 生成的副本，集群差异变量由顶层 `components/cluster-settings/<cluster>` 一次性 patch 注入
- 自举基座（`cert-manager`、`external-secrets`、`bitwarden-sdk-server`、`bitwarden-store`）通过标签 `cluster-secrets.flux/disabled: "true"` 跳过 `Secret/cluster-secrets` 注入，避免冷启动与 `bitwarden-store` 形成循环依赖；各集群使用独立 BWS Machine Account 凭据实现最小权限隔离，自举入口统一通过 `CLUSTER` 变量驱动
- `home` 存量 `ks.yaml` 的手写 `metadata.namespace` 与 `default/` 下的单文件 `kustomization.yaml` 壳不影响运行，可按需渐进收敛，无需冒 `prune: true` 风险执行全量迁移
- 标量级跨集群差异（`CLUSTER_NAME`、`EXTERNAL_DNS_OWNER_ID`、`GATEWAY_EXTERNAL_SUBDOMAIN`）通过 `k8s/components/cluster-settings/<cluster>/` 经 Flux `postBuild` 替换，不为此新建 overlay 目录
