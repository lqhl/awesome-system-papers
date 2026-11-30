---
type: paper
title: PRISM：草稿模型的参数化重构推理
full_title: "PRISM: Parametrically Refactoring Inference for Speculative Sampling Draft Models"
venue: MLSys
year: 2026
source_pdf: "[[65ded5353c5ee48d0b7d48c591b8f430.pdf]]"
source_md: "[[65ded5353c5ee48d0b7d48c591b8f430.md]]"
tags: [speculative-decoding, draft-model, conditional-computation, llm-serving, scaling-law, model-architecture]
updated: 2026-11-30
---

# PRISM：草稿模型的参数化重构推理

> **原题**：PRISM: Parametrically Refactoring Inference for Speculative Sampling Draft Models

## 核心问题与洞察

投机解码的收益由草稿质量决定，而草稿质量由容量决定。EAGLE 路线用 target 模型的 hidden state 作为额外输入，把草稿做到单个 transformer 层以求低开销，但单层容量封顶了接受长度。此后出现了加大草稿模型的趋势：Table 1 统计各工作的草稿/目标参数比，显示这个比值逐年上升（Scylla 堆到 5 层、Meta 试过加深与把 FFN 换成 MoE）。代价是每步 draft 的计算量线性上升，抵消掉一部分接受率收益。

作者的切入点来自一个经验事实：**草稿的难度在同一次投机里并不均匀**。图 1 在 LLaMA-3-8B 上逐 step 统计平均接受率，越往后越低。既然后段更难，就没有理由让所有 step 共用同一套参数。

由此得出的架构判断是：把不同 draft step 的计算分散到不同参数集上（类似棱镜把白光分开），总参数量随 step 数增长，但任一 step 激活的参数不变。两个直接后果：

- **表示复杂度自适应**。模块串联成级联结构，后面的 step 看到前面所有模块的输出与梯度，等效深度随 step 递增，算力自然向更难的后段倾斜（图 2 对比 HASS、EAGLE-3 与 PRISM 的计算/梯度流）。
- **容量与每步开销解耦**。可以持续加参数换容量，而单 token 的 draft 成本不涨——这正是 MoE 条件计算的思想，只不过路由维度是"生成步"而不是"token"。

作者据此把论文的第二个贡献放在 scaling law 上：草稿的预测能力可以在不增加激活参数的前提下随训练数据增长，而单层草稿会在某个数据量后饱和。

需要说明的一点是：投机解码本身是无损的（验证阶段用修正的拒绝采样，最终分布与 target 逐 token 生成完全一致，§2），因此草稿架构的竞争维度只有两个——接受长度与草稿开销，不涉及生成质量。这也意味着 PRISM 的收益必须同时通过接受长度和每步延迟两道关，任何一道不够都会抵消。

## 核心设计

### 1. 步到模块的满射（§3.2）

PRISM 由 token embedding、词表投影头和一串处理模块构成，每个模块是"融合层 + transformer 层"。draft step 与模块之间是一个满射：每个 step 唯一指派一个模块，一个模块可服务多个 step（多对一）。融合层把当前 token 的 embedding 与 target 模型上一步的 hidden state 拼起来，作为该 step 的输入特征。

推理路径分两段：先用一次前向把已接受 token 的融合特征过处理模块（prefill），产出 `H'out` 与 KV cache；`H'out` 的最后一个 hidden state 作为解码初态，第一个 draft token 由分类头直接给出；之后每个 decoding step 重复"融合 + 指定模块"的过程。KV cache 在各模块之间共享，这是模块切换不影响序列语义的前提。论文的公式化描述假设线性生成路径，但作者声明与树形 draft、随机采样兼容。

### 2. 训练：预热、复制、切换（§3.2）

沿用 HASS 式的 context alignment，对齐 hidden state 与 KV cache 共 3 步，以缓解 exposure bias。训练分两阶段：

- **预热**：只用单个处理模块，等价于没有参数切换，损失是交叉熵加 hidden state 的 MSE（λ1、λ2 两个系数）。
- **第二阶段**：复制训练好的 transformer 权重 M 份，去掉 MSE 项，前向时在模块间切换。

作者的效率论据在这里：context alignment 要求每个 draft step 各做一次前向，单体深网络每步都要穿过全部深度并反向传播；PRISM 的每步前向与反传都限制在子网络内，所以同样参数量的训练更便宜。

### 3. 与 SGLang 的集成（§3.3）

论文明确反对只在 PyTorch 原型里测投机解码——缺 CUDA Graph 与 continuous batching 会把收益高估。实现落在 SGLang 引擎内，与 CUDA graph、continuous batching 一起编排，这是"2.6× 吞吐"这个数字的分母可信的原因。

### 4. 超参：树形与 batch（§4.3）

主实验用 6 步 4 分支树、每次验证最多 16 个 token；scaling 实验用更极端的 6 步 10 分支树、每步最多验证 60 个 token。树形实验（图 8）的结论是：树越大越好但收益饱和，且在固定验证节点数时**更深更窄优于更浅更宽**——与"PRISM 前段预测更准"的特性一致，深树能吃到这份精度。batch 增大时收益衰减（图 7），因为大 batch 让 decode 从访存受限转向计算受限，投机采样的套利空间变小。

## 关键证据

