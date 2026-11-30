---
type: paper
title: "RollPacker：用 tail batching 驯服 RL 后训练的长尾 rollout"
full_title: "RollPacker: Taming Long-Tail Rollouts for RL Post-Training with Tail Batching"
venue: NSDI
year: 2026
source_pdf: "[[nsdi2026-gao-wei.pdf]]"
source_md: "[[nsdi2026-gao-wei.md]]"
tags: [rl-post-training, rollout-scheduling, long-tail, speculative-execution, pipeline-bubbles, kv-cache]
updated: 2026-11-30
---

# RollPacker：用 tail batching 驯服 RL 后训练的长尾 rollout

> **原题**：RollPacker: Taming Long-Tail Rollouts for RL Post-Training with Tail Batching

## 核心问题与洞察

同步 on-policy RL 后训练的性能被 rollout 单点卡死，而 rollout 又被长尾响应拖成一条尾巴。作者的测量（**表 1**，Qwen2.5-14B、最大 16k、batch 128、group size 8、GRPO、32 张 H800）给出阶段占比：rollout **66%–72%**、reward 5%–13%、training 21%–23%。响应长度是极端长尾（**图 2a**）：P75 只有 755–1.1k token，最长却顶到 16k，最长与中位数差 **25×–32×**。于是同步屏障让所有 GPU 等最慢那条序列（**图 2b**）：SM 利用率起步约 80%（解码本就受带宽限制），短响应一完成对应 GPU 立刻掉到 0，空闲一直持续到整批结束。

既有两条路线都不解决问题（§2.3）：**stage overlap**（RLHFuse 把 reward 与 reference 推理塞进 rollout 间隙，ROLL / MiMo 做异步 reward）受限于「reward + reference」合计不到 **15%** 的步时，填不满长尾挖的坑；**放宽同步**（Kimi 的部分 rollout 截断续跑、StreamRL / AsyncFlow / RhymeRL 的 one-step 陈旧、AReaL 的完全异步）确实消掉气泡，但长响应是用更旧的权重生成的，牺牲 on-policy 性质与精度。

**核心洞察**（§3）：真正拖慢一批的只是极少数 prompt，而**训练样本的顺序不影响 on-policy 语义**。于是把长尾 prompt 攒起来挪到少数几个「长轮次」（long round），其余「短轮次」（short round）只装长度均衡的短响应。这本质上是一次**调度而非语义**的改写：所有 prompt 最终都会进入训练更新，只是重排了轮次。

但直接剔除长响应会引出两个问题，作者各用一个机制封住：
- **P1 批不够大**：用**投机执行**（speculative execution）超发——每轮发射 $\eta P_0$ 个 prompt、每个 prompt 生成 $\eta R_0$ 条响应，只接纳最先完成的 $P_0$ 与 $R_0$（$\eta=1.25$，图 3）。这是一场天然筛掉长响应的「竞速」。
- **P2 分布被扭曲**：被挤掉的 prompt 进入 long-prompt queue，攒够 $P_0$ 就在一个**禁用投机**的长轮次里完整跑一遍。因为这类 prompt 少，长轮次稀疏地夹在密集的短轮次之间。

投机执行的代价被测量过（**图 5a**）：短轮次与长轮次的 TTFT、TPOT **几乎相同**，因为解码是内存带宽受限而非算力受限，多算的 token 边际成本可忽略。真正的副作用是**内存**（图 5b）：短轮次并发 token 数显著更高，KV cache 峰值压力大得多——这直接引出下面的并行度规划器。

## 核心设计

三个组件，分别对准 rollout / reward / training 三个阶段（图 6）。

### 1. Parallelism Planner：逐 step 调 TP（§4.2）
短轮次的高并发带来更多 KV 抢占：Qwen3-8B / 32k / batch 128 下，短轮次的抢占次数是长轮次的 **1.79×**（图 7a）。加大 TP 能把权重摊开、腾出 KV 空间，实测短轮次抢占降 **21.1%**、长轮次降 **10.3%**；但 TP 也带来通信开销，在长轮次（受长尾响应限制）反而拖后腿——所以固定 TP 一定次优。策略是**离线 profile + 在线启发式**：先测不同 TP/batch/序列长度下的 prefill、decode 吞吐与显存、以及 judge LLM 的开销（单配置 ≤4 s，整套在一台 8×H800 上 5 分钟内跑完，占总训练 <2%）；在线时若抢占数突增（>1.05×）就把 TP 翻倍，连续四步零抢占就减半。TP 组被约束在**单机内**以限制跨节点通信。两个 profile 结论支撑了其它设计：最大长度下 batch 1 的 prefill 不到 100 ms（所以迁移少量请求代价低）；batch 32→64 时 TPOT 的 max/min 只有 **1.23**，而显存翻倍——这正是「解码延迟对 batch 不敏感、显存敏感」的量化依据。

