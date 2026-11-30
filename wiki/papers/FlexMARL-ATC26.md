---
type: paper
title: FlexMARL：面向大规模大模型多智能体强化学习的图驱动协同设计框架
full_title: "FlexMARL: Graph-Driven Rollout-Training Co-Design for LLM-Based Multi-Agent Reinforcement Learning"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857118.pdf]]"
source_md: "[[3828523.3857118.md]]"
tags: [multi-agent-rl, llm-post-training, disaggregated-rl, execution-graph, resource-scheduling]
updated: 2026-11-29
---

# FlexMARL：面向大规模大模型多智能体强化学习的图驱动协同设计框架

> **原题**：FlexMARL: Graph-Driven Rollout-Training Co-Design for LLM-Based Multi-Agent Reinforcement Learning

## 核心问题与洞察

尽管大模型多智能体强化学习（LLM-based MARL）在复杂推理、代码生成和电商协作等长程任务上展现出显著潜力，但支撑大规模 MARL 训练的底层基础设施仍严重滞后。主流 RL 训练框架（如 `OpenRLHF`、`veRL`、`AReaL`）仅面向单智能体单模型设计；而现有的专用 MARL 框架（如 `MARTI`）本质上仍是单智能体 RL 基础设施的增量式拼装，缺乏针对 MARL 特性的端到端优化与单 Agent 跨节点部署能力，模型规模往往受限于 3B 参数与少数节点（§1, §2.4）。

通过对真实电商多智能体商家助手（Merchant Assistant）负载的系统剖析，作者定位出制约大规模 MARL 训练效率的三大特有瓶颈（§1, §2.2, 图 1）：

1. **拓扑诱导的 Rollout 负载倾斜（Topology-Induced Rollout Skew）**：不同角色 Agent 在交互图中的度分布极不均衡。处于关键路径上的核心 Agent 被高频反复调用，承担了超过 **76%** 的总 Rollout 请求，而辅助 Agent 处理请求不足 **24%**（图 1(a)），导致核心 Agent 持续排队拥塞、非核心实例闲置。
2. **关键路径同步屏障（Critical Path Synchronization Barriers）**：多智能体交互轨迹放大了长尾延迟——大多数请求在短时间内完成，但最慢 Query 响应耗时可达近 **170 s**（图 1(b)）。在传统的 batch 级同步范式下，策略训练必须等待图中最长依赖路径（关键路径）全部完工，产生严重流水线气泡。
3. **动态训练需求与资源低效（Dynamic Training Demand）**：并非所有 Agent 在每个训练步都能收集到足够样本，训练阶段仅稀疏激活部分子图。静态资源分配使未激活 Agent 长期锁定算力与显存，实测策略训练阶段平均硬件利用率仅 **18.8%**（§2.2）。

**核心洞察**：上述三大挑战并非孤立问题，而是共同根源于 MARL 的**图结构本质（graph-structured nature）**（§1, §2.3）。MARL 的基本执行单元既不是孤立请求，也不是孤立 Agent，而是由 Agent 调用（顶点）及其数据依赖（边）组成的**多智能体执行图（Multi-Agent Execution Graph, MEG）**。将 MEG 显式物化为系统中心化的中间表示（MEG Store），即可打通 Rollout、编排与训练三层，实现图驱动的端到端协同优化（表 1）。

---

## 核心设计

FlexMARL 采用由 **MEG Store**、**Rollout Engine**、**Joint Orchestrator** 与 **Training Engine** 组成的四组件协同架构（§3, 图 2），底层构建于 `vLLM v0.9.1`、`DeepSpeed v0.16.9`（ZeRO-3）与开源分布式运行时 `openYuanrong`，并部署于 48 节点 Ascend NPU（每节点 16×64 GB，HCCS 互联）生产集群（§8）。

### 1. MEG Store：双视图执行图与去中心化多表物化（§4, 图 3）

