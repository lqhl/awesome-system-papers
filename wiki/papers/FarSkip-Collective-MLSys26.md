---
type: paper
title: FarSkip-Collective：解除 MoE 阻塞通信
full_title: "FarSkip-Collective: Unhobbling Blocking Communication in Mixture of Experts Models"
venue: MLSys
year: 2026
source_pdf: "[[698d51a19d8a121ce581499d7b701668.pdf]]"
source_md: "[[698d51a19d8a121ce581499d7b701668.md]]"
tags: [moe, expert-parallelism, communication-overlap, knowledge-distillation, model-architecture, distributed-training]
updated: 2026-11-30
---

# FarSkip-Collective：解除 MoE 阻塞通信

> **原题**：FarSkip-Collective: Unhobbling Blocking Communication in Mixture of Experts Models

## 核心问题与洞察

MoE 的分布式执行被三类阻塞通信卡住（§2.1）：TP/CP 下的 post-attention all-reduce、EP 的 Dispatch all-to-all、以及 Combine all-to-all。它们的共同点是「计算图依赖」——下一层的输入必须等到这一层的通信结果。在深 Transformer 里这形成三段空闲气泡，而硬件算力越快，通信占端到端时间的比例越高，这个气泡就越贵。

已有的重叠优化（算子拆分、异步 TP、多层流水）都在**不改数学表达**的前提下调度通信与计算。本文走到更激进的一层：**改模型连接方式**，让下一层用「已经存在但不完整」的激活先算起来。

形式化很直接。残差结构下 `o_k` 是前 `k` 层的输出，`f_k` 的输出加到残差上；若 `f_k` 含阻塞通信，则 `f_{k+1}` 必须等 `o_k`。作者改为用可用的激活 `o*_k` 作为 `f_{k+1}` 的输入先算，等 `o_k` 通信完成后再并入残差（式 7–8）。`o*_k` 有两种取法：

- **outdated**：用上一层残留的 `o_{k-1}`（完全不含第 `k` 块的贡献）；
- **partial**：用第 `k` 块中不依赖通信的那部分计算 `f*_k` 加上 `o_{k-1}`。

关键观察是**这不是「省掉通信」而是「把通信挪到不再被依赖的位置」**：只要「到下一个残差之前的计算时间 ≥ 通信时间」，气泡就消失。论文自己的表述是「as long as the duration of the computation leading up to the next residual is longer than the communication we avoid idle compute time」——这句话同时是方法的成立条件，也预告了它的适用边界。

代价是模型被「剪掉」了部分连接，能力是否保持是个开放问题：作者实测把 `Qwen-3-30B` 全部层改成 FarSkip 连接且**不训练**，MMLU 掉到随机基线、HumanEval+ 归零（图 3）。因此论文的另一半贡献是回答「怎么把现有 checkpoint 救回来」，答案是自蒸馏（FCSD）。

## 核心设计

### 1. 具体连接方案：让 Dispatch 与 Combine 各自找到重叠伙伴（§3）

作者对两类子块用了不同的 `o*` 取法，组合出最大重叠窗口：

- **attention 子块的输入**用 partial 形式：只取上一层 MLP 中 **shared-expert** 部分的输出，不含需要 Combine 的 routed experts。这样 Combine 可以与 attention 并行。
- **MLP 子块的输入**用 outdated 形式：上一层最终输出减去最近的 attention 子块输出。这样 Dispatch 可以与 attention 并行（`mlp-ink = attn-ink + routed-exp-out_{k-1}`，保证每个输入最多隔一个子块，精度更好）。

结果是每个子块输入与真实输入最多差一个子块，且 Combine 依赖 shared-expert 与 attention、Dispatch 依赖 attention——两条通信都找到了可重叠的计算伙伴。作者明确把「跨多个子块的更激进远跳」留作未来工作（通信时长超过整个子块计算时才需要）。

### 2. FCSD：用自蒸馏把 checkpoint 救回来（§3.1）

不改参数布局、不改主 kernel，因此原 checkpoint 可以直接加载进新连接。修法是用原模型作 teacher 做 KL 自蒸馏：`p_θ` 对齐 teacher 的预测分布（式 4）。作者对比了纯 SFT（式 3）、KL + 中间层激活 L2（式 5）、冻结 embedding/LM-head 等组合（表 2，500M token 短周期，`Qwen-3-30B`），结论是 KL 目标最好或持平，冻结 embedding 影响不显著；纯 SFT 明显更差且出现灾难性遗忘。训练使用 AdamW + cosine 退火 + 1000 步 warm-up，batch 与学习率各扫两轮（学习率档位 `{2e-5, 4e-5, 8e-5}`）。训练后期 KL 会出现不稳定（mode collapse），用 `MBPP+` 作不稳定探针、每 1000 步评估、patience 20 次、容忍 2% 波动的早停来规避。

