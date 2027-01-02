#!/usr/bin/env python3
"""校验 out/ 下最终镜像：按 U-Boot load_image 的真实读取方式模拟（只读 0x800 头 + 从 off_dt_strings 读 strings + 读 struct），
并核对 HDR2/FIT/sha1/lzma/rootfs data@0xcc/bytes_used/load=entry=0x80088000/分区上限/tclinux_info 五元组。
用法: python3 tools/x3_verify_out.py [--outdir out] [--image Image] [--dtb dtb]
"""
import argparse, hashlib, lzma, os, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from x3_image_pack import be, parse_kernel, parse_rootfs, flag_sector

def u32(b,o): return struct.unpack_from('<I',b,o)[0]

def fdt_lookup(fdt, strings, path, prop=None):
    """极简 FDT 遍历（用 RAM 中已读的 0x800 + struct + strings）；返回 (node_off, prop_off, prop_len)"""
    i = be(fdt, 8); end = i + be(fdt, 36); cur = []; nodes = {}
    while i + 4 <= len(fdt) and i < end:
        tok = be(fdt, i)
        if tok == 1:
            e = fdt.find(b'\0', i+4); cur.append(fdt[i+4:e].decode('latin1')); i = (e+1+3)&~3
        elif tok == 2:
            if cur: cur.pop()
            i += 4
        elif tok == 3:
            ln = be(fdt, i+4); no = be(fdt, i+8); i = (i+12+ln+3)&~3
        elif tok == 4: i += 4
        elif tok == 9: break
        else: break
    # 上面只做合法性；实际查找用线性扫描（struct 中 data 属性值可能跨出已读范围）
    return None

def uboot_kernel_check(fit, part_len, label):
    """模拟 load_image 对 kernel FIT：读 0x800；读 strings(off_strings,size_str)；struct 从 off_struct..；找 fdt@1/kernel@1 data"""
    errs = []
    if be(fit, 0) != 0xd00dfeed: return ['%s: FIT magic bad' % label]
    total = be(fit, 4); off_struct = be(fit, 8); off_str = be(fit, 12); size_str = be(fit, 32); size_struct = be(fit, 36)
    if total > part_len: errs.append('%s: FIT total %#x > partition' % (label, total))
    if off_str + size_str > len(fit): errs.append('%s: off_strings+size out of image' % label)
    strings = fit[off_str:off_str+size_str]
    if b'data\0' not in strings: errs.append('%s: strings has no data' % label)
    # 解析 struct 找 images 下 fdt@1/kernel@1 的 data 属性（与 U-Boot fdt_getprop("data") 等价）
    i = off_struct; path = []; found = {}
    while i + 4 <= off_struct + size_struct:
        tok = be(fit, i)
        if tok == 1:
            e = fit.find(b'\0', i+4); path.append(fit[i+4:e].decode('latin1')); i = (e+1+3)&~3
        elif tok == 2:
            if path: path.pop()
            i += 4
        elif tok == 3:
            ln = be(fit, i+4); no = be(fit, i+8)
            e = strings.find(b'\0', no); nm = strings[no:e].decode('latin1')
            val = i+12
            p = '/'.join(path).lstrip('/')
            if p == 'images/fdt@1' and nm == 'data': found['fdt'] = (val, ln)
            if p == 'images/kernel@1' and nm == 'data': found['kernel'] = (val, ln)
            i = (i+12+ln+3)&~3
        elif tok == 4: i += 4
        elif tok == 9: break
        else: errs.append('%s: bad struct token %#x' % (label, tok)); break
    if 'fdt' not in found: errs.append('%s: fdt@1 data not found' % label)
    if 'kernel' not in found: errs.append('%s: kernel@1 data not found' % label)
    if errs: return errs
    koff, klen = found['kernel']; foff, flen = found['fdt']
    if koff + klen > total or foff + flen > total: errs.append('%s: data beyond FIT total' % label)
    # 找 load/entry 与 hash（trailer）
    return {'errs': errs, 'total': total, 'koff': koff, 'klen': klen, 'foff': foff, 'flen': flen,
            'kdata': fit[koff:koff+klen], 'fdtdata': fit[foff:foff+flen], 'strings': strings, 'off_str': off_str, 'size_str': size_str}

