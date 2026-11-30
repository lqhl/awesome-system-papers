---
type: paper
title: A²：面向生产规模 MGLRU 回收失衡表征与主动老化缓解
full_title: "A²: Characterizing and Mitigating Imbalanced Reclaim in MGLRU via Active Aging at Production Scale"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857058.pdf]]"
source_md: "[[3828523.3857058.md]]"
tags: [mglru, memory-reclaim, android, ebpf, zram, page-cache]
updated: 2026-11-29
---

# A²：面向生产规模 MGLRU 回收失衡表征与主动老化缓解

> **原题**：A²: Characterizing and Mitigating Imbalanced Reclaim in MGLRU via Active Aging at Production Scale

## 核心问题与洞察

随着 DRAM 成本上升及移动端多任务并发压力加剧（以 8 GB Android 设备为例，内核与系统服务占用约 3 GB，其余内存需支撑约 20 个应用、300 个进程与 8,000 个线程并维持 120 fps 即 8.33 ms/帧的 UI 渲染预算，§1、§2.1），主流手机厂商正以 Linux Multi-generational LRU（[[MGLRU]]）取代沿用二十年的双链表 LRU（dual-list LRU）。虽然 MGLRU 显著降低了 `kswapd` CPU 消耗、减少了 LMK（`lmkd`）杀进程次数并改善了内存压力下的渲染延迟，但作者团队在超 2 亿活跃用户规模的生产遥测中发现了一项严重性能回归（§1、图 1）：
- 在 16 GB 设备连续启动 23 个应用的压测中，MGLRU 相比双链表 LRU 损失了**约 1 GB** 的 `MemAvailable`；在 8 GB 现网设备集群 P90 应用启动缺页样本中，81.5%–89.8% 的采样 `MemAvailable` 低于 2 GB。
- 在 Android 内存架构下，生产 trace 中超过 90% 的文件页（file pages）是干净页，回收近乎零开销；而匿名页（anonymous pages）必须经 [[ZRAM]] 压缩换出与解压换入，文件页回收速度比匿名页快约一个数量级（§2.1）。因此 Android 的理想回收偏好是**优先回收冷匿名页、保留热文件缓存**（`MemAvailable` 计入空闲页与可回收文件页，不计入匿名页）。然而现实运行中 MGLRU 却反其道而行之：优先驱逐热文件页，导致启动器、输入法（IME）与前台应用频繁触发存储重读（re-I/O）和帧卡顿。

作者从 Linux 内核源码出发，定位出造成该回收失衡的两重机制根因，并通过白盒解析模型定量证实了问题所在（§3）：
1. **放置不对称（Placement Asymmetry，§3.1、表 1、图 4a）**：MGLRU 依据**访问路径**而非真实冷热为新页面分配初始代数（Gen 0 最老至 Gen 3 最新）。经由缺页中断（page fault）进入的页面会设置 `current->in_lru_fault = true`，使 `folio_add_lru()` 调用 `folio_set_active()` 将其放入最新代 Gen 3——几乎所有匿名页、COW 缺页和 `mmap` 文件页均走此路径；而通过 `read()`、`fadvise(WILLNEED)` 或 fault-around 之外的预读加载的文件页（如应用字节码与共享库）不经过缺页路径（`in_lru_fault = false`），直接落入较老的 Gen 1（表 1）。图 4a 显示，8 GB 设备启动 TikTok 后，148,841 个匿名页集中于 Gen 3，而 17,728 个文件页位于 Gen 1（仅 39,050 个在 Gen 3）。由于 MGLRU 只从最老代回收，导致文件页先于冷匿名页被驱逐。
2. **`swappiness` 被双层控制流门控旁路（§3.2–§3.3、图 5–6）**：
   - **Condition 1（Aging Gate）**：当 per-app memcg 创建时，`max_seq = 3, min_seq = 0`，代际跨度为 4。回收路径 `get_nr_to_scan() -> should_run_aging()` 检查 `min_seq[!can_swap] + 2 <= max_seq`（即 `0 + 2 <= 3`），判定代际差足够大而**跳过页表老化（aging）**，直接调用 `evict_folios()` 从最老代驱逐文件页；待后期代际差缩窄才触发老化时，热文件缓存早已流失殆尽。
   - **Condition 2（`isolate_folios()` 类型翻转）**：即便老化得以触发，`isolate_folios()` 根据 `swappiness`（0–1 选 FILE，200 选 ANON，其余交由 `get_type_to_scan()` PID 控制器）确定待扫描类型后，`scan_folios()` 仍只从该类型的最老代扫描。当最老匿名代为空时，`scan_folios()` 返回 0，代码随即执行 `type = !type` 强制翻转为回收文件页——即使设为极限值 `swappiness = 200` 也无法回收任何匿名页。
   - 作者构建了双链表 LRU 与 MGLRU 的白盒解析模型，并通过内核 eBPF 探针采样输入验证（在 64 页/256 KB 批处理误差容限下预测准确率超过 99%，MAE 与 ME 均低于 1 页，图 6），定量证实 LRU 对 `swappiness`（0–200）呈连续单调响应，而 MGLRU 在该分布下几乎完全平坦（图 5）。

