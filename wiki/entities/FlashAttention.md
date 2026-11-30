---
type: entity
title: FlashAttention
kind: library
aliases: ["FlashAttention", "FlashAttention-2", "FlashAttention-3"]
tags: [attention-kernel, gpu-kernel, llm-serving, long-context-training, sparse-attention]
updated: 2026-11-30
---

# FlashAttention

## 系统定位与核心机制

**FlashAttention**（涵盖 FlashAttention、FlashAttention-2 与面向 Hopper 架构的 FlashAttention-3）是当前大模型训练与推理生态中事实标准的分块融合注意力（tiled fused attention）算子库。其核心思想是通过片上内存（SRAM / 寄存器）分块计算与在线 Softmax（online softmax），将 $QK^T$、Softmax 归约与 $PV$ 乘加融合在单次 GPU 核函数执行循环内流式完成，避免将规模为 $O(N^2)$ 的中间注意力分数与概率矩阵写回高带宽显存（HBM）。

在 ATC 2026 的多项系统研究中，FlashAttention 既作为**可扩展的内核编程骨架**（Triton / CUDA / CUTLASS）被改造以承载稀疏加速与压缩域计算，又作为**算子边界不可破坏的调度原语**被上层运行时封装，同时也是编译器与 DSL 评估的**核心性能基准**。

OSDI 2026 又给它加了三个新身份：**最优调度的参照规范**（约束求解器自动推导出与 FA3/FA4 完全一致的策略）、**在线 SDC 检测的算法基座**（反向重算提供精确相等、softmax 行和提供 $O(N)$ 不变量）、以及**脆弱性被首次量化的生产组件**（模板回退、非确定性、非 2 的幂 tile）。

MLSys 2026 再补两层：一层向下，FA 成为**硬件不对称时的重设计对象**——[[FlashAttention-4-MLSys26|FlashAttention-4]] 在 Blackwell 张量核翻倍而共享内存与 exp 单元滞后的前提下重写流水线，把「指数函数」变成需要软件模拟的瓶颈；一层向外，FA 成为**被当成默认值来质疑的基线**——[[BLASST-MLSys26|BLASST]] 在它前向循环里插一个阈值判断就能跳块且零稀疏时无惩罚，[[Flashlight-MLSys26|Flashlight]] 用 PyTorch 编译器自动生成变体，[[HipKittens-MLSys26|HipKittens]] 与 [[ParallelKittens-MLSys26|ParallelKittens]] 则在 AMD 与多 GPU 两个方向上重做同一套 tile 抽象。

---

## 内核扩展、算子封装与基准对比

| 论文 | 与 FlashAttention 的关系 | 核心用法 / 扩展方式 | 关键量化对比或系统收益 |
| :--- | :--- | :--- | :--- |
| [[SptcAttn-ATC26\|SptcAttn]] | 内核流水线嵌入与稠密基线对比 | 在 FlashAttention-2 执行循环内嵌入 Sparse Tensor Core（`mma.sp`）流水线，通过列置换、线程内寄存器重解释与 `ldmatrix` 偏移吸收实现无通信稀疏 $PV$ 与局部 online softmax | 核函数相对稠密 FA-2 平均提速 **6.30×**（峰值 **18.14×**）；500K 端到端 Prefill 快 **6.58×**；SWA 达 FA2-SWA 的 **1.01×–1.12×** |
| [[HACK-ATC26\|HACK]] | 基于 Triton FA-2 改造融合内核，并对标 FA-3 decode | 修改 Triton 版 FlashAttention-2 构建 `attn_prefill` 与 `attn_decode`，在片上内存将 INT2 KV 解包至 INT8 后经 INT8 Tensor Core 执行同态矩阵乘与轻量 epilogue 修正 | H200 128K 微基准对比 Triton BF16 FA-3 风格 decode 内核，HBM 搬运量降约 **7 倍**，核函数延迟快约 **2 倍**（76 $\mu$s vs. 149 $\mu$s） |
| [[HeadFlow-ATC26\|HeadFlow]] | 无侵入算子封装与显存生命周期扩展 | 直接包装兼容 FlashAttention-2/3 的算子而不改动核心核函数，在头组边界发出 `save`/`load`/`prefetch`/`recompute` 原语以异步卸载训练期注意力激活 | 利用长上下文下 FlashAttention 计算平方增长掩盖拷贝开销，在 8×H20-96G 上首次实现 Mistral-24B 的 **1M** 上下文训练 |
| [[DittoCache-ATC26\|DittoCache]] | 推理引擎混合缓存消费内核 | 在 [[SGLang]] 集成中采用基于 FlashAttention-2 的混合注意力核函数，与 FlashInfer 算子协同消费常驻、可替换及近期 KV 缓冲 | 配合 GPU 中心缓存复用与 GDRCopy 零拷贝传输，Hopper 上实现 **1M token** 稀疏解码，较最优 offloading 基线快 **2.77×–2.87×** |
| [[Shi-AIKernelDSL-ATC26\|Shi-AIKernelDSL]] | Hopper 因果注意力性能基准 | 将 LLM Agent 自主调优生成的因果 FlashAttention 内核直接与手工调优的 FlashAttention-3 对比 | 在短序列（512–1024）与长序列（8192–16384，431.1–456.7 vs. 416.0–429.7 TFLOPS）超越 FA-3，中等长度（2048–4096）仍略逊 |
| [[Loom-ATC26\|Loom]] | 跨架构编译映射验证算子 | 在 Tenstorrent 空间数据流芯片（Wormhole / Blackhole）上验证非因果 FlashAttention 的免调优符号调度与 NoC 复用重写 | 相对厂商手写库 TTNN 在 Wormhole 与 Blackhole 上分别取得 **2.293×** 与 **2.151×** 加速 |

