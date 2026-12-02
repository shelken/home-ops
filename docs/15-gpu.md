# GPU

> PVE 虚拟化环境下的显卡驱动补丁、vGPU 分配与直通记录

## NVIDIA vGPU

参考资料：

- [vGPU 驱动安装与补丁教程](https://gitlab.com/polloloco/vgpu-proxmox)
- [自建 fastapi-dls 授权许可服务](https://git.collinwebdesigns.de/oscar.krause/fastapi-dls)
- [fastapi-dls Docker Hub 镜像](https://hub.docker.com/r/collinwebdesigns/fastapi-dls)
- [vGPU 驱动网盘资源（佛西网盘）](https://alist.homelabproject.cc/foxipan/vGPU/16.8)
- [英伟达官方驱动归档](https://www.nvidia.com/en-us/drivers/)

### PVE 宿主机准备

按教程在 PVE 宿主机安装打过补丁的 vGPU 驱动、解锁消费级显卡，并覆盖使用的 profile

- 17.0 起 Pascal 架构除打补丁外，还需用 16.x 的 `vgpuConfig.xml` 替换 17.x 的同名文件
- 实测 17.6 与 16.8 稳定运行

```bash
export VGPU_DRIVER_VERSION="<VGPU_DRIVER_VERSION>"
./NVIDIA-Linux-x86_64-${VGPU_DRIVER_VERSION}-vgpu-kvm.run --apply-patch ~/vgpu-proxmox/${VGPU_DRIVER_VERSION}.patch
./NVIDIA-Linux-x86_64-${VGPU_DRIVER_VERSION}-vgpu-kvm-custom.run --dkms -m=kernel
```

PVE 宿主机 `/etc/vgpu_unlock/profile_override.toml` 覆盖配置示例：

```toml
[profile.nvidia-49]
num_displays = 1
display_width = 1920
display_height = 1080
max_pixels = 2073600
cuda_enabled = 1
frl_enabled = 1
framebuffer = 0xEC000000
framebuffer_reservation = 0x14000000
```

### Guest VM 与授权激活

- 虚拟机内 vGPU guest 驱动、固定内核原因、授权令牌与 `nvidia` 容器运行时均由 nix-config 声明，见 `modules/features/homelab/k3s-nvidia-vgpu/README.md`
- 授权服务 `fastapi-dls` 运行在宿主机 `sakamoto`（服务名 `nvidia-dls`，见 nix-config `hosts/sakamoto/apps/compose.yaml`），client token 由节点 sops 部署并启用 `nvidia-gridd`
- 在 VM 中验证授权与硬解：

```bash
sudo nvidia-smi -q | grep -i lic
ffmpeg -hwaccel cuda -i <TEST_VIDEO>.mp4 -f null -
```

### 踩坑结论

- **笔记本架构 NVIDIA GPU 直通 VM**：Ubuntu 24.04 / 24.10 与驱动 535 / 550 / 570 均失败（`no device found`），怀疑与 romfile 或厂商限制有关
- **LXC 跑 k3s**：兼容性问题过多，已放弃，统一使用完整 VM

## Intel 核显

在 PVE 将核显直通给 VM 后，VM 内固件与驱动由 nix-config `hosts/k8s/homelab-1/default.nix` 声明。验证方式：

```bash
ls -la /dev/dri   # 确认存在 renderD128
lspci -nnk | grep -B5 i915
```

## 集群侧设备插件与节点标签

- 节点标签（`nvidia.com/gpu.present`、`intel.feature.node.kubernetes.io/gpu`）由 nix-config `hosts/k8s/homelab-1/default.nix` 的 `shelken.k3s.nodeLabels` 声明，无需手动 `kubectl label`
- NVIDIA 设备插件：[`k8s/infra/common/kube-system/nvidia-device-plugin/app/helmrelease.yaml`](../k8s/infra/common/kube-system/nvidia-device-plugin/app/helmrelease.yaml)（`runtimeClassName: nvidia`，开启 timeSlicing `replicas: 6`）
- Intel GPU 插件：[`k8s/infra/common/kube-system/intel-device-plugin-operator/gpu/helmrelease.yaml`](../k8s/infra/common/kube-system/intel-device-plugin-operator/gpu/helmrelease.yaml)（`nodeFeatureRule: false`，依赖节点声明标签，`sharedDevNum: 99`）
