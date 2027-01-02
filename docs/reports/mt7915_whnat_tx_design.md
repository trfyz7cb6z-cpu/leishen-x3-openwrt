# mt7915 / MT7916 快速 TX 路径设计（whnat_tx + mac80211 旁路）—— AP 下行冲 900 的可行性评估

> 工作流：task-13（mt7915-fasttx）。只读分析（`m3-work/src/kernel-git`、`m3-work/src/mt76-master`），未改设备/未重编。
> 设备当前 = M3e（AP 桥接，`wed_enable=1 npu_rx=0`，5G ch36 HE160），实测下行 ~400–640Mbps；原厂 ~900 用闭源 `mt_whnat`+`mt7916_ap`。
> 关联报告：`ap_cpu_profile.md`（CPU 分解）、`wed_tx_analysis.md`（FOE 命中问题）、`whnat_vendor_analysis.md`（原厂机制）。

---

## 0. 结论（TL;DR）

1. **`mt7915_whnat_tx` 本身完全可写**（照 `mt7615_whnat_tx` 移植，~180–250 行 + 2 处注册），且 mt7915/mt7916 具备它依赖的全部硬件/固件能力：802.3→802.11 TX 头转换（`SUPPORTS_TX_ENCAP_OFFLOAD` + WTBL `hdr_trans`）、HW A-MSDU（`wcid->amsdu`）、TXD+TXP 布局与 mt7615 相同（`txwi_size = MT_TXD_SIZE + sizeof(mt76_connac_fw_txp)`）、txfree 已能回收（`mt76_connac2_txwi_free`→`mt76_connac_txp_skb_unmap_fw`）。
2. **但在当前内核里，AP 桥接场景下 `tx_fn` 永远收不到帧**：fork 的 whnat 框架只对 **被 nft flowtable 卸载的 L4（IPv4_HNAPT）流**生效，且被 `airoha_whnat_active()`（要求 `wed_users==0`，即 `wed_enable=0`）与 `airoha_ppe_foe_entry_prepare()` 里 `if (airoha_is(eth,7523) || … || type != IPv4_HNAPT) return -EOPNOTSUPP;` 双重关死；AP 桥接（L2）根本不产生这种 FOE 流 → `whnat_rx(bound=false)` 走回普通栈，`tx_direct=0`（与 M3d 上 `wed=0` 实测 `handed=0/fallback↑/tx_direct=0` 一致）。
3. **所以“只写 mt7915_whnat_tx”对 AP 下行零收益**。要它生效，必须同时解决两件更大的事：
   - **(A) EN7523 的硬件 FOE 命中问题**（`wed_tx_analysis.md` 的头号假设：绑到硬件 miss 上报的槽，而同一 MAC 对/流的上报槽不稳定或与 lookup 槽不一致；`TB_HASH_CFG=0x31003001`/`TB_CFG` hash mode 未验证）——**目前 L2B/L4 都是“绑了但不命中”**，这是所有 offload 路线的共同拦路石；
   - **(B) 给 AP 桥接造“WiFi 出口的 L2 whnat 流”**：EN7523 的 V2 `foe_entry_prepare` 需要支持 `PPE_PKT_TYPE_BRIDGE` + whnat egress（V1 有：`FE_PSE_PORT_CDM1` + `etype=WHNAT_ETYPE(0x5678)` + `vlan1=vif_idx` + `IB1_BIND_VLAN_TAG|VLAN_LAYER=1`），V2 需按 V2 的 IB1/IB2/L2 布局实现；再在 AP vif/STA 上线时或首包 CPU 命中时（L2 subflow 机制）把条目 commit 进硬件。
4. **建议顺序（成本从低到高）**：① 先做 30 分钟的 **P0 FOE 命中诊断**（打印 hw-reported hash、reason、`airoha_ppe_foe_get_entry_hash()` 软件 hash、`hwe->ib1`；A/B `TB_HASH_CFG`/hash mode；判“硬件到底能不能命中软件写的条目”）→ ② 若命中可修，**先在路由/NAT 模式用 L4 流验证 whnat 全链路**（打开 7523 的 whnat 分支 + 写 `mt7915_whnat_tx`；UDP `-R` 可直接量 whnat 直发吞吐与 CPU，无需 L2）→ ③ 再把 L2 whnat egress + AP 桥接接上。
5. **若 P0 证明 EN7523 硬件 FOE 就是不可命中**（驱动/寄存器层面无法修），则 fork 内**没有**任何能把 AP 桥接下行推到 900 的路：WED 路径依赖同一 FOE 命中；whnat 也依赖 FOE 命中；只剩“旁路 mac80211 的纯 CPU 快发”（见 §7 替代方案：需改 mac80211/加桥接钩子，收益上限 ~600–700，且没现成钩子）。此时 900 只能回原厂/换思路（如：mt76 原生 AP 的 TX 批处理优化，天花板仍 ~700）。

---

## 1. 现状：瓶颈在“发送侧单核”，不是空口/聚合

引用 `ap_cpu_profile.md`（15:20–15:35 实机取样，5G160 AP 桥接）：

| 项 | 数据 |
|---|---|
| 负载时 CPU | **CPU1 ≈94%**（sys 65 / softirq 25 / irq 2）；CPU0 ≈58%（sys 41 / irq 8 / user 7.6） |
| 负载归属 | CPU1 = RPS（`packet_steering` 设 `eth0 rx-* rps_cpus=2`）把 eth0 RX 协议栈处理拉过去 → **bridge + mac80211 TX + mt76 TX**；CPU0 = IRQ36/42 + QDMA RX NAPI + txfree（`napi/phy0-0`） |
| 本机发送（不经 eth/bridge/RPS） | X3 本机 iperf3 → 平板 **599–612Mbps，CPU1 同样接近满载** ⇒ “mac80211+mt76 TX+txfree”单链就值 ~600Mbps |
| 聚合 | A-MSDU 3 包为主、A-MPDU 2–19、BA miss 低、tx ring 未满 ⇒ 不是空口/重传/队列 |
| 路由模式（WED 卸载） | CPU ~45%；UDP `-R` 收 **691–697Mbps**（28% 丢包，发端 956M）；TCP 480–533 ⇒ 疑似还有一道 ~690 的墙（WED txfree/完成），但 AP 桥接先撞 CPU 墙 |

