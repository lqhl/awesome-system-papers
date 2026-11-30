---
type: paper
title: "RLBoost：用可抢占云资源降低 LLM 强化学习成本"
full_title: "RLBoost: Harvesting Preemptible Cloud Resources for Cost-Efficient Reinforcement Learning on LLMs"
venue: NSDI
year: 2026
source_pdf: "[[nsdi2026-wu-yongji.pdf]]"
source_md: "[[nsdi2026-wu-yongji.md]]"
tags: [llm-rl-training, preemptible-instances, rollout-offload, weight-transfer, load-balancing]
updated: 2026-11-30
---

# RLBoost：用可抢占云资源降低 LLM 强化学习成本

> **原题**：RLBoost: Harvesting Preemptible Cloud Resources for Cost-Efficient Reinforcement Learning on LLMs

## 核心问题与洞察

RL 后训练的两个阶段对资源的要求正好相反（§1）：rollout 被切成多个**互不通信**的独立推理实例，只做实例内 TP，加机器就能线性加速；training 用 FSDP/3D 并行，需要**全互联的紧耦合 GPU**。而时间上 rollout 又占大头——co-located veRL 训练 Qwen3 的步时分解显示 rollout 高达 **73%**（§2.2，图 2a），文献口径是最高 90%。这构成一个结构性矛盾：co-located 让两阶段时分复用同一批卡，谁都不舒服；disaggregated 把两阶段彻底分开，要么留出气泡（图 1a），要么改用异步 off-policy 算法牺牲语义。

表 1 用三个维度（是否针对 on-policy 优化、是否解耦资源、是否利用可抢占资源）横评 veRL / StreamRL / AReaL / AsyncFlow / RhymeRL，结论是**没有一个能同时满足三者**——尤其没有系统利用可抢占资源。

**核心洞察**：rollout 是**无状态且 embarrassingly parallel** 的，恰好与可抢占资源的两个缺点（随时被收回、拓扑碎片化）互补。公有云 spot 最多便宜 90%，生产集群的闲置卡也在此列，而碎片的代价只是通信慢——对不跨实例通信的 rollout 几乎无影响。于是架构上保留一个**固定的 on-demand 训练集群**（训练不能被打断），把 rollout **机会式外包**给弹性 spot 池。

作者说得直白：真正的困难不是「能不能用 spot」，而是三个调度问题——训练集群该留多少活（自适应 offload）、新实例来了怎么立刻拿到权重（pull-based transfer）、请求怎么在实例间迁移而不损失进度（token 级收集）。

## 核心设计

### 1. 自适应 rollout offload + 部分响应播种（§4.1，图 4）
先用**动态 micro-batching** 把两阶段重叠：训练集群凑够 $m_b$ 条响应就立刻开跑，不必等整批。但若把 rollout 全部外抛，训练集群会在「等权重」和「等 microbatch」两处空转。粗粒度方案（本地固定跑 N 条请求）也不行，因为响应长度极不可预测，本地可能被一条长尾请求卡住。

作者的关键转向是**把不可预测的工作量换成可预测的时间**：每步开头训练集群只跑一个固定的**播种窗口** $T_{\mathrm{seed}}$，窗口一关就切训练；未完成的长尾响应被「播种」给远端实例续写，续写只需对已生成 token 做一次 prefill，代价极小。窗口长度与远端实例上限 $N_{\mathrm{prem}}$ 由算法 1 在线调整：用「训练集群等 microbatch 的空转时间」与「远端实例等下一步的空转时间」之差做反馈，$T_{\mathrm{seed}}$ 按学习率 η 微调；$N_{\mathrm{prem}}$ 则按「让 rollout 时间不超过训练时间」反解，避免过度配置。另有**调度记忆表** $\mathcal{M}[n_{\mathrm{prem}}]$：实例数变化时直接跳到上次在该实例数下收敛的 $T_{\mathrm{seed}}$，省掉重调过程。

### 2. Token 级收集与连续负载均衡（§4.2，算法 2）
每个请求由 rollout manager 起一个异步任务，**流式接收 token**。实例被抢占时，已生成的部分序列被保留并迁到健康实例续写——这就是「零进度损失」的来源。这套机制顺便解锁了细粒度负载均衡：
- `SELECTINSTANCE` 用 join-the-shortest-queue，但加**延迟派发**：每实例未调度请求数封顶 Θ，全满则等任一请求完成再重查，避免把请求全推出去后被迫频繁迁移。
- `CONTINUOUSLB` 两级反应：有实例 pending 为空而别的实例有积压 → 每次迁 1 条；有实例完全空闲 → 从最忙实例迁 $r=\max(m_j^{\mathrm{exec}}-B,0)$ 条，其中 B 是吞吐已进入平台期的批大小，来自**在线采集**的 profile 表 P（而非离线剖析）。这个门槛很关键：批大小低于平台期时生成是 memory-bound，抽走请求只会线性降吞吐。

