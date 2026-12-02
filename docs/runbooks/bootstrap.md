# Flux GitOps 与集群引导

> 本集群使用 `flux-operator` 与 `flux-instance` 声明式管理 Flux 组件，不再使用 CLI 的 `flux bootstrap`
> 参考：[Flux GitOps Guide](https://fschoenberger.dev/homelab/04-flux-git-ops/)

Flux 分层目录结构、依赖顺序与等待策略见 [架构总览](../ARCHITECTURE.md#8-flux-部署链路)

## 集群冷启动

冷启动命令定义在 [`Taskfile.yaml`](../../Taskfile.yaml) 与 [`bootstrap/`](../../bootstrap/)：

```bash
# 1. 预装 bootstrap 所需 CRD（从 bootstrap/crds.yaml 渲染，server-side apply）
task init-crd

# 2. 注入自举 Secret（task secret:bootstrap）并按 bootstrap/helmfile.yaml 同步引导组件
task init
```

- `bootstrap/helmfile.yaml` 完整引导 cilium、coredns、cert-manager、external-secrets、flux-operator、flux-instance 等自举组件
- `bootstrap/helmfile-minimal.yaml` 为仅安装网络与最小基础组件的精简引导清单，用于分步排障
- 集群网络出口与镜像拉取由旁路由和宿主机 Registry Mirrors 承载（见 [架构总览](../ARCHITECTURE.md)），不再使用节点代理脚本

## 常用同步命令

强制 Flux 立即重新拉取 Git 源：

```bash
flux reconcile source git flux-system
```

官方代理参考：[Using HTTP/S proxy for egress traffic](https://fluxcd.io/flux/installation/configuration/proxy-setting/#using-https-proxy-for-egress-traffic)
