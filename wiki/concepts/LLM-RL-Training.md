---
type: concept
title: 大模型强化学习训练系统
aliases: ["LLM RL Training", "RLHF Infrastructure", "Disaggregated RL"]
tags: [llm-rl, disaggregated-rl, kv-cache, multi-agent-rl, sandbox, distributed-training, rollout-scheduling, fault-tolerance]
updated: 2026-11-30
---

# 大模型强化学习训练系统 (LLM-RL-Training)

大模型强化学习训练系统（LLM RL Training Infrastructure）旨在高效支撑大语言模型在后训练阶段（如 `GRPO`、`Tree-GRPO`、RLVR 与多智能体强化学习）的“**生成采样（Rollout）—环境交互—策略评估与更新（Training）**”闭环。与传统纯前向推理或同构预训练不同，它同时耦合了访存受限的自回归生成、有状态外部工具/沙箱执行以及计算受限的分布式反向传播，呈现出显著的跨阶段异构性、长尾依赖与结构化复用特征。

ATC 2026 的三篇工作分别从训练侧复用、编排侧协同与沙箱侧扇出切入；OSDI 2026 又在半年内密集出现六篇同主题系统，把问题从「阶段内怎么算得快」推进到「整条流水线该怎么摆」。它们分为两派：**训练/rollout 解耦 + 弹性调度**（[[RollArt-OSDI26]]、[[Weave-OSDI26]]、[[DynaRL-OSDI26]]、[[RobustRL-OSDI26]]）与**单体内流水线变换**（[[RLinf-OSDI26]]、[[Seer-OSDI26]]）。两派的共识与分歧是本页的主线。

## 问题空间：从三层瓶颈到流水线结构

结合 ATC 2026 的三篇代表性工作，LLM RL 全链路的瓶颈分布在**训练侧冗余计算**、**编排侧异构倾斜与陈旧性**、**环境侧沙箱扇出与回滚**三个层面；OSDI 2026 补上了更高一层的第四个瓶颈。

1. **共享前缀的训练期计算冗余与分布式冲突（[[PrefixFlow-ATC26]]）**
   - 在 `GRPO` 等组采样范式中，单提示词 $P$ 采样 $N$ 条轨迹 $[P \| S^{(1)}], \dots, [P \| S^{(N)}]$。在长上下文 RAG（前缀占比 80.4%–87.6%）、视频 RLVR（85.9%–98.0%）及图表 QA（75.8%–83.3%）等前缀主导负载中，样本独立训练导致前缀正/反向被重复执行 $N$ 次。
   - 既有方案（`Prefix Grouper`、`DualKV`、`AREAL-DTA`）把前缀与整组后缀耦合进单图或单 kernel，导致前缀激活锁死 HBM、CP 密度失衡、PP 1F1B 气泡与单次大组调用互斥。
2. **多智能体拓扑倾斜、关键路径屏障与资源空转（[[FlexMARL-ATC26]]）**
   - 对电商生产负载（`Merchant Assistant`）的剖析揭示：**Rollout 负载倾斜**（核心 Agent 承担超 76% 请求）、**关键路径长尾**（最慢 Query 近 170 s）、**训练期稀疏激活**（平均硬件利用率仅 18.8%）。
3. **有状态 Rollout 扇出与回滚阻塞关键路径（[[DeltaBox-ATC26]]）**
   - 代码修复等任务通过 `rm`、`pip install`、`sed` 修改持久态，并依赖进程内存上下文（FD、`mmap`、导入缓存）。传统冷启动式检查点/恢复（`E2B` 1072.0/424.7 ms；`CubeSandbox` 839.8/643.9 ms；日志重放 14,221 ms）位于树形扇出或回溯的关键路径上，把同步训练 GPU 利用率压到 47%–67%，并把异步陈旧度 $S$ 抬到 1.58–2.71。
4. **流水线结构本身的代价：同步屏障、长尾与容错粒度（OSDI 2026）**
   - **rollout 是绝对主项**：独占迭代时间 **63–87%**（[[Seer-OSDI26]] 表 1）；Qwen3-8B/32K 的 SWE-bench 迭代中生成占 **54%**、训练 23%、环境初始化 15%（[[RollArt-OSDI26]] 图 3）。
   - **同步屏障让两个池子轮流空转**：朴素解耦（Solo-D）的供给成本为 **USD 0.94k/h**，反而高于单体共置 `veRL` 的 **USD 0.71k/h**（[[Weave-OSDI26]] §6.4）。阶段时长还高度时变：1.5B 数学 RL 最长 decode **259.51 s**，而 95% 的 query 在 150 s 内完成；活跃 query 不足 **30%** 时几乎所有 64 个引擎仍在跑，可浪费最多 **60%** 算力（[[DynaRL-OSDI26]] §2.2）。
   - **容错粒度错配**：8,192 GPU 作业的恢复栈需 **6.47 分钟/次**，框架初始化 4.45 分钟（checkpoint 35.1%、NCCL 24.5%、冷预热 40.4%），折算到 64K/128K GPU 即 **16.47%/31.79%** 的有效吞吐损失（[[TrainMover-OSDI26]] 表 1）；而 RL 单步可达分钟到小时级，整任务重启等于丢掉整轮 rollout（[[RobustRL-OSDI26]]）。

