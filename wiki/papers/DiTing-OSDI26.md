---
type: paper
title: DiTing：用中心–节点协同在云上统一日志、指标与追踪
full_title: "All Along the Watchtower: Achieving the Trinity of Observability in Cloud with DiTing"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-ren.pdf]]"
source_md: "[[osdi26-ren.md]]"
tags: [observability, telemetry, resource-harvesting, columnar-storage, query-pushdown, capex]
updated: 2026-11-30
---

# DiTing：用中心–节点协同在云上统一日志、指标与追踪

> **原题**：All Along the Watchtower: Achieving the Trinity of Observability in Cloud with DiTing

## 核心问题与洞察

云上三类遥测数据（traces / logs / metrics）天然互补（§1）：SRE 的典型诊断流程是"metrics 报警 → traces 定位组件 → logs 确认根因"。但工业界现状是三者分别存放在不同基础设施里（Dapper 式 tracing、LogStore 式日志、Prometheus 式 TSDB），**查询语言不同、需写脚本手工关联**，既造成运维摩擦，也带来高延迟与冗余数据搬运（§3.1 的 EBS 案例：4000+ 虚拟磁盘慢请求，SRE 需在 7 步里跨 3 个系统来回切换才能定位到 PSW 交换机 BGP down）。

论文的核心发现不是"要统一"，而是**统一的瓶颈定位错了**（§3.2）：

| 尝试路线 | 结果 |
|---|---|
| 只统一计算（Iceberg/Delta/Hudi 数据湖，数据留在原系统） | 单次诊断常需扫描 >100 GB，跨网络传输需数十秒乃至分钟级 |
| 内存 NewSQL（Scuba、Kraken、Monarch） | 性能好但 TCO 不可接受：要装数百 PB 遥测 |
| **ClickHouse 专用集群**（2022 年起，8 集群、>600 节点、8 PB） | 单服务分区数超 100 万即瓶颈；内存随列数线性增长，多集群内存占用达 **约 85%** 并出现 OOM；单纯加 CPU/内存会吃掉云基础设施 CapEx 的 **20%+** |
| 全量 harvest 端节点 | 端节点在流量突发/故障时不可用，而"故障时正是最需要可观测性的时候"；端侧磁盘故障/软件损坏更易丢数据 |
| 云数据库（Snowflake/Redshift）+ serverless | "用云监控云"的循环依赖，不可行 |

三条经验性观察构成设计前提（§1、§3.2）：(1) 中心化统一的瓶颈是**CPU 与内存**而非存储容量；(2) 云厂商的服务器机队**长期低利用率**，有大量可收割资源；(3) 遥测查询具有强**时间局部性**（多数查询针对近期数据）与**空间局部性**（把计算推到数据产生处可省掉搬运）。

由此得到 **Central–Node Collaboration（CNC）**：查询先下推到数据产生节点做 in-situ 处理，失败则回落到 AZ 级中心系统；近期数据留在节点，周期性上传中心做长期持久化。中心系统同时承担"可靠持久化 + 故障兜底"两个角色——这正是"全 harvest"方案缺的那一半。

## 核心设计

### 1. 三层架构（§4.1，图 6）

- **Global 层**：SRE 入口。Global Root 只做转发、不处理查询不存数据，以支撑高 QPS；依赖 Global Meta Service 维护映射（如虚拟磁盘 ID → 物理节点与磁盘），Global Config Service 管理节点级资源限额与上传间隔；多实例跨 AZ 部署以避免单点。
- **AZ 层**：20–100 台专用物理机。3 台 zone-root 组成 Raft 组做 HA，其余为可互换的 zone-mixer 与 zone-leaf。收到查询后由 zone-root 估算负载、构建查询树、经 mixer 定位目标节点；下推失败则在 zone-leaf 本地执行。周期接收节点上传的数据做长期持久化，可选再存一份到同 AZ 的对象存储（OSS）。
- **Node 层**：在 Global/AZ 下发的资源限额内收割空闲 CPU/内存执行下推子查询；每节点跑 Data Collector agent 采集三类数据、缓存近期数据、落盘、周期上传。

### 2. co-Log 统一数据格式（§4.2，图 7，表 1）

三类数据统一为 `co-Log`，对上暴露标准 SQL 的关系表：

