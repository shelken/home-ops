---
date: 2026-12-07
status: accepted
---

# 多集群同仓平等目录结构与命名空间归属约定

本仓库以同一 Git 仓库管理多个独立集群（当前为 `home` 与 `edge`）。模块按是否存在跨集群差异分为两类，均不按集群或监控拆出 `base/`、`-base` 后缀目录：

- **无跨集群差异的模块**（通用业务应用及零差异基础组件，如 `default/echo`、`kube-system/reloader`、`network/external/cloudflare-dns`）：按标准两层结构在 `k8s/apps/common/<ns>/<app>/` 维护唯一一份 `ks.yaml` 与 `app/` 资源本体；`ks.yaml` 不手写 `metadata.namespace`，且只声明双集群共有的 `dependsOn`（不写 `cilium` 等单集群专属依赖）。零差异基础组件保留在父级 `common/<ns>`（或 `common/<ns>/external`）的 `kustomization.yaml` 中供整包引用，同时仅在需要跨目录单选的模块下保留纯 `./ks.yaml` 壳 `kustomization.yaml`，供按需挑选的集群用 `- ../../common/<ns>/<app>` 单行引用（同一 `kustomization.yaml` 严禁混用 `common/<ns>` 父目录与其子目录）。跨集群完全一致的命名空间（如 `cert-manager`、`external-secrets`）直接整体上提至 `k8s/apps/common/<ns>/`，由各集群顶层 `../common/<ns>` 引用
- **存在跨集群差异的模块**（需集群专属 overlay 或不同 `dependsOn`，如 `envoy-gateway`、`certificates`、`flux-operator`、`flux-instance`）：`k8s/apps/common/` 仅存放集群无关的纯资源底座，各集群在 `k8s/apps/<cluster>/<ns>/<app>/` 平等维护各自的 `ks.yaml` 与同目录 overlay（例如 `envoy-gateway` 在双集群均保持 `app/`、`policy/`、`filter/` 三子目录结构，分别引用 `common/network/envoy-gateway/` 及其 `policy/`、`filter/` 底座）；**严禁 `home`/`edge` 的 `ks.yaml` 将 `spec.path` 跨目录指向 `k8s/apps/common/`**，复用公共底座一律通过同目录 `kustomization.yaml` 的 `resources:` 引用

命名空间与子 `Kustomization` 归属沿用 `home` 既有机制并与上游 `onedr0p/home-ops` 对齐：集群顶层 `k8s/apps/<cluster>/kustomization.yaml` 引入 `components/cluster-settings/<cluster>` 统一注入集群标量变量，每个命名空间目录的 `kustomization.yaml` 声明 `namespace: <ns>` 并引入 `components/common`（自动生成 `Namespace`、`cluster-settings`、`ExternalSecret/cluster-secrets` 与 `github-status` Alert），由父级 `namespace:` 自动注入所有子级 `ks.yaml` 的命名空间，跨命名空间 `dependsOn` 显式写明 `namespace`。双集群共享的 `common/<ns>` 命名空间不混入单集群专属的 `components/alerts/alertmanager`；`home` 侧通过在 `k8s/apps/home/flux-system/alertmanager-shared-ns.yaml` 声明跨命名空间 `Alert` 统一接管共享命名空间的失败告警

## Considered Options

