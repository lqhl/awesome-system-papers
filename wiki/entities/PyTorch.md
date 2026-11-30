---
type: entity
title: PyTorch
kind: framework
aliases: ["PyTorch", "torch", "TorchInductor", "torch.compile", "torch.export"]
tags: [framework, compiler, inductor, on-device, optimizer-library, profiling, kernel-benchmark, delegation]
updated: 2026-11-30
---

# PyTorch

**PyTorch** 是当前 ML 系统的事实默认前端：它既是研究者写模型的接口，也是几乎所有论文的基线（`torch.compile`、`torch.mm`、`torch.sparse`、`torch.export` 都成了公共词汇）。它的边界因此不在表达能力上，而在**五个可以被外部接管的层**：编译器的融合边界、端侧导出的算子边界、优化器接口的部署边界、剖析与内核评测的观测边界，以及分布式语义层（DDP 的 bucket 顺序、`functional optimizer` 的逐参数独立性、`all_to_all_single` 的函数签名）。

这些工作的方向高度一致：**PyTorch 定义的接口赢，PyTorch 自带的实现经常输**。[[Flashlight-MLSys26]] 指出 TorchInductor 在注意力变体上几乎全面落后 FlexAttention，[[MultiAgent-PyTorch-Tuning-MLSys26]] 里 `torch.compile` 作为基线只有 **1.64×**（对方 2.88×），[[PyLO-MLSys26]] 证明学习型优化器在 PyTorch 里缺的从来是一个等价的 `torch.optim` 接口而不是算法，[[ExecuTorch-MLSys26]] 说明部署需要先把图导出成两级 IR 才能脱离 Python 语义。**接口在，能力补在外面**——这是理解这条链的主线。NSDI 2026 的五篇又添了一个反方向的证据：**有些接口不该被换，因为别人拿它当契约**——[[Checkmate-NSDI26]] 靠 PyTorch DDP 的 bucket 倒序 binpacking 与 `functional optimizer` 的逐参数独立性重组梯度，[[FAST-NSDI26]] 保留 `all_to_all_single` 的函数签名而把实现全换，[[MuxTune-NSDI26]] 用 hook 与 `torch.fx` 把 adapter 挂到现有模块上而不重建模型。

---

## 一、五个被接管的层

| 层 | PyTorch 的现状 | 谁在接管 | 量化锚点 |
|---|---|---|---|
| 编译器融合边界 | 只融合骨架相同的算子，或允许逐元素融进归约；`softmax(QK^T)` 需要两趟 | 归约 IR + 结构性融合 + 同态改写（[[Flashlight-MLSys26]]） | 相对 FlexAttention 最高 **1.48×**；`torch.compile` 在几乎所有变体上显著更慢 |
| 端侧导出边界 | 运行需要 Python 语义与完整算子集 | 两级 IR + delegate + 静态内存规划（[[ExecuTorch-MLSys26]]） | 反序列化 **5.3×**、初始化 **37.4×**；MCU 运行时 **13–26 KiB** |
| 优化器接口边界 | `torch.optim` 只覆盖逐坐标手工优化器 | 对齐 `torch.optim.Optimizer` 的学习型优化器库（[[PyLO-MLSys26]]） | 单步 **39.36 → 205.59** samples/s（ViT-B/16） |
| 观测边界 | 缺全栈统一视图与统一内核评测契约 | 三层剖析工具（[[XPROF-MLSys26]]）+ 四段式 trace schema（[[FlashInfer-Bench-MLSys26]]） | TPU 主机开销 **<0.3%**、H100 约 **2.3%**；32 个正确性错误里 **30 个是编译失败** |
| 分布式语义层 | DDP bucket、`functional optimizer`、`all_to_all_single`、hook/`torch.fx` | 直接复用为契约（[[Checkmate-NSDI26]]）、保留签名换实现（[[FAST-NSDI26]]）、非侵入挂载（[[MuxTune-NSDI26]]） | Checkmate 影子侧零额外内存、bus bandwidth 98.4/100 Gbps 追平 IB 版 NCCL；FAST 接口兼容而调度全换 |

第六个被接管的层不在 PyTorch 内部，而是**搜索空间**：[[MultiAgent-PyTorch-Tuning-MLSys26]] 把「改 PyTorch 推理」当成一个可被智能体搜索的设计空间，用 KernelBench 的几何平均加速比作判据。

---

## 二、逐层的核心批判

### 1. 编译器：融合边界卡在 GEMM 的物化上

[[Flashlight-MLSys26]] 的诊断不是「Inductor 不够聪明」，而是三处结构性限制：

