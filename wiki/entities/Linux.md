---
type: entity
title: Linux
kind: system
aliases: ["Linux Kernel", "Linux-Kernel"]
tags: [operating-system, linux-kernel, memory-management, networking, cgroup, static-analysis, cpu-scheduling, page-coloring]
updated: 2026-11-30
---

# Linux

**Linux**（本文主要指 **Linux 内核 / Linux Kernel**）是通用开源宏内核操作系统，支撑了从移动端设备（Android）到云数据中心服务器与容器基础设施的广泛计算负载。其核心子系统涵盖进程调度（如 EEVDF 与 `sched_ext`）、内存管理（如双链表 LRU、MGLRU、`zswap` 与页面分配/压缩）、虚拟文件系统与块 I/O（如 `ext4`、Kyber/BFQ）、网络协议栈（kTCP、`io_uring`、`SO_REUSEPORT_BPF`）、资源隔离（cgroup v2）以及设备驱动框架。

在 **ATC 2026** 收录的系统论文中，Linux 既作为**经验审计与白盒诊断对象**（揭示策略碎片化、MGLRU 回收失衡、跨上下文驱动缺陷与历史架构包袱），也作为**深度改造与消融验证基座**（围绕 TCP 协议栈极速快路径、无磁盘税透明内存压缩与高并发 cgroup 扁平化展开内核扩展）。

更后一批工作中，Linux 的语料规模从 ATC 2026 的 6 篇扩到 OSDI 2026 的 **29 篇**，NSDI 2026 又补 3 篇（[[KrakenGuard-NSDI26]]、[[SketchVision-NSDI26]]、[[FPerf-NSDI26]]），角色进一步分裂为四类：**被白盒测试/在线调优的对象**（CPU 调度器、性能常量、默认页分配器）、**被判定为错误抽象而需要替换的层次**（进程模型、`cfs_quota_us`、page cache、宏内核驱动复用）、**被当作可编程底座复用的子系统**（`sched_ext`/eBPF、LSM、namespace + OverlayFS + seccomp、KVM idle 路径）、以及**被继承的缺陷来源**（驱动与 LSM 带来的 TCB 与兼容性膨胀）。这条分裂线本身就是一个结论：对 Linux 的批评已从「某些策略写错了」升级为「某些抽象本身不该被上层系统继承」。

MLSys 2026 的四篇把对象从内核内部移到内核之上的**策略层**：调频器的跨资源协同（[[CORE-MLSys26]]）、VM 与 NUMA 的放置决策（[[Catur-MLSys26]]）、升级窗口的时长预测（[[Acela-MLSys26]]）与策略上线前的孪生验证（[[CSLE-MLSys26]]）。四者共享一个前提——Linux 及其虚拟化栈已经是稳定底座，真正坏掉的是坐在它上面的策略与控制回路。

---

## 策略与机制：六个子系统的白盒审计与改造

| 论文 | 涉及版本与子系统 | 核心角色 | 关键发现或改造效果 |
|---|---|---|---|
| **[[Qin-OS-Policies-ATC26]]** | Linux 6.6.42 LTS（调度、MM、块 I/O、电源、ext2/ext4） | 策略全景实证与 eBPF 化验证对象 | 审计收录 338 项策略（图 1 计 332 项）；超 200 项无法热替换；MM 占 192 项；THP eBPF 接口开销约 0.7%–1% |
| **[[A2-ATC26]]** | Linux 6.6 源码模型；5.15–6.12 现网验证 | MGLRU 回收失衡诊断与改造对象 | 定位 `in_lru_fault` 放置不对称与 `swappiness` 双门控旁路；主动老化使 8 GB 手机保活 +15.4%、动画卡顿归零 |
| **[[Fourier-CrossContextAPI-ATC26]]** | Linux v6.15（x86 `allyesconfig` 全量 C 文件） | 跨上下文驱动 API 误用静态分析靶标 | 1.5 小时全量扫描检出 39 个未知 bug（35 个合入上游、4 个获 CVE），真阳性率 34%，平均潜伏 10.5 年 |
| **[[Wang-KernelBypassTCP-ATC26]]** | Linux 6.6.17（kTCP、`io_uring`、SLAB、NIC 驱动） | 对比基线与约 10 KLOC 迭代消融载体 | 5 步特性裁剪（消减 49% 差距）+ 6 项设计嫁接（35% 架构 + 16% 实现），将 3.81× 周期差距缩至 3.0% |
| **[[ZswapBoost-ATC26]]** | Linux 5.10（及对比 Linux 6.13 `zswap-IAA`） | 透明内存压缩解耦改造对象 | 将 `zswap_entry` 编入 PTE 剪除红黑树与 swap-cache；`do_swap_page` 延迟降 75.94%，Flink 开销降至 +2.13% |
| **[[XCG-ATC26]]** | Linux v6.7.2（cgroup v2 及其 6 类控制器） | 高并发冷启动隔离扩展对象 | 以 XCG domain 扁平映射 + 延迟释放 + `ioctl` 批量配置解耦控制与配置，容器端到端启动延迟降 56% |

---

## 抽象层检验：进程模型、配额、页缓存与驱动复用