- **有向依赖图抽象与双视图（§4.1）**：将工作流建模为有向图 $\text{MEG} = (\mathcal{N}, \mathcal{E})$，顶点 $n \in \mathcal{N}$ 代表绑定策略版本 $V_n$、输入提示 $I_n$、输出响应 $O_n$ 与奖励 $R_n$ 的单次 Agent 调用，有向边 $e_{n,m} \in \mathcal{E}$ 刻画上下游数据依赖。MEG 在同一顶点集上提供两个执行视图：**Rollout 视图**按拓扑序执行，边强制数据就绪关系并显露度倾斜与关键路径；**Training 视图**按 Agent ID 与策略版本对已完成顶点分组，解除边依赖以支持各 Agent 独立策略优化，直接暴露稀疏激活子图。
- **去中心化多表与类型感知混合存储（§4.2, 图 3）**：MEG Store 作为逻辑数据枢纽而非单点中心服务，按顶点粒度分散维护多张数据表。每行包含三类列：**元信息列**（`agent_id` $n$、策略版本 $V_n$、`next_agent_id` $m$、全局唯一 `sample_id = {input_id}_{trajectory_id}` 及处理标志位）、**数据列**（用户自定义字段 $I_n, O_n, R_n$）以及配对的布尔**状态列**（标记字段是否完整生成）。其中 `int`/`float`/`bool` 等轻量字段**按值存储**于表内以加速条件检索；`string`/`list`/`tensor` 等复杂对象**按引用存储**（表内仅记录位置 key），按需直读。

### 2. Rollout Engine：依赖并行采样与分层负载均衡（§5, 图 4）

- **依赖并行采样（Dependency Parallel Sampling，§5.1）**：打破传统轨迹级串行阻塞模型。只要某个请求在 MEG Store 状态列标记的上游依赖全部就绪，Rollout Engine 便立即将其派发至下游 Agent 推理实例；上游完成生成并回写 $O_n$ 与状态后，通过 `next_agent_id` 触发下游。不同 Query 之间（inter-query）以及同一 Query 的多条候选轨迹分支之间（intra-query）均可全面并发推进。
- **分层负载均衡（Hierarchical Load Balancing，§5.2, 图 4）**：
  - **Agent 内均衡（Intra-Agent）**：针对单 Agent 的多推理实例，利用基于请求队列长度的小根堆（min-heap）贪心分发至负载最低实例，并内置完成清理、超时取消与未完成请求重入队机制。
  - **Agent 间均衡（Inter-Agent）**：周期性轮询所有 Agent 的请求队列长度，当最大与最小队列长度差超过阈值 $\Delta$（默认 $\Delta = 5$）时，将富余实例从低负载 Agent 迁移至高负载 Agent（迁移数等于队列差，同时强制每个 Agent 至少保留 1 个活跃实例以保障活性并抑制抖动）。借助 `Set/Get` API 通过 D2D 传输快速覆盖权重后，实例从原 Agent 解绑并重注册至目标 Agent。

### 3. Joint Orchestrator：分离式架构与 Agent 级异步流水线（§6）

- **分离式资源池**：针对 Rollout 偏访存受限、Training 偏计算受限的异构特征，将两阶段部署在物理隔离的独立资源池，避免共置（colocated）架构的资源争用以及因等待长尾关键路径而无法切换至训练状态的阻塞。
- **Agent 级异步流水线与版本一致性**：在 Agent 粒度切分全局 batch。一旦 MEG Store 中某个 Agent 累积的已完成顶点达到 micro batch size（默认 16），Joint Orchestrator 立即派发该微批启动梯度计算，使其与仍在进行的 Rollout 重叠。针对 MARL 中策略陈旧性（policy staleness）会沿依赖路径逐跳放大的痛点，系统将**梯度计算与参数更新解耦**：在全局 batch（默认 64）所有微批梯度计算期间，策略权重保持冻结，不产生中间版本（形成隐式冻结窗口），确保同一轮 Rollout 内跨 Agent 交互的策略版本严格一致；全 batch 完成后再统一聚合缓存梯度更新参数、递增 MEG Store 版本号，并经高带宽 D2D 同步至推理实例。

### 4. Training Engine：以 Agent 为中心的按需调度与状态交换（§7, 图 5）

- **「挂起即销毁（Suspend-to-Destroy）」资源分配（§7.1）**：为每个 Agent 封装独立进程组（process group），采用 gang-scheduling 统一管理生命周期。当某 Agent 在 Training 视图累积足够样本时动态拉起其进程组；一旦当前微批计算完成或暂无新样本，系统直接终止进程并立刻释放全部算力与 HBM 回集群池（而非仅保留上下文挂起），待新样本到达再重建恢复，使算力紧贴稀疏激活子图。
- **训练状态换入换出与局部性优化（§7.2, 图 5）**：进程组销毁前通过 `Set` API 将模型权重与优化器状态作为异构对象异步卸载（D2H）至主机内存；恢复时优先调度回原物理节点（locality-aware deployment），再通过 `Get` API 拉回设备显存（H2D）。对于高频激活的热点 Agent，策略倾向于将训练状态常驻 HBM 并限制单卡托管 Agent 数量上限，在换入换出开销与显存利用率之间取得平衡。

