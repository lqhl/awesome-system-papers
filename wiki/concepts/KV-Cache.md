---
type: concept
title: KV Cache 管理与卸载
aliases: ["KV Cache", "KVCache", "KV Cache Offloading"]
tags: [kv-cache, llm-serving, prefix-caching, kv-offloading, sparse-attention, disaggregated-serving, ai-agent-systems, quantization, zero-copy, nvlink-c2c]
updated: 2026-11-30
---

# KV Cache 管理与卸载 (KV-Cache)

**KV Cache（Key–Value Cache）管理与卸载**研究如何在大语言模型（LLM）自回归推理与后训练过程中，突破 GPU 高带宽显存（HBM）的容量墙、访存带宽墙以及跨节点互联瓶颈。传统引擎（如 [[vLLM]] 的 PagedAttention 与 [[SGLang]] 的 RadixAttention）主要解决单机显存分页复用与严格前缀匹配问题；而随着长上下文（128K–1M tokens）、多轮智能体（Agent）、Prefill–Decode（PD）分离、投机解码、强化学习（RL）训练与机密计算的普及，USENIX ATC 2026 的 20 项系统研究将 KV Cache 的边界从「显存池化」全面推进至**GPU 中心化控制面、CPU/SSD 分级卸载与计算卸载、跨实例计算向数据移动、非前缀语义与图结构复用、全生命周期同态压缩以及训练/密文域扩展**。

OSDI 2026 则做了一次**方法论级分裂**：ATC 的卸载工作几乎都在「PCIe 约 64 GB/s + 稠密 KV」域内用**近似精度**换带宽；OSDI 的 [[ECHO-OSDI26]]、[[DirectKV-OSDI26]] 与 [[Strata-OSDI26]] 共同拒绝动精度，转向**控制面可图化、互联代际与数据布局**（详见 §三）。

---

## 一、问题空间与负载现实

在自回归解码阶段，每生成一个新 token 都需扫描全部历史上下文的 KV 状态，使访存带宽与显存驻留成为主导约束，并在真实生产系统与新兴负载中表现为四重结构性矛盾：

1. **HBM 容量爆炸与长度偏斜驻留**：KV Cache 体积随上下文长度、层数与批大小线性膨胀。[[DittoCache-ATC26]] 指出 Qwen2.5-14B-Instruct-1M 在 512K 输入下产生 93.75 GB KVCache，达到其 28 GB bf16 权重体积的 3.3 倍；[[JetFire-ATC26]] 测得 Llama-3.3-70B 在 2×H100（80GB）上仅 52.9K tokens 即耗尽 HBM；[[Octopus-ATC26]] 指出 326 GB 模型在 512K 序列下 KV Cache 可达 2.25 TB。同时，[[Chorus-ATC26]] 揭示在线长度偏斜负载下，少数长尾请求对 HBM 的核心杀伤并非单步算力，而是**「容量 × 持久驻留时间」**，使系统在带宽远未饱和前便因显存触发高水位而被迫挤压短请求准入。
2. **集群「高预留、低实占」与宿主机内存争用**：[[xMaaS-ATC26]] 对超 10 万卡生产集群（365.8M GPU-hours）的 6 个月追踪表明，线上显存长期被占满至 **80%–95%**（某 4B 模型近 99%），但 KV Cache 实际占用率多在**个位数**；在 PD 分离模式下，Decode 池 KV 实际占用率为 **30%–60%**，而 Prefill 池峰值仅 **约 7%**，凸显了静态预分配机制的严重空转。与此同时，在节点宿主机侧，[[CacheFS-ATC26]] 指出主机 DRAM 正日益由模型权重缓存与 KV Cache 卸载共享，双方静态切分缺乏协同。
3. **跨层级传输与 CPU 协调成为关键路径瓶颈**：将 KV 卸载至 Host DRAM 或 NVMe SSD 后，传统以 CPU 为中心协调的稀疏解码方案（如 `RetroInfer`、`FreeKV`）受困于缓存管理延迟、小块 `cudaMemcpyAsync` DMA 启动开销以及 CUDA Graph 碎片化，有效 PCIe 带宽与 GPU 吞吐反被严重拖累（[[DittoCache-ATC26]]、[[Mosaic-ATC26]]）。在分级前缀缓存与 PD 分离场景下，非抢占式加载停顿占 SGLang GPU prefill 计算时间的 **9.8%–27.4%**（[[CacheSched-ATC26]]），低带宽云实例（10–50 Gbps）上的跨节点 KV 传输更可占作业完成时间（JCT）的 **42.2%**（[[HACK-ATC26]]）。OSDI 2026 把这一数字推向极端：长上下文分级缓存中 **74% 的 prefill 时间**阻塞在 KV 传输上、吞吐最多掉 **4×**（[[Strata-OSDI26]] §3）；SGLang 的 allocator 依赖 CPU 侧动态 slicing/concat，**无法被 CUDA graph 捕获**，使「几十微秒的分配」升级为「整条解码路径退出图执行」（[[ECHO-OSDI26]] §2.2）。
4. **跨场景语义、安全与生命周期外溢**：约 65% 的生产编码智能体会话跨超 5 个推理实例（[[Axon-ATC26]]），复用片段常呈非前缀（[[KVLite-ATC26]]）、并发散射—聚集（[[AgentMesh-ATC26]]）、工具间歇驱逐（[[MotifAgent-ATC26]]）或结构化知识更新（[[DAG-KV-ATC26]]）形态；此外，投机解码产生了 **91.6%–96.3%** 被最终丢弃的无效验证 KV（[[BMV-ATC26]]），RL 后训练（[[PrefixFlow-ATC26]]）、机密 GPU 检查点（[[FLASH-ATC26]]）、端侧 TrustZone（[[RS-Infer-ATC26]]）与同态加密推理（[[STRIDE-ATC26]]）亦对 KV 生命周期与状态表示提出了全新要求。