| 论文 | 关系 | 涉及组件/版本 | 核心发现与量化结果 |
|---|---|---|---|
| **[[kSTEP-OSDI26]]** | 内核调度器白盒测试对象 | `kernel/sched/`；v5.15/v6.1/v6.6/v6.12/v6.18/v7.0，x86_64 + arm64 | 调度器 15 年从 15k 涨到 50k LoC，而 LTP 的 CFS 类别只有 **3 个**测试；审计 2020 年以来 **232 个** bug-fix commit：仅 15% 崩溃/挂起、47% 策略错位、**73% 无任何 warning**、45% 潜伏超一年；7 个 bug 各用 ≤20 个事件 / ≤47 LoC 复现，fuzz 多数 1 小时内触发，另发现 4 个未知 bug（含证明 Bug #1 上游修复不完整） |
| **[[Xkernel-OSDI26]]** | 性能常量在线调优对象 | 4 个子系统 **140 个** perf-const（`BLK_MAX_REQUEST_COUNT`、`SHRINK_BATCH`、`MAX_SOFTIRQ_RESTART` 等） | 145 个 sysctl 中 **96 个自 2005 年未变**、**20 个**曾引入 bug、**43 个**有潜在竞态；HDD 上 32→128 读 **7×**/写 **54×**，NVMe 上 32→1 省 **12%** I/O 等待 CPU、吞吐 **1.2×**；装载 **2.7 ms**（KLP 24 ms + 7 分钟生成），但端到端中位延迟 **30.4 ms vs KLP 2.8 ms** |
| **[[Xiao-MobileCPUSched-OSDI26]]** | 调度策略改造 / `sched_ext` 落地 | Android 15 + kernel 6.6，Magic 7（Snapdragon 8 Elite） | 在 RT 与 CFS 之间插入 **VIP 调度类**（3 ms 片 + 按类上限 10/20/120 ms）；冷启动均值 −**14.8%**、前后台混跑响应 −**9.8%–22.8%**；`pick_next_task` 2→**3 µs**；2000 万+ 设备上冷启动异常 −**30.7%**、滑动异常 −**35.7%** |
| **[[vBOIDs-OSDI26]]** | 被批判的调度粒度抽象 | Linux **6.15** 约 2,000 行补丁（`fair.c`/`pelt.c`/`cgroup.c`） | `cfs_quota_us` 只做时间隔离：quota=2.0 的容器可合法地在 **100 核**上跑 **20 ms**；容器跨核迁移率比 MicroVM 高**一个数量级**，Container(Default) 在 **1k RPS** 崩溃时系统 CPU **< 30%**（局部性而非资源瓶颈） |
| **[[Sepia-OSDI26]]** | 宿主默认页分配器改造对象 | Linux 6.6 + CMA；Ice Lake 39 MB / 12 路 LLC | buddy 分配器对 slice/set 不感知：22 MB 工作集违规比 **1.97%**，38 MB 时 **39.3%**，有效容量只剩 **18 MB（LLC 的 46.2%）**；Stride-1 着色提到 **32 MB（82.1%）**，每核吞吐 **+1.51×**，**3.5 核**打满 200 Gbps（原生需 6 核） |
| **[[MwaitSched-OSDI26]]** | guest 内核 idle 路径被重定义为 QoS 信号 | KVM + Linux guest 的 `mwait` idle 路径 | mwait-nop 每秒 **180 万**次退出、`hlt` **1,773** 次、passthrough **0**；一个**完全空闲**的 mwait vCPU 即可把同核尾延迟抬 **3×**；P99 降 **30%–50%**，超卖率 **1.0%→20.3%**（覆盖 3.2M pCPU） |
| **[[Ichnaea-OSDI26]]** | 内存对象观测的替换路线（MPK 取代 `mprotect`） | Linux 6.14 + MPK（16 pkey），Intel Xeon Silver 4316 | `mprotect` 一次受限访问即 **2.2 µs** 再加两次各约 **2 µs**；MPK 改权限约 **50 ns** 且天然 per-thread，一举消除 syscall 窗口/伪共享/原子对象三类丢失源；相对 Intel Pin 快 **12–60×**、相对 `mprotect` tracer 快 **1.3–7×**；PostgreSQL 上快 **26×**；对象独占一页使 1 万对象 RSS 从 **4.2 MiB** 涨到约 **80 MiB** |
| **[[TypeCraft-OSDI26]]** | 内核数据结构剖析对象 | Linux **6.17** perf 生态扩展（类型解析全离线） | `struct rq` 单个类型即占 **>1%** 内核 CPU 周期；MySQL 8.0.44 用 **256 个** server、4 宽 5 深 cgroup 层级模拟混部 |
| **[[USEC-OSDI26]]** | LSM 框架改造 / 策略面收敛对象 | Linux **4.19**（UOS 20），LSM stacking | SELinux **320 模块 / 2.1 MB** 策略 vs USEC **11 模块 / 949 KB**；`open()` 延迟历史上最高 +**87%**；USEC 相对 SELinux 运行开销低 **3.4%–17.1%**（Nginx 4.32% vs 12.04%）；800 万端点生产部署 |
| **[[vBPF-OSDI26]]** | eBPF 子系统的多租户虚拟化 | Linux **6.12** + LLVM 20；内核侧 12k LoC | 原生 eBPF 的全局 hook 惩罚**所有**进程；vBPF 高频操作 **0.258–0.319 µs**（快 **3.7–3.9×**），PostgreSQL 吞吐 **+29%**、Apache 最高 **2.8×**；`task_struct` 10,112 B、`sk_buff` 232 B 的状态捕获分别为 **118.8 ns** 与 **100.9 ns** |
| **[[Rakaia-OSDI26]]** / **[[PeeR-OSDI26]]** / **[[SBB-OSDI26]]** | 内核接收路径与 softirq 的可调度化 | Linux 6.8（约 3,000 行模块 + 60 行补丁）；6.16 + `scx_layered`（约 5,000 行 C）；6.12.20（2,095 行补丁 + 4,343 行运行时） | 三者共同证明「内核路径慢」多来自**调度单元选错**而非内核本身：KCM 的 $T\times C$ socket 爆炸、`ksoftirqd` 不可抢占、`setitimer` 约 **3 µs** vs LAPIC 直投 **50 个周期** |
| **[[Arca-OSDI26]]** | 被整体替换的进程与系统调用模型 | 宿主 KVM；Linux CRIU 为对照 | Linux 进程累积的隐式状态（fd 表、socket 缓冲、共享映射）使 CRIU/Firecracker 快照要**数百毫秒**；Arca 续延捕获恒定 **2.55 µs**、地址空间可小到 **12 KiB**（Linux 进程默认 **2.75 MiB**） |
| **[[muUSB-OSDI26]]** | 驱动复用路线的替代（整块驱动不入 TCB） | Linux **v6.8** USB/xHCI 驱动 + KVM stage-2 fault | 单个 USB audio 驱动 **245K SLoC** + **560K SLoC** 依赖，超过整个 OP-TEE-OS（300K）；stage-2 page fault **0.03 ms/事件** vs stage-1 **0.14 ms**（后者超过 isochronous 间隔）；模板 **15–400 KB**、生成 **56.9 s/模板** |
| **[[Blowfish-OSDI26]]** | MGLRU 的公平性缺陷与改造 | Linux **6.1** + QEMU 8.2.1（宿主约 6,000 行、客户机约 1,700 行 C） | 2 MB folio 聚合 512 个基页、被访问概率天然高 **512×**，于是永远显得最热、swap 反而赶出热的 4 KB 页；Fair MGLRU 改为「2 MB 页逐代增量提升」，依赖 MGLRU 的 ≥3 代结构 |
| **[[Umap-OSDI26]]** | 被替换的 page cache 单机假设 | Linux `page cache`/`kswapd`/`tree_lock` | 迁到 DFS 后（每节点远程带宽 >25 GB/s）FBM 吞吐反掉 **3–10×**；活锁使线程 **90%** 时间 iowait 被调度器误判为死锁杀掉，单次事故损失 **100 核时** |
| **[[Lamprou-Semisolates-OSDI26]]** | 用户态隔离原语的再组合 | Linux **v6.1**（OverlayFS + namespaces + seccomp-BPF 限定的 strace） | 与 Docker v28.4.0 全隔离对照，主张「完全隔离解决不了在真实环境中执行」；暴露 `unprivileged_userns_clone` 等平台依赖 |