路径（`ap_cpu_profile.md` §逐帧）：
`IRQ36 → QDMA RX NAPI（CPU0，threaded）→ RPS→CPU1 → DSA tagger → br_handle_frame_finish → dev_queue_xmit(phy1-ap0) → ieee80211_subif_start_xmit/ieee80211_tx（mac80211，encap offload 快路径）→ mt7915_tx（main.c:947）→ mt76_tx（tx.c:363：入 wcid->tx_pending + 唤醒 tx_worker）→ mt76_tx_worker → mt76_txq_schedule/dequeue（AQL/airtime）→ __mt76_tx_queue_skb → mt76_dma_tx_queue_skb（dma.c:676：mt76_get_txwi + dma_map(txwi+skb) + mt7915_tx_prepare_skb 组 TXWI + mt76_dma_add_buf + kick）`；完成侧：`IRQ42 → mt7915 irq_tasklet → NAPI → mt76_dma_tx_cleanup` + `mt7915_mac_tx_free`（token → `mt76_connac2_txwi_free`）。

**每帧预算（估算）**：500Mbps@1500B ≈ 41.7k fps；CPU1 94% ⇒ ≈ **22µs/帧**（CPU1 侧）。本机发送 600Mbps（50k fps）CPU1 满载 ⇒ mac80211+mt76+tx_worker 这条链 ≈ **20µs/帧**。这就是“旁路 mac80211”能抠出来的空间上限。

---

## 2. 框架：fork 的 whnat（WiFi TX 直发）到底怎么工作

### 2.1 内核 API（`kernel-git/include/linux/soc/airoha/airoha_offload.h:400-408`）
```c
typedef unsigned int (*airoha_whnat_tx_fn)(struct net_device *dev,
                                           struct sk_buff_head *queue, void *priv);
int  airoha_whnat_register_tx(struct net_device *dev, airoha_whnat_tx_fn tx_fn, void *priv);
void airoha_whnat_unregister_tx(struct net_device *dev);
bool airoha_whnat_upstream_early(struct sk_buff *skb);   /* 上行（WiFi→LAN）用 */
```
实现：`airoha_ppe.c:4952`（`register_tx`：分配 vif 槽 idx，存 `tx_fn[idx]`/`tx_priv[idx]`；`AIROHA_WHNAT_VIFS=16`）；另有 netdev notifier（`NETDEV_UP` 自动把 AP/STA vif 注册进 `vifs[]`，`airoha_eth.h:1494-1497`）。

### 2.2 状态门控
- `airoha_whnat_active()`（`airoha_ppe.c:4825`）= `whnat_ppe && !atomic_read(&ppe->whnat.wed_users)`。
  `wed_users` 由 `airoha_wed.c:1343 airoha_whnat_wed_attach(hw->airoha)` 在 WED attach 时 +1（`wed_enable=1` 且 WED 起来就有用户）→ **`wed_enable=1`（M3e 现配）时 whnat 全程休眠**；要 whnat 必须 `wed_enable=0`（两者互斥，二选一）。
- `whnat_ppe` 在 `airoha_whnat_set_ppe()`（`airoha_ppe.c:5072`，probe 时）设置；boot 日志 `airoha_whnat_supported()` 决定是否启用。

### 2.3 下行（LAN→WiFi）数据流：为什么走不到 tx_fn
1. 只有 **L4（IPv4_HNAPT）FOE 流** 能带 whnat 出口：`airoha_ppe_foe_entry_prepare()` 的 V2 分支（`airoha_ppe.c:1984-2001`）：
   ```c
   if (airoha_whnat_active()) wifi_idx = airoha_whnat_vif_index(eth->ppe, netdev);
   if (wifi_idx >= 0) {
       if (airoha_is(eth, 7523) || data->vlan.num || data->pppoe.num ||
           type != PPE_PKT_TYPE_IPV4_HNAPT)
           return -EOPNOTSUPP;          /* EN7523 一律拒绝；只允许 IPv4_HNAPT */
       val = GENMASK(23, 12);           /* EN7580: 关 meter/account */
       wlan_etype = AIROHA_WHNAT_ETYPE; /* 0x5678 */
       hwe->ib1 |= FIELD_PREP(VPM,1) | FIELD_PREP(VLAN_LAYER,1);
       goto wlan_done;                  /* → l2->vlan1 = wifi_idx; l2->etype = 0x5678 */
   }
   ```
   （V1 分支 `:1833-1854` 更宽松：任意 type 除 IPv6_5T，`PSE_PORT=CDM1`，`vlan1=vif_idx`，`etype=WHNAT_ETYPE`，`VLAN_TAG|VLAN_LAYER=1`。）
2. 绑定后，PPE 把命中帧送到 CPU，RX 描述符 `reason = CRSN_22 (0x16, hit bind and force route to CPU)`；`airoha_qdma_rx_process()`（`airoha_eth.c:2632`）在 `airoha_whnat_active()` 时调 `airoha_whnat_rx(skb,napi,qdma_id,sport,reason,hash,batch)`（`airoha_ppe.c:5325`）：
   - `bound = (reason == CRSN_22)`；校验 `proto==0x8100 || etype==0x5678`；`idx = VLAN vid`；取 `vif = vifs[idx]`；去标签；**把 skb 挂到 `batch->queue[idx]`**（per-vif 批）。
