---
type: paper
title: hS：子进程粒度的 Shell 脚本推测式乱序执行
full_title: "hS: Speculative Script Reordering at Subprocess Granularity"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-liargkovas.pdf]]"
source_md: "[[osdi26-liargkovas.md]]"
tags: [shell, speculative-execution, out-of-order, dependency-tracking, sandboxing]
updated: 2026-11-30
---

# hS：子进程粒度的 Shell 脚本推测式乱序执行

> **原题**：hS: Speculative Script Reordering at Subprocess Granularity

## 核心问题与洞察

Shell 长期位居最流行语言前十、增速超过 C 与 Python（§1），是数据分析、生物信息学与性能敏感流水线的粘合层。过去所有加速 shell 的工作——并行化（PaSh、POSH）、分发（DiSh、Fabric）、scale-out（DGSH、Uncalf）——都建立在**手工注解**之上：注解声明每条命令的可并行性、输入顺序与副作用。这带来两个结构性缺陷（§1）：
1. **注解不可得**。Coreutils 与 util-linux 可以有人写注解，但脚本里编译并直接运行的**自定义二进制**（`minimap2`、`samtools`）不可能有注解。而「用 shell 组合领域专用程序」恰恰最需要加速。
2. **只做保序数据并行**。PaSh/POSH 把 `;` 与 `if` 当作同步屏障，几乎不跨控制流优化。但**并非所有顺序都必须保留**——编译器与 CPU 早就在做乱序 + 推测。

论文用一个真实的 TERA-Seq RNA 测序脚本（图 1）说明差距：样本之间彼此独立（(c)(d) 可并行），且某样本一比对完就可立刻建它的 SQLite 库（(g)(h)）。但 PaSh 与 POSH 在这个脚本上**毫无收益**：PaSh 7918 s vs Bash 7914 s（§2）。作者还做了对照——给代表性工作流 5TERA3 手工加保守的 PaSh 注解后，输出与 Bash 一致但**性能未提升**，因为可安全注解的 FASTQ 预处理只占剖析时间的 **1.6%**，瓶颈在 SQLite 变更与 SAM/BAM 处理，需要的是数据库分区/合并或 SAM/BAM 感知的 splitter（§7.2）。

**核心洞察**：把 CPU 的乱序推测执行搬到 shell 的**子进程粒度**。被推测的单位不是单个 Unix 进程，而是 shell 程序结构暴露的**可执行区间（region）**——通常是一条简单命令、一条流水线，或一小段为保持显式同步所必需的 shell 片段。每次具体执行称为一个 **command instance**。正确性判据是**观察等价（observational equivalence）**：重排后的程序在用户视角下必须与原程序行为一致。这靠两件事实现：(1) 用系统调用追踪动态捕获每个区间的文件系统依赖与其它效果，运行时推测式重排；(2) 用轻量沙箱把效果**有条件地提交或回滚**（§1）。

## 核心设计

### 1. 预处理：骨架 + CCFG（§2.1，图 2）

hS 用脚本重写把输入脚本变成两件东西：**program skeleton**（由真实 shell 解释器执行，保留控制结构，但把可执行区间替换为与 orchestrator 通信的 stub）和 **CCFG**（由 orchestrator 管理，刻画区间及其控制流关系）。循环中的单个 CCFG 区域可对应多个 command instance（每轮一个）。

语法导向的保留策略很关键：条件、`case`、循环、短路运算、分组、子 shell、重定向**全部留在骨架里按原序由 shell 求值**；`A | B | C` 是**一个** command instance（管道语义在沙箱内保持，只对整体依赖/效果做检查）；`A & B & wait` 被视为**同步区间**，内部不再重排。`break`/`continue`/`return`/`exit` 这类控制流内建、以及带不可延迟效果的命令被标 unsafe，作为**推测屏障**只由骨架执行一次。

### 2. Orchestrator：六状态机（§3，图 4）

