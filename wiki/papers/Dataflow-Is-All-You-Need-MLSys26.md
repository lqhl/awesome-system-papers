---
type: paper
title: 数据流即一切：SambaNova RDU 上的解码优化
full_title: "Dataflow Is All You Need"
venue: MLSys
year: 2026
source_pdf: "[[33e75ff09dd601bbe69f351039152189.pdf]]"
source_md: "[[33e75ff09dd601bbe69f351039152189.md]]"
tags: [dataflow-architecture, decode, speculative-decoding, kernel-fusion, hardware-codesign, llm-serving]
updated: 2026-11-30
---

# 数据流即一切：SambaNova RDU 上的解码优化

> **原题**：Dataflow Is All You Need

## 核心问题与洞察

解码阶段的算术强度极低，TPOT 由 HBM 上读权重与 KV 缓存的速度决定，因此"是否打满带宽"就是唯一指标。论文给出的量化证据相当刺眼：8×H100 上跑到 300 tokens/s 的 Llama3.1-8B 只用到总 HBM 带宽（24 TB/s）的 **21%**；GPU 数量从 2 张扩到 8 张（4 倍）只换来 **1.42 倍**速度（§1，图 1a）。作者把原因追到三处：内核边界上的强制同步、计算与通信缺乏重叠（MoE 相关工作甚至报告约 **68%** 时间耗在未重叠的 AllToAll/AllGather 上），以及 CPU 侧调度开销。

这些开销会直接侵蚀投机解码的收益：用 8B draft 加速 70B target 时，GPU 每步有 **72%** 的时间花在 draft 模型上（图 1b）。既有应对手段各留伤口——megakernel 把算子融进一个核，但内核中段仍要访问 HBM，且多聚焦单卡、不强调 collective 重叠；基于 NVSHMEM 的重叠仍须经全局内存做 GPU 间通信，在带宽敏感的 decode 上等于二次收费；CUDA Graphs 依赖静态图，对 MoE 的动态专家路由失效。

核心洞察是：**这些开销不是某个内核写得不好，而是同步式执行模型的结构税**。数据流架构里，操作在其输入数据就绪时执行，计算、访存、通信因此**由构造重叠**；片间通信走 on-chip memory 点对点，绕开 HBM 与 RDMA 引擎；异步只靠轻量握手信号，延迟是纳秒级而不是内核栅栏的微秒级。于是问题从"怎么把 10 个内核调度得更紧"变成"能不能只剩 1 个内核"。

## 核心设计

### 1. 硬件底座：让"异步"成为默认语义（§3，图 3）

单个 SN40 socket 提供 638 TFLOPs 峰值 BF16、**520 MB** 片上 SRAM；每个 socket 接 64 GB HBM（峰值 1.6 TB/s）与 1.5 TB DDR（峰值超过 100 GB/s）。一个 socket 含 **1040 个 PCU 与 1040 个 PMU**：PCU 提供脉动与流式计算（配置为脉动阵列时做矩阵乘），PMU 各带 512 KB 程序管理片上内存，并内置张量变换与地址计算硬件以支撑算子融合；二者通过可编程的 RDN 交换数据包。AGCUs 是核心与本地 HBM/DDR、主机内存、远端 SN40 之间的桥，并实现轻量 P2P 协议直接在 socket 间流式传数据——AllReduce 等集合操作可以不经 HBM 完成；AGCUs 里的硬件图编排机制让内核启动不需要主机参与。

### 2. KernelLooping：把重复的内核调用折成外层循环（§4.1）

编译期优化，两阶段。**Pattern Matching** 用数据流分析找出可融合的连续调用序列，要求参数使用模式严格一致（例如前一个 decoder 的输出张量只能被后一个 decoder 用作输入，且输出/输入参数必须成对匹配才允许片上缓冲）。**Transformation** 则构造统一内核：拼接与重排输入、引入外层迭代子并在内核体内传播、按性能与容量决定中间缓冲落在 SRAM/HBM/DRAM。论文用链式矩阵乘（tile 大小 T）示范：引入片上 `buf0` 承接链式中间结果并双缓冲，把对 `z` 的写移到最外层每次迭代末尾，权重作为独立参数打包后用 `n` 迭代。

收益来自两点：消除同一内核重复调用之间的同步，以及跨内核调用的计算-通信重叠。Figure 4 的对照很直白——H100 上一个 decoder 层被切成 **K1–K10 共 10 个内核**，32 层就是 320 次调用；SN40-16 上整个层是一个内核，加上 KernelLooping 后**每个输出 token 只需 4 次内核调用**。作者同时给出与 megakernel 的机理对比：后者用全局内存做计数器式依赖追踪，同步开销超过 **200 µs**，在亚毫秒推理里占到延迟预算 **20% 以上**且随设备数增长；SN40 用硬件握手把它压到纳秒级并完全流水化。

