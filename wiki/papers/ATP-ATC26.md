---
type: paper
title: ATP：面向 PD 分离与张量并行 LLM 服务的负载自适应 Goodput 优化调度
full_title: "ATP: Workload-Adaptive Scheduling for Goodput-Optimized Tensor-Parallel LLM Serving with PD Disaggregation"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857038.pdf]]"
source_md: "[[3828523.3857038.md]]"
tags: [llm-serving, pd-disaggregation, tensor-parallelism, scheduling, goodput]
updated: 2026-11-29
---

# ATP：面向 PD 分离与张量并行 LLM 服务的负载自适应 Goodput 优化调度

> **原题**：ATP: Workload-Adaptive Scheduling for Goodput-Optimized Tensor-Parallel LLM Serving with PD Disaggregation

## 核心问题与洞察

在线大语言模型（LLM）服务必须同时满足首字延迟（TTFT）与生成间隔（TBT）两项服务等级目标（SLO），并在该约束下最大化有效吞吐（Goodput）（§1，§2.1）。在单模型中小规模集群（数卡至数十卡，如 Aegaeon 平均每模型数卡、OpenTela 分配 6–26 卡，§2.1）中，生产系统通常将 **Prefill/Decoding（PD）分离**与**张量并行（TP）**结合部署。然而，真实交互式、Agentic 与长文档负载具有显著的**长度偏态（skewness）**与**时变特征（time-varying composition）**（§2.2，表 1，图 1）：
- **长短请求混合且长提示贡献主导计算量**：在 Mooncake Agent 轨迹中，89.3% 的请求输入低于 16K tokens（63.6% 输出低于 200 tokens），仅 10.7% 超过 16K；但在 30 秒时间窗口内，16K 及以上长提示词贡献了 26.3%–61.2% 的输入 token 量（Conversation 轨迹中高达 48.5%–81.6%）。
- **请求阶段与长度对 TP 的需求分化（§2.3，图 2）**：在 A40 上对 Llama-3.1-8B-Instruct 的剖析显示，短 Prefill 偏好小 TP 以保持 GPU 效率（512 tokens 时 TP4 效率仅 45.0%，TP2 为 75.3%）；长 Prefill 必须使用大 TP 以守住 TTFT（64K tokens 时 TP4 将单请求耗时从 TP1 的 22.1 s 降至 6.6 s，效率回升至 83.8%）；而长上下文 Decoding 则因大 TP 降低单卡 KV 显存压力、聚合显存带宽并放大可行批大小，使单卡效率在 64K tokens 时反超 TP1（TP2 达 148.8%、TP4 达 163.9%）。
- **PD 阶段相对需求随时间漂移（§2.3，图 3）**：在 1500 秒 Agent 轨迹上，即使按 95 分位总需求（22.4 GPU）与全局 P/D 比例离线静态切分（14.5 Prefill / 7.9 Decoding），仍有 20.7% 的时间至少有一个阶段超出预算（Prefill 占 11.2%、Decoding 占 10.6%），导致排队积压并跨窗口传导。

现有方案均未能联合解决上述两个耦合决策（§2.4）：以 DistServe 为代表的静态 PD 方案离线固定并行度与 P/D 切分，无法跟踪运行时负载迁移；以 Amoeba 为代表的运行时 TP 重配置方案虽然提升了执行层弹性，却需付出通信组重建、状态重排与同步协调代价，且仍未回答“哪个请求阶段该选多大 TP、如何权衡排队与 SLO 风险、以及何时重平衡 PD 比例”这一在线调度问题。

