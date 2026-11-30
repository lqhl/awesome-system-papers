---
type: concept
title: ML 编译器与 Kernel 生成 (ML Compilers and Kernel Generation)
aliases: ["ML Compilers", "Kernel Generation", "Mega-Kernel", "Tile-Level Compilation", "Dataflow Planning"]
tags: [ml-compiler, kernel-generation, mega-kernel, dataflow, cuda-graph, autotuning, gpu, fpga]
updated: 2026-11-30
---

# ML 编译器与 Kernel 生成 (ML Compilers and Kernel Generation)

**ML 编译器与 Kernel 生成** 指把「算子图 + 硬件描述」映射为「可执行的分块、流水与通信调度」的全部决策：算子边界如何处理、中间张量是否物化、计算与通信如何在时间上错开、片上资源（SM、寄存器、共享内存、NoC、vFPGA）如何分配。

OSDI 2026 给出了密度极高的一组证据：[[MPK-OSDI26]]（多卡张量程序编译成单个 mega-kernel）、[[GraCE-OSDI26]]（编译支持解锁 CUDA Graph）、[[VTC-OSDI26]]（虚拟张量消除搬运）、[[Syncopate-OSDI26]]（chunk 级算通重叠）、[[Soi-WarpSpecialization-OSDI26]]（软件流水与 warp 特化联合求解）、[[TileLoom-OSDI26]]（空间数据流 tile 规划）、[[muShell-OSDI26]]（FPGA shell 微内核化）与 [[qTPU-OSDI26]]（量子—经典统一 IR）。它们把一条主轴推到台面上：**关键分歧不再是「优化什么」，而是「什么时候做决定、由谁仲裁」——编译期穷举/求解，还是运行期自适应。**

---

## 概念定义与问题空间

七篇工作各自击中一类结构性失配，且都能用数字定位：

1. **算子边界同时是同步边界**（[[MPK-OSDI26]] §1）：同 stream 相邻 kernel 的隐式 barrier 禁止跨算子软件流水；依赖只在算子粒度表达，于是 MatMul 后的 AllGather 必须等整个 MatMul 完成，尽管每个通信 task 只依赖一个输出块。Qwen3-8B 每 token 需 **293** 次发射，A100 上 decode **14.5 ms**，而按「16 GB 参数 / 1.6 TB/s」估算的下界约 **10 ms**。
2. **发射与重放开销与 GPU 算力增速背离**（[[GraCE-OSDI26]] §2.1）：单次 launch 仍要 **5–10 µs**，而 DALLE2（batch 1 推理）一段计算发射 **740+** kernel、GPU 执行仅 **3.4 ms**、端到端 **14 ms**——约 **75%** 时延来自 CPU 发射。CUDA Graph（CG）也不是免费午餐：63 个 PyTorch 应用的 **116** 个 CG 中，**25%（29/116）** 反而更慢，最差 **397%**。
3. **中间张量物化**（[[VTC-OSDI26]] §1）：Llama-3 8B 单层 decode 中，QKV projection 与 FlashDecoding 之间那串 Split/Reshape/ScatterND/Slice/Expand/Transpose 的总耗时**超过两个计算 kernel 之和**，TensorRT 融合后仍需 **6 个 kernel**。
4. **通信与计算被 kernel 边界串行化**（[[Syncopate-OSDI26]] §1）：把计算切成多个短 kernel 来做重叠会落进 **wave quantization** 低效区（tile wave 不足），并在时间线尾部留下几乎无法重叠的通信长尾。
5. **片上资源的手工分配不可持续**（[[Soi-WarpSpecialization-OSDI26]] §1–§3）：Hopper→FA3、Blackwell→FA4 各隔约一年，其间大量推理算力被浪费。软件流水要喂满固定功能单元，却受四个障碍制约：大 GEMM 需多 warp 协作发起、**255 寄存器/线程**上限、TMA 一类变长延迟操作、以及阻塞同步（`GEMM.WAIT` 打断并发 `EXP`）——它们恰好被 warp 特化一一化解。
6. **空间加速器的 grid 层没有硬件调度器**（[[TileLoom-OSDI26]] §1）：Tenstorrent 的 64 核可同时访问各自 scratchpad，聚合带宽约 **24.5 TB/s**（H100 L2 为 6 TB/s），但放置、分区与 NoC 调度全部暴露给编译器，用户只能依赖厂商手写的 TT-1D/TT-2D 模板。
7. **硬件组合粒度被编译期锁死**（[[muShell-OSDI26]] §2.3）：单体加速器范式下改一个子模块要重综合整个加速器；Coyote v2 在 U280 上开 8 个 vFPGA 时每个只剩 **10.8%–12.5%** 容量；Vitis Vision 应用里共享模块最多占 **80%** 资源；任务切换要付约 **58 ms** 的 PR。