## 核心机制与系统分层分类

ATC 2026 的三篇工作分别针对沙箱、编排与训练内存三个垂直层次提出以“细粒度状态解耦”为核心的原语；OSDI 2026 则在第四个层次上重新组织整条流水线。

### 1. 环境与沙箱层：增量状态抽象与批量扇出（[[DeltaBox-ATC26]]）
- **DeltaState 增量抽象**：相邻检查点间内存增量均值仅 12.2%、文件系统增量约 0.005%，据此对 `(filesystem, process)` 二元组做原子耦合管理。
- **`DeltaFS` 与块级 CoW**：`hotswitch` `ioctl` 原地切换 `overlayfs` 层栈（0.19 ms、$O(1)$ 且不破坏已打开 FD），配合惰性重绑定与 XFS `reflink` 消除 copy-up 写放大。
- **`DeltaCR` 与 `fork_n`**：在 LLM 推理等待下异步隐藏 `SIGSTOP` `fork`（1.86 ms）与 `soft-dirty` CRIU 增量转储（`lazy-pages` 兜底 9.29 ms），并用网络代理守护进程隔离连接池。`fork_n` 单次批量派生 $N$ 个子进程：$N \le 64$ 时较 `CubeSandbox`/`E2B` 提速 **10.4–24.7 倍**，同步 RL GPU 利用率 **95–97%**，异步（$N=64$）陈旧度 **0.81**。

### 2. 编排与资源调度层：分离式资源池与图驱动协同（[[FlexMARL-ATC26]]）
- **物理分离式架构**：把偏访存的 Rollout 与偏计算的 Training 解耦到独立资源池。
- **双视图多智能体执行图（MEG Store）**：在同一顶点集上提供 **Rollout 视图**（依赖并行采样，小根堆均衡 + D2D 迁移）与 **Training 视图**（按 Agent ID 与策略版本分组，暴露稀疏激活子图）。
- **Agent 级异步流水线与版本一致性**：某 Agent 累积到微批（默认 16）即启动梯度并重叠 Rollout，但微批梯度与全局 batch（默认 64）更新解耦，形成“隐式冻结窗口”防跨跳陈旧。配合「挂起即销毁」与位置无关 `Set/Get`（32B 模型换入换出约 11 s 隐藏于 Rollout，连续缓冲聚合同步加速 **200×**），在 `Merchant Assistant` 上较 `MAS-RL` 提速 **4.5–7.3×**，相对 `DistRL` 把策略优化从 155.9 s 降到 **10.2 s**，准确率与同步 MARL 持平。

### 3. 计算与训练内存层：调度级训练时 KV 缓存（[[PrefixFlow-ATC26]]）
- **三阶段解耦与前缀梯度叠加**：因果掩码下，前缀与后缀的耦合边界恰好是前向 $K_1,V_1$ 与反向 $gK_1,gV_1$，且固定前缀轨迹时前缀反向对伴随量线性（Prop. 3.1）。据此把组训练重排为 **Phase A（1 次前缀前向）→ Phase B（$N$ 组后继微批并累加 $gK_1/gV_1$）→ Phase C（1 次延迟前缀反向）**。
- **语义休眠激活卸载**：Phase B 期间用 `saved_tensor_hooks` 把非 KV 前缀张量 $\mathcal{A}_1$ 异步卸载至约 1.5 倍 Phase-A 激活的 pinned host 池，释放 HBM **20.3%–59.1%**，并把容量再投资于更长序列（$N=2$ 上限提升 **1.657 倍**至 29,696 tokens）。
- **并行协同规则**：TP/EP 复用本地分片；CP 对前后缀分别均衡并层间异步预取（$CP=16$ 暴露通信 43.77→13.66 s）；PP 逐 stage 局部切换（省约 8.2–9.2 s）；MoE 用 **Rollout Routing Replay** 锁死前缀 top-$k$ 路由（dropless 下梯度等价，差异 $<1.5 \times 10^{-4}$）。在 `verl` 闭环 MuSiQue（$N=16$、前缀约 95%）上 actor 更新 **6.1×**、端到端 **1.90×**。

