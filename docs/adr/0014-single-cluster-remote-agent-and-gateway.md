---
date: 2026-12-08
status: accepted
---

# 中止独立 edge 集群，改为 home 单集群远程节点与远程入口架构

独立边缘集群 `edge` 虽然复用了 [ADR-0013](0013-multicluster-gitops-layout.md) 的多集群目录布局，但在客户端源 IP 识别（`directSourceIP` 与 `xForwardedFor`）、IPv6 单栈 `ServiceLB`、GitHub Webhook 同步以及跨集群 Gatus 自动发现上持续引入策略与运维割裂。因此决定中止独立 `edge` 集群，回到 `home` 单集群统一治理，同时保留多集群目录结构与 `edge/` 清单作为冷备模板：

1. **保留多集群布局作冷备，业务回切 `home`**：继续遵循 [ADR-0013](0013-multicluster-gitops-layout.md) 的 Phase 1 平等目录结构与 `.ast-grep/rules/` 布局护栏，保留 `k8s/clusters/edge/`、`k8s/apps/edge/`（移除业务命名空间后）及 `bootstrap/helmfile-edge.yaml` 作为冷备模板，不再对 `edge` 进行日常运行与变更；原部署在 `edge` 的工作负载回切至 `home` 集群。
2. **远程节点以 `k3s agent` 接入 `home` 并经内核 WireGuard 打通数据面**：`vps-oc-arm` 以远程节点身份加入 `home` 单集群，携带节点标签 `node-type=remote` 与污点 `node-type=remote:NoSchedule`，默认隔离家庭普通负载，仅承接显式调度的远程工作负载与远程入口。跨站链路采用 OpenWrt 主路由（`router-mine`）与 `vps-oc-arm` 之间的内核 WireGuard 隧道（`10.99.0.0/30`，MTU `1420`），配合 Cilium `bgp-remote` 对等体（仅通告 `PodCIDR` `10.42.0.0/16`，不通告家庭 `LoadBalancer` 网段）及家庭三节点（`sakamoto-k8s`、`homelab-1`、`yuuko-k8s`）指向 `192.168.6.1` 的静态路由（绕开旁路由 `192.168.6.3`）实现跨站三层互通；受 Cilium `#39740`（`bpf_fib_lookup` 从 L2 veth 转发至 L3 `wg0` 需留出 14B 以太网头余量）约束，全集群统一 `MTU: 1400`，保持 `home` 侧 Cilium `native + eBGP + DSR` 模式不变；远程节点同时通过复用同一 `OCIRepository/coredns` 的 `HelmRelease/coredns-remote` 与 `CiliumLocalRedirectPolicy` 实现本机 DNS 解析，避免远程 Pod 跨站查询家庭侧分流 DNS。
3. **在单集群内落地对称的远程入口链路**：在远程节点上固定调度 `caddy-remote` + `envoy-remote` + `crowdsec-appsec-remote`：
   - `caddy-remote` 以 `hostNetwork: true` 直接承接远程节点公网 IPv4/IPv6 与 HTTP/3 流量，复用集群内既有 TLS 证书并在转发前注入 1 跳 `X-Forwarded-For`；
   - `envoy-remote` 作为远程入口网关实例，打标 `app.ooooo.space/gateway-type: external`，承接来自 `caddy-remote` 的流量并按 `HTTPRoute` 路由至后端服务；同时以 `LoadBalancer` 暴露 `192.168.69.47`，供家庭内网 `k8s-gateway` 返回可达地址；
   - `envoy-remote` 的 `LoadBalancer` 使用 `externalTrafficPolicy: Cluster` 与 `service.cilium.io/forwarding-mode: snat`：家庭本地节点通过现有 eBGP 通告 `192.168.69.47/32`，回程经家庭节点 SNAT，避免主路由 `wg_remote` 的 `allowed_ips` 丢弃以 `192.168.69.47` 为源的 DSR 回包；远程节点自身仍只通告 PodCIDR；
   - `crowdsec-appsec-remote` 作为本机无状态 WAF 与 `envoy-remote` 同节点协作，避免跨广域网回传 WAF 判定流量；
   - 家庭侧既有的 `vps-cc` 与 `caddy-external` 公网接入链路保持不变。
