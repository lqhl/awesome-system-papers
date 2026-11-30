---
type: paper
title: MAC：把内核元数据遍历卸载到 CXL DRAM 的近数据处理，稳住长尾延迟
full_title: "MAC: Metadata Acceleration for Sustainable Performance in Big-Data Systems with CXL DRAM"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-lee.pdf]]"
source_md: "[[osdi26-lee.md]]"
tags: [cxl, near-memory-processing, page-reclamation, tail-latency, kernel-metadata, rocksdb]
updated: 2026-11-30
---

# MAC：把内核元数据遍历卸载到 CXL DRAM 的近数据处理，稳住长尾延迟

> **原题**：MAC: Metadata Acceleration for Sustainable Performance in Big-Data Systems with CXL DRAM

## 核心问题与洞察

[[CXL]] DRAM 让服务器绕过 DDR DIMM 的容量与代际约束，以显著更低的成本扩容内存：CXL 访问延迟约为 DDR 的 **2.4×**，但在 DDR:CXL = 1:4 的配置下同等容量的内存采购成本可降低一半以上，单设备容量可达 4 TiB（§1，§2.1）。代价是一个此前被忽视的连带效应：**操作系统自身的内存管理元数据也要跟着变大，而它无处安放**。

Linux 为每个 4 KiB 物理页维护 64 B 的 page descriptor（占物理内存的 1.6%），并用 Xarray 索引 page cache 中每个文件页（每节点 584 B、最多 64 个条目）。这些结构的大小随总内存与文件规模线性增长。作者给的算例（§3.1）：120 GiB 系统上访问一个 1.8 TiB 文件，Xarray 最多 750 万叶节点、约 **4.1 GiB**，page descriptor 约 **2 GiB**；实测 RocksDB + YCSB（1.8 TiB 库、24 GiB DDR + 96 GiB CXL）下 Xarray 达 3.7 GiB、元数据合计 **5.7 GiB**，PostgreSQL TPC-B（1 TiB 库）下约 5.3 GiB。于是 DDR:CXL 比例越极端，元数据占 DDR 的比例越夸张：1:4 时约 **24%**，1:8 时接近 **40%**（3.5 TiB 库的 1:8 配置下约 20 GiB、占 DDR 的 31%）。

内核已有两条退路，但都只是"把问题挪走"：page descriptor 可以放到设备自身（`vmemmap` 在 CXL 上），Xarray 节点在 DDR 耗尽时通过 fallback 分到 CXL DRAM。真正的问题在于**性能**。分页回收分两级（§2.2，图 1）：后台 `kswapd`（每 NUMA 节点一个内核线程）在空闲页低于 high watermark 时工作；一旦跌到 low watermark，应用线程必须自己在前台回收（direct reclaim）。前台回收位于应用 I/O 的关键路径上——每个 4 KiB 页分配都可能触发一轮，而大于 4 KiB 的 I/O 会逐页重复触发——还会长时间占住 CPU 核，引发后续调度抖动。

作者的实测链条（§3.1，图 2–3）非常直接：仅把元数据访问延迟放大 **2.4×**（模拟落到 CXL），p99.9 与 p99.99 延迟分别升 **2.6×** 与 **2.8×**，根因是前台回收事件数量增加 **6.5×**。在真实 DDR+CXL 机器上，Xarray 节点在启动约 40 万次操作后开始从 DDR 溢出到 CXL，page test 时间升 2.2×，`kswapd` 回收效率下降 **42%**；应用线程在前台回收中 `page_test` 开销高 3.6×、`xarray_mgmt` 高 3.9×——都超过了 2.4× 的裸延迟比，说明存在**放大机制**（多页 I/O、核被长时间占用后的抢占）。最终 CXL 系统的极端延迟尖峰比纯 DDR 多 2.8×。对照延迟敏感业务 p99.99 常要求 1–10 ms，这足以破坏 SLO。

**核心洞察**（§3.2）：分页回收里的元数据操作恰好是 NMP 的理想目标——大量**简单、重复**的位掩码检查、算术与移位，按 batch（≥32 页）重复；page descriptor 与 Xarray 都位于内核**直接映射区**（`__pa()` 一条算术即可得物理地址，无需页表遍历），因此 CXL 侧加速器无需额外地址映射；而现代 CXL 控制器已有可观算力（如 16 核 Arm）。同时，控制流重的部分（如 mmap 页的 rmap 反向映射）留在主机，与设备侧 Xarray walk **并行**。

