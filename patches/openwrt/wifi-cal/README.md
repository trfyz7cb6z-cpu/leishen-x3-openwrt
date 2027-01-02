# M3c WiFi calibration & NPU-RX-off (2026-12-31, rebuild #2 11:05)

> **公开仓说明**：本目录在公开仓内**不含** `RT30xxEEPROM_5.stock.bin` / `mt7916_eeprom.stock-4k.bin` 等 EEPROM 二进制（校准数据属设备专有信息），仅提供哈希清单与提取/使用说明；请从你自己的设备原厂 A 槽 `/fhdata/wlan/RT30xxEEPROM_5.bin` 提取并自行核对哈希。


Sources for the M3c WiFi performance fix (rootfs-only delta over M3b; audit: `reports/audit_m3c_*.md`).

## 1. X3 stock MT7916 EEPROM (calibration / 3-chain)
- Stock firmware `l1profile.dat`: `INDEX0=MT7916`, `INDEX0_EEPROM_offset=0x0`, `INDEX0_EEPROM_size=0x5000`, `INDEX0_EEPROM_name=RT30xxEEPROM_5.bin`.
- Fetched from stock A via RootShell (2026-12-31 03:2x): `/fhdata/wlan/RT30xxEEPROM_5.bin` 20,480 B md5 `d64a3a4eb2bb48ec1645c0c1fc7c616c` sha256 `7c58d93a278795d7506156f74f945537aa5a2d900f59645a1f5ad2d31746d71e` (`RT30xxEEPROM_5.stock.bin`); `/etc/RT30xxEEPROM_5.bin` (`RT30xxEEPROM_5.etc-20k.bin`) differs in 53 bytes, outside the 2.4/5G fields mt76 actually reads (0x465 is 6G, disabled) (no MAC difference; both 02:0c:43:26:60:00; not a "pre-MAC-patch" copy).
- mt76 for MT7916 uses `MT7916_EEPROM_SIZE = 4096` (`mt7915/mt7915.h:60`, `mt7915_eeprom_size()`); `mt7915_eeprom_load_default()` copies the first 4096 B of `mediatek/mt7916_eeprom.bin`. The 16 KB precal tail is not used (`DO_PRE_CAL_V2=0`).
- `mt7916_eeprom.stock-4k.bin` = first 4096 B of stock file: sha256 `3ee6180009153fa6a9e2193e771b2ea48d4a1fa6711ddc35e07132c5e9669e52`, md5 `606fa754a1a7239775212b49a07d0af4`; installed as `/lib/firmware/mediatek/mt7916_eeprom.bin`.
- M3b generic default vs stock 4K: 3370/4096 bytes identical, 726 differ; generic default has mostly zeros (3553/4096 zero) + a flat ~21.5 dBm TX table; stock has per-rate/per-chain tables and **WIFI_CONF 5G 2->3 chains** (`0x52 -> 0x5b`; MT7916 5G is 3T3R 2SS; `Configured Antennas 0x1c`, 3 per-chain RSSI per client).
- Observed: `txpower_sku` real tables — 2.4G 34 (=17 dBm); 5G ch36/160MHz 28-37 (max 37 = 18.5 dBm; VHT_BW20 37...), ch149/80MHz 36-46; `iw` regulatory 2.4G 20 dBm, 5G 23 dBm (ch36) / 28 dBm (ch149). Signals -60 -> -33..-35 dBm.
- dmesg still prints `eeprom load fail, use default bin`: that is the normal eFuse-read-fail -> default-**file** fallback; the default file is now X3's stock 4K. BSSID/MAC stay from `/etc/config/wireless` (`f0:11:22:33:44:60/:38`), not from EEPROM.
- EEPROM alone does NOT fix throughput (upload still 26-31 Mbps; internet 507.5/30.87) — kept for RF calibration / 3-chain.

