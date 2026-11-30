---
type: concept
title: 形式化验证
aliases: ["Formal Verification", "SMT Solving"]
tags: [formal-verification, smt-solving, theorem-proving, model-checking, static-verification, systems-verification]
updated: 2026-11-30
---

# 形式化验证 (Formal-Verification)

在现代计算机系统中，从指令集内存一致性模型、操作系统内核同步与 JIT 编译扩展，到分布式数据库事务隔离、数据中心网络配置乃至 AI 自主生成的 GPU 内核，系统复杂度早已超越人工代码审计与常规测试的覆盖边界。**形式化验证（Formal Verification）**与基于约束求解的静态检验技术通过将系统行为、规约（specification）与安全不变量映射到严格的数学逻辑或可执行状态空间模型中，在系统部署或执行前提供确定性的正确性保证或精确的反例定位。

然而，在真实系统工程中，“绝对数学完备性”与“工业级可扩展性/开发成本”之间长期存在尖锐矛盾：纯定理证明往往需要数千行高门槛人工推导且难以直接覆盖底层 C/汇编与微架构细节；全语义 SMT 求解在面对万台级网络或超大规模事务历史时极易遭遇组合爆炸与超时；而传统验证器冗长晦涩的报错也使其难以融入现代自动化调优与 AI Agent 闭环。ATC 2026 的六项代表性工作（[[UniMM-ATC26]]、[[BPF-Ext-ATC26]]、[[brg-pk-ATC26]]、[[Boomslang-ATC26]]、[[Shi-AIKernelDSL-ATC26]]、[[Astragalus-ATC26]]）分别处于这一设计光谱的不同位置，集中展现了当代系统验证如何通过**分层解耦、中间表示抽象、轻量级静态拦截与验证/仿真协同**在严格性与实用性之间取得突破。

---

## 核心问题空间

系统软件中的形式化验证与静态检查需要同时应对四类交织的工程瓶颈：

1. **规格构建门槛高且跨实现难以对齐**：例如弱内存模型（[[Memory-Consistency-Model]]）的公理化 Cat 规约动辄上千行，手工编写极易出错，且不同 ISA 间的关系定义互不兼容，导致跨架构二进制翻译与硬件合规性测试长期依赖人工经验（[[UniMM-ATC26]]）；在数据库隔离性检查中，不同隔离级别与厂商变体（如 `SELECT FOR UPDATE`、物理删除与重复值）往往迫使研究者为每种语义从零重写编码（[[Boomslang-ATC26]]）。
2. **可信计算基（[[TCB]]）膨胀与模型–代码鸿沟**：在操作系统内核等安全关键路径上，任何引入复杂优化逻辑（如在 [[eBPF-Verifier]] 中加入复杂 JIT 优化）的做法都会急剧放大 TCB 并引入漏洞（[[BPF-Ext-ATC26]]）；而即便在抽象数学模型中完成了互斥或顺序证明，真实多架构 C/内联汇编实现与弱内存序硬件行为之间仍可能出现致命错位（如 PowerPC64 上 `isync` 误用与 Alpha 中断重入死锁，[[brg-pk-ATC26]]）。
3. **NP-Complete 组合爆炸与状态空间墙**：将分布式网络控制面协议编码为 Z3 SMT 约束时，仅 45 节点 fat-tree 网络就会产生 7,900 条约束，规模稍大即触及超时（[[Astragalus-ATC26]]）；黑盒事务隔离检查本质上属于 NP-complete 问题，随着未知版本序与 read-from 歧义增长，求解耗时呈超线性飙升（[[Boomslang-ATC26]]）；无界并发代码的有界模型检测同样受限于线程与步数爆炸（[[brg-pk-ATC26]]）。
4. **验证反馈与自动化生成工作流脱节**：当修补者或生成者从人类专家转向高频搜索或 LLM Agent 时，验证器不仅需要“拦截错误”，还必须提供低 token 成本、可定位根因的诊断信息；否则冗长的编译器报错（如数千 token 的 CUDA 嵌套模板错误）会挤占上下文窗口并导致自主调优崩溃（[[Shi-AIKernelDSL-ATC26]]），而缺乏精准定位的布尔拒绝对大规模网络排障同样杯水车薪（[[Astragalus-ATC26]]）。

---

## 核心机制与技术谱系

