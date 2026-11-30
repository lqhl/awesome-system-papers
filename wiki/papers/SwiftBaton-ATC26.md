---
type: paper
title: SwiftBaton：面向有状态容器实时迁移的依赖感知分阶段重建
full_title: "SwiftBaton: Dependency-Aware Staged Reconstruction for Live Migration of Stateful Containers"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857009.pdf]]"
source_md: "[[3828523.3857009.md]]"
tags: [container-migration, CRIU, RDMA, live-migration, operating-systems]
updated: 2026-11-29
---

# SwiftBaton：面向有状态容器实时迁移的依赖感知分阶段重建

> **原题**：SwiftBaton: Dependency-Aware Staged Reconstruction for Live Migration of Stateful Containers

## 核心问题与洞察

在现代云平台中，Kubernetes、Borg 等调度器需要频繁迁移容器以提升资源利用率或应对维护缩容。对于 Redis、Memcached、VoltDB 等**有状态容器**，直接驱逐重启会丢失内存状态并断开活跃连接；而传统基于 [[CRIU]] 的实时迁移策略（stop-copy、pre-copy、post-copy、hybrid-copy）即便升级到高速 [[RDMA]] 传输与全内存数据路径，依然无法同时实现**极短停机时间（Downtime）**与**恢复后快速回到满吞吐（TTR，Time-to-Responsiveness）**（`§2.2`，图 2）。

作者剖析了经 RDMA 强化的 hybrid-copy 迁移 2 GB Redis 容器时的开销分布（`§2.2`，图 3），发现瓶颈不在网络带宽本身，而在**状态重建与页面完成方式**：
1. **结构性状态在停机窗口（IS）内串行重建**：namespaces、cgroups、mounts、设备等低易变性内核对象数据量极小（数 KiB），但需要大量系统调用来 dump 与重建，耗费约 350 ms（仅 network namespace 与设备配置就占约 120 ms）。
2. **内存批量导出屏障**：hybrid-copy 在切面阶段需先通过 `vmsplice`-and-pipe 将源端内存导出为可容错消费的批量映像，在 2 GB Redis 上耗费约 170 ms（`§5.4` 图 12(a) 显示优化后的 hybrid-copy 570 ms 停机拆解为 checkpoint 116 ms、内存准备 166 ms、restore 288 ms）。
3. **非按需的页面传输顺序**：剩余内存未按访问紧迫度排序，恢复后应用频频触发远程缺页。
4. **单次远程缺页延迟高**：基于 CRIU 的 userspace 缺页路径单页延迟约 70 µs，而单边 4 KB RDMA READ 仅约 5 µs。

**核心洞察**：容器实时迁移不应被视作“先打包再搬运的批量字节传输问题”，而应建模为**依赖感知的子状态分阶段重建调度问题（Dependency-Aware Staged Reconstruction）**（`§1`、`§2.3`）。容器状态由高系统调用开销的**结构子状态（structural sub-states）**与高数据量的**内容子状态（content sub-states，主要是内存页）**组成；只要区分“不可松弛的数据依赖”与“仅需上游对象存在的结构依赖”，就能将大量低易变结构重建前移到停机前，并将内存迁移转化为共享待完成集合上的按需多路径页面完成。

## 核心设计

SwiftBaton 由两个编排器与一个协同页面完成数据面构成，贯穿预暂停（PS）、暂停切面（IS）和恢复后（AS）三个阶段（`§3.1`，图 4）：

### 1. 依赖感知的子状态编排（`§3.2`，图 5、图 6）
- **静态依赖模板**：针对特定 Linux 与 CRIU 版本，离线从恢复规则提取类型级依赖 DAG，区分决定快照一致性的**数据依赖**（不可松弛）与 Linux 内核对象创建顺序约束的**结构依赖**，在迁移时实例化为具体容器的重建调度计划。
- **占位符松弛（Placeholder Relaxation）**：许多下游结构状态仅依赖上游内核对象的“存在性”而非其最终内容。SwiftBaton 在 PS 阶段通过 `create_shell(S)` 在目标端创建真实内核对象壳（例如先用占位进程固定 network namespace 并配好网卡、IP 与路由，以及 cgroups、mounts、VMA 布局），使低易变下游状态得以在 PS 提前重建；到 IS 切面再通过 `fill_content(S)` 注入暂停时刻的权威状态（图 6）。
- **低易变性预配置与切面校验**：基于离线对云应用工作负载的剖析，将变化频率低于每 100 ms 一次的子状态划为低易变状态，默认调度至 PS 投机重建。进入 IS 后，SwiftBaton 重新抓取权威内核元数据并与 PS 副本比对：未变更则直接复用；可修补的漂移（如新增 VMA）增量修复；不可安全合并则回退到常规重建路径。
- **二维并行化**：在 IS 阶段，对不同子状态类别以及同一类别内部相互独立的实例（例如数百条需要 `TCP_REPAIR` 的已建立 TCP 连接）采用多线程并行校验与重建，使 IS 停机时间逼近 DAG 关键路径而非串行累加和。

