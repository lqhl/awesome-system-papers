---
type: paper
title: MPK：把多卡张量程序自动编译成单个 mega-kernel 的编译器与运行时
full_title: "MPK: A Compiler and Runtime for Mega-Kernelizing Tensor Programs"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-cheng.pdf]]"
source_md: "[[osdi26-cheng.md]]"
tags: [ml-compiler, mega-kernel, persistent-kernel, sm-level-graph, llm-serving]
updated: 2026-11-30
---

# MPK：把多卡张量程序自动编译成单个 mega-kernel 的编译器与运行时

> **原题**：MPK: A Compiler and Runtime for Mega-Kernelizing Tensor Programs

## 核心问题与洞察

当前 ML 系统按「一算子一 kernel」执行。作者指出这一模型有三条硬伤（§1）：(i) 同一 stream 上相邻 kernel 之间的**隐式 kernel barrier** 禁止跨算子软件流水线（NVIDIA 的 PDL 可以部分重叠，但要求大幅改写 kernel 控制流）；(ii) 依赖只在算子粒度上表达，导致 MatMul 后的 AllGather 必须等整个 MatMul 完成，尽管 AllGather 每个 thread block 只依赖一个 MatMul block 的输出（图 3a）；(iii) 每次推理迭代要发射数百到数千个 kernel，只能靠 CUDA Graph 摊销，而 CUDA Graph 基本静态、对控制流/shape/依赖变化不友好。

把整个推理融合成**单个持久 kernel**（mega-kernel）能同时解决这三点，但已有 mega-kernel 都是手工打造的（FlashDMoE、Spector 等人为 LLaMA-1B 手写），PyTorch/Triton/TVM 都不支持端到端生成，且生态碎片化（NCCL/NVSHMEM 做通信、FlashInfer/FlashAttention 做注意力、CUDA/Triton 写自定义算子）。

**核心洞察**：把计算与跨卡通信的表示**从「整卡粒度」下推到「单个 SM 粒度」**。MPK 提出 **tGraph**：节点是跑在单个 SM 上的 task、或做同步的 event，边是细粒度依赖。这直接暴露了 kernel-per-operator 模型拿不到的并行度——因为 AllReduce 是逐元素操作，它的每个 task 只依赖一个对应 MatMul task，插入 task 级 event 就能让计算密集与通信密集的 task 并行（图 4）。相比之下，图 4c 那种「用算子级 event」的 tGraph 等价于传统 kernel barrier，是次优的。

## 核心设计

### 1. tGraph 与编译器（§3–§4，图 5）
tGraph 中 task（蓝/橙矩形）与 event（绿圆圈）交替：task 只向触发 event 出边、只从依赖 event 入边；event 收齐所有触发即激活。编译流程四步：

- **算子分解**：按输出张量划分，每个 task 计算输出中不相交的子集（MatMul 可沿行、列双向切块）。划分策略的选择目标是**最小化 device memory → shared memory 的数据加载量**（因为全局访存远贵于片上访问与计算），默认生成与 SM 数成正比的任务数以保持负载均衡，并提供自定义并行度接口。
- **依赖分析**：对共享张量的两个算子枚举任务对，当且仅当 $t_1$ 产出的区域与 $t_2$ 消费的区域重叠时插入 event $e$ 与两条边 $(t_1,e),(e,t_2)$——即精确到分块的数据依赖。
- **Event 融合**：两种互补形式——**后继集融合**（`OutTasks` 相同则合并，定义 4.1）与**前驱集融合**（`InTasks` 相同则合并，定义 4.2）。
- **规范化 + 线性化**：为避免给每个 task 预留「最大 event 数」的变长表，规范化通过插入空 task/event 把每个 task 的 fan-in/fan-out event 数压到至多 1（图 6）；线性化用 BFS（算法 1）让同一 event 触发的 task 在最终任务序中**连续**，于是 event 的后继只需存「首/末索引」两个整数。每 task 只存 1 个依赖 event 索引 + 1 个触发 event 索引，每 event 只存激活所需计数与首末 task 索引。
- **Task 实现生成（§4.2）**：不用 kernel 级而是**thread-block 级**超优化——每个计算 task 关联一个 PyTorch 参考实现，交给 Mirage 超优化器搜出优化后的 thread-block 图，再由 Mirage 编译器生成 CUDA（含软件流水、寄存器复用、布局优化以减少 shared memory bank conflict）。

### 2. Kernel 内并行运行时（§5）
一个 mega-kernel 内把 SM 划分为 **worker**（每 SM 一个，持有独立任务队列，循环出队执行并在完成时通知触发 event）与 **scheduler**（warp 粒度，每 SM 4 个 scheduler warp、全局 16 个，各自维护 event 队列并轮询新激活的 event）。角色在启动时固定，与物理 SM 数匹配，kernel 内不做角色切换。事件队列与任务队列用 device memory 里的环形缓冲，入队/出队只靠 `atomicAdd`，且**完全去中心化调度**（各 scheduler 用本地状态派发，无全局协调）。

