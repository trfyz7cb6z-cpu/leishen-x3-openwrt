#!/bin/sh
# 本脚本为实验复现用；环境变量可覆盖目标（占位默认值见下）：
#   ADB_SERIAL=平板序列号（空则 adb 自动选唯一设备）  X3_HOST=X3 IP（默认 192.168.1.13）  X3_SSH_KEY=ssh 私钥（默认 /tmp/x3_ssh_key）
# rw.sh <off-hex> [val-hex]  -> read or write+readback an FE-block register via x3reg.ko
cd /tmp; rmmod x3reg 2>/dev/null
if [ -n "$2" ]; then insmod x3reg.ko off=$1 val=$2 wr=1 2>/dev/null; else insmod x3reg.ko off=$1 2>/dev/null; fi
dmesg | grep "x3reg:" | tail -1
