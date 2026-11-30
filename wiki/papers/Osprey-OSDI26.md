---
type: paper
title: Osprey：利用内容无关性让安全计算的分页变成透明、零误预测的推测执行
full_title: "Osprey: Transparent and Efficient Virtual Memory for Secure Computation"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-liu-yicheng.pdf]]"
source_md: "[[osdi26-liu-yicheng.md]]"
tags: [secure-computation, virtual-memory, speculative-execution, obliviousness, page-fault]
updated: 2026-11-30
---

# Osprey：利用内容无关性让安全计算的分页变成透明、零误预测的推测执行

> **原题**：Osprey: Transparent and Efficient Virtual Memory for Secure Computation

## 核心问题与洞察

安全计算（SC，含 SMPC 与同态加密）是隐私数据分析的核心手段，已被 Google/Meta 的广告产品、临床研究、Web3 钱包采用（§1）。但它有一个硬约束：**密文膨胀**。garbled circuits 下明文 1 bit 占 **16 B**，即 **128×** 膨胀因子；CKKS 下一个 8192 元素的密文（level 0–2）就有**数十 KB**（§2.2）。后果是 SC 分析系统在中等规模数据上就爆内存——Conclave 的作者报告 SMPC「实践中只能扩展到几千条输入记录」（join 场景每方 **30,000 条**）；一旦开始换页，性能就跌到不可用。

已有的两条路都有致命缺陷（§1）：

1. **内存编程（memory programming）**，代表系统 MAGE（OSDI'21）。它利用 SC 的 **input-obliviousness（IO）**——访问模式与输入无关——在运行前静态算出访问序列并生成换页计划。代价是：应用必须用新的 DSL 重写、SC 库要为新后端重写、计划本身可能达**数 GB**（对一个只跑几秒的程序），且**无法在运行时响应内存压力**。
2. **推测执行（speculative execution）**，代表 IO Speculation、3PO。跑一份重复执行来预测未来的访问。若不跳过 I/O，内存翻倍、反而更糟；若用启发式跳过，就会**误预测（misspeculate）**，必须回滚进程状态（例如 3PO 之前的系统靠 re-fork），复杂到「没有任何主流 OS 采用」。

**核心洞察（§1，§3.1）**：SC 的无关性其实有**两个方面**。前人只用了 **IO**（访问模式不随输入变化）；论文指出还有一个被忽略的 **content-obliviousness（CO）**——**在运行时用任意字节覆写密文数据，不改变程序的访问模式**。这一条直接消掉了推测执行的两大开销来源：

- **内存**：既然密文是 CO 的，就可以把所有「纯 CO 页」**从一开始就别名到同一个 4 KiB 物理页**，根本不需要「先映射后丢弃」，因此**永远不会误预测**（不是「很少误预测」，而是构造上不可能预测出程序不会做的访问，§11.1）。
- **CPU**：密文上的密码学运算占主导，可以在推测时**直接跳过这些计算**，只记录它们「本来会访问哪些地址」（`OSPREY_TOUCH`）。这样推测不再是「第二份完整执行」。

值得强调的是论文对「零误预测」的精确化（§11.1）：Osprey 允许**漏掉**访问（注释不完整时，另一线程已把页映射进来导致不再 fault），但不允许**幻影访问**（预测了实际不会发生的访问）——后者在 Osprey 的构造里不可能出现，因为 trace 只来自真实页错误和真实执行的 `OSPREY_TOUCH`。漏掉访问只损失性能，不影响正确性。

## 核心设计

整体结构（图 1）：SC 程序被跑成**两个并发用户态进程**——speculative pass（记录访问）与 programmed pass（据记录管理内存），两者链接同一份轻微改动的 SC 库，并通过共享内存 ring buffer 传递预测。内核侧只有三小块：(1) 转发页错误地址的 **eBPF** 程序；(2) 一个 **124 LoC** 的模块把虚拟页别名到同一物理页；(3) 对 `userfaultfd` 与 `madvise` 的通用扩展。

### 1. CO 分配器（§4）
难点在于**含指针的内存不是 CO**——覆写指针会改变访问模式。因此 CO 数据必须与非 CO 数据物理隔离。现有分配器都不合用：Hoard/tcmalloc/mimalloc 把指针放在空闲块里（即 CO 区内）；jemalloc 虽用 bitmap，但仍依赖 metadata 与 data 在地址空间上相邻。