---

## 二、核心机制与技术分类学

### 1. 分级存储卸载、异构协同与容错持久化

围绕 GPU HBM、Host DRAM 与 NVMe SSD 三级存储介质，研究工作探索了「控制面下沉 GPU」「混合精度双副本」「CPU–GPU–SSD 任务/带宽协同」以及「长尾卸载与安全快照」四类机制：

- **GPU 中心化稀疏缓存与零拷贝直写（[[DittoCache-ATC26]]）**：为消除 CPU 编排的管理开销（高达 619 µs）与 CUDA Graph 断裂，完整 KV 按 **token 粒度**存于 CPU 主存，GPU 侧按 **KV-head 粒度**建查询相似度近似缓存（QSAC + 64-token recent buffer），并用离线 GQA query-head 重要性画像为难复用头配置常驻缓存。miss 传输经 **GDRCopy PCIe BAR MMIO** 多线程零拷贝直写并发拼装，把 A40 有效 PCIe 推到 **20.97 GB/s**（峰值 26 GB/s 的 80.7%）；再配跨层查询预测预取与 UVA 双标志位流内轮询，消除 launch bubble 并把解码整步纳入单个 CUDA Graph，在 Hopper 上独家跑通 **1M token** 解码、相对最强卸载基线快 **2.87×**。
- **混合内存「近似—修正」双副本（[[JetFire-ATC26]]）**：「定位主导 token」与「重构精确输出」对精度要求不对称——低比特 KV 难以重建输出，却足以稳定排序主导 token。JetFire 将 KV 解耦为 **GPU HBM 低精度副本（如 K3V2/K4V4）** 与 **Host DRAM 全精度副本**，共享同一套 PagedAttention 逻辑块映射。解码时 GPU 稠密扫描低精度副本得到近似输出与 Top-$k$（默认 256）索引，同时异步由 CPU 读取全精度副本计算修正项并与 GPU Value 阶段计算重叠，以 $O(kd)$ 通信与 $O(S)$ 压缩访存将 256K contexts 下 GPU KV 压缩至 **4.0 GiB**（Qwen3-30B-A3B），NIAH 保持 **96.5%–100.0%**，端到端较 `InfiniGen` 快 **13×–180.5×**。
- **输出贡献感知与 CPU–GPU 动态调度（[[Mosaic-ATC26]]）**：针对块稀疏注意力（如 `Quest`）因 attention sink 使低价值初始 token 霸占稀疏预算、且 CPU 关键路径造成 **60%–90%** GPU 空闲，Mosaic 改用**层内最大范数归一化输出偏差**划分无需 CPU 检索的 streaming heads 与随逻辑块大小线性增长预算的 retrieval heads；运行时由轻量预测器（0.112M 参数）与 GQA 粒度—预算选择器生成任务，放入 CPU 工作线程与多 GPU（UVA 直读）共享的优先级队列协同消化，在 L-Eval/LongBench 保持 **99.6%** FULL 质量的同时实现相对 `Quest(16, 0.05)` **1.9×–3.7×** 的 TPOT 加速。
- **共激活聚类驱动的多 SSD 并行卸载（[[Octopus-ATC26]]）**：针对单 NVMe SSD PCIe×4 带宽墙，Octopus 利用稀疏解码中稳定的 **KVCache 共激活**现象，离线按共激活距离做密度图聚类 + 可控选择性复制（仅增约 **13%** SSD 空间），各簇以全局 round-robin 跨盘条带化；Tier-1 DRAM 只驻留簇 medoid 索引、局部窗口与按「访问频次 × 单次 I/O 挽回时延 / 簇大小」淘汰的热点簇；在线去重后按副本度升序派发到各盘 `io_uring` 队列，8 盘聚合读带宽 **37.67 GB/s**，吞吐超 `InfLLM` **1.42×**、`PQCache` **1.23×**。
- **一次性请求级异构计算卸载与持久化检查点**：
  - [[Chorus-ATC26]] 拒绝让 GPU 每步等待 **196.3%–215.9%** 的算子级 CPU 同步卸载，改在 Decode GPU 达 KV 高水位时经 `Mooncake` over RDMA 把精选长请求的 KV **一次性单向迁移**至 Intel AMX CPU 组独立解码并立即释放 GPU 页，配合 Adaptive SDM 与 ACAR AllReduce 使峰值 Goodput 较纯 GPU `SGLang` 提升 **1.07–1.26×**。
  - [[FLASH-ATC26]] 洞察 KV 脏速率低（$\le 1\text{ GB/s}$）且按 PagedAttention 连续块池化分配，在机密 GPU TEE 下用 `LD_PRELOAD` 拦截分配 + UVM 写错误把 **2 MB** 脏页追踪主动升级，直接在驱动 bounce buffer 封装已加密的 $K_{D2H}$ 密文做混合密钥并发检查点，stop-and-copy 停顿降到平均 **1.2 s**（较 `PhoenixOS` 快 **9.4×**）。

### 2. 前缀局部性调度、生命周期感知与集群全局 KV 路由

当 KV Cache 从单请求内部延伸至多轮对话、大规模共享前缀批处理与跨节点多实例集群时，核心矛盾转向「加载与重算权衡」「微架构缓存局部性」「跨机数据搬运」与「工具间歇期驱逐保护」：

