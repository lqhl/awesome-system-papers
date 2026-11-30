---
type: concept
title: 存储可靠性 (Storage Reliability)
aliases: ["Storage Reliability", "Durability", "Fault Tolerance in Storage", "Integrity Protection"]
tags: [erasure-coding, ransomware-defense, linearizability, shared-log, tcb, durability]
updated: 2026-11-30
---

# 存储可靠性 (Storage Reliability)

存储可靠性在任何系统里都是**一组职责**而非单一属性：**持久性**（数据不丢）、**完整性/不可篡改性**（不许被恶意改写）、**可见性一致性**（读到的必须是已提交的最新值）、**可恢复性**（故障后能回到某个正确状态），以及它们共同的成本项（空间放大、修复流量、尾延迟）。

2026 年的核心分歧不是「如何实现这些保证」，而是**「每项职责应该住在哪一层」**：介质/条带层（[[WiseCode-OSDI26]]）、块设备固件层（[[TimelockDrive-OSDI26]]）、存储服务层（[[WriteGuards-OSDI26]]）、定序/持久化分层（[[LogDrive-OSDI26]]）、网卡数据面（[[DPA-Store-OSDI26]]），还是干脆不下沉、改用**跨任务调度**在既有层上省出冗余（[[DeclarativeIO-OSDI26]]）。每次下移都在缩小 TCB 或消除一次搬运，每次上移都在换取通用性——本文的主轴就是这条轴线上不可兼得的取舍。

---

## 概念定义与问题空间

四类失效源各自对应一种被反复误判的代价：

1. **介质与节点失效**：宽条带纠删码是同时压低空间开销与 MTTDL 的唯一手段——从 $(11,8)$ 到 $(106,100)$，开销从 **1.375** 降到 **1.06**，MTTDL 反而从 $3.0\times10^{11}$ 年升到 $5.4\times10^{16}$ 年（[[WiseCode-OSDI26]] §2.1）。而宽条带里 **99.2%**（Google）/ **98.08%**（Facebook）的降级条带是单块失效，故目标明确到「把单块修复流量压到最低」——这恰是标量码做不到的。
2. **恶意软件与被盗凭据**：2024 年 **67%** 的医院机构遭遇勒索攻击，**95%** 被勒索组织称攻击者尝试破坏其备份、其中**三分之二成功**；近三分之二的攻击利用**人为失误**窃取凭据，故「把权限管好」本身不成立（[[TimelockDrive-OSDI26]] §1）。已有加固（保留策略）全部实现在**会被攻破的版本系统内部**——RSSD 的 trimming attack 已实证其可绕过。
3. **所有权漂移与延迟写**：缓存层的所有权不等于存储层的所有权。生产上写停顿可达数分钟（GitHub 曾报告报文在途约 **90 秒**），而 key 重新分配只需 **20 ms**——相差三个数量级，于是「读了库再缓存」的窗口里可以插进旧所有者的写（[[WriteGuards-OSDI26]] §4）。
4. **元数据层的组合性缺失**：共享日志可以 chaining/striping 组合，却**无法用 replication 组合**——「相当于 RAID 没有 mirroring」，于是无法把单 AZ 的 S3Express 日志提升为跨 AZ。直接把元数据放云数据库在成本上也不可行：DynamoDB 会吃掉 K2 整体云成本的约 **75%**（[[LogDrive-OSDI26]] §2.1）。

---

## 核心机制与技术分类

