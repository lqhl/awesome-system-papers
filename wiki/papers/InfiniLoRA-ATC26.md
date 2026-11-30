---
type: paper
title: InfiniLoRA：面向大语言模型的解耦式多 LoRA 服务系统
full_title: "InfiniLoRA: Disaggregated Multi-LoRA Serving for Large Language Models"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857067.pdf]]"
source_md: "[[3828523.3857067.md]]"
tags: [llm-serving, lora, moe, disaggregation, gpu-direct-rdma, pipeline-parallelism]
updated: 2026-11-29
---

# InfiniLoRA：面向大语言模型的解耦式多 LoRA 服务系统

> **原题**：InfiniLoRA: Disaggregated Multi-LoRA Serving for Large Language Models

## 核心问题与洞察

在多租户、多任务云端推理场景中，[[Multi-LoRA-Serving]] 让大量租户共享同一基座模型并按需激活轻量适配器，并通过批处理（如 [[S-LoRA]]、[[Punica]]）摊薄基座计算开销。然而，随着 **MoE（Mixture-of-Experts）** 架构（如 Mixtral、Qwen3-MoE、DeepSeek）和长上下文普及，原有将 LoRA 适配器、基座权重与 [[KV-Cache]] **紧耦合（Coupled）** 在同一 LLM 实例 GPU 显存中的设计遭遇了严重的扩展性瓶颈（§1，§2.3）：
- **MoE 导致单 LoRA 显存急剧膨胀**：MoE 模型需为每个专家维护独立适配参数，使单适配器显存占用随专家数线性放大。在 rank=64 时，Llama3-8B 单 LoRA 仅占 0.21 GB（每 100 GB 可缓存 474 个），而 Mixtral 8x7B 达 1.69 GB（59 个/100 GB），128 专家的 Qwen3-30B-A3B 高达 6.18 GB（仅 16 个/100 GB，图 1a）。
- **低缓存容量引发双重恶化（§2.3）**：在 Mixtral 8x7B（256 个 LoRA、Zipf $s=1.2$、P95 TTFT SLO 0.25 s）的实测中，低 LoRA 缓存占比迫使命中未缓存适配器的请求长期排队等待换入，导致 P95 TTFT 飙升至数百秒（图 4）；同时未被接纳的请求滞留队列，使内存带宽受限的 Decode 阶段有效批大小持续偏低且剧烈波动，严重浪费 GPU 算力与带宽（图 5）。
- **Scale-out 与 Scale-up 均无法根本破局（§1，图 1b）**：增加实例数（Scale-out）会成倍复制庞大的基座模型权重，挤占后留给 LoRA 缓存的增量空间极其有限；扩大单实例 GPU 数（Scale-up）虽免于重复基座权重，却急剧扩大集体通信域（尤跨节点）并需更大批大小才能填满算力，推高平均 TPOT 并反而压低整体吞吐。

**核心洞察（§1，§3）**：问题的根源在于轻量动态的 LoRA 适配器与笨重的基座模型紧耦合。InfiniLoRA 将 LoRA 存储与计算**解耦（Disaggregate）** 到独立的 **LoRA Server**，使 LLM 实例保持无 LoRA 状态并专注基座推理；LoRA 缓存容量由此可独立于基座实例按需池化扩展。针对解耦引入的跨节点激活传输新瓶颈，作者进一步指出：**只要利用双层流水线（Dual-Level Pipelining），就能将远程执行从延迟开销转化为跨实例流水线并行机会**——在 LLM 端，将 LoRA 激活通信与计算重叠隐藏在耗时更长的 MoE 基座计算之下；在 LoRA Server 端，将某一实例的通信与其它实例的 LoRA 计算互相掩盖（§3，图 6）。

## 核心设计

InfiniLoRA 采用「控制器/调度器 + 无 LoRA 的 LLM 实例（基于 [[vLLM]]）+ 专用多卡/多节点 LoRA Server」的分布式架构（§3，§6.1，图 6a）。系统在每层 MoE 专家 FFN 的执行中切分出 **up-gate 投影**与 **down 投影**两个阶段：LLM 实例执行基座 GEMM 的同时，异步将激活发送至 LoRA Server 并取回 LoRA 增量输出，两个阶段分别完成本地基座与远程 LoRA 输出的同步与相加（§3，图 6b）。