### 3. BatchStreaming：拆掉层边界的批同步（§4.2）

KernelLooping 去掉内核调用，但批处理仍在每个 decoder 末尾制造人为屏障——整批样本都要跑完上一层，下一层才能开始，于是流水线预热的代价被付了 L 次；draft 模型每层只有几微秒，这个损失占比极高。BatchStreaming 在 decoder 层之间插入非阻塞通道：逻辑上的 `LoopBuffer` 由多个 PMU 拼成更大的虚拟暂存，按逻辑偏移接收"某样本刚跑完某 decoder"的写，并在下一个 decoder 能接收输入时异步读，同时强制 read-after-write 依赖。全部执行由数据可用性驱动，**没有跨 decoder 的全局同步**，因此某样本的结果一出来，下一层就能开工，稳态下每个流水级都不空转。

### 4. ScheduleOffloading：把投机解码的调度交给硬件（§4.3）

编译器把模型翻译成一组内核（融合后的子图）与一套调度（内核调用顺序），并组装成单个 Processor Execution Format（PEF）文件；调度是后续优化的对象。

PEF 里编译好的 decode schedule 一次只生成一个 token，多 token 就需要每步回到主机，而主机介入恰好抵消了数据流的优势。SN40 运行时支持**动态拼接执行 schedule**：解析 schedule、串接各内核 bitfile 装载、校验相邻 schedule 的输出/输入类型与尺寸并改写地址，从而在硬件编排下连跑 M 个 token。展开因子 M 按投机窗口 k 与 I/O 特征启发式确定，实践中以 k 为上界；部署经验显示收益在 M 约 20 时饱和，PEF schedule 内存只有几 MB。这也是它相对 CUDA Graphs 的差异点：后者难以兼容 MoE 动态路由与运行时才知的展开决策。

## 关键证据

平台对照是 SN40-16（16 颗 SN40）与 DGX H100；GPU 侧数字用 TensorRT-LLM 的基准脚本测得稳态吞吐，SN40 侧用 10 条输出长度从不足 100 到超过 1000 token 的提示取平均。

- **KernelLooping 单独**：跨多种架构、参数量、batch 与序列长度，几何平均 **1.6×**；Qwen2.5-72B 这类大模型在大 batch 下仍接近 **2×**（图 10）。HBM 带宽轨迹显示 baseline 周期性掉带宽，开启后能持续高位（图 11）。
- **BatchStreaming 单独**：Llama 1B/3B/8B，batch 2/4/8/16；batch=1 无效故不计；收益随 2→4→8 递增，batch=16 时 1B/3B 反而略降（预热成本已被 8 收干）；计算访存比越高收益越明显，因此 8B 的增益小于 1B/3B（§5.3）。
- **ScheduleOffloading 单独**：生成 9 个 token 的场景下显著提速；模型越小收益越大（主机开销占比更高），batch 越大收益越小（绝对延迟更长）。
- **整体对 roofline**：跨多种开源模型（小/大、dense/MoE/交替稠密稀疏、GQA/MLA/交替稀疏与全注意力）达到理论峰值 roofline 的 **75% 以上**；投机解码相对单模型基线超过 **6×**。
- **对 DGX H100**：SN40-16 在 Llama 3.1 70B 投机解码上比 DGX H100 快 **1.7×**（两者聚合 HBM 带宽相当），在 70B 上取得比 H100 高 **60–80%** 的加速；405B 因显存限制无法在 DGX H100 上运行；SN40-16 在各 batch 下达到自身理论 roofline 的 **45–78%**，且模型从 70B 到 405B 效率提升（图 14）。
- **投机解码的收益结构**：draft/target 尺寸比越大收益越大（同一 draft 加速 405B 优于 70B；用 1B draft 配 70B target 优于 8B draft）；batch 增大或序列变长都会压缩收益，因为 target 的一次性权重加载被更多样本摊薄，而 draft 的 KV 缓存开销占比反而上升。
- **失效区间**：batch 增大时超出 roofline 估计的"SN40-Excess"占比上升（计算受限与 I/O 开销）；序列从 4K 增到 32K 时 draft 模型因 KV 缓存膨胀而延迟急升，投机解码相对收益被压缩；k 从 5 增到 9 会减少 target 调用占比但抬高 draft 侧浪费（表 4、图 15）。
- **部署**：全部技术已上线 SambaNova Cloud；KernelLooping 与 BatchStreaming 的编译开销可忽略，TP 下各设备图相同，循环化后只剩一份 decoder 图、单设备编译一次，编译时间与内存不随层数增长。

## 隐含假设与批判性分析

