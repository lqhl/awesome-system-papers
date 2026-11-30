---
type: entity
title: DeepSpeed
kind: framework
aliases: ["DeepSpeed"]
tags: [distributed-training, zero, cpu-offloading, sequence-parallelism, llm-training]
updated: 2026-11-30
---

# DeepSpeed

**DeepSpeed** 是主流的大规模深度学习分布式训练优化框架，其核心能力围绕 **ZeRO（Zero Redundancy Optimizer）** 系列状态分片、CPU/NVMe 异构内存卸载（**ZeRO-Offload**、**ZeRO-Infinity**）以及长上下文序列并行（**Ulysses Sequence Parallelism**）构建，常作为大模型微调、长序列训练与强化学习后训练的底层参数/优化器管理底座与性能对比基线。

在消费级 PCIe 拓扑与百万上下文激活驻留场景下，它既是核心基线与瓶颈剖析对象（[[RoundPipe-ATC26]]、[[HeadFlow-ATC26]]），也在大模型多卡及多智能体强化学习训练中承担参数、梯度与优化器状态切分底座（[[FlexMARL-ATC26]]）。

之后一组工作评估的是另一面：DeepSpeed 不再主要作为「组件」被复用，而是作为**整包机制**（ZeRO 式 DP + checkpoint-restart + 隐式初始化）被检验，结论是它把模型「放下」的能力仍不可替代，而把集群「用满」与「快速恢复」的能力已被 [[Hetu-v2-OSDI26]] 与 [[TrainMover-OSDI26]] 从结构上超越。

MLSys 2026 的七篇论文则把 DeepSpeed 当作**可逐个接管的子系统集合**：显存配置空间的搜索（[[ProTrain-MLSys26]]）、优化器步的非冗余化（[[PyLO-MLSys26]]）、分片格式与 buffer 布局（[[veScale-FSDP-MLSys26]]）、ZeRO 与 DP 的正交性（[[DP-ZeRO-MLSys26]]）、弹性维度里哪一维精度无损（[[FlexTrain-MLSys26]]）、异构下的 ZeRO-2/ZeRO-3 二选一（[[Zorse-MLSys26]]）以及低秩架构的 TP 边界（[[BOOST-MLSys26]]）。它们合起来指向同一个判断：**DeepSpeed 的「旋钮组合」与「固定分片」两层都正在被外部化**。

NSDI 2026 的两篇则把 DeepSpeed 当作**被就地改写的部署底座**，且都停在 ZeRO-1 这个共同前提上：[[MoEvement-NSDI26]] 在 v0.16 上把 checkpoint 粒度切到「可独立重放的算子」，并明确只在 ZeRO-1 的算子边界成立；[[Symi-NSDI26]] 在 ZeRO-1 之上把优化器状态整体搬进宿主机内存、逐迭代重排专家副本。两篇合起来把「ZeRO 用显存换通信」这笔账再拆一层：被搬走的不一定是优化器状态本身，也可以是它的**位置**。

---

## 复用形态：分片底座、卸载基线与序列并行

### 1. [[RoundPipe-ATC26]]：消费级 PCIe 拓扑下的 DP Offloading 瓶颈剖析

- **评测角色**：[[RoundPipe-ATC26]] 在 8× RTX 4090（24 GB，PCIe 4.0 32 GB/s）与 8× A800 SXM（仅走 PCIe）服务器上，以 **DeepSpeed ZeRO-2** 与 **ZeRO-Infinity** 作为数据并行（DP）及 CPU Offloading 代表基线，覆盖 Qwen3-1.7B 至 Qwen3-32B 全参微调及 Qwen3-235B-A22B LoRA 微调（§5.1）。
- **核心批判（§2.2）**：基于数据并行的 ZeRO-Offload / ZeRO-Infinity 在每层前向与反向计算期间均需跨 GPU 执行 All-Gather 等集合通信。在带宽不足 NVLink 20% 且存在 Root Complex 争用的消费级多卡 PCIe 环境下，该集合通信开销可占训练总时间的**约 70%**，成为端到端吞吐的主要瓶颈。
- **对比结果（§5.2–§5.4）**：[[RoundPipe-ATC26]] 改用无状态执行工作池与点对点主机内存按需加载以消除 DP 集合通信，在 8× RTX 4090 上较包括 DeepSpeed 在内的最快基线取得 **1.48–2.16×** 端到端吞吐提升（同步变体为 **1.15–1.63×**）、**4.7–7.3×** 最大可训练序列长度扩展，并将每十亿 tokens 训练成本降低 **30%–53%**。

