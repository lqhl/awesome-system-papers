---
type: concept
title: 分离式推理服务（PD Disaggregation）
aliases: ["Disaggregated Serving", "PD Disaggregation", "Prefill-Decode Disaggregation"]
tags: [llm-serving, disaggregated-serving, pd-disaggregation, kv-cache, scheduling, moe, multimodal-llm, pipeline-parallelism, commodity-cluster]
updated: 2026-11-30
---

# 分离式推理服务（PD Disaggregation） (Disaggregated-Serving)

**分离式推理服务（Disaggregated Serving）** 旨在通过将大模型推理中资源需求与延迟约束迥异的计算阶段或模型组件拆分至独立资源池，消除阶段间干扰并实现并行度、硬件选型与容量的独立扩缩。围绕经典 Prefill–Decode（PD）分离（如 `DistServe`、`Splitwise`、`Mooncake` 确立的 $xPyD$ 架构），ATC 2026 的七篇研究一方面在生产级实证与多模态场景中划定了其真实适用边界，另一方面将分离范式进一步拓展至动态配比调度、跨异构链路同态 KV 压缩、GPU–CPU 协同解码、解耦式多 LoRA 服务以及 MoE 专家局部性感知路由。

OSDI 2026 把这条边界重新算了一遍，结论更保守：[[EcoServe-OSDI26]] 用「不搬 KV、只在时间维度分离」的 **PaDG** 同时击败 NoDG 与 FuDG；[[Hwang-PipelineServing-OSDI26]] 在 PCIe 节点上让 PP 反超 TP；[[BatchGen-OSDI26]] 用「序列协程」论证 PD 分离连 P/D 比例都不值得搜。三者把「阶段该不该拆」压缩成一个**带宽 / 容量 / SLO 三元约束**问题。

---

## 一、问题空间与演进动因

在单体共置（PD-collocated）服务中，自回归推理的两个核心阶段存在结构性冲突：
1. **阶段资源画像背离**：Prefill 阶段并行处理完整提示词，属**算力受限（compute-bound）**，主导首字延迟（TTFT）；Decode 阶段逐 Token 生成并长期钉住 [[KV-Cache]]，属**显存带宽与容量受限（memory-bound）**，主导生成间隔（TBT / TPOT）。[[xMaaS-ATC26]] 对超 10 万卡生产集群的 6 个月追踪证实，在线 PD 分离实例中 Decode 的 SM 利用率显著高于 Prefill，且 Decode 的 KV Cache 实际占用率达 **30%–60%**，而 Prefill 峰值仅 **约 7%**。
2. **队头阻塞与静态切分失配**：长上下文或长推理请求不仅在共置时阻塞短请求，即便采用传统静态 PD 分离，也会因真实负载的剧烈时变而失效——[[ATP-ATC26]] 显示在 1500 秒 Agent 轨迹下静态切分仍有 **20.7%** 的时间发生阶段性过载；[[xMaaS-ATC26]] 更观测到生产应用中 P/D GPU Time 配比从 **1:10 到 10:1** 高度分化（1:1 仅占约 20%）。
3. **分离引入的新瓶颈与分离泛化**：阶段拆分解除了算力与显存干扰，却引入了**跨节点 KV 传输开销**（[[HACK-ATC26]] 指出低带宽云实例上 KV 传输最高占 JCT 的 **42.2%**）、**Decode 路由失明**（[[ELDR-ATC26]] 指出传统负载均衡忽略 MoE 批内激活专家并集膨胀）、**中等规模碎片化陷阱**（[[RPS-Serve-ATC26]]），以及向 **CPU 池**（[[Chorus-ATC26]]）和 **LoRA 适配器**（[[InfiniLoRA-ATC26]]）继续解耦的新需求。
4. **搬运成本与配置搜索成本的「双重分离税」**：[[EcoServe-OSDI26]] 表 3 给出物理下界——LLaMA-30B 在 8×A800 上 Prefill 时 KV 生成速率即需 **39 GB/s 出向带宽**（≈400 Gbps），而商品集群只有 10–25 Gbps；[[BatchGen-OSDI26]] 则量化第二重税：128×H20 上 7 种 P/D 比例性能差 **3.6×**。ATC 的 [[xMaaS-ATC26]] 只把这两项定性为「运维复杂度」。

