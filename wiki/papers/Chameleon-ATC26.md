---
type: paper
title: Chameleon：面向分离式虚拟机的自适应内存超卖框架
full_title: "Chameleon: Adaptive Memory Overcommitment for Disaggregated Virtual Machines"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857025.pdf]]"
source_md: "[[3828523.3857025.md]]"
tags: [memory-overcommitment, disaggregated-memory, mTHP, virtualization, EPT, hot-bloat]
updated: 2026-11-29
---

# Chameleon：面向分离式虚拟机的自适应内存超卖框架

> **原题**：Chameleon: Adaptive Memory Overcommitment for Disaggregated Virtual Machines

## 核心问题与洞察

在引入 RDMA 远端内存池或 CXL 内存扩展的分离式内存（[[Disaggregated-Memory]]）虚拟化环境中，云平台可通过冷内存超卖（cold-memory overcommitment）将已分配但长期不活跃的客户机页面换出至远端内存，从而释放本地 DRAM 并在多虚拟机间动态再平衡。然而，现有面向虚拟机的内存超卖机制在冷内存回收场景下受限于两大核心瓶颈（§1、§3）：

1. **页面管理粒度困境（Page-Granularity Dilemma）**：
   - 维持 2 MB 透明大页（[[THP]]）虽能保持地址翻译效率，但会引发严重的**热膨胀（hot bloat）**：少数热点 4 KB 子页会拖累整个 2 MB 大页被判定为热点，阻碍其中大量冷子页被回收。
   - 现有缓解方案（如 [[Memtis]]、[[HugeScope]]）将热膨胀大页直接拆分为 4 KB 基础页，但在虚拟机换入/换出循环中会引发严重的 GPA 连续性退化（§3.1，图 2a）：独立换入的 4 KB 页被客户机分配器分散放置在任意空闲物理帧上，导致 Memcached、Graph500 BFS 和 602.gcc_s 的 4 KB 页比例分别激增 26.1×、18.7× 和 16.8×。这不仅削弱了 TLB 覆盖范围和二维页表遍历局部性，还令 swap 控制路径承受每页锁竞争（如匿名反向映射锁、swap-cluster 锁、页表锁），使 Memcached 的换出/换入吞吐相比 512 KB mTHP 分别下降 5.63× 与 7.24×（§3.1）。
   - 反之，若采用静态固定阶数（order）的多尺寸透明大页（[[mTHP]]），既无法适应不同应用（图 3b）、同一应用不同内存区域以及不同执行阶段随时间迁移的访问偏斜变化（图 4），又会在混排的统一 LRU/MGLRU 队列中产生跨粒度热度偏差（例如 2 MB folio 天然累积比 4 KB folio 更多的访问次数；Memcached 中 33% 被换出的 4 KB 页在归一化热度上反而高于仍驻留在 LRU 中的 2 MB folio，§3.2）。
2. **频繁 EPT TLB 失效的高昂开销**：
   - 虚拟化下的二维地址翻译（GPT + EPT，4 级页表下最坏可达 24 次访存，§2.1）高度依赖 TLB 缓存。与客户机侧可针对单个 GVA 失效的 `invlpg` 不同，宿主机释放物理页修改 EPT 映射后必须执行 `invept`，一次性清空整个 VM 在所有 vCPU 上的全部 2D 翻译缓存。
   - 提高回收频率虽能提升内存压力响应速度，但会直接放大 `invept` 频次（§3.1，图 3a）：将回收周期从 1000 ms 缩短至 1 ms，Memcached 的内存回收率从 4.8% 升至 13.2%，但吞吐性能下降也从 1.2% 恶化至 10.9%。

**核心洞察**：
- **洞察一**：最优页面管理粒度往往既非 2 MB 也非 4 KB，而是随运行时访问偏斜动态演化的中间粒度 [[mTHP]]；需要将页面形态自适应（拆/并）与跨粒度回收选择解耦。
- **洞察二**：内存回收与 EPT TLB 失效只需满足**最终一致性**（§1、§4.3）——一旦客户机页表（GPT）映射被解除且客户机 TLB 完成刷新，协作型客户机便无法触及陈旧的 EPT 映射；`invept` 仅需在宿主机物理页真正释放重用前完成，从而为延迟、批量化均摊 EPT TLB 刷新开销创造了空间。

