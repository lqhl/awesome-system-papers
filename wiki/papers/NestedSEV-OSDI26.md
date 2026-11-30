---
type: paper
title: Nested SEV：在 SEV 云主机里跑受保护的 L1 与多个 L2 机密虚机
full_title: "Nested SEV: Secure and Generic SEV Support for Nested Virtualization"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-takiguchi.pdf]]"
source_md: "[[osdi26-takiguchi.md]]"
tags: [confidential-computing, amd-sev, nested-virtualization, kvm, trust-model]
updated: 2026-11-30
---

# Nested SEV：在 SEV 云主机里跑受保护的 L1 与多个 L2 机密虚机

> **原题**：Nested SEV: Secure and Generic SEV Support for Nested Virtualization

## 核心问题与洞察

云厂商用 AMD SEV 提供机密虚机：内存按 VM 独立密钥透明加解密，SEV-ES 额外加密 VM exit 时的寄存器状态，SEV-SNP 用 RMP（Reverse Map Table）保证完整性、防重放/别名/重映射，并提供 VMPL 特权层（§2.1）。但**嵌套虚拟化下的 SEV 支持几乎不存在**，而嵌套正是「虚拟云 / 私有云」的形态——虚拟云厂商在公有云的 L1 VM 里跑自己的 L1 hypervisor，再在其上开 L2 VM（§2.2）。三种现有做法各有硬伤（图 1、表 1）：

| 方案 | L1 VM 受 SEV 保护 | 支持多个 L2 | L2 能防 L1 hypervisor |
|---|---|---|---|
| **Microsoft patch** | ✗（只给 L2 加 SEV-SNP） | ✓ | — |
| **Hecate / OpenHCL** | ✓ | **✗（只能一个 L2）** | ✗（L2 与 L1 共用 SEV context，跑在更低 VMPL） |
| **Nested SEV（本文）** | ✓ | ✓ | 取决于机制 |

- Microsoft patch 的根本问题：L1 hypervisor 不受保护，L2 必须**信任 L0**——底层 L1 hypervisor 一旦被攻陷，再强的 L2 加密也保证不了 L2 正确运行。
- Hecate/OpenHCL 用 **VMPL** 实现嵌套，因此①VMPL 不支持 MMU 虚拟化，只能跑一个 L2；②L2 与 L1 共用密钥，L1 可自由读 L2 内部状态；③VMPL 被嵌套占用了，L1/L2 无法再用它做 vTPM 等用途。

论文把它拆成**两种信任模型**（图 2）与对应机制：**L0+L1 都不可信** → **SEV virtualization**，给 L2 一个与 L1 **不同的 SEV context**（不同密钥、不同 ASID），把 AMD-SP 与 RMP 对 L1 虚拟化；**L0 不可信、L1 可信** → **SEV passthrough**，L2 与 L1 **共享同一 SEV context**，L1 因此可读写 L2 的内存与寄存器状态（这正是 VM introspection 需要的），但 L0 仍被挡在外面。

**两项关键技术**：①**emulation-less multiplexing**——绝不在不可信的 L0 里「模拟」AMD-SP：L2 的 SEV context（密钥、ASID）**始终只存在于物理 AMD-SP 内**，L2 的 RMP 条目也**由物理处理器与 AMD-SP 维护**，L0 只做参数翻译（虚拟 ASID → 真实 ASID、L1 GPA → L0 HPA）后转发命令；②**SEV context decoupling**——把 SEV context 从「VM」这个对象上剥离，使其可被多个实体共享，从而让 L1 与其所有 L2 共用一个 context **而无需 VMPL**。副作用是 passthrough 连 AMD-SP 都不需要感知 L2 存在，因此天然支持非 SVM 的 L2——Xen 半虚拟化 Domain U 甚至 PVM 式纯软件 L2。

## 核心设计

### SEV virtualization 的六个虚拟化点（§4）

