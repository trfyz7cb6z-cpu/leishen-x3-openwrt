#!/usr/bin/env python3
"""雷神 X3 (SR3101FA / EN7523) 镜像打包/解析工具
- Kernel: HDR2(0x100) + FIT(kernel@1 lzma + fdt@1 dtb + hash sha1)
- Rootfs: FIT(FDT 结构内嵌 squashfs data@0xcc) + 尾部 0x1b4 0 填充
- flag: 16B {kernel,rootfs,app,resv3,cur_system,pad[7],crc32_be}
依据：原厂 KernelA/B、RootfsA/B 逆向（见 reports/boot_format.md）。模板取自原厂镜像，保证字段/布局/字符串表与 U-Boot 兼容。
"""
import argparse, hashlib, lzma, os, struct, sys, zlib

BIG = struct.Struct('>I')
def be(b,o): return BIG.unpack_from(b,o)[0]
def putbe(b,o,v): BIG.pack_into(b,o,v)
def align4(x): return (x+3)&~3

def crc_raw(data):
    """反射 CRC-32 (poly 0xEDB88320, init 0xFFFFFFFF, 无 final xor)"""
    return (~zlib.crc32(data)) & 0xffffffff

def crc_flag(data12):
    return crc_raw(data12)

FLAG_A = bytes(range(0,12))  # placeholder
FLAG_A = b'\x00'*12
FLAG_A = FLAG_A + struct.pack('>I', crc_flag(FLAG_A))
FLAG_B = b'\x01\x01' + b'\x00'*10
FLAG_B = FLAG_B + struct.pack('>I', crc_flag(FLAG_B))

def lzma_compress_image(image: bytes) -> bytes:
    flt = [{'id': lzma.FILTER_LZMA1, 'dict_size': 8*1024*1024, 'lc': 3, 'lp': 0, 'pb': 2,
            'mode': lzma.MODE_NORMAL, 'nice_len': 128, 'mf': lzma.MF_BT4, 'depth': 0}]
    c = bytearray(lzma.compress(image, format=lzma.FORMAT_ALONE, filters=flt))
    # LZMA_ALONE 头: props(1) + dict(4) + uncompressed_size(8, LE); Python 写 0xFFFF..，改为实际大小
    c[5:13] = struct.pack('<Q', len(image))
    d = lzma.decompress(bytes(c), format=lzma.FORMAT_ALONE)
    assert d == image, 'lzma self-check failed'
    return bytes(c)

