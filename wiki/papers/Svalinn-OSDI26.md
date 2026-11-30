---
type: paper
title: Svalinn：面向多资源瓶颈的模块化过载控制与内存带宽信号量
full_title: "Svalinn: Overload Control in Large-Scale Servers with Multiple Resource Bottlenecks"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-pardeshi.pdf]]"
source_md: "[[osdi26-pardeshi.md]]"
tags: [overload-control, admission-control, memory-bandwidth, tail-latency, aqm]
updated: 2026-11-30
---

# Svalinn：面向多资源瓶颈的模块化过载控制与内存带宽信号量

> **原题**：Svalinn: Overload Control in Large-Scale Servers with Multiple Resource Bottlenecks

## 核心问题与洞察

现代过载控制器把应用二进制当作**单体**、只看聚合性能（端到端延迟、in-flight 请求数、CPU 利用率），作者把这一错误前提命名为 **single-queue fallacy**（§1，§2.1）。真实应用里请求的执行路径是数据相关的：同一个 Memcached 实例，读小 value 是 CPU 密集、读大 value 是内存带宽密集、写热 key 是锁密集。一旦最拥挤的那个资源被打满，聚合信号立刻反映为「服务器满了」，控制器于是削减整体准入，把其它仍然空闲的资源一起搁死。作者的实测是：这一误判最高造成 **83% 的整机吞吐损失**（§1）。

一个 45 物理核的测试床上的量化画像（§2.2，SETUPB）：
- 纯 CPU 请求 $R_{\text{cpu}}$ 单独跑可达 **1M RPS**；纯内存密集请求 $R_{\text{mem}}$ 只有约 **55K RPS**，但它只用 **45 核中的 24 核**就打满了内存带宽（约 180 GB/s）。
- 混合 80% $R_{\text{cpu}}$ / 20% $R_{\text{mem}}$ 时，聚合吞吐在约 **300K RPS** 处封顶。表面看很健康：CPU 利用率 60–90%、内存带宽接近 100%。但真相是 $R_{\text{mem}}$ 打满内存带宽后**在 CPU 上停滞**，把 CPU 周期浪费在 stall 上，于是 CPU 反而成了「假瓶颈」——利用率超线性上升但有效算力下降。
- 若把 $R_{\text{mem}}$ 限制到「恰好打满内存带宽所需的最少核数」（此处 24 核），剩下的核给 $R_{\text{cpu}}$，$R_{\text{cpu}}$ 的 goodput 可提升到 **3×**（图 2 第三列）。

两个被否定的直觉路线（§2.2）：
1. **隔离/拆分二进制**：需要多份部署与扩缩策略，且多数请求类型共享大量代码路径，甚至只是 working set 大小不同；还会引入资源碎片。
2. **抢占式多路复用**（如 Aspen 用户态中断抢占）：实测「只看到上下文切换开销，没有吞吐改善」（图 2 第二列）。问题不是「让多种请求轮流用同一资源」，而是「限制某一类请求对某一特定资源的占用」；抢占无法区分请求类型，也不降低 stall 浪费的周期。
3. **Atropos（任务取消）** 假设拥塞由少数超大请求驱动，本场景不成立，且不控内存带宽。

**核心洞察**：把**吞吐控制**与**延迟控制**彻底分开。吞吐控制是一个信用（credit）池，只优化用户给定的效用函数；延迟控制是分布式的、挂在每个瓶颈上的 AQM 控制器。而内存带宽因为是通过 LOAD/STORE **隐式**访问、没有显式队列，必须先用一个抽象（m_semaphore）把它「显式化」，才能施加 AQM。

## 核心设计

