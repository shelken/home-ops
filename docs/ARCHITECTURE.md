# 架构总览

本文件描述 homelab 的网络拓扑、入口流量、监控采集、备份链路与 Flux 部署链路。公网入口地址以占位符表示，内网地址与网段按真实值描述。物理部署组件清单见 [README](../README.md)

![集群全景架构动态图](./assets/svgs/cluster-architecture.svg)

> 实线为数据流，虚线为解析与控制面信令（DNS 查询、eBGP 路由宣告）。自上而下的层级即依赖顺序：公网与解析 → VPS 边缘 / 家庭网络 → 覆盖隧道 → k3s 集群 → 3-2-1 容灾

## 网络拓扑

```mermaid
graph LR
    Internet["互联网"]
    F50["F50 · 192.168.10.1"]

    subgraph HOME["家庭内网"]
        Router["主路由 OpenWrt · 192.168.6.1"]
        BYPASS["旁路由 sing-box · 192.168.6.3"]

        subgraph VLAN6["VLAN 6 · 192.168.6.0/24"]
            SAKAMOTO["sakamoto · 192.168.6.144"]
            YUUKO_HOST["Mac mini · 192.168.6.11"]
            PVE_NODE["PVE · 192.168.6.213"]
        end

        subgraph VLAN50["VLAN 50 · IoT · 192.168.50.0/24"]
            IOT["智能家居设备"]
        end
    end

    subgraph K8S["k3s 集群 (home)"]
        CP["control-plane,etcd · 192.168.6.80"]
        WORKER["control-plane,etcd · 192.168.6.110"]
        WORKER2["control-plane,etcd · 192.168.6.81"]
        VIP["API VIP (keepalived) · 192.168.6.90"]
        REMOTE["remote agent · vps-oc-arm"]

        subgraph LBIPAM["Cilium LB IPAM · 192.168.69.0/24"]
            K8SGW["k8s-gateway · .41"]
            ENV_EXT["envoy-external · .45"]
            ENV_INT["envoy-internal · .46"]
            ENV_REMOTE["envoy-remote · .47"]
        end
    end

    VPS["VPS · Tailscale 100.97.2.0/24"]

    Internet <--> F50 <--> Router
    BYPASS -->|"default route"| Router
    SAKAMOTO & CP & WORKER & WORKER2 -->|"default gateway"| BYPASS
    Router <--> SAKAMOTO & YUUKO_HOST & PVE_NODE
    Router <-->|"eBGP"| CP & WORKER & WORKER2
    Router <-->|"WireGuard + eBGP"| REMOTE
    SAKAMOTO --- CP
    YUUKO_HOST --- WORKER2
    PVE_NODE --- WORKER
    IOT -->|"Multus VLAN 50"| WORKER
    VPS <-->|"Tailscale"| WORKER
```

非显然网络约束：

- 旁路由（sing-box）配置由 nix-config 声明（dae 时期见 [ADR-0007](adr/0007-bypass-router-dae-declarative.md)），自身默认路由仍指向主路由
- k3s 节点默认网关与主网卡 DNS 直指旁路由，禁用 IPv6 RA 默认网关（[ADR-0005](adr/0005-k8s-node-no-ipv6-egress.md)），细节见 [DNS 分流与节点策略](network/dns.md)
- 需要 IPv6 直连或接入 IoT VLAN 50 的 Pod 通过 Multus 附加网络独立出入站，固定地址见 [网络清单](network/inventory.md)
- 主路由 VLAN / mDNS / eBGP 对接见 [路由器配置对接](network/router/README.md)
- Tailscale subnet router 采用双入口原生 HA：集群内 `ts-router`（`k8s-router`）通告 `192.168.6.0/24`、`192.168.10.0/24`、`192.168.69.0/24` 并兼任 exit node，旁路由（配置由 nix-config 声明）同前缀通告 `192.168.6.0/24` 与 `192.168.69.0/24`；集群侧 `k8s-router` 与 `vps-egress` 均设 `acceptRoutes: false` 防路由环路（旁路由在跨站切换至 TS 模式时按需开启并隔离同前缀 HA），旁路由离线时 `k8s-router` 经 Multus IPv6 独立兜底回源
- 远程节点 `vps-oc-arm` 由 nix-config 隔离跨站 WireGuard（`wg0`）与 Tailscale 路径，避免 Tailscale 借道 `wg0`

