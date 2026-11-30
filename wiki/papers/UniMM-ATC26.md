---
type: paper
title: UniMM：自动化统一内存模型描述框架
full_title: "UniMM: Enabling Automated and Unified Memory Model Description"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857014.pdf]]"
source_md: "[[3828523.3857014.md]]"
tags: [memory-model, formal-verification, binary-translation, compliance-testing]
updated: 2026-11-29
---

# UniMM：自动化统一内存模型描述框架

> **原题**：UniMM: Enabling Automated and Unified Memory Model Description

## 核心问题与洞察

不同指令集架构（ISA）采用了截然不同的共享内存一致性模型（[[Memory-Consistency-Model]]），例如 x86/SPARC 采用 Total Store Order（TSO），而 ARM 与 RISC-V 采用弱内存模型（WMM）。在跨 ISA 软件迁移（如静态/动态二进制翻译）与开放 ISA（如 [[ARMv8]]、[[RISC-V]]）硬件合规性验证中，开发者必须精确把握不同内存模型的保序差异，以在保证并发语义正确性的前提下避免过度插入内存栅栏（fence）带来的性能损耗。

现有主流方案主要依赖以 [[Herd-Cat]] 与 Alloy 为代表的公理化模型（axiomatic model），但存在两项根本痛点：
1. **构造与理解门槛极高且易错**：弱内存模型的 Cat 描述往往极其庞大复杂（例如包含虚拟内存与 TTD 操作的 ARM VMSA Cat 模型超过约 1000 行），早期 ARM Cat 模型曾被发现存在定义错误，而 LoongArch 等新兴架构甚至只能依赖自然语言描述。
2. **模型间互不兼容，无法自动化对比**：不同 ISA 的公理化规则集合与关系定义各异，导致跨模型差异比较（gap-bridging）及硬件合规性测试套件设计（如 ARM BSA 仅含 33 个手写 litmus test 且为可选项，RISC-V 虽有约 7000 个测试却缺乏覆盖率证明）长期依赖专家手工分析。此外，Nagarajan 等人的示意性表格或 ArMOR 的 MOSTs 虽采用了直观的表格形式，但仍依赖专家手工编撰，或缺乏统一的可组合框架。

**核心洞察**：编译器、动态二进制翻译（[[Dynamic-Binary-Translation]]）及硬件验证工程师在实际任务中真正关心的核心问题，是「特定访存指令对（或短序列）在全局序 `ppo` 中是否必须保序」。如果以通用并发事件集合（如 `R`、`W`、`Acquire`、`Release`、`ATO`）为语义基座，将复杂的全局序规则统一抽象为标准化的二维表格 **ModelTable**，就可以利用 `diy7`/`herd7`/`litmus7` 自动生成并执行 litmus 测试，从而直接从 Cat 模型或真实 CPU 硬件中自动化「测出」模型描述，并将跨模型对比、最小栅栏推导与硬件合规判定全部转化为可编程的集合与表格代数运算。

---

## 核心设计

UniMM 的整体架构由统一的规格表示 **ModelTable** 与 **自动化 ModelTable 生成器** 构成，并在此基础上衍生出两个典型应用组件（§3–§4，图 2）。

### 1. ModelTable 统一描述格式（§3.2，表 2、表 3）

由于绝大多数现代 ISA 均满足 Coherence（同地址访问全序，式 1）与 Atomicity（RMW 原子的读写之间无其他写插入，式 2），ModelTable 聚焦于各架构差异的核心——**全局序 `ppo`**（preserved-program-order）：

- **基本 ModelTable**：行表头为先行访存指令，列表头为后继访存指令，并显式区分**同地址（`sa`）**与**不同地址（`da`）**，规模为 $n \times 2n$（$n$ 为指令类型数）。单元格取值 `✓` 表示必须保序，`−` 表示允许乱序。
- **附加关系 ModelTable**：将 fence 指令或隐式依赖（dependency）视为附加关系（additional relation），为每种同步原语单独建立一张 ModelTable，描述将其插入一对访存之间时的保序能力（如表 3(b) 展示的 x86 `mfence` ModelTable）。
- **事件集映射与多指令组合**：每条访存指令绑定一组语义事件（如 `load` → `{R}`，`load_acquire` → `{R, Acquire}`，`RMW` → `{R, W, ATO}`）。若某指令的事件集是另一指令的超集，则自动继承其保序约束；通过将表格单元格映射为 `([E1] ∩ ...);rel;([E2] ∩ ...)` 规则，ModelTable 可直接翻译为 Cat 语言。对于涉及 3 个及以上访存的保序规则，可通过连接（join）多张 ModelTable（如 `Table1;Table2`）予以表达。
- **可裁剪性与扩展性（§3.4）**：用户态开发者可忽略仅影响内核态的 VMSA/TTD 原语；针对非多副本原子性（non-MCA，如 Power）架构，可将布尔域 `{−, ✓}` 扩展为表达保序强度的 `{−, ✓_n, ✓_m}` 并引入 A-/B-cumulativity 附加关系表。

