---
type: paper
title: veScale-FSDP：灵活高性能的 FSDP 系统
full_title: "veScale-FSDP: Flexible and High-Performance FSDP at Scale"
venue: MLSys
year: 2026
source_pdf: "[[642e92efb79421734881b53e1e1b18b6.pdf]]"
source_md: "[[642e92efb79421734881b53e1e1b18b6.md]]"
tags: [fully-sharded-data-parallel, sharding-format, distributed-training, collective-communication, memory-management, quantization, large-scale-training]
updated: 2026-11-30
---

# veScale-FSDP：灵活高性能的 FSDP 系统

> **原题**：veScale-FSDP: Flexible and High-Performance FSDP at Scale

## 核心问题与洞察

FSDP（即 ZeRO）之所以是大模型训练的首选，是因为它省显存且对模型代码侵入小（§1）。但它的分片格式与「结构感知训练」直接冲突：Muon、Shampoo 这类矩阵优化器必须在原始 2D 矩阵上更新，块量化（DeepSeek-V3 的 FP8、8-bit Adam）要求一个量化块完整落在单卡上，否则各设备的块缩放因子就要跨设备交换（§2.1）。现有实现只有两种粒度——DeepSpeed/FSDP1 的元素级切分丢掉了张量的形状与步长信息，非逐元素算子直接失效；FSDP2/Megatron-FSDP 的行级均匀切分则无法保证与量化块边界对齐（图 4）。结果是要么模型开发者改代码去迁就张量边界，要么系统开发者去处理边界检查、padding 与额外通信逻辑。

第二条线是性能。论文给出三处可量化的痛点：

- **FSDP2 的交错拷贝**：每个参数是 `Shard(0)` DTensor，AllGather 后通信 buffer 里参数按交错地址存放，必须 Copy-Out 才能得到连续张量，ReduceScatter 前再 Copy-In；在 GPT-OSS-120B / 64×H800 上这两项最多吃掉一次迭代的 **14%**（表 1、图 2）。
- **对齐与 padding**：FSDP1/FSDP2 不保证 NCCL buffer 地址对齐；Megatron-FSDP 走零拷贝但行级切分需要 padding，在 MoE 上 buffer 膨胀 **33%**（§1、§6.1）。
- **显存**：DeepSpeed 与 FSDP1 依赖 PyTorch 隐式的 `record_stream`，释放时机不确定，缓存分配器常常无法复用，峰值 reserved memory 因此膨胀约 **20%**（§6.1）。

论文的判断是：这两类问题同源——**分片「格式」本身被写死了**。把分片粒度提升为 DTensor 的一个新 placement，块边界就能天然对齐；剩下的性能损失主要来自「把变长分片硬塞进等长通信 buffer」，于是可以把它变成一个带约束的布局优化问题。

## 核心设计

### 1. RaggedShard：把分片粒度做成 placement（§4）

RaggedShard 有两个自由维度：**任意分片粒度**（不可再分的原子块可以是元素、行，或自定义形状的高维平面）与**任意设备分布**（每台设备持有多少个这样的块）。粒度取 1 行时退化为「行级 ragged」，粒度取自定义块形状时得到 Block-wise RaggedShard，此时量化块与分片边界完美重合，也就不再需要块元数据交换。论文指出它通过选择块大小**泛化**了此前所有格式。

与既有并行度组合时有两处细节：`Shard(0)` 用专门的 `StridedRaggedShard` 携带重排/步长元数据，物化全张量时做一次 reshuffle；`Shard(dim>0)` 则把粒度取为该维张量步长与用户粒度的最小公倍数，保证永不切断这一维。作为 DTensor placement，它直接复用分布式 checkpoint 栈。

### 2. 分组通信的布局规划（§5，图 6）

把一堆 RaggedShard 张量放进入通信 buffer 的朴素做法会同时踩三个坑：块被切分到多卡、padding 落在张量内部导致不连续、各设备 buffer 大小不均破坏集合通信的对称性。论文把它形式化为：给每个张量分配区间 `[ℓ_t, r_t)`，求**最小的统一单设备 buffer 大小 S**，满足三条约束——Non-Sharded Block（块不跨设备）、Contiguous Tensor Memory（张量在 buffer 内连续）、Balanced Load（各设备 buffer 等长）。

