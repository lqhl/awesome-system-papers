---
type: paper
title: VTC：用虚拟张量消除 DNN 编译中的数据搬运算子
full_title: "VTC: DNN Compilation with Virtual Tensors for Data Movement Elimination"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-hu-muyan.pdf]]"
source_md: "[[osdi26-hu-muyan.md]]"
tags: [ml-compiler, data-movement, virtual-tensor, triton, torchinductor]
updated: 2026-11-30
---

# VTC：用虚拟张量消除 DNN 编译中的数据搬运算子

> **原题**：VTC: DNN Compilation with Virtual Tensors for Data Movement Elimination

## 核心问题与洞察

算力与访存的差距在持续拉大（图 1 用「半精度算力/峰值带宽」刻画该比值随代际上升），使越来越多 DNN 变成访存受限。作者在 Llama-3 8B 单层 decode 上用 TensorRT 剖析（A100，batch 16，上下文 4096，query 长度 1，bf16）：QKV projection 与 FlashDecoding 之间那一串 **Split → Reshape → ScatterND → Slice → Unsqueeze → Expand → Reshape → Transpose** 数据搬运算子的总耗时**超过了两个计算 kernel 之和**，即使 TensorRT 已经做了算子融合，这段仍需 **6 个 kernel** 才能完成（图 2）。

现有编译器中端优化只覆盖数据搬运算子的一部分（§1）：layout 优化只处理布局敏感算子（主要是 Reshape/Transpose），算子融合靠手写规则只对可融合模式生效，两者都漏掉了 Split、ScatterND、Slice 等关键机会。

**核心洞察**：数据搬运算子在语义上等价于一个**下标映射函数** $F$：输出元素 $O_i[\vec{x}] = I_j[\vec{y}]$，不改变任何元素值（定义 2）。既然现代硬件的计算单元**只要求片上缓冲连续、不要求全局内存连续**，那么只要把「完全连续」放宽为「部分连续」且不破坏 memory coalescing，就可以用「映射函数 + 物理张量指针」代替真实的数据拷贝——这就是 virtual tensor。图 3 的例子很直观：QKV projection 的 MatMul 直接在 stage 3 把结果写进 Q 张量与 KV cache 的对应位置（因为 head dim = 128 > warp size = 32，coalescing 不受损），于是 Split/Reshape/ScatterND 全部消失；FlashDecoding 直接读 KV cache 而不读 Expand 复制出的数据，全局读量降至 **1/4**，该 kernel 加速 **2.5×**，整个子图相对 TensorRT 加速 **4×**。

## 核心设计

### 1. 虚拟张量定义与 I/O（§4.1–§4.2）
虚拟张量 $V = (F, P_1, \dots, P_n)$ 只保存映射函数与一组物理张量指针，$F: \vec{x} \to (j, \vec{y})$ 把虚拟下标映射到第 $j$ 个物理张量的下标。它提供**连续的索引空间**去引用可能不连续的物理位置。两个消除方向：为生产者的输出建虚拟张量（映射到其输入），或为消费者的输入建虚拟张量（映射到其输出）。虚拟张量可以**嵌套**，此时映射函数为 $F_{new} = F_{outer} \circ F_{base}$。

关键工程点是 VTC **只改 kernel 的全局内存 I/O（stage 1 与 stage 3），不动计算（stage 2）**，因此能直接复用现有高度优化的计算 kernel。实现上重载 Triton 的 `tl.load`/`tl.store`：由于间接访问模式在编译期完全已知，VTC 为每个虚拟张量 I/O **生成专用的 Python 代码**，几乎消除间接层开销。前提是映射函数的**连续块尺寸通常是 block size 的整数倍**（图 3 中为 1024），因此一个 block 通常落在同一物理张量内，可直接套用未分区的映射函数。

### 2. 收益性分类（§4.3）
把映射函数写成 $\text{offset}(\vec{I}) = \vec{I} \cdot \vec{S} + b(\vec{I})$（ONNX 中多数数据搬运算子保持仿射性，唯一例外是 Expand，其偏置为 $b = -\lfloor j/b \rfloor \cdot bc$）。据此定义**连续维度** $d$（从 $d$ 起的 stride 恰为形状后缀积，且前 $d-1$ 维固定时偏置为常数）与**部分/完全连续**。**定理 1**：完全连续的虚拟张量优化**必然有益**（Type I）；部分连续的只要最内连续块尺寸 $\prod_{i=d}^{n} D_i$ 超过最小传输粒度（如 coalescing size）就大概率有益（Type II），否则由 profiling 决定。按此分类：Split 沿 axis 0 时「输出虚拟化」是 Type I、沿其他轴则视块大小；Expand 两个方向都是 Type II 但复制量超过 coalescing size 时几乎总有益；ScatterND 的「输出虚拟化为 data」是 Type I、「updates 虚拟化」是 Type II。

