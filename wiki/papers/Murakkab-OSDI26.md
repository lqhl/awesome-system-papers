---
type: paper
title: Murakkab：把 Agent 工作流当作可优化计算图的资源高效编排系统
full_title: "Murakkab: Resource-Efficient Agentic Workflow Orchestration in Cloud Platforms"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-chaudhry.pdf]]"
source_md: "[[osdi26-chaudhry.md]]"
tags: [agentic-workflow, llm-serving, orchestration, milp, profile-guided, resource-efficiency]
updated: 2026-11-30
---

# Murakkab：把 Agent 工作流当作可优化计算图的资源高效编排系统

> **原题**：Murakkab: Resource-Efficient Agentic Workflow Orchestration in Cloud Platforms

## 核心问题与洞察

Agent 工作流（一个或多个 LLM + 多模态模型 + 外部工具，按复杂控制逻辑协同）正在成为 AI 应用的主导形态，但今天的 serving 方式有三个**严格隔离的优化孤岛**（§1、§2.4）：

- **工作流级**：包含哪些 agent、拓扑如何组织（例如是否启用 Speech-to-Text 节点）；
- **Agent 级**：每个 agent 用哪个模型、抽多少帧、多少 debater/round；
- **硬件级**：加速器类型与数量、并行策略、PTU 等级。

现有实践是**命令式（imperative）**的：开发者用 LangGraph / LangChain / LlamaIndex / AutoGen / CrewAI 手工把应用逻辑、模型选择、资源分配、API key、服务等级（如 Azure PTU）**硬编码在同一个 DAG 里**（Listing 1）。云平台则把这些请求当作普通 LLM API 调用、只做自动扩缩容。后果是：工作流对平台**不透明**，平台无法在端到端层面就 accuracy / latency / energy / cost 做权衡；任何改动都要人工跨全栈重配并重新部署。

