---
type: paper
title: jwmalloc：为移动设备从零重建并用有界模型检验验证的内存分配器
full_title: "jwmalloc: A Verified Memory Allocator for Mobile Devices"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-wang-jiawei.pdf]]"
source_md: "[[osdi26-wang-jiawei.md]]"
tags: [memory-allocator, mobile, slab-allocator, weak-memory-model, model-checking, tail-latency]
updated: 2026-11-30
---

# jwmalloc：为移动设备从零重建并用有界模型检验验证的内存分配器

> **原题**：jwmalloc: A Verified Memory Allocator for Mobile Devices

## 核心问题与洞察

数据中心里分配器活动约占总 CPU 周期的 **7%**（§1）；在手机上这个比例更高——实测在真实移动负载下，jemalloc 的指令占 Android 全部执行指令的 **8.2%**、HarmonyOS 的 **12.4%**（图 1）。但既有分配器（jemalloc/tcmalloc/mimalloc）都是按服务器/通用场景优化的，与移动负载有**系统性错配**。作者用真实手机 profile 归纳出四个移动特有问题（§2.3）：

1. **频繁的内存重格式化**：按 size class 看，不同时刻活跃的 size class 完全不同，而总占用内存基本平稳（图 2）。分配次数强烈偏向小对象，但分配字节数分布要平得多（图 3）——同一块内存必须在不同 size class 间反复改用途。jemalloc 为压低尾部碎片给每个 size class 选**异构 slab 大小**（图 7），于是 demand 迁移时后端就得反复切分/合并 range（挑战 ①）。
2. **巨大的峰谷摆动**：前后台切换 + 突发交互 + 熄屏空闲，graphics 服务峰值内存超过稳态的 **5×**。而 range 元数据**只增不减**：按历史峰值定容，稳态下仍带大量死元数据。
3. **激进的回收**：服务器回收延迟 5–15 s，移动端常配 **1 s 以内**，会让 range 在未与邻居合并时就被回收。实测符合分代假设：streaming **90% 的页面在 33.55 ms 内被释放**，但超过 **1%** 活过 **3.22 s**。
4. **高线程超订与频繁跨线程 free**：app-market 安装场景里 **742 个线程**跑在 **8 核**上；streaming 多数时间片跨线程 free 低于 20% 但突发可达 **80%**，graphics 这类生产者-消费者架构某些时间片接近 **100%**（图 4、图 6）。粗粒度锁一被抢占，优先级反转会直接让 UI 渲染线程卡在 malloc 上。

设计目标因而是四元的：低 CPU/能耗、有界内存足迹、低尾延迟、以及正确性（§1）。作者的判断是既要又要——**「固定 slab 大小、反过来调 size class」**取代 jemalloc 的「固定 size class、调 slab 大小」，是全文最关键的倒置。

## 核心设计

三层结构（图 10）：frontend 服务 **< 2 KB**，midend 服务 **2–16 KB**（避开 4 KB 粒度在两端都不合适），backend 服务 **16 KB–4 MB**，**> 4 MB** 走系统调用。

### 1. 统一 slab + slab 池（§3.1, §4.1）
所有 size class 的 slab 一律 **4 KB（一个 OS 页）**；不再调 slab 大小，而是**调整 size class 边界**把尾部碎片压到阈值以下。例子：4 KB slab 加 128 B 元数据，512 B 的 size class 会在尾部浪费 384 B（`(4096-128) mod 512`），把 size class 调成 **560 B** 后浪费降到 **48 B**。配套 **slab 池**：清空的 slab 作为线程本地普通内存缓存，可以立刻被**任意** size class 重新初始化——这在异构 slab 下因内存足迹约束根本不可行。池有与 slab 总数成比例的水位线，超出就按 LRU 还给后端。

跨线程 free 沿用 mimalloc 的所有者模型（每 slab 有 local 与 cross 两个 free list），但把 drain 改成 **批量 drain**：cross list 维护「head 相对偏移 + 空闲对象计数」这对可原子共更新字段，周期性 drain 只看计数不动链表，按需 drain 时用一次原子写整体搬走。

### 2. size-class-exact 后端与 closed sibling tree（§3.2, §4.2）
两条策略：**急切切分**（切分出的每个子 range 都恰好是某个 size class），**按需合并**（只有合并结果也恰好是 size class 时才合并）。于是后端维护的 range 集合与 size class 集合**完全重合**，消灭了中间态 range。反例：释放 224 KB 与相邻 24 KB 合并成 248 KB，若 224–256 KB 间无 size class，这个 248 KB 无法直接用，下次 224 KB 请求又要再切。

**closed sibling tree**（定义 2）是 buddy tree 的推广：每节点可有 2 个以上孩子，重量（页数）属于 resolution-R 集合 S(R)，并要求**任意连续兄弟子序列之和也在 S(R)**（即「closed」）。R=3 时最坏 roundup 内部碎片 **25%**，与现代分配器一致；传统 buddy 只能做 R=1，weighted/dual/tertiary buddy 只能到 R=2，Fibonacci buddy 只部分重叠。**MULTI-STEP-SPLIT**（算法 1）用 max-n / min-n 分解把「从 64 页切出 6 页」压缩为一步：直接切成 **8 + 56 页**，而朴素二分要 64→32→16→8 三步且中间态无法满足 56 页请求（图 9 的 256 KB 例子还含 28 KB 请求触发 64→32+32、再 32→28+4 的两级切分）。