### 2. [[HeadFlow-ATC26]]：长上下文基线对照与大模型正交训练底座

[[HeadFlow-ATC26]] 在长上下文训练场景下与 DeepSpeed 同时存在**基线对比**与**系统组合**两层关系：

- **作为卸载与序列并行基线（§2.3、§9.2–§9.3、§9.9）**：
  - **ZeRO-Offload 显存极限**：在 4× A800-80G 上训练 Qwen3-8B 时，ZeRO-Offload 在 **32K** 上下文即触发 OOM，而 HeadFlow 通过头组级分级驻留可扩展至 **512K**（§9.2）。在数值无损性验证中，HeadFlow 在 Qwen3-8B 512K 下的训练 loss 与 ZeRO-Offload 重合收敛至 **0.420**（前向与反向梯度余弦相似度均达 **99.99%**，§9.9）。
  - **Ulysses Sequence Parallelism（SP）通信代价**：Ulysses SP 将全员集合通信（All-to-All）引入注意力计算关键路径；在 4B 模型、24K 上下文、8× A800 下，Ulysses SP 使单卡吞吐下降 **26.9%**（§2.3）。在 4× A800 64K Qwen3-8B 训练中，HeadFlow 达到 **6742 tokens/s**，超越最优 Ulysses SP **1.34×**，且 SP/CP 在超过 64K 后 OOM（§9.2）。
  - **粗粒度卸载配合 ZeRO-3 的显存开销**：在 H20 上以 Llama 3 8B + ZeRO-3 对比卸载粒度时，层/注意力粗粒度卸载在 16K 下预留显存高达 **66.4 / 64.3 GiB**，而 HeadFlow 仅需 **34.2 GiB**；至 32K 时仅 HeadFlow 可运行（**6138 tokens/s/GPU**，显存 **35.9 GiB**，§9.3）。
- **作为大模型多卡训练底座（§7.5、§8、§9.2）**：
  - HeadFlow 专注管理注意力头组激活与 FFN token 分块卸载/重算，不重复实现参数切分，在架构上正交兼容 DeepSpeed / ZeRO 与 FSDP。
  - 在 8× H20-96G 上训练 **Mistral-24B** 百万（**1M**）上下文时，HeadFlow 与 **SP2 + 4-way ZeRO** 组合运行以分担参数、梯度与优化器显存，在 256K 上下文较最优 SP 提速 **1.33×**，并在 512K 与 1M 长度下成为唯一可行的训练方案（§9.2）。

### 3. [[FlexMARL-ATC26]]：多智能体 RL 训练引擎后端

- **工程集成（§3、§8）**：[[FlexMARL-ATC26]] 的 Training Engine 基于 **DeepSpeed v0.16.9（ZeRO-3）** 与 `vLLM v0.9.1`、`openYuanrong` 构建，部署于 48 节点 Ascend NPU 集群以支撑 14B/32B 模型的多智能体 GRPO 训练。
- **弹性调度张力（§7.1–§7.2、§9.6）**：为匹配多智能体执行图中策略训练阶段的稀疏激活特征，FlexMARL 采用「挂起即销毁」策略回收空闲 Agent 的 HBM，并在恢复时重新拉起 ZeRO-3 进程组与通信域，结合位置无关 `Set/Get` 原语换入参数与优化器状态（32B 模型总换入换出延迟约 **11 s**）。

---

## 集成位置对照：底座、基线、正交组合与谱系引用

| 论文 | 涉及 DeepSpeed 组件 | 交互角色 | 核心发现或集成机制 |
| :--- | :--- | :--- | :--- |
| [[RoundPipe-ATC26\|RoundPipe]] | ZeRO-2、ZeRO-Offload、ZeRO-Infinity | 对比基线与瓶颈对象 | 消费级 PCIe 拓扑上 DP All-Gather 占训练总耗时约 70%；RoundPipe 吞吐提升 1.48–2.16× |
| [[HeadFlow-ATC26\|HeadFlow]] | ZeRO-Offload、ZeRO-3、Ulysses SP、ZeRO | 对比基线 + 组合底座 | ZeRO-Offload 32K OOM、Ulysses 4B 24K 吞吐降 26.9%；24B 1M 训练与 4-way ZeRO 组合 |
| [[FlexMARL-ATC26\|FlexMARL]] | DeepSpeed v0.16.9（ZeRO-3） | 训练引擎底座 | 配合进程组按需重建与 `Set/Get` 状态换入换出支撑大规模 MARL 稀疏训练 |

