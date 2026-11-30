---
type: paper
title: ProfInfer：基于 eBPF 的细粒度 LLM 推理剖析器
full_title: "ProfInfer: An eBPF-Based Fine-Grained LLM Inference Profiler"
venue: MLSys
year: 2026
source_pdf: "[[6ea9ab1baa0efb9e19094440c317e21b.pdf]]"
source_md: "[[6ea9ab1baa0efb9e19094440c317e21b.md]]"
tags: [profiling, ebpf, llm-inference, mobile-systems, hardware-counters, observability]
updated: 2026-11-30
---

# ProfInfer：基于 eBPF 的细粒度 LLM 推理剖析器

> **原题**：ProfInfer: An eBPF-Based Fine-Grained LLM Inference Profiler

## 核心问题与洞察

通用 ML 引擎（ONNX Runtime、TensorRT）自带 profiler，能报告算子耗时、内存分配与线程行为；而 LLM 推理引擎几乎不给算子级可见性，开发者连"这个负载是访存受限还是计算受限"都答不出来（§1）。现有工具三条路都不合用：引擎内置剖析需要重编译或运行时开关、只暴露吞吐与 token rate 这类聚合指标；硬件剖析器依赖底层硬件支持且开销不可忽略；已有的 eBPF 追踪工作（eInfer 的分布式调用图、eGPU 把 eBPF 扩到 GPU）与 LLM 执行语义脱钩——很少把低层硬件计数器与高层算子语义对齐，也没有针对移动/端侧更苛刻的开销约束做适配（§1、§6）。

作者的关键观察是：**语义不需要被插桩产出，它本来就在运行时函数的参数里**。llama.cpp 用 GGUF 存模型，格式只留权重、丢掉任何结构信息（§4.1）；计算图在初始化阶段才按后端切出来。因此算子类型、张量维度、源张量地址、MoE 的 k 个专家 ID 这些信息，全部以 C struct 形式流经少数几个分发函数：`llama_decode`、`ggml_backend_graph_compute_async`、各后端的算子分发函数、`ggml_compute_forward_mul_mat_id`。在这些函数边界挂 uprobe/uretprobe，解析参数就能重建 DAG 与逐算子计时，既不改源码也不重编译（§3.3）。

问题因此被重新定义为**采集一次、消费三次**：一份 trace 支撑拓扑视图（ProfDAG）、时间线视图（ProfTime）与统计视图（ProfStat），把开销从"额外跑一遍 forward"换成"每次算子调用多几条 perf 事件"。对照数据很直接：llama.cpp 自带的 `ggml_graph_dump_dot` 让一次 forward 长 13%，ONNX Runtime 的 profiler 约 8%（§5.1）。

## 核心设计

### 1. 四个粒度的探针（§3.3，表 2）

- **token 级**：`llama_decode` 的 uprobe 与 uretprobe 时间差给出 prefill 的 TTFT 与每次 decode 的 TPOT。
- **graph 级**：`ggml_backend_graph_compute_async` 给出每张子图的执行时间。llama.cpp 按后端切图（例如把若干 transformer 层卸载到 GPU，就产生两张以上图），探针还从参数里取出 16 位后端标识 `guid`。
- **operator 级**：挂在各后端"判断算子类型并调用底层实现"的函数上，解析第二个参数 `ggml_tensor`，得到算子名（如 `ffn_out-0`）、类型（如 `GGML_OP_MUL_MAT`）、源/目标张量指针与维度。当前支持 CPU、OpenCL 与作者自研的 Rockchip NPU 后端。
- **调度级**：`sched_switch` 与 `sched_wakeup` 两个 tracepoint 读线程状态（running/runnable/idle），并加过滤只保留推理线程，否则事件量会压垮开销。

### 2. PMC 绑定到算子与线程（§3.4）

用户态用 `perf_event_open` 为每个线程开 fd，在 `ggml_compute_forward` 的 uprobe/uretprobe 之间读计数器差值。论文给的范例是 `l3d_cache_refill`：差值乘以 64 B 即该线程为该算子从 DRAM 取回的数据量，跨线程求和得到算子级总 DRAM 流量。表 3 把 PMC 分成访存、计算效率与磁盘 I/O 效率三组。

### 3. MoE 专家激活追踪（§3.5）

