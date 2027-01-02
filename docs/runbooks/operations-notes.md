# 运维笔记与排障速查

本文件是 home-ops 的统一排障入口与运维速查。遵循 GitOps：常规变更走 Git + Flux，集群命令一律通过 `mise exec -- kubectl --context home` / `flux --context home` 执行，只读排查优先走持久数据源，不写长篇流程

## 数据去哪找（总览）

| 想查什么 | 最佳入口 | 留存与边界 |
| --- | --- | --- |
| 历史日志（K8s / 路由器 syslog / 外部采集 / CrowdSec） | VictoriaLogs 直连 `192.168.69.66:9428` | 14 天，控制面不通也可查；不含 Fluent Bit 自身日志 |
| 当前容器日志与退出前日志 | `kubectl --context home logs`（含 `--previous`） | 仅当前与上一个容器实例，补 Fluent Bit 自身日志 |
| 时序指标（含 Flux、etcd、宿主机、comin） | VMSingle proxy（`vmsingle-victoria-metrics:8428`） | 30 天，不评估告警规则 |
| 指标抓取目标状态与报错 | VMAgent proxy（`vmagent-victoria-metrics:8429`） | 实时 `/api/v1/targets` |
| 告警规则健康、报错与 firing 状态 | VMAlert proxy（`vmalert-victoria-metrics:8080`） | 端口为 `8080`（非 8880） |
| 告警路由、静默与发件记录 | VMAlertmanager proxy（`vmalertmanager-victoria-metrics:9093`） | 同 Pod 含 `wechatrobot` sidecar；静默声明见 `Silence` CR |
| 端点探测现状与内存窗口 | `gatus-runtime-snapshot.py` / Blackbox proxy `:9115` | Gatus 为内存存储，随重启清空；Blackbox 支持 `&debug=true` |
| 网关路由、403、CrowdSec、DNS | `task show-route`、VictoriaLogs、[CrowdSec](./crowdsec.md)、[DNS](../network/dns.md) | 401/403 先拆 Caddy/AppSec 与 Envoy GeoIP |
| PVC 备份、数据库与对象存储 | `task kopiur:status APP=<app> NAMESPACE=<ns>`、[Kopiur](./kopiur.md)、[CNPG](../../k8s/apps/database/cloudnative-pg/README.md)、`.agents/skills/rustfs-cli/` | 区分本地 RustFS 与云端 `yun139`（`NAMESPACE` 默认 `default`） |
| 路由器、旁路由与 F50 出口 | VictoriaLogs `hostname="router-mine"`、`router-network-snapshot.sh`、`f50 status` | 历史看 VictoriaLogs，实时链路测快照 |
| 历史根因与非显然坑 | [尸检报告症状表](../../postmortems/README.md) | 先按症状关键词排查，避免重踩 |

## 可观测（`observability`）

### VictoriaLogs（首选日志入口）

LoadBalancer 固定地址 `192.168.69.66:9428`（内网与 Tailscale 直连，不依赖控制面 VIP），Web UI 在 `/select/vmui/`，返回格式为每行一条 JSON

常见日志流：

- K8s 容器：`_stream:{k_namespace_name="<NS>",k_pod_name=~"<POD>.*",app="<APP>"}`
- 主路由 OpenWrt syslog（TCP `:1514`）：`_stream:{hostname="router-mine"}`（按 `app_name` 区分 `bird`、`netifd`、`watchcat`、`kernel` 等）
- CrowdSec 封禁决策：`_stream:{instance="k8s",scenario=~".+"}`（含 `ip`、`country`、`asname`、`entry`、`duration` 字段）
- 其他外部采集源（如 VPS Fluent Bit）：不硬记外部标签，先用 `/select/logsql/stream_field_names` 与 `/select/logsql/field_values` 动态查看当前流字段

关键 Tips：

