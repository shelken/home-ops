# K8s 事故分析命令参考

> 按命中的分支跳读对应章节。所有 `kubectl` 命令遵循 `AGENTS.md` 使用 `mise exec -- kubectl`。占位符：`<NS>` `<PROM_SVC>` `<ALERT_POD>` `<VL_ENDPOINT>` `<START_UTC>` `<END_UTC>` `<ALERTNAME>` `<ROUTER_HOST>`。

## 1) 最近升级 / Renovate PR 排查

```bash
# GitOps 期望版本与配置（infra 下按分类目录存放，如 observability/gatus）
rg -n '<APP>|repository:|tag:|image:' k8s/apps/common/<APP> k8s/infra/common/<CATEGORY>/<APP> 2>/dev/null

# 集群当前实际镜像、启动时间、重启次数
mise exec -- kubectl -n <NS> get deploy,sts -l app.kubernetes.io/name=<APP> -o json \
  | jq '.items[] | {kind:.kind,name:.metadata.name,containers:[.spec.template.spec.containers[] | {name,image}],status:[.status.conditions[]? | {type,status,reason}],updatedReplicas:.status.updatedReplicas,readyReplicas:.status.readyReplicas}'
mise exec -- kubectl -n <NS> get pod -l app.kubernetes.io/name=<APP> -o json \
  | jq '.items[] | {name:.metadata.name,startTime:.status.startTime,containers:[.status.containerStatuses[] | {name,image,imageID,restartCount,state,lastState}]}'

# 本仓库近期提交与 Renovate PR
git log --oneline --decorate -- k8s/apps/common/<APP> k8s/infra/common/<CATEGORY>/<APP>
gh pr list --state all --search 'renovate <APP>' --limit 20 --json number,title,state,updatedAt,mergedAt,url

# 上游 release 与同类报错 PR
gh release list --repo <UPSTREAM_ORG>/<UPSTREAM_REPO> --limit 10
gh search prs --repo <UPSTREAM_ORG>/<UPSTREAM_REPO> '<ERROR_KEYWORD>' --limit 10 --json number,title,state,updatedAt,closedAt,url
```

## 2) 组件健康与重启

```bash
mise exec -- kubectl -n <NS> get pods -o wide
mise exec -- kubectl -n <NS> get pod <POD> -o json | jq '.status.containerStatuses[] | {name,restartCount,state,lastState}'
mise exec -- kubectl -n <NS> describe pod <POD> | sed -n '/Events:/,$p'
```

## 3) Victoria Logs 与多源日志汇总

Fluent Bit 的 `_stream_fields` 为 `stream,k_namespace_name,k_pod_name,app`；**`k_container_name` 是普通字段，必须在 `_stream:{...}` 之外用 `k_container_name:="..."` 过滤**。接口返回 **stream+json**（每行一个 JSON）。

```bash
# 按命名空间与窗口查询
curl -sG 'http://<VL_ENDPOINT>/select/logsql/query' \
  --data-urlencode 'query=_stream:{k_namespace_name="<NS>"} _time:[<START_UTC>,<END_UTC>] | fields _time,_msg,k_pod_name,k_container_name' \
  --data-urlencode 'limit=200'

# 过滤特定 Pod 与容器
curl -sG 'http://<VL_ENDPOINT>/select/logsql/query' \
  --data-urlencode 'query=_stream:{k_namespace_name="<NS>",k_pod_name=~"gatus.*"} k_container_name:="app" "success=false" _time:[<START_UTC>,<END_UTC>] | fields _time,_msg' \
  --data-urlencode 'limit=200'

# 过滤动作接收端（例如 zte-mifi-healer）
curl -sG 'http://<VL_ENDPOINT>/select/logsql/query' \
  --data-urlencode 'query=_stream:{k_namespace_name="network",k_pod_name=~"zte-mifi-healer.*"} _time:[<START_UTC>,<END_UTC>] | fields _time,_msg' \
  --data-urlencode 'limit=200'
```

LogSQL / Grafana 排障备忘：

