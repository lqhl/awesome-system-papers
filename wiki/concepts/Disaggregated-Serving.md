---
type: concept
title: 分离式推理服务（PD Disaggregation）
aliases: ["Disaggregated Serving", "PD Disaggregation", "Prefill-Decode Disaggregation"]
tags: [llm-serving, disaggregated-serving, pd-disaggregation, kv-cache, scheduling, moe, multimodal-llm]
updated: 2026-11-29
---

# 分离式推理服务（PD Disaggregation） (Disaggregated-Serving)

**分离式推理服务（Disaggregated Serving）** 旨在通过将大模型推理中资源需求与延迟约束迥异的计算阶段或模型组件拆分至独立资源池，消除阶段间干扰并实现并行度、硬件选型与容量的独立扩缩。围绕经典 Prefill–Decode（PD）分离（如 `DistServe`、`Splitwise`、`Mooncake` 确立的 $xPyD$ 架构），ATC 2026 的七篇研究一方面在生产级实证与多模态场景中划定了其真实适用边界，另一方面将分离范式进一步拓展至动态配比调度、跨异构链路同态 KV 压缩、GPU–CPU 协同解码、解耦式多 LoRA 服务以及 MoE 专家局部性感知路由。

---

## 一、问题空间与演进动因

在单体共置（PD-collocated）服务中，自回归推理的两个核心阶段存在结构性冲突：
1. **阶段资源画像背离**：Prefill 阶段并行处理完整提示词，属**算力受限（compute-bound）**，主导首字延迟（TTFT）；Decode 阶段逐 Token 生成并长期钉住 [[KV-Cache]]，属**显存带宽与容量受限（memory-bound）**，主导生成间隔（TBT / TPOT）。[[xMaaS-ATC26]] 对超 10 万卡生产集群的 6 个月追踪证实，在线 PD 分离实例中 Decode 的 SM 利用率显著高于 Prefill，且 Decode 的 KV Cache 实际占用率达 **30%–60%**，而 Prefill 峰值仅 **约 7%**。
2. **队头阻塞与静态切分失配**：长上下文或长推理请求不仅在共置时阻塞短请求，即便采用传统静态 PD 分离，也会因真实负载的剧烈时变而失效——[[ATP-ATC26]] 显示在 1500 秒 Agent 轨迹下静态切分仍有 **20.7%** 的时间发生阶段性过载；[[xMaaS-ATC26]] 更观测到生产应用中 P/D GPU Time 配比从 **1:10 到 10:1** 高度分化（1:1 仅占约 20%）。
3. **分离引入的新瓶颈与分离泛化**：阶段拆分解除了算力与显存干扰，却引入了**跨节点 KV 传输开销**（[[HACK-ATC26]] 指出低带宽云实例上 KV 传输最高占 JCT 的 **42.2%**）、**Decode 路由失明**（[[ELDR-ATC26]] 指出传统负载均衡忽略 MoE 批内激活专家并集膨胀）、**中等规模碎片化陷阱**（[[RPS-Serve-ATC26]]），以及向 **CPU 池**（[[Chorus-ATC26]]）和 **LoRA 适配器**（[[InfiniLoRA-ATC26]]）继续解耦的新需求。

---

## 二、核心机制与技术分类学

### 1. 生产实证边界与反例校准
- **大规模生产适用边界（[[xMaaS-ATC26]]）**：基于 101,499 块 GPU、365.8M GPU-hours 的追踪，PD 分离目前仅覆盖 477 个在线应用（14.4M GPU-hours，占在线不足 **10%**），且高度集中于 **大于 235B 参数的模型**（低于 32B 仅占约 30%）与 4/8 卡高端实例；在线服务主力（133.6M GPU-hours）仍采用 PD 混部。其核心制约在于物理接入交换机（ASW）域内 GPU 同构，跨 ASW 部署异构 P/D 实例会遭遇网络带宽瓶颈，且小模型与低并发下难以摊销额外运维复杂度。
- **中等规模多模态反例（[[RPS-Serve-ATC26]]）**：在多模态大语言模型（MLLM）中，将视觉编码（Encoder）与 LLM Prefill/Decode 拆分至独立 GPU（如 4× H100 上采用 `2E + 2P/D`）会导致跨阶段算力无法共享，实测 GPU 空闲率高达 **60%–80%**，且在 LLM prefill 主导的大模型（如 LLaVA-72B）上反而使归一化延迟恶化最多 **50%**。相比之下，保留共享 GPU 池并引入准入成本聚类（Rocks / Pebbles / Sand）、带压老化优先级与 Chunked Prefill 穿插调度，可在维持 **1%–15%** 低空闲率的同时，相比分离式基线 `ModServe` 平均提升 GPU 利用率 **65%**、将平均 TTFT 降低最高 **9.3×**。

