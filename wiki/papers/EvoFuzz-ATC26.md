---
type: paper
title: EvoFuzz：从节点演化视角实现面向 JIT 编译器的 IR 感知模糊测试
full_title: "EvoFuzz: IR-Aware Fuzzing for JIT Compilers through the Lens of Node Evolution"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857114.pdf]]"
source_md: "[[3828523.3857114.md]]"
tags: [fuzzing, jit-compiler, jvm, compiler-testing, ir-evolution]
updated: 2026-11-29
---

# EvoFuzz：从节点演化视角实现面向 JIT 编译器的 IR 感知模糊测试

> **原题**：EvoFuzz: IR-Aware Fuzzing for JIT Compilers through the Lens of Node Evolution

## 核心问题与洞察

现代语言虚拟机（LVM，如 JVM）中的 JIT 编译器普遍采用基于图的中间表示（graph-based IR，如 HotSpot C2 的 Sea-of-Nodes IR），并在短暂的编译时间窗口内结合运行时 Profiling 信息执行多轮激进优化（§1，§2.1–§2.2）。在图 IR 中，编译器优化表现为对节点的持续修改、变换或消除以及边关系的重连，论文将这种节点级渐进变换定义为**节点演化（node evolution）**（§1，§2.2）。编译器要求每次优化 pass 完成后 IR 仍满足固有约束；当多条节点演化路径组合在一起违背这些约束时，就会导致虚拟机崩溃或静默错误编译（§1，§2.2）。

作者以真实缺陷 `JDK-8356246` 说明了此类缺陷的成因（§2.3，图 1）：程序中两次调用 `String.valueOf(s)`，内联后各自生成 `IfNode#283`（输入 `BoolNode#210`）与 `IfNode#212`（输入 `BoolNode#211`）做空值判断（Step 1）；随后**演化 1（节点合并）**将两者合并为共享的 `BoolNode#211`（Step 2）；接着**演化 2（节点变换）**根据运行时 Profiling 判定 `IfNode#283` 分支恒假，将共享的 `BoolNode#211` 替换为 `ConstantNode#211(False)`，并仅更新了 `IfNode#283` 的期望输入类型（Step 3）。由于 `IfNode#212` 仍期望 `BoolNode` 却收到 `ConstantNode`，违背 IR 输入类型约束引发断言失败。对 2025 年 6 月至 2026 年 1 月 OpenJDK Issue Tracker 中 147 个 C2 缺陷的实证调研表明，**105 个（71.4%）** 直接与节点演化相关（§2.3）。

然而，现有 JIT 模糊测试工具在触发此类“演化组合”缺陷上面临三大缺口与挑战（§1，§2.3–§2.4）：
1. **粒度与结构构造不足**：源码级工具（如 JavaTailor、Artemis）缺乏对 IR 演化的感知；优化导向工具（如 MopFuzzer）仅关注粗粒度的优化类别（如方法内联、循环展开），且主流工具每轮仅执行单一 mutator，难以构造多节点交互所需的复合 IR 拓扑；直接变异 IR 的方案（如 CrossLangFuzzer）则易破坏语言语义与字节码合法性，且难以为 JIT 优化提供真实的运行时 Profiling 上下文。
2. **缺乏轻量级可观测反馈**：直接转储并对比完整 IR 图开销极高且难以度量（如 HotSpot `PrintIdealGraph` 对 100 行 Java 程序即输出约 100 万行日志，§3.3），而仅记录优化类别又会混淆同一类别内语义截然不同的重写规则。

**核心洞察**：EvoFuzz 坚持从合法源码出发以同时保障 IR 合法性与运行时 Profiling 上下文，并通过**语义角色驱动的节点变异器（Node Mutators）**诱发特定类型的 IR 节点、以**触及 IR 变更的优化路径集合及其对称差集合距离（Evolution Profiling）**作为节点演化的轻量级可观测代理，再利用**一阶马尔可夫链驱动的组合感知调度（Combination-Aware Scheduling）**序贯组合多个 mutator，从而高效探索节点演化组合空间（§1，§3.1）。

## 核心设计

