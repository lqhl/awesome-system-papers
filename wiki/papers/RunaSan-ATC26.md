---
type: paper
title: RunaSan：面向 Rust 的精准且上下文敏感的原生 Sanitizer 框架
full_title: "RunaSan: A Rust-Native Sanitizer for Precise and Context-Sensitive Sanitization"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857072.pdf]]"
source_md: "[[3828523.3857072.md]]"
tags: [rust, sanitizer, memory-safety, pointer-analysis, mir, tagged-pointer]
updated: 2026-11-29
---

# RunaSan：面向 Rust 的精准且上下文敏感的原生 Sanitizer 框架

> **原题**：RunaSan: A Rust-Native Sanitizer for Precise and Context-Sensitive Sanitization

## 核心问题与洞察

Rust 通过所有权、借用检查与生命周期分析在编译期保障内存安全，但工程实践中开发者仍常借助 `unsafe` 绕过编译器检查（如裸指针解引用、`transmute` 类型转换及调用 `unsafe` 标准库方法），导致诸如 UAF、缓冲区溢出与 Double-Free 等内存安全漏洞重新出现（§1，§2.1）。由于 Rust 程序的大多数代码本身内存安全，已有工作（如 RustSan 与 ERASan）尝试对 AddressSanitizer（ASan）进行裁剪，仅对受 `unsafe` 影响的内存访问保留检查（§2.4）。

然而，既有方案直接沿用源自 C/C++ 的 LLVM IR 分析与插桩基础设施，存在三项根本性局限（L1–L3，§1，§2.5，表 1）：
1. **L1 分析层的语义鸿沟（Semantic Gap）**：现有方案虽在 Rust MIR 中标记 `unsafe` 源，却在降级后的 LLVM IR 上执行指针分析与污点传播。LLVM IR 会抹除关键的 Rust 语言语义——例如在 MIR 内存模型中，普通赋值 `_1 = _2` 恒定安全而解引用 `*_1 = _2` 才可能越界，但在 LLVM IR 中二者可能表现为相同形式的指针操作；又如 Rust `enum` 的不同变体（variant）在 MIR 中互斥且独立寻址，降级为 LLVM IR 后会退化为相同偏移量的内存访问，导致本不可能共存的变体产生虚假别名（false alias），放大不安全传播集合（§2.5，§3.1）。
2. **L2 指针分析上下文不敏感（Context-Insensitive）**：为扩展到真实程序，既有方案依赖基于 SVF 的全程序上下文不敏感指针分析，导致同一函数不同调用点传入的安全与不安全对象被合并进同一个 points-to 集合，触发大面积保守插桩（§2.5，§3.2）。而在 Rust 上直接套用 $k$-callsite 上下文敏感分析同样难以扩展，因为 Rust `std` 内部调用链极深，有限的上下文深度 $k$ 会迅速耗尽在标准库内部，无法区分用户态调用者（§3.2，§4.2）。
3. **L3 缺乏运行时上下文（Lack of Runtime Context）**：静态分析无法消除那些“在控制流上既可能被安全指针到达、也可能被不安全指针到达”的访存点。纯静态方案只能保守保留 ASan 检查，使正常走安全路径的访问也支付高昂的 Shadow Memory 查询开销（§2.5，§3.3）。

**核心洞察**：RunaSan 通过“Rust MIR 原生分析 + `std` 函数摘要 + 指针标记双路径检查”同时打破上述三项瓶颈（§3，图 1）：将不安全源识别与传播分析完全保留在语义完备的 MIR 层（解决 L1）；对自包含 `std` 方法构造不安全感知摘要（unsafety-aware summarization），把有限的 $k$ 上下文预算留给用户代码（解决 L2）；在运行时利用指针第 63 位标记动态区分指针来源，以极低开销的快路径（fastpath）绕过安全指针上的冗余检查（解决 L3）。

## 核心设计

RunaSan 基于 `rustc-1.74.1-dev` 与 `LLVM 17.0.4` 实现（§6），整体工作流分为静态 MIR 不安全分析（§4）与上下文敏感运行时插桩（§5）两大部分（图 1）：

