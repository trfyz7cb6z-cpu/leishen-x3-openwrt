#!/usr/bin/env python3
"""雷神 X3 刷 B 槽（原厂 A 槽保留）操作脚本：preflight / stage1-flag / flash / rollback / postcheck。
- 只通过 /dev/mtdblock* 写 flash（mtd char O_RDWR 被内核拒绝）；
- 所有读回校验用 /dev/mtdXro（char 只读，避免 mtdblock 页缓存）；
- flag 顺序：先写 flagB（不生效）→ 重启验证仍 A（stage1-flag dry-run）；再写 flagA（提交）。
用法（在 x3-owrt 目录下，主机运行；同目录 x3_shell_lib.py 负责原厂 telnet+su；口令/SSH key 用环境变量）：
  需要环境变量（可选，按需）：
    X3_HOST / --host（默认自动探测 192.168.1.13/192.168.1.14）
    X3_STOCK_ADMIN_PW / X3_STOCK_ROOT_PW（原厂 telnet admin / su 口令；或 X3_ADMIN_PW/X3_ROOT_PW）
    X3_ROOT_PW / X3_ADMIN_PW（OpenWrt postcheck 的 root / LuCI admin 口令；未设时跳过对应登录检查）
    X3_SSH_KEY（OpenWrt SSH 私钥，默认 /tmp/x3_ssh_key）
    X3_TELNET_KEY（原厂后门 key；未设时从 ARP 邻居表自动读取目标 MAC 大写去冒号）
    X3_HTTP_IP / --http-ip 或 X3_HTTP_BASE / --http-base（宿主机 HTTP 服务地址；默认自动探测出口 IP）
  python3 tools/x3_flash.py preflight   --outdir out
  python3 tools/x3_flash.py write-test  --outdir out --port 9010              # 只动 B 槽尾部块写 0x00 再恢复 0xFF（实测 mtdblock 写生效）
  python3 tools/x3_flash.py stage1-flag --outdir out --port 9010 [--reboot]   # 只写 flagB，重启应仍进 A
  python3 tools/x3_flash.py stockB      --outdir out --port 9010 [--reboot]   # 仅切 flag 到原厂 B 槽（镜像仍 stock）→ 验证后 rollback 回 A
  python3 tools/x3_flash.py flash       --outdir out --port 9010 [--reboot]   # 写镜像 + flagB + flagA(提交)
  python3 tools/x3_flash.py rollback    --outdir out --port 9010 [--reboot]   # 两阶段：下载校验 250e → 写 mtdblock1/2 → 校验 28c9
  python3 tools/x3_flash.py postcheck   --mode openwrt|stock|auto [--tclinux <five>]   # 当前 M6 #5 five = 0x454950,0x6d5c,0x44d87f,0xcc,0x5d5742
"""
import argparse, hashlib, os, re, struct, subprocess, sys, time, urllib.request, urllib.error
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from x3_image_pack import parse_kernel, parse_rootfs, flag_sector

BLK = 131072
KERNEL_PART = 0x500000      # mtd7
ROOTFS_PART = 0x1c00000     # mtd10
FLAG_PART   = 0x80000       # mtd1/mtd2
# 整分区 sha256（来自 x3_dump，设备只读实测一致）
FIVE = '0x454950,0x6d5c,0x44d87f,0xcc,0x5d5742'   # 当前 M6 #5 B 槽 tclinux_info 五元组（x3_verify_out.py）
HOST = os.environ.get('X3_HOST', '192.168.1.13')
DEFAULT_KEY = os.environ.get('X3_TELNET_KEY', '')

def detect_local_ip(host=None):
    """本机（运行本工具的宿主机）访问 X3 时使用的 IP；可被 X3_HTTP_IP/--http-ip 覆盖。"""
    env = os.environ.get('X3_HTTP_IP')
    if env: return env
    try:
        import socket as _sk
        sk = _sk.socket(_sk.AF_INET, _sk.SOCK_DGRAM)
        sk.connect((host or HOST, 9))
        ip = sk.getsockname()[0]; sk.close()
        return ip
    except Exception:
        return '192.168.1.15'

def http_base(port, host=None):
    env = os.environ.get('X3_HTTP_BASE')
    if env: return env.rstrip('/')
    return 'http://%s:%d' % (detect_local_ip(host), port)

def key_from_arp(host):
    """从本机邻居表读取目标 MAC 并转成原厂后门 key（大写去冒号）。"""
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

SHA_A_FLAG_FULL = '28c910a51f2cc015ff8816aba399580a45566b48531cbcc1971b59a441480eb0'  # flagA/flagB 均为 A 槽
SHA_B_FLAG_FULL = '40e51ca74cb2c3795c1ab69e74b3b45d1d4d0acdcc65483bcf4042c1adccdf10'  # flag 分区写成 B 槽
SHA_KERNELA     = 'e4df7f7d58bc61729ee345910af2473dd82fef1b6596576a2f59f62ed12eaf66'
SHA_ROOTFSA     = 'f9891045787195ce40c64cec4efcfa2e5465864e2af3c10a04a1b1ad78526a08'
SHA_KERNELB     = 'c3aa8d8fe9bcaead054e409efd2378e60ad48846e33160fda9b9821f2047c68d'
SHA_ROOTFSB     = '4709c3f260b8dd10be1f272529c107bcdaf656c975a236843ccf82736162759e'
SHA_FLAG_A_SECTOR = '250e4347b5fa7a7bc13aee74303f2a05e41f185598d8a4c1a8bd70c712e9a8ba'  # flag-A.bin (512B)
# postcheck 口令（可用环境变量覆盖：用户若在 LuCI 改了 root 口令，设 X3_ROOT_PW=...；admin 恒 change-me-wifi，可设 X3_ADMIN_PW）
OPENWRT_ROOT_PW = os.environ.get('X3_ROOT_PW', '')
OPENWRT_ADMIN_PW = os.environ.get('X3_ADMIN_PW', '')
M2_TCLINUX = '0x39f1fc,0x1f4c,0x39cf3b,0xcc,0x4e3a52'  # M2 KernelB tclinux_info B five (dtb 7648B)
STOCK_FLAG_A_16 = '00'*12 + '842a3990'
STOCK_FLAG_B_16 = '0101' + '00'*10 + 'de01aa3f'
EXPECT_B_16 = STOCK_FLAG_B_16
EXPECT_A_16 = STOCK_FLAG_A_16

def flag_full_sha(slot):
    return hashlib.sha256(flag_sector(slot) + b'\xff'*(FLAG_PART-512)).hexdigest()

def tcp_open(host, port, timeout=2):
    import socket
    try:
        s = socket.create_connection((host, port), timeout=timeout); s.close(); return True
    except Exception:
        return False