## 2. `npu_rx` module parameter (NPU RX offload off by default; 0444 load-time only)
- Patch `mt76-npu-rx-module-param.patch` against mt76 `7e8c58b5` `mt7915/npu.c` (`m3-work/src/mt76-master`):
  - `static bool npu_rx_enabled; module_param_named(npu_rx, npu_rx_enabled, bool, 0444);` (default 0; read-only at runtime — load-time only via `/etc/modules.conf`; flipping 0->1 at runtime would be inconsistent because start/stop are gated);
  - `mt7915_npu_active()` = `npu_rx_enabled && !!dev->npu` -> dma.c uses WED RX ring when `wed_enable=1` (else normal mt76 DMA RX rings) and keeps normal RX IRQs; mac.c skips NPU RX status parsing; main.c skips NPU BA/sta-clear messages;
  - `mt7915_npu_start()/stop()` return 0 early; `mt7915_npu_ba()/mt7915_npu_sta_clear()` return 0 early;
  - `mt7915_npu_init()` still runs (required by `mt7915e` probe / NPU fw v8.0.0 / PPE init); prints `NPU RX: model 3, port 0, open-network PPE ingress`; `npu_rx` debugfs shows `started: 0`, interrupts/descriptors/packets 0; NPU mbox counters errors/timeouts 0; no oops.
- Module build: `m3-work/mt7915e.npuroff.ko` 1,140,796 B sha256 `acf62b82d3daf903f4c032a39c48a162516952e0b0f2fe9ce563869dab3dd573`, md5 `a22f9aa3c7cd8f61…`; **not stripped** (keeps debug symbols; +~260 KB squashfs vs stripped M3b module; same tested binary; M3b's 183 KB module is the strip of the 01:22 1.14 MB build with 0-byte .text difference). Rebuilt by replaying the saved kbuild `.npu.o.cmd` for `npu.c` then relinking `mt7915e.o`/`mt7915e.ko` with the existing objects (all other objects from the M3b build; audit verified .text only changes in the 5 npu functions). Clean rebuild of mt76 via OpenWrt requires restoring `/tmp/x3-dl-cache` + `luci-src` (lost when host rebooted 02:44) — rootfs-only repack path is fully independent of that.
- Config: `/etc/modules.conf` = `options mt7915e wed_enable=1 npu_rx=0`; `/etc/uci-defaults/90-x3-wed` writes the same on old overlays (only modules.conf; reflash clears overlay; old overlay EEPROM/ko/wireless would shadow rootfs only if you keep the overlay, i.e. don't reflash).
- Effect (AP/bridge, tablet Xiaomi Pad 6S): upload 26-31 -> 316-458 Mbps local (`wed=1`: 316-381; `wed=0`: 343-458); down 477-555 (CPU1 ~92% single-core TX/bridge bottleneck; performance/RPS/160MHz no gain). WED/PPE offload only for routed flowtable; stock's ~900 down uses vendor `mt_whnat` L2 bridge offload; router mode not used per user. `wed=0+npu_rx=1` not tested; `npu_rx=0` with routed/PPE/HWNAT not verified.

## 3. 160 MHz
- `/etc/config/wireless` radio1: channel 36, htmode HE160 (CN: 23 dBm; DFS CAC 60 s at every cold boot/channel change -> 5G AP ready ~100-115 s after reboot; 2.4G/SSH earlier). **No OBSS 153->149 at 160MHz ch36** (observed ch36/center 5250); the 153->149 switch was seen earlier at ch153/80MHz (same 80 MHz block).
- Tablet negotiates 2401 Mbps HE160; `02:44…` is another unidentified HE160 client (2401.9 Mbps); the iPhone (`02:55`/.114) was **not re-tested under the 160 MHz AP** (no association in the current boot logs; only the M3b 80 MHz-period 1200.9 HE-MCS11 80 MHz association was seen). Do NOT claim iPhone is 80 MHz-only — its 160 MHz behaviour is unverified. 160 MHz gives no down gain for the tablet here (CPU bound).
