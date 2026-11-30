---
type: paper
title: Quark：用 Serverless 范式重构混部批处理，消除四类空闲
full_title: "Stop Pretending to be Busy: A Case for Serverless Paradigms in Co-located Batch Workloads (Operational Systems)"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-chai.pdf]]"
source_md: "[[osdi26-chai.md]]"
tags: [serverless, co-location, overcommitment, spark, scheduling, cold-start]
updated: 2026-11-30
---

# Quark：用 Serverless 范式重构混部批处理，消除四类空闲

> **原题**：Stop Pretending to be Busy: A Case for Serverless Paradigms in Co-located Batch Workloads (Operational Systems)

## 核心问题与洞察

蚂蚁集团的线上服务只消耗了可用 CPU 的 **22.0%**，通过资源超卖把低优先级批处理（Spark 分析作业）混部进来，额外回收了 **26.8%** 的 CPU 容量。但作者指出这一收益掩盖了第二个、更隐蔽的问题：批处理自身的「有效计算比」只有 **67%**，一个月生产数据显示 **33%** 的已分配资源消耗在等待与初始化等非计算状态（图 2）。也就是说，集群在「假装很忙」（标题里的 stop pretending to be busy），而超卖与混部只是让浪费变得更便宜，并没有消除浪费。

作者把浪费拆成四类 **idle**（§2.2）：
- **Slot Idle**：Spark 的 executor 生命周期内资源规格固定，必须按整个 job 的峰值 stage 需求供给，低需求 stage 期间资源空转。
- **Gap Idle**：BSP 模型要求 stage 内所有 task 完成才能进入下一 stage；混部干扰与硬件异构（蚂蚁有 6 个数据中心、S1–S11 多种机型、4 年换机周期，图 4）制造 straggler，拖住整条 job。
- **Start Idle / Stop Idle**：executor 启动要做 JVM、RpcEnv、SparkEnv（BlockManager、BlockTransferService、shuffle 子系统）初始化，单实例启动超过 **6 秒**；为摊薄启动成本，生产环境把 `executorIdleTimeout` 从默认 60 秒延长到数分钟甚至数十分钟，于是空闲 executor 长期占着配额。

根因判断很直接（§1、§3）：Spark 是「长时间存活 + 预占 + 粗粒度」的资源模型，而混部环境是「动态 + 细粒度」的。因此解法是把 serverless 的按需供给下沉到 **task 粒度**：一个 task 启动时申请 1 核（或亚核），结束立即释放。困难在于，task 粒度化会把调度事件量放大数个量级（单 stage 峰值并行度 **52,383** 个 task，超过 10% 的 stage 并行度大于 184，图 7），同时把原来可摊薄的冷启动变成每个 task 都要付的主路径成本。

## 核心设计

Quark 保持 Spark 全栈与 Spark-SQL 兼容、用户代码零修改，把调度平面在三个位置改造（图 8）：Spark Core 内的 Fine-Grained TaskScheduler/Backend（FGTS/FGSB）、蚂蚁 serverless 平台的 Cluster Scheduler、以及节点层的轻量 VM 安全容器 SKernel 执行无状态实例——driver/executor 元数据外置到对象存储按需拉取，shuffle 数据仍由原生 ShuffleManager 管理，因此**调度时不再需要机架感知的数据本地性**。

### 1. 可扩展的资源控制（§4.1）
- **Slots Ring**：在 Spark Core 内放一个环缓冲，只保存「当前允许被调度的 task」。FGTS 仅在环中有空位时 refill，FGSB 再 grant + invoke。这样把调度关键路径从 O(M·N) 的 task–executor 匹配退化为每次调度事件 O(1) 的入队/出队，并用环大小直接充当全局并行度旋钮，防止细粒度化把集群调度器（Kubernetes）打爆。
- **QuotaManager（QM）**：一个带 leader 的分布式配额服务，按 project（租户/团队）维护总额度，leader 用内存缓存做分配决策、周期性同步后端数据库。FGSB 先把 Slots Ring 中 task 的资源需求汇总成 grant 请求，拿到 grant 才真正 invoke。这一「先谈判后调用」把原来大量「因资源不足被集群调度器拒绝」的失败调用省掉。leader 故障时有 **< 1 分钟**的恢复窗口，已获 grant 的 job 不受影响。
- **全异步三段解耦**：refill（每 500 ms 批量补槽）、grant（每 3 s 汇总需求并查询 QM，若需求签名未变则跳过完整分配计算）、invoke（每 500 ms 扫描环、派发已获 grant 的 task）各自独立线程，任一环节阻塞不会拖停其他两段。

