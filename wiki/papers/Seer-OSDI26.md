---
type: paper
title: Seer：用组内上下文在线学习加速同步式 LLM RL 的 rollout
full_title: "Seer: Online Context Learning for Fast Synchronous LLM Reinforcement Learning"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-qin.pdf]]"
source_md: "[[osdi26-qin.md]]"
tags: [rl-rollout, scheduling, speculative-decoding, kv-cache, load-balancing]
updated: 2026-11-30
---

# Seer：用组内上下文在线学习加速同步式 LLM RL 的 rollout

> **原题**：Seer: Online Context Learning for Fast Synchronous LLM Reinforcement Learning

## 核心问题与洞察

在 LLM 的 RL 后训练循环里，rollout 是绝对瓶颈：三个生产工作负载上 rollout 独占迭代时间的 **63–87%**（表 1，正文亦称约 80%）。而 rollout 的低效有两处结构性来源（§2）：

- **并发—显存两难**：CoT 长生成让单请求 KV 显存从几百 MB 涨到数十 GB。不控并发则内存耗尽、大量抢占（preemption），抢占又触发昂贵的重新 prefill；控并发则早期只有几百 token 的请求长时间占满显存，利用率极低。GRPO 类算法为每个 prompt 生成 G=8–16 条响应，把这一矛盾再乘以 G。
- **长尾不可回避**：同组请求长度高度相关，长组形成「巨石」批次导致实例间严重失衡。Qwen2-VL-72B 任务的一次 rollout 迭代里发生 **13,686 次抢占**；最后 5% 完成的请求平均长度处在第 85 百分位以上，但它们的平均启动时间已在总时长的 **42%** 处；最早与最晚完成的实例相差 **70%** 的总时长，每实例平均空闲 **1,580 s**（占 37%）。长尾阶段本身吃掉近 **50%** 的 rollout 时间（图 3）。

论文拒绝用异步化绕过问题：异步或「非严格同步」系统引入 off-policy 偏差，更关键的是存在**分布偏斜**——生成快的短样本不成比例地占据早期训练批次（§2.2，§4.4.2）。作者把严格 on-policy 语义当作正确性底线。

**核心洞察（§2.3）**：GRPO 及其变体（DAPO、GSPO、Dr.GRPO）的组采样天然自带两类可提取的上下文——**长度相关**（图 4 显示同组响应长度高度一致，可用一条「探针」响应在线估计整组剩余工作量）与**模式相似**（同组响应共享语义与句法模板，可跨请求构造 n-gram 草稿语料）。表 2 显示，把同组其他响应的历史作为 n-gram 参考，即使只取 n=1 或 n=5 也能提高平均接受长度；取 n=15 配多路草稿收益最大，rollout 后期接受草稿 token 数比仅用自身历史提升最多 **119%**。既有调度器与推理引擎都把组当不可分的原子单位，完全浪费了这份信号。

## 核心设计

Seer 是同步、共置的 RL 系统：训练用 Megatron、rollout 用 vLLM、奖励由并行运行的独立 server 完成、权重更新走 Moonshot Checkpoint Engine（§3.1）。它不改流水线结构，只把「在线上下文学习」注入 rollout 的三个环节。rollout 子系统由三部分组成：推理引擎池（后端是跨节点共享的分布式 KV 池，支持免重算迁移）、Request Buffer（全局的在途/待处理视图）、逻辑集中的 Context Manager（维护组级上下文并驱动调度与草稿决策）。

**1) Divided Rollout（§3.2）——把可调度单元打碎到 chunk 级。** 请求组先拆成 G 条独立请求，再进一步拆成有界长度的生成 chunk；每个 chunk 完成后可被重新放到当前显存与算力最空闲的实例上。这使调度从「反应式驱逐」变成「前瞻式、可移动的放置」。代价是 chunk 级重调度会让 KV 全部重算，因此 Seer 在 [[Mooncake]] 之上搭建跨推理节点的全局 KV 池（DRAM+SSD 分层，RDMA 传输），对上层的 chunk 调度屏蔽 KV 位置，使 chunk 调度近似无状态。池上再叠一层 cache-aware 策略：以在途请求数作为负载信号，只要各实例在途数极差不超过 **32** 就优先路由到缓存前缀命中更长的节点；一旦因负载优先而导致亲和缺口超过 **512** token，目标节点主动从最佳亲和节点拉取缺失 KV，避免重算。请求一完成即释放其 KV，而不是仅靠 LRU。

**2) 上下文感知调度（§3.3）——用探针逼近最长优先（LFS）。** 每组指定一条「speculative request」作为在线探针，放入高优先级队列并按**最短优先（SFS）**执行：短请求快速结束、长请求滞留，从而在 rollout 早期就把长尾组「筛」出来。Context Manager 用组内已完成请求的最大生成长度作为该组长度的估计（随信息增多自然收敛），对尚无任何完成请求的组保守地初始化为生成长度上界。之后调度切换到近似 LFS：预计长的组优先开工，而不是拖到系统负载已高时才启动。另有防饿死机制（偶尔调度长期未获得服务的组）与保守的估计更新策略。

