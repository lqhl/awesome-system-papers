---
type: paper
title: BatchGen：以「序列协程」重构批量推理的执行模型
full_title: "BatchGen: An Architecture for Scalable and Efficient Batch Inference"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-xu-tairan.pdf]]"
source_md: "[[osdi26-xu-tairan.md]]"
tags: [batch-inference, moe, coroutine, scheduling, kv-cache-offloading, load-balancing]
updated: 2026-11-30
---

# BatchGen：以「序列协程」重构批量推理的执行模型

> **原题**：BatchGen: An Architecture for Scalable and Efficient Batch Inference

## 核心问题与洞察

批量推理（offline 推理流水线、合成数据生成、模型评测、test-time scaling、RL rollout）已成为最耗算力的 AI 计算形态之一，其目标是最小化**批次完成时间（BCT）**——从批次提交到最后一个序列完成（§2.1，图 1）。当批次规模从数十条（test-time scaling）延伸到上千条（RL rollout）乃至数百万条（离线推理）时，两个**只在运行时才显现**的需求浮现出来（§1，§2.2）：

**洞察 1：序列内失衡是稀疏化扩模型的必然结果。** MoE 模型（DeepSeek-R1 671B、Kimi-K2 1T、GPT-5、Gemini 3 Pro、Grok）有数百个专家，每个 token 只激活少数几个。即使全局批次达到百万 token，**分解到每个专家的批次仍然远小于打满 GPU 所需**。作者实测：即使输入批次序列数已足够大，SGLang 混合部署与 PD 分离部署**都仍有约 50% 的 GPU 处于闲置**（图 2b）。

**洞察 2：test-time scaling 放大了长尾，造成序列间失衡。** 在生产轨迹上，DeepSeek-R1 的 **P99 输出长度是 P95 的 3.78×，最长是 P95 的 9.2×**（图 2c）。decode 是串行的，少数超长序列直接决定 BCT；短序列所在的 GPU 早早空闲。生产负载上现有引擎（及分离式变体）**损失约 10%–70% 的可达性能**。

根因是执行模型的继承错误（§3）：SGLang、vLLM、TensorRT-LLM 都来自交互式服务的**延迟优先**设计，把每个序列的计算与 KV 状态**静态绑定到固定 GPU**，且**一次前向是原子的**——批次进入模型后要一起走完所有层，中间无法暂停。因此在层与层之间无法「先做 attention 攒够序列、再做 MoE 形成大专家批次」，也无法在长尾出现后重新分配。分离式系统（DistServe、Splitwise、Mooncake、MegaScale-Infer）只是把绑定的粒度从「序列」放宽到「阶段/模块」，放置依旧固定；吞吐导向系统（NanoFlow）改的是 kernel 效率而非调度。

**核心洞察**：调度粒度应该落在**序列**本身。神经网络在模块边界天然有 **yield 点**，而 per-sequence 状态（prefill 的 hidden state、decode 的 KV cache）是紧凑且可迁移的张量。于是把序列从「长期绑定设备的任务」改为**细粒度、事件驱动的协程**，可暂停、恢复、合并、切分、迁移。作者用 Apache（thread-per-connection）→ NGINX / SEDA（事件驱动）的演进类比这一转向（§3）。

## 核心设计

### 1. 序列协程抽象与四个原语（§4）

协程状态包含：唯一标识、待调度计算量（`max_in` / `max_out`）、KV cache、以及模块间传递的 hidden state（图 4a）。通过在 `torch.nn.Module` 上加**包装器**，在选定的模块边界自动插入调度点（图 4b），默认在退出模块时 yield。协程调度器在全局队列上取一个或多个 inactive 协程分发到可用计算单元：**多对一 = COMBINE，一对多 = PARTITION，一对一 = resume**（图 4c）。

- **YIELD**：类似 Python 的 `await`，挂起协程、检查点保存已产生的状态、释放 GPU。正确性关键在于「检查点后控制权可安全交回调度器」。
- **COMBINE**：合并多个已 yield 的序列成一个批次。作者刻意把 `resume` 语义并入 COMBINE（合并的目的就是成批计算，恢复是隐含的），从而省掉一个原语而不损失表达力。
- **PARTITION**：把单条长序列用张量并行摊到多张 GPU 上（也可对多条长尾用数据并行）。并行组可跨节点。
- **MIGRATE**：异步迁移状态（KV cache + 元数据）到另一设备，物理位置由调度器记账。