def uboot_rootfs_check(rb, label):
    """模拟 load_image 对 rootfs：读 0x800；读 strings(rootfs+off_strings)；仅用已读 0x800 找 /images 与 filesystem@1 的 data 属性"""
    errs = []
    if be(rb, 0) != 0xd00dfeed: return ['%s: rootfs FDT magic bad (U-Boot: rootfs FDT_MAGIC or IH_MAGIC check fail)' % label]
    total = be(rb, 4); off_struct = be(rb, 8); off_str = be(rb, 12); size_str = be(rb, 32); size_struct = be(rb, 36)
    if off_str + size_str > len(rb): errs.append('%s: off_strings+size beyond image' % label)
    strings = rb[off_str:off_str+size_str]
    if b'data\0' not in strings: errs.append('%s: strings has no data' % label)
    # 只取前 0x800 字节（U-Boot 第一次读的量）+ strings（单独从 flash 读入同址）
    ram = bytearray(rb[:0x800]); ram[off_str:off_str+size_str] = strings
    # 走 struct：/images 在 root 下；filesystem@1 在 images 下；取 data 属性（位于前 0x800 内）
    i = off_struct; path = []; data = None
    while i + 4 <= 0x800:
        tok = be(ram, i)
        if tok == 1:
            e = ram.find(b'\0', i+4); path.append(ram[i+4:e].decode('latin1')); i = (e+1+3)&~3
        elif tok == 2:
            if path: path.pop()
            i += 4
        elif tok == 3:
            ln = be(ram, i+4); no = be(ram, i+8)
            e = strings.find(b'\0', no); nm = strings[no:e].decode('latin1')
            if '/'.join(path).lstrip('/') == 'images/filesystem@1' and nm == 'data':
                data = (i+12, ln); break
            i = (i+12+ln+3)&~3
        elif tok == 4: i += 4
        elif tok == 9: break
        else: errs.append('%s: bad token in first 0x800 at %#x' % (label, i)); break
    if data is None: errs.append('%s: filesystem@1 data prop not found within first 0x800 (U-Boot would fail)' % label)
    return {'errs': errs, 'total': total, 'data_off': data[0] if data else None, 'data_len': data[1] if data else None,
            'off_str': off_str, 'size_str': size_str, 'strings': strings, 'size_struct': size_struct}

