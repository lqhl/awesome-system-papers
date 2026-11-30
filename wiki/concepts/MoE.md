---
type: concept
title: 混合专家模型（MoE）系统优化
aliases: ["Mixture of Experts", "Mixture-of-Experts", "Expert Parallelism"]
tags: [moe, expert-parallelism, llm-serving, offloading, checkpointing, disaggregation, cpu-gpu-hybrid, expert-parallel-communication, eplb, load-balance, fp8, cost-attribution]
updated: 2026-11-30
---

# 混合专家模型（MoE）系统优化 (MoE)

混合专家模型（Mixture-of-Experts，MoE）通过稀疏条件计算（Sparse Conditional Computation）在保持单 token 激活计算量可控的同时，将模型总参数容量与表达能力扩展至数百 GB 乃至 TB 级。然而，参数规模与稀疏路由的组合在生产集群中引爆了一系列区别于 Dense 模型的系统性矛盾——从多卡显存刚性占用、HBM 访存扇出、卸载 I/O、多租户适配膨胀，到训练容错中的状态偏斜。基于 ATC 2026 的五篇代表性系统工作（[[xMaaS-ATC26]]、[[InfiniLoRA-ATC26]]、[[MoECatch-ATC26]]、[[ELDR-ATC26]]、[[MoE-Lego-ATC26]]），本页梳理 MoE 在现代 AI 基础设施中的问题版图、技术分类、跨系统张力与开放挑战。OSDI 2026 的六篇（[[UEP-OSDI26]]、[[Wang-Hybrid-MoE-Serving-OSDI26]]、[[Kairox-OSDI26]]、[[Tessera-OSDI26]]、[[CoPilotIO-OSDI26]]、[[RollArt-OSDI26]]）沿三条新轴展开：**EP 通信与硬件解绑**、**容量层外移到 CPU**、**训练侧异构层的流水线划分**。

MLSys 2026 的十八篇把边界继续推向四个方向：**把「MoE 比同算力稠密模型慢多少」拆成可加税源**（[[MoE-Serving-Tax-MLSys26]]、[[ProfInfer-MLSys26]]、[[Charon-MLSys26]]）、**重选切分轴**（[[LayeredPrefill-MLSys26]] 的层轴、[[Pragmatic-PD-Disaggregation-MLSys26]] 的实例轴、[[PipelinedSharding-MLSys26]] 的亚层轴）、**在训练栈上消除物化与通信依赖**（[[MoEBlaze-MLSys26]]、[[FP8-Flow-MoE-MLSys26]]、[[FarSkip-Collective-MLSys26]]、[[Event-Tensor-MLSys26]]、[[Guard-MLSys26]]），以及**把配置空间变成可导航的**（[[NEST-MLSys26]]、[[PROMPTS-MLSys26]]、[[LLM-Deployment-Configurations-MLSys26]]、[[AXLearn-MLSys26]]）。它们共同的转向是：不再问「哪个 kernel 更快」，而问「这一次慢在哪个可以命名的物理量上」。

NSDI 2026 的三篇回到本页已有的三条轴，但都把一个看似静态的量改成了**逐迭代的运行时变量**：专家副本按前一迭代热度重排而优化器状态不动（[[Symi-NSDI26]]）、all-to-all 的时间线按本次流量矩阵重算（[[FAST-NSDI26]]）、检查点粒度从「整个状态」切到「可独立重放的算子」（[[MoEvement-NSDI26]]）。

---

## 一、问题空间：为什么 MoE 打破了 Dense 系统假设

在 [[xMaaS-ATC26]] 对超 10 万卡生产 MaaS 集群为期 6 个月（365.8M GPU-hours）的实证刻画中，MoE 模型展现出高度集中的资源杠杆效应：尽管 MoE 仅占全部 70.1K 个部署变体中的 1.4K 个（约 2%），却消耗了 **95.6M GPU-hours（约 26% 的集群总 GPU Time）**，单变体平均消耗约为 Dense 模型的 **18 倍**；同时约 **60%** 的 MoE 部署需要单实例超过 **400 GB** 显存的多卡配置（4 卡约占 50%、8 卡约占 20%，而约 90% 的 Dense 部署不超过 200 GB）（[[xMaaS-ATC26]] §6.5）。这种结构性差异使传统面向 Dense 模型的系统假设在七个关键维度上同时失效：

1. **「批量摊销」假设失效（Decode 阶段 Active-Expert Union 爆炸）**：Dense 模型在 Decode 阶段将全量 FFN 权重访存均摊到整个 batch；而 MoE 中若同批次请求路由至互不重合的专家，HBM 权重读取量随批次内**去重激活专家集合（active-expert union）**线性放大。[[ELDR-ATC26]] 在 AMD MI300X 上实测表明，固定 batch size 为 64 时，将 Qwen3-30B-A3B 每层激活专家数从 16 增至 128 会使单层 MoE 延迟暴增 **4.7×**（§3.1）。
2. **「轻量适配器」假设失效（专家维度放大多租户显存）**：在 Multi-LoRA-Serving 场景下，MoE 需为每个专家维护独立 LoRA 权重，导致单适配器显存占用随专家数量线性膨胀。在 rank=64 时，Llama3-8B 单 LoRA 仅占 0.21 GB，而 Mixtral-8x7B 增至 1.69 GB，128 专家的 Qwen3-30B-A3B 高达 **6.18 GB**（每 100 GB 仅能缓存 16 个适配器）（[[InfiniLoRA-ATC26]] §2.3）。
3. **「均匀状态演化」假设失效（长尾路由偏斜与混合冷热）**：MoE 门控路由在全局和局部均呈高度长尾分布——例如 Qwen3-MoE 中前 10% 的专家吸收绝大多数 token，后 50% 贡献极微（[[MoE-Lego-ATC26]] §2.1）。在训练侧，专家及优化器状态占据超过 **90%** 的检查点字节数，但绝大多数冷专家在多个检查点间隔内参数几乎不变，全量持久化将稀缺存储带宽浪费在静止参数上（[[MoECatch-ATC26]] §3.1）；在推理卸载侧，均匀采样校准会导致冷专家敏感度退化为噪声，静态统一精度也无法兼顾 I/O 与质量（[[MoE-Lego-ATC26]] §2.1–§2.2）。
4. **「单卡/静态拓扑」假设失效（Expert Parallelism 引入空间耦合）**：无论是多卡部署（4/8 卡）、跨节点推理还是分布式训练，EP（Expert Parallelism）将不同专家切分至不同 rank，不仅引入跨卡 All-to-All 同步域约束，还将路由偏斜映射为各 EP rank 间的负载、显存与恢复时间不均（[[InfiniLoRA-ATC26]] §4.1、[[ELDR-ATC26]] §5、[[MoECatch-ATC26]] §5.5）。
5. **「GPU 与网卡垂直绑定、专家必须驻留 GPU」假设失效（EP 通信与容量层的双硬约束）**
   - **EP 通信在关键路径上且不可预计算**：可占前向 **43.6%**、端到端训练 **32%**、服务执行时间最高 **47%**；单 token 激活仅约 **7 KB**（FP8、hidden=7168），单 GPU 在 400G 下可达 **7 Mops/s**（[[UEP-OSDI26]] §2.1）。
   - **可移植性崩塌**：SOTA `DeepEP` 依赖 IBGDA 让 GPU 直写 NIC 门铃，要求 IB 类网卡 + GPUDirect RDMA + NVSHMEM，m 种 GPU × n 种 NIC 需 **O(m×n)** 适配；撰写时无法在 AWS EFA 与 AMD+Broadcom 上运行（[[UEP-OSDI26]] §2.3）。
   - **容量层经济性反转**：本地 MoE decode 的有效带宽仅 **221 GB/s**，约为双路 Xeon DDR5 标称总带宽的 **50%**（[[Wang-Hybrid-MoE-Serving-OSDI26]] §2.2.1）；DDR5 约 **USD 3/GB** vs HBM 约 **USD 30/GB**，使「专家放主机 DRAM」在低并发下重新具备吸引力。
