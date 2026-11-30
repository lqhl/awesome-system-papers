---
type: paper
title: ADAngel：用自适应计算映射加速任意精度量化 LLM 推理
full_title: "ADAngel: Accelerating Arbitrary-Precision Quantized LLMs with Adaptive Computing Mapping"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-liu-yao.pdf]]"
source_md: "[[osdi26-liu-yao.md]]"
tags: [quantization, mixed-precision-gemm, tensor-core, kernel-dispatch, edge-inference, llm-serving]
updated: 2026-11-30
---

# ADAngel：用自适应计算映射加速任意精度量化 LLM 推理

> **原题**：ADAngel: Accelerating Arbitrary-Precision Quantized LLMs with Adaptive Computing Mapping

## 核心问题与洞察

任意精度量化（APQ，如 W4A8）在精度与性能间取得细粒度折中，是边缘侧 LLM 部署的主流选择：权重低比特、激活保留高精度（§2.1）。代价是 GEMM/GEMV 变成**两个操作数位宽不同**的混合精度算子（mpGEMM），而现有边缘加速器没有非对称位宽的原生支持。三条软件绕道各有缺陷：padding 把低比特权重上提以匹配激活位宽（在 INT8 Tensor Core 上跑 W4A8），代价是额外的上提开销与"用 8 bit 表示 4 bit 数据"的计算/访存浪费；LUT 预计算乘积表，内存开销随位宽组合爆炸，在边缘上效率最差；bit-disaggregation 拆成 1-bit 位平面再用 1-bit Tensor Core（ABQ-LLM），算术次数增加 W_bit × A_bit 倍并引入重构开销。

论文的核心论断是：**真正的瓶颈不是某个算法不好，而是"静态选择"这一范式本身**。作者在 Jetson AGX Orin 上用 FasterTransformer + Llama-2-7B W4A8 做了四维异构性刻画（§3，图 4、图 5）：
1. **prefill 与 decode 之间**：prefill 计算密集，padding 的 TTFT 更低；decode 访存密集，bit-disaggregation 因保留紧凑的低比特权重表示而 TBT 更低。
2. **prefill 内部**：prefill 长度从 4 增到 64 时，**交叉点在长度 8**——短序列时 bit-disaggregation 更优（权重扩展的加载开销摊不开），长序列时 padding 更优（bit-disaggregation 的额外算力成为瓶颈）。
3. **decode 内部**：batch 从 1 增到 64 时**交叉点在 batch = 16**——小 batch 访存受限、大 batch 转向计算受限。
4. **量化位宽**：固定 A8，权重位宽 2→8，padding 的 TTFT/TBT 基本平稳，bit-disaggregation 随位宽线性恶化。

作者明确写下这些交叉点"不具普适性，会随模型架构、位宽、batch 变化"（§3）。图 1 进一步给出机理：给定 N、K，最优算法随 M 变化，且 M 由序列长度与 batch 动态决定——这就是静态范式必然次优的根本原因。

**核心洞察**：LLM 推理中 mpGEMM 的**问题空间其实很小且有界**——N、K 由模型结构静态决定，只有 M 动态。作者实测 Llama-3-8B 全模型只有 **4 种**不同的 `(N, K)` 组合。既然策略集合有限、工作负载空间有界，就可以**离线穷举 profile，构造 Oracle Policy Map，运行时零开销查表**。这一"有界空间 ⇒ 穷举可行"的判断是整篇论文的立足点。

## 核心设计

### 1. DPR 计算模型：统一描述所有 mpGEMM 策略（§4.2）

DPR（Decomposition–Partial Product–Reconstruction）把任意 mpGEMM 拆成三段：

- **Decomposition**：由位划分方案 `P_A = (q_1, …, q_m)` 把矩阵按比特逻辑切分成若干分量（`A = Σ 2^{...} A_i`），再经 **Physical Representation Mapping** 把这些异质逻辑分量**上提到统一的、硬件原生支持的位宽**。上提目标由 **Hardware-Aware Promotion Principle** 决定：取所有逻辑分量的最大位宽 `b_max`，上提到能容纳它的最小原生精度 `b_target = min{h ∈ H : h ≥ b_max}`（Orin 上 `H = {1, 4, 8}`）。这一步是必须的，因为 Tensor Core 是专用引擎，只支持固定的对称精度对。
- **Partial Product**：所有物理张量位宽一致，于是 `m × n` 次乘法都能落到同一类原生指令（IMMA/BMMA）。但每个部分积都是 **int32**，这是一条硬性权衡：分解越细，int32 中间结果的内存占用越大，直接挤压共享内存与 occupancy。
- **Reconstruction**：利用分配律，用权重和的系数把部分积组合回 `Y`。

