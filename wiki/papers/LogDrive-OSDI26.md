---
type: paper
title: LogDrive：把共享日志的持久化与定序解耦，用云存储做可组合的 RAID 式元数据层
full_title: "The LogDrive: Composable Durability for Cloud-Based Shared Logs"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-vickers.pdf]]"
source_md: "[[osdi26-vickers.md]]"
tags: [shared-log, cloud-storage, state-machine-replication, quorum-replication, metadata-service]
updated: 2026-11-30
---

# LogDrive：把共享日志的持久化与定序解耦，用云存储做可组合的 RAID 式元数据层

> **原题**：The LogDrive: Composable Durability for Cloud-Based Shared Logs

## 核心问题与洞察

以 S3 为代表的云对象存储已成为「解耦数据面」的默认底座：Snowflake 把数据放 S3、元数据放 FoundationDB 是典型范式。Confluent 要做的 K2（基于 S3 的 Kafka 实现，产品名为 Freight）面临同样的分工问题——数据以大批次写入 S3，元数据（每个 topic 一个有序指针列表）则需要**小而频繁的写**（§1，§2）。

两条常规路线都不成立（§2）：
- **自建状态数据库**（FoundationDB / KRaft / ZooKeeper / etcd）运维复杂脆弱，且数据面与元数据面可以以不同方式独立失效，元数据丢失对整体持久性的影响被急剧放大。
- **直接用云数据库**（DynamoDB）简单可靠，但成本不可接受：作者的估算显示 DynamoDB 元数据层会占掉 **K2 整体云成本的约 75%**（§2）；此外云厂商定价与能力持续变化（S3Express 2024 年上线、2025 年调价，§1），绑定某个服务意味着后续要做高风险迁移。

Conflux 走第三条路：**把共享日志直接放在云存储上，用它对状态机做复制**。批量化小写（一条日志追加带上多个 topic 的元数据更新）、用本地物化视图服务读，从而同时压低写与读成本。但作者撞上一个结构性障碍（§2.1）：**共享日志可以 chaining/striping 组合（Delos），却无法用 replication 组合**。原因是共享日志的 append 接口让每个日志自己决定新条目的时间戳，同一条目追加到多个日志会得到不同（甚至冲突）的时间戳；并发追加还会因顺序不一致而失败。结果是：无法把单区域 DynamoDB 日志组合成多区域日志，也无法把单 AZ 的 S3Express 日志组合成多 AZ 日志——「相当于 RAID 没有 mirroring」。而业务侧的持久性需求恰恰横跨整个谱系：有的应用能容忍单 AZ 故障，有的要跨 AZ，关键业务要整区域失效零丢数据，而 S3/DynamoDB 均不提供同步跨区域复制、S3Express 不提供跨 AZ 复制（§2.1）。

**核心洞察**：共享日志之所以难组合，正是因为「定序」与「持久化」被绑在同一抽象里。于是把二者**空间上分层**（区别于 LazyLog 的时间上分离、Scalog 的有状态定序层）：底层引入一个极简的持久化抽象 LogDrive（类似文件系统之于 RAID 块设备），上层用无状态客户端库 AtomicLog 在其上重建传统共享日志。LogDrive 的语义被刻意削弱到「足够弱以至于能被任意被动云存储实现，又足够强以至于能在其上做恢复」。

## 核心设计

### 1. LogDrive 抽象（§3.1，图 2–3）

接口只有四个：`write(addr, payload)`、`read(addr)`、`weakTail(K) → {nonContiguousTail N, Set<Long> holes H}`。地址空间由单值寄存器组成。三个结构性概念：连续尾 $T$（之前全部已写）、非连续尾 $N$（之后全部未写）、以及二者之间「瑞士奶酪」状的洞集合 $H$。

两处刻意弱化：
- **单值寄存器语义**：地址只在「至多写入一个值」的前提下对读写线性化，比 write-once / conditional / atomic register 都更弱。因此能直接实现在任何 KV 存储上，甚至不需要 conditional put（2024 年前的 S3 也没有）。
- **weakTail 非线序化**：它只承诺等价于一次**无序、非原子的扫描**（类似 non-atomic collect / interval-linearizability），且必须是某个确定性函数的结果。

关键引理是 **[LD.1] Tail-Range Guarantee**：若 weakTail 在 $[t_{start}, t_{stop}]$ 内执行，则返回值 $T_{obs} \in [T_{start}, T_{stop}]$。这条界正是让上层 AtomicLog 能够从弱原语中恢复出线性化 checkTail 的全部依据。