6. **「同每 token FLOP 即同成本」假设失效（税存在且税源分阶段反转）**：[[MoE-Serving-Tax-MLSys26]] 用 FLOP 对齐的稠密模型作参照——`DenseFA` 把每个 MoE 层换成中间维按 top-K 放大的稠密 FFN，`DensePA` 保留同等总参数量——实测相同每 token 算力下 MoE 端到端延迟差 **2–3×**；定价侧同样暴露落差，同等激活参数量的模型里 MoE 每 token 价格是稠密模型的 2.5–10 倍（图 1）。更关键的是**税源在阶段之间反转**：prefill 计算受限，税来自按专家切 batch 造成的算术强度下降与 padding/straggler（EP 下比均匀分布慢 **40–80%**）；decode 访存受限，税几乎全部来自「为很小的 batch 载入几乎全部专家权重」。于是**路由偏斜在 decode 反而有利**——单次迭代激活的专家集合越小，权重载入越少。
7. **「稀疏激活即省带宽」假设失效（服务调度把 MoE 推回访存受限区）**：[[LayeredPrefill-MLSys26]] 的微基准显示，输入固定 8192 token、chunk 取 512 时 MoE kernel 占预填运行时间一半以上，权重加载量与 chunk 大小近似成反比，chunk 升到 4096–8192 才让 MoE 不再是瓶颈；而 TBT 约束又禁止把 chunk 放大。作者用**稀疏性侵蚀**刻画这组夹击：为稳 TBT 必须放大每迭代批，而批量 128 时专家覆盖率约 **86%**、批量 64 仍不足 70%，几乎激活全部专家；同时 chunk 受限使落到每个专家上的 token 数远低于加速器 ridge point（**100–300 Op/B**）——Qwen3-30B-A3B 上 2048 token 的提示平均每专家只分到约 **128** 个 token，要转为计算受限需超过 8192 token。**权重被广泛激活却几乎不复用**，延迟与能耗随 chunk 数线性放大。

---

## 二、核心机制与优化技术分类

围绕上述瓶颈，下面的技术谱系按 **四族十二个维度** 组织：运行时路径（§1–§6：路由局部性、存储解耦、表示粒度、稀疏状态、通信原语、容量分层）、训练栈（§7–§8：流水线划分、物化与依赖消除）、成本与配置（§9–§11：税源归因、切分轴选择、配置导航）、以及跨域外溢（§12：稀疏条件计算的维度迁移）。表中先列横跨多族的代表系统：

