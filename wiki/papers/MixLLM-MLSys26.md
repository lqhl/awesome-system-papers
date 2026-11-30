---
type: paper
title: MixLLM：输出特征全局混合精度的 LLM 量化
full_title: "MixLLM: LLM Quantization with Global Mixed-Precision between Output-Features and Highly-Efficient System Design"
venue: MLSys
year: 2026
source_pdf: "[[2723d092b63885e0d7c260cc007e8b9d.pdf]]"
source_md: "[[2723d092b63885e0d7c260cc007e8b9d.md]]"
tags: [quantization, mixed-precision, post-training-quantization, dequantization, llm-serving, kernel-co-design]
updated: 2026-11-30
---

# MixLLM：输出特征全局混合精度的 LLM 量化

> **原题**：MixLLM: LLM Quantization with Global Mixed-Precision between Output-Features and Highly-Efficient System Design

## 核心问题与洞察

作者把高效量化刻画成一个「有效性三角」：精度、参数内存、系统效率（§1）。现有方案各自只占住一条边：

- **weight-only（W4A16）**：解决内存与 decode 的 memory wall，但 4-bit 精度对生产负载不够（尤其 Llama 3 这类信息密度更高的模型）；更关键的是大批量下并不快——论文实测 SOTA W4A16 kernel 在 batch 512、hidden size 4096 时只有 float16 kernel 的 83% 性能（§1，图 5）。
- **weight-activation（W4A8/W4A4）**：能动用低比特计算单元，但激活比权值更难量化；同时引入更重的反量化开销。开启非对称量化后 `Xq−z` 可能超出低位宽表示范围，于是像 Atom 那样只能放弃非对称；group-wise 反量化需要细粒度 I2F 转换，而 I2F 在现代 GPU 上很贵，作者实测带来超过 10% 的性能下降。硬件层面的落差写得很直白：int8 Tensor Core 624 TOPS，而 FP32/INT32 SIMT Core 只有 19.5 TFLOPS/TOPS（§2.2）。
- **outlier separation / 已有混合精度**：非结构化稀疏走半精度 MatMul 效率差；Atom 用输入特征维的混合精度，精度仍不如 4-bit weight-only。

作者的第一个 observation 是：高显著（high-salience）的权值在很多 LLM 的线性层里**沿输出通道方向成簇**，而不是随机散落（§3.1.1）。因此可以把混合精度做成「结构化」的——按输出特征（输出通道）分配位宽，高显著通道 8-bit、其余 4-bit。这样切分后不同通道的计算是**彼此不相交的子问题**，可以并行发射、各自写回同一输出张量，系统实现比在输入特征维混合精度容易得多。

第二个 observation 是针对「谁是高显著通道」：固定阈值、固定比例、或按单层本地 loss 算出的显著度都可能是次优的，因为不同层对最终输出的重要性不同（§3.1.1）。MixLLM 改为**全局**视角——按通道对模型最终 loss 的影响排序，因此在同一预算下不同层会得到不同的 8-bit 通道比例。图 2 给出 Llama 3.1 8B 在 10% 全局 8-bit 通道下的分布，各线性层差异极大，v proj 与 down proj 的占比明显高于其他层。

第三个洞察属于「配置上的甜点」：激活维持 8-bit 就够，因为把激活从 8-bit 压到 4-bit 既掉精度、又不怎么提系统效率。作者用计算强度 `I = 2MNK / (M·K·B_act + K·N·B_weight)` 说明：`M=512, N=K=4096` 时，`B_weight` 从 8 降到 4 使 `I` 提升 80%，而 `B_act` 从 8 降到 4 只提升 5.88%（§3.1.2）。这就是最终采用的 **W4.4A8**（10% 的 8-bit + 90% 的 4-bit 权值，8-bit 激活）。

## 核心设计

### 1. 全局精度搜索：一次遍历、按最终 loss 排序（§3.2，Algorithm 1）

单个通道 `c` 的显著度定义为「量化该通道与不量化该通道时模型 loss 的距离」。loss 用 Taylor 展开近似，一阶项用梯度 `g`，二阶项用 Hessian（实际用校准集上的经验 Fisher 近似）；Fisher 是**按通道**的，而不是近期工作中忽略跨神经元交互的对角 Fisher。经过化简，二阶因子变成 `0.5·(g^T·δ)^2`，把链式矩阵乘降为一次向量内积。

一个容易忽略的细节是：MixLLM **保留了一阶项**，与 OBD、GPTQ、SpQR 等做法不同。理由是估计出的二阶因子等于一阶因子平方的一半，而良好预训练的模型梯度 `g` 很小、量化扰动 `δ` 也不大，一阶项可能反而更大；而且需要的是 loss 本身而不是 loss 的自变量，没必要为化简自变量而丢掉一阶项（§3.2）。

