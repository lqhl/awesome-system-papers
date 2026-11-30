---
type: paper
title: TileLoom：为空间数据流加速器自动规划 tile 级程序的数据流
full_title: "TileLoom: Automatic Dataflow Planning for Tile-Based Languages on Spatial Dataflow Accelerators"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-li-wei.pdf]]"
source_md: "[[osdi26-li-wei.md]]"
tags: [spatial-dataflow, compilers, mlir, dataflow-planning, tenstorrent]
updated: 2026-11-30
---

# TileLoom：为空间数据流加速器自动规划 tile 级程序的数据流

> **原题**：TileLoom: Automatic Dataflow Planning for Tile-Based Languages on Spatial Dataflow Accelerators

## 核心问题与洞察

空间数据流加速器（Tenstorrent、Cerebras、Graphcore、SambaNova、Groq、MTIA、Trainium、Dojo）围绕**显式的、编译器管理的数据移动**组织计算：数据经片上网络（NoC）在核间直接转发，绕开大容量共享 cache 与高延迟片外内存，每比特能耗与延迟远低于"来回访存"（§1）。Tenstorrent 的典型 2D mesh 上 **64 个核可同时访问各自 scratchpad，聚合峰值带宽约 24.5 TB/s**，显著高于 NVIDIA H100 的 6 TB/s L2 带宽。

但这也带来严峻的**可编程性**问题（§1）：性能强烈依赖映射——哪块计算放哪个核、数据如何分区到本地内存、流量如何在网络上调度；朴素映射会造成负载不均、网络拥塞、核闲置或片外流量爆炸。现实后果是用户只能依赖厂商**手工优化的库**（覆盖 matmul、卷积、注意力等少数 kernel），既锁死可移植性，也无法试验新 kernel。

作者的**核心洞察**来自一个架构性质的对比（§1）：
- 在 GPU 这类以访存为中心的架构上，**grid 层由硬件管理**——硬件调度器把 block 动态分给 SM，cache 隐式捕获跨 block 复用，编译器对 grid 级放置、执行顺序、通信几乎无权；**block–thread 层则软件定义**，这正是 Triton、TileLang、CuTile、Tilus、Taichi 等 tile 语言及其编译器的战场。
- 空间数据流加速器**几乎取消了大一统 cache 与硬件调度器**，把核、网络、内存全部显式暴露。于是原本由硬件负责的 grid 级调度、放置、通信，必须由编译器在**编译期**做出。

这既是负担也是机会：**因为硬件对软件透明，数据流架构比访存中心架构更可预测**——只要硬件信息足够，编译器就能推理不同调度的性能并推导出好的静态映射。TileLoom 因此承担"GPU 上本该由硬件调度器与运行时做的事"，把它搬到编译期。

## 核心设计

### 1. 三段式编译栈（§2.1，图 2）
- **前端**：接受 tile 级 DSL（当前支持 **Triton** 与 **Helion**）及 launch grid 描述；先探索候选 block 形状（复用各自 Python 调参栈），再 lower 到自定的**数据流无关 MLIR**（`affine + linalg + scf + arith`）并归一化。所有访存地址须"仿射化"为 tile 索引与 tile 内索引的仿射函数，tile 内 `linalg` 计算在规划期不变；Triton 侧用 `tritonshared` 降到 MLIR 后加自定义 affinization pass。
- **数据流规划**：决定逻辑 tile grid 如何落到物理核与时间上，并推导数据移动计划（每个 tile 放哪、何时拷贝、如何广播/共享）。
- **后端**：把数据流感知 IR 降到 **TT-Metalium**（Tenstorrent 的 C API）生成各核可执行文件；桥梁是对 block 级计算图做**生命周期分析**以决定 buffer 分配与同步。