其余论文把 Linux 当作**默认实现底座或对照基线**而不构成批判论点：[[DeLFS-OSDI26]] 基于 Linux **6.6.8** 的 F2FS + ScaleCache 重建 LFS（额外内存 ≤1.1 MB，300 次 `git pull` 老化后仍快 **1.96×**）；[[Oxbow-OSDI26]] 在 Linux **6.2** 的 illuFS 上做内核/用户态/计算型 SSD 三方协同；[[muShell-OSDI26]] 以 Linux **6.9** + NixOS 承载 FPGA shell；[[Mimesys-OSDI26]] 在 Linux **5.15**/KVM 上共置 6 个 VM 采集 23 维轨迹；[[hS-OSDI26]]（5.15）、[[RT-OSDI26]]（POSIX shell 建模）、[[TimelockDrive-OSDI26]]、[[UCSan-OSDI26]]（6.5，三个内核版本兼容性实验）、[[Chai-Serverless-Batch-OSDI26]]（5.10 + Spark-on-K8s）分别把 Linux 的 namespace/OverlayFS/`ext4`/文件系统接口当作不变底座。[[SANI-OSDI26]] 与 [[Sereno-OSDI26]] 则明确把自身定位为 CFS/EAS 之上的**算子级/带宽级补充**而非替代。

## 核心发现与子系统演进脉络

### 1. 策略-机制纠缠与可编程接口探索（[[Qin-OS-Policies-ATC26]]、[[A2-ATC26]]）

两篇论文从宏观审计与生产微观故障两个层面，共同揭示了 Linux 内存管理（MM）与跨子系统策略演进的结构性约束：

- **策略碎片化与隐匿常量（[[Qin-OS-Policies-ATC26]]）**：对 Linux 6.6.42 的逐行审计表明，CPU 调度（`sched_class`；后续 Linux 6.12 仅增 2 个 hook 即接入 `sched_ext`）与电源管理（`cpufreq_governor`）具备清晰的策略-机制边界；但内存管理（192/332 项策略）高度碎片化，超 40% 为硬编码常量或静态配置，大量微决策函数与共享状态结构（如 `scan_control`、`file_ra_state`）内联耦合。此外，降低 `vm.dirty_background_ratio` 等局部调优会触发回写风暴，进而干扰 `ext4` `data=ordered` 日志提交并在块层破坏 `kyber_latency_targets` 与 `read_expire` 的延迟保护。作者以声明式 eBPF 接口重塑 THP 压缩与分配（各 5 个 hook），分别以约 1% 与 0.7% 开销实现可编程策略与 LLM 策略演化（分配成功率提升 8 至约 8.5 个百分点）。
- **MGLRU 的控制流门控失灵（[[A2-ATC26]]）**：MGLRU 虽替代传统双链表 LRU，但基于 Linux 6.6 源码的白盒模型（预测准确率超 99%）与超 2 亿用户的现网遥测证实其存在严重回收失衡：缺页分配使冷匿名页因 `in_lru_fault = true` 进入最新代 Gen 3，而 `read()`/`fadvise(WILLNEED)` 加载的热文件页落入 Gen 1；同时 `should_run_aging()` 的代际差检查与 `isolate_folios()` 在最老匿名代为空时的强制类型翻转，使 `swappiness`（即便设为 200）完全失效。`A²` 通过在回收外解耦主动老化（Android 冻结前窗口写 `force_aging` vendor hook 跨 5.15–6.12 落地并 OTA 约 7,000 万台设备；服务器挂载 eBPF 至 `try_to_shrink_lruvec()` 调用 `try_to_inc_max_seq()`），显著降低 UI 卡顿并提升服务器 `fio` 随机读带宽 31.83% 与 `ripgrep` 检索速度 15.75%。

