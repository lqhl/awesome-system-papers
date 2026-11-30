---
type: paper
title: Espresso：把 SSD 拆成 compute-end 与 data-end，用 CXL 在盘间共享算力造低价 JBOF
full_title: "Espresso: Constructing Cost-Efficient CXL JBOF via Inter-SSD Computing Resource Sharing"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-yi.pdf]]"
source_md: "[[osdi26-yi.md]]"
tags: [cxl, jbof, ssd-architecture, resource-harvesting, disaggregation]
updated: 2026-11-30
---

# Espresso：把 SSD 拆成 compute-end 与 data-end，用 CXL 在盘间共享算力造低价 JBOF

> **原题**：Espresso: Constructing Cost-Efficient CXL JBOF via Inter-SSD Computing Resource Sharing

## 核心问题与洞察

企业级 SSD 为扛住突发 I/O，在盘内堆了越来越多的算力：PCIe 5.0 SSD 的嵌入式 ARM 处理器性能是 PCIe 4.0 的 **1.7×**；每 TB 闪存配 **1 GB** 板载 DRAM 以容纳全量 FTL 映射表。这些资源直接推高 BOM：4 TB PCIe 4.0 与 5.0 SSD 上，控制器 + DRAM 分别占 **23.2%** 与 **31.8%**（§2.2 图 3a–3b）。但在 JBOF（just a bunch of flash）里它们严重闲置，因为 I/O 突发稀疏、且不同租户的盘突发时刻互不重合：腾讯一台 **25 盘**服务器上，任意时刻「至少 20 块盘带宽利用率低于 75%」的概率是 **94.6%**（图 3c）；平均单盘带宽利用率仅为阿里 **8.0%**、腾讯 **27.8%**、富士通 **15.3%**（图 3d）。这就是 **cost-utilization dilemma**。

作者逐一否定了两条现成路线（§3.1）。**HMSSD 路线**（OCSSD / ZNS / DirectFlash）把固件与元数据全交给主机，成本低但**可扩展性崩溃**——16 核 DPU 的 JBOF 只挂到 **4 块** OCSSD 吞吐就饱和（图 4a），即便 x86 也紧（Dell PowerStore 500T 用两颗 24 核 CPU 带 97 块盘），且需大量 OS/应用改造。**SSD 虚拟化 + 收割**（BlockFlex / FleetIO）把忙盘（borrower）与闲盘（lender）组成「虚拟 SSD」重定向写请求，只换来 **0.5%**（腾讯）与 **0.8%**（阿里）吞吐提升——因为**读的数据只在 borrower 的 flash 上**，lender 帮不上忙；此外回收时要把写下的数据**拷回**，多出 **0.29 DWPD**，对 1 DWPD 的企业盘等于**寿命缩短 22.5%**；集中式管理压在主机 CPU 上（SuperMicro SSG-229J 的 16 核 ARM），造成 **21.4%** 吞吐损失。

更根本的是「粗粒度收割」的**资源错配（resource stranding）**：4 KB 顺序读消耗 **96%** 处理器时钟但只用 **39%** 闪存时钟；4 KB 顺序写反过来，闪存 **99%** 忙而处理器只用 **27%**（图 4b）。当一块盘被写突发打成「闪存饥饿」，它的处理器其实闲着，但整盘被判为 busy，这点算力就借不出去。DRAM 同理：LRU 映射表缓存的 MRC 显示某负载只需 **0.001 GB DRAM / TB** 就能把 miss ratio 压到 25%，另一负载却要 **0.17 GB**（图 4c）——一刀切配 1 GB DRAM 对前者是巨大浪费。

**核心洞察**（§3.2）：把 SSD 内部资源按功能**解耦**，只共享**无状态的计算资源**，用 **CXL** 缓存一致的 fabric 让 lender 的处理器直接操作 borrower 的元数据。这恰好对应三个挑战：只借 processor/DRAM 不借闪存，就没有「整盘 busy」的错配；加速的是元数据处理（解析、地址翻译）而非数据搬运，所以读请求同样受益；数据路径始终留在 borrower 的有状态闪存上，因此**零 copyback**。

