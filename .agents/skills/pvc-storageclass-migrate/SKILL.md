---
name: pvc-storageclass-migrate
description: 跨 StorageClass 无损迁移 PVC 或原地调整 PVC 容量时使用（含 Longhorn 换副本类、跨 CSI 迁移、Kopiur 卷切换）。
---

# PVC 迁移 StorageClass

## 选路

- 已接 `components/kopiur/backup`：`task kopiur:trigger APP=<app> NAMESPACE=<ns>` → 停写删旧 PVC → 改 Git 的 `KOPIUR_STORAGECLASS` 恢复，无需 `korb`。
- 未接 Kopiur：走 `task k8s:pvc-migrate`（封装 `korb`，原地换 StorageClass / 缩容）。

## 核心命令

```bash
# 1. 停调谐与写入（操作前确认无 Pod 挂载）
flux suspend ks <ks> -n <ns> --context home
kubectl --context home -n <ns> scale deploy|sts <name> --replicas=0

# 2. 原地迁移（同命名空间换 SC；需缩容时加 SIZE=<size> -- --force）
mise exec -- task k8s:pvc-migrate NS=<ns> PVC=<pvc> SC=<target-sc> [SIZE=<size> -- --force]

# 3. 同步 Git 声明后再恢复
flux resume ks <ks> -n <ns> --context home
```

## 易错点

- **走 task 别裸跑 `korb`**：本仓 kubeconfig 无默认 `current-context`，且 `korb` 须显式传 `--new-pvc-namespace` 与 `--strategy copy-twice-name`（`task k8s:pvc-migrate` 已封装）；缩容须传 `-- --force`，否则 `korb` 校验 `Destination PVC is smaller than source` 会直接中止。
- **Grafana CR 用全名**：短名 `grafana` 会被 ESO 抢占，暂停/恢复须写 `grafanas.grafana.integreatly.org`（`spec.suspend: true/false`）。
- **StatefulSet 换完须删 STS**：`korb` 迁完 PVC 后删一次旧 `StatefulSet`（不删 PVC）再恢复 Flux，否则 Helm upgrade 报 `volumeClaimTemplates` 不可变。
- **先合 Git 再 `flux resume`**：目标 `storageClassName`（及改动的 `size`）合入 `main` 后再恢复 Flux，避免控制器按旧声明覆写报错。
- **拷两遍耗时**：`copy-twice-name` 会经临时 PVC 拷两遍数据；需要时传 `-- --copyTimeout 30m`，默认不加 `--debug` 避免小文件 rsync 日志刷屏。

## 验证后清理核查

业务正常后执行三项核查，有残留再清理（切勿在业务未验证前删除）：
- `kubectl --context home -n <ns> get pvc,job`：确认无 `*-copy-*`、`korb-job-*` 或异常残留的 Kopiur 临时暂存/恢复 PVC（保留长期 Kopia cache PVC）。
- `kubectl --context home get pv`：确认无多余 `Released` 孤儿 PV。
- `flux get ks -n <ns> --context home`：确认 `SUSPENDED=False` 且 `READY=True`（Grafana 同步确认 CR `spec.suspend=false`）。