- 含特殊字符字段（如 `:authority`）优先换无特殊字符同义字段（如 `requested_server_name`）
- Grafana 变量用 `field:$var` / `field:=$var` 展开为 `field:in(...)`，仅 textbox 正则输入才放进 regexp filter；报 `cannot read regexp` 时先用直连 `/select/logsql/query` 最小查询与 Grafana `api/ds/query` 拆清归属

### 3.1 Envoy Gateway 403 / GeoIP / RBAC

（同时排查 VPS CrowdSec/AppSec 拦截见 `docs/runbooks/crowdsec.md`，Envoy 管理端口调试见 `docs/runbooks/operations-notes.md`。）

```bash
# 1. 拉取全窗口 Gatus -> Envoy access log 并按 Pod / IP / 状态码聚合
tmp_dir=$(mktemp -d)
curl -sG 'http://<VL_ENDPOINT>/select/logsql/query' \
  --data-urlencode 'query=_stream:{k_namespace_name="network"} k_container_name:="envoy" "Gatus" _time:[<START_UTC>,<END_UTC>] | fields _time,_msg,k_pod_name,k_container_name' \
  --data-urlencode 'limit=50000' > "$tmp_dir/envoy-gatus.jsonl"

ENVOY_GATUS_LOG="$tmp_dir/envoy-gatus.jsonl" python3 - <<'PY'
import json, collections, os
rows = []
for line in open(os.environ["ENVOY_GATUS_LOG"]):
    try:
        outer = json.loads(line)
        msg = json.loads(outer["_msg"])
    except Exception:
        continue
    if not str(outer.get("k_pod_name", "")).startswith("<ENVOY_POD_PREFIX>"):
        continue
    rows.append((outer["_time"], outer.get("k_pod_name"), msg))

print("rows", len(rows))
for k, v in sorted(collections.Counter((p, m.get("downstream_local_address", "").split(":")[0], m.get("response_code")) for _, p, m in rows).items()):
    print(v, k)
print("\n403 by minute:")
for (bucket, p), n in sorted(collections.Counter((t[:16], p) for t, p, m in rows if m.get("response_code") == 403).items()):
    print(bucket, n, p)
print("\n403 samples:")
for t, p, m in rows:
    if m.get("response_code") == 403:
        print(t, p, m.get(":authority"), m.get("x-forwarded-for"), m.get("response_code_details"))
PY
```

重启或删除 Envoy Pod 前必须先锁现场：

```bash
mise exec -- kubectl -n network get pod -l gateway.networking.k8s.io/gateway-name=<GATEWAY> -o wide
mise exec -- kubectl -n network get securitypolicy,clienttrafficpolicy,envoyproxy -o yaml

tmp_dir=$(mktemp -d)
pod=$(mise exec -- kubectl -n network get pod -l gateway.networking.k8s.io/gateway-name=<GATEWAY> -o jsonpath='{.items[0].metadata.name}')
(mise exec -- kubectl -n network port-forward "pod/$pod" 19000:19000 >"$tmp_dir/envoy-pf.log" 2>&1 & echo $! >"$tmp_dir/envoy-pf.pid")
sleep 2
curl -fsS http://127.0.0.1:19000/config_dump > "$tmp_dir/envoy-config-dump.json"
curl -fsS http://127.0.0.1:19000/stats/prometheus > "$tmp_dir/envoy-stats.prom"
kill "$(cat "$tmp_dir/envoy-pf.pid")" 2>/dev/null || true
```

GeoIP `DaemonSet` 与节点分布核查（当前 `geoip-updater` 为 `DaemonSet`）：

```bash
mise exec -- kubectl -n network get ds,cronjob,job,pod | grep -i geoip || true
mise exec -- kubectl -n network get pod -l gateway.networking.k8s.io/gateway-name=<GATEWAY> \
  -o jsonpath='{range .items[*]}{.metadata.name}{"\t"}{.spec.nodeName}{"\t"}{.status.podIP}{"\n"}{end}'
mise exec -- kubectl get ds,cronjob,job -A | grep -i geoip || true
```

