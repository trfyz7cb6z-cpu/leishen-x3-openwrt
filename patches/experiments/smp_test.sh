#!/bin/bash
# 本脚本为实验复现用；环境变量可覆盖目标（占位默认值见下）：
#   ADB_SERIAL=平板序列号（空则 adb 自动选唯一设备）  X3_HOST=X3 IP（默认 192.168.1.13）  X3_SSH_KEY=ssh 私钥（默认 /tmp/x3_ssh_key）
A="adb -s ${ADB_SERIAL:-}"
S="ssh -i ${X3_SSH_KEY:-/tmp/x3_ssh_key} -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=8 root@${X3_HOST:-192.168.1.13}"
stat2() { $S 'grep -E "^cpu[01] " /proc/stat' 2>/dev/null; }
bench() { # label, P, rps
  local label=$1 P=$2 rps=$3
  for q in $(ls /sys/class/net/eth0/queues/ 2>/dev/null | grep rx-); do :; done
  $S "for q in /sys/class/net/eth0/queues/rx-*/rps_cpus; do echo $rps > \$q; done" 2>/dev/null
  stat2 > /tmp/_s1.txt
  sp=$($A shell "cd /data/local/tmp && ./ld-musl-arm.so.1 --library-path /data/local/tmp ./iperf3 -c 192.168.1.15 -t 8 -P $P -R 2>&1 | grep receiver" | grep -oE '[0-9]+ Mbits/sec' | head -1)
  stat2 > /tmp/_s2.txt
  echo "[$label P=$P rps=$rps] sum=$sp  $(python3 - <<'PY'
def rd(f):
    d={}
    for l in open(f):
        p=l.split()
        if p[0] in ('cpu0','cpu1'): d[p[0]]=[int(x) for x in p[1:]]
    return d
a=rd('/tmp/_s1.txt'); b=rd('/tmp/_s2.txt')
out=[]
for c in ('cpu0','cpu1'):
    t=sum(b[c])-sum(a[c]); busy=t-(b[c][3]-a[c][3])-(b[c][4]-a[c][4])
    out.append('%s=%.0f%%'%(c,100*busy/t))
print(' '.join(out))
PY
)"
}
bench "rps-both" 1 3
bench "rps-both" 2 3
bench "rps-both" 4 3
bench "rps-CPU1" 2 2
bench "rps-CPU0" 2 1
$S 'for q in /sys/class/net/eth0/queues/rx-*/rps_cpus; do echo 2 > $q; done; echo restored' >/dev/null 2>&1