## 服务层、编译器层与正确性层的角色对照

| 论文 | 关系 | 具体对象 | 核心发现与量化结果 |
|---|---|---|---|
| [[Soi-WarpSpecialization-OSDI26]] | 最优调度的参照规范 | FA3（Hopper SWP + ping-pong）、FA4（Blackwell 三组 warp + Tensor Memory rescale） | Twill 自动推导出的策略与 FA3/FA4 **完全一致**：Hopper 前向 16384 长度距 FA3 **1%**、Blackwell 距 FA4 **2%**（均约 **645 TFLOPS**）；反向 Hopper 证明「FA3 未构造跨迭代流水」是寄存器受限下的正解 |
| [[Lei-SDC-Detection-OSDI26]] | 检测算法的不变量来源 | FA 反向 $dV=P^TdO$ 与重算 $S/P$ | 由 $\mathbf{1}^T P^T=\mathbf{1}^T$ 得 $\mathbf{1}^T dV=\mathbf{1}^T dO$，用 $O(N)$ checksum 保护整条反向链；生产 3,500 万 GPU 小时、开销 **0.86%**、18 起 SDC/13 张卡、召回 **8/8**（厂商离线 25%） |
| [[DirectKV-OSDI26]] | 被扩展的内核骨架 | CUDA 12.4 + CUTLASS + 扩展 FA3，约 **5,300 行** CUDA/C++ | 零拷贝在 PCIe 上慢 **20×**、NVLink-C2C 上慢 **2×**；改为 CPU 侧 B stationary 后 106→**54 ms**、L2 命中 32.3%→**75.1%** |
| [[StriaTrace-OSDI26]] | 故障归因对象 | `16FlashAttnFwdSm90INS1` 模板回退 | tile `(64,128,128)`→`(128,128,128)`，H20 上 140→**210 µs**（+70 µs/次，每步数十次）；平均 decode 步 5→**7 ms**，400+ commit 使用 bisect 不可行 |
| [[Li-Heterogeneity-Hyperscale-OSDI26]] | 移植性改造对象 | 新 XPU 上的 FA 官方 kernel | 沿序列维做线程块轮转在因果掩码下造成 CE 负载倾斜，改为沿 attention-head 维并行后 4k 序列/64 head prefill 提速 **1.58×**；vLLM 1/2 RPS 延迟改善 **33%/43%** |
| [[BatchGen-OSDI26]] | 显存模型的约束来源 | FA prefill 的 $O(N)$ 峰值显存 | 每层 attention 后异步卸载 KV、只留两层，使 8×H20 上 DeepSeek-R1 批大小从 **8–16** 推到 **1800+** |
| [[OpGuard-OSDI26]] / [[RobustRL-OSDI26]] | 确定性开关 | FA 确定性反向；FA + CUDA atomic | OpGuard 把 FA 确定性反向列为「可控非确定性」；RobustRL 指出 sync 推理因 FA + CUDA atomic 无法逐位对齐 |
| [[TileLoom-OSDI26]] | 非 GPU 后端落地 | Tenstorrent Wormhole / Blackhole | 非因果 FA 对 TTNN 提升 **1.88–2.06×**，收益来自 key tile 在片上被多个 query/value tile 复用 |
| [[ECHO-OSDI26]] | 稀疏注意力的服务层证据 | DeepSeek-V3.2 原生稀疏注意力（DSA） | 稀疏降低计算但不降 KV 体积：8×H20 每 DP worker 仅 **380K** token（3–4 个 100K 请求）；CUDA graph 对稀疏模型收益 **1.5×**（dense 1.2×）；吞吐相对 SGLang **2.15×**，但预取因命中率 0.97–0.99 仅多 **≤4%** |
| [[FlashAttention-4-MLSys26\|FA4]] | **在 FA 自身名义下重做一次架构适配** | Blackwell 的 TMEM 累加器、独立 correction warpgroup、软件模拟 exp、2-CTA MMA 反向 | 相对 cuDNN 9.13 最高 **1.3×**、相对 Triton **2.7×**；峰值 **1613 TFLOPS**（约 B200 理论值 71%）；确定性反向达非确定性 1-CTA 的 **75%** |
| [[BLASST-MLSys26\|BLASST]] | **在 FA 前向循环里插入剪枝判据** | 基于 online softmax 的固定阈值直接跳块，阈值按 `λ = a/L` 随长度自适应 | 0% 稀疏时 **0.99–1.03×**（无惩罚）；70% 稀疏率下 prefill 与 decode 约 **1.40×**；H200 上 prefill 在 74.7% 稀疏率最高 **1.62×** |
| [[Flashlight-MLSys26\|Flashlight]] | **编译器自动生成 FA 变体** | 在 `torch.compile` 内把 GEMM 归约回落到统一 IR，证明 online softmax 与 stable softmax 同态 | 对 `score_mod` 类变体最多 **1.48×** 于 FlexAttention；Evoformer 行列门控注意力 **5× 以上**；OpenFold 端到端降 **6%–9%** |
| [[HipKittens-MLSys26\|HipKittens]] | **非 NVIDIA 后端的 FA 等价实现** | 把 tile 抽象迁到 CDNA，加显式寄存器 pinning 与 8-wave ping-pong | 注意力前向相对 AITER **1.0–2.1×**、相对 PyTorch SDPA **1.3–4.5×**；作者称在可比设置下与 FA-3 竞争 |
| [[ParallelKittens-MLSys26\|ParallelKittens]] | **多 GPU 版的同一套 tile 抽象** | 一种布局 + 八个原语，只用设备发起传输 | 相对不重叠基线 **1.06–1.68×**；非重叠通信降到 **1% 以下**；Ring Attention 相对 xDiT **1.07–4.08×** |
| [[MTraining-MLSys26\|MTraining]] | 训练侧：稀疏注意力的分布式布局 | 在线估计 Vertical-Slash 预算，配平衡条带与两级 Ring | 512K 上下文下最高 **6×**；前向注意力时间降 **42.7%**；计算时间 max/mean 下降 **2.4×**（worker 级） |
| [[DistCA-MLSys26\|DistCA]] | 训练侧：把无参数注意力切出去 | 把 core attention 切成 token 级任务派到独立注意力服务器 | 端到端训练吞吐最高 **1.35×**；不重叠时本应多出 **10%–17%** 延迟，实测几乎等于零通信对照 |
| [[db-SP-MLSys26\|db-SP]] | 训练侧：稀疏注意力的序列并行负载 | 头级与块级双层贪心划分 + 运行时并行度选择 | 端到端 **1.12–1.26×**（8 卡），注意力本体 **1.38×**（对 Ulysses）；BurstEngine 把块切得更细反而因 tile 变小损失 **1.25×** |
| [[IntAttention-MLSys26\|IntAttention]] | **把 softmax 从浮点换成整数查表** | 整数裁剪 + `2^b` 项 UINT8 LUT + 整数归一化 | RK3588S2 上相对 FP16 **2.1–3.7×**；每次注意力迭代能耗只需 **39.18%**（即降约 61%）；softmax 段占比从 58%–65% 降到 14%–22% |
| [[Kitty-MLSys26\|Kitty]] | **变体：低比特 KV 仍要留高精度通道** | 每页拆成一个 2-bit 稠密张量加一个 2-bit 高精度张量加索引 | 同显存预算下支持 **8×** batch size，吞吐达 FP16 基线 **2.1–4.1×**；长生成下与 FP16 差距收窄到 **3–4 分** |
| [[ScaleSearch-MLSys26\|ScaleSearch]] | **量化格式与注意力融到一起** | 在 E4M3 位模式上做整数偏移搜索缩放，Q/K/P/V 全部 NVFP4 | 块内 MSE 0.0990 → **0.0066**；NVFP4 误差降 **27%**；32K 序列注意力吞吐达基线 **98.3%** |
| [[PipelinedSharding-MLSys26\|PipelinedSharding]] | **端侧：分块策略决定能不能跑** | 在视觉编码器里启用 FA 并对 Q 张量分块 | 1440p 视觉显存从 20 GB 降到 **2 GB**（10×），使原本跑不动的配置可跑；端侧 TTFT 平均 **2×**、TPS 平均 **3.7×** |
| [[DriftBench-MLSys26\|DriftBench]] | **把「变体」从性能问题变成正确性问题** | 105 配置 × 3 框架 × 3 精度 | math 类翻转率 **16.74%** 对 code **0.09%**（186×）；逐层舍入误差实测 **2.98e-4**，层间放大 **4.30×** |

