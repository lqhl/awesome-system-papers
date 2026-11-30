---
type: paper
title: Bodega：用 all-to-all roster lease 在任意节点、任意时刻提供本地线性一致读
full_title: "Bodega: Localized Linearizable Reads at Anywhere Anytime via Roster Leases"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-hu-guanzhou.pdf]]"
source_md: "[[osdi26-hu-guanzhou.md]]"
tags: [linearizability, leases, consensus, local-reads, wide-area]
updated: 2026-11-30
---

# Bodega：用 all-to-all roster lease 在任意节点、任意时刻提供本地线性一致读

> **原题**：Bodega: Localized Linearizable Reads at Anywhere Anytime via Roster Leases

## 核心问题与洞察

云时代的关键数据被复制到多个地理位置不同的可用区，以抵御断电、火灾、运维误删这类相关故障（§1）。副本分散换来了韧性，但法定人数往返（quorum round trip）把延迟钉死。读通常占工作负载的多数，因此"从最近副本本地读"是最直接的收益点。

**为什么现有方案都不够**（§1，§2.3，图 1、图 3）：作者用图 1 点破问题——5 站点集群、S0 为 leader、S4 可为本地读副本、**99% 读 1% 写**这样对现有方案最友好的负载下，靠近 S4 的客户端仍大量被推回 S0。逐条拆解：MultiPaxos/Raft/VR 把读与其他命令一视同仁，每次都要触及多数派；Leader Leases 只保护"稳定领导权"，只有 leader 能本地答读、客户到 leader 的 RTT 依然存在；EPaxos/Mencius/SwiftPaxos 等无主多主能取更近 quorum，但对命令干扰敏感、EPaxos 还得退化为 leader-based；PQR 只在读上做无主优化（就近多数派 + `rinse` 轮询），尾延迟上不去；**Quorum Leases** 允许给 follower 授租约，但租约守护的是"单条写"，一丁点并发写就撤销，且租约动作在**关键路径**上、失败时无限重试；Hermes/Pando 需要外部协调者，把容错降级为外部服务的容错。

**核心洞察**（§3）：把"谁能本地答读"从**一个 leader** 推广为**任意副本子集**，并把维护该子集的一致元数据从关键路径挪走。作者定义 **roster** = 集群元数据，同时刻画 (i) 当前 leader 节点 ID；(ii) 对每一（段）键，哪些节点是 **responder**（有资格本地答读的副本）。leader 隐含是所有键的 responder。**Roster Leases** 则是对 Leader Leases 的 **all-to-all 推广**：每个节点与所有对等节点两两授租，从而在**没有外部 oracle**（self-containment）的前提下就"哪个 ballot 的 roster 稳定"达成容错一致。这是全文的技术支点——把承诺从一维领导权推广到 N×N 租约矩阵，使"任意子集作为 responder"获得与 leader 同等的安全性基础。

## 核心设计

### 1. 写路径：responder-covering quorum（§3.2.1）

写仍走 leader-based MultiPaxos，只改提交条件：除多数派 $\lceil n/2 \rceil$ 个 AcceptReply，还**必须收到该键所有 responder 的回复**。这是任何本地线性一致读都必须付的代价。作者论证它通常很小：leader 一般到各副本距离较均匀，而写本来就要到多数派；只有"遥远 responder"才会痛（§6.3 图 17）。

### 2. 读路径：三种情形 + 乐观挂起 + 早接受通知（§3.2.2，图 4）

客户端把读发往该键**最近的 responder**，responder 接读后分三支：**我是 leader** → 直接返回本地已提交的最大槽位值（无需担心在途写）；**我既非 leader 也非该键 responder**（图 4 的 S1）→ 拒绝并**重定向**到邻近 responder 或 leader；**我是非 leader 的 responder** → 查本地该键最高槽位，**已提交**则立即返回（图 4 的 S4），**未提交**则走**乐观挂起**。

