---
type: entity
title: Megatron-LM
kind: framework
aliases: ["Megatron", "Megatron-LM", "Megatron-Core", "Megatron-FSDP"]
tags: [training-framework, tensor-parallelism, pipeline-parallelism, fsdp, zero, elastic-training, heterogeneous-cluster, sequence-length, sharding]
updated: 2026-11-30
---

# Megatron-LM

**Megatron-LM** 是大模型训练的事实标准并行骨架：TP / PP / DP 三轴的切分语义、`1F1B` 与 `DualPipe` 式流水调度、以及「chunk 内不发集合通信、只在 chunk 末尾 all-reduce」这条 TP 前提，几乎定义了后续所有训练系统讨论问题的词汇。

六篇工作的共性不在并行维度本身，而在**分片与其它结构之间的耦合**：分片粒度必须与结构对齐（量化块、低秩瓶颈、expert 数、层数），否则省下的算力会被多余的集合通信和 padding 吃掉。[[BOOST-MLSys26]] 给出了最干净的诊断——**3B 规模以上、用 2 卡以上时全秩 TP 反而比 vanilla 低秩 TP 快约 25%**，即低秩省下的 FLOPs 被额外通信与低算术强度全部回收。另外五篇各自在不同的耦合处动手：分片粒度（[[veScale-FSDP-MLSys26]]）、通信窗口（[[DreamDDP-MLSys26]]）、弹性扩容（[[FlexTrain-MLSys26]]）、异构流水线（[[Zorse-MLSys26]]）与非对称切分（[[HexiScale-MLSys26]]）。

更晚一批（NSDI 2026）把同一骨架当作**运行期被反复重配的对象**：[[FAST-NSDI26]] 直接复用 Megatron 本来就要 all-gather 的 `num_global_tokens_per_expert` 当调度输入、接口对齐 `all_to_all_single`；[[PipeMorph-NSDI26]] 在 Megatron + ZeroBubble 上重排 1F1B 的 warm-up 前向配额；[[MuxTune-NSDI26]] 把多个 PEFT 任务塞进同一份 1F1B 模板；[[RollPacker-NSDI26]] 拿 Megatron v0.12.2 当训练器却按 rollout 轮次重选 (TP,PP,CP)；[[HeteCCL-NSDI26]] 把 TP 集合通信接到合成调度上（MSCCL 后端、纯 TP 的 GPT-3 1.3B–45B）。它们的共同点是把耦合面从「分片与结构」移到**并行度与运行期信号**之间。

---

## 一、六个被改动的耦合面

| 耦合面 | 症状 | 谁在回答 | 量化锚点 |
|---|---|---|---|
| 分片粒度 vs 量化块 / 优化器状态 | 均匀分片产生 padding，块量化与非逐元素优化器无法落地 | [[veScale-FSDP-MLSys26]] | MoE 上比所有 baseline 高 **11–66%**，峰值显存降 **16–30%** |
| TP 边界 vs 低秩瓶颈结构 | chunk 边界切错，通信载荷是完整隐维 | [[BOOST-MLSys26]] | 相对全秩 **1.46–1.91×**，通信载荷 `[b,s,d] → [b,s,r]` |
| 同步频率 vs 通信暴露 | 全局同步点把通信推到无处可藏 | [[DreamDDP-MLSys26]] | 相对 ASC-WFBP **1.73–5.22×**，wall-clock 最高 **3.91×** |
| 并行度 vs 精度一致性 | 改并行度即改浮点归约顺序 | [[FlexTrain-MLSys26]] | 只调 PP 时 JCT **1.55–1.73×**，且 loss 曲线与基线完全相同 |
| 同构假设 vs 异构硬件 | 对称切分让最弱卡决定整条流水线 | [[Zorse-MLSys26]]、[[HexiScale-MLSys26]] | 最高 **3×** 吞吐；MFU 差距最小 **0.3%**、平均 3.5% |
| 并行度与调度模板 vs 运行期信号 | 并行度与模板在编译期定下，但每轮的 KV 压力、任务组合与链路延迟都在变 | [[RollPacker-NSDI26]]、[[MuxTune-NSDI26]]、[[PipeMorph-NSDI26]] | 逐轮抬 TP 相对固定 TP=1 平均 **1.9×**；4 任务交错把利用率 82.5%→**97.8%**；有 straggler 时相对 ZB **1.76×** |