### 2. Reward Scheduler：异步 + 自适应预算（§4.3）
rollout 变快后 reward 变成新瓶颈（图 4b）。三件事：
- **异步逐样本打分**，与 rollout 并行（同 ROLL / MiMo 思路）。
- **代码沙箱自适应超时**（§4.3）：固定 30 s 超时下约 **5%** 的 prompt 会撞满并且拿 0 分，把 reward 阶段拉到总时间的近 22%。改为跟踪「正确响应中出现过的最大执行时间」$T_\text{anchor}$，令 $T_\text{timeout}=\min(\max(T_\text{min},\lambda T_\text{anchor}),T_\text{max})$，取 $\lambda=1.5$、$T_\text{min}=2$ s、$T_\text{max}=30$ s，超过即早杀并给 0 分。
- **judge LLM 与 actor 共卡**（§4.3）：原先为 judge 独占 25% GPU，实测 SM 利用率仅 **22.6%**（图 8b）。改为同卡共存：用 **MPS** 做 warp 级隔离（两侧都跑不满 SM），并用**逐层流水**把 judge 的大部分层卸载到 host、按需经 PCIe 流式搬入（rollout 很少打满 PCIe），卸载层数按输入长度动态调整。

### 3. Stream Trainer：把空闲 GPU 挪去算梯度（§4.4，算法 1）
长轮次里响应完成不齐，仍有气泡。做法是**滚动缩容 rollout、把腾出的 GPU 转去训练**：当已完成请求占比进入 **20%–50%** 且近期增量 ≥5% 时评估一次，尝试把**一半** rollout GPU 转出。两个约束很关键——(a) TP 这类紧耦合通信组不能拆开跨阶段，拆了就放弃本次缩容；(b) 用历史长度分布 + 每 token 开销预估迁移后的 KV 峰值，超限就不动。请求迁移用**重算**而非搬 KV：保留已生成 token，KV 在新卡上重建。梯度在 rollout 未结束时只算不更新（关掉反向同步），全部完成后把剩余响应分到所有 DP 副本再统一更新；因为流式执行让各副本样本数不均，用样本加权归一 $n_i/N$ 而不是算术平均，保证最终全局梯度与「一次性整批」**数值等价**。稀疏的请求迁移开销 <3 s、迁移后解码吞吐损失 <1%（§6.6）。

实现 **6.6k 行 Python**，基于 ROLL；rollout 后端用 vLLM v0.8.4（扩展 `abort_request` / `add_request` 以支持投机与迁移），reward 用 `ray.remote`，训练用 Megatron-LM v0.12.2（梯度张量卸载到 host，最后统一加载）。超时在 CPU 侧（代码 30 s、数学 2 s），GPU 激活与参数搬运用 `torch.cuda.Stream` 分流域。

## 关键证据

平台（§6）：16 节点、共 **128 张 H800**、400 Gbps InfiniBand。模型 Qwen2.5-7B/14B/32B，最大响应长度分别 8k/16k/32k；默认 $P_0=128$、$R_0=8$；7B/14B/32B 分别用 16/32/64 张卡，rollout TP 分别 1/2/2，训练侧 (TP,PP,CP) 分别为 (2,1,1)/(2,2,2)/(4,1,4)。基线 veRL 与被**主动加强过**的 RLHFuse（给它也装上本文的异步 reward 与 stream trainer）。