| 维度 / 系统 | 目标场景 | 核心瓶颈定位 | 关键机制与粒度突破 | 代表性量化收益 |
|---|---|---|---|---|
| [[xMaaS-ATC26\|xMaaS]] | 超大规模生产集群实证 | 部署级资源浪费与架构/拓扑失配 | 集群—应用—模型三层刻画；揭示 PD 分离集中于 > 235B 大模型及 ASW 同构硬件域约束 | 覆盖 101,499 GPU；量化 MoE 占 26% GPU Time、单变体消耗为 Dense 约 18 倍 |
| [[ELDR-ATC26\|ELDR]] | PD 分离式多卡推理 | Decode 批内去重专家过多导致 HBM 访存膨胀 | `Count·IDF` + 层掩码专家签名；KV 块共索引 `int8` 签名缓存；Hungarian 均衡聚类 + 局部性带路由（$\tau=0.1$）；Per-decoder 专属 EP 排布 | 8P16D 降 P50 TPOT **5.4–14.5%**；40 卡 235B（TP=4/EP=4）降 P50 TPOT **2.7–4.3%** |
| [[InfiniLoRA-ATC26\|InfiniLoRA]] | 解耦式多 LoRA MoE 服务 | 专家数放大 LoRA 显存，Scale-up/out 皆受阻 | 仅解耦 MoE FFN LoRA 至专用 Server；$EP_x\text{--}PP_y$ 层间交错混合并行；双层流水线重叠；IBGDA 双端 Push RDMA + 分层交错按需预取 | 可服务请求率较 S-LoRA 提升 **3.05×**，SLO 达标率升 **54.0%**，总吞吐升 **7.3%** |
| [[MoE-Lego-ATC26\|MoE-Lego]] | 显存受限专家卸载推理 | PCIe/SSD I/O 主导延迟与紧缩量化升级重传两难 | 路由对齐校准 + 嵌套位平面（Bitplane）表示；残差 Lookahead 预取与 RQA 动态配额；真降级保留分缓存；CUDA VMM + GPU 精度桶融合核 | A100/4090 较最强基线获 **3.72×** Prefill 与 **2.83×** Decode 加速；动态切换吞吐超 GPTQ **2.63–9.76×** |
| [[MoECatch-ATC26\|MoECatch]] | 大规模 MoE 分布式训练容错 | 专家占检查点 > 90% 且路由偏斜导致存储带宽浪费 | AGES（本地零通信路由计数 $D^c$ + 老化阈值 $\Gamma$）；VCU 混合版本冻结主干/Router 重放追赶 + 异步优化器预取 + `MaxReplayBatch` | 检查点频率升至 **1.58–2.50×**；故障浪费时间降 **14.19–22.86%**；归一化 $L_2$ 偏差 $\leq 0.001\%$ |
| [[CRAFT-MLSys26\|CRAFT]] | EP 多卡推理的层内负载倾斜 | 统一复制把显存开销与层数绑定，且对平坦层过配 | 离线重放得 `L×K` 均衡度增益矩阵；逐层副本数写成 Multiple-Choice Knapsack 用 DP 求解；容量感知的专家分配与放置 | 8 节点 DeepSeek-R1-671B 上 goodput 相对 EPLB 平均 **1.15×** 而副本数少 **7.25×**；高度倾斜负载相对仅放置 **1.42×** |
| [[LayeredPrefill-MLSys26\|Layered Prefill]] | MoE 长提示的免停顿预填 | 分块预填每 chunk 重走全部层，稀疏性侵蚀使 MoE 停在访存受限区 | 以层组为调度单元、一组一迭代；与 token 轴正交，chunk 可放大到越过 ridge point | 专家权重流量降 **12%/39%**；每 token 能耗降 **22%/20%**；SLO 达成率领先 **14–45%** |
| [[MoE-Serving-Tax-MLSys26\|MoE Tax]] | 同算力下的成本归因 | MoE 相对 FLOP 对齐稠密模型的延迟退化 τ | DenseFA/DensePA 双参照；把 τ 拆成算术强度、padding、straggler、辅助 kernel、通信五项；balls-bins-buckets 分布建模 | decode 税呈钟形：batch 32 时 Mixtral **2.08×**、Qwen **2.57×**，DeepSeek 峰值近 **3×**；prefill 最低 **1.28×/1.7×**；解析模型误差 **10–30%** |
| [[MoEBlaze-MLSys26\|MoEBlaze]] | MoE 训练的激活显存 | 路由缓冲 `O(L×K×d)` 与专家 FFN 中间张量物化 | 用四类索引（`O(L×K)` 量级）取代 token 缓冲；免原子、免全局排序的索引构建；SwiGLU epilogue 融合与就地激活重算 | conf4 上 SiLU 峰值显存 **6,100 MB** vs MegaBlocks **22,000 MB**；吞吐 **2–6.2×**；摘要的「>4× 加速、>50% 显存」是跨配置上界 |
| [[FP8-Flow-MoE-MLSys26\|FP8-Flow]] | MoE 训练的 FP8 数据流 | 每个 GEMM 边界都要 Q/DQ，一次前反向最多 **12 次** | scale 约束为 2 的幂，使行列量化只差指数偏移（Direct Transpose）；专家路径全程 FP8，只在两处回落 BF16；融合 permute+padding 与 SwiGLU+量化 | 显式 cast 从 **12 降到 2**；相对 BF16 吞吐 +6%/+8%/+16%（EP8/16/32），相对 blockwise 最高 **+21%**；EP=32 下对手 OOM 而本方案跑完 |
| [[FarSkip-Collective-MLSys26\|FarSkip]] | MoE 分布式执行的阻塞通信 | 下一子块必须等本层通信完成，形成三段气泡 | 改连接而非改调度：attention 用 shared-expert 部分作 partial 输入、MLP 用 outdated 输入；FCSD 自蒸馏救回精度 | all-to-all 重叠 **88.4%**（前向 87.6%/反向 89.0%）、端到端 **+11%**；推理 all-reduce 重叠 **97.6%/95.3%**；11 个下游平均最多降 **2.5%** |
| [[NEST-MLSys26\|NEST]] | 并行策略与设备放置联合搜索 | 放置与内存分离、事后校验导致过度分片 | 子图内策略离线 profiling、图全局策略进 DP；把网络抽象成 3–5 个离散 level 使 DP 状态可解 | TPUv4-like 上相对 Alpa-E **2.43×**；1024 GPU spine-leaf 相对 Mist **1.49×**；128 卡内不占优（Alpa-E 最高 **+3%**） |
| [[fabric-lib-MLSys26\|fabric-lib]] | MoE dispatch/combine 的点对点通信 | 集合通信的四条约束全部踩雷，硬件碎片化又缺统一抽象 | WRITEIMM + IMMCOUNTER 的无顺序假设完成语义；多网卡透明聚合与 NUMA 亲和 | ConnectX-7 与 EFA 上都达 **400 Gbps**；DeepSeek-V3 + MTP、EP=DP=64 下 EFA 比 pplx-kernels 高 **3–6×**；节点内 8 rank 比 DeepEP 慢约 **2 µs** |

### 1. 激活局部性与路由协同（集群 $\leftrightarrow$ 单机 $\leftrightarrow$ EP Rank）
- **请求级局部性聚合**：[[ELDR-ATC26]] 证明同一任务域或语种的请求激活高度重合的专家子集，且单请求 Prefill 激活分布可高度预测其 Decode 专家使用（皮尔逊相关均值 0.69）。通过在 PD 交接时刻做**无损跨 Worker 路由**，可在不修改任何门控权重或精度前提下削减 22.0% 的每步激活专家数。
- **集群路由与 EP 排布协同**：[[ELDR-ATC26]] 进一步将集群级聚类质心与单解码器内部的 EP 放置耦合——基于每个质心簇的期望激活频次，为每个 `(decoder, layer)` 定制专属的贪心均衡 EP rank 放置（借鉴 METRO），使不同领域的 Decode Worker 在物理专家分片上也匹配其流量轮廓。
- **把负载倾斜价格化**：[[CRAFT-MLSys26]] 指出 EPLB 的「每层每 GPU 一个副本」是一个不该统一的常数。两条刻画性观察支撑这个判断：各层峰值/均值负载比差异巨大（对照的两个层分别是约 **2.5 倍**与超过 **27 倍**，后者前两名专家合计约占该层总负载 **20%**），而均衡度随副本数**亚线性**增长（层 11、层 12 与层 51 分别在 1、8、16 个副本处饱和）。于是问题被重写成「给定复制显存预算、最大化全局负载均衡度」，用离线重放得到 `L×K` 增益矩阵后按 Multiple-Choice Knapsack 做 DP 求解，再配容量感知的专家分配。收益与代价都很对称：8 节点 DeepSeek-R1-671B 上 goodput 相对 EPLB 平均 **1.15×** 而副本数少 **7.25×**；反过来，过度复制直接吃吞吐——6 节点时 EPLB 的 goodput 平均比仅放置基线低 **46%**，某配置上把 KV cache 压缩 **75%** 后吞吐反低于基线。
- **把重排周期压到一个迭代（[[Symi-NSDI26]]）**：动机测量显示单层 token 分布能在 **3 个迭代内波动超过 16×**，而搬一次优化器状态（按 GPT3-175B 口径每专家 **27 GB**）与一次迭代同量级，于是既有的自适应复制只能每 50–100 迭代动一次、每次只挪一个副本。Symi 的关键是**优化器状态不跟实例走**：优化器步之后反正要把新权重发给专家槽位，发旧专家的还是新专家的数据量完全一样，于是把状态均匀切分到宿主机内存、副本逐迭代按上一迭代热度重排，通信只多 **1.52%**，`capacity_factor` 因此失去意义（丢弃量比 DeepSpeed/FlexMoE 少 **43–69%**）。它与 [[CRAFT-MLSys26]] 是同一判据的两种代价模型：CRAFT 花显存把倾斜压平，Symi 花宿主机内存与重排，而两者都把「专家复制度」当成可求解的调度变量。

