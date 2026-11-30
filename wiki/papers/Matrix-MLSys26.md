---
type: paper
title: Matrix：点对点多智能体合成数据生成框架
full_title: "Matrix: Peer-to-Peer Multi-Agent Synthetic Data Generation Framework"
venue: MLSys
year: 2026
source_pdf: "[[f4b9ec30ad9f68f89b29639786cb62ef.pdf]]"
source_md: "[[f4b9ec30ad9f68f89b29639786cb62ef.md]]"
tags: [multi-agent-systems, synthetic-data, distributed-runtime, ray, row-level-scheduling, message-passing]
updated: 2026-11-30
---

# Matrix：点对点多智能体合成数据生成框架

> **原题**：Matrix: Peer-to-Peer Multi-Agent Synthetic Data Generation Framework

## 核心问题与洞察

合成数据已成为 LLM 训练的主要数据来源之一，而越来越多生成任务需要多个专门 agent 协作（提出、验证、精修、多轮对话），控制流从线性管线变成带循环的图（§1）。现有两条路都不适合大规模生产：

- **中心编排器**：所有执行顺序（控制流）、消息传递（数据流）、LLM 与容器化环境的请求生命周期都由一个编排器管理。并发数上万后，单一控制点成为瓶颈（§4.1，图 2a）。官方 Collaborative Reasoner 实现实测在增加 A100 节点时吞吐提前进入平台期（图 4）。
- **领域专用框架**（AgentInstruct、SWE-Agent、SWE-Synth、TaskCraft、AgentSynth）：把编排与调度逻辑硬编码进实现。要并发大量任务，只能起海量独立工作流实例，或外接 Kubernetes Jobs、Airflow、分布式任务队列——多一层并发协调就多一层工程负担（§1）。

作者的关键判断是：**问题不在编排逻辑本身，而在"控制流必须由一个中心进程持有"这个假设**。他们把合成数据生成重新表述为 data-to-data 变换：每行输入是一个独立任务，任务状态（编排逻辑、中间结果、对话历史）序列化进一条 orchestrator 消息，在 agent 之间点对点传递。既然 agent 本身无状态，它们就可以按角色独立横向扩展；既然状态跟着消息走，就不需要中心进程记住任何东西。由此带来第二个判断——**调度粒度必须从 batch 降到 row**：传统批处理引擎按固定 batch 推进，一条慢任务会拖住整批，后续 batch 空转（§4.4 称之为 batch-level scheduling）；Matrix 让每行完成就立刻触发下一个任务，把这种气泡消掉。

## 核心设计

### 1 P2P 编排：把控制流与状态塞进一条可序列化消息（§4.1，图 2，Algorithm 1）

核心数据结构是 `Orchestrator`：持有 `history`（对话与中间结果）、`order`（参与 agent 的顺序）、`index`（当前推进到谁）、`is_done` 标志。driver 只做一件事——把 orchestrator 投递给第一个 agent，然后放手（异步启动模型）。每个 agent 是持久的 `AgentActor`，内部一个 `_event_loop`：从自己的队列取 orchestrator，调用 `process()`，`update()` 写回结果并推进 `index`，选取下一个角色的某个实例并 `send()`。流程在 `is_done` 置位后路由到终止 agent `_sink`，由它落盘结果并聚合指标。角色组内用 `random.choice` 选实例，天然做负载分散。作者明确依赖 Ray 的 RPC 机制来规避竞态（§3.2）。

关键取舍：编排逻辑本身变成数据，换来扩展性，代价是状态每步都要在网络上搬运一次——这直接引出 §4.6 的消息卸载。

### 2 行级调度与并发控制（§4.4）

批处理引擎把任务分组进固定 batch，对同构负载能摊薄调度开销，但对控制流数据相关、长度方差大的多 agent 工作流会造成长尾阻塞。Matrix 对每个任务独立调度（row-level scheduling），并同时用两个机制限制在途量：`max_concurrency` 参数，以及派发到第一个 agent 时减、`_sink` 完成时加的信号量。作者把这一设计与 LLM 推理系统里的 continuous batching / token 级调度直接类比：都是完成一个就补一个，避免空槽（§5.2.2）。

### 3 分布式服务层与消息卸载（§4.2，§4.6）

