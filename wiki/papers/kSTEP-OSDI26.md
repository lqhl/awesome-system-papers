---
type: paper
title: kSTEP：Linux CPU 调度器缺陷的系统刻画与确定性测试平台
full_title: "kSTEP: Characterization and Deterministic Testing of Linux CPU Scheduler Bugs"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-cao.pdf]]"
source_md: "[[osdi26-cao.md]]"
tags: [cpu-scheduler, kernel-testing, deterministic-execution, fuzzing, linux]
updated: 2026-11-30
---

# kSTEP：Linux CPU 调度器缺陷的系统刻画与确定性测试平台

> **原题**：kSTEP: Characterization and Deterministic Testing of Linux CPU Scheduler Bugs

## 核心问题与洞察

Linux CPU 调度器从 15k LoC 增长到 50k LoC（15 年间），却长期处于「测试极度不足」的状态：Linux Test Project 的 CFS 类别只有 3 个测试，对应的却是 CFS 的 30k LoC（§2.3）。实践中的替代手段各有硬伤——benchmark 只能看到性能下降而无参考输出、噪声大且不可复现；LinSched 模拟器缺少 SMP 支持并自 Linux v3.3 起停止维护；形式化验证（Ipanema 等）只覆盖极简策略或极小代码段。

论文提出一个被前人忽略的二分法（§2.2）：调度器正确性有**两层**期望。
- **功能缺陷（functionality bug）**：违反严格保证——崩溃/挂起、亲和性不被遵守、任务无法唤醒、Deadline 任务在其窗口内拿不到约定 CPU 时间。这些至少有明确的外部信号。
- **策略缺陷（policy bug）**：实现与「意图策略」不一致，但系统「功能正常」。外部用户看到的只是性能异常，而性能异常本身不能证明有 bug，因为策略权衡也会降低性能——因此策略缺陷**没有可自动判定的 oracle**，除非检查调度器内部状态。

作者对 2020 年以来 mainline 与 stable 分支 `kernel/sched/` 的 **232 个 bug-fix commit** 做了全文人工分类，得出 12 条结论（§3），其中最关键的几条互相咬合，构成了工具设计的动机：

1. **重要但静默**：仅 **15%** 表现为崩溃或挂起；**47%** 是实现与策略的错位，**26%** 是静默的功能违反；**73%** 的 bug 不产生任何 warning（图 7）。Core 组件占近一半 bug；Fair 的策略缺陷比例高达 **70%**（§3.4）。
2. **难触发**：**75%** 的根因是状态更新错误或逻辑错误（图 11）；**90%** 需要特定工作负载行为，**54%** 依赖调度器属性配置（24% per-task / 16% cgroup / 4% system-wide / 8% 跨类交互），**28%** 无法仅由用户态行为触发，还必须叠加内核事件（10% CPU hotplug、4% kthread、5% 其它）或特殊 CPU 属性（5% NUMA、5% 非对称核、2% 其它）（§3.7，图 12）。
3. **实践几乎不补偿**：**45%** 的 bug 在主线潜伏超过一年，**5%** 超过十年（图 5）；**61%** 的运行时暴露 bug 从报告到修复没有任何触发序列；只有 **22%** 的用户提交补丁被开发者真正复现并验证（§3.5）；修复后的预防动作以「什么都不做」为主导，最常见的是加一行注释，几乎不补单测/warning/tracepoint（图 10）。

论文用 Bug #2（bbce3de）刻画这一困局：用户报 null-pointer deref，双方往返 **25 封邮件**、历经一个月远程调试，最终靠用户自己拼出一条复杂失败路径提交补丁并被合并——**bug 从未被复现，修复从未被验证**（图 3）。

**核心洞察**：调度器的输入不是「事件序列」而是「带时间戳的事件序列」。调度器状态随每个 tick 连续演化，事件时机的微小偏移会改变后续所有状态转移（Bug #1 只在 waker 的 runqueue 满足 `nr_queued > nr_running` 的狭窄瞬态窗口内触发）。因此调度器测试必须同时具备**对事件时机的细粒度控制**与**无噪声的确定性重放**，这两点现有 record-and-replay 工具做不到——它们会连噪声一起录下来，导致 trace 不稳定，无法跨相似输入或跨内核版本比较（§4）。

## 核心设计