### 2. 存储/计算解耦与混合并行（Disaggregation & Hybrid Parallelism）
- **仅解耦稀疏热点、保留稠密主干**：[[InfiniLoRA-ATC26]] 并未将全部 LoRA 或基座拆散，而是精准针对参数随专家数膨胀的 **MoE 专家 FFN（gate/up/down 投影）** 实施远程 LoRA 解耦，而保留 Attention 相关层在本地，利用 MoE 基座较长的 GEMM 窗口通过双层流水线掩盖远程通信（HBM 4 TB/s 读专家权重慢于跨节点 50 GB/s 传激活）。
- **$EP_x\text{--}PP_y$ 层间交错映射**：针对 LoRA Server 端的 $m$ 张 GPU，[[InfiniLoRA-ATC26]] 对比了 DP、PP、EP 后提出层间交错的 $EP_x\text{--}PP_y$（$x \times y = m$，默认 $x$ 取单节点内 GPU 数）：既把每层同步域收敛在节点内 NVLink 域，又让相邻层分布在不同流水线组，使冷启动加载可并发压满多条 PCIe 5.0 链路（§4.1）。

### 3. 表示粒度下沉：从「整专家」到「位平面（Bitplane）」
- **增量升级与零回写真降级**：[[MoE-Lego-ATC26]] 指出传统紧缩格式（如 GPTQ/AWQ）在动态精度卸载中面临“驻留多副本（+50% 显存）或全量重传”的物理两难。通过构建嵌套位平面（MSB 到 LSB 连续平面）配合 CUDA VMM 非连续物理页映射，精度升档仅需按需增量拉取扩展平面，显存回收时则优先执行**真降级（True Demotion）**——直接释放尾部扩展平面、保留基础平面以供低精度执行及后续快速升级，彻底消除 PCIe 写回开销。
- **执行侧精简**：为防止动态多精度导致碎核函数启动爆炸，[[MoE-Lego-ATC26]] 在 GPU 端用前缀和构建**精度桶（Precision Buckets）**，批内同一专家取最高请求精度，使核函数启动数仅随**活跃精度档位数**而非活跃专家数增长。

### 4. 稀疏状态管理：混合版本持久化与版本追赶
- **零前向通信的紧迫度追踪**：[[MoECatch-ATC26]] 在各 EP rank 本地仅维护 $O(|\mathcal{L}||\mathcal{T}|)$ 的累积路由 token 数 $D^c$ 与连续跳过次数 $D^p$，仅在检查点选择瞬间同步，以几乎零运行期开销识别高价值热专家，并用老化阈值 $\Gamma$ 防止冷专家饿死。
- **以重放换带宽的恢复语义**：面对部分持久化产生的**混合版本检查点**，[[MoECatch-ATC26]] 在恢复期冻结主干、Router 与已对齐专家，仅为陈旧专家维持梯度与优化器状态，并借此动态放大 `MaxReplayBatch`、将慢速对象存储加载重叠在重放窗口之下，以确定性数据重放换取检查点频率与恢复速度的双重提升。
- **把快照单元从「专家」细到「算子」（[[MoEvement-NSDI26]]）**：MoC-System 的轮转式部分快照会在恢复时让未快照专家回退到陈旧参数、**丢 token**，其补救（失败后自适应加大快照比例）在高频失败下退化为全量。MoEvement 的依据是「一个算子在 $t$ 时刻的状态由它更早的 FP32 状态加期间更新决定」，于是把专家、非专家算子与门控都当作独立可重放单元：每次迭代只有一小部分算子写 FP32 master + 优化器状态，其余只写 FP16 计算权重（**2 字节 vs 12 字节**），窗口覆盖所有算子恰好一次，单次体积比稠密小约 **55%**；恢复时逐段重放并用 `no_grad` 跳过权重梯度（再省 **33%**），另加**上游日志**把回滚限制在一个 DP 组。10 分钟 MTBF 下 ETTR **0.951–0.964**（Gemini 0.728、CheckFreq 0.672）。与 [[MoECatch-ATC26]] 相比它放弃了「按热度智能选择」，只要求专家热度有倾斜且可排序：按流行度重排对 64 专家模型再涨 **32%**、4 专家模型**零收益**。

### 5. 通信：脱离 IBGDA、在线调度与集合通信语义
- **[[UEP-OSDI26]]**：GPU 只写 128-bit 命令，每 GPU 最多 4 个绑核 CPU 线程代为 post GPUDirect RDMA，载荷仍在显存；用 immediate data 在接收侧软件模拟栅栏/顺序，摆脱 NVSHMEM 与硬件 atomic，适配成本从 O(m×n) 降到 O(m)（移植 AMD + EFA 仅 **3 人月**）。EP=32 下 Qwen3-235B-A22B-FP8 吞吐 62K vs NCCL 44K（**+40%**），训练 TFLOPS 超 RCCL **7–36%**；代价是 PCIe 小消息延迟略高于 DeepEP。
- **[[UCCL-Tran-OSDI26]]**：把 CC、丢包恢复与多路径搬到主机 CPU 用户态，256 QP 多路径 + 32 KB 控制合并；CX_ETH 上 all-to-all 提升 **1.79–4.54×**、DeepSeek-V2-Lite 训练 **+7.5%**。但它假设包基本为 MTU 大小，与 EP 的 **7 KB** token 冲突，且大规模 MoE 只用 trace 仿真。
- **[[FAST-NSDI26]]**：不走传输层，改时间线。利用快一个数量级的 scale-up 层先把倾斜在服务器内揉平（矩阵塔缩成标量），再对服务器级矩阵做 Birkhoff 分解得到每步一一配对的置换，瓶颈端点全程满速；4 服务器（32 GPU）**25 µs** 出解、EP320（40 服务器）**77 ms**，因此可以每次 alltoallv 重算。AMD 强倾斜下相对 RCCL **1.3–2.6×**、相对 TACCL **2.9–3.8×**，端到端 MoE 训练 EP16→32 快 **1.18–4.48×**。它的边界同样清楚：NVIDIA 随机负载只快 **1.01–1.1×**（NCCL 的 PXN 已在发送侧聚合），均衡 All-to-All 上还慢 **3.4%**，且要求服务器内是对称 fabric（排除 MI250 的 ring 与 V100 的 cube mesh）。三条线——换发起者（UEP）、换控制面（UCCL-Tran）、换时间线（FAST）——彼此正交可直接叠加，但 FAST 需要的 30% staging 缓冲会与 [[SwiftEP-NSDI26]] 式的 buffer 复用争同一块显存。