- **GEMM 不在归约 IR 里**。它把张量收缩建模成 p 维（`m`、`n`）与 r 维（`k`）上的广义归约，让 GEMM 重新落回 loop-level 流水线，于是链接矩阵乘与复杂 prologue 能融进单个 kernel。
- **融合规则只认相同骨架**。它新增一条：producer 的骨架 `[(P_common, P_producer), (...)]` 可以融进 consumer 的 `[(P_common), (P_producer, ...)]`——producer 的输出维变成融合 kernel 的内层归约循环。**代价是牺牲 producer 的一部分并行度**，作者对此的判断是「带宽通常比裸算力更紧张，所以这个交换压倒性地有利」。典型例子是把 `max()` 融进 `QK^T`。
- **stable softmax 的两趟无法直接叠加**。第二趟依赖第一趟的**最终标量**。Flashlight 把 `m` 与 `d` 序列抽象成环上的递推、`E` 为同态，证明 online 版的终点与 stable 版相等（对 `j` 归纳），于是「依赖最终结果」被改写成「依赖运行中的结果」——`exp(m_old − m_new)` 修正已累积的和。在 TorchInductor 里这需要引入 loop-local 变量。

它的实测边界很值得记：对 `score_mod` 类变体最快 **1.48×** 于 FlexAttention（融出的 Triton kernel 更简单，不需要处理 full/partial/empty block）；但对 `block_mask` 类**结论相反**——FlexAttention 的 kernel 执行始终更快（它跳过整块被 mask 掉的计算），Flashlight 赢的是「省掉建 block mask」。而 `torch.compile` 因为几乎在所有情形都显著慢于 FlexAttention，在论文的图里被直接省略。

### 2. 端侧：导出必须先脱离 Python 语义

[[ExecuTorch-MLSys26]] 的两级 IR 是逐级收紧的：`torch.export` 的 Export IR 给四条强保证（形状可靠性、图规范化、张量元数据、程序元数据），再往下的 **Edge Dialect** 要求完全函数化（无变异、无别名）、限制在不足 **300 个 Core ATen 算子**内、显式 dtype 与内存格式特化。只有最后一阶段为支持 KV cache 回写而**在非常特定的场景下**放宽变异/别名限制，且只允许非计算性的状态更新。

这条边界的实际含义是：**算子集越窄，delegate 的实现负担越轻**。每个 delegate 声明自己能加速哪些算子，partitioner 只把全部算子都受支持的子图路由过去，backend 因此不会收到执行不了的子图——这与 [[LLVM]] 式「后端发现问题再退回」是相反的契约。内存在**序列化之前**静态规划（分析每个张量的尺寸与生命周期装入固定 arena、可变状态张量给无限生命周期），这是它能报出 int8 加算子融合把 arena 从 101.2 KiB 压到 3.8 KiB 的前提。

### 3. 优化器：缺的是接口，不是算法

[[PyLO-MLSys26]] 的定位非常克制：它不发明优化器，只让学习型优化器（small fc lopt、VeLO、µLO）能在 PyTorch 里被当作 `torch.optim.Optimizer` 使用，从而**直接叠加解耦权重衰减与学习率调度**。四包切分（`pylo.optim` / `pylo.models` / `pylo.csrc` / 独立评测仓库）让「用」与「元训练」解耦。

真正的系统工作是两趟融合内核。学习型优化器单步 = 构造特征 → 按均方值归一化 → MLP 前向 → 更新；朴素实现把这拆成 74–252 个 kernel 并物化 `mn × d_feat` 的临时张量。PyLO 改成：Kernel 1 一次遍历参数、特征在寄存器就地算出、只累加平方值（三层归约：warp 内 shuffle → 共享内存 → 原子加），共享内存与全局都只需 `O(d_feat)`、**与参数量无关**；Kernel 2 把归一化因子读进共享内存广播、重新构造特征、内联 MLP 前向并写回。**代价是特征被算两遍——用冗余计算换带宽**。kernel 数降到 30–114，且与朴素实现数值等价。

分布式侧的判断同样清晰：Adam 这类逐坐标优化器让所有卡冗余算一遍是合理的，学习型优化器每步太重所以不行，于是把一次 all-reduce 拆成 reduce-scatter → 各卡非冗余算自己那份 → all-gather。这正是 [[Megatron-LM]] 与 [[DeepSpeed]] 的分片语义在优化器步上的复刻。

### 4. 观测：两层账本

[[XPROF-MLSys26]] 提供的是**分层下钻**：高层回答「这一步慢不慢、卡在哪」（Overview、Input Pipeline Analyzer、Roofline），中层回答「为什么这个层没用满硬件」（Graph Viewer、HLO Op Profile、Memory Viewer），底层回答「哪条指令或哪次通信出问题」（Perf Counters、Power & Thermals）。关键是不同角色能从自己的抽象层进入、再沿同一条时间线下钻到硬件计数器。

