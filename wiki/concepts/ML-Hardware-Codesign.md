---
type: concept
title: 机器学习软硬件协同设计 (ML-Hardware Co-design)
aliases: ["ML-Hardware Co-design", "Hardware-Algorithm Co-design", "Kernel DSL", "Accelerator NoC", "PPA Prediction", "Roofline Co-design"]
tags: [hardware-codesign, kernel-dsl, noc, collective-communication, dataflow-architecture, sparse-convolution, ppa-estimation, execution-trace, blackwell, pipeline-codesign]
updated: 2026-11-30
---

# 机器学习软硬件协同设计 (ML-Hardware Co-design)

**软硬件协同设计**在这里指的不是「为某个新加速器写一个编译器」，而是**当对称缩放停止时，性能只能从算法的结构与硬件的实际瓶颈对齐处挤出来**。Dennard scaling 结束后的每一步提升都伴随一处不对称：张量核吞吐翻倍而共享内存与 exp 单元滞后（[[FlashAttention-4-MLSys26]]）、互连带宽落后算力（[[ParallelKittens-MLSys26]]）、片上集合通信成为众核瓶颈（[[DirectComputeAccess-MLSys26]]）、稀疏卷积的预处理开销超过主计算（[[Spira-MLSys26]]）。

于是协同设计分裂成四个层次，证据也按这四个层次排开：**结构对齐**（改硬件让协议与数据结构的必然耦合显式化）、**抽象对齐**（改内核语言让开发者能直接表达硬件约束）、**流水线重设**（当某级硬件不再同比扩展时重排整个流水）、**基础设施**（让协同设计本身的搜索成本降下来）。前三层各自都有「收益恰好等于某一处不对称的量」的特征，第四层则是在为前三层提供可复用的账本。

---

## 一、问题轴

| 问题 | 量化锚点 | 谁在回答 |
|---|---|---|
| 片上集合通信成为众核加速器的瓶颈，而 AXI 一旦支持多播就必然需要归约 | 组播 geomean **2.9×**、归约 **2.5×**；路由器面积 +16.5%，但落到 cluster tile 上不足 **1%** | 互连直连算子单元的 NoC（[[DirectComputeAccess-MLSys26]]） |
| 稀疏卷积的核映射预处理开销与主计算同量级 | 端到端平均 **1.68×**、最高 **3.04×**；首层排序加打包只占推理 **1.3%** | 利用体素整数/有界/连续性的索引与数据流（[[Spira-MLSys26]]） |
| 同步式执行模型把一层切成几十个内核 | H100 上一个 decoder 层是 **10 个内核**、32 层 **320 次调用**；数据流架构上每个 token 只需 **4 次** | KernelLooping + BatchStreaming（[[Dataflow-Is-All-You-Need-MLSys26]]） |
| PPA 估计依赖仿真，跨工艺节点与优化风格泛化差 | 每设计 **0.12 s**，对照 Yosys+OpenSTA 的 680 s；area 通过率 **71.6%** 对 58.0% | 条件化 LLM + MoE 回归头（[[RocketPPA-MLSys26]]） |
| 缺少可共享的负载基准，协同设计无法对账 | 同一轨迹上 MLP-MP 的暴露通信达到总计算的 **128 倍** | 标准化执行迹 schema（[[Chakra-MLSys26]]） |
| 张量核翻倍而共享内存与 exp 单元滞后 | 峰值 **1613 TFLOPS** 约合 B200 理论最大值的 **71%** | 重设异步流水线 + 部分软件模拟 exp（[[FlashAttention-4-MLSys26]]） |
| 互连带宽落后算力，通信成为多卡内核瓶颈 | 相对不重叠基线 **1.06–1.68×**；非重叠通信降到 **1% 以下** | 八原语抽象 + 统一模板（[[ParallelKittens-MLSys26]]） |
| GPU 矩阵核寻址复杂，手写又难又慢 | 注意力上比 PyTorch eager 快 5–294%（调和平均 **101.7%**） | 符号化 Python DSL 自动算地址（[[Wave-MLSys26]]） |
| AMD 峰值内核仍靠手写汇编 | GEMM 比 Triton 快 **1.3–3.0×**，注意力反向 **1.8–2.5×** | tile 抽象迁到 CDNA + 显式寄存器 pinning（[[HipKittens-MLSys26]]） |

---

## 二、机制谱系

### 1. 结构对齐：让「必然耦合」显式化

