# victoria-metrics

VictoriaMetrics（VMSingle、VMAgent、VMAlert、VMAlertmanager）的核心配置及配套 Grafana Dashboard CR 见 `app/` 目录（内置 Grafana subchart 已关闭，Grafana 本体部署在同级 `../grafana/`）；`ks.yaml` 为 VMSingle 和 VMAlertmanager 路由统一注入 `components/authelia` 鉴权

## 外部与特殊抓取目标（`app/scrapeconfig.yaml`）

| ScrapeConfig | 目标 | 来源与说明 |
| --- | --- | --- |
| `caddy-sakamoto` | `sakamoto.lan:2019` | 宿主机 Caddy 指标 |
| `sakamoto-host` | `sakamoto.lan:9100` | 宿主机 node-exporter |
| `yuuko-host` | `yuuko.lan:9100` | 宿主机 node-exporter |
| `caddy-vps-cc` | `ts-vps-cc.network.svc:2019` | VPS Caddy 指标（经 Tailscale proxy） |
| `vps-cc` | `ts-vps-cc.network.svc:9100` | VPS node-exporter（nix-config `hosts/vps/vps-cc/apps/node-exporter.nix`） |
| `fluent-bit-vps-cc` | `ts-vps-cc.network.svc:2020` | VPS Fluent Bit 指标（经 Tailscale proxy，nix-config `hosts/vps/vps-cc/apps/fluent-bit/`） |
| `openwrt-mine` | `router-mine.lan:9100` | 主路由 node-exporter（nix-config `hosts/router-mine/home-ops/node-exporter.nix`） |
| `kube-etcd-nodes` | `192.168.6.80:2381`、`192.168.6.110:2381`、`192.168.6.81:2381` | k3s 内嵌 etcd 非 Pod，chart 自带 ServiceMonitor 抓不到，改由静态目标抓取 3 台控制面 `:2381`（nix-config 开启 `etcd-expose-metrics`） |
| `comin` | 6 台主机 `:4243`（`300s`） | NixOS GitOps 守护进程指标，各机仅绑私网/隧道接口（`vps-cc` 经 `ts-vps-cc`、`vps-oc-arm` 经 `ts-vps-oc-arm` 代理） |

> `openwrt-home` 已随远程站点下线注释停用
