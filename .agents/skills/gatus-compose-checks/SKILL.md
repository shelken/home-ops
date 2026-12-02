---
name: gatus-compose-checks
description: 对照 nix-config 声明的集群外服务（VPS / sakamoto）补齐或轻量化 Gatus outside 健康检查。Use when 对比集群外服务与 Gatus 覆盖率、增改 outside endpoints，或调整 Gatus 探测轻量化。
---

# Gatus 集群外服务健康检查

## 1. 执行流程

1. 读取现有 Gatus outside 配置与注册清单：
   - `k8s/infra/common/observability/gatus/app/resources/outside/*.yaml`
   - `k8s/infra/common/observability/gatus/app/kustomization.yaml`（`configMapGenerator`）
   - `k8s/infra/common/observability/gatus/app/helmrelease.yaml`（允许展开的 `env` 变量白名单）
2. 读取 nix-config 里的集群外服务声明：
   - **VPS**：`nix-config` 的 `hosts/vps/vps-cc/apps/`（NixOS `virtualisation.oci-containers` + systemd 模块，由 `default.nix` 导入单文件与子目录，非 Compose）
   - **sakamoto**：`nix-config` 的 `hosts/sakamoto/apps/compose.yaml`（Docker Compose）与同目录 `configs/`
3. 逐项比对声明服务、端口、Caddy 路由与服务健康接口，并把每个服务明确归类为：**已覆盖**、**新增/调整**、或**跳过（写明原因，如纯 UDP 服务）**
4. 从集群内 Running Pod 实测目标端点连通性与响应体大小，再编辑对应 outside YAML
5. 运行校验并汇报清单与实测结果

完成标准：nix-config 中每个声明服务均已归类，新增/修改的每个 endpoint 均经集群内实测并通过静态校验。

## 2. 探测方式选择表

Gatus 只负责探活（指标采集交给 Prometheus，避免抓 `/metrics`）。按服务类型从高到低选最轻量的探测方式：

| 服务 / 协议类型 | 优先探测方式 | 说明 |
| --- | --- | --- |
| 带显式健康接口的 HTTP 服务（含 Compose `healthcheck`） | `GET`/`HEAD` 健康路径（如 `/health`、`/health/ready`、`/ready`） | 优先 `HEAD`；响应体须轻量 |
| 自签 HTTPS 服务 | 同上，加 `client.insecure: true` | 部分服务对 `HEAD` 返回 `405` 时以状态码判活（参考 `sakamoto.yaml` `nvidia-dls`） |
| Docker socket proxy（当前仅 sakamoto） | `GET /_ping` | 响应极小且语义明确；VPS 已移除 `dockerproxy`，改由 Caddy `:2576` 提供静态 `homepage-labels` |
| Docker Registry / 镜像缓存 | `HEAD /v2/` | 改 `registry-mirror.yaml` 须与 nix-config `registries.yaml` 保持一一对应 |
| DNS 服务 | Gatus DNS 探针（实际域名查询） | 校验 `NOERROR` 与真实解析能力 |
| 无专用健康接口的 Web UI | `HEAD /` | 确认服务进程与路由存活 |
| 纯 TCP 代理或非 HTTP 端口 | TCP 连通性探测 | 校验端口可达 |
| 纯 UDP 入站服务（如 `hysteria2`） | **跳过**或改由远端上报 Gatus external/push | Gatus 支持 `udp://` 探针，但无连接 UDP 发包不能证明 Hysteria2 等协议握手健康 |

## 3. 集群内连通性实测

- 访问 VPS 服务通过 Tailscale proxy Service `ts-node-vps.network.svc`（声明见 `k8s/infra/common/network/tailscale/proxy/node-vps.yaml`）。注意：Tailscale 官方 Egress 契约要求在 `spec.ports` 显式列出全部端口；当前旧式 ProxyClass 虽仍可直连未登记端口（如 `5054`/`5244`/`51515`/`5444`/`5353`），但升级 operator 时存在行为变更风险，新增依赖端口时应优先登记或在汇报中标明风险
- 务必从集群内已有工具（`wget`/`nc`/`nslookup`）的 Running Pod 实测，以集群实际视角为准：

```bash
mise exec -- kubectl -n <ns> exec <pod> -- wget --spider -S -T 5 <url>
mise exec -- kubectl -n <ns> exec <pod> -- nc -zvw3 <host> <port>
mise exec -- kubectl -n <ns> exec <pod> -- nslookup -port=<port> <query-name> <dns-server>
```

确认：状态码符合预期、TCP 端口可达、DNS 返回 `NOERROR`、响应体轻量。

## 4. 编辑约束

- **新增文件必登记**：`outside/` 新增文件必须加入 `gatus/app/kustomization.yaml` 的 `configMapGenerator`（`gatus-outside`）才会挂载生效
- **变量展开边界**：`gatus/app/kustomization.yaml` 禁用了 Flux postBuild（`substitute: disabled`），`outside/*.yaml` 中的 `${MAIN_DOMAIN}`、`${INTERNAL_DOMAIN}`、`${ROUTER_IP}`、`${MAIN_VPS_IP}` 由 Gatus 进程读取自身环境变量展开，只能使用 `helmrelease.yaml` `env` 已注入的变量
- **YAML 锚点保护**：`vps.yaml`（`&common`）与 `sakamoto.yaml`（`&common-mirror`）的锚点挂在首条 endpoint，删除或停用首条时必须先把锚点迁到下一条
- **布局与脱敏**：沿用同组的 group、alert、`hide-hostname` 与 `hide-url` 风格；遵循 `AGENTS.md` 半公开运维版规则（隐藏公网域名、公网 IP、登录用户名、密钥与私有 URL，保留内网标识与节点/设备名）
- Gatus Deployment 已启用 `reloader.stakater.com/auto: "true"`，ConfigMap 变更后自动滚动生效

## 5. 验证与汇报

```bash
mise exec -- yamllint --config-file .yamllint k8s/infra/common/observability/gatus/app/resources/outside/
mise exec -- kustomize build k8s/infra/common/observability/gatus/app >/dev/null
prek run --files <modified-files>
# 改动 registry-mirror.yaml 时追加镜像端点一致性校验
python3 scripts/check-registry-mirror-probes.py
```

汇报须包含：新增/调整/跳过的完整服务归类表、每条选用的探测方式、集群内实测结果、未验证项与风险。