def enable_telnet(host=None, key=None):
    host = host or HOST
    key = key or os.environ.get('X3_TELNET_KEY') or key_from_arp(host) or DEFAULT_KEY
    if not key:
        raise RuntimeError('无法确定原厂后门 key：请设置 X3_TELNET_KEY，或确保本机 ARP 表能查到 %s 的 MAC（先在浏览器打开 http://%s/ 再重试）' % (host, host))
    """原厂 web 后门：GET /telnet?enable=1&key=<br0 MAC 大写去冒号>；重启后 telnetd 默认是关的，必须先开。
    注意：该请求会重启 telnetd（杀掉现有会话），所以只在 RootShell 直接连接失败时才调用，并等待 telnetd 就绪。"""
    import urllib.request, time
    try:
        body = urllib.request.urlopen('http://%s/telnet?enable=1&key=%s' % (host, key), timeout=6).read()
        if b'Open telnet success' not in body:
            print('enable_telnet: unexpected body (backend may be closed / wrong key):', body[:80])
            return False
    except Exception as e:
        print('enable_telnet HTTP warning:', type(e).__name__, e)
        return False
    time.sleep(2.5)
    return True

class X3:
    def __init__(self, tries=5):
        from x3_shell_lib import RootShell
        last = None
        for i in range(tries):
            try:
                # 先直接连（telnet 已开时不要碰后门，避免 telnetd 被重启）；失败再开后门并等待就绪
                if i > 0:
                    enable_telnet(HOST)
                self.r = RootShell(host=HOST)
                return
            except Exception as e:
                last = e
                time.sleep(2)
        raise last
    def run(self, cmd, timeout=90):
        return self.r.run(cmd, timeout)
    def close(self):
        try: self.r.close()
        except Exception: pass

def ssh_run(cmd, timeout=40):
    """OpenWrt 侧（SSH key）执行命令；返回 (rc, stdout+stderr)"""
    r = subprocess.run(['ssh','-i',os.environ.get('X3_SSH_KEY', '/tmp/x3_ssh_key'),'-o','StrictHostKeyChecking=no','-o','UserKnownHostsFile=/dev/null',
                        '-o','ConnectTimeout=6','-o','BatchMode=yes','root@'+HOST, cmd],
                       capture_output=True, text=True, timeout=timeout)
    return r.returncode, (r.stdout or '') + (r.stderr or '')

def host_sha(path):
    h = hashlib.sha256()
    with open(path,'rb') as f:
        for b in iter(lambda: f.read(1<<20), b''): h.update(b)
    return h.hexdigest()

def check_local_images(outdir):
    exp = {}
    kp = os.path.join(outdir, 'KernelB.pad'); rp = os.path.join(outdir, 'RootfsB.pad')
    for name, path, part in (('kernel', kp, KERNEL_PART), ('rootfs', rp, ROOTFS_PART)):
        if not os.path.exists(path): sys.exit('ERROR: missing %s' % path)
        sz = os.path.getsize(path)
        if sz != part: sys.exit('ERROR: %s size %d != %d' % (path, sz, part))
        exp[name] = host_sha(path)
    with open(kp,'rb') as f: k = f.read()
    kr = parse_kernel(k)
    assert kr['hdr2_total_ok'] and kr['crc_ok'], 'KernelB HDR2/FIT self-check failed'
    assert kr['fit_tail_pad'] == 0x1b4
    import lzma
    kd = k[0x100+kr['kern']['data_off']:0x100+kr['kern']['data_off']+kr['kern']['data_len']]
    im = lzma.decompress(kd, format=lzma.FORMAT_ALONE)
    if len(im) < 4*1024*1024: sys.exit('ERROR: kernel Image too small (%d bytes)' % len(im))
    if kr['kern'].get('load') != 0x80088000 or kr['kern'].get('entry') != 0x80088000: sys.exit('ERROR: load/entry != 0x80088000')
    with open(rp,'rb') as f: r = f.read()
    rr = parse_rootfs(r)
    assert rr['magic'] == 0xd00dfeed and rr['tail_pad'] == 0x1b4 and rr['fs']['data_off'] == 0xcc, 'RootfsB structure check failed'
    sq = r[rr['fs']['data_off']:rr['fs']['data_off']+rr['fs']['data_len']]
    assert sq[:4] == b'hsqs', 'rootfs data is not squashfs'
    assert hashlib.sha1(sq).hexdigest() == rr['fs']['hash_value'], 'rootfs sha1 mismatch'
    bu = struct.unpack_from('<Q', sq, 40)[0]
    blk = struct.unpack_from('<I', sq, 12)[0]; comp = struct.unpack_from('<H', sq, 20)[0]
    if bu != len(sq): sys.exit('ERROR: squashfs bytes_used %d != data_len %d (padding?)' % (bu, len(sq)))
    if blk != 0x40000 or comp != 4: sys.exit('ERROR: squashfs block_size=%#x compression=%d (expect 0x40000/xz=4; kernel only has SQUASHFS_XZ)' % (blk, comp))
    assert kr['hdr2_rlen'] == rr['fs']['data_len'], 'HDR2 rootfs_len != rootfs data_len'
    for f in ('flag-B.bin','flag-A.bin'):
        p = os.path.join(outdir, f)
        if not os.path.exists(p) or os.path.getsize(p) != 512: sys.exit('ERROR: missing/invalid %s' % p)
    return exp, {'kern_fit': kr['fit_total'], 'kern_len': kr['hdr2_klen'], 'rootfs_len': rr['fs']['data_len'], 'rootfs_total': rr['total']}

def read_shas(x, files):
    """在 X3 上 sha256sum 若干文件/设备，返回 {path: sha}"""
    cmd = 'sha256sum ' + ' '.join(files)
    out = x.run(cmd, 120)
    res = {}
    for line in out.splitlines():
        m = re.match(r'^([0-9a-f]{64})\s+(\S+)$', line.strip())
        if m: res[m.group(2)] = m.group(1)
    return res