**3) 自适应分组投机解码（§3.4）——把组上下文做成「免费」的草稿模型。** 作者先建立 SD 吞吐模型：设接受率 α、每步草稿长度 γ、批大小 B，则生成单 token 的期望时间为 $T_{SD}$，只有当 $T_{SD} < T(B,1)$ 时 SD 才划算。rollout 中 B 从 1 变到数百：小 B 时草稿开销可忽略、SD 明确有利；大 B 时目标模型转为计算受限，固定 γ 会导致收益归零甚至为负。因此 Seer 设计 **Distributed Grouped Draft Server（DGDS）**（图 6）：独立的草稿服务为每个 group 维护一棵 **Compressed Suffix Tree（CST）**，聚合该组所有请求已生成的 token 路径；推理实例内嵌 draft client，通过 `update_cst`（异步追加，批量提交）、`fetch_cst`（增量同步）与 `batch_speculate`（本地推测）三个 API 工作。分组隔离按 `request_id` 进行以避免跨请求污染。草稿长度由 **Marginal-Benefit-Aware（MBA）** 策略决定（算法 1）：先按吞吐模型算出全批最优 γ*，得到总预算 Γ* = γ*·B；若 Γ* < B 则直接关闭推测；否则按「高优先级边际收益 > λ × 低优先级边际收益」逐 token 分配，λ 默认 2，γ_max = 8。多路草稿用 beam search 保留 top-k 分支，并按后缀概率过滤低置信候选。

## 关键证据

**测试床（§4.1）**：32 节点 × 8×H800 = **256 GPU**，每节点 224 核、2 TB DRAM、4 TB NVMe（用于全局 KV 池与 DGDS）。三个负载：Moonlight（数学）、Qwen2-VL-72B（TP8，图文混合推理，LLM-as-a-Judge 奖励）、Kimi-K2（DP32/EP32，数学）。GRPO，数学任务 group size 8、开放式任务 16。基线为 veRL、StreamRL-Oracle（用 veRL trace 里的**真值** prompt 长度做分桶，即 StreamRL 调度的上界）、以及逐模型定制的 vanilla SD（Moonlight 用 SuffixDecoding γ_max=16，Qwen2-VL-72B 用 Qwen2-7B-VL 草稿模型 γ_max=3，Kimi-K2 用 MTP γ_max=1）。所有基线与 Seer 共用同一套内部 vLLM 实现，确保差异只来自调度与解码。

- **端到端 rollout 吞吐**：相对 veRL 提升 **44%–104%**（摘要称最高 **2.04×**）（图 7）。三种负载中，显存受限的 Moonlight 与 Qwen2-VL-72B 收益最大；group size 从 8 增到 16 时 Seer 平均再涨 **5%**，而 veRL 因组级调度失衡加剧而退化。StreamRL-Oracle 在 Kimi-K2 这类分布外负载上甚至不如 veRL 的 round-robin——因为它在预设分桶之外无法运行时调整实例负载。
- **长尾**：相对基线减少 **72%–94%** 的长尾延迟（图 8）。显存受限任务中最后 10% 的请求可占去最多 50% 的总时间。
- **分项拆解（表 4，第 5 次 rollout 迭代）**：Divided Rollout 单独带来最多 **42%** 吞吐提升（显存受限任务）；叠加上下文感知调度再 +**14%**；再叠加分组 SD 再加 **26%–48%**。
- **调度消融（图 12）**：仅 Divided Rollout 只把长尾压了 **21%**；加入上下文感知调度后长尾降 **89%**，并达到**先知 LFS（Oracle）** 吞吐的 **96%**。
- **SD 消融（图 13）**：自适应分组 SD 相对 vanilla SD 最高 **1.3×** 吞吐；平均接受长度比基于 CST 的 SuffixDecoding 高 **0.22**，也超过 MTP。用小型草稿模型的 vanilla SD 接受长度略高，但草稿开销使其总吞吐收益最低。
- **与 Partial Rollout 对比（§4.4）**：同样五次迭代，Seer 平均吞吐高 **43%**。端到端训练 100 次迭代的奖励曲线上，veRL 与 Seer 几乎重合，Partial Rollout 在约 **50 次迭代**后明显落后并持续偏低——作者归因于它对长输出请求的系统性偏置。
- **全局 KV 池开销（§4.5.3）**：即便每 token KV 最大的 Qwen2-VL-72B，整次迭代累计迁移量仅约 **3 TB**，相对每节点 8×400 Gbps 的 RDMA 织构可忽略；每节点花在 KV 传输上的时间低于 rollout 时长的 **0.1%**，且可与计算重叠。最忙节点的 KV 占用从未超过所分配 DRAM 预算的**一半**，说明容量导致的 miss 在实践中不出现。

