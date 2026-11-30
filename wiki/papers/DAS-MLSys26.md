---
type: paper
title: DAS：面向 RL 训练的分布感知投机解码
full_title: "Beat the Long Tail: Distribution-Aware Speculative Decoding for RL Training"
venue: MLSys
year: 2026
source_pdf: "[[f899139df5e1059396431415e770c6dd.pdf]]"
source_md: "[[f899139df5e1059396431415e770c6dd.md]]"
tags: [speculative-decoding, rl-training, rollout-latency, suffix-tree, length-aware-scheduling, llm-serving]
updated: 2026-11-30
---

# DAS：面向 RL 训练的分布感知投机解码

> **原题**：Beat the Long Tail: Distribution-Aware Speculative Decoding for RL Training

## 核心问题与洞察

LLM 的 RL 后训练里，时间已经换到 rollout 上：作者测得 rollout 阶段占总训练时间超过 70%，明显超过反传与参数更新的成本（§1）。原因有三层：解码本身是自回归的、生成长度在变长、为了准确率还需要更大的采样数（§1）。更糟的是 rollout 是同步的——**训练集里所有样本都必须生成完，才能进入下一个训练阶段**，于是时间由最慢的少数长轨迹决定。

图 1 把这件事量化了：decode 进行约 100 步之后，有效 batch 急剧塌缩，短序列先结束，剩下几条 straggler 决定整个 step 的 makespan，同时 GPU 大量空转。作者把这里的状态重新描述为「解码后期出现大片空闲算力」——这正是投机解码擅长的工况，但必须改造。

直接把 serving 的投机解码搬过来不成立，论文给了三条 insight（§1）：

- **Insight-1**：serving 优化 TTFT/TPOT，长序列慢一点无所谓；RL rollout 是 barrier 语义，最慢的那条决定一切。
- **Insight-2**：serving 假设每个请求都不同；RL 每个 epoch 反复回放同一批 prompt，历史 rollout 本身就是一个可用的 drafter。
- **Insight-3**：serving 里模型是固定的；RL 里权重每一步都在变，任何离线训练的 drafter 都会迅速过期。

第二条和第三条合起来推出了论文的关键观察：图 2 显示同一批 prompt 的 rollout 与**近期** epoch 高度相似，与早期 epoch 的相似度随「时间距离」衰减——这是 policy drift 的直接体现。于是正确的 drafter 不是「更强的神经网络草稿模型」，而是一个**无参数、按历史索引、按滑动窗口刷新的结构**。作者也据此说明为何 EAGLE 系路线在 RL 里吃亏：EAGLE-2 依赖良好校准的 drafter 让其 confidence 预测接受率，policy 非平稳使校准迅速漂移，只能二选一：容忍接受率下降，或者反复重训草稿模型（§4.1.1）。

问题因此被重新定义：不是「让单条序列解码更快」，而是**在同步 barrier 下最小化整批完成时间，把有限投机预算按请求长度分配**。

## 核心设计

### 1. 自适应无参 drafter：在线 suffix tree（§4.1.2）

从近期 rollout 维护一棵紧凑 suffix tree，rollout 时在树上做最长匹配（上下文长度 m 的查询为 O(m)），沿匹配路径一次提出多 token，目标模型批量验证，验证后在线更新树。增量插入用 Ukkonen 算法，线性时间；实现跑在 CPU 上，不占 GPU 显存。

选型对比了 suffix array：标准 SA 二分查找是 O(m log n)，加 LCP 数组或增强 SA 能做到 O(m)，但 SA/ESA 本质静态，动态更新要（部分）O(n) 重建。图 5 的实测是：投机时间快 2–20 倍，更新代价保持在亚毫秒级而 SA 的重建时间一路上涨，两者差三个数量级——这直接决定了它在「每轮都有新轨迹」的 RL 里能不能用。

### 2. 按问题分片 + 滑动窗口（§4.1.2 后半）

单一全局索引在两个维度上都失败：统计上被 policy drift 污染、拉低接受率；系统上查询与维护一棵大树更贵。图 6 显示 per-problem 分片的接受长度高于 global，而 speculative latency（ms/token）是 global+request 最慢。

