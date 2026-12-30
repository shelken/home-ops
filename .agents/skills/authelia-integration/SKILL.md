---
name: authelia-integration
description: 在 home-ops 中为 apps 或 infra 服务接入 Authelia。Use when 服务无原生 SSO 需网关 extAuth、服务支持声明式 OIDC、或将已有 components/authelia 迁移到应用原生 OIDC。
---

# Authelia 接入 SOP

## 1. 分流与前置读取

按服务能力只选一条路径：

```text
服务需要认证
├─ 不支持声明式 OIDC → A. 网关 extAuth（components/authelia）
├─ 支持声明式 OIDC，当前无 extAuth → B. 全新原生 OIDC
└─ 支持声明式 OIDC，当前已有 extAuth → C. 迁移到原生 OIDC
```

声明式 OIDC 指 client ID、client secret、issuer、callback 等可由环境变量或受 Git 管理的配置注入，重启后自动复现。

开始前读取：

- `docs/ARCHITECTURE.md`（Flux 部署链路）与 `docs/network/dns.md#内部域契约`（域名分层）
- `.agents/skills/secrets/SKILL.md`（ESO / Bitwarden Secrets Manager 约束与 1Password 鉴权）
- `.taskfile/secret.yaml`（现有密钥 task）
- `k8s/apps/security/authelia/app/configuration.yaml`（参考同协议 client 与 `claims_policies`）
- 目标服务的 `ks.yaml`、HTTPRoute、ExternalSecret 与上游认证文档

## A. 网关 extAuth（无原生 SSO）

1. 在目标 `ks.yaml` 的 `spec` 引入组件（单层 `k8s/apps/<namespace>/<app>/app` 相对路径统一为 4 层 `../../../../components/authelia`）：

   ```yaml
   components:
     - ../../../../components/authelia
   postBuild:
     substitute:
       APP: <app>
       # 仅当目标 HTTPRoute 名与 ${APP} 不同时补充
       # AUTHELIA_ROUTE: <route-name>
   ```

2. 检查 `k8s/apps/security/authelia/app/referencegrant.yaml`：若目标服务所在命名空间尚未在 `spec.from` 登记，必须同步追加，否则 Envoy Gateway 拒绝跨命名空间 `extAuth`
3. 同一域名下若部分路径需免 Authelia（如 API、MCP、文档或健康检查），**默认**保持单条 `HTTPRoute`，在 `configuration.yaml` 的 `access_control.rules` 为准确域名与准确路径补充最小 `policy: "bypass"`（参考 `qbittorrent`、`magpie-ui`、`weixin-runtime`）；除非 `access_control.rules` 无法表达，否则不要为绕开 Authelia 拆多条同域名 `HTTPRoute`
4. 单 `ks.yaml` 确实需要保护多条不同域名的 HTTPRoute 时，在 `spec.patches` 向 `/spec/targetRefs/-` 追加其余 Route。因 Flux `patches` 在 `postBuild.substitute` 之前执行，target 须按 `group: gateway.envoyproxy.io` + `kind: SecurityPolicy` 匹配（参考 `k8s/apps/observability/kube-prometheus-stack/ks.yaml`）
5. 若外部健康检查经过该 Route：优先复用 `configuration.yaml` 已放行的 `^/healthz.*$` / `^/ping.*$`；确未覆盖时，按步骤 3 补充最小 `access_control` bypass（注意 `*.${INTERNAL_DOMAIN}` 与 `*.${MAIN_DOMAIN}` 需分别匹配）

完成标准：离线 `flux build ks` 渲染结果包含目标 Route 对应的 `SecurityPolicy`，跨命名空间已放行，未认证业务请求被拦截且健康检查通过。

## B. 全新接入原生 OIDC

### 1. 调查上游协议

核对上游文档并记录：callback URI、scopes、`token_endpoint_auth_method`、PKCE、grant type、response type 及所需的 ID token claims（如 `groups` / `email` / `preferred_username`）。对照 `configuration.yaml` 中协议最接近的现有 client 核对字段。

完成标准：每个 Authelia client 字段均有上游文档或运行证据对应，特别是 `token_endpoint_auth_method`。

### 2. 注册 Authelia client

在 `k8s/apps/security/authelia/app/configuration.yaml` 的 `identity_providers.oidc.clients` 增加最小 client（按暴露范围选 `${INTERNAL_DOMAIN}` 或 `${MAIN_DOMAIN}`）：

```yaml
- client_id: "<app>"
  client_name: "<display-name>"
  client_secret: "" # 或模板注入：'{{ secret "/config/secret/<APP>_OAUTH_CLIENT_DIGEST" }}'
  public: false
  authorization_policy: "two_factor"
  pre_configured_consent_duration: 1y
  redirect_uris:
    - "https://<subdomain>.${INTERNAL_DOMAIN}/<callback>"
  scopes: ["openid", "profile", "email"]
  response_types: ["code"]
  grant_types: ["authorization_code"]
  token_endpoint_auth_method: "<method-required-by-app>"
```