---

## 二、逐面的核心机制

### 1. 分片粒度：把「不可再分的原子块」变成 placement

[[veScale-FSDP-MLSys26]] 的 RaggedShard 有两个自由维度：**任意分片粒度**（原子块可以是元素、行，或自定义形状的高维平面）与**任意设备分布**（每台设备持有多少个这样的块）。粒度取 1 行时退化为行级 ragged；粒度取自定义块形状时量化块与分片边界重合，**区块元数据交换直接消失**——这就是它能支持 8-bit Adam（32×32 块）与分布式 Muon（矩阵参数按 32 行粒度，每卡在自己 local shard 上独立量化、零通信）的结构性原因。

与既有并行度组合时有两处必须处理的细节：`Shard(0)` 用 `StridedRaggedShard` 携带重排/步长元数据，物化全张量时做一次 reshuffle；`Shard(dim>0)` 把粒度取为该维张量步长与用户粒度的最小公倍数，保证永不切断这一维。作为 DTensor placement，它直接复用分布式 checkpoint 栈。

真正的工程难点在**分组通信的布局规划**：把一堆 RaggedShard 张量塞进通信 buffer 会同时踩三个坑（块被切到多卡、padding 落在张量内部导致不连续、各设备 buffer 不等长破坏集合通信对称性）。论文把它形式化为「求最小统一 buffer 大小 S，满足块不跨设备、张量在 buffer 内连续、各设备 buffer 等长」——该问题可从 Partition 归约而来因此 NP-hard，ILP 在用户自定义 FSDP 包装产生上百个参数组时常超时。它的多项式 DP 启发式在全部实验里耗时**少于 0.3 秒**，且只在初始化时算一次。

### 2. TP 边界：让切分点落在瓶颈结构上

[[BOOST-MLSys26]] 把 TP chunk 的边界整体右移一个线性层：chunk 从 up-projection（`r×d`，column-parallel）开始，随后的 down-projection（`d×r`，row-parallel），夹在中间的操作在**切分后的激活**上执行。于是集合通信的载荷从 `[b, s, d]` 变成 `[b, s, r]`——相对 vanilla 低秩 TP 通信减少超过 5.7 倍，相对全秩 TP 也有 1.14 倍。

两个附带收益值得记：BTP 与 vanilla TP 的 FLOPs **完全相同**，差异全部来自利用率（LLaMA-7B 的 MLP 块上算术强度达 vanilla TP 的 2.5 倍）；而 vanilla 的 up-projection 会物化**未切分的完整激活**、每个 rank 只用自己那片，属于冗余分配与多余搬运，BTP 的布局天然避免。

代价是挪边界把 RMSNorm 推进了 chunk 中间，而归一化需要全局均值方差、是分片不安全的典型。BOOST 先给出朴素解（各 rank 算局部统计量再聚合，载荷 `[b,s,1]` 极小但调用次数多、延迟主导），真正的解是 **Online RMSNorm**：先局部归一化并记录 `rms_local`，把 GEMM 输出与 `rms_local` **合并进同一次 all-reduce**，最后用逐行校正因子 `rms_local / rms_global` 缩放归约结果。这与 [[Flashlight-MLSys26]] 把 stable softmax 改写成 online 形式是同一招：**把「依赖最终结果」改写成「依赖运行中的结果」**，从而让两趟变一趟。

### 3. 同步窗口：省的不是带宽而是被浪费的时间

[[DreamDDP-MLSys26]] 把层索引切成 H 个不相交子集，为每层赋予同步周期偏移 `Hl`：第 l 层只在 `r % H == Hl` 的迭代参与平均，其余迭代只做本地更新。一个周期内所有层各同步一次，**通信总量与全同步 LSGD 相同**——省下的不是带宽而是「被浪费掉的时间」，这点与直觉相反。

