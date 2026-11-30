---
type: entity
title: QEMU
kind: system
aliases: ["QEMU", "KVM"]
tags: [virtualization, hypervisor, binary-translation, live-vm-migration, cxl, memory-model, post-copy-migration]
updated: 2026-11-30
---

# QEMU

**QEMU** 是开源全系统与用户态机器仿真器及虚拟机监控器（VMM），既通过动态二进制翻译（TCG）实现跨指令集（如 x86、ARMv8、RISC-V）的全系统与用户态指令模拟，又常与 **Linux KVM** 协同构成硬件辅助虚拟化（含设备仿真、内存管理、实时迁移与嵌套虚拟化）的事实标准底座。在当前 Wiki 收录的 ATC 2026 论文中，QEMU/KVM 既是跨架构内存序桥接与 CXL 实时虚拟机迁移的核心扩展及对比基准（[[UniMM-ATC26]]、[[FM2-ATC26]]），也广泛支撑了机密计算、内存超售、嵌套 I/O 与快速快照恢复等系统原型研究。

更后一批工作里，QEMU 的定位进一步收缩：它几乎不再作为「被深入批判的算法主体」，而变成**被外科手术式修改的控制面 + 设备模型**——单篇论文对 QEMU 的改动量普遍在**四处补丁到数千行**之间（[[RamRyder-OSDI26]] 只改 **4 处**，[[Zeng-CompactionFree-Defrag-OSDI26]] 三层共计约 **7K LoC**，[[M3U-OSDI26]] 为 **4,000 行内核 + 2,000 行用户态**），而真正的创新发生在 KVM、宿主 kernel 或新的页表/地址空间抽象里。同时，QEMU 的**默认迁移与内存后端路径**（4 KB 脏页跟踪、同步全量拷贝、逐页 unmap、memory-backend 初始化）成为多篇工作的共同瓶颈来源。

MLSys 2026 只留下一篇，但它给出一个前面两批都没有的角色：**流片前的软件自举目标后端**——[[TritorX-MLSys26]] 把同一个算子生成后端切到下一代硬件的 QEMU 模拟器上跑，让 ATen 算子库的移植在硅片到位之前就能开始并验收。

---

## 核心角色与机制维度

1. **跨 ISA 动态二进制翻译（DBT）的内存一致性桥接**：QEMU 原生 TCG 在弱内存模型宿主机（ARMv8、RISC-V）上模拟强内存模型客体（如 x86-TSO）时，依赖保守的粗粒度栅栏插入策略。
2. **基于 KVM 的虚拟机内存管理与实时迁移**：QEMU 协同内核 KVM 负责客户机页表脏页追踪（`QEMU-Hybrid`、`QEMU-Postcopy` 等）与内存搬运控制面，在 [[CXL]] 内存池化与大页（2 MiB）场景下暴露出追踪粒度与关键路径传输瓶颈。
3. **设备仿真、机密虚拟化与嵌套虚拟化底座**：QEMU 的 `ivshmem`、VFIO 设备直通接口以及嵌套 KVM 的 `EPT02` 路径，亦是多项虚拟化安全与 I/O 优化工作的切入点。
4. **实验隔离容器**：[[kSTEP-OSDI26]] 的每个 fuzz worker、[[muUSB-OSDI26]] 的驱动录制器、[[iLand-OSDI26]] 的效率对照均把 QEMU 当作「可重置、可插桩、可回滚」的隔离盒子，而非优化对象；这也意味着 QEMU 的**保真度边界**（mock 时钟、软件拓扑、TCG 语义）开始直接影响其他系统的结论可信度。
5. **流片前的软件 bring-up 目标后端**：[[TritorX-MLSys26]] 把同一个算子生成后端切到下一代硬件的 QEMU 模拟器上跑，单次运行拿到 **73.1%** 的 OpInfo 覆盖，并把期间的编译失败与特性缺口汇总反馈给编译器与 ASIC 工程师——模拟器因此不只是测试床，而成了**规格传递通道**。

---

## 机制维度一：DBT 内存序桥接与迁移路径重构

