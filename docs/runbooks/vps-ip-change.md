# VPS IP 变更

## 检查清单

- [ ] `MAIN_VPS_IP`（SOPS `cluster-secret.sops.yaml`）：供 Envoy Gateway GeoIP 白名单、Gatus `router-dns` 探针等使用（可用 `git grep MAIN_VPS_IP` 核对全部消费方）
- [ ] `MAIN_VPS_IP_V6`（SOPS `cluster-secret.sops.yaml`）：供 Envoy Gateway GeoIP 白名单、`caddy-external` 与 `ss-rust` 使用
- [ ] `dnscontrol`（本地 `{active-dir}/dnscontrol`）：更新手动管理的公网 A/AAAA 记录并推送到上游
- [ ] `nix-config`：更新 `vars/networking.nix`、主机静态网络/deploy-rs 地址以及 `hosts/vps/<VPS_HOST>/apps/derp.nix` 等引用点
- [ ] 代理配置与客户端：更新 `proxy` 仓库（SFM/sing-box）、`sbtools-server` 订阅与旁路由 `sing-box` 节点地址
- [ ] 本地 SSH 配置（若由 nix-config 生成，重新 deploy 后生效）

## 常见问题

- 云商（如 CloudCone）自动迁移 IP 时若出现新旧双 IP 并存导致 UDP 回包源地址异常，临时在 VPS 删除旧地址：

  ```bash
  ip addr del <old_ip>/<old_mask> dev eth0
  ```
