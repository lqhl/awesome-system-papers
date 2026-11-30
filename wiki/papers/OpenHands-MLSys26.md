---
type: paper
title: OpenHands：可组合的生产级软件智能体 SDK
full_title: "The OpenHands Software Agent SDK: A Composable and Extensible Foundation for Production Agents"
venue: MLSys
year: 2026
source_pdf: "[[5fd0b37cd7dbbb00f97ba6ce92bf5add.pdf]]"
source_md: "[[5fd0b37cd7dbbb00f97ba6ce92bf5add.md]]"
tags: [ai-agent-systems, agent-sdk, event-sourcing, sandboxing, llm-routing, mcp]
updated: 2026-11-30
---

# OpenHands：可组合的生产级软件智能体 SDK

> **原题**：The OpenHands Software Agent SDK: A Composable and Extensible Foundation for Production Agents

## 核心问题与洞察

OpenHands 是软件工程 agent 领域最活跃的开源项目之一，18 个月内积累 64k+ GitHub stars 与数百名贡献者（§1）。但它的初代架构（V0）是为快速原型设计的：agent 逻辑、评测套件、CLI、Web 服务、前端、多种 runtime provider 全塞在一个 monorepo 里，且建立在"所有工具调用都必须在 Docker 沙箱内执行"的假设上。规模一大，四个结构性矛盾暴露出来（§3）：

- **沙箱强制化与本地灵活性冲突**。每个会话跨两个独立进程，状态可能分叉；沙箱崩了 agent 还活着（或反之）就产生损坏会话。多租户下单个用户的重量级动作（原文举例：批量访问网页产生超大截图）能耗尽容器资源、连带崩掉共享同一应用的其它 agent。更麻烦的是 MCP 假设 agent 能在本地直接访问凭证、文件和 IDE，为了支持本地执行只好加例外层，于是出现本地版 MCP 与工具的重复实现（图 1a）。
- **配置跨多个并行层级演化**。部署、agent 行为、LLM 路由、沙箱参数、UI 选项互相交叠，不同入口（CLI/headless、Web UI、GitHub App、SaaS）各自维护覆盖规则，两个参数相同的运行仍可能行为不同。最终长成 **140+ 字段、15 个类、2.8K 行配置代码**。
- **monorepo 让研究依赖污染生产**。社区贡献的 benchmark 带来重依赖与版本冲突，直接渗进主应用，部署变重变脆。
- **缺少结构化的可组合性**。加一个新行为往往要改核心逻辑或为特定入口开分支。

作者的洞察不是"再修一层"，而是把经验反向提炼成四条原则：**隔离可选（sandboxing 应为 opt-in）、默认无状态且状态只有一个来源、关注点严格分离、双层可组合（部署包与类型化组件）**。其中"哪一个组件允许可变"这一条是整套架构的枢纽：agent、tool、LLM 全部是不可变、构造时校验的 Pydantic 模型，唯一可变对象是会话状态。

## 核心设计

### 1 四包分层与本地/远端的同一套 API（§4.1，§4.10，图 5、图 6、图 7）

`openhands.sdk`（Agent / Conversation / LLM / Tool / MCP 与事件系统）、`openhands.tools`（具体工具实现）、`openhands.workspace`（Docker、托管 API 等执行环境）、`openhands.agent_server`（REST/WebSocket 服务）。拆分的动机是工程性的：sdk 保持轻量以便嵌入各种场景，tools 把慢测试从核心变更里隔离，workspace 提供可选沙箱而不让核心膨胀，server 让"带不带容器"都能跑。

`Conversation` 是工厂：传入路径或 `LocalWorkspace` 得到 `LocalConversation`，整套循环在进程内跑；传入 `RemoteWorkspace` 得到 `RemoteConversation`，把 agent 配置序列化成 JSON 提交给 `/conversations`，服务端重建 agent、启动本地执行循环，并通过 WebSocket 实时回推事件流（避免轮询）。两者 API 完全一致，"在 notebook 里交互式跑的代码"换成容器化多租户部署不需要改代码。官方 Docker 镜像里打包了 API server、VSCode Web、VNC 桌面与常驻 Chromium，每个 agent 实例独占容器。`Workspace` 抽象只固定四个动作：执行命令、上传、下载、按路径读写，`LocalWorkspace` 直接用 `subprocess`，`RemoteWorkspace` 把同样调用变成 HTTP 请求。

### 2 事件溯源状态（§4.2，表 1）