## 核心设计

### 1. 解耦式 SSD 架构（§4.2，图 6）

SSD 被切成两半：
- **compute-end**：ARM 处理器、DDR 控制器、板载 DRAM —— 跑固件任务（I/O 解析、地址翻译）。
- **data-end**：闪存控制器与主干，以及 DMA 引擎、数据缓冲 —— 负责数据搬运与闪存 I/O。

一个 **CXL Type-2 控制器**挂在中间，支持三种子协议（CXL.io 走数据、CXL.cache、CXL.mem 做 load/store）。初始化时每盘把本地 DRAM 注册为 **G-FAM**；此后盘处理器可用 `LDR/STR` 直接访问对端盘的 G-FAM，被翻译成 CXL MemRd/MemWr，一致性用 HDM-DB 模式的 BISnp/BIRsp 维护。默认每盘 **1 K 个目录项**、跟踪 **64 KB** 缓存——目录开销正比于**在途请求数**而非元数据总量，这是它便宜的关键。

compute-end 里跑 **Espresso daemon**：**resource monitor**（每 **10 ms** 轮询 ARM 的 PMU 测 busy clock；DRAM 用量用映射表 miss ratio 度量；data-end 取所有闪存通道 busy 计数均值）、**resource manager**、**data-end agent**（在 borrower 的 DRAM 里维护全局可见的**消息队列**，lender 把 DMA/闪存操作入队，borrower 出队解包后投给 DMA 引擎与闪存控制器；出队解包一次 **114.2 ns**）。关键点：**数据不经过 lender**，lender 只发操作，数据在 host 与 borrower 闪存之间直传。

### 2. 去中心化资源管理（§4.3，图 7）

每块盘在板载 DRAM 里留一张 **idle resource table**，host 与所有对端盘可见，每条描述符用 pthread 读写锁保护。5 个字段：valid 位、type 位（processor / DRAM）、**8 位** borrower ID（`0xFF` = 未借出）、**32 位**空闲量（对 processor 是 borrower 与 lender 各 16 位的实时利用率，对 DRAM 是可借容量）、**64 位**共享信息（processor：映射表目录地址 32 位 + borrower CQ 与 shadow CQ 的 CQID 各 16 位；DRAM：可借段链表头 32 位 + 日志页起始地址 32 位）。

借出 = 写锁写描述符；借入 = 扫所有对端盘描述符并取写锁填自己的 ID，按 **best-fit** 选目标；释放只需把 ID 置回 `0xFF` 或清 valid 位。三方每 **10 ms** 同步一次；不要求时钟精确同步，但周期太长会让收割启停滞后（lender 因自身突发停止出借而 borrower 仍在重定向 → 资源争抢），10 ms 是此损失与同步开销间的折中。

### 3. 透明处理器收割（§4.4，图 8，表 1）

触发条件按 processor 与 data-end 的 busy 状态（利用率超可配水位，默认 **75%**）分四种：两者都忙则不动；processor 闲（无论 data-end 忙还是整盘闲）则出借；**只有 processor 忙**则借入，把 data-end 的 I/O 并行度榨满。

**I/O 重定向**靠对主机 NVMe 驱动的**少量修改**（NVMe 的唯一入口，故对上层文件系统透明）。每块盘预留几个 **shadow QP**（SQ + CQ 对）：出借时 lender 在描述符里写自己的 shadow CQID，borrower 写一个普通 QP 的 ID，host 把两者绑定并把原本发往 borrower SQ 的部分命令改发 shadow SQ；lender 从 shadow SQ 取命令、按描述符里的地址定位 borrower 的映射表、用自己的处理器服务，再把 DMA/闪存操作投给 borrower 的 data-end agent。回收时 host 停止重定向、等 shadow QP 排空再解绑。跨盘访问映射表用细粒度锁，继承自多核 SSD 设计。

