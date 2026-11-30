---
type: paper
title: Tessera：面向万亿参数异构 MoE 训练的流水线划分与通信重叠协同优化
full_title: "Tessera: A Holistic Pipeline Parallelism Framework for Trillion-Parameter Heterogeneous MoE Training (Operational Systems)"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-hu-weifang.pdf]]"
source_md: "[[osdi26-hu-weifang.md]]"
tags: [pipeline-parallelism, moe, communication-overlap, partitioning, training-systems]
updated: 2026-11-30
---

# Tessera：面向万亿参数异构 MoE 训练的流水线划分与通信重叠协同优化

> **原题**：Tessera: A Holistic Pipeline Parallelism Framework for Trillion-Parameter Heterogeneous MoE Training (Operational Systems)

## 核心问题与洞察

万亿参数训练依赖流水线并行（PP）扩展到数千张加速器，而 Qwen3-Next 这类新架构已经从「均匀 Transformer 砖块」演化为**异构组合**：每 4 层按 3:1 交错 3 个 Gated DeltaNet（GDN）线性注意力层与 1 个 full softmax 注意力层，每层后接稀疏 MoE（TopK = 10/512）（§2.2，图 1）。作者指出这种结构异质性击穿了现有流水系统的三条隐含假设（§2.3）：

1. **重叠调度空间组合爆炸（§2.3.1）**：一个最小 2-stage 划分就能产生多达 **8 种不同的 overlap pair 类型**（如 B-D 与 D-B 方向不同即不同 pair），每种需不同的细粒度算子交织；生产序列长度下相邻注意力算子的计算时间差可达 **10×**。固定模板（如「总是对齐 forward-combine 与 backward-attention」）只能适配部分组合，实测重叠收益差异达 **3×**。
2. **划分目标被误导（§2.3.2）**：传统划分器按串行层耗时求和均衡，但异构 MoE 下 overlap efficiency 剧烈变化——chunk pair C-C 通过重叠降低 **41.6%** 延迟，D-D 仅 **14.0%**（因双方都是计算主导、无足够 A2A 可隐藏）。在 Qwen3-Next-80B（128 卡、序列长 256K）上，串行均衡划分的**瓶颈 post-overlap 代价比重叠感知划分高 1.14×**（图 4）。
3. **运行时随机性（§2.3.3）**：细粒度稀疏路由使每个专家收到的 token 期望份额更小，迭代间每设备 token 计数波动放大（图 5），静态计划无法预测这些瞬时空闲槽。

**核心洞察**：划分与重叠调度构成**循环依赖**——划分决定哪些层组合共执行、从而决定哪些重叠对可行；而要评估划分好坏又必须先为每个组合合成并实测其 post-overlap 代价。现有系统用「均匀 overlap efficiency」假设绕开这一耦合，作者则以「先剖析后划分（profile-then-partition）」的顺序打破它，并用运行时 movable task 填补残余空洞。

## 核心设计

Tessera 作为宿主框架（Megatron-LM）的**插件式库**实现，固定高层流水模板（如 interleaved 1F1B），只在其内部协同优化静态计划与运行时调度（§3）。

