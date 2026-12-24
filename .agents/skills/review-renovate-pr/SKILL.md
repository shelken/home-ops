---
name: review-renovate-pr
description: 审核 home-ops 的 Renovate 依赖升级 PR，逐个提炼亮点、破坏更新、配置影响与合并结论。Use when 审核或逐个过 Renovate PR，或判断某个依赖升级能否合并。
---

# Review Renovate PR

仅适用于 **Renovate 发起的依赖升级 PR**（镜像 / chart / operator / action）；功能、架构或新增服务类 PR 不使用本技能。

默认**逐个 PR 处理**：输出当前 PR 的可执行结论后，等用户决定（合并 / 暂缓 / 关闭）再看下一个；若用户要求一次看全部，按每个 PR 独立小节输出。

## 1. 取证顺序

先用 `gh` 读取 PR 完整上下文：

```bash
gh pr view <NUMBER> --json title,body,comments,files,statusCheckRollup
```

按以下顺序核对事实：

1. **PR 正文（body）**：确认升级对象（镜像 / chart / operator / action）、版本跨度与 Renovate 生成的 Release Notes 链接
2. **全部已存在的 PR 评论**：`Flate - Diff` 仅对目标分支为 `main` 且命中监听路径的 PR 运行，并按 `helmrelease` 与 `kustomization` 并发生成 sticky comment（先后顺序不固定，某类 diff 为空时不创建）。读取实际存在的全部评论核对渲染后 K8s 清单差异；若无评论，核对 `.github/workflows/flate.yaml` 的分支/路径触发条件与 diff 是否为空
3. **CI 检查（`statusCheckRollup`）**：核对 `Flate - Validate`（废弃 API + kubeconform schema）与 `Lint - Repository checks`（`$schema` 版本注释、`yamllint`、镜像端点探测）；注意两套 workflow 仅对 base 为 `main` 的 PR 触发，未触发时如实标为「未运行」，有失败时查明根因
4. **上游说明（仅在 PR 信息不足时补查）**：按 release notes → changelog → tag compare 摘要顺序查，停在发布与升级说明，不深入分析上游源码
5. **当前仓库配置**：对照实际引用位置判断是否需要同步改配置

## 2. 仓库检查范围与必检项

对照受影响路径：`k8s/apps/`（含 `default/` 与各基建命名空间）、`k8s/components/`、`k8s/clusters/common/repos/`（共享 `app-template.yaml` 影响面极大）、`k8s/clusters/home/`、`bootstrap/`、`.github/workflows/`、`.renovate/packageRules.json5`；重点资源包括 `OCIRepository`、`HelmRelease`、`Kustomization`、`ExternalSecret`、`HTTPRoute` 与 `SecurityPolicy`。

按维度检查：

- **已禁用服务**：若对应服务已在 `kustomization.yaml` 注释停用，核对 `.renovaterc.json5` 的 `ignorePaths`（由 `scripts/check-renovate.py` 校验）与 `.renovate/automerge.json5`（避免已禁用包继续触发 PR 或自动合并），直接给出关闭 PR 与补禁用建议
- **配置与 API**：字段改名、默认值变化、废弃字段删除、新增必填项、CRD / `apiVersion` 变更（及 `$schema` 注释是否同步）、`OCIRepository` 是否同时固定 `tag` + `digest`、容器镜像是否固定 `semver@digest`
- **权限与安全**：新增权限、root / privileged / capabilities、容器用户或 `readOnlyRootFilesystem` 变化；本项目遵循最小权限，凡涉及权限提升或安全敏感项必须单独指出并核对官方文档或发布日志来源
- **存储与状态**：数据迁移、schema 升级、卷路径变更、不可逆升级（如数据库大版本、Longhorn 不可降级）与备份回滚限制
- **网络与入口**：Service 端口、健康检查路径、Envoy Gateway / `HTTPRoute`、TLS / Authelia / header 行为
- **依赖顺序**：基础层命名空间（如 `kube-system`、`cert-manager`、`external-secrets`、`network`、`security`）变更影响全局，确认子级 `dependsOn` 及 CRD 升级步骤

完成标准：已核查 PR body、全部 Flate Diff 评论、CI 状态与仓库实际配置文件，每条影响结论均附精确代码路径与行号。

## 3. 输出模板

仅输出结论与依据，无寒暄、不搬运大段 release note、无依据不猜测、不替用户执行合并。无问题时明确写「无」。

```markdown
## PR `<#编号 标题>`

- **CI 状态**：通过 / 失败（具体失败项与原因） / 未运行（说明未命中分支或路径条件）
- **亮点更新**
  - ...（仅列与本集群相关的亮点，无则写「无」）
- **破坏更新**
  - ...（无则写「无」）
- **当前配置关联**
  - `path#Lx-Ly`：...
- **需要变更**
  - 无（或逐条写 `path#Lx-Ly`：需要调整的具体内容）
- **结论**：**可直接合并** / **先改配置再合并** / **建议跳过 / 暂缓** / **建议关闭 PR**
```
