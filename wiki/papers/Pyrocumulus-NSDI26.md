---
type: paper
title: "Pyrocumulus：用 FPGA SmartNIC 给本地盘 VM 做在线迁移"
full_title: "SmartNIC-enabled Live Migration for Storage-Optimized VMs with Pyrocumulus"
venue: NSDI
year: 2026
source_pdf: "[[nsdi2026-zhao-jiechen.pdf]]"
source_md: "[[nsdi2026-zhao-jiechen.md]]"
tags: [live-migration, smartnic, fpga, nvme, storage-virtualization]
updated: 2026-11-30
---

# Pyrocumulus：用 FPGA SmartNIC 给本地盘 VM 做在线迁移

> **原题**：SmartNIC-enabled Live Migration for Storage-Optimized VMs with Pyrocumulus

## 核心问题与洞察

存储优化型 VM 把 NVMe SSD 直接映射给租户（单 VM 可达数百万 IOPS），代价是 hypervisor 被绕开、磁盘完全归用户管——因此**云厂商普遍不为这类 VM 提供在线迁移**（§1）。论文把原因归成两条硬约束：

1. **一致性需要预留资源**。盘在迁移期间仍被读写，必须跟踪一致性（dirty page tracking 或 double write），这需要额外的计算与内存。由于无法在迁移真正到来时才分配，资源必须**静态预置**：论文测得成功迁移需要高达 **15 个 Xeon 核**（§3），每个核终身收入约 USD 4,500，等于给每台机器长期挂一笔固定成本。而预留不足不是「慢一点」，是**迁不完**——论文强调 LM 是 win-or-lose 的游戏（§9）。
2. **网络竞争让迁移不收敛**。三类流量共存（§2.2）：用户 VM 流量、LM 拷贝流量、LM 一致性流量。一致性流量尤其阴险——每次用户写在 migrated 区域都要额外一次远端写，在它落地前用户 I/O 无法确认，于是**网络抖动直接变成用户 SSD 访问的尾延迟**。

论文逐条否证了三条现成路线（§3，表 1）：**Host Controlled**（hypervisor 软件迁移）要预置十几核，且与 VM 抢 CPU/内存带宽——共跑 MICA 时 SET/GET 最大延迟分别放大 **12.3× / 9.8×**（表 2）；**SoC offload**（BlueField 之类的 ARM 核）算力不够，LM 时间长达数小时甚至不收敛，把 8 个核里 7 个全给 LM 才能勉强跑；**Disk assisted**（SSD 侧记录脏页）粒度太粗（文中按 1 GB 粒度模拟），在 50%/50% 随机读写、用户写只有 50 MB/s 时 LM 时间就已比 Host Controlled **长 3×**，因为 offload 写绕过了 hypervisor，软件拿不到数据只能从盘上读回来。

**核心洞察**：LM 的一致性跟踪本质上是一段**规则固定、无分支、纯流式**的逻辑——按 LBA 区间判断「已迁/在迁/未迁」并决定是否双写。这种东西放在软件里就是上下文切换和锁，放在 FPGA 上就只是几个指针与比较器。因此论文把整个 LM 控制器做成 SmartNIC 上的硬件模块，静态占用极小（**0.9% ALM / 3.8% BRAM**），并利用 SmartNIC 直接把迁移数据在两块网卡之间搬——**源主机 CPU 完全不在路径上**。第二个洞察更重要：既然 LM 与用户延迟已经解耦到硬件里，就可以反向利用——**用户尾延迟一高就主动暂停 LM**，把「暂停」这个此前只能靠暂停 VM 或取消迁移实现的动作，变成一次可逆的、代价只有丢弃在飞拷贝的瞬时操作。

## 核心设计

**架构**（§4，图 3、图 4）。平时 VM 可以走原生直连路径（SmartNIC 不在关键路径上），也可以配置成 SmartNIC 中介路径；**迁移期间** SmartNIC 充当「硬件 hypervisor」，拦截 VM 全部 I/O，四条数据通路：O₁ VM 访问盘（沿用 FVM 的逐命令中介）、O₂ LM 双写、O₃ 源端发送、O₄ 目的端接收。O₁–O₃ 在源 SmartNIC，O₄ 在目的 SmartNIC。每个 VM 装一个 frontend 驱动绕开 hypervisor；hypervisor 仍在，通过 backend 驱动下发控制面配置（§7.2 里只改了 libvirt 的 `qemuMonitorBlockDevMirror`）。

**基于指针的双写算法**（§5，图 5）。不用位图（位图要么粒度粗、要么占内存），而是把每块盘的 LBA 空间切成三个连续子区间：`Migrated`、`inflightMigrating`、`toBeMigrated`，只需 **4 个硬件指针** `LM_RD_head / LM_WR_head / LM_RD_tail / LM_WR_tail` 加一段比较逻辑就能判定每个 I/O 落在哪：
- 落在 `toBeMigrated`：直接读本地盘（本地最新）。
- 落在 `Migrated`：用户写触发**同步**双写（写本地 + 写对端，两个 ACK 都回来才向 VM 确认）；用户读直接本地读。
- 落在 `inflightMigrating`：按序缓冲在 VM 队列里（不放在控制器里，省 FPGA 缓冲），等锁窗滑过再按上面规则处理。