该问题可从 Partition 问题归约而来，因此是 **NP-hard**；ILP 能用但实战常需数十分钟甚至超时，而用户自定义 FSDP 包装可能产生上百个参数组。论文给出的多项式 DP 启发式复杂度为 `O(|T|²m log E log(|T|m))`：可行性按张量与 shard 的对齐关系分三类讨论，当存在「完整包含至少一个 shard」的张量时，可行的 S 必须是相关块大小的 LCM 的倍数，于是对倍数二分；只取按元素数排序的前缀以保证 2-近似。张量序考虑三种（默认、按块大小、按张量形状），实测接近最优，最终采用默认序便于调试。规划本身在全部实验里耗时 **少于 0.3 秒**，且只在训练初始化时算一次。

### 3. DBuffer：零拷贝与批量化显存（§5，图 7）

DBuffer 是支撑 RaggedShard 的高性能原语，四件事：在 N 维设备拓扑上提供全局 buffer 语义，每维一个 sharding 规格；以**组级算子**替代逐张量算子，把各张量相同（或不同）的 add/scale/zero/copy 内核先融合，避免碎片化 kernel 阻塞通信；借助规划结果给出持久地址映射，实现通信前后的零拷贝访问；以及原地通信与计算。显存侧的另一半收益来自「显式管理流依赖 + 批量分配」，让释放时机确定、减少碎片。

### 4. 与 TP/EP 共处（§4、图 5）

TP 用 `Shard(0)`/`Shard(1)`，EP 可编码为 expert 维上的 `Shard(0)`，惯例是先 TP/EP 后 FSDP；而 PyTorch 的 placement 列表顺序与概念上的施加顺序相反，`(RaggedShard, Shard(0))` 实际是先 `Shard(0)` 再 RaggedShard，这正是需要 `StridedRaggedShard` 做重排的原因。实现只有 **7.6K 行 Python**，透明替换 FSDP2 后端，沿用原生 `fully_shard` API。

## 关键证据

硬件为 H800 集群（单节点 8×H800，979 BF16 TFLOPS、80GB HBM、400 GB/s NVLink），端到端对比跑 **1024 卡**；规模与优化器案例（§6.2、§6.3）在另一套 Hopper 集群上完成。工作负载为 LLaMA-3-70B、GPT-OSS-120B 与一个内部 MoE，dense 序列长 4096、MoE 为 8192，默认 AdamW；GPT-OSS 上 baseline 会 OOM，因此另报了 SGD 结果（§6）。baseline 为 DeepSpeed ZeRO v0.17.6、PyTorch 2.7.1 FSDP1、FSDP2 与 Megatron-FSDP，统一 ZeRO-3 + 混合精度。

1. **端到端（图 8）**：MoE 模型上比所有 baseline 高 **11–66%**；LLaMA-3-70B 上比 DeepSpeed/FSDP1/FSDP2 高 **5%**、略胜 Megatron-FSDP。峰值显存降 **16–30%**。
2. **规模**：内部 800B MoE 在 1K–8K 卡上弱扩展近线性（每卡固定 2K–16K tokens）；强扩展在 16M-token 全局 batch 下从 1K 到 8K 卡仍有 **3.4×**；1K 卡上把模型从 400B 扩到 **2.4T** 参数，MFU 不降反微升（图 9）。
3. **FSDP2 的可行性边界**：GPT-OSS 在 128 卡可训、256 卡 OOM——每参数均匀分片需要 padding，128 个 expert 摊到 256 卡使 AllGather buffer 实际翻倍（§6.1）。
4. **结构感知能力**：8-bit Adam 用 32×32 块、矩阵参数按 32 行粒度，每卡在自己 local shard 上独立量化、零通信；分布式 Muon 在 256 张 Hopper 上达 **47.3% MFU**，约 80B tokens 后 loss 比 AdamW 低约 **0.01**（§6.3、图 10）。
5. **Padding 开销（图 11，DeepSeek-V3-671B 与 GPT-OSS-120B）**：1×/16× 行粒度下全程低于 **3%**；128× 行粒度下 DeepSeek-V3 基本仍低于 3%，GPT-OSS 因把所有 expert 融成单个张量而出现最高 **18%** 的阶梯式尖峰。
6. **组件消融（表 2 在解析稿中是图片，此处只引正文）**：GPT-OSS 风格模型 + 8-bit Adam、32 卡，关掉 DBuffer 吞吐降到 **92.8%**，关掉规划算法降到 **65.4%**；关掉 RaggedShard 记为 N/A——不是变慢，而是写不出 8-bit Adam。
7. **规划质量**：padding 阶梯的根因是「粒度单位」与 NCCL 等长输入对齐要求共同决定的 LCM 向上取整，group size 跨过某个倍数时每卡分片尺寸就跳一档（§6.4）。