它的低开销来自一处明确取舍：TraceMe 用本地 ID 而非全局 context 做事件相关性——**运行时省下的传播成本，被后处理的拼接成本替换**。代价在分析侧兑现：Overview 顶层指标生成中位数从 100MB session 的 8.42 s 增到 1GB 的 35.71 s。它还有一个非性能类的价值示范：把执行时间线与功耗遥测对齐后定位到同步操作是功率尖峰来源，插入低影响算子做填补使功率波动下降近 50%、温度摆幅减半（20°C 降到 10°C），而性能损失低于 1%。

[[FlashInfer-Bench-MLSys26]] 提供的则是**契约**：Definition（I/O 规格 + 纯 PyTorch 参考函数作为唯一数学语义）/ Workload / Solution / Evaluation 四段，且合并判据很硬——只有 I/O 规格与参考语义相同、暴露轴集合与 const/var 角色相同、所有 const 轴取值一致才算同一 Definition；**拒绝可选输入与行为开关**，行为不同就新建 Definition 而不是加运行期 switch。这条「不许开关」的规矩，正好与 PyTorch 生态里到处是 `if` 分支的算子实现相反。

### 5. 分布式语义：别人把你的数据结构当契约

前四层讲的是「PyTorch 的实现不够快」，这一层讲的是它提供的**语义**被外部系统直接复用：

- **DDP 的 bucket 顺序变成重组协议**：[[Checkmate-NSDI26]] 把交换机上镜像的梯度重组回参数，依据是 `torch.distributed` 的确定性发送顺序与 DDP 倒序 binpacking（默认 25 MB 上限）——层只是指向 bucket 内偏移，因此零额外内存、无需拷贝；影子节点跑的是同一个 PyTorch 循环，只把 forward/backward 换成 `buckets.recv()`。这条设计成立的前提完全在 PyTorch 侧：**bucket 划分与发送顺序不能变**。
- **`functional optimizer` 的逐参数独立性变成并行切分依据**：同一个系统把 AdamW 的优化器步按参数横向切到多台影子节点（28 核 500 ms、112 核 180 ms），因为 SGD/Adam/AdamW 的单参数更新互相独立。[[PyLO-MLSys26]] 与本页前面的 reduce-scatter 改造用的是同一性质，只是方向相反。
- **接口兼容而实现全换**：[[FAST-NSDI26]] 的 API 直接对齐 `all_to_all_single`，但内部把 alltoallv 拆成「服务器内重平衡 + Birkhoff 置换阶段 + 回重分配」——这是本页主线的最纯粹形态：**签名归 PyTorch，时间线归自己**。
- **不用重建模型就能挂新语义**：[[MuxTune-NSDI26]] 用 PyTorch hook 把 Dispatch/Aggregate 包进被 hook 的 BaseOp、用 `torch.fx` 抽图，于是新任务到达只调一个 `register_tasks()`——它把「框架内可落地」本身当成设计约束（对照需要新编译器的那类工作）。
- **反面：Gloo 作为 NCCL 的退路**：[[PipeMorph-NSDI26]] 在捕获 `NCCLTimeout` 后用 Gloo 重试，免去 checkpoint-restart——多后端并存是 PyTorch 分布式包少数直接产生可用性的能力。

这一层的含义与前四层相反：**实现被换掉不要紧，语义被换掉会连带打断上层系统**。[[Checkmate-NSDI26]] 同时印证了这一点：它依赖 NCCL 的发送顺序，于是任何在线重排集合通信内部结构的调度器（[[FAST-NSDI26]]、[[HeteCCL-NSDI26]]）都是它的隐式破坏者。

---

## 三、判据与边界