## 检验形态：整包机制在异构、弹性与恢复场景下的失配

| 论文 | 关系 | 涉及组件 | 核心发现与量化结果 |
|---|---|---|---|
| [[Hetu-v2-OSDI26]] | 性能基线（三类场景均最慢） | ZeRO-1（弹性场景禁用）、offload、checkpoint-restart | 同构 16×H800 上 32B 每步 **11.41 s**（Megatron 9.54、HSPMD 9.82）；70B 异构 **29.59 s** vs HSPMD 15.13；混合长度 32K **36.52 s** vs 12.56；checkpoint-restart **69.63–95.37 s** |
| 同上（消融） | ZeRO 代价的首次单独定价 | 禁用 ZeRO-1 | 为支持免重启恢复，HSPMD 与 Oobleck 均禁用 ZeRO-1：32B 每步由 **6.05 s 退化到 6.91 s**（约 **15%**，附录 C.3） |
| [[TrainMover-OSDI26]] | 恢复路径上的结构负债 | 隐式初始化 + ZeRO 无冗余 | 初始化分散在 PyTorch/NCCL/CUDA 各层且无法单独调用；ZeRO 类分布式优化器无冗余，非预期故障必须回落远端 checkpoint；框架初始化 4.45 分钟中 checkpoint 加载占 **35.1%** |
| [[GraCE-OSDI26]] | 与编译器优化存在显存预算冲突 | CGCT（把 CPU 张量搬到 GPU）、Parameter Indirection | CGCT 永久增加显存占用，作者明确警告对依赖 ZeRO-Offload / weight offloading 的模型可能直接 OOM；PI 虽使重放期峰值显存降低 **15%**，但无受限场景回退策略 |
| [[BatchGen-OSDI26]] | 卸载基线之一 | ZeRO 式状态卸载作为对照 | 卸载对照中最强基线为 FlexGen/MoE-Lightning，DeepSpeed 未被列为最强项；BatchGen 单张 A5000（24 GB）上相对最强卸载基线最高 **9.6×** |
| [[OpGuard-OSDI26]] | 跨栈对齐的检验床 | DeepSpeed 作为开源评测对象 | 10 个真实 issue（Megatron-LM、DeepSpeed、GPT-NeoX、HuggingFace）中 **8/10** 精确定位，含 4 个长期未解；生产 20 起故障全部定位到责任算子 |
| [[Kareus-OSDI26]] | 谱系前驱（概念引用） | DeepSpeed Domino（nanobatching） | 将 Domino 归入「缩短迭代时间以降静态能耗」的 nanobatching 谱系，与 Perseus 的频率缩放正交，二者叠加仍有剩余空间 |
| [[Cocoon-OSDI26]] | 同源思想的延伸对象 | ZeRO / ZeRO-Offload / ZeRO-Infinity | 把「挤出 GPU」的对象从优化器状态换为噪声历史，与 checkpointing 共享「按带宽与容量剖面划分」的方法论（§8） |
| [[Wang-Hybrid-MoE-Serving-OSDI26]] | 组件复用（SP） | DeepSpeed-Ulysses | 作为 zigzag context parallel 的实现基础之一，与 StripedAttention/ring-flash-attention 并列（§3） |
| [[Tessera-OSDI26]] | 谱系对照（概念引用） | DeepSpeed-MoE | 被归为「系统级自适应负载均衡」路线，与 Tessera「不精确均衡 token、而是吸收空洞」的立场对立（§5） |
| [[MoEvement-NSDI26]] | 被改写为稀疏检查点底座 | DeepSpeed v0.16 + ZeRO-1 + `PipelineModule` | 每个专家是一个可独立快照的算子；10 分钟 MTBF 下 ETTR **0.951–0.964**（Gemini 0.728）；代价：FSDP/ZeRO-3 下前提不成立 |
| [[Symi-NSDI26]] | 被改写为优化器状态外移底座 | ZeRO-1 优化器切分 + 专家并行骨架 | 优化器状态均匀切到宿主机内存、副本逐迭代重排，通信只多 **1.52%**；达 loss 4.0 快 **30.5%** |