def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--outdir', default='out'); ap.add_argument('--image'); ap.add_argument('--dtb')
    ap.add_argument('--quiet', action='store_true'); a = ap.parse_args()
    errs = []
    kp = os.path.join(a.outdir,'KernelB.pad'); rp = os.path.join(a.outdir,'RootfsB.pad')
    for f, sz in (('KernelB.pad',0x500000),('RootfsB.pad',0x1c00000),('flag-B.bin',512),('flag-A.bin',512)):
        p = os.path.join(a.outdir,f)
        if not os.path.exists(p): errs.append('missing '+p)
        elif os.path.getsize(p)!=sz: errs.append('%s size %d != %d' % (p, os.path.getsize(p), sz))
    if errs:
        for e in errs: print('FAIL', e)
        sys.exit(1)
    img = b''
    k = open(kp,'rb').read(); r = open(rp,'rb').read()
    # HDR2 / FIT / 解析
    kr = parse_kernel(k)
    if not kr['hdr2_total_ok']: errs.append('HDR2 total != 0x100+FIT total')
    if not kr['crc_ok']: errs.append('HDR2 CRC mismatch')
    if kr['fit_tail_pad'] != 0x1b4: errs.append('FIT tail pad %d != 0x1b4' % kr['fit_tail_pad'])
    fit = k[0x100:0x100+kr['fit_total']]
    uk = uboot_kernel_check(fit, 0x500000, 'KernelB')
    if isinstance(uk, list): errs += uk
    else: errs += uk['errs']
    if not isinstance(uk, list):
        if uk['koff'] != kr['kern']['data_off'] or uk['klen'] != kr['kern']['data_len']: errs.append('kernel@1 offset/len mismatch')
        if hashlib.sha1(uk['kdata']).hexdigest() != kr['nodes']['images/kernel@1/hash@1']['hash_value']: errs.append('kernel sha1 != hash@1')
        try:
            img = lzma.decompress(uk['kdata'], format=lzma.FORMAT_ALONE)
        except Exception as e:
            img = b''; errs.append('kernel lzma decompress failed: %r' % (e,))
        if img and a.image:
            if open(a.image,'rb').read() != img: errs.append('kernel Image != build Image')
        if img and len(img) < 100000: errs.append('kernel Image suspiciously small (%d)' % len(img))
        if a.dtb and uk['fdtdata'] != open(a.dtb,'rb').read(): errs.append('fdt@1 != build dtb')
        if kr['kern'].get('load') != 0x80088000 or kr['kern'].get('entry') != 0x80088000:
            errs.append('load/entry != 0x80088000: %r' % ({'load': kr['kern'].get('load'), 'entry': kr['kern'].get('entry')},))
    # rootfs
    rr = parse_rootfs(r)
    if rr['magic'] != 0xd00dfeed: errs.append('rootfs magic bad')
    if rr['tail_pad'] != 0x1b4: errs.append('rootfs tail pad %d != 0x1b4' % rr['tail_pad'])
    ur = uboot_rootfs_check(r, 'RootfsB')
    errs += ur['errs']
    if ur.get('data_off') != 0xcc: errs.append('U-Boot would read filesystem@1 data offset %r != 0xcc' % ur.get('data_off'))
    if ur.get('data_len') != rr['fs']['data_len']: errs.append('U-Boot data len %r != parsed %r' % (ur.get('data_len'), rr['fs']['data_len']))
    sq = r[0xcc:0xcc+rr['fs']['data_len']]
    if sq[:4] != b'hsqs': errs.append('rootfs data not squashfs')
    bu = struct.unpack_from('<Q', sq, 40)[0]
    if bu != len(sq): errs.append('squashfs bytes_used %d != data_len %d' % (bu, len(sq)))
    if hashlib.sha1(sq).hexdigest() != rr['fs']['hash_value']: errs.append('rootfs sha1 != hash@1')
    if kr['hdr2_rlen'] != len(sq): errs.append('HDR2 rootfs_len %d != squashfs len %d' % (kr['hdr2_rlen'], len(sq)))
    if kr['hdr2_klen'] != len(uk['kdata'] if not isinstance(uk,list) else b''): errs.append('HDR2 kernel_len != lzma len')
    # flag
    fb = open(os.path.join(a.outdir,'flag-B.bin'),'rb').read(); fa = open(os.path.join(a.outdir,'flag-A.bin'),'rb').read()
    if fb[:16] != flag_sector('B')[:16]: errs.append('flag-B.bin content bad')
    if fa[:16] != flag_sector('A')[:16]: errs.append('flag-A.bin content bad')
    if fb[16:] != b'\xff'*496 or fa[16:] != b'\xff'*496: errs.append('flag sector tail not 0xFF')
    # tclinux_info（B 槽五元组；A 槽用原厂 mtd3/mtd6）
    tcl_b = (kr['fit_total'], kr['kern']['data_off'], kr['kern']['data_len'], 0xcc, rr['fs']['data_len'])
    print('B tclinux_info five:', [hex(x) for x in tcl_b])
    if a.quiet:
        print('RESULT:', 'PASS' if not errs else 'FAIL (%d)' % len(errs))
    else:
        print('KernelB: HDR2 total=%#x crc=%#x fit_total=%#x koff=%#x klen=%#x image=%d' % (kr['hdr2_total'], kr['hdr2_crc'], kr['fit_total'], kr['kern']['data_off'], kr['kern']['data_len'], len(img)))
        print('RootfsB: total=%#x off_strings=%#x data_off=%#x data_len=%#x bytes_used=%d' % (rr['total'], rr['off_strings'], rr['fs']['data_off'], rr['fs']['data_len'], bu))
        print('flags: B=%s A=%s' % (fb[:16].hex(), fa[:16].hex()))
        print('sha256 KernelB.pad=%s RootfsB.pad=%s' % (hashlib.sha256(k).hexdigest(), hashlib.sha256(r).hexdigest()))
        print('RESULT:', 'PASS' if not errs else 'FAIL')
    for e in errs: print('FAIL', e)
    sys.exit(0 if not errs else 1)

if __name__ == '__main__':
    main()
