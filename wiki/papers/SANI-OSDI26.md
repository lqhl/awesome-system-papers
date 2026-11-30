---
type: paper
title: SANI：让移动端 AMP CPU 的所有核心都用于 DNN 推理的异构感知框架
full_title: "Unleash All Cores: Asymmetry-aware Scalable DNN Inference on Mobile CPUs"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-sang.pdf]]"
source_md: "[[osdi26-sang.md]]"
tags: [mobile, amp-cpu, dnn-inference, scheduling, kernel-affinity, energy-efficiency]
updated: 2026-11-30
---

# SANI：让移动端 AMP CPU 的所有核心都用于 DNN 推理的异构感知框架

> **原题**：Unleash All Cores: Asymmetry-aware Scalable DNN Inference on Mobile CPUs

## 核心问题与洞察

移动 SoC 普遍采用 AMP（Asymmetric Multiprocessing）架构——big 核负责重负载、LITTLE 核负责能效（§1）。直觉上把算子的输出张量切成块、分给**所有**核并行应该提升吞吐，实测却是反的：**加入 LITTLE 核会让端到端延迟最多增加 37%**（§1、图 3）。作者把这个现象命名为 **performance-collapse paradox**。

根因被精确定位到 **wait latency**：Arm-CL 的默认调度把任务均分给各线程，完全不考虑核间性能差。在「4 big + 1 LITTLE」配置上用 Perfetto 抓时间线（图 4a）可以看到，LITTLE 核上的线程执行相同 workload 需要长得多的时间，于是快的 big 核线程在同步屏障上空转；延迟分解显示引入 LITTLE 核后 **wait latency 占总时间比例从约 5% 升到 30%**（图 4b）。

已有三条路线各缺一角（§2.2）：
- **只用对称核**（Arm-CL 默认）：典型 1+3+4 配置下只用一个核，完全放弃 LITTLE 核的能效与吞吐；
- **按能力比例静态切分**（MNN）：理想下能平衡，但在移动端**运行时干扰**下极脆弱；
- **细粒度动态派发**（AsyMo）：小任务多、自适应，但**任务获取开销**高（每次 dequeue 都要竞争）。

两条关键观察（§2.2）：

**Observation 1：静态 workload size 在受干扰环境中必然次优。** 大 workload 减少获取开销却在干扰下放大 wait latency（持最后一块的慢线程让其余线程整块期间空转），小 workload 反之（图 5）——无法用固定参数解决的二难。

**Observation 2：核类型与 kernel 实现之间存在 affinity。** 同一算子的最优实现**不是全局唯一**的：在 GEMM 上，big 核的最优 kernel 比次优快 **9.1%**，而 LITTLE 核上偏好反转；DepthWise 卷积上更极端，用错 kernel 性能劣化 **超过 34%**（表 1：h1 = hybrid_6×16、sg = sgemm_8×12、d1 = depthfirst_2×2、d2 = depthfirst_3×3）。现有框架在初始化时为每个算子选**唯一** kernel 并全局套用，等于强制其中一个 cluster 跑非亲和 kernel；更要命的是运行时 workload 迁移后这种错配会持续。

动机数据（图 2）：移动 **CPU 是唯一普遍可用的后端**——对 MobileNetV3 这类轻量模型，良好优化的 CPU 推理比移动 GPU 快 **6–11×**；GPU 走 FIFO 调度会与渲染争抢；NPU 兼容性差（Pixel 9 上 SqueezeNetV1.0 回退到 CPU 慢 **10×**，46.5 ms vs 4.4 ms；OnePlus 12 上连 ResNet-50、Inception-V3 都跑不起来）。

## 核心设计

三个协同组件（图 6）：

### 1. Affinity-Aware Kernel Issuer（§3.2，图 7）

三步：**Kernel Selection → Block Unification → Asynchronous Preparation**。

- **Kernel Selection**：对每个算子与 cluster，用亲和度分数 `A(O_j, K_i, H)` 为候选 kernel 打分，综合 `C`（算术量）、`M`（访存量）、`I`（指令兼容度，衡量 SIMD 等专用指令与目标微架构的匹配），权重 `α, β, γ` 由离线 profiling 线性回归拟合，分数与延迟成反比并取 argmax，于是每个算子得到一对 kernel。
- **Block Unification**：不同 kernel 的输出 tile 形状与计算顺序不同，直接调度/迁移会乱。SANI 引入与 kernel 无关的 **block** 抽象，tile 维度取两种 kernel 原生输出 tile 的**最小公倍数（LCM）**，迭代顺序统一为 height-first。这样「一个 block 索引」与「两种 kernel 各自的 workload 索引」建立确定的双向映射，迁移时的索引转换退化成查表。
- **双队列 + 异步准备**：每个 cluster 一个队列，初始块数按相对算力比例分配。分队列既让线程取到的块已带好本 cluster 的亲和 kernel、数据在私有 cache 中已热，也避免单一全局队列在每次 dequeue 时的全局竞争。准备阶段（双 kernel 内存分配、权重预转置成各自原生布局、索引表构建）在模型加载时**一次性**完成，并用线程池**并行**执行（这些阶段本身多为单线程，正好用上多核），结束后屏障同步再进入在线推理。