**yield 点如何选**（§4.3，图 6）是采用这套抽象的核心工程问题。作者给出 MoE 模型的三个可复用选项：(A) attention+MoE 作为一个协程单元、(B) 二者拆成两个单元、(C) 每个专家一个独立协程。三者是吞吐-显存的折中：A 中间态最少但限制专家级批大小；(B) 可动态放大专家批次而显存可控；(C) 并发最大但在百万协程规模下显存开销不可接受。最终采用**分层方案**：MoE 批处理用 B（在 MoE 层放大批次、在 attention 层控制显存），缓解长尾 decode 用 A（迁移轻量、可借已保存的检查点动态调整并行度）。此外协程回调允许用户注入 per-sequence 逻辑（如 KV cache 动态量化）而不改运行时。

### 2. 调度算法（§5.1，算法 1–2）

算法 1 是一次前向的结构：把 $S$（$|S|=B_{moe}$）按 $B_{attn}$ 切成 attention 子批，每个子批算完 attention 后异步检查点、yield；随后把所有子批 hidden state **COMBINE** 成 $B_{moe}$ 的批次跑 MoE，再 yield。$B_{attn}$ 与 $B_{moe}$ 来自一个**模块级 roofline 模型**：已知 GPU 常驻与主机常驻序列容量，就能选出显存约束内最大的可行模块批大小（§5.1）。

长尾治理分两层（算法 2）：**动态序列管理**用 COMBINE 持续回填（`ONREFILLNODE`：GPU 利用率下降时临时切到 prefill 模式拉新序列进来），**长尾加速与负载均衡**用 PARTITION（`ONLONGTAIL`：剩余活跃序列数低于阈值时先用 TP 打单条 straggler、多条则 DP）配合 MIGRATE 防偏斜。

### 3. 统一内存模型（§5.2，图 7）

三条原则：**主机内存作为唯一真源**（每节点保存共享模型参数与全部已调度序列的 KV cache，yield 时本地检查点、COMBINE 时本地恢复，**无需分布式同步**；参数流动单向——主机→GPU 预取，不做反向卸载）；**GPU 参数内存分两块**（常驻参数如 LayerNorm，以及可复用的参数/KV 暂存区，模块执行完即释放槽位）；**prefill 与 decode 分别调优**：prefill 阶段 attention 是 FlashAttention 的 $O(N)$ 峰值显存，于是每层 attention 后**异步卸载 KV 到主机并立即归还 GPU 缓冲**，任意时刻只留两层 KV，代价被 prefill 的计算量掩盖；decode 阶段 attention 每序列只有 $O(1)$，于是用**两页缓冲 + 按需惰性扩展**（每序列只预留 2 个 KV 页，随长度增长再分配）以最大化活跃序列数。

### 4. 动态序列管理（§5.3）

每解码完一个 KV 页（**64 token**）检查一次内存并四步走：**Sync**（等待异步 KV append 落盘到主机）→ **Eviction**（yield 已完成序列）→ **Extension**（接近页上限者扩容，否则 yield 到主机标记 suspended）→ **Refill**（从预填充/suspended 池 COMBINE 新序列，异步 KV 恢复与下一页前向重叠）。三个性质：批大小足够（显存不足时**优先 yield 进度最多的序列**，因其 KV 已大量落到主机且接近完成，从而最大化能推进的序列数）；refill 负载均衡（按 FIFO 选候选以保公平，空闲节点用 MIGRATE 拉 suspended 序列；MIGRATE 需短暂阻塞协程任务队列以避免与内存传输竞争并同步全局 inactive 计数）；单条 straggler 并行化（全局批大小低于阈值触发 PARTITION；KV 分布依赖注意力架构——MLA 的压缩潜变量 KV **复制**到各卡，MHA/GQA 按 head **切分**）。

### 5. 调度计划自动生成与协程开销（§5.4–§5.5）

手工调参不可行，于是用「单层代表性剖析 + DAG 关键路径搜索」：剖析 attention / MoE / 通信 kernel 在多个批大小下的表现并拟合 roofline 模型；把单层前向建成 DAG（节点是计算或数据传输，边是依赖，例如参数未载入不能执行模块、COMBINE 需等 KV 恢复完成）；关键路径用一次拓扑遍历的 DP 求出，复杂度 $O(V+E)$，单层 DAG 节点数不到 100，因此可以枚举 $(B_{attn}, B_{moe}, \text{缓冲大小})$ 取最短关键路径（§5.4）。