- **计算窗口预算驱动的加载—重算权衡（[[CacheSched-ATC26]]）**：基于实测有效带宽建立轻量解析性能模型，在 Worker 侧将当前正在执行批次的预测 GPU 计算时间 $T_{\mathrm{budget}}$ 直接折算为本轮可异步从 Host DRAM 加载的 KV token 上限 $L_{\mathrm{load}}$，**超出预算的匹配前缀放弃加载而由 GPU 动态重计算**，彻底消除 **9.8%–27.4%** 的非抢占式 DMA 停顿；同时两级异构自适应路由器（节点间快照 + 节点内实时探测）绕开传输拥塞节点，联合将 A100/64 卡 A10G 吞吐推升至 `SGLang` 的 **2.61× / 2.17×**（路由器贡献总收益的约 81%–88%）。
- **前缀同质性调批与 $O(\log W)$ 索引（[[Feather-ATC26]]）**：揭示批次内共享同一长前缀的纯同质批可通过空间与时间局部性使 L2 复用与 DRAM 带宽利用率高出混合批 40% 以上（混入单个异构请求即可令吞吐骤降近 2 倍），因此**适度小的同质批在长 decode 扫描下反超大而异构的批次近 2 倍**；针对传统 Radix 树遍历 CPU 开销达 GPU 执行时间 31.2%–51.8% 乃至数倍的问题，设计累积块哈希向量 **Chunked Hash Tree（CHT）** 将检索降至 $O(\log W)$（CPU 开销压至 GPU 执行时间的 **1% 以下**），并以 decode 吞吐为奖励的 UCB Contextual Bandit 动态决定成批停止时机，在 100 前缀组下达 `vLLM (FCFS)` 吞吐的 **10×**。
- **「计算向数据移动」的跨实例全局 KV 感知（[[Axon-ATC26]]）**：针对编码智能体「平均 33.5K 长历史 + 3.7K 短新提示词」且会话碎片散落多个实例的现实，Axon 按 `session_id` 全局追踪分布于各实例 HBM 与 CPU 内存的 KV 块，借助**非对称查询上下文并行（AQCP）**在 AxonMaster 执行线性层并仅广播轻量的 Query 张量至持有碎片的历史实例（AxonLet）原位执行注意力、回传 $(O^i, LSE^i)$ 融合归并（将 LLaMA-7B 单次搬运量从 17.6 GB 压缩 **9.8×** 至 1.8 GB）；对于被逐出的碎片，则在多欠载实例间并发调度 CPU-to-GPU 恢复以吃满集群聚合 PCIe 带宽，将 TTFT 拐点推高 **1.67×–2.25×**。
- **结构感知调度与分层 TTL 保护（[[MotifAgent-ATC26]]）**：由于传统 Serving 后端对工具执行间隙后的复用意图失明，MotifAgent 将运行时可复现工具子图（Motif）状态作为 `StructuredRequestHints` 透传给 `SGLang`，实施条件前瞻子树评分调度（SAS），并将 KV 划分为系统/Motif 稳定前缀阶梯与动态观测证据区间，分配随层级加权的保留优先级与过期 TTL，在显存受限时优先驱逐动态观测块，将早驱逐率从粗粒度保留的 5.13% 压降至 **0.77%**。

### 3. 非前缀语义重组、位置重对齐与图引导知识注入

传统前缀树要求复用片段严格处于序列起始且上下文逐 token 一致；面向多智能体串并联与知识增强场景，多篇研究打破了位置与连续性限制：

- **头感知关键头重算与 RoPE 逆旋转（[[KVLite-ATC26]]）**：揭示位置无关直接拼接 KV 会引发**注意力熵持续扩散**与 RoPE 相位失配。KVLite 发现主导语义关联的**关键头（critical heads）**在序列早期即具备位置持久性，因而在系统提示词阶段在线基于注意力熵门控与集中度识别每层 Top-$k$ 关键头（跳过均匀分散层），借助临时隐状态逐层传播完成部分重算，并对复用片段施加 RoPE 逆旋转恢复相位；同时拆解 Agent 执行图为波前流水线压缩关键路径，实现 **2.1×–3.9×** TTFT 加速，相近延迟下精度超越 `CacheBlend` **10.3%**、`DroidSpeak` **4.5%**。
- **分支独立性屏蔽与 RoPE 原地重对齐（[[AgentMesh-ATC26]]）**：针对多智能体 scatter–gather 汇总中 $O(N^2)$ 串行延迟与掉队者阻塞，提出 **Branch-Parallel Prefill（BPP）**——在 Prefill 阶段屏蔽弱关联兄弟分支间的交叉注意力（仅关注共享 Supervisor 前缀与自身），使任一 Worker 开始吐出即可经速率自适应流水线（DES）流式并行预填充；进入 Decode 前在 GPU 上利用 RoPE 旋转不变性执行耗时不足 **1 ms** 的原地线性旋转重对齐拼接，再执行完整全注意力综合，将汇总延迟降低 **8%–61%**。
- **结构解耦的知识 token KV 注入与 DAG 传播（[[DAG-KV-ATC26]]）**：针对 RAG 将文档序列化进 Prompt 引发的重复预填充及 `CacheBlend` 等片段缓存重组的高重算代价，DAG-KV 离线将双向知识三元组编码为独立层间 KV token 持久化存储；在线先恢复查询特定的终止感知 DAG，直接将选中知识 KV 注入注意力层后通过单步有界多跳矩阵传播 $\bar{P}^{\le h_q}$ 重建结构推理路径。该设计使单次知识增删仅失效 **2 个 KV token**（更新代价较 `CacheBlend` 低 **229×**），单请求 TTFT 稳定降至 **0.14–0.15 s**，并在 2-hop/$\ge 3$-hop 推理上将 Answer-token 召回率推升至 **0.808 / 0.575**。

