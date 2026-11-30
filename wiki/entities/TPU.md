---
type: entity
title: TPU
kind: hardware
aliases: ["TPU", "Tensor Processing Unit", "Cloud TPU", "TPU v5p", "Ironwood", "XLA"]
tags: [accelerator, tpu, xla, compiler-autotuning, fleet-efficiency, goodput, live-inference, quota-management, simulator, execution-trace]
updated: 2026-11-30
---

# TPU

**TPU** 是 Google 自研的张量加速器家族（v5p、v5e、v6e、Ironwood 等代际），与外部的接口远不止硬件：它绑定 **XLA** 编译器、**XProf** 剖析服务、**Pathways** 运行时以及 2D/3D Torus 拓扑提供的 ICI 集合通信。因此关于 TPU 的系统工作几乎都不是「改一个 kernel」，而是**在栈的某一层改配置或改调度**——编译器 flag、tile size、任务装箱、在线配额、并行切分。

五篇工作的共同结论可以直接写成一句判据：**TPU 上的性能瓶颈很少在算力，而在「资源在但不产出」的那些时间**。[[ML-Productivity-Goodput-MLSys26]] 把这条拆成调度、运行时、程序三个 goodput 分量；[[CatWild-MLSys26]] 用编译器配置去削程序侧那一层；[[AIRS-MLSys26]] 用配额与缓存去削在线服务侧那一层；[[Charon-MLSys26]] 与 [[Chakra-MLSys26]] 则是让这些决策在下单之前就能被算准的两类账本。

---

## 一、四层可干预面

| 层 | 问题 | 代表工作 | 量化锚点 |
|---|---|---|---|
| 编译器配置 | 编译启发式在多样负载下次优 | [[CatWild-MLSys26]] | graph 级 flag 平均 **5–15%**、op 级 tile **10–25%**；覆盖每日训练 chip-time 约 **70%** |
| 舰队效率 | 利用率指标掩盖真实瓶颈 | [[ML-Productivity-Goodput-MLSys26]] | 调优后各规模任务 SG 均超 **95%**；PG 以未优化 HLO 的计算量为基线 |
| 在线服务 | 打分需求超出 TPU 配额 | [[AIRS-MLSys26]] | 缓存命中 **40%**、真正打到模型的 QPS 只有峰值的 **1%–4%** |
| 前瞻模拟 | 训练与推理模拟器割裂且粒度不足 | [[Charon-MLSys26]]、[[Chakra-MLSys26]] | 预测误差 **<5.35%**（大规模集群 **<3.74%**）；显存误差 **+0.39%/+0.29%/-0.03%** |

---

## 二、逐层的核心机制

### 1. 编译器：把「调什么」变成可投递的配置库

[[CatWild-MLSys26]] 的三个子系统各自解决一个投递问题。**Fleet Profiling** 用 XProf 的轻量版在低峰每小时向 profiling 端点发请求，拿回聚合 trace 与作业元数据；关键是**未优化图与优化图都要传**——graph 级 flag 调优从未优化图出发，tile size 选择发生在流水线末端、必须读优化图。图数据进 Blobstore、元数据进 Spanner，每日导出并与 profile 信息 join，从而算出哪些 graph/op 最消耗机群资源。

**Autotuner** 在 XTAT 上重构为客户端-服务器模型，服务器分 CPU-only 池（只编译）与 TPU 池（只执行），把编译与执行拆开使 TPU duty cycle 提升 **2–5×**，也显著减少需要预留的 TPU 数量——这是「用 CPU 换加速器」的直接实现。

**Fleet Delivery** 的落点是 Configurations KV Store：key 是 graph/op 的 **hash 指纹**，value 是实测最优配置，编译时由 XLA 用指纹查询；配置库内容签入版本控制并**静态嵌入用户二进制**，保证同一源码版本行为一致（代价是用户不同步就吃不到新配置）。

为了让候选能在不占满真实拓扑的前提下排序，它做了一个很务实的工程近似：在**尽量接近机器码的低层 IR** 上把所有通信算子替换成 no-op stub，单芯片跑出 trace，再用 ML 模型回填通信时间。可用性标准写得很具体——预测误差应落在「TPU 程序的 run-to-run 波动」与「配置变更带来的提升幅度」之间，实测约 **5%** 就足以把候选排对。

### 2. 舰队：goodput 必须按系统栈分段

[[ML-Productivity-Goodput-MLSys26]] 的 MPG 把三个分量的分子分母串成链：**SG** 是分布式任务所有必须同时连通的 worker 同时可用的芯片时间（"all-allocated"）除以机群总芯片时间——批量同步任务缺一张芯片就不算进度，所以它天然低于传统占用率；**RG** 是资源已就位的时间里真正产出被 checkpoint 保存下来的比例（初始化、连 slice、加载编译、写 checkpoint 都算开销，从上次 checkpoint 到故障之间白做的工作不计入）；**PG** 是在推进的时间里离理论峰值有多近。

