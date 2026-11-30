---
type: paper
title: RollArt：解耦式多任务 Agentic RL 训练的硬件亲和编排
full_title: "RollArt: Disaggregated Multi-Task Agentic RL Training at Scale"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-gao.pdf]]"
source_md: "[[osdi26-gao.md]]"
tags: [agentic-rl, disaggregation, hardware-heterogeneity, serverless, asynchronous-training]
updated: 2026-11-30
---

# RollArt：解耦式多任务 Agentic RL 训练的硬件亲和编排

> **原题**：RollArt: Disaggregated Multi-Task Agentic RL Training at Scale

## 核心问题与洞察

Agentic RL 把 LLM 训练从单轮生成推到多轮「生成—环境交互—奖励评分」的长程循环，于是同一条流水线里混入了四类性质完全不同的负载：算力受限的 prefill、显存带宽受限的 decode、CPU 密集且有状态的环境进程、突发且无状态的奖励计算（§2.1）。既有系统要么像 veRL、slime、rLLM 那样把所有阶段共置在一张 GPU 集群上、完全无视硬件异构，要么像 AWorld、DeepSWE 只把环境搬到 Kubernetes，要么像 StreamRL、AsyncFlow、AReaL 那样只在「训练 / rollout」这一粗粒度上做解耦，仍把 rollout 当成单一整体（§1，§9）。RollArt 的出发点是把解耦推进到**任务内子阶段**：同一批 rollout 中，prefill 重的任务与 decode 重的任务应落在不同微架构的 GPU 上。

四处实测刻画支撑这一判断（§3）：

- **生成并非一律带宽受限**。在同等成本的配置下（6×H20 对 2×H800），prefill 重的 FrozenLake 在 H800 上端到端 rollout 时间降到 H20 的 **0.53×**；decode 重的 GEM-Math 则在 H20 上降到 H800 的 **0.49–0.79×**（图 4）。生产集群中 agentic 任务呈明显的双峰分布——交互轮数要么少于 5，要么多于 10（§2.1）。
- **训练步的瓶颈不在生成**。Qwen3-8B/32K、SWE-bench、batch 128、32×H800 上，成功迭代平均 **366 s**，其中 LLM 生成只占 **54%**，训练占 23%，环境初始化占 15%；一旦 env.reset 超时，单步升到 **513 s**，仅 env.reset 就吃掉 **78%** 的 rollout 时间（图 3）。生产数据显示环境失败约每十次迭代一次（§8）。
- **环境是重尾的**。env.reset 与 env.step 的延迟分布均有长尾（生产环境 reset 可达数百秒，主因是并发拉取 Docker 镜像打满网络与宿主机 I/O）。批式环境交互让快环境等最慢环境，比理想执行多花 **21.3%** 的 rollout 时间（图 5）。
- **奖励是无状态且长期空闲的**。SWE-bench 实验中为 7B 奖励模型独占 4×H800、rollout 用 28×H800，奖励 GPU 跨步平均利用率仅 **7.4%**（图 6）。

由此导出四条需求：R1 硬件亲和映射（到子阶段粒度）、R2 轨迹级异步（而非 batch 级同步）、R3 无状态奖励外溢到 serverless、R4 有界陈旧度的异步训练。

## 核心设计

系统约 **60k 行 Python**，划分为 resource / data / control 三个平面（图 7）。

**编程模型（§5）。** 用户只写声明，不做协调。核心抽象是 Worker 与 Cluster：Worker 封装一段计算逻辑加方法级注解，Cluster 是某一角色 Worker 组的代理与控制器，内置 `ActorTrain`、`ActorGen`、`Reward`、`Environment` 四类。三个装饰器对应三条需求：
- `@rdist.register(mode="execute_all")`：单控制器模型，把方法广播到 Cluster 内所有 Worker 并聚合返回值（用于梯度计算）。
- `@rdist.hw_mapping(hw_affinity={"FrozenLake": "H800", "default": "H20"})`：按 **task-domain 标签**把生成请求路由到不同 GPU 类；运行时 rollout scheduler 把任务身份作为 `tag_name` 传给 `generate()`。若首选资源池暂时不可用，resource manager 会退化到兼容的默认资源而不是阻塞部署。
- `@rdist.register_serverless(attribute, serverless_url)`：把奖励函数替换为一个指向阿里云 Function Compute 的代理，从而以纯函数方式在 serverless 上执行。

**轨迹级 rollout（§6.1）。** 三个组件打破 batch 屏障：`LLMProxy` 作为 EnvManager 与推理 worker 之间的网关，按轨迹粒度派发 `ADD`/`ABORT` 命令，推理 worker 在引擎 step 之间非阻塞处理命令并即时回调；每个 `EnvManager` 独立驱动一个环境的 reset/step 事件循环，自行维护 (observation, action) 历史；轨迹一完成即被派发给奖励 worker，不必等齐整个 batch。

