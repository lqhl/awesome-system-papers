---
type: concept
title: ML 编译器与 Kernel 生成 (ML Compilers and Kernel Generation)
aliases: ["ML Compilers", "Kernel Generation", "Mega-Kernel", "Tile-Level Compilation", "Dataflow Planning"]
tags: [ml-compiler, kernel-generation, mega-kernel, dataflow, cuda-graph, autotuning, gpu, fpga, mlir, agentic-compilation, approximation]
updated: 2026-11-30
---

# ML 编译器与 Kernel 生成 (ML Compilers and Kernel Generation)

**ML 编译器与 Kernel 生成** 指把「算子图 + 硬件描述」映射为「可执行的分块、流水与通信调度」的全部决策：算子边界如何处理、中间张量是否物化、计算与通信如何在时间上错开、片上资源（SM、寄存器、共享内存、NoC、vFPGA）如何分配。

OSDI 2026 给出了密度极高的一组证据：[[MPK-OSDI26]]（多卡张量程序编译成单个 mega-kernel）、[[GraCE-OSDI26]]（编译支持解锁 CUDA Graph）、[[VTC-OSDI26]]（虚拟张量消除搬运）、[[Syncopate-OSDI26]]（chunk 级算通重叠）、[[Soi-WarpSpecialization-OSDI26]]（软件流水与 warp 特化联合求解）、[[TileLoom-OSDI26]]（空间数据流 tile 规划）、[[muShell-OSDI26]]（FPGA shell 微内核化）与 [[qTPU-OSDI26]]（量子—经典统一 IR）。它们把一条主轴推到台面上：**关键分歧不再是「优化什么」，而是「什么时候做决定、由谁仲裁」——编译期穷举/求解，还是运行期自适应。**

MLSys 2026 把同一条主轴推向两个它原先没有覆盖的坐标。第一个是**决策的供给方**：[[AccelOpt-MLSys26]] 与 [[TritorX-MLSys26]] 让智能体自己写 kernel，[[CatWild-MLSys26]] 把调优做成机群级离线闭环，[[PROMPTS-MLSys26]] 用「诊断—提案」两个智能体先把搜索空间剪枝，[[LLM-AutoTuner-Synthesis-MLSys26]] 更进一步——让 LLM 生成**优化算法本身**。第二个是**数值格式**：[[ApproxMLIR-MLSys26]] 证明近似信息在 JAX 与 C/C++ 两条工具链上「没有家」，[[MixLLM-MLSys26]] 与 [[ScaleSearch-MLSys26]] 说明位宽分配与块缩放因子同样是编译期决策。两条扩展都印证原主轴，也给它补了一个前提：**先得有人（或某个智能体）写得出候选，而且写出来的东西得能被判定为正确。**

---

## 概念定义与问题空间

九类结构性失配，且都能用数字定位；前七类先由 OSDI 2026 量化，后两类在 MLSys 2026 上才被单独识别：

