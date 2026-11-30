---
type: paper
title: 调度即求解符号：数据流架构上 Tile 程序的免调优编译
full_title: "Schedules Are Solvable Symbols: Tuning-Free Compilation of Tile Programs on Dataflow Architectures"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857138.pdf]]"
source_md: "[[3828523.3857138.md]]"
tags: [dataflow-architecture, compiler, mlir, cp-sat, tile-dsl, tenstorrent]
updated: 2026-11-29
---

# 调度即求解符号：数据流架构上 Tile 程序的免调优编译

> **原题**：Schedules Are Solvable Symbols: Tuning-Free Compilation of Tile Programs on Dataflow Architectures

## 核心问题与洞察

现代 AI 与 HPC 加速器越来越多地暴露**空间数据流特性（spatial dataflow features）**——即软件可见的数据搬运与执行重叠机制，包括核间通过片上网络（NoC）进行转发与多播（multicast），以及核内异步传输、双缓冲（double buffering）与生产者–消费者同步（§1）。这类架构将调度职责从硬件转移给编译器，同时也使静态调度的性能变得可预测。然而，现有软件栈仍存在明显断层：
1. **厂商人工算子库（如 TTNN、cuDNN）**：性能优异但专家知识固化，难以跨代际硬件或新算子复用。
2. **基于 GPU 范式的 Tile 级 SPMD DSL（如 Triton、TileLang、Tilus）**：依赖基于实测 Profiling 的自动调优（auto-tuning）或固定启发式规则，将执行抽象为由硬件调度网格与缓存的线程块，导致空间数据流特有的核间映射、NoC 通信复用与核内显式流水线机会未被充分利用。

本文的核心洞察在于：**Tile 级 SPMD 程序天然蕴含了规划两级数据流所需的全部结构，而硬件显式性使静态优化成为可能**（§1）：
- **核间层面**：SPMD 网格由规则的同构块程序实例组成，直接暴露并行维度与跨核数据复用机会；
- **核内层面**：每个块程序内部包含加载、计算、存储与同步的异构指令序列，为异步流水线编排提供了明确结构。

难点在于两级调度**强耦合且包含大量整数参数**（Tile 尺寸、缓冲分配、流水线深度）：核间映射决定数据到达速率与复用模式，进而约束核内可用 L1 SRAM 与流水线阶段；反之，核内双缓冲决定本地内存占用与数据驻留时长，反过来限制合法块大小并改变最优网格映射。若过早固定参数则掩盖权衡，若穷举组合则空间爆炸。为此，本文提出 **Loom**，将编译建模为**硬件显式的静态约束优化问题**：枚举离散的拓扑映射与通信候选，同时在每个候选内部将块尺寸与流水线开关保留为**符号变量（symbols）**，基于参数化硬件描述推导合法性约束与延迟表达式，在编译期通过 CP-SAT 求解器联合决策，实现无需逐算子 Profiling 的免调优编译。

---

## 核心设计

Loom 的端到端编译流程包含六个阶段（§2.1, 图 1–2），围绕“符号化 IR—虚拟缓冲区具象化—拓扑剪枝—HEG 建模与 CP-SAT 求解”四项核心机制展开：

```text
Helion SPMD ──(Stage 1)──▶ 数据流无关 Symbolic MLIR ──(Stage 2)──▶ 数据流感知 MLIR (loom.vb)
                                                                          │
                                                                     (Stage 3) 物理缓冲图着色具象化
                                                                          ▼
目标可执行文件 ◀──(Stage 6)── CP-SAT 求解与常量回代 ◀──(Stage 5)── HEG 构建与约束生成 ◀──(Stage 4)── 拓扑/NoC 候选生成与剪枝
```

### 1. Symbolic MLIR：贯穿编译流水线的一等符号变量（§2.2）

标准 MLIR 缺少既有源码级稳定名称、又有有限值域且能作为 SSA 值参与 IR 变换的编译期未知量。Loom 引入 `loom.sym` 操作：
```mlir
%0 = loom.sym @tile_b { upper_bound = 16 : index }
```
该操作分离了两种语义：**SSA 结果 `%0`**（`index` 类型）可直接参与仿射算术、循环边界、张量形状、内存分配与多播区域计算；**标签 `@tile_b`** 保留 Helion 源码名称（如 `hl.tile([m, n])` 中的 `@tile_m`、`@tile_n`）或编译器新增的空间分块/流水线旋钮，直接作为 CP-SAT 变量名。求解完成后，各 `loom.sym` 被替换为最优常量，使全部优化决策可直接追溯至源码符号与硬件瓶颈。

