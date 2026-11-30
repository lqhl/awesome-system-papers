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

在 **ATC 2026** 收录的系统论文中，ext4 既作为大规模生产集群与策略审计中的**实证诊断靶标**（暴露高利用率 CMR HDD 碎片化、保守预取及跨子系统回写冲突），也作为面向内存受限云与 AI 基础设施改造的**宿主文件系统与性能基线**。

---

## 在 ATC 2026 论文中的研究、诊断与改造全景

| ATC 2026 论文 | 涉及场景 / 内核版本 | 核心角色 | 关键发现或改造效果 |
|---|---|---|---|
| **[[BigData-Storage-ATC26]]** | 生产级 DataNode（480 块 18–27 TiB CMR HDD） | 本地存储引擎底层文件系统 | 默认 `read_ahead_kb=128` 过保守（45%–62% 读可合并为更大连续请求）；利用率超 85% 后 `sb_info.s_mb_last_group` 虚拟磁头随机跳跃引发严重碎片 |
| **[[Qin-OS-Policies-ATC26]]** | Linux 6.6.42 LTS（79 种内核 FS 中重点剖析 ext2/ext4） | 策略-机制分离审计对象 | 51/63 项策略固化在格式化/挂载/`sysfs` 三层配置；激进调低 `vm.dirty_background_ratio` 会干扰 `ext4` `data=ordered` 日志提交时序 |
| **[[SplineFS-ATC26]]** | Linux 6.16.5（对比无日志 `ext4` 及 `xfs`/`btrfs`/`f2fs`） | 宿主文件系统与核心基线 | 保留 inode、dcache、VFS 锁与日志路径，仅在稳定大子树内以共享学习型索引替换 `htree`；元数据空间降高达 19.7×，冷路径正查找加速 3.0–4.2× |

---

## 核心发现与演进脉络

### 1. 生产大数据集群下的预取与高利用率块分配瓶颈（[[BigData-Storage-ATC26]]）

在字节跳动面向 ML 与数据分析的 [[BigData-Storage]] 生产集群中，DataNode 直接构建于本地 ext4 之上（采用自包含校验布局，将每个 4 KiB 页划分为 32 B 校验元数据与 4064 B 数据载荷以降低 ext4 元数据开销，使 128 KiB 逻辑读对应 129.007 KiB、4 KiB 对齐后约 132 KiB 物理读）。基于 60 台机器、480 块 CMR HDD 的全量 `blktrace` 与内核状态采样揭示了两类底层瓶颈：

- **默认预取窗口与连续读能力错配**：跨机器有 45%–62% 的读数据可在 LBA 空间合并为大于 128 KiB 的请求，`(64 KiB, 128 KiB]` 区间内约 70% 的读请求可继续合并。在单机 512 GiB 内存环境下，多读 128 KiB 仅增加约 0.4 ms 耗时，远低于额外请求消耗 DMA、SATA 与稀缺 NCQ 槽位的代价，而 Linux 默认 `read_ahead_kb=128` 过保守，限制了磁盘顺序吞吐。
- **高利用率下的虚拟磁头非线性坍塌**：采样内核 `sb_info.s_mb_last_group` 表明，当磁盘空间利用率低于 85% 时，ext4 写热点基本按理论速度 $v/(1-U)$ 线性推进；一旦超过 85%，大空闲 extent 密度非线性坍塌，导致虚拟磁头加速甚至全盘随机跳跃。由于集群超 80% 的文件为“一次创建写入、后续不追加”，作者指出文件系统本可依据写入端提供的文件大小提示直接完成无预留的连续 extent 分配（后续团队也在探索向追加写架构 `ByteStore` 演进）。

### 2. 三层静态配置倾向与跨子系统日志冲突（[[Qin-OS-Policies-ATC26]]）

在对 [[Linux]] 6.6.42 LTS 五大核心子系统的逐行审计中，作者重点解剖了 `ext2` 与 `ext4`，揭示出文件系统策略在架构层面与 CPU/内存子系统的显著差异：

