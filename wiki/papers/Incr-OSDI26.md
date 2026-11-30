---
type: paper
title: Incr：以「外挂式增量计算」加速 Shell 程序的重复执行
full_title: "Incr: Faster Re-execution via Bolt-on Incrementalization"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-xie-yizheng.pdf]]"
source_md: "[[osdi26-xie-yizheng.md]]"
tags: [incremental-computation, shell, dependency-tracking, memoization, provenance]
updated: 2026-11-30
---

# Incr：以「外挂式增量计算」加速 Shell 程序的重复执行

> **原题**：Incr: Faster Re-execution via Bolt-on Incrementalization

## 核心问题与洞察

软件开发本质上是增量的：数据科学、机器学习、LLM 辅助的探索式编程都以「改一点、再跑一次」为基本节奏。但大多数执行环境并非增量——哪怕只改一个 flag，脚本也会从头重跑全部计算阶段（§1）。Unix shell 是这种矛盾的极端代表：脚本由大量非透明（opaque）、异构、可能存在隐式依赖的命令组成，单个 `segment.py` 阶段就可能跑十几分钟。

以一个真实的考古象形文字数字化脚本为例（§2，图 2）：脚本依次 `wget`/`unzip`/`mogrify` 缩放、SAM 分割、分类器分类、`awk` 格式化、`sort` 汇总。开发过程中只有 4 次修改（删掉冗余的 mogrify；让 awk 多打印置信度与路径；把 for 循环改为 `find -type f`；新增 tee + plot.py 可视化），但每次修改后整脚本重跑最长需 15 分钟，瓶颈完全被分割与分类阶段占据。

作者指出自动化增量化 shell 有三重困难（§2）：
1. **依赖是隐式且动态的**：`$IMGS` 可能由外部环境变量设定，`plot.py` 通过 `classes.txt` 间接依赖前序所有阶段，Python 阶段还依赖若干已加载的包。
2. **副作用包含瞬时数据流**：`tee` 同时产生「落盘的 `classes.txt`」和「流向 `awk` 的管道流」，后者无法简单跨进程复用。
3. **执行模式各异**：修改 #3 扩大了输入图像集，但循环内命令对未变图像的结果仍可复用；而 `unzip`/`segment.py` 的大产物会让记忆化存储爆炸。

**核心洞察**：不做源码改写、不做手工 `tee` 插桩，而是把增量化「bolt-on」到未修改的 shell 上——首次执行付出较小开销记录依赖与效果，后续重执行只跑真正受影响的阶段，且对**非幂等操作**也保持正确（§1，§3）。关键设计取舍是把所有可观察行为按「可记忆 / 可检测 / 被阻断 / 被忽略 / 超范围」五类划分（表 1），只在可精确保存与精确重放的交集内做复用。

## 核心设计

### 1. 每命令拦截探针（§4，图 3）

Incr 用 `libbash` 把 Bash 的解析子系统暴露为库，解析脚本 AST 后在每个命令调用前插入探针，将 `rm $path` 变换为 `./probe rm $path`（探针覆写 `$0` 指向原命令）。探针粒度是**组件级**而非脚本级，因为动态运行时会在运行时解析子组件，导致读依赖远多于写依赖（引用其 2017 年 PLOS 工作）。

探针只插在「可追踪命令」上：shell 内建命令（以 `compgen -b` 的闭集为准）、函数定义、alias、`&`/`coproc` 后台计算全部跳过；重定向（`>`、`>>`、`<>`、`>|` 及带数字前缀变体）在插桩前被改写成等价的 `dd` 调用。

### 2. 依赖捕获：OverlayFS 半隔离 + seccomp 过滤 syscall（§4）

- **写依赖**：每个命令在 `try` semisolate 中执行（即同批次的 [[Lamprou-Semisolates-OSDI26]]），为每个顶层目录构造 lowerdir（只读）+ upperdir（可写）的 OverlayFS merged view 并 `unshare` 切换到该 root；同时建立 user/pid/mount namespace，阻断信号、共享内存等非文件系统跨进程交互。执行完毕扫描 upperdir 得到修改集并提交回持久文件系统。
- **读依赖**：扫描 upperdir 只能看到写。Incr 只拦截 `fork`、`exec` 与 `strace` 的 `%file` 系统调用集合，用 **seccomp-BPF** 过滤无关 syscall 以降低上下文切换开销。
- **环境依赖**：由于进程启动后环境变量驻留用户态内存、不经 syscall 接口，Incr 只能保守地把全部环境变量与函数声明当作依赖，因此实现了一个**发行版感知的噪声变量过滤器**（当前覆盖 Debian/Ubuntu 中与 session 管理、tty 设置相关的变量）。

### 3. 记忆化与安全复用（§5）