| 层 | 系统 | 承担的保证 | 关键机制 | 主要代价 |
|---|---|---|---|---|
| 条带/编码层 | [[WiseCode-OSDI26]] | 空间开销 + 单块修复流量 + MDS | MSR 模板展开、分治系数验证、两阶段编码 | $\alpha$ 离散、RP 下前台读延迟 |
| 块设备/固件层 | [[TimelockDrive-OSDI26]] | 时间维度上的不可篡改性 | transient immutability、append-only TD-log、delegate-but-verify | 元数据不可覆盖、恢复需全量扫描 |
| 存储服务层 | [[WriteGuards-OSDI26]] | 线性一致的缓存可见性 | range 级 guard（软状态）+ 外部所有权全序 | 正确性外包给 auto-sharder |
| 定序/持久化分层 | [[LogDrive-OSDI26]] | 可组合的持久性 | 弱 `weakTail` 原语 + 无状态 sequencer | 写延迟 6.5× |
| 数据面/网卡层 | [[DPA-Store-OSDI26]] | 有序 KV（range + 点查） | 索引全驻 DPA、值留主机、RCU 缝合 | 权威状态在易失内存、无 exactly-once |
| 任务/调度层 | [[DeclarativeIO-OSDI26]] | **不新增**保证，只降冗余 IO | 声明式接口 + rate-based planner（见张力 4） | 需全组织改接口 |

### 1. 编码层：用模板展开驯服宽条带（[[WiseCode-OSDI26]]）

向量码理论上能同时拿到 MDS 与信息论下界 $(n-1)/m$，但在 $n \approx 100$ 时撞上三重壁垒：Clay 达最低流量需 $\alpha = 4^{26}$；RS-ET 的系数搜索需 **1130 小时**；生成矩阵每列非零元多达 **126** 个、标准编码吞吐只有 **97 MB/s**。WiseCode 的解法是**把窄的 MSR 码当模板反复实例化再拼接**：取 $(n_{msr}, k_{msr})$ 模板（与目标共享 $m$、$\alpha$），实例化 $\lceil n/n_{msr}\rceil$ 次并把索引相同的子条带拼接，于是 $\alpha = m^{\lceil n_{msr}/m\rceil}$ **与 $n$ 解耦**；修复流量有干净的解析式 $\text{traffic}/\alpha = \frac{n-1}{m} + \frac{m-1}{m}z$（$z$ 为 sibling 数，第一项即下界），这解释了「取 $n_{msr}$ 最大的模板」这一唯一选择。配合**分治系数验证**（全局失效可解码当且仅当其所有组内局部失效可解码，于是只验 $0.3\%$ 的失效）把系数搜索压到 **3 分钟以内**（>20,000×），**两阶段编码**把乘法数从 $O(km\alpha^2)$ 降到 $km\alpha + O(m^3\alpha)$，最多削减 **94.6%**。结果：$(104,100,64)$ 只比最优高 **22.3%**（用 512 MB 块 / 128 KB 子块做到 $(104,100,4^6)$ 时只高 **9.9%**），等开销下修复吞吐是 UCLRC 的 **2.18×**、叠加 RepairBoost 后 **2.38×**；因完整保持 MDS，放置约束被极大简化——只需保证同机架内不超过 $m$ 块。

### 2. 固件层：把时间锁下沉到物理块（[[TimelockDrive-OSDI26]]）

TD 对每个物理块提供 **transient immutability**：块被写后可指定时长 $\delta$，期间**任何软件（包括被完全攻破的版本系统与 root）都无法修改它**，于是版本系统整体搬出 TCB，只剩约 **400 行**、经 Dafny 验证的 checker。两处设计是支点：**两态倒计时**（块先进 **frozen** 无限期保护，用户显式 unfreeze 后才进 **countdown**、从解冻时刻再禁写 $\delta$——否则用户必须预知数据还要活多久）与 **delegate-but-verify**（TD 禁止覆盖任何块，**连自己的元数据也不行**，故元数据做成 append-only TD-log，每个 entry 的 timelock 同时覆盖它引用的地址**和它自己所在的 log block**，递归问题被一次消掉；整条 log 扫描太慢，于是把缓存**委托给不可信主机**，用 BLAKE3 HMAC + 新鲜度计数器校验，checker 只存计数器，约 **2 MB / 1 TB** 盘，正常路径**从不读盘**）；恢复时用 **time-of-lock** 而非 time-of-write 做代理，天然免疫入侵后伪造的条目。收益/代价很干净：保守地对所有写版本化并上锁也只花执行时间 **0.4%**、SSD 吞吐 **0.5%**；对照方案（checker 自管缓存）因 timelock 消灭了元数据的时间局部性，**1 MB** 缓存下写密集 trace 开销即超 **30%**，要基本不 miss 需 **2 GB / 1 TB**。18 个真实勒索样本后**全部**成功恢复；代价是恢复与日志长度成正比（长跑高频写时元数据反超 LVM 的常量 2 MB）。

