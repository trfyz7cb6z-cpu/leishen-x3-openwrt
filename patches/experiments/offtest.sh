#!/bin/bash
# 本脚本为实验复现用；环境变量可覆盖目标（占位默认值见下）：
#   ADB_SERIAL=平板序列号（空则 adb 自动选唯一设备）  X3_HOST=X3 IP（默认 192.168.1.13）  X3_SSH_KEY=ssh 私钥（默认 /tmp/x3_ssh_key）
A="adb -s ${ADB_SERIAL:-}"
S="ssh -i ${X3_SSH_KEY:-/tmp/x3_ssh_key} -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=8 root@${X3_HOST:-192.168.1.13}"
t() {
  local off=$1 label=$2
  $S "echo $off > /sys/kernel/debug/ppe/x3off; echo \"x3off=\$(cat /sys/kernel/debug/ppe/x3off)\"" >/dev/null 2>&1
  ($A shell 'cd /data/local/tmp && ./ld-musl-arm.so.1 --library-path /data/local/tmp ./iperf3 -c 192.168.1.15 -t 8 -P 1 -R 2>&1 | grep receiver' > /tmp/_ot.txt 2>&1) &
  sleep 2.5
  irq=$($S 'i=$(awk "/^ *36:/{print \$2}" /proc/interrupts); sleep 2; i2=$(awk "/^ *36:/{print \$2}" /proc/interrupts); echo $(( (i2-i)/2 ))' 2>/dev/null)
  wait
  sp=$(grep -oE '[0-9]+ Mbits/sec' /tmp/_ot.txt | head -1)
  info=$($S 'echo "bind=$(cat /sys/kernel/debug/ppe/bind | wc -l) slots=[$(cat /sys/kernel/debug/ppe/bind | awk "{print \$1}" | tr "\n" " ")]"' 2>/dev/null)
  echo "[$label off=$off] speed=$sp irq36=${irq}/s $info"
}
t 0 "baseline"
t 4294967295 "off=-1"
t 1 "off=+1"
t 4294967294 "off=-2"