---

## 核心机制与技术分类

按「编译器改变了程序结构的哪一维」分为四类，它们对应四个不同的搜索空间。

### 1. 算子边界：消灭、穿透、还是保序发射

- **消灭边界（mega-kernel）**——[[MPK-OSDI26]]：把计算与跨卡通信的表示从整卡粒度下推到**单个 SM**。tGraph 的节点是跑在一个 SM 上的 task 或做同步的 event，边是分块级依赖。编译期统计说明了由此暴露的并行度：Qwen3-8B 的 **293** 个算子切成 **13,867** 个 task；event 融合把 **69,000–162,000** 条生产者—消费者依赖压到 **1,142–2,366** 个 event（**37–118×**，MoE 收益最大）；BFS 线性化把后继编码从 **110,932 B** 降到 **18,928 B**（**4.4–5.9×**，MoE 达 **15.0×**）。运行期由 SM 内 worker/scheduler 用 `atomicAdd` 环形队列**完全去中心化**调度，kernel 内调度只占总运行时 **0.28%**；每算子按「执行时长是否数据相关」打 JIT/AOT 标签，遇到全局 barrier 清空累积失衡。
- **穿透边界（虚拟张量）**——[[VTC-OSDI26]]：承认 kernel 边界存在，只把跨越边界的**物化**换成映射。虚拟张量 $V=(F,P_1,\dots,P_n)$ 只保存下标映射与物理张量指针，且**只改 kernel 的全局 I/O（stage 1/3）、不动计算（stage 2）**，因此能复用已高度优化的计算 kernel。收益性判据是仿射偏移的「连续维度」：完全连续（Type I）必然有益，部分连续（Type II）要求最内连续块超过 coalescing 尺寸。自动构造用 VTOG 机会图 + 全局贪心（$O(|V|^2)$），边权由 profiling 给出。
- **修好既有边界表达力（CUDA Graph）**——[[GraCE-OSDI26]]：不消灭 kernel，而是让硬件图捕获真正可用。三步：CGCT 用 InductorIR 的 debug 元数据回溯到 Dynamo 字节码做 IR 重写（把 CPU 驻留标量搬到 GPU、把 memcpy 提升出捕获区）；Parameter Indirection 把参数从「指针」改成「指针的指针」，重放前只更新 **8 字节**，用自定义 LLVM pass 改写 Triton kernel 的 PTX 签名，厂商库则退回 NVRTC prelude kernel + `cudaGraphKernelNodeSetParam`；SCG 在编译期对每个候选实测「无 CG / 有 CG / 有 CG+PI」三态并缓存最优。
- **把边界变成可搜索的划分点**——[[qTPU-OSDI26]]：hybrid Tensor Network 让量子与经典张量进入同一张连通图，量子误差与经典 FLOPs 成为同一条帕累托前沿上的两个坐标，「哪些子电路该上 QPU」因此从程序员手写 `@qkernel`/`@ckernel` 变成编译器搜索的决策（§6）。

### 2. 时间维：流水、特化与 chunk 级重叠

- **软件流水 × warp 特化联合求解**——[[Soi-WarpSpecialization-OSDI26]]（Twill）：先用 ILP 求最优 modulo schedule，再把 $(M,I)$ 与 warp 分配、寄存器上限、跨 warp spill、并发约束一起丢给 SMT（Yices2 QFLIA），要求 $I^*$ 与原 $I$ 相同。关键工程是**成本归一化**：128×128×128 GEMM 约 1000 周期，周期数直接进模型会让规模指数爆炸，于是单独解一个 ILP 把成本向量按比例缩放到 $U=300$ 的分辨率（SCIP 求解，**500 ms 内**得全局最优）。
- **chunk 级算通重叠**——[[Syncopate-OSDI26]]：引入介于全局逻辑张量与本地计算 tile 之间的 **chunk**，用 `P2P`/`Collective` + `dependency` 描述任意 rank 异构的通信计划，再由 **tile-scheduler swizzling** 让计算按「谁的 chunk 先到就先算谁」重排——重叠完全由调度获得，不需要重排 kernel。同一语义 schedule 可落到 5 种后端（copy engine、专用 SM 的 TMA、共址 SM 的 TMA、专用/共址 SM 的 load-store），形成可搜索空间。

