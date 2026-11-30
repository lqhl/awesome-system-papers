---
type: paper
title: Linux 内核操作系统策略全景研究
full_title: "Operating System Policies in the Wild"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857040.pdf]]"
source_md: "[[3828523.3857040.md]]"
tags: [operating-systems, linux-kernel, os-policy, ebpf, learned-systems, empirical-study]
updated: 2026-11-29
---

# Linux 内核操作系统策略全景研究

> **原题**：Operating System Policies in the Wild

## 核心问题与洞察

操作系统教科书与系统研究长期将 OS 策略简化为少数孤立的经典问题（如 CPU 下一跳任务调度、页面置换算法）。然而随着 LLM 代码生成与机器学习驱动策略（[[Learned-OS-Policies]]）的兴起，生成针对特定工作负载与硬件平台的“实例最优（instance-optimal）”策略成本迅速下降，真正的瓶颈已从“寻找更优策略”转移到“生产级操作系统是否具备可替换、可观测的策略抽象接口”。

为此，本文对 [[Linux]] 6.6.42 LTS 内核的五大核心子系统（CPU 调度、内存管理、块 I/O 调度、电源管理以及 ext2/ext4 文件系统）进行了大规模人工逐行审计，识别出超过 330 项性能相关策略（公开数据库共收录 338 项），并得出以下核心洞察：

1. **大量策略隐匿于机制与常量之中，无法热替换**：在五大子系统中，超过 200 项策略（约占三分之二）无法在不修改或重新编译内核的前提下更改；大量策略以编译期常量、分散辅助函数或与机制代码交织的内联逻辑形式存在。
2. **各子系统的策略-机制分离度呈两极分化**：CPU 调度（`sched_class`）和电源管理（`cpufreq_governor`）边界最清晰；块 I/O 调度虽可整体替换调度器，但内部回调仍与机制交织；[[Memory-Management]] 占策略总数近 60%（192 项），由大量碎片化微决策级联而成，行为呈涌现（emergent）特征；文件系统则高度依赖格式化、挂载与运行时三层静态配置（51/63 项）。
3. **决策主要依赖局部状态与历史反馈，而非全局遥测**：与直觉相反，绝大多数内核策略并不依赖全系统全局指标，而是以对象局部状态（task、folio、I/O 请求）和历史反馈（如 vruntime deficit、refault 历史、PELT 负载）为核心输入，且在跨子系统间存在隐蔽的权衡冲突。

---

## 核心设计

### 1. 策略识别方法论与三叉判定准则（§2）

为使 20 余名具备 OS 背景的标注者与辅助 LLM 在庞杂内核源码中达成一致标注，作者提出了“三叉判定测试（Three-prong Test）”以区分策略（policy）与纯粹优化（optimization）或功能特性（feature）：

1. **存在选择空间（Presence of choice）**：代码能够从多个可能动作中做出选择。
2. **缺乏全局占优解（Lack of a dominant action）**：不存在对所有工作负载始终最优的单一选项（若存在则视为优化而非策略）。
3. **具备选择表达机制（Expressing choice）**：存在表达该决策的代码路径、参数或编译开关（例如 `zswap` 启用开关、文件系统影响运行时执行或性能的 `journal checksum` 与块大小，而仅预留在线扩容空间等结构特性不计入）。

### 2. 五大子系统策略实现形态分类学（§3，图 1）

作者将内核策略归纳为 6 种实现形态，并在 [[Linux]] 6.6.42 中统计了 332 项策略分布（图 1）：

| 实现形态 | 含义 | CPU 调度 | 内存管理 | I/O 调度 | 电源管理 | 文件系统 |
|---|---|---|---|---|---|---|
| **Decision function** | 单一函数完整做出某项决策 | 11 | 83 | 7 | 2 | 5 |
| **Multi-function** | 决策分散在多个函数协作中 | 1 | 4 | 7 | 2 | 0 |
| **Inline code** | 策略逻辑与底层机制交织内联 | 2 | 16 | 8 | 1 | 2 |
| **Constants** | 编译期常量（硬编码/Kconfig） | 3 | 34 | 7 | 3 | 5 |
| **Configurations** | 暴露给外部的可调参数 | 10 | 52 | 12 | 1 | 51 |
| **Control functions** | 设定策略的系统调用 | 0 | 3 | 0 | 0 | 0 |

