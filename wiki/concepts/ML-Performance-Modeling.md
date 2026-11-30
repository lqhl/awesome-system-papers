---
type: concept
title: 机器学习性能建模 (ML Performance Modeling)
aliases: ["ML Performance Modeling", "Performance Modeling", "Cost Model", "Design Space Exploration"]
tags: [performance-modeling, roofline, operator-profiling, simulation, surrogate-model, design-space-exploration, what-if-analysis]
updated: 2026-11-30
---

# 机器学习性能建模 (ML Performance Modeling)

**机器学习性能建模**回答的是「**这个配置大概多快、为什么**」，而它所处的三个邻居各有分工：profiler 回答「刚刚实际发生了什么」（[[Memory-Observability]]、[[XPROF-MLSys26]]），benchmark 回答「做完了谁更快」，编译器与 kernel 优化回答「同一份计算怎么算得更省」（[[ML-Compilers-and-Kernels]]）。建模的独特性在于它是**唯一能在系统做完之前给出答案**的手段，因此也是唯一能支撑百万级配置搜索（[[LLM-Deployment-Configurations-MLSys26]]）、集群规模设计（[[Sparing-Strategies-MLSys26]]）与编译配置调优（[[CatWild-MLSys26]]）的东西。

代价是它永远要回答一个尴尬问题：**一个不准的模型凭什么被信任**。这一批工作的回答方式高度一致——不再追求「公式优雅」，而是把误差指标换成**决策分辨率**，即模型只要能把候选排对、把不可行判掉就够用。

---

## 1. 问题轴：三种问题逼出三种模型

1. **选型（一次性决策，组合空间爆炸）**：单服务场景下模型 × 硬件 × 运行时配置就超过 1000 种，再叠加 128–256 张卡上先定 PP、再为 attention 与 FFN 分别搜 TP/DP/EP/CP，又多约 1000 种，总量常在百万量级（[[LLM-Deployment-Configurations-MLSys26]] §3.1）。这里要的不是高保真，而是**能扫完 + 相对排序正确**。
2. **设计空间探索（真实集群上无法评估）**：一个 LLaMA-3 405B 级训练点在真实集群上评估要冷启动加多次 warm-up，可能耗掉数百 GPU-hours，整个探索逼近 10^6 GPU-hours（[[Charon-MLSys26]] §2.2）。这类问题的判据是**绝对误差在几个百分点内**，因为被比较的配置差异本身就在这个量级。
3. **持续修正（配置会腐化）**：编译 flag 的搜索空间约 2^37，不能塞进用户编译的必经路径；而编译器与运行时代码的日均变更量持续非零，为一个历史版本调好的配置会很快陈旧（[[CatWild-MLSys26]] §2.2）。这里要的是**闭环成本低、能反复跑**。

三者不能共用一套模型：第 1 类的瓶颈是搜索空间，第 2 类是保真度，第 3 类是运维成本。

---

## 2. 机制谱系：从解析公式到混合后端

| 路线 | 代表 | 语义/参数来源 | 精度量级 | 主要失效条件 |
|---|---|---|---|---|
| 解析（roofline / 算通比） | [[Charon-MLSys26]] 的 analytical 引擎、[[FCP-MLSys26]] 的带宽账 | 峰值算力、有效带宽、链路逐跳标定 | FlashAttention-3 上 MAE **31.84%**；Linear/RMSNorm 尚可 | 通信与不规则算子；融合与调度带来的访存模式变化 |
| 闭式随机模型 | [[Sparing-Strategies-MLSys26]] 的 CETT 分解 | 托盘/机架 MTBF、MTTR、checkpoint 周期 | 与同假设仿真误差 **<1%** | 相关故障、非指数修复、并行维度被压缩成一个标量 |
| 算子微基准 + 插值 | [[LLM-Deployment-Configurations-MLSys26]] | 每类硬件上按 shape 实测 GEMM/attention/AllReduce/AlltoAll，单卡 10 万条以上 | 估计延迟通常落在 **±5%** 内 | P99 尾部（网络抖动）；剪枝后的子空间之外 |
| 混合后端 + 优先级回退 | [[Charon-MLSys26]] | profiling 引擎 → prediction 引擎（随机森林） → analytical 引擎逐算子回退 | 端到端 **<5.35%**、大规模训练 **<3.74%** | 形状滑出 profiling 数据库后精度断崖 |
| 在线 profile 外推 | [[FlexTrain-MLSys26]] 的 DAG 建模 | 训练中逐节点记耗时与显存增量，按新 stage 划分重新聚合 | 与实测加速比高度吻合（作者口径） | 「层耗时与 PP 度无关」在每卡只剩一层时失效 |
| 代理模型 + 结构先验 | [[BOUTE-MLSys26]] 的多目标贝叶斯优化 | 离线两段式模拟器建「部署 × 负载 → 延迟」表，GP 用加性核 | 3 种 GPU、24 张卡时 **<30 s** 收敛 | 模拟器标定误差（只喂两个标量）；无在线纠偏回路 |
| 单芯片投影 + 通信回填 | [[CatWild-MLSys26]] | 低层 IR 上把通信算子 stub 成 no-op，单芯片实测，通信时间由 ML 模型回填 | 目标误差约 **5%**（作者设的可用线） | 大拓扑的电压/散热、哑输入下值相关算子、VLIW bundling |

