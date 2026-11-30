---
type: paper
title: FM2：基于 CXL 内存池的快速虚拟机实时迁移
full_title: "FM2: Fast Live VM Migration in CXL Memory Pools"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857062.pdf]]"
source_md: "[[3828523.3857062.md]]"
tags: [cxl, memory-pooling, live-vm-migration, memory-tiering, virtualization]
updated: 2026-11-29
---

# FM2：基于 CXL 内存池的快速虚拟机实时迁移

> **原题**：FM2: Fast Live VM Migration in CXL Memory Pools

## 核心问题与洞察

实时虚拟机迁移（[[Live-VM-Migration]]）是数据中心实现无损维护、动态整合、负载均衡、资源去碎片化及紧急功耗退避的基础原语，且绝大多数紧急运维迁移发生在同一机架内部（§1、§2）。然而，传统迁移方式均须在**迁移请求发出后**通过网络传输整机内存状态（§2.1，图 1），使其在延迟敏感与内存密集型业务中代价高昂（例如 Azure 上最长可达 30 分钟）：
1. **Pre-copy 迭代收敛慢且占用网络**：在源端运行期间迭代拷贝脏页，易与共置网络业务竞争带宽；对于写密集负载甚至无法收敛，且需同时在源端与目的端双倍预留昂贵的本地 DRAM（§1、§2.1）。
2. **Post-copy 尾延迟剧增且弱化容错**：虽然切换极快，但目的端访存缺页触发跨网同步按需拉取，在指针追逐类负载（如 GAPBS）上可将单次迭代延迟放大高达 22×（§5.1.3）；且在源端内存完全迁出前，源/目节点任何一方故障都会导致 VM 永久丢失（§2.1、§3.4）。
3. **直接经由 CXL 运行传统迁移并非良方**：即便将 QEMU 迁移通道从 TCP/RDMA 替换为 CXL（`QEMU-CXL`），由于仍要在 pre-copy 关键路径上搬运全部 VM 内存，迁移耗时仍停留在约 6 s 量级（比 FM2 慢 7–30×），且引起高达 10%–28% 的应用性能下降（§1、§5.1.1）。

**核心洞察**：[[CXL]]（Compute Express Link）内存池通过多头设备（MHD）或 CXL 交换机让多台宿主机以字节/缓存行粒度通过 `CXL.mem` 协议直接 load/store 访问同一块远端内存池（§2.2），天然具备三项传统网络不具备的特性：**目的端晚绑定（late destination binding）**、**绕过网络与软件缺页开销的直接访存**，以及**与业务网络和本地内存隔离的独立互联通道**。与此同时，CXL 内存访问延迟高于本地 DRAM（如 Azure 报告高出 70–90 ns；本文实验平台本地 DRAM 延迟约 140 ns、CXL 约 240 ns，单设备读写带宽 21/24 GiB/s 对比本地 30/90 GiB/s，§2.2），因此既不能长期直接以 CXL 作为主内存运行，也不必在关键路径上同步拷贝全量内存。

基于此，**FM2** 将大块内存搬运完全移出迁移关键路径（图 2）：在迁移发生前，提前在共享 CXL 内存池中为候选 VM 维护一份后台增量同步的影子副本；迁移触发时仅需极短停机刷新剩余脏页、解映射并重映射 CXL 区域（时间复用，同一时刻仅单台主机挂载，无需跨机硬件缓存一致性即可在现有 CXL 2.0 硬件部署，§3），使目的端直接基于 CXL 恢复执行并立即释放源主机；随后依据源端采集的局部性元数据，将热工作集优先异步提升回目的端本地 DRAM。

## 核心设计

FM2 基于 Linux KVM 与 QEMU 构建了三大协同组件（§3、§4）：

### 1. FMSync：大页感知的后台影子同步与局部性追踪（§3.1，图 3）

- **两阶段粒度的脏页追踪**：常规运行时 VM 依赖 2 MiB 大页（[[Huge-Pages]]）降低 TLB 压力与虚拟化开销；若如 QEMU 般始终拆分为 4 KiB 追踪会引发严重性能退化（消融实验图 9 显示缺少大页支持导致 22% 性能下降）。为此，FMSync 在正常运行时以 **2 MiB 粒度**周期性遍历客户机页表检查 PMD 脏位并汇总至大页脏位图；仅当真正收到迁移请求进入 pre-copy 时，才将相关大页拆分为 4 KiB 基础页以最小化增量传输量。
- **低缓存污染流式拷贝**：用户态 FMSync 通过系统调用读取并清空内核位图，使用 32 字节对齐的 AVX2 non-temporal streaming stores（256 字节展开循环）将脏页从本地 DRAM 拷入 CXL 池（无向量指令平台则回退至标量 `memcpy` 加显式缓存行写回，§4），避免污染 CPU 缓存。
- **双旋钮限流控制**：暴露同步频率（`migrate_FMSync_freqctrl`，控制间隔以限制系统调用与 TLB flush 频率）与后台拷贝带宽上限（`migrate_FMSync_bandctrl`，按周期限流并平滑发送速率，如实验中限制为 1 GiB/s 或 CXL 带宽的 20% 即 4 GiB/s）。进入 pre-copy 与 downtime 阶段后自动解除带宽上限以全力压低迁移耗时。
- **2 MiB 粒度热度追踪**：在 CXL 专用元数据区维护固定大小的哈希表，按 epoch 采样 2 MiB 区域的 access/dirty 位，记录访问频次与最近观测到的 epoch（无需维护全局实时 LRU 链表），表满时淘汰最久未观测到的条目。