### 2. 负载自适应 PD 配比与异构 TP 调度
- **快慢双路径与无迁移排空（[[ATP-ATC26]]）**：针对中小规模集群中不同长度请求对张量并行（TP）度与 P/D 配比的动态需求，ATP 放弃运行时动态重组 TP 通信域，改为在执行层维持**固定 TP 度的异构实例池**，在调度层实现两级自适应：
  - **快路径**：用统一放置框架（LogSumExp 池前沿代价 + 单侧二次 SLO 风险惩罚）自动将短 Prefill 路由至小 TP、长 Prefill 与长上下文 Decode 路由至大 TP（单次决策耗时 **94–310 µs**）。
  - **慢路径**：采用**无迁移排空（drain）**机制转换实例角色。因实测 D→P 排空中位延迟达 **15.62 s**（P→D 为 **2.62 s**），ATP 利用在途及排队中的长 Prefill 请求（如 $\ge 8\text{K}$ tokens）构建前瞻性 Decoding 风险信号，将未来 30 秒需求预测相关性从 **0.747–0.748** 提升至 **0.895–0.901**，在多套测试床上取得 `DistServe` **2.07×** 与 `LoongServe` **2.27×** 的平均可持续 Goodput。

### 3. 跨节点 KV 传输与同态压缩协同
- **分层流水重叠 vs. 低带宽异构链路瓶颈**：[[xMaaS-ATC26]] 在生产级应用中观察到，若采用逐层异步流水化 KV 传输，通信与后续层计算重叠后仅剩余尾延迟暴露于端到端开销；但 [[HACK-ATC26]] 指出，当 Prefill 部署在低互联带宽的廉价实例（如 AWS V100 10 Gbps 或 A10G/L4/T4 40–50 Gbps，相对 Decode 端 A100 的 400 Gbps）时，传输时间远超计算，使流水线失效。
- **全生命周期同态压缩（[[HACK-ATC26]]）**：传统存储型量化（如 `CacheGen`、`KVQuant`）虽缩减传输，却在 Decode 每步强制反量化回 BF16，引入 **17.2%–37.9%** JCT 的周期性计算惩罚。HACK 将 KV Cache 在 Prefill 生成、网络传输、Decode 存储与注意力矩阵乘全周期保持为**非对称 INT2**（临时 $Q, P$ 用 INT8），结合**累加消除（SE）**（预存分区整数和，仅占 **2.2%–2.7%** 显存，消除 $O(d_h L_{KV})$ 反量化）与**末块重量化消除（RQE）**（未满块保留 BF16 缓冲，占 **0.24%–0.51%** 显存），配合融合 Triton 内核，将平均 JCT 较 BF16 降低 **59.3%–70.9%**，较 `CacheGen`/`KVQuant` 降低 **37.4%–52.3%**，Decode 峰值显存从最高 93.7% 压降至 **51.4%–63.0%**。

### 4. 超越纯 GPU PD 的多维分离架构
- **面向长尾解码的 GPU–CPU 异构分离（[[Chorus-ATC26]]）**：在 `Prefill GPU + Decode GPU` 之上增设分布式 **Intel AMX Decode CPU 组**，克服了算子级 CPU 卸载因每步同步引发 **196.3%–215.9%** $p_{99}$ 停顿的致命缺陷。系统在 Decode GPU 触发 KV 高水位时，通过 `Mooncake` over RDMA 将精选长请求的 KV 状态**一次性单向迁移**至多机 TP AMX 组独立完成解码（不回迁 GPU），配合自适应空分复用注意力（Adaptive SDM）、受保护 MoE 专家融合与流水化 `ACAR` AllReduce，峰值 Goodput 较纯 GPU `SGLang` 提升 **1.07–1.26×**（平均 **1.17×**），较 `KTransformers` 提升 **89.7%–428.5%**。
- **面向多租户 MoE 的适配器解耦（[[InfiniLoRA-ATC26]]）**：由于 MoE 架构下单个 LoRA 参数随专家数线性膨胀（Qwen3-30B-A3B 单适配器达 **6.18 GB**），基座权重、KV 与 LoRA 紧耦合会严重挤占缓存容量。InfiniLoRA 将 LoRA 存储与计算分离至无基座状态的专用 **LoRA Server**，采用层间交错的混合并行布局 $EP_x\text{--}PP_y$、基于 IBGDA 的双端 Push 单边 RDMA 通信以及双层流水线（将远程通信/计算隐藏于基座 MoE GEMM 之下），在相同 GPU 预算下将可服务请求率较 `S-LoRA` 提升 **3.05×**、LoRA SLO 达标率提升 **54.0%**。