两条结构性观察：

- **精度不来自公式，来自锚点**。[[Charon-MLSys26]] 把这一点做成了架构：同一形状第二次出现就命中 profiling 库，因此在库内它比任何解析模型都准；而一旦滑出库，就落回解析引擎——于是「端到端 5.35%」这个数字隐含「形状命中率足够高」这个前提（§4.4）。
- **「越多算力越准」是错的**。[[LLM-Deployment-Configurations-MLSys26]] 的立论相反：算子种类只有几十种、LLM 层间缓存效应弱，因此用实测微基准 + 分段线性插值就能在数分钟内扫完百万配置。**有限算子集是可插值性的前提**，这条判断把「重仿真」与「轻插值」两条路线分开。

---

## 3. 判据与边界

1. **误差要和决策分辨率比，不要和 0 比**。[[CatWild-MLSys26]] 给出的可用性标准最清晰：预测误差应落在「TPU 程序的 run-to-run 波动」与「配置变更带来的提升幅度」之间，约 **5%** 就足以让调优器把候选排对。反过来说，当被优化对象的收益本身只有 5%–15%（graph 级 flag 调优）而预测误差也是 5% 时，**只有排序可信、绝对值不可信**。
2. **归因口径决定了模型能不能变成决策**。[[ML-Productivity-Goodput-MLSys26]] 的 Program Goodput 刻意不用传统 roofline，因为逐算子比峰值会惩罚「融合后单算子利用率下降但整体更快」的正确优化；改用**未经编译优化的 HLO 图计算量**当分子，融合改变访存与算子位置但不改变数学计算量。[[CatWild-MLSys26]] 的「chip 节省」则是另一回事——它等于「已用 chip 数 × (加速比 − 1)」，是**归因模型而非观测值**，默认作业不会因变快而扩张。
3. **闭式模型能排序、不能给绝对值**。[[Sparing-Strategies-MLSys26]] 的结论是 72 加 8 张块内备用比第二名多 **1.024×**；这个 2.4% 证明的是「模型能排出顺序」，而全部参数（功耗增益 9%、MTBF 20K/10K 小时、MTTR 24 小时）都是作者声明不反映真实系统的假设值。**读这类论文时，1.024× 不是收益，是方法的可行性证据。**
4. **模型的适用边界写在它的输入里**。[[FlexTrain-MLSys26]] 假设「层节点耗时与 PP 度无关」，在 PP 度接近层数、每卡只剩一层时这个假设与「通信被计算掩盖」同时失效；[[Charon-MLSys26]] 的重叠模型是**用 profiling 拟合的放缓因子**，因此对已见过的重叠结构准、对新调度形态外推弱。
5. **精度报告只给均值是不够的**。模拟器的使用者真正关心的是「这个配置会不会 OOM、会不会超 SLO」——这是尾部问题。[[Charon-MLSys26]] 的显存预测给出 +0.39% / +0.29% / −0.03% 三组漂亮数字，但只在一个 MoE 配置上验证，样本量为 1；[[LLM-Deployment-Configurations-MLSys26]] 则直接声明工具的目标是预测中位数与均值，P99 因网络抖动不可靠。
6. **模型的可复现性取决于输入是否标准化**。[[Chakra-MLSys26]] 走的是另一条路：不复刻系统，而是定义一份极简执行迹 schema（五个强制字段 + 三类语义 + 任意扩展的 attribute），每个 NPU 一条迹，代价是**全局调度无法表达**。它把「谁生成输入」这件事从各家论文的私有脚本变成可交换产物；[[Charon-MLSys26]] 恰恰把「吃迹」这种预处理当成要消除的可用性负担，两者是同一问题上「标准化输入」与「消除中间产物」的两种取向。