- **吞吐**：相对已高度优化的推理引擎（SGLang）超过 2.6×，相对 vanilla 自回归超过 2.4×（A800 80G、batch 1、6 步 4 分支树、最多验证 16 token）。
- **对同激活参数量的草稿**：平均接受长度比 EAGLE-2 高 14.09%、比 HASS 高 5.69%，吞吐高 14.21% 与 6.10%（§4.1）。领先幅度在两个指标上几乎同幅，说明收益基本全部来自接受长度而非系统开销下降。
- **缩放曲线**：低数据区（少于 20 万样本）单层草稿的容量尚未饱和，但 PRISM 已领先；高数据区 EAGLE-2 与 HASS 在 40 万样本后平台化，PRISM 到 60 万以上仍在涨（§4.2、图 4）。
- **对 EAGLE-3**：小数据下 PRISM 数据效率更高，数据量增大后两者接受长度收敛；但形状不同——PRISM 前段更强、EAGLE-3 后段更强，后者归因于 train-time test 的对齐与更丰富的输入（图 1、图 5）。
- **消融**：在和 PRISM 完全相同的数据与 context alignment 下，直接堆两个 transformer 的模型预测与缩放都明显更差，据此把收益归因于"按步分参数"而非单纯加参数（图 6）。
- **训练规模**：数据由 ShareGPT、UltraChat、OpenThoughts2 组成，约 80 万样本、截断到 2048 token；用 8×A100 40G 与 4×A100 80G 训练，耗时 1 天到 2 周（表 3）。
- **任务相关**：作者观察到 PRISM 在 CNN/Daily Mail 这类长上下文摘要任务上相对 HASS 的优势尤其明显，并推测按步分参数的架构可能更适合长上下文（§4.1）。这是全文唯一的任务类型归因，也只是一句推测，未做受控实验。
- **对照**：两个 target（LLaMA-2-7B、LLaMA-3-8B）、六个 benchmark（MT-Bench、HumanEval、GSM8K、Alpaca、CNN/Daily Mail、Natural Questions）、greedy 与非 greedy 两种采样；4090 上的补充结果在表 5（表体为图片，正文未给具体数字）。两个 target 的差异也是论文反复强调的点：LLaMA-3 用 BPE 与 GQA、LLaMA-2 用 SentencePiece 且不带 GQA，训练数据与 pipeline 也不同，而草稿模型对这三项都敏感。

## 隐含假设与批判性分析

1. **主实验的架构其实是"两模块"，不是"每步一套参数"**。§4.1 末尾明确写：主实验中的 PRISM 只有两个处理模块，第一个专管 prefill 一步，第二个负责其后所有 decode step。也就是说支撑 2.6× 的实例在 decode 内部仍是共享参数，真正"后段更难就多给参数"的分层效果只在 scaling 与消融实验里出现。论文叙事与主结果之间存在落差。
2. **"越往后越难"只有单模型的证据**。图 1 只在 LLaMA-3-8B 上给逐 step 接受率曲线，而这一个观察承担了整个架构选择的动机。不同 target、不同任务（代码、数学、摘要）的衰减斜率是否一致，论文没有验证；若某类任务的难度是均匀甚至前段更难，PRISM 的级联倾斜就是错配。
3. **主表全部是 batch 1**。图 7 只给趋势不给数值，而投机解码在高 batch 下收益衰减是公开共识（同批次 [[ReSpec-MLSys26]] 正是以此立论）。因此 2.6× 是一个单请求延迟场景的数字，不能直接读作生产吞吐；论文自己也在 §4.3 承认这是"投机采样与大 batch 之间的取舍"。
4. **每个 target 都要重训草稿，成本没有与基线对齐比较**。80 万样本、A100 集群、1 天到 2 周，还要做 3 步 context alignment；而 EAGLE 系有社区开箱草稿可用。论文以"接受长度"论胜负，没有算"训练 + 部署 + 显存"的总账，尤其 PRISM 的总参数量比同激活量的单层草稿更大。
5. **对比的公平性偏窄**。EAGLE-3 在论文里被描述为"专为缩放设计、扩展了注意力层参数并使用多个 hidden state"，但 PRISM 不吃这些输入；两者在数据量增大后收敛，作者归因于"数据集复杂度有限"。这个归因意味着当前 80 万样本可能已经把 PRISM 的缩放优势压平，继续加数据的结论是外推。
6. **评测口径是单轮生成**。六个 benchmark 的样本长度分布差异大，MT-Bench 的多轮对话、长上下文复用、以及树形 draft 带来的额外显存占用都没测；也没有报告接受长度之外的质量指标（虽然投机解码本身无损）。此外，scaling 实验用 6 步 10 分支、最多验证 60 token 的极端树形，而主实验用 6 步 4 分支、最多 16 token，两组结论之间的树形参数并不一致，"接受长度提升 14%"与"400K 样本后仍能缩放"不能直接相乘成预期收益。

## 关联脉络

- [[Speculative-Execution]]：PRISM 把"用更小的模型做草稿"翻转为"同宽度但按步分参数"，是在自推测与独立草稿两条路线之外的第三种容量扩展方式。
- [[SGLang]]：实现落在该引擎内并启用 CUDA Graph 与 continuous batching，避免原型评估高估收益；这是论文相对很多纯 PyTorch 草稿工作的可比性来源。
- [[MoE]]：只借条件计算的思想，路由维度是生成步而非 token，也没有 router 与负载均衡问题；与真正的 MoE 草稿（如把 FFN 换成专家）是不同方案。
- [[KV-Cache]]：模块间共享 KV cache 是参数切换不破坏序列一致性的前提，也是每步开销能保持常数的一部分原因。
- [[ReSpec-MLSys26]]：同批次论文同样关注投机解码在大 batch 下的加速衰减与草稿更新问题，与 PRISM 图 7 的单向观察可以对照阅读。
- [[LLM-Serving]]：论文把吞吐而非接受长度当最终指标，这一取向直接决定了它与纯算法侧草稿工作的评价标准不同。
