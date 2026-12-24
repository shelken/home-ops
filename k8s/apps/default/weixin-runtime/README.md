# weixin-runtime

基于 `shelken/weixin-runtime` 部署的单副本微信桌面与 MCP 服务，当前通过 `node-type: remote` 调度至 `vps-oc-arm`，经 `envoy-internal`（`${INTERNAL_DOMAIN}`）单条 `HTTPRoute` 仅内网暴露（默认挂 Authelia extAuth，`/mcp` 与 `/skill` 经 Authelia `access_control.rules` bypass 保留 Bearer Token / 公开访问）。

## 已知局限（暂不处理）

- **使用 `s6-svscan` 与 `readOnlyRootFilesystem: false`**：上游基底镜像 `selkies/base` 使用 `s6-svscan` 监管桌面多进程会话（X11 / Openbox / Selkies / Pelorus / WeChat / `weixin-gateway`），运行期需写 `/etc/service/*/down` 与 `supervise`。为保持低成本对齐上游，当前保留该架构并放开 `readOnlyRootFilesystem: false`（靠 `runAsNonRoot`、`allowPrivilegeEscalation: false` 及网关鉴权收敛风险）。
- **`openebs-hostpath` 单机本地存储**：`vps-oc-arm` 不在 Longhorn 存储池内，PVC 绑定节点本地盘；迁移到其他节点时 `/config` 数据不会自动跟随，需手动同步或重新扫码登录。
- **远程节点 2 vCPU 争用与跨站带宽**：`vps-oc-arm` 与 `actions-runner`、`caddy-remote`、`envoy-remote`、`crowdsec-appsec-remote` 等共用 2 vCPU；CI 编译期间打开 Web 桌面软编码推流可能出现卡顿（平时不连桌面时几乎无带宽与编码开销）。因入口走 `envoy-internal`，打开 Web 桌面时视频流会经过家庭与 `vps-oc-arm` 之间的 WireGuard 隧道（已调低分辨率/帧率/码率缓解；如后续需要公网直连绕开 WG，可改为 `envoy-remote` + `${MAIN_DOMAIN}`）。
- **`/skill` probe 日志确认**：已核查 `shelken/weixin-runtime` 的 `gateway/src/` 源码，无逐请求访问日志（仅启动与异常错误日志），不会因 probe 刷屏。
- **`kernel.yama.ptrace_scope`**：镜像通过 `libptracer_any.so` 应对 `ptrace_scope = 1`，部署时默认不添加 `CAP_SYS_PTRACE`；若上线后 `wx init` 无法提取密钥，需核查宿主内核参数是否 `>= 2`。
- **上游功能边界**：单副本无高可用；无新消息主动推送（依赖轮询）；Linux 微信 4.1 V2 `.dat` 图片暂不支持直接解密（需通过 `ui_*` 截图）；冷分片密钥需先点开聊天再 `wx_init`。更多暂缓项见上游 fork 的 Issue #1。

## 快速回移内网节点

在 `app/helmrelease.yaml` 中调整 2 处即可切回内网节点（参考 `docs/ARCHITECTURE.md`）：

1. 删除或修改 `defaultPodOptions.nodeSelector` 与 `defaultPodOptions.tolerations`（`node-type: remote`）。
2. 按目标节点调整 `persistence.config.storageClass`（例如回移到 `homelab-1` 时可选 `longhorn`；回移到 `yuuko-k8s` 时保留 `openebs-hostpath`）。