**核心洞察**（§3.3）：与其在执行层频繁重配置运行中实例的 TP 度，不如在执行层维持**固定 TP 度的异构实例池**（同构 GPU 上配置不同固定 TP 度的实例），完全在**调度层**实现自适应。围绕这一建模（§3.1–§3.2，全联合调度在 $N=8, R=120$ 时仅放置空间即达 $N^{2R} \approx 10^{216}$ 且为 NP-hard），作者发掘出两条结构性质：
1. **决策时间尺度分离（表 3）**：Prefill 需求在 1 秒窗口内高度突发（变异系数 CV 达 1.8–2.0），但在 10–60 秒窗口下迅速平滑（CV 降至 0.1–0.5），Decoding 需求则跨窗口保持平稳（CV 约 0.2）。因此可将快速的单子请求放置与慢速的池级 PD 角色重分配解耦。
2. **阶段耦合退化为就绪依赖**：当慢路径暂时固定 PD 角色划分后，Prefill 与 Decoding 不再竞争同一批候选实例，两者间仅通过“Prefill 完成释放 KV 状态并使请求进入 Decoding 队列”这一就绪事件耦合。

## 核心设计

ATP 将联合调度问题拆解为快路径上的 Prefill 调度（SP1）、Decoding 调度（SP2）以及慢路径上的池重平衡（SP3），并在离线阶段辅以异构池配置搜索（§4.1，图 4）：

### 1. 统一在线放置框架（§4.2，算法 1）
为避免同时依赖静态长度规则（忽视排队与显存状态）或纯负载路由（忽视 TP 偏好），ATP 为 Prefill 与 Decoding 暴露统一的放置接口与共享排序规则。各阶段 $s \in \{P, D\}$ 仅需提供阶段特定的候选集 $\mathcal{A}_s(r, t)$ 与放置影响估计器（输出假设将子请求 $r$ 放置于实例 $i$ 后，所有候选实例的相对完成时间估计 $\hat{C}_{j|r \to i}^s(t)$ 与当前子请求的相对 SLO 占用率 $\rho_{r,i}^s(t)$）。共享规则综合两项代价选择最优实例（公式 3–4）：
- **池前沿代价（Pool Frontier Cost）**：以带温度参数 $\tau_s$ 的 LogSumExp 平滑最大值 $\mathrm{Frontier}_{r,i}^s(t) = \tau_s \log \sum_{j \in \mathcal{A}_s(r,t)} \exp(\hat{C}_{j|r \to i}^s(t) / \tau_s)$ 衡量放置后整个阶段池的完成前沿。较低的前沿为后续突发请求保留了更大调度余量，从而在不硬编码“短请求去小 TP、长请求去大 TP”规则的情况下自动涌现合理的 TP 选择。
- **SLO 风险代价（SLO Risk Cost）**：采用单侧二次惩罚 $\mathrm{Risk}_{r,i}^s(t) = \max(\rho_{r,i}^s(t) - \theta_s, 0)^2$，对逼近甚至越过 SLO 阈值（如 $\theta_s = 0.8$）的放置施加递增惩罚，最终以 $\mathrm{Frontier}_{r,i}^s(t) + \beta_s \mathrm{Risk}_{r,i}^s(t)$ 排序择优。

### 2. 阶段自适应放置估计器（§4.3–§4.4）
- **Prefill 放置（§4.3，公式 5–6）**：候选集 $\mathcal{A}_P$ 为当前未下线或排空的 Prefill 实例。基于实测剖析的延迟模型 $f_p(L, T_i)$，计算实例 $i$ 未完成队列的总剩余计算时间并减去当前正在运行请求的已执行时间 $e_i^P(t)$，得到 $\hat{C}_i^P(t)$；加入新请求后更新为 $\hat{C}_{p_r, i}^P(t) = \hat{C}_i^P(t) + f_p(L_r, T_i)$，SLO 占用率为 $\rho_{p_r, i}^P(t) = \hat{C}_{p_r, i}^P(t) / \mathrm{SLO}_{\mathrm{TTFT}}$。
- **Decoding 放置（§4.4，公式 7–8）**：候选集 $\mathcal{A}_D$ 首先执行 KV 显存硬约束过滤（$m_i(t) + \widehat{\mathrm{KV}}_r \le M_i^{\max}$）。由于生成总长度未知，ATP 采用更新批大小 $B^+ = B_i(t) + 1$ 与平均上下文长度 $\bar{S}^+$ 后的单步步长估计 $\hat{C}_{d_r, i}^D(t) = f_d(B^+, \bar{S}^+, T_i)$ 作为完成前沿指标，相应 SLO 占用率为 $\rho_{d_r, i}^D(t) = \hat{C}_{d_r, i}^D(t) / \mathrm{SLO}_{\mathrm{TBT}}$。

