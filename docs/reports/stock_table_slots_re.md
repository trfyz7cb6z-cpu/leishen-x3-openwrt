# Stock FOE table / slot / hash reverse-engineering from `/tmp/stock_foe.bin`
### (EN7523 PPE, stock Linux 4.4.115, captured 2026-12-31 21:24 during iperf3 download; host-only analysis)

> Inputs: `/tmp/stock_foe.bin` (22,282,240 B = `0x1540000`, physical dump from `0x979C0000`), vendor `hw_nat.ko` (`ai/x4-re/x3_dump/x3_rootfsA/lib/modules/hw_nat.ko`, md5 `94f8b3ca…`), `/tmp/hw_nat.dis`, unicorn emulator `/tmp/emu_hash.py` + `/tmp/run_hash3.py`, fork `airoha_ppe.c`/`airoha_eth.h`, prior reports (`stock_foe_dump_analysis.md`, `ppe_hash_re.md`, `offload_experiments_m3f_m3g.md`).
> Deliverable files: this report, `reports/stock_foe_entries.csv` (all 388 decoded 64-B slots of both tables), `reports/foe_bucket.py` (hash helper).
> Nothing on the device/router was touched; `leishen-x3-openwrt` and `m3-work/src/kernel-git` were not modified.

---

## 0. TL;DR (the practical answers)

1. **The stock FOE entries are a 512-entry, 64-byte table at `0x97A00000`, and the hardware slot is a 4-slot hash bucket:**
   `bucket base V = 4 * fold7(0x34567812 ^ ports_word ^ src_ip_word ^ dst_ip_word)`, `V ∈ {0,4,…,508}` (0x000…0x1FC), where the three words are **exactly the entry's `orig_tuple` words** (`src_ip` at +0x04, `dest_ip` at +0x08, `ports = (sport<<16)|dport` at +0x0C; IP words are the 32-bit network-order integers stored little-endian, e.g. 192.168.1.15 = `0xC0A8010F`). Within the bucket the entry goes into the **first free slot of `{V, V+1, V+2, V+3}`** (order 0→1→2→3). This is the vendor `FoeHashFun(key,0,htype=0)` "SRAM hash0 / mode 0 / 512-entry" branch, **with the PSE hash offset = 0** (`GLO_CFG` bit6=1, but `k[+0x5c] == 0xff`→offset 0 for these flows).
   **Verified: 8/8 iperf3 flows land on the predicted bucket exactly, 63/69 IPv4 entries of table A and 158/164 of table B match the same rule** (all exceptions are multicast entries: 224.0.0.251 / 239.255.255.250 / 255.255.255.255).