**[LD.2] Window Scan Property** 是工程可用性的核心：只需**线性化地读出非连续尾 $N$**，再对前 $K$ 个地址做无序窗口扫描即满足语义——因为 $K$-window 纪律保证洞全部落在 $[N-K, N)$ 内。这一引理把 weakTail 的实现成本从「扫全空间」降为「读尾 + 回扫 K 项」，是 LogDrive 能架在 S3 / DynamoDB / S3Express 上的直接原因（§3.2）：

| 后端 | 找 $N$ 的方式 | 备注 |
|---|---|---|
| S3 | 地址反序编码成 key，利用字典序列出前 $K$ 个 key | 0 号地址字典序最后 |
| DynamoDB | partition key = LogDrive、sort key = 地址，正反序查询皆可 | 无需反序编码 |
| S3Express | 不支持字典序列举，构造层级目录在每层枚举路由到 $N$ | 差异 API 的唯一代价 |

### 2. 两类组合子：Striped 与 Quorum（§3.3–§3.4，图 4）

- **StripedLogDrive**：RAID-0 式全局地址到 $S$ 个 stripe 的映射；weakTail 并行发给所有 stripe（每 stripe 传 $K/S$），取返回全局非连续尾的**最大值**并**并集**所有洞集合。定理 [SLD.1] 证明其保持 weakTail 语义。
- **QuorumLogDrive**：$N$ 个副本、写 quorum $W_q \in [1, N]$。写只需**一轮**到写 quorum 即可 ack——因为寄存器是单值的，无需 ABD 那样的两轮 Atomic Register 协议。读 quorum $R_q = N - W_q + 1$；weakTail 用 $\max(W_q, R_q)$ 个副本，并做**写修复**。

Quorum weakTail 的判定逻辑比 striping 微妙得多：某副本上的局部洞并不代表该全局地址在窗口内是洞，可能只是该副本暂时不可达而漏了写。算法对每个槽位分三类处理——见到 $R_q$ 个副本未写则判全局未写；见到 $W_q$ 个副本已写则判全局已写；**其余情况（无法判定）就当作需要修复的写**：把值拷到 $W_q$ 个副本并标记为全局已写。整体复杂度为 $O(W_q \cdot K)$。定理 [QLD.1] 保证保持语义。

这一层正是论文标题里 "Composable Durability" 的实质：图 4 给出 RAID-10（先在 stripe 上复制）与 RAID-01（先在复制上条带）两种拓扑，团队据此把单 AZ 的 S3Express 提升为跨 AZ、把单区域 DynamoDB 提升为跨区域，且能在运行时于两者之间无停机切换。

### 3. AtomicLog：在 LogDrive 上重建线性化共享日志（§4，图 5–6）

AtomicLog 逐字实现 Delos 的 Loglet API（checkTail / append / seal / prefixTrim / readNext），由「LogDrive + 一个软状态 sequencer（acquireSlot / completeSlot）」组成。sequencer 只发槽位号、看不到负载、不需要持久化也不需要高可用，可以是某个客户端上的 RPC 服务。

append 流程：acquireSlot → 写 LogDrive → completeSlot → ack。窗口 $K$ 满则阻塞，completeSlot 又必须等所有更早的槽位完成——这两个阻塞共同保证写入始终发生在 $K$ 大小的滑动窗口内，从而把 $|T - N| \le K$ 变成**协议保证**而非应用自律。append 的线性化点是 completeSlot，因此追加按地址严格线性化。

最漂亮的结论是 **[AL.1] checkTail Linearizability**：checkTail 直接调用一次底层 weakTail 即可，尽管 weakTail 本身不是线性的。证明只需把 checkTail 的线性化点放在「所有地址 $< T_{obs}$ 的 append 之后」——因为 append 会因前序未写而阻塞，写不会乱序提交，候选全序总能构造出来。而 LogDrive 的 write/weakTail 之所以不线性化，恰恰因为写可以在地址序之外生效。

