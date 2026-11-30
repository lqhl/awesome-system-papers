---
type: concept
title: 混合专家模型（MoE）系统优化
aliases: ["Mixture of Experts", "Mixture-of-Experts", "Expert Parallelism"]
tags: [moe, expert-parallelism, llm-serving, offloading, checkpointing, disaggregation, cpu-gpu-hybrid, expert-parallel-communication]
updated: 2026-11-30
---

# 混合专家模型（MoE）系统优化 (MoE)

混合专家模型（Mixture-of-Experts，MoE）通过稀疏条件计算（Sparse Conditional Computation）在保持单 token 激活计算量可控的同时，将模型总参数容量与表达能力扩展至数百 GB 乃至 TB 级。然而，参数规模与稀疏路由的组合在生产集群中引爆了一系列区别于 Dense 模型的系统性矛盾——从多卡显存刚性占用、HBM 访存扇出、卸载 I/O、多租户适配膨胀，到训练容错中的状态偏斜。基于 ATC 2026 的五篇代表性系统工作（[[xMaaS-ATC26]]、[[InfiniLoRA-ATC26]]、[[MoECatch-ATC26]]、[[ELDR-ATC26]]、[[MoE-Lego-ATC26]]），本页梳理 MoE 在现代 AI 基础设施中的问题版图、技术分类、跨系统张力与开放挑战。OSDI 2026 新增五篇（[[UEP-OSDI26]]、[[Wang-Hybrid-MoE-Serving-OSDI26]]、[[Kairox-OSDI26]]、[[Tessera-OSDI26]]、[[CoPilotIO-OSDI26]]），沿三条新轴展开：**EP 通信与硬件解绑**、**容量层外移到 CPU**、**训练侧异构层的流水线划分**。

---

## 一、问题空间：为什么 MoE 打破了 Dense 系统假设

在 [[xMaaS-ATC26]] 对超 10 万卡生产 MaaS 集群为期 6 个月（365.8M GPU-hours）的实证刻画中，MoE 模型展现出高度集中的资源杠杆效应：尽管 MoE 仅占全部 70.1K 个部署变体中的 1.4K 个（约 2%），却消耗了 **95.6M GPU-hours（约 26% 的集群总 GPU Time）**，单变体平均消耗约为 Dense 模型的 **18 倍**；同时约 **60%** 的 MoE 部署需要单实例超过 **400 GB** 显存的多卡配置（4 卡约占 50%、8 卡约占 20%，而约 90% 的 Dense 部署不超过 200 GB）（[[xMaaS-ATC26]] §6.5）。这种结构性差异使传统面向 Dense 模型的系统假设在四个关键维度上同时失效：