Osprey 用 **slab 分配器**，但把 **slab data 放 CO 区、slab metadata 放普通内存**。从 metadata 到 data 靠 metadata 里的指针；从 data 到 metadata（`free` 时需要）**不能在 CO 内存里放指针**，于是把 CO 区当作 slab 数组，在普通内存维护一个**并行数组**（每 slab 一个 8 B 指针，未分配为 `nullptr`）。参数：slab **2 MiB**、CO 区 **1 TiB**，于是这个映射数组只有 **4 MiB**，可忽略。论文提到早期版本用哈希表做过同样的事，实测有明显性能损失。

### 2. 让 SC 库可移植的最小改动（§3.2，图 3，表 2）
只需两类标注，且**只在库里改，应用零改动**：
- `std::vector<Bit, COAllocator>` —— 把一个模板参数换成 `COAllocator`，该 `Integer` 的所有 bit 就落在 CO 区，`Bit` 类本身不改。注意 `Integer` 对象自身（含 bit 长度与指向密文的指针）**不是 CO**，仍在普通内存。
- `OSPREY_TOUCH(a, b, res)` —— 密码学函数开头一行。programmed pass 中它什么都不做；speculative pass 中它「触碰参数内存区然后直接 return」，从而跳过整个密码学计算。

栈内存也不是 CO（返回地址是指针），所以非 CO 内存在两份执行间**复制**。作者认为这可以忽略——因为密文主导内存、密码学运算主导 CPU。

### 3. 用页错误做页粒度 trace（§5）
二进制插桩（Pin 式）产生的 trace 过大且太慢，所以 Osprey **只要页粒度**。做法依赖内核的 lazy allocation：首次访问每页触发页错误，从而记录地址。为记录**后续**访问，需要限制同时映射的页数——Osprey 默认用 3PO 的 **microset** 策略（已映射页数达到**window size** 阈值时全部 unmap），这样 trace 天然可解释为「工作集序列」。

两个工程关键点：
- **不改进程切换开销**：不用 `userfaultfd` 抓每次页错误（两次模式切换 + 线程调度太贵），而是用 **eBPF** 挂在页错误处理的 pre-handler 上，把地址与错误信息写进 kernel/user 共享 ring buffer，用户态单独线程异步读取。
- **避免 VMA 爆炸（§5.2.3）**：把每个虚拟页 `mmap` 到同一文件的朴素做法会为每页创建一个 VMA，红黑树查找变慢、元数据内存暴涨。Osprey 用 124 LoC 模块提供 `/dev/aliased`，自定义 `mmap` handler，让整个 CO 区**只用一个 VMA**。

### 4. 副作用隔离（§5.3）
磁盘用 **overlayfs**：speculative pass 看到只读的原始工作目录视图，所有写被重定向到上层。网络对 SMPC 必须隔离，作者的观察是 SMPC 只在三处通信——初始化建连、teardown 断连、以及密文算术/布尔运算中的数据交换。前两处用不带地址范围的 `OSPREY_TOUCH` 跳过；第三处因为计算逻辑中已有 `OSPREY_TOUCH`，天然被跳过。

### 5. programmed pass：key page 同步 + lookahead/lookbehind（§6）
- **同步**：沿用 3PO 的 **key page** 思路——在预测序列上每固定大小的 batch 选一个 key page，保证「下一次访问它必触发页错误」，从而让内存编程器知道执行位置。Osprey 的改动是**先选 key page、再把它的页表项改掉**（3PO 是选未映射页），并用 `userfaultfd` 把逻辑完全放到用户态（3PO 全在内核）。
- **异步换入**：把一批访问拆成「发 I/O 请求」与「等待完成」两步，中间隔 **lookahead** 个 batch，使换入近乎无等待。
- **异步换出**：最初直接用 cgroup 限内存、靠内核 swap，实测是瓶颈——每次内核/用户切换都检查 cgroup 限额，超限就**同步**选页并换出。于是自建两步异步换出，间隔由 **lookbehind** 控制。
- **换出策略（§6.3）**：三档水位 `mem-limit-low / high / max`；`max` 触发 stop-the-world 并立即驱逐所有 CO 页。候选页需满足「驻留时间 ≥ `execnow`」且「未来窗口内不再访问」，优先级 1 是**优先驱逐非脏页**（免写盘），优先级 2 是类 LRU。因为推测窗口有限，**无法用 Belady 最优**——这也是它与 MAGE 的主要策略差距。