### 4. 同态压缩与跨域生命周期拓展（投机、训练与安全）

- **全生命周期 INT2 同态压缩（[[HACK-ATC26]]）**：针对存储量化（`CacheGen`、`KVQuant`）每步需反量化回 BF16 而带来 **17.2%–37.9%** JCT 惩罚的问题，HACK 使 KV 在 Prefill 生成、低带宽网络传输、Decode 存储与注意力矩阵乘全周期保持**非对称 INT2**（临时 $Q/P$ 为 INT8），直接在压缩域展开矩阵乘，并通过预存分区整数和（**累加消除 SE**，仅占 **2.2%–2.7%** 显存）将逐元素反量化压降至线性 epilogue，辅以将未满块保留在 BF16 缓冲（**RQE**，占 **0.24%–0.51%** 显存）避免重校准，平均 JCT 较 BF16 降 **59.3%–70.9%**、较 `CacheGen`/`KVQuant` 降 **37.4%–52.3%**，Decode 峰值显存压至 **51.4%–63.0%**。
- **投机解码分阶段同构 KV 交接（[[BMV-ATC26]]）**：将单体验证拆分为 `S1 (Drafting) → S2 (Pruning) → S3 (Verification)`，其中 S2 复用目标模型前 $L$ 层（约 60%–66% 深度）配合 Tuned Lens 与候选受限投影早剪低置信度分支，并将 S2 产出的 KV 组织为 **Prefix DAG + 同构前缀分页管理器**直接移交 S3（单卡零拷贝、多卡页级双缓冲重叠），仅从第 $L+1$ 层执行残差精确验证，使验证侧 KV 显存占用降低 **30.9%**，较 `EAGLE-3` 提速 **1.29×–1.31×**。
- **RL 训练时 KV 与梯度边界（[[PrefixFlow-ATC26]]）**：在 GRPO 等多 rollout 训练中，证明因果掩码下前缀与后缀的完备紧致耦合边界恰好为前向只读 $K/V$ 与反向累加梯度 $gK/gV$，且前缀反向对上游伴随量呈线性（前缀梯度叠加原理）。由此将 $N$ 条轨迹解耦为「一次前缀前向 + $N$ 组后缀微批次 + 一次延迟前缀反向」，期间休眠的其余前缀保存激活 $\mathcal{A}_1$ 异步卸载至 Host pinned pool，不仅使 Phase-B 峰值 HBM 降低 **20.3%–59.1%**、actor 更新加速 **6.1×**，且允许 CP 独立负载均衡、PP 逐 stage 局部切换与 MoE Rollout Routing Replay。
- **安全与端侧加密内存域 KV 维护**：
  - [[STRIDE-ATC26]] 在基于 CKKS 同态加密与 MPC 的安全自回归解码中，设计跨头交错 SIMD 打包并针对增量 KV Cache 提出融合 BSGS 旋转偏移的**掩码–旋转–合并**三步原地更新，将 LLaMA-7B 单步 KV 布局旋转维护从 `Nexus` 的 8,190 次骤降至 **127 次**，消除运行时布局重排瓶颈。
  - [[RS-Infer-ATC26]] 在移动端 ARM TrustZone 与 EL2 Stage-2 页表可回收隔离内存（RS-Memory）中协同缓存模型权重与历史 KV cache，利用「权重回收仅需清零、KV 回收需加密写回（附认证加密与防回滚计数器）」的代价不对称性设计两阶段回收，将 128 MB 回收延迟降至 **2.89 ms**，使双阶段移动 Agent 工作流相对纯 TrustZone 基线提速 **14.15×**。

---

## 三、OSDI 2026：卸载路线三分与「三笔税」诊断

朴素卸载失败不是因为「PCIe 太慢」这一笼统理由，而可拆成三笔互不相同的税——**缓冲税**（staging buffer 白占 HBM 且同一份 KV 搬两次）、**管理税**（CPU 侧动态分配/DMA 启动开销及 CUDA graph 断裂）、**传输税**（互联带宽与并发度不足）。每篇系统只消一笔，因此硬件依赖与适用边界完全不同：

| 系统 | 攻哪笔税 | 朴素卸载失效的量化诊断 | 核心机制 | 硬件前提与适用边界 |
|---|---|---|---|---|
| **[[ECHO-OSDI26\|ECHO]]** | 管理 + 传输 | 一次 alloc+free 约 **12 µs**；graph 对稀疏模型值 **1.5×**，但每层都 evict/recall 使 piecewise graph **在所有层被切断** | GPU 侧**定长整型元数据** + in-graph allocate/free/recall；top-$k$→top-$p$ + EMA 阈值做**选择结果不变**的预取 | 8×H20、**64 GB/s PCIe Gen5**；仅原生稀疏（DSA/MLA）解码，prefill 建议关闭卸载；C2C 会削弱 recall 成本也削弱预取价值 |
| **[[DirectKV-OSDI26\|DirectKV]]** | 缓冲 | 朴素零拷贝 PCIe 上慢 **20× 以上**（1122 vs 56 ms）、C2C 上仍慢 **2×**；L2 命中率 **77% → 32.3%** | CPU-memory-aware tiling（B 块 stationary，$O(n^3)\to O(n^2)$）+ SMEM 复用 + 投影/注意力融合 | **C2C 900 GB/s 双向 / 450 单向**（PCIe 约 **7×**）；单机 dense MHA/GQA、8B–30B；PCIe 上作者自陈只是「容量扩展」 |
| **[[Strata-OSDI26\|Strata]]** | 传输（按带宽利用率度量） | 页 32 传 8192 token 仅得 PCIe 5.0 理论带宽 **22%**，GH200 上 **5%**；**74%** prefill 阻塞、吞吐掉 **4×** | **GPU kernel 做搬运**（2 block×1024 线程 = **48 GB/s**，prefill 损失 <5%）+ layer-first/page-first 解耦 + delay-hit 调度 | H200（**64**）/ GH200（**384**）/ NVMe（7 GB/s）；dense KV、prefill 主导；带宽提升不自动变现 |