关键约束是**指针只能单调右移、不许跳**（§5）。这牺牲了一点点灵活性，换来两个好处：无需处理远端写乱序提交带来的中间状态，也几乎不需要额外缓冲。整个控制器只要约 **256 KB BRAM**。

**自适应背压与全暂停**（§6，算法 2、3）。滑动锁窗其实是隐式拥塞控制，但只控拷贝流量、不控一致性流量，也没有 QoS 语义。于是：
- **暂停条件**：一个统计周期（如 100 µs）内的最大用户延迟超过 `PAUSE_TH`，或网络带宽已被用户/核心网占满；恢复靠硬件计数器计时 `PAUSE_DURATION`。暂停动作是 `LM_head ← LM_tail`——**丢弃所有在飞拷贝**，这是为了避免「想暂停却因为排队中的拷贝停不下来」。
- **问题**：只暂停拷贝，双写一致性流量照旧（图 6b/6c 显示此时用户延迟仍被拖坏）。因此再加一层：暂停期间落在 `Migrated` 的用户写只做本地写并立刻向用户确认，远端写记进 **DelayedWriteTable**（FPGA DRAM，附 64 KB 缓存存最近地址，每项 1 bit valid + 1 bit dirty + 8 B 地址）；恢复后按 `DELAYED_WRITE_RATE` **限速**回放，避免延迟写一次性爆发再打爆网络。
- 于是 Pyrocumulus 实际是**混合算法**：不暂停时纯双写；暂停时退化成「双写 + 脏页跟踪」，用脏页跟踪的思路兜住暂停窗口。

## 关键证据

平台（§7.1）：两台 Dell R730（双路 16 核 E5-2698v3、256 GB、Ubuntu 18.04），每台最多 4 块 Optane 900P 280 GB，两块 FPGA（Intel Arria 10，PCIe Gen3 ×8，100 Gbps 口，FPGA 间 RTT **4 µs**），基线走 ConnectX-5。原型约 **16,000 行 Verilog**（含 NVMe/网络/主机栈），传输层用 LTL + PFC。基线：Host Controlled（QEMU/KVM libvirt，预留 5–15 核）、SoC Offload（BlueField-2，8 个 ARM 核中静态划 7 个给 LM）、Disk Assisted（在 Pyrocumulus 环境上**模拟**其 1 GB 粒度脏页跟踪）。

- **用户透明性**（§7.3，图 7、图 8）：共跑 MICA（纯内存 KV，用来放大主机侧污染），GET 的 p99/p99.99 延迟降到基线的 **1/6 与 1/9.4**，SET 降到 **1/12.4 与 1/12.1**。共跑 RocksDB（db_bench，`readwhilewriting`，30 B key / 30 KB value）时 p99.99 只升 **1.4%**，而 Host Controlled 升 **9.8%**。FIO（4 KB 随机、1:9 读写、2 GB/s）下三者的 p99.99 都几乎不变，但吞吐上 Pyrocumulus 与无迁移时几乎一致，Host Controlled 掉 **57%**、SoC Offload 掉 **75%**。
- **迁移时间**（§7.4，图 9）：200 GB 镜像、1:1 读写、用户写率扫到 1.75 GB/s。Disk Assisted 在写率超过 **170 MB/s** 就开始崩（脏页粒度太粗），SoC Offload 在 **1.2 GB/s** 处资源耗尽拐弯，Host Controlled 因资源充足全程平稳。在 **1.4 GB/s** 用户写下，Pyrocumulus 比 SoC Offload 快 **19.6×**、比 Disk Assisted 快 **17.8×**。
- **成本**（§7.5，表 4、表 5）：LM 控制器只占 FPGA 的 **0.9% ALM / 3.8% BRAM**；成功迁移的最小成本对比——Host Controlled 15 个核（约 USD 100/核）、SoC Offload 至少 2 块 BlueField-2（约 USD 1,000/块）、Pyrocumulus 只占一块约 USD 500 FPGA 的不到 1%，成本省 **3–4×**。
- **敏感性**（§7.6，图 10–14）：写比 90% 时，窗口式基线与「仅背压」方案的 p99.99 分别是 Pyrocumulus 的 **3.6× / 3.2×**；其余写比只降 **1.78–1.94×**。代价是牺牲 **20%–35%** 的 LM 吞吐。延迟写限速在 **2 GB/s** 以下能同时降尾延迟、升 LM 吞吐；约 **10%** 的延迟写在回放前已被新写覆盖，直接作废。

## 隐含假设与批判性分析

