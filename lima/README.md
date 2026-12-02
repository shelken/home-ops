# Lima VM 配置

本目录仅保留 `recovery.yaml`：单次恢复群晖磁盘数据的临时 VM 模板，使用块设备直通，需 `Lima >= v2.2.0`（完整步骤见 [`docs/20-lima-synology-recovery.md`](../docs/20-lima-synology-recovery.md)）

k8s 节点的 Lima 实例由 nix-config 声明，见 [ADR-0011](../docs/adr/0011-k8s-nodes-declared-in-nix-config.md)