1. **非加密内存共享**（§4.1）：单层下只需客户机 OS 清 C-bit；嵌套下 L1 hypervisor 也必须清自己页表里的 C-bit，否则访问不到 L2 的加密内存。但 L2 是**动态**标记共享页的，L1 无从得知，于是 L1 把分配给 L2 的**所有页**的 C-bit 都清掉。代价写在明处：L0 也能访问这段共享内存，安全性须由 L2 自己做（全盘加密 / 端到端加密）。
2. **VMCB 虚拟化**（§4.2）：L1 执行 `VMRUN` 会退出到 L0，L0 用 shadow VMCB（`VMCB_02`）代表真实 VMCB；而 `VMCB_12` 在 L1 的加密内存里，L0 读不到——所以它必须保持**非加密**。这不降低安全性，因为 VMCB 本就在（不可信的）hypervisor 控制之下。
3. **NPT 虚拟化**（§4.3）：同理 `NPT_12` 必须非加密。关键工程决定是**同步式 shadow NPT 不可行**——传统做法要在 `NPT_01` 设保留位让访问触发 #VC 以便模拟指令，结果**连读都触发 #VC**，性能崩塌。因此改用**异步式**：VM exit 时只把 PTE 写保护去掉、让 L1 把 `NPT_12` 改完，允许两者短暂不一致，待 L1 更新后必然执行的 TLB flush 时机再同步并重新写保护。
4. **MMIO 虚拟化**（§4.4）：代码区必须保持加密，L1 无法解码指令，故在 `NPT_12` 对应 PTE 设保留位让 L2 触发 #VC，L2 的 #VC handler 把指令字节与 MMIO 的 L2 GPA 写进 GHCB 后 `VMGEXIT`。若 L2 只跑 SEV₀（无 #VC），改用 SVM 的 **Decode Assists**，由 L0 同步 shadow VMCB 的相应字段。
5. **RMP 虚拟化**（§4.5）：`RMPUPDATE` 只有 L0 能执行，规范建议 `VIRT_RMPUPDATE` MSR——L1 写该 MSR 触发 #VC，L0 翻译 ASID 与 GPA 后**用真实 RMP 执行 `RMPUPDATE`**（而非自己模拟 RMP）。L1 另建一份**虚拟 RMP** 供自己直接读，它只是 cache，被篡改也不影响 L2 安全。owner 从两类扩为三类：L2-owned / L1-owned / L0-owned（L1-owned 用「写 −1 到 MSR」表示）；L1 与 L2 的共享页**不算** L1-owned，因为必须两边可访问。
6. **AMD-SP 虚拟化**（§4.6）：虚拟 AMD-SP 只做转发与参数翻译，`SNP_GCTX_CREATE`/`SNP_ACTIVATE`/`SNP_LAUNCH_UPDATE` 全部落到物理 AMD-SP；guest context page 由内存加密与 RMP 双重保护，L0/L1 都读不到；命令缓冲必须非加密才能双边访问，因此 L0 可篡改——用远程证明等按命令定制的手段检测。

此外**VMSA 直接切换**（§4.7）很巧妙：L1 的寄存器状态与 host save area 都加密，L0 无法保存/恢复；但 `VMGEXIT` 引发的退出会由处理器**隐式**把 L1 状态存进 L1 的 VMSA，所以 L0 只需执行 `VMRUN` 加载 L2 的 VMSA，回来时再 `VMRUN` 加载 L1 的 VMSA——不需要显式保存。进一步优化是 L1 直接配好 GHCB 后执行 `VMGEXIT`，绕开 `VMRUN` 引起的 #VC。

### SEV passthrough 独有机制（§5）