DPR 的价值不在数学（就是分配律），而在于**把"策略设计"变成"选择位划分方案"这一维参数化问题**，从而可以系统性生成策略组合，而不是靠人拍脑袋。

### 2. 三种策略原型：Throughput / Memory / Balanced（§4.3，图 7）

| 策略 | DPR 中的位划分 | 硬件路径 | 适用区间 |
|---|---|---|---|
| **Padding** | 平凡划分 `P_A=(A_bit)`，不分解 | INT8 Tensor Core，权重上提 8 bit | 大 M、计算密集 |
| **Bitwise** | 最细划分 `P=(1,1,…,1)` | 1-bit BMMA，`W_b·A_8` 个位平面对 | 小 M、访存密集、超低位宽 |
| **Split** | 准对齐划分，每块尽量大但 ≤ 4 bit（如 `P_A=(4,4)`） | INT4 Tensor Core，(2M,N,K) 单次 GEMM | 中等 M 的折中区间 |

Split 的关键论证在中间结果占用：Bitwise 下 `W_bA8` 的中间 int32 存储为 `4·(8W_b)·T_M·T_N` 字节，Split 只需 `4·2·T_M·T_N`，即**减少 `4W_b` 倍——W4A8 下是 16×**（32 个 int32 部分积降到 2 个）。因为中间结果在重构前通常要驻留共享内存，这一减少直接降低共享内存压力、提升 resident CTA 数，这正是 Split 能赢在"中间 M"区间的机理。

### 3. 策略调度器：离线穷举 + 运行时查表（§4.4）

- 离线：静态分析模型得到有限的 `(N, K)` 类型集，对 `M ∈ [1, 8192]` 全量 profile 每个候选 kernel（充分 warm-up + CUDA events），取最低平均延迟者，得到 `workload → 函数指针` 的 Oracle Policy Map。
- 存储代价核算：**4 种类型 × 8192 个 M × 8 B ≈ 256 KB**，可忽略。
- 运行时：按 shape 直接查表 + 间接调用。作者称调度开销总计 **< 3 ms**。

### 4. 工程实现细节（§5）

- Padding 与 Split 基于 CUTLASS 3.1.0；Bitwise 是自写 BMMA kernel，沿用 ABQ-LLM 的权重布局以最大化合并访存，并做选择性融合（激活量化与 Decomposition 融合）以减少全局访存。
- Split 限制权重位宽 ≤ 4（超过 4 时相对 Padding 已不再减少权重访存）：权重离线上提为 4 bit packed 布局；运行时把 8-bit 激活拆成两个 4-bit 分量拼成 `2M × K` 堆叠矩阵，与权重做一次 `(2M, N, K)` CUTLASS GEMM，得到堆叠的 `(2M, N)` int32 中间结果，再由轻量 merge kernel 完成重构与反量化。
- 全部**分解后的权重都物化在全局内存**中，用显存换性能。总实现 **> 15 KLoC**（C++ / CUDA 12.6），作为 mpGEMM backend 接入 FasterTransformer，只需把标准 mpGEMM 调用重定向到调度器。

## 关键证据

测试床：Jetson AGX Orin 64 GB（Ampere sm_87，MODE_50W，JetPack 6.1 / CUDA 12.6），模型 Llama-3-8B，实现 W2A8/W3A8/W4A8/W5A8 四档；泛化实验在 A100 80 GB 上另生成一套引擎（§6.1）。基线：ABQ-LLM（bit-disaggregation SOTA）、llama.cpp（在线 padding）、TensorRT-LLM（W8A8 SmoothQuant 与 W4A16 AWQ，因 Orin 版无原生 W4A8）、QServe（W4A8KV4，仅 A100 可用）。

