---
type: paper
title: PAMOS：超越目标放置的大规模统一多目标路径感知离线虚拟机调度
full_title: "Beyond Target Placement: Unified Multi-Objective Path-Aware Offline VM Scheduling at Scale"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857123.pdf]]"
source_md: "[[3828523.3857123.md]]"
tags: [vm-scheduling, offline-scheduling, live-migration, cloud-computing, multi-objective-optimization, numa]
updated: 2026-11-29
---

# PAMOS：超越目标放置的大规模统一多目标路径感知离线虚拟机调度

> **原题**：Beyond Target Placement: Unified Multi-Objective Path-Aware Offline VM Scheduling at Scale

## 核心问题与洞察

在线虚拟机（VM）调度器（通常采用 Filter–Scorer 架构，如 Protean、Fundy、Borg）为保证毫秒级创建响应而牺牲全局最优性。随着不同生命周期 VM 的异步释放与物理机（PM）上下线，集群持续累积资源碎片、负载热点与打散违规，形成**放置债务（placement debt）**（§1、§2.1）。离线调度（rescheduling）通过批量热迁移（live migration）全局重整 VM 布局，是偿还放置债务的核心手段——在数千台 PM 的调度域中，将装箱密度（packing density）提升 1 个百分点即可释放数十台 PM，带来数百万美元的年化成本节约（§1）。

然而，构建生产级大规模离线调度系统面临三大核心挑战（§1–§2）：

1. **异构业务目标的统一建模（§1、§2.2，图 1）**：离线调度需同时服务打散容灾（dispersion，限制同租户单机共置 VM 数以控制爆炸半径）、亲和/反亲和（如共置相同生命周期 VM 以抑制后续碎片、分散高负载 VM）、整机腾空整并（consolidation）等几十种跨 PM、VM、VM–PM 与 VM–VM 关系的规则，并精确适配 NUMA 拓扑。这些需求由多团队独立提出，极易冲突或重复。
2. **分钟级 SLO 下的工业级规模求解（§1、§2.3）**：生产域可达数万台 PM、数十万台 VM；由于在线调度持续改变集群状态，规划耗时过长会导致方案失效，因此求解必须满足分钟级 SLO，直接排除了通用混合整数规划（MIP）求解器。
3. **迁移路径可达性被长期忽视（§2.3，图 2）**：主流方案采用“先求目标布局、再做路径构造（path construction）”的两阶段范式，隐含假设“合法的目标布局必定可达”。但在热迁移预拷贝（pre-copy，释放源端前目的端必须先有足够空间）、**单次任务内每台 VM 至多迁移一次**（防止连续迁移引发业务抖动）、总迁移预算上限 $K$ 及每一步中间状态均合法的生产约束下，合法目标布局往往不可达——典型失效模式包括**迁移死锁**（两台满载 PM 上的 VM 互换）、**禁止中继接力**（借道空闲 PM 会导致同一 VM 迁移两次）和**失败雪崩**（一个迁移受阻导致后续依赖它的腾挪连环失败）。

**核心洞察**：离线调度不应将目标布局计算与迁移序列规划割裂，而必须采用**端到端迁移路径生成（end-to-end migration-path generation）**——在统一的加权代价最小化模型之上，由算法联合决策迁移对象、目标位置与时序拓扑顺序，确保每一步中间状态与全局迁移约束天然成立（§1、§2.3）。

## 核心设计

PAMOS 采用**建模（Modeling）→ 求解（Solving）→ 评估（Evaluation）**三阶段流水线（§3，图 3），支持多配置求解器并行执行与自定义求解器插拔。

### 1. 统一多目标建模框架与声明式 DSL（§4）
- **两级拓扑抽象与四类硬约束（§4.1–§4.2）**：PM 抽象为 Box（$\langle id, R^{overall}, R^{node}, N \rangle$），VM 抽象为 Item（$\langle id, R^{overall}, R^{node}, n_{node}, \text{migratable}, box_{cur}, nodes_{cur} \rangle$），显式区分整机共享资源（网络带宽、存储 I/O）与每 NUMA 节点资源（CPU、内存）。约束系统涵盖资源维度、互斥关系（Item–Box 与 Item–Item）、迁移控制（单 VM 至多迁一次、总步数 $\le K$、不可迁 VM 锁定）和合法拓扑放置；求解器绝不引入新违例，历史遗留违例则转化为高代价惩罚以推动修复。
- **五类可组合 Cost 形式（§4.3）**：借鉴“力学排斥/吸引”直觉（正 Cost 促分离、负 Cost 促共置），将所有异构业务目标统一为单一加性 Cost 最小化问题：
  $$\min_{\pi} \sum_{b \in \mathcal{B}} C_{use}(b)\cdot \mathbf{1}[I_b \neq 0] + \sum_{i \in \mathcal{I}}\sum_{b \in \mathcal{B}} C_{ib}(i, b)\cdot \mathbf{1}[i \in I_b] + \sum_{b \in \mathcal{B}}\sum_{i, j \in I_b} C_{mix}(i, j) + \sum_{i \in \mathcal{M}} C_{mig}(i) + C_{vio}(\pi)$$
  五个分量（Use Box、Item–Box、Item–Item、Migration、Constraint Violation）的局部可分解性使得单次迁移仅需增量更新受影响对象的局部代价（§4.3）。
