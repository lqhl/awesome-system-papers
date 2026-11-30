---
type: entity
title: ext4
kind: filesystem
aliases: ["ext4"]
tags: [filesystem, linux-kernel, storage, directory-indexing, block-allocation, os-policy]
updated: 2026-11-30
---

# ext4

**ext4**（Fourth Extended Filesystem）是 [[Linux]] 内核长期主流的通用日志型本地文件系统，采用基于 extent 的空间管理、多块分配器（multiblock allocator）、`htree` 哈希 B 树目录索引以及 `jbd2` 日志子系统（支持 `data=ordered` 等一致性模式），并通过格式化（`mke2fs`）、挂载（`mount`/`tune2fs`）与 `sysfs` 接口向外部暴露大量性能与可靠性配置参数。

在 **ATC 2026** 收录的系统论文中，ext4 既作为大规模生产集群与策略审计中的**实证诊断靶标**（暴露高利用率 CMR HDD 碎片化、保守预取及跨子系统回写冲突），也作为面向内存受限云与 AI 基础设施改造的**宿主文件系统与性能基线**。到 **OSDI 2026**，它的角色进一步退化为纯对比参照：已经没人“改 ext4”，而是拿它当**三个不同坐标系的尺子**——吞吐下限、CPU 效率上限、“内核免费品”的保有者。NSDI 2026 则给了它唯一一次“升格”：[[XLL-NSDI26]] 把 `ext4` 的 `data=ordered` 前缀一致性当成崩溃一致性论证的**前提**——状态机层的 WAL 被去掉后，部分写入的原子性由文件系统保证。

---

## 三个诊断坐标：底层磁盘、策略配置与目录索引

| ATC 2026 论文 | 涉及场景 / 内核版本 | 核心角色 | 关键发现或改造效果 |
|---|---|---|---|
| **[[BigData-Storage-ATC26]]** | 生产级 DataNode（480 块 18–27 TiB CMR HDD） | 本地存储引擎底层文件系统 | 默认 `read_ahead_kb=128` 过保守（45%–62% 读可合并为更大连续请求）；利用率超 85% 后 `sb_info.s_mb_last_group` 虚拟磁头随机跳跃引发严重碎片 |
| **[[Qin-OS-Policies-ATC26]]** | Linux 6.6.42 LTS（79 种内核 FS 中重点剖析 ext2/ext4） | 策略-机制分离审计对象 | 51/63 项策略固化在格式化/挂载/`sysfs` 三层配置；激进调低 `vm.dirty_background_ratio` 会干扰 `ext4` `data=ordered` 日志提交时序 |
| **[[SplineFS-ATC26]]** | Linux 6.16.5（对比无日志 `ext4` 及 `xfs`/`btrfs`/`f2fs`） | 宿主文件系统与核心基线 | 保留 inode、dcache、VFS 锁与日志路径，仅在稳定大子树内以共享学习型索引替换 `htree`；元数据空间降高达 19.7×，冷路径正查找加速 3.0–4.2× |

---

## 核心发现与演进脉络

### 1. 生产大数据集群下的预取与高利用率块分配瓶颈（[[BigData-Storage-ATC26]]）

在字节跳动面向 ML 与数据分析的 [[BigData-Storage-ATC26|BigData-Storage]] 生产集群中，DataNode 直接构建于本地 ext4 之上（采用自包含校验布局，将每个 4 KiB 页划分为 32 B 校验元数据与 4064 B 数据载荷以降低 ext4 元数据开销，使 128 KiB 逻辑读对应 129.007 KiB、4 KiB 对齐后约 132 KiB 物理读）。基于 60 台机器、480 块 CMR HDD 的全量 `blktrace` 与内核状态采样揭示了两类底层瓶颈：