### 5. 位置无关通信原语与大规模部署经验（§8）

- **位置无关 `Set/Get` API（§8.1）**：每节点常驻 daemon 维护异构对象的 KV 元数据（物理地址、内存偏移与节点标识），向上暴露统一的逻辑 `Set/Get` 接口，底层自动适配节点内 D2D（HCCS/NVLink）、本地 D2H/H2D 以及跨节点 RDMA 零拷贝 + 远端 RH2D 迁移。
- **三项关键生产经验（§8.2）**：① 针对 NPU 驱动栈缺少稳定设备 UUID 导致零拷贝失效的问题，通过强进程确定性与内部 PID 到逻辑 rank 的显式映射绕开驱动依赖；② 针对逐参数同步时调度与 kernel 启动占 **99% 以上**耗时的问题，将全部参数聚合成连续内存缓冲区，把同步开销从 $O(\text{Num\_of\_Parameters})$ 降至 $O(1)$，实现 **200×** 同步加速；③ 将 Ray/调度器的 placement group 从集群级 `"PACK"` 改为单节点独立 `"STRICT_PACK"`，消除逻辑 bundle 与物理卡号错配导致的跨节点意外通信风险。

---

## 关键证据

作者在 2 个公开基准（`GSM8K`、`ToolBench`）与 2 个电商生产多智能体数据集（`Merchant Assistant (MA)`、`Category Assistant (CA)`）上，采用 `Qwen2.5-14B` 与 `Qwen2.5-32B` 底座模型和 `GRPO` 算法展开系统评估（§9.1），对比共置单 Agent 扩展基线 `MAS-RL`、分离式同步基线 `DistRL` 与 SOTA MARL 框架 `MARTI`：

- **端到端性能大幅领先（RQ1, §9.2, 表 2, 图 6）**：
  - 相比 `MAS-RL`，FlexMARL 在 GSM8K、ToolBench、MA、CA 上分别获得 **4.5×、6.7×、7.3×、5.6×** 端到端加速（MA 单步耗时从 914.4 s 压低至 126.1 s），token 生成吞吐分别提升 **5.5×、8.3×、7.6×、3.1×**（ToolBench 达 1579.4 tps）。
  - 相比分离式同步框架 `DistRL`（端到端速度仅为 FlexMARL 的 42%–67%），MA 上的策略优化耗时从 155.9 s 锐减至 **10.2 s**（图 6）；相比 `MARTI`，四个数据集平均端到端加速 **1.4×**、吞吐提升 **1.3×**。
- **Rollout 倾斜缓解（RQ2, §9.3, 图 7–8）**：在 MA 数据集核心 Agent B 上，FlexMARL 在 **90 s** 内消化全部积压请求，较 `DistRL`（约 244 s）与 `MARTI`（约 159 s）分别提速 **2.7×** 与 **1.8×**。
- **硬件利用率显著提升（RQ3, §9.4, 图 9）**：在 CA 数据集上，`MAS-RL` 与 `MARTI` 的 NPU AI Core 平均利用率仅 **3.6%** 与 **12.3%**，FlexMARL 分别实现 **5.6×** 与 **1.6×** 相对提升；即便对比已采用分离式架构的 `DistRL`，在 MA 与 CA 上仍获得近 **2×** 利用率提升。
- **模块消融与精度无损（RQ4, §9.5, 表 3–4）**：
  - 消融表 3 显示：移除负载均衡（`w/o balancing`）使吞吐下降 **19.8%–25.5%**；移除 Agent 级异步流水线（`w/o async`）使 MA 端到端耗时从 126.1 s 翻倍至 256.2 s（2.0×）、CA 从 78.8 s 增至 124.1 s（1.6×）；移除按需资源分配（`w/o allocation`）使 MA 吞吐从 910.2 tps 降至 784.7 tps。
  - 表 4 验证隐式冻结窗口保持了收敛一致性：MA 与 CA 上 FlexMARL 任务准确率分别达 **90.1%** 与 **90.6%**，与同步 MARL（90.3% / 90.4%）基本持平，较 SFT-only（86.3% / 86.4%）提升约 4 个百分点。
