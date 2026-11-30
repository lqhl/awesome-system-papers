---
type: paper
title: DeSan：基于读写语义感知的冗余 Sanitizer 检查消除框架
full_title: "DESAN: READ/WRITE-Aware Redundant Sanitizer Check Elimination"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857029.pdf]]"
source_md: "[[3828523.3857029.md]]"
tags: [sanitizer, llvm-ir, static-analysis, redundant-check-elimination, memory-safety]
updated: 2026-11-29
---

# DeSan：基于读写语义感知的冗余 Sanitizer 检查消除框架

> **原题**：DESAN: READ/WRITE-Aware Redundant Sanitizer Check Elimination

## 核心问题与洞察

编译期插桩的 Sanitizer（如 ASan、UBSan、MSan）是发现缓冲区溢出、Use-After-Free、未初始化内存读取及未定义行为的主力工具，但其运行时开销极为高昂：ASan 通常带来约 2× 性能下降，UBSan 开销显著，MSan 更是可达 3–5× 减速（§1–§2）。这限制了 Sanitizer 在持续集成（CI）、大规模 fuzzing 及类生产环境测试中的常态化部署。开销主要源于两方面（§2）：
1. **单次检查是一整条 IR 切片而非单纯的函数调用**：以 ASan 为例（图 1），每次访存前不仅有冷路径的 `__asan_report_load8` 报错调用，热路径上还包含地址计算、Shadow Memory 映射、Shadow 字节加载、比较与条件分支。若仅禁用报错调用而保留辅助指令，绝大部分热路径开销仍会残留。
2. **局部保守插桩造成大量路径冗余**：编译器在每个访存点局部插桩，导致同一控制流路径或相邻分支上对同一对象的同一属性被反复校验（§3，图 2 仅一个树节点更新片段即插入 15 个 READ 检查与 6 个 WRITE 检查）。

现有的冗余检查消减方案各有明显短板（§1，§7.3，§9）：
- **Profile 驱动的动态方案**（如 ASAP、SanRazor）高度依赖代表性测试负载；不仅许多开源项目缺乏完备测试集，而且在已观测路径上检查结果一致，并不能证明在未覆盖路径上属性等价。
- **静态去臃肿方案**（如 ASAN−−）会同时激进移除 READ 与 WRITE 检查，缺乏对读写风险的保守边界控制。

**核心洞察**：DeSan 将**消除策略的资格边界（READ/WRITE 分类）**与**判定冗余的语义条件（属性覆盖与失效分析）**严格解耦（§1–§2，§5）：
- **保守策略边界**：默认保留全部 WRITE 检查（确保每次写操作仍受校验）和语义无法解析的 UNKNOWN 检查，仅将 READ 检查纳入可消除候选集。
- **精确冗余条件**：READ/WRITE 分类只决定“是否有资格被移除”，并不代表属性等价；一个 READ 检查可被安全移除，当且仅当到达它的**每一条**控制流路径上均已有先前检查验证了**相同对象/值上的相同 Sanitizer 属性及参数**，且中间不存在指针重赋值、别名写、对象生命周期变化（如 `free`）等使该属性失效的事件。此外，一旦判定某检查冗余，必须将其关联的**纯 Sanitizer IR 切片**（Shadow 计算、加载、比较、分支与孤立报错块）连根拔除，才能真正释放热路径性能。

## 核心设计

DeSan 以 LLVM 新 Pass Manager 插件形式实现（约 3.8K 行 C++ 代码，横跨 13 个源文件，表 2），在 Clang 完成 Sanitizer 插桩后、最终二进制生成前通过 `opt` 作用于 LLVM IR，并继续链接原生 Sanitizer 运行时，无需修改运行时库或 ABI（§5，§5.3，图 4）。其核心流水线包含四个阶段：

1. **高频可恢复 Core Checks 识别（§4，§5.1，表 1）**：
   - 由 `SanitizerCheckCollector` 扫描非声明函数中的 Sanitizer 运行时调用，聚焦于直接保护程序访存或值使用、且操作数可从 IR 稳定回溯的核心检查家族（表 1）：
     - **ASan**：`__asan_report_load*` / `__asan_load*`（直接标记为 READ）与 `__asan_report_store*` / `__asan_store*`（直接标记为 WRITE）。有意排除 `__asan_memcpy`、`__asan_memmove`、`__asan_memset` 等包装函数，因为它们兼具原始内存操作语义，超出纯检查消除范围。
     - **UBSan**：`__ubsan_handle_type_mismatch_v1`、`__ubsan_handle_pointer_overflow`、`__ubsan_handle_out_of_bounds`、`__ubsan_handle_shift_out_of_bounds`。
     - **MSan**：`__msan_warning*`、`__msan_maybe_warning*`、`__msan_param_*`、`__msan_retval_*`、`__msan_va_arg_*`、`__msan_check_mem_is_initialized`、`__msan_test_shadow`。
   - 实验表明上述 Core Checks 已覆盖绝大多数静态插桩点（SPEC CPU2006/2017 中 ASan 占 94.05%–95.86%、UBSan 占 84.84%–87.31%、MSan 占 100.00%，图 3），其余非核心或未识别调用一律原样保留作为安全边界。