---

## 演进洞察与使用边界

### 1. 内核级改造的“零写回”约束
FlashAttention 的性能根基在于中间状态不落盘（不写回共享内存或 HBM）。因此，对算子内部的任何功能增强都必须严守片上流式约束：
- **硬件稀疏化（[[SptcAttn-ATC26]]）**：不能引入线程间 `__shfl` 寄存器交换或共享内存重排，需通过线程内逻辑重解释拼合 2:4 压缩片段，并将右操作数 $V$ 的行置换直接吸收进 `ldmatrix` 加载偏移。
- **低比特量化计算（[[HACK-ATC26]]）**：必须在片上高速内存中将 INT2 KV 解包为 INT8 再送入 Tensor Core，避免在全局 HBM 上放大带宽开销；同时依靠离线分区求和与末块 BF16 缓冲避免逐元素反量化破坏融合优势。
- **在线 softmax 本身也可以被“重参数化”（[[FlashAttention-4-MLSys26|FA4]]）**：经典推理是「分块 + 在线 rescale 必须每次做」，FA4 证明两处都可以省：只有 `m_j > m_{j-1}` 时才需缩放，而且可以容许松弛——只在 `m_j - m_{j-1} > τ`（取 `log2(256) = 8.0`）时缩放，跳过的缩放用真实 `m_final`、`l_final` 统一归一化。这与 [[SptcAttn-ATC26]] 「不引入跨线程寄存器交换」是同一类约束的不同面：**前向循环里每多一次跳 warp 归约或一次 rescale，就直接吃掉 tile 的算力**。
- **“零写回”可以反过来用作稀疏判据（[[BLASST-MLSys26|BLASST]]）**：因为分块后每个块的重要性可以在 online softmax 的 running max 上就地判断，所以“跳块”不需要预计算或代理分数——只需在循环里插一个比较加 `continue`，而 running max 的更新与 rescale 保持不变。它最重要的证据不是加速比而是**零稀疏时 0.99–1.03×**：判据的常驻开销可以忽略，于是稀疏化第一次变成了真正的 drop-in。