- **轻量控制面开销与大规模异构扩展（RQ5–RQ6, §9.6–§9.7, 图 10, 表 5–6）**：
  - 最大评估模型的状态换入换出总延迟仅 **11 s**，可完全隐藏在 Rollout 延迟中（图 10）；负载监控耗时 **380–610 μs**，1,000 Agent 规模扩缩决策仅 **50–100 μs**；扩展至 **8,192 个 Agent** 并发访问 MEG Store 时，节点内与跨节点平均延迟分别为 **6.7 ms** 和 **25.0 ms**（表 5）。
  - 表 6 验证了 `5×32B`（160.3 s, 265.9 tps）、`3×32B + 7×14B` 异构混合（132.5 s, 334.8 tps）与 `15×14B`（41.9 s, 754.2 tps）大规模集群训练能力，突破了既往 MARL 系统受限于单节点容量的规模瓶颈。

---

## 隐含假设与批判性分析

1. **高异构长程下的策略陈旧性与隐式冻结窗口约束**：Joint Orchestrator 依赖「全局 batch 内权重冻结、batch 末统一更新」来避免多 Agent 版本错配（§6）。当全局 batch 较大且某些超长关键路径拖慢一个 step 的收尾时，已算完梯度的进程或空余缓存仍需等待全 batch 聚合才能推进版本号；同时，文中主要围绕无参数共享的独立策略 `GRPO` 验证，若扩展至跨 Agent 共享主干（如 LoRA 共享底座）或带 Critic 网络的 Actor-Critic 算法，进程组隔离与同步协议需额外调整。
2. **「挂起即销毁」在极端高切换频率场景下的冷启动与内存压力**：`Training Engine` 通过销毁进程释放 HBM 并以 H2D/RDMA 换入状态（§7.1–§7.2），在 32B 模型上总换入换出开销约 11 s（§9.6）。当大量 Agent 的微批到达时间高度交错、且主机内存或 PCIe/RDMA 带宽成为瓶颈时，频繁重建 `DeepSpeed ZeRO-3` 进程组（含通信域初始化）与状态迁移可能挤压有效计算时间；尽管作者提出对热点 Agent 常驻与限制单卡托管数来缓解，但缺乏跨 Agent 显存常驻率动态淘汰策略（如 LRU/LFU 预测）的定量分析。
3. **固定队列差阈值 $\Delta$ 的扩缩容灵敏度**：Rollout 间负载均衡以静态队列长度差 $\Delta = 5$ 作为迁移判据并等额迁移实例（§5.2, §9.1），未显式区分不同 Agent 单次推理的生成长度（output token length）差异。若轻量化路由 Agent 队列长但单请求极短，而推理型 Agent 队列短但单请求生成 8,192 tokens，单纯依赖请求数差值可能触发次优迁移或频繁权重 D2D 拷贝。
4. **生产数据集透明度与硬件可比性**：论文最核心的端到端对比（表 2、图 6–9）基于保密的工业数据集 `MA` 与 `CA`（§9.1），且硬件平台为 48 节点 Ascend NPU 集群（§8），资源利用率亦使用相对 AI Core 活跃度比较（§9.1），外部研究者难以直接复现工业负载与跨平台（如 H100/NVLink）绝对数值对比。

---

## 关联脉络

- **LLM 强化学习与异步后训练基础设施**：FlexMARL 将单智能体异步分离式 RL 系统（如 `OpenRLHF`、`veRL`、`AReaL`、`StreamRL`、`AsyncFlow`、`Rollpacker`）的思路推广至多智能体图结构场景；与专注单 Agent 算法稳定性的 `Dr. MAS` 以及先驱 MARL 框架 `MARTI`、`MARFT`、`Stronger-MAS` 相比，FlexMARL 补齐了图感知的 Rollout—Training 全栈系统协同。详情见 [[LLM-RL-Infrastructure]] 与 [[Disaggregated-RL]]。
- **多智能体执行图与有向无环调度**：[[Multi-Agent-Execution-Graph]] 将传统静态序列轨迹升级为带版本与依赖关系的双视图 DAG/图存储（MEG Store），在概念上呼应了 [[AgentMesh-ATC26]] 在推理阶段打破「停—等」数据流屏障的思路——`AgentMesh` 加速在线推理数据流，而 FlexMARL 面向离线/在线强化学习后训练的 Rollout 与梯度协同调度。
- **推理—训练协同原语**：依托 [[vLLM]] 与 `DeepSpeed` 底座，并通过类似 [[KV-Cache]] / 异构对象服务的统一 `Set/Get` 原语打通 D2D 弹性扩缩与 D2H/H2D/RDMA 状态换页，体现出大规模 [[AI-Agent-Systems]] 基础设施向细粒度状态解耦演进的趋势。