[[DirectComputeAccess-MLSys26]] 的起点是一条协议推理而不是性能猜测：AXI 一旦支持多播，就必然需要归约——manager 发一个 AW、多个目的地各回一个 B，网络必须把这些 B 合并成一个响应；反之多 manager 的归约也需要把结果多播回去。所以「只加组播」在协议上不成立，三个归约操作里只有 `LsbAnd`（barrier 用）是额外引入的。实现上靠 `AWUSER` 字段携带地址掩码与 opcode，NI 把地址掩码翻译成 X/Y 坐标掩码（flit 头里需要坐标而非地址），用 `leading_zero_counter` 在并发归约间仲裁以避免死锁。

它的收益结构值得单独记：4×4 mesh 上 1–32 KiB 传输的 geomean 是组播 2.9×、归约 2.5×；barrier 从软件版每增一个 cluster 多 3.3 周期降到硬件版 1.3 周期，与理论值 3 与 1 吻合——省掉的是 read-modify-write。而面积代价大部分落在路由器上（+16.5%），摊到 5.6 MGE 的 cluster tile 只剩不到 1%：**协同设计的成本必须按它所在的那一层结算**。

[[Spira-MLSys26]] 是同一思路在软件侧的例子，而且它利用的是**数据结构的代数性质**而非硬件特性：只要第一层输入坐标字典序有序，整个网络就保持有序（submanifold 层输出等于输入，下采样层最快实现本就靠排序去重），于是可以只在首层排一次序、之后零预处理。z-delta 把 K³ 个偏移按「同 x、y，连续 z」分组，每组只对 z 最小的锚点做一次二分，其余从返回位置做至多 K-1 步线性扫描——合法性由**整数性**保证（(x,y,z) 与 (x,y,z+sp) 之间不可能存在同 (x,y) 的合法坐标）。打包索引进一步利用有界性（12/12/8 位）把下采样舍入变成位掩码运算，并让打包值保持字典序且对加法同态。

### 2. 抽象对齐：把硬件约束暴露给写内核的人

[[HipKittens-MLSys26]] 的出发点是编译器的一处退化：HIPCC 不允许把 AGPR 作为矩阵指令输入（尽管硬件支持），于是对同时含矩阵与向量操作的 kernel 会插入冗余的 `v_accvgpr_read`。它给出的不是更好的自动调度，而是**显式寄存器 pinning**——开发者自己把 tile 绑到具体寄存器，接口与编译器管理的 register tile 完全一致、两种方式并存。三档内存的取舍也随之分化：寄存器层默认用最小 MFMA 形状（调度自由度最大）、共享内存层反过来「识别常共同出现的布局组合」给这些组合配无 bank conflict 的 swizzle、全局内存层则对 **HBM 地址**做 swizzle 而不是对共享内存地址（因为 AMD 支持 HBM 直达共享内存的异步加载）。

[[Wave-MLSys26]] 站在相反的一侧：不暴露硬件、而是把地址计算自动化。核心数据结构是 **index sequence**（每维映射到基址、每线程元素数、同线程内跨步的三元组），索引用稀疏乐观数据流分析双向传播，格元素的 provenance 序为 `p_mma > p_reduce > p_mem`——即「没吃到 MMA 引擎或 subgroup 内归约会掉一个数量级」这条经验被直接编码成传播优先级。于是 `mma` 要求每线程 4 个元素这件事会反推到 read/write，访存自动变成宽度 4 的向量。它的性能来源也印证了这条设计：Llama-2-13B 上 Wave 每工作组用 25 KB LDS 而 Triton 完全不用，per-CU occupancy 是 0.566 对 0.622——**用略低的占用换更高的端到端吞吐**。

[[ParallelKittens-MLSys26]] 处理的是「抽象该暴露哪种机制」。三种跨设备传输的粒度与效率差了三档：copy engine 效率最高（达理论峰值 **81%**）但要 **≥256 MB** 连续消息才饱和；TMA 只需 **2 KB** 就到 **74%**；寄存器级 `ld/st` 在 128 B 粒度可用却需要约 **76 个 SM** 才能压满带宽，而 TMA 只要 **15 个**。结论是抽象**只暴露最合适的机制**——点对点走 TMA、需要网络内归约时才用寄存器指令，主机发起的 copy engine 整体不进抽象。调度上它也不做二选一：intra-SM 的 `mbarrier` 同步约 **64 ns**，跨 SM 经 HBM 的同步约 **832 ns**，两者按形状组合。