**核心洞察**：既然内核 `swappiness` 参数位于 aging gate 下游无法起效，就必须在回收路径之外将**老化（aging）与回收（reclaim）解耦**，在页面刚转为冷态的瞬间主动触发老化。在 Android 中，**前后台切换（foreground-to-background transition）**恰好提供了这一精确窗口：退出应用的匿名页刚变为冷态，而应用尚未被框架冻结，硬件页表 `Accessed` 位仍准确记录着前台最后活跃工作集，无需修改任何内核回收策略即可修复代际失衡。

## 核心设计

`A²`（Active Aging）采用**机制与策略分离**的架构，由通用的按 memcg 老化原语与场景化触发器组成（§4.1、图 7）：

1. **按 memcg 主动老化原语（§4.2、图 4b–d）**：
   - 复用 MGLRU 既有的内核函数 `try_to_inc_max_seq()`，仅针对目标应用所属的独立 memcg（避免全局扫描所有 memcg 带来的开销）扫描页表硬件 `Accessed`（young）位：置位页面晋升至新创建的最年轻代，未置位页面留在原代（相对变老 1 代）。
   - 由于缺页分配的冷匿名页位于 Gen 3，连续执行 **2–3 轮**老化即可将其推入 Gen 1 至 Gen 0（最老代），使最老代同时包含匿名页与文件页，从而在回收运行前打开 aging gate（图 4b–d）。内核循环执行老化直至最老代包含该 memcg 总匿名页数的至少 **10%** 或达到 **3 轮上限**。

2. **Android 生命周期触发器与冻结前窗口约束（§4.3、图 2）**：
   - 相比周期性定时器（缺乏冷热语义，过早空耗 CPU、过晚已被驱逐）和内存压力阈值（无法区分前台热匿名页与后台刚转冷的匿名页），`A²` 选择在 Activity Manager 发出前后台切换信号时，由用户态向对应退出应用 memcg 的 `force_aging` 虚拟文件（vendor hook）写入触发指令，启动 2–3 轮异步老化。
   - **严格置于冻结（freeze）之前**：Android 框架通常在应用退居后台 7–10 s 后冻结进程（§2.1）。作者通过调整 hook 位置实证：若在冻结之后再执行老化，由于页表 `Accessed` 位已被清零，代际分布会扁平化，导致回收退化为无年龄感知的驱逐（§4.3）。
   - **实用落地选型**：因生产机群跨越 Linux 5.15–6.12，而 LSF/MM/BPF 2026 讨论的可编程 BPF reclaim-policy hook 尚未合入稳定版内核，Android 生产环境采用轻量 vendor hook 实现；待社区 BPF 接口成熟后可直接迁移映射（§4.3、§7.2）。

3. **面向服务器场景的 eBPF 触发器（§4.4）**：
   - 针对缺少显式前后台语义的服务器环境，将 eBPF 程序挂载至回收入口 `try_to_shrink_lruvec()`。当探测到目标 memcg 最老匿名代占比低于 **10%** 时，调用相同的 `try_to_inc_max_seq()` 原语推进代际，并施加每 memcg **1 秒最小冷却间隔**与单次最多 **3 轮**的限流保护，避免高并发回收下过度扫描页表。