每个 command instance 经历：**R**（ready）→ **E**（direct-execution）→ **C**（committed）；推测路径为 R → **SE**（speculatively executing）→ **SF**（speculation finished）；不可推测者进入 **U**（unsafe）。

系统状态 = shell 状态（变量、函数、cwd、shell 选项、trap、打开的 fd）+ 文件系统状态。两个工程性简化（§3.1）：文件系统状态**只表示为写集内文件的取值**（而非全盘内容）；状态等价按**依赖相关性**判定——`echo "hello" >f1.txt; touch f2.txt` 之间没有依赖，状态不同也不算冲突。

冲突处理：当某实例处于 SE/SF 而骨架发来执行请求时，若其推测起始状态与当前真实状态在该实例的依赖上不兼容，即判定 mis-speculation，回退到 R；兼容则 SE→E→C、SF→C 直接提交。**U 命令的每次执行都使所有后续推测失效**（因为 hS 不在骨架里生成追踪，无法得知 U 命令的写集）。

**正确性用 Alloy 做有界模型检验**（285 行模型，§3.1）：验证三条性质——(1) 最终终止（无死锁）；(2) 文件系统依赖被尊重；(3) 最终提交顺序等价于顺序执行顺序。推测窗口可配置；分支预测（循环继续、条件走 else）只影响性能不影响正确性。

### 3. Executor：追踪 + 沙箱（§4）

**两类效果**：**deferrable**（shell 状态变更、常规文件/目录、无状态伪文件如 `/dev/null`）可被包含并延迟提交；**non-deferrable**（网络、IPC、信号）只能检测与阻断，命令被标 unsafe 正常执行一次。

**追踪（§4.1）**：只追踪路径相关 syscall，且「文件在路径作为参数交给 `open`/`rename` 的那一刻即算被访问」；用 seccomp-BPF 过滤 `strace` 的无关 syscall 以避免上下文切换。三个精细处理：
- **按路径而非 inode 记依赖**：`stat` 返回 ENOENT 也算对该路径的读——因为若前序命令创建了该文件，`stat` 结果就会变。
- **父目录**：对某路径的写效果同时视为对其所有父目录的读，以捕获 `rename` 之类的间接影响。
- **符号链接**：创建链接时目标路径**既不算读也不算写**；使用链接时则额外把链接路径算作读。

**沙箱（§4.2）**：文件系统用 OverlayFS（upperdir 收所有写，提交时遍历拷回）；shell 状态靠「单独起一个 shell 进程 + 首尾执行 setup/record 工具」；不可延迟效果用 fresh network/pid/user namespace 阻断。两个易忽略的坑：OverlayFS 不允许把当前用户无法卸载的既有 mount point 当 lowerdir（用 `mergerfs` 遮蔽）；fd 别名（如 `2>&1`）必须用 `kcmp` 检测并在沙箱内用 exec 重定向还原，否则输出交错会被破坏。

### 4. 提升推测效率（§5）

- **纯赋值求值（§5.1）**：默认把任何 shell 状态差异都当冲突，因此每次变量赋值都会让所有 SE/SF 命令失效。hS 用简单语法 pass 提前识别「右值无副作用」的赋值（如 `dbdir=$SAMPLE_DIR/$SM`），**直接求值**并纳入后续命令的起始推测状态——既减少失败推测，又把推测名额留给真正耗时的命令。
- **依赖感知推测（§5.2）**：(a) **eager 冲突检测 + 及时重启**——流式消费追踪信息，一旦发现冲突立即停止并回 R，同时记录依赖，等依赖方推测完成后重启；(b) **机会式推测链（speculation chaining）**——新推测的起始状态不是当前真实状态 S，而是把前序所有处于 SF 的未提交效果**层叠进 OverlayFS 的多个 lowerdir** 得到的「预测状态」。这样若前序最终提交成功，新推测就无需重跑。

## 关键证据