- **端到端（§6.1，图 10）**：相对 veRL 在 7B/14B/32B 上分别快 **2.03× / 2.22× / 2.56×**；相对加强版 RLHFuse 快 **1.14× / 1.68× / 2.24×**。短轮次收益最大（vs veRL **2.1×–3.6×**），长轮次仍有气泡而 stage overlap 在 32k 下收益递减——因为 rollout 越来越占主导。
- **精度（§6.1，图 9）**：验证分数曲线与 veRL 几乎重合，且早期收敛更快（作者归因于长度更均衡带来的课程效应）。
- **消融（§6.2，表 2）**：以 veRL 为 1.00，四步累加后为 2.03/2.22/2.56。拆开看很有意思——**tail batching 单独只有 1.30×/1.48×/2.21×**，加上 reward scheduler 直接跳到 **2.01×/1.99×/2.48×**；planner 再加 +0.00/+0.03/+0.04；stream trainer 再加 +0.02/+0.20/+0.04。也就是说：在 7B/8k 这个短序列场景，**真正的收益来自 reward 调度而非 tail batching**，这与论文标题的叙事有落差。
- **rollout 侧收益（§6.2，图 11）**：短轮次平均 rollout 时间最多快 **7.8×**，最大响应长度大幅下降；长轮次与 veRL 相当。
- **投机参数的敏感性（§6.3，图 12）**：只放大响应投机 $\eta_R$ 时，要到 1.5 才有明显收益；只放大 prompt 投机 $\eta_P$ 反而会提高长轮次频率，32k 下 $\eta_P$ 从 1.25 升到 1.5 时平均 rollout 时间**变长**。联合放大 $\eta=1.25$ 是稳健默认，平均 rollout 最多快 **3.9×**，比固定 $P_0$ / 固定 $R_0$ 分别好 1.5× / 1.6×。
- **planner（§6.4，图 13）**：序列长度从 8k 线性涨到 32k 时，planner 在第 3、8 步分别把 TP 提到 2、4，相对固定 TP=1 平均快 **1.9×**；在 32k 固定初始 TP=2 的实验里，短轮次抢占平均降 **13.8%**，rollout 快 **1.11×–1.28×**。
- **reward 三件套（§6.5，图 14）**：异步 reward 相对同步在三个模型上分别快 1.48×/1.35×/1.18×；MPS 共卡最多 **1.25×**；judge 逐层流水在 32k 下最多 **1.4×**；自适应超时把 rollout + reward 合计时间平均压 **1.6×**。
- **stream trainer（§6.6，表 3、表 4）**：自适应 GPU 缩容把步时从 124.2 s 降到 115.2 s（**1.08×**），优于 20%/30%/40% 三个固定触发点；异步取回相对固定比例取回最多省 **14%**。
- **异步范式迁移（§6.7，图 15）**：接到 one-off pipeline（$t$ 步的 rollout 供 $t+1$ 步训练）上，相对同策略的 veRL 仍快 **1.71×**。
- **扩展性（§6.8，图 16）**：batch 从 128 扩到 512、GPU 扩到 128，吞吐稳定高于 veRL **2.2×**；资源翻倍只带来约 1.5× 吞吐提升（大 batch 让训练阶段变重）。

## 隐含假设与批判性分析