### 2. 训练期“内存高效”不等于“激活可忽略”
虽然 FlashAttention 消除了 $O(N^2)$ 注意力权重矩阵的显存保存，但反向传播仍须保留前向的 $Q$、$K$、$V$、归一化中间量及输出连接状态（[[HeadFlow-ATC26]] §1、§2.1）。在 14K 上下文下，即便启用 FlashAttention，0.6B 模型（Qwen3-0.6B）峰值显存仍达 75.51 GiB。[[HeadFlow-ATC26]] 进一步揭示：长上下文下单个头组的 FlashAttention 耗时呈平方级膨胀（Qwen3-8B 在 4K→256K 从 1.8 ms 增至 6148.0 ms），恰好为上层调度器提供了掩盖 CPU/NVMe 异步卸载的充足时间窗口，使**不改内核、仅在头组边界插桩**成为比重写复杂分布式核函数更务实的系统路径。

### 3. 长尾形状与稠密计算假定的局限
- **静态手工调优的甜点区间局限**：[[Shi-AIKernelDSL-ATC26]] 表明，即便如 FlashAttention-3 这类针对 Hopper 深度手工调优的库，在短序列或超长序列等非典型配置上仍存在结构性调优空间；而在 Tenstorrent 等非 GPU 空间数据流架构上，三角因果掩码的非对称性也是符号执行模型需要单独处理的难点（[[Loom-ATC26]] §2.6）。
- **与训练期前缀复用内核的互补**：在 RL 后训练场景中，[[PrefixFlow-ATC26]]（§2.2、§6）指出 `DualKV` 类将前缀/后缀复用硬编码进单个 FlashAttention 算子的方案虽能减少拷贝，但无法解决跨阶段显存与分布式调度问题，需要与调度层前缀缓存形成互补。
- **稠密计算与稀疏粒度的权衡**：在超长上下文 Prefill 中，标准稠密 FlashAttention-2 的 $O(N^2)$ 延迟迅速膨胀（100K 增至 500K 时延迟增长 **19.3×**），既催生了 [[SptcAttn-ATC26]] 这类利用几何稀疏和 SpTC 的硬件加速改造，也推动了解码阶段向 [[DittoCache-ATC26]]、[[HACK-ATC26]] 等稀疏/低比特混合内核演进。
- **“形状不均”在分布式训练里是另一个问题（与 kernel 无关）**：当注意力变稀疏或长度不齐时，FA 的 $O(N)$ 显存与 $O(N^2)$ 计算会变成**负载不均**。[[db-SP-MLSys26|db-SP]] 在 DiT 稀疏注意力上把不均衡量化成稠密块计数比，用头级与块级双层贪心把比值压到 1.10 / 1.05 以内，注意力本体比 Ulysses 快 **1.38×**；[[DistCA-MLSys26|DistCA]] 把无参数的 core attention 切成 token 级任务派到独立服务器，端到端 **1.35×**；[[MTraining-MLSys26|MTraining]] 在 512K 上下文下把 Ring 改成两层环并向斜线对齐，最高 **6×**。三篇都不是改 kernel，而是改**谁算哪一块**。
- **端侧的分块约束是“能不能跑”而不是“多快”**：[[PipelinedSharding-MLSys26|PipelinedSharding]] 在视觉编码器里启用 FA 并对 Q 张量分块——分块会破坏 FA 原本的 cache 友好工作集并要拼接部分输出，但它把 1440p 视觉显存从 20 GB 压到 **2 GB**。这是分块维度上“性能换容量”的一次极端取值。
- **均衡不等于加速（反例）**：[[db-SP-MLSys26|db-SP]] 报告 BurstEngine 把块再切小以求均匀，但块大小 256 时只能用 32 的 tile，而 64 的 tile 快 **1.25×**，kernel 效率损失把均衡收益完全抵消。这是“负载均衡”与“tile 形状”两个约束相互抵消的直接证据。