### 2. Adaptive Granularity Scheduler（§3.3，算法 1，图 8）

设计原则：**"With great power comes great responsibility"**——跑得快的线程扛更大的 workload（不易成为瓶颈），慢线程处理更小的块以免拖累全局。实现上把 workload 定义为结构体 `W`（各维 start/end、切分维度、kernel 指针），并定义 `merge`（沿某维合成若干连续 W）与 `split`（沿某维切成 n 份），二者都在**单个 cluster 队列内**进行并保留 kernel 指针。

调度按轮进行：每线程维持一个计数器 `C_i`（初始 1）。本轮结束后按完成时间排序，最快的 `k` 个线程 `C_i += 1`（下轮合并更多块），最慢的 `k` 个线程 `C_i −= 1`；当 `C_i < 1` 时该线程下轮必须 `split`，且切分时**先选择迭代次数仍大于线程数的最小维度**，避免切出过小任务。这一扰动式反馈回路同时吸收了**硬件不对称**与**运行时干扰**两种误差来源。

复杂度：N 个 workload、T 线程，出队一次为 `O(N)`，跨轮 merge 累计 `Θ(N)`，每次 split 至多产生 T 个子任务（常数因子），每轮排序 T 个时间为 `O(1)`，整体 `O(N)`——自适应未引入超线性成本。

### 3. On-Demand Kernel Switcher（§3.4，图 9）

当某 cluster 的队列耗尽、调度器从另一 cluster 迁移 workload 时，迁过来的块带的是**对方**的 kernel，直接执行就会吃 affinity 错配的亏。切换器做三件优化：
1. **预建直接映射查找表**，运行时 O(1) 查索引；
2. **阈值过滤**：小于某尺寸的 workload 免转换（收益不足以抵消开销）；
3. **合并块的列式转换**：利用合并块的 start/end 索引一次性取出整段目标索引，避免逐子块查找，并借 height-first 布局进一步优化。

例：big-affine tile 为 1×2、LITTLE-affine 为 2×1，LCM 得统一 2×2 block；4×4 输出张量划成 4 个 block，block 2 对应 big kernel 的索引 3、4 而对应 LITTLE kernel 的索引 2、4。切换器查表后只替换 kernel 指针与索引，**保证算出相同的输出区域**。

### 4. 实现（§4）

在 **Arm-CL v52.3** 上约 **11.6 KLoC**：覆写 `schedule_common()` 注入自定义调度器（不改用户代码）、每 cluster 独立队列 + pthread 亲和绑定、重写 `estimate_cycles()` 以喂入 big/LITTLE 各自的硬件 profile，且只在两种亲和 kernel 不同时才做 dual-kernel issue。

## 关键证据

五台设备：Google Pixel 9（1×Cortex-X4 + 3×A720 + 4×A520）、OPPO Find X3 Pro、Redmi K60、OnePlus Ace 5 Ultra、Odroid XU4 开发板；Find X3 Pro 改装以接 Monsoon Power Monitor 测功耗。六个模型：MobileNetV2、ResNet-50、SqueezeNet、ShuffleNet、Inception-V3、GPT-2（GPT-2 经 Arm NN 的 TFLite parser 部署，因 Arm-CL 不支持 transformer；用固定 20-token prompt）。全部 FP32 + NEON。基线：Native（Arm-CL 默认）、AsyMo（源码移植到 Arm-CL 的 latency-first 模式）、MNN（**只移植其调度策略**到 Arm-CL 以保证公平）（§5.1）。

