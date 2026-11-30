---
type: paper
title: UCSan：把任意 C/C++ 函数集编译成自包含可执行体的欠约束执行引擎
full_title: "A Compilation-based Under-Constrained Execution Engine"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-yin.pdf]]"
source_md: "[[osdi26-yin.md]]"
tags: [under-constrained-execution, concolic-execution, llvm, kernel-analysis, memory-safety]
updated: 2026-11-30
---

# UCSan：把任意 C/C++ 函数集编译成自包含可执行体的欠约束执行引擎

> **原题**：A Compilation-based Under-Constrained Execution Engine

## 核心问题与洞察

动态分析（灰盒 fuzz、concolic 执行）在工业界发现了海量 bug：OSS-Fuzz 累计 10,000+ 漏洞、36,000+ bug，syzbot 帮助修复 6,500+ Linux 内核 bug（§1）。但它有两个前提：(1) 必须有一个能到达 bug 的 **test harness**；(2) 必须搭建**正确的环境**——测内核要建 VM，测文件系统要准备磁盘镜像，测设备驱动要真硬件或模拟器。而静态分析虽能覆盖全代码库，精度却难以承受：作者引用的 UBITect 在内核 4.14 上产出 **147,643 条警告，最终仅 52 条被确认或修补**（§1）。

「从目标系统中抽出任意一片代码、让它自包含、再对它做精确动态分析」是显而易见的出路，也是 UC-KLEE 提出的 *under-constrained execution*（§1）。但已有引擎（UC-KLEE、Angr）**全部基于解释器**：KLEE 比原生慢约 **3,000×**、Angr 慢 **321,000×** 以上。这个量级只能应付玩具程序，无法分析文件系统、TCP 栈、设备驱动这类「稍大一点」的组件。

**核心洞察**：把欠约束执行从「解释器」搬到「编译器」。UCSan 实现为一个 **LLVM Pass + 运行时库**，把任意 C/C++ 函数集变成普通用户态可执行文件，从而与具体动态分析技术**解耦**——可搭配 concolic 执行、fuzz、模型检查。三个设计目标：通用（任何能产出 LLVM IR 的构建系统都能当前端）、易集成、高性能（§1）。

它直面两个本质难题（§2.1）：
1. **内存如何初始化**：从任意内部函数起跑时，堆对象尚未分配，指向它们的指针也未初始化；直接解引用必然 segfault。
2. **外部依赖如何处理**：跨出范围的调用既不该真执行，有时又需要替换（如 `kmalloc` → `malloc`）。

技术方案的关键概念是 **Pseudo-Pointer（伪指针）+ Shadow Pointer（影子指针）**（§3.2）：每个内存对象视作一个「段」，伪指针是 64 位逻辑地址（可为负，如 `container_of` 产生的 −3），影子指针则扮**段寄存器**，记录段逻辑基址、对象真实虚拟地址、以及「point-by」（该指针从何处载入）。作者称之为 **Just-In-Time Initialization（JITI）**——相比只在即将访问时分配的经典 lazy initialization，JITI 可能在地址计算阶段就提前 provision 对象。

## 核心设计

### 1. 工作流与配置（§2.1，图 1–2）

输入是 PUT 的 LLVM IR + 一份 YAML：`entry`（入口函数）、`scope`（纳入的函数/IR 文件列表）、`custom`（外部函数处理策略，如 `kmalloc` → `ref_name: malloc` 且只映射第 0 个参数）。配置可手工写、可由静态分析（UBITect、call-graph 分析）生成、也可由 LLM 生成——论文在漏洞复现实验中正是用 coding agent 生成配置。UCSan 用 `opt` 逐文件插桩并删除范围外函数、将其调用替换为 stub 或替换函数，再按需串联其他分析 pass（如 SymSan），最后链接成自包含可执行体。

内建三种外部函数策略（§3.1）：**Custom Wrapper**（如 `memcpy` 须同时拷贝 shadow memory）、**Assume Pure**（默认）、**Assume Arbitrary Changes**（把所有指针实参重新分配为欠约束对象）。

