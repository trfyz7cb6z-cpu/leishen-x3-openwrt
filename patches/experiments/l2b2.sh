#!/bin/bash
# 本脚本为实验复现用；环境变量可覆盖目标（占位默认值见下）：
#   ADB_SERIAL=平板序列号（空则 adb 自动选唯一设备）  X3_HOST=X3 IP（默认 192.168.1.13）  X3_SSH_KEY=ssh 私钥（默认 /tmp/x3_ssh_key）
A="adb -s ${ADB_SERIAL:-}"
S="ssh -i ${X3_SSH_KEY:-/tmp/x3_ssh_key} -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=8 root@${X3_HOST:-192.168.1.13}"
meas() {
  $S 'dmesg -c >/dev/null 2>&1; echo "i=$(awk "/^ *36:/{print \$2}" /proc/interrupts)"' > /tmp/_pre.txt 2>/dev/null
  speed=$($A shell 'cd /data/local/tmp && ./ld-musl-arm.so.1 --library-path /data/local/tmp ./iperf3 -c 192.168.1.15 -t 8 -P 1 -R 2>&1 | grep receiver | tail -1' | grep -oE '[0-9]+ Mbits/sec')
  $S 'echo "i=$(awk "/^ *36:/{print \$2}" /proc/interrupts) l2m=$(dmesg | grep -c l2match) sub=$(dmesg | grep -c "subflow commit") chk=$(dmesg | grep -c "chk sw") bind=$(cat /sys/kernel/debug/ppe/bind 2>/dev/null | wc -l)"' > /tmp/_post.txt 2>/dev/null
  i0=$(sed -n 's/.*i=\([0-9]*\).*/\1/p' /tmp/_pre.txt); i1=$(sed -n 's/.*i=\([0-9]*\).*/\1/p' /tmp/_post.txt)
  echo "[$1] speed=$speed irq36=$((i1-i0)) $(sed 's/.*l2m=/l2m=/' /tmp/_post.txt)"
}
poke() { $S "/tmp/rw.sh 0xe88 $1" 2>/dev/null | tail -1 | sed 's/.*off=/ /;s/ old=/ /;s/ new=/ /;s/ wr.*//'; }
for v in 0x001d077f 0x001d075f 0x001d071f 0x001d070f 0x0019075f 0x001d0707 0x00000f7f 0x00000703 0x0000070f; do
  echo "--- poke 0xe88=$v -> $(poke $v)"
  meas "L2B=$v"
done
