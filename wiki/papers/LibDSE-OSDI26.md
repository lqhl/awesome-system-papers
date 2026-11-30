---
type: paper
title: libDSE：用分布式推测执行消除持久化执行的同步落盘开销
full_title: "Distributed Speculative Execution for Resilient Cloud Applications"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-li-tianyu.pdf]]"
source_md: "[[osdi26-li-tianyu.md]]"
tags: [durable-execution, speculative-execution, rollback-recovery, microservices, fault-tolerance]
updated: 2026-11-30
---

# libDSE：用分布式推测执行消除持久化执行的同步落盘开销

> **原题**：Distributed Speculative Execution for Resilient Cloud Applications

## 核心问题与洞察

Durable execution（Temporal、Azure Durable Functions、Beldi）把容错复杂度从开发者手里拿走：自动持久化状态、失败后无缝续跑。代价是**每个任务必须在启动下一个任务前同步落盘**（§2.1）——因为任务可能非确定，若 replay 产生不同输出就会 spawn 出不同下游任务，分叉后互相冲突即出错。于是这类系统的**累积延迟开销随任务图深度线性增长**，而这恰好与「把应用拆成更多微服务/更细粒度 serverless」的趋势相反：**分布越细，同步持久化越频繁越昂贵**（§1）。

libDSE 把**抽象**与**物理执行模式**解耦：开发者仍按同步持久化语义写代码，运行时在无故障路径上**透明省略落盘**、让服务之间推测通信，失败后由运行时修复状态。要保住原语义只需两条性质：**Recoverability**（不一致最终被修复）与 **Failure Transparency**（客户端永远观察不到失败引起的不一致）（§2.1）。因此 DSE 本质上是**基于回滚的恢复系统**（[42]），必须解决依赖跟踪、可恢复性判定、跨参与者回滚编排三件事。相比旧方案有两个新难点：旧方案假设存在**共享状态**，参与者只做本地推测；而现代应用是 shared-nothing 消息传递，推测必须跨越**通道两侧两个独立且都会失败的实体**。其次，回滚会与客户端逻辑交错竞速，除非客户端时刻同步防范回滚。

系统模型（§2.2）：组件 fail-restart（可丢 volatile 状态，有界时间内重启并从已持久化状态恢复）；可靠点对点通道（TCP）、允许分区；每个组件有**私有**持久存储且**不能访问他人存储**；不考虑 Byzantine。适用边界写得很清楚（§2.3）：收益来自「串行持久化主导」的负载——事件流水线、跨服务事务、深工作流；对计算密集（agentic 探索、视频转码）或浅层 CRUD 收益递减甚至可忽略。

## 核心设计

### 1. 编程模型：StateObject + action + sthread + barrier（§3，表 1）
- **StateObject**：状态容器，开发者实现 `Persist(ver, meta, cb)`（**异步**，发出写即可返回）、`Restore(ver)`、`ListVersions`。框架保证 `Persist`/`Restore` 互不并发、且不与 action 交错；`Restore` 同时承担「崩溃重载」与「响应回滚」两义，建议用多版本 [34,65,67] 只回退到指定版本以加速。
- **action**：用户定义的原子块，相对 `Persist`/`Restore` 互斥但彼此可并发。若 `StartAction(header)` 返回 false，说明发送方已被回滚，消息必须丢弃。
- **sthread**：从 StateObject **detach** 出来的轻量线程，携带创建时刻的推测状态。长动作占着 action 会**阻塞持久化进度乃至死锁**，sthread 让异步/长时操作离开原子块继续跑；回滚时它可短暂存活，但它是**独立参与者**，只能经消息传递与父方交互，于是父方简单拒收其消息即可让它终止。
- **barrier**：类似内存栅栏，阻塞到该 sthread 收到的所有东西都变成非推测；只有 sthread 能调用。给用户返回响应前必须过 barrier，因此外部只能看到已提交结果。
### 2. 协议：依赖图 + 边界 + 回滚（§4）
借用 Distributed Prefix Recovery（DPR，[57]）但修掉两处不匹配（§4.1）：DPR 的 client–server 刚性划分（客户端不参与回滚，恢复后的「失忆」客户端甚至缺少处理回滚所需信息）→ libDSE 把所有组件都建模为**有状态的消息传递 peer**，因为编排器的控制流本身就是必须参与回滚的状态；DPR 依赖有状态协调者 + 外部数据库（无故障路径上多一次同步持久化）→ 改为**确定性无状态协调者**，真值取参与者集体的已持久状态。