- **高度静态化的策略分布**：在文件系统识别出的 63 项性能相关策略中，**51 项**属于三层生命周期静态/配置参数——格式化期（`mke2fs`：块大小、inode 密度，不重建无法更改）、挂载期（`mount`/`tune2fs`：`journal_async_commit`、`max_batch_time`）与运行时 `sysfs` 旋钮（如 `mb_max_to_scan`）；其余为 5 项决策函数、2 项内联代码与 5 项编译期常量。唯一以运行时代码实现的核心策略集中在块与 inode 分配器（如 `ext4_inode_to_goal_block`、`find_group_orlov`），且同样与底层机制交织耦合。
- **跨子系统脏页回写干扰**：结合 338 项策略的跨子系统关联分析发现，若在 [[Memory-Management]] 侧激进调低 `vm.dirty_background_ratio` 以压低写延迟，会触发高频脏页回写，不仅直接干扰 `ext4` `data=ordered` 模式下的日志提交时序，还会在块层队列中与前台 I/O 争抢带宽，破坏 `kyber_latency_targets` 与 `read_expire` 对延迟敏感请求的保护，导致端到端延迟恶化。

### 3. 内存受限环境下 `htree` 目录索引的膨胀与自适应替换（[[SplineFS-ATC26]]）

随着容器沙盒、代码仓库、RAG 语料库与多租户 AI 负载使目录规模急剧膨胀，而 Linux cgroup 将 dentry、inode 与目录页计入严格的租户内存配额，ext4 原生 `htree` 哈希 B 树索引暴露出**索引足迹膨胀**与**CPU 查找路径冗长**双重开销（2 M 条目的 GUFI 与 `yellusers` 目录树上 ext4 目录块高达 1.8 GB；一旦超出如 32 MB 等 cgroup 阈值，页缓存淘汰引发的额外磁盘 I/O 会使 `stat` 吞吐骤降 13×）。

[[SplineFS-ATC26]] 在 Linux 6.16.5 的 ext4 上实现了 **SplineFS**（新增约 5,700 行 C 代码与约 900 行跨 8 个现有文件的改动），展现出一种渐进式改造传统本地文件系统的范式：

- **最小侵入式宿主复用**：完整保留 ext4 的 inode 号、dcache、VFS 锁、日志排序（增量 `delta` 记录与 inode 分配/释放在同一宿主日志事务内原子提交）与数据路径，仅将目录分为 `mutable`（保留原生 ext4 `htree`）、`promoted root` 与 `promoted interior` 三种模式。
- **显著的内存节省与冷路径加速**：针对足够大（默认 $\ge 8,192$ 条目）且稳定（重修改距离超过自适应阈值）的子树启用基于 `(plid, hash(name))` 的共享 [[RadixSpline]] 底座与追加式 `delta` 缓冲区，使目录元数据空间比 ext4 减少高达 **19.7×**（2 M 条目 `yellusers` 从 1.8 GB 降至 89 MB）；在 512 MB–2 GB memcg 配额下 GUFI 冷路径正查找吞吐达 ext4 的 **3.0–4.2×**，真实命名空间冷扫描提速 **1.57×–3.65×**，未修改真实应用冷启动比 ext4 提速高达 **2.1×**；在页缓存命中但 dcache miss 时仅消耗 ext4 `htree` **0.69×** 的 CPU 周期与 **0.54×** 的退休指令。
- **退化边界与日志评估缺口**：当工作集全量驻留内存（如 1.9 M 内核树与 ext4 差距在 5% 以内）或 100% 持续写入无局部性时，SplineFS 自动回退至原生 ext4 `htree`（吞吐 1.007×）。此外，[[SplineFS-ATC26]] 的核心对比基线选用无日志（no-journal）挂载的 ext4 以对齐元数据块布局，尚未在正文中量化开启完整 `jbd2` 日志模式后附加事务对高并发写入的真实开销。

---

## 关联页面

- **ATC 2026 相关论文**：[[BigData-Storage-ATC26]]、[[Qin-OS-Policies-ATC26]]、[[SplineFS-ATC26]]
- **核心概念与关联系统**：[[Linux]]、[[BigData-Storage]]、[[HDFS]]、[[Memory-Management]]、[[OS-Policy-Mechanism-Separation]]、[[Learned-OS-Policies]]、[[Extent-Allocation-and-Fragmentation]]、[[Storage-Caching-and-Readahead]]、[[RadixSpline]]
