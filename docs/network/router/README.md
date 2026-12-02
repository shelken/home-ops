# 路由器配置文档

主路由器（`router-mine`，`192.168.6.1`，OpenWrt，`ssh router-mine`）的完整配置由 nix-config 的 `hosts/router-mine/` 声明并下发，本目录只记录与 k3s 集群对接的协议约定与排障入口

## 子文档与入口

| 文档 | 说明 |
| :--- | :--- |
| [VLAN 配置](./vlan.md) | 主网（VLAN 6）与 IoT 网（VLAN 50）划分及物理口标签 |
| [mDNS 配置](./mdns.md) | Avahi 跨 VLAN 反射配置与 HomeKit 控制排障（nix-config 声明） |
| [BGP 配置](./bgp.md) | BIRD eBGP 对等、本地三节点路由与验证命令（nix-config 声明） |
| [内网记录归属](../../ARCHITECTURE.md#内网记录归属) | 主路由 dnsmasq 集群域分流与自举记录（nix-config `home-ops/dns.nix`） |
| [节点 DNS 策略](../dns.md) | K8s 节点 DNS / IPv6 策略与解析器排障 |

## 常用检查命令

```bash
# 查看 VLAN 与网络配置
cat /etc/config/network

# 查看 mDNS 反射服务
avahi-browse -a -t

# 查看 eBGP 对等状态与学习到的路由
birdc show protocols
birdc show route
ip route | grep -E '10\.42\.|192\.168\.69\.'
```

## 所有权说明

主路由 `router-mine` 的 DNS、DHCP、防火墙、BIRD、Avahi 等均由 nix-config 的 `hosts/router-mine/` 声明下发，见 [ADR-0009](../../adr/0009-router-dnsmasq-declared-in-nix-config.md) 与 [ADR-0010](../../adr/0010-router-bird-avahi-declared-in-nix-config.md)。旁路由 `hk1box`（sing-box）同样由 nix-config 声明，取代旧 dae 方案，见 [ADR-0007](../../adr/0007-bypass-router-dae-declarative.md)