### 3. 空间维：tile 到核与 NoC 的映射

[[TileLoom-OSDI26]] 承担「GPU 上本该由硬件调度器做的事」：前端把 Triton/Helion 降到数据流无关 MLIR；规划决定逻辑 tile grid 如何落到 8×8 物理核与波次上；复用分析按「访存的仿射表达式里出现了哪些归纳变量」判定空间复用与时间复用，并按容量丢弃超 footprint 的提升选项；后端降到 TT-Metalium。硬件用自定义 `df` dialect 描述（每核 L1 约 **1.5 MB**、4 个 DRAM 通道），分层性能模型由内向外聚合，最终取 top-$k$ 候选进真机 profiling 选 top-1。

### 4. 硬件组合维：把「编译期特化」换成「运行期组合」

[[muShell-OSDI26]] 把微内核模型套到 FPGA：加速器 = 一组可共享硬件模块 + 硬件级 IPC。每 vFPGA 一个 **CEU**（置于静态区，PR 无法篡改），互连保持静态连接但由随流携带的 **route ID** 动态路由，改拓扑不需重编 shell；capability 定义任务之间、任务与内存缓冲之间的**数据流方向**。决策成本因此换量级：组件已就位时只需更新缓冲与 capability（每次 **2–3 µs**），而 Coyote 单次 PR 约 **58 ms**——快 4 个数量级；代价是吞吐平均低 **3.3%**（内存网关开销可忽略，`μShell_mono` 与基线差 ±1.4%），且只支持**无状态**加速器的跨应用共享。

---

## 跨论文对比与演进张力

| 论文 | 编译期决策 | 运行期自适应 | 仲裁方式（谁定夺） | 硬件/结构绑定 | 代表性收益 |
|---|---|---|---|---|---|
| [[MPK-OSDI26\|MPK]] | task 分解、event 融合、JIT/AOT 标签、分页 SMEM | kernel 内去中心化调度、JIT task 吸收负载不均 | 编译期结构 + 运行期事件驱动 | SM 数、NVSHMEM、batch 为 2 的幂的 tGraph 预生成 | 吞吐 1.0–1.7×；多卡 1.1–1.4×（vs SGLang/vLLM） |
| [[GraCE-OSDI26\|GraCE]] | CGCT 语义重写、PI 指针间接化、SCG 三态选优 | 无（重放全静态） | **全实测**（逐候选测） | PyTorch2 内部 IR、CUDA 12.4+、目标机型 | 几何平均 **29%**，最高 **3.36×**（XLNET 413 个 kernel） |
| [[VTC-OSDI26\|VTC]] | 虚拟张量策略（VTOG + 贪心） | 无 | 实测边权 + 定理剪枝 | ONNX 18 个搬运算子的手写规则、Triton/TorchInductor | 平均 **1.28×**、最高 **1.93×**；显存 −17.5%/−60% |
| [[Syncopate-OSDI26\|Syncopate]] | chunk 尺寸、后端、SM 数、tile 序、split factor | chunk 级 wait set（最小等待集合） | **全实测**自调优 | 单节点 8×H100 NVLink、固定 shape bucket | 平均 **1.3×**、最高 **4.7×**；达最佳手工 kernel 的 99.8%/104% |
| [[Soi-WarpSpecialization-OSDI26\|Soi]] | modulo schedule、warp 分配、寄存器预算 | 无（静态流水） | **求解器**（ILP + SMT，带最优性保证） | 单层无控制流循环、目标架构成本表 | 距 FA3 **1%**、FA4 **2%**；28 s vs PipeThreader 315 s |
| [[TileLoom-OSDI26\|TileLoom]] | 时空映射、广播模式、循环提升层级 | 无（静态规划） | 解析模型筛 top-$k$ + 真机打分 | `df` 描述的 2D mesh（Wormhole/Blackhole）、仿射访存 | FA **1.88–2.06×**、Mamba **10–55×**、GEMM 0.95–1.10× |
| [[muShell-OSDI26\|μShell]] | 不在编译期决定模块组合 | bitstream registry + 重叠度调度 + 动态 route ID | 运行期（非抢占，按 bitstream 重叠度选应用） | vFPGA 不可互换，需 (逻辑 × vFPGA) 份 bitstream | 吞吐 −3.3%，调度延迟 −24–35%，部署 58 ms → 2–3 µs |