**整体负载均衡**是两个手段的组合：NVMe 的 **WRR**（给 shadow SQ 设低权重以压低对 lender 自身 I/O 的影响）+ 每 10 ms 读一次描述符拿到双方利用率，用
$$\frac{N_{borrow}}{N_{lend}} = \frac{U_{borrow}/W_{borrowSQ}}{U_{lend}/W_{shadowSQ}} \cdot \frac{W_{borrow}}{W_{lend}}$$
换算成重定向概率（例如比值 3 就按 25% 概率发往 lender）。这份计算的摊销成本只有每条 I/O **20 ns** 主机 CPU 时间。

### 4. 持久化 DRAM 收割与崩溃一致（§4.5）

DRAM 按 **2 MB** 段管理，映射表用 LRU。借还决策基于 **SHARDS** 在线预测的 MRC：**出借所有「再留也不能降低 miss ratio」的空闲段**（避免 borrower 的缓存污染），**借入到 miss ratio 降到阈值（如 10%）以下为止**，对方需要时再逐步收回。

崩溃一致才是真问题：企业盘靠 PLP（钽电容把脏数据刷进闪存）保一致，但 borrower 的脏映射表若**只**存在 lender 的 DRAM 里，这份**异地元数据**就没有 PLP；lender 被拔掉时 borrower 连数据在哪都定位不了。解法是**日志式异地元数据保护**：收割开始时 borrower 为每个被借段在本地预留一个 **4 KB 日志页**；任何一方修改异地元数据都要往对应日志页提交 redo log，并用 cacheline flush 保证日志已回写 borrower。日志页写满就把该段刷回 borrower 闪存并清空复用。实测提交一次 redo log 需 **321.9 ns**，相比 DRAM miss 引起的数十微秒闪存 I/O 可忽略。lender 失效（多次 I/O 超时）时 borrower 回放日志页恢复，host 把 shadow SQ 在途命令重提交后解绑；borrower 失效时 lender 清空被借段并重置描述符。

需要缓存一致的区域被刻意压到很小（§4.6）：data-end agent 消息队列 **128 KB/盘**、idle resource table **256 B/盘**、加上被缓存的映射表与锁——实测 **0.25 GB / TB 闪存**就够，即 12 块 4 TB 盘共 **12 GB**。

## 关键证据

实现分三块（§4.6、§5.1）：主机侧改 Linux v5.15 NVMe 驱动；固件侧在 **DaisyPlus OpenSSD** 板（四核 ARM Cortex-A53 + 2 GB DRAM + FPGA）上验证解耦设计；主评测用 **SimpleSSD** 并集成 **Xerxes**（周期级 CXL 模拟器），另用 **18 K LOC** 扩展 SimpleSSD 支持 ISPP、SLC 缓存、read retry 等细节。对照 7 个：`Conv`（6 核 + 1 GB/TB）、`OC`（OCSSD）、`Shrunk`（砍半：3 核 + 0.5 GB/TB）、`VH`（Shrunk + 虚拟化收割）、`VH(ideal)`（无 copyback）、`ProcH`（Shrunk + 仅处理器收割）、`Espresso`（全量）。模拟 JBOF 按 SuperMicro SSG-229J-5BU24JBF：DPU 16 核 2.1 GHz ARM + 16 GB DRAM、每 DPU 最多 **12 块** SSD，单盘峰值 **14 GB/s 读 / 10 GB/s 写**，盘内 6 核 1 GHz ARM + 1 GB DRAM/TB。默认 **6 块盘跑负载、6 块空闲**。