### 1. 面向流水线效率的并行与布局（§4.1，图 7，表 1）
将 LoRA 权重组织为 $n \times l \times e$ 的三维张量（$n$ 个适配器、$l$ 层、每层 $e$ 个专家），由 $m$ 张 Server GPU 托管；每个 LLM 实例使用 $p$ 张 GPU（专家并行度 $p$），单步每层产生 $b \times k$ 个工作单元。论文系统对比了四种 Server 端并行划分策略（表 1）：
- **LoRA DP（按适配器切分）**：通信分散且同步域达全量 $m$ 卡，易受热门适配器流行度倾斜导致负载失衡。
- **LoRA PP（按层切分）**：单层同步域为 1 且无层内负载不均，但将单层全部通信与计算集中于单卡（计算量 $b \times k$），显著放大关键路径延迟。
- **LoRA EP（按专家切分）**：计算均摊至 $m$ 卡（$\frac{b \times k}{m}$），通信对数减少至 $\max(\frac{p}{m}, 1)$，但同步域扩大至 $m$，易产生通信碎片与专家热度不均。
- **混合并行 $EP_x\text{--}PP_y$（$x \times y = m$）**：将 $m$ 张 Server GPU 划分为 $y$ 个流水线组、每组包含 $x$ 张专家并行 GPU，并采用**层间交错映射**（如奇数层在 GPU 1–2、偶数层在 GPU 3–4）而非连续分段，以兼顾后续层加载并行度（图 7d）。该策略将每层同步域收敛至 $x$（离线默认取单节点内 GPU 数，如 4 卡节点下取 $EP_4\text{--}PP_2$），在通信局部性、同步开销与单卡计算负载间取得最优折中。

### 2. SLO 驱动的 LoRA Server 资源配置（§4.2，算法 1）
针对固定总 GPU 预算 $G$（满足 $Lg + S_{\min}(L) \le G$），InfiniLoRA 建立解析模型替代僵化的固定配比：
- **以立即接纳率（IAR）锚定 P95 TTFT SLO**：将“目标适配器已在缓存或存在空余槽位可立即加载”的概率定义为 IAR，要求 $\text{IAR}(M) \ge \alpha$（如 $95\%$）。模型将全局批次 $LB = L \cdot B$ 中各适配器的访问次数近似为 $\text{Poisson}(\lambda_i = LB \cdot p_i)$，通过二分搜索驻留阈值 $\tau^*$ 使期望占用槽位之和 $\sum q_i \approx M$，再将不同适配器驻留事件近似为独立伯努利变量，通过动态规划计算 Poisson-Binomial 分布下的空槽概率 $P_{\text{free}}(i)$（公式 1–3，算法 1），求得最小缓存槽位数 $M^*$ 与显存需求 $M^* \times \text{Mem}_{\text{LoRA}}$。
- **约束单实例延迟与 Server 总吞吐以满足平均 TPOT SLO**：要求单实例视角下 $T_{\text{recv}} + T_{\text{comp}} + T_{\text{send}} \le \text{SLO}_{\text{FFN}}$（公式 4），同时要求 Server 在单层时间窗口内足以服务全部 $L$ 个实例，即 $\max(T_{\text{recv}}, T_{\text{comp}}, T_{\text{send}}) \cdot L \le \text{SLO}_{\text{Layer}}$（公式 5）。