def parse_kernel(img: bytes):
    """解析 HDR2 + FIT；返回 dict"""
    assert img[:4] == b'HDR2', 'HDR2 magic'
    r = {}
    r['hdr2_total'] = struct.unpack_from('<I', img, 8)[0]
    r['hdr2_crc'] = struct.unpack_from('<I', img, 12)[0]
    r['hdr2_version'] = img[0x10:0x20].split(b'\0')[0].decode('latin1')
    r['hdr2_klen'] = struct.unpack_from('<I', img, 0x50)[0]
    r['hdr2_rlen'] = struct.unpack_from('<I', img, 0x54)[0]
    r['hdr2_tailstr'] = img[0x5c:0x70].split(b'\0')[0].decode('latin1')
    fit = img[0x100:0x100 + r['hdr2_total'] - 0x100]
    r['fit_bytes'] = fit
    r['fit_total'] = be(fit, 4)
    r['fit_magic'] = be(fit, 0)
    r['off_struct'] = be(fit, 8); r['off_strings'] = be(fit, 12)
    r['size_str'] = be(fit, 32); r['size_struct'] = be(fit, 36)
    strings = fit[r['off_strings']:r['off_strings']+r['size_str']]
    def gs(no):
        e = strings.find(b'\0', no); return strings[no:e].decode('latin1')
    # 简易 FDT 遍历：拿 images/fdt@1、kernel@1 的 data 位置/长度、load/entry、hash
    i = r['off_struct']; path = []; cur = None; r['nodes'] = {}
    while i + 4 <= len(fit):
        tok = be(fit, i)
        if tok == 1:
            e = fit.find(b'\0', i+4); name = fit[i+4:e].decode('latin1'); path.append(name); i = align4(e+1)
        elif tok == 2:
            if path: path.pop()
            i += 4
        elif tok == 3:
            ln = be(fit, i+4); no = be(fit, i+8); nm = gs(no); v = fit[i+12:i+12+ln]; p = '/'.join(path).lstrip('/')
            d = r['nodes'].setdefault(p, {})
            if nm == 'data':
                d['data_off'] = i+12 - 0; d['data_len'] = ln; d['data_abs_off'] = 0  # 相对 FIT 起点
            elif nm in ('load','entry'): d[nm] = struct.unpack('>I', v)[0] if ln==4 else int(v.hex(),16)
            elif nm == 'value': d['hash_value'] = v.hex()
            elif nm == 'algo': d['hash_algo'] = v.rstrip(b'\0').decode()
            elif nm in ('type','arch','os','compression','description','fdt','kernel','default'):
                d[nm] = v.rstrip(b'\0').decode('latin1')
            i = align4(i+12+ln)
        elif tok == 4:
            i += 4
        elif tok == 9:
            r['end_off'] = i+4; break
        else:
            raise ValueError('bad FDT token %#x at %#x' % (tok, i))
    r['fdt'] = r['nodes'].get('images/fdt@1', {})
    r['kern'] = r['nodes'].get('images/kernel@1', {})
    r['conf'] = r['nodes'].get('configurations/conf@1', {})
    r['fit_tail_pad'] = r['fit_total'] - (r['off_strings'] + r['size_str'])
    r['crc_ok'] = (crc_raw(fit) == r['hdr2_crc'])
    r['hdr2_total_ok'] = (r['hdr2_total'] == 0x100 + r['fit_total'])
    return r

def parse_rootfs(img: bytes):
    r = {}
    r['magic'] = be(img, 0); r['total'] = be(img, 4); r['off_struct'] = be(img, 8); r['off_strings'] = be(img, 12)
    r['off_mrv'] = be(img, 16); r['version'] = be(img, 20); r['last_comp'] = be(img, 24); r['size_str'] = be(img, 32); r['size_struct'] = be(img, 36)
    r['filesystem'] = {}
    strings = img[r['off_strings']:r['off_strings']+r['size_str']]
    def gs(no):
        e = strings.find(b'\0', no); return strings[no:e].decode('latin1')
    i = r['off_struct']; path = []; fs = {}
    while i + 4 <= len(img):
        tok = be(img, i)
        if tok == 1:
            e = img.find(b'\0', i+4); name = img[i+4:e].decode('latin1'); path.append(name); i = align4(e+1)
        elif tok == 2:
            if path: path.pop()
            i += 4
        elif tok == 3:
            ln = be(img, i+4); no = be(img, i+8); nm = gs(no); v = img[i+12:i+12+ln]; p = '/'.join(path).lstrip('/')
            if p == 'images/filesystem@1':
                if nm == 'data': fs['data_off'] = i+12; fs['data_len'] = ln
                elif nm in ('description','type','arch','os','compression'): fs[nm] = v.rstrip(b'\0').decode('latin1')
            elif p == 'images/filesystem@1/hash@1':
                if nm == 'value': fs['hash_value'] = v.hex()
                elif nm == 'algo': fs['hash_algo'] = v.rstrip(b'\0').decode()
            i = align4(i+12+ln)
        elif tok == 4: i += 4
        elif tok == 9: r['end_off'] = i+4; break
        else: raise ValueError('bad FDT token %#x at %#x' % (tok, i))
    r['fs'] = fs
    r['tail_pad'] = r['total'] - (r['off_strings'] + r['size_str'])
    return r