**有界陈旧的异步训练（§6.2）。** 每轮迭代走六步协议：① 阻塞 `get_batch` 凑批 → ② `suspend`，暂停接受新生成请求但保留在途轨迹 → ③ `update` 下发新权重 → ④ `resume` → ⑤ 对在途轨迹做 **KV cache 重算**（用新权重重建 KV，使生成可继续而非从头重启）并继续 rollout → ⑥ 与恢复后的 rollout 并行执行 `train_step`。每条轨迹有异步界 α：当前权重版本为 n 时，SampleBuffer 中起始版本早于 n−α 的轨迹被中止；配合 E 个并发环境，缓冲区上界为 O(α·E)。实测默认 **α = 1**。

**跨切面优化（§6.3，§7.4）。**
- **异步权重传输**：跨集群权重按 1 GB 分桶后推入 CPU 侧的 Mooncake store，推理 worker 按需异步拉取。跨集群只需单向写一次（200 Gbps 以太网），拉取走集群内高带宽链路。此举隐藏了 **67–78%** 的拉取开销，把暴露开销从同步方案的 38.6–157.0 s 压到最多 **9.6 s**（表 4，32B 模型），端到端提速 1.10–1.16×。
- **冗余环境 rollout**：利用 GRPO 的 group 结构，故意多启环境，收满目标轨迹数后主动终止在途轨迹；最大带来 **1.62×** rollout 加速（图 14b）。
- **PD 分离**：把 prefill worker 放 H800、decode worker 放 H20，把亲和映射从任务级细化到阶段级。在 SWE 任务上，dense Qwen3-32B 的 1P3D / 2P2D 仅比共置快 1.03× / 1.05×，而 MoE Qwen3-30B-A3B 达 1.11× / 1.21×（表 5）。

## 关键证据

**测试床（§7.1）**：96×H800 集群 + 32×H20 集群，集群内 400 Gbps InfiniBand，跨集群 200 Gbps 以太网，另有两套独立 CPU 集群（SWE-bench 一套）与内部 serverless 平台；默认实验用 128 GPU。训练固定 32×H800，rollout 用其余 H20/H800。GRPO、batch 512、group size 8；rollout 用 vLLM 0.8.4（开 prefix caching 与 CUDA graphs），训练用 Megatron 0.12.2，集群内权重同步用 NCCL 2.26.5，跨集群用 Mooncake 0.3.7。因 RollArt 只用 128 卡中的部分 H20，其每 GPU·小时的算力成本约为全 H800 基线的 **83%**。

- **端到端**：Qwen3-32B 上达到验证分 0.85 的 time-to-score 比 Sync+ / One-off / AReaL 分别缩短 **2.05× / 1.35× / 1.31×**（图 10a）；相对 Sync 的吞吐提升 **2.65–4.58×**（图 10b）。分解看：Sync→Sync+ 得 1.40–2.40×，One-off 再加 1.31–1.47×，AReaL 再加 1.03–1.06×，RollArt 再加 1.22–1.36×。
- **规模扩展**：Qwen3-14B 从 64 卡扩到 128 卡（该实验不支持硬件亲和），RollArt 仍比基线高 **1.33–2.08×** 吞吐（图 10c）。
- **R1 消融**：成本对齐的三组 rollout（72×H800 / 208×H20 / 64×H800+24×H20 混合），混合配置比 H20-only 快 **1.30–1.68×**、比 H800-only 快 **1.12–1.37×**（图 11a）。
- **R2 消融**：注入均值 10 s、σ 从 1 s 到 10 s 的高斯环境延迟，轨迹级 rollout 相对 batch 级的优势从 **1.23×** 升到 **2.27×**（图 11b）。
- **R3 消融**：16×H800、三个并发的数学 agentic RL 作业，serverless 外溢把奖励 GPU 平均利用率从 **6%** 提到 **88%**，rollout 分配翻倍，平均 rollout 时间从 **158 s** 降到 **77 s**（图 12）。
- **R4 消融**：α 从 1 扫到 6，最佳 α 最多只再省 **1.22×** 步时，但 α = 2 已在后期 time-to-score 上出现可测退化（图 13）。
- **解耦税（§7.5）**：跨集群权重同步残余 1.4–9.6 s；环境交互 I/O 单次最大 2.7 MB，最大/平均开销 1.4 s / 0.02 s；serverless 奖励单次最大 5.2 MB，最大/平均 2.1 s / 0.01 s。真正的主导项是权重传输，而它已被重叠隐藏。
- **生产验证（§8）**：为 Qoder 训练数百 B 参数的 MoE，**3000+ GPU**、连续一周。prompt/response 分别达 12k / 46k tokens，单任务平均轮数 1–48；每步最大响应长度超过均值 5×、峰值 9×，最大交互轮数保持在均值 40× 以上。训练:生成 GPU 配比 1:5，最长迭代 1.5 小时。瓶颈是阻塞的 `get_batch`：训练侧等待凑批造成高达 **62%** 的迭代时间 GPU 空闲，理想情况下消除它可再省 **22%** 训练时间。针对环境稳定性加了多级镜像缓存（内网 registry + 分布式负载均衡缓存），把 env.reset 成功率提到 **99.99%** 以上、99.99% 的初始化在一分钟内完成；一周运行仅出现一次故障。
- **生产调优收益**：仅调整训练:生成配比与针对 MoE 调 prefix caching，前 25 步即取得 **1.66×** 端到端加速（图 15c）。