3. 批满/收尾时 `airoha_whnat_batch_flush()`（`airoha_ppe.c:5268`）：若目标 vif **无 qdisc**（`dev->real_num_tx_queues` 全部 `qdisc->enqueue == NULL`）且无 `dev_nit` tap 且 `tx_fn[idx]` 非空 → `sent = tx_fn(dev, q, priv)`；`sent>0` 则 `tx_direct += sent`；**剩下的 skb 留在队列里** → `dev_queue_xmit(skb)`（走正常 mac80211/qdisc 路径）——**这就是“发不出去就自动退回正常路径”的兜底**。
4. 因此：**AP 桥接（L2）没有 L4 flowtable 流 ⇒ 没有带 whnat 出口的 BIND 条目 ⇒ `reason != CRSN_22` ⇒ `bound=false` ⇒ 帧回到普通栈（`napi_gro_receive`）⇒ `tx_fn` 永不被调**。M3d 上 `wed=0` 实测：`whnat active=1, wed_users=0` 但 `handed=0、fallback↑、tx_direct=0`（`/sys/kernel/debug/ppe/whnat` 计数）。

### 2.4 上行（WiFi→LAN）的 `upstream_early`
`mac80211.c:1577`（`mt76_rx_complete` 把 WiFi RX 的 802.3 帧交给栈之前）：
```c
if (!mtk_wed_device_active(&dev->mmio.wed) && airoha_whnat_upstream_early(skb)) continue;
```
`airoha_whnat_upstream_early()`（`airoha_ppe.c:5105`）：要求 `skb->dev` 是已注册 vif、`ETH_P_IP`、非 GSO、非 VLAN 已标、mac_header 已设且 `skb->data - mac_header == ETH_HLEN`、单播；`offload_setup_done` 为真；linearize；**push ETH_HLEN+VLAN_HLEN，写 802.1Q tag（vid=vif_idx）**；`skb->dev=NULL`；`airoha_whnat_qdma_xmit(qdma, skb)`（`airoha_eth.c:1925`：LAN QDMA ch7 → `FE_PSE_PORT_PPE1`，`ws=0`）把帧塞回 PPE；`handed++`。PPE 查表 miss → 帧带 tag 回到 CPU LAN RX → `whnat_rx(bound=false)` 分支去掉 tag、`eth_type_trans`、`check_skb`（learn）→ `napi_gro_receive`；同时 `airoha_ppe_foe_insert_entry` 用 pending 流把上行流 commit 到硬件；之后上行帧由 PPE 直接送 GDM，**不再来 CPU**。
→ 这一半只对“有 pending 流的 L4 上行”有意义；AP 桥接同样没有，所以 `wed=0` 时它只增加一次 QBMA 往返（`fallback↑`）。

---

## 3. 模板：`mt7615_whnat_tx` 逐帧解剖（`mt76-master/mt7615/mac.c:1545-1703`）

注册点：`mt7615/main.c:250-257`（`add_interface` 成功后：`is_mt7615 && mt76_is_mmio && !mtk_wed_device_active(&dev->mt76.mmio.wed) && vif->type == AP` → `airoha_whnat_register_tx(wdev->netdev, mt7615_whnat_tx, vif)`；`remove_interface` 里 `unregister`），`priv = vif`。

逐帧流程（全部在 `q->lock` + `rcu_read_lock` 内，先 `mt76_connac_pm_ref` 若 PS 开启）：
1. `skb = __skb_dequeue(queue)`；校验：`len >= ETH_HLEN`、**linear**、非组播、ethertype 非 PAE/PREAUTH（否则 `defer`）。
2. `sta = ieee80211_find_sta(vif, skb->data /* DA */)`；连续同 DA 用 `last_sta` 缓存（批量里同客户端连续时省一次哈希查找）。
3. `msta = (struct mt7615_sta *)sta->drv_priv; wcid = &msta->wcid;` 校验：`wcid->sta`、非 `MT_WCID_FLAG_PS`、非 `4ADDR`、**`MT_WCID_FLAG_HDR_TRANS`**（固件做 802.3→802.11 头转换）。
4. `has_key = wcid->hw_key_idx != (u8)-1; if (mvif->mt76.cipher && !has_key) defer;`（密钥由 WTBL 硬件加密）。
5. `tid = sta->wme ? (skb->priority & 0xf) : 0;`；**BA 检查**：`sta->wme && !test_bit(tid, &wcid->ampdu_state)` → defer（让 mac80211 先把 A-MPDU 会话建起来；之后固件才能聚合）。
6. ring 空间检查 `q->queued + 1 >= q->ndesc - 1` → defer。
7. `t = mt76_get_txwi(mdev); id = mt76_token_get(mdev, &t);`（token 进 `dev->token` idr）；`dma_map_single(skb->data, skb->len)`；`t->phy_idx/qid=MT_TXQ_BE/skb=skb/direct=true`。
8. **手搓 TXWI**（mt7615 的 TXD 8 dword）：`TXD0 = TX_BYTES(len+32) | P_IDX_LMAC | Q_IDX(wmm*max+wmm_map)`；`TXD1 = LONG_FORMAT | WLAN_IDX(wcid->idx) | HDR_FORMAT=802_3 | HDR_INFO(bit4 if ethertype>=0x600) | TID | PKT_FMT=CT | OWN_MAC(omac)`；`TXD2 = FRAME_TYPE data | SUB_TYPE(wme?QOS_DATA:0) [+BA_DISABLE if !wme]`；`TXD3 = REM_TX_COUNT(msta->rate_count?:8) [| PROTECT_FRAME if has_key]`；`TXD4=0; TXD5=(!SUPPORTS_PS ? SW_POWER_MGMT : 0); TXD6=0; TXD7 = TYPE|SUBTYPE|SPE_IDX(0x18)`。
9. `txp = (fw_txp*)(txwi+32)`：`buf[0]=addr, len[0]=len, nbuf=1, flags=APPLY_TXD [| NONE_CIPHER_FRAME if !has_key], bss_idx=mvif->mt76.idx, token=id, rept_wds_wcid=0xff`。
10. `buf[0]={t->dma_addr, TXD_SIZE+sizeof(txp), skip_unmap}`；`buf[1]={addr, min(len, MT_CT_PARSE_LEN), skip_unmap}`；`mt76_dma_add_tx_buf(mdev, q, buf, MT_CT_DMA_BUF_NUM=2, t)`；`sent++`。
11. 队列尾：`if (sent) mt76_queue_kick(dev, q)`；`skb_queue_splice_tail(&fallback, queue)`（剩下的帧还给调用者走正常路径）。
12. 完成后：`mt7615_mac_tx_free` → `mt76_token_put(token)` → `mt7615_txwi_free` → `mt76_connac_txp_skb_unmap_fw`（按 txp->buf/len 反 unmap）+ `dev_kfree_skb`/`napi_consume_skb` + `mt76_put_txwi`。