- Fluent Bit 的 `_stream_fields` 仅为 `stream,k_namespace_name,k_pod_name,app`；`k_container_name` 是普通字段，必须写在 `_stream:{...}` 之外（`k_container_name:="..."`）
- 统计聚合直接在服务端用 `| stats by (...) count()` 完成，无需拉全量到本地再用脚本处理；写事故结论时用固定窗口 `_time:[<START_UTC>,<END_UTC>]` 防滑动漂移，且 `count()` 返回字符串，喂给 `jq` 运算时须 `tonumber`
- 跨源合并查询切勿直接共用全局 `limit=200`（高频源如 Gatus 会吞掉低频告警与接收端日志），须用 `| last N by (_time) partition by (k_pod_name, k_container_name)` 分组截取后再按时间排序
- 含特殊字符的 JSON 字段（如 `:authority`）优先换无特殊字符同义字段（如 `requested_server_name`）；Grafana 变量用 `field:$var` 展开，仅正则输入放进 regexp filter
- [Fluent Bit](../../k8s/apps/observability/fluent-bit/app/helmrelease.yaml) 显式排除了自身日志，排查日志断采须覆盖全部节点或先按 `fluentbit_output_*` 指标的 `node` 标签定位故障节点，不能只跑不带参数、默认仅选单 Pod 的 `kubectl logs ds/fluent-bit`

```bash
VL_ENDPOINT=192.168.69.66:9428

# 按窗口查指定容器（支持 _time:6h 或 _time:[<START_UTC>,<END_UTC>]）
curl -sS -G "http://${VL_ENDPOINT}/select/logsql/query" \
  --data-urlencode 'query=_stream:{k_namespace_name="observability",k_pod_name=~"gatus.*"} k_container_name:="app" "success=false" _time:6h | fields _time,_msg' \
  --data-urlencode 'limit=200'

# 跨源合并时间线（按 Pod/容器各自保留最近 N 条，避免高频源覆盖低频源）
curl -sS -G "http://${VL_ENDPOINT}/select/logsql/query" \
  --data-urlencode 'query=_stream:{k_pod_name=~"gatus.*|vmalertmanager.*|zte-mifi-healer.*"} _time:6h | last 50 by (_time) partition by (k_pod_name, k_container_name) | sort by (_time) | fields _time,k_pod_name,k_container_name,_msg'

# 主路由历史 syslog：先按模块聚合看分布，再按 app_name 下钻（避免被高频重复日志截断）
curl -sS -G "http://${VL_ENDPOINT}/select/logsql/query" \
  --data-urlencode 'query=_stream:{hostname="router-mine"} _time:24h | stats by (app_name) count() as n | sort by (n) desc'
curl -sS -G "http://${VL_ENDPOINT}/select/logsql/query" \
  --data-urlencode 'query=_stream:{hostname="router-mine"} _time:24h app_name:in("bird","netifd","kernel") | sort by (_time) | fields _time,app_name,_msg' \
  --data-urlencode 'limit=200'

# 动态探索未知日志源的流字段与取值
curl -sS -G "http://${VL_ENDPOINT}/select/logsql/stream_field_names" --data-urlencode 'query=_time:24h'
curl -sS -G "http://${VL_ENDPOINT}/select/logsql/field_values" \
  --data-urlencode 'query=_stream:{hostname="router-mine"} _time:24h' \
  --data-urlencode 'field=app_name' --data-urlencode 'limit=30'

# 补查未采集日志（Fluent Bit 自身全节点，或实时容器按 UTC 窗口补查）
mise exec -- kubectl --context home -n observability logs ds/fluent-bit --all-pods=true --prefix --since=30m
mise exec -- kubectl --context home -n <NS> logs <POD> -c <CONTAINER> --timestamps=true --since-time=<START_UTC>
```

### VictoriaMetrics 栈（免 `port-forward` 直查 API）

`prometheus.*` 与 `alertmanager.*` 内部域名挂有 Authelia 鉴权，命令行最优方式是经 apiserver proxy 直查，免端口转发也绕开鉴权：

