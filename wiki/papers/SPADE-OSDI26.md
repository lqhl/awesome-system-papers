---
type: paper
title: SPADE：面向时变外部信号的 DAG 调度与动态供给联合决策
full_title: "SPADE: Signal-Aware DAG Scheduling and Dynamic Provisioning for Data Processing Clusters"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-lechowicz.pdf]]"
source_md: "[[osdi26-lechowicz.md]]"
tags: [dag-scheduling, carbon-awareness, cluster-provisioning, spark, online-algorithms]
updated: 2026-11-30
---

# SPADE：面向时变外部信号的 DAG 调度与动态供给联合决策

> **原题**：SPADE: Signal-Aware DAG Scheduling and Dynamic Provisioning for Data Processing Clusters

## 核心问题与洞察

数据中心的可算力供给正越来越多地由**集群外部信号**决定：电网碳强度、电价、可用功率、水耗（§1）。这类信号逐小时甚至逐分钟波动，而传统集群调度器隐含假设「资源供给稳定」，只优化 makespan 或吞吐。批式数据处理（Apache Spark）是天然的调节对象——它对延迟不敏感，却占据可观的计算份额；但它以**DAG（前驱约束任务图）**形式表达，这带来一个纯 provisioning 方案无法处理的耦合：在高信号期推迟一个任务，若该任务位于关键路径，则下游整条流水线一起停摆（§1，§2.2）。

作者把问题定义为三维权衡（图 1）：(i) makespan/JCT，(ii) 由外部信号定义的次级目标（碳排、能耗成本、功率过载），(iii) 与 DAG 结构的耦合粒度。第三维不是自由参数——黑盒地推迟/缩容整作业实现简单，但在 (i)(ii) 上双输；细粒度任务级决策必须与 DAG 结构深度结合。论文的关键论点是：**调度与供给必须联合决策**，而非「在现成 DAG 调度器外套一层信号感知 provisioning」（§1，§3.2，§5.4）。

作者给出信号感知 DAG 执行应满足的三条性质（§2.2）：
1. 信号波动小（$s_{\min}$ 与 $s_{\max}$ 接近）时，stretch factor 应接近 1（不因信号牺牲性能）；
2. 信号波动大时，stretch factor 必须有界——即系统不会无限等待更好的信号。已有工作（CarbonScaler 等）用逐作业 deadline 实现这一点，但在多租户批式集群中，若多个 deadline 相近的作业同时到达，任何调度都无法全部满足（§2.2）；
3. 高信号期仍须依据 DAG 结构优先执行瓶颈任务，而非一概停摆。

**核心洞察**：不需要为每个作业指定 deadline，只需把「任务在 DAG 中的相对重要性」与「当前信号值」通过一个**指数阈值函数**结合，就能同时满足上述三条性质。指数形式并非随意选择，而是来自 online search / one-way trading 的最优保留价格曲线（§3.1，[22]）：重要性低的任务相当于「第一批单位」，只在信号极差时才推迟（因为推迟它有拖累下游的风险）；重要性高的任务相当于「最后一批单位」，几乎在任何信号下都放行。

## 核心设计

### 1. 相对重要性与信号阈值（§3.1，图 2）
SPADE 把已有 DAG 调度器（Graphene、Decima 等）输出的**分数/概率分布** $D(t)=\{p_{v,t}: v\in A_t\}$ 当作黑盒输入（Def. 3.1），只验证一个假设：高分任务大致对应 makespan 意义上的瓶颈任务。基于此定义相对重要性（Def. 3.2）：

$$r_{v,t} = \frac{p_{v,t}}{\max_{u\in A_t} p_{u,t}} \in (0,1]$$

并按用户给定的信号感知度 $\alpha\in[0,1]$ 用阈值函数 $\Psi_\alpha(r)$ 过滤：

