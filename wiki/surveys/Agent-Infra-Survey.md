---
type: synthesis
title: Agent Infra（Systems-for-Agents）专题综述
kind: topic-survey
tags: [agent-infra, ai-agent-systems, agent-memory, agent-runtime, kv-cache, mcp, topic-survey]
updated: 2026-11-30
---

# Agent Infra（Systems-for-Agents）专题综述

> **覆盖范围**：跨来源专题综述，横跨 `markdowns/curated/`（4 篇：**OpenHands** v0、**SkVM**、**Cordis**、**XGrammar-2**）、`markdowns/mlsys-2025/`（1 篇：**XGrammar**）、**2026 四大顶会已入库 26 篇核心论文**（经 [[AI-Agent-Systems]] 与 [[Agent-Memory]] 召回），共计 **31 篇**核心文献，并衔接本库自研提案 [[Harness-Free-Agent-KV-Lifecycle]]（截至 2026-11-30）。已建论文页的会议论文一律使用 `[[wikilink]]` 融入统一技术脉络，尚未建页的 `curated/` / 2025 会议论文用**加粗**标注。返回首页见 [[index]]。

本综述只回答一个方向的问题：**Systems-for-Agents**——如何为运行 Agent 构造高吞吐、低延迟、可组合、可回滚、安全可控的系统底座。与之方向相反的「用 Agent 优化底层系统（AI-for-Systems）」已独立拆至 [[AI-for-Systems-Survey]]。

---

## 1. 语料全景与六层架构分布（31 篇）

| 系统层 | 篇数 | 核心问题 | 代表工作（会议 + curated 统一融合） |
|---|---:|---|---|
| **1. 运行时控制流、沙箱与可组合性** | 8 | 如何构造、隔离、组合、撤回 Agent 与工作流 | **OpenHands** v0、[[OpenHands-MLSys26]]、**SkVM**、**Cordis**、[[MotifAgent-ATC26]]、[[Matrix-MLSys26]]、[[Murakkab-OSDI26]]、[[DeltaBox-ATC26]] |
| **2. 程序级推理调度、KV 复用与结构化生成** | 10 | 如何消除两级队头阻塞、跨轮/跨 Agent 复用 KV 与零开销语法约束 | [[Agentix-NSDI26]]、[[JITServe-NSDI26]]、[[AgentMesh-ATC26]]、[[Axon-ATC26]]、[[KVLite-ATC26]]、[[FlashAgents-MLSys26]]、[[DroidSpeak-NSDI26]]、[[Zhong-SpecToT-OSDI26]]、**XGrammar**、**XGrammar-2** |
| **3. 工具网关、边界缓存与分层记忆** | 6 | 如何接入万级工具、减少外部调用与加速窗口外状态检索 | [[MCPGateway-ATC26]]、[[Cortex-NSDI26]]、[[WorkflowPage-ATC26]]、[[AgenticCache-MLSys26]]、[[Hippocampus-MLSys26]]、[[Ontology-Guided-Agent-Memory-MLSys26]] |
| **4. Agentic RL 训练基础设施** | 2 | 如何解决长尾环境交互、子阶段异构与多智能体执行图偏斜 | [[FlexMARL-ATC26]]、[[RollArt-OSDI26]] |
| **5. 安全隔离、端点检测与故障归因** | 3 | 如何防范动态代码越权、捕捉因果链与长轨迹根因定位 | [[Mica-ATC26]]、[[ADR-MLSys26]]、[[TraJudger-ATC26]] |
| **6. 效率与稳健性评价轴** | 2 | 成功率之外，如何量化有效步数与抗施压稳健性 | [[OSWorld-Human-MLSys26]]、[[PARROT-MLSys26]] |
| **合计** | **31** | — | 26 篇 2026 顶会 + 4 篇 `curated/` + 1 篇 `mlsys-2025`（另衔接提案 [[Harness-Free-Agent-KV-Lifecycle]]） |