工程上有两条重要优化：
- **快路径 checkTail** 打到 sequencer 而非云存储（否则每次都触云），仅当日志被 sealed 时回退到 weakTail 慢路径。为避免「两个真相源」导致 tail 回退（写者写完 LogDrive 后睡死、未调用 completeSlot），检查顺序被固定为「先查 sequencer、再查 seal 位、若已 seal 则重试慢路径」，保证 seal 之后所有线性化的 checkTail 都来自慢路径。
- **VirtualLog 虚拟化**（沿用 Delos）：Loglet 不可用就 seal、checkTail 定切点、把映射写进云存储上的 conditional register。整条栈里除了 AtomicLog 的软状态 sequencer，**任何一层都不做 RPC 交互**（图 6）。

### 4. Conflux 与 K2（§5，图 7–8）

Conflux = 每个服务器一个单机库（生产用 [[RocksDB]]）+ 一个 VirtualLog + 标准 SMR 分层（批处理、可观测性、多主/主备模式、bus-stand 优化摊销尾部检查）。K2MetaStore 只暴露 `appendDataRef` / `fetchDataRef`。有趣的设计是 **logs on logs**：每个 topic 的有序 DataRef 列表实现 Loglet API 的只读子集，单个 DataRef 也是——于是 sim-test 框架可以直接对单个 topic 做端到端线性化检验，oncall/可观测/组合/拦截等包装代码完全复用（作者类比虚拟盘与物理盘）。生产上每个区域按 API 部署 3 个 Conflux 服务（Meta / Group / Tx），每个服务多分片、每分片 **3–5 个服务器，通常每 AZ 一个**。

## 关键证据

测试全部跑在 AWS EC2（m6g.xlarge）+ K8s + EBS，单区域部署每 AZ 一个服务器（us-west-2 为 4 个），客户端跨 AZ；多区域实验仍跑在 us-west-2，同步镜像到 us-east-1（约 60 ms）与 eu-east-1（约 120 ms）。默认 Conflux 批处理超时 **100 ms**、大小阈值 **60 KB**，AtomicLog 窗口 $K = 16$，快照每 10 分钟落 S3。所有延迟均为 p99（§6）。

- **成本（表/图 13，§6.2）**：建模负载为 **2K 写/s + 6K 读/s**、记录 165 字节（= 生产均值）。Conflux-over-DynamoDB 的元数据成本仅为直连 DynamoDB strawman 的 **1/10**，整体 K2 成本降至 **1/3** 以下。成本优势三个来源：把小写攒成一次大批写（DynamoDB 每 ≤1 KB 写独立计一个 WRU）、批量后**5×** 压缩（生产实测）、以及读走本地全量副本完全免掉重复读。代价是写延迟 **6.5×** 的退化——对应 p99 约 **130 ms**，对该场景可接受。数据面按 128 MB blob、5 MB 对象、1:3 发布/拉取比例建模为 **$2.37/小时**。
- **可插拔与可组合（图 9–11，§6.1）**：同一套 Conflux 分别跑在 S3、DynamoDB（加 striping）、S3Express（加三 AZ quorum）上，新增一个 LogDrive 实现只需**数百行**代码（生产级 DynamoDBLogDrive 由**一名工程师一周**完成）。图 10 演示运行时从 DynamoDB (3,3) → (2,3) → S3Express (3,3) → (2,3) 的无停机切换；图 11 演示 (2,3) S3Express 配置在 us-west-2 的 S3Express 被人为封禁时继续服务。
- **生产 K2（§6.3，图 14–15）**：us-west-2 三 AZ、LogDrive-on-DynamoDB、批处理 100 ms；**114 个 broker（108 个在服务）**、**20 个 Conflux 分片 × 3 服务器**；负载 **9 GB/s produce + 27 GB/s fetch**。produce p99 约 **600 ms**（受 S3 批量上传 + appendDataRef 定序主导，后者 p99 130 ms，与微基准一致），fetch p99 约 **300 ms**（受 S3 读对象主导，一次拉取可能跨多个对象而放大尾部；图中 500 ms 的点是空 topic 的客户端阻塞超时）。生产实测元数据平均记录 165 字节、有效压缩 **6–7×**。图 15 右还展示了把一个早期生产集群从 S3LogDrive 切到 DynamoDBLogDrive 的真实过程——工程师先切错表、立刻切回 S3（这就是那个尖峰）、再正确切换，全程无停机。
- **测试驱动设计（§4.1）**：内置模拟测试框架对共享日志 API 注入故障与延迟并检查线性化。它直接催生了两项设计结论：作者原本以为 weakTail 必须线性化，直到 S3LogDrive 一个**分页引发的线性化违例**在 AtomicLog 层没被捕获，才意识到 AtomicLog 只需弱语义即可线性化；此外该模拟器还独立发现了 VirtualLog 协议中的一个 seal 检查顺序 bug（Delos 团队后来以 erratum 形式公布）。

