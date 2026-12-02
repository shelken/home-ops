# 中兴 F50 随身 Wi-Fi 运维笔记

## 硬件与电源插拔顺序

- 先连接网线，再插入电源线，不要同时插入（同时插容易无法正常握手上线）

## 集群侧运维入口

- 自动断网重连与告警联动：`k8s/infra/common/network/internal/zte-mifi-healer/`
- 常用命令行任务（见 [`.taskfile/zte.yaml`](../.taskfile/zte.yaml)）：
  - `task zte:status`：查看当前网络与流量状态
  - `task zte:reconnect`：手动触发断线重连