- 在 `k8s/apps/common/` 为共享模块拆出 `base/`、`store-base/`、`sdk-server-base/`：通用本体退居 `-base`，`app/` 沦为 `home` 专属带监控版，目录碎裂且把 `home` 隐式设为特权集群
- 强制所有模块（含无差异业务应用）禁止在 `common/` 放 `ks.yaml`，全部在 `k8s/apps/<cluster>/` 各自复制一份 `ks.yaml`：跨集群迁移一个无差异应用需要删除旧目录、新建集群目录与 `ks.yaml`，破坏「两边各改一行」的对称体验
- 在 `k8s/apps/<cluster>/` 下完整复制共享基础设施清单：消除 `-base` 目录，但同一套 `HelmRelease`、`OCIRepository` 与 `values.yaml` 在多集群重复维护，容易配置漂移
- 在 `common/` 保留单一 `ks.yaml` 并用 Kustomize JSON patch 覆写 `spec.path`：打开 `ks.yaml` 看不到真实同步路径，差异越多补丁越难维护
- 在 `apps.yml` 用 JSON patch 把子级 `Kustomization` 统一改写到 `flux-system` 并手写集群级 `namespaces.yaml`：虽减少 `components/common` 实例化次数，但与 `home` 现行结构和上游模式分裂，改变 `dependsOn` 与 `Alert` 命名空间语义，若推广到 `home` 还需冒 `prune: true` 风险迁移线上存量资源
- 在共享命名空间保留 `components/alerts/alertmanager`，再在 `components/cluster-settings/edge/` 用 `$patch: delete` 删掉：破坏 `cluster-settings` 只做标量变量的单一职责，且把集群差异耦合回共享命名空间

## Consequences

- `home` 与 `edge` 在 `k8s/clusters/<cluster>/apps.yml`、顶层 `kustomization.yaml`、`<ns>/kustomization.yaml` 与跨命名空间 `dependsOn` 上完全对称，新增集群直接复用同一结构
- 通用无差异应用在集群间启用、下线或迁移均只需在对应集群 `<ns>/kustomization.yaml` 增删一行 `- ../../common/<ns>/<app>`；零差异基础组件放回父命名空间后整包集群无需额外条目，仅当存在真实跨集群差异时才在 `k8s/apps/<cluster>/` 建立各自 `ks.yaml` 与同目录 overlay
- `home` 与 `edge` 共用同一份 `bootstrap/crds.yaml` 安装纯 CRD（含 Prometheus Operator 与 Grafana Operator，零 Pod 开销），消除为剥离 `ServiceMonitor`、`PrometheusRule`、`GrafanaDashboard` 而拆出的跨集群基座目录与 overlay，通用模块与基础组件可直接收回 `common/` 共享
- 受 Flux 要求 `postBuild.substituteFrom` 与 `Alert` 必须与 `Kustomization` 同命名空间的约束，每个启用的命名空间各自包含一份 `components/common` 生成的副本，集群差异变量由顶层 `components/cluster-settings/<cluster>` 一次性 patch 注入
- 自举基座与不消费 `cluster-secrets` 的基础组件（`cert-manager`、`external-secrets`、`bitwarden-sdk-server`、`bitwarden-store`、`flux-operator`、`reloader`）通过标签 `cluster-secrets.flux/disabled: "true"` 跳过 `Secret/cluster-secrets` 注入，避免冷启动竞态与循环依赖；各集群使用独立 BWS Machine Account 凭据实现最小权限隔离，自举入口统一通过 `CLUSTER` 变量驱动
- `home` 存量 `ks.yaml` 的手写 `metadata.namespace` 与 `default/` 下的单文件 `kustomization.yaml` 壳不影响运行，可按需渐进收敛，无需冒 `prune: true` 风险执行全量迁移
- 标量级跨集群差异（`CLUSTER_NAME`、`EXTERNAL_DNS_OWNER_ID`、`GATEWAY_EXTERNAL_SUBDOMAIN`）通过 `k8s/components/cluster-settings/<cluster>/` 经 Flux `postBuild` 替换，不为此新建 overlay 目录，且禁止在 `cluster-settings` 中使用 `$patch: delete`
- 通过 `.ast-grep/rules/`（接入 pre-commit 与 CI）静态强制执行以上布局约束：禁止 `ks.yaml` 跨目录 `spec.path`、要求显式声明 `spec.retryInterval`、要求 `common/` 引用排在本地条目之前、禁止冗余或混装的 `./ks.yaml` 壳、禁止同文件混用 `common/<ns>` 父目录与子目录、禁止 `cluster-settings` 使用 `$patch: delete`
