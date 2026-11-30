---
type: synthesis
title: 面向小规模部署的无 Harness 依赖自适应 KV 生命周期管理方案
kind: research-proposal
tags: [research-proposal, kv-cache, prefix-caching, cache-eviction, ai-agent-systems, sglang]
updated: 2026-11-30
---

# 面向小规模部署的无 Harness 依赖自适应 KV 生命周期管理方案

> **定位**：面向单机/小规模 GPU 部署（如单机 8×H20）的 **Zero-Harness-Invasion Agent Lifecycle Inference in Radix Cache** 研究与工程提案。本方案结合 [[Prefix-Caching]]、[[Cache-Eviction]]、[[AI-Agent-Systems]] 与 [[SGLang]] 生态的 2026 顶会实证，对早期「压力期触发 LLM 短生成自判断」构想进行系统级重构。

---

## 1. 背景与问题定义

### 1.1 Evolving Infra 的启示与适用边界

`Evolving Infra`（arXiv:2611.12304）面向大规模集群提出了一套 agent-adaptive 推理架构：通过秒级角色切换（Symmetric Engine）、RDMA 共享主机 KV 池、在线规划器与 **Agent-Aware KV 管理**，在编码、数学与计算机使用等 agent 负载上相对 `NVIDIA Dynamo` 取得最高 4.1× 平均延迟降低与 14× P95 TTFT 降低。其 KV 生命周期管理的核心是**让 agent harness 显式上报分支事件**（`fork`、`compaction`、`finish`），维护分支引用计数，优先驱逐归零分支。

然而，对于高校实验室或中小团队常见的**单机多卡部署（如 8×H20 + 1–2 TB Host DRAM）**，该方案的两个前提均难以满足：
1. **集群规模前提不成立**：单机不具备跨节点动态切换 PD 角色与全局 RDMA KV 池的部署空间；
2. **Harness 侵入前提不成立**：用户接入框架高度异构（Claude Code、Cursor、OpenHands、自研脚本等），通常只走标准 OpenAI-compatible API，无法要求上游改造 harness 上报 `session_id`、分支或 `compaction` 信号（[[Agentix-NSDI26]] 同样因要求显式调用 `start_session` 而受限）。

### 1.2 为什么不能直接「内存紧张时让 LLM 短生成自判断」

早期设想是在内存压力上升时，对候选会话追加短 prompt 发起内部短生成，让模型自判断对话是否结束。结合 2026 顶会实证，这一路径存在四处硬伤：

1. **尖峰期正反馈恶化**：内存压力最高时恰是 GPU 算力与 HBM 带宽最紧缺的时刻。[[Semantic-Job-Search-Serving-MLSys26]] 在 [[SGLang]] 上证明，即便极短的打分任务也必须彻底移除 decode 循环才能压低尾延迟（p99 降 92.7%）；[[Lyu-DisaggregatedGC-OSDI26]] 同样表明后台计算任务在尖峰争抢资源会把尾延迟放大 10.5×。若候选 KV 已降级至 Host DRAM，为判断驱逐再将其换回 HBM（[[Strata-OSDI26]] 实测加载可占 prefill 的 74%）更会导致收益倒挂。
2. **整会话硬锁反噬延迟**：[[MotifAgent-ATC26]] 在 [[SGLang]] Radix-Tree 上实证，粗粒度的会话/请求级保留（`Soft`）会将早驱逐率推高至 **5.13%** 并使任务 P50 延迟劣于默认 LRU（10.07 s vs 9.89 s）；唯有分段分层保护（`Layered`）才能将早驱逐率压至 **0.77%**。在工具调用动辄占端到端时长 **33.6%–64.8%**（[[AgentMesh-ATC26]]）的负载下，硬锁长会话极易把活跃短请求的公共前缀挤出 HBM。
3. **语义盲区与校准偏差**：对话是否继续由外部用户与 harness 决定——coding agent 常在模型自认完成后因单测失败立刻带完整上下文回归（[[Axon-ATC26]] 测得平均 24.3 轮、P95 达 56 轮）；反之，`compaction` 导致旧分支瞬间废弃时，旧上下文中**不存在任何可供模型看出的线索**。此外，[[JITServe-NSDI26]] 与 [[PARROT-MLSys26]] 均表明 LLM 对自身后续行为的直接自预测存在显著偏差。
4. **忽略单机 Host DRAM 与简单启发式基线**：单机 8×H20 通常配有大容量主机内存，结合 [[Strata-OSDI26]]（已合入 SGLang HiCache）与 [[SHIP-MLSys26]] 的分层缓存可将前缀有效 TTL 拉长至数十分钟；同时 [[LAH-OSDI26]]、[[Merlin-OSDI26]] 与 [[OPKV-MLSys26]] 均表明 `S3-FIFO` 等固定骨架加阈值调优在大多数负载下显著强于默认 LRU。