| 论文 | 涉及版本与组件 | 角色定位 | 核心改进、批判与量化结论 |
| :--- | :--- | :--- | :--- |
| [[UniMM-ATC26\|UniMM]] | **QEMU 8.0**（基于 CrossMapping FSM 的 DBT） | **扩展集成与基线批判** | 批判 QEMU 原生方案在访存前粗暴插入 `dmb ld`/`dmb full`（ARMv8）或 `fence r.r`/`fence rw.w`（RISC-V）且存在 RMW 处理缺陷；集成 UniMM 自动生成的 `ModelTable` 最小栅栏桥接后，ARMv8 与 RISC-V 模拟 x86 的额外栅栏平均减少 **13.36%** 与 **12.91%**（重型全栅栏分别降 **29.37%** 与 **29.81%**），PARSEC 3.0 性能平均提升 **7.71%** 与 **7.04%**；模拟更严格的 SC 仅带来 **0.58%** / **0.40%** 平均性能损失 |
| [[FM2-ATC26\|FM2]] | **QEMU v8.2.91**（+5,016 LOC，6 条 HMP 命令）与 **Linux 6.8.0 KVM**（+651 LOC） | **深度扩展与核心基线** | 批判 QEMU 原生迁移始终将 2 MiB 大页拆为 4 KiB 追踪（导致 22% 退化）且在关键路径同步拷贝全量内存（即便是 `QEMU-CXL` 迁移 60 GiB VM 仍需约 6 s 且降速 10%–28%）；通过在 KVM 扩展 2 MiB 脏页追踪、按需拆页与 `devdax` `userfaultfd` 并在 QEMU 集成 FMSync/FMLift，60 GiB Redis+YCSB 迁移较 `QEMU-Hybrid` 快 **20–68×**（YCSB-A 仅 **0.8 s**，停机低于 150 ms）、较 `QEMU-CXL` 快 **7–30×**，GAPBS 提速约 **40×**（0.26–0.27 s），CXL Pod 整机腾退从 `QEMU-Hybrid` 的 **25 s** 压至 **9 s** |

### 1. 跨 ISA 动态二进制翻译内存模型优化（[[UniMM-ATC26]]）

- **对 QEMU 原生方案的缺陷诊断**：[[UniMM-ATC26]] 指出（§5.2，表 4–6），QEMU 8.0 在使用 ARMv8 或 RISC-V 宿主机模拟 x86-TSO 时，不仅会在每次访存前保守插入重型全栅栏或加载栅栏，还因未能正确处理 `amo`、`lr/sc`、`ldar/stlr` 等 RMW 指令语义而存在潜在并发正确性缺陷。
- **表驱动精准桥接与保守边界**：UniMM 基于事件集映射的二维 `ModelTable` 自动求解跨 ISA 保序缺口（`tgtTabs \ srcTabs`），并按强度升序优先匹配轻量级栅栏（如以 `dmb ld`/`dmb st` 替代 `dmb full`，以 `fence r.w`/`fence w.w` 替代 `fence rw.w`）或 `Aq/Rl` 语义指令，再通过 CrossMapping FSM 接入 QEMU 8.0。在实现上，为控制动态翻译复杂度，QEMU 侧对 3 个及以上访存构成的依赖链保守按无序处理，仅精确桥接两两访存对（§5.2.2）。
- **实测收益**：在双路 Kunpeng 920（ARMv8）与 LicheePi 4A TH1520（RISC-V）上运行 PARSEC 3.0，QEMU 8.0 集成 UniMM 后额外栅栏最多分别减少 **19.14%**（`dedup`）与 **20.21%**，性能最高提升 **15.61%**（`vips`）与 **12.95%**；全量替换 `dmb full` / `fence rw.w` 的比例近三成。

### 2. CXL 内存池下的实时虚拟机迁移重构（[[FM2-ATC26]]）

