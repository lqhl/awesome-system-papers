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

到 OSDI 2026，LLVM 的角色继续向下游漂移：它不再是「分析哪一层 IR 更精确」的取舍对象，而成为**目标层/ABI 层的可改造基座**（新增 triple、汇编输出重写、PTX 签名改写）、**自动插桩的默认入口**（SanitizerCoverage、自定义 Pass 注入探针）以及**可观测性的破坏者本身**（SROA、ThinLTO、BOLT 使 DWARF 劣化）。

MLSys 2026 把一个更上游的位移摆到台面上：**MLIR 成了新方言与自定义语义的宿主，LLVM 则退成后端与对照物**。[[ApproxMLIR-MLSys26]] 直接论证「在 LLVM IR 层统一精度」这条路走不通——张量运算已经变成指针算术、矩阵乘退化成循环嵌套，高层可优化结构丢失；[[Wave-MLSys26]] 的产业级路径是 `torch.fx` 抓图 → MLIR（arith/vector/scf 与 amdgpu 方言）→ LLVM JIT，其可复用后端优化的资格来自 MLIR 而非 LLVM 本身。换句话说，LLVM 的价值越来越集中在**最后一段 lowering 的正确性与可维护性**上，而上游的表达力被 MLIR 接走。

---

## 角色总览：编译期分析与插桩载体

| 论文 | 涉及版本 / 层级 | 角色定位 | 核心设计与关键结论 |
|---|---|---|---|
| [[DeSan-ATC26]] | LLVM/Clang 18.1.8（IR Pass 插件） | Sanitizer IR 优化载体 | 以约 3.8K 行 C++ 新 Pass Manager 插件消除 ASan/UBSan/MSan 冗余 READ 切片，全集消除率中位数 **51.48%**，Juliet（7,460 例）与 108 个 CVE 保持 **100%** 可检出（§5、§7） |
| [[Paznikov-TSanOpt-ATC26]] | LLVM/Clang 19（后端优化管线末端） | TSan 静态分析与插桩载体 | 以单编译单元轻量静态分析、跨基本块支配消除与每单元摘要规避 LTO，Memcached 加速 **1.91×**、Redis **1.47×**、Chromium Blink **1.25×**（§7–§8） |
| [[DVSR-ATC26]] | LLVM 16.0.0 + SVF 3.1（前后端 + ELF） | 程序加固与后端符号化改造 | 实现全程序 IR 级 DVSA、分支值域成员检查插桩，并新增 `RandConstant` 打通指令选择到 ELF 重定位通路，端到端完整模式平均开销仅 **2.07%**（§5–§7） |
| [[Fiddle-ATC26]] | 带调试符号的 LLVM 代码库（149.2 GiB） | 超大型软件编译链接基准 | 在 8 GiB 内存笔记本上，GNU `ld` 2.44 发生 OOM、`mold` 耗时 **256.5 s**，而 `fiddle cached` 冷补丁仅需 **2.1 s**（链接耗时降 **99%**）（§3、表 1–2） |
| [[EBFuzz-ATC26]] | `libclang` + LLVM trunk / Clang 17 | 特征提取工具与被测编译器 | 借扩展内联汇编突破编译器隐含假设，在 SelectionDAG、Sema、LTO、IR verifier、SCEV、CodeGenPrepare 发现 **6** 个唯一缺陷，LLVM 整体分支覆盖率提升 **5.6** 个百分点（§3–§4） |
| [[NosRacer-ATC26]] | Clang AST 匹配器 | 源码级轻量分析与插桩前端 | 放弃重型 IR/指针分析，通过 Clang AST 筛选关键变量并插入追踪/延时钩子，扩展至 **1 亿+ 行**代码商用 NOS，确认修复 **21** 个竞争缺陷（§3.1.2、§4–§5） |

## 角色总览：目标层、后端与多级 IR 的改造

