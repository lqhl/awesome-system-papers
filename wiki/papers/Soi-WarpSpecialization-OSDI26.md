---
type: paper
title: Soi 等：把软件流水与 warp 特化统一为约束求解，自动推导 Tensor Core GPU 的最优流水线
full_title: "Optimal Software Pipelining and Warp Specialization for Tensor Core GPUs"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-soi.pdf]]"
source_md: "[[osdi26-soi.md]]"
tags: [software-pipelining, warp-specialization, tensor-cores, smt, gpu-compilers]
updated: 2026-11-30
---

# Soi 等：把软件流水与 warp 特化统一为约束求解，自动推导 Tensor Core GPU 的最优流水线

> **原题**：Optimal Software Pipelining and Warp Specialization for Tensor Core GPUs

## 核心问题与洞察

每一代 NVIDIA GPU 都在放大**固定功能单元**（Tensor Core、TMA）与通用核的比例，且这些单元的接口逐代剧变——数据能放哪里、需多少线程才能发起一次操作、异步执行模型如何（§1，§2）。于是"同一程序在每代架构上都有不同的最优调度"，而实践中只能靠**脆弱的编译启发式或易错的人肉直觉**来定。Hopper 到 **Flash Attention 3** 隔了一年、Blackwell 到 **Flash Attention 4** 同样如此——这一年里大量关键推理算力被浪费。

两个变换是必需的，但它们的交互无人理解：**软件流水（SWP）**把循环重排以利用迭代内与迭代间的 ILP 喂满所有功能单元，作者指出"为最大化资源利用率确定 SWP 调度"可归约为经典 **modulo scheduling**，而该问题**存在最优算法**（基于 ILP，§3.1）；**warp 特化（WS）**把不同操作分给不同 warp、经共享内存交换数据并同步，在 Hopper/Blackwell 上它是**实现 SWP 调度的必要变换**——单个线程无法承载这些调度。

**核心洞察（本文最关键的论证）**（§3.2–3.3）：WS 并非独立优化，它**恰好一一对应地解决了 SWP 代码生成的四个障碍**，因此二者必须联合求解。（1）Tensor Core 规模要求**多 warp 协作发起**一次大 GEMM，而 LLVM/PTX 等顺序 IR 表达不了协作 warp——WS 天生以 warp 为协作单位；（2）modulo scheduling 让多个迭代的活跃值同时在线，**寄存器上限 255/线程**导致严重 spill——拆到多 warp 后可动用多个线程的寄存器堆；（3）TMA 等**变长延迟**操作快慢可差一个数量级以上，用上界保守、用低估值又 stalls——可分离到专用 warp 交给动态调度；（4）异步固定功能单元需**阻塞同步**才能取结果，而同 warp 内 in-order 发射会被打断（图 2：`GEMM.WAIT` 打断并发 `EXP`）——不同 warp 可在别人阻塞时继续发射。

反之，把 SWP 与 WS 当两步独立处理会得到次优代码：即使分遍所有 warp，调度要求的活跃集合仍可能塞不进寄存器堆。因此**代码生成的约束必须进入优化过程本身**。

## 核心设计

### 1. 形式化：依赖图 + 资源预留表 + 机器描述（§3.1，图 1）
输入是单层嵌套、无额外控制流的循环，表示为依赖图 $G=(V,E)$。每个 $v$ 带一张**资源预留表 RRT**（列是功能单元种类、行是执行周期、元素是该周期占用实例数），机器描述 $D$ 给出各功能单元容量；每条边 $e=(u,v,d,\delta)$ 中 $d$ 是发射间隔下界、$\delta$ 是**迭代延迟**（$\delta=1$ 表示跨到下一次迭代）。tile 级操作下"一个周期"可以是粗粒度时间（见 §5.2）。modulo scheduling 求出**启动间隔 $I$** 与调度 $M$，$M(v)=k$ 表示 $v$ 在 $k, I+k, 2I+k,\dots$ 发射，$I=1$ 为理论最优；再以"重叠 $\lceil L/I\rceil$ 份、每份错开 $I$ 周期"生成 prologue / steady state / epilogue。图 1 的简化 Flash Attention（S、P 的 $d=1$，O 有 $\delta=1$ 的循环携带依赖，成本按 Hopper）串行 3 周期一次迭代、流水后 2 周期一次——**正是 FA3 专家手工做出的那条流水线**，而 Twill 从高层描述自动得出。

