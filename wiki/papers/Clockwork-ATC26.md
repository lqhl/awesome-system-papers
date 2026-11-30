---
type: paper
title: Clockwork：面向可组合网络仿真调度器的编译器
full_title: "Clockwork: A Compiler for Composable Network Simulation Schedulers"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857018.pdf]]"
source_md: "[[3828523.3857018.md]]"
tags: [network-simulation, discrete-event-simulation, compiler, dsl, scheduling]
updated: 2026-11-29
---

# Clockwork：面向可组合网络仿真调度器的编译器

> **原题**：Clockwork: A Compiler for Composable Network Simulation Schedulers

## 核心问题与洞察

在大规模数据中心网络仿真中，离散事件仿真（DES）的**调度层（scheduling layer）**——即从 Future-Event List (FEL) 取事件、分发至处理核、执行因果同步、调用 handler 并将新事件写回 FEL 的循环——主导了端到端运行时间（如 [[Unison]] 报告同步开销在倾斜流量下超过 70%，均衡负载下也占约 20%，§2.1）。过去十年提出了多种加速策略（见表 1）：空间分区（[[Unison]]）、handler 批处理（[[DONS]]）、事件过滤与记忆化（[[Wormhole]]）以及时间量化（[[Days]]）。然而，现有系统将调度策略与特定的运行时和编程模型紧耦合，导致无论**组合现有策略**还是**发明新策略**都面临三大障碍（§1）：

1. **工程代价高昂**：单个调度器（如 Unison 约 3,100 LOC、DONS 约 3,000 LOC、Days 约 8,375 LOC）已需数千行代码，组合两个策略需要理解双方不变量并从头重写执行器。
2. **组合同步极易出错**：每种策略都隐含前提假设，直接嵌套会静默破坏因果序。如 §2.3 与图 2 所示，将 `Batch` 放入 `Partition` 内部会在独立策略原有的 3 个屏障（1、3、4）之外引入 3 个交互同步点（2、5、6）：批处理 drain 窗口必须被分区 safe time 截断、全局累加器必须扩展为三层归约、且跨分区 `Route` 必须严格早于时钟公告 `Announce`。漏掉任一点都会导致程序正常编译运行却输出错误结果。
3. **通用抽象侵蚀性能**：通过虚函数或运行时解释器分发事件来组合策略会引入显著间接开销；论文微基准测试表明，单线程 IR 解释器比静态生成代码慢 9.77×（§6.3）。

**核心洞察**：DES 调度层只决定事件在**何时、何地、以何种顺序**处理，而不检查 handler 的具体计算内容；这与编译器前中后端解耦（如 Halide、TVM、MLIR）结构同构。因此可以将调度语义表达为声明式 DSL，在统一 IR 中通过局部模式匹配 Pass 自动检测并修复跨策略组合冲突，最终经由静态代码生成消除运行时分发开销。

## 核心设计

Clockwork 由声明式 DSL（§4.1）、IR 与正确性修复 Pass（§4.2）、静态代码生成后端（§4.3）以及前端无关的绑定契约 `BindingView`（§5.1）组成（整体流程见图 3）。

### 1. Stage 树 DSL 与关注点解耦（§4.1）

Clockwork 程序是一棵以 `Start(W, S)` 为根、以 `Terminate()` 为叶的 Stage 树（表 2），支持四类可组合调度原语：
- `Partition(work).sync(p).each(S)`：通过 `Define`/`Keep`/`Split`/`Merge` 划分或重整空间域，并按保守同步策略推进各域子流。
- `Batch(W, G[, S]).sync(p)`：按 `FromBinding` 或显式 `Groups` 分组，可选 `DepOrdered`、`Barrier` 或 `Immediate` 同步策略。
- `Filter(f, S)`：对输入事件流应用不透明变换 `f`（如记忆化跳过或时间戳量化取整）后传给子 Stage。
- `Choice(W, g, S1, S2)`：根据不透明守卫 `g` 为不同区域或条件选择分支策略。

DSL 具有三项关键设计：（1）将**工作划分（work）**与**同步协议（sync）**拆分为正交参数，调换同步策略只需改一个参数而非重写引擎；（2）同步参数可通过 `FromTopology`、`FromBinding` 在编译期直接从模型绑定表 `BindingView`（拓扑链路延迟、handler 读写/触发集合、不透明可调用对象名）自动推导；（3）**组合即嵌套**，子 Stage 继承外层作用域的域划分、事件流与时间上界。

### 2. 统一 IR 与局部重写修复 Pass（§4.2）

