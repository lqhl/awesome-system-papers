---
type: paper
title: Hetu v2：用层级异构 SPMD 注解统一表达空间与时序异构性的训练系统
full_title: "Hetu v2: A General and Scalable Deep Learning System with Hierarchical and Heterogeneous Single Program Multiple Data Annotations"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-li-haoyang.pdf]]"
source_md: "[[osdi26-li-haoyang.md]]"
tags: [spmd, distributed-training, heterogeneity, sharding-annotation, elastic-training]
updated: 2026-11-30
---

# Hetu v2：用层级异构 SPMD 注解统一表达空间与时序异构性的训练系统

> **原题**：Hetu v2: A General and Scalable Deep Learning System with Hierarchical and Heterogeneous Single Program Multiple Data Annotations

## 核心问题与洞察

SPMD 成为分布式训练主流抽象的原因，是它把并行策略从模型代码中剥离成**声明式注解**（GSPMD/Alpa 的 Split/Duplicate、Megatron/DeepSpeed 的 ColumnParallelLinear）。但其内核有一个强前提：**工作负载必须被对称地切分**——(i) 硬件同构且稳定，(ii) 各输入数据的训练负担等价（§2.2）。反例：Llama 3 在 54 天训练中出现 **419 次意外中断，其中 148 次归因于故障 GPU**；MLaaS 平台因高端 GPU 短缺普遍混用多代 GPU；原始数据天然长度不均（表 1）。

已有解法是「SPMD + 内置调度器」：HexiScale 的异构流水调度器、Oobleck 的弹性流水模板、HotSPa 的热切换调度器。其缺陷是**场景专用且与系统紧耦合**（HexiScale 不支持 1F1B、只能粗粒度 broadcast；Oobleck 受预定义模板限制；HotSPa 只有同构策略），绕开对称性时需在调度器里堆砌分支逻辑。MPMD（Pathways/Ray）则在单任务内部异构下要生成上千个程序，编译开销与易用性不可接受。

**核心洞察**（§2.3，图 1）：把可扩展性从「调度器层」下推到「**原语层**」，即让 SPMD 注解本身能够表达非对称；并把纷繁的异构场景重新归纳为两个正交维度——**空间异构**（某一时刻的负载失衡，需空间异构的并行策略，图 2）与**时序异构**（负载随时间变化，需在策略间动态重配置，图 3）。前者对应 graph specialization（§6），后者对应 graph switching（§7），两者被设计成可自由组合的模块化积木，从而覆盖 (a) 异构设备、(b) 不稳定设备、(c) 混合长度数据三类场景，而无需为每类场景写一个专用系统。

## 核心设计

### 1. 层级异构切分注解（§4，图 6）
基础注解沿用 SPMD：每个张量带 Device Group（DG，有序 GPU 列表）与 Distributed States（DS，`dim` → 分片数的有序字典，Split(dim≥0)/Duplicate(dim=−1)/Partial(dim=−2)）。HSPMD 增加两层：**DG Union / DS Union** 把单一的 DG、DS 泛化为「多个 DG 分区 + 多个 DS 配置」，每个 DS 配置对应一个 DG 分区即一个 **sharding subgroup**，subgroup 内的分片称为 bottom-tier sharding；**HDim / HSize** 中 HSize 是 subgroup 个数，HDim 描述**跨 subgroup 的 top-tier 分片**（`HDim=−1` 为 subgroup 间完全复制，`HDim=0` 为沿第 0 维切分）。

由此单个张量即可表示「GPU 0,3 之间 TP、GPU 1 与 5,6 之间 PP、GPU 2,4 之间 CP、彼此之间 DP」这类完全非对称布局（图 4 右）。作者论证**只用两层**的理由：节点内部由 SPMD 保持均衡、异构主要发生在节点组之间，再加一层只会扩大规划空间而无表达力增益；**不能只做数据不均匀切分**：对时序异构（GPU 故障后必须改 TP/PP 度）无效，对空间异构也次优——低带宽下异构 DP 要交换完整梯度，异构 PP 只传一层激活。

