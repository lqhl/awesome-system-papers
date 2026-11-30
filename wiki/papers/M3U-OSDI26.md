---
type: paper
title: M3U：面向高端虚拟机 post-copy 迁移的可扩展内核内存管理
full_title: "M3U: Scalable Kernel Memory Management for Efficient Post-copy Live Migration of High-end Virtual Machines"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-xu-yizhe.pdf]]"
source_md: "[[osdi26-xu-yizhe.md]]"
tags: [live-migration, post-copy, kernel-mmu, virtualization, iommu]
updated: 2026-11-30
---

# M3U：面向高端虚拟机 post-copy 迁移的可扩展内核内存管理

> **原题**：M3U: Scalable Kernel Memory Management for Efficient Post-copy Live Migration of High-end Virtual Machines

## 核心问题与洞察

论文把「高端虚拟机」定义为至少 **64 vCPU、256 GB 内存、100 Gbps 网络、600k IOPS** 的实例，并引用 GCP 2025 年文档指出 **85.7%** 的在售机型已可提供该配置（§1）。这类实例的迁移被 pre-copy 的**收敛问题**卡死：vCPU 脏页速率超过网络带宽，停机条件永远不满足。作者统计了自有云 12 个月内 **5 万余条**高端 VM 的 pre-copy 迁移样本，成功率仅 **81%**，失败根因基本都是收敛问题（§1）。因此高端 VM 只能走 post-copy。

但 post-copy 在高端规模上暴露出两个量级上不可接受的代价（§2.2）：

- **停机时间过长（downtime）**。post-copy 要求在目标机恢复 VM 之前把脏页逐页标记为 not-present，即**脏页注册**。对一个 128 GB 工作集的 VM，这会产生最多 **3200 万次** unmap 操作；由于迁移线程是用户态进程，只能走内核 unmap 接口（图 1 的 ①），而 unmap 受锁保护且互斥执行，成本随操作数近乎线性增长。实测工作集加到 128 GB 时停机超过 **3 秒**，脏页注册占总停机 **57%–66%**（图 2）。
- **post-copy 时长（PCT）与 guest 性能双崩**。带页重建要在多级页表间维持一致性，锁争用把页传输吞吐压到物理网络带宽的 **9.2%**（图 4）。实测 Redis（1 线程、24 GB 工作集、随机 SET）在 VM 已恢复后仍出现 **超过 15 秒**的网络中断，PCT 达 **24 秒**，而把剩余 24 GB 经 50 Gbps 传完理论只需 **3.84 秒**（图 3）。

论文进一步指出已有工作 TDP MMU 只解决了 EPT 更新这一小块：它把整 MMU 自旋锁换成读锁 + 原子更新 EPT 项，但 HPT 与 IOPT 的更新仍在锁内，也没有处理页大小抉择，因此端到端收益有限（图 4）。

**核心洞察**（§2.4）：内核 MMU 的严格锁保护是为通用语义设计的，在 post-copy 场景下**被过度使用**。过度加锁集中在两处：(1) 物理内存的分配/释放——迁移期间根本不需要；(2) 页内容拷贝与 userfault handler 的耦合——可以解耦成并行路径。再加上一个「不去优化而是消除」的判断：IOPF（I/O page fault）处理路径受 PCIe 事务与硬中断限制，单次延迟是普通缺页的 **2×**（均值）/ **3.21×**（最大）（图 5），且会阻塞整条设备 DMA 队列，因此正确做法是**让 IOPF 几乎不发生**。

## 核心设计

M3U（Migration Memory Management Unit）做成内核 MMU 的**模块化插件**，通过标准 MMU 操作抽象与原 MMU 交互，不改动 VMM 其他功能；整个迁移期间 HPT/EPT/IOPT 的映射关系保持不变，因此 MMU 操作变轻、锁争用大幅下降（图 6）。实现约 **2000 LoC 用户态 + 4000 LoC 内核**，基于 QEMU 8.2 与 Alios（Linux 4.19），并验证可在 4.19 / 5.15 / 6.6 上适配（§5）。

