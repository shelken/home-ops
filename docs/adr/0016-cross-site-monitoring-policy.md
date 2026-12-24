---
date: 2026-12-24
status: accepted
---

# 跨站目标默认关闭业务 Monitor，必需基础设施按需降频抓取

[ADR-0014](0014-single-cluster-remote-agent-and-gateway.md) 将远程节点 `vps-oc-arm` 接入 `home` 单集群后，集群内默认的 `ServiceMonitor` / `PodMonitor` 会自动跨 WireGuard 隧道持续抓取所有目标；实测过去 7 天，`vps-oc-arm` 的 `wg0` 出站总流量为 2.81 GB，其中 Prometheus 抓取约占 1.89–2.07 GB（折合每月约 8.1–8.9 GB，含 `fluent-bit` 未启用 gzip 的原始字节流）；外部 VPS `vps-cc` 经 Tailscale 抓取 `node-exporter` 与 `caddy` 折合每月约 1.4–1.55 GB。

因此确立跨站目标（涵盖 `node-type: remote` 的远程节点以及经 Tailscale 抓取的集群外 VPS，见 [GLOSSARY.md](../../GLOSSARY.md)）的统一监控策略：

1. **业务服务 Monitor 默认关闭**：指定调度到远程节点的服务，或位于跨站外部 VPS 上的业务服务，除非存在明确排障或 SLA 必要，否则不得开启 Prometheus `ServiceMonitor` / `PodMonitor`（存活探测优先复用 Gatus 等低频探针）：
   - `echo`（`node-type: remote`）关闭 `serviceMonitor` 与 `ECHO_METRICS_ENABLED`；
   - `envoy-remote` 从共享 `PodMonitor/envoy-proxy` 中通过 `matchExpressions`（`gateway.envoyproxy.io/owning-gateway-name NotIn [envoy-remote]`）排除，保留家庭网关 `envoy-external` 与 `envoy-internal` 抓取不变；
   - `weixin-runtime`、`sbtools-server`、`caddy-remote`、`crowdsec-appsec-remote` 与 `actions-runner` 维持无 Monitor 状态。
2. **必需基础设施与低频关键运维组件保留抓取但按需降频**：
   - `node-exporter`（支撑 `NodeMemoryPressure`、`NodeImageFilesystemOverKubeletThreshold` 告警）、`fluent-bit` 与 `ScrapeConfig/vps-cc` 统一由默认 `30s` 调整为 `60s`，告警规则 `for: 5m/15m` 判定语义不受影响；
   - `cilium-agent` 与 `kubelet` 已为 `60s`，`caddy-vps-cc` 已为 `60s`，均保持不变；
   - 轮询周期较长的关键运维组件（如 `comin`，`pollInterval: 300s`）按其自身状态变化周期设置 `scrapeInterval: 300s`。

## Considered Options

- **仅在业务侧关闭，基础设施维持 `30s`**：不触碰 `node-exporter`、`fluent-bit` 与 `vps-cc`，但 `fluent-bit` 未启用 gzip 且 `node-exporter` 仍占最大头，错失约 1.8 GB/月的低成本节省
- **为远程节点单独拆分一套低频 `ServiceMonitor`**：家庭节点维持 `30s`、仅跨站节点降为 `60s/120s`，需长期维护两套并行的 Monitor 与 relabel 规则，复杂度高于收益
- **保留 `envoy-remote` 指标并全量将 `PodMonitor/envoy-proxy` 调至 `60s`**：家庭主入口观测粒度变粗，同时仍持续为 `envoy-remote` 支付约 0.8 GB/月的跨站抓取流量

## Consequences

- **收益**：基于当前 7 天实测字节数折算，`echo`（~0.20 GB/月）、`envoy-remote`（~1.61 GB/月）关闭，叠加 `node-exporter` / `fluent-bit` / `vps-cc` 降频至 `60s`（~1.8 GB/月），合计每月减少约 3.6 GB 跨站抓取流量；后续新增远程节点服务有了明确统一的默认规则
- **观测范围收窄**：不再在 Grafana `envoy-proxy` 仪表盘与 Prometheus 中看到 `envoy-remote` 的 Envoy 指标，也不再采集 `echo` 的指标；若日后确需针对 `envoy-remote` 排查延迟或 5xx，可临时移除 `PodMonitor/envoy-proxy` 的 `matchExpressions` 或单独建立低频 `PodMonitor`
- **家庭节点同步降频**：`node-exporter` 与 `fluent-bit` 的 `60s` 抓取间隔同时作用于家庭节点，30s 级尖峰采样粒度收窄至 60s（现有告警 `for: 5m/15m` 不受影响）
- **历史基线参考**：`fluent-bit` 当前 HTTP metrics 端点未支持 gzip，若后续升级启用压缩可进一步降低约 80% 单次字节数