---

## 二、核心机制与技术分类学

### 1. 生产实证边界与反例校准
**对 ATC 的定位：印证。** OSDI 2026 在两套完全不同的基础设施上复现了同一组边界条件：小模型/中等规模不宜物理分离，模型与网络规模决定了分离收益。
- **大规模生产适用边界（[[xMaaS-ATC26]]）**：基于 101,499 块 GPU、365.8M GPU-hours 的追踪，PD 分离仅覆盖 477 个在线应用（14.4M GPU-hours，占在线不足 **10%**），且高度集中于 **大于 235B 参数的模型**与 4/8 卡高端实例；在线服务主力（133.6M GPU-hours）仍为 PD 混部，核心制约是接入交换机（ASW）域内 GPU 同构与低并发下难以摊销的运维复杂度。
- **中等规模多模态反例（[[RPS-Serve-ATC26]]）**：MLLM 将视觉编码与 LLM Prefill/Decode 拆至独立 GPU（4× H100 上 `2E + 2P/D`）会导致跨阶段算力无法共享，GPU 空闲率高达 **60%–80%**，在 LLaVA-72B 上归一化延迟反而恶化最多 **50%**；保留共享池并以准入聚类（Rocks / Pebbles / Sand）、带压老化优先级与 [[Chunked-Prefill]] 穿插，可维持 **1%–15%** 低空闲率，相比 `ModServe` 平均提升 GPU 利用率 **65%**、TTFT 降低最高 **9.3×**。

### 2. 负载自适应 PD 配比与异构 TP 调度
- **快慢双路径与无迁移排空（[[ATP-ATC26]]）**：针对中小规模集群中不同长度请求对张量并行（TP）度与 P/D 配比的动态需求，ATP 放弃运行时动态重组 TP 通信域，改为在执行层维持**固定 TP 度的异构实例池**，在调度层实现两级自适应：
  - **快路径**：用统一放置框架（LogSumExp 池前沿代价 + 单侧二次 SLO 风险惩罚）自动将短 Prefill 路由至小 TP、长 Prefill 与长上下文 Decode 路由至大 TP（单次决策耗时 **94–310 µs**）。
  - **慢路径**：采用**无迁移排空（drain）**机制转换实例角色。因实测 D→P 排空中位延迟达 **15.62 s**（P→D 为 **2.62 s**），ATP 利用在途及排队中的长 Prefill 请求（如 $\ge 8\text{K}$ tokens）构建前瞻性 Decoding 风险信号，将未来 30 秒需求预测相关性从 **0.747–0.748** 提升至 **0.895–0.901**，在多套测试床上取得 `DistServe` **2.07×** 与 `LoongServe` **2.27×** 的平均可持续 Goodput。

### 3. 跨节点 KV 传输与同态压缩协同
- **分层流水重叠 vs. 低带宽异构链路瓶颈**：[[xMaaS-ATC26]] 在生产级应用中观察到，若采用逐层异步流水化 KV 传输，通信与后续层计算重叠后仅剩余尾延迟暴露于端到端开销；但 [[HACK-ATC26]] 指出，当 Prefill 部署在低互联带宽的廉价实例（如 AWS V100 10 Gbps 或 A10G/L4/T4 40–50 Gbps，相对 Decode 端 A100 的 400 Gbps）时，传输时间远超计算，使流水线失效。
- **全生命周期同态压缩（[[HACK-ATC26]]）**：存储型量化（`CacheGen`、`KVQuant`）虽缩减传输，却在 Decode 每步强制反量化回 BF16，引入 **17.2%–37.9%** JCT 的周期性计算惩罚。HACK 将 KV 在生成、传输、存储与注意力矩阵乘全周期保持为**非对称 INT2**（临时 $Q, P$ 用 INT8），以**累加消除（SE）**（预存分区整数和，仅占 **2.2%–2.7%** 显存）与**末块重量化消除（RQE）**（未满块保留 BF16 缓冲，占 **0.24%–0.51%** 显存）消除反量化，配合融合 Triton 内核将平均 JCT 较 BF16 降低 **59.3%–70.9%**、较 `CacheGen`/`KVQuant` 降低 **37.4%–52.3%**，Decode 峰值显存从 93.7% 压至 **51.4%–63.0%**。

