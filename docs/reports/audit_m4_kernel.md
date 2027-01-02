# M4 kernel patch independent audit (`m4-kernel.patch` / EN7523 IPv6_5T + keepalive drop)

- Auditor: `kernel-audit` (independent read-only review), 2027-01-02
- Scope: complete `<workspace>/m3-work/m4/m4-kernel.patch` (843 lines, 4 files) and the resulting code in `m3-work/src/kernel-git/drivers/net/ethernet/airoha/`.
- Also compared against the previous release baseline `x3-owrt/out/build/m3i-kernel.patch`; M4's delta vs M3i is only:
  1. `airoha_eth.c`: keepalive duplicate drop (`x3_drop_ka`, `x3_ka_dropped`).
  2. `airoha_eth.h`: remove `.en7523` IPv6 union member / macro branches; unify on default compact IPv6 layout; 8 `static_assert`s.
  3. `airoha_ppe.c`: IPv6 `SMAC_ID` in `prepare`/`commit_subflow_entry`; 7523 bind generalized to IPv4 (3 words) + IPv6 5T (9 words); `find_bound_flow`/`insert_entry` accept `IPv6_ROUTE_5T`; new 7523 L2-bridge bind branch; module params `x3_ipv6_offload`/`x3_ipv6_smac_id`.
  4. `airoha_ppe_debugfs.c`: IPv6 `src_mac` tail always 0 (removed `.en7523` reference); blank line.
- Build evidence: `CONFIG_WERROR=y`; final objects (`airoha_eth.o` 23:11:24, `airoha_ppe.o` 23:11:22, `airoha_ppe_debugfs.o` 23:11:18) were rebuilt after the final source mtime (23:11:13), so the 4 files compile warning-free under `-Werror`.
- I did not modify kernel sources, the device, or the git repo. Only this report was written.

## Verdict

**GO-with-fixes (no P0, no P1 found).**

The headline IPv6_5T layout/hash/bind change is sound for the tested path (unicast, bridged AP-mode downstream IPv6; live slot 0x1a4 matches `V`; 109/109 stock IPv6 unicast entries and IPv4 24/24 entries reproduce), the 64-byte FoE sizing is consistent across all table accesses, and the keepalive drop matches vendor `PpeRxHandler` return-1 semantics. I found **no memory-safety, crash, or data-corruption defect** in the M4 delta.

The issues below are functional/latent gaps (multicast hash bit missing; same-key match ignores UDP bit; keepalive drop skips timestamp refresh; new untested 7523 L2 branch; module-param/robustness nits). P2 items should be fixed or explicitly accepted/tested before release.

Counts: **P0: 0 · P1: 0 · P2: 4 · P3: 8 · P4: 6** (some P2 are edge/latent; see tags).

---

## Findings

### P2-1 — 7523 bind hash omits the multicast adjustment (`V ^= 0xc0`); validated formula is incomplete

- **Where:** `drivers/net/ethernet/airoha/airoha_ppe.c:3554-3560` (`airoha_ppe_7523_foe_bind`), vs. stock validation claims in `M3_acceptance.md:549` / `raw/m3o_ipv6_breakthrough.txt:8-10`.
- **What:** The code computes `r8 = 0x34567812 ^ XOR(key words)`, `V = 4*fold7(r8) & 0x1ff`. Reproducing the 109/109 + 18/18 claim against `x3-owrt/reports/stock_foe_entries.csv` gives:
  - IPv6_5T: **109/127** entries land in `[V, V+3]`; the remaining **18/18** are all IPv6 multicast destinations (`ff02::…`) and all land in `[V ^ 0xc0, (V ^ 0xc0)+3]`.
  - IPv4_HNAPT: **221/233** in `[V, V+3]`; the remaining **12/12** are IPv4 multicast (`224.0.0.251`, `239.255.255.250`) and all land in `[V ^ 0xc0, (V ^ 0xc0)+3]`.
  The code has no multicast term. So the "18/18 multicast" validation only holds with `V ^ 192`, which the driver does not implement.
- **Why it matters:** For a bridge/AP-mode unicast flow, no impact. But any flow whose hardware hash uses the multicast bit (IP multicast destination, or possibly a multicast DMAC-derived multicast class) is committed to the wrong bucket; with a full bucket it can also occupy a slot in an unrelated flow's bucket (it counts as a BIND entry, reducing that bucket's capacity) while never being hit. Today `airoha_ppe_skb_tuple_is_candidate()` (`airoha_ppe.c:3126-3138`) rejects multicast destinations for *pending* binding, so this is **latent/unreachable for normal 5T unicast rules**; it becomes reachable if the candidate filter is relaxed, if a future path binds multicast flows, or if the hardware multicast class is derived from something not checked by the candidate filter (e.g., DMAC multicast with unicast IP).
- **Fix:** In `airoha_ppe_7523_foe_bind`, after computing `V`, apply `if (dst is multicast) v ^= 0xc0;` for IPv6 (and IPv4 `dest_ip` for HNAPT), matching the vendor hash. Base it on the key word that hardware uses (IPv6 `dest_ip[0]` high byte `0xff`, IPv4 `dest_ip` `224.0.0.0/4`), and add a unit-style comment referencing the 18+12 stock entries. Keep the candidate filter if multicast offload is intentionally unsupported, but the hash function should still be correct.
- **Tag:** **verified** (stock CSV recomputation); reachability currently blocked by candidate filter.