EvoFuzz 采用“种子选择 → 组合式变异器选择 → 执行与反馈更新”的三阶段闭环调度框架（§3.1，算法 1），由 Python 控制端（约 6,570 行）与 Java 变异执行端（约 3,790 行）协同实现（§3.6）：

1. **跨编译器可移植的节点变异器（Node Mutators，§3.2，表 1）**：
   - 基于语义角色将 IR 节点划分为四个与具体编译器无关的通用类别（已在 HotSpot C2、Eclipse OpenJ9 Testarossa 与 GraalVM 上验证适用性），并据此设计源码级变异规则：
     - **算术与逻辑运算节点（`Basic-Math Mutator`）**：通过加减乘除及与、或、异或、按位取反等算子嵌套构造复杂表达式；
     - **控制流节点（`For-Loop Mutator`）**：插入多样化 `for` 循环以重构控制流骨架；
     - **内存操作节点（`Arr-Access Mutator`）**：生成不同维度与索引模式的数组读写及 `System.arraycopy`；
     - **类型系统与转换节点（`Type-Conv Mutator`）**：引入显式类型转换、自动装箱（如 `Long.valueOf`、`Integer.valueOf`）与拆箱。
   - 变异规则内置占位符机制（如 `$stmt()`、`$Type`），使不同类别的变异器能够相互嵌套，生成跨类别的复合源码与 IR 结构。

2. **轻量级演化剖析与集合距离反馈（Evolution Profiling，§3.3，图 2–3，定义 3.1–3.2）**：
   - **优化路径粒度观测**：针对优化类别过粗、全图对比过重的问题，EvoFuzz 仅追踪最终到达 IR 节点创建、替换、消除、重连或类型细化等变更操作的优化路径（图 2 以 HotSpot `AddINode::Ideal` 为例，区分同属 AddNode 规范化的 `{L1, L3, L4}` 与 `{L1, L6, L8, L10}` 两条不同演化路径）。
   - **编译期插桩实现**：使用 Clang SanitizerCoverage（`-fsanitize-coverage=trace-pc-guard`）在编译器优化函数的控制流边插入回调，并通过 `libbacktrace` 解析为“源文件—函数签名—行号序列”构成的函数局部执行路径；对同一 100 行程序仅产生约 1 万行日志（约为 `PrintIdealGraph` 的 1%）。
   - **集合建模与集合距离**：因无法从源码直接控制编译器内部阶段顺序（phase ordering），将测试用例 $t$ 触发的优化路径建模为集合 $P(t) \subseteq \mathcal{E}$，定义集合距离为两路径集合的对称差基数（定义 3.2）：
     $$D_{s_i, s_j} = |s_i| + |s_j| - 2 \cdot |s_i \cap s_j|$$
   - **实证有效性**：对前述 105 个缺陷中可在 OpenJDK 27 稳定复现的 61 个缺陷计算两两集合距离，所有配对距离中位数达 **1,501**（图 3）；在 HotSpot 17 上对 16 种编译配置对比优化路径集与 `PrintIdealGraphLevel=3` 提取的 IR 演化集的 Jaccard 距离，Spearman 秩相关系数达 $\rho = 0.757$（未归一化对称差为 $\rho = 0.759$），证明优化路径集合差异能有效代理 IR 节点演化差异。

3. **基于一阶马尔可夫链的组合感知调度（Combination-Aware Scheduling，§3.4）**：
   - 每轮调度序贯选择并应用 $N_{steps} = 2$ 个 mutator，以构造需要多节点协同的复合 IR 模式（如同时生成 `AddI` 与 `SubI(0, y)`）。
   - 除了常规的 seed 优先级、mutator 优先级与 seed-mutator 优先级外，新增记录有序对 $(m_i, m_j)$ 历史收益的 **mutator-mutator 优先级**；选择第 $k$ 个 mutator 时以上一步选中的 $m_{prev}$ 作为条件上下文按权重概率采样（采用一阶而非高阶马尔可夫链以避免状态空间指数级增长），同时随测试推进提高未探索组合的优先级。
   - 综合新发现路径数 $N_p$、相对种子的归一化集合距离以及缺陷触发指示 $B$ 计算奖励（§3.4，超参数 $H_p = 200, H_d = 300, H_b = 200$）：
     $$S_{reward} = \left(1 + \frac{N_p}{|s_{new}|}\right)^{\frac{3}{2}} \cdot H_p + \frac{D_{s_{new}, s_{seed}}}{|s_{new}| + |s_{seed}|} \cdot H_d + B \cdot H_b$$
     随后以 $\alpha = 0.75$ 的指数加权移动平均（EWMA）回传更新四类优先级。