- **声明式 DSL 与规则治理平台（§4.4–§4.5，图 4、表 1）**：提供 `to <target_type> ... <action> when <condition> end to` 语法，并支持分支、循环与集合运算；表 1 统计的 10 类高频生产规则均仅需 3–10 行代码。线上规则平台统一管理来自 10 个独立团队的 200 多条活跃规则，提供版本控制、灰度发布/回滚、AST 编译缓存（一次编译随处运行），以及基于内存数据库与 ORM 的统一数据引擎（数秒内加载数亿条元数据生成标准 JSON 问题文件）。
- **基于 Tag 的压缩表示（§4.6）**：针对直接存储全量关系矩阵所需 $O(|\mathcal{I}||\mathcal{B}| + |\mathcal{I}|^2)$ 空间的瓶颈，PAMOS 将共享相同规则条件的对象归约为规则派生 Tag（$t_I, t_B \ll |\mathcal{I}|, |\mathcal{B}|$），仅存储 Tag 间关系矩阵与对象-Tag 归属，将空间复杂度降至 $O(t_I t_B + t_I^2) + O(|\mathcal{I}| t_I + |\mathcal{B}| t_B)$。

### 2. 路径感知的启发式求解算法（§5，算法 1–3）
主循环围绕**关键 Item 召回排序 → 主动/被动协同迁移 → 路径修复**推进：
- **六路召回与收益密度排序（§5.1）**：分别从 3 个约束违例维度与 3 个布局代价维度召回高贡献候选集合 $\mathcal{I}_{key}$，计算单位紧缺资源预期收益（potential score）$\Phi(i) = \frac{1}{S_{res}(i)}\big(\Delta C_{ib}(i) + \Delta C_{mix}(i) + \Delta C_{res}(i) + \Delta C_{use}(i) - C_{mig}(i)\big)$ 并降序排列，优先迁移“小体积、高收益”的 Item。
- **主动迁移（Active Migration，§5.2，算法 2）**：采用无超参 z-score 标准化评分的 Filter–Scorer 策略，直接在当前状态寻找资源与互斥均合法的 Box：
  $$S_{active}(i, b) = \hat{S}_{cos}(i, b) + \hat{S}_{gap}(i, b) + \hat{S}_{cost}(i, b)$$
  同时在候选 Box 内枚举合法 NUMA 节点组合并叠加节点级评分，选出最优目的地。
- **被动迁移与递归腾挪（Passive Migration，§5.3，算法 3）**：当主动迁移无合法 Box 且剩余搜索深度 $l > 0$ 时，筛选“扣除不可迁 VM 后最大潜在容量足够”的 Box，按 $S_{passive}(i, b) = \hat{S}_{gap}'(i, b) + \hat{S}_{cost}(i, b) + \hat{S}_{yield}(b)$ 排序（$S_{yield}$ 为该机可迁 VM 平均 $\Phi$，偏好顺带释放高价值 VM 的节点）。随后用 **expand–contract** 策略挑选局部最小让位集合 $\mathcal{I}_{yield}$，以深度 $l-1$ 递归触发 `Migrate`；任一驱逐失败即原子回滚状态快照与路径序列。
- **路径修复（Path Repair，§5.4）**：将局部合法的原始移动序列 $\pi_{raw}$ 修正为全局可行路径 $\pi$：（1）**路径合并**，将同一 Item 的中继链路 $b_0 \to b_1 \to \dots \to b_k$ 合并为单次直达迁移 $b_0 \to b_k$，并通过拓扑排序检测极罕见（$<1\%$）的循环依赖，将环中代价最低的 Item 重定向至第三方 Box 破环；（2）**收益校验与预算截断**，按起源代价维度分组校验净收益（回滚 $\Delta \mathcal{E}_g \le 0$ 的分组），并在达到全局迁移预算 $K$ 时截断。

