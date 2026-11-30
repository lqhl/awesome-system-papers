---
type: paper
title: HydraServe：压低公有云 Serverless LLM 的冷启动延迟
full_title: "HydraServe: Minimizing Cold Start Latency for Serverless LLM Serving in Public Clouds"
venue: NSDI
year: 2026
source_pdf: "[[nsdi2026-lou.pdf]]"
source_md: "[[nsdi2026-lou.md]]"
tags: [serverless, cold-start, llm-serving, pipeline-parallelism, model-prefetch]
updated: 2026-11-30
---

# HydraServe：压低公有云 Serverless LLM 的冷启动延迟

> **原题**：HydraServe: Minimizing Cold Start Latency for Serverless LLM Serving in Public Clouds

## 核心问题与洞察

Serverless 是长尾模型（Hugging Face 上百万个）唯一经济上成立的部署方式，但它的冷启动在公有云上极其难看：生产环境里冷启动实例吐出第一个 token 需要 **40 秒以上**，而稳态生成只要约 30 ms/token（§1）。图 1 的分解显示时间花在六个阶段：容器创建、库加载、CUDA context 初始化、**模型拉取**、模型加载、推理首 token；其中镜像本身有 8.31 GB，模型加载约 2 秒，**模型拉取是绝对主项**。

为什么拉取这么慢？作者的论证很有说服力（§2.2，表 1）：serverless 的定价逻辑是**按 GPU 收费**，而 CPU/内存/网络对推理性能影响小，于是云商倾向于把非 GPU 资源压到最低。用 AWS L40S 实例族对照，每 GPU 单价最低的 g6e.xlarge 只有「最高 20 Gbps」带宽，而带宽升到 400 Gbps 的 g6e.48xlarge 每 GPU 单价要贵 1.4 倍、整机贵 16 倍。同时，把网络单独升级也不划算——那份带宽只在冷启动那几十秒被用到。

已有的两条路都不解决长尾：把模型缓存在内存/SSD（[[ServerlessLLM]]、FaaSwap）只对**热模型**有效；从持有同一模型的 active worker 处拉取（BlitzScale、λScale）需要高带宽互联，在 serverless 集群里不划算（§1，§2.2）。

**核心洞察两条**（§2.3）：
1. **带宽可以聚合**。单机 20 Gbps 拉不动，但把模型**按层切开、分发到多台服务器并行拉**，等效带宽随服务器数线性增长——也就是借**流水线并行**来做「预热即扩容」。
2. **阶段之间有弱依赖，可以重叠**。模型拉取与运行时准备几乎无关；模型加载是 GPU-bound、库加载是 CPU-bound，二者可以并行。把这两处重叠起来，剩下的容器/库/CUDA 开销就被藏在拉取后面（图 2）。

由此得到一个反常规的动作：模型明明只需要一个 worker，也**主动创建一组流水线 worker** 来抢时间；之后再通过 **pipeline consolidation** 把它们合并回单机全量模型，避免 GPU 共享拖累稳态性能（§6）。

## 核心设计

三层结构（图 3）：cluster 级控制器（资源分配 + 放置）、worker 级重叠、inference 级合并。

### 1. 资源分配：显式建模「拉取/加载/预填」三段（§4.1，算法 1）
先量化流水线的两面性（图 5）：并行度越大 TTFT 越低，但边际收益递减；对 TPOT 影响不大（Llama2-7B 每 token 的层间结果只有 **8 KB**）；真正的代价是**显存切小后被迫与其他模型共卡**——图 5(c) 显示每模型只给 32 GB 时，3 个模型挤在 4 张卡上，TPOT 明显变长。

于是把每个 worker 的显存分配限制为两档——**full-memory worker**（与非并行同量）与 **low-memory worker**（约 M/s），枚举并行度 s∈{1..4} 与 full-memory 个数 w∈{0..s}，用两个预测式筛选：

- TTFT = $t_c + \frac{M}{s}\max_i\{\frac{1}{b_{q_i}}+\frac{1}{p_{q_i}}\} + t_p\,(s-w+\frac{w}{s}) + t_n s$
- TPOT = $t_d\,(s-w+\frac{w}{s}) + t_n s$

在满足 TTFT/TPOT SLO 的候选里选「GPU 共享最少」的那一个；无解则退回单 worker。s 上界取 4 是因为再大边际收益几乎为零。

### 2. 网络竞争感知的放置（§4.2）
两类竞争：拉取与推理（推理包小，直接给优先级即可）与**同机冷启动 worker 之间的带宽分摊**。后者是主要风险，因此记录每个冷启动 worker 的取数截止时间 $D_i$ 与剩余待取字节 $S_i$，新 worker 到来时检查所有既有 worker 是否仍满足 $S_i \le \frac{B}{N+1}(D_i - T)$，其中 N 是既有 worker 数、T 是当前时间；全部通过才接受新 worker。