### 2. 联合优化问题（§4，图 3–6）
两步走：（1）用最优 ILP 形式化求初始 modulo schedule $(M,I)$（§5 用 CBC），再由其代码生成过程构造**直线程序 $Q$**（长度 $T$）；（2）用 $(M,I)$ 播种约束系统并加入 WS 约束，交 SMT 求 $(M^*,I^*,A^*)$，要求 $I^*$ 与初始 $I$ 相同。

关键简化：**假设 steady state 正好执行一次**，于是 prologue + steady state + epilogue 可视为长度 $T$ 的直线程序。这既可靠（执行一次合法）又完备（各次 steady state 实例完全相同），并彻底免去循环分析。

约束分三组：
- **modulo scheduling 约束**（图 4）：三维布尔数组 `op[v,i,t]`；uniqueness（每个操作恰好调度一次）、consistency（$Q^*$ 必须来自某个 modulo schedule）、completion（所有操作在 $T$ 前完成）、dependence 与 capacity。
- **内存感知约束**（§4.2，图 5）：要求 $Q^*$ 为 SSA 形式，定义 `live[v,i,t]`，用三组活性约束（初值、活性反向传播、死性反向传播）刻画活跃区间，再限制**每 warp 寄存器上限**与片上内存容量。活性无法外包——$Q^*$ 一改活跃区间就变。
- **warp 分配约束**（§4.3，图 6）：布尔数组 `opw[v,w]`；warp uniqueness（含跨 warp 组的操作）；**变长延迟操作强制分到专用 warp $W_{vl}$**；寄存器上限按 warp 分别求和；**跨 warp spill 约束**（数据经共享内存迁移时消费者须把传输代价计入调度，形成"内存容量 vs 延迟 vs spill 成本"的三方权衡）；**并发约束**（若 $v$ 需阻塞同步，同 warp 上不得有其它操作与其起始时刻重叠）——直接把图 2 的 `GEMM.WAIT` 打断写成约束。新架构只需增删改约束即可表达新的硬件挑战。

### 3. 实现 Twill（§5，算法 1）
从 Triton 中层 IR **TTGIR**（tile 级、SSA、显式数据移动）提取依赖图；用户提供目标架构以估算成本、声明可用内存、标注需阻塞同步的操作。求解链：**CBC** 解 ILP → **Yices2** 的 QFLIA 理论解联立 SMT → 发射带 warp 注解的流水化 IR（交给 Tawa、Cypress 等下游编译器，或作为专家手写参考）。**处理不可满足**：从最小的 $I$ 单调尝试，失败则用 $I+1$ 求新候选再播种，同时搜索不影响 $\lceil L/I\rceil$ 的更大 $L$——单调搜索保证"找到的即最高吞吐"。
- **成本归一化（§5.2）**：这是让问题可解的关键。Hopper 上 128×128×128 GEMM 约 1000 周期，$d$ 直接进模型会让 ILP/SMT 规模**对 $\sum_e d$ 指数级**爆炸。观察是"所有周期数同乘一个正整数得到一一同构的问题"——真正重要的是**比例**。于是单独解一个 ILP：求整数向量 $C'$ 使 $C'[i]/C'[j] \approx C[i]/C[j]$，用变量 $F$ 界定比例畸变并最小化，用 $U$（取 **300**）权衡成本分辨率与求解时间，以 **SCIP** 求解（远快于 CBC），实测 **500 ms 内**得全局最优。作者坦言早期"除以固定整数再取整"的土办法在不同 GPU 上无法保持一致。
- **变长延迟的流式操作（§5.3）**：对无入边的 streaming 操作（如输入 tile 的 TMA 加载）赋**零延迟**，让依赖它的定长操作能精确排布；同时把它们的流水深度暴露为可外部自动调参的参数。
- **限制（§5.4）**：只支持单层嵌套无控制流循环（可用分层规约扩展）；tile 大小不由 Twill 决定；求解时间数十秒到几分钟——作者明确"快不是目标，用时间换最优性保证"，定位为开发者辅助或部署前离线工具。