### 3. 训练侧显式重叠：Megatron-LM + 异步 all-to-all（§4.1）

前向把 attention 拆成 (a) MLA 的 q/k/v 准备与 (b) 核心 attention + 输出投影，在两段之间发起异步通信；执行顺序为：attention(a) → 若上一层是 FarSkip MoE 层则同步 Combine → gating/路由 → 以 `async_op` 发起 Dispatch → attention(b) → 同步 Dispatch 并做 routed experts → 发起 Combine → shared experts 计算。唯一无法被重叠的是 routed experts 与 gating。

反向更难：朴素写法会让梯度通信重新变成阻塞。作者没有手写整层 autograd，而是两个技巧配合自动微分——(i) 一个有状态字典的自定义 all-to-all autograd function，前向就为反向的通信 handle 预留键位，反向以 `async_op` 模式填充；(ii) 在通信算子的输入张量上挂 backward hook，在真正访问输入前才同步。再用「劫持」`torch.autograd` 的 Sequence Number 优先级队列，把通往通信输入的计算节点降优先级、把子块内的反向节点提前，从而在不手写大反向图的前提下造出重叠窗口。

### 4. 推理侧：vLLM / SGLang 的异步 all-reduce（§4.2）

vLLM 与 SGLang 的 MoE EP 实现不是 all-to-all，而是复制激活、权重按 EP 分布，用优化的 all-reduce 汇总，attention 侧也是 TP + all-reduce。因此做法是把这两处 all-reduce 都改成 `async_op` 并在下一次需要该激活之前才同步：MoE 的 all-reduce 同步点推到下一次 MoE 计算前，attention 的 RowParallelLinear all-reduce 同步点推到下一层 attention 前；对 MLA 这类 prefill/decode 用不同融合 kernel 的情况分别处理。与 HIP/CUDA-graphs 的整合用图兼容的通信 API 加 PyNCCL 直接绑定。

## 关键证据

硬件为 AMD `MI325X`（训练）与 `MI300X`（推理）8 卡节点；训练基于 Megatron-LM，配置为 EP8、attention 不切 TP，带 shared experts 与 MLA，遵循 DeepSeek-V3 的训练配方。

- **精度**（表 1，正文叙述）：全层转换 + 自蒸馏（不超过 10B token），三个模型在 11 个下游评测上平均最多下降 2.5%——`DeepSeek-V2-Lite`（16B-A3B）、`Qwen-3-30B MoE`（30B-A3B）、`Llama-4 Scout`（109B-A17B）；其中 `Llama-4 Scout` 平均精度与原 instruct 版差距在 1% 以内。作者称转换成本比从头训练低约 100–1000 倍。
- **训练重叠**（表 3，正文叙述）：`DeepSeek-V2 Lite` 单节点 EP8，all-to-all 重叠 88.4%（前向 87.6%、反向 89.0%），端到端加速 11%；6 层 `DeepSeek-V3`（71B）前向 92.9%、反向 84.1%，端到端加速 4%。多节点 4 节点 × 8×`MI325X`、节点间 400Gbps、强扩展下 EP=32 时端到端训练加速 1.22 倍（图 5）。
- **推理重叠（vLLM）**：`DeepSeek-V2`（235B）与 `Llama-4 Scout`（109B），1×`MI300X` 8 卡，FP8 量化 + routed experts 融合 kernel，上下文 512/1024/2048、每卡 batch=2、EP=8（attention 镜像 TP=8）：TTFT 加速分别为 8.2%–16.8% 与 12.2%–18.5%；all-reduce 重叠率 97.6%（DeepSeek-V2）与 95.3%（Llama-4），原始执行为 0%。
- **推理重叠（SGLang）**：`DeepSeek-V3`（671B）prefill 在 TP=8、EP=8 下最高 1.34 倍加速（图 6）；decode 只在多节点才显著——2 节点、TP=16、EP=16、batch=1024、8×400Gbps 网卡下随 prompt 长度稳定加速（图 7）。
- **对照无训练的转换**（图 3）：层数越多损伤越大，且从**起始层**改比从末尾改更致命（早期层被破坏会级联），这是选择「全层转换 + 蒸馏」而非「部分转换」的直接依据。
- **从头预训练**（§A）：用 `DeepSeek-V2-Lite` 架构、64 专家、50B token、seq 4096、batch 4,194,304 token、2.4B 激活参数，FarSkip 版最终训练 loss 2.205 对比原架构 2.187，Llama-1 评测集平均 54.7 对 54.4。
- **注意**：表 1、表 2、表 3 在解析稿中均为图片，此处数字全部来自正文叙述。