### 2. 层级通信解析（§5，图 7）
给定源/目标注解，先分类再实例化，**优先用集合通信、必要时才退回点对点**：CCL 已被充分优化，且现代拓扑（Multi-rail、Clos）本身分层，与层级设计对齐：

- **Bottom-tier**（HSize 与 HDim 不变，各 subgroup 独立通信）：DS 相同则按 DG 是否变化选 Identity 或 send-receive；DS 不同但 DG 同则按图 8 选 all-reduce / reduce-scatter / all-gather。
- **Top-tier**（HSize 同、HDim 变且 DG Union 一致）：先把所有 subgroup 的切片取到最细粒度，再按 HDim 变化选 **SplitAR / SplitRS / SplitAG**；若 DS Union 也不同，则先用 bottom-tier 通信对齐 DS Union，再用 top-tier 对齐 HDim（图 10）。
- **BSR（batched-send-receive）兜底**（§5.3，图 11）：DG Union 不一致、HSize 不同、以及任何不含 Partial 的复杂 resharding 都退化为批量收发。构造 BSR 表（最细切片 → 拥有者 + 需要者）后顺序扫描，按三条启发式生成方案：(i) 已拥有的切片本地拷贝；(ii) 优先高带宽链路（GPU 9→GPU 8 走 NVLink）；(iii) 带宽相同时均衡累计发送负载。最优 BSR 等价于 NP-hard 的广义分配问题（GAP），启发式把复杂度降到 $O(pq)$（$p$ 为最细切片数，不随集群规模增长）。Partial 张量不支持 BSR。

### 3. 渐进式图特化（§6，图 12）
输入是用户定义的**单一**计算图（含 Leaf、系统引入的 Reshard 标记算子、计算算子）加一份注解计划；输出是各设备不同的可执行图。三步：

- **注解推导（§6.1，图 13）**：DG Union 与 HSize 由输出从输入**原样继承**——这是语义约束（算子必须在本地执行、不做隐式跨设备 resharding），不匹配时需用户显式插入 Reshard。DS Union 与 HDim 逐算子推导：DG Union 已对齐，故 DS 推导退化为每个 subgroup 内做一次标准 SPMD 推导，HDim 推导等价于一个简化的一维切分推导。表 2 显示绝大多数算子只是把注解从输入传播到输出，需特殊逻辑的仅 Reshard 与 Dot 等少数。
- **算子实例化（§6.2）**：先做 **Non-Local operator removal**（DG Union 不含本机的算子从该设备的图中删除——这正是流水执行的前提），再对每个 Reshard 按 §5 实例化：bottom-tier 由各 subgroup 各自决定（图 12 中 GPU 0 用 RS、GPU 6 用 BSR），top-tier 在全部设备上用同一套逻辑。
- **执行（§6.3）**：可执行图切成 Pre/Post/F/B 四类子图，由 GPipe 或 1F1B 流水执行，**不同流水可处理不同 micro-batch 数与大小**。切片**具体形状在运行时解析**：元数据带符号变量（如序列长 S），沿该维切分则生成约束 $S' = S/2$，运行时求解并做双重检查。

### 4. 动态图切换（§7，图 14）
重配置不重载 checkpoint，而是用高带宽互联**在线 reshard 权重**：权重注解不含 Partial，故任意新旧计划间都能用 BSR 直接搬运。把全部 BSR 表**融合**成一张使负载在 GPU 间均衡，并把同一对 GPU 间的多个 send-receive 融合为单一算子以降低启动开销。维护多套策略的**开销有界**：策略数与集群规模无关（不稳定设备同时只留一套；混合长度只按序列长度分档数增长），每进程仅在 CPU DRAM 留几 MiB 的图与注解结构。