### 6. 容量层外移：把专家放到 CPU 侧与端侧显存预算
- **[[Wang-Hybrid-MoE-Serving-OSDI26]]**：针对质量、prefill、decode、并发四个缺口，用 **SLP** 把专家权重按子层流式搬入 GPU（DeepSeek-V3 有 **44.5K** 个 FP8 张量，靠共享环形缓冲避免分配风暴），decode 用 AVX-512 FP8 GEMV（**947 GB/s**）；**SmallEP** 先 All-Gather token 再本地 gating，使峰值每链路带宽在 $S \le A$ 时低于标准 EP（后者在 CP2+EP2 下 dispatch+combine 占层时间 **31%**）。完整 FP8 DeepSeek-R1 在 1.15 TB DDR5 + 2×RTX 5090 上 **21.5 tok/s**、prefill 可在 30 s 内处理 **45K token**；Q4_K_M 下 **28 tok/s**，约为 KTransformers 的 **1.25×**。
- **[[Kairox-OSDI26]]**：神经元级在线再平衡——相邻层预测（隐状态余弦相似度约 **98%**）把 I/O 藏进 CPU 计算，TAM 动量缓存过滤一次性热点，较 llama.cpp 最高 **7.53×**。它证明静态 hot/cold 在语义漂移下失效（PowerInfer batch 1→20 时 CPU 时延 102.8→551.7 ms），但不处理 expert routing，与专家级方案正交。
- **[[CoPilotIO-OSDI26]]**：SQ 留 GPU、CQ 放主机内存；压满 PCIe 所需 SM 从 **>72** 降到 **24**，FlashMoE 专家卸载（2048 专家、64 GB 落盘）取得 **1.44×**。
- **[[PipelinedSharding-MLSys26]]**：把「VRAM 预算是命令行参数」当一等约束。按 attention 与 FFN 之间算力强度的跳变切成计算同质的 sub-layer，再按 attention > KV > FFN > outputs 的优先级尽量钉在 VRAM，剩下的生成三套方案（GPU-only / Static / Dynamic），按 token 档位（1 到 16K）查表选优。高端台式机上的交互模式 TTFT 平均 **2×**（最高 6.7×）、TPS 平均 **3.7×**（最高 30×）；磁盘上 77 GB 的 qwen235b 塞进 **2 GB** 预算（约 39× 压缩）后在 16K 上下文仍有 **5.2 TPS**。最值得记住的是一条负结果：规划器在 105/105 个配置上选中真正最优的那套，但三套方案各自都被选中过（Static 72%、Dynamic 18%、GPU-only 10%）——**没有一套在任何条件下都最优**，这与 Wang / Kairox 各自单一的「放主机」主张形成对照。

### 7. 训练侧：异构层组合下的流水线划分
- **[[Tessera-OSDI26]]**：Qwen3-Next 每 4 层按 3:1 交错 GDN 与 full attention、每层后接 TopK=10/512 的 MoE，使 2-stage 划分产生 **8 种 overlap pair**，串行均衡划分的瓶颈代价比重叠感知划分高 **1.14×**。先实测每个 pair 再做 MILP 划分；MFU **+20%–33%**、万亿 Qwen3-XL 达 **39.0%**。稳态 EP 暴露在 -L 上仅 **4.7%**，在专家更小、GEMM 更短的 -M 上达 **18.2%**——**收益随算通比缩放**。
- **[[RollArt-OSDI26]]**：MoE 的阶段级 PD 分离达 **1.11×/1.21×**（dense 仅 1.03×/1.05×）；生产数百 B MoE RL（3,000+ GPU）中仅调训练:生成配比与 MoE prefix caching 即取得 **1.66×** 端到端加速。

### 8. 训练侧：消除物化、解除依赖与拉平步时

- **路由只需索引、不需数据副本**：[[MoEBlaze-MLSys26]] 把激活开销的两个来源逐一归因——`O(L×K×d)` 的路由缓冲与专家 FFN 的中间张量。以 DeepSeek 的一层为例（`L` 约 200 万 token、`K=4`、`d=6144`、`h=24576`、bf16），单层仅路由缓冲就可能吃掉近百 GB。解法是用四类索引（expert token indices/offsets、token expert indices、token index map）取代 token 缓冲，专家 MLP 直接从**未置换**的原张量 on-the-fly gather，并用免原子、免全局排序的三步建索引路径替代多趟 radix sort。conf4 上 SiLU 峰值显存 **6,100 MB** vs MegaBlocks **22,000 MB**，吞吐 **2–6.2×**（摘要的「>4×」是跨配置上界）。
- **数据流重构而非 kernel 替换**：[[FP8-Flow-MoE-MLSys26]] 的起点是一个负结果——把 kernel 逐个换成 FP8 只拿到约 **3%** 吞吐。根因是 BF16 主导的数据流在每个 GEMM 边界都要 Q/DQ，一次 MoE 前反向最多 **12 次**；而一对 Q/DQ 就能把 FP8 通信的 **0.6×** 削到 **0.4×**。它的洞察是纯浮点格式层面的：若 scale 约束为 2 的幂，行/列两种量化只差一个整数指数偏移，于是「转置」可以纯位操作完成（Direct Transpose，对 naive 有 **2–3×**），整条专家路径得以保持 FP8，只在两处回落 BF16，显式 cast 从 **12 降到 2**。
- **改连接而不是改调度**：上面所有重叠优化都在「不改数学表达」的前提下搬通信，而 [[FarSkip-Collective-MLSys26]] 把下一子块的输入换成「已存在但不完整」的激活——attention 子块用 shared-expert 输出作 partial 输入，MLP 子块用 outdated 输入——于是 Dispatch 与 Combine 各自找到可重叠伙伴。代价是模型被剪掉部分连接：把 Qwen-3-30B 全层改成 FarSkip 且**不训练**直接跑，MMLU 掉到随机基线、HumanEval+ 归零。另一半贡献因此是恢复手段：不改参数布局、用 KL 自蒸馏（FCSD）把现有 checkpoint 救回，三个模型 11 个下游评测平均最多降 **2.5%**。
- **数据相关控制流进编译期 IR**：[[Event-Tensor-MLSys26]] 把「一组任务已完成」提升为编译器 IR 里的一等张量，用符号形状覆盖变长 batch、用索引表达式表达 MoE 路由决定的「哪个任务通知哪个事件」。Qwen3-30B-A3B（128 专家、top-8）MoE 层在 1024 token 时相对最好基线最高 **1.23×**，预热只需 **35 s**（vLLM 需 123 s、SGLang 需 583 s）。但它的弱点多卡一目了然：Qwen3-32B 做 4 路 TP 时与 vLLM 相比只有 **0.99–1.06×**。
- **健康以步时而非功能为准**：[[Guard-MLSys26]] 指出 NCCL 测试会因库自身的容错而掩盖硬件退化（某张卡网卡失效后流量被改道到另一张卡，测试照样通过）。把训练步时间当唯一主信号、所有指标相对同任务对等节点评估后，MFU 从 10% 经 14% 升到 **17%**（最高 1.7×），平均步时 **17 s → 10 s**，步时方差 **20% → 1%**。与 MoE 直接相关的一条现场观察是：**MoE 这类通信重的模型比 dense 需要明显更多 CPU 资源**，CPU 侧配置不当可造成最高 **20%** 降速。