1. **最强的对手是模拟出来的**。Disk Assisted 的对比（17.8×）是在 Pyrocumulus 自己的环境里模拟 1 GB 粒度脏页跟踪得到的，论文也承认「未计入 offload 写的开销，所以对它是乐观的」。但反过来，1 GB 粒度是论文自己选的参数——若真实 SSD 支持更细粒度，17.8× 会缩水。真实硬件不可得，这条对比只应作为上界参考。
2. **正确性没有验证面**。全文的 evidence 都是性能：延迟、LM 时间、成本。没有数据等价性检查、没有在迁移中注入 SmartNIC/网络/盘故障、也没有讨论迁移中断后源端与目的端如何收敛（目的端已有部分数据，源端仍在线）。对于一个「必须保证用户读到最新版本」的机制，这是最大的缺口。
3. **双写把用户 I/O 硬耦合到网络与对端盘**。migrated 区域内的每次用户写必须等两个 ACK，作者在 §7.6 自己承认「高写局部性会放大网络流量」，只能靠 guest OS 缓存缓解。也就是说**热块高频写**是本文的失效边界，而这个场景在存储优化型 VM 上恰恰常见（数据库 redo、日志盘）。
4. **12.4× 的延迟改善本质是「换了谁来付资源账」**。基线之所以污染主机，是因为它静态预留了 5 个核并与 VM 抢缓存/内存带宽（论文自己算出 MICA 峰值要吃 86% 主机内存带宽）。把这段逻辑搬进硬件当然不抢——但这也意味着对比的不是「算法优劣」，而是「预留位置」。读者需要自己判断：如果云厂商愿意多留 5 个核，Host Controlled 的差距会缩小多少。
5. **规模是两台机器、两块 FPGA**。LM 的并发度（同时迁多台 VM）、PFC 死锁风险、多租户下 `DelayedWriteTable` 的容量与淘汰策略都没有测；64 KB 的地址缓存能覆盖多大的写入工作集也没有数据。
6. **对基础设施的隐含要求很高**：需要 100 Gbps 级 FPGA SmartNIC、需要 guest 装前端驱动、需要两条数据路径（原生/SmartNIC 中介）保持一致、需要控制面改造（libvirt 的 mirror 接口）。论文用「云厂商已有 Nitro/Boost/CIPU 这类网卡，不增加资本支出」来论证可部署，但这忽略了软件栈与运维的改造成本。
7. **两个魔法常数**：`PAUSE_TH` 与 `PAUSE_DURATION` 由 provider 预置在硬件里（§6）。延迟阈值与暂停时长强依赖业务 SLA 与网络规模，论文只给了「合适设置下工作良好」，没有给调参方法或自适应机制。
8. **FPGA 中介的固定代价被略过**：每次 VM I/O 多一跳 PCIe，增加 1–2 µs（§7.6）。相对 Optane 尚可接受，但存储优化型 VM 的卖点正是微秒级 I/O；若换成更低延迟的介质（或 CXL 直连 SSD），这 1–2 µs 的占比会显著上升。

## 关联脉络

- **迁移与状态转移谱系**：pre-copy（本文采用，见 §2.1）、post-copy（数据丢失风险高、源端资源释放晚）、dirty page tracking（迭代式、需调参才能收敛）、double write（非迭代、单趟，本文选它是因为对本地盘 VM 更友好）、内存侧迁移与 RDMA 连接迁移。Pyrocumulus 的位置是「**第一个把 LM 搬到硬件、且第一个面向存储优化型 VM**」。
- **与同批工作的对照**：[[NVMeoF-SAN-NSDI26]] 讨论的是解耦存储里 switched 与 switchless SAN 的流量控制协同，与本文共享「存储 I/O 路径上的网络竞争要专门治理」这一前提，但一个在机架级 SAN、一个在单机 VM 迁移窗口内。[[KubeDirect-NSDI26]] 绕开集群管理器的消息瓶颈，与本文「把控制路径从通用 CPU 挪到专用硬件/旁路」的思路同源。
- **技术族归属**：把一致性跟踪做成硬件指针、把背压做成 PFC 式的高低水位，属于 [[Programmable-Data-Plane]] 思路在存储虚拟化里的落地；暂停/恢复 LM 与增量状态复制的关系接近 [[Snapshot-Restore]] 的检查点语义（区别是这里的状态是**持续变化**的，所以必须靠指针锁窗而非快照）。
- **上游依赖与基线实体**：[[QEMU]]（Host Controlled 基线，也是本文 prototype 的挂接点，只改了 libvirt 的 mirror 调用）、[[RocksDB]]（用户负载）、[[RDMA]]（对照的低延迟通信基线）、[[Linux]]（guest 驱动与 SPDK/ext4 栈）。隔离面靠 [[VM-Isolation-and-Introspection]] 的常规假设：跨服务器共享 CXL/NVMe 时的访问控制仍需 hypervisor 页表。
- **可迁移判据**：本文最值得复用的一条是「**把『不可能暂停』变成『可以丢弃在飞工作』**」。任何在线后台任务（再均衡、压缩、修复、迁移）与前台 SLA 冲突时，先问「在飞的那部分工作能不能整段丢弃再重放」；能，就可以做成抢占式的，不能，就只能靠预留资源。