---

## 2. 核心设计：零侵入三层隐式生命周期推断 + 三态分级驱逐

### 2.1 设计原则

- **对 Harness 零侵入、零改动**：仅消费标准请求/响应流与 Radix Tree 内部状态，不要求 `session_id`、不修改对话历史、不向客户端返回任何内部信息。
- **零额外解码开销（Zero-Extra-Decode）**：所有生命周期信号在请求到达/结束的既有路径上顺带采集，**绝不在内存高压期触发额外自回归生成**。
- **分段定价 + 三态决策**：抛弃「整会话硬锁 / 留或扔」二元逻辑，按 Radix 节点共享度与位置分段计价，并利用单机 Host DRAM 实现 **HBM 驻留 ↔ HiCache 异步降级 ↔ 直接丢弃** 三态管理。
- **强基线对齐与安全回退**：以 `S3-FIFO + HiCache` 为锚点骨架，任何推断信号仅作为有界优先级修正项，置信度不足时平滑退化回基础策略。

### 2.2 三层隐式生命周期信号（替代 Harness 上报）

| 信号层 | 采集时机与开销 | 推断的生命周期事件 | 机制说明 |
|---|---|---|---|
| **L1：协议与响应确定性信号** | 请求结束瞬间，**0 GPU 开销** | `tool_wait`（短期高概率回归） | 直接读取响应的 `finish_reason == "tool_calls"` 或尾部 tool-call 结束符；Serving 层天然可见，无需任何额外推理 |
| **L2：Radix Tree 拓扑变化信号** | 新请求前缀匹配时，**O(深度) CPU** | 隐式 `session` 链、`fork`、`compaction`（旧分支废弃） | 利用最长前缀匹配的父子关系串联隐式会话；若某活跃链的较浅祖先节点突然长出新分支、且新请求相对旧叶节点长度骤降或前缀结构重置，判定旧深分支发生 `compaction` 或回退，立即大幅降权 |
| **L3：EOS 隐状态轻量探针（可选增强）** | 正常 decode 输出 EOS 时，**0 额外 prefill/decode** | `session_end` 概率 + 预期复用间隔分位 | 直接复用已在 HBM 中的最后一层 EOS hidden state，送入几 KB 的线性/MLP 分类头（参考 [[Semantic-Job-Search-Serving-MLSys26]] 去 decode 思路与 [[JITServe-NSDI26]] 的毫秒级 QRF），在请求完成时异步更新节点生存分数 |

> **与早期构想的关键差异**：L1 + L2 完全不依赖模型推理即可覆盖 `tool_wait` 与 `compaction` 两大最高价值事件；L3 仅在离线验证证明其相对 L1+L2 有显著边际收益时才启用，且严格采用 0 额外解码的隐状态探针（而非多 token 文本生成）。

### 2.3 以 S3-FIFO 为驱逐骨架：机制与信号融合

[[LAH-OSDI26]] 与 [[Merlin-OSDI26]] 的大规模实证共同指向一条强共识：**不要在在线路径维护复杂的自适应数据结构，而是固定一个抗扫描的简单骨架，只把智能信号用来调节准入、晋升与淘汰动作**；[[OPKV-MLSys26]] 在 LLM KV 页驱逐上进一步验证了 **S3-FIFO > FIFO > LRU**。因此，本方案以 **S3-FIFO**（SOSP '23，*Simple, Scalable caching with 3 FIFO queues*）作为底层驱逐骨架，再将 L1/L2/L3 生命周期信号注入其状态转移中：