## 边界接管：自动内存、优化器步、分片格式与检查点粒度

### 1. 显存配置空间从「18 个以上旋钮」变成搜索问题（[[ProTrain-MLSys26]]）

[[ProTrain-MLSys26]] 把批判落在参数面上：仅 DeepSpeed 就暴露 **18 个以上**可调参数，横跨 ZeRO 分片、tensor swapping 与梯度检查点，且彼此耦合——`stage3_max_reuse_distance` 会在 GPU 上缓存刚用过的参数，`stage3_max_live_parameters` 限制常驻参数总量，激进缓存吃掉参数预算后留给预取的余量不足，前向反被拖住（§1）。代价被量化得很具体：10B GPT-2 在 RTX 3090 上用默认配置只用到 **35.6%** 显存，且比调优后慢 **1.18×**；为 3090 调好的配置在 A100 上跑不满，为 A100 调好的在 3090 上直接 OOM。

ProTrain 的做法是把 ZeRO 分片、张量换出、梯度检查点统一进一个结构化配置空间（8 个参数，其中 4 个预确定、4 个搜索），并用一次 profiling 建立的代价模型搜索。结果：单张 3090 训 34B、四张 37B，比 DeepSpeed 的最大可训规模大 **2.35×**；四张 3090 吞吐高 **1.77–2.71×**，四张 A100 相对 DeepSpeed 高 **1.85×**，175B GPT（4 节点 16×A100）高 **2.58×**。代价模型的运行时间与显存误差都在 **4%** 以内，profiling 3.09–5.38 s，搜索平均 0.06 s。这条把 DeepSpeed 的角色从「框架」变成「配置空间的超集」：ProTrain 的能力边界就是把它的旋钮全部打开再自动搜。

### 2. 优化器步与分片状态的重新分摊（[[PyLO-MLSys26]]、[[DP-ZeRO-MLSys26]]）

[[PyLO-MLSys26]] 捕捉了一个 ZeRO 没覆盖的角落：逐坐标优化器（Adam）让所有卡冗余算一遍优化器步是合理的，但学习型优化器每步计算很重，冗余就变成浪费。它把一次 all-reduce 拆成 **reduce-scatter 梯度 → 各卡非冗余地算自己那份优化器步 → all-gather 参数**，在 4×H100 / 125M transformer 上 small fc lopt 省 **31.86 ms**、VeLO 省 **18.96 ms**，相对 Adam 的单步开销降到 **9%** 与 **13%**。它同时指出：若将来做 ZeRO 式分片状态，昂贵的 all-to-all 可以用「只传 `d_feat` 个标量的分布式归一化」替代——这是对 ZeRO 通信模型的一个反向提案。

[[DP-ZeRO-MLSys26]] 则利用一个正交性：**DP 只改反向传播，ZeRO 改的是模型状态的分布方式**，两者作用在不同维度上，因此可以不动 DP 数学而把 DP 嵌进 ZeRO 的每一段。它在 DeepSpeed（默认）与 FSDP 两种实现上验证，ViT-Gigantic（1.8B）上 DP-ZeRO1 的吞吐是标准 ZeRO 的 **83%**、DP-ZeRO3 升到 **95–97%**；对照物非隐私的 DataP 在 80 GB 显存下最多约 5B 参数且与卡数无关。最可操作的一条细节是：混合精度必须**关掉 loss scaling**，因为 DP 的 per-sample 裁剪因子本身就是缩放，再缩一次会过度缩小梯度（ViT-large + CIFAR100 的真例）。

### 3. 分片格式：元素级与行级的两端都不够（[[veScale-FSDP-MLSys26]]）

[[veScale-FSDP-MLSys26]] 把矛头对准格式本身：DeepSpeed 与 FSDP1 的元素级切分丢掉了张量的形状与步长，非逐元素算子（Muon、Shampoo 这类必须在原始 2D 矩阵上更新的优化器，以及块量化）直接失效；Megatron-FSDP 的行级均匀切分则无法保证与量化块边界对齐。此外 DeepSpeed 与 FSDP1 依赖 PyTorch 隐式的 `record_stream`，释放时机不确定、缓存分配器无法复用，峰值 reserved memory 因此膨胀约 **20%**。RaggedShard 把分片粒度做成新的 placement，块边界天然对齐，MoE 上端到端高 **11–66%**、峰值显存降 **16–30%**；消融里「关掉 RaggedShard」被记为 **N/A**——不是变慢，而是写不出 8-bit Adam。这是本页唯一一个「DeepSpeed 的抽象不是低效而是表达力不足」的证据。