Algorithm 1 的流程是把所有线性层所有输出通道的显著度收进一个全局列表，降序排序后取前 `N_largebit` 个用 8-bit、其余用 4-bit。论文强调这是**单趟**搜索：实测单趟与迭代式渐进搜索（每次 2%）在两位小数上精度相同，但单趟对 7B/8B 只要 7 分钟，渐进式要 30 分钟（§4.5.3）。搜索完成后，GPTQ、clip search 等方法可以独立作用在这两个不相交的通道子集上。

### 2. 量化配置的算法-系统权衡（§3.1.2）

- 激活用 **group-wise RTN** 而非 per-token smoothing：表 1 显示简单 group-wise RTN 优于 token-wise smoothing，而且权值本来就是 group-wise，激活也分组不会额外显著增加反量化开销。
- 8-bit 部分（含激活）用**对称**量化就够，4-bit 权值必须用**非对称**；两者都用 group size 128。
- 这套「对称 + 非对称混用 + group-wise」组合对 kernel 不友好，正是 §3.3 要解决的问题。

### 3. 两步反量化与快速 I2F（§3.3）

第一步只把权值部分反量化成 `(Wq − z)`（用 int8 存放以避免溢出），与 int8 激活在 **int8 Tensor Core** 上做 MatMul；第二步再把逐组标量 `sa·sw` 乘上结果。这样既保住了非对称 4-bit 权值的精度，又不必退回 float16 MatMul。

快速 I2F 是更巧的一步。作者利用「一段连续整数与对应 float 的二进制位模式相同」这一事实（图 3）：以 `0x4b400000` 为 bias，可覆盖 2^23 个连续 int32；`k` 个 int8 元素点积的范围是 `2^16·k`，因此 `k` 最大可到 128，恰好对上 group size 128。实现上把整数减法融进 Tensor Core 的 `mma` 累加器初值（`D = A·B + D` 的 `D` 初始化为 int bias），最终只剩一次 float 减法。作者称这一步在 A100 上为 `512/4096/4096`（M/N/K）的量化 MatMul 带来超过 20 TOPS 的提升。

### 4. 量化线性层的软件流水线与子问题并行（图 4）

kernel 引入「量化 group tile」这一层分块，寄存器级用两个输出缓冲：一个做组内累加，一个做全局累加，从而可以在组边界上施加逐组 scale。第一步反量化在 warp tile 内完成（每个输入元素减 zero-point），第二步在 group tile 末尾乘 scale；四个 int8 减法用 `vsub4` 一条指令完成；权值内存布局提前 prepack 以避免运行时置换。不同位宽的子问题用 CUDA Graph 并行发射，最后用融合 epilogue 按通道索引 scatter 写回同一输出张量，成本可忽略。

## 关键证据

实验环境为 A100 80G、CUDA 12.1、PyTorch 2.4.1；模型覆盖 0.5B–72B（Llama 3.1 8B/70B、Llama 3.2 1B、Qwen2.5 0.5B/1.5B/7B/32B、Mistral 7B v0.3）；校准集 wikitext2，128 条样本、序列长度 2048；8-bit 比例取 0%、10%、20%、50%、100%（§4.1）。

- **困惑度**：只增加 10% 的 8-bit 位宽，Llama 3.1 70B 的 PPL 增量从 SOTA 的约 0.5 压到 0.2 以内（摘要）。W4.4A8 与 5-bit RTN weight-only 精度相当（而且自己还开着 8-bit 激活），优于 GPTQ 与 AWQ；相对 SmoothQuant 只用其 60% 的位宽达到可比精度；相对 QoQ、QuaRot 在只多 10% 位宽下精度更好。W8A8 组合接近无损（§4.2）。
- **下游任务**：三模型平均，MMLU-Pro 上 W4.4A8 比 QoQ 高 1.69、比 QuaRot W4A4 高 6.93、比 QuaRot W4A8 高 0.93；摘要给出的「平均比 SOTA 高 0.93」即来自这一列（§4.4）。
- **系统性能**：单层 MatMul，token 数 1–1024、in features 4096、out features 4096/14336。相对 torch float16 平均加速 1.90×（W4A8）、2.75×（W8A8）、1.88×（原文此处写作 W4.8A8，从上下文看即 10% 8-bit 的 W4.4A8）；相对 SOTA W4A16（TRT-LLM）为 1.26×/1.78×/1.25×；相对 QoQ 为 0.99×/1.39×/0.99×，即同比特宽下打平、靠精度取胜（§4.3，图 5）。
- **搜索开销**：7B/8B 单卡约 7 分钟，70B 用 4 卡不到 60 分钟；量化只需做一次，因此可接受（§4.5.4）。
- **消融**：从基础 RTN 出发，8-bit 激活、非对称、group-wise 权值各自贡献明显；在此之上加 10% 8-bit 输出特征把精度推到高位，blocked Fisher 与保留一阶项再各自加分，最后 GPTQ 与 clip search 收尾（图 6）。