### 1. 效用驱动的信用准入（§3.1，附录 A.1）
服务器维护单一 credit 池，credit 是「允许客户端发一个请求」的令牌；所有请求类型**共用**同一批 credit（不按类型划分）。控制器通过**微实验（micro-experiment）**在线搜索使效用函数最大化的池大小：每个控制周期先做 $\delta^+$（池 $+\delta$），等 $\Delta t_{\text{warmup}}$ 后监测 $\Delta t_{\text{monitor}}$ 的统计；再做 $\delta^-$（池 $-\delta$）同样测一遍；比较 $utility^+$ 与 $utility^-$ 决定下一周期扩或缩。这直接借用 PCC 系拥塞控制的思想——支持**任意凸效用函数**，而不像 Breakwater 那样只看队列时延、也不像 Protego 那样只看 efficiency。

三个工程细节决定了它能否真的工作：
- **重标签（relabeling）**：池变大不保证到达率变大（客户端可能没 backlog），作者用「哪个实验的实测 $reqs_{in}$ 更高」来重标 $utility^+/utility^-$（算法 2 第 19–20 行），否则会把随机波动误归因于池大小。
- **warmup 间隔**：池变更到到达率变化之间存在传播延迟，量级与单请求执行时间相当（例：10 µs RTT ≈ KV 存储几微秒的处理时间），因此必须留出 $\Delta t_{\text{warmup}}$ 才可归因。
- **信用超发（overcommit）**：低中负载下客户端可能攥着 credit 不用，若严格按处理能力发票会导致服务器饿着，故安全超发。
- 实现上控制器是事件驱动状态机、在 worker 请求结束时**内联**执行，无独立控制线程；监测指标含 received/completed/dropped、排队延迟、能耗、内存带宽消耗（§4）。

### 2. m_semaphore：把隐式内存带宽变成显式队列（§3.2，算法 1）
一个**全局单例**信号量，容量 = 允许同时进入「内存密集临界区」的线程数。开发者用 profiling 工具（VTune、HiresPerf、perf、GigiProfiler、LDB）定位内存密集函数，在调用路径上用 `try_wait()` / `wait_if_uncongested()` / `post()` 包起来；拿不到就停在临界区外——于是内存带宽竞争变成一个**有队列的显式资源**，可施加 AQM。

容量本身由 **ε-greedy 多臂老虎机**在线学习，臂 = 可能的并发数：
$$R = \alpha\cdot\frac{\text{membw}_{\text{current}}}{\text{membw}_{\text{max}}} - (1-\alpha)\cdot\frac{\text{cores}_{\text{current}}}{\text{cores}_{\text{max}}}$$
$$R_{\text{avg}}[c] \leftarrow \omega R + (1-\omega)R_{\text{avg}}[c],\quad c_{\text{best}}=\arg\max_i R_{\text{avg}}[i]$$
即「奖励高带宽、惩罚多用核」，从而收敛到**打满带宽所需的最少核数**。默认 $\Delta t_{\text{msem}}=500\,\mu s$、$\alpha=0.7$、$\omega=0.8$、$\varepsilon=0.3$，且探索只在当前最优的**相邻**容量间跳（局部探索，避免并发数剧烈抖动）。作者刻意选 ε-greedy 而非 UCB/Thompson：后者的探索会随时间收敛，在非平稳负载（如 value 大小分布漂移）下会卡在过期的最优解。内存带宽计数来自 Intel PCM，取数被移出请求快路径（Shenango 里改 IOKernel，5–10 µs 周期采样；Go 里绑一个逻辑核每 5 µs 采一次）。

### 3. 每个瓶颈的 AQM 与统一的排队预算（§3.3）
一个请求可能穿过多个瓶颈，因此**不给每个瓶颈单独配置策略**，而给每个请求在入口打一个由 SLO 推导的**排队延迟预算**；沿途每个瓶颈扣掉已排队时间，若剩余预算小于该瓶颈的瞬时排队延迟，就在**入队前**主动丢弃。这要求支持「执行到一半才被丢弃」：客户端可重发到其它副本，或由 sidecar 直接溢出转发；开发者需提供 cleanup 回调（作者引用的数据：151 个流行开源应用中 **76%** 已支持任务取消并有清理 handler）。也可标 `non-droppable` 走高优先级。

