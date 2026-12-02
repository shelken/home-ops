# Tailscale

Tailscale Operator 配置位于 [`k8s/infra/common/network/tailscale/`](../k8s/infra/common/network/tailscale/)

## 架构与关键联动

集群节点有意禁用 IPv6 RA 默认网关（见 [ADR-0005](adr/0005-k8s-node-no-ipv6-egress.md)），节点无公网 IPv6 出网且 Cilium 未启用 IPv6。为了让 Tailscale 代理 Pod 实现 IPv6 直连并正常接管路由，需要四处配置联动：

1. **Cilium**：[`k8s/infra/common/kube-system/cilium/app/values.yaml`](../k8s/infra/common/kube-system/cilium/app/values.yaml) 启用 `socketLB.hostNamespaceOnly: true`，避免 host socketLB 劫持 Tailscale 代理命名空间流量
2. **TUN 设备**：依赖 `generic-device-plugin` 向代理 Pod 分配 `squat.ai/tun: "1"`
3. **Multus IPv6**：ProxyClass 为代理 Pod 挂载 [`multus-ipv6`](../k8s/infra/common/network/multus/networks/ipv6.yaml)，并配置 `net.ipv6.conf.eth1.accept_ra=2` 与固定 `PORT=44555`（配合主路由防火墙放行）
4. **控制面权限**：Tailscale 控制面提前配置 OAuth Client 与 `tagOwners`（凭据存放在 BWS，经 ExternalSecret 注入）

## 集群内实际资源（`proxy/`）

当前集群不使用 Tailscale Ingress 暴露单个应用，仅声明两类代理：

- **Connector `ts-router`（`subnet-router.yaml`）**：作为 subnet router + exit node，通告 `192.168.6.0/24`、`192.168.10.0/24`、`192.168.69.0/24`，供 VPS Caddy 与远程设备回访内网和集群服务
- **ExternalName Service `ts-node-vps`（`node-vps.yaml`）**：Egress 反向代理，供集群内 Prometheus / Gatus / Homepage 访问 VPS 的 `9100`、`2576`、`2019`、`443` 端口

## 官方参考

- [Tailscale Kubernetes Operator Docs](https://github.com/tailscale/tailscale/tree/main/docs/k8s)
- [Kubernetes Operator Overview](https://tailscale.com/kb/1236/kubernetes-operator)
- [Docker Tailscale Guide](https://tailscale.com/kb/1282/docker)