- **同一 ASID**（§5.1）：所有 L2 复用 L1 的 ASID、共用同一把密钥；因为启动 L2 **完全不经过 AMD-SP**，AMD-SP 不会给它绑唯一 ASID。
- **加密内存共享**（§5.2）：共享页**保持加密**，L0 完全看不到。红利很实际：L2 可直接用加密缓冲做 DMA（省掉 bounce buffer 拷贝），L1 可直接读 L2 的加密内存来解码 MMIO 指令，也不需设保留位触发 #VC。
- **排他 GPA 分配**（§5.3）：这里有个非平凡冲突——L1 访问 L2 内存时 RMP check 中 ASID 相同，但 RMP 登记的是 L2 GPA 而当前是 L1 GPA，check 失败；反过来若允许不同页有相同 GPA，L0 就能在 L1/L2 间换页而 check 仍通过。解法是**令每一页的 L2 GPA 恒等于其 L1 GPA**，从而 GPA 在所有 L2 之间唯一，换页必然因 GPA 不匹配而失败。工程上 L0 为 L1 VM 分配 **1 GB 大页**置于 4 GB 以上 GPA，L1 再切成连续区域给 L2；这还需**自定义固件**（基于 qboot，可在任意 GPA 执行）与 ACPI 6.4 的 **Wakeup Mailbox**（替代需要 1 MB 以下实模式的 INIT-SIPI）来启动 AP。
- **半虚拟化 L2**（§5.4）：不经 SVM 创建的 L2 处理器根本不认为它是 VM，其内存被当作 L1 内存自然加密；L1 不用 NPT，直接分配 L1 GPA（如 Xen 的 pseudo-physical address），排他分配天然成立。特权指令需代执行：L2 的 `PVALIDATE` 触发 #GP 由 L1 代为执行，改页主则走新 hypercall（L0 分不清 VM exit 来自 L1 还是 L2）。
- **VMSA 池化 + 反向 CRC**（§5.5）：SEV-ES 下 L1 拿不到 `LAUNCH_UPDATE_VMSA`，L0 只能在启动 L1 时按 L1 的 vCPU 数**预分配** VMSA；为支持任意 vCPU 数，L1 把 VMSA 池化、动态绑定到活跃 vCPU。真正难点是：SEV-ES 每次 L2 退出都对 VMSA 算校验和存入不可访问的 TMR，L1 改了 VMSA 就会失配、`VMRUN` 失败。作者发现 EPYC 对每个 VMSA 算**三个 CRC-32C**，于是用三个「只在 VM exit 时使用」的 32 位字段作调节位，用 **backward CRC**（前段 CRC32 指令 + 标准多项式，后段用非标准多项式 `x^32·P(−x)`，配合 Barrett 归约与 `PCLMULQDQ`/`VPCLMULQDQ`）把校验和补回原值。

## 关键证据

实现基于 Linux/KVM **6.11.0** + QEMU **9.1.0** 作 L0；L1 hypervisor 三种：改过的 Linux/KVM、**BitVisor**（passthrough 架构，只支持单 VM）、**Xen 4.16**（半虚拟化，无 SVM）；L2 用改过的 OVMF 或自定义固件 + Linux 6.11.0。测试机为第四代 **AMD EPYC 9334**、128 GB DDR5-4800、1.6 TB SAS SSD、10 GbE（§7）。

