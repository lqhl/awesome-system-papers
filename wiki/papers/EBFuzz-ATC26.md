---
type: paper
title: "EBFuzz：利用扩展内联汇编模糊测试编译器隐含结构假设"
full_title: "EBFuzz: Fuzzing Hidden Structural Assumptions in Compilers with Extended Inline Assembly"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857139.pdf]]"
source_md: "[[3828523.3857139.md]]"
tags: [compiler-testing, fuzzing, inline-assembly, gcc, llvm]
updated: 2026-11-29
---

# EBFuzz：利用扩展内联汇编模糊测试编译器隐含结构假设

> **原题**：EBFuzz: Fuzzing Hidden Structural Assumptions in Compilers with Extended Inline Assembly

## 核心问题与洞察

现有编译器模糊测试工具（如 Csmith、YARPGen 等随机生成器、EMI 等价变换以及 GrayC 覆盖率引导变异器、Creal 真实代码注入）主要通过常规 C/C++ 语言结构构造测试用例（§1、§6.1）。这些程序天然遵循结构化的控制流与一致的数据依赖关系，导致编译器分析与优化 Pass 中针对“合法但结构异常（legal but structurally unusual）”输入的容错与边界处理路径极少被触发，隐藏在优化 Pass 中的**隐含结构假设**长期未被充分测试（§1、§2.1）。

论文将编译器内部 IR 抽象为有向图 $G_f = (B, E_c, E_d, V)$，并归纳出 7 类常见优化 Pass 依赖的隐含结构假设（表 1、§2.4、§3.1.2）：
- **控制流假设（$E_c$）**：
  - $A_1$ 循环可约性（Reducibility）：循环必有唯一支配所有循环体基本块的 Header（SCEV、循环向量化）。
  - $A_2$ 单出口循环（Single-Exit Loop）：循环仅有一条出口边（Loop peeling、循环展开、循环向量化）。
  - $A_3$ 支配树完备性（Dominator Completeness）：除入口外每个基本块均有唯一直接支配节点 `idom(b)`（支配树计算、SSA 构建、Shrink-wrapping）。
  - $A_6$ 分支概率归一化（Branch Probability Normalization）：每个基本块所有出边分支概率之和为 1（跳转表生成、基本块重排）。
- **数据流假设（$E_d$）**：
  - $A_4$ Def-Use 链完备性：变量的每次使用均有唯一可达定值（SSA 构建、死代码消除 DCE、寄存器分配）。
  - $A_5$ 活跃区间连续性（Live Range Continuity）：若变量在两点活跃，则在两点间无重定值的所有路径上均活跃（寄存器分配、活跃区间分裂）。
  - $A_7$ 基于类型的别名不相交性（Type-Based Alias Disjointness, TBAA）：不兼容类型的指针访问不相交内存区域（别名分析、Store-to-load forwarding）。

**核心洞察**：GNU C 扩展内联汇编（`__asm__ [volatile] [goto]`）在源码与编译器内部表示之间形成了一个独特的**信任边界（trust boundary）**（§2.2、§5.4）。编译器无法完全静态分析任意汇编指令的语义，必须保守采信程序员通过 `asm goto` 标签、操作数约束（operand constraints）和破坏列表（clobber lists）显式声明的控制流转移、数据依赖与副作用，从而构造出常规 C 语法极难或无法表达、但完全合法的异常图结构（§2.2、§5.2）。例如在动机案例 GCC bug #123386（图 1）中，`asm goto` 注入了一对与已有 fallthrough 边同源同宿的退化控制流边，`-O0` 下可正常编译，但在高优化级别下触发 GCC Shrink Wrapping Pass 内部编译器错误（ICE）（§2.3）。

## 核心设计

EBFuzz（Edge-Breaking Fuzz）围绕“破边（edge-breaking）”方法论构建了两大互补的变异模式族与四阶段自动化流水线（§3、图 2）。

### 1. 两类七种扩展内联汇编注入模式（§3.2）

针对控制流边注入 $\tau_c$ 与数据流边扰动 $\tau_d$，EBFuzz 设计了 7 种模式直接击穿 $A_1$–$A_7$：