- 采样（而非取 argmax）一个候选任务 $v$；若 $\Psi_\alpha(r_{v,t}) \ge s(t)$ **或集群当前无忙碌 executor**，则派发；否则 idle 到下次调用（算法 1，第 5–10 行）。
- 采样是设计要点：argmax 的相对重要性恒为 1，而 $\Psi_\alpha(1)=s_{\max}$，于是策略永不推迟任何任务。采样让低分任务按概率被考虑，在低信号期机会性地占用空闲容量，同时保证瓶颈任务不被饿死。
- 「无忙 executor 则强制派发」是进度保证，可推广为「至少 $\beta$ 比例的集群始终运行」，$\beta$ 越大越偏吞吐、越小越激进推迟。

**理论保证**（§3.1，附录 B.1）：给定任意信号与 $K$ 个 executor，stretch factor 上界为 $1+\mathrm{exp\_defs}(\alpha,s)\cdot K/2^{1/K}$，其中 $\mathrm{exp\_defs}(\alpha,s)\in[0,1]$ 是信号 $s$ 与参数 $\alpha$ 下的期望推迟任务比例。两端锚点很干净：$\mathrm{exp\_defs}(0,s)=0$（$\alpha=0$ 完全恢复底层调度器的 makespan），$\mathrm{exp\_defs}(\alpha,s)\le 1$（$\alpha=1$ 时上界仍有限）。这条界是该文相对大量启发式碳感知系统的主要理论增量。

### 2. 与 Spark 的集成：并行度即供给旋钮（§4.1）
在 Spark-on-Kubernetes 中，供给不是「改机器数」而是**改 stage 并行度**：每次 stage 被调度时重设并行度上限

$$P' = P\cdot\min\big(\exp(\alpha(s_{\min}-s(t))),\ (1-\alpha)\big)$$

其中 $P$ 是底层调度器原定上限。$s(t)\to s_{\min}$ 时上限为 $(1-\alpha)P$，$s(t)$ 升高时指数收缩到 1。实现包含三部分：kube-scheduler 插件（在专用 namespace 内决定哪个 Spark 应用获得资源，不改默认调度器）、改过的 Spark（应用在选下一个 stage 前与 SPADE 通信）、以及来自外部 API 的信号与集群/作业状态采集。**关键是推迟以 idle executor 而非抢占的方式实现**，因此无迁移、无重算代价。

### 3. SAP 消融：把 provisioning 单独拿出来（§3.2，图 4）
SAP（Signal-Aware Provisioning）用离散阈值集 $\{\theta_i\}_{i\in R}$ 把当前信号直接映射为可用 executor 配额 $r(t)=\arg\max_{i\in R}\{\theta_i:\theta_i\ge s(t)\}$，$R=\{B,\dots,K\}$，$B\ge1$ 为最小配额（保证进度）。配额**无抢占**执行：只在 executor 空闲且忙碌数小于配额时才允许新派发。SAP 可套在任何现成调度器上（FIFO、Weighted Fair、Decima、Graphene），这正是「先 provisioning 后调度」这一朴素分解的具体形态；论文用它在 $(\text{carbon},\text{makespan})$ 平面上证明该分解被 SPADE 严格支配。SAP 的并行度设为 $P'=P\cdot r(t)/K$。

### 4. 评估环境（§4.2，§5.1）
两套环境：Chameleon Cloud 上 51 台 `m1.xlarge`（8 vCPU / 16 GB）VM 组成 Kubernetes v1.31 + Spark v3.5.3 原型，1 台控制面 + 50 worker，每 worker 2 个 executor，共 **100 executor**（每 executor 4 vCPU / 7 GB），单作业上限 25 executor；以及 Mao 等人 [53] 的高保真 Spark standalone 模拟器（运行时间误差 < 5%），用于跑完整信号轨迹（碳轨迹为 3 年小时级数据，功率轨迹为 2019 年 5 月、8 个生产集群、5 分钟粒度）。$s_{\min}/s_{\max}$ 由 **48 个时间槽**的前瞻预测窗口取最大最小值。工作负载为 TPC-H（2/10/50 GB，单 executor 平均 180/386/1261 s）与 Alibaba 生产 DAG（平均 66 节点，单 executor 平均 7989 s，按 1/60 缩放后约 2.2 分钟），Poisson 到达，平均间隔 30 真实秒（碳实验中因 1 分钟真实时间折算 1 小时模拟时间而对应 30 分钟）。基线：Spark/K8s 默认 FIFO、Decima（训练 20000 epoch）、Weighted Fair、Graphene、GreenHadoop，以及 SAP-FIFO / SAP-WeightedFair / SAP-Decima / SAP-Graphene。

