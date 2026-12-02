# K8s 节点 DNS 与 IPv6 出网策略

适用于全部 k8s 节点，由 nix-config 的 `hosts/k8s/common.nix` 声明并落地为 `systemd-networkd` 配置。内网记录归属与主路由 `dnsmasq` 规则见 [架构总览](../ARCHITECTURE.md#内网记录归属)

## 策略

| 对象 | 设置 |
| --- | --- |
| 默认 IPv4 路由网卡 | `DNS=<旁路由地址>`、`DNSDefaultRoute=true` |
| 其他网卡 | `DNSDefaultRoute=false` |
| 所有网卡 | 忽略 DHCPv4、DHCPv6、RA 下发的 DNS 与 RA 搜索域；RA 不提供默认网关 |

## 原因与约束

- **DNS 直指旁路由**：旁路由 sing-box 在 53 端口按域分流，内网域回转主路由；沿用主路由 DHCP DNS 会绕过旁路由（见 [ADR-0012](../adr/0012-k8s-node-dns-bypass-router.md)）
- **忽略 DHCPv6 与 RA DNS**：防止拿到运营商 DNS 导致解析污染
- **禁用 RA 默认网关**：避免境外双栈流量绕过旁路由直连 F50 被限速（见 [ADR-0005](../adr/0005-k8s-node-no-ipv6-egress.md)）
- **禁止项**：不在主路由全局下发 DHCP option 6（旁路由有白名单，非白名单设备会直查公网并丢失内网解析）；不指定 `223.5.5.5` 作触发地址（旁路由对其直接放行，跳过 DNS 分流）

## 检查与排障

### 1. 节点路由与 DNS 检查

```bash
resolvectl status
ip -4 route show default
ip -6 route show default
sudo grep -H -E '^(ROUTER|DNS|CLASSLESS_ROUTES)=' /run/systemd/netif/leases/*
curl -4 -s -o /dev/null -w '%{http_code} %{time_total}s\n' -m 8 https://<DUAL_STACK_HOST>
curl -6 -s -o /dev/null -w '%{http_code} %{time_total}s\n' -m 8 https://<DUAL_STACK_HOST>
```

预期与要点：

- 默认 IPv4 网卡的 DNS 只有旁路由地址，无 IPv6 DNS server；Lima NAT 口（`eth0`）只要 `DNSDefaultRoute=false` 就不会生效
- `ip -6 route show default` 无输出
- lease 里 `ROUTER=`（option 3）与 `DNS=`（option 6）相互独立；若启用 DHCP option 121（RFC 3442），必须把 default route 也写进 121，否则客户端忽略 option 3
- 排查境外访问慢时，先对比 `curl -4` 与 `curl -6`

### 2. 解析器与镜像拉取排障

- 按报错文本区分容器解析器：musl 报 `Try again` 或 `Name does not resolve`（A/AAAA 任一失败即判整名失败），glibc 报 `Temporary failure in name resolution`，Go 纯解析器不输出这两类文本
- k3s containerd 的镜像端点失败与回退只写进 `containerd.log`，不进 journal，排查拉镜超时勿只看 `journalctl`：
  ```bash
  ssh <NODE> 'grep "trying next host" /var/lib/rancher/k3s/agent/containerd/containerd.log | tail -n 20'
  ```

## 修复

修改 nix-config 的 `hosts/k8s/common.nix` 后重新 deploy 节点（流程见 nix-config `hosts/k8s/README.md`）
