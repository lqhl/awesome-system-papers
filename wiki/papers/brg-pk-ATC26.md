---
type: paper
title: "brg-pk：面向 OpenBSD 的实用、经形式化验证的高吞吐内核锁"
full_title: "brg-pk: A Practical Verified High-Throughput Kernel Lock for OpenBSD"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857131.pdf]]"
source_md: "[[3828523.3857131.md]]"
tags: [kernel-lock, openbsd, mutual-exclusion, formal-verification, weak-memory-model, concurrency]
updated: 2026-11-29
---

# brg-pk：面向 OpenBSD 的实用、经形式化验证的高吞吐内核锁

> **原题**：brg-pk: A Practical Verified High-Throughput Kernel Lock for OpenBSD

## 核心问题与洞察

操作系统内核高度依赖锁保护共享数据结构，但在核数增多、NUMA 拓扑复杂及弱内存模型普及的背景下，内核互斥锁面临着比用户态锁更严苛的约束（§1、§2.1–§2.2）：
1. **不可睡眠与中断上下文约束**：OpenBSD 的 `mutex(9)` 需服务于硬件中断处理程序等非进程上下文，等待时不能调度让出（sleep/yield），必须在本地屏蔽相应优先级中断并自旋等待（§2.2）。
2. **极简内存占用与既有 API/ABI 约束**：OpenBSD 要求 `mutex(9)` 仅用**单个机器字**同时编码锁状态与持锁 CPU 身份（指向按对齐分配的每 CPU 数据结构指针），以便运行时调试检查，且调用方在 `mtx_enter` 与 `mtx_leave` 之间不携带额外节点上下文——这一约束直接排除了标准 [[MCS-Lock]] 与 [[CLH-Lock]] 等经典队列锁（§2.2、§4.1）。
3. **现有自旋锁在高核数下的扩展性崩溃**：OpenBSD 此前演进出 `spinlock`（OpenBSD 6.3）、`spinlockrd`（OpenBSD 7.6）和 `backoff`（OpenBSD 7.7）等实现，但在多核激烈争用少数内核互斥锁时仍出现严重性能退化甚至近似活锁——例如在 Apple Silicon 上构建 Rust 工具链耗时超过 24 小时，或在多用户线程循环调用 `sched_yield(2)` 时系统接近卡死（§2.2、§5.2.3）。

**核心洞察**：严格 FIFO 公平性（如 `ticket`、`k42`）在跨核与缓存层次结构中往往诱发不必要的跨核数据迁移；而从 WebKit 用户态 [[WTF-Lock]] 借鉴**停放队列（parking lot）**与**抢占插队（barging）**机制并做内核态改造，能够在保持单字锁结构与原 API 不变的同时兼顾高吞吐与低缓存行争用（§1、§3、§7）。更关键的是，作者在设计与实现中采用**分层解耦的形式化验证策略**（顺序一致性下用 [[Isabelle-HOL]] 做 rely-guarantee 证明 + 模型无关的指令级弱内存序屏障分析 + [[GenMC]] 对 C 实现做有界模型检测），将形式化工具融入内核锁开发迭代的“良性循环”（§1、§3.4、§4.4、§6）。

## 核心设计

`brg-pk`（barging/parking）将单字 `mutex` 编码为 `PID · Bit`（在 OpenBSD 实现中 `PID` 实为对齐的每 CPU 结构体指针，利用指针最低位作为 `contended` 标志位，`0` 表示空闲）（§3.1、§4.1，图 2）。相较用户态 WTF 锁的 4 种状态，`brg-pk` 将其精简为 **3 种状态**（空闲、无争用持有、有等待者持有），并将等待方式由 `yield` 改为在独立内存位置上自旋（§7）。

1. **三路径加锁流程（`mtx_enter`，§3.2，算法 1）**
   - **快路径（Fast path，a2–a3）**：无争用时执行一次原子 `cas(mtx, 0, self)` 将锁置为当前 CPU 标识（争用位为 `0`），成功即返回。
   - **中路径（Middle path，a4–a8）**：针对低争用短临界区，最多读取共享锁字 `40` 次，避免直接入队停放的开销；一旦检测到 `owner & 1`（已有线程进入慢路径）则立即跳出中路径，若中途读到 `mtx == 0` 则再次尝试 `cas` 抢锁。
   - **慢路径（Slow path，a9–a19）**：设置线程本地的 `waiter` 节点 `wtr` 并追加至全局 `parkingLot` 链表；随后进入 `repeat` 循环，先置 `wtr->wait = true` 并执行内存屏障（`a13`），再通过 `cas(mtx, owner, owner|1)` 向外界广播争用状态（`a14`）。若置位成功，线程仅在**各自独立的本地变量** `wtr->wait` 上自旋等待（`a16`），大幅降低共享缓存行颠簸；被唤醒或遭遇其他线程插队时，再次执行 `cas(mtx, 0, self)` 尝试夺锁，成功后从 `parkingLot` 移除节点（`a19`）。