### 2. 自动化 ModelTable 生成器（§3.3，算法 1、算法 2）

生成器基于 `herdtools7` 工具链构建（`diy7` 生成 litmus 测试，`herd7` 面向 Cat 模型执行，`litmus7` 面向真实硬件执行），通过迭代式搜索自动收敛出完整的 ModelTable 集：

1. **安全边（safe edges）的冷启动与渐进扩展（算法 1）**：手工指定安全边极易因误将弱序边当成安全边而导致测试结果失真。UniMM 初始仅将跨线程关系 `rfe`、`fre`、`coe` 及全栅栏序列 `[R/W; fullFence; R/W]` 作为安全边，验证全栅栏后填充全栅栏表。
2. **候选序列排序策略**：对所有待测访存序列 `accSeqs` 按「保序可能性升序」排列——事件数越多的序列排在越后，事件数相同则同地址（`sa`）优先于不同地址（`da`）。这样保序概率较高的复杂序列在测试时，可充分复用前面已确认的安全边来构造合法的 litmus 环。
3. **测试分析与超集推导（算法 2）**：若某候选松弛边（candidate relaxation）的全部 litmus 测试均未观测到乱序，则将该序列及其事件超集对应的单元格标记为 `✓`，同时把该边并入 `safe` 集合；所生成的全部 litmus 测试同时作为完整的测试集副产品保留下来。

### 3. 应用组件一：内存模型鸿沟弥合器（§4.1，图 3，算法 3、算法 4）

面向跨 ISA 软件迁移与二进制翻译，自动生成将强模型行为模拟到弱模型上的最小开销方案：

- **表头归一化（算法 3）**：对源/目标架构的指令事件集取并集，依据事件集合的包含关系将双方的 ModelTable 对齐为一致的行列结构。
- **差异分析与轻量级栅栏优选（算法 4）**：通过表格求差 `gapTabs = tgtTabs[basic] \ srcTabs[basic]` 找出源架构缺失的保序对。对于每个缺口，一方面检索源架构中可通过附加 `Aq/Rl` 语义替换原指令的方案；另一方面将源架构 fence ModelTable 按栅栏强度**升序**排列，优先匹配覆盖该缺口的最轻量级栅栏（例如优先选择 `dmb ld`/`dmb st` 而非 `dmb full`，优先选择 `fence r.w`/`fence w.w` 而非 `fence rw.w`），并对附加关系表寻找满足 `srcTabs[srcRel] >= tgtTabs[tgtRel]` 的映射。

### 4. 应用组件二：内存模型合规性测试器（§4.2，图 4）

面向芯片与处理器验证：首先用 UniMM 为 ISA 官方 Cat 模型生成完整 ModelTable 集及配套 litmus 测试集，借助 `litmus7` 转为 C/C++ 代码后集成至合规测试套件；在目标 CPU 或仿真器上运行并反推出硬件实测的 ModelTable 集；最后逐表判定是否满足 `CPU >= ISA`，若不合规，则通过 `ISA \ CPU` 直接定位违背规范的具体访存指令对。

---

## 关键证据

论文在 [[ARMv8]]（双路 Kunpeng 920-4826，共 96 核，2.6 GHz，192 GB 内存）和 [[RISC-V]]（LicheePi 4A，TH1520 4 核 1.85 GHz，16 GB 内存）平台上对上述两个组件与形式化等价性进行了系统验证（§5）：

| 评估维度 | 实验配置与对比基线 | 核心量化结果 |
|---|---|---|
| **ARMv8 模拟 x86（DBT）** | 将方案集成至 [[QEMU]] 8.0（基于 CrossMapping FSM），运行 PARSEC 3.0（除 `raytrace`/`x264` 外，native 输入集）；对比 QEMU 原生粗粒度方案（表 6） | 额外插入栅栏数减少最多 19.14%（`dedup`）、平均 **13.36%**；高开销 `dmb full` 平均减少 **29.37%**（转为 `dmb ld` +1.49%、`dmb st` +14.46%）；运行性能提升最多 15.61%（`vips`）、平均 **7.71%**（§5.2.3，图 5a、图 6a） |
| **RISC-V 模拟 x86（DBT）** | 同上，simlarge 输入集，对比 QEMU 原生方案 | 额外插入栅栏数减少最多 20.21%（`dedup`）、平均 **12.91%**；高开销 `fence rw.w` 平均减少 **29.81%**（转为 `fence r.w` +14.67%、`fence w.w` +14.98%）；运行性能提升最多 12.95%（`vips`）、平均 **7.04%**（§5.2.3，图 5b、图 6b） |
| **ARMv8 / RISC-V 模拟 SC** | 使用 UniMM 生成的更严格 SC 桥接方案，对比 QEMU 原生模拟 x86 方案 | ARMv8 栅栏数最多仅增 3.70%、平均性能损失 **0.58%**（最大 4.09%）；RISC-V 栅栏数最多仅增 1.55%、平均性能损失 **0.40%**（最大 2.88%）（§5.2.3） |
| **形式化等价性证明** | 使用 [[Rocq-Prover]] 验证从 ModelTable 集转换出的 Cat 描述与官方 Cat 模型对比 | 严格证明了 x86 与 RISC-V 的 ModelTable 集与对应 Cat 模型的 `ppo` 规则完全等价（§5.2.4、§5.3.2） |
| **RISC-V 硬件合规测试** | 针对 RISC-V Cat 模型自动生成约 3000 个 litmus 测试，在 LicheePi 4A（TH1520）上每项至少运行 1 亿次 | 成功导出 TH1520 的实测 ModelTable 集并确认其保序约束严格于 RISC-V 模型规范（§5.3.1） |

