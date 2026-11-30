---
type: paper
title: DynaFlow：可编程算子调度的设备内并行框架
full_title: "DynaFlow: Transparent and Flexible Intra-Device Parallelism via Programmable Operator Scheduling"
venue: MLSys
year: 2026
source_pdf: "[[f7177163c833dff4b38fc8d2872f1ec6.pdf]]"
source_md: "[[f7177163c833dff4b38fc8d2872f1ec6.md]]"
tags: [intra-device-parallelism, operator-scheduling, torch-compile, cuda-graph, compute-communication-overlap, llm-serving]
updated: 2026-11-30
---

# DynaFlow：可编程算子调度的设备内并行框架

> **原题**：DynaFlow: Transparent and Flexible Intra-Device Parallelism via Programmable Operator Scheduling

## 核心问题与洞察

现代模型的算子资源需求高度分化：GEMM 吃算力、decode attention 与归一化吃带宽、all-reduce/all-to-all 吃网络。顺序执行时任一时刻总有资源闲置，图 3 的测量给出量化上限——服务 Llama-3-8B（2 卡 TP）与 DeepSeek-V2-Lite（2 卡 EP）、batch 512、序列 1024 时，**网络通信停顿可让出最多 15% 的性能**（§2）。设备内并行（overlapping、fusion、splitting 三类，图 1）正是消除这些停顿的手段。

但作者指出真正的障碍不是缺策略，而是**编程模型错配**：vLLM、SGLang 这类系统建立在「顺序编程模型 + 顺序执行序」之上，而设备内并行要求打破这个顺序，于是集成只能靠侵入式改造。成本是可量化的——在 SGLang 里实现 dual-batch overlap（DBO）花了**两个多月、约 1.3K 行专用代码，且只针对一个模型**（§1）。更糟的是没有一种策略是普适最优（图 2）：

- **负载敏感**：splitting 在大 batch（如 prefill）上有效，在小 batch 上因权重需多读一遍而变差。
- **硬件敏感**：A100 上「部分重叠」（all-reduce + RMSNorm）优于「全重叠」（连 GEMM 一起重叠），因为 SM 争用；H100 上反过来——full overlap 更快，可以靠 multimem 指令把归约卸载出去、把 SM 空出来。

**关键洞察**：把**算子的执行**从**模型的实现**里解耦。框架与模型代码维持原来的顺序、命令式写法，但在逻辑模型与物理实现之间插入一层**动态、可编程的执行基底**，由它来编排执行序（§2.2）。这一步把「每个模型各写一套侵入式改造」变成「写一个调度策略」，同时也把「策略依赖执行上下文」这个事实变成接口里的一个普通条件分支。

代价是要同时满足两个相反的要求：前端要足够有表达力（自定义调度粒度与执行序），后端要足够便宜（透明管理由此产生的控制/数据流，且不破坏 CUDA Graphs 这类静态优化）。论文的设计基本就是围绕这个张力展开的。

## 核心设计

### 1. 实现形态：一个 torch.compile 后端（§4）

整个系统是 4.1K 行 Python，做成 `torch.compile` 后端，靠拦截模型 `forward` 调用接入任意 PyTorch 系统，兼容 PyTorch 2.6+。图来自 TorchDynamo 从 Python 字节码抽出的算子级图——选它是因为 vLLM、SGLang 已支持这一接口，兼容面最广。这里有个隐含的收敛：**接入成本被压到了「框架本来就支持 torch.compile」这一前提上**，不支持的系统要先补 torch.compile 支持。

### 2. 前端：图切分 + 可编程调度（§3.2，图 5、图 6、图 7）

