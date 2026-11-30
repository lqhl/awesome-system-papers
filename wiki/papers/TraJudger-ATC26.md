---
type: paper
title: TraJudger：面向大模型多智能体系统的结构引导式故障归因
full_title: "TraJudger: Structure-Guided Failure Attribution for LLM-Powered Multi-Agent Systems"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857043.pdf]]"
source_md: "[[3828523.3857043.md]]"
tags: [multi-agent-systems, failure-attribution, root-cause-analysis, llm-as-a-judge, trajectory-analysis]
updated: 2026-11-29
---

# TraJudger：面向大模型多智能体系统的结构引导式故障归因

> **原题**：TraJudger: Structure-Guided Failure Attribution for LLM-Powered Multi-Agent Systems

## 核心问题与洞察

随着基于大语言模型的多智能体系统（LLM-Powered Multi-Agent Systems, MAS）进入生产环境（如论文中在 Company A 运行的多个月活过万平台，月处理任务超 10,000 次，涵盖软件开发、数据分析与信息检索，§1, §2.1），运行失败的排障归因成为运维瓶颈。人工排查单条长达数万 tokens 的自然语言执行轨迹平均需约 30 分钟，且传统云系统与微服务根因定位依赖的结构化 KPI、分布式追踪与拓扑图在 MAS 中并不存在——Agent 间交互完全通过非结构化自然语言进行，编排拓扑按请求动态生成（§1, §2.1）。

通过对 Company A 生产环境 121 条真实故障轨迹（涵盖 Clarifier、Leader、Coder、Web-Searcher 四个 Agent，步长 2–47 步，45.5% 的案例存在至少 3 步的错误传播链，§2.1）开展实证分析，作者发现现有「整体式 LLM-as-a-Judge」范式存在三大系统性失效机制（§1, §2.3, 图 2）：

1. **跨语义边界的隐蔽错误级联（Hidden Error Cascades）**：上游细微错误沿自然语言上下文静默传播并在下游暴露，整体式 Judge 因缺乏显式依赖结构而陷入「症状邻近偏见（symptom-proximity bias）」。在 Who&When 评估策略中，当轨迹步数从 $\le 10$ 增至 $> 10$ 时，平均 Agent-level 准确率从 0.667 骤降至 0.385，Step-level 准确率从 0.600 降至 0.231（表 2）。
2. **异构故障类型的混淆（Category Conflation）**：MAS 故障覆盖 4 大类 10 种细粒度模式（表 1），各类别需要截然不同的验证逻辑。使用单一统一 Prompt 的 GPT-5.4 Judge 虽在执行流故障上表现良好（如 Step Looping 达 1.0），但在语义微妙类别上大幅退化（Logical Inconsistency 仅 0.30、Overconfidence 仅 0.32），其中 53.3% 的 Task Constraint Deviation 与 48.0% 的 Overconfidence 被系统性误归为 Hallucination（表 3）。
3. **缺乏结构锚定的幻觉归因（Ungrounded Attribution）**：由于缺乏拓扑与历史故障库约束，LLM 倾向于编造「叙事合理但无轨迹证据支撑」的因果解释。两名资深运维工程师的人工核验表明，前沿大模型生成的归因解释中仅 42.1% 真正基于轨迹证据，其余存在捏造交互或强行拟合根因的问题（§2.3.3）。

同时，生产环境对归因系统施加了三项刚性约束（§2.4）：（1）只能消费非结构化自然语言轨迹；（2）必须采用非侵入式离线事后分析，禁止通过修改状态并重跑工作流来验证假设；（3）受限于标注样本稀缺与系统快速迭代，不依赖针对特定任务的模型微调，而是基于远程 API 调用前沿 LLM。

**核心洞察**：多智能体故障归因不应由单次黑盒推理直接完成，而应遵循**「先建结构、再做推理（Structure before reasoning）」**与**「检测与归因解耦（Detection separated from attribution）」**两条原则（§3.1）——先从非结构化轨迹中显式重建分层依赖图，再由按认知维度分工的专家 Agent 并行检测候选故障，最后将根因溯源严格约束在含传导步骤的已验证依赖路径图遍历上。