kSTEP 是「内核调度器测试平台」：用户写一个 **driver 程序**，在其中以命令式 API 编排事件序列；driver 编译进 kSTEP 内核模块，在受控 CPU 上按序派发事件（图 13）。设计原则有五条：时序精确、控制面丰富、无噪声确定性、保真（不直接改调度器状态，只走正常内核代码路径）、可移植（**不改内核源码**）。

### 1. 受控执行：四类事件 + 显式 tick（§4.2，表 3）

- **用户态任务事件**：创建、唤醒、暂停、pin CPU、改调度类/优先级、freeze。多数通过向用户态程序发信号实现，被控进程本身不含任何负载逻辑，只在一段忙碌循环里等待信号——从而消除「执行速度不可预测」这一变数。
- **内核子系统事件**：driver 跑在内核模块里，可直接调用任意导出函数，因此可建 cgroup、起 kthread、做 CPU hotplug——这正是用户态测试无法触及的 19% 触发条件。
- **显式调度 tick**：这是 kSTEP 的关键原语。`tick_repeat(n)` 推进 n 次逻辑时间；`tick_until(predicate)` 反复注入 tick 直到谓词成立，让测试者在**瞬态状态上精确停住**再插入目标事件。实现上通过推进 mock clock、向各受控 CPU 发 IPI 调用 tick 函数、并等待所有 CPU 完成 tick 与调度 softirq 排空，保证进入下一事件前全局状态一致（§4.4）。
- **CPU 属性事件**：拓扑、capacity、频率可被 driver 直接设定，从而用一台机器模拟 chiplet、sub-NUMA clustering、非对称核等 28% 的硬件相关触发条件。

图 14 的 driver 就是最小样例：建 cgroup 层级 → `tick_until` 到达「Task 1 合格但 g0/g1 不合格」的瞬态 → 迁移任务使 cgroup 实体延迟出队 → 销毁 g1 → 给 g0 设 weight 106 触发 vruntime 溢出 → 唤醒 Task 2 观察饥饿。**20 个事件**复现了开发者一个月未能复现的 bug。

### 2. 确定性执行：只控制三个真正的噪声源（§4.3）

作者没有采用「全系统 record-and-replay」，而是论证调度器的不确定性只来自三处，逐一消除即可：

| 噪声源 | kSTEP 的处理 |
|---|---|
| 时钟 | mock `sched_clock` 与 `jiffies`，在所有受控 CPU 完成 tick 后统一推进 |
| 噪声活动 | 自定义最小 PID 1 用户态 init；把**所有**中断、RCU 回调、workqueue worker 重定向到 CPU 0 |
| 初始状态 | driver 执行前重置 runqueue 负载估计、per-task vruntime、各 sched domain 的负载均衡代价计数 |

这一「只处理必要不必要」的取舍是论文最漂亮的工程判断：全系统重放会因为连噪声一起录制而不稳定（作者明确点出这一反直觉结论，§1），而只针对调度器状态做白盒重置反而能得到「相同输入必得相同 trace」的强保证，且无需修改内核源码。

### 3. 在 kSTEP 之上构建的两件工具（§5）

- **确定性执行路径 tracer**（§5.1）：用 LLVM SanitizerCoverage 在调度器控制流边上插桩，`addr2line` 符号化；对每个 kSTEP 事件**按参与任务分别报告 PC 路径**（waker 路径与 wakee 路径分开），只记录受控 CPU（CPU 1–N），CPU 0 仅在执行 kSTEP 事件时记录——这两条过滤规则是 trace 无噪声的关键。
- **覆盖率引导 fuzzer**（§5.2，图 15）：host 端 manager + 多 worker，每个 worker 一个全新 QEMU。三个设计点：① **交互式输入生成**——fuzzer 跟踪任务状态机（running/runnable/blocked/frozen），只在合法状态下生成事件（如只允许 running 任务 fork），大幅降低无效输入；② **按事件粒度收集覆盖率**——因此 manager 能精确定位是哪个事件带来了新覆盖；③ **split point 式变异**——把带来新覆盖的事件标为断点，worker 确定性重放到该断点再生成新的短序列，这正是确定性带来的能力，非确定性下同一前缀会到达不同状态。此外，`tick_until(predicate)` 让「等待某个不变量被违反」成为可自动化的搜索目标。

