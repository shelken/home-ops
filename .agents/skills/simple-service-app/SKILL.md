---
name: simple-service-app
description: 在 containers 仓库创建无后端轻量前端应用，并完成 home-ops GitOps 部署。Use when 用户要求创建简单应用、轻量前端服务、小工具、展示页、SPA、simple-service，或复制模板到 apps 并部署。
---

# Simple Service App

## 1. 适用边界

仅用于无后端、单一目的的前端应用（展示页、查询/转换/计算小工具、SPA）。若需求含后端 API、数据库、PVC、复杂认证或持久化状态，先提示超出 simple-service 范围，按常规 `k8s/apps/common/default/<app>` 服务处理。

## 2. 端到端流程

1. 在 `containers` 仓库复制模板至 `apps/simple-<service-name>/`（统一 `simple-` 前缀），清理模板残留与示例内容
2. 本地完成构建、容器冒烟测试与浏览器预览，等待用户确认后再清理预览容器并进入部署
3. 推送 `containers` 仓库，等待 GitHub Actions 构建镜像并获取真实 digest
4. 在 `home-ops` 添加部署清单，注册到 `k8s/apps/common/default/simple-service/ks.yaml`，并确认 `k8s/apps/home/default/kustomization.yaml` 已启用 `../../common/default/simple-service`
5. 通过本地全量 schema 与规范校验，给出最终访问地址

## 3. `containers` 仓库创建与验证

模板使用 **Bun**（含 `bun.lock`，无 `package-lock.json`）。复制时跳过或清理可能存在的本地构建残留（`node_modules/`、`dist/`、`tsconfig.tsbuildinfo`）：

```bash
cp -r templates/simple-service apps/simple-<service-name>
rm -rf apps/simple-<service-name>/{node_modules,dist,tsconfig.tsbuildinfo}
```

必须同步更新：

- `docker-bake.hcl`：`APP` 改为 `simple-<service-name>`，`SOURCE` 改为 `https://github.com/shelken/containers`
- `package.json`：`name` 改为 `simple-<service-name>`
- `index.html`：更新 `<title>` 与 meta description
- `src/App.tsx`：替换为真实业务界面，清理全部模板示例数据
- `AGENTS.md`：删去模板初始化说明，仅留该服务的长期维护规则

本地构建、冒烟与预览（`docker:smoke` 内部已含 `docker:build`，无需重复构建）：

```bash
cd apps/simple-<service-name>
bun install --frozen-lockfile
bun run build
bun run docker:smoke

# 启动本地预览供用户确认（访问 http://127.0.0.1:18080）
docker rm -f simple-<service-name>-preview >/dev/null 2>&1 || true
docker run --rm -d --name simple-<service-name>-preview -p 18080:8080 simple-<service-name>:local
curl -fsS http://127.0.0.1:18080/healthz
```

用户确认后务必清理预览容器并推送：

```bash
docker rm -f simple-<service-name>-preview
```

推送 `containers` 后按刚推送的 commit SHA 获取 run ID，以非交互方式等待 CI 完成并获取镜像 digest：

```bash
sha=$(git rev-parse HEAD)
run_id=$(gh run list -R shelken/containers --commit "$sha" --json databaseId --jq '.[0].databaseId')
gh run watch "$run_id" -R shelken/containers --exit-status
mise exec -- crane digest ghcr.io/shelken/simple-<service-name>:<semver>
```

完成标准：CI 绿色通过，已拿到该 semver tag 对应的 `sha256:...` digest。

## 4. `home-ops` GitOps 部署

新增目录与文件：

```text
k8s/apps/common/default/simple-service/simple-<service-name>/
├── kustomization.yaml
└── helmrelease.yaml
```

并在 `k8s/apps/common/default/simple-service/ks.yaml` 注册对应的 Flux `Kustomization`（同时确认 `k8s/apps/home/default/kustomization.yaml` 未注释 `../../common/default/simple-service`）。

### 清单必守约定

- **Kustomization（`ks.yaml`）**：显式声明 `retryInterval: 2m`、`wait: false`，顶部 `$schema` 注释与 `apiVersion` 匹配
- **HelmRelease**：
  - `chartRef` 指向 `{ kind: OCIRepository, name: app-template, namespace: flux-system }`
  - 显式声明 `install.remediation.retries: -1` 与 `upgrade: { cleanupOnFail: true, remediation: { retries: 3 } }`
  - 镜像固定为 `semver@sha256:<digest>`（不用 `rolling`；`ghcr.io/shelken/**` 已由 `.renovate/automerge.json5` 自动跟进小版本与 digest 更新）
  - 容器端口固定为模板 Nginx 的 `8080`
- **安全上下文**：`components/common` 不注入 securityContext，须在 `helmrelease.yaml` 显式声明 Pod 级（`runAsNonRoot: true`、`runAsUser/runAsGroup/fsGroup: 1000`、`fsGroupChangePolicy: OnRootMismatch`、`seccompProfile: { type: RuntimeDefault }`）与容器级（`allowPrivilegeEscalation: false`、`capabilities: { drop: ["ALL"] }`）
- **路由与域名分层**：公网暴露挂 `envoy-external`（`namespace: network`）并用 `simple-<service-name>.${MAIN_DOMAIN}`；仅内网访问挂 `envoy-internal` 并用 `simple-<service-name>.${INTERNAL_DOMAIN}`
- **Gatus 监控**：`gatus-sidecar` 启用了 `--auto-httproute`，挂到 `envoy-external` 的 `HTTPRoute` 会自动纳入监控；如需探测 `/healthz` 或排除监控，显式加 `gatus.home-operations.com/endpoint` 或 `gatus.home-operations.com/enabled: "false"`
- **精简与 Renovate 联动**：无后端、密钥或 PVC 需求时不建多余资源；若后续禁用应用，按 `CODING_STANDARDS.md` 同步更新 `.renovate/packageRules.json5` 的 `Disabled Packages`

## 5. 验证

```bash
task flux:validate-schemas
scripts/verify-ks-retry-interval.sh
python3 scripts/check-schema-versions.py
prek run --files <modified-files>
```

完成标准：以上四项检查全部通过，输出最终访问地址（`https://simple-<service-name>.${MAIN_DOMAIN}` 或 `${INTERNAL_DOMAIN}`）。