### P2-2 — Bind "same key" comparison ignores the UDP bit (and VLAN/PPPoE match bits)

- **Where:** `airoha_ppe.c:3568-3572` (`if (((hw2[0] >> 25) & 7u) == ptype && !memcmp(&hw2[1], kw, num_key * 4))`), with `num_key = 3`/`9` (`airoha_ppe.c:3541-3552`).
- **What:** The hardware match key documented from stock/vendor is packet type **+ UDP bit + orig 5-tuple** (and possibly `VLAN_LAYER`/`VPM`/`PPPoE` bits). The bind probe compares only `packet_type` and the 3/9 tuple words. A TCP and UDP flow with the same `src/dst IP` and `src/dst port` compute the same `V` (the hash key itself does not include UDP), and the second bind treats the first flow's slot as "same key" and overwrites it. Likewise two flows with the same tuple but different `vlan_path` (VLAN push/PPPoE) share a slot and overwrite each other's L2/VLAN fields.
- **Why it matters:** The software side deliberately distinguishes these flows (`airoha_ppe_foe_entry_match_skb_tuple()` compares `l4proto` vs `ib1 & UDP`; `vlan_match` matches `vlan_path`), and stock entries carry the UDP/VLAN bits. On collision, one flow's entry is silently replaced; the first flow no longer has a matching hardware entry (may go UNHIT/CPU, or worse hit the wrong entry's rewrite fields), while the software still lists both as BOUND. Likelihood is low for typical client ephemeral-port traffic, but it is a real functional bug in the bind selection rule.
- **Fix:** Include the match bits in the same-key predicate, e.g. compare `(hw2[0] ^ e->data.ib1) & (AIROHA_FOE_IB1_BIND_UDP | AIROHA_FOE_IB1_BIND_PACKET_TYPE | AIROHA_FOE_IB1_BIND_PPPOE | AIROHA_FOE_IB1_BIND_VLAN_LAYER | AIROHA_FOE_IB1_BIND_VPM)`; if the hardware does not compare VLAN bits, at least add `BIND_UDP`. Also ensure the probe picks a free/UNBIND slot when the only same-key slot has a different UDP/VLAN signature.
- **Tag:** **verified code gap** (software distinguishes these; stock UDP/VLAN bits); hardware collision behavior **inferred** from stock/vendor analysis, not directly tested.

### P2-3 — Keepalive duplicates are dropped without refreshing the entry timestamp (vendor `PpeKeepAliveHandler` parity not preserved)

- **Where:** `drivers/net/ethernet/airoha/airoha_eth.c:2641-2653` (drop) and `airoha_eth.c:2331-2342` (comment); contrast with vendor `PpeKeepAliveHandler` (0x1c9d0, described in `hit_condition_re.md:152` as updating `ts`) and the V1 path `airoha_eth.c:971-977` which only drops 0x15 *after* calling `airoha_ppe_v1_rx_keepalive()`.
- **What:** For reasons 0x13/0x14/0x15 the driver now frees the skb immediately; no code refreshes the FoE `TIMESTAMP`, the `KEEPALIVE` bit, or the hardware entry. Vendor's handler (per the reverse-engineering notes) updates the timestamp before returning 1 (drop). The fork's aging path (`BND_AGE1`: TCP delta 60, `BND_AGE0`: UDP/NON_L4 delta 60; `UNBIND_AGE` delta 30; programmed in `airoha_ppe.c:389-396,665-669`) reads the hardware timestamp for BND entries. If the hardware does **not** refresh `ts` on ordinary hits (which is the only reason a CPU keepalive handler would need to update `ts`), then active flows will age to UNBIND/INVALID after the BND_AGE interval even while carrying traffic, causing periodic HIT_UNBIND/FOE_UNHIT → CPU detour + re-bind via `find_bound_flow`. There is no packet loss in that path (the CPU re-delivers the triggering packet and `find_bound_flow` re-binds at the same slot), but it deviates from vendor behavior; and if any user relies on `flow_offload_stats`/`lastused` or nft flowtable timeout, the reported idle time grows and the flow can be aged out by software. Conversely, if the hardware refreshes `ts` on hits itself, dropping the copy is harmless for aging. The M4 tests only ran ~10 s per flow (BND_AGE TCP is ~60), so this is **not covered by the reported evidence**.
- **Also:** the drop occurs before `airoha_ppe_check_xpon_skb()`; on GPON/xPON paths the V1 handler's GEM-change invalidation (`airoha_eth.c:974` / `airoha_ppe.c:5834-5866`) has no V2 equivalent. No V2 keepalive handler exists, so this is not a regression vs. V1, but the new drop removes even the RX-delivery side effect for 7523.
- **Why it matters:** potential performance/aging regression on long-lived offloaded flows (>60 s) and vendor-parity gap; important enough to verify before declaring the keepalive change complete.
- **Fix/verify:** (a) Run a long test (≥3–5 min) on a single offloaded IPv4 and IPv6 flow with `x3_drop_ka=1`, sample `ppe/entries` state/`ts` and `x3_ka_dropped`, and watch for state flips BND→UNB/INV or `HIT_UNBIND` bursts. (b) Prefer to match vendor: on 0x13/0x14/0x15, before dropping, look up the bound flow (reported hash + tuple) and refresh/commit the entry timestamp/state, or set `AIROHA_FOE_IB1_BIND_KEEPALIVE` on bind as stock live BND entries do. (c) Document that dropping is safe only if hardware self-refreshes `ts`; otherwise retain the drop plus timestamp refresh.
- **Tag:** **code fact verified; consequence speculation** (needs >60 s test; hardware `ts` refresh behavior not directly measured).

