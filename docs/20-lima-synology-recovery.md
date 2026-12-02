# 群晖磁盘恢复流程

通过 macOS 上的 Lima VM（VZ 驱动 `blockDevices`）直通外接物理盘，只读挂载并恢复黑群晖坏盘上的 md RAID / LVM / btrfs（或 ext4）数据

## 前置条件

- `Lima >= v2.2.0`（支持 `blockDevices` 块设备直通），通过 `limactl version` 确认
- 若本地 brew 版本低于 v2.2.0，才需用 [`scripts/lima-switch.sh`](../scripts/lima-switch.sh) 临时切到 CI 构建（把 CI 产物复制到 Homebrew Cellar 新 keg 并切换软链，恢复完执行 `lima-switch revert`；注意脚本内硬编码回退版本，高版本 brew 勿直接 revert）
- VM 模板见 [`lima/recovery.yaml`](../lima/recovery.yaml)（已固定镜像版本与 digest 并通过 `provision` 自动安装 `mdadm`、`lvm2`、`btrfs-progs`、`rsync`、`smartmontools`）

## 关键踩坑

### 镜像使用固定版本与 digest

不带 `digest` 的滚动镜像链接每次启动都会校验上游并重新下载；模板中应固定到具体 release 目录与 `sha256` digest

### `blockDevices` 需要 sudoers

`blockDevices` 依赖 `sudo-open-block-device` helper 以 root 打开块设备 fd 传给非 root 的 VM 进程。需更新 `/etc/sudoers.d/lima`：

```bash
limactl sudoers | sudo tee /etc/sudoers.d/lima
```

注意：`sudo tee` 会覆写整份 `/etc/sudoers.d/lima`（保留 `limactl sudoers` 输出的标准网络与块设备规则，但会覆盖手工追加的自定义条目）

### 单盘 inactive spare 无法 `mdadm --assemble`

群晖 SHR-1 缺盘后，mdadm 常把剩余盘标记为 spare（`(S)`）且 `Array State: .`，`mdadm --assemble --force` 会直接报 `No suitable drives found` 拒绝组装

解法：绕过 mdadm，读取 `Data Offset`（单位 sector，1 sector = 512 bytes），用 `losetup --read-only --offset` 直读底层文件系统或 LVM：

```bash
sudo mdadm --examine /dev/vdb3 | grep -E "Raid Level|Raid Devices|Data Offset|Device Role|Array State"
sudo losetup --find --show --read-only --offset $((2048*512)) /dev/vdb3
sudo pvscan          # 单盘 SHR 常不套 LVM，直接是 btrfs/ext4
sudo blkid /dev/loop0
```

### 文件权限

挂载后文件属主为群晖数字 UID（如 `1026`），需用 `sudo` 读取；`rsync` 到 macOS 时按需加 `--no-owner --no-group`

## 操作步骤

1. 插入外接磁盘并确认物理设备号：

   ```bash
   diskutil list external physical
   ```

2. 复制模板并替换 `blockDevices` 下的 `/dev/diskX`：

   ```bash
   cp lima/recovery.yaml /tmp/recovery.yaml
   vim /tmp/recovery.yaml
   ```

3. 启动 VM 并确认磁盘已透传（群晖数据分区通常为 `vdb3`，前两个为系统分区）：

   ```bash
   limactl start /tmp/recovery.yaml --name=recovery
   limactl shell recovery
   lsblk -o NAME,SIZE,TYPE,FSTYPE,LABEL,MOUNTPOINT
   ```

4. 检查元数据并用 `losetup` 只读映射后只读挂载：

   ```bash
   sudo mdadm --examine /dev/vdb3 | grep -E "Raid Level|Raid Devices|Data Offset|Device Role|Array State"
   sudo losetup --find --show --read-only --offset $((<DATA_OFFSET>*512)) /dev/vdb3
   sudo blkid /dev/loop0
   sudo mkdir -p /mnt/raid

   # btrfs
   sudo mount -t btrfs -o ro /dev/loop0 /mnt/raid
   # 或 ext4
   # sudo mount -t ext4 -o ro,noload /dev/loop0 /mnt/raid
   ```

5. 在 macOS 端通过 `rsync` 拉取数据（先 dry-run 验证）：

   ```bash
   # dry-run
   rsync -avhn --itemize-changes --protect-args \
     --exclude='*/@eaDir/' \
     --exclude='*/#recycle/' \
     -e 'ssh -p 60124' \
     localhost:/mnt/raid/<path> <local-target>

   # 实际复制
   rsync -avhP --info=progress2 --protect-args \
     --exclude='*/@eaDir/' \
     --exclude='*/#recycle/' \
     -e 'ssh -p 60124' \
     localhost:/mnt/raid/<path> <local-target>
   ```

## 只读恢复红线

禁止对故障盘执行以下任何写入操作：

- `mdadm --create`（覆盖阵列元数据）
- `fsck -y` / `btrfs check --repair`
- 不带 `-o ro` 的读写挂载

## 恢复后清理

```bash
limactl stop recovery
limactl rm recovery
diskutil eject /dev/diskX
```