### 5. 规划器（§8，附录 A.1）
规划器被设计为**可替换的外部组件**，默认实现是单算子级剖析 + 回归代价模型：(a) 异构设备用「流水配置（MINLP，启发式剪枝）+ 层与 micro-batch 分配（多个 ILP）」两级优化；(b) 不稳定设备复用初始规划的中间结果剪枝 MINLP；(c) 混合长度用动态规划**联合决定序列长度分档与各档并行方式**，并在 CPU 上提前准备未来若干步以重叠规划开销。

## 关键证据

原型为 **87.9K 行 C++ + 16.9K 行 CUDA**（16.9K 行 C++ 为 HSPMD 核心逻辑），基于 PyTorch 实现 DP/TP/PP/CP、ZeRO-1、offload、重计算与混合精度。测试床为 **16×H800 + 32×H20**（H800 算力高但 NVLink 带宽低，H20 反之），负载为 Llama、上下文 4K、全局 batch 64，指标为每步训练时间（§9）。

- **异构设备（图 15，32B/70B）**：同构 16×H800 上各系统接近（DeepSpeed 11.41 s、Megatron 9.54 s、HexiScale 10.82 s、HSPMD 9.82 s），说明差异不是实现噪声。异构组合下差距急剧拉开：32B、16×H800+16×H20 时 HSPMD **7.10 s** 对 Megatron 14.46 s、HexiScale 8.92 s（约 **2.0–2.3×**）；16×H800+32×H20 时为 **6.05 s** 对 10.45 s / 8.06 s。70B 同样为 2.0× 量级（HSPMD 15.13 s vs Megatron 24.69 s、HexiScale 20.75 s、DeepSpeed 29.59 s）。
- **不稳定设备（图 16，32B，GPS/节点故障两条 trace）**：以 32×H20 训练，故障后 HSPMD 用剩余 **31** 张 H20 组成两条独立流水（各 stage 多为 4 卡，末两级为 2 卡与 1 卡，图 19），每步 **17.27 s**，优于 Megatron 20.48 s 与 Oobleck 28.36 s。更关键的是**重配置开销**：DeepSpeed/Megatron 的 checkpoint-restart 需 **69.63–95.37 s**，HSPMD 在线切换仅 **10.39–14.76 s**。异构集群（C4–C7）中 HSPMD 每步 6.91–9.87 s，对比 Megatron 12.33–15.38 s。
- **混合长度数据（图 17，32B、100 步、32 H20、batch 200K tokens）**：32K CommonCrawl 上 HSPMD **12.56 s**，Megatron 27.94 s、DeepSpeed 36.52 s、HotSPa 19.56 s（约 **2.2×**）；16K CommonCrawl 11.95 s vs 21.35/24.02/17.02；32K GitHub 16.96 s vs 27.44/43.13/22.18；16K GitHub 13.01 s vs 22.00/26.09/18.16。根因是 32K 设定下 **97% 的序列短于 8K**（图 18），长上下文同构策略对打包短序列极低效。
- **开销分解（表 5，含全部在线开销）**：异构设备场景离线和特化分别为 6.4–18.2 s 与 6.8–8.3 s；不稳定设备在线重规划仅 **0.05–1.2 s**、特化 6.2–7.9 s、切换 **2.2–5.3 s**（搬 FP32 参数与优化器状态）；混合长度离线规划 24.1–26.8 s、特化 14.8–16.2 s、在线**策略选择 1.5–2.1 s（与当前步训练重叠）**、切换仅 **0.8–1.3 s**（只搬 BF16 参数）。图 20 右显示同等总通信量下 fused BSR 因负载更均匀、更多走 NVLink 而取得最低切换开销。
- **正确性（附录 B，图 22）**：C1（32 H20 同构）与 C2（31 H20 异构）的 loss 曲线与 Megatron 基本重合，新算子未损害收敛。

## 隐含假设与批判性分析