def pack_kernel(tpl_kernel: bytes, image: bytes, dtb: bytes, rootfs_data_len: int, version=None):
    """用原厂 Kernel 模板生成新 Kernel 镜像（HDR2+FIT）"""
    assert tpl_kernel[:4] == b'HDR2'
    hdr = bytearray(tpl_kernel[:0x100])
    stock_total = struct.unpack_from('<I', hdr, 8)[0]
    fit = tpl_kernel[0x100:stock_total]
    stock_fit_total = be(fit, 4); off_str = be(fit, 12); sz_str = be(fit, 32)
    stock_klen = be(fit, 0x2094)
    stock_dlen = be(fit, 0xec)
    assert stock_dlen == 0x1f2f, hex(stock_dlen)
    prefix = bytearray(fit[:0xf4])                 # header + struct up to fdt@1 data value
    m0 = align4(0xf4 + stock_dlen)                  # 0x2024
    middle = bytearray(fit[m0:0x209c])              # 结构：fdt@1 结束~kernel@1 data 头
    k_end = align4(0x209c + stock_klen)             # 0x43e1b0
    trailer = bytearray(fit[k_end:off_str])         # hash@1 + END
    strings = bytes(fit[off_str:off_str+sz_str])
    pad = bytes(fit[off_str+sz_str:stock_fit_total])
    assert pad.strip(b'\0') == b'' and len(pad) > 0, 'unexpected FIT tail'
    # 新 kernel lzma
    lz = lzma_compress_image(image)
    # 替换 fdt@1 data 长度与数据
    putbe(prefix, 0xec, len(dtb))
    # 替换 kernel@1 data 长度（middle 内偏移 = 0x2094 - m0）
    putbe(middle, 0x2094 - m0, len(lz))
    # 替换 hash@1 value（trailer 内）
    old_hash = bytes.fromhex('483a5ce5df700fafd7d97e21df45cdbfdc09132d')
    pos = trailer.find(old_hash)
    if pos < 0:
        old_hash = bytes.fromhex('fa5f4be2112cbaf32a532953e0f105a0333240eb'); pos = trailer.find(old_hash)
    assert pos >= 0, 'template hash not found'
    trailer[pos:pos+20] = hashlib.sha1(lz).digest()
    # 拼装 FIT（保持 struct 顺序：prefix(dtb data) + middle + lz + pad + trailer + strings + 尾填充）
    parts = [bytes(prefix), dtb]
    cur = len(parts[0]) + len(dtb)
    if cur % 4: parts.append(b'\0' * (4 - cur % 4)); cur = align4(cur)
    parts.append(bytes(middle)); cur += len(middle)
    parts.append(lz); cur += len(lz)
    if cur % 4: parts.append(b'\0' * (4 - cur % 4)); cur = align4(cur)
    parts.append(bytes(trailer)); cur += len(trailer)
    new_off_str = cur
    parts.append(strings); cur += len(strings)
    parts.append(pad); cur += len(pad)
    new_fit = bytearray(b''.join(parts))
    assert len(new_fit) == cur
    putbe(new_fit, 4, cur)                 # FIT totalsize
    putbe(new_fit, 12, new_off_str)        # off_dt_strings
    putbe(new_fit, 36, new_off_str - 0x38) # size_dt_struct
    # HDR2: total/crc/klen/rlen
    new_hdr_total = 0x100 + len(new_fit)
    struct.pack_into('<I', hdr, 8, new_hdr_total)
    struct.pack_into('<I', hdr, 12, crc_raw(bytes(new_fit)))
    struct.pack_into('<I', hdr, 0x50, len(lz))
    struct.pack_into('<I', hdr, 0x54, rootfs_data_len)
    if version:
        vb = version.encode() + b'\n\0'
        if len(vb) > 0x10:
            raise ValueError('--version too long: %r (max 14 chars + newline)' % version)
        hdr[0x10:0x10+len(vb)] = vb
    out = bytes(hdr) + bytes(new_fit)
    info = {'fit_total': len(new_fit), 'hdr2_total': new_hdr_total, 'klen': len(lz), 'rlen': rootfs_data_len,
            'dtb_len': len(dtb), 'image_len': len(image)}
    return out, info