### 3. 服务层：把栅栏粒度从 key 提到 range（[[WriteGuards-OSDI26]]）

`SetGuard(range, guardValue)` 把不透明值关联到 key range（tablet 维护**内存 interval map**，非持久化软状态），写校验只接受 guard 与当前一致的写。正确性由三条排序规则支撑：**Ownership-contained**（`SetGuard` 起止落在同一所有权周期内才建立 handle）、**Non-overlapping**、**Unique-valued**，于是任何旧所有者的延迟写都**不可能匹配新所有者的 WG**，必然被拒。上层三种形态按侵入性递增：**CLINK**（进程内强一致缓存，读路径**零协调**）、**CRINK-R**（独立缓存服务）、**CRINK-L**（版本服务与值存储**分层**，可给已有最终一致缓存「加装」线性一致）。P90 读延迟从 **4.8–10.3 ms** 降到 CLINK 的 **0.5 µs–4.2 µs**、CRINK-R/L 的 **0.65–3.2 ms**（比直连低 **3.6–5.2×**），吞吐近线性扩展到 **22.8 M QPS**；工程成本约 **1000 行、1 人月**（TiKV 717 行 Rust + SQL 层 229 行 Go + PD 57 行 Go），而 `SetGuard` 只在分配变更时发生（3 个关键服务 30 天迁移率通常 **<0.2%/分钟**），纯写压测无可测影响。

### 4. 分层：把持久性外包给被动云存储（[[LogDrive-OSDI26]]）

根因是「定序」与「持久化」被绑在同一抽象里，LogDrive 把二者**空间上分层**（区别于 LazyLog 的时间分离、Scalog 的有状态定序层）：底层只有 `write`/`read`/`weakTail(K)`，语义弱化到「单值寄存器 + 非线性化扫描」，于是能直接实现在任何 KV 存储上、**不需要 conditional put**（2024 年前的 S3 也没有）。可用性靠两条引理：**LD.1（Tail-Range Guarantee）**保证返回值落在执行区间真实尾之间，**LD.2（Window Scan Property）**把实现成本从「扫全空间」降为「读尾 + 回扫 K 项」。上层 AtomicLog 用**无状态、不持久化、不需高可用**的软状态 sequencer 重建线性化 `checkTail`（**AL.1**），组合子是 RAID 式的 **Striped**（RAID-0）与 **Quorum**（$W_q$、$R_q = N - W_q + 1$，单轮 ack 因寄存器单值），于是同一套 Conflux 可在 DynamoDB 与 S3Express 间**无停机**切换。代价：元数据成本降到直连 DynamoDB 的 **1/10**、整体云成本 **1/3 以下**，换来 **6.5×** 写延迟退化（p99 约 **130 ms**）——对近实时批量订阅可接受、对 OLTP 元数据不可接受；作者留了单节点 LogServer 的后门，但**没有任何量化数据**。

### 5. 数据面：把权威索引放进网卡（[[DPA-Store-OSDI26]]）

BlueField-3 的 **DPA** 是 16 核 × 16 线程（仅 **189** 可用）的在网可编程核，可直接读 NIC 缓冲与 NIC 侧 DDR5、也能 DMA 主机内存。DPA-Store 的分配是**索引树全驻卡上、遍历不出卡；值放主机，只在叶子层 DMA**，从而同时满足「无状态客户端 + range + 高吞吐」。约束反向塑造设计：DPA 访存 **465 ns**（约 CPU 的 **5 倍**）、主机 DMA **910 ns**，所以「每层几条 cache line」比「树多深」更决定性能——这正是学习索引的用武之地（内节点至多 **2 条** DPA cache line，叶层至多 **3 条** DMA cache line）。可靠性相关的关键选择是**写的线性化点是「追加进叶子 insert buffer」**，而非子树是否已缝合；树只在主机侧修改，再以 **RCU 语义**（原子指针交换）缝合回 NIC。结果 GET **33 MOPS**、RANGE **13 MOPS**，但 INSERT 只有 **1.7 MOPS**（卡在 host→DPA 写带宽 **120 MB/s**，已用 FlexIO 对照排除实现问题）。