### 6. 多线程：MPK 让每个线程独立触发页错误（§7）
两条多线程困境：**fault skipping**（线程 A 先访问触发错误，线程 B 再访问就不 fault，trace 缺失）与 **out-of-order access**（真实访问顺序与 trace 顺序不同，key page 同步失效）。3PO 的解法是把所有线程绑到一个核上串行化——对运行时推测**不可接受**。

Osprey 的两个设计选择天然化解：每线程**独立 CO 区 + 独立 CO 分配器**（保证跨执行的内存布局一致），以及每线程**独立 trace + 独立内存编程器实例**；而 `OSPREY_TOUCH` 让 trace 的收集**不依赖页错误**，从根上把 trace 与线程调度解耦。

真正剩下的问题是同步：页错误是**进程级**的，一个页在一个线程触发后其他线程不再触发。论文的例子很具体——矩阵向量乘里矩阵按行分给各线程但**向量是共享的**，线程 A 选了向量所在页作 key page 并驱逐，线程 B 先访问它、handler 把页映射进来，A 后来访问就不再 fault，A 的内存编程器**永久失步**。解法是把页错误的触发源从 PTE 的存在位换到 **MPK（Memory Protection Keys）位**：每线程分配一个 MPK ID，用 `pkey_mprotect` 把页标成「只对某个线程 fault」。这样即使其他线程把页映射进来，目标线程仍会 fault。论文说这个方案**连单线程情形也用**（提效）。

### 7. 内核扩展（§8，基于 Linux 5.15.0）
三个通用扩展，作者认为可以 mainline：新增 `MADV_RECLAIM`（同步写回指定页并解除映射，绕开 cgroup 记账式的「选页回收」开销）；`userfaultfd` 支持 **PRIVATE_ANON** 段（SHARED 段的写回策略保守、无论脏与否都触发 I/O）；`userfaultfd` 转发 **PROT_NONE 引起的 access violation（SEGV_ACCERR）**，否则 key page 策略无从实现。

## 关键证据

平台：Xeon Gold 5520+ @2.20 GHz，**8×32 GB @4800 MT/s**，swap 在 **4 TB Micron 7450 PRO SSD**（理论读 6,800 MB/s、写 5,300 MB/s）；SMPC 两方各一台服务器，直连 **200 Gbit/s**（实际用量估计 ≤10 Gbit/s）。宿主内存上限 **32 GB**，CO 区 **1 TiB**、slab **2 MiB**、window size 等参数统一见表 1。8 个工作负载：CKKS/SEAL 的 Sum、Statistics、Mat-Vec、Tiled Mat-Mat；EMP-Toolkit（HalfGates）的 Merge Sorted、Full Sort、Loop Join、Mat-Vec。基线与 MAGE 论文一致：**Unbounded**（内存足够）、**OS Swapping**（cgroup 限 32 GB）、**MAGE**（离线计划 + DSL 重写）。