- **Metrics** 用**多值模型**：列 1 时间戳、列 2 labels（IP/hostname/cluster ID 等位置信息），列 3 起是各类测量值。单节点典型上报 **10K–20K 种 metric**，每 15 秒追加一行。
- **Traces** 按 span 存：span ID、时间戳、parent span ID、trace ID、span duration，每 span 一行。
- **Logs**：时间戳、位置、severity、message；logs 走 schema-on-read，用户可用正则/规则在查询时抽取结构化字段。

存储采用 PAX 布局（row group × column × page），但针对遥测做了几处与 Parquet/ORC 的**反向选择**（表 1）：默认索引时间与空间字段；**多层索引（file/row group/column/page）全部塞进文件 footer**；metadata **不用 ProtoBuf/Thrift** 而用裸格式（牺牲体积换访问速度，在高速数据中心网络下可接受）；支持 schema 演进；metadata 与数据都做 CRC。主动**放弃**的功能包括强 ACID（遥测可容忍短期不一致）、列级多粒度压缩（用空间换查询性能）、复杂类型（array/map）。

设计依据是"**宽表 + 稀疏访问**"的实测特征：列数可达数万，但单查询平均只碰 **11.2 个字段**，且任一字段被单次查询访问的比例不超过 1%；热列还会随时间漂移（高峰看 IOPS/延迟，平时看故障信号）。

### 3. 查询优化（§4.3）

- **查询树与 fan-out**：Monarch 固定高度 3，Kraken 动态调 fan-out。DiTing 依据"延迟对 fan-out 不敏感、对叶子节点数呈对数增长"的结论，规则化为：需要聚合时 fan-out = min(N, **1000**)，否则 fan-out = N。上限 1000 是因为 DiTing 必须支持跨三类遥测、可能涉及数百万节点的聚合查询，mixer 的聚合负载会爆炸。
- **精确下推而非 Bloom 过滤**：明确拒绝 Monarch 的 Field Hints Index 路线——Bloom 假阳性导致的错误下推在大规模下延迟惩罚与流量放大不可接受。改为让**层级结构与云的物理层级（region/AZ/cluster/node）对齐**：节点 IP + hostname 中编码的集群名 + 元数据共同定位；逻辑实体（如 EBS 虚拟盘）通过映射表并从 EBS block master 周期刷新。
- **三级回落**：下推前失联（缺心跳）→ 直接走 AZ leaf；下推后失联 → 可配置 timeout 触发改道；节点活着但过载 → 切到 **fetch-only 模式**（只返回最新数据，计算交给 AZ leaf）。生产上**仅约 1% 的查询**落到 zone-leaf（§4.3）。
- **元数据下推**：按节点 IP 切片元数据并推送到节点，避免 join 时回中心取元数据。收益：**查询延迟降 33%**，节点侧 CPU 利用率从 **约 45% 降到 16%**，代价是每节点几 MB 额外内存。
- **节点资源限额**：用户可配 CPU/内存/磁盘上限 + 一个允许短暂超限的 grace period；严重或持续违规直接 kill 节点 agent。

### 4. 摄入优化（§4.4，图 8）

- **节点级内存缓冲**：对一台产生 20K 种 metric 的极端节点，**900 MiB** 缓冲即可命中 **>99.9%** 的查询；资源紧张的节点 **100 MiB** 也能达到约 **90%** 命中。这本质上是"把分布式内存数据库摊到机队上"。AZ leaf 不设缓冲（那里局部性已弱）。
- **指标预聚合**：30 天 × 15 秒粒度是 **172,800** 个点；改为在 1/5 分钟、1 小时等粗粒度上预算 avg/sum/max/min。仅对 metrics 生效。
- **两步文件合并**：节点默认每 1 分钟上传一次，AZ 层需管理数十亿文件。不能简单合并成大盘，否则丢失用于下推的空间信息。做法是：先把**同一服务器**的 row group 合并并在 row group metadata 上挂服务器 IP；再把**同集群**的 row group 合成一个 co-Log 文件，按 IP 排序，并在 footer 追加集群信息与 IP→zone 映射。

### 5. 一致性、完整性与可用性（§4.5）

