---
type: concept
title: 共识协议 (Consensus Protocols)
aliases: ["Consensus", "State Machine Replication", "SMR", "BFT Consensus", "Replicated State Machine"]
tags: [consensus, state-machine-replication, bft, leases, linearizability, ordered-consensus, fast-path]
updated: 2026-11-30
---

# 共识协议 (Consensus Protocols)

共识协议通过多副本投票把命令序列复制到 $n$ 台机器，使任意 $f$ 个节点故障（崩溃、减速或拜占庭）时系统仍对外表现为一台**线性一致的状态机**——它是分布式元数据服务（etcd/ZooKeeper/Chubby）、NewSQL、区块链与云存储元数据层的正确性底座。

OSDI 2026 的七篇工作把优化焦点从「协议有几个 RTT」推进到**「RTT 之外还在等什么」**：等超时（[[Ambulance-OSDI26]]）、等承诺跨视图恢复（[[Jetpack-OSDI26]]）、等租约过期（[[Bodega-OSDI26]]）、等所有权切换（[[WriteGuards-OSDI26]]）、等同步落盘（[[LibDSE-OSDI26]]）、等随机噪声拉平顺序（[[Zhang-OrderedConsensus-OSDI26]]）。合起来把「共识正确性」拆成五个可独立讨论的层面：**顺序安全性、减速下的活性、读的可见性、顺序的公平性、状态机的语义等价性**（[[Jaber-StatefulModels-OSDI26]]）。

---

## 概念定义与问题空间

共识被四个互相拉扯的目标约束，论文本质上是在挑选 2–3 个、把其余显式让渡给别的层或假设：

1. **提交延迟与故障模型**：经典 Raft/MultiPaxos/VR 需 **2 个 RTT**，Fast Paxos 系用约 **3/4** 的快路径 quorum 换 1 RTT，但快路径与宿主协议深度耦合、无法复用（[[Jetpack-OSDI26]] §1–§2）。**减速比崩溃更常见也更贵**：Sei、etcd、Neo4j 均报告过 **7 秒以上**减速，Sui 最长 **5 秒**；默认超时正是妥协（Sei 2 s、CCF 5 s、Neo4j 7 s、Diem 30 s，etcd 建议至少 **10×RTT**，[[Ambulance-OSDI26]] §2.2）。
2. **读的可见性**：「从最近副本本地读」与「线性一致」天然冲突，即使 99% 读 / 1% 写的极端友好负载，传统方案仍把客户端推回 leader（[[Bodega-OSDI26]] 图 1）。
3. **顺序语义**：Pompe 的 *ordering linearizability* 只约束「时间戳明确分离」的请求，对同时到达者一言不发——而这恰是网络优势的空间：抢跑在以太坊 32 个月内影响约 **8900 万美元**清算收益，三明治攻击提取超过 **1.74 亿美元**（[[Zhang-OrderedConsensus-OSDI26]] §2.1）。
4. **状态机语义**：共识只保证「同一顺序」，不保证「同一语义」。S3 的 `GetObject` 有 **21 个输入/36 个输出参数**，至少 $10^{25}$ 种「输入 × 状态」组合，而日常 CI/CD 校验只能逐个拦截偏差（[[Jaber-StatefulModels-OSDI26]] §1）。

第 2、3 项是本届新增，第 4 项指向一个长期空白：**社区验证了几十年的「顺序」，而客户代码实际依赖「顺序 + 响应字节」**。

---

## 核心机制与技术分类

### 1. 故障检测：与时钟赛跑 vs 与对手赛跑

| 路线 | 代表 | 机制 | 检测代价 |
|---|---|---|---|
| 超时（destructive + blocking） | Autobahn、Raft、etcd | leader 与时钟赛跑，超时即换主 | 误判健康 leader，旧 leader 在途提案破坏活性 |
| Hedging（基于时间的让步） | QuePaxa、ParBFT2 | 给 leader head start，其他副本错峰提案 | 仍阻塞：须空等完整 hedging delay |
| 协作式异步 | SMVBA、VABA | 所有副本都提案 | 公共路径 6 个消息延迟，吞吐低 |
| **协议操纵的赛跑** | [[Ambulance-OSDI26]] | 把防等价阶段变赛场：leader 走 2 消息延迟全互联（sports car certificate），普通副本走 3 消息延迟线性道（truck certificate），收到 $n-f$ 个 truck certificate 即判定比赛结束 | **零**：赛跑形成的 certificate 直接用于恢复 |

