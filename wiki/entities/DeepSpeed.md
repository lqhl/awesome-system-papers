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

---

## 关联脉络

- **核心技术概念**：[[Model-Parallelism]]、[[GPU-Memory-Management]]、[[Compute-IO-Overlap]]、[[Long-Context-Inference]]、[[Pipeline-Parallelism]]、[[CPU-Offloading]]、[[Activation-Offloading]]、[[Sequence-Parallelism]]
- **相关系统与框架**：[[PyTorch-FSDP]]、[[Megatron-LM]]、[[Ulysses]]、[[RingAttention]]、[[Mobius]]、[[vLLM]]、[[FlashAttention]]