- **依赖图顶点 = recoverable point**，由 `(StateObject id, 全局失败计数器, 本地持久化计数器)` 唯一标识；顶点从 volatile 变 persistent 当且仅当底层 StateObject 持久化了它。**边 u→v 表示「u 单独恢复而 v 不恢复就会不一致」**，来源是同一 StateObject 内的先后序，或「u 消费了源自 v 的消息」。关键选择：**依赖在消息被消费时建立，而非数据读写时**——编排器从未读写 A 的状态，但它「基于 A 的确认决定调用 B」，于是 B 的调用只有在 A 的确认可恢复时才可恢复（图 6），控制流依赖与数据依赖被统一处理。
- **Recoverable Boundary**：图的一个割，其内顶点未来任何失败都不会回滚；在图论上是**闭包**（全 persistent 且无指向非 persistent 顶点的边）。只有落在边界内的消息才能对外暴露——这就是 failure transparency 的实现方式。
- **Commit Ordering Rule**（定义 4.1）：A 的第 x 个持久点只接受来自 B 第 m 个持久点、本地计数器 n 的消息，当且仅当 **x ≥ n**；否则运行时**阻止 action 开始**（同时透明发出 `Persist` 推进本地计数器，调用返回即可继续，不必等真正落盘）。这是防**多米诺效应**的核心：它保证计数器 ≤ k 的集合构成闭包，从而回滚**有界**——某参与者丢失超过 k 的状态时，其它人只需回滚到自己越过 k 的位置。代价是「通信频繁的参与者被动同步」。
- **Recovery Partition Rule**（定义 4.2）：A 的第 x 个持久点只接受 B 第 m 个持久点的消息，当且仅当 **x = m**；m < x 丢弃、m > x 延迟。这隔离「恢复前/恢复后」两个世界。
- **共识**：全局失败计数器由 leader 在持久日志上单调分配；未被影响的顶点只需**改名**到新计数器，无需真回滚。**sthread** 不出现在图里，但携带依赖集合，发送时整体写进 header、接收方合并成入边，在每次 barrier 或 merge 时清空以防无界增长（barrier 是静默点，故安全）。
- **协调者**：无状态、背后是持久日志（Raft 或可靠云存储）。因为**图的已持久部分不可变**，在旧视图上找到的边界在新视图上一定仍可恢复，故无故障路径上无需持久化决策，重启后重算即可。回滚时删掉未报告为 persistent 的顶点、反复删到无悬挂边，并把失败序号与回滚动作**同步持久化**后才广播。协调者自身恢复需重放日志并向所有参与者索取本地图片段，且在全部响应前不能回答边界查询。

### 3. 实现：speculative log 模式（§5）
核心运行时 + 协调者约 **4000 行 C#**；gRPC 拦截器自动插入 action 边界、用 HTTP header 透传元数据、并按「有无特殊 header」判断对端是否启用推测（外部用户会把推测服务当普通端点，于是自动加 barrier）。action 用共享锁、Persist/Restore 用排他锁，以**偏向锁**（[40,58,59,68]）提升扩展性；依赖图更新随本地持久化（如每 10 ms）**批量异步**上报。

最可复用的模式是 **speculative log**：以 append-only 日志为真值、内存状态为物化视图，把日志改成推测的、用 libDSE 客户端访问即可——`Persist` 时在日志尾追加携带元数据的 commit record，恢复时扫描到指定 record 截尾，回滚时用内存缓存偏移避免重扫。其上：KV（改 FASTER，约 400 LoC）、工作流（改 DARQ，约 200 LoC）、事件 broker（约 800 LoC，主要是 gRPC streaming 胶水）、2PL+2PC 事务存储（约 2000 LoC，因从零实现 TPC-C 存储过程）。

## 关键证据

