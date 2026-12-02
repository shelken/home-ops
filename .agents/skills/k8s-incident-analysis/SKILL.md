---
name: k8s-incident-analysis
description: Kubernetes 事故取证与故障断点定位流程。Use when 服务离线或漏告警、升级后回归、应用/入口/备份链路故障、Envoy 403/GeoIP 或 CrowdSec 拦截、audit log 追溯手动操作，或旁路由/路由器/外部访问抖动。
---

# K8s Incident Analysis

目标：用统一 UTC 时间线把故障断点精准定位到**应用、入口、探测、采集、规则、路由、通知、外部网络**或**人工变更**之一。

先查已知坑，避免重踩：
- 常见排障入口：`docs/runbooks/operations-notes.md`
- 历史根因症状表：`postmortems/README.md`

## 1. 主取证流程（全事故通用）

1. **定窗**：划定故障窗口并统一到 UTC，记录现象、自动恢复与人工干预时间。完成标准：每条关键证据带 UTC 时间戳。
2. **锁现场**：执行删除/重启 Pod、rollout、reconcile、patch 前，先落盘聚合日志、Pod 状态与必要的 `config_dump`/stats。完成标准：恢复动作不破坏唯一现场。
3. **查变更**：对齐 GitOps 期望、集群实时镜像/配置、近期提交/Renovate PR/上游 Release（命令见 [REFERENCE.md §1](REFERENCE.md#1-最近升级--renovate-pr-排查)）。回退前先以日志与版本差异证明回归相关。完成标准：明确本地、Git、集群三者是否一致。
4. **建历史时间线**：历史跨 Pod 统计优先查 Victoria Logs（`REFERENCE.md §3`）；`mise exec -- kubectl logs` 仅补当前容器与 `--previous`。完成标准：跨窗口结论来自持久日志。
5. **定位六段断点**：按需查对应段直到锁定唯一断点：
   - **探测段**：Gatus / blackbox 是否持续失败（[REFERENCE.md §4](REFERENCE.md#4-探测段gatus--blackbox)）
   - **采集段**：Prometheus 是否有时序、是否因重启/抓取盲区断档（[REFERENCE.md §5](REFERENCE.md#5-prometheus-api)）
   - **规则段**：规则 `health`/`lastError`/`for` 是否满足（[REFERENCE.md §5](REFERENCE.md#5-prometheus-api)）
   - **路由段**：Alertmanager 路由树是否命中预期 receiver（[REFERENCE.md §6](REFERENCE.md#6-alertmanager发件与收件成对查)）
   - **通知段**：接收端（如 `zte-mifi-healer`、通知机器人）是否真正收到并执行成功（[REFERENCE.md §6](REFERENCE.md#6-alertmanager发件与收件成对查)）
   - **外部网络旁路**：旁路由 `hk1box`（sing-box）、主路由 `router-mine`（dnsmasq/BIRD）、F50 WAN 与节点 DNS（[REFERENCE.md §7](REFERENCE.md#7-外部网络与路由器旁路)）
6. **交付结论**：按下方输出结构给结论；需要改集群时只提供 GitOps 声明式方案，不执行 `kubectl apply`；若仓库根存在 `DISCOVERY.md`，追加未记录的新事实。

## 2. 专项分支（命中时再读对应参考，不预读无关章节）

### A. 403 / 超时 / GeoIP / CrowdSec 拦截
- 触发：Gatus external 403、公网访问超时但内网/Tailscale 正常、Envoy access log 出现 `rbac_access_denied_matched_policy[DENY]`、XFF/GeoIP 异常。
- 先按状态码与路径拆清拦截面：
  - 公网超时且无 Caddy access log / AppSec 401 / Caddy 403 → 按 `docs/runbooks/crowdsec.md` 排查 VPS firewall bouncer（`DOCKER-USER` `DROP`）与 CrowdSec LAPI。
  - Envoy 返回 `rbac_access_denied_matched_policy[DENY]` → 按 [REFERENCE.md §3.1](REFERENCE.md#31-envoy-gateway-403--geoip--rbac) 先拉 Victoria Logs 全窗口聚合，再按需在重启 Envoy 前抓 `config_dump` 与 `/stats/prometheus`。
- 核对点：`ClientTrafficPolicy.clientIPDetection` 与 trusted hops、GeoIP mmdb `DaemonSet` 是否每节点原子替换、区分 DB 文件错 / 更新模型错 / Envoy 运行时状态错；原生 `SecurityPolicy` 无法表达 header absent。
- 完成标准：明确哪层策略/过滤器拦截、受影响 Pod、起点是否对齐配置/DB 更新/Pod 重建。

### B. Gatus / Prometheus / Alertmanager 监控异常
- 触发：服务离线未告警、指标断档、DNS 探测误报。
- 关键判据：
  - Gatus 无持久化存储，先用 `scripts/gatus-runtime-snapshot.py` 锁定内存可见窗口（`window_start/window_end`）。
  - Prometheus 无样本不等于未故障：先对照目标 Pod `startTime`、探测器日志与 `up{job="..."}` 排除抓取缺口。
  - Alertmanager `Notify success` 只证明发出，必须核对接收端日志确认动作生效。
  - DNS 探测须拆开 `[CONNECTED]`、`[DNS_RCODE]` 与 `[RESPONSE_TIME]` 阈值三类信号。
- 跨源同一时间窗拉日志：`scripts/monitoring-log-report.py`（用法见 [REFERENCE.md §3.2](REFERENCE.md#32-多源同一时间窗日志汇总)）。

### C. Audit log / 手动操作追溯
- 触发：追溯谁执行过 `apply`/`patch`/`delete`、核查 GitOps 漂移与手动残留。
- 命令见 [REFERENCE.md §8](REFERENCE.md#8-audit-log--手动操作追溯)。同时读取 `audit.log` 与轮转文件 `audit-<timestamp>.log`；先声明可见时间窗；`Metadata` 级别无 request body，靠 `verb=patch` + `fieldManager` + `dryRun` 近似判定；`last-applied-configuration` 只说明曾被 apply，不限定于最近窗口。
- 完成标准：给出 audit 可见窗口、人工 `kubectl` 写操作数、疑似 apply 与当前残留对象、轮转盲区。

### D. 外部网络 / 旁路由 / 路由器 / F50 旁路
- 触发：外部 API 超时、`router-dns-proxy` 延迟/失败、镜像拉取超时、家宽出口抖动。
- 当前架构：k3s 节点默认网关与 DNS 直指**旁路由 `hk1box`（sing-box）**，内网域由旁路由回转主路由 `router-mine`（dnsmasq）→ `k8s-gateway`，公网经主路由有线接 F50 出网。
- 排查入口：
  - 节点侧 DNS、IPv6 RA 与 `containerd.log`：`docs/network/dns.md`
  - 路由器快照：`scripts/router-network-snapshot.sh <ROUTER_HOST>`（见 [REFERENCE.md §7](REFERENCE.md#7-外部网络与路由器旁路)）
  - 内网 DNS 规则归属：`docs/ARCHITECTURE.md#内网记录归属`
  - 路由器 BGP / VLAN / mDNS：`docs/network/router/README.md`
- 关键判据：公网 RTT、代理 DNS（旁路由 sing-box）、主路由 dnsmasq 53、集群 k8s-gateway 与基础 WAN 出口必须逐层拆测，不混为一谈。

### E. 备份与恢复链路故障（Kopiur / CNPG）
- 触发：Kopiur 备份/复制失败、`ClusterRepository` 处于 `Locked` / `Ready=False`、`Restore` 卡住、CloudNativePG WAL 归档或 `Backup` CR 失败。
- 排查入口：
  - Kopiur 本地/云端仓库、SnapshotReplication 与切换恢复：`docs/runbooks/kopiur.md`
  - OpenList WebDAV `BLOB not found` / `Locked` 历史根因：`postmortems/029-kopia-webdav-move-silent-rename-failure.md`
  - CloudNativePG `barman-cloud` 备份与恢复：`k8s/infra/common/database/cloudnative-pg/README.md`
- 核对点：先区分本地仓库（宿主机 RustFS `sakamoto.lan:9000` / HTTPS）与云端仓库（`yun139` rclone → OpenList WebDAV），再查对应 `ClusterRepository`、`SnapshotReplication`、`Restore` 与 `Backup` 状态及对象存储连通性。
- 完成标准：明确故障落在源卷快照、本地 RustFS、OpenList WebDAV/云盘还是恢复声明，并给出无损修复路径。

## 3. 输出要求

结论必须包含：
1. **UTC 时间线**：3~8 个关键时间点（覆盖故障、变更、自动/人工动作、恢复）
2. **断点位置**：落到唯一明确段落，并给出「为什么不是其它段」的排除依据
3. **变更关联**：与近期升级/配置变更是否相关，给出声明式修复或 GitOps 回退建议
4. **证据摘要**：关键命令与输出摘录（脱敏遵循 `AGENTS.md` 半公开运维版）
5. **后续沉淀**：仅当仓库根存在 `DISCOVERY.md` 时同步记录；满足根因不显然、会复发且护栏落不进代码时建议补 postmortem