## 隐含假设与批判性分析

1. **「更快」与「能跑」混在同一条曲线里。** GPT-OSS 上 baseline 用 SGD 换取可运行，Cluster 级对比中也存在 OOM 的基线；因此 11–66% 的 MoE 提升，有相当部分来自「可行」而非「更高效」，与 LLaMA-3-70B 上那 5% 的性质不同，论文没有把两类收益分开报。
2. **抽象的价值无法用吞吐度量，这本身就是信号。** 消融显示吞吐大头是布局规划（关掉 -34.6%）与 DBuffer（关掉 -7.2%），而 RaggedShard 只能记 N/A。也就是说论文的性能叙事实际由 padding 最小化支撑，而非由「灵活分片」这一核心抽象支撑。
3. **显存收益有相当部分与分片格式无关。** 16–30% 里明确包含「把隐式 `record_stream` 换成显式流依赖 + 批量分配」这一条；这是可以回补到 FSDP2 的工程改进，若 baseline 也做同样处理，格式本身带来的净收益会缩水。
4. **规划算法依赖 transformer 的结构规律。** 默认张量序之所以足够，是因为线性权重占参数绝大多数、块大小逐层一致；对非 transformer 或块大小高度不规则的模型，论文只留了一句「可插入别的排序」，没有实验。
5. **10K 卡的可扩展性是「FSDP + 额外并行度」的结论。** padding 随 group size 呈 LCM 阶梯跳变，作者的建议是避免过大 FSDP group、改用 HSDP/EP 压住集合通信规模，并按模型离线仿真挑 group size。这说明纯 FSDP 维度上的扩展并未真正线性。
6. **收敛证据偏弱。** 8-bit Adam 的 loss 曲线被作者明确标注为「不可直接对比」（为抑制上溢/下溢用了更小的学习率）；分布式 Muon 主要是与 DDP 版 Muon 比一致性、与 AdamW 比 0.01 的差距，缺少与 Megatron 或 FSDP 级 Muon 实现的横向对照。
7. **「零侵入」把复杂度搬进了 placement。** 与 `Shard(0)` 组合需要 `StridedRaggedShard` 携带重排与步长元数据、物化时再 reshuffle；这依赖 PyTorch DTensor 的语义细节与 NCCL 的对齐行为，跨 PyTorch 版本的可移植性没有量化。

## 关联脉络

- [[GPU-Collective-Communication]]：FSDP 的成败取决于 bucketing 与 buffer 布局。论文把「等长 buffer + 张量有序摆放」直接建模成最小化 S 的约束优化，是集合通信友好布局的一次具体化。
- [[NCCL]]：padding 阶梯的根因之一就是 NCCL 对等长输入的对齐要求；baseline 未做地址对齐优化，也是它们掉性能的直接原因。
- [[Quantization]]：块量化要求缩放因子与块同驻一卡。RaggedShard 让块边界与分片边界重合，把量化从「跨设备元数据交换」降级为「本地独立量化」——这是全文最强的结构性论据。
- [[GPU-Memory-Management]]：16–30% 的显存收益来自显式流依赖、批量分配与碎片控制，说明分布式训练的峰值显存里，分配器行为与算法同等重要。
- [[DeepSpeed]]：DeepSpeed 的元素级分片与碎片化 AllGather 是论文的出发点；这也是 [[Model-Parallelism]] 讨论 ZeRO 谱系时绕不开的对照点。
- [[Zorse-MLSys26]]：同批次工作同样以 ZeRO 分片与流水线的并置为切入点，目标是在异构集群上兼顾通信与显存；veScale-FSDP 走另一条路——保留纯数据并行语义，把灵活性放进分片格式本身。