| 类别 | 注入模式 | 目标假设 | 构造手法与机理（§3.2） |
|---|---|---|---|
| 控制流 $\tau_c$ | 不可约循环构造（Irreducible loop） | $A_1, A_3$ | 在循环 Header 前放置标签，循环体内注入指向该标签的 `asm goto`，再配合普通 C `goto` 回跳，构造指向非 Header 块的回边 |
| 控制流 $\tau_c$ | 多出口循环伪造（Multi-exit loop） | $A_2$ | 在循环体内注入 `asm goto`，目标标签置于外层循环嵌套之外，形成第二条循环出口边（abnormal dispatcher） |
| 控制流 $\tau_c$ | 异构边叠加（Heterogeneous edge） | $A_3, A_6$ | `asm goto` 指向同一基本块经由 fallthrough 或普通 `goto` 已可达的标签，产生同源同宿平行边且各自独立计算分支概率导致和大于 1 |
| 数据流 $\tau_d$ | 幽灵定值注入（Phantom definition） | $A_4$ | 在 `asm goto` 上附加 `"=r"(var)` 输出约束，向同一使用点引入多条可达定值，破坏单定值假设与支配关系 |
| 数据流 $\tau_d$ | 死变量复活（Dead variable resurrection） | $A_5$ | 对已被常量折叠的值施加 `"+r"(fold_const)` 约束并紧接包含 `"x0"`, `"x3"`, `"memory"` 等 clobber 的 `asm goto`，人为撕裂连续活跃区间并强迫 spill/reload |
| 数据流 $\tau_d$ | 共享依赖伪造（Shared dependency） | $A_5$ | 使用匹配约束 `"0"` 强制活跃区间部分重叠的两个操作数共享同一物理寄存器，冲击冲突图与寄存器分配 |
| 数据流 $\tau_d$ | 基于类型的别名擦除（TBAA erasure） | $A_7$ | 通过匹配约束 `"0"` 将指针跨 `asm` 边界复制到新变量，剥离原指针类型来源（provenance），迫使 TBAA 退化为保守 may-alias |

### 2. 四阶段流水线与预算均衡调度（§3.3、图 2、算法 1）

1. **特征提取（Feature Extraction）**：对种子 C 程序同时运行 `libclang` AST 分析与带调试元数据的 LLVM IR 生成。AST 分析识别语法合法的注入锚点（循环前导块、变量声明、返回路径、函数调用、清理边界、条件分支与复合语句）；IR 分析将变量活跃状态分为寄存器绑定（register-bound）、常量折叠（constant-folded）和栈内存驻留（memory-resident）三类（§3.3）。
2. **候选生成（Candidate Generation）**：7 种策略分别作为独立策略类，依据锚点类型与变量分类匹配候选位置，并利用覆盖 x86-64、AArch64 与 RISC-V 的目标架构专属寄存器/破坏列表模板池实例化汇编模板（§3.3）。
3. **注入点选择（算法 1）**：为防止大函数独占全局注入预算 $K$，EBFuzz 先按所属函数 $f$ 划分候选行集合 $M(f)$，为每个函数分配基础配额 $\lfloor K / |M| \rfloor$（余数 $K \bmod |M|$ 分配给候选最多的函数），在各函数内随机打乱并以变异概率 $p_{\text{mut}}$ 采样；随后将选中行号按**从大到小（自底向上）**排序依次插入文本，确保上方待注入行号索引不因文本插入而错位（§3.3）。
4. **载荷注入与验证**：在标签放置时严格规避 `if`/`else` 之间、函数声明行以及 C99 `for` 循环声明内部等破坏作用域或语法的位置；生成的变体跨多优化级别编译 GCC 与 Clang（含通过 QEMU 运行交叉编译的 AArch64/RISC-V 二进制），触发缺陷后使用 C-Reduce 最小化再上报（§3.3、§4）。

## 关键证据

作者在 48 核 Intel 2.30 GHz、120 GiB RAM（Ubuntu 22.04.2 LTS）机器上针对 GCC 与 LLVM 展开全面评估（§4）：