### 4. 弹性、异构与低秩：三种让 ZeRO 定价失真的外部条件

- **弹性维度与浮点顺序（[[FlexTrain-MLSys26]]）**：现有弹性方案在卡数变化时按比例缩 DP 度，改变了浮点累加顺序，于是不同资源配比下精度不同；PP 是唯一「改并行度但不改单层算子顺序」的维度。FlexTrain 因此以 PP 为主弹性维度，插 No-Op 层使 PP 度可为任意整数，JCT 加速 **1.55–1.73×**（放宽一致性改用 DP+PP 时最高 **2.27×**），且非弹性作业的归一化队列时间仍为 **0.997**。它把「精度一致」与「数值一致但不保加法顺序」区分为两档（表 1 的三角符号），这恰好是 [[Hetu-v2-OSDI26]] 那组「禁用 ZeRO-1 换弹性」定价的上游解释。
- **异构下的二选一被解耦（[[Zorse-MLSys26]]）**：`PP + ZeRO-3` 每 microbatch 每层 AllGather 一次参数、通信量随 microbatch 数线性放大；`PP + ZeRO-2` 每层每趟只取一次参数但参数常驻显存，于是 V100 算力是 T4 的三倍多却因显存相同而卡住整条流水线。Zorse 把取参数的频次与 microbatch 数解耦（ministage 交织），使通信量贴近 ZeRO-2、显存随 ministage 数趋近 ZeRO-3；最大交错下显存降 **40%** 而吞吐只降 **20%**，相对 baseline 最高 **3×**。实现细节上有一条值得记：跨 group 的 PP 必须用非阻塞 GLOO P2P，因为 NCCL 的阻塞式 P2P 在异构 PP 的环形依赖下会死锁。
- **低秩架构的 TP 边界（[[BOOST-MLSys26]]）**：它明确把 ZeRO/FSDP 一类冗余消除工作划为「互补」，只动 TP；同时也记录了 vanilla 低秩 TP 的反常：到 3B 且用 2 卡以上时，**全秩 TP 反而比 vanilla 低秩 TP 快约 25%**，低秩省下的 FLOPs 被额外集合通信与低算术强度吃掉。

| 论文 | 接管的子系统 | 与 DeepSpeed 的关系 | 关键量化结果 |
|---|---|---|---|
| [[ProTrain-MLSys26\|ProTrain]] | 显存配置空间的搜索 | 把 18 个以上旋钮收成 8 个参数并自动搜 | 单卡 3090 训 34B，最大规模比 DeepSpeed 大 2.35×；吞吐 1.77–2.71×；175B 多节点高 2.58× |
| [[PyLO-MLSys26\|PyLO]] | 优化器步的非冗余化 | 用 reduce-scatter + all-gather 替代冗余步 | 单步开销降到 Adam 的 9%（small fc lopt）与 13%（VeLO） |
| [[DP-ZeRO-MLSys26\|DP-ZeRO]] | DP 与 ZeRO 的正交组合 | 在 DeepSpeed 与 FSDP 上各插一层反向钩子 | ViT-Gigantic 上 ZeRO1 83% → ZeRO3 95–97%；需关掉 loss scaling |
| [[veScale-FSDP-MLSys26\|veScale-FSDP]] | 分片格式与 buffer 布局 | 判定元素级切分丢失语义、`record_stream` 抬高显存 | MoE 端到端高 11–66%；峰值显存降 16–30%；关掉 RaggedShard 则写不出 8-bit Adam |
| [[FlexTrain-MLSys26\|FlexTrain]] | 弹性维度选择 | DP 度变化必改浮点累加顺序，PP 不改 | JCT 1.55–1.73×（DP+PP 最高 2.27×）；非弹性作业队列时间 0.997 |
| [[Zorse-MLSys26\|Zorse]] | 参数取用频次与显存占用 | 解耦 ZeRO-2 与 ZeRO-3 的取舍 | 最大交错显存降 40%、吞吐降 20%；相对 baseline 最高 3× |
| [[BOOST-MLSys26\|BOOST]] | 低秩架构的 TP 边界 | 明确划为互补，只动 TP | 通信时间比全秩 TP 快最多 8%；3B+2 卡上全秩反比 vanilla 低秩快约 25% |