---

## 跨论文对比与演进张力

### 张力 1：职责下移 vs 上移，中间层两侧都输

**下移**：TimelockDrive 把 TCB 从「整个改过的 FTL」缩到 400 行（前作把整个固件放进 TCB 且无从验证）；WiseCode 把编码结构约束在模板上以换取可验证的解析式；DPA-Store 把服务逻辑挪到网卡。**上移**：WriteGuards 把 fencing 做成**存储原语**（且刻意不持久化），LogDrive 把持久化交给被动云存储、把定序交给无状态软状态。**两侧都输的是中间层**：LRC 的局部校验既不保 MDS 又让放置约束复杂化；per-key lease（Chubby sequencer）在 key 数达几亿时把 lease 服务与存储后端一起压垮。

**量化判据**：职责住在哪一层直接决定延迟档位——同一个「线性一致读」目标，[[WriteGuards-OSDI26]] 的本地读是 **0.5 µs**、[[Bodega-OSDI26]]（共识层租约）约 **1.2 ms**、[[LogDrive-OSDI26]] 的元数据提交 p99 约 **130 ms**，**相差 5 个数量级**，而三者都能声称自己「提供线性一致」。

### 张力 2：威胁模型分裂——恶意 root vs 良性崩溃

只有 TimelockDrive 假设**攻击者已拿到 root 与管理员凭据**；其余四篇都假设**良性但会崩的软件**。后果有二：**软状态的地位相反**——WriteGuards 的 guard 是刻意不持久化的 interval map，其 LSI 对「未来所有者」的排除完全依赖 `IsStillAssigned`（即 **auto-sharder 必须永不出错**），而 TimelockDrive 的核心论点恰是「不能把安全策略放在会被攻破的软件里」；两者不矛盾（一个防崩溃导致顺序错乱、一个防恶意改写），但**拼进同一系统时谁的不变式覆盖谁没有被任何论文讨论**。**持久性被默认为可重建**——DPA-Store 把索引树与 insert buffer 全放在 SmartNIC 的**易失内存**，没有任何持久化或 NIC 故障恢复讨论，NIC 一挂整棵树与未缝合的写缓冲一起消失；对比 ROLEX 这类方案，后者客户端持有的只是**可重建的 learned cache**。

### 张力 3：append-only 是同一条约束的两种账单

TimelockDrive 与 LogDrive 面对同一个困境——**元数据不能原地覆盖**——并给出几乎同构的解法：append-only log + 不可信上层缓存 + 校验。代价方向相反：

| | [[TimelockDrive-OSDI26]] | [[LogDrive-OSDI26]] |
|---|---|---|
| 为什么不能覆盖 | timelock 期内任何块都不可写，**包括自己的元数据** | 单值寄存器语义 + 云存储不支持 conditional put |
| 谁缓存/校验 | 不可信主机缓存 + BLAKE3 HMAC + 新鲜度计数器 | 无状态 sequencer（软状态）+ 写修复 |
| 稳态成本 | 执行时间 **0.4%**、SSD 吞吐 **0.5%** | 写延迟 **6.5×**（p99 **130 ms**），成本降到 **1/10** |
| 恢复成本 | 与版本日志长度成正比，**比 LVM 快照慢**（无 TB 级外推） | 恢复路径（seal / checkTail / 重放）**正文无实测** |

两者共同证明「元数据不可原地改」是一条**昂贵的架构约束**：账单要么记在延迟上、要么记在恢复上。这也解释了 TD 为何要用 time-of-lock 替代 time-of-write——若每次写都打时间戳，就必然退回每写一次元数据更新。

### 张力 4：纠删码的三个正交优化点互不排斥