## 关键证据

| 指标（原型，6 条碳轨迹平均，表 2） | SPADE-Decima ($\alpha{=}0.5$) | SAP-Default ($B{=}20$) |
|---|---|---|
| 碳排相对 default | **−32.9%**（相对 Decima −32.1%） | −24.7% |
| makespan 相对 default / Decima | +1.3% / +12.4% | 明显更高 |
| JCT 中位数 vs default / Decima | +7.8% / +11.8% | 更大 |
| JCT P95 vs default / Decima | +45.4% / +59.6% | **+223% / +254.4%** |

- **模拟器全局结果（表 3）**：碳信号下 SPADE-Decima 相对 Decima 降碳 **23.1%**、相对 FIFO 降 **39.7%**；SPADE-Graphene 相对 Graphene 降 **25.7%**、相对 FIFO 降 **40.1%**。SAP 在 FIFO 上降 22.7%、Weighted Fair 上 25.1%，但套在 Decima 上只有 **14.5%**、Graphene 上 **22.1%**——即 DAG 感知调度器已经把「该先跑谁」做对了一部分，粗粒度配额在它们之上几乎无事可做，这是联合决策必要性的直接证据。
- **功率信号（Google 轨迹）**：SPADE-Graphene 把功率过载相对 Graphene 降 **26.5%**、相对 FIFO 降 **51%**；SPADE-Decima 相对 Decima 降 **17.7%**、相对 FIFO 降 **43.9%**。
- **makespan 代价极小**：模拟器中 SPADE 平均只比 FIFO 差 **4.5%（Decima 打分）/ 1.1%（Graphene 打分）**，即相对其打分器仅 +7.7% / +2.9%。原型中相对 default 仅 +1.3%。代价主要集中在**尾延迟**（P95 JCT +42.7% / +35.8%，中位数仅 +6.7% / +2.3%），符合「高信号期到达的作业要等」的预期。
- **Pareto 支配（图 13，DE 碳轨迹，50 作业）**：在碳节省 35–45% 区间，SPADE 的 makespan 只增加 **7.9%（Decima）/ 1.2%（Graphene）**，而 SAP 需要 **42.7% / 17.7%**；反过来在 makespan 增加 0–10% 区间，SPADE 碳节省 **35.6% / 52.4%**，SAP 仅 **20.1% / 24.8%**。$(\alpha,B)$ 各取 10 档共 20 组配置，SPADE 的散点严格位于 SAP 与基线拟合曲线之下。
- **信号越波动收益越大（图 9、图 14）**：在变异系数最低的 ZA（以煤电为主）降碳收益最小，SPADE 甚至不推迟任务；CAISO（光伏占比高、白天与夜间碳强度差异大）收益最大。这与「信号波动是我的机会」这一前提一致，也是本文相对静态碳感知方案的可解释性优势。
- **代价可调**：$\alpha$ 从 0 到 1 单调地在 makespan 最优与信号最优之间插值，$\alpha=0$ 精确退化为底层调度器；作者谨慎地只说它「在观测到的支配前沿上平滑插值」，**不声称**与真实 Pareto 前沿重合（NP-hard 使解析答案不可得）。

## 隐含假设与批判性分析