[[Ambulance-OSDI26]] 提出的两条判据——检测必须 **cooperative**（不破坏在途提案）且 **productive**（检测期间的工作直接推进提交）——是这一谱系最清晰的准则。恢复路径故意**反序**：副本先各自跑完防等价持久化，**直到 quorum 完成后才揭示赢家**（阈值签名份额对 view 号签名得 $\sigma$，$E = h(\sigma) \bmod n$），避免异步模型下对手定点狙击新 leader。代价是恢复期望 **9.5–10.5 个消息延迟**、公共路径回到 **3 个**（与 PBFT 持平）；生产中 $n=40$ 跨 20 个 AWS 区域把 p99 从 **1.27 s** 压到 **662 ms**（1.92×），中位持平。

### 2. 快路径作为横切层

[[Jetpack-OSDI26]] 把 1-RTT 快路径降级为**可插拔 shim**：命令同时送两条路径，任一路径返回即提交；快路径靠应用提供的 `Conflict(c1,c2)` 谓词在 1 RTT 内提交无冲突命令，快提交需 $f + \lceil f/2 \rceil + 1$ 个 ack 且包含所有原路径 proposer 的承诺。其最有价值的产出不是 1 RTT，而是 **view change hazard**：承诺不是宿主协议的持久状态，只存在于快路径副本的 ack 与旧 leader 的内存里。任何快路径层都必须满足 R1（恢复上一视图**所有**快提交命令）与 R2（恢复出的命令须排在新视图任何冲突未提交命令之前），而 R2 与 MongoDB 这类 pull-based Raft 的常规换主行为**直接冲突**；对应原则是「快路径维护独立视图」与「恢复集提交作为稳定性标记」。侵入性被量化到行：MongoDB **60 行**、etcd **68 行**、ZooKeeper **52 行**；代价是恢复额外 **约 1 s**（Raft）/ **1.5 s**（MongoDB），吞吐上限继承宿主（Jetpack-Raft/CURP 饱和 **12k**，SwiftPaxos 约 **19k**、EPaxos 约 **25k**）。

### 3. 定序的正确性条件：从安全性到公平性

[[Zhang-OrderedConsensus-OSDI26]] 把「公平」写成两条可检验条件：**ε-Ordering Equality**（同刻发起、规模 $n$ 的调用集合，任意全序 $\succ$ 满足 $|\Pr[\succ] - 1/n!| \le \varepsilon(n)$）与 **Δ-Ordering Separation**（早发起至少 $\Delta$ 者必排在前面）。机制是 **Secret Random Oracle**——「只在协调提交之后才揭示」的随机源，使噪声与共识决策**独立**。硬结果是一条不可消除的权衡：定理 3.1 给出 $\Delta = \Delta_{net} + \Delta_{noise}$；定理 3.2 证明把 $[0,\Delta_{noise}]$ 切成 $k+1$ 个宽 $\Delta_{net}$ 的桶后 $\varepsilon(2) \ge 1/(2(k+1))$；定理 3.3 用离散均匀分布达到下界。**公平性与「早期请求先排」存在根本张力，不是工程调优问题**。

### 4. 读的可见性：租约、栅栏与所有权

