---
type: paper
title: RLinf：把 RL 工作流从宏观逻辑流变换为微观执行流
full_title: "RLinf: Flexible and Efficient Large-Scale Reinforcement Learning via Macro-to-Micro Flow Transformation"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-yu-chao.pdf]]"
source_md: "[[osdi26-yu-chao.md]]"
tags: [rl-training, execution-planning, pipelining, context-switching, profiling]
updated: 2026-11-30
---

# RLinf：把 RL 工作流从宏观逻辑流变换为微观执行流

> **原题**：RLinf: Flexible and Efficient Large-Scale Reinforcement Learning via Macro-to-Micro Flow Transformation

## 核心问题与洞察

RL 在 LLM 时代的负载由一群**异构到无法用单一执行模式覆盖**的部件组成（§2.1）：GRPO 只有 generation / inference / training 三段、单个 LLM；PPO 式 RLHF 有 actor、reference、reward、critic 四个模型并紧密交互；具身 RL 引入需 CPU 物理仿真 + GPU 3D 渲染的模拟器；Deep Research 引入检索服务，甚至形成**环形数据流**（图 1）。它们的资源画像截然不同——training 要存梯度与优化器状态故最吃显存，generation 带宽受限故 GPU 核心利用率低，模拟器利用率 **<24%** 但显存随环境数线性增长，而 generation 的利用率 **>70%**、training 执行时间只有 generation 的约 **1/3**（图 3）。

现有的两种极端都不够（§2.2）：

- **共置（collocated）**：各部件按阶段顺序独占 GPU（如 veRL 靠 CPU↔GPU 换入换出切换）。长尾直接杀死它——8 节点 × 8×H100 上跑 7B 数学 RL，未完成响应数很快降到 **<5%**，极少数长尾响应把整个 generation 阶段拖住，大量 GPU 空闲；而且**加卡会让问题更严重**，因为空转时间随之增加（图 2）。
- **解耦流水**：各部件跑在独立 GPU 上并流水化。缓解长尾，却引入显存与算力失衡：inference 与 training 必须等第一批生成出来，计算轻的部件被迫占着用不满的 GPU。

真实验证了这一点：GRPO 7B 上纯 spatial 模式比 veRL 慢 **44.3–68.6%**（§5.1.1）——因为序列长 28,672、rollout 跑在更小的 GPU 子集上，training 还要等首批生成。反之在 PPO 这类多模型工作流上 spatial 大幅领先（见下）。**没有普适最优模式**，真正需要的是更灵活的混合编排。

**核心洞察（§2.3，§3.1）**：瓶颈不在算法也不在某个 kernel，而在**系统灵活性**。作者提出 **M2Flow（macro-to-micro flow transformation）**：开发者以命令式风格、在粗粒度上只写「部件之间如何通信与同步」的**宏观逻辑流**，系统自动变换成细粒度的**微观执行流**（哪个 worker 何时、在哪跑），即把「程序语义」与「执行规划」解耦。

## 核心设计

**Worker 抽象（§3.2）。** 每个 RL 部件封装为一个 Worker，继承基类即获得 `send`/`recv` 等通信原语，且必须实现 `onload`/`offload` 以获取与释放设备资源。`WorkerGroup` 管理同一 worker 的所有进程，其函数天然异步、返回带 `wait()` 屏障的句柄，从而支持「按 query 生成、但必须聚合整组响应才能归一化」这类细粒度同步。工作流由一个不到 100 行的 runner 以 SPMD 方式启动（图 5）。

**弹性流水（§3.3，空间）。** 观察是 RL 中多数 worker 遵循 SPMD、可在不同批大小下执行（SGLang/vLLM 可一次处理单条或多条 prompt）。因此 Execution Flow Manager 用**动态数据粒度**实现流水：输出凑到配置的批大小即转发，下游可用更小批次更早启动。training worker 还受 micro-batch（前反向单位）与 global-batch（何时更新权重）双重语义约束，进一步限制可选粒度。