## 隐含假设与批判性分析

1. **「可接受的延迟」这一前提是整个成本论证的支点**。10× 元数据成本优势以 6.5× 写延迟退化为代价，p99 约 130 ms 只因 K2 是「近实时批量订阅」才成立。若换成需要亚 10 ms 元数据提交的系统（如 OLTP 元数据、协调服务），分层会把云存储的 RTT 直接暴露在关键路径上。作者确实留了后门——单节点 LogServer + QuorumLogDrive + StripedLogDrive 可在同一代码库内退化为「传统服务器共享日志」以换低延迟（§4.1 Low-Latency AtomicLog）——但论文**没有给出该配置的任何量化数据**，只是「in principle 可行」。
2. **强依赖云存储的列举/查询顺序能力**。weakTail 的效率完全建立在「能高效找出非连续尾」之上：S3 靠密钥字典序、DynamoDB 靠 sort key、S3Express 甚至要人为造层级目录。对不支持有序枚举的后端，代价会退化到接近全扫描。这也意味着「数百行代码接入新服务」的经验未必可迁移到全部云存储。
3. **软状态 sequencer 是 append 的单点**。AtomicLog 的 append 可用性依赖 sequencer 与客户端不崩溃；虽然 VirtualLog 把不可用转换为 seal + 切换，但每次切换都要经 conditional register 并重新对齐。论文未量化**切换的频率上限与切换耗时**在故障密集场景下的影响——对于一个 20 分片 × 3 服务器的生产部署，这点很关键。
4. **单值寄存器假设的边界未被量化**。整套正确性论证建立在「每个地址至多写入一个值」之上，且写大小受 $K$ 约束（$|H|$ 必须很小）。若应用出现「同地址重写」或洞集膨胀（例如高并发下大量 append 卡在窗口上），语义进入 unspecified 区域，而论文只用窗口纪律把它推给调用方。
5. **生产评估的颗粒度有限**。§6.3 给出的是「一个代表性运行」的仪表盘截图（9/27 GB/s），没有不同负载比例、不同分片数下的敏感性分析，也没有与 WarpStream 这类同样「S3 上做 Kafka」的工业方案做对比（相关工作中点名但未评测）。成本模型的 DynamoDB strawman 也明确是下界估计（未计入并发控制所需工程）。
6. **与共识理论的定位**：把定序交给软状态、把持久化交给被动存储，本质上是用「恢复期的复杂性」换「稳态的成本」。论文把它包装成层级拆分的美感，但**恢复路径**（seal、checkTail、conditional register 更新、日志重放）的实测数据在正文中缺席，只在测试框架的轶事里出现。

## 关联脉络

- **直接前作**：Corfu（sequence-first/write-later，首次分离定序位置与持久存储）、**Delos**（提供本文化用的 Loglet API 与 VirtualLog 虚拟化，是 Conflux 的骨架；本文的 erratum 亦被引用）、**Scalog**（write-first/sequence-later，但定序层本身是有状态 SMR）、**LazyLog**（时间上分离定序与持久化，本文在空间上分离）、LogDevice / vCorfu（自建服务器集群上的解耦共享日志）。
- **本文定位**：Delos 停在 striping + concatenation，本文首次做到 **replication 组合**；相对 Delos/Corfu 的关键差异是底层从定制服务器换成「公分母」云存储 API；相对 K2/WarpStream 这类 S3 上做 Kafka 的系统，本文贡献是 LogDrive 这一抽象与 Conflux 元数据层。
- **同届相关论文**：[[DPA-Store-OSDI26]]（网络数据路径上的有序 KV 存储，同样在「定序」与「存储」之间做重排）、[[WriteGuards-OSDI26]]（分布存储支撑强一致缓存，与 Conflux 的「本地物化视图 + 共享日志」读路径同构）、[[Bodega-OSDI26]]（roster lease 下的局部线性化读，可与 Conflux 的 bus-stand checkTail 对照）、[[DeclarativeIO-OSDI26]]、[[Oxbow-OSDI26]] 与 [[DeLFS-OSDI26]]（同届文件系统/IO 栈分层设计）。实体页可参 [[RocksDB]]（Conflux 的生产本地库）与 [[Kubernetes]]（部署方式）。
