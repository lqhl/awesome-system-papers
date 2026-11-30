---
type: entity
title: LLVM
kind: compiler
aliases: ["LLVM", "Clang"]
tags: [compiler, llvm-ir, static-analysis, sanitizer, instrumentation, fuzzing, linker]
updated: 2026-11-30
---

# LLVM

**LLVM** 是模块化的编译器与工具链基础设施，围绕与语言、目标架构解耦的三段式中间表示（LLVM IR）构建优化 Pass 管线与多架构机器码后端；**Clang** 作为其原生 C/C++/Objective-C 前端，提供词法/语法解析、语义分析（Sema）、抽象语法树（AST）匹配接口以及面向 Sanitizer 的编译期插桩入口。

在 ATC 2026 论文集中，LLVM 既是**编译器安全分析、Sanitizer 优化与系统插桩的核心工程载体**，也是**编译器隐含假设模糊测试的直接被测目标**，并作为**超大型 C++ 软件基准**检验增量链接与冷补丁工具链的内存与构建瓶颈。

---

## 在 ATC 2026 论文中的角色总览

| 论文 | 涉及版本 / 层级 | 角色定位 | 核心设计与关键结论 |
|---|---|---|---|
| [[DeSan-ATC26]] | LLVM/Clang 18.1.8（IR Pass 插件） | Sanitizer IR 优化载体 | 以约 3.8K 行 C++ 新 Pass Manager 插件消除 ASan/UBSan/MSan 冗余 READ 切片，全集消除率中位数 **51.48%**，Juliet（7,460 例）与 108 个 CVE 保持 **100%** 可检出（§5、§7） |
| [[Paznikov-TSanOpt-ATC26]] | LLVM/Clang 19（后端优化管线末端） | TSan 静态分析与插桩载体 | 以单编译单元轻量静态分析、跨基本块支配消除与每单元摘要规避 LTO，Memcached 加速 **1.91×**、Redis **1.47×**、Chromium Blink **1.25×**（§7–§8） |
| [[DVSR-ATC26]] | LLVM 16.0.0 + SVF 3.1（前后端 + ELF） | 程序加固与后端符号化改造 | 实现全程序 IR 级 DVSA、分支值域成员检查插桩，并新增 `RandConstant` 打通指令选择到 ELF 重定位通路，端到端完整模式平均开销仅 **2.07%**（§5–§7） |
| [[Fiddle-ATC26]] | 带调试符号的 LLVM 代码库（149.2 GiB） | 超大型软件编译链接基准 | 在 8 GiB 内存笔记本上，GNU `ld` 2.44 发生 OOM、`mold` 耗时 **256.5 s**，而 `fiddle cached` 冷补丁仅需 **2.1 s**（链接耗时降 **99%**）（§3、表 1–2） |
| [[EBFuzz-ATC26]] | `libclang` + LLVM trunk / Clang 17 | 特征提取工具与被测编译器 | 借扩展内联汇编突破编译器隐含假设，在 SelectionDAG、Sema、LTO、IR verifier、SCEV、CodeGenPrepare 发现 **6** 个唯一缺陷，LLVM 整体分支覆盖率提升 **5.6** 个百分点（§3–§4） |
| [[NosRacer-ATC26]] | Clang AST 匹配器 | 源码级轻量分析与插桩前端 | 放弃重型 IR/指针分析，通过 Clang AST 筛选关键变量并插入追踪/延时钩子，扩展至 **1 亿+ 行**代码商用 NOS，确认修复 **21** 个竞争缺陷（§3.1.2、§4–§5） |

---

## 核心使用模式、扩展与工程权衡

### 1. 编译期分析抽象层级：Clang AST vs. LLVM IR Pass vs. 全程序指针分析

ATC 2026 多篇系统与安全论文展示了针对不同代码规模与分析目标时，对 LLVM 不同抽象层级的差异化选型：