## 核心设计

Chameleon 构建于 [[HyperAlloc]]（控制面基座）与 [[Hermit]]（微秒级 RDMA 数据面）之上，由内存 PSI（Pressure Stall Information）驱动以每 1 ms 为控制周期决定回收或恢复（§4.4），整体包含三大核心机制（图 5）：

### 1. 客户机内自适应内存访问追踪（§4.1）

借鉴 Demeter 的客户机委托思路，Chameleon 将全部访问追踪置于客户机内部，避免在观测窗口修改页表或触发 TLB 刷新：
- **硬件事件采样**：利用 Intel PEBS 采集 `MEM_LOAD_RETIRED.L3_MISS` 构建访存分布，并利用 `DTLB_LOAD_MISSES.WALK_PENDING` 与 `DTLB_LOAD_MISSES.WALK_COMPLETED` 估算平均页表遍历周期 $\widehat{L}_{\mathrm{PTW}}$。
- **连续计数数组与直方图**：为每个 4 KB 物理页维护连续存放的 2 字节计数器（内存开销仅占受管客户机物理内存的 0.05%），配合 16 桶指数级访问直方图周期性扫描确定热点阈值 $\phi$（默认目标热集比例为 30%）。换出清零计数器，换入初始化为 $\phi$ 以反映重缺页近因性。
- **容量自适应采样与衰减**：采样周期随本地内存驻留比例 $\rho = M_{\mathrm{local}} / M_{\mathrm{total}}$ 动态缩放：$T_s = T_{\mathrm{base}} \cdot \rho$（$T_{\mathrm{base}}=4096$，下限 $T_{\mathrm{min}}=512$ 事件），确保本地内存越紧缺时追踪保真度越高；每采集 $N_c = M_{\mathrm{local}} / 4\mathrm{KB}$ 个样本便将所有计数器折半衰减，以维持时间近因性。

### 2. 粒度感知页面管理（§4.2，图 6）

Chameleon 将“识别热膨胀并调整页面尺寸”与“从混合粒度队列中择优回收”解耦为两条异步路径：
- **基于分层重击手（HHH）的热膨胀检测（§4.2.1，算法 1）**：将网络流领域的 Hierarchical Heavy Hitter（HHH）算法重塑到内存访问域。对每个待检 mTHP 的 4 KB 计数数组叠加二叉 buddy 树，通过单路径递归判断左/右半区计数是否超过总计数 $C$ 的支配阈值 $\delta$（默认 $\delta = 0.7$）。若任意半区均未支配，说明该区域访问均匀，保留当前最粗无偏斜粒度直接返回；否则将非支配的冷兄弟半区按整块剥离为高阶冷段，仅沿支配半区继续下探。后台线程每 5 s 轮询各阶活跃队列（每阶每轮最多检查 128 个常驻 mTHP，跳过未达 $2^o \cdot \phi$ 的冷页），并将拆分与相邻同阶热页合并（collapse）操作卸载至异步工作队列（§4.2.3）。
- **两级页面选择与跨粒度成本收益模型（§4.2.2，表 2）**：
  - **阶内（Intra-granularity）**：各页面阶数 $o$ 各自维护独立的 LRU/MGLRU 队列，保证同粒度内热度可比。
  - **阶间（Inter-granularity）**：通过成本收益模型量化回收每 4 KB 内存的预期 CPU 周期代价（式 1–2）：
    $$\mathrm{Score}(o) = \frac{\widehat{C}_{\mathrm{reclaim}}[o]}{2^o} + \frac{\widehat{C}_{\mathrm{sync}} + E_{\mathrm{trans}} \cdot N_{\mathrm{active}} \cdot \widehat{L}_{\mathrm{PTW}}}{K \cdot 2^o}$$
    其中第一项为单次回收一个 order-$o$ mTHP 的直接代价（客户机解映射、元数据更新与数据传输）按 $2^o$ 个基础页均摊；第二项将单次批量 EPT TLB 失效的同步开销 $\widehat{C}_{\mathrm{sync}}$ 与 $N_{\mathrm{active}}$ 个活跃 vCPU 丢失 $E_{\mathrm{trans}}$ 个 TLB 表项后的重填开销（乘以实测 $\widehat{L}_{\mathrm{PTW}}$）均摊到批次内 $K$ 个 mTHP 及其包含的 $2^o$ 个基础页上。系统每次从具有非空冷队列的阶数中选择 $\mathrm{Score}(o)$ 最小的阶进行回收。