### 2. FMFlush：严格一致性交接与热集物化（§3.2）

当剩余脏页量降至目标停机阈值（如 150 ms）以内时，FMFlush 执行五步原子交接：
1. **暂停源端 VM**，进入迁移停机窗口；
2. **显式刷新源端 CPU 缓存**中属于该 VM 的内存区域，确保常规运行期间残留在缓存中的脏数据完全落入 CXL 池；
3. **物化有序热区列表**：将工作集哈希表中的有效条目按最近访问 epoch 降序排列（同 epoch 按访问频次破平），生成紧凑的有序 2 MiB 提升列表；
4. **提交最终增量**：将最后剩余脏页及有序列表写入 CXL 池；
5. **切换控制权**：通过轻量级 TCP 连接向目的端发送 vCPU 状态与 CXL 区域元数据；源端随即解映射（unmap）CXL 区域，源主机本地内存及整机资源可立即回收或下电；目的端映射该 CXL `devdax` 区域并恢复 vCPU 执行，停机阶段结束。

### 3. FMLift：基于 UFFD 的两阶段异步页提升（§3.3，图 4）

- **用户态大页原子重映射**：Linux 原生 `move_pages` 系统调用可能拆分大页且不支持 `device DAX`（`devdax`）映射。作者扩展内核为 `devdax` 添加 `userfaultfd`（UFFD）支持（§4），由用户态 FMLift 以 2 MiB 为单元执行五步 copy-and-remap：
  1. 对目标 2 MiB 区域注册 UFFD 并开启写保护（write-protect），阻塞并发写入；
  2. 在目的端本地 DRAM 分配新的匿名 2 MiB 缓冲区；
  3. 从 CXL 池拷贝该 2 MiB 页面至本地 DRAM；
  4. 调用等尺寸 `mremap(..., MREMAP_FIXED)` 将虚拟地址空间原址原子重映射至新 DRAM 物理页；
  5. 解除写保护，后续访存直通本地 DRAM。
- **先热后冷策略与带宽控制**：VM 恢复运行后，FMLift 优先按 FMFlush 生成的有序列表急切提升热点 2 MiB 区域，快速挽回本地 DRAM 性能；随后按 `migrate_FMLift_bandctrl` 设定的窗口反馈带宽上限，在后台平稳清扫其余冷页，避免与目的端业务争抢内存或 CXL 带宽。

### 4. 工程实现细节（§4）

原型基于 Linux 6.8.0 KVM（新增 651 LOC，含大页脏页追踪、定制拆页、`devdax` UFFD 支持）与 QEMU v8.2.91（FMSync 3,585 LOC、FMLift 1,431 LOC），并在 QEMU HMP 中扩展了 6 条命令：`migrate_FMSync_start`、`migrate_FMSync_freqctrl`、`migrate_FMSync_bandctrl`、`migrate_FMSync_switchover`、`migrate_FMLift_start` 与 `migrate_FMLift_bandctrl`。

## 关键证据

作者在两台配备 AMD EPYC 9015（8 核、768 GB 本地 DDR5-5600、100 GbE ConnectX-5 NIC）且通过 PCIe x8 接入同一双端口多头 CXL 2.0 设备（128 GB DDR5-4800，使用其中 80 GiB）的服务器上完成实测评估，统一设定停机目标 150 ms 且不限制 QEMU 网络基线的迁移带宽（§5）：

