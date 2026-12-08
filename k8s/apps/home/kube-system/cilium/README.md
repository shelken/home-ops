# Cilium 网络与 BGP 说明

Cilium 配置文件位于 [`app/values.yaml`](./app/values.yaml) 与 [`app/networks.yaml`](./app/networks.yaml)

## 关键配置取舍

- `kubeProxyReplacement: true` + `routingMode: native` + `autoDirectNodeRoutes: true`：原生路由替代 kube-proxy，避免额外封装开销
- `loadBalancer.mode: dsr`：LoadBalancer 流量走 DSR，回程直达客户端，主路由需对 `192.168.69.0/24` 配 `NOTRACK` 避免 Netfilter 丢弃非对称路由的 ACK/TLS 握手包（规则见 nix-config `hosts/router-mine/home-ops/firewall.nix`）
- `bpf.datapathMode: netkit`：使用 netkit 数据面替代传统 veth
- `cni.exclusive: false`：允许与 Multus 共存
- `socketLB.hostNamespaceOnly: true`：让 Tailscale Operator 等依赖 Pod 网络命名空间路由的组件绕开 host socketLB 劫持
- `ipv6.enabled: false`：集群网络只跑 IPv4，需要公网 IPv6 直连的 Pod 通过 `multus-ipv6` 独立获取（见 [ADR-0005](../../../../../docs/adr/0005-k8s-node-no-ipv6-egress.md)）
- `l2announcements.enabled: false` + `bgpControlPlane.enabled: true`：本地节点通过 eBGP 向主路由通告 LoadBalancer IP（`192.168.69.0/24`）与 Pod CIDR（`10.42.0.0/16`）
- 远程节点 `vps-oc-arm` 使用独立 `bgp-remote`，经 WireGuard 与主路由 `10.99.0.1` 对等，仅通告自身 PodCIDR；`envoy-remote` 的 `192.168.69.47` 由三个本地节点通告，并以 `service.cilium.io/forwarding-mode: snat` 回程

## 路由器侧对等与排障

主路由 `router-mine`（AS 64513）与集群三台本地节点（AS 64514：`sakamoto-k8s`、`homelab-1`、`yuuko-k8s`）以及远程节点 `vps-oc-arm`（AS 64514，经 WireGuard）建立 eBGP 对等。路由器侧 BIRD 配置、拓扑图与 `birdc` 验证命令统一见 [BGP 配置](../../../../../docs/network/router/bgp.md)