### 3. 解码关键路径全栈优化（§5）
理论带宽分析表明，在典型配置（如 $h=4096, d=16384, e=8, k=2, b=128$，HBM 带宽 $4\text{ TB/s}$ vs 跨机带宽 $50\text{ GB/s}$）下，传输激活的数据量远小于读取 MoE 专家权重，故 $T_{\text{comm}} < T_{\text{gemm}}$（§5）。为将理论重叠转化为真实收益，InfiniLoRA 实施了三项关键路径优化：
- **Host-Bypass 双端推送式 GPU 直连通信（图 8）**：由于多实例向 Server 异步发起 LoRA 请求的模式无法适配需要发送/接收方 rendezvous 同步的 NCCL P2P 原语，InfiniLoRA 基于 **IBGDA（InfiniBand GPUDirect Async）** 实现 GPU Kernel 直接发起单边 RDMA。对比 Pull 模式（客户端协调+通知+服务端同步+远程读，在 4 MB 负载下延迟高出 **2.63×**），InfiniLoRA 在客户端到服务端与服务端到客户端两个方向均采用 **Push-based 模式**：客户端 GPU 直接单边 RDMA Write 至服务端预分配缓冲区，由服务端主 GPU 上的持久化内核（Persistent Kernel）轮询感知并广播 client ID 协调执行，计算完成后再由服务端主动写回结果。
- **硬件特化的 Hopper LoRA 算子（§5）**：针对 LoRA 算术强度低、访存分散的特点，在 BGMV 与 SGMV 基础上结合 Hopper `wgmma`、TMA、Warp 特化与动态寄存器重分配进行定制：低算术强度的 BGMV 采用线程协同执行以避开较重的 `wgmma` 流水线；SGMV 则通过 **Swapping-AB 变换**（计算 $A^T x^T$）对齐张量形状以高效调用 `wgmma.m64n8k16`，并配合持久化内核调度任务。
- **交错式分层按需加载与带外预取（§5，图 9）**：虽然解耦大幅扩充了缓存容量，但缓存未命中仍需从 Host 加载权重。依托 $EP_x\text{--}PP_y$ 的层间交错与层内分片布局，单个缺失适配器的权重可同时经由多条 Host-to-GPU PCIe 5.0 链路（近 $50\text{ GB/s}$）在**层内多卡并发加载**与**层间多组并发加载**，并结合调度器的带外信令在 Layer 1 计算启动前触发异步预取，完全掩盖冷启动加载停顿。

## 关键证据

实验在 4 节点 Hopper 集群（每节点 4 张 96 GB GPU、900 GB/s NVLink、4 张 400 Gb/s InfiniBand NIC，NIC 直连 GPU）上开展，覆盖 5 个 MoE 模型（GPT-OSS-20B、Qwen3-30B-A3B、Mixtral-8x7B、Scaled-MoE、DBRX，权重随机初始化，表 2），采用 512 个适配器、Zipf $s=1.2$ 流行度分布、泊松到达及 BurstGPT 真实输入输出长度序列（§6.1）。SLO 设为 P95 TTFT $\le 0.25\text{ s}$、平均 TPOT $\le 0.1\text{ s}$，单适配器超过 90% 请求达标计为合规。

- **端到端服务能力（§6.2，图 10）**：在相同总 GPU 预算下（InfiniLoRA 默认划分 8 卡跨两节点作为 LoRA Server，其余运行 LLM 实例），对比集成于 vLLM 的 S-LoRA 基线（50% 非权重显存用于 LoRA 缓存），InfiniLoRA 在 5 个模型上平均实现 **3.05×** 的可服务请求率提升（相比 40% LoRA 缓存配比的 S-LoRA w/ Less LoRA 达 **4.56×**），并将 LoRA 适配器 SLO 达标率平均提升 **54.0%**（相对 Oracle 输出长度调度的 S-LoRA w/ SJF 仍高出 **53.1%**）。尽管占用部分 GPU 作为专用 LoRA Server 使可用 LLM 实例数少于基线，更高的有效批大小仍使整体吞吐平均提升 **7.3%**（DBRX 上最高达 **24.7%**）。在 Mixtral 高负载区间 InfiniLoRA TPOT 高于 S-LoRA，原因在于固定 16 卡下其 LLM 实例数仅为基线一半，单实例承担近两倍请求负载。
- **实例与 Server 双向扩展性（§6.3，图 11–12）**：
  - 固定 4 卡 LoRA Server、将 Mixtral LLM 实例从 1 扩至 6 个（总负载从 12 增至 72 req/s）时，平均 TPOT 仅上升 **10.5%** 且始终低于 0.1 s（在 6 实例下低于串行执行 LoRA 的 S-LoRA），说明 4 卡 Server 算力足以支撑 6 个实例；但达到 6 实例时活跃工作集撞上缓存容量上限，引发 P95 TTFT 与 SLO 达标率骤降（Insight 1）。
  - 在 Qwen3-30B-A3B（4 实例、35 req/s）上将 LoRA Server 从 4 卡扩至 6、8 卡（对应缓存容量 128、192、256），§4.2 模型预测的 IAR 分别为 83.0%、92.2%、100.0%，与实测 P95 TTFT 骤降及达标率大幅攀升高度吻合（图 12a–b，Insight 2）。