1. **算子边界同时是同步边界**（[[MPK-OSDI26]] §1）：同 stream 相邻 kernel 的隐式 barrier 禁止跨算子软件流水；依赖只在算子粒度表达，于是 MatMul 后的 AllGather 必须等整个 MatMul 完成，尽管每个通信 task 只依赖一个输出块。Qwen3-8B 每 token 需 **293** 次发射，A100 上 decode **14.5 ms**，而按「16 GB 参数 / 1.6 TB/s」估算的下界约 **10 ms**。MLSys 2026 给出同一失效的另一种账本：[[Dataflow-Is-All-You-Need-MLSys26]] 统计 H100 上一个 decoder 层被切成 **K1–K10** 共 **10** 个内核、32 层就是 **320** 次调用；[[MoEBlaze-MLSys26]] 则指出 MoE 的路由缓冲（DeepSeek 一层 `L ≈ 200 万` token、`K = 4`、`d = 6144`、bf16）单层就可能吃掉近百 GB 显存——中间物化不只是慢，还会让训练装不下。
2. **发射与重放开销与 GPU 算力增速背离**（[[GraCE-OSDI26]] §2.1）：单次 launch 仍要 **5–10 µs**，而 DALLE2（batch 1 推理）一段计算发射 **740+** kernel、GPU 执行仅 **3.4 ms**、端到端 **14 ms**——约 **75%** 时延来自 CPU 发射。CUDA Graph（CG）也不是免费午餐：63 个 PyTorch 应用的 **116** 个 CG 中，**25%（29/116）** 反而更慢，最差 **397%**。[[Dataflow-Is-All-You-Need-MLSys26]] 从另一侧量化同一笔税：靠全局内存计数器做依赖追踪的 megakernel，同步开销超过 **200 µs**，在亚毫秒推理里占到延迟预算 **20% 以上**且随设备数增长。
3. **中间张量物化**（[[VTC-OSDI26]] §1）：Llama-3 8B 单层 decode 中，QKV projection 与 FlashDecoding 之间那串 Split/Reshape/ScatterND/Slice/Expand/Transpose 的总耗时**超过两个计算 kernel 之和**，TensorRT 融合后仍需 **6 个 kernel**。[[PyLO-MLSys26]] 把同一笔结构税算到优化器上：学习型优化器的朴素实现要为每个参数张量发起 **74–252** 次 kernel launch，两趟融合后降到 **30–114**。
4. **通信与计算被 kernel 边界串行化**（[[Syncopate-OSDI26]] §1）：把计算切成多个短 kernel 来做重叠会落进 **wave quantization** 低效区（tile wave 不足），并在时间线尾部留下几乎无法重叠的通信长尾。[[DynaFlow-MLSys26]] 在 vLLM / SGLang 上实测：服务 Llama-3-8B（2 卡 TP）与 DeepSeek-V2-Lite（2 卡 EP）、batch 512 时，**网络通信停顿最多让出 15% 的性能**。
5. **片上资源的手工分配不可持续**（[[Soi-WarpSpecialization-OSDI26]] §1–§3）：Hopper→FA3、Blackwell→FA4 各隔约一年，其间大量推理算力被浪费。软件流水要喂满固定功能单元，却受四个障碍制约：大 GEMM 需多 warp 协作发起、**255 寄存器/线程**上限、TMA 一类变长延迟操作、以及阻塞同步（`GEMM.WAIT` 打断并发 `EXP`）——它们恰好被 warp 特化一一化解。同一约束换了硬件就不再靠 warp 特化解决：[[HipKittens-MLSys26]] 指出 AMD 静态划分寄存器（每 SIMD 512 个向量寄存器，单 wave 驻留时切成 256 VGPR + 256 AGPR），于是 NVIDIA 式 producer/consumer 分工在 MI355X 上只能到峰值 BF16 GEMM 的 **80%**；[[FlashAttention-4-MLSys26]] 给出 Blackwell 的**扩展不对称**——张量核从 1 升到 2.25 PFLOPS，指数单元（每 SM 每时钟 16 ops）与共享内存读带宽（每 SM 每时钟 128 字节）纹丝不动，共享内存流量与指数运算合计超过 MMA 计算时间 **25–60%**。
6. **空间加速器的 grid 层没有硬件调度器**（[[TileLoom-OSDI26]] §1）：Tenstorrent 的 64 核可同时访问各自 scratchpad，聚合带宽约 **24.5 TB/s**（H100 L2 为 6 TB/s），但放置、分区与 NoC 调度全部暴露给编译器，用户只能依赖厂商手写的 TT-1D/TT-2D 模板。[[Wave-MLSys26]] 把同一问题表达成抽象层级选错：矩阵核心按 subgroup 而非按单线程访问寄存器，于是源码里塞满随 lane、thread、workgroup 索引变化的地址算术——一个 extend attention kernel 若不让编译器隐式推导寻址，要多写 **15** 条语句算访存索引。
7. **硬件组合粒度被编译期锁死**（[[muShell-OSDI26]] §2.3）：单体加速器范式下改一个子模块要重综合整个加速器；Coyote v2 在 U280 上开 8 个 vFPGA 时每个只剩 **10.8%–12.5%** 容量；Vitis Vision 应用里共享模块最多占 **80%** 资源；任务切换要付约 **58 ms** 的 PR。
8. **算子供给本身的产能瓶颈**（[[TritorX-MLSys26]] §1）：自研加速器的成本不在硅片而在软件栈，门槛被量化为 ATen 覆盖率——**568** 个可测算子、超过 **20000** 个 OpInfo 测试；[[AccelOpt-MLSys26]] 给出时间尺度：H100 发布后 attention kernel 花约一年才到理论峰值约 **37%**，再一年到约 **85%**。GPU 尚且如此，新兴加速器更糟。
9. **精度与数值格式没有归属地**（[[ApproxMLIR-MLSys26]] §1）：复合 AI 系统的 ML 侧走 JAX、非 ML 侧走 C/C++ 与 Polygeist，各有自己的 IR、运行时与 pass，于是「想在端到端系统上统一调精度，找不到任何一个集中的位置」；[[ScaleSearch-MLSys26]] 指出 NVFP4 是唯一把缩放因子存成浮点（8-bit E4M3）的微缩放格式，却默认只用 `absmax(x)/6`；[[Kitty-MLSys26]] 进一步说明 2-bit KV 的精度其实由少数通道决定。

---

## 核心机制与技术分类

按「编译器改变了程序结构的哪一维」分为六类，它们对应六个不同的搜索空间：前四类改变程序的结构（边界、时间、空间、硬件组合），后两类改变**谁来做决定**以及**用什么数值格式执行**。

### 1. 算子边界：消灭、穿透、还是保序发射

