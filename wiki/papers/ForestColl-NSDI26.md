---
type: paper
title: "ForestColl：为任意异构拓扑生成吞吐最优集合通信调度"
full_title: "ForestColl: Throughput-Optimal Collective Communications on Heterogeneous Network Fabrics"
venue: NSDI
year: 2026
source_pdf: "[[nsdi2026-zhao-liangyu.pdf]]"
source_md: "[[nsdi2026-zhao-liangyu.md]]"
tags: [collective-communication, spanning-tree-packing, schedule-synthesis, heterogeneous-fabric, throughput-optimality]
updated: 2026-11-30
---

# ForestColl：为任意异构拓扑生成吞吐最优集合通信调度

> **原题**：ForestColl: Throughput-Optimal Collective Communications on Heterogeneous Network Fabrics

## 核心问题与洞察

LLM 训练的集合通信已经是主要瓶颈，而运营数据显示这类流量是突发的大象流、**以吞吐为约束**（§1）。问题在于今天的 ML 网络有两重特征：单个网络内部就是异构的，不同平台之间又高度多样。DGX A100 每 GPU 机内 300 GB/s、机间 25 GB/s；MI250 机内 350 GB/s、机间 16 GB/s（§1、图 1）——数量级的落差，且机内一侧前者用 NVSwitch、后者用 GPU 直连，机间一侧的 IB 可以是 fat-tree 也可以是 rail。

在这种拓扑上，静态算法（ring、recursive halving/doubling、Bruck、BlueConnect）的前提全部失效：它们假设网络平坦同构、假设与单个 peer 通信就能打满节点带宽。图 2 给出最直接的例子——ring allgather 里每个 GPU 的广播路径**两次穿过 IB**，所有 GPU 同时广播时 IB 上的总流量接近最优树的 2 倍，而 IB 带宽本就比 NVSwitch 低一个数量级。

动态调度生成器分两族（§2）：step schedule（SCCL、TACCL、TE-CCL、TACOS、BFB、SyCCL）把数据依赖离散成大块、归结为 NP-hard 的 SMT/MILP，规模一大就崩；tree-flow（Blink、MultiTree、TTO）靠树天然维持依赖、可扩展，但树构造是贪心的或限制在单根/特定拓扑，没有最优性保证。作者提出「铁人三项」判据——optimality、generality、scalability，并声称现有方法无人能同时满足。

**核心洞察一**：吞吐最优性由 **throughput bottleneck cut** 决定（§4）。对任意网络割 $S$，割内每个计算节点至少要送一份分片出去，于是

$$T_{comm} \ge \frac{M}{N}\max_{S\subset V,\;S\not\supseteq V_c}\frac{|S\cap V_c|}{B^+(S)} \qquad (\star)$$

取到该比值的割就是瓶颈割。前人惯用的最优性定义 $\frac{M(N-1)}{N}\beta$ 只在「瓶颈是单节点带宽」时成立，而 ML 集群的瓶颈通常落在 scale-out 网络（如多卡机器的 IB 带宽）上。ForestColl 的做法是**证明自己取到了 (⋆) 的右端**，从而把「调度得好不好」变成可证明的命题。

**核心洞察二**（附录 D）：step schedule 在某些拓扑上**根本达不到这个下界**，存在 minimality-or-saturation dilemma。要让瓶颈割时刻饱和，最后一个 chunk 必须由箱内节点直接分发给其余节点（违反最小性，同一 chunk 两次过割）；要满足最小性就得在割内单播，割在这段时间空转。只有当 chunk 可以任意小时才能同时逼近两个要求——而 tree-flow 的送收粒度本来就可以任意小，step schedule 必须给定固定分块比例。这是「为什么必须是 tree-flow」的严格论证，而非经验选择。

## 核心设计

调度形态（§5 问题定义，图 3）：对每个计算节点 $u$ 生成 $k$ 棵以 $u$ 为根的 spanning out-tree $\{T_{u,i}\}$，每棵树占等量带宽 $y$，每次广播 $1/k$ 的分片，$N$ 个根同时广播即完成一次 allgather。关键约束：**树只在计算节点上展开，交换机不进树**，只负责在 GPU 之间提供连接。