- **CPU 调度（§3.1）**：5 个优先级调度类（`STOP`、`deadline`、`real-time`、`fair` 即 EEVDF、`IDLE`）通过 `class->pick_next_task()` 实现清晰的策略-机制分离（后续 Linux 6.12 仅增 2 个 hook 即接入 [[sched_ext]]）；其余策略多为 `sysctl` 参数（如 `sysctl_sched_base_slice`、`child_runs_first`）或关键常量（如 `MAX_RT_PRIO=100`、`CONFIG_IRQ_TIME_ACCOUNTING`）。
- **内存管理（§3.2）**：共有 192 项策略，超 40% 为常量/配置（如 `compaction_proactiveness=20`）；虽有 83 个决策函数，但多为完整策略链条中的微决策片段。例如页面回收由 `shrink_lruvec()` 选定 LRU/MGLRU 路径，再经 `inactive_is_low()`、`get_scan_count()`、`lru_note_cost()`、`evict_folios()`、`scan_folios()` 等级联完成，且全局与 cgroup（如 `mem_cgroup_soft_reclaim`）存在平行实现；`shrink_inactive_list` 与 `ondemand_readahead` 因共享数据结构（`scan_control`、`file_ra_state`）而将策略内联于机制中，导致巨页分配等场景出现长达数百毫秒的不可预测延迟。
- **I/O 调度（§3.3）**：通过 `struct elevator_mq_ops` 挂载 `Kyber`、`mq-deadline`（面向 NVMe/SSD）和 `BFQ`（面向 HDD）。外部虽可整体切换调度器，但内部回调（如 `bfq_dispatch_request()`、`limit_depth()`）在决策同时直接修改内部队列与预算状态；常量常编码硬件物理边界（如 `kyber_depth` 固定读 256 / 写 128），而延迟目标与公平参数（`low_latency`、`slice_idle`）则开放为可调配置。
- **电源管理（§3.4）**：围绕 `cpufreq_governor` 组织 6 种调频器。`performance`/`powersave`/`userspace` 无复杂决策；`ondemand`/`conservative` 通过 `dbs_governor` 周期采样触发 `gov_dbs_update`；`schedutil` 则跳过采样，直接通过调度器 PELT 机制获取实时负载并结合 I/O wait boost 快速升频。
- **文件系统（§3.5）**：在内核 79 种文件系统中重点剖析 `ext2` 与 `ext4`。唯一以运行时代码实现的策略是块与 inode 分配器（如 `ext4_inode_to_goal_block`、`find_group_orlov`），且同样与机制混杂；51/63 项策略属于三层生命周期配置——格式化期（`mke2fs`：块大小、inode 密度，不重建无法更改）、挂载期（`mount`/`tune2fs`：`journal_async_commit`、`max_batch_time`）与运行时 `sysfs` 旋钮（如 `mb_max_to_scan`）。

### 3. 策略输入特征、输出类型与目标权衡（§4，图 2–4）

- **五类输入特征（§4.1，图 2）**：全局状态（per-CPU 运行队列长度、`totalram_pages`）、局部对象状态（task vruntime、page/folio 标志位、I/O 扇区与读写方向）、历史与反馈（refault 历史、PELT、Kyber 完成延迟统计）、配置与常量、硬件拓扑信息（NUMA 距离、SMT 拓扑、RAID 条带大小）。
- **八类输出决策（§4.2，图 3）**：`Object`（返回任务/页指针）、`Identifier`（对象 ID）、`Space`（预取量/SLUB 大小）、`Time`（扫描间隔/过期时间）、`Threshold`（水位线/重试阈值）、`Metric`（中间评分如 OOM `badness_score` 或目标频率）、`Attribute`（布尔判定或偏序比较，如调度排序 `prio_less()`、`bfq_better_to_idle()`）、`Mode`（工作模式开关）。这种输出分布直接决定了适用的 ML 模型形态（如调度器适合 learning-to-rank，内存管理需要标量与时间间隔预测模型）。
- **十一类优化目标与成本（§4.3，图 4）**：涵盖 Latency、Throughput、Fairness、Isolation、Stability（OOM 防崩溃）、Real-time、Memory Usage、CPU Overhead、Power Saving、Reliability（仅文件系统核心关切）与 Locality。

### 4. 三项验证性案例与未来 OS 设计原则（§5，§7）

1. **为巨页管理构建声明式 eBPF 策略接口（§5.1）**：针对内存管理策略碎片化痛点，作者抽象出两套可编程接口：
   - **巨页压缩（Compaction）接口**：暴露 `should_compact_zone`、`fragmentation_score`、`select_migration_source`、`select_migration_target`、`compact_finished` 5 个 eBPF hook，并用代码演化框架配合 Claude Opus 4.7 自动合成策略。
   - **巨页分配（Allocation）接口**：弥补既往工作仅覆盖初始意图判断的不足，暴露 `select_intent`、`on_failure`、`cleanup_effort`、`on_base_alloc`、`on_success` 5 个阶段 hook。
2. **通过决策 Fuzzing 量化策略重要性（§5.2）**：修改 EEVDF 的 `select_task_rq_fair()`，在目标 CPU、上次运行 CPU 与最近使用 CPU 间随机扰动，测量不同负载下的性能敏感度。
3. **338 项策略可检索数据库与跨子系统冲突剖析（§5.3，图 6）**：统计 49 项延迟导向策略，发现内存子系统占 39 项（23 项配置/常量 + 16 项函数/内联），而 I/O 调度占 6 项（4 项显式延迟目标配置 + 2 项函数）。数据库揭示了严重的跨子系统干扰：在内存侧激进调低 `vm.dirty_background_ratio` 以降低写延迟，会触发高频回写，不仅干扰 `ext4` 的 `data=ordered` 日志提交时序，更会在块层队列与前台 I/O 争抢带宽，破坏 `kyber_latency_targets` 与 `read_expire` 对延迟敏感请求的保护，反而恶化端到端延迟。