### 4. 流水线结构层：解耦弹性调度 vs 单体执行流变换（OSDI 2026）

两派共享「rollout 是主战场、长尾是敌人」的判断，分歧在**是否保留严格同步**与**解耦做到哪一级**。解耦派用「跨 job / 跨阶段的时间复用」填气泡，单体派用「规划期或 chunk 级的执行流变换」缩气泡。

| 论文 | 结构选择 | 关键机制与代表数字 | 一致性与抢占 | 主要代价 |
|---|---|---|---|---|
| [[Seer-OSDI26]] | 单体共置、严格同步 | chunk 重调度 + 全局 KV 池 + 探针 LFS + 分组投机解码；吞吐 **+44–104%**、长尾 **−72–94%** | 严格 on-policy，100 迭代奖励与 `veRL` 重合；用 KV 迁移消除重 prefill | 押注组内长度强相关 |
| [[Weave-OSDI26]] | 解耦 + 多租户共执行组 | 未饱和组轮转最优（定理 1）+ 80% 迁尾 + warm start **71.5×** + scatter/broadcast **7.87–8.33×** | 保守准入，100% SLO；抢占 = 迁尾 | 只对同步 RL 有效 |
| [[RollArt-OSDI26]] | 解耦到子阶段 + 异构硬件 | `hw_mapping` 按 domain 绑 H800/H20 + 轨迹级异步 α=1 + serverless 奖励（6%→88%）+ Mooncake 分桶权重（隐藏 67–78%）；time-to-score **2.05×** | 有界陈旧 + 主动中止 + 换权重后 KV 重算 | 亲和靠人工标注；62% 迭代 GPU 空闲在阻塞凑批 |
| [[DynaRL-OSDI26]] | 单 job 内同构单池 | 动态超图 + 过度供给检测（θ=80%）+ 三档迁移（p2p 约 1 s）；**1.27–1.98×** | 只在 interruptible 点迁移，create-before-destroy | 异构解耦下调度空间归零 |
| [[RLinf-OSDI26]] | 单体，规划期选时间/空间/混合 | M2Flow + `s-t cut` + `device_lock`；GRPO **1.10–1.58×**、PPO 空间 **+38.7–60.7%** | 同 job 同步；一崩全停 | 最优模式随规模翻转 |
| [[RobustRL-OSDI26]] | 解耦 + 角色化容错 | 角色—阶段检测 + UCX P2P relay（470 GB 约 6 s）+ rollout 热备；**+8.4–17.4%** | semi-sync 批内 50% 切训练 / 每步 checkpoint（3 s） | 要求同构同机房；故障频率远超真实 |

## 跨论文对比：共识、演进与设计张力

| 维度 | [[PrefixFlow-ATC26]] | [[FlexMARL-ATC26]] | [[DeltaBox-ATC26]] |
|---|---|---|---|
| **核心抽象** | 调度级训练时 KV 边界（Phase A–B–C） | 双视图多智能体执行图（MEG Store） | 增量耦合状态抽象（DeltaState） |
| **主导优化层** | 训练侧 Actor 正/反向与 HBM 生命周期 | 集群编排、Rollout 推理调度与稀疏训练 | 沙箱 OS 内核与进程控制 |
| **适用负载** | 前缀主导推理与 RAG（75%–99%） | 有依赖图与长尾的 MARL | 高频环境交互与树形扇出 |
| **资源解耦粒度** | 热 KV/gKV vs. 休眠非 KV 激活 $\mathcal{A}_1$ | 物理分离 Rollout/Training 池与按需进程组 | 只读基础层/模板池 vs. 私有 `overlay` |
| **一致性与精度守卫** | 实数域精确等价；Rollout Routing Replay | 全局 batch 内隐式冻结窗口防跨跳错配 | 静默点单线程耦合提交；$S=0.81$ |
| **代表性收益** | actor 更新 **6.1×**，端到端 **1.90×** | 较 `MAS-RL` **4.5–7.3×**；优化耗时 155.9→10.2 s | 扇出 **10.4–24.7×**；GPU 利用率 **95–97%** |

### ATC 2026 的共识与演进脉络
1. **打破“独立样本黑盒”，转向结构化依赖调度**：[[PrefixFlow-ATC26]] 显式剥离组内共同前缀与后缀，[[FlexMARL-ATC26]] 把隐含工作流拓扑物化为双视图图存储，[[DeltaBox-ATC26]] 把探索轨迹视为共享祖先状态的增量分支树。
2. **异步掩蔽与严格一致性边界并行**：三者都避免无约束异步——[[PrefixFlow-ATC26]] 用数学等价拆解与路由重放保障轨迹不漂移；[[FlexMARL-ATC26]] 在允许微批级重叠的同时锁定全局 batch 版本窗口；[[DeltaBox-ATC26]] 把重型 CRIU 转储藏进推理等待，并用快速扇出压低陈旧度。

