---
type: paper
title: "REFlash：通过跨层写均衡降低闪存分层存储的总耐久成本"
full_title: "REFlash: Reducing Total Endurance Cost in Flash-Based Tiering via Cross-Tier Write Balancing"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857073.pdf]]"
source_md: "[[3828523.3857073.md]]"
tags: [flash-tiering, qlc-ssd, fdp, write-amplification, endurance, garbage-collection, storage]
updated: 2026-11-29
---

# REFlash：通过跨层写均衡降低闪存分层存储的总耐久成本

> **原题**：REFlash: Reducing Total Endurance Cost in Flash-Based Tiering via Cross-Tier Write Balancing

## 核心问题与洞察

QLC NAND SSD 具备高存储密度与低每字节成本，但写入寿命极为有限（商业 QLC SSD 通常为 0.1–0.3 DWPD，而 TLC 为 1–3 DWPD、SLC 可达 100 DWPD；即使集成少量内部 SLC 区域，QLC 整盘 DWPD 仍仅为 TLC 的 1/3 到 1/30，§2.1）。在 SSD–SSD 分层架构中，系统通常将高耐久 SSD（如 SLC/TLC）作为缓冲层（buffer tier）置于 QLC 容量层（capacity tier）之前以吸收写流量，但两层均构建于耐久度受限的闪存之上，单方面保护容量层会把磨损转移至缓冲层，必须从全系统角度联合优化两层的磨损与更换成本（§1, §2.3）。

现有闪存分层方案在跨层耐久成本优化上存在两类失衡（§3.1, 图 1–2）：
1. **就地更新方案（In-place-update，如 [[OpenCAS]]）**：以 4 KB 块粒度管理缓冲层，覆写与零散空闲块复用产生随机写模式，在实测 Alibaba Cloud 追踪上导致缓冲层设备级写放大（device-level WA）高达 **3.35**，加速缓冲层磨损并拉低写吞吐。
2. **日志结构方案（Log-structured，如 [[CSAL]]、CSAL+GC）**：以与设备擦除/回收单元对齐的 segment 粒度顺序写入，将设备级 WA 压低至接近 1，但空间回收引入了两项相互竞争的主机级写开销——将有效数据刷入容量层的 **flush 写** 与缓冲层内部搬移有效数据的 **host-level GC 写**。纯靠 FIFO flush 回收的 CSAL 无法在缓冲层保留足够有效热数据，导致写入容量层的数据量比 OpenCAS 高出 **3.3×**；而在固定目标利用率 $U_B = 80\%$ 下引入贪心 GC 的 CSAL+GC，虽减少部分 flush 流量，却因额外 GC 写抵消收益，仅比 CSAL 降低 **7%** 的总耐久成本（TEC）。

进一步实验揭示了一项关键非对称性（§3.2, 图 3）：**缓冲层 host-level GC 的重写入代价远高于其节省的 flush 写入量**。例如在 CSAL+GC 中将目标 $U_B$ 从 70% 提至 80%，flush 写仅减少 0.6 TB，而 host-level GC 写却暴增 4.7 TB（约 **7.8×** 差距）。因此，不仅需要精确的跨层成本权衡，还必须针对性压低缓冲层内部 GC 开销。

**核心洞察**：
- 跨层回收的本质是在**缓冲层 GC 写成本**与**延迟 flush 带来的容量层写入节省**之间做动态博弈，必须依据两层介质的单位写入更换成本比进行运行时自适应决策（§4）。
- 与常规单盘日志结构存储不同，缓冲层中的数据受 FIFO 驱逐约束，具有**有界生命周期（bounded lifetime）**——任何未被覆写的块最终都会在刷盘时失效。利用这一固有上界可实现更细粒度的寿命分组与温区感知受害者选择，从而大幅削减缓冲层 GC 写放大（§5）。

---

## 核心设计

**REFlash** 是一个基于 SPDK 实现的用户态块设备驱动，以日志结构缓冲层配合就地读写的容量层（§6.1, 图 7），围绕三大机制实现跨层写均衡与低 GC 开销：

### 1. 总耐久成本（TEC）模型（§4.1, 表 1）