1. **主结论不可移植，论文的普适表述强于其证据。** "Dataflow Is All You Need"的支撑全部来自一颗商用 RDU：520 MB 片上 SRAM、1040 个 PMU、AGCUs 的 P2P 与硬件图编排。论文对 GPU 的可操作结论只剩下"你需要异步语义"，而这条已被 megakernel 与 CUDA Graph 部分实现。读者能带走的其实是一个**架构论证**（同步税的量级），不是一个可复用的系统技术。

2. **GPU 侧数字是推算而非实测，1.7× 的比较口径因此不对称。** §5.5 明说 DGX H100 的性能估计来自 standalone draft/target 基准，再套到**在 SN40 上采集的投机解码 trace** 上，且"未捕获投机解码开销与长序列对 target 的影响"，作者自评"对 DGX H100 乐观"。这意味着 1.7× 是在给对手加分的前提下得到的，可信度方向上是安全的；但反过来也说明 SN40 的对应数字并非在同等 trace 与同等调优下测得，双向都不闭合。

3. **三项优化的收益都是相对"自家未开优化"的基线。** KernelLooping 的 1.6× geomean、BatchStreaming 与 ScheduleOffloading 的曲线，全部以"SN40 不开该优化"为分母（图 10、12、13）。这在归因上正确，但无法回答用户真正关心的问题：与一台调优良好的 H100 比，跳过这三项中的某一项会损失多少？缺少交叉消融，读者无法判断哪一项是必需、哪一项只是锦上添花。

4. **收益随 batch 与模型尺寸单调退化，而生产负载恰好向大 batch 走。** BatchStreaming 在 batch=16 时对 1B/3B 已回落，ScheduleOffloading 在大 batch 收益变小，投机解码的整体系数也随 batch 与序列长度下降（表 4）。论文给出的解释合理（预热成本被摊薄、draft 的 KV 缓存占比上升），但这些正是服务端为提升吞吐必然进入的区间——最亮眼的数字集中在"小模型、小 batch"这一交互式场景。

5. **接受率只以定性方式呈现，尾部行为无从判断。** Table 1 是图像，正文没有给出具体接受率数值，只说明 HumanEval 优于 AlpacaEval、k 增大时接受率按 benchmark 与 draft 模型不同幅度下降，并承认"更大的 k 可能带来更高但更不稳定的性能"。对按 SLO 计费的服务，用户可感知的方差与均值同等重要，而论文的性能模型（式 3 的 roofline）只含 AR 与 k 的期望，没有给出分布。

6. **迁移成本被一句话带过。** §6 提到 KernelLooping 要求 checkpoint 重新格式化——跨 decoder 层的权重需打包成更高维张量，靠读取编译器生成的元数据来自动重组。这实际上引入了一种新的权重布局约定，但论文没有评估它对已有 checkpoint 生态、量化格式、增量更新与多模型共存的成本，也没有给出重组所需的时间或空间。对已经从 GPU 迁移到自家 RDU 的用户，这可能是比 kernel 融合更硬的门槛。

## 关联脉络

- **[[ML-Compilers-and-Kernels]]**：本文是"编译器 pass 直接改写执行结构"的极端形态——Pattern Matching + Transformation 把整个 decoder 折成一层循环，收益不在指令级而在**同步级**。它给这一概念页补上了"融合的上限由通信与同步模型决定"的证据。
- **[[Kernel-Scheduling]]**：论文把内核边界定义为强制同步壁垒，并把调度权从主机下沉到 AGCU 的硬件图编排；ScheduleOffloading 本质是"把投机解码的迭代调度静态化并交给硬件"，与 GPU 侧以 CUDA Graph 压缩启动开销属于同一动机的两条路线。
- **[[Compute-IO-Overlap]]**：这是全文的中心命题——数据流下重叠不是优化而是默认行为，作者用"AllReduce 与 GEMM/Add 异步、数据经 PMU 直达"（图 5）来对比 GPU 必须经 HBM 中转而产生的额外流量。
- **[[Speculative-Execution]]**：这里揭示了一个被忽视的耦合：投机解码的收益上限取决于 draft 模型在小 batch、短序列下的解码效率，而这恰好是 GPU 最不擅长的区间（8B draft 占用 72% 每步时间）。把 draft 侧的固定开销压下去，比提升 target 吞吐更能释放投机解码的价值。
- **[[DAS-MLSys26]]**：同批次工作用历史 rollout 构建自适应 drafter 并按长度分配投机预算，使 rollout 时间最多降 50%；两篇都把投机解码当成**调度问题**而非模型问题，只是一个在软件层分配预算，一个在硬件层消除调度往返。
- **[[LAPS-MLSys26]]**：同批次工作用双队列按 prompt 长度解耦，并加批量等待窗口与 CUDA Graph 聚类，把预填延迟降 30%；它代表 GPU 侧用图捕获压缩启动开销的思路，而本文正是指出这条路在 MoE 动态路由与运行时展开决策上会失效。
