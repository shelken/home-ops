# Cilium CNI 部署与运维

Cilium 配置参数与 BGP 说明见 [`k8s/infra/common/kube-system/cilium/README.md`](../k8s/infra/common/kube-system/cilium/README.md) 与 [BGP 配置](./router/bgp.md)

## 参考链接

- [Run your Kubernetes Cluster on "Bare Metal" with Cilium CNI (Part 1)](https://itnext.io/run-your-kubernetes-cluster-on-bare-metal-with-cilium-cni-part-1-e88028800d90)
- [bare-metal-kubernetes-part-2-cilium-and-firewalls](https://datavirke.dk/posts/bare-metal-kubernetes-part-2-cilium-and-firewalls/)
- [bootstrapping-k3s-with-cilium](https://blog.stonegarden.dev/articles/2024/02/bootstrapping-k3s-with-cilium/)
- [Cilium 官方安装指南](https://docs.cilium.io/en/stable/gettingstarted/k8s-install-default/#install-cilium)

## 分步引导

k3s 禁用了内置 Flannel 与 kube-proxy，常规冷启动走 `task init`。仅在分步排障时单独安装 Cilium（版本与 values 均来自 `bootstrap/helmfile.yaml`）：

```bash
helmfile -f bootstrap/helmfile.yaml -l name=cilium sync
cilium status --wait
```

若 Cilium HelmRelease 卡住或进入 `Stalled` 终态，按 [运维笔记](./operations-notes.md#helmrelease--kustomization-卡住) 删除该 HelmRelease 后执行 `flux reconcile ks` 重建，不反复 suspend/resume

## IPAM 模式约束

Cilium 的 `ipam.mode` 在集群初始化后无法就地切换，必须在新建集群时提前规划