它的收敛性结论更反直觉：在 β-光滑、µ-强凸、梯度方差与范数有界、步长 `ηr = 4/(µ(a+r))`、`a > max{16κ, H}` 的条件下收敛率是 `O(1/R)`、与 S-SGD 同阶；而**偏差异常地变小而非变大**——全同步下偏差在一个周期后段被逐层放大，部分同步频繁消掉某些层的偏差反而抑制了放大效应（ResNet-18 / 32 workers 上部分同步的收敛速度明显快于全同步）。

重叠对象的选择是被显存逼出来的：与 FP 重叠能藏更多通信，但原地平均会破坏 FP/BP 的正确性，且 FP 通常比 BP 短；所以只在第 l 层 BP 结束后立刻发起该层参数同步，让它与第 `l−1 … 1` 层的 BP 重叠——这是唯一既正确又不加显存的窗口。调度搜索用三条性质剪枝（通信可完全隐藏就直接分配、当前集合连自身都藏不住就把该层推迟、当前集合为空必须至少放一层），把解空间上界压到 `O(2^min(L−H, H))`。

### 4. 弹性：精度一致性只在「只调 PP」时成立

[[FlexTrain-MLSys26]] 的结论是一条可直接当判据用的边界：**只调 PP 度时 loss 曲线与不扩容基线完全相同，调 DP 度则曲线分离**。原因在浮点归约顺序——它用表 1 区分了「数值一致但不保浮点加法顺序」与「逐位一致」两种强度。

支撑这套弹性的是三件事：把一次迭代（含多个 micro-batch）的 PP 执行建成 DAG（计算节点 + Send/Recv 节点，边上编码 micro-batch 与 model chunk 之间的顺序），训练中逐个节点记录执行耗时与显存变化量（在 Megatron 里用 Python context 包裹每个前向/反向/通信函数）；按拓扑序逐节点累加显存，超容量或预计完工时间超当前最优即剪枝；以及 **No-Op 层**把总层数凑成 PP 度的整数倍，从而不要求 PP 度整除层数。

No-Op 还顺手解决了 MTP（多 token 预测）的负载失衡：MTP 模块的计算与显存更重、全压在最后 stage 上，PP 度 3 或 4 时气泡明显；FlexTrain 把 No-Op 插到最后与倒数第三层，并把 Embedding 与 Cross-Entropy loss 迁移到这些空层上执行，从而在四个 stage 间重新配平。

### 5. 异构：把「最弱卡」从决定者变成参与者

[[Zorse-MLSys26]] 的三个动作共享一个目标——让不活跃的参数与激活离开 GPU。**交织 ministage**：层数按各组算力分配（例子里 8/4/8），不活跃的 ministage 参数下放到 CPU，GPU 上只保留当前与预取的两个；这与传统按 microbatch 交错的 1F1B 不同，后者若参数是分片的就必须为每个 microbatch 重新聚合。**交错优化器更新**：每个 ministage 的反向一结束就立刻做它的优化器步，梯度可立即释放、组内梯度平均的通信能塞进下一个 ministage 的计算窗口。**激活下放**：顺序执行「所有前向再所有反向」意味着所有 microbatch、所有层的层边界激活都要同时驻留（`B × L` 个 `S × H × D` 字节，小规模训练也能到数 GB），因此层边界激活也下放到 CPU。

异构 PP 的代价是 stage 间通信从一对一变成多对多重排。Zorse 按「本 stage 各 microbatch 的预计完成时间」与「下个 stage 各卡的剩余计算时间」配对：第 i 个完成的 microbatch 交给剩余运行时间第 i 高的卡，把工作量压向更空的卡。