**自动上下文切换（§3.3，时间）。** 显存装不下的 worker 通过**数据通道的分布式设备锁 `device_lock`** 顺序共享设备：用设备前取锁（全局一致、原子变更），取锁时若资源已 offload 则自动 `onload`，完成后释放锁并 `offload`。与普通锁不同，它用数据通道的**数据依赖**定优先级——子 worker 必须等父 worker 入队数据并释放后才能取锁，避免竞争与死锁；并利用 Controller 的放置信息避免在本来不同设备的 worker 间做无谓 load/offload。

**M2Flow 执行（图 6、图 7）。** 三者组合出完整空间：纯时间调度（每个 worker 独占全部卡，适合必须用满全卡的大模型训练、共置 worker 可共享权重而不必 offload，但受长尾支配）、纯空间调度（独立卡 + 流水，掩盖长尾但造成算力/显存失衡）、**混合调度**（吃显存的部件共置共享，易长尾的部件放独立卡流水，粒度按部件单独选）。

**调度策略（§3.4）。** profiler 在不同 data parallel 规模下测每个部件的执行时间与显存，多项式外推得到 $E$ 函数，并通过通信原语 JIT 追踪数据流生成 workflow graph。scheduler 用动态规划在 **s–t cut** 上递归二分子图，对每种切分同时评估「共享同一组 GPU 的时间调度」（代价为两者之和 + off/onload）与「两个不相交设备集上的流水调度」（代价形如 $T_{critical} + \max T_{sub}\cdot M/m$，$m$ 为数据粒度），选优后递归至单节点。环在预处理阶段折叠为单节点再均分到 GPU，避免穷举划分。复杂度 $O(V^3N^2)$，固定拓扑下即 $O(N^2)$。

**重规划（§3.4）。** 每个 worker 内置运行时 profiler 记录每次调用耗时，与静态估计比对；偏差**持续超过 15%** 时 checkpoint 后重跑调度并在新计划下恢复。作者认为 reasoning RL 的响应长度漂移渐进、数千次迭代才需重调度，故开销可忽略。

**自适应通信（§3.5）。** NCCL/Gloo/MPI 都为「固定进程数的标准模式」设计，不支持 rank 弹性伸缩、同设备内高效通信，也难处理「多个大小不一缓冲组成的复合对象」。RLinf 中：协议层做**透明的连接生命周期管理**（worker 启动时把放置/IP/端口注册进全局 worker manager，连接在首次调用原语时惰性建立，终止时由连接管理器通知对端释放）；原语层按 **worker 与数据放置**自动选后端（GPU-GPU 用 NCCL、同 GPU 内用零拷贝 cudaIPC、CPU 用 Gloo），并支持任意 Python 对象作载荷——按结构感知方式抽取数据缓冲直接传输、免序列化。其上是 **data channel**：独立 channel 进程中的 FIFO 队列，支持 GPU→CPU offload 与**负载均衡**（入队项可带权重、消费者可自定义出队策略），正是它解耦了生产者控制流与数据流，使弹性流水成为可能。

实现 **20K 行 Python**（5K 核心 worker/controller/scheduler，2K 常用 worker，13K 算法支持）。Ray 负责集群管理与进程启动，但**设备分配不用 Ray**（其连续打包/跨节点优先策略过于刚性），而是按设备全局 ID 任意分配，机械臂等非加速器设备也被抽象为可调度设备。

## 关键证据

**测试床（§5.1）**：32 节点 × 8×H100-80GB，每节点 2×Xeon 8558（48 核）、2 TB 内存；机内 NVLink，机间 8×ConnectX-7（400 Gbps RoCEv2）。基线与 RLinf 统一用 SGLang 做 rollout、Megatron-LM 做训练、相同并行度。