所有交互都是追加到日志的不可变事件。事件分两层：`LLMConvertibleEvent` 提供 `to_llm_message()` 以便送进模型，其下是 `ActionEvent` 与 `ObservationBaseEvent` 组成的动作—观测循环；内部事件（上下文压缩、状态更新）直接从基类 `Event` 继承，只做记账、不暴露给模型。`ConversationState` 是唯一可变实体，持有元数据字段与只增不改的 `EventLog`，用 FIFO 锁做线程安全，更新走两条路径：只改元数据，或追加事件。持久化也是双路径——元数据每次修改整体写 `state.json`，事件则一事件一 JSON 文件增量落盘，恢复时加载状态再重放事件，agent 会自动识别未完成会话并从最后已处理事件续跑。

这条设计同时解释了 V0 里"两个进程状态分叉"的问题为何消失：组件不再持有跳步骤的可变状态，恢复所需的全部信息都在日志里，进程崩溃只意味着少了一个事件，而不是丢失了一段上下文。

### 3 工具契约与 MCP 一等公民（§4.4，图 4）

每个工具由三件东西定义：`Action`（LLM 产出的 JSON 参数先经 Pydantic 校验）、`ToolExecutor`（真正执行）、`Observation`（结构化输出并转成 LLM 可读格式）。MCP 工具不是特例——`MCPToolDefinition` 继承标准接口，`MCPToolExecutor` 把执行委派给 FastMCP 的 client，JSON Schema 自动翻译成 Action 模型，于是外部工具和原生工具在校验、类型、序列化上完全同构。为了支持分布式，工具规格与实现解耦：Python executor 不可序列化，所以跨进程只传"注册名 + JSON 参数"，由注册表在运行时按会话上下文重建完整定义。

### 4 安全、上下文与凭证（§4.6，§4.8，§4.9）

安全被放进控制回路：`SecurityAnalyzer` 给每个工具调用打低/中/高/未知风险，`ConfirmationPolicy` 按风险与动作细节决定是否要人批准，需要时 agent 停在 `WAITING_FOR_CONFIRMATION`，被拒后可换更安全的替代方案；内置组合是 `LLMSecurityAnalyzer`（让模型在工具调用里附带风险字段）+ `ConfirmRisky`（默认拦 high）。上下文侧用 `Condenser` 把旧事件替换为摘要，压缩结果本身以 `CondensationEvent` 写回日志，因此日志永远完整、condenser 保持无状态。凭证由 `SecretRegistry` 按会话隔离、执行时才绑定，输出里的密钥一律掩码为 `<secret-hidden>`，并支持会话中途轮换。

### 5 LLM 抽象（§4.3，图 3）

`LLM` 类经 LiteLLM 覆盖 100+ provider，同时支持 Chat Completions 与 Responses 两套 API；原生解析前沿模型的推理字段（Anthropic 的 `ThinkingBlock`、OpenAI 的 `ReasoningItemModel`）。`NonNativeToolCallingMixin` 把工具 schema 转成文本指令并用正则抽回调用，使没有原生 function calling 的模型也能跑 agent 循环。`RouterLLM` 允许按请求选模型，示例 `MultimodalRouter` 把带图请求路由到多模态模型、纯文本请求路由到更便宜的模型。

Agent 侧对应的是"无状态事件处理器"（§4.5）：agent 只发事件、不直接返回结果，通过 `on_event` 回调把生成与执行控制分开。这一条设计同时买到三件事——安全检查能在执行前插进动作流、执行可暂停/恢复并支持上下文溢出后的重建、中间结果能实时流向 UI。子 agent 委派被实现为一个普通工具（父 agent 派生并阻塞等待子会话），说明复杂的层级协调无需改动核心。

## 关键证据