按照**形式化保证强度、求解引擎形态与验证介入阶段**，上述六项研究构成了一条从“严格机械化定理证明”向“领域静态检查与高速仿真验证”延展的完整谱系：

| 论文 | 验证对象与关键问题 | 核心形式化 / 检查机制 | 底层工具 / 引擎 | 保证强度与关键量化效果 |
|---|---|---|---|---|
| [[UniMM-ATC26]] | 跨 ISA 全局内存序 `ppo` 描述、对比与合规测试 | 统一二维 `ModelTable` 抽象 + Cat 自动转换等价性证明 + litmus 自动抽取 | [[Rocq-Prover]]、`herd7` / `diy7` / `litmus7` | 证明 x86 与 RISC-V 的 ModelTable 集与官方 Cat 模型 `ppo` **完全等价**；QEMU DBT 删减约 13% 冗余栅栏，RISC-V 生成约 3,000 条测试 |
| [[BPF-Ext-ATC26]] | eBPF 原生硬件惯用法扩展（Kinsn）的安全性 | “验证用标准字节码 proof sequence”与“执行用原生码”解耦 + 离线语义等价证明 | [[Lean4\|Lean 4]]（9,047 行，含 `LNSym`）、内核 [[eBPF-Verifier]] | 仅 **929 行**内核补丁维持极简 [[TCB]]；微基准提速 1.242× / 1.222×，Cilium 吞吐最高 +11.9% |
| [[brg-pk-ATC26]] | OpenBSD 单字 `mutex(9)` 内核锁互斥与无竞争/死锁 | 顺序一致性机械化证明 + 依赖图屏障分析 + RC11 下 C 代码有界模型检测 | [[Isabelle-HOL]]（rely-guarantee）、[[GenMC]]（LLVM IR） | 任意线程数互斥证明 + 2–3 线程 RC11 无竞争/无死锁验证；Apple M1 构建 Rust 从超 24 小时降至 **40 分钟内**；暴露 2 个内核历史缺陷 |
| [[Boomslang-ATC26]] | 数据库黑盒/灰盒事务执行轨迹的隔离级别判定 | 叠加态（`Superposition`）IR + 拓扑优先级 + 可达性剪枝 + 子图 `unsat search` | MonoSAT（原生图原语，兼容 Z3） | 50K 事务 SI 较 PolySI 加速 **2×**；< 370 LOC 实现 8 类检查器；26s 内检出 18 条真实违规并发现 TiDB 新 Bug |
| [[Shi-AIKernelDSL-ATC26]] | LLM 自主调优生成的高性能 Hopper GPU 内核 | 符号仿射形状推导（`valno`）+ 353 条静态检查 + `ptxas` 占用率剪枝 + XML 诊断 | 领域编译器前端（< 10 ms 静态分析与降级） | 编译期淘汰 **79%–85%** 非法配置，诊断 < **100 tokens**，动态形状 `pass@1` 达 **82.1%**，平均超越厂商库 1.23× |
| [[Astragalus-ATC26]] | 生产网络 BGP 控制面错误配置自动修复 | 放弃全语义 SMT，转向 AST 语法嫁接 + SBFL 定位 + 逐前缀转发图仿真比对 | 控制面仿真器 + SBFL（Ochiai） | 较 SMT 工具 [[AED]]/[[CEL]] 提速 **4–5 个数量级**（$k=4$ 仅 0.024s）；万台级生产网 6 分钟内解决 7 起故障 |

### 1. 机械化定理证明与“可信证明携带”解耦（[[UniMM-ATC26]]、[[BPF-Ext-ATC26]]）

当验证目标位于指令集架构或操作系统内核特权边界时，必须追求**全路径、无参数规模限制的数学确定性**，两篇工作均通过巧妙的**等价性桥梁**避免了在复杂原始对象上硬啃验证：

