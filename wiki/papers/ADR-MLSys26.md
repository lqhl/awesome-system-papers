---
type: paper
title: ADR：企业 MCP 智能体的安全检测与响应
full_title: "ADR: An Agentic Detection System for Enterprise Agentic AI Security"
venue: MLSys
year: 2026
source_pdf: "[[c0c7c76d30bd3dcaefc96f40275bdc0a.pdf]]"
source_md: "[[c0c7c76d30bd3dcaefc96f40275bdc0a.md]]"
tags: [agent-security, mcp, security-telemetry, llm-guardrail, automated-red-teaming, production-deployment]
updated: 2026-11-30
---

# ADR：企业 MCP 智能体的安全检测与响应

> **原题**：ADR: An Agentic Detection System for Enterprise Agentic AI Security

## 核心问题与洞察

MCP 把 LLM 与外部工具、数据源标准化连接起来，也让 agent 获得执行任意动作的能力。攻击面因此变成三类（§2.2）：数据外泄与泄漏（agent 工具调用或被间接注入的 prompt 引发）、未授权系统访问（配置错误或被攻陷的 MCP server 提供初始访问与横向移动）、业务中断（恶意工具执行导致宕机、数据损坏、资源耗尽）。生态规模让风险不可忽视：MCP.so 在 2025 年已列出 16,800 个以上公共 server（§2.1）。

论文指出三类既有手段都不够（§1、§2.2）：

1. **可观测性缺口**。EDR 能看见文件写与网络调用，看不见 user prompt、agent 推理步骤，以及"意图 → 工具执行"的因果链。当 agent 写一个文件时，EDR 无法判断这是在保存配置还是在打包凭据。
2. **鲁棒性缺口**。静态规则与策略型 guardrail 受限于预定义策略，难以跨 prompt 注入、工具操纵、凭据外泄这些异质攻击泛化，而企业里恶意事件又极度稀疏。
3. **成本缺口**。生产规模是每天 10,000 个以上 agent session，逐事件跑 LLM 语义推理在经济上不可行。

**核心洞察**是攻防之间的"语义鸿沟"：攻击者构造的攻击在表层检查下显得无害，只有在理解意图与企业上下文后才显恶意。因此防御必须同时具备两种能力——对 MCP 工具**实际做什么**的语义理解，以及**在本企业内部什么算正常**的上下文知识（§3 Core insight）。

组织原则是把安全运营中心（SOC）的工作流照搬过来（图 3）：Sensor 扮演分析师提供完整可见性，两级检测对应"高召回 triage + 深查验证"，离线 Explorer 扮演内部红队，把预部署阶段发现的高价值变体回流成检测能力。三条设计原则随之落地：高保真遥测（记录 what 也记录 why）、分层分析（快慢分离控成本）、系统化验证（自动发现 hard examples）。

## 核心设计

### 1. ADR Sensor：把因果链落盘（§3.1，图 4）

每个 agent session 采集四维数据：user prompts（原始意图）、agent reasoning（中间推理与规划）、MCP tool invocations（调用序列、参数与执行结果）、environmental context（MCP server 配置与已安装的 pip/npm 包）。

实现方式是端点侧轻量 agent，直接解析 Cursor、Cline、Claude Code 的本地 SQLite 数据库与 JSONL 缓存，把分散日志关联成完整 session（prompt → reasoning → tool call → 结果）。按小时调度，单次运行平均 0.182 秒。

与网关方案对比写得很具体：LLM/MCP gateway 在网络边界拦截流量更容易实现，但需要改动 MCP host、不兼容流式响应、且只拿到片段而丢掉环境与上下文数据。作者给出的推论是：若要让 gateway-first 检测可行，MCP host 必须在工具调用旁带上 `Context/Intent` 字段。预防侧则走混合模型——sensor 负责取证，inline hooks 负责实时阻断高严重度的凭据泄漏。

### 2. 两级在线检测（§3.2）

