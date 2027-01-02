#!/bin/bash
# 本脚本为实验复现用；环境变量可覆盖目标（占位默认值见下）：
#   ADB_SERIAL=平板序列号（空则 adb 自动选唯一设备）  X3_HOST=X3 IP（默认 192.168.1.13）  X3_SSH_KEY=ssh 私钥（默认 /tmp/x3_ssh_key）
A="adb -s ${ADB_SERIAL:-}"
S="ssh -i ${X3_SSH_KEY:-/tmp/x3_ssh_key} -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=8 root@${X3_HOST:-192.168.1.13}"
rd() { $S 'echo "==STAT"; grep -E "^cpu[01] " /proc/stat; echo "==SOFT"; grep -E "NET_RX|NET_TX|TIMER|TASKLET|RCU|SCHED" /proc/softirqs | head -8; echo "==IRQ"; grep -E "^ *36:|^ *42:" /proc/interrupts; echo "==FREQ"; cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq /sys/devices/system/cpu/cpu1/cpufreq/scaling_cur_freq 2>/dev/null' 2>/dev/null; }
($A shell 'cd /data/local/tmp && ./ld-musl-arm.so.1 --library-path /data/local/tmp ./iperf3 -c 192.168.1.15 -t 12 -P 1 -R 2>&1 | grep receiver' > /tmp/_cm.txt 2>&1) &
sleep 3; rd > /tmp/_c1.txt; sleep 5; rd > /tmp/_c2.txt
wait; echo "speed: $(grep -oE '[0-9]+ Mbits/sec' /tmp/_cm.txt | head -1)"
python3 - <<'PY'
def parse(f):
    d={}; soft={}; irq={}; freq=[]
    sec=None
    for l in open(f):
        l=l.strip()
        if l.startswith('=='): sec=l[2:]; continue
        if sec=='STAT' and l.startswith('cpu'):
            p=l.split(); d[p[0]]=[int(x) for x in p[1:]]
        elif sec=='SOFT' and l.startswith('NET'):
            p=l.split(); soft[p[0]]=[int(x) for x in p[1:]]
        elif sec=='IRQ' and ':' in l:
            p=l.split(':'); irq[p[0].strip()]=[int(x) for x in p[1].split()[:2]]
        elif sec=='FREQ' and l.isdigit(): freq.append(int(l)//1000)
    return d,soft,irq,freq
d1,s1,i1,f1=parse('/tmp/_c1.txt'); d2,s2,i2,f2=parse('/tmp/_c2.txt')
for c in ('cpu0','cpu1'):
    a,b=d1[c],d2[c]; t=sum(b)-sum(a)
    names=['user','nice','sys','idle','iowait','irq','softirq','steal']
    parts=' '.join('%s=%.0f%%'%(n,100*(b[i]-a[i])/t) for i,n in enumerate(names) if i<len(b))
    print(c,'busy=%.0f%%'%(100*(t-(b[3]-a[3])-(b[4]-a[4]))/t), parts)
for k in s1:
    print(k, 'cpu0_delta=%d cpu1_delta=%d' % (s2[k][0]-s1[k][0], s2[k][1]-s1[k][1]))
for k in i1:
    print('irq',k, 'cpu0_delta=%d cpu1_delta=%d' % (i2[k][0]-i1[k][0], i2[k][1]-i1[k][1]))
print('freq(MHz):', f1, '->', f2)
PY