重活全部外包给可独立扩缩的服务：LLM 推理走 gRPC 而非 HTTP 以省协议开销；因为 Ray head 节点容易变成网络瓶颈，Matrix 在本地缓存活跃 model replica 的 URL，让流量直接打到 worker 节点。有状态服务（Apptainer 容器）通过资源池 + 注册表把容器 ID 映射到运行该容器的 Ray actor，使多条命令能路由到同一个实例而不是随机一个。

消息卸载是这里最实用的设计对比：常见做法是把 orchestrator 的 `history` 放到 Redis 这类外置缓存，但那只是把 agent 之间的流量变成 agent 与缓存之间的流量，而 history 每轮都要读—改—写，**总带宽反而可能翻倍**（§4.6）。Matrix 保留 history 结构在 orchestrator 内，把超过阈值（实验取 512 B）的大段内容写进 Ray 分布式对象存储、history 里只留对象 ID，内容不可变、按需拉取、orchestrator 结束时统一删除。

### 4 三种并行维度与容错（§4.3，§4.5）

并行被拆成数据并行（切分输入文件）、任务并行（asyncio 起大量在途任务）、agent 并行（每个角色若干 Ray actor，各自声明 CPU/GPU/内存）；论文实测这三者的收益极不对称（见下节）。还有一层与 Spark、Ray Data 同源的输入数据并行：把大目录里的小文件切成多个分区独立处理——但 Matrix 只借用这种切分，任务推进仍是行级而非批级。容错分两路：LLM 与容器请求失败时刷新活跃副本列表并重路由；agent actor 不恢复队列，而是给每个 Ray 节点打上 permanent / opportunistic 标签，只把 agent 调度到永久节点——用"避开"替代"恢复"，实现简单但放弃了把抢占式容量用于 agent 层。

### 5 三个 agent 环境的形态（§5，图 3、图 5、图 6）

可配置性由 Hydra 承担：角色、输入输出 schema、生成指标、资源需求（例如选哪个推理引擎）都写在配置里，`create_team()` 据此为每个角色起若干 Ray actor。三个 case study 恰好对应三种控制流形状：

- **Coral**：两个 agent 多轮讨论、分歧、达成一致，同一模型扮演双方（self-collaboration）。
- **NaturalReasoning**：三段流水线——Filter（微调 LLaMA-3.1-3B-Instruct 判断文档是否含推理内容，单 token 输出）→ Score（LLaMA-3.3-70B-Instruct 多轴质量打分）→ Question（抽问题、找参考答案、生成推理步骤）。
- **Tau2-bench**：User-simulator / Assistant / Tool-executor / Reward-calculator 四个功能 agent。工具 API 跑在分布式容器里以获得并发与隔离，reward 容器复用官方实现（重放全部工具调用并对数据库状态做断言），保证与 benchmark 指标可比。

这层设计划出了 Matrix 的复用边界：agent 逻辑与领域强相关，而「状态序列化 + 消息路由 + 服务外置」这一层与领域无关。

## 关键证据

- **Coral 多方对话（§5.1，表 1，图 4）**：31 个 A100 节点（248 GPU）、Llama-3.1-8B-Instruct。P2P 侧并发设为 248×50 = 12,400，baseline 用其自身最优并发 5,000。结果 4 小时生成 2B tokens，token 吞吐为官方 Coral 实现的 6.8×，两侧 agreement correctness 接近，与 Coral 论文报告的 0.456 一致。扩展曲线上 P2P 近线性、baseline 因单点调度开销提前平台化。
- **NaturalReasoning 数据整理（§5.2，表 2、表 3）**：处理 25M 篇 DCLM 文档，只有 5.45% 通过全部过滤，产出约 1M 高质量推理问答。32 个 A100 节点，3B 模型 32 副本、70B 模型 56 副本，并发上限 14k。
- **并行维度的收益差异（§5.2.1）**：把数据分区从 1 增到 20（每分区 700 在途任务）带来 1.61× 提速，因为原来 93% 文档被早期过滤掉、输入管线喂不饱 Filter agent；而把每分区并发从 1 提到 50 带来 3.8×（即使已有 240 个分区）；把 agent 实例翻倍收益有限，因为重活在 Ray Serve 里、agent 本身是 I/O 瓶颈。
- **调度粒度对比（§5.2.2，表 4）**：与 Ray Data 批处理基线比，P2P 在 25M 文档、相同 GPU 与 14k 并发下 token 吞吐高 2.1×。作者为保证可比，特意选了两套在各自系统里吞吐相近的配置（P2P 用 (20, 700, 1)，Ray Data 用 (240, 50, 1)）。
- **Tau2-bench 工具使用轨迹（§5.3，表 5，图 7）**：13 个 H100 节点、1.5k 容器、56 个 gpt-oss-120b 副本，token 吞吐为官方 Tau2-agent 的 15.4×，task reward 相当；baseline 受单机线程约束在约 500 线程饱和，P2P 随并发继续上升。
- **消息卸载效果（§5.3.1，图 9）**：512 B 阈值下约 12% 的对话被卸载，剔除瞬时尖峰后集群峰值网络从约 1 GB/s 降到 760 MB/s，约 20%。
- **数据边界**：三个 case study 都是 LLM 推理主导的 agent 流程，吞吐一律以 token/s 计，没有延迟分位数、没有 SLO、没有成本数据；规模上界在 13–32 节点、12.4k–14k 并发附近。