- **VM exit 开销**（图 8）：单层下 SEV 已使 `VMMCALL` 开销 **+41%**；SEV-ES 比 SEV 慢 **2.9×**（#VC + 寄存器状态加密）；SEV-SNP 反比 SEV-ES 快 **12%**（不做 VMSA 的 CRC）。嵌套下 SEV virtualization 比不带 SEV 的嵌套慢约 **2×**；**SEV-ES virtualization 反而快于 SEV₀ virtualization**，因为 L0 在 L1/L2 间切换只需换 VMSA。passthrough 比 virtualization 快 **0.5%–28%**。
- **内存（STREAM 1.3.4，2 GB 拷贝）**：BitVisor 与 Xen 上嵌套开销 **0.4%–3.6%**，与是否开 SEV 几乎无关；KVM 上 **10%–12%**，但**关掉 SEV 也有 10%**，说明这是 KVM 实现而非 nested SEV 的锅（§7.2）。
- **网络（iperf 3.9）**：单层下 SEV 使单流吞吐掉 **51%–53%**（大量 VM exit + 加密缓冲与 bounce buffer 间拷贝）；双流并发时 SEV 开销被掩盖，BitVisor 相对单层最多只降 **18%**、Xen Domain 0 仅 **1.0%**。KVM 提升有限（SEV-ES virtualization +12%、passthrough −2.5%）（图 10）。
- **Web 服务器（Apache + bombardier）**：小文件（45 B）时单层 SEV-SNP 已降 **35%**，嵌套开销 **31%–58%**；KVM 上 passthrough 比 virtualization 好至多 **15%**（省掉 bounce buffer）。大文件（约 100 KB）瓶颈转为带宽，BitVisor/Xen 与单层几乎相同，KVM 仍降 **6.3%–23%**（图 11）。
- **内核编译（Linux 6.1.0 默认配置）**：单层 SEV 最多 **+12%**；KVM 上带 SEV 的 L2 比单层慢 **5.8%–22%**，BitVisor 仅 **2.6%–6.8%**，Xen 高达 **34%–40%**（半虚拟化 L2 每改一个 PTE 就要 hypercall）（图 12）。
- **L2 启动**（图 13）：KVM 上 SEV₀ virtualization 比不带 SEV 的嵌套慢 **4.1×**（shadow NPT 初为空 + 不能给 L2 分配大页）；但 passthrough 只慢 **12%（SEV₀）/49%（SEV-ES）**，**SEV-SNP passthrough 甚至比单层快 1.6×**（L1 能给 L2 分配 1 GB 大页）。
- **SVSM 影响**（图 14）：除启动外几乎无影响；启动在单层降 **12%**、在 virtualization 下降 **29%**。
- 总体代价区间为**平均 0.9%–30%**（两机制 × 三 SEV 变体 × 三 L1 hypervisor）。

## 隐含假设与批判性分析

1. **「不可信 L1」的承诺被自身威胁模型打了折**：SEV virtualization 声称同防 L0 与 L1，但明确**不防控制流操纵**——不处理「L0 干脆不把 VM exit 转发给 L1」的绕过（§2.3）；理由是这与原版 SEV 威胁模型一致，并提出「L2 用只与 L1 共享的密钥加密 GHCB 与共享内存」作为潜在缓解。这意味着在最强威胁模型下 L0 仍可让 L1 hypervisor 形同虚设，L2 只能靠**应用层端到端加密**兜底（§6）。应把「让 L2 免受 L0 侵害」理解为**机密性/完整性层面**，而非可用性/正确性层面——后者被显式排除（DoS 也不在范围）。
2. **passthrough 与 L0 的合谋假设留下一个明确的洞**：§6 承认 L0 可把 L1 VM 的 NPT 直接当作 L2 的 shadow NPT 滥用，使 L2 访问**整个 L1 内存（含其它 L2 的内存）**——因为排他 GPA 分配让 GPA 相同、ASID 也相同，RMP check 会通过。作者以「需要 L0 与 L2 合谋、而 L2 不信任 L0」为由排除出威胁模型。这个论证自洽，但它同时说明 passthrough 的安全边界**完全取决于 L2 是否真不与 L0 串通**；当 L2 里跑第三方租户代码时，「不合谋」需要额外机制（作者提议的「检查 L2 页表基址并写保护监控」并未实现与评估）。
3. **性能结论高度依赖 L1 hypervisor 形态，缺少统一定价**：同一负载在 BitVisor 上开销 0.4%–6.8%、在 Xen 上 34%–40%（编译）、在 KVM 上 10%–22%。这既反映实现差异（PCI passthrough、大页、PTE 修改是否走 hypercall），也反映基线不统一——BitVisor **只支持单 VM**，恰恰无法展示本文最重要的「多 L2」能力；Xen 的 PV L2 本就付着 hypercall 税。读者很难推出「在 KVM 上跑 8 个 L2 要付多少代价」：论文除了 VMSA 池化的机制描述外，**没有 L2 数量的扩展性实验**，这是评估核心卖点时最缺的一块。
4. **几个「反直觉好结果」缺乏归因拆解**：SEV-ES virtualization 快于 SEV₀ virtualization、SEV-SNP passthrough 启动比单层快 1.6×、SEV-SNP 网络优于 SEV-ES——解释（换 VMSA 更便宜、1 GB 大页、VM exit 更便宜、实现不成熟）都合理但没有隔离变量。尤其「SNP 快于 ES」部分被归因于「SEV-ES virtualization 用了自研内存管理器而 SNP 用了 KVM 标准 `guest_memfd`」（§7.3），等于承认两组实验实现路径不同，横向比较不完全公平。
5. **VMSA 反向 CRC 依赖未公开的硬件行为，脆弱性很高**：为让 `VMRUN` 不被校验和挡住，作者必须**逆向**出「EPYC 对每个 VMSA 算三个 CRC-32C」并找到三个空闲字段吸收调节量（§5.5，图 7）。这极度依赖具体微架构与固件版本：AMD 一旦改变算法或字段语义（或在其它型号上启用相关特性），机制就会以**启动直接失败**的方式崩掉。论文只在 EPYC 9334 上验证，没有跨代际/跨型号兼容性数据，也未讨论这种依赖能否被上游接受。
6. **动机（虚拟云要弹性）与评估范围（无迁移/快照实测）之间的缝隙**：§1 的动机是虚拟云厂商在不可信公有云上保护基础设施，而虚拟云最需要的是**多租户 + 迁移 + 快照**；论文覆盖了 RMP/nested 页表与回收相关路径，却**没有给出 L2 热迁移或快照的任何实测**，同时明确排除侧信道——而共享 L1 密钥的 passthrough 恰恰让同一 L1 下的多个 L2 之间出现新的侧信道面（论文只声明 L1 可信，未讨论 L2 之间的隔离）。对照同批 [[Janus-OSDI26]]，后者至少把迁移脏页跟踪机制与微基准代价讲清楚了。