### 5. 检查点粒度与优化器放置（[[MoEvement-NSDI26]]、[[Symi-NSDI26]]）

两者都改了 DeepSpeed 内部的一个数据结构，而不是加一层包装：

- **把「可快照单元」从整个状态改成算子**：[[MoEvement-NSDI26]] 把每个专家、非专家算子与门控当作独立单元，每次迭代只写一部分完整状态、其余只写 FP16 计算权重（2 字节 vs 12 字节），窗口覆盖所有算子恰好一次，因此单次快照比稠密小约 **55%**、I/O 完全被计算掩盖；恢复时用「加载 + 重放」把旧快照补齐，frozen 算子用 `torch.no_grad()` 跳过权重梯度。代价是它的前提很窄：**每个专家的参数与优化器状态必须完整落在一张卡上**，这在 FSDP / ZeRO-3 下不成立，因此它实际上只适用于 ZeRO-1。
- **把优化器状态从跟随专家副本改成跟随整个集群**：[[Symi-NSDI26]] 把优化器状态均匀切分到宿主机内存、专家副本按上一迭代热度逐迭代重排；「不额外搬数据」的论证建立在「优化器步后反正要发权重」上。与 [[Zorse-MLSys26]] 的思路形成对照：Zorse 用 ministage 交织把「取参数频次」与「microbatch 数」解耦，Symi 把「状态位置」与「副本位置」解耦——两者拆的都不是 ZeRO 的通信量，而是它的**耦合关系**。

两篇的局限也相同：都把 PCIe 与宿主机内存带宽当常数（[[Symi-NSDI26]] 自己承认观察到 PCIe 高利用率与 host fetch 抖动），且都不在 FSDP/ZeRO-3 这个最主流形态上验证。

## 核心机制演进：从可组合底座到结构不适配

### 1. 端到端地位：从「瓶颈但可组合」到「三场景均最慢」

这一层判断是双面的：[[RoundPipe-ATC26]] 证明 ZeRO-Offload/Infinity 在消费级 PCIe 上使 DP All-Gather 占训练总时间约 **70%**，但 [[HeadFlow-ATC26]] 同时把它当作**正交组合底座**（Mistral-24B 1M 上下文靠 SP2 + 4-way ZeRO 才跑得起来），[[FlexMARL-ATC26]] 则直接以 ZeRO-3 为训练引擎。[[Hetu-v2-OSDI26]] 给出的三个场景里，DeepSpeed 均为最慢：同构 32B **11.41 s**（比 Megatron 9.54 慢 **19.6%**）、70B 异构 **29.59 s**（HSPMD 15.13，约 **2×**）、32K 混合长度 **36.52 s**（HSPMD 12.56，约 **2.9×**）。

口径警告：Hetu v2 为支持免重启恢复而在所有对比系统中**禁用了 ZeRO-1**，因此这组数字不能读作「DeepSpeed 比 HSPMD 慢 2–3×」，而应读作「ZeRO 式 DP + checkpoint-restart 这一整包机制与异构/弹性场景结构性不匹配」。反过来 Hetu v2 也承认同构下自己比 Megatron 慢约 **3%**，说明基线并非被刻意弱化。

### 2. ZeRO 的代价被首次单独定价

ATC 期间 ZeRO 的代价是隐式的（[[RoundPipe-ATC26]] 的 70% 通信占比、[[HeadFlow-ATC26]] 的 32K OOM 与 66.4 GiB 粗粒度卸载）。之后有一个可直接引用的数字：为与 Oobleck 对齐弹性能力而**禁用 ZeRO-1**，32B 模型每步从 **6.05 s 退化到 6.91 s（约 15%）**（[[Hetu-v2-OSDI26]] 附录 C.3）。这是目前唯一把「ZeRO 换来的显存节省」反过来标成「弹性税」的度量，且它与 [[HeadFlow-ATC26]] 的结论互补：ZeRO 的价值随**显存紧张程度**上升，弹性价值随**故障频率**上升，两者在同一集群里互相抵消。[[FlexTrain-MLSys26]] 把这笔账往上提了一层：它还不仅是性能损失，而是**改变浮点累加顺序**带来的精度不可比（DP 度一变就会发生），因此弹性实际上只有 PP 一个无损维度。

### 3. 恢复路径上的结构负债

