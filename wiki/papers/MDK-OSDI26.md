---
type: paper
title: MDK：数据中心内存回收的目标与约束对调，需要一套全新工具
full_title: "MDK: Rethinking the data center memory reclamation problem"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-patel.pdf]]"
source_md: "[[osdi26-patel.md]]"
tags: [memory-reclamation, memory-tiering, miss-ratio-curve, optimal-policy, slo]
updated: 2026-11-30
---

# MDK：数据中心内存回收的目标与约束对调，需要一套全新工具

> **原题**：MDK: Rethinking the data center memory reclamation problem

## 核心问题与洞察

传统页替换问题：**固定内存容量**下最小化 miss ratio（作为应用性能代理）。数据中心的问题**把目标与约束整个对调**了（§1）：目标是「在一台服务器上尽可能多跑 job 以满足 SLO」，而瓶颈是内存，于是系统会**主动**从运行中的 job 回收内存给新 job 腾地方。目标变成**最大化平均内存节省**，约束变成**在每一个时间窗口内维持性能代理不超阈值**。回收出去的页被降级到 CXL 字节可寻址内存、swap 到盘、或压进压缩内存（§2.1）。

这个翻转使三个「基石工具」全部失效，这正是论文的切入点（§2.5）：
1. **OPT 不再最优**。Mattson 的 OPT（固定容量下最小化 miss ratio）与 VMIN（可变容量、立即回收远期复用页）都**不把未来的 promotion rate 当作约束**，因此会把晋升事件**聚集在单个窗口**里。图 4 的 Cassandra（YCSB 50% 读 / 50% 更新、目标 promotion rate 2%）显示 OPT 与 VMIN 在多个窗口越过红线，只有作者定义的 OPP 全程守住。
2. **MRC 不适用**。Mattson 的 MRC 构造依赖**包含性质（inclusion property）**——$C_1 > C_2$ 时大 cache 必含小 cache 的全部元素，因此一次 miss 只对应一个「临界容量」，可单趟算出所有容量的 miss ratio。但回收策略的控制参数不是 cache 容量；更根本的是**内存大小本身随回收而变**，需要与性能代理一起算。
3. **性能代理本身要重新定义**。miss rate 在 OS 里测不准（需要观察每次页访问，遥测给不出重复访问计数）；page fault rate 又忽略硬件异构与总访问量。数据中心因此各自发明代理：Google g-swap 的 **promotion rate**（一个窗口内非强制缺页数 / 该窗口访问过的**唯一页**数，每 **2 分钟**测一次，PTE access bit 扫描即可测得），Meta TMO 的 **PSI**（因资源 stall 损失的算力占比，但依赖系统负载、难用于离线 trace），字节可寻址系统还有 **STAR**（访问次级层的比例，因为没有晋升动作）。作者选用 promotion rate 正是因为它在离线 trace 上易算。

**核心洞察**：「最优回收策略应当把『一个窗口内晋升事件数相对于该窗口唯一访问页数』当作回收时的**一等约束**，而其最优行为是——**尽早回收，使被回收页的未来访问在时间窗口上被摊开而非聚集**」。这一句既是 OPP 的定义，也直接启发了后文的 PAW / PACE。

## 核心设计

MDK 是离线框架，四个组件（§3）：

### 1. MPC：Memory Performance Curve（§3.1）

把 MRC 的坐标轴换掉：y 轴是**平均内存节省**，x 轴是**目标 promotion rate**（两者都由策略控制参数 $R_t$ 驱动，故关系非满射）。论文特意画**散点**而非连线——连线会错误暗示中间的性能值可达。判别形状的方法是关键：**竖直的「悬崖」**代表稍微激进一点就能近乎免费地拿到更多节省（如 Memcached 的 AGE 与 VMIN、MediaWiki）；**水平的平台**代表再怎么放宽约束也换不到节省（如 MediaWiki）。

### 2. OPP：Optimal Performance Proxy 策略（§3.2）

两趟算法。第一趟统计每个窗口 $w$ 的**唯一访问页数** $U_w$；第二趟在每个窗口末尾，回收所有「其下一次访问不会导致 promotion rate 越界」的页：对页 $p$ 在时刻 $t$ 被访问、下次访问落在窗口 $B$，只要 $F_B/U_B \le$ 目标 promotion rate 就回收 $p$，并递增 $F_B$。