1. **增强型 Rust MIR 上下文敏感指针分析（§3.2，§4.1）**：
   - 基于 MIR 上下文敏感指针分析框架 Rupta 构建指针赋值图（PAG），采用 $k$-callsite 上下文敏感度（主配置 $k=1$）。
   - 为适应内存安全分析，RunaSan 修复了 Rupta 对两类关键 Rust 语义的缺失建模：
     - **揭示隐藏在 `Drop` 终结符后的析构调用**：MIR 将对象析构折叠为 `drop` 终结符，RunaSan 遍历被析构类型的字段、在编译器上下文中解析自定义析构函数（如 `impl Drop for UserTy`）并合成调用边，避免遗漏析构体中的 `unsafe` 操作。
     - **建模未初始化内存节点（`Uninitialized` PAG node）**：针对空容器等尚未分配有效目标的悬垂/未初始化内部指针，显式引入 `Uninitialized` 节点沿 points-to 映射传播，防止后续通过内部指针访问时因 points-to 集合为空而漏插检查。

2. **不安全感知的 `std` 摘要机制与堆分配溯源（§4.2，§4.3，图 2）**：
   - **目标选择**：仅对**自包含（self-contained）**的 `std` 方法构造摘要——即其传递被调函数不会通过 trait 对象分发回退到用户代码（例如排除会调用用户闭包的 `Iterator::map`），且摘要区域规模受控（跳过递归类型无限展开）。对安全 `std` 方法，信任其内部封装的 `unsafe` 代码会在返回前恢复不变量，从而对调用者隐藏内部 `unsafe`；对显式声明为 `unsafe` 的 `std` 方法（如 `Vec::set_len`、`slice::get_unchecked`），其摘要仍会将受影响的指针作为不安全源暴露给调用者（§3.2，§4.2）。
   - **摘要构造与替换**：首次遇到目标 `std` 方法时，提取其子 PAG，为参数与返回值插入占位符（placeholder）节点，复用相同的 Andersen 式不动点求解器计算汇总关系，并仅保留从接口节点（参数、返回值、逃逸堆对象与全局变量）可达的边（图 2）。后续所有调用点直接实例化绑定参数与返回值（即注入 $\mathrm{pts}(\text{ret}) \supseteq \mathrm{pts}(\text{arg})$ 等摘要边），无需重复遍历 `std` 深层调用链，且摘要可跨相同 `std` 版本的 crate 缓存复用。
   - **顶层堆分配点识别（§4.3）**：借助摘要提取时从接口节点可达的逃逸堆对象集合（如 `String::from` 通过返回值逃逸、`Vec::push` 通过 `&mut self` 的 `*self.innerptr` 逃逸；而 `Vec::sort` 内部临时 Timsort 缓冲区不逃逸故不记录），RunaSan 自动将底层 `Alloc::reallocate` 归因到面向用户的顶层构造器，并在摘要替换时按调用点实例化为独立的 `heap#k` 身份。

3. **不安全源识别与传播（§4.4）**：
   - 收集两类不安全源：（1）用户代码中的 `unsafe` 专属操作，包括裸指针解引用及涉及指针/引用的 `transmute`（含不安全延长引用生命周期的情况）；（2）进入 `unsafe` 声明 `std` 方法的容器内部指针。
   - 在上下文敏感 points-to 映射上求别名闭包，输出两张精准目标集：**标记点（tagging sites）**与**检查点（check sites）**。