### 3.2 多源同一时间窗日志汇总

脚本统一时间窗拉取 Victoria Logs 与 `kubectl logs`，外层自行用 `rg`/`grep`/`jq` 过滤：

```bash
python3 .agents/skills/k8s-incident-analysis/scripts/monitoring-log-report.py \
  --hours 6 \
  --vl-endpoint <VL_ENDPOINT> \
  --vl-section 'name=gatus,namespace=observability,pod=gatus.*,container=app' \
  --kubectl-section 'name=alertmanager,namespace=observability,selector=app.kubernetes.io/name=alertmanager,container=alertmanager' \
  --vl-section 'name=receiver,namespace=network,pod=zte-mifi-healer.*' \
  | rg 'router-generate-204|success=false|f50'
```

## 4) 探测段：Gatus / blackbox

```bash
# Gatus 主容器与 native sidecar（gatus-sidecar 在 deploy/gatus 内，非独立 Deployment）
mise exec -- kubectl -n observability logs deploy/gatus -c app --since-time=<START_UTC> \
  | grep -E '<TARGET>|success=false|timeout|trigger|resolve'
mise exec -- kubectl -n observability logs deploy/gatus -c gatus-sidecar --since-time=<START_UTC> \
  | grep 'updated endpoint'
curl -IL https://<DOMAIN>/<HEALTH_PATH>
```

> `HTTPRoute` 有多个 `matches` 时，必须显式写 `gatus.home-operations.com/endpoint`，避免 sidecar 自动选中不适合探活的路径。

### 4.1 Gatus runtime snapshot

```bash
# 总览：内存窗口、当前失败、历史失败 Top
.agents/skills/k8s-incident-analysis/scripts/gatus-runtime-snapshot.py

# 指定 endpoint 失败时间线或 JSON 输出
.agents/skills/k8s-incident-analysis/scripts/gatus-runtime-snapshot.py --key <GATUS_KEY>
.agents/skills/k8s-incident-analysis/scripts/gatus-runtime-snapshot.py --group <GROUP> --json
```

## 5) Prometheus API

集群 Prometheus 运行在 K8s `StatefulSet`，Service 为 `observability/prometheus-operated:9090`。

```bash
# instant / range query
mise exec -- kubectl -n observability get --raw \
  '/api/v1/namespaces/observability/services/http:prometheus-operated:9090/proxy/api/v1/query?query=<METRIC_EXPR>'
mise exec -- kubectl -n observability get --raw \
  '/api/v1/namespaces/observability/services/http:prometheus-operated:9090/proxy/api/v1/query_range?query=<METRIC_EXPR>&start=<START_TS>&end=<END_TS>&step=60s'

# rules / alerts
mise exec -- kubectl -n observability get --raw \
  '/api/v1/namespaces/observability/services/http:prometheus-operated:9090/proxy/api/v1/rules'
mise exec -- kubectl -n observability get --raw \
  '/api/v1/namespaces/observability/services/http:prometheus-operated:9090/proxy/api/v1/alerts'
```

常用 PromQL：

```promql
gatus_results_endpoint_success{group="router",name="router-dns-proxy"}
changes(gatus_results_endpoint_success{group="router",name="router-dns-proxy"}[24h])
1 - avg_over_time(gatus_results_endpoint_success{group="router",name="router-dns-proxy"}[24h])
ALERTS{alertname="<ALERTNAME>",alertstate="firing"}
up{job="gatus"}
scrape_samples_scraped{job="gatus"}
```

Prometheus 进程活着但查询卡死时，先 `mise exec -- kubectl -n observability port-forward svc/prometheus-operated 9090:9090`，再核对功能路径与 goroutine 栈（先查当前容器再看 `--previous`，panic 卡在 deferred 路径不会退出）：

```bash
curl -m 10 'http://127.0.0.1:9090/-/ready'
curl -m 60 'http://127.0.0.1:9090/api/v1/query?query=up'
curl -m 20 'http://127.0.0.1:9090/api/v1/status/tsdb'
curl -m 10 'http://127.0.0.1:9090/debug/pprof/goroutine?debug=2'
```