表 1 用一个 5 窗口的例子给出为什么 OPT/VMIN 必错：三者的初始缓存都是 $a,b,c$；窗口 T5 里 $a$ 与 $b$ 同时被访问，若两者都被回收，该窗口 promotion rate 就是 **100%**，越过 50% 的目标。OPT 与 VMIN 都回收了 $a$ 和 $b$，而 OPP 只回收 $a$、保留 $b$，另外提前回收了 $c$（$c$ 的下次访问在 T4，不违约）。差别仅在于**是否把未来窗口的容量当作约束**。

### 3. 两条理论性质（§3.3）

类比包含性质，作者定义**逐出决定（eviction decisions）**与**逐出时间（eviction times）**：
- 若参数 $R_2$ 比 $R_1$ 更激进（逐出数更多），则 $E_{R_1}$ 是 $E_{R_2}$ 的**子序列**——$R_1$ 逐出的每一页 $R_2$ 也逐出；
- 若如此，则 $S_{R_1}$ 是 $S_{R_2}$ 的子序列——**连时间也一样**。

有了这两条，对任意一次缺页只需在**临界参数** $R_C$（触发该缺页的最不激进设置）上记录 promotion 与 savings，所有更激进的参数必然经历同一次缺页、且在同一时刻回收同一页，值可直接累加推出。VMIN 满足这两条（它在访问后立即回收，故所有能回收它的参数都在同一时刻回收）。AGE **不满足逐出时间性质**（要等冷却期），因此它的 `AccumulateSavings` 需要自定义递推。

### 4. 单趟生成 MPC（§3.4，Listing 1）

生成器只要求用户实现 5 个策略相关函数：`GetParamSpaceSize`、`GetParamAggressionOrder`、`GetCriticalParam`、`GetMemorySavings`、`AccumulateSavings`。主循环对每次访问求出 $R_C$，只在 $R_C$ 上累加 promotion 与 savings；然后按激进程度排序做**后缀累加**，一次性输出整条 MPC。VMIN 的 `GetCriticalParam` 极简：因为它在访问后立即回收，当前访问的临界参数就是「上次访问到这次访问」的**复用距离**，离线单趟即可得到，不需要未来信息。复杂度线性，而模拟是二次的。

**PACE 的两参数扩展**（§5.4.2，附录 B）：$(P,A)$ 组合之间无法比较激进程度，但 $P$ 与 $A$ **各自**满足性质，故 $E_{(P+1,A)}$ 与 $E_{(P,A+1)}$ 都是 $E_{(P,A)}$ 的子序列——于是 MPC 可化为**后缀和问题的动态规划**，约 **300 行**实现。这点很重要：PACE 的 trace 有**超过 10,000 个**不同的 $(P,A)$ 组合，暴力模拟不可行。

### 5. 三个新策略（§5.4）

- **PAW（Prior Age with Wait，单参数）**：若页的**上次复用距离**（前两次访问间隔）大于阈值 $P$ 且距上次访问已过 **1 分钟**，就回收。1 分钟的等待是为了对「刚被访问过、很可能马上再被访问」的页增加置信度。策略相关函数 < **65 行**。
- **PACE（两参数）**：复用距离 $> P$ 立即回收（学 PAW 的激进）；否则等到距上次访问超过 $A$ 再回收（学 AGE 的保守）。把 $P$ 设为无穷即退化为 AGE，所以**PACE 按设计永不劣于 AGE**——难的是选参数。
- **L-OPP（学习式）**：把回收当作二分类，用 OPP 在目标 promotion rate 2% 下生成的决策打标签，特征为每页**过去 6 个复用距离**，用 YDF 梯度提升树训练（前 80% 训练 / 后 20% 验证），首次访问的页退回 AGE 处理。它不满足两条性质，因此只能在模拟器里跑。

## 关键证据

Trace 采集：Linux 5.10、Intel Xeon E5-2696 + 256 GB，仿照 g-swap 的 kstaled 起内核线程，**每 30 秒**遍历页表、记录被访问页并清 access bit；禁用大页，数据全驻 DRAM。评测用 CloudSuite + DCPerf 的 **8 个**工作负载，基准机为 64 核 AMD EPYC 7B13 + 128 GB（§5.1）。

