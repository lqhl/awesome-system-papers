---
type: paper
title: Janus：为安全容器重构嵌套虚拟化，CPU 在 L1 切换、内存由 L0 托管
full_title: "Janus: Cross-World, Cooperative Nested Virtualization for Secure Containers"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-lai.pdf]]"
source_md: "[[osdi26-lai.md]]"
tags: [nested-virtualization, secure-containers, kata-containers, ept, vmfunc]
updated: 2026-11-30
---

# Janus：为安全容器重构嵌套虚拟化，CPU 在 L1 切换、内存由 L0 托管

> **原题**：Janus: Cross-World, Cooperative Nested Virtualization for Secure Containers

## 核心问题与洞察

安全容器（[[Kata-Containers]]）把每个容器放进一个微虚机以获得硬件级隔离，这在裸金属上几乎无损失；但云的现实是**实例本身就是 VM**——裸金属启动慢、扩缩容不灵活，平台被迫静态超配资源池（§1）。于是安全容器只能跑在云 VM 里，形成「L0 宿主 → L1 云 VM → L2 嵌套客户机」的嵌套虚拟化。经验数据是：CPU 密集型负载几乎无衰减，而**内存密集型负载可退化达两个数量级**（§1）。

根因是**三层页表要塞进硬件两层翻译**：L0 的 HPT、L1 的 `GPT_L1`、L2 的 `GPT_L2` 必须组合成 CR3 指的一级表 + EPTP 指的二级表。现有两条路线都在**同一个 hypervisor 里同时管 CPU 虚拟化和三级页表**，因而必然产生跨世界同步（图 1、图 4）：

| 路线 | 一级翻译 | 二级翻译 | 代价 |
|---|---|---|---|
| **L1 主导（PVM-on-EPT，`SPT-on-EPT`）** | L1 维护的影子页表 SPT 合并两级 guest 页表 | `EPT_0→1` | `GPT_L2` 必须置只读，每次改动都要 L1 介入 + 写保护异常；SPT 是**进程粒度**，多进程负载要维护 n 份 SPT，锁竞争随进程数放大 |
| **L0 主导（KVM，`EPT-on-EPT`）** | L2 自己的 `GPT_L2`（可写，故障本地处理） | L1 建 `EPT_1→2`、L0 建 `EPT_0→2` | 每次缺映射要 L0→L1→L2 **三次世界切换**（EPT 故障注入、写模拟、同步修复），且 `EPT_1→2` 与 `EPT_0→2` 之间要持续同步 |
| **近似方案** | CKI 用 PKS 限制 L2 访问、`GPT_L2` 直接映到 `GPA_L1`；HyperTurtle 让 L1 注册的 eBPF 程序直接改 L0 里的 `EPT_1→2` | — | 都依赖刚性内存分配假设（预分配/连续段），难以在动态云原生环境满足 |

论文的关键测量（图 5）揭示两条路线**各自只赢一半**：访问**从未触碰的 inactive 物理内存**时，`EPT-on-EPT` 因要构造 `EPT_0→2` 而退出频繁，耗时接近 PVM-on-EPT 的 **2 倍**；访问**已建好映射的 active 内存**时，`EPT-on-EPT` 反而更快，因为 PVM-on-EPT 每轮 `mmap/munmap` 都要重新同步 `GPT_L2` 与 SPT。真实应用恰恰是**混合访问模式**，所以两种设计都只能算半成品。

**核心洞察**：把职责按「谁最擅长」重新切分——**CPU 世界切换全部留在 L1**（软件 switcher，靠近 L2、不惊动 L0），**内存翻译全部交给 L0**（唯一同时看得见 GPA 与 HPA 的层）。这样 L0 从 CPU 事件的关键路径上消失，同时彻底取消 L1 里的中间页表（无论是 SPT 还是 `EPT_1→2`）。这不是折中，而是让两个世界**协作**：L1 负责语义与状态，L0 负责唯一它独占的信息。

## 核心设计

### 1. 世界切换：switcher + VMFUNC 的 EPTP 切换（§4.2，算法 1）

沿用 PVM 的 switcher 思路（L2 的内核与用户态都放在 non-root 的 ring 3，switcher 自身在 non-root ring 0，同一虚拟地址同时映射进 L2 用户、L2 内核与 L1），但 JANUS 的 switcher 面对一个新问题：因为一级翻译就是 `GPT_L2` 本身，切换世界时必须同时换 **CR3（`GPT_L1` ↔ `GPT_L2`）与 EPTP（`EPT_0→1` ↔ `EPT_0→2`）**。前者一条 `mov cr3` 即可，后者靠 **VMFUNC(function 0)** 在 non-root 内完成 EPTP 切换，**完全不 trap 到 L0**。

