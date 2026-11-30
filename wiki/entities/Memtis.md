---
type: entity
title: Memtis
kind: system
aliases: ["Memtis"]
tags: [memory-tiering, heterogeneous-memory, pebs, huge-pages, disaggregated-memory, memory-overcommitment, cxl]
updated: 2026-11-30
---

# Memtis

**Memtis**（SOSP '23，*Memtis: Efficient Memory Tiering with Dynamic Page Classification and Page Size Determination*）是面向裸金属异构与[[Memory-Tiering|分级内存]]的内核级内存管理系统。其核心设计围绕两项机制展开：一是通过硬件 **PEBS（Processor Event-Based Sampling）** 采样 LLC miss（及低频 store 指令）统计逐页访问计数，并由后台采样线程（`ksamplingd`）周期性遍历 LRU 链表执行指数移动平均冷却，从而兼顾频度与近因性的页面热度分类；二是针对 2 MB 透明大页（THP）内部的“热膨胀（hot bloat）”问题，将冷热混合的大页直接拆分为 **4 KB 基础页**进行细粒度升迁与降迁控制。

在当前 Wiki 收录的 **ATC 2026** 论文中，Memtis 既是虚拟化冷内存超卖与 CXL 分级内存领域的核心对比基线，也在“大页拆分粒度”与“PEBS 热度信号保真度”两大根本假设上遭到系统性剖析与重构（[[Chameleon-ATC26]]、[[Spectra-ATC26]]）。而 **OSDI 2026** 将这两条批评推进到了硬件与目标函数层：[[NEMO-OSDI26]] 从内存控制器侧直接给出了 PEBS 偏斜分数退化的机理证据，[[OBASE-OSDI26]] 则在承认 Memtis 是“最强页粒度后端”的同时指出其天花板来自**页本身**而非算法。到 **NSDI 2026**，Memtis 连“被比的基线”都不是了：新一批工作直接换掉分层的**依据**（精度、出队序、fabric 份额），只在页级迁移族被当作对照时才顺带提到它同族的 TPP。

---

## 作为基线：被批判的两大假设

下表把以 Memtis 为对照的条目并列；两条被批判的假设分别是 PEBS 热度信号的保真度与大页拆分粒度。

| 论文 | 应用场景 | 对照形态 | 核心批判与量化对比结论 |
|---|---|---|---|
| [[Chameleon-ATC26\|Chameleon]] | RDMA 分离式内存虚拟机冷内存超卖 | **HyperAlloc+Memtis**（接入 Hermit 数据面与一致 PSI 策略）及消融项 `+Memtis-split` | 批判固定 4 KB 拆页在换入/换出循环中引发 GPA 连续性退化与每页 swap 锁竞争；5% 性能下降上限下，Chameleon 平均回收率达 HyperAlloc+Memtis 的 **2.3×**（最高 **2.9×**，开启硬件 TLB 合并后扩大至 **2.47×**）；50% 本地内存预算 3-VM 混部平均降速 **22.6%**（HyperAlloc+Memtis 为 **53.2%**） |
| [[Spectra-ATC26\|Spectra]] | 本地 DRAM/HBM + CXL 扩展层分级内存 | **Memtis** 原生 PEBS 分级基线 | 批判 PEBS LLC miss 采样遗漏硬件/软件预取、RFO 与脏行写回（导致 `StrideRd` 仅产生 79M/s LLC miss 却消耗 188 GB/s 带宽），与 `RandRd` 排序倒置使吞吐落后最优静态放置约 **40%**，真实混跑降速约 **20%**；逐页冷却扫描 `ksamplingd` CPU 开销显著高于对象级追踪的 Spectra |

---

## 两大技术维度下的深度剖析与演进

### 1. 大页热膨胀拆分粒度：4 KB 绝对拆页 vs. 自适应 mTHP（[[Chameleon-ATC26]]）