def preflight(a):
    exp, info = check_local_images(a.outdir)
    print('local images OK:', info)
    print('  KernelB.pad sha256', exp['kernel']); print('  RootfsB.pad sha256', exp['rootfs'])
    lip = detect_local_ip()
    tpath = os.path.join(a.outdir, 'test.txt')
    made_test = False
    x = None; ok = True
    def chk(name, cond, detail=''):
        nonlocal ok
        print(('PASS ' if cond else 'FAIL ') + name + ('  ' + detail if detail else '')); ok = ok and cond
    try:
        if not os.path.exists(tpath):
            open(tpath, 'w').write('hello-x3-transfer\n'); made_test = True
        x = X3()
        cmdline = x.run('cat /proc/cmdline')
        chk('stock A slot (root=/dev/mtdblock5, bootflag=0)', 'root=/dev/mtdblock5' in cmdline and 'bootflag=0' in cmdline)
        mtd = x.run('cat /proc/mtd')
        for n in ('"KernelB"','"RootfsB"','"RootfsB_Data"','"flagA"','"flagB"'):
            chk('mtd has '+n, n in mtd)
        devs = x.run('ls -l /dev/mtdblock1 /dev/mtdblock2 /dev/mtdblock7 /dev/mtdblock10 /dev/mtd1ro /dev/mtd2ro /dev/mtd3ro /dev/mtd6ro /dev/mtd7ro /dev/mtd10ro')
        chk('mtdblock + mtdXro devices', all(('/dev/mtdblock%d'%i) in devs for i in (1,2,7,10)) and all(('/dev/mtd%dro'%i) in devs for i in (1,2,3,6,7,10)), devs.replace('\n',' ')[:200])
        sh = read_shas(x, ['/dev/mtd1ro','/dev/mtd2ro','/dev/mtd3ro','/dev/mtd6ro','/dev/mtd7ro','/dev/mtd10ro'])
        chk('flagA full == stock A', sh.get('/dev/mtd1ro')==SHA_A_FLAG_FULL, sh.get('/dev/mtd1ro','?'))
        chk('flagB full == stock A', sh.get('/dev/mtd2ro')==SHA_A_FLAG_FULL, sh.get('/dev/mtd2ro','?'))
        chk('KernelA == stock (A slot intact)', sh.get('/dev/mtd3ro')==SHA_KERNELA, sh.get('/dev/mtd3ro','?'))
        chk('RootfsA == stock (A slot intact)', sh.get('/dev/mtd6ro')==SHA_ROOTFSA, sh.get('/dev/mtd6ro','?'))
        chk('KernelB == stock B (unmodified)', sh.get('/dev/mtd7ro')==SHA_KERNELB, sh.get('/dev/mtd7ro','?'))
        chk('RootfsB == stock B (unmodified)', sh.get('/dev/mtd10ro')==SHA_ROOTFSB, sh.get('/dev/mtd10ro','?'))
        bf = x.run('cat /proc/driver/fhdrv_kdrv/bootflag | tr "\\n" " "')
        chk('bootflag proc = kernel 0 / rootfs 0 / app 0', bool(re.search(r'kernel\s+0', bf) and re.search(r'rootfs\s+0', bf) and re.search(r'app\s+0', bf)), bf.strip())
        mem = x.run('cat /proc/meminfo | head -2')
        m = re.search(r'MemFree:\s+(\d+)', mem)
        chk('MemFree >= 150 MB (need ~35MB in /tmp)', bool(m) and int(m.group(1)) > 150000, (m.group(0) if m else mem.strip()))
        pw = x.run("ping -c1 -W1 -s 16 %s >/dev/null 2>&1; echo rc=$?" % lip)
        chk('X3 can reach host %s' % lip, 'rc=0' in pw)
        wg = x.run("LD_LIBRARY_PATH=/fhrom/lib /fhrom/bin/wget -q -O /tmp/_t %s/test.txt && cat /tmp/_t; rm -f /tmp/_t" % http_base(a.port))
        chk('http download from host :%d works' % a.port, 'hello-x3-transfer' in wg)
    finally:
        if x is not None:
            x.close()
        if made_test:
            try: os.remove(tpath)
            except Exception: pass
    print('PREFLIGHT', 'PASS' if ok else 'FAIL'); sys.exit(0 if ok else 1)

def download_to_x3(x, base, names):
    for f in names:
        out = x.run("LD_LIBRARY_PATH=/fhrom/lib /fhrom/bin/wget -q -O /tmp/%s %s/%s; sha256sum /tmp/%s" % (f, base, f, f), 180)
        m = re.search(r'^([0-9a-f]{64})\s+\S+', out, re.M)
        got = m.group(1) if m else ''
        print('  downloaded', f, 'sha256', got)
        yield f, got

def write_partition(x, dev, src, blocks):
    print('== write %s <- %s (%d x %d bytes) ...' % (dev, src, blocks, BLK))
    out = x.run("dd if=%s of=%s bs=%d conv=notrunc 2>&1; sync; echo WRC=$?" % (src, dev, BLK), 420)
    print('  ' + out.strip().replace('\n',' | ')[-300:])

def check_ro(x, dev, expect, label):
    got = read_shas(x, [dev]).get(dev, '')
    print('  %s %s sha256=%s expect=%s %s' % (label, dev, got, expect, 'OK' if got==expect else 'MISMATCH'))
    return got == expect

def stage1_flag(a):
    """只写 flagB（不生效，因为 U-Boot 先读 flagA）→ 重启应仍进 A。零切换风险 dry-run。"""
    exp, info = check_local_images(a.outdir)
    x = X3()
    try:
        cmdline = x.run('cat /proc/cmdline')
        if 'root=/dev/mtdblock5' not in cmdline or 'bootflag=0' not in cmdline:
            sys.exit('ABORT: not on stock A')
        base = http_base(a.port)
        for f, got in download_to_x3(x, base, ['flag-B.bin']):
            if not got: sys.exit('ABORT: flag-B download failed')
        sh = read_shas(x, ['/dev/mtd1ro','/dev/mtd2ro'])
        if sh.get('/dev/mtd1ro')!=SHA_A_FLAG_FULL or sh.get('/dev/mtd2ro')!=SHA_A_FLAG_FULL:
            sys.exit('ABORT: flags not stock A before stage1: %s' % sh)
        write_partition(x, '/dev/mtdblock2', '/tmp/flag-B.bin', 1)
        if not check_ro(x, '/dev/mtd2ro', SHA_B_FLAG_FULL, 'flagB'):
            sys.exit('ABORT: flagB readback mismatch')
        if not check_ro(x, '/dev/mtd1ro', SHA_A_FLAG_FULL, 'flagA'):
            sys.exit('ABORT: flagA changed unexpectedly')
        print('stage1 OK: flagB=B, flagA=A (still boots A).')
        if a.reboot:
            try: x.run('sync; reboot', 10)
            except Exception: pass
            print('rebooted; wait 60-90s then run postcheck --mode stock (expect still A: root=/dev/mtdblock5, bootflag=0)')
    finally: x.close()