### 3. 风险感知池重平衡与排空机制（§4.5，表 4）
慢路径在不中断在途请求、不迁移 KV 状态的前提下动态调整 PD 比例：当某实例被选中转换角色时，先将其标记为 draining（停止接收新子请求），待已分配工作全部完成后再加入目标池。由于排空引入数秒至十余秒延迟，仅看当前 Decoding 需求会严重滞后（表 4 显示当前 Decoding 需求与未来 30 秒峰值需求的相关性已降至 0.747–0.748）。为此，ATP 构造**前瞻性 Decoding 风险信号**：在当前 Decoding 需求基础上，叠加正在运行或排队中的长 Prefill 请求（如轨迹研究中 $\ge 8\text{K}$ tokens）即将带来的估算 Decoding 压力，将 30 秒预测相关性提升至 0.895（Conversation）与 0.901（Agent）。重平衡器采用**双阈值迟滞（hysteresis）**触发 P→D 或 D→P 转换，并限制同一时刻至多只有一个角色转换在进行，避免并发切换引发过调。

### 4. 离线异构 TP 池选择（§4.6，表 5）
ATP 扩展 DistServe 模拟器（约 1000 行 Python），根据硬件/模型剖析曲线、代表性轨迹片段、SLO 目标与 GPU 预算，枚举异构固定 TP 组合与初始 PD 划分，筛选满足**最长请求单独执行亦不违背 SLO**（SLO-feasible）的最高 Goodput 池配置，例如在 16 卡 A40-2N 上选出 `P[4,2,2,1,1], D[4,1,1]`（表 5）。

## 关键证据

ATP 在 vLLM 之上实现了约 3000 行 Python 的全局调度器（全局固定超参数 $\tau_P=1, \theta_P=0.8, \beta_P=8$ 与 $\tau_D=0.01, \theta_D=0.8, \beta_D=0.25$），并在三套真实集群配置上基于 Mooncake 轨迹展开测试（§5.1）：A40-1N（8×A40 48GB，NVLink 成对互联，Llama-3.1-8B-Instruct，SLO 为 TTFT 30 s / TBT 100 ms）、A40-2N（双节点 16×A40，400 Gbps IB RDMA）与 H200-1N（8×H200 141GB，Qwen2.5-32B-Instruct，更严苛 SLO 为 TTFT 15 s / TBT 50 ms）。

- **端到端可持续 Goodput（90% 以上 SLO 达成率，§5.2，图 5–7）**：跨所有测试床与轨迹，ATP 平均实现 LoongServe（不含 H200，因 LoongServe 在 H200 上即使最低回放倍速亦突破 50 ms TBT SLO）的 **2.27×**、DistServe 的 **2.07×**、以及扩展搜索出非对称静态配置（如 A40-2N 上 `P[4,4,4], D[4]`）的 Static-Opt 的 **1.82×**。在 16 卡 A40-2N 上，ATP 仍分别超出 Static-Opt **1.47×**（Conversation）与 **1.34×**（Agent）。图 7 表明，ATP 的收益来自将平均 TTFT 与 TBT 同时稳定压制在 SLO 边界以内，而非以牺牲延迟换取吞吐。
- **在线放置消融（§5.3，图 8–9，A40-2N Conversation 0.9×）**：关闭重平衡的 ATP-NoReb 达到 **2.16 req/s**，显著优于纯长度路由（Length-guided）与纯状态路由（State-guided），并将 P90 TTFT 压低至 **26.29 s**（低于 30 s SLO）；开启慢路径后完整 ATP 进一步提升至 **2.41 req/s**。
- **风险感知重平衡消融（§5.4，表 6，图 10）**：在同一初始池下，无重平衡为 **2.16 req/s**，基于当前需求失衡触发的 Reactive 策略为 **2.27 req/s**，而 ATP 前瞻式风险重平衡达到 **2.41 req/s**；实测排空中位延迟为 P→D **2.62 s**、D→P **15.62 s**，印证了长排空窗口下提前预测的必要性。
- **极低调度开销与更大规模扩展性（§5.5，表 7–8）**：快路径单请求平均调度决策耗时仅 **94–310 µs**（A40-1N 为 94 µs、A40-2N 为 176 µs、H200-1N 为 310 µs），至多占端到端平均延迟的 **0.0016%**。离线池选出的配置比两组同预算替代方案高出 **14.2%** 与 **55.5%** Goodput（表 8）。在 128 卡 A40 模拟实验中，最优池依然保持异构（Prefill 含 19 个 TP4、11 个 TP2、2 个 TP1，Decoding 含 7 个 TP4，TP4 占比 66.7%），ATP 相对 Static-Opt 取得 **63.4%** 的可持续 Goodput 增益。

