# 文档索引

本目录记录 home-ops 的架构、部署、网络、存储、运维和历史设计。公开文档采用半公开运维版：隐藏公网域名、公网 IP、系统/SSH 登录用户名、密钥路径和私有服务 URL；保留公开 GitHub 仓库链接、内网网段、节点名、设备名和架构关系，方便排障

## 核心入口

| 文档 | 用途 |
|------|------|
| [架构总览](./ARCHITECTURE.md) | 物理部署、网络入口、服务分布、监控采集和备份链路 |
| [网络清单](./network-inventory.md) | LoadBalancer、Multus 和固定服务地址清单 |
| [DNS 配置与排障](./dns-settings.md) | 节点 DNS、systemd-resolved 与 IPv6 RA 路由处置 |
| [运维实用技巧](./useful-trick.md) | 常用运维命令、CNPG 快速诊断与 Envoy Gateway 调试 |
| [运维笔记](./operations-notes.md) | Flux、Cilium、Multus、SMB 等常见排障入口 |
| [路由器配置](./router/README.md) | OpenWrt、BGP、VLAN、mDNS 相关配置 |
| [尸检报告](../postmortems/README.md) | 根因不显然、会复发、护栏落不进代码的事故，按症状检索 |

## 部署与基础设施

| 文档 | 用途 |
|------|------|
| [Proxmox 创建虚拟机](./1-proxmox创建虚拟机.md) | GPU worker 虚拟机的 PVE 侧设置 |
| [部署 k3s](./2-部署k3s.md) | 节点部署入口与节点移除 |
| [Flux GitOps](./3-flux-cicd.md) | Flux 引导、密钥和同步说明 |
| [Cilium](./5-cni-cilium.md) | Cilium 分步引导与 `ipam.mode` 约束 |
| [密钥管理](./6-secrets.md) | SOPS、External Secrets 和 bootstrap secret |
| [Renovate](./7-renovate.md) | 镜像和依赖升级自动化 |
| [升级](./8-upgrade.md) | 集群升级相关记录 |
| [Lima on Mac Mini](./9-lima-with-m4-mac-mini.md) | Lima VM 配置与磁盘记录 |

## 存储、备份与服务

| 文档 | 用途 |
|------|------|
| [OpenEBS HostPath](./10-openebs-hostpath.md) | OpenEBS HostPath 本地存储路径与配置入口 |
| [Kopiur](./11-kopiur.md) | PVC 双仓库备份（本地每小时、云端每日）与声明式恢复 |
| [Tailscale](./12-tailscale.md) | Tailscale operator 和代理记录 |
| [RustFS](./13-rustfs.md) | S3 存储和访问策略记录 |
| [网络](./14-network.md) | IPv6、node-ip 等网络记录 |
| [GPU](./15-gpu.md) | GPU 驱动、插件和直通记录 |
| [重建后检查](./16-重建后检查.md) | 节点重建后的自动化验证与检查项 |
| [CrowdSec](./18-crowdsec.md) | CrowdSec LAPI、VPS agent、bouncer 和 AppSec 运维 |
| [VPS IP 变更](./19-vps-ip-change.md) | VPS 地址变化后的处理清单 |
| [Lima 群晖数据恢复](./20-lima-synology-recovery.md) | 黑群晖坏盘经 Lima 直通后只读挂载恢复数据 |
| [中兴 F50 笔记](./21-f50-notes.md) | 电源与网线插拔顺序 |

## 历史和草案

| 文档 | 状态 |
|------|------|
| [跨地域节点互联](./17-add-remote-node.md) | 历史方案：异地节点经 ZeroTier 与 BGP 互联，节点已迁回内网 |
| [TVBox 旁路由配置](./22-tvbox-bypass-router.md) | 历史记录：电视盒子刷 ImmortalWrt 做旁路由，现已换成 nix-config 声明的 NixOS |
| [TVBox 旁路由运行 dae](./23-daed-on-tvbox.md) | 历史记录：daed 内核 BTF、Hysteria2 兼容、DNS 与路由经验 |
| [Talos](./talos.md) | 草案/调研 |
| [Talos 迁移分析](./draft/talos-migration-analysis.md) | 草案/调研 |
| [ServiceMonitor 排查报告](./draft/servicemonitor.md) | 草案/历史排查 |
| [Cloudflare Tunnel 与公网直连切换](./cftunnel与直接公网切换.md) | 历史迁移记录 |

## 维护规则

- 新增长期有效文档时，优先把入口加到本索引
- 临时排查结论不直接堆进 README；先写入对应服务文档的故障模式或排障小节，只有根因不显然、会复发且护栏落不进代码时才写 postmortem
- 涉及公网域名、公网 IP、系统/SSH 登录用户名、密钥路径、私有服务 URL 时使用占位符；公开 GitHub 仓库链接不需要脱敏
- 涉及直接删除资源、绕过 GitOps 或 bootstrap 例外命令时，必须在文档中标明适用场景和风险
- 排障与分析时可读取并使用真实值，脱敏只约束写出的内容
- 目录结构或组件状态变化时，同步更新根 `AGENTS.md` 的布局、`docs/ARCHITECTURE.md` 与本索引