1. **「批量摊销」假设失效（Decode 阶段 Active-Expert Union 爆炸）**：Dense 模型在 Decode 阶段将全量 FFN 权重访存均摊到整个 batch；而 MoE 中若同批次请求路由至互不重合的专家，HBM 权重读取量随批次内**去重激活专家集合（active-expert union）**线性放大。[[ELDR-ATC26]] 在 AMD MI300X 上实测表明，固定 batch size 为 64 时，将 Qwen3-30B-A3B 每层激活专家数从 16 增至 128 会使单层 MoE 延迟暴增 **4.7×**（§3.1）。
2. **「轻量适配器」假设失效（专家维度放大多租户显存）**：在 [[Multi-LoRA-Serving]] 场景下，MoE 需为每个专家维护独立 LoRA 权重，导致单适配器显存占用随专家数量线性膨胀。在 rank=64 时，Llama3-8B 单 LoRA 仅占 0.21 GB，而 Mixtral-8x7B 增至 1.69 GB，128 专家的 Qwen3-30B-A3B 高达 **6.18 GB**（每 100 GB 仅能缓存 16 个适配器）（[[InfiniLoRA-ATC26]] §2.3）。
3. **「均匀状态演化」假设失效（长尾路由偏斜与混合冷热）**：MoE 门控路由在全局和局部均呈高度长尾分布——例如 Qwen3-MoE 中前 10% 的专家吸收绝大多数 token，后 50% 贡献极微（[[MoE-Lego-ATC26]] §2.1）。在训练侧，专家及优化器状态占据超过 **90%** 的检查点字节数，但绝大多数冷专家在多个检查点间隔内参数几乎不变，全量持久化将稀缺存储带宽浪费在静止参数上（[[MoECatch-ATC26]] §3.1）；在推理卸载侧，均匀采样校准会导致冷专家敏感度退化为噪声，静态统一精度也无法兼顾 I/O 与质量（[[MoE-Lego-ATC26]] §2.1–§2.2）。
4. **「单卡/静态拓扑」假设失效（Expert Parallelism 引入空间耦合）**：无论是多卡部署（4/8 卡）、跨节点推理还是分布式训练，EP（Expert Parallelism）将不同专家切分至不同 rank，不仅引入跨卡 All-to-All 同步域约束，还将路由偏斜映射为各 EP rank 间的负载、显存与恢复时间不均（[[InfiniLoRA-ATC26]] §4.1、[[ELDR-ATC26]] §5、[[MoECatch-ATC26]] §5.5）。
5. **「GPU 与网卡垂直绑定、专家必须驻留 GPU」假设失效（OSDI 2026）**
   - **EP 通信在关键路径上且不可预计算**：可占前向 **43.6%**、端到端训练 **32%**、服务执行时间最高 **47%**；单 token 激活仅约 **7 KB**（FP8、hidden=7168），单 GPU 在 400G 下可达 **7 Mops/s**（[[UEP-OSDI26]] §2.1）。
   - **可移植性崩塌**：SOTA `DeepEP` 依赖 IBGDA 让 GPU 直写 NIC 门铃，要求 IB 类网卡 + GPUDirect RDMA + NVSHMEM，m 种 GPU × n 种 NIC 需 **O(m×n)** 适配；撰写时无法在 AWS EFA 与 AMD+Broadcom 上运行（[[UEP-OSDI26]] §2.3）。
   - **容量层经济性反转**：本地 MoE decode 的有效带宽仅 **221 GB/s**，约为双路 Xeon DDR5 标称总带宽的 **50%**（[[Wang-Hybrid-MoE-Serving-OSDI26]] §2.2.1）；DDR5 约 **USD 3/GB** vs HBM 约 **USD 30/GB**，使「专家放主机 DRAM」在低并发下重新具备吸引力。

---

## 二、核心机制与优化技术分类

围绕上述瓶颈，近期系统研究在 **集群调度、并发/存储解耦、表示与内存粒度下沉、EP 协同与稀疏容错** 五个维度形成了清晰的技术谱系：

| 维度 / 系统 | 目标场景 | 核心瓶颈定位 | 关键机制与粒度突破 | 代表性量化收益 |
|---|---|---|---|---|
| [[xMaaS-ATC26\|xMaaS]] | 超大规模生产集群实证 | 部署级资源浪费与架构/拓扑失配 | 集群—应用—模型三层刻画；揭示 PD 分离集中于 > 235B 大模型及 ASW 同构硬件域约束 | 覆盖 101,499 GPU；量化 MoE 占 26% GPU Time、单变体消耗为 Dense 约 18 倍 |
| [[ELDR-ATC26\|ELDR]] | PD 分离式多卡推理 | Decode 批内去重专家过多导致 HBM 访存膨胀 | `Count·IDF` + 层掩码专家签名；KV 块共索引 `int8` 签名缓存；Hungarian 均衡聚类 + 局部性带路由（$\tau=0.1$）；Per-decoder 专属 EP 排布 | 8P16D 降 P50 TPOT **5.4–14.5%**；40 卡 235B（TP=4/EP=4）降 P50 TPOT **2.7–4.3%** |
| [[InfiniLoRA-ATC26\|InfiniLoRA]] | 解耦式多 LoRA MoE 服务 | 专家数放大 LoRA 显存，Scale-up/out 皆受阻 | 仅解耦 MoE FFN LoRA 至专用 Server；$EP_x\text{--}PP_y$ 层间交错混合并行；双层流水线重叠；IBGDA 双端 Push RDMA + 分层交错按需预取 | 可服务请求率较 S-LoRA 提升 **3.05×**，SLO 达标率升 **54.0%**，总吞吐升 **7.3%** |
| [[MoE-Lego-ATC26\|MoE-Lego]] | 显存受限专家卸载推理 | PCIe/SSD I/O 主导延迟与紧缩量化升级重传两难 | 路由对齐校准 + 嵌套位平面（Bitplane）表示；残差 Lookahead 预取与 RQA 动态配额；真降级保留分缓存；CUDA VMM + GPU 精度桶融合核 | A100/4090 较最强基线获 **3.72×** Prefill 与 **2.83×** Decode 加速；动态切换吞吐超 GPTQ **2.63–9.76×** |
| [[MoECatch-ATC26\|MoECatch]] | 大规模 MoE 分布式训练容错 | 专家占检查点 > 90% 且路由偏斜导致存储带宽浪费 | AGES（本地零通信路由计数 $D^c$ + 老化阈值 $\Gamma$）；VCU 混合版本冻结主干/Router 重放追赶 + 异步优化器预取 + `MaxReplayBatch` | 检查点频率升至 **1.58–2.50×**；故障浪费时间降 **14.19–22.86%**；归一化 $L_2$ 偏差 $\leq 0.001\%$ |

