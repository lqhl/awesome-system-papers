---
type: paper
title: WriteGuards：用区间级写入栅栏支撑强一致的分布式缓存
full_title: "WriteGuards: Distributed Storage Support for Strongly Consistent Caches"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-mao-ziming-writeguards.pdf]]"
source_md: "[[osdi26-mao-ziming-writeguards.md]]"
tags: [linearizability, distributed-cache, fencing, auto-sharding, tidb, delayed-writes]
updated: 2026-11-30
---

# WriteGuards：用区间级写入栅栏支撑强一致的分布式缓存

> **原题**：WriteGuards: Distributed Storage Support for Strongly Consistent Caches

## 核心问题与洞察

数据治理（Unity Catalog 每个请求都要查当前权限）、查询协调（要读最新 session 状态）、广告竞价与金融交易都需要**线性一致读**，但走存储每次要网络往返、序列化、事务处理，尾延迟在毫秒级（§3.3）。旁路缓存能把延迟压到亚毫秒，但只提供最终一致：值在写之后立刻变陈旧，靠 TTL / 轮询 / 显式失效兜底（§3.4）。于是"低延迟 + 线性一致 + 高可用"难以同时成立。

自然的解法是**写穿式（write-through）缓存**：所有写都流经缓存再进存储，则缓存所有者可以只从内存服务读。但这立刻撞上一个论文命名的**延迟写异常（delayed-writes anomaly）**（§4，图 5）：

> Pod `P₁` 拥有 slice `[C₄₀,C₆₀)`，发出带 OCC 校验的写"若 C₄₅ 当前版本是 V₁ 则写 V₂"。auto-sharder 把 `[C₄₀,C₅₀)` 重新分给 `P₀`。`P₀` 从数据库读到 V₁ 并缓存。此时 `P₁` 的写**才**到达、通过版本校验、提交 V₂。存储里是 V₂，而 `P₀` 缓存并返回 V₁——线性一致性被破坏。

关键在于：**缓存层的所有权不等于存储层的所有权**。`P₀` 从未在存储侧建立所有权，因此无法阻止旧所有者的写落地。这不是假想：生产中观测到写停顿数分钟（损坏 NIC 与激进 TCP 退避），GitHub 曾报告报文在途约 **90 秒**（§4.1），而 key 重新分配只需 **20 ms**——相差三个数量级。

现有防法都不合用（§4.2）：每次读都去存储校验版本（Version，延迟与负载吃掉缓存收益）；把首次读变成元数据写（把写放到读的关键路径）；Chubby sequencer（**需为每个缓存 key 申请 lease 并在 per-key 粒度维护 sequencer 状态**，几亿 key 时 lease 服务与存储后端全被压垮）；TrueTime 式时间戳栅栏（需专用时钟硬件，`T` 在"误拒合法写"与"延长不可用窗口"间硬性权衡）；靠超时近似（异步系统写延迟无上界）。

**核心洞察**：把栅栏的**粒度从 key 提到 key range**。所有权本来就是在 range 上授予的（lease 也是 range 级），那就让存储维护一张"key range → 不透明 token"的软状态表，写路径多一次条件比较、读路径零协调。所有权变更时新所有者先在存储侧装上自己的 token，旧所有者的在途写因 token 不匹配被拒——延迟写问题消失。这就是 **WriteGuards**。

## 核心设计

### 1. WriteGuard 原语（§5，图 6）
存储暴露两个操作：
- `SetGuard(range, guardValue)`：把不透明值 `WG` 关联到 key range。tablet server 维护**内存 interval map**（非持久化软状态），启动时用空 guard 覆盖全区间。若新 slice 跨多个 tablets，调用方按 splitpoint 拆成多次 `SetGuard`（图 6 里 `[C₄₀,C₆₀)` 被 `C₅₀` 拆成两次，分别装 `WG₅`/`WG₆`）。splitpoint 靠周期探测获得；**过期的 splitpoint 只影响效率不影响正确性**——tablet 返回 `TabletLayoutChanged`，刷新后重试。
- 写校验：tablet 只接受 guard 与当前一致（或两者都为空）的写。**向后兼容**：不用 WriteGuard 的应用不带值，空对空宓等通过，存储可统一强制检查。

