---
type: entity
title: QEMU
kind: system
aliases: ["QEMU", "KVM"]
tags: [virtualization, hypervisor, binary-translation, live-vm-migration, cxl, memory-model]
updated: 2026-11-30
---

# QEMU

**QEMU** 是开源全系统与用户态机器仿真器及虚拟机监控器（VMM），既通过动态二进制翻译（TCG）实现跨指令集（如 x86、ARMv8、RISC-V）的全系统与用户态指令模拟，又常与 **Linux KVM** 协同构成硬件辅助虚拟化（含设备仿真、内存管理、实时迁移与嵌套虚拟化）的事实标准底座。在当前 Wiki 收录的 ATC 2026 论文中，QEMU/KVM 既是跨架构内存序桥接与 CXL 实时虚拟机迁移的核心扩展及对比基准（[[UniMM-ATC26]]、[[FM2-ATC26]]），也广泛支撑了机密计算、内存超售、嵌套 I/O 与快速快照恢复等系统原型研究。

---

## 核心角色与机制维度

1. **跨 ISA 动态二进制翻译（DBT）的内存一致性桥接**：QEMU 原生 TCG 在弱内存模型宿主机（ARMv8、RISC-V）上模拟强内存模型客体（如 x86-TSO）时，依赖保守的粗粒度栅栏插入策略。
2. **基于 KVM 的虚拟机内存管理与实时迁移**：QEMU 协同内核 KVM 负责客户机页表脏页追踪（`QEMU-Hybrid`、`QEMU-Postcopy` 等）与内存搬运控制面，在 [[CXL]] 内存池化与大页（2 MiB）场景下暴露出追踪粒度与关键路径传输瓶颈。
3. **设备仿真、机密虚拟化与嵌套虚拟化底座**：QEMU 的 `ivshmem`、VFIO 设备直通接口以及嵌套 KVM 的 `EPT02` 路径，亦是多项虚拟化安全与 I/O 优化工作的切入点。

---

## ATC 2026 论文中的扩展、批判与基准对比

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

### 3. 其他 ATC 2026 论文中的虚拟化底座角色

除上述两项直接改造并深入剖析 QEMU/KVM 核心机制的工作外，多篇 ATC 2026 论文也基于 QEMU/KVM 构建系统原型或开展评估：

- **机密计算共享通道（[[Mica-ATC26]]）**：基于 OpenCCA 与 QEMU（`cca/2025-06-12` 及 9.2.4 功能原型）实现跨 Realm 策略隔离，为 QEMU `ivshmem` 设备新增 `protected` 标志（+219 LoC）并在宿主机 KVM 引入 `KVM_MEMORY_ATTRIBUTE_PRIVATE_SHARED`，同时指出当前 QEMU CCA 模拟存在 **3 GB** 宿主内存上限的评估边界。
- **内存超售与嵌套虚拟化（[[Chameleon-ATC26]]、[[Courier-ATC26]]、[[PAVE-ATC26]]）**：[[Chameleon-ATC26]] 基于 QEMU v8.2 与 Linux v6.18 验证面向 RDMA 分离式内存的 mTHP 暂存页回收机制；[[Courier-ATC26]] 在 $L_1$ 客体中通过 QEMU 与 VFIO `ioctl` 分配 shadow vring，并在数据面 kick 路径上绕过用户态 QEMU VMM；[[PAVE-ATC26]] 则针对嵌套 KVM（Linux 5.16）中的 `EPT02` 懒惰构建瓶颈，通过 L0 预构建与跨 MicroVM 只读 EPT 共享将 64 并发嵌套快照恢复加速 **7.11×**。

---

## 关联页面

- **核心论文**：[[UniMM-ATC26]]、[[FM2-ATC26]]
- **其他相关论文**：[[Mica-ATC26]]、[[Chameleon-ATC26]]、[[Courier-ATC26]]、[[PAVE-ATC26]]
- **相关概念**：[[CXL]]、[[Snapshot-Restore]]、[[Concurrency-Bug-Detection]]、[[Formal-Verification]]、[[Memory-Tiering]]、[[Disaggregated-Memory]]、[[Confidential-Computing]]
