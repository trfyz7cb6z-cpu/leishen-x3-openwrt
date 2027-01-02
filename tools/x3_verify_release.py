#!/usr/bin/env python3
"""校验发布物：out/ 与 release/ 的 SHA256SUMS、five、大小、与 pack.log 一致。
用法: x3_verify_release.py [--outdir out] [--release release/M6] [--five 0x454950,0x6d5c,0x44d87f,0xcc,0x5d5742]
退出码 0 = 全过；1 = 有失败。"""
import argparse, hashlib, os, re, sys

def sha256(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()

def check_sums(d):
    sm = os.path.join(d, 'SHA256SUMS.txt'); bad = []; n = 0
    if not os.path.isfile(sm):
        return ['missing ' + sm]
    for line in open(sm, encoding='utf-8'):
        line = line.strip()
        if not line: continue
        h, name = line.split(None, 1); name = name.strip()
        p = os.path.join(d, name)
        n += 1
        if not os.path.isfile(p): bad.append('missing file ' + name); continue
        if sha256(p) != h: bad.append('sha mismatch ' + name)
    if n == 0: bad.append('empty ' + sm)
    return bad

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--outdir', default='out'); ap.add_argument('--release', default='release/M6')
    ap.add_argument('--five', default='0x454950,0x6d5c,0x44d87f,0xcc,0x5d5742')
    a = ap.parse_args()
    fails = []
    for d in (a.outdir, os.path.join(a.outdir, 'build'), a.release):
        if os.path.isdir(d):
            fails += ['%s: %s' % (d, x) for x in check_sums(d)]
        else:
            fails.append('missing dir ' + d)
    # verify.log: RESULT PASS + five + data_len == root.squashfs 大小
    vl = os.path.join(a.outdir, 'verify.log')
    if not os.path.isfile(vl):
        fails.append('missing verify.log')
    else:
        t = open(vl, encoding='utf-8', errors='ignore').read()
        if 'RESULT: PASS' not in t:
            fails.append('verify.log not PASS')
        m = re.search(r"B tclinux_info five:\s*\[([^\]]+)\]", t)
        if not m:
            fails.append('verify.log: no five line')
        else:
            got = [x.strip().strip("'\"") for x in m.group(1).split(',')]
            want = [x.strip() for x in a.five.split(',')]
            if [g.lower() for g in got] != [w.lower() for w in want]:
                fails.append('five mismatch: verify.log %s vs expected %s' % (got, want))
        md = re.search(r'data_len=(0x[0-9a-fA-F]+)', t)
        rs = os.path.join(a.outdir, 'build', 'root.squashfs')
        if md and os.path.isfile(rs):
            if int(md.group(1), 16) != os.path.getsize(rs):
                fails.append('root.squashfs size != RootfsB data_len (%s)' % md.group(1))
        # release ↔ out 交叉断言（防错版发布）
        for f in ('KernelB.pad', 'RootfsB.pad', 'flag-A.bin', 'flag-B.bin'):
            ro = os.path.join(a.outdir, f); rr = os.path.join(a.release, f)
            if not (os.path.isfile(ro) and os.path.isfile(rr)):
                fails.append('release/out missing ' + f)
            elif sha256(ro) != sha256(rr):
                fails.append('release %s != out %s (%s vs %s)' % (f, f, sha256(rr)[:8], sha256(ro)[:8]))
        # release SHA256SUMS 必须覆盖 pad
        rsm = os.path.join(a.release, 'SHA256SUMS.txt')
        if os.path.isfile(rsm):
            txt = open(rsm, encoding='utf-8').read()
            for f in ('KernelB.pad', 'RootfsB.pad'):
                if f not in txt: fails.append('release SHA256SUMS missing ' + f)
        # 尺寸
        exp = {'KernelB.bin': 4541008, 'KernelB.pad': 5242880, 'RootfsB.bin': 6118070, 'RootfsB.pad': 29360128}
        for fn, sz in exp.items():
            fp = os.path.join(a.outdir, fn)
            if not os.path.isfile(fp) or os.path.getsize(fp) != sz:
                fails.append('size mismatch %s (want %d)' % (fn, sz))
    print('FAIL' if fails else 'OK', '- %d issues' % len(fails))
    for f in fails: print('  FAIL:', f)
    return 1 if fails else 0

if __name__ == '__main__':
    sys.exit(main())