- **编码本身**：WiseCode 在「宽条带 + MDS」约束下做加法（模板展开），同时拿到低开销与低修复流量。
- **维护位置**：[[Starfish-ATC26]] 在分离式内存上把 EC 维护从内存节点搬到**计算端**（槽位级部分条带更新 + 2PC），消除 Carbink 式的内存端紧缩，总网络流量比 Carbink/Hydra 降 **8.5×/8.2×**，KV-B P99 5.3 µs。
- **调度**：[[DeclarativeIO-OSDI26]] 的 DINGO 完全不动 EC，只把 EC 组的读重排到「能复用」的时间窗。它先指出 IO 墙是真的（命令式 I/O 在 **45–70%** 维护 IO 下最多部署 **36 TB** 盘），再用 `declare(...)` 暴露维护任务的顺序/时间/数据三自由度，由 rate-based planner 与 cache directive（**120–240 MB/TB**）吃下冗余：每逻辑字节只读 **0.74 字节**（降 **26%**），盘时从 **64%** 压到 **34.8%**，48 TB 盘可换 **64 TB**。

三者可叠加：WiseCode 的 sibling 感知放置（$(106,100,2^{16})$ 上比随机放置省 **18.9%** 跨机架流量）与 DINGO 的 EC 组 dispatcher 正好互补。更值得注意的是它们共同印证一条原则：**部分更新/维护的粒度必须对齐编码结构**（WiseCode 按子条带、Starfish 按槽位、DINGO 按 EC 组），这与 ATC 2026 的结论一致，也与 ANNS 侧的「单跳/单记录粒度对齐」同构。

---

## 开放问题与批判

1. **组合正确性从未被一起证明**。把 WiseCode（MDS + sibling 放置）、WriteGuards（range 级软状态 guard）、LogDrive（单值寄存器 + 窗口 $K$ 纪律）叠在一起，谁的不变式覆盖谁？WriteGuards 的论证建立在「新所有者已建 handle 且其 WG 在所有旧 WG 之后落盘」上，而 **tablet 重启会清空 guard**——「空对空」时旧所有者的延迟写会被接受；论文只讨论了迁移时丢 guard「不影响正确性」，未讨论崩溃重启与在途延迟写的组合。
2. **恢复期成本是全篇最系统性的空白**。TimelockDrive 的恢复耗时与日志长度成正比，只给了与 LVM 的相对比较、无 TB 级外推；LogDrive 的恢复路径在正文缺席，只在测试框架的轶事里出现；DPA-Store 完全没有 NIC 故障恢复；WiseCode 的多块失效只给了一个双块数字（66.68 vs RS 的 100），失效数 ≥3 无实测。**所有系统都在优化稳态、把恢复留给未来工作**，而勒索与故障恰恰发生在恢复期。
3. **成本与威胁模型的口径无法比较**。WiseCode 用 MTTDL + 修复吞吐、LogDrive 用美元、TimelockDrive 用执行时间百分比、WriteGuards 用 P90 延迟、DeclarativeIO 用可部署盘容量——没有一篇把「USD/PB/年 × RTO/RPO × 威胁模型覆盖率」放进同一张表。而 **MTTDL 类结论对参数高度敏感**（WiseCode 附录显示极低 MTTF ≤2 年时 WC$_{4,3}$ 反而不如 UC$_{4+4}$），这些参数引自前作、未在生产复核。
4. **「组织前提」被当作设计之外的问题**。DINGO 的 26–51% 收益要求**全数据中心所有层的维护任务统一改接口**，而论文自己指出某超大规模集群里大容量存储层只贡献 **43.9%** 的维护 IO——「让所有团队改写维护任务」的组织成本同样不可忽视。
5. **形式化验证只覆盖了机制的一半**。TimelockDrive 验证的是「时间锁不可绕过」与「掉电后元数据可重建」两条，而「版本系统在不可信前提下仍能恢复到入侵前状态」这条**整体性质**只有纸面论证 + 18 个勒索样本，ATA 命令转发函数明确未验证。TCB 从「整个 FTL」缩到「400 行」的收益里，仍有一部分以「未验证的转发层」计价。