### 9. 税源归因与可见性：把「慢」拆成可加项

- **税以阶段为轴反转**：[[MoE-Serving-Tax-MLSys26]] 最锋利的一步是换参照物——不问 MoE 绝对多快，而问它比 FLOP 对齐的稠密模型多付了多少。由此得到的 τ 在三个阶段呈三种形状：prefill 税随 batch 下降（Mixtral/Qwen 在 batch 1024/2048 取最低约 **1.28×**，DeepSeek-V3 最低 **1.7×**），decode 税呈钟形（batch 32 时 **2.08×/2.57×**，DeepSeek 峰值近 **3×**，单请求可低至 **1.05×**），而 padding 与 straggler 的归属又各不相同（TP+FusedMoE 下 prefill padding 约 **15–25%**；EP prefill straggler 比均匀分布慢 **40–80%**，decode 几乎消失）。这直接推出一个反直觉的操作结论：**为压 decode 税应当让路由更偏斜**，与传统的负载均衡直觉相反。
- **端侧可见性**：[[ProfInfer-MLSys26]] 不在引擎里插桩，而是在 `llama_decode`、`ggml_backend_graph_compute_async`、后端算子分发与 `ggml_compute_forward_mul_mat_id` 上挂 uprobe，**从函数参数里读出语义**（算子类型、张量维度、MoE 的 k 个专家 ID）。开销 2.8–4%（BCC）/ 最低 1.7%（libbpf），对照 llama.cpp 自带的 `ggml_graph_dump_dot` 的 **13%**。它对端侧 MoE 的结论值得记：Qwen1.5-MoE-A2.7B 即使 4 bit 量化仍占 **8.9 GB**，超出主存只能 mmap，而算子耗时大致与「本次 4 个激活专家距上次激活的平均距离」成正比——瓶颈在**磁盘 I/O 而非内存带宽**。
- **模拟器也要有误差账**：[[Charon-MLSys26]] 用算子级建模统一训练与推理两条路径，MoE 模型 Qwen3-30B-A3B 的最大已分配显存误差 **+0.39%**、总显存 **−0.03%**，大规模 GPU 集群训练误差低于 **3.74%**。它同时给出一个方法论教训：纯解析后端对 FlashAttention-3 的平均绝对误差达 **31.84%**，而轻量随机森林代理只有 **2.22%**——**精度来自实测锚点，不来自公式的优雅**。

### 10. 切分轴与并行轴的选择

- **把切分轴从 token 换到层**：[[LayeredPrefill-MLSys26]] 的出发点是「切分轴本身就是建模选择」：token 轴下每个 chunk 都要走全部层，层轴下每层只被走一次，而 decoder-only 栈的各层同构且严格顺序执行。按「一组一迭代」把栈切成 `G` 个层组后，预填被分摊到恰好 `G` 个迭代、每层对提示只遍历一次，免停顿由规则本身保证而非由 chunk 大小凑出来。8192 token 取 `G=16`，512 token 取 `G=1`。结果：专家权重流量降 **12%（ShareGPT）/39%（arXiv）**，每 token 能耗 **56.6 → 44.2 mJ**，SLO 达成率领先 **14–45%**，端到端 **9.4 s → 5.5 s**。
- **把切分轴从静态比例换到动态速率匹配**：[[Pragmatic-PD-Disaggregation-MLSys26]] 把分离式部署当一次设计空间测绘，并给出两条可命名的收益条件——**ISL 远大于 OSL 且模型超过 10B** 时受益最大；延迟目标宽松、生成重的流量下共置加 piggyback 反而更划算。它的技术判断很具体：**CPP（chunked pipeline parallelism）扛 FTL、TP 扛 TTL**，因为 CPP 付的是 send-recv 而流水级数远小于层数，同 FTL 下通信开销显著低于加宽 TP。系统侧结论同样可操作：静态 ctx:gen 比例在延迟目标变化时大幅劣化，SLA 感知的动态速率匹配相对最佳静态部署好 **2× goodput**。
- **三个轴并不互斥，但目标相反**：层轴（[[LayeredPrefill-MLSys26]]）靠放大 chunk 把 MoE 推回计算受限区；token 轴 chunked prefill 靠缩小 chunk 保 TBT；实例轴（[[Pragmatic-PD-Disaggregation-MLSys26]]）把两阶段的瓶颈彻底分开伺候。层轴与 token 轴可正交叠加（层组内仍可 chunk），而实例轴与层轴是在不同尺度上解同一个耦合，目前没人测过三者同时施加。

### 11. 配置空间的导航：从手调到可搜索

- **把网络抽象成少数几个 level**：[[NEST-MLSys26]] 的核心技巧是把设备对之间的通信抽象成 3–5 个离散 level（HGX/Spine-Leaf/Fat-Tree 上的 NVLink 与各级以太网/IB；TPU v4 torus 上按 hop 距离分类），从而在保留层次化拓扑精度的同时把 DP 状态空间压回可解规模；同时把显存可行性写进状态转移（超限就逐级升 ZeRO），避免「为了可行而激进分片」带来的通信膨胀。TPUv4-like 上相对 Alpa-E **2.43×**，1024 GPU spine-leaf 上相对 Mist **1.49×**，搜索 3 分钟到 1.5 小时完成（Alpa 枚举最长 48 小时、部分用例 3 天不收敛）；**128 卡以内不占优**，Alpa-E 甚至最高好 **3%**。
- **把专家的诊断过程本身变成一个可复用的层**：[[PROMPTS-MLSys26]] 不搜得更快，而是先剪子空间——Analyzer 从 Xprof 拉 KPI、HLO 与 roofline 判定瓶颈类别，Proposal 以 RAG 检索历史案例与专家文档后给出三份带引用的 ici_mesh 提案。top-1 与工程师最终配置一致的比例 **7/8**，平均每次省下 **50.25** 次实验，最好案例 **434.75%**；代价是提案的平均可编译率约 **69%**。
- **算子微基准 + 分段线性插值**：[[LLM-Deployment-Configurations-MLSys26]] 的判断是「可选项离散且有限、层间缓存效应弱」，于是不必用解析模型或周期级仿真，直接用单卡 10 万条以上的算子微基准加多维插值组装，把百万量级的配置空间扫一遍；估计延迟通常落 **±5%** 内。它给出的部署结论里最 MoE 相关的一条是：跨机扩展时，稠密模型把 TP8 提到 TP16 因 AllReduce 三倍化而腰斩，MoE 改用 EP 则吞吐上升——生产上的 Llama 4 Maverick 上 `TP4DP4-TP4EP4` 比 `TP8` 高 **45%**。
- **模块化的度量是「改动的渐进行数」**：[[AXLearn-MLSys26]] 把「框架是否模块化」变成 LoC-complexity 命题——接入 MoE 时 AXLearn 为 **O(1)**（一段约 10 行的 config modifier 在配置树上整体替换，内部用于配置超过 1,000 个 MoE 实验），其他系统普遍为 `O(N·M)`（Megatron-LM 的 MoE 为 `O(N)`，每个 MLP 在签名里引入 MoE 专属字段）。代价要说清楚：H100 上它优于 PyTorch FSDP 但**落后于 Megatron-LM**，Trainium 上没有任何 baseline 可比。