## 关键证据

作者在量产机（HONOR 600 8 GB / SM7750 与 HONOR 600 Pro 12 GB / SM8750，512 GB 存储，Linux v6.6 + MGLRU）和服务器平台（Intel Core i7-14700F 关闭 SMT、32 GB DDR5-5600、1 TB NVMe SSD、Ubuntu 24.04 Linux v6.6、8 GB swap）上完成了基准压测、脚本 UI 测试、大规模现网灰度及服务器负载对比（§5）：

| 评估维度 | 实验配置与工作负载 | 核心定量结果（对比 MGLRU 基线） | 来源定位 |
|---|---|---|---|
| **后台应用保活** | 500 轮连续启动 23 个应用（8 GB & 12 GB 机型） | 8 GB 保活均数 13.18 → 15.21（**+15.4%**），`MemAvailable` +4.9%（2,205 → 2,312 MB）；12 GB 保活 +10.2%（21.98 → 24.22），`MemAvailable` +1.7%，但应用内点击响应回退 4.0% | §5.2, 表 2 |
| **动态 UI 流畅度** | 4 台 8 GB 设备 10 h 脚本交互（Trace/PerfRadar） | 动画卡顿 >50 ms 从 70.67 降至 **0** 次/千小时（-100%）；重度卡顿 ≥84 ms 降 2.3%；平均启动耗时降 2.0%（493.15 → 483.38 ms）；严重点击延迟 ≥390 ms 降 16.4% | §5.3, 表 3 |
| **现网用户遥测** | 约 300 名真实用户，8 GB 机型 30K–46K 设备小时 | IME 收起延迟 >250 ms 降 **47.2%**，弹出降 **31.2%**；上滑退出 >1.5 s 降 **63.0%**；最近任务掉帧降 **70.1%**；冷/温/热启动提升 7.7%–13.8%；WebView 滑动掉帧从 0.75 升至 2.10 次/千小时 | §5.3, 图 8 |
| **运行时延迟与功耗** | 11,500 次触发耗时统计；4 次 500 轮压测均值 | 单轮老化中位 **342 µs**（P99 18.7 ms，中位 2 轮、零 UX 线程竞争）；内存线程总耗电在 8 GB 上增 **10.5%**（65.75 → 72.66 mAh），在 12 GB 上反降 **8.4%**（55.43 → 50.79 mAh，compactd 降 67.6%） | §5.4, 表 4 |
| **服务器混合压力** | 10 GB cgroup 混部 `fio`（48 GB Zipfian 文件）+ `Memcached`（冷大数据集，`memtier` 热键测速） | `fio` `randread` 带宽 **+31.83%**（675.07 → 889.92 MiB/s），`randrw` **+28.38%**，文件 refault 降 26.04%，4.54 GB 冷匿名页换出使文件缓存增 148.03%；`Memcached` GET 吞吐均值仅降 **1.17%** | §5.5, 表 5–6 |
| **服务器文件检索与 KV** | 1 GB cgroup `ripgrep` 扫描 Linux 源码 10 轮；10 GB cgroup LevelDB/YCSB-A–F | `ripgrep` 耗时降 **15.75%**（25.30 → 21.32 s），文件 refault 降 16.65%；YCSB 吞吐与 LRU/MGLRU 差距在 3% 内、P99 延迟亚毫秒级且可与 [[cache_ext]] 策略正交叠加 | §5.5, 表 7, 图 9 |

在生产部署上，`A²` 于 2025 年 10 月至 2026 年 3 月经历四阶段验证（实验室与 24 h Monkey 压测 → 30 名工程师双轨 dogfood → 300 用户灰度 → 2026 年 5 月起随商用新机发货并面向约 7,000 万存量设备 OTA），通过内核、用户态与每 memcg 三级开关支持无重启即时回滚，全周期零回滚（§6.1）。

## 隐含假设与批判性分析