开销（表 2）：512 条 7168 维序列的 hidden state 检查点只有约 **7 MB**，在 HBM 带宽下 **<5 µs**，而该模块计算约 **3 ms**；KV 卸载异步发出并与 MoE 执行完全重叠；YIELD 的 CUDA event sync **<1 µs**、512 序列元数据更新 **<10 µs**；有卸载时 COMBINE 需从主机恢复，10K token 序列在 PCIe 5.0 上每层约 **0.2 ms**（只在 refill 时发生，被更大的批次摊薄）。MIGRATE 在 400 Gb/s（约 50 GB/s）IB 上迁移 2K token DeepSeek-R1 序列的 **144 MB** MLA KV 只需约 **2.9 ms**，而该序列 prefill 计算约 **112 ms**（BF16 MLA 989 TFLOP/s + FP8 MoE GEMM 1979 TFLOP/s 峰值），即**不到 3%**。PARTITION 需秒级，但每批通常只在接近完成时触发一次，而 BCT 超过 10 分钟；跨节点同步 5–10 ms 仅占 64 次 decode 迭代计算时间的 **0.1%–0.2%**。

### 6. 实现（§5.6，图 8）

**13K 行 C++**（主机侧 KV cache 系统、异步 host–device 拷贝引擎）+ **49K 行 Python**（协程调度器、PyTorch 前向骨架），自研适配自身 KV/IO 布局的 kernel 库（也复用 FlashAttention、Deep-GEMM、DeepEP）。控制面基于工业定制版 Ray。暴露 **OpenAI Batch Inference API 兼容**端点（master 按 model-parallel 组划分序列、结果保序返回），并支持阶段专属并行策略：**DP prefill + 卸载**（prefill 计算密集，参数/KV 传输完全隐藏）、**DP+EP decode**（DP attention + EP MoE）。冷启动用 **2 MB 大页**（TB 级池的初始化从分钟降到秒）+ [[ServerlessLLM]] 的内存映射检查点格式以适配 spot 实例寿命。容错上，MIGRATE 迁移 KV 或直接重算由性能模型估算取更快者（迁移数百 GB 可能不如重算）。

## 关键证据

测试床为 H20 与 H200 服务器，规模 **8 → 128 GPU**，节点内 NVLink + PCIe 5.0、**2 TB 主机内存**，节点间 **200 Gb/s RDMA InfiniBand**（§6）。模型覆盖 Mixtral-8×7B（47B）、Mixtral-8×22B（141B）、DeepSeek-R1（671B）、Kimi-K2（1T）。主基线是 SGLang v0.5.5.post3（作者做了吞吐导向的穷举调优 SGLang-Optimized：16 个 DP-attention rank、把 memory fraction 顶到 OOM 前、按需限制 CUDA graph 捕获）与 vLLM v0.11.2；卸载场景对比 [[DeepSpeed]]、FlexGen、MoE-Lightning；分离场景用 SGLang 的 PD 实现。

