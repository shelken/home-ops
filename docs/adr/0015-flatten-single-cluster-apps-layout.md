---
date: 2026-12-14
status: accepted
---

# 拍平单集群 `k8s/apps/` 目录并归档 `edge` 冷备模板

[ADR-0014](0014-single-cluster-remote-agent-and-gateway.md) 将集群收口为 `home` 单集群与远程节点架构后，原先保留作冷备的 `edge/` 与 `common/`/`home/` 分层目录已不再参与日常运行，反而持续增加维护成本：每个 PR 的 CI 需额外执行 `edge` 矩阵构建与 diff，应用目录需要维护 40 余个仅包裹 `./ks.yaml` 的纯壳 `kustomization.yaml` 以及跨目录相对路径，`.ast-grep/rules/kustomization-layout.yml` 也需维持多条仅服务于多集群分层的规则。

因此更新 [ADR-0014](0014-single-cluster-remote-agent-and-gateway.md) 第 1 条与 [ADR-0013](0013-multicluster-gitops-layout.md)，将应用声明拍平回归单集群结构：

1. **以 Git Tag 归档 `edge` 冷备并删除目录**：在拍平前为 `main` 打附注标签 `archive/edge-multicluster`（指向重构前最后一次多集群布局提交），随后移除 `k8s/apps/edge/`、`k8s/clusters/edge/`、`k8s/components/cluster-settings/edge/` 与 `bootstrap/helmfile-edge.yaml`。未来如确需重建独立边缘集群，可随时从该标签回溯模板。
2. **拍平 `k8s/apps/` 为单层命名空间目录**：合并原 `k8s/apps/common/` 与 `k8s/apps/home/` 至 `k8s/apps/<namespace>/<app>/`，删除跨目录引用所需的纯壳 `kustomization.yaml`，并将 `flux-operator`、`flux-instance`、`envoy-gateway` 的 overlay 直接合并到各自应用目录内。
3. **保留 `k8s/clusters/home/` 路径避免 Flux 断联**：运行中的 `flux-instance` 将根同步路径指向 `k8s/clusters/${CLUSTER_NAME}`（即 `k8s/clusters/home`）。本次保留 `k8s/clusters/home/` 路径不变，仅将 `k8s/clusters/home/apps.yml` 的 `spec.path` 改为 `./k8s/apps`，确保单次原子合并即可完成全集群平滑切换，避免修改根同步路径引发的鸡生蛋断联死锁。
4. **精简 CI 与静态布局护栏**：`.github/workflows/flate.yaml` 与 `outdated-config.yaml` 移除 `edge` 矩阵；`.ast-grep/rules/kustomization-layout.yml` 移除多集群分层专属规则，保留单集群适用的 `no-kustomization-ks-shell` 与 `no-cluster-settings-delete-patch`。

## Considered Options

- **继续保留 `edge/` 与 `common/`/`home/` 分层冷备**：保持 [ADR-0014](0014-single-cluster-remote-agent-and-gateway.md) 原状，但日常新增应用、更新路径与 CI 均需持续支付多集群抽象税
- **连同 `k8s/clusters/home/` 一并拍平为 `k8s/clusters/`**：会改变运行中 `Kustomization/flux-system` 的根路径，无法在单次提交内安全完成，需拆两阶段 PR 切换且收益有限

## Consequences

- **收益**：`k8s/apps/` 恢复直观的 `<namespace>/<app>/` 两层结构；PR 阶段 `flate` 减少 3 个冗余 `edge` job；消除 40 余个纯壳 `kustomization.yaml` 及大量 `../../common/` 相对路径
- **零业务漂移**：拍平前后所有 `HelmRelease` 渲染输出完全一致，`Kustomization` 仅原地更新 `spec.path` 与 `spec.components`，不触发 `prune` 或工作负载重建
- **回溯方式**：历史多集群冷备模板固定保留于 Git 标签 `archive/edge-multicluster`