### 2. 虚拟缓冲区（`loom.vb`）与复用感知具象化（§2.3–§2.4, 图 3–5）

Stage 1 产出的 MLIR 将块内计算表示为基于 SSA 张量的 `linalg` 操作，尚无法表达核内异步流水线所需的内存可写与数据就绪状态。Stage 2 将 SSA use-def 链重化（reify）为环形缓冲区语义的**虚拟缓冲区协议（`loom.vb`）**，提供四个同步原语（图 3–4）：
- 消费者侧：`loom.vb.acquire`（等待足够可读数据）与 `loom.vb.release`（释放已读容量）；
- 生产者侧：`loom.vb.reserve`（等待足够可写空间）与 `loom.vb.commit`（提交新产出数据）。

由于每个物理化后的 `loom.vb` 均需占用片上存储（`loom.mem.alloc`）与计数信号量（`loom.sem.alloc`），Stage 3 执行两级复用优化以节省稀缺的 L1 容量并扩大可行 Tile 空间（§2.4, 图 5）：
1. **排他交接（Exclusive handoff）合并（图 5a）**：当操作原地更新操作数或结果仅被单一下游算子消费时，直接合并为同一 `loom.vb`，同时节省内存与信号量；
2. **基于活跃性分析的图着色复用（图 5b）**：对形状兼容且生命周期不重叠的独立 `loom.vb` 构建冲突图并着色，使其共享同一物理 `loom.mem.alloc` 存储区，但保留各自的 `loom.sem.alloc` 以维持正确的流水线同步序。

### 3. 拓扑感知候选生成与空间复用剪枝（§2.5）

Stage 4 根据架构描述中的核心阵列组织（图 2）与 NoC 能力，将逻辑 SPMD 网格映射到物理核心并重写核间通信：
- **灵活逻辑视图映射**：不强制程序轴与物理二维阵列维度一一对应，例如当批大小较小而序列较长时，可将 $8 \times 8$ 阵列逻辑划分为 $2 \times (4 \times 8)$，其余网格维度转为时间循环执行。
- **基于支配偏序的剪枝**：为避免“核心视图 × 程序轴排列”产生组合爆炸，Loom 为每个程序轴计算三元组评分 `(ParallelExtent, ReuseVolume, ReuseAccessCount)`，构建支配偏序（仅当某轴在三个指标上均被另一轴支配时才强制排在其后），仅枚举该偏序的线性扩展。该策略在 GEMM 上剪除了高达 **93%** 的合法映射候选。
- **跨核空间复用与 NoC 重写**：分析全局内存仿射访问表达式，识别沿空间维度不变的访存，将其重写为带多播信息的 `loom.copy` 操作（如 `multicast : [8, 1] region : (TL : [0, %2], BR : [7, %3])`）。

### 4. 分层执行图（HEG）与 CP-SAT 联合求解（§2.6–§2.7, 图 6, 式 1–9）

