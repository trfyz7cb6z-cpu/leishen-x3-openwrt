# M5 Offload Daemon Independent Code Audit

- **Verdict: GO-with-fixes** (no P0/P1 issues; build/config/rootfs integrity perfect; 2 P2 logic findings worth fixing before or immediately after ship, plus minor P3/P4 items).
- **Scope**: static review of full M5 source + `diff -u` vs `/tmp/m3k/x3-offloadd.c.m4fix` (225 diff lines, all hunks reviewed), reproducible cross-build, rootfs/config/init-script cross-check, and dynamic verification via a native x86-64 test harness (mocked `tc`/`iw`/`poll` in `/tmp/aud_m5/harness.c`, exercising the real `daemon_main` conf+CLI parser and real `rate_check`/`offload_pass`/`tick` logic). Project sources untouched; no device access.

---

## 1. Build, binary & kernel-patch integrity (all PASS)

| Item | Result |
|---|---|
| Kernel patch | `/tmp/m5-kernel.patch` sha256 `dcec428b10820c21cdc8f5566ef2aacf003d6d5c6f2d43a294dbf010291f8481` == `<vol1>/.../out/build/m4-kernel.patch` sha256; `cmp` byte-identical. |
| Source | `/tmp/m3k/x3-offloadd.c` = 38,416 B, sha256 `98dd5e61b9bcbe0d10813478411959f38d0cf6badb2a4bee83738f5b607bea74` (matches `98dd5e61…`). |
| Cross build | `STAGING_DIR=<workspace>/m3-work/openwrt/staging_dir` + `arm-openwrt-linux-muslgnueabi-gcc -Os -static -Wall -Wextra x3-offloadd.c -o out` → exit 0, **stderr 0 bytes (0 warnings)**. Then `arm-openwrt-linux-muslgnueabi-strip -o out.strip src`. |
| Stripped binary match | Built stripped file = 82,748 B, sha256 **`42f338895343f52eff70f911fa48ae32d4649647d3aa80d786fc02c078795639`** — byte-identical (`cmp`) to `/tmp/m3k/x3-offloadd.strip.v62` AND to `<vol1>/.../m5-rootfs/usr/sbin/x3-offloadd` (same sha256, same size). Also `strip /tmp/m3k/x3-offloadd` produces the identical binary. |

## 2. Default config & rootfs wiring (PASS)

`<vol1>/.../m5-rootfs/etc/x3-offloadd.conf` (786 B, sha256 `622f031b…`, clean LF endings, comments `#`-stripped by parser):
```
min_tcp=1  min_udp=1  single=1  collapse_mbps=120  collapse_secs=3  diag=0
```
- Tested by running the actual `main` (`daemon_main`) in the harness against this exact file: startup log reports `min_tcp=1 min_udp=1 single_guard=1 guard_min=120 guard_secs=3 diag=0` — identical to built-in defaults. Every key name matches the parser; all values are within range.
- **`min_udp` is NOT ignored**: parsed at `x3-offloadd.c:1113` into global `min_udp` (default `MIN_UDP`=1, line 68), used in the UDP install gate at `:789` (`need = f->proto == 17 ? min_udp : min_tcp`) and printed in startup log at `:1185`. Harness verified `min_udp=2` blocks 1 active bulk UDP flow and installs with 2. Also `bulk_udp`/`bulk_tcp` counters are separated by proto (`:773`), so `min_udp` never accidentally counts TCP flows.
- Init script `/etc/init.d/x3-offloadd:31` runs `procd_set_param command /usr/sbin/x3-offloadd` with **no positional numeric arg or `--single` flag**, so conf `min_tcp=1` is not overridden at boot (`S96x3-offloadd` symlink present, respawn `3600 5 5`, stderr logged to syslog via procd).

---

## 3. Findings (P0–P4)

### P0 / P1
None.