存储层 resharding（§5.2）：split 时两个子 tablet 继承原 guard；merge 时保留各来源子区间的不同 guard。原型在 migration 时**直接丢弃 guard 元数据**——不影响正确性，作者实测保留收益相对于搬运复杂度可忽略。

### 2. 三条排序规则与总序（§6.2.2–6.2.3，图 7）

1. **Ownership-contained**：只有 `SetGuard` 的**开始与结束都落在同一所有权周期内**才建立 `GuardHandle`。2. **Non-overlapping**：同周期内对任一 key 至多一个覆盖它的 `SetGuard` 在途。3. **Unique-valued**：每次 `SetGuard`（含重试）都用全新值。

由此得到 **WriteGuard Ordering**：所有权周期被 auto-sharder 全序化，规则 1 保证后一周期的 handle 排在前面所有 handle 之后，规则 2 保证同周期内 WG 按调用顺序落盘，规则 3 保证值唯一。于是**任何旧所有者的延迟写都不可能匹配新所有者的相关 WG**，必然被拒；不满足规则的 WG 没有 handle，属于"irrelevant"，可存在但不被信任。

### 3. CLINK：进程内强一致缓存（§6，图 8）
三个数据结构：`CacheMap`（key → 值）、`GuardMap`（range → GuardHandle）、`OpMap`（key → 在途操作数组）。核心不变式 **LSI（Latest State Invariant）**：只有当缓存值等于存储中最新的已提交值时才可从缓存返回。

- **LSI-at-entry** 由 `SATISFIESLSI` 保证，它排除三类变更源：**前一个所有者**（无 guard handle → 不缓存）、**当前所有者**（`writeOverlap` 为真 → 不缓存）、**未来所有者**（`IsStillAssigned` 检查自 guard 安装以来所有权是否连续 → 不缓存）。
- **LSI-at-serve** 由两条机制保证：本地每次写都驱逐该 key（排除当前所有者），且返回缓存命中前校验所有权连续（排除未来所有者）。
- **写**：无 guard 或失去连续所有权则直接拒绝（这是优化，因为新 guard 装了以后写本来也会失败）；驱逐该 key；给 `OpMap` 中所有在途操作打 `writeOverlap`；写成功后仅在满足 LSI 时缓存。**超时**意味着"自己造出了一个延迟写"——清掉 guard handle、装新 guard、若仍拥有则重试。
- **热 key**：auto-sharder 先把 hot key 隔离到独占 slice，再做**非对称复制**（只复制该 key，指定一个 primary 处理写）。写走**两阶段失效**：primary 广播失效 → 副本驱逐并标记不可缓存 → 收齐 ack → primary 写存储 → 发 finish（可捎带新值）恢复。成员变更时 `Assignment Consistency` 让副本感知组所有权丢失并丢弃该 range。这与 Chubby 式 lease recall 不同：**只用于那一小撮需要复制的热 key，且失效直接在应用 pod 之间交换，存储不参与**。

### 4. CRINK-R / CRINK-L：远程强一致缓存（§7，图 9–10）
- **CRINK-R**：把 CLINK 整体部署为独立缓存服务（保留 auto-sharder 与 WriteGuard），写穿到存储。适用于不能跑有状态组件、服务方不愿暴露 schema、或请求天然跨多 key（fanout 不宜经服务方代理）的场景。
- **CRINK-L**：把一致性元数据与值存储**分层**——轻量 **version service**（同样 auto-sharded）维护版本，值放在任意旁路缓存（如 [[Redis]]）。读时并行查两者，版本匹配则返回值，不匹配回落存储；写经 version service 提交并异步推值到缓存，**传播延迟无害**因为版本不匹配必然触发存储读。好处是值缓存可独立复制扩容，且能给已有最终一致缓存"加装"线性一致。

## 关键证据

