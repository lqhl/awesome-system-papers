---
type: paper
title: LMETRIC：用一次乘法取代超参调优的 LLM 请求路由
full_title: "Simple is Better: Multiplication May Be All You Need for LLM Request Scheduling"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-zhang-dingyan.pdf]]"
source_md: "[[osdi26-zhang-dingyan.md]]"
tags: [llm-serving, request-routing, kv-cache, load-balancing, prefix-caching, scheduler]
updated: 2026-11-30
---

# LMETRIC：用一次乘法取代超参调优的 LLM 请求路由

> **原题**：Simple is Better: Multiplication May Be All You Need for LLM Request Scheduling

## 核心问题与洞察

集群级 LLM 服务中，全局调度器要把每个请求路由到某个 serving instance，需要同时满足两个目标（§1）：

- **KV cache（`KV$`）感知**：若请求的前缀命中实例已缓存的前缀，该实例可跳过对应 token 的 KV 计算，prefill 与 decode 都变快。论文全文把 KV cache 记作 `KV$`。
- **负载均衡**：否则请求会堆到少数实例上，排队延迟吞掉前缀命中带来的收益。

问题在于二者**互相冲突**。作者把已有做法归纳为三类组合器，逐一试验并指出其结构性缺陷（§4）：

| 组合策略 | 代表 | 核心问题 |
|---|---|---|
| 线性加权 | BAILIAN 线上调度器、ai-Dynamo | 需按负载调超参，且静态权重在运行时并非最优 |
| 过滤式 | AIBrix 的 prefix-cache 策略 | 阈值同样需调；判定失衡后**完全放弃** KV 感知，偏向均衡 |
| 模拟式 | llm-d（VIDUR 模拟器）、PolyServe | 需 per-model / per-hardware / per-deployment 建模，误差导致失衡 |

三个「Cons」都有实测支撑：

- **线性组合只有一自由度**（图 6b 中 $\lambda$）。在 Qwen3-30B 上扫 $\lambda$，ChatBot 最优 **0.7**、API 最优 **0.55**，尽管二者 KV 访问模式相似；且 TTFT 随 $\lambda$ 先降后升存在拐点（图 11）。拐点外失衡是主因：同一 400 秒突发窗口内取 16 个实例中 prefill 时间标准差最大的两个，$\lambda=0.9$ 时两者均值 **3.57 s vs 2.17 s**，$\lambda=0.7$ 时 **3.43 s vs 3.40 s**（图 10）。作者进一步指出最优 $\lambda$ 本身随负载漂移：GPU 空闲时应更偏 KV，出现失衡时应更偏均衡，而「据我们所知所有已有工作都用整段服务期固定的权重」（§4.4）。
- **过滤式**在 Coder 轨迹上把阈值从 4 提到 16 可让 P50 TTFT 改善 **44%**、P50 TPOT 改善 **15%**，但 API 轨迹上 16 才是好选择；且一旦判定失衡就忽略 KV，即使「命中带来的计算削减本身就能降负载」也不用（§4.5，图 12）。
- **模拟式**最依赖工程：把一个为 Qwen2-7B 调的模拟器直接用于 Qwen3-30B，与专门调优的模拟器相比，TTFT / TPOT 尾延迟相差 **75.6% / 79.7%**（图 15，图 16）；即便调好，仍有约 **10%** 请求的 TTFT 预测误差超过 **20%**，在 ToolAgent 轨迹上 TPOT 尾延迟比最好的线性组合方法差 **71.1%**（§4.6）。

**核心洞察**（§5，图 17）：把线性组合里的**加法换成乘法**。线性式 $\lambda \cdot KV_i + (1-\lambda)\cdot LOAD_i$ 在比较两个实例 $i,j$ 时，乘法式 $KV_i \cdot LOAD_i$ 中的「超参」在不等号两边相消——即使用 $\lambda KV_i \cdot (1-\lambda)LOAD_i$ 形式，$\lambda(1-\lambda)$ 也在比较中被约掉。于是乘法的**排序趋势与线性组合一致，但无需为任何负载调参**。这看似取巧，但作者给出了它何时会失效的**可判定的数学条件**，并证明该条件在真实轨迹中几乎不出现。

## 核心设计

