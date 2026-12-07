---
date: 2026-12-07
status: accepted
---

# 多集群同仓平等目录结构与 Flux Kustomization 归属约定

本仓库以同一 Git 仓库管理多个独立集群（当前为 `home` 与 `edge`）。`k8s/apps/common/` 只存放集群无关的纯资源本体，不含 `ks.yaml`，也不按集群或监控拆出 `base/`、`-base` 后缀目录。各集群在 `k8s/apps/<cluster>/` 下作为平等的一等公民维护自己的 `ks.yaml`：无差异模块直指 `common/`，有差异模块指向同目录 `app/` 下的标准 Kustomize overlay。同目录树下由父级 `kustomization.yaml` 直接列出 `./<app>/ks.yaml`，不为单个 `ks.yaml` 额外套 4 行 `kustomization.yaml` 壳，也不通过 Kustomize JSON patch 篡改 `spec.path`。所有子级 `ks.yaml` 无需逐个声明 `metadata.namespace`，由集群入口 `apps.yml` 统一 patch 归属 `flux-system`，经 `spec.targetNamespace` 将业务资源投递至目标命名空间；`sops-age`、`cluster-secrets`、`cluster-settings` 与 `github-status` 全集群只在 `flux-system` 引入一次 `components/common`，业务命名空间由集群级 `namespaces.yaml` 统一声明

## Considered Options

- 在 `k8s/apps/common/` 内为共享模块拆出 `base/`、`store-base/`、`sdk-server-base/`：通用本体退居 `-base`，`app/` 沦为 `home` 专属带监控版，目录碎裂且把 `home` 隐式设为默认特权集群
- 在 `k8s/apps/<cluster>/` 下完整复制共享基础设施清单：消除 `-base` 目录，但同一套 `HelmRelease`、`OCIRepository` 与 `values.yaml` 在多集群间重复维护，容易配置漂移
- 在 `common/` 保留单一 `ks.yaml`，由集群层用 Kustomize JSON patch 覆写 `spec.path`：打开 `ks.yaml` 看不到真实同步路径，违反直觉且差异越多补丁越难维护
- 将子级 `ks.yaml` 分散在各业务命名空间并在每个目录引入 `components/common`：因 Flux 要求 `decryption` 与 `postBuild.substituteFrom` 与 `Kustomization` 同命名空间，导致 SOPS 私钥 `sops-age`、`cluster-secrets` 与 `cluster-settings` 在全集群复制十余份
- 沿用上游在每个命名空间目录放置 `name: not-used` 的 `namespace.yaml` 模板：虽能由 Kustomize 重写命名空间名，但迫使每个命名空间保留一层中间 `kustomization.yaml`，不如集群单份 `namespaces.yaml` 直观

## Consequences

- `edge` 集群自建立起直接遵循全部约定，全集群仅 `flux-system` 存在一份 `sops-age`、`cluster-secrets`、`cluster-settings`
- `home` 集群的共享基础设施已按平等结构迁至 `k8s/apps/home/`；其存量分散在各业务命名空间的子 `Kustomization` 属于线上运行中资源，迁移到 `flux-system` 具有级联 prune 风险，必须经独立两阶段 PR 执行（先统一添加 `deletionPolicy: Orphan` 并确认线上生效，再迁移并清理旧命名空间 `Kustomization`、重复的 `components/common` 与 `default/` 下 4 行 `kustomization.yaml` 壳）
- Flux `Alert` 不支持 `eventSources[].namespace: "*"` 通配；收敛至 `flux-system` 后，仅观测 `Kustomization` 的 `github-status` 单份即覆盖全集群，需要观测业务命名空间 `HelmRelease` 的 `Alert` 须显式列出目标命名空间
- 标量级跨集群差异（`CLUSTER_NAME`、`EXTERNAL_DNS_OWNER_ID`、`GATEWAY_EXTERNAL_SUBDOMAIN`）继续通过 `k8s/components/cluster-settings/<cluster>/` 经 Flux `postBuild` 替换，不为此新建 overlay 目录