**第四极是「不搬」。** [[EcoServe-OSDI26]] 指出 LLaMA-30B 单节点 prefill 的 KV 生成速率即需 **39 GB/s = 400 Gbps**，故商品以太网（10–25 Gbps）集群上应以「时间维度分离 + KV 全程本地」的 PaDG 取代 FuDG，相对 Mooncake 提升 **2.40×**。四条路线由**网络带宽 × 注意力形态**几乎唯一确定：≤25 Gbps → 不搬（PaDG）；PCIe + dense KV + prefill 主导 → Strata；PCIe + 原生稀疏 + 解码主导 → ECHO；C2C ≥450 GB/s + dense MHA/GQA → DirectKV。四者且**不共享指标**（吞吐与 ITL、延迟与显存、同 TTFT 下吞吐、goodput），跨论文比较前须先对齐口径。

### 1. 三种「正确性契约」+ 互联代际决定瓶颈形态

ATC 2026 的卸载谱系基本是一条精度—带宽曲线（见 §四 表）。OSDI 三条路线都拒绝再动精度，但契约互不相同：ECHO 是**选择结果等价**（guaranteed recall 补齐 top-$k$，预取只影响时机）、DirectKV 是**数值等价**（attention 数学不变，只删 staging 缓冲）、Strata 是**语义不变、时机可变**（延迟后果交调度器）。后果是三者收益无法放进同一张「精度—加速比」图。

互联代际决定瓶颈落在哪一层，三篇构成一组反证：DirectKV 证明带宽是**必要条件**（同一 kernel 在 C2C 上把 attention 延迟降最多 **4.2×**，而 PCIe 上零拷贝本身慢 20×）；Strata 证明带宽**不充分**（GH200 的 384 GB/s 只被用出 150 GB/s，Strata-IO-GH 仍打不过 PCIe 上的完整 Strata）；ECHO 指出带宽提升会**反向削弱某些优化**（C2C 让 recall 变便宜，同时让「用预取隐藏 recall」贬值并移动 indexer/recall 交叉点）。判据：换互联代际时瓶颈从「搬运」迁移到「布局与调度」，此时 kernel 重铺与 GPU 辅助 I/O + 调度互补而非替代。

### 2. 它们如何修正/限定 ATC 2026 的卸载与分级缓存结论

- **【印证】「带宽不够」的真因是并发度与小传输尺寸。** [[DittoCache-ATC26]] 用 GDRCopy posted writes 把 A40 有效 PCIe 推到 **20.97 GB/s（峰值 80.7%）**；[[Strata-OSDI26]] 以 Little's Law（$X=C\cdot S/L$）给出解析解释，并分别用 GPU 并发与 I/O kernel 打满 $C$、$S$。同病灶两条解，且 Strata 证明该病灶在高带宽平台上**更严重**（GH200 上页 32 只有 5%）。
- **【演进】ATC 的「计算窗口预算 + 超限重算」只是半个解。** [[CacheSched-ATC26]] 以批量计算时间折算可加载上限、超出部分改由 GPU 重算，消除 9.8%–27.4% 停顿；Strata 的归因把它拆开：**仅调度**（等价思路）**1.8×**、**仅 I/O** **2.3×**、叠加 **3.2×–5×**，低请求率下调度收益更大、高请求率下 I/O 成主瓶颈——即「放弃加载改重算」只是把 I/O 暴露转成算力消耗。Strata 的 `loading_bound=100` 与 CacheSched 的 $L_{load}$ 是同一思想的两实现（先验比值 vs 在线模型）。
- **【冲突/限定】ATC 的「精度/稀疏换带宽」在 C2C 域内被重新定价。** [[JetFire-ATC26]]、[[Octopus-ATC26]]、[[Mosaic-ATC26]]、[[DittoCache-ATC26]] 都以 PCIe 约 64 GB/s 为隐含前提，用复杂度换字节数。[[DirectKV-OSDI26]] 给出边界：互联升到 450 GB/s 后重复搬运的 20× 惩罚降到 2× 且可被 tiling 抹平——「压字节」的边际收益下降、「改访问顺序把压力搬回 HBM」上升。这不是推翻 ATC，而是补上定义域：**互联 ≤ 约 64 GB/s 时成立**。
- **【冲突】「近似预取」与「无损预取」划出两条可信度预算。** [[ECHO-OSDI26]] 以 InfiniGen（跨层）、FreeKV（跨步）为反例，主张近似预取必引入精度损失；[[JetFire-ATC26]] 则用低比特全扫描 + 有限全精度修正保住 NIAH 96.5%–100%。场景因此分成「需逐位可复现质量审计的在线服务」与「可容忍 NIAH 掉分的吞吐场景」，混用两套口径得出「无损」结论是常见误读。

## 四、跨论文对比与架构张力