每次带宽变化时按 $S_i' = S_i - \tfrac{B}{N}(T-T')$ 校正进度。PCIe 竞争被显式忽略（带宽远高于网络，且 PCIe switch 可隔离）。

### 3. worker 级重叠（§5，图 6）
- **模型预取器**：常驻每个 GPU 服务器，**在容器创建之前**就开始把权重从远端存储拉进**共享内存**。为省掉分配开销，它预先为所有模型预留共享内存并逐页触达以落实物理页；共享区前 8 字节记录「已取到的位置」，配合 SafeTensors 头部元数据即可判断某个张量是否已就绪。
- **参数管理器**：独立线程 + 多 CUDA stream（按是否在关键路径分级），零拷贝地把张量流式送进 GPU；容器入口**先初始化它、再 import 其他 AI 库**，从而实现「库加载」与「模型加载」并行。预测式随之改为 $\max_i(t_{cc}+t_{cu}+\max(\frac{M/s}{p_{q_i}}, t_l), (M/s)/b_{q_i}) + \dots$（式 5）。

### 4. pipeline consolidation（§6，图 4）
- **scale down（默认）**：只让一个 worker 在后台继续加载剩余层，同时正常服务；加载完成后把在飞请求连同 **KV cache** 迁移到它身上，其余 worker 退出。
- **scale up**：把整个流水线组转成多个独立 endpoint，快速吃掉突发。
两者由滑动窗口的请求预测切换。KV 迁移的做法是：停止调度 → 等在飞批次返回 → 查 cache block manager 收集各 worker 上的块 → gather 到目标 worker 并按来源层归位；全过程在独立线程、低优先级 stream、流式收发（§6.2）。

## 关键证据

两个测试床（§8.1）：(i) 4×A10（单卡、188 GB、**16 Gbps**）+ 4×V100（4 卡、368 GB）；(ii) 2×4 A10（752 GB、64 Gbps）+ 4×4 V100（368 GB）。**两者都没有 NVLink**，所有被测模型都能塞进单卡。基线：**Serverless vLLM**（复用 HydraServe 自己的 serverless 框架）与 **ServerlessLLM**（把所有服务器内存用于缓存、跑在 [[Kubernetes]] 上、并**预创建容器**以消除其容器开销）。负载用 Azure Function Trace + Gamma 到达，每类应用 64 个实例，SLO 取「温请求 TTFT 的 5 倍 + TPOT 的 2 倍」（§8.1，表 2/表 3）。

- **冷启动延迟（图 7）**：相对 serverless vLLM 降 **2.1–4.7×**，相对 ServerlessLLM 降 **1.7–3.1×**（摘要口径 1.7–4.7×）。即便**只用单 worker**（不开流水线）也优于 ServerlessLLM；OPT-6.7B 上单 worker 甚至快于「带缓存的 ServerlessLLM」。
- **逐项拆解（图 8）**：预取 → 流式加载与实现优化 → 库/模型加载重叠 → 并行拉取，四项累加才构成整体收益，说明单靠流水线不够（因为其他阶段也要几十秒）。
- **端到端 SLO 达成（图 11）**：TTFT SLO 达成率提升 **1.43×–1.74×**；叠加缓存再提 **1.11×**；SLO 放宽时为 1.38×–1.52×，加缓存 1.49×–1.58×。SLO 极紧时所有系统封顶 **63%**（准备时间根本不够，但 HydraServe 仍靠更快的 worker 初始化缩短后续请求的等待）。
- **按应用（图 11）**：chatbot **1.61×**、代码补全 **1.70×**；代码类反而达成率最低，因为输出短、worker 存活时间短、冷启动次数多。
- **代价（图 13）**：TPOT 平均只增加 **1.06×**；总成本（按 GPU 显存×时间计）平均反而降 **1.12×**——因为启动更快意味着冷启动期间占用的 GPU 更少。
- **合并策略（图 12/图 14）**：scale down 把端到端生成时间缩短 **1.90×–2.67×**；scale up 在 128 并发、16×V100 下把平均 TTFT 降低 **1.87×**，代价是 TPOT 增加 1.08–1.19×。
- **brownfield（图 15）**：生产环境因安全策略禁止函数间直连 TCP，改用远端存储上的共享对象做 worker 通信；Llama2-7B + A10，平均 TTFT 降低 **2.6×**。

## 隐含假设与批判性分析

