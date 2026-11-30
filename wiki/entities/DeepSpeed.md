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

在 ATC 2026 论文集合中，DeepSpeed 既在消费级 PCIe 拓扑与百万上下文激活驻留场景下被作为核心基线与瓶颈剖析对象（[[RoundPipe-ATC26]]、[[HeadFlow-ATC26]]），也在大模型多卡及多智能体强化学习训练中承担参数、梯度与优化器状态切分底座（[[HeadFlow-ATC26]]、[[FlexMARL-ATC26]]）。

OSDI 2026 评估的是另一面：DeepSpeed 不再主要作为「组件」被复用，而是作为**整包机制**（ZeRO 式 DP + checkpoint-restart + 隐式初始化）被检验，结论是它把模型「放下」的能力仍不可替代，而把集群「用满」与「快速恢复」的能力已被 [[Hetu-v2-OSDI26]] 与 [[TrainMover-OSDI26]] 从结构上超越。

---

## ATC 2026 论文中的使用、对比与剖析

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

## ATC 2026 交互模式总览

| 论文 | 涉及 DeepSpeed 组件 | 交互角色 | 核心发现或集成机制 |
| :--- | :--- | :--- | :--- |
| [[RoundPipe-ATC26\|RoundPipe]] | ZeRO-2、ZeRO-Offload、ZeRO-Infinity | 对比基线与瓶颈对象 | 消费级 PCIe 拓扑上 DP All-Gather 占训练总耗时约 70%；RoundPipe 吞吐提升 1.48–2.16× |
| [[HeadFlow-ATC26\|HeadFlow]] | ZeRO-Offload、ZeRO-3、Ulysses SP、ZeRO | 对比基线 + 组合底座 | ZeRO-Offload 32K OOM、Ulysses 4B 24K 吞吐降 26.9%；24B 1M 训练与 4-way ZeRO 组合 |
| [[FlexMARL-ATC26\|FlexMARL]] | DeepSpeed v0.16.9（ZeRO-3） | 训练引擎底座 | 配合进程组按需重建与 `Set/Get` 状态换入换出支撑大规模 MARL 稀疏训练 |

## 在 OSDI 2026 论文中的角色总览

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

## 核心机制演进：从可组合底座到结构不适配

### 1. 端到端地位下降：ATC 的「瓶颈但可组合」变成 OSDI 的「三场景均最慢」

ATC 2026 对 DeepSpeed 的判断是双面的：[[RoundPipe-ATC26]] 证明 ZeRO-Offload/Infinity 在消费级 PCIe 上使 DP All-Gather 占训练总时间约 **70%**，但 [[HeadFlow-ATC26]] 同时把它当作**正交组合底座**（Mistral-24B 1M 上下文靠 SP2 + 4-way ZeRO 才跑得起来），[[FlexMARL-ATC26]] 则直接以 ZeRO-3 为训练引擎。OSDI [[Hetu-v2-OSDI26]] 给出的三个场景里，DeepSpeed 均为最慢：同构 32B **11.41 s**（比 Megatron 9.54 慢 **19.6%**）、70B 异构 **29.59 s**（HSPMD 15.13，约 **2×**）、32K 混合长度 **36.52 s**（HSPMD 12.56，约 **2.9×**）。

口径警告：Hetu v2 为支持免重启恢复而在所有对比系统中**禁用了 ZeRO-1**，因此这组数字不能读作「DeepSpeed 比 HSPMD 慢 2–3×」，而应读作「ZeRO 式 DP + checkpoint-restart 这一整包机制与异构/弹性场景结构性不匹配」。反过来 Hetu v2 也承认同构下自己比 Megatron 慢约 **3%**，说明基线并非被刻意弱化。

### 2. ZeRO 的代价被首次单独定价

