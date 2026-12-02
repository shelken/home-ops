# Lima 虚拟机宿主机配置

k8s 节点的 Lima 实例配置由 nix-config 声明并生成（`system.build.limaYaml`），更新步骤见 nix-config 的 `hosts/k8s/README.md`，决策见 [ADR-0011](adr/0011-k8s-nodes-declared-in-nix-config.md)。以下记录 macOS 宿主机侧的准备与注意事项

## 桥接网络配置

桥接网卡走 Lima 非托管模式：宿主用 launchd 常驻 `socket_vmnet`，Lima 配置只写 socket 路径与固定 MAC，不再手工编译 `socket_vmnet` 或安装 Lima sudoers。详见 nix-config 的 [`hosts/k8s/README.md`](https://github.com/shelken/nix-config/blob/main/hosts/k8s/README.md) 与 [`modules/features/homelab/socket-vmnet/README.md`](https://github.com/shelken/nix-config/blob/main/modules/features/homelab/socket-vmnet/README.md)

固定 MAC 地址以保证节点内按 MAC 命名网卡、路由器按 MAC 做 DHCP 保留

## 数据盘配置（仅控制面宿主 `sakamoto`）

控制面宿主将 `~/.lima/_disks` 软链接到外置 SSD（`yuuko` 不配置外置数据盘，见 nix-config `hosts/k8s/README.md`）：

```bash
rm -rf ~/.lima/_disks
mkdir -p /Volumes/<USER_DATA>/k8s/lima/_disks && ln -s /Volumes/<USER_DATA>/k8s/lima/_disks ~/.lima/_disks
limactl disk create longhorn --size 1024G
```

声明 `additionalDisks` 时 `format: false` 不可省略：否则 Lima 会把脏盘误判为未初始化盘并执行 `mkfs`，覆盖 Longhorn 数据（被覆盖后的恢复步骤见 [运维笔记](operations-notes.md#diskfilesystemchanged-后重新纳入磁盘)）

## 网络与磁盘变更注意

- 节点网络（接口命名、寻址、VLAN、DNS）由 nix-config 的 `hosts/k8s/common.nix` 声明，不在节点上手改
- 改完用 `ip -br a`、`ip route`、`networkctl status` 核对，`limactl list` 显示 Running 不代表 guest 网络就绪
- 用 `ip -d link` 区分接口名与 altname：`enp0s1` 可能只是 `eth0` 的 altname，看到 `renamed from` 不要直接判定接口改名
- 离线挂载 guest 磁盘前必须先停 VM，运行中挂载会造成 ext4 损坏
- 单控制面场景下，未定位根因前不得重启宿主机，重启会打断取证并延长中断