4. **选择性内存隔离与双阶段上下文敏感运行时（§5，Listing 1）**：
   - **选择性堆/栈隔离（§5.1）**：
     - **堆**：仅受不安全分析覆盖的顶层分配构造器会在调用前后置位/复位线程局部标志；底层 `__rust_alloc` 检测该标志，仅对不安全堆对象调用 ASan 分配器（带 Redzone 与 Quarantine）并返回带标记指针，其余安全堆对象仍由默认系统分配器处理。
     - **栈**：借鉴 SafeStack，通过 LLVM Pass 重排栈布局，将不安全栈对象集中隔离至独立的 unsafe stack 区域，仅在该区域设置 Redzone，避免在每次函数进出时对安全栈对象执行中毒（poisoning）操作。
   - **MIR/LLVM 双层插桩与去标记（§5.2）**：在 MIR 显式指针创建语句（如 `Ref`、`AddressOf`）插入栈指针标记；在受波及指针的解引用处（含 `Deref` 与 `copy_nonoverlapping`）以及**已摘要 `std` 方法内部的所有指针解引用处**（因摘要截断了内部子 PAG，需保守插桩以保证健全性）插入带有符号大小操作数的检查调用，待单态化后由 LLVM Pass 内联展开（§5.2，§7）。由于标签占用非规范地址的第 63 位（未假定 ARM TBI 或 Intel LAM 硬件支持），在慢路径解引用前及跨越未分析外部代码/FFI 边界前必须插入去标记（untagging）指令以防触发硬件异常。
   - **快/慢双路径运行时检查（§5.3，Listing 1）**：运行时检查先测试指针第 63 位：若为 0（安全路径），**快路径**直接放行访问；若为 1（不安全指针），转入**慢路径**去标记并查询 ASan Shadow Memory，从而同时捕获空间越界与基于 Quarantine 的时间错误（UAF/Double-Free）。

## 关键证据

作者在配备 AMD Ryzen Threadripper 9970X（32 核 @ 5.4 GHz）、256 GB RAM、Ubuntu 24.04 LTS 的机器上围绕 RQ1–RQ4 开展评估（§6）：

- **漏洞检出能力（RQ1，§6.1，表 2）**：汇总去重 RustSan 与 ERASan 的漏洞数据集（排除原版 ASan 本身无法复现的 3 例），共构建 44 个已知 Rust 内存安全漏洞（涵盖 UAF、DF、HBO、SBO、SBU、UAS）。RunaSan 检出 **44/44（100%）**，无漏报与误报（Double-Free 通过 hook 堆释放器并在指针带标记时校验 Shadow Memory 捕获）。
- **微基准指令开销（RQ2，§6.2，图 3）**：对 1/2/4/8 字节读写各执行 100 万次隔离测试，RunaSan 快路径相对无插桩访存的开销可忽略不计；慢路径延迟仅比原生 ASan 高出 5% 以内。
- **真实基准加速比（RQ2，§6.3，图 4；§6.6）**：
  - 在来自 ERASan 的 23 个真实 Rust crate 上（启用 `-Zbuild-std` 以同时插桩 `core`/`alloc`/`std`，在 `-Copt-level=0` 下与各自对应编译器版本的原生 ASan 对比，因 RustSan 的 SVF 在更高优化级别下编译失败）：RunaSan 实现 **3.25×** 几何平均加速（最高 `semver` 达 **6.60×**，最低 `crossbeam` 为 **1.73×**），显著高于 RustSan（**1.30×**）与 ERASan（**1.10×**）。
  - 在 `-Copt-level=3` 下（§6.6，排除编译失败的 RustSan 及使 ERASan 内存溢出的 `syn`）：RunaSan 仍取得 **1.96×** 几何平均加速（ERASan 为 **1.27×**）。降幅主要源于编译器高优化消除了大量访存检查，使不可消除的 ASan 分配期 Redzone/Shadow 维护占比上升，且 RunaSan 当前禁用了 `rustc` 的 MIR 内联 Pass。
- **静态插桩选择性与运行时快路径命中率（RQ3，§6.4，表 3）**：
  - 静态层面：在全程序指针使用点（Pointer Use Sites）中，仅 **2.4%**（几何平均）由不安全传播分析插桩、**7.6%** 因 `std` 摘要保守插桩，**90%** 的内存访问完全无需插桩；在指针创建点（Pointer Creation Sites）中，仅 **1.4%** 插入标记。
  - 运行时层面：在触发的检查中，**87.53%**（几何平均）走快路径直接绕过检查，仅 **4.83%**（几何平均）真正落入查询 Shadow Memory 的慢路径。