- **对 QEMU 迁移架构的双重批判**：[[FM2-ATC26]] 系统评估了传统 `QEMU-Hybrid`、`QEMU-Postcopy` 以及直接把迁移通道替换为 CXL 的 `QEMU-CXL`（§1、§2.1、§5.1），揭示两大根因：其一，常规运行若沿用 QEMU 4 KiB 脏页追踪会破坏 2 MiB 大页 TLB 效率（消融实验显示稳态性能下降 **22%**）；其二，即使网络替换为字节寻址的 CXL，关键路径搬运全量内存仍造成约 **6 s** 迁移耗时与 **10%–28%** 的 p99 延迟/吞吐劣化，且传统 post-copy 在 GAPBS 等指针追逐负载上可使单轮迭代慢达 **22×**。
- **KVM 与 QEMU 协同扩展**：原型在 Linux 6.8.0 KVM 中新增 **651 LOC**，支持 2 MiB 粒度 PMD 脏页遍历、仅在进入 pre-copy 时按需拆分为 4 KiB 增量页，并为 `devdax` 设备增加 `userfaultfd`（UFFD）写保护支持；在 QEMU v8.2.91 中分别以 **3,585 LOC** 和 **1,431 LOC** 实现流式影子同步 **FMSync**（采用 32 字节对齐 AVX2 non-temporal stores 避免缓存污染）与用户态原子重映射提升 **FMLift**（`mremap(..., MREMAP_FIXED)`），并在 QEMU HMP 新增 `migrate_FMSync_*` 与 `migrate_FMLift_*` 共 6 条控制命令（§4）。
- **跨负载与应急调控结果**：相比未限流基线，FM2 在 20 GiB VoltDB+TPC-C 上比 `QEMU-Hybrid` 快 **7.5×**；在 60 GiB Redis+YCSB 上中位 p99 延迟比 `QEMU-Hybrid` 与 `QEMU-CXL` 分别降低 **7%** 与 **17%**；并在微软 10 s 紧急功耗超配窗口下，以端到端 **9 s** 完成整机迁出并 IPMI 断电（`QEMU-Hybrid` 需 **25 s**，§5.4）。

### 3. 虚拟化底座的其他用途：机密共享、超售与嵌套 I/O

除上述两项直接改造并深入剖析 QEMU/KVM 核心机制的工作外，多篇 ATC 2026 论文也基于 QEMU/KVM 构建系统原型或开展评估：

- **机密计算共享通道（[[Mica-ATC26]]）**：基于 OpenCCA 与 QEMU（`cca/2025-06-12` 及 9.2.4 功能原型）实现跨 Realm 策略隔离，为 QEMU `ivshmem` 设备新增 `protected` 标志（+219 LoC）并在宿主机 KVM 引入 `KVM_MEMORY_ATTRIBUTE_PRIVATE_SHARED`，同时指出当前 QEMU CCA 模拟存在 **3 GB** 宿主内存上限的评估边界。
- **内存超售与嵌套虚拟化（[[Chameleon-ATC26]]、[[Courier-ATC26]]、[[PAVE-ATC26]]）**：[[Chameleon-ATC26]] 基于 QEMU v8.2 与 Linux v6.18 验证面向 RDMA 分离式内存的 mTHP 暂存页回收机制；[[Courier-ATC26]] 在 $L_1$ 客体中通过 QEMU 与 VFIO `ioctl` 分配 shadow vring，并在数据面 kick 路径上绕过用户态 QEMU VMM；[[PAVE-ATC26]] 则针对嵌套 KVM（Linux 5.16）中的 `EPT02` 懒惰构建瓶颈，通过 L0 预构建与跨 MicroVM 只读 EPT 共享将 64 并发嵌套快照恢复加速 **7.11×**。

---

## 机制维度二：迁移、GPA 抽象与嵌套页表