- **切分粒度**取在**逻辑粗粒度算子**（一个 RMSNorm、一个 Attention）而非其内部的 `sqrt`/`div`/`dot`。作者的观察是：重叠的目标本来就是逻辑块，切太细带来的调度开销大于收益，而且会妨碍 kernel 融合。因此 API 直接对准两种常见形态：`SplitModule` 按 `nn.Module` 边界切、`SplitFunc` 按特定函数调用（如 `F.scaled_dot_product_attention`）切，对不上这两种的用 `dynaflow.mark` 上下文管理器包住任意代码段。
- **调度抽象**：继承 `OpSchedulerBase` 并覆写 `schedule`。核心原语只有三个——`split([bs1, …, bsn])` 建立 n 个逻辑 micro-batch、`get_ready_ops(i)` 向后端查询第 i 个 micro-batch 中控制依赖已满足的子图、`execute(operators, replace_func=…)` 派发一个或多个就绪算子。这套 API 的组合能力体现在：`execute(op0i); execute(op1i)` 是微批执行，`execute((op0i, op1i))` 把两个 micro-batch 合回单批，`execute((op0i, op1j), kernel)` 用自定义 kernel 替换执行实现融合。作者刻意避开了两个极端——直接把子图可执行体全暴露给用户（要用户自己管数据流），以及声明式的图改写规则（不够灵活、难适应运行时上下文）。
- **两个例子**（图 7）：DBO 用约 20 行 Python 实现——attention 保持整批，MoE 切成两个 micro-batch 让通信与计算重叠，运行时先检查 batch size 再决定是否启用；TokenWeave 式策略则用 `replace_func` 把 AllReduce + RMSNorm 换成一个融合 kernel，再与下一个计算算子重叠。

### 3. 后端：零拷贝数据流与静态优化兼容（§3.3，算法 1）

**数据流与内存管理**分两阶段。静态分析阶段遍历计算图，为每个张量预计算两项元数据：引用计数（生命周期管理）与 `prealloc` 标记（该张量是否是后续 merge 操作的输入）。运行时 `RuntimeExecute` 递减输入引用计数做垃圾回收；对带 `prealloc` 标记的输出，**预分配一块连续 buffer，并注册运行时 hook 把算子输出直接写进这块 buffer 的正确切片**，从而把 micro-batch 之间的 re-sharding 变成零拷贝——避免 `torch.cat` 这类朴素实现把并行的收益全吃掉。

**静态优化兼容**：TorchInductor 与 CUDA Graphs 都要求静态图，与动态非顺序调度天然冲突。做法是把它们**下沉到子图级**——每个子图编译一次得到可跨 micro-batch 复用的 callable；CUDA graph 则为「每个 micro-batch × 每个子图」分别捕获，以避免并发执行时的数据碰撞、保持各 micro-batch 独立的数据流。捕获数量变多会推高显存，于是**所有子图、所有 batch size 复用同一个 CUDA graph pool**。

### 4. 执行引擎：异步回调（§4）

后端是异步、回调驱动的：前端调 `execute` 就把派发请求入队，引擎消费请求、更新依赖状态、算出哪些子图的前置条件已满足，再把就绪列表回灌给前端，由 `get_ready_ops` 取走。控制流的复杂度被封在引擎内部，用户的调度逻辑不必自己维护依赖。

## 关键证据

测试床为 DGX B200（8×B200，NVLink）与 H100 系统（4×H100，NVLink），后者用于 xDiT、FastVideo、HuggingFace Transformers、Flux、Comet 相关实验（§5.1）。