- **默认预取窗口与连续读能力错配**：跨机器有 45%–62% 的读数据可在 LBA 空间合并为大于 128 KiB 的请求，`(64 KiB, 128 KiB]` 区间内约 70% 的读请求可继续合并。在单机 512 GiB 内存环境下，多读 128 KiB 仅增加约 0.4 ms 耗时，远低于额外请求消耗 DMA、SATA 与稀缺 NCQ 槽位的代价，而 Linux 默认 `read_ahead_kb=128` 过保守，限制了磁盘顺序吞吐。
- **高利用率下的虚拟磁头非线性坍塌**：采样内核 `sb_info.s_mb_last_group` 表明，当磁盘空间利用率低于 85% 时，ext4 写热点基本按理论速度 $v/(1-U)$ 线性推进；一旦超过 85%，大空闲 extent 密度非线性坍塌，导致虚拟磁头加速甚至全盘随机跳跃。由于集群超 80% 的文件为“一次创建写入、后续不追加”，作者指出文件系统本可依据写入端提供的文件大小提示直接完成无预留的连续 extent 分配（后续团队也在探索向追加写架构 `ByteStore` 演进）。

### 2. 三层静态配置倾向与跨子系统日志冲突（[[Qin-OS-Policies-ATC26]]）

在对 [[Linux]] 6.6.42 LTS 五大核心子系统的逐行审计中，作者重点解剖了 `ext2` 与 `ext4`，揭示出文件系统策略在架构层面与 CPU/内存子系统的显著差异：

- **高度静态化的策略分布**：在文件系统识别出的 63 项性能相关策略中，**51 项**属于三层生命周期静态/配置参数——格式化期（`mke2fs`：块大小、inode 密度，不重建无法更改）、挂载期（`mount`/`tune2fs`：`journal_async_commit`、`max_batch_time`）与运行时 `sysfs` 旋钮（如 `mb_max_to_scan`）；其余为 5 项决策函数、2 项内联代码与 5 项编译期常量。唯一以运行时代码实现的核心策略集中在块与 inode 分配器（如 `ext4_inode_to_goal_block`、`find_group_orlov`），且同样与底层机制交织耦合。
- **跨子系统脏页回写干扰**：结合 338 项策略的跨子系统关联分析发现，若在 Memory-Management 侧激进调低 `vm.dirty_background_ratio` 以压低写延迟，会触发高频脏页回写，不仅直接干扰 `ext4` `data=ordered` 模式下的日志提交时序，还会在块层队列中与前台 I/O 争抢带宽，破坏 `kyber_latency_targets` 与 `read_expire` 对延迟敏感请求的保护，导致端到端延迟恶化。

### 3. 内存受限环境下 `htree` 目录索引的膨胀与自适应替换（[[SplineFS-ATC26]]）

随着容器沙盒、代码仓库、RAG 语料库与多租户 AI 负载使目录规模急剧膨胀，而 Linux cgroup 将 dentry、inode 与目录页计入严格的租户内存配额，ext4 原生 `htree` 哈希 B 树索引暴露出**索引足迹膨胀**与**CPU 查找路径冗长**双重开销（2 M 条目的 GUFI 与 `yellusers` 目录树上 ext4 目录块高达 1.8 GB；一旦超出如 32 MB 等 cgroup 阈值，页缓存淘汰引发的额外磁盘 I/O 会使 `stat` 吞吐骤降 13×）。

[[SplineFS-ATC26]] 在 Linux 6.16.5 的 ext4 上实现了 **SplineFS**（新增约 5,700 行 C 代码与约 900 行跨 8 个现有文件的改动），展现出一种渐进式改造传统本地文件系统的范式：