- **依赖“冷匿名页 + 热文件缓存”的失衡格局与 SKU 分化（§5.2、§6.2、§7.3）**：`A²` 的收益前提是工作负载存在大量闲置匿名页挤压热文件缓存。当设备内存充裕（12 GB 机型）或工作负载由热匿名页主导（如内存型数据库）时，冷匿名页稀少，主动扫描不仅无法释放有效空间，反而造成纯 CPU/功耗成本或轻微延迟回退（12 GB 机型应用内点击降 4.0%），甚至在 8 GB 上引发偶发文件页误伤（WebView 滑动掉帧微增、脚本内滑动卡顿事件增加）。此外，8 GB 机型保活数上升推高了整体内存常驻水位，在重负载 SoC 上可能把瓶颈从内存转移至 CPU 与换入功耗（+10.5%），需要按 SKU 精细调优水位与 `lmkd` 阈值。
- **超大 memcg 与多租户数据中心场景的外推边界（§7.3）**：尽管单应用 memcg 场景下单轮中位延迟仅 342 µs，但 P99 已达 18.7 ms（首轮全扫主导）。若应用于服务器超大 memcg，页表扫描延迟与多页跨代移动开销可能不再可忽略；同时论文的服务器验证仅限于单机 10 GB cgroup，尚未检验数据中心多租户下与 NUMA 跨节点拓扑及内存带宽竞争的交互。
- **应用层上下文注入 vs. 内核原生修复的演进张力（§6.2、§7.1–§7.2）**：作者坦承通过 vendor hook 将框架生命周期注入内核属于务实的“Contextualization”工程捷径，依赖 Android 7–10 s 冻结延迟这一外部前提。当前 Linux 社区正同时推进上游原生修复（如分离匿名/文件代计数器 `MGLRU-FG`、修正 `folio_set_active` 放置逻辑）以及 [[eBPF]] 驱动的可编程内存管理框架（如 `reclaim_ext`、`cache_ext`、`PageFlex`）。若未来内核直接解耦匿名页与文件页的代计数，放置不对称本身将被消除，届时 `A²` 的主动老化将退化为与 `reclaim_ext` 协同的辅助提示信号。
- **学术界与工业界评估基准脱节（§6.2）**：论文深刻指出，多数移动内存管理学术工作将 ZRAM 设为远低于 50% RAM（甚至禁用 ZRAM 而测存储 swap）或采用单一全局 memcg，而工业界普遍配置 1–2× RAM 的 ZRAM 与每应用独立 memcg，这导致学术结论难以直接迁移到商用手机上。

## 关联脉络

- **直接研究对象与底层机制**：围绕 Linux [[MGLRU]] 页面回收机制与 [[ZRAM]] 压缩交换体系展开，直接剖析了 `in_lru_fault`、`should_run_aging()`、`isolate_folios()` 与 `try_to_inc_max_seq()` 的交互缺陷；亦属于广义 [[Memory-Reclaim]] 与移动端 [[Android-Memory-Management]] 实践。
- **与同期 Linux MM / eBPF 可编程策略工作的关系**：
  - 与探讨 Linux 6.6 策略碎片化及可扩展接口的实证研究 [[Qin-OS-Policies-ATC26]] 高度呼应——后者指出内存管理占内核策略近六成且回收策略与机制高度耦合，而 `A²` 正是在 MGLRU 策略-机制紧耦合约束下通过外部触发器绕过内部参数门控的典型生产案例。
  - 在架构上与 [[cache_ext]]（SOSP 2025）、[[PageFlex-ATC25]]、`FetchBPF`（ATC 2024）、`custompf`（eBPF 2024）及社区提案 `reclaim_ext`（LSF/MM/BPF 2026）一脉相承（§7.2）：`A²` 纠正回收前输入页面的代际分布，因而可与替换驱逐算法的策略框架正交组合（§5.5、§7.1）。
  - 在应用层语义引导（Contextualization）方法论上，与 `Symbiosis`（FAST 2024）、`AppFlow`（MobiCom 2026）及 OSDI 2025 串行性能优化方法论形成呼应（§6.2、§7.2）。