### 2. 时空映射的搜索空间（§2.2）
映射后循环结构为（Listing 2）：最外层 `affine.parallel (%x,%y)` 直接对应 **8×8 mesh 的物理核**；其内 `affine.for %tx/%ty` 枚举**波次（wave）**，每次把一批逻辑 tile 分到可用核，波次顺序决定 tile 遍历阵列的时间调度；最内 `scf.for %k` 仍是核内串行循环。设计空间由三个**耦合**选择刻画：（1）每个原始并行维可映射到**零个或多个空间维**（映射即按该维尺寸分块并引入新外层 `affine.parallel`）；（2）一个并行维被多个空间维分块时（如同时按 x 与 y），**分块顺序**决定 tile 的空间布局与执行调度，从而暴露不同的复用机会与通信代价；（3）空间维用尽后，剩余并行维变为**时间维**，其次序决定 tile 如何分批上阵列、以何顺序重访全局迭代空间，直接影响时间复用与 NoC 流量形状。

### 3. 复用分析与数据移动（§2.3）
对固定映射，TileLoom 依据"访存的仿射表达式里出现了哪些归纳变量"判定复用：不依赖空间索引 `%x` → 沿该维**空间可复用**；不依赖时间循环变量 `%tx` → **时间可复用**；只依赖顺序索引 → 纯核内复用。信息以**复用注解**挂在访存操作上。

- **空间复用与广播**：基线是每核直接从全局加载。若某 load 沿一维空间可复用，可由**生产者核**加载一次再沿该维转发（如沿 mesh 每行），接收核缓存本地副本；若沿多维可复用，可先在所有行（列）复制再独立一维广播，或用**波前**扫过阵列——三者在 NoC 流量、延迟、本地 buffer 占用上权衡不同。TileLoom 按硬件描述枚举**所有合法广播模式**并组合所有访存操作形成设计空间。
- **时间复用与循环提升**：手段是**选择在哪个循环层级发起 load/广播**。提升穿过"访存不依赖"的循环可增复用而**不增大缓冲**；提升穿过"依赖"的循环则按该循环跨度扩张缓冲（如需缓存整条 `A[tm, 0..K_tiles-1]`）。TileLoom 对每个 load 枚举所有合法提升层级、算 buffer footprint 并**丢弃超容量选项**。
- 空间与时间复用**正交**：一个 tile 可仅时间复用、仅空间复用或两者兼有，本质都是"在固定循环序下决定何时首次加载、本地保留多久"。最终产出带注解的循环结构（Listing 5），指明每个 tile 在各时刻位于哪层内存、发生哪些 NoC 传输。

### 4. `df` 硬件描述方言（§2.4）
用自定义 MLIR dialect **`df`** 描述硬件，按层供不同 pass 消费：**Scale-out 层**用 `df.spatial_dim` 声明抽象空间维、`df.core{scaleout, scalein}` 声明按这些维索引的核集合、`df.interconnects{components, map, bandwidth}` 用**仿射映射**声明拓扑与每链路带宽（如 `affine_map<(d0,d1)->((d0+1) mod 8, d1)>` 表达水平环，modulo 编码回绕）；**内存层**用 `df.memory` 与 `df.mux` 声明 1-to-N 连接（"每核访问自己的 scratchpad"、"4×4 边缘核共享一个 DRAM 通道"），实测 Wormhole 参数如实写入：每核 L1 约 **1.5 MB**、带宽 60，4 个 DRAM 通道各 12 GB、带宽 267，两条 NoC 各 28；**核内层**用 `df.mat / df.vec / df.scalar` 经 `scalein` 挂载（如 `df.mat{shape=[32,32,32], throughput=98}`）。好处是每个 pass 只依赖它真正需要的细节，且同一描述可细化到面积/功耗以支持**映射与硬件配置的联合探索**；作者另给出 **1D 三重环**（类 IBM Spyre，32×2 核）的描述，证明 `df` 不止能表达 2D mesh。