平台：CloudLab r6525，双路 32 核 AMD EPYC 7543 @2.8 GHz、256 GB DDR4、NVMe、Ubuntu 22.04.2 / Linux 5.15.0-122、Bash 5.1.16、PaSh 0.12.2、Python 3.10.12（§7）。默认推测窗口 30，PaSh width 30。基准为 **10 组共 49 个真实脚本、2.9k 行**：TERA-Seq、Genomics（97 GB NGS）、Sklearn（kdd99）、DGSH、NLP（23 脚本，输入放大 100×）、NOAA（10 万+ 压缩文件，最大 500 MB）、Unix50（21 GB）、COVID-mts（10 GB）、LogAnalysis（2.8 GB 世界杯日志）、WebIndex（7,280 / 约 150 万维基文件）。

| 维度 | 结果 |
|---|---|
| 对 Bash | geomean **2.6×**（min 0.14×，max **9.3×**） |
| 对 PaSh | geomean **2.4×**、max **7×**（PaSh 自身对 Bash 仅 geomean 1.2×、max 10.8×，且不含 TERA-Seq） |
| TERA-Seq（作者已用 `&` 优化过） | 9 个脚本中 7 个获益，geomean **1.5×**、max **3.5×**；示例脚本整体 **4.5×** |
| mis-speculation 浪费 | 占总执行时间 **0–39%，平均 17%**；Genomics 以 8% 浪费换 **2.9×** |
| Executor 常数开销 | 每命令 **217 ms**（其中沙箱 **120 ms**，用 1,024 次 `echo` 测得） |
| 窗口=0 时的纯开销 | 相对 Bash **+2.4%–49.0%，平均 23%** |
| I/O 重负载 | 单个大文件 **3.2–3.4×** 变慢；大量小文件 **6.2–7.2×** 变慢（追踪单独贡献 310%） |
| 窗口 1→15 | 平均提速 **1.6×→5.24×**；NLP 在无限窗口下 **9.1×**；LogAnalysis 在无限窗口下反降 **33%** |
| Python 前端 | 5 个程序 geomean **3.26×**（min 1.75×、max **8.40×**），基线运行时长 4 分钟–5 小时 |

- **极端对照**（§7.2）：DGSH 5 是完全依赖的工作流（分词→排序→去重→拼写检查），无乱序空间，hS **522 s vs Bash 523 s**；而 PaSh 靠注解在同一文档上做数据并行反而更快——两条路线互补而非替代。
- **反向收益：性能调试**（§7.6）：BioAlign 初次运行比基线慢 0.5%，作者借 hS 的依赖日志定位到 JVM 各实例都写 `/tmp/hsperfdata` 这一**隐藏的写-写冲突**，加一个 JVM flag 关闭 perf 日志后即恢复并加速。
- **失败面**（§7.2）：hS 比 Bash 慢 7 个脚本（DGSH 3/4/6/9/10、NLP 9、WebIndex），其中 5 个在 Bash 下不足 10 s。
- **实现规模**（§6）：Python 预处理器 + orchestrator + executor 共 **2.4k 行**，沙箱与包装 shell 478 行，Alloy 模型 285 行，Python 前端额外 547 行。

## 隐含假设与批判性分析