此外，在正确性方面（表 4–6），论文指出 QEMU 原生方案不仅会在每次访存前粗暴插入 `dmb ld`/`dmb full`（或 `fence r.r`/`fence rw.w`），且因未正确处理 RMW 指令语义而存在潜在错误，而 UniMM 的表驱动方案系统性覆盖了含 `amo`、`lr/sc`、`ldar/stlr` 在内的全量指令组合。

---

## 隐含假设与批判性分析

1. **Coherence 与 Atomicity 的先验假设**：ModelTable 明确剥离了 Coherence（式 1）与 Atomicity（式 2），仅对全局序 `ppo` 进行建模（§3.2）。这一假设在主流商用 CPU 上通常成立，但在针对尚在研发中的新处理器进行合规测试时，若硬件本身存在缓存一致性缺陷或 RMW 原子性 Bug，仅依赖 ModelTable 对比可能无法单独诊断这两类底层公理违例。
2. **Non-MCA 架构仅有概念扩展而无实测验证**：虽然 §3.4 阐述了如何将单元格扩展为 `{−, ✓_n, ✓_m}` 并引入 A-/B-cumulativity 附加关系表以支持 Power 等非多副本原子性架构，但全文实验（§5）仅验证了 x86-TSO、SC、ARMv8 与 RISC-V，non-MCA 架构下的表格爆炸规模、测试生成时间及桥接精度尚未得到实证。
3. **二进制翻译中长序列保序的保守简化**：在集成进 [[QEMU]] 时，为了降低二进制翻译中动态跟踪长指令序列的复杂度，实现层面将 3 个及以上访存构成的依赖链保守视为无序，仅精确桥接两两访存对（§5.2.2）。尽管作者说明这不影响正确性，但也放弃了利用源架构长程依赖免除部分栅栏的进一步优化空间。
4. **硬件黑盒观测的概率性边界**：合规测试器在真实芯片上依赖 `litmus7` 大规模并发采样（如每条测试 1 亿次，§5.3.1）。受限于微架构缓冲区深度与并发调度窗口，未观测到乱序在物理芯片上仅代表「在当前测试强度下未复现」，并不像在 `herd7` 符号模拟 Cat 模型时那样具有绝对的数学完备性。
5. **对 `herdtools7` 生态的耦合依赖**：自动化工作流高度依赖 `diy7` 与 `litmus7`/`herd7`（§3.3），对于 `diy7` 尚不支持的非标准自定义同步指令或特殊系统级访存（如设备内存、特殊页表操作），仍需人工扩展测试生成前端。

---

## 关联脉络

- **模型表述与对比演进**：从 [[Herd-Cat]] 等公理化语言及 Alloy 的形式化对比，到 Nagarajan 等人的教学示意表格与 ArMOR 的 MOSTs 规范表，UniMM 将表格化描述进一步推向**自动化测试生成**与**基于通用事件集的跨 ISA 表头归一化**（§6）。
- **跨 ISA 二进制翻译的并发一致性协调**：与 Risotto、Lasagne（针对 x86→ARM）、AtoMig、Hawkeyes 以及作者前作 CrossMapping 一脉相承，UniMM 解决了此前 CrossMapping 仍需人工转录内存模型规则、难以保证完备性与最小栅栏选择的瓶颈（§5.2.1、§6），并通过 [[QEMU]] 验证了消除冗余重型栅栏的收益。
- **形式化验证与硬件测试闭环**：借助 [[Rocq-Prover]] 打通了经验性表格提取与严格数学公理模型之间的等价性桥梁（§5.2.4、§5.3.2），为 [[RISC-V]] 与 [[ARMv8]] 等开放架构的 [[ISA-Compliance-Testing]] 提供了可量化覆盖率且能精确定位 Bug 指令对的自动化基座。
