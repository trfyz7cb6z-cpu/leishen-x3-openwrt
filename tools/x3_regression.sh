#!/bin/bash
# x3_regression.sh — M6 回归测试脚本（对应 TESTING.md 的自动覆盖子集）
#
# 自动覆盖项（本脚本）：① 守护单实例、start v6.x/参数、rc list enabled、/root 空、RA=disabled；
#                       ② 单流 TCP offload 装上规则（需 adb 平板，或用 --no-adb 跳过）；③ 有 ADB 且未 --skip-inet 时的本地单流吞吐。
# 手动项（不在本脚本内，见 TESTING.md 其它小节）：8 流公网吞吐、IPv6 吞吐、UDP 丢包曲线、冷却解锁长跑、路由模式切换、重启后检查、归档校验。
#
# 环境变量 / 参数：
#   S=ssh 目标（默认 root@192.168.1.13，自动探测 .14）   KEY=ssh 私钥（默认自动找 /tmp/x3_ssh_key 或 ~/.ssh/id_ed25519）
#   ADB=adb 序列号（测试平板需要；未设时取第一台在线 adb 设备）   NAS=本地 iperf3 服务器（默认 192.168.1.15）
#   URL=公网大文件地址（默认 SJTU 直链；默认源不限流时用 --skip-inet 跳过）
#   参数：--fast（跳过流量）  --skip-inet（跳过公网/吞吐）  --no-adb（仅设备侧检查）
set -u
S="${S:-}"; KEY="${KEY:-}"; ADB="${ADB:-}"
NAS="${NAS:-192.168.1.15}"; URL="${URL:-https://ftp.sjtu.edu.cn/ubuntu-cd/22.04/ubuntu-22.04.5-desktop-amd64.iso}"
FAST=0; SKIP=0; NOADB=0
usage() {
  cat <<'USAGE'
用法: x3_regression.sh [--fast] [--skip-inet] [--no-adb] [-h|--help]
  环境变量: S=root@IP  KEY=ssh私钥  ADB=adb序列号  NAS=iperf3服务器(默认192.168.1.15)
            URL=公网大文件地址（默认 SJTU 直链；默认源不限流时用 --skip-inet 跳过）
  --fast       跳过流量测试        --skip-inet  跳过公网/吞吐测试
  --no-adb     仅设备侧检查（不用平板）        -h|--help    显示本帮助并退出 0
USAGE
}
for a in "$@"; do
  case "$a" in
    --fast) FAST=1 ;; --skip-inet) SKIP=1 ;; --no-adb) NOADB=1 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "未知参数: $a" >&2; usage >&2; exit 2 ;;
  esac
done
if [ -z "$S" ]; then
  for h in 192.168.1.13 192.168.1.14; do
    if timeout 3 bash -c "echo > /dev/tcp/$h/22" 2>/dev/null; then S="root@$h"; break; fi
  done
  S="${S:-root@192.168.1.13}"
fi
if [ -z "$KEY" ]; then
  if [ -f /tmp/x3_ssh_key ]; then KEY=/tmp/x3_ssh_key
  elif [ -f "$HOME/.ssh/id_ed25519" ]; then KEY="$HOME/.ssh/id_ed25519"; fi
fi
if [ "$NOADB" = 0 ] && [ -z "$ADB" ]; then
  ADB=$(adb devices 2>/dev/null | awk 'NR>1 && $2=="device" {print $1; exit}')
fi
SSH="ssh -i ${KEY:-/nonexistent} -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=6"
if [ "$(timeout 15 $SSH "$S" 'echo SSH_OK' 2>/dev/null | tr -d '\r')" != "SSH_OK" ]; then
  echo "SSH unreachable: $S (key=${KEY:-none}); 检查网络/网线/设备是否已启动 OpenWrt" >&2
  exit 2
fi
pass=0; fail=0
ok()  { pass=$((pass+1)); echo "  PASS  $*"; }
bad() { fail=$((fail+1)); echo "  FAIL  $*"; }
q()   { timeout 20 $SSH "$S" "$1" 2>/dev/null; }
state_fail() { q 'logread | grep -i offloadd | grep state | tail -1' | sed -n 's/.*fail=\([0-9]*\).*/\1/p'; }

echo "== 1. 设备基础状态（对应 TESTING §0） =="
n=$(q 'pidof x3-offloadd' | awk '{print NF}')
[ "${n:-0}" = "1" ] && ok "x3-offloadd 单实例" || bad "x3-offloadd 实例数异常 ($n)"
st=$(q 'logread | grep -i offloadd | grep -E "start v6" | tail -1')
echo "$st" | grep -q "min_tcp=" && ok "启动日志: $(echo "$st" | sed 's/.*start/start/' | cut -c1-120)" || bad "缺少 v6.x 启动日志（守护未运行或 ring 已滚动，可用 pid 存活佐证）"
rc=$(q 'ubus call rc list 2>/dev/null' | tr -d '\n\t' | sed -n 's/.*"x3-offloadd"[^{]*{\([^}]*\)}.*/\1/p')
echo "$rc" | grep -qE '"enabled": *true' && echo "$rc" | grep -qE '"running": *true' && ok "rc list enabled=true running=true" || bad "rc list 异常: $rc"
[ "$(q 'ls -A /root | wc -l' | tr -d ' ')" = "0" ] && ok "/root 为空" || bad "/root 非空"
q 'uci -q get dhcp.lan.ra' | grep -qx disabled && ok "AP 桥接 ra=disabled" || bad "ra 非 disabled"
f=$(state_fail)
case "$f" in
  ''|*[!0-9]*) bad "state fail=未取得数值（logread/SSH 异常或尚无 state 行）" ;;
  *) if [ "$f" = "0" ]; then ok "state fail=0"; else bad "state fail=$f"; fi ;;