- **Prefill（图 8，pl 16–1024，bs 1/2/4/8）**：相对 ABQ-LLM 峰值 **448.69×**，相对 TensorRT-LLM **1.17×–2.38×**。差距来源清晰：ABQ-LLM 撞"**共享内存墙**"——int32 中间态使每 block 共享内存占用高 32×，SM 资源被打满，调度器每 SM 只能启动 **3 个 thread block**，每 block 只算 **8×48** 的输出 tile；bs=8、pl=1024 时 ABQ-LLM 的 TTFT 涨到约 **39.4 分钟**，ADAngel 用 Padding 绕开，保持 **5.27 s**。
- **短 prompt 区间**：bs=1、pl=32 时相对 llama.cpp 降延迟 **65.9%**（**43 ms vs 126 ms**）。原因在实现细节：llama.cpp 的 kernel 在 persistent stream-k 调度下 CTA 级并行度有限，且没有 global→shared 的异步流水，无法隐藏访存延迟；ADAngel 的 Bitwise/Split kernel 有异步流水。
- **Decode（图 9，bs 1–8）**：M=1 时相对 TensorRT-LLM W8A8 快 **1.95×**——既避开用 8 bit 存 4 bit 权重的物理带宽冗余，也避开了静态 padding kernel 在固定 INT8 shape（典型 M=16）下 **93.75%（15/16）** 计算周期被零填充浪费的问题；bs 2–8 平均快 **1.82×**（此时 Split 在"消除冗余"与"控制共享内存"之间取得平衡）。
- **跨位宽（图 10、图 11）**：W2A8/W3A8/W5A8 下 TTFT 相对 llama.cpp 平均快 **3.43×**、相对 ABQ-LLM 最多 **200×**；decode TPS 峰值相对 llama.cpp 快 **7.35×**。W5A8 下 Split 失效，短 prompt 收益因此变小（pl=64 时 92 ms vs W2A8 的 65 ms）。
- **显存账本（§6.2）**：bs=8、pl=1024、生成 128 token 时峰值 **18.80 GiB（约 Orin 的 31.5%）**，其中权重 14.96 GiB、KV cache 1.125 GiB、ADAngel GEMM workspace 896 MiB。
- **泛化到 A100（图 12、图 13）**：相对 QServe 快 **2.12×**（TTFT）与 **1.72×**（TPS）；作者解释为 QServe 的渐进分组量化开销在大 batch 下被并行度掩盖，但在小 batch 下暴露，而 ADAngel 的自适应正好在这些点选到更合适的策略。
- **消融（图 14）**：规则式基线 ADAngel-R（`M∈[1,8]`→Bitwise、`(8,32]`→Split、`>32`→Padding）在 prefill 上接近但**在 decode 的 bs=2–4 落后于完整 ADAngel**，因为只看 M、忽略了 N/K 带来的算术强度差异——这是"细粒度 (M,N,K) 查表"存在必要性的最直接证据；去掉 Split 则在 pl=16–64 与 decode bs=2–4 明显退步。
- **离线成本**：Orin 上为 Llama-3-8B W4A8 构造 dispatch 表（4 个 `(N,K)` × `M∈[1,8192]`）一次性 profile **约 5.7 小时**、峰值内存 **约 1.7 GB**（§5）。

## 隐含假设与批判性分析

1. **"离线穷举"的有效性建立在"模型固定 + 硬件固定"之上，而这恰是边缘部署中最不稳固的两个变量**。5.7 小时的 profile 成本对一个模型/一个硬件组合尚可接受，但现实中边缘设备上的模型会被频繁替换（LoRA 热插拔、多模型共存、端侧 OTA 升级），硬件也会跨 Orin/Thor/手机 SoC 碎片化。每次都要重跑数小时 profile，等于把"编译期特化"的成本转嫁给了部署流程。论文只提到"同硬件平台上共享同 `(N,K)` 的模型/层可复用"和"可按图 1 剪枝搜索空间"，但没有给出跨模型迁移的实测。
2. **查表假设 `(M, N, K, bits)` 足以确定最优策略，而忽略了缓存与并发状态**。真实 LLM 推理里同一个 mpGEMM 的最优策略会受**KV cache 占用、L2 残留、同流并发 kernel、动态电压频率（Orin 的 MODE_50W 有功耗墙与热节流）**影响。论文的 profile 是"孤立 benchmark 每个 kernel"（§4.4），单次 warm-up 后取平均延迟；而 §6.1 明确设定了固定功耗模式，未讨论降频后策略是否会翻转（例如计算受限区间因降频扩大，Padding 的优势区间会更宽）。这是典型的"离线 profile 与在线运行条件不一致"风险。
3. **查表对 M 上界的假设（8192）是硬边界的**。论文覆盖 `M ∈ [1, 8192]`，对 batch × 长上下文的组合，M 可以轻易超过这个范围（例如 bs=8、pl=1024 已经接近上限）。超出后是回落到某个默认策略还是重跑 profile，论文没有交代。作者只说"覆盖了目标范围内序列长度变化带来的所有 M，因此推断能处理序列长度振荡"（§6.2）——这是推断，不是验证。
4. **显存换性能的代价在边缘侧可能不可接受**。§6.2 自述"把所有分解后的权重物化在全局内存中"，workspace 896 MiB 相对 14.96 GiB 权重不算大，但注意 DPR 显式允许一个权重同时存在多个位平面副本（Bitwise 下 `W_b` 份）。Orin 是 64 GB 统一内存、实测只占到 31.5%，所以问题被掩盖；若换到 8/16 GB 的消费级或车载 SoC，多份物化 + int32 部分积的共享内存占用会直接决定可行性，而论文没有在紧内存设备上验证。作者也承认"这一选择只在显存不是主要瓶颈的区间成立"。
5. **448.69× 是一个"对手崩溃"型数字，不宜作为设计优越性的主要论据**。这个数字对应 ABQ-LLM 在长 prefill + 大 batch 下撞共享内存墙的退化路径（39.4 分钟）。真正有信息量的是相对 TensorRT-LLM 的 1.17×–2.38× 与相对 llama.cpp 的 3.43×——但要注意 TensorRT-LLM 在 Orin 上**没有原生 W4A8**，比较对象是 W8A8 与 W4A16，属于"跨精度"对比而非同精度对比，这会系统性放大 ADAngel 的优势（ADAngel 享受了 4-bit 权重的访存红利，而 W8A8 基线没有）。同理，llama.cpp 的劣势部分来自其 kernel 缺少异步流水与 CTA 并行度——这是**实现质量**差距，不是**范式**差距，而论文的叙事把二者混在一起。
6. **未触及算子融合与 attention 层**。评测全部围绕 Linear 层 mpGEMM，而 decode 阶段真正的时间大头在 attention（尤其长上下文），ADAngel 的收益会被摊薄；论文的 pl 最大只到 1024，回避了这一区间。此外，三种策略族 × 多个位宽 × 每个 `(N,K)` 特化意味着大量 kernel 变体需要维护与验证，这部分工程负担在 15 KLoC 里未体现。