| 机制 | 载体 | 写入代价 | 恢复代价 |
|---|---|---|---|
| Leader / Quorum Leases | leader 领导权 / 可配置子集 | 后者租约动作在**关键路径**上，一点并发写即撤销 | 换主即失效 / 无限重试 |
| **Roster Leases**（[[Bodega-OSDI26]]） | all-to-all 两两授租；roster 同时编码 leader 与每个键段的 responder 集合 | 写须触达**全部 responder**（responder-covering quorum = 多数派 $\lceil n/2\rceil$ + 所有 responder） | 心跳超时 1.1 s + 租约过期 2.6 s ≈ **3.7 s** |
| Quorum-anchored read lease（[[Jetpack-OSDI26]]） | 读路径租约，与快路径正交 | 无（写仍走完整共识） | 属宿主协议范畴 |
| **Key-range guard**（[[WriteGuards-OSDI26]]） | 存储层 range→token 的**软状态** interval map | 写路径多一次条件比较（仅所有权变更时调用，30 天迁移率 **<0.2%/分钟**） | 依赖 auto-sharder 的 lease 正确性 |

[[Bodega-OSDI26]] 的技术支点是把承诺从「一维领导权」推广到 $N\times N$ 租约矩阵，于是在**没有外部 oracle** 的前提下就「哪个 ballot 的 roster 稳定」达成容错一致；工程上另有乐观挂起、早接受通知、把 `Renew` 搭在既有心跳上（无故障时 **零额外消息**，默认 120 ms 心跳 / 2500 ms 租约）三个优化；安全性还需 `T^thresh` 检查，因为「查本地最高槽」隐含「我的日志最新」，这在落后节点刚加入 roster 时不成立。

[[WriteGuards-OSDI26]] 把同一目标搬到存储层，命名并解决了**延迟写异常**：`P₁` 拥有 slice `[C₄₀,C₆₀)` 并发起带 OCC 校验的写，auto-sharder 把 `[C₄₀,C₅₀)` 重分给 `P₀`，`P₀` 读库得旧值并缓存，此时 `P₁` 的在途写才到达并通过校验——**缓存层的所有权不等于存储层的所有权**。生产中写停顿可达数分钟（GitHub 曾报告报文在途约 **90 秒**），而 key 重新分配只需 **20 ms**。最后一环由 [[Jaber-StatefulModels-OSDI26]] 补上：**predicate abstraction + all-SAT** 把 `GetObject` 的 $2^6=64$ 个谓词赋值压到 **21 个非虚假场景**，以模型逐字段比对响应，三年拦截 **372** 个偏差（**12** 个高严重度）——**「顺序正确」与「状态机实现正确」是两个独立失效面**。

### 5. 持久性与定序的分层