- **统一表格中间层与公理等价证明（[[UniMM-ATC26]]）**：针对 `Herd/Cat` 规则难懂且跨 ISA 不可比的问题，UniMM 剥离现代 ISA 普遍满足的 Coherence 与 Atomicity，聚焦全局序 `ppo` 构建事件集驱动的 $n \times 2n$ 二维 `ModelTable`（区分同地址 `sa` 与不同地址 `da`，并将 fence 与依赖建模为附加关系表）。在利用 `diy7`/`herd7` 基于安全边渐进扩展自动抽取出完整表格后，作者在 **[[Rocq-Prover]]** 中严格证明了由 x86 与 RISC-V 的 ModelTable 集翻译回 Cat 语言的规则集与官方 Cat 模型的 `ppo` 语义**完全等价**（§5.2.4、§5.3.2），从而将跨模型鸿沟弥合（[[QEMU]] 二进制翻译中减少约 29% 重型栅栏）与芯片合规诊断建立在严谨数学基础之上。
- **验证表示与执行表示解耦（[[BPF-Ext-ATC26]]）**：为了在不膨胀内核 [[TCB]] 的前提下让 eBPF 用上 `ROL`、`CMP+CMOV`、`BEXTR`、`MOVBE` 等原生指令，BPF-Ext 为每个扩展操作配对一段标准 eBPF **证明序列（proof sequence）** 与各架构原生机器码。仅 **929 行**的内核补丁在验证期检查证明序列满足单入口单出口（SESE）约束后将其喂给现有 [[eBPF-Verifier]]，通过后再在 JIT 阶段替换为原生发射。原生代码与证明序列的等价性完全卸载到离线阶段——作者借助 Codex / GPT-6.1-Sol 耗时约 2 人日构建了 **9,047 行 [[Lean4|Lean 4]] 证明**，在统一寄存器与内存语义下（ARM64 复用 AWS `LNSym`）通过硬件无关数学规约证明两者语义等价，规约本身无需纳入 TCB。

### 2. 定理证明与有界模型检测的分层解耦验证（[[brg-pk-ATC26]]）

面向高并发、不可睡眠且受单字 ABI 限制的 OpenBSD `mutex(9)` 内核锁，`brg-pk`（精简为 3 状态的停放队列 + 插队 `barging` 机制）直接将验证拆分为**各司其职的三层结构**，避免单一工具顾此失彼：
- **无界安全性层（[[Isabelle-HOL]]）**：在顺序一致性假设下基于 rely-guarantee 方法机械化证明任意线程数、任意加解锁次数下的核心互斥不变量（环境步骤可修改争用位但绝不可夺走 `mtx.owner == pid` 所有权，§3.4）。
- **模型无关弱内存序屏障层（依赖图分析）**：通过访存事件间的 `data`、`ctrl` 与算法 `logic` 边剖析（§6），定位出慢路径写等待标志后广播争用位（`a13`）与解锁清空锁字后唤醒首等待者（`r4`）这两处必须显式放置内部内存屏障的位置。
- **实现级有界模型检测层（[[GenMC]]）**：利用 Clang 将 OpenBSD 的 GCC `__sync_val` 回退 C 代码编译为 LLVM IR 接入 GenMC，在 **RC11** 弱内存模型下验证无数据竞争、relaxed 读写跨临界区可见性及 `check liveness` 无死锁（覆盖 3 线程各 1 个临界区与 2 线程各 3 个临界区，§4.4）。这一“形式化开发良性循环”在合入 OpenBSD 主线时直接揭露并推动修复了 PowerPC64 屏障误用（`isync` 代替 `sync`）与 Alpha 中断重入死锁。

### 3. 基于共享 IR 的模块化 SMT 求解与加速（[[Boomslang-ATC26]]）

在数据库事务隔离性检查中，直接手写 SMT 公式难以跨隔离级别与算子（物理 `delete`、`scan`、`iterator`、重复值）复用。[[Boomslang-ATC26]] 引入编译式五阶段流水线，将**未知版本序、重复值 read-from 歧义、范围查询幻读与物理删除候选**统一抽象为低级 IR 中的一等公民——**叠加态（`Superposition`）**（$n$ 项互斥可能性元组），并通过条件逻辑表达式描述反依赖 `rw`。

为使底层 SMT 求解器（默认采用支持原生图无环原语的 **MonoSAT**，同时兼容 **Z3**）能够处理数万事务规模轨迹，Boomslang 在 IR→SMT 降级前实施三项可跨检查器共享的图优化（§6）：
1. **拓扑优先级（Topological Prioritization）**：按已知图拓扑序引导求解器优先尝试合法方向的叠加态分支；
2. **可达性剪枝（Reachability Pruning）**：预计算已知图传递闭包，提前裁剪必然成环的候选边甚至将其坍缩为确定边；
3. **子图 `unsat search` 加速拒绝**：利用“140 个真实事务并发 Bug 中 93.6% 涉及不超过 3 个事务、全部不超过 5 个事务”的经验规律，将大图随机划分为诱导子图先行求解；任一子图不可满足即可可靠（sound）判定违规并快速失败，全满足时再回退全图以维持完备性（complete）。

