# mDNS 跨网段配置 (Avahi)

主路由器（`router-mine`）通过 Avahi reflector 在 VLAN 6（主网）与 VLAN 50（IoT 网）之间反射 mDNS 广播，供主网与 Apple 设备发现 IoT 网段的 Home Assistant 与 HomeKit 桥接器

## 配置与关键项

包与 `/etc/avahi/avahi-daemon.conf` 由 nix-config 的 `hosts/router-mine/home-ops/avahi.nix` 声明，使用 `just router::push` 下发（见 [ADR-0010](../../adr/0010-router-bird-avahi-declared-in-nix-config.md)）

| 配置项 | 值 | 原因 |
| :--- | :--- | :--- |
| `allow-interfaces` | `br-lan.6,br-lan.50` | 仅在主网与 IoT 两个 VLAN 监听和广播 |
| `enable-reflector` | `yes` | 开启跨接口 mDNS 反射 |
| `reflect-ipv` | `no` | 禁止 IPv4 与 IPv6 跨协议反射 |
| `check-response-ttl` | `no` | 必须为 `no`，否则导致 `go2rtc` 跨网段发现失败 |

## 验证与排障命令

```bash
# 路由器侧服务状态与发现检查
/etc/init.d/avahi-daemon status
avahi-browse -a -t 2>/dev/null | grep 'br-lan.6'
avahi-browse -a -t 2>/dev/null | grep 'br-lan.50'
avahi-browse -a -t -r -p 2>/dev/null | awk -F';' '/=;/ {print $4, $7, $8}'

# macOS 客户端检查
dns-sd -B _hap._tcp local.
dns-sd -L "<HASS_BRIDGE_NAME>" _hap._tcp local.
dns-sd -G v4 <hostname>.local
```

## 常见问题

### 设备名被自动改成 `xxx-2`

跨网段切换引发 mDNS 名称冲突。先在路由器重启 `/etc/init.d/avahi-daemon restart`，再在对应设备重设主机名（macOS 用 `scutil --set ComputerName`/`LocalHostName` 并 `sudo killall -9 mDNSResponder`）

### HomeKit 可发现但控制失败

mDNS 只证明发现链路正常，控制走 HAP TCP，两者独立。按顺序排查以下四步，勿先改 Home Assistant、Multus 或底层 nft 规则：

```bash
# 1. mDNS 发现
dns-sd -B _hap._tcp local.
# 2. HAP TCP 端口
nc -vz <HASS_BRIDGE_HOST>.local <HAP_PORT>
# 3. 客户端到 IoT 网段的实际路由
route -n get <HASS_IOT_IP>
# 4. 路由器 conntrack 源地址
ssh <ROUTER> "cat /proc/net/nf_conntrack | grep '<HASS_IOT_IP>' | grep 'dport=<HAP_PORT>'"
```

常见根因是第 3 步 gateway 为旁路由、第 4 步 `src` 被旁路由 masquerade 改写为旁路由地址：LAN 客户端访问 IoT 网段被默认网关送进旁路由

排查与处理：nix-config 的 `hosts/router-mine/hk1box/dhcp.nix` 已在 `hk1box` DHCP tag 中声明 option 121（直连 `192.168.6.0/24`、默认网关 `hk1box`、`192.168.50.0/24` 与 `192.168.69.0/24` 走 `router-mine`）。遇到该问题时，先核对是否已通过 `just router::push` 下发最新配置，以及故障客户端是否正确命中 `hk1box` DHCP tag（勿在路由器上手改 `uci commit`）。客户端重新获取 DHCP 后，`route -n get <HASS_IOT_IP>` 应指向主路由，conntrack 的 `src` 恢复为客户端自身地址；跨网段经旁路由转发时需确保旁路由放行 `LAN→LAN`、`LAN→WAN` 与 `masq/NAT`

## 相关文档

- [VLAN 配置](./vlan.md)
- [BGP 配置](./bgp.md)