## 核心设计

### 1. 总体结构（§4.1，图 4）
关键决策看似反直觉：**把 page descriptor 与 Xarray 有意放进 CXL DRAM**（而不是尽量留在 DDR），让加速器就近访问、低争用。代价（更高的裸延迟）被"设备内并行 + 主机侧并行 + 消除争用"抵消。这与内核已有的"元数据可放设备"机制对齐，因此对 DDR 的压力反而下降。

### 2. 卸载通道：MAC_cmd / MAC_buf（§4.2，图 5）
不改 CXL 协议（那需要改商用 CPU），而用**内存映射命令**：
- **MAC_buf**：CXL DRAM 中预留的私有区，**每个主机核一份**，存放要走的 Xarray 头地址、要删除的文件页索引、要写入的 shadow 值、page descriptor 地址数组等。
- **MAC_cmd**：主机核往预注册地址区间写一次普通 CXL.mem 写；设备侧 packet filter 识别该区间内的写即视为命令，解析操作类型、请求核 ID、MAC_buf 大小并启动加速器。之所以"每核一份"就够，是因为 Linux 在回收期间禁用核抢占，一次回收全程绑定同一核。
- 设备完成处理后把结果写回 MAC_buf 并通知主机。

### 3. 回收流程：两次卸载（§4.3，图 6）
**后台回收加速**：`kswapd` 从 LRU 隔离 32 个候选页 → 加锁并收集物理地址到 MAC_buf → 发 MAC_cmd → 设备侧加速器逐页读 page descriptor 的 flag 位，分类为可回收（干净文件页）与不可回收（脏/invalid/active/recently referenced）→ 结果 memcpy 回主机 → 主机持有 Xarray 锁、构造 (Xarray 头指针, 目标页索引) 数组再发一次 MAC_cmd → 设备侧遍历 Xarray 并把 leaf slot 写成 shadow 值 → 释放锁、更新统计。**前台回收**走同一套（1–11 步），只是由应用线程在 I/O 缺页路径上触发，且多页 I/O 会对每个页各触发一次——这正是前台回收被放大 6.5× 的来源。

### 4. 一致性处理（§4.4，图 7–8）
- **插入新页**后主机 `clwb` 回写被修改的 cacheline，实测约 **30 ns**；稳态下每个查询只有 **1–3** 次 clwb（对应 1–3 个 SSD 缺页插入），两次约 60 ns，仅占查询总时长的 **0.06%**，可以按 32 页批处理流水化。
- **删除页**需要设备侧触发主机 cacheline 失效（CXL 3.x 的 BIsnp，约 **500 ns**）。32 次串行 walk 约 **12.8 µs**（0.4 µs/次 walk），若 BIsnp 逐个串行再添 **16 µs**（0.5 µs × 32），比 walk 本身还长——这是设计里最贵的同步。
- page descriptor 遍历不修改数据，无需反向失效，只有一次批量 clwb。

### 5. 合作式并行回收（§4.5，图 8–9）
三层并行把上述同步开销藏掉：
1. **walk 与 BIsnp 重叠**：加速器与控制器并发执行 Xarray walk 与 `BIsnpInv`。
2. **多加速器并行 walk + 批量失效**：walk 期间不发生结构变更，因此可并行到加速器/ARM 核数量；walk 完成后统一发 BIsnp 并流水化（多个失效在飞），并用 CXL 3.x 的 `BIsnpInvBlks`（一条消息覆盖至多 4 个连续 cacheline）把协议消息数最多减 4×。代价是控制器要跟踪各加速器完成状态（共享原子变量），同步开销约 **1 µs**，因此 16 次 walk 约耗时 **2–3 µs**，相对串行再降 **55%**。
3. **主机–设备分工**：主机在持有 Xarray 锁、禁止抢占的"空等"窗口里，按分类结果并行做 unmap（mapped 页）或 writeback（dirty 页）以及统计更新——把回收里控制流最重的部分从设备侧挪开。

## 关键证据

两套实现互补：**软件仿真**（Linux 6.14，双 NUMA 节点：NODE0 64 核跑应用与 kswapd，NODE1 的 33 核扮演 1 个控制器 + 32 个加速器；用 memory hotplug 把 page descriptor 数组放上 NODE1、用 NUMA 受控分配把 Xarray slab 放 NODE1；用 Intel CAT 把 NODE1 的 LLC 压到 8 MiB、NODE0 保持 96 MiB 以抑制缓存副作用；另实现 BIsnp 延迟模型），以及 **FPGA 原型**（Intel Agilex 7 I-series，把内核 Xarray walk 与 page descriptor 遍历综合成 RTL）。