### 2. 解耦历史耦合：网络协议栈、内存压缩与 Cgroup（[[Wang-KernelBypassTCP-ATC26]]、[[ZswapBoost-ATC26]]、[[XCG-ATC26]]）

三项系统构建与性能工程研究集中批判了 Linux 为追求「通用性、后向兼容与磁盘/层次抽象统一」而引入的额外路径税负，并给出了内核内瘦身与解耦范式：

- **内核 TCP 并不必然慢于内核旁路（[[Wang-KernelBypassTCP-ATC26]]）**：针对小消息 RPC，传统认知常将用户态 uTCP（IX、mTCP、TAS）相对于 Linux 6.6.17 的 3.81× 周期优势归功于绕过内核/用户态切换。然而迭代消融表明，通过 `io_uring` 批量提交系统调用仅贡献 **5.63%** 的差距，而移除安全加固（-16.33%）、协议完备性（-12.50%）、通用设备层（-12.14%）、管理观测（-6.31%）与接口特性（-1.82%）的**特性裁剪**就消除了 **49%** 差距；再叠加 `SO_REUSEPORT_BPF` 核/队列/线程 1:1 无共享绑定（-28.13%）、全串行去锁（-6.13%）、缓存行交错对象池（-3.59%）与批量 TX/RX（-6.39%）等约 10 KLOC 改动，Linux kTCP 即可在吞吐与每请求周期（3.74k vs 3.63k cycles/req）上追平最快 uTCP 至 **3.0%（5% 以内）**。`epoll_wait` 忙轮询虽对峰值吞吐增益仅 2.03%，却决定性消除了 NIC 中断合并与 softirq 唤醒尾延迟（20% 负载 p99 降 100×）。
- **剥离 `zswap` 的面向磁盘架构税（[[ZswapBoost-ATC26]]）**：虽然压缩页驻留 DRAM，Linux 5.10 原生 `zswap` 仍依赖 `swap_info_struct` 槽位扫描、`zswap_tree` 红黑树加锁查找与 swap-cache 索引，导致 Flink 换入路径 49.45% 的 CPU 采样耗在 `do_swap_page`（其中近 40% 为纯簿记开销，LZ4 解压仅占 8.78%）。Zswap Boost 将 `zswap_entry` 指针直接编码进 x86-64 非在场 swap PTE，并保留 `MAX_SWAPFILES-1` 跳过槽位与 swap-cache，仅改 21 个核心文件即把 Flink `q0` 换入延迟降低 75.94%；配合异步 `frontswap_ops` 与 Intel IAA 卸载，进一步超越上游 Linux 6.13 `zswap-IAA`（1.8 µs vs 3.1 µs），并在阿里云支撑 130 台物理机（13.75%）下线。
- **消除 Cgroup v2 配置与控制全局锁耦合（[[XCG-ATC26]]）**：在 Serverless 高并发冷启动下，Linux v6.7.2 cgroup v2 将层次化配置与运行时控制耦合在全局 `cgroup_mutex` 与 `css_set` 锁上，导致 200 线程并发启动延迟飙升至单线程的 40 倍。XCG 引入作为混合树叶子节点的 **XCG domain**，以每目录扁平映射、控制器延迟释放与按需初始化、以及合并创建/挂载/限额的 `ioctl` 接口（跳过属性文件生成）替代全局同步，使 `cgroup_mutex` 竞争降低 65%–70%，80 线程 `mkdir` 尾延迟降低超 2.5×，并显著压低 Fn 与 OpenWhisk 的 P99 冷启动延迟。

### 3. 全内核尺度驱动缺陷静态检测（[[Fourier-CrossContextAPI-ATC26]]）

面对 Linux 驱动跨函数、跨文件与异步中断/热插拔上下文的复杂 API 约束（尤其是 DMA 映射与资源生命周期管理），[[Fourier-CrossContextAPI-ATC26]] 基于 Smatch 提出以「参数跨调用复用统计」替代局部 CFG 共现的全局规则挖掘方法，辅以 Union-Find 轻量别名追踪、过半匹配告警与跨文件 Wrapper 迭代发现，在 Linux v6.15 `allyesconfig` 上检出并推动修复 39 个潜伏平均长达 10.5 年的真实内核 bug（35 个补丁合入上游、4 个获 CVE），验证了在庞大内核代码库中无需重量级全局路径敏感指针分析即可高精度发现跨上下文参数一致性缺陷。

### 4. 调度器四问：可测、可调、可语义化、粒度化（[[kSTEP-OSDI26]]、[[Xkernel-OSDI26]]、[[Xiao-MobileCPUSched-OSDI26]]、[[vBOIDs-OSDI26]]）

ATC 2026 的 [[Qin-OS-Policies-ATC26]] 曾把 CPU 调度判为「策略-机制边界最清晰」的子系统（`sched_class` 干净、Linux 6.12 仅加 2 个 hook 即接入 `sched_ext`），并据此把它当作 eBPF 化最乐观的样板。OSDI 2026 用四项工作从四个方向检验了这一乐观判断，结论是**边界清晰 ≠ 行为正确 ≠ 策略可部署**：