### 2. 干扰感知调度（§4.2）
- **Resource Normalizer**：节点 agent 采集 kernel 指标（混部负载 CPU 使用、NUMA 拓扑、机型），用线性模型折算**有效容量** `Batch = NodeAll · f(W_m, W_i, Alloc_i)`，其中 `W_m` 编码机型固有性能差异，`W_i` 编码 sys/prod/mid/batch 各层负载对批处理的干扰强度；权重由贝叶斯优化在集群级性能数据上离线拟合。LLC 争用交给 Intel RDT / AMD QoS 在节点侧做动态配额，与调度层模型正交。
- **方差最优放置**：目标函数是最小化各节点「已分配/有效容量」比值在调度后的方差（公式 2）。注意这是一处与既有工作（Jiagu、Pythia 等以单节点实例密度最大化为目标，§2.3）的关键差别：BSP 要求**同一 stage 内 task 同时完成**，所以需要的是跨节点的完成时间对齐，而非单节点装箱率。当线上服务突发时，节点本地 agent 检测争用信号（SLA 退化、LLC miss）并执行 online-first 策略，压缩批处理 entitlement 并下调该节点上报的可用容量。

### 3. 快速 task 供给（§4.3，表 4）
- **State Reuse via Fork**：维护预初始化并暂停的模板实例（JVM、RpcEnv、RemoteDataManager 已完成启动），新 task 用 `sfork`（sandbox fork）从模板派生——先把模板 VM 收敛到单线程可运行、其余线程静默的状态再 fork，规避多线程 `fork()` 的 POSIX 陷阱；fork 后重新绑定 RpcEnv endpoint、ShuffleManager 连接等 task/application 级 Spark 配置。Spark 版本升级时周期性重建模板镜像。
- **State Pre-Prepare**：Whole-Stage Codegen 生成的字节码在 driver 与 executor 上是同一份，于是 FGSB 把 driver 编译好的字节码随调用 payload 直接发给新实例，跳过 codegen 与编译。
- **State Lazy-Load**：把 MetricsSystem、SecurityManager 等非关键组件移出启动主路径，按需并行初始化。

### 4. 细粒度模型带来的额外能力（§5）
- **三级容错**（图 11）：启动监控超时、运行期进程心跳、崩溃回调。关键收益是 task 失败不再污染承载多个并发 task 的长寿 executor；OOM 时 FGSB 向 QM 申请更大配额并**原地只重试该 task**，而非整 stage 重跑。
- **QueueManager**：提交 SparkSQL job 前先查 project 配额，不足则按优先级与提交时间排队，避免无效提交。

实现量：FGTS/FGSB 约 10K 行 Java/Scala，QM 5K 行，QueueManager 3K 行 Java，cluster scheduler 1500 行 Go（§5）。

## 关键证据

**测试床与基线**（§6.1）：30 节点，每节点 Xeon Platinum 8163（96 核 @2.7 GHz）、Linux 5.10，task 实例 1 核/3 GB/300 GB 存储；基线依次为 Spark-on-K8s 3.2.0、Spark-F（仅细粒度资源模型）、Spark-S（+ 干扰感知调度）、Quark（+ 快速供给）。