## 服务分布

- 集群服务：`k8s/apps/`
- VPS 容器：nix-config 的 `hosts/vps/vps-cc/apps/`
- 宿主机（sakamoto）容器：nix-config 的 `hosts/sakamoto/apps/compose.yaml`

## 入口流量

```mermaid
graph LR
    Client["公网客户端"]
    LAN["内网 / Tailscale 客户端"]

    subgraph ENTRY["入口层"]
        VPS_Caddy["VPS Caddy (v4)"]
        Caddy_Ext["caddy-external (v6)"]
        Caddy_Remote["caddy-remote (v4/v6)"]
    end

    subgraph GW["Envoy Gateway"]
        ENV_EXT["envoy-external"]
        ENV_INT["envoy-internal"]
        ENV_REMOTE["envoy-remote"]
    end

    Client -->|"A *"| VPS_Caddy -->|"Tailscale"| ENV_EXT
    Client -->|"AAAA *"| Caddy_Ext --> ENV_EXT
    Client -->|"edge-external"| Caddy_Remote --> ENV_REMOTE
    ENV_EXT --> GeoIP["GeoIP 过滤 (CN/HK + VPS)"] --> Route["HTTPRoute"]
    ENV_REMOTE --> Route
    LAN -->|"k8s-gateway / subnet router"| ENV_INT --> Route
```

| 入口 | 范围 | DNS 链 | 终点 |
| --- | --- | --- | --- |
| VPS Caddy (v4) | 公网 | A `*` → VPS → Tailscale | `envoy-external` |
| `caddy-external` (v6) | 公网 | AAAA `*` → 集群 v6（DDNS） | `envoy-external` |
| `caddy-remote` (v4/v6) | 公网 | A/AAAA `edge-external` → `vps-oc-arm` | `envoy-remote` |
| `envoy-internal` | 内网 | 旁路由 → 主路由 → `k8s-gateway` → LB | `envoy-internal` |
| Tailscale | 内网 | 直连 → `ts-router` / 旁路由双入口 HA | 集群服务 |

- DNS 解析链、主路由 dnsmasq 归属与内部域契约见 [DNS 分流与契约](network/dns.md)（决策见 [ADR-0002](adr/0002-internal-domain-layering.md)、[ADR-0003](adr/0003-internal-dns-via-gateway.md)）
- VPS Caddy 具体路由规则由 nix-config 的 `hosts/vps/vps-cc/apps/` 声明，本仓不复写

## 监控与日志采集

```mermaid
graph LR
    VPS["VPS (node-exporter / Caddy / Fluent Bit)"] --> TS["ts-vps-cc.network.svc"]
    SAKA["sakamoto (node-exporter / Caddy)"] --> VM["VictoriaMetrics"]
    YUUKO["yuuko (node-exporter)"] --> VM
    ROUTER["主路由 (node-exporter)"] --> VM
    TS --> VM
    VPS --> VL["VictoriaLogs"]
    FB_K8S["集群 Fluent Bit"] --> VL
    Gatus["Gatus"] --> TS & Public["VPS 公网 URL"]
```

外部与特殊抓取目标（含 k3s 内嵌 etcd 与 comin）见 [victoria-metrics README](../k8s/apps/observability/victoria-metrics/README.md)

## 备份链路