### 5. 分层性能模型（§2.5，图 4）
从最内层循环向外聚合。**计算代价**：按 `linalg` 语义还原并行迭代空间，$N$ 个独立 intrinsic 映射到 $U$ 个同类单元、每单元每周期发 $r$ 个时，时间约 $N/(U\cdot r)$ 周期；再按依赖与资源共享切成串行段、段内取并行算子最大值。作者不追求精确模拟指令调度器，只要足以区分计算受限与带宽受限。**重叠**：假定双缓冲 load–compute–store 流水，迭代 $I$ 次的最内层循环总时间约 $(I-2)\cdot\max(T_{compute},T_{load}+T_{store})$ 加填充排空项。**NoC 争用**：每个 load/store 已标注为全局访问或某种广播并记录占用的链路子集（逐行广播只用 `%noc_h`、全 mesh 广播两者皆用），模型按链路分组把标称带宽按并发传输数分摊，不相交链路视为并行、重叠链路视为时分复用。最后取 top-$k$ 候选进后端做代码生成与**真机 profiling** 选 top-1。

## 关键证据

平台：Tenstorrent **Wormhole**（8×8 核）与 **Blackhole**（12×10 核）；因专有规格不可得，作者用孤立微基准反推矩阵/向量吞吐与有效 NoC、DRAM 带宽写入 `df`。编译在双 16 核 Xeon Gold 6326 / 512 GB DRAM 上完成，前端按 kernel 可用性选 Triton 或 Helion，后端走 TT-Metalium。

- **FlashAttention（图 5）**：非因果版本，head 数 64–128、序列长 1024–16384，几乎所有配置对 TTNN 都有 **1.88–2.06×** 提升。收益来自对注意力操作数的复用——TileLoom 的放置让 **key tile 在片上被多个 query/value tile 复用**，而 TTNN 默认映射反复从 DRAM 重载这些操作数。
- **FlashDecode（图 6）**：query 长为 1 后该维不再提供空间并行，并行主要来自 batch 与 KV 归约切分，规划空间大幅缩小，更多考验块级代码与跨核 gather-reduce 编排。结果 TileLoom **平均约达 TTNN 的 85%** 而非超越——TTNN 对该算子做了专门调度与归约优化。
- **Mamba Chunk Scan（图 7）**：TTNN 无融合实现（基线由既有算子拼装），TileLoom 用融合的 Helion kernel 取得 **10×–55×**——既是融合之功也是规划之功；数据流架构尤其依赖片上 NoC 复用且片外带宽常低于 HBM GPU，不融合会让中间张量反复落盘。
- **GEMM（图 8，表 2）**：M/K/N 从 256 扫到 16384。TTNN 的 GEMM 已达峰值约 **70%**，是强基线；TileLoom 总体持平——Wormhole **0.95×**（GEMM 常为计算受限，减少片外流量收益有限，且尚未包含 TTNN 手调库的全部优化），Blackhole **1.10×**。原因是 Blackhole 的 FP16 峰值吞吐提升 **2.53×** 而片外带宽只提升 **1.78×**，计算/带宽比上升使 kernel 更易带宽受限，放大规划价值。
- **形状敏感性（图 9）**：固定 M=N=32768 变 K 时（K 在核内串行映射）双方走势接近；固定 M=K=32768 变 N 时最优数据流显著变化——N 接近 M 时二维广播更优，N 远小于 M 时一维策略更优。作者还指出 TTNN 的**启发式会选错**：M,K,N=32K,32K,512/1024 这类小 N 大 M 场景它选了较慢的 TT-2D，根因是对 M/N 比值的固定阈值。
- **消融（表 3，图 10–11，表 4）**：空间复用平均**削减 70% 的 DRAM 访问**，收益在小 GEMM 上最大、随规模递减（符合 roofline）；时间复用最多带来 **1.12×** 提速，仅在 M 或 N 大、K 小（带宽受限）时有意义。性能模型单独使用相对实测的几何平均误差 **17%**，但能正确捕捉计算/带宽受限的转折。top-5 比 top-1 高 **7%**、top-2 已拿到 **4.7%**，超过 top-3 后收益饱和而编译时间近乎线性；1×8 环拓扑对 $k$ 最不敏感（强映射本来就少），4×8 与 8×8 的搜索空间更大。

## 隐含假设与批判性分析