def pack_rootfs(tpl_rootfs: bytes, squashfs: bytes):
    """用原厂 Rootfs 模板生成新 Rootfs 镜像（FIT 头 + squashfs）"""
    rb = tpl_rootfs
    r = parse_rootfs(rb)
    assert r['magic'] == 0xd00dfeed
    stock_dlen = r['fs']['data_len']; off_str = r['off_strings']; sz_str = r['size_str']
    prefix = bytearray(rb[:0xcc])
    assert be(prefix, 0xc4) == stock_dlen, (hex(be(prefix,0xc4)), hex(stock_dlen))
    m0 = align4(0xcc + stock_dlen)
    trailer = bytearray(rb[m0:off_str])
    strings = bytes(rb[off_str:off_str+sz_str])
    pad = bytes(rb[off_str+sz_str:r['total']])
    assert pad.strip(b'\0') == b'' and len(pad) > 0, 'unexpected rootfs tail'
    old_hash = bytes.fromhex(r['fs']['hash_value']); pos = trailer.find(old_hash)
    assert pos >= 0
    trailer[pos:pos+20] = hashlib.sha1(squashfs).digest()
    putbe(prefix, 0xc4, len(squashfs))
    parts = [bytes(prefix), squashfs]; cur = 0xcc + len(squashfs)
    if cur % 4: parts.append(b'\0' * (4 - cur % 4)); cur = align4(cur)
    parts.append(bytes(trailer)); cur += len(trailer)
    new_off_str = cur
    parts.append(strings); cur += len(strings)
    parts.append(pad); cur += len(pad)
    img = bytearray(b''.join(parts))
    putbe(img, 4, cur); putbe(img, 12, new_off_str); putbe(img, 36, new_off_str - 0x38)
    info = {'total': cur, 'data_len': len(squashfs), 'data_off': 0xcc, 'off_strings': new_off_str, 'pad': len(pad)}
    return bytes(img), info

def flag_bytes(slot):
    return FLAG_B if slot == 'B' else FLAG_A

def flag_sector(slot):
    b = flag_bytes(slot)
    return b + b'\xff' * (512 - len(b))

