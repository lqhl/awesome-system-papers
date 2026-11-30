---
type: paper
title: "FDP-Rocks：面向 RocksDB 的生命周期感知弹性数据放置系统"
full_title: "FDP-Rocks: An Effective Use Case of FDP in RocksDB"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857126.pdf]]"
source_md: "[[3828523.3857126.md]]"
tags: [rocksdb, lsm-tree, nvme-fdp, write-amplification, compaction, ml-for-systems, storage]
updated: 2026-11-29
---

# FDP-Rocks：面向 RocksDB 的生命周期感知弹性数据放置系统

> **原题**：FDP-Rocks: An Effective Use Case of FDP in RocksDB

## 核心问题与洞察

在现代数据中心 SSD 存储中，应用层写放大（ALWA，如 LSM-Tree 在 compaction 过程中常产生 20–30× 的额外写入）与闪存转换层（FTL）垃圾回收（GC）导致的设备级写放大（DLWA）形成叠加，严重拖累持续 I/O 吞吐并加速闪存磨损（§1）。为此，NVMe 2.0 正式纳入弹性数据放置标准 **FDP（Flexible Data Placement，TP4146a）**（§1, §2.1, 图 2）：相比缺乏精确块边界保证的 Multi-Stream SSD 以及要求主机接管 GC 与地址映射的 ZNS，FDP 保留传统 LBA 块接口，通过将物理存储划分为 Reclaim Groups（RGs）与 Reclaim Units（RUs），并向主机暴露逻辑 Placement Handles，使寿命相近的数据物理隔离在各自的 Reclaim Unit Handle（RUH）中，从而将 DLWA 逼近理想值 1.0。

尽管 [[RocksDB]] 已原生支持 FDP（下称 RocksDB-FDP），默认按 LSM-Tree 层级将 SSTable 静态映射至不同 placement handle（$L_0/L_1 \to$ MEDIUM，$L_2 \to$ LONG，$L_3$ 及更深层 $\to$ EXTREME，§2.3），但作者在 WARP 模拟器上的实测表明：**随着写入量与盘面占用率上升，RocksDB-FDP 与事后全知 Oracle 策略之间的 DLWA 差距急剧扩大**（图 1）。测量各层文件生命周期分布发现，几乎所有层级的寿命均跨越 10 秒到数千秒多个数量级且严重重叠——例如在 10–40 秒的窄窗口内，$L_1$ 至 $L_5$ 的文件数分别达到 8,248、1,661、1,770、1,725 与 1,547 个（§2.3, 图 3）。

作者揭示了按层级代理文件寿命失效的三重根源（§2.3）：
1. **非年龄导向的 compaction 选靶策略**：RocksDB 默认的 `kMinOverlappingRatio`（MOR）等策略依据重叠度而非文件年龄选靶，导致深层新建的低重叠文件被提前清理，而同一层的高重叠老文件长期滞留。
2. **跨层被动卷入（passive compaction）**：compaction 选靶仅作用于较浅源层 $L_i$，目标层 $L_{i+1}$ 中 key 范围重叠的文件会被被动卷入并提前结束生命周期，完全无视其所在层级与自身年龄。
3. **归并排序导致的热冷混杂**：compaction 将多个源 SSTable 归并输出为新文件，使同一 SSTable 内同时包含不同年龄与更新频率的 key，进一步破坏层级与寿命的对应关系。

**核心洞察**：FDP 的成效取决于物理 RU 内的**寿命同质性**，而 LSM-Tree 的静态层级既无法捕捉 compaction 驱动的动态生命周期，又会受局部 key 分布漂移影响（§1, §3）。更重要的是，两类预测误判的代价高度不对称：**高估寿命（actual < predicted）** 只会让文件提前失效成垃圾，GC 无需搬移，影响良性；而**低估寿命（actual > predicted）** 会使长寿文件滞留在短寿 handle 的 RU 中，成为 GC 反复搬移有效页的主因（§3.2）。因此，有效利用 FDP 需要**机器学习初始分类**与**运行时主动纠偏 compaction**双管齐下，并以自适应反馈控制动态权衡 DLWA 收益与 ALWA 代价。