| 论文 | QEMU 版本 / 形态 | 角色 | 核心发现与量化结果 |
|---|---|---|---|
| **[[M3U-OSDI26]]** | QEMU **8.2** + Alios（Linux 4.19）；约 4,000 LoC 内核 + 2,000 LoC 用户态 | **被外科手术式改造的迁移控制面** | post-copy 在高端 VM（≥**64 vCPU / 256 GB / 100 Gbps**）上暴露两个量级问题：128 GB 工作集的脏页注册产生最多 **3200 万次** unmap，停机超 **3 s**（注册占 **57%–66%**），页传输吞吐仅物理带宽的 **9.2%**；M3U 用 page flagging 取代 unmap + 1 GB 分区并行 + PVA 独立地址空间，使注册耗时降 **60.0%–90.2%**、总停机最多降 **47.0%**、PCT 降 **85.8%–89.6%**、分页效率提升 **7.6–8.3×**、IOPF 降到 **0.2–3.8 次/迁移**（最多 –**98.5%**） |
| **[[Zeng-CompactionFree-Defrag-OSDI26]]** | QEMU **8.2.94** + KVM，宿主 Linux 6.10；三层共约 **7K LoC** | **被扩展的 guest 物理地址抽象层** | 反碎片化（LLFREE/CBMM）与反碎片化+压缩（THP 三配置）路线都只能达到无碎片基线 NoFrag 的 **49%–72%** 吞吐；INFINIDEFRAG 把 GPA 当（近乎）无限地址空间，用 VirtIO 协商按 **1 GB 块**做 memory trade，持续产连续物理内存 **0.91 GB/s → 约 20 GB/s（19×）**，整体提升 **21%–105%**；代价是每 4 KB 页 **64 B**（约 **1.6%**）元数据与启动时预留 **96 GB** 区域 |
| **[[NestedSEV-OSDI26]]** | L0 = Linux/KVM **6.11.0** + QEMU **9.1.0** | **L0 设备模型与嵌套后端** | 单层 SEV 已使 `VMMCALL` 开销 +**41%**，SEV-ES 比 SEV 慢 **2.9×**，SEV-SNP 反比 SEV-ES 快 **12%**；嵌套下 SEV virtualization 约慢 **2×**，但 **SEV-ES virtualization 反而快于 SEV₀ virtualization**（切换 VMSA 更便宜）；STREAM 上 KVM 的 **10%–12%** 开销在**不开 SEV 时也存在**，说明它是 KVM 实现而非 nested SEV 的错 |
| **[[Janus-OSDI26]]** | Kata 的 QEMU/KVM 基线；L0/L1/L2 全层 Linux 5.10.134 | **嵌套虚拟化基线的提供者** | Kata-KVM 一次世界切换 **16,002 cycles**，Janus 降到 **2,700**；Janus 不再建中间页表（无 SPT、无 `EPT_1→2`），仅影子化 PGD 一层，只新增一个 hypercall |
| **[[RamRyder-OSDI26]]** | QEMU 仅改 **4 处**（DAX 块组成 NUMA 节点并经 ACPI 暴露、扩展 Guest Agent、集成 RPC 客户端、运行时挂/摘通道） | **最小侵入式硬件拓扑抽象** | 每 DAX 设备切 **128 MB** 块，用 Linux 既有 memory hotplug 做容量弹性（>80% 热插、连续多秒 <40% 热拔）；把内存通道包装成 C-NUMA 节点再聚成 S-NUMA，复用 Linux NUMA 框架而不改硬件 |
| **[[Blowfish-OSDI26]]** | QEMU **8.2.1** + Linux 6.1（宿主约 6,000 行、客户机约 1,700 行） | **评测宿主** | Fair MGLRU 修正 2 MB folio 的 **512×** 访问概率偏置；对照 HyperAlloc / HyperAlloc-4K × guest/host paging |
| **[[muUSB-OSDI26]]** | QEMU + KVM（Linux **v6.8**）作录制机 | **实验隔离 + 精确故障注入盒** | 用 stage-2 EPT fault（`PT_ACCESS_MASK`）在最低层拦截，**0.03 ms/事件**（中断 **0.009 ms**）vs 作者最初的 stage-1 方案 **0.14 ms**（超过 isochronous 间隔并打断 USB 传输）；整体只让驱动慢 **2.3%** |
| **[[Arca-OSDI26]]** | KVM 作为宿主（4 / 16 / 32 GiB） | **基线虚拟化税来源** | Arca 与裸 Linux 基线对比时把自己更大的方差归因于 KVM 进出——即 Firecracker/KVM 的退出成本本身就是被对比项 |
| **[[kSTEP-OSDI26]]** / **[[iLand-OSDI26]]** / **[[UCSan-OSDI26]]** / **[[GoodKit-OSDI26]]** | QEMU 作每-worker 隔离实例 / 能力等价对照 / 编译式 concolic 谱系（SymQEMU） / KVMI 移植对照 | **参照系与保真度边界** | kSTEP 的 mock `sched_clock`/`jiffies` 与软件模拟的拓扑/capacity/频率构成保真边界（论文未做与真实硬件的对照）；iLand 指出 QEMU 在指令/库调用/syscall 三维插桩上**能力等价但不支持闭源 iOS**；GoodKit 的 LibVMI 基线是作者自行从 QEMU 移植到 Firecracker 并验证两者性能一致的 |

### 迁移与内存路径成为共同瓶颈源（[[M3U-OSDI26]]、[[Zeng-CompactionFree-Defrag-OSDI26]]）

[[FM2-ATC26]] 对 QEMU 迁移架构的批判是双重的：**4 KiB 脏页追踪破坏 2 MiB 大页 TLB 效率（稳态降 22%）**，以及**关键路径同步拷贝全量内存（60 GiB 仍需约 6 s、降速 10%–28%）**。OSDI 2026 的两篇工作从两个正交方向继续挖同一条裂隙：