命令以「调用参数 + 环境变量 + stdin 流哈希」为索引。读写依赖刻意采用**不对称表示**：写依赖用内容哈希（从而允许「上游写入但内容相同」时跳过重执行，也能区分同内容覆盖与追加，保证非幂等写正确），读依赖只用 mtime（更便宜），并有一处关键技巧——**应用记忆化写入时不更新文件时间戳**，避免下游误判 mtime 变化。效果侧记忆化 stdout/stderr 副本、退出码、以及 OverlayFS upperdir（其中删除以 whiteout 字符设备 0,0 表示，目录覆盖以 `user.overlay.opaque` 扩展属性表示）。带 `-N` 时会额外检测 clock/network/entropy syscall 并保守禁用相应组件的复用。

### 4. 三项运行时优化（§6）

- **Eager stream processing**：为不破坏 shell 流水线的流式语义，各阶段一有输入即启动，探针在内存中缓冲 stdin 并计算滚动哈希同时转发给真实命令；一旦哈希完成（通常远早于命令算完）即可判定能否复用，若能则 `KILL` 该命令并从断点处输出记忆化结果。中途杀死有文件副作用的命令之所以安全，是因为其效果全被隔离在 upperdir 里，直接丢弃即可。
- **Introspection**：依据历史追踪把「无写依赖」的命令标记为无副作用并跳过隔离；若某次运行中它真的写了文件，Incr 仍正常完成并应用效果，然后撤销该标记、失效缓存条目，下次恢复隔离。同一执行内创建又删除的临时文件（如 `sort` 的溢写文件）视为临时，不计入依赖。
- **Storage compaction**：用 Zstandard 压缩记忆化数据，并记录每个条目使用的压缩级别，使得改动压缩级别不会失效历史数据。

### 5. 可选注解与配置（§7）

Incr 复用 POSH/PaSh/DiSh/Fractal 的众包注解：`stateless` 允许按**内容定义分块**（content-defined chunking）拆分数据流、逐块并行记忆化（日志追加场景只需重算少数块）；`pure` 允许跳过隔离与追踪；`argument-independent` 允许把一次多参数调用语法改写成 `(grep -H 'p' f1 ; grep -H 'p' f2)` 并分别设探针。此外允许开发者通过设置占位环境变量 `INCR` 来禁用某段脚本的增量化或把多条命令合并为单一记忆化单元。

## 关键证据

实验在 CloudLab m510 上进行：8 核 Intel Xeon D-1548 @2.0 GHz、64 GB RAM、256 GB NVMe、10 Gbps、Ubuntu 22.04 / Linux 5.15（§8）。基准取自 Koala 套件并自行构造修改，共 **14 个真实场景、85 个 delta**，涵盖 dpt/bio/dict/ngram/uppercase/unixgame/nginx/weather/covid/spell/poet/image/music/beginner，输入规模从 16 MB（music）到 3.1 GB（spell，5.27 亿词）。

| 维度 | 结果 |
|---|---|
| 重执行加速（无注解，图 4） | 85 次中 69 次加速：平均 **34.2×**、最高 **373.3×**、最低 1.003×；16 次变慢，平均 0.73×、最差 0.15× |
| 加注解后 | 额外平均 **1.46×**（music 最高 **24.40×**），平均加速升至 **38.64×**、最高 **377.65×** |
| 首次执行开销 | 平均 **+101.05%**、最差 +732.45%；注解后降至 **+43.55%** / +278.15% |
| 空间开销 | 缓存平均为输入 **6.05×**，最差 **55.44×**（music，0.87 GB），最好 0.02×（image，0.04 GB）；去掉 music 后平均 2.15× |
| 行为等价 | 标准 Bash 5.2.37 测试套件 10 282 行基准输出中仅差 **3 行（99.9%）** |

- **端到端开发流程（§2）**：dpt 脚本全部重执行总时长从 **1h25m 降到 20m41s（4.1×）**；其中修改 #3（扩大输入集）与 #4（新增可视化）分别达到 **91.2×** 与 **119×**。若用注解跳过 `awk` 依赖追踪还能再快 5%。
- **典型收益来源（§8.1）**：image 基准中仅改后处理逻辑时，复用了 GPT-4o mini 生成的标注，**155.55 s → 1.62 s（96.02×）**。
- **开销来源（§8.1）**：unixgame 由大量短命令组成（如 `tr ' ' '\n'`），最后一次迭代只改第三条命令却要重跑其余八条，固定开销使总时长从 **107.8 s 升到 123.6 s**；music 首轮因追踪 `ffmpeg`/`tar` 的数千次 syscall，从 3.7 s 升到 12.4 s。
- **优化消融（§8.4）**：16 阶段纯流式流水线首次执行 **9m50s → 3m22s（−65.8%）**；20 条纯流命令的流水线在 introspection 生效后 **35 s → 31 s（13%）**；存储压缩平均省 **55.7%** 空间（最高 100.0%），代价是平均 1.9%、最高 9.8% 的运行时劣化（图 6）。
- **注解消融（§8.5）**：`cat|sed|awk|sed|grep` 五阶段流水线追加输入场景，无注解每轮 1m13s，有注解首轮 29 s（2.51×）、后续 6 s（12.17×）；`clang`+`sha256sum` 参数独立场景，有注解 22.0 s 对比无注解 1m48.8 s。