所有 Stage 独立降级（naive lowering）为表 3 中的 IR 操作（如 `Drain`、`Select`、`Route`、`Transform`、`Execute`、`ComputeSafeTime`、`Announce`、`Reduce`、`ForEachDomain` 等），各自假设自己独占仿真器，递归填充外层的 `[HOLE]` 槽位（图 5 橙色部分）。针对并行 DES 必须满足的五条不变量（$I_1$ 因果序、$I_2$ 归约层次、$I_3$ 同步边界顺序、$I_4$ 状态代数无竞争、$I_5$ 事件与域守恒），编译器按固定顺序执行四个**与具体 Stage 来源无关**的局部模式匹配 Pass（图 5 绿色部分）：

| Pass | 对应不变量 | 局部重写行为 | 细节位置 |
|---|---|---|---|
| Pass 4：域入口规范化 | $I_1, I_4, I_5$ | 将 `ForEachDomain` 外侧标记为 `domain_preserving` 的 `Transform` 与 `Drain` 下沉进域循环内；非保域变换在编译期报错拒绝 | §4.2, 表 4 (E3) |
| Pass 1：Drain 上界收紧 | $I_1$ | 将域循环内所有字面量窗口 `Drain(..., w)` 改写为 `Drain(..., MinBound(w, safe))` | §4.2, 图 5, 表 4 (E1) |
| Pass 2：同步边界重排 | $I_3$ | 交换域内 `Announce` 与 `Route` 的顺序，确保跨分区事件先投递，并将公告时间设为有效上界 `effective` | §4.2, 图 5, 表 4 (E4) |
| Pass 3：三层层次归约 | $I_2$ | 将域内批局部 `Reduce` 扩展为「批内归约 $\to$ 分区内累计 $\to$ 栅栏后全局归约」三级级联 | §4.2, 图 5, 表 4 (E2) |

作者在 **Lean 4** 中形式化了保守调度核心（含 `Sequential`、`Batch`、`Filter`、`Choice`、`Partition` 及四个 Pass），证明了所有通过校验的程序均满足五条编译期不变量（Theorem 1）及与串行基准的观测等价性（$\mathrm{Obs}(\mathrm{Run}_{\mathrm{composed}}(P, B), H) = \mathrm{Obs}(\mathrm{Run}_{\mathrm{sequential}}(P, B), H)$）。由于 Pass 只识别 IR 模式而非 Stage 名称，扩展新策略（例如用 `Filter` 实现时间量化）通常无需修改编译器本身。

### 3. 静态代码生成与零侵入集成（§4.3, §5）

- **静态特化后端（§4.3）**：后端对规范化 IR 的顶层形状（如 `Drain-Execute-Route-Announce` 或 `Choice`/`Filter` 守卫跳板）进行模板匹配，将分区数 $N$、lookahead、handler 分组表、静态 FEL/邮箱数组全部烘焙为编译期常量，生成单个内联 C++ 执行器文件，彻底消除每事件虚表分发。
- **前端解耦与离线两阶段编译（§5）**：原型以 C++17 实现（共 16K LOC）。集成到 `ns-3` 仅需在 `main` 中加入 `CLOCKWORK_INIT` 和 `CLOCKWORK_PREPARE` 两个宏，默认按每 `Node` 粒度自动发现拓扑与读写区域，亦可用 TOML 补充细粒度语义。代码生成与编译均在离线准备阶段完成，不计入仿真关键路径，生成的二进制可跨线程数与多轮实验复用。

## 关键证据

实验在双路 Intel Xeon 6248R（24 核）与 256 GB RAM 机器上基于 `ns-3`（FatTree TCP/DCTCP、路由查找流水线、LeafSpine 交换机流水线及突发遥测模型）进行（§6）：

1. **单策略复现与边界刻画（§6.1，图 6–7）**：
   - **Partition**：相同 76 行 DSL 在 FatTree $k=4$（80 节点）、$k=8$（208 节点）、$k=16$（1,344 节点）上分别达 6.45×（8T）、7.57×（8T）和 13.06×（16T）；当流量集中于单对 pod-to-pod 割边时，受限于跨分区安全时间同步，加速比平台化在约 4.08×–4.09×。
   - **Batch / Filter / Quantum**：LeafSpine 饱和流量下 `Batch` 在 8T 达 2.69×，稀疏流量下无加速；路由查找流水线中 `Filter` 记忆化跳过 97.95% 查询，1T 达 7.86×；时间量化 `Filter`（$Q=10\ \mu\text{s}$）将 640,000 事件压减至 507 步，获得 7.65× 加速，最大单流时间误差为 9,985 ns。