Stage 5 为每个保留的调度候选构建**分层执行图（Hierarchical Execution Graph, HEG）**，以递归语法显式表达加载、计算、存储之间的潜在重叠结构（式 1–4）：
$$g ::= \mathsf{pipe}(\ell, g', s) \mid \mathsf{for}(i, g') \mid c \mid g; g$$
- 顺序组合 $g_1; g_2$ 延迟相加（式 5）；循环 $\mathsf{for}(i, g')$ 乘以符号迭代次数 $i(\mathbf{x})$（式 7）；
- 流水线节点 $\mathsf{pipe}(\ell, g', s)$ 引入 2-bit 流水线开关 $\mathbf{b}_g = (b_g^{\ell m}, b_g^{ms}) \in \{0, 1\}^2$，分别控制“加载–计算体”与“计算体–存储”边界是否开启异步重叠（式 6），延迟在串行之和 $\ell_g + m_g + s_g$ 与三段取最大值 $\max(\ell_g, m_g, s_g)$ 等四种组合间自动权衡。

结合**解耦架构描述**（§2.7, 图 2）——由硬件规格书提供核心拓扑与容量等结构属性，由一次性隔离微基准测试离线标定内存/NoC 带宽与原语吞吐——Loom 为每个候选构建如下 CP-SAT 问题（式 8–9）：
$$(\mathbf{x}_{cdt}^\star, \mathbf{b}_{cdt}^\star) = \arg\min_{\mathbf{x}_{cdt}, \mathbf{b}_{cdt}} T_{r_{cdt}}(\mathbf{x}_{cdt}, \mathbf{b}_{cdt}) \quad \text{s.t.} \quad \Phi_{cdt}(\mathbf{x}_{cdt}, \mathbf{b}_{cdt})$$
约束 $\Phi_{cdt}$ 联合涵盖正整数上界 $x_k \le U_{cdt,k}$、硬件对齐 $x_k \equiv 0 \pmod{a_{cdt,k}}$、含双缓冲额外开销的片上容量限制 $\text{L1Footprint}_{cdt}(\mathbf{x}, \mathbf{b}) \le C_{\text{L1}}$，以及原语与通信合法性谓词。最终在所有可行候选中取建模延迟最低者具象化并降级生成目标代码。

---

## 关键证据

实验在两代 Tenstorrent 空间数据流加速器上开展（§3.1, 表 1）：**Wormhole**（$8 \times 8$ 核心阵列，108 MB 片上 SRAM，288 GB/s GDDR6，64 FP16 TFLOPS）与 **Blackhole**（$12 \times 10$ 核心阵列，180 MB 片上 SRAM，512 GB/s GDDR6，162 FP16 TFLOPS），对比厂商手写算子库 **TTNN** 与基于调优的编译器 **TileLoom**（OSDI '26）。所有 Loom 结果均开箱即用，无需针对算子或形状做现场 Profiling。

### 1. 跨代际与跨算子端到端性能（§3.2, 表 2, 图 7–10）

| 算子 | 对比基准 | Wormhole 表现 | Blackhole 表现 | 关键机制归因 |
|---|---|---|---|---|
| **GEMM** | vs. TTNN / TileLoom | **0.989×** TTNN / 1.050× TileLoom | **1.160×** TTNN / 1.069× TileLoom | 通信敏感形状如 `(16K, 256, 16K)` 选用 2D 正交广播，相对 TileLoom 最高达 1.84×；在 `(16K, 16K, 256)` 主动关闭双缓冲以换取更大 $M, N$ Tile |
| **Flash Attention**（非因果） | vs. TTNN（TileLoom） | **2.293×**（TileLoom 为 1.940×） | **2.151×**（TileLoom 为 1.980×） | 2.07×–2.42× 全面超越 TTNN 与 TileLoom，受益于拓扑映射与跨核 NoC 复用重写 |
| **Flash Decode** | vs. TTNN（共同子集* / 全集） | **0.979×*** / **1.011×**（峰值 1.24×） | **0.989×*** / **1.169×**（峰值 1.42×） | TileLoom 仅支持部分形状（0.840×/0.870×）且部分失败；Loom 覆盖全部形状并并行化归约维 |
| **Mamba Chunk Scan** | vs. TileLoom（融合版） | 几何平均 **1.21×**（峰值 1.40×） | 几何平均 **1.54×**（峰值 1.73×） | 全形状稳定领先；随 Chunk 尺寸 $C$ 增大（如 128→256），片上数据复用映射收益显著放大 |

### 2. 编译开销（§3.3, 表 3）

在 GEMM 上的编译耗时对比表明，Loom 在保持与 TileLoom 同量级编译速度的同时产出更优候选：
- **Top-1 搜索**：Loom 平均耗时 **6.74 s**（TileLoom 为 5.75 s，增加 17.2%），但平均相对 TTNN 加速比从 0.948× 提升至 **0.989×**（+4.3%）；
- **Top-5 搜索**：Loom 平均耗时 **34.21 s**（TileLoom 为 27.66 s，增加 23.7%），平均加速比从 1.029× 提升至 **1.089×**（+5.8%）。

### 3. 消融验证与模型准确性（§3.4, 图 11–13）

- **候选排序准确性（图 11）**：针对 GEMM 对比求解器排序 Top-5 候选的实测性能，绝大多数形状下求解器排第一的候选即为实测最优；仅在最左侧极度偏斜（highly skewed）的形状上因微架构细节差异出现偏差。
- **块尺寸局部最优性（图 12）**：固定空间映射后，将 $(M, N, K)$ 块尺寸在相邻合法对齐值间扰动（最多 $3^3 = 27$ 组配置），求解器所选配置在几乎所有形状上均位于实测分布的顶部须线处或极接近局部最优。
- **分析模型保真度（图 13）**：模型因刻意抽象掉固定内核启动开销、流水线预热、同步成本与小矩阵利用率不足，在绝对 TFLOPS 数值上会高估小/瘦长形状，但准确刻画了计算受限与带宽/并行受限区间的相对趋势，足以支撑高效的剪枝与排序。

---

## 隐含假设与批判性分析

1. **规则与对称 SPMD 网格的前提假设（§2.6 适用范围）**：HEG 延迟模型依赖各 SPMD 块实例具有相同执行结构与一致的符号循环边界。对于**非规则或非对称工作负载**（如带三角掩码的**因果 Flash Attention**、变长/Ragged 序列、稀疏计算或动态 MoE 路由），不同核心承担的计算量存在位置相关性，无法直接用单一对称 HEG 表达式建模；正因如此，§3.2.2 在评估 Flash Attention 时仅选用了非因果（non-causal）变体。
2. **理想化解析模型在极偏斜/小形状上的盲区（§3.2.4, §3.4）**：由于静态模型忽略了内核启动固定开销、同步延迟与阵列未满载惩罚，当分块无法整除物理核心阵列（如 Blackhole 上 `L=5760, C=384` 的 Mamba Chunk Scan 加速比回落至 1.34×）或矩阵极度偏斜（如 `(256, 256, 2K)`）时，Top-1 排序与块尺寸选择可能偏离实测最优。作者亦指出实践中可结合轻量级 Top-$k$ 上机实测兜底。
3. **单一前端与跨硬件家族的泛化验证边界**：当前实验前端仅对接 Helion DSL，且实测平台局限于同一厂商（Tenstorrent）的两代二维网格架构（Wormhole 与 Blackhole）。尽管 §2.7 论述了模型向异构单元与多级存储扩展的潜力，但在非 Tenstorrent 数据流芯片（如 Cerebras WSE、SambaNova RDU）或具备显式异步 DMA 特性（如 NVIDIA Hopper TMA/WGMMA）的 GPU 上的编译效果仍有待实证。
4. **复杂融合图下的编译扩展性风险**：即便在 GEMM 上已剪枝 93% 候选，Top-1 编译仍需 6.74 s、Top-5 需 34.21 s。对于包含更多并行轴与深层嵌套 `pipe` 节点的复杂多算子融合图，二进制流水线变量 $\mathbf{b}_g$ 与候选数量增加可能显著推高 CP-SAT 求解时间。

---

## 关联脉络

- **空间数据流编译器与映射框架**：直接对标并超越同时期 Tenstorrent 自动调优编译器 [[TileLoom]]，并与同源工作 [[LISA]]、系统级晶圆编译器以及早期 CGRA/FPGA 映射与建模工作 [[Timeloop]]、[[MAESTRO]]、[[Spatial]]、[[Plasticine]]、[[AMOS]] 形成演进脉络。
- **Tile 级张量编程与调度优化**：前端承接 [[Helion]] SPMD 表达，方法论上与 [[Triton]]、[[TileLang]]、[[Hidet]]、[[Ansor]] 等依赖 Profiling 调优或学习代价模型的系统形成“免调优符号求解 vs. 实测调优”的路线对比，也呼应了多面体与 SAT 调度工作（如 [[Pluto]]、[[Tiramisu]]、[[SAT-MapIt]]）。
- **底层基础设施与目标架构**：基于 [[MLIR]] 构建 `loom.sym` 与 `loom.vb` 扩展，面向 [[Tenstorrent]]（Wormhole / Blackhole）硬件及其厂商算子库 [[TTNN]] 进行验证，并在 [[FlashAttention]]、[[FlashDecoding]] 与 [[Mamba]] Chunk Scan 等现代 AI 算子上展示效果。