---

## 核心设计

TraJudger 采用三阶段流水线架构（§3.1, 图 3），以约 3,400 行 Python 实现，作为异步事后诊断服务接入观测数据平台（§4）：

### 1. 分层认知图构建（Hierarchical Cognitive Graph, HCG，§3.2, 表 4, 图 4）
利用运行时已有工件（用户任务、Agent 系统提示词、工具注册表与执行轨迹），基于 `networkx.DiGraph` 构建两层语义图（要求每个节点锚定输入文本片段，不确定关系直接舍弃）：
- **静态认知层（Static Cognitive Layer，§3.2.1）**：
  - `Task node`：将用户查询解析为带唯一标识的子目标与硬约束列表。
  - `Role node`：从系统提示词提取各 Agent 角色定义与行为规则（同一系统内构建后跨轨迹复用）。
  - `Tool node`：记录工具名、所属 Agent、输入 Schema、每次调用参数、返回值摘要及状态/报错。
- **动态执行层与跨层链接（Dynamic Execution Layer & Cross-layer Linking，§3.2.2–§3.2.3）**：
  - 为每个执行步 $t$ 抽取 `Intention_t`（计划意图）与 `Action_t`（实际动作）节点，并以层内 `Execution` 边（$\text{Action}_{t-1} \to \text{Action}_t$）和 `Depends_on` 边（$\text{Action}_t \to \text{Intention}_t$ 与 $\text{Intention}_t \to \text{Action}_{t-1}$）刻画局部时序与逻辑依赖。
  - 通过 `Complies_with`（指向 Task 节点）、`Follows`（指向 Agent 行为约束）和 `Invokes`（指向 Tool 节点）三类跨层边将运行时动作锚定至静态前提。

### 2. 多专家并行故障检测（Multi-Specialist Failure Detection，§3.3, 图 5）
针对类别混淆问题，系统并行调度四个互不依赖的类别专用 LLM 专家（通过 `ThreadPoolExecutor` 并发执行，Temperature 设为 0 并启用原生 JSON 模式，§4），分别聚焦 HCG 的不同节点与边子集（§3.3.1）：
- **Compliance specialist**：对照 Task 与 Role 节点逐 step 审查 *Task Constraint Deviation* 与 *Role Deviation*。
- **Logic specialist**：聚焦同步内 `Intention–Action` 一致性与相邻步推理连贯性，检测 *Hallucination*、*Logical Inconsistency* 与 *Overconfidence*。
- **Flow specialist**：识别 *Step Looping or Redundancy*、*Premature Termination* 与 *Tool Error*（如参数不匹配或返回值误处理）。
- **Context specialist**：沿 `depends_on` 边追踪跨 Agent 信息流，检测 *Unclear Communication* 与 *Context Ignorance*。

各专家输出统一格式的候选故障后，系统按 `(step index, failure category)` 双键去重合并，保留并补充不同专家的证据描述与检测来源，形成归一化故障集合 $\mathcal{F}$（§3.3.2）。

