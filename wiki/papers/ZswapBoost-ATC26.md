---
type: paper
title: Zswap Boost：加速云环境中的透明内存压缩
full_title: "Zswap Boost: Accelerating Transparent Memory Compression in the Cloud"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857053.pdf]]"
source_md: "[[3828523.3857053.md]]"
tags: [memory-compression, zswap, linux-kernel, swap, page-table, iaa]
updated: 2026-11-29
---

# Zswap Boost：加速云环境中的透明内存压缩

> **原题**：Zswap Boost: Accelerating Transparent Memory Compression in the Cloud

## 核心问题与洞察

在云数据中心中，租户通常按峰值负载分配虚拟机内存，而运营商为避免磁盘换页引发延迟抖动往往完全禁用 swap，导致大量昂贵 DRAM 闲置浪费。作者对阿里云生产级 Flink 集群（约 1,000 台服务器）的观测表明，512 GB 节点上超过 25 GB 的匿名内存会持续空闲超过 24 小时（§2.3，图 4）。相比需要额外硬件的本地分级内存（如 Optane PM）或受限于跨机网络延迟与运维复杂度的远端内存（400 Gbps RDMA 在 1:1 本地/远端内存比例下带来 20%–50% 性能下降，§1，表 1），Linux 原生透明内存压缩机制 `zswap` 无需额外硬件即可利用冷内存压缩实现超售。

然而，在生产环境大规模部署 `zswap` 后，虽然通过冷页回收集群整体 CPU 利用率提升了约 15%，但内存密集型负载（如 Flink）和延迟敏感型负载（如 Redis）仍承受了显著的性能退化（§2.4）。由于内存压缩后可用非压缩内存减少，应用更频繁地触发同步换入（swap-in）缺页中断。作者在 Linux 5.10 生产环境配置下对 Flink + Nexmark 进行 `perf` 采样剖析，发现了一个反直觉的瓶颈（§2.5，图 5）：
- **缺页处理占 54.27%**，其中 `do_swap_page` 换入路径占 **49.45%**，而真正的 LZ4 解压仅占 **8.78%**。
- 换言之，换入关键路径上约 **40%**（40.67 个百分点）的 CPU 采样份额被消耗在内核 swap 簿记开销而非解压缩本身。

**核心洞察**：这一开销的根源在于架构错配——作者称之为 **disk-centric tax（面向磁盘的架构税）**（§2.2，图 2–3）。尽管 `zswap` 将压缩页保存在可直接寻址的 DRAM `zpool` 中，但它仍寄生于面向块设备的 Linux 磁盘 swap 子系统：换出时扫描 `swap_info_struct` 位图分配槽位，通过 `type + offset` 编码 `swp_entry_t`，并在每个 swap 区维护一棵带锁的红黑树（`zswap_tree`）以映射 `offset -> zswap_entry`，再经 `zpool` `handle` 找到压缩数据。这种三次间接寻址与树锁竞争对磁盘 I/O 是必要的，但对内存常驻的压缩页完全是冗余税负。因为压缩页的元数据本身就在内存中，**可以直接将 `zswap_entry` 地址编码进页表项（PTE）**，从而彻底剪除磁盘式索引、红黑树锁及 swap-cache 查找。

## 核心设计

Zswap Boost 将透明内存压缩与磁盘 swap 子系统解耦，在保留标准非在场（non-present）swap PTE 格式与应用透明性的前提下，重构了软件索引与硬件卸载路径（§3，图 6–7）：

1. **基于 PTE 直接编码的两级查找与无锁索引（§3.1，§3.5，图 6）**：
   - 将原本的三级查找（`type` -> `zswap_tree` 红黑树 `offset` + 锁 -> `zpool` `handle`）精简为两级（`swp_entry_t` -> `zswap_entry` -> `zpool` `handle`），直接移除 `zswap_tree` 红黑树及其锁竞争。
   - **x86-64 PTE 位编码（§3.5）**：复用 `swp_entry_t` 的 50 位逻辑 `OFFSET` 字段（对应物理 PTE 位 9–58 的按位取反值），保持 `TYPE`（位 59–63）及 `F`（userfaultfd write-protect）、`SD`（soft-dirty）等控制位语义不变。在 4 级页表模式下，将 `zswap_entry` 指针的低 48 位写入逻辑偏移位 0–47（物理 PTE 位 9–56），高 2 位填 0（物理 PTE 位 57–58 为 1）；在 5 级页表模式下，将 52 位 entry 定位器的低 50 位存入逻辑偏移、高 2 位存入软件保留位 3–4。