- **消灭边界（mega-kernel）**——[[MPK-OSDI26]]：把计算与跨卡通信的表示从整卡粒度下推到**单个 SM**。tGraph 的节点是跑在一个 SM 上的 task 或做同步的 event，边是分块级依赖。编译期统计说明了由此暴露的并行度：Qwen3-8B 的 **293** 个算子切成 **13,867** 个 task；event 融合把 **69,000–162,000** 条生产者—消费者依赖压到 **1,142–2,366** 个 event（**37–118×**，MoE 收益最大）；BFS 线性化把后继编码从 **110,932 B** 降到 **18,928 B**（**4.4–5.9×**，MoE 达 **15.0×**）。运行期由 SM 内 worker/scheduler 用 `atomicAdd` 环形队列**完全去中心化**调度，kernel 内调度只占总运行时 **0.28%**；每算子按「执行时长是否数据相关」打 JIT/AOT 标签，遇到全局 barrier 清空累积失衡。
- **穿透边界（虚拟张量）**——[[VTC-OSDI26]]：承认 kernel 边界存在，只把跨越边界的**物化**换成映射。虚拟张量 $V=(F,P_1,\dots,P_n)$ 只保存下标映射与物理张量指针，且**只改 kernel 的全局 I/O（stage 1/3）、不动计算（stage 2）**，因此能复用已高度优化的计算 kernel。收益性判据是仿射偏移的「连续维度」：完全连续（Type I）必然有益，部分连续（Type II）要求最内连续块超过 coalescing 尺寸。自动构造用 VTOG 机会图 + 全局贪心（$O(|V|^2)$），边权由 profiling 给出。
- **修好既有边界表达力（CUDA Graph）**——[[GraCE-OSDI26]]：不消灭 kernel，而是让硬件图捕获真正可用。三步：CGCT 用 InductorIR 的 debug 元数据回溯到 Dynamo 字节码做 IR 重写（把 CPU 驻留标量搬到 GPU、把 memcpy 提升出捕获区）；Parameter Indirection 把参数从「指针」改成「指针的指针」，重放前只更新 **8 字节**，用自定义 LLVM pass 改写 Triton kernel 的 PTX 签名，厂商库则退回 NVRTC prelude kernel + `cudaGraphKernelNodeSetParam`；SCG 在编译期对每个候选实测「无 CG / 有 CG / 有 CG+PI」三态并缓存最优。
- **拆掉编译器自设的融合边界**——[[Flashlight-MLSys26]]：TorchInductor 对张量收缩走了一条特殊路径（预写 Triton 模板或直接调 cuBLAS），单 GEMM 很快，但这条路径本身就是一道**融合边界**，GEMM 无法与前后算子进同一 kernel。Flashlight 把 GEMM 建模成 `p` 维（并行）+ `r` 维（归约）的广义归约，从而重新落回同一条 loop-level IR；两条规则支撑它：producer 的某个并行维可以**降级**为融合核的归约维（用并行度换掉中间张量往返全局内存），以及把 stable softmax 改写成 online softmax（`exp` 是同态是代数事实，不是注意力技巧）。
- **把边界建模成事件张量**——[[Event-Tensor-MLSys26]]：把 event 从 task graph 的边提升为 IR 的**一等张量**，于是符号形状覆盖形状动态、索引表达式覆盖数据相关动态（MoE 用 topk 与 `exp indptr` 双机制），产物是单张形状通用的持久 megakernel 而不是逐形状重编译。代价写在 §3.1——静态调度路径把数据相关依赖保守重写成 `E[0].notify()` / `E[0].wait()`，退化成一道全局屏障。
- **把「索引」与「数据副本」分开**——[[MoEBlaze-MLSys26]]：承认 token 必须按 expert 排队，但拒绝为排队物化数据——四个纯索引结构（`expert token indices`、`expert token offsets`、`token expert indices`、`token index map`）把路由缓冲从 `O(L×K×d)` 降到 `O(L×K)` 量级；索引构建改成三步免原子、免全局排序，因而不必被拆成多 kernel 流水。
- **让判据本身零额外开销**——[[BLASST-MLSys26]]：稀疏注意力的三类既有做法各有硬伤（要预计算、依赖代理分数、只覆盖 prefill 或只覆盖 decode）。BLASST 的切入点是不新增任何信息源：FlashAttention 的分块 online softmax 本来就在维护 running max，于是「块最大值减 running max 小于 `ln λ` 就跳块」这条判据只加一次比较，却同时砍掉 `exp` 与 rowsum 归约（CUDA core）、`P·V`（Tensor core）与 Value 块的 HBM 加载——同一个判据在 compute-bound 的 prefill 与 memory-bound 的 decode 上命中不同瓶颈，这才是「统一方案」成立的原因。
- **把复用结构写成可重写的表达式树**——[[SpanQuery-MLSys26]]：它指出推理服务器只针对「只追加的 chat 前缀」优化，而 RAG 与嵌套生成打破了块哈希链。做法是把查询写成带交换性约束的表达式树（`✶` 不可交换、`+` 可交换），用四类定点重写规则把树压成序列，vLLM 侧只改了 **492 行**（相对 260,000 行）；非 chat 用例上 TTFT 降 **10–20×**。这是「编译对象从算子图扩展到查询结构」的一个清晰样本。

- **把边界变成可搜索的划分点**——[[qTPU-OSDI26]]：hybrid Tensor Network 让量子与经典张量进入同一张连通图，量子误差与经典 FLOPs 成为同一条帕累托前沿上的两个坐标，「哪些子电路该上 QPU」因此从程序员手写 `@qkernel`/`@ckernel` 变成编译器搜索的决策（§6）。

### 2. 时间维：流水、特化与 chunk 级重叠

- **软件流水 × warp 特化联合求解**——[[Soi-WarpSpecialization-OSDI26]]（Twill）：先用 ILP 求最优 modulo schedule，再把 $(M,I)$ 与 warp 分配、寄存器上限、跨 warp spill、并发约束一起丢给 SMT（Yices2 QFLIA），要求 $I^*$ 与原 $I$ 相同。关键工程是**成本归一化**：128×128×128 GEMM 约 1000 周期，周期数直接进模型会让规模指数爆炸，于是单独解一个 ILP 把成本向量按比例缩放到 $U=300$ 的分辨率（SCIP 求解，**500 ms 内**得全局最优）。
- **chunk 级算通重叠**——[[Syncopate-OSDI26]]：引入介于全局逻辑张量与本地计算 tile 之间的 **chunk**，用 `P2P`/`Collective` + `dependency` 描述任意 rank 异构的通信计划，再由 **tile-scheduler swizzling** 让计算按「谁的 chunk 先到就先算谁」重排——重叠完全由调度获得，不需要重排 kernel。同一语义 schedule 可落到 5 种后端（copy engine、专用 SM 的 TMA、共址 SM 的 TMA、专用/共址 SM 的 load-store），形成可搜索空间。
- **把顺序执行序换成可编程调度**——[[DynaFlow-MLSys26]]：不动框架与模型代码，在逻辑模型与物理实现之间插入一层执行基底，整个系统是 **4.1K 行 Python** 的 `torch.compile` 后端。前端只给三个原语（`split` 建 micro-batch、`get_ready_ops` 查控制依赖已满足的子图、`execute` 派发），后端用「静态分析出引用计数与 `prealloc` 标记 + 注册 hook 把算子输出写进预分配 buffer 的正确切片」把 re-sharding 变成零拷贝；静态优化则**下沉到子图级**——每个 micro-batch × 每个子图各捕获一张 CUDA Graph，所有子图与 batch size 复用同一个 graph pool。
- **让硬件按构造重叠**——[[Dataflow-Is-All-You-Need-MLSys26]]：在 SN40 上把「同步式执行模型的结构税」换掉——KernelLooping 用数据流分析找出参数使用模式严格一致的连续调用并折成外层循环，BatchStreaming 在 decoder 层间插非阻塞通道拆掉批同步，ScheduleOffloading 让硬件编排连跑多个 token（收益在展开因子约 **20** 时饱和）。反面参照正是 megakernel 的全局内存计数器依赖追踪（超过 **200 µs**）。
- **按最稀缺的单元重排流水**——[[FlashAttention-4-MLSys26]]：ping-pong 之外把 rescale 拆到独立的 correction warpgroup（因为 P 经 TMEM 而非寄存器传递），`2^x` 只对每行 **10–25%** 的元素做 FMA 软件模拟（全量模拟会因寄存器压力反而 spill），条件重缩放只在 `m_j − m_{j−1} > τ` 时执行、`τ` 取 `log2(256) = 8.0`；反向用 2-CTA MMA 把共享内存流量与全局原子归约同时减半，调度用 LPT。
- **把并行度做进注意力掩码**——[[TiDAR-MLSys26]]：扩散并行快但质量差、自回归质量高但慢，TiDAR 用结构化掩码（只有最后一个解码块双向、前缀全因果）在**一次前向**里同时完成「按链式联合分布做拒绝采样」与「对拒绝采样所有结果并行预草稿」；因为每步 token 数与注意力模式固定，掩码可预先初始化并按前缀长度切片复用（Flex Attention 实现）。1.5B 上 **4.71×**、8B 上 **5.91×**，且作者强调 KV cache 是精确的——没有任何 token 的 KV 被重算。

