---
date: 2026-12-24
status: accepted
---

# 跨站目标默认关闭业务 Monitor，必需基础设施按需降频抓取

[ADR-0014](0014-single-cluster-remote-agent-and-gateway.md) 将远程节点 `vps-oc-arm` 接入 `home` 单集群后，集群内默认的 `ServiceMonitor` / `PodMonitor` 会自动跨站抓取所有目标；外部 VPS `vps-cc` 也经 Tailscale 暴露指标被集群 Prometheus 持续采集。

因此确立跨站目标（涵盖 `node-type: remote` 的远程节点以及经 Tailscale 抓取的集群外 VPS，见 [GLOSSARY.md](../../GLOSSARY.md)）的统一监控策略：

1. **业务服务 Monitor 默认关闭**：指定调度到远程节点的服务，或位于跨站外部 VPS 上的业务服务，除非存在明确排障或 SLA 必要，否则不得开启 Prometheus `ServiceMonitor` / `PodMonitor`（存活探测优先复用 Gatus 等低频探针）：
   - `echo`（`node-type: remote`）关闭 `serviceMonitor` 与 `ECHO_METRICS_ENABLED`；
   - `envoy-remote` 从共享 `PodMonitor/envoy-proxy` 中通过 `matchExpressions`（`gateway.envoyproxy.io/owning-gateway-name NotIn [envoy-remote]`）排除，保留家庭网关 `envoy-external` 与 `envoy-internal` 抓取不变；
   - `weixin-runtime`、`sbtools-server`、`caddy-remote`、`crowdsec-appsec-remote` 与 `actions-runner` 维持无 Monitor 状态。
2. **必需基础设施与低频关键运维组件保留抓取但按需降频**：
   - `node-exporter`（支撑 `NodeMemoryPressure`、`NodeImageFilesystemOverKubeletThreshold` 告警）、`fluent-bit` 与 `ScrapeConfig/vps-cc` 统一由默认 `30s` 调整为 `60s`，告警规则 `for: 5m/15m` 判定语义不受影响；
   - `cilium-agent`、`kubelet` 与 `caddy-vps-cc` 已为 `60s`，均保持不变；
   - 同步将 Grafana `prometheus` 数据源的 `jsonData.timeInterval` 设为 `60s`，确保短时间范围内的 `$__rate_interval` 不会小于实际抓取周期而产生空图；
   - 低频状态变化的关键运维组件（如 `comin`）按 `300s` 抓取。

## Considered Options

- **仅在业务侧关闭，基础设施维持 `30s`**：不触碰 `node-exporter`、`fluent-bit` 与 `vps-cc`，但这些基础组件仍维持双倍抓取频次，错失低成本的跨站流量降幅
- **为远程节点单独拆分一套低频 `ServiceMonitor`**：家庭节点维持 `30s`、仅跨站节点降为 `60s/120s`，需长期维护两套并行的 Monitor 与 relabel 规则，复杂度高于收益
- **保留 `envoy-remote` 指标并全量将 `PodMonitor/envoy-proxy` 调至 `60s`**：家庭主入口观测粒度变粗，同时仍持续抓取 `envoy-remote` 的跨站指标

## Consequences

- **收益**：彻底停止 `echo` 与 `envoy-remote` 的跨站指标抓取；`node-exporter`、`fluent-bit` 与 `ScrapeConfig/vps-cc` 的抓取频次减半（`30s` → `60s`）；后续新增远程节点服务有了明确统一的默认规则
- **观测范围收窄**：不再在 Grafana `envoy-proxy` 仪表盘与 Prometheus 中看到 `envoy-remote` 的 Envoy 指标，也不再采集 `echo` 的指标；若日后确需针对 `envoy-remote` 排查延迟或 5xx，可临时移除 `PodMonitor/envoy-proxy` 的 `matchExpressions` 或单独建立低频 `PodMonitor`
- **家庭节点同步降频**：`node-exporter` 与 `fluent-bit` 的 `60s` 抓取间隔同时作用于家庭节点，30s 级尖峰采样粒度收窄至 `60s`（现有告警 `for: 5m/15m` 不受影响）