### 3. 延迟 EPT TLB 失效与两阶段批量回收（§4.3）

Chameleon 在页面的 Active 与 Reclaimed 状态之间引入了 **Staged（暂存）** 中间软状态（§4.3.1）：
- **暂存页（Staged Page）与快速恢复**：第一阶段（客户机侧失效，§4.3.2）从冷队列选取候选 mTHP 批次后，先将客户机 PTE 替换为保留原 GPA 的非驻留 staged entry（swap 偏移存放在通过空闲 `ptdesc` 字段挂载的 512 槽元数据页中），执行一次跨 vCPU 的客户机 TLB shootdown，随后对脏页发起异步 RDMA 写回。此时 EPT 映射与本地物理页仍暂时保留。若客户机在暂存窗口内再次访问该页，缺页处理程序直接从 staged entry 恢复 GPT 映射（**fast restore**），无需修改 EPT 或发起 RDMA 拉取，天然形成“二次机会”缓冲窗口。
- **批量 EPT 失效与物理页释放**：当暂存页数量达到预算上限（默认占 VM 总内存 0.5%）或宿主机空闲内存池低于水位线时，触发第二阶段（§4.3.2）：确认异步 RDMA 写回完成、过滤出窗口期内已被快速恢复的页面、将剩余页的 GPT staged entry 替换为 swap entry 并执行一次客户机 TLB shootdown、批量清除对应 EPT 表项并仅执行**单次 `invept`**，最后释放宿主机物理页。即使在非协作或恶意客户机场景下，宿主机也严格保证在完成 EPT 解映射与 `invept` 之前绝不重用底层物理页，从而守住跨 VM 内存安全隔离边界（§5）。

## 关键证据

作者基于 Linux v6.18（客户机与宿主机）和 QEMU v8.2 实现了 Chameleon（约 1,100 行宿主机内核代码与 5,000 行客户机内核代码），在双节点集群（双路 Intel Xeon Gold 6342、256 GB 内存、100 Gbps Mellanox ConnectX-5 InfiniBand）上对比 HyperAlloc 及 HyperAlloc+Memtis（均接入 Hermit 数据面与一致的 PSI 控制策略），并在 AMD EPYC 9965 上验证了 TLB 合并收益（§6）：

| 实验场景 | 基线对比 | 核心量化结论 |
|---|---|---|
| **单 VM 等性能损失回收率（§6.1.1，图 7–8）** | 9 项真实负载，5% 性能下降上限 | 平均回收率达 HyperAlloc 的 **3.4×**（最高 4.3×）与 HyperAlloc+Memtis 的 **2.3×**（最高 2.9×）；典型值包括 Memcached 28.3%（3.9× / 2.2× 吞吐；P95 延迟下 5.3× / 2.4×）、Cassandra 17.0%（4.3× / 2.0×）、Graph500 BFS 21.0%（4.3× / 2.6×）、XSBench 15.7%（4.1× / 2.0×）、602.gcc_s 34.6%（2.7× / 1.8×） |
| **多 VM 混部内存再平衡（§6.1.2，图 9，表 4）** | 6 组 3-VM 混部，50% / 75% 本地内存预算 | 50% 严苛预算下平均性能下降仅 **22.6%**（HyperAlloc 为 71.9%、HyperAlloc+Memtis 为 53.2%、Static 为 97.3%）；75% 预算下平均下降 **5.2%**（对比三者分别为 26.8%、19.2%、28.6%） |
| **延迟失效与快速恢复（§6.2.2）** | 5% 性能下降上限 | 暂存窗口快速恢复占总恢复页的比例分别为 Memcached **22%**、Graph500 **8%**、602.gcc_s **10%**；中位批次填充时间为 86.3 ms、45.7 ms 与 11.2 ms，暂存缓冲区最多仅牺牲 0.5 个百分点的最大回收率（§6.2.1） |
| **HHH 精度与敏感性（§6.2.3，图 11）** | Memcached、602.gcc_s、Graph500 | 相比无预取的 HyperAlloc+Memtis 显著降低 major page fault；支配阈值 $\delta$ 在 0.6–0.9 区间均保持稳定高回收率 |
| **硬件 TLB 合并加速（§6.2.4，图 12）** | 移植至支持 TLB coalescing 的 AMD EPYC 9965 | 相比非合并平台，对 HyperAlloc+Memtis 的平均回收率优势从 2.33× 进一步扩大至 **2.47×**，对 HyperAlloc 的优势从 3.45× 扩大至 **3.88×** |

