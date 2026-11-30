---
type: paper
title: Blink：为扁平化移动负载提供可信的性能采样与插桩框架
full_title: "When Sampling Lies: Trustworthy Performance Profiling for Flat Workloads with Blink (Operational Systems)"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-devsot.pdf]]"
source_md: "[[osdi26-devsot.md]]"
tags: [profiling, pmu, sampling-skid, binary-rewriting, mobile-systems, compiler-optimization]
updated: 2026-11-30
---

# Blink：为扁平化移动负载提供可信的性能采样与插桩框架

> **原题**：When Sampling Lies: Trustworthy Performance Profiling for Flat Workloads with Blink (Operational Systems)

## 核心问题与洞察

华为 HarmonyOS 系统编译器团队的核心工作是降低 CPU 周期、动态指令数与 cache miss，1% 的收益也被视为有意义（§1）。这类评估的前提是 profiler 的归因必须精确到函数级。论文指出：以 `perf` 为代表的 PMU 采样型 profiler，在**扁平化（flat）负载**——数千个短生命周期小函数均摊执行时间、没有主导瓶颈——上产生的不只是高方差，而是**系统性错误结论**（§1、§2）。

四类失效机制（§2）：

1. **skid + shadow 联合偏置**（§2.2）：PMU 计数器溢出后中断无法精确投递到触发指令，样本被记到下游 IP；单独 skid 只引入随机噪声，但长延迟指令（如 `ldaddal` 原子加）久占 reorder buffer 头部阻塞后续指令退休，**压缩 skid 窗口**，使样本系统性偏向长延迟指令。团队为 ARMv8.1 LSE 优化（`ldaxr/stlxr` 重试循环 → 两条指令的 `ldaddal`）做校验时，`perf record` 稳定报告 librender 指令数**增加 6%（约 9000 万条）**，而 `perf stat`（非采样）报告整体**减少 1300 万条（0.4%）**。图 1 进一步显示：librender 被报 +3090 万，而未被修改的 librender_server 与 ld-musl 合计被报 −3870 万——skid 在函数返回处跨库漂移，被 `ldaddal` 的 shadow 效应"吸回"librender。工程师为此耗时数周排查 4,006 个静态原子递减点。
2. **覆盖率不足**（§2.3，图 2）：4 kHz 采样仅覆盖平均 54% 的唯一函数，即使拉到 30 kHz 也只有 62%；而 perf 自身有 CPU 占用保护（默认 25% 阈值），4 kHz→40 kHz 的设定只换来约 7× 样本量。
3. **扰动与调度畸变**（§2.3）：高频采样令本应跑在小核的线程去大核抢时间片，彻底改变系统调度行为。
4. **Cache 污染**（§2.4，图 3）：用 4 kHz 定时器中断模拟采样，单次 `read_random()` 的 L1 D-cache miss 增加 **15×–46×**；这会反过来改变被测代码的时序（如让被采样的 CPU 在原子重试竞争中更容易失败）。

关键洞察是：**在扁平负载下，问题不是"采样够不够多"，而是采样机制本身与被测对象的时间尺度不匹配**（渲染一帧仅 8.33 ms，40 kHz 下每帧只有数百样本，延迟帧与健康帧的 profile 各函数只被采到一两次，"等于在比较两个完全不同的扁平分布"，§4.3.2）。因此 Blink 转向**插桩（tracing）**：在函数入口/出口直接读 PMU 计数器，从构造上消除 skid 与 shadow，并让覆盖率由"哪些代码被插桩"决定而非采样率决定。

论文同时指出硬件替代方案的局限（§2.2）：Kirin 9000S 不支持 ARM SPE；即便有 SPE，SPE 按微操作采样而非按退休指令数采样，长指令含多微操作仍会被过采样，本案例依旧失效；Intel PEBS / AMD IBS 支持指令数采样可解决本案，但手机上不存在；LBR 只能给指令数且受缓冲深度限制。

## 核心设计

Blink 是一个编译期插桩 + 运行期自改写二进制 + 后处理聚合的框架，工作流三步（§3）：编译时在函数入口与所有出口插入插桩；运行时记录 `<tpID, PMU value>` 元组到 per-thread 缓冲；离线配对入口/出口求差并生成 per-function 汇总与 flamegraph。

### 1. 轻量 trace point（§3.1，Listing 2）
每个 trace point 内联一段手写 AArch64 汇编：只保存 `x0, x1, x8, x16, x29, x30` 六个寄存器（远少于 ABI 的完整 caller-saved 集合），把 `fn` 指针与 `tpID` 装入 `x0/x1`，经 `x16` 间接 `blr` 到 tracing 例程，返回后恢复。**第一条指令是 `nop`，是自改写的锚点**：关闭 tracing 时被改写为 `b +13` 跳过后续 13 条指令。因此关闭状态下的额外开销**只有一条跳转指令**，不需要读标志位再做条件分支。开启时改回 `nop`。