- **迁移（[[M3U-OSDI26]]）**：它把「过度加锁」定位为根因——内核 MMU 的严格锁保护是为通用语义设计的，而 post-copy 场景下（1）物理内存不需要分配/释放、(2) 页内容拷贝与 userfault handler 可以解耦。于是核心手法是**冻结映射只翻权限位**：整个迁移期间 HPT/EPT/IOPT 映射不变，用 page flagging 取代 unmap，用 HVA dirty bitmap 记录缺失，并把 HVA 切成互不相交的 **1 GB** 区域以消除锁竞争（每 8 GB 内存 1 个 worker，16 上限）。页大小抉择也与 FM2 一致地收敛到「**按 fault 类型定页大小**」：demand paging 走 4 KB（压低单次缺页延迟）、active pushing 走 2 MB（512 个 4 KB 页全到位才合并，用原子 bitmap 检查而无需持锁）。此外它把 **IOPF 当成结构问题而非性能问题**：先识别出 IOPF 主体是 descriptor fault（每页每次迁移最多缺一次，总足迹不超 **671 MB**），再在停机窗口内一次性预装设备状态，把 IOPF 从随规格线性增长降到 **0.2–3.8 次**。
- **内存布局（[[Zeng-CompactionFree-Defrag-OSDI26]]）**：它把「guest 沿用裸机固定 GPA 的抽象」定为碎片问题的根源。关键工程判断有两处与 ATC 2026 的经验相通：① 「**不要优化昂贵操作，而要消除它**」——LLFREE/CBMM 在极端碎片下分配的大页数量最少，THP 类压缩虽能凑出更多大页但压缩落在缺页路径上把收益全吃掉；② **延迟 TLB flush 的合法性论证**——被回收的 GPA 页在 guest 内已逻辑不可访问，不可能被他人访问，因此同步 flush 完全没必要，可异步延迟从而消灭锁争用。

两篇的共同方法论值得抽出：**虚拟化中间层（GPA→HPA 间接层、页表项的 Present 位）本身就是可利用的资源**。M3U 用「翻权限位而不改映射」避开 unmap，Zeng 用「重写 GPA→HPA 而不搬数据」避开压缩——两者都在「不改 guest 看到的东西」的前提下改变了物理真相。这与 ATC 2026 [[PAVE-ATC26]] 把 `EPT02` 构造权委托给 L0、[[FM2-ATC26]] 把脏页粒度提到 2 MiB 是同一思想的三个不同切面。

### 跨批次的印证、演进与冲突

- **印证（4 KiB / 同步拷贝是 QEMU 的结构性负担）**：[[FM2-ATC26]] 用 60 GiB Redis+YCSB 量化了「关键路径全量拷贝」的代价；[[M3U-OSDI26]] 在 **256 GB / 100 Gbps** 高端 VM 上把同一现象推到极限（页传输吞吐仅物理带宽的 **9.2%**，Redis 在 VM 已恢复后仍出现 >**15 s** 网络中断）。两者对根因的描述一致：**间接层与锁的过度使用**，而非带宽不足。
- **演进（从优化 EPT 合成到取消 EPT 合成）**：ATC 2026 [[PAVE-ATC26]] 的贡献是把 `EPT02` 的**懒惰构建**改成 L0/L1 协同预构建 + 跨 VM 只读共享（64 并发嵌套开销 14.66× → 2.06×）；[[Janus-OSDI26]] 则直接**不再建造中间页表**（无 SPT、无 `EPT_1→2`，只影子化 PGD 一层，仅一个 hypercall）。二者的关系是「把昂贵的合成做得更快」vs「让合成不再必要」——后者在哲学上更强，但它把成本推到了信任边界上（L0 因此看得见 L2 的物理布局），这正是 [[NestedSEV-OSDI26]] 拒绝的。
- **冲突（「嵌套虚拟化开销」不能归因给 SEV）**：[[NestedSEV-OSDI26]] 发现 KVM 上 STREAM 的 **10%–12%** 开销在**关闭 SEV 时同样存在**，因此它是 KVM 实现而非 nested SEV 的责任；同时 SEV-ES virtualization 反而快于 SEV₀ virtualization（换 VMSA 的成本低于 #VC）。这直接修正了「机密性必然带来固定百分比损耗」的直觉式归因，也提醒 ATC 2026 中以单层 SEV 数字外推嵌套代价的做法不可靠。
- **冲突（QEMU 的「保真」无法自证）**：[[kSTEP-OSDI26]] 全部实验跑在 QEMU 上、并用 mock `sched_clock`/`jiffies` 与软件模拟的拓扑/capacity/频率，论文自承没有与真实硬件的对照实验，也没有「kSTEP 上不触发但生产上触发」的反例统计。[[muUSB-OSDI26]] 则给出反例：stage-1 page fault 的 **0.14 ms** 单次代价就已超过 isochronous 传输间隔并**打断真实 USB 传输**，必须降到 **0.03 ms** 的 stage-2 才可用——说明「QEMU 内部时序」在微秒级场景下不是中性的。两篇共同指向一个 ATC 2026 未系统讨论的方法学问题：**用 QEMU 做实验的论文需要报告其保真度边界**。