### 3. 三级工业规模加速机制（§5.5）
1. **早停（Early Stopping，§5.5.1）**：按 $\Phi(i)$ 降序遍历时，若连续迁移失败次数达到 $\lceil \alpha \cdot |\mathcal{I}_{key}| \rceil$（默认 $\alpha = 3\%$），提前终止搜索。
2. **SVD 向量化 Cost 计算（§5.5.2，图 5、表 2）**：离线对 Tag 矩阵 $M, N$ 做截断奇异值分解（默认维度 $d=50$，对超过 99% 的生产任务精确无损），构造类似 Query–Key 注意力的嵌入矩阵（$Q_{II}, K_{II}, Q_{IB}, K_{IB}, K_{IIB} = H K_{II}$）。在线查询任一 Item–Box 对的代价从 $O(t_I t_B + t_I^2)$ 降为两次 $O(d)$ 向量内积，每次迁移仅需对源/目的 Box 的 $K_{IIB}$ 行做两次 $O(d)$ 向量加减，空间复杂度为 $O((|\mathcal{I}|+|\mathcal{B}|)d)$。
3. **层级缓存（Level Cache，§5.5.3，命题 5.1）**：为每个 Item 记录已知最小可行搜索深度 $l_{min}(i)$；若在深度 $l$ 失败则更新 $l_{min}(i) \gets l+1$，后续剩余深度 $l' < l_{min}(i)$ 时直接剪枝跳过，将最坏递归复杂度从 $O(|\mathcal{I}|^l \cdot |\mathcal{B}|\log|\mathcal{I}|)$ 摊还降至 $O(l \cdot |\mathcal{I}| \cdot |\mathcal{B}|\log|\mathcal{I}|)$。

## 关键证据

论文基于阿里云公有云真实生产环境采集的 **631 个调度问题**（规模 20–9,000 PM、50–80,000 VM；VM 规格 1 至数百 vCPU，中位数约 4 核；内存 1 GB 至数 TB，中位数约 16 GB；图 6）、Intel Xeon + 64 GB 内存实验平台（默认 $l=1, \alpha=3\%$），以及 8 年生产部署数据完成全面验证（§6）：

| 评估维度 | 实验设定与基线 | 核心量化结果 | 归因与出处 |
|---|---|---|---|
| **与 MIP 理论最优对比** | 使用 MindOpt 求解器（超时 6 h），对比 Standard MIP（仅求终态+最强保目标路径构造）与 Path-aware MIP | `10×70` 规模：Standard MIP 终态降本 100% 经路径构造跌至 **25.3%**（耗时约 30 min）；Path-aware MIP 达 **80.6%**（耗时约 3 h）；PAMOS 仅用 **0.31 s** 达到 **78.2%**（Path-aware 最优解的 **97.0%**，提速 4 个数量级）。`30×400` 规模 Path-aware MIP 超时，Standard MIP 跌至 **21.4%**，PAMOS 用 **0.52 s** 达 **73.1%**；`50×600` 仅 PAMOS 在 **0.77 s** 完成 | 证明两阶段 MIP 在路径可行性下损失巨大，而 PAMOS 在可精确验证规模下逼近路径感知理论最优（§6.2, 表 3） |
| **631 个生产问题基线对比** | 对比 3 种两阶段启发式（`BFD`、`Partitioned MIP`、`Box-centric Greedy` + 路径构造）与 1 种端到端贪心（`Greedy Migration`） | 两阶段方法终态降本可达 PAMOS 的 110.4%（`Partitioned MIP` 因切分全局关系仅 94.1%），但路径构造后仅保留 **10.3%–13.6%** 提议迁移，实际路径感知 Cost 降幅坍塌至 PAMOS 的 **14.7%–20.3%**（`Partitioned MIP` 最差且耗时 578 s 为 PAMOS 40 s 的 14×）；`Greedy Migration` 路径保留率 100% 且达 PAMOS 的 **79.2%** | 直接印证端到端路径生成优于两阶段范式；PAMOS 的 $\Phi(i)$ 排序与被动迁移补齐了相对简单贪心的剩余收益差距（§6.3, 图 7） |
| **端到端求解时间与 SLO** | 631 个生产问题全量求解（含最大 9,000 PM × 80,000 VM） | 绝大多数任务在 **100 s** 内完成，全量均在 **500 s** 内完成 | 全面满足分钟级生产 SLO（§6.1, 图 6） |
| **消融与参数敏感性** | 逐一关闭加速模块/评分策略及调节 $l, \alpha$ | 关闭 Level Cache 耗时从 40 s 飙升至 **814 s**（约 20× 加速，仅损失 2.5% Cost 降幅）；关闭向量化耗时增至 **120 s**（约 3× 加速）；关闭 Item 潜力评分耗时 **4×** 且迁移数增 **70%**；关闭主动 Box 评分 Cost 降幅跌至 **52.5%**；$l=0 \to 1$ 增效 **16.7%**，$l=1 \to 2$ 仅增 **4%**；$\alpha=3\%$ 以 **40%** 耗时获取 **94.5%** 收益 | 各加速组件与评分策略均为精度-时延 Pareto 前沿关键支柱（§6.4, 图 8, 表 4） |
| **生产部署与 1 年轨迹回放** | 阿里云数百调度域连续 1 个月每日任务实测；1 年真实在线请求轨迹高保真仿真回放 | 生产单月日均同时提升三大相互制约指标：装箱密度 $\rho$ **+1.41 pp**、打散合规率 $\gamma$ **+0.12 pp**、生命周期聚集密度 $\rho_{lc}$ **+0.97 pp**；1 年回放中每日稳定优于纯在线调度，平均装箱密度领先 **+1.10 pp** | 验证了多目标模型协调冲突目标的能力，以及通过离线调度持续修复日常累积放置债务的长期复利价值（§6.5, 图 9–10） |