### 3. Pull-based 权重同步（§4.3，图 6）
权重传输逻辑从训练/推理 worker 里剥出来，做成独立 agent 进程。集群内 all-gather 之后，每个训练节点把全量权重 GPU→CPU 拷进 agent 预分配的缓冲，然后训练集群**立刻开始播种 rollout**，不等权重送达。每个 rollout 实例与某个 sender agent 按 round-robin 配对、自行 pull。效果是新实例在**一个 step 之内**就能参与本轮 rollout，而同步式权重更新要等下一个 step，实例中途加入等于纯浪费。

## 关键证据

平台（§6.1，表 2）：公有云 H100。训练用 on-demand `8xH100`（208 vCPU、(4+1)×200 Gbps、**USD 83.79/h**），rollout 用 spot `2xH100`（52 vCPU、**50 Gbps**、**USD 5.32/h**）——注意 `8xH100` 与 spot 之间只能走那条 200 Gbps 前端网卡。模型 Qwen3 8B/14B/32B，算法为同步 GRPO，数据集 OpenR1-Math（最大响应 14K token），全局 batch 128 prompt × group size 8，训练用 FSDP、rollout 用 SGLang；抢占模式从真实 spot trace 抽三段各 2 小时的片段（A/B/C）回放。实现 **2.7K 行 Python + 1.7K 行 Rust**（基于 veRL）；rollout manager 是 Rust 异步 REST 服务，权重传输用多 I/O 线程的 TCP 引擎（可换 RDMA）。

- **吞吐**（§6.2，图 8–10）：相对只用保留集群的 veRL，三段 trace 平均提升 **1.66× / 1.97× / 1.51×**（8B / 14B / 32B）；相对 veRL.2x（用两倍保留卡，但 FSDP 跨节点带来额外开销）最高仍高 **24%**。
- **成本效率**（图 10d）：每美元训练 token 数提升 **34% / 49% / 28%**；在实例充足段 A 上更高，达 **36% / 53% / 45%**；实例频繁被抢、可用性低的段 B 明显变差（14B 只剩 37%）。对照 Disagg.BAL 的单位 token 成本比 RLBoost 高 **62% / 75% / 45%**。
- **与 disaggregated 上界的关系**：spot 充足时 RLBoost 把几乎全部 rollout 外抛，吞吐与 Disagg.BAL 基本持平（段 A 只高 **2%**）；差别出现在实例供给波动时，Disagg.BAL 无法把活收回来。
- **静态实例数的收益曲线**（§6.3，图 11，14B）：1 个 spot 实例即带来 **+37%** 吞吐、单位成本降 **22%**；从 1 增到 6 个再 **+64%**、成本再降 **21%**；超过饱和点（rollout 已快过训练）后无收益——**收益上限由训练阶段决定**。
- **消融**（§6.4）：关掉播种机制平均吞吐降 **19%**；去掉调度记忆再降 **6%**。新实例在中途分配时，pull-based 能立刻用上，同步式要等下一步（图 13）。抢占恢复上，步内 100 s 被抢时迁移只省 **33%**，200 s 后（已生成大量 token）省 **76%**。
- **算法完整性**（§6.5，图 15）：reward 曲线与 veRL 吻合，因为 RLBoost 一行都没改 GRPO 的同步语义。

## 隐含假设与批判性分析

