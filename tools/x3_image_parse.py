#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
x3_image_parse.py -- offline parser for Raytheon X3 (FiberHome SR3101FA_R1A,
EcoNet EN7523, ARMv7) boot images: Kernel (HDR2+FIT) and Rootfs (FIT+squashfs),
flag partitions, and the tclinux_info bootargs field.

Read-only: never touches a device or modifies its inputs.

Usage:
  x3_image_parse.py kernel  <mtd3.bin|KernelB.bin> [--json]
  x3_image_parse.py rootfs  <mtd6.bin|RootfsB.bin> [--json]
  x3_image_parse.py flag    <mtd1.bin|flag.bin>
  x3_image_parse.py info    [--dump DIR] [--cmdline "tclinux_info=..."]
        Parse KernelA/B + RootfsA/B from DIR (default: x4-re/x3_dump) and
        reconstruct the 10-number tclinux_info string, optionally comparing
        it with a captured /proc/cmdline.
  x3_image_parse.py all     [--dump DIR]     (same as info, verbose)
  x3_image_parse.py extract-kernel <mtd3.bin> <out.bin>   raw LZMA payload
  x3_image_parse.py extract-dtb    <mtd3.bin> <out.dtb>   fdt@1 data
  x3_image_parse.py extract-squashfs <mtd6.bin> <out.sqfs>

Verified against the 2026-12-30 backup of X3 (x4-re/x3_dump):
  * HDR2 CRC32  = CRC32(init=0xffffffff, no final xor) over bytes [0x100, total_len)
                  stored little-endian at HDR2+0x0c.
  * flag CRC32  = CRC32(init=0xffffffff, no final xor) over bytes [0,12), written
                  big-endian (i.e. bswap32 then little-endian) at [12,16).
  * FIT sha1    = sha1 over the "data" property value of kernel@1 / filesystem@1.