## 隐含假设与批判性分析

1. **吞吐优势部分来自"选对了配置"**。NaturalReasoning 的 2.1× 对比里，两个系统用的批大小不同（700 vs 50），作者解释为"小 batch 更平滑 GPU 请求、更契合 Ray Data 实现"。这在方法论上合理，但也意味着 2.1× 混合了调度粒度与批大小两个变量，论文没有给出同批大小下的对照。
2. **架构收益依赖"agent 是 I/O 密集"这一前提**。§5.2.1 自己测出 agent 实例翻倍几乎不提速，因为计算都在 Ray Serve。若 agent 侧有较重的本地 CPU/GPU 处理，消息驱动的 actor 数量、序列化开销与调度开销之间的关系论文完全没有评测，而"可弹性扩展的 agent"这一卖点恰好在这一区间才真正受压。
3. **容错是回避而非恢复，且无量化**。只把 agent 调度到 permanent 节点，等于承认抢占式容量不能承载编排层；论文没有给节点故障率、故障下的吞吐退化或恢复时间的任何数字，只用"实现简单"来论证。
4. **卸载阈值是在单一负载上调出来的**。512 B 与"约 12%"来自 Tau2-bench 的对话长度分布（图 8）。换成长上下文或多模态（作者在 §6 把多模态列为未来工作），对象存储的元数据开销与按需拉取延迟是否仍划算，没有证据。
5. **质量等价只由一到两个指标支撑**。"不牺牲质量"的依据是 Coral 的 agreement correctness 与 Tau2 的 task reward；没有做下游微调效果的端到端验证，而合成数据的真正目标是训练收益，不是与参考实现的指标一致性。
6. **规模上界离宣称有距离**。论文多处写 "tens of thousands of concurrent workflows"，实测并发是 12,400 与 14k，且都在 Meta 内部的 SLURM + Ray + A100/H100 集群；更大队列长度下分布式队列与 `_sink` 聚合是否仍是瓶颈未被测。

## 关联脉络

- [[AI-Agent-Systems]]：该页把 agent 基础设施拆成控制流、工具网关、推理调度、有状态沙箱等层。Matrix 对应"控制流层"的一种激进解法——把编排器彻底去掉，用消息与队列代替中心状态机，与该页记录的"把编排责任下移到运行时"趋势同向。
- [[LLM-Serving]] 与实体页 [[vLLM]]、[[SGLang]]：Matrix 不自己推理，而是把这些引擎当可独立扩缩的服务，通过 gRPC 与本地副本缓存访问。文中把 row-level scheduling 类比 continuous batching，说明它借用了推理调度已被验证的思想，只是把调度对象从 token/请求换成了整条工作流。
- [[Kubernetes]]：原文把 Kubernetes Jobs、Airflow、分布式任务队列列为"起多实例 + 外部编排"这条旧路径的代表，Matrix 的定位就是替代这类外部编排层，而不是在它之上再包一层。
- 同批次 [[FlashAgents-MLSys26]]：它同样针对多智能体场景的吞吐，但切入点是流式预填充的重叠加速；Matrix 的层次更靠上（编排与调度粒度），两者可以叠加——一个决定任务怎么流动，一个决定单次推理怎么重叠。
- 同批次 [[AgenticCache-MLSys26]]：它从缓存驱动的异步规划角度提速 agent 工作流；与 Matrix 的行级调度同属"用异步/缓存换掉同步等待"，但一个在任务层、一个在规划层。
