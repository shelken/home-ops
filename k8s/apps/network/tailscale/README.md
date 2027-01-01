# Tailscale Operator

本目录声明集群内的 Tailscale Operator 与代理资源，配置文件见 [`app/`](./app/) 与 [`proxy/`](./proxy/)

## 集群内代理资源（`proxy/`）

当前集群不使用 Tailscale Ingress 暴露单个应用，仅声明两类代理：

- **Connector `ts-router`（`proxy/subnet-router.yaml`）**：subnet router + exit node（hostname `k8s-router`），通告 `192.168.6.0/24`、`192.168.10.0/24`、`192.168.69.0/24`，与家庭旁路由（由 nix-config 声明）对 `192.168.6.0/24` 与 `192.168.69.0/24` 构成同前缀原生 HA；旁路由离线时仍凭 Multus IPv6 独立承接公网回源
- **共享 `ProxyGroup/vps-egress` 与 ExternalName Service `ts-vps-cc` / `ts-vps-oc-arm`（`proxy/vps-egress.yaml`）**：复用单个 Multus IPv6 代理 Pod，`ts-vps-cc` 供 Prometheus、Gatus、Homepage 访问 `vps-cc`（`9100`、`2576`、`2019`、`2020`、`443`、`4243`、`5244`、`51515`、`5444`、`5353`），`ts-vps-oc-arm` 供监控抓取 `vps-oc-arm` 的 `4243` 端口

## 跨组件联动约束

节点禁用 IPv6 RA 默认网关且 Cilium 未启用 IPv6（见 [ADR-0005](../../../../docs/adr/0005-k8s-node-no-ipv6-egress.md)），代理 Pod 通过以下联动实现 IPv6 直连：

- **Cilium**：[`k8s/apps/kube-system/cilium/app/values.yaml`](../../kube-system/cilium/app/values.yaml) 启用 `socketLB.hostNamespaceOnly: true`
- **TUN 设备**：依赖 `generic-device-plugin` 分配 `squat.ai/tun: "1"`
- **Multus IPv6**：ProxyClass 挂载 [`multus-ipv6`](../multus/networks/ipv6.yaml)，设置 `net.ipv6.conf.eth1.accept_ra=2` 与固定 `PORT=44555`（配合主路由防火墙放行）
- **禁收对端路由防环**：`ProxyClass/k8s-router` 与 `ProxyClass/vps-egress` 均设 `tailscale.acceptRoutes: false`，避免集群侧代理接收旁路由通告的同前缀内网路由导致环路
- **跨站隧道隔离与切换**：远程节点 `vps-oc-arm` 在 nix-config 中隔离跨站 WireGuard（`wg0`）与 Tailscale 流量，避免借道产生双层封装；双路切换流程由 nix-config 的 `hosts/remote-transport.md` 统一维护
- **控制面权限**：Tailscale 控制面需配置 OAuth Client 与 `tagOwners`，凭据经 ExternalSecret 注入