### 4. 编译器内嵌静态验证与面向 AI 的结构化诊断（[[Shi-AIKernelDSL-ATC26]]）

在 AI 自主生成 Hopper GPU 内核的场景中，验证的目标不是离线证明一段固定算法，而是在**毫秒级交互循环内拦截非法内核并指导 LLM 修复**。[[Shi-AIKernelDSL-ATC26]] 设计的 `.co` DSL 在不到 10 ms 的前端流水线中执行符号值编号（`valno`，将 tile 尺寸与异步传输长度推导为维度符号的仿射函数）与 **353 条静态编译检查**（包含 164 条 GPU 专属规则：硬件约束与对齐 65 条、TMA/DMA 兼容性 38 条、WGMMA 27 条、异步屏障死锁与顺序分析 19 条、共享内存 bank conflict 10 条及静态越界 5 条）。

对于动态形状输入，编译器将静态谓词归类为 `static-true`、`static-false` 与仅在最窄作用域插桩的 `runtime`（例如 block-scaled GEMM 中 74/86 项检查在编译期完全消解）。结合基于 `ptxas` 寄存器数 $R(c)$ 与共享内存 $S(c)$ 的零成本占用率剪枝（淘汰所有 $O(c)=0$ 配置），系统在启动 GPU 前即过滤 **79%–85%** 的非法配置；更重要的是，所有静态拒绝均压缩为不超过 **100 tokens** 的四段式 XML（`constraint`/`observed`/`location`/`repair`），在消融实验中贡献了比调优搜索算法本身更大的收益（关闭结构化报错与编译剪枝合计损失 25.8% 性能）。

### 5. 以快速仿真与频谱定位替代 SMT 求解（[[Astragalus-ATC26]]）

[[Astragalus-ATC26]] 从反面划定了 SMT 求解的实用边界：传统语义驱动网络自动修复（[[AED]]、[[CEL]]）把 BGP 路由策略与厂商行为编码为 Z3 约束，不仅在 $k \ge 6$ 的 fat-tree 上全部触及 10,000 秒超时，还会为了满足可达性公式而生成“添加静态路由”等脱离根因的权宜补丁（AED 根因命中率 0%）。

作者利用网络领域“控制面仿真可在数秒内计算千节点级数据面”与“同角色设备共享相似配置（Plastic Surgery Hypothesis）”两项结构特性，转向语法驱动的 **Generate-and-Validate** 闭环：以全网前缀为测试用例、以**逐前缀转发图**为意图规约，通过 **[[Spectrum-Based-Fault-Localization]]（SBFL，默认 Ochiai）** 对统一 AST 配置单元排序，再从同角色设备嫁接节点生成 `Remove`/`Insert`/`Modify` 补丁并由控制面仿真器做 DFS 增量验证。这一范式选择在真实万台级网络中换来了 **4–5 个数量级**的速度跨越，代价则是放弃了数学意义上的完备性与无假阳性保障。

---

## 横向对比：共识、分歧与设计张力

### 核心共识（Agreements）

1. **通过“关注点收缩与中间抽象”驯服验证复杂度**
   几乎所有成功落地的系统工作都拒绝在原始全量系统上“硬碰硬”进行端到端形式化验证：[[UniMM-ATC26]] 剥离 Coherence/Atomicity 仅用 `ModelTable` 聚焦 `ppo`；[[BPF-Ext-ATC26]] 不让内核 Verifier 理解原生指令集，而是借助 proof sequence + 离线局部等价；[[brg-pk-ATC26]] 拆解为顺序一致性无限线程 proof、屏障图分析与有限线程 RC11 模型检测；[[Boomslang-ATC26]] 将复杂语义歧义收敛至 `Superposition` IR；[[Shi-AIKernelDSL-ATC26]] 将动态维度拆解为编译期静态谓词与最窄 `runtime` guard。