- **摘要机制的精度与可扩展性消融（RQ4，§6.5，表 4）**：
  - 在 23 个基准上，`With Summarization (k=1)` 的平均插桩检查点为 **529**、标记点为 **448**，显著少于 `Without Summarization (k=1)`（1410 / 568）乃至上下文更深的 `Without Summarization (k=2)`（1398 / 514），说明释放 `std` 内部消耗的上下文深度比单纯提高 $k$ 更有效（$k=3$ 在多数基准上超出预算）。
  - 资源消耗上，虽然 `k=1` 带摘要的指针分析时间（24.17s vs 8.13s）略长，但大幅压缩了 points-to 集合，使不安全分析时间从 0.72s 降至 0.22s，峰值内存从 2.29 GB 降至 **1.71 GB**（`k=2` 无摘要需 4.85 GB）。在极端大 crate `memchr` 上，带摘要耗时 282s、内存 **8.4 GB**，而无摘要虽指针分析 216s，但峰值内存飙升约 5× 至 **40 GB**、不安全分析从 3.7s 增至 24.6s。

## 隐含假设与批判性分析

- **对安全 `std` API 健全性的信任边界（§3.2，§4.2，§7）**：RunaSan 将非 `unsafe` 声明的 `std` 方法视作内部自洽的安全抽象，其内部 `unsafe` 操作不会作为源头向外传播给用户态指针。一旦未来出现破坏安全 `std` 函数契约的未公开编译器/标准库自身漏洞，且相关指针未在用户态其他不安全源处被标记，则离开 `std` 后的用户态访问可能走快路径从而逃逸检测（尽管 `std` 内部解引用仍受保守检查保护）。
- **无硬件指针掩码下的非规范地址约束（§5.2，§7）**：RunaSan 直接利用地址第 63 位做软件标记并显式插桩去标记。虽然这免除了对 Intel LAM 或 ARM TBI 的硬件依赖，但要求所有逃逸到未分析 FFI 边界的指针都必须在调用点前精准去标记；若指针通过复杂结构体字段间接传入外部二进制且未被直接识别，仍存在触发非规范地址硬件异常的风险。另一方面，如果静态分析遗漏检查点导致带标记指针直接解引用，也会以崩溃暴露而非静默忽略（§7）。
- **基准优化级别与编译器基线差异（§6.3，§6.6）**：横向对比 RustSan（rustc 1.66/LLVM 14）与 ERASan（rustc 1.64/LLVM 14）的主实验受限于 RustSan 在高优化级别编译失败而在 `-Copt-level=0` 下完成；在 `-Copt-level=3` 下 RunaSan 的加速比由 3.25× 收敛至 1.96×，且禁用 MIR 内联对最终性能潜力的影响仍有待进一步剥离量化。
- **分析开销与漏洞覆盖范围（§6.5，§5.3）**：尽管 `std` 摘要显著降低了内存峰值，大型 crate（如 `memchr` 仍需 282s 与 8.4 GB）及更大规模系统软件上的全程序分析耗时依旧可观，且更高上下文深度（$k \ge 3$）依然不可扩展。此外，RunaSan 沿用 ASan 检测模型，不覆盖数据竞争或非内存安全类逻辑缺陷。

## 关联脉络

- **核心技术概念**：[[Rust-Memory-Safety]]、[[Pointer-Analysis]]、[[Sanitizer-Optimization]]、[[Tagged-Pointer]]。
- **直接前序与对比工作**：针对 Rust 的早期优化 Sanitizer [[RustSan]] 与 [[ERASan]]（均基于 [[SVF]] 在 [[LLVM]] IR 上做上下文不敏感传播）；本文的 MIR 指针分析底层直接基于 [[Rupta]]，运行时检查与堆栈隔离则分别复用和借鉴了 [[AddressSanitizer]] 与 [[SafeStack]]。
- **同域/互补技术谱系**：与基于 LLVM IR 静态读写消除的 [[DeSan-ATC26]] 相比，RunaSan 从**语言前端中间表示（MIR）+ 运行时动态标签**切入解决 Rust 语义丢失与路径多态问题；在静态缺陷扫描（如 [[Rudra]]、[[MirChecker]]、[[SafeDrop]]、[[Pincer]]）、动态解释/模糊测试（如 [[Miri]]、[[PanicKiller]]）以及同类的 Rust 进程内隔离方案（如 [[XRust]]、[[TRust]]）中均共享“精准界定 `unsafe` 传播边界”的核心命题。