### 3. 自动构造：VTOG + 全局贪心（§5）
- **VTOG（虚拟张量机会图）**：节点是计算图中的张量，有向边 $(u,v)$ 表示「消除一个数据搬运算子即可让 $u$ 成为 $v$ 的虚拟张量」（图 6）。同一节点的出边可能**互斥**（图 7 中边 1 与边 3 冲突：同时把 $c$ 虚拟化为 $a$ 和 $d$ 会让某些下标指向多个物理位置，破坏一一映射），冲突对被收集为 conflict set。当所有出边互相兼容时，VTOG 退化为**points-to graph**（借用指针分析的概念），与一个全局虚拟张量策略一一对应；计算图与该策略的计算等价性可由归纳证明。
- **全局贪心**：目标函数 $\max_{C\in\mathcal{F}} \ell(C)$ 是 NP-hard（$\ell$ 只能靠真实硬件 profiling 测得，一般也不是 submodular）。VTC 借用 submodular 最大化的全局贪心框架：维护锚点集 $A$ 与已选边集 $C$，每轮对每个未加入节点 $v$ 求其与 $A$ 之间**非冲突边的最大边际收益之和**（离散导数 $w(e)$ 由 profiling 得到），选收益最大者加入并重算指向它的边的权重；最大收益为负即终止。复杂度 $O(|V|^2)$，图级输入/输出张量必须保持物理。

### 4. 实现（§6）
在 **Triton + TorchInductor** 上实现：向 TorchInductor 插入 analysis pass（跑算法 1/2 生成策略与映射函数）与 transformation pass（改写 IR 节点、删除多余数据搬运算子、把重载后的 `ops.load`/`ops.store` lowering 到 Triton，再生成专用 Python 代码）。作者强调因为只改 stage 1/3，**不需要对每个 kernel 重新 autotune**；profiling 每配置 **< 10 秒**，端到端编译对全部被测模型 **< 10 分钟**，与主流 ML 编译器同量级。且不改计算逻辑，**数值完全等价、零精度损失**。

## 关键证据

平台为 A100 80GB PCIe（Xeon Platinum 8358）与 H100 NVL（EPYC 9454），Ubuntu 22.04 + CUDA 12.1（§7.1）。负载为 5 个真实模型：Llama 3、Gemma 2（local-global attention）、EfficientViT（线性注意力视觉主干）、YOLOv11、ShuffleNet，batch size 取 1 与 16。基线为 PyTorch 2.6.0（开 torch.compile）、ONNX Runtime 1.21.1、XLA、TensorRT 10。

- **端到端（图 9）**：相对「四个基线中最快者」（多数情况是 TensorRT 或 PyTorch）最高 **1.93×**、平均 **1.28×** 加速；Transformer 类模型平均 **1.36×**，CNN 类（YOLOv11/ShuffleNet）平均 **1.15×**，说明收益集中在注意力结构的新型负载上。10 个测试点中有 **7 个**在 H100 上的加速比高于 A100，作者归因于新硬件上算存差距更大。
- **数据搬运占比（图 10）**：10 个用例中 **7 个** VTC 把数据搬运算子**完全消除**；但多数用例中 VTC 的计算算子耗时**高于 TensorRT**（原因是非连续物理地址带来的额外 I/O 开销 + Triton/TorchInductor 的 kernel 质量不如 TensorRT），净收益来自消除搬运远大于计算端的损失。
- **显存（表 2）**：相对 PyTorch（VTC 的宿主编译器）峰值显存最高省 **60%**、平均 **17.5%**，且这是在「以延迟为唯一目标」调优后**顺带**得到的；作者指出把 §5.2 的 $\ell$ 换成显存指标即可更激进地省显存。
- **LLM 侧对比 vLLM V1（表 3，Llama 3 8B，输入 4096，bf16）**：这是一个诚实的负结果/弱正结果——vLLM 已手工优化掉图 2 中大部分搬运（KV Cache Update 占比很小），VTC 只找到「QKV projection 结果临时张量」这一处冗余，在 A100 上该子图 **1.043×**、端到端 **1.011×**；**H100 上没有加速**，因为 vLLM 用的 cuBLAS MatMul 显著快于 VTC 的 Triton kernel，profile 引导的构造自动跳过了该负收益优化；**强行施加该优化在 H100 上反而降速 8%**。
- **案例**：EfficientViT 注意力块只用 5 个计算 kernel（$k_1$–$k_5$）、仅 $a,e,f,j$ 四个张量物理存在，但因为大部分搬运本来就能被基线算子融合消除，只得到约 **1.1×** 与约 **4.4%** 显存节省；YOLOv11 的 C3K2 Block 里 Split 与 Concat 都被消除（把 $a,b,c,e$ 虚拟化为 $Y$），尽管 batch 16 下不完全连续，但每块连续尺寸 $16\times160\times160$ 仍足够大以保持 coalescing。

## 隐含假设与批判性分析