```bash
# 1. VMSingle (:8428)：查即时与区间指标（query 需 URL 编码）
mise exec -- kubectl --context home -n observability get --raw \
  '/api/v1/namespaces/observability/services/http:vmsingle-victoria-metrics:8428/proxy/api/v1/query?query=up'
mise exec -- kubectl --context home -n observability get --raw \
  '/api/v1/namespaces/observability/services/http:vmsingle-victoria-metrics:8428/proxy/api/v1/query_range?query=up&start=<START_TS>&end=<END_TS>&step=60s'

# 2. VMAgent (:8429)：查抓取目标健康与最后一次抓取错误
mise exec -- kubectl --context home -n observability get --raw \
  '/api/v1/namespaces/observability/services/http:vmagent-victoria-metrics:8429/proxy/api/v1/targets' \
  | jq '.data.activeTargets[] | select(.health!="up") | {job:.labels.job,url:.scrapeUrl,err:.lastError}'

# 3. VMAlert (:8080)：查规则 health / lastError 与当前触发告警（端口为 8080）
mise exec -- kubectl --context home -n observability get --raw \
  '/api/v1/namespaces/observability/services/http:vmalert-victoria-metrics:8080/proxy/api/v1/rules' \
  | jq '.data.groups[].rules[] | select(.health!="ok" or .state=="firing" or .state=="pending") | {name,state,health,lastError}'
mise exec -- kubectl --context home -n observability get --raw \
  '/api/v1/namespaces/observability/services/http:vmalert-victoria-metrics:8080/proxy/api/v1/alerts' \
  | jq '.data.alerts[] | select(.labels.alertname!="Watchdog")'

# 4. VMAlertmanager (:9093)：查当前活动告警与活跃静默（顶层为数组）
mise exec -- kubectl --context home -n observability get --raw \
  '/api/v1/namespaces/observability/services/http:vmalertmanager-victoria-metrics:9093/proxy/api/v2/alerts' \
  | jq '.[] | select(.labels.alertname!="Watchdog")'
mise exec -- kubectl --context home -n observability get --raw \
  '/api/v1/namespaces/observability/services/http:vmalertmanager-victoria-metrics:9093/proxy/api/v2/silences' \
  | jq '.[] | select(.status.state=="active")'
```

关键 Tips：

- **查告警断链必须成对核对**：VMAgent 是否有样本 → VMAlert 规则 `health`/`for` 是否满足（`activeAt` 为条件起算点） → Alertmanager 路由树是否命中非 `"null"` receiver（[helmrelease.yaml](../../k8s/apps/observability/victoria-metrics/app/helmrelease.yaml) 默认 receiver 为 `"null"`，仅 `severity=~"critical|error"` 进企微，`warning` 默认不发且各 webhook 均设 `send_resolved: false`） → 是否被 `Silence` CR（[silences.yaml](../../k8s/apps/observability/silence-operator/silences/silences.yaml)，长期静默 `endsAt` 在百年后属正常）或 `inhibit_rules`（如 `f50-disconnect-cellular` 抑制 `f50-network`）压制 → `vmalertmanager-victoria-metrics-0` 的 `alertmanager`（`startsAt` 为过 `for` 后的通知起点）与 `wechatrobot` 容器日志 → 下游动作接收端（如 `network/zte-mifi-healer`）
- **查 Flux 历史状态**：`kube-state-metrics` 扩展了 `gotk_resource_info`（带 `ready`、`suspended`、`stalled` 标签），可在 VMSingle 回溯 Kustomization 与 HelmRelease 状态变化；Flux 报错事件也经 [components/alerts/alertmanager](../../k8s/components/alerts/alertmanager/alert.yaml) 直推 VMAlertmanager
- **外部与特殊抓取目标**：宿主机、VPS、主路由、k3s 内嵌 etcd（`:2381`）与 6 台主机 `comin`（`:4243`，300s 间隔）清单见 [victoria-metrics README](../../k8s/apps/observability/victoria-metrics/README.md)；无样本先对照目标重启时间与 `up{job="..."}` 排除抓取断档

### Gatus / Blackbox / KEDA / Grafana

