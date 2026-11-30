---
type: paper
title: "AccFS：面向非易失性内存的加速器感知文件系统"
full_title: "AccFS: An Accelerator-Aware File System for Non-Volatile Memory"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857130.pdf]]"
source_md: "[[3828523.3857130.md]]"
tags: [nvm, filesystem, intel-dsa, hardware-accelerator, fault-tolerance, request-coalescing]
updated: 2026-11-29
---

# AccFS：面向非易失性内存的加速器感知文件系统

> **原题**：AccFS: An Accelerator-Aware File System for Non-Volatile Memory

## 核心问题与洞察

非易失性内存（NVM）文件系统（如 NOVA、NOVA-Fortis、PMFS、OdinFS、SplitFS、WineFS）在实际部署中同时面临“多核可扩展性受限”与“持久化数据容错开销高昂”的双重瓶颈（§1，图 1）。论文在 64 核环境下的定量剖析揭示了以下关键矛盾：

1. **高核数扩展性与容错机制的直接冲突（§2.1、§2.5，图 1、图 3）**：无容错设计（如 NOVA、WineFS）在超过 4 线程后吞吐下滑，OdinFS 在 64 线程骤降至 0.85 GB/s，PMFS 虽可扩展至 2 GB/s 但缺乏介质故障保护。以具备完善容错的 NOVA-Fortis 为例，同时启用 `data_csum`、`metadata_csum` 和 `data_parity` 后吞吐下降高达 1.52×（三项单独启用分别下降至 1.04×、1.36×、1.09×）。执行时间拆解表明（图 3b），数据刷新（19.41%）、奇偶校验刷新（10.85%）、主/副本元数据刷新（6.31%）与数据校验和刷新（6.2%）合计占总执行时间的 42.77%，**真正拖垮性能的是容错引发的高频 DRAM-NVM 持久化数据搬运，而非校验和或奇偶校验计算本身**（Observation #4）。
2. **CPU 与 Intel DSA 存在互补但严苛的性能特征（§2.2–§2.4，图 2、表 2）**：
   - **CPU 拷贝**对请求大小不敏感，但高并发下会因共享 CPU、缓存与 DRAM-NVM 通道争用而在 64 线程发生吞吐倒退（Observation #1）。
   - **DSA 卸载**同时受限于请求粒度与线程并发度（Observation #2）：≤ 1 KB 的小请求无法均摊描述符准备、工作队列（WQ）提交与完成通知的固定开销（例如单次 4 KB 拷贝 CPU 耗时 712 ns 而 DSA 耗时 117,816 ns，单次 64 B write entry 拷贝 CPU 38 ns vs. DSA 11,289 ns，表 4）；仅当请求 ≥ 4 KB 且具备足够并发/批处理（如 4 KB 下从 1 线程增至 64 线程吞吐提升 12.48×）时，DSA 流水线才能饱和。在 64 线程 4 KB 拷贝与 CRC32 微基准下，DSA 可将吞吐从 CPU 的 1803 MB/s 提升至 2679 MB/s，同时将 CPU 占用率从 76.2% 降至 7.5%（表 2，Observation #3）。
3. **直接/朴素卸载反而导致性能劣化（§2.6，表 3、表 4）**：若仅在 NOVA-Fortis 的紧耦合写路径上机械地把拷贝和校验和替换为 DSA，虽能将 CPU 占用率从 99.89% 压低至 13.81%–57.41%，但吞吐不升反降，全卸载时甚至从 1118 MB/s 暴跌至 625 MB/s。根源在于 NOVA-Fortis 每次 4 KB 写入会在关键路径上同步产生 1 次数据拷贝（4096 B）、5 次零散元数据拷贝（4 B/512 B/64 B，共 648 B）以及 3 次细粒度校验和计算（共 4216 B），导致 DSA 被海量细碎操作淹没（Observation #5）。

**核心洞察**：只有将文件系统内部路径与硬件加速器进行协同重构（co-design），通过**时间聚合（temporal coalescing）**与**空间聚合（spatial coalescing）**将高频细粒度操作转化为少量的连续大块请求，再按动态在途压力协调 CPU 与 DSA 分工，才能同时兑现多核扩展性、低 CPU 占用与强容错保护。

## 核心设计

AccFS 基于 NOVA-Fortis 在 Linux 内核 6.6.38 中实现（§1、§3.2，图 4），通过三项核心机制重构数据写入、空间管理与持久化调度路径：

- **1. 机会主义 DRAM 暂存与时间聚合（Opportunistic Staging，§3.3，图 5）**：
  - **分配与持久化解耦**：前台 `write()` 仍从 per-core 空闲列表分配 NVM 物理地址，但将用户数据写入 DRAM 中的 **data staging tree（`DST`）**，将构建的写条目（WE）暂存于 inode 关联的 **write-entry staging list** 并记录 DRAM 指针，不在写入关键路径触发 NVM 刷盘、校验和或奇偶校验计算（图 5b）。
  - **persist-and-evict 策略**：推迟至耐久性边界（`fsync()`、`close()`、`unmount` 或达到内存压力阈值）时统一刷新：依次将暂存数据刷至 NVM 数据/日志区并立即从 DRAM 逐出，计算并刷入数据校验和与奇偶校验，再计算 WE 校验和并将 WE 刷入主/副本区域、把缓存指针由 DRAM 地址更新为 NVM 地址并逐出 WE，最后更新并刷入 inode 及其校验和。该策略在实现请求时间聚合的同时避免长期缓存干净数据，显著压低 DRAM 占用。