4. **多预言机协同与逆序测试用例精简（§3.5）**：
   - 部署三类互补 Test Oracles：Crash Oracle（检测 `hs_err_pid.log` 与 core dump）、Exception Consistency Oracle（对比 `-Xint` 解释模式与 `-Xmixed`/`-Xcomp` 编译模式的异常类型）与 Result Consistency Oracle（对比上述模式下的 `stdout`）；对后两类预言机通过预过滤器剔除依赖时间戳、随机数及默认 `Object.hashCode()` 的固有非确定性用例。
   - 发现缺陷后，按记录的 mutator 调用顺序**逆序**逐一尝试撤销变异，在保留缺陷复现的前提下精简出最小关键测试代码。

## 关键证据

作者在双路 Intel Xeon Gold 5317（3.00 GHz，12 核）、192 GB RAM、Ubuntu 20.04.1 平台上对 OpenJDK HotSpot、OpenJ9 与 GraalVM 开展了长周期缺陷挖掘及对照消融实验（对照与消融均在 HotSpot 17 上以固定 100 个 JavaFuzzer 种子运行 10 次独立 12 小时试验，§4.1）：

- **真实生产 JVM 缺陷挖掘（§4.2，表 2–3，图 4）**：
  - 在 HotSpot（8/11/17/21/25/27，约 3 个月）、OpenJ9（17/27，约 3 个月）与 GraalVM（25，7 天可扩展性评估）中共发现 **45 个**独立 JVM 缺陷（HotSpot 22、OpenJ9 17、GraalVM 6），其中 **37 个已获开发者确认**（17/15/5）、**10 个已修复**（3/6/1）；HotSpot 缺陷中 14 个（约 64%）被标记为 P3 或更高优先级。
  - 缺陷类型覆盖 Crash（28 个）、Inconsistency（15 个，HotSpot 5 个、OpenJ9 10 个）与 Exception（2 个，OpenJ9）。组件分布（表 3）显示绝大多数缺陷集中在 JIT 优化模块，仅 6 个位于 Runtime；**循环优化（Loop Optimization）**在 HotSpot（5 个）与 OpenJ9（4 个）中均是缺陷最多发的模块，代表性案例 `JDK-8376231`（图 4）正是因循环 strip-mining 后外层 OSM Loop 被依据 Profiling 消除但未更新内层循环父节点引用而触发断言崩溃。
- **编译器覆盖率与演化空间探索（§4.3.1–§4.3.2，图 5–7）**：
  - **C2 行覆盖率**：12 小时平均达到 **75.4%**，相比 MopFuzzer（68.7%）和 Artemis（66.8%）分别取得 9.8% 与 12.9% 的相对提升（绝对提升约 7 个百分点）。
  - **优化路径与集合距离**：12 小时平均触发 **17,836.2** 条唯一优化路径，为 MopFuzzer（9,213.2）的 **1.9×**、Artemis（10,241.0）的 **1.7×**；12 小时试验均值集合距离中位数达 **1,760.3**，为 MopFuzzer（504.3）的 **3.5×**、Artemis（578.5）的 **3.0×**。
- **受控 12 小时缺陷检测对比（§4.3.3，图 8）**：
  - 在近期 HotSpot 17 上，EvoFuzz 在 12 小时内触发 8 次（3 个独立缺陷），MopFuzzer 与 Artemis 均为 0；在早期 HotSpot 17（2022-05-19 版本）的 10 次独立 12 小时试验中，EvoFuzz 在全部 10 次试验均发现缺陷（9 次发现 1 个，第 8 次发现 2 个），MopFuzzer 仅在第 5 次发现 1 个，Artemis 全为 0。
- **剖析运行时开销（§4.4，表 4）**：
  - 开启演化剖析时每轮平均耗时 100.2s（Prepare 4.9s、Execute 94.6s、Feedback 0.7s），关闭时为 79.5s（5.0s / 72.7s / 0.8s），引入 **26.0%** 相对开销（每轮增加 20.7s），整体时间仍主要由编译与执行测试用例主导。