1. **最优性二分**（§5.2，算法 1，图 6）：枚举指数级的割不可行，于是加一个源点 $s$，以容量 $x$ 连到每个计算节点；若对**每一个**计算节点 $c$ 都有 $\mathrm{maxflow}(s\to c)=Nx$，则 $x\le x^*$，否则某个割被打爆。二分收敛到足够窄的区间后，用「分母 $\le \min_v B^-(v)$ 的唯一分数 $p/q$」把 $1/x^*$ 精确钉住。
2. **定 $k$ 与 $y$**（§5.2）：树打包算法把每单位容量读作「一棵树」，所以要求 $k=x^*/y$ 与所有 $b_e/y$ 都是整数。取 $y=\gcd(q,\{b_e\})/p$ 同时满足两者，容量按 $y$ 缩放后每个单位容量恰好一棵树。图 5 的例子 $1/x^*=1/b$，于是 $y=\gcd\{b,b,10b\}=b$，容量 $\{b,10b\}$ 变成 $\{1,10\}$，$k=1$。
3. **消除交换机**（§5.3，算法 2，图 7）：改造图论里的 edge splitting——把交换机的入口容量 $(u,w)$ 与出口容量 $(w,t)$ 配对，替换成直连逻辑容量的 $(u,t)$，直到交换机被孤立后删掉。难点是配对不能随意：图 7(b) 的蓝例把瓶颈割 $S^*$ 的出口带宽从 4 砍到 3。因此每次替换前用辅助网络先算 $\gamma$（Theorem 6）＝可以安全替换的最大容量，保证不制造比现有瓶颈更差的割。TACCL/TACOS 也用「无交换机化」，但用预设模式（如 ring）展开，附录 D 的例子上会把最优性做差 **4×**（图 15d）。
4. **建树**（§5.4）：在无交换机的逻辑拓扑上做 spanning out-tree packing（Tarjan / Bérczi–Frank 的结论）。不逐棵构造（$k$ 可能很大），而是按「带容量的树」批量长大：加边时算该边最多能承载多少容量 $\mu$，若 $\mu$ 小于当前树容量就把树拆成 $m-\mu$ 与 $\mu$ 两棵。
5. **fixed-$k$ 降复杂度**（§5.5，表 1）：理论上 $k$ 可线性于链路带宽。表 1 显示 MI250 上 $k=83$ 才到 354 GB/s，但 $k=1$ 已 320、$k=3$ 已 343 GB/s——性能曲线在很小的 $k$ 就已饱和。实践策略：若最优二分给出过大的 $k$，就在 $k<10$ 内扫描。
6. **在网多播/聚合**（§5.6，图 8）：自根向下遍历，删掉因交换机多播而冗余的发送（图 8b→8c）。反直觉的结论是它**不改变最优性**——allgather 里每个 GPU 无论如何要收 $N-1$ 个不同分片，入口带宽才是真瓶颈；多播的价值是把工作从 GPU 卸到交换机、压低总流量。
7. **其他集合操作**（§5.7，图 4）：reduce-scatter 把 out-tree 反向用作 in-tree；allreduce = in-tree 聚合 + out-tree 广播。但简单拼接不保证最优（根可以收发不等量的数据，且 in/out 树之间还能再优化拥塞），严格最优需要附录 G 的线性规划。作者说在所有实测拓扑上拼接已足够，并**假设**在每个计算节点带宽相等的拓扑上总是成立。

一个易被忽略的设计取舍是「每棵树占等量带宽」。这不是化简，而是让树打包的容量语义与图论结论对齐：把一条边容量 $b_e/y$ 读作「这条边能容纳几棵树」，就把「最小化树间拥塞」翻译成了标准的多树打包问题（附录 E 的关键观察：一组树在任意边上最多重叠 $U$ 次，等价于在每条边复制 $U$ 份的重图中边不相交）。代价是放弃非均匀分配可能带来的额外优化空间。

实现（§6.1、附录 C）：调度生成器是约 **1100 行 Java**，maxflow 用 JGraphT 的 push–relabel。并行化瓶颈在树构造阶段那个串行的 $\mu$ 计算，作者借分支预测的思路让线程投机计算后续边的 $\mu$。调度有两种落地方式：编成 MSCCL XML 交给 MSCCL 运行时，或用 MSCCL++ 写自定义 CUDA kernel。

## 关键证据

平台（§6.2–6.3）：2-box AMD MI250（每箱 16 GPU，机内 7× Infinity Fabric 链路各 50 GB/s，8× IB NIC 共 256 GB/s 机间，每 GPU 折算 16 GB/s）与 2-box DGX A100（每箱 8 GPU，NVSwitch 300 GB/s，两 GPU 共享两个 25 GB/s NIC）；大规模用 16× DGX H100（**128× H100**，机内 450 GB/s，8× 50 GB/s IB）。为隔离实现差异，2-box 实验里所有调度（含基线）统一用 MSCCL 执行；128 卡无法用 MSCCL（每个 SM 只能与一个 peer 收发），改用 MSCCL++ 自研 kernel。MI250 上除 16+16 外还测了 8+8——只启用每箱左半 8 张卡，对应混合并行或云上装箱后的真实形态，也是「厂商手调库失效」的最好例子（图 9b/9c 展示了两种形态下生成的树如何不同）。