2. **允许“插队”的解锁交接（`mtx_leave`，§3.3，算法 2）**
   - 解锁先通过快路径 `cas(mtx, self, 0)` 尝试直接释放（`r1`）；若失败，说明 `contended` 位已置 1，即有等待者处于 `parkingLot`。
   - 此时解锁方直接将 `mtx` 置为 `0`（`r3`），执行内存屏障（`r4`），再调用 `wakeFirst(parkingLot, mtx)` 将队列中第一个等待同一互斥锁的线程 `wtr->wait` 置为 `false`（`r5`）。
   - 在 `r3` 释放锁与 `r5` 唤醒队列首节点之间存在一个时间窗口，新到达线程或刚释放锁又重取锁的线程可在此窗口“插队（barging）”夺锁，由此形成以缓存局部性与高吞吐为优先的**“尽力而为（best-effort）”半公平策略**（入队后按 FIFO 唤醒，但允许队外插队，理论上存在饥饿可能）（§2.1、§3）。

3. **OpenBSD 内核工程化实现（§4.1–§4.2）**
   - **`parkingLot` 原子性实现**：以双向链表实现高效插删；其内部操作通过“屏蔽本地 CPU 全部中断（`intr_disable`）+ 简单 CAS 自旋锁”保护（§4.1）。虽然内部仍使用自旋锁，但临界区极短且每次最多仅唤醒一个等待 CPU 去竞争外层互斥锁，作者对比测试了读优化自旋锁与 MCS 锁均未获得更高性能。
   - **中断优先级屏蔽**：每个 `mutex` 初始化时绑定中断优先级级别，`mtx_enter` 在加锁前于本地 CPU 屏蔽对应优先级及以下中断，`mtx_leave` 在释放后恢复（§2.2、§4.1）。

4. **两级形式化验证与弱内存序分析（§3.4、§4.4、§6）**
   - **定理证明（Isabelle/HOL，§3.4）**：在顺序一致性假设下基于 rely-guarantee 方法机械化证明了 `brg-pk` 对任意线程数与任意加解锁次数的互斥不变量（式 1、式 2：一旦 `mtx.owner == pid`，环境步骤只能修改争用位而绝不能夺走所有权）。
   - **模型无关的弱内存序屏障放置（§6，图 6）**：将 `mtx_enter` 拆解为访存事件依赖图（`data` 边、`ctrl` 边及算法逻辑要求的 `logic` 边），识别出仅有的两处必须显式插入内部屏障的位置：`a13`（确保 `wtr` 初始化与入队严格先于向 `mtx` 写入争用位）与 `r4`（确保 `mtx = 0` 严格先于 `wakeFirst` 通知等待者）；另在获取末尾与释放开头设屏障以隔离临界区访存重排。
   - **C 实现有界模型检测（GenMC，§4.4）**：利用 OpenBSD 的 GCC `__sync_val` 回退实现，通过 Clang 编译为 LLVM IR 并接入 GenMC，在 RC11 内存模型下完成三类检验：临界区非原子自增无数据竞争、relaxed 读写跨临界区可见性、以及 `check liveness` 无死锁验证（受状态空间爆炸限制，覆盖 3 线程各 1 个临界区与 2 线程各 3 个临界区）。

## 关键证据

作者在 4 台跨架构硬件平台（表 1）上使用 `hyperfine`（每项至少运行 10 次，累计执行超 100 亿次加解锁）将 `brg-pk` 与 5 种基线锁（`spinlock`、`spinlockrd`、`backoff`、`ticket`、`k42`，表 2）对比，并结合 OpenBSD 真实生产反馈评估（§5）：