- **Gatus**：使用 `emptyDir` 无持久化，先用脚本锁定当前进程内存窗口；查漏告警前先确认对应端点实际启用的通知链，[config.yaml](../../k8s/apps/observability/gatus/app/resources/config.yaml) 虽声明了多个提供方，但发送取决于端点自身的 `alerts[].type`（当前均为 `type: custom` 企微），且 [gatus-rules](../../k8s/apps/observability/gatus/app/prometheusrule.yaml) 不覆盖 `router`/`vps` 分组（如 `router-generate-204` 自愈规则位于 [zte-mifi-healer prometheusrule](../../k8s/apps/network/internal/zte-mifi-healer/app/prometheusrule.yaml)）。Pod 内含 `app`、`gatus-sidecar`（native sidecar，多 `matches` 的 `HTTPRoute` 需显式标注 `gatus.home-operations.com/endpoint`）与 `anubis`（公网状态页 PoW 保护）。DNS 探测失败须拆开 `[CONNECTED]`、`[DNS_RCODE]` 与 `[RESPONSE_TIME]`
  ```bash
  # 纯只读；默认 --context home 且统一以 UTC 输出
  .agents/skills/k8s-incident-analysis/scripts/gatus-runtime-snapshot.py
  .agents/skills/k8s-incident-analysis/scripts/gatus-runtime-snapshot.py --key <GATUS_KEY>
  # --json 顶层字段为 summary / current_failed / top_failures / timeline
  .agents/skills/k8s-incident-analysis/scripts/gatus-runtime-snapshot.py --group <GROUP> --json | jq '.current_failed, .top_failures'
  ```
- **Blackbox Exporter**：负责 ICMP 与 SMB 端口等底层探测（声明见 [probes.yaml](../../k8s/apps/observability/blackbox-exporter/app/probes.yaml)），在 VMSingle 查 `probe_success`，需要实时排障细节时直接经 proxy 传 `debug=true`
  ```bash
  mise exec -- kubectl --context home -n observability get --raw \
    '/api/v1/namespaces/observability/services/http:blackbox-exporter:9115/proxy/probe?target=sakamoto.lan:445&module=tcp_connect&debug=true'
  ```
- **KEDA**：查自动伸缩异常按「`ScaledObject` 状态 → `keda-operator` 日志 → 背后 VMSingle 指标（如 `probe_success`）」逐层排查
  ```bash
  mise exec -- kubectl --context home get scaledobject -A
  ```
- **Grafana**：虽接入 Authelia OIDC，但刻意保留本地管理员密码登录（`disable_login_form: "false"`）作 Authelia 故障兜底；状态存于 CNPG，PVC 仅放插件与索引缓存，可随时删除重建

## Flux 与变更核对

### 变更对齐（本地 / Git / 集群三方比对）

怀疑升级回归时，先核对 GitOps 声明、集群实时镜像/重启状态与近期 PR，再决定修复或回退：

```bash
# 集群实际镜像摘要（含 native sidecar 的 initContainerStatuses）、启动时间与重启原因
mise exec -- kubectl --context home -n <NS> get pod -l app.kubernetes.io/name=<APP> -o json \
  | jq '.items[] | {name:.metadata.name,node:.spec.nodeName,startTime:.status.startTime,containers:[((.status.initContainerStatuses // []) + (.status.containerStatuses // []))[] | {name,image,imageID,restartCount,state,lastState}]}'

# 本仓库近期提交与 Renovate PR
git log --oneline -n 10 -- k8s/apps/<NS>/<APP>
gh pr list --state all --search 'renovate <APP>' --limit 10 --json number,title,state,mergedAt,url
```

### HelmRelease / Kustomization 卡住

优先排查近期提交是否引入不一致，不将反复 suspend / resume 作为常规同步手段。长期 `Ready: False` 先查是否进入 `Stalled: True`：

```bash
flux --context home get ks -A
flux --context home get hr -A
# 显式筛选进入 Stalled 终态的 HelmRelease（默认列表仅显示 Ready 与 Message）
flux --context home get hr -A --status-selector stalled=true
```

