#!/bin/sh
set -eu
# 仅承担集群内自动愈合（reconnect / disconnect）；交互式 status 已迁往 nix-config 的 f50 CLI。
# CONNECT/DISCONNECT 属于受保护 POST，每次请求前必须重新取 RD 重算 AD，否则设备返回 HTTP 200 空响应。

log() { printf '[f50-healer] %s\n' "$*" >&2; }
die() {
    log "failed: $*"
    exit 1
}
field() { printf '%s' "$2" | sed -n "s/.*\"$1\"[[:space:]]*:[[:space:]]*\"\\{0,1\\}\\([^\",}]*\\)\"\\{0,1\\}.*/\\1/p"; }
sha_u() { printf %s "$1" | sha256sum | awk '{print toupper($1)}'; }
ok() { printf '%s' "$1" | grep -Eq '"result"[[:space:]]*:[[:space:]]*("success"|"?0"?)'; }
connected() {
    case "${1:-}" in ipv4_ipv6_connected | ipv4_connected | ipv6_connected) return 0 ;; esac
    return 1
}

CMD="${1:-reconnect}"
case "$CMD" in
reconnect | disconnect) ;;
*) die "invalid subcommand ${CMD}" ;;
esac

ZTE_HOST="${ZTE_HOST:-}"
ZTE_PASSWORD="${ZTE_PASSWORD:-}"
[ -n "$ZTE_HOST" ] && [ -n "$ZTE_PASSWORD" ] || die "missing ZTE_HOST or ZTE_PASSWORD"

HTTP_TIMEOUT=10
WAIT_DISCONNECT=15
WAIT_CONNECT=20
COOLDOWN_SECONDS="${COOLDOWN_SECONDS:-600}"
COOLDOWN_FILE="${COOLDOWN_FILE:-/tmp/f50-reconnect.last}"
LOCK_DIR="${LOCK_DIR:-/tmp/f50-reconnect.lock}"

mkdir "$LOCK_DIR" 2>/dev/null || {
    log "ignored: ${CMD} already running"
    exit 0
}

header_file="$(mktemp /tmp/zte-headers.XXXXXX)"
resp_file="$(mktemp /tmp/zte-resp.XXXXXX)"
cookie_file="$(mktemp /tmp/zte-cookie.XXXXXX)"
tmp_cooldown=""
trap 'rmdir "$LOCK_DIR" 2>/dev/null || true; rm -f "$header_file" "$resp_file" "$cookie_file" ${tmp_cooldown:+"$tmp_cooldown"}' EXIT INT TERM

if [ "$CMD" = "reconnect" ] && [ "$COOLDOWN_SECONDS" -gt 0 ] && [ -f "$COOLDOWN_FILE" ]; then
    last_ts="$(cat "$COOLDOWN_FILE" 2>/dev/null || true)"
    now_ts="$(date +%s)"
    case "$last_ts" in
    '' | *[!0-9]*) ;;
    *)
        elapsed=$((now_ts - last_ts))
        if [ "$elapsed" -ge 0 ] && [ "$elapsed" -lt "$COOLDOWN_SECONDS" ]; then
            log "skipped: cooldown elapsed=${elapsed}s < ${COOLDOWN_SECONDS}s"
            exit 0
        fi
        ;;
    esac
fi

base="http://${ZTE_HOST}"
get_api="${base}/goform/goform_get_cmd_process"
set_api="${base}/goform/goform_set_cmd_process"