### 3. 空间维：tile 到核与 NoC 的映射

[[TileLoom-OSDI26]] 承担「GPU 上本该由硬件调度器做的事」：前端把 Triton/Helion 降到数据流无关 MLIR；规划决定逻辑 tile grid 如何落到 8×8 物理核与波次上；复用分析按「访存的仿射表达式里出现了哪些归纳变量」判定空间复用与时间复用，并按容量丢弃超 footprint 的提升选项；后端降到 TT-Metalium。硬件用自定义 `df` dialect 描述（每核 L1 约 **1.5 MB**、4 个 DRAM 通道），分层性能模型由内向外聚合，最终取 top-$k$ 候选进真机 profiling 选 top-1。

把它推到其它硬件后，「空间维」分裂成两条路线——**承认抽象可迁移、但重新发明实例化**，还是**换一个抽象层级**，以及第三条**从数据先验出发**：

- **抽象可迁移、实例化必须重想**——[[HipKittens-MLSys26]]：tile 原语与重叠模式的形式在 NVIDIA 与 AMD 上一致，但第三层（网格调度）必须按 AMD 的三条硬件事实重写：静态寄存器划分（producer wave 占着寄存器不产出，压小输出 tile）、缺少 TMA/mbarrier 一类异步硬件（只能用更小形状钺细粒度 load/compute）、矩阵指令布局不具组合性（一套 swizzle 无法通吃）。产出是 8-wave ping-pong 与 4-wave interleave 两种重叠模式，加上 chiplet 感知的网格 swizzle——朴素行主序的 BF16 GEMM 在 9216³ 上只有 **36%** 的 L2 命中率，L2 与 LLC 联合优化后比默认网格顺序高 **15%**、比朴素行主序高 **19%**。
- **抽象层级选在 wave/subgroup**——[[Wave-MLSys26]]：比 block 细（能表达子组之间的 ping-pong 分工）、比 lane 粗（不退回 lan 级地址算术）。编译器把地址整体移除：每个符号维映射到 index sequence 三元组 `(O_S, N_S, D_S)`，再用稀疏乐观数据流分析双向传播；provenance 的序 `p_mma > p_reduce > p_mem` 直接编码了「没吃到 MMA 引擎或子组内归约会掉一个数量级」这一先验——于是「每线程 4 个元素」这个向量宽度是从 `mma` 反推出来的，不是手写的。
- **把「更聪明的通用查找」换成「利用数据先验」**——[[Spira-MLSys26]]：稀疏卷积的 kernel map 必须每层重建，而体素坐标自带整数性、有界性与几何连续性。前两条让坐标可打包成单个整数（排序、比较、下采样舍入全在打包值上做），并把 K³ 次二分降为 K² 次加至多 K−1 步局部线性扫描；第三条按权重偏移的 L1 范数把偏移分成稠密与稀疏两半，逐偏移在 output-stationary 与 weight-stationary 间混合。
- **算法与线程映射要同时改**——[[SwiftGS-MLSys26]]：3D 高斯泼溅里光栅化占 **55.47%**、相交与排序占 **27.31%**，而既有加速多在粗粒度（剪枝、更紧包围盒、负载均衡）。SwiftGS 找准三条结构冗余并同时动手：先在高斯粒度排一次深度序（排序复杂度从 `O(64m)` 变为 `O(32(n + m))`，间接寻址更贵时用离线实测自动切回原序）、把 16×16 线程块的行列共享项提到两行线程上算（α 阶段指令从 12 条降到 9.625 条）、把与像素无关的项归约成逐高斯阈值提前到过滤之前。结果 1.11–1.31×（3090）、最高 **1.41×**（L40S）——**单改算法或单改映射都只能拿到部分收益**。

### 4. 硬件组合维：把「编译期特化」换成「运行期组合」

[[muShell-OSDI26]] 把微内核模型套到 FPGA：加速器 = 一组可共享硬件模块 + 硬件级 IPC。每 vFPGA 一个 **CEU**（置于静态区，PR 无法篡改），互连保持静态连接但由随流携带的 **route ID** 动态路由，改拓扑不需重编 shell；capability 定义任务之间、任务与内存缓冲之间的**数据流方向**。决策成本因此换量级：组件已就位时只需更新缓冲与 capability（每次 **2–3 µs**），而 Coyote 单次 PR 约 **58 ms**——快 4 个数量级；代价是吞吐平均低 **3.3%**（内存网关开销可忽略，`μShell_mono` 与基线差 ±1.4%），且只支持**无状态**加速器的跨应用共享。

### 5. 决策供给维：谁来写候选、谁来收敛搜索

**（演进）** 前四类都假设「候选 kernel 与候选配置已经存在」；新一批工作把这个假设本身当成优化对象，出现七个位置：