### 3. 流水线重设：当某级硬件不再同比扩展

[[FlashAttention-4-MLSys26]] 是三篇内核工作里唯一把「非对称缩放」写进标题的。Blackwell 的累加器在 TMEM 而非寄存器，单个累加器 tile 是 128×128（Hopper 是 64×128），于是可以把 softmax 分给两个各 128 线程的 warpgroup、**每个线程负责一整行**，消掉跨 warp 的 shuffle 归约；P 经 TMEM 而非寄存器传递，使输出 rescale 能拆到独立的 correction warpgroup、**移出关键路径**。exp 单元滞后则用软件模拟补：`2^x` 的整数部分靠 IEEE 754 指数位做整数移位、小数部分用 Cody-Waite 范围缩减加 Horner 多项式，让指数运算同时分布在 MUFU 与 FMA 两条通道上。

最值得迁移的一条判断是**部分模拟**：全量模拟会因寄存器与延迟反而造成 spill，所以只对每行 **10–25%** 的元素模拟、比例按 MMA 与指数吞吐的比值实测调出来。精度账也算得很清楚——三次多项式 FP32 级误差 `8.8e-5`（约为硬件的 600 倍），但舍入到 BF16 后量化误差（约 `3.9e-3`）占主导，三次多项式在 99% 输入上与硬件相差不超过 1 个 BF16 ULP。

[[Dataflow-Is-All-You-Need-MLSys26]] 把这条思路推到架构层：同步式执行模型的税不是算力而是**调用次数**。H100 上一个 decoder 层被切成 10 个内核、32 层就是 320 次调用；SN40 上整个层就是一个内核，加 KernelLooping 后每个输出 token 只需 4 次。它和 megakernel 的机理对比给出了这条税的量级：后者用全局内存做计数器式依赖追踪，同步开销超过 **200 µs**、在亚毫秒推理里占延迟预算 **20% 以上**且随设备数增长，而硬件握手能把它压到纳秒级。

### 4. 基础设施：把协同设计的搜索成本降下来

[[Chakra-MLSys26]] 与 [[RocketPPA-MLSys26]] 是两类账本。前者定义**执行迹**（与「执行图」相对——前者服务重放/仿真、追求框架无关，后者服务框架内精确执行）的极简 schema：节点只强制 `id`、`name`、`type`、`parent`、`attribute` 五个字段，`type` 枚举覆盖内存/计算/通信三类语义，其余元数据全塞进 `attribute`。代价作者自己也承认——schema 越简，采集与解析代码越复杂。给定 N 个 NPU 就生成 N 条独立迹，直接换来一个已声明的能力缺失：跨 NPU 动态分派工作的全局调度器无法表达。

后者把 PPA 估计做成「条件化 LLM + MoE 回归头」：长 RTL 切 512 token 片段、每个片段前拼 `[NODE=15nm]`、`[OBJ=area-opt]` 这类结构化 token 注入 regime，MoE 只增加 4.7M 参数、LoRA 只占 0.11%。三类正样本对的对比学习是它的主要创新，其中「按综合后门数与触发器数分五类」把结构复杂度对齐写进了表示。检查 MoE 是否真学到分工的方式也值得记：Expert 3 在 counter/shift 上占 **57.6%**、Expert 2 在 tiny combinational 上占 41.7%，说明专家按结构类型分化而非冗余集成。

---

## 三、判据与边界

**判据一：收益必须与「哪一处不对称」对应，否则不可迁移**。[[FlashAttention-4-MLSys26]] 的 1.3× 明确绑定 Blackwell 的非对称缩放，图 4 的脚注还坦白了另一件事——cuDNN 后续版本已吸收其多项技术、性能与 FA4 接近，所以这个倍数是时间点相关的。同理 [[DirectComputeAccess-MLSys26]] 的组播 2.9× 来自「软件实现的运行时间随行数 r 明显增长、硬件几乎持平」，它等价于说硬件多播是 seq 实现的退化情形（批大小 k=n、每个 beat 重叠、α 与 δ 归零）。

**判据二：代价要按它所在的那一层结算**。NoC 的路由器面积 +16.5% 但 cluster tile 上不足 1%；[[HipKittens-MLSys26]] 的 8-wave 调度「一套覆盖所有评测形状」，收益是工程性的而非峰值性的。反过来，[[ParallelKittens-MLSys26]] 的 0.90×（对 CUTLASS）与 0.92×（专家并行对 Comet）说明抽象化在部分形状上就是会输——它的卖点是每个内核相对单 GPU 版本只增加**不到 50 行**设备代码。