**乐观挂起**是本文最实用的工程优化。responder 预期与 leader 连接健康、在途写会很快提交，于是把读**挂在对应槽位的 pending 集合**里，等提交后再释放，而不是拒绝让客户端重试（无故障时通知至多 1 个 RTT）。关键是**不会无限阻塞**：只要槽位变 committed，挂起的读立即释放，即使写是持续不断的——因为挂起绑定的是"特定槽位"而非"写流量静默"。为兜住 leader 漏通知，客户端发读时启动 `unhold` 超时，超时后带**同一 req ID** 向另一 responder 或 leader 重发（读幂等），取最早回复。

**早接受通知**：follower 回 Accept 时**额外广播**给该键的 responder；收到 $\lceil n/2 \rceil$ 个通知（含自己）即可断言该 pending 槽位必然提交（即使有少数派故障）。作者称这**平均把挂起时间减半**，写流量上升时可关。

### 3. Roster Leases：状态与激活（§3.3.1，图 5）

每个节点**同时是 grantor 与 grantee**，为每个对等节点 P 维护 grantor 侧 `T_guardTo,P`/`T_renewTo,P` 与集合 `{}_guardTo`/`{}_renewTo`、grantee 侧对应四个结构，以及 `T^thresh_P`（**S 从 P 收到的最高 accept 槽号**）。

激活：节点 X 想启用新 roster，构造唯一更高 ballot（`(n+1)` 拼接自身 ID）并广播 $\langle bal', ros'\rangle$；任何首见该 ballot 的节点在**安全撤销/等待过期**旧租约后，调 `initiate_leases(bal')` 与所有节点**并行**跑 guard + renew。持有租约数 $|\{\}_{renewBy}| \ge \lceil n/2 \rceil$ 时，它知道至少多数派与自己持有同一最新 $\langle bal, ros\rangle$ 且这样的 roster 至多一个——这就是 **stable** 前置条件。

**安全阈值（公式 1）**：仅租约数不够。直接查本地最高槽隐含"我的日志最新"，而这在落后节点刚加入新 roster 的短窗口内不成立。因此 Guard 额外携带"S 曾 accept 的最高槽号"存入 `T^thresh`；节点只有**已提交到 `T^thresh` 中第 $\lceil n/2 \rceil$ 小的槽号**时才允许本地读（图 5 中 S4 未达到）。检查失败则退化为经典共识，如同一次写。

### 4. 撤销、过期与心跳搭车（§3.3.2–§3.3.3）

`initiate_leases` 之前必须**同步** `revoke_leases(bal)`：清空 `{}_guardTo`、广播带旧 ballot 的 Revoke，对端移除并回 RevokeReply。快路径下**整个 roster 变更只需两轮消息**（撤销 + guard 初始化），只有故障才等过期。

最漂亮的一招是**搭心跳**：`Renew`/`RenewReply` 全挂在既有周期心跳上（心跳附带 $\langle bal,ros\rangle$ 以发现变更），无故障时 roster lease **零额外消息**。默认值：$T_{hb\_send} = 120$ ms、$T_{hb\_fail} \approx 1200$ ms、$T_{guard} = T_{lease} = 2500$ ms，并给出按集群规模推导超时的经验公式（公式 2）。细粒度键范围的 roster 可达数十 KB，故实现区分**轻量心跳**（只带 ballot）与**完整心跳**（变更时才发）。

### 5. 形式化对比与证明（§4，表 1）

表 1 建模四类延迟：$w$ 写、$r$ 静默读、$r^*$ 有干扰写的读、$d^*$ 退化时长，自变量为 $L_c$（客户到 leader RTT）、$L_s$（到最近服务器）、$Q_m$、$Q_s$、$Q_a$，典型 WAN 下 $L_s \ll L_c \approx Q_m < Q_s < Q_a$。Bodega 在 $w$、$r$、$r^*$、$d^*$ 上同时最优且保留容错与可配置性——这就是设计空间里"新点"的确切含义。安全性（§4.3）对本地读三分情形（写提交于 ballot $>$ / $=$ / $<$ 稳定 ballot），第三种靠**多数派交集**：任一 $m$ 大小的 `{}_renewBy` 子集至少有一个 grantor 授租前已 accept 该写，故其 `T^thresh` ≥ 该槽号。活性：旧租约过期后可在健康多数派 $M$ 上完成 roster 变更，把 leader 与 responder 都限制在 $M$ 内。