### 主轴：编译期搜索 vs 运行期自适应

1. **决策时机的成本结构完全不同**。编译期是「一次性时间换运行期零开销」：[[Soi-WarpSpecialization-OSDI26]] 每 kernel 数十秒到几分钟（「快不是目标」），[[VTC-OSDI26]] 每配置 profiling **< 10 秒**、端到端 **< 10 分钟**，[[GraCE-OSDI26]] 编译时间平均 **2.21×**（最差 506 s），[[ADAngel-OSDI26]] 则约 **5.7 小时/模型/芯片**（见 [[Quantization]]）。运行期是「每次执行的常驻税」：[[MPK-OSDI26]] 的 kernel 内调度占 **0.28%**，[[ECHO-OSDI26]] 的图内元数据管理合计 **1.15 ms = 全层解码延迟的 0.28%**，[[muShell-OSDI26]] 用 **3.3%** 吞吐换可组合性。真正的差别在**复用半径**：编译期成本的乘积项是「模型 × 硬件 × shape bucket × 算子数」，而把决策搬进 kernel（MPK/ECHO）或搬进运行期组合（μShell）后这项乘积直接消失。五篇编译期方案都没有报告该乘积的实测，这是本批次最系统性的空白。

2. **仲裁者从启发式走向求解器与实测，但「保证等级」差别巨大**：纯求解（Soi，带最优性保证，前提是成本模型与约束集合正确）→ 解析模型 + top-$k$ 实测（TileLoom，模型几何平均误差 **17%**、top-1 比 top-5 低 **7%**，必须真机兜底）→ 全实测穷举（VTC 的 profiling 边权、GraCE 的 SCG 三态、Syncopate 的配置枚举、ADAngel 的 Oracle Policy Map）→ 运行期实测（MPK 按事件激活派发、ECHO 用 EMA 预测阈值）。越往右越不依赖模型，但越难跨硬件迁移（GraCE 的 SCG 必须在**目标硬件**上剖析，TileLoom 要先用微基准反推 `df` 参数）。**演进**：编译器不再靠人肉启发式，但没有一篇把「profile 结果的可迁移性」当作一等问题。

3. **「最优」是用表达能力换来的**。Soi 只支持单层嵌套、无控制流的循环；TileLoom 要求访存仿射化（稀疏注意力、动态路由 MoE 会破坏前提）；VTC 需要 18 个搬运算子的手写映射规则（Gather 这类 data-dependent 索引被结构性排除）；Syncopate 固定 shape bucket。**冲突**：Soi 的「最优性保证」与 TileLoom 的「17% 模型误差」是同一目标的两种极端，而 Soi 的保证只在其约束集合内成立——重现 FA3/FA4 被当作正确性证据，但专家策略只是当时工具链下的工程最优，存在循环论证风险；其 Blackwell 反向实验还需人工收窄寄存器预算才得到最终数字。

### 显式冲突与反转