在 per-problem 之上再加一层轻量 prefix trie 做路由，用于识别模型倾向于重复的模式；但这点收益依赖工作负载与模型——在 1.5B 模型上，prefix 路由的 CPU 开销会吃掉收益，此时直接关掉，只查 per-problem 树。图 6 也显示 per-request 树能提高接受率，却增加投机时间。

窗口大小控制「适应速度」与「匹配覆盖」的折中：图 7 里更大窗口（16、32、all）给出更高接受长度，但 window all 的每 token 延迟最高（维护全历史更贵，还混入过期轨迹），因此实践中取 16 或 32。

### 3. 延迟模型与预算闭式解（§4.2.1、§4.2.2）

profiling 显示每条 forward 的延迟与处理 token 数近似线性，拟合的平均相对误差约 12%：一次 pass 的代价拆成 per-pass 固定开销（参数/激活搬入 shared memory、kernel launch、临时分配）与 per-token 计算开销。整批 rollout 延迟 = 非 forward 开销 + 固定开销 × forward 次数 + per-token 开销 × 总 token 数（图 8）。

这把优化目标写清楚了：既要压 forward 次数，也要压总 token 数，二者通过投机预算耦合。给定每个请求的目标长度、接受效率、提出 token 数与 drafter 容量因子，接受 token 数对提出量是饱和函数（上限由容量因子决定），总 forward 次数由剩余 token 推出；在约束取紧时可解出闭式的最优预算 p*。三条推论（§4.2.2）：p* 随请求长度增长；长度短于整批 forward 步数的请求应当不做投机；容量因子小（drafter 弱）时 p* 与可达加速一起缩小。

### 4. 运行时长度分类（§4.2.3）

直接预测长度不可行：图 9 显示同一问题在 90 个 epoch 上的平均生成长度与最大生成长度分布极宽。于是改成层次化启发式：

- **三档长度类** Long / Medium / Short，分别映射到大、中、无投机预算；
- **历史初始化**：按「与 r 相似的历史请求落在各类的计数」选初始类；
- **运行时升级**：用历史统计估计后验 P(class | length)，`P(Short | length) < 0.4` 时从 short 升到 medium，`P(Long | length) > 0.6` 时从 medium 升到 long；
- **阈值来自自身测量**：Short 阈值取最近若干轮「整批 forward 总步数」的移动平均，Medium 阈值取 Short 阈值与最大序列长度的中点；在这个定义下长请求最多接受 `seq_len − T_short` 个 token 才能在一批 forward 内收尾，因此 Long 拿到的预算设为 Medium 的两倍。

## 关键证据

- **Math RL**：DSR-sub（来自 DeepScaleR 的 1209 个样本），DeepSeek-R1-Distill-Qwen-7B，单台 8×H100，最大长度 16K，batch 128、每题 16 采样，有效 rollout batch 为 128×16/8=256，训练 30 步，温度 0.6。结果：rollout 总时间下降超过 50%，reward 曲线与 VeRL 基线一致（§5.1、图 10）。
- **Code RL**：Qwen3-8B，DeepCoder 式设置（每题 8 采样、每卡 batch 32、最大长度 16K、温度 0.6，代码在 Ray 集群上执行，CPU 为 Xeon Platinum 8468V），两台 8×H100 数据并行，有效 rollout batch 为 32×8/16=16。结果：rollout 时间下降约 25%（§5.2、图 11）。
- **预算策略消融**：与「无限预算」变体（suffix tree 能提多少提多少）相比，长度感知的预算分配最多好 15%，无限预算因为验证成本上升反而拖累端到端收益（§5.3、图 12）。
- **鲁棒性**：最大生成长度从 16K 降到 8K 仍有超过 30% 加速；有效 batch 从 32 降到 16 时加速比例相近（图 13）。换 DAPO 训练策略仍有超过 30% 的生成时间下降（图 14）。
- **drafter 演化**：图 4 在 Qwen2.5-Math-7B 上比较 EAGLE 与本方法，EAGLE 的每轮接受长度基本持平，本方法随训练推进持续上升。
- **系统开销**：suffix tree 每存储 token 约 200 字节；在 DeepScaleR 配置（batch 128、16 采样、序列 16K、窗口 16）下，单个训练步内 suffix cache 上界约 100 GB 每 CPU 节点；树在 rollout 前构建、每个训练步后立刻释放，避免跨步累积；并行化按问题粒度摊到多核，并尽量与 actor update 重叠，实测 actor update 延迟波动小于 5%（§5.3、图 15）。