### 4. 超越纯 GPU PD 的多维分离架构
- **面向长尾解码的 GPU–CPU 异构分离（[[Chorus-ATC26]]）**：在 `Prefill GPU + Decode GPU` 之上增设分布式 **Intel AMX Decode CPU 组**，克服算子级 CPU 卸载因每步同步引发 **196.3%–215.9%** $p_{99}$ 停顿的缺陷。系统在 Decode GPU 触发 KV 高水位时，经 `Mooncake` over RDMA 将精选长请求的 KV **一次性单向迁移**至多机 TP AMX 组解码（不回迁），配合自适应空分复用注意力、受保护 MoE 专家融合与流水化 `ACAR` AllReduce，峰值 Goodput 较纯 GPU `SGLang` 提升 **1.07–1.26×**（平均 **1.17×**），较 `KTransformers` 提升 **89.7%–428.5%**。
- **面向多租户 MoE 的适配器解耦（[[InfiniLoRA-ATC26]]）**：MoE 下单个 LoRA 随专家数线性膨胀（Qwen3-30B-A3B 单适配器 **6.18 GB**），基座、KV 与 LoRA 紧耦合会挤占缓存。InfiniLoRA 将 LoRA 存储与计算分离至无基座状态的专用 **LoRA Server**，采用层间交错的 $EP_x\text{--}PP_y$ 布局、IBGDA 双端 Push 单边 RDMA 与双层流水线（将远程通信隐藏于基座 MoE GEMM 之下），同 GPU 预算下请求率较 `S-LoRA` 提升 **3.05×**、LoRA SLO 达标率提升 **54.0%**。

### 5. 分离式 MoE 解码侧局部性感知路由
- **Prefill 签名驱动的 Decode 路由（[[ELDR-ATC26]]）**：MoE Decode 延迟由批内请求激活的**去重专家并集大小**决定（激活专家数 16→128 使单层延迟暴增 **4.7×**）。ELDR 在 P–D 交接时以离散专家激活计数 × IDF 加权 × 贪心层掩码 × L2 归一化构建专家签名（与真实 Decode 激活秩相关性 $\rho$ 达 **0.764** 以上），并用 PagedAttention KV 块缓存做零重算签名合成以兼容 Prefix Caching；调度器以 **Hungarian 均衡 $K$-means**（每秒在线重拟合）与**局部性带路由**（$\sigma_k \ge \sigma^* - \tau$，$\tau=0.1$）折中专家重叠与实时并发，相对 Round-Robin 降低 P50 TPOT **8.6%–14.5%**（Task）/ **5.4%–9.8%**（Language），每步激活专家数减少 **22.0%**。