| 论文 | 关系 | 涉及组件 / 版本 | 核心发现与量化结果 |
|---|---|---|---|
| [[Mohabi-OSDI26]] | 目标层改造：SFI 重写器 + 新 target triple | LLVM 19 → 22，`x86_64_mohabi-linux-musl` | 编译器补丁仅约 **600 行**，19→22 迁移不到 **3 天**（§5.4）；SFI 开销 **5.9%**（write-only 大沙箱），浏览器端 Speedometer 3.1 **24.43%**、JetStream 2.2 **24.82%** |
| [[GraCE-OSDI26]] | 自定义 LLVM Pass 改写 PTX | Triton + LLVM Pass + NVRTC | 参数间接化把重放前拷贝从 1 GB / 953 MB 压到 **312 B / 136 B**；端到端 **+29%**、最高 **3.36×** |
| [[kSTEP-OSDI26]] | 编译器插桩作为确定性测试底座 | LLVM SanitizerCoverage | 按 waker / wakee 分别记录 PC 路径，只追踪受控 CPU 1–N，是 trace 无噪声的关键（§5.1） |
| [[OBASE-OSDI26]] | 三个 Clang/LLVM Pass 做指针→`Guide<T>` 改写与 IR 插桩 | Clang/LLVM Pass | 每类型只需人工标注 1–3 个字段；每次解引用一次原子 RMW 约 **4–5 ns**（§5.4） |
| [[Hu-AppDefined-Resources-OSDI26]] | LLVM Pass 自动注入资源事件探针 | WAIT/ACQUIRE/USE/RELEASE | 无需手工标注即可把 MySQL buffer pool 四类操作映射到已验证位置（§4，图 8） |
| [[vBPF-OSDI26]] | 插件化编译栈基座 | Linux 6.12 + **LLVM 20**，Clang 插件 1k LoC | 全部程序 JIT；路径扁平化与 BTF 预解析从热路径搬到 setup 阶段（§4） |
| [[ApproxMLIR-MLSys26]] | 反面论证：为什么不在 LLVM IR 做近似 | `approx` 方言 + Polygeist 抬升 + LLVM / IREE 双后端 | 明确否定「在 LLVM IR 层统一近似」：张量运算已退化为指针算术，高层结构丢失；且把近似做成现有 op 的属性会被 tiling、bufferization 这类 pass **静默丢弃** |
| [[Wave-MLSys26]] | 多级 IR 的中间站（MLIR → LLVM JIT） | `torch.fx` → MLIR（arith/vector/scf + amdgpu 方言）→ LLVM JIT | 符号表达式用 Sympy 编码，寻址在 lowering 期由 index sequence 推导；BHSD 下比 Triton 快 **6–152%**（调和平均 **37.8%**） |
| [[TritorX-MLSys26]] | 两条编程路径之一的对照 | MTIA 的 C++ 路径经 LLVM 后端；TritorX 只赌 Triton DSL 一条 | 用「覆盖率而非性能」作目标，QEMU 模拟器上单次运行就拿到 **73.1%** 覆盖——即新硬件的后端可以早于流片存在 |
| [[TypeCraft-OSDI26]] | 反面证据：优化 Pass 破坏可观测性 | `DW_OP_piece` ↔ SROA；BOLT/ThinLTO | 把 DWARF 变量位置碎片化归因为编译器优化，要求把类型标注到每条访存指令（§3–§4） |
| [[TileLoom-OSDI26]] | MLIR（LLVM 子项目）承载数据流规划 | `affine+linalg+scf+arith` + `df` dialect | 前端吃 Triton/Helion，后端降 TT-Metalium；Tenstorrent 上 FlashAttention **1.88–2.06×** TTNN（§6） |
| [[UCSan-OSDI26]] | LLVM Pass + 运行时把函数集变成自包含可执行体 | LLVM/Clang **12.0** | 把欠约束执行从解释器搬到编译器，与 concolic/fuzz/模型检查解耦（§3） |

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

### 4. 改造点下沉：从 IR Pass 到 target triple、汇编与 PTX

ATC 2026 对 LLVM 的改造几乎都在**中端**（Clang AST、IR Pass、SVF）；OSDI 2026 把改造点推到更下游，并由此给出「不 hard-fork 编译器」更强的工程证据：