# ---------------- CLI ----------------
def main():
    ap = argparse.ArgumentParser(description='X3 image pack/parse (HDR2+FIT kernel / rootfs FIT / flag)')
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('parse'); p.add_argument('--kernel'); p.add_argument('--rootfs'); p.add_argument('--flag', help='16B flag bytes hex or file')
    p = sub.add_parser('pack'); p.add_argument('--image', required=True, help='ARM32 kernel Image')
    p.add_argument('--dtb', required=True); p.add_argument('--squashfs', required=True)
    p.add_argument('--tpl-kernel', required=True); p.add_argument('--tpl-rootfs', required=True)
    p.add_argument('--outdir', required=True); p.add_argument('--version')
    p = sub.add_parser('flag'); p.add_argument('--slot', choices=['A','B'], required=True); p.add_argument('--out', required=True); p.add_argument('--sector', action='store_true')
    a = ap.parse_args()
    if a.cmd == 'parse':
        if a.kernel:
            r = parse_kernel(open(a.kernel,'rb').read())
            print('Kernel:', {k:v for k,v in r.items() if k not in ('fit_bytes','nodes')})
            print('  fdt@1:', r['fdt']); print('  kernel@1:', r['kern']); print('  conf@1:', r['conf'])
        if a.rootfs:
            r = parse_rootfs(open(a.rootfs,'rb').read())
            print('Rootfs:', {k:v for k,v in r.items() if k!='fs'}); print('  filesystem@1:', r['fs'])
        if a.flag:
            d = bytes.fromhex(a.flag) if len(a.flag)==32 else open(a.flag,'rb').read()[:16]
            print('Flag:', d.hex(), 'crc_ok=', crc_raw(d[:12]) == struct.unpack('>I', d[12:16])[0], 'kernel=', d[0], 'rootfs=', d[1])
    elif a.cmd == 'pack':
        img = open(a.image,'rb').read(); dtb = open(a.dtb,'rb').read(); sq = open(a.squashfs,'rb').read()
        tplk = open(a.tpl_kernel,'rb').read(); tplr = open(a.tpl_rootfs,'rb').read()
        # 输入硬校验（audit-1 M1）：拒绝空/截断/非 FDT/非 squashfs/超长版本
        if len(img) < 4096: sys.exit('ERROR: kernel Image too small (%d bytes)' % len(img))
        if len(dtb) < 40 or be(dtb, 0) != 0xd00dfeed: sys.exit('ERROR: --dtb is not a valid FDT (magic != d00dfeed)')
        if len(sq) < 96 or sq[:4] != b'hsqs': sys.exit('ERROR: --squashfs is not a squashfs (magic != hsqs)')
        # squashfs bytes_used (superblock +40, u64 LE)：若文件带尾部填充则按 bytes_used 裁剪（data_len 用实际大小）
        bu = struct.unpack_from('<Q', sq, 40)[0]
        if bu < 96 or bu > len(sq): sys.exit('ERROR: squashfs bytes_used %d invalid (file %d)' % (bu, len(sq)))
        if bu < len(sq):
            print('note: squashfs file %d bytes, bytes_used=%d -> trimming padding' % (len(sq), bu))
            sq = sq[:bu]
        if tplk[:4] != b'HDR2' or tplr[:4] != b'\xd0\x0d\xfe\xed': sys.exit('ERROR: bad template image')
        if a.version and (len(a.version) > 14 or not a.version.isascii()): sys.exit('ERROR: --version must be ASCII, max 14 chars')
        if len(sq) > 0x1bffc8c: sys.exit('ERROR: squashfs %d bytes > max rootfs data 0x1bffc8c' % len(sq))
        if 0xcc + len(sq) > 0x700000: sys.exit('ERROR: rootfs end 0x%x > rootfs_data start 0x3000000 (squashfs max 0x6fff34; M2 JFFS2 overlay needs 0x3000000..0x4500000)' % (0xcc + len(sq)))
        rootfs_img, rinfo = pack_rootfs(tplr, sq)
        kern_img, kinfo = pack_kernel(tplk, img, dtb, len(sq), version=a.version)
        # 分区容量硬限制：Kernel 分区 5MB (mtd3/mtd7)，Rootfs 分区 0x1c00000 (mtd6/mtd10)，
        # rootfs 数据区 mtd5/mtd9 = 0x1bfff34；超限直接拒绝，避免写出越界镜像。
        errors = []
        if len(kern_img) > 0x500000:
            errors.append('Kernel image %d bytes > 5 MiB partition (mtd3/mtd7)' % len(kern_img))
        if len(rootfs_img) > 0x1c00000:
            errors.append('Rootfs image %d bytes > 0x1c00000 partition (mtd6/mtd10)' % len(rootfs_img))
        if 0xcc + len(sq) > 0x700000:
            errors.append('rootfs end 0x%x > rootfs_data start 0x3000000 (M2 persistent overlay); squashfs max 0x6fff34' % (0xcc + len(sq)))
        if len(sq) > 0x1bfff34:
            errors.append('squashfs %d bytes > max rootfs data 0x1bffc8c (mtd5/mtd9 + 0x372 tail)' % len(sq))
        if errors:
            for e in errors: print('ERROR:', e, file=sys.stderr)
            sys.exit(2)
        # 回读解析级校验（audit-1 M1）：解析重新打包的产物，确认 HDR2/CRC/FIT/sha1/rootfs 头/hash 自洽
        try:
            kk = parse_kernel(kern_img)
            assert kk['hdr2_total_ok'] and kk['crc_ok'] and kk['fit_tail_pad'] == 0x1b4
            kd = kern_img[0x100+kk['kern']['data_off']:0x100+kk['kern']['data_off']+kk['kern']['data_len']]
            assert hashlib.sha1(kd).hexdigest() == kk['nodes']['images/kernel@1/hash@1']['hash_value']
            assert lzma.decompress(kd, format=lzma.FORMAT_ALONE) == img
            rr = parse_rootfs(rootfs_img)
            assert rr['magic'] == 0xd00dfeed and rr['tail_pad'] == 0x1b4 and rr['fs']['data_off'] == 0xcc and rr['fs']['data_len'] == len(sq)
            assert hashlib.sha1(rootfs_img[0xcc:0xcc+len(sq)]).hexdigest() == rr['fs']['hash_value']
            assert kk['hdr2_rlen'] == len(sq) and kk['hdr2_klen'] == len(kd)
        except Exception as e:
            sys.exit('ERROR: round-trip self-check failed: %r' % (e,))
        os.makedirs(a.outdir, exist_ok=True)
        open(os.path.join(a.outdir,'KernelB.bin'),'wb').write(kern_img)
        open(os.path.join(a.outdir,'RootfsB.bin'),'wb').write(rootfs_img)
        # 注意命名：flag-B.bin = "启动槽设为 B"的 16B flag（01 01 ... de 01 aa 3f）+ 496x0xFF；
        #           flag-A.bin = "启动槽设为 A"的 16B flag（00x12 84 2a 39 90）+ 496x0xFF。
        # 切 B 时把 flag-B.bin 写到 mtdblock1 和 mtdblock2；回 A 时把 flag-A.bin 写到两者。
        open(os.path.join(a.outdir,'flag-B.bin'),'wb').write(flag_sector('B'))
        open(os.path.join(a.outdir,'flag-A.bin'),'wb').write(flag_sector('A'))
        # 分区补齐镜像（写整分区用）：KernelB.pad = 5MiB（0xFF 补尾）；RootfsB.pad = 0x1c00000（0xFF 补尾）
        open(os.path.join(a.outdir,'KernelB.pad'),'wb').write(kern_img + b'\xff'*(0x500000-len(kern_img)))
        open(os.path.join(a.outdir,'RootfsB.pad'),'wb').write(rootfs_img + b'\xff'*(0x1c00000-len(rootfs_img)))
        sums = []
        for f in ('KernelB.bin','RootfsB.bin','KernelB.pad','RootfsB.pad','flag-B.bin','flag-A.bin'):
            h = hashlib.sha256(open(os.path.join(a.outdir,f),'rb').read()).hexdigest()
            sums.append('%s  %s' % (h, f))
        open(os.path.join(a.outdir,'SHA256SUMS.txt'),'w').write('\n'.join(sums)+'\n')
        print('kernel:', kinfo); print('rootfs:', rinfo)
        print('pads:', 'KernelB.pad', os.path.getsize(os.path.join(a.outdir,'KernelB.pad')), 'RootfsB.pad', os.path.getsize(os.path.join(a.outdir,'RootfsB.pad')))
        print('KernelB sha256:', hashlib.sha256(kern_img).hexdigest())
        print('RootfsB sha256:', hashlib.sha256(rootfs_img).hexdigest())
        print('flag B:', flag_bytes('B').hex(), '| flag A:', flag_bytes('A').hex())
    elif a.cmd == 'flag':
        data = flag_sector(a.slot) if a.sector else flag_bytes(a.slot)
        open(a.out,'wb').write(data)
        print('wrote', a.out, len(data), 'bytes:', flag_bytes(a.slot).hex())

if __name__ == '__main__':
    main()