1. **规模验证与「scalable」不匹配**：全部实验最大 **48 张 GPU**（16 H800 + 32 H20），模型只到 Llama 32B/70B，无 MoE（§11 留作 future work），无千卡结果。而 BSR 表不随集群增长的关键论据「扩展靠 DP 复制而非更细的逐张量切分」（§5.3）是**分析性论证而非实测**，恰在数百至数千卡的异构集群中最易被打破。
2. **收益高度依赖可替换的规划器，其质量被留作未来工作**：论文只保证「最坏情况退化为标准 SPMD」的下界（§8）。基线在附录 C.2 由**穷举搜索**得到，而 HSPMD 用自有启发式规划器，图 15/17 的 2× 差距有多少来自注解表达力、多少来自规划器调优，缺少同规划器的交叉消融。
3. **弹性场景的对比基准被对齐到同一妥协**：为支持免重启恢复，HSPMD 与 Oobleck 都**禁用 ZeRO-1**，作者量化了代价——C4 每步从 6.05 s 退化到 6.91 s（约 **15%**，附录 C.3）。这也使弹性场景的性能不代表上限，且「优于 Megatron」部分来自对手必须整机丢弃故障节点（只用 24 卡）。
4. **同构场景并未完全「on par」**：16×H800 上 HSPMD 9.82 s 比 Megatron 9.54 s 慢约 **3%**，作者以「差异来自框架实现」带过（§9(a)）。对同构用户是净损失：层级注解的抽象开销并非零成本。
5. **BSR 的代价模型只建模 P2P 带宽，忽略路径内瓶颈**：作者承认高度异构拓扑下单次 P2P 传输可能跨多条链路、瓶颈在路径某一跳，但以「BSR 开销相对计算已很小」搁置（§5.3）。这建立在「通信不是瓶颈」的假设上，与弹性场景的大量权重搬运相冲突（在线切换 2.2–5.3 s 已可观）。
6. **两层结构把「节点内异构」排除在设计空间之外**：两层设计的正当性来自「节点内部由 SPMD 保持均衡」（§4.3）。但论文动机正是 MLaaS 混用多代 GPU——若异构卡混插在同一 NVLink 域内，两层注解只能表达整节点级差异，必须退回数据不均匀切分。另：符号形状只支持整除类变换，$S' = S/2$ 不满足 $S \equiv 0 \pmod 2$ 即判非法（附录 A.2），变长负载需要的「不整除切分 + 再平衡」无实测。

## 关联脉络

- **SPMD 抽象谱系**：GSPMD、Alpa、DTensor、Unity 提供 Split/Duplicate 与自动推导；HSPMD 的定位是在其上「加一层」——只需引入 HDim/HSize 并把握注解结构提升为列表，即可复用其切分规则、自动推导与 DP/TP/PP/CP 实现（§11）；而 Megatron/DeepSpeed 这类以特定层（ColumnParallelLinear）表达并行的框架难以承载 HSPMD。参见 [[Model-Parallelism]]。
- **场景专用异构方案**：(a) 异构设备——HAP、Whale、AMP/HetHub/Metis/HexiScale/Sailor；(b) 不稳定设备——Varuna、Bamboo、Oobleck，以及 [[RobustRL-OSDI26]]、[[TrainMover-OSDI26]]；(c) 混合长度——FlexSP、ByteScale、DCP、HotSPa、WLB-LLM、Zeppelin。这些算法都可「编码进 HSPMD 的注解」而与系统解耦。
- **与同批次训练系统的关系**：[[Tessera-OSDI26]] 在固定 1F1B 模板下协同优化划分与通信重叠，本质是「为异构层组合接管调度」；HSPMD 把异构表达下推到注解层，二者在「调度器层 vs 原语层」上正好对立。[[Kareus-OSDI26]] 关注训练能耗，[[RollArt-OSDI26]]/[[Weave-OSDI26]] 面向 RL 后训练的解耦调度——后者正是论文 §2.3 提到「异构体现在任务之间、更适合 MPMD」的那类负载。
- **与编译/运行时工作对照**：[[VTC-OSDI26]]、[[MPK-OSDI26]]、[[Syncopate-OSDI26]] 在单卡内消除数据移动或重叠通信；HSPMD 解决跨设备的切分与通信声明。