### P2-1: Pref-full eviction evicts *healthy offloaded* flows and thrashes in bursts (`f->last` = last CPU frame, no backoff on evicted victim)
- **Where**: `/tmp/m3k/x3-offloadd.c:473-484` (`install_rule` pref-full branch), interacting with M5's `:762-786` TTL retention and default `min_tcp=1`.
- **Why**:
  - When all 48 prefs (`200..247`) are full, `install_rule` picks the installed flow with minimum `g->last` and evicts it if `t - flows[victim].last >= 10` (`:478-484`). `f->last` is only updated by CPU frames (`handle_frame` `:703`). As M5's own new comment says (`:783-784`), *"no CPU frames is what success looks like!"* — an installed flow running at full speed in PPE has stale `last` after 10s.
  - M4 reaped non-CPU-active installed flows via `nt < min_tcp` (~20s); M5 intentionally keeps them to 60s TTL. Consequently, under >48 concurrent active bulk flows (`min_tcp=1` / `min_udp=1` defaults), healthy busy flows become eviction candidates.
  - The evicted victim gets **no `next_try`/`no_offload_until` penalty** (`delete_rule` doesn't set them; on success `next_try` is whatever it was, typically 0). Once its rule is deleted, its packets immediately traverse CPU → `handle_frame` sets `victim->last = now` → `victim` is `active` again → on a subsequent tick it calls `install_rule` and evicts *another* healthy offloaded flow.
- **Reproduction (harness `evict_storm`)**: 48 installed flows (CPU-quiet `last = t-30`) + 5 extra active flows with `min_tcp=1`: `offload_pass` produced **48 evictions + 48 re-adds (96 `tc` invocations, ~96 log lines) within ~2 seconds** (`t=100`: 25 del/add pairs; `t=101`: 23 more), then paused only until the earliest victim's new `last` aged past the 10s threshold again (~10–12s cycle), repeating indefinitely. Each bounce drops a working hardware-offloaded flow back to CPU.
- **Concrete fix**:
  1. Rate-limit eviction globally (e.g., at most 1 eviction per N seconds daemon-wide) and put a penalty on evicted victims (`flows[victim].next_try = t + 20;` or short `no_offload_until`).
  2. Don't use CPU-frame `last` as an idleness proxy for installed PPE flows: prefer evicting by earliest `exp` (closest to TTL refresh anyway) or only evict flows whose observed rate is low, or simply return busy/backoff (`next_try = t + 5`) instead of evicting healthy rules.

### P2-2: `low_since` survives missing/invalid rate samples — breaks "consecutive seconds" anti-flap guarantee
- **Where**: `/tmp/m3k/x3-offloadd.c:831-835` (`iw` dump fail/truncated → `continue`), `:853-861` (`dt <= 0` or counter reset → `mbps = -1`), `:867` (`if (mbps >= 0)`), `:890-895` (`low_since` cleared only in `else` of `mbps < guard_mbps`, i.e., only on a valid `mbps >= guard_mbps` sample).
- **Why**: If rate drops below `guard_mbps` at `t0` (`low_since = t0`), and then `iw` fails/truncates, the STA vanishes from a partial dump, or `tx bytes` counter resets (`rx < prev` → `mbps = -1`) during `[t0+1 .. t0+guard_secs-1]`, `low_since` is **not reset**. On the next valid low sample at `t1`, `(t1 - low_since) >= guard_secs` can already be true → immediate `rate-low` eject + 300s cooldown despite only **2 valid low samples separated by a long unmeasured gap** (during which rate could have fully recovered). Counter resets / `iw` hiccups are most likely exactly during radio/driver stress — when false fallback hurts most.
- **Reproduction (harness `guard_gap`)**: peak 500 at t=101; low (20 Mbps) at t=102 (`low_since=102`); `iw` failure at t=103–106; counter reset (`mbps=-1`) at t=107 (`low_since` still 102); low at t=108 → triggered immediately (`rate 20 Mbps (< 120 Mbps for 6 s, peak 500)`), deleting the rule after only 2 known-low samples.
- **Concrete fix**: clear `low_since` whenever a sample is missing or unknown for that STA:
  - For a STA present in `iw` with `mbps < 0`: reset `low_since = 0` for its matching single flow (move the `low_since` handling so `else` covers `mbps < 0`, i.e., `if (mbps >= 0 && mbps < guard_mbps) ... else low_since = 0;`).
  - Track per-STA last-valid-sample time or reset `low_since` on APs skipped due to `iw` failure (or require `t - last_low_sample_t <= 2` in addition to `t - low_since >= guard_secs`). Simplest robust form: record `low_since` and also `low_prev_t`; if `low_since && t - low_prev_t > 2` reset `low_since = t` before evaluating, updating `low_prev_t = t` on each low sample.

### P3-1: `atoi` converts non-numeric/empty `single` and `diag` values into valid `0` (silently disables guard)
- **Where**: `/tmp/m3k/x3-offloadd.c:1111` (`int iv = atoi(v);`), `:1114-1115`.
- **Why**: Spec says invalid values are ignored and `single`/`diag` accept `0` or `1`. Because `atoi` returns 0 on non-numeric input, `single=abc`, `single=` (empty), or `single=off` all yield `iv == 0` and **disable `single_guard`** instead of being ignored. Likewise `single=1junk` → 1. (Numeric range keys `min_udp`, `collapse_*`, `min_tcp` reject `iv==0`, so they are unaffected.)
- **Verified**: harness `single=abc` and `single=` both produced `single_guard=0`; `single=2` was correctly ignored (`single_guard=1`).
- **Concrete fix**:
  ```c
  char *end = NULL;
  long lv = strtol(v, &end, 10);
  if (end == v || *end != 0 || lv < INT_MIN || lv > INT_MAX) continue; /* ignore malformed */
  int iv = (int)lv;
  ```

### P3-2: `collapse_mbps` range (`10..2000`) can exceed fixed peak gate `GUARD_PEAK_MBPS` (`280`)
- **Where**: `/tmp/m3k/x3-offloadd.c:63` (`GUARD_PEAK_MBPS 280`), `:1116` (`iv <= 2000`), `:896-898`.
- **Why**: Trigger requires `rate_peak >= 280` and `mbps < guard_mbps`. Default `collapse_mbps=120` is safe (`120 < 280`). But a user setting `collapse_mbps=400` (explicitly allowed up to 2000) causes a healthy flow that once peaked at 500 Mbps and is running steadily at 350 Mbps to be ejected after `guard_secs` as "collapsed". Also `guard_mbps` values near `collapse_mbps` boundary are user intent, but allowing `guard_mbps > GUARD_PEAK_MBPS` inverts the peak-vs-threshold relationship.
- **Concrete fix**: restrict conf `collapse_mbps` to `iv >= 10 && iv < GUARD_PEAK_MBPS` (e.g., max 250), or make `GUARD_PEAK_MBPS` derive from `guard_mbps` (e.g. `max(GUARD_PEAK_MBPS, 2 * guard_mbps)`). Default 120 unaffected.

### P4-1: Cosmetic indentation and stale doc comments (no functional impact)
- `/tmp/m3k/x3-offloadd.c:781`: `if (f->installed) {` has 3 tabs instead of 2 (cosmetic only; body block braces are correct).
- `m5-rootfs/etc/x3-offloadd.conf:3`: comment says setting `min_tcp=2` + `single=0` restores "单流只走 CPU、仅多流卸载" old behavior. Install gating does require 2 active TCP flows, but once installed, rules now **stay until 60s TTL** even after dropping to a single flow (M4's `below min flows` deletion is gone). Consider wording it as "恢复到多流才装规则（已装规则仍保留至 60s TTL）".
- `m5-rootfs/etc/init.d/x3-offloadd:10-13`: stale header comment still says `min_tcp (default 2)` and instant "drops sharply" fallback. Harmless (`command` line 31 has no args), update comment for ops clarity.
- Informational (inherited M4 design, unchanged): guard compares STA aggregate `iw ... tx bytes` (all downlink bytes to that STA MAC) against `n == 1` counting only installed **TCP** flows (`:816-818, 871-878`). Other uninstalled/unoffloaded traffic to the same STA (e.g., a flow in 300s cooldown or below threshold) can inflate STA `tx bytes` above `guard_mbps` and mask a collapsed offloaded TCP flow. Not a regression; note for future tuning.

---

## 4. Checked OK (verified in code and/or harness)

1. **Diff review — all hunks match M5 intent, no hidden edits**: header banner/comment, `MIN_TCP_DEFAULT` 2→1 (`:50`), `GUARD_SECS_DEFAULT 3` + `min_udp` (`:62,68`), `low_since` field (`:88`), `single_guard = true`, `guard_mbps`, `guard_secs` defaults (`:99-101`), `install_rule` reset `rate_peak=0; low_since=0` (`:535`), `handle_frame` new-slot explicit `low_since=0` (`:737`), `offload_pass` comment/TTL-only/gate `min_udp` (`:762-790`), `rate_check` comment + anti-flap block (`:798-908`), conf comment + 6 keys (`:1093,1112-1117`), removal of `if (single_guard && min_tcp > 1) min_tcp = 1;` (confirmed gone; only `if (min_tcp < 1) min_tcp = 1;` at `:1132` remains), startup log with `min_udp`, `guard_min`, `guard_secs` (`:1183-1186`). Nothing else changed relative to audited M4 (`6fff6042…`).
2. **Defaults & independence**: defaults confirmed by running real `main` with empty conf → `min_tcp=1 min_udp=1 single_guard=1 guard_min=120 guard_secs=3 diag=0`. `min_tcp=3` + `single=1` stays `min_tcp=3, single_guard=1` (auto-override removed, independence verified). `min_tcp=3, single=0` → `min_tcp=3, single_guard=0`. `--single` after conf overrides conf `min_tcp` to 1 and sets `single_guard=true` (CLI loop `:1122-1131` runs after conf `:1092-1121`). Positional numeric arg still sets `min_tcp` (left-to-right with `--single`: `--single 5` → `min_tcp=5`, `5 --single` → `min_tcp=1`, identical to M4 CLI order semantics).
3. **Range validation (numeric keys)**: `min_udp` 1..64 enforced (`0`, `65` ignored); `single`/`diag` non-0/1 integers ignored (`single=2` ignored); `collapse_mbps` 10..2000 (`5`, `2001` ignored; `10` accepted); `collapse_secs` 1..30 (`0`, `31` ignored; `30` accepted); unknown keys (`foo=1`, `min_udp_old=5`) ignored.
4. **`low_since` initialization on every path**: `flow_alloc` (`:182`) only returns slots with `used==0`, which come from initial zeroed static BSS or `flow_release` (`:207-214`) which does `memset(&flows[idx], 0, sizeof)` (also `flow_evict_one` calls `flow_release` at `:630`). `handle_frame` new-slot path additionally `memset`s (`:722`) and sets `low_since = 0` explicitly (`:737`). `install_rule` success resets both `rate_peak` and `low_since` (`:535`) — critical so a new flow installed for a STA after another flow's guard/collapse doesn't inherit `rate_peak` or `low_since`. `reconcile` (`:958`) only sets `installed=false` on already-uninstalled-by-kernel flows; guard skips `!installed` and next install resets. No stale `low_since` path found.
5. **Time base & overflow**: `now_s()` (`:116-121`) uses `CLOCK_MONOTONIC` seconds, and main loop passes `(int)(now_ms()/1000)` (`:1205`) where `now_ms()` (`:109-114`) is also `CLOCK_MONOTONIC` — identical seconds time base (`tick`'s `t`, `now_s()`, `rate_ts` all monotonic seconds since boot). `int` seconds overflows only after ~68 years uptime; `t - low_since` safe.
6. **`rate_check` trigger, log & cooldown semantics (normal path)**:
   - Updates `rate_peak` (`:881`) on valid samples; sets `low_since = t` on first low sample, clears on `mbps >= guard_mbps`. With `guard_secs=3` and 1 Hz samples, low samples at `t0, t0+1, t0+2` survive (elapsed 0,1,2s) and trigger at `t0+3` (4 samples spanning 3.0s elapsed, matching "连续 >= 3 秒低于"). Single 1s dip (`50` at t=102 then `400` at t=103 in `guard_basic`) resets `low_since=0` and does NOT eject (anti-flap works).
   - Trigger condition `single_guard && f->rate_peak >= GUARD_PEAK_MBPS && f->low_since && (t - f->low_since) >= guard_secs` (`:896-898`) matches spec; `flow_ips_disp` used (`:899-903`), log begins `rate-low: ...`, calls `delete_rule(f, t, "rate-low guard")`, sets `no_offload_until = t + GUARD_COOLDOWN` (300), `rate_peak = 0`, `low_since = 0` (`:904-907`).
   - Cooldown works: `offload_pass` checks `t >= f->no_offload_until` (`:792`) and `handle_frame` doesn't clear it; harness confirmed `installed=0` during cooldown and eligible to reinstall once `t >= no_offload_until` (test at t=407) and `active`/`n>=need` hold.
7. **`delfail` (`delete_rule` failure) edge case — NO log-spam bug**:
   - On failure (`rc != 0` and stderr lacks `"No such file"`), `delete_rule` logs once (`if (!f->delfail)`), sets `delfail = true` and `exp = t + 2`, leaves `installed = true` (`:559-569`).
   - `rate_check` still sets `no_offload_until = t+300`, `rate_peak = 0`, `low_since = 0` (`:905-907`).
   - Result (verified in harness `guard_delfail` over 14s of persistent `tc del` failure): **only 1 `rate-low:` log and 1 `del pref failed` log**; `rate_peak` stays 0 while rate is low so guard never re-triggers. Because `exp` is pushed to `t + 2` on each failed attempt, `t >= f->exp` retries occur at most once per ~2s (6 `tc del` attempts in 14s, not 5/s), and the `tick` TTL check at `:1001` sees the freshly bumped `exp` so it doesn't double-fire in the same tick. Cooldown is set even on initial failure — harmless while installed and protects against immediate reinstall once deletion finally succeeds. Delayed eventual deletion succeeds through TTL retry and is logged with reason `(ttl)` (cosmetic only).
8. **`n != 1` break & STA matching**: inner loop (`:869-910`) finds first installed TCP flow with `dmac == cmac`, counts all installed TCP flows with same `dmac` (`:874-879`); since `f` itself matched, `n >= 1`, and `if (n != 1) break;` skips guard whenever STA has ≥2 installed TCP flows (`n == 0` impossible). `break` after processing the single flow (`:909`) is correct. Matching uses STA MAC (`dmac` vs `cmac` from `iw` `Station` line, cross-checked against `sta[si].mac`), not `f->ap` string, so AP-interface naming mismatch/roam lag doesn't break STA association. UDP flows don't count toward `n` (`proto == 6`), matching "1 条已安装 TCP 流" intent. Verified in `guard_multi`: 2 installed TCP flows never guarded over 10s of 10 Mbps samples; after deleting one, survivor is NOT instantly ejected because its `rate_peak` was reset at its own install and must re-reach 280 itself.
9. **`offload_pass` TTL retention & no same-second loop**:
   - `nt` and `nu` both still used (`:780,788`) — **0 compiler warnings** confirmed on required cross build.
   - Installed TCP rules only deleted at `t >= f->exp` in `offload_pass` (`:785-786`) / `tick` (`:1001`). Verified stays installed at CPU-quiet 21s and 59s, deleted once with reason `ttl` at `t=160` (`exp = 100+60`), flow entry remains `used=1` in `flows`.
   - Reinstall path: after TTL delete `installed=false`, `bytes` is cumulative (`>= THRESHOLD` stays true); if CPU packets arrive after deletion (rule removed → flow traverses CPU), `handle_frame` updates `last`/`bytes` → `active` (`t - last <= 20`) true → next tick installs (`exp = t + 60`, `adds_delta=1` in harness). If no traffic at all, rule simply stays uninstalled until traffic resumes (desired, no CPU waste).
   - No same-second delete/readd loop: after install `exp = t + 60`, so `t >= f->exp` is false for 60s; `if/else` at `:781-794` means a flow deleted in a pass isn't reinstalled in the same loop iteration; at most 1 re-add per tick and next TTL 60s later.
10. **Cleanup paths unaffected by removing `nt < min_tcp` / `below min flows`**:
    - **Station gone**: `tick` (`:970-986`) every 10s refreshes STA list and iterates *all* `used` flows (installed or not, active or not): if `sta_ap(f->dmac) == NULL`, calls `delete_rule(f, t, "station gone")` and `flow_release(i)` on success; on `delfail` `continue` keeps flow and `:1001` `t >= f->exp` retries deletion ~every 2s. Verified `station_gone` harness test (`used=0 installed=0 nsta=0` at t=110).
    - **Roam**: `handle_frame` `:704-708` (on frame to new AP) and `tick` `:982-985` delete with `"roamed"` and update `f->ap` (unchanged from M4).
    - **Shutdown**: `cleanup` (`:1064-1080`) deletes all installed rules, `sweep_prefs` clears 200–247, removes `clsact` only if `clsact_owned`.
    - **Reconcile**: `:922-966` runs every 60s, removes stray tc filters in pref 200–247 with `pref_owner < 0`, marks flows whose filter vanished `installed=false, pref=-1, next_try=0` so they can re-install. `pref_owner` accounting consistent (`1` on install, `-1` on delete success/reconcile); `f->pref` always in `200..247` while `installed` so `pref_owner[f->pref - PREF_FIRST]` indexing is bounds-safe.
11. **Build hygiene note (non-gating)**: host `gcc -O1 -Wall -Wextra` additionally warns `-Wformat-truncation` on `snprintf(prefs[8], "%d", pref)` in `install_rule` because `pref` range isn't known to host GCC; the required cross build (`-Os -static -Wall -Wextra`, gcc 15.3.0) produces **zero** warnings and `pref` is bounded to `200..247` by `alloc_pref()`. Not an issue.