2. **组合收益与负向边界探索（§6.2，图 8–9）**：
   - `Choice` + `Filter`（仅热点交换机记忆化，20% 包落入 2 个热点交换机）：1T 下较基线快 4.30×，较全局记忆化快 3.89×（8T 下仍保持 1.35× 领先）。
   - `Choice` + `Batch`（LeafSpine 仅对占 60% 流量的 1 个热点机架批处理）：8T 下较 `Sequential` 快 1.56×，较全局 `Batch` 快 1.90×。
   - `Partition` × `Quantum`（时空正交维度叠加，突发遥测 512 流 / 200,492 事件）：8T 下单独 `Partition` 为 1.34×，单独 `Quantum`（$Q=1\ \mu\text{s}$）为 1.29×，组合后达 5.58×（较最优单策略提升 4.16×）。
   - **无效组合的快速证伪（图 8）**：在真实黑盒 `ns-3` FatTree $k=8$ 上组合 `Partition` + `Batch` 反而从 7.57× 降至 6.30×（因每个节点仅暴露单个不透明 handler 组，增加分发开销却无额外并行度），验证了用单行 DSL 快速试错的价值。
3. **性能对标手写内核与可编程性（§6.3，图 10，表 4–5）**：
   - 在 FatTree $k=8$ 上与手写系统 Unison 对比：1–4 线程持平，8 线程 7.45× 对比 6.88×，16 线程 7.80× 对比 7.09×（**快 10%**），得益于静态常量特化省去每轮参数查表。
   - 与 `ns-3` 原生串行相比，Clockwork 串行与 8T 产生比特级一致的 FCT，平均 FCT 偏差仅 5.9 $\mu\text{s}$（0.46%），P95 偏差 14.7 $\mu\text{s}$（1.1%），投递字节数与完成流数完全一致。
   - 代码量（表 5）：Stage 组合表达仅需 13–22 行（加上辅助规划与胶水代码共数十行），即可生成 870–3,779 行特化 C++ 代码，较数千行手写运行时降低两个数量级。

## 隐含假设与批判性分析

- **模型契约依赖人工声明或绑定完备性（§4.2, §5.1）**：正确性定理（Theorem 1）成立的前提是 `BindingView` 提供的 lookahead 下界、handler 读写集与事件归属完全准确，且 handler 确定性无早发事件。当模型状态跨越节点共享（如全局控制器或隐式共享内存）而未被显式注册到公共区域时，编译器无法自动发现隐藏依赖，仍可能引入数据竞争。
- **静态特化对动态拓扑与动态参数的约束（§4.3, §5.3）**：为了消除虚分发，分区数 $N$、链路延迟、handler 分组与可调用映射均在离线代码生成阶段烘焙进 C++ 源码。虽然论文展示了通过 `Choice`/重分区守卫支持在预设域规划间切换（§4.1），但若拓扑结构、链路延迟或分区数量随外部输入频繁变化，仍需重新触发离线代码生成与 C++ 编译链接。
- **同步机制聚焦保守协议（§4.2, §7）**：当前 DSL 与 Lean 形式化核心围绕保守同步（lookahead 安全时间窗口）与确定性冲突序构建，尚未覆盖乐观同步（如 Time Warp / ROSS 的状态回滚与反向计算）。对于 lookahead 极小或零延迟环路拓扑，保守框架的并行度仍受物理链路特征限制。
- **黑盒协议栈限制了批处理组合收益（§6.2）**：如 `ns-3` TCP/DCTCP 实验所示，若既有仿真器未拆解内部阶段（ingress/lookup/queueing/egress）的读写边界，仅仅依靠外部编译器无法凭空挖掘 handler 级并行性，仍需模型层配合暴露细粒度结构。

## 关联脉络

- **前置专项网络仿真调度器**：[[Unison]]（细粒度空间分区与保守同步）、[[DONS]]（基于 ECS 数据布局的 handler 分组批并行）、[[Wormhole]]（稳态跳过与事件记忆化）、[[Days]]（时间量化与批量 FEL 插入）分别探索了单一调度轴，Clockwork 将这些策略抽象并统一至可组合的编译器框架中，并在表 1 与表 6 中与 [[ROSS]]、[[SST-macro]]、[[ns-3]] MPI 进行了系统对比。
- **经典并行离散事件仿真（PDES）理论**：保守同步的 lookahead 机制源于 Chandy-Misra-Bryant 算法，而时钟回滚对比参照了 Time Warp 协议。
- **计算与调度分离的编译范式**：[[Halide]]、[[TVM]]、[[MLIR]]、[[Exo]] 等工作证明了在图像处理与张量编译中通过 DSL + IR 重写 + 静态后端解耦算法与调度的有效性；Clockwork 将该范式迁移至具有**动态事件生成与因果时间约束**的离散事件仿真领域。
