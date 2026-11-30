---
type: paper
title: Megalon：在部分一致的 CXL 内存上解耦元数据，让 TB 级数据可跨主机共享
full_title: "Megalon: Efficient Data Sharing for Partly Coherent CXL Memory"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-hu-jiyu.pdf]]"
source_md: "[[osdi26-hu-jiyu.md]]"
tags: [cxl, disaggregated-memory, cache-coherence, shared-log, metadata-replication, key-value-store]
updated: 2026-11-30
---

# Megalon：在部分一致的 CXL 内存上解耦元数据，让 TB 级数据可跨主机共享

> **原题**：Megalon: Efficient Data Sharing for Partly Coherent CXL Memory

## 核心问题与洞察

CXL 3.0/3.2 允许多台主机通过 CPU load/store 直接访问同一块外部内存，这为跨主机的数据库、KV 存储、对象存储提供了比 [[RDMA]] 更细粒度的共享通路。但硬件一致性只可能覆盖很小的区域：AMD、Micron、Samsung 等都指出 snoop filter / back-invalidation 无法随容量扩展，硬件一致性只能做到"几百 MB"，而 CXL 总容量可达数 TB（§2.1）。作者把这一现实称为**部分一致（partly coherent）模型**：CXL 内存分为小的硬件一致区（SCR，small coherent region）与大的非一致区（LNR，large non-coherent region）。LNR 上的数据会让处理器缓存持有陈旧副本，直接用就是正确性 bug。

现有唯一成体系的做法是 **HCMeta**（hardware-coherent-metadata-based sharing），代表系统是 Tigon：数据对象放 LNR，每个对象在 SCR 里放一条一致性记录（锁 + 每主机一位的 bitmap + 指向 LNR 的指针），再在 SCR 里放一个"行键 → 一致性记录"的索引，靠硬件一致性保证这些元数据的共享。问题在于**元数据随对象数线性增长**：1 TB 数据、4 KB 对象、24 B 键、8 B 记录时元数据至少 8 GB，比 SCR 大两个数量级（§2.2）。Tigon 的应对是"装不下就 unshare"——把对象搬回其宿主本地 DRAM 并回收 SCR 记录；下次跨主机访问再向 owner 发请求搬回来。于是工作集一旦超过 SCR 预算就进入**反复 share/unshare 的抖动（churn）**。

作者在 Tigon 开源 artifact 上量化了这种抖动的破坏力（§2.3，图 1）：固定 12 M 行、跨主机事务从少量升到较多时，100 MB SCR 版本相对"无限 SCR"版本吞吐迅速塌陷；固定 20% 跨主机事务、数据集从 2.4 M 增到 24 M 时吞吐降 **10 倍**。为排除事务引擎的干扰，作者在非事务 KV 存储里重实现了三种变体（HCMeta-local、HCMeta、HCMeta-Unlimited），确认即使只搬元数据不搬数据，churn 本身就足以毁掉性能。

**核心洞察**（§3.2）：元数据的两半性质完全相反——索引**大**（含对象标识符，键可达 50 B）但**极少更新**；一致性记录**极小**（锁位 + free 位 + 计数器，4 B）但**每次写都要更新**。因此不该用同一种机制共享它们。Megalon 拆开：**索引用"逻辑共享"——每台主机在本地 DRAM 复制一份**（本地 DRAM 有几百 GB，比 SCR 大 1000×；单个索引项 50 B 比 4 KB 对象小 80×），**只有一致性记录留在 SCR 里物理共享**，靠硬件一致性承载高频更新。这一拆解把 SCR 占用从"每对象 52 B"降到"每对象 4 B"：100 MB SCR、40 B 键下可共享对象数从 HCMeta 的 1.9 M 提到约 25 M，一个数量级以上。

随之而来两个新问题：索引副本如何保持一致？每对象一条 SCR 记录仍然有上限怎么办？作者的统一答案是**在 CXL 里放一条 shared log**（日志条目在 LNR、只有 tail 指针在 SCR）。

## 核心设计

