---
type: paper
title: "FlexLLM：在 token 粒度共服务 LLM 推理与 PEFT 微调"
full_title: "FlexLLM: Token-Level Co-Serving of LLM Inference and Finetuning with SLO Guarantees"
venue: NSDI
year: 2026
source_pdf: "[[nsdi2026-oliaro.pdf]]"
source_md: "[[nsdi2026-oliaro.md]]"
tags: [llm-serving, peft-finetuning, co-serving, token-level-scheduling, gpu-memory]
updated: 2026-11-30
---

# FlexLLM：在 token 粒度共服务 LLM 推理与 PEFT 微调

> **原题**：FlexLLM: Token-Level Co-Serving of LLM Inference and Finetuning with SLO Guarantees

## 核心问题与洞察

推理与微调现在几乎总是分簇部署：推理要按突发峰值超配（§1 引用微软 52%、阿里 10% 的平均 GPU 利用率），微调又吃不掉这些为峰值预留的闲置算力。把两者放到同一批 GPU 上的既有做法都在 kernel 粒度做共享（§3、图 1）：**资源隔离**（切 GPU 组）、**时序共享**（时间片、Gandiva 式）、**空间共享**（MPS/MIG/SM 切分）。三者共同的毛病是决策粒度太粗——推理请求的毫秒级突发一旦撞上已经排好的整段微调迭代，SLO 只能靠事后补偿；而把推理配多了就又回到浪费。

**核心洞察有两条。** 第一，同一个 base LLM 上，推理的 prefill token 与微调的前向 token 在算子层面是同一件事（都是 causal mask 下的 token-wise 计算），因此可以塞进**同一个融合 kernel**，而不是两个 kernel 抢 SM。粒度到 token，让路延迟就从「秒级」降到「一次 kernel launch」，这才是能吸收突发的前提。

第二，PEFT 只训练 bypass 网络、backbone 全程 frozen（§5.2），因此「相对于冻结权重的梯度」在数学上根本不需要算，一半以上的中间激活也可以不存。这一条把微调的显存开销压到能和推理的 KV cache 共存。

设计的第三个观察是：judge/微调这类工作是可延后的，而推理是延迟敏感的，所以调度只需要一个方向的保证——先把推理塞满，再把剩余预算按窗口长度喂给微调（§6.2）。

## 核心设计

**PaaS 接口（§4.1）**：把任何 PEFT 模型写成 `Y = f_B(X) + f_A(X)`，backbone 与 bypass 并列。这个形式能覆盖 LoRA、adapter、prompt embedding，连 (IA)^3 这种改拓扑的也能化归（`Y = X + X⊙(W−O)`）。统一形式的好处是不同 PEFT 变体共享同一张计算图骨架。

**依赖并行（§5.1）**：把 Unity 的 parallel computation graph（PCG）泛化，给每个张量维度挂一个状态字段——非并行 `-`、切分 `|`、复制 `=`、预归约 `+`（图 3）。在 backbone 并行策略已固定的前提下，枚举 bypass 网络的 partition/combine/replicate/reduce 候选（图 4 给了 LoRA 的四个候选 PCG），用 profiling 成本模型选最低。这就是「依赖」的含义：bypass 必须跟着 backbone 的切分走，否则共享不了显存。

**图裁剪（§5.2、Alg.1、图 5）**：构造反向图，删掉冻结权重的梯度输出，再迭代传播到「输出不再被任何算子需要」的张量，得到必须保留的激活集合 A 与可重算集合 R。之上再叠两招：rematerialization（输入都还在且重算便宜就丢弃重算）与无损压缩（ReLU 只需存 bitmask 而不存原张量）。

**token 级微调（§6.1、Alg.2、图 7）**：前向把微调序列按动态滑窗 `s_i` 切片，逐片喂进模型并缓存 Q/K/V（因果掩码允许这么做，等于把训练当增量解码跑）。反向逐层逆序，再把层内切成 `s_j` 窗口；难点是 attention 反向后向里 ΔQ 形状是 `[s_j,h]`，而 ΔK/ΔV 是 `[l_j,h]`（图 8），所以必须跨窗口**累积** KV 梯度、等整段反向走完才一次性施加。

**混合 token 调度（§6.2）**：推理侧默认用 Orca 的迭代级调度 + chunked prefill 定下本轮的推理 token 数 `c`；然后按 `s = argmax f(c,s) ≤ SLO` 追加尽可能多的微调 token，`f` 是离线刻画的延迟函数。前向共用一个融合 kernel；反向退化为两条 GPU stream 的空间共享（微调一条、推理一条）。语义正确性靠「每个 micro-batch 内部前向必须先于反向」这一显式依赖来保。

**实现（§7）**：FlexFlow Serve 之上 9K 行 C++/CUDA，带 HuggingFace PEFT 兼容层。权重与推理 KV 静态分配，梯度/激活/优化器状态动态分配并在首个前向后复用；推理侧用 paged attention + chunked prefill，新请求只有在整个 prompt 能落进空闲 KV 页时才被准入（避免共服务期间出现驱逐）。

## 关键证据

平台（§8）：Perlmutter 节点，4×A100-SXM4-80GB、Slingshot 200 Gb/s、TP 部署；LLaMA-3.1-8B、Qwen-2.5-14B/32B；LoRA rank 16 打在 MLP down projection（9.4M / 14.5M / 25.16M 可训练参数）。推理负载用 ShareGPT 长度 + Azure ChatGPT 生产到达 trace，TPOT SLO 50 ms（8B）、75 ms（14B/32B），TTFT 上限 5 s；微调数据取 Sky-T1，序列截断到 8192，Adam。