1. **「PyTorch 慢」要区分是接口慢还是实现慢**。[[Flashlight-MLSys26]] 的 `block_mask` 反例说明同一份代码在不同变体上可以赢也可以输，且赢的原因是**省掉建 mask**而不是算得更快——这部分还能靠缓存摊薄。同理在 [[MultiAgent-PyTorch-Tuning-MLSys26]] 里 `torch.compile` 的 1.64× 是端到端基线，而 [[FlashAttention-4-MLSys26]] 显示的 1.3×（对 cuDNN 9.13）、2.7×（对 Triton）是单算子峰值，两者不能互相折算。
2. **PyTorch 自己的生态也是评测对象**。[[FlashInfer-Bench-MLSys26]] 的结论对本页最有杀伤力：三类算子上超过一半的 workload 达不到 SOTA 的一半性能，RMSNorm 因为访存受限、带宽打满就到位反而接近人类水平，而 GEMM（CUDA）表现好是因为智能体学会了**调库**。也就是说「用 PyTorch 写算子」的收益上限常常由现有库决定。
3. **Triton 在 PyTorch 生态里的位置被两篇交叉验证**。[[FlashInfer-Bench-MLSys26]] 说 Triton 的正确率与速度都显著高于生成式 CUDA（`gemm_n4096_k4096` 上 Triton 版比 CUDA 版快 **4.5×**，0.11 ms 对 0.5 ms），但 CUDA 暴露更细的硬件控制、天花板更高；[[Flashlight-MLSys26]] 则直接把 Inductor 的后端换成更简单的 Triton kernel 拿到 1.48×。两条证据合起来说明：**Triton 的编译器质量已经超过 PyTorch 的手工生成路径**。
4. **端侧的可行性依赖选择性构建**。[[ExecuTorch-MLSys26]] 的 MCU 数字（FP32 从 1322 KiB 压到 253 KiB、int8 从 1248 KiB 压到 203 KiB）是剪枝后的结果；不剪枝时这个运行时并不小，而「哪些算子必须编进去」由模型决定、无法通用化。
5. **优化器库的收益有明确分母**。[[PyLO-MLSys26]] 的 39.36 → 205.59 samples/s 是本论文自己实现的朴素 PyTorch 版本，不是 Adam；对 JAX 原始实现，两者都能跑的规模上只差约 2×，而 1B 参数那一点证明的是「JAX 版 OOM、PyLO 能跑」，不是吞吐领先。
6. **剖析开销随平台与规模非线性变化**。[[XPROF-MLSys26]] 在 TPU 上主机 CPU 开销始终低于 0.3%，在 H100 上约 2.3%——原因是 GPU profiler 需要给二进制插桩并监听 ACTIVITY、CONCURRENT_KERNEL、MEMCPY 等回调。跨平台比较剖析开销因此没有意义。
7. **「接口赢、实现输」在分布式层变成了「语义不能动」**。前四层的结论是可以拿 PyTorch 的接口、换掉实现；这一层的结论反过来——DDP bucket 顺序与 `functional optimizer` 的独立性被 [[Checkmate-NSDI26]] 当协议用之后，改这些「实现细节」就等于改上层系统的正确性。这让 PyTorch 在分布式侧的演进比编译器侧更受束缚，而目前没有任何一篇讨论过这个约束的代价。

**显式冲突：谁该为「慢」负责**。[[Flashlight-MLSys26]] 与 [[MultiAgent-PyTorch-Tuning-MLSys26]] 都把 PyTorch 当被优化的对象，但一个改编译器 pass、一个改搜索流程；[[PyLO-MLSys26]] 认为问题只是接口缺失（照抄 `torch.optim` 契约即可）；[[ExecuTorch-MLSys26]] 认为问题在图表示层级（必须先导出成 Edge Dialect）。四者对同一症状给出四种归因，**而这四种归因从未在同一次实验里被对照过**——这是本页最大的空白。

---

## 四、关联

- [[ML-Compilers-and-Kernels]]：[[Flashlight-MLSys26]] 是 TorchInductor 融合边界的直接批判，[[FlashInfer-Bench-MLSys26]] 是该页「内核生成闭环」的评测契约。
- [[On-Device-Inference]]：[[ExecuTorch-MLSys26]] 是 PyTorch 的端侧落地，两级 IR + delegate 决定了这个生态能覆盖哪些硬件。
- [[Triton]]：[[Flashlight-MLSys26]] 的产物是 Triton kernel，[[FlashInfer-Bench-MLSys26]] 的比较对象是 Triton 与 CUDA，三者构成「PyTorch → Triton → 硬件」的链路。
- [[Megatron-LM]] 与 [[DeepSpeed]]：[[PyLO-MLSys26]] 的 reduce-scatter 分布式优化器步与这两个训练框架的分片语义同源。
- [[TPU]]：[[XPROF-MLSys26]] 与 [[CatWild-MLSys26]] 都建在 XLA 与 XProf 上，是 PyTorch/XLA 路径的对侧。
- [[LLM-Agentic-Optimization]]：[[MultiAgent-PyTorch-Tuning-MLSys26]] 把「改 PyTorch 推理」变成智能体的搜索空间。
- [[vLLM]] 与 [[SGLang]]：[[FlashInfer-Bench-MLSys26]] 的 workload 直接从 SGLang 的真实 serving 中采集，[[PyLO-MLSys26]] 的 `state_dict` 兼容性决定了它能否嵌进这类引擎。
- [[MLSys-2026]]：本页证据的出处索引。
- **NSDI 2026 相关论文**：[[Checkmate-NSDI26]]（DDP bucket + functional optimizer + AVX-512 memcpy 8×）、[[FAST-NSDI26]]（`all_to_all_single` 接口兼容）、[[MuxTune-NSDI26]]（hook + `torch.fx` + CUTLASS grouped kernel）、[[MoEvement-NSDI26]]（`no_grad` + pinned host buffer + 专用 CUDA stream）、[[PipeMorph-NSDI26]]（Gloo 作为 NCCL 超时退路）。