```mermaid
graph TB
    PVC["PVC (Longhorn)"] --> Kopiur["Kopiur (每小时)"] --> KopiurBucket["RustFS :9000 · kopiur 桶"]
    PG["PostgreSQL (CNPG)"] --> Barman["Barman Cloud"] --> CnpgBucket["RustFS · cloudnative-pg 桶"]
    KopiurBucket -->|"每日复制"| Replicate["SnapshotReplication"] --> OpenList["集群 OpenList WebDAV"] --> Cloud["139 云盘"]
    CnpgBucket --> HostKopia["宿主机 Kopia (排除 kopiur 桶)"] --> Cloud
    HOST_DATA["宿主机 / VPS 数据"] --> HostKopia
```

- 宿主机 RustFS 提供双端点：CNPG 走内部 HTTPS 代理 `https://rustfs.${INTERNAL_DOMAIN}`，Kopiur 走明文直连 `sakamoto.lan:9000`（控制台 `https://rustfs-ui.${INTERNAL_DOMAIN}`，健康检查 `/health/ready`）
- 集群外主机 Kopia 仓库配置与 139 云盘存储凭据不在 Git 内声明
- 恢复、故障切换与快照查看见 [Kopiur runbook](runbooks/kopiur.md)、[CloudNativePG README](../k8s/apps/database/cloudnative-pg/README.md) 与 [ADR-0008](adr/0008-kopiur-cloud-snapshotreplication.md)

## Flux 部署链路

```mermaid
graph TB
    GIT["GitHub (main)"] -.-> REPOS["flux-repositories<br/>k8s/clusters/common/repos/"]
    GIT --> APPS["apps (wait: false)<br/>k8s/clusters/home/apps.yml → k8s/apps/"]
    APPS --> NS["k8s/apps/{namespace}/kustomization.yaml<br/>(components/common + cluster-settings/home)"]
    NS --> CHILD["k8s/apps/{namespace}/{app}/ks.yaml<br/>(dependsOn 控制跨模块顺序)"]
    CHILD -.-> APPDIR["app/ (HelmRelease / ExternalSecret)"]
    APPDIR --> POD["Pod / Service / Secret"]
```

当前运行 `home` 单集群（含远程节点 `vps-oc-arm`，见 [ADR-0014](adr/0014-single-cluster-remote-agent-and-gateway.md)），应用声明已拍平为单层目录（见 [ADR-0015](adr/0015-flatten-single-cluster-apps-layout.md)）

| 层 | Kustomization | 入口 | 等待上游 | 说明 |
| --- | --- | --- | --- | --- |
| 0 | `flux-system` GitRepository | bootstrap 创建 | 无 | 监听仓库触发同步 |
| 1 | `flux-repositories` | `repos.yaml` → `k8s/clusters/common/repos/` | 无 | 预注册 Helm chart 源 |
| 2 | `apps` | `k8s/clusters/home/apps.yml` → `k8s/apps/` | 无 | 单层纳管启用命名空间，`wait: false` |
| 3 | 各子 Kustomization | `k8s/apps/<namespace>/<app>/ks.yaml` | `apps` 与 `dependsOn` | 独立 `ks.yaml` 与 `app/` 子目录 |

关键设计取舍：

- **顶层 `wait: false`**：若父级设为 `wait: true`，单个子级失败会递归阻塞整层；跨模块依赖顺序改由子级 `dependsOn` 声明
- **变量注入**：顶层引入 `components/cluster-settings/home`，子级自动获得 `cluster-secrets` 与 `cluster-settings` 变量；自举基座用 `cluster-secrets.flux/disabled: "true"` 或 `substitution.flux/disabled: "true"` 跳过防循环依赖
- **失败重试**：默认 `retries: 0` 会让失败的 HelmRelease 停在 `Stalled: True` 终态（含未用 `chartRef` 的 HelmRelease）；静态校验分工见 [AGENTS.md](../AGENTS.md)
- **远程节点与本地 context**：`vps-oc-arm` 经 WireGuard 与 `bgp-remote` 接入并承接 `caddy-remote` / `envoy-remote` / `crowdsec-appsec-remote` / `coredns-remote`；历史 `edge` 模板归档于标签 `archive/edge-multicluster`