4. **策略、DNS、监控与 GitOps 同步 100% 统一**：因家庭入口（`caddy-external` → `envoy-external`）与远程入口（`caddy-remote` → `envoy-remote`）均采用「1 跳 Caddy 前置 + Envoy Gateway」对称形态，集群内 `ClientTrafficPolicy`（统一 `xForwardedFor.numTrustedHops: 1`）、GeoIP `SecurityPolicy`（通过 `targetSelectors` 自动覆盖全部外部网关）、`cloudflare-dns`（通过 `--gateway-label-filter` 统一发现外部网关）、Gatus 自动发现与 Flux Webhook 同步均回归单一集群、单一策略，不再存在双集群特例。

## Considered Options

- **继续维护独立 `edge` 集群**：需长期维护两套 `ClientTrafficPolicy`（`directSourceIP` 与 `xForwardedFor`）、两套 Flux/Webhook 与 BWS 凭据、独立 IPv6 `ServiceLB` 适配以及跨集群 Gatus 聚合，治理由此持续割裂，维护成本高于多集群隔离收益
- **为 `edge` 单独引入第二套 Cilium**：虽可补齐部分网络能力，但单节点云主机运行完整 Cilium 控制面资源开销高，且无法消除双集群在入口策略、DNS、Gatus 与 Flux 同步上的双份维护
- **复用 `ts-router` Pod 作为跨站数据面**：`ts-router` 默认开启单向 SNAT、无双向原生路由，`tailscale0` 默认 MTU 仅 1280，且 `ts-router` Pod 重启会同时中断跨站控制面与数据面链路，不如主机内核 WireGuard 稳定透明
- **彻底去除 Caddy，改由 Envoy Gateway 直接前置接公网流量**：Envoy Gateway 不支持 Gateway 级 CrowdSec `extAuth` 与 Route 级 Authelia `extAuth` 串行叠加（Route 级会覆盖 Gateway 级），且家庭 `caddy-external` 依赖单副本固定 MAC 对齐主路由 IPv6 防火墙规则，无法直接迁入双副本 `envoy-external`；若仅在远程侧去除 Caddy 还会破坏家庭侧与远程侧统一的 1 跳 XFF 语义，导致 `ClientTrafficPolicy` 再次分裂

## Consequences

- **收益**：`ClientTrafficPolicy`、GeoIP `SecurityPolicy`、`cloudflare-dns`、Gatus 自动发现、Prometheus/Alertmanager 与 Flux Webhook 在 `home` 单集群内 100% 统一；远程节点上的服务可经远程入口直接响应公网请求而不绕回家庭宽带，且家庭侧 `vps-cc` + `caddy-external` 链路零变更
- **远程入口双路径**：公网经 `edge-external` → `caddy-remote` → `envoy-remote`；家庭内网经 `192.168.69.47` 进入同一网关，两条路径共享同一套 Gateway、GeoIP 与 Gatus 策略
- **信任面扩大**：`vps-oc-arm` 成为 `home` 集群工作节点后，其宿主机进入集群控制面与数据面信任边界，必须保持主机防火墙开启，仅开放公网入口必需端口与 WireGuard 隧道端口，禁止将控制面与内部端口暴露至公网
- **直连源站拉取镜像**：`vps-oc-arm` 直接从源站拉取容器镜像，不配置家庭侧的镜像端点，避免拉取镜像时流量跨 WireGuard 隧道回传家庭宽带
- **全集群 MTU 统一为 1400**：跨站 WireGuard 隧道 MTU 为 1420，结合 Cilium `#39740` 要求 Pod MTU 不高于 L3 出口 MTU 减 14B 以太网头，Cilium 全集群统一配置 `MTU: 1400`，家庭局域网内 Pod 间通信的巨帧上限随之收窄至 1400（对家庭集群业务吞吐影响可忽略）
- **冷备目录保留**：`k8s/clusters/edge/`、`k8s/apps/edge/` 与 `bootstrap/helmfile-edge.yaml` 保留在仓库中且受 `.ast-grep/rules/` 持续校验，未来若确有强隔离需求可随时按 [ADR-0013](0013-multicluster-gitops-layout.md) 重新拉起独立集群，但日常不再维护其运行时状态