关键在于 VMFUNC 是**非特权指令**——恶意 L2 可以切到宿主预置 EPTP 列表里的任意项。JANUS 的防护很干净：把每个 L2 执行上下文与其专属 EPT 绑定，做法是让该 L2 的 shadow root **只在其对应 EPT 中可见**；一旦 L2 用 VMFUNC 切到别的 EPT，一级翻译所需的 shadow root 立刻不可达，触发故障 trap 到 L1，即可判定违规并终止 L2（§3.2、§4.2）。

### 2. shadow root：只影子化 PGD 一层（§4.2，图 7）

switcher 必须驻留在页表里、且地址在三个世界中一致，这就给了恶意 L2 改写页表以覆盖 switcher 的机会。JANUS 不采用「整表只读」（那会退化成完全影子分页，违背让 L2 自管地址空间的初衷），而是**只拦截顶层**：维护一个与真实 `GPT_L2` 对应的 shadow PGD 作为权威根，其相关条目在 `EPT_0→2` 中被预映射为只读。L2 改 PGD 时必须发 hypercall 让 L1 校验并同步到 shadow root 才生效；L1 允许改非关键区域，但**严格禁止 L2 修改覆盖 switcher 所在 PUD 的那个 PGD 项**。PUD/PMD/PTE 层的改动则完全由 L2 自行完成，L1 不介入——因此常见路径零开销（PGD 级更新在 L2 里本就低频）。

`EPT_0→2` 初始只含 shadow-root 映射，switcher 映射按需建立：首次访问触发 EPT 故障，L0 切回 `EPT_0→1` 完成退出、安装 switcher 条目，这是每个 `EPT_0→2` 一次的**一次性**开销。

### 3. 内存虚拟化：可写的 `GPT_L2` + L0 托管的 `EPT_0→2`（§4.3）

- **GPA 分离（GPA disaggregation）**：暴露给 L2 的 GPA 布局被切成两块——只读的 shadow-root/switcher 页，与常规可写范围。`EPT_0→1` 与 `EPT_0→2` 把 shadow-root/switcher 映射在**相同的 GPA 位置**，从而 switcher 的代码地址在两个世界一致；这些条目只读，仅 IRET 帧里必需的部分可写。
- **V-bit 校验**：每个映射 L2 页的 `GPT_L2` 条目带一个由半虚拟化 L2 内核设置的软件位 V-bit；L1 在处理翻译故障、接受映射请求时检查该位，从而区分「L2 真的建了这一项」与「某段任意内存内容被当成页表项」。
- **GPT 故障本地处理**：缺 `GPT_L2` 条目时，switcher 的 #PF 处理器把故障**直接注入 L2 内核**（保存上下文含 CR2 → `SWAPGS`+`MOV CR3` 切到 L2 内核 → IRET），L2 自己修页表，全程不退出到 L1。唯一例外是改 PGD，此时发 hypercall 同步 shadow root。
- **EPT 故障用 #VE 处理**：Intel 的 Virtualization Exception（向量 20）可把指定范围内的 EPT violation **直接投递给 guest 内的处理器**。于是 `EPT_0→2` 缺项时不必先 VM exit 到 L0 再注入：L1 收到 #VE → 读 `#VE Information Area` 拿到故障 GPA/访问类型/起因 → 走一遍 `GPT_L2` 解析出对应的 `GPA_L1` → 发**一条** `KVM_HC_JANUS_OPS`（`JANUS_MAP`）hypercall 给 L0 → L0 找到 HPA 并填 `EPT_0→2`。整条链只需要「一次退出到 L1 + 一次退出到 L0」，而 KVM 的 `EPT-on-EPT` 需要三次世界切换。整个机制只新增**一个** hypercall（表 2），语义远比 KVM 的嵌套逻辑简单；`JANUS_CREATE` 需要限制实例数量，所有映射请求都要做边界/长度校验与陈旧映射清除。

### 4. 与既有内存管理的接续（§4.4）