## 核心设计

**FDP-Rocks** 在 RocksDB 内部构建了由三大紧耦合模块构成的生命周期感知放置框架（§3, 图 4）：

### 1. 基于 XGBoost 的初始寿命分类放置（§3.1, 图 4）
- **特征工程**：从 50 余项候选应用与结构指标中经 Spearman 相关性分析剔除多重共线性后，提取直接决定 compaction 触发概率的特征：
  - **主动路径特征**：当前层选靶策略评分 `active_score` 及其按层内文件数归一化的相对排名 `active_rank_norm`（如 MOR 下与下一层重叠父文件总大小与自身大小之比）。
  - **被动路径特征**：文件在 $L_i$ 对应较浅层 $L_{i-1}$ 父文件的 `passive_score` 与 `passive_rank_norm`，刻画被上层 compaction 被动波及的概率。
  - **结构与年龄特征**：相邻层重叠数据量（`overlap_with_upper`、`overlap_with_lower`）、序列号年龄（`smallest_sequential`、`largest_sequential`）以及 key 范围跨度（`log10_key_range`）。
- **先建表后推理的启动机制**：为解决“绑定 FDP handle 必须发生在首块落盘前，而完整 SSTable 元数据特征仅在文件生成后才存在”的鸡生蛋矛盾，FDP-Rocks 先在**内存缓冲区**完整构造 SSTable 并执行毫秒级以下的 XGBoost 推理，确定 handle 后再通过 FDP 接口刷入 SSD（§3.1）。以 4 个后台 compaction 线程（目标 264 MB、上限 528 MB SSTable）计，总内存开销通常低于 2 GB；若发生崩溃，数据仍可通过 RocksDB 的 Write-Ahead Log（WAL）恢复。
- **分段离散化与层级特例**：针对典型 7 层 LSM-Tree（$H = 7$ 个物理 handle，$0 \le \text{Handle ID} \le 6$），将连续寿命轴按写入数据量均分为 $H$ 个互不重叠区间并映射至对应 handle，且为每一中间层独立训练 XGBoost 模型。$L_0$（内存直刷，极短寿）固定分配专用热 handle，$L_6$（最深层，极少参与主动 compaction 且纠偏困难）固定分配专用冷 handle。

### 2. 面向低估纠偏的自定义 Compaction 选靶策略（§3.2, 图 4）
由于文件创建时提取的特征会随并发写入和后台 flush 发生时序漂移（temporal staleness），静态预测必然存在误差。FDP-Rocks 为每一层维护一个**最大堆（max-heap）**，按文件当前年龄超出其所属 handle 寿命区间上界的**正寿命余量（positive lifetime margin）**排序。当该层触发 compaction 时：
- 若堆顶文件的正寿命余量超过阈值（默认为所属 handle 总寿命跨度的 **10%**），则**覆盖** RocksDB 原生策略（如 MOR）选出的候选文件，强制优先回收该滞留文件；
- 存活的 key 在重写后由 XGBoost 模型重新分类并迁往更长寿的 handle（例如图 4 中 File A 从 $H_2$ 迁至 $H_5$），从而净化原 handle 的长寿数据污染。该机制与底层选靶策略正交，可无缝适配 RocksDB 全部五种选靶策略（MOR、CS、OLF、OSF、RR）。