评测全在**生产集群**上（§9.1）：9 个 TiKV（各 15 GB / 30 vCPU）、6 个 TiDB、3 个 PD、6 个应用 pod（各 16 vCPU / 16 GB），集群内网延迟单位数毫秒。trace 用 Meta（约 **70% 读**、中位值 **10 B**）、Twitter（读 82–99% 到写 31–50%、值 **230 B**）、Unity Catalog 内部 trace（**99.4% 读**、值约 **23 KB**、**每请求需 6–8 次存储取数**）。

| 方案 | P90 读延迟 |
|---|---|
| Storage（直连 TiDB） | **4.8–10.3 ms** |
| Version（每次读校验版本） | **3.3–9.0 ms**（仅微幅改善，延迟仍由访问存储主导） |
| Chrono（5 s attempt timestamp） | **2.3–5.5 ms** |
| **CRINK-R / CRINK-L** | **0.65–3.2 ms**（比直连低 **3.6–5.2×**，比 Chrono 低 **2.2–2.4×**） |
| **CLINK** | **0.5 µs–4.2 µs**（从 10.3 ms 到 4.2 µs） |

- CLINK 的尾延迟收益达**三个数量级**，因为它在应用地址空间存值、读路径完全无协调。
- **吞吐**：近线性扩展，**约 100 万读/秒/核**，24 核达 **22.8 M QPS**（作者声明原型未做无锁索引、高级驱逐、cache 友好布局与内核旁路，数字不代表 SOTA 缓存）。
- **WriteGuard 开销**：75% 存储层 CPU 下纯写压测吞吐与延迟**均无可测影响**；`SetGuard` 只在分配变更时发生（图 14：3 个关键服务 30 天迁移率通常 **< 0.2%/分钟**），不在每写路径上。
- **实现成本**：auto-sharder 约 **12000 行 Scala**（借鉴 Centrifuge）、缓存 **6000 行 C++**；TiDB 侧 **717 行 Rust（TiKV）+ 229 行 Go（SQL 层）+ 57 行 Go（PD）**，共约 1000 行、**约 1 人月**。
- **可用性**：非计划重启约每 **750–2000 次重启**出现 1 次（图 4，86 个分片服务 3 个月），100 pod 服务约**两个月一次**；即使单 pod 不可用 30 秒且影响 1% key，日可用性仍 **> 99.999%**，写不可用 **< 0.001%**。0.5% churn 下 CLINK 保持 **100% 可用**且延迟不变（分配调整 < 20 ms）。
- **写流量敏感性**：Unity Catalog trace 上把读转成写后延迟平稳（写分散）；但**对抗性单 key 压测**下写 QPS 达 **80 / 200 / 400** 时 P99 / P90 / P50 分别抬到存储水平（2–2.8 ms），因为写期间禁止填充缓存。**非对称复制**随读 QPS 自动加副本、写尾延迟小幅上升；标准 16 核 pod 触发 5 副本需单 key **8000 万+ QPS**（实验刻意调低 pod 容量）。

## 隐含假设与批判性分析