- **智能体写 kernel**：[[AccelOpt-MLSys26]] 的 planner–executor–summarizer 三体工作流把「每个 plan 只允许一步优化」写成硬约束，beam search 维护候选前沿，optimization memory 把慢/快 kernel 对蒸馏成一句话策略（正改写与负改写都收，阈值 `tpos = 1.04`、`tneg = 1.15`）。[[TritorX-MLSys26]] 把同一思路做成有限状态机（generate → linter → JIT → 测试 → 反馈），但**明确把性能排除在目标之外**，只买 ATen 覆盖率。
- **智能体剪搜索空间**：[[PROMPTS-MLSys26]] 不搜索，而是先用 Analyzer 智能体从 Xprof 的 KPI、HLO profile 与 on-device roofline 判定瓶颈类型（compute / memory / communication），再让 Proposal 智能体做 RAG 检索开方；黑盒搜索的 **165** 个有效配置因此被剪到 3 个候选，top-1 与生产配置一致的比例达 **87.5%**。
- **优化算法本身可生成**：[[LLM-AutoTuner-Synthesis-MLSys26]] 把「设计调优器」也交给 LLM，用归一化的调优曲线面积当适应度；生成的两族算法在 24 个搜索空间上的聚合分数比 Kernel Tuner 的 GA 高 **0.126**、比 SA 高 **0.282**（论文折算为平均比人设计的算法好 **72.4%**，注意这是归一化分数的相对提升，不是运行时加速比）。
- **候选必须被判定为正确**：[[FlashInfer-Bench-MLSys26]] 把「算子契约 × 负载 × 实现 × 不可变评测记录」做成四段式 Trace，并按算子类型分别定义「正确」（确定性算子逐元素、低精度用 matched-ratio `ρ = 0.95`、随机算子用总变差距离）。它最有信息量的统计是：32 次正确性错误里 **30 次是编译失败**。
- **闭环的取证链**：以上四项都依赖可复现的反馈信号，于是度量本身也成了基础设施——[[CatWild-MLSys26]] 的 Fleet Profiling 建立在 [[XPROF-MLSys26]] 这类统一主机与加速器指标、剖析开销低于 **1%** 的 sysprof 上；[[Chakra-MLSys26]] 用统一执行迹 schema 把「交模型」换成「交图」以避开 IP 顾虑；[[ML-Productivity-Goodput-MLSys26]] 把机群效率写成「调度 × 运行时 × 程序」的乘积，指出容量、占用率与占空比都不等于有用功。
- **把决策整体前移到导出期**——[[ExecuTorch-MLSys26]]：端侧部署的三类既有路线（换中间表示、重写模型、绑定厂商）都要付「实验—部署」环的代价。ExecuTorch 的判据是「实验一致性」：`torch.export` 的产物**同时**是设备上运行的二进制与可在 PyTorch 里直接跑的图（算子集合压到不足 300 个 Core ATen 原语），量化、delegate 切分与内存规划全在导出期做完，运行时只执行一段指令列表。代价是产物普遍更大（XNNPACK 尚不支持 tied embeddings 导致 embedding 表重复）。
- **智能体写的不只是 kernel**：[[VeriMoA-MLSys26]] 用质量引导的分层 MoA + 全局缓存生成 HDL，把「规格 → HDL」拆成「规格 → 高层语言 → HDL」两跳以借 C++/Python 的参数知识，Pass@1 提升 **15–30%**；[[RocketPPA-MLSys26]] 则把 RTL 的 PPA 估计换成「条件化 LLM + MoE 回归头」，一个模型覆盖多个工艺节点与优化目标（`pass@10%` 在 area 上 71.6%，比 MetRex 高 13.6 点），单设计 **0.12 s** 对完整 Yosys+OpenSTA 的 **680 s**。两者的共同含义是：**代价模型与设计动作都开始由模型承担，而不是由解析公式承担**。

### 6. 数值格式维：精度分配进入编译决策

**（演进）** 精度过去被当成 kernel 之后的后处理；新证据把它变成编译期的一等决策，且六个切入点的层次完全不同：

