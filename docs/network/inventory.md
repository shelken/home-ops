# 网络清单

本文件记录集群内部固定地址分配表。公网域名、公网 IP 与私有服务 URL 不写入本文档

## LoadBalancer 地址段

LB IP 池：`192.168.69.0/24`（由 Cilium eBGP 通告，见 [BGP 配置](./router/bgp.md)）

| 服务 | IP | 描述 |
| --- | --- | --- |
| `k8s-gateway` | `192.168.69.41` | 集群内部权威 DNS |
| `envoy-external` | `192.168.69.45` | 外部入口网关 |
| `envoy-internal` | `192.168.69.46` | 内部入口网关 |
| `envoy-remote` | `192.168.69.47` | 远程入口网关（本地节点 eBGP 通告，经 WG 转发到远程 endpoint） |
| `postgres-lb` | `192.168.69.52` | PostgreSQL LoadBalancer |
| `plex` | `192.168.69.54` | Plex 服务 |
| `immich-db` | `192.168.69.56` | Immich 数据库 |
| `seafile-db` | `192.168.69.57` | 已停用，保留记录 |
| `mosquitto` | `192.168.69.59` | MQTT 服务 |
| `cli-proxy-api` | `192.168.69.60` | CLI Proxy API 服务 |
| `victoria-logs` | `192.168.69.66` | 接收外部设备日志 |
| `crowdsec` | `192.168.69.67` | 外部 agent / bouncer 连接 |

## Multus 固定地址

| 服务 | IP | 网络 | 描述 |
| --- | --- | --- | --- |
| `netbird` | `192.168.6.44` | `multus-ipv6` | 已停用，保留记录 |
| `caddy-external` | `192.168.6.47` | `multus-ipv6` | IPv6 入口与 DDNS |
| `ss-rust` | `192.168.6.55` | `multus-ipv6` | SS 服务器 |
| `home-assistant` | `192.168.50.51` | `multus-iot` | IoT VLAN / mDNS |
| `go2rtc` | `192.168.50.53` | `multus-homekit` | HomeKit / mDNS |
| `qbittorrent` | `192.168.6.58` | `multus-ipv6` | IPv6 / UDP 直连 |
| `ts-router` | `192.168.6.65` | `multus-ipv6` | Tailscale subnet router |
| `ts-node-vps` | `192.168.6.66` | `multus-ipv6` | Tailscale VPS Egress proxy |

## 选用原则

- 常规需要独立 IP 的服务优先走 LoadBalancer（Cilium eBGP 宣告）并限定暴露端口
- 仅在需要公网 IPv6 直连或二层 VLAN / mDNS 时才使用 Multus，各网络详情与约束见 [`k8s/apps/home/network/multus/networks/README.md`](../../k8s/apps/home/network/multus/networks/README.md)
- Multus 声明中的 IP 掩码（`/32` 与 `/24`）会直接影响容器是否自动生成对应网段直连路由

## 相关文档

- [架构总览](../ARCHITECTURE.md)
- [DNS 配置与排障](./dns.md)
- [路由器配置](./router/README.md)
