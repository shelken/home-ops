# 文档索引

本目录记录 home-ops 的架构、网络、运维手册与架构决策（ADR）。公开文档采用半公开运维版：隐藏公网域名、公网 IP、系统或 SSH 登录用户名、绝对路径、密钥路径与私有服务 URL；保留公开 GitHub 仓库链接、内网网段、节点名、设备名与架构关系，方便排障

## 核心入口

| 文档 | 用途 |
| --- | --- |
| [架构总览](./ARCHITECTURE.md) | 物理部署、网络入口、服务分布、监控采集和备份链路 |
| [网络清单](./network-inventory.md) | LoadBalancer、Multus 和固定服务地址清单 |
| [DNS 配置与排障](./dns-settings.md) | 节点 DNS、systemd-resolved 与 IPv6 RA 路由处置 |
| [运维笔记](./operations-notes.md) | Flux、Longhorn、Cilium、Lima、SMB、Multus、F50 与节点升级排障 |
| [运维实用技巧](./useful-trick.md) | CNPG 临时备份与 Envoy Gateway 控制台调试 |
| [路由器配置](./router/README.md) | OpenWrt、BGP、VLAN、mDNS 与集群对接 |
| [尸检报告](../postmortems/README.md) | 根因不显然、会复发、护栏落不进代码的事故，按症状检索 |

## 运维手册

| 文档 | 用途 |
| --- | --- |
| [集群冷启动与 Flux 引导](./bootstrap.md) | `task init-crd` / `task init` 引导与常用同步命令 |
| [密钥管理](./secrets.md) | SOPS、Bitwarden Secrets Manager、ESO 约束与密钥轮换 |
| [Kopiur 备份与恢复](./kopiur.md) | PVC 本地每小时与云端每日副本、故障切换恢复与控制台入口 |
| [CrowdSec 运维](./crowdsec.md) | CrowdSec LAPI、VPS agent、firewall bouncer 与 AppSec 排障 |
| [VPS IP 变更清单](./vps-ip-change.md) | VPS 地址变化后的跨仓与外部检查清单 |

## 组件专题（位于对应声明目录）

| 文档 | 用途 |
| --- | --- |
| [Cilium 网络与 BGP](../k8s/infra/common/kube-system/cilium/README.md) | Cilium 关键参数取舍与 eBGP 对等入口 |
| [Multus 附加网络](../k8s/infra/common/network/multus/networks/README.md) | IPv6 直连、IoT / HomeKit 附加网络与 EUI-64 防火墙规则 |
| [Tailscale Operator](../k8s/infra/common/network/tailscale/README.md) | `ts-router` / `ts-node-vps` 代理与跨组件联动 |
| [CloudNativePG](../k8s/infra/common/database/cloudnative-pg/README.md) | CNPG 目录分工与 `barman-cloud` 备份恢复流程 |

## 历史与草案

| 文档 | 状态 |
| --- | --- |
| [Talos](./talos.md) | 历史记录 |
| [Talos 迁移分析](./draft/talos-migration-analysis.md) | 历史调研（已搁置） |
| [ServiceMonitor 排查报告](./draft/servicemonitor.md) | 历史快照 |
| [Cloudflare Tunnel 与公网直连切换](./cftunnel与直接公网切换.md) | 历史迁移记录 |

## 维护规则

- 新增长期有效文档时，优先把入口加到本索引；跨项目通用的技术笔记与踩坑沉淀到个人知识 wiki，不留在仓库
- 临时排查结论不直接堆进 README；先写入对应服务文档的故障模式或排障小节，只有根因不显然、会复发且护栏落不进代码时才写 postmortem
- 涉及公网域名、公网 IP、系统或 SSH 登录用户名、绝对路径、密钥路径与私有服务 URL 时使用占位符；公开 GitHub 仓库链接不需要脱敏
- 涉及直接删除资源、绕过 GitOps 或 bootstrap 例外命令时，必须在文档中标明适用场景和风险
- 目录结构或组件状态变化时，同步更新根 `AGENTS.md` 的布局、`docs/ARCHITECTURE.md` 与本索引