| 实验场景 / 指标 | 基线对比 | 核心量化结论 |
|---|---|---|
| **Redis + YCSB（60 GiB VM, §5.1.1, 图 5–6, 表 1）** | `QEMU-Hybrid`、`QEMU-CXL`（注：multifd 劣于 `QEMU-CXL`；RDMA 与 `QEMU-Hybrid` 相近） | 迁移时间相比 `QEMU-Hybrid`（14.8–22.9 s）**缩短 20–68×**（最重写入 YCSB-A 仅 **0.8 s**），相比 `QEMU-CXL`（约 6 s）快 **7–30×**；停机始终低于 150 ms（减少约 2×）；稳态 FMSync 开销 ≤ 2%；4 s 内恢复吞吐（全扫描 YCSB-E 约 7 s）；中位 p99 延迟比 `QEMU-Hybrid` / `QEMU-CXL` 分别降低 **7%**（最高 13%）和 **17%**（最高 28%） |
| **VoltDB + TPC-C（20 GiB VM, §5.1.2, 图 7）** | `QEMU-Hybrid`、`QEMU-Postcopy` | `QEMU-Hybrid` 耗时 5.3 s 且迁前吞吐跌约 9%；`QEMU-Postcopy` 切换后持续低吞吐达 8.4 s；FM2 迁移时间缩短 **7.5×**，迁前紧贴无迁移基线并在数秒内恢复 |
| **GAPBS 图计算（60 GiB VM, §5.1.3, 图 8, 表 2）** | `QEMU-Hybrid`、`QEMU-Postcopy`（CC/BFS on Web/Twitter） | `QEMU-Hybrid` 耗时 9.55–11.07 s；`QEMU-Postcopy` 耗时 12.81–14.87 s，且指针追逐缺页令首轮迭代慢高达 **22×**（CC-Web 达 12.68 s）；FM2 总迁移仅 **0.26–0.27 s**（提速约 **40×**，停机 0.12–0.13 s），最慢迭代比 Post-copy 快 **9–17×**，稳态开销 < 2% |
| **消融实验（Redis YCSB-A, 20 GiB VM, §5.2, 图 9）** | 逐项叠加优化 | 基础页 FMSync 性能降 **22%**；加 2 MiB 大页消除稳态退化但首轮仍降 **19%**；加限流与流式拷贝消除首轮冲击；直连 CXL 运行损失约 **16%**；无热度 FMLift 约 **5 s** 恢复，加工作集优先提升缩至约 **2 s** |
| **敏感性分析（§5.3, 图 10）** | 扩展 VM 内存大小与写比例 | `QEMU-Hybrid` 迁移时间随 VM 内存线性增长，FM2 对内存总量基本不敏感（总迁移 < **300 ms**，停机 < **130 ms**），仅随写强度小幅上升 |
| **CXL Pod 紧急功耗腾退（§5.4）** | `QEMU-Hybrid` vs 微软 10 s 紧急控制红线 | 计入 2–3 s 电表更新与 6 s IPMI 断电延迟，FM2 端到端仅 **9 s** 完成整机腾退下电，满足 10 s 紧急功耗超配窗口；`QEMU-Hybrid` 需 **25 s** |

## 隐含假设与批判性分析

1. **迁移域拓扑与池容量约束（§3.4）**：FM2 仅适用于共享同一 CXL 内存池（MHD 或 CXL 交换机）的机架/Pod 级局部迁移域，无法取代跨机房或跨池迁移。同时，$H$ 台主机上各维护 $V$ 个内存为 $M$ 的影子副本需占用 $H \times V \times M$ 的池容量；当池容量不足时，运营商只能为关键业务（如微软云中占比约 30% 的高优先级负载）预留影子副本或仅暂存冷页，其余 VM 仍需回退传统迁移或预同步。
2. **故障域转移与 CXL 可用性依赖（§3.4）**：虽然 FM2 消除了传统 post-copy 中源主机宕机导致 VM 丢失的风险（交接后源端即可安全断电），但自交接完成至 FMLift 将全部页提升回本地 DRAM 的窗口期内，VM 的完整状态完全依赖共享 CXL 设备的持续可用性。
3. **多 VM 并发竞争、硬件形态与直通设备边界**：在多租户大规模场景下，多个 VM 并发执行 FMSync 与 FMLift 会共同竞争 CXL 池带宽与本地内存带宽（如 8 个 VM 各设 4 GiB/s 上限合计需 32 GiB/s，§3.4），需要细粒度配额编排。此外，现有原型仅在双机 MHD 拓扑和标准 `virtio` 设备 VM 上验证（§5），未涉及大规模 CXL switch 争用特征，也未解决带有 SR-IOV、DPDK 或 RDMA 直通硬件设备的虚拟机状态同步与跨主机切换问题。

## 关联脉络

- **CXL 内存池化与分层内存**：建立在 [[CXL]] 与 [[Memory-Pooling]] 基础设施（如 Pond、Oasis）及 [[Memory-Tiering]] 系统（如 TPP、Memtis、HeMem）之上；与同会期的 [[Chameleon-ATC26]]（聚焦基于 RDMA/分离式内存与 mTHP 的虚拟机冷内存超卖）及 [[CBC-ATC26]]（面向 CXL 分层内存的键值索引优化）共同构成虚拟化与系统层深度利用 CXL 异构内存谱系的设计图谱。
- **虚拟机迁移与快速快照演进**：突破了 Clark 等人提出的经典 pre-copy、Hines 等人的 post-copy 及混合 [[Live-VM-Migration]] 必须在线路关键路径上传输全量状态的根本瓶颈；相比需提前锁定并预占目的端内存的传统主动快照（proactive snapshotting），FM2 借助共享内存池实现了**目的端晚绑定**与跨主机时间复用交接。
- **云功率超配与弹性控制面**：直接服务于诸如 EMPower 与 Flex 所倡导的数据中心机架级功耗超配（power oversubscription）与能量比例化（energy proportionality）场景（§5.4），通过将整机腾退压入 10 s 阈值以内，使实时虚拟机迁移从低频维护工具转化为可参与紧急功率调控的活跃原语。