## 隐含假设与批判性分析

- **静态快照规划与在线并发漂移的博弈（§7.1 Lesson 2、§7.3）**：求解器基于静态集群快照运行，但在线 VM 调度每秒都在修改集群状态。PAMOS 通过把涉及在途计划的 PM 标记降权来抑制在线写入碰撞，使生产执行成功率超过 **90%**，但仍无法彻底消除并发变更导致的中间态失效与局部连锁阻断；这一局限决定了系统必须在极短时间窗内完成规划并快速下发。
- **Level Cache 的近似假设与潜在误剪枝（§5.5.3、§6.4）**：Level Cache 隐含假设“在早期状态深度 $l$ 无法迁出的 Item，在后续局部迁移改变集群状态后仍需 $>l$ 深度”。作者指出单次运行通常移动不到 5% 的 Item、且生产深度限制在 $l \le 2$ 并辅以同构 VM 替代，使实测收益仅差 2.5% 却换取约 20× 提速；但若遇到局部资源大幅重排的高置换任务，该启发式缓存可能错失因邻居腾挪而新解锁的迁出路径。
- **DSL 易用性背后的多团队权重治理成本（§7.1 Lesson 3）**：统一加性 Cost 模型让业务方用不到 10 行代码就能上线新规则，却把复杂性转移到了**全局权重治理**上。由于 10 个团队的 200 多条规则共用单一目标函数，生产中必须依靠“按优先级分层且相邻层级拉开数量级差距 + 路径事后归因 + 仿真黑盒调参 + 灰度与回滚”等重运维机制维持系统可预期性。
- **理论最优性边界与被动搜索深度权衡（§6.2、§6.4、§7.3）**：达到 Path-aware MIP 最优解 97.0% 的结论仅能在 `10×70` 小规模下验证，工业规模下的绝对最优差距未知；同时由于生产默认 $l=1$，需要 2 步以上复杂级联置换才能解开的深层死锁会被主动放弃。此外，DSL 为保持简洁故意禁止在单次运行内表达时变状态（§7.3）。
- **与外部生产系统的对比边界（§6.3、§8）**：因现有系统（如 Rebalancer、DCM、Wrasse）在目标定义、约束颗粒度（如每 VM 单次迁移上限与 NUMA 拓扑）上不完全对齐，评估主要在作者复现的统一框架基线上进行，未直接运行第三方开源代码做端到端基准测试。

## 关联脉络

- **大规模集群管理与声明式调度**：承接并拓展了 Borg、Twine、Protean、Fundy 等在线调度之后“离线债偿”的闭环；相较于使用通用 MIP 的 DCM、使用 GPU 并行的 Wrasse 以及 Meta 的 Box 中心局部搜索框架 Rebalancer（其 `MinimizeMovementSpec` 仅限制总迁移数而非单 VM 迁移上限，且难以表达全连接 Item–Item 与 NUMA 约束），PAMOS 开创了面向全连接关系与硬路径约束的 Item 中心端到端路径规划。
- **虚拟机重配置与迁移规划**：不同于 Entropy、BtrPlace（仅解可达性或目标重配置）以及 CQNCR（在给定初/终态下后置优化迁移顺序），PAMOS 将目标决策与迁移时序编排合二为一。
- **生命周期感知调度协同**：与关注在线生命周期预测放置的 LAVA 及同一团队后续工作 [[DVLA-OSDI26|DVLA]]（OSDI '26，动态应对生命周期分布漂移）形成“在线预防 + 离线修复”的互补体系（§2.2、§8）。
- **关联概念**：VM-Scheduling、Live-Migration、Cluster-Scheduling、Multi-Objective-Optimization、NUMA-Aware-Scheduling、Bin-Packing。