### OSDI 2026 的共识与分歧

**共识一：rollout 是第一瓶颈，长尾要「提前识别 + 在途迁移」。** [[Seer-OSDI26]] 用探针提前筛出长组，[[RollArt-OSDI26]] 用组结构冗余启动并主动终止，[[Weave-OSDI26]] 在 80% 完成时收敛 straggler，[[DynaRL-OSDI26]] 按工具调用数排序。这与 [[FlexMARL-ATC26]] 的小根堆均衡同源，只是粒度不同。

**共识二：「有界陈旧」取代「同步 vs 异步」的二分。** [[RollArt-OSDI26]] 的 α=1、[[RobustRL-OSDI26]] 的 semi-sync 都落在两端之间；[[Weave-OSDI26]] 给出反面证据：完全异步（AReaL/AsyncFlow）在其集群里**根本没有气泡可抢**。OSDI 2026 没有推翻 on-policy，而是把「异步」重定义为「有界陈旧 + 可度量的一致性预算」。

**共识三：解耦的通信税不是带宽，而是「同一份权重被传了几次」。** [[Weave-OSDI26]] 把平坦 AllGather 改成「跨集群恰好一份 + 集群内扩散」；[[RollArt-OSDI26]] 跨集群只单向写一次、拉取走集群内链路，把暴露开销从 38.6–157.0 s 压到最多 **9.6 s**；[[RobustRL-OSDI26]] 用已更新 rollout 做 relay。**重复份数**才是主导项。

**分歧一：解耦粒度。** [[RollArt-OSDI26]] 细到 prefill/decode 子阶段并绑微架构，[[Weave-OSDI26]] 只到 job 阶段级，[[DynaRL-OSDI26]] 要在运行期迁卡，[[RLinf-OSDI26]] 在规划期一次决定。最硬的冲突是 [[DynaRL-OSDI26]] 的「同构单池」与 [[RollArt-OSDI26]]/[[Weave-OSDI26]] 的「异构双池」互斥：前者无法在 H20 与 H800 之间迁卡，后者的 job 钉在固定节点、没有可回收的同构松弛。

**分歧二：抢占是故障还是原语？** 在 `vLLM` 里 preemption 是必须消除的失败（[[Seer-OSDI26]] 单次迭代记录 **13,686 次**并靠 KV 池消除重算）；在 [[RollArt-OSDI26]] 里是中止陈旧轨迹；在 [[Weave-OSDI26]] 里是腾 GPU 的迁尾；在 [[DynaRL-OSDI26]] 里被限制在 `interruptible` 点；在 [[RobustRL-OSDI26]] 里则是「杀一条 rollout 当 trainer 热备」。**它从故障变成原语，代价归属却完全不同**：KV 重算、轨迹浪费、迁移开销、推理并发下降。

**分歧三：容错粒度。** [[RobustRL-OSDI26]] 与 [[Weave-OSDI26]] 主张「只动受影响的部分」，[[RLinf-OSDI26]] 仍「一崩全停」，[[DynaRL-OSDI26]] 靠心跳重启单 worker。只有 [[RobustRL-OSDI26]] 正面处理了 NCCL 成员静态的硬约束，但它要求同构同机房，与 [[RollArt-OSDI26]] 的异构池冲突（§9 自认）。

**分歧四：「单体 vs 解耦」是工作流形状的函数。** [[RLinf-OSDI26]] 用同一个 7B 模型证明空间模式在 GRPO 上落后 **44.3–68.6%**、在 PPO 上领先 **38.7–60.7%**：部件/模型多时单体更优，rollout 重、多租户、硬件异构时解耦更优。这与 [[PrefixFlow-ATC26]] 「收益只在 actor 占比高的负载」互为边界。

