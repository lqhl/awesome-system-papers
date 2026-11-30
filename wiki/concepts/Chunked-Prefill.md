---
type: concept
title: 分块预填充（Chunked Prefill）
aliases: ["Chunked Prefill"]
tags: [llm-inference, prefill, scheduling, streaming-pipeline, kv-cache]
updated: 2026-11-29
---

# 分块预填充（Chunked Prefill） (Chunked-Prefill)

**分块预填充（Chunked Prefill）** 最初由 [[Sarathi]] / [[Sarathi-Serve]] 提出并在 [[vLLM]] 等推理引擎中成为默认机制：将长序列的 Prefill 阶段切分为固定上限的词元块（token chunks），与正在进行的 Decode 步合并批处理（piggybacking），从而在不显著牺牲算力利用率的前提下缓解长提示词对短请求与解码阶段的队头阻塞（[[Head-of-Line-Blocking]]）。

在 ATC 2026 的最新系统研究中，Chunked Prefill 的角色正从**引擎内部的批处理计算原语**，进一步演化为打通**上游检索/重排、多智能体数据流与异构多模态调度**的关键执行与控制边界（[[AgentMesh-ATC26]]、[[TwinCache-ATC26]]、[[RPS-Serve-ATC26]]）。

---

## 问题空间与范式演进

传统单体式推理将每次请求的 Prefill 视为不可分割的原子阶段：只有当全部上下文构造完成且上一请求释放计算资源后，引擎才一次性计算整个上下文的 KV Cache。在现代 LLM 应用管线中，这种粗粒度执行暴露出三类新的系统瓶颈：

1. **跨组件「停—等（Stop-and-Go）」数据流屏障**：在多智能体系统（MAS）中，外部工具返回（如 WAN 网页抓取占端到端耗时的 33.6%–64.8%）与上游 Agent 解码输出天然具有流式增量特征，但传统运行时强制等待最后一个字节到达才启动下游 LLM Prefill，将生产、传输与 Prefill 延迟完全串行暴露在关键路径上；而直接采用固定块大小的静态流式流水线，又会在工具与推理速率剧烈波动（变异系数 CV 0.13–0.75）时陷入饥饿气泡与积压振荡（[[AgentMesh-ATC26]] §3.3–§3.4）。
2. **RAG 生成前重排长尾阻塞 Prefill**：在检索增强生成中，神经网络重排器（cross-encoder reranker）需对大量 query–chunk 对联合打分，传统管线必须等全部候选重排完毕才能开始 LLM Prefill；实际上仅完成前几个高优先级层级即可锁定头部核心证据，后续低优先级重排几乎不改变头部排序，却阻塞了整个 Prefill 启动（[[TwinCache-ATC26]] §3.3）。
3. **多模态请求的极端异构与资源效率两难**：多模态大语言模型（MLLM）混合了短文本（约 10–$10^4$ tokens，TTFT 0.01–0.1 秒）、图像（$10^3$–$10^4$ tokens，通常低于 1 秒）与视频/超长文本（$10^4$–$10^5$ tokens 及以上，1–10 秒）。在中等规模共享 GPU 池（如 4× H100）中，FCFS 调度让重型请求垄断算力与显存导致严重队头阻塞；而物理拆分视觉编码与 LLM 节点的分离式部署又导致 60%–70% 甚至高达 60%–80% 的聚合 GPU 算力闲置（[[RPS-Serve-ATC26]] §2.2–§2.3, §4.2）。

---

## 核心机制分类与代表系统

围绕上述三类瓶颈，ATC 2026 三篇论文分别从**块大小闭环控制**、**上游投机流水线重叠**与**块边界调度介入**三个正交方向拓展了 Chunked Prefill：

### 1. 跨数据流边动态速率均衡（[[AgentMesh-ATC26]]）