- **离线推理（§6.1，表 3，LongBench 6K 序列）**：16×H20 与 8×H200 上相对 SGLang-Optimized 加速 **1.25–1.66×**，且在算力更弱的 H20 上收益更大（H200 上 prefill 相对成本小，批次累积的收益被压缩）。8×H20（共 768 GB HBM）上，DeepSeek-R1 的 FP8 权重约 **642 GB**，基线只能在剩余容量里分 KV，批大小被压到 **8–16 条**，而 BatchGen 靠 KV 卸载把批大小推到 **1800+ 条**，加速 **1.31–1.85×**；Kimi-K2 超出 HBM，**唯一能跑完的系统是 BatchGen**。反直觉现象：卸载模式下 DeepSeek-R1 与 Kimi-K2 吞吐几乎相同——此时瓶颈从算力变成 PCIe 带宽，两模型 per-token KV 大小相近，因此可达批大小与吞吐收敛。相对 TensorRT-LLM（16×H20，8K-2K）仍优 **10%**，说明协程调度的收益与 kernel 优化**正交**。
- **test-time scaling（§6.2，表 4，RSA 递归自聚合，DeepSeek-R1，16×H20）**：30 分钟 SLO 下多处理 **1.25–1.57×** 序列，60 分钟 SLO 下多 **1.66–1.75×**。SLO 宽松时收益更大（可用更大批次）；K 大（prefill 占比高）的配置收益更大，因为计算密集的 prefill 能免费掩盖参数与 KV 传输。
- **RL rollout（§6.3）**：在 VeRL + DeepSeek-R1 + 16×H20，每轮 256 条 rollout（每 GPU 初始 16 条）。当全局活跃批降到 **≤8 条且生成长度 >40K token** 时触发 `ONLONGTAIL`；这些末尾序列占总 rollout 时间 **30%–80%**，却只留下平均 **≤0.5 条活跃序列/GPU**。PARTITION + FP8 解码把每轮 rollout 时间降 **5%–10%**，因 rollout 占总训练时间 **60%–80%**，收益直接传导到端到端训练。
- **大规模（§6.4，表 5，128 GPU 上 10K 请求）**：相对 SGLang-Optimized，12K-4K 负载加速 **1.71–1.82×**，6.5K-2.8K 负载 **2.2–2.3×**（摘要的「最高 2.3×」即此）；`BatchGen*`（换成 SGLang kernel、保留协程运行时）用于剥离 kernel 贡献。加速源于更多 GPU 带来更大可达批次。但**超过 64 GPU 后收益趋平**（MoE all-to-all 随卡数增长），因此 128 卡配置实际部署为两个 64 卡实例分片。
- **对比 PD 分离（§6.4，表 6，128×H20，8K-2K）**：以 16 GPU 为一个 P/D 单元共 7 种比例，PD 分离的性能**跨配置相差 3.6×**（38.6 → 137.9 分钟），需穷举剖析才能找到最优；BatchGen 在**不做任何比例调优**的前提下比最优配置（4:4）还快 **2.2×**。
- **受限显存（§6.5，表 7）**：单张 **A5000（24 GB，28 核 AMD 7453，1 TB 主机内存）**上跑 GSM8K（8.5K 样本）与 ChatBotArena（36K 样本），相对最强卸载基线（FlexGen、MoE-Lightning，均为作者按论文复现）**最高 9.6×**；模型变大后基线直接跑不完。根因是 FlexGen/MoE-Lightning 把整层 MoE 留在设备上，导致 per-expert 批大小比打满 GPU 所需小 **40–1000×**；BatchGen 通过 yield 累积大批次、完全卸载专家，使 per-expert 批大小进入 compute-bound 区间。单卡场景还额外把 attention 计算卸到 CPU。

## 隐含假设与批判性分析

