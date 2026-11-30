---
type: paper
title: SptcAttn：利用 Sparse Tensor Core 加速对角条纹长上下文稀疏注意力
full_title: "SptcAttn: Accelerating Long-Context Attention with Diagonal Stripes using Sparse Tensor Core"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857028.pdf]]"
source_md: "[[3828523.3857028.md]]"
tags: [sparse-attention, long-context, sparse-tensor-core, llm-serving, gpu-kernel]
updated: 2026-11-29
---

# SptcAttn：利用 Sparse Tensor Core 加速对角条纹长上下文稀疏注意力

> **原题**：SptcAttn: Accelerating Long-Context Attention with Diagonal Stripes using Sparse Tensor Core

## 核心问题与洞察

随着长上下文 LLM 推理扩展至 128K–1M+ tokens，复杂度为 $O(N^2)$ 的注意力计算成为绝对瓶颈（在 64K、128K、512K 上下文下分别占执行时间的 65.9%、78.9% 与 93.7%）。以 MInference、FlexPrefill 为代表的长上下文稀疏注意力系统利用注意力矩阵中天然涌现的规则几何模式（如对角条纹 / Vertical-Slash、Sliding-Window 等），在 GPU 上以固定大小的块（block tile）为单位跳过非重要区域，只计算与稀疏模式相交的块。

然而，这种执行方式存在明显的**粒度失配（granularity mismatch）**（§1、图 1）：稀疏模式是在元素（entry）级别定义的，但 GPU 核函数在块（$T \times T$）级别调度。与对角条纹部分重叠的块仍被当作稠密块完整计算，导致块内通常有约一半甚至更多的计算是冗余的。

**核心洞察**：被选中的边缘块内，重要元素并不是随机散布的，而是继承了对角条纹的几何形态，形成了规则的**局部带状矩阵（local band matrix）**。另一方面，NVIDIA 自 Ampere 架构起提供的 **Sparse Tensor Core（SpTC）** 可通过 PTX 指令 `mma.sp` 对满足 2:4（FP16/BF16，每 4 个连续元素保留 2 个）或 1:2（TF32）结构化稀疏的左操作数实现最高 2 倍 MAC 吞吐加速（§2.3、图 3）。如果能将局部带状块**无损地**映射为 2:4 稀疏格式并融入 FlashAttention 融合流水线，就能在不丢弃任何被选分数、不引入额外精度损失的前提下消除块内冗余计算。

实现这一思路需克服两大挑战（§2.4）：
1. **格式失配**：对角带状矩阵在几何上连续，但不符合 SpTC 要求的 2:4 局部稀疏布局；若直接剪枝强制满足 2:4，则会破坏原始稀疏模式并引入精度损失。
2. **核函数融合约束**：FlashAttention 的高性能依赖中间分数与概率矩阵在寄存器中流式完成（不写回 HBM 或共享内存），任何格式重排、$V$ 矩阵对应置换以及 2:4 元数据生成都必须避免线程间寄存器交换、额外访存与 warp 分支发散。

## 核心设计

SptcAttn 由三个协同机制组成（§3），将动态或静态对角条纹转化为 SpTC 可执行的融合 FlashAttention 流水线：

### 1. 确定性列置换（Deterministic Column Permutation，§3.1）
- **带状块构建**：对于带宽为 $B$ 的对角条纹，将其放入包含 $2B$ 列的块中（实现中对齐 Tensor Core 粒度取 $B \times 2B$，块对选择中为 $T \times 2T$），使每行恰有 $B$ 个有效元素与 $B$ 个块切分引入的冗余元素，天然满足 50% 稀疏度。
- **静态列交换规则**：利用带状偏移随行可预测移动的几何特性，按式 (2) 交换列：
  $$C_i \leftrightarrow C_{i+B-1}, \quad \forall i \le B, \; i \equiv 0 \pmod{2}$$
- **无损与跨精度兼容**：置换后每对相邻列在每行中恰好包含 1 个选中元素，形成 **1:2 结构化稀疏**。由于 $1:2 \subset 2:4$，该布局同时满足 TF32（1:2）和 FP16/BF16（2:4）的 SpTC 硬件要求，且完全静态、与模型权重及用户输入无关、不丢弃任何选中分数（图 4）。