为统一度量不同密度与寿命介质的写入磨损代价，REFlash 将单盘标称总写入量 $TBW = DWPD \times Cap \times Y \times 365$ 与基于每单元比特数 $n$ 归一化的每字节价格 $P = \alpha / n$ 结合，定义各层每字节物理写入的设备更换成本 $c_i = \frac{P_i}{DWPD_i \times Y_i \times 365}$（$i \in \{b, c\}$），进而定义系统总耐久成本：

$$TEC = c_b \times W_b + c_c \times W_c$$

其中 $W_b$、$W_c$ 分别为缓冲层与容量层的物理 NAND 总写入字节数（包含设备内部 GC）。当两层质保期 $Y_b = Y_c$ 时，容量层相对缓冲层的耐久成本比简化为 $r = \frac{c_c}{c_b} = \frac{n_b}{n_c} \times \frac{DWPD_b}{DWPD_c}$（如 SLC/QLC 为 96，MLC/QLC 为 5.76–19.2，TLC/QLC 为 2.88–8.64，表 1）。

### 2. 运行时 TEC 感知的回收决策模型（§4.2, 图 4–5）

REFlash 为 flush 与 GC 维护**相互独立的受害者队列**：flush 沿用段级 FIFO 策略以近似块级 LRU 保留近期写入数据；GC 则采用独立排序避免选中即将被 flush 的段（§4.2, §6.1）。

系统以缓冲层吸收 1 个 segment 大小主机写入的区间为一个 epoch（§4.2）。如图 4 所示，相较直接 flush 掉最老段 A，执行一次 GC 释放 1 个净空闲段会将排在 GC 受害者之前的老段集合 $S_{old}$（如 A、B、C）的刷盘时机向后推迟 1 个 epoch，使后续主机覆写有机会令其中更多块在缓冲层内失效。据此，REFlash 在每个回收时刻比较 GC 成本与预期收益：
- **GC 成本**：$Cost_{gc} = A_b \sum_{i \in S_v} v(i)$，其中 $S_v$ 为从 GC 候选队列依次选取直至失效块总和 $\sum (B - v(i)) \ge B$ 的段集合，$v(i)$ 为段内有效块数，$A_b$ 为来自缓冲层 NVMe FDP 日志的最近设备级 WA。
- **GC 收益**：$Benefit_{gc} = A_c \cdot r \sum_{i \in S_{old}} \Delta_{inv}(i)$，其中 $A_c$ 来自容量层 SMART 日志，$\Delta_{inv}(i)$ 以上一 epoch 内这些延迟段实际失效的块数作近似。
- 两项估计均通过 EWMA（$\alpha = 0.5$）跨 epoch 平滑以抑制瞬时波动；仅当 $Cost_{gc} < Benefit_{gc}$ 时执行 host-level GC，否则执行 flush。仿真 $U_B$ 全范围扫描（图 5）表明，该无须离线调参的运行时模型可直接收敛至离线最优 TEC 的 **5%** 以内。

### 3. 基于有界生命周期的缓冲层 GC 优化与 FDP 隔离（§5, §6.2–§6.4）

- **有界生命周期分组（Bounded-Lifetime Grouping, §5.1, 图 6, 算法 1）**：系统为缓冲层每个 4 KB 块在哈希表中记录单调主机写序号时间戳 $WT$（`OnHostWrite` 时更新，`OnGCWrite` 时保留原值，`OnFlush` 时清除）。主机写划分为 HOT/COLD 两个活跃段（沿用 [[SepBIT]] 的写间距离阈值 `hot_thr` 并每 16 次热段回收自适应更新）。GC 写分配 $N_{gc}$ 个活跃段（原型取 $N_{gc}=5$），每个 epoch 按当前存活块的最大时间跨度均分出分组宽度 $L = (CT - m) / N_{gc}$，并通过循环取模 `idx = floor(WT[lba] / L) mod N_gc` 映射（算法 1）。当某分组开启新一轮 `gc_round` 时，对旧活跃段执行 dummy-fill 并将其排除出后续 GC 受害者选择直到被 FIFO flush，防止跨轮次寿命混杂（dummy-fill 写仅占主机写的 0.27%，占用容量不超过 0.35%）。
- **温区感知 Cost-Benefit 受害者选择（Warm-Aware Cost-Benefit, §5.2）**：传统 CB 策略偏好高龄段，但在缓冲层中，过老的段（$T - \mathrm{age}$ 很小，其中 $T$ 为当前存活块最大年龄）即将被 FIFO flush，搬移收益极低；过年轻的段又极易很快被覆写。REFlash 将评分替换为 $\text{score} = \frac{1-u}{u} \times \sqrt{\min(\mathrm{age},\, T - \mathrm{age})}$，优先回收处于中间“温区”的段。
- **FDP 物理隔离与元数据路径（§6.1–§6.4）**：REFlash 将段大小对齐至 FDP SSD 的 Reclaim Unit（原型为 6 GB），为 2 个主机写活跃段和 5 个 GC 活跃段各绑定 1 个专用 Reclaim Unit Handle（RUH），在闪存物理层面隔离不同生命周期的写流，消除设备级 GC（亦可等价映射至 [[ZNS]] 或 multi-streamed SSD，§6.2）。读路径先查 4 KB 哈希表，命中则读缓冲层，未命中则按主机 LBA 直读容量层。

