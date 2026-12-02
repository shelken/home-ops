# BGP 路由配置 (BIRD)

主路由 `router-mine`（AS 64513）与集群三台本地节点（AS 64514）建立 eBGP 对等，学习 Pod 网段（`10.42.0.0/16`）与 Cilium LoadBalancer 网段（`192.168.69.0/24`）

## 拓扑与对等表

```text
router-mine (192.168.6.1, AS 64513)
  ├── eBGP ── sakamoto-k8s (192.168.6.80,  AS 64514)
  ├── eBGP ── homelab-1    (192.168.6.110, AS 64514)
  └── eBGP ── yuuko-k8s    (192.168.6.81,  AS 64514)
```

- 集群侧 Cilium BGP 配置见 [`k8s/infra/common/kube-system/cilium/app/networks.yaml`](../../../k8s/infra/common/kube-system/cilium/app/networks.yaml) 与 [Cilium README](../../../k8s/infra/common/kube-system/cilium/README.md)
- 路由器侧 BIRD 配置由 nix-config 的 `hosts/router-mine/home-ops/bird.nix` 声明，使用 `just router::push` 下发，邻居地址取自 nix-config 的 `vars/networking.nix`（见 [ADR-0010](../../adr/0010-router-bird-avahi-declared-in-nix-config.md)）
- 下发时先跑 `bird -p` 校验，通过后执行 `birdc configure` 软重载，不中断既有会话；校验失败时保留旧配置
- 主路由防火墙对 `192.168.69.0/24` 配置 `NOTRACK`（nix-config `hosts/router-mine/home-ops/firewall.nix`），避免 Cilium DSR 非对称路由被连接跟踪丢包

## 服务管理与验证

```bash
# 服务状态与重载
/etc/init.d/bird status
/etc/init.d/bird restart

# 查看 BGP 邻居会话（三个本地节点均应为 Established）
birdc show protocols

# 查看学习到的 Pod /24 与 LB /32 路由
birdc show route
ip route | grep -E '10\.42\.|192\.168\.69\.'
```

预期：`router-mine` 应从三个本地节点分别学到各节点的 `10.42.x.0/24` PodCIDR；对于配置了 `externalTrafficPolicy: Local` 的 LoadBalancer 服务，对应的 `192.168.69.x/32` 路由仅由当前存在本地 endpoint 的节点通告，不要把「每个节点都通告所有 LB `/32`」当作健康判据

## 相关文档

- [VLAN 配置](./vlan.md)
- [mDNS 配置](./mdns.md)
- [Cilium 网络与 BGP](../../../k8s/infra/common/kube-system/cilium/README.md)