### 6. OSDI 2026 的三条替代路线
**对 ATC 的定位：演进（时间/并行/序列三种新分离轴）+ 冲突（BatchGen 否定阶段拆分）。** ATC 的框架是「物理分离 vs 共享池」，OSDI 2026 给出三种不按实例切角色的解法：
- **时间（[[EcoServe-OSDI26]]，PaDG）**：同实例分时扮演 P/D，KV 全程本地，多实例 Prefill 窗口循环错峰以保证随时可接纳新请求（§3.1）。32-GPU L20（10 Gbps 以太网）上相对 vLLM / Sarathi / DistServe / Mooncake 的 goodput 为 **1.96× / 1.99× / 2.51× / 2.40×**（§4.2.1）。自述边界：7B/13B 用 NoDG，**30B–130B 是 PaDG 甜区**，更大模型或更紧 SLO 才需 FuDG（§5 表 5）——比 ATC 的「>235B 才分离」多切出中间地带。其「saved TPOT 借贷」用**均值**做判据（算法 1），与 P90/P99 口径有系统性偏差。
- **并行度（[[Hwang-PipelineServing-OSDI26]]）**：4×A100 PCIe 4.0 上 PP 反超 TP，气泡来自 P-P（长 2048 与 128 顺序发出约 **627 ms**）、P-D 与 D-D（batch 128→160 跳跃 **31%**）三类不平衡（§3.1）。真实 AzureConv trace 上 TP 仅 **1.9%** SLO 达成率、默认 chunk 的 PP 仅 **1.6%**，离线搜出的 PP_static 达 **92.5%**（§5.2.5）——与 [[ATP-ATC26]]「固定 TP 度」的前提直接冲突。
- **序列（[[BatchGen-OSDI26]]）**：PD 分离只把绑定粒度从序列放宽到阶段，未触及 MoE per-expert 批大小与长尾失衡（P99 输出为 P95 的 **3.78×**）。128×H20 上 7 种 P/D 比例差 **3.6×**（38.6 → 137.9 分钟），而不调比例的 BatchGen 比最优 4:4 快 **2.2×**（§6.4 表 6）——**与 `DistServe`/[[Mooncake]] 谱系及同届 [[ECHO-OSDI26]] 正面冲突**；可调和点是它面向离线 BCT、允许 KV 全量下沉主机。

### 7. 分离轴继续细分：单机双卡、器件级与平台级
- **单机双卡 PD（[[Wang-Hybrid-MoE-Serving-OSDI26]]）**：一卡 prefill、一卡 decode，共享同一份 DRAM 权重并经专家环形缓冲零拷贝复用（§3.3.2）；绕开跨节点 KV 传输，但 1P+2D 时 TTFT 仍涨 **18%**（§4.5）。
- **关闭条件（[[ECHO-OSDI26]]）**：建议 PD 分离，却在 prefill 实例关闭 KV 卸载——prefill 选中集合是各 token 独立选择的并集，且回写与 recall 争抢同一条 PCIe（§3）。
- **平台级（[[OpenTela-OSDI26]]）**：142 个模型跨 3 个 HPC 子集群服务 22 个月；其放置模拟器未建模 PD 分离与前缀缓存（§3.5），而生产推理前缀复用率 **>90%**（§7.2）。

---

## 三、跨论文对比与架构张力