### 1. 一致性协议：coherence record + 主机侧计数器（§3.1）
Megalon 以 1 KB–4 KB 的粗粒度对象（数据库行、KV 对、文件页）为单位，而非 cacheline。写入路径：置锁位 → 计数器 +1 → 写 LNR → **flush 自己的 CPU cache** → 计数器再 +1 → 清锁位。读取路径：记 c1 → 读 LNR → 记 c2；若 c2 为奇数或 c1≠c2 说明有并发写，flush 后重试（seqcount 风格，保证 SWMR）。data-value 不变式靠**主机侧计数器**：每主机为每个读成功过的对象记一个本地计数，读前与 c1 比对，不等则说明自己的缓存陈旧，先 flush 再读。

### 2. 索引副本 + shared log（§3.3）
一致性不靠共识协议（state-machine replication 需要消息传递），而借用 Node Replication（NR）与 shared log 思路：写索引 = 用 CAS 推进 log tail 预占条目、写入条目、再把所有新条目 replay 到本地副本；读索引前做 **tail check**，若落后则先 replay 到最新 tail。日志条目放 LNR 并用**非临时访问（bypass cache）**读，因此条目本身的非一致性无关紧要；**只有 tail 在 SCR**，硬件一致地保证各主机看到 tail 前进。日志是环形缓冲（默认 32 MB），每主机单线程 append + 主机内 flat-combining 降低 tail 争用，各副本收齐后才推进 head 回收空间；不做 checkpoint，因为日志只用于复制而非恢复。

### 3. 动态一致性记录与双路径一致性（§3.4）
- **只为 read-write-shared 对象分配记录**：只读共享（read-shared）对象不需要记录，读者跳过一致性检查，其数量完全不受 SCR 限制。SCR 用完时，Megalon 把某些 read-write 对象"降级"为 read-shared 并回收其记录，而不是像 HCMeta 那样 unshare 整个对象；一旦有写，再通过日志分配记录。分配是竞态的（两个主机可能同时分配），日志顺序保证只有第一个请求生效，失败方自行释放。
- **为什么单靠记录不够**：一条读在记录被回收/分配的过程中可能跨过"读写共享→只读共享→又被写→再回到只读共享"的完整循环，事后再检查索引只会看到"没有记录"，从而错误地跳过 flush 并读到陈旧缓存。所以需要第二条路径：**日志里记录 (de)allocation、create、delete、counter wrap 等事件，各主机 replay 日志时自行 flush 受影响对象的 cacheline**；读后的 post-check 若发现该对象在读写期间有日志事件，则重试。这也顺带解决了"对象被删除后同一 LNR 槽位被新对象复用"的 ABA 型问题。
- 一次 write 的完整流程含 pre-write（同步索引、必要时分配记录、取锁、检查取锁期间索引是否被改、计数器 +1）与 post-write（flush、计数器再 +1、更新本地计数器、释放锁）。

### 4. 日志解锁的三个优化（§3.5）
- **更小的记录**：计数器本可 30 bit；压到 8 bit 能让 SCR 装下更多记录、推迟 churn，代价是回绕。回绕事件写入日志，各主机 replay 时 flush 即可保证正确。实测 8 bit 达到最坏负载下的吞吐上限，低于 8 bit 因回绕日志事件过多而退化（图 10）。
- **本地 DRAM 分区**：索引可指向本地 DRAM 地址，通过日志改索引即可在 CXL 与本地之间搬对象（策略：同一主机连续 n 次访问即下放），兼容 Tigon 这类分区式应用。
- **本地数据副本（Megalon-Data-Copy）**：read-shared 对象的索引可指向多个位置（LNR + 各主机本地副本）；一旦有写，索引改回只指向 CXL 副本并转为 read-write-shared，各主机在下次同步索引时"异步失效"本副本，无需等待 ack。HCMeta 因 SCR 索引只能记一个位置而无法支持。

实现为约 8 K LOC 的 C++ 库，暴露 `read_start/read_end/write_start/write_end`，索引是每主机一个 hashmap，对象放固定大小 slot（slot 大小编译期参数）。

## 关键证据