- **处理器收割（图 10，§5.2）**：微基准（64–256 KB、depth 64）下 `OC`/`Shrunk` 吞吐掉 **27.8%/29.2%**、延迟高 **44.1%/46.4%**；`VH(ideal)` 靠借闪存在写上反超 `Conv` **10.2%**，但 copyback 一算就没了，`VH` 反而落后 **25.6%**；`Espresso` **只用一半算力**就与 `Conv` 持平，处理器利用率比 `Shrunk` 高 **50.4%**。
- **DRAM 收割（图 11）**：4 KB 随机（depth 1）下 `OC`/`Shrunk`/`ProcH` 映射表 miss ratio 达 **66.2%/49.7%/49.7%**、延迟高 **41.4%/24.7%/24.7%**；`Espresso` 与 `Conv` 持平，而 `VH` 对 DRAM 收割完全无效。
- **真实负载（图 12）**：`OC`/`Shrunk` 平均掉 **16.2%/13.4%**、`VH` 掉 **14.0%**；`Espresso` 比 `Shrunk` 高 **19.2%**、比 `VH` 高 **20.0%**，在 Ali-0 上甚至比 `Conv` 高 **2.0%**（作者归因于收发命令的 CXL lane 翻倍）。
- **BOM 成本（图 13）**：按 NAND **USD 4.95/128 GB**、DDR4 **USD 7.2/GB**、控制器 **USD 48**、其他 **USD 6**，并假设 CXL 版控制器与 DRAM 比 Shrunk 贵 **10%**，`Espresso` 在 2 TB 盘上省 **19.0%** BOM，**IOPS/USD** 比 `OC` 高 **19.7%**；只要 CXL 溢价不超过 **40%** 就能继续压过 `OC`。
- **开销（§5.3，图 14–15）**：出借对 lender 只有**平均 1.3%** 吞吐损失；borrower 在 lender 以 depth 32/16/1 跑顺序写时分别提升 **15.5%/23.3%/30.0%**。延迟分解显示 Flash 多 **3.3%**（偶发 DRAM miss）、Processor 多 **3.1%**（跨盘同步）、Inter-SSD 最多 **2.9%**，Host 无差异；能耗多 **3.5%**。
- **敏感性（图 16–17）**：1 核下 `Shrunk` 掉 **54.6%**，2 核 `Espresso` 在 1:2 借还比下达 `Conv` 的 **97.7%**；1:11 过度富余时**不再提升**（闪存主干带宽与同步开销成为上限）。DRAM 侧 `Shrunk` 在 0.25/0.5/0.75 GB per TB 下延迟高 **44.0%/22.3%/10.0%**，`Espresso` 平均只高 **3.4%**。
- **复杂场景与 NUMA 交叉验证（图 18–19）**：12 块盘各跑不同负载、重复 10 次，`Espresso` 峰值 **12.3 GB/s** vs `Shrunk` 的 **8.1 GB/s**，最长缩短 **34.3%** 完成时间；双路 Xeon 8562Y+ 的 NUMA 仿真（一 socket 当 borrower SSD 跑 NVMeVirt，另一 socket 当 lender 与 host）上，ext4 + filebench 与 RocksDB + db_bench 下 `Espresso` 比 `Shrunk` 高 **24.8%**。

## 隐含假设与批判性分析

