#!/bin/bash
# 本脚本为实验复现用；环境变量可覆盖目标（占位默认值见下）：
#   ADB_SERIAL=平板序列号（空则 adb 自动选唯一设备）  X3_HOST=X3 IP（默认 192.168.1.13）  X3_SSH_KEY=ssh 私钥（默认 /tmp/x3_ssh_key）
A="adb -s ${ADB_SERIAL:-}"
S="ssh -i ${X3_SSH_KEY:-/tmp/x3_ssh_key} -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=8 root@${X3_HOST:-192.168.1.13}"
snap() { $S 'for p in /proc/[0-9]*; do [ -r $p/stat ] || continue; c=$(cat $p/comm 2>/dev/null); awk -v c="$c" "{print \$1\"|\"c\"|\"\$14\"|\"\$15\"|\"\$39}" $p/stat 2>/dev/null; done' 2>/dev/null; }
($A shell 'cd /data/local/tmp && ./ld-musl-arm.so.1 --library-path /data/local/tmp ./iperf3 -c 192.168.1.15 -t 12 -P 1 -R 2>&1 | grep receiver' > /tmp/_tm.txt 2>&1) &
sleep 3; snap > /tmp/_t1.txt; sleep 5; snap > /tmp/_t2.txt; wait
python3 - <<'PY'
a={}; b={}
for f,d in (('/tmp/_t1.txt',a),('/tmp/_t2.txt',b)):
    for l in open(f):
        p=l.strip().split('|')
        if len(p)==5:
            try: d[p[0]]=(p[1],int(p[2]),int(p[3]),int(p[4]))
            except: pass
out=[]
for pid,(comm,u2,s2,c2) in b.items():
    if pid in a:
        u1,s1,c1=a[pid][1],a[pid][2],a[pid][3]
        du,dsc=u2-u1,s2-s1
        if du+dsc>2: out.append((du+dsc,comm,du,dsc,c2,pid))
out.sort(reverse=True)
HZ=100
for t,comm,du,dsc,cpu,pid in out[:14]:
    print("%-26s pid=%-5s cpu=%d user=%.2fs sys=%.2fs (%.0f%% core)"%(comm[:26],pid,cpu,du/HZ,dsc/HZ,100*t/HZ/5))
print('total active frames: tasks=%d'%len(out))
PY
echo "speed: $(grep -oE '[0-9]+ Mbits/sec' /tmp/_tm.txt | head -1)"