- **MI250 16+16**（图 10 左）：vs TACCL，1 GB 时 algbw 高 **61%**，1 MB–1 GB 平均高 **36%**；vs Blink+Switch（Blink 补上本文的交换机消除），allreduce 1 GB 快 **16%**、平均 **23%**；对 RCCL 在 1 GB 时基本同级，但 RCCL 的 allgather/reduce-scatter 只有 ring 一种算法、逐跳延迟高，平均落后 **91% 与 87%**。顺带否掉了 Blink「用 allreduce 模拟 allgather」的建议：图 10 里 allgather 普遍比 allreduce 快约 2×。
- **MI250 8+8**（图 10 右）：vs TACCL 1 GB 快 **43%**、平均 **32%**；vs Blink+Switch 快 **36%**；RCCL 因只对满 16 卡的固定拓扑调过参，在此崩塌，ForestColl 在 allgather/reduce-scatter/allreduce 上平均快 **2.98× / 2.86× / 1.40×**。这一格最能说明「为真实拓扑现算」相对「厂商为固定形态手调」的价值。
- **DGX A100 2-box**（图 11）：vs TACCL，1 GB 高 **16%**、1 MB–1 GB 平均高 **53%**；vs NCCL，1 GB 时 allgather/reduce-scatter/allreduce 分别高 **32% / 30% / 26%**，平均值域高 **130% / 85% / 27%**。作者把 NCCL ring 写成 MSCCL XML 复跑，性能与原生 NCCL ring 一致，以此证明差距来自调度而非运行时。
- **128× H100**（图 12a）：vs NCCL，1 GB 时 allgather **+32%**、reduce-scatter **+14%**、allreduce **+25%**；但**小数据量下 NCCL 的 tree 算法在 allreduce 上更好**——作者的建议是运行时按数据量在低延迟调度与 ForestColl 之间切换。
- **FSDP 训练**（图 13，2×DGX A100 = 16 GPU）：Gemma-2-2b、Llama-2-7b、Llama-3-8b 这类小模型计算占比 >88%，迭代时间改善 **<5%**；Gemma-2-27b 降 **14%**，Llama-2-70b 与 Llama-3-119b 各降 **20%**。大模型更吃通信的原因有二：显存限制让 batch 只能开到 1，且 FlashAttention 的计算 kernel 与通信 kernel 抢 SM 导致重叠失效（§6.4）。
- **生成速度与理论吞吐**（§6.5，图 14，表 3）：TACCL 在 A100 上 4 个 box（32 GPU）就撞上 $10^4$ s 时限，ForestColl 不到 1 秒；TACCL 在 >128 GPU 上给不出解，TE-CCL 超不过 2 个 box，SyCCL 超不过 64 GPU。1024 GPU 的调度是唯一能在一小时内产出的（A100 **37 min**、MI250 **38 min**，表 3 拆分为 2.2 s 二分 + 979 s 消交换机 + 1209 s 建树）——但本质是离线一次性的，作者明确按此定位（§3 Limitations）。理论吞吐上一律最优；在复杂 MI250 拓扑上比 MultiTree 高 **50%+**，在较简单的 A100 上则被 MultiTree 追平甚至更快生成。

收益边界很清楚：**只在流量被机间低速链路卡住、且数据量足够大时赢**。1×8 的纯机内场景与 NCCL 持平（图 12b），小消息下 allreduce 输给低延迟的 tree/ring，FSDP 里只要是计算受限的小模型就只有个位数改善。

## 隐含假设与批判性分析