- **特性对比（§1，§6，表 3）**：对 OpenAI Agents SDK、Claude Agent SDK、Google ADK 逐项比较 31 个特性，15 项至少一方已具备，另外 16 项由 OpenHands 独有地组合在一起——包括原生远端执行与沙箱、带 REST+WebSocket 的生产级 server 与 workspace 接口（VSCode/VNC/浏览器）、LLM 驱动的动作级安全分析、以及含非 function-calling 模型的多 LLM 路由。
- **SWE-Bench Verified（§5.2，表 2）**：Claude Sonnet 4.5 + extended thinking 下达 **72%** 解决率。
- **GAIA（val，§5.2）**：同一模型下 **67.9%** 准确率；开源模型 Qwen3 Coder 480B 仍有 **41.21%**。作者称略优于 OpenHands-Versa，据此论证"架构重构没有牺牲 agent 能力"。
- **持续测试成本（§5.1）**：三层测试——每次提交跑 mock 掉 LLM 的程序化测试；每日及 PR 按需跑真实模型（Claude Sonnet 4.5、GPT-5 Mini、DeepSeek Chat）的 LLM 测试，每次 USD 0.5–3、5 分钟内完成；benchmark 评测按需、每次 USD 100–1000、以小时计。
- **运行期能力细节（附录 A.1–A.9）**：MCP 集成支持 OAuth 与本地/远端服务器；暂停与恢复用 `AgentExecutionStatus`（RUNNING/PAUSED/FINISHED/ERROR）跟踪；四个 SDK 中只有 Claude 提供服务端上下文编辑策略，OpenAI Agents SDK 与 Google ADK 的上下文压缩、静态上下文文件、自动标题均需应用层自建。
- **数据边界**：评测固定在 SDK commit `54c5858` 与 benchmarks commit `88f1d80`，只有 SWE-Bench Verified 与 GAIA 两个能力型 benchmark，表 2 的其余列在解析稿中是图片，正文只给出上述三个数字。除了测试流水线的单项成本与时长，全文没有任何面向服务质量的延迟、并发或恢复数据。

## 隐含假设与批判性分析

1. **"隔离可选"把安全责任推回使用者**。默认本地执行、只有显式用 `DockerWorkspace` / `RemoteWorkspace` 才进沙箱，而 §3.1 自己论证过 V0 强制沙箱正是因为"一个用户的重量级动作能崩掉别人的 agent"。V1 的补偿是 §4.9 让 LLM 自己给动作打风险等级——但这层判断与被执行的内容共享同一个上下文，prompt injection 恰恰能影响它。论文没有给出对注入攻击的量化评估。
2. **"生产就绪"是架构论证，不是实测**。全文没有吞吐、会话并发数、启动/恢复延迟、内存占用等系统指标；SWE-Bench 与 GAIA 衡量的是 agent 能力。评价"可生产"的证据主要是 31 项特性对比与代码结构。
3. **事件溯源的代价没有测量**。恢复靠重放事件，而软件工程 agent 一次会话可持续数小时、事件数可达数千；论文只论证"增量持久化避免重写大历史"，没有给重放耗时或日志体积随会话长度的增长曲线。
4. **特性对比是自选维度、自评勾选**（表 3 标注 as of Oct 29, 2025），没有第三方复现；"16 项独有"里既有架构必然（事件溯源、可选沙箱），也有生态选择（多 LLM 路由、静态上下文文件），两类混在同一计数里削弱了结论的说服力。
5. **benchmark 数字锚在外部模型版本上**。commit 可以固定，Claude Sonnet 4.5 的行为不能；换模型或模型更新后 72% / 67.9% 都不再可复现，因此这组数字更适合当作"架构不拖后腿"的存在性证据，而不是可比的性能指标。
6. **上下文压缩的 2× 成本降幅引自外部博客**（§4.6 引用 Smith, 2025），不是本文实验；把这条当作 SDK 的能力证据属于二手引用。

## 关联脉络

- [[AI-Agent-Systems]]：该页把 agent 运行时拆成控制流、工具接入、有状态沙箱、可观测性等层。OpenHands SDK 提供了一个"从单体长成分层"的完整案例：矛盾不是某个模块慢，而是层级边界缺失，因此解法是重新划线而不是优化。
- [[MCP]]：本文把 MCP 工具与原生工具收敛到同一 Action/Observation 契约，并指出 MCP 的隐含前提是"agent 能在本地直接取用凭证与文件"，这正是与 V0 强制沙箱冲突的根源。
- [[VM-Isolation-and-Introspection]]：隔离从"强制"改为"可选"，但实现手段未变——仍是容器 + 每实例独立文件系统。差别在于隔离与否成为部署决策，而不是框架假设。
- 同批次 [[Matrix-MLSys26]]：两者都在做 agent 运行时，Matrix 用消息驱动与行级调度换吞吐、只关心合成数据流水线；OpenHands 用事件溯源与可组合包换可维护性与安全，关心的是单个长会话的可靠推进。一个是横向扩展问题，一个是纵向生命周期问题。
- 同批次 [[OSWorld-Human-MLSys26]]：后者测量计算机使用 agent 的端到端效率并指出领先 agent 仍多花 1.4–2.7× 步数。OpenHands 这类 SDK 只报任务成功率，恰好落在它批评的盲区里——成功率高的 agent 也可能极慢。