### 4. 人工最优被形式化确认为最优：FA3/FA4 成为可推导的规范

ATC [[Shi-AIKernelDSL-ATC26]] 发现 FA3 在短/长序列上仍有调优空间（长序列 431.1–456.7 vs 416.0–429.7 TFLOPS），暗示手工调优并不完美。OSDI [[Soi-WarpSpecialization-OSDI26]] 给出更强且相反的结论：把软件流水与 warp 特化联合成约束系统后，求解器**自动重现** FA3 的 ping-pong（两组 warp 错开，一组发 EXP 时另一组用 Tensor Core）与 FA4 的三组 warp 分工（变长延迟操作与 TC GEMM 各占一组，两个 sub-tile 的 softmax 分两组，累加器 rescale 因需阻塞同步而被移到第三组），且实现在 16384 长度下距 FA3 **1%**、距 FA4 **2%**。也就是说，FA3/FA4 不是「调得比较好的启发式」，而是在一组明确资源约束（255 寄存器/线程、Tensor Core 容量、同 warp 阻塞同步会打断发射）下的**最优解**。这把 ATC 的「仍有空间」修正为「空间来自建模之外的因素」：FA3 用 **80×128** 而非 2 的幂 tile（Triton 不支持）在 16384 长度上快 **11%**，差异来自 tile 选择与 TMA multicast，而非流水调度本身。

