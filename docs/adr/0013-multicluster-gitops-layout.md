---
date: 2026-12-08
status: accepted
---

# 多集群同仓平等目录结构与命名空间归属约定

本仓库以同一 Git 仓库平等管理多个独立集群（当前为 `home` 与 `edge`），遵循三条统一布局约束，不按集群或监控拆出 `base/`、`-base` 后缀目录，也不保留单行空壳目录与大段 inline patch：

1. **命名空间入口全部归集群持有**：集群顶层 `k8s/apps/<cluster>/kustomization.yaml` 引入 `components/cluster-settings/<cluster>` 统一注入标量变量，其 `resources:` 仅列本地 `./<ns>`；每个集群在 `k8s/apps/<cluster>/<ns>/kustomization.yaml` 自行声明 `namespace: <ns>` 并挂载集群所需组件（`home` 统一挂载 `components/common` 与 `components/alerts/alertmanager`，`edge` 统一挂载 `components/common`），由父级 `namespace:` 自动注入所有子级 `ks.yaml` 的命名空间，跨命名空间 `dependsOn` 显式写明 `namespace`
2. **`k8s/apps/common/` 仅放跨集群共享模块与 `default/` 通用业务应用**：`common/` 内严禁声明顶层 `namespace:`、严禁引入 `components/common` 或 `components/alerts/`、严禁存放单集群独有基础设施（当前仅保留 `cert-manager`、`default`、`external-secrets`、`flux-system`、`kube-system`、`network` 六个共享域）。无跨集群差异的模块（如 `default/echo`、`kube-system/reloader`、`network/cloudflare-dns`）在 `k8s/apps/common/<ns>/<app>/` 维护唯一一份 `ks.yaml` 与 `app/` 资源本体，并通过仅含 `- ./ks.yaml` 的纯壳 `kustomization.yaml` 供各集群按需单行引用（`- ../../common/<ns>/<app>`）；完整共享域（如 `common/cert-manager`、`common/external-secrets`）只列模块 `ks.yaml`，由各集群命名空间入口引用；`ks.yaml` 不手写 `metadata.namespace`，且仅声明跨集群共有的 `dependsOn`
3. **真实跨集群差异走清晰独立文件，不写空壳目录与大段 inline patch**：存在真实集群差异的模块（如 `envoy-gateway`、`certificates`、`flux-operator`、`flux-instance`），将双集群完全一致的部分收归 `k8s/apps/common/`（如 `common/network/envoy-gateway/{ks.yaml,app/,policy/,filter/}` 统一维护 `gateway-policy`、`gateway-filter` 及公共 `HelmRelease`/`DaemonSet`/`BackendTrafficPolicy`/`HTTPRoute`，`common/flux-system/flux-operator` 直接作为集群 `ks.yaml` 的 `spec.path` 目标），将存在真实差异的网关实例与策略（如 `home` 双副本 + `envoy-internal` + `xForwardedFor.numTrustedHops: 1` 与 `edge` 单副本直连无 XFF）分别在 `k8s/apps/<cluster>/<ns>/<app>/app/` 下清晰独立声明，保持 0 行 inline patch；标量级差异（`CLUSTER_NAME`、`EXTERNAL_DNS_OWNER_ID`、`GATEWAY_EXTERNAL_SUBDOMAIN`）统一由 `components/cluster-settings/<cluster>` 经 Flux `postBuild` 注入

## Considered Options