- **RocksDB 只读（2.5 TiB，DDR 固定 64 GiB，CXL 64/128/256 GiB）**：DDR:CXL = 1:2 时 MAC-S（1 控制器 + 4 加速器）把 p99.99 降低 **97%**、MAC-P（32 加速器）降低 **98%**。机制上：Baseline 在 1:4 时有 68% 的 Xarray 溢出到 CXL；MAC-S/MAC-P 把 Xarray walk 开销降低 **25% / 80%**、page descriptor 遍历开销降低 **58%**，MAC-P 即便付掉同步与通信开销仍把空闲页产出提高 **36%**，前台回收次数降 **66%**。相对"把元数据钉在 DDR"的 Baseline-P，p99.99 仍降 **15% / 22%**——因为 Baseline-P 让元数据与应用数据在 DDR 上硬争，slab 分配延迟从 2–4 µs 恶化到 **10–600 µs**，反而抹掉了收益；其 TPS 也比 MAC-P 低 6%。
- **RocksDB 50/50 读写（2.0 TiB）**：读 p99.9 降 **24%**、p99.99 平均降 **27%**；更新 p99.99 相对 Baseline 降 **52%**、相对 Baseline-P 降 **48%**；吞吐相对两者提升 **10% / 17%**（更新触发 compaction，DDR 让给应用数据后收益更明显）。
- **PostgreSQL OLTP（2.0 TiB，SELECT-only，pgbench，shared_buffers 设为内存的 25%）**：1:2 下经历前台回收的查询数减少 **88%**，p99.99 降低 **92%**，TPS 最多提升 **5%**。
- **Neo4j + LDBC SNB（1 TiB，SF=1000）**：IS 负载中 SQ6 的 p99.9 降 **21%**、p99.99 降 **82%**（相对 Baseline-P 再降 11% / 24%），总运行时间减少 **7%**；IS+IC 混合负载中计算密集的 CQ1/CQ2 提升较小，但总运行时间仍减少 **11%**。
- **LMDB（1.7 TiB，mmap + ioarena GET）**：p99.9 相对 Baseline 平均降 **62%**、相对 Baseline-P 降 **35%**；这是"unmap 与 Xarray walk 并行"最直接受益的负载，单次回收时间分别降低 **26% / 42%**（相对 Baseline-P 为 10% / 31%）。
- **FPGA 原型保真性（图 18）**：Xarray walk 开销降低 **82%**、page descriptor 遍历降低 **48%**，扣掉通信（MMIO 触发 + 轮询回收结果）与一致性开销后，kswapd 单轮回收端到端仍快 **30%**，与仿真中 MAC-P 的数值可比——这是本文对仿真可信度的主要论证。
- **更激进的 1:8（3.5 TiB 库）**：元数据约 20 GiB、占 DDR 31%，Baseline/Baseline-P 的 p50–p90 延迟比 MAC 高 5–30%（图 19）。

## 隐含假设与批判性分析