基于上述实证，作者在 §7 提出面向 [[Learned-OS-Policies]] 的三项**未来 OS 设计原则**：(1) 遥测特征采集与动作选择解耦；(2) 内核机制兜底安全性的声明式策略接口；(3) 跨子系统统一权衡协调（Unified Tradeoff Coordination）。

---

## 关键证据

| 实验 / 分析维度 | 实验配置与基线 | 核心定量结果 | 来源定位 |
|---|---|---|---|
| **策略规模与可改写性** | [[Linux]] 6.6.42 五大子系统人工审计 | 识别 332 项（图 1）/ 338 项（数据库）策略；超 200 项需改源码或重编译内核；MM 占 192 项 | §1, §3.2, 图 1, §5.3 |
| **巨页压缩 eBPF 接口** | CloudLab `c220g2`（双路 10 核 Xeon 2.6 GHz / 40 逻辑核，160 GB 内存），分配密集型 DB 负载 | 接口开销约 1%；手写策略巨页分配成功率提升 8 个百分点、CPU 利用率降 11%、p99 分配延迟降 11%；Claude Opus 4.7 演化策略成功率提升约 8.5 个百分点 | §5.1 |
| **巨页分配 eBPF 接口** | 复现 Linux 默认行为的参考实现（每 THP page fault） | 相比原生内核仅增加 0.7% 额外开销 | §5.1 |
| **调度策略重要性 Fuzzing** | 40 逻辑核，40–320 个 `stress-ng`（`-cpu`/`-spawn`/`-io`/Mixed）worker 扰动 `select_task_rq_fair()` | `I/O` 密集负载性能随迁移与选核随机化出现剧烈波动；计算密集（`CPU`）与进程创建（`Spawn`）负载几乎不敏感 | §5.2, 图 5 |
| **延迟导向策略分布** | 数据库中 49 项以 Latency 为主要目标的策略统计 | 内存管理占 39/49（23 配置/常量，16 函数/内联），I/O 调度占 6/49（4 配置/常量，2 函数/内联），CPU/电源/FS 共占 4 项 | §5.3, 图 6 |

---

## 隐含假设与批判性分析

1. **基准版本静态性与演进滞后（论文自述，§2）**：研究锚定于 Linux 6.6.42 LTS，未纳入 6.12 引入的 `sched_ext` 生产化改动，也未覆盖近年来社区在内存管理 eBPF 化（如 `cache_ext`、`PageFlex`）上的最新合入；此外，网络协议栈（拥塞控制、数据包调度）以及其他现代文件系统（如 Btrfs、XFS、F2FS）均未纳入统计，跨子系统结论向网络-存储协同路径的外推仍待补全。
2. **“三叉测试”与人工标注的主观边界**：尽管三叉判定准则有效约束了 LLM 与 20 余名本科/研究生背景标注者的一致性，但“不存在全负载占优动作”在实际工程中常取决于硬件代际（例如 NVMe 与 HDD 的分界），且图 1 总和（332 项）与 §5.3 数据库条目数（338 项）存在轻微统计口径差异（可能源于多子系统或跨层归类细化）。
3. **单一场景性能验证的代表性有限**：§5.1 仅在单一分配密集型数据库工作负载上验证了巨页 eBPF 接口与 LLM 合成策略的有效性，未检验高内存压力下的回收抖动与多租户隔离回归；§5.2 的决策 Fuzzing 也仅在 `select_task_rq_fair()` 单点进行，能否推广至内存多函数链条（如页回收）的高维敏感度排序，尚缺乏系统性消融工具支持。
4. **跨子系统统一协调机制的工程落地难题**：§7 提出的“统一权衡协调（Unified Tradeoff Coordination）”指出了 `dirty_background_ratio` 与 `kyber_latency_targets` 冲突等痛点，但跨子系统共享目标协调往往面临锁竞争、接口语义失配与 cgroup 层级隔离边界，如何在不破坏模块化与可维护性的前提下落地，本文仅停留在原则倡议层面。

---

## 关联脉络

- **核心技术概念**：[[OS-Policy-Mechanism-Separation]]、[[eBPF-Kernel-Extensibility]]、[[Learned-OS-Policies]]、[[Memory-Management]]
- **关键系统与组件**：[[Linux]]、[[sched_ext]]、[[ext4]]
- **延伸阅读方向**：将策略通过 eBPF 暴露为安全可编程接口的系统工作（如调度层的 `ghOSt`、`sched_ext`，内存/页缓存层的 `cache_ext`、`PageFlex`、`ExtMem`），以及结合 LLM 程序演化生成系统启发式的工作（如 `AlphaEvolve`、`OpenEvolve`、Agentic OS 调度器）。