MoE 的 FFN 每次迭代激活哪几个专家由 gating（softmax 或 sigmoid 后接 top-k）决定，结果是一个长度 k 的专家 ID 张量。ProfInfer 在 `ggml_compute_forward_mul_mat_id` 上挂探针，对第三个源张量做两级指针解引用读出 k 个 ID。这条信息的价值在端侧尤其大：手机 DRAM 装不下全部专家，被激活但不在内存里的专家要从存储取，算子耗时随之上升。

### 4. 三种视图（§4）

- **ProfDAG**：按线程分组原始 buffer，只保留目标 decode iteration 的算子事件，按时间戳两两配对算端到端耗时、按线程求 PMC 差值之和，再迭代查询每个节点的源节点地址补边。出现过但未加入图的源节点是常量权重张量，不参与计算。最终用 networkx 画图。
- **ProfTime**：转成 Chrome Trace Event Format 交给 Perfetto。线程状态由 sched 事件推出：被换出且 prev_state 为 0 视为抢占后 idle，被唤醒或 prev_state 为 1 视为 runnable，换入即 running，事件名附带 CPU ID。
- **ProfStat**：三个维度——跨 token（prompt 长度与生成长度变化如何影响 prefill 与每次迭代）、按算子类型（同类型算子的性能仍取决于张量维度）、跨专家（MoE 的激活序列与专家复用）。

### 5. 在线降级与缓冲取舍（§3.1、§3.2）

内核侧 handler 把数据提交到 ring buffer 或 perf buffer：前者效率高但可能丢事件，后者能看到丢失。用户态可写回 BPF map 控制探针开关——一旦检测到 decode 速度低于 QoS 要求（例如 5 tokens/s）就关掉部分追踪能力以换回速度。三个开关决定开销档位：`Str.`（解析算子结构与维度）、`PMC`（每个 handler 读计数器）、`P-buf.`（用 perf buffer 观测丢事件）。

## 关键证据

测试平台见原文表 4（该表为图片，故此处只引用正文提到的机型）：Orange Pi 5 Plus 用 libbpf（对应 OpenHarmony，默认无 Python）、Orange Pi 5 Pro 用 BCC、Orange Pi 5 Ultra 用于时间线与线程实验、Rubik Pi 带 Adreno GPU。

- **开销**：BCC 实现下 decode 速度下降 2.8%–4%，libbpf 实现最低 1.7%（部分功能尚不支持）；只做 token 与 graph 级追踪时降到 0.1%；prefill 阶段无影响；探针 handler 的平均 CPU 占用基本可忽略（§5.1，表 5）。对照对象是 llama.cpp `ggml_graph_dump_dot` 的 13% 与 ONNX Runtime profiler 的约 8%。
- **并行结构**：LLaMA3.2-1B-F16、4 线程、Orange Pi 5 Ultra 上，llama.cpp 算子串行执行，只有算子内并行、没有算子间并行；MatMul 占 TTFT 与 TPOT 的 97% 以上（§5.2.2，图 5）。
- **线程不均衡**：2 线程下激活函数基本由一个线程做完，另一线程在该算子约 80% 的运行期间空闲；MatMul 则几乎在两线程间均分（图 6）。
- **维度与耗时**：decode 阶段全部 MatMul 都是矩阵-向量乘；除 KQ 与 KQV 外，其余算子耗时与 `O(M×N×K×H)` 成正比。Qwen2.5-1.5B 截距略低因而同维度更快，作者归因于更小的 hidden dim（1536）（图 10）。
- **线程扩展与访存瓶颈**：加线程只在 2 线程以内带来明显加速；4 线程时超过 80% 的后端 cycle 处于 stall（图 11）。
- **库级优化**：在 4 个 Cortex-A76 上启用 BLIS，prefill 提速 2×，同时把内存访问量降 75%（由 `l3d_cache_refill` 与 `mem_access_wr` 读出）（§5.2.3）。
- **后端对比**：Rubik Pi 的 Adreno GPU 只在某段张量维度区间优于 CPU；LM Head 这种大矩阵上 GPU 性能骤降；Gemma2-2B 与 Qwen2.5-1.5B 的 LM Head 因 OpenCL kernel 大小限制无法卸载（图 12）。
- **MoE**：Qwen1.5-MoE-A2.7B（每层 60 个专家、每次激活 4 个）即使 4 bit 量化仍占 8.9 GB，超出 Orange Pi 5 Ultra 主存，只能靠 mmap 运行；算子耗时大致与本次 4 个激活专家距上次激活的"平均距离"成正比，结合 major page fault 与访存数据，作者判定瓶颈在磁盘 I/O 而非内存带宽（图 13）。
- **KV cache**：生成 450 个 token 的过程中，单次迭代耗时随上下文增长而上升，KQ 与 KQV 贡献最大且呈阶跃式增长（图 9）。