若应用需要额外 ID token 字段或按 `admins` 组映射角色，引用或新增 `claims_policies`（参考 `configuration.yaml` 中的 `grafana`、`flux-operator`）。

### 3. 生成并写入 OIDC 密钥

BWS 凭据由 `.taskfile/scripts/with-bws.sh` 自动从 1Password 注入（无需预先导出 `BWS_ACCESS_TOKEN`）。敏感值只停留在 shell 与 BWS 中，禁止在工具输出、提交、日志或回复中暴露明文，仅使用 key 名校验（`task secret:keys secret="<bws-json-secret>"`）。

按目标模式二选一（两种模式均保证明文与 Argon2id digest 来自同一次生成）：

- **模式 1（推荐，BWS + ExternalSecret 模板注入）**：在 shell 生成随机明文与 Argon2id digest（有 Docker 用 Authelia 镜像，无 Docker 用 `nix run nixpkgs#libargon2` 按 `configuration.yaml` 注释参数生成），分别用 `task secret:set-key` 写入应用 BWS secret（明文）与 Authelia BWS secret（digest），并在 `k8s/apps/security/authelia/app/externalsecret.yaml` 映射该 digest key（参考 `grafana`、`flux-operator`）
- **模式 2（digest 直写 `configuration.yaml`）**：保留新 client 的 `client_secret: ""`（遵循文件 6/8 空格缩进），执行一次：
  ```bash
  task secret:init-authelia-oidc-client \
    secret="<bws-json-secret>" \
    key="<APP>_OIDC_CLIENT_SECRET" \
    client="<app>"
  ```
  该 task 仅接受空 `client_secret`，避免误轮换在线密钥。

应用另需 session/cookie 签名密钥时，在 shell 内用 `openssl rand -hex 64` 生成后直接经 `task secret:set-key` 写入并 `unset` 变量。

### 4. 注入应用配置

在应用 `ExternalSecret` 中仅映射实际消费的 key（遵循 `.agents/skills/secrets/SKILL.md` 的 `dataFrom.extract` + `target.template.data` 写法，一个 target Secret 只由一个 ExternalSecret 管理）。将非敏感项（issuer、client ID、callback URL、scopes、开关）写入 HelmRelease 或受 Git 管理的配置。

完成标准：Pod 环境中存在所需 key 名，Git 与渲染产物无明文 secret。

## C. 从网关 extAuth 迁移到原生 OIDC

完整执行 B，再清理旧 extAuth：

1. 从目标 `ks.yaml` 移除 `components/authelia`（及仅为它添加的 `AUTHELIA_ROUTE` / 多路由 patch）
2. 删除 `configuration.yaml` 中仅为该服务 extAuth 健康检查添加的 `access_control` bypass
3. 保留应用原生认证明确豁免的健康路径（注：同一应用下若另挂独立辅助 Route 如 `code-server` 且无原生 OIDC，可继续单独挂 `components/authelia`，同一 Route 只保留单层认证）
4. 用 `flux build ks` 确认旧 `SecurityPolicy` 已从渲染结果消失；部署后确认 Flux prune 已清除集群内旧对象

完成标准：业务请求直达应用原生 OIDC 登录流程，集群无该 Route 的旧 `SecurityPolicy`，健康检查通过。

## 2. 离线验证与顺序部署

提交前在仓库根目录执行（普通 `kustomize build` 不会展开 Flux `ks.yaml` 的 `components`，必须用 `flux build ks` 验证 `SecurityPolicy`）：

```bash
mise exec -- flux build ks <ks-name> -n <ks-ns> \
  --path ./k8s/<target-app-dir> \
  --kustomization-file ./k8s/<target-ks-file> \
  --dry-run | grep -E 'kind: (SecurityPolicy|HTTPRoute|ExternalSecret)'

task flux:validate-schemas
prek run --files <modified-files>
```

推送后按依赖顺序验证：

1. 先等待 `flux-system/apps` 与 `security/authelia` Ready，核查新 Pod 日志无 client 配置错误：
   ```bash
   mise exec -- kubectl -n security rollout status deploy/authelia
   mise exec -- kubectl -n security logs deploy/authelia --since=5m
   ```
2. 再等待目标子级 Kustomization、`ExternalSecret`、`HelmRelease` 与 Pod Ready
3. 核对 `SecurityPolicy` 状态（A 路径存在且 Accepted，B/C 路径不存在）并验证健康端点
4. 通过浏览器完成一次真实登录与退出，同步观察应用与 Authelia 日志；回调报 `client authentication failed` 时，对照双方日志核对 `token_endpoint_auth_method` 并以应用实际行为为准修正

## 官方参考

- [Authelia OpenID Connect clients](https://www.authelia.com/configuration/identity-providers/openid-connect/clients/)
- [Authelia 生成安全值](https://www.authelia.com/reference/guides/generating-secure-values/)