## 隐含假设与批判性分析

1. **硬件亲和靠人工标注，论文自认这是真实局限**（§9）。`hw_mapping` 是 per-task-domain 的静态声明，一旦某 domain 内部的计算形态在中途漂移（如某任务在长观察与长响应之间交替），静态映射就会失配。作者的反驳是生产 trace 显示 per-domain profile 在周级尺度上稳定、只需数轮迭代即可收敛，并给出「在线 profiler」作为未来工作——但这留下了一个未被验证的闭环：**domain 内漂移 + PD 配比联动**正是最需要自动化的场景。
2. **收益高度依赖「异构硬件池 + 弹性算力」这一部署前提**（§9 明确承认）。在纯同构集群上 R1 退化为空操作；在没有 serverless 的场景下 R3 不可实现；在严格 on-policy 或计算量很轻的 RL 上 R4 的有界陈旧重叠收益很小。换言之，RollArt 的大部分加速不是「更好的算法」，而是**买到了更便宜/更合适的机器**：论文用「83% 的每 GPU·小时成本」来对齐成本，但这只对齐了基线用 128×H800 的情形，208×H20 那种「等成本但更大卡数」的对比在真实采购中未必可得。
3. **α = 1 的稳定性结论是在 Qwen3 8B–32B + GRPO 上取得的**，且论文自己展示 α = 2 就在后期 time-to-score 上退化。KV cache 重算虽然避免了从零重启，但对 MoE、更长上下文（>32k）或 off-policy 程度更高的算法（如需要多 epoch 复用的 PPO 变体），「每步重算在途轨迹 KV」的代价与梯度一致性影响都未被量化。
4. **生产瓶颈与论文优化目标是错位的**。§8 显示最大瓶颈是阻塞凑批导致的 62% GPU 空闲，而非本文四大需求中的任何一项；作者只是「指出」消除它可再省 22%，并未在该路径上做设计。这意味着在真实的数千卡部署里，RollArt 的四项贡献并非第一阶瓶颈。
5. **奖励外溢到 serverless 把可用性押在外部平台上**。虽然 §7.5 测得单次 I/O 平均仅 0.01 s，但这是内部同城 serverless、轨迹最大 5.2 MB 的前提下；对需要沙箱执行（代码判题）或长上下文 LLM judge（数十万 token）的奖励，跨网络传输与冷启动会显著改变结论，论文未做该敏感性分析。
6. **冗余 rollout 与 GRPO group 结构绑定**。1.62× 的收益建立在「同 group 内多条轨迹可提前终止」之上；对 group size 为 1 或需要完整轨迹做优势估计的算法（如带 critic 的 PPO），该优化不可直接套用。

## 关联脉络

- **直接基线**：AReaL（异步 RL、仅在轨迹起点约束陈旧度；RollArt 改为逐步约束并主动中止陈旧轨迹）、veRL（单体同步框架，其 NCCL 权重同步方案在 §7.4 被替换为 Mooncake 异步分桶）、One-off RL（消费上一轮轨迹的异步范式，代表 DeepScaleR 式做法）、Laminar（按轨迹调度但无硬件亲和与 serverless 奖励，闭源故仅做特性分解对比）。
- **同批 OSDI 2026 RL 系统**：[[Seer-OSDI26]]（同步 RL 的在线上下文学习以缓解长尾）、[[Weave-OSDI26]]（解耦 RL 后训练的协同调度）、[[DynaRL-OSDI26]]（大规模 RL 的动态调度）、[[RLinf-OSDI26]]（macro→micro 流变换）、[[RobustRL-OSDI26]]（RL 后训练的按角色容错）。
- **复用组件与概念**：[[Mooncake]]（跨集群权重中转的 CPU 侧 store，替代同步推送）、[[vLLM]] / [[SGLang]]（rollout 引擎）、[[NCCL]]（集群内权重同步）、[[Kubernetes]]（环境容器编排）、[[ServerlessLLM]]（serverless 推理的低延迟先例）、[[KV-Cache]]、[[Disaggregated-Serving]]、[[LLM-RL-Training]]、[[MoE]]、[[Prefix-Caching]]。
- **定位**：RollArt 把 [[Disaggregated-Serving]] 中成熟的 PD 分离思路推广到 RL 全生命周期，核心贡献不是新调度算法而是**「子阶段硬件亲和 + 轨迹级异步 + 有界陈旧」三者的组合**，并在 3000+ GPU 上验证了可行性；其后续改进空间集中在自动化亲和映射与消除阻塞凑批。