PG 的定义是这篇最有方法论价值的部分：作者**拒绝传统 roofline**，理由是它按算子逐个比较峰值利用率，会惩罚「融合后单算子利用率下降但整体执行时间变短」的正确优化。替代方案是**基于计算量的 roofline**——分子取未经编译优化的 HLO 图里的数学运算与张量形状，分母是实际执行时间。融合会改变访存模式与算子位置，但不改变数学计算量，因此这个基线对编译器决策不敏感。

分段维度也各自落在能改的那一层：SG 按拓扑规模，RG 按框架、产品域与负载阶段，PG 按硬件代际。其中一个反直觉的观察值得记——**超大规模任务与小任务的 SG 最高，中等规模任务被优先驱赶**，因为赶走超大任务的代价太高（启动开销巨大且同时拖累 RG、PG）。

### 3. 在线服务：主动式流控替代被动式退避

[[AIRS-MLSys26]] 处理的是「LLM 打分的需求超出 TPU 配额」这一现实约束，方法不是加机器而是分两半：Rating Fulfillment 负责把评分算出来（前端查缓存、入队，Generator 拼 prompt 调模型），Model Management 负责模型怎么跑（托管、健康检查、副本数、配额账本）。两半合用时多了一个检查——Generator 执行前先问「这个模型现在还有没有预算」，没有就把任务放回队列、用很小的 back-off 重试。作者的对比很锋利：**integrated 是主动式流控（知道模型可用 QPS），isolated 是被动式（先打满、撞到错误再退）**。

配额由三类场景驱动：人工触发的评测要低延迟、自动化的回归与看板可以让路；单次提交海量请求不能独占；单用户开几十个评测必须限流。优先级随请求一起送进模型服务器，资源紧张时模型侧优先执行高优请求——这条设计使「延迟」变成了显式的策略产物。

### 4. 模拟：图级建模替换层级解析

[[Charon-MLSys26]] 借 PyTorch 的 `torch.fx.symbolic_trace` 或 `torch.compile` 把原生模型符号化，用 `aot_autograd` 与 `default_partition` 生成反向图，然后把并行写成 pass 序列（TP/SP/EP 改形状并插 all-reduce/all-gather/reduce-scatter，PP 生成 send/recv 并支持 1F1B 与 DualPipe，DP 覆盖 DDP/FSDP/ZeRO）——于是混合并行天然可表达。它对重复 Transformer 块只 trace 一个 block 做对称性优化，遇到非对称模型或 PP 时退回逐层 trace。

显存是它相对层级模拟器的结构性优势：不做静态张量大小估算，而在反向图上做**张量活跃性遍历**，因此能复现临时张量复用与析构时机带来的峰值差异。代价是 trace 成本与框架耦合——这也是 [[CatWild-MLSys26]] 用「低层 IR 手术 + 回填」而非完整模拟的对照理由。

[[Chakra-MLSys26]] 站在更上游：它只定义**执行迹**的 schema（节点强制 `id`/`name`/`type`/`parent`/`attribute` 五个字段，`type` 枚举覆盖内存/计算/通信三类语义），并明确区分「执行图」（服务框架内精确执行）与「执行迹」（服务重放、仿真与模拟，追求框架无关）。给定 N 个 NPU 就生成 N 条独立迹，直接换来一个已声明的能力缺失：跨 NPU 动态分派工作的全局调度器无法表达。

---

## 三、判据与边界