1. **CXL 3.0 硬件缺席，全部关键收益都来自模拟**。作者坦承找不到公开可用的 CXL 3.0 硬件：固件侧只在 PCIe 的 DaisyPlus 板上验证，CXL fabric 完全靠 Xerxes 周期级模拟，端到端主评测也跑在 SimpleSSD 上。19.0% 的成本节省又依赖「CXL 版控制器与 DRAM 仅贵 10%」这一**假设性价格**（作者给的容忍上限是 40%）——在 CXL 交换机与 Type-2 控制器量产成本仍在形成期的当下，这是最脆弱的数字。
2. **「只借无状态算力」放弃了 flash 侧共享的潜在收益**。用它换来零 copyback 与读通吃是对的，但代价是 `VH(ideal)` 那种靠借**闪存通道**在写上反超 `Conv` **10.2%** 的收益被完全放弃。对纯写突发（日志、对象存储写入），Espresso 的上界就是「与 Conv 持平」。
3. **同构假设与真实 JBOF 的异构现实**。§4.1 明说「为简单起见假设 SSDs 同构」，异构适配只留到 §6 的一段定性讨论（borrower 固件打包成 TEE 内可执行文件让 lender 跑、忙判定换成等待队列深度），且 TEE 会引入自身的性能与证明成本，无任何量化。
4. **崩溃一致性的日志写放大未单独测量**。每个被借段配一个 4 KB 日志页（借 k 个 2 MB 段即占 k×4 KB 本地 DRAM），每次异地元数据修改都要付 **321.9 ns** 加一次 cacheline flush。论文以「单次 miss 数十微秒」论证其可忽略，但在 miss ratio 已压到 10% 以下的稳态里，元数据修改远比 miss 频繁，累积影响（尤其 flush 对 CXL 链路的占用）没有测量。
5. **10 ms 同步周期是未做敏感性分析的全局参数**。它同时约束收割启停、负载均衡反馈环与利用率统计时效。在论文自己引用的亚毫秒级 burst cache 场景下，10 ms 滞后可能错过整个突发；作者只说「经验上取 10 ms」。
6. **收益高度依赖「闲盘比例」，且隐含负载不相关假设**。默认 6:6，1:2 有效，1:11 就饱和。这本质是**统计复用**，经济性来自「不同租户不同时突发」。若租户负载开始同步（全集群同时跑 checkpoint 或批量导入），可借算力会集体消失，而这恰恰最需要突发性能——论文没有讨论这种相关性风险。
7. **跨租户信任边界被略过**。不碰数据路径确实避免了 write amplification，但把**元数据**控制权交给对端盘意味着 lender 的处理器可直接读写 borrower 的映射表（细粒度锁只保证并发正确性，不保证隔离）。在公有云多租户 JBOF 里这是架构层问题，§6 只用 TEE 一句话带过。

## 关联脉络

- **被替代的收割路线**：**BlockFlex**（块级 SSD 抽象 + 闪存收割，本文指出其读收益小、copyback 昂贵）、**FleetIO**（集群级闪存收割）、**FlashBlox**（虚拟化 SSD 的性能隔离与寿命均衡）、**XHarvest**（改造 SSD 架构以安全地收割**主机**资源——与本文「盘间共享」正好互补/对照）。
- **SSD 架构革新**：**Decoupled SSD**（把 SSD 拆成前端控制器与后端闪存主干、用 NoC 连接，目标是 GC 内部数据移动效率；Espresso 则按**功能**解耦以支持资源管理）、**Networked SSD**、**PiperSSD**（多核无锁流水固件）。**pFail** 谱系之外的 HMSSD 阵营：**OCSSD/LightNVM**、**ZNS**、**DirectFlash**（本文用 OCSSD 作为可扩展性的反例）。
- **CXL 生态**：CXL Type-2 设备、**CXL-SSD**（"Hello Bytes, Bye Blocks"）、**Samsung CMM-H**、**AM9C1** 解耦式盘——论文用它们论证产业界正朝此方向走（§6）。
- **同届相关论文**：[[LiteSwitch-OSDI26]]（CXL 内存停顿的亚微秒级收割，与本文「收割闲置资源」的思路同源但层次不同）、[[Megalon-OSDI26]]（部分一致 CXL 内存的共享）、[[RamRyder-OSDI26]] 与 [[Blowfish-OSDI26]]（弹性内存池化）、[[MAC-OSDI26]]（CXL DRAM 加速元数据——与本文「把映射表放到别处」直接可比）、[[Nixie-OSDI26]]（消费级 GPU 的时间复用，同为「把闲置设备资源卖出去」的模式）。实体页可参 [[CXL]]、[[Memory-Tiering]]、[[RocksDB]]（NUMA 交叉验证用的应用）。