- **GRPO / Qwen2.5 稠密模型（图 8）**：1.5B/7B/32B 分别在 64/128/256 GPU 上，batch 512、序列长 28,672。RLinf 的**时间模式**在所有规模上都超过 veRL，提速 **1.10×–1.58×**，收益来自更大的 KV cache 与中间 inference 阶段更低的同步开销（图 9）。veRL 随卡数增加扩展变差——inference 占总时间比例从 64 卡的 **15.2%** 升到 256 卡的 **19.9%**，rollout 引擎峰值显存过高又被迫缩小 KV cache，使 rollout 时间仅次线性下降。
- **PPO / Qwen2.5（图 10，16–256 GPU，序列长 12288，batch 256–1024）**：spatial 按 rollout : actor-inference : actor-training : critic-inference : critic-training = **4:1:1:1:1** 分卡。1.5B 上 spatial 比 veRL 快 **69.6% / 35.0% / 35.6%**（16/32/64 卡）、比 temporal 快 **39.8% / 19.4% / 18.6%**；7B 上比 veRL 快 **38.7–60.7%**、比 temporal 快 **19.0–44.8%**；14B 上分别为 **27.2–56.5%** 与 **17.7–25.7%**。原因：spatial 下 rollout 虽比 temporal 慢 **39.3%**，但 rollout 一结束 inference 与 training 迅速收尾；temporal 的开销集中在「Others」（切换 off/onload、参数 reshard、优势计算、阶段间同步）（图 11）。
- **MoE / Qwen3-30B-A3B（图 12–13，32/64/128 GPU，batch 1536，序列长 20480，关闭 logprob 重算从而去掉 inference 段）**：32 与 64 卡上 RLinf-Spatial（rollout:training = 1:1）比 Slime-Colocate 快 **31.2%** 与 **7.2%**；128 卡上 temporal 反超 Slime-Colocate **3.7%**，spatial 因 rollout 结束后 training 还要多跑 **80 s**、重叠不佳而落后。另一处清晰量化：temporal 因 rollout 与 training 争显存，SGLang 的 `max_running_requests` 被迫从 256 降到 **128**。
- **Agentic RL（Search-R1 式检索增强）**：单节点 8×H100、Qwen2.5-3B，RLinf 达 **67.3 requests/s**，官方实现（建于 veRL 之上）**30.4 requests/s**，即 **2.2×**。
- **具身 RL（图 14）**：ManiSkill 上训练 OpenVLA（256 并行环境、每轮 80 步），**混合模式**比 temporal 高 **52.2–69.1%**、比 spatial 高 **60.7–87.2%**（8/16/32 卡）——模拟器步时几乎不随并行度增长、瓶颈在显存，故给它独立卡并让 rollout 与 training 时间共享最划算。LIBERO 上训练 OpenVLA-OFT（512 环境、每轮 64 步），temporal 比 SimpleVLA-RL 快 **37.8% / 42.6% / 143.4%**，混合模式反而更差——LIBERO 是 CPU 密集型，把环境挤到少数 GPU 会限制 CPU 核利用（图 15）。
- **调度策略有效性（§5.2）**：时间模式端到端估计误差 **<2%**、带流水的空间模式 **<5%**（主因是响应长度波动造成流水失衡），且不足以改变可行模式排序。搜索时间从 8 卡的 **7×10⁻⁴ s** 到 1024 卡的 **5.98 s**，**4096 卡仍 <60 s**（图 16b）。噪声敏感性：可容忍 rollout 被低估约 **-29%**、training 被高估约 **+48%** 而仍保持最优吞吐（图 17）——GPU 分配离散，小幅偏差不足以移动瓶颈。
- **模型效果（§5.3）**：RLinf 训练的 Qwen 1.5B 在 AIME 24 / AIME 25 / GPQA-diamond 上均优于基线、相对基座最高提升 **20 分**；7B 在 GPQA-diamond 上最高；OpenVLA 在 ManiSkill、OpenVLA-OFT 在 LIBERO 上的成功率均优于 RL4VLA 与 SimpleVLA-RL。

## 隐含假设与批判性分析