- **汇编输出重写 + 新 triple（[[Mohabi-OSDI26]]）**：MH-LFI 不动指令选择与寄存器分配，只在汇编输出上重写（保留 r14 沙箱基址、r15 掩码、r11 scratch；每条宏指令必须落在单个 32 字节 bundle 内），并新增 `x86_64_mohabi-linux-musl`。补丁约 **600 行**，LLVM 19→22 迁移不到 **3 天**（§5.4）；作者据此论证，长期要维护的是一个**稳定的收窄点**（SpiderMonkey 的 MacroAssembler x86-64 后端十年未大改），因此改造越靠下游、retrofit 越便宜。对照 ATC：[[DeSan-ATC26]] 耦合 LLVM 18.1.8 的 Sanitizer 内联插桩模式，[[Paznikov-TSanOpt-ATC26]] 必须挂在优化管线末端，二者都随 Pass Manager 与优化顺序漂移。
- **PTX 层 Pass（[[GraCE-OSDI26]]）**：自定义 LLVM Pass 改写 Triton 生成的 PTX 签名并插入解引用，使 LLVM 从 CPU 工具链变成**GPU kernel 的最后一公里改写层**。代价是厂商库 kernel 改不动，只能退回 prelude kernel + `cudaGraphKernelNodeSetParam`，参数较多时超过 **10 µs**（图 9）。
- **正确性负担随之转移**：Mohabi 的验证器自己找到 3 个真缺陷——`0x00` 填充页会解码成 `addb %al,(%rax)`、部分 JIT 绕过 MASM 漏掉掩码、Wasm trap 恢复允许不可信代码恢复 r14（§6.3）。与 ATC [[EBFuzz-ATC26]] 在上游发现 6 个 ICE 并列，共同说明「通过编译器自带测试」不构成正确性证据。

### 5. 编译器作为观测底座，同时也在破坏可观测性

OSDI 2026 把插桩接入成本压到「写一个 Pass」：[[kSTEP-OSDI26]]（SanitizerCoverage）、[[Hu-AppDefined-Resources-OSDI26]]（四类资源事件）、[[OBASE-OSDI26]]（指针改写 + IR 插桩）、[[vBPF-OSDI26]]（Clang 插件）都不再需要 ATC [[NosRacer-ATC26]] 那样在 1 亿+ 行 NOS 上逐组件人工配置（单组件 30 分钟）。

反向证据同样明确：[[TypeCraft-OSDI26]] 指出 SROA、ThinLTO、BOLT/Propeller/AutoFDO 本身就是 DWARF 劣化的来源，[[Blink-OSDI26]] 则把 XRay（Clang/LLVM 入口插桩）的 **20%–40%** 开销作为「插桩不可常态开启」的论据。两篇给出分层共识：**诊断期用 Pass 级插桩，常态期退回采样，归因时借编译器元数据**（如 [[StriaTrace-OSDI26]] 用 mangled name 中的模板参数定位 FlashAttention tile 回退）。

### 6. MLIR 成为语义的宿主，LLVM 退为后端

ATC 与 OSDI 的改造都发生在**已有方言之内**（Clang AST、IR Pass、target triple、PTX）。新一批工作换了个位置：它们**新增方言**来承载原本无处安放的语义，再把 lowering 交给 LLVM 或别的后端。

- **新增方言承载「何时/如何近似」**——[[ApproxMLIR-MLSys26]]：`approx` 方言只暴露四类 op（`approx.knob`、`approx.decision_tree`、`approx.transform`、`approx.try`），管理（何时近似）与实现（具体 rewrite）解耦；关键是这些 op 作为**显式操作**会一直活到被 `approx-opt` 主动 lowering，因此不会被中间的 tiling、bufferization pass 静默丢弃。作者对 LLVM 层的判断是结构性的：在 LLVM IR 上做近似「太低了」——张量运算已变成指针算术、矩阵乘退化成循环嵌套，高层可优化结构丢失；而 C/C++ 侧经 Polygeist 抬到 MLIR 后由 LLVM 后端落地。
- **MLIR 承担符号与寻址**——[[Wave-MLSys26]]：`torch.fx` 抓图后进 MLIR（arith/vector/scf 与 amdgpu 方言），符号表达式用 Sympy 编码，地址由 index sequence 三元组在 lowering 期推导出来，最后一跳才是 LLVM JIT。作者把「能复用成熟后端优化而非自建 codegen」当作选这条路的主要收益——换句话说，LLVM 的贡献被压缩到只负责它最擅长的部分。
- **LLVM 后端与 DSL 后端并存**——[[TritorX-MLSys26]]：MTIA 的 C++ 路径仍经 LLVM 后端编译，而论文只赌 Triton MTIA 方言这一条，并在 QEMU 模拟器上拿到 **73.1%** 的 OpInfo 覆盖率。这条证据的价值不在数字，而在时序：**后端可以早于流片存在**。