2. **“不可信生成器 + 极简可信校验器”成为主流安全架构**
   无论是人类编写、语法启发式搜索还是 LLM Agent 生成的产物，均被置于 TCB 之外：[[BPF-Ext-ATC26]] 的用户态指令选择器（2,126/6,967 行）乃至 Lean 4 证明草稿均可由不可信工具（含 LLM）生成，最终安全仅依赖 Lean 验证核与 929 行内核补丁；[[Shi-AIKernelDSL-ATC26]] 允许 Agent 自由提出任意内核结构变形，依靠确定性 353 条静态规则把关；[[Astragalus-ATC26]] 由轻量级语法算子与 SBFL 产生海量候选，由仿真器依据转发图规约滤除错误补丁。
3. **验证输出正从“二元通过/拒绝”演进为“可行动诊断信号”**
   当代验证器不再满足于返回 `SAT/UNSAT` 或编译器崩溃堆栈，而是主动服务于上游排障或搜索闭环：[[UniMM-ATC26]] 通过 `ISA \ CPU` 集合差直接指出违背规范的具体访存对；[[Boomslang-ATC26]] 利用 `unsat search` 加速输出最小违规子图反例；[[Astragalus-ATC26]] 将前缀失败信号转化为 SBFL 可疑度排序；[[Shi-AIKernelDSL-ATC26]] 更将报错精炼为含 `Do`/`Why`/`Alt` 的百 token 内 XML 修复指令，实证诊断形式直接决定 AI 调优的 `pass@1` 与最终算子性能。

### 路线分化与核心张力（Trade-offs & Tensions）

1. **完备性数学保证 vs. 工业规模可扩展性**
   - 在谱系左侧，[[UniMM-ATC26]]（Rocq）与 [[BPF-Ext-ATC26]]（Lean 4）针对有限范围的语义核实现了无界输入下的数学等价性证明，[[brg-pk-ATC26]] 用 Isabelle/HOL 守住了任意线程数的互斥底线；但在面向大规模状态交互时，[[brg-pk-ATC26]] 的 GenMC 仍受状态空间爆炸限制只能覆盖 2–3 线程（§4.4），[[Boomslang-ATC26]] 在 50K 事务 TPC-C 负载下因显式物化传递性 `ww`/`rw` 边发生 OOM（§8.5）。
   - 在谱系右侧，[[Astragalus-ATC26]] 为了支撑万台级生产网的秒级响应彻底放弃 Z3 SMT 合成，改用仿真验证，但当遇到**缺失路由源**（前缀未被通告导致 SBFL 无信号）或**全网唯一配置无同角色模板**时便会候选耗尽（占真实数据集失败的 2.47%），且同 [[AED]] 一样可能在复杂场景下产出“下游抑制震荡而非修改上游根因”的临时绕过补丁（案例 B，§6.2）。
2. **形式化模型与物理硬件/底层代码的语义鸿沟（Model-to-Code Gap）**
   即便形式化证明本身无懈可击，“模型与真实执行体是否一致”依然是脆弱环节：[[brg-pk-ATC26]] 的 Isabelle/HOL 证明基于顺序一致性伪代码，GenMC 检查基于 GCC `__sync_val` 回退实现而非各架构内联汇编与真实中断交织，导致移植仍需靠实机暴露 PowerPC64 `isync` 与 Alpha 锁重入 Bug；[[BPF-Ext-ATC26]] 的 Lean 4 证明止步于指令形式化模型，C 语言内核模块是否精确发射了建模指令仍需审计，且如 `Prefetch` 等微架构效应在等价模型中被视为无操作（§5.3、§6.1）；[[UniMM-ATC26]] 在物理芯片上的合规测试仍依赖 `litmus7` 采样（每项 1 亿次），受制于微架构重排窗口而非数学完备判定（§5.3.1）；[[Shi-AIKernelDSL-ATC26]] 前端通过 353 条规则后仍需信任 `Codegen → nvcc → ptxas` 降级链。
3. **领域紧致性 vs. 跨平台/跨语义通用性**
   [[Shi-AIKernelDSL-ATC26]] 将 353 条检查规则深度绑定 NVIDIA Hopper（SM90A）TMA/`mbarrier`/WGMMA 与 228 KB 共享内存限制，换来 79%–85% 剪枝率与超越 cuBLAS/cuSPARSELt 的峰值性能，但迁移至 Blackwell 或非 NVIDIA 加速器时规则体系需重写；反之，[[Boomslang-ATC26]] 通过通用 `Superposition` IR 令 8 种隔离检查器各只需不到 370 LOC，但在不含任何歧义的 CobraBench TPC-C 或超长版本链场景下，其通用记账与传递性边开销明显逊于专用编码（[[Cobra]] 与 [[Viper]]，§8.5）。