- **TPC-H（1 TB，SF=1000，22 条查询，20 次试验均值）**：Quark 相对 Spark 降低资源消耗 **26.70%–87.86%**，均值 **56.01%**；Spark-F 均值 **42.68%**，Spark-S 均值 **50.26%**。最小增益在 Q3（大表 join + sort，shuffle 与内存受限，I/O 成为主瓶颈），最大在 Q16（小表过滤 + 聚合，高度可并行）（图 12）。
- **计算密集型微基准（800 个 Fibonacci task，N=50 × 5 次）**：完成时间加速 **19.11%**（Spark-F 7.24%、Spark-S 8.78%）；资源消耗分别降 25.53%/30.41%/33.06%；task 完成时间标准差从原生 Spark 的 **79.20 s** 降到 Quark 的 **47.07 s**（Spark-F 反而恶化到 103.40 s，因为逐 task 独立分配放大了启动开销抖动）（图 13）。
- **干扰感知调度（21 节点异构集群，Prod 占 20–30%、Mid/System 各 5–10%）**：平均 task 执行时间在分配率 AR=70% 时从 250 s 降到 191 s、AR=100% 时从 306 s 降到 286 s，提升 **18%–33%**；同 stage 内最长/最短 task 时长比从 1.76× 降到 1.64×（AR=70%）、2.75× 降到 2.22×（AR=100%）（图 14）。
- **冷启动**：Spark 启动 executor 需 **6078 ms**，Quark 启动 task 仅 **626.53 ms**（100 次均值），降幅 **89.7%**；作者说明其中约 100 ms 是在独占机器上的水平，混部低优先级资源与 monolithic 状态（driver/shuffle 连接、task 级 codegen 与插件加载）是剩余成本来源，尚未做到其他 serverless 系统宣称的 10 ms 级（图 15，§8）。
- **24 小时生产 trace 回放**（22,532 个 job，峰值 1,641 job/h @08:00；总 I/O 4,610 TB，Tunnel 读占 94.7%）：在两组等规模 320 节点集群（Xeon 8163、512 GB DRAM、3.52 TB SSD）上，Quark 总 CU 消耗降 **26.5%**，总执行时间从 4,501 h 降到 3,501 h（**-22.4%**）；≥1K CU 的 job 各档位稳定节省 22–29%；**3.4%** 的 job 出现 CU 回退，集中在 ≤1K CU 的轻量档（冷启动固定开销占主导），但该档只占总 CU 的 1.0%（图 17–18）。
- **生产迁移与运营**（§6.4–6.5）：迁移覆盖 **57,000 张表、350,000 个 job、219 个 project**；按 job 归一化 CU 计节省 **37.37%**；同 stage 内最长/最短 task 时长比从约 **20×** 降到 **8×**，不均衡 stage 占比（最长 task > 5× 均值）从约 **15%** 降到 **2%**（图 19–20）。6 个月运营：日均 **902K** job（峰值 1.27M），成功率 **99.11%**，日均 I/O **105.4 PB**（Tunnel 占 49.7%，shuffle 43.2%）；集群 6,000+ 服务器、约 **600K** CPU 核，超卖比 **1.592×–1.803×**，整体利用率 **41.7%–61.4%**，日均 534 req/s、峰值 2,130 req/s，整体成功率 98.55%（错误以 429 限流为主）。超卖资源的分配率均值 **80.4%**，跨节点方差的 P95 仅 **22%**，90% 以上节点分配率高于 **69.2%**，说明方差最优调度确实压平了跨节点负载偏斜。
- **故障画像**（§7，6 个月 **131 万**次失败，表 6–7）：用户侧错误占 **65.3%**（其中 SQL 错误 44.0%，含 296K 次引用不存在的表/列），权限 12.5%，OOM 合计 **7.8%**，Tunnel/storage-api 9.5%，shuffle 6.0%。OOM 中 executor 级占 47.9%、sort/shuffle-write 16.9%、aggregate 9.2%；扩容重试后 **94.7%** 的失败 task 成功，剩余 5.3% 主要是数据倾斜分区，重试浪费的 CU 占重试 task 总 CU 的 35.2%。

## 隐含假设与批判性分析