- **最小侵入式宿主复用**：完整保留 ext4 的 inode 号、dcache、VFS 锁、日志排序（增量 `delta` 记录与 inode 分配/释放在同一宿主日志事务内原子提交）与数据路径，仅将目录分为 `mutable`（保留原生 ext4 `htree`）、`promoted root` 与 `promoted interior` 三种模式。
- **显著的内存节省与冷路径加速**：针对足够大（默认 $\ge 8,192$ 条目）且稳定（重修改距离超过自适应阈值）的子树启用基于 `(plid, hash(name))` 的共享 RadixSpline 底座与追加式 `delta` 缓冲区，使目录元数据空间比 ext4 减少高达 **19.7×**（2 M 条目 `yellusers` 从 1.8 GB 降至 89 MB）；在 512 MB–2 GB memcg 配额下 GUFI 冷路径正查找吞吐达 ext4 的 **3.0–4.2×**，真实命名空间冷扫描提速 **1.57×–3.65×**，未修改真实应用冷启动比 ext4 提速高达 **2.1×**；在页缓存命中但 dcache miss 时仅消耗 ext4 `htree` **0.69×** 的 CPU 周期与 **0.54×** 的退休指令。
- **退化边界与日志评估缺口**：当工作集全量驻留内存（如 1.9 M 内核树与 ext4 差距在 5% 以内）或 100% 持续写入无局部性时，SplineFS 自动回退至原生 ext4 `htree`（吞吐 1.007×）。此外，[[SplineFS-ATC26]] 的核心对比基线选用无日志（no-journal）挂载的 ext4 以对齐元数据块布局，尚未在正文中量化开启完整 `jbd2` 日志模式后附加事务对高并发写入的真实开销。

---

## 作为基线尺子：吞吐下限、CPU 效率与内核免费品

| 论文 | ext4 的角色 | 配置 | 关键量化 |
|---|---|---|---|
| [[Oxbow-OSDI26\|Oxbow]] | **内核文件系统路线的基线 + CPU 效率标杆** | Ext4 开 data journaling、**39 GB** 大日志、关 lazy init；双路 Xeon Gold 5218 @2.30 GHz、3.2 TB PM1735 NVMe | 写吞吐被 Oxbow 超到 **4.8×**（append/seq/random 分别 2.7–4.6× / 1.4–4.5× / 1.3–4.8×）；但 Oxbow 顺序读反而比 Ext4 **低 0.2–24%**，readahead 窗口从 32 页调到 128 页后才全面反超；随机读 Oxbow 低 **5.5×**；主机 CPU Ext4 只 **2.9 核**，µFS 要 **7.6 核**、Oxbow **5.4 核**（图 11） |
| [[Oxbow-OSDI26\|Oxbow]]（架构三角） | “功能完整但成 CPU 瓶颈”的代表 | Varmail 负载 | µFS 吞吐是 Ext4 的 **2.4×**，但 CPU 周期消耗 **3.4×**，其中 **>50%** 花在文件系统层（图 2） |
| [[DeLFS-OSDI26\|DeLFS]] | “集中式元数据 + 全局锁”传统日志路线的代表 | Linux 6.6.8 / F2FS 基座，128 核 | 未与 ext4 直接对比（对手是 F2FS/MAX/ScaleLFS/F2FSJ）；但指出了这类路线共有的瓶颈链（walriteback → curseg_mutex → io_rwsem → sentry/seglist/nat/cmd 锁） |
| [[Espresso-OSDI26\|Espresso]] | 真实应用负载（filebench） | 双路 Xeon 8562Y+ 的 NUMA 仿真 | ext4 + filebench 下 `Espresso` 比 `Shrunk` 高 **24.8%**（图 19） |
| [[TimelockDrive-OSDI26\|TimelockDrive]] | 上层兼容性载体（VS 块设备向上暴露 ext4 可挂载的逻辑地址空间） | BDUS 框架下的块设备驱动 | ext4 成为“存储内安全机制不破坏上层语义”的证明手段 |
| [[Umap-OSDI26\|Umap]] / [[vBOIDs-OSDI26\|vBOIDs]] | 本地 LFS 对照 / 测试床 | — | 未直接测量 |
| [[XLL-NSDI26\|XLL]] | **正确性前提**（不再是性能基线）：单条 `fsync` 日志 + prefix consistency 取代整层 WAL | CloudLab r6615，数据放 `ext4` 分区，TiKV 三副本 | 去掉 KV-LSM 的 WAL 后，前台写放大相对 TiKV 降 **73%**；6 个注入点各 10 次崩溃恢复全部通过 |

### 印证、退化与一条被忽略的“内核免费品”