---

## 开放挑战

1. **弥合形式化抽象与底层汇编、硬件微架构之间的“最后一公里”**
   如何消除 [[brg-pk-ATC26]] 与 [[BPF-Ext-ATC26]] 中残余的手工模型–代码对齐审计（例如直接从经过验证的 Lean/Isabelle 规约提取可信机器码发射器，或将中断/抢占上下文交织正式纳入弱内存模型验证），以及如何在功能等价模型之外刻画缓存预取、流水线停顿等微架构非功能行为，仍是系统验证走向全栈可信的关键缺口。
2. **验证驱动的“AI 生成—形式化检验”双向协同**
   ATC 2026 已同时显现两个极具潜力的方向：一是 **LLM 辅助生成形式化证明**（[[BPF-Ext-ATC26]] 用 AI 在约 2 人日内完成 9,047 行 Lean 4 证明），二是 **静态验证与结构化诊断约束 AI 生成**（[[Shi-AIKernelDSL-ATC26]]）。如何将这种协同扩展至自动生成分布式协议不变量、辅助网络配置修复候选重排序（[[Astragalus-ATC26]] §8），以及在跨形状 GPU 调优中自动泛化静态约束边界，值得深入探索。
3. **规约自动推导与突破有界/黑盒复杂性瓶颈**
   在缺乏规整拓扑先验的复杂网络变更（如合法路径调整）中，[[Astragalus-ATC26]] 仍依赖人工编辑转发图规约（§8）；在数据库与并发内核验证中，如何将事务并发时间窗聚簇融入 [[Boomslang-ATC26]] 的 `unsat search`（替代纯随机子图划分）、如何结合符号化部分序缩减与抽象精化突破 [[brg-pk-ATC26]] 的 2–3 线程边界，是提升高阶验证吞吐的核心方向。
4. **将功能正确性验证与性能代价模型统一**
   在系统优化场景中，“经过验证的安全/等价变换”并不自动等于“更快”——[[BPF-Ext-ATC26]] 的 RQ3 揭示了启用全量已验证 Kinsn 反而可能因微架构竞争导致吞吐下降（如 Katran 从 1.065× 跌至 0.984×），需依赖昂贵的离线搜索；[[Shi-AIKernelDSL-ATC26]] 初步将静态合规检查与 `ptxas` 占用率/Roofline 评分串联，但通用化的“语义安全 + 微架构代价”联合静态模型仍处于早期阶段。

---

## 相关页面

- **关联论文**：
  - [[UniMM-ATC26]] — 基于 `ModelTable` 与 [[Rocq-Prover]] 实现跨 ISA 内存模型自动化提取、等价证明与合规测试
  - [[BPF-Ext-ATC26]] — 将验证用 eBPF 证明序列与原生指令解耦，以极简内核补丁 + [[Lean4|Lean 4]] 离线等价证明加速 eBPF
  - [[brg-pk-ATC26]] — 融合 [[Isabelle-HOL]] 定理证明、屏障分析与 [[GenMC]] RC11 有界检测的 OpenBSD 高吞吐内核锁
  - [[Boomslang-ATC26]] — 基于 `Superposition` IR、MonoSAT/Z3 与子图 `unsat search` 的模块化数据库事务隔离检查器
  - [[Shi-AIKernelDSL-ATC26]] — 结合符号形状推导、353 条静态检查与百 token 内 XML 修复指令的 AI 原生 GPU 内核 DSL
  - [[Astragalus-ATC26]] — 针对生产网规模突破 SMT 瓶颈的语法驱动 AST 嫁接 + SBFL + 控制面仿真修复系统
- **相关概念与工具生态**：
  - [[Weak-Memory-Model]] / [[Memory-Consistency-Model]] / [[eBPF-Verifier]] / [[TCB]]
  - [[Transaction-Isolation-Checking]] / [[Automatic-Configuration-Repair]] / [[Network-Verification]]
  - [[Lean4]] / [[Rocq-Prover]] / [[Isabelle-HOL]] / [[GenMC]]