| 系统 | 作用范围 / 阶段 | 存储层级与状态表示 | 核心调度 / 优化机制 | 关键量化收益与核心局限 |
|---|---|---|---|---|
| **[[DittoCache-ATC26]]** | 单机/TP/PP 稀疏解码 | CPU token 级 + GPU head 级 QSAC | GDRCopy BAR 零拷贝写、流内双标志 CUDA Graph、跨层预取 | A40 带宽 **20.97 GB/s**、Hopper 跑通 **1M**；依赖相邻步查询相似性与 NVIDIA BAR |
| **[[JetFire-ATC26]]** | 单机/TP 长上下文解码 | GPU 低比特（K3V2/K4V4）+ Host 全精度 | 双分页同步映射、近似扫描 + $k=256$ CPU 修正与 Value 重叠 | Qwen-30B 256K GPU KV 降至 **4.0 GiB**、NIAH **96.5%+**；总内存增加 17%–26% |
| **[[Mosaic-ATC26]]** | 单机/EP 块稀疏解码 | GPU 驻留 sink/局部窗 + CPU 块稀疏 KV | 层内输出范数预算、流/检索头分化、共享优先级队列双端协同 | 较 `Quest(16,0.05)` TPOT 快 **1.9×–3.7×**；离线需约 8 小时标定输出偏差标签 |
| **[[Octopus-ATC26]]** | 多 NVMe SSD 长前缀服务 | DRAM（medoid+热点簇）+ 多 SSD 条带 | 共激活图聚类与选择性复制、副本度均衡 `io_uring` 批量读取 | 8 盘聚合 **37.67 GB/s**、吞吐超 `InfLLM` **1.42×**；离线构图平均 **12.15 分钟** |
| **[[Chorus-ATC26]]** | GPU–CPU 异构长尾解码 | Prefill/Decode GPU + AMX CPU DDR5 | KV 高水位触发 RDMA 一次性单向整请求迁移、Adaptive SDM | Goodput 超纯 GPU `SGLang` **1.07–1.26×**；依赖高端 AMX 池且跨端精度不对等 |
| **[[CacheSched-ATC26]]** | 集群分级前缀缓存调度 | GPU 显存 + Host DRAM（HiCache） | 批计算窗口作加载预算（超限重算）、两级成本感知与拥塞路由 | 消除 **9.8%–27.4%** 停顿、吞吐超 `SGLang` **2.17×–2.61×**；81%–88% 收益来自路由 |
| **[[Feather-ATC26]]** | 单机高前缀共享批调度 | GPU HBM 前缀缓存（vLLM / SGLang） | $O(\log W)$ CHT 哈希向量 + UCB Bandit 同质批早停优化 L2 复用 | 100 前缀组超 `vLLM` **10×**、CPU 开销低于 **1%**；仅限单卡且不适用非前缀复用 |
| **[[Axon-ATC26]]** | 跨实例分布式智能体 | 分布式 GPU HBM + Host CPU 全局视图 | 计算向数据移动（AQCP 播 Query 归并 LSE）、集群聚合 PCIe 恢复 | KV 搬运减 **9.8×**、容量上限升 **1.67×–2.25×**；依赖「短提示词+长历史」特征 |
| **[[KVLite-ATC26]]** | 多智能体非前缀预填充 | GPU/CPU 分层缓存 + 临时隐状态 | 提示词在线关键头部分重算 + RoPE 逆旋转、波前 DAG 关键路径调度 | TTFT 加速 **2.1×–3.9×**、较 `CacheBlend` 精度高 **10.3%**；需读写注意力权重矩阵 |
| **[[AgentMesh-ATC26]]** | Scatter–Gather 多智能体 | 按分支独立预填充 KV + 原地拼接 | 屏蔽跨分支 Prefill（BPP）+ 小于 1 ms RoPE 原地重对齐 + DES 流控 | 汇总延迟降 **8%–61%**、端到端降 **40.6%–62.4%**；依赖并行分支低交叉注意力前提 |
| **[[DAG-KV-ATC26]]** | 知识增强与结构化 RAG | 离线层间知识 KV Store + 双层图索引 | 终止感知 DAG 恢复 + 单步有界矩阵注意力后传播 | 单条编辑仅失效 **2 token**、TTFT **0.14–0.15 s**；离线抽取需 1–26 小时 |
| **[[HACK-ATC26]]** | 异构低带宽 PD 分离 | 全周期非对称 INT2 + SE/RQE 轻量元数据 | 压缩域同态矩阵乘（INT8 Tensor Core）、免逐迭代反量化 | JCT 较 BF16 降 **59.3%–70.9%**、较 `CacheGen` 降 **37.4%–48.5%**；平均精度降 1.24% |
| **[[BMV-ATC26]]** | 投机解码分阶段验证 | Prefix DAG + 同构前缀分页 KV 池 | S2 前 60%–66% 层早剪 + 零拷贝/双缓冲续接 S3 残差验证 | 验证 KV 显存降 **30.9%**、较 `EAGLE-3` 快 **1.30×**；极高并发大 batch 下收益收敛 |
| **[[PrefixFlow-ATC26]]** | RL 后训练 rollout 组 | 热 KV/gKV（HBM）+ 休眠非 KV 激活（CPU） | 三阶段解耦（一次前缀正/反向 + $N$ 次后缀），打通 CP/PP/卸载 | 峰值 HBM 降 **20.3%–59.1%**、actor 加速 **6.1×**；需前沿占比高且依赖 dropless MoE |
| **[[MotifAgent-ATC26]]** | 有状态工具调用 Agent | SGLang Radix-Tree 稳定/动态分段 | 运行时透传结构提示（SAS）与分级加权 TTL 保留优先级 | 早驱逐率从 5.13% 降至 **0.77%**、P50 降幅最高 **42.6%**；依赖离线编译静态 Motif 库 |
| **[[FLASH-ATC26]]** | 机密 GPU 推理容错 | GPU TEE CPR 密文直接封装入检查点 | `LD_PRELOAD` UVM 2 MB 写错误追踪 + 混合密钥跳过二次加解密 | 检查点停顿平均 **1.2 s**（快 **9.4×**）；Trusted I/O 普及后混合密钥优化将退役 |
| **[[STRIDE-ATC26]]** | HE–MPC 安全自回归解码 | 跨头交错对角编码 CKKS 密文缓存 | 离线权重重排 + 掩码–旋转–合并增量更新融合 BSGS 偏移 | KV 旋转维护由 8,190 次降至 **127 次**、加速 **3.33×–3.83×**；仅适配标准 MHA 解码 |
| **[[RS-Infer-ATC26]]** | 移动端 TEE 多模型推理 | EL2 `S2PT` 可回收安全内存 + 加密换出盘 | 访问/管理权限解耦、工作流预取、权重清零优先的两阶段回收 | 回收 128 MB 仅 **2.89 ms**、Agent 加速 **14.15×**；依赖内核/硬件 NPU 复位信任 |
| **[[xMaaS-ATC26]]** & **[[CacheFS-ATC26]]** | 云集群资源刻画与协同 | 生产显存池与宿主机 DRAM 共享池 | 实证量化低 KV 实占、PD 失衡及权重 P2P 与 KV 卸载内存竞争 | 揭示 99% 预留 vs 个位数实占痛点；亟需跨服务/跨缓存类型弹性配额治理 |