- **两个不同维度上复现了同一个“ext4 是瓶颈”（印证）**：ATC 2026 [[BigData-Storage-ATC26]] 从 **I/O 策略**维度指出 `read_ahead_kb=128` 过于保守、利用率超 85% 后虚拟磁头非线性坍塌；OSDI 2026 [[Oxbow-OSDI26]] 从 **CPU 维度**补上另一半：Ext4 在吞吐上垫底，却在 CPU 占用上最低（**2.9 核 vs µFS 7.6 核**）。两者合起来解释了为什么 ext4 能在数据中心活二十年：它“用最少的 CPU 做最慢的匀速工作”。
- **处理方式从“调参/换索引”退化为“换架构”（演进）**：ATC 2026 仍相信可改造（[[Qin-OS-Policies-ATC26]] 把 63 项 FS 策略中的 **51 项**归为格式化/挂载/sysfs 三层静态配置并主张外提；[[SplineFS-ATC26]] 只换 `htree` 就拿到元数据空间 **19.7×** 下降）；OSDI 2026 直接放弃：[[Oxbow-OSDI26]] 把 journaling 下推到 CSD、[[DeLFS-OSDI26]] 按核域去中心化整条 LFS 路径。ext4 从“被改造对象”变成“只能当基线”。
- **一条被忽略的“内核免费品”（张力）**：Oxbow 消融中 `no-bg-jnl`（走后台日志路径）仍优于 Ext4，说明 `jbd2` 前台提交是硬天花板；但 Oxbow 的顺序读**始终比 Ext4 低 0.2–24%**，直到把 readahead 窗口从 32 页调到 128 页才全面反超，而 `sendfile` 零拷贝也只做到 **3.3× vs Ext4 的 3.6×**。这与 ATC 2026 指出的“**45%–62% 的读可在 LBA 空间合并为 >128 KiB**”形成跨届互补：**ext4 的顺序读优势本就来自内核预读，而预读窗口正是 ATC 2026 点名错配的那个参数**。所以“跳出内核”在写路径上大幅胜出，在读路径上却要把内核已有的两个免费品（readahead、page cache）重新买一遍。
- **`htree` 被两届独立判死刑（印证）**：ATC 2026 [[SplineFS-ATC26]] 指出 2 M 条目目录的 ext4 目录块高达 **1.8 GB**；OSDI 2026 [[Oxbow-OSDI26]] 给出对应结果：`stat`/`statall` 比 Ext4 快 **57×/30×**（附录 B）。两份结果跨度一年、手段完全不同（换索引 vs 换架构），结论却相同：**htree 的元数据足迹是 ext4 除数据路径之外的第二结构性弱点**。
- **从“尺子”升格为“正确性前提”（演进）**：[[XLL-NSDI26]] 的整个安全性论证都建立在一个文件系统属性上——Raft 只要求“较晚条目提交则较早条目已持久”，所以每条 Raft entry 追加并 `fsync` 后才插 Raft-LSM，部分写入的原子性靠 **prefix consistency**（如 `ext4` ordered 模式）兜底；作者也明确说校验和“可选”但未测。这是三届里 ext4 第一次不是被测量、被比较或被替换，而是**被假定为可信**：优化空间被藏进一个上层无需理解的不变式里。代价同样明显：该论证绑住了文件系统与挂载模式，换成不支持前缀一致性的后端就需要重新论证。

---

## 关联页面

- **ATC 2026 相关论文**：[[BigData-Storage-ATC26]]、[[Qin-OS-Policies-ATC26]]、[[SplineFS-ATC26]]
- **OSDI 2026 相关论文**：[[Oxbow-OSDI26]]、[[DeLFS-OSDI26]]、[[Espresso-OSDI26]]、[[TimelockDrive-OSDI26]]、[[Umap-OSDI26]]、[[vBOIDs-OSDI26]]
- **核心概念与关联系统**：[[Linux]]、[[BigData-Storage-ATC26|BigData-Storage]]、[[HDFS]]、Memory-Management、OS-Policy-Mechanism-Separation、Learned-OS-Policies、Extent-Allocation-and-Fragmentation、Storage-Caching-and-Readahead、RadixSpline
- **NSDI 2026 相关论文**：[[XLL-NSDI26]]（把 `ext4` 前缀一致性当崩溃一致性前提）、[[Pyrocumulus-NSDI26]]（guest 侧 `ext4`/SPDK 栈的迁移窗口背景）