"""
import sys, os, struct, zlib, hashlib, json, datetime

# ---------------------------------------------------------------- constants
HDR2_MAGIC = b'HDR2'
HDR2_SIZE = 0x100
DEFAULT_DUMP = '<workspace>/x4-re/x3_dump'
KERNEL_PART_MAX = 0x500000          # mtd3 / mtd7
ROOTFS_PART_MAX = 0x1c00000         # mtd6 / mtd10
ROOTFS_DATA_MAX = ROOTFS_PART_MAX - 0xcc  # mtd5 / mtd9 = 0x1bfff34
FIT_TAIL_PAD = 0x1b4                # zero padding between strings and totalsize

# tclinux_info "hidden base" ([0x81f5ac40] on X3 == 0); kept for documentation
FLASH_OFFSET_BASE = 0


# ---------------------------------------------------------------- helpers
def crc32_noxor(data: bytes) -> int:
    """CRC32, init 0xffffffff, no final xor (as used by HDR2 and flag CRC)."""
    return (zlib.crc32(data) & 0xffffffff) ^ 0xffffffff


def crc32_bswap(data: bytes) -> int:
    """flag CRC as stored: big-endian bytes of crc32_noxor."""
    v = crc32_noxor(data)
    return struct.unpack('<I', struct.pack('>I', v))[0]


def u32le(b, o=0):
    return struct.unpack('<I', b[o:o + 4])[0]


def u32be(b, o=0):
    return struct.unpack('>I', b[o:o + 4])[0]


def cstr(b, o=0, maxlen=200):
    e = b.find(b'\0', o, o + maxlen)
    if e < 0:
        e = min(len(b), o + maxlen)
    return b[o:e].decode('latin1')


# ---------------------------------------------------------------- FDT parser
class FDT:
    """Minimal flattened-device-tree parser (version 17).

    The vendor FITs are non-standard in one respect: the payload ("data"
    property of kernel@1 / filesystem@1) is stored *inline* in the structure
    block instead of being referenced by an external offset (u-boot FIT allows
    inline data; it treats a data property whose length is not 4 or 8 as
    inline data).
    """

    def __init__(self, buf, base=0, name='fdt'):
        self.buf = buf
        self.base = base
        self.name = name
        self.raw_header = buf[base:base + 40]
        (self.magic, self.totalsize, self.off_dt_struct, self.off_dt_strings,
         self.off_mem_rsvmap, self.version, self.last_comp_version,
         self.boot_cpuid_phys, self.size_dt_strings,
         self.size_dt_struct) = struct.unpack('>10I', self.raw_header)
        self.strings = buf[base + self.off_dt_strings:
                           base + self.off_dt_strings + self.size_dt_strings]
        self.nodes = []      # flat list of (path, node_dict)
        self.root = None
        self.end_offset = None
        self.tokens = []     # (offset, kind, name, len, value_offset)

    def str_at(self, noff):
        e = self.strings.find(b'\0', noff)
        return self.strings[noff:e if e >= 0 else len(self.strings)].decode('latin1')

    def valid(self):
        return self.magic == 0xd00dfeed and self.version == 17

    def parse(self):
        b = self.buf
        p = self.base + self.off_dt_struct
        end = self.base + self.off_dt_struct + self.size_dt_struct
        stack = []
        while p + 4 <= end:
            tok_off = p - self.base
            tok = u32be(b, p)
            p += 4
            if tok == 1:  # BEGIN_NODE
                e = b.find(b'\0', p, end)
                nm = b[p:e].decode('latin1')
                p = (e + 4) & ~3
                node = {'name': nm, 'props': [], 'children': [], 'offset': tok_off}
                if stack:
                    stack[-1]['children'].append(node)
                    pp = stack[-1]['path']
                    node['path'] = ('' if pp == '/' else pp) + '/' + nm
                else:
                    node['path'] = '/'
                    self.root = node
                stack.append(node)
                self.nodes.append((node['path'], node))
                self.tokens.append((tok_off, 'node', nm, 0, None))
            elif tok == 2:  # END_NODE
                if stack:
                    stack.pop()
                self.tokens.append((tok_off, 'end_node', None, 0, None))
            elif tok == 3:  # PROP
                ln = u32be(b, p)
                noff = u32be(b, p + 4)
                p += 8
                vstart = p - self.base
                val = b[p:p + ln]
                p += (ln + 3) & ~3
                nm = self.str_at(noff)
                if stack:
                    stack[-1]['props'].append(
                        {'name': nm, 'len': ln, 'offset': vstart, 'value': val})
                self.tokens.append((tok_off, 'prop', nm, ln, vstart))
            elif tok == 4:  # NOP
                continue
            elif tok == 9:  # END
                self.end_offset = tok_off
                break
            else:
                self.tokens.append((tok_off, 'unknown', hex(tok), 0, None))
                break
        return self

    # ---- lookup helpers (works on parsed tree)
    def node(self, path):
        for pth, n in self.nodes:
            if pth == path:
                return n
        return None

    def prop(self, path, name):
        n = self.node(path)
        if not n:
            return None
        for pr in n['props']:
            if pr['name'] == name:
                return pr
        return None

    def propval(self, path, name, default=None):
        pr = self.prop(path, name)
        return default if pr is None else pr['value']

    def propint(self, path, name, default=None):
        v = self.propval(path, name)
        if v is None:
            return default
        if len(v) == 4:
            return struct.unpack('>I', v)[0]
        if len(v) == 1:
            return v[0]
        return int.from_bytes(v, 'big')


def parse_fit(buf, base=0, label='FIT'):
    f = FDT(buf, base, label).parse()
    return f


# ---------------------------------------------------------------- HDR2/FIT kernel
def parse_kernel(data: bytes, label='kernel'):
    """Parse Kernel image = HDR2 (0x100) + FIT."""
    out = {'kind': 'kernel', 'label': label, 'size': len(data), 'issues': []}
    if len(data) < 0x100 or data[:4] != HDR2_MAGIC:
        out['issues'].append('not a HDR2 image')
        return out
    h = data[:0x100]
    hdr = {
        'magic': h[:4].decode('latin1'),
        'hdr_size': u32le(h, 0x04),
        'total_len': u32le(h, 0x08),
        'crc32': u32le(h, 0x0c),
        'version': cstr(h, 0x10, 32),
        'field_0x30': u32le(h, 0x30),
        'kernel_len': u32le(h, 0x50),
        'rootfs_len': u32le(h, 0x54),
        'field_0x58': u32le(h, 0x58),
        'board_str': cstr(h, 0x5c, 32),
        'field_0x7c_le': u32le(h, 0x7c),
        'field_0x7c_hex': h[0x7c:0x80].hex(),
        'raw': h.hex(),
    }
    out['hdr2'] = hdr
    # ---- header sanity
    if hdr['hdr_size'] != 0x100:
        out['issues'].append('HDR2 hdr_size != 0x100')
    fit_len = struct.unpack('>I', data[0x100 + 4:0x100 + 8])[0] \
        if len(data) >= 0x108 else 0
    if hdr['total_len'] != 0x100 + fit_len:
        out['issues'].append('HDR2 total_len (%#x) != 0x100 + FIT totalsize (%#x)'
                             % (hdr['total_len'], 0x100 + fit_len))
    # ---- CRC32 coverage: bytes [0x100, total_len)
    total = min(hdr['total_len'], len(data))
    fit_bytes = data[0x100:total]
    crc = crc32_noxor(fit_bytes)
    hdr['crc32_calc'] = crc
    hdr['crc32_ok'] = (crc == hdr['crc32'])
    if not hdr['crc32_ok']:
        out['issues'].append('HDR2 CRC mismatch: stored %08x calc %08x'
                             % (hdr['crc32'], crc))
    # ---- FIT
    fit = parse_fit(data, 0x100, label + '/FIT')
    out['fit'] = fit
    if not fit.valid():
        out['issues'].append('FIT magic/version invalid')
        return out
    if fit.totalsize != fit_len:
        out['issues'].append('FIT totalsize field mismatch')
    if fit.off_dt_strings + fit.size_dt_strings + FIT_TAIL_PAD != fit.totalsize:
        out['issues'].append('FIT tail padding is not 0x1b4 (%#x)'
                             % (fit.totalsize - fit.off_dt_strings - fit.size_dt_strings))
    # ---- images
    imgs = {}
    for path in ('/images/fdt@1', '/images/kernel@1'):
        n = fit.node(path)
        if not n:
            out['issues'].append('missing node ' + path)
            continue
        d = fit.prop(path, 'data')
        if d is None:
            out['issues'].append('missing data in ' + path)
            continue
        imgs[path] = {
            'data_offset': d['offset'],
            'data_len': d['len'],
            'description': cstr(fit.propval(path, 'description', b'')),
            'type': cstr(fit.propval(path, 'type', b'')),
            'arch': cstr(fit.propval(path, 'arch', b'')),
            'os': cstr(fit.propval(path, 'os', b'')),
            'compression': cstr(fit.propval(path, 'compression', b'')),
            'load': fit.propint(path, 'load'),
            'entry': fit.propint(path, 'entry'),
        }
    out['images'] = imgs
    # ---- hashes
    hashes = {}
    for path in ('/images/kernel@1', '/images/fdt@1'):
        hp = path + '/hash@1'
        if fit.node(hp) is None:
            continue
        algo = cstr(fit.propval(hp, 'algo', b''), 0)
        val = fit.propval(hp, 'value', b'')
        d = fit.prop(path, 'data')
        if d is None:
            continue
        if algo == 'sha1':
            calc = hashlib.sha1(d['value']).digest()
        elif algo == 'md5':
            calc = hashlib.md5(d['value']).digest()
        else:
            calc = None
        hashes[path] = {
            'algo': algo, 'stored': val.hex(), 'calc': calc.hex() if calc else None,
            'ok': (calc == val) if calc else None, 'data_len': d['len'],
        }
        if calc is not None and calc != val:
            out['issues'].append('FIT %s hash mismatch' % path)
    out['hashes'] = hashes
    # ---- configurations
    conf = {}
    default = fit.propval('/configurations', 'default')
    if default is not None:
        conf['default'] = cstr(default)
        cpath = '/configurations/' + conf['default']
        cn = fit.node(cpath)
        if cn:
            conf['node'] = cpath
            conf['kernel'] = cstr(fit.propval(cpath, 'kernel', b''))
            conf['fdt'] = cstr(fit.propval(cpath, 'fdt', b''))
            conf['description'] = cstr(fit.propval(cpath, 'description', b''))
        else:
            out['issues'].append('default config node missing: ' + cpath)
    else:
        out['issues'].append('missing /configurations')
    out['config'] = conf
    # ---- root timestamp/description
    out['timestamp'] = fit.propint('/', 'timestamp')
    out['description'] = cstr(fit.propval('/', 'description', b''))
    out['fit_totalsize'] = fit.totalsize
    # ---- LZMA header of kernel payload
    kd = fit.prop('/images/kernel@1', 'data')['value'] if fit.prop('/images/kernel@1', 'data') else b''
    if len(kd) >= 13 and kd[0] == 0x5d:
        out['lzma'] = {
            'props': kd[0],
            'dict_size': struct.unpack('<I', kd[1:5])[0],
            'uncompressed_size': struct.unpack('<Q', kd[5:13])[0],
        }
    # ---- HDR2 cross fields
    kl = imgs.get('/images/kernel@1', {}).get('data_len')
    rl = hdr['rootfs_len']
    if kl is not None and kl != hdr['kernel_len']:
        out['issues'].append('HDR2+0x50 (%#x) != kernel@1 data len (%#x)'
                             % (hdr['kernel_len'], kl))
    out['hdr2']['kernel_len_ok'] = (kl == hdr['kernel_len'])
    return out


# ---------------------------------------------------------------- rootfs
def squashfs_info(data: bytes, base=0):
    """Parse squashfs 4.0 superblock located at data[base:]."""
    out = {'ok': False, 'base': base}
    if data[base:base + 4] != b'hsqs':
        return out
    o = base

    def u32(x):
        return struct.unpack('<I', data[o + x:o + x + 4])[0]

    def u64(x):
        return struct.unpack('<Q', data[o + x:o + x + 8])[0]
    super_len = 96
    out.update({
        'ok': True,
        'magic': 'hsqs',
        'inodes': u32(0x04),
        'mkfs_time': u32(0x08),
        'mkfs_time_str': datetime.datetime.utcfromtimestamp(u32(0x08)).strftime('%Y-%m-%d %H:%M:%S UTC'),
        'block_size': u32(0x0c),
        'fragments': u32(0x10),
        'compression': struct.unpack('<H', data[o + 0x14:o + 0x16])[0],
        'block_log': struct.unpack('<H', data[o + 0x16:o + 0x18])[0],
        'flags': struct.unpack('<H', data[o + 0x18:o + 0x1a])[0],
        'no_ids': struct.unpack('<H', data[o + 0x1a:o + 0x1c])[0],
        'major': struct.unpack('<H', data[o + 0x1c:o + 0x1e])[0],
        'minor': struct.unpack('<H', data[o + 0x1e:o + 0x20])[0],
        'root_inode': u64(0x20),
        'bytes_used': u64(0x28),
        'id_table_start': u64(0x30),
        'xattr_id_table_start': u64(0x38),
        'inode_table_start': u64(0x40),
        'directory_table_start': u64(0x48),
        'fragment_table_start': u64(0x50),
        'lookup_table_start': u64(0x58),
        'superblock_len': super_len,
    })
    out['compression_name'] = {1: 'gzip', 2: 'lzma', 3: 'lzo', 4: 'xz', 5: 'lz4', 6: 'zstd'}.get(
        out['compression'], 'unknown(%d)' % out['compression'])
    return out


def parse_rootfs(data: bytes, label='rootfs'):
    """Parse Rootfs image = FIT whose filesystem@1 data is the squashfs."""
    out = {'kind': 'rootfs', 'label': label, 'size': len(data), 'issues': []}
    fit = parse_fit(data, 0, label + '/FIT')
    out['fit'] = fit
    if not fit.valid():
        out['issues'].append('rootfs FIT magic invalid')
        return out
    out['fit_totalsize'] = fit.totalsize
    out['timestamp'] = fit.propint('/', 'timestamp')
    out['description'] = cstr(fit.propval('/', 'description', b''))
    # nodes / props
    for path in ('/images/filesystem@1', '/images/filesystem@1/hash@1'):
        n = fit.node(path)
        if not n:
            out['issues'].append('missing node ' + path)
    d = fit.prop('/images/filesystem@1', 'data')
    h = fit.prop('/images/filesystem@1/hash@1', 'value')
    algo = cstr(fit.propval('/images/filesystem@1/hash@1', 'algo', b''))
    fs = {
        'data_offset': d['offset'] if d else None,
        'data_len': d['len'] if d else None,
        'description': cstr(fit.propval('/images/filesystem@1', 'description', b'')),
        'type': cstr(fit.propval('/images/filesystem@1', 'type', b'')),
        'arch': cstr(fit.propval('/images/filesystem@1', 'arch', b'')),
        'os': cstr(fit.propval('/images/filesystem@1', 'os', b'')),
        'compression': cstr(fit.propval('/images/filesystem@1', 'compression', b'')),
        'hash_algo': algo,
        'hash_stored': h['value'].hex() if h else None,
    }
    out['filesystem'] = fs
    if d:
        if fs['hash_algo'] == 'sha1':
            calc = hashlib.sha1(d['value']).digest()
        elif fs['hash_algo'] == 'md5':
            calc = hashlib.md5(d['value']).digest()
        else:
            calc = None
        fs['hash_calc'] = calc.hex() if calc else None
        fs['hash_ok'] = (calc == h['value']) if (calc and h) else None
        if fs['hash_ok'] is False:
            out['issues'].append('rootfs filesystem hash mismatch')
    # layout checks
    if fit.off_dt_struct + fit.size_dt_struct != fit.off_dt_strings:
        out['issues'].append('rootfs struct/strings layout non-contiguous')
    if fit.off_dt_strings + fit.size_dt_strings + FIT_TAIL_PAD != fit.totalsize:
        out['issues'].append('rootfs tail padding is not 0x1b4 (%#x)'
                             % (fit.totalsize - fit.off_dt_strings - fit.size_dt_strings))
    # squashfs
    if d is not None:
        sq_base = d['offset']
        sq = squashfs_info(data, sq_base)
        out['squashfs'] = sq
        if not sq['ok']:
            out['issues'].append('squashfs superblock not found at data offset %#x' % sq_base)
        else:
            if sq['bytes_used'] != d['len']:
                out['issues'].append('squashfs bytes_used (%#x) != filesystem@1 data len (%#x)'
                                     % (sq['bytes_used'], d['len']))
            if sq_base + sq['bytes_used'] > fit.totalsize:
                out['issues'].append('squashfs extends beyond FIT totalsize')
    return out


# ---------------------------------------------------------------- flags
def parse_flag(data: bytes, label='flag'):
    out = {'kind': 'flag', 'label': label, 'size': len(data), 'issues': []}
    if len(data) < 16:
        out['issues'].append('flag shorter than 16 bytes')
        return out
    f = data[:16]
    stored = u32le(f, 12)
    calc = crc32_bswap(f[:12])
    out.update({
        'raw': f.hex(),
        'kernel': f[0], 'rootfs': f[1],
        'reserved': f[2:12].hex(),
        'reserved_nonzero': any(f[2:12]),
        'crc32_stored_le': stored,
        'crc32_stored_bytes': f[12:16].hex(),
        'crc32_noxor': crc32_noxor(f[:12]),
        'crc32_calc_be_bytes': struct.pack('>I', crc32_noxor(f[:12])).hex(),
        'crc32_ok': (calc == stored),
    })
    if not out['crc32_ok']:
        out['issues'].append('flag CRC mismatch: stored %08x calc %08x (bswap)' % (stored, calc))
    return out


# ---------------------------------------------------------------- tclinux_info
def tclinux_info_from_parts(kernels, rootfses):
    """Reconstruct the 10-number tclinux_info string exactly as U-Boot
    0x81e1c688 does for bootflag=%d order: structA then structB where each is
    (FIT totalsize, kernel data offset, kernel data len, rootfs data offset,
     rootfs data len)."""
    nums = []
    for k in kernels:
        fit = k['fit']
        kd = k['images']['/images/kernel@1']
        nums += [fit.totalsize, kd['data_offset'] + FLASH_OFFSET_BASE,
                 kd['data_len']]
        # the 4th/5th number come from the *paired* rootfs
    # interleave: A: fit, koff, klen, rootfsA off, rootfsA len, then B...
    nums = []
    for k, r in zip(kernels, rootfses):
        fit = k['fit']
        kd = k['images']['/images/kernel@1']
        fs = r['filesystem']
        nums += [fit.totalsize, kd['data_offset'] + FLASH_OFFSET_BASE,
                 kd['data_len'], fs['data_offset'], fs['data_len']]
    return 'tclinux_info=' + ','.join('0x%x' % n for n in nums), nums


def predict_bootargs(kA, kB, rA, rB, bootflag=0, env=None):
    """Rebuild the bootargs U-Boot produces (19 env names, fixed order)."""
    env = dict(env or {})
    # setenv done by imgread (0x81e0d3fc..0x81e0d41c / 0x81e0d474..0x81e0d494)
    if bootflag == 0:
        env['root'] = '/dev/mtdblock5 ro'
    else:
        env['root'] = '/dev/mtdblock9 ro'
    env['rootfstype'] = 'squashfs'
    env['bootflag'] = '0' if bootflag == 0 else '1'
    ti, _ = tclinux_info_from_parts([kA, kB], [rA, rB])
    env['tclinux_info'] = ti.split('=', 1)[1]
    # default env values that the loop appends (from U-Boot default env,
    # 0x81e2f6e2..0x81e2f84f); 'console' is the only one not set by imgread
    defaults = {
        'sdram_conf': '0x00108893',
        'vendor_name': 'ECONET Technologies Corp.',
        'product_name': 'xPON ONU',
        'ethaddr': '00:AA:BB:01:23:40',
        'snmp_sysobjid': '1.2.3.4.5',
        'country_code': 'ff',
        'ether_gpio': '0c',
        'power_gpio': '1515',
        'dsl_gpio': '0b',
        'internet_gpio': '02',
        'multi_upgrade_gpio': '0b020400000000000000000000000000',
        'onu_type': '2',
        'qdma_init': '22',
        'console': 'ttyS0,115200n8 earlycon',
        'board_args': '0',
    }
    for k, v in defaults.items():
        env.setdefault(k, v)
    # order of the 19-name table at 0x81e3ba54 (0x81e1c940 loop)
    order = ['sdram_conf', 'vendor_name', 'product_name', 'ethaddr',
             'snmp_sysobjid', 'country_code', 'ether_gpio', 'power_gpio',
             'dsl_gpio', 'internet_gpio', 'multi_upgrade_gpio', 'onu_type',
             'qdma_init', 'root', 'rootfstype', 'console', 'bootflag',
             'board_args', 'tclinux_info']
    parts = []
    for name in order:
        if name in env and env[name] is not None:
            parts.append('%s=%s' % (name, env[name]))
    return ' '.join(parts) + ' '


# ---------------------------------------------------------------- CLI pretty
def fmt_kernel(d):
    L = []
    L.append('=' * 78)
    L.append('KERNEL image  [%s]  size=%d (%#x)' % (d['label'], d['size'], d['size']))
    if 'hdr2' not in d:
        L.append('  !! ' + '; '.join(d['issues']))
        return '\n'.join(L)
    h = d['hdr2']
    L.append('-- HDR2 (0x100 bytes) --')
    L.append('  0x00 magic            : %r' % h['magic'])
    L.append('  0x04 header size      : %#x' % h['hdr_size'])
    L.append('  0x08 total length     : %#x (%d)  (= 0x100 + FIT totalsize %#x)'
             % (h['total_len'], h['total_len'], h['total_len'] - 0x100))
    L.append('  0x0c CRC32 (LE)       : %#08x   calc=%#08x  %s   [CRC32 init=0xffffffff, no final xor, over bytes 0x100..total_len) = FIT]'
             % (h['crc32'], h['crc32_calc'], 'OK' if h['crc32_ok'] else 'MISMATCH'))
    L.append('  0x10 version string   : %r' % h['version'])
    L.append('  0x30 u32              : %#x (%d)' % (h['field_0x30'], h['field_0x30']))
    L.append('  0x50 kernel len       : %#x (%d)   [= kernel@1 data len: %s]'
             % (h['kernel_len'], h['kernel_len'],
                'OK' if h['kernel_len_ok'] else 'MISMATCH'))
    L.append('  0x54 rootfs len       : %#x (%d)   [= filesystem@1 data len = squashfs bytes_used]'
             % (h['rootfs_len'], h['rootfs_len']))
    L.append('  0x58 u32              : %#x' % h['field_0x58'])
    L.append('  0x5c string           : %r' % h['board_str'])
    L.append('  0x7c 4 bytes          : %s  (LE u32 %#x)' % (h['field_0x7c_hex'], h['field_0x7c_le']))
    L.append('')
    fit = d['fit']
    L.append('-- FIT (FDT v%d, totalsize=%#x) --' % (fit.version, fit.totalsize))
    L.append('  off_dt_struct=%#x size_dt_struct=%#x  off_dt_strings=%#x size_dt_strings=%#x  off_mem_rsvmap=%#x'
             % (fit.off_dt_struct, fit.size_dt_struct, fit.off_dt_strings,
                fit.size_dt_strings, fit.off_mem_rsvmap))
    L.append('  struct %#x..%#x  strings %#x..%#x  tail-zero-pad %#x'
             % (fit.off_dt_struct, fit.off_dt_struct + fit.size_dt_struct,
                fit.off_dt_strings, fit.off_dt_strings + fit.size_dt_strings,
                fit.totalsize - fit.off_dt_strings - fit.size_dt_strings))
    L.append('  timestamp             : %#x (%s UTC)' % (
        d['timestamp'], datetime.datetime.utcfromtimestamp(d['timestamp']).strftime('%Y-%m-%d %H:%M:%S')
        if d['timestamp'] is not None else '?'))
    L.append('  description           : %r' % d['description'])
    L.append('  FDT node/property tree (with offsets in FIT):')
    for path, n in fit.nodes:
        L.append('    %-28s node@%#06x' % (path, n['offset']))
        for pr in n['props']:
            v = pr['value']
            if pr['name'] == 'data':
                L.append('        %-14s @%#06x len=%#x (%d)' % (pr['name'], pr['offset'], pr['len'], pr['len']))
            elif pr['name'] == 'value':
                L.append('        %-14s @%#06x len=%d  %s' % (pr['name'], pr['offset'], pr['len'], v.hex()))
            elif len(v) <= 64 and all(32 <= c < 127 or c == 0 for c in v):
                L.append('        %-14s = %r' % (pr['name'], cstr(v)))
            elif len(v) == 4:
                L.append('        %-14s = %#x' % (pr['name'], struct.unpack('>I', v)[0]))
            else:
                L.append('        %-14s len=%d  %s' % (pr['name'], pr['len'], v[:24].hex()))
    L.append('  images:')
    for p, im in d['images'].items():
        L.append('    %s: data@%#x len=%#x (%d) type=%s arch=%s os=%s comp=%s load=%s entry=%s'
                 % (p, im['data_offset'], im['data_len'], im['data_len'],
                    im['type'], im['arch'], im['os'], im['compression'],
                    ('%#x' % im['load']) if im['load'] is not None else None,
                    ('%#x' % im['entry']) if im['entry'] is not None else None))
    L.append('  hashes:')
    for p, hh in d['hashes'].items():
        L.append('    %s %s: stored=%s calc=%s %s'
                 % (p, hh['algo'], hh['stored'], hh['calc'],
                    'OK' if hh['ok'] else 'MISMATCH'))
    if 'config' in d and d['config']:
        L.append('  config: default=%s kernel=%s fdt=%s'
                 % (d['config'].get('default'), d['config'].get('kernel'), d['config'].get('fdt')))
    if 'lzma' in d:
        L.append('  kernel payload LZMA header: props=%#x dict=%#x uncompressed_size=%#x (%d)'
                 % (d['lzma']['props'], d['lzma']['dict_size'],
                    d['lzma']['uncompressed_size'], d['lzma']['uncompressed_size']))
    if d['issues']:
        L.append('  ISSUES: ' + '; '.join(d['issues']))
    return '\n'.join(L)


def fmt_rootfs(d):
    L = []
    L.append('=' * 78)
    L.append('ROOTFS image  [%s]  size=%d (%#x)' % (d['label'], d['size'], d['size']))
    if 'fit' not in d:
        L.append('  !! ' + '; '.join(d['issues']))
        return '\n'.join(L)
    fit = d['fit']
    L.append('-- FIT/FDT (starts at offset 0; there is NO HDR2 in rootfs) --')
    L.append('  totalsize=%#x  off_dt_struct=%#x size_dt_struct=%#x  off_dt_strings=%#x size_dt_strings=%#x  off_mem_rsvmap=%#x'
             % (fit.totalsize, fit.off_dt_struct, fit.size_dt_struct,
                fit.off_dt_strings, fit.size_dt_strings, fit.off_mem_rsvmap))
    L.append('  struct %#x..%#x  strings %#x..%#x  tail-zero-pad %#x'
             % (fit.off_dt_struct, fit.off_dt_struct + fit.size_dt_struct,
                fit.off_dt_strings, fit.off_dt_strings + fit.size_dt_strings,
                fit.totalsize - fit.off_dt_strings - fit.size_dt_strings))
    L.append('  timestamp             : %#x (%s UTC)' % (
        d['timestamp'], datetime.datetime.utcfromtimestamp(d['timestamp']).strftime('%Y-%m-%d %H:%M:%S')
        if d['timestamp'] is not None else '?'))
    L.append('  description           : %r' % d['description'])
    L.append('  FDT node/property tree (with offsets):')
    for path, n in fit.nodes:
        L.append('    %-28s node@%#06x' % (path, n['offset']))
        for pr in n['props']:
            v = pr['value']
            if pr['name'] == 'data':
                L.append('        %-14s @%#06x len=%#x (%d)  [inline squashfs]' % (pr['name'], pr['offset'], pr['len'], pr['len']))
            elif pr['name'] == 'value':
                L.append('        %-14s @%#06x len=%d  %s' % (pr['name'], pr['offset'], pr['len'], v.hex()))
            elif len(v) <= 64 and all(32 <= c < 127 or c == 0 for c in v):
                L.append('        %-14s = %r' % (pr['name'], cstr(v)))
            elif len(v) == 4:
                L.append('        %-14s = %#x' % (pr['name'], struct.unpack('>I', v)[0]))
            else:
                L.append('        %-14s len=%d  %s' % (pr['name'], pr['len'], v[:24].hex()))
    fs = d['filesystem']
    L.append('  filesystem@1: data@%#x len=%#x (%d) type=%s arch=%s os=%s comp=%s'
             % (fs['data_offset'], fs['data_len'], fs['data_len'], fs['type'],
                fs['arch'], fs['os'], fs['compression']))
    L.append('  hash@1 %s: stored=%s calc=%s %s'
             % (fs['hash_algo'], fs['hash_stored'], fs.get('hash_calc'),
                'OK' if fs.get('hash_ok') else ('MISMATCH' if fs.get('hash_ok') is False else '?')))
    sq = d.get('squashfs') or {}
    if sq.get('ok'):
        L.append('-- squashfs 4.0 @ %#x --' % sq['base'])
        L.append('  inodes=%d mkfs_time=%d (%s) block_size=%d (%#x) fragments=%d compression=%s block_log=%d flags=%#x no_ids=%d ver=%d.%d'
                 % (sq['inodes'], sq['mkfs_time'], sq['mkfs_time_str'], sq['block_size'],
                    sq['block_size'], sq['fragments'], sq['compression_name'],
                    sq['block_log'], sq['flags'], sq['no_ids'], sq['major'], sq['minor']))
        L.append('  bytes_used=%#x (%d)  [== filesystem@1 data len]' % (sq['bytes_used'], sq['bytes_used']))
        L.append('  id_table=%#x inode_table=%#x dir_table=%#x frag_table=%#x lookup_table=%#x xattr=%#x'
                 % (sq['id_table_start'], sq['inode_table_start'], sq['directory_table_start'],
                    sq['fragment_table_start'], sq['lookup_table_start'], sq['xattr_id_table_start']))
        L.append('  => rootfs data region: header [0x0,0x%x) + squashfs [0x%x,0x%x) ; FIT totalsize=0x%x'
                 % (sq['base'], sq['base'], sq['base'] + sq['bytes_used'], fit.totalsize))
    if d['issues']:
        L.append('  ISSUES: ' + '; '.join(d['issues']))
    return '\n'.join(L)


def fmt_flag(d):
    L = []
    L.append('FLAG [%s] raw=%s' % (d['label'], d['raw']))
    L.append('  kernel=%d rootfs=%d reserved=%s crc_stored_le=%08x (bytes %s) calc_bswap=%08x -> %s'
             % (d['kernel'], d['rootfs'], d['reserved'], d['crc32_stored_le'],
                d['crc32_stored_bytes'], d['crc32_noxor'],
                'OK' if d['crc32_ok'] else 'MISMATCH'))
    return '\n'.join(L)


def load_dump(dumpdir, names=None):
    names = names or {}
    d = {}
    for key, fn in [('kA', 'mtd3.bin'), ('kB', 'mtd7.bin'),
                    ('rA', 'mtd6.bin'), ('rB', 'mtd10.bin'),
                    ('fA', 'mtd1.bin'), ('fB', 'mtd2.bin')]:
        p = os.path.join(dumpdir, names.get(key, fn))
        if os.path.exists(p):
            d[key] = open(p, 'rb').read()
    return d


def main(argv):
    if len(argv) < 2 or argv[1] in ('-h', '--help'):
        print(__doc__)
        return 0
    cmd = argv[1]
    args = argv[2:]
    if cmd == 'kernel':
        p = args[0]
        d = parse_kernel(open(p, 'rb').read(), os.path.basename(p))
        if '--json' in args:
            d2 = {k: v for k, v in d.items() if k != 'fit'}
            d2['nodes'] = [{'path': pth, 'offset': n['offset']} for pth, n in d['fit'].nodes]
            print(json.dumps(d2, default=str, indent=1))
        else:
            print(fmt_kernel(d))
        return 0 if not d['issues'] else 2
    if cmd == 'rootfs':
        p = args[0]
        d = parse_rootfs(open(p, 'rb').read(), os.path.basename(p))
        if '--json' in args:
            d2 = {k: v for k, v in d.items() if k != 'fit'}
            d2['nodes'] = [{'path': pth, 'offset': n['offset']} for pth, n in d['fit'].nodes]
            print(json.dumps(d2, default=str, indent=1))
        else:
            print(fmt_rootfs(d))
        return 0 if not d['issues'] else 2
    if cmd == 'flag':
        p = args[0]
        print(fmt_flag(parse_flag(open(p, 'rb').read(), os.path.basename(p))))
        return 0
    if cmd == 'extract-kernel':
        k = parse_kernel(open(args[0], 'rb').read())
        open(args[1], 'wb').write(k['fit'].prop('/images/kernel@1', 'data')['value'])
        print('wrote', args[1])
        return 0
    if cmd == 'extract-dtb':
        k = parse_kernel(open(args[0], 'rb').read())
        open(args[1], 'wb').write(k['fit'].prop('/images/fdt@1', 'data')['value'])
        print('wrote', args[1])
        return 0
    if cmd == 'extract-squashfs':
        r = parse_rootfs(open(args[0], 'rb').read())
        open(args[1], 'wb').write(r['fit'].prop('/images/filesystem@1', 'data')['value'])
        print('wrote', args[1])
        return 0
    if cmd in ('info', 'all'):
        dumpdir = DEFAULT_DUMP
        cmdline = None
        if '--dump' in args:
            dumpdir = args[args.index('--dump') + 1]
        if '--cmdline' in args:
            cmdline = args[args.index('--cmdline') + 1]
        raw = load_dump(dumpdir)
        need = ['kA', 'kB', 'rA', 'rB']
        missing = [k for k in need if k not in raw]
        if missing:
            print('missing dump files:', missing)
            return 1
        kA = parse_kernel(raw['kA'], 'KernelA')
        kB = parse_kernel(raw['kB'], 'KernelB')
        rA = parse_rootfs(raw['rA'], 'RootfsA')
        rB = parse_rootfs(raw['rB'], 'RootfsB')
        if cmd == 'all':
            for x in (kA, kB, rA, rB):
                print(fmt_kernel(x) if x['kind'] == 'kernel' else fmt_rootfs(x))
        for fk in ('fA', 'fB'):
            if fk in raw and cmd == 'all':
                print(fmt_flag(parse_flag(raw[fk], fk)))
        ti, nums = tclinux_info_from_parts([kA, kB], [rA, rB])
        print('=' * 78)
        print('tclinux_info (reconstructed, bootflag=0 or 1 use the same string):')
        print('  ' + ti)
        print('  decoded slots:')
        for idx, (k, r) in enumerate(((kA, rA), (kB, rB))):
            kd = k['images']['/images/kernel@1']
            fs = r['filesystem']
            print('    slot %s: FIT_totalsize=%#x kernel_data_off=%#x kernel_len=%#x rootfs_data_off=%#x rootfs_len=%#x'
                  % ('A' if idx == 0 else 'B', k['fit'].totalsize, kd['data_offset'],
                     kd['data_len'], fs['data_offset'], fs['data_len']))
        if cmdline:
            # find tclinux_info= inside the captured cmdline
            got = None
            for tok in cmdline.split():
                if tok.startswith('tclinux_info='):
                    got = tok
                    break
            exp = ti
            print('  captured:  ' + (got or '<none>'))
            print('  MATCH' if got == exp else '  DIFFER')
            if got != exp:
                print('    expected:', exp)
        print('predicted bootargs (bootflag=0, default env values):')
        print('  ' + predict_bootargs(kA, kB, rA, rB, 0))
        print('predicted bootargs (bootflag=1, default env values):')
        print('  ' + predict_bootargs(kA, kB, rA, rB, 1))
        issues = []
        for x in (kA, kB, rA, rB):
            issues += ['%s: %s' % (x['label'], i) for i in x['issues']]
        print('issues:', issues if issues else 'none')
        return 0 if not issues else 2
    print('unknown command', cmd)
    return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv))
