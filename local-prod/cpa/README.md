# cli-proxy-api 本地离线运行

把集群里的 cpa 切到 Mac 本地 Docker 运行，外出无集群时继续使用；回家后将本地运行期间轮转的 token 全量镜像写回集群。术语与单写入端定义见 [../CONTEXT.md](../CONTEXT.md)

## 前置条件

- 本机已安装 `task`、`docker`（含 `docker compose`）、`flux`，并通过 `mise` 提供 `kubectl`（见仓库根 `mise.toml`）
- 执行 `checkout` / `checkin` 时需已连通集群且本机 Docker daemon 正在运行

## 功能

- `task checkout`：停集群端 → PVC 数据镜像到本地 → 本地接管
- `task checkin`：停本地 → 备份远端现状 → 全量镜像写回 → 恢复集群
- `task status`：只读查看两侧状态
- `task local-up` / `local-down`：单独控制本地容器

## 快速上手

```bash
# 出发前（在集群网络内）
task -d local-prod/cpa checkout        # 完成后所有权 = LOCAL，集群 cpa 已停

# 外出期间
# 将本地客户端 cpa 端点切到 http://localhost:8317

# 回家后
task -d local-prod/cpa checkin         # 完成后所有权 = REMOTE，集群 cpa 已恢复
# 将客户端 cpa 端点切回集群入口
```

## 边界与约定

| 事项 | 约定 |
| --- | --- |
| 单写入端 | 任何时刻只有集群或本地一侧写 token，由 `.state` 与 `Taskfile.yml` 前置检查强制保证（`local-up` 同样校验 `.state = LOCAL`，防 `REMOTE` 时误启本地容器双写，且不依赖集群连通以便离线使用） |
| 写回语义 | `checkin` 先备份远端现状到本地 `backup/`，再清空远端 `/data` 并整目录写入（全量镜像，非增量）；写回后校验本地与远端条目总数，不一致则中止且不恢复集群 |
| 回滚 | `checkin` 写回前自动备份远端现状到 `~/.local/state/cpa-local/backup/<时间戳>/`；集群侧另有 kopiur 定期备份 |
| 中断恢复 | `checkout` 失败重跑即可；`checkin` 写回失败时本地 `data/` 与 `backup/` 完好，重跑 `checkin`；若 `checkin` 在 `flux resume` 后中断导致集群已启动但 `.state` 仍为 `LOCAL`，**勿跑 `local-up`**，先 `task status` 确认集群正常，再执行 `echo "REMOTE $(date -Iseconds)" > ~/.local/state/cpa-local/.state`；mover pod 残留时执行 `mise exec -- kubectl delete pod cpa-data-mover -n default` |
| 端口 | 本地 `8317`（API + 管理页）与 `8085`/`1455`/`51121`（上游登录回调），均只绑 `127.0.0.1` |
| 与集群差异 | 集群版额外交由 Secret 注入 `MANAGEMENT_PASSWORD` 并配置 `postStart` 插件同步脚本；本地版不启用这两项 |

## 文件说明

- 运行时状态（`data/`、`config/`、`backup/`、`panel/`、`.state`）统一放在 `~/.local/state/cpa-local/`（XDG state），不进 git worktree
- `panel/management.html` 持久 bind 进容器，不随 `checkout`/`checkin` 进出 PVC（镜像已升至 v8，是否保留手工面板文件以 `docker-compose.yml` 为准）
- `data/auths/` 是集群历史遗留子目录（cpa 实际使用 `data/for-run/`），随镜像写回但不挂载进本地容器
- `config/config.yaml` 每次 `checkout` 从集群 Secret 重新拉取，含 provider keys，禁止提交