### 1. 并行脏页注册（§4.1，图 7–8）
- **Page flagging 取代 unmap**：把一次 2 MB 项拆成 512 个 4 KB 项并清掉 Present 位，同时用 HVA dirty bitmap 记录缺失（每 bit 对应一个 4 KB 页）。因为物理内存全程不释放，后续按需取回时无需重新分配，也没有重映射逻辑。
- **冗余消除**：VM 停机期间不运行，因此 (a) MMU notifier 里擦除 EPT 的回调可以整个删掉（EPT 尚未构建），(b) 每次 unmap 的 TLB flush 可以聚合为注册结束后的一次 flush。
- **锁空间分区**：把 HVA 空间切成互不相交的 **1 GB** 区域，每个区域只需对应的 PUD/PMD 锁；VMA 锁因映射未变而不再需要。脏页按 HVA 严格递增到达，page-grouping worker 按 1 GB 边界分组后分发给 discarding worker，从而做到**无锁争用的并行注册**。线程池按每 **8 GB** guest 内存配 1 个 worker，上限 16（实测收益在此饱和）。

### 2. 解耦的 userfault 流水线（§4.2，图 9）
- **独立地址空间 PVA**：为静态保有的物理内存建立 post-copy virtual address 空间，active pushing 可以直接把远端页数据拷进 guest 内存，**消除 QEMU 原有的 user/kernel 中间拷贝**；随后只清 dirty bitmap 位并向**专用单线程**提交异步的页表更新请求，跨表一致性维护因此不再在数据流线程间争锁。
- **Multi-pushing**：每条数据流一条独立 socket，源端分派、目标端并发接收；实测 **6 条流**时达最优（图 13），迁移带宽约 **80 Gbps**（host 可用 100 Gbps），管理面配置为 6–8 条。
- **混合页表更新**：demand paging 走 4 KB（避免过量取页、压低单次缺页延迟），active pushing 走 2 MB。2 MB 合并条件是「512 个 4 KB 页全部到位」，用**原子 bitmap 操作**检查、无需持锁，把 512 次页表更新压成 1 次。demand paging 独占一条上限 **20 Gbps** 的专用流，避免被 bulk 流量堵住。

### 3. 设备状态预装（§4.3，图 10–11）
作者先刻画 IOPF 结构：几乎所有 IOPF 都发生在 VM 恢复后的头几秒，且分为 **descriptor fault**（驱动访问固定位置的 virtqueue vring / descriptor）与 **buffer fault**（动态分配的 I/O buffer）。后者因为驱动总是先用 CPU 触碰（填 header、下发命令），实际已被 vCPU 缺页取回，因此 **descriptor fault 才是 IOPF 主体**；而 descriptor 位于循环复用的固定控制结构里，每次迁移中每页最多缺一次。

既然 virtqueue 及其引用 buffer 的内存足迹很小（各压力下总计不超过约 **671 MB**，图 10a），且按生产配置（pre-copy 20 Gbps、停机窗口 100 Gbps）传输耗时不超 **300 ms**（图 10b），就在停机窗口内一次性把 dirty virtqueue 状态（vring、descriptor、引用 buffer）解析、导出、在目标端重建安装。全程对 guest OS 透明、不需改 guest。§4.4 用「源端 dirty bitmap 保证每页至多传一次 + 目标端 received bitmap 保证每页至多恢复一次」来排除 demand paging 与 active pushing 同时写同一页的竞争。

## 关键证据

平台（§6.1）：源/目标各双路 32 核 Xeon 8369B、512 GB DDR4、一块 DPU（PCIe Gen3 x8，最大 200 Gbps）；guest 为 Ubuntu 20.04.6 + Linux 5.4，默认 **64 vCPU / 256 GB / 100 Gbps vNIC**（I/O pass-through）；host 固定 2 MB 大页且关闭 THP。迁移采用实践主流的 **hybrid**（pre-copy 一轮 + post-copy），迁移可用带宽 100 Gbps。基线为 QEMU 8.2 + Linux 4.19 + DPU VirtIO offload + ATS/PRI 的 IOPF 方案；TDP MMU 因与 DPU 平台不兼容，单机部署在 Linux 5.15 上，只比 paging efficiency 与 PCT。