### 12. 跨域外溢：稀疏条件计算的维度迁移

MoE 的核心机制是「参数容量与激活算力解耦」，而路由维度并不是只能是 token。[[PRISM-MLSys26]] 把同一思想搬到生成步上：既然一次投机的前几个 step 更容易、后几个更难，就让不同 draft step 使用不同参数集，总参数随 step 数增长而任一步激活参数不变，于是容量可以持续加、单 token 草稿成本不涨。它相对同激活参数量的草稿在平均接受长度上高 **14.09%**（对 EAGLE-2）、**5.69%**（对 HASS）。[[SparseSpec-MLSys26]] 则在另一个维度上做同样的动作——用同一次验证阶段已经算出的注意力分数决定下一轮草稿的稀疏模式，让「识别开销为零」。两者的共同点是：**条件计算的判据来自本来就存在的信号**（step 难度、验证期分数），而不是一次专门的重要性估计——这与本页 §9 的「税源必须可命名」是同一个方法论。

---

## 三、跨论文对比：共识、演进与系统张力

尽管各批工作分别立足实证刻画、服务路由、多租户适配、单机卸载、训练容错与成本归因，它们在底层机制上形成了高度呼应，同时也暴露出深刻的设计权衡与互斥张力：

### 1. 共识与相互印证
- **离线统计先验与运行时反馈的结合**：[[ELDR-ATC26]]（离线校准 IDF 权重与层掩码 + 1 秒级在线重拟合质心）、[[MoE-Lego-ATC26]]（离线路由校准 + 运行时 lookahead）与 [[MoECatch-ATC26]]（静态预算 $\beta$/老化阈值 $\Gamma$ + 动态路由计数 $D^c$）不约而同地采用「**离线结构校准 + 在线轻量化跟踪**」的双层控制面，既规避了纯在线冷启动震荡，又抑制了静态策略在分布漂移下的失效。
- **通信与加载必须隐藏在计算/重放关键路径之下**：[[InfiniLoRA-ATC26]] 将远程 RDMA 藏在 MoE FFN 计算下；[[MoECatch-ATC26]] 将优化器预取藏在 VCU 重放窗口下（$\beta=1/4$ 时因重放溢出加载窗口导致浪费时间回升，§5.4）；[[MoE-Lego-ATC26]] 用残差 lookahead 预取隐藏 PCIe 传输；[[xMaaS-ATC26]] §5.3 亦观察到生产引擎以异步 KV 传输实现重叠。
- **MoE 优化的收益与模型规模/并行度深度绑定**：[[xMaaS-ATC26]] 指出生产中 PD 分离由 > 235B 模型主导；而 [[ELDR-ATC26]] 实证揭示，当模型从单卡 TP=1 扩展至 40 卡 Qwen3-235B-A22B（TP=4/EP=4）时，跨卡 All-to-All 通信与权重分片摊薄了单卡 HBM 权重读取占比，使 P50 TPOT 收益从 **5.4–14.5%** 收敛至 **2.7–4.3%**（§6.3）。
- **收益条件总是「区间」而非「单调」**：[[CRAFT-MLSys26]] 的复制因子 `R` 双向失效（太小压不平倾斜、太大嗝显存反伤吞吐，`R=8` 在多数配置上最优，6 节点时统一复制的 goodput 反而比仅放置低 **46%**）；[[NEST-MLSys26]] 的搜索类方法在 **128 卡以内不占优**（Alpa-E 甚至最高好 3%）；[[PipelinedSharding-MLSys26]] 的三套端侧方案各自在部分条件下被选中（72% / 18% / 10%）。「没有一种配置在任何条件下都最优」已成为这个方向共同的实验结论。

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

### 3. 边界推进的三种形态：印证、演进与反转
**印证**：[[ELDR-ATC26]] 的「批内激活专家并集决定 decode 成本」在 [[Wang-Hybrid-MoE-Serving-OSDI26]] 复现——batched decode 使每请求速度在 batch=2 时降 **21.7%**，KTransformers 降 **40.0%**；[[xMaaS-ATC26]] 的「MoE 单变体需 >400 GB 显存」也解释了 Wang 为何动用 1.15 TB 主机 DRAM。同一机理在 [[MoE-Serving-Tax-MLSys26]] 被重新命名并推到反向结论：「权重放大」（为很小的 batch 载入几乎全部专家）就是 decode 税的全部来源，因此**偏斜在这个阶段是有利的**——[[ELDR-ATC26]] 靠聚拢请求压低并集，与它靠偏斜压低载入量是同一件事的两个侧面。[[LayeredPrefill-MLSys26]] 又从服务侧复现了「MoE 需要大 batch 才划算」：TBT 限制 chunk 大小、chunk 大小限制每专家 token 数，于是 MoE 始终停在 ridge point 以下。

**演进**：ATC 2026 的五篇都假设专家驻留 GPU（或 GPU+PCIe），OSDI 2026 把边界推到三处——通信可移植（UEP 的 O(m) 适配）、容量层外移（Wang/Kairox/CoPilotIO）、训练侧异构层（Tessera/RollArt）。其中 [[UEP-OSDI26]] 解除了 [[ELDR-ATC26]]/[[Chorus-ATC26]] 隐含依赖的「IBGDA + 同构高端网卡」前提。MLSys 2026 继续把边界推进到三个新位置：**问题定义本身**（[[MoE-Serving-Tax-MLSys26]] 把「MoE 多快」换成「相对同算力稠密模型多付多少」，并证明税源在 prefill 与 decode 之间反转）、**切分轴**（[[LayeredPrefill-MLSys26]] 把调度单元从 token 换成层组）、以及**是否允许改模型**（[[FarSkip-Collective-MLSys26]] 用自蒸馏换重叠窗口，跨过了此前所有工作「不改数学表达」的默认边界）。