1. **固定 120 ms/命令的沙箱税决定了适用域**。217 ms 常数开销（§7.4）意味着 hS 只在「单命令执行 ≫ 0.2 s」时有正收益，5 个变慢脚本都短于 10 s。这对「长跑生物信息流水线」成立，但对交互式/CLI 工具链（shell 最日常的用法）几乎必然负收益——这比「注解可得性」更硬。
2. **I/O 形态而非并行度才是真瓶颈**。大文件写 3.2–3.4×、海量小文件 6.2–7.2× 变慢，源于「把文件搬出沙箱」的额外 I/O 与大量 `open` 追踪。DBMS/编译器缓存/NFS 恰是现代典型负载，而它们可能整体劣化；论文只把它列为 limitation 而未量化边界。
3. **路径抽象而非 inode 抽象留下正确性缺口**。作者明确承认不把硬链接、复杂 bind mount、`/proc/self/fd` 风格路径规范化到同一 inode 身份（§9）。这意味着依赖检测可能**漏判**——两个路径指向同一文件却被视为无关，从而错误地提交推测结果。作者称这些情况「在保证范围之外」，但在容器化与 bind mount 遍地的部署里，这个范围并不小。
4. **无 opacity 保证（§9）**：被推测的命令可能观察到顺序执行中不可达的状态，从而崩溃、死循环或狂打日志；生产部署需要额外的 time/memory/output 配额兜底。这在系统意义上是最严重的一条——推测执行的安全性依赖于**被推测命令本身的健壮性**，而 shell 生态里的黑盒二进制恰恰不保证这一点。
5. **`U` 状态会串行化整段执行**。任何网络访问、IPC 或信号都把命令降级为 unsafe 且**使所有后续推测失效**（§3.1）。在「每轮循环里既有下载又做计算」这类常见脚本中，网络步骤会把流水线切成一段段顺序区，实际并行度远低于直觉，作者未量化这种模式下收益的衰减。
6. **分支预测策略是占位实现**：循环继续、条件走 else（§3.1）。对 `if [ -f x ]` 这类守卫密集的脚本，固定走 else 会造成大量无谓推测，直接影响 mis-speculation 的 17% 均值在真实负载上是否恶化。
7. **与作者自述局限的差异**：论文列举的 limitation（IPC/信号/设备文件只阻断不精确检测、mmap I/O、NFS、GPU 伪文件、时间相关脚本、路径别名、应用级锁语义、无 opacity）相当诚实，但仍遗漏两点结构性讨论：(a) **Python 前端适用条件被大幅裁剪**——要求功能全在单个 `main` 内、`subprocess.run` 可语法识别、文件副作用全走外部命令，与「证明通用性」的目标落差明显；(b) **与同批次 [[Incr-OSDI26]] 组合时的语义**未讨论——Incr 缓存并重放命令效果，hS 乱序并回滚效果，两者对「效果是否已提交」的假设直接冲突。

## 关联脉络

- **直接前身**：PaSh（just-in-time 脚本并行化与注解体系的基础设施，hS 复用其脚本重写与 JIT 编译层）、POSH（数据感知 shell 与注解众包）。hS 的核心差别是**取消注解**，改由运行时追踪推断。
- **同族「运行时追踪」路线**：Riker（追踪驱动的增量构建，与 [[Incr-OSDI26]] 同源）、Dozer（把 shell 命令翻译成 Ansible）、Autobash（追踪推断状态增量以检测谓词违例并回滚）。hS 与它们在机制上共享「syscall 追踪 + OverlayFS 隔离」，但目标是提取并行度。
- **推测执行谱系**：线程级推测（TLS）与 `Undo`/系统配置回滚类工作。作者强调 hS 的差异在于**不把整脚本当黑盒应用**，而用 shell 语义把它切成逻辑组件，从而降低追踪量与开销。
- **正交可替换件**：MBOX、Amino（事务性文件系统）、SandFS、ZFS/BTRFS 快照、TotalCOW——都可顶替或增强 OverlayFS，从而缓解 I/O 重负载下的沙箱税。
- **同批次呼应**：[[RT-OSDI26]] 从类型系统侧给流式 shell 建立「stage / stream」语义模型，正是 hS 所需的形式化底座；[[Incr-OSDI26]] 提供跨轮复用的另一半能力；[[UCSan-OSDI26]] 与 [[Spain-OSDI26]] 分别代表「用编译+约束替代执行」与「用证明替代信任」，与 hS 的「用沙箱+回滚替代静态注解」形成对照。
- **概念挂靠**：[[Linux]]（namespace/OverlayFS/seccomp-BPF/kcmp 的来源）、[[Formal-Verification]]（Alloy 有界模型检验用于校验 orchestrator）。