---

## 2. 宏观范式转移：调度单元的四级下沉

把 2024–2026 的工作连成一条线，核心变化不是模型变强，而是**系统把控制权与调度粒度一层层从 Prompt 往下收**：

1. **负载瓶颈已彻底离开单次 LLM 前向**：生产轨迹显示单次编码会话平均 24.3 轮、历史上下文占 84.1%（[[Axon-ATC26]]）；Deep Research 中外部工具耗时占 33.6%–64.8%（[[AgentMesh-ATC26]]）；搜索 Agent 的日外部 API 成本可达同等 GPU 成本的 **40–80×**（[[Cortex-NSDI26]]）；计算机使用 Agent 的规划与反思占总延迟 **75%–94%**（[[OSWorld-Human-MLSys26]]）。
2. **调度单元从「请求」下沉到「程序 / 子图 / Token 边」**：先是工作流级联合编译（[[Murakkab-OSDI26]]）与局部工具子图固化（[[MotifAgent-ATC26]]），再到单个 Agentic Program 动态 DAG 级调度（[[Agentix-NSDI26]]、[[JITServe-NSDI26]]）、工具到 LLM 的流式数据边重叠（[[AgentMesh-ATC26]]、[[FlashAgents-MLSys26]]），最后下沉到推理期搜索树内节点级推测（[[Zhong-SpecToT-OSDI26]]）。
3. **复用对象从「文本前缀」扩展到五层状态**：工具返回值（[[Cortex-NSDI26]]）→ 计划转移（[[AgenticCache-MLSys26]]）→ 单步技能页（[[WorkflowPage-ATC26]]）→ 压缩域/本体长期记忆（[[Hippocampus-MLSys26]]、[[Ontology-Guided-Agent-Memory-MLSys26]]）→ 跨实例/非前缀/流式 KV Cache（[[Axon-ATC26]]、[[KVLite-ATC26]]、[[FlashAgents-MLSys26]]）。
4. **Skill 与插件从「Prompt 文本」升级为「可编译、可撤回的一等代码对象」**：**SkVM** 对 118,000 个真实 skill 的实证表明直接把 skill 塞进 prompt 会让 **15%** 的任务变差；**Cordis** 进一步证明动态演化的 Agent 插件需要运行时的 effect/coeffect 撤回演算，而非粗暴重启容器。

---

## 3. 六大系统层深度技术脉络

### 3.1 运行时控制流、沙箱与可组合性

这一层解决三个递进问题：**怎么跑起来、怎么高效分叉回滚、怎么安全组合与撤回**。

- **事件溯源与边界解耦（OpenHands v0 → [[OpenHands-MLSys26]]）**：v0（`arxiv24-wang-openhands`）确立了「事件流状态 + Docker 沙箱 + AgentSkills + 委派」范式，但将所有工具硬绑定在 Docker 内。[[OpenHands-MLSys26]] 将其重构为不可变 Pydantic 组件 + 唯一可变 `ConversationState` + 追加式事件日志，把沙箱改为 opt-in（Local/Remote 同构 API），在 SWE-Bench Verified 达到 **72%**、GAIA **67.9%**，并通过重放事件日志原生支持崩溃续跑。
- **技能虚拟机（SkVM，`arxiv26-chen-skvm`）**：把「LLM + Harness」视作异构处理器，把 skill 视作待编译代码。针对模型失配、Harness 失配（同一 skill 在不同 Harness 上可从 100 分跌至 0 分）与环境失配三类病灶，引入 AOT 能力画像编译 + JIT 固化与回滚，使 Qwen3-30B 平均分提升 **+88%**，且按 `(model, harness)` 缓存摊薄单次画像成本（USD 0.033–0.079）。
- **运行时可组合与精确撤回（Cordis，`techreport26-shi-spatiotemporal-composability`）**：针对动态自演化 Agent Harness，把 effect/coeffect 从静态类型系统下沉为运行时机制，用 accumulator 逆序回放实现组件级精确撤回（5 条主定理并在 Koishi 4,000+ 插件生态验证），弥补了容器级撤回粒度过粗的缺陷。
- **控制权接管与去中心化编排**：[[MotifAgent-ATC26]] 将复现工具子图离线编译为 `MotifFrame` 由运行时确定性推进，APIBank/AppWorld token 降 47.9%/36.3%、P50 延迟最高降 42.6%；[[Murakkab-OSDI26]] 用声明式 DAG + MILP 联合求解模型、旋钮与路由，相对手调 LangGraph 省 **2.8× GPU / 4.3× 成本**；[[Matrix-MLSys26]] 彻底取消中心编排器，将状态序列化进点对点消息并按行级调度，Tau2-bench token 吞吐升 **15.4×**。
- **毫秒级有状态沙箱（[[DeltaBox-ATC26]]）**：利用 MCTS / RL Rollout 中每步内存仅增 12.2%、文件系统仅增 0.005% 的强局部性，在单微虚机内结合 `overlayfs` 运行期 `hotswitch`、XFS reflink CoW 与推理掩蔽热模板 `fork`，将沙箱恢复压至 **1.86 ms**（快于 E2B 约 230 倍），同步 RL GPU 利用率达 **95%–97%**。

