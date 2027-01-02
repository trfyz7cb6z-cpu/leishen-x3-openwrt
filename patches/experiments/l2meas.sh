#!/bin/bash
# 本脚本为实验复现用；环境变量可覆盖目标（占位默认值见下）：
#   ADB_SERIAL=平板序列号（空则 adb 自动选唯一设备）  X3_HOST=X3 IP（默认 192.168.1.13）  X3_SSH_KEY=ssh 私钥（默认 /tmp/x3_ssh_key）
# l2meas.sh <label>  -- run 6s iperf3 -R from tablet, collect X3 counters
A="adb -s ${ADB_SERIAL:-}"
S="ssh -i ${X3_SSH_KEY:-/tmp/x3_ssh_key} -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=8 root@${X3_HOST:-192.168.1.13}"
$S 'dmesg -c >/dev/null 2>&1; echo "b=$(cat /sys/kernel/debug/ppe/bind 2>/dev/null | wc -l) i=$(awk "/^ *36:/{print \$2}" /proc/interrupts) t=$(cat /sys/kernel/debug/ppe/x3test)"' > /tmp/_pre.txt 2>/dev/null
speed=$($A shell 'cd /data/local/tmp && ./ld-musl-arm.so.1 --library-path /data/local/tmp ./iperf3 -c 192.168.1.15 -t 6 -P 1 -R 2>&1 | grep receiver | tail -1' | grep -oE '[0-9]+ Mbits/sec')
$S 'echo "b=$(cat /sys/kernel/debug/ppe/bind 2>/dev/null | wc -l) i=$(awk "/^ *36:/{print \$2}" /proc/interrupts) chk=$(dmesg | grep -c "chk sw") l2m=$(dmesg | grep -c l2match) sub=$(dmesg | grep -c "subflow commit") l4m=$(dmesg | grep -c l4match)"; dmesg | grep -E "x3dbg|x3l2dbg" | grep -v "chk sw" | tail -3' > /tmp/_post.txt 2>/dev/null
pre=$(cat /tmp/_pre.txt); post=$(cat /tmp/_post.txt | head -1)
b0=$(echo "$pre" | sed -n 's/.*b=\([0-9]*\).*/\1/p'); b1=$(echo "$post" | sed -n 's/.*b=\([0-9]*\).*/\1/p')
i0=$(echo "$pre" | sed -n 's/.*i=\([0-9]*\).*/\1/p'); i1=$(echo "$post" | sed -n 's/.*i=\([0-9]*\).*/\1/p')
echo "[$1] speed=$speed bind:$b0->$b1 irq36:${i0}->${i1} (delta $(($i1-$i0)))  $(echo "$post" | sed 's/.*chk=/chk=/')"
echo "$post" | tail -3 | grep -v "chk sw" | sed 's/^/    /'