- **MPC 生成精度与时延（表 2，§5.2）**：与模拟对比，单参数策略比 10 个参数设置、PACE 比 15 个设置，**平均绝对误差均在 1% 以内**（源于取整差异）。速度上比模拟快 **12.5×–208×**，差距来自线性 vs 二次复杂度，且随 trace 中页访问事件数增长而拉大（Memcached 与 TaoBench 事件最多、模拟最慢）。表 2 报的是 OPP——它要两趟扫 trace，耗时是 VMIN 与 AGE 的两倍。
- **OPP 与 VMIN 的差距（图 7，§5.3）**：Cassandra 上 OPP 在 **1%** promotion rate 下就拿到 **40%** 平均内存节省，而 VMIN 即使放宽到 **10%** 也达不到；FeedSim 与 MediaWiki 上 OPP 曲线很平，说明再怎么激进也换不到更多节省（性能天花板）。
- **AGE 的天花板（§5.4.1）**：GraphX 上 AGE 即使最激进也**不超过约 10%** 平均节省（因为它要等够若干窗口才回收）；Memcached 上所有策略都**找不到能把 promotion rate 推过 2.5%** 的参数设置。与 OPP 的巨大差距即是「有充足改进空间」的量化。
- **PAW vs AGE**：在**可预测访问模式**的负载上（GraphX、NGINX、TaoBench，8 个基准中的 4 个）比 AGE 多省 **最多 10%**；但在 Memcached、FeedSim 这类「过去行为不预示未来」的负载上，AGE 的保守反而显著更好。
- **PACE vs AGE**：多数负载在每个 1% promotion rate 区间上提升 **1–4%**；Cassandra 与 GraphX 上最佳配置超出 AGE **8–10%**。注意这是在同一份 trace 上调参与评测的**上界**，作者自己提示过拟合风险。
- **Linux 端到端验证（表 3，§5.4.3）**：以 SSD 作 swap、每 30 秒回收，按离线 MPC 选出 4% promotion rate 阈值；AGE 回收 10 分钟未用的页，PAW 回收复用距离 > 2.5 分钟的页。GraphX PageRank 上 **PAW 比 AGE 多省 4% 内存且无性能损失**，与 MPC 预测一致。但两者实测 promotion rate 约 **1.5%**，明显低于预期的 4%——因为实机跑得比离线 trace 快，窗口边界移位，而 promotion rate 直接依赖应用运行时长。
- **L-OPP（图 8）**：在 DjangoBench 上略优于 AGE、在两个 DCPerf 负载上都优于 PAW，并维持了训练时的 1% promotion rate；但在 TaoBench 与 FeedSim 上，离线模型的低精度导致 promotion rate 反而偏高。

## 隐含假设与批判性分析