- **可测性（[[kSTEP-OSDI26]]）**：调度器 15 年间从 15k 涨到 50k LoC，而 LTP 的 CFS 类别只有 3 个测试；2020 年以来的 232 个 bug-fix commit 中 **73% 不产生任何 warning**、**47% 是实现与意图策略错位**、**45% 在主线潜伏超过一年**。kSTEP 的关键判断是「调度器的输入不是事件序列而是带时间戳的事件序列」，因此只用三个具名噪声源（mock 时钟、把全部中断/RCU/workqueue 重定向到 CPU 0、执行前重置 runqueue/vruntime/负载均衡计数）就换来了逐 tick 确定的重放，而全系统 record-and-replay 反而因为「连噪声一起录」而不稳定。工程代价很低：约 1.5k LoC 内核模块、不改内核源码，靠 `tick_until(predicate)` 在瞬态上精确停住，把「30 天、25 封邮件、未复现」的 Bug #2 压缩到 **20 个事件**。
- **可调性（[[Xkernel-OSDI26]]）**：它把 [[Qin-OS-Policies-ATC26]] 关于「MM 超 40% 策略是硬编码常量」的定量结论推到极致——同一个 `BLK_MAX_REQUEST_COUNT`，在 HDD 上应取 128（读写升 7×/54×）、在 NVMe 上应取 1（省 12% I/O 等待 CPU），单一魔法数字注定次优。Xkernel 的贡献不是「暴露旋钮」而是**把切换原子性单元从函数换成「临界跨度 CS + 安全跨度 SS」**，并首次引入 KLP 不具备的**副作用安全**。但它也自曝了 eBPF 路线的天花板：写内核状态必须由 Xk-runtime 的 `sie_write_kernel` kfunc 完成，用户策略只能读。
- **语义化（[[Xiao-MobileCPUSched-OSDI26]]）**：调度器看不到「用户正在滑动屏幕」这一语义，EAS 依赖 PELT/WALT 历史利用率，对短命交互突发既慢又不准；而 Linux 的优先级继承只覆盖本地 futex/`rt_mutex`，**不覆盖 Binder IPC 与跨 cgroup 边界**。MUSCHED 因此在 RT 与 CFS 之间插入 VIP 类并把成员资格交给用户态（`sched_ext` + eBPF），用「被动继承」补上锁持有者传播与 Binder 传播。它的诚实之处在于记录了**游戏场景收益为负**（帧率无差异、电流与外壳温度略差），从而把适用域限定在「调度确实是瓶颈」的突发式交互上。
- **粒度（[[vBOIDs-OSDI26]]）**：`cfs_quota_us` 只做**时间**隔离、不做**空间**隔离——quota=2.0 的容器可以合法地在 100 核上跑 20 ms 才被 throttle，这种突发放大了伪共享并给邻居带来尾延迟。vBOIDs 把容器暴露给宿主的可调度单元从 500+ 线程压到 N 个 BOID，在 Kubernetes Online Boutique 上把 359 个单元降到 **31 个**，使未绑核的 p95 从 **>4,000 ms** 降到 **<500 ms**。

四项工作的共同方法论是**绕开「商用设备/生产内核不能频繁改」这一部署约束**：kSTEP 与 MUSCHED 都声称「不改内核」（前者靠 mock 时钟 + 模块，后者靠 `sched_ext` + 扩展 bpfloader 绕过 Android 只允许开机加载 eBPF 的限制），Xkernel 靠二进制层面插 indirection。而四者最终都必须回到内核里加东西（kSTEP 的 1.5k LoC 内核模块、MUSCHED 的 kfunc、Xkernel 的 `sie_write_kernel`、vBOIDs 的 2,000 行 `fair.c`/`pelt.c` 补丁），说明「eBPF 是免费逃生门」这一 ATC 2026 隐含预期已被**推翻**。

### 5. 默认分配与布局策略成为一等性能变量（[[Sepia-OSDI26]]、[[Ichnaea-OSDI26]]、[[Blowfish-OSDI26]]、[[Umap-OSDI26]]）

ATC 2026 对 Linux 内存管理的批评集中在**算法层**（MGLRU 的代际门控、`zswap` 的红黑树、cgroup 的全局锁）。OSDI 2026 补上了更底层的一层：**Linux 默认的物理布局与页表操作本身就是性能变量**，且其代价长期被归因错误。

- **布局（[[Sepia-OSDI26]]）**：DDIO「漏 DMA」被长期解释为预留容量不足，Sepia 证明**冲突 miss 才是共同主因**——buddy allocator 把页在 LLC 的 26 个 slice/2048 个 set 上撒得极不均匀，38 MB 工作集（装得进 39 MB LLC）的违规比已达 **39.3%**，有效容量被压到 **18 MB**。页着色的经典技术因此在本届会议复活，但它只有在「着色对象是行为确定的 NIC DMA 页」这一前提下才可行。
- **观测原语（[[Ichnaea-OSDI26]]）**：`mprotect` 的两个致命属性是**慢**（页表项修改 + 跨核 TLB shootdown，约 2 µs）与**全局**（权限对所有线程生效，这是伪共享/原子对象丢失的根源）。MPK 把权限从页表项解耦到 per-core 的 PKRU 寄存器（约 **50 ns**），顺带一次性消除了 5 个根本性丢失源——这是「换一个内核原语，而不是优化旧原语」的范例。
- **回收（[[Blowfish-OSDI26]]）**：MGLRU 的代数模型在混合页大小下失效——2 MB folio 被访问概率高 512×，永远显得最热，导致 swap 反而优先赶出真正热的 4 KB 页。这与 ATC 2026 [[A2-ATC26]] 的 `in_lru_fault` 放置不对称是**同一结构性弱点（代数即热度）的两个不同表现**，两者共同说明 MGLRU 需要一个与页大小/放置路径解耦的热度信号。
- **抽象层错配（[[Umap-OSDI26]]）**：page cache 的贪婪扩张与 `kswapd` 回写建立在「单机单租户直连存储」假设上，迁到 DFS 后吞吐反掉 **3–10×**，且异常全部消失在 kernel page-fault 机制里不可观测——这是「Linux 抽象与部署形态脱节」最昂贵的一个案例（单次活锁事故损失 100 核时）。

### 6. 宏内核边界的五类重新划界（[[Arca-OSDI26]]、[[USEC-OSDI26]]、[[vBPF-OSDI26]]、[[muUSB-OSDI26]]、[[KrakenGuard-NSDI26]]）