1. **只做吞吐、明确放弃延迟，代价被低估**。§3 Limitations 说延迟交给实现层与低延迟协议解决，但 (⋆) 是完全忽略逐跳开销的流体模型。作者自己在图 12a 里承认小消息下 NCCL tree 更好，并把「运行时按尺寸切换」当成解法——这等于承认 ForestColl 只覆盖了一半的工作区间，而切换点的选择、以及切换本身的抖动都没有测量。
2. **128 卡的数据混入了实现差异**。2-box 实验用统一 MSCCL 执行，是干净的控制变量；但 128× H100 只能用 MSCCL++ 自研 kernel 对 NCCL 原生 kernel，+32%/+25% 中「调度质量」与「kernel 实现质量」无法拆分（§6.3 明说收益同时来自更优调度与优化实现）。全篇最强的一句「跨厂商库」就落在这个混杂口径上。
3. **拓扑被当成静态、精确已知的整数容量图**。附录 E 的两条前提是链路带宽为整数、图必须是 Eulerian（每个节点出入口带宽相等）。真实集群的带宽是浮点、是「实测可达」而非铭牌值，链路会因为共驻作业、PCIe 争抢、拥塞控制而偏离；论文没有任何在线测量或误差敏感性分析——容量图的误差直接决定 $k$ 与 $y$，也就直接决定「最优」这个标签的成色。
4. **allreduce 的最优性只是假设**。§5.7 的原话是「在所有实测拓扑上拼接已足够，并假设在每个节点带宽相等的拓扑上总是成立」。严格最优需要附录 G 的 LP，而论文没有把 LP 解与拼接解做对比。所以「首个给出 allreduce 最优调度」的说法，在工程实现路径上是打了折扣的。
5. **$k$ 的取整引入实际偏离最优**。$k=x^*/y$ 依赖 $\gcd$，可能大得没法实现；论文退到只扫 $k<10$。表 1 的 MI250 数据就是证据：$k=5$ 时 348 GB/s vs 最优 354 GB/s，差 1.7%。量不大，但说明实际交付的调度并非严格最优，而正文的对比叙事仍用「theoretically optimal」。
6. **交换机被简化成理想节点**。MI250 实验里作者**省略了 PCIe 交换机与 IB NIC，直接假设每 GPU 有 16 GB/s 到 IB 交换机**（§6.2.1）。这回避了 PCIe 拓扑（两 GPU 共享两个 NIC 的偏斜）、交换机内部阻塞与 radix 限制、(⋆) 完全无法表达的「交换机背板带宽」约束。对本文的核心算法不是致命问题（瓶颈割的抽象仍成立），但真实部署的最优性会低于论文数字。
7. **没有失败、重配置与多租户**。拓扑变更、链路降级、以及与其他作业共网导致的非均匀可用带宽都不在模型内。作为「每个拓扑跑一次」的离线生成器，这一点可以接受；但当前提被打破时没有回退路径，也没有任何在线重调度机制。
8. **规模上限与训练闭环的分离**。调度生成做到了 1024 GPU，训练收益却只在 2 个 box（16 GPU）的 FSDP 上测量——真实千卡训练的通信/计算比、重叠行为、以及梯度累积下的调度切换压力都未触达。表 3 那 30 多分钟的生成时间在千卡场景是可接受的，但 20% 的迭代改善能否外推到千卡，论文没有证据。
9. **基线是尽力复刻**。Blink 无公开代码，作者按论文实现了单根最优树打包，并把自己的交换机消除借给它做「Blink+Switch」；TACCL 因代码运行时错误只能比 allgather；TE-CCL 与 SyCCL 只比理论值。这些处理相当坦诚，但也意味着除 TACCL（部分）与 NCCL/RCCL 之外，其余对比不是真实系统间的对比。

## 关联脉络

- **集合通信调度谱系**：静态算法（ring、recursive halving/doubling、Bruck、BlueConnect）→ step schedule（SCCL、TACCL、TE-CCL、TACOS、BFB、SyCCL）→ tree-flow（Blink、MultiTree、TTO）→ ForestColl。差别可以浓缩成一句话：前两族优化「每一步发什么」，ForestColl 优化「每棵树占多少带宽」，并把正确答案锁在瓶颈割上。技术族归属见 [[GPU-Collective-Communication]]。
- **与同批工作的对照**：[[HeteCCL-NSDI26]] 同样瞄准异构集群的集合通信调度合成，强调的是建模效率与合成速度；ForestColl 的差异在于给出**闭式的吞吐最优性判据**（瓶颈割）并据此反推树数，把「合成」变成「构造 + 证明」。[[RollPacker-NSDI26]] 处理的是 RL 后训练里 rollout 的长尾气泡，[[Checkmate-NSDI26]] 与 [[MoEvement-NSDI26]] 分别用网络梯度多播与稀疏快照绕开 checkpoint 停顿——三者都属于「让通信不再是等待」，可与本文叠加。
- **上游依赖与下游整合**：调度最终要靠 [[NCCL]] 或 MSCCL++ 这类运行时执行，[[PyTorch]] FSDP 是本文验证训练收益的集成面。作者的立场是「调度生成器 + 现有运行时」的分层，因此与 compute-comm overlap、混合并行（[[Model-Parallelism]]）是正交关系：通信变快后，隐藏通信所需的显存/算力折衷会放松。
- **可复用的判据**：(⋆) 那个「割内节点数 / 割出口带宽」的比值是一把通用尺子，可以直接用来判断任何拓扑的上限——换一个网络设计（rail-only、TopoOpt、光交换），代入割比值就能知道它离自己的理论上限还有多远，不必先实现一个调度。这使该文的方法论价值超出集体通信本身，可迁移到 [[ML-Performance-Modeling]] 与加速器互联的容量规划（参见 [[AMD-CDNA]] 上 MI250 的直连拓扑为何必须靠 7 条 Infinity Fabric 链路堆出机内带宽）。
- **局限的延伸**：本文把「交换机」从优化对象里摘出去（只用它做多播卸载）。当交换机本身具备聚合/多播能力（P4 可编程数据面、SHARP 类在网计算）时，瓶颈割模型需要扩展成「计算节点 + 网络节点」的联合容量问题，这正是 [[In-Network-Computing]] 与本文之间尚未接上的环节。