**元数据移位（metadata shifting）**（§3.2.3）让每 4 KB 粒度只花 **12 B** 元数据，从而能像 mimalloc 那样用直接数组索引做地址→元数据查找，而不必退到 radix tree（jemalloc/tcmalloc 的做法，且其元数据跨 range 复用、**从不释放**）。技巧：二维树映射到一维数组；内部节点编码进叶节点、消掉父指针；叶层兄弟间跳转靠**由 range 大小与树信息算出的地址偏移**。例：256 KB 树有 64 个元数据节点，32 KB 节点释放时左右兄弟索引为 1 和 6、自身 5，每索引间距 8 节点，故偏移为 `(1-5)×8` 与 `(6-5)×8`。

**ownership transfer**（§4.2.3）：range 被 Nest 与 Knit 共同拥有，两者无法原子地同时获取/释放。协议是分阶段加回滚：`acq_self` 先拿 Nest 再拿 Knit，Knit 失败则回滚 Nest 并在同尺寸上重试有限次，再失败就退到大一号 range（保证非阻塞）；`rel` 失败则把 range 挂到 **deferred list** 交给后台线程或按需 drain。同父节点下所有兄弟的状态被压缩进**单个原子变量**，用 CAS 更新。

### 3. 生命周期感知回收（§3.3, §4.2.4）
策略：range 在没有可合并兄弟时启动倒计时；到期前若有兄弟被释放并与之合并则倒计时**重置**，否则可被回收。核心规则是**优先回收长寿 range 的邻居**，给短命 range 留出被释放并合并的时间（1–5 子区间例子：1、3、5 是 cached，2 长寿、4 短命，应先回收 1）。

实现不靠 per-range 时间戳，而是**双缓冲生命周期跟踪器**：active 与 standby 两个 buffer；新释放/合并的 range 总进 active，分配先查 active 再查 standby；回收线程循环「交换两 buffer → 等待 Δ → 回收 standby 全部 range」。配合水位线做**混合回收**：cached 数超水位时释放线程自己同步回收并唤醒回收线程提前交换以缩短 Δ。后台线程主体是 500 ms 超时的 futex wait（§4.2.4）。

### 4. 非阻塞接口（§3.4）
关键观察：**把罕见但灾难性的阻塞换成短暂且远不那么有害的内存浪费**。每条操作先走 size class 的有界并发 bitmap；bitmap 满/空时回退到加锁的无界双链表；若抢锁失败也**不阻塞**——分配改从其它 size class 取更大 range 再切分，释放则把 range 推到并发单链表后立刻返回，由后续操作完成延迟释放。论文点明这治的是优先级反转（引用火星探路者案例）。
## 关键证据

对比 jemalloc v5.3.0、mimalloc v2.1.8、tcmalloc (gperftools-2.16)，全部默认配置且关闭 profiling（§6）。

- **微基准（图 12）**：平均比 jemalloc 提升 **74%** 性能、分配器侧指令减少约 **82%**；`rptest-8B-1MB-N` 上 jemalloc/mimalloc/tcmalloc 的分配器指令分别是 jwmalloc 的 **32.8× / 2.55× / 1.81×**。仅启用 frontend（jw+jemalloc）已在 `rptest-8B-128B-1` 上快 **24%**、`xmalloc-8B-128B-N` 上快 **4.1×**。跨线程 free 的指令数比 jemalloc 少 **70% 以上**（表 2）。作者也承认 `8B-4KB-10N` 有轻微退化：分配分布贴近 4 KB（统一 slab 主动付的代价）+ 10N 属于微基准里的重度超订。
- **内存足迹（图 13，mstress-10N，含 2 秒 sleep 模拟前后台）**：峰值/稳态 **906 MB / 29 MB**，jemalloc 为 **968 MB / 376 MB**——稳态相差约 **13×**。tcmalloc 默认配置在此负载下几乎不触发回收，mimalloc 的回收集中发生在 sleep **结束之后**。
- **尾延迟（图 14）**：mstress-10N 下 P99.99 为 **1.5 µs**，最好的竞争者是 **5.9 µs**。作者还拆出责任划分：**frontend 决定非尾延迟，backend 主导尾延迟**。
- **真实手机（§6.2，Huawei Mate 70 Pro，HarmonyOS 5.1，8×ARMv8-A，12 GB，两小时场景，每项跑 5 次）**：整机指令数比 jemalloc 少 **10%**、比 mimalloc 少 **13%**；用户态分配相关指令数是 jemalloc 的 **1/3.84**、mimalloc 的 **1/4.79**；内核态分别少 **14% / 12%**。文章阅读与视频播放两个场景下，指令减少 **7%–21%**，CPU 集群功耗降 **5–11%**，LPDDR 功耗降 **2–3%**（表 3），功耗下降主要来自电压频率点下移与线程从小核迁移。
- **生产部署**：**1200 万台**商用设备（手机、平板、手表），稳定运行超 **300 亿用户小时**——这是本论文最有分量的证据，其规模远超一般 OSDI 论文的评测范围。