- **总体延迟（图 10）**：相对 Native / AsyMo / MNN 的平均降低分别为 Pixel 9 **17.6/9.8/12.0%**、Find X3 Pro **23.7/14.4/15.0%**、Redmi K60 **19.9/13.7/15.0%**、OnePlus Ace **21.4/15.7/16.7%**、Odroid XU4 **19.0/15.5/16.6%**。
- **模型差异（相对 Native）**：MobileNetV2 **15.7%**、SqueezeNet **17.7%**、ShuffleNet **21.0%**、ResNet-50 **19.3%**、Inception-V3 **29.5%**、GPT-2 **16.1%**。原因由「可 dual-issue / 可并行 kernel 占比」与「merge 频次」解释（图 11）：Inception-V3 与 ShuffleNet 的亲和 kernel 可并行比例最高；ResNet-50 的 merge 最频繁，获取开销下降最明显。Inception-V3 的性能由 **Permute** kernel 主导，而该 kernel 实例主维度只有 **7**（图 12），并行度极差；AsyMo 的多维切分反而切得过细、获取开销吃掉并行收益。SANI 先用 block unification 造出较粗但可控的块池，再由自适应调度器细调。
- **不对称度与扩展性（§5.2，图 13）**：用 `neon_sgemm` 测单线程性能，各测试床 big:LITTLE 比为 **2.6:1–3.4:1**，收益随比值上升（3.2:1 → 23.7%，3.4:1 → 19.9%，2.6:1 → 17.6%）。纯 big 核配置下 SANI 仍有收益（Pixel 9 双 big 核 + ResNet-50 相对 Native −12.5%、相对 AsyMo −9.4%），说明 Arm-CL 的单 kernel + 固定划分即便在全同构核上也浪费了并行度；引入 LITTLE 核后优势放大（Pixel 9 4B+1L + ShuffleNet：−19.3%/−15.3%；Find X3 Pro 全核 + ResNet-50 相对 Native −19.4%）。
- **运行时干扰（图 14，MobileNetV2，四种场景：CPU-Null / 50% 压力 / 100% 压力 / YouTube 播放）**：wait latency 在所有场景比基线低 **20%–40%**；执行延迟在干扰下低 **7%–10%**（后者归功于 on-demand kernel switcher）。有个反直觉现象：中等压力下 wait latency 反而略低于空闲场景，因为压力线程主要占据 big 核，**缩小了核间性能差**。
- **能耗（图 15）**：ResNet-50 与 Inception-V3 这类计算密集网络上，相对 Native 降 **34.1%–35.3%**、相对 AsyMo 降 **32.5%–39.0%**、相对 MNN 降 **37.1%–37.3%**；轻量模型（MobileNetV2、ShuffleNet）降 **5.5%–30.5%**。
- **消融（图 16，SqueezeNet / ShuffleNet）**：
  - 对称 4B：只开 issuer → **4.0% / 6.7%**（此处无双 kernel 选择，收益全部来自 block unification 对「尴尬维度」的并行度恢复）；再开 scheduler → 额外 **5.2% / 8.6%**（同构核下也能吸收后台干扰）；最后开 switcher → **0.0%–0.2%**（没有异构迁移，符合预期）。
  - 非对称 4B+4L：issuer → **9.5% / 9.6%**（此时真的做 dual-kernel issue）；scheduler → 再额外 **10.5% / 13.5%**；switcher → **7.1% / 8.0%**。
- **开销（§5.4）**：ShuffleNet 上双 kernel 异步准备 + merge/split + 运行时转换的累计开销**远低于 3 ms**（总推理为数百分 ms）；额外内存峰值**< 2 MB**（典型模型 60–100 MB），索引表按**算子形状对**存储，重复的 Conv-BN-ReLU 模式复用模板，故不随深度线性增长。

## 隐含假设与批判性分析