实现规模：内核模块 **约 1.5k LoC**，用户态 init + 受控任务 **约 150 LoC**；用 ftrace 观测调度器内部函数、用 kallsyms 解析私有函数地址，所以**不改内核源码**；持续测试覆盖 v5.15/v6.1/v6.6/v6.12/v6.18 与写作时的最新 v7.0，x86_64 与 arm64 结果一致（§4.4）。

## 关键证据

实验在 2× Intel Xeon Silver（各 10 核）、Ubuntu 24.04 上运行 QEMU；对每个 bug checkout 修复前与修复后两个 commit 各跑一次（§6）。样本为跨组件、跨可观测性、跨触发类型的 **7 个 bug**。

- **触发成本**：每个复现器**至多 20 个事件、47 LoC**；除一个需要 20k 任务的用例外，其余最多需要 5 个任务；执行只需数秒，而非数小时的 benchmark（表 4）。Bug #2 从「30 天、25 封邮件、未复现」压缩到 20 个事件。
- **自动化触发**：fuzzer 单轮跑 **24 小时**；大多数 bug **1 小时内**触发；最难的是 Bug #2（需要「任务合格但其祖先 cgroup 实体不合格」的组合条件），需 **8 小时以上**；Bug #6 需要 20k 线程，超出当前 fuzz 规模（§6.1）。
- **新 bug**：用 kSTEP 发现 **4 个此前未知的 bug**并上报（2 个手写 driver、2 个 fuzzer），其中 **Bug #8 证明 Bug #1 的上游修复不完整**——`wake_affine_idle` 修了，但两阶段唤醒的第二阶段 `select_idle_sibling` 仍在用 `nr_running` 而非排除 delayed-dequeue 任务的有效可运行数（§6.3）。
- **可观测性与影响量化**（图 16，表 4）：Bug #1 中 wakee 被放到远端核，CPU-bound 场景首个迭代慢 **3×**、需约 **40 ms** 才恢复，cache-bound 场景跨 socket 访问父任务数据慢 **3×**；Bug #5 中 RT 任务睡眠导致 `util_avg` 骤降、约 **500 ms** 后才恢复（可误导 frequency governor）；Bug #6 中 20k 任务 pin 到单核使其它 CPU 的 rebalance 从 **1 µs** 涨到 **2.5 ms**，每约 **200 ms** 浪费约 **4 ms** CPU 时间，修复加了「检查任务数硬上限」；Bug #4 的冗余均衡每 130 ms 浪费不到 **1 µs**，影响很小但确实存在；Bug #7 仅有一 tick 误差，几乎无影响——论文诚实地把影响量级差异很大的 bug 都列出来，避免了「所有 bug 都很严重」的夸大。
- **确定性验证**：图 16 中 buggy 与 fixed 两条曲线在触发点之前**逐 tick 完全重合**，触发后清晰分叉；Bug #4 中除 CPU 4 外每次均衡尝试与任务迁移都发生在相同时间戳（§6.2）。

## 隐含假设与批判性分析