### 1. 分析框架与 indicator factory（§3）

为了做「同策略不同实现」的公平对比，作者用 **Rust** 写了一个独立 router（可与任意引擎配合）。动机很实在：AIBrix 对 vLLM 策略的 Go 重实现比 vLLM 的 Python 版快 **6.2×**（后者有一个已被上游确认的性能 bug），而作者的 Rust 实现又比 AIBrix 快 **1.2×**（§3）。核心组件是 **indicator factory**：把各策略所需的 per-instance 指标自动收集并在需要时计算，且为了可扩展性**搭在实例响应上顺带采集**（长连接 + 从响应头提取）。编程模型让策略表达为对符号化指标的几行函数，再加 filter / select_min / select_max 原语；图 4 用 5 行复现了 vLLM 的 `4·Q-BS + 1·R-BS`。

### 2. 两个指标的选择（§5.1）

最终评分是 **P-token × BS**（算法见图 17b，仅 4 行）：

- **KV 感知指标 = P-token（新 prefill token 数）**，即 $\text{len}(\text{prompt}) - \text{KV\_hit}$，把「命中后实际要算的 token 数」与「该实例已排队待 prefill 的 token 数」合在一起。相比常用的 $1-\text{KV hit ratio}$（Preble、AIGW 采用），P50 TTFT 低 **14.4%**、P95 TTFT 低 **42.8%**（图 18a）。原因是二者命中率相当（图 18b），但 P-token **额外计入了排队 prefill token**，因此能绕开「命中率高但 prefill 队列很长」的实例（图 18c）。
- **负载指标 = BS（batch size）**。相比 ai-Dynamo / AIGW 用的 #Tokens，BS 更好（图 19a）：P-token 已经覆盖 prefill 负载，因此这里只需要一个 **decode** 负载指标；而 decode 时间对 BS 更稳定——batch 大时 decode 变慢，但「token 多」不等于「decode 慢」，因为小 batch 下 `KV$` 会摊销这部分成本（图 19b）。

### 3. 乘法的失效条件与两阶段检测（§5.2）

**失效机理**：只有当「一组实例即将过载、但其 BS 增长抵不过 KV 命中带来的 P-token 下降」时乘法才失效，这需要一个 **KV Cache 热点**——某些前缀被反复访问却只缓存在少数实例上。作者把请求按共享前缀分为类别 $c$（实际对应一个应用或一个用户：同一 system prompt + 相似对话历史），把集群分为缓存了 $c$ 前缀的 $M$ 与其余 $\bar M$。设 $x$ 为窗口内 $c$ 类请求占比，$\bar x = 1-x$，在「最坏情况下 $c$ 类请求全部落到 $M$」的假设下推出：

$$\frac{BS_t}{BS_{\bar t}} \approx \frac{x\cdot QPS/|M|\cdot t + BS_0}{\bar x \cdot QPS/|\bar M|\cdot t + BS_0}$$

于是失衡程度由两个比值决定：**类别热度** $x/\bar x$ 与**缓存覆盖度** $|M|/|\bar M|$。由此得到判据

$$\frac{x}{\bar x} \le \frac{|\bar M|}{|M|} \quad\Longrightarrow\quad BS_t \le BS_{\bar t}$$

即「该前缀被缓存在足够多实例上，能吸收自己的流量份额」时不可能出现热点失衡。作者以每分钟窗口采样 KV 命中最高的一批请求类，在全部四条轨迹上**每个被采样的类都满足该式**（图 20）。反向验证则在 BAILIAN 的部分生产负载中找到了一个真实热点：一个 thinking 型 workload 在第 11 分钟附近出现共享同一前缀的长请求突发，此时 $x/\bar x > |\bar M|/|M|$，LMETRIC 在该窗口内**打不过纯负载均衡**（vLLM）（图 21）。

**两阶段检测器**：阶段一只实时监控 $x/\bar x$ 与 $|\bar M|/|M|$，违反判据即告警（为控制开销只跟踪命中率最高的请求）；由于推导基于最坏假设，该式只是**必要非充分**条件，于是阶段二在告警后逐请求追踪，只有当连续 $2|M|$ 个请求在热点实例 $m\in M$ 上的乘法评分确实优于非热点实例 $m'\in\bar M$ 时才真正把 $M$ 从候选里剔除（§5.2）。