## 隐含假设与批判性分析

1. **对协作型客户机与主机-客户机协同的依赖**：延迟 `invept` 机制与客户机侧 PEBS/HHH 追踪均假设客户机操作系统是协作的（§4.3、§5）。若客户机拒不配合或蓄意伪造热度分布，系统虽可通过宿主机 EPT A/D 位扫描保底以维持内存隔离安全，但会丧失自适应 mTHP 粒度优势与快速恢复收益。
2. **对硬件 PMU/PEBS 独占性的依赖**：原型依赖 PEBS 事件及页表遍历 PMU 计数器驱动 HHH 与成本收益模型（§4.1、§5）。在客户机内部同时运行其他性能剖析工具竞争 PMU 计数器时，事件复用（multiplexing）会降低热度与 $\widehat{L}_{\mathrm{PTW}}$ 估算精度；若在无 PMU 的虚拟化环境中部署，则需退回到基于 A/D 位的扫描与离线标定（§5）。
3. **成本模型中的静态线性假设**：式（1）将不同页阶的回收延迟与 `invept` 后 TLB 重填惩罚简化为基于单次标定值与全局 $\widehat{L}_{\mathrm{PTW}}$ 的线性加和，未显式建模并发换页锁竞争随队列长度的非线性增长，也未直接把不同应用对 TLB miss 敏感度与容量缺失敏感度的差异纳入单页成本权重中（部分交由外层的 PSI 闭环反馈兜底）。
4. **验证平台局限于 RDMA 换页路径**：尽管作者指出设计原则可泛化至 CXL 扩展内存、微秒级 NVMe 及 zswap（§5），但全篇实验（§6）均基于 InfiniBand RDMA + Hermit 的 swap 数据面。在通过 load/store 直接访存（而非缺页换入/换出）的 CXL 硬件分层架构下，由于不存在 GPT 解映射换出步骤，Staged Page 与延迟 `invept` 机制的适用形态与收益边界仍有待实证。

## 关联脉络

- **直接基座与对比系统**：控制面建立在 [[HyperAlloc]] 之上，数据面采用 [[Hermit]] 的微秒级 RDMA 换页引擎；与针对裸金属分层内存的 [[Memtis]]、面向虚拟化热膨胀的 [[HugeScope]] 以及主机-客户机协同分层的 [[TierVM]] 共同构成冷内存精细化管理的演进序列（§2.4，表 1）。
- **客户机委托与二维地址翻译优化**：延续了 [[Demeter]] 将访存剖析委托给客户机以规避宿主机追踪开销的设计哲学（§4.1）；通过保留 [[mTHP]] 物理连续性与延迟 `invept`，在虚拟化内存超卖场景下进一步发掘了 [[TLB-Coalescing]]（如 AMD Zen 5 / CoLT / Elastic Translations）与批量 [[EPT-TLB-Invalidation]] 的协同红利（§3.2、§4.3、§6.2.4）。
- **跨后端演进方向**：将 [[Hot-Bloat]] 检测抽象为基于 [[mTHP]] 的 [[HHH]] 问题并引入跨粒度成本模型，为后续 [[CXL]] 内存池化（如 Pond、TPP）及多租户 [[Memory-Overcommitment]] 提供了介于 4 KB 与 2 MB 之间的通用页面调度范式（§5）。