---

## 关键证据

实验在 Ubuntu 22.04（Linux 6.12.0）、Intel Core i7-12700 与 64 GB 内存平台上基于 SPDK 25.09（单专用 I/O 核）开展，缓冲层为 Samsung PM9D3 1.88 TB TLC FDP SSD，容量层为 Samsung BM1743 15.36 TB QLC SSD；每次测试先填满双盘，预热写入 6 TB 进入稳态后统计随后 8 TB 写入阶段（§7.1, 表 2）：

| 评估维度 | 实验设置与对比基线 | 核心量化结果 | 来源 |
|---|---|---|---|
| **总耐久成本（TEC）** | 6 类负载（FIO、YCSB-A、Alibaba1–3、Varmail），$r=8.64$ 与 $r=2.88$ | 较 CSAL（=1.00）最高降低 **31%**（范围 0.69–0.95×）；$r=8.64$ 平均降 **17.2%**，$r=2.88$ 平均降 **7.0%**；QLC-only 平均达 CSAL 的 **2.6×** | §7.2, 图 8 |
| **运行时决策 vs 固定 $U_B$** | 对比固定 $U_B=0.80$ 的 CSAL+GC、SepBIT、REFlash-80 | 在 $r=2.88$ 下固定 GC 策略因缓冲层开销反超 CSAL（REFlash-80 为 0.75–1.59×）；启用运行时决策后稳固优于 CSAL，且组合其他 GC/flush 策略仍降 TEC **4.5–19.3%** | §7.2, §7.7, 图 8, 图 13 |
| **写放大与容量层写入** | 实测 FDP 日志 WA 与容量层写量 | FDP 使所有日志结构方案设备级 WA 接近 1（OpenCAS 极高）；$r=8.64$ 下 REFlash 缓冲层总 WA 最高仅 **1.73**（仅高于无 GC 的 CSAL）；容量层写量低于 CSAL，仅比 REFlash-80 多最高 1.18× | §7.3–§7.4, 图 9–10 |
| **写吞吐** | 6 类负载真实硬件回放 | 与最优基线 CSAL 持平；固定 $U_B=0.80$ 的 CSAL+GC、SepBIT 与 REFlash-80 平均写吞吐较 CSAL 分别下降 **17.6%**、**17.2%** 与 **6.3%** | §7.5, 图 11 |
| **缓冲层 GC 效率** | Alibaba2 仿真对比，$U_B=0.80$ | 绝大多数段内块剩余寿命标准差 **< 1.0 TB**；迁移块保持最长后续存活时间；GC 写量比 CSAL+GC 降低 **26%** | §7.6, 图 12 |
| **配置敏感性** | 仿真扫描缓冲大小、段大小（2–12 GiB）及实测 $N_{gc}$ | 缓冲小于 1.4 TB（相对 2.4 TB WSS）时自动收敛向 CSAL，将 GC 写限制在主机写的 13%；$N_{gc}=3\text{–}5$ 表现稳定，$N_{gc}=2$ 时 GC 写增 **9.4%** | §7.8, 图 14 |
| **资源开销与读延迟** | 单核 CPU、DRAM 占用与 Alibaba3（30% 读）混合 I/O | 专用 I/O 核仍有 40.6% 空闲（决策模型仅占 0.35% 核，哈希查找占 6.0%）；1.88 TB 缓冲层耗 **9.86 GB DRAM**（容量占比 **0.52%**）；读均值与 CSAL 持平、P90 更低，但 TLC 端 GC 干扰使读 P99 升高 **23.5%** | §7.9–§7.10, 表 3, 图 15 |