1. **「利用率」不是 goodput，两者可以差出决策级**。[[ML-Productivity-Goodput-MLSys26]] 的 SG 定义说明：芯片「被分配」与「所有 worker 同时可用」是两件事，而后者才是批量同步任务的进度条件。同理 [[AIRS-MLSys26]] 报的是 TPU duty cycle 峰值接近 1——那是利用率口径，不是吞吐绝对值。
2. **单算子指标会误导全局**。[[CatWild-MLSys26]] 给了最尖锐的证据：单个 fused op 的 tile 变更可造成 **2%** 精度损失，而**四个这样的变更叠加造成 20% 损失**，远大于各自影响之和——局部检查无法保证全局。[[ML-Productivity-Goodput-MLSys26]] 从度量一侧给出同构结论：按算子比峰值的 roofline 会惩罚正确的融合优化。
3. **解析式 roofline 作为预测器不可靠，两篇独立验证**。[[Charon-MLSys26]] 的消融显示解析式引擎在 Linear、RMSNorm 上尚可，但在 FlashAttention-3 上 MAE 达 **31.84%**，而 prediction 引擎在同样算子上是 1.44%、1.12%、2.22%。这条与 MPG「不用传统 roofline」的理由互相印证——只是两篇的应对方向相反（一个换成计算量基线，一个换成 profiling 后端）。
4. **配置的可复现性与新鲜度是对立的**。[[CatWild-MLSys26]] 把配置静态嵌入二进制以保证版本一致，代价是「用户不同步就拿不到新配置」；而在 90 天样本里，每日配置命中中有 **20–60%** 命中的是被 validator 更新过指纹的配置，说明配置库必须持续改写才可用。
5. **配额不是常数，尾部延迟不服从线性直觉**。[[AIRS-MLSys26]] 里 AR1 与 AR2 的默认配额差 **20 倍**：AR1 常在 30 分钟内出数，AR2 的 p75 在忙日可冲到 **33 小时**；非线性来自共享池——AR2 的配额常被让给可见度更高的 AR1，低峰期又会被扩容。失败率中位 0.8%、p80 为 2.7%，但 **p90 达 23%**。
6. **模拟器的精度上限由后端决定，而不是由模型抽象层决定**。[[Charon-MLSys26]] 的 <5.35% 来自「图级建模 + profiling 后端」的组合，作者对 ASTRA-SIM 的批评正是后者只做层级解析；[[Chakra-MLSys26]] 则把驱动仿真的迹标准化，让不同模拟器可以共用同一份负载。
7. **测试床可比性问题**。[[CatWild-MLSys26]] 的「5–15%」与「10–25%」是 fleet 级平均，[[Charon-MLSys26]] 的误差是单作业预测，[[AIRS-MLSys26]] 因机密限制只给相对峰值的百分比——三者的数字不能互相折算，也不能与 GPU 上的同指标折算（[[PyTorch]] 页里 XPROF 的 H100 开销约 2.3% 对 TPU 的 <0.3% 就是例子）。
8. **跨集群外优化与专有互联这一侧仍是空白**。NSDI 2026 的 [[Di-PS-NSDI26]] 在 10,112 个 NPU、33 天的生产训练上把跨集群同步从去中心化 AllReduce 换回参数服务器（相对同步 DiLoCo **1.27–4.67×**），是同期唯一在非 NVIDIA 专有互联上做的万卡级外优化；[[HeteCCL-NSDI26]] 与 [[ForestColl-NSDI26]] 的调度合成则全部落在 GPU fabric（NVLink / PCIe / IB）上，2D/3D torus 与 ICI 的对应问题一篇都没碰。也就是说，「pod 内 ICI + pod 间 DCN」这个二分目前仍只有 Google 自己的口径，而它恰好是本页前面所有 XLA / XProf / Pathways 结论成立的前提。

**显式冲突：谁该为「编译配置次优」负责**。[[CatWild-MLSys26]] 的答案是**离线大规模搜索 + 指纹投递**（编译器的启发式不必变聪明，只要配置库够大）；[[Charon-MLSys26]] 的答案是**把编译配置作为模拟的输入维度**（不搜，先算）；[[ML-Productivity-Goodput-MLSys26]] 的答案是**改度量**（用对编译器决策不敏感的基线来衡量改动是否值得）。三者都在处理同一个「编译器+硬件组合空间太大」的问题，但一个向后搜、一个向前算、一个换尺子。

---

## 四、关联

- [[ML-Compilers-and-Kernels]]：[[CatWild-MLSys26]] 是编译器调优在 fleet 规模的落地，[[Charon-MLSys26]] 的 pass 序列等价于把并行策略写成编译 pass。
- [[Cloud-Production-Operations]]：[[ML-Productivity-Goodput-MLSys26]] 与 [[AIRS-MLSys26]] 都是生产度量与 SLO 管理论文，前者管机群、后者管在线配额。
- [[LLM-Serving]]：[[AIRS-MLSys26]] 的配额账本与优先级重排是 serving 侧流控的一个极端变体——它主动放弃请求而不是排队。
- [[Semantic-Caching]]：AIRS 的前端缓存把 query 与 result 的关键字段哈希成 lookup key、设 90 天新鲜度窗口并把模型标识编进 key，属「按内容复用结果」的经典形态。
- [[PyTorch]]：[[Charon-MLSys26]] 的图前端建立在 `torch.fx` 与 `aot_autograd` 上，[[PyLO-MLSys26]] 与 [[Flashlight-MLSys26]] 则是 GPU 侧的对照。
- [[Megatron-LM]]：[[Charon-MLSys26]] 的训练侧对照框架是 Megatron 与 VeOmni，并行 pass 的语义直接对齐 Megatron 的 TP/PP/DP 切分。
- [[ML-Hardware-Codesign]]：[[Chakra-MLSys26]] 的 ET schema 是协同设计的公共账本，[[DirectComputeAccess-MLSys26]] 则是片上互连一侧的对照。
- [[vLLM]]：[[Charon-MLSys26]] 的推理侧对照是 Vidur（在 vLLM 内模拟），两者的差距集中在 TPOT 这类小算子敏感指标上。
- [[MLSys-2026]]：本页证据的出处索引。
- **NSDI 2026 参照（非 TPU 硬件）**：[[Di-PS-NSDI26]]（万卡 NPU 集群上的跨集群两阶段优化）、[[HeteCCL-NSDI26]] 与 [[ForestColl-NSDI26]]（GPU fabric 上的集合通信调度合成，可作为 torus/ICI 侧的对照组）。