2. **剪除 swap 槽位分配与 swap-cache 路径（§3.2）**：
   - **跳过槽位扫描**：保留最后一个 swap 类型（`MAX_SWAPFILES-1`）作为 Zswap Boost 专用标记。换出时直接跳过 `swap_info_struct` 位图扫描与空闲槽位分配，换入时凭该标记立即识别并绕过 `swap_info_struct` 查找。Boost 管理的页面不写回磁盘 swap 设备，而是依赖有界回收与内存水位冗余保证安全。
   - **绕过 swap-cache**：传统 swap-cache 通过 radix-tree/XArray 按 `offset` 索引已换入但未驱逐的页；Zswap Boost 直接在 `zswap_entry` 中保存指向常驻页的指针，彻底跳过 XArray 查找与维护。

3. **正确性保障与低侵入内核实现（§3.3–§3.4）**：
   - 沿用非在场 swap PTE 格式，使 TLB、页表遍历及 `PAGE_PRESENT`/`PAGE_PROTNONE` 快路径完全不受影响。
   - `zswap_entry` 由 slab 分配并采用引用计数管理：`fork` 等复制 PTE 时通过 `swap_duplicate()` 增加映射计数；换入时持有页表锁并通过 `pte_same()` 二次校验后再解引用，仅在映射计数与对象计数均归零时释放。
   - 以独立内核模块形式按节点启用（与原生 `zswap` 隔离，便于灰度发布与回滚），相对 Linux 5.10 核心修改仅涉及 21 个文件（+1,294 / -71 行；含 IAA 扩展共 36 个文件，+4,789 / -796 行）。

4. **Intel IAA 硬件压缩卸载与异步流水线（§3.6，图 7）**：
   - 鉴于 Intel IAA 硬件（DEFLATE）虽有更高压缩比与吞吐，但单页描述符往返延迟约 5–6 µs（高于软件 LZ4 的约 2.5 µs），作者将其定位为面向批量的吞吐加速器，设计了六项协同机制：
     - **N:M CPU-to-WQ 映射与反压**：多核通过轮询共享少量工作队列（WQ），WQ 饱和时立即回退至软件 LZ4，避免回收路径死锁或卡顿。
     - **异步 `frontswap_ops` 接口**：新增 `async_store` 回调，在 `shrink_folio_list` 中以每核描述符环累积最多 16 页批量提交，延迟到批提交时再检查完成状态。
     - **换入延迟隐藏与混合快路径**：缺页分配目标页后即提交异步解压请求，并配置 `page-cluster=3`（最多 8 页自适应本地预取窗口）凑批；CPU 在等待 IAA 解压期间并行执行 LRU 插入与 cgroup 记账，解压完成后再安装 PTE。对于孤立缺页或队列繁忙情况，直接使用软件 LZ4 快路径兜底尾延迟。
     - **NUMA 亲和性与容错**：优先使用本 NUMA 节点 IAA 设备，仅本地饱和时借用远端设备；压缩预分配最坏长度输出缓冲，出错时由软件重试兜底。

## 关键证据

作者在配置与生产节点一致的公共云虚拟机（Intel Xeon Platinum 8163 16 核 32 线程、128 GB 内存、500 GB NVMe、Linux 5.10）上，采用 25% 匿名页回收目标、`zbud`（2:1 压缩比）、LZ4 及 `page-cluster=0` 进行纯软件对比实验，并在第 4 代 Xeon Scalable（Sapphire Rapids，每插槽 2 个 IAA 设备）上单独评估 IAA 扩展（§4）：

- **微基准：换入延迟与内核 CPU 占比大幅下降（§4.2，图 8–10）**：
  - 在全部受控实验中，Zswap Boost 将换入延迟从 `zswap` 的 6.6–19.9 µs 降至 2.5–4.3 µs；在 Flink Nexmark `q0` 上平均 `do_swap_page` 延迟由 17.54 µs 降至 4.22 µs（**-75.94%**），事件直方图峰值从 4–8 µs（4,710 万次）左移至 2–4 µs（4,600 万次）。
  - 在单线程 Redis（256 B value）上，SET/GET 换入延迟分别由 3.43 / 3.51 µs 降至 1.38 / 1.44 µs（**-59.77% / -58.97%**）。
  - `perf` 剖析显示，Flink 缺页处理总采样占比由 54.3% 降至 **19.0%**，`do_swap_page` 占比由 49.5% 降至 **14.3%**，LZ4 解压保持约 8.2%（图 10）。