1. **收益上限被「宿主编译器的 kernel 质量」卡死**：H100 与 vLLM 的对比暴露了核心弱点——当对手的核心 kernel（cuBLAS MatMul）比你快时，虚拟张量带来的少量 I/O 收益会被计算端劣势吞掉，端到端只有 **1.011×**，强行应用甚至 **−8%**。也就是说 VTC 是一个**乘数**而非**加数**，其价值严格依赖底座（Triton/TorchInductor）在目标硬件上已接近 SOTA；作者把希望寄托在「未来接入 CUTLASS」（§7.5，§9）。
2. **算子规则仍需人工逐条编写，与「任意算子组合」的口号有张力**：论文强调 VTC 是首个覆盖**全部**数据搬运算子的框架，但实现方式是对 ONNX 的 **18 个**数据搬运算子由开发者手写映射函数与虚拟化规则（§4.4）。新模式（自定义融合算子、FlashAttention 变体、TMA 描述符、data-dependent 的 Gather/GridSample）都必须人工扩展规则；而 Gather 这类下标来自张量数据的算子根本无法写成编译期已知的仿射映射，被结构性排除在优化空间之外。
3. **「部分连续」的收益性是概率而非保证，且依赖 profiling 的稳定性**：定理 1 只保证完全连续（Type I）情形；实际主战场（Split/Expand/ScatterND）全是 Type II，判据是「最内连续块 ≥ coalescing size」，这是一个**经验阈值**而非代价模型。既然 $\ell$ 只能靠实测、且算法 2 在每轮内层还要重新 profiling，编译开销与硬件/驱动/形状的耦合都很强；论文只报了「每配置 < 10 秒、总计 < 10 分钟」，没有报告 profiling 次数随图规模增长的实测曲线，也没有讨论 batch/序列长度变化时是否需要重编译（对动态 shape 的推理服务这是关键）。
4. **评测范围窄于论文定位**：仅单卡、仅推理、仅 batch 1 与 16、无分布式、无训练。而「数据搬运消除」在**训练**（激活/梯度搬运、重计算）与**长上下文 prefill**（计算受限区）中同样相关，恰恰是收益最不确定的两个区域。作者在 §7.3 提到可把 $\ell$ 换成显存指标以服务训练，但没有任何训练侧数据；把它称为「DNN 编译器」的通解略显超前。
5. **显存对比的基线选择偏弱**：表 2 的 60%/17.5% 是相对 **PyTorch** 而非最强的 TensorRT 测得，而 TensorRT 同样会做大量图级改写。若与 TensorRT 的峰值显存对比，节省比例很可能显著缩水，因此这组数字不宜直接当作「VTC 省显存 60%」的通用结论。
6. **零精度损失的说法成立但不构成优点**：VTC 不改计算图语义，数值等价是定义使然（§6）。真正需要论证的是「映射函数引入的地址计算是否会在某些访问模式下破坏合并访问」，论文对此只有 coalescing size 的定性论证与「边际开销」的表述，没有给出地址计算指令占比或非连续访问下的有效带宽实测。
7. **未覆盖新一代硬件的批量搬运机制**：作者自陈 Triton 在 Blackwell 上性能不及 CUTLASS，且虚拟张量设计未显式考虑 **TMA**；而 TMA 恰恰是「多维非连续块搬运」的硬件化实现，二者语义高度重合。这意味着在当前最快的一代硬件上，VTC 的间接访问方案可能与 TMA 直接竞争而非互补。

## 关联脉络

- **编译器中的数据搬运优化**：layout 优化（TensorRT 的 4D 布局搜索、SmartMem 的规则化消除）与算子融合（TensorFlow/TVM/TorchInductor 的手写规则）是 VTC 的两条前置路线；VTC 明确把自己定位为**在融合之后**跑的独立 pass，可与二者叠加（§8）。与 [[MPK-OSDI26]] 的 mega-kernel 化互补：后者尽量把算子塞进一个 kernel 里以消除中间物化，VTC 则承认 kernel 边界存在、只把跨越边界的物化变成映射。
- **张量抽象与虚拟化谱系**：VTensor（把布局从编程接口解耦）与 vLLM/vTensor（面向 LLM 服务的虚拟显存管理）与 VTC 的 virtual tensor 同名不同义，论文专门做了区分（§8）；VTC 的 points-to graph 借用的是经典指针分析（Andersen）的形式，把「哪些张量可以是别名视图」变成图标注问题。
- **kernel 生成与调度**：Halide 的算法/调度分离、Rammer/Hidet 的任务抽象、Mirage 的超级优化、以及 [[FlashAttention]]/FlashInfer 的手写 kernel，都可作为 VTC 的底座（只要能接受虚拟张量 I/O）。这与 [[Syncopate-OSDI26]]（chunk 级算通重叠）、[[GraCE-OSDI26]]（用编译支持解锁 CUDA Graph）同属「不改算法、改执行与数据路径」的一类工作。
- **与分布式/训练侧工作的分工**：[[Hetu-v2-OSDI26]] 决定 rank 之间如何切分与通信，[[Tessera-OSDI26]] 决定流水级之间如何重叠；VTC 处理单个 rank 内部、kernel 之间的数据物化。三者叠加才是从集群到 kernel 的完整数据路径视角。