[[HexiScale-MLSys26]] 走得更远，直接放弃对称性：每条流水线独立初始化 TP 组与层数，每个 stage 选一个**到相邻 stage 通信延迟最小**的 leader GPU，前向时 leader 把激活发给下一 stage 的 leader、后者在本地 TP 组内广播——于是「高带宽机器内部做 TP、低带宽机器只做 PP」成为合法配置。非对称梯度同步取**最小的梯度尺寸**为基准、把更大的梯度再切块到同一尺寸，在 DP 组的子集上同步。整体布局用 k-way 多层图划分（顶点权重是算力、边权是带宽，heavy edge matching 把高带宽的卡并到一起）加 top-k 贪心排 stage 顺序。

### 6. 并行组与调度模板：从编译期常量到运行期参数

前五个耦合面改的是「怎么切」，这一面改的是「切完能不能变」。三条证据指向同一件事：
- **骨架本身被做成可查询的接口**：[[FAST-NSDI26]] 不需要新的集合通信——Megatron 算接收计数与偏移时本来就要 all-gather `num_global_tokens_per_expert`，把这份全局计数直接当调度矩阵，于是“无需中心协调”落地；代价是它只能用于会物化流量矩阵的框架。
- **模板被重排而不是重写**：[[PipeMorph-NSDI26]] 在 Megatron + ZeroBubble 上把「warm-up 前向配额」当成可调参数（5.3K 行），因为它证明气泡率由 slackness 而非调度族决定；[[MuxTune-NSDI26]] 则因为 PEFT 前后向耗时接近，用一套**静态**模板就够（14K 行基于 Megatron + hook + CUTLASS kernel）。
- **并行组开始逐轮变**：[[RollPacker-NSDI26]] 的 rollout 侧 TP 按抢占计数翻倍/减半（约束在单机内）、训练侧仍用 Megatron 的固定 (TP,PP,CP)，于是“一份并行组活整个训练”在 RL 后训练里已经不成立。

这与前面 [[veScale-FSDP-MLSys26]]、[[FlexTrain-MLSys26]] 的结论是同一趋势的两层：前者改的是**分片布局**，后者改的是**并行度本身**，而 NSDI 这一批把两者都推到了「按轮次重算」。

---

## 三、判据与边界

1. **分片的收益必须扣掉 padding 与冗余物化**。[[veScale-FSDP-MLSys26]] 给出了最具体的边界：GPT-OSS 在 128 卡可训、**256 卡 OOM**——每参数均匀分片需要 padding，128 个 expert 摊到 256 卡使 AllGather buffer 实际翻倍。[[BOOST-MLSys26]] 的 3B 规模下全秩反快 25% 是同一现象的另一面。
2. **「并行度可任意改」是有条件的**。[[FlexTrain-MLSys26]] 明确指出精度一致性只在只调 PP 时成立；放宽到 DP+PP 可把 JCT 从 1.55–1.73× 提到最高 **2.27×**，但曲线不再一致。这与 [[Zorse-MLSys26]]、[[HexiScale-MLSys26]] 的工作直接冲突——**异构训练必然非对称切分 DP/TP，也就必然放弃逐位一致的归约顺序**，而这两篇都没有讨论这条代价。
3. **重叠窗口的正确性比重叠深度更重要**。[[DreamDDP-MLSys26]] 只在 BP 之后发起同步，因为与 FP 重叠会破坏正确性；[[Zorse-MLSys26]] 交错 ministage 后必须在「参数分片」与「为每个 microbatch 重新聚合」之间选择。两者的重叠收益都建立在一个明确的语义前提上，而不是更激进的调度。
4. **弹性收益要按混合作业算，而不是按弹性作业算**。[[FlexTrain-MLSys26]] 的关键对照是：弹性占比 20% 时归一化 JCT 降到 **0.578**，同时非弹性作业的归一化队列时间仍为 **0.997**；而 ElasticFlow 的贪心策略 JCT 水平相当，但非弹性作业队列时间比它长 **10%–65%**，因为它假设集群里全是弹性作业。
5. **异构的对照物必须对齐峰值算力**。[[HexiScale-MLSys26]] 把同构基线与异构实验的总峰值 FLOPS 对齐到几个百分点以内（1.36%、1.59%、4.67%），才敢报「MFU 差距最小 0.3%、平均 3.5%」；而它的对照是**以太网互联的同构基线**，同构 RDMA 基线明显更高——论文自己把差距归因于机器间约 0.7 GB/s 的互联。
6. **规划器误差要落在可决策的区间内**。[[Zorse-MLSys26]] 的规划 3 分钟内完成、延迟与显存模型误差都低于 10%；[[veScale-FSDP-MLSys26]] 的布局规划 <0.3 秒；[[HexiScale-MLSys26]] 的解析代价模型把网络延迟项也加进去，理由是异构环境下 micro-batch 多、NCCL 调用次数上升。三者都在说同一件事：**规划开销必须远小于它省下的时间**。
7. **下放的瓶颈会转移**。[[Zorse-MLSys26]] 的激活下放要求 **130 GB** host memory（其 AWS 8×A100 机器提供 1152 GB），每卡 PCIe 上行 16 GB/s 才使 CPU-GPU 传输不成为瓶颈；下放开销实测低于 3%。这条账在消费级节点上会立刻翻转。
8. **「一份模板伺奉整个训练」的前提正在失效**。[[PipeMorph-NSDI26]] 的重调度只在迭代边界发生、切换要排空流水线，作者自认与最优解仍差约 **5%**；[[RollPacker-NSDI26]] 的 TP 阈值（>1.05× 翻倍、连续四步零抢占减半）没有任何敏感性分析，且 TP 被限在单机内；[[MuxTune-NSDI26]] 的模板是静态的（因为 PEFT 前后向耗时接近），一旦任务混合里出现全参微调就不再成立。三者都在拿模板换开销，**换的频率上限由「重构一次要多久」决定**，而这个量三篇都没测。