1. **接入成本（表 1、§5.2.1）**：vLLM 侧只需在 `GPUModelRunner` 里加 **75 行**处理 micro-batch 的 attention 元数据；MoE 模型额外注解平均 **8 行/模型**；其他系统所需改动多为补 torch.compile 支持，普遍**少于 100 行**。SGLang 因后端设计与对 torch.compile 的部分支持（v0.5.3.post3）而稍复杂。
2. **策略表达力（表 2）**：6 种设备内并行策略平均只需 **11 行**切分规则 + **31 行**动态调度逻辑。
3. **NanoFlow（图 9）**：在 vLLM 上对 Llama-3-8B / Llama-3-70B / Qwen-2.5-72B 分别取得最高 **1.17× / 1.29× / 1.29×** 吞吐提升；SGLang 上对应 1.17× / 1.17× / 1.19×。作者解释卡数越多，被重叠的通信与 straggler 在端到端时间中占比越高，加速越明显。
4. **动态性的必要性（图 9）**：SGLang 上的朴素实现（对每个输入都切批）在轻负载下吞吐跌到 **0.56× 与 0.35×**。这是全篇最有说服力的一条反证——同样的策略、同样的框架，只因为缺少运行时判断就从 1.19× 变成 0.35×。
5. **DBO（图 10）**：在 2 卡 EP 的 DeepSeek-V2-Lite 上，DynaFlow 版 DBO 最高 **1.14×**，并且在部分负载上比 vLLM 手写 DBO 高 **1.1×**；在计算更密集的 Splitwise 数据集上达到 **1.16×**。相对地，vLLM 原生实现使用静态的低 batch 阈值、不考虑上下文长度，在 ShareGPT、LMSYS-Chat 这类轻负载上会出现性能退化。
6. **通信重叠与融合（图 11、图 12）**：给 HuggingFace Transformers / Megatron-LM / xDiT / FastVideo 做朴素切批重叠，多数情况最高 **1.15×**；TokenWeave 在 vLLM 上 **1.21×**、HF 上 **1.22×**，且靠 Python 前端按 batch size 选融合 kernel 的 CTA 数，比原框架再高 **12%**；Comet 的 EP 融合 kernel 接入 Megatron-LM 后在 Qwen2-MoE 上 **1.25×**、Mixtral 上 **1.27×**，与 Comet 团队自己维护的 fork（关闭其他正交优化时）持平。
7. **负结果（§5.3.5）**：把 Triton-distributed 的融合 GEMM+AllReduce kernel 接进 vLLM，性能**下降最多 20%**——profile 显示瓶颈在融合 kernel 本身，其延迟比分开的 GEMM 与 AllReduce 高 **1.6×**。作者把这条当作「框架能快速证伪一个优化」的价值证据。
8. **开销与消融（§5.4、§5.5，图 13、图 14）**：Llama-3-8B、CUDA graph 最大捕获 batch 512 下，静态分析 0.2 s、CUDA graph 捕获 4.3 s（vLLM 2.4 s）、graph 显存 1.80 GiB（vLLM 0.98 GiB），相对 vLLM 同配置 24 s 的初始化与总显存占比不到 0.5%，可以接受。消融（2×B200、ShareGPT、vLLM + CUDA graph 为 1.00×）：全开 **1.14×**；关掉 CUDA graph 掉到 **0.96×**；关掉零拷贝预分配 **1.10×**；把动态调度换成静态切批阈值则回到 **1.00×**。

## 隐含假设与批判性分析

1. **「最高 1.29×」的上限其实由重叠空间决定，而重叠空间在真实负载上更小。** 作者自己测出的通信停顿上限是 15%（§2），1.29× 已经接近把这个上限吃满；而 1.29× 出现在合成的 512-in/128-out 负载上（平均每迭代 8,985 token，因此有 **91.71%** 的迭代可以切批）。换成 ShareGPT（246-in/322-out，平均 2,991 token）只有 **46.21%** 的迭代可切，加速随之下降。所以「透明地拿到 1.29×」需要负载恰好落在高 token 数区间的假设，论文没有给出 ShareGPT 上的具体加速比数字。

2. **动态调度有 CPU 时间下限，而这恰好落在设备内并行最想改善的区间。** 图 8 的测量（Llama-3-8B、batch 1、隔离 CPU 时间）显示动态模式 **10.8 ms**，vLLM 静态执行 **4.4 ms**，顺序回退模式 4.7 ms。作者用「batch 1 和 128 两条 GPU 执行时间参考线」论证动态模式对较大 batch 仍可被 GPU 掩盖——但这等于承认：**在低 batch 交互式场景**（agentic、编码助手）里，DynaFlow 的调度 CPU 成本会暴露。而低 batch 又恰恰是 splitting 类优化无效、只有 fusion/overlap 有价值的区间，两个限制叠加。

