# OpenEBS HostPath 本地存储

配置以 [`k8s/infra/common/openebs-system/openebs/app/helmrelease.yaml`](../k8s/infra/common/openebs-system/openebs/app/helmrelease.yaml) 为准

当前 `openebs-hostpath` 已移除特定节点亲和性限制，基准存储路径统一为 `/var/mnt/local-hostpath`，实际可用节点以 `mise exec -- kubectl get nodes` 为准