**JIT/AOT 混合发射（§5.2，图 8）**：JIT 在依赖 event 激活后才派发，能吸收负载不均（注意力的时长随序列长度变化），但需要 worker→scheduler→worker 两次同步；AOT 预先把 task 入队到指定 worker，只等 event 激活，只需一次同步。编译期为每个算子按「执行时长是否数据相关」打 JIT/AOT 标签：数据相关者及其下游保持 JIT，直到遇到**全局 barrier**（必须由全部上游 task 触发的事件）为止——该 barrier 会清掉累计的失衡，其后恢复 AOT。worker 维护两条队列并优先执行 JIT；AOT task 按 round-robin 预分配以均衡负载。

**运行时优化（§5.3）**：(i) **分页 shared memory**——把 shared memory 切成固定页（实测页大小 32 KB），task 按需申请/释放且释放后不得再申请（单调使用），从而允许下一个 task 与当前 task 的尾部重叠；(ii) **跨 task 软件流水**——task 拆成 pre-loading 与 compute 两阶段，当 $T_1$ 已完成自身全部数据传输且空闲页足够时，把 $T_2$ 的预取与 $T_1$ 的计算重叠；(iii) **任务描述预取**——每个 task 描述 352 字节，提前取到 shared memory 以隐藏 device memory 延迟。

### 3. 面向 LLM 服务的适配（§6.1，§6.4）
MPK 实现为 **PyTorch 编译后端**（`torch.compile(backend=MPK)`），约 44K 行 C++ + 42K 行 CUDA + 10K 行 Python；通信用 NVSHMEM 的 `nvshmem_signal_wait_until` 表示成异步 task。为支持动态负载，它把 continuous batching 与 paged attention 搬进 mega-kernel：在 tGraph 的 start event 上用一个 task 完成「移除已完成请求、接纳新请求、更新 KV-cache 元数据」，并按 batch size（2 的幂）**预生成多个 tGraph** 供运行时选择。MoE 上做两件事：**混合负载均衡器**（编译期按专家切 task，运行时用 topk-softmax 产出的 meta-tensor 动态细分工作量，避免纯静态分区的失衡与纯动态 Grouped-GEMM 的细粒度同步开销）与**融合 gather–GEMM**（把 TMA 需要的 token gather 变成 GEMM 数据加载阶段的异步 token 级拷贝，省掉独立 gather kernel——该步骤在 SGLang 上占 MoE 执行时间最多 **11%**）。

## 关键证据

评测覆盖 5 个 LLM（含 dense 与 MoE，跨多个规模）、三代 NVIDIA GPU（A100/H100/B200），配置为 4 个 SM 作 scheduler、页大小 32 KB（A100/H100/B200 每 SM 分别 5/7/7 页）；对照组为 SGLang 与 vLLM（均用 FlashInfer/FlashAttention + cuBLAS/CUTLASS，并启用 paged attention 与 continuous batching）（§6.1–§6.2）。

- **单 batch 端到端（图 9）**：跨全部模型与硬件，服务吞吐提升 **1.0–1.7×**，且**小模型与新一代 GPU 上收益最大**——因为每 token 计算量越小、硬件越快，三种开销（kernel 切换、kernel 边界造成的流水气泡、CPU 侧 page 分配与请求调度带来的 host–device 同步）占比越高。
- **接近硬件下界**：Qwen3-8B 在 A100 上把每 token 解码延迟从 vLLM/SGLang 的 **14.5 ms** 降到 **12.5 ms**，而按「16 GB 参数 / 1.6 TB/s 带宽」估算的硬件下界约 **10 ms**。此外相对原生 PyTorch（手写 kernel + CUDA Graph + torch.compile）快 **10× 以上**。
- **多卡（图 11，H100 DGX，Qwen3-1.7B，Megatron 式张量并行）**：相对 PyTorch 最高 **10×**，相对 SGLang/vLLM 在扩展到 8 卡时 **1.1–1.4×**。AllReduce 被编译成 NVSHMEM 数据传输 task + 本地归约 task，同步集合通信变成可调度的异步 task。
- **消融（图 12，图 13，§6.6）**：跨 task 流水使 Qwen3-8B 最后一层线性层快 **1.2–1.3×**（甚至快于 cuBLAS 编译出的 kernel）；细粒度算通重叠使每迭代延迟降 **1.1×**。kernel 发射方面，Qwen3-8B 每 token 需 **293 次**发射，eager 下 3.8 µs/次共 **1.1 ms**，CUDA Graph 下 0.8 µs/次共 **0.2 ms**；MPK 的 kernel 内调度器只占总运行时的 **0.28%**。
- **编译期统计（表 2，B200）**：每个算子平均被切成 **32–47** 个 task，Qwen3-8B 的 **293** 个算子分解成 **13,867** 个 task；event 融合把 **69,000–162,000** 条生产者—消费者 task 对依赖压缩到 **1,142–2,366** 个 event（**37–118×** 削减，MoE 因多对多路由依赖收益最大）；线性化把后继编码从 110,932 B 降到 18,928 B（**4.4–5.9×**，MoE 达 **15.0×**）。规范化在三个被测 tGraph 上「几乎无变化」，因为 LLM 前向是「深而非宽」的结构。
- **MoE（图 10，Qwen3-30B-A3B，B200）**：混合负载均衡在所有 batch size 下均优于纯静态分区；融合 gather–GEMM 相对 SGLang 一致加速。

