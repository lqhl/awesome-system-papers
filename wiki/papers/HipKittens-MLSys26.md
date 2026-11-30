---
type: paper
title: HipKittens：面向 AMD GPU 的快速内核编程框架
full_title: "HipKittens: Fast and Furious AMD Kernels"
venue: MLSys
year: 2026
source_pdf: "[[2a38a4a9316c49e5a833517c45d31070.pdf]]"
source_md: "[[2a38a4a9316c49e5a833517c45d31070.md]]"
tags: [amd-gpu, cdna, kernel-programming, tile-abstraction, register-allocation, chiplet-cache, scheduling]
updated: 2026-11-30
---

# HipKittens：面向 AMD GPU 的快速内核编程框架

> **原题**：HipKittens: Fast and Furious AMD Kernels

## 核心问题与洞察

AMD 硬件在峰值算力与显存带宽上已经能打（图 2），但软件生态落后形成「CUDA 护城河」：MI355X 上峰值 kernel 靠少数专家手写汇编（AITER 库），而 AITER 与 PyTorch 的 Llama GQA 反向分别只跑到 SoTA 的 **30%** 与 **24%**（§1、§4）。编译器路线（Triton、Mojo）易用但性能有损，例如 Mojo 的 MHA kernel 受 bank conflict 拖累，在 MI355X 上只有峰值 kernel 的 **50%**（§2.2）。ThunderKittens 这类 C++ 内嵌 tile DSL 在 NVIDIA 上已经证明「少量有主张的原语就能写出高质量 kernel」，但它们只是对 PTX/CUDA 的包装，不能跑在 AMD 上。

论文要回答的问题是：**这些 tile 抽象是 NVIDIA 专属的，还是可迁移的？** 结论是分层的——**抽象本身可迁移，实例化必须重想**。作者把 ThunderKittens 的三类原语（带优化访存模式的 tile、把 worker 排到硬件单元上的重叠模式、把工作按合适顺序分给线程块的网格调度）逐条搬到 CDNA3/CDNA4 上检验，发现前两条的抽象形式不变，但第三层的具体算法必须按 AMD 的硬件事实重写（图 1）。

三条硬件事实决定了重写方式（§2.1、§3.3）：

1. **AMD 静态划分寄存器**。一个 CU 有四个 SIMD，单个 SIMD 有 512 个 32 位向量寄存器（每 CU 共 512 KB）。当每个 SIMD 只驻留一个 wave 时，硬件会把它切成 256 个 VGPR 加 256 个 AGPR。因此 NVIDIA 式的 producer/consumer 分工在 AMD 上代价很高：producer wave 占着寄存器却不产出结果，直接压小每个线程块能算的输出 tile，进而压低算术强度——实测 wave specialization 在 MI355X 上只有峰值 BF16 GEMM 的 **80%**（表 2）。
2. **AMD 缺少配套的异步硬件**。没有 TMA 式的专用搬运单元、没有从共享内存直接取操作数的异步矩阵乘、没有寄存器重分配、没有 mbarrier 那样的硬件同步；每处理器 SRAM 也比 B200 小约 40%。NVIDIA 能靠大共享内存 + 大指令形状（如 256×256×16）铺深流水，AMD 只能靠更小形状（如 16×16×32）的细粒度 load/compute 阶段来铺。
3. **AMD 矩阵指令的布局不具组合性**。NVIDIA 所有形状都由同一个 16×16 核心矩阵拼出，所以一套 swizzle 通吃；AMD 每条矩阵指令的布局各不相同，且共享内存的 bank 结构与 wave 内线程分期方式随访存指令而变，于是 tile 布局数量爆炸，单一 swizzle 策略不可行（图 3、图 4）。

## 核心设计

### 1. 开发者控制的寄存器调度（§3.2.1，表 1）

HIPCC 不允许把 AGPR 作为矩阵指令的输入操作数，尽管硬件支持。对同时含矩阵与向量操作的重负载 kernel（注意力反向是典型），编译器会插入冗余的 `v_accvgpr_read` 把数据从 AGPR 搬到 VGPR 再发矩阵指令。HK 提供**显式寄存器 pinning**：开发者自己把 tile 绑到具体寄存器，绕过编译器。pinning 的接口与普通编译器管理的 register tile 完全一致，两种方式并存，由开发者选控制力度。