| 评估维度 | 硬件平台 / 负载配置 | 核心观测结果 | 论文定位 |
|---|---|---|---|
| **峰值争用平均吞吐** | 4 平台 × 7 类合成负载全核心满并发 | 在 R6415（AMD EPYC 7551P，32 核）、Ampere（Arm Altra Q80，80 核）和 Apple M1（8 核）上平均吞吐全面领先 5 种基线；高核数平台（Ampere 与 R6415）优势尤为显著，R630（双路 Intel Xeon E5-2637 v3，共 8 核）上与 `spinlockrd`/`backoff` 处于同一顶尖梯队 | §1、§5.2，图 1 |
| **高争用短临界区扩展性** | `inc`、`inc-padded`、`inc-wait` | 在 32 核 R6415 与 80 核 Ampere 上，`brg-pk` 在高线程数下仍维持稳定高吞吐（约千万至数千万 ops/s 量级），而传统 `spinlock`/`spinlockrd`/`backoff`/`ticket` 随线程数增加显著滑坡；长临界区与长非临界区负载 `inc-wait-wait` 下与公平锁表现相近 | §5.2.1，图 3 |
| **非均衡与变长临界区** | `inc-unbalanced`、`arc4random`、`arc4random-wait` | 单线程长临界区占主导（`inc-unbalanced`）及变长密码学调用（`arc4random`）下，`brg-pk` 在高核数平台保持最高或并列最高吞吐；`arc4random-wait` 下因绕过中路径，表现受具体微架构与等待分布交互影响较大 | §5.2.1，图 4 |
| **资源争用与饥饿压力测试** | `res`（持锁仅检查并抢占共享资源 `s->v`） | 极端测试插队可能引发的延迟返还问题：在 R6415（32 核）上 `brg-pk` 仍领先严格公平锁与非公平锁；但在 M1（8 核）上严格公平锁 `ticket`/`k42` 反超 `brg-pk`，证明公平性与微架构存在微妙交互 | §2.1、§5.2.2，图 5 |
| **真实世界构建工作负载** | Apple M1 Mac Mini 构建 Rust 工具链 | 旧版自旋锁耗时不可预测（常超 24 小时并看似卡死），切换至 `brg-pk` 后稳定在 **40 分钟以内**完成；自 OpenBSD 7.9（2026 年 4 月）作为默认 `mutex(9)` 发布至 2026 年 10 月，无任何性能退化报告 | §1、§5.2.3 |
| **上游代码集成与缺陷暴露** | OpenBSD 主线合入测试（含多架构） | 暴露并推动修复了两个潜伏的历史内核缺陷：① PowerPC64 上 `membar_enter` 误沿用仅序列化指令缓存的 `isync` 而非完整数据屏障 `sync`；② Alpha 架构上 `intr_disable` + `CPU_BUSY_CYCLE` 与 TLB shootdown IPI 所用互斥锁重入导致的死锁 | §1、§4.3 |

## 隐含假设与批判性分析

- **理论可饥饿性与特定工作负载退化风险**：`brg-pk` 放弃了严格 FIFO 公平性以换取缓存局部性与高吞吐，在理论上允许等待线程被反复插队而饥饿（§2.1、§3）。尽管在当前 OpenBSD 内核主要负载中未观测到饥饿问题，但 `res` 基准测试（图 5）表明在特定“轮询释放型”资源争用模式及 Apple M1 架构下，其整体进度仍可能弱于 `ticket` 与 `k42` 等严格公平锁（§5.2.2）。
- **固定中路径阈值与拓扑无关假设**：中路径硬编码自旋读取 `40` 次（`a4`），该经验常数与具体 CPU 微架构、NUMA 距离及临界区长度分布耦合，未引入如 Shuffle Lock 的队列重排或 [[FlexGuard-SOSP25]] 的抢占感知等更复杂的拓扑/过载调控机制（§3.2、§7）。在多路 NUMA 跨插槽深度争用场景下（本文仅测至单路 80 核 Ampere 与双路 8 核 R630，未包含大规模多路 NUMA 服务器），无区分的插队可能带来跨节点不均衡。
- **形式化验证与实际 C/汇编实现的语义鸿沟**：
  - Isabelle/HOL 证明基于**顺序一致性模型下的抽象伪代码**，仅验证了互斥安全性而未在定理证明器内机械化证明进度（无活锁/无饥饿）或整合弱内存模型（§3.4、§7）。
  - GenMC 验证通过 OpenBSD 的 GCC `__sync_val` 回退实现映射至 **RC11** 模型，而非直接验证各架构的内联汇编原子原语与真实中断/抢占交织（§4.4），且受限于状态空间爆炸，仅覆盖极小规模线程数（2–3 线程）。正如 PowerPC64 `isync` 缺陷所示，底层机器指令实现与抽象规范之间的错位依然可能成为隐患（§4.3）。
- **全局 `parkingLot` 内部锁的潜在瓶颈边界**：`parkingLot` 保护链表的局部自旋锁在“单核极高频进出慢路径且多锁共享同一 `parkingLot`”的极端情形下仍可能成为次级串行点，实际部署依赖于将锁分散映射至多个独立 `parkingLot`（§3.1、§4.1）。

## 关联脉络

- **直接技术源流**：改编自 WebKit 用户态高性能互斥锁 [[WTF-Lock]]（以及 Rust `parking_lot` 等停放队列实践），针对内核不可睡眠、单字结构及硬件中断上下文等约束进行了状态精简与自旋改造（§1、§7）。
- **经典内核锁与现代扩展对比**：与本文对比的传统公平锁 [[Ticket-Lock]]、[[K42-Lock]] 及经典不可直接适配 OpenBSD ABI 的队列锁 [[MCS-Lock]]、[[CLH-Lock]]（Linux `qspinlock` 与 `seL4` 采用）构成经典参照；文中亦将 Malthusian Locks（并发限制）、Shuffling 队列锁及 [[FlexGuard-SOSP25]]（基于 eBPF 检测锁持有者抢占）列为正交且可进一步融合的演进方向（§1、§7）。
- **核心概念与系统生态**：[[Kernel-Synchronization]]、[[Mutual-Exclusion]]、[[Weak-Memory-Model]]、[[Formal-Verification]]、[[Parking-Lot-Locking]]、[[OpenBSD]]、[[Isabelle-HOL]]、[[GenMC]]。