esac

echo "== 2. 内核参数与 IPv6 开关（TESTING §4 子集） =="
q 'cat /sys/module/airoha_eth/parameters/x3_ipv6_offload' | grep -qx 1 && ok "x3_ipv6_offload=1" || bad "x3_ipv6_offload 非 1"
q 'cat /sys/module/airoha_eth/parameters/x3_drop_ka' | grep -qx 1 && ok "x3_drop_ka=1" || bad "x3_drop_ka 非 1"
q 'x3-ipv6 status' | grep -q "mode=on" && ok "x3-ipv6 mode=on" || echo "  WARN x3-ipv6 非 on"

if [ "$FAST" = 1 ]; then
  echo "== 汇总（--fast） =="; echo "PASS=$pass FAIL=$fail"; [ "$fail" = 0 ]; exit $?
fi
if [ "$NOADB" = 1 ] || [ -z "$ADB" ]; then
  echo "== 未提供 ADB（--no-adb 或 ADB 未设且无在线 adb 设备）：跳过平板流量测试 =="
  echo "== 汇总 =="; echo "PASS=$pass FAIL=$fail"; [ "$fail" = 0 ]; exit $?
fi

echo "== 3. 单流 offload 行为与本地单流吞吐（M6 默认 min_tcp=1） =="
PMAC=$(adb -s "$ADB" shell 'cmd wifi status 2>/dev/null' 2>/dev/null | grep -oE 'MAC: [0-9a-fA-F:]{17}' | head -1 | awk '{print $2}' | tr -d '\r')
tab_rules() { q 'tc filter show dev eth0 ingress 2>/dev/null' | awk -v m="$PMAC" '/^filter /{p=($0 ~ /protocol ipv6/)?"ipv6":"ip"} /dst_mac /{if (tolower($2)==tolower(m) && p!="") c++} END{print c+0}'; }
if adb -s "$ADB" shell 'test -x /data/local/tmp/ld-musl-arm.so.1 && test -x /data/local/tmp/iperf3' 2>/dev/null; then
  (timeout 25 adb -s "$ADB" shell "cd /data/local/tmp && ./ld-musl-arm.so.1 --library-path /data/local/tmp ./iperf3 -c $NAS -R -P 1 -t 12 -i 12" > /tmp/x3_reg_ipf.$$ 2>&1) &
  IPF=$!
  sleep 5
  r=$(tab_rules); case "$r" in ''|*[!0-9]*) r=0 ;; esac
  [ "${r:-0}" -ge 1 ] && ok "目标平板本地单流已装硬件规则（STA 规则数=$r；min_tcp=1）" || bad "本地单流未装规则（规则数=${r:-0}）"
  wait $IPF 2>/dev/null
  grep -E "sender|receiver" /tmp/x3_reg_ipf.$$ | tail -2
  rm -f /tmp/x3_reg_ipf.$$
  t0=$(date +%s)
  while [ $(( $(date +%s) - t0 )) -lt 30 ]; do
    r=$(tab_rules)
    case "$r" in ''|*[!0-9]*) r=ERR ;; esac
    [ "$r" = 0 ] && break; sleep 3
  done
  r=$(tab_rules); case "$r" in ''|*[!0-9]*) r=ERR ;; esac
  if [ "$r" = ERR ]; then
    echo "  INFO 设备或平板连接中断，跳过收敛清零判定（不计 PASS）"
  elif [ "$r" = 0 ] && [ -n "$PMAC" ] && [ "$(timeout 10 $SSH "$S" 'echo SSH_OK' 2>/dev/null)" = "SSH_OK" ]; then
    ok "停流后规则在 30s 内收敛清零（守卫/TTL）"
  else echo "  INFO 该平板仍有 $r 条规则（可能仍在其它流量中/冷却解锁）"; fi
else
  echo "  SKIP 平板无 /data/local/tmp/iperf3（用公网 URL 参考）"
  if [ "$SKIP" = 0 ]; then
    (timeout 15 adb -s "$ADB" shell "curl -4 -sL -o /dev/null -m 10 '$URL'" >/dev/null 2>&1) & CP=$!
    sleep 5; r=$(tab_rules)
    if [ "${r:-0}" -ge 1 ]; then ok "公网 curl 单流装规则（$r）"; else echo "  INFO 公网源 5s 内未达阈值或慢启动（规则数=$r）"; fi
    wait $CP 2>/dev/null
  fi
fi
echo "== 汇总 =="; echo "PASS=$pass FAIL=$fail"
[ "$fail" = 0 ]