### 3. 双模式自适应反馈控制算法（§3.3）
强制覆盖原生选靶可能选出与下层重叠度更高的文件，从而抬高 ALWA。鉴于总写放大 $\text{Total WA} = \text{ALWA} \times \text{DLWA}$，FDP-Rocks 引入执行强度 $I \in [0, 10]$（每 10 次 compaction 中允许执行纠偏选靶的次数，对应 Gear $I$），在每个周期的监测阶段（每档默认 2 秒）通过双模式状态机搜索最优档位，并在执行阶段（基准长度 60 秒）锁定生效：
- **Fast Mode（激活评估）**：仅对比边界档位 $I=0$ 与 $I=10$；若 $I=10$ 相比 $I=0$ 的 DLWA 降幅未达到最小阈值（默认 10%），说明当前负载无纠偏收益，直接锁定 $I=0$ 进入执行阶段。
- **Full Mode（吞吐最优搜索）**：当 Fast Mode 确认存在 DLWA 收益后，在后续周期采样评估 $I \in \{0, 5, 10\}$，以净应用吞吐最高者作为执行期 Gear；若最优为 $I=0$，下一周期退回 Fast Mode。
- **指数退避**：若连续周期选出相同 Gear，执行阶段长度 $L$ 翻倍（$L_{\text{next}} = 2 \times L_{\text{current}}$），最高扩展至基准长度的 8 倍；一旦检测到吞吐下降则立即重置回 60 秒以快速响应负载相变。

## 关键证据

作者在 **WARP**（基于 QEMU/FEMU 的高保真 FDP SSD 模拟器，配置 128 GB 容量、128 MB RU、16 MB SSTable）与真实企业级硬件 **3.84 TB FADU Echo E1.S NVMe FDP SSD**（16.5 GB RU、264 MB SSTable、预填充至 85%）上评估了 FDP-Rocks，对比无 FDP 的 `RocksDB-NoFDP` 与静态层级映射的 `RocksDB-FDP`（均配 7 个物理 handle，§4.1–§4.4）。实验采用两阶段写负载先将盘面推至高占用以触发真实 GC，除合成负载（1.5 亿条 KV 插入）外还使用了训练阶段**未见**的 CloudPhysics 真实生产追踪（`w05`、`w28`、`w11+w12`）：

| 评估维度 | 实验设置与对比基线 | 核心量化结果 | 出处 |
|---|---|---|---|
| **整体最优表现** | 合成与真实负载，对比 `RocksDB-FDP` | 摘要与 §1 报告综合吞吐最高提升 **37%**，DLWA 最高降低 **43%** | Abstract, §1 |
| **不同偏斜度随机写（WARP）** | MOR 策略，$s \in \{0, 0.5, 1.5, 3\}$，盘面 79%→98% | 相对 `RocksDB-FDP` 吞吐提升 **23.0% / 22.6% / 19.3% / 18.1%**；相对 `RocksDB-NoFDP` 提升 **33.1% / 29.4% / 28.3% / 23.7%**（加速幅度为 `RocksDB-FDP` 的 **3.8×–5.3×**） | §4.3, 图 6a |
| **DLWA 与 ALWA 权衡（WARP）** | 均匀分布（$s=0$）vs 高偏斜（$s=3$） | 均匀写 DLWA 降 **19.9%**、ALWA 仅增 **7.9%**；高偏斜写 DLWA 降 **17.7%**、ALWA 增 **10.2%**（高偏斜基线 ALWA 已低至约 6.2）；模型初始放置无 ALWA 代价且贡献约 **20%** 的 DLWA 降幅 | §4.3, 图 1, 图 5, 图 6b–c, 图 6f |
| **空间顺序性敏感性（WARP）** | 连续写块 $C_{\text{size}} \in \{1, 1\text{K}, 100\text{K}, 50\text{M}\}$ | $C_{\text{size}}=1\text{K}$ 时吞吐仍超 `RocksDB-FDP` **20.1%**（超 NoFDP **27.5%**）；到 $100\text{K}$ 与全顺序流时因 trivial moves 本身维持高寿命同质性，控制器动态退回 Gear 0，避免负优化 | §4.3, 图 6d–e |
| **CloudPhysics 真实追踪** | `w05`（弱偏斜弱顺序）与 `w28`（高偏斜强顺序），遍历全部 5 种选靶策略 | `w05` 下在 OLF / OSF 分别超 `RocksDB-FDP` **13.0%** / **12.3%**，CS 下达全局峰值吞吐；`w28` 下 MOR / CS 相对 NoFDP 加速达 **19.2%** / **24.5%**（`RocksDB-FDP` 仅 **5.7%** / **5.6%**） | §4.4, 图 7a–b |
| **相变负载自适应** | 拼接追踪 `w11`（弱偏斜）+ `w12`（高偏斜强顺序） | Phase 1 自动主要驻留 Gear 10 逼近 `FDP-Rocks10`；切换至 Phase 2 后自动切换并驻留 Gear 0 匹配 `FDP-Rocks0` | §4.4, 图 7c |
| **物理 FDP SSD 实测** | FADU Echo E1.S 3.84 TB，7,200 B value，MOR 策略，85% 预填充 | 相对 `RocksDB-NoFDP` 总吞吐提升 **22.3%**（`RocksDB-FDP` 仅 **7.8%**，近 **3×** 收益）且在约 **90%** 利用率即提前释放收益；DLWA 降低 **24.17%**（`RocksDB-FDP` 仅 **8.23%**），ALWA 增加 **15.4%** | §4.4, 图 8–9 |