1. **成本口径过于静态**：USD 83.79 与 USD 5.32 是跨云跨区**平均价**，而 spot 价格随供需波动、且被抢占时通常仍计费到收回时刻。论文用固定单价算「成本效率」，没有建模价格随时间上涨、也没有比较「预留实例包年」这类真实采购方式——真实财务决策中 spot 的单价优势会被价格方差与失败重试吃掉一部分。
2. **trace 回放是单向的**：三段 2 小时 trace 被重放，抢占点与 RLBoost 自身的行为无关。真实 spot 池的可用性会随作业规模、时长、竞价策略变化（这些都是被本文忽略的反身性）。且 2 小时远短于一次 GRPO 训练的实际时长，而论文自己指出**平均响应长度会随训练推进增长**（§4.1），算法 1 的在线适应在长程漂移下的表现没有被测。
3. **规模小且共享前端网卡瓶颈未量化**：训练侧只有 1–2 台 `8xH100`，spot 最多 6–8 台 `2xH100`。所有 spot 实例的权重都从训练集群那**一条 200 Gbps 前端网卡**拉取；14B 模型 fp16 约 28 GB，单实例一次拉取就要 1 秒以上，多实例同时拉取时互相竞争。论文只说「权重传输占每步时间的一小部分」（§7），却没有给出这段的实测拆解，也没有给出 step 边界处多实例并发拉取的排队数据。
4. **迁移并非免费，且没有迁移频率的界**：每次迁移要一次 prefill，`CONTINUOUSLB` 在实例空闲时可以连续迁多条。论文只测了「迁移 vs 重算」的对比，没有统计稳态下每秒发生多少次迁移、迁移触发的 prefill 占 rollout 算力的比例——如果实例数多、长度分布尖峰，反复迁移可能变成新的开销源。
5. **对推理引擎的强依赖**：「按 token 迁移后只补一次 prefill」需要引擎能把任意前缀当作新请求续写（prefix cache 友好）。SGLang 可以，但对使用不透明 KV 布局或 MoE 路由状态的引擎，这条正确性推导不一定成立；论文未讨论跨引擎移植的边界。
6. **Disagg.BAL 是复刻**：StreamRL 未开源，作者按其思路重实现，因此「高 45%–75% 成本」衡量的是两个实现，不是两个论文。
7. **未验证的边界**：只跑同步 GRPO，作者在 §7 说改成 off-policy 只需「不强制最新权重」，但没有实验；异构加速器（§7）也只是论述。另外，抢占发生时已经流式收到的 token 若在缓冲区里尚未落地，其丢失率与恢复代价未报告。
8. **一个正面的克制**：论文没有把收益归因于算法改动（§6.5 专门证明 reward 曲线一致），这与同批一些靠放宽同步语义换吞吐的工作形成清晰对照，值得作为「系统优化不该偷改语义」的样例。

## 关联脉络

- **RL 框架谱系**：早期的 disaggregated（OpenRLHF、NeMo-Aligner）与 co-located（veRL、ReaL、RLHFuse）之争，近期转向以 StreamRL、AReaL、RhymeRL 为代表的 off-policy/disaggregated 复兴。RLBoost 的定位是**在 on-policy 语义不变的前提下靠外部资源扩容**，与上述两条路线都正交。
- **与同批 RL 工作的分工**：[[RollPacker-NSDI26]] 治 rollout 的长尾（把长响应折叠进少数长轮次），RLBoost 治的是「长尾落在哪个实例上」以及实例消失后怎么续；[[DistRS-NSDI26]] 把 reward 计算解耦成独立服务并做批级约束——三者合起来正好覆盖 RL 后训练的 rollout / 迁移 / reward 三个可解耦面。[[FlexLLM-NSDI26]] 在 token 粒度共服务推理与微调，与本文「按 token 迁移」的粒度选择同源。
- **可抢占资源利用谱系**：Parcae（预抢占实例上的训练，靠冗余副本 + 重配置）、Bamboo / spot 训练系统（checkpoint-restart）、以及面向在线 serving 的 spot 系统（保 SLO 而非总时长）。RLBoost 的独特之处是**只把可抢占资源用在不涉及模型状态的那一半**，从而完全绕开了 checkpoint 与冗余问题；[[SpareCPU-NSDI26]] 在 CPU 侧做的是同一件事（收割空闲核而不伤尾延迟），可对照两种「机会式收割」的准入控制。
- **技术族归属**：训练集群 + 弹性推理池的混合形态，与 [[Disaggregated-Serving]]、[[LLM-Serving]] 里的 prefill/decode 解耦同构——区别在于解耦的边界不是算子类型而是**阶段**；权重的 pull 式分发与 [[Mooncake]] 的传输层、[[Prefix-Caching]] 的按前缀续算直接相关（续写本质上就是利用 prefix cache）；token 级流式收集则是 [[KV-Cache]] 可迁移性的一次具体应用。
- **上游依赖**：基于 [[vLLM]] 一脉的推理语义（实际实现用 [[SGLang]]）与 [[Megatron-LM]]／[[PyTorch]] FSDP 训练栈，改动集中在 veRL 的调度层。