### 形式化验证（§5）
用 **VSync** 做有界模型检验，在**弱内存模型**下探索测试用例的所有执行，并顺带验证内存安全、无数据竞争、循环终止等通用性质。工程手法三条：组件完全解耦（三层都以标准 malloc/free 接口交互，验证时把下层当普通 C 库、故意跳过验证）；把客户程序切成多个针对性多线程小程序分别覆盖跨线程 free、按需 drain、周期 drain、线程创建销毁；缩小配置常量（后端 bitmap 从 **64** 项减到 **2** 项）而不改逻辑。每个 client **10 分钟内**验证完成。**收益是具体的**：closed sibling tree 的元数据移位设计里，根节点没有兄弟却被某条路径当作有兄弟去访问其状态，导致越界读、只在数据区恰好含特定值时才崩溃——针对性 client 让模型检验器在约 **10 秒**内复现。

## 隐含假设与批判性分析

1. **明确放弃内存安全，且这个取舍有时代窗口**：§2.2 说得很直白——本文只做 performance-oriented allocator，与内存安全机制的集成划为 out of scope。其论证是生态已转向 Rust（Android Rust 代码漏洞密度低 **1000×**）和 ARM **MTE**（约 **2%** 开销）。但如果 MTE 部署慢于预期、或大量第三方 native 库长期停留在 C/C++，那么 jwmalloc 的优势就是「用安全换性能」，而代价早被量化过：Bionic 测试显示 jemalloc 比 Scudo 快达 **4×**。
2. **验证是有界的，而边界之外的角落正是分配器 bug 的栖息地**：作者诚实说明「测试未覆盖的 corner case 不被验证」。验证靠缩小 bitmap（64→2）和简化 client 完成，而位图尺寸、线程数、API 调用次数直接决定并发交错的覆盖度。被验证的是一组**参数化缩小后的**系统，与生产构建不是同一个对象。
3. **4 KB 统一 slab 在小对象上的代价被分散承担**：8 B 对象装进 4 KB slab 意味着**每 slab 上千个对象共享一次 pin**，任何单例存活都会阻止整个 slab 归还——这正是作者批评 mimalloc「每 slab 对象太多放大 partial-slab 持久化」的同一机制；论文没有给出「单个长寿对象钉住 4 KB 的比例」这一敏感度分析。
4. **跨线程 free 的所有者模型与超订的张力**：跨线程 free 把对象还给**分配线程**，在 742 线程 / 8 核的场景下意味着等待一个可能长时间不被调度的所有者。P99.99 = 1.5 µs 是在 mstress 上测的，不是在那 742 线程的真实场景上测的（图 4 只用于论证问题存在）。
5. **回收策略依赖分代假设，而分代假设是经验性的**：整篇的生命周期信号来自「活过拐点的对象大概率长寿」，实测数据（90% 页面 33.55 ms 内释放，1% 活过 3.22 s）支持它，但这只是 graphics 与 streaming 两个负载。对于生命周期双峰分布不明显的工作负载（大型媒体编辑缓存、长驻 JS 堆），倒计时重置机制可能既不省系统调用也不降足迹。
6. **平台耦合度高**：backend 依赖 `madvise` 语义、futex 超时、4 MB root range；midend 复用 backend 元数据空间。好处是省内存，坏处是任何平台页大小变化（如 16 KB 页的 ARM64）都要重新推导全套阈值，论文未讨论。

## 关联脉络

- **直接对手与思想来源**：jemalloc（**1 s 以内的激进回收**与异构 slab 是被批判的基准）、mimalloc（free list sharding、所有者式跨线程 free、直接 map，jwmalloc 沿用并改造其前端）、tcmalloc（rate-based 异步回收，被批为「无时间保证」）；元数据方案对标 mimalloc 的 per-granularity 直接索引。buddy 家族（Knowlton 1965、weighted/dual/tertiary/Fibonacci buddy）是 closed sibling tree 的前身。
- **形式化与验证**：VSync / GenMC 系列（弱内存模型下的无状态模型检验）、Verus、RefinedC（作者指出它们只考虑顺序一致）、RockSalt 一类的系统验证传统。参见 [[Formal-Verification]]。
- **内存安全路线**：Scudo、PartitionAlloc（硬化分配器的性能代价）、ARM **MTE**、HWASAN。参见 [[Memory-Safety]]、[[Memory-Tiering]]。
- **同批次相关**：[[muUSB-OSDI26]] 与本文构成「录制式证据 vs 模型检验证据」的对照；[[Mohabi-OSDI26]] 同样面对「性能与安全怎么换」的取舍，只是把赌注押在 SFI 上；[[LifeLine-OSDI26]]（移动端 GC 的对象-页生命周期对齐）与本文的「生命周期感知回收」是同一个观察——**寿命信号是移动内存管理最有价值的免费信息**——在不同层的两次应用。
