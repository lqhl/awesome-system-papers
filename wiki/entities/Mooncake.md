---
type: entity
title: Mooncake
kind: system
aliases: ["Mooncake"]
tags: [llm-serving, disaggregated-serving, kv-cache, rdma, distributed-cache]
updated: 2026-11-30
---

# Mooncake

**Mooncake** 是面向大语言模型推理的以 [[KV-Cache]] 为中心（KV-centric）的分布式存储与跨节点传输系统，同时确立了经典的 $xPyD$ Prefill–Decode（PD）分离式推理架构，并开源了代表性的生产级 Agent 与 Conversation 推理轨迹数据集。在当前 Wiki 收录的 ATC 2026 论文谱系中，Mooncake 既作为底层跨后端 RDMA KV 状态迁移引擎被直接集成，也常作为「数据向计算移动（data-to-computation）」分布式 KV 缓存池及 PD 分离架构的代表性对比基线与研究语境参照。

在 **OSDI 2026** 的 8 篇论文页（共 9 处引用）中，Mooncake 发生了一次角色裂变：它从 ATC 2026 时期「被集成的 RDMA 迁移层」变成**一个必须被论证适用域的范式**（[[EcoServe-OSDI26|EcoServe]] 的直接反题是「根本不搬 KV」），同时又以**基础设施**的身份被直接复用（[[Seer-OSDI26|Seer]] 在它之上搭全局 KV 池，[[RollArt-OSDI26|RollArt]] 把它当作跨集群权重中转 store），还承担了方法学抵押物（[[Strata-OSDI26|Strata]] 用它的 agent trace 量化 delay hit，[[OpenTela-OSDI26|OpenTela]] 沿用它的 16-token 哈希分桶）。

---

## 系统定位与核心能力

结合 Wiki 中多篇论文与概念页（[[Disaggregated-Serving]]、[[KV-Cache]]、[[LLM-Serving]]）的引用与实践，Mooncake 的核心角色体现在三个层面：

1. **以 KV-Cache 为中心的 PD 分离架构**：与 `DistServe`、`Splitwise` 共同确立了将算力受限的 Prefill 阶段与显存带宽/容量受限的 Decode 阶段拆分为独立资源池（$xPyD$）的范式，并通过前缀缓存复用与分布式 KV 池化提升资源利用率。
2. **基于 [[RDMA]] 的跨节点 KV 迁移与缓存池化**：提供高效的跨实例/跨设备 KV Cache 传输与全局池化能力，支持在不同执行实例或异构计算后端之间搬运 KV 状态。
3. **生产级工作负载轨迹基准**：其公开的 **Mooncake Agent** 与 **Mooncake Conversation** 轨迹被广泛用于刻画真实长短请求偏态及验证面向 SLO 的调度算法（[[ATP-ATC26]]）。

---

## ATC 2026 论文中的使用、扩展与批判

| 论文 | 交互角色 | 核心内容与量化发现 |
| :--- | :--- | :--- |
| [[Chorus-ATC26\|Chorus]] | **底层迁移组件集成** | 基于 [[SGLang]]、`UCC`/`UCX` 与 **Mooncake**（over RDMA）构建 GPU–CPU 协同解码系统；在 Prefill 后直路由或 Decode 触发 HBM 高水位时，通过 Mooncake 在 Prefill GPU、Decode GPU 与分布式 Intel AMX CPU 组之间**一次性单向迁移**长请求的 KV Cache 与采样状态（按 TP 分片仅接收本地对应 KV 头），随后立即释放 GPU KV 页，使峰值 Goodput 较纯 GPU `SGLang` 提升 **1.07–1.26×** |
| [[Axon-ATC26\|Axon]] | **范式对比与带宽批判** | 将 Mooncake 与 `LMCache` 归为「**数据向计算移动**」分布式 KV 存储系统代表；指出在多轮智能体（约 65% 会话跨超 5 个实例）场景下，Mooncake 仍需将远端 KV 碎片全量聚合到接纳请求的单个实例上串行执行（LLaMA-7B BF16 下 33.5K 上下文需搬运 **17.6 GB** KV），而 Axon 的 AQCP 仅传输轻量 Query 并在远端原位计算注意力，将远端传输降至 **1.8 GB**（减少约 **9.8×**） |
| [[ATP-ATC26\|ATP]] | **轨迹基准与架构参照** | 直接采用 Mooncake Agent 与 Conversation 生产轨迹开展集群评估：指出 Agent 轨迹中 89.3% 请求输入低于 16K tokens，仅 10.7% 超 16K 却贡献 **26.3%–61.2%** 输入 token（Conversation 达 **48.5%–81.6%**）；同时讨论了忽略前缀缓存局部性对与 Mooncake 对比的潜在影响 |
| [[CacheFS-ATC26\|CacheFS]] | **宿主机 DRAM 争用与协同展望** | 指出在长上下文推理场景下，模型权重缓存 CacheFS 与 Mooncake 等 KV-Cache 卸载系统会争夺同一宿主机 DRAM 池，当前二者内存上限仍需静态独立配置，并将「与 Mooncake 协同划分宿主机内存」列为后续演进方向（§6.4） |