- **机制适配与基线构建**：[[Chameleon-ATC26]] 将 Memtis 归类为面向裸金属分层内存的热膨胀缓解代表系统（与虚拟化方案 HugeScope、TierVM 共同构成冷内存精细化管理的演进脉络，§2.4）。在对比实验中，作者将 Memtis 的拆页与热度管理机制与虚拟化控制面基座 HyperAlloc 及微秒级 RDMA 换页引擎 Hermit 结合，构建出 **HyperAlloc+Memtis** 基线，并在消融实验中以 `+Memtis-split` 替换 Chameleon 的分层重击手（HHH）拆分算法（§6.1–§6.2）。
- **虚拟化换页循环下的结构性缺陷**：在裸金属分层内存中，将热膨胀 2 MB 大页拆分为 4 KB 页仅涉及本地与远端 NUMA 节点间的页迁移；但在分离式内存虚拟化超卖场景下，独立换出后再按需换入的 4 KB 页会被客户机分配器分散安放在任意空闲 GPA 上，引发严重的连续性退化（§3.1）：Memcached、Graph500 BFS 与 602.gcc_s 的 4 KB 页比例分别激增 **26.1×**、**18.7×** 与 **16.8×**。这不仅严重削弱二维页表遍历与 TLB 覆盖范围，还会使 swap 路径陷入匿名反向映射锁、swap-cluster 锁与页表锁的激烈竞争（Memcached 4 KB 换出/换入吞吐较 512 KB mTHP 分别下降 **5.63×** 与 **7.24×**）。
- **量化替代收益**：Chameleon 改用 HHH 算法按访问偏斜动态将热膨胀大页拆分为中间阶数的 **mTHP**（多尺寸透明大页），配合跨粒度成本收益模型与延迟批量 `invept`，在 9 项单 VM 负载、5% 性能损失上限下取得 HyperAlloc+Memtis **1.8×–2.9×**（平均 **2.3×**）的回收率提升（如 Memcached 28.3% 回收率达其 **2.2×** 吞吐下对比与 **2.4×** P95 延迟下对比，Graph500 BFS 达 **2.6×**）；75% 本地内存预算多 VM 混部下平均降速 **5.2%**（HyperAlloc+Memtis 为 **19.2%**）。在无预取条件下，Chameleon 的 major page fault 亦显著低于 HyperAlloc+Memtis（§6.2.3）。

### 2. 分级信号保真度与追踪开销：PEBS LLC Miss vs. 跨层物理带宽归因（[[Spectra-ATC26]]）

- **隐藏流量盲区（Hidden Traffic Blind Spot）**：[[Spectra-ATC26]] 指出，以 Memtis 为代表的 PEBS 分级系统虽然避免了页表扫描（PT）因截获缓存命中而高估带宽的问题，却只观察“缓存之后”的 LLC miss 按需读（demand load）样本，对硬件/软件预取、所有权请求（RFO）及脏行写回（`SHL` 等 writeback）几乎处于盲区（§2.2、§2.4）：
  - **硬件/软件预取盲区**：在 `StrideRd + RandRd` 与 `SwpfRd + RandRd` 对比中，流式/软件预取对象虽产生超过 95% 的物理内存带宽流量，却因极少触发 LLC demand miss 而被 Memtis 判定为“冷”对象；Memtis 反而优先将高 LLC miss、低真实带宽（17 GB/s）的 `RandRd` 留在主层，导致 `StrideRd+RandRd` 吞吐较最佳静态放置落后约 **40%**，`SwpfRd+RandRd` 仅达 **1.56**（相对全扩展层，静态最优为 **2.01**、Spectra 为 **1.96**）。
  - **RFO 与写回流量盲区**：尽管 Memtis 也对 store 指令采样，但采样频率远低于 LLC miss，导致 LLC miss 仍主导排序（§6.2）。在 `SeqRd + SeqRdWr` 中，Memtis 仅将 50% 的对象置入主层（加速比 **1.73** 对比最优 **1.86**），留存在扩展层的 `SeqRdWr` 因缓存一致性目录更新产生了两倍于读的写流量；在写先于读的 `SeqWrRd` 场景下，因 load 均命中 store 预先安装的缓存行，Memtis 严重低估其 RFO 与写回流量（加速比仅 **1.45** 对比最优 **1.82**、Spectra **1.80**）。
- **真实混跑与 CPU 监控开销**：在包含 `SPEC619 + Llama` 的真实应用混跑中，由于 `SPEC619` 以 RFO 和写密集流量为主（总物理带宽近乎 `Llama` 的两倍）但 LLC miss 远低于 `Llama`，Memtis 逐步将 `SPEC619` 错误驱逐出主层（§6.4）；整体而言，在 LLM 推理、向量检索与 HPC 负载上，Memtis 因流量误判遭受约 **20%** 的性能退化（§1）。此外，Memtis 需将 PEBS 样本逐页归因并由 `ksamplingd` 在每个周期扫描整条 LRU 链表完成冷却，在带宽密集型大工作集下 CPU 开销远高于按 MiB 级大对象追踪的 Spectra（§6.5）。