## 关键证据

平台：**H100 SXM5 80 GB** 与 **B200 180 GB**，CUDA 13.0，搜索时间在 Xeon Platinum 8570 单核上测；kernel 为 FMHA 前向/反向（batch=4、heads=32、head_dim=128，FP16 非因果）。

- **前向 Hopper（图 7）**：只跑 modulo scheduling 的"Twill-SWP"配 Triton 的 WS 策略，**16384 序列长度下距官方 FA3 1% 以内**。联合版"Twill"**自动重现 FA3 的 ping-pong 调度**——容量约束规定同一时刻只能一个操作用 TC，Twill 遂把两组 warp 错开（一组发 EXP 时另一组用 TC），并判定只需对一个 warp 组施加流水即可饱和功能单元。两者最初性能相同（约 **645 TFLOPS**），最终差异来自与调度正交的 TMA multicast 更有利于 modulo-scheduled 版本。
- **前向 Blackwell（图 8–9）**：Triton 的 Blackwell 后端启发式套用 FA3 策略反而不如直接翻译，仅做 SWP 也远不及最优。Twill 的联合策略**与 FA4 完全相同**：变长延迟操作与 TC GEMM 各占独立 warp，两个 sub-tile 的 softmax 分给两组 warp，两个 sub-tile 的累加器 rescale 放到**第三组 warp**——因为从 Tensor Memory 读累加器需阻塞同步，放在发 EXP 的 warp 上会打断流水；移到第三组则产生跨 warp 通信，Twill 把这笔延迟与同步一并排进调度。实现在 **16384 长度下距 FA4 2% 以内**。
- **"必须联合"的反证（图 8）**：把 Triton 中"复刻 FA4 的 rescale 分 warp"启发式分别加到纯 SWP 版本与默认翻译版本上**都无收益**。另有三种改动会让"最小可行 $I$"下的 SMT 问题**不可满足**、迫使搜索更大的 $I$ 与 $L$：减少 warp 数、直接用未 sub-tile 的教程实现、禁止跨 warp 通信。
- **反向 Hopper / Blackwell（图 10–11）**：Hopper 反向**寄存器受限**，故 FA3 也未构造跨迭代 ILP 的流水；Twill 得到相似结论，从而**证明 FA3 团队没漏掉潜在流水收益**（参考 FA3 在 16384 长度快 **11%**，归因于其用了更大 **80×128** tile，而 Triton 只支持 2 的幂）。Blackwell 反向 Triton 根本编不出（无法构造带别名的 Tensor Memory 分配）；Twill 首轮找到两组 warp 的 ping-pong 策略但 `ptxas` 无法在不大量 spill 下分配寄存器，**人工收窄寄存器预算并限定三组 warp** 后它找回与 FA4 基本相同的策略（"Twill-LR"），`ptxas` 分配成功并小幅提速，且该配置的 $I$ **更小**（表 1）——说明寄存器与 warp 用法无法分开推理。
- **搜索时间（§6.4，表 1）**：整体数十秒到几分钟。对比 **PipeThreader** 穷举发现 Hopper 前向策略需 **315 秒**，Twill 只 **28 秒**。另一个观察：反向 B100 上 Twill 找到的最小 $I$ 与最终 $I$ 不同——**确实存在无法为纯 modulo scheduling 预测的 $I$ 找到任何 WS 策略的 kernel+机器组合**，因此"先 SWP 后 WS"的两步法在原理上就会失败。

## 隐含假设与批判性分析