### 4. 关于 PD 分离与异构的立场（§7）

论文明确只做 **PD 共置**（prefill 与 decode 同实例）：易维护、不依赖实例间高速网络、在某些条件下性能更好。作者论证 PD 分离下调度反而更简单：decode 路由只需 BS 或 #Tokens 这类简单指标；prefill 路由用「命中后的新 prefill token 数」单个指标就自然同时兼顾 KV 与 prefill 均衡，无需显式调参。异构部署则靠「provider 在逻辑上按 单模型 × 单 GPU 型 切分成多个集群」来回避，每个集群内部仍是同构池。

## 关键证据

实验平台为 **16×NVIDIA H20（96 GB HBM）**、16 个实例，router 跑在 160 核 Xeon + 1 TB DRAM 上，实例用 vLLM-v1（v0.12.0，含 chunked prefill 与快速 kernel）；模型覆盖 dense 的 Qwen2-7B 与 MoE 的 Qwen3-30B（§4.1）。轨迹为 ChatBot(Qwen)、Agent(Qwen)、Coder（BAILIAN 专用集群 2025 年 11 月单日）、ToolAgent(Kimi)，均含**哈希化请求内容**，因此可精确重放 KV 命中行为（AzureLLM-Trace、BurstGPT 缺此字段）；轨迹按测试床能力缩放到**最大负载的一半**（§4.1，图 5）。所有基线（含 vLLM、BAILIAN、Dynamo、llm-d、Preble、PolyServe）都在同一 Rust 框架内重实现并逐负载调好超参，以消除实现差异。

- **对比生产调度器（§6.1，图 22）**：ChatBot 上相对 vLLM 平均 TTFT 降 **92%**、平均 TPOT 降 **24%**；相对次优的 llm-d 在 TTFT 相近时 P99 TPOT 低 **13%**。摘要把总收益表述为「相比 vLLM-v1 与线上调度器，TTFT 降 **92% / 39%**，TPOT 降 **24% / 51%**」。KV 命中率与其它 KV 感知策略相当且显著高于 vLLM（图 24），同时负载比 llm-d 更均衡（图 25）。唯一例外是 ToolAgent 轨迹：平均 TTFT 比 llm-d **高 10%**（模拟器对 prefill 负载的估计更准），但 TPOT 低 **30%**。请求率提高时差距扩大（图 23）。
- **对比研究型调度器（§6.2，图 26–28）**：相比 Preble，平均 TTFT 降 **56%**、平均 TPOT 降 **8%**，P99 TTFT 降 **45%**、P99 TPOT 降 **16%**；原因是 Preble 在轨迹上大部分时间落到线性组合 fallback 分支（图 27）。相比 PolyServe 在所有请求率下 TTFT/TPOT 的均值与 P99 都更低——这源于目标不同：PolyServe 刻意制造负载梯度（在 18.75 req/s 下集中打满 0–8 号实例、让 9–15 号空闲以便缩容），LMETRIC 则把同一总量摊到全部 16 个实例（图 28）。
- **线上灰度（§6.3，图 29）**：LMETRIC 已是 BAILIAN 一个 **Qwen3.5-27B** 集群的调度器，2026 年 5 月某日把原流量按 **1/3 : 2/3** 分到 LMETRIC 集群（数百张 GPU）与旧调度器集群，并令两边 reqs/GPU 相同。内部看板显示平均 TTFT 降 **39%**、平均 TPOT 降 **51%**。
- **单点收益归属**：仅给 vLLM 加上 KV 感知就能让平均 TTFT 改善 **84%**、TPOT 改善 **17%**（§4.2，图 7）；KV 命中率也随之上升（图 8）。作者还观察到命中率不仅利好 prefill，也让实例把更多 GPU 时间让给 decode。

## 隐含假设与批判性分析