1. **整篇论文的核心贡献是「工具」而非「策略」，而工具的效用被一个弱结论支撑**。摘要里唯一端到端的改进是「三个策略相对 SOTA 最多提升 **10%** 平均内存节省」，且这 10% 是**在同一 trace 上调参**的上界（PAW 恰好也是「最多 10%」）。真正的 Linux 端到端数字只有 **4%**（GraphX 单负载）。对于一篇定位为「重思问题」的论文这可以接受，但读者需要清楚：MDK 目前验证的是「能多快多准地画出 MPC」，而不是「能把数据中心内存省下多少」。
2. **promotion rate 作为代理的适用边界被低估**。作者选它是因为离线可算，并给了图 3 的相关性证据（Cassandra 尾延迟随 promotion rate 上升）。但这只证明了相关性、且只在单一负载上；论文自己也指出，若每次缺页代价差异大（压缩内存 vs SSD），promotion rate 就抓不住差异（这正是 Meta 改用 PSI 的理由）。更实际的隐患是 **offline 与 online 的窗口错位**：Linux 验证中实测 promotion rate 1.5% 而目标是 4%，作者归因于运行时快于 trace——这实际上意味着**阈值不可跨环境迁移**，MPC 的结论只能定性使用。
3. **trace 采集丢掉了窗口内的多次访问**。每 30 秒扫一次页表并清 access bit，同一周期内对同页的多次访问只记一次。论文论证 promotion rate 对此「resilient」（只要一个窗口内同页不被多次缺页，而这不太可能）。但这条论证的前提恰好是**回收策略不会把热页踢出去**；对 PAW/PACE 这类「访问后立即回收」的策略，同一窗口内重复缺页的风险明显高于 AGE，论文没有针对这点做专门验证。
4. **两条理论性质把可用的策略族限制得很窄**。AGE 不满足 eviction times 性质，因此需要自定义 `AccumulateSavings`；L-OPP 完全不满足，只能在模拟器里跑。也就是说，「高效生成 MPC」这一核心卖点对**学习式策略不成立**——而学习式恰恰是这个领域最有前景的方向。作者把「多参数推广」明确列为 future work。
5. **单参数控制假设与真实调参实践不符**。框架只支持整数控制参数，所以 OPP 只能生成**整数** promotion rate 的目标点；PACE 需要专门写 300 行 DP 生成器。更进一步，PAW/PACE/AGE 的参数都依赖应用特征，真实部署需要一个**在线 tuner** 先观测特征再设参数——论文在 §5.4.2 与 §5.4.3 两处都承认这点并留作未来工作，等于承认当前的「策略」还不能直接落地。
6. **问题空间被大幅收窄以换取可处理性**。固定采用「平均内存节省 + promotion rate」这一组合，而 §2.3 提到的**尾部内存用量**（95 分位）、页面迁移流量最小化等其他目标都只是讨论。更关键的是，论文把集群调度器与节点回收解耦，并引用 Google「节省需持续至少 **5 分钟**才有效」作为理由——但 MPC 本身并不建模这个持续时间约束，而它是决定「省下的内存能否真的换来新 job」的关键。
7. **VMIN 作为「最优」对照被比较得过于容易**。VMIN 是 1976 年的可变空间最优算法，天然不感知窗口。用 VMIN 而非更强的时间窗口感知上界来衬托 OPP，会略微放大 OPP 的优势幅度。论文没有讨论「在窗口约束下是否存在比 OPP 更优的策略」这一方向（OPP 的最优性有附录 C 的证明，但证明针对的是它自己定义的问题）。

## 关联脉络

- **传统页替换与最优策略**：Belady **OPT**（固定容量最小化 miss ratio）、**VMIN**（Prieve & Fabry，可变容量最优）、**working set** 模型（Denning）与其后继（含「用统计预见击败 OPT」的 ASM 类工作）、**S3FIFO**（用 OPT 得出「小 cache 下多数对象只被访问一次」的结论——本文借用此论证 OPT 作为工具的价值）。
- **MRC 构造谱系**：Mattson 的包含性质与 log-linear 算法、**SHARDS**（近似 MRC，本文在 OPP 与 PAW 里间接依赖 MRC 思路）、**KOSMO**、**AET**、**Counter Stacks**、以及 Cliffhanger / MemShare / OSCA 这类用 MRC 在线调参的系统。MDK 的定位是「MRC 在数据中心回收问题上的类比物」，且生成的是**精确** MPC（近似化留作未来工作）。
- **工业回收系统与代理指标**：Google **g-swap**（promotion rate，2 分钟窗口，AGE/working set 近似——本文主要对照对象）、Meta **TMO / Senpai**（PSI，10 秒窗口，基于 LRU 位置回收）、**TPP**（CXL 分级内存的透明页放置，STAR 指标）、**Pond**（CXL 内存池）、**Midas**（应用自管软状态的内存收割）、**Take it to the limit**（峰值预测驱动的超分）。
- **同届相关论文**：[[OBASE-OSDI26]]（对象级地址空间工程改进内存分级）、[[LiteSwitch-OSDI26]]（亚微秒 CXL 停顿）、[[RamRyder-OSDI26]] 与 [[Blowfish-OSDI26]]（弹性内存池化）、[[LAH-OSDI26]] 与 [[Merlin-OSDI26]]（缓存逐出策略的学习增强与细粒度刻画——与本文「从最优策略反推启发式」的方法论直接可比）、[[Duhu-OSDI26]]（分离式内存）。实体页可参 [[Memory-Tiering]]、[[CXL]]、[[Redis]] 与 [[Memtis]]。