1. **WriteGuard 是"软状态"，正确性依赖"所有权周期由外部保证全序"**：§5.1 明确 guard 不持久化、tablet 重启即清空。这在 **tablet 重启与应用 pod 所有权变更交错**时留下一个未展开的窗口：若 guard 全为空而旧所有者的延迟写恰好此时到达，空对空匹配会被接受。论文论证（§6.2.3）建立在"新所有者已建 handle、且其 WG 在所有旧 WG 之后落盘"之上——存储侧状态一旦清空这个前提就失效，只能靠 resharding 时重新 `SetGuard` 兜底。作者在 §5.2 讨论了迁移时丢 guard"不影响正确性"，但**没讨论 tablet 崩溃重启**与在途延迟写的组合。
2. **`IsStillAssigned` 是正确性的关键支柱，却只被当作"轻量 lease 检查"**：LSI-at-serve 完全依赖它排除"未来所有者"的变更，这意味着 **auto-sharder 自身必须永不出错**（不能出现短暂的"两个 pod 都认为自己拥有"），而论文对它的实现只有一句"变更时旧所有者显式放弃 lease"。这是把共识正确性整体外包给 auto-sharder——与 Chubby 把压力放在 lease 服务上同源。
3. **写密集与热 key 场景下 CLINK 退化得比预期更早**：对抗性实验里单 key **80 写/秒**就让 P99 抬到存储水平。作者用"生产里单 key 写 QPS 远低于此"消化该数字，但**这恰恰把系统能力绑定在"写分布足够散"这一统计特性上**。权限表、配额计数器、在线特征这类高频更新的元数据天然就是热写 key，而它们正是 §1 举的激励场景——论文没给这类负载的评估。
4. **Chrono 对比有失公平的风险**：CRINK 的 2.2–2.4× 优势主要归因于 Chrono 用 **5 秒** attempt timestamp 导致写后 5 秒内不可缓存（论文自算：单 key 写频率高于每 50 秒一次，命中率掉到 90% 以下）。这是**参数选择**而非架构必然：更小的 `T` 会让 Chrono 更好（代价是误拒写）。论文采纳"推荐默认值"但没做 `T` 扫描，因此更像"默认配置对比"。
5. **适用边界比字面更窄，且跨 DC 被排除**：CLINK 要求应用能跑有状态进程并接受弱化的运维隔离；CRINK-R 要求缓存服务共享 schema 访问；CRINK-L 要求客户端并行两路查询——三条都不是"透明的"，实际迁移需库接入。而 §1 末尾声明"范围限于单数据中心"并承认跨 DC 收益更大，意味着 2.2–2.4× 是在"内网单位数毫秒"下取得的；WAN 延迟会同时放大 CRINK 与基线，相对优势可能改变。
7. **与作者自述局限的差异**：作者列的是"原型未优化原始性能""不跨 DC""未探索 guard 数量上界"。本文认为更实质的是：**(a)** 正确性把 auto-sharder 的正确性与 tablet 软状态的易失性放在同一信任链上；**(b)** 收益对"写稀疏且分布散"的统计假设敏感。反过来，论文最强的是**贡献的形状**：它没提出新系统，而是提出一个**约 1000 行、1 人月就能加进现有分布式库的原语**——"补齐生态缺失接口"的定位比性能数字更有长期价值。

## 关联脉络

- **直接对手**：Chrono（Dropbox，per-key 提交时间戳上界 + 存储侧拒绝超界写）、Chubby（sequencer + per-key lease，代表"紧耦合 + 不可扩展"一极）、TxCache（OSDI'10，进程内缓存事务一致性，但只针对单一关系型库、不保证最新提交、不处理所有权漂移）。
- **旁路/最终一致缓存谱系**：Facebook TAO 与 memcache@Facebook（生产级最终一致缓存标杆，也是"存储会是瓶颈"的原始证据）、[[Redis]]/Memcached（CRINK-L 可直接搭配的值层），以及 Segcache/FrozenHot/GL-Cache/FIFO queues 等淘汰方向（正交）。
- **auto-sharding 与所有权**：Slicer（OSDI'16）、Centrifuge（integrated lease management + partitioning，本文 auto-sharder 蓝本）、Shard Manager（SOSP'21，滚动重启时的状态迁移）。
- **一致性原语的思想来源**：Spanner 的 TrueTime 路线、fencing token（Chubby sequencer 的经典用法）——WriteGuard 本质上是**把 fencing token 从"每个租约"搬到"每个 key range"并做成软状态**。
- **同期存储与数据系统工作**：[[ValScope-OSDI26]]（DBMS 逻辑 bug 的变异测试）、[[Bodega-OSDI26]]（用 roster lease 实现任意时刻任意位置的本地化线性读——同攻"线性一致 + 低延迟"但走共识/租约路线，与本文正交）、[[FORGE-OSDI26]]（内存分离式缓存中的同步放大）。
- **实现基础**：[[RocksDB]]/TiKV（存储引擎侧改动载体）、[[Kubernetes]] 式集群管理与滚动升级。
