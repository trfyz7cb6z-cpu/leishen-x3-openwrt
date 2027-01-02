#!/usr/bin/env python3
"""X3 基准测试（LAN HTTP / nc / iperf3 / WiFi / CPU），支持 OpenWrt(SSH) 与 stock(telnet) 两种模式。
用法：python3 tools/x3_bench.py --mode openwrt|stock [--runs 3] [--size 256] [--host <本机出口IP，默认自动探测>] [--httpport 9011] [--out bench/]
前提：主机已起 bench HTTP 服务（python3 -m http.server 9011 --directory x3-owrt/bench）；OpenWrt 用 SSH key；stock 需 telnet 后门（脚本自动开）。
"""
import argparse, json, re, subprocess, sys, time, os, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import socket as _sk
def _local_server_ip(x3ip):
    try:
        sk=_sk.socket(_sk.AF_INET,_sk.SOCK_DGRAM); sk.connect((x3ip,9)); ip=sk.getsockname()[0]; sk.close(); return ip
    except Exception:
        return '192.168.1.15'
def _detect_x3ip():
    env = os.environ.get('X3_HOST')
    if env: return env
    for h in ('192.168.1.13', '192.168.1.14'):
        for port in (22, 23, 80):
            try:
                sk = _sk.create_connection((h, port), timeout=1.5); sk.close(); return h
            except Exception:
                pass
    return '192.168.1.13'
X3IP = _detect_x3ip()
KEY = os.environ.get('X3_SSH_KEY') or os.environ.get('KEY') or '/tmp/x3_ssh_key'
SSH=['ssh','-i',KEY,'-o','StrictHostKeyChecking=no','-o','UserKnownHostsFile=/dev/null','-o','ConnectTimeout=8','-o','BatchMode=yes','root@'+X3IP]
def ssh(cmd, t=180):
    r=subprocess.run(SSH+[cmd],capture_output=True,text=True,timeout=t); return r.stdout+(r.stderr or '')
def cpu_parse(s):
    v=[int(x) for x in re.findall(r'\d+', s)[:7]]
    return v if len(v)==7 else None
def cpu_busy(a,b):
    if not a or not b: return None
    d=[y-x for x,y in zip(a,b)]; tot=sum(d); return round((tot-d[3])/tot,3) if tot>0 else None
def openwrt(cmd,t=180): return ssh(cmd,t)
def _key_from_arp(host):
    try:
        out = subprocess.run(['ip','neigh','show'], capture_output=True, text=True, timeout=5).stdout
        for line in out.splitlines():
            if line.startswith(host + ' ') and 'lladdr' in line:
                return line.split('lladdr')[1].split()[0].replace(':','').upper()
    except Exception:
        pass
    try:
        for line in open('/proc/net/arp').read().splitlines()[1:]:
            f = line.split()
            if f and f[0] == host and len(f) >= 4 and f[3] != '00:00:00:00:00:00':
                return f[3].replace(':','').upper()
    except Exception:
        pass
    return None

def stock_shell():
    import urllib.request as u
    key = os.environ.get('X3_TELNET_KEY') or _key_from_arp(X3IP) or ''
    if not key:
        raise RuntimeError('无法确定原厂后门 key：请设置 X3_TELNET_KEY，或先确保本机 ARP 表有 %s' % X3IP)
    try: u.urlopen('http://%s/telnet?enable=1&key=%s' % (X3IP, key), timeout=6).read(); time.sleep(2.5)
    except Exception: pass
    from x3_shell_lib import RootShell
    last=None
    for _ in range(6):
        try: return RootShell(host=X3IP)
        except Exception as e: last=e; time.sleep(3)
    raise last
def stock(r,cmd,t=180):
    out=r.run(cmd,t); out=re.sub(r'\x1b\[[0-9;]*m','',out); return out
def run_http(cmd, run_fn, size_mb, runs, label):
    res=[]
    for i in range(runs):
        c=f"a=$(cut -d' ' -f1 /proc/uptime); c0=$(grep '^cpu ' /proc/stat); {cmd}; b=$(cut -d' ' -f1 /proc/uptime); c1=$(grep '^cpu ' /proc/stat); echo \"T $a $b\"; echo \"C $c0\"; echo \"D $c1\""
        o=run_fn(c)
        mt=re.search(r'T ([\d.]+) ([\d.]+)',o); mc=re.search(r'C (cpu[^\r\n]*)',o); md=re.search(r'D (cpu[^\r\n]*)',o)
        if not mt: res.append({'run':i+1,'error':o[-200:]}); continue
        t=float(mt.group(2))-float(mt.group(1)); mb=size_mb/t
        a=cpu_parse(mc.group(1)) if mc else None; b=cpu_parse(md.group(1)) if md else None
        res.append({'run':i+1,'seconds':round(t,2),'MBps':round(mb,2),'Mbps':round(mb*8,1),'cpu_busy':cpu_busy(a,b)})
    return {'label':label,'size_MB':size_mb,'runs':res}