启动报 `lock DB directory: resource temporarily unavailable` 时，登录对应节点核查锁持有进程（`sudo fuser -v <DB_LOCK>`、`sudo pgrep -af '/bin/prometheus'`），不直接删 lock 文件。

## 6) Alertmanager：发件与收件成对查

```bash
mise exec -- kubectl -n observability logs <ALERT_POD> -c alertmanager --since-time=<START_UTC> \
  | grep -E 'Notify success|Notify attempt failed|receiver=|<ALERTNAME>'

# 接收端对照（示例：zte-mifi-healer）
mise exec -- kubectl -n network logs deploy/zte-mifi-healer --since=24h
```

若 AM 记录少但接收端收到大量请求，排查：多个触发源、时间窗错位、grep 过窄或看错 Pod/容器。

## 7) 外部网络与路由器旁路

当前出网链：`K8s 节点 → 旁路由 hk1box (sing-box) → 主路由 router-mine (OpenWrt) → F50 WAN`；内网域由旁路由回转主路由 dnsmasq → `k8s-gateway`。

- 节点侧 DNS / IPv6 RA / `containerd.log` 检查：`docs/network/dns.md`
- 主路由 dnsmasq 分流与自举记录归属：`docs/ARCHITECTURE.md#内网记录归属`（决策见 `docs/adr/0003`、`0009`、`0012`）
- 路由器 BGP / VLAN / mDNS：`docs/network/router/README.md`

### 7.1 路由器一键快照

```bash
# 默认采集路由、eBGP、接口、conntrack、53 监听、dnsmasq UCI、WAN 连通性与本地 DNS
.agents/skills/k8s-incident-analysis/scripts/router-network-snapshot.sh <ROUTER_HOST>

# 额外测旁路由上游 DNS（或仅无线中继场景追加 WWAN_IF=phy0-sta0 WWAN_GW=<GW>）
UPSTREAM_DNS=192.168.6.3 .agents/skills/k8s-incident-analysis/scripts/router-network-snapshot.sh <ROUTER_HOST>
```

### 7.2 旁路由（`hk1box` sing-box）与主路由快速核查

```bash
# 旁路由 sing-box 状态与 DNS 解析验证
ssh hk1box 'systemctl is-active sing-box; journalctl -u sing-box --since "30 min ago" --no-pager | tail -n 60'

# 主路由 53 监听（应仅有 dnsmasq，且无历史 /etc/dnsmasq-home-ops.d）
ssh <ROUTER_HOST> 'netstat -lntup 2>/dev/null | grep -E ":53 "'
ssh <ROUTER_HOST> 'uci show dhcp.@dnsmasq[0] | grep -E "\\.(server|address|address_as_local)="'
```

## 8) Audit log / 手动操作追溯

同时扫描 `audit.log` 与轮转文件 `audit-<timestamp>.log`：