### 3.2 程序级推理调度、KV 复用与结构化生成

- **程序级调度消除两级队头阻塞**：[[Agentix-NSDI26]] 将 Agentic Program 建模为动态 DAG，以 PLAS（按累计服务量排序）+ ATLAS（沿最长关键路径继承优先级）消除调用级与程序级队头阻塞，相对 vLLM-opt 提速 **2×**、MLFQ **1.5×**（混合负载最高 15×）。[[JITServe-NSDI26]] 通过历史 pattern graph 匹配自动分摊各阶段 deadline，无需应用层显式声明 session，token goodput 比 Autellix 高 **5.3–6.1×**。
- **KV Cache 复用的四条正交路径**：
  1. *跨实例原位计算*（[[Axon-ATC26]]）：针对 65% 会话跨 5+ 实例碎片化的现状，将轻量 Query 广播至持有 KV 碎片的节点在线归并注意力，KV 跨节点搬运降 **9.8×**；
  2. *非前缀与跨 Agent 层间复用*（[[KVLite-ATC26]]、[[DroidSpeak-NSDI26]]）：[[KVLite-ATC26]] 利用关键头的跨位置持久性选择性重算，TTFT 降 **2.1–3.9×**；[[DroidSpeak-NSDI26]] 进一步在多智能体工作流（如 MetaGPT 的 coder + tester）中让下游直接复用上游的层间 KV 状态，将 TTFT 降 **2.7×**；
  3. *流式跨 Agent 预填充*（[[AgentMesh-ATC26]]、[[FlashAgents-MLSys26]]）：上游 decode 边吐 token 下游边增量 prefill，配合分支并行预填充（BPP）与轮内临时 Radix 树，Deep Research 端到端耗时降 **40.6%–62.4%**、MapReduce 单并发降 **40.3%**；
  4. *树内推测与无 Harness 生命周期推断*（[[Zhong-SpecToT-OSDI26]]、[[Harness-Free-Agent-KV-Lifecycle]]）：前者在搜索树内叠加前缀优先与树级推测（最高 **4.1×**）；后者面向单机/异构客户端无法改造 Harness 的场景，提出在 [[SGLang]] Radix Cache 内用零侵入信号 + S3-FIFO 骨干推断 Agent 分支生命周期。
- **结构化生成引擎（XGrammar / XGrammar-2）**：**XGrammar**（`mlsys-2025`）发现上下文相关 token 仅占词表不到 1%，预检查上下文无关部分后掩码生成提速 **100×**、端到端 **80×**；**XGrammar-2**（`cais26-li-xgrammar2`）进一步支持 Agent 动态工具调用与运行时变化语法协议，消除结构化输出成为 Agent 推理瓶颈的风险。