但自动化的边界同样清楚：Twill 最终把流水**人手译成 CUDA C++**，因为 Triton 在内存分配、布局转换与同步插入上做了错误决定（§6.1）。FA 的 kernel 生成仍是编译器自动化的边界——这与 [[VTC-OSDI26]]「FA 变体需人工扩展映射规则」的判断一致。

[[Flashlight-MLSys26|Flashlight]] 在编译器一侧给出了一个反向数据点，并精确指出边界的位置：对仅改 `score_mod` 的变体，它生成的 Triton kernel 比 FlexAttention 的模板简单，最多快 **1.48×**；但一旦变体只需**跳过整块被 mask 的计算**，FlexAttention 的 kernel 执行始终更快，Flashlight 赢的只是「省掉建 mask 的时间」。也就是说，**编译器能自动化的范围恰好到“是否需要块级剪枝”为止**，而这也是 [[BLASST-MLSys26|BLASST]] 选择改写 kernel 而不依赖编译器的原因。

[[FlashAttention-4-MLSys26|FA4]] 则把同一个“最优解”推到另一个硬件假设上：Blackwell 的张量核算力翻倍、共享内存与 exp 单元却滞后，于是可用寄存器多了（累加器在 TMEM，单 tile 128×128）、而单位算力可用的 exp 吞吐少了。FA4 的解法逐条对应：把工作分给两个 128 线程的 softmax warpgroup、每线程负责一整行（消掉跳 warp 的 shuffle 归约）、把指数函数拆成整数位移加多项式在 MUFU 与 FMA 两条通道上并行、并因 TMEM 最多只能放四个 128×128 tile 而让 S 与 P 共用一块。结果相对 cuDNN 9.13 最高 **1.3×**、相对 Triton **2.7×**，峰值 **1613 TFLOPS**（约 B200 理论值 **71%**）。需同时读进的一条脚注：论文自述新版本 cuDNN 已吸收其多项技术、性能接近 FA4，所以 **1.3× 对应的是 cuDNN 9.13 这个版本**——这与 [[Shi-AIKernelDSL-ATC26]] 「手工调优仍有空间」的结论在时间维度上收敛：差距会被工具链追平，但每一轮追平都会把“最优”重新定义一次。

### 5. 重算结构成为正确性资源

[[Lei-SDC-Detection-OSDI26]] 把 FA 的两个结构特征转成检测器：反向计算 $dV=P^TdO$ 且 $P$ 每行经 softmax 归一化后和为 1，于是 $\mathbf{1}^T dV=\mathbf{1}^T dO$；而反向的 $P$ 是从重算的 $S$ 构造的，因此 $QK$ GEMM、LSE 等前置计算任何一步出错都会破坏该不变量——**一个 $O(N)$ 的检查覆盖了整条 attention 反向链**。生产证据：3,500 万 GPU 小时、开销 **0.86%**、检出 18 起 SDC/13 张故障卡，召回 **8/8**，而厂商离线诊断只有 **25%**。这与 ATC 视角形成互补：ATC 把分块 + 在线 softmax 当性能来源（[[SptcAttn-ATC26]] 平均 **6.30×**、[[HACK-ATC26]] HBM 搬运降 **7×**），OSDI 把同一组设计当**可验证性来源**——重算带来的精确相等本身是免费的冗余。

### 6. 三个新暴露的脆弱面