[[TrainMover-OSDI26]] 对 DeepSpeed 的批评不是性能而是**可拆分性**：(a) 初始化步骤分散在 PyTorch、NCCL、CUDA 各层且隐式触发（内存布局特化与 fused kernel 只在真数据到来时生效），PP 训练下还因 stage 间 P2P 依赖而串行，无法单独调用；(b) ZeRO 类分布式优化器无冗余，非预期故障只能回落到远端 checkpoint，把延迟推回 [[Chen-Pretrain-DataPipeline-OSDI26]] 讨论的 I/O 慢路径。这两点直接反转了「ZeRO 与上层系统正交兼容」的判断：**稳态正交，故障态串行**——正交兼容的前提是「只增显存收益、不增恢复成本」，而后者被证实不成立。[[Zorse-MLSys26]] 从另一侧提出同一个问题的可解版本：参数取用频次不必与 microbatch 数绑定，于是 ZeRO-2 的通信量与 ZeRO-3 的显存占用可以在同一个调度里按 ministage 数连续调节。

### 4. 与编译器侧优化的显存预算冲突

[[GraCE-OSDI26]] 的 CGCT 会把 CPU 张量/标量迁到 GPU 以使其可被 CUDA Graph 捕获，作者自己指出这会**永久增加显存占用**，对依赖 ZeRO-Offload 或 weight offloading 才能放下的模型可能直接 OOM，且未给出回退策略；Parameter Indirection 虽使重放期峰值显存降低 **15%**，但前提是不再为输入保留静态占位符。两篇 OSDI 工作因此构成一个未被实验验证的张力：**发射开销优化与状态卸载在显存预算上互斥**，而两边都没在对方的测试床上跑过。

### 5. 仍然不可替代的部分

DeepSpeed 在成熟栈上的价值集中在**组件而非整机**：Ulysses SP 仍是 [[Wang-Hybrid-MoE-Serving-OSDI26]] zigzag CP 的基础；ZeRO 作为「把状态挤出 GPU」的思想母体被 [[Cocoon-OSDI26]] 延伸到噪声历史；[[OpGuard-OSDI26]] 把它当作跨栈对齐能力的检验床（10 个开源 issue 定位 8 个）；[[DrsNAS-OSDI26]] 甚至只用它统计 #FLOPs。这与 [[FlexMARL-ATC26]]（直接以 v0.16.9 ZeRO-3 为引擎）一致：**当目标是「把模型放下」时 DeepSpeed 仍是默认选项；当目标是「把集群用满」时它已不是**。MLSys 2026 的七篇进一步缩小了这个边界：连「把模型放下」这层也出现了外部化的竞争者——[[ProTrain-MLSys26]] 把旋钮搜索搬走，[[veScale-FSDP-MLSys26]] 把分片格式换掉，[[DP-ZeRO-MLSys26]] 则证明 ZeRO 的分片机制可以被另一条正交需求（DP）直接嵌合而不损失效率。

---

## 关联脉络

- **核心技术概念**：[[Model-Parallelism]]、[[GPU-Memory-Management]]、[[Compute-IO-Overlap]]、[[Long-Context-Inference]]、Pipeline-Parallelism、CPU-Offloading、Activation-Offloading、Sequence-Parallelism
- **相关系统与框架**：PyTorch-FSDP、Megatron-LM、Ulysses、RingAttention、Mobius、[[vLLM]]、[[FlashAttention]]
- **MLSys 2026 相关论文**：[[ProTrain-MLSys26]]、[[PyLO-MLSys26]]、[[DP-ZeRO-MLSys26]]、[[veScale-FSDP-MLSys26]]、[[FlexTrain-MLSys26]]、[[Zorse-MLSys26]]、[[BOOST-MLSys26]]
- **OSDI 2026 相关论文**：[[Hetu-v2-OSDI26]]、[[TrainMover-OSDI26]]、[[GraCE-OSDI26]]、[[BatchGen-OSDI26]]、[[OpGuard-OSDI26]]、[[Kareus-OSDI26]]、[[Cocoon-OSDI26]]、[[Tessera-OSDI26]]、[[Wang-Hybrid-MoE-Serving-OSDI26]]、[[DrsNAS-OSDI26]]
- **NSDI 2026 相关论文**：[[MoEvement-NSDI26]]（v0.16 + ZeRO-1 上的 per-operator checkpoint）、[[Symi-NSDI26]]（ZeRO-1 上的优化器状态外移与逐迭代专家重排）。