## 关联脉络

- **直接对比与继承**：ABQ-LLM（bit-disaggregation + Ampere 1-bit Tensor Core，最重要的对照组，ADAngel 的 Bitwise 策略直接沿用其权重布局）、llama.cpp（在线 padding）、TensorRT-LLM（W8A8/W4A16）、QServe（W4A8KV4）、Marlin（为特定精度对写死 kernel 的静态路线）、T-MAC（LUT 路线）、MixPE / BitFusion（硬件侧非对称位宽加速器）。
- **与 [[Quantization]] 的关系**：GPTQ/HQQ/AWQ/QuIP/QLoRA 关注"如何量化得准"，SmoothQuant/RPTQ/FlatQuant 关注"如何让激活也可量化"，而 ADAngel 明确站在下游——**量化算法产出的精度组合，如何被高效执行**。量化研究的进展会不断产生新的 `(W_bit, A_bit)` 组合，而 DPR 恰好把"支持新组合"的成本从"写新 kernel"降为"选新的位划分方案"，这是它相对 Marlin 式静态特化的结构性优势。
- **边缘推理的上下文**：[[LLM-Serving]] 的数据中心版本追求吞吐与显存效率（[[KV-Cache]] 管理、[[Chunked-Prefill]]、[[Model-Parallelism]]），而本文的约束是芯片面积/功耗/成本，因此"离线 profile 换在线零开销"这种在云端不可接受的权衡在边缘成立——与 [[Nixie-OSDI26]] 在消费级 GPU 上用在线调度换透明性恰好相反。
- **同批次可对读**：[[CoPilotIO-OSDI26]] 同属"把有限硬件资源从非计算任务中解放"，但它解放的是 SM（从 I/O 轮询），ADAngel 解放的是 Tensor Core 的有效算力（从零填充与冗余位宽）；[[MoonBright-OSDI26]] 的低延迟显存重映射若与"物化多份分解权重"结合，可用虚拟别名替代物理复制，缓解第 4 条批判中的显存代价。[[SANI-OSDI26]] 与本篇共享"边缘设备 + 异构负载 + 静态映射失效"的问题结构，只是一个在 GPU kernel 层、一个在 CPU 核间调度层。
- **编译器视角**：ADAngel 本质上是"用 profile 驱动的查表代替代价模型"，与 [[Triton]]、[[LLVM]] 生态中的 autotuning 哲学相近，但搜索空间被 DPR 参数化约束得极小，因此能穷举而非启发式搜索。同批次的 [[TileLoom-OSDI26]]、[[VTC-OSDI26]]、[[MPK-OSDI26]] 分别从 dataflow 规划、虚拟张量、mega-kernel 角度处理同一类"算子如何映射到硬件"的问题。