- **停机（图 12、图 17）**：脏页注册耗时降低 **60.0%–90.2%**（最高 90.2%），总停机最多降低 **47.0%**。脏页注册在停机中的占比从 **40.2%–64.4%** 降到 **6.1%–15.4%**；设备状态预装自身花 **94–304 ms**，占停机 **12.7%–29.0%**，平均额外增加 **131.6 ms**——相对收益可以忽略。剩余停机主要是 CPU 状态迁移（**0.2–1.4 s**）与 VM 启动（**121–169 ms**），作者承认这部分受 QEMU-KVM 硬件相关接口限制，很难再压。
- **PCT（图 18）**：相对基线降低 **85.8%–89.6%**；即便只用 1 条 pushing 流也降低 **33.4%–55.6%**（纯靠数据拷贝与跨表更新解耦）。TDP MMU 最多降低 **55.7%**，不及 M3U 用 ≥2 条流的效果。页大小是关键变量：基线用 2 MB 时 PCT 再降 **12.6%**，TDP MMU 再降 **25.7%**，印证「按 fault 类型定页大小」的价值。
- **分页效率（图 13–15）**：相对 4 KB 基线提升 **7.6–8.3×**（6 条流）；单流也提升 **1.6–2.1×**；相对 TDP MMU 在带负载场景（Liblinear / Graph500 / Llama.cpp-8B）提升 **3.9–4.5×**（4 KB）与 **2.6–3.6×**（2 MB）。叠加 QEMU 既有的 send-once 机制后不会产生传输放大。
- **IOPF（图 16）**：每次迁移的 IOPF 总数降到 **0.2–3.8** 次，相对基线最高**减少 98.5%**，且不再随 guest I/O 压力与 VM 规格（vCPU/内存）放大——基线则随规格线性增长。
- **guest 性能（图 19–20）**：YCSB on Memcached 上，操作延迟相对 2 MB 基线低 **1.8–4.9×**、相对 4 KB 基线低 **8.3–14.5×**；Memtier on Redis/Memcached 的 SET 吞吐谷值损失减少 **2.6–4.1×**。

## 隐含假设与批判性分析