2. **被检变量回溯与每变量检查图构建（§5.1）**：
   - `CheckedVariableAnalyzer` 从核心检查锚点出发，沿 `load`、`store`、`getelementptr`、`ptrtoint`/`inttoptr`、`bitcast`、`phi`、`select` 及 Shadow 地址算术逆向追踪，恢复规范化五元组 `⟨Base, Offsets, AccessType, Sanitizer, CheckInst⟩`。
   - 对 UBSan 与 MSan，结合局部 IR 用途推断 `AccessType`：仅当被检指针明确用于 `load` 时判为 READ，用作 `store` 目标时判为 WRITE，存在歧义时保守标为 UNKNOWN（绝不移除）。
   - `CheckGraphBuilder` 按规范化变量标识分组并构建**每变量检查 CFG**；对于 ASan 报告型检查，将热路径上保护报错块的条件分支作为图节点锚点，而非冷路径上的报告调用本身（§5.1，§6）。

3. **基于前向必经分析的属性覆盖与失效判定（§5.2，算法 1，图 5）**：
   - `RedundantCheckEliminator` 在过程内可达 CFG 上执行**前向必经分析（forward must-analysis）**：
     - 入口节点 $\mathrm{IN}[B] = \emptyset$，其余节点 $\mathrm{IN}[B] = \bigcap_{P \in \mathrm{Pred}(B)} \mathrm{OUT}[P]$，非入口 $\mathrm{OUT}[B]$ 初始化为全集 $Q$ 直至不动点收敛；入口保持空集确保循环回边无法为首轮未检迭代伪造覆盖。
     - 沿执行序按 $S \leftarrow (S \setminus \mathrm{KILL}(E)) \cup \mathrm{GEN}(E)$ 更新状态，并将**受保护的原程序指令与检查本身分离处理**（例如 WRITE 检查虽可生成事实，但紧随其后的 `store` 可能立即使依赖该值或初始化状态的后续事实失效）。
     - **GEN / KILL 规则**：仅已识别的成功 READ/WRITE 检查在延续路径上产生属性事实（UNKNOWN 检查不生成事实）；指针重赋值、潜在别名写入、对象释放等生命周期变更、Shadow 元数据修改、未知副作用调用以及原子/同步操作均触发特定属性的 KILL。
   - 该模型不仅能消除线性路径（图 5a）与分支扇出路径（图 5b）上的冗余 READ，还能在控制流汇合点当所有前驱路径均已验证同一属性时消除汇合后的 READ（图 5c），同时在任一前驱缺失覆盖时保留检查（图 5d）。

4. **纯 Sanitizer IR 切片消除与 CFG 化简（§5.3）**：
   - `CheckSliceRemover` 从待删检查调用出发，逆向收集纯 Sanitizer 辅助指令切片（类型转换、Shadow 地址算术、非 `volatile`/非原子 Shadow 加载、比较与条件分支，以及报错块中的空内联汇编与 `unreachable` 终结符）。
   - 若辅指令存在非 Sanitizer 共享用途，或涉及原始 `store`、`alloca`、`atomic`、`volatile` 及未知副作用指令，则严格保留；必要时退化为仅旁路报错路径或删除安全回调调用。
   - 删除切片后循环执行死代码消除（DCE）与 CFG 简化（折叠 Sanitizer 引入的控制流菱形、合并单前驱基本块），最终交由 `clang -fsanitize=...` 重编译生成二进制。

## 关键证据

作者在 x86_64 平台（Intel Core i9-8950HK、30 GiB RAM、Ubuntu 26.04 LTS、LLVM/Clang 18.1.8）上，使用 SPEC CPU2006（19 个程序）、SPEC CPU2017（20 个程序）及 20 个开源项目（如 `curl`、`openssl`、`redis`、`imagemagick`、`zstd` 等）进行评估，剔除编译/运行失败及零检查/零消除配置后共保留 163 个有效 Sanitizer 配置（表 3：ASan 59、UBSan 59、MSan 45）（§7.1）：

- **静态检查消减与运行时开销降低（§7.2，表 4，图 6–7）**：
  - 全集 163 个配置上，Core/All 中位数达 **96.62%**，Removed/All 中位数达 **51.48%**（保留全部 WRITE 与 UNKNOWN 检查）。
  - **SPEC CPU2006**：ASan 消除 60.56% 检查，开销从 104.02% 降至 62.88%（单配置开销降幅中位数 **21.83%**）；UBSan 消除 44.34% 检查，开销从 218.70% 降至 128.10%（降幅 **44.14%**）；MSan 消除 78.72% 检查，开销从 471.93% 降至 254.95%（降幅 **43.82%**）。
  - **SPEC CPU2017**：ASan 消除 55.08% 检查，开销从 102.45% 降至 44.20%（降幅 **50.81%**）；UBSan 消除 41.07% 检查，开销从 314.42% 降至 183.90%（降幅 **48.00%**）；MSan 消除 78.38% 检查，单配置开销降幅中位数为 **34.04%**（注：因单配置比值与独立中位数聚合口径差异，表 4 中 CPU2017 MSan 的基线/DeSan 独立中位数分别为 273.33% 与 364.33%）。
  - **20 个开源项目**：ASan 消除 51.02%（开销降幅 11.55%）、UBSan 消除 42.91%（开销降幅 **54.10%**）、MSan 消除 72.52%（开销降幅 22.18%）。
