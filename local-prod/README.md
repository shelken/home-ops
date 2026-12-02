# local-prod 本地应急运行环境

用于临时把集群中有状态服务的数据所有权切到 Mac 本地（`checkout`），在断网或外出时用本机 Docker 容器离线运行；恢复连通后将本地数据全量镜像写回集群 PVC 并恢复工作负载（`checkin`）

术语与单写入端约束见 [CONTEXT.md](./CONTEXT.md)

## 可用服务

- [`cpa/`](./cpa/README.md)：`cli-proxy-api` 本地离线运行
