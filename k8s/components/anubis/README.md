# Anubis Component

本组件把各应用重复的 Anubis PoW 防护部署抽成独立 `HelmRelease`，镜像版本与具体资源定义以 [`helmrelease.yaml`](./helmrelease.yaml) 为准

## 接入方式

在应用目录的 `ks.yaml` 中添加 `components` 引用本目录，通过 `postBuild.substitute` 传入变量，并将应用 HTTPRoute 的后端指向 `${APP}-anubis`（端口 `:8923`）

| 变量 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `APP` | 是 | 无 | 应用名，生成 `${APP}-anubis` HelmRelease 与 Service |
| `ANUBIS_TARGET` | 是 | 无 | 上游后端地址（如 `http://<svc>:<port>`） |
| `ANUBIS_DIFFICULTY` | 否 | `4` | PoW 挑战难度 |
| `ANUBIS_MEM_LIMIT` | 否 | `256Mi` | 容器内存上限 |

全局 postBuild 变量由 Flux 自动注入：`ANUBIS_ED25519_PRIVATE_KEY_HEX`、`TIMEZONE`、`MAIN_DOMAIN`

## 策略取舍

本组件策略为官方默认策略加一条放行规则，见 [`helmrelease.yaml`](./helmrelease.yaml)

- 额外导入 `(data)/common/allow-api-like.yaml`：放行非 `GET`/`HEAD` 的 `/api/` 请求，避免移动端、CLI 或前端写请求被 PoW 挑战阻断
- 未导入 Gitea、Git、Docker Registry 等应用专用白名单，当前保护对象不需要这类规则
- 开启 `OG_PASSTHROUGH: "true"` 与 `OG_EXPIRY_TIME: 24h` 以支持链接预览，注意这会略微扩大绕过挑战的入口
- 不单独建 OCIRepository 与每应用 ExternalSecret：统一复用 `flux-system/app-template` 与 BWS `cluster-secrets` 全局替换
- 指标端口为 `:8924`（已开启 `serviceMonitor`），配置与密钥变更通过 `reloader.stakater.com/auto: "true"` 自动滚动

## 参考

- 上游默认策略：https://github.com/TecharoHQ/anubis/blob/main/data/meta/default-config.yaml
- 组件模式参考：https://github.com/bjw-s-labs/home-ops/tree/main/kubernetes/components/anubis