`Stalled` 是终态（`Reason: RetriesExceeded`，默认 `install.remediation.retries: 0`），控制器不再自动重试，`kustomize-controller` 的 healthCheck 会直接短路并拖死下游依赖链，底层 Pod 往往本身健康。按规范处理方式是确认目标后删除该 HelmRelease 再触发对应命名空间的 Kustomization reconcile（属删除操作，执行前确认目标）：

```bash
mise exec -- kubectl --context home delete hr <NAME> -n <NS>
flux --context home reconcile ks <KS_NAME> -n <KS_NAMESPACE>
```

### 子级停滞、OCIRepository 与 postBuild 盲区

- **子级停滞**：按父级到子级看 `flux --context home get ks -A`、`kustomize-controller` 日志与失败子级的 `next try in`；未声明 `retryInterval` 的子级按 `interval` 重试，瞬时竞态会被放大成小时级等待
- **OCIRepository API 版本不匹配**：报 `no matches for kind "OCIRepository" in version "source.toolkit.fluxcd.io/v1"` 时，检查本地 Flux CLI 版本（Flux 2.6 起升级为 `v1`，2.5 为 `v1beta2`）
- **新增 postBuild 变量**：strict 模式下须核对三处替换机制，漏一处即失败：Flux `substituteFrom`（子 Kustomization 标注 `substitution.flux/disabled: "true"` 会跳过统一注入）、资源注解 `kustomize.toolkit.fluxcd.io/substitute: disabled` 时的进程内展开（如 Gatus ConfigMap，需补容器 `env`）、kustomize 层替换

## 入口与网络

### 路由总览与 401 / 403 / 超时分层

- 查看全集群 Gateway、HTTPRoute 与路径映射：`task show-route`
- 先按状态码与路径拆清拦截层：
  - 401（AppSec 鉴权失败）或 Caddy 返回 403 → 按 [CrowdSec 运维](./crowdsec.md) 查 LAPI 与三处 AppSec（VPS 已停用 `crowdsec-firewall-bouncer`）
  - Envoy 返回 `rbac_access_denied_matched_policy[DENY]` → 先用 VictoriaLogs 服务端聚合定位受影响 Pod 与起点，核对 `ClientTrafficPolicy.clientIPDetection` 与 `geoip-updater` DaemonSet 分布，重启 Envoy 前先锁 `/config_dump` 与 `/stats/prometheus`

```bash
VL_ENDPOINT=192.168.69.66:9428

# VictoriaLogs 服务端按 Pod 与拒绝原因聚合 Envoy 403（替代本地拉全量脚本）
curl -sS -G "http://${VL_ENDPOINT}/select/logsql/query" \
  --data-urlencode 'query=_stream:{k_namespace_name="network",k_pod_name=~"envoy-.*"} k_container_name:="envoy" _time:24h | unpack_json | filter response_code:="403" | stats by (k_pod_name, response_code_details) count() as n | sort by (n) desc'

# 重启 Envoy Pod 前锁现场（Envoy Proxy 与 Envoy Gateway 控制面 admin 均为容器内 19000；19001 是 metrics 端口）
mise exec -- kubectl --context home -n network get securitypolicy,clienttrafficpolicy,envoyproxy -o wide
tmp_dir=$(mktemp -d)
mise exec -- kubectl --context home -n network port-forward pod/<ENVOY_POD> 19000:19000
# 另一终端抓快照：
curl -fsS http://127.0.0.1:19000/config_dump > "$tmp_dir/envoy-config-dump.json"
curl -fsS http://127.0.0.1:19000/stats/prometheus > "$tmp_dir/envoy-stats.prom"

# Envoy Gateway 控制面管理控制台（映射到本地 19001 -> 容器 19000）
mise exec -- kubectl --context home -n network port-forward deployment/envoy-gateway 19001:19000
```

### Cilium

重建集群后若 Cilium 未分配 Gateway IP，按序重启 Cilium 与 CoreDNS：

```bash
mise exec -- kubectl --context home rollout restart deployment -n kube-system cilium-operator
mise exec -- kubectl --context home rollout restart daemonset -n kube-system cilium
mise exec -- kubectl --context home rollout restart deployment -n kube-system coredns
```