1. **「打分器能识别瓶颈」是不可验证的继承假设**：SPADE 把 Decima/Graphene 当黑盒，并依赖「高分 = makespan 瓶颈」。若打分器本身在异构 stage 上判断失误（例如 Decima 只在 Poisson 到达 + TPC-H/Alibaba 分布上训练 20000 epoch），相对重要性 $r_{v,t}$ 就会把错误的结构信息放大成错误的推迟决策——而论文的消融只对比「有无结构」，没有对比「结构判断错误」这一失败模式。对高度不规则的生产 DAG（如动态生成、stage 数量方差极大），这一假设最脆弱。
2. **收益集中在结构非平凡的 DAG 上，对「扁平」作业几乎无效**：作者自己承认（§5.4 末），当作业的 ready task 几乎同时可用、或实质上退化为单 stage 时，瓶颈概念失去区分度，SPADE 相对 SAP-FIFO 的优势收窄。这意味着论文的 32.9%/51% 是 TPC-H + Alibaba 混合负载的产物；纯 ETL/纯 map-only 或纯短查询集群可能拿不到同等收益。
3. **信号只作为软目标，不构成容量约束**：论文明确区分 signal-awareness 与 signal-adherence（§2.1），把「功率真的被削减」交给另一层执行机制（如 Middlebox）。因此所有实验都在「集群自愿少用资源」的假设下进行，未测试与强制限电/限功率层的交互——而真实部署中最难的恰恰是两层策略互相打架（供给层削到 30%，调度层仍按 $s_{\min}$ 乐观扩张）。
4. **推迟的物理代价被抽象掉了**：SPADE 靠 idle executor 实现推迟，假设「不占资源 = 不耗能 = 无成本」。但在真实集群里，空转的 executor pod 仍占内存与节点，Spark dynamic allocation 的回收延迟（论文还专门提到 K8s 上 dynamic allocation 有挂起 bug，因此每作业限 25 executor）会让「idle」并不真的免费；碳足迹模型 $\text{footprint}(t)=s(t)\cdot E\cdot u(t)$ 也把能量简化为与 executor 利用率线性相关、忽略 DVFS 与空载功耗。
5. **时间压缩放大了可推迟空间**：碳实验把 1 分钟真实时间映射为 1 小时模拟时间（§5.1），使「等到下一个低碳窗口」在真实秒级时间上几乎免费。附录虽做了该缩放的敏感性实验，但这一设定本质上让信号变化相对作业时长非常缓慢；若作业时长远短于信号周期（真实批作业多为分钟级、信号小时级），可推迟的余地将被到达率与队列长度而非信号主导。
6. **多租户公平性只是「继承」而非「保证」**：SPADE 声称保留打分器的公平性，但其论据是「采样引入随机性，直觉上不劣化」。采样 + 信号过滤的复合效应（高信号期低重要性任务被系统性压低，而某些作业的任务恰好整批低分）可能造成跨作业的系统性偏斜，论文没有给出跨作业公平性指标（如每作业 stretch factor 分布）的实测。

## 关联脉络

- **直接前作与对比对象**：CarbonScaler [33]（单作业 + deadline 的碳感知并行度缩放，等价于本文 SAP 的单作业特例）、GreenHadoop [28]（MapReduce 时代的绿色能源匹配，被改造为 DAG 基线）、Middlebox [48]（把电网信号作为广播输入的「信号投递」层，与 SPADE 的 awareness/adherence 分层互补）、Caribou [32]（同时考虑碳信号与 serverless 工作流 DAG，但利用**空间**跨区域差异而非**时间**波动，参见 [[Serverless-Computing]]）。
- **DAG 调度谱系**：Decima [53]（RL + 本文的模拟器与打分来源）、Graphene（打包 + 依赖感知打分，[[Kubernetes]] 生态中的经典对比）、TetriSched 等优先级调度器，以及经典优先级约束调度近似算法 [15,19,20,39]。SPADE 的定位是**正交插件**：任何输出分数分布的调度器都能被它加一层信号过滤。
- **在线算法根基**：one-way trading / online search [22,78] 与 online pause-and-resume [40] 提供了指数阈值函数的来源；SPADE 的贡献是把这条曲线从「单资产买入」推广到「带前驱约束的任务集合」。
- **同批次相关论文**：[[Chai-Serverless-Batch-OSDI26]]（把批作业放进 serverless 以提升共置利用率，同样面对批作业对延迟不敏感这一前提）、[[Li-PowerPlanning-OSDI26]]（硬件生命周期与商业超大规模数据中心的功率规划，对应 SPADE 信号来源的上游）、[[MwaitSched-OSDI26]]（超大规模云中 idle 的真实代价，直接质疑本文「idle 免费」的简化）、[[DVLA-OSDI26]]（面向漂移生命周期的 VM 调度，同属「供给侧时变决策」）、[[LibDSE-OSDI26]]（用推测执行换尾延迟，与 SPADE 的尾延迟代价可对照）。