[[AgentMesh-ATC26]] 提出 **Dynamic-Equilibrium Streaming（DES）**，将 Chunked Prefill 从引擎内部延伸至 `tool→LLM`（承接 Delta Tool Retrieval 增量条目）与 `agent→agent`（承接上游解码词元流向 Branch-Parallel Prefill）两条跨组件边界（§4.4）：

- **气泡—积压误差建模**：将流水线停顿延迟建模为 $\mathcal{L}_{stall} = \sum_{i=2}^{N}\max(0, \delta_i)$，其中 $\delta_i$ 为第 $i$ 个块到达时刻与第 $i-1$ 个块消费完成时刻之差（$\delta_i > 0$ 为消费者饥饿气泡，$\delta_i < 0$ 为积压）。
- **双侧边际敏感度闭环调控**：增大块大小 $\theta$ 会同时改变生产/传输时间与消费 Prefill 效率，单侧流控（如 AIMD）无法判定调参方向。DES 通过相邻块有限差分在线估算生产侧敏感度 $\hat{S}_{pro,i} = \Delta(T_p + T_t)/\Delta \theta$ 与消费侧敏感度 $\hat{S}_{con,i} = \Delta T_c / \Delta \theta$，以瓶颈极性 $\rho_i = \hat{S}_{pro,i} - \hat{S}_{con,i-1}$ 识别当前瓶颈位于生产侧（$\rho_i > 0$）还是消费侧（$\rho_i < 0$），再按 Newton-Raphson 步长 $\Delta \theta_i = -\delta_i / \rho_i$（裁剪至离线标定区间 $[\theta_{min}, \theta_{max}]$）驱动 $\delta_i \to 0$。
- **实测效果**：在 `vLLM v0.13.0` 上叠加 DTR 与 BPP 后，DES 额外贡献 **6%–17%** 加速（三者组合实现最高 **2.1×** 加速、Deep Research 端到端平均耗时降低 **40.6%–62.4%**），且在回放公有云速率波动轨迹时吞吐持续优于非流式（NS）与任意固定块大小静态流式方案（SS）（§5.2–§5.3）。

### 2. RAG 优先级重排与投机式分块预填充（[[TwinCache-ATC26]]）

[[TwinCache-ATC26]] 在 `vLLM 0.15.1` 上将缓存构造的紧凑候选集 $C(q)$（默认预算 $B=30$）划分为 $m=5$ 个优先级层级 $P_1 \cup \cdots \cup P_m$，实现**增量重排与 LLM Chunked Prefill 的双向重叠与投机早停**（§4.3, Alg. 1）：

- **分层触发与流水线重叠**：每完成一层 $P_i$ 的重排即合并更新当前 top-$k$ 证据列表 $T_i^k(q)$。第 1 层结束后立即调用 `StartChunkedPrefill` 启动 LLM Prefill；在 LLM 为当前证据构建 KV Cache 的同时，重排器并行处理下一优先级层。
- **局部 KV 失效与无损衔接**：当后续层级 $P_i$ 更新了尚未被 Prefill 消费的尾部证据时，系统直接替换待预填充输入而不丢弃已完成的前缀 KV Cache；若新发现的高分证据推翻了已经完成 Prefill 的头部位置，则调用 `InvalidateErrorKVCache()` 仅丢弃受影响位置之后的错误 KV Cache，并通过 `ContinueChunkedPrefill` 从变更处重算。
- **头部稳定性早停**：每层结束检查 top-$r$ 证据是否收敛（$T_i^r(q) = T_{i-1}^r(q)$，默认 $r=3$），稳定即终止剩余低优先级层重排。
- **实测效果**：在 8 个 QA 数据集上减少 **32.5%–52.6%** 的重排计算对数并保持回答质量无损，稳态吞吐最高达到标准 vLLM RAG 的 **2.44×**；在 50 ms 通信延迟的云边协同仿真中，完成第 3 层后即向端侧传输并启动分块预填充，实现了重排、网络传输与预填充的三重重叠（§5.2–§5.5）。