ATC 中 ZeRO 的代价是隐式的（[[RoundPipe-ATC26]] 的 70% 通信占比、[[HeadFlow-ATC26]] 的 32K OOM 与 66.4 GiB 粗粒度卸载）。OSDI 给出一个可直接引用的数字：为与 Oobleck 对齐弹性能力而**禁用 ZeRO-1**，32B 模型每步从 **6.05 s 退化到 6.91 s（约 15%）**（[[Hetu-v2-OSDI26]] 附录 C.3）。这是本届唯一把「ZeRO 换来的显存节省」反过来标成「弹性税」的度量，且它与 ATC [[HeadFlow-ATC26]] 的结论互补：ZeRO 的价值随**显存紧张程度**上升，弹性价值随**故障频率**上升，两者在同一集群里互相抵消。

### 3. 恢复路径上的结构负债

[[TrainMover-OSDI26]] 对 DeepSpeed 的批评不是性能而是**可拆分性**：(a) 初始化步骤分散在 PyTorch、NCCL、CUDA 各层且隐式触发（内存布局特化与 fused kernel 只在真数据到来时生效），PP 训练下还因 stage 间 P2P 依赖而串行，无法单独调用；(b) ZeRO 类分布式优化器无冗余，非预期故障只能回落到远端 checkpoint，把延迟推回 [[Chen-Pretrain-DataPipeline-OSDI26]] 讨论的 I/O 慢路径。这两点直接反转了 ATC「ZeRO 与上层系统正交兼容」的判断：**稳态正交，故障态串行**——正交兼容的前提是「只增显存收益、不增恢复成本」，而后者在 OSDI 被证实不成立。

### 4. 与编译器侧优化的显存预算冲突

[[GraCE-OSDI26]] 的 CGCT 会把 CPU 张量/标量迁到 GPU 以使其可被 CUDA Graph 捕获，作者自己指出这会**永久增加显存占用**，对依赖 ZeRO-Offload 或 weight offloading 才能放下的模型可能直接 OOM，且未给出回退策略；Parameter Indirection 虽使重放期峰值显存降低 **15%**，但前提是不再为输入保留静态占位符。两篇 OSDI 工作因此构成一个未被实验验证的张力：**发射开销优化与状态卸载在显存预算上互斥**，而两边都没在对方的测试床上跑过。

### 5. 仍然不可替代的部分

DeepSpeed 在 OSDI 2026 的价值集中在**组件而非整机**：Ulysses SP 仍是 [[Wang-Hybrid-MoE-Serving-OSDI26]] zigzag CP 的基础；ZeRO 作为「把状态挤出 GPU」的思想母体被 [[Cocoon-OSDI26]] 延伸到噪声历史；[[OpGuard-OSDI26]] 把它当作跨栈对齐能力的检验床（10 个开源 issue 定位 8 个）；[[DrsNAS-OSDI26]] 甚至只用它统计 #FLOPs。这与 ATC 的 [[FlexMARL-ATC26]]（直接以 v0.16.9 ZeRO-3 为引擎）一致：**当目标是「把模型放下」时 DeepSpeed 仍是默认选项；当目标是「把集群用满」时它已不是**。

---

## 关联脉络

- **核心技术概念**：[[Model-Parallelism]]、[[GPU-Memory-Management]]、[[Compute-IO-Overlap]]、[[Long-Context-Inference]]、[[Pipeline-Parallelism]]、[[CPU-Offloading]]、[[Activation-Offloading]]、[[Sequence-Parallelism]]
- **相关系统与框架**：[[PyTorch-FSDP]]、[[Megatron-LM]]、[[Ulysses]]、[[RingAttention]]、[[Mobius]]、[[vLLM]]、[[FlashAttention]]
- **OSDI 2026 相关论文**：[[Hetu-v2-OSDI26]]、[[TrainMover-OSDI26]]、[[GraCE-OSDI26]]、[[BatchGen-OSDI26]]、[[OpGuard-OSDI26]]、[[Kareus-OSDI26]]、[[Cocoon-OSDI26]]、[[Tessera-OSDI26]]、[[Wang-Hybrid-MoE-Serving-OSDI26]]、[[DrsNAS-OSDI26]]
