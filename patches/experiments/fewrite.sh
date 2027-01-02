#!/bin/sh
# 本脚本为实验复现用；环境变量可覆盖目标（占位默认值见下）：
#   ADB_SERIAL=平板序列号（空则 adb 自动选唯一设备）  X3_HOST=X3 IP（默认 192.168.1.13）  X3_SSH_KEY=ssh 私钥（默认 /tmp/x3_ssh_key）
# fewrite.sh <index-dec> : write the L2B entry (20 words, current slot 0x1395 content) via FE window and commit with index
id=$1; cd /tmp
i=0
for w in 25000433 02aabbcc ddee1122 33445566 00000261 00000000 00000000 00000000 00000000 00000000 007f3800 00c10000 02aabbcc ddee0000 11223344 55660000 00000000 00000000 00000000 00000000; do
  rmmod x3reg 2>/dev/null
  insmod x3reg.ko off=$((0xf20 + i*4)) val=0x$w wr=1 2>/dev/null
  i=$((i+1))
done
rmmod x3reg 2>/dev/null
cmd=$(( ((id << 8) & 0x00ffff00) | 3 ))
insmod x3reg.ko off=0xf1c val=$cmd wr=1 2>/dev/null
dmesg | grep "x3reg:" | tail -2 | sed 's/.*x3reg: //'
rmmod x3reg 2>/dev/null