- **S3-FIFO 原生机制**：将缓存划分为三条 FIFO 队列并附带 2-bit 访问计数 `freq`（上限 3）：
  1. **Small 队列（`S`，默认占 10%）**：新对象一律先入 `S` 队尾；从 `S` 队头逐出时，若 `freq >= 1` 则晋升至 `Main` 队尾（`freq` 清零），若 `freq == 0`（一次性对象）则直接淘汰，仅将 key 元数据写入 `Ghost` 队列。
  2. **Main 队列（`M`，默认占 90%）**：存放已证明有复用价值的热对象；从 `M` 队头逐出时，若 `freq > 0` 则 `freq -= 1` 并插回 `M` 队尾（Second-Chance），为 0 才真正淘汰。
  3. **Ghost 队列（`G`，仅存元数据）**：若新来对象命中 `G`，说明它有跨窗口复用价值，下次跳过 `S` 直接进入 `M`。
- **为何天然契合 Agent KV 缓存**：单机 Agent Serving 中存在大量一次性子任务与刚被 `compaction` 替换掉的旧历史分支，它们在访问特征上就是典型的 *one-hit wonders*。原生 LRU 会让这些死分支把热前缀全刷一遍；S3-FIFO 则直接在 10% 的 `S` 队列中完成拦截，且命中时**无需移动链表节点**（只需更新计数），并发开销远低于 LRU。
- **L1 / L2 / L3 信号如何无痛接入 S3-FIFO**：
  - **高扇出公共前缀**（系统提示词、工具 schema、多分支共享祖先）：优先驻留 `M` 队列并提高计数保护，避免被长尾私有后缀挤出；
  - **L1（`tool_wait`）**：检测到 `finish_reason == "tool_calls"` 时，对当前叶节点赋予初始保护（例如直接进入 `M` 或将 `freq` 置 1 并附加短可抢占保护窗），防止在工具执行的数秒–数十秒间隙被 `S` 队列误杀；
  - **L2（`compaction` / 废弃分支）**：检测到较浅祖先分叉且旧深分支废弃时，立即将旧分支节点的 `freq` 清零并标记为 `dead`，在下次驱逐时优先回收且**跳过 `G` 与 HiCache 写回**；
  - **L3（可选 EOS 探针）**：在请求完成时仅用于调制两个轻决策——「进入 `S` 还是直接入 `M`」以及「从 HBM 逐出时降级至 Host DRAM 还是直接丢弃」。

### 2.4 分段优先级与 HBM / Host DRAM 三态驱逐

在 [[SGLang]] 的 `RadixCache` 与 `HiCache` 之上，将驱逐粒度下沉到 **Radix Tree 节点（前缀段）**而非整条会话，并结合上述 S3-FIFO 骨架形成三态流转：

1. **节点分段定价**（吸收 [[MotifAgent-ATC26]] 的 `Layered` 思想）：将高扇出公共前缀与活跃尾部私有段分开计价，结合 L1/L2/L3 推断的「预期下次访问时间 $t_{\text{next}}$」与「重算 vs 换入代价比」（参考 [[CacheSched-ATC26]] 与 [[Stream2LLM-MLSys26]]）决定优先级。
2. **三态迁移规则**：
   - **保留 HBM（驻留 `M` / 受保护 `S`）**：处于 `tool_wait` 短保护窗（有上限且可被更高优先级抢占，避免硬锁死锁）或高扇出公共前缀节点；
   - **异步降级至 Host DRAM（HiCache）**：工具耗时超过短保护窗、或 L3 预测「可能回归但间隔较长」的深分支节点（同时保留 `G` 元数据以便回归时快速晋升）；
   - **直接丢弃（跳过写回 Host DRAM 与 `G`）**：L2 检测到 `compaction` / 废弃分支、或 L3 高置信度判定已终结的会话尾段——不仅省 HBM，还直接节省 HiCache 的 PCIe 写回带宽与主机内存占用。