### 分离式推理演进谱系中的参照定位

除上述直接集成、对标或资源耦合的工作外，多篇 ATC 2026 论文在定位自身贡献时亦以 Mooncake 作为经典的纯 GPU PD 分离或全局 KV 池化参照系：

- **生产适用边界校准（[[xMaaS-ATC26]]）**：通过超 10 万卡集群 6 个月追踪，划定了类似 Mooncake 的 PD 分离架构在生产中的实际覆盖范围（多集中于大于 235B 参数模型及 4/8 卡高端同构交换域内，约占在线工作负载不足 10%）。
- **低带宽异构链路与中等规模瓶颈（[[HACK-ATC26]]、[[RPS-Serve-ATC26]]）**：针对传统 PD 分离在低带宽云实例上的跨节点 KV 传输阻塞（最高占 JCT 的 42.2%），[[HACK-ATC26]] 引入全生命周期同态 INT2 压缩；[[RPS-Serve-ATC26]] 则在多模态场景揭示了中等规模下硬拆分阶段的 GPU 空闲率陷阱（60%–80%）。
- **解耦维度外延（[[ELDR-ATC26]]、[[InfiniLoRA-ATC26]]、[[Mosaic-ATC26]]）**：[[ELDR-ATC26]] 在 $xPyD$ 架构下补齐 MoE 激活专家局部性感知的 Decode 路由；[[InfiniLoRA-ATC26]] 将分离理念延伸至 MoE 多租户 LoRA 适配器；[[Mosaic-ATC26]]、[[WorkflowPage-ATC26]] 与 [[MCPGateway-ATC26]] 则分别在主机侧 KV 缓存生态、语义工作流分页抽象及 Agent 基础设施栈中将其作为核心参照。

---

## OSDI 2026 论文中的角色总览

| 论文 | 与 Mooncake 的关系 | 涉及形态 | 核心发现与量化结果 |
| :--- | :--- | :--- | :--- |
| [[EcoServe-OSDI26\|EcoServe]] | **FuDG 代表基线（反题）** | 跨节点 $xPyD$ + 集中式 KV 池；为缓解其带宽限制被迫**每节点只部署一实例**（L20 上共 8 实例） | L20 以太网 32 卡上吞吐超 Mooncake **2.40×**、P90 goodput **3.41×**；H100 IB 上仅 **1.24×**，且 Mooncake 在 CodeLlama2-34B 上「性能相当甚至反超」；作者仍观察到其 Prefill 实例间歇停顿、传输 buffer 迅速耗尽 |
| [[Strata-OSDI26\|Strata]] | **谱系上游 + 量化证据来源** | 跨节点 KV 池与集中式调度（MemServe 同族） | 引用 Mooncake agent tool trace：**38% 的请求**与另一请求共享至少 **6k token** 前缀且在 **1 秒**窗口内到达（delay hit 的量化依据）；Strata 本身只在单计算实例内做分层，不依赖跨节点池 |
| [[BatchGen-OSDI26\|BatchGen]] | **被判定「只放宽绑定粒度」的一类** | DistServe / Splitwise / Mooncake / MegaScale-Infer | BatchGen 在**不调任何 P/D 比例**下比最优比例（4:4）还快 **2.2×**；而 PD 分离自身的性能跨 7 种比例相差 **3.6×**（38.6 → 137.9 分钟） |
| [[Seer-OSDI26\|Seer]] | **直接构建其上的全局 KV 池基底** | Mooncake 式 DRAM + SSD 分层、RDMA 传输的跨推理节点池 | chunk 级重调度会使 KV 全部重算，因此必须在 Mooncake 之上搭池；池占用预算不超过一半；池打满即退化为重 prefill（作者自述的最脆弱耦合点） |
| [[RollArt-OSDI26\|RollArt]] | **全新用法：跨集群权重中转 store** | Mooncake 0.3.7，按 **1 GB** 分桶推入 CPU 侧 store | 跨集群只需单向写一次，拉取走集群内高带宽链路；隐藏 **67–78%** 拉取开销，暴露开销 38.6–157.0 s → ≤**9.6 s**（32B），端到端 1.10–1.16× |
| [[OpenTela-OSDI26\|OpenTela]] | **方法学参照** | 16-token 哈希分桶的前缀共享分析 | 用于 HPC 联邦平台的 KV 复用统计，发现推理模型类负载前缀复用率 **>90%** |
| [[UEP-OSDI26\|UEP]] | 生态同系（Mooncake-EP） | — | 被列为 EP 通信与大模型部署的同一谱系 |
| [[Kairox-OSDI26\|Kairox]] | **适用域反例** | vLLM / Mooncake 均假设基座模型全量驻留 GPU | 消费级单机、神经元级 offload 场景下两套假设直接失效，故不作为对比对象 |

