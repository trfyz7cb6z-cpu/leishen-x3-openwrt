#!/bin/bash
# 本脚本为实验复现用；环境变量可覆盖目标（占位默认值见下）：
#   ADB_SERIAL=平板序列号（空则 adb 自动选唯一设备）  X3_HOST=X3 IP（默认 192.168.1.13）  X3_SSH_KEY=ssh 私钥（默认 /tmp/x3_ssh_key）
A="adb -s ${ADB_SERIAL:-}"
S="ssh -i ${X3_SSH_KEY:-/tmp/x3_ssh_key} -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=8 root@${X3_HOST:-192.168.1.13}"
t() { # label P rps
  local label=$1 P=$2 rps=$3
  $S "for q in /sys/class/net/eth0/queues/rx-*/rps_cpus; do echo $rps > \$q; done" 2>/dev/null
  $S 'echo "==STAT"; grep -E "^cpu[01] " /proc/stat; echo "==SOFT"; grep -E "^ *NET_RX:" /proc/softirqs' > /tmp/_m1.txt 2>/dev/null
  ($A shell "cd /data/local/tmp && ./ld-musl-arm.so.1 --library-path /data/local/tmp ./iperf3 -c 192.168.1.15 -t 10 -P $P -R 2>&1 | grep -E 'receiver|sender'" > /tmp/_mout.txt 2>&1) &
  sleep 3
  $S 'echo "==STAT"; grep -E "^cpu[01] " /proc/stat; echo "==SOFT"; grep -E "^ *NET_RX:" /proc/softirqs' > /tmp/_m1.txt 2>/dev/null
  sleep 3
  $S 'echo "==STAT"; grep -E "^cpu[01] " /proc/stat; echo "==SOFT"; grep -E "^ *NET_RX:" /proc/softirqs' > /tmp/_m2.txt 2>/dev/null
  wait
  sp=$(grep 'SUM\|receiver' /tmp/_mout.txt | tail -1 | grep -oE '[0-9]+ Mbits/sec' | head -1)
  [ -z "$sp" ] && sp=$(grep receiver /tmp/_mout.txt | tail -1 | grep -oE '[0-9]+ Mbits/sec')
  echo -n "[$label P=$P rps=$rps] sum=$sp  "
  python3 - <<'PY'
def rd(f):
    d={}; s=None
    for l in open(f):
        l=l.strip()
        if l.startswith('=='): s=l[2:]; continue
        if s=='STAT' and l.startswith('cpu'): p=l.split(); d[p[0]]=[int(x) for x in p[1:]]
        if s=='SOFT' and l.startswith('NET_RX'): d['NET_RX']=[int(x) for x in l.split()[1:]]
    return d
a=rd('/tmp/_m1.txt'); b=rd('/tmp/_m2.txt')
for c in ('cpu0','cpu1'):
    t=sum(b[c])-sum(a[c]); busy=t-(b[c][3]-a[c][3])-(b[c][4]-a[c][4])
    print('%s=%.0f%%'%(c,100*busy/t), end=' ')
print('NET_RX cpu0=%d cpu1=%d'%(b['NET_RX'][0]-a['NET_RX'][0], b['NET_RX'][1]-a['NET_RX'][1]))
PY
}
t "flowhash" 1 2
t "flowhash" 2 2
t "flowhash" 2 3
t "flowhash" 3 3
t "flowhash" 4 3
echo '--- P2 raw output ---'