## 关键证据

**实现**（§5）：`Summerset`，async Rust/tokio、无锁、协议无关的复制 KV 存储，共 **25.6k 行**——13.6k 基础设施 + MultiPaxos w/ Leader Leases（2.5k）、EPaxos（3.1k）、PQR（2.8k）、Quorum Leases（3.2k）、Bodega（3.0k）；附完整 TLA⁺ 规约（附录 A）。

**测试床**（§6）：**WAN** 跨 5 个 CloudLab 站点（WI/UT/SC/MA/APT），**GEO** 用 5 台 c220g5 + `netem` 注入既有工作的 Google Cloud RTT；NIC 1 Gbps、内核 6.1.64、绑核。50 个闭环客户端（每站点 10 个）、1k 个 8B 键、128B 值，写比例 0%/1%/10%。所有协议统一 120 ms 心跳、1200±300 ms 心跳超时、2500±100 ms 租约。

| 结论 | 数字 |
|---|---|
| 平均读延迟加速（中等写干扰） | 相对既有方案 **5.6×–13.1×** |
| 吞吐上限（WAN，10% 写，图 10） | Leader Leases 约 1.8k、PQR+LdrLs 约 2.2k、Quorum Leases 约 3.4k、**Bodega 约 6k** |
| 低负载读延迟 | Bodega 比 Quorum Leases 好 **1.5×** |
| 干扰写造成的退化时长（图 12） | Quorum Leases 两变体退化到 40 ms（=到稳定 leader 的平均 RTT）；**Bodega 缩短到约 25 ms** |
| 常规 roster 变更（图 16） | **约 75 ms**，约 2 倍集群 RTT |
| 故障引发的 roster 变更 | 约 800 ms 崩溃 → 约 1.1 s 后心跳超时触发新 roster → 再等 **2.6 s** 租约过期 |
| YCSB-C（0% 写）读延迟 | 非线性的 etcd(stale)/ZK 约 0.3 ms 且吞吐高 10 倍以上（但**不线性一致**）；Bodega 约 1.2 ms（受 1 ms 请求批处理限制） |

**写干扰是分水岭（§6.1，图 9）**：0% 写时两者本地读都接近零；10% 写时 **Quorum Leases 几乎退化回 Leader Leases**，Bodega 仍把读延迟压在接近零。

**极端故障仿真（§6.3，图 15）**：10 ms 时间片蒙特卡洛，**每秒 0.5% 故障率**（作者强调远高于真实服务器）、**每秒 1% 恢复率**；每次故障给 3 秒零吞吐（租约过期）、每次 responder 恢复给 100 ms 零吞吐（主动 roster 变更）。在 100 万模拟秒上 Bodega 仍比 Leader Leases 高 **2.2×** 吞吐。

**宏观基准（§6.4，图 19）**：YCSB（A 50% 写、B 5%、C 0%、D 5%、F 25%）对比 etcd（默认 Raft / stale）与 ZooKeeper（默认 ZAB / sync）。Bodega 在全部负载上**追平甚至超过顺序一致的 ZooKeeper** 并与 stale etcd 持平——而这两者的读都**不是线性一致**的。Uniform 分布下写延迟接近 ZK，因为全体节点都是 responder。

**调优空间（§6.3，图 17–18）**：增加 responder 使读延迟趋零、写延迟上升；扩大键覆盖是同一权衡。默认启发式（§5.1）：周期检查时若某键 **> 95% 为读**，则把承载 **> 20% 读**的邻近服务器设为 responder。

## 隐含假设与批判性分析