- **换掉进程模型（[[Arca-OSDI26]]）**：[[Holmes-ProcessSnapshot-OSDI26|Spice]] 那类工作改进的是「如何快照现有进程」，Arca 则主张「让快照变便宜的唯一办法是换掉进程模型」——去掉 fd 表、把 I/O 变成 effect + continuation，于是续延捕获变成**恒定 2.55 µs** 的单系统调用。但它付出的代价同样结构性：不支持共享内存线程、socket 状态无法干净地装进续延，而这两点恰是现代服务的默认形态。
- **收窄强制边界（[[USEC-OSDI26]]）**：SELinux 的失败不是策略表达力不足，而是「全 mediate」在工程上不可负担（`open()` 曾 +87%，Oracle 直接声明不支持）。USEC 把 MAC 从「以进程为中心、默认拒绝」改成「以资源为中心、未声明即退回 DAC」，用一张编译期能力展开的 hook 位图把运行期开销压到 **3.4%–17.1%** 区间。代价是**静默默认放宽**：未声明的资源完全没有 MAC，而这恰恰是 SELinux 里「可见故障 vs 静默漏洞」的分水岭。
- **虚拟化可编程面（[[vBPF-OSDI26]]）**：原生 eBPF 的 hook 是全局的，一个租户的监控惩罚所有进程；vBPF 借鉴 Linux namespace 惯例做**与 cgroup 正交的层级化命名空间**，把高频操作从 0.258 µs 级的全局惩罚降到租户内可见，PostgreSQL 吞吐 +29%。它同时也给出了与 [[Firecracker]] 的清晰分工：MicroVM 提供「完全不可见」的硬隔离，vBPF 主张「效率 + 受控共享 + 层级审计」。
- **拒绝复用代码（[[muUSB-OSDI26]]）**：面对 245K SLoC 的 Linux USB audio 驱动与 560K SLoC 依赖，μUSB 的判断是「不需要复用驱动代码，只需复用驱动与设备的低层交互事件」——record → lift → replay 三段式，4K SLoC 换来 15–400 KB 的模板（比内核模块小 1–2 个数量级）。这是对 ATC 2026 [[Fourier-CrossContextAPI-ATC26]]「在超大代码库里找 bug」路线的**反向选择**：不是修得更准，而是不让它进 TCB。
- **把权限从 capability 拿回内核（[[KrakenGuard-NSDI26]]）**：前四类都在改「进程/代码放在哪里」，这一类改的是「已在内核里的程序能碰什么」。四条理由都在 Linux 现实中：`CAP_BPF` 无法被 namespace 化，一经授予就能向任意钩子装程序、用 `bpf_probe_read_user` 读任意内存；CVE-2022-42150 用 `bpf_override_return` + `bpf_probe_write_user` 直接完成容器逃逸；CVE-2022-23222 / 2021-4204 / 2020-8835 都是绕过 verifier 后读写内核内存（**过审之后程序不再被沙箱化**）。它也解释了 veth 部署为什么顽固：把容器 XDP 挂到 veth 再靠 iptables 兜底，同一个 UDP echo 服务吞吐掉 40% 以上。KrakenGuard 的代价同样落在 Linux 现实上——helper 模型按内核实现手写，**一个实例绑一个内核版本**；机群已有 N 个程序时，加载新程序要 O(N) 次成对分析（最坏一分钟一次）。

### 7. 跨批次的印证、演进与冲突

- **印证（常量诊断 → 常量手术）**：[[Qin-OS-Policies-ATC26]] 统计出 MM 的 192/332 项策略中「超 40% 是硬编码常量」；[[Xkernel-OSDI26]] 用 145 个 sysctl 中 96 个 17 年未变、20 个引入过 bug 的独立统计复现了同一现象，并给出可运行的手术方案。两篇合起来把「策略-机制分离」从**结构性批评**推进到**可操作机制**。
- **印证（内核并不必然慢）**：ATC 2026 [[Wang-KernelBypassTCP-ATC26]] 用 5 步特性裁剪 + 6 项设计嫁接把内核 TCP 追到 uTCP 的 3.0% 以内；OSDI 2026 [[Rakaia-OSDI26]] 在**完全不改 TCP 语义**的前提下（约 3,000 行模块 + 60 行补丁）用消息级调度消除连接间 HOL，[[PeeR-OSDI26]] 与 [[SBB-OSDI26]] 分别从 softirq 抢占与用户态中断直投两条路补上同类缺口。四篇共同否证了「内核路径必然慢于旁路」这一 2010 年代默认假设。
- **演进（cgroup：扁平化 → 换抽象）**：ATC 2026 [[XCG-ATC26]] 在 cgroup v2 内部做扁平化（`cgroup_mutex` 竞争降 65%–70%、容器启动延迟降 56%）；OSDI 2026 [[vBOIDs-OSDI26]] 判定 `cfs_quota_us` 这个抽象本身无法表达空间隔离，改为在内核新增一等调度实体。这是从「优化现有路径」到「宣布该路径不该被继承」的典型升级。
- **冲突（`sched_ext` 的可部署性）**：ATC 2026 把 `sched_ext` 视为策略可编程性的成功样板；OSDI 2026 [[Xiao-MobileCPUSched-OSDI26]] 记录了它在商用 Android 上的两道硬门槛（bpfloader 只允许开机加载、`BPF_MAP_TYPE_STRUCT_OPS` 只允许更新一次）以及 verifier 对复杂控制流不可扩展，最终仍需自研 kfunc 才能写内核状态。**「不改内核」应被重述为「不需重启/OTA 的内核改动」**。
- **冲突（MicroVM 与容器的调度优劣不是单向的）**：[[vBOIDs-OSDI26]] 一方面证实 MicroVM 的少量长寿 vCPU 在局部性上碾压容器（Container(Default) 1k RPS 崩溃时 CPU 利用率不到 30%），另一方面在扇出更深的 Social Network 上显示容器绑核能到约 **5k RPS** 而 Firecracker 只到 **3k RPS**——固定 vCPU 数在高扇出下变成刚性上限。这修正了「容器调度必然不如 VM」的直觉。

