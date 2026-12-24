# DNS 分流、内部域契约与节点策略

本文件收口公网/内网 DNS 解析链、主路由 `dnsmasq` 记录归属、内部域契约与 k8s 节点 DNS / IPv6 出网策略

## DNS 解析链

```text
公网服务:  A *. → <VPS_IP>（手动）
           AAAA homelab-external.${MAIN_DOMAIN} → 集群 v6（caddy-external DDNS 更新）
           edge-external.${MAIN_DOMAIN} → 远程节点 vps-oc-arm（caddy-remote / envoy-remote）
           ExternalDNS 按 gateway-type=external 自动管理各子域名记录（覆盖 envoy-external 与 envoy-remote）

VPS 本机 DNS:
  127.0.0.1 → dnsmasq
    ├── INTERNAL_DOMAIN 与 MAIN_DOMAIN → k8s-gateway（内部域优先）
    └── 其他域名 → 公网 DNS（<PUBLIC_DNS>）

K8s 节点本机 DNS（nix-config）:
  systemd-resolved → 旁路由 sing-box (53)
    ├── 境内域名 → 境内公共 DNS → 直连
    ├── 境外域名 → 海外 DoH → 走代理
    └── 内网域名（*.int 与 *.lan） → 主路由 (192.168.6.1)
```

## 内网记录归属

- **集群内权威**：`k8s-gateway` 根据 HTTPRoute、Service 与 Ingress 动态应答
- **主域未命中记录**：由 `k8s-gateway` 转发到公网递归
- **内部域未命中记录**：由 `k8s-gateway` 直接在内存返回 NXDOMAIN/NODATA，不向外递归也不回踢路由器（避免转发死循环）
- **集群外自举**：路由器 `dnsmasq` 的 `address` 记录配合 `address_as_local`，对记录名本地权威应答（A 与 AAAA 均不转发）
- **路由器分流**：`dnsmasq` 的 `server` 把主域与内部域转给 `k8s-gateway`
- **所有权**：以上规则由 nix-config 的 `hosts/router-mine/home-ops/dns.nix` 声明并经 UCI 原生选项下发；home-ops 不再下发 `dnsmasq` 文件

检查方式：

```bash
ssh <ROUTER> 'uci show dhcp.@dnsmasq[0] | grep -E "\\.(server|address|address_as_local)="'
dig @<ROUTER_IP> <BOOTSTRAP_NAME> A
```

后端决策见 [ADR-0003](../adr/0003-internal-dns-via-gateway.md)，所有权见 [ADR-0009](../adr/0009-router-dnsmasq-declared-in-nix-config.md)，旁路由分流策略见 [ADR-0012](../adr/0012-k8s-node-dns-bypass-router.md)

## 内部域契约

决策见 [ADR-0002](../adr/0002-internal-domain-layering.md)

- **域名分层**：内部入口用 `${INTERNAL_DOMAIN}`（`int.<MAIN_DOMAIN>`），公网入口用 `${MAIN_DOMAIN}`
- **证书**：主域 Certificate 含 `*.${INTERNAL_DOMAIN}`，与主域共用同一 Secret，见 [`certificate.yaml`](../../k8s/apps/network/certificates/export/certificate.yaml)
- **不发布到公网**：Cloudflare 的 ExternalDNS 仅筛选 `app.ooooo.space/gateway-type=external`（`envoy-external` 与 `envoy-remote`），公网无内部域记录；家用网络内直接 `dig` 会被本地劫持返回内网地址，复核用 DoH（公网应为 `Status: 3` NXDOMAIN）
  ```bash
  curl -s -H 'accept: application/dns-json' 'https://<PUBLIC_DOH>/dns-query?name=x.<INTERNAL_DOMAIN>&type=A'
  ```
- **解析路径**：

  | 客户端 | 路径 |
  | --- | --- |
  | LAN 设备、VPS | 路由器或 VPS 的 `dnsmasq` → `k8s-gateway`；集群外自举名称为路由器 `dnsmasq` 的 `address` 记录 |
  | K8s 节点 | 经旁路由转回主路由，见 [ADR-0012](../adr/0012-k8s-node-dns-bypass-router.md) |
  | SFM 客户端 | 由 proxy 仓库的 sing-box 配置在本地静态应答，不依赖家庭 DNS，见 [proxy #46](https://github.com/shelken/proxy/issues/46) |

- **入口 IP 变化**：路由器的自举记录（nix-config 的 `home-ops/dns.nix`）与各客户端静态应答须同步更新，否则两侧指向不同入口

## 策略

以下策略适用于全部 k8s 节点，由 nix-config 的 `hosts/k8s/common.nix` 声明并落地为 `systemd-networkd` 配置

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
- k3s containerd 的镜像端点失败与回退只写进 `containerd.log`，不进 journal，排查拉镜超时勿只看 `journalctl`
  ```bash
  ssh <NODE> 'grep "trying next host" /var/lib/rancher/k3s/agent/containerd/containerd.log | tail -n 20'
  ```

## 修复

修改 nix-config 的 `hosts/k8s/common.nix` 后重新 deploy 节点（流程见 nix-config `hosts/k8s/README.md`）