---

## 4. 模型不该被用的三种时候

1. **当被优化量的方差比收益还大**。[[BOUTE-MLSys26]] 的全部决策建立在一个只喂「有效算力吞吐 + 可达 HBM 带宽」两个标量的模拟器上，批次动态、KV 显存压力、卡间争抢都不在里面，且没有在线纠偏回路；它的优势靠离线库与结构先验（S1–S5）撑起来。
2. **当正确性维度不在模型里**。[[CatWild-MLSys26]] 约 **20%** 的训练 chip-time 主动 opt-out，主因是「担心数值稳定性」——单个 fused op 的 tile 变更可造成 **2%** 精度损失，而四个这样的变更叠加造成 **20%** 损失，远大于各自影响之和。性能模型对此完全无话可说，于是风险最高的负载退回人工审批。[[DriftBench-MLSys26]] 从另一面佐证：换硬件、换精度、换框架会在权重与输入冻结时改变输出，math 负载上 **16.74%** 翻转、code 仅 **0.09%**——**一个更快的配置也可能是一个语义不同的系统**。
3. **当模型的输入分布已经变了**。[[Charon-MLSys26]] 的 prediction 引擎训练自自家 profiling 库；库外精度断崖（解析引擎在 FlashAttention-3 上 MAE **31.84%**）。相似地，[[LLM-Deployment-Configurations-MLSys26]] 的五个 case study 全部基于模拟，作者自己限定结论为「方向性指引」。

## 5. 关联

- [[Model-Parallelism]]：并行策略从「训练配置」变成**搜索变量**，[[Charon-MLSys26]] 把 TP/SP/EP/PP/DP 实现成可顺序叠加的图 pass，[[HetRL-MLSys26]] 则把「模型内并行 + 设备放置」合成一个五级搜索，代价模型是判据来源。
- [[Compute-IO-Overlap]]：重叠是建模里最难的一维——它既不是纯计算也不是纯通信，[[FlexTrain-MLSys26]] 用 DAG + 在线 profile 处理 PP 气泡，[[Charon-MLSys26]] 用「比例放缓因子 + 带宽感知」两档近似。
- [[LLM-Serving]]：[[LLM-Deployment-Configurations-MLSys26]] 把部署选型做成受限优化（保 SLO 最大化吞吐），[[BOUTE-MLSys26]] 把它扩成「路由 + 部署」联合决策并输出 Pareto 前沿，两者共同说明服务侧的建模目标是**多目标前沿**而不是单点最优。
- [[ML-Compilers-and-Kernels]]：[[CatWild-MLSys26]] 让编译器质量从静态产物变成可运维服务——建模在这里不是离线分析工具，而是**投递回路的一部分**（指纹配置库 + validator）。
- [[Cloud-Production-Operations]]：机队级的效率归因（[[ML-Productivity-Goodput-MLSys26]] 的 SG × RG × PG）与集群建设期的备件决策（[[Sparing-Strategies-MLSys26]] 的 CETT）都把模型当决策工具而非论文产物。
- [[MoE]]：[[MoE-Serving-Tax-MLSys26]] 的成本分解与 [[LLM-Deployment-Configurations-MLSys26]] 的建模输入互补——一个给分量，一个给搜索。
- [[NCCL]] 与 [[GPU-Collective-Communication]]：[[Charon-MLSys26]] 的分层链路中心模型不套理论峰值，而是用标定的逐跳延迟与有效带宽把集合通信拆成链路级传输，这让「环 vs 树」「Ring / Switch / Mesh」成为模型参数而非隐含假设。