- **消融实验（§4.5，图 6–7）**：
  - 去掉组合感知调度与反馈的 `EvoFuzz_rand` 虽然凭借相同的节点变异器仍能覆盖 17,397.3 条优化路径，但 12 小时集合距离中位数降至 1,345.2，完整版相对提升 **30.9%**；
  - 将节点变异器替换为 MopFuzzer 优化类别变异器的 `EvoFuzz_coarse` 唯一路径数骤降至 **9,107.9**、集合距离中位数降至 **773.7**（仍为 MopFuzzer 的 **1.5×**），验证了细粒度节点变异器与马尔可夫调度各自不可或缺的贡献。

## 隐含假设与批判性分析

1. **优化路径代理的信息损失（§5）**：虽然优化路径集与 IR 演化集具有较高相关性（$\rho = 0.757$），但路径本质上仍是编译器控制流信号；同一控制流路径上仅因节点类型属性或数据流边拓扑不同而引发的微妙演化差异无法被路径完全刻画，这限制了对更深层语义约束违背的区分度。
2. **源码插桩依赖与跨 JVM 评估深度不对称（§3.3，§4.1–§4.3）**：演化剖析依赖对编译器源码进行 Clang SanitizerCoverage（`-fsanitize-coverage=trace-pc-guard`）重编与 `libbacktrace` 符号解析，这意味着必须拥有目标 JIT 编译器的可编译源码且承担约 26.0% 的运行时插桩开销。同时，覆盖率、路径数、集合距离与可控缺陷对比均仅在 C++ 编写的 OpenJDK HotSpot 17 上完成；论文虽在 OpenJ9 与 GraalVM 上进行了长期缺陷挖掘，但未明确说明针对以 Java 实现的 Graal 编译器是如何等价部署或适配底层 C/C++ SanitizerCoverage 反馈机制的。
3. **手工节点变异器的覆盖边界与单轮步长限制（§3.2，§3.4，§5）**：当前仅围绕 4 类语义角色手工定义了有限的节点变异器，难以覆盖复杂生产 JIT 中的全部 IR 节点类型（如异常处理、并发同步、反射及多态去虚拟化等，§5）；此外，一阶马尔可夫调度每轮仅固定应用 $N_{steps} = 2$ 个 mutator，对于需要三步以上特定结构嵌套才能激发的复杂演化链，单轮变异构造能力仍依赖多轮种子积累。
4. **受控对比的种子集分布偏向（§4.1，§4.3.3）**：12 小时可控对比固定采用 100 个 JavaFuzzer 合成程序作为初始种子（未纳入真实应用或大型回归测试集作为受控对比起点），在此设定下基线在早期 HotSpot 17 上 10 次试验仅合计检出 1 个缺陷（Artemis 为 0），一定程度上反映出该固定种子预算对全局模板检索型基线较为严苛。

## 关联脉络

- **核心技术概念**：[[Fuzzing]]、[[JIT-Compilation]]、[[Compiler-Testing]]、[[Graph-Based-IR]]。
- **JVM JIT 模糊测试直接谱系**：本文直接对比并演进自探索编译模式交织的 [[Artemis]] 与探索优化类别交互的 [[MopFuzzer]]，并与模板合成类的 [[JavaTailor]]、覆盖率引导的 [[JITfuzz]] 及协同调度类的 [[SJFuzz]] 共同构成 JVM 测试谱系；同时借鉴了面向 JavaScript JIT 优化主干路径引导的 [[OptFuzz]]、对称差集合度量及基于马尔可夫链建模的灰盒模糊测试思想。
- **同期编译与安全测试工作**：在同届 ATC 2026 的程序分析与模糊测试脉络中，[[DeSan-ATC26]] 与 [[SubSan-ATC26]] 致力于降低内存安全 Sanitizer 在模糊测试与 CI 中的运行时插桩开销，而 EvoFuzz 则聚焦于编译器内部 IR 演化的细粒度反馈与组合调度，两者分别从“提升单次测试执行效率”和“优化编译器内部缺陷探索信号”两个正交维度推进系统级自动化测试。