### 2.5 与现有工作的定位对比

| 维度 | `Evolving Infra` | [[MotifAgent-ATC26]] / [[Agentix-NSDI26]] | [[Strata-OSDI26]] / [[CacheSched-ATC26]] | 本方案 |
|---|---|---|---|---|
| 信号来源 | Harness 显式上报 `fork/compaction/finish` | 离线 Motif 提示 / 显式 `start_session` | 纯请求到达与 I/O 带宽模型 | **零侵入 L1 响应态 + L2 树拓扑 + L3 EOS 探针** |
| 对 Harness 侵入 | 需改造并上报 | 需透传 `extra_body` 或调用 SDK | 无侵入 | **完全透明，零改动** |
| 适用规模 | 大规模集群（数十–数百卡） | 单机 / 小集群 | 单机分层 / 集群路由 | **明确针对单机多卡（如 8×H20 + 大 Host DRAM）** |
| 驱逐粒度与动作 | 分支引用计数（留/扔） | 分段 TTL / 程序级队列 | 成本截断加载 / 延迟命中 | **Radix 节点分段 + HBM/DRAM/丢弃三态** |

---

## 3. 基于 SGLang 的分阶段验证与推进计划

核心策略：**先用 1–2 周完成上界摸底与证伪实验（Phase 0–1），确认有足够收益空间后再投入引擎改造（Phase 2–4）**。

### Phase 0：强基线与 Oracle 上界摸底（第 1 周）

- **环境与数据**：单机 8×H20（记录 Host DRAM 容量与 PCIe 带宽）部署最新版 [[SGLang]]，准备 2–3 条真实多轮 agent trace（覆盖 coding + `compaction` + 长耗时工具调用；注意保留真实 client 结构与长尾到达，避免 [[ServeGen-NSDI26]] 指出的合成重采样失真）。
- **拉齐 4 个强基线**：
  1. `LRU`（SGLang 默认）
  2. `S3-FIFO`（验证 [[LAH-OSDI26]] / [[OPKV-MLSys26]] 在单机 KV 缓存上的红利）
  3. `LRU / S3-FIFO + SGLang HiCache`（含 [[Strata-OSDI26]] 优化）
  4. `Oracle`（上帝视角：回放时注入真实的下次复用时间与 `compaction` 事件）
- **Go / No-Go 判据**：量化 `Oracle` 相对 `S3-FIFO + HiCache` 在 **lost KV reuse 比例、额外 prefill token、P95 TTFT 与端到端吞吐**上的差距。若差距不足 10%，需重新评估单机瓶颈是否在 I/O 或调度层而非驱逐策略。

### Phase 1：三层信号的离线有效性消融（第 2 周）

在真实 trace 回放模拟器上逐层拆解信号贡献（避免过早陷入在线调试）：
1. **L1（`finish_reason == "tool_calls"`）+ L2（Radix 树分叉/回退检测 `compaction`）** 能吃回多少比例的 Oracle Gap？
2. **L3（EOS hidden state 线性/MLP 探针）** 相对 L1+L2 的增量 Precision/Recall、AUROC 与端到端收益有多大？（顺带与早期「短生成自判断」做一次小规模离线对照，用数据量化后者的延迟税与准确率上限。）
3. 决策门槛：若 L1+L2 已吃回大部分 Oracle Gap，则 V1 原型保持纯零学习开销的确定性系统；若 L3 带来显著净增益，再将轻量探针纳入 V1。

### Phase 2：SGLang 最小可用原型（第 3–4 周）

- 扩展 SGLang 的 `EvictionStrategy` 与 `RadixCache` 节点元数据（不引入 `session_id` 外部依赖）：
  - 在 `TreeNode` 上维护节点扇出度、最近访问时间、L1 响应终止类型与 L2 分叉/废弃标记；
  - 实现分段优先级函数 `AdaptiveRadixStrategy`（基于 `S3-FIFO` 或分层优先级队列，禁止整会话硬锁，对 `tool_wait` 设可抢占短保护窗）；
  - 打通 `HiCache` 写回过滤：对 L2 判定为废弃/终结的节点直接丢弃、跳过异步写回 Host DRAM。