### 2. 优先级驱动的页面编排（`§3.3`，图 7）
为在没有历史 trace、且 PS 窗口受限的条件下获得按页调度信号，SwiftBaton 在 PS 启用两级轻量监控：
- **稀疏页表 A/D 位采样**：内核模块在 PS 内按固定间隔执行 $K$ 轮采样（默认 $K = 10$、间隔 100 ms），统计每页的易变度 $V_i = \frac{1}{K}\sum_{e=1}^{K} D_i^e$ 与访问热度 $T_i = \sum_{e=1}^{K} \lambda^{K-e} A_i^e$（默认 $\lambda = 0.9$）。
- **末段写保护与 eBPF 探针**：末次采样结束后，对受监控页施加写保护并由 eBPF 探针在写保护异常路径记录首次写入，用于在 IS 入口做逐页精确失效校验，避免切面时重新全量扫描页表。
- **四路径协同与 $O(N)$ 分桶**：稳定性高于阈值（$V_i < V_\theta$，默认 $V_\theta = 0.3$）的页面构成 `PSList`，在 PS 单遍**预传输（pre-transfer）**（不似 pre-copy 反复迭代脏页），末段被写的页在 IS 入口失效重入待完成集；其余页面构成 `ASList`，按 $T_i$ 划分入 $B = 20$ 个等宽热度桶，在 IS 入口即开始由热到冷执行**热页优先传输（hot-first transfer）**；恢复后未到位的页由**缺页拉取（fault fetch）**即时补齐，并触发邻近页**预取（prefetch）**。

### 3. 协同页面完成数据面（`§3.4`，图 8）
- **逐页提取与无屏障切面**：摒弃 CRIU 批量导出方式，支持按页请求源端特定页面，从而彻底消除 IS 阶段百毫秒级的内存准备屏障。系统提供两种可切换引擎：
  - `SwiftBaton-U`：完全位于用户态，源端通过 `ptrace` 注入 parasite 将请求页拷入共享内存并经 `ibv_reg_mr()` 注册的 RDMA 缓冲区发送，目标端通过 `Userfaultfd`（`UFFDIO_COPY`）安装。
  - `SwiftBaton-K`：将快速路径下沉至内核，源端在 PS 钉住并注册页面（IS 校验 PFN 与 MMU-notifier 状态），目标端直接发起单边 RDMA READ 并在内核空间直接写入目标进程地址空间。
- **严格优先级队列安装**：目标端为缺页、预取和后台传输设立三个独立接收缓冲区，写工作线程严格按 `fault buffer > prefetch buffer > transfer buffer` 顺序排空，保证高优缺页不被 1024 页规模的后台传输批次阻塞。
- **双位图一致性协议**：源端维护 `send table` 防止重复发送，目标端维护 `write table` 配合世代标签（`PS` 与 `final`）阻止过期 PS 副本覆盖或并发路径重复安装，确保至多一次且无陈旧覆盖的提交语义（在 4 GB 容器下每张位图仅占 128 KB，`§5.5`）。

### 4. 实现与外部状态迁移（`§4`）
基于 CRIU v3.18 重构，新增约 22K 行 C 代码与 3.3K 行 Python 迁移管理器；文件系统采用基于 NVMe-over-RDMA 的 lazy overlay 迁移，网络切面通过 Open vSwitch 流表在 PS 预配置并在 IS 原子切换，TCP 状态则通过 `TCP_REPAIR` 并行恢复。

## 关键证据

实验在 3 节点集群上开展（双路 20 核 Intel Xeon Gold 5218R、192 GB DRAM、Mellanox ConnectX-6 100 Gbps RNIC、Linux 5.15、CRIU v3.18），默认将迁移带宽限制在贴近云环境的 25 Gbps，所有端到端实验均包含文件系统、TCP 修复与交换机流表切换（`§5.1`）：