**数据边界**：表 1–表 5（PPL、下游任务、层类别占比、搜索开销）在解析稿里都是图片，本页数字只取自正文叙述。系统实验是**单层**微基准，没有端到端 serving 吞吐/时延；没有 KV cache 量化；只测到 A100 与 batch 1024；M/N/K 组合固定为 4096 与 14336。

## 隐含假设与批判性分析

1. **「高显著权值沿输出通道成簇」这一前提的覆盖面没被量化。** 原文只写「we observe ... tend to show distribution along the output channels for most of the linear layers in many LLMs」，唯一支撑是图 2 的 Llama 3.1 8B 单例。如果某些层（典型嫌疑是 down_proj 的输入维、或 gate/up 的共享输入）显著性沿输入维度分布，按输出通道切分就直接损失精度，而论文没有刻画这种失效面。
2. **`N_largebit` 固定为 10% 是预算超参而非自适应分配。** 表 4 显示各层 8-bit 占比极度不均（v proj、down proj 偏高），这意味着 10% 的全局比例在实践中近似于「少数层几乎全 8-bit、多数层几乎全 4-bit」。论文只扫了 0/10/20/50/100% 五档，5% 或 2% 这种更紧的预算下混合精度是否还优于同平均位宽的均匀 RTN，没有数据。
3. **精度证据偏重困惑度。** 动机段落反复强调「生产负载对精度敏感、Llama 3 信息密度更高」，但下游任务只覆盖三个模型，正文只复述了 MMLU-Pro 的四个差值；GPQA、BBH、MuSR、ARC、HellaSwag 的具体数值都在图片表格中，无法核对任务级的行为差异。
4. **快速 I2F 反过来把算法参数锁死在系统常量上。** `0x4b400000` 的适用前提是 `k ≤ 128`，而 group size 恰好取 128。一旦为换精度把 group 改小到 64，或把激活加宽到 int16，这套位模式技巧需要重新推导；论文既没有讨论这种耦合，也没有给出 group size 的系统敏感度（只需换一个常量，但等价于换一次 kernel 设计）。
5. **「大批量下 W4A16 只有 83%」这个动机没有被自己的评测闭环。** 系统实验的 token 数只到 1024，没有端到端 serving 数据，也没有和 continuous batching / chunked-prefill 的真实调度交互；而在这些系统里，量化收益同时受 KV cache 与调度粒度影响，论文把 KV 量化整个排除在外。
6. **与 QoQ 的系统对照不是同精度对照。** 同比特宽下 MixLLM 对 QoQ 是 0.99×–1.39×（打平甚至略胜），真正的卖点是精度；但精度优势部分来自「多 10% 比特」，公平的同平均位宽对照应当是 5-bit RTN。论文在困惑度上做了这个对照，在系统性能上却没有给出 5-bit RTN 的 kernel 数据，于是「多花 10% 位宽换多少吞吐」这笔账仍不完整。

## 关联脉络

- [[Quantization]] 与 [[ML-Compilers-and-Kernels]]：把「位宽分配」当作可搜索的设计维度，而不是人工设定的常数，与这两条主线的关切一致。
- [[LLM-Serving]]：动机里「大批量下 W4A16 只有 83%」正是服务侧视角，量化配置必须同时满足吞吐与精度两条约束。
- 同批次 [[ScaleSearch-MLSys26]] 面向块浮点格式，把「缩放因子怎么选」本身当成优化对象，用尾数位搜索最优缩放并报告误差下降 27%；两篇都把量化配置的选择权交给搜索，只是一个搜位宽分配、一个搜块缩放。
- 同批次 [[IntAttention-MLSys26]] 指出量化后 softmax 的反量化往返成为瓶颈，用整数查表把整条链路整数化；这与 MixLLM 消除 I2F 的思路同向——都把反量化从关键路径上抹掉，只是作用在不同算子。
- 同批次 [[MorphServe-MLSys26]] 用「高负载时异步换入量化层」应对突发负载，前提是量化版本精度损失可接受；MixLLM 这类把 PPL 增量压到 0.2 以内的方案，是这种运行时切换能成立的精度前提。
- [[TensorRT-LLM]]：论文把 TRT-LLM 的 W4A16 kernel 作为系统侧最强基线，MixLLM 的 1.26× 平均加速是对这一基线的直接比较。
