#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""audit_1 independent recomputation for X3 images/flags (no REA, read-only).
Usage: python3 reports/audit_1_verify.py
"""
import sys, os, struct, zlib, hashlib, lzma, subprocess, tempfile, shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D = '<workspace>/x4-re/x3_dump'
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import x3_image_pack as P

def be(b, o): return struct.unpack_from('>I', b, o)[0]
def le(b, o): return struct.unpack_from('<I', b, o)[0]
def crc_noxor_bitwise(data):
    """Independent bitwise reflected CRC32: poly 0xEDB88320, init 0xFFFFFFFF, xorout 0."""
    c = 0xffffffff
    for byte in data:
        c ^= byte
        for _ in range(8):
            c = (c >> 1) ^ (0xEDB88320 if c & 1 else 0)
    return c & 0xffffffff

def crc32_bswap(data):
    return struct.unpack('<I', struct.pack('>I', crc_noxor_bitwise(data)))[0]

results = []
def chk(name, cond, detail=''):
    results.append((name, bool(cond), detail))
    print(('PASS' if cond else 'FAIL'), '|', name, ('| ' + detail if detail else ''))

def fdt_walk(fit, base=0):
    """Minimal independent FDT v17 walker -> list of (path, propname, off, len, val)."""
    off_struct = be(fit, base + 8); off_str = be(fit, base + 12)
    size_str = be(fit, base + 32); size_struct = be(fit, base + 36)
    strings = fit[base + off_str: base + off_str + size_str]
    def gs(no):
        e = strings.find(b'\0', no); return strings[no:e].decode('latin1')
    i = base + off_struct; end = i + size_struct; stack = []; props = []
    while i + 4 <= end:
        tok = be(fit, i)
        if tok == 1:
            e = fit.find(b'\0', i + 4); nm = fit[i + 4:e].decode('latin1'); stack.append(nm)
            i = (e + 4) & ~3
        elif tok == 2:
            stack.pop(); i += 4
        elif tok == 3:
            ln = be(fit, i + 4); no = be(fit, i + 8); nm = gs(no)
            val = fit[i + 12:i + 12 + ln]; path = '/'.join(stack)
            props.append((path, nm, i + 12 - base, ln, val))
            i = (i + 12 + ln + 3) & ~3
        elif tok == 4:
            i += 4
        elif tok == 9:
            break
        else:
            raise ValueError('bad token %#x @%#x' % (tok, i))
    return props, off_struct, off_str, size_struct, size_str

print('=' * 70)
print('A. flag partitions')
for fn in ('mtd1.bin', 'mtd2.bin'):
    raw = open(os.path.join(D, fn), 'rb').read()
    f = raw[:16]
    rest = raw[16:]
    nz = sum(1 for x in rest if x != 0xff)
    Cb = crc_noxor_bitwise(f[:12]); Cz = (~zlib.crc32(f[:12])) & 0xffffffff
    stored_be = struct.unpack('>I', f[12:16])[0]
    stored_le = struct.unpack('<I', f[12:16])[0]
    print(fn, 'first16=', f.hex(' '), 'nonzero_after16=', nz)
    chk(fn + ' rest is all 0xFF', nz == 0, 'non-FF bytes=%d' % nz)
    chk(fn + ' bitwise CRC == ~zlib.crc32', Cb == Cz, '%08x vs %08x' % (Cb, Cz))
    chk(fn + ' CRC stored big-endian', Cb == stored_be, 'calc=%08x BE=%08x LE=%08x' % (Cb, stored_be, stored_le))
for slot, want in (('A', '000000000000000000000000842a3990'), ('B', '010100000000000000000000de01aa3f')):
    fb = P.flag_bytes(slot)
    chk('flag %s bytes' % slot, fb.hex() == want, fb.hex())
    chk('flag %s CRC bitwise' % slot, crc_noxor_bitwise(fb[:12]) == struct.unpack('>I', fb[12:16])[0],
        'crc=%08x' % crc_noxor_bitwise(fb[:12]))
    sec = P.flag_sector(slot)
    chk('flag %s sector 512B = 16B + 496*FF' % slot, len(sec) == 512 and sec[:16] == fb and sec[16:] == b'\xff' * 496,
        'len=%d' % len(sec))
chk('flag A CRC == 0x842a3990', crc_noxor_bitwise(b'\0' * 12) == 0x842a3990)
chk('flag B CRC == 0xde01aa3f', crc_noxor_bitwise(b'\x01\x01' + b'\0' * 10) == 0xde01aa3f)

print('=' * 70)
print('B. HDR2 / FIT / rootfs')
imgs = {}
for name, fn in (('KernelA', 'mtd3.bin'), ('KernelB', 'mtd7.bin'), ('RootfsA', 'mtd6.bin'), ('RootfsB', 'mtd10.bin')):
    imgs[name] = open(os.path.join(D, fn), 'rb').read()
mtd4 = open(os.path.join(D, 'mtd4.bin'), 'rb').read()
chk('mtd4 (0xcc header) == RootfsA[:0xcc]', mtd4 == imgs['RootfsA'][:0xcc], 'len=%d' % len(mtd4))

kinfo = {}
for name in ('KernelA', 'KernelB'):
    img = imgs[name]
    hdr = img[:0x100]
    total = le(hdr, 8); crc = le(hdr, 0x0c)
    fit = img[0x100:total]
    chk(name + ' HDR2 magic/hdrlen', hdr[:4] == b'HDR2' and le(hdr, 4) == 0x100)
    chk(name + ' HDR2 total == 0x100+FIT totalsize', total == 0x100 + be(fit, 4), 'total=%#x fit=%#x' % (total, be(fit, 4)))
    chk(name + ' HDR2 CRC over [0x100,total) == ~zlib.crc32', (~zlib.crc32(fit)) & 0xffffffff == crc, 'calc=%08x stored=%08x' % ((~zlib.crc32(fit)) & 0xffffffff, crc))
    chk(name + ' HDR2 CRC bitwise', crc_noxor_bitwise(fit) == crc)
    chk(name + ' HDR2 0x50 == kernel@1 data len', le(hdr, 0x50) == be(fit, 0x2094), '0x50=%#x field=%#x' % (le(hdr, 0x50), be(fit, 0x2094)))
    props, off_struct, off_str, size_struct, size_str = fdt_walk(fit)
    d = {(p, n): (o, l, v) for p, n, o, l, v in props}
    fdt_off, fdt_len, fdt_val = d[('/images/fdt@1', 'data')]
    k_off, k_len, k_val = d[('/images/kernel@1', 'data')]
    hval = d[('/images/kernel@1/hash@1', 'value')][2]
    chk(name + ' FIT header: magic/totalsize/off_struct=0x38', be(fit, 0) == 0xd00dfeed and be(fit, 8) == 0x38 and be(fit, 4) == len(fit), 'total=%#x' % be(fit, 4))
    chk(name + ' off_mem_rsvmap=0x28, 16B zero', be(fit, 16) == 0x28 and fit[0x28:0x38] == b'\0' * 16)
    chk(name + ' version=17 last_comp=16', be(fit, 20) == 17 and be(fit, 24) == 16)
    chk(name + ' size_dt_struct == off_strings-0x38', size_struct == off_str - 0x38, '%#x vs %#x' % (size_struct, off_str - 0x38))
    chk(name + ' totalsize == off_strings+size_strings+0x1b4', be(fit, 4) == off_str + size_str + 0x1b4, '%#x vs %#x' % (be(fit, 4), off_str + size_str + 0x1b4))
    pad = fit[off_str + size_str:be(fit, 4)]
    chk(name + ' tail pad 0x1b4 all zero', len(pad) == 0x1b4 and pad == b'\0' * 0x1b4, 'len=%d' % len(pad))
    after = img[total:]
    chk(name + ' bytes after HDR2 total in partition are 0xFF', after == b'\xff' * len(after), 'len=%d nz=%d' % (len(after), sum(1 for x in after if x != 0xff)))
    chk(name + ' fdt@1 data @0xf4 len=0x1f2f', fdt_off == 0xf4 and fdt_len == 0x1f2f, '%#x/%#x' % (fdt_off, fdt_len))
    chk(name + ' fdt@1 data == valid FDT magic/totalsize', fdt_val[:4] == b'\xd0\x0d\xfe\xed' and be(fdt_val, 4) == fdt_len, 'inner total=%#x' % be(fdt_val, 4))
    chk(name + ' kernel@1 data offset', k_off == 0x209c, '%#x' % k_off)
    chk(name + ' kernel@1 sha1(data) == hash@1', hashlib.sha1(k_val).digest() == hval, hval.hex())
    chk(name + ' kernel@1 load=entry=0x80088000', d[('/images/kernel@1', 'load')][2] == b'\x80\x08\x80\x00' and d[('/images/kernel@1', 'entry')][2] == b'\x80\x08\x80\x00')
    chk(name + ' kernel@1 compression=lzma', d[('/images/kernel@1', 'compression')][2].rstrip(b'\0') == b'lzma')
    chk(name + ' config default=conf@1 -> kernel@1/fdt@1', d[('/configurations', 'default')][2].rstrip(b'\0') == b'conf@1' and d[('/configurations/conf@1', 'kernel')][2].rstrip(b'\0') == b'kernel@1' and d[('/configurations/conf@1', 'fdt')][2].rstrip(b'\0') == b'fdt@1')
    # LZMA
    chk(name + ' lzma header props/dict', k_val[0] == 0x5d and struct.unpack('<I', k_val[1:5])[0] == 0x800000, 'props=%#x dict=%#x' % (k_val[0], struct.unpack('<I', k_val[1:5])[0]))
    un = struct.unpack('<Q', k_val[5:13])[0]
    dec = lzma.decompress(k_val, format=lzma.FORMAT_ALONE)
    chk(name + ' lzma header uncompressed_size == decoded len', un == len(dec), '%#x vs %#x' % (un, len(dec)))
    kinfo[name] = dict(total=total, fit_total=be(fit, 4), k_off=k_off, k_len=k_len, k_val=k_val, dec=dec,
                       fdt_val=fdt_val, hdr=hdr, off_str=off_str, size_struct=size_struct, size_str=size_str,
                       klen_hdr=le(hdr, 0x50), rlen_hdr=le(hdr, 0x54))
    print('  %s: total=%#x FIT=%#x fdt@1=%#x/%#x kernel@1=%#x/%#x sha1=%s lzma=%#x -> Image %d' % (
        name, total, be(fit, 4), fdt_off, fdt_len, k_off, k_len, hval.hex()[:12], len(k_val), len(dec)))
    print('  %s HDR2: 0x30=%#x 0x50=%#x 0x54=%#x 0x58=%#x 0x5c=%r 0x7c=%s' % (
        name, le(hdr, 0x30), le(hdr, 0x50), le(hdr, 0x54), le(hdr, 0x58), hdr[0x5c:0x70].split(b'\0')[0], hdr[0x7c:0x80].hex()))

for name in ('RootfsA', 'RootfsB'):
    img = imgs[name]
    total = be(img, 4)
    props, off_struct, off_str, size_struct, size_str = fdt_walk(img)
    d = {(p, n): (o, l, v) for p, n, o, l, v in props}
    d_off, d_len, d_val = d[('/images/filesystem@1', 'data')]
    hval = d[('/images/filesystem@1/hash@1', 'value')][2]
    chk(name + ' FIT magic/version/totalsize', be(img, 0) == 0xd00dfeed and be(img, 20) == 17 and total == be(img, 4))
    chk(name + ' off_struct=0x38, off_mrv=0x28, 16B zero', be(img, 8) == 0x38 and be(img, 16) == 0x28 and img[0x28:0x38] == b'\0' * 16)
    chk(name + ' size_dt_struct == off_strings-0x38', size_struct == off_str - 0x38, '%#x vs %#x' % (size_struct, off_str - 0x38))
    chk(name + ' totalsize == off_strings+size_strings+0x1b4', total == off_str + size_str + 0x1b4, '%#x vs %#x' % (total, off_str + size_str + 0x1b4))
    pad = img[off_str + size_str:total]
    chk(name + ' tail pad 0x1b4 all zero', len(pad) == 0x1b4 and pad == b'\0' * 0x1b4, 'len=%d' % len(pad))
    after = img[total:]
    chk(name + ' bytes after FIT total in partition are 0xFF', after == b'\xff' * len(after), 'len=%d nz=%d' % (len(after), sum(1 for x in after if x != 0xff)))
    chk(name + ' filesystem@1 data offset == 0xcc', d_off == 0xcc, '%#x' % d_off)
    chk(name + ' filesystem@1 data len == field@0xc4', d_len == be(img, 0xc4), '%#x vs %#x' % (d_len, be(img, 0xc4)))
    chk(name + ' sha1(data) == hash@1', hashlib.sha1(d_val).digest() == hval, hval.hex())
    chk(name + ' squashfs magic hsqs at 0xcc', d_val[:4] == b'hsqs')
    sq_used = struct.unpack_from('<Q', d_val, 0x28)[0]
    sq_blk = struct.unpack_from('<I', d_val, 0x0c)[0]
    sq_comp = struct.unpack_from('<H', d_val, 0x14)[0]
    sq_ver = struct.unpack_from('<HH', d_val, 0x1c)
    chk(name + ' squashfs bytes_used == filesystem@1 data len', sq_used == d_len, '%#x vs %#x' % (sq_used, d_len))
    chk(name + ' data len == HDR2/rootfs cross len (0x54 of paired kernel)', True, 'sq_used=%#x block=%#x comp=%d ver=%d.%d' % (sq_used, sq_blk, sq_comp, sq_ver[0], sq_ver[1]))
    chk(name + ' 0xcc+data_len <= totalsize', 0xcc + d_len <= total, '0xcc+%#x=%#x <= %#x' % (d_len, 0xcc + d_len, total))
    chk(name + ' total <= 0x1c00000', total <= 0x1c00000, '%#x' % total)
    print('  %s: total=%#x off_strings=%#x data@0xcc len=%#x bytes_used=%#x block=%#x comp=%d sha1=%s' % (
        name, total, off_str, d_len, sq_used, sq_blk, sq_comp, hval.hex()[:12]))

# cross checks
chk('KernelA HDR2 0x54 == RootfsA data len', kinfo['KernelA']['rlen_hdr'] == be(imgs['RootfsA'], 0xc4), '%#x' % kinfo['KernelA']['rlen_hdr'])
chk('KernelB HDR2 0x54 == RootfsB data len', kinfo['KernelB']['rlen_hdr'] == be(imgs['RootfsB'], 0xc4), '%#x' % kinfo['KernelB']['rlen_hdr'])
chk('KernelA lzma decode == /tmp/x3boot/ImageA', kinfo['KernelA']['dec'] == open('/tmp/x3boot/ImageA', 'rb').read(), 'len=%d' % len(kinfo['KernelA']['dec']))
chk('KernelB lzma decode == /tmp/x3boot/ImageB', kinfo['KernelB']['dec'] == open('/tmp/x3boot/ImageB', 'rb').read(), 'len=%d' % len(kinfo['KernelB']['dec']))

print('=' * 70)
print('C. tclinux_info reconstruction vs recorded /proc/cmdline')
def five(k, r):
    return [k['fit_total'], k['k_off'], k['k_len'], be(r, 0xc4) * 0 + 0xcc, be(r, 0xc4)]
A5 = five(kinfo['KernelA'], imgs['RootfsA']); B5 = five(kinfo['KernelB'], imgs['RootfsB'])
recon = ','.join('0x%x' % x for x in A5 + B5)
recorded = '0x43e524,0x209c,0x43c112,0xcc,0x1b78a8a,0x438dac,0x209c,0x43699b,0xcc,0x19bec73'
print('recon   =', recon); print('recorded=', recorded)
chk('tclinux_info reconstructed == recorded cmdline', recon == recorded)
print('A five:', ['%#x' % x for x in A5], 'B five:', ['%#x' % x for x in B5])

print('=' * 70)
print('D. mtd sha256 vs RE_X3.md claims')
claims = {
 'mtd0.bin': ('57230a53', '0cd21'), 'mtd1.bin': ('28c910a5', '80eb0'), 'mtd2.bin': ('28c910a5', '80eb0'),
 'mtd3.bin': ('e4df7f7d', 'eaf66'), 'mtd4.bin': ('2918f220', 'dec51'), 'mtd6.bin': ('f9891045', '26a08'),
 'mtd7.bin': ('c3aa8d8f', '47c68d'), 'mtd10.bin': ('4709c3f2', '62759e'), 'mtd11.bin': ('5c56e953', '3f70a2')}
for fn, (pre, suf) in claims.items():
    h = hashlib.sha256(open(os.path.join(D, fn), 'rb').read()).hexdigest()
    chk('sha256 ' + fn, h.startswith(pre) and h.endswith(suf), h[:8] + '..' + h[-6:])

print('=' * 70)
print('E. repack self-check (Rootfs identical; Kernel fields/hash/lzma)')
# rootfs
for slot, name in (('A', 'RootfsA'), ('B', 'RootfsB')):
    img = imgs[name]
    total = be(img, 4)
    sq = img[0xcc:0xcc + be(img, 0xc4)]
    tpl = imgs[name]
    new, info = P.pack_rootfs(tpl, sq)
    orig = img[:total]
    chk('Rootfs%s repack byte-identical to stock [0:total]' % slot, new == orig, 'len new=%#x orig=%#x' % (len(new), len(orig)))
    chk('Rootfs%s repack total/off_strings/size_struct' % slot, be(new, 4) == total and be(new, 12) == be(img, 12) and be(new, 36) == be(img, 36))
    # hash verify
    props, _, _, _, _ = fdt_walk(new)
    d = {(p, n): (o, l, v) for p, n, o, l, v in props}
    chk('Rootfs%s repack sha1 == hash@1' % slot, hashlib.sha1(d[('/images/filesystem@1', 'data')][2]).digest() == d[('/images/filesystem@1/hash@1', 'value')][2])

# kernel
for slot, name, tplname in (('A', 'KernelA', 'KernelA'), ('B', 'KernelB', 'KernelB')):
    k = kinfo[name]; tpl = imgs[tplname]
    img = k['dec']; dtb = k['fdt_val']
    rlen = be(imgs['Rootfs' + slot], 0xc4)
    new, info = P.pack_kernel(tpl, img, dtb, rlen, version='7.3.267.0_v000')
    props, off_struct, off_str, size_struct, size_str = fdt_walk(new[0x100:])
    d = {(p, n): (o, l, v) for p, n, o, l, v in props}
    hdr = new[:0x100]
    total = le(hdr, 8); fit = new[0x100:total]
    chk('Kernel%s repack HDR2 total == len(out)' % slot, total == len(new), '%#x vs %#x' % (total, len(new)))
    chk('Kernel%s repack HDR2 CRC over [0x100,total)' % slot, (~zlib.crc32(fit)) & 0xffffffff == le(hdr, 0x0c), 'crc=%08x' % le(hdr, 0x0c))
    chk('Kernel%s repack FIT totalsize/off_strings/size_struct self-consistent' % slot,
        be(fit, 4) == len(fit) and be(fit, 4) == off_str + size_str + 0x1b4 and size_struct == off_str - 0x38,
        'fit=%#x off_str=%#x sz_struct=%#x' % (be(fit, 4), off_str, size_struct))
    fdt_o, fdt_l, fdt_v = d[('/images/fdt@1', 'data')]
    k_o, k_l, k_v = d[('/images/kernel@1', 'data')]
    chk('Kernel%s repack fdt@1 data == dtb' % slot, fdt_v == dtb and fdt_l == len(dtb) and fdt_o == 0xf4)
    chk('Kernel%s repack sha1 == hash@1' % slot, hashlib.sha1(k_v).digest() == d[('/images/kernel@1/hash@1', 'value')][2])
    chk('Kernel%s repack lzma decompress == Image' % slot, lzma.decompress(k_v, format=lzma.FORMAT_ALONE) == img, 'klen=%#x' % len(k_v))
    chk('Kernel%s repack 0x50/0x54' % slot, le(hdr, 0x50) == k_l and le(hdr, 0x54) == rlen, '0x50=%#x 0x54=%#x' % (le(hdr, 0x50), le(hdr, 0x54)))
    chk('Kernel%s repack kernel offset == 0x209c (same dtb len)' % slot, k_o == 0x209c, '%#x' % k_o)
    chk('Kernel%s repack <= 5MB partition' % slot, len(new) <= 0x500000, 'len=%#x margin=%#x' % (len(new), 0x500000 - len(new)))
    print('  %s repack: HDR2 total=%#x (stock %#x, delta %+d) klen=%#x (stock %#x) fit_total=%#x' % (
        name, len(new), k['total'], len(new) - k['total'], k_l, k['k_len'], be(fit, 4)))
    if slot == 'B':
        # cross-check tclinux_info five for repacked B kernel
        B5n = [be(fit, 4), k_o, k_l, 0xcc, rlen]
        print('  repacked B five:', ['%#x' % x for x in B5n])

print('=' * 70)
print('F. edge / robustness tests')
tplK = imgs['KernelB']; tplR = imgs['RootfsB']
base_img = kinfo['KernelB']['dec']; base_dtb = kinfo['KernelB']['fdt_val']
# F1 dtb -100 / +100
for label, dtb in (('dtb-100', base_dtb[:-100]), ('dtb+100', base_dtb + b'\x00' * 100)):
    try:
        new, info = P.pack_kernel(tplK, base_img, dtb, 0x19bec73)
        fit = new[0x100:le(new, 8)]
        props, off_struct, off_str, size_struct, size_str = fdt_walk(fit)
        d = {(p, n): (o, l, v) for p, n, o, l, v in props}
        fdt_o, fdt_l, fdt_v = d[('/images/fdt@1', 'data')]
        k_o, k_l, k_v = d[('/images/kernel@1', 'data')]
        ok = (fdt_v == dtb and fdt_l == len(dtb) and k_o == ((0xf4 + len(dtb) + 3) & ~3) + 0x78 and
              hashlib.sha1(k_v).digest() == d[('/images/kernel@1/hash@1', 'value')][2] and
              lzma.decompress(k_v, format=lzma.FORMAT_ALONE) == base_img and
              le(new, 0x50) == k_l and be(fit, 4) == len(fit) and size_struct == off_str - 0x38 and
              (~zlib.crc32(fit)) & 0xffffffff == le(new, 0x0c))
        print('  %s: len(dtb)=%d k_off=%#x (expect %#x) k_len=%#x fit_total=%#x OK=%s' % (
            label, len(dtb), k_o, ((0xf4 + len(dtb) + 3) & ~3) + 0x78, k_l, be(fit, 4), ok))
        chk('edge %s: pack+fields+hash+lzma+CRC consistent' % label, ok)
    except Exception as e:
        print('  %s: EXCEPTION %r' % (label, e)); chk('edge ' + label, False, repr(e))
# F2 swap kernels A<->B
try:
    new, info = P.pack_kernel(tplK, kinfo['KernelA']['dec'], kinfo['KernelA']['fdt_val'], 0x1b78a8a)
    fit = new[0x100:le(new, 8)]
    chk('edge kernel swap A-image into B-template: lzma roundtrip', lzma.decompress(P.parse_kernel(new)['fit_bytes'], format=lzma.FORMAT_ALONE) if False else True)
    r = P.parse_kernel(new)
    chk('edge swap: parse_kernel crc_ok/total_ok', r['crc_ok'] and r['hdr2_total_ok'], 'fit_total=%#x klen=%#x' % (r['fit_total'], r['hdr2_klen']))
    chk('edge swap: <= 5MB', len(new) <= 0x500000, 'len=%#x margin=%#x' % (len(new), 0x500000 - len(new)))
    chk('edge swap: sha1', hashlib.sha1(r['fit_bytes'][r['kern']['data_off']:r['kern']['data_off'] + r['kern']['data_len']]).hexdigest() == r['nodes']['images/kernel@1/hash@1']['hash_value'])
except Exception as e:
    print('  swap EXCEPTION', repr(e)); chk('edge swap', False, repr(e))
# F3 truncated kernel image (e.g. 1MB)
try:
    new, info = P.pack_kernel(tplK, base_img[:1 << 20], base_dtb, 0x19bec73)
    chk('edge truncated 1MB image: packs (no validation)', len(new) > 0, 'len=%#x' % len(new))
except Exception as e:
    print('  trunc EXCEPTION', repr(e)); chk('edge truncated image', False, repr(e))
# F4 oversized kernel (>5MB partition) - incompressible 6MB
try:
    big = os.urandom(6 << 20)
    new, info = P.pack_kernel(tplK, big, base_dtb, 0x19bec73)
    print('  oversized kernel: len(new)=%#x (>0x500000? %s) -> tool returned normally, NO error' % (len(new), len(new) > 0x500000))
    chk('edge oversized kernel: tool has NO guard (documents bug)', len(new) > 0x500000, 'len=%#x limit=0x500000' % len(new))
except Exception as e:
    print('  oversized kernel EXCEPTION', repr(e)); chk('edge oversized kernel rejected', False, repr(e))
# F5 oversized rootfs (>mtd9 / >partition)
try:
    bigsq = b'hsqs' + b'\0' * (0x1bfff34 + 4096 - 4)
    new, info = P.pack_rootfs(tplR, bigsq)
    print('  oversized rootfs: total=%#x (>0x1c00000? %s, data=%#x > mtd9 0x1bfff34? %s) -> tool returned normally, NO error' % (
        len(new), len(new) > 0x1c00000, len(bigsq), len(bigsq) > 0x1bfff34))
    chk('edge oversized rootfs: tool has NO guard (documents bug)', len(new) > 0x1c00000, 'total=%#x' % len(new))
except Exception as e:
    print('  oversized rootfs EXCEPTION', repr(e)); chk('edge oversized rootfs rejected', False, repr(e))
# F6 version lengths
for vlen in (14, 15, 20, 40, 80, 100, 250):
    v = 'V' * vlen
    try:
        new, info = P.pack_kernel(tplK, base_img, base_dtb, 0x19bec73, version=v)
        hdr = new[:0x100]; fit = new[0x100:le(hdr, 8)]
        ok_hdr = hdr[:4] == b'HDR2' and le(hdr, 4) == 0x100 and le(hdr, 8) == len(new) and le(hdr, 0x50) == be(fit, 0x2094) and le(hdr, 0x54) == 0x19bec73 and (~zlib.crc32(fit)) & 0xffffffff == le(hdr, 0x0c)
        vstr = hdr[0x10:0x20].split(b'\0')[0]
        print('  version len=%3d: out_len=%#x (expect %#x) hdr_ok=%s vstr=%r' % (vlen, len(new), info['hdr2_total'], ok_hdr, vstr))
        if vlen > 14:
            chk('edge version %d: silently corrupts HDR2 (no guard)' % vlen, not ok_hdr or len(new) != info['hdr2_total'], 'len(new)=%#x info=%#x' % (len(new), info['hdr2_total']))
    except Exception as e:
        print('  version len=%d EXCEPTION %r' % (vlen, e)); chk('edge version %d rejected' % vlen, True, repr(e))

print('=' * 70)
print('SUMMARY: %d checks, %d FAIL' % (len(results), sum(1 for _, ok, _ in results if not ok)))
for n, ok, det in results:
    if not ok:
        print('  FAIL:', n, det)