## 隐含假设与批判性分析

1. **整个设计押注在「组内长度强相关」这一统计性质上**。图 4 只给出定性热力图，§4.5.1 表明预测误差让近似 LFS 丢掉 4% 的 Oracle 吞吐——看似可接受，但这是数学/图文推理这类**同质 prompt 组**的结果。对开放式写作、多轮 agentic 任务或 G 很大（BroRL、Knapsack RL 报告 G 达 512+）时，组内长度相关性会显著减弱，此时「探针估计 + 保守上界初始化（无完成请求的组一律按最大长度处理）」会同时造成过早调度长组与错误排队，长尾可能反转。论文没有给出这种负载下的敏感性分析。
2. **chunk 级重调度把正确性压力转移给了全局 KV 池**。§3.2 自己承认「chunk 级重调度会让 KV 全部重算」，其解法完全依赖 Mooncake 池的容量与带宽。§4.5.3 的「占用不超过预算一半」是**该集群该负载**的结论（每节点 2 TB DRAM、4 TB NVMe 相当奢侈）。在显存/DRAM 配置更紧或模型更长上下文（Kimi-K2 级别的 MLA/超长序列）时，池打满会退化为重 prefill，而重 prefill 恰好是最耗算力的路径——这是本文最脆弱的耦合点。
3. **同步语义的「无损」只验证到 100 次迭代、单模型**。§4.4.2 用 Moonlight 训练 100 迭代、每 2 迭代在固定 prompt 集上评测，奖励曲线与 veRL 贴合。但 RL 收敛对数值细节（批组成顺序、chunk 切分导致的前缀状态差异）非常敏感，100 次迭代不足以排除长程漂移；论文也未报告多次随机种子的方差。
4. **SD 的收益窗口在结构上很窄**。作者自己的模型指出：大 B 时 SD 边际收益为负，故 MBA 会在 Γ* < B 时直接关闭推测（算法 1 第 4–5 行）。这意味着 Seer 的第三项技术在 rollout 前期基本不生效，其价值几乎全部来自长尾阶段的低并发区间——与 §4.5.2「后期分组上下文更丰富」的说法一致，但也说明该组件对「rollout 大部分时间处于大 batch」的负载贡献有限（这也是为什么分组 SD 的增益是 26–48% 而非翻倍）。
5. **基线选择偏保守**。StreamRL-Oracle 用了真值长度却仍可能输给 round-robin，这既说明组级不可抢占是硬伤，也说明对比没有覆盖真正强的同期工作（RhymeRL、SPEC-RL 依赖跨迭代历史序列复用，Seer 在 §5 指出多数场景每轮采样不同数据、无历史可复用，但未给实验）。Partial Rollout 的对比只在一个负载上做，泛化性有限。
6. **实现重量未被量化**。DGDS 的异步 CST 同步、全局 KV 池、chunk 级调度三者叠加，论文只报告了迁移量与时延占比，没有报告 Context Manager 的决策开销、CST 服务的 CPU/内存成本，也没有报告在故障（实例宕机、CST 落后）下的行为。

## 关联脉络

- **直接对比基线**：veRL（同步共置的 SOTA 基线）、StreamRL（异步解耦 + 偏斜感知调度，此处取其 Oracle 上界）、Partial Rollout / APRIL（把长尾请求推到下一轮的非严格同步方案，本文以其奖励曲线退化作为反面证据）、SuffixDecoding 与 MTP（vanilla SD 基线）。
- **同批 OSDI 2026 RL 系统**：[[RollArt-OSDI26]]（同样利用 GRPO group 结构做冗余 rollout，但走异构解耦 + 异步路线）、[[Weave-OSDI26]]（解耦 RL 后训练的协同调度）、[[DynaRL-OSDI26]]（动态调度大规模 RL）、[[RLinf-OSDI26]]（macro→micro 流变换）、[[RobustRL-OSDI26]]（按角色的容错）。
- **复用与相邻系统**：[[Mooncake]]（全局 KV 池的直接来源）、[[vLLM]]（推理引擎）、[[KV-Cache]]、[[Prefix-Caching]]、[[Chunked-Prefill]]、[[LLM-RL-Training]]、[[Model-Parallelism]]、[[MoE]]；与在线服务侧的 [[DirectKV-OSDI26]]、[[ECHO-OSDI26]] 共享「KV 跨实例迁移代替重算」的思路，区别在于 Seer 面对的是无单请求延迟约束的 rollout 场景，因而可以更激进地做 chunk 级移动。
- **定位**：Seer 把「组采样」从一个算法事实变成一等系统资源，用同一个上下文信号同时驱动**调度**（长度）与**解码**（模式），并坚持同步语义以保住算法保真度。它代表 OSDI 2026 RL 系统里「不与 off-policy 妥协」的一支，与 RollArt、[[Weave-OSDI26]] 的异步/解耦路线形成直接对照。