### P2-4 — New 7523 L2-bridge bind branch commits at the RX-reported hash and can leak/duplicate subflows

- **Where:** `airoha_ppe.c:3714-3736` (M4-added branch in `airoha_ppe_foe_insert_entry`), `airoha_ppe.c:2836-2903` (`airoha_ppe_foe_commit_subflow_entry`), `airoha_ppe.c:2899-2902` (returns 0 regardless of commit result), `airoha_ppe.c:2853-2861` (allocates `f`, adds to `e->l2_flows` unconditionally).
- **What:** M4 makes the 7523 fallback path always look up `ppe->l2_flows` and call `commit_subflow_entry(ppe, e, sw_idx, rx_wlan)` with `sw_idx` = the RX-reported hash. For 7523, the RX-reported hash is **not** the hardware 5T hash slot (M4's own evidence: `0x45c1`-style values after the ethertype fix, while 5T entries live at `V = 4*fold7`). On 7523 the L2B lookup slot has not been characterized; committing a bridge entry at the RX hash (possibly in the unused `0x200..0x3fff` range, where the hardware has no table per the debugfs comment at `airoha_ppe_debugfs.c:208-214`, or at a DDR slot not used by L2B) means the bridge flow may never hit. Also:
  - `commit_subflow_entry()` adds a new `struct airoha_flow_table_entry` to `e->l2_flows` **before** committing and returns 0 even if `commit_entry()` fails; `insert_entry` ignores the return value. If the commit fails (SRAM timeout) or the RX hash varies between packets for the same MAC pair (L2B key includes DSCP/SPORT/VLAN/etc.), every CPU frame for that pair can add another subflow and another hardware shadow entry, with no dedup and no removal of the old slot.
  - For a 7523 L2 flow, `e->data` was prepared with type `BRIDGE`, so the `type >= PPE_PKT_TYPE_IPV6_ROUTE_3T` branch in `commit_subflow_entry` is what runs? (After `memcpy(&hwe, &e->data)` the type is `BRIDGE`; the IPv6 `memcpy(&hwe.ipv6.l2 …)` branch is effectively dead for both current callers, which are always `FLOW_TYPE_L2`.) Not a crash, but the code path is untested and partially dead.
- **Why it matters:** M4 introduces this path for 7523; it is only reachable when an L2 (bridged, non-IP or addr_type 0) TC flow is installed. The default daemon installs IPv4/IPv6 5T flows only, so normal users are unaffected; a user adding L2 bridge offload on EN7523 could get silently non-offloaded flows or unbounded subflow/list growth under hash variation/commit errors.
- **Fix:** Verify whether 7523 L2B hardware lookup slot equals the RX-reported hash; if not, compute it (or do not advertise 7523 L2 offload: return `-EOPNOTSUPP` in `flow_offload_replace` for `offload_type == BRIDGE` on 7523, like IPv6 3T/DSLITE). Only add the subflow after a successful commit; check `commit_subflow_entry()`'s result; avoid allocating a new subflow when the slot already holds a matching bridge entry (dedup by slot, or check `state` before committing).
- **Tag:** **verified code path**; slot semantics **speculation/unverified** (M4 evidence does not cover L2B).

---

### P3-1 — `x3_ka_dropped` is a non-atomic counter; dropped frames do not consume NAPI budget; counter not observable

- **Where:** `airoha_eth.c:2342`, `2647-2649`, `2650-2652`.
- **What:** `x3_ka_dropped++` runs in per-queue NAPI contexts (16 RX queues on 7523); multiple NAPI instances can run concurrently on different CPUs, so increments race (32-bit ARM `unsigned long` can also wrap). The drop path does `continue` without `done++`, unlike the `xpon_oom`/`xpon_rx_untag` drop at `2702-2706` which counts toward the budget; a burst of keepalive duplicates can make one NAPI poll process more than `budget` descriptors (no infinite loop: `q->tail` advances and the ring has finite descriptors, but it hurts fairness). The counter is only printed via `dev_dbg`; no debugfs/ethtool visibility.
- **Fix:** use `atomic_long_t` or per-queue counters (or `this_cpu_inc`), increment `done++` for the dropped frame (or at least bound the total iterations), and expose the counter (debugfs `ppe/ka` or ethtool stat) for the A/B diagnostics.
- **Tag:** verified.

### P3-2 — Module params: no range validation, no `MODULE_PARM_DESC`, race with in-flight bind, partial effect of toggles

- **Where:** `airoha_ppe.c:47-56`, `airoha_eth.c:2337-2342`; uses at `airoha_ppe.c:2164-2166, 2881, 3543-3547, 3633-3635, 3689-3690`; `airoha_eth.c:2644`.
- **What:**
  - `x3_ipv6_smac_id & 0x1f` accepts 0..31; values 1..15 index the SMAC rewrite table (old comment says index 1 rewrites SMAC to `02:02:07:21:4d:22`), and 17..31 are undefined; only `0x10` is the tested special value. There is no validation, no `MODULE_PARM_DESC`, and no warning on unsupported values.
  - `x3_ipv6_offload=0` is described as "keep all IPv6 flows on the CPU path", but it only gates new binds: already-bound IPv6 entries remain in hardware until aged/destroyed, and `airoha_ppe_check_lro()` (`airoha_ppe.c:3375-3388,3450`) still prepares/commits IPv6 5T entry at the RX hash regardless of the flag. Toggling `x3_ipv6_offload` does not flush existing entries.
  - Changing `x3_ipv6_smac_id` at runtime does not update already-prepared/bound entries (`e->data` prepared in `flow_offload_replace`); only new rules pick it up.
  - Params are plain `int` read without `READ_ONCE()`/locking; toggles race benignly with readers, but the values are not latched (could change between `prepare` and `bind`). When the code is built as a module vs built-in, the sysfs path depends on `KBUILD_MODNAME` (`/sys/module/airoha_eth/parameters/...` for the current built-in build; `M3_acceptance` documents that path). `module_param(..., 0644)` allows root write only (fine), but no permissions rationale.
- **Fix:** validate `x3_ipv6_smac_id` in a `param_set_int` (accept only `0x10` or `0..15` with warning, default 0x10) or clamp; add `MODULE_PARM_DESC` and a comment on the accepted range; on disabling `x3_ipv6_offload`, optionally document that existing entries age out, or flush/disable IPv6 entries; gate `check_lro` IPv6 on the flag if the flag is advertised as a full disable; use `READ_ONCE()` for params.
- **Tag:** verified.

### P3-3 — `SMAC_ID=0x10` semantics undocumented and only verified for bridged downstream IPv6; debugfs prints a misleading MAC

- **Where:** `airoha_ppe.c:47-52` (comment says "0..15, 0x10 special" but never says what 0x10 means), `airoha_ppe.c:2162-2169`, `2880-2881`; `airoha_ppe_debugfs.c:250-266`.
- **What:** M4 replaces full source MAC for 7523 IPv6 with `SMAC_ID=0x10` for **every** 7523 IPv6 entry (`prepare` for any `type >= IPv6_ROUTE_3T`, and `commit_subflow_entry`). The M4 end-to-end evidence covers bridged AP-mode downstream IPv6 (local host→tablet and public USTC→tablet, ~900–1000 Mbps) where the source MAC is preserved/irrelevant; upstream IPv6, routed mode, PPPoE/VLAN-rewrite IPv6, and any source MAC differing from the AP/host MAC were not tested. The old comment in the M3i tree explicitly claimed a non-special SMAC index was sent as `00:01:...` and caused packet loss, so the semantics of 0x10 matter. The debugfs code still formats `src_mac_hi` as an Ethernet address: `02:02:eb:4b:5d:03` for SMAC_ID 0x10 (`airoha_ppe_debugfs.c:266`), which is confusing in dumps (the M4 doc treats it as expected); a reader cannot distinguish SMAC_ID/PPPoE fields.
- **Fix:** document exactly what `SMAC_ID=0x10` selects (e.g., "hardware uses the ingress/original source MAC; no SMAC table lookup"), validate routed/upstream IPv6 and PPPoE/VLAN cases, and in debugfs print `smac_id=%lu pppoe=%lu` for 7523 IPv6 instead of a fake `%pM`. If 0x10 is only valid for bridged flows, gate it accordingly.
- **Tag:** semantics **inferred**; bridged downstream **verified by M4 throughput tests**.

### P3-4 — `airoha_ppe_flush_sram_entries()` uses 80-byte pointer stride for 64-byte EN7523 slots

- **Where:** `airoha_ppe.c:4511-4520` (`struct airoha_foe_entry *hwe = ppe->foe; ... memset(&hwe[i], 0, sizeof(*hwe)); ... commit_sram_entry(ppe, i)`).
- **What:** For 7523, `sizeof(*hwe)` is 80 while the slot size is 64. `&hwe[i]` zeroes offsets `[i*80, i*80+80)`, while `commit_sram_entry(i)` reads the slot at `i*64`. For `sram_num_entries = 512` the 80-byte sweep `[0, 0xa000)` still covers all 512 64-byte slots `[0, 0x8000)` (and additionally wipes shadow slots 0x200..0x27f, which are unused), so the current flush happens to be correct. It is nevertheless a type/stride mismatch waiting to become a bug if the SRAM count or entry size changes (e.g., if a 64-byte SoC uses `sram_entries=1024`, the tail slots would not be zeroed but a different region would be).
- **Fix:** iterate bytes/slots using `PPE_ENTRY_SIZE_SOC(eth)` (e.g., `memset(ppe->foe + i * PPE_ENTRY_SIZE_SOC(eth), 0, PPE_ENTRY_SIZE_SOC(eth))` or zero `sram_num_entries * PPE_ENTRY_SIZE_SOC(eth)` once before the loop).
- **Tag:** verified (latent; current 512×64 case unaffected).

### P3-5 — Early `state == BIND` gate uses the RX-reported hash slot, not the pending-flow bucket; could silently skip binding on a slot collision

- **Where:** `airoha_ppe.c:3661-3666` (`read_entry_locked(ppe, sw_idx, hwe); state = …; if (state == BIND) goto unlock;`) before the 7523 pending-flow lookup at `3676-3713`.
- **What:** For 7523, `sw_idx` in `insert_entry` is the RX-reported hash, which is not the hardware 5T bucket slot (M4 evidence: `0x45c1`-style). If that DDR slot happens to hold an unrelated BIND entry (e.g., an LRO entry committed at the RX hash by `airoha_ppe_check_lro`, or an L2 entry), the early `state == BIND` test returns without even looking at the IPv6/AF pending flow; since the RX hash is stable per flow, that pending flow could remain unbound and on the CPU path indefinitely. Probability is low (few occupied DDR slots), and a normal deployment has no L2/LRO entries at the same hash, but it is a fragile coupling introduced by the 7523 `sw_idx == RX hash` model.
- **Fix:** on 7523, do not use the RX-hash slot state to decide whether to attempt pending/bound binding; move the `state == BIND` early-out after pending/bound lookup, or only apply it on the legacy 7552 path.
- **Tag:** verified code path; collision likelihood **speculation** (low).

### P3-6 — Stale/contradictory header comment for `struct airoha_foe_ipv6`; asserts cover only some documented offsets

- **Where:** `airoha_eth.h:706-710` still says "EN7523 keeps the three 6RD words in front of data, like the V1 format, and ends the entry with the full source MAC address… There is no SMAC table index." This directly contradicts the removed `.en7523` member and the new comment at `736-741`/`M3_acceptance.md:548`.
- **What:** The new static asserts (`747-755`) pin `src_ip@0x04`, `dest_ip@0x14`, `ports@0x24`, `data@0x28`, `ib2@0x2c`, `l2@0x30`, `src_mac_hi@0x3c`, `sizeof==80`, but not `etype@0x32`, `dest_mac_hi@0x34`, `vlan2@0x38`, `dest_mac_lo@0x3a` even though the IPv6 hardware layout depends on them. The `PPE_ENTRY_SIZE` comment (`209`) says "largest FoE entry (v1 SoCs / AN7552)", while 7580/7581/7583 are V2 and also use 80B (`211-213` correctly lists them as v1 in the comment, which is itself inaccurate).
- **Fix:** delete the stale paragraph at `706-710`; add asserts for the remaining l2 offsets (`ipv6.l2.etype == 0x32`, etc.) and for `sizeof(struct airoha_foe_ipv6) == 68` (or `offsetof(ipv6.l2)+sizeof(l2) <= 64`); correct the SoC wording.
- **Tag:** verified.

### P3-7 — `airoha_ppe_7523_find_bound_flow()` only scans `foe_flow[0..0x1ff]`; assumption undocumented and breaks if any 7523 binding ever lands outside SRAM

- **Where:** `airoha_ppe.c:3610-3644` (`for (i = 0; i < 0x200; i++)`), `3523` comment.
- **What:** Today `airoha_ppe_7523_foe_bind()` picks only slots `< 0x200`, so the scan is complete. However, flows committed by the LRO path (`airoha_ppe_check_lro`, at RX hash up to `0x7fff`) or a future DDR fallback are not in `foe_flow[]` as L4 flows (LRO uses `ppe->lro[]`), and if the bind algorithm ever gains a DDR fallback the re-bind path would silently miss bound flows. Also `e->hash` could in theory be a non-SRAM slot from a prior kernel version (M3i bound IPv4 flows at `sw_idx` from `airoha_ppe_foe_get_entry_hash`? No—M3i already used the same bind at `V` for IPv4). Low risk; add a comment/`BUILD_BUG_ON`/assert or search all `foe_flow` entries if DDR binding is added.
- **Tag:** verified (latent/design note).

### P3-8 — The keepalive drop is 7523-only and V1 still only drops 0x15; `0x13/0x14` are magic numbers

- **Where:** `airoha_eth.c:2644-2646`; `airoha_eth.c:971-977` (V1 path); `airoha_eth.h:1404-1408` only defines reason 0x15.
- **What:** `TB_CFG KEEPALIVE=3` is programmed for the generic V2 branch (`airoha_ppe.c:520-529`), and `REG_PPE_KEEPALIVE` is programmed only in the 7523 block (`579-582`). If 7580/7581/7583/7552 also emit 0x13/0x14/0x15 (or V1 751627/7528 emit 0x13/0x14 with keepalive configured), the duplicates are still delivered to the stack on those SoCs; only 7523 is fixed, and the V1 path only drops 0x15. This is not a regression of M4, but a family-consistency/coverage gap. `0x13`/`0x14` should be named constants (`AIROHA_PPE_CPU_REASON_KEEPALIVE_UNICAST_OLD_HDR`, `…MULTICAST_NEW_HDR`) alongside the existing 0x15.
- **Fix:** define named constants for 0x13/0x14; decide/document whether the same drop should apply to other SoCs (or gate on `KEEPALIVE` configuration); keep V1 behavior documented.
- **Tag:** verified gap.

---

### P4-1 — `x3_ka_dropped`/drop code lacks normal-function documentation and accounting

- `airoha_eth.c:2340-2342`: `static unsigned long x3_ka_dropped` sits between module params; no `MODULE_PARM_DESC`, no comment that it is debug-only; the comment block at 2331-2339 is good but does not mention that dropped frames are not counted in `dev_core_stats_rx_dropped`/ethtool.
- **Fix:** add `MODULE_PARM_DESC` for both params, expose the counter, and consider incrementing rx-dropped stats or explicitly document why not. **Tag:** verified.

### P4-2 — Formatting/nits

- `airoha_ppe.c:57-58`: double blank line after the module params.
- `airoha_ppe_debugfs.c:12`: extra blank line after includes.
- `airoha_eth.h:211-213`: comment calls 7552/7580/7581/7583 "v1 SoCs"; they are V2 (the macro condition is correct, the wording is not).
- `airoha_ppe.c:47`: "(M3o)" version tag in a permanent comment; `m3-work`/M4 is the release name, prefer functional wording.
- `airoha_ppe.c:153-155`: `airoha_ppe_sw_to_hw_idx(struct airoha_ppe *ppe, u32 sw_idx)` now ignores `ppe`; either drop the parameter or add a comment/`(void)ppe` (no warning today because `-Wunused-parameter` is off).
- `airoha_eth.h:743-745`: macros keep the now-unused `_eth` parameter (harmless; keeps call sites uniform).
- **Tag:** verified.

### P4-3 — `commit_subflow_entry()` has a dead IPv6 branch for both current callers

- **Where:** `airoha_ppe.c:2874-2882`.
- **What:** Both callers (`3734`, `3773`) pass an `e` from `ppe->l2_flows` with `e->type == FLOW_TYPE_L2`, and `e->data` has `packet_type == BRIDGE`; the `if (e->type == FLOW_TYPE_L2) memcpy(&hwe, &e->data, …)` at `2863-2869` therefore always makes `type == BRIDGE`, so the `type >= IPV6_ROUTE_3T` block (`2875-2882`) is unreachable. The M4 diff modified this dead branch. Not harmful, but it suggests the M4 author expected it to be reachable; either remove the dead branch or explain which future caller uses it. **Tag:** verified.

### P4-4 — `static_assert`s and word layout are little-endian only

- **Where:** `airoha_eth.h:484-486` comment ("FoE hardware words use the same bit numbering on big and little endian CPUs"), `535-552` (`u16` fields), `747-755` (`static_assert`s pin offsets only).
- **What:** The layout is offset-pinned, but fields are stored as native `u16`/`u32` and `FIELD_PREP` values are written directly into the DMA table; on a big-endian CPU the DMA-visible byte order would be swapped relative to the little-endian PPE. The target (ARM EN7523/EN758x) is little-endian, and `COMPILE_TEST` builds on LE hosts, so this is latent portability; the header comment overstates endian neutrality. **Tag:** verified (portability note).

### P4-5 — New module params are not in the documentation/build recipe

- `build-m4.log` / `M3_acceptance.md` mention the module params, but no in-tree `Documentation` or driver comment documents the sysfs path/permissions and the exact semantics of `x3_ipv6_offload=0`/`x3_ipv6_smac_id`; `x3_drop_ka=0` is only documented in the source comment. **Tag:** verified.

### P4-6 — No `MODULE_PARM_DESC` / `__counted_by` style nits for arrays? (none applicable)

- `kw[9]` is bounded by `num_key <= 9`; `PPE_ENTRY_SIZE_SOC`/`AIROHA_FOE_ENTRY_WORDS` are compile-time constants. No flexible-array issue found in the M4 delta. **Tag:** verified clean.

---

## Things checked and found clean (no finding)

1. **Union sizing / static asserts (`airoha_eth.h:678-755`)**: `sizeof(struct airoha_foe_entry) == 80` is correct: `an7552_foe_bridge` is 76B (+ib1=80), `airoha_foe_ipv6` is 76B (key 36 + max(default 16, v1 40)), and the default IPv6 member ends at 0x40 (64B) — all documented offsets are mathematically correct on the 32-bit ARM ABI. `static_assert`s compile (`-Werror` build passed).
2. **Removed `.en7523` member**: `grep` over the entire tree (drivers/net/ethernet/airoha and kernel) found no remaining `.en7523`/`ipv6.en7523` references; `airoha_foe_ipv6_{data,ib2,l2}` macros consistently resolve to the default member; non-7523 V2/V1 code paths are behaviorally unchanged by the macro rewrite.
3. **64B slot accesses**: all `PPE_ENTRY_SIZE`/`AIROHA_FOE_ENTRY_WORDS` users in the non-v1 path were converted to `PPE_ENTRY_SIZE_SOC(eth)` (`ppo.c` lines cited in grep); the only remaining 80B-strided code (`airoha_ppe_v1_*`, `AIROHA_FOE_ENTRY_WORDS` at 4795/4863) is V1-only (751221/751627/7528), not reached on 7523. `AIROHA_FOE_ENTRY_WORDS` in the header only sizes the in-memory union to 80.
4. **Debugfs OOB (M3i P0)**: `airoha_ppe_foe_read_entry_locked()` now zeroes `sizeof(*entry)` and copies only `PPE_ENTRY_SIZE_SOC(eth)` bytes; the last 2MB slot at `0x7fff` is skipped by `foe_show`/`foe_raw` and is safe even if read (64B copy ends exactly at the allocation end). All callers of `get_entry_locked` go through this function, so no 80B read from a 64B slot remains.
5. **`foe_flow[]` / `foe_check_time[]` bounds**: allocated with `airoha_ppe_get_total_num_entries()` = `0x8000` for 7523; the bind pick is `& 0x1ff`; `airoha_ppe_foe_get_entry_hash` returns `[0x200, 0x41ff]` for 7523/7552; `hw_to_sw_idx` accepts `<0x8000`; no index exceeds the allocation.
6. **`airoha_ppe_7523_foe_bind()` buffer safety**: `kw[9]` filled with at most `num_key*4 = 36` bytes from `e->data.words[1..9]` (within 80B `e->data`), `memcmp` reads at most 36 bytes at `slot+4` (within 64B slot); bucket probe `(v+j)&0x1ff`, `v<=0x1fc`; `hw2[0]` ptype/state masks match `AIROHA_FOE_IB1_BIND_*`; no sign/overflow.
7. **Probe order/semantics**: same-key > first INVALID(st=0) > first UNBIND(st=1); BIND entries of other keys are never overwritten; full bucket returns `-ENOSPC`; callers leave the flow pending / on CPU path with no memory or list corruption; `insert_entry` holds `ppe_lock` across the probe and hlist move; `hlist_del_init`/`hlist_add_head` are safe for pending and foe_flow membership. TTL=0 and state=BIND reset match stock entries (raw stock IPv4/IPv6 entries show TTL=0, BIND state); timestamp comes from FE `REG_FE_FOE_TS` via `commit_entry`.
8. **IPv6 key words/order**: `set_ipv6_tuple()` builds `ports = sport<<16|dport` at word 9 and `src_ip[4]/dest_ip[4]` at words 1..8; matches the stock raw entry (`... 1fa39c41`) and the `V` recomputation (109 unicast + 18 multicast with `V^0xc0`). IPv4 words 1..3 match stock 24/24.
9. **IPv6 tuple parse/match and candidate filter**: `airoha_ppe_skb_read_ipv6_tuple_at()` handles extension headers/first fragment, ports, and `airoha_ppe_ipv6_tuple_match()` agrees with the key-word representation; `find_pending_flow_by_skb()`/`find_bound_flow()` both require candidate and VLAN match; candidate rejects multicast/link-local/unspecified dst (the reason the multicast hash omission is currently latent).
10. **`insert_entry` / `find_bound_flow` locking and lifetime**: both run under `ppe_lock`; destruction (`flow_offload_destroy`→`remove_entry`) also takes `ppe_lock` and `flow_offload_mutex`/RTNL, so no UAF/list corruption in the tested flows; `e->type == FLOW_TYPE_L4` filtering avoids L2/subflow pointer confusion; `foe_flow[i]` iteration is safe under the lock.
11. **Keepalive drop placement/refcounting**: placed after full-frame assembly and before `skb_set_hash`/whnat/xpon/stack; `dev_kfree_skb(q->skb)` is the same pattern used by the existing LRO drop (`airoha_eth.c:2517`) and `free_frag` (`2713-2717`), and page_pool-backed skbs are recycled on free (`skb_mark_for_recycle`); `q->skb = NULL` prevents double free; no leak found. Reason extraction uses the correct 7523 masks (`CRSN GENMASK(19,15)`, `PPE_ENTRY GENMASK(14,0)`), and the block only runs on the non-shared modern RX path. The drop bypasses `airoha_whnat_rx`/`airoha_ppe_check_xpon_skb`, which is consistent with vendor `PpeRxHandler` returning 1 and with `should_check_ppe_skb()` returning false for 0x13/0x14/0x15 on 7523.
12. **Debugfs**: formats (`%pI6`, `%pI4h`, `%pM`, `%05x`) and stack usage are fine; `h_source`/`h_dest` writes are bounded; partially/zeroed entries print zeros, no crash; skip ranges prevent useless hardware reads and the sentinel. Only the IPv6 source-MAC display (P3-3) is misleading, not unsafe.
13. **Non-7523 regressions**: `PPE_ENTRY_SIZE_SOC(eth)` returns 80 for all non-7523 SoCs; `get_total_num_entries`/`hw_to_sw_idx`/`sw_to_hw_idx` preserve prior behavior for 7580/7581/7583/7552/751221/751627/7528; `x3_drop_ka`/`x3_ipv6_*` are gated by `airoha_is(eth, 7523)`; 7523-only debugfs skip/`SMAC_ID` branches don't change other SoCs. V1 80B code still uses `AIROHA_FOE_ENTRY_WORDS` properly.
14. **Compile/config**: `CONFIG_NET_AIROHA=y`, `CONFIG_WERROR=y`; all four files were recompiled after the last edit (object mtimes 23:11) with no warning/error in `build-m4.log` (the log is a summary, but the `-Werror` objects prove clean compilation). `CONFIG_NET_AIROHA_FLOW_STATS` is off in this build; `airoha_ppe_get_total_num_stats_entries()` returns negative/0 safely and `foe_stats` is not dereferenced for 7523. No new `CONFIG_IPV6` dependency is introduced beyond pre-existing IPv6 code.
15. **DMA shadow zeroing**: `dmam_alloc_coherent()` on ARM32 zeroes pages (`arch/arm/mm/dma-mapping.c:107-128`, `__dma_clear_buffer`) and `flush_sram_entries()` zeroes the SRAM range; the DDR half is not explicitly memset on 7523 but is zero from allocation, and no garbage BIND entries were observed on device. (Still worth a defensive memset in `hw_init` for 7523 — optional.)
16. **`get_entry_locked`/`commit_entry` ordering**: `wmb()` before `hwe->ib1`; SRAM commit writes all 16 words then `wmb()` then `RAM_CTRL` WR|REQ; read path `dma_rmb()`; the OpenNPU EN7523 mailbox implements the same `0xF1C`/`0xF20` protocol (`EN7523_PPE_SRAM_REQ=3`), and the NPU commit is correctly bypassed for 64B entries (`PPE_ENTRY_SIZE_SOC(eth)==80` guard at `airoha_ppe.c:2702-2703`), so the old `npu_foe_commit` -EINVAL/-EOPNOTSUPP fallthrough bug cannot recur on 7523.

---

## Recommended follow-up (priority order)

1. Decide/fix multicast hash (`P2-1`): even if multicast flows are intentionally not offloaded, document why the validated `V^0xc0` term is absent and keep the candidate filter as the guard; otherwise add it.
2. Add UDP (and ideally VLAN/PPPoE) bits to the bind same-key predicate (`P2-2`) and write a two-flow collision test (TCP+UDP same tuple; two VLANs same tuple) if feasible.
3. Run a ≥3–5 min aging test for `P2-3` (with `x3_drop_ka=1` and `0`); if entries age while active, refresh `ts`/state before dropping or set `KEEPALIVE` on bind.
4. Either test/repair the 7523 L2 bridge branch (`P2-4`) or reject `BRIDGE` rules on 7523 in `flow_offload_replace` until the L2B hash/slot is characterized.
5. Fix the small P3/P4 items (param validation/docs, `&hwe[i]` stride, stale header comment, extra asserts, `done` accounting, atomic counter, debugfs SMAC display).