### 2. 块对选择策略（Block Pair Selection，§3.2）
真实的稀疏注意力条纹宽度不一且位置动态，无法直接对齐 $T \times 2T$ 稀疏对。SptcAttn 针对三类边界情况（图 5）设计了在线转换流程（算法 1）：
- **窄条纹填充（$B < T$，§3.2.1）**：遵循既有 block-sparse 核函数做法将条纹填充至 tile 粒度 $T$，不引入额外填充开销，且填充后的块内仍构成可映射为 2:4 的带状结构。
- **宽条纹无重叠切分（$B > T$，§3.2.2、图 6）**：若直接将连续相邻块两两配对，共享的 $T \times T$ 块会被重复计算 $QK^T$（图 6b）。SptcAttn 将宽条纹拆分为**全覆盖的内部稠密块**（继续走标准稠密 Tensor Core 路径）与**两端部分覆盖的互补边界块**（一上三角、一下三角拼接为单个 $T \times 2T$ 稀疏对，图 6c），彻底消除重复计算。
- **序列边界虚拟块补全（§3.2.3、图 7）**：当边界条纹的一半落到有效 Key 范围之外时，用保留偏移 `-T` 标记的**虚拟块（virtual block）**补齐 $T \times 2T$ 稀疏对。核函数遇到虚拟块时，在 $QK^T$ 阶段加载零值并在 softmax 前将对应分数置为 $-\infty$，既防止越界访存，又保持数学等价。
- **在线转换算法（§3.2.4、算法 1）**：按 Key 顺序扫描选中的对角条纹，维护 tile 对齐的连续区间 `[rangeStart, rangeEnd)`；相邻间隙不超过一个 tile 时合并扩展，超过一个 tile 时通过 `FlushRange` 将两侧边缘输出为稀疏对、中间输出为稠密块。

### 3. FlashAttention 融合核函数集成（Kernel Integration，§3.3）
围绕 FlashAttention 执行循环（图 8），SptcAttn 解决了 SpTC 落地的三个底层问题：
- **零通信 LHS 布局桥接（§3.3.1、图 9）**：稠密 `mma`（$QK^T$）输出片段中，每个线程仅持有行内 2 个连续分数；而 `mma.sp` 的稀疏左操作数（LHS）需要每线程持有连续 4 个元素组成的 2:4 压缩组。由于列置换产生的是更严格的 1:2 稀疏，每个 2 元素寄存器片段中正好只有 1 个有效值。SptcAttn 通过逻辑重解释，将同一线程已经持有的不同列区段（如 `(0,1)` 与 `(8,9)`）直接组合为 4 元素组，使列置换与布局桥接完全**线程内局部化（lane-local）**，无需线程间寄存器洗牌（`__shfl`）或中间写回。
- **将 RHS 重排吸收到 $V$ 加载中（§3.3.2）**：为保持 $PV$ 乘积不变，右操作数 $V$ 需按相同规则做行置换。SptcAttn 不对共享内存或寄存器中的 $V$ 显式搬运重排，而是在执行 `ldmatrix` 将 $V$ 从共享内存加载至寄存器时直接调整地址偏移，使加载出的片段天然匹配置换后的 LHS 顺序。
- **离线元数据查表（§3.3.3）**：`mma.sp` 所需的 2-bit 压缩位置元数据完全由静态列置换与布局桥接唯一确定，与运行时注意力数值无关。因此 SptcAttn 离线预计算紧凑元数据查找表，运行时各线程直接读取，避免了循环内逐线程位拼接造成的分支发散。同时，online softmax 也仅针对保留下来的有效分数执行，进一步减少标量/特殊函数开销。

## 关键证据

作者基于 MInference（CUDA + CUTLASS，约 2K 行代码）实现了 SptcAttn（§4），在 **NVIDIA A100 80GB**（Ampere）和 **RTX 4090D**（Ada Lovelace）上进行了全面评估（§5）：