### 外部网络、路由器、旁路由与 F50

当前出网链：`K8s 节点 → 旁路由 hk1box (sing-box) → 主路由 router-mine (OpenWrt) → F50 WAN`；内网域由旁路由回转主路由 dnsmasq → `k8s-gateway`。排查外部超时或 DNS 抖动时逐层拆测，不混为一谈（节点侧 DNS 与 `containerd.log` 见 [DNS 文档](../network/dns.md)，路由器 BGP / VLAN / mDNS 见 [路由器对接](../network/router/README.md)）：

```bash
# 主路由一键实时快照（路由、eBGP、接口、conntrack、53 监听、dnsmasq UCI、WAN 与本地 DNS）
.agents/skills/k8s-incident-analysis/scripts/router-network-snapshot.sh <ROUTER_HOST>
# 附加测试旁路由上游 DNS
UPSTREAM_DNS=192.168.6.3 .agents/skills/k8s-incident-analysis/scripts/router-network-snapshot.sh <ROUTER_HOST>

# 旁路由 sing-box 状态与近期日志
ssh hk1box 'systemctl is-active sing-box; journalctl -u sing-box --since "30 min ago" --no-pager | tail -n 60'
```

- **中兴 F50**：插拔顺序为先接网线再插电源，不要同时插入；常用 CLI 为 `f50 status` 与 `f50 reconnect`（由 nix-config 提供，自动愈合由 `network/zte-mifi-healer` 承担）
- **TCP 连上但 TLS 握手超时（MTU 黑洞）**：先画清下一跳走 `eth0` 还是 Tailscale，再逐口对照 MTU，最后才排 DNS 与服务端；多个不相关外部目标同时超时优先怀疑公共网络层。公网腿用 `interface_mtu` 统一，Docker `homelab` 网络对齐 Tailscale 的 1280 且改 MTU 须重建 network
- **改完配置先确认运行进程已重载**：旁路由 `sing-box` 换订阅后需 `systemctl start sing-box-sub-update`；被进程按路径反复读取的文件（如 Envoy mmdb）须写临时文件后原子 `mv`；Docker Compose 服务 hash 不含 `configs:`，sakamoto 改用 `volumes:` 挂载绕开

### Multus

配置 Multus 或挂载 `ReadWriteOnce` PVC 的单实例应用不适用 `RollingUpdate`（旧 Pod 未释放会卡死新 Pod 取网卡/卷）。上游 chart 默认滚动更新时，用 `postRenderers` 将策略改为 `Recreate` 并移除 `rollingUpdate` 字段（仅删除 `rollingUpdate` 不会改变默认策略）：

```yaml
postRenderers:
  - kustomize:
      patches:
        - target:
            kind: Deployment
            name: xxx
          patch: |-
            - op: replace
              path: /spec/strategy/type
              value: Recreate
            - op: remove
              path: /spec/strategy/rollingUpdate
```

## 存储、备份与数据库

### Kopiur / CNPG / RustFS

- **Kopiur PVC 备份与恢复**：查单应用状态用 `task kopiur:status APP=<app> NAMESPACE=<ns>`（`NAMESPACE` 默认 `default`，查 `security` 等命名空间须显式传入），查全集群仓库与复制状态用 `mise exec -- kubectl --context home get clusterrepository,snapshotreplication,restore -A`；详细恢复与云端切换见 [Kopiur 备份与恢复](./kopiur.md)，WebDAV `BLOB not found` / `Locked` 根因见 [postmortem 029](../../postmortems/029-kopia-webdav-move-silent-rename-failure.md)
- **CloudNativePG**：查集群与备份状态须显式带完整 API 组（短名 `backup` 会被 Longhorn CRD 抢占），命令为 `mise exec -- kubectl --context home -n database get clusters.postgresql.cnpg.io,backups.postgresql.cnpg.io`；手动备份与 `barman-cloud` 恢复见 [CloudNativePG README](../../k8s/apps/database/cloudnative-pg/README.md)
- **RustFS**：命令行建桶、Service Account 与权限验证见 `.agents/skills/rustfs-cli/`

