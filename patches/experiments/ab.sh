#!/bin/bash
A="adb -s ${ADB_SERIAL:-}"
SRC_MAC="${SRC_MAC:-02:11:22:33:44:55}"   # 源 MAC（占位默认值）
DST_MAC="${DST_MAC:-02:aa:bb:cc:dd:ee}"   # 目的/STA MAC（占位默认值）
S="ssh -i ${X3_SSH_KEY:-/tmp/x3_ssh_key} -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=8 root@${X3_HOST:-192.168.1.13}"
RULE="tc filter del dev eth0 ingress pref 1 2>/dev/null; tc filter add dev eth0 ingress protocol all pref 1 flower indev eth0 skip_sw src_mac ${SRC_MAC:-02:11:22:33:44:55} dst_mac ${DST_MAC:-02:aa:bb:cc:dd:ee} action mirred egress redirect dev phy1-ap0"
poke() { $S "/tmp/rw.sh $1 $2" 2>/dev/null | tail -1 | sed 's/.*off=/off=/'; }
ensure() { $S "$RULE; sleep 0.5; echo flows=\$(cat /sys/kernel/debug/ppe/flows 2>/dev/null | wc -l)" 2>/dev/null | tail -1; }
measure() {
  $S 'dmesg -c >/dev/null 2>&1; echo "b=$(cat /sys/kernel/debug/ppe/bind 2>/dev/null | wc -l) i=$(awk "/^ *36:/{print \$2}" /proc/interrupts)"' > /tmp/_pre.txt 2>/dev/null
  speed=$($A shell 'cd /data/local/tmp && ./ld-musl-arm.so.1 --library-path /data/local/tmp ./iperf3 -c 192.168.1.15 -t 8 -P 1 -R 2>&1 | grep receiver | tail -1' | grep -oE '[0-9]+ Mbits/sec')
  $S 'echo "b=$(cat /sys/kernel/debug/ppe/bind 2>/dev/null | wc -l) i=$(awk "/^ *36:/{print \$2}" /proc/interrupts) chk=$(dmesg | grep -c "chk sw") l2m=$(dmesg | grep -c l2match) sub=$(dmesg | grep -c "subflow commit") l4m=$(dmesg | grep -c l4match)"; dmesg | grep -E "l2match|l4match" | tail -2' > /tmp/_post.txt 2>/dev/null
  b0=$(sed -n 's/.*b=\([0-9]*\).*/\1/p' /tmp/_pre.txt); b1=$(sed -n 's/.*b=\([0-9]*\).*/\1/p' /tmp/_post.txt | head -1)
  i0=$(sed -n 's/.*i=\([0-9]*\).*/\1/p' /tmp/_pre.txt); i1=$(sed -n 's/.*i=\([0-9]*\).*/\1/p' /tmp/_post.txt | head -1)
  echo "[$1] speed=$speed bind:$b0->$b1 irq36=$((i1-i0)) $(head -1 /tmp/_post.txt | sed 's/.*chk=/chk=/')"
  sed -n '2,3p' /tmp/_post.txt | sed 's/^/     /'
}
run() { # label, hashcfg, tbcfg, x3test
  $S "echo ${4:-0} > /sys/kernel/debug/ppe/x3test" 2>/dev/null
  echo "--- $1: TB_HASH_CFG=$2 TB_CFG=$3 x3test=${4:-0} ---"
  [ -n "$2" ] && poke 0xe50 "$2"
  [ -n "$3" ] && poke 0xe1c "$3"
  ensure >/dev/null
  measure "$1"
}
#run "VENDOR"   0x31003001 0xee403fbc 0
run "B1+h16"   0x31013001 0xee403fbc 0
#run "B2+h16+h8" 0x31013101 0xee403fbc 0
#run "B3+h16+mode" 0x31013001 0xaf403fbc 0
run "B4+h16+hm313" 0x31013001 0xef70ffbc 0
#run "B5+generic" 0xe070c000 0xee403fbc 0
#run "B6+tbcfg313" 0x31003001 0xef70ffbc 0
run "X2 vendor+swh"  0x31003001 0xee403fbc 2
run "X2 B1+swh"      0x31013001 0xee403fbc 2
run "X2 B4+swh"      0x31013001 0xef70ffbc 2
run "X3 vendor+swh3" 0x31003001 0xee403fbc 3