### 2. 采样模式与自节流（§3.1，Listing 3）
tracing 例程先取 TLS 指针，读 per-thread 的 `counters[fID]` 与 `buf`；当某函数在某线程的计数达到 `2N`（入口/出口成对，故为 2N）或该函数已被置 `disabled`，就用返回地址回推 `-11*4` 定位 `nop` 并**在运行中把它改写为 `b +13`**，同时复位计数。否则执行 `mrs` 读 PMU 寄存器，写入缓冲并递增计数，缓冲满则 flush。

两个身份被刻意区分：`fID` 标识函数（用于计数与调用次数），`tpID` 标识 trace point（一个函数有多个出口块；递归场景下靠 `tpID` 才能正确配对入口与出口）。

控制线程每 `T` ms 醒来遍历所有 `FData`，把 `disabled` 的函数重新置为可追踪。效果是**每线程每函数每 `T` ms 至多 N 个样本**——对稀有函数保证覆盖，对高频函数封顶开销，这是论文"低开销 + 高覆盖"兼顾的关键机制。默认 `N=30`、`T=400 ms`（§4）。

### 3. 消除残余 skid 与系统偏差（§3.2）
乱序执行可能让读计数器指令被重排，Blink 提供可选的 `ISB` 指令栅栏，仅在测动态指令数时启用。插桩自身引入的固定偏差（44 条额外指令）在后处理中手工扣除。

### 4. Tree vs Self 测量（§3.3）
入口/出口差值天然是 **tree** 语义（含所有 callee）。**self** 语义通过后处理重建活跃调用栈来扣除 callee 贡献；对未插桩的函数，需在其 `bl` 调用点前后插桩，Blink 允许开发者给出调用点排除清单以跳过极短、极高频繁的 helper。

### 5. 实现细节（§3.4）
- **上下文切换**：PMU 计数器随核心单调递增，线程切换时必须保存/恢复。Blink 复用内核 perf 子系统的寄存器保存路径，每线程在首个 trace point 处做一次 `perf_event` 系统调用。
- **不做成编译器 pass**：后续优化 pass 会重排或改写插桩代码，且插桩会阻止本该内联的函数内联，使被测二进制与未插桩版本不可比。Blink 在 **MIR 阶段**（IR 转汇编前的最后阶段，位于主要优化 pass 之后）插入占位符，降级为汇编时替换为真实指令。
- **缓冲区**：默认 10,000 条记录（每条 16 字节），约 160 KB/线程，约每 100 ms flush 一次。
- **模拟 TLS**：OpenHarmony 不支持原生 TLS，只能用 `pthread_get_specific/set_specific` 模拟，Blink 通过预留寄存器保证 `emuTLS` 每次 tracing 只调用一次。
- **PMU 寄存器选择**：perf_event 不告知用户态用了哪个计数器；在 Mate 手机上 8 个 PMU 计数器中前 5 个被内核预留，Blink 默认用 `PMEVCNTR5`，并提供脚本探测可用计数器。

## 关键证据

测试床为 Huawei Mate 60 Pro（OpenHarmony 0324，Kirin 9000S：1×2.62 GHz + 3×2.15 GHz Cortex-A710 大核、4×1.53 GHz Cortex-A510 小核、12 GB RAM），主测对象是帧渲染进程 `render_service` 与 Camera Large-Picture-View（C/LPV）用例，除特别说明外取 10 次运行均值（§2.1）。

- **正确性（§4.1）**：从 librender 中挑出 1,112 个无分支无调用的直线函数（指令数可静态精确计算），跑 C/LPV 100 次、累计约 **1.77 亿次函数调用**，仅 **568 条（<0.001%）** 测量偏离真值，其余与真值逐条完全一致 → **>99.999% 精度**。不开 ISB 时（图 4，157 个被实际调用的函数）平均误差为 **−3.12 条指令**，95% 置信区间 [−5.38, −0.86]，即轻微低估。
- **开销与扰动（§4.2，表 1）**：C/LPV 10 次运行的 jank 分布中，Blink 仅使 Jank0（按时渲染）**下降 1%**，且部分多帧延迟反而迁移为单帧延迟；作者认为后者是负载波动而非性能改善。微基准（函数调用 1000 万次）：每个 trace point 平均执行 **140.9 条指令 / 38.7 周期**。内存峰值 RSS 增量在 12 个测试上均值 **417.9 KB**、中位 1,339.6 KB、最大 5,666 KB。
- **覆盖率与稳定性（§4.3，图 2、图 5、表 3）**：Blink 覆盖 **96%** 唯一函数，perf 最高 62%（4 kHz 为 54%）。在 80 个受编译 flag 影响的 librender 关键函数上，perf 需 **50 次以上**重复才能稳定，**Blink 2 次即可稳定**；12 个测试中 8 个 perf 标准差高于 Blink，仅 B/OFN 相反。回归中 9/12 测试的 y 截距为正，与"Blink 每个 trace point 有 38.7 周期固定开销且未扣除"一致。
- **案例：LSEO 校验（§4.3.3，表 2）**：对含 26 处 LSEO 机会的 `update` 函数，perf 声称指令数 **+20%**，Blink（开 ISB）测得每次调用平均**减少 3 条指令**，与优化语义一致。
- **案例：帧卡顿定位（§4.3.2）**：把 tracing 的开关直接挂在软件 VSync 回调内，得到逐帧干净 trace；差分 flamegraph 显示 libArk 的 `execute`（JS/Java/ArkTS 运行时主入口）执行时间**增加 10%**，把问题从"渲染管线"正确重定向到应用与 libArk 团队。