1. **仿真里"设备侧算力"是白送的**：NODE1 的 32 个"加速器"其实是 32 个通用 x86 核，拥有完整缓存层次与乱序执行能力，而真实 CXL 控制器里的嵌入式核（论文自己举的 16 核 Arm）在频率、缓存、内存并行度上都要弱得多。FPGA 原型只验证了 **walk/traverse 这两个微基准**的快慢（-82%/-48%），没有跑端到端应用；"端到端 -30%" 是 kswapd 单轮回收而不是应用尾延迟。也就是说，**97%/98% 的 p99.99 改善完全来自仿真**，其绝对数值对设备算力假设高度敏感。
2. **BIsnp 尚不存在于商用硬件，用 CXL.cache 一致性写替代**：作者承认当前硬件不支持 FPGA 主动反向失效（BIsnp），原型只能用每次请求都回主机 root complex 处理一致性的模式，并"预期"未来支持后性能相近。但设计中最贵的同步恰恰是 BIsnp（32 次约 16 µs，比 walk 本身还长），全部关键优化（并行 walk、批量失效、块失效 4×）都建立在这个未落地的协议特性上。500 ns 这个数字也是引用而非实测。
3. **只覆盖 page cache 型回收，且以干净文件页为主**：作者明确写"内核优先回收干净页"，脏页回收仍要走块层 writeback。对写密集负载（如 RocksDB compaction 期）MAC 只是把元数据开销藏起来，写回 I/O 本身没变——论文在 50/50 读写下的收益（p99.99 −52%）也低于只读场景的 −98%，可以视为这一局限的间接体现。
4. **"把元数据放进 CXL" 与"减少 CXL 访问"是相反方向**：这与主流 [[Memory-Tiering]]（TPP/Memtis 把热数据搬向 DDR）思路相反，作者以"消除 DDR 争用 + 就近并行"作为理由。但这也意味着 MAC 的收益依赖"元数据访问是批量、可预测、可并行"这一形状；一旦回收路径出现需要频繁跨主机–设备往返的依赖链（如 rmap 与 Xarray 交替修改同一节点），并行度就会掉。论文没有给出这类冲突的量化。
5. **一致性论证靠 clwb/BIsnp 的频率测量，而非形式化**：正确性依赖"clwb 后设备可见"与"BIsnp 后主机可见"两条时序假设，以及"回收期间禁用抢占、一个核固定用一个 MAC_buf"的调度前提。后者在 PREEMPT_RT 或未来内核改动下可能失效；论文未讨论 RCU 宽限期、`vmemmap` 与 Xarray 节点迁移（跨 NUMA/CXL 设备）等场景下的一致性。§7 只说"同一 Xarray 的节点应尽量落在同一 CXL 设备并一起迁移"，属设计期约定而非运行期保证。
6. **没有与替代方案对比**：例如"缩小元数据本身"（Radiant 迁移页表、Hermit 多 swap 线程）、"用更大页/减少页表项"、"把回收改成异步批处理"，或是纯软件的"元数据留在 DDR 但压缩/分片"。论文的基线只有 Baseline（未改内核）与 Baseline-P（钉在 DDR），后者被证明更差——这使结论看起来过于干净。真正的对手应该是"同样把元数据放 CXL，但靠主机 CPU 多线程并行遍历"的实现，论文未提供该消融。

## 关联脉络

- **元数据开销谱系**：Radiant（页表溢出到高延迟 NVM 时迁移页表）、Hermit（RDMA 集群中多 swap 线程缓解远端访问尾延迟，但不涉及元数据结构本身的容量与访问成本）。MAC 的独特贡献是首次刻画"大容量 CPU-less CXL DRAM 下内核内存管理元数据的容量 + 性能双重开销"（§6）。
- **CXL NMP 谱系**：CXL-ANNS（近内存加速十亿级向量检索）、基于 CXL 的列扫描 / B+ 树加速、NMP 侧内存 profiling 辅助迁移决策、以及 CXL 上的端主机网络卸载。MAC 是其中少见的**把 OS 内核路径**而非应用算子卸载出去的工作，因此与上述应用层 NMP 互补。
- **CXL 内存生态**：[[CXL]]、[[Disaggregated-Memory]]、[[Memory-Tiering]]。同批次 [[OBASE-OSDI26]] 从地址空间布局改善"哪些页值得下沉"、[[Megalon-OSDI26]] 用 SCR + shared log 让多主机共享 CXL、[[LiteSwitch-OSDI26]] 收割 CXL 延迟造成的 CPU 空转、[[Espresso-OSDI26]] 做 CXL JBOF、[[RamRyder-OSDI26]] 与 [[Blowfish-OSDI26]] 做弹性内存池。MAC 与它们的关系是**叠加**关系：只要系统需要在内核里管理 CXL 页（几乎所有方案都需要），元数据放哪、谁来遍历就是共同问题；MAC 的回答是"放到设备里、让设备自己遍历"。
- **被冲击的经典路径**：Linux 的 LRU 双链表隔离 + page descriptor flag 检查 + Xarray shadow 失效，是 kswapd/直接回收的核心循环（RocksDB、PostgreSQL、Neo4j、LMDB 都靠它）；[[RocksDB]] 与 [[Redis]] 类内存密集系统在大内存比 CXL 配置下的尾延迟问题正是其 motivating workload。若要落地，需要内核侧的 MAC_buf/MAC_cmd 接口（论文已打通 Linux 6.14 的 hotplug 与 NUMA 受控分配路径）。