**它省掉的**：`ieee80211_subif_start_xmit/ieee80211_tx`（mac80211 的 sta 查找/密钥选择/速率控制/TX 状态/分片）、`dev_queue_xmit`+qdisc、`mt7915_tx → mt76_tx`（入 `wcid->tx_pending`+唤醒 worker）、`mt76_tx_worker`/`mt76_txq_schedule/dequeue`（AQL 记账、airtime DRR、`ieee80211_tx_dequeue`）、`mt76_tx_status_skb_add`（本来也是快退，代价小）、`skb_cow_head`/`skb_walk_frags`（`mt76_dma_tx_queue_skb` 的通用路径）——**仍然保留**：`ieee80211_find_sta`（哈希）、token idr、`dma_map_single`、TXWI 构造（8 dword + txp）、`mt76_dma_add_buf`、kick，以及完成侧 txfree（不变）。**估计**：比正常路径省 30–60% 的发送侧 CPU（即 ~6–12µs/帧），若 whip 后每帧 ~8–10µs，单核可支撑 1.0–1.3Gbps 的帧率——**有物理可能摸到 900（前提是空口/对方跟得上）**；但这是估计，需实测（§8）。

---

## 4. 目标设计：`mt7915_whnat_tx`

### 4.1 注册/注销（`mt7915/main.c`，照 mt7615）
```c
/* add_interface(): 成功路径末尾（mutex_unlock 之后、return 0 之前） */
if (mt76_is_mmio(&dev->mt76) &&
    (is_mt7915(&dev->mt76) || is_mt7916(&dev->mt76)) &&
    !mtk_wed_device_active(&dev->mt76.mmio.wed) &&
    vif->type == NL80211_IFTYPE_AP) {
        struct wireless_dev *wdev = ieee80211_vif_to_wdev(vif);
        if (wdev && wdev->netdev)
                airoha_whnat_register_tx(wdev->netdev, mt7915_whnat_tx, vif);
}
/* remove_interface(): 开头（照 mt7615:263-269） */
if (mt76_is_mmio(&dev->mt76) && (is_mt7915(&dev->mt76) || is_mt7916(&dev->mt76))) {
        struct wireless_dev *wdev = ieee80211_vif_to_wdev(vif);
        if (wdev && wdev->netdev)
                airoha_whnat_unregister_tx(wdev->netdev);
}
```
（注意：驱动只有 mt7915/mt7916 两芯片，`mt76_chip` 0x7915/0x7906；也可只判 `mt76_is_mmio`。设备是 MT7916 → `is_mt7916`。）
导出：`mt7915_whnat_tx` 放进 `mt7915/mt7915.h` 声明即可（同文件调用，无需 EXPORT）。