### 2. 编译期插桩（§3.1）

- **Harness 生成**：丢弃原 `main`，插入新的 `main`：为每个指针实参创建影子指针 → 若有 seed 则反序列化 → 调用 entry。这三个动作与具体被分析函数无关。
- **指针翻译**：所有涉及指针的指令都被插桩——`Load`、`Store`、`AtomicRMW`、`memset`/`memcpy`/`memmove`、`GEP`、`BitCast`，以及整数↔指针转换。**解引用类指令**把原指针操作数替换为 `check_ptr` 返回的**真实指针（real-pointer）**；**地址计算类指令**（`GEP`/`BitCast`）则只记录期望的对象尺寸并更新指针算术元数据，不做翻译。
- **关键不变量**：real-pointer 永不逃逸进 PUT 自身的数据流，只交给 memory-access 指令，用完即弃。因此译文可视为 `volatile`，同一对象上两个别名指针会各调一次 `check_ptr`，且不能把译文写回内存——这是为支持运行中重分配（`container_of` 导致尺寸估计偏小）付出的代价。
- **影子内存**：复用 DataFlowSanitizer 的 shadow memory 设计（逐字节影子值 + 局部影子变量 + 影子传递调用约定），常数指针（data/bss 全局）的伪指针与真实指针取值重合，与伪指针透明共存。

### 3. JITI 运行时：`check_ptr` 四步（§3.2，图 5–6）

1. **指针校验**：若已是指向栈/全局/`malloc` 堆的有效真实指针，直接返回。
2. **惰性分配**：查段表看影子指针对应的 Object ID 是否已分配；未分配则据指针类型/操作（如 `memcpy` 长度）推断尺寸并分配，维护以 Object ID 索引的对象表（尺寸、边界、基址）。若推断尺寸变大（`container_of`），**透明重分配**——因为译文总是短暂的、且所有解引用必经 `check_ptr`，不存在陈旧 real-pointer 被使用。
3. **初始化**：用 point-by 元数据从 seed 中找对应条目；有则填充，无则**全零填充（phantom object）**。随后用 `(object_id, offset)` 形式初始化影子内存以追踪数据来源。
4. **指针翻译**：解引用时按 `object_base + (current_offset − base_offset)` 算出真实地址。

### 4. Seed 组合：以 GC 的标记-清扫为隐喻（§3.3）

测试输入是 `(object ID, point-by 元数据, size, content)` 的二进制对象列表。**Super Object（ID=0）**表示所有「根」欠约束值——入口实参、被访问的全局变量、外部函数返回值——按 JITI 顺序编号（类似标记-清扫的起点）。链式对象无法用稳定 ID（分配顺序跨轮可变），因此用**解引用链**标识：每个对象记录 `<source_obj_id, offset>`，向前回溯即可唯一定位（obj2 由 obj1 的 offset 4 字段指向，obj1 又由 SO 的 ID 0 `head` 指向）。

### 5. 顺带得到的内存安全检查器（§3.4，[[Memory-Safety]]）

因为每条访存指令本来就要先调 `check_ptr`，UCSan **零额外成本**实现了三个检查器：**OOB**（插桩 `alloca`/堆分配器记录上下界）、**UAF**（在 `free`/`kfree` 处打 freed 标记）、**UBI**（显式分配对象的影子内存标 `UNINIT=-1`，写入即清除）。OOB 只在**分配级**生效，同一 struct 内字段间溢出检不出。

### 6. UCSan†：欠约束 concolic 执行（§4）

与 SymSan 组合：先跑 UCSan pass，再跑 SymSan pass，最后链接两套 runtime——两者都用影子内存，须分配**不同区域**。调度器是 Python/C++ 混合体：Python 控制器（BFS 策略仅 **79 行**，另有 166 行层次调度器、394 行定向调度器）+ C++ 约束求解器（trace → Z3 表达式）。伪指针让指针约束求解变简单：直接当 64 位 bit-vector。