## 隐含假设与批判性分析

1. **读路径与混合读写 QoS 缺失评估（§4.2–§4.4）**：全部合成与追踪回放实验均采用纯写入（`sync=false` 的 KV 插入）并考察吞吐与写放大；论文未评估 `FDP-Rocks` 的纠偏 compaction（提高 ALWA 并增加后台 I/O）在混合读写场景下对点查/范围扫描尾延迟（如 P99 读延迟）及 CPU 占用的影响。
2. **模型按层/固定拓扑训练的泛化边界（§3.1）**：系统假定 7 层标准 LSM-Tree 与 $H=7$ 个物理 placement handle，且为每个中间层分别收集 1.5 亿条插入的 profile 训练独立 XGBoost 模型。若生产环境变更 SSTable 目标大小、层间放大倍数、并发写入配置或可用 RUH 数量，分段寿命边界与模型权重均面临重训或校准开销。
3. **高偏斜、顺序写及非默认策略下的收益边界（§4.3–§4.4）**：当基线选靶策略本身与负载特征天然契合时（如 `w28` 下 OLF 已能将热点保留在浅层、或 RR 的伪 FIFO 行为抑制滞留），纠偏机制不仅无增量收益，监测阶段的试探性采样还会带来轻微吞吐回落（图 7b 中 `w28` 的 OLF 场景）。
4. **内存缓冲区与长周期相变迟滞（§3.1, §3.3, §4.4）**：虽然先在内存构造 SSTable 再刷盘在 4 线程下可控制在 2 GB 以内，但在更高 compaction 并发度或更大 SSTable 配置下内存占用将线性放大；此外，指数退避虽降低稳态监测开销（执行期最长至 480 秒），但如作者在 §4.4 所指出，降低监测频率会直接换来对非剧烈负载变化的响应延迟。

## 关联脉络

- **核心技术概念**：[[NVMe-FDP]]、[[LSM-Tree]]、[[Write-Amplification]]、[[Compaction-Policy]]、[[Data-Placement]]
- **核心关联系统与平台**：[[RocksDB]]、[[WARP]]（FAST '26 提出的高保真 FDP SSD 仿真平台，为本工作提供底层媒体可见性基准）、[[CacheLib]]（Meta 将缓存池映射至 FDP handle 的对照实践）、[[FDPFS]]、[[DOGI]]（FAST '26 提出的面向分区存储的 ML 寿命聚类框架）
- **同会与领域对照**：同在 ATC '26 的 [[REFlash-ATC26]] 面向 TLC–QLC 分层写缓存利用“有界生命周期”与 [[NVMe-FDP]] 隔离主机写与 GC 流以降低总耐久成本；而 FDP-Rocks 聚焦单层 [[RocksDB]] 引擎内部，揭示了直接将 LSM 层级视为寿命代理的失效机理，展示了 ML 预测与主动 compaction 纠偏协同释放 FDP 硬件潜力的完整路径。