硬件不可得，用 4 插槽 Intel Xeon Gold 6418H 服务器模拟（§6）：NUMA node 0 作 CXL 内存（throttle uncore 频率抬高延迟），node 1–3 作三台主机，各 24 物理核、64 GB 本地 DRAM；默认 SCR 200 MB，KV 对象 1 KB。基线为 HCMeta、HCMeta-local、HCMeta-Unlimited。
- **只读负载（§6.1–6.2，图 4–5）**：18 M 对象、Zipf 0.99 下 Megalon 完全不分配一致性记录、零 churn，吞吐随线程线性扩展；HCMeta 与 HCMeta-local 因元数据装不下而不 scale，未限 SCR 的 HCMeta-Unlimited 证明瓶颈就是 churn。数据集增长时 Megalon 吞吐不受影响，相对 HCMeta 达 **15×**；小数据集时也已有约 1.2× 优势（本地副本索引争用更低）。值得注意的是 Megalon 甚至超过 HCMeta-Unlimited——后者读的是物理共享元数据，比读本地副本贵。
- **读写混合（§6.3，图 6）**：5% 写、24 M 对象时 Megalon 仍有余量、零 churn，吞吐 **10×** 于 HCMeta；50% 写时锁争用与 cacheline 失效拖低双方绝对值，Megalon 仍 **4×**。200 MB SCR 下 Megalon 可为 **50 M 对象**保存一致性记录，是无 churn 的 HCMeta 容量的 **12×**。
- **SCR 装不下时（§6.4，图 7–8）**：把 SCR 从 512 MB 缩到 32 MB，HCMeta 在 512 MB 以下即崩，Megalon 到 **128 MB** 仍保持满吞吐（所需 SCR 小 8×）；64 MB 时仍高 **11×**。即使也 churn，Megalon 的 churn 频率更低（只读对象不占记录）且**每次 churn 便宜 8×**（Megalon 只是分配记录 + 改索引；HCMeta 要发跨主机 RPC 等 owner 搬对象，在 Tigon artifact 中实测约 **55 µs**），整体仍有 2.5×–14.9× 收益。最坏情形是低偏斜（Zipf 0.7）+ 50% 写 + 32 MB SCR，Megalon 依然领先。
- **键长无关（§6.5，图 9）**：键从 10 B 增到 90 B，HCMeta 的 SCR 占用随键长线性上涨导致吞吐下滑，Megalon 完全不受影响——这是"索引不进 SCR"的直接推论。
- **代价核算（§6.6）**：24 M 对象（24 B 键 + 1 KB 数据）时 Megalon 总内存 27.71 GB vs HCMeta 25.76 GB，**仅多 7.6%**；吞吐 24.4 MOps/s vs 1.6 MOps/s，即 **15.25× 绝对性能、14.19× 每 GB 吞吐**（8 主机时仍 12.18×）。
- **宏观基准（§6.11–6.12，图 14–15）**：YCSB 五负载相对 HCMeta 为 B/C **9.12×–14.18×**、A **3.93×**、F **3.18×**、D **4.55×**（D 中插入走日志、不等其他主机，而 HCMeta 需联系 owner）。48 GB / 4 KB 文件页的用户态共享 page cache 上取得 1.9×–5.7×。本地数据副本版本降低访问延迟 1.3×（图 12）。全日志复制变体 AllLog 在 50% 写下比 Megalon 慢 **4.14×**，反向证明"高频更新的元数据必须留在 SCR"（图 13）。

## 隐含假设与批判性分析