def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--mode',choices=['openwrt','stock'],required=True); ap.add_argument('--x3ip',default=None,help='X3 管理 IP（默认 X3_HOST 或自动探测 192.168.1.13/192.168.1.14）'); ap.add_argument('--runs',type=int,default=3); ap.add_argument('--size',type=int,default=256); ap.add_argument('--host',default=None,help='提供 HTTP/iperf3 服务的主机 IP（默认自动探测本机出口 IP）'); ap.add_argument('--httpport',type=int,default=9011); ap.add_argument('--out',default='bench'); ap.add_argument('--iperf-runs',type=int,default=3); ap.add_argument('--iperf-time',type=int,default=20); a=ap.parse_args()
    global X3IP, SSH, KEY
    if a.x3ip:
        X3IP = a.x3ip
        SSH=['ssh','-i',KEY,'-o','StrictHostKeyChecking=no','-o','UserKnownHostsFile=/dev/null','-o','ConnectTimeout=8','-o','BatchMode=yes','root@'+X3IP]
    a.host = a.host or _local_server_ip(X3IP)
    os.makedirs(a.out,exist_ok=True); R={}
    if a.mode=='openwrt':
        run=openwrt; info=ssh('uname -a; cat /proc/version; cat /proc/cmdline; free -m | head -2; cat /proc/loadavg; iw dev 2>/dev/null | grep -E "Interface|ssid|channel|addr"; cat /etc/config/wireless 2>/dev/null | grep -E "ssid|channel|htmode|noscan|macaddr"')
        dl_cmd=f"uclient-fetch -q -O /dev/null http://{a.host}:{a.httpport}/bench{a.size}.bin"
        R['http_download']=run_http(dl_cmd,run,a.size,a.runs,'OpenWrt uclient-fetch GET %dMB'%a.size)
        # iperf3 if available（X3 无 python3：JSON 回主机解析；CPU 用 T/C/D 由主机算；-c=上行、-R=下行；各 --iperf-runs 次 × --iperf-time 秒）
        if 'iperf3' in ssh('which iperf3 2>/dev/null; echo x'):
            for rev in (False, True):
                runs=[]
                for k in range(a.iperf_runs):
                    cmd=(f"a=$(cut -d' ' -f1 /proc/uptime); c0=$(grep '^cpu ' /proc/stat); "
                         f"iperf3 -c {a.host} -t {a.iperf_time} -P 1 {'-R ' if rev else ''}-J > /tmp/ipf.json 2>/dev/null; rc=$?; "
                         f"b=$(cut -d' ' -f1 /proc/uptime); c1=$(grep '^cpu ' /proc/stat); echo \"T $a $b\"; echo \"C $c0\"; echo \"D $c1\"; echo \"RC $rc\"; cat /tmp/ipf.json; rm -f /tmp/ipf.json")
                    o=ssh(cmd, a.iperf_time+60)
                    mt=re.search(r'T ([\d.]+) ([\d.]+)', o); mc=re.search(r'C (cpu[^\r\n]*)', o); md=re.search(r'D (cpu[^\r\n]*)', o)
                    rc=re.search(r'RC (\d+)', o); t=(float(mt.group(2))-float(mt.group(1))) if mt else None
                    a0=cpu_parse(mc.group(1)) if mc else None; b0=cpu_parse(md.group(1)) if md else None
                    d=None
                    j0=o.find('{'); j1=o.rfind('}')
                    if j0>=0 and j1>j0:
                        try: d=json.loads(o[j0:j1+1])
                        except Exception: d=None
                    mrx=(d or {}).get('end',{}).get('sum_received',{}).get('bits_per_second'); msnd=(d or {}).get('end',{}).get('sum_sent',{})
                    runs.append({'run':k+1,'seconds':round(t,2) if t else None,'rc':int(rc.group(1)) if rc else None,
                                 'Mbps_received':round(mrx/1e6,1) if mrx else None,
                                 'retransmits':msnd.get('retransmits'),'sender_Mbps':round(msnd.get('bits_per_second',0)/1e6,1) if msnd else None,
                                 'cpu_busy':cpu_busy(a0,b0)})
                R['iperf3_'+('reverse' if rev else 'forward')]={'label':'iperf3 %s (X3→host)' % ('reverse/-R (host→X3)' if rev else 'forward (X3→host)'),'runs':runs}
    else:
        r=stock_shell()
        try:
            info=stock(r,'uname -a; cat /proc/version; cat /proc/loadavg; iwconfig ra0 2>/dev/null | head -3; iwconfig rai0 2>/dev/null | head -3')
            dl_cmd=f"LD_LIBRARY_PATH=/fhrom/lib /fhrom/bin/curl -s -o /dev/null http://{a.host}:{a.httpport}/bench{a.size}.bin"
            R['http_download']=run_http(dl_cmd,lambda c: stock(r,c,180),a.size,a.runs,'stock curl GET %dMB'%a.size)
        finally:
            r.close()
    R['info']=info.strip()
    R['when']=time.strftime('%Y-%m-%d %H:%M:%S'); R['mode']=a.mode
    p=os.path.join(a.out,'bench_%s_%s.json'%(a.mode,time.strftime('%H%M%S')))
    open(p,'w').write(json.dumps(R,ensure_ascii=False,indent=1))
    print(json.dumps(R,ensure_ascii=False,indent=1)); print('saved',p)
if __name__=='__main__': main()