刻意不做数据库：不做事务。观察到遥测数据是**单写者、append-only**，且 SRE 不直连节点（下推失败就改走 AZ），因此实现了**简化 Raft 变体**：每个复制单元（node 存储 + AZ 存储 + 对象存储）一个 Raft 组，1K 节点就是 1K 个独立组；**永远把节点当 leader、不做 leader 选举**——节点是唯一写者，它挂了该组就不会有新数据，SRE 改查 AZ 或对象存储副本即可。CRC 贯穿生成/传输/落盘，并借助 CRC 的组合性质合并子块校验值以避免重复读取。可用性估算：node + AZ 双副本约 **9 个 9**，加 OSS 备份约 **12 个 9**。

## 关键证据

**微基准（§5.1）**：metrics 用对象存储服务一个 80 节点集群的真实数据，每查询随机取 12 字段（表 >1000 字段），时间窗 5 min/1 h/3 h/1 d/7 d/30 d，并发 400。对照 ClickHouse 部署在 18 节点（每节点 96 核、256 GB RAM、12×14 TB QLC SSD、2×1 TB PMEM）；DiTing AZ 层只用 **3 节点**（每节点 64 核、128 GB RAM、12×3.5 TB QLC SSD）。

- **单服务器查询（图 9a）**：约 1K QPS 下 DiTing 延迟 **约 0.2 s**，纯中心化变体慢 **7–82×**；30 天窗口差距拉到 0.2 s vs **18.1 s**，纯中心化版本甚至因 OOM 返回不了结果。
- **单核 QPS**：DiTing 用**一个 CPU 核**达到约 **1,500 QPS**（摘要口径为 2K QPS）；在 300 MB 内存限额的低配机器上仍能取得相近 QPS（图 9c）。
- **规模扩展（图 9d）**：目标从单 IP 扩到一个 region（约 20K 节点）与多 region（约 60K 节点），延迟仅升至 **约 0.5 s / 约 0.8 s**。
- **trinity 查询（图 9g）**：metric 表 约 500 列、trace 表 约 30 列/每 15 s 约 2K 行、log 表 约 20 列/每 15 s 约 25 行；查询 CPU 用量后 join trace 再 join error log，耗时主要落在 trace 的体量上。
- **故障回落（图 9h）**：200 节点集群，把不可用节点比例从 0% 扫到 100%，延迟随不可用比例**平缓上升**而非崩塌。
- **元数据下推（§5.1）**：某大客户 43 万块虚拟盘跨 region/AZ；无元数据需扫 **1.4 PiB**、耗时数十分钟，有元数据辅助 **2 秒**完成。

**生产部署（§5.2，图 10、图 11）**：已在全球多个 region 的 **100 万+ 节点**上服务 OSS、EBS 等多个服务。区域统计取自 300+ 集群、**36K 节点**，AZ 层存储约 **600 TB**；AZ 层约 **1,200 QPS**，节点级 leaf agent 合计约 **40K QPS**。

- **节点级开销**：平均约 **0.5% 的总 DRAM**（GB 级）、**<2% 的 CPU 核**、**10–20 GB** 本地盘；服务 B（每节点 20K metric）平均占 **0.55% 内存**与 **7% 系统盘**。摊到 36K 节点后聚合内存约 **34 TB**——这个"分布式内存缓存"正是低延迟的主因。
- **对比生产系统 Solution A**（自研十余年的时序高性能 DB）：50 节点与 400 节点两套部署、并发 16→800，**QPS 提升 4–9×**，延迟降到 **1/10–1/4**。

**CapEx（§5.3，图 12）**：以财务审计过的内部系统为基线（Solution A 即上述 TSDB，Solution B 为 EB 级分布式日志服务），按 Type I（持久化）/Type II（摄入）拆分。

| 维度 | vs Solution A | vs Solution B |
|---|---|---|
| Type I 持久化 | **1/180** | **1/6** |
| Type II 摄入 | **17.6×** 更低 | **2.4×** 更低 |
| 总 CapEx | **约 65×** 更低 | **约 3×** 更低 |

Type I 的优势来自多值数据模型与 co-Log 对高基数高维指标的高效存储；Type II 的优势来自**不把收割来的节点资源计入成本**（这些机器已由各服务付费），中心集群规模因此被压得很小。

## 隐含假设与批判性分析