2. **So the "slot" the fork must write is `0..508` (4-aligned), not `0x5195`/`4501`/`5013` and not the reported RX-desc hash.** The RX-desc `hash` (0x5195, 0x4185, …) is **not** this bucket (it is in the DRAM-index space 0x4000+, and all observed values are odd); it must not be used as the slot. On the 8 observed flows the fork's software hash (`airoha_ppe_foe_get_entry_hash`) gives 13414/8358/8364/13458 (`sw` 12902/7846/7852/12946) — unrelated to the hardware buckets, and for these 8 flows it returns the *same* value for both directions.
3. **What else the entry needs** (stock's live BIND entries, e.g. slot 76): it is *exactly* the fork's 64-B `airoha_foe_ipv4` struct (layout confirmed field-by-field), with `ib1 = state=BIND(2) | type=0 | ttl=0 | keepalive=1 | timestamp` (timestamp from **FE `0x0010`**), `ib2=0x000b2261` (NBQ=1, PSE_PORT=3=GDM3, PSE_QOS=1, PORT_AG=0x59), `data=0x0f3f3800` (ACTDP=0x0f, SHAPER=0x3f, CHANNEL=7), `orig==new` tuple, `etype=0x0101`, `dmac=02:aa:bb:cc:dd:ee`, `smac=02:11:22:33:44:55`, `vlan1=0`, `w8=w9=0`. Suspicious difference of the m3t experiment (`x3eg=1`): it wrote **state=3 (FIN), keepalive=0** — the stock's *active* iperf flows are **state=2 (BIND)** (state=3 only on the two finished earlier runs); and the m3t run wrote the *FE window table* only (DDR shadow only in m3o, FE only in m3t — never both at the same index with state=2). Also verify TB_CFG[26:24] really reads 7 (512) — the hash fold changes if it reads 6 (256).
4. **Two 512-entry tables exist in stock memory**: table A at `0x97A00000` (149 entries; contains the iperf flows and *all* BIND/FIN entries) and a second table B at `0x98200000` (239 entries, almost all state=1/UNBIND, "learned" format, no tuple overlap with A). Both follow the same hash0/4-group rule (B even fills all 4 slots of 4 groups). Region `[0x979C0000,0x97A00000)` contains **no FOE entries** — it is other driver memory (list/descriptor nodes).
5. **No mirror/shadow of the entries anywhere else in the 21 MB** (only the single copy at `0x97A00000` per entry; the second table has different flows). The "shadow" is the table itself: vendor `setPpeEntry(index,data)` = `memcpy(PpeFoeBase+64*index)` **and** FE-window write `0xf20..`+`0xf1c=(index<<8)|3`; `getPpeEntry(index<0x4000)` reads the FE window back into `PpeFoeBase+64*index`. **Correction of the earlier address formula**: the stock entries at `0x97A00000` are index `0x0000..0x01FF` of the `PpeFoeBase` shadow (= `PpeFoeBase=0x97A00000`, `TB_BASE=0x97B00000=PpeFoeBase+0x100000`); the *DRAM* table (`index 0x4000+slot`, `TB_BASE+(h-0x4000)*64 = 0x97B00000+slot*64`) is completely empty (zero) in this dump. The old `hw_addr(h)=TB_BASE+(h-0x8000)*64` fits the same addresses only under the false assumption that those entries were DRAM-index entries.

---

## 1. Dump base and memory map (first facts)

* Dump base = **`0x979C0000`** (confirmed two ways: (a) the known entry `d4 00 00 30 0f 01 a8 c0 …` sits at file offset `0x40A00` = `0x97A00A00`; (b) the pointer lists at the start of the dump contain self-consistent `0xD79Cxxxx` pointers = phys+0x40000000, e.g. `0x979C0000: 0xD79C0800`, `0x979C0800: 0xD79C1000`, …). Dump covers `[0x979C0000, 0x98F00000)`.
* `0x979C0000–0x97A07FFF`: 72 non-zero 4-KB blocks.
* `0x97A08000–0x97C00000`: **all zero** (1.5 MB).
* `0x97C00000–0x98F00000`: kernel / module / slab data (contains `hw_nat`, `Ppe`, `Foe` strings etc.); dense general memory — not a FOE table.
* FOE-format entries exist only in:
  * **Table A: `0x97A00000..0x97A07FFF`** (512 × 64 B) — 149 entries, slots 0…509.
  * **Table B: `0x98200000..0x98207FFF`** (512 × 64 B) — 239 entries, slots 0…508.
  * `[0x98208000, 0x9825F000)` is zero except one byte per 4 KB at +0xF60 (bookkeeping) → table B is exactly 512 entries.
  * No FOE-like entries at any other 64-B-aligned address in the 21 MB (scan with ib2 in the observed set and state/type sane → 0 hits outside the two tables).

### 1.1 `[0x979C0000, 0x97A00000)` — what is it?
Not FOE at all. Content is linked-list / descriptor structures, e.g.:
```
979c0000: 00 08 9c d7 00 00 00 80 ...   -> next = 0xD79C0800 (= 0x979C0800), flag 0x80000000
979c0020: 00 00 00 00 00 00 00 80 ...   (0x20-byte records, +4 = 0x80000000)
979d3000: 00 38 9d d7 fe 06 00 00 40 18 91 97 01 00 00 00   -> next=0x979D3800, 0x6fe, ptr=0x97911840, seq=1
979d3020: ... 40 20 91 97 02 00 00 00  -> ptr=0x97911848, seq=2 ...
```
Pointers are `0xD7xxxxxx` (phys+0x40000000) and point *below* the dump (`0x97911840`, `0x96C10840`, …) / all over the kernel region → this is some driver's DMA-ring / page-fragment / skb bookkeeping (WiFi/WED/qdma-sized), 256 KB. Zero FOE entries at any 64-B alignment; no trace of the `ib2=0x000b2261/0x00ffe224/0x0008a260` patterns. So the earlier "patterned area" is unrelated to the FOE table.

---

## 2. Entry format (64 B) — confirmed from the dump

Stock `TB_CFG=0xEF403FB4` → `ENTRY_SIZE=64`; the vendor `hw_nat.ko` `.data` shows `gPpeFoeSize = 0x40` (64), `gPpeFoeNum = 0x4000` (16384), `gPpeSramFoeNum = 0x4000` (default; see §5.3). Stock table A entries are byte-for-byte the fork's `struct airoha_foe_ipv4` (64 B):

| off | field | notes (stock slot 76) |
|---|---|---|
| 0x00 | `ib1` | `0x200080df`: state=bits29:28=2 (BIND), PACKET_TYPE=bits27:25=0 (IPv4 HNAPT), UDP=bit30, TTL=bit24=0, KEEPALIVE=bit15=1, TIMESTAMP=bits14:0=223 |
| 0x04 | orig src_ip | `0xC0A8010F` = 192.168.1.15 |
| 0x08 | orig dest_ip | `0xC0A8018F` = 192.168.1.143 |
| 0x0C | orig ports | `(sport<<16)\|dport` = `0x1451ADB6` (5201 → 44470) |
| 0x10 | `ib2` | `0x000b2261`: NBQ=1, PSE_PORT=3 (GDM3/WED), PSE_QOS=1, FAST_PATH=0, PORT_AG=0x59 |
| 0x14 | new src_ip | = orig for non-NAT |
| 0x18 | new dest_ip | |
| 0x1C | new ports | |
| 0x20–0x27 | rsv[2] | 0 |
| 0x28 | `data` | `0x0f3f3800`: ACTDP=0x0f, SHAPER_ID=0x3f, CHANNEL=7, QID=0 |
| 0x2C | vlan1 (u16) | 0 |
| 0x2E | etype (u16) | `0x0101` (WED/WiFi rewrite tag; 0x8410 for LAN port = BIT(4)\|BIT(15); 0x00c0 = BIT(6)\|BIT(7)) |
| 0x30 | dest_mac_hi | `0x02aabbcc` → 02:aa:bb:55 |
| 0x34 | vlan2 | 0 |
| 0x36 | dest_mac_lo | `0xDDEE` → ea:e7 |
| 0x38 | src_mac_hi | `0x11223344` → 02:11:22:f3 |
| 0x3C | pppoe_id | 0 |
| 0x3E | src_mac_lo | `0x5566` → cb:cc |

i.e. **MACs are stored as `be32` prefix + `be16` suffix at +0/4 and +6** exactly as the fork writes them (`get_unaligned_be32(h_dest)` etc.).
`w0` **state values** in the dump: 0=INVALID, 1=UNBIND, 2=BIND, 3=FIN (matches fork enum; state=2 and 3 have the full "bound" layout, cf. §3).

### 2.1 There is also a "learned / unbound" layout (state 0/1)
A subset of state 0/1 IPv4 entries have a different, **half-filled** layout — call it the *learned* form:
`w4 == w3` (ports repeated at +0x10), `w5` = some 32-bit value, `w6` = 0 or stale, `w7` = `0xA002FAF0` / `0xA002FFFF` / `0xB0C2FFFF` / `0x00010000`…, `w8`/`w9` = 0, `w10..w15` often 0 (sometimes data/L2 still present). Examples: slot 16 (`192.168.1.15:44716→192.168.1.14:80`, state 0, pkt=2, ts8=203), slot 29 (`…:42282→…:23`, state 1, pkt=5), and almost all of table B (e.g. `w4=ports, w5=0xcdd37327, w6=0, w7=0xB0C2FFFF`).
* All **state 2/3 IPv4 entries are in the full/bound layout** (22/22). All *learned* entries are state 0/1.
* Interpretation (best hypothesis, not proven): *learned* = written by hardware auto-learn (or by the unbound path); *full* = written when the entry is bound (FoeAddEntry-like descriptor path fills ib2/new tuple/data/L2) — remains open because `FoeBindEntry` only flips state/timestamp. For the fork this only matters in that the fork should write a **full** entry (its own prepare already does) exactly like stock's state-2 entries.
* The learned entries are still real hash-table occupants: their tuples hash to their group (§5.2) — so they compete for the 4 slots.

---

## 3. Table A (`0x97A00000`, the table that holds the iperf flows)

* 149 entries, slots 0…509 (0x000…0x1FD). 4-KB-block view: data only in `[0x97A00000, 0x97A08000)`.
* **Group structure** (4-slot groups = `slot>>2`): occupancy patterns over 128 groups: `(0,)` ×74, `(0,1)` ×34, `(0,1,2)` ×2, `(1,)` ×1 (slot 89), 17 empty. mod-4 histogram: `0:110, 1:37, 2:2, 3:0` — **all odd slots are ≡1 (mod 4) and have their base slot (4k) occupied** except slot 89.
* State×type: `0: IPv4 44, IPv6_5T 63, IPv6_3T 7, bridge 6` / `1: IPv4 3, IPv6_5T 2, bridge 1` / `2: IPv4 17, IPv6_5T 1` / `3: IPv4 5`.
* IPv4 (type 0) entries: 69; **63 match `slot ∈ {V…V+3}` with V from the hash**; the 6 exceptions are multicast (slots 128, 172, 173, 357, 368, 376: 224.0.0.251 / 239.255.255.250 / 255.255.255.255, `w3=0xa5a00000` or `w3=0xa5a00000`-style protocol word). ← multicast entries evidently do not go through the 5-tuple hash.
* Slot 89 anomaly: state=2 IPv6_5T at 89 (bucket 88 empty). Explanation: base 88 was occupied when 89 was placed, later cleared; or an IPv6-specific alignment quirk. Single case.

### 3.1 iperf3 flows → slot (the key table)
Host 192.168.1.15:5201 ↔ tablet 192.168.1.143:<dport>, TCP. `state`: 2=BIND, 3=FIN.

| flow (orig tuple) | slot | bucket V (hash) | state | KA | ts | ib2 | data | etype | dmac | smac |
|---|---|---|---|---|---|---|---|---|---|---|
| 192.168.1.15:5201→192.168.1.143:33142 | 40 | **40** | FIN | 0 | 212 | 0x000b2261 | 0x0f3f3800 | 0x0101 | 02:aa:bb:cc:dd:ee | 02:11:22:33:44:55 |
| 192.168.1.15:5201→192.168.1.143:44470 | 76 | **76** | BIND | 1 | 223 | 0x000b2261 | 0x0f3f3800 | 0x0101 | 02:aa:bb:cc:dd:ee | 02:11:22:33:44:55 |
| 192.168.1.15:5201→192.168.1.143:44476 | 100 | **100** | BIND | 0 | 231 | 0x000b2261 | 0x0f3f3800 | 0x0101 | 02:aa:bb:cc:dd:ee | 02:11:22:33:44:55 |
| 192.168.1.15:5201→192.168.1.143:33154 | 508 | **508** | FIN | 0 | 212 | 0x000b2261 | 0x0f3f3800 | 0x0101 | 02:aa:bb:cc:dd:ee | 02:11:22:33:44:55 |
| 192.168.1.143:33142→192.168.1.15:5201 | 228 | **228** | FIN | 0 | 212 | 0x00ffe224 | 0x193f2000 | 0x8410 | 02:11:22:33:44:55 | 02:aa:bb:cc:dd:ee |
| 192.168.1.143:44470→192.168.1.15:5201 | 373 | **372** (+probe 1) | BIND | 1 | 223 | 0x00ffe224 | 0x193f2000 | 0x8410 | 02:11:22:33:44:55 | 02:aa:bb:cc:dd:ee |
| 192.168.1.143:44476→192.168.1.15:5201 | 468 | **468** | BIND | 0 | 231 | 0x00ffe224 | 0x193f2700 | 0x8410 | 02:11:22:33:44:55 | 02:aa:bb:cc:dd:ee |
| 192.168.1.143:33154→192.168.1.15:5201 | 440 | **440** | FIN | 0 | 212 | 0x00ffe224 | 0x193f2700 | 0x8410 | 02:11:22:33:44:55 | 02:aa:bb:cc:dd:ee |

Notes:
* **U44470 is the only flow not at its bucket base**: its V=372; slot 372 is occupied by another flow (`47.109.94.224:443→192.168.1.124:37829`, FIN, ts=224, its own V=372), so U44470 sits at 372+1=373. This single case directly demonstrates the 4-slot group + "probe +1 on collision" rule.
* Downlink (LAN→WiFi) entries use `ib2=0x000b2261` (NBQ=1/PSE_PORT=3/PSE_QOS=1/PORT_AG=0x59), `data=0x0f3f3800` (ACTDP=0x0f, SHAPER=0x3f, CHANNEL=7), `etype=0x0101`, dmac=tablet, smac=host. Uplink (WiFi→LAN) entries use `ib2=0x00ffe224` (NBQ=4, PSE_PORT=1, PSE_QOS=1, PORT_AG=0x7ff), `data=0x193f2000/0x193f2700` (ACTDP=0x19, SHAPER=0x3f, CHANNEL=7), `etype=0x8410`, dmac=host, smac=tablet.
* `data` CHANNEL=7 and NBQ=1 (ring = 1) are consistent with the WED ring mapping (`CHANNEL=6+ring`).
* ts=212 for the two finished runs' both directions (33142/33154), ts=223 for 44470 pair, ts=231 for 44476 pair → the timestamp is a *bind* time shared by the two directions.
* Other BIND/FIN entries (non-iperf) in table A: slots 28, 60, 69, 157, 160, 233, 240, 248, 264, 324, 372, 412, 484, 504 (HTTPS flows of 192.168.1.124/143 to 111.206.174.199, 123.125.102.214, 123.125.103.221, 211.95.155.143, 47.109.94.224; LAN egress: ib2=0x0008a260 (NBQ=0, PSE_PORT=3, PSE_QOS=1, PORT_AG=0x45), data=0x063f3000 (ACTDP=0x06, SHAPER=0x3f, CHANNEL=7), etype=0x00c0, dmac=02:88:99:aa:bb:cc/02:aa…, smac=02:33:44:55:66:77/02:aa…. Full list in `stock_foe_entries.csv`.

---

## 4. Table B (`0x98200000`) — second 512-entry FOE table

* 239 entries in slots 0…508; 4-group occupancy: `(0,1,2,3)` ×4, `(0,1,2)` ×27, `(0,1)` ×48, `(0,)` ×46 → **fills buckets completely in the order 0→1→2→3** (strong confirmation of the 4-slot bucket model, and of the "first free slot in the bucket" placement).
* State×type: `(1,0)` 160 (154 learned + 6 other), `(1,5)` 60, `(1,4)` 9, `(1,2)` 5, `(0,0)` 3 learned, `(0,5)` 1, **`(2,0)` 1** (slot 228, full layout). So 237/239 entries are state=0/1 in the *learned* layout; one entry (slot 228) is state=2 with the full layout.
* Tuples: dominated by **192.168.1.114 ↔ 101.226.4.6 / 47.106.94.205 / 218.30.118.6 / 39.108.138.95 / 17.8.131.15 / 220.197.201.191** (HTTPS, many ephemeral ports 59963-60027, 54255…), plus 192.168.1.15↔192.168.1.13:22, 192.168.1.124↔192.168.1.1:80, 192.168.1.15↔192.168.1.14:80/23. `ts8` histogram: 91…121, sharply peaked 105–109 (mostly 108) → all learned within ~12 counter ticks and never refreshed; the state=2 entry has ts8=114.
* **No tuple overlap with table A** (0 common (w1,w2,w3) among state≠0 IPv4 entries).
* **Hash**: 158/164 IPv4 entries match the same `fold7` 4-group bucket rule; htype-1 (mode 1) and DRAM 2-group hashes give 0 matches. 6 exceptions = multicast.
* Role: not pinned down. It is a real 512-entry FOE-format table with the same hash; candidates: the hardware/PPE auto-learn (UNBIND) table, a second PPE/bank, or the WiFi offload (`mt_whnat`) table. **It does not contain the iperf3 flows** — table A does. (For the fork, only table A matters; but if "UNBIND" learning is what a stock test produces, expect stale entries to appear in a second table.)

---

## 5. Hash analysis

### 5.1 The formula (exact, from `FoeHashFun` 0x97c0 + emulator fit)
For an IPv4 5T TCP/UDP flow `src:sport → dst:dport`, using the same words the entry stores in `orig_tuple`:
```
src_ip   = IPv4 as 32-bit integer (192.168.1.15 -> 0xC0A8010F)
dst_ip   = likewise
ports    = (sport << 16) | dport
r8       = 0x34567812 ^ ports ^ src_ip ^ dst_ip        # 0x34567812 = ror(HASH_SEED=0x12345678, 24)
fold7    = (r8&0x7f) ^ ((r8>>7)&0x7f) ^ ((r8>>14)&0x7f) ^ ((r8>>21)&0x7f) ^ (r8>>28)   # 7-bit XOR fold
V        = 4 * (fold7 ^ r4p)                          # r4p = PSE hash offset (6 bits); 0 in stock
slot     = first free slot among V, V+1, V+2, V+3     # 4-aligned bucket, 128 buckets = 512 slots
```
`r4p` (PSE hash offset): `GLO_CFG(0xe00) bit6` must be 1 (stock `0x38743` has it); then `r4p = 0` if `k[+0x5c] == 0xff`, else `(~(v-0x80)) & 0x3f` where `v = k[+0x5c]` (from the FoeAddEntry descriptor `[+0xb2]`, reportedly the RX-info/msg1 field; `FoeHashFun` 0xa14c–0xa168). `r4p` XORs into `fold7` *before* the `<<2`, i.e. it would shift the bucket by XORing bits 1..6 of V (a 0..63 bucket-XOR). **All 8 iperf flows and 63/69 table-A + 158/164 table-B IPv4 entries fit with r4p = 0 exactly** — so for stock traffic the offset is 0 (i.e. the descriptor field was 0xff or ≡0x3f mod 64).

Direct check (`reports/foe_bucket.py`):
```
192.168.1.15:5201  -> 192.168.1.143:33142  V= 40  (stock slot 40)
192.168.1.15:5201  -> 192.168.1.143:44470  V= 76  (stock slot 76)
192.168.1.15:5201  -> 192.168.1.143:44476  V=100  (stock slot 100)
192.168.1.15:5201  -> 192.168.1.143:33154  V=508  (stock slot 508)
192.168.1.143:33142-> 192.168.1.15:5201   V=228  (stock slot 228)
192.168.1.143:44470-> 192.168.1.15:5201   V=372  (stock slot 373 = V+1: 372 occupied)
192.168.1.143:44476-> 192.168.1.15:5201   V=468  (stock slot 468)
192.168.1.143:33154-> 192.168.1.15:5201   V=440  (stock slot 440)
```
(Fork's earlier emulator inputs: `192.168.1.15:5201→…:55994` → V=448; `…:45686` → V=432; `…:48844` → V=316. These are the indices the fork should have used for those 5-tuples.)

### 5.2 Emulator fit (evidence)
`/tmp/emu_hash.py` (unicorn, `FoeHashFun` at 0x10000+0x97c0; `GET_HIR→12`) was patched **only by writing the module globals** `gPpeSramFoeNum` (0x130014) and `gPpeFoeNum` (0x13000c) directly in emulated memory (`FoeHashFun` is unchanged), with stock registers `TB_CFG=0xEF403FB4, TB_HASH_CFG=0x31003001, GLO_CFG=0x00038743, HASH_SEED=0x12345678` and key `k[0]=src word, k[4]=dst word, k[8]=dport u16, k[10]=sport u16, k[0x5c]=0xff, k[0x60]=0xffff, k[0x64]=0`:
* `gPpeSramFoeNum = 512`, **htype 0** → returns exactly the 8 buckets above (8/8), and all 63 table-A entries.
* Other tested combinations do **not** fit: IP bytes in dotted order (0xC0A8010F stored as `c0 a8 01 0f`) → no; swapped ports → no; htype 1 → no; htype 2/3 (DRAM, 0x4000+) → no; sram 256/1024/2048 → no; htype 0 with the default `gPpeSramFoeNum=16384` (12-bit fold) → 0x26EC etc., no.
* htype1 (SRAM hash1, mode 1 = `w=(k[0]&~ports)|(k[4]&ports)`, `ror(w,24)`, XOR, fold7) matches 0/164 of B's IPv4 entries and only 1/69 of A's → not used.
* **The hardware's SRAM hash is the "512-entry" branch of `FoeHashFun`** (7-bit fold). Note `gPpeSramFoeNum` is initialised to 0x4000 in `.data` and I found no store to it in `hw_nat.ko` (only reads at 0xa0b8, 0xcaf0, 0xcc54, 0xcec4, 0x7fa0); FoeAddEntry on this SoC only uses htype 2→3 when `TB_CFG bit30=1` (stock: 1), so the software's htype0/1 path is effectively dead and only the **hardware** uses the 7-bit fold (consistent with TB_CFG SRAM count = 7 = 512). This is a small inconsistency inside the vendor driver, not a problem for us.

### 5.3 What the RX-desc `hash` (msg1[14:0], value 0x4000+…) is **not**
* Observed on the fork: 20885 (0x5195), 16773 (0x4185), 32349 (0x7e5d), 25291 (0x62cb), 26085 (0x65e5), 32767 (0x7fff), 512/0x200.
* It is **not** the SRAM bucket V: V∈[0,0x1FC] and 4-aligned; the observed values are all in [0x4000,0x8000) and **all odd**. Also the fork's `hash` was unchanged across dports/rules/HASH_SEED/GLO_CFG-bit6 → it does not contain the 5-tuple ports, whereas the real bucket does.
* Treating low bit as a flag: base = value & ~1 ∈ {0x4184, 0x5194, 0x62CA, 0x65E4, 0x7E5C, 0x7FFE} — all even, i.e. in the **DRAM-hash index space** (`0x4000 + 2*fold13`), and never below 0x4000. Could be a DRAM-space hash (possibly +1/probe bit) or another engine's hash; the fork's 8 flows' htype2/3 values (0x73a6/0x7e98 etc. under the stock config) don't match either, so it's not simply `FoeHashFun(htype2/3)`.
* Conclusion unchanged & now firmer: **do not use the RX desc hash as the lookup slot**; the stock's actual lookup bucket is §5.1. (Open: its exact meaning; would need vendor `eth.ko/qdma_lan.ko` RX-desc code + a stock-side capture.)

### 5.4 Fork's software hash vs stock
`airoha_ppe_foe_get_entry_hash()` (fork) for the 8 stock flows gives `sw_idx` 12902 / 7846 / 7852 / 12946 (hash value 13414 / 8358 / 8364 / 13458); note it returns the **same** value for both directions of each pair (4/4) — so (a) it is unrelated to the hardware buckets (0..508), and (b) the fork's "sw bucket" cannot hold two directional entries separately. The fork's hash must be replaced by §5.1 (hash over `orig_tuple` words), and the sw→hw mapping should be `index = V (0..508)`.

### 5.5 odd/even & PSE offset (answering Q3)
* Slot parity in the dump: even 112 / odd 37; **every odd slot is 4k+1 and its base 4k is occupied** (except slot 89). No entries at 4k+3. → odd slots are *probe results inside a 4-slot bucket*, not odd hashes. The hash base is always 4-aligned (2 low zero bits).
* So the earlier "FoeHashFun returns even values (<<1), RX hash is odd → not the same" argument is right in conclusion but the reason is different: for the **512-entry SRAM table** the function returns `4*fold7` (4-aligned), not `0x4000+2*fold`; odd slots only arise from probing.
* `GLO_CFG` bit6 (`PSE_HASH_OFS`) = 1 on stock; the offset is taken from `k[+0x5c]` (= descriptor `[+0xb2]`, not from the entry) and XORs the 6 bucket bits. Since stock's bucket = plain `fold7`, the offset was 0 for these flows. **For the fork this is the one remaining unknown that can shift the bucket**: if the frames' descriptor field is not the sentinel, the lookup bucket becomes `4*(fold7 ^ r4p)` while an entry placed at `4*fold7` misses. A/B: clear `GLO_CFG` bit6 (`0x1fb50e00 ← 0x00038703`) — then r4p is forced 0 for both learn and lookup (the earlier "clearing bit6 didn't change the RX hash" test does **not** refute this, since the RX hash is not the bucket).
* Also, because the bucket is 4-aligned, the two low bits of the hash index are always 0 — do not put the entry at `V+2`/`V+3` unless 0/1 are taken.

---

## 6. Timestamps (Q4)

* `ib1[15:0]` is state-dependent (matches fork's field defs):
  * **state 2/3 (BIND/FIN)**: `bit15 = KEEPALIVE`, `bits14:0 = timestamp` (15-bit, up to 32767). Source: **FE register `0x0010`** (`REG_FE_FOE_TS`; the vendor `FoeAddEntry` at 0xa7a8 reads `0x0010` and writes it into `ib1[14:0]`; `FoeBindEntry` gets the same clock through `__ECNT_HOOK(19,…,25)`). Fork's `REG_FE_FOE_TS=0x0010` is correct.
  * **state 0/1 (INVALID/UNBIND)**: `bit24 = (pre)bind`, `bits23:8 = packets`, `bits7:0 = timestamp[7:0]` (8-bit). So the "timestamp low bytes" seen in state-0/1 entries are only the low 8 bits — do not read them as 15-bit timestamps.
* Observed: state-2/3 timestamps 178…231 (all 23 state-2/3 entries: 22 IPv4 + 1 IPv6); state-0/1 ts8 69…231 → the free-running counter was ≈232 at dump time; BIND/FIN entries were bound within the last ~53 ticks, state-0/1 entries are 0…162 ticks old. **Paired directions share the same timestamp** (ts=212 for the 4 entries of the two finished runs; 223 for the 44470 pair; 231 for the 44476 pair) — timestamp = bind time. ts clusters (178 ×17, 192 ×4, 194 ×8, 156 ×9 …) correspond to batches of flows bound together.
* Absolute rate: not derivable from one snapshot. Vendor age deltas are 60 (TCP/UDP/non-L4), 1 (TCP FIN), 30 (unbind) → ticks are likely ~1 s (or a fixed fraction); reading `0x1fb50010` twice with a known sleep on stock will give the rate and let you date the entries (e.g. if 1 tick = 1 s, the device had been up/bound for ~4 min at dump time — plausible for the rebooted stock AP).
* **Do not leave timestamp=0** in a hand-written entry: the hardware's aging/keepalive logic uses it (age > delta → invalidate). Use the FE 0x10 value at commit time (fork already does) and prefer state=2 + keepalive=1 like stock's live BIND entries.

---

## 7. "What else does the entry need?" — stock BIND entry vs fork m3t/`x3eg=1`

Stock BIND (slot 76) vs what m3t would have written for the same flow (from the m3t patch + `airoha_ppe_foe_prepare`):

| field | stock BIND | fork m3t x3eg=1 | verdict |
|---|---|---|---|
| layout | 64 B `airoha_foe_ipv4` | same (PPE_ENTRY_SIZE=64 in m3j+) | ✔ |
| ib1 state | **2 (BIND)** | 3 (FIN) (x3eg forces `|0x30000000`) | **⚠ suspect #1** |
| ib1 keepalive | 1 (9/11 BIND entries; 0 allowed) | 0 | set 1 |
| ib1 TTL | 0 | 0 (x3eg clears bit24) | ✔ |
| ib1 ts | FE 0x10 (223) | FE 0x10 | ✔ |
| orig/new tuple | words as above | `be32_to_cpu(v4.src_addr)` etc. → same | ✔ |
| ib2 | 0x000b2261 | 0x000b2261 (x3eg: PORT_AG=0x59; WDMA: NBQ=ring, PSE_PORT=GDM3, PSE_QOS) | ✔ (if ring=1) |
| data | 0x0f3f3800 | 0x0f3f3800 (x3eg: ACTDP/SHAPER; WDMA: CHANNEL=6+ring=7) | ✔ |
| etype | 0x0101 | 0x0101 (x3eg) | ✔ |
| dmac/smac | tablet / host | tablet / host | ✔ |
| vlan1, vlan2, pppoe, rsv | 0 | 0 | ✔ |
| **slot** | V (4-aligned, first free in bucket) | m3t: **all** FE indices 0..0x3FFF (incl. V); m3o: all DDR h=0..0x7FFF at foe+h*64 | covered only if hw reads that table… |
| table written | PpeFoeBase shadow **and** FE window (vendor setPpeEntry does both) | m3t: FE window only; m3o: DDR only | **⚠ suspect #2: write BOTH at index V** |
| PSE hash offset | r4p=0 | unknown (GLO_CFG bit6=1) | **⚠ suspect #3** |
| TB_CFG SRAM count | 7 (=512) → 7-bit fold | 7 written; earlier "wrote 7, read 6" | **⚠ verify readback = 7** |

So the entry content was (modulo state/KA) already right. The most probable reasons m3t/m3o still missed, in order:
1. **state=3 (FIN) in the x3eg runs** (and x3eg=0 runs had TTL=1 + fork's ib2/data without PORT_AG/ACTDP/SHAPER). Stock's *live* iperf flows are state=2 with keepalive=1, timestamp = FE 0x10. Try state=2 (and also the exact stock w0 `0x200080xx | ts`).
2. **Table/index write path**: vendor writes `memcpy(PpeFoeBase+64*index)` **and** `FE 0xf20..+0xf1c=(index<<8)|3`; m3t and m3o each did only one of them (and m3o's index for the SRAM space depends on where the hardware reads the 512-entry table). Write **index = V** to both: DDR at `PpeFoeBase+V*64` (with TB_BASE=PpeFoeBase+0x100000) and FE window.
3. **PSE hash offset**: clear GLO_CFG bit6 before the test.
4. TB_CFG[26:24] readback must be 7; if the hardware clamps to 6, the fold is 6-bit and the bucket is `4*fold6` (0..0xFC) — check `0x1fb50e1c`.
5. Also make sure the *other* direction is installed too (uplink entry) and the new_tuple = orig_tuple (fork does it at the end of replace), and that the frame path really is the IPv4 5T lookup (the stock entries are type 0; type 2/bridge only for L2).

---

## 8. Mirror / shadow / where the slot reaches the hardware (Q4)

* **No mirror**: the exact 64-B bytes of slot 40's entry occur exactly once in the 21 MB (`0x97A00A00`); the tuple pattern `c0a8010f…c0a8018f…` occurs only in that entry's orig+new copies. No second copy of table A, no copy at `TB_BASE` (`0x97B00000..0x97C00000` = zero), no copy at `[0x979C0000,0x97A00000)`.
* **Vendor's table mechanics** (from `hw_nat.ko` disassembly):
  * globals: `PpeFoeBase` (.bss), `gPpeFoeSize=64`, `gPpeSramFoeNum` (init 0x4000), `gPpeFoeNum` (0x4000). `setPpeEntry(index,data)` = `memcpy(PpeFoeBase+64*index, data, 64)` → `sramSetOneEntry`: write the 16 words to FE `0xf20+i*4` → `sramSetEntryValue(index)`: `0xf1c=(index<<8)|3` (cmd=3 write) and poll until bit31 (ACK) set (max 10 tries).
  * `getPpeEntry(index)` (HIR 10/12): if `index < 0x4000` and `index < gPpeSramFoeNum` → `sramGetEntryValue(index)` = `0xf1c=(index<<8)|1`, then read `0xf20..` into `PpeFoeBase+64*index` (and into the caller buffer); if `index >= 0x4000` → returns `PpeFoeBase+64*index` directly (no FE window!) **only if `TB_CFG bit30 == 1`** (stock: yes) — this is the "DRAM table" path.
  * `FoeBindEntry(index)`: `getPpeEntryLocal(index)` → set timestamp (ECNT hook) + state=2 → `if (index < 0x4000) setPpeEntry(index)` → **entries with index ≥ 0x4000 are written to DDR directly, never through the FE window.**
  * `init_module`: `TB_BASE = base + 64*16384` (this is the `[r5+0x1c] + (entry_len<<14)` at 0x3f28; `[rb+0x1c]`=entry size, `[r5+0x1c]`=base) → with `TB_BASE=0x97B00000` base = **PpeFoeBase = 0x97A00000**; a 2 MiB allocation (64 × (16384+16384)) = `[0x97A00000, 0x97C00000)`; `TB_BASE` is the midpoint (+0x100000) = start of the DRAM table (index 0x4000).
* So the dump picture: **`0x97A00000` = shadow of the SRAM-index table (indices 0x0000..0x3FFF, only 0..0x1FF used = 512 entries → matches TB_CFG SRAM count 7 and the 4-group hash)**, and `[0x97B00000, 0x97C00000)` = DRAM table (indices 0x4000..0x7FFF) = **empty**. The hardware lookup for the iperf flows therefore used the *SRAM* hash path with index V ∈ [0,0x1FC].
  * Whether the hardware's 512-entry table is internal memory (accessed only via FE 0xf1c/0xf20) or aliases the DDR shadow at `PpeFoeBase+V*64` cannot be decided from the dump (vendor writes both; `getPpeEntry` reads back from FE→shadow). **The on-device test in §9 step 5 settles it.**
* The report's old formula `hw_addr(h)=TB_BASE+(h−0x8000)*64` is consistent with the addresses ONLY if those entries were DRAM-index entries `h=0x4000+slot`; the evidence (4-group hash = SRAM htype0, 512 slots = TB_CFG SRAM count, DRAM shadow empty) says they are **SRAM-index entries `h=slot`**; the correct relation is `shadow[index] = PpeFoeBase + 64*index` with `PpeFoeBase=0x97A00000`, `TB_BASE=PpeFoeBase+0x100000`, and DRAM `h=0x4000+slot` ↔ `TB_BASE+64*slot = PpeFoeBase+64*h`. The old formula's numeric fit came from substituting the SRAM entries as DRAM entries; no direct evidence for how the hardware addresses DRAM entries beyond `TB_BASE+64*slot` exists in this dump (the DRAM table is empty).
* `TB_USED` (0xe24) was 0x1C/0x4D/0x109 in earlier reads; table A has 149 entries, table B 239 — so `TB_USED` is *not* a simple count of table A entries (probably per-table/learned counters); don't use it as an occupancy check.

---

## 9. On-device verification plan (stock A slot; host-side `devmem` via telnet root)

> Do this **when the device is booted into stock** (A slot). The device is currently on M3e (B slot) — do not reboot/rollback from this analysis; hand this plan to the next round. Host side: `x4-re/x3_shell_lib.py` `RootShell(192.168.1.14)` after `GET http://192.168.1.14/telnet?enable=1&key=F01122334450`; `/dev/mem` + `/sbin/devmem` works on stock. The iperf3 server is the LAN host (192.168.1.15); tablet 192.168.1.143 at 02:aa:bb:cc:dd:ee; stock AP `X3_5G`.
> FE register base = `0x1FB50000`; PPE regs at `0x1FB50E00+off`; physical table `0x97A00000`.

**Step 0 — baseline + registers**
```sh
devmem 0x1fb50e1c   # TB_CFG  expect 0xef403fb4 (SRAM count bits26:24 must be 7!)
devmem 0x1fb50e50   # TB_HASH_CFG 0x31003001
devmem 0x1fb50e20   # TB_BASE 0x97b00000
devmem 0x1fb50e44   # HASH_SEED 0x12345678
devmem 0x1fb50e00   # GLO_CFG 0x00038743 (bit6 PSE_HASH_OFS=1)
devmem 0x1fb50e24   # TB_USED (record only)
devmem 0x1fb50010   # FE FOE TS counter; read again after 10 s -> tick rate
```
**Step 1 — capture the table while an iperf3 download runs**
```sh
# on host: iperf3 -s ; on tablet: iperf3 -c 192.168.1.15 -t 30 -R
# on stock: dump the 512-entry table (32 KB) and pull it back (base64 over telnet, or tftp if available)
dd if=/dev/mem bs=4096 skip=$((0x97a00000/4096)) count=8 2>/dev/null | gzip | base64
```
(Or scan in-place with a shell loop reading 3 words per slot — but a 32 KB base64 dump is quick and robust; or `dd | base64` without gzip if gzip checksum is flaky.)
Decode as in §2/§3 (this report's parser: `/tmp/check_all.py`, CSV writer). Find the running flow's **downlink** entry: `w1=0xC0A8010F, w2=0xC0A8018F, w3=(5201<<16)|dport`, and record: slot S, state, timestamp, ib2, data, etype, MACs. **Check S == V computed from `foe_bucket.py`** (the strongest confirmation; if it's V+1..V+3, the base slot is occupied by another flow — then the *bucket* is still V).

**Step 2 — verify timestamp/FE-TS relation**: dump again 5 s later; the entry's `ib1[14:0]` should track the FE 0x10 counter; the counter's increment/10 s = tick rate.

**Step 3 — break the active entry (proves the table at 0x97A00000 is what the hardware reads)**
```sh
# 1) baseline throughput (iperf3 -R 10 s) -> ~900 Mbps
# 2) while the flow is active and its slot S known:
devmem 0x97A00000+S*64 32 0          # zero ib1 (state 0) ; keep a copy of the 16 words first
# 3) run iperf3 -R again: expect throughput collapse / new flow slots / FOE_UNHIT
# 4) restore the 16 words (or the original w0) -> throughput returns
```
Also try setting only state bits: `w0 = (old & ~0x30000000) | (3<<28)` (BIND→FIN), then `|1<<28` (UNBIND), to learn which states hardware forwards on. And toggle keepalive bit15.

**Step 4 — prove the bucket rule**
* (a) With the flow active and its entry at S (= V in this run): copy the 64-B entry to **V+1** (if empty) and zero V → iperf3 should still hit (same bucket). Copy to V+2/V+3 too.
* (b) Copy it to a **different bucket** (e.g. `V' = V ^ 4` or an empty bucket base like 8/12/16) and zero V → **must miss** (throughput drops / FOE_UNHIT / new learned entry at V). This is the clean proof of the slot formula.
* (c) Optionally, change the flow's dport (new iperf3 run) and check the new entry's slot = the new V from `foe_bucket.py`.

**Step 5 — FE window vs DDR shadow**
```sh
# read FE index S: write 0xf1c = (S<<8)|1, then read 0xf20..0xf5c (16 words)
devmem 0x1fb50f1c 32 $(( (S<<8)|1 )); sleep 0.05
for i in 0 1 2 ... 15; do devmem $((0x1fb50f20+i*4)); done
# compare with devmem 0x97A00000+S*64 + i*4
```
* If FE index S == DDR `0x97A00000+S*64`: the FE window aliases the DDR shadow (or the shadow is the hardware table) → writing DDR is sufficient. If they differ: the hardware table is internal; FE window is the only hardware path and DDR is only the vendor's cache.
* Then write through the FE window from the DDR copy: `0xf20..` 16 words, `0xf1c=(S<<8)|3`, poll `0xf1c` bit31; re-read both.
* Also read an unused index (e.g. 0x180) to see whether it returns zeros (table) — and index ≥0x4000 is NPU code (do **not** write there; m3s proved it crashes).

**Step 6 — PSE hash offset A/B**
* Clear `GLO_CFG` bit6: `devmem 0x1fb50e00 32 0x00038703`; start a **new** iperf3 flow (new dport); dump table; check that its slot = V (and compare with the same flow learned while bit6=1). If bit6=1 gives slots that differ from V by XOR in bits 1..6 (i.e. `S ^ V ∈ {0,2,...,126}` and 4-aligned) → the PSE offset is active and comes from the frame; then the fork's lookup bucket depends on some frame/descriptor field and bit6 should simply be cleared (or the field replicated).
* Restore `0x00038743` afterwards.

**Step 7 — confirm the RX-desc hash is unrelated** (optional): not reachable from devmem; skip. The stock-side ground truth is the table slot vs V.

**Step 8 — fork-side follow-up (after the above)**
1. In `airoha_ppe_foe_get_entry_hash()`/commit path: compute `V = 4*fold7(0x34567812 ^ ports ^ src_ip ^ dest_ip)` from the entry's `orig_tuple` (helper `reports/foe_bucket.py`); set `sw_idx = V` (0..508); on collision choose the next free slot in `{V..V+3}` (like the vendor's probe), or at least base V.
2. Commit the 64-B full entry to **index V** through *both* paths: DDR shadow at `PpeFoeBase+V*64` (i.e. `TB_BASE−0x100000+V*64`) **and** FE window `0xf20..+0xf1c=(V<<8)|3`; keep `TB_BASE=PpeFoeBase+0x100000`.
3. Entry: exact stock fields (table §3.1); `ib1` state=2 (BIND), keepalive=1, TTL=0, timestamp = FE 0x10 at commit; `ib2=0x000b2261` (downlink) / `0x00ffe224` (uplink); `data=0x0f3f3800`/`0x193f2000..`; `etype=0x0101`/`0x8410`; dmac/smac; new_tuple=orig.
4. A/B: `GLO_CFG=0x00038703` (clear bit6) first; verify `TB_CFG` readback `0xef403fb4` (bits26:24=7).
5. Expect: `hash` reported by RX desc may stay 0x5195 (ignore it); success = `x3l2dbg`/`x3rx` stop for the data flow, irq36/CPU drop, throughput jumps.

---

## 10. Open points / limits
* **RX-desc `hash` meaning**: not resolved (not the SRAM bucket; all odd; 0x4000+ space; dport-insensitive). Needs vendor `eth.ko`/`qdma_lan.ko` RX-msg1 decode and/or stock-side evidence. **It is not needed for the fix** — the table gives the ground truth.
* **Which memory the hardware SRAM lookup reads** (internal vs DDR shadow): §9 step 5 settles it. Vendor code writes both, so writing both is safe.
* **Table B's owner**: second 512-entry FOE table at `0x98200000`, 239 state=1 (learned) entries, `ts8 91..121`, no tuple overlap with A; could be an auto-learn/UNBIND table, a second PPE bank, or `mt_whnat`'s table. Not needed for the iperf path.
* **`gPpeSramFoeNum`**: `.data` initialiser 16384; no write found; yet the hardware behaves as the 512-entry branch and `FoeAddEntry` never calls htype 0/1 on this config. If someone instruments the stock module, check `0x…` global at runtime.
* **Timestamp tick rate / base**: read `0x1fb50010` twice on stock (§9 step 0/2).
* Multicast/broadcast entries (224.0.0.251, 239.255.255.250, 255.255.255.255, DHCP) do not follow the 5-tuple hash — presumably "multi-entry" handling; not needed for unicast iperf.
* The slot-89 anomaly (base 88 empty) is unexplained but unique (1/149).

## 11. Tools / artifacts
* `reports/foe_bucket.py` — bucket hash helper (the formula + the 8 stock flows + the fork's earlier 55994/45686/48844 test dports).
* `reports/stock_foe_entries.csv` — all 388 decoded slots of table A and table B (all 16 words, state/type/timestamp/packets, decoded tuple/MACs/ib2/data/etype/format).
* `/tmp/check_all.py` — per-entry hash validation; `/tmp/fit_sram.py` — the unicorn fit (set `gPpeSramFoeNum=512`), `/tmp/fit_misc.py` — default-globals + fork hash comparison.