## 隐含假设与批判性分析

1. **覆盖率的"96%"依赖于插桩点与优化目标的交集**：Blink 无法覆盖链接期生成的 helper 与 stub（MIR 阶段之后产生），而这类代码恰好常出现在热路径边缘。更关键的是，**无法插桩的代码在 tree 语义里会被并入 callee 之外的父函数**，也可能因 self 语义的扣除失败而污染归因。论文在 JIT 场景直接失效（§4.3.2 中 libArk 的 `execute` callee 是 JIT 产物、ABI 非标准、无法静态链接），只能停在"把问题转交给正确的团队"这一层。
2. **"1% 开销"是单一移动负载与单一进程的口径**：作者本人承认需要在最坏情况（worst-case）下证明开销落在 1–2% 以内才算 production-grade（§6），当前 Blink 只在测试/开发环境使用，且自改写机制要求 root 且解锁的手机（因此不可能用于终端用户设备）。这与 [[Nixie-OSDI26|Nixie]] 一类面向消费级 GPU 的多路复用系统目标不同：Blink 的部署前提是"可改二进制 + 有权限"。
3. **架构绑定严重**：全部插桩逻辑是手写 ARM64 汇编（Listing 2/3），移植到 x86/RISC-V 需重写与寄存器约定相关的全部代码；同时依赖 AArch64 的 `PMEVCNTR5` 与 perf_event 保存路径这一具体内核行为。硬件上若前 5 个计数器全部被占，需要用户手工探测索引，是运维上的隐性成本。
4. **N/T 节流的统计偏差**：`N=30 / T=400 ms` 的封顶意味着"每线程每函数样本数"在函数调用频率上是被截断的，**跨函数比较调用频次是不可靠的**（虽然跨函数比较平均周期/指令数仍成立）。对存在极端长尾调用分布的函数（例如每 400 ms 只调用 1 次的初始化路径），N 上限不构成问题；但对被高频调用的短函数，样本被均匀摊平后，若再叠加"每个样本 38.7 周期开销"，测周期数仍会系统性偏高——论文只扣了指令数偏差、未扣周期偏差（表 3 的正截距即为证据）。
5. **对比基线选择的偏向**：与 perf 的对比全在 ARM 手机上，缺少 PEBS/IBS 这类支持精确指令数采样的平台对照；作者也承认在支持这些特性的机器上本问题不成立。因此论文的普适结论应被限定为"**ARM Android/HarmonyOS 类扁平负载 + 无 SPE 的 SoC**"这一区间。
6. **与自动调优的耦合成本未量化**：论文强调 Blink 2 次运行即稳定、从而让 ML 驱动的编译 flag 搜索可行（§4.3.1），但没有给出端到端 autotuning 的 wall-clock 对比——从"50 次 → 2 次"到"训练加速多少"之间还隔着 flag 搜索空间与模型训练开销。

## 关联脉络

- **采样 vs 插桩的路线对立**：`perf`/PMU 采样（本文的主要批判对象）、BOLT（作者明确反驳其"采样开销低、无需重编译因而更优"的论点）、XRay（Clang/LLVM 函数入口插桩，但只测时间、自改写机制更简单、开销 20%–40%）、gprof / GProfNG / strace / ftrace。
- **移动端/生产 tracing**：Hubble（OSDI'22，Android 托管语言 JIT 方法级 tracing，always-on、更轻量，但无 PMU 事件与自改写）、[[SurfaceFlinger]] 相关的帧渲染与 VSync 机制（本文的卡顿调查背景）。
- **skid 与 shadow 的测量学修正**：BayesPerf（贝叶斯校正）、Xu et al. ICS'19 的 skid 量化、OptiWISE（采样 + 插桩混合做 CPI 分析）、Intel PEBS / AMD IBS / ARM SPE 的硬件精确采样能力对比。
- **同批次可观测性工作**：[[DiTing-OSDI26]]（云侧三合一可观测性）、[[NEMO-OSDI26]]（内存可观测性）、[[StriaTrace-OSDI26]]（在线 LLM 推理 tracing）、[[TypeCraft-OSDI26]]（数据类型 profiler），Blink 是其中唯一聚焦"**低层 PMU 计数可信度**"的一篇。