---

## 作为平台：被改造、被增强与被替换

OSDI 2026 里 Memtis 不再是“被比较的基线”，而是**被当作底座去增强、或被当作机制去替换**——它自己很少被直接跑成对照组，而是以 MEMTIS 实现的形式成为别人实验的一环。这本身就是一个信号：页粒度分级已进入“平台化”阶段，争的不再是“谁的分级策略好”，而是“谁来提供热度信号”。

| 论文 | Memtis 的位置 | 交互形态 | 关键量化 | 性质 |
|---|---|---|---|---|
| [[NEMO-OSDI26\|NEMO]] | 被直接改造的系统（MEMTIS，改 Linux v5.15） | 只把 **THP 拆分候选选择**从 PEBS 换成 NEMO 硬件遥测，其余不变 | Silo + YCSB-C（90M 键、1500 s、快慢比 1:2–1:8）：识别出 **>2×** 的偏斜页；检测时间约 **150 s vs 约 250 s（最多 10.4×）**；1:8 下吞吐 **+13%**；CPU 开销 3.0%（其中 NEMO 1.67%）vs 2.89% | **推翻采样假设的机理层证据** |
| [[OBASE-OSDI26\|OBASE]] | 被赋能的**最强页粒度后端** | 前端按对象温度聚类，后端仍是 Memtis 自己的页粒度策略 | DRAM:CXL = 1:4 时 1.8×→**1.95×**；1:16 时 1.55×→**1.7×**（+3–10%）；热集从 16.3 GiB 压到 6.33 GiB（**2.5×**） | **印证 + 划定天花板** |
| [[Blowfish-OSDI26\|Blowfish]] | THP 热度问题谱系的代表 | 仅 §7 概念辨析，未同台端到端对比 | 无直接数字 | **演进（只切映射不切物理页）** |
| [[MDK-OSDI26\|MDK]] | 页粒度启发式族的一员 | 重新定义问题：目标=最大化内存节省，约束=promotion rate | OPT/VMIN 在 Cassandra（promotion rate 2%）多个窗口违约，OPP 全程守住 | **目标函数层面的冲击** |

另有“把 CXL 当慢层而非共享介质”的谱系坐标仅引用 Memtis：[[Duhu-OSDI26]]、[[FORGE-OSDI26]]、[[Megalon-OSDI26]]、[[RamRyder-OSDI26]]、[[LiteSwitch-OSDI26]]、[[MAC-OSDI26]]。

### 三条演进与一条反转