### 8. Linux 的默认值与算术约束成了外部系统的设计标尺

NSDI 2026 的三篇把 Linux 当作**别处的设计约束**而非改造对象，这在本页是第五种角色：
- **默认配置成为「验证是否有意义」的刻度（[[FPerf-NSDI26]]）**：Linux QDisc 默认队列是 1K–10K 包、WAN 交换机每端口数百包，而逐槽位展开的 SMT 编码在 30 个 buffer、容量 50 时就要 200 秒以上，所以既有符号化性能验证**只能用容量 10**——而容量直接改变丢包模式与排队时延，小 buffer 得出的结论可以完全不代表真实行为。这给本页的「默认值」讨论添了一个新用法：默认值是**外部工具可否声称自己有效的下限**，不是调优起点。
- **内核数据面限制反向塑造上层算法（[[SketchVision-NSDI26]]）**：XDP 里没有浮点、没有 `sqrt`/`sin`/`cos`、循环必须静态有界，于是时序→图像的编码把三角函数换成 BPF map 预计算查表、哈希用单轮 MurmurHash3；而 verifier 对状态有界的硬要求又直接决定了「每流状态表」不可行、必须改成共享 sketch（每格 24 bit，per-flow 元数据约 **14 MB / 百万流**）。这是本页前面那条判断的延伸：**内核不仅提供能力，也定义不可行区**。
- **内核内存管理抽象被当成对照基线（[[KrakenGuard-NSDI26]]）**：它把「eBPF 程序只能经 helper/map/输入内存交互」这一内核事实当成可分析性的前提，从而在用户态做穷尽符号执行（Katran 0.98 s），而同一份程序在 `bmc_cache` 的哈希分支上会让 SMT 爆炸（尽管内核 verifier 接受它）——再次说明**verifier 的通过集与分析器的可判定集不是同一个集合**。

这三条给本页前面的判断补了一个新角度：Linux 不仅是「策略写错」「抽象该换」与「路径可弯道超车」的对象，它还向外提供两类**不可谈判的约束**——默认参数定义「结论是否代表真实行为」的最小规模，数据面算术定义上层算法能否落地；两者都不能靠应用层优化绕开。

---

## 策略层：调频协同、放置漂移与运维窗口

内核内部的批判集中在「路径与抽象」，而 MLSys 2026 的四篇指向另一层：**Linux 及其虚拟化栈之上的策略与控制回路**。它们共同发现的是同一件事——策略不是调得不好，而是**被切成了几个互不知情的局部回路**。

### 1. 调频：三个 governor 的对抗性螺旋（[[CORE-MLSys26]]）

Android 的三个调频器各管一段：CPU 走 Energy-Aware Scheduling（按频率无关的利用率估计挑最低可满足频率）、GPU 走 Quickstep（按厂商给的利用率上下阈值升降频）、内存走 interactive governor（按总线利用率调 MIF）。在 Pixel 7 / Pixel 7 Pro（Tensor G2 + Mali-G710 MP7）上共有 18 × 12 × 13 = **2808** 种频率组合。

逐组件隔离实验定位到三处。decode 阶段即使 CPU 固定在 2850 MHz，GPU 平均利用率也只有 **70.9%**，够不到 Quickstep 的目标区间，于是有效频率被压在 424.4 / 411.0 MHz；固定在 848 MHz 能把 TinyLlama 的 TPOT 从 215.1 ms 降到 126.9 ms，而能耗基本不变（402.7 → 396.5 mJ）。最严重的形态是**对抗性螺旋**：降 CPU 频率拖慢 OpenCL runtime 派发，GPU 利用率随之下降、GPU governor 再降频，等待变长又让 CPU 利用率更低；实测 trace 中 GPU 在 250–338 ms 内从 848 分四步降到 510 MHz，最终在 821 ms 触底 151 MHz。

CORE 的解法是离线两阶段搜索：先**钉住** GPU 频率看能耗-延迟真曲线，再在此频率上搜 CPU，内存 governor 保持默认。搜索从 2808 种组合压到平均 14.5 + 30.8 次推理（减少 **374×**）。结果：同等能耗下跨模型平均 TPOT 降 **41.0%**、TTFT 降 **24.8%**；同等延迟下 prefill 与 decode 的 energy-per-token 平均降 **6.9%** 与 **10.3%**；真实 trace 上 TinyLlama 的 TTFT 降 **14.6%**、TPOT 降 **27.8%**、E2E 降 **23.2%**。实现是 2K 行 Python 的 llama.cpp 扩展，作者明确把「进入 OS 原生支持」列为未来方向——也就是说**内核侧至今没有跨资源调频的接口**，这与本页前面「策略-机制边界清晰≠策略可部署」的判断在移动端得到另一侧印证。

### 2. 放置：学习平均，屏蔽尾部（[[Catur-MLSys26]]）

Catur 的对象是 hypervisor 的 NUMA 放置。放错的代价可测：把远程内存比例从 0% 扫到 100%、NUMA 节点 vCPU 过载从 0% 扫到 30%，五个应用（TeraSort、SPECjbb、SPTAG、DBApp、ObjectStore）端到端退化可超过 **30%**，且敏感方向不同——SPTAG 对远程内存敏感、DBApp 反过来。