- **宏基准：Flink 与 Redis 端到端收益（§4.3，表 2，图 11–12）**：
  - **Flink (Nexmark 22 项测试)**：无压缩基线总耗时 2401.4 s；原生 `zswap` 为 2648.4 s（+10.29% 开销）；Zswap Boost 降至 **2452.6 s**（相比无压缩仅 **+2.13%** 开销，较 `zswap` 缩短 195.8 s / **-7.39%**），同时实现 **12.5%** 的等效内存节省。
  - **Redis (`redis-benchmark`)**：在 1024 B value 场景下，相比原生 `zswap`，SET/GET 吞吐分别提升 **13.7%** 和 **4.5%**（距无压缩基线仅差约 5%），**P99 延迟分别降低 18.47%（SET）和 7.40%（GET）**。
- **IAA 硬件加速协同效果（§4.4，表 3，图 13–14）**：
  - 结合可变长缓冲区突破 `zbud` 2:1 限制后，IAA（DEFLATE 2.4:1）将换入延迟进一步从 4.3 µs 降至 **1.8 µs**（较 Boost 降 58%，较原生 `zswap` 降 91%），压缩吞吐达 **12.4 GB/s**（为软件 LZ4 2.1 GB/s 的 **5.9×**）；单页批处理测试表明批大小大于 4 页时 IAA 开始快于软件 LZ4（16 页时达 1.2 µs/页）。
  - 端到端层面，Flink 开销进一步降至 **+0.8%**（2421.8 s），等效内存节省升至 **15.2%**；Redis（256 B）GET P99 延迟追平无压缩基线（1.99 ms），SET P99 差距缩小至 1.4%（2.15 ms vs 2.12 ms）。在与上游 Linux 6.13 Intel `zswap-IAA` 的跨内核对比中，Boost + IAA（Linux 5.10）在异步换入等所有场景均更快（1.8 µs vs 3.1 µs，-42%）。
- **近两年生产部署验证（§5.1）**：
  - 配合 `idlemd` / `kidled` / `coldpgs` 管线（空闲超 6 小时全零页替换为 `ZERO_PAGE`、空闲超 24 小时匿名页压缩），在最大 Flink 集群中冷页压缩回收约 30 TB 内存（水位下降 6.5%），整体内存超售管线支撑 **130 台物理机（13.75%）下线**，同时维持 75% 安全水位与 SLA。

## 隐含假设与批判性分析

- **无磁盘兜底与回收边界敏感性（§3.2，§5.1–§5.2）**：因为跳过了 swap 槽位分配，Boost 管理的压缩页无法写回后备磁盘，一旦工作集突发增长超出冷页预算，系统缺乏磁盘换出缓冲，容易引发延迟陡增甚至 OOM。因此方案强依赖外围用户态代理（`idlemd`）进行精确的按 cgroup 预算控制与 75% 安全水位守护，且目前仍要求系统先挂载一个未实际使用的 swapfile（§5.2）。
- **同步换入与压缩比天花板（§4.3，§5.2）**：即便彻底移除软件簿记税负，同步缺页中断与内存解压本身的代价依然存在，例如 1024 B Redis 吞吐仍比无压缩低约 5%；而基于 `zbud` 的纯软件路径受限于最多 2:1 的打包密度，无法充分利用更高压缩率的算法，必须结合可变长分配器（如 `zsmalloc` 或 IAA 路径中的变长缓冲）才能突破 12.5% 的省内存上限。
- **与上游现代 Linux 内核演进的隔离度（§4.4，§5.2）**：本文主要基线是内部生产使用的 Linux 5.10。上游社区已在 Linux 6.5 移除了 `frontswap` 挂载层，并在 Linux 6.8 将红黑树替换为 RCU 保护的 XArray。虽然作者指出 XArray 仍未消除槽位分配与 swap-cache 开销，且在 §4.4 对比了 Linux 6.13 的 `zswap-IAA`，但跨内核版本对比并未剥离 5.10 与 6.13 之间其他 MM 子系统差异，Boost 在现代上游内核中的精确净收益仍有待同版本实证。

## 关联脉络

- 核心技术概念与机制：[[Transparent-Memory-Compression]]、[[Linux-Swap-Subsystem]]、[[Page-Table-Encoding]]、[[Hardware-Offloaded-Compression]]（对比纯软件压缩与 [[CXL]] / [[RDMA]] 远端内存池化路线）。
- 相关系统与设施：基座机制 [[Linux-zswap]] 与内核页扫描工具 `kidled`；硬件加速器 [[Intel-IAA]]（可与同样利用 IAA 的 Serverless 快照压缩工作 Sabre 及 QAT 内核压缩工作对照）；生产评估负载 [[Apache-Flink]]（Nexmark）与 [[Redis]]。
- 仓库内同类论文关联：软件定义远端内存与分层内存代表作（如 TMO、TPP、Hermit、Pond）从跨介质/跨机角度扩展内存容量，而 Zswap Boost 聚焦单机内核透明压缩关键路径的“去磁盘化”瘦身，与二者在分层架构上具备正交组合潜力（§5.3）。