1. **缺了最该做的一个对照实验**：论文自己说「单纯升级网络更便宜但会闲置」（§2.2）。既然这是它要反驳的选项，就应该回答「要把冷启动降到同等水平，需要多少带宽、折成美元是多少」。全文没有这个反事实，只有「带宽升级不经济」的定性断言——而按表 1 的价格，g6e.16xlarge（35 Gbps）每 GPU 单价是 g6e.xlarge 的 4 倍，但 HydraServe 自己也要开 4 个 worker，成本口径并不天然更优。
2. **最接近的竞品被排除在外**：λScale 同样用流水线并行提前开始推理，BlitzScale 同样做快速扩容，二者都以「闭源」和「对端拉取在本环境无收益」为由排除。可 λScale 的机制与本文的核心动作高度重叠，因此「主动创建流水线组 + 合并」的新颖性缺少直接证据支撑。
3. **测试床把最有意思的场景排除了**：两个集群**都没有 NVLink**，且所有模型都能装进单卡——这意味着流水线的层间流量只有「每 token 8 KB」这个最乐观的量级。真正需要跨卡 PP/TP 的模型（70B 级，层间张量从 KB 涨到 MB 级）只在 §7 声称支持，没有任何测量。而这一档恰恰是「冷启动 40 秒」在生产里最刺眼的场景。
4. **SLO 是自己定的**：TTFT SLO = 温请求 TTFT 的 5 倍（7B 的 1.5 s → 7.5 s）。作者也承认工业平台常用 30 s 的 TTFT SLO。SLO 越松，冷启动越不构成违约，SLO 达成率这个主指标的区分度就越低；§8.3 自己也观察到「SLO 极紧时所有系统封顶 63%」——即该指标在两端都退化。
5. **共享内存预取有容量上限，未做分析**：预取器为「所有模型」预分配共享内存并逐页落实物理页（§5.1）。一个 256 GB 内存的服务器上，如果长尾模型有几十个并发冷启动，共享内存与页落实本身就会成为新的瓶颈与争抢点。论文只在空载/单模型场景验证过。
6. **合并的代价被抽象掉了**：scale down 要「停止调度、等在飞批次返回」才能 gather KV cache（§6.2），这段是实打实的气泡；而图 12 只展示「每 token 生成时间随合并下降」的正收益，没有给出合并窗口内的吞吐损失。
7. **对基线的一次「帮助」改变了比较性质**：他们为 ServerlessLLM **预创建容器**以消除其容器开销，而 HydraServe 自己仍然付容器创建（只是被重叠掉）。这使 2.1–4.7× 不太可能是被高估的结果；但反过来也说明，这不是一次同等部署条件下的端到端对比。
8. **负载模型离长尾现实更远**：Azure Function Trace 的模型到函数映射是 round-robin（§8.3），每类应用 64 个实例。真实的长尾是重尾分布——少数热模型 + 大量一次性的模型。而重尾恰好会同时放大预取器共享内存压力与「无 cache 可用」的比例，是最该模拟的一档。

## 关联脉络

- **Serverless 冷启动谱系**：缓存型（[[ServerlessLLM]]、FaaSwap）、预热/预测型（INFless、InstaInfer）、对端拉取型（BlitzScale、λScale）、状态物化型（Medusa，用 [[Snapshot-Restore]] 抹掉 CUDA graph 与 KV cache 初始化）。HydraServe 的定位是「**不依赖模型热度、不依赖高速互联、也不需要离线剖面**」的第四类。
- **与模型并行的关系**：把 [[Model-Parallelism]] 中的流水线并行当作**启动加速手段**而非吞吐手段，是本文明确定义的新用法；副作用（GPU 共卡导致 TPOT 劣化，图 5c）与 [[KV-Cache]] 迁移（§6.2）是这套用法的两个必付成本。
- **同批次相关**：[[KubeDirect-NSDI26]] 攻的是同一链路上的另一段——Kubernetes API Server 在 FaaS 突发扩容时的消息瓶颈；[[Symphony-NSDI26]] 与本文互补（一个解决「有 cache 时怎么快速接上」，一个解决「没 worker 时怎么快速起来」）；[[FlexLLM-NSDI26]] 与 [[JITServe-NSDI26]] 则在负载形态与信息不精确性上延伸同一问题空间。
- **上游依赖**：实现是在 [[vLLM]] 上改了约 3200 行，并对它的初始化流程做了三处改造（延后 CPU KV swap 空间分配、用中间结果尺寸直接算空闲显存以跳过在线 profiling、用参数管理器的 GPU 张量覆盖元数据）；[[CUDA-Graph]] 与 KV cache 的初始化开销则被交给前人的状态物化方案处理。