诊断结果比方法更值得记：生产里的放置决策 **55.03%** 是 no defect、**6.86%** 是 unavoidable defect，只有 **38.11%** 是可区分好坏样本，即超过一半的训练数据不携带梯度。做法因此是「learn the norm, shield the tail」：均值交给 RL（动作空间收缩到四个原语 CoreBestFit / CoreMostIdle / MemBestFit / MemMostIdle，实测覆盖 **98.5%** 的可达状态），尾部交给在状态转移树上做 1–3 步前瞻的投机屏蔽。结果：平均 resource defect 降到 **0.73%**（比最强 hypervisor 启发式低 34–50%），可纠正异常从 222K–383K 降到约 **17K**（13–23×）；而缺防护的 RL 会把 defective VM 率从 4.5% 推到 **19%**。漂移感知的持续学习把全集群重训 784 小时压到 **48 小时**（降 93.9%）。实现约 7,300 行，落点在宿主 hypervisor 而非内核调度器。

### 3. 窗口：把「预测精度」换成「非对称分位数 + 系统目标打分」（[[Acela-MLSys26]]）

Acela 处理软件升级调度：升级与具体服务器绑定，SLO 不是延迟而是「至少 **95%** 的升级要在窗口内完成」；而 Meta 16 个数据中心 5 个月的窗口利用率平均只有 **20–40%**。

它的洞察是把误预测四类分别定价：极端欠预测要走维修与 overflow 流程，温和过预测反而对齐目标，**极端过预测退化成「假设最坏时长」**。于是用分位数梯度提升树而非均值回归，并用一个自定义评分挑模型（过预测率 OPR ≥ 95% 时只看 MAE，否则按 α = 10 惩罚）。结果：窗口利用率提升 **1.25×**，已排升级 +**33%**、已完成 +**41%**、取消率降 **2.4×**；而预测精度上 Acela 的 MAE 反而比对称损失差 **1.2–2.4×**，但**只有分位数损失把 OPR 做到 95%**（三种对称损失都停在约 50%，等于必然违约）。对本页的意义是方法论的：在这类运维决策里「更准的预测」是错的优化目标——它与 [[Xkernel-OSDI26]] 那类「把常量暴露成旋钮」构成两种不同的修补姿势，后者改机制，前者改目标函数。

### 4. 验证：策略上线前必须先有孪生（[[CSLE-MLSys26]]）

CSLE 直面另三篇各自绕开的问题：学到了策略，怎么证明它在真实系统上有效。答案是「仿真—孪生」这对设施：孪生用 Docker 容器（cgroups 限 CPU/内存）+ OVS + Linux bridge / network namespace + VXLAN + NetEm 复刻目标网络，仿真把同一动作压到毫秒级以便学习；平台自带 **15** 个孪生配置、**50** 个以上仿真环境、**34** 个 RL 算法、**4** 个系统辨识算法。监控开销约 **6%** CPU 与 **1%** 内存。

它同时给出一个少见的诚实结论：模型误设会让仿真的**预测性能**敏感，但学到的策略在孪生里的**实际性能**变化很小（Prop. 8.1 与流控用例的实证）；而作者明确写「出于安全与运营原因未在生产环境评估学到的策略」。这与本页前面关于模拟器保真度的方法学批判是同一个问题的两面。

| 论文 | 被改造的策略回路 | Linux 在其中的角色 | 关键量化结果 |
|---|---|---|---|
| [[CORE-MLSys26\|CORE]] | CPU / GPU / 内存三个调频器的跨资源协同 | EAS、Quickstep 与 interactive governor 是改造对象 | 同等能耗下 TPOT 降 41.0%、TTFT 降 24.8%；真实 trace E2E 降 23.2% |
| [[Catur-MLSys26\|Catur]] | VM 到 NUMA 节点的放置决策 | NUMA 拓扑与内存亲和是约束条件 | resource defect 0.73%（低 34–50%）；可纠正异常 13–23× 改善 |
| [[Acela-MLSys26\|Acela]] | 软件升级窗口的时长预算 | 升级对象就是 OS、内核与固件 | 窗口利用率 1.25×；已排 +33%、已完成 +41%、取消率降 2.4× |
| [[CSLE-MLSys26\|CSLE]] | 安全策略的仿真与孪生验证 | 容器、cgroups、bridge/netns/VXLAN/NetEm 构成孪生物理层 | 15 个孪生 / 50+ 仿真 / 34 个 RL 算法；监控开销约 6% CPU、1% 内存 |

## 关联概念与系统

- **核心技术概念**：[[Static-Program-Analysis]]、[[eBPF]]、[[Serverless-Computing]]、[[Fuzzing]]、OS-Policy-Mechanism-Separation、Kernel-Bypass-Networking、Memory-Management、[[Memory-Safety]]、[[Snapshot-Restore]]
- **关键内核组件与相关系统**：MGLRU、ZRAM、Smatch、IX、mTCP、TAS、sched_ext、[[ext4]]、[[RocksDB]]
- **ATC 2026 相关论文**：[[Qin-OS-Policies-ATC26]]、[[A2-ATC26]]、[[Fourier-CrossContextAPI-ATC26]]、[[Wang-KernelBypassTCP-ATC26]]、[[ZswapBoost-ATC26]]、[[XCG-ATC26]]
- **MLSys 2026 相关论文**：[[CORE-MLSys26]]、[[Catur-MLSys26]]、[[Acela-MLSys26]]、[[CSLE-MLSys26]]
- **OSDI 2026 相关论文**：[[kSTEP-OSDI26]]、[[Xkernel-OSDI26]]、[[Xiao-MobileCPUSched-OSDI26]]、[[vBOIDs-OSDI26]]、[[Sepia-OSDI26]]、[[MwaitSched-OSDI26]]、[[Ichnaea-OSDI26]]、[[Blowfish-OSDI26]]、[[USEC-OSDI26]]、[[vBPF-OSDI26]]、[[Arca-OSDI26]]、[[muUSB-OSDI26]]、[[Umap-OSDI26]]、[[TypeCraft-OSDI26]]