### 3.3 工具网关、边界缓存与分层记忆

- **万级工具治理（[[MCPGateway-ATC26]]）**：将 OpenAPI 编译、[[MCP]] 传输桥接、稠密+BM25 混合检索、`Knowledge Cache` 前置依赖补全下沉至 L7 网关，3,616 工具池 Recall@15 达 **98.2%–99.7%**，选工具提速 **8.9×**、token 降 **23.8×**。
- **工具边界验证式缓存（[[Cortex-NSDI26]]）**：拦截 MCP 出口的 `<search>`/`<info>` 调用，经 ANN 粗筛 + 轻量语义裁判两段验证后复用返回值，外部调用直降 **92%**、每美元吞吐提升 **6×**。
- **记忆复用粒度谱（详见 [[Agent-Memory]]）**：从粗到细涵盖计划转移分支预测（[[AgenticCache-MLSys26]]，延迟 −65%、token −50%）、端云分页技能记忆（[[WorkflowPage-ATC26]]，拦截 31%–70.3% 冗余云端生成）、压缩域动态小波矩阵检索（[[Hippocampus-MLSys26]]，检索提速 **31×**、零 LLM 建库）与本体记忆图（[[Ontology-Guided-Agent-Memory-MLSys26]]，Recall@10 0.580→0.706）。

### 3.4 Agentic RL 训练基础设施

- **多智能体执行图调度（[[FlexMARL-ATC26]]）**：用双视图 `MEG Store` 统一 Rollout 偏斜迁移与 Training 稀疏子图状态换页，相对 `MAS-RL` 加速 **4.5–7.3×**。
- **单轨迹子阶段异构亲和（[[RollArt-OSDI26]]）**：把 prefill、decode、有状态环境与无状态奖励拆到不同硬件池，配合轨迹级异步与有界陈旧（$\alpha=1$）以及奖励 serverless 外溢，吞吐升 **2.65–4.58×**、奖励 GPU 利用率从 **6% 提至 88%**。

### 3.5 安全边界、端点检测与故障归因

- **强隔离 vs. 运行期检测**：[[Mica-ATC26]] 基于 Arm CCA 将 Agent、模型与网关拆进独立 Realm 并施加通道约束（TCB 缩 2–3×）；[[ADR-MLSys26]] 补上「合法调用是否恶意」的盲区，在端点侧关联 prompt→推理→工具调用四维因果链，基准 F1 **0.800**、7,200+ 主机生产运行 10 个月 shift-left 精确率 **97.2%**；[[TraJudger-ATC26]] 通过分层认知图（HCG）将长轨迹排障从约 30 分钟压至 1 分钟内。

### 3.6 效率与稳健性评价轴

- [[OSWorld-Human-MLSys26]] 证明领先 Agent 仍比人工多花 **1.4–2.7×** 步数，按有效步数折算后排行榜 41.4% 骤降至 **28.2% / 17.4%**；[[PARROT-MLSys26]] 用权威错误断言揭露模型盲从率在 **4%–94%** 间剧烈分化，提醒系统侧不能只看单次成功率。

---

## 4. 跨来源关键共识与开放张力

### 共识
1. **确定性外壳 + 概率性内核是唯一可落地形态**：无论是 Motif 固化、XGrammar 语法掩码、Cortex 裁判校验，还是 DeltaBox 沙箱与 Cordis 逆序撤回，核心都是把可控的结构、状态与安全边界从 LLM 拿回确定性运行时。
2. **程序/会话是比单次请求更本质的复用与调度边界**：[[Agentix-NSDI26]] 与 [[ServeGen-NSDI26]] 实证表明跨程序只共享 system prompt，而同程序内前缀命中率 **>90%**；所有调度、KV 缓存与记忆索引都应围绕会话/程序边界建设。
3. **外部工具与环境等待是比 GPU 算力更大的成本黑洞**：工具 I/O 占 33%–65% 耗时、API 费可达 GPU 40–80×、环境 reset 可拖垮 RL 吞吐——投资工具缓存、流式重叠与毫秒级沙箱的 ROI 远高于抠单卡算子。