- **相对 OS 虚拟内存**：8 个工作负载**全部**优于 OS 换页，最好情形 **12×**（SEAL 的 Sum / Statistics 这类计算强度低的负载，图 5）。
- **相对 MAGE**：**7/8** 个负载性能相当或更好。CKKS 侧 MAGE 反而更差的主因是其后端每次操作都要**序列化/反序列化 SEAL 密文**——在 tiled matmul 上这部分占 MAGE 总运行时间约 **40%**；Osprey 直接对着 SEAL 库编程，没有这笔开销。唯一 MAGE 更快的负载是 **Sum**（该负载极端内存密集，`madvise` 的开销主导了 Osprey 的总时间；MAGE 全在用户态用 async I/O，绕开了内核 VM 路径）。EMP-Toolkit 侧（MAGE 用自己重写的版本，作者把同样的优化——去虚函数、增大网络缓冲——也应用到基线，使 unbounded 性能差在 **5%** 内）：内存受限下 Osprey 与 MAGE 差距 **< 10%**，这 10% 恰好是「在线 + 有限窗口 vs 离线 Belady」的策略上界。
- **相对 Unbounded**：**6/8** 个负载落在「内存无限」性能的 **60%** 以内。
- **透明度**：每个 SC 库改动 **< 200 LoC**，SC 应用改动 **0 行**（表 2）。「Minimal」集成（只用 CO 分配器 + 副作用隔离）与「Recommended」（再加 `OSPREY_TOUCH`）**运行时性能几乎相同**——说明低门槛接入就能保住性能。
- **注释的价值在 CPU 而非时间（图 9）**：`OSPREY_TOUCH` 使每线程 CPU 占用最多下降 **45%**；EMP-Toolkit 在 Recommended 下每线程 CPU **降到 1 以下**，同时达到 unbounded 性能的 **90%+**、只用约 **30%** 内存。推测本身的 CPU 代价：SEAL/CKKS mat-vec 约为 programmed pass 每线程 CPU 的 **42%**，EMP-Toolkit mat-vec **< 10%**（§11.2）。
- **多线程（图 7、图 8）**：4 线程时相对 OS 的差距扩大到 **16×**（OS 被 I/O 延迟卡住，Osprey 靠预取绕开）。Mat-Vec 随线程数**线性扩展**；Tiled Mat-Mat 在 1/2/4 线程时反而**慢于** OS（该负载计算密集），到 **8 线程**才反超——瓶颈从计算转向内存的临界点。
- **端到端应用（图 6）**：口令复用检测（`pwd`）n = **2²³ = 8,388,608**，unbounded 内存约 **163 GB**；共病分析（`com`）n = **32,768 × 1000**（队列表 32,768 行、诊断表 1000 倍），unbounded 约 **91.9 GB**；两者都被压到 32 GB。`pwd` 达到近 unbounded 性能；`com` 大幅优于 OS——因为它有清晰的分阶段访问模式（先线性扫 ID，再对 valid 位做双调排序，之后只访问大表前 n 行），Osprey 识别出阶段结构并保住有用工作集，而 OS 的替换策略会保留未来不再访问的数据。
- **唯一被排除的负载**：MAGE 的 `binfclayer`。它调用 SC 库的粒度极细（逐 bit），`OSPREY_TOUCH` 调用过于频繁，导致 speculative pass 比 programmed pass 还慢（§9.2）。这条负面结果直接暴露了设计的粒度下界。

## 隐含假设与批判性分析