### Longhorn

- **DaemonSet Misscheduled**：宿主机或 k3s 重启后先查节点、taint、调度约束与 Longhorn 状态，确认残留陈旧 Pod 后删除对应 Pod 触发重建
- **卸载 Longhorn 前的确认标记**（危险操作，仅明确彻底销毁时执行）：
  ```bash
  mise exec -- kubectl --context home -n longhorn-system patch -p '{"value": "true"}' --type=merge lhs deleting-confirmation-flag
  ```
- **`DiskFilesystemChanged` 重新纳入磁盘**：该状态下 Node spec/status 仍记录旧 UUID，磁盘停在 `Ready=False` / `Schedulable=False` 不会自动恢复。动 disk entry 前先暂停对应子 Kustomization，确认临时恢复卷无业务 Pod 挂载且源快照可用后，删除应用 Kustomization 随 prune 清理卷与 replica CR（不强删 finalizer），再重建 disk entry：
  ```bash
  # 1. 核对挂载路径与容量，确认非系统盘目录
  mise exec -- kubectl --context home -n longhorn-system get nodes.longhorn.io <NODE> -o jsonpath='{.spec.disks}'
  # 2. 从 spec.disks 删除旧 entry 并等 status.diskStatus 消失后，用同 diskName、同路径和原 storageReserved 重新添加（allowScheduling: true）
  mise exec -- kubectl --context home -n longhorn-system get nodes.longhorn.io <NODE> -o jsonpath='{.status.diskStatus}'
  ```

### SMB

- **中文乱码**：节点可能缺 CIFS 内核模块，用 `lsmod | grep cifs` 确认（由 nix-config 的 `k3s-node` `boot.kernelModules` 声明）
- **SMB 容器规律重启**：排查 `smb-scaler` 链路（KEDA 消费 VMSingle 指标 → Blackbox 探 SMB 端口 → 内网 DNS 解析），按「Blackbox `probe_success` → 内网 DNS → 宿主机 SMB 会话」顺序查
- **`failed to create subPath directory`**：`smb_mount_healthy` 探不到该症状，需从容器事件反查，在 SMB 宿主机重启 `smbd`：
  ```bash
  sudo launchctl stop com.apple.smbd && sudo launchctl start com.apple.smbd
  ```

## 密钥、节点与审计

### External Secrets

查集群密钥同步状态用 `mise exec -- kubectl --context home get clustersecretstore,externalsecret,pushsecret -A`（运维流程见 [密钥管理](./secrets.md)）。External Secrets 会对受管外部密钥打 tag，迁移未保留 tag 会导致 PushSecret 校验失败，确认归属并清理远端错误数据后重试

### Lima 与节点升级

- **磁盘无法挂载**（`failed to run attach disk "longhorn", in use by instance ...`）：确认无活跃实例占用后执行 `limactl disk unlock longhorn`
- **宿主变更注意**：`additionalDisks` 须显式设 `format: false` 防 `mkfs` 覆盖 Longhorn 数据；`limactl list` 显示 Running 不代表 guest 网络就绪，须在 guest 核对 `ip -br a`、`ip route`、`networkctl status`；用 `ip -d link` 区分接口名与 `altname`；离线挂载 guest 磁盘前须先停 VM；未定位根因前不得盲目重启控制面宿主机，多控制面维护须逐台操作保留 etcd quorum
- **控制面启动参数变更**：先建回滚点，有观察窗时段逐台操作，确认 `k3s` 实际重启且 etcd quorum 恢复再动下一台
- **批处理窗口节点/kubelet CPU 异常但业务 Pod CPU 不高**：排查未设 `fsGroupChangePolicy: OnRootMismatch` 引发的递归 chown：
  ```bash
  mise exec -- kubectl --context home get events -A --field-selector reason=VolumePermissionChangeInProgress
  ```