### Phase 3：可选 L3 探针集成与鲁棒性加固（第 5–6 周）

- 若 Phase 1 验证 L3 有显著净收益：在 decode EOS 路径旁路抓取最后一层 hidden state，经异步轻量探针更新节点生存分数（严格 0 额外 prefill/decode）；
- 增加动态压力自适应（内存水位分级、低置信度平滑回退至基础策略）与完备配置开关；
- 压测验证所有新路径对主流量 P99 TBT 与 CPU 调度开销的影响（控制 CPU 开销在 GPU 执行时间的 1% 以内，对标 [[Feather-ATC26]]）。

### Phase 4：系统评估与论文/工程沉淀（第 7–8 周）

- **对比矩阵**：`LRU`、`S3-FIFO`、`S3-FIFO + HiCache`、`Soft 会话硬锁`（复现 [[MotifAgent-ATC26]] 反例）、`本方案（L1+L2 / L1+L2+L3）`、`Oracle`。
- **核心指标**：端到端任务完成时间（P50/P95）、TTFT 与 TBT SLO 达成率（goodput）、额外 prefill token 数、Host DRAM 写回流量节省、额外 CPU/GPU 开销占比。
- **敏感性与边界分析**：扫描显存紧张度（并发度）、工具平均暂停时长、`compaction` 频率与模型规模（如 8B/32B/70B），明确给出本方案的生效区与失效边界。

---

## 4. 目标投稿定位与核心叙事策略

对照 2026 四大顶会（[[ATC-2026]]、[[OSDI-2026]]、[[MLSys-2026]]、[[NSDI-2026]]）的录用风格，本提案的目标会议与叙事锚点如下：

| 目标会议 | 匹配度 | 核心策略 |
|---|---|---|
| **ACM SIGOPS ATC / EuroSys** | **首选（最稳、最对口）** | 契合「真实单机/小集群痛点 + 主流引擎（[[SGLang]]）轻量落地 + 扎实消融」范式（对标 [[MotifAgent-ATC26]]、[[Feather-ATC26]]、[[CacheSched-ATC26]]） |
| **MLSys** | **强备选（视 L3 收益而定）** | 若 Phase 1 证明 **L3 EOS 隐状态探针**相对纯 L1+L2 确定性规则有显著且跨模型可泛化的净收益，ML×Systems 跨层叙事非常契合 MLSys；若纯 L1+L2 已足够，则优先投 ATC / EuroSys |
| **SoCC** | **保底 / 快速发表** | 对中小规模多租户推理部署友好 |

**拉高论文上限的三个关键杠杆**：
1. **Headline 做成「零侵入逼近有侵入上限」**：不仅击败 `LRU` 与 `S3-FIFO + HiCache`，更要在同一真实 agent trace 上复现 `Evolving Infra` 式的显式 harness 上报作为 Oracle 上界，证明零侵入方案可吃回 **80%+ 的 Oracle 收益**，从而在立意上质疑「强耦合改造 harness」的必要性。
2. **补足跨 Harness 一手实证刻画**：收集 Claude Code、OpenHands、SWE-agent、Deep Research 等真实轨迹，量化 Serving 层视角下「幽灵 KV（`compaction` 废弃分支 + 长暂停工具分支）」对 HBM 容量与 HiCache 写回带宽的真实浪费占比。
3. **坚持可上游化的极简插件形态**：严格保持 [[SGLang]] `EvictionStrategy` 低侵入接口与可复现评测脚本（参考 [[Strata-OSDI26]] 与 [[Semantic-Job-Search-Serving-MLSys26]] 的上游化路线）。

> **在整体研究布局中的位置**：见 [[Small-Lab-AI-Infra-Research-2026]]（作为小 Lab 3–4 个月短平快稳发线，并为 Agent 原生运行时方向沉淀多轮真实轨迹与引擎基础）。