1. **「同构单模型单集群」是全部结论的前提**。§7 用「provider 会在逻辑上切分成单模型 × 单 GPU 型的集群」把异构问题推给部署者。但现实中的多模型混布（见 [[Prism-OSDI26]] 的生产轨迹：平均只有 23%–50% 的模型并发活跃、活跃集每小时变化 54–766 次）恰恰是当前成本优化的主战场；若一个集群内既有 dense 又有 MoE、既有 H20 又有其它卡，P-token 与 BS 的可比性会因模型/硬件不同而破裂，乘法评分失去意义。论文的 H20-only、单模型设定回避了这一维度。
2. **P-token 依赖「实例上报已排队 prefill token」这一精细指标**。indicator factory 靠响应头捎带采集，这要求引擎暴露 chunked-prefill 队列的实时 token 数。论文只在自己可控的 vLLM-v1 上验证；对闭源或结构不同的引擎（如 PD 分离部署、或在 decode 时做 speculative decoding 使「后续 token 数」不可预知），该指标的可得性与精度未讨论。
3. **失效检测器的必要非充分性是靠工程补丁而非理论闭合**。阶段二用「连续 $2|M|$ 个请求」作为触发条件，这个 $2|M|$ 缺乏推导，属于经验常数；且阶段一「只跟踪命中率最高的请求类」意味着一个**低命中率但高热度**的类可能逃过监控——虽然低命中率下乘法本就不太会失衡，但论文未给出该近似的误差界。更根本地，判据 $x/\bar x \le |\bar M|/|M|$ 是在「全部落到 $M$」的最坏假设下导出的，因此对真实路由行为偏保守：一旦告警就剔除 $M$，会**牺牲本可安全利用的命中**，这个代价在论文中未被量化。
4. **KV 热点在生产中并非「极其罕见」**。§5.2 一面说在四条轨迹上没观察到，一面又说在 BAILIAN 的部分生产负载里**找到了一个**（图 21）。这是诚实的报告，但也说明结论「extremely rare in practice」的样本量与选择偏差值得警惕：被检查的只是「部分生产负载」的一个子集，且该例已导致 LMETRIC 在该窗口内劣于 vLLM。
5. **收益的量级可能部分来自框架而非策略**。所有基线都在作者的 Rust 框架内重实现，作者声明「已验证重实现不慢于原实现」，并给出了 6.2×/1.2× 的对照。但线上灰度只对比了「新调度器 vs 旧调度器」，未把「Rust router 本身」的贡献从「乘法评分」中剥离——39% / 51% 是两者合力的结果。
6. **PD 共置的选择把长上下文与分离式部署排除在外**。作者引用了 PD 共置在某些条件下更优的结论，但当 TTFT SLO 严格、prompt 很长时，共置的 prefill 会阻塞 decode；此时「P-token × BS」中 BS 只反映 decode 侧压力，对 prefill 与 decode 相互干扰的建模缺失。

## 关联脉络

- **被对比的三类组合器与代表系统**：[[vLLM]]（纯负载均衡 JSQ 变体，`4·Q-BS + 1·R-BS`）、BAILIAN 线上调度器（线性组合）、ai-Dynamo（线性组合，用 #Tokens 作负载指标）、llm-d（模拟式，基于 VIDUR 的 TTFT 预测）、AIBrix（过滤式 prefix-cache 策略）、`Preble`（过滤 + 线性组合混合）、PolyServe（模拟式 + 负载梯度以配合自动扩缩）。作者开源了 router（blitz-router）与全部轨迹（qwen-bailian-usagetraces-anon）。
- **正交的实例内调度**：`Sarathi-Serve` 的 [[Chunked-Prefill]]、VTC 的 token 级准入控制、FairBatching 的 prefill/decode token 优先级分析——全局路由降低过载，实例内调度再处理剩余冲突。
- **同批次相关**：[[Prism-OSDI26]]（跨模型显存气球，把「用哪个实例」的问题扩展到「模型放哪张卡」，且给出 KVPR 这一与 P-token/BS 思路相映的「压力比」指标）、[[EcoServe-OSDI26]]（跨实例编排以减少数据移动）、[[Strata-OSDI26]] 与 [[ECHO-OSDI26]]（KV/上下文缓存的容量与预取，直接决定 P-token 的可达命中率）、[[Hwang-PipelineServing-OSDI26]]（并行策略侧的时延-吞吐权衡）。KV cache 的生产特性可参考作者团队前作《KV cache in the wild》。
- **概念页**：[[LLM-Serving]]、[[KV-Cache]]、[[Prefix-Caching]]、[[Disaggregated-Serving]]。