1. **写代价随 responder 集合增长，Bodega 无法回避**：所有本地读安全性都建立在"写必须触达全部 responder"上（§3.2.1）。以 Uniform 分布把 5 个站点全设为 responder 时，写就退化为 $Q_a$，这解释了 YCSB-Uniform 下写延迟逼近 ZK。缓解手段是**精细 roster**（只对读密集键、只对真靠近读的站点开），但图 17–18 说明权衡下限由**键的读写比分布**决定而非协议本身；写占 50% 的 YCSB-A 收益基本消失（§7 也承认）。
2. **依赖有界时钟漂移，且默认租约 2500 ms 意味着故障恢复期长达数秒**：实测故障路径是"1.1 s 心跳超时 + 2.6 s 租约过期"，即单 responder 故障造成 **约 3.7 秒**写阻塞（图 16 中写入立即阻塞，读仍本地服务但 roster 未更新）。§7 承认心跳超时做 step-up 在**部分网络分区**下有活性风险（可用 pre-vote 缓解），但未实测分区场景。
3. **roster 的"最优选择"被推到论文之外**：作者明说本文只做**机制**不做**策略**（§3.1），默认启发式极其粗糙——不感知客户端迁移、不感知写热点漂移、不做成本模型。而 §6.3 显示读/写延迟对 responder 选择高度敏感，实际效果因此高度依赖一个论文没提供也没评估的调优器（提到可用 straggler detection 剔除 fail-slow 节点，但未实现）。
4. **`T^thresh` 安全条件与"快照 + 日志截断"的交互**：§5.3 说本地读若落在被截断日志之前就直接查快照，但阈值检查针对的是**槽号**。若 responder 因快照/追赶跳过中间槽，它如何界定"已提交到第 k 小槽号"？§4.3 Case #3 的论证依赖"写出现在 S 的日志中"，在快照路径上需额外归纳，而 TLA⁺ 规约（附录 A）是否覆盖截断未被正文说明。
5. **对 etcd / ZooKeeper 的对比不完全对等**：ZK 默认模式**不是线性一致**（本地读可能读到旧值），etcd 默认读 > 50 ms 是因为没有租约。所以"追平 ZK"实质是"用线性一致追平了非线性的 ZK"，结论有力；但公平的对手应是 "ZK + ReadIndex/lease read + follower read" 这类工业实践组合，论文没有构造。且 ZK 的劣势部分来自 JVM 开销（Summerset 是原生 Rust），吞吐数字有系统性偏差。
6. **roster lease 与 broadcast-based 随机共识的相似性未被利用**：§7 自述其激活与广播式（随机化）共识相似，是"非对抗环境下 all-to-all 广播做 one-of 协议的实用应用"。这既是洞察也是坦白——安全性本可不依赖定时器而用异步共识直接建立 roster 一致（代价是更多轮次）。论文选了租约换取关键路径零开销，却**没把两条路线放进同一实验**，故"租约是必要的"缺乏直接证据。

## 关联脉络

- **直接前身**：Leader Leases（稳定领导权，本文的推广起点）、Quorum Leases（可配置子集授租，最直接对手，三处不足被逐条针对）、Megastore（首个给全副本授读租约，但需外部协调者、写时需额外 RTT 撤销）。
- **被对比的读优化路线**：PQR（就近多数派读 + rinse）、EPaxos（依赖图无主共识）、SwiftPaxos（慢路径 1.5 RTT）、Mencius（轮转 leader）、WPaxos（按键分区多 leader）、Flexible Paxos（非对称 quorum 的理论源泉；Bodega 是其带租约的容错版本）。
- **生产系统参照**：etcd、ZooKeeper、Chubby，以及 Spanner / CockroachDB / TiDB / ScyllaDB / Physalia 等下游栈。
- **同批次相关论文**：[[Jetpack-OSDI26]] §6.3.2 同样用 quorum-anchored read lease 做本地读——它把租约当作 fast path 的正交优化，Bodega 把租约当作"任意副本可答读"的安全基础，两者可叠加；[[Ambulance-OSDI26]] 关注 BFT 写路径在减速下的鲁棒性，与本文"读路径本地化"互补；[[Zhang-OrderedConsensus-OSDI26]] 关心同一时刻多条命令的**顺序**公平性，与本文"读能否本地看到最新值"共同刻画共识在顺序与可见性两个维度的边界。
- **工程遗产**：`Summerset`（25.6k 行 async Rust，五种协议同一代码基、开源 artifact）本身是可复用的共识协议公平对比平台。