### 1. 激活局部性与路由协同（集群 $\leftrightarrow$ 单机 $\leftrightarrow$ EP Rank）
- **请求级局部性聚合**：[[ELDR-ATC26]] 证明同一任务域或语种的请求激活高度重合的专家子集，且单请求 Prefill 激活分布可高度预测其 Decode 专家使用（皮尔逊相关均值 0.69）。通过在 PD 交接时刻做**无损跨 Worker 路由**，可在不修改任何门控权重或精度前提下削减 22.0% 的每步激活专家数。
- **集群路由与 EP 排布协同**：[[ELDR-ATC26]] 进一步将集群级聚类质心与单解码器内部的 EP 放置耦合——基于每个质心簇的期望激活频次，为每个 `(decoder, layer)` 定制专属的贪心均衡 EP rank 放置（借鉴 [[METRO]]），使不同领域的 Decode Worker 在物理专家分片上也匹配其流量轮廓。

### 2. 存储/计算解耦与混合并行（Disaggregation & Hybrid Parallelism）
- **仅解耦稀疏热点、保留稠密主干**：[[InfiniLoRA-ATC26]] 并未将全部 LoRA 或基座拆散，而是精准针对参数随专家数膨胀的 **MoE 专家 FFN（gate/up/down 投影）** 实施远程 LoRA 解耦，而保留 Attention 相关层在本地，利用 MoE 基座较长的 GEMM 窗口通过双层流水线掩盖远程通信（HBM 4 TB/s 读专家权重慢于跨节点 50 GB/s 传激活）。
- **$EP_x\text{--}PP_y$ 层间交错映射**：针对 LoRA Server 端的 $m$ 张 GPU，[[InfiniLoRA-ATC26]] 对比了 DP、PP、EP 后提出层间交错的 $EP_x\text{--}PP_y$（$x \times y = m$，默认 $x$ 取单节点内 GPU 数）：既把每层同步域收敛在节点内 NVLink 域，又让相邻层分布在不同流水线组，使冷启动加载可并发压满多条 PCIe 5.0 链路（§4.1）。

### 3. 表示粒度下沉：从「整专家」到「位平面（Bitplane）」
- **增量升级与零回写真降级**：[[MoE-Lego-ATC26]] 指出传统紧缩格式（如 GPTQ/AWQ）在动态精度卸载中面临“驻留多副本（+50% 显存）或全量重传”的物理两难。通过构建嵌套位平面（MSB 到 LSB 连续平面）配合 CUDA VMM 非连续物理页映射，精度升档仅需按需增量拉取扩展平面，显存回收时则优先执行**真降级（True Demotion）**——直接释放尾部扩展平面、保留基础平面以供低精度执行及后续快速升级，彻底消除 PCIe 写回开销。
- **执行侧精简**：为防止动态多精度导致碎核函数启动爆炸，[[MoE-Lego-ATC26]] 在 GPU 端用前缀和构建**精度桶（Precision Buckets）**，批内同一专家取最高请求精度，使核函数启动数仅随**活跃精度档位数**而非活跃专家数增长。

### 4. 稀疏状态管理：混合版本持久化与版本追赶
- **零前向通信的紧迫度追踪**：[[MoECatch-ATC26]] 在各 EP rank 本地仅维护 $O(|\mathcal{L}||\mathcal{T}|)$ 的累积路由 token 数 $D^c$ 与连续跳过次数 $D^p$，仅在检查点选择瞬间同步，以几乎零运行期开销识别高价值热专家，并用老化阈值 $\Gamma$ 防止冷专家饿死。
- **以重放换带宽的恢复语义**：面对部分持久化产生的**混合版本检查点**，[[MoECatch-ATC26]] 在恢复期冻结主干、Router 与已对齐专家，仅为陈旧专家维持梯度与优化器状态，并借此动态放大 `MaxReplayBatch`、将慢速对象存储加载重叠在重放窗口之下，以确定性数据重放换取检查点频率与恢复速度的双重提升。

