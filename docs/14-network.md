# 网络配置记录（IPv6 入站）

现行 k8s 节点禁用了 IPv6 RA 默认网关且 Cilium 未启用 IPv6（见 [ADR-0005](adr/0005-k8s-node-no-ipv6-egress.md) 与 [DNS 配置与排障](./dns-settings.md)）；需要公网 IPv6 直连的 Pod 通过 `multus-ipv6` 固定 MAC 生成稳定 EUI-64 地址获取公网 GUA（见 [`k8s/infra/common/network/multus/networks/README.md`](../k8s/infra/common/network/multus/networks/README.md)）

## 动态前缀下的 IPv6 防火墙放行技巧

家用宽带 IPv6 前缀动态变化，主路由防火墙用**后缀掩码**精准放行指定 Pod 的 EUI-64 后缀，无需随前缀变化改规则：

- 目的地址写法：`::<EUI-64 后缀>/::ffff:ffff:ffff:ffff`
- 主路由当前实际声明见 nix-config `hosts/router-mine/home-ops/firewall.nix`（放行 `caddy-external`、`qbit`、`ss-rust`、`tailscale`）

## 参考

- [HomeLab 中 K3s 的 IPv6 配置](https://yadom.in/archives/k3s-ipv6-configuration.html)