1. **CO 的正确性依赖「密文覆写不影响访问模式」这一密码学假设，而论文没有验证它**。§3.1 把 CO 当作 SC 的性质直接陈述，§2.1 只说明 CKKS 与 GC 的密文结构。但 CO 的实质要求是：**库中任何依赖密文取值的控制流或索引都不存在**。这对 CKKS 的 level 管理（乘法后 level 递减，level 0 不能再乘，是否需要 bootstrap 是**取决于数据流而非数据值**的，尚可）成立；但对那些在密文上做「提前终止」或「条件跳过」优化的库就不成立。Osprey 没有任何运行时检查或断言来发现 CO 违反——一旦某个库违反，**推测出的 trace 是错的，但系统仍然静默运行**（不会崩，只是性能退化甚至失步）。这是把正确性责任完全推给库作者的典型做法，而 §11.1 只讨论了「漏访问」一种失效模式。
2. **`OSPREY_TOUCH` 的语义对「细粒度库接口」失效**。`binfclayer` 被排除这一事实说明：当调用粒度接近 bit 级时，跳过计算带来的收益被注解开销吃掉。这实际上给 SC 库划定了一个可用性边界——**粗粒度密码学原语（一次加法/乘法作用于整段密文）**。真实生产库（如 MP-SPDZ 的混合协议、TFHE 的门级 bootstrapping）是否落在边界内侧，论文没有测。
3. **「透明」只对应用成立，不对部署成立**。需要自定义内核模块（`/dev/aliased`）、eBPF 程序、以及对 `userfaultfd`/`madvise` 的三处修改。论文说这些「足够通用、可以 mainline」（§8），但**未验证**：没有在未打补丁的内核上给出降级路径，也没有测 mainline 后的兼容性。对一个想在生产里跑 SC 的组织，这意味着 Osprey 目前是一个「自带内核」的方案。
4. **10% 的 MAGE 差距被解释为「策略次优」，但忽略了规划成本**。作者说这 10% 是 Osprey 只能看有限窗口、无法用 Belady 的上界，这个论证对**单次运行**成立。但 MAGE 的离线计划本身可能达 GB 级、且要在运行前把整个访问序列跑一遍（`3PO` 也是一样，speculative pass 必须**先单独跑完**）；Osprey 的推测与执行并发。若把规划时间与计划存储算进端到端，结论会明显偏向 Osprey——论文没有做这个合并对比，是一个错过的强化论证。
5. **SSD 写放大与寿命只在 Discussion 里被定性处理**（§11.3）。作者的两点辩护是「云厂商本来就把本地 NVMe 推荐给 swap 用」和「设计对后端不可知，可换 far memory / CXL」。但评测里换出流量是真实的：32 GB 上限、数百 GB 工作集，意味着每跑一次实验就要写入接近工作集大小的数据。对**反复运行的批处理**场景，这会把 SSD 磨损变成运营成本的主要项，论文没有任何写量统计。
6. **多线程支持的真实性受限于「每线程固定分区」这一前提**（§7 开头）。作者承认理想情况下 SC 应用应让每线程操作固定的输入分区（MAGE 也依赖这一点），Osprey 额外支持「分区部分重叠」。但共享数据的唯一例子就是矩阵向量乘里的那个向量——**没有测真正的细粒度共享写**（例如多个线程更新同一密文累加器）。而每线程独立 CO 区这一设计，本身就让「线程间共享同一个密文对象」变得不可能：这既是确定性的来源，也是表达力的上限。
7. **关于「可行性」的关键外推没有做**。整篇都在「32 GB 内存 / 4 TB SSD」的单机上，把 163 GB 的工作集压进去。若换成真实多方场景（每方各自数百 GB、网络是 WAN），或把 Osprey 与「减少 SC 计算量」的技术（SMCQL、Senate、Conclave 的明文分流）叠加，paging 的占比会变化，1 个数量级的收益可能不再成立。作者在 §10 把 Osprey 定位为与这些技术**互补**，这是诚实的，但也意味着 headline 的 12× 只在「不做计算削减」的路径上有效。

## 关联脉络

- **直系前作与对比基线**：MAGE（OSDI'21，静态内存编程 + DSL，Belady 离线计划，CKKS 后端有序列化开销）、3PO（页错误驱动的远内存预取，全内核实现、推测必须先跑完、要求所有堆访问 oblivious）、IO Speculation（Fraser & Chang，re-fork 回滚的经典代价）。
- **SC 协议与库**：SEAL（CKKS）、EMP-Toolkit（HalfGates 混淆电路，"128× / 16 B per bit" 的数据来源）、MP-SPDZ、TFHE、ABY、ObliVM、Lattigo 等 DSL/框架生态——论文的核心论据正是「生态太碎片化，无法统一到一个 DSL」，因此透明性是必要条件。
- **可叠加的 SC 系统**：SMCQL、Senate、Conclave（把能在单方/明文做的部分剥离出去）、VaultDB（临床多中心 pilot）、Helen、Cerebro、Seabed、Opaque、Weave（OSDI'25 的 oblivious analytics）——它们减少 SC 计算量，Osprey 减少执行这些计算所需的内存。
- **远内存 / 分页系统**：Infiniswap、LEAP、AIFM、Hermit、Carbink、Fastswap 类工作。Osprey 的差异点是**唯一利用 CO 做内存管理的**；`userfaultfd` 的开销问题则与「Limited Access: The truth behind far memory」的结论呼应。
- **机制借用**：MPK 的 in-process 隔离前作 ERIM、Hodor（本文把 MPK 从「隔离」挪用到「每线程独立触发页错误」，是一个新颖的转用）；overlayfs 做推测期的文件系统隔离。
- **概念页**：[[Confidential-Computing]]、[[Memory-Tiering]]、[[Disaggregated-Memory]]、[[CXL]]；与本批次 [[Acumen-OSDI26]] 同为「把密码学性质当作系统优化抓手」，与 [[Incr-OSDI26]]（bolt-on 增量重执行）、[[Mimesys-OSDI26]]（从资源轨迹生成可执行环境）在「用执行历史驱动系统决策」这一点上同源。
