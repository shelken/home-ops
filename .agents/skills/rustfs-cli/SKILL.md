---
name: rustfs-cli
description: 使用 rustfs-cli (rc) 管理 sakamoto 上的 RustFS 对象存储：建私有桶、默认单桶 Service Account 策略、最小权限验证与连接排障。Use when 为新服务创建 RustFS 桶/凭据、排查 RustFS 404/权限问题，或需要替代已移除的 mc 时。
---

# RustFS CLI (`rc`)

使用按需拉取的 `rustfs-cli` 管理 `sakamoto` 上的 RustFS（替代已从 `mise.toml` 移除的 `mc`）。

## 1. 入口与连接

- 运行命令：`nix run nixpkgs#rustfs-cli -- <子命令>`
- 现有管理员别名在用户 `~/.mc/config.json`（仅读取，勿改动原文件，勿在输出或日志打印 `accessKey`/`secretKey`）
- 创建临时配置目录（`XDG_CONFIG_HOME` / `RC_CONFIG_DIR` / `HOME` 指向 `mktemp -d`），导入临时别名后操作：
  ```bash
  rc alias set rustfs http://192.168.6.144:9000 "<ACCESS_KEY>" "<SECRET_KEY>"
  ```
- 若内网域名被客户端分流改写返回 404，统一改用 `sakamoto` 内网 IP `192.168.6.144`（`:9000` 为 S3 API，`:443` 走 Caddy TLS）

## 2. 默认授权规则

- **默认方案 A**：在 `shelken` 用户下创建 Service Account，内联策略仅授权单个目标桶：
  ```json
  {
    "Version": "2012-10-17",
    "Statement": [
      {
        "Effect": "Allow",
        "Action": ["s3:*"],
        "Resource": ["arn:aws:s3:::<bucket>", "arn:aws:s3:::<bucket>/*"]
      }
    ]
  }
  ```
- 需要跨桶访问或创建独立 IAM 用户（方案 B）时，先暂停并交由用户分析确认

## 3. 标准全流程

1. **只读核查现状**：确认桶与身份不冲突
   ```bash
   rc bucket list rustfs
   rc admin account info rustfs
   rc admin user list rustfs
   rc admin service-account list rustfs
   ```
2. **创建私有桶**（RustFS 默认 `us-east-1`、`path-style`）：
   ```bash
   rc bucket create --ignore-existing --region us-east-1 rustfs/<bucket>
   ```
3. **生成凭据并创建 Service Account**（不传 `--user`，默认挂在 `shelken` 下）：
   - 生成 20 位大写字母数字 `ACCESS_KEY` 与 40 位随机字母数字 `SECRET_KEY`
   - 调用：
     ```bash
     rc admin service-account create rustfs "<AK>" "<SK>" \
       --name "<service>" \
       --description "<service> (single bucket)" \
       --policy-json '<单桶策略 JSON>'
     ```
   - 立即将凭据写入 `chmod 600` 的用户缓存 JSON 文件，不在对话或终端打印明文 `SECRET_KEY`
4. **三项最小权限验证**（任一项失败即停下排查）：
   - 用新凭据对目标桶执行 `put` → `object list` → `object remove` 探测对象，均返回 `0`（探测对象务必清理）
   - 用新凭据执行 `rc object list <alias>/<其他桶>`（如 `cloudnative-pg`），确认返回 `403 AccessDenied`
   - 匿名 `GET http://192.168.6.144:9000/<bucket>/`，确认返回 `403`

## 4. 安全与收尾

- 删除桶、用户、策略或 Service Account 前必须先获用户确认
- 凭据导入 Bitwarden（可用 `scripts/secret-store.py`）后，提示并清理本地 `chmod 600` 临时凭据文件
- 公开仓库（Issue / PR / 文档 / 提交）不写入密钥、公网域名或集群外软件运行时版本号

完成标准：桶已创建、Service Account 已绑定单桶策略、三项验证全部通过、凭据已安全落盘且无明文泄露。