- **2. 局部化空间管理与空间聚合（Localized Space Management，§3.4，图 6）**：
  - **基于 inode 归属的核域分配（localize-and-aggregate）**：针对 NOVA-Fortis 按当前运行线程所在核心分配空间导致同一文件跨核心迁移后碎片化的问题（图 6a），AccFS 按核心数量划分核本地 NVM 区域（如 128 GB 划分为 64 个 2 GB 区域，§4.5），并将每个 inode 绑定到其创建时的归属核域（home core domain）。
  - 无论线程后续被调度至哪个核心写入该 inode，数据块与写条目均优先从该 inode 的归属核域分配，仅当归属核域耗尽时按 round-robin 安全回退至其他核心区域（图 6b）。刷新时在 DRAM 中先按 inode 将更新聚集为 data nodes 与打包的 log pages，再集中写入连续 NVM 区间，形成高顺序性的空间聚合请求。
- **3. 基于在途压力的加速器协同调度（Acceleration Coordination，§3.5，图 7、图 8）**：
  - **inflight-aware CPU/DSA scheduling**：对数据搬运（D）、元数据搬运（M）与校验和计算（C）采用统一在线调度策略，避免依赖特定工作负载的离线画像。在耐久性边界收集待刷请求后，为每个请求 $n$ 计算局部在途压力分数：
    $$L_n = R_s \times R_f \times C$$
    其中 $R_s$ 为请求大小，$R_f$ 为当前刷新窗口内的请求频率，$C$ 为线程级并发度。
  - **默认 CPU、超阈值卸载 DSA**：将 $L_n$ 与平台预先校准的全局阈值 $G$（反映 CPU 执行开始因压力发生性能退化的临界点）对比：当 $L_n \leq G$ 时保留在 CPU 执行以省去 DSA 队列开销；当 $L_n > G$ 时将请求转为 DMA 描述符提交至 DSA work queue 执行，并在卸载后重置对应的局部在途分数以便重新累积（图 8）。

## 关键证据

论文在双路 Intel Xeon 6454S（64 核关闭超线程、8 个 DSA 设备共 64 个专用 WQ、每队列 16 个描述符）、64 GB DRAM 与 128 GB Intel Optane DCPMM 300 硬件平台上，基于 Ubuntu 22.04 LTS（Linux 6.6.38）将 EXT4-dax、NOVA、NOVA-Fortis、PMFS、OdinFS、WineFS 和 SplitFS 全部移植至同版内核进行对比（每项测试重复 10 次取均值，§4）：

| 评测维度与工作负载 | 核心量化结果 | 对应章节与图表 |
|---|---|---|
| FIO 64 线程随机写吞吐扩展（默认每 128 次写 `fsync()`） | 4 KB / 16 KB / 32 KB / 64 KB 达 2.31 / 2.6 / 2.6 / 2.6 GB/s，超 NOVA-Fortis 2.05× / 1.81× / 1.65× / 1.49×（1 KB 为 331 vs. 167 MB/s）；相对 7 种基线最高达 2.71× | §1、§4.1，图 9 |
| 延迟与 CPU 资源消耗（FIO） | 平均延迟与 99th 尾延迟分别最高降低 108.71× 与 27.1×；CPU 占用率最高降低 84.99%（6.67×） | §4.1，图 10、图 13 |
| 读性能与 `fsync()` 间隔敏感性 | 顺序读居所有基线之首，随机读优势有限；增大 `fsync()` 间隔可逼近内存写吞吐，而 NOVA-Fortis 几乎保持恒定 | §4.1，图 11、图 12 |
| DRAM 内存压力阈值敏感性（4 KB 写，64 GB 总内存） | 0%（关闭暂存）为 1124 MB/s；仅设 0.0004%（256 KB）即达 1278 MB/s（+14.3%）；0.4%（256 MB）达 2312 MB/s、CPU 32.51%（99.9th 写尾延迟增至 129.5 ms） | §4.1、§5，表 5 |
| Filebench 宏基准（64 线程） | Fileserver 达 187.52 K ops/s（超 EXT4-dax 2.83×、NOVA 2.09×、NOVA-Fortis 2.81×、PMFS 2.7×、OdinFS 5.29×、WineFS 2.06×）；Varmail 达 10.9 K ops/s（超 NOVA-Fortis 1.94×） | §4.2，图 14 |
| RocksDB + YCSB 真实应用 | Workload A 达 5.24 K ops/s（与 EXT4-dax/NOVA 持平且远超 NOVA-Fortis）；Workload B 达 43.1 K ops/s（超 NOVA-Fortis 1.40×）；Workload F 与 Update-only 均显著领先 | §4.3，图 15 |
| 偏斜空间压力（预填充 25%–99% 核本地区域） | 25%–95% 预填充下保持 2126–2153 MB/s（超 NOVA-Fortis 1.91×–2.00×），CPU 36.91%–41.34%；99%（63/64 区域耗尽）仍达 1774 MB/s（1.68×），CPU 80.67% vs. 99.97% | §4.5，表 7 |
| 崩溃一致性验证 | 通过 CrashMonkey 的 `checkpoint_example` 与 `create_delete` 测试集全部用例 | §4.6 |

