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
   - `fluent-bit` 与 `ScrapeConfig/vps-cc` 由默认 `30s` 调整为 `60s`；
   - `node-exporter` 保持默认 `30s`（`kube-prometheus-stack` 内置规则 `NodeNetworkInterfaceFlapping` 使用 `changes(...[2m]) > 2`，`NodeNetworkReceiveErrs`/`TransmitErrs`/`NodeCPUHighUsage` 使用 `rate(...[2m])`，Node Exporter 面板使用 `[1m]` 窗口，降为 `60s` 会导致告警失效或面板返回空）；
   - `cilium-agent`、`kubelet` 与 `caddy-vps-cc` 已为 `60s`，均保持不变；
   - Grafana `prometheus` 数据源的 `jsonData.timeInterval` 设为 `30s`，与集群主体抓取周期对齐，避免拖粗其他 `30s` 目标的 `$__rate_interval` 面板；
   - 低频状态变化的关键运维组件（如 `comin`）按 `300s` 抓取。

## Considered Options

- **连同 `node-exporter` 与 Grafana 全局 `timeInterval` 一并设为 `60s`**：会导致内置 `NodeNetworkInterfaceFlapping`（`[2m]`）与 Node Exporter `[1m]` 面板失效，并拖粗 `CoreDNS`/`Cloudflared` 等仍为 `30s` 目标的仪表盘 `$__rate_interval` 采样粒度
- **为远程节点单独拆分一套低频 `ServiceMonitor`**：家庭节点维持 `30s`、仅跨站节点降为 `60s/120s`，需长期维护两套并行的 Monitor 与 relabel 规则，且仍需重写内置 `[2m]` 告警窗口，复杂度高于收益
- **保留 `envoy-remote` 指标并全量将 `PodMonitor/envoy-proxy` 调至 `60s`**：家庭主入口观测粒度变粗，同时仍持续抓取 `envoy-remote` 的跨站指标

## Consequences

- **收益**：彻底停止 `echo` 与 `envoy-remote` 的跨站指标抓取；`fluent-bit` 与 `ScrapeConfig/vps-cc` 的抓取频次减半（`30s` → `60s`）；保留 `node-exporter` 内置告警与其余 `30s` 仪表盘精度
- **观测范围收窄**：不再在 Grafana `envoy-proxy` 仪表盘与 Prometheus 中看到 `envoy-remote` 的 Envoy 指标，也不再采集 `echo` 的指标；`vps-cc` 改为 `60s` 后，固定 `[1m]` 窗口面板对其不再返回有效增量（需改看 `5m` 均速）
- **家庭节点 `fluent-bit` 同步降频**：`fluent-bit` 的 `60s` 抓取间隔同时作用于家庭节点（其仪表盘使用 `5m` 窗口，不受影响）