| 对比维度 | 核心数据与提升（对比强化后基准） | 对应位置 |
|---|---|---|
| 2 GB Redis 端到端（YCSB-A，32 线程） | 停机 40 ms，`TTR_50` 40 ms、`TTR_90` 72 ms、`TTR_100` 188 ms；较优化版 hybrid-copy 分别提升 **14.2×、17.7×、14.6×、6.3×**（PS 约 1.6 s，AS 155 ms） | `§5.2`，图 10(a) |
| 4 GB LargeContainer（Ditto 生成） | 停机时间与 `TTR_90` 较最优基准分别降低 **25×** 与 **10.7×**（且在 Memcached 5 GB、VoltDB 3.3 GB 上均最快恢复） | `§5.2`，图 10(b)–(d) |
| 工作负载鲁棒性（偏度 / 值大小 / 写比例） | 所有测试点停机稳定在 40–45 ms（基准均高于 570 ms）；`TTR_50` 领先最优基准 13.7×–48.2×，100% 写负载下仍领先 28.6× | `§5.3`，图 11 |
| 结构状态拆解与放大微基准 | Redis 仅 Network 重建即需 178.77 ms、Mounts dump 需 58.28 ms；放大单类状态（2 万 VMA / 1.2 万 FD / 4096 UNIX socket 等）时停机降低 **14×–24×**，512 条无占位符的 TCP 连接经并行修复将停机压在约 180 ms | `§5.4`，表 1、图 12 |
| 页面编排各路径贡献 | Pre-transfer 覆盖 54–85% 页面（Zipf 0.99 下降 `TTR_100` 2.7×）；Hot-first 在高偏度下将初始吞吐提升 90%，并在 25/5 Gbps 限流下显著拉开差距；Prefetch 额外消除约 12% 缺页，全路径在 700 ms 内将缺页率压至近零 | `§5.4`，图 13–15 |
| 单次缺页延迟与运行时开销 | RDMA 下 `SwiftBaton-K` 单页缺页约 **7 µs**、`SwiftBaton-U` 约 **15 µs**（CRIU-RDMA 为 70 µs）；PS 监控导致 Redis 吞吐下降低于 2%、p99 延迟升高 5%；每节点 8 核即可接近无核数限制性能 | `§5.4`–`§5.5`，图 16–17 |

## 隐含假设与批判性分析

- **可信迁移域与源端存活性依赖**：与所有 post-copy 类迁移相同，从容器在目标端恢复到 AS 最后一页完成之间，SwiftBaton 必须依赖源端宿主机保持在线与数据可达（`§4`）；对于突发性宿主机宕机或抢占式极短通知场景缺乏容错机制（作者将其列为正交问题）。
- **静态依赖模板的内核/CRIU 版本耦合**：子状态依赖 DAG 依赖针对特定 Linux 与 CRIU 版本的离线人工/规则建模（`§3.2`、`§4`）。随着内核子系统（如 io_uring、新 namespace 或 cgroup 接口）演进，维护 shell/fill 与增量校验逻辑需要持续的工程适配，不过系统保留了回退常规 IS 路径的安全网。
- **监控窗口与核数的前提条件**：默认 1 s 采样 + 约 0.6 s 预传输意味着迁移前需要至少 1–2 s 的计划提前期（lead time），因此更适合规划内驱逐、碎片整理与负载均衡，而非毫秒级紧急故障倒换；此外，IS 并行修复与多线程传输依赖一定的空闲 CPU 预算（在 2 GB Redis 上 8 核接近最优，1–2 核受限时停机与 TTR 会明显回升，图 17）。
- **未覆盖非内存异构设备状态**：论文聚焦于 CPU/内存、内核隔离对象、overlay 文件系统与 TCP 连接，未涉及容器内 GPU 上下文（如 CRIUgpu 所关注）或裸 RDMA 应用连接本身（如 MigrOS 所关注）的迁移。

## 关联脉络

- **核心机制概念**：[[Container-Live-Migration]]、[[Staged-Reconstruction]]、[[Demand-Aware-Page-Completion]]、[[RDMA]]
- **关键系统与基线**：[[CRIU]]（重构起点与所有基准底座）、[[PCLive]]（流水线恢复 pre-copy 基线）、[[MITOSIS]] / [[CXLfork]] / [[TrEnv]]（在文中抽象为仅优化远程缺页路径的 RemotePF 对比基准）、[[MigrOS]]（互补工作：迁移容器化 RDMA 应用自身的连接状态）、[[Redis]] / [[Memcached]] / [[VoltDB]]（端到端评估载体）