| 维度 / 系统 | 分离边界与资源形态 | 跨组件交互 / 状态迁移机制 | 核心优化目标 | 适用前提与局限 |
|---|---|---|---|---|
| **[[ATP-ATC26]]** | 同构 GPU 上固定 TP 的 P / D 角色池 | 无 KV 迁移排空（P→D 2.62 s，D→P 15.62 s）+ 前瞻风险信号 | 时变长度下的联合 Goodput | 依赖静态 TP 组合；未整合前缀路由 |
| **[[HACK-ATC26]]** | 低带宽 Prefill GPU → 高端 Decode GPU | NCCL 直传 INT2 KV + 元数据（全周期同态计算） | 削减通信、显存与反量化 | 依赖 INT8 Tensor Core；短序列受限 |
| **[[Chorus-ATC26]]** | P GPU + D GPU + 分布式 AMX CPU 组 | KV 高水位时 RDMA 一次性单向迁移（不回迁） | 释放长尾 KV 占用的 HBM | 依赖高核数 AMX CPU；精度不对等 |
| **[[InfiniLoRA-ATC26]]** | 无基座 LLM 实例 ↔ 专用 LoRA Server | 每层 IBGDA Push 单边 RDMA + 双层流水线 | 打破 MoE 多 LoRA 显存耦合 | 仅解耦 MoE FFN；无运行时弹性 |
| **[[ELDR-ATC26]]** | $xPyD$ 下的 Decode Worker 集群 | 交接时附块粒度专家签名 + 局部性带放置 | 提高 MoE 专家权重 HBM 复用 | 输出截断 512 tokens；Long-CoT 未重路由 |
| **[[RPS-Serve-ATC26]]** | 批判并替代中小规模多模态 E+P/D 物理拆分 | 单一共享池内以 `Rocks/Pebbles/Sand` 分队列与 Chunked Prefill 穿插 | 消除多模态队头阻塞且保持高 GPU 利用率 | 评估限于 1–4 张 H100；超百卡跨节点场景分离架构优势仍存 |
| **[[xMaaS-ATC26]]** | 生产级实证（覆盖 PD 混部与分离） | 分层流水化异步 KV 传输掩盖网络延迟 | 揭示真实集群显存空转、P/D 偏斜与部署约束 | 特定云厂商 ASW 同构建网与保守预留策略对具体数值存在影响 |
| **[[EcoServe-OSDI26]]** | 同实例分时扮演 P / D（PaDG），实例间循环错峰 | 零 KV 迁移；saved TPOT 借贷 + TTFT/TPOT/显存三约束 | 商品以太网集群同时击败 NoDG 与 FuDG | 甜区 30B–130B；TPOT 判据用均值 |
| **[[Hwang-PipelineServing-OSDI26]]** | 单节点 PP 切层替代 TP，不拆阶段 | microbatch delay scheduling + 动态 chunk | 把 PP 气泡压到 SLO 之下 | 绑定 PCIe 4.0 / 4 卡；P99 TPOT 恶化 15% |
| **[[BatchGen-OSDI26]]** | 序列级协程池，主机内存为唯一真源 | YIELD / COMBINE / PARTITION / MIGRATE | 离线批处理的 BCT 最小化 | 依赖 2 TB 主机内存；>64 GPU 收益趋平 |
| **[[Wang-Hybrid-MoE-Serving-OSDI26]]** | 单机双卡 PD（一卡 P、一卡 D） | 共享 DRAM 权重 + 专家环形缓冲零拷贝 | 本地达到云端级 SLO | 权重仍走 PCIe；1P+2D 时 TTFT +18% |