- **端到端（§8.1、图 10）**：基线是分簇部署的 vLLM + LlamaFactory（分别 4/8/16 卡）。FlexLLM 在 20 req/s 重载下 SLO 达成率仍 ≥90%，与「75% vLLM + 25% LlamaFactory」这一最偏推理的切分配置持平，同时把微调吞吐从 3.8K / 1.0K / 0.5K 抬到 7.2K / 2.2K / 2.2K token/s，即 **1.9–4.8×**。
- **轻载（4.0 req/s）**：微调吞吐 9.4K / 3.7K / 3.2K token/s，相对同一基线 **2.5–6.8×**。这是收益最大的区间，也反过来说明重载时被 SLO 卡住的比例不低。
- **对照共享方式（§8.2、图 11）**：时序共享要把交错频率调到 128 才能追平推理吞吐，代价是微调吞吐只剩共服务的 **0.57–0.86×**；动态时序共享（附录 A）多数场景 SLO >90%，微调吞吐仍低 **1.0–1.7×**，且 32B 重载下 SLO 崩塌；空间共享微调吞吐接近但重载 SLO 明显更差。
- **突发自适应（§8.3、图 12）**：BurstGPT 10 分钟片段 + Qwen-14B，推理吞吐随到达曲线从数百爬到 **2.25K**，无需重配置。
- **显存（§8.4、图 13）**：70B 模型、序列 1024 下激活内存省 **85–87%**；拆开看，图裁剪单独贡献 **71–74%**，rematerialization **0–8%**，token 级微调 **4–10%**。剩余显存足以让 KV 驱逐率在多数场景为 **0**，最坏（32B 重载）也只有 **1.2%**。
- **收益边界**：负载越轻微调吞吐增益越大（2.5–6.8× 优于 1.9–4.8×）；推理饱和后微调只能拿到残余预算，这是设计的必然后果而非缺陷。

## 隐含假设与批判性分析

1. **三个显存口径混着用**。摘要「端到端 GPU 显存省最多 80%」、§2.3「微调内存开销降最多 8×」、§8.4「激活内存省 85–87%」量的是三个不同的东西，读者极易把 85–87% 当成端到端显存节省。
2. **基线是静态切卡**。真正的对手是「同一集群上按 SLO 弹性伸缩两组 GPU」（推理池扩容、微调池缩容），论文没有量化权重加载/冷启动成本来论证这条路不可行，只用「分簇是主流做法」带过。
3. **只覆盖 batch size 1 的离线微调**（§10 自认）。没有多请求微调批、没有 RLHF/GRPO 那种推理与梯度天然交替的场景——而那恰恰是 token 级共服务最自然的用武之地，也就意味着最强的证据还没做。
4. **「token 级」在前向成立、在反向降级**。反向退化为 stream 级空间共享 + 窗口级切分，抢占粒度实际是 `s_j` 个 token 而不是 1 个；KV 梯度累积器为此要额外占显存，论文只说「由于逐层执行而可复用 workspace」，没给绝对开销。
5. **延迟函数 `f` 靠离线刻画**。换模型、换 TP 度、换 batch 构型都要重扫；`argmax f ≤ SLO` 把 SLO 当成硬边界，但上下文长度分布漂移时 `f` 的误差方向（保守还是激进）没有分析。
6. **微调侧没有任何 SLO 或进度保证**。唯一的整体指标是「保留 76% 峰值进度」，而重载下微调吞吐塌缩到 1/3 是允许的；对按小时计费的微调客户，这等于没有契约。
7. **规模与并行度有限**：单机 4 卡、TP 内部、序列 8192。多机 PP/DP、ZeRO 类参数分片、MoE 微调都未涉及，而这几类恰恰会改变「backbone 冻结、只训 bypass」的内存结构。
8. **共服务期间的公平性缺位**：新推理请求的准入门槛是「整个 prompt 能落进空闲 KV 页」，这条规则在 KV 紧张时会拒绝而不是排队，论文没有测拒绝率。

## 关联脉络

- **多租户 PEFT 服务谱系**：Punica 提供多租户 LoRA 专用 kernel、S-LoRA 做统一分页与异构批、dLoRA 做动态批调整、PetS 做线性层解耦——这些都在「只做推理」的前提下优化；FlexLLM 的差别是把训练也拉进同一批 kernel。底座 FlexFlow Serve 与自动并行的 Unity/Alpa 提供了 PCG 与成本模型。
- **技术族归属**：[[LLM-Serving]] 的批处理与 SLO 分支、[[KV-Cache]] 的分页与驱逐、[[Chunked-Prefill]] 的推理侧预算、[[GPU-Memory-Management]] 的静态/动态分配、[[Model-Parallelism]] 的 TP 约束。
- **同批对照**：[[MuxTune-NSDI26]] 在多租户数据中心里对多个 PEFT 任务的骨干做时空复用，与本文的「同骨干、共享 kernel」是同一动机的另一种切法；[[DroidSpeak-NSDI26]] 让一个模型复用同源微调变体的前缀 KV cache，正好补上本文「多变体共享 backbone」缺的那块；[[RollPacker-NSDI26]] 与 [[DistRS-NSDI26]] 属 RL 侧的长尾与奖励服务，是本文自认未覆盖的下一站。
- **可迁移判据**：`Y = f_B(X) + f_A(X)` 这个统一形式是判断「某个 PEFT 方法能否被共服务」的实用标准；反过来，凡是需要改 backbone 拓扑且无法化归为该形式的微调方法，都不在本文框架内。