1. **非 2 的幂 tile**：FA3 在 16384 上比 Triton 快 **11%**，根因是它用 80×128 tile 而 Triton 只支持 2 的幂（[[Soi-WarpSpecialization-OSDI26]] §6）。这是「FA 的优势部分来自工具链限制」的首个量化证据。
2. **模板回退**：[[StriaTrace-OSDI26]] Case 17 显示构建脚本漏编模板会让 FA 运行时**静默回退**到 (128,128,128)，每次多 **70 µs**，平均 decode 步从 5 ms 涨到 7 ms，而周回归合并 400+ commit 使 bisect 不可行。ATC 的 [[Shi-AIKernelDSL-ATC26]] 只比较「峰值 TFLOPS」，完全未覆盖这种「同一库不同实例」的漂移。
3. **非确定性**：[[RobustRL-OSDI26]] 因 FA + CUDA atomic 无法在 sync 模式做逐位对齐，[[OpGuard-OSDI26]] 则把 FA 确定性反向列为可切换的受控项。两篇从相反方向说明：FA 的确定性是**需显式付出的配置**而非默认属性——这对 ATC [[HeadFlow-ATC26]]「不改内核、只在头组边界插桩」的零侵入主张是一个补充约束：插桩不改数值，但底层 kernel 的确定性仍需单独钉住。[[FlashAttention-4-MLSys26|FA4]] 把这一项的代价第一次量化了：确定性反向需用信号量锁把全局归约串行化，再配 head/batch 维 swizzle 与最短处理时间优先的启动顺序，最终能到非确定性 1-CTA 反向的 **75%**。换言之，“可复现”在 Blackwell 上是一个明码标价的选项。

另外一个方向上的转移值得注意：**稀疏性的证据从 kernel 层移到服务层**。ATC 的 [[SptcAttn-ATC26]] 在 FA2 循环内嵌入 `mma.sp` 换取 **6.30×**；OSDI 的 [[ECHO-OSDI26]] 则指出原生稀疏注意力（DSA）降低计算却**不降低 KV 体积**（还要多存 indexer K cache），在 8×H20 上每 DP worker 只剩 **380K** token，于是真正瓶颈从稀疏 kernel 变成卸载/预取与 graph 捕获。两批证据合起来说明：稀疏化的收益已从「算力」转向「容量与带宽」，评价口径也随之从 TFLOPS 转向可服务并发数。

[[BLASST-MLSys26|BLASST]] 与 [[IntAttention-MLSys26|IntAttention]] 则补上了这条线在 kernel 侧的延续：BLASST 的 decode 稀疏不仅不降精度，还在 Qwen3-8B 上把 MATH500 从 95.87 抬到 96.23、AIME 2024 从 75.00 抬到 76.50（作者归因为“剪掉低分块等于隐式去噪”）；IntAttention 的全整数流水线把 softmax 段占比从 58%–65% 压到 14%–22%，使解码重新回到 GEMM 受限。两篇共同说明：**稀疏与低比特的最终判据是“瓶颈是否转移”，而不是单项指标**。

### 7. 数值实现变成主要的自由维度

当流水结构、tile 形状与 warp 分工被约束求解器基本定死（§4）之后，FA 变体的创新空间向“数怎么算”集中。同一处已经出现四个互不相同的答案，它们都在改**指数函数与归一化**这一段：

| 手段 | 代表 | 具体替换 | 代价 |
|---|---|---|---|
| 软件模拟指数 | [[FlashAttention-4-MLSys26\|FA4]] | 整数位移算整数部分，Cody-Waite 范围缩减加 Horner 多项式算小数部分 | 三次多项式 FP32 最大相对误差 `8.8e-5`（约硬件 600 倍），舍入到 BF16 后与硬件同级 |
| 整数查表 | [[IntAttention-MLSys26\|IntAttention]] | 先把 `m - A` 变成非负、裁剪到 `[0, c]`，再用 32 项 UINT8 LUT 查值 | 固定 `(b, c) = (5, 6.6)`，可容忍的超参范围宽；同 32 字节预算下比 INT3 的 EXAQ 多存指数级 |
| 阈值跳块 | [[BLASST-MLSys26\|BLASST]] | 用 running max 做代理判断哪些块不重要 | 判据是全局最大值的近似，存在三步近似链 |
| 混合精度通道 | [[Kitty-MLSys26\|Kitty]] | 按通道平均幅值选 top-κ 通道抬到 INT4 | 启发式只试了一种；提升比例与准确率近乎单调 |