### 4.2 `mt7915_whnat_tx` 伪代码（函数级）
```c
unsigned int mt7915_whnat_tx(struct net_device *netdev,
                             struct sk_buff_head *queue, void *priv)
{
        struct ieee80211_vif *vif = priv;
        struct mt7915_vif *mvif = (struct mt7915_vif *)vif->drv_priv;
        struct mt7915_phy *phy = mvif->phy;
        struct mt76_phy *mphy = phy->mt76;
        struct mt76_dev *mdev = &phy->dev->mt76;
        struct mt76_queue *q = mphy->q_tx[MT_TXQ_BE];
        struct ieee80211_sta *last_sta = NULL;
        u8 last_da[ETH_ALEN];
        struct sk_buff_head fallback;
        unsigned int sent = 0;
        struct sk_buff *skb;

        if (!q || !mt76_is_mmio(mdev) || mtk_wed_device_active(&mdev->mmio.wed) ||
            vif->type != NL80211_IFTYPE_AP ||
            test_bit(MT76_RESET, &mphy->state) ||
            test_bit(MT76_MCU_RESET, &mdev->phy.state))
                return 0;
        /* 可选：PM 引用（mt7915 的 PS 机制；AP 模式一般关闭，参照 mt7615 的 connac_pm_ref） */

        __skb_queue_head_init(&fallback);
        rcu_read_lock();
        spin_lock_bh(&q->lock);
        while ((skb = __skb_dequeue(queue))) {
                struct mt76_txwi_cache *t;
                struct mt76_connac_fw_txp *txp;
                struct mt76_vif_link *mv = &mvif->mt76;
                struct ieee80211_sta *sta;
                struct mt7915_sta *msta;
                struct mt76_wcid *wcid;
                struct mt76_queue_buf buf[MT_CT_DMA_BUF_NUM] = {};
                __le32 *txwi;
                dma_addr_t addr; int id; u16 ethertype; u8 tid; bool has_key;
                struct ieee80211_tx_info *info = IEEE80211_SKB_CB(skb);

                if (unlikely(skb->len < ETH_HLEN || skb_is_nonlinear(skb))) goto defer;
                if (unlikely(is_multicast_ether_addr(skb->data))) goto defer;
                ethertype = get_unaligned_be16(&skb->data[12]);
                if (unlikely(ethertype == ETH_P_PAE || ethertype == ETH_P_PREAUTH)) goto defer;

                if (last_sta && ether_addr_equal(skb->data, last_da))
                        sta = last_sta;
                else {
                        sta = ieee80211_find_sta(vif, skb->data);
                        if (!sta) goto defer;
                        ether_addr_copy(last_da, skb->data); last_sta = sta;
                }
                msta = (struct mt7915_sta *)sta->drv_priv; wcid = &msta->wcid;
                if (unlikely(!wcid->sta ||
                             test_bit(MT_WCID_FLAG_PS, &wcid->flags) ||
                             test_bit(MT_WCID_FLAG_4ADDR, &wcid->flags) ||
                             !test_bit(MT_WCID_FLAG_HDR_TRANS, &wcid->flags)))
                        goto defer;
                has_key = wcid->hw_key_idx != (u8)-1;
                if (unlikely(mv->cipher && !has_key)) goto defer;
                tid = sta->wme ? (skb->priority & IEEE80211_QOS_CTL_TID_MASK) : 0;
                if (unlikely(sta->wme && !test_bit(tid, &wcid->ampdu_state))) goto defer;
                if (unlikely(q->queued + 1 >= q->ndesc - 1)) goto defer;

                t = mt76_get_txwi(mdev); if (unlikely(!t)) goto defer;
                id = mt76_token_get(mdev, &t);
                if (unlikely(id < 0)) { mt76_put_txwi(mdev, t); goto defer; }
                addr = dma_map_single(mdev->dma_dev, skb->data, skb->len, DMA_TO_DEVICE);
                if (unlikely(dma_mapping_error(mdev->dma_dev, addr))) {
                        mt76_token_put(mdev, id); mt76_put_txwi(mdev, t); goto defer;
                }

                /* --- 关键：用 mt7915 自己的 802.3 TXWI 构造器 --- */
                memset(info, 0, sizeof(*info));               /* skb 来自 PPE，CB 是脏的/清零的 */
                info->control.vif = vif;
                info->flags |= IEEE80211_TX_CTL_HW_80211_ENCAP; /* is_8023 → write_txwi_8023 */
                info->hw_queue = FIELD_PREP(MT_TX_HW_QUEUE_PHY, mphy->band_idx);
                skb_set_queue_mapping(skb, MT_TXQ_BE);       /* q_idx 用 wmm_idx+AC_BE */
                /* key 只用于 txwi[3] 的 PROTECT_FRAME 位（8023 分支不解引用 key） */
                mt7915_mac_write_txwi(mdev, (__le32 *)mt76_get_txwi_ptr(mdev, t), skb,
                                      wcid, MT_PACKET_ID_NO_SKB,
                                      has_key ? (struct ieee80211_key_conf *)wcid : NULL,
                                      MT_TXQ_BE, 0);
                txwi = (__le32 *)mt76_get_txwi_ptr(mdev, t);
                txp = (struct mt76_connac_fw_txp *)(txwi + MT_TXD_SIZE);
                memset(txp, 0, sizeof(*txp));
                txp->buf[0] = cpu_to_le32(addr);
                txp->len[0] = cpu_to_le16(skb->len);
                txp->nbuf = 1;
                txp->flags = cpu_to_le16(MT_CT_INFO_APPLY_TXD |
                                         (has_key ? 0 : MT_CT_INFO_NONE_CIPHER_FRAME));
                txp->bss_idx = mv->idx;
                txp->token = cpu_to_le16(id);
                txp->rept_wds_wcid = cpu_to_le16(0x3ff);       /* 同 mt7915_tx_prepare_skb */
                t->phy_idx = mphy->band_idx; t->qid = MT_TXQ_BE; t->skb = skb; t->direct = true;

                buf[0].addr = t->dma_addr;
                buf[0].len = MT_TXD_SIZE + sizeof(*txp);
                buf[0].skip_unmap = true;
                buf[1].addr = addr;
                buf[1].len = min_t(u16, skb->len, MT_CT_PARSE_LEN);
                buf[1].skip_unmap = true;
                mt76_dma_add_tx_buf(mdev, q, buf, MT_CT_DMA_BUF_NUM, t);
                sent++;
                continue;
defer:
                __skb_queue_tail(&fallback, skb);
        }
        if (sent) mt76_queue_kick(mdev, q);
        spin_unlock_bh(&q->lock);
        rcu_read_unlock();
        skb_queue_splice_tail(&fallback, queue);
        return sent;
}
```
要点/与 mt7615 的差异（都是 mt7915 特有）：
- **不再手搓 TXD**：mt7915 的 TXD 字段（TXD5 PID/`MT_TXD5_TX_STATUS_HOST`、TXD7 `HW_AMSDU`、`SPE_IDX`、`TGID`、`HDR_INFO`、`BA_DISABLE` 由 wme 决定）全部交给 `mt7915_mac_write_txwi()`→`mt76_connac2_mac_write_txwi()` 的 `is_8023` 分支；`is_8023` 由 `info->flags & IEEE80211_TX_CTL_HW_80211_ENCAP` 触发，所以必须在调用前设好 `info->flags/control.vif/hw_queue`。
- **`pid = MT_PACKET_ID_NO_SKB(1)`**：`< MT_PACKET_ID_FIRST(3)` → 不打 `TX_STATUS_HOST`、**保持 `amsdu_en = wcid->amsdu`**（mt7915 的 sta_add 在 `mcu.c:1046` 把 `wcid->amsdu=true`，走 HW A-MSDU）→ 与正常路径一致，固件仍做 A-MSDU/A-MPDU。同时无需 `mt76_tx_status_skb_add`（无 per-skb 状态记账）。
- **key**：`mt7915_mac_write_txwi(..., key, ...)` 在 8023 分支只用 `if (key) txwi[3] |= PROTECT_FRAME`（密钥本体在 WTBL，由 `mt7915_mac_set_key`→mcu 下发；`wcid->hw_key_idx` 由 `mt7915_set_key` 维护，`main.c:378`）。传非空哨兵即可（更干净：给 `mt76_connac2_mac_write_txwi` 加个 `bool protect` 或直接把 `key` 当布尔用——1 行改动）。
- **txfree**：不用改。`mt7915_mac_tx_free`→`mt76_token_release`→`mt76_connac2_txwi_free`→`mt76_connac_txp_skb_unmap_fw`（`nbuf=1`，按 txp->buf[0]/len[0] 反 unmap）→`__mt76_tx_complete_skb`+`mt76_put_txwi`。`t->direct=true` 仅作标记（当前代码不依赖，但保留以便审计/统计）。
- **ring**：`mphy->q_tx[MT_TXQ_BE]`（mt7915/dma.c `mt7915_init_tx_queues(&dev->phy, …, MT_TXQ_BE? )` 实测已有；若担心，可运行时看 `/sys/kernel/debug/ieee80211/phyX/mt76/xmit-queues` 的 `queued/head/tail` 验证）。
- **A-MSDU/BA**：`wcid->amsdu` + `wcid->ampdu_state` 检查（与 mt7615 同，防固件在 BA 会话建立前聚合失败）；AP 下客户端设 `sta->wme` 后 `tid` 取 QoS 优先级；`skb->priority` 来自 PPE 批（`whnat_rx` 去 tag 后为 0 → tid 0；可接受，所有数据落 BE）。