效果直接：一个 4-wave 的 MHA 非因果反向 kernel，用常规 HIP 写会被 AITER 的汇编版本甩开；改用 pinning 后**追平 AITER**（batch 16、16 头、head dim 128）。

### 2. tile 抽象与三档内存的访存优化（§3.1、§3.2.2）

tile 以 dtype（FP32/BF16/FP16/FP8/FP6）、行数、列数与行/列主序参数化，行列数必须是矩阵核形状的整数倍；算子（`mma`、`exp`、`add`）直接包 AMD CDNA 汇编/HIP，不加运行时开销。

- **寄存器层**：默认用最小的 MFMA 指令形状，因为这样调度自由度最大；需要其它形状时可按 MFMA 形状参数化。
- **共享内存层**：既然不可能一套 swizzle 通吃所有布局，HK 反过来**识别经常共同出现的布局组合**，为这些组合提供无 bank conflict 的 swizzle。图 4 的例子是把 16×32 BF16 tile 的前 8 列与后 8 列自第 8 行起交换，使 `ds_read_b128` 与列主序的 `ds_read_b64_tr_b16` 都无冲突。
- **全局内存层**：AMD 支持 HBM 直达共享内存的异步加载（绕过寄存器堆），指令输入是每线程在 HBM 上的地址。因此 AMD 上是**对 HBM 地址做 swizzle**，而不是像 TK 那样对共享内存地址做 swizzle。

### 3. 两种 AMD 专用重叠模式（§3.3.2，表 3）

- **8-wave ping-pong（计算访存大致均衡）**：每线程块 8 个 wave，每 SIMD 驻留 2 个；分成两组各 4 个 wave、每组每 SIMD 一个。同一 SIMD 上两个 wave 交替角色——一个只发计算指令（MFMA），另一个只发访存指令（预取下一块数据），然后用条件屏障翻转。它能用大 tile 原语，代码接近 wave specialization 的可读性。
- **4-wave interleave（负载不均衡）**：每个 SIMD 只放一个 wave，由它自己把计算与访存指令按交错顺序发出，从而在计算重或访存重时都能压满 MFMA 与 LDS 流水。代价是必须用小 tile 原语编程，hot loop 代码量显著变大（表 3 给出两种模式的代码量与 TFLOPs 对照）。

**结论出乎意料**：简单的 8-wave 就足以在 BF16 GEMM、FP8 GEMM 与注意力前向上追平 AMD 手写汇编；在 GQA 非因果反向，8-wave 相对 PyTorch SDPA、CK、AITER 快 **1.8×**，4-wave 更快，达 **2.3×**。另外论文验证了用共享内存原子操作替代 mbarrier 的开销可忽略——192×256 的 producer/consumer kernel 用原子操作与不用 wave specialization 的版本性能相当，说明**输出 tile 形状才是主导因素**。

### 4. chiplet 感知的网格 swizzle（§3.4，算法 1，表 4）

MI355X 有 256 个 CU，按 8 个 XCD（每片 32 CU）的 chiplet 布局组织；每片 XCD 私有 4 MB L2，所有 CU 共享 HBM 与夹在 L2 和 HBM 之间的 LLC。L2 未命中最坏罚 300 ns、LLC 未命中最坏罚 500 ns，而 L2 带宽约是 LLC 的 3 倍。硬件按 round-robin 把线程块分给 XCD，于是网格顺序直接决定两级 cache 的复用。

两条原则（图 5）：映射到同一 XCD 的线程块应覆盖输出矩阵的一个**矩形「L2 tile」**，这样连续块复用 A 的同一批行与 B 的同一批列；同时各 XCD 的合起来足迹——「LLC tile」——应在 A 与 B 上都重叠，避免每个 XCD 各自去取不相交的部分。

算法 1 分两步：先把二维网格压平，重映射块 ID 使**每 C 个连续 ID 落在同一 XCD**；再按高度 `W` 的**垂直窗口**遍历而不是逐行遍历，把块 ID 空间折成矩形。`W` 与 `C` 是权衡 L2 与 LLC 复用的两个旋钮：`W` 应优先最大化 L2 命中（MI355X 上 8×4 或 4×8 的 L2 tile 形状实测最好），`C` 再通过协调跨 XCD 的访问提升 LLC 效率。

基线对照很能说明问题：M=N=K=9216 的 BF16 GEMM 用朴素行主序只有 **36%** 的 L2 命中率；只优化 L2 可到 79%，但会恶化 LLC 与整体带宽；两者联合优化的调度比默认网格顺序高 **15%**、比朴素行主序高 **19%**。收益在输出矩阵宽度（以 tile 计）与 XCD 数互质时最明显，例如 57 个 tile 摊到 8 个 XCD 上正是默认调度的最坏情形。