## 隐含假设与批判性分析

1. **忽略前缀缓存（Prefix Cache）亲和性与局部性路由**：论文在相关工作（§6）中明确指出当前 ATP 尚未针对前缀缓存局部性优化放置，且成本模型 $f_p(L_r, T_i)$ 假定全量提示词均需重新计算。在多轮对话或共享系统提示词极高的 Agent 负载中，不同实例上的 KV 缓存命中率差异可能大幅改变真实 Prefill 耗时，进而影响与 [[Mooncake]]、[[Preble]] 等系统的直接对比。
2. **输出长度不可知下基于“当前步长+长提示阈值”的代理假设**：Decoding 阶段完成估计依赖当前批步长而非剩余生成长度（§4.4），而慢路径重平衡依赖固定阈值（如 8K 输入 tokens，§4.5）来预估即将涌入的 Decoding 压力。若工作负载出现“短提示词但极长输出”（如推理链 CoT 模型输出数万 tokens 而输入仅数百 tokens），基于输入长度的 Prefill 前瞻风险信号预测能力将显著下降。
3. **固定实例 TP 粒度在长时态大跨度漂移下的天花板**：ATP 刻意回避运行时 TP 重配置，要求同构硬件上预先静态划分好异构 TP 实例组合（§4.6）。尽管离线搜索对中等规模与短时波动非常有效，但若工作负载在数小时尺度上发生剧烈的“全短请求”与“全超长请求”结构性切换，固定 TP 实例配比无法像 [[Amoeba]] 或弹性序列并行那样动态重组单实例算力上限，必须依赖论文提及但未在线闭环验证的“重跑离线搜索并重部署”（§4.6）。
4. **D→P 排空长尾与并发切换限制对突发反转的响应滞后**：实测 D→P 中位排空时间达 15.62 s（§5.4），且全局一次仅允许一个实例处于角色切换中（§4.5）。在较小池（如 8 卡仅 4 个实例）遇到剧烈且短暂的 P/D 倒挂脉冲时，排空期本身会令该实例无法服务新请求，可能短暂放大阶段间产能空窗。

## 关联脉络

- **核心对比基线与代表系统**：[[DistServe]]（静态 PD 分离与并行配置离线调优基线）、[[LoongServe]]（基于弹性序列并行的长上下文服务系统）、[[vLLM]]（ATP 实现依赖的底层执行引擎）。
- **并发与动态调度关联工作**：[[Sarathi-Serve]]（Chunked Prefill 缓解 Decode 停顿的 PD 共置方案）、[[SplitWise]]（阶段分离架构）、[[Mooncake]]（提供真实 Agent/Conversation 生产轨迹与以 KV 为中心的分离架构）、[[Llumnix]]（通过请求实时迁移实现跨实例重平衡，与 ATP 无迁移排空策略形成路线对比）、[[Preble]] 与 [[MemServe]]（前缀与分布式内存池局部性调度）。
- **并行度自适应演进**：[[Amoeba]]（运行时动态 TP 变换）与 Shift Parallelism（TP/SP 切换），ATP 则证明仅依靠**固定 TP 异构实例池 + 调度层两级自适应**即可在中小规模集群中以极低调度开销（低于 310 µs）获得显著 Goodput 收益。