### 关键设计张力与演进脉络
1. **「物理阶段分离」vs.「逻辑调度隔离」的规模拐点**：[[RPS-Serve-ATC26]] 与 [[xMaaS-ATC26]] 表明分离并非免费午餐——4 卡中小规模或小于 32B 场景中硬切分阶段池极易导致 **60%–80%** 算力空置；只有当模型足够大（[[xMaaS-ATC26]] 中 >235B）、节点池足够宽（[[ATP-ATC26]]、[[ELDR-ATC26]]），或存在显著资源维度失配（[[Chorus-ATC26]] 的 GPU HBM vs. 闲置 CPU DDR5、[[InfiniLoRA-ATC26]] 的百 GB 适配器工作集）时，分离收益才超越碎片化与通信代价。OSDI 2026 把曲线补成四段：**≤13B 用 NoDG**、**30B–130B 用 PaDG**、**跨节点才用 FuDG**、**离线批处理用序列协程**（[[BatchGen-OSDI26]] 在 64 卡平台上比最优 PD 配置快 2.2×）。EcoServe 与 RPS 并不矛盾：前者反对按实例切角色，后者反对按模态硬切分，共同指向**不要用静态物理边界购买隔离**。
2. **「集群拓扑同构约束」vs.「异构分离理想」**：学术工作常假定 P 与 D 可分别部署在算力/带宽配比不同的加速卡上，但 [[xMaaS-ATC26]] 指出 ASW 域内普遍同构，跨域异构组合面临带宽墙。对此 [[HACK-ATC26]] 从数据表示层用 INT2 同态压缩适应 10–50 Gbps 弱链路，[[Chorus-ATC26]] 转向同机房侧的 CPU 异构内存与 AMX 算力。
3. **「迁移代价规避」vs.「细粒度远程协同」的状态同步谱系**：[[ATP-ATC26]] 完全拒绝在线 KV 迁移，以 **2.62–15.62 s** 排空换零中断；[[Chorus-ATC26]] 限制每条请求**至多跨边界一次**；[[ELDR-ATC26]] 在交接时刻零迁移地一次性绑定 Worker；[[InfiniLoRA-ATC26]] 则用 **IBGDA 单边写 + 持久化内核 + 双层流水线**把**每层每步**的跨节点激活同步摊平于基座计算。
4. **Prefill 缓存局部性与 Decode 局部性的协同**：[[ATP-ATC26]] 未将 Prefix Caching 纳入放置模型，假定 Prefill 全量重算；[[ELDR-ATC26]] 则验证 Prefill 侧 PrefixHash 与 Decode 侧专家局部性路由互补，且块粒度签名可与 PagedAttention KV 块同生命周期共索引，几乎零额外开销。
5. **「不搬 / 压缩搬 / 零拷贝 / 分层搬」四条路线相撞**：[[EcoServe-OSDI26]] 用 39 GB/s 下界（≈400 Gbps）论证商品集群 FuDG 不可行；[[HACK-ATC26]] 用 INT2 同态压缩适配 10–50 Gbps；[[DirectKV-OSDI26]] 用 NVLink-C2C 900 GB/s + 零拷贝消掉 staging buffer；[[Strata-OSDI26]] 用 GPU 辅助 I/O 把 PCIe 持续带宽从 **40 提到 150 GB/s**。结论一致：**收益取决于互联带宽 / KV 体积比**，而非分离与否。
6. **配置搜索成本成为隐性开销**：Hwang 的最优 chunk 随负载在 512 / 256 / 1024 间漂移，BatchGen 的 7 种 P/D 比例差 3.6×，EcoServe 的 $N_l / N_u$ 需按 SLO 设定——反衬 [[ATP-ATC26]] 快慢双路径与 [[RPS-Serve-ATC26]] 聚类准入的可迁移性，也解释了 [[Zhang-SimpleScheduler-OSDI26]]「一次乘法」在路由层的吸引力。

---

## 四、开放挑战

1. **极端动态 P/D 比下的零浪费弹性伸缩**：如何在 [[xMaaS-ATC26]] 观测到的 **1:10 至 10:1** P/D 漂移与 D→P 长排空窗口（[[ATP-ATC26]] 中位 **15.62 s**）下，兼顾前缀局部性、ASW 网络约束与毫秒级突发吸收。
2. **不可知输出长度对前瞻调度与一次路由的冲击**：[[ATP-ATC26]] 的 Decoding 风险信号与 [[ELDR-ATC26]] 的 Decode 路由都依赖提示词特征预测后续阶段行为，[[RPS-Serve-ATC26]] 亦未对输出长度建模；Long-CoT 下仅靠 Prefill 特征或静态阈值极易失效。
3. **跨异构组件解耦的容错与组合复杂性**：PD 分离、GPU–CPU 协解码（[[Chorus-ATC26]]）、解耦 LoRA Server（[[InfiniLoRA-ATC26]]）与 INT2 压缩（[[HACK-ATC26]]）叠加时，静态故障域扩大、精度异构（BF16 / INT8 / FP8 / INT2）对生成质量的复合影响仍缺系统评估。
4. **「阶段内并行度 × 阶段间配比」的联合优化**：Hwang 只调 chunk / microbatch、ATP 只换角色、EcoServe 完全不搬 KV；尚无工作把 PP/TP/EP 选择、P/D 配比、chunk 与实例数放进同一在线决策——这正是 [[OpenTela-OSDI26]] 模拟器与 [[Murakkab-OSDI26]] MILP 都未覆盖的交叉维度。
5. **同一调度域内的带宽异构性**：真实集群混合 PCIe 商品节点与 IB 高端节点（[[OpenTela-OSDI26]] 三个子集群），需按节点带宽分别选择 PaDG / FuDG / 协程，并保持故障与扩缩容语义一致。