## 隐含假设与批判性分析

1. **「可检测但不可重放」即保守重跑的代价被低估**。`wget`/`curl`/`shuf` 落在 detectable 类（§3），意味着所有网络效应组件默认每次重跑；论文只在 `-N` 之外做了粗粒度处理，未讨论「网络结果稳定但网络不可重放」这一在 CI 与数据流水线中极常见的情形。dpt 示例中 `wget` 之所以可直接复用，恰恰因为它是写入本地文件的（memoizable）效果而非真正的网络语义。
2. **固定开销与短命令结构系统性冲突**。unixgame/music 的变慢不是实现细节而是设计后果：每命令都要付 namespace + OverlayFS mount + seccomp 过滤 + 哈希的固定成本（§8.1）。因此 Incr 的价值与「单阶段计算量 / 阶段数」强正相关——大型 ML/图像/基因组阶段收益极大，而以 `tr`/`cut`/`head` 为主的日志分析脚本可能净负收益。
3. **写依赖用哈希、读依赖用 mtime 的不对称性是可见的语义缺口**。作者宣称「应用记忆化写入时不更新 mtime」来规避误判（§5），但这只在单一 Incr 进程串行应用效果时成立；若在同一工作目录上并行跑多个 Incr 实例，或用户/后台任务在两次运行之间触碰文件却不改内容，mtime 检查会触发不必要的重执行（保守，可接受），而反向情况——内容改变但通过 `touch -d` 等手段回拨 mtime——则会错误复用，论文未给出防御。
4. **环境变量全量依赖 + 分布感知过滤器是可用性妥协**。过滤器只覆盖 Debian/Ubuntu 的 session/tty 变量（§4），在 Alpine、RHEL、Nix（其环境变量随包装层剧烈变化）或容器化开发环境中，false dependency 会显著削弱命中率；作者没有给出跨发行版的命中率数据。
5. **探针无法覆盖 shell 自身语义的边界情况已有实证**。Bash 测试套件中 3 行差异分别来自递归 alias 定义（无法在插桩期解析）与清除 `PATH` 的 execscript 测试（无法定位自身依赖）（§8.3），另有 19 个 parser-error 用例因 `libbash` unparse 与 Bash 的行号/非 UTF-8 转义打印不一致而被列为超范围——即等价性声明的分母本身已被裁剪。
6. **与作者自述局限的差异**：论文列出的 out-of-scope（时序敏感组件、能检测自己身处探针内的组件、RDRAND 播种的非确定性、守护进程、`insmod` 类内核状态修改）被表述为「需要全新思路」；但从系统角度看更现实的威胁是**同批次的 [[hS-OSDI26]] 所示的脚本乱序 / 推测执行**与 [[RT-OSDI26]] 所示的流式 shell 类型化——这些工作若与 Incr 组合，探针假设的「命令串行、效果隔离在 upperdir」前提会与推测执行、并行流水线直接冲突。

## 关联脉络

- **直接依赖的系统**：[[Lamprou-Semisolates-OSDI26]] 提供 `try` semisolate 与 effect isolation 基座，是 Incr 全部隔离语义的来源；[[RT-OSDI26]] 从类型角度刻画流式 shell，与 Incr 的「效果五分法」构成同一问题的两种形式化路径。
- **shell 并行化 / 分发谱系**：PaSh（light-touch 数据并行，提供 `pure`/parallelizability 注解）、POSH（`stateless`/`argument-independent` 注解来源）、DiSh（动态分发）、Fractal（容错分发），Incr 明确把自己定位为「减少跨轮重复工作」而非「压缩单轮延迟」，与其互补而非竞争。
- **对比的相邻领域**：增量计算语言（Adapton、selective memoization）、构建系统（`make`/Ninja/CMake，以及 Riker、fabricate、memoize 这类靠追踪自动推断依赖的构建器）、笔记本（Jupyter、marimo、VizierDB 的 cell 级重执行）、溯源系统（SPADE/PASS）与可复现打包（CDE、ReproZip、Nix、Guix、Docker）。Incr 的差异化在于目标不是「确定性重放」或「跨环境复现」，而是**环境固定、程序变化**下的加速。
- **与同批次工作的张力**：[[hS-OSDI26]] 关心子进程粒度的推测乱序以缩短单轮延迟，Incr 关心跨轮复用；两者都需要精确的进程级依赖与效果模型，但一个要「并行探索」，一个要「历史复用」，组合时的正确性论证目前无人给出。[[UCSan-OSDI26]] 的欠约束执行与 [[Spain-OSDI26]] 的数值证明则分别从「求解/约束」与「可验证性」两端延伸了「shell 计算结果可信吗」这个问题——Incr 的复用结果不附带任何证明，只靠依赖文件校验。