1. **churn 只是被推远，没有被消除**（作者自己承认）：任何"SCR 元数据随对象数线性增长"的方案都会 churn。剩余上限是**同时处于 read-write-shared 的对象数**（200 MB / 4 B ≈ 50 M）。若负载是"大范围持续写入"（全量改写、compaction、特征刷新、rehash），read-shared 优化完全失效，会退回接近 HCMeta 的形态；最坏情形（低偏斜 + 50% 写 + 32 MB SCR）的绝对吞吐已明显下滑，只是相对值仍好看。
2. **churn 判定与记录回收策略过于简单**：后台线程用**随机采样**回收"计数器最小（写得最少）"的记录，且只在同步路径找不到空位或水位超限时触发。这既不看对象热度，也不看跨主机访问比例，与 §2 里强调的"访问偏斜决定 churn 频率"并不匹配。论文没有给出该策略与 LRU/热度感知回收的对比，也没给出 watermark 敏感性。
3. **正确性依赖若干未形式化的时序条件**：post-read 检查"读写期间是否有该对象的日志事件"要求 replay 与订阅机制覆盖所有路径（create/delete/(de)alloc/wrap/索引移动/本地副本失效）。论文用文字论证了各种竞态，但没有 TLA+/模型检验，也没有针对迁移协议的并发 bug 查找（相比同届 [[kSTEP-OSDI26]] 一类的系统性测试工作，这里只有实现 + 基准）。**fail-stop 故障模型**（任一主机或 CXL 故障即整系统失败）也比生产 CXL 池的期望弱得多；KV 存储无磁盘 checkpoint。
4. **模拟器把 CXL 变成"被限频的 NUMA 节点"**：node 0 与主机在同一台机器、同一批 CPU 上，因此无法体现真实 CXL 的链路带宽共享、switch hop、以及与远端一致性的排队效应。Megalon 的性能高度依赖"访问本地 DRAM 中的索引"这一前提，而本地索引的 tail check 每次都读 SCR 里的 tail——在真实 CXL 上每次索引读都至少有一次远端原子读，这个常开成本论文未单独拆解（也没有 tail check 的频率/批量优化）。
5. **规模上限是 8–16 节点**（§4）：本地内存开销随节点数线性增长（索引副本、主机侧计数器、每对象每主机的读计数），日志也只有一个。作者把"部分视图/多日志分片"列为未来工作，意味着百节点规模的 CXL 池（[[CXL]] 3.0 fabric 的目标场景）尚无解。此外索引副本是每主机一份完整副本，索引大小 ≈ 对象数 × 键长，在"小值大键"负载（如 50 B 键 + 64 B 值）下副本会反超数据本身。
6. **对象大小固定、slot 编译期确定**（§4）：变长对象只能 create 时定长或 delete-then-insert，动态尺寸被列为 future work。这让论文在"page cache / KV"之外的说服力有限，文件页 4 KB 恰好是最友好的形状。

## 关联脉络

- **直接对手与出发点**：Tigon（首个部分一致 CXL 数据库，HCMeta 方案与其 artifact 是主要基线；其 unshare/reshare 机制正是本文要解决的问题）。本文把 Tigon 的"应用特化"抽象为通用的元数据共享层，因此定位更接近"给 CXL 共享提供 substrate"而非某个数据库。
- **机制来源**：Node Replication / NR（跨 NUMA 用共享日志复制数据结构；Megalon 的关键观察是"只要 tail 在 SCR，日志本体可以放在非一致内存"）、NR 上的 NrOS、CORFU/Tango 的 shared log 传统、以及 seqcount 风格的无锁读协议。
- **CXL 生态定位**：与 [[Memory-Tiering]]（TPP、Memtis 类热数据上移）、CXL 内存池化（Pond 一类按需分配）并列但目标不同——本文是**共享（sharing）**而非分层或池化。同批次 [[OBASE-OSDI26]] 从虚拟地址布局让页粒度分级更有效、[[Espresso-OSDI26]] 做 CXL JBOF、[[LiteSwitch-OSDI26]] 处理亚微秒级 CXL 停顿、[[RamRyder-OSDI26]] 与 [[Blowfish-OSDI26]] 做弹性/分离内存池，共同勾勒出"一致性问题被推到软件层"的图景：[[CXL]] 与 [[Disaggregated-Memory]] 的瓶颈正从带宽转向**元数据与一致性协议**。
- **与 RDMA 分离内存的路线差异**：[[RDMA]] 方案（如 [[Duhu-OSDI26]]、[[FORGE-OSDI26]]）靠 IO 语义天然规避缓存一致性问题，但要自建软件缓存；Megalon 让主机直接吃硬件缓存，代价是要在软件层重建一致性。作者在 §7 把两类系统放在"是否需要软件管理缓存"这一轴上区分。