### 5. 评测与稳定性（§4）

baseline 覆盖 PyTorch（compiled 与 SDPA）、AITER、Composable Kernel、ROCm 版 Triton、HipBLASLT；在 MI325X（CDNA3）与 MI355X（CDNA4）上测，ROCm 7.0 beta 容器中每个 kernel 500 次预热后取 100 次平均，输入服从标准正态。

## 关键证据

1. **GEMM**：HK 与 AITER、HipBLASLT/PyTorch 这些汇编级 baseline 持平，比 Triton 编译器快 **1.3 到 3.0×**；且这些结果是同一套 8-wave 调度覆盖所有评测形状得到的（§4）。
2. **注意力前向（图 7）**：批量 16、64 个 Q 头、8 个 KV 头、head dim 64 与 128。相对 AITER 快 **1.0 到 2.1×**，相对 PyTorch SDPA 快 1.3 到 4.5×，相对 CK 快 1.0 到 1.4×，相对 Triton 快 1.2 到 4.5×。作者指出在其可比设置下与 FlashAttention-3 竞争。
3. **注意力反向（图 8）**：GQA 因果与非因果反向相对基线快 **1.8 到 2.5×**；MHA 则与最强的汇编 baseline 持平。反向 kernel 用到了 16×16×32 与 32×32×16 两种 MFMA 形状、同一共享 tile 的行/列两种访问模式，以及显式寄存器 pinning。
4. **访存受限 kernel（图 9）**：融合 dropout-residual-layernorm 与 RoPE，相对 AITER 与 PyTorch compiled 快 **1.1 到 2.2×**。
5. **训练稳定性**：用这些 kernel 在 Slim Pajama 上预训练 Llama 1B 与 BERT 110M，训练 **10B token** 后困惑度与用 PyTorch 和 AITER 训练的模型持平（§4）。
6. **生产消费者横扫（表 2）**：M=N=K=8192 的 BF16 GEMM，AMD 侧在 MI355X、NVIDIA 侧（TK、CUTLASS）在 B200。AMD 只有在输出 tile 取 256×256 且 producer 数为 0（即完全不做 wave specialization）时才能达到与 B200 可比的位置，producer 越多越差。
7. **口径上的一处不一致**：摘要说在这些汇编覆盖不到的设置（head dim 64 注意力、GQA 反向、访存受限 kernel）上 HK 超过所有可用基线的幅度是 **1.2 到 2.4×**；§1 引言在描述同一批设置时给的是 **1.2 到 10×**。两者指的都是「对手没有 kernel 可用」的区间，读者引用时应以摘要口径为准。

## 隐含假设与批判性分析