## 关联脉络

- **机密计算与嵌套虚拟化谱系**：SEV₀ → SEV-ES（#VC + GHCB + VMSA）→ SEV-SNP（RMP + PVALIDATE + VMPL）；嵌套侧 Turtles（OSDI'10）→ PVM（软件 switcher）→ Hecate / OpenHCL（用 VMPL 做嵌套，单 L2）→ Microsoft patch（仅 L2 加 SNP）→ **Nested SEV（两机制 × 三变体 × 三 L1 hypervisor）**。本文的位置是「**不用 VMPL** 就让 L1 也进入 SEV 保护范围，并支持多个 L2」。
- **与同批 [[Janus-OSDI26]] 的对照最值得读**：两者都在分「L0/L1/L2 三层职责怎么切」，但目标相反——Janus 追求**性能**（CPU 世界切换留在 L1、内存翻译交给 L0，代价是 L0 看得见 L2 的物理布局），Nested SEV 追求**机密性**（L0 绝不能看见 L2 的密钥与状态，代价是大量参数翻译与不可用的优化）。并排看可以清楚看到「**信息可见性**」就是嵌套虚拟化的基本货币。Janus 的 GPA 分离（为 PML 脏页跟踪）与 Nested SEV 的排他 GPA 分配（为 RMP check 通过）是两个惊人相似的手法，服务于完全不同的目的。
- **概念关联**：[[Confidential-Computing]]（威胁模型与 TEE 共性局限）、[[Kata-Containers]]（机密容器是 SEV L2 的典型负载）、[[Firecracker]]（另一条轻量隔离路线，常与机密虚机并列选择）、[[QEMU]]（L0/L1 的设备模型）、Xen 所代表的半虚拟化传统（本文用它证明 passthrough 对非 SVM 的 L2 也成立）。
- **可迁移的方法学**：「不在不可信层里模拟可信硬件」这一原则（emulation-less multiplexing）值得推广到其它 TEE 嵌套设计：把敏感状态留在硬件里、只让不可信层做**参数翻译**，远比让它「模拟一个安全组件」稳健。同批 [[Osprey-OSDI26]]、[[Acumen-OSDI26]] 也在处理类似的「如何在不可信基础设施上保留可信语义」。