1. **"最优"的边界非常窄：单层嵌套无控制流循环**（作者列为限制，§5.4，但影响被低估）。真实注意力、MoE、GEMM 流水普遍带 if/else（如因果掩码分支）、多重归约或嵌套 tile 循环；一旦引入控制流，"假设 steady state 只执行一次"这一核心简化就不再直接成立，约束规模随分支数乘性增长。更关键的是全部实验压在 FMHA 前后向上——这**恰是全球被人工优化得最透的两个 kernel**，用已被反复针对的场景验证"通用最优性"，说服力天然受限。
2. **手写 CUDA 的"手工编译"环节削弱了自动化叙事**。§6.1 坦言原本打算让 Triton 从 Twill 的 IR 生成代码，但发现 Triton 在内存分配、布局转换、同步插入等多处做了错误决定，于是**改为把 Twill 的流水线手译成 CUDA C++**。也就是说，结果是"在人类补齐下游 lowering 的前提下"才达到距 FA3/FA4 1–2%；这部分人工工作量与领域知识恰好是作者批评启发式时针对的东西，论文没有量化其规模。
3. **成本模型的精度是隐含前提，且有两处可疑简化**。最优性依赖"指令与数据移动成本可由文档或实测获得"。$U=300$ 是没有敏感性分析的魔法数：越小比例畸变越大（可能丢掉真实成本差异），越大则求解时间爆炸。更微妙的是**变长延迟被赋零延迟**（§5.3）——这在流式操作能跑到流水之前时成立，但若内存带宽成为瓶颈，该假设会把瓶颈藏起来；论文没有对照"零延迟 vs 实测延迟"的调度差异。
4. **"重现 FA3/FA4 即证明最优"存在循环论证风险**。专家策略只是**当时硬件与工具链约束下的工程最优**，并非数学最优；真正的最优性保证只相对于论文写下的约束集合成立——寄存器上限、RRT 抽象、"阻塞同步会打断同 warp 发射"等建模假设。若某代架构的阻塞同步更廉价，或存在未建模资源（如 cluster 级分布式共享内存通信），"已证明最优"即失效。
5. **求解时间与工程闭环的现实性**。数十秒到几分钟对**单个 kernel** 尚可，但真实模型有数十到数百种变体、每代硬件还要重跑；而 Twill 仍需人类提供依赖图、选定 tile 大小并（据 §6）手工完成 lowering。作者把"快"列为非目标、定位为离线工具，这在工程上合理，但也意味着它无法替代 autotuner——两者是串联而非替代。此外反向 Blackwell 上"首轮两 warp 策略 ptxas 分配失败、人工收窄寄存器预算再跑"说明评测中**有人为调参介入**才得到最终数字，与"heuristic-free"的叙述有张力。

## 关联脉络

- **被自动化的对象**：Flash Attention 3（Hopper 的 SWP + ping-pong）与 Flash Attention 4（Blackwell 的三组 warp + Tensor Memory 累加器 rescale），参见 [[FlashAttention]]；TTGIR 是输入端（[[Triton]]），Tawa、Cypress 是潜在的下游 WS 代码生成器。
- **同类自动调度系统**：PipeThreader（穷举 SWP 空间，315 s vs Twill 28 s），以及把 warp 当作 "loader/compute 角色"或并行 agent 的规范式 warp 特化编译器——本文差异在于用约束求解取代角色启发式并给出最优性保证。
- **编译与优化方法论**：modulo scheduling（含 ILP 最优形式化）、SMT/ILP 混合求解（Yices2 QFLIA + CBC/SCIP）、SSA 与经典反向数据流活性分析——Twill 用"直线程序 $Q$ + 三组约束"把它们缝在一起。与 [[MPK-OSDI26]]、[[VTC-OSDI26]]、[[GraCE-OSDI26]]、[[Syncopate-OSDI26]] 同属"用编译器/求解器取代人肉调度"的谱系，但 Twill 提供**最优性保证**而非启发式收益。
- **硬件依赖与可移植性**：Twill"新架构只改机器约束"的主张，与 [[UEP-OSDI26]]、[[UCCL-Tran-OSDI26]] 强调的"垂直绑定使每代/每家硬件都要重做一遍"是同一问题的编译侧镜像；Blackwell 的 Tensor Memory 阻塞同步与布局决策，也是 [[TileLoom-OSDI26]] 这类自动 dataflow 规划的问题域。
- **上层受益者**：[[LLM-Serving]] 与 [[LLM-RL-Training]] 中注意力 kernel 的每代重写成本；对 [[Compute-IO-Overlap]] 而言，本文给出"重叠不靠人调参数、可从约束系统推导"的方法论样本。