- **先造归属地，再谈搜索**：[[ApproxMLIR-MLSys26]] 的 `approx` 方言只暴露四类 op（`approx.knob` / `decision_tree` / `transform` / `try`），管理（何时、如何近似）与实现（具体 rewrite）解耦，于是自动调优器只需理解方言，无需理解 `scf.for`、`stablehlo.dot`；副作用是这些操作作为显式 op 会一直活到被主动 lowering，不会被 tiling、bufferization 这类标准 pass **静默丢弃**。
- **位宽分配是全局组合问题**：[[MixLLM-MLSys26]] 观察到高显著权值沿**输出通道**成簇，于是把混合精度结构化为「10% 通道 8-bit + 90% 4-bit」，用全局 loss 影响排序（保留一阶项，与 OBD/GPTQ/SpQR 不同）；激活维持 8-bit 的理由是计算强度——`B_weight` 从 8 降到 4 使 `I` 提升 **80%**，而 `B_act` 从 8 降到 4 只提升 **5.88%**。
- **块缩放因子的分辨率是已付费未使用的自由度**：[[ScaleSearch-MLSys26]] 在 E4M3 位模式上做整数偏移搜索（范围压到 `[-2, +6]`），NVFP4 上块内 MSE 降 **27%**、MXFP4 只降 **8%**（后者缩放是纯幂次 UE7M0，相邻可表示值太稀疏）。
- **低比特的精度由少数通道决定**：[[Kitty-MLSys26]] 把 2-bit KV 的问题从「整体降到几位」改成「给哪些通道 4 bit」，并把混合精度页拆成两个统一 2-bit 张量（`Tensor_2bits` / `Tensor_High 2bits` / `Boost_IDX`），使页加载与反量化路径保持统一而不出现散读。
- **训练侧的对应物**：[[CAGE-MLSys26]] 把 STE 解释成误差反馈，用 Pareto 条件 `∇f(x*) = λ·(Q(x*) − x*)` 给更新加一项朝量化格点收拢的修正；最硬的数字是 **W3A3 的 CAGE 优于 W4A4 的 QuEST**。
- **数值语义本身要先被逆向出来**——[[Hawkeye-MLSys26]]：可验证 ML 需要确定性，而 GPU 上的浮点不满足（同一个 FP16 点积在 L40S 上得 0、在 A100 上得 0.0020）。Hawkeye 不改硬件也不要求服务方配合，只用五类定向测试（中性子群、内部精度、舍入模式、规范化阶段、次正规行为）把 16×16 的 `mma` 语义拆开：Ampere FP16 是「C 加前 8 个乘积」的两级金字塔、对齐与写回都是**朝零截断**、乘积以原始尾数进累加器（不预先规范化）；Hopper 则是单级加、内部尾数从 24 位变 25 位。产物是一个可在 CPU 上重放的模拟器——**100,000** 组随机 16×16 矩阵乘上 100% 比特一致，代价是 4096×4096 单次复算 40.6–52.5 秒。它给出的判据很硬：**任何「精度可忽略」的断言都必须先有这套逆向模型**。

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
| [[Event-Tensor-MLSys26\|ETC]] | Event Tensor 下降、形状采样、每 SM 执行队列 | 设备端调度器 push/pop 就绪任务 | 编译期抽象 + 运行期调度器（二选一） | TP=8 单节点、前馈 DAG | 融合 kernel **1.40×**；MoE **1.23×**；预热 35 s vs 123 s / 583 s |
| [[DynaFlow-MLSys26\|DynaFlow]] | 图切分点 + 子图级 CUDA 图捕获 | 用户写 `schedule()`，运行时按 batch size 选融合 kernel | **运行期可编程**（策略即代码） | 目标框架需支持 torch.compile | 最高 **1.29×**；关图掉到 0.96×，静态阈值回到 1.00× |
| [[CatWild-MLSys26\|CatWild]] | 离线搜索 graph flag 与 op tile，指纹入库 | 编译时按指纹查表命中 | **离线全实测 + 单芯片预测器（约 5% 误差）** | XLA/TPU 机群，配置随编译器版本漂移 | flag 5–15%、tile 10–25%；**80%** 节省来自 graph 级 |
| [[AccelOpt-MLSys26\|AccelOpt]] | 智能体逐轮改写 NKI kernel | optimization memory 注入后续轮次 | **LLM + beam search + 实测** | Trainium 的 NKI 与 NKIBench 峰值模型 | 峰值占比 49%→**61%**（Trn1）、45%→**59%**（Trn2） |
| [[TritorX-MLSys26\|TritorX]] | 不做性能决策，只做覆盖 | FSM 逐轮拿 linter/JIT/测试反馈 | **工具链反馈而非文档** | Triton MTIA 方言、200 台真实设备 | 481 个算子 = **84.7%**；单次配置仅 55.3% |
| [[ApproxMLIR-MLSys26\|ApproxMLIR]] | `approx.knob` 配置数组（OpenTuner 搜索） | `decision_tree` 按运行时状态函数分支 | **离线调优 + 运行期分支** | MLIR，后端 LLVM 与 IREE | 相对精确版最高 **3.04×**（3% QoS 档） |
| [[Wave-MLSys26\|Wave]] | 映射约束 + 符号形状，寻址在 lowering 期推导 | 无 | **符号数据流分析**（index sequence） | wave/subgroup 级抽象、AMD CDNA | attention 调和平均比 Triton 快 **37.8%** |
| [[HipKittens-MLSys26\|HK]] | 开发者手工 pinning 寄存器与选 swizzle | 无 | **人工**（抽象迁移，算法重写） | MI325X/MI355X 的 XCD 与 LDS 约束 | GEMM 比 Triton 快 **1.3–3.0×**；GQA 反向比 AITER 快 **1.8×** |

### 主轴：编译期搜索 vs 运行期自适应

1. **决策时机的成本结构完全不同**。编译期是「一次性时间换运行期零开销」：[[Soi-WarpSpecialization-OSDI26]] 每 kernel 数十秒到几分钟（「快不是目标」），[[VTC-OSDI26]] 每配置 profiling **< 10 秒**、端到端 **< 10 分钟**，[[GraCE-OSDI26]] 编译时间平均 **2.21×**（最差 506 s），[[ADAngel-OSDI26]] 则约 **5.7 小时/模型/芯片**（见 [[Quantization]]）。运行期是「每次执行的常驻税」：[[MPK-OSDI26]] 的 kernel 内调度占 **0.28%**，[[ECHO-OSDI26]] 的图内元数据管理合计 **1.15 ms = 全层解码延迟的 0.28%**，[[muShell-OSDI26]] 用 **3.3%** 吞吐换可组合性。真正的差别在**复用半径**：编译期成本的乘积项是「模型 × 硬件 × shape bucket × 算子数」，而把决策搬进 kernel（MPK/ECHO）或搬进运行期组合（μShell）后这项乘积直接消失。原有五篇编译期方案都没有报告该乘积的实测；新一批证据首次把它算出来：[[CatWild-MLSys26]] 每日只给「数千个 graph + 数万个 op」**12 小时**调优预算，覆盖约占每日 TPU 训练 chip-time **70%** 的负载，另有约 **10%** 长尾因收益不抵成本主动放弃、约 **20%** 用户 opt-out——**乘积第一次变成「覆盖 / 放弃 / opt-out」的资源分配比例**。[[PROMPTS-MLSys26]] 给出另一侧的规模：单个 case 就有 **165** 个有效配置，而工业黑盒搜索单次需 5 分钟到数小时。