### 4. 实现与集成成本（§4）
Shenango 版：吞吐控制器 1815 LoC、m_semaphore 库 961 LoC、IOKernel 改造 631 LoC；应用侧 DataFrame 1462 LoC、RocksDB 1668 LoC、Memcached 1082 LoC、合成应用 812 LoC。**关键数字**：每个应用只需 **4–10 LoC** 来包裹内存密集路径并处理丢弃。Go 版：RPC 库 5696 LoC、SysMon 暴露线程排队延迟 93 LoC、perf goroutine 1502 LoC、m_semaphore 454 LoC。两个运行时（Shenango 代表低延迟环境、Go 代表微服务常见环境）都实现，代码开源。

## 关键证据

测试床：SETUPA = 11 台 CloudLab `xl170`（E5-2640v4 10 核/20 HT @2.4 GHz，64 GB，25 GbE，**约 45 GB/s** 内存带宽，RTT 10 µs，用 18 逻辑核）；SETUPB = 2 台双路 Xeon Gold 6442Y（每路 24 核 @2.6 GHz，128 GB，ConnectX-7 200 Gb/s，**约 180 GB/s**，RTT 40 µs，用 45 逻辑核）。SLO 统一定义为 $5\times(\text{平均服务时间}+\text{平均 RTT})$，取最长请求类型的服务时间。基线：SEDA（按总体 p99 延迟做速率限制）与 Protego（按 lock 队列 + efficiency 的信用控制，最接近的 SOTA）。

| 应用（SETUPA） | 请求混合 | Svalinn 相对基线的 goodput | p99 延迟改善 |
|---|---|---|---|
| 合成 | 50/50 $R_{\text{cpu}}$/$R_{\text{mem}}$ | $R_{\text{cpu}}$ **5.06×**、$R_{\text{mem}}$ 1.60× | $R_{\text{cpu}}$ 5.48×/5.95×，$R_{\text{mem}}$ 2.87×/3.49× |
| RocksDB | 80/20 | $R_{\text{cpu}}$ **7.62×**、$R_{\text{mem}}$ 1.26× | 2.95× / 1.47× |
| DataFrame | 99/1 | $R_{\text{cpu}}$ **3.99×**；高负载下基线的 $R_{\text{mem}}$ goodput 仅为 Svalinn 的 0.67× | $R_{\text{cpu}}$ **42.77×**（vs SEDA）/21.17×（vs Protego） |
| Memcached | 82/9/9（lock/cpu/mem） | 整体 **2.47×**；$R_{\text{cpu}}$ 2.53×、$R_{\text{lock}}$ 2.58× | 13.57× / 1.74× / 17.32× |
| 合成（三瓶颈） | 25/25/50 | 整体 **3.46×**（vs SEDA）/2.50×（vs Protego）；$R_{\text{cpu}}$ 8.71×/4.18× | 2.80× / 1.61× |
| RocksDB（SETUPB） | 80/20 | $R_{\text{cpu}}$ 2.65× | 8.09×/2.58×（vs SEDA）、3.87×/1.71×（vs Protego） |
| Go 合成 | 80/20 | $R_{\text{cpu}}$ 3.21× | 3.25× / 1.85× |