### 3. 复用分块边界进行多模态优先级穿插（[[RPS-Serve-ATC26]]）

[[RPS-Serve-ATC26]] 不修改 [[vLLM]]（`0.21.1` V1 引擎）默认的 Chunked Prefill 切分机制，而是直接将 **chunk 边界用作细粒度抢占与调度介入点**（§3.5–§3.7, §4.1）：

- **准入成本聚类而非静态模态映射**：针对不同模型视觉编码与 LLM Prefill 耗时占比的巨大差异，前端结合线性回归（文本）与 90 分位回归（图像/视频）预测 `(latency, memory)` 准入成本，并通过 $k=3$ 聚类将请求动态划分为 **Sand（沙砾，轻量延迟敏感）**、**Pebbles（卵石，中等开销）** 与 **Rocks（巨石，重型长序列）**，避免超长文本被误判为轻量或短视频被过重惩罚（§3.3–§3.4）。
- **老化优先级与块边界穿插**：Scheduler 每次迭代按跨队列动态优先级（静态层级权重 + 有界指数老化项，防止 Rocks 饥饿）计算调度分值，借助 vLLM Chunked Prefill 边界让刚到达的轻量 `Sand` 请求直接穿插进长 `Rock` 请求各 chunk 之间执行；若显存受限则复用 vLLM 基于重计算的抢占机制（§3.5, §4.1）。
- **实测效果**：在 4× H100 单节点上相比全卡 TP vLLM 将归一化延迟降低 **5%–30%** 同时维持 **1%–15%** 低空闲率；相比分离式基线 [[ModServe]]，跨模型平均提升 GPU 利用率 **65%**、平均 TTFT 最高降低 **9.3×**（LLaVA-72B 从 28 秒降至 3 秒）（§4.2）。

---

## 横向对比：共识、分化与系统张力

| 维度 | [[AgentMesh-ATC26]] (DES) | [[TwinCache-ATC26]] | [[RPS-Serve-ATC26]] |
|---|---|---|---|
| **核心定位** | 跨 `tool→LLM` / `agent→agent` 边动态平衡流水线 | RAG 增量重排与 LLM Prefill 重叠 | 共享 GPU 池多模态请求跨块边界调度 |
| **Chunked Prefill 角色** | 端到端数据流主动流控执行底座 | 上游分层事件驱动的投机消费端 | 引擎内既有的抢占与批穿插边界 |
| **块大小调控机制** | 在线闭环动态调优（边际敏感度 + Newton-Raphson） | 由上游重排优先级层级与预算 $B$ 隐式决定 | 静态复用 `vLLM` 默认 chunk 配置（不修改） |
| **投机性与回滚语义** | 消费已产出确定增量，无 Prefill 回滚 | **有投机**：尾部变化直接替换，头部推翻触发 `InvalidateErrorKVCache()` | **无内容投机**：请求 token 确定，显存紧张时触发重计算抢占 |
| **主要收益指标** | 端到端耗时降 **40.6%–62.4%**（MAS Deep Research） | 吞吐最高 **2.44×**，重排对数降 **32.5%–52.6%** | 相比 vLLM 延迟降 **5%–30%**，相比分离基线 TTFT 最高降 **9.3×** |
| **主要代价 / 风险** | 敏感度估计依赖局部线性假设与边界裁剪 | 论文未量化实际回滚率与高 QPS 下重算开销 | 被穿插/抢占的 `Rocks` 在均值与尾部承受更高 TPOT |

