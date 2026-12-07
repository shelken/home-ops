# 文档索引

本目录记录 home-ops 的架构、网络对接、集群运维手册与架构决策（ADR）。公开文档采用半公开运维版：隐藏公网域名、公网 IP、系统或 SSH 登录用户名、绝对路径、密钥路径与私有服务 URL；保留公开 GitHub 仓库链接、内网网段、节点名、设备名与架构关系，方便排障

## 架构与决策

| 文档 | 用途 |
| --- | --- |
| [架构总览](./ARCHITECTURE.md) | 物理部署、网络拓扑、服务分布、入口流量、内网 DNS 归属、监控采集、备份与 Flux 链路 |
| [架构决策记录（ADR）](./adr/) | `0001`–`0013`：域名分层、DNS、IPv6、备份复制、nix-config 所有权边界与多集群目录约定 |
| [尸检报告](../postmortems/README.md) | 根因不显然、会复发、护栏落不进代码的事故，按症状检索 |

## 网络与路由（`network/`）

| 文档 | 用途 |
| --- | --- |
| [网络清单](./network/inventory.md) | LoadBalancer 与 Multus 固定服务地址分配表 |
| [节点 DNS 与 IPv6 策略](./network/dns.md) | 节点 DNS、IPv6 RA 约束、解析器与 `containerd.log` 排障 |
| [路由器配置对接](./network/router/README.md) | 主路由 OpenWrt 的 VLAN、mDNS、BIRD eBGP 对接与排障（配置由 nix-config 声明） |

## 运维与灾备手册（`runbooks/`）

| 文档 | 用途 |
| --- | --- |
| [运维笔记](./runbooks/operations-notes.md) | Flux、Longhorn、Cilium、Lima、SMB、Multus、F50、节点升级与 Envoy Gateway 排障 |
| [集群冷启动与 Flux 引导](./runbooks/bootstrap.md) | `task init-crd` / `task init` 冷启动引导与同步命令 |
| [密钥管理](./runbooks/secrets.md) | SOPS、Bitwarden Secrets Manager、ESO 约束与密钥轮换 |
| [Kopiur 备份与恢复](./runbooks/kopiur.md) | PVC 本地每小时与云端每日副本、故障切换恢复与控制台入口 |
| [CrowdSec 运维](./runbooks/crowdsec.md) | CrowdSec LAPI、VPS agent、firewall bouncer 与 AppSec 排障 |
| [VPS IP 变更清单](./runbooks/vps-ip-change.md) | VPS 地址变化后的跨仓与外部检查清单 |

## 组件专题（随声明目录存放）

| 文档 | 用途 |
| --- | --- |
| [Cilium 网络与 BGP](../k8s/apps/common/kube-system/cilium/README.md) | Cilium 关键参数取舍与 eBGP 对等入口 |
| [Multus 附加网络](../k8s/apps/common/network/multus/networks/README.md) | IPv6 直连、IoT / HomeKit 附加网络与 EUI-64 后缀掩码规则 |
| [Tailscale Operator](../k8s/apps/common/network/tailscale/README.md) | `ts-router` / `ts-node-vps` 代理与跨组件联动 |
| [CloudNativePG](../k8s/apps/common/database/cloudnative-pg/README.md) | CNPG 目录分工、一次性手动备份与 `barman-cloud` 恢复流程 |
| [kube-prometheus-stack](../k8s/apps/common/observability/kube-prometheus-stack/README.md) | 外部节点与 k3s 内嵌 etcd 抓取目标说明 |
| [Anubis Component](../k8s/components/anubis/README.md) | Anubis PoW 组件接入契约与策略取舍 |
| [local-prod 本地离线运行](../local-prod/README.md) | 断网期间把有状态服务（如 `cpa`）切到 Mac 本地运行的流程 |

## 维护规则

- 仓库只保留 home-ops 专属的架构、契约与操作步骤；跨项目通用技术笔记与踩坑沉淀到个人知识 wiki
- 代码已表达的清单或默认值直接链接代码文件，不在文档重复粘贴
- 涉及公网域名、公网 IP、系统或 SSH 登录用户名、绝对路径、密钥路径与私有服务 URL 时使用占位符
- 涉及直接删除资源、绕过 GitOps 或 bootstrap 例外命令时，必须在文档中标明适用场景与风险
- 目录结构或核心入口变化时，同步更新根 `AGENTS.md`、根 `README.md`、`docs/ARCHITECTURE.md` 与本索引