## 隐含假设与批判性分析

1. **收益来自「同一批 prompt 被反复回放」这一文本复用**。图 2 的相似性、图 4 的接受长度持续上升，都建立在每轮对同一问题采样 16（math）或 8（code）条轨迹上。若任务是开放式生成、解法多样，或每题只采 1–2 条，历史匹配率下降，接受率与 50% 这个数字都会缩水；论文没有测低采样数区间。
2. **计时口径对结果有利**。§5 明确说明先做一段 warmup 把 suffix cache 填到稳定状态，报告的都是在 warmup 之后的数字。真实一次训练的前若干步没有历史可用，端到端收益低于论文给出的数字，而论文未给出包含 warmup 的累计曲线。
3. **规模口径前后不一致**。§1 写「up to six NVIDIA H100 GPU servers」，但 §5 的全部具体实验是单台 8×H100 与两台 8×H100 节点，模型最大 8B。多机张量并行、更大模型、更长序列下 suffix tree 的 CPU 侧开销与分片策略都未验证，「可扩展」只有 1.5B–8B 的证据。
4. **把 12% 误差的线性延迟模型当成调度依据**。闭式最优预算是从这个线性近似推出来的，但验证阶段的实际成本取决于 draft 树形状、批内组合与接收长度，`c_base` 与 `c_tok` 会随工况变化。论文给了拟合误差，却没有给出「按模型选出的预算」与「离线网格搜索出的最优预算」之间的差距，也没有在 30 步之外的长 horizon 上验证这套启发式是否稳定。
5. **基线选择偏窄，没与其他投机路线正面对撞**。端到端只与 VeRL（无投机）和「无限预算」变体比较；与 EAGLE 的比较停留在图 4 的接受长度曲线，没有吞吐/时延；也没有与同批次同样面向 RL 的投机方案 [[ReSpec-MLSys26]] 做端到端对照。此外 unlimited-budget 这个基线本身是故意做弱的（验证成本随提出量上升），15% 的差距不宜读成「我们的策略接近最优」。
6. **CPU 侧成本被算在账外**。约 100 GB/节点的 suffix cache 需要一台多路大内存服务器才能装下，论文的对照是「吞吐提升」，没有把这台额外 CPU 机器的成本与占用计入。对本来就受限于 GPU 供给的团队这是可接受的，但对单位算力成本敏感的部署，这笔账必须算进去。

## 关联脉络

- [[Speculative-Execution]]：这是投机解码在「训练侧」的一次范式改造——drafter 从可训练模型换成无参历史索引，优化目标从单请求延迟换成整批 makespan。
- [[LLM-RL-Training]]：论文的三个 insight 其实是在给 RL rollout 与 serving 划界（barrier 语义、prompt 复用、policy 漂移），可作为理解 RL 系统瓶颈的入口框架。
- [[LLM-Serving]]：与 serving 的优化目标是**冲突**的：serving 追 TTFT/TPOT 的分布，RL 只关心最长的那条何时结束；同一套投机机制在两个目标下的最优预算完全不同。
- [[KV-Cache]]：一次验证多条候选 token 会同时撑大 KV 占用，长轨迹 + 激进预算正是显存最紧的区间，这是「无限预算反而更慢」之外的另一条成本线。
- [[vLLM]]：实现基于 VeRL 与 vLLM 的改造版本，投机验证走的是引擎的批处理路径。
- 同批次同属 rl-posttraining 方向的 [[HetRL-MLSys26]] 从算力与网络的异构调度一侧提升 RL 吞吐，[[Learning-from-Less-MLSys26]] 则从数据规模与复杂度一侧评估 RLVR 的有效性；DAS 补的是第三条路——不动策略、不动数据，只压缩单步 rollout 的墙钟时间。同批次的 [[ReSpec-MLSys26]] 同样针对 RL 系统的投机解码（动态调配置、蒸馏更新草稿并按奖励加权），两者的差异在于草稿来源是历史索引还是持续更新的模型。