### 3. 传导感知故障归因与确定性溯源（Conduit-Aware Failure Attribution，§3.4, 图 6）
为解决隐蔽级联与幻觉归因，该阶段将 LLM 依赖抽取与图路径搜索彻底分离：
- **长程依赖图构建与传导步（Conduit Step）建模（§3.4.1）**：由单次 LLM 调用结合 HCG 与故障集合 $\mathcal{F}$ 分析全轨迹，仅在存在明确数据流或控制流证据时补充跨非相邻步的有向边 $\text{Action}_{t'} \to \text{Action}_t$（$t' < t$），合并既有边形成轨迹依赖图 $D$。图 $D$ 显式保留**传导步（conduit step）**——即自身未出错（不在 $\mathcal{F}$ 中）、但忠实向下游传递上游错误的正常中间步骤，避免仅在故障子集中搜索时因路径断裂而丢失根因。
- **确定性反向追踪（Backward Tracing，§3.4.2）**：从终局故障步 $T$ 出发，在 $D$ 上执行确定性图可达性计算（`nx.ancestors`），筛选属于 $\mathcal{F}$ 的故障祖先集合 $F_A$；若某故障祖先自身不存在任何故障祖先，则确认为根因，并标注沿途非故障节点为传导步。
- **根因评分与诊断报告（§3.4.3）**：结合故障类型严重度权重 $w(f)$、LLM 置信度 $c_i \in [0, 1]$ 以及下游可触达故障的逆距离衰减影响范围，对候选根因 $s_i$ 计算综合得分（式 1）：
  $$\text{score}(s_i) = w(f_i) \cdot c_i + \sum_{s_j \in \text{reach}(s_i, T)} \frac{w(f_j) \cdot c_j}{\text{pathlen}(s_i, s_j)}$$
  归一化后降序输出结构化诊断报告，涵盖根因排序、带传导步标注的错误传播链、次生故障分类（传播型 vs. 独立型）以及修复优先级建议。

---

## 关键证据

### 1. 整体归因精度（RQ1，§5.2, 表 5）
在自建生产集 **D1**（121 条基于 GAIA 任务运行失败的生产 MAS 轨迹）与公开基准 **D2**（Who&When 算法生成子集 126 条轨迹）上，于 Qwen3.7-Max 与 GPT-5.4 两个基座模型下均超越 5 个基线（Who&When 的 All-at-Once、Step-by-Step、Binary Search，以及 ECHO、RAFFLES），且所有实验均不向诊断器提供任务标准答案：
- **Qwen3.7-Max**：D1 上 Agent Acc 达 **0.868**、Step Acc 达 **0.802**、Type Acc 达 **0.773**，分别领先最强基线 RAFFLES（0.719 / 0.661 / 0.613）14.9、14.1 与 16.0 个百分点；D2 上三项指标达 **0.714 / 0.619 / 0.859**，分别领先对应最强基线 12.7、20.6 与 19.2 个百分点。值得注意的是，**基于 Qwen3.7-Max 的 TraJudger 在两数据集全部三项指标上均超过了使用 GPT-5.4 的所有基线**。
- **GPT-5.4**：D1 上取得 **0.884 / 0.843 / 0.755**，D2 上取得 **0.786 / 0.691 / 0.828**，相比各设置下最强基线在 Agent 级和 Step 级分别取得至少 15% 与 13.3% 的相对提升。

### 2. 模块消融实验（RQ2，§5.3, 图 7）
基于 GPT-5.4 分别移除 HCG（`NoHCG`）、多专家机制（`NoSpecialist`）、传导步建模（`NoConduit`）与轨迹依赖图（`NoDepGraph`），任意单模块缺失均导致 Agent Acc 下降至少 17 个百分点、Step Acc 下降至少 24 个百分点：
- 移除多专家（`NoSpecialist`）造成最大整体退化，尤其是 Step Acc 与 Type Acc，证明细粒度分类检测是精准定位的首要驱动力。
- 移除传导步（`NoConduit`）大幅削弱位置定位精度但对类型判断影响较小，印证传导步的核心作用在于穿透级联链条定位错误源头。

### 3. 延迟、成本与传播链保真度（RQ3–RQ4，§5.4–§5.5, 表 5）
- **开销可控**：跨模型与数据集平均单案耗时 **32.05–47.34 s**（低于 1 分钟，且快于同为多步框架的 ECHO 与 RAFFLES），单案 API 成本 **$0.03–$0.06**（即使日均 1,000 条故障轨迹，日成本至多 $60）。
- **错误传播链准确率 81.4%**：从 D1（GPT-5.4）中抽取 Agent 与 Step 均定位正确的 102 条轨迹，由两位工程师独立核验（分歧由第三位资深工程师仲裁），83 条（81.4%）完整正确刻画了传播路径；其余 19 条主要源于通过共享上下文进行的隐式信息传递未被单次依赖抽取捕获。

### 4. 生产部署闭环与真实案例（§6.1–§6.3）
- **线上成效**：在 Company A 两个生产 MAS（通用助手与运维诊断系统）连续运行超 1 个月，处理 63 条用户报错轨迹，用户与 OCE 联合确认 **52/63（82.5%）** 归因正确；平均归因时间从约 30 分钟降至 **1 分钟以内（约 30 倍加速）**。
- **驱动闭环修复**：52 例正确归因中，17 例由用户据此自主澄清任务约束即获正确结果，其余驱动工程师完成 5 次 Agent Prompt 修复与 9 次 Tool Schema 修正。典型案例（§6.2.1）中，磁盘使用率飙升误判问题被三大基线错误归咎于下游指标分析 Agent，而 TraJudger 成功溯源至上游日志分析 Agent 错误聚类异常日志模板并向下游传导的根因。
- **4 条运维经验（§6.3）**：（1）可解释的传播路径结构与归因标签同等重要；（2）故障分类体系需随系统演化持续扩充（首月通过复核 12 个低置信度案例新增 2 类故障并迭代 3 轮专家 Prompt）；（3）可诊断性须内建于 MAS 运行时（统一记录含 token 数、延迟、工具出入参与显式上游步引用的 JSON Schema）；（4）离线归因场景下准确率优先于极限低延迟。

---

## 隐含假设与批判性分析

1. **长轨迹上下文退化与分块一致性风险（§6.2.2, §6.4）**：HCG 构建与 Stage 3 依赖图抽取均需在单次 LLM 调用中审视完整轨迹。生产中一条 191 步的代码审查轨迹曾因逼近上下文窗口上限导致后半程依赖遗漏与归因早停；尽管作者提出按语义边界滑窗分块并依赖重叠区对齐，但跨窗口长程语义依赖的完整恢复能力尚未在评估集中量化验证。
2. **依赖抽取仍受制于 LLM 语义判断（§5.5, §6.4）**：图遍历本身是确定性的，但图 $D$ 的边集质量仍完全依赖单次 LLM 调用的抽取结果。RQ4 中 18.6%（19/102）的传播链缺失即源于共享上下文中的隐式传导未被识别；同时 HCG 节点粒度依赖文本跨度抽取，若底层轨迹日志本身缺失显式上游引用（§6.3 Lesson #3），语义分析仍可能漏边或错边。
3. **单主根因评估协议与多根因并发的局限（§6.4）**：虽然系统架构支持对多个独立故障分支分别溯源打分，但论文数据集 D1/D2 与评价指标均假设每条故障轨迹仅存在单一主导根因，多根因并发场景下的排序与耦合判定尚未经过系统性实证检验。
4. **对故障检测前置环节与高并发实时场景的边界（§5.1.1, §6.4）**：TraJudger 假设输入轨迹已确认为失败案例（当前生产中依赖用户点踩或基准答案比对触发），不解决在线成功/失败判别问题；此外约 32–47 s 的异步耗时使其适用于事后排障，尚无法直接嵌入在线请求的实时拦截或自愈关键路径。

---

## 关联脉络

- **多智能体故障归因基准与推理范式**：本文直接建立并对比了 [[WhoAndWhen]]（提出 All-at-Once / Step-by-Step / Binary Search 策略及 D2 基准）、`ECHO` 与 `RAFFLES` 等依赖 [[LLM-as-a-Judge]] 的推理方法，通过引入显式依赖图与传导步将黑盒推理转化为结构受限图检索（§5.1.3, §7）。
- **与干预式及微调式归因的路线对照**：相比需要状态篡改与重放的干预式调试（如 `DoVer`、`AgentDebug`）以及依赖特定系统标注数据训练的方法（如 `AgenTracer`、`Aegis`、`VerifyMAS`、`GraphTracer`），TraJudger 选择了一条纯非侵入、免训练、面向生产敏捷迭代的工程折中路线（§2.4, §7）。
- **AI Agent 基础设施与可观测性协同**：在 [[AI-Agent-Systems]] 运维栈中，TraJudger 补充了面向自然语言轨迹的事后语义可观测性拼图，其提出的结构化轨迹 Schema 契约（§6.3）与网关/编排层系统（如 [[MCPGateway-ATC26]]、[[AgentMesh-ATC26]]）形成从运行时采集到离线根因治理的闭环。