## 机制维度三：流片前的软件自举后端

### 1. 目标函数换成「覆盖率」之后，模拟器成了契约（[[TritorX-MLSys26]]）

[[TritorX-MLSys26]] 的问题定义是 ATen 算子覆盖率（能在本硬件上原生执行的算子占 ATen 全集的比例），并把性能**明确排除在范围之外**。执行链是有限状态机：生成内核 → Triton MTIA linter → JIT 编译 → 测试 → 反馈，会话在「全部测试通过 / 达到 LLM 调用上限 / 上下文饱和 / 进程崩溃」四种条件下结束。被排除的算子有明确理由：MTIA 不支持复数与 FFT、随机数算子因 RNG 差异难以对拍、分布式测试设施限制而只保留 OpInfo 测试数在 **900** 以内的算子。最终算子表 **568** 个（从 **629** 个筛出），测试总数超过 **20000**，只有通过**全部**相关测试才算覆盖。

结果分两层。**真实设备**上多次运行聚合得到 **481** 个通过的 ATen 算子、占兼容 OpInfo 算子的 **84.7%**（但单次运行只有 **55.3%**，两次运行取并集到 64%，即 84.7% 是「多次运行 + 多配置 + 集成」的上界）；**QEMU 模拟器**上单次运行得到 **73.1%**。类别差异也被量了出来：Shape Manipulation 达 **96.0%**，深度学习类显著更低——形状操作是纯索引逻辑，深度学习算子涉及精确的数值与归约顺序。

### 2. 这条用法修正了本页对「保真度」的批判方向

前面记录的两条冲突是：[[kSTEP-OSDI26]] 全部实验跑在 QEMU 上却未与真实硬件对照；[[muUSB-OSDI26]] 证明 QEMU 内部时序在微秒级不中性（stage-1 page fault 的 **0.14 ms** 已超过 isochronous 间隔）。TritorX 给出的是第三种情形——模拟器与真机**并列作为两个独立验收面**，且差异被显式报告（**84.7%** 对 **73.1%**）。这不是保真度证明，但它是一个可用的方法：把模拟器上的通过率当**相对指标**（同一后端在两代硬件上的可比性），而不是绝对指标。

由此可以写出一条判据：QEMU 的用途正在分成两支——**性能相关实验必须报保真度边界**（kSTEP、muUSB 是两个反例），而**功能覆盖相关实验可以把模拟器当契约**（TritorX 的 20000+ 测试与 568 个算子的通过判据与真机同构）。前者需要时序，后者只需要语义；混淆两者的代价在本页前面那批工作里已经出现过一次。

## 关联页面

- **核心论文**：[[UniMM-ATC26]]、[[FM2-ATC26]]
- **其他相关论文**：[[Mica-ATC26]]、[[Chameleon-ATC26]]、[[Courier-ATC26]]、[[PAVE-ATC26]]
- **MLSys 2026 相关论文**：[[TritorX-MLSys26]]（QEMU 作为流片前的软件自举目标与验收面）
- **OSDI 2026 相关论文**：[[M3U-OSDI26]]、[[Zeng-CompactionFree-Defrag-OSDI26]]、[[NestedSEV-OSDI26]]、[[Janus-OSDI26]]、[[RamRyder-OSDI26]]、[[Blowfish-OSDI26]]、[[muUSB-OSDI26]]、[[Arca-OSDI26]]、[[kSTEP-OSDI26]]
- **相关实体**：[[Firecracker]]、[[Kata-Containers]]、[[Kubernetes]]、[[Linux]]
- **相关概念**：[[CXL]]、[[Snapshot-Restore]]、[[Concurrency-Bug-Detection]]、[[Formal-Verification]]、[[Memory-Tiering]]、[[Disaggregated-Memory]]、[[Confidential-Computing]]、[[Fuzzing]]