```bash
# 1. 确认可见窗口与高频噪声排名
ssh <CONTROL_HOST> 'sudo python3 - <<"PY"
import json, glob, pathlib, collections
for fn in sorted(glob.glob("<AUDIT_DIR>/audit*.log")):
    first = last = None; n = 0
    users = collections.Counter(); agents = collections.Counter()
    verbs = collections.Counter(); resources = collections.Counter()
    with open(fn) as f:
        for line in f:
            try: e = json.loads(line)
            except Exception: continue
            ts = e.get("requestReceivedTimestamp") or e.get("stageTimestamp")
            if not ts: continue
            first = first or ts; last = ts; n += 1
            users[e.get("user", {}).get("username", "")] += 1
            agents[(e.get("userAgent", "").split() or [""])[0]] += 1
            verbs[e.get("verb", "")] += 1
            ri = e.get("objectRef", {})
            resources[(ri.get("apiGroup", ""), ri.get("resource", ""), ri.get("namespace", ""))] += 1
    print("\n", pathlib.Path(fn).name, "events", n, "first", first, "last", last)
    print(" users", users.most_common(5), "\n agents", agents.most_common(5))
    print(" verbs", verbs.most_common(5), "\n resources", resources.most_common(5))
PY'

# 2. 筛选 kubectl 写操作与 apply-like 事件
ssh <CONTROL_HOST> 'sudo python3 - <<"PY"
import json, glob, urllib.parse, collections
kub = []
for fn in sorted(glob.glob("<AUDIT_DIR>/audit*.log")):
    for line in open(fn):
        try: e = json.loads(line)
        except Exception: continue
        verb = e.get("verb", "")
        if verb not in {"create", "update", "patch", "delete", "deletecollection"}:
            continue
        ua = e.get("userAgent", "")
        if "kubectl" not in ua.lower():
            continue
        ri = e.get("objectRef", {})
        kub.append({
            "ts": e.get("requestReceivedTimestamp"), "user": e.get("user", {}).get("username", ""),
            "verb": verb, "group": ri.get("apiGroup", ""), "resource": ri.get("resource", ""),
            "namespace": ri.get("namespace", ""), "name": ri.get("name", ""),
            "subresource": ri.get("subresource", ""), "uri": e.get("requestURI", ""),
            "code": e.get("responseStatus", {}).get("code"),
        })

def category(r):
    qs = urllib.parse.parse_qs(urllib.parse.urlparse(r["uri"]).query)
    fm = (qs.get("fieldManager") or [""])[0]
    if r["verb"] == "patch" and r["subresource"] == "" and fm in {"kubectl", "kubectl-client-side-apply"}:
        return "apply-like dryRun" if "dryRun=All" in r["uri"] else "apply-like actual"
    if fm == "kubectl-rollout": return "rollout"
    if r["verb"] == "delete": return "delete"
    if r["subresource"] in {"exec", "attach", "ephemeralcontainers"}: return "debug/exec"
    return "other"

print("kubectl writes", len(kub))
for k, v in collections.Counter(category(r) for r in kub).most_common():
    print(v, k)
for r in kub:
    print("|".join(str(r[x] or "-") for x in ["ts", "user", "verb", "group", "resource", "namespace", "name", "subresource", "code", "uri"]))
PY'

# 3. 查 live 手动 apply 残留
resources=$(mise exec -- kubectl api-resources --verbs=list -o name | grep -vE '^(events(\.|$)|leases(\.|$)|tokenreviews|subjectaccessreviews|selfsubject)')
for r in $resources; do
  mise exec -- kubectl get "$r" -A -o jsonpath='{range .items[?(@.metadata.annotations.kubectl\.kubernetes\.io/last-applied-configuration)]}{.apiVersion}{"\t"}{.kind}{"\t"}{.metadata.namespace}{"\t"}{.metadata.name}{"\t"}{.metadata.labels.kustomize\.toolkit\.fluxcd\.io/name}{"\t"}{.metadata.labels.helm\.toolkit\.fluxcd\.io/name}{"\t"}{.metadata.creationTimestamp}{"\n"}{end}' 2>/dev/null || true
done | sort -u
```

## 9) 定时任务与节点 CPU 异常补充检查

- 多 CronJob 共享整点时，`jitter` 仅削峰不等于错峰，核查 Pod 是否实际带 jitter initContainer
- 批处理窗口业务 Pod CPU 不高但节点/kubelet CPU 高：检查 `fsGroup` 未配 `fsGroupChangePolicy: OnRootMismatch` 导致的递归 chown

```bash
mise exec -- kubectl get cronjob -A -o custom-columns='NS:.metadata.namespace,NAME:.metadata.name,SCHEDULE:.spec.schedule'
mise exec -- kubectl get pod -A -o jsonpath='{range .items[*]}{.metadata.name}{"\t"}{.spec.initContainers[*].name}{"\n"}{end}' | grep -i jitter
mise exec -- kubectl get events -A | grep -E 'VolumePermissionChangeInProgress'
ssh <CONTROL_PLANE_NODE> 'sudo pidstat -u -p $(pidof k3s-server) 1 60'
```