### 5. 通信可移植性：让 EP 脱离 IBGDA（OSDI 2026）
- **[[UEP-OSDI26]]**：GPU 只写 128-bit 命令，每 GPU 最多 4 个绑核 CPU 线程代为 post GPUDirect RDMA，载荷仍在显存；用 immediate data 在接收侧软件模拟栅栏/顺序，摆脱 NVSHMEM 与硬件 atomic，适配成本从 O(m×n) 降到 O(m)（移植 AMD + EFA 仅 **3 人月**）。EP=32 下 Qwen3-235B-A22B-FP8 吞吐 62K vs NCCL 44K（**+40%**），训练 TFLOPS 超 RCCL **7–36%**；代价是 PCIe 小消息延迟略高于 DeepEP。
- **[[UCCL-Tran-OSDI26]]**：把 CC、丢包恢复与多路径搬到主机 CPU 用户态，256 QP 多路径 + 32 KB 控制合并；CX_ETH 上 all-to-all 提升 **1.79–4.54×**、DeepSeek-V2-Lite 训练 **+7.5%**。但它假设包基本为 MTU 大小，与 EP 的 **7 KB** token 冲突，且大规模 MoE 只用 trace 仿真。

### 6. 容量层外移：把专家放到 CPU 侧（OSDI 2026）
- **[[Wang-Hybrid-MoE-Serving-OSDI26]]**：针对质量、prefill、decode、并发四个缺口，用 **SLP** 把专家权重按子层流式搬入 GPU（DeepSeek-V3 有 **44.5K** 个 FP8 张量，靠共享环形缓冲避免分配风暴），decode 用 AVX-512 FP8 GEMV（**947 GB/s**）；**SmallEP** 先 All-Gather token 再本地 gating，使峰值每链路带宽在 $S \le A$ 时低于标准 EP（后者在 CP2+EP2 下 dispatch+combine 占层时间 **31%**）。完整 FP8 DeepSeek-R1 在 1.15 TB DDR5 + 2×RTX 5090 上 **21.5 tok/s**、prefill 可在 30 s 内处理 **45K token**；Q4_K_M 下 **28 tok/s**，约为 KTransformers 的 **1.25×**。
- **[[Kairox-OSDI26]]**：神经元级在线再平衡——相邻层预测（隐状态余弦相似度约 **98%**）把 I/O 藏进 CPU 计算，TAM 动量缓存过滤一次性热点，较 llama.cpp 最高 **7.53×**。它证明静态 hot/cold 在语义漂移下失效（PowerInfer batch 1→20 时 CPU 时延 102.8→551.7 ms），但不处理 expert routing，与专家级方案正交。
- **[[CoPilotIO-OSDI26]]**：SQ 留 GPU、CQ 放主机内存；压满 PCIe 所需 SM 从 **>72** 降到 **24**，FlashMoE 专家卸载（2048 专家、64 GB 落盘）取得 **1.44×**。

### 7. 训练侧：异构层组合下的流水线划分（OSDI 2026）
- **[[Tessera-OSDI26]]**：Qwen3-Next 每 4 层按 3:1 交错 GDN 与 full attention、每层后接 TopK=10/512 的 MoE，使 2-stage 划分产生 **8 种 overlap pair**，串行均衡划分的瓶颈代价比重叠感知划分高 **1.14×**。先实测每个 pair 再做 MILP 划分；MFU **+20%–33%**、万亿 Qwen3-XL 达 **39.0%**。稳态 EP 暴露在 -L 上仅 **4.7%**，在专家更小、GEMM 更短的 -M 上达 **18.2%**——**收益随算通比缩放**。
- **[[RollArt-OSDI26]]**：MoE 的阶段级 PD 分离达 **1.11×/1.21×**（dense 仅 1.03×/1.05×）；生产数百 B MoE RL（3,000+ GPU）中仅调训练:生成配比与 MoE prefix caching 即取得 **1.66×** 端到端加速。

---

## 三、跨论文对比：共识、演进与系统张力

尽管 ATC 2026 的五篇论文分别立足实证刻画、服务路由、多租户适配、单机卸载与训练容错，它们在底层机制上形成了高度呼应，同时也暴露出深刻的设计权衡与互斥张力：