三条合起来给出一个可检查的判据：**语义的持久载体是显式 op，而不是属性或元数据**。这与第 2 节的两条负面结论（Sanitizer 模式耦合、优化 pass 破坏 DWARF）方向一致，只是把结论从「哪一层 IR 更精确」换成了「哪一层 IR 拥有语义」。

### 7. 印证、反转与证据缺口

- **印证**：ATC 三篇安全分析工作（[[DeSan-ATC26]]、[[Paznikov-TSanOpt-ATC26]]、[[DVSR-ATC26]]）证明「IR 级改造可在低开销下改变运行时行为」；Mohabi 用同一条路径把整个 JS 引擎移出 TCB，并给出更硬的成本（SFI 5.9%、浏览器端 24.4%）。
- **反转**：ATC 把 LLVM 的困难定位为**分析精度 vs 代码规模**；OSDI 的困难变成**物理约束**——可用寄存器只剩 r14/r15/r11、32 字节 bundle 对齐、JIT 与 SFI 共用 scratch、常量必须与代码分离否则成为 gadget（§6.1）。分析精度不再是主战场，ABI 与微架构约束才是。
- **张力**：Mohabi 的 write-only 沙箱依赖「站点隔离已存在」这一外部前提，作者承认宿主形态一变（Node 式嵌入、单进程多站点）就必须退回读写皆限，而该情形的开销曲线无数据（§8）。这与 ATC [[DeSan-ATC26]]「静态消除 51.48% 检查但 ASan 仅降 11.55%」同构：**编译器层收益必须由运行时口径复核**。
- **证据缺口**：没有以 LLVM 为超大型链接基准的复现（[[Fiddle-ATC26]] 的 149.2 GiB / `mold` 256.5 s → 2.1 s 无复现），也没有新的 LLVM ICE 模糊测试（[[EBFuzz-ATC26]] 的 6 个唯一缺陷仍是最新公开证据）。ECO 仅用 Clang 解析 + ThinLTO 做机队级效率优化，属于基础设施引用而非机制贡献。MLSys 2026 的三篇相关工作（[[ApproxMLIR-MLSys26]]、[[Wave-MLSys26]]、[[TritorX-MLSys26]]）**都不以 LLVM 为改造对象**，而是把它当后端或对照物——这本身是一条证据：LLVM 已经从「被优化的对象」变成「被依赖的基础设施」。
- **新增印证**：[[ApproxMLIR-MLSys26]] 的「属性式近似会被 tiling、bufferization 静默丢弃」与 [[TypeCraft-OSDI26]] 的「SROA/BOLT 使 DWARF 劣化」是同一类事实的两次独立观测——前者发生在 IR 属性上，后者发生在调试元数据上，结论都指向同一个失效模式：**编译器 pass 会忠实执行它被要求做的变换，并顺手扔掉它不理解的东西。**

---

## 关联脉络

- **ATC 2026 相关论文**：[[DeSan-ATC26]]、[[Paznikov-TSanOpt-ATC26]]、[[DVSR-ATC26]]、[[Fiddle-ATC26]]、[[EBFuzz-ATC26]]、[[NosRacer-ATC26]]
- **MLSys 2026 相关论文**：[[ApproxMLIR-MLSys26]]、[[Wave-MLSys26]]、[[TritorX-MLSys26]]
- **OSDI 2026 相关论文**：[[Mohabi-OSDI26]]、[[GraCE-OSDI26]]、[[kSTEP-OSDI26]]、[[OBASE-OSDI26]]、[[Hu-AppDefined-Resources-OSDI26]]、[[vBPF-OSDI26]]、[[TypeCraft-OSDI26]]、[[Blink-OSDI26]]、[[TileLoom-OSDI26]]、[[UCSan-OSDI26]]、[[ECO-OSDI26]]
- **核心技术概念**：LLVM-IR-Optimization、Sanitizer-Check-Elimination、Compiler-Instrumentation、Compiler-Testing、Cold-Patching、[[Static-Program-Analysis]]、[[Memory-Safety]]、[[CUDA-Graph]]
- **相关系统与工具**：GCC、AddressSanitizer、ThreadSanitizer、UndefinedBehaviorSanitizer、MemorySanitizer、SVF、mold、GNU-ld、[[Triton]]