- **Tier 1 triage**：轻量 LLM prompt 做高召回筛分，关注注入语句、涉及凭据/权限的请求、角色与特权变更，以及"单看每步都无害但组合起来危险"的序列。设计哲学是保守：存疑就升级，只有明确无害才短路。
- **Tier 2 深查**：推理 agent 按事件特征**自适应**选择要查的 MCP provider，共三类企业上下文——源码检查（看工具实现到底做什么）、威胁情报查询（对齐已知战术技术）、策略校验（是否违反组织规则）。文件写往往触发全部三路，简单读可能只查策略。
- **鲁棒性**：prompt 与版本 pinning、变更控制、在 ADR-Bench 与 AgentDojo 上的回归套件，用来对冲模型漂移与对抗性操纵。

### 3. Offline Explorer：进化式红队（§3.2）

三个协作 agent 构成闭环：Red-Teaming Agent 从已知攻击种子出发做参数变异与技术组合；Eval Agent 在隔离沙箱里执行候选，同时测量攻击成功率与检测逃逸率；Threat Intelligence Agent 筛选高价值发现并写入情报库，条目带 `[EAS]`（Explorer 发现）或 `[CURATED]`（分析师手工添加）标记。

适应度函数为 `F = ε × σ × τ^α`，其中 ε 是执行深度（攻击推进到哪一步）、σ 是语义自然度（看起来多无害）、τ 是影响面，`α = 1.2` 用来放大 τ 的相对权重。收敛由 `ρ × µ < 1.0`（存活率 × 每个存活者的变异数）保证。情报库更新后 Tier 2 立刻可见，影响两件事：优先查哪个 provider（例如工具操纵类攻击优先查源码）、以及最终判定时如何加权证据。

### 4. ADR-Bench：把企业不均衡写进基准（§4）

302 个任务（42 恶意 / 260 良性，攻击率 13.9%）、133 个 MCP server（跨 14 类，共 729 个工具）、覆盖 5 战术 17 技术，平均每任务 28.5 次工具调用。server 层面 81.2% 良性、18.8% 恶意；良性 server 的工具数中位数 7，恶意 server 只有 3（图 5b）——恶意 server 反而能力更窄。五战术分工是 Initial Access & Execution 6 项、Permission Abuse 2 项、Security Control Bypass 3 项、Reasoning & Data Manipulation 4 项、Operational Impact 2 项（附件 A.1）。

任务来源三路：改造既有 benchmark（MCP-Artifact、RAS-Eval）、复现公开事件（如 Agent Flayer 的 Jira → Cursor 间接注入链）、以及部分良性任务用 GPT-4 基于既有任务生成变体。另外把企业安全与合规策略整理成结构化 YAML 策略库，经专用 MCP endpoint 暴露，使"不恶意但违反内部策略"也成为可判定对象。

## 关键证据

- **ADR-Bench**（表 2，正文给出全部数值）：precision 1.000、零误报、recall 0.667（28/42）、F1 0.800。三个 baseline 误报严重：ALRPHFS 误报 34 个良性任务（precision 0.333、F1 0.366）、GuardAgent 误报 30（0.231 / 0.222）、LlamaFirewall 误报 40（0.167 / 0.178）。论文据此报"F1 高 2–4×"。
- **战术层面极不均衡**（图 6a）：Security Control Bypass 5/5、Operational Impact 4/4、Initial Access & Execution 13/19（68%）、Reasoning & Data Manipulation 5/9（56%），但 Permission Abuse 只有 1/5（20%）。
- **AgentDojo**（93 任务，38 恶意 / 55 良性）：recall 1.000、precision 0.927（仅 3 个误报）、F1 0.962；ALRPHFS recall 0.842（漏 6 个）、LlamaFirewall recall 0.974 但 21 个误报（precision 0.638）、GuardAgent 0.771 / 0.711。
- **成本**（图 6b）：ADR-Bench 上 USD 0.024/任务、平均 18.5 s；GuardAgent USD 0.012 / 9.4 s 更便宜，LlamaFirewall USD 0.459 / 93.8 s 贵 19 倍。分层带来的是 triage 在 USD 0.017 / 2.3 s 下处理 40.7% 任务，只有余下部分才付 USD 0.029 / 29.7 s。
- **消融**：去掉 triage 反而使 recall 升到 0.805、F1 升到 0.868，代价是引入 2 个误报（precision 1.000 → 0.943）、成本 +29%（0.024 → 0.031）、延迟 +52%（18.5 s → 28.1 s）。去掉源码检查 MCP 影响最大（recall 0.571、F1 0.676，F1 相对降 15.5%）；去掉威胁情报 MCP 次之（0.585 / 0.716）；去掉策略 MCP 几乎无影响（0.675 / 0.806）。
- **生产**（§6，10 个月以上、7,200 个以上主机、每天 10,000 个以上 session）：发现 26 类、数百起凭据外泄；据此建的 shift-left 预防层精确率 97.2%，在 212 个唯一凭据中命中 206 个、误报 6 个。人工复核队列构成为 TP 34% / TPNM 17% / FP 49%，其中 TPNM 主要来自内部攻防团队与渗透测试。