### 5. 分离式 MoE 解码侧局部性感知路由
- **Prefill 签名驱动的 Decode 路由（[[ELDR-ATC26]]）**：MoE Decode 延迟由批内所有请求激活的**去重专家并集大小**决定（激活专家数从 16 增至 128 使单层延迟暴增 **4.7×**）。ELDR 在 Prefill–Decode 交接时提取以 **离散专家激活计数 × IDF 加权 × 贪心层掩码 × L2 归一化** 构建的专家签名（与真实 Decode 激活秩相关性 $\rho$ 达 **0.764** 以上），并通过结合 PagedAttention KV 块缓存的零重算签名合成保持 Prefix Caching 兼容性；调度器利用 **Hungarian 均衡 $K$-means**（每秒在线重拟合防热门域过载）与 **局部性带路由**（$\sigma_k \ge \sigma^* - \tau$，默认 $\tau=0.1$）在专家重叠度与实时并发间折中，相对 Round-Robin 平均降低 P50 TPOT **8.6%–14.5%**（Task）与 **5.4%–9.8%**（Language），每步激活专家数减少 **22.0%**。

---

## 三、跨论文对比与架构张力

| 维度 / 系统 | 分离边界与资源形态 | 跨组件交互 / 状态迁移机制 | 核心优化目标 | 适用前提与局限 |
|---|---|---|---|---|
| **[[ATP-ATC26]]** | 同构 GPU 上固定 TP 的 P / D 角色池 | 无 KV 迁移排空（P→D 2.62 s，D→P 15.62 s）+ 前瞻风险信号 | 时变长度负载下的联合 Goodput 最大化 | 依赖静态 TP 组合与输入长度阈值预测；未整合前缀缓存路由 |
| **[[HACK-ATC26]]** | 异构低带宽 Prefill GPU → 高端 Decode GPU | NCCL 直传 INT2 压缩 KV + 元数据（全周期同态计算） | 削减跨节点通信、显存与反量化延迟 | 计算加速依赖 INT8 Tensor Core；短序列受 RQE 末块缓冲摊销限制 |
| **[[Chorus-ATC26]]** | Prefill GPU + Decode GPU + 分布式 AMX CPU 组 | 仅在 KV 高水位时经 RDMA 一次性单向迁移长请求（不回迁） | 释放长尾 KV 驻留占用的 GPU HBM | 依赖高核数/高内存带宽 AMX CPU 池；跨设备运行精度不对等（BF16 vs. FP8/INT8） |
| **[[InfiniLoRA-ATC26]]** | 无 LoRA 基座 LLM 实例 ↔ 专用 LoRA Server | 每层两阶段 IBGDA Push 单边 RDMA + 双层流水线掩盖 | 打破 MoE 多 LoRA 显存容量耦合瓶颈 | 仅解耦 MoE FFN 投影；依赖 400 Gb/s NIC 直连；无运行时弹性容错 |
| **[[ELDR-ATC26]]** | $xPyD$ 分离架构下的 Decode Worker 集群 | 交接时附带块粒度合并签名，由全局路由器执行局部性带放置 | 提高 MoE 批内专家权重 HBM 复用率 | 实验输出截断于 512 tokens；Long-CoT 后期专家偏移未重路由 |
| **[[RPS-Serve-ATC26]]** | 批判并替代中小规模多模态 E+P/D 物理拆分 | 单一共享池内以 `Rocks/Pebbles/Sand` 分队列与 Chunked Prefill 穿插 | 消除多模态队头阻塞且保持高 GPU 利用率 | 评估限于 1–4 张 H100；超百卡跨节点场景分离架构优势仍存 |
| **[[xMaaS-ATC26]]** | 生产级实证（覆盖 PD 混部与分离） | 分层流水化异步 KV 传输掩盖网络延迟 | 揭示真实集群显存空转、P/D 偏斜与部署约束 | 特定云厂商 ASW 同构建网与保守预留策略对具体数值存在影响 |