### 4.3 需要的 mt76 改动清单
| # | 文件 | 改动 |
|---|---|---|
| 1 | `mt7915/main.c` | `mt7915_add_interface`/`mt7915_remove_interface` 注册/注销（§4.1） |
| 2 | `mt7915/mac.c` | 新增 `mt7915_whnat_tx()`（§4.2）；`mt7915/mt7915.h` 声明 |
| 3 | `mt76_connac_mac.c`（可选） | `mt76_connac2_mac_write_txwi()` 增 `bool protect` 或允许 key 当布尔（避免哨兵指针） |
| 4 | 无 | `mt76_dma_add_tx_buf`、`mt76_get_txwi`、`mt76_token_get/put`、`mt76_connac_txp_skb_unmap` 均已 export（`mt76.mod.c` 可见） |
| 5 | 配置 | `wed_enable=0`（否则 `airoha_whnat_active()==false` 且 WED 抢占） |

### 4.4 需要的内核改动（关键，且不在 mt76）
| 阶段 | 文件/位置 | 改动 | 风险 |
|---|---|---|---|
| K1（路由/L4 验证用） | `airoha_ppe.c:1988` | 把 `if (airoha_is(eth, 7523) \|\| …)` 的 7523 去掉；给 V2 配好 whnat 出口（V2 的 `val`/qdata/IB1 字段；V1 用 `PSE_PORT=CDM1`+`VLAN_TAG\|VLAN_LAYER=1`+`etype=0x5678`+`vlan1=idx`；V2 需对照 `AIROHA_FOE_IB2_PSE_PORT`/`IB1_BIND_VLAN_*` 逐位实现，**先决条件：确认 V2 命中**） | 中：V2 编码未验证，可能写错导致丢包/不命中 |
| K2（AP 桥接 L2） | `airoha_ppe.c:1984` 分支加 `PPE_PKT_TYPE_BRIDGE` 允许；`airoha_ppe_foe_entry_prepare` 的 BRIDGE 路径 | 允许 L2 桥接流带 whnat 出口（etype=0x5678, vlan1=vif_idx, PSE_PORT=CDM1/V2 等价）；并**创建**这类流（AP vif+STA up 时或首包 UNHIT 时 commit 到硬件，接线 `airoha_ppe_foe_commit_subflow_entry` 的 L2 subflow 机制，需把 subflow 的 `e->data` 换成带 whnat egress 的 prepared 条目） | **高**：依赖下面 P0 命中问题；且 L2 流 key 是 (dst,src) MAC 对，每个 LAN 源一个流，learn 逻辑要验证 |
| P0（先做） | `airoha_ppe.c` `foe_insert_entry`/`check_skb_gem` | 打点：hw-reported hash、reason、`airoha_ppe_foe_get_entry_hash(&e->data)`、`hwe->ib1`；A/B `TB_HASH_CFG`（0x31003001 vs 0xE0F0C000）与 `TB_CFG` hash mode 位（`HASH_MODE=3` 等）；判 EN7523 是否**能**命中软件写的条目 | 低（诊断） |

---

## 5. 为什么“只写 mt7915_whnat_tx”现在没用（三堵墙，按顺序）

1. **门控**：`wed_enable=1` → `wed_users>0` → `airoha_whnat_active()==false` → 内核各处 whnat 分支全关；改成 `wed_enable=0` 才会激活（M3d 上已验证 `active=1`），但此时 WED 能力（若它本来可用）也关掉——两者在当前代码是互斥的。
2. **FOE 白名单**：EN7523 被 `foe_entry_prepare` 显式 `return -EOPNOTSUPP`（`:1988`），且只收 `IPv4_HNAPT`；AP 桥接 L2 根本不在其中。没有 BIND 流 ⇒ 没有 CRSN_22 ⇒ `tx_fn` 收不到帧。
3. **命中问题**：即使按 K1/K2 放开，EN7523 上“软件 commit 的 BIND 条目能不能被硬件命中”目前答案是否定的（L2B/L4 都实测“绑了不命中”；`wed_tx_analysis.md` 根因假设=绑到不稳定的 miss 槽 / hash 配置未验证）。**这是所有 offload 路线的共同前提**；不先解决，WED/whnat 都没法生效。

---

## 6. 风险清单（写 whnat_tx 时）

| 风险 | 说明 / 缓解 |
|---|---|
| 加密（CCMP/TKIP） | 只设 `TXD3 PROTECT_FRAME` + 依赖 WTBL key；需实测 psk2 客户端（4 路握手后）能否正常收发；不匹配时 `defer`（`has_key` 假 & `mv->cipher` 真）→ 退回 mac80211 路径，安全但无收益 |
| A-MSDU / BA | 依赖 `wcid->amsdu`（mt7915 已设）与 `wcid->ampdu_state`；客户端没建 BA 前 defer；需实测聚合率（`tx_stats`）与吞吐 |
| 速率控制 | mt7915 数据帧走固件 rate（`MT_WCID_TX_INFO_SET`），与正常路径一致；无 host 速率控制丢失 |
| PS（省电） | `MT_WCID_FLAG_PS` → defer；AP 的 PS 站会回退正常路径（安全） |
| 4ADDR/WDS | `MT_WCID_FLAG_4ADDR` → defer |
| 管理/组播/PAE | 直接 defer（回正常路径） |
| skb 非线/共享 | `skb_is_nonlinear` → defer；批内帧来自 PPE（线性、独占）一般满足 |
| TX 状态/统计 | pid=NO_SKB → 无 TXS；`wcid->stats` 不更新（fw 仍会走 txfree 统计 retries? `mt7915_mac_tx_free` 里 `!mtk_wed_device_active && wcid` 分支会计 retries/failed；温和影响） |
| 队列满/复位 | `q->queued` 检查 + `MT76_RESET/MCU_RESET` 早退；defer 回正常路径 |
| 并发 | 与 `mt76_tx_worker`/`mt76_dma_tx_queue_skb` 共用同一 `q` → `spin_lock_bh(&q->lock)`（同 mt7615）；`txfree` 在 NAPI，token idr 有锁 |
| 队列无 qdisc 前提 | `airoha_whnat_batch_flush` 只在 vif **无 qdisc** 且无 `dev_nit` 时调 `tx_fn`；装了 SQM/fq_codel 会退回 `dev_queue_xmit`（功能安全，无加速） |
| 生命周期 | `tx_fn` 在 `remove_interface` 前 unregister（`synchronize_net` in `whnat_unregister_tx`）；`priv=vif` 在 iface 移除前有效 |