1. **decode 阶段「永远在 best-effort 区间」是作者自认的硬边界，比摘要读起来更严重**。§7 明确：打满每个专家的 MoE gate 需要 **16384 token**；prefill 靠单条 16384 长序列即可满足，但 decode 要满足它就等于**16384 条并发请求**，在生产的长上下文形态下「极少可达」。也就是说所有 decode 侧的收益都在「未饱和」状态下取得，最优点由主机内存容量而非算力决定（§6.5 中提到批大小到 6000 仍有增益、上限受主机内存约束）。这意味着 BatchGen 的吞吐天花板是**主机内存 + PCIe 带宽**的函数，而不是 GPU 的函数——对 PCIe 更窄或主机内存更少的部署，收益会显著缩水，而论文的主实验台都是 2 TB / PCIe 5.0。
2. **2.3× 的最大加速出现在「均衡」负载（6.5K-2.8K）而非 prefill 密集负载**，且 128 卡实际是 2×64 卡拼接。64 卡以上的平台期说明收益并不能随集群线性放大；作者的应对是「把饱和点当作单实例的天然规模、多实例复制」，这其实退回到了一个较传统的分层调度（上层切分输入），与「集群级协程池」的叙事有张力：MIGRATE 与 PARTITION 的跨节点价值在超过 64 卡后受限。
3. **PARTITION 的秒级代价与「每批一次」的假设值得追问**。作者论证长尾通常只在批次接近结束时出现一次，但如果工作负载持续混合长短序列（例如 agentic 多轮、每轮长度差异大），`ONLONGTAIL` 可能反复触发，而每次触发都要**等目标 GPU 上所有活跃序列 yield**（算法 2 第 13 行）。论文未给出高频触发下的代价曲线，也未讨论与 `ONREFILLNODE` 的相互作用（refill 拉新序列会推迟「剩余序列数降到阈值」的时刻，可能反而延后长尾并行化的启动）。
4. **「主机内存为唯一真源」把每 token 的 KV 都复制到主机**，这在 decode 长时间的负载上是一条持续的 PCIe 写流。§5.5 只报了 COMBINE 恢复的 0.2 ms/层，没有报**稳态下每 64 token 一次的全批 KV 回写**的聚合带宽占用；当活跃序列数达到 1800+ 时，这条后台流与参数预取、KV 恢复争用同一条 PCIe，论文的「重叠即免费」假设在这种极端并发下需要实测支撑。
5. **卸载模式下性能对模型规模不敏感，这在成本模型上是双刃剑**。DeepSeek-R1（671B）与 Kimi-K2（1T）吞吐几乎相同，因为瓶颈变成 PCIe 带宽；这意味着在此区间**换更小的模型也不会更快**，与「小模型更便宜」的直觉相反。作者承认这一点并称仍有利（大批次让 MoE 停在 bandwidth-bound 区间），但未给出「何时该卸载、何时该换卡」的决策边界。另有一处隐藏成本：PARTITION 的正确性依赖**架构感知**的 KV 划分（MLA 复制、MHA/GQA 按 head 切分），作者把扩展到视觉语言与 omni 模态列为 future work（§7），说明实现与 transformer MoE 的模块结构耦合较深，与「通用协程抽象」的主张尚有距离。
6. **评测公平性的两处保留**：SGLang/vLLM 在 16 GPU 以上有稳定性问题，作者用「多个独立 16 卡 DP 组聚合计吞吐」来扩展基线；MoE-Lightning 未开源，FlexGen、MoE-Lightning 均为作者按论文自行复现（表 7 标注 †）。前者可能低估基线的规模效应（缺少跨节点的统一调度），后者则留下复现质量的疑问。

## 关联脉络

- **被批判的绑定式执行模型**：[[SGLang]]、[[vLLM]]、[[TensorRT-LLM]]（把序列绑到固定 GPU、前向原子）；DistServe / Splitwise / [[Mooncake]]（把绑定放宽到阶段）；MegaScale-Infer（把 decode 拆成 attention 与 expert 模块但放置仍固定）；NanoFlow（kernel 级优化，不触及调度与放置）。表 1 用「调度粒度 / 放置灵活性 / 内存复用」三轴区分这三类架构。
- **卸载与吞吐导向系统**：FlexGen（面向 dense，把 MoE 当单层卸载）、[[DeepSpeed]]、MoE-Lightning（对专家批大小无感知）、PowerInfer 与 Fiddler（GPU-CPU 分工，面向小批）、NEO（GPU/CPU 交错 prefill 与 decode）、BlendServe（时序共享 GPU 的 offline 批处理）。
- **持续批处理谱系**：Orca 首创 continuous batching，vLLM / SGLang / llama.cpp 沿用；BatchGen 的论点是持续批处理只解决 TTFT 长尾而**平均有效批大小反而更小**，因此对吞吐是不够的。
- **同批次相关**：[[Hwang-PipelineServing-OSDI26]]（并行策略层面的吞吐-延迟重审，与 BatchGen 的「模块级并行度动态重配」形成对照）、[[Kairox-OSDI26]]（GPU-CPU 混合推理的在线神经元均衡，与 BatchGen 的离线专家卸载互为镜像）、[[RollArt-OSDI26]] 与 [[Weave-OSDI26]]（RL 后训练中的 rollout 长尾与调度，正是 §6.3 场景的系统侧对应工作）、[[CoPilotIO-OSDI26]]（CPU 作为 GPU I/O 的副驾，与本文的主机侧 KV 引擎同题）、[[Prism-OSDI26]]（跨模型显存弹性，与本文的「把状态放主机换取更大批次」构成同一资源哲学的不同层级）。
- **概念页**：[[MoE]]、[[LLM-Serving]]、[[KV-Cache]]、[[Model-Parallelism]]、[[Compute-IO-Overlap]]、[[Disaggregated-Serving]]、[[LLM-RL-Training]]、[[CUDA-Graph]]。
