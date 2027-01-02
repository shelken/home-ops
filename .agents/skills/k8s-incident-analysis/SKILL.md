---
name: k8s-incident-analysis
description: Kubernetes 事故取证与故障断点定位。Use when 服务离线或漏告警、升级后回归、应用/入口/备份链路故障、Envoy 403/GeoIP 或 CrowdSec 拦截、audit log 追溯手动操作，或旁路由/路由器/外部访问抖动。
---

# K8s Incident Analysis

用统一 UTC 时间线把故障断点收敛到唯一环节（应用、入口、探测、采集、规则、路由、通知、外部网络、备份存储或人工变更）。不靠猜、不跑冗长套话，直接拿最高效的持久证据。

## 排障铁律

- **先锁现场再动恢复**：重启/删除 Pod、rollout、reconcile 之前，先抓日志、容器 `lastState` 与必要的 Envoy `config_dump`
- **历史先查持久源，再补实时命令**：14 天全链路日志优先直连 VictoriaLogs（`192.168.69.66:9428`，控制面失联也能查），30 天指标优先走 VMSingle proxy；`kubectl logs` 只补当前容器、`--previous` 与被排除采集的 Fluent Bit 自身
- **所有集群 CLI 显式带 `--context home`**：kubeconfig 无默认 `current-context`；只做只读诊断，修复一律给 GitOps 声明式方案，禁止 `kubectl apply`
- **先查已知坑再深挖**：先看 [postmortems/README.md](../../../postmortems/README.md) 症状表与 [docs/runbooks/operations-notes.md](../../../docs/runbooks/operations-notes.md)

## 去哪找什么（启发式导航）

具体命令、端口与避坑 Tips 统一维护在 **[docs/runbooks/operations-notes.md](../../../docs/runbooks/operations-notes.md)**，按命中的信号直接跳转：

- **查历史日志（K8s / 主路由 syslog / 外部采集 / CrowdSec）** → `operations-notes.md`「VictoriaLogs」
  - Tip：先用 LogSQL `| stats by (...) count()` 服务端聚合，跨源合并用 `partition by` 分组截取防高频源覆盖；`k_container_name` 放 `_stream:{...}` 之外；路由器 14 天日志直接在 `_stream:{hostname="router-mine"}` 查
- **查指标、抓取失败、告警规则、静默与通知断链** → `operations-notes.md`「VictoriaMetrics 栈」
  - Tip：4 个独立 proxy 角色：`vmsingle:8428`（时序，含 Flux `gotk_resource_info`）、`vmagent:8429`（`/api/v1/targets`）、`vmalert:8080`（规则与告警，端口 `8080`）、`vmalertmanager:9093`（告警/静默）；注意默认 receiver 为 `"null"`、`warning` 默认不发且 `send_resolved: false`，再成对核对 `Silence` CR、`wechatrobot` 容器与下游接收端
- **查探测异常（Gatus / Blackbox / KEDA）** → `operations-notes.md`「Gatus / Blackbox / KEDA / Grafana」
  - Tip：Gatus 为内存窗口，先跑 `scripts/gatus-runtime-snapshot.py`，并核对端点实际 `alerts[].type` 与规则覆盖范围；Blackbox 可经 proxy 传 `&debug=true` 看实时诊断
- **查升级回归 / Flux 卡死** → `operations-notes.md`「Flux 与变更核对」
  - Tip：对齐 Git 声明、集群实时镜像摘要（含 `initContainerStatuses`）、`flux --context home get ks -A` / `get hr -A --status-selector stalled=true` 与近期 Renovate PR
- **查入口 401 / 403 / 超时 / GeoIP / CrowdSec** → `operations-notes.md`「入口与网络」+ [docs/runbooks/crowdsec.md](../../../docs/runbooks/crowdsec.md)
  - Tip：`task show-route` 看路由映射；先区分 Caddy/AppSec 与 Envoy GeoIP `rbac_access_denied_matched_policy[DENY]`（VPS 已停用 `crowdsec-firewall-bouncer`）
- **查外网抖动 / 路由器 / 旁路由 / DNS / F50** → `operations-notes.md`「外部网络、路由器、旁路由与 F50」+ [docs/network/dns.md](../../../docs/network/dns.md) + [docs/network/router/README.md](../../../docs/network/router/README.md)
  - Tip：实时路由与 DNS 快照跑 `scripts/router-network-snapshot.sh <ROUTER_HOST>`；公网出口、旁路由 `hk1box`（sing-box）、主路由 dnsmasq、集群 `k8s-gateway` 逐层拆测
- **查备份、恢复、存储与数据库** → [docs/runbooks/kopiur.md](../../../docs/runbooks/kopiur.md) + [CloudNativePG README](../../../k8s/apps/database/cloudnative-pg/README.md) + `operations-notes.md`「存储、备份与数据库」
  - Tip：单应用备份状态先跑 `task kopiur:status APP=<app> NAMESPACE=<ns>`（默认 `default`）；CNPG 备份须用完整资源名 `backups.postgresql.cnpg.io`；区分本地 RustFS 与云端 `yun139`
- **追溯手动写操作 / GitOps 漂移** → `operations-notes.md`「Audit Log」
  - Tip：同时扫 `audit.log` 与轮转文件并声明可见窗口；`Metadata` 级别靠 `verb=patch` + `fieldManager` + `dryRun` 近似判定

## 交付结论要求

1. **UTC 时间线**：3~8 个关键时间点（故障起点、变更、自动/人工动作、恢复）
2. **唯一断点**：明确落在哪一环，并附排除其他相邻环节的依据
3. **变更关联与修复**：判断是否与近期提交/升级相关，给出 GitOps 声明式修复或回退建议
4. **证据摘要**：保留关键命令与脱敏输出（遵守 `AGENTS.md` 半公开运维版）；若仓库根存在 `DISCOVERY.md` 则追加新事实，满足根因不显然且护栏落不进代码时建议补 postmortem
