# go-task 的 task 级 env 未覆盖外层 KUBECONFIG，导致 edge 引导误打到 home

**日期**: 2026-12-07
**症状关键词**: `task init CLUSTER=edge` 误操作主集群、`go-task` `env:` 不覆盖外层环境变量、`KUBECONFIG` 冒号拼接命中默认 `current-context`、`helmfile` 覆盖错误集群
**影响**: 执行 `edge` 集群冷启动引导时，`secret:bootstrap` 与 `helmfile sync` 实际命中 `home` 主集群，触发底座与有状态工作负载大面积重建及数据恢复

详细修复提交见 `ca0a78fc3`、`cfcf27e5c`、`d073161f4`

## 症状

在 `mise.toml` 导出多文件拼接 `KUBECONFIG` 的仓库目录中执行 `task init CLUSTER=edge`，虽然任务内声明了：

```yaml
env:
  KUBECONFIG: "{{.KUBECONFIG_FILE}}"
```

但实际运行的 `kubectl` 与 `helmfile` 仍读到外层导出的多文件 `KUBECONFIG`，并在未指定 `--context` / `--kube-context` 时命中排在第一位的默认 `current-context: home`

## 根因

- 实际约束：`go-task` 的优先级是「外层 shell 已导出环境变量 > task 级 `env:`」。当 `mise` 已在外层导出 `KUBECONFIG` 时，task 级 `env: KUBECONFIG` 会被静默忽略，不产生任何报错或警告
- 错误假设：以为在 task 里写 `env: KUBECONFIG: "{{.KUBECONFIG_FILE}}"` 会像 shell 行内赋值一样覆盖外层环境变量，从而把子命令隔离到单一集群
- 缺失检查点：kubeconfig 保留了默认 `current-context: home`，且任务内 `kubectl`、`helmfile` 未强制传递 `--context` / `--kube-context`，导致一旦 `KUBECONFIG` 覆盖失效就静默滑落到主集群

## 修复

- 在 `Taskfile.yaml` 与 `.taskfile/secret.yaml` 中移除 task 级 `env: KUBECONFIG`，改为命令行显式传入 `--kubeconfig` / 行内 `KUBECONFIG=...` 与 `--context` / `--kube-context` 双校验（`ca0a78fc3`）
- 清除全仓所有 `CLUSTER` 的 `default "home"` 兜底，统一改为 `requires.vars: ["CLUSTER"]`（`cfcf27e5c`）
- `.taskfile/k8s.yaml` 的 `k8s:kubeconfig` 生成文件时删除 `current-context`，全仓 task 与脚本均显式指定 `--context`（`d073161f4`）

## 护栏

- 规范落地：[CODING_STANDARDS.md](../CODING_STANDARDS.md)「Taskfile 与脚本」与 [.taskfile/AGENTS.md](../.taskfile/AGENTS.md) 检查清单，强制要求 fail-fast、禁止关键变量默认滑落、禁止靠 task 级 `env:` 覆盖外层导出变量、强制显式 `--context`
- 运行时默认拒绝：根 [AGENTS.md](../AGENTS.md) 与 `.taskfile/k8s.yaml` 约束 kubeconfig 不设 `current-context`，裸跑 `kubectl` / `flux` / `helm` 直接拒绝连接
- 改动或新增 Taskfile 后核查是否残留 task 级 `env: KUBECONFIG` 或默认滑落：
  ```bash
  grep -rn 'default "home"\|KUBECONFIG:' Taskfile.yaml .taskfile/
  ```