### 1. 静态规划三步流水线（§3.1，图 6）
- **Step 1：Overlap Graph 与候选空间（§3.1.1）**：模板决定虚拟 stage 集合与同一 rank 上可并发的机会，构成图 $G=(S,E)$；每条边记录两端操作的 pass 方向（同一端点对可产生多条边，自环表示同一 stage 不同 microbatch 之间的重叠）。以「串行代价均衡划分」为基线，对每个 stage 在其边界附近扰动出有界候选集 $C_s$：对候选对 $(c,d)$，post-overlap 代价落在 $\max(T_c,T_d)$（完美重叠）与 $T_c+T_d$（零重叠）之间。
- **Step 2：重叠调度合成与实测（§3.1.2，算法 1）**：把每个 overlap pair 拆成两条 task DAG（task 粒度如 Dispatch / MLP / Combine），用事件驱动 list scheduler 在 Comp 与 Comm 两类资源上最小化 makespan。两项启发式：(i) **backbone-first + gap-fit**——backbone task（决定 stage 延迟的关键路径任务）优先，且选时长最接近互补资源剩余窗口的任务；(ii) **条件延迟（conditional deferral）**——movable task 仅在能填入当前空隙且不延长 makespan 时才放置，否则延后并在事后以 best-fit 回填残余槽、无处可放者置于尾部。合成出的调度在**参考设备组**（与目标 rank 相同 TP/EP 拓扑的专用卡组）上实测真实 post-overlap 代价；相同 chunk 规格/方向/拓扑的 pair 只剖析一次并按 device-mesh class 缓存。
- **Step 3：重叠感知划分（§3.1.3）**：以「所有被选边的最大 post-overlap 代价」为代理目标建模为 MILP，附加层区间连续不重叠、设备拓扑兼容、每 rank 显存容量约束。边式建模把变量数从 rank 级枚举的 $O(N \cdot K^{vp})$ 降到 $O(N \cdot vp \cdot K^2)$；并用基线瓶颈值 $T_{base}$ 做**安全剪枝**（任何剖析代价超过 $T_{base}$ 的候选对直接删除，仍保留所有 $T_{dom} \le T_{base}$ 的解），实测缩减问题规模 **3–5×**。

### 2. 动态空洞优化器 DBO（§3.2，图 8，算法 2）
关键观察是**并非所有 rank 局部工作都在 microbatch 关键路径上**：backbone task 决定 stage 延迟，而 Wgrad、梯度归约等 **movable task** 可以延后并填入瞬时缝隙。DBO 复用 MoE dispatch 路径上已有的路由元数据（EP 组内只交换 per-expert token 计数的标量，不做集群级同步）预测空洞位置与大小；静态规划阶段就预先标注目标槽位（位于 MoE 计算任务之后的结构边界），运行时用观察到的 token 分布与离线剖析估算可填充窗口 $b$，异步计算（在目标槽前若干步即已完成）。注入策略为贪心打分（优先时长贴合、deadline slack 小），从按紧迫度排序的 movable task 池中取最高分者。池容量受每 GPU 上限与显存余量双重约束；若某 movable task 的 deadline slack 趋近 0，运行时**抢占式**将其插入主流，保证正确性优先。

### 3. 工程实现（§4，§5）
- 独立库：**11,000 行 Python + 2,000 行 C++**，与 Megatron-LM 集成。
- **Plan-Agnostic Execution Engine**：把静态计划当作规格解释执行而非硬编码控制流，用无锁有限状态机协调主 Forward/Backward Torch 线程与后台 movable task 线程；`advance(TaskName)` 探针在既有前后向代码中切出 task 边界，无需把张量计算搬出宿主框架；另支持 YAML 自定义逐设备交错序列。
- **Microbatch padding**：标准 interleaved 1F1B 要求 $M \% K = 0$，而生产中 $M$ 由收敛所需全局 batch 决定、$K$ 受显存限制；Tessera 注入「shadow action」（跳过计算但仍发送伪张量以维持流水依赖）解耦两约束，不计入 loss/grad scaling/优化器账目，实测开销约 **0.5%**。

## 关键证据

生产集群为 8×Hopper GPU/节点 + RoCE，覆盖 Qwen3 与 Qwen3-Next 家族，规模 **4,096–12,288 GPU**（§6.1）。基线为阿里内部 Megatron-LM fork（已含 interleaved 1F1B、原生通信重叠与生产调优的 FLOPs 均衡划分）；受控实验另用 256 卡对 Megatron-Core MoE v0.16.1 + Megatron-MoE-ModelZoo 公开 recipe 比较。