---

## 四、关联

- [[Model-Parallelism]]：本页是那个概念页在「框架实现」这一侧的展开，五篇分别改动分片粒度、TP 边界、同步频率、弹性与异构。
- [[GPU-Collective-Communication]]：[[BOOST-MLSys26]] 的载荷从 `[b,s,d]` 变 `[b,s,r]`、[[DreamDDP-MLSys26]] 的层级同步、[[HexiScale-MLSys26]] 的 leader 广播都是集合通信语义的直接运用。
- [[Compute-IO-Overlap]]：[[DreamDDP-MLSys26]] 的重叠窗口与 [[Zorse-MLSys26]] 的交错优化器更新是同一目标的两个层次。
- [[Disaggregated-Serving]]：[[veScale-FSDP-MLSys26]] 的参数下放与 [[Zorse-MLSys26]] 的 CPU 下放在语义上接近 KV/参数的分层放置。
- [[Quantization]]：[[veScale-FSDP-MLSys26]] 的块量化与分片边界重合是本页最直接的「结构对齐」案例。
- [[PyTorch]]：[[veScale-FSDP-MLSys26]] 的 baseline 是 FSDP1/FSDP2 与 Megatron-FSDP，RaggedShard 作为 DTensor placement 复用 PyTorch 分布式栈。
- [[TPU]]：[[Charon-MLSys26]] 的并行 pass 直接对齐 Megatron 的 TP/PP/DP 语义，[[FlexTrain-MLSys26]] 的实现是 9000+ 行、构建在 Megatron 之上。
- [[LLM-RL-Training]]：[[DreamDDP-MLSys26]] 的收敛性证明与 [[FlexTrain-MLSys26]] 的精度一致性都属于「训练正确性」这一维。
- **NSDI 2026 相关论文**：[[FAST-NSDI26]]（复用 token 计数与 `all_to_all_single`）、[[PipeMorph-NSDI26]]（Megatron + ZeroBubble 上的 slackness 重排）、[[MuxTune-NSDI26]]（hTask 塞进同一份 1F1B）、[[RollPacker-NSDI26]]（Megatron v0.12.2 作训练器）、[[HeteCCL-NSDI26]]（TP 集合通信换成合成调度）。
- [[MLSys-2026]]：本页证据的出处索引。