**反转与冲突**：(a) [[MoE-Lego-ATC26]] 用位平面 + 真降级在 GPU 内压缩，Wang 则用主机 DRAM 保原始 FP8——两者针对不同的容量墙（24 GB 消费卡 vs 1.15 TB 服务器），且 Wang 的「commodity」措辞与其 1228 GB/s 顶配内存子系统有张力；(b) [[ELDR-ATC26]] 把同域请求聚拢以压低激活专家并集，SmallEP 反而先 All-Gather 全部 token 再本地裁剪，方向相反，且仅当 $S \le A$ 时占优；(c) [[UCCL-Tran-OSDI26]] 的 32 KB 控制合并与 [[UEP-OSDI26]] 的 7 KB token 互相制约——「EP 通信已解决」在跨厂商、EP=64/128 的小消息场景下仍不成立；(d) **均衡的两种代价**：[[CRAFT-MLSys26]] 花显存把倾斜压平，[[ELDR-ATC26]] 反过来制造热点重合以换取 HBM 局部性，两者都报告了收益，因为它们的约束根本不同（前者是 EP goodput 与 straggler，后者是 decode HBM 带宽）——这也意味着**在同一集群上，做负载均衡的调度器与做请求聚类的路由器可能互相抵消**；(e) **偏斜的双面性**：[[MoE-Serving-Tax-MLSys26]] 的「decode 偏斜有利」与生产中 EPLB 普遍部署构成直接张力——均匀化在小 batch decode 上可能反而抬税；(f) **格式转换会吃掉通信层收益**：[[FP8-Flow-MoE-MLSys26]] 实测 FP8 通信本应到 **0.6×**，一对 Q/DQ 就削到 **0.4×**，而一次 MoE 前反向约有 3 对——这给 [[UEP-OSDI26]]、[[fabric-lib-MLSys26]] 这类通信层优化的收益设了一个上限。

---

## 四、开放挑战与未来方向

综合上述工作揭示的边界，MoE 系统优化仍有若干关键问题亟待突破：

1. **自适应闭环控制面取代静态离线超参**：[[ELDR-ATC26]] 的 IDF 权重、层掩码、$\tau=0.1$ 与 EP 排布，[[InfiniLoRA-ATC26]] 的 $EP_x\text{--}PP_y$ 划分，[[MoE-Lego-ATC26]] 的 RQA 配额与保留分权重，以及 [[MoECatch-ATC26]] 的持久化比例 $\beta$，均高度依赖离线校准。在多租户突发流量与长上下文波动下，亟需基于队列深度、PCIe/RDMA 拥塞与尾延迟反馈的在线闭环。
2. **长输出与流式场景下的路由/恢复漂移**：[[ELDR-ATC26]] 的端到端评估截断于 512 tokens，而长 CoT 或多轮 Agent 对话的解码后期专家分布可能脱离 Prefill 签名，需要 STAR 式的解码期无损迁移；[[MoECatch-ATC26]] 的确定性重放在流式 RL 数据管线中也面临可重现性挑战。
3. **多维混合并行与异构拓扑下的全栈耦合**：[[MoE-Lego-ATC26]] 尚未验证多卡 EP All-to-All 与 PCIe 位平面预取的带宽竞争；[[MoECatch-ATC26]] 尚未实测跨节点 PP/TP/EP 混布下 VCU 异步预取与 EP 均衡预算的协同；[[InfiniLoRA-ATC26]] 的 Prefill 与 Decode 共享 LoRA Server 尚未完整并入 PD 分离集群。此外，[[xMaaS-ATC26]] 指出 Top-30 模型与 30 种 GPU 型号的部署覆盖率仅 **53.4%**，打通 MoE 算子生成、异构显存池化与 EP 拓扑感知调度仍是落地关键。
4. **成本模型尚未闭合**：三层可见性的精度都不足以支撑「给定 SLO 选架构」的决策——税源分解在 A100-40GB 上多数点误差 **10–30%**（[[MoE-Serving-Tax-MLSys26]]），算子级模拟器端到端 **5.35%** 但依赖 profiling 数据库覆盖（[[Charon-MLSys26]]），eBPF 剖析器只覆盖 llama.cpp 的 CPU/OpenCL/自研 NPU 后端且端侧 MoE 已撞上磁盘 I/O（[[ProfInfer-MLSys26]]）。同时，[[MoE-Serving-Tax-MLSys26]] 明确把模型定位为「分解主导税源」而非延迟预测器，[[NEST-MLSys26]] 的显存估计误差为 **7%**，[[LLM-Deployment-Configurations-MLSys26]] 只保证 ±5% 的均值与中位数而非 P99。
5. **端侧与边缘的 MoE 服务几乎没有被覆盖**：[[PipelinedSharding-MLSys26]] 的 39× 压缩（77 GB 磁盘 → 2 GB 预算）与 [[ProfInfer-MLSys26]] 的「算子耗时正比于激活专家距上次激活的平均距离」都指向同一个事实——端侧 MoE 的瓶颈是存储与主存，而非 NVLink/IB 域内的 All-to-All。而现有的路由聚拢、专家复制与放置研究全部假设数据中心级的同构高速互联。把「显存预算」当成命令行参数（而非事后调 `-ngl`）是这条线上最具体的一个工程缺口。

---

## 关联页面
- **核心论文（ATC 2026）**：[[xMaaS-ATC26]]、[[InfiniLoRA-ATC26]]、[[MoECatch-ATC26]]、[[ELDR-ATC26]]、[[MoE-Lego-ATC26]]
- **核心论文（OSDI 2026）**：[[UEP-OSDI26]]、[[Wang-Hybrid-MoE-Serving-OSDI26]]、[[Kairox-OSDI26]]、[[Tessera-OSDI26]]、[[CoPilotIO-OSDI26]]、[[RollArt-OSDI26]]
- **核心论文（NSDI 2026）**：[[Symi-NSDI26]]、[[FAST-NSDI26]]、[[MoEvement-NSDI26]]
- **核心论文（MLSys 2026）**：[[CRAFT-MLSys26]]、[[MoE-Serving-Tax-MLSys26]]、[[LayeredPrefill-MLSys26]]、[[MoEBlaze-MLSys26]]、[[FP8-Flow-MoE-MLSys26]]、[[FarSkip-Collective-MLSys26]]、[[Event-Tensor-MLSys26]]、[[Guard-MLSys26]]、[[NEST-MLSys26]]、[[PROMPTS-MLSys26]]、[[LLM-Deployment-Configurations-MLSys26]]、[[AXLearn-MLSys26]]、[[Pragmatic-PD-Disaggregation-MLSys26]]、[[PipelinedSharding-MLSys26]]、[[ProfInfer-MLSys26]]、[[Charon-MLSys26]]、[[fabric-lib-MLSys26]]、[[PRISM-MLSys26]]
- **相关系统与前驱**：METRO、S-LoRA、Punica、[[vLLM]]、[[SGLang]]、MoC-System、MoEvement、MoE-Infinity、MoE-APEX
- **关联概念**：[[KV-Cache]]、[[Disaggregated-Serving]]、[[Quantization]]、[[GPU-Collective-Communication]]、[[Speculative-Execution]]、Multi-LoRA-Serving、Expert-Offloading