- **生产端到端（表 2，§6.2）**：五个工作负载 MFU 一致提升 **20%–33%**；标准 MoE（Qwen3 家族）基线 MFU 已达 29.7%–32.0%，异构 Qwen3-Next 家族基线仅 15.9%–19.6%，Tessera 仍提升 20.0%–32.8%。万亿参数 Qwen3-XL（8,192 卡）达 **39.0% MFU**。
- **分期上线归因（图 9，8,192 卡两周 trace）**：4 月 9 日启用 Static Planner 即带来约 **13%** 吞吐提升（其中约 **9%** 来自重叠感知划分的负载均衡，其余来自 A2A 隐藏）；4 月 16 日开启动态填充后 MFU 升至 **39.0%** 且吞吐波动被压平。
- **受控对比（图 11，256 卡）**：相对内部 Megatron 基线，Qwen3-235B / DeepSeek-V3 / Nemotron-3 Super 的 MFU 分别提升 **1.27× / 1.24× / 1.13×**；相对 recipe 调优的 Megatron-Core MoE，Qwen3-235B 上 **1.24×**，非 Qwen 模型持平。Qwen3-235B 上暴露的 EP 通信降低约 **75%**、PP 等待降低约 **90%**；Nemotron-3 Super 上 EP 暴露降 **40%**、流水气泡降 **30%**（Megatron-Core 的 A2A 重叠依赖手写 Transformer 层分解，最多支持 1 个 MTP 层）。
- **迭代时间分解（图 10）**：两个 Qwen3-Next 生产中，重叠感知划分把稳态 PP 气泡压缩到迭代时间的约 **3%**。万亿级 Qwen3-Next-L（8,192 卡）稳态暴露 EP 仅 **4.7%**，含 warmup/cooldown 后 **73%** 的 EP 通信被隐藏、总暴露 EP **8.3%**；而 5,120 卡 Qwen3-Next-M 稳态暴露 EP 达 **18.2%**，整体仅隐藏 **26%**、总暴露达 **38.9%**——根因是每专家参数更少、GEMM 更短，说明收益随算通比缩放。理想差距方面，最优情形下仍有 **27%** EP 通信暴露（819 ms，其中 40% 以上来自 warmup/cooldown），PP 气泡另占 **8.5%**（835 ms）。
- **重叠调度质量（图 13，§6.5）**：Qwen3-Next-M 4K 序列下 EP32/EP8 分别产生 690/536 个调度实例；`+ALIGN` 已取得相对 FIFO 的大部分收益，`+DEFER` 均值增益有限但个别实例超过 **10%**；两者合计在解析 makespan 上距 ILP（CBC，300 s/实例预算）仅 **1.19%/0.12%**，在实测 post-overlap 代价上 **1.07%/0.76%**，而求解时间从「数小时到数天」降到 **1 分钟内**。
- **DBO 消融（表 3，256 卡 Qwen3-Next-M）**：迭代时间在串行均衡划分上降 **5.4%**、在重叠感知划分上降 **4.4%**；`always-keep`（只跑监控与注入路径但不延后）仅多约 **1%**，说明 DBO 自身开销轻；峰值显存增加 **2–4 个百分点**。生产中 6,144 卡 Qwen3-L 单靠 DBO 减少 **641 ms** PP 气泡、带来 **3.4%** 吞吐增益。槽位估算+任务选择合计开销 **< 10 µs**。
- **规划开销（§6.7，表 4）**：PP8-C4 下不同重叠对数量 237–327，PP8-C2 下 575–637；64 卡参考组剖析在 128K 序列、万亿级 PP8-C2 时峰值约 **3,050 s**（仍 < 1 小时）；所有 MILP 配置在 64 核服务器上 **5 秒内**求解完毕。
- **数值等价性（§6.2）**：仅改变任务在设备时间轴上的「何时何地」执行，计算图与归约顺序不变；在万亿级 Qwen3-Next 上以确定性模式对比，loss 轨迹**逐位相同**，已连续生产使用多月无质量回归。

## 隐含假设与批判性分析