## 关键证据

平台：双路 Intel Xeon Platinum 8168、755 GB 内存、Ubuntu 20.04.3 / Linux 6.5.0-25、Clang/LLVM 12.0、Z3 4.8.15（§5.1）。基线 **KLEE-IL** 取自 IncreLux 项目（原 UC-KLEE 仓库已不可得），两者均用 2 分钟 / 2 GB 限制与 24 路并行。

| 实验 | 结果 |
|---|---|
| 链表微基准（20 节点） | UCSan **9 s** vs KLEE-IL 20 s vs Angr 79 s |
| nbench（表 1） | 全面快数个数量级；Angr 18 小时后未完成一次迭代并内存耗尽崩溃 |
| 内核 4.14 UBI 警告（103,351 条） | 2 分钟超时内 UCSan† 完成 **63,957 条（95.46%）**，KLEE-IL 仅 **41%**；多出 **42,155** 条 |
| 每警告处理成本 | UCSan† **0.32 s/警告** vs KLEE-IL **5.14 s/警告** → **15.06×**；平均 TTF 加速 **6.36×** |
| 内核模块编译兼容性 | 5.10.240 **14,503（96.2%）**、6.16.0 **139,509（88.9%）** 分析范围成功编译（摘要口径为「80% 以上模块」） |
| CVE 复现 | 30 个 NVD 手工 CVE 大多成功（部分需关闭动态重分配，标 P）；AFGen 94 个 → **69 复现 / 25 失败 / 7 误报**；SyzSpec 38 个 → **26 复现** |

- **「迟到发现」证据（§5.4.1）**：在 UCSan† 额外确认的 111 条警告中，查 git 历史发现**至少 15 个** UBI bug 后来确被上游修补——当年只是因 KLEE-IL 的性能天花板未被确认。
- **模块级案例（附录 9.2）**：`binder_ioctl`（Android 5.10 LTS）范围 202 函数 / 2,027 基本块，覆盖 1,390（**68.6%**），触发 7 个空指针解引用——**全部为缺失上下文的误报**；`tcp_v4_do_rcv`（6.16.0）范围 1,028 函数 / 26 文件 / 8,930 基本块，仅覆盖 **16.1%**，因为它是有状态且可重入的，而原型只调用入口一次；两个 ACPI AML 解释器函数分别覆盖 **49.36%**（2,415 基本块）与 **56.50%**（2,446 基本块），各报 1 个空指针解引用 + 1 个 OOB，均因 `kmalloc(0)` 造成、为误报。

## 隐含假设与批判性分析