- 在 `k8s/apps/common/` 承载共享命名空间入口（`namespace:` + `components/common`），再在 `home/flux-system/` 额外维护跨命名空间特例告警文件：导致 `common/` 同时混杂命名空间入口、共享模块与单集群基础设施，破坏多集群对称性并引入特例告警路径
- 强制禁止集群 `ks.yaml` 的 `spec.path` 指向 `k8s/apps/common/`：迫使仅 `dependsOn` 或 `healthChecks` 不同的模块在集群目录内制造仅含单行 `resources:` 的空壳子目录
- 在 `k8s/apps/<cluster>/` 用大段混合 JSON/strategic-merge inline patch 覆写 `common/` 里的复杂网关清单：强依赖数组下标与隐式结构，可读性差且容易在修改 `common/` 时悄悄漂移
- 在 `k8s/apps/common/` 为共享模块拆出 `base/`、`store-base/`、`sdk-server-base/`：通用本体退居 `-base`，`app/` 沦为 `home` 专属带监控版，目录碎裂且把 `home` 隐式设为特权集群
- 强制所有模块（含无差异业务应用）在各集群各自复制一份 `ks.yaml`：跨集群启用或迁移无差异应用需新建整套目录与 `ks.yaml`，破坏「各改一行」的对称体验
- 在 `common/` 保留单一 `ks.yaml` 并用 Kustomize JSON patch 覆写 `spec.path`：打开 `ks.yaml` 看不到真实同步路径，差异越多补丁越难维护
- 在 `apps.yml` 用 JSON patch 把子级 `Kustomization` 统一改写到 `flux-system` 并手写集群级 `namespaces.yaml`：与 `home` 现行结构和上游 `onedr0p/home-ops` 模式分裂，改变 `dependsOn` 与 `Alert` 命名空间语义，且推广到 `home` 需冒 `prune: true` 风险
- 在共享命名空间保留 `components/alerts/alertmanager`，再在 `components/cluster-settings/edge/` 用 `$patch: delete` 删除：破坏 `cluster-settings` 只做标量变量的单一职责，且把集群差异耦合回共享目录

## Consequences

- `home` 与 `edge` 在 `k8s/clusters/<cluster>/apps.yml`、顶层 `kustomization.yaml`（纯 `./<ns>`）、`<ns>/kustomization.yaml` 与跨命名空间 `dependsOn` 上完全对称，新增集群直接复用同一模式；`home` 全部活跃命名空间 100% 回归原生 `components/alerts/alertmanager` 机制，`edge` 零告警组件泄漏
- 通用无差异应用与零差异基础组件在集群间启用、下线或迁移均只需在对应集群 `<ns>/kustomization.yaml` 增删一行 `- ../../common/<ns>/<app>`；`common/` 仅含真实跨集群共享资产，单集群基础设施全部归属各自 `k8s/apps/<cluster>/`
- `home` 与 `edge` 共用同一份 `bootstrap/crds.yaml` 安装纯 CRD（含 Prometheus Operator 与 Grafana Operator，零 Pod 开销），消除为剥离 `ServiceMonitor`、`PrometheusRule`、`GrafanaDashboard` 而拆出的跨集群基座目录与 overlay
- 受 Flux 要求 `postBuild.substituteFrom` 与 `Alert` 必须与 `Kustomization` 同命名空间的约束，每个启用的命名空间各自包含一份 `components/common` 生成的副本，集群差异变量由顶层 `components/cluster-settings/<cluster>` 一次性 patch 注入
- 自举基座与不消费 `cluster-secrets` 的基础组件（`cert-manager`、`external-secrets`、`bitwarden-sdk-server`、`bitwarden-store`、`flux-operator`、`reloader`）通过标签 `cluster-secrets.flux/disabled: "true"` 跳过 `Secret/cluster-secrets` 注入，避免冷启动竞态与循环依赖；各集群使用独立 BWS Machine Account 凭据实现最小权限隔离，自举入口统一通过 `CLUSTER` 变量驱动
- 标量级跨集群差异通过 `k8s/components/cluster-settings/<cluster>/` 经 Flux `postBuild` 替换，不为此新建 overlay 目录，且禁止在 `cluster-settings` 中使用 `$patch: delete`
- 通过 `.ast-grep/rules/`（0 `ignores:` 豁免，统一接入 pre-commit 与 CI）静态强制执行布局与清单护栏：
  - `.ast-grep/rules/kustomization-layout.yml`：`kustomization-common-before-local`（`common/` 引用排在本地条目之前）、`no-cluster-kustomization-ks-shell`（集群目录禁止 `./ks.yaml` 壳）、`pure-common-ks-shell`（`common/` 的 `./ks.yaml` 壳禁止混装其他资源）、`no-cluster-settings-delete-patch`（`cluster-settings` 禁止 `$patch: delete`）、`no-common-cluster-components`（`common/` 禁止顶层 `namespace:` 及 `components/common`、`components/alerts/`）、`no-cluster-top-level-common-ns`（集群顶层 `kustomization.yaml` 禁止引用 `../common/`）
  - `.ast-grep/rules/k8s-lint.yml`：`schema-comment-version-mismatch`（按 YAML document 粒度校验 `$schema` 注释与 `apiVersion` 一致性）、`ks-require-retry-interval`（按 YAML document 粒度强制 `ks.yaml` 声明 `spec.retryInterval`）