1. **作者自己划定了范围：不做端侧大模型推理，而这是本篇最该被追问的边界**（§5.5）。论文实测 Qwen-1.5-4B 在 Pixel 9 的四个 big 核上只有 **22.78 prefill tokens/s、6.10 decode tokens/s**，明确承认 NPU 栈（llm.npu）能到 1000+ tokens/s。GPT-2 的 16.1% 收益来自与更大 transformer 同类的 MatMul/GEMM kernel，作者据此**推断**可迁移——但 LLM decode 的瓶颈是**访存带宽**而非核间负载均衡，`merge/split` 在低算术强度下能带来的收益会大幅缩水，而 dual-kernel issue 还额外增加 weight 副本的内存占用（对端侧 LLM 是稀缺资源，虽然只报了 <2 MB）。这是"operator-shape 抽象可迁移"与"性能收益可迁移"之间的逻辑跳跃。
2. **核心实验都是在"没有并发前后台应用"的干净环境里做的，而论文的立论恰恰是"移动端干扰无处不在"**。§2.2 的测量设置明确写着 "All measurements were conducted without concurrent foreground or background applications"。干扰只在 §5.2 的第四个实验（图 14）里被引入，而且只用了 MobileNetV2 一个模型、Pixel 9 一台设备、四种场景（其中两种是 `stress` 合成负载）。换句话说，**"干扰下的鲁棒性"这一最需要证据的维度，证据量最小**。而 §5.2 的主体对比（五设备六模型）都是在无干扰条件下测的——那么这些数字与真实用户场景的对应关系是开放的。
3. **调度器的反馈回路有未被讨论的稳定性与结构性天花板**。算法 1 用"最快 k 个加、最慢 k 个减"的扰动式反馈，`k` 固定，`C_i` 的上界与 `k` 的选取依据都未交代。在抖动剧烈的环境里 `C_i` 可能反复震荡（本轮快 → 拿更大块 → 恰好被抢占 → 又切小），论文只给了图 11（下）的 merge-split 频次，没有把它与干扰强度挂钩。更根本的是，`wait`/`execution` 二分本身假设了"每轮结束到屏障同步"的模型，**最慢的线程决定整轮边界**，无论怎么切分都只能缓解、不能消除这条尾巴；对 120 FPS 对应 8.3 ms 帧预算这类硬实时场景，这是结构性的硬上限。真正的解是无屏障的异步/工作窃取，但那又难以做全局 merge/split 决策——这一内在张力论文没有正面讨论。
4. **能耗结论的适用范围被数据本身限制**。34%–39% 的降耗只出现在 ResNet-50 与 Inception-V3 这两个计算密集模型上，轻量模型只有 5.5%–30.5%——而移动端实际部署的绝大多数恰恰是轻量模型。作者在 §5.2 末尾也诚实指出：延迟容忍的后台任务只用 LITTLE 核最省电，SANI 只在"必须用混合模式"时才有价值。这个限定很重要，但摘要里的 "up to 39%" 容易被误读为普遍收益。
5. **基线公平性与成本口径都有折扣**。把 MNN 与 AsyMo 的**调度策略移植到 Arm-CL** 以消除框架差异是正确做法，但 AsyMo 原论文的收益可能部分来自 kernel 层配套优化，只移植调度算法会低估它；反过来 SANI 重写了 `estimate_cycles()`、加了异步准备与线程池，消融只分离了三个机制，未分离"更强的代价模型"与"自适应调度"的贡献。此外每个算子都要把权重预转置到两种布局，意味着**权重副本常驻翻倍**，而论文只报 < 2 MB 的"额外工作空间"——两份原生布局权重是否计入并不清楚，对 60–100 MB 模型已不算小，对端侧 LLM 的 GB 级权重则是决定性的。

## 关联脉络

- **被对比与超越的基线**：Arm-CL（Native 基线，也是 SANI 的实现底座）、AsyMo（cost model 引导的细粒度非对称调度，最直接的竞争者）、MNN（按算力比例静态切分）；上游谱系还包括 TensorFlow Lite、NCNN、Paddle-Lite、ONNX Runtime、PyTorch Mobile，以及 GPT-2 的实际载体 Arm NN。
- **kernel 选择这一支**：NeoCPU（按架构调 kernel 参数）、NNV12（优化冷启动）、FlexNN（内存约束下选实现）——共同局限是**选择一旦做出就固定**；SANI 把它拆成"离线为每 cluster 各选一次" + "迁移时按需转换"。
- **AMP 调度这一支**：COLAB、WATS（预测模型 + work stealing）等 OS 级调度器应用无关、工作在粗粒度 OS 线程上，无法做算子级切分，更无法改变 workload 粒度。SANI 定位是 application-aware 的算子级调度，与 [[Linux]] 的 CFS/EAS 互补：内核决定"哪个线程上哪个核"，SANI 决定"每个线程拿多少活"。
- **同批次对读**：[[Nixie-OSDI26]] 是消费级 GPU 上**时间维度**的多应用复用（显存不够就整体换出 + MLFQ 式优先级推断），SANI 是移动 CPU 上**空间维度**的异构核利用（负载不均就动态切分），二者共享"端侧硬件 + 用户交互优先 + 静态策略失效"的问题结构，只是一个在显存层、一个在任务粒度层。[[ADAngel-OSDI26]] 与本文共享"离线 profile/cost model 驱动在线决策"的方法论，也共享"离线条件与在线运行不一致"的同类风险。[[CoPilotIO-OSDI26]] 把 CPU 当作 GPU 的副驾驶，本文把 LITTLE 核当作 big 核的副驾驶——都是让异构单元各做擅长之事，只是前者跨设备、后者在芯片内。
- **概念页关联**：[[Quantization]] 是端侧推理的另一条主线，与本文正交（量化减计算量，SANI 提升单元利用率，可叠加）；XSched 等工作已做 XPU 级抢占，但 SANI 只在算子内切分、不涉及抢占。