- **与现有静态/动态优化基线对比（§7.3，表 5–6，图 8–9）**：
  - **对比 ASAN−−（ASan）**：在全部 3 个数据集的公共成功基准上，DeSan 在**不删除任何 WRITE 检查**的前提下，检查消除率与开销降幅均全面优于 ASAN−−——CPU2006 为 60.56% / 21.83% vs 30.45% / 9.62%，CPU2017 为 55.08% / 50.81% vs 30.95% / 13.68%，开源项目为 51.02% / 11.55% vs 25.43% / 0.27%；而 ASAN−− 被移除的检查中有 30.95%–36.49% 属于 WRITE 检查（表 5）。
  - **对比 SanRazor（UBSan，CPU2006 公共子集 N=10，表 6）**：DeSan 消除 46.34% 检查并降低 47.91% 开销（100% 为 READ）；SanRazor-L0/L1 消除 40.31% / 51.44% 检查，但开销降幅仅为 12.62% / 30.55%，低于 DeSan；激进的 SanRazor-L2 虽实现 70.65% 消除与 69.08% 开销降幅，但其禁用检查中有 63.48% 在 DeSan 语义下属于 UNKNOWN、6.91% 属于 WRITE，且依赖执行 Profile。
- **漏洞检测能力保持（§7.4，表 7–8）**：
  - **Juliet Test Suite v1.3**：原始 Sanitizer 可检出的 7,460 个用例（ASan 4,546 例涵盖 CWE-121/122/415/416；UBSan 2,148 例涵盖 CWE-190/476/369；MSan 766 例涵盖 CWE-457）在 DeSan 优化后 **100% 保持可检出**（表 7）。
  - **108 个真实世界 CVE**：涵盖堆溢出（43）、栈溢出（24）、UAF（3）、整数溢出（21）、空指针解引用（15）与未初始化内存使用（2），优化后 **108/108（100%）保持可检出**（表 8）。

## 隐含假设与批判性分析

- **线程内与过程内假设带来的并发语义边界（§8）**：DeSan 的覆盖率分析完全建立在单线程、过程内 CFG 之上，假设两次检查之间不会发生跨线程干扰。然而在多线程程序中，若线程 A 完成首次读检查后、第二次读检查前，线程 B 释放了该共享对象，线程 A 本可捕获该 UAF 的第二次 READ 检查若被消除就会漏报；即便将原子操作与同步原语局部视为 KILL 边界，也无法证明共享对象在无锁期间未被并发修改。因此，该优化对共享并发对象的语义保持缺乏形式化完备保证。
- **静态消除率与实际加速比的非线性脱钩（§7.2，§8）**：部分基准（如开源项目 ASan 检查消除了 51.02%，但开销仅降 11.55%；以及 CPU2017 MSan 独立聚合中位数表现出的长尾方差）揭示了静态检查计数并非性能瓶颈的唯一决定因素。若被消除的检查落在冷路径、程序受限于 I/O 或库函数调用，或 IR 删减改变了后端寄存器分配与指令布局，运行时收益会显著低于静态删减比例。
- **统计过滤口径与基线对比缺失**：实验聚合剔除了零检查或零消除配置（§7.1），报告的是“存在可消除冗余”条件下的中位数；同时作者坦承未能在完整漏洞语料库上对比 ASAN−− 与 SanRazor 的漏报率（§7.4），使“保留 WRITE/UNKNOWN 究竟比激进策略多守住了多少真实缺陷”尚缺少直接的量化对照。
- **编译器版本与插桩模式耦合**：识别器与逆向追踪器高度依赖 LLVM 18.1.8 下 ASan/UBSan/MSan 的运行时符号命名与内联插桩 IR 模式，跨 LLVM 大版本演进或新 Sanitizer 变体需要同步维护解析规则。

## 关联脉络

- **核心技术概念**：[[Sanitizer-Check-Elimination]]、[[LLVM-IR-Optimization]]、[[Dataflow-Analysis]]、[[Memory-Safety]]。
- **直接关联与对比系统**：本文在静态与动态 Sanitizer 优化谱系中直接对标 [[ASan--]]（静态去臃肿，同时消除 READ/WRITE）、[[SanRazor]]（Profile 引导 + 静态依赖分析）与 [[ASAP]]（基于开销预算的 Profile 裁剪），均构建于 [[LLVM]]、[[AddressSanitizer]]、[[UndefinedBehaviorSanitizer]] 与 [[MemorySanitizer]] 之上。
- **安全测试上下文**：与通过降低 [[Fuzzing]] 阶段插桩开销提升吞吐的研究脉络相辅相成，但与改变底层检测机制的系统（如硬件辅助或语言专用 Sanitizer ERASAN / RustSan）正交，可作为后端编译优化 Pass 叠加部署。