1. **调度是「离线一次规划 + 偶发重规划」，而作者自己的数据显示同一模型在不同规模下最优模式会翻转**（GRPO 7B spatial 落后 veRL 44.3–68.6%；PPO 7B spatial 领先 38.7–60.7%；MoE 在 128 卡从 spatial 翻回 temporal）。「跑前用 profiler 定计划」因此对负载与规模高度敏感，而 15% 偏差阈值只在「计划已次优但不至灾难」时有效；论文未给多次翻转下的重规划次数与累计开销。
2. **profiler 只用 data-parallel 规模做外推，且用多项式**。§3.4 按 DP 规模测执行时间与显存再外推，但 rollout 耗时由**响应长度分布**决定而非 DP 规模，多轮 agentic 与具身任务的步数分布更不可外推；§5.2 的 <2%/<5% 误差只在 Qwen2.5 GRPO 的 4 个配置上测得。
3. **「灵活性」的收益有相当部分来自实现质量而非调度范式**。作者自承 GRPO temporal 相对 veRL 的 1.10–1.58× 主要来自更好的显存管理（更大 KV cache）与更低的阶段间同步开销；LIBERO 的 143.4% 也主要来自消除重复环境初始化与单次前向同算 action 与 log-prob。这些与 M2Flow 正交的工程改进混在同一组数字里，会高估范式本身的贡献。
4. **设备锁的正确性论证偏弱**。`device_lock` 依赖数据通道的依赖信息决定取锁优先级以避免死锁，但论文未给出环形工作流（它自己指出 embodied 与 Deep Research 存在环）下的死锁自由证明，也未讨论持锁期间崩溃的处理；§4 的容错是「任一 worker 失败即停掉整个 job 再 checkpoint 恢复」，实际放弃了角色级隔离（对比 [[RobustRL-OSDI26]]）。
5. **空间/混合模式对长序列与小 batch 不利，而这两者正是当前 RL 的主流**。§5.1.1 自己解释 spatial 在 GRPO 7B 上落后的原因：序列长 28,672 时 training 要等首批 rollout，且 rollout batch 更小使可重叠时间减少。作者没给「序列长 × batch × 卡数」的相图来说明何时用哪种模式，读者只能靠 profiler 现场跑。
6. **缺少与同期解耦/异构系统的正面比较**。基线只有 veRL、Slime、SimpleVLA-RL、Search-R1，全是同构单池的静态系统；对同样以灵活性为卖点的 [[RollArt-OSDI26]]（异构异步）、[[Weave-OSDI26]]（跨 job 共调度）、[[DynaRL-OSDI26]]（运行时迁移）均未对比，故「1.07×–2.43×」只能相对静态共置系统成立。
7. **重规划的「可忽略」结论依赖长迭代**。15% 阈值 + checkpoint + 重跑 profiler 的代价在 reasoning RL 的数千次迭代尺度下确实小，但对具身 RL（每轮 64–80 步、迭代很短）或高频漂移负载，checkpoint 与重部署可能频繁触发。论文对此没有任何量化。

## 关联脉络

- **直接基线**：veRL v0.5（共置 SOTA，其显存与同步开销被本文量化）、Slime v0.1（面向 MoE RL，不支持流水，故以 Slime 与 Slime-Colocate 两变体比较）、SimpleVLA-RL（具身侧建于 veRL 之上）、官方 Search-R1 实现。
- **同批 OSDI 2026 RL 系统**：[[DynaRL-OSDI26]]（直接建立在 RLinf 之上，把 RLinf 的「静态规划的灵活性」推进为**运行时**的部件级动态迁移；两篇共享同一团队与 128×H100 测试床，构成「规划期灵活 → 运行期灵活」的演进链）、[[Weave-OSDI26]]（把灵活性放到集群级多租户，跨 job 编织阶段）、[[RollArt-OSDI26]]（硬件亲和 + 轨迹级异步，走解耦路线）、[[Seer-OSDI26]]（rollout 内部的长尾治理）、[[RobustRL-OSDI26]]（角色级容错，恰好补上 RLinf 目前「一崩全停」的短板）。
- **复用组件与相邻系统**：Ray、[[SGLang]] / [[vLLM]]（rollout 引擎）、[[NCCL]]（GPU-GPU 后端）、Megatron/FSDP、[[Kubernetes]]（多租户资源边界）、[[LLM-RL-Training]]、[[Model-Parallelism]]、[[Disaggregated-Serving]]（spatial 模式可视为把 PD 分离推广到整个 RL 数据流）、[[Compute-IO-Overlap]]。
- **定位**：RLinf 的代表性主张是「**灵活性即效率**」，并把 RL 系统设计推向「编译器式」范式——用户写逻辑流、系统做执行规划（作者称之为「AI 负载的操作系统」的雏形）。它同时是开源基础设施（GitHub 公开），这使得后续工作（如 DynaRL）能在其上叠加运行时能力，形成 OSDI 2026 这一批 RL 系统论文里少见的**连续演进谱系**。
