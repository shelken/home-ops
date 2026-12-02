#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOF'
用法:
  router-network-snapshot.sh <ROUTER_HOST>

可选环境变量:
  WAN_IF=wan
  WAN_GW=<wan 上游网关，例如 F50>
  TEST_IP=223.5.5.5
  PROXY_DOMAIN=openai.com
  DIRECT_DOMAIN=qq.com
  UPSTREAM_DNS=<额外想测的上游 DNS，例如旁路由地址>
  WWAN_IF=<仅无线中继场景显式传入，例如 phy0-sta0>
  WWAN_GW=<仅无线中继场景显式传入>
EOF
}

ROUTER_HOST="${1:-${ROUTER_HOST:-}}"
if [[ -z "${ROUTER_HOST}" ]]; then
  usage >&2
  exit 1
fi

WAN_IF="${WAN_IF:-wan}"
WAN_GW="${WAN_GW:-}"
WWAN_IF="${WWAN_IF:-}"
WWAN_GW="${WWAN_GW:-}"
TEST_IP="${TEST_IP:-223.5.5.5}"
PROXY_DOMAIN="${PROXY_DOMAIN:-openai.com}"
DIRECT_DOMAIN="${DIRECT_DOMAIN:-qq.com}"
UPSTREAM_DNS="${UPSTREAM_DNS:-}"

sh_quote() {
  local s="${1}"
  printf "'%s'" "${s//\'/\'\\\'\'}"
}

# 通过 stdin 注入具名变量而非 SSH 命令行位置参数，避免空字符串在远端 shell 拼接时丢失触发 set -u
{
  printf 'WAN_IF=%s\n' "$(sh_quote "${WAN_IF}")"
  printf 'WAN_GW=%s\n' "$(sh_quote "${WAN_GW}")"
  printf 'WWAN_IF=%s\n' "$(sh_quote "${WWAN_IF}")"
  printf 'WWAN_GW=%s\n' "$(sh_quote "${WWAN_GW}")"
  printf 'TEST_IP=%s\n' "$(sh_quote "${TEST_IP}")"
  printf 'PROXY_DOMAIN=%s\n' "$(sh_quote "${PROXY_DOMAIN}")"
  printf 'DIRECT_DOMAIN=%s\n' "$(sh_quote "${DIRECT_DOMAIN}")"
  printf 'UPSTREAM_DNS=%s\n' "$(sh_quote "${UPSTREAM_DNS}")"
  cat <<'EOF'
set -eu

section() {
  printf '\n=== %s ===\n' "$1"
}

measure_dns() {
  name="$1"
  server="$2"
  count="${3:-4}"
  i=1
  while [ "$i" -le "$count" ]; do
    read -r s _ </proc/uptime
    if out="$(nslookup "$name" "$server" 2>&1)"; then
      rc=0
    else
      rc=$?
    fi
    read -r e _ </proc/uptime
    elapsed=$(awk -v s="$s" -v e="$e" 'BEGIN{printf "%.3f", e-s}')
    # BusyBox nslookup 先输出 Server 的 Address 行，再输出 Name: 与解析结果 Address 行
    sample=$(printf '%s\n' "$out" | awk '/^Name:/{found=1; next} found && /^Address/{print; exit}')
    if [ -z "$sample" ]; then
      sample=$(printf '%s\n' "$out" | tail -n 1)
    fi
    printf 'query=%s server=%s run=%s rc=%s elapsed=%ss sample=%s\n' "$name" "$server" "$i" "$rc" "$elapsed" "$sample"
    i=$((i + 1))
  done
}

section identity
printf 'date=%s\n' "$(date -Iseconds)"
printf 'hostname=%s\n' "$(cat /proc/sys/kernel/hostname 2>/dev/null || echo unknown)"

section routes
ip route show default || true
ip rule show || true

section bgp_protocols
birdc show protocols 2>/dev/null || true

section interfaces
ubus call network.interface dump || true

section resources
uptime || true
free || true
printf 'nf_conntrack_count='; cat /proc/sys/net/netfilter/nf_conntrack_count 2>/dev/null || true
printf 'nf_conntrack_max='; cat /proc/sys/net/netfilter/nf_conntrack_max 2>/dev/null || true

section local_dns_listeners
netstat -lntup 2>/dev/null | grep -E ':53 ' || true

section dnsmasq_uci
uci show dhcp.@dnsmasq[0] 2>/dev/null | grep -E '\.(server|address|address_as_local)=' || true

section route_to_test_ip
ip route get "$TEST_IP" || true

if [ -n "$WAN_GW" ]; then
  section ping_wan_gateway
  ping -c 10 -W 1 -I "$WAN_IF" "$WAN_GW" || true
fi

section ping_test_ip_via_wan
ping -c 10 -W 2 -I "$WAN_IF" "$TEST_IP" || true

section dns_router_local
measure_dns "$PROXY_DOMAIN" 127.0.0.1 4
measure_dns "$DIRECT_DOMAIN" 127.0.0.1 4

if [ -n "$UPSTREAM_DNS" ]; then
  section dns_custom_upstream
  measure_dns "$PROXY_DOMAIN" "$UPSTREAM_DNS" 4
  measure_dns "$DIRECT_DOMAIN" "$UPSTREAM_DNS" 4
fi

if [ -n "$WAN_GW" ]; then
  section dns_wan_gateway
  measure_dns "$PROXY_DOMAIN" "$WAN_GW" 4
  measure_dns "$DIRECT_DOMAIN" "$WAN_GW" 4
fi

if [ -n "$WWAN_IF" ]; then
  section wireless_wwan_link
  iw dev "$WWAN_IF" link 2>/dev/null || true
  iw dev "$WWAN_IF" station dump 2>/dev/null || true
  if [ -n "$WWAN_GW" ]; then
    ping -c 10 -W 1 -I "$WWAN_IF" "$WWAN_GW" || true
    measure_dns "$PROXY_DOMAIN" "$WWAN_GW" 4
  fi
  ping -c 10 -W 2 -I "$WWAN_IF" "$TEST_IP" || true
  logread | grep -Ei 'phy0-sta0|phy1-sta0|wpa_supplicant|BEACON-LOSS|deauth|disassoc|disconnect|network.interface.wwan' | tail -n 120 || true
fi

section recent_dns_log
logread | grep -Ei 'dnsmasq' | tail -n 120 || true
EOF
} | ssh -o BatchMode=yes -o ConnectTimeout=5 "${ROUTER_HOST}" 'sh -s'