---

## 7. 被否掉/不值得的替代方案

- **复用 NPU TX（`mt76_npu_dma_add_buf`/`NPU_TX_DMA_DESC`）**：`mt76_npu_device_active()` = `mt76_is_mmio && dev->mmio.npu`；`mmio.npu` 只在 `mt76_npu_init()`（`npu.c:440/484`）赋值，而 **mt7915 驱动从不调 `mt76_npu_init`**（`mt7915/pci.c`/`mmio.c` 无 npu 初始化；只有 mt7996 系列调）。MT7916 的 NPU 是 mt76 里另一套私有 RX 逻辑（`npu.c:122/373` 的 `mt7915_npu_*`），且只做 RX（`npu_rx` 参数门控），无 TX offload 路径。→ 无现成 NPU TX 可复用。
- **`mt76_dma_tx_queue_skb_raw`**：只用于 MCU 队列（`mt76x02_mcu.c`、mt7915 的 MCU/固件命令），不构 TXD/TXP、不分配 token、不面向 station 数据；不能拿来做 AP 数据直发。
- **绕过 mac80211 但不经 PPE 的“桥接直发”**：`ndo_start_xmit` 属于 mac80211（`ieee80211_subif_start_xmit`），mt76 没有 AP vif 的 ndo 可挂；要旁路就得改 mac80211/桥接加钩子（核心改动、上游不可接受、审计风险大），且**不解决“多一次内存拷贝/PCIe 描述符”的根本成本**，上限估计仍在 600–700。→ 不如 whnat（框架现成、有 `tx_fn` 钩子、能批处理 + 回退）。

---

## 8. 可行性判断与预期收益

| 路线 | 依赖 | 预期下行上限 | 可行性 |
|---|---|---|---|
| 只加 `mt7915_whnat_tx`（不开内核/不改 FOE） | — | **0 收益**（tx_fn 永不调用） | 一定能写，但没用 |
| whnat L4（路由模式）：K1 + `mt7915_whnat_tx` + `wed_enable=0` | **P0 命中可修** | 路由下行：把“CPU 正常路径 ~500–690”换成“PPE 直发 + whnat 批 TX”，CPU 应显著降（目标：UDP 700→800+、TCP 480→700+） | 中（K1 V2 编码要试） |
| whnat L2（AP 桥接，用户场景）：K2 + `mt7915_whnat_tx` + P0 | P0 命中可修 + K2 新写 | 理论上 AP 下行 900 有可能（PPE 判断 + whnat 批 TX 绕过 bridge/mac80211）；实际还要过空口/对端（本机发送 ~600 是 CPU 限，不是空口限） | 中偏低（K2 工作量大、L2 subflow/learn 机制复杂） |
| 完全不写 whnat，只做 CPU 调优（RPS/合并/线程） | 无 | ~600–700（`ap_cpu_profile.md` 结论） | 高（已做 RX 合并；余见该报告） |

**要验证“whnat 直发能到多少”，最小实验（不需要 L2，不需要 WED）**：
1. 改 `wed_enable=0`（已有模块参数；M3d/M3c 验证过能起 AP）。
2. 内核 K1：放开 EN7523 的 whnat L4 分支（先不管 L2）。
3. mt76：加 `mt7915_whnat_tx` + 注册。
4. **路由模式**（`x3-mode router`）下发 nft flowtable（默认 fw4 已开 `flow_offloading`/`_hw`），跑 `iperf3 -U -b 1000M -R`（UDP 无 ACK，排反向路径）与 TCP `-R`；看 `debugfs/ppe/whnat` 的 `downstream/tx_direct/fallback` 计数、`ppe/bind`、CPU、吞吐。
   - 判据：`tx_direct` 明显 >0 且占比高 ⇒ whnat 链通了；否则看 `fallback`（无 qdisc 前提/绑定/命中）定位。
   - 基线（M3d/M3e 路由模式实测）：UDP `-R` 收 691–697（28% 丢包）、TCP 480–533、CPU ~45–90%。
5. 若路由模式 whnat 有效（比如 UDP→800+、CPU 大降），再做 K2（L2 桥接 + AP 子流）并回 AP 模式测。

**P0（先做，~30 分钟的决胜实验）**：不开 whnat、不改 WED，只在 `airoha_ppe.c` 加诊断（rate-limited 打印）：
- `airoha_ppe_foe_insert_entry`（L2/L4 命中时）：`sw_idx`（hw 上报槽）、`reason`、`hwe->ib1`、`airoha_ppe_foe_get_entry_hash(ppe, &e->data)`（软件 hash 槽）、`ai`/`ea` 前 12 字节；
- 连续两次 miss 的 hw 上报 hash 是否相同；与软件 hash 是否相等；
- 若不等：把 commit 的落点从 hw 上报槽改成“软件 hash 槽”（`sw_to_hw_idx`），看是否开始命中（`/sys/kernel/debug/ppe/bind` 不再涨、CPU 降、吞吐变）；
- 同时 A/B `TB_CFG`/`TB_HASH_CFG` hash 配置（抄 fork 的通用值 0xE0F0C000 / `HASH_MODE=3`）。
→ 这一步的结论决定后面所有事；**建议排在写 mt7915_whnat_tx 之前**（否则可能白写）。

