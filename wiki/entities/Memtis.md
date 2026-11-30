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

在当前 Wiki 收录的 **ATC 2026** 论文中，Memtis 既是虚拟化冷内存超卖与 CXL 分级内存领域的核心对比基线，也在“大页拆分粒度”与“PEBS 热度信号保真度”两大根本假设上遭到系统性剖析与重构（[[Chameleon-ATC26]]、[[Spectra-ATC26]]）。

---

## ATC 2026 论文中的基准对比与批判全景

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

## 关联页面

- **核心相关论文**：[[Chameleon-ATC26]]、[[Spectra-ATC26]]
- **其他关联论文**：[[FM2-ATC26]]
- **相关概念**：[[Memory-Tiering]]、[[CXL]]、[[Disaggregated-Memory]]、[[RDMA]]