1. **事件序列串行化 ⇒ 结构性放弃并发 bug**：driver 派发的事件是串行的（§4.1 局限）。作者以「并发类根因只占 12%」为其辩护，但这 12% 恰恰是最容易导致崩溃/挂起、也是 [[Linux]] 社区最重视的一类。更深的问题是：**串行事件模型无法覆盖「两个 CPU 同时做均衡决策」这类竞态**，而这类竞态在现代调度器中并不罕见（尤其在 EEVDF + delayed dequeue 之后）。要覆盖它，driver 需要真正的多 CPU 并发原语与相应的确定性控制，而论文的确定性机制（中断全部重定向到 CPU 0、逐 CPU 排空 tick）本质上与之冲突。
2. **「策略正确性」的 oracle 仍要靠人写不变量**：kSTEP 提供的是「可控 + 可复现」，而不是「可判定」。§6.1 中 fuzzer 的每个目标 bug 都需要作者**手工编码一个不变量**（如「一个调度组内至多一个指定核调用均衡」），然后人工判断每次违反是真 bug、误报还是新异常。这意味着扩展到数百个策略属性时需要为每一条写形式化的 soft 期望，而论文在 §5.3 把这部分工作推给了「未来」——LLM agent 生成 driver、自动异常检测。因此「kSTEP 让策略 bug 可测」的强度应打折为「kSTEP 让策略 bug 的人工测试从数小时降至数秒」。
3. **QEMU + mock 时钟的保真边界**：所有 CPU 属性（拓扑、capacity、频率）都是软件模拟，mock 掉的 `sched_clock`/`jiffies` 也改变了调度器看到的真实时间尺度。论文声称「保真」（不直接改状态、只走正常代码路径），但**频率与真实硬件行为**（如 DVFS 响应、真实 SMT 争用、真实 NUMA 延迟）并未被验证。对 Bug #5、Bug #11 这类依赖 `util_avg` 与 capacity 的 bug，模拟值能否代表真实硅片上的数值，论文没有给对照实验；也没有给出「kSTEP 上不触发但生产上触发」的反例统计。
4. **32 位/小规模 fuzz 覆盖不到长尾**：Bug #6 因需要 20k 线程而无法触发（§6.1），说明 fuzz 规模与真实生产规模之间仍有数量级差距。而 §3.7 显示 10% 的 bug 需要 CPU hotplug、5% 需要 NUMA、5% 需要非对称核——这些组合是**跨属性笛卡尔积**，交互式生成虽然减少无效输入，但对「多属性联合」的探索效率仍未量化，论文只给了单 bug 的 time-to-trigger，没有给覆盖率的增长曲线或与随机 fuzz 的对照。
5. **分类与统计的口径**：232 个 bug 由「一位作者」逐一分类（§3.1），已自承有 observer bias；筛选依赖 `Fixes:<SHA>` 与关键词，会系统性漏掉「修了但没标 Fixes」的补丁——而这类补丁往往是静默策略修复，恰是论文最关心的类别，因此「47% 是策略 bug」是下界还是上界论文未讨论。另外 Finding 3（多数修复被正确 backport）与 Finding 9（修复几乎不附带任何预防措施）并列时容易误读为「社区流程健全」，实际上两者是同一件事的两面：backport 靠人肉勤奋，而非测试护栏。

## 关联脉络

- **与 OSDI 2026 同批的测试/验证工作**：本批次 [[Mimesys-OSDI26]]（从资源用量 trace 生成逼真的可执行测试环境）与 kSTEP 都面对「真实负载难以复现」的问题，但 kSTEP 走的是**受控注入**而非**轨迹合成**；跨批次的 [[UCSan-OSDI26]]（编译式欠约束执行引擎）、[[Incr-OSDI26]]（增量重执行）、[[He-NeuroSymbolic-Verification-OSDI26]]（神经符号证明生成）则代表从「重执行加速」与「形式化证明」两个方向逼近同一目标。kSTEP 的位置很清晰：它不证明正确性，而是把「触发」这一前置条件变得廉价。
- **内核并发 bug 检测谱系**：SKI（OSDI'14）用系统化调度探索找内核并发 bug，kSTEP 在**正交**维度上工作——它不操纵线程交错，而是操纵**被测试调度器自身可见的事件时序**；两者可以叠加（论文在 §7 明确指出这一正交性）。
- **record-and-replay 谱系**：应用级（CoreDet、Grace、Parrot）与全机级（ReVirt、PANDA、Antithesis）replay 的共同短板是「录下噪声 ⇒ 不可比」；kSTEP 的贡献是把「需要控制的非确定性」缩减到三个具名因素（时钟、噪声活动、初始状态），从而绕开全系统录制的成本。
- **概念关联**：[[Fuzzing]]（覆盖率引导 + split point 变异 + 交互式输入生成是本工作的方法学骨架）、[[Formal-Verification]]（Ipanema 与 Lawall 等的验证路线是本文的互补基线）、[[Static-Program-Analysis]]（策略 bug 目前主要靠 code review 发现，Finding 7 量化了这条路线的脆弱性）。
- **对上层系统研究的意义**：调度器策略 bug 会直接污染以 [[Linux]] 为底座的云/容器/微虚拟机实验结论（CoreOS 报告 50% Web 应用性能损失，某生产 Hadoop 集群每周 30% 节点挂起，§1）。kSTEP 的 `tick_until` + 确定性 trace 实际提供了一个「调度器行为差分测试」的基础设施，可用于验证 [[Firecracker]]、[[Kata-Containers]]、[[Kubernetes]] 场景下 CPU 配额与亲和性语义是否真的被调度器尊重。