- **PEBS 采样假设被机理证据推翻（反转）**：ATC 2026 的 [[Spectra-ATC26]] 只能从外部说“PEBS 看不到预取与 RFO”；OSDI 2026 的 [[NEMO-OSDI26]] 给出了**分布层面的直接证据**：PEBS 导出的偏斜分数是**双峰**的——大多数大页为 0，约 **18%** 极高（≥16）。原因是 Memtis 必须“冷却”旧样本来跟踪负载变化，而冷却区间短时冷页几乎采不到样本，分数直接塌到 0（图 7a）。这直接解释了 Spectra 看到的“排序倒置”，也说明 `ksamplingd` 的冷却是一个**自指困局**：反应快就必须短冷却，短冷却就丢失分辨率。限定：NEMO 只观察 CXL 慢层，MEMTIS 快层**仍用 PEBS**，且实验让应用先钉在 CXL 上 **180 秒**，等于给 PEBS 基线抢跑——**所以 10.4× 是混合遥测下的下界**。
- **页是最小决策单元，而非算法好坏（印证）**：[[OBASE-OSDI26]] 把 Memtis 当作最强页粒度后端，只给它 **+3–10%**；而给 TPP 是 +12%、给被当作“朴素策略”的 AutoNUMA 是 1.05×→与 TPP 持平。这个**增益分布本身**就是结论：Memtis 的页利用率已最接近页粒度天花板，对象级前端能挤出的空间最小。与 [[Spectra-ATC26]] 的“落后静态最优约 40%”不矛盾：Spectra 批的是**偏斜模式识别**（预取/RFO 盲区），OBASE 批的是**页内冷热混杂**；两者共同指向同一结局——只要把页当最小单元，剩余收益就在 10% 量级。
- **拆分粒度共识从“别拆 4 KB”推向“根本别拆物理页”（演进）**：ATC 2026 [[Chameleon-ATC26]] 已证明 4 KB 绝对拆页在换页循环里引发 GPA 连续性退化（4 KB 页比例激增 **16.8×–26.1×**，换出/换入吞吐降 **5.63× / 7.24×**）；OSDI 2026 [[Blowfish-OSDI26]] 更进一步：**只切 EPT 映射、不切物理页**，把“热膨胀”从“搬数据”降级为“改映射”。而 [[NEMO-OSDI26]] 只让**拆分决策**更准，不改拆分粒度。两年的轨迹因此是：拆分粒度越拆越保守，决策信号越采越硬。
- **目标函数一变，逐页冷却+迟滞就不最优（冲击）**：[[MDK-OSDI26]] 指出数据中心的回收问题把目标与约束整个对调——目标变“最大化内存节省”，约束变“每窗口 promotion rate 不超阈”，于是 OPT 与 VMIN 会把晋升事件**聚集**在单窗口而违约（Cassandra、2% 目标、图 4），最优行为反而是“**尽早回收，把未来访问在时间窗口上摊开**”。Memtis 的 EMA 冷却与冷窗口迟滞属于“固定容量下降低 miss”的范式，在这一新目标下**没有最优性依据**；需注明这是方法论层面的冲击，MDK 自身负载是 Memcached/Cassandra 而非 Memtis。

### 页不再是唯一决策单元：精度、出队序与 fabric 份额

NSDI 2026 没有把 Memtis 跑成对照组，而是从三个方向绕开了「页 + 热度」这个组合：

- **按精度分层（[[DistVS-NSDI26]]）**：向量检索里全精度向量并非每次访问都需要（只对高精度距离前 μ=50% 的候选精排就不损召回），于是「哪一层放什么」由表示精度而非访问时间决定，且中间层从「每机一份」改成 4 台计算服务器共享一份。它对 Memtis 的意义是**收窄适用域**：页级迁移以「数据只有一种表示」为前提；一旦数据天然有多精度副本，选对精度比搬对页更值钱。
- **按出队序分层（[[Themis-Buffer-NSDI26]]）**：路由器混合缓冲按 PIFO 的 rank 而非历史占用决定包进 SRAM 还是 HBM，并因此获得「主动迁移已缓冲包」这种事后修正能力。Memtis 的 EMA 冷却与迟滞在这里完全用不上——rank 描述的是**未来**的出队序，冷却只能回看历史。
- **按 fabric 份额（[[MemChannel-NSDI26]]）**：它把与 Memtis 同族的页级迁移（TPP）当对照，结论对 Memtis 是少见的**印证加限定**：无背景流量、本地:远端 8:1 时 TPP 反而比带宽分配方案快 1.2×、延迟低 16%，只有重竞争时传输层才赢 1.5×。也就是说页级分级在「慢层不拥塞」时仍是最优解；它真正的对手不是别的迁移算法，而是「根本不迁移」。

三条替代路线拼起来指向同一件事：Memtis 的两个被批评点（PEBS 信号、4 KB 拆页）都属「给定页为最小单元后如何做得更好」；而 2026 年的新批评已经不在这个层面——它们要么换单位（精度），要么换依据（rank），要么换手段（带宽份额）。

---

## 关联页面

- **核心相关论文**：[[Chameleon-ATC26]]、[[Spectra-ATC26]]
- **OSDI 2026 相关论文**：[[NEMO-OSDI26]]、[[OBASE-OSDI26]]、[[Blowfish-OSDI26]]、[[MDK-OSDI26]]、[[Duhu-OSDI26]]、[[LiteSwitch-OSDI26]]、[[Megalon-OSDI26]]、[[RamRyder-OSDI26]]
- **其他关联论文**：[[FM2-ATC26]]
- **NSDI 2026 相关论文**：[[DistVS-NSDI26]]、[[Themis-Buffer-NSDI26]]、[[MemChannel-NSDI26]]
- **相关概念**：[[Memory-Tiering]]、[[CXL]]、[[Disaggregated-Memory]]、[[RDMA]]