wget_json() {
    cookie_header=""
    [ -s "$cookie_file" ] && cookie_header="$(cat "$cookie_file")"
    if [ -n "$cookie_header" ]; then
        set -- --header "Cookie: ${cookie_header}" "$@"
    fi
    wget -q -S -T "$HTTP_TIMEOUT" -O "$resp_file" \
        -U 'Mozilla/5.0' \
        --header "Referer: ${base}/index.html" \
        --header 'X-Requested-With: XMLHttpRequest' \
        "$@" 2>"$header_file" || return 1
    tr -d '\n' <"$resp_file"
}
hget() { wget_json "$1"; }
get_json() { hget "${get_api}?isTest=false&cmd=$1&multi_data=1&_=$(($(date +%s) * 1000))"; }
post_json() {
    set -- \
        --post-data "$1" \
        --header 'Accept: application/json, text/javascript, */*; q=0.01' \
        --header 'Accept-Language: zh' \
        --header 'Cache-Control: no-cache' \
        --header 'Connection: keep-alive' \
        --header 'Content-Type: application/x-www-form-urlencoded; charset=UTF-8' \
        --header "Origin: ${base}" \
        --header 'Pragma: no-cache' \
        --header 'dnt: 1' \
        --header 'sec-gpc: 1'
    wget_json "$@" "$set_api" >/dev/null || return 1
    code="$(sed -n 's/^  HTTP\/[0-9.]* \([0-9][0-9][0-9]\).*/\1/p' "$header_file" | tail -n 1)"
    new_cookie="$(sed -n 's/^  Set-Cookie: \([^;]*\).*/\1/p' "$header_file" | paste -sd ';' -)"
    [ -n "$new_cookie" ] && printf '%s' "$new_cookie" >"$cookie_file"
    resp="$(cat "$resp_file")"
    [ "$code" = "200" ] || {
        log "http=${code} body=${resp:-empty}"
        return 1
    }
    printf '%s' "$resp" | tr -d '\n'
}

log "step=login"
ld="$(field LD "$(hget "${get_api}?isTest=false&cmd=LD&_=$(($(date +%s) * 1000))")")"
[ -n "$ld" ] || die "missing LD token"
pwd_hash="$(sha_u "$ZTE_PASSWORD")"
login_hash="$(sha_u "${pwd_hash}${ld}")"
login_resp="$(post_json "isTest=false&goformId=LOGIN&user=admin&password=${login_hash}")" || die "login request timeout"
ok "$login_resp" || die "login response ${login_resp:-empty}"

ad=""
v="$(get_json 'Language,cr_version,wa_inner_version')"
ad_seed="$(sha_u "$(field wa_inner_version "$v")$(field cr_version "$v")")"
refresh_ad() {
    rd="$(field RD "$(get_json RD)")"
    [ -n "$rd" ] || die "missing RD token"
    ad="$(sha_u "${ad_seed}${rd}")"
}
with_ad() {
    refresh_ad
    [ -n "$ad" ] && printf '%s&AD=%s' "$1" "$ad" || printf '%s' "$1"
}
read_status() {
    s="$(get_json 'realtime_time,ppp_status,wan_connect_status')"
    rt="$(field realtime_time "$s")"
    ppp="$(field ppp_status "$s")"
    wan="$(field wan_connect_status "$s")"
}
wait_state() {
    target="$1"
    tries="$2"
    i=0
    while [ "$i" -lt "$tries" ]; do
        i=$((i + 1))
        read_status
        log "step=wait_${target} attempt=${i} ppp_status=${ppp:-empty} realtime_time=${rt:-empty} wan=${wan:-empty}"
        [ "$target" = disconnect ] && [ "${ppp:-}" = ppp_disconnected ] && return 0
        if [ "$target" = connect ] && connected "${ppp:-}"; then
            case "$rt" in '' | *[!0-9]*) : ;; *) [ "$rt" -lt 60 ] && return 0 ;; esac
        fi
        sleep 1
    done
    return 1
}

do_disconnect() {
    log "step=disconnect submit"
    r="$(post_json "$(with_ad 'isTest=false&notCallback=true&goformId=DISCONNECT_NETWORK')")" || die "disconnect request timeout"
    log "step=disconnect response=${r:-empty}"
    ok "$r" || die "disconnect invalid response ${r:-empty}"
}
do_connect() {
    log "step=connect submit"
    r="$(post_json "$(with_ad 'isTest=false&notCallback=true&goformId=CONNECT_NETWORK')")" || die "connect request timeout"
    log "step=connect response=${r:-empty}"
    ok "$r" || die "connect invalid response ${r:-empty}"
}

case "$CMD" in
disconnect)
    do_disconnect
    wait_state disconnect "$WAIT_DISCONNECT" || die "disconnect state timeout"
    ;;
reconnect)
    tmp_cooldown="$(mktemp "${COOLDOWN_FILE}.XXXXXX")"
    date +%s >"$tmp_cooldown"
    mv "$tmp_cooldown" "$COOLDOWN_FILE"
    do_disconnect
    wait_state disconnect "$WAIT_DISCONNECT" || die "disconnect state timeout"
    do_connect
    wait_state connect "$WAIT_CONNECT" || die "connect state timeout"
    ;;
esac

log "accepted: mode=${CMD} ppp_status=${ppp:-unknown} realtime_time=${rt:-unknown}"