## 隐含假设与批判性分析

1. **收益条件是「通信 ≤ 计算」，而这正是最不确定的一维**。作者自己写明重叠生效的前提是到下一个残差的计算时间不短于通信时间。于是在单节点 NVLink + 小 batch decode 场景下，compute 由访存带宽主导、通信消息又小，收益趋近于零——论文也承认单节点大 MoE decode 的瓶颈在访存而非通信，只能靠多节点 wide-EP 把天平拨回来。这意味着论文给出的 1.34 倍、18.5% 这些数字都是「网络相对慢」的配置下的结果，换到更快的互联（NVLink 域更大、或更少节点）收益会缩水，而论文没有画出这条随「通信/计算比」变化的收益曲线。
2. **重叠率不是加速比，容易被误读**。摘要与结论里的 88.4%、97.6% 是**通信时长被重叠的百分比**，与之对应的端到端收益是 11%（单节点训练）、8.2%–18.5%（TTFT）。作者在 §4 也提示重叠会占用一部分计算单元、带来不可避免的计算变慢。把 88.4% 读成「快 88%」是这篇论文最容易产生的误读，论文本身的表述在摘要与结论处偏乐观（结论写 88.9%，与正文 88.4% 也不一致）。
3. **架构改动是有损的，能力靠蒸馏借回来**。模型被永久剪掉了部分连接，精度依赖「原模型当 teacher + 最多 10B token 蒸馏」。这把问题从「架构是否等价」转成「蒸馏能否补偿」，而从头训练的证据只有 16B 代理模型 50B token（loss 差 0.018，评测差 0.3 分）。也就是说：我们没有证据表明 FarSkip 连接在全尺寸从头预训练时同样不掉点，只有「事后改造 + 蒸馏可行」的证据。
4. **partial 变体隐性依赖 shared expert**。attention 子块的输入取的是「shared-expert 输出」，这个设计对 DeepSeek/Qwen 这类带 shared experts 的 MoE 成立；对没有 shared expert 的 MoE（大量早期/轻量 MoE），partial 形式失去可用来源，只能退回 outdated，重叠窗口与精度权衡都会变。论文的模型选择全部落在带 shared experts 的架构上。
5. **工程实现绑定单一厂商栈**。训练在 Megatron-LM 上按 DeepSeek 配方（EP8、attention 不切 TP、MLA），推理在 vLLM/SGLang 上针对 all-reduce 而非 all-to-all 的 EP 实现做改造，并用 PyNCCL 绑 CUDA/HIP graph。跨栈移植（例如 all-to-all 式 EP、TP 与 PP 同时开启、非 MLA 注意力）需要重新实现同步点；而「不改低层 kernel、只在 PyTorch API 层做」的设计选择，也决定了它拿不到 kernel 级重叠的最后一截收益。
6. **早停探针与超参扫描把「可用性」变成了「调得动」**。用 `MBPP+` 作不稳定探针是一个代码数据集上的经验选择，而 batch/学习率各两轮扫描是逐模型进行的。对每个要转换的模型都要有 teacher checkpoint、评测流水线与一次超参搜索，这与「simple yet effective recipe」的表述有张力；论文也未报告蒸馏失败的模型规模或数据配比敏感性。

## 关联脉络

- [[MoE]]：把 MoE 的 EP 通信从「必须等」变成「可以等」，是架构层面对 MoE 分布式执行瓶颈的重新表述。
- [[GPU-Collective-Communication]]：核心操作仍是 all-to-all（训练）与 all-reduce（推理），本文改变的是它们与计算的依赖关系，而不是通信算法本身。
- [[Compute-IO-Overlap]]：属于「用架构换重叠窗口」这一支，与传统「用调度换重叠」的算子拆分/多层流水互补；作者也把后者列为不改数学表达的 bit-exact 路线。
- [[Model-Parallelism]]：它与 EP/TP/CP 都正交——不管怎么切分，只要存在阻塞通信就能受益，代价是需要重训/蒸馏。
- 同批次 [[CRAFT-MLSys26]] 从负载均衡侧减少 MoE 通信的不均衡，本文从依赖关系侧隐藏通信；两者叠加可分别降低「通信量倾斜」与「通信暴露时间」。
- 同批次 [[MoEBlaze-MLSys26]] 处理单卡内的显存与中间张量物化，本文处理跨卡通信，同属 MoE 系统瓶颈的不同层次；MoEBlaze 明确把分布式扩展留作未来工作，正好是本文覆盖的层面。
