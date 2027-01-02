# M5 Offload Daemon — Recheck of Fixes (v63)

- **Verdict: GO** — all P2-1, P2-2, P3-1, P3-2 and the functional P4-1 items are correctly fixed and verified (static diff + cross-build + mocked runtime harness). **No P0–P3 findings remain.** Only 2 cosmetic/informational P4 notes remain (below), none blocking.
- Read-only on project sources; all scratch/harness/report artifacts under `/tmp/aud_m5/`. No device access.

## 1. Build / artifact integrity (all PASS)

| Item | Verified value |
|---|---|
| Source `/tmp/m3k/x3-offloadd.c` | 39,036 B, sha256 `7b5686e7c27aa7a16e945c04df74a556671196f79b321d511231798f6d920d88` |
| Cross build (`STAGING_DIR=...`, `arm-openwrt-linux-muslgnueabi-gcc -Os -static -Wall -Wextra`, then `strip -o out src`) | exit 0, **stderr 0 bytes / 0 warnings** |
| Built stripped output | 82,748 B, sha256 **`70c73e95c4c6fc72e00b382cd8274d27ba07fc23dcae1dca7425fb59f145cf2c`** |
| `/tmp/m3k/x3-offloadd.strip.v63` | same sha256; `cmp` byte-identical to build |
| Rootfs `m5-rootfs/usr/sbin/x3-offloadd` | same sha256; `cmp` byte-identical to `strip.v63` |
| Kernel patch | `/tmp/m5-kernel.patch` == `m4-kernel.patch` sha256 `dcec428b…`, `cmp` identical (unchanged) |
| Conf `m5-rootfs/etc/x3-offloadd.conf` | 812 B, sha256 `262eb4ed9ef608c4a3bc503546da22ed8a53377f0573278b7ad3e624ac7d278f`; all 6 keys parse to expected globals (`min_tcp=1 min_udp=1 single_guard=1 guard_min=120 guard_secs=3 diag=0`) |
| Init script `m5-rootfs/etc/init.d/x3-offloadd` | 1,663 B, sha256 `864ef7919bbbb6446c7bdc7a6a3f8bf104f8f87292fc961f03d09a9fb6ae53e6`; header updated (`default 1` + sustained guard); `procd_set_param command /usr/sbin/x3-offloadd` unchanged (no args overriding conf) |

Diff `/tmp/m3k/x3-offloadd.c.m5c1` → new source contains only the stated fixes (`#include <limits.h>`, `low_prev`, pref-full backoff, `low_prev` resets, `mbps < 0` reset loop, gap check, `strtol`, `collapse_mbps < GUARD_PEAK_MBPS`, 2-tab indent); no unrelated edits.

## 2. Fix-by-fix verification

### P2-1 (pref-full eviction removed) — FIXED
- Code: `/tmp/m3k/x3-offloadd.c:471-481`: `pref < 0` → `f->next_try = t + 5; n_full++; return -1;`; no victim scan, no `delete_rule(..., "evict")`, no `"evict"` string remains for prefs.
- Harness `pref_full_no_evict` (48 installed + 5 active waiters, `min_tcp=1`, ticks t=100..169 at 2 Hz): **0 evictions** (`n_evict=0`, no `(evict)` del logs), **0 add/del before TTL** (`adds_before_ttl=0`, waiters installed before t=160 = 0), all 5 waiters backed off at `t+5` (`n_full=60` over 60s = exactly 5 waiters × 12 attempts); at t=160 the 48 TTL deletes freed prefs and the 5 waiters installed (`tc_add_calls=53`, `inst_peak=48`, `inst_final=5`). No thrash, no log spam (`n_full` only appears in 120s `state` / stop logs).
- Old storm test (`evict_storm`, 53 active flows over ~4s): `add=48 del=0` (was 48 adds + 48 dels in ~2s in v62).
- Note (by design, not a bug): if all 48 prefs are held by installed rules that are idle within 60s TTL, new candidates back off every 5s until a TTL/station/roam/reconcile release (worst case ≤~60s wait). `n_evict` now only counts flow-table (MAX_FLOWS) evictions in `flow_evict_one` (`:622`); pref-full shows in `full=` (`n_full`).