2. **仲裁者从启发式走向求解器与实测，但「保证等级」差别巨大**：纯求解（Soi，带最优性保证，前提是成本模型与约束集合正确）→ 解析模型 + top-$k$ 实测（TileLoom，模型几何平均误差 **17%**、top-1 比 top-5 低 **7%**，必须真机兜底）→ 全实测穷举（VTC 的 profiling 边权、GraCE 的 SCG 三态、Syncopate 的配置枚举、ADAngel 的 Oracle Policy Map）→ 运行期实测（MPK 按事件激活派发、ECHO 用 EMA 预测阈值）。越往右越不依赖模型，但越难跨硬件迁移（GraCE 的 SCG 必须在**目标硬件**上剖析，TileLoom 要先用微基准反推 `df` 参数）。**演进**：编译器不再靠人肉启发式，但没有一篇把「profile 结果的可迁移性」当作一等问题。新一批证据把这一点补了一半：[[CatWild-MLSys26]] 用**单芯片投影**预测多芯片性能（误差约 **5%**，作者明确要求落在 run-to-run 波动与配置收益之间），并用 Configurations Validator 在编译更新后重跑每个配置；[[LLM-AutoTuner-Synthesis-MLSys26]] 把仲裁者本身交给 LLM 生成；[[AccelOpt-MLSys26]] 用 optimization memory 把历史实测蒸馏成策略。**但同一批证据也给出了负结果**：[[AccelOpt-MLSys26]] 把候选多样性压到 `B = 1` 时，带记忆（1.204×）反而低于不带记忆（1.229×）——记忆只有在候选足够多样时才是正资产。另一条边界同样是负的：[[TritorX-MLSys26]] 的「通过全部 OpInfo 测试」代替了性能指标，即仲裁目标可以完全不是速度。

3. **「最优」是用表达能力换来的**。Soi 只支持单层嵌套、无控制流的循环；TileLoom 要求访存仿射化（稀疏注意力、动态路由 MoE 会破坏前提）；VTC 需要 18 个搬运算子的手写映射规则（Gather 这类 data-dependent 索引被结构性排除）；Syncopate 固定 shape bucket。**冲突**：Soi 的「最优性保证」与 TileLoom 的「17% 模型误差」是同一目标的两种极端，而 Soi 的保证只在其约束集合内成立——重现 FA3/FA4 被当作正确性证据，但专家策略只是当时工具链下的工程最优，存在循环论证风险；其 Blackwell 反向实验还需人工收窄寄存器预算才得到最终数字。新一批证据把这条张力换到硬件生态上重述：[[HipKittens-MLSys26]] 的结论是**抽象可迁移、实例化必须重想**——tile 原语与重叠模式的形式不变，但第三层（网格调度）必须按 AMD 的 chiplet 布局与静态寄存器划分重写；[[Wave-MLSys26]] 则主张抽象层级本身要改（选在 wave/subgroup 而非 block），因为矩阵核心的访问粒度就是一个 wave；[[TritorX-MLSys26]] 给出最极端的交易：明确放弃性能，只买 ATen 覆盖率（481 个算子 = **84.7%**）。

### 显式冲突与反转

- **MPK 与 GraCE 是同一收益池的两条互斥路线**。MPK 用单个持久 mega-kernel **取代** kernel 边界（因而也取代 CUDA Graph），GraCE 则**修好** CUDA Graph。二者收益都随「每 kernel 计算量变小、硬件变快」放大：MPK 在小模型与新 GPU 上收益最大，GraCE 在 H100 上平均 29%、A6000 上只剩 18%。**印证**来自同批次外部证据：[[ECHO-OSDI26]] 实测 CUDA Graph 对 DeepSeek-V3.1（dense）**1.2×**、V3.2（稀疏）**1.5×** 吞吐——正是 GraCE 的动机区间；但 ECHO 同时必须自建 graph-friendly allocator（alloc+free **12 µs → 6–8 µs**），说明 CG 的瓶颈已从「捕获资格」转向「图内可变长管理」，而这恰是 PI 不覆盖的一类。可惜 GraCE 的 25 个负载**完全没有** LLM 服务栈，两条路线的可比性被切断。
- **「编译期优化必然有益」被自己的负结果反驳**。[[VTC-OSDI26]] 在 H100 + vLLM 上只得到端到端 **1.011×**，强行施加反而 **−8%**——vLLM 的 cuBLAS MatMul 快于 VTC 的 Triton kernel；[[TileLoom-OSDI26]] 在 GEMM 上只有 **0.95×**（TTNN 已达峰值约 70%）。编译器优化是**乘数**而非加数，上限由底座 kernel 质量决定；这也解释了为何 [[Soi-WarpSpecialization-OSDI26]] 最终要把 Twill 流水线**手译成 CUDA C++**（Triton 在内存分配、布局转换、同步插入上做了错误决定）——「编译器取代人肉」仍留着一块人工 lowering 的缺口。
- **两种「语义保持」的证据等级**。VTC 的等价性是定义使然（只改 I/O，不改计算），因此「零精度损失」是构造性结论；Syncopate 声称「preserves the original numerical semantics」，但换后端就换了归约顺序（网内 NVSHARP 归约 vs 本地归约、ring 分片累加 vs 单次归约），论文没有逐位或误差界验证。二者都叫「语义保持」，可核查性却差一个量级。
- **muShell 是一条方向相反的曲线**。GPU 侧的共识是把决策**搬到编译期**（穷举、求解、profile），FPGA 侧却把组合决策**搬到运行期**并主动付 3.3% 吞吐。原因在重配置成本：GPU 换调度不需要硬件动作，FPGA 换逻辑要付 58 ms 的 PR，编译期特化因此被迫变粗。可迁移的判据是——**决策时机取决于「特化收益」与「改主意的基础设施成本」之比**，而非抽象意义上的「静态更好/动态更好」。
- **「关掉静态图就变慢」与「开启动态图就变快」都不成立**。[[DynaFlow-MLSys26]] 的消融把两者同时钉死：关掉 CUDA graph 从 **1.14×** 掉到 **0.96×**（图捕获是必需的），但把动态调度换成静态切批阈值又回到 **1.00×**（动态性也是必需的）；同一系统在轻负载下若不做运行时判断，朴素切批会让吞吐跌到 **0.56× 与 0.35×**。[[LAPS-MLSys26]] 则给出反方向的证据：预填阶段只开 CUDA Graph 有时**反而降低吞吐**，因为图资格检查与启动开销不可忽略——图化的收益取决于批形状分布是否被分离得足够集中。
- **「融合必然加速」再获两个反证**。[[DynaFlow-MLSys26]] 把 Triton-distributed 的融合 GEMM+AllReduce 接进 vLLM，性能**下降最多 20%**，profile 显示融合 kernel 自身延迟是分开执行的 **1.6×**；[[Flashlight-MLSys26]] 在 `block_mask` 类变体上 kernel 执行**始终慢于** FlexAttention（对手跳过整块被 mask 的计算），它赢的是省掉建 mask 的时间。
- **「动态优于静态」被自己的消融打折**。[[Event-Tensor-MLSys26]] 的动态调度在 MoE 上 batch 1024 时只比静态高 **4.0%**，且在 dense TP=4 上因「往远端队列推任务」开销变大而明显变差，必须退回静态调度——抽象号称 unified，实际收益集中单卡 MoE 层。
- **精度论证与性能论证仍不在同一个闭环里**。[[ScaleSearch-MLSys26]] 的精度侧跑 PyTorch 模拟量化、吞吐侧跑真实的 SageAttention3 内核；[[ApproxMLIR-MLSys26]] 的编译开销（ML kernel 平均 **120 秒**、复合系统调优预算 **12 小时**）与泛化差距（调优集与评测集之间加速比分差 3.7%–19.5%）都只在自家测试床上给出。这与 VTC/Syncopate 的「语义保持」证据等级问题同构。