1. **「不改分布」只证明了包含性，没证明更新动力学不变**：论文的论证是「每个 prompt 最终都被用到」（§3），这在样本层面成立。但实际执行是「4 个短轮次 + 1 个长轮次」各自触发一次参数更新，长轮次的 batch 是**长度同质的**、短轮次是**长度同质但偏短**的。这与「混合长度的单一批次」在每步梯度上不同，等价于对训练课程做了实质改动。作者用 curriculum learning 文献与图 9 的曲线来支持，但没有做「同预算下最终精度」的长跑对比，也没有做多 seed 方差分析。
2. **投机执行引入了不可复现性**：哪 $P_0$ 个 prompt 被接纳取决于**谁先跑完**，而这是运行时竞速的结果。同一个 seed、同一份数据，两次训练会得到不同的轮次划分。论文只谈吞吐与精度曲线，没有讨论可复现性，也没有说明 η 在不同数据集/难度分布下的稳定性——而 §6.3 已经显示 η 的选择对结果影响很大（$\eta_P$ 过大直接变负收益）。
3. **收益归因与标题不匹配**：消融（表 2）里 7B/8k 从 1.30× 跳到 2.01× 靠的是 reward scheduler；14B/16k 的 1.48×→1.99× 同理。tail batching 是让后续优化「有东西可优化」的前提，但读者容易把 2.56× 全记在调度策略头上。同时 32B/32k 上 stream trainer 只贡献 0.04，planner 只贡献 0.04——说明后两个组件在最要紧的大模型场景里是**边际优化**。
4. **基线的加强是双刃剑**：RLHFuse 被装上了本文的异步 reward 与 stream trainer 再比（§6.1），这保证了控制变量，但也意味着 2.24× 实际衡量的是「tail batching 在别人已有优化之上的增量」，而不是「RollPacker vs 真实 RLHFuse 部署」。
5. **所有实验都在 Qwen2.5 + GRPO 上**：8k/16k/32k 三档、$P_0=128$、$R_0=8$ 固定。没有 DAPO 等改过采样语义的算法（§7 只给了集成方案的文字描述），也没有 MoE actor（§7 同样只有设想）、没有 agentic 多轮场景的实测——而后者恰恰是长尾最严重的地方。
6. **planner 的启发式阈值缺乏依据**：抢占 >1.05× 就翻倍 TP、连续四步零抢占就减半，这两个常数没有敏感性分析；TP 被限制在单机内（≤8），所以对 32B 这类需要跨机 TP 的模型，动态范围很窄。更根本的是，它依赖 vLLM 的 `preemption` 计数作为内存压力信号，换后端（如 SGLang 的 radix cache）就要重新定义。
7. **stream trainer 的语义等价论证只覆盖梯度，不覆盖优化器**：论文保证最终全局梯度数值等价（$n_i/N$ 加权），但缩容期间梯度是**只累积不更新**的，参考模型 logits 也只是「需要时临时换权重算」。多阶段（reference、KL 项）在流式阶段的处理只一句带过，没有验证训出来的模型与标准 veRL 逐位一致。
8. **实验时长很短**：图 10 只画了前 **40 步**，图 9 的精度曲线跨度也有限。RL 后训练的响应长度分布会在训练中显著漂移（作者自己在 §7 承认），因此离线 profile 的有效性与「长轮次频率稳定」这两个假设在长跑中未被检验。
9. **没测的东西**：没有与异步系统（AReaL、StreamRL）在**同等精度**下的端到端比较——这是本文最该打的靶子，却只做了「rollout 加速」这一半；也没有测 reward 侧 CPU 争抢（代码沙箱与数学评估都跑在 CPU 上）对 rollout worker 的影响。

## 关联脉络

- **RL 后训练系统谱系**：veRL（hybrid controller + 3D-HybridEngine）、DistFlow（多 controller 扩展）、RLHFuse（阶段融合）、ReaLHF（并行策略优化）；异步一支是 StreamRL / AsyncFlow / RhymeRL（one-step 陈旧）、Kimi 的部分 rollout、AReaL（完全异步）、ROLL-Flash / ROME / RollMux（把长尾气泡让给多租户填）。RollPacker 的位置是「**在同步语义内把长尾从关键路径上摘出去**」，与「放宽同步」正交互补。
- **算法侧的同向工作**：DAPO 的动态采样过滤零方差 prompt、SPEED-RL 的难度估计选样、GRESO 的奖励动态过滤、MoPPS 的成功率建模、SortedRL 的长度排序。它们改的是「选哪些 prompt」，RollPacker 改的是「何时跑哪些 prompt」。本文与之最大的差别是不动样本分布、只动顺序与轮次。
- **与同批训练侧工作的关系**：[[MoEvement-NSDI26]] 与 [[Checkmate-NSDI26]] 都在消「故障带来的重算气泡」，RollPacker 消的是「负载不均带来的空闲气泡」——三者是同一动机（把气泡从关键路径挪走）在不同故障/负载源上的实例。[[Di-PS-NSDI26]] 面向跨集群异步异构训练，与 [[RLBoost-NSDI26]] 用可抢占资源跑 RL rollout，正好可以和 RollPacker 的同步语义叠加：RollPacker 保证单作业内的效率，RLBoost 换成本，Di-PS 抗跨集群异构。[[PipeMorph-NSDI26]] 抗流水线 straggler，与本文的 stream trainer 在「动态重分配算力」上同构。
- **依赖与可复用判据**：rollout 依赖 [[vLLM]] 的请求级 abort/resubmit 与 KV 抢占，训练依赖 [[Megatron-LM]] 的并行组，reward 侧的 LLM judge 走 colocate + MPS + 层卸载（与 [[LLM-Serving]] 里的多模型共卡是同一族技术）。最可迁移的一条判据是：**当负载长度分布极端长尾时，最优的资源配比在长、短两类样本上不同，因此固定的并行度/批策略必然在某一侧浪费**——这条对 [[LLM-RL-Training]] 的 agentic 多轮 rollout、[[Chunked-Prefill]] 的请求分块，以及 [[Serverless-Computing]] 里的长短函数混跑都成立。