- **MPK 与 GraCE 是同一收益池的两条互斥路线**。MPK 用单个持久 mega-kernel **取代** kernel 边界（因而也取代 CUDA Graph），GraCE 则**修好** CUDA Graph。二者收益都随「每 kernel 计算量变小、硬件变快」放大：MPK 在小模型与新 GPU 上收益最大，GraCE 在 H100 上平均 29%、A6000 上只剩 18%。**印证**来自同批次外部证据：[[ECHO-OSDI26]] 实测 CUDA Graph 对 DeepSeek-V3.1（dense）**1.2×**、V3.2（稀疏）**1.5×** 吞吐——正是 GraCE 的动机区间；但 ECHO 同时必须自建 graph-friendly allocator（alloc+free **12 µs → 6–8 µs**），说明 CG 的瓶颈已从「捕获资格」转向「图内可变长管理」，而这恰是 PI 不覆盖的一类。可惜 GraCE 的 25 个负载**完全没有** LLM 服务栈，两条路线的可比性被切断。
- **「编译期优化必然有益」被自己的负结果反驳**。[[VTC-OSDI26]] 在 H100 + vLLM 上只得到端到端 **1.011×**，强行施加反而 **−8%**——vLLM 的 cuBLAS MatMul 快于 VTC 的 Triton kernel；[[TileLoom-OSDI26]] 在 GEMM 上只有 **0.95×**（TTNN 已达峰值约 70%）。编译器优化是**乘数**而非加数，上限由底座 kernel 质量决定；这也解释了为何 [[Soi-WarpSpecialization-OSDI26]] 最终要把 Twill 流水线**手译成 CUDA C++**（Triton 在内存分配、布局转换、同步插入上做了错误决定）——「编译器取代人肉」仍留着一块人工 lowering 的缺口。
- **两种「语义保持」的证据等级**。VTC 的等价性是定义使然（只改 I/O，不改计算），因此「零精度损失」是构造性结论；Syncopate 声称「preserves the original numerical semantics」，但换后端就换了归约顺序（网内 NVSHARP 归约 vs 本地归约、ring 分片累加 vs 单次归约），论文没有逐位或误差界验证。二者都叫「语义保持」，可核查性却差一个量级。
- **muShell 是一条方向相反的曲线**。GPU 侧的共识是把决策**搬到编译期**（穷举、求解、profile），FPGA 侧却把组合决策**搬到运行期**并主动付 3.3% 吞吐。原因在重配置成本：GPU 换调度不需要硬件动作，FPGA 换逻辑要付 58 ms 的 PR，编译期特化因此被迫变粗。可迁移的判据是——**决策时机取决于「特化收益」与「改主意的基础设施成本」之比**，而非抽象意义上的「静态更好/动态更好」。

---

## 开放问题与批判

1. **动态形状是整个谱系的共同盲区**。MPK 按 batch size 的 2 的幂预生成多个 tGraph（落两档之间时要么浪费要么重编译，未报重编译次数与时延）；Syncopate 专门化到固定 shape bucket；Soi 只处理单层循环；VTC 未讨论形状变化是否触发重编译；GraCE 的 SCG 决策只对编译期那组配置有效。而 LLM 的连续 batching 与逐请求变长序列恰恰连续改变形状——[[MPK-OSDI26]] 明确把在线、突发、混合 prefill/decode 的请求流排除在评测之外（offline batched、prompt 固定 64 token、最大 batch 16）。
2. **编译期成本的乘积债务与时效性**。一次 profile 绑定特定驱动、固件、频点与散热状态；GraCE 观察到 PI 的 D2D→H2D 交易在小对象上会反转，Soi 的 $U=300$ 是没有敏感性分析的魔法数。需要的是「代价模型的置信区间 + 失效检测」，而不是更快的求解器。
3. **正确性论证普遍弱于性能论证**。tGraph 的事件融合/规范化只有功能性验证，没有等价性证明或竞争检测；VTC 的「部分连续」判据依赖 coalescing 的经验阈值；μShell 的 capability 失败路径没有恶意模块的对抗实验；MPK 的寄存器用量被固定为所有 task 类型的最大值（共享内存可分页、SM 可复用，只有寄存器没被池化）。
4. **运行期自适应与上层调度目标冲突**。MPK 把 page 分配与请求调度搬进 GPU 后，失去了多模型共享、跨副本路由与全局公平性；ECHO 的 graph 化放大了 DP worker 的负载不均；SPEX 的推测预算要与集群吞吐协商（见 [[Speculative-Execution]]）。编译器与集群调度器之间的接口无人定义。
5. **值得单独成页的主题**：mega-kernel / persistent kernel 谱系（FlashDMoE、TileRT 等手写融合）、tile 级 DSL 与空间数据流加速器生态、以及「编译期搜索的经济学」（复用半径与乘积债务）。[[CUDA-Graph]] 已有独立概念页，[[Compute-IO-Overlap]] 覆盖了重叠的另一半（I/O 而非通信）。