[[LogDrive-OSDI26]] 指出现有共享日志**可以 chaining/striping 组合，却无法用 replication 组合**——「相当于 RAID 没有 mirroring」，根因是定序与持久化被绑在同一抽象里（append 接口让每个日志自决时间戳，同一条目追加到多个日志会得到冲突时间戳）。解法是空间上分层（区别于 LazyLog 的时间分离与 Scalog 的有状态定序层）：底层 **LogDrive** 弱化到「单值寄存器 + 非线性化扫描」，靠 **LD.1**/**LD.2** 把实现压到「读尾 + 回扫 K 项」，故能直接架在 S3/DynamoDB/S3Express 上；上层 **AtomicLog** 用**无状态软状态 sequencer** 重建线性化 `checkTail`（**AL.1**）；组合子是 RAID 式的 **Striped**（RAID-0）与 **Quorum**（$W_q$、$R_q = N - W_q + 1$，单轮 ack），同一套 Conflux 可在 DynamoDB 与 S3Express 之间**无停机**切换。代价：元数据成本降到直连 DynamoDB 的 **1/10**、云成本 **1/3 以下**，换来 **6.5×** 写延迟退化（p99 约 **130 ms**）。这与 [[LibDSE-OSDI26]] 用**分布式推测执行**把「每任务同步落盘」摘出无故障路径（峰值吞吐降 **<5%**）对称——两者都在回答：**持久性是否必须待在关键路径上**。

---

## 跨论文对比与演进张力

### 张力 1：时间究竟能不能当故障判据

**Ambulance** 主张基于超时的检测对 SMR 是**机制性错误**，但附录 C 承认**局域网**下 leader 的一跳优势可能被 RTT 抖动吞掉，于是提供可配置的「dummy phases 或时间延迟」偏置——**这个补丁离它批评的 hedging 只差一层窗户纸**（叠加 $m$ 个 dummy phase 后有效启动延迟变成 $m$ 跳）。**Jetpack** 完全不重造故障检测与换主，代价是快路径在故障期间须暂停（`BEGINRECOVERY` 停掉 $v_n$ 副本集上全部请求）。**Bodega** 坦率用定时器，并自述心跳超时在**部分分区**下有活性风险。**Equal Opportunity** 引入第三种时间语义：不用时间判故障，用时间定义排序的合法性边界。

**反差点**：Ambulance 的长减速数据显示结构优势被抹平——5/7/10 s 减速下延迟 787.7/810/932 ms，而 SMVBA 追到 812/945 ms。与 Jetpack、Bodega 并列看，**「时间」从未离开设计，只是被移出了报告口径**。

### 张力 2：三种「本地线性一致读」的代价结构完全不同

| 维度 | [[Bodega-OSDI26]] | [[WriteGuards-OSDI26]] | [[Jetpack-OSDI26]] 叠加层 |
|---|---|---|---|
| 本地读延迟 | 约 **1.2 ms**（受 1 ms 请求批处理限制） | CLINK **0.5 µs–4.2 µs**；CRINK-R/L **0.65–3.2 ms** | 亚毫秒 |
| 相对基线 | 读延迟 **5.6×–13.1×**，吞吐约 **6k**（Leader Leases 1.8k / Quorum Leases 3.4k） | 比直连低 **3.6–5.2×**、比 Chrono 低 **2.2–2.4×**；CLINK 尾延迟收益三个数量级 | 只帮本地读，写仍走完整共识 |
| 代价落在哪 | **写 quorum 扩张**（须触达所有 responder），YCSB-A（50% 写）收益基本消失；适用跨 AZ 地理复制 | 正确性外包给 auto-sharder + guard 软状态易失；**限单数据中心** | 零（正交优化），适用任意拓扑 |

量化差距（0.5 µs vs 1.2 ms）揭示一个被低估的结论：**当应用能承受「有状态进程 + 所有权由外部保证」时，把线性一致读下沉到存储层比在共识层做租约快三个数量级**；反过来 Bodega 的通用性（协议无关、零应用改造）是存储层给不出的。

### 张力 3：「顺序」被拆成三个正交正确性面

**Jetpack R2** 管跨视图的**顺序承诺**（安全性面）；**Equal Opportunity** 管同刻多条命令的**顺序分布**（公平性面）；**Ambulance 赛道**管「哪条 lane 胜出决定提交顺序」，恢复时「这条命令属于哪个视图」也由赛跑结果决定（活性与顺序的耦合面）。三者互不覆盖：Jetpack 的证明对同刻排列是否均匀一言不发；Equal Opportunity 的 ε/Δ 只约束「同一时刻发起」的集合，一旦攻击者改为**延迟受害者到更晚的槽**（destructive front-running），定义即不适用。而 Ambulance 的「随机选道不可预测」与 Equal Opportunity 的「SRO 揭示前不可知」是同一类密码学随机性需求（阈值签名共同硬币），却在两个不同宿主模型里被独立发明——**不可预测随机性正在成为共识协议的一等原语**。

### 张力 4：与 ATC 2026 的印证与断裂

ATC 2026 无共识协议论文，其证据以「底座天花板」出现：RDMA 原子 CAS 上限约 **10M ops/s**（小段 READ 可达 150M ops/s），远低于多核本地访存（[[Breuil-RDMA-KVS-ATC26]]）。这刻画了共识在云上的物理约束：**跨节点同步原语的预算比本地访存低 1–2 个数量级**。OSDI 2026 则**把优化点从「减少轮次」移到「消除轮次之外的等待」**，与 ATC 2026「把关键路径上的同步挪走」同手法（Starfish 把 EC 维护搬到计算端、Breuil 用单边 RDMA 绕开 CAS 预算）——这是**印证**。

**断裂（最重要的反转）**：view change hazard 推翻 CURP 一脉「快路径 + 承诺」的隐式假设——**承诺不是持久状态，任何快路径层都必须在换主时重建它**。作者对 2000 年以来 OSDI/SOSP 的 **16 个共识系统**做兼容性调研：除 6 个已内置快路径外，剩下 10 个里 **9 个满足 PR1**（唯一违反者 EPaxos）、PR2 全部满足（违反者 Nezha）。其价值不在「某系统有 bug」，而在**「一整类层的构造方式缺两条结构要求」**。第二个断裂来自 Jaber 等的 **372 个偏差**：「共识正确性」在生产中并非瓶颈、**语义漂移才是**——把 p99 压到 500 ms 的收益会被一次错误码变更清零。

---

## 开放问题与批判

1. **恢复期可用性窗口普遍未被量化到用户可见层面**。Jetpack 只报「额外 1–1.5 s」，未报期间排队行为与恢复集大小分布——恢复集越大（命中率越高）恢复越慢，形成「收益越高、恢复越慢」的反向耦合；对 Copilot 这类抗减速协议尤其危险，因为**恢复期暂停本身就是一次全局减速**。Ambulance 的恢复是**几何分布尾部**（每 view 成功率 $(n-f)/n > 2/3$），这与它「摆脱超时」的叙事相悖。另需注意**减速模型过于干净**：`sleep` 注入的是单副本、瞬时、整段暂停，而真实 fail-slow 常是部分降速或多副本同时抖动，论文没有「两条 lane 时间差 vs 降速幅度」的实验。
2. **公平性的代价被推到尾延迟上**。Equal Opportunity 的 p99 与中位差 **1672–1816 ms**（HotStuff 为 287–592 ms），且 $\Delta_{noise}=5\Delta_{net}$ 意味着 **2400 ms** 的排序分离窗口，几乎等于整槽长度（2000 ms）——**同一槽内的命令在排序上几乎完全随机化**。对限价单撮合、拍卖结算这不可接受，而论文不评估语义正确性（如 DEX 滑点分布）；其 SRO 活性评估直接用 SGX 版，TVRF 版端到端数据缺失。
3. **跨层组合的正确性没有被一起证明**。若把 LogDrive（单值寄存器 + 窗口 $K$ 纪律）、WriteGuards（range 级软状态 guard）、Bodega（roster lease）叠在一起，谁的不变式覆盖谁？WriteGuards 的安全性论证建立在「新所有者已建 handle 且其 WG 在所有旧 WG 之后落盘」上，而 tablet 重启会清空 guard——**「空对空」时旧所有者的延迟写会被接受**；论文只讨论了迁移时丢 guard「不影响正确性」。
4. **「应用必须提供正确谓词/模型」被系统性低估**。Jetpack 要求正确的 `Conflict`，KV 一行可判，但范围查询、SQL 谓词、次级索引都要应用自定义索引或粗粒度跟踪；论文只实现 KV 接口、**无非 KV 实验**，而真实数据库主要收益恰在这些场景。Jaber 等的覆盖率同理：$10^{25}$ 组合数与 212400 个场景都由**人工定义的类别数**推导，first-error 假设（错误响应短路）更是黑盒断言——若 SUT 惰性校验，工具会**系统性漏掉**后续参数的缺陷。
5. **缺少横评平台与统一成本口径**。Bodega 的 `Summerset`（**25.6k 行** async Rust、五协议同一代码基 + TLA⁺ 规格）是本届唯一可复用的共识对比平台，但只覆盖 CFT 与读路径；Jetpack 的六套集成宿主各异，跨论文数字不可直接比较。成本口径更混乱（行数 / 美元 / 吞吐 / p99 各说各话），没有一篇把「$/Mops × 恢复目标 × 故障模型覆盖率」放进同一张表。此外 **BFT 与事务型共识仍被排除在主流加速路线之外**（Jetpack 明确把 Tapir/Janus 式事务提交与 PBFT 入 Non-goals）：Ambulance 的赛跑能否用 crash 检测替代减速检测推广到 CFT、LibDSE 与 SpecLog 式「在共享日志排序层内部推测」如何合并，都还未被尝试。