### 1. 共识与相互印证
- **离线统计先验与运行时反馈的结合**：[[ELDR-ATC26]]（离线校准 IDF 权重与层掩码 + 1 秒级在线重拟合质心）、[[MoE-Lego-ATC26]]（离线路由校准 + 运行时 lookahead）与 [[MoECatch-ATC26]]（静态预算 $\beta$/老化阈值 $\Gamma$ + 动态路由计数 $D^c$）不约而同地采用「**离线结构校准 + 在线轻量化跟踪**」的双层控制面，既规避了纯在线冷启动震荡，又抑制了静态策略在分布漂移下的失效。
- **通信与加载必须隐藏在计算/重放关键路径之下**：[[InfiniLoRA-ATC26]] 将远程 RDMA 藏在 MoE FFN 计算下；[[MoECatch-ATC26]] 将优化器预取藏在 VCU 重放窗口下（$\beta=1/4$ 时因重放溢出加载窗口导致浪费时间回升，§5.4）；[[MoE-Lego-ATC26]] 用残差 lookahead 预取隐藏 PCIe 传输；[[xMaaS-ATC26]] §5.3 亦观察到生产引擎以异步 KV 传输实现重叠。
- **MoE 优化的收益与模型规模/并行度深度绑定**：[[xMaaS-ATC26]] 指出生产中 PD 分离由 > 235B 模型主导；而 [[ELDR-ATC26]] 实证揭示，当模型从单卡 TP=1 扩展至 40 卡 Qwen3-235B-A22B（TP=4/EP=4）时，跨卡 All-to-All 通信与权重分片摊薄了单卡 HBM 权重读取占比，使 P50 TPOT 收益从 **5.4–14.5%** 收敛至 **2.7–4.3%**（§6.3）。

### 2. 显式张力与潜在冲突
- **「局部性聚拢」vs.「EP 负载均衡」的根本矛盾**：
  - 在推理路由侧，[[ELDR-ATC26]] 通过聚拢同类请求故意制造**批内专家热点重合**以压低 HBM 访存，但不得不引入 Hungarian 均衡聚类与局部性带（$\tau=0.1$）防止热门领域压垮非 MoE（Attention/Norm）计算与 P99 尾延迟（在重度长尾如 GPT-OSS-120B Language 上仍存在 1.2–2.3% 的 P99 张力，§6.1–§6.2）。
  - 在训练恢复侧，[[MoECatch-ATC26]] 暴露出同一问题的镜像面：AGES 按层贪心保护热专家而未约束 EP rank 间均衡，导致陈旧冷专家可能聚集于少数 EP rank，使该 rank 在 VCU 恢复期承受过高的优化器与梯度显存压力，从而拉低整个集群的 `MaxReplayBatch`（§5.5）。未来需要像 [[ELDR-ATC26]] §5 协同放置那样，将 EP 空间均衡纳入检查点预算约束。
- **「独立池化解耦」vs.「生产硬件同构域与通信重叠边界」**：
  - [[InfiniLoRA-ATC26]] 依赖 GPU 直连每卡 400 Gb/s NIC 与 IBGDA 单边 Push 实现无感解耦，一旦脱离高配网卡或并发上升，控制面与传输可能重回关键路径；[[xMaaS-ATC26]] §7.3 也提醒生产集群常以接入交换机（ASW）为界划分同构 GPU 域，跨 ASW 解耦受制于带宽与运维复杂度。
- **「精细粒度管理」vs.「系统开销与底层的物理粒度约束」**：
  - [[MoE-Lego-ATC26]] 通过位平面将缓存回收粒度从 MB/百 MB 级整专家拆细至比特平面，但底层 CUDA VMM 物理页分配通常处于兆字节粒度——对于单专家本就极小的模型（如 Qwen3-MoE 4-bit 下单专家仅 2.36 MB，单位平面不足 0.6 MB），按单平面释放能否真正无损耗回收物理页存在粒度摩擦（§6.1.2）。相反，[[ELDR-ATC26]] 将元数据锚定在 KV Cache 块（每块不超过 6 KiB），复用现有生命周期管理。
- **「请求级无损调度」vs.「token 级近似精度降级」的互补与边界**：
  - [[ELDR-ATC26]] 坚持严格无损（不改权重、不改门控），在同质负载下收益收敛至 1.5%；[[MoE-Lego-ATC26]] 保持路由不变但按 token 分配 4/6/8-bit 精度（PPL 甚至优于静态 6-bit），代价是校准与在线补偿复杂度。两类方法分别主攻「**显存常驻的 HBM 带宽墙**」与「**显存受限的 PCIe/SSD 容量墙**」，可正交组合。