## 隐含假设与批判性分析

1. **评测刻意排除了真实到达模式**：作者明确「为控制请求到达变异性，所有实验都在 offline batched-inference 下进行」，prompt 固定 **64** token、每请求生成 **1024** token、最大 batch 仅 **16**（§6.2）。这排除了并发不足导致的 stall，却也绕开了 mega-kernel 最危险的场景：**在线、突发、混合 prefill/decode** 的请求流。持久 kernel 与在线服务结合时，空闲 SM 无法被其他模型使用、请求优先级与抢占难实现，这些在 offline 设定下不会暴露。
2. **「把调度搬进 GPU」的收益与代价是一体两面**：MPK 相对 vLLM/SGLang 的一项核心优势是把 page 分配与请求调度从 CPU 移进 mega-kernel，从而消除 host–device 同步（§6.3）。但这也意味着调度器失去了 CPU 侧的灵活性（多模型共享、跨副本路由、基于全局队列的公平性），且由于按 batch size 2 的幂**预生成多个 tGraph**，形状覆盖是离散的——批大小或序列长度落在两档之间时要么浪费要么重编译，论文未报告重编译次数与时延。
3. **收益随模型变大而衰减，1.0× 的情形被轻描淡写**：论文给出的是「1.0–1.7×」区间，且作者自陈收益最显著的是「小模型 + 新硬件」。这符合机理——每 token 计算量越大，被消除的发射/气泡开销占比越低——但也意味着对当下最贵的超大 dense 模型，MPK 的边际价值有限；这与论文摘要中「显著优于 kernel-per-operator 系统」的表述存在张力。
4. **register 压力是唯一未被池化的资源**：作者在 §7 承认，SM/task 是时间复用的、shared memory 是分页按需的，但**每线程寄存器用量被固定为所有 task 类型中的最大值**。当一个 mega-kernel 里既有重寄存器的大 MatMul task 又有轻量的 pointwise task 时，后者会被迫使用前者设定的 occupancy，这是一个未被量化的隐性代价（尤其在被消除的 kernel 边界本来允许不同 occupancy 的情形）。
5. **正确性依赖事件计数与信号量，缺乏形式化保证**：事件激活靠计数（`e.counts`）与 device memory 信号量协调；去中心化调度下任何计数语义错误都会表现为偶发数据竞争。论文只做功能与性能验证，没有对融合/规范化等 tGraph 变换给出等价性证明或竞争检测。
6. **task 实现是单块最优而非跨 task 联合最优**：CUDA 实现由 Mirage 在 thread-block 级搜索得到（§4.2），但 tile 形状与数据布局在 task 之间的匹配（前一个 task 的写出布局是否让后一个 task 的 TMA 加载更高效）没有联合搜索——这正是 [[VTC-OSDI26]] 处理的那类问题。

## 关联脉络

- **mega-kernel / persistent kernel 谱系**：FlashDMoE（手工融合 MoE 与跨卡通信）、Spector 等人的 LLaMA-1B 低延迟 mega-kernel 是手工路线的代表；TileRT 同样把算子拆成 tile 级 task 在单个持久 kernel 内执行，被作者视为对同一核心想法的独立验证。与 [[Syncopate-OSDI26]]（chunk 级算通重叠）的关系是：后者在既有 kernel 结构内做 chunk 化重叠，MPK 则直接消灭 kernel 边界。
- **CUDA Graph 与执行模型**：tGraph 与 [[CUDA-Graph]] 结构相似但粒度低一层（SM task + 子 kernel event），这正是 [[GraCE-OSDI26]] 试图用编译手段给 CUDA Graph 补齐的动态性/表达力问题的另一条解法——GraCE 扩展 CUDA Graph，MPK 绕开它。
- **编译器与 kernel 生成**：Halide 的算法/调度分离、TVM/Ansor/Triton、TASO/Mirage 超优化构成 MPK 的生成基础；MPK 的创新在于把「融合的边界」从算子组推到整模型。与 [[VTC-OSDI26]] 互补：VTC 在 kernel 边界存在的前提下把中间张量变成映射，MPK 则尽量取消这些边界；与 [[Triton]]、[[LLVM]] 生态的关系是「消费」而非「替代」。
- **算通重叠与服务系统**：DeepEP（EP all-to-all kernel）、Triton-Distributed、TokenWeave、FlashOverlap、ParallelKittens 都在 kernel 或集合算子粒度实现重叠；MPK 让重叠从全局 task 调度中**涌现**，因而对 TP 集合通信与 EP all-to-all 一视同仁。对服务侧，[[SGLang]]、[[vLLM]]、[[TensorRT-LLM]] 是被直接对标的基线，而 [[Disaggregated-Serving]]、[[Chunked-Prefill]] 这类以 CPU 侧调度为核心的机制，恰是 MPK 把调度搬进 GPU 后需要重新回答的问题。
