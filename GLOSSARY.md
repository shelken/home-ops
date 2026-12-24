# home-ops 领域术语

本文件定义 home-ops 中使用的领域术语

## Language

### 网络

**旁路由（Bypass router）**:
运行透明代理的那台电视盒子，是 K8s 节点与客户端的 IPv4 默认网关和 DNS 分流入口
_Avoid_: daed、dae、sing-box（这些是运行在旁路由上的程序，不是机器）

**源站（Upstream registry）**:
镜像原本所在的公开镜像仓库，例如 docker.io、ghcr.io、quay.io
_Avoid_: 上游镜像源、官方源

**镜像端点（Mirror endpoint）**:
为某个源站提供镜像拉取的替代地址，按顺序尝试，全部失败才回退到源站
_Avoid_: 镜像源、加速器、mirror

### 集群拓扑

**远程节点（Remote node）**:
部署在家庭局域网之外的云端主机，以工作节点身份接入主集群，默认隔离普通负载，仅承接显式调度的远程工作负载与远程入口
_Avoid_: edge 集群、独立边缘集群（指代单集群内的跨站工作节点时）

**远程入口（Remote ingress）**:
固定运行在远程节点上的公网接入层，使远程节点承接的服务直接响应公网请求而不绕回家庭宽带
_Avoid_: 第二套独立网关、edge 网关（在单集群架构下）

### 观测

**跨站目标（Cross-site target）**:
通过广域网隧道（WireGuard 或 Tailscale）被集群 Prometheus 抓取的外部节点，同时涵盖远程节点与集群外 VPS
_Avoid_: 远程节点（集群外 VPS 不是工作节点）