- **Clang AST 源码级轻量匹配（[[NosRacer-ATC26]]）**：面对拥有 200+ 控制面组件、1 亿+ 行代码的商用端侧网络操作系统（NOS），[[NosRacer-ATC26]] 刻意避开重型 IR 跨过程分析，转而采用 **Clang AST 匹配器**在编译阶段识别被多个消息 handler 访问的关键状态变量并插入追踪与发送侧延时钩子。该选型牺牲了指针别名与跨过程数据流精度，但将单个 50 万+ LOC 组件的接入配置压至 30 分钟以内，使追踪时间开销中位数控制在 **+2.8%**（§3.1.2、§4、§5.2）。
- **单编译单元 LLVM IR Pass 与跨模块摘要（[[DeSan-ATC26]]、[[Paznikov-TSanOpt-ATC26]]）**：
  - [[DeSan-ATC26]] 基于 LLVM 18.1.8 新 Pass Manager 实现可加载插件（13 个源文件），在 Clang 完成 ASan/UBSan/MSan 插桩后通过 `opt` 分析 IR。其核心在于不仅识别检查调用，还逆向回溯并连根移除 Shadow 地址计算、Shadow 加载、比较与冷分支组成的整条纯 Sanitizer IR 切片，再执行 DCE 与 CFG 化简；在保留全部 WRITE 与 UNKNOWN 检查的前提下，SPEC CPU2006 上将 ASan/UBSan/MSan 的开销分别从 104.02%/218.70%/471.93% 降至 62.88%/128.10%/254.95%（§5、§7.2）。
  - [[Paznikov-TSanOpt-ATC26]] 基于 LLVM/Clang 19，将单线程上下文、单写多读、锁所有权、逃逸分析及前/后向支配消除置于内联、循环向量化与展开之后的优化管线末端，并通过序列化每编译单元摘要在不使用全程序 LTO 的情况下恢复跨模块精度。论文以实验反衬指出：基于 SVF 与 LTO 的重型静态分析在 MySQL 和 Firefox 上运行 **12 小时仍无法完成**，而单编译单元摘要方案仅增加数秒至 2.2 分钟构建时间即可顺利扩展至 Chromium 等大型 C++ 工程（§1、§7、§8.2）。
- **全程序 IR 分析与后端/ELF 链路贯通（[[DVSR-ATC26]]）**：[[DVSR-ATC26]] 基于 LLVM 16.0.0（配合 SVF 3.1 与 WLLVM）以 `-O0 -g` 编译并执行三趟全程序线性扫描（DVSA），构造不交的值流域（VFD）并识别语义任意值（SAV）。由于 LLVM 后端默认会将相同比特模式的整数常量合并为单一节点（混淆不同值空间的相同字面值如 `0x1`），DVSR 在后端新增专用操作数 **`RandConstant`** 贯穿指令选择至机器码发射，将常量符号化为 `__dvsr_vs<id>_o<value>`，进而驱动汇编器与静态链接器发射宽度相关的 ELF 重定位（`R_X86_64_8/16/32/64`）与自定义节（`.dvsr.vs.info`、`.dvsr.reloctable`），最终由修改后的 `glibc` 加载器在只执行内存（XoM）保护下完成启动期随机化回填（§5–§6）。

### 2. 对 LLVM 基础设施的局限批判与边界暴露

1. **Sanitizer IR 模式耦合与优化/并发边界**：
   - [[DeSan-ATC26]] 指出，静态检查消除器高度耦合 LLVM 18.1.8 下 ASan/UBSan/MSan 的运行时符号命名与内联插桩模式；此外过程内单线程 CFG 分析在多线程释放重用窗口存在理论漏报边界，且静态消除 51.02% 检查时在开源项目上 ASan 运行时开销仅降 11.55%，受冷路径分布及后端寄存器分配扰动影响显著（§7.2、§8）。
   - [[Paznikov-TSanOpt-ATC26]] 观察到在虚函数、函数指针与复杂别名密集的 Chromium Speedometer 3.0 上，单编译单元上下文不敏感的逃逸分析仅能消除 **0.8%** 的静态插桩点，呈现“静态删减上限低（12.4%）而动态调用删减高（77%–91%）”的结构剪刀差（§8.1、§8.3）。
   - [[DVSR-ATC26]] 的原型受限于 SVF 域敏感度（3 个案例需人工拆分结构体字段注解）且仅在 `-O0 -g` 下完成全量评估，高优化等级（`-O2/-O3`）下指令合并与常量折叠对 `RandConstant` 的影响尚待实测（§7.2、§10）。
