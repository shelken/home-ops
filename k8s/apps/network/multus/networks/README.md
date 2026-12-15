# Multus 附加网络

各 `NetworkAttachmentDefinition` 定义见同目录 YAML，固定 IP 分配表统一见 [`docs/network/inventory.md`](../../../../../docs/network/inventory.md)

## 生成本地管理 MAC

```bash
printf '02:%02X:%02X:%02X:%02X:%02X\n' $((RANDOM%256)) $((RANDOM%256)) $((RANDOM%256)) $((RANDOM%256)) $((RANDOM%256))
```

## 适用场景

- **IPv6 直连**：集群节点无 IPv6 出网且 Cilium 未启用 IPv6（见 [ADR-0005](../../../../../docs/adr/0005-k8s-node-no-ipv6-egress.md)），需要公网 IPv6 入出站的 Pod 挂 `multus-ipv6`，在独立网络命名空间通过 SLAAC 获得 GUA
- **局域网 mDNS / 跨网段发现**：智能家居类服务需要直连 IoT 网段（VLAN 50）收发二层发现报文或固定源 IP

## 网络类型

| 网络名 | Master 接口 | 子网 | 使用 sbr | 用途与注意点 |
| --- | --- | --- | --- | --- |
| `multus-ipv6` | `eth1` | `192.168.6.0/24` | 是 | 需公网 IPv6 直连或独立直连出口的 Pod（`tailscale`、`qbittorrent`、`caddy-external`、`ss-rust`）；通过 `sbr` 在独立路由表写入 `192.168.6.0/24`、`198.18.0.0/15 -> 192.168.6.3` 与 `0.0.0.0/0 -> 192.168.6.1`，未绑定 `eth1` 时 IPv4 默认路由仍走 `eth0`（Cilium），绑定 `eth1` 时真实 IPv4 直连主路由且 FakeIP 段仍经旁路由；IPv6 由 `eth1` RA 获取（需要接收 RA 的 Pod 如 Tailscale 需设 `net.ipv6.conf.eth1.accept_ra=2`） |
| `multus-iot` | `eth1.50` | `192.168.50.0/24` | 是 | 需接入 VLAN 50 且可指定接口的智能家居服务（`home-assistant`）；小米本地插件需与设备同网段，跨 VLAN 发现由主路由 Avahi mDNS 反射补齐 |
| `multus-homekit` | `eth1.50` | `192.168.50.0/24` | 否 | 无法指定 UDP 出接口的服务（`go2rtc`）；通过静态路由把客户端网段（`192.168.6.192/26`）与组播（`224.0.0.0/3`）经 `192.168.50.1` 转发，避免回包源 IP 退化为节点 IP（`homekit.yaml` 中 `192.168.0.0/24` 为历史远程网段） |
| `multus-main` | `eth1` | `192.168.6.0/24` | 是 | 保留备用，与 `multus-ipv6` 配置一致，当前无工作负载引用 |

## 约束与安全

- macvlan 子接口无法直接与同宿主机父接口互通：因此 `multus-ipv6` 与 `multus-iot` 均开启 `sbr`（source-based routing），让探针与集群内流量继续走 `eth0`（Cilium），避免健康检查失败
- 挂载 `multus-iot` / `multus-homekit` 的 Pod 需调度到具备 `eth1.50` 接口的节点
- 挂上 Multus 后 Pod 流量部分脱离 Kubernetes 网络策略管控，必须由主路由防火墙按需放行（配置见 nix-config `hosts/router-mine/home-ops/firewall.nix`）；家用动态 IPv6 前缀下配合固定 MAC 生成的 EUI-64，主路由目的地址用后缀掩码 `::<EUI-64后缀>/::ffff:ffff:ffff:ffff` 精准放行，无需随前缀变化改规则