### 关键架构张力与演进脉络

1. **「数据向计算移动」vs.「计算向数据移动」的设备边界重构**：在存储卸载谱系中，[[DittoCache-ATC26]] 与 [[Octopus-ATC26]] 坚守以 GPU 为计算核心，通过 GDRCopy 直写、多 SSD 并行条带与跨层预取加速「数据拉回 GPU」；[[Chorus-ATC26]] 与 [[Mosaic-ATC26]] 则突破设备边界，将长尾稠密解码或高性价比块稀疏任务主动卸载/动态调度至具备高容量 DDR5 或 AMX 算力的 CPU；而 [[Axon-ATC26]] 在集群尺度完成范式反转——不再跨网络搬运十余 GB 的会话 KV 碎片，而是只广播轻量的 Query 向量让注意力计算直接奔赴驻留节点，与单机端到端搬运形成鲜明代际对照。**OSDI 2026 推进到第三形态「计算下沉到访存路径」**：[[DirectKV-OSDI26]] 的 kernel 直接解引用 host-pinned KV（计算去找数据、数值不变），[[Strata-OSDI26]] 让 GPU 用小 kernel 承担 I/O 本身，而 [[ECHO-OSDI26|ECHO]] 保留「数据回 GPU」形态、把战斗转移到图执行与管理面。分野不再是「谁搬数据」，而是**哪一侧承担搬错的代价**。
2. **「加载/传输」「局部重计算」与「近似—修正」的精度—延迟博弈**（OSDI 2026 新增第四条：**「无损但不能零成本」**——[[ECHO-OSDI26]] 的无损预取在 0.97–0.99 命中率下端到端只有 **4%** 收益，[[Strata-OSDI26]] 即便优化 I/O 后仍有 **24%** prefill 在等加载）：面对慢速介质恢复瓶颈，各系统展现出差异化的补偿哲学：[[CacheSched-ATC26]] 在严格数学等价前提下利用计算空窗决定放弃加载并由 GPU 重算；[[KVLite-ATC26]] 与 [[AgentMesh-ATC26]] 以可控精度假设换取数倍加速（仅重算关键头或屏蔽兄弟分支交叉注意力）；[[JetFire-ATC26]] 则敏锐区分排序精度与重构精度，用低比特全扫描加少量全精度异步修复规避硬驱逐不可逆的信息丢失；而 [[HACK-ATC26]] 直接将压缩格式同态贯通至计算内核，从源头消除格式转换损耗。
3. **「严格前缀匹配（Prefix）」vs.「位置无关组装（Non-Prefix / Graph）」**：[[Feather-ATC26]]、[[CacheSched-ATC26]] 与 [[MotifAgent-ATC26]] 均在严格前缀树语义下深耕硬件 L2 局部性、成本路由或抗工具间隙逐出，保持与原生注意力绝对无损的数学等价；而面向多智能体交错拼装与知识图谱注入的 [[KVLite-ATC26]]、[[AgentMesh-ATC26]] 与 [[DAG-KV-ATC26]]，则依靠 RoPE 位置重对齐与受控注意力传播解除了前缀位置锁定，使复用单位下探至局部片段甚至单条三元组（2 个 KV token）。
4. **「静态孤立预留」vs.「全系统资源与生命周期协同」**：[[xMaaS-ATC26]] 揭示的「个位数 KV 实占却占满 99% 显存」、[[CacheFS-ATC26]] 指出的「Host DRAM 权重缓存与 KV 卸载静态争用」、[[RS-Infer-ATC26]] 面临的「安全内存滞留挤压移动 OS 应用」以及 [[PrefixFlow-ATC26]] 解决的「训练图耦合阻塞激活卸载与并行策略」，共同印证 KV Cache 管理已不再是推理引擎内孤立的分配器问题，而演变为横跨 OS 内存管理、集群冷启权重分发、分布式并行调度与安全边界的全局资源协同问题。
5. **硬件微架构与控制面协同的精细化**（OSDI 2026 追加：[[ECHO-OSDI26]] 把元数据改为 GPU 定长整型 tensor 以进入 CUDA graph，卸载专属开销降到 **1.15 ms = 全层解码延迟的 0.28%**；[[DirectKV-OSDI26]] 用 SMEM 分区复用把「无 buffer」的成本转嫁给 L1 容量与 tile 上限）：多个系统证明软件层数据结构必须贴合底层硬件边界——[[DittoCache-ATC26]] 借助流内双标志与双粒度彻底消除主机侧调度气泡；[[Feather-ATC26]] 用扁平哈希向量 CHT 替代高 CPU 消耗的基数树并对齐 GPU L2 预取特征；[[FLASH-ATC26]] 利用 PagedAttention 连续块分配特性以 2 MB 写错误摊销 512 倍缺页开销；[[STRIDE-ATC26]] 将增量 KV 维护与 FHE BSGS 旋转偏移合并，将密码学旋转开销压缩逾 60 倍。