- **饱和并发数很小**：合成负载 6 个并发 $R_{\text{mem}}$ 就吃满 SETUPA 的内存带宽，RocksDB 是 13–14 个，DataFrame 是 7–8 个（图 4、7、8）。这正是 m_semaphore 有效的结构性原因：只需管住个位数并发，就能回收几十个核。
- **过配服务器仍会崩**（图 5–6）：服务器稳态需求 115 kRPS $R_{\text{cpu}}$ + 50 kRPS $R_{\text{mem}}$，容量是 280 kRPS / 60 kRPS，本来就「过配」；在第 1 秒注入 25 kRPS 的 $R_{\text{mem}}$ 突发（总 75 kRPS）后，Protego 的 $R_{\text{cpu}}$ 吞吐从 115 kRPS 掉到 **90 kRPS（−21.7%）**、两类请求各约 **20% 丢弃率**；Svalinn 维持 115 kRPS、丢弃率 **0%**，代价是突发期削掉约 **25%** 的 $R_{\text{mem}}$。同时 Svalinn 在突发窗口外的 $R_{\text{mem}}$ 基线丢弃率约 **5%**（try_wait 采用零队列策略，瞬时不均匀到达即被拒）。
- **多瓶颈同时存在时优势最大**（图 12，附录 B.1）：25/25/50 混合下全局互斥锁在约 **180 kRPS** 先饱和，内存带宽在约 **300 kRPS** 饱和。SEDA 在 180 kRPS 就停止准入，$R_{\text{cpu}}$/$R_{\text{mem}}$ 一起平台化；Protego 靠锁 AQM 撑过第一关，但在 300 kRPS 后被 stall 拖垮；Svalinn 用两套控制器分别守住两道关，整体 goodput 3.46×/2.50×。
- **容量自适应的收敛速度**：三种 $R_{\text{mem}}$ 请求（每核带宽需求约 5000 / 6500 / 9000 MB/s）每 2 秒切换一次，m_semaphore 平均 **50 ms** 收敛到新的最优容量（图 11）。
- **吞吐-丢弃可调**：默认纯吞吐效用下丢弃率达 **19%**，改用带 10% 丢弃上限的效用后实测封顶 **7%**，同时 $R_{\text{cpu}}$/$R_{\text{mem}}$ p99 分别改善 1.52×/1.32×（图 9）——代价是 goodput 只损失 1–3%。
- **丢弃足够快，重试不炸尾延迟**（图 10）：双服务器实验里，Server 1 超载丢弃、客户端重发到 Server 2，端到端尾延迟仍在（放宽到两倍的）SLO 内，甚至低于单机目标；这是因为 m_semaphore 维持零长度队列，超载请求「瞬时失败」而不是先排队再超时。
- **奖励函数经仿真挑选**（附录 B.3–B.4）：在带 3 GB/s 高斯噪声的仿真中，`reward_hardgate` / `reward_softgate` 会收敛到远高于最优的核数（噪声让 0.98 阈值几乎不触发），只有 `reward_simple` 稳定收敛到真值；$\alpha\le 0.3$ 会偏向核数不足，$\alpha\in[0.3,0.9]$ 才在真值处出峰，$\alpha=1.0$ 震荡。

## 隐含假设与批判性分析