- **回收**：L0 侧给每个 `EPT_0→2` 条目配一份以 `GPA_L1` 为键的 **rmap**，宿主回收时可反查并失效所有相关条目；L1 侧 `invalidate_range` 转为 `JANUS_UNMAP` hypercall 委派给 L0，同时用 `set_pfn_access` / `set_pfn_dirty` 维护本地页属性。
- **热迁移**：这是设计最漂亮的一处「副作用红利」。KVM 下 PML（Page Modification Logging）只记录 GPA、不记录是哪个 EPT 上下文产生的写，`EPT_0→1` 与 `EPT_0→2` 的写混在同一个 buffer 里，所以只能对 `EPT_0→2` 做写保护式软件脏页跟踪。JANUS 因为 **GPA 分离**，L2 的 GPA 落在专属不重叠区间，L0 只需判断 PML 条目是否落在这个区间，再用 rmap 把 `GPA_L2` 翻成 `GPA_L1` 并置脏——**硬件 PML 直接可用，无需写保护**（图 10）。

## 关键证据

实现：宿主 KVM **1662 行**改动、PVM guest hypervisor **3702 行**、PVM 嵌套客户机内核 **264 行**。测试床为 L0 宿主上的 L1 VM：Intel Xeon Platinum 8475B（192 物理核、384 GB），L0/L1/L2 **全层统一 Linux 5.10.134**；L0 与 L1 都开 `tdp_mmu=y`（缓解全局 MMU 锁争用），L1 开 VMCS Shadowing，L1 内开 THP。三个基线：Kata-KVM（硬件辅助嵌套）、Kata-PVM（软件嵌套）、Kata-JANUS（§5）。

- **世界切换**（表 3，100 万次 hypercall 取均值）：Kata-KVM 约 **16,002 cycles**（L0 KVM 要在 `VMCS_0→2` 与 `VMCS_1→2` 之间做昂贵同步），Kata-PVM **2,681 cycles**，Kata-JANUS **2,700 cycles**——额外的 VMFUNC 操作几乎零成本。
- **内存密集型应用**（图 11，8 核 vCPU）：多进程负载（ebizzy、UnixBench execl/shell、Kbuild）上 Kata-JANUS 相对 Kata-PVM 平均 **+339.7%**、相对 Kata-KVM **+51.8%**；多线程负载（SPECjbb、Dedup、In-Memory/Graph Analytics）上相对 Kata-PVM 平均 **+37%**、相对 Kata-KVM **+13.3%**。Dedup 是唯一让 PVM 吃亏的例外（频繁改 `GPT_L2` 触发大量 SPT 同步退出）。
- **in-memory KV**（图 13）：Redis 吞吐相对 Kata-PVM **+9.7%**、相对 Kata-KVM **+45.1%**；Memcached **+4.4%** / **+48.2%**。即使在 0–8 个恶意共置 guest 持续压测新 hypercall 的情况下，性能影响可忽略。
- **脏页跟踪**（表 5）：开启后 Kata-KVM 的内存修改开销平均上升 **175.5%**（所有 `EPT_1→2` 条目被写保护，每次写都退出到 L0），JANUS 靠 PML 几乎无变化。
- **生产部署**：已在某头部云厂商 PaaS 上支撑 Flink 流/批处理。对比 RunC：PVM 使 17 条 Flink 查询的总耗时上升约 **30%（C++）/20%（Java）**，而基于 JANUS 的安全容器**额外开销 <5%**。论文摘要给出的整体数字是相对 PVM 平均 **144%**、相对 KVM 嵌套 **28.6%** 的提升，最高达 **3×/6×**。

## 隐含假设与批判性分析