### 共识与演进脉络
1. **从「保 Decode」走向「消屏障与压 TTFT」**：[[Sarathi-Serve]] 最初用 Chunked Prefill 解决长 Prefill 拖垮同批 Decode 延迟（TPOT）；而在 ATC 2026 这批系统中，Chunked Prefill 的首要价值扩展为**打破跨阶段等待屏障**（[[AgentMesh-ATC26]]、[[TwinCache-ATC26]]）与**在共享集群中为高优先级轻量请求切出低 TTFT 缝隙**（[[RPS-Serve-ATC26]]）。
2. **与非顺序语义/分支重构正交**：Chunked Prefill 本质上仍沿着因果前缀（causal prefix）按顺序增量推进计算；而当上下文由多个独立子任务组成时，[[AgentMesh-ATC26]] 进一步指出纯线性分块不足以消除掉队分支等待，需与 **Branch-Parallel Prefill（BPP）** 结合——先对各分支独立流式预填充，再在解码前通过不到 1 ms 的 RoPE 原地旋转完成位置重对齐（§4.3）。

### 设计分化与潜在张力
1. **单请求闭环流控 vs. 跨请求抢占干扰**：[[AgentMesh-ATC26]] 的 DES 假设消费端敏感度 $\hat{S}_{con,i}$ 主要由当前块大小 $\theta$ 决定，从而将 $\delta_i \to 0$；但在 [[RPS-Serve-ATC26]] 的多租户共享池中，高优先级 `Sand` 请求会在 chunk 边界随时插入甚至抢占重型流式请求，使下游 LLM 的有效消费速率产生外部阶跃抖动。如何区分「自身块大小不当」与「被其他租户抢占」，是两者叠加时尚未解决的控制律张力。
2. **投机重叠的浪费边界**：[[TwinCache-ATC26]] 依赖绝大多数查询在前 3 层即收敛头部证据，从而掩盖重排延迟；但一旦低优先级层出现高分文档推翻已预填充前缀，不仅产生 `InvalidateErrorKVCache()` 的重算损失，在饱和负载下还可能放大队列排队抖动（[[TwinCache-ATC26]] §7 批判分析指出实际回滚率尚待实测量化）。相比之下，[[RPS-Serve-ATC26]] 仅在显存不足时被动触发重计算抢占，但在其评估中也同样观察到重计算对 `Rocks` 尾 TPOT 的负面影响（§4.2 图 11）。

---

## 开放挑战

1. **多租户并发下的端到端联合调度**：[[AgentMesh-ATC26]] 聚焦单请求内部各边的速率平衡，[[RPS-Serve-ATC26]] 聚焦跨请求多队列优先调度；当集群同时承载并发 Agentic DAG、投机 RAG 与多模态请求时，如何在「单流自适应分块（DES）」与「跨流优先级抢占（RPS）」之间建立联合稳态控制，避免控制震荡与重算雪崩，仍待系统级建模。
2. **非 LLM 阶段对分块边界的「硬阻断」**：[[RPS-Serve-ATC26]] 揭示对于视觉编码占主导的 MLLM（如 Gemma-31B、InternVL-38B），视觉编码阶段本身无法直接套用 LLM token 级 Chunked Prefill，仍会形成粗粒度占用块（§2.2, §4.5）。如何在视觉编码、跨网络检索与 LLM Prefill 之间构建统一的细粒度可抢占/可流式抽象，是全栈服务系统的难点。
3. **投机/抢占重计算的显存卸载与成本感知**：无论 [[TwinCache-ATC26]] 的局部失效重算还是 [[RPS-Serve-ATC26]] 的 vLLM 重计算抢占，都在高算力压力下以额外 GPU FLOPs 换取 TTFT。结合选择性 KV 卸载（offloading）、部分前缀保留（prefix/position-independent attention）或动态关闭投机重叠（高负载降级策略）是极具价值的改进方向。

---

## 相关页面

- [[AgentMesh-ATC26]] — 提出 DES 动态平衡流式分块预填充，打通工具与 Agent 间速率波动管道
- [[TwinCache-ATC26]] — 提出优先级分层重排与投机式分块预填充重叠及局部 KV 失效机制
- [[RPS-Serve-ATC26]] — 复用 vLLM Chunked Prefill 边界实现多模态请求的模态感知抢占与穿插调度
- [[vLLM]] / [[Sarathi-Serve]] / [[KV-Cache]] / [[Head-of-Line-Blocking]]