环境：Azure，AKS 集群 **10 台 Standard_D8s_v3** + premium LRS SSD，gRPC/ASP.NET，默认 **group commit 10 ms**；微基准用两台 D32s_v3（32 vCPU / 128 GB）。三个应用：TravelReservations（DeathStarBench 式 saga，对比 Temporal 跑在 Azure 托管 Cassandra + CosmosDB 上）、EventProcessing（DARQ 的 search-trend-alert，三阶段，50k events/s、120 s）、TwoPhaseCommit（4 个 shared-nothing 分片、100% 分布式事务的改造 TPC-C，对比 Orleans 的**纯内存**事务框架且手工对齐分片）。

- **端到端延迟**：TravelReservations 中基线延迟随服务链变长**线性增长**（累积同步持久化），libDSE 只因 RPC 微增，长工作流上低**一个数量级**（图 8a，10 workflows/s 稳态）。固定 3 服务链提高到达率时，推测版支撑更高持续吞吐——传统引擎在高负载下变 CPU-bound，因为大量工作流实例**同时阻塞在同步持久化**上，各自消耗线程状态、栈帧等上下文成本；libDSE 快速完成工作流，把在飞阻塞上下文数量压下去。
- **事件处理**：50k events/s 下延迟大幅下降（图 9 上两图）；更关键的是**写盘字节量显著下降**，因为完全在推测窗口内「生成即被消费」的短命中间结果**从未落盘**，且 group commit 间隔越大节省越明显（图 9 下）。这与「间隔越大失败时丢的中间态越多」是同一枚硬币，但用户数据在摄入时即持久化，故不增加用户可见的数据丢失。
- **两阶段提交**：非推测版本的提交延迟明显**聚集在 10 ms group commit 的整数倍**（少数「幸运」事务恰在上一轮末尾而接近 10 ms），推测版让各阶段与 I/O 重叠，**多数事务在 20 ms 内完成**（约一轮 group commit + RPC），并超过纯内存 Orleans 配置（图 10）。
- **恢复**：真实故障——30 s 处 kill 一个 K8s 事件节点，推测与非推测恢复都约 **10 s**，瓶颈是容器编排而非协议；模拟故障（立即全员回滚、不重启容器）注入 4 次独立故障后系统快速稳定，延迟尖峰为**数百毫秒**级；2PC 回滚会激进中止可能依赖失效状态的在飞事务，但整体中止率仅上升 **0.3%**。
- **开销**：libDSE 协议本身使峰值吞吐下降 **不到 5%**、延迟增加可忽略；但**用 gRPC 拦截器**实现时峰值吞吐下降约 **25%**（HTTP header 操作等），故提供手写 header 的版本（图 13）。三个原语（local-action / send-receive / detach-merge）单机可支撑**每秒数百万次**操作，action 原语到 **16 线程**无退化（图 14）。
- **协调者扩展性（图 15）**：无推测依赖的本地提交中位延迟恒定约 **2 ms**；8→64 个服务时中位与 p95 平滑增长、中位保持在一个 5 ms 视图刷新周期内。单个协调者通常足以处理高吞吐负载的元数据流量。
- **工程成本（表 2）**：speculative log 仅约 **200 LoC** 包装、**未改动日志本体**；KV 400、工作流 200、broker 800、事务 2000（后者主要与推测无关）。

## 隐含假设与批判性分析