- **重建后节点标签核验**（由 nix-config `shelken.k3s.nodeLabels` 自动写入）：
  ```bash
  mise exec -- kubectl --context home get nodes -L nvidia.com/gpu.present,intel.feature.node.kubernetes.io/gpu,node.longhorn.io/create-default-disk
  ```

### Audit Log（手动操作追溯）

追溯谁执行过 `apply`/`patch`/`delete` 或核查 GitOps 漂移时，须同时扫描当前 `audit.log` 与轮转文件 `audit-<timestamp>.log`，先声明可见时间窗与轮转盲区。`Metadata` 级别无 request body，靠 `verb=patch` + `fieldManager` + `dryRun` 近似判定；对象上的 `last-applied-configuration` 注解只能说明曾被 apply，不限定于最近窗口（对外引用结果时按 `AGENTS.md` 脱敏）：

```bash
# 在控制面节点筛选 kubectl 写操作（可设 START_UTC / END_UTC 过滤窗口，输出完整操作者、API 组、子资源、fieldManager 与 dryRun）
ssh <CONTROL_HOST> 'START_UTC="" END_UTC="" sudo -E python3 - <<"PY"
import json, glob, os, urllib.parse, collections
start_utc, end_utc = os.environ.get("START_UTC", ""), os.environ.get("END_UTC", "")
rows = []
for fn in sorted(glob.glob("<AUDIT_DIR>/audit*.log")):
    first = last = None; n = 0
    for line in open(fn):
        try: e = json.loads(line)
        except Exception: continue
        ts = e.get("requestReceivedTimestamp") or e.get("stageTimestamp")
        if not ts: continue
        first = first or ts; last = ts; n += 1
        if (start_utc and ts < start_utc) or (end_utc and ts > end_utc):
            continue
        verb, ua = e.get("verb", ""), e.get("userAgent", "")
        if verb in {"create","update","patch","delete","deletecollection"} and "kubectl" in ua.lower():
            ri = e.get("objectRef", {})
            uri = e.get("requestURI", "")
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(uri).query)
            fm = (qs.get("fieldManager") or [""])[0]
            dry = (qs.get("dryRun") or [""])[0]
            sub = ri.get("subresource", "")
            cat = (
                "apply-dryRun" if verb == "patch" and not sub and fm in {"kubectl","kubectl-client-side-apply"} and dry == "All"
                else "apply-actual" if verb == "patch" and not sub and fm in {"kubectl","kubectl-client-side-apply"}
                else "rollout" if fm == "kubectl-rollout"
                else "delete" if verb == "delete"
                else "debug/exec" if sub in {"exec","attach","ephemeralcontainers"}
                else "other"
            )
            rows.append((ts, e.get("user",{}).get("username","-"), cat, verb, ri.get("apiGroup","-"), ri.get("resource","-"), ri.get("namespace","-"), ri.get("name","-"), sub or "-", fm or "-", dry or "-", e.get("responseStatus",{}).get("code","-")))
    print(fn, "events:", n, "window:", first, "->", last)
print("\nkubectl writes:", len(rows), "by category:", collections.Counter(r[2] for r in rows))
for r in rows:
    print("|".join(str(x) for x in r))
PY'

# 核对集群全量可 list 资源中带 last-applied-configuration 注解的对象（避免漏掉 HelmRelease / Kustomization / PVC / CR）
resources=$(mise exec -- kubectl --context home api-resources --verbs=list -o name | grep -vE '^(events(\.|$)|leases(\.|$)|tokenreviews|subjectaccessreviews|selfsubject)')
for r in $resources; do
  mise exec -- kubectl --context home get "$r" -A -o jsonpath='{range .items[?(@.metadata.annotations.kubectl\.kubernetes\.io/last-applied-configuration)]}{.apiVersion}{"\t"}{.kind}{"\t"}{.metadata.namespace}{"\t"}{.metadata.name}{"\t"}{.metadata.labels.kustomize\.toolkit\.fluxcd\.io/name}{"\t"}{.metadata.labels.helm\.toolkit\.fluxcd\.io/name}{"\t"}{.metadata.creationTimestamp}{"\n"}{end}' 2>/dev/null || true
done | sort -u
```
