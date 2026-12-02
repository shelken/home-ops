# Lima VM 配置

本目录仅保留 `recovery.yaml`：单次恢复群晖磁盘数据的临时 VM 模板，使用 VZ 块设备直通（`blockDevices`）

## 恢复前置与安全红线

- **版本与权限**：官方要求 `Lima >= 2.3`、`macOS >= 14`，需使用受保护的 `limactl` helper 并按目标设备生成 sudoers 规则：
  ```bash
  limactl sudoers --block-device=/dev/diskX | sudo tee /etc/sudoers.d/lima
  ```
- **启动方式**：先用 `diskutil list external physical` 确认设备号，复制 `recovery.yaml` 至 `/tmp/recovery.yaml` 替换 `blockDevices` 后启动
- **只读红线**：必须始终以 `-o ro` 只读挂载（ext4 用 `-o ro,noload`），**严禁**对故障盘执行 `mdadm --create`、`fsck -y`、`btrfs check --repair` 或读写挂载
- **恢复后清理**：依次执行 `limactl stop recovery`、`limactl rm recovery`、`diskutil eject /dev/diskX`

k8s 节点的 Lima 实例由 nix-config 声明，见 [ADR-0011](../docs/adr/0011-k8s-nodes-declared-in-nix-config.md)