- **真实缺陷发现（§4.1、表 2）**：在 GCC 和 LLVM trunk 版本测试中共报告 12 个缺陷，其中 **10 个为此前未知的唯一缺陷**（2 个重复），截至写作时 **9 个已被开发者确认或修复**（5 个已修复、1 个已提交修复 PR、3 个已确认、1 个待确认）。缺陷覆盖 Clang 的 6 个 Pass（SelectionDAG、Clang Sema、LTO、IR verifier、ScalarEvolution、CodeGenPrepare）和 GCC 的 4 个 Pass（Shrink Wrapping、DWARF Frame Generation、Tree Vectorization、Tree SSA Reassociation），$\tau_c$ 与 $\tau_d$ 分别贡献 6 个和 4 个。多个缺陷潜伏跨度达数个大版本（如 GCC #125477 存在于 GCC 10 至 GCC 16，Clang #150384 存在于 Clang 17 至 20 及 trunk）。
- **RQ1 基准对比（§4.2、表 3、图 3、图 4）**：在 GCC 13 与 Clang 17 上以相同种子库进行 24 小时受控对比（基于顶层 3 栈帧+断言信息以及 `git bisect` 去重），EBFuzz 发现 **9 个**唯一缺陷（GCC 6 个、LLVM 3 个），比最强基线 Creal（5 个）高出 80%，显著超过 GrayC（3 个）、YARPGen（1 个）和 Csmith（0 个）；其中 7 个为 EBFuzz 独占发现（图 3）。随时间曲线显示（图 4），GrayC 约 6 小时后趋于平稳，Creal 约 15 小时后停滞，而 EBFuzz 在前 6 小时发现 5 个、6–24 小时仍持续发现 4 个，是唯一在 15 小时后继续发现新缺陷的工具。
- **RQ2 分支覆盖率提升（§4.3、图 5）**：10 次独立 24 小时实验（`gcov` / `llvm-cov`）表明，EBFuzz 在整个编译器上取得 GCC **58.2%**、LLVM **59.3%** 的分支覆盖率，分别比 Csmith（52.3%、53.7%）高出 **5.9** 和 **5.6** 个百分点，也高于 YARPGen（49.2%、50.3%），Mann-Whitney U 检验 $p < 10^{-4}$。增益高度集中在控制流与寄存器约束处理模块：GCC 中 Shrink Wrapping 从 34.9% 升至 49.0%、DWARF Frame Generation 从 27.8% 升至 40.8%、LRA Constraints 从 38.9% 升至 51.3%、CFG Manipulation 从 42.0% 升至 53.2%；LLVM 中 CFI Instruction Insertion 从 31.1% 升至 43.5%、Shrink Wrapping 从 38.0% 升至 49.6%、Greedy Register Allocation 从 45.8% 升至 54.7%。而在传统循环优化和指令合并模块差距不足 2 个百分点。
- **RQ3 执行吞吐与编译成功率（§4.4、表 4）**：EBFuzz 每小时处理 **2,012 个**变体，高于 Csmith（1,146/h）、YARPGen（1,470/h）与 Creal（1,487/h），低于 GrayC（2,897/h，受每种子约 0.8 秒 `libclang`+IR 提取及内联汇编触发汇编器/寄存器分配影响）。编译成功率为 **87.3%**（Csmith/YARPGen 为 100%、GrayC 为 99.4%、Creal 为 91.5%），12.7% 失败源于不可满足的寄存器约束或耗尽可用寄存器的 clobber 组合，均可在 0.3 秒内由编译期报错过滤。

## 隐含假设与批判性分析

1. **当前仅捕获编译期崩溃（ICE）而非错误编译（Miscompilation）**：所有报告的 10 个唯一缺陷均为 ICE（§5.1）。原因在于 EBFuzz 直接向确定性种子程序注入非结构化 `asm` 声明，使优化 Pass 前置条件断言失败而中止，但并未构造带运行时条件保护（runtime guards）的语义等价变体，因此无法直接借助差分测试检测静默错误编译（§5.1）。
2. **人工模板与 7 类假设的完备性局限**：当前 7 种注入模式基于作者对 GCC 与 LLVM 内部 Pass 的经验分析手工设计（§5.3、§5.5.1），面对庞大的语法与寄存器约束组合空间，仍可能遗漏其他隐含结构假设；此外多策略叠加产生 12.7% 的无效寄存器约束编译失败（§4.4）。
3. **对 GNU C `asm goto` 扩展与特定生态的依赖**：方法实现绑定 GNU C 扩展内联汇编及 `libclang`/LLVM 基础设施（§3.3、§5.5.1），目前尚未验证到 MSVC、ICC 等不支持 `asm goto` 的编译器，也未在大型真实 C 代码库（除 Csmith/YARPGen 种子外）上系统评估。不过作者指出“利用声明契约与内部实现间信任边界”的思路可迁移至 Rust `asm!` 宏或直接操作 LLVM IR（§5.4）。
4. **漏洞去重近似性的威胁**：崩溃去重仅依赖顶部 3 层调用栈帧与断言字符串匹配（§4.2、§5.5.3），在理论上有将不同根因合并或将同一根因拆分的风险（作者注明在本次 GCC/LLVM 测试中经人工核查未发现误合并）。

## 关联脉络

- **核心技术概念**：[[Compiler-Testing]]、[[Fuzzing]]、[[Inline-Assembly]]、[[Control-Flow-Graph]]、[[Register-Allocation]]。
- **对比与相关工具**：[[GCC]]、[[LLVM]]、[[Csmith]]（随机 C 程序生成）、[[YARPGen]]（面向标量/循环优化的随机生成）、[[GrayC]]（覆盖率引导 C 编译器灰盒模糊测试）、[[Creal]]（真实代码片段注入）、[[IRFuzzer]] 与 [[Optimuzz]]（IR 级编译测试）。
- **工程实践背景**：Linux 内核与 glibc 中高频使用 `asm goto` 实现静态键（`jump_label.h`）、tracepoints 与 `static_cpu_has` 等底层原语（§5.2），使得针对此类异常拓扑的编译器健壮性测试具有实际系统基础设施价值。
