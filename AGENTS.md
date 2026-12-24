# home-ops

home-ops 是使用 Flux 管理 Kubernetes 集群与集群外服务的 GitOps 配置仓库。

## 约束

- 集群由 Flux 管理：变更一律走 Git 提交，禁止 `kubectl apply`，禁止直接操作集群
- 集群模块统一由 `flux-system/apps`（`k8s/apps`）承载，跨模块顺序由子 Kustomization 的 `dependsOn` 保证；前置依赖（网络、密钥、存储等）就绪前，不得用旁路子 Kustomization 顶替 parent
- 删除任何资源前必须先确认
- 手动执行过的集群命令，事后必须列出对集群的残留影响并恢复，忘记执行过什么时回查 audit log
- 公开仓库脱敏（半公开运维版）：隐藏公网域名、公网 IP、系统或 SSH 登录用户名、绝对路径、密钥路径与私有服务 URL，一律用占位符（仅豁免根 `README.md` 的 kromgo 实时徽章）；保留公开 GitHub 仓库链接、内网网段、节点名、设备名与架构关系，方便排障；排障时可直接读取真实值
- issue/PR/文档/提交只引用本仓库里能看到的信息（如仓库里声明的镜像版本）；仓库外的环境信息不写入，包括本机或节点的系统环境、集群外软件的版本与配置、排障时读到的运行时状态
- 禁止直接修改`docs/`下一级目录的文档, 除非用户亲自允许
- 本仓库当前运行 `home` 集群（含远程节点 `vps-oc-arm`，见 [ADR-0014](docs/adr/0014-single-cluster-remote-agent-and-gateway.md)），kubeconfig **不设默认 `current-context`**；通过 `mise exec -- kubectl` / `flux` / `k9s` 操作集群时必须显式指定 `--context home`，禁止设置全局 `current-context`
- `kubectl`出现`no route to host`时, 重试一次

## 阅读场景

- 排障、运维、恢复或不清楚架构与入口 → [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)，依赖顺序与等待策略见其中「Flux 部署链路」
- 写代码、改配置、新增应用、决定文件归属 → [CODING_STANDARDS.md](CODING_STANDARDS.md)
- 找文档、确认文档归属 → [docs/README.md](docs/README.md)
- 排查历史事故、已知坑或查找按需运维 CLI（如 RustFS） → 先查 [docs/runbooks/operations-notes.md](docs/runbooks/operations-notes.md)，再查 [postmortems/README.md](postmortems/README.md) 的症状表；事故分析命令见 `.agents/skills/k8s-incident-analysis/`
- 涉及密钥、备份恢复、冷启动或 CrowdSec 运维 → 按 [docs/README.md](docs/README.md) 索引进入对应 runbook
- 在 .taskfile/ 下工作 → 先读该目录的 AGENTS.md

## 布局

- `k8s/`: Flux 集群声明（clusters、apps、components）
- `lima/`: Lima VM（见 [lima/README.md](lima/README.md)）；集群外的配置都不在本仓库：k8s 节点系统、路由器、旁路由、VPS 与 sakamoto 的服务由 nix-config 声明（节点见 [ADR-0011](docs/adr/0011-k8s-nodes-declared-in-nix-config.md)，其余见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)）
- `bootstrap/`: 集群引导
- `.taskfile/`、`scripts/`、`.renovate/`: task 命令入口、运维脚本、依赖升级配置
- `policies/`: 静态校验策略与测试（`ast-grep` 负责单文件 `error` 规则，`conftest` 负责跨文件与规范 `warn` 规则）
- `docs/`、`postmortems/`: 文档索引、尸检报告

## 参考

- [`onedr0p/home-ops`](https://github.com/onedr0p/home-ops)：架构与配置模式的上游参考（本地在 `{kaiyuan-dir}/homelab/home-ops`）
- [`kubesearch.dev`](https://kubesearch.dev/)：社区 HelmRelease 配置参考索引，查询入口为 `scripts/kubesearch.py`