def flash(a):
    exp, info = check_local_images(a.outdir)
    print('local images OK:', info)
    x = X3()
    try:
        cmdline = x.run('cat /proc/cmdline')
        if 'root=/dev/mtdblock5' not in cmdline or 'bootflag=0' not in cmdline:
            sys.exit('ABORT: not on stock A slot; refusing to write')
        sh = read_shas(x, ['/dev/mtd1ro','/dev/mtd2ro','/dev/mtd3ro','/dev/mtd6ro'])
        if sh.get('/dev/mtd3ro')!=SHA_KERNELA or sh.get('/dev/mtd6ro')!=SHA_ROOTFSA:
            sys.exit('ABORT: A slot not stock (mtd3/mtd6 mismatch): %s' % sh)
        print('A slot intact (mtd3/mtd6 sha OK).')
        base = http_base(a.port)
        want = {'KernelB.pad': exp['kernel'], 'RootfsB.pad': exp['rootfs']}
        for f, got in download_to_x3(x, base, ['KernelB.pad','RootfsB.pad']):
            if got != want[f]: sys.exit('ABORT: download sha mismatch for %s' % f)
        for f, got in download_to_x3(x, base, ['flag-B.bin','flag-A.bin']):
            if not got: sys.exit('ABORT: flag download failed')
        # backup flags to /tmp (also host has x3_dump)
        b = x.run("dd if=/dev/mtdblock1 of=/tmp/x3_backup_flagA.orig bs=512 count=1 2>/dev/null; dd if=/dev/mtdblock2 of=/tmp/x3_backup_flagB.orig bs=512 count=1 2>/dev/null; od -An -tx1 -N16 /tmp/x3_backup_flagA.orig | tr -d ' \\n'; echo; od -An -tx1 -N16 /tmp/x3_backup_flagB.orig | tr -d ' \\n'")
        print('flag backups (16B):', b.replace('\n',' ')[:120])
        # 1) KernelB
        write_partition(x, '/dev/mtdblock7', '/tmp/KernelB.pad', KERNEL_PART//BLK)
        if not check_ro(x, '/dev/mtd7ro', exp['kernel'], 'KernelB'): sys.exit('ABORT: KernelB readback mismatch; flags untouched')
        # 2) RootfsB
        write_partition(x, '/dev/mtdblock10', '/tmp/RootfsB.pad', ROOTFS_PART//BLK)
        if not check_ro(x, '/dev/mtd10ro', exp['rootfs'], 'RootfsB'): sys.exit('ABORT: RootfsB readback mismatch; flags untouched')
        # 3) flagB first (inactive), then flagA (commit)
        write_partition(x, '/dev/mtdblock2', '/tmp/flag-B.bin', 1)
        if not check_ro(x, '/dev/mtd2ro', SHA_B_FLAG_FULL, 'flagB'): sys.exit('ABORT: flagB readback mismatch; flagA untouched')
        write_partition(x, '/dev/mtdblock1', '/tmp/flag-B.bin', 1)
        if not check_ro(x, '/dev/mtd1ro', SHA_B_FLAG_FULL, 'flagA'): sys.exit('ABORT: flagA readback mismatch (flagB=B, flagA old -> still A if flagA old valid)')
        # 4) verify A slot still intact after writes
        sh2 = read_shas(x, ['/dev/mtd3ro','/dev/mtd6ro'])
        if sh2.get('/dev/mtd3ro')!=SHA_KERNELA or sh2.get('/dev/mtd6ro')!=SHA_ROOTFSA:
            sys.exit('ABORT: A slot changed after writes?!')
        print('ALL WRITES VERIFIED: KernelB + RootfsB + flagA/flagB = B slot; A slot untouched.')
        if a.reboot:
            try: x.run('sync; reboot', 10)
            except Exception: pass
            print('reboot issued; wait >=140-150s (5G CAC/2.4G delay) then run: postcheck --mode openwrt --tclinux <five from x3_verify_out.py; M6 #5 = 0x454950,0x6d5c,0x44d87f,0xcc,0x5d5742>')
        else:
            print('NOT rebooting (use --reboot or reboot manually).')
    finally: x.close()

def write_test(a):
    """实证 /dev/mtdblock7、mtdblock10 可 O_RDWR 写且落 flash：只动 B 槽未使用的尾部块，写完恢复 0xFF 并校验整分区 sha。
    KernelB 尾部块 39 (0x4E0000..0x500000)；RootfsB 尾部块 223 (0x1BE0000..0x1C00000)；A 槽不动。
    若 outdir 缺 ffblock.bin（131072 字节全 0xFF），本函数临时生成并在结束时删除。"""
    x = None
    ffp = os.path.join(a.outdir, 'ffblock.bin')
    made_ff = False
    try:
        if not os.path.exists(ffp):
            open(ffp, 'wb').write(b'\xff' * 131072); made_ff = True
        x = X3()
        cmdline = x.run('cat /proc/cmdline')
        if 'root=/dev/mtdblock5' not in cmdline: sys.exit('ABORT: not on stock A')
        base = http_base(a.port)
        tests = [('/dev/mtdblock7','/dev/mtd7ro',39,SHA_KERNELB,'KernelB'), ('/dev/mtdblock10','/dev/mtd10ro',223,SHA_ROOTFSB,'RootfsB')]
        for dev, ro, blk, stock_sha, label in tests:
            sh = read_shas(x, [ro]).get(ro)
            if sh != stock_sha: sys.exit('ABORT: %s not stock before test (%s)' % (label, sh))
            off = blk*131072
            # write 128K zeros to the tail block
            out = x.run("dd if=/dev/zero of=%s bs=131072 seek=%d count=1 conv=notrunc 2>&1; sync; echo WRC=$?" % (dev, blk), 120)
            print(label, 'zero-write:', out.strip().replace('\n',' | ')[-200:])
            sh1 = read_shas(x, [ro]).get(ro)
            # restore 128K 0xFF
            out = x.run("LD_LIBRARY_PATH=/fhrom/lib /fhrom/bin/wget -q -O /tmp/ffblock.bin %s/ffblock.bin && dd if=/tmp/ffblock.bin of=%s bs=131072 seek=%d count=1 conv=notrunc 2>&1; sync; echo WRC=$?" % (base, dev, blk), 120)
            print(label, 'ff-restore:', out.strip().replace('\n',' | ')[-200:])
            sh2 = read_shas(x, [ro]).get(ro)
            print('  %s stock=%s  after-zero=%s  after-restore=%s  changed=%s restored=%s' % (label, stock_sha[:12], (sh1 or '?')[:12], (sh2 or '?')[:12], sh1 != stock_sha, sh2 == stock_sha))
            if sh1 == stock_sha: sys.exit('ABORT: %s write did not take effect (readback unchanged)' % label)
            if sh2 != stock_sha: sys.exit('ABORT: %s tail restore failed; B tail block may be non-FF now (B not active; re-check before flashing)' % label)
        print('WRITE-TEST PASS: mtdblock7/mtdblock10 O_RDWR 写入生效、mtdXro 读回可见、尾部已恢复 0xFF。')
    finally:
        if x is not None:
            x.close()
        if made_ff:
            try: os.remove(ffp)
            except Exception: pass

def rollback(a):
    """把 flagA/flagB 写回 A 槽（整 512B sector，00x12 84 2a 39 90 + 496x0xFF）。
    两阶段：① 下载 /tmp/flag-A.bin 并校验 sha=250e4347…（**写前**）；② dd 写 mtdblock1/2 + 校验 mtd1ro/2ro 整分区 sha=28c910a5…。
    优先 SSH（OpenWrt：wget/uclient-fetch）；失败则 telnet+su（原厂；先开后门）。"""
    base = http_base(a.port)
    def run_cmd(cmd):
        try:
            rc, out = ssh_run(cmd, 60)
            if rc == 0: return 'ssh', out
        except Exception:
            pass
        try:
            x = X3()
            try:
                return 'telnet', x.run(cmd, 60)
            finally:
                x.close()
        except Exception as e:
            return None, 'ERR %r' % (e,)
    dl = ("cd /tmp; (wget -q -O /tmp/flag-A.bin %(b)s/flag-A.bin 2>/dev/null || uclient-fetch -q -O /tmp/flag-A.bin %(b)s/flag-A.bin 2>/dev/null || "
          "LD_LIBRARY_PATH=/fhrom/lib /fhrom/bin/wget -q -O /tmp/flag-A.bin %(b)s/flag-A.bin); "
          "sha256sum /tmp/flag-A.bin") % {'b': base}
    via, out = run_cmd(dl)
    print('rollback stage1 (download+verify) via %s:' % via); print(out.strip()[-300:])
    if via is None or SHA_FLAG_A_SECTOR not in out:
        sys.exit('ABORT: flag-A.bin download/sha check failed BEFORE any write (expect %s); flags untouched' % SHA_FLAG_A_SECTOR[:16])
    wr = ("dd if=/tmp/flag-A.bin of=/dev/mtdblock1 bs=512 count=1 conv=notrunc 2>/dev/null; sync; "
          "dd if=/tmp/flag-A.bin of=/dev/mtdblock2 bs=512 count=1 conv=notrunc 2>/dev/null; sync; "
          "sha256sum /dev/mtd1ro /dev/mtd2ro")
    via2, out2 = run_cmd(wr)
    print('rollback stage2 (write+verify) via %s:' % via2); print(out2.strip()[-500:])
    if via2 is None or out2.count(SHA_A_FLAG_FULL) < 2:
        sys.exit('ABORT: rollback write/verify failed: mtd1ro/mtd2ro sha != %s (flag-A.bin was verified 250e…; check device state; if flags are invalid U-Boot falls back to A)' % SHA_A_FLAG_FULL[:16])
    print('rollback flags to A done (flagA then flagB both = A; both readback shas OK).')
    if a.reboot:
        if via2 == 'ssh':
            try: ssh_run('sync; reboot', 10)
            except Exception: pass
        else:
            try:
                x = X3(); x.run('sync; reboot', 10); x.close()
            except Exception: pass
        print('reboot issued; wait 60-90s; after reboot telnet needs backdoor re-enable (postcheck --mode auto/stock does it automatically)')

def stockB(a):
    """演练：只切 flag 到原厂 B 槽（不改镜像）——写 flagB 再写 flagA（提交）→ 重启应进原厂 B（2023-06 内核）。
    验证后必须 `rollback` 回 A。"""
    x = X3()
    try:
        cmdline = x.run('cat /proc/cmdline')
        if 'root=/dev/mtdblock5' not in cmdline or 'bootflag=0' not in cmdline:
            sys.exit('ABORT: not on stock A')
        sh = read_shas(x, ['/dev/mtd3ro','/dev/mtd6ro','/dev/mtd7ro','/dev/mtd10ro'])
        if sh.get('/dev/mtd3ro')!=SHA_KERNELA or sh.get('/dev/mtd6ro')!=SHA_ROOTFSA:
            sys.exit('ABORT: A slot not stock')
        if sh.get('/dev/mtd7ro')!=SHA_KERNELB or sh.get('/dev/mtd10ro')!=SHA_ROOTFSB:
            sys.exit('ABORT: B slot images are NOT stock (custom images already written?); refusing stock-B drill')
        base = http_base(a.port)
        for f, got in download_to_x3(x, base, ['flag-B.bin']):
            if not got: sys.exit('ABORT: flag-B download failed')
        write_partition(x, '/dev/mtdblock2', '/tmp/flag-B.bin', 1)
        if not check_ro(x, '/dev/mtd2ro', SHA_B_FLAG_FULL, 'flagB'): sys.exit('ABORT: flagB readback mismatch')
        write_partition(x, '/dev/mtdblock1', '/tmp/flag-B.bin', 1)
        if not check_ro(x, '/dev/mtd1ro', SHA_B_FLAG_FULL, 'flagA'): sys.exit('ABORT: flagA readback mismatch')
        print('stock-B drill: flags set to B (images untouched = stock B).')
        if a.reboot:
            try: x.run('sync; reboot', 10)
            except Exception: pass
            print('rebooted; wait 60-90s; postcheck --mode stock should show kernel 4.4.115 2023-06-30, root=/dev/mtdblock9, bootflag=1; then run rollback --reboot to return to A')
    finally: x.close()

def postcheck(a):
    """重启后检查：TCP 端口探测（本机 ping 无权限）；OpenWrt 走 SSH(key)，原厂走 telnet 后门（自动开）。
    OpenWrt 有 SSH + uhttpd(80)、无 telnetd；原厂无 22 端口。auto：先看 22/23/80，22 开即 OpenWrt，否则原厂。"""
    def wait_any(ports, secs=90):
        t0 = time.time()
        while time.time() - t0 < secs:
            for p in ports:
                if tcp_open(HOST, p, 2): return p
            time.sleep(3)
        return None
    mode = a.mode
    if mode == 'auto':
        p = wait_any([22, 23, 80], 90)
        if p is None:
            print('port 22/23/80: CLOSED'); sys.exit(1)
        if p == 22:
            mode = 'openwrt'
        else:
            mode = 'stock'
        print('auto-detect: port %d open -> %s' % (p, mode))
    if mode == 'openwrt':
        p = wait_any([22], 90)
        print('port 22 (ssh):', 'OPEN' if p else 'CLOSED')
        if not p: sys.exit(1)
        # 等持久 overlay 就绪：首启 S95done 才做 jffs2_switch（晚于 S19dropbear/S50uhttpd），期间可能仍 tmpfs；
        # 轮询 mount 直到 overlayfs:/overlay + jffs2 出现（最多 75s）。
        def sh(cmd, t=60):
            r = subprocess.run(['ssh','-i',os.environ.get('X3_SSH_KEY', '/tmp/x3_ssh_key'),'-o','StrictHostKeyChecking=no','-o','UserKnownHostsFile=/dev/null',
                                '-o','ConnectTimeout=6','-o','BatchMode=yes','root@'+HOST, cmd], capture_output=True, text=True, timeout=t)
            return r.returncode, r.stdout + (r.stderr or '')
        ov = False
        for i in range(38):
            rc, o = sh('grep -q "overlayfs:/overlay" /proc/mounts && grep -q jffs2 /proc/mounts && echo OVERLAY_READY')
            if 'OVERLAY_READY' in o:
                ov = True; break
            time.sleep(2)
        print('overlay ready:', 'YES' if ov else 'NO (timeout; maybe first-boot jffs2 still switching)')
        cmd = ('cat /proc/cmdline; echo ---; uname -a; echo ---; cat /proc/version; echo ---; cat /proc/mtd; echo ---; '
               'ip addr; echo ---; ifconfig 2>/dev/null | head -40; echo ---; '
               'for i in /sys/class/net/*/address; do echo $i $(cat $i); done; echo ---; '
               'cat /proc/mounts | grep -E "overlay|/rom|/tmp/root|squashfs|jffs2"; echo ---; '
               'touch /etc/_wtest 2>/dev/null && rm -f /etc/_wtest && echo etc_writable || echo etc_READONLY; echo ---; '
               'ls -l /dev/mtd1ro /dev/mtd2ro /dev/mtdblock1 /dev/mtdblock2 2>&1; echo ---; '
               'sha256sum /dev/mtd1ro /dev/mtd2ro 2>&1; echo ---; '
               'ls /sys/class/ieee80211 2>/dev/null; echo ---; '
               'dmesg | grep -iE "mount_root|overlay|squashfs|jffs2|mt7530|eth|pcie|mt7915|nand|mtd" | tail -40')
        rc, out = sh(cmd, 60)
        print(out)
        checks = []
        def c(name, cond, detail=''):
            checks.append((name, bool(cond), detail)); print(('PASS ' if cond else 'FAIL ') + name + ('  ' + detail if detail else ''))
        c('SSH reachable', rc == 0, 'rc=%d' % rc)
        c('cmdline root=/dev/mtdblock9 & bootflag=1', 'root=/dev/mtdblock9' in out and 'bootflag=1' in out)
        c('kernel 6.18', '6.18' in out)
        c('mtd9 RootfsB_Data present', 'RootfsB_Data' in out)
        c('mtd rootfs_data present', 'rootfs_data' in out)
        c('br-lan %s' % HOST, (HOST in out or ('192.168.1.13' in out if HOST.endswith('.13') else '192.168.1.14' in out)))
        c('persistent overlay (overlayfs:/overlay + jffs2)', ('overlayfs:/overlay' in out and 'jffs2' in out), 'mount=%s' % ('overlayfs:/overlay+jffs2' if ('overlayfs:/overlay' in out and 'jffs2' in out) else ('tmpfs/ramoverlay' if '/tmp/root' in out else 'unknown')))
        c('etc writable (overlay)', 'etc_writable' in out)
        c('mtd1ro/mtd2ro B-flag sha', out.count(SHA_B_FLAG_FULL) >= 2, 'expect %s' % SHA_B_FLAG_FULL[:12])
        _macs = re.findall(r'link/ether\s+([0-9a-f]{2}(?::[0-9a-f]{2}){5})', out.lower())
        _want_mac = os.environ.get('X3_LAN_MAC', '').lower()
        c('mac lan1/gdm (valid link/ether)%s' % (' == X3_LAN_MAC' if _want_mac else ''),
          len(_macs) >= 2 and (not _want_mac or _want_mac in _macs),
          'found=%s' % (','.join(_macs[:4]) or 'none'))
        exp_tcl = getattr(a, 'tclinux', None) or os.environ.get('X3_TCLINUX') or FIVE
        c('cmdline tclinux_info B', exp_tcl in out, 'expect %s%s' % (exp_tcl, ' (当前默认 FIVE)' if exp_tcl == FIVE else ''))
        # ---- Web / LuCI（带重试；首启 jffs2 切换窗口内偶发瞬时错误）----
        wait_any([80], 30)
        def _http(u):
            last = (0, {}, '')
            for _ in range(5):
                try:
                    r = urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'x3-postcheck'}), timeout=8)
                    return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read().decode('utf-8', 'replace')
                except urllib.error.HTTPError as e:
                    return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read().decode('utf-8', 'replace')
                except Exception as e:
                    last = (0, {}, '%s: %s' % (type(e).__name__, e)); time.sleep(2)
            return last
        st1, _, b1 = _http('http://%s/' % HOST)
        st2, h2, b2 = _http('http://%s/cgi-bin/luci/' % HOST)
        idx_ok = (st1 == 200 and 'luci' in b1.lower())
        login_ok = (st2 == 403 and h2.get('x-luci-login-required') == 'yes' and ('luci' in b2.lower() or 'luci_username' in b2))
        c('HTTP 80 LuCI page', idx_ok and login_ok, '/=%d(LuCI=%s) /cgi-bin/luci/=%d(hdr=%s loginpage=%s)' % (st1, 'luci' in b1.lower(), st2, h2.get('x-luci-login-required'), 'luci' in b2.lower() or 'luci_username' in b2))
        # ubus session 登录（root/admin）+ 本机 index GET；带重试
        def _ubus(user, pw):
            last = ''
            for _ in range(4):
                r = subprocess.run(['ssh','-i',os.environ.get('X3_SSH_KEY', '/tmp/x3_ssh_key'),'-o','StrictHostKeyChecking=no','-o','UserKnownHostsFile=/dev/null',
                                    '-o','ConnectTimeout=6','-o','BatchMode=yes','root@'+HOST,
                                    "ubus call session login '{\"username\":\"%s\",\"password\":\"%s\"}' 2>&1 | grep -o ubus_rpc_session | head -1" % (user, pw)], capture_output=True, text=True, timeout=30)
                last = (r.stdout or '') + (r.stderr or '')
                if 'ubus_rpc_session' in last: break
                time.sleep(2)
            return last
        if OPENWRT_ROOT_PW:
            o2 = _ubus('root', OPENWRT_ROOT_PW)
            c('LuCI login (ubus session root)', 'ubus_rpc_session' in o2, 'pw=%s (若已改 root 口令设 X3_ROOT_PW)' % ('env/default' if OPENWRT_ROOT_PW else 'unset'))
        else:
            print('SKIP LuCI login (ubus session root): set X3_ROOT_PW to enable')
        o_l = ''
        for _ in range(4):
            _, o_l = sh('wget -q -O /tmp/_luci_pc.html http://127.0.0.1/ 2>/dev/null; grep -oi luci /tmp/_luci_pc.html 2>/dev/null | head -1; rm -f /tmp/_luci_pc.html')
            if 'luci' in o_l.lower(): break
            time.sleep(2)
        c('uhttpd local GET / (index)', 'luci' in o_l.lower())
        if OPENWRT_ADMIN_PW:
            o3 = _ubus('admin', OPENWRT_ADMIN_PW)
            c('LuCI login (ubus session admin/<X3_ADMIN_PW>)', 'ubus_rpc_session' in o3)
            # 真实 HTTP 表单登录（POST /cgi-bin/luci/ → 302+cookie → 200 管理页；带重试）
            login_ok2 = False; detail = ''
            for _ in range(4):
                try:
                    import http.cookiejar as _cj
                    cj = _cj.CookieJar()
                    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
                    data = ('luci_username=admin&luci_password=%s' % OPENWRT_ADMIN_PW).encode()
                    req = urllib.request.Request('http://%s/cgi-bin/luci/' % HOST, data=data, headers={'Content-Type': 'application/x-www-form-urlencoded', 'User-Agent': 'x3-postcheck'})
                    with op.open(req, timeout=10) as r4:
                        body4 = r4.read().decode('utf-8', 'replace'); st4 = r4.status
                    login_ok2 = (st4 == 200 and len(body4) > 1000 and ('luci' in body4.lower() or 'admin' in body4.lower()))
                    detail = 'status=%d len=%d cookies=%d' % (st4, len(body4), len(list(cj)))
                    if login_ok2: break
                except Exception as e:
                    detail = '%s: %s' % (type(e).__name__, e)
                time.sleep(2)
            c('LuCI HTTP form login (admin/<X3_ADMIN_PW>)', login_ok2, detail)
        else:
            print('SKIP LuCI admin checks (ubus + HTTP form): set X3_ADMIN_PW to enable')
        # ---- M3（fork 6.18.64：WED/NPU/PPE/thermal/cpufreq/iperf3）条件检查：仅当检测到 M3 特征（6.18.64 或 NPU 固件）时追加 ----
        m3cmd = ('cat /proc/version; echo ---; echo WEDPARAM:$(cat /sys/module/mt7915e/parameters/wed_enable 2>/dev/null); echo NPUPARAM:$(cat /sys/module/mt7915e/parameters/npu_rx 2>/dev/null); echo ---; '
                 'ls /lib/firmware/airoha 2>/dev/null; echo ---; '
                 'mount | grep -q " /sys/kernel/debug " || mount -t debugfs none /sys/kernel/debug 2>/dev/null; '
                 'echo NPUDBG:$(ls /sys/kernel/debug/airoha_npu 2>/dev/null | tr "\\n" ","); echo ---; '
                 'echo WEDDBG:$(ls -d /sys/kernel/debug/wed* 2>/dev/null | tr "\\n" ","); echo ---; '
                 'dmesg | grep -iE "NPU fw version|NPU RX|registered WED|PPE offload|WED|WDMA|airoha_npu|OpenNPU|mt7915_npu|firmware|Hardware flow offloading" | tail -40; echo ---; logread 2>/dev/null | grep -i "Hardware flow offloading" | tail -3; echo ---; '
                 'cat /sys/kernel/debug/airoha_npu/status 2>/dev/null | head -20; echo ---; '
                 'echo THERM:$(cat /sys/class/thermal/thermal_zone0/temp 2>/dev/null); echo ---; '
                 'echo CPUF:$(ls /sys/devices/system/cpu/cpu0/cpufreq 2>/dev/null | tr "\\n" ","); echo ---; '
                 'echo IPERF:$(which iperf3 2>/dev/null); echo ---; '
                 'echo WIFI:$(iw dev 2>/dev/null | grep -oE "phy[01]-ap0" | sort -u | tr "\\n" ","); echo ---; '
                 'echo W40:$(iw dev phy0-ap0 info 2>/dev/null | grep -oE "width: [0-9]+ MHz"); echo ---; '
                 'echo W80:$(iw dev phy1-ap0 info 2>/dev/null | grep -oE "width: [0-9]+ MHz"); echo ---; '
                 'echo HAPD:$(ubus list 2>/dev/null | grep -c "^hostapd$"); echo ---; '
                 'echo WPAS:$(ubus list 2>/dev/null | grep -c "^wpa_supplicant$"); echo ---; '
                 'echo WPAPROC:$(ps 2>/dev/null | grep -c "[w]pa_supplicant"); echo ---; '
                 'echo X3MODE:$(/usr/sbin/x3-mode status 2>/dev/null | head -1); echo ---; '
                 'echo X3PEND:$([ -e /root/x3-mode-pending ] && echo yes || echo no); echo ---; '
                 'echo X3RCD:$(ls /etc/rc.d/S99x3-mode /etc/rc.d/K99x3-mode 2>/dev/null | wc -l); echo ---; '
                 'echo GUEST:$(uci -q get wireless.guest_radio0.ssid)/$(uci -q get wireless.guest_radio0.disabled),$(uci -q get wireless.guest_radio1.ssid)/$(uci -q get wireless.guest_radio1.disabled); echo ---; '
                 'echo KV:$(uci -q get wireless.default_radio0.ieee80211k)/$(uci -q get wireless.default_radio0.bss_transition),$(uci -q get wireless.default_radio1.ieee80211k)/$(uci -q get wireless.default_radio1.bss_transition); echo ---; '
                 'echo STAIF:$(iw dev 2>/dev/null | grep -c "Interface.*sta"); echo ---; nft list flowtables 2>/dev/null')
        rc3, o3b = sh(m3cmd, 40)
        is_m3 = ('6.18.64' in o3b) or ('en7523_kite_npu' in o3b)
        if is_m3:
            c('M3 kernel 6.18.64', '6.18.64' in o3b)
            c('M3 NPU firmware in rootfs (en7523_kite_npu_rv32/data)', 'en7523_kite_npu_rv32.bin' in o3b and 'en7523_kite_npu_data.bin' in o3b)
            c('M3 mt7915e params (npu_rx=N; wed_enable=Y)', (('NPUPARAM:N' in o3b) or ('NPUPARAM:0' in o3b)) and (('WEDPARAM:Y' in o3b) or ('WEDPARAM:1' in o3b)), 'wed=%s npu_rx=%s' % (re.search(r'WEDPARAM:([^\n]*)', o3b).group(1).strip() if re.search(r'WEDPARAM:([^\n]*)', o3b) else 'n/a', re.search(r'NPUPARAM:([^\n]*)', o3b).group(1).strip() if re.search(r'NPUPARAM:([^\n]*)', o3b) else 'n/a'))
            c('M3 NPU fw version / NPU active (dmesg/status)', ('NPU fw version' in o3b) or bool(re.search(r'firmware:\s*v\d', o3b)) or ('NPU RX' in o3b and 'registered WED' in o3b) or ('PPE Initialization completed successfully' in o3b and 'NPU RX' in o3b), 'dmesg/status')
            c('M3 NPU RX init (npu_rx=0: model/NPU RX log only)', 'NPU RX' in o3b, 'npu_rx=%s' % (re.search(r'NPUPARAM:([^\n]*)', o3b).group(1).strip() if re.search(r'NPUPARAM:([^\n]*)', o3b) else 'n/a'))
            c('M3 WED registered (dmesg)', 'registered WED' in o3b)
            if 'CPU-direct' in o3b:
                c('M3 PPE offload setup (route-mode only)', False, 'CPU-direct fallback (NPU not ready)')
            elif 'PPE offload setup completed successfully' in o3b:
                c('M3 PPE offload setup (route-mode only)', True, 'successfully (NPU)')
            else:
                c('M3 PPE offload setup (route-mode only)', True, 'not-triggered (AP/bridge no forward; verify in routed mode)')
            ft_ok = bool(re.search(r'flowtable\s+ft\b', o3b)) and ('flags offload' in o3b)
            c('M3 flowtable ft flags offload', ft_ok, 'devices/flags')
            c('M3 no fw4 software fallback (no Hardware flow offloading)', 'Hardware flow offloading' not in o3b, 'dmesg/logread')
            npud = (re.search(r'NPUDBG:([^\n]*)', o3b).group(1) if re.search(r'NPUDBG:([^\n]*)', o3b) else '')
            c('M3 NPU debugfs (status/counters)', ('status' in npud and 'counters' in npud), 'NPUDBG=' + npud[:60])
            wedd = (re.search(r'WEDDBG:([^\n]*)', o3b).group(1) if re.search(r'WEDDBG:([^\n]*)', o3b) else '')
            c('M3 WED debugfs (wed0/wed1)', ('wed' in wedd), 'WEDDBG=' + wedd[:60])
            c('M3 thermal_zone0 temp', bool(re.search(r'THERM:(\d{4,6})', o3b)), (re.search(r'THERM:(\d{4,6})', o3b).group(1) + ' mC') if re.search(r'THERM:(\d{4,6})', o3b) else 'missing')
            cpuf = (re.search(r'CPUF:([^\n]*)', o3b).group(1) if re.search(r'CPUF:([^\n]*)', o3b) else '')
            c('M3 cpufreq present', ('scaling_governor' in cpuf), 'CPUF=' + cpuf[:60])
            c('M3 iperf3 present', bool(re.search(r'IPERF:(\S*iperf3)', o3b)), (re.search(r'IPERF:(\S*iperf3)', o3b).group(1) if re.search(r'IPERF:(\S*iperf3)', o3b) else 'missing'))
            wifi = (re.search(r'WIFI:([^\n]*)', o3b).group(1) if re.search(r'WIFI:([^\n]*)', o3b) else '')
            c('M3 WiFi APs up (phy0-ap0/phy1-ap0)', ('phy0-ap0' in wifi and 'phy1-ap0' in wifi), 'WIFI=' + wifi[:40])
            c('M3 WiFi widths (2.4G 40MHz / 5G 80 or 160MHz)', ('W40:width: 40 MHz' in o3b and ('W80:width: 80 MHz' in o3b or 'W80:width: 160 MHz' in o3b)), '2.4G=%s 5G=%s' % ((re.search(r'W40:([^\n]*)', o3b).group(1).strip() if re.search(r'W40:([^\n]*)', o3b) else 'n/a'), (re.search(r'W80:([^\n]*)', o3b).group(1).strip() if re.search(r'W80:([^\n]*)', o3b) else 'n/a')))
            c('M3 hostapd ubus object', bool(re.search(r'HAPD:([1-9]\d*)', o3b)), 'count=%s' % (re.search(r'HAPD:(\d+)', o3b).group(1) if re.search(r'HAPD:(\d+)', o3b) else 'n/a'))
            c('M3e wpa_supplicant ubus object', bool(re.search(r'WPAS:([1-9]\d*)', o3b)), 'WPAS=%s' % (re.search(r'WPAS:(\d+)', o3b).group(1) if re.search(r'WPAS:(\d+)', o3b) else 'n/a'))
            c('M3e wpa_supplicant process running', bool(re.search(r'WPAPROC:([1-9]\d*)', o3b)), 'WPAPROC=%s' % (re.search(r'WPAPROC:(\d+)', o3b).group(1) if re.search(r'WPAPROC:(\d+)', o3b) else 'n/a'))
            x3m = (re.search(r'X3MODE:([^\n]*)', o3b).group(1) if re.search(r'X3MODE:([^\n]*)', o3b) else '')
            c('M3e x3-mode present (status: ap)', ('ap' in x3m and 'router' not in x3m), 'X3MODE=' + x3m.strip()[:60])
            c('M3e x3-mode no pending auto-revert', 'X3PEND:no' in o3b)
            c('M3e x3-mode init/rc.d links (2)', bool(re.search(r'X3RCD:2\b', o3b)), 'X3RCD=%s' % (re.search(r'X3RCD:(\d+)', o3b).group(1) if re.search(r'X3RCD:(\d+)', o3b) else 'n/a'))
            g = re.search(r'GUEST:([^\n]*)', o3b)
            c('M3e guest SSIDs present & disabled', bool(g) and g.group(1).strip().endswith('/1') and '/1,' in g.group(1), 'GUEST=' + (g.group(1).strip() if g else 'n/a'))
            k = re.search(r'KV:([^\n]*)', o3b)
            c('M3e 802.11k/v enabled on AP ifaces', bool(k) and k.group(1).strip() == '1/1,1/1', 'KV=' + (k.group(1).strip() if k else 'n/a'))
            c('M3e no stale STA interface', 'STAIF:0' in o3b, 'STAIF=%s' % (re.search(r'STAIF:(\d+)', o3b).group(1) if re.search(r'STAIF:(\d+)', o3b) else 'n/a'))
        ok = all(x[1] for x in checks)
        print('POSTCHECK', 'PASS' if ok else 'FAIL', '(%d/%d)' % (sum(1 for x in checks if x[1]), len(checks)))
        sys.exit(0 if ok else 1)
    # stock
    p = wait_any([23, 80], 90)
    print('port 23/80:', 'OPEN' if p else 'CLOSED')
    if not p: sys.exit(1)
    if not tcp_open(HOST, 23, 2):
        print('enabling telnet backdoor ...', enable_telnet(HOST))
    try:
        x = X3()
    except Exception as e:
        print('POSTCHECK stock: cannot connect (telnet/backdoor):', type(e).__name__, e); sys.exit(1)
    try:
        outs = {}
        for c in ['cat /proc/cmdline', 'cat /proc/version', 'cat /proc/driver/fhdrv_kdrv/bootflag', 'cat /proc/mtd', 'ip addr 2>/dev/null || ifconfig | head -20', 'sha256sum /dev/mtd1ro /dev/mtd2ro 2>/dev/null']:
            o = x.run(c, 20); outs[c] = o
            print('=== ' + c); print(o[:1200])
        allout = '\n'.join(outs.values())
        slotA = 'root=/dev/mtdblock5' in allout and 'bootflag=0' in allout
        slotB = 'root=/dev/mtdblock9' in allout and 'bootflag=1' in allout
        print('POSTCHECK stock:', 'A slot (原厂 2024)' if slotA else ('B slot (原厂 2023 或自定义)' if slotB else 'UNKNOWN'))
        if '4.4.115' in allout and '2023' in allout: print('  version: stock B 2023-06 kernel')
        elif '4.4.115' in allout and '2024' in allout: print('  version: stock A 2024-04 kernel')
        sys.exit(0 if (slotA or slotB) else 1)
    finally:
        x.close()

