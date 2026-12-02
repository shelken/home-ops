---
date: 2026-10-04
status: superseded
---

# K8s 节点 DNS 显式指向外部地址，经旁路由解析

> 已被 [ADR-0012](./0012-k8s-node-dns-bypass-router.md) 取代：节点 DNS 直接填旁路由地址，不再依赖 53 端口劫持。以下为当时的决策记录

K8s 节点的主网卡 DNS 固定为 `1.1.1.1 8.8.8.8` 并忽略 DHCP 下发的 DNS。这两个地址是公网非 CN 地址，查询必须跨三层网关到达旁路由，进入旁路由（决策时为 daed，现为 sing-box）的 DNS 模块按域名分流：境外域名经代理 DoH，境内域名走国内 DNS，内网域名回弹主路由。节点若沿用 DHCP 下发的主路由 DNS，查询经二层直达主路由，不经过旁路由。配置在 nix-config 的 `hosts/k8s/common.nix`，运维见 [dns-settings](../dns-settings.md)

## Considered Options

- 主路由 DHCP 全局下发 Option 6：旁路由有客户端白名单，非白名单设备的 DNS 查询会直连公网，被污染且失去 `.lan` 与 `*.int` 解析
- 指定 `223.5.5.5`：旁路由对它直接放行，查询跳过 DNS 模块，拿到国内污染 IP

## Consequences

- 节点解析依赖旁路由运行，节点 IPv4 默认路由本来就指向旁路由，没有新增单点
- 节点的 IPv6 出网不在本决策范围，见 [ADR-0005](0005-k8s-node-no-ipv6-egress.md)
- 2026-11：旁路由由 dae 换成 sing-box，机制不变：三个 k8s 节点在白名单内，发往 `1.1.1.1` 的 53 端口查询被劫持进 sing-box 的 DNS，`223.5.5.5` 在放行清单里。配置见 nix-config 的 `modules/features/network/singbox-config/README.md`
- 因果更正：最初认为节点 DNS 绕过旁路由会让境外流量未被嗅探、被 GFW SNI 重置，该因果已被实测推翻。断流来自旁路由的白名单规则 `!mac(...) && !sip(...) -> must_direct`，它将非白名单主机的全部流量与 DNS 在 eBPF 层直接短路