1. **需要人工识别并标注「哪段代码是内存密集的」**：作者反复强调只需 4–10 LoC，但那是**给定插入点之后**的代价；识别插入点依赖 VTune/HiresPerf 等离线剖析与开发者判断，且 m_semaphore 是**单例全局共享**的——多个语义不同、最优并发数不同的临界区会互相挤占同一容量。论文的四个应用都只需「一条」注入路径（Memcached/RocksDB 都终止于把 key 拷进响应 buffer 的 memcpy），这类「单一 memcpy 主导」的结构其实是相当友好的特例；对多路内存密集路径（如同时有 hash probe、序列化、压缩）的应用，单例假设会失效。
2. **83% 与 6.51× 是两个不同口径的数字，且最大倍数出现在最有利的混合比**：83% 来自「只跑 $R_{\text{mem}}$」时的聚合吞吐损失，6.51× 来自混合负载。附录 B.5（图 19）自己给出条件：$R_{\text{mem}}$ 占比越高、overload 越深，收益越大；$R_{\text{cpu}}$ 比例升高后内存带宽饱和得更晚，Svalinn 与 Protego 的差距收窄。此外正文里 RocksDB 的 $R_{\text{cpu}}$ goodput 提升标为 **7.62×**，大于摘要的 6.51×——不同应用/指标口径混用，读者需按应用看具体数字。
3. **依赖可控的硬件性能计数器**：m_semaphore 的整个反馈回路建立在 Intel PCM 读内存带宽上。这在裸机 + 独占核（Caladan/Shenango 风格）下成立；在公有云 VM、共享 NUMA、或 AMD/ARM 平台上，带宽计数可能不可用、粒度粗或被邻居噪声污染。论文只在 Intel 平台上验证，且需要改 IOKernel（Shenango）或绑核跑 perf goroutine（Go），这些在托管运行时或容器里都难以复制。
4. **「丢请求」被便宜地定价了**：AQM 在入队前丢弃看似最优，但代价被推给客户端重试或 sidecar 溢出——论文的双服务器实验把 SLO 放宽到两倍才容纳这一次额外跳转。在多副本都接近饱和、或请求有副作用（非幂等写）时，半途丢弃 + cleanup 回调的语义成本远高于论文的假设；`non-droppable` 标记则是把这部分逃逸出控制器，规模一大就退化成「都不许丢」。
5. **效用函数与控制器参数仍需按应用调**：$\Delta t_{\text{warmup}}$/$\Delta t_{\text{monitor}}$ 是唯一随应用变化的参数，但它们的取值直接决定微实验能否测出真实梯度；论文按服务时间与 RTT 设定，未给出选取规则或对错误的敏感性分析。同理 $\varepsilon=0.3$ 这种高探索率会带来持续的容量抖动（每 500 µs 一跳），在延迟极度敏感的负载上可能自伤。
6. **未处理跨机/跨 NUMA 的内存带宽，且增量主要在带宽侧**：论文把「内存带宽」当成一台机器的一个标量。SETUPB 有双路 socket、每路 24 核，但实验只用单 socket；真实服务器上跨 socket 访问会让「最少核数打满带宽」本身变得依赖放置，而 m_semaphore 是进程内单例，对此完全无感。lock 控制器也基本沿用 Protego，因此纯锁竞争场景（Memcached 的 82% $R_{\text{lock}}$）的增益主要仍来自内存带宽侧。作者在结论里承认硬件正走向「大规模核并行 + 复杂非均匀内存与互连拓扑」，但设计里没有对应机制。

## 关联脉络

- **直接前作**：Breakwater [9]（微秒级 RPC 的信用 + 准入，Svalinn 吞吐控制器在其 RPC 层上扩展）、Protego [10]（per-lock AQM + efficiency 驱动的信用池，最接近的基线、也是「每个瓶颈一个 AQM」思想的来源）、SEDA [55]（基于总体延迟的过载控制，single-queue fallacy 的代表）、Homa [38] / SIRD [45]（接收端驱动的包级准入）。
- **被明确否定的路线**：Atropos [23]（定向任务取消，假设「少数巨请求致堵」）、pBox [22]（应用内隔离，但只覆盖显式可见资源且不丢请求）、Perséphone [13]（按服务时间分配核，会把更多核错误地分给内存密集请求从而加剧带宽争用）、Aspen 用户中断抢占 [20]、HostCC [3]（用 Intel MBA 限流核——在本文场景会因「限流后仍在 CPU 上 stall」而适得其反）。
- **资源管理邻域**：Caladan [19]（微秒级干扰隔离的底座）、Shinjuku [30]（微秒级抢占调度）、Sinan/FIRM [47,58]（ML 驱动的 QoS 感知资源管理）、TopFull [43] 与 Rajomon [57]（微服务链路过载控制）。Svalinn 的定位是**单机内、请求粒度、多资源**那一格。
- **同批次相关论文**：[[Sereno-OSDI26]]（移动端 LLM 推理同样受内存带宽争用所困，是「带宽作为一等瓶颈」的另一个战场）、[[ECO-OSDI26]]（仓库级代码效率优化，从源码侧减少无效内存流量，与 m_semaphore 的运行时侧手段互补）、[[SPADE-OSDI26]]（同样在「资源供给变化时如何不牺牲吞吐」这一主题下，但作用在集群层与时间尺度上）、[[MwaitSched-OSDI26]]（idle 与 CPU 利用率的真实代价，呼应本文对「利用率不等于有效算力」的诊断）。