2. **优化 Pass 中的隐含结构假设缺陷（[[EBFuzz-ATC26]]）**：
   - [[EBFuzz-ATC26]] 将 `libclang` AST 与带调试元数据的 LLVM IR 联合用于特征提取，再利用 GNU C 扩展内联汇编（`__asm__ [volatile] [goto]`）在源码与编译器内部表示的信任边界上构造合法但拓扑异常的控制流与数据流结构，直接击穿不可约循环、单出口循环、支配树完备性、Def-Use 链、活跃区间连续性、分支概率归一化及 TBAA 不相交性等 7 类隐含假设（§2–§3）。
   - 在 LLVM trunk 测试中，EBFuzz 揭露了涵盖 **SelectionDAG**、**Clang Sema**、**LTO**、**IR verifier**、**ScalarEvolution（SCEV）** 与 **CodeGenPrepare** 的 **6 个唯一编译期崩溃（ICE）缺陷**（例如 Clang #150384 潜伏跨越 Clang 17 至 20 及 trunk）；在 Clang 17 的 24 小时受控对比中发现 **3** 个 LLVM 唯一缺陷（§4.1–§4.2）。
   - `llvm-cov` 评测表明，EBFuzz 将 LLVM 整体分支覆盖率推升至 **59.3%**（较 Csmith 的 53.7% 高 **5.6 个百分点**，也高于 YARPGen 的 50.3%），增益主要集中在长期难以触及的后端与底层 CFG/寄存器模块：**CFI Instruction Insertion**（31.1% → 43.5%）、**Shrink Wrapping**（38.0% → 49.6%）与 **Greedy Register Allocation**（45.8% → 54.7%）（§4.3）。

### 3. 作为超大型编译链接工程的开发者痛点（[[Fiddle-ATC26]]）

[[Fiddle-ATC26]] 将开启调试符号的 LLVM（总磁盘占用 **149.2 GiB**，通过修改 `clang/lib/Lex/Preprocessor.cpp` 模拟单文件调试迭代）作为评估冷补丁技术最极端的超大型软件基准（§3）：

- **内存受限机器上的链接瓶颈**：在配备 8 GiB RAM 的旧款笔记本（Core i5-2520M）上重新链接 LLVM 时，GNU `ld` 2.44 直接内存溢出（OOM），高性能并发链接器 `mold` 2.37.1 仍需 **256.5 s**；而 `fiddle cached` 将未变符号的 `exe.patched` 缓存复用并仅重链接轻量 `.so` 补丁，使链接时间骤降至 **2.1 s**（降幅 **99%**，编译+链接总周期缩短 **96%**）。在 Core i9-13900（64 GiB）与 Core i7-6820HQ（32 GiB）上，`fiddle cached` 也将 LLVM 链接时间从 `mold` 的 **2.8 s** 和 **39.3 s** 分别压低至 **0.6 s** 和 **3.6 s**（不过首次非缓存写入 `exe.patched` 在 64 GiB 机器上耗时 **4.2 s**，略高于 `mold`）（表 1、§5.3）。
- **中间产物磁盘压力与 LTO 约束**：删除 LLVM 构建树中的 `.o`、`.a`、`.dwo` 与 `.rlib` 中间目标文件后可节省 **14.9%** 磁盘空间（表 2）；但与 [[Paznikov-TSanOpt-ATC26]] 类似，Fiddle 依赖编译单元局部性，因此明确拒绝处理启用 **LTO** 的目标文件（§5.2）。

---

## 关联脉络

- **ATC 2026 相关论文**：[[DeSan-ATC26]]、[[Paznikov-TSanOpt-ATC26]]、[[DVSR-ATC26]]、[[Fiddle-ATC26]]、[[EBFuzz-ATC26]]、[[NosRacer-ATC26]]
- **核心技术概念**：[[LLVM-IR-Optimization]]、[[Sanitizer-Check-Elimination]]、[[Compiler-Instrumentation]]、[[Compiler-Testing]]、[[Cold-Patching]]、[[Static-Program-Analysis]]
- **相关系统与工具**：[[GCC]]、[[AddressSanitizer]]、[[ThreadSanitizer]]、[[UndefinedBehaviorSanitizer]]、[[MemorySanitizer]]、[[SVF]]、[[mold]]、[[GNU-ld]]