## 隐含假设与批判性分析

1. **"免重编译"的代价被转成了"与 GGML 内部实现强耦合"。** 探针依赖具体函数名与 `ggml_tensor` 的字段布局（遍历结构体取 name/type/dim、对 `mul_mat_id` 第三参数做两级解引用）。引擎一次重构或字段重排就会让解析失效，而论文没有讨论版本适配成本。摘要里"applicable to similar runtime architectures"也停在推断层面：只实现了 llama.cpp 一个引擎，后端只覆盖 CPU、OpenCL 与自研 Rockchip NPU，CUDA/Metal 与 vLLM 一类 serving 引擎都在范围之外。

2. **DRAM 流量是推断值，不是测量值。** "`l3d_cache_refill` 差值 × 64 B = 该算子从 DRAM 取回的数据量"隐含了三个假设：每次末级 cache 填充都对应一次 DRAM 访问、填充粒度恒为 64 B、跨线程求和不存在重复计数。硬件预取与多线程共享数据都会破坏这些假设，而论文没有用独立手段标定这条换算。因此 BLIS 那条"内存访问降 75%"应读作同口径下的相对量。

3. **所有结论都是单机、单模型、单次运行的点估计。** "MatMul 占 97% 以上"、"4 线程 80% stall"、"激活函数期间另一线程空闲约 80%"都没有重复次数、方差或与厂商计数器的交叉验证。对一篇主张"把这个工具做成日常诊断手段"的论文，缺这部分意味着读者无法判断哪些差异是结构性的、哪些是噪声。

4. **最醒目的 MoE 结论来自一个刻意越界的配置。** 模型比设备主存大、只能 mmap，那么"瓶颈是磁盘 I/O 而非内存带宽"几乎是设定的直接推论，而不是 MoE 在端侧的普遍性质。同样，"平均专家距离 ∝ 算子时间"只是在一次 450 token 运行上的相关性，没有做距离分桶或控制变量。

5. **在线降级把可观测性与被测对象的健康度绑在一起。** decode 速度跌破 5 tokens/s 就关探针，等于在系统最慢、最需要细粒度信息时主动丢掉细粒度信息；论文也没有说明被关掉的时段在 trace 里如何标记，后续分析如何避免把"采样缺失"误读成"该算子很快"。

6. **开销对比的对手偏弱。** 只与 ONNX Runtime（约 8%）和 `ggml_graph_dump_dot`（13%）比较，没有与它自己列为最近邻的 eBPF 工作（eInfer、eGPU）在相同负载上比较开销与保真度。对一个以"低开销 + 高保真"为核心主张的工具，缺同赛道基线是评测结构上的空缺。

## 关联脉络

- **[[eBPF]]**：ProfInfer 把 eBPF 从"函数计数/系统调用追踪"推进到"算子语义与硬件计数器对齐"，是这个概念页里少见的端侧 LLM 案例；它同时暴露了 eBPF 路线的一般代价——探针与被追踪程序的二进制布局绑定。
- **[[Memory-Observability]]**：`l3d_cache_refill`、`mem_access_wr`、stalled backend cycle 三类计数器被下沉到具体算子与线程，演示了"从整机指标到算子归因"的完整链路，也说明这条链路目前仍依赖手工换算单次填充字节数。
- **[[KV-Cache]]**：图 9 把 decode 耗时随上下文增长直接归因到 KQ 与 KQV，是 KV cache 膨胀在端侧 CPU 上的计时证据，可与服务端 paged attention 的容量视角互为参照。
- **[[MoE]]**：把专家激活序列、专家间距离与 mmap 缺页结合起来，给出"MoE 端侧瓶颈可能落在存储而非带宽"的观测，也顺带说明专家复用对缓存命中的重要性。
- **[[XPROF-MLSys26]]**：同批次工作追求全栈统一视图、可插拔扩展到数千芯片，剖析开销低于 1%；与 ProfInfer 构成"广 vs 深"的对照——一个要把主机与加速器指标收进同一平面，一个要在单机上把算子级因果讲透。
- **[[FlashInfer-Bench-MLSys26]]**：同批次工作用统一 Trace 模式闭环生成与评测 GPU 核；ProfInfer 输出的 ProfDAG 与时间线正是这类 trace 在端侧的天然来源，"可交换的负载表示"因此从服务端延伸到了移动端。
