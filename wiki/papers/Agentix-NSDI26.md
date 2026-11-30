---
type: paper
title: "Agentix：把 LLM Agent 当通用程序来调度的服务引擎"
full_title: "Agentix: An Efficient Serving Engine for LLM Agents as General Programs"
venue: NSDI
year: 2026
source_pdf: "[[nsdi2026-luo.pdf]]"
source_md: "[[nsdi2026-luo.md]]"
tags: [llm-serving, agentic-programs, preemptive-scheduling, mlfq, prefix-cache]
updated: 2026-11-30
---

# Agentix：把 LLM Agent 当通用程序来调度的服务引擎

> **原题**：Agentix: An Efficient Serving Engine for LLM Agents as General Programs

## 核心问题与洞察

论文先把「agentic program」形式化：一个动态 DAG，节点是 LLM 调用与外部中断（tool call、代码执行、人），图的形状运行时才长出来（§2、图 1）。据此把一个程序的端到端时延拆成三段（§3）：**等待**（调用的排队时间）、**执行**（前向计算）、**中断**（等工具或人）。三段里只有前两段归服务引擎管。

作者给出的因果链是两级队头阻塞。**调用级**：长 decode 的调用挡住短调用（图 2b，max batch=2 的 Gantt 图）。**程序级**：即使上了抢占（MLFQ），长程序的后续调用仍会反复抢到高优先级、把短程序饿死；图 2c 里 MLFQ 的总等待时间 18 与 FCFS 完全相同。换成「按程序已完成服务量排优先级」的 PLAS 后降到 12（图 2d）。

两个支撑观察。其一，负载升高后等待成为主导项（图 5、图 6）：短调用、短程序的「等待/执行」比远高于长调用，说明瓶颈不在算子效率。其二，**前缀复用是程序内现象**（§3.2、图 7）：同一程序内的 KV 命中率在各输入长度下都 >90%，跨程序则随输入长度指数衰减——跨程序只共享 system prompt。前者决定调度该以程序为单位，后者决定跨引擎路由必须保住程序亲和性。

核心洞察是把操作系统的「进程」搬过来：不在乎单个调用的长短，而在乎**这个程序到目前为止已经吃掉了多少服务量**。这是一个非透视（non-clairvoyant）的代理指标，不需要预测输出长度。

## 核心设计

四个组件（图 8）：有状态 frontend、全局 process table、program-aware scheduler、locality-aware load balancer。

**进程表（§4.2.1）**是全部决策的依据，每个程序一行：累计服务时间、累计等待时间、当前所在 engine、线程（活跃调用）元数据、最近一次调用到达/完成时间。表就是「程序级上下文」的落地形式。

**PLAS**（单线程）：优先级 p(c_j) 取该程序此前所有已完成调用的运行时间之和（式 1，在 markdown 里被替换成图片）。表里的标量在调用完成时更新一次（Alg.1 第 4 行），调度时只做一次查表，代价 O(1)。

**ATLAS**（多线程 DAG）：程序完成时间由关键路径决定（图 9），所以优先级要沿路径累积（式 2：递归地把父调用优先级与运行时间合起来）。工程上做了简化：表里**只维护一个标量**——已观测到的最长关键路径，每个活跃调用继承它，完成时只有更长才覆盖。副作用是同一程序的并行调用天然拿到同一个优先级，等于把同程序的线程做了 gang scheduling，避免掉队线程拖住整个程序。

**抢占与离散化（§4.2.2）**：连续优先级会退化成最坏情况轮转，所以把优先级分桶到 K 个队列，到达时**直接按分桶落位**（而不是经典 MLFQ 一律进 Q1，图 10），quantum 耗尽后降级，队列内 FCFS。反饥饿用程序级而非调用级的判据：当 (W_p+W_c)/(T_p+T_c) ≥ β 时把调用提到 Q1，且只清零调用级的 W_c、T_c，这样同程序的线程倾向于一起被提升，不会重新退化成「长程序的调用插队打断短程序」。

**内存侧两个配套（§4.2.2）**：多步调度（每 N 个 decode step 才跑一次 scheduler，并在 GPU 上多放一点请求做超配），以及重写的 swap kernel——vLLM 原本逐块 `cudaMemcpyAsync`，本文把所有 KV block 聚进一块连续 host buffer 一次搬完。

**负载均衡（§4.3、Alg.2）**只用一条阈值规则：≤2048 token 的请求走 least-used 引擎（这类请求在任何引擎上都有 ≥75% 命中率，钉死反而造成倾斜），更长的请求钉在程序所在引擎以吃前缀复用。相比维护全局前缀树的方案，代价是丢失跨程序的长前缀机会。

实现约 5K 行 Python + CUDA/C++，构建在 vLLM v0.6.1 之上，只改调度器与 swap kernel；多引擎版 `AsyncMultiLLMEngine` 用独立进程 + `mp.Queue`/`mp.Pipe`（§5）。

## 关键证据

平台（§6.2）：GCP a2-ultragpu-8g，8×A100-SXM4-80GB NVLink，LLaMA-3.1-8B / 70B / Falcon-180B 分别用 1 / 4 / 8 卡；程序（不是调用）按 Poisson 到达。

四个负载（§6.1、图 11）：ShareGPT 对话（每程序平均 6.66 次调用、最长 80；平均 277 decode / 256 prefill）、BFCL 工具调用（平均 10.75 次、最长 70；735 prefill / 34 decode，prefill 主导）、LATS 上的 MCTS（平均 159.7 次调用；467 / 72.6）、以及三者等比例混合。

