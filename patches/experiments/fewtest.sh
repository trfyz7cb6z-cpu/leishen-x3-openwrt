#!/bin/bash
# 本脚本为实验复现用；环境变量可覆盖目标（占位默认值见下）：
#   ADB_SERIAL=平板序列号（空则 adb 自动选唯一设备）  X3_HOST=X3 IP（默认 192.168.1.13）  X3_SSH_KEY=ssh 私钥（默认 /tmp/x3_ssh_key）
A="adb -s ${ADB_SERIAL:-}"
S="ssh -i ${X3_SSH_KEY:-/tmp/x3_ssh_key} -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=8 root@${X3_HOST:-192.168.1.13}"
W="2500138b 02aabbcc ddee1122 33445566 00000261 00000000 00000000 00000000 00000000 00000000 007f3800 00c10000 02aabbcc ddee0000 11223344 55660000 00000000 00000000 00000000 00000000"
test_idx() {
  local idx=$1 label=$2
  $S "/tmp/fefill.sh $idx $W" >/dev/null 2>&1
  ($A shell 'cd /data/local/tmp && ./ld-musl-arm.so.1 --library-path /data/local/tmp ./iperf3 -c 192.168.1.15 -t 8 -P 1 -R 2>&1 | grep receiver' > /tmp/_ft.txt 2>&1) &
  sleep 2.5
  irq=$($S 'i=$(awk "/^ *36:/{print \$2}" /proc/interrupts); sleep 2; i2=$(awk "/^ *36:/{print \$2}" /proc/interrupts); echo $(( (i2-i)/2 ))' 2>/dev/null)
  wait
  sp=$(grep -oE '[0-9]+ Mbits/sec' /tmp/_ft.txt | head -1)
  b=$($S 'cat /sys/kernel/debug/ppe/bind 2>/dev/null | wc -l' 2>/dev/null)
  echo "[$label idx=$idx] speed=$sp irq36=${irq}/s bind=$b"
}
for c in "20310 V_0x4f56" "3926 V-0x4000_0xf56" "4438 sw4438" "21716 V_0x54d4" "22852 V_0x5944" "20264 V_0x4f28" "21674 V_0x54aa"; do
  test_idx $c
done