1. **"核内微架构固定"把最难的优化推给了别人**。作者明说 TileLoom 把每个核当作**原子单元**，只建模核间多级内存与 NoC。这在"核内已有成熟后端（TT-Metalium）"的机器上可行，但对核内仍有巨大调度空间的架构（Cerebras 晶圆、SambaNova 可重构数据流），核内与核间优化是耦合的——固定核内会让"全局最优"退化为"给定核内实现下的最优"。Wormhole 上 GEMM 的 5% 差距被归因于"未含 TTNN 手调库的微架构优化"，恰说明核内空间未被覆盖。
2. **性能模型只保证"排序正确"，17% 误差仍相当大**。作者诚实地定位为"不做周期精确、只要能区分受限类型"。但 top-$k$ 实验显示仅靠模型时 8×8 mesh 上 top-1 比 top-5 低 7%，即**模型确实会误排**，必须靠真机 profiling 兜底。这削弱了"编译期静态规划"的纯度：实际流程仍是"模型筛 + 硬件验"，与 autotuning 的边界变模糊；而对一个宣称"数据流架构比 GPU 更可预测"的工作，17% 误差本身就是反例。
3. **评测基线的构造方式显著放大了结论**。Mamba Chunk Scan 的 10×–55× 是与**未融合**的 TTNN 组合实现相比（作者也承认这类融合差距在 Tenstorrent 官方报告中常见）。真正体现规划价值的是 FlashAttention 的 1.88–2.06× 与 GEMM 的 0.95–1.10×；把两类收益并列在摘要与结论里，容易让人高估编译器的作用。
4. **硬件参数靠微基准反推，可移植性被打折**。无法拿到专有规格，只能测出吞吐与有效带宽再写进 `df`；这使新架构上的首次部署必须先做一轮硬件刻画——恰成了它宣称要摆脱的"厂商依赖"的新版本。1D 三重环只证明"能描述"、无实测；跨架构证据只有同一厂商、同为 2D mesh 的两代芯片。
5. **"仿射化"前提对真实 kernel 是硬约束**。复用判定完全依赖"某个归纳变量是否出现在访存地址的仿射表达式中"。任何数据依赖索引（稀疏注意力、动态路由 MoE、gather/scatter）都会破坏该前提，而这类 kernel 占比在上升；四个 benchmark 全是规整仿射访问，未触及边界。
6. **缺少与 autotuning 的直接对照，成本也未汇总**。TileLoom 用前端的 Python 调参栈选 block shape，再叠映射搜索与 top-$k$ profiling——那么"比 TTNN 好 1.88–2.06×"里有多少来自规划、多少来自调参预算？消融缺"同预算随机搜索"这一最直接基线，表 4 也只给 top-$k$ 编译时间。

## 关联脉络

- **直接对照基线**：TTNN（GEMM 已达峰值约 70%，Flash Decode 有专门调度）及其 TT-1D / TT-2D 手写数据流模板——TileLoom 的核心论点是"搜索能超越固定模板，且不会像启发式那样在阈值附近选错"。
- **同族 tile 语言与编译器**：Triton、TileLang、CuTile、Tilus、Taichi、Halide / TVM——战场是 **block–thread 层**，TileLoom 抬到 **grid 层**；参见 [[Triton]]、[[LLVM]]。
- **空间加速器的映射与协同设计**：Spatial、Plasticine、T2S、HeteroCL、AutoSA、TensorLib、Rubick；Timeloop/Accelergy、MAESTRO/MAERI；CGRA/FPGA 侧的 DSAGEN、MLIR-to-CGRA、Morpher、CaSMap；以及 AMOS、LISA 等面向特定架构族的编译器。差别在于 TileLoom **以核为原子单位**、只建模核间内存与 NoC。
- **同批次工作**：[[MPK-OSDI26]]、[[VTC-OSDI26]]、[[GraCE-OSDI26]]、[[Soi-WarpSpecialization-OSDI26]]——TileLoom 走"枚举设计空间 + 解析模型 + top-$k$ 真机打分"，与 Soi 等人"约束求解换最优性保证"形成对照：前者覆盖面更广（端到端可执行），后者保证更强（但限定单层循环）。
- **上层与应用**：[[FlashAttention]] 与 Mamba 类线性注意力在非 GPU 加速器上的落地；对 [[Compute-IO-Overlap]]、[[Quantization]] 等需重排数据流的优化，它提供可复用的编译通道。
