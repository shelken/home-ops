# Tailscale Operator

本目录声明集群内的 Tailscale Operator 与代理资源，配置文件见 [`app/`](./app/) 与 [`proxy/`](./proxy/)

## 集群内代理资源（`proxy/`）

当前集群不使用 Tailscale Ingress 暴露单个应用，仅声明两类代理：

- **Connector `ts-router`（`proxy/subnet-router.yaml`）**：subnet router + exit node，通告 `192.168.6.0/24`、`192.168.10.0/24`、`192.168.69.0/24`，供 VPS Caddy 与远程设备回访家庭内网与集群服务
- **ExternalName Service `ts-node-vps`（`proxy/node-vps.yaml`）**：Egress 代理，供 Prometheus、Gatus、Homepage 访问 VPS 的 `9100`、`2576`、`2019`、`2020`、`443`、`4243` 端口

## 跨组件联动约束

节点禁用 IPv6 RA 默认网关且 Cilium 未启用 IPv6（见 [ADR-0005](../../../../docs/adr/0005-k8s-node-no-ipv6-egress.md)），代理 Pod 通过以下联动实现 IPv6 直连：

- **Cilium**：[`k8s/apps/kube-system/cilium/app/values.yaml`](../../kube-system/cilium/app/values.yaml) 启用 `socketLB.hostNamespaceOnly: true`
- **TUN 设备**：依赖 `generic-device-plugin` 分配 `squat.ai/tun: "1"`
- **Multus IPv6**：ProxyClass 挂载 [`multus-ipv6`](../multus/networks/ipv6.yaml)，设置 `net.ipv6.conf.eth1.accept_ra=2` 与固定 `PORT=44555`（配合主路由防火墙放行）
- **控制面权限**：Tailscale 控制面需配置 OAuth Client 与 `tagOwners`，凭据经 ExternalSecret 注入