- **单引擎（§6.3、图 12）**：ShareGPT 与 BFCL 上达 vLLM 的 8×、vLLM-opt 的 2×、MLFQ 的 1.5×；LATS 上 5× / 2× / 2.5×；Mixed 上最高 15× / 5× / 5.5×。
- **尾延迟（图 13）**：8 个场景里 7 个优于 MLFQ 与 vLLM-opt，P95/P99 约束下吞吐最高 1.7×。MLFQ 在 ShareGPT 上平均值好但 P95/99 明显差，这是它饿死长程序的直接证据。
- **多引擎（§6.4、图 14）**：4×8B、2×70B，相对 RR / least-used 最高 1.4×，基本追平带全局前缀树的 Preble 而不需要维护前缀树；副本数线性扩展（图 15）。
- **离线批处理（§6.5、图 16）**：makespan 降 10–40%；4000 个程序时 MLFQ 直接 OOM（>1.2 TB swap 空间被撑爆）。
- **swap kernel（图 18）**：swap 次数最多降 18×、swap 时间 3–7×、吞吐 1.3×。
- **收益边界**：收益随到达率单调放大，低负载时三者差异收窄；Mixed 负载收益最大，说明异构程序混合才是这套调度最占优的场景。

## 隐含假设与批判性分析

1. **8× 的口径里混着缓存收益**。vLLM 基线没有开 prefix cache，而图 7 显示同程序前缀命中率 >90%——也就是说 8× 里相当一部分来自复用而非调度。作者自己更保守的数字是「相对 vLLM-opt 2×、相对 MLFQ 1.5×」，摘要只报了 4–15×。
2. **程序边界靠 session 显式声明**。用户必须用 Agentix 的库、程序启动时发 `start_session`（§5）。服务端自己发起的调用链、跨框架的 multi-agent 系统、以及「一个 session 里跑多个逻辑程序」都无法表达；而整个 ATLAS 的正确性都建立在这个边界上。
3. **ATLAS 的关键路径估计是乐观下界**。它只回填已观测到的最长路径，DAG 的真实结构未知，一个新开的并行分支会让估计瞬间过时；论文没有测「分支深度不均」的负载（LATS 是最温和的一类 DAG）。
4. **β 是唯一的公平性旋钮，且没有扫描**。反饥饿阈值 β 同时决定平均延迟和尾延迟，论文只给了默认值下的 P95/99，没有给出 β 的敏感性曲线，也没有多租户权重或 SLO 分级。
5. **2048 这个阈值是硬编码**。它来自「≤2048 时跨引擎命中率 ≥75%」的观察，但该观察只覆盖 ShareGPT 与 MCTS 两个 workload，换模型（不同 system prompt 长度）或换 agent 框架后阈值需要重定，论文未讨论。
6. **没有和阶段级优化叠加测**。vLLM-opt 开了 chunk-prefill、prefix-caching、多步调度，但 PD 分离、KV 分层、speculative decoding 都没有进组合实验；程序级调度与阶段级切分是否互相打架（例如 ATLAS 让长程序整体降级后，它的 prefill 还能不能被切）没有回答。
7. **规模上限停在 6 个副本**。论文的扩展性论证是「同 SLO 下最大到达率随副本线性增长」（图 15），但进程表与 least-used 查询都是控制面单点，几百副本时的一致性开销未测。
8. **一个未测的公平性反例**：短程序被优先意味着一个反复提交短程序的租户可以持续挤占长程序，论文的公平性分析只有 P99 延迟，没有按租户/按程序类别的分配公平性。

## 关联脉络

- **调度谱系**：Orca 的迭代级调度与 vLLM 的 PagedAttention 提供执行底座；MLFQ 这条线来自 Tiresias（DL 训练）与 LAS/PFabric（信息不可知的网络调度），本文把它从「调用级」推到「程序级」。[[FastServe-NSDI26]] 是同一家族的上一代——用输入长度决定 skip-join 队列，只做到单请求粒度；Agentix 把「累计服务量」换成程序维度的量。
- **程序/应用级服务**：Parrot 把静态 application graph 提交给引擎、语义变量做跨调用的数据流优化；Agentix 明确不要求静态图，改为运行时建 IR。跨引擎侧，Llumnix 的迁移、Mooncake 的 PD 分离、Preble 的全局前缀树都是被本文定位为「对独立请求有效、对程序无效」的前作。
- **技术族归属**：[[LLM-Serving]] 的调度分支、[[Prefix-Caching]] 的命中率不对称现象、[[KV-Cache]] 的换出/搬运开销、[[AI-Agent-Systems]] 的 agent 运行时抽象。
- **同批对照**：[[Libra-NSDI26]] 在请求内部切分以平衡 prefill/decode，与本文的「请求间优先级」正交，可组合；[[JITServe-NSDI26]] 处理长度信息不精确时的 SLO 决策，正是 ATLAS 关键路径估计的同类问题；[[ServeGen-NSDI26]] 提供生产负载刻画，可用于校准本文对「程序调用数长尾」的合成假设。
- **可迁移判据**：把「程序」而不是「请求」作为调度实体，这一抽象可以下推到 [[Agent-Memory]] 的多轮记忆管理与 [[LLM-Agentic-Optimization]] 的推理时搜索预算分配——两者都在优化「一次任务的总 token 成本」，与本文的累计服务量是同一个量的不同视角。