四个答案的共同点是：**收益都来自“把一段本来必须精确的浮点路径变成可近似 / 可跳过的”**，因此每个都必须额外回答“近似后谁兜底”。IntAttention 的兜底是在整数域内完成归一化（不返回浮点）；BLASST 的兜底是保留 running max 更新与 rescale 不变；FA4 的兜底是把跳过的缩放记录下来、最终用真实统计量归一化；Kitty 的兜底是 Sink token 与局部窗口保 FP16。这也解释了为何四篇的精度证据形态高度一致：都是**在接近 FP16 的水平上打平**，而不是去比新 SOTA。

### 8. 分块与并行是同一件事的两端

前七节讨论的“块”都是片上 tile；同一个概念也被推到设备级。[[HipKittens-MLSys26|HipKittens]] 把 FA 的 tile 抽象迁到 AMD 的 chiplet 拓扑（256 个 CU，分 8 个 XCD，每片私有 4 MB L2），用 chiplet 感知的网格 swizzle 让同一 XCD 上的线程块覆盖输出矩阵的矩形区域；[[ParallelKittens-MLSys26|ParallelKittens]] 则把“一块内存在所有设备上形状一致”抽成一种布局（PGL），用八个原语写成重叠内核——每个内核相对单 GPU 版本只增加不到 **50 行**设备代码，就在数据、张量、序列与专家四类并行上相对不重叠基线拿到 **1.06–1.68×**。

这个方向对 FA 的意义在于：**片上 tile 与设备级 tile 的最优形状是同一个约束的两端**。HipKittens 的注意力前向相对 AITER 快 **1.0–2.1×** 且作者称在可比设置下与 FA-3 竞争，但它自己报告的反向是“MHA 只与最强汇编基线持平”——非 NVIDIA 后端目前能追平而不能超越，差距集中在反向那段寄存器压力最大的循环里。而 ParallelKittens 量化了“抽象税”的大小：NCCL 的双向同步与预分配小缓冲使纯通信内核最多慢 **1.79×**，NVSHMEM 的逐次 `ldg` 取 peer 地址使逐元素延迟最多高 **4.5×**。

## 关联脉络

- **关联论文**：[[SptcAttn-ATC26]]、[[HACK-ATC26]]、[[HeadFlow-ATC26]]、[[DittoCache-ATC26]]、[[Shi-AIKernelDSL-ATC26]]、[[Loom-ATC26]]、[[PrefixFlow-ATC26]]
- **OSDI 2026 相关论文**：[[Soi-WarpSpecialization-OSDI26]]、[[Lei-SDC-Detection-OSDI26]]、[[DirectKV-OSDI26]]、[[StriaTrace-OSDI26]]、[[Li-Heterogeneity-Hyperscale-OSDI26]]、[[BatchGen-OSDI26]]、[[OpGuard-OSDI26]]、[[RobustRL-OSDI26]]、[[TileLoom-OSDI26]]、[[ECHO-OSDI26]]
- **MLSys 2026 相关论文**：[[FlashAttention-4-MLSys26]]、[[BLASST-MLSys26]]、[[Flashlight-MLSys26]]、[[HipKittens-MLSys26]]、[[ParallelKittens-MLSys26]]、[[MTraining-MLSys26]]、[[DistCA-MLSys26]]、[[db-SP-MLSys26]]、[[IntAttention-MLSys26]]、[[Kitty-MLSys26]]、[[ScaleSearch-MLSys26]]、[[PipelinedSharding-MLSys26]]、[[DriftBench-MLSys26]]
- **核心概念**：[[Sparse-Attention]]、[[Long-Context-Inference]]、Long-Context-Training、[[GPU-Memory-Management]]、[[KV-Cache]]、[[CUDA-Graph]]、[[ML-Compilers-and-Kernels]]
- **关联生态系统**：[[vLLM]]、[[SGLang]]、FlashInfer、CUTLASS、[[Triton]]