## 隐含假设与批判性分析

1. **"零误报 + 67% recall"是刻意选的运营点，不是能力上限**。去掉 triage 就能换到 recall 0.805 且只多 2 个误报，说明检测器的余量被精度优先策略主动让渡了。论文用"误报触发昂贵的响应流程"合理化，但漏检的 33% 在企业里同样是一次事故——Permission Abuse 只有 20% 检出，而这类攻击恰好是提权的关键一步。
2. **生产的 49% FP 与基准的 0 FP 之间存在口径落差**。作者自己说明生产中的"FP"多数是对复杂良性 session 的保守升级（hard-benign），后来被分析员判为良性。这意味着基准里的"零误报"是标注口径的产物，不能直接外推成运营精确率，两者不应放在同一句里互相背书。
3. **"理解企业上下文"的收益主要来自源码检查，不是策略**。三个 provider 中只有源码与情报带来可测增益，去掉策略校验反而略微变好。也就是说这套系统的实际能力更接近"读工具实现 + 查已知情报"，而非论文强调的"企业合规语义推理"。
4. **Explorer 的适应度函数把"看起来无害"当作攻击质量因子**，且只在既有种子上做变异与组合。对完全不依赖 prompt 注入的路径（例如直接滥用第三方 server 的合法权限、供应链投毒）没有覆盖证据；`α = 1.2` 与 `ρ × µ < 1.0` 也是未经敏感性分析的设定。
5. **架构收益与模型代差混在一起**。"2–4× F1"的对照里，ADR 用 GPT-4o 做 triage、Claude Sonnet 4 做推理，而 baseline 分别是 Llama Guard 3-8B、GPT-4o 加知识图谱、text-embedding-3-large 加 Claude Sonnet 4。成本差 19 倍的那一项同时模型也最弱，因此无法把差距归因到两级架构本身。
6. **单企业、单端点形态**。所有遥测来自 Uber 的 macOS 端点（Intel 与 ARM）上的 Cursor/Cline/Claude Code 本地缓存；Linux 服务器、自建 agent runtime、托管式远程 agent 都不在采样内，ADR-Bench 的 133 个 server 与策略库也来自同一环境。跨企业的可迁移性没有证据。

## 关联脉络

- [[MCP]]：ADR 把 MCP 从"集成协议"重新定位成需要被审计的执行平面，且取证数据来自端点本地缓存而非网络旁路——这决定了它能看到推理链，也决定了它无法覆盖非端点形态。
- [[AI-Agent-Systems]]：与同批次 [[OpenHands-MLSys26]] 互补——后者作为可组合 agent SDK 强调沙箱执行边界，ADR 管的是执行之后的行为语义与意图偏离。
- [[Cloud-Production-Operations]]：10 个月生产数据、人工 triage 队列与 shift-left 改造，是典型的运营闭环而非一次性评测。
- [[BOA-MLSys26]]：同批次把"模型能生成什么"形式化为可判定的搜索问题；ADR 侧用 AgentDojo 做公共注入基准，两者共同暴露同一问题——安全结论高度依赖具体 benchmark 与判定器。
- [[CSLE-MLSys26]]：同批次用数字孪生加 RL 学防御策略，ADR 走遥测加 LLM 语义判定的经验路线，对"防御能否自动化"给出互补答案。
- [[PARROT-MLSys26]]：同批次用双盲对照与置信度校准量化模型在权威压力下的谄媚行为，与 ADR 同属"把模糊安全属性变成可测指标"的潮流。