| 评估维度 | 对比基线与配置 | 关键量化结果 | 出处 |
| :--- | :--- | :--- | :--- |
| **Attention 核函数加速** | A100 与 4090D；对比 FlashAttention-2 及同条纹下的 MInference-Triton / CUTLASS | 相对稠密 FA-2 平均 **6.30×**（峰值 **18.14×**）；相对同配置最快既有稀疏核平均 **1.07×**（峰值 **1.55×**） | §5.2、图 10 |
| **端到端 Prefill 延迟** | Llama-3-8B-Instruct-Gradient on A100，100K–500K 上下文 | 相对 FA-2 从 100K 的 **1.74×** 增至 500K 的 **6.58×**；200K–500K 下比 MInference-CUTLASS 再快 **1.06×–1.08×**，比 MInference-Triton 平均快 **1.20×** | §5.3、图 11 |
| **长上下文扩展性** | 100K 增至 500K（5 倍长度） | SptcAttn prefill 延迟仅增长 **5.1×**（近线性），稠密 FA-2 增长 **19.3×** | §5.3、图 11 |
| **Sliding-Window Attention（SWA）** | 窗口大小 32 / 64，上下文 32K–256K | 相对 MInference-Triton 平均 **1.85×**（峰值 **3.38×**）；相对原生 FA2-SWA 达 **1.01×–1.12×** | §5.4、图 12 |
| **长上下文精度（NIAH & InfiniteBench）** | LLaMA-3-8B-262K 对比 Dense、MInference、FlexPrefill、StreamingLLM、InfLLM | NIAH 全长度/全深度 100% 召回；InfiniteBench 平均分 **37.75**，对齐 MInference（37.26）与 Dense（38.2），显著高于 FlexPrefill（34.76）、InfLLM（34.8）与 StreamingLLM（23.8） | §5.5、表 1、图 13 |

## 隐含假设与批判性分析

1. **主要加速 $PV$ 与 softmax，$QK^T$ 仍为稠密计算**：从核函数数据流（§3.2.3、§3.3.1）可见，SptcAttn 依然以稠密 `mma` 计算 $T \times 2T$ 稀疏对的 $QK^T$ 分数，再将稀疏概率作为 LHS 送入 `mma.sp` 加速 $PV$ 并缩减 online softmax 计算（§5.2）。由于 $QK^T$ 占了注意力计算量的一半，这从根本上解释了为何其相对高度调优的 MInference-CUTLASS 核函数平均增量加速为 1.07×、端到端 prefill 为 1.06×–1.08×。
2. **依赖条纹几何与边界块占比（§6）**：SptcAttn 的收益高度依赖边缘部分重叠块在工作负载中的占比。当对角条纹非常宽（$B \gg T$）时，内部稠密块占主导，SpTC 加速空间受限；而在短上下文或小 slash 数量场景下，在线块对转换（算法 1）、虚拟块处理、更大 tile 尺寸以及额外的索引寄存器压力（尤其在 causal 掩码下，§5.2）无法被充分摊销，可能出现轻微退化（§5.2、§5.3）。
3. **仅面向 Prefill 阶段，不适用于 Decode**：作者在 §6 明确指出，Decode 阶段每步仅处理单个或极少数 query token，注意力受限于 HBM 访存带宽而非 Tensor Core 算力，因此 SptcAttn 在 Decode 阶段增益有限。
4. **仅覆盖对角条纹模式且强耦合底层指令布局**：系统本身不负责稀疏模式发现，只能加速可形成局部带状结构的对角条纹（Vertical-Slash 中的斜线部分或静态 SWA）；对于纯粹的垂直列（vertical bars）或非带状任意块稀疏模式无法使用该变换。此外，核函数融合（§3.3）强依赖 NVIDIA Ampere/Ada 的 `mma.sp` 片段布局与 2-bit 元数据编码，迁移至 Hopper（`wgmma.sp`）、Blackwell 或 AMD CDNA4 / Ascend 4:2 需重新适配寄存器映射与访存布局（§6）。
5. **与既有工程优化的相对基线差异**：作者在 §5.2 坦言，RTX 4090D 上的相对加速显著大于 A100，原因之一是 MInference-CUTLASS 针对 A100 做过深度专家调优，而 SptcAttn 尚未做同等级别的 A100 架构微调；这也意味着工程调优成熟度对实际净收益影响较大。

## 关联脉络

- **核心技术概念**：[[Sparse-Attention]]、[[Sparse-Tensor-Core]]、[[FlashAttention]]、[[Long-Context-Inference]]
- **核心关联系统/框架**：[[MInference]]（SptcAttn 直接构建于其之上并加速其 Vertical-Slash 对角条纹核函数）、[[FlexPrefill]]、[[StreamingLLM]]、[[InfiniteBench]]
- **技术脉络对比**：不同于 [[Dynamic-N-M]] 等通过在线剪枝分数矩阵强行凑出 N:M 稀疏（会改变注意力分布并损失精度）的做法，SptcAttn 借鉴了在 stencil 计算中利用带状结构映射到 SpTC（如 [[SPIDER]]）的思路，首次将“无损几何变换 + 寄存器级无通信布局桥接”应用于动态、数据依赖的注意力稀疏执行中（§7）。