1. **收益与算通比强绑定**：作者自己的对照（8,192 卡 Qwen3-Next-L 隐藏 73% vs 5,120 卡 -M 仅 26%）说明该设计在「每专家参数少、GEMM 短」的模型上大幅衰减。标题中的「万亿参数」正是收益最有利的一端；对中小 MoE 或高 EP 度、小 expert 的配置，贡献退化为划分均衡。
2. **剖析依赖专用参考卡组，跨异构集群迁移成本被低估**：所有 post-overlap 代价来自「与目标 rank 同拓扑的专用卡组」实测并按 device-mesh class + chunk 规格缓存（§3.1.2）。生产中若存在多代际 GPU 或不同拥塞状态的 RoCE 拓扑，剖析结果的可迁移性未被量化；论文只报告单一 Hopper + RoCE 环境。
3. **理论—硅片偏差与 primitive 级回退的尾部误差**：作者承认理论代价平均低估实测约 **5%**，主因是 EP 通信核保留约 **20 个 SM** 导致与 Attention/MoE-MLP 重叠时稳定 **10–20%** 降速；更低成本的 primitive 级剖析虽降低平均误差，但尾部仍达 **15%**，而 MILP 依赖候选间的**相对**代价比较，少数误估的 pair 就可能改变瓶颈边或划分边界。这使剖析保真度成为划分正确性的单点风险。
4. **DBO 的显存—吞吐权衡仅靠人工上限调节**：延后 movable task 会延长激活/梯度张量存活期，作者明确提到生产中出现过因激进填充触发 **OOM**，最终靠「按观测显存余量配置每 GPU 池上限」兜底（§5）——一个未自动化的旋钮；把 activation offload/recompute 也表示成 movable task 的想法仅有描述、无评测。
5. **相对开源 SOTA 的优势并不普遍**：对 recipe 调优的 Megatron-Core MoE，Tessera 只在 Qwen3-235B 上领先 1.24×，在 DeepSeek-V3 与 Nemotron-3 Super 上「comparable」；后者上对手的限制来自「最多支持 1 个 MTP 层」的实现缺陷，这部分对比更像对手实现不完整而非方法差异。

## 关联脉络

- **流水线并行谱系**：GPipe / PipeDream / Interleaved 1F1B 奠定 PP 与 virtual stage 模型；Zero Bubble、Chimera、Seq1F1B、Mario、MEPipe 分别针对气泡最小化、双向执行、序列级切分、重计算与显存效率。Tessera 的差异在于把「重叠调度」提升为一等公民并与划分联合求解，参见 [[Model-Parallelism]]。
- **通信—计算重叠路线对比**：Flux 与 Comet 走 **intra-microbatch** 融合（把 MoE 通信与同 microbatch 计算融合），Tessera 在 §5 论证其在生产栈中「沿序列维切分会碎片化 GEMM、降低算术强度，并把 MoE kernel 与特定通信后端耦合」；DualPipe 属 inter-microbatch 但需手工编排。Tessera 自动化了这一过程，可与 [[Compute-IO-Overlap]]、[[MoE]] 对照。
- **自动划分器**：Alpa、Tessel、nnScaler、Colossal-AI 用解析代价模型，Aceso、AdaPipe、Koala、GraphPipe 用剖析，Mist 与 PipeWeaver 开始考虑重叠效应，但多数仍按串行代价均衡。Tessera 直接剖析 post-overlap 代价并按并行执行均衡，与 [[Hetu-v2-OSDI26]] 互补：后者解决表达与自动并行化，前者解决异构层组合下的重叠—划分耦合。
- **MoE 负载均衡**：FasterMoE、Janus、PopFetcher、LPLB 走 token/专家重分布，Tutel、DeepSpeed-MoE 走系统级自适应。Tessera 的立场是「不精确均衡随机 token 负载，而是吸收其造成的空洞」，与 [[Syncopate-OSDI26]]、[[MPK-OSDI26]] 在「用调度换空洞」上同源，但层次不同（流水级 vs 内核级）。