论文的驱动性表征发现（§2.5，图 2–4）：
- **旋钮对精度的影响是非单调且巨大的**：Video Q/A 上 Gemma-3-27B + 10 帧 + 开启 STT 拿到最高精度 **66.2%**，但也是同模型里生成 token 最多的一种配置；单请求 token 数在 **250 到近 1000** 之间大幅波动且有重尾（图 2b）。Code Gen 的精度对 debater 数与轮数敏感；DeepSeek-Qwen-32B（推理模型）精度最高但**中位生成约 20,000 tokens**，同配置下 Gemma-3-27B 只有**约 2,500**（图 2d）。
- **硬件旋钮同样关键**（图 3）：不同 (GPU 型号, 并行度) 组合给出不同的 TTFT/TPOT 与"每 Wh 的 tokens 数"权衡面。
- **配置空间组合爆炸**：即使只有少量旋钮，Video Q/A 与 Code Gen 的 Pareto 前沿已很宽（图 4）；复杂度是 $O(\#\text{WorkflowKnobs} \times \#\text{AgentKnobs} \times \#\text{HardwareKnobs})$。而最优配置还依赖用户目标、运行时流量、模型与硬件可用性——手工导航不可行。

**核心洞察**：把整个 agent 工作流——LLM 调用序列、工具执行、数据依赖——当作**一张运行在云平台模型部署之上的、可优化的单一计算图**，由控制面统一编排；并像 serverless 那样**把"声明做什么"与"怎么执行"解耦**。这需要两个原则：**声明式工作流规格**与**SLO 感知的自适应运行时**。

## 核心设计

### 1. 三阶段生命周期（§3.1，图 5，表 1）

**开发（Development）** → **优化与部署（Optimization & Deployment）** → **执行（Execution）**，三者统一由 Murakkab 承担，而现有系统把它们切分给不同实体。

### 2. 声明式规格与 executor 库（§3.2，Listing 2）

开发者只写**逻辑子任务及其数据依赖**（如 scene detection → frame extraction → speech-to-text → object detection → Q/A），**完全省略模型选择、帧数、资源分配**；但可以声明偏好（指定模型或硬件约束）作为优化时的约束注入。请求入口是 REST endpoint，每个请求可携带 accuracy / latency / cost 的 SLO。

**Executor 库**有三种形态：(1) `LLM`（含微调、few-shot、领域 prompt 等专门配置）；(2) **结构化组合**（如 self-reflection、LLM-Debate 由多个 LLM 搭成）；(3) `Tool`（OpenCV 帧提取、web search、代码解释器、遵循 [[MCP]] 规范的第三方工具，以及传统 ML 模型如 CNN 分类器）。

每个模型/工具暴露三个属性：**文本描述、接口规格、可配置参数 KV 列表**（如帧提取工具的 `F`/`cores`，LLM Debate 的 `D`/`R`/`model`）。关键设计是**把广阔未知任务映射到有限已知 executor 集合**；找不到就提示开发者 onboard。

**Workflow Orchestrator** 是一个具备 tool-calling 能力的 LLM：接收 executor 列表与接口、子任务描述，为每个子任务选 executor，产出 **logical workflow**——一个**与请求无关**（不含 query 文本、payload、SLO）的 DAG，节点是 executor、边是数据流。Orchestrator 对 DAG 做**类型检查**（源节点输出类型 vs 目标节点输入类型），不匹配则带错误反馈重新生成，持续失败则要求开发者改规格。

### 3. 双层 profile 与 MILP 优化器（§3.3，图 6）

**Workflow profile**（每个配置的精度 + executor 级负载分布，如每类 LLM 调用的 prompt/completion token 数）与 **Model profile**（每个 (模型, 硬件, 并行度) 三元组的吞吐、TTFT/TPOT、每 token 能耗、每 GPU-hour 价格）**分离**，从而"工作流无需重 profile 即可直接受益于模型更新"，模型只需在有新硬件/新模型时一次性 profile。精度用公开基准的真值测（VideoMME、HumanEval、MATH），缺数据时可 onboard 开发者数据集或采集请求-响应与用户反馈（类似 ChatGPT 的评分），周期性并入 profile 更新。论文援引生产 agent 研究（Pan et al.）指出**多数已部署工作流基本是静态的**，因此针对性 profiling 的成本可摊销。

**MILP 的四类输入**：(1) 每个注册逻辑工作流的 per-configuration 精度与 executor 负载分布；(2) 每个 (模型, 硬件, 并行) 的模型 profile；(3) 下一 epoch 每个 (workflow, SLO) 对的到达率（从近期趋势外推）；(4) 按 GPU 类型（含 spot）的可用预算与每租户成本上限。

**四类决策**（共同构成写入 registry 的部署计划）：
1. **工作流配置**：每个 (workflow, SLO) 对的工作流级旋钮取值（帧数、STT 开关、debater 与轮数），只在满足精度/延迟 SLO 的可行集内选；
2. **模型/工具配备**：每个 executor 用哪个模型或工具；
3. **资源分配**：每个选定 model profile 启动多少实例 $n_m$（一个 profile 编码了具体的模型 + GPU 类型 + 并行策略，故选 $m$ 就隐含固定了硬件与并行度）；
4. **路由映射**：每个 (workflow, SLO) 对的负载有多少比例分到哪个实例——这正是**跨工作流复用**的编码方式。

**约束**：SLO 可行性、需求满足（路由到某实例的聚合负载须覆盖其投影**峰值**，给自动扩缩器留头寸）、容量（每实例负载在该 profile 满足延迟 SLO 的吞吐包络内）、资源预算（各 GPU 类型不超池）。

**目标**三选一：最小化总能耗 / 最小化总成本 / 在成本预算下最大化精度。一个重要的建模取舍：**实例数按峰值需求定、路由比例按平均需求优化**——这样把"峰值保障"与"平均利用率"解耦，从而通过 co-location 挤出成本与能耗收益。

**外部/私有模型**（GPT-4o、Claude）以"固定每 token 价格与延迟、无 GPU 需求、provider 限流作为容量约束"的 profile 进入同一 MILP，于是自托管 vs 外部的权衡被自然内化。

**SLO 分级**（§3.4）：quality 与 end-to-end latency 各四档——best / good / fair / basic，分别对应**全体 (workflow, model, hardware) 配置中精度与延迟的最好值、P95、P80、P50**。

### 4. 运行时：60 分钟 epoch + 自动扩缩器（§3.4）

优化器**每 60 分钟**（一个 epoch）在后台重跑，用上一 epoch 的状态外推下一段负载，重配工作流并刷新 registry。因为请求负载高度依赖输入（如 10 帧 + STT 的 Llava-OneVision-7B 在 **P50 生成 600 tokens、P99 达 1200**），Murakkab 另设**自动扩缩器**在秒到分钟级监控每模型实例负载、快速扩容；阈值取自 executor profile 的吞吐-延迟曲线，**优先避免 SLO 违背而非短期最优**，并保留备用资源吸收尖峰；检测到显著偏差时**提前触发重优化**。优化器可配为保守（按尾百分位、多备资源）或乐观（按常见情形、交给扩缩器兜底）。

### 5. 动态 Coding Pipeline（§2.2、§4.4，图 10）

第三个评测对象是**执行结构逐请求动态生成**的编码流水线（灵感来自 Claude Code）：writer（可配 specialization 如算法型/IO 型，reasoning 努力度可配）、可选 reviewer（用测试结果批评）、可选 orchestrator（按问题难度选 writer 与算力预算）。每轮并行启动若干 writer，用公开测试排序取最优；若公开测试全过且 reviewer 关闭则**提前终止**；否则把失败测试轨迹与 reviewer 反馈作为下一轮的结构化指引。旋钮包括 review 轮数、候选数、迭代预算、是否启用 reviewer、模型分配。

## 关键证据

**测试床（§4.1）**：Azure 的 A100 VM（8×A100 80GB + AMD EPYC 7V12 64 核）与 H100 VM（8×H100 80GB + Intel Sapphire Rapids）；推理引擎 **vLLM v0.9**，STT 用 **speachesai v0.7**，目标检测用 **OmDet**。负载取自 Azure LLM 推理服务 **2024 年 5 月某 24 小时**的真实 chat/coding 轨迹（chat → Video Q/A，coding → Code Gen）。所有策略统一按 profile 的 **P90 token 生成负载**做资源决策，epoch = 60 分钟。

**单工作流优化（§4.2，图 7–8）**
- *Video Q/A，精度 SLO*：最小化能耗时，从 best 档（66.2% 精度）**5.1 MWh** 降到 good 档（64.4%）**3.9 MWh**（**−23.5%**，精度几乎无损），fair 档（61.4%）再省 **2.6 MWh**；最小化成本时从 **$18.5k → $14.3k → $6.9k**（约 **4×** 差距）。**能耗目标下偏好 H100**——用成本换能耗。
- *Code Gen，精度 SLO*：能耗从 **312 MWh 到 2 MWh**、成本从 **USD 820k 到 USD 25k**；best → good 就带来能耗约 **10.5×**、成本约 **8.7×** 的陡降，主因是从 DeepSeek-Qwen-32B 切到 Gemma-3-27B。
- *延迟 SLO*：Video Q/A 能耗 **1.1 MWh → 266 kWh**，代价是端到端延迟 0.5 s → 0.9 s；Code Gen 从 **227 MWh 降到 2.8 MWh**（换了模型与张量并行度）。延迟 SLO 请求仍保证 basic 精度档（如 Video Q/A 50%）。

**多工作流联合优化（§4.3，图 9，表 2）**：Video Q/A 与 Code Gen 同时跑 24 小时轨迹，70% 请求高精度 SLO、30% 低延迟 SLO（均 good 档）。

| 策略 | GPU | 能耗 | 成本 |
|---|---|---|---|
| LangGraph（手调，固定分配） | 约 **2,568** A100 | 显著更高（GPU 空转功耗） | 固定小时成本 |
| LangGraph + 自动扩缩 | 同上机制 | 降低空转 | 约 **1.8×** 成本改善 |
| **Mkb Opt**（逐 workflow–SLO 优化） | **1,164** A100 | **27.7 MWh** | **$57,224** |
| **Mkb Opt+Mult**（联合优化 + 复用） | **912** A100（**−21.6%**） | **22.1 MWh**（**−20.2%**） | **$47,238**（**−17.4%**） |

相对 LangGraph 基线，Murakkab 最好策略的整体效果即摘要中的 **2.8× GPU / 3.7× 能耗 / 4.3× 成本**。LangGraph 的另一硬伤是**无法区分 per-request SLO**：高精度与低延迟请求拿到同样的精度与延迟，直接**违反延迟 SLO**（图 9b）。Math Q/A 与 Code Gen 的组合实验中，从静态基线到最优策略约 **2.7× GPU / 3.2× 能耗 / 3.5× 成本**（表 4）。

**动态 Coding Pipeline（§4.4，图 10）**：在 **LiveCodeBench-v5** 的未见过隐藏测试上测 pass@1。Pareto 前沿跨**一个数量级**的 completion token、约 **2×** 的 pass@1；**没有哪个 writer 模型全面占优**——小模型锚定成本高效区，大模型在配上专门 prompt 或 reviewer 时贡献最高精度点；**review 阶段不是普适有效**，对某些 (模型, 任务) 组合提升精度、对另一些反而下降。

**动态资源可用性（§4.5，表 3、图 11）**：集群固定给 2,000 A100，H100 从 0 增到 500（步长 100）。起点 **1,292 A100 + 0 H100 = 24.7 MWh**，随 H100 到位逐步吃到 **495 张 H100**、把能耗压到 **11 MWh**（同 SLO）。图 11 还显示三类行为：每 epoch 按负载升降实例数；按负载在 H100（能效优先）与 A100 间调整；以及在容量富余时段（如 T=5–9 h、15–19 h）**用 Gemma 同时承接 Code Gen 高精度请求与 Video Q/A 高精度请求**以最大化 co-location。

**Workflow/DAG 感知调度（§4.6，图 12）**：请求"从视频里核验学生代码方案"，30 秒延迟 SLO，两个可并行子任务（Video Q/A 与 Code Gen），主体模型 Gemma-3-27B ×4 A100。三种方案对照：全 GPU（OmDet + Whisper 各 1×A100，共 **6 卡**，SLO 满足但 CPU 大量闲置）；**全 CPU 卸载（4 卡）**——Whisper 尚可，但 **OmDet 打满所有核、延迟暴涨、违背 SLO**；**OmDet on GPU + Whisper on CPU（5 卡）**——两子任务几乎同时完成，SLO 满足且 GPU 更少。Murakkab 选第三种，因为它同时看得到工作流内部结构与 cluster 可用资源——这是"把工作流当黑盒"的系统做不到的。

**epoch 敏感性（§4.7，图 13）**：扫 20 分钟到 6 小时，假设新实例供给（VM 分配 + 环境 + 模型上卡）需 **20 分钟**，负载预测用 **EWMA（α=0.5）**。得到三段结构：**10–60 分钟（缓冲区主导）**——频繁重优化带来高切换开销，且频繁换模型/工具会降低 LLM 的 KV cache 效率；**60–180 分钟（均衡）**——切换成本与预测不确定性相抵，**约 60 分钟利用率最高**；**180 分钟以上（不确定性主导）**——粗粒度供给与细粒度需求脱节，过配降效。响应性用"需求低估率"度量（无扩缩器时会丢弃的请求），短 interval 下极低，在**约 240 分钟处达到峰值 约 15%**，之后过长反而因过配而下降。

**profile 泛化性（§4.8，图 14）**：在 **Math-500** 上建 profile、在**未参与 profile** 的 **MathEval** 上测：不同模型的精度趋势一致，生成 token 的 PDF 形状/展宽/峰值高度吻合——说明 profile 能可靠外推到同域未见输入。

## 隐含假设与批判性分析

1. **"静态工作流"假设是整套 profile-guided 方法的地基**：整个优化依赖"多数已部署工作流基本静态"（引 Pan et al.），从而可以把 profiling 成本摊销。但论文自己也把**动态 coding pipeline**作为评测对象——在那一类工作流里，执行结构逐请求生成、组件本身还是层级化子工作流，profile 只能刻画"前沿形状"而非可枚举的配置集，因此 §4.4 的评测**只覆盖工作流优化阶段**（明确跳过了硬件分配与扩缩）。换言之，Murakkab 最擅长的正是它承认"已经在变少"的那类工作流。
2. **MILP 的"峰值定实例、平均定路由"在 20 分钟供给延迟下可能过于乐观**：供给需 20 分钟（§4.7 假设），而视频/编码负载的 token 分布有重尾（P50 600 vs P99 1200，§3.4；Code Gen 250–1000+）。用 P90 做决策 + 扩缩器兜底（扩缩器本身也受同样的 20 分钟供给延迟约束）意味着**尾部突发只能靠预留备用资源吸收**，论文没有量化"备用资源占峰值预算的比例"，也没给出 SLO 违背率随尖峰倍数的曲线。
3. **精度 SLO 的可信度取决于 benchmark 与真实业务的对齐**：四档 SLO 是把"全体配置中观测到的精度分位数"直接当作服务水平（P95/P80/P50），这在语义上很奇特——**"good 档 = 95 分位精度"并不对应任何用户可理解的业务承诺**，且只在被 profile 的数据集分布内成立；§4.8 的跨 benchmark 泛化只验证了 **Math-500 → MathEval** 这一对同域数据集，VideoMME/HumanEval 上的迁移未被检验。生产环境中若分布漂移（新题型、新视频风格），"满足精度 SLO"会静默失效。
4. **成本/能耗对比的基线是"手调 LangGraph + 自建扩缩"，而非同类的整体优化系统**：LangGraph 被固定分配约 2,568 张 A100、且无法区分 per-request SLO——这几乎必然导致巨大浪费，2.8×/4.3× 的分母因此偏宽松。论文诚实地提示"非手调基线可能更差，也可能因欠配导致更多 SLO 违背"（§4.3），但没有与 Circinus、Aragog、Parrot、Autellix 这类同样做 agent/复合 AI 工作流 serving 优化的系统做定量对比（§5 只做定性区分）。
5. **MILP 的可扩展性与"跨租户"承诺之间有张力**：论文把"利用全局可见性做 co-location 与 multiplexing"作为核心卖点，但 24 小时轨迹上的 multiplexing 收益只有 GPU −21.6% / 能耗 −20.2% / 成本 −17.4%——**明显小于相对 LangGraph 的整体收益**，说明真正的效率来自"配置得当"而非"跨流复用"。同时 MILP 是 NP-hard 形式，论文没有报告**求解时间**随 (workflow, SLO, 实例数) 规模的增长，也没有报告 60 分钟 epoch 在千级实例下是否解得完（只给出单次 epoch 的配置演化图 11）。
6. **精度-能耗权衡的"负外部性"未讨论**：在最小化能耗目标下 Murakkab 偏好 H100（成本更高），最小化成本时又退回 A100。对云厂商而言这两者对应不同的资本结构与能耗预算，论文按"目标函数可切换"处理，但没有讨论**当目标与租户利益不一致时谁来决定**——而 §2.4 明确指出开发者、终端用户、provider 三方的优先级本就不同，"由平台统一优化"隐含了平台代替用户做取舍。
7. **外部模型的建模过于简化**：把 GPT-4o/Claude 当作"固定每 token 价格与延迟 + 限流作为容量约束"的 profile。真实外部 API 的延迟随区域/时段/配额抖动，且**限流是动态的**；这类模型一旦成为工作流关键路径，MILP 的确定性假设会引入 SLO 风险。论文未对此做敏感性分析。

## 关联脉络

- **被直接对比/批判的编排框架**：LangGraph（主基线，手调 + 固定分配）、LangChain、LlamaIndex、AutoGen、CrewAI（命令式）；**DSPy**、Palimpzest（声明式，但聚焦 prompt/query 优化，仍混淆配置与逻辑）。
- **Agent/复合 AI serving 系统**：Parrot（语义变量，OSDI'24）、Autellix（把 agent 当通用程序的服务引擎）、Circinus（复合 ML serving 的查询规划器）、Aragog（即时模型路由）、[[ServerlessLLM]] 与 SpotServe（单模型场景的弹性/抢占，与 Murakkab 的动态资源可用性实验直接相关）、Loki（带精度缩放的推理流水线 serving）、[[Disaggregated-Serving]] 与 [[LLM-Serving]] 的一般背景、[[MoE]] / [[Model-Parallelism]]（profile 中的张量并行维度）。
- **闭环的相关支撑**：test-time compute 的 scaling law 研究（"更多 LLM 调用是否总是更好"）、模型选择与路由研究（GraphRouter、RouteLLM）、推理能耗测量（ML.ENERGY Benchmark、test-time compute 的能耗分析）——Murakkab 把这些维度放进同一个 MILP。
- **基础设施**：[[vLLM]]（PagedAttention 引擎，本文用它承载所有自托管模型）、[[MCP]]（工具接入标准）、Hugging Face、Azure AI Foundry / Vertex AI Agent Garden / OpenAI Agents SDK / NVIDIA NeMo Agent Toolkit（executor 来源）。
- **同批次运维/自动化工作**：[[Prism-OSDI26]]（多 LLM 服务的 GPU 内存 ballooning）、[[EcoServe-OSDI26]]（跨实例编排）、[[Zhang-SimpleScheduler-OSDI26]]（请求调度）、[[Wang-Hybrid-MoE-Serving-OSDI26]]（混合 CPU–GPU 的 SLO 保障）、[[ECO-OSDI26]]（LLM 驱动的代码效率优化，与本文同属"用 LLM 改系统"的一体两面）、[[DiTing-OSDI26]] 与 [[CORESEC-OSDI26]]（可观测性与自动决策）、[[QuotaMarketplace-OSDI26]]（资源定价与分配）、[[AI-Agent-Systems]]、[[Semantic-Caching]]、[[RAG]]。