1. **"免费资源"的会计假设是成本结论的核心**：Type II 的成本优势直接建立在"收割资源零成本"之上，而这仅在机队**长期低利用率**的公有云厂商视角成立。私有云、满负荷集群或电信边缘场景下这一假设消失，17.6× 会大幅缩水。同理，"31% 延迟改善""45%→16% CPU"等节点侧收益都是**用别人的 CPU 换自己的 QPS**。
2. **中心兜底容量与故障风暴的耦合未被压力测试覆盖**：论文的 failover 实验（图 9h）只把**不可用节点比例**从 0 扫到 100% 并测单线程查询，没有测量"全部查询同时回落到 AZ leaf"时的**中心侧吞吐**。而 §3.2 明确指出故障期恰是观测需求峰值，此时 1%（生产实测）的回落比例会同时上升、AZ leaf 又是"可互换但数量有限"的 20–100 台机器。这是 harvest 类设计（与 [[Chai-Serverless-Batch-OSDI26]] 的 co-located 批处理同理）的共同软肋。
3. **精确下推依赖云的物理拓扑与外部控制面**：DiTing 放弃 Bloom 索引换取零假阳性，代价是**强绑定** IP 编码集群名、EBS block master 提供 VD→物理盘映射这类"云厂商内部知识"。一旦虚拟盘在线迁移（live migration / 重平衡），映射刷新延迟会直接产生**错误下推到已经不含数据的节点**——论文只说"周期刷新"，未给出刷新间隔与错推率的量化。
4. **co-Log 主动放弃的能力会在特定负载上反噬**：不做列级多粒度压缩意味着**冷数据存储成本无法进一步下压**（论文以"现代大容量 SSD"为由换取查询性能，但 Type I 的 1/180 优势主要来自多值模型而非压缩）；不支持 array/map 类型会让结构化日志中嵌套字段的查询退化；不做 ACID 加单写者假设，意味着**任何多写者遥测源（如多副本聚合、边缘预聚合）都需先在上游合并**，云原生场景下这是实际限制。
5. **"查询树高度"这一维度基本被绕过**：只用一条 fan-out 规则（min(N,1000) 或 N）替代了 Monarch 固定高 3 / Kraken 动态 fan-out 的讨论，但论文没有给出**树高选择的敏感性分析**，也没有解释为何"延迟对 fan-out 不敏感"这一来自 ClickHouse 的结论能直接迁移到节点级下推这一完全不同的执行形态。
6. **事件响应类细节缺乏端到端度量**：论文用"1,500 QPS 单核"与"0.2 s 延迟"证明性能，但没有报告 SRE 视角的**诊断完成时间**（例如 §3.1 的 EBS 事故在 DiTing 上需多少步、多少秒）。trinity 声称消除了脚本关联，但缺少 A/B 的 MTTR 对比，这是运营类论文最该有的指标。

## 关联脉络

- **被明确对标的工业系统**：Monarch（Google 内存 TSDB，FHI + 固定树高 3）、Kraken（Meta 实时监控分析平台）、Scuba（Facebook 内存分析）、Dapper（tracing 鼻祖）、LogStore（阿里云原生日志库）、ClickHouse（本文的失败前身，600 节点 / 8 PB）。
- **存储格式与查询引擎**：Parquet / ORC（co-Log 的直接对照物，表 1）、Iceberg / Delta Lake / Hudi（只统一计算的数据湖）、Druid / Napa / Impala / Presto / F1 Query / Snowflake / Redshift、Prometheus 与 OpenTSDB / InfluxDB 等 TSDB。
- **harvest / 资源复用的同族思路**：[[Chai-Serverless-Batch-OSDI26]]（co-located 批处理复用空闲资源）、[[QuotaMarketplace-OSDI26]]（训练资源定价分配）；DiTing 的不同在于收割对象是**端节点**且强调空间局部性。
- **同批次可观测性/运维工作**：[[Blink-OSDI26]]（节点内 PMU 级 profiling 的可信度）、[[CORESEC-OSDI26]]（Clos 网络故障根因分析，与本文 §3.1 中"交换机 BGP down"的定位场景互补）、[[ECO-OSDI26]]（仓库级计算效能优化）、[[StriaTrace-OSDI26]]（在线 LLM 推理 tracing）、[[NEMO-OSDI26]]（内存可观测性）、[[Murakkab-OSDI26]]（Agent 工作流编排）。
- **云存储与分离架构背景**：[[Disaggregated-Memory]]、[[Ceph]]；DiTing 的对象存储备份层建立在内部分布式文件系统之上，与 [[HDFS]] 式直写形成成本对比。