if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    for name in ('preflight','write-test','stage1-flag','stockB','flash','rollback'):
        p = sub.add_parser(name); p.add_argument('--outdir', default='out'); p.add_argument('--port', type=int, default=9010)
        if name != 'preflight': p.add_argument('--reboot', action='store_true')
    p = sub.add_parser('postcheck'); p.add_argument('--mode', choices=['openwrt','stock','auto'], default='auto'); p.add_argument('--tclinux', default=None, help='expected B tclinux_info five (x3_verify_out.py 输出，M6 #5 = %s；不传则用内置旧默认)' % FIVE)
    for sp in sub.choices.values():
        sp.add_argument('--host', default=None, help='X3 管理 IP（默认 X3_HOST 环境变量或自动探测 192.168.1.13/192.168.1.14）')
        sp.add_argument('--http-ip', default=None, help='宿主机 HTTP 服务 IP（默认 X3_HTTP_IP 或自动探测出口 IP）')
        sp.add_argument('--http-base', default=None, help='完整 HTTP base URL（覆盖 --http-ip/--port）')
    a = ap.parse_args()
    if getattr(a, 'http_ip', None):
        os.environ['X3_HTTP_IP'] = a.http_ip
    if getattr(a, 'http_base', None):
        os.environ['X3_HTTP_BASE'] = a.http_base
    if getattr(a, 'host', None):
        HOST = a.host
    elif 'X3_HOST' in os.environ and os.environ['X3_HOST']:
        HOST = os.environ['X3_HOST']
    else:
        for cand in ('192.168.1.13', '192.168.1.14'):
            if tcp_open(cand, 22, 2) or tcp_open(cand, 23, 2) or tcp_open(cand, 80, 2):
                HOST = cand; break
    {'preflight': preflight, 'write-test': write_test, 'stage1-flag': stage1_flag, 'stockB': stockB, 'flash': flash, 'rollback': rollback, 'postcheck': postcheck}[a.cmd](a)