### 3. OSDI 2026 的印证、演进与反转
**印证**：[[ELDR-ATC26]] 的「批内激活专家并集决定 decode 成本」在 [[Wang-Hybrid-MoE-Serving-OSDI26]] 复现——batched decode 使每请求速度在 batch=2 时降 **21.7%**，KTransformers 降 **40.0%**；[[xMaaS-ATC26]] 的「MoE 单变体需 >400 GB 显存」也解释了 Wang 为何动用 1.15 TB 主机 DRAM。

**演进**：ATC 2026 的五篇都假设专家驻留 GPU（或 GPU+PCIe），OSDI 2026 把边界推到三处——通信可移植（UEP 的 O(m) 适配）、容量层外移（Wang/Kairox/CoPilotIO）、训练侧异构层（Tessera/RollArt）。其中 [[UEP-OSDI26]] 解除了 [[ELDR-ATC26]]/[[Chorus-ATC26]] 隐含依赖的「IBGDA + 同构高端网卡」前提。

**反转与冲突**：(a) [[MoE-Lego-ATC26]] 用位平面 + 真降级在 GPU 内压缩，Wang 则用主机 DRAM 保原始 FP8——两者针对不同的容量墙（24 GB 消费卡 vs 1.15 TB 服务器），且 Wang 的「commodity」措辞与其 1228 GB/s 顶配内存子系统有张力；(b) [[ELDR-ATC26]] 把同域请求聚拢以压低激活专家并集，SmallEP 反而先 All-Gather 全部 token 再本地裁剪，方向相反，且仅当 $S \le A$ 时占优；(c) [[UCCL-Tran-OSDI26]] 的 32 KB 控制合并与 [[UEP-OSDI26]] 的 7 KB token 互相制约——「EP 通信已解决」在跨厂商、EP=64/128 的小消息场景下仍不成立。

---

## 四、开放挑战与未来方向

综合五篇工作揭示的边界，MoE 系统优化仍有若干关键问题亟待突破：

1. **自适应闭环控制面取代静态离线超参**：[[ELDR-ATC26]] 的 IDF 权重、层掩码、$\tau=0.1$ 与 EP 排布，[[InfiniLoRA-ATC26]] 的 $EP_x\text{--}PP_y$ 划分，[[MoE-Lego-ATC26]] 的 RQA 配额与保留分权重，以及 [[MoECatch-ATC26]] 的持久化比例 $\beta$，均高度依赖离线校准。在多租户突发流量与长上下文波动下，亟需基于队列深度、PCIe/RDMA 拥塞与尾延迟反馈的在线闭环。
2. **长输出与流式场景下的路由/恢复漂移**：[[ELDR-ATC26]] 的端到端评估截断于 512 tokens，而长 CoT 或多轮 Agent 对话的解码后期专家分布可能脱离 Prefill 签名，需要 [[STAR]] 式的解码期无损迁移；[[MoECatch-ATC26]] 的确定性重放在流式 RL 数据管线中也面临可重现性挑战。
3. **多维混合并行与异构拓扑下的全栈耦合**：[[MoE-Lego-ATC26]] 尚未验证多卡 EP All-to-All 与 PCIe 位平面预取的带宽竞争；[[MoECatch-ATC26]] 尚未实测跨节点 PP/TP/EP 混布下 VCU 异步预取与 EP 均衡预算的协同；[[InfiniLoRA-ATC26]] 的 Prefill 与 Decode 共享 LoRA Server 尚未完整并入 PD 分离集群。此外，[[xMaaS-ATC26]] 指出 Top-30 模型与 30 种 GPU 型号的部署覆盖率仅 **53.4%**，打通 MoE 算子生成、异构显存池化与 EP 拓扑感知调度仍是落地关键。

---

## 关联页面
- **核心论文（ATC 2026）**：[[xMaaS-ATC26]]、[[InfiniLoRA-ATC26]]、[[MoECatch-ATC26]]、[[ELDR-ATC26]]、[[MoE-Lego-ATC26]]
- **核心论文（OSDI 2026）**：[[UEP-OSDI26]]、[[Wang-Hybrid-MoE-Serving-OSDI26]]、[[Kairox-OSDI26]]、[[Tessera-OSDI26]]、[[CoPilotIO-OSDI26]]、[[RollArt-OSDI26]]
- **相关系统与前驱**：[[METRO]]、[[S-LoRA]]、[[Punica]]、[[vLLM]]、[[SGLang]]、[[MoC-System]]、[[MoEvement]]、[[MoE-Infinity]]、[[MoE-APEX]]
- **关联概念**：[[KV-Cache]]、[[Disaggregated-Serving]]、[[Multi-LoRA-Serving]]、[[Expert-Offloading]]