### 关键权衡与系统张力
1. **Amdahl 定律下的瓶颈转移（共置 vs. 分离）**：[[PrefixFlow-ATC26]] 在 `verl` 共置闭环中 actor 占比 51% 时取得 1.90×（逼近 2.0× 上限），一旦 actor 快 6.1×，瓶颈便完全转向 Rollout 与环境——这正是 [[FlexMARL-ATC26]] 与 [[DeltaBox-ATC26]] 的主战场。反过来，在长尾近 170 s 的 MARL 中强行共置，再快的 actor 也会被同步屏障拖垮。
2. **工作负载形态的互补与互斥**：[[PrefixFlow-ATC26]] 在后缀主导负载（`Open-R1` 前缀仅 2.3%–8.0%、`OpenHands` 12.8%）下几乎无收益；而这类长推理链与多轮工具交互恰是 [[DeltaBox-ATC26]]、[[FlexMARL-ATC26]] 与 [[RollArt-OSDI26]] 收益最大的场景。
3. **主机内存与 PCIe/RDMA 带宽的潜在竞争**：三者都重度依赖 host RAM 与高速总线掩蔽状态开销——[[PrefixFlow-ATC26]] 需约 1.5 倍 Phase-A 激活的 pinned 池（64 GiB），[[FlexMARL-ATC26]] 依赖 D2H/H2D/RDMA 换入换出 32B 模型（约 11 s），[[DeltaBox-ATC26]] 依赖页缓存承载模板池与增量镜像。OSDI 2026 又叠加 [[Weave-OSDI26]] 的 2–5 个 job 常驻状态、[[RollArt-OSDI26]] 的 Mooncake 权重桶与 [[RobustRL-OSDI26]] 的每步 checkpoint 缓冲，host RAM 已从“充裕缓冲区”变成一等稀缺资源。
4. **成本口径不可横向比较**：[[RollArt-OSDI26]] 用「每 GPU·小时成本约为全 H800 的 **83%**」对齐，[[Weave-OSDI26]] 用 $/h，[[DynaRL-OSDI26]] 用 tokens/s，[[RLinf-OSDI26]] 用相对 `veRL` 的加速比，[[RobustRL-OSDI26]] 用训练时间与 ETTR。「2.05×」「1.84×」「1.98×」分属不同坐标系，不能直接排序——该领域尚缺统一的 RL 训练评测基准。
5. **论文主打的机制未必是第一阶瓶颈**：[[RollArt-OSDI26]] §8 自陈生产里最大瓶颈是阻塞 `get_batch` 的 **62%** 迭代 GPU 空闲，而它并未在该路径上设计；[[Weave-OSDI26]] 的气泡减少也是 training 侧 43.1%、rollout 侧仅 24.4%。这与 [[PrefixFlow-ATC26]] 「actor 一快、瓶颈立刻转移」是同一现象的两次复现：**优化点与真实瓶颈之间隔着未建模的调度器语义（凑批、准入、版本屏障）**。

## 开放挑战与演进方向

1. **跨“沙箱树—执行图—训练 KV 缓存”的全栈联合调度**：[[DeltaBox-ATC26]] 的分支树、[[FlexMARL-ATC26]] 的 MEG 图与 [[PrefixFlow-ATC26]] 的前缀缓存目前各自独立；应让树形 Rollout 的共享路径与工具输出前缀直接命中训练期 KV 复用，并动态裁剪低价值分支。
2. **动态混合负载下的自适应复用与扩缩容**：前缀占比与响应长度随训练阶段漂移，需融合调度级复用、算子内零拷贝与 `torch.compile`；[[FlexMARL-ATC26]] 基于固定 $\Delta=5$ 的迁移也尚未感知各 Agent 的输出长度差异。
3. **更广泛模型架构与 RL 算法的系统泛化**：[[PrefixFlow-ATC26]] 依赖 dropless 与 Routing Replay，[[FlexMARL-ATC26]] 只验证了无参数共享的 `GRPO`。跨 Agent 共享 LoRA、带 Critic 的 Actor-Critic 与高稀疏 MoE 仍需新的状态隔离与版本同步协议。
4. **异构解耦池上的弹性与故障域统一**：[[DynaRL-OSDI26]] 的部件级回收需要同构单池，[[RollArt-OSDI26]]/[[Weave-OSDI26]] 的异构双池放弃池内弹性，[[RobustRL-OSDI26]] 的角色级容错又要求同构同机房。如何在**跨微架构**的池上同时支持「迁卡」「warm start 常驻」与「角色级重启」，尚无方案；[[TrainMover-OSDI26]] 的机器级迁移只解决单次替换。
5. **抢占语义与收敛保证的形式化**：[[RollArt-OSDI26]] 的 α、[[Weave-OSDI26]] 的 SLO 倍数、[[RobustRL-OSDI26]] 的 semi-sync 切点、[[Seer-OSDI26]] 的 chunk 切分都在改变批次组成与完成顺序。现有验证最多是「100 次迭代奖励曲线在噪声内」（[[Seer-OSDI26]] §4.4.2），缺少对 GRPO 组内优势归一化与 PPO 重要性采样比的数值影响分析及多种子方差。