---

## 隐含假设与批判性分析

1. **只读场景忽略与读尾部干扰（§7.1, §7.10）**：主要耐久评估仅回放写请求（write-only），而实际混合负载（Alibaba3，30% 读）显示缓冲层 host-level GC 会引起显著介质竞争，使读 P99 尾延迟比纯 flush 的 CSAL 高出 **23.5%**。TEC 模型（式 4）仅优化写入磨损成本，并未将读尾延迟劣化或混合读写 QoS 纳入决策约束。
2. **静态与线性的硬件代价假设（§4.1, §7.1）**：TEC 模型假设缓冲层与容量层具有相同质保年限（$Y_b = Y_c$）、价格严格反比于每单元比特数（$P = \alpha / n$），且设备级 WA 恒定于近期读数。实际上，QLC 内部往往带有自适应 SLC 写缓冲且真实价格受市场产能与容量规格影响较大；若硬件层面未如实反映 $r$ 的真实商业定价与内部 WA 非线性变化，决策阈值可能偏离经济最优。
3. **1 步 Epoch 近似与突发负载滞后（§4.2）**：$Benefit_{gc}$ 假定“多延迟 1 个 epoch”的失效块数可直接用上一 epoch 的历史观测近似（EWMA $\alpha = 0.5$）。当工作负载访问热点发生剧烈相变、或同时出现大量跨段覆写时，历史平滑值可能滞后；此外，一旦容量层设备级 WA（来自 SMART）刷新粒度较粗，也会限制控制器对瞬态的响应精度。
4. **DRAM 元数据与哈希查找成本（§7.9, 表 3）**：相比 CSAL 使用 4 KB 粒度数组映射（仅占 0.9% 核），REFlash 的哈希表查找消耗 6.0% 核，且 1.88 TB 缓冲层需常驻 **9.86 GB DRAM**（其中 8 字节 $WT$ 时间戳独占 4.05 GB / 41.07%）。扩展至数十 TB 的大容量写缓存时，主机内存开销与时间戳量化压缩将成为工程落地必须解决的问题。
5. **多 RUH 与多流硬件依赖（§5.1, §6.2, §7.8）**：当前实现依赖 FDP SSD 提供至少 7 个独立 RUH（2 个主机写 + 5 个 GC）且以 6 GB Reclaim Unit 为段粒度。若底层 SSD 支持的流/RUH 数量更少（例如 $N_{gc} \le 2$），分组精度下降会导致 GC 写增加 9.4% 以上；且 6 GB 大段粒度本身会粗化数据迁移与无效化单元，在极小容量或低空间利用率场景下仍具天然底线开销。

---

## 关联脉络

- **直接基线与对照系**：[[CSAL]]（EuroSys '24）率先面向云盘提出了纯日志结构、仅靠 FIFO flush 回收的 SSD–SSD 分层架构，消除了设备内 WA 却牺牲了容量层写入效率；[[OpenCAS]] 代表传统 4 KB 就地更新缓存范式；[[FairyWREN]]（ACM TOS '25）在 [[ZNS]] 缓存上引入了固定利用率阈值的宿主端 GC；REFlash 正是在 [[CSAL]] 的分段刷盘框架上补全了跨层成本感知的动态 GC–Flush 权衡。
- **日志结构数据放置脉络**：[[SepBIT]]（FAST '22）与 [[MiDAS]]（FAST '24）以及 ML 驱动的 [[DOGI]]（FAST '26）面向单盘日志结构存储解决“无界寿命分布”的冷热分离难题；REFlash 指出在缓冲层中 FIFO 驱逐天然给出了生存时间上界，从而构造了更轻量的有界生命周期分组与温区感知 [[Cost-Benefit]] 策略，并与 [[NVMe-FDP]] 物理隔离接口深度协同。
- **面向 QLC 大规模部署**：在以 [[QLC-SSD]] 为主的 AI 与云块存储大容量底座中，REFlash 通过将写磨损最优地分配在 [[TLC-SSD]] 缓冲层与 QLC 容量层之间，缓解了 QLC 在高写强度的云块存储与数据库场景下的 TCO 瓶颈。