1. **「task 粒度 = 1 核」这一默认粒度把问题部分绕开了**：Quark 的槽位语义是 1 核（或亚核）/3 GB 的短命实例，Slot Idle 的收益主要来自把 executor 的固定 N 核拆成逐 task 申请。但对单 task 就需数十核 + 数百 GB 的重型算子（大 broadcast hash join、超大 shuffle partition），task 级粒度既无法切分也无法回收，这类作业仍会退回到接近 executor 模型的效率。论文的 TPC-H 与 Fibonacci 微基准都属于可高度并行的窄依赖负载，未给出重型单 task 作业的比例与表现。
2. **冷启动仍有 6 倍差距，且轻量 job 会负收益**：626 ms 相对 Spark 的 6078 ms 是巨大改进，但相对 task 本身的运行时间（很多 SparkSQL task 只有数百毫秒）仍可能倒挂；回放实验里 ≤1K CU 档 3.4% 的 job 出现 CU 回退正是这一点的直接证据（§6.3）。作者用「该档只占总 CU 1.0%」来淡化，但在以小查询为主的分析型租户（BI/adhoc）中，该档可能才是主体，结论会反转。此外模板依赖 `sfork` 的单线程收敛，模板重建周期与 Spark 版本/插件生态耦合，长尾 UDF 依赖（Python worker、原生库）是否被模板覆盖未展开。
3. **干扰模型是离线线性拟合，泛化边界未验证**：`W_m`/`W_i` 由贝叶斯优化在集群历史数据上拟合（§4.2），隐含假设是机型权重与负载类型干扰在数月至数年的硬件代际内稳定。蚂蚁同时存在 4 年换机周期与多 OEM 采购（图 4），新机型上线、或出现 LLM/agent 类新型混部邻居（论文自己统计 backend 里 AI agent 已占 3.95%）时，权重重拟合的代价与失效窗口没有讨论。更关键的是，方差最优目标优化的是**分配率方差**而非**完成时间方差**，两者只在「有效容量估计准确」时才等价。
4. **控制面仍是单点 leader，且规模验证与部署规模不匹配**：FGTS/FGSB 集中式、QM 单 leader（§4.1、§5）。作者以「Slots Ring 把关键路径降到 O(1)」论证可扩展性，但实验集群只有 30 节点 / 320 节点回放，而生产是 6,000+ 服务器 / 600K 核。生产利用率与分配率方差（80.4% 均值、P95 22%）间接支持其可用，但没有给出 QM 的 QPS、grant 延迟分布或 leader 切换期间的实际排队长度。
5. **「有效计算比 67%」的口径只覆盖 CPU 时间**：四类 idle 全部以 CPU 核时度量，未纳入内存、本地盘与网络带宽的浪费。Spark 的典型浪费还包括大量小文件读、跨机架 shuffle 与对象存储元数据放大；这些在生产 section 只以 I/O 吞吐形式出现，未做效率归一化。因此 37.37% 的节省是「CPU 口径的节省」，不宜直接外推为 TCO 节省。

## 关联脉络

- **Serverless 化数据分析的前序工作**：Ditto（弹性并行度）、Locus/Shuffle（serverless shuffle）、Starling、Lambada、Cloudburst、Caerus（细粒度 task 调度）、MetaQ（每查询临时引擎，报告 Spark 引擎启动需 17.78–47.02 s）。Quark 的差异化在于把「task 即函数」真正落到生产混部环境，并正面处理控制面压力与冷启动两大部署障碍（§2.3 表 3）。
- **冷启动技术谱系**：[[FaaSnap]]（快照恢复）、Catalyzer、SEUSS、REAP（remote fork）、TrEnv（跨函数共享执行环境）、RainbowCake（分层容器缓存）。Quark 复用自家 [[Snapshot-Restore]] 思路的 `sfork` 与 SKernel 安全容器（EuroSys'26），但明确承认因 Spark 的 monolithic 状态未能进入 10 ms 级。
- **混部与超卖调度**：Borg/Omega/Twine、Resource Central、Paragon/Quasar、Heracles、CPI²、Autopilot、Jiagu（单节点干扰模型 + 放置）。本文的批评是这些工作以单节点实例密度或 QoS 预测为目标，与 BSP 的「stage 内同时完成」需求错位。
- **同批次的相关运营论文**：[[Holmes-ProcessSnapshot-OSDI26]] 也在把「进程/函数粒度的快速实例化」推到冷启动极限，可对照两者对快照 vs fork 的取舍；[[Li-PowerPlanning-OSDI26]]、[[MwaitSched-OSDI26]]、[[PIMS-OSDI26]] 则从电力、空闲 CPU 状态、维护容量角度度量同一批集群的「隐性浪费」，与本文「假装很忙」的叙事构成同一主题的不同切面。
- **概念层**：[[Serverless-Computing]]、[[Snapshot-Restore]]、[[Kubernetes]]、[[Linux]]。