### 从「被集成的传输层」到「被对比的范式」

ATC 2026 对 Mooncake 的使用是**内向**的：[[Chorus-ATC26]] 直接把它当 RDMA 迁移引擎，[[Axon-ATC26]] 批判其全量聚合，[[ATP-ATC26]] 采其轨迹。OSDI 2026 则把问题推到范式层——[[EcoServe-OSDI26]] 给出的是完整反题（用时间维度上的角色切换完全消除 KV 传输），且附带了一条可直接复用的**带宽判据**：LLaMA-30B 在 8×A800 上做 Prefill 时 KV cache 生成速率就需 **39 GB/s** 出向，即至少 **400 Gbps** 网络才勉强满足（表 3），而这还是忽略 block 细粒度与拓扑复杂度的**理论下界**。

这恰好补上了 ATC 2026 遗留的空白：[[xMaaS-ATC26]] 用生产追踪说明「类似 PD 分离的部署集中于 >235B 模型与 4/8 卡高端同构交换域、占在线负载不足 10%」，但那是统计事实；OSDI 2026 把它变成**可推导的物理约束**——同一套 Mooncake 在 10–25 Gbps 以太网集群输给 PaDG **3.41×**，在 8×400 Gbps IB + NVLink 上只输 **1.24×**，并在 GQA（KV/compute 比更低）的 CodeLlama2-34B 上反超。两届会议的结论因此是**互相印证而非冲突**：Mooncake 的适用域由「KV 生成速率 ÷ 互联带宽」与「KV-to-compute 比」两个量共同封定。

### 角色横向扩张：从 KV 池到通用分布式对象 store

[[RollArt-OSDI26]] 把 Mooncake 0.3.7 用作**跨集群权重中转**的 CPU 侧 store（1 GB 分桶、单向写一次、推理 worker 按需异步拉取），隐藏 **67–78%** 的拉取开销。这是 ATC 2026 完全未出现的用法，且它反向松绑了 [[Axon-ATC26]] 的批判：Axon 指 Mooncake 需把远端 KV 全量聚合到单实例（LLaMA-7B BF16、33.5K 上下文需搬 **17.6 GB**），而权重是只读、可广播、无需按请求聚合的对象，因此「数据向计算移动」在这里恰好是最优解。同理，[[Seer-OSDI26]] 在它之上搭全局 KV 池，用「请求完成即释放 KV」而非 LRU，把 chunk 级重调度近似变成无状态操作——它同时也复现了 Axon 结论的镜像版本：**只要请求本身没有单请求延迟约束（RL rollout），池化收益就成立**。

### 未被解决的三处张力

- **测量口径的不对称**：EcoServe 为「缓解 Mooncake 带宽限制」而每节点只部署一实例（L20 上共 8 实例），这本身削弱了 Mooncake 的负载均衡能力；作者也注明其 prototype「仍在活跃开发」。因此 3.41× 不宜直接解读为范式优劣，而应读作「带宽不足时的上限」。
- **分层代价被计为免费**：Mooncake 把压力从 HBM 转移到网络与 DRAM。Seer 的每节点 **2 TB DRAM + 4 TB NVMe**、[[Strata-OSDI26]] 的 **1 TB pinned DRAM**、[[DirectKV-OSDI26]] 的不可换出 pinned host 内存，构成同一族未被计价的资源假设；[[ECHO-OSDI26]] 与 [[Strata-OSDI26]] 则分别证明 host 侧池 1.8M token（≈1000 GB）与 pin 住全部上下文在真实部署中已是常态上限。
- **语义前提被挑战**：[[Kairox-OSDI26]] 指出「基座模型全量驻留 GPU」是 vLLM/Mooncake 系的共同前提，在消费级与本地部署下直接失效。OSDI 2026 因此把 Mooncake 的适用域压缩为三个同时成立的条件：**集群内、基座常驻、有高速网络**。

---

## 关联页面

- 核心论文：[[Chorus-ATC26]]、[[Axon-ATC26]]、[[ATP-ATC26]]、[[CacheFS-ATC26]]
- OSDI 2026 相关：[[EcoServe-OSDI26]]、[[Strata-OSDI26]]、[[Seer-OSDI26]]、[[RollArt-OSDI26]]、[[BatchGen-OSDI26]]、[[UEP-OSDI26]]
- 相关概念：[[Disaggregated-Serving]]、[[KV-Cache]]、[[LLM-Serving]]、[[Model-Parallelism]]、[[RDMA]]、[[AI-Agent-Systems]]