**判据三：加速比的分母必须是同类对手**。[[RocketPPA-MLSys26]] 的「约 20 倍」是对 CircuitFusion/MetRex 的 CoT 路线（300 s），「约 30 倍」是对 MasterRTL 的 CPU 预处理加回归（514 s），而完整 Yosys+OpenSTA 是 680 s——三个分母对应三个不同的结论。[[HipKittens-MLSys26]] 的生产横扫更尖锐：M=N=K=8192 的 BF16 GEMM 上，AMD 侧（MI355X）只有在输出 tile 取 256×256 且 **producer 数为 0**（完全不做 wave specialization）时才能达到与 B200 可比的位置，producer 越多越差。

**已知的失效边界**：
- [[DirectComputeAccess-MLSys26]] 的宽网络归约只支持 2 输入（5 输入归约树在硬件上「代价高到不可行」），跨多行时第一列路由器会收到 3 个输入，吞吐降为每 2 周期一个归约 beat，32 KiB 传输因此慢 **1.9×**。
- [[Spira-MLSys26]] 的收益依赖混合数据流阈值 `t`：K=5 时 `t=3` 把 25 个稠密偏移（平均密度 32%）与 100 个稀疏偏移（平均密度 10%）分开最划算，`t ≥ 5` 会把至少 93 个偏移划为稠密、失去意义；它还需要按数据集坐标范围配置位分配。
- [[Chakra-MLSys26]] 的 schema 故意放弃全局调度，这是能力缺失而非遗漏。
- [[Wave-MLSys26]] 的 `provenance` 序是启发式，`BSHD` 布局下相对 Triton 会从慢 15% 到快 74%（调和平均只有 8.2%）。

**跨论文冲突：谁该承担「把硬件约束表达出来」这件事**。[[HipKittens-MLSys26]] 的答案是让开发者写寄存器 pinning（抽象让位），[[Wave-MLSys26]] 的答案是让编译器从 MMA 形状反推地址（抽象接管），[[ParallelKittens-MLSys26]] 的答案是只暴露一种传输机制（抽象收窄）。三者对 Triton 式「一个抽象通吃」的批判是一致的，但给出的替代方案方向相反——这恰好说明当前的抽象边界不在语言的表达力上，而在**谁有权决定调度**上。

---

## 四、关联

- [[ML-Compilers-and-Kernels]]：本页是那个概念页在「硬件侧约束」这一维的展开，[[Wave-MLSys26]]、[[HipKittens-MLSys26]]、[[FlashAttention-4-MLSys26]] 都是 kernel DSL 与编译抽象的直接证据。
- [[AMD-CDNA]] 与 [[PyTorch]]：前者是 [[HipKittens-MLSys26]]、[[Wave-MLSys26]]、[[ParallelKittens-MLSys26]] 的目标硬件，后者是 [[Flashlight-MLSys26]] 的宿主编译器。
- [[GPU-Collective-Communication]]：[[DirectComputeAccess-MLSys26]] 把集合通信搬进 NoC，[[ParallelKittens-MLSys26]] 把网络内归约当成抽象里唯一必须暴露的寄存器指令，两者是同一问题的片上与跨卡两侧。
- [[Kernel-Scheduling]]：[[ParallelKittens-MLSys26]] 的 intra-SM 与 inter-SM 划分、[[FlashAttention-4-MLSys26]] 的 LPT 调度器都属于「把同步与启动开销从关键路径移走」。
- [[Compute-IO-Overlap]]：[[Dataflow-Is-All-You-Need-MLSys26]] 的 BatchStreaming 拆掉层间批同步，与 [[ParallelKittens-MLSys26]] 的 1% 非重叠通信是同一目标的两种实现粒度。
- [[Graph-Processing]] 与 [[Sparse-Attention]]：[[Spira-MLSys26]] 的体素稀疏卷积与稀疏注意力的索引/映射问题同构。
- [[LLM-Agentic-Optimization]]：[[RocketPPA-MLSys26]] 与 [[AccelOpt-MLSys26]] 都让 LLM 参与硬件侧设计回路，区别在预测 PPA 与生成内核。
- [[MLSys-2026]]：本页证据的出处索引。