---

## 9. 排序后的下一步（建议）

1. **P0 诊断（先做）**：EN7523 FOE 命中根因（hash 槽/hash 配置）→ 决定一切 offload 路线是否还有戏。产出：`reports/foe_hit_diag.md` +（若可修）1 个内核 patch。
2. **P0 通过后，二选一先做便宜的那个**：
   a. **K1 + `mt7915_whnat_tx`（路由模式验证）**——约 1 天工作量：driver ~200 行 + 内核 10–20 行 + `wed_enable=0`；能直接量出 whnat 直发的 CPU/吞吐。若路由模式 whnat 能把 CPU 压到 20% 以下、UDP 800+，则 AP L2 值得投入。
   b. 若 P0 显示“硬件命中可修但 L4 whnat 编码（V2）复杂”，可先做纯 CPU 侧的 TX 批处理优化（mt76 `mt76_tx_worker` 批量、txfree 批量），拿 600→700 的稳妥收益。
3. **K2（AP 桥接 L2 whnat）**：仅当 2a 成功再做（工作量大：V2 FOE L2 whnat 字段 + L2 流创建/learn + subflow commit 改造）。
4. 同步产出：`mt7915_whnat_tx` 的审核清单（加密/PS/BA/4ADDR/defer 路径、reset 竞态、token 泄漏压测）。

---

## 10. 代码地图（file:line）

**内核（`m3-work/src/kernel-git/drivers/net/ethernet/airoha/`）**
- `airoha_ppe.c:4825` `airoha_whnat_active()`；`:4860/4870` `whnat_wed_attach/detach`；`:4952` `register_tx`；`:4977` `unregister_tx`；`:5105` `upstream_early`；`:5325` `airoha_whnat_rx`；`:5268` `batch_flush`；`:5236` `batch_init`；`:5182` `airoha_whnat_qdma_xmit` 调用点；`:1984-2005` V2 whnat egress（7523 被拒）；`:1833-1854` V1 whnat egress；`:2135-2151` `l2->vlan1 = wifi_idx; l2->etype = wlan_etype`；`:2845` subflow commit；`:3513` `foe_insert_entry`（L2/L4 绑定）；`:3440` `find_pending_flow_by_skb`；`:4220-4260` `foe_get_entry_hash`（L2/L4 hash 公式；7523：`hash &= 0x3fff; += 512`）
- `airoha_eth.c:1925` `airoha_whnat_qdma_xmit`；`:2632` RX 里调 `whnat_rx`；`:2705` 收尾 flush；`:636-687` RX coalescing；`:130` threaded NAPI
- `airoha_eth.h:1446-1450` `WHNAT_VIFS=16 / ETYPE=0x5678 / RX_HEADROOM=64`；`:1494-1497` `whnat` 状态；`:272` `CRSN_22=0x16`
- `include/linux/soc/airoha/airoha_offload.h:400-408` tx_fn 与 API
- `airoha_ppe_debugfs.c:554-563` `/sys/kernel/debug/ppe/whnat` 计数（`active/wed_users/handed/returned/downstream/tx_direct/fallback`）

**mt76（`m3-work/src/mt76-master/`）**
- `mt7615/mac.c:1545-1703` `mt7615_whnat_tx`（模板）；`mt7615/main.c:250-257` 注册；`:263-269` 注销
- `mt7915/main.c:204-297` `add_interface`；`:299` `remove_interface`；`:947-971` `mt7915_tx`
- `mt7915/mac.c:729-808` `mt7915_tx_prepare_skb`（token/`mt76_token_consume`/`mt76_tx_status_skb_add`/TXWI+txp）；`:711-727` `mt7915_mac_write_txwi`；`:810-831` `mt7915_wed_init_buf`（WED token 模板，证明 802.3 TXD 模板可行）；`:868-955` `mt7915_mac_tx_free`
- `mt76_connac_mac.c:504-620` `mt76_connac2_mac_write_txwi`（`is_8023`/`pid`/`amsdu_en`/`key`）；`:370-410` `mt76_connac2_mac_write_txwi_8023`；`:248-260` `txp_skb_unmap`；`:1180-1210` `mt76_connac2_txwi_free`
- `mt7915/mcu.c:1043-1046` `wcid->amsdu = true`（HW A-MSDU）
- `mt7915/main.c:378` `wcid->hw_key_idx`（set_key）；`:1413` `HDR_TRANS` 置位
- `tx.c:363-402` `mt76_tx`；`:405-418` `mt76_txq_dequeue`；`:598-707` `mt76_txq_schedule_list`；`:980-1008` `mt76_token_consume`；`mt76.h:2118-2150` `mt76_token_get/put`
- `dma.c:676-790` `mt76_dma_tx_queue_skb`；`:392-398` `mt76_dma_add_tx_buf`；`:51-92` `mt76_get_txwi`；`:643-668` `mt76_dma_tx_queue_skb_raw`（仅 MCU 用）
- `npu.c:440-501` `mt76_npu_init`/`mmio.npu`（mt7915 不调用）；`mac80211.c:1577` `upstream_early` 调用点
- `mt7915/init.c:451` `SUPPORTS_TX_ENCAP_OFFLOAD`；`mmio.c:921-930` `txwi_size/tx_prepare_skb`

---

## 11. 一句话回答“mt7915_whnat_tx 能否把 AP 下行推到 900”

**能写、也确实能省掉 mac80211/队列这层 CPU（估计每帧 ~20µs → ~8–10µs），但在当前 fork 内核里它在 AP 桥接场景根本不会被调用**：whnat 只服务“nft flowtable 卸载的 L4 流 + `wed_enable=0` + EN7523 未放开”，而 AP 桥接是 L2、且 EN7523 的 FOE 命中本身未解决。**先做 P0（EN7523 FOE 命中诊断）**；命中能修，就按“路由模式 L4 whnat 验证 → AP 桥接 L2 whnat”两步走；命中修不了，则 900 在 fork 内无解（只能 CPU 优化到 ~600–700，或回原厂）。