3. **TorchDynamo 的图捕获能力是一条硬边界，且失效位置正好在最主流的训练路径上。** §5.3.3 明确记录：Megatron-LM 反向传播的重叠效果较差，原因是它有自定义的融合 TP 反向算子，**TorchDynamo 有限的 compiled autograd 支持捕获不到**。同理 SGLang 因只部分支持 torch.compile 而接入更麻烦。也就是说，「任何 PyTorch 系统都能接」的实际含义是「任何图能被 Dynamo 完整捕获的 PyTorch 系统」。

4. **显存与初始化开销被「不到总显存 0.5%」这个相对值掩盖了。** CUDA graph 显存从 0.98 GiB 涨到 1.80 GiB（约 1.8×），捕获时间从 2.4 s 涨到 4.3 s，原因是「每个 micro-batch × 每个子图」分别捕获。这个增长随子图数量与 micro-batch 形状数线性放大，而论文只报了单一配置（最大捕获 batch 512），并建议用 Medusa 之类手段再压。在对显存最敏感的长上下文、大模型部署里，1.8× 的 graph 显存不是可以一句「占比很小」带过的。

5. **它提供基底与接口，但不提供「该用哪种策略」的决策。** §2 用大量篇幅论证策略对上下文（模型、负载、A100 vs H100）高度敏感，然而 DynaFlow 把「运行时动态性」实现为一个由开发者手写的 Python 条件分支——`split()` 调不调、怎么切、`replace_func` 用不用，全在用户代码里。消融里「用静态切批阈值替代动态调度」掉回 1.00×，说明这个判断的价值极高，却也说明它被留给了人工。所谓「灵活地选择策略」目前是「允许你灵活地选择」，不是系统自动选择。

6. **负结果反过来削弱了「框架中性」的叙事。** Flux/Triton-distributed 的融合 kernel 接进来后性能下降 20%，根因是 kernel 自身的延迟比分开执行高 1.6×。这诚实地说明调度层无法弥补 kernel 质量，但也意味着本文报告的所有加速比都同时取决于外来的策略实现质量——1.14×/1.25× 这些数字里有多少归功于 DynaFlow 的调度、多少归功于被接入的 Comet/TokenWeave kernel，论文没有做「同一策略的朴素 Python 实现」这一对照。

## 关联脉络

- **对 [[Compute-IO-Overlap]] 的抽象化推进**：概念页里的重叠工作多以「为某类负载手写一条重叠路径」交付，DynaFlow 把重叠变成可编程基底上的一个调度策略，把「重叠什么、怎么重叠」从实现细节提升为可表达、可替换的对象。
- **与 [[CUDA-Graph]] 的相容性设计**：它是少数正面处理「动态调度 vs 静态图捕获」冲突的工作——不是放弃 CUDA Graphs，而是把它下沉到子图级、按 micro-batch 分别捕获并复用 graph pool，这条工程结论对任何做动态调度的系统都有参考价值。
- **对 [[Kernel-Scheduling]] 的边界延伸**：从「调度 kernel 到 SM」上移到「调度子图到 stream、并决定 micro-batch 形状」，与概念页里讨论的调度粒度问题同构——粒度太细则开销吃掉收益，太粗则暴露不出重叠机会，论文用「逻辑粗粒度算子」给出了自己的答案。
- **与 [[Event-Tensor-MLSys26]] 的直接对照**：同批次 [[Event-Tensor-MLSys26]] 用 Event Tensor 编码任务依赖、把调度编译进 megakernel，走的是编译期路线；DynaFlow 把调度留在运行时的 Python 前格里。前者换取更低的运行时开销，后者换取对负载的即时适应，两者在同一问题上给出了相反取舍。
- **与 [[Model-Parallelism]] 的关系**：本文所有重叠与切分都建立在 TP/EP/CP 已经划好通信边界的前提上，可以看作模型并行之上的第二层「时间维度」并行；它对 [[Disaggregated-Serving]] 之外的部署形态（单机内多流）做了补齐。
- **同批次旁证**：[[CatWild-MLSys26]] 也在利用「许多用户跑相同负载」这一事实来摊薄决策成本，DynaFlow 则在代码层面把同一套调度策略复用到 6 个系统上，两者都在降低「为每个系统重写一遍优化」的重复投入。
