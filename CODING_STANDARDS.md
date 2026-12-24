# 编码与约定

适用于本仓库的 GitOps 声明、脚本与文档变更。架构与拓扑事实见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)，文档约定见 [docs/README.md](docs/README.md)

## 环境与远程操作

- 环境变量与 CLI（含 kubeconfig）由 mise 管理，声明见根目录 `mise.toml`
- SSH 用 nix-config 生成的主机别名，地址以 nix-config 的 `vars/networking.nix` 为准

## Taskfile 与脚本

Task 目录约定与检查清单见 [.taskfile/AGENTS.md](.taskfile/AGENTS.md)

- 所有 task 命令与脚本必须 fail-fast：shell 脚本与多行命令显式启用 `set -euo pipefail`，关键步骤禁止忽略错误继续执行；写文件先落临时文件再原子 `mv` 替换
- 单集群固定与环境变量覆盖：本仓库仅运行 `home` 单集群（见 `AGENTS.md` 与 ADR-0014），task 直接固定 `--context home`，不引入 `CLUSTER` 参数或 `default "home"` 兜底；`go-task` 的 task 级 `env:` 不会覆盖外层 shell 已导出的同名变量，覆盖环境变量必须在命令行内显式传参或行内赋值（如 `KUBECONFIG=... cmd`）
- 所有 `kubectl`、`flux`、`helm`、`helmfile` 调用必须显式指定 `--context`（或 `--kube-context`）；Taskfile 与 `scripts/*.sh` 由 `scripts/check-kube-context.py` 校验

## 目录与模块归属

- 谁负责干这件事，文件就放谁那里，不看文件类型，也不看依赖哪个技术栈（如 `zte-mifi-exporter` 的告警规则放在它自己的 `app/` 里，不管这条规则属于 Prometheus 还是 Gatus）
- 每个 app 固定两层：`<app-name>/ks.yaml` 作为 Flux 入口，其余资源放 `app/`
- 同一目的的多个服务放在同一应用目录，按职责拆子目录（如 `xxx/app/`、`xxx/login/`），由同级 `ks.yaml` 引用
- 优先使用 `app-template` HelmRelease（裸 `Deployment` / 非 `LoadBalancer`/`ExternalName` 且带 `selector` 的 `Service` 由 `prefer-app-template` 规则提醒）

## 集群外资产

- 路由器、旁路由、VPS 与 sakamoto 容器的声明和下发在 nix-config，本仓库只写文档与集群侧联动（如 Gatus outside 检查）
- 先界定远端所有权，独占文件或目录才能整体替换，共享配置只在专用附加目录里持续声明
- 只服务单一功能的脚本、模板与数据跟声明同目录，跨功能复用的才进 `scripts/`
- 远端路径只在 taskfile 里定义一次，声明目录必须标明对应的远端所有权范围

## Flux 资源

- 集群状态以 Flux 已同步的内容为准，本地未提交或未推送的修改不代表集群
- HelmRelease 失败时不要反复 reconcile：删除该 HelmRelease 后执行 `flux reconcile ks` 重建

## 镜像与依赖

- 新镜像与 chart 源用 crane 查 digest，升级交给 Renovate（`@sha256:` 与 `OCIRepository` `tag`/`digest` 由 `policies/conftest/` 巡检）
- 在 `k8s/apps/` 启用或禁用应用时，同步更新 `.renovaterc.json5` 的 `ignorePaths`（由 CI `scripts/check-renovate.py` 校验）：禁用时加入该应用目录（`<dir>/**`），启用或删除时移除

## 密钥与安全

- 所有配置默认最小权限；权限提升或新增安全敏感配置，必须引用官方文档、配置参考或发布日志并附来源链接

## 网络与 DNS

- 手动 DNS（非 External-DNS 管理）配置在本地 `{active-dir}/dnscontrol`；任何手动 DNS 变更必须先经用户确认并展示变化范围

## HTTPRoute、Homepage 与 Gatus

### Homepage 图标与发现

- 服务图标（`gethomepage.dev/icon`）按优先级选用：优先 `dashboard-icons`（优先 `*.svg`，其次 `*.webp` / `*.png`），其次 `selfh.st`，其次其他可靠 CDN / 项目官方图标。
  - 在 Homepage `v2.10.0`（及 `v2.11.0`）中，`selfh.st` 图标仍需显式 `sh-` 前缀才会解析到 `selfhst/icons`，无前缀会回退到 `homarr-labs/dashboard-icons`；仅在偏好 `selfh.st` 样式时显式加 `sh-`。
  - 服务项默认不用 `mdi-*`（`mdi-*` 仅用于 `settings.yaml` 分组标题图标）。
- 挂载到 `envoy-internal` 的 `route.app` 必须显式声明 `gethomepage.dev/enabled`（无需在主页展示时显式写 `"false"`），避免新增服务被遗漏；由 `internal-route-require-homepage`（`error`）强制校验（见 [AGENTS.md](AGENTS.md)）。

### Gatus 探测注解

- `envoy-internal` 路由：普通应用默认**不写** `gatus.home-operations.com/*`，统一由 `gatus-sidecar`（`--auto-httproute`）自动生成 DNS 防泄露检查（断言公网 `223.5.5.5` 返回空）；仅在特殊场景显式写 `enabled: "false"`（如自身或重复路由）或自定义 `endpoint`。
- 禁止保留空的 `gatus.home-operations.com/endpoint: |-` 占位块（由 `no-empty-gatus-endpoint` 强制校验）
- Gatus 公网 `dns-resolver: udp://223.5.5.5:53`：旁路由 `hk1box` 对 `223.5.5.5` 直接放行，用于绕过 FakeIP（`198.*`）拿到真实公网 IP 与真实外网延迟；凡是需要测真实公网延迟的入口（如 `envoy-external`）应保留该配置。仅当目标域名含双栈 A/AAAA 且 IPv4 单栈 Pod 会选中 AAAA 报 `network is unreachable` 时（如 `envoy-remote`）才省略。
- `envoy-external` 路由：有免鉴权健康路径时可显式指定 `url`（优先 `HEAD`）；无根页面的 webhook/API 路由用 `conditions: ["[STATUS] == 404"]`。

### Authelia（无 OIDC）部分路径放行

- 需要为无原生 OIDC 服务挂 `components/authelia` 并放行部分路径时，**默认**使用单条 `HTTPRoute`（`route.app`）+ 在 `k8s/apps/security/authelia/app/configuration.yaml` 的 `access_control.rules` 添加精确 `domain` 与 `resources` 正则 `policy: "bypass"`（参考 `qbittorrent`、`magpie-ui`、`weixin-runtime`）。
- 除非存在无法通过 `access_control.rules` 表达的特殊情况，否则不按同域名拆多条 `HTTPRoute`（避免产生重复的 Gatus 自动探测）。