1. **「抽象可迁移」这个结论的证据面比「性能可迁移」窄得多。** 跨厂商的正面证据只有表 2 的 BF16 GEMM 生产消费者横扫：AMD 侧在 MI355X 跑 HK，NVIDIA 侧在 B200 跑 TK/CUTLASS，而这张表的主要作用是证明 wave specialization 在 AMD 上不合适。论文从未在同一 workload、同一指标体系下把 HK 与 TK 逐项对跑，也没有把 HK 移植回 NVIDIA 验证接口等价性。因此「单一 tile 软件层跨厂商」目前是一个**设计判断**，而不是被测过的结论。
2. **8-wave 与 4-wave 的选择被留给了开发者。** 论文给出的判据是「计算访存大致均衡用 8-wave、不均衡用 4-wave」，这是定性的。表 3 只报告两种模式的 hot loop 代码量与 TFLOPs，没有给出依据 workload 特征（算术强度、head dim、batch）自动选型的模型或经验阈值。既然目标是降低 AMD 写核门槛，这个选择恰好是新手最缺判断力的地方，却没有任何辅助手段。
3. **显式寄存器 pinning 绕过了编译器，也就绕过了编译器的保证。** HK 让开发者直接使用 AGPR 作为矩阵指令输入，这是 HIPCC 目前不接受、但硬件支持的路径。这条路径的正确性依赖具体的指令语义与寄存器生命周期约定，论文只在单个 ROCm 7.0 beta 容器里验证。一旦 ROCm 或 LLVM 后端改变寄存器分配策略或指令定义，pinning 代码可能静默出错而非编译报错。作者把「彻底绕过编译器」当作卖点，但没有讨论如何检测这种失效。
4. **chiplet swizzle 的收益与参数强绑定具体卡型。** 算法 1 的两个旋钮 `W`、`C` 依赖 XCD 数量、每 XCD 的 CU 数、L2 容量与 L2/LLC 带宽比；论文给的经验值是 MI355X 上「8×4 或 4×8 的 L2 tile 最好」，并指出收益在输出宽度与 XCD 数互质时最显著（57 tile / 8 XCD）。这意味着在形状规整或 XCD 数不同的 GPU（CDNA3 是每 XCD 38 CU）上，收益会明显缩水，而 HK 没有提供自动调 `W`、`C` 的机制。表 4 也只展示了 9216 与 14592 两个形状。
5. **端到端证据只有 10B token 的困惑度对齐，没有吞吐数字。** §4 用这些 kernel 预训练 Llama 1B 与 BERT 110M 到 10B token，报告「困惑度与 PyTorch/AITER 持平」——这验证的是**数值稳定性与可用性**，不是端到端加速。全文其余结果都是单个 kernel 的 TFLOPs，且输入是标准正态随机张量。对「能否解锁 AMD 算力」这个动机而言，缺的是真实训练步时或推理吞吐的对照，尤其是当 kernel 间需要串起来时，寄存器 pinning 带来的占用率变化可能改变整个 kernel 序列的排布。
6. **「汇编不可扩展」这条论证没有被量化到覆盖率。** 论文反复用「AITER 与 PyTorch 的 Llama GQA 反向只有 SoTA 的 30% / 24%」来证明汇编路线的缺口，但 SoTA 的分母是 HK 自己，等于用一个尚未被第三方复现的实现定义上限。要支撑「汇编跟不上 AI workload 的广度」，需要的是 AITER 支持的算子集合与主流模型所需算子集合的差集统计，而不是单点性能比。

## 关联脉络

- **对 [[ML-Compilers-and-Kernels]] 的厂商维度补位**：概念页里的 kernel 工程经验长期以 NVIDIA（PTX、TMA、wgmma）为默认语境，本文系统列出了 AMD 侧缺失的对应物（无 TMA 等价、无寄存器重分配、无 mbarrier），并说明这些缺失如何改变调度设计——这是把「硬件特性决定 kernel 形态」讲得最具体的一份材料。
- **与 [[Triton]] 的定位冲突**：Triton 以跨硬件可移植为卖点，本文实测其在 AMD 上落后 1.3 到 3.0×（GEMM）与 1.2 到 4.5×（注意力前向），并把原因归到编译器挡住了寄存器级控制。这与同批次 [[FlashInfer-Bench-MLSys26]] 的观察方向相反——那份工作发现模型写 Triton 反而更准更快，因为编译器能自动用上新指令。两份证据合起来说明：DSL 与编译器的价值取决于开发者愿不愿意、能不能接管底层。
- **对 [[Kernel-Scheduling]] 的两层贡献**：wave 层的重叠模式（8-wave ping-pong / 4-wave interleave）与网格层的 chiplet swizzle 是两个不同粒度的调度问题，本文把它们并置讨论，并给出「输出 tile 形状比调度模式更主导性能」这一反直觉结论（表 2）。
- **与 [[FlashAttention]] 的平台对照**：HK 的注意力前向在可比设置下与 FlashAttention-3 竞争，但实现路径完全不同——FA3 靠 warp specialization 与 Hopper 的异步硬件，HK 靠 wave 交替与显式寄存器控制。这是同一个算法在两个厂商硬件上收敛到不同最优调度的清晰案例。
- **同批次可对照的手写核路线**：[[FlashAttention-4-MLSys26]] 选择用 CuTe-DSL 提高开发者生产力（编译快 20 到 30×），HK 选择用 C++ tile 原语加寄存器 pinning 保住控制力；两者都在「易写」与「可控」之间取点，只是一个往易写偏、一个往可控偏。[[Wave-MLSys26]] 则提供了第三条路——用符号化 Python DSL 自动推导地址布局。
- **对 [[Compute-IO-Overlap]] 的补充**：8-wave ping-pong 说明了重叠这件事没有唯一答案：NVIDIA 用专用搬运硬件让 producer 彻底不占计算资源，AMD 只能让同一个 wave 在两个角色间翻转，重叠的粒度因此退化到 wave 内部。