1. **「物理内存全程静态保有」把复杂度转移给了配额与超卖**。M3U 的核心简化是取消迁移期的内存分配/释放（§4.1）。这在目标机有足够空闲内存时成立；§7 的 Discussion 明确承认 post-copy 期间**禁止目标机 swap 迁入内存**，即迁移期必须全驻留。对一个 256 GB 甚至更大的实例做批量疏散时，这等价于要求目标机具备完整对等容量，集群级碎片化下的装箱率会明显低于支持迁移中回收/超卖的方案。论文只说「迁移之外仍支持超卖」，没有量化迁移密度下降。
2. **97% 收益来自「减少操作数」而非「并行化」的归因不够干净**。停机降低的机制里同时混入了三件事：page flagging 替代 unmap（操作本身变便宜）、删除 EPT notifier 与聚合 TLB flush（删除冗余）、1 GB 分区并行（提高并行度）。图 12 只报总时间与线程数饱和点（16 线程），没有把三者拆开消融，因此「锁过度使用是根因」这一核心论断在**定量**上只被间接支持（虽说 §2.2 的 57%–66% 占比是有力的动机证据）。
3. **1 GB 分区并行的前提是脏页按 HVA 严格有序到达**。§4.1 明确依赖「源端以地址递增顺序发送」来分组。这限制了未来把源端改成乱序/优先级驱动调度（例如按工作集热度的 para-virtualized 优先传输，§8 中 Abé 等人的做法）的空间；一旦乱序，grouping worker 本身可能成为新瓶颈。
4. **设备状态预装的正确性依赖停机时 drain 的完备性**。§4.3 要求先做 device draining 冲刷在途包。§7 承认残余 IOPF（0.2–3.8 次）来自 guest VirtIO 前端在「分配 buffer」与「把 buffer 写入 descriptor」之间的时间窗——若迁移恰在此窗内进入停机，buffer 脏则仍会 IOPF。要彻底消除需改 guest 前端并让 guest 感知迁移，违反透明性原则，作者明确放弃。
5. **评测只覆盖「一轮 hybrid pre-copy 后即停机」的设定**。§6.1 明说这是为了让 post-copy 差异更显著。真实生产里 pre-copy 轮数与残留脏页量差异极大，而 M3U 的收益与「残留脏页比例」强相关（脏页注册成本、初始 dirty bitmap 规模、IOPF 数量都随之变化）。论文没有给出残留脏页从 1% 到 50% 的敏感性曲线，也没有报 pre-copy 轮数更多时的端到端总迁移时间。
6. **对 1 GB 大页与更严 SLO 的适配未展开**。§2.2 解释默认不用 1 GB 页是因为部署中难拿到连续物理区；但这意味着 M3U 的 page flagging 在 1 GB 项上的拆分成本（512 倍放大）完全没有被评估。若客户机使用 1 GB THP 或 GPU/加速器的大 BAR 直通，拆分粒度与 IOPT 更新量都会显著变化。
7. **失败容错仍停留在引用他人工作**。§7 只说可采用基于 checkpoint/restore 的 post-copy 容错方案。post-copy 期间 VM 内存状态分处两地，任一节点故障即不可恢复，而高端 VM 恰恰是最不能接受不可恢复故障的实例——这是本文未覆盖但绕不开的部署风险。

## 关联脉络

- **post-copy 谱系**：post-copy 原始方案（Hines & Gopalan, adaptive pre-paging + dynamic self-ballooning）、hybrid pre/post-copy 组合、以及 QEMU 的 postcopy preempt / multifd（M3U 的 multi-pushing 直接建在 multifd 之上，§5）。
- **被超越与批判的对象**：TDP MMU（内核 MMU 可扩展性 SOTA，仅并行化 EPT 更新）；Abé 等人的 enlightened post-copy（需 guest 配合，被以「破坏透明性」为由放弃）。
- **I/O 页故障方向**：VPRI（软硬协同 IOPF）、VIO（弹性直通，把 IOPF 转成 CPU 缺页但不降低频率）、coIOMMU、VFIO-based post-copy（仅针对 Intel XXV710，兼容性差）。M3U 的差异化定位是「不优化 IOPF 处理，而是先识别 IOPF 结构再消除它」。
- **同批次内存与虚拟化议题**：[[Zeng-CompactionFree-Defrag-OSDI26]] 同样在 GVA→GPA→HPA 两级翻译上做文章，但方向相反——它靠扩张 GPA 空间免除 guest 压缩，M3U 靠冻结映射、只翻权限位来免除 unmap；两者都验证了「虚拟化中间层的间接性本身就是可利用的资源」。[[Blowfish-OSDI26]]（分离式内存下的弹性 VM 内存）与 [[RamRyder-OSDI26]]（弹性内存池）处理的是本文 §7 回避的容量弹性问题，可与 M3U 的「迁移期必须全驻留」假设对照阅读。[[Ichnaea-OSDI26]] 的精确内存对象追踪可用于给 M3U 的 dirty bitmap 提供对象级语义（当前只到页级）。
- **观测与一致性**：[[Sepia-OSDI26]] 揭示 DDIO 与 page coloring 对宿主内存布局的敏感性，提示 M3U 用 2 MB 宿主大页 + 关闭 THP 的固定配置在生产机型上未必最优；[[Soul-OSDI26]] 从广义缓存一致性切入同步问题，与本文「跨表一致性是争用来源」的判断是同一类结构性观察。