1. **「一个数量级」是链深 × 每跳持久化延迟的乘积效应，不是普适常数**：所有实验都在 group commit = 10 ms、premium LRS SSD 下。若底层持久化只有几十微秒，或链深只有 2–3 跳，收益会塌缩到个位数百分比。作者在 §2.3 已承认浅 CRUD 收益「按比例更小」，但正文从未给出「等效收益的 (链深 × 每跳落盘延迟) 门槛」。
2. **与 Temporal 的对比混合了技术栈差异**：Temporal 跑在托管 Cassandra + CosmosDB（跨网络多次往返），libDSE 跑在同一 AKS 节点的本地 premium SSD。虽有 speculation-disabled 版本做部分隔离，但正文只给定性描述、没有给出「关闭推测版 vs Temporal」的具体数字，因此「一个数量级」里多少来自推测、多少来自把远端存储换成本地盘，无法从文中数字厘清。
3. **回滚粒度为 recoverable point，作者明确接受 false sharing 但未量化尾部成本**：一个 recoverable point 内的所有更新与消息被一起抹掉，即便只有一条被污染；高 fan-out 编排器上一次故障可能连带丢弃大量无关工作。文中只有 2PC 上 +0.3% 中止率这一个数字（事务口径），缺事件处理场景的回滚工作量与「故障率 × 回滚放大」曲线。
4. **Commit Ordering Rule 把分布式同步又请了回来**：对通信极密的微服务对，推测窗口可能退化为与基线相近的同步节奏，抹平收益。三个应用都是**链式**（低扇出、单向往返）结构，恰是这条规则最友好的拓扑。
5. **failure transparency 依赖 barrier，而 barrier 恰落在最关键的位置**：与不可回滚的外部组件（支付 API、共享 SQL）交互必须过 barrier，跨越它的推测被放弃；作者把这包装成「可增量采用」的优点。但对电商结算这类负载，**支付调用就是用户可见关键路径**，barrier 一放收益就被砍在支付点之前。TravelReservations 只测写入部分并明确排除读操作，也让「用户可见延迟」的证据弱于摘要表述。
6. **单协调者与适用面**：协调者失败虽保正确性，但「在全部参与者上报前不能回答边界查询」，意味着**对外结果的可见性推进被暂停**（内部执行仍可继续），论文以「通常一个实例足够」带过，无故障期间的对外延迟测量。另外，该模型对**最终一致系统（Dynamo 风格）明确不适配**，而这正是大量生产 KV 的形态；只支持 C#/.NET + gRPC/ASP.NET 也限制了多语言微服务 adoption。
8. **故障相关性未讨论**：核心论点是「只要推测单元比被故障打断更可能成功，交换就值得」。但在机架级/电源域级相关故障下一次事件会让**全集群同时回滚**，工作丢失与恢复风暴是乘性的——这正是云上最常见的失败形态之一（也恰是标题所称 resilient cloud applications 的场景）。文中故障注入为单节点 kill 与独立模拟故障，没有相关故障实验。

## 关联脉络

- **持久化执行谱系**：Temporal [10,30]（术语来源与最强基线）、Azure Durable Functions [8]、Beldi / DBOS [12,50]（建在分布式事务 DBMS 上，改写更激进）、Ambrosia [4,45]、Olive [69]（服务状态与编排状态并入统一存储以去掉幂等要求）、**ExoFlow** [78]（OSDI'23，用 deterministic/rollback-capable 标注绕过同步持久化，是最直接竞品；libDSE 的差异化在于不依赖确定性）。
- **推测与共享日志**：Boki [48]、Halfmoon [66]、**SpecLog** [35]（OSDI'25，在单个共享日志的**排序层内部**推测；libDSE 与之互补——在**独立日志之间**推测）；Orleans 的 early lock release [3,39,41,44] 概念最近，但只作用于其事务 worker。
- **回滚恢复与实现底座**：Elnozahy 综述 [42]（定位母体）、Chandy-Lamport 快照 [37]、Time Warp OS [47]（逻辑时间推测，目的在同步）、Speculator [62] 与 xsyncfs [63]（文件系统侧推测，但假设共享状态）；FASTER / FasterLog [18,36,65]（speculative log 的载体，也是 Orleans、Durable Functions、Garnet 的后端）、DARQ [56]（事件处理基线）、[[Kubernetes]]。
- **同批次相关论文**：[[Arca-OSDI26]]（以 continuation 为中心的持久化计算抽象，同一命题的另一种切法）、[[Holmes-ProcessSnapshot-OSDI26]]（进程快照缩短冷启动，与「用更快恢复替代每步持久化」同源）、[[Incr-OSDI26]]（重执行加速，是回滚后重做的替代优化路径）、[[SPADE-OSDI26]]（同样是「用宽容换延迟」，但作用在批作业调度层）、[[Aletheia-OSDI26]]（微服务数据完整性违规检测，正好是本文 failure-transparency 保证失效时的对偶问题）。