### 开放张力
1. **程序边界「显式声明 vs. 零侵入推断」**：[[Agentix-NSDI26]] 与外部集群方案 `Evolving Infra`（arXiv:2611.12304，详见 [[Harness-Free-Agent-KV-Lifecycle]] 对比分析）要求上游改造 Harness 显式上报 `session_id` 或分支事件；[[JITServe-NSDI26]]、[[Cortex-NSDI26]] 与 [[Harness-Free-Agent-KV-Lifecycle]] 则坚持对异构客户端零侵入。在多框架并存的企业内，零侵入或网关层代理往往是唯一现实解。
2. **分叉速度（同 VM 共享）vs. 强隔离（跨 Realm）**：[[DeltaBox-ATC26]] 的 1.86 ms 回滚以共享 Guest 内核为前提，仅适用于同租户可信探索；[[Mica-ATC26]] 提供硬件级隔离却付出秒级策略校验与通信开销。
3. **记忆持续增长 vs. 遗忘与防投毒**：[[Hippocampus-MLSys26]] 为 append-only、[[Cortex-NSDI26]] 仅靠 TTL 老化，而 [[DroidSpeak-NSDI26]] 跨 Agent 复用 KV 更打开了不可审计的投毒面；这与 [[Quant-Finance-Survey]] 中 **TradeTrap** 暴露的记忆级联投毒直接呼应。

---

## 5. 对量化交易 AI Lab Infra 负责人的落地优先级

1. **先把「回测/研究沙箱 + 确定性工具网关」建扎实**：优先借鉴 [[DeltaBox-ATC26]]（CoW 毫秒级快照回滚，支撑高并发因子/策略探索）与 [[MCPGateway-ATC26]] + [[Cortex-NSDI26]]（统一行情/因子数据库工具接入 + 确定性结果缓存，避免重复拉数与昂贵 API 账单）。
2. **推理侧零侵入优化优先于改造上游框架**：公司内部研究员会混用 Claude Code、OpenHands、自研脚本，优先落地 **XGrammar-2** 保证结构化工具调用零开销 + [[Harness-Free-Agent-KV-Lifecycle]] 式的无 Harness 依赖 KV 生命周期管理，再按需引入 [[FlashAgents-MLSys26]] 式的流式交接。
3. **治理内部 Skill 库，防止「越加 Skill 越差」**：按 **SkVM** 的方法对内部投研/运维 Skill 做基线对照（测退化率）并按 `(model, harness)` 固定版本，避免未经验证的 Prompt 碎片污染所有 Agent。
4. **把安全审计与不可变账本前置**：结合 [[ADR-MLSys26]] 的全链路因果遥测与 [[OpenHands-MLSys26]] 的追加式事件日志，确保任何触发实盘/风控/生产配置变更的 Agent 动作均具备可回放、可审计的证据链。

---

## 相关页面

- 姊妹专题综述：[[AI-for-Systems-Survey]]（方向相反的 AI 优化系统专题）、[[AI-Infra-Survey]]（底层 LLM Serving/MoE/编译器底座）、[[AutoResearch-Survey]]（长程科研智能体）、[[Quant-Finance-Survey]]（量化交易智能体落地）
- 核心概念：[[AI-Agent-Systems]]、[[Agent-Memory]]、[[KV-Cache]]、[[Prefix-Caching]]、[[MCP]]、[[Snapshot-Restore]]、[[Confidential-Computing]]
- 研究提案：[[Harness-Free-Agent-KV-Lifecycle]]
- 会议综述：[[ATC-2026]]、[[MLSys-2026]]、[[OSDI-2026]]、[[NSDI-2026]]
- 返回 [[index]]