---

## 五、开放挑战

1. **宿主机 DRAM 与 PCIe 总线的多组件动态争用治理**：在现代推理节点中，P2P 权重缓存（[[CacheFS-ATC26]]）、分级前缀 KV（[[CacheSched-ATC26]]）、全精度或稀疏 KV 卸载（[[JetFire-ATC26]]、[[DittoCache-ATC26]]）、CPU 协同解码（[[Chorus-ATC26]]、[[Mosaic-ATC26]]）及 SSD 通道（[[Octopus-ATC26]]）同时共享同一片 Host DRAM、内存控制器与 PCIe 通道。如何建立统一、负载感知的跨子系统动态内存配额与 PCIe 带宽 QoS 调度（而非依赖静态手工上限），仍是生产落地的首要空白。OSDI 2026 把这条空白**变成硬约束**：[[BatchGen-OSDI26]] 稳态 decode 每 64 token 就把全批 KV 回写主机、[[Strata-OSDI26]] 的 I/O kernel 与 prefill 抢 SM（默认仅 2 个 block）、[[Prism-OSDI26]] 的权重加载占用同一 PCIe（每卡仅留约 30 MB 缓冲）、[[DirectKV-OSDI26]] 把全部 KV 放进**不可换出的 pinned** 内存。三者目前没有任何跨子系统仲裁。
2. **面向新型注意力架构（MLA / 原生稀疏 / 线性注意力）的适配迁移**：当前多项高精度低成本优化高度依赖标准 MHA/GQA 头特征或二次 Prefill 开销假设——如 [[Mosaic-ATC26]] 在原生 token 级稀疏索引器（如 DeepSeek MLA/Lightning Indexer）上其输出感知预算机制不再直接适用；[[STRIDE-ATC26]] 仅适配标准 MHA 解码；[[CacheSched-ATC26]] 亦指出随着稀疏与线性注意力大幅压低 Prefill 访存计算比，依赖计算窗口掩盖加载的收益空间将被重塑。OSDI 2026 从两侧收窄了这一缺口：[[ECHO-OSDI26]] 首个把**原生稀疏（DSA）**卸载做完整（但明言 block-wise 稀疏 NSA/MoBA 与 GQA 需改元数据粒度与 kernel），[[DirectKV-OSDI26]] 坦承融合 kernel 要求显式 K/V 张量、MLA 与线性/稀疏注意力需重写 tiling。合起来说明：**可迁移的是控制面（元数据、调度、图兼容），数据面必须按注意力形态重写**——[[Strata-OSDI26]] 的「页」语义在 MLA latent cache 下同样需重定义，三家在同一处收口。
3. **离线预处理摊销与高动态可变工作负载的矛盾**：[[Octopus-ATC26]]（平均 12.15 分钟构图）、[[DAG-KV-ATC26]]（1–26 小时三元组抽取与 17.5–19 小时适配器训练）、[[Mosaic-ATC26]]（约 8 小时偏差标注）及 [[BMV-ATC26]]（Tuned Lens 训练）均存在显著的离线准备开销；同时，[[Axon-ATC26]] 假定历史只读追加、[[MotifAgent-ATC26]] 依赖静态冻结 Motif 库、[[KVLite-ATC26]] 假定系统提示词决定关键头。面对上下文动态改写（如摘要压缩）、高频繁微调模型迭代与复杂动态分支 Agent 轨迹，仍缺乏免离线、低抖动的在线自适应 KV 演进机制。
4. **路线选择的硬件定义域尚未被系统化**：[[DirectKV-OSDI26]] 的结论只在 GH200 单机、8B–30B、dense KV 上成立，[[Strata-OSDI26]] 只在 H200/H20/GH200 三档互联上验证，[[ECHO-OSDI26]] 只有 8×H20 + 64 GB/s 一套平台，三家都缺**同一模型跨互联代际的对照曲线**。GB200 双 GPU 共享 C2C、Vera 预期 1.8 TB/s 与 CXL 内存池会同时改变三家的收益结构；建立「互联带宽 × 模型形态 → 卸载路线」的定量选择模型比在单一平台上微调更有价值。
5. **异构集群拓扑约束下的弹性伸缩与安全演进**：[[xMaaS-ATC26]] 指出生产机房内接入交换机（ASW）域的同构 GPU 约束使跨卡型 PD 分离面临带宽墙，如何与 [[HACK-ATC26]] 的同态压缩、[[Chorus-ATC26]] 的本地 AMX 协同及 [[Axon-ATC26]] 的跨实例调度有机整合尚待探索；而在机密计算侧，随着 Intel TDX Connect、AMD SEV-TIO 与 NVIDIA Blackwell TEE-I/O 等硬件 Trusted I/O 消除软件 bounce buffer（[[FLASH-ATC26]]），如何在无中介拷贝的硬件加密直通路径下重建细粒度 KV 状态追踪、热迁移与防侧信道保护亦是下一步关键课题。