- **消融实验（§6.4，图 13）**：在 Mixtral（25 req/s、256 适配器，InfiniLoRA 为 2 卡 Server + 3 个 2 卡实例共 104 缓存槽 vs S-LoRA 4 个 2 卡实例共 100 缓存槽）中，仅做解耦（`+disagg`）反而因新增远程通信开销使 P95 TTFT 从 0.78 s 恶化至 0.99 s；依次叠加通信计算重叠（`+overlap`）、分层按需加载（`+loading`）与特化算子（`+kernel`）后，P95 TTFT 降低 **11×**、平均 TPOT 降低 **30%** 并实现 **100%** SLO 达标率（Insight 3）。
- **微基准测试（§6.5，表 3，图 14–15）**：在 8 卡 LoRA Server 上（Mixtral，Batch=256），$EP_4\text{--}PP_2$ 的 Recv / LoRA / Send 耗时分别为 246 µs / 204 µs / 396 µs（MoE 基座耗时 763 µs），显著低于 $EP_1\text{--}PP_8$（527 / 526 / 734 µs）与 $EP_8\text{--}PP_1$（310 / 205 / 441 µs），并在端到端评估中优于 $EP_2\text{--}PP_4$。在 512 适配器、Batch=1024 下，InfiniLoRA-SGMV 与 BGMV 在延迟与带宽利用率上均优于 Punica 和 S-LoRA，且 SGMV 通过将共享同一适配器的 token 聚合成单次 GEMM 避免了 BGMV 在 expand 阶段的写回瓶颈。

## 隐含假设与批判性分析

1. **适用模块局限于 MoE 专家 FFN**：当前实现与评估仅解耦 MoE 专家的 gate/up/down 投影 LoRA；作者坦言 Attention 层（Q/K/V/O）参数量不随专家数增长且解码期可重叠窗口更短，若业务同时重度微调 Attention 与 FFN，混合本地/远程架构尚未经过实现与验证（§3 Remarks）。
2. **硬硬件依赖与网络拓扑假设**：端到端掩盖通信延迟的前提是 GPU 直连高带宽低延迟 RDMA 网络（每卡独享 400 Gb/s InfiniBand NIC + IBGDA）以及 PCIe 5.0 约 50 GB/s 的 Host-GPU 加载带宽（§5，§6.1）。在无 GPUDirect Async 支持或网卡共享/PCIe 带宽受限的集群中，同步与传输开销可能重新暴露在关键路径上。
3. **缺乏运行时弹性与透明容错**：InfiniLoRA 假设静态部署拓扑，不支持运行时在线扩缩容或透明故障迁移；发生单卡/节点故障需重启受影响的服务域并重填缓存与重建连接（§3 Remarks）。此外，§4.2 的资源配置模型与 $EP_x\text{--}PP_y$ 布局均依赖离线调优与相对稳定的适配器访问分布假设，面对突发热点漂移时难以在线动态重配资源。
4. **Prefill 阶段解耦与 PD 分离协同未充分展开**：论文聚焦 Decode 阶段（§2.2），但在 §6.2 端到端评估中并未展示将 InfiniLoRA 嵌入真正 Prefill–Decode 分离集群（§2.1）时，Prefill 实例与 Decode 实例共享同一 LoRA Server 可能引发的突发大激活流量对 Decode 尾延迟的干扰。

## 关联脉络

- **前驱与紧耦合对比系统**：[[S-LoRA]]、[[Punica]]（通过统一内存分页与 SGMV/BGMV 核函数实现单机多 LoRA 批处理）、[[dLoRA]]（动态切换合并/非合并模式与跨副本协同迁移）、[[Chameleon]]、[[Cannikin]]（紧耦合架构下的适配器感知调度与公平性优化）、[[FASTLIBRA]]（HBM 内联合管理 KV Cache 与 LoRA 缓存）、[[Toppings]]（Prefill 阶段 CPU 卸载 LoRA）。
- **细粒度推理分离脉络**：[[DistServe]] / [[Splitwise]] / [[Mooncake]]（Prefill–Decode 分离架构），以及 [[MegaScale-Infer]] / [[Step-3]] / [[Expert-as-a-Service]]（Attention–FFN 与专家并行解耦范式）。
- **核心机制概念**：[[Disaggregated-Serving]]、[[Multi-LoRA-Serving]]、[[MoE]]、[[RDMA]]（IBGDA）、[[KV-Cache]]。