### 关键设计张力与演进脉络
1. **「物理阶段分离」vs.「逻辑调度隔离」的规模拐点**：[[RPS-Serve-ATC26]] 与 [[xMaaS-ATC26]] 共同揭示了分离并非免费午餐——在 4 卡中小规模或小于 32B 模型场景中，硬切分阶段池极易导致 **60%–80%** 的算力空置；只有当模型参数规模足够大（如 [[xMaaS-ATC26]] 中大于 235B）、节点池足够宽（如 [[ATP-ATC26]] 与 [[ELDR-ATC26]] 的多节点集群），或存在显著的资源维度失配（如 [[Chorus-ATC26]] 的 GPU HBM vs. 闲置 CPU DDR5、[[InfiniLoRA-ATC26]] 的百 GB 级适配器工作集）时，分离收益才超越碎片化与通信代价。
2. **「集群拓扑同构约束」vs.「异构分离理想」的现实碰撞**：学术界常假定可将 Prefill 与 Decode 分别部署在算力/带宽配比不同的异构加速卡上，但 [[xMaaS-ATC26]] 指出生产机房内接入交换机（ASW）域普遍采用同构 GPU，跨 ASW 异构组合面临带宽墙。对此，[[HACK-ATC26]] 从**数据表示层**通过 INT2 同态压缩将带宽需求降到足以适应 10–50 Gbps 弱链路，而 [[Chorus-ATC26]] 则转向挖掘同机房/宿主机侧的**CPU 异构内存与 AMX 算力**。
3. **「迁移代价规避」vs.「细粒度远程协同」的状态同步谱系**：围绕状态跨边界移动，各系统形成了清晰谱系：[[ATP-ATC26]] 在角色切换时完全拒绝在线 KV 迁移，以 **2.62–15.62 s** 的排空延迟换取零中断；[[Chorus-ATC26]] 严格限制每条请求**至多跨边界一次**；[[ELDR-ATC26]] 仅在交接时刻零迁移成本地一次性绑定 Worker；而 [[InfiniLoRA-ATC26]] 则反其道行之，依靠 **IBGDA 单边写 + 持久化内核 + 双层流水线**将**每层每步**跨节点激活同步的延迟完全摊平于基座计算之中。
4. **Prefill 缓存局部性与 Decode 局部性的协同**：[[ATP-ATC26]] 暂未将 Prefix Caching 纳入放置模型，假定 Prefill 需全量重算；[[ELDR-ATC26]] 则验证了在 PD 分离架构中，Prefill 侧采用 PrefixHash、Decode 侧采用专家局部性感知路由不仅互补，且块粒度签名缓存可与 PagedAttention KV 块同生命周期共索引，实现几乎零额外开销的协同增益。

---

## 四、开放挑战

1. **极端动态 P/D 比下的零浪费弹性伸缩**：如何在 [[xMaaS-ATC26]] 观测到的 **1:10 至 10:1** P/D 算力漂移与 D→P 长排空窗口（[[ATP-ATC26]] 中位 **15.62 s**）下，实现兼顾 KV 前缀局部性、ASW 网络域约束与毫秒级突发吸收的在线无损扩缩容。
2. **不可知输出长度（如 Long-CoT）对前瞻调度与一次路由的冲击**：[[ATP-ATC26]] 的 Decoding 风险信号与 [[ELDR-ATC26]] 的 Decode 路由均假设或依赖提示词特征预测后续生成阶段行为，[[RPS-Serve-ATC26]] 亦未对输出长度建模。在思维链超长生成场景下，仅依赖 Prefill 特征或静态排空阈值极易失效，亟待结合生成期动态语义跟踪与低代价中断迁移机制。
3. **跨异构组件解耦的容错与多维组合复杂性**：当 PD 分离、GPU–CPU 协同解码（[[Chorus-ATC26]]）、解耦 LoRA Server（[[InfiniLoRA-ATC26]]）与低比特同态压缩（[[HACK-ATC26]]）叠加部署时，单组件静态故障域扩大、精度异构（BF16 / INT8 / FP8 / INT2 混用）对生成质量的复合影响，以及跨子系统调度目标的协同优化仍缺乏系统性解决。