---

## 开放问题与批判

1. **动态形状从「共同盲区」缩到「多卡与未见形状」**。原有方案都只对编译期那组配置有效：MPK 按 batch size 的 2 的幂预生成多个 tGraph（落两档之间时要么浪费要么重编译，未报重编译次数与时延）；Syncopate 专门化到固定 shape bucket；Soi 只处理单层循环；VTC 未讨论形状变化是否触发重编译；GraCE 的 SCG 决策只对编译期那组配置有效；MPK 明确把在线、突发、混合 prefill/decode 的请求流排除在评测之外（offline batched、prompt 固定 64 token、最大 batch 16）。[[Event-Tensor-MLSys26]] 是第一个正面回应的：符号形状的 Event Tensor 图是**模板**，运行时用具体形状实例化，产物是一张形状通用的 megakernel。但边界依旧：静态调度路径对未见形状的做法是「采样一组代表形状 + 复用下一个更大的队列」，论文未量化该惩罚；数据相关动态在静态路径上退化为全局屏障；动态调度器是全局内存里一个集中式队列，作者自认大规模下可能争用。**盲区因此收缩到「多卡 + 未见形状 + 带环图」**。
2. **编译期成本的乘积债务与时效性**。一次 profile 绑定特定驱动、固件、频点与散热状态；GraCE 观察到 PI 的 D2D→H2D 交易在小对象上会反转，Soi 的 $U=300$ 是没有敏感性分析的魔法数。[[CatWild-MLSys26]] 是把「失效检测」当一等问题处理的少数例子（90 天样本里每日配置命中中 **20–60%** 命中的是被 validator 改写指纹的配置，摄入到部署延迟 1–3 周到 2–3 天不等），但它的手段是**周期性重跑**而不是置信区间。真正的开放问题仍是「代价模型的置信区间 + 失效检测」。
3. **正确性论证普遍弱于性能论证**。tGraph 的事件融合/规范化只有功能性验证，没有等价性证明或竞争检测；VTC 的「部分连续」判据依赖 coalescing 的经验阈值；μShell 的 capability 失败路径没有恶意模块的对抗实验；MPK 的寄存器用量被固定为所有 task 类型的最大值（共享内存可分页、SM 可复用，只有寄存器没被池化）。新一批证据第一次把「正确」写成**可执行判据**（[[FlashInfer-Bench-MLSys26]] 的 matched-ratio 与总变差距离、[[TritorX-MLSys26]] 的「通过全部相关 OpInfo 测试」），但两者都仍是测试而非证明，且 [[TritorX-MLSys26]] 的覆盖率随配置波动极大（单次 CWM 配置 55.3%，多次集成 84.7%）。
4. **运行期自适应与上层调度目标冲突**。MPK 把 page 分配与请求调度搬进 GPU 后，失去了多模型共享、跨副本路由与全局公平性；ECHO 的 graph 化放大了 DP worker 的负载不均；SPEX 的推测预算要与集群吞吐协商（见 [[Speculative-Execution]]）。[[DynaFlow-MLSys26]] 给出一条反面经验：把调度写成可编程子图原语后，控制流复杂度被封在执行引擎里，用户的策略不必自己维护依赖（6 种设备内并行策略平均只需 **11** 行切分规则 + **31** 行调度逻辑）；但代价是接入被压到「框架本来就支持 `torch.compile`」这一前提上。编译器与集群调度器之间的接口仍无人定义。
5. **值得单独成页的主题**：mega-kernel / persistent kernel 谱系（Event Tensor、FlashDMoE、TileRT 等手写融合）、tile 级 DSL 与空间数据流加速器生态（Triton / TileLang / Helion / Wave / HipKittens 的抽象层级之争）、「智能体编译器」一支（AccelOpt / TritorX / FlashInfer-Bench / PROMPTS 与它们的评测口径差异），以及「编译期搜索的经济学」（复用半径与乘积债务）。[[CUDA-Graph]] 已有独立概念页，[[Compute-IO-Overlap]] 覆盖了重叠的另一半（I/O 而非通信），[[Quantization]] 与 [[Sparse-Attention]] 则分别接住了数值格式与跳块判据两条支线。