1. **强绑定 Intel 的三个特性，等于把可移植性押在单一厂商的指令集演进上**：VMFUNC（EPTP switching）、#VE、PML 缺一不可，而这三者在 AMD（SVM/NPT 体系）上没有一一对应的等价物（AMD 的 VMCB Clean Bits、`AVIC`、`virt_exception` 语义与 Intel 不同）。论文通篇以「现代 Intel CPU」为前提，**没有给出 AMD 或 Arm 上的可行性与代价分析**。对一个被云厂商生产采用的系统，这意味着要么锁死硬件采购，要么维护两套后端。作者在 §6 提到未来用 HLAT（Hypervisor-managed Linear Address Translation）替代 shadow root，这仍是 Intel 路线。
2. **只影子化一层的 shadow root 把安全论证压在一个「PGD 项不可变」的不变式上**：JANUS 的正确性依赖「覆盖 switcher 的 PGD 项永不被 L2 改写」。但 `V-bit` 是**软件定义的位**，其可信性来自半虚拟化的 L2 内核配合——如果攻击面是 L2 用户态通过内核漏洞获得任意写，那么它可以写出带 V-bit 的伪页表项。论文的威胁模型（§3.3）只覆盖「恶意安全容器」与「恶意 guest」，并声称 L2 内核是半虚拟化的（即被认为是可信基础），这与 §1 中「容器里跑的是不可信代码 / UDF」的动机存在张力：**安全容器的价值恰恰是不信任容器内的任何东西**，包括其内核。论文没有讨论 L2 内核被攻陷后的具体逃逸路径与缓解。
3. **性能对比缺少「纯 KVM 单层」与「裸机 RunC」的完整基线**：实验室部分只与 Kata-KVM / Kata-PVM 比，生产部分才与 RunC 比（<5%）。读者因此无法判断 JANUS 相对「不用安全容器」与相对「单层 VM 里直接跑容器」的绝对代价——后者才是许多平台的现实选项。另外 8 个内存密集型应用里 JANUS 相对 KVM 的多线程优势只有 **13.3%**，与摘要的「平均 28.6%」「最高 6×」并列时容易高估普适收益；实际分布是**多进程负载收益极大、多线程负载收益温和**。
4. **混合访问模式的核心论断只由一组 stress-ng 实验支撑**：§3.1 的动机实验是「反复 mmap/访问/munmap 32 GB」，这种模式对 PVM 极为不利（每轮都改 `GPT_L2`），天然放大 JANUS 的优势。真实应用的 `mmap` 频率远低，图 11 也显示应用差异很大（Dedup 上 PVM 反而最差、Kata-KVM 次之），但**没有给出「inactive/active 内存比例」与 JANUS 收益之间的定量关系**，也没有真实作业内存轨迹的剖析。
5. **L1 的复杂度被转移而非消除**：JANUS 让 L1 不再维护中间页表，但 L1 仍需处理 #VE、解析 `GPT_L2`、发 hypercall、维护 shadow root 与 V-bit 校验。3702 行 PVM guest hypervisor 改动 + 264 行嵌套内核改动虽不算大，但这些都是**在 L1 内核里的修改**——意味着云厂商升级 L1 内核时要带着这套 patch 走，与「guest 内核可自由升级」的云 VM 卖点相冲突。论文没有讨论这套 patch 的维护成本与上游化路径。
6. **迁移与回收只做了功能正确性验证，缺长期运行证据**：PML 路径的收益用一个「内存写」微基准体现（表 5），但热迁移的实际收敛性（脏页率、总迁移时间、对业务的影响）只有图 10 的流程示意，**没有给迁移时间对比数据**。对一个声称「生产可用」的系统，缺少迁移期的端到端指标是明显空白。

## 关联脉络

- **嵌套虚拟化谱系**：Turtles（OSDI'10，宿主层模拟硬件虚拟化）→ NEVE → VMCS Shadowing（减少退出）→ PVM（软件 switcher，把世界切换搬进 L1）→ CKI（PKS 限制 L2 访问 + 连续预分配）→ HyperTurtle（eBPF hypercall 直接改 `EPT_1→2`）→ **JANUS（CPU 归 L1、内存归 L0 的职责重切）**。这条线的主旋律从「减少退出次数」演进到「**重新分配谁该看什么信息**」，JANUS 是后者的彻底版本。
- **安全容器与轻量隔离**：[[Kata-Containers]]、[[Firecracker]]（微虚机的另一条路线，靠极简设备模型而非嵌套虚拟化）、[[QEMU]]（Kata 的设备后端）。Janus 的定位很清楚：**不改变安全容器的形态，只消除「跑在云 VM 里」这层税**。与之对照，[[Mohabi-OSDI26]]（拆分并沙箱化 JS 引擎）、[[muUSB-OSDI26]]（Arm TrustZone 的 USB 驱动复用）代表「在更细粒度上买隔离」的另一类取舍。
- **同批虚拟化/内存工作**：[[NestedSEV-OSDI26]] 与 Janus 是同一问题的两个切面——后者解决嵌套下的**性能**（页表组合与跨世界同步），前者解决嵌套下的**机密性**（SEV 的嵌套支持）。两者都会碰上「L0 必须知道一些本不该知道的信息」这一结构性矛盾：Janus 让 L0 托管 `EPT_0→2`（因此 L0 看到 L2 的物理布局），NestedSEV 则要让加密状态在两层间正确传递。[[Zeng-CompactionFree-Defrag-OSDI26]]、[[M3U-OSDI26]]、[[Blowfish-OSDI26]] 处理的是单层虚拟化下的内存管理（碎片、后拷贝迁移、弹性内存），Janus 可以视作把这些问题整体推进了一层。
- **概念关联**：[[Confidential-Computing]]（安全容器的威胁模型与 TEE 路线）、[[Snapshot-Restore]]（微虚机启动与状态迁移，安全容器弹性的另一半）、[[Kubernetes]]（安全容器的编排层，Janus 的部署形态最终由它决定）。