1. **「欠约束」的精度换算比论文表述更尖锐**。作者自己承认这是 inherent trade-off（§3.4）：范围越大越准但路径爆炸，范围越小越快但**误报与漏报同时上升**。而在实际数据里，误报并不罕见——AFGen 数据集 7/94 误报、SyzSpec 8 例、binder 7/7 全误报、ACPI 2/2 全误报。论文把 binder 的全误报解释为「缺失上下文」，但那恰恰说明**没有 harness 的代价从「写不出来」转移成了「写不准」**，而非消失。
2. **inline assembly 是兼容性天花板**。三个内核版本全部失败案例的主因都是未处理的 inline asm（§5.3）；作者的对策是「用 custom wrapper 建模」或「用 LLM 生成 wrapper」——这把自动化承诺又部分交回人工/模型，且原型本身对常见 asm 模式用的是启发式。OpenSSL 与内核的 perf-critical 路径大量内联汇编，这一限制会随目标代码年代与优化等级而显著波动。
3. **无循环/递归细粒度控制、无并发、单入口**（§6）。`tcp_v4_do_rcv` 16.1% 的覆盖率就是这三点叠加的直接后果；作者承认无法分析「需要多次调用才能覆盖状态空间」的有状态代码。而内核 bug 的真实分布里竞态与状态机问题占比不低（SyzSpec 的 38 个 bug 含 deadlock、corrupted lock，需靠 coding agent 另写 checker）。
4. **不支持环形数据结构**（§4，§6），这对链表/树尚可（单链表节点由解引用链区分），但内核里的 `list_head`、RCU 结构、环形缓冲、`hlist` 回指都会退化。作者计划用 shape analysis 补，但这正是 UC-KLEE 以来未解的老问题。
5. **尺寸推断 + 动态重分配的语义副作用**：重分配让程序不崩，但会**削弱 OOB 检查器**——当缓冲区尺寸不可知（例如缓冲区在范围外分配）时，检查器失去基准，这也是 30 个 NVD CVE 里有若干必须**关闭动态重分配**才能复现（标 P）的原因。换言之，一个为「提高兼容性」而加的机制与「发现溢出」这一核心目标存在结构性冲突。
6. **基线选择的公平性需打折**：(a) 原 UC-KLEE 仓库不可用，改用 KLEE-IL，两者失败模式不同；(b) TTF 中 UCSan 计入**编译时间**、KLEE-IL 计入**链接时间**，工作量并不对等（图 7c 为此单列）；(c) AFGen/SyzSpec 实验的配置由 GPT-5.5 coding agent 生成，**agent 质量直接决定召回率**——SyzSpec 的 12 个失败里 10 个源于 agent 猜错根因与范围（§5.4.2），使「UCSan 的找 bug 能力」与「LLM 的定位能力」无法分离。
7. **与作者自述局限的差异**：论文把 inline asm、环形结构、循环阈值、并发、单入口列为「未来工作」。但更结构性的问题是**分析范围即规格**这件事本身没有被工程化——UBITect 的 103,351 条警告里范围由静态分析器给出，而人工/LLM 给的范围才是错误主源。UCSan 真正缺少的不是性能，而是一个可验证的 scope 正确性论证。

## 关联脉络

- **直接前身与对照**：UC-KLEE（欠约束符号执行的奠基工作，lazy initialization 与外部函数三策略的出处）、Angr、KLEE；核心主张是「把 UC-KLEE 的解释器换成编译器」。编译式 concolic 谱系为 **SymCC → SymQEMU → SymSan**，UCSan 直接扩展 SymSan。
- **同问题的其它解法**：手工抽取内核组件做模型检查（TCP 栈抽取，[[Formal-Verification]] 传统）、LKL（在用户态跑内核代码）、Janus（用 LibOS 把文件系统搬进用户态做 fuzz）、SCENT。作者强调这些都需要**人工移植**，而 UCSan 只需一份 YAML。
- **harness 生成的竞争路线**：Fudge / FuzzGen / APICraft（静态合成 driver）、AFGen（双向切片，其 94 个 CVE 直接被用作数据集）、以及 LLM 驱动的 harness 生成。UCSan 的立场是「不生成 harness，直接编译目标函数」。
- **同批次的验证/测试工作**：[[He-NeuroSymbolic-Verification-OSDI26]] 用神经-符号方法生成证明、[[ValScope-OSDI26]] 用蜕变测试找 DBMS 逻辑 bug、[[iLand-OSDI26]] 做 iOS 指令级动态插桩、[[kSTEP-OSDI26]] 用确定性测试找 Linux 调度器 bug、[[Mimesys-OSDI26]] 从资源轨迹生成可执行测试环境——UCSan 与后两者构成对照：kSTEP/Mimesys 试图**重建完整真实环境**，UCSan 试图**绕开环境**，误差来源（环境保真度 vs scope 缺失约束）恰好互补。
- **概念挂靠**：[[Static-Program-Analysis]]（UBITect 类检查器在此充当 scope 生成器）、[[Fuzzing]]（syzbot/AFL++ 生态与 harness 需求）、[[Memory-Safety]]、[[LLVM]]（sanitizer 框架、DFSan 影子内存）、[[Linux]]（三个版本的内核兼容性实验对象）。