### P2-2 (`low_since`/`low_prev` gap reset) — FIXED
- Code: `int rate_peak, low_since, low_prev, no_offload_until;` (`:89`); `low_prev` reset alongside `low_since` at `install_rule` (`:526`), `handle_frame` (`:728`, plus `memset`), `flow_release` (`memset` covers), trigger (`:914-915`). `mbps < 0` resets both for matching installed TCP flows (`:858-868`); low branch `if (!f->low_since || t - f->low_prev > 2) f->low_since = t; f->low_prev = t;` (`:895-899`); high branch clears both (`:900-902`).
- Harness results:
  - `guard_gap`: peak 500 @101; low @102 (`low_since=low_prev=102`); `iw` fail 103–106; counter reset @107 (`mbps=-1` → **`low_since=low_prev=0`**, installed=1); low @108 (`low_since=low_prev=108`, no eject); low 109–110 no eject; **eject at 111** (3s from fresh 108). PASS — no false eject.
  - `guard_gap_iwonly`: peak 500 @101, low @102, `iw` fail 103–105, low @106 (`dt=4`, `t-low_prev=4>2` → window restarts `low_since=low_prev=106`), low 107–108 no eject, **eject at 109**. PASS.
  - `guard_continuous` (false-negative check): peak 500 @101, continuous low 102–104 → installed=1, no eject; **eject at 105** (`105-102=3`). PASS.
  - `guard_basic` (brief dip): 500 @101, 50 @102, 400 @103 → `low_since=low_prev=0`; sustained 104–107 → eject @107, `no_offload_until=407`. PASS.
  - `guard_delfail` (regression): still only 1 `rate-low` log and 1 `del pref failed` log over 14s persistent failure; 6 `tc del` attempts (1 per ~2s via `exp=t+2`); cooldown set. PASS.
  - Multi → single TCP transition: while 2 installed TCP flows, guard updates are skipped (`n != 1` break) and `low_since/low_prev` are not accumulated; after dropping to 1 flow, the first sample either hits `mbps<0` reset or `t-low_prev>2` fresh-window check, so no stale window carries over (harness `guard_multi`, `guard_multi_gets_gap_reset`).
- Note (matches stated design): `t - low_prev > 2` tolerates one missed sample — low @102, single `iw` failure @103, low @104 → `104-102=2` not `>2`, low @105 triggers (`105-102=3`). If strict 1 Hz consecutiveness is wanted, use `> 1`; current behavior is as specified ("gap >2s restarts").

### P3-1 (strict `strtol`) — FIXED
- Code: `:19` `#include <limits.h>`; `:1119-1123` `strtol(v, &end, 10)` with `end == v || *end != 0 || lv < INT_MIN || lv > INT_MAX → continue`.
- Harness: `single=abc`, `single=`, `single=1abc`, `single=2`, `single=0x0`, `diag=abc`, `collapse_mbps=abc`, `min_tcp=abc`, `min_tcp=2x`, `min_udp=abc` → **all ignored**, defaults preserved (`single_guard=1`, `diag=0`, `guard_min=120`, `min_tcp=1`, `min_udp=1`). `single=0` → `single_guard=0`; `single=1` → 1; `diag=1` → 1; `min_tcp=3` → 3; `min_udp=2` → 2; CRLF and surrounding whitespace handled. `single=+1` accepted as 1 (standard `strtol`; harmless). No warnings on 32-bit ARM (`long` == `int` width makes the INT bounds check always false, compiler silent).

### P3-2 (`collapse_mbps` range) — FIXED
- Code: `:1128` `iv >= 10 && iv < GUARD_PEAK_MBPS` → 10..279; `guard_mbps` used dynamically in comparisons (`:893`, `:909`) and startup log (`:1197`); no hard-coded 120 left in guard logic.
- Harness: `collapse_mbps=500` → ignored (`guard_min=120`); `280` → ignored (strict `<`); `279` → 279; `200` → 200; `9` ignored / `10` → 10. PASS.

### P4-1 (cleanups) — FIXED (with one new cosmetic typo)
- `offload_pass` `if (f->installed) {` indentation now 2 tabs (`:772`).
- `m5-rootfs/etc/x3-offloadd.conf:3` wording now accurately notes installed rules still stay to 60s TTL.
- `m5-rootfs/etc/init.d/x3-offloadd:10-13` header updated (`default 1`, sustained guard).
- **New P4 nit**: `x3-offloadd.c:773` comment now reads `/* An installed rule only leaves, station loss or` — the P4 edit dropped "on TTL refresh". Cosmetic only; suggest `/* An installed rule only leaves on TTL refresh, station loss or`.

## 3. Remaining findings

- **P0–P3: none.**
- **P4-1 (cosmetic typo)**: `/tmp/m3k/x3-offloadd.c:773` — `/* An installed rule only leaves, station loss or` (missing "on TTL refresh"). Comment-only.
- **P4-2 (informational/ops)**: `n_evict` (`:105, :622, :1024, :1087`) now counts only MAX_FLOWS table evictions (`flow_evict_one`); pref-full backoffs count in `n_full`/`full=` (`:479`, `:706`). No code change needed; only log-reader semantics.
- **P4-3 (informational/design)**: pref-full candidates wait for TTL release (≤~60s worst case if all 48 prefs held by idle-in-TTL rules) instead of evicting healthy flows — intended tradeoff from P2-1.
- **P4-4 (informational)**: `low_prev` gap tolerance is 2s (one missed sample); matches stated ">2s restarts" spec.

## 4. Regression summary (v63)

All prior tests re-run against new source: `guard_basic` (brief dip reset + sustained eject @107 + cooldown 407), `guard_multi` (2 installed TCP never guarded; peak reset on install), `guard_delfail` (no log spam, 2s retry throttle), `ttl_refresh2` (retains to 60s, TTL delete, reinstall after CPU frame with `exp=t+60`, no same-second loop), `station_gone` (rule deleted + flow released), `udp_min` (`min_udp=2` gates UDP; `min_tcp`/`single` independent), `evict_storm`, `pref_full_no_evict`, config/CLI matrix (`--single` after conf still overrides `min_tcp` to 1; `min_tcp=3 single=1` independent). All PASS. No regressions observed.