消融实验（§4.4，表 6）清晰拆解了三项设计的递进增益：相对 NOVA-Fortis 基线（1118 MB/s、CPU 99.95%），仅启用**机会主义暂存（Scheme 1）**将吞吐提升至 1685 MB/s（1.51×）但 CPU 仍高达 97.91%；叠加**加速器协同（Scheme 1+3）**后吞吐升至 2094 MB/s、CPU 降至 37.17%；进一步引入**局部化空间管理（Scheme 1+2+3）**后达到 2231 MB/s，CPU 降至 15%，99.9% 写尾延迟由 71.7 μs 降至 29 μs（`fsync()` 99.9% 尾延迟为 83 ms）。

## 隐含假设与批判性分析

1. **易失性暂存引入的掉电丢失窗口与 `fsync` 尾延迟集中爆发**：AccFS 的高性能高度依赖在 DRAM 中暂存数据并推迟持久化（§5，表 5）。在两次 `fsync()` 之间发生掉电会丢失尚未落盘的数据；若应用要求每次写入立即持久化（阈值设为 0%），其吞吐会退化至与 NOVA-Fortis 相当（1124 vs. 1118 MB/s）。同时，推迟刷新导致持久化压力向 `fsync()` 边界集中，表 6 显示开启暂存后 `fsync` 的 99.9% 尾延迟从 NOVA-Fortis 的 8 μs 跃升至 83–99 ms，表 5 中 0.4% 阈值下 99.9% 写尾延迟也升至 129,536 μs，对尾延迟敏感且频繁同步的业务需审慎权衡阈值。
2. **对硬件 DSA 队列充裕度与平台阈值标定的假设**：评测平台配备 8 个 DSA 设备与 64 个专用 WQ（每核独占 1 个队列），不存在队列竞争或跨虚机隔离约束；在 DSA 引擎更少（如单路仅 1–4 个 DSA）、跨 NUMA 访问或共享 WQ 的通用云服务器上，全局阈值 $G$ 的标定稳定性及调度效果仍有待验证。
3. **极小请求、纯随机读与单文件多核并发写入的边界**：当请求尺寸极小（1 KB 写入仅 331 MB/s，§4.1）或工作负载为纯随机读（图 12b）时，时间与空间聚合难以形成大块连续传输，性能优势显著收敛；此外，局部化空间管理将同一 inode 的所有分配绑定到单一归属核域，虽然在各自操作独立文件的 64 线程测试下表现优异，但若大量线程并发写入同一个热点大文件，归属核域的空闲列表锁争用及空间提前耗尽带来的跨核回退代价未见充分评估。
4. **崩溃一致性验证深度有限与存储介质代际限制**：§4.6 仅报告通过了 CrashMonkey 的 `checkpoint_example` 与 `create_delete` 两类工作负载，尚未对混合并发写入、`fsync()` 期间中断、主/副本/奇偶校验部分更新时的恢复路径给出全面覆盖或形式化证明；同时实验依托已停产的 Intel Optane DCPMM 300 硬件，向基于 CXL 的持久内存或延迟特性迥异的远内存介质迁移时，阈值 $G$ 与 DRAM 暂存策略仍需重新验证。

## 关联脉络

- **NVM 文件系统与混合内存持久化**：直接继承并改进 [[NOVA]] 与 [[NOVA-Fortis]] 的 per-core 日志与校验和/奇偶校验/双副本容错架构，并与 [[PMFS]]、[[SplitFS]]、[[WineFS]]、[[OdinFS]] 以及探讨 DRAM-NVM 分层缓冲的 [[HiNFS]]、[[FlacFS]] 构成同一演化脉络；AccFS 指出了紧耦合持久化路径与核跨度分配在多核及硬件卸载时代的结构性瓶颈。
- **片上加速器（Intel DSA）与 OS 子系统协同**：与使用 Intel DSA 加速分层内存页面迁移的 [[DSA-2LM]]、并行内存去重的 [[Para-ksm]]，以及早期利用片上 DMA 加速 DAX 文件系统的 [[Fastmove]] 一脉相承，共同印证了“必须从软件层重构请求粒度与并发形态，而非在既有同步路径上直接调用加速器 API”的系统设计原则。
- **文件系统崩溃一致性测试**：在基于延迟持久化与多副本校验的恢复验证上，与 [[CrashMonkey]] 等黑盒崩溃一致性测试工具生态紧密相关。
