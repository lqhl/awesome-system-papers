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

MLSys 2026 的一批工作则打开两条上述路线都没覆盖的边界：一是**解码侧重读的消除**——既不压缩字节也不丢 token，转而复用同一条解码流里相近 query 已算出的注意力结果（[[MAC-Attention-MLSys26]]）或直接跳过 softmax 贡献可忽略的块（[[BLASST-MLSys26]]）；二是**承载 KV 的硬件层级本身可以换**——片上 SRAM 流水线（[[SHIP-MLSys26]]）、C2C 紧耦合（[[SuperInfer-MLSys26]]）与消费级 PCIe x8 的显存预算（[[LocalityAware-BeamScheduling-MLSys26]]）三种平台把同一个「容量墙」换算成了完全不同的瓶颈（详见 §二.5、§三）。

NSDI 2026 的这一批（[[Symphony-NSDI26]]、[[FastServe-NSDI26]]、[[Libra-NSDI26]]、[[DroidSpeak-NSDI26]]、[[PlanetServe-NSDI26]]、[[Agentix-NSDI26]]）把重心从「搬得动」转到**「谁决定搬多少、什么时候搬」**：驻留的判据从「显存够不够」变成「应用会不会再来」（advisory 提示、程序边界、会话间隙），搬运粒度也从层/块进一步拆到 **chunk** 与**层内优先级**。它们与前面几批的关系是**演进而非冲突**：四笔税的诊断不变，变化的是税基——调度器可以用请求侧的已知信息提前把税付掉。

---

## 一、问题空间与负载现实

在自回归解码阶段，每生成一个新 token 都需扫描全部历史上下文的 KV 状态，使访存带宽与显存驻留成为主导约束，并在真实生产系统与新兴负载中表现为四重结构性矛盾：

1. **HBM 容量爆炸与长度偏斜驻留**：KV Cache 体积随上下文长度、层数与批大小线性膨胀。[[DittoCache-ATC26]] 指出 Qwen2.5-14B-Instruct-1M 在 512K 输入下产生 93.75 GB KVCache，达到其 28 GB bf16 权重体积的 3.3 倍；[[JetFire-ATC26]] 测得 Llama-3.3-70B 在 2×H100（80GB）上仅 52.9K tokens 即耗尽 HBM；[[Octopus-ATC26]] 指出 326 GB 模型在 512K 序列下 KV Cache 可达 2.25 TB。同时，[[Chorus-ATC26]] 揭示在线长度偏斜负载下，少数长尾请求对 HBM 的核心杀伤并非单步算力，而是**「容量 × 持久驻留时间」**，使系统在带宽远未饱和前便因显存触发高水位而被迫挤压短请求准入。NSDI 2026 把这条「驻留时间」再改写一次：[[Symphony-NSDI26]] 的多轮会话里 KV 必须在两次请求的**不可预测间隔**内一直活着——单纯保留时 **54 个并发请求**就能打满 LLaMA-3-8B 的显存，而丢弃重算在 ShareGPT 里超 3 轮后一半以上的 prefill token 是白算的；更麻烦的是「cache 在哪、会话就只能去哪儿」，实测中位负载倾斜达 **3.1×**。于是「留不留」从一个容量问题变成**调度与搬运的联合问题**。MLSys 2026 把同一矛盾换到三条新负载轴上：[[Kitty-MLSys26]] 测得 LLaMA3-70B 服务 32 条 128K 序列需超过 **1.2 TB** KV（约为权重的十倍），而 B200 只有 **192 GB**；[[LocalityAware-BeamScheduling-MLSys26]] 把 KV 的自变量从「长度」换成「路径数」——test-time compute 的 16 条 beam 已让 KV 占总显存 **55%** 以上、64 条超过 **80%**；[[SkipKV-MLSys26]] 指出推理模型的冗长 CoT 让 KV 成为一阶项，batch 10 时 KV 约为权重的 **2.5 倍**。
2. **集群「高预留、低实占」与宿主机内存争用**：[[xMaaS-ATC26]] 对超 10 万卡生产集群（365.8M GPU-hours）的 6 个月追踪表明，线上显存长期被占满至 **80%–95%**（某 4B 模型近 99%），但 KV Cache 实际占用率多在**个位数**；在 PD 分离模式下，Decode 池 KV 实际占用率为 **30%–60%**，而 Prefill 池峰值仅 **约 7%**，凸显了静态预分配机制的严重空转。与此同时，在节点宿主机侧，[[CacheFS-ATC26]] 指出主机 DRAM 正日益由模型权重缓存与 KV Cache 卸载共享，双方静态切分缺乏协同。
3. **跨层级传输与 CPU 协调成为关键路径瓶颈**：将 KV 卸载至 Host DRAM 或 NVMe SSD 后，传统以 CPU 为中心协调的稀疏解码方案（如 `RetroInfer`、`FreeKV`）受困于缓存管理延迟、小块 `cudaMemcpyAsync` DMA 启动开销以及 CUDA Graph 碎片化，有效 PCIe 带宽与 GPU 吞吐反被严重拖累（[[DittoCache-ATC26]]、[[Mosaic-ATC26]]）。在分级前缀缓存与 PD 分离场景下，非抢占式加载停顿占 SGLang GPU prefill 计算时间的 **9.8%–27.4%**（[[CacheSched-ATC26]]），低带宽云实例（10–50 Gbps）上的跨节点 KV 传输更可占作业完成时间（JCT）的 **42.2%**（[[HACK-ATC26]]）。OSDI 2026 把这一数字推向极端：长上下文分级缓存中 **74% 的 prefill 时间**阻塞在 KV 传输上、吞吐最多掉 **4×**（[[Strata-OSDI26]] §3）；SGLang 的 allocator 依赖 CPU 侧动态 slicing/concat，**无法被 CUDA graph 捕获**，使「几十微秒的分配」升级为「整条解码路径退出图执行」（[[ECHO-OSDI26]] §2.2）。MLSys 2026 从两端量化这件事：[[MAC-Attention-MLSys26]] 在 H100 上把 128K 解码的整条注意力路径压到 **63.6 µs**（同预算下 full attention 为 **234.2 µs**），说明该路径耗时几乎全部是 KV 重读；[[SuperInfer-MLSys26]] 则在 GH200 上暴露软件栈一侧的缺口——C2C 双向 900 GB/s、可达约 **200 GB/s**，而 vLLM 的卸载引擎实测只有约 **10 GB/s**（不足 5%），根因是 PagedAttention 把同一层的 KV 切成 **64 KB** segment，恰好落在「传输量低于 8 MB 就跑不满带宽」的低效区间。
4. **跨场景语义、安全与生命周期外溢**：约 65% 的生产编码智能体会话跨超 5 个推理实例（[[Axon-ATC26]]），复用片段常呈非前缀（[[KVLite-ATC26]]）、并发散射—聚集（[[AgentMesh-ATC26]]）、工具间歇驱逐（[[MotifAgent-ATC26]]）或结构化知识更新（[[DAG-KV-ATC26]]）形态；此外，投机解码产生了 **91.6%–96.3%** 被最终丢弃的无效验证 KV（[[BMV-ATC26]]），RL 后训练（[[PrefixFlow-ATC26]]）、机密 GPU 检查点（[[FLASH-ATC26]]）、端侧 TrustZone（[[RS-Infer-ATC26]]）与同态加密推理（[[STRIDE-ATC26]]）亦对 KV 生命周期与状态表示提出了全新要求。批量与故障场景又添两条约束：[[RaidServe-MLSys26]] 实测 TP 域内单卡故障后重算丢失的 KV 需**超过 20 秒**，[[GhostServe-MLSys26]] 则指出流式 KV 无法从存储重载、只能就地打检查点（1M prefill 的检查点开销从 2.6 分钟降到 9 秒）。

---

## 二、核心机制与技术分类学

### 1. 分级存储卸载、异构协同与容错持久化

围绕 GPU HBM、Host DRAM 与 NVMe SSD 三级存储介质，研究工作探索了六类机制：「控制面下沉 GPU」「混合精度双副本」「输出贡献感知的 CPU–GPU 任务协同」「共激活聚类的多器件并行卸载」「请求级异构迁移与持久化快照」以及「页/头粒度的层次放置与插件化召回」：

- **GPU 中心化稀疏缓存与零拷贝直写（[[DittoCache-ATC26]]）**：为消除 CPU 编排的管理开销（高达 619 µs）与 CUDA Graph 断裂，完整 KV 按 **token 粒度**存于 CPU 主存，GPU 侧按 **KV-head 粒度**建查询相似度近似缓存（QSAC + 64-token recent buffer），并用离线 GQA query-head 重要性画像为难复用头配置常驻缓存。miss 传输经 **GDRCopy PCIe BAR MMIO** 多线程零拷贝直写并发拼装，把 A40 有效 PCIe 推到 **20.97 GB/s**（峰值 26 GB/s 的 80.7%）；再配跨层查询预测预取与 UVA 双标志位流内轮询，消除 launch bubble 并把解码整步纳入单个 CUDA Graph，在 Hopper 上独家跑通 **1M token** 解码、相对最强卸载基线快 **2.87×**。
- **混合内存「近似—修正」双副本（[[JetFire-ATC26]]）**：「定位主导 token」与「重构精确输出」对精度要求不对称——低比特 KV 难以重建输出，却足以稳定排序主导 token。JetFire 将 KV 解耦为 **GPU HBM 低精度副本（如 K3V2/K4V4）** 与 **Host DRAM 全精度副本**，共享同一套 PagedAttention 逻辑块映射。解码时 GPU 稠密扫描低精度副本得到近似输出与 Top-$k$（默认 256）索引，同时异步由 CPU 读取全精度副本计算修正项并与 GPU Value 阶段计算重叠，以 $O(kd)$ 通信与 $O(S)$ 压缩访存将 256K contexts 下 GPU KV 压缩至 **4.0 GiB**（Qwen3-30B-A3B），NIAH 保持 **96.5%–100.0%**，端到端较 `InfiniGen` 快 **13×–180.5×**。
- **输出贡献感知与 CPU–GPU 动态调度（[[Mosaic-ATC26]]）**：针对块稀疏注意力（如 `Quest`）因 attention sink 使低价值初始 token 霸占稀疏预算、且 CPU 关键路径造成 **60%–90%** GPU 空闲，Mosaic 改用**层内最大范数归一化输出偏差**划分无需 CPU 检索的 streaming heads 与随逻辑块大小线性增长预算的 retrieval heads；运行时由轻量预测器（0.112M 参数）与 GQA 粒度—预算选择器生成任务，放入 CPU 工作线程与多 GPU（UVA 直读）共享的优先级队列协同消化，在 L-Eval/LongBench 保持 **99.6%** FULL 质量的同时实现相对 `Quest(16, 0.05)` **1.9×–3.7×** 的 TPOT 加速。
- **共激活聚类驱动的多 SSD 并行卸载（[[Octopus-ATC26]]）**：针对单 NVMe SSD PCIe×4 带宽墙，Octopus 利用稀疏解码中稳定的 **KVCache 共激活**现象，离线按共激活距离做密度图聚类 + 可控选择性复制（仅增约 **13%** SSD 空间），各簇以全局 round-robin 跨盘条带化；Tier-1 DRAM 只驻留簇 medoid 索引、局部窗口与按「访问频次 × 单次 I/O 挽回时延 / 簇大小」淘汰的热点簇；在线去重后按副本度升序派发到各盘 `io_uring` 队列，8 盘聚合读带宽 **37.67 GB/s**，吞吐超 `InfLLM` **1.42×**、`PQCache` **1.23×**。
- **一次性请求级异构计算卸载与持久化检查点**：
  - [[Chorus-ATC26]] 拒绝让 GPU 每步等待 **196.3%–215.9%** 的算子级 CPU 同步卸载，改在 Decode GPU 达 KV 高水位时经 `Mooncake` over RDMA 把精选长请求的 KV **一次性单向迁移**至 Intel AMX CPU 组独立解码并立即释放 GPU 页，配合 Adaptive SDM 与 ACAR AllReduce 使峰值 Goodput 较纯 GPU `SGLang` 提升 **1.07–1.26×**。
  - [[FLASH-ATC26]] 洞察 KV 脏速率低（$\le 1\text{ GB/s}$）且按 PagedAttention 连续块池化分配，在机密 GPU TEE 下用 `LD_PRELOAD` 拦截分配 + UVM 写错误把 **2 MB** 脏页追踪主动升级，直接在驱动 bounce buffer 封装已加密的 $K_{D2H}$ 密文做混合密钥并发检查点，stop-and-copy 停顿降到平均 **1.2 s**（较 `PhoenixOS` 快 **9.4×**）。
- **按层与按提示的三层惰性放置（[[Symphony-NSDI26]]）**：既然无法预判「哪个会话先来」，就把优先级从**会话维度降到层维度**——LLM 逐层计算，低层 KV 一定先被用到，于是低层块优先留 HBM、高层可被淘汰（该策略单独贡献峰值吞吐 **21.7%**）；最慢层（disk/blob）永远保留完整副本，于是任意上层都可以零传输代价地被 serving 框架覆写（去掉这项协作式显存管理，吞吐下降 **7× 以上**）。它把淘汰代价做成了 O(1)——因为代价被转移到「慢层保留全量」的容量上。
- **主动换出与 ENST 排序（[[FastServe-NSDI26]]）**：换出不等 job 被抢占，而是预先把即将运行的 job 的 KV 换入，让搬运与当前 batch 的 kernel 重叠；顺序由 ENST（估计下次被调度时间）定，换出 ENST 最大者、换入最小者。代价随上下文线性放大——OPT-175B 单请求 512 上下文就要 **2.3 GB**、每多一个 token 再加 **4.6 MB**，skip-join 调度的峰值 KV 是 FCFS 的 **7×**；主动换出相对「杀掉重算」**2.7×**、相对响应式换出 **1.7×**，换出时间占端到端 **<5%**。它修正了调度侧的一个前提：当容量不足以承载优先级带来的驻留增量时，调度器必须先把这笔账算清。
- **chunk 级 append-only 搬运（[[Libra-NSDI26]]）**：切点落到任意 token 位置后，跨实例搬运频率上升（正文举了 **3×** 的例子），但 KV 的 append-only 性质使已完成 chunk 不可变、无需一致性协议，于是可以边算下一个 chunk 边 DMA 推给对端，非重叠传输降低 **94%**。它给「GPU 辅助 I/O」（[[Strata-OSDI26]]）与「零拷贝」（[[DirectKV-OSDI26]]）补上第三条路：**不改搬运方式，只改搬运时机与粒度**。
- **页/头粒度的层次放置、插件化召回与可逆伸缩**：MLSys 2026 把「驻留还是卸载」的决策粒度下推到页与头。
  - [[FlexiCache-MLSys26]] 按「每个 KV 头对 top-K 页选择的时间稳定性」把最低的 25% 头判为 unstable 并整份留在 GPU、其余 75% 只在 GPU 保留 top-K 页；由于 min–max 元数据与页解耦（页搬到主机后仍可评估），已卸载页能被重新拉回。单请求显存节省随序列长度趋于 **75%**（20k token 以上约 70%）、在线 TPOT 降 **2.1×**。
  - [[OPKV-MLSys26]] 把「选择」与「召回」拆开：稀疏算法以五个回调（register/preprocess/select/fetch/recall）做成插件，框架侧用 Ordered Block + OP Block 两级聚合与页命中率阈值贪心，把 token 级选择与页级管理之间的 **4×** I/O 放大摊平，在 25% KV 预算下吞吐较 InfiniGen/OmniKV 原型高 **32.94%–77.39%**。
  - [[MorphServe-MLSys26]] 走「只扩容、不压缩」的反向路线：换层省下的显存经扩展的 PagedAttention 块管理原地扩成 KV 块，饱和边界被推后，SLO 违规相对全精度下降 **92.45%**。
  - [[SkipKV-MLSys26]] 则把淘汰粒度从 token 抬到句子：按句向量相似度（阈值 0.95–0.99）整句删除冗余思考，AIME-24 上以低 **6.7×** 的 KV 内存达到 FullKV 精度。

### 5. 解码侧重读消除：不压缩字节、也不丢 token 的第三条路

压缩与淘汰都在削 KV 的**字节数或覆盖范围**，代价是表示精度或可访问范围。MLSys 2026 有四项工作走第三条路——保持 KV 完整、保持注意力数值语义，只消除「已经算过的重复计算」：

- **复用相近 query 的注意力 summary（[[MAC-Attention-MLSys26]]）**：单条解码流内的 query 高度相似，而 softmax 质量集中在解码游标附近。MAC 在 **pre-RoPE** 空间用 L2 距离在最近 K 个 query 的 ring 内找匹配点，复用其前缀 $(S,Z)$ summary，只在匹配边界附近宽度 $r$ 的窄带内重算；修正后前缀误差随带外残余质量快速衰减，$r \approx 8$ 即消掉大部分误差。$K \le 1024$、$r \le 256$ 时附加状态只占 KV 的约 **5%**，256K 上下文 batch 32 下 attention 阶段达 **46×**、端到端每 token 延迟降超 **60%**；小 batch 配低 skip 比会退回 full attention 以下，作者把这个区间显式留作回退判据。
- **用 online softmax 的 running max 直接跳块（[[BLASST-MLSys26]]）**：FlashAttention 已在维护行最大值，若某块的局部最大值低于 running max 超过阈值 $\ln\lambda$，该块贡献可忽略。判据只加一次比较，却同时省掉 `exp`、`P·V` 与 Value 块的 HBM 加载——compute-bound 的 prefill 省算力（H200 上 74.7% 稀疏率下 **1.62×**），memory-bound 的 decode 省带宽（73.2% 稀疏率下 **1.48×**），而 0% 稀疏率时无惩罚（0.99–1.03×）。阈值必须随长度自适应（$\lambda = a/L$）：固定阈值会让实测稀疏率在 4K–64K 间从 23% 漂到 75%。
- **把验证阶段已经算出的分数当下一轮稀疏模式（[[SparseSpec-MLSys26]]）**：投机解码的验证本来是全注意力，把其中的注意力分数在核内顺带 dump 成 Top-K，就是下一步稀疏 draft 的模式——识别开销为零，且更新频率恰好等于投机步数 $k$，天然跟得上语义漂移。$k = 8$ 时平均接受 **6.16** 个 token（NGram/EAGLE3 均不到 2），端到端较 vLLM 最高 **2.13×**；KV 降价比是 $(ks+1)/(k\alpha+1)$，收益前提是接受率远高于稀疏度。
- **改注意力掩码让缓存从近似变精确（[[CDLM-MLSys26]]）**：扩散语言模型的双向注意力本来无法用标准 KV 缓存。CDLM 用一致性蒸馏 + 块因果掩码让学生只依赖 prompt 与已完成块，已完成部分的 KV 因而可**精确**复用（而非 `dLLM-Cache` 式周期性刷新），细化步数降 **3.4–7.9×**、延迟降 **3.6–14.5×**；对照显示缓存与减步是两份独立收益（`dLLM-Cache` 保持 256 步仍把延迟从 28.3 s 降到 12.3 s）。

这一族的共同判据是：**只有当「复用结果与原计算的差值」被显式界定，它才不等于近似精度**。MAC 的界由修正带宽度与 softmax 质量分布给出，BLASST 的界由 running max 的单调性给出（不会误跳，代价是收益依赖高分块出现得早不早），SparseSpec 与 CDLM 则把近似挪到「接受率 / 训练目标」一侧。反之，界说不清的实现只能退回 §三 的两条可信度预算。

### 2. 前缀局部性调度、生命周期感知与集群全局 KV 路由

当 KV Cache 从单请求内部延伸至多轮对话、大规模共享前缀批处理与跨节点多实例集群时，核心矛盾转向「加载与重算权衡」「微架构缓存局部性」「跨机数据搬运」与「工具间歇期驱逐保护」：

- **计算窗口预算驱动的加载—重算权衡（[[CacheSched-ATC26]]）**：基于实测有效带宽建立轻量解析性能模型，在 Worker 侧将当前正在执行批次的预测 GPU 计算时间 $T_{\mathrm{budget}}$ 直接折算为本轮可异步从 Host DRAM 加载的 KV token 上限 $L_{\mathrm{load}}$，**超出预算的匹配前缀放弃加载而由 GPU 动态重计算**，彻底消除 **9.8%–27.4%** 的非抢占式 DMA 停顿；同时两级异构自适应路由器（节点间快照 + 节点内实时探测）绕开传输拥塞节点，联合将 A100/64 卡 A10G 吞吐推升至 `SGLang` 的 **2.61× / 2.17×**（路由器贡献总收益的约 81%–88%）。
- **前缀同质性调批与 $O(\log W)$ 索引（[[Feather-ATC26]]）**：揭示批次内共享同一长前缀的纯同质批可通过空间与时间局部性使 L2 复用与 DRAM 带宽利用率高出混合批 40% 以上（混入单个异构请求即可令吞吐骤降近 2 倍），因此**适度小的同质批在长 decode 扫描下反超大而异构的批次近 2 倍**；针对传统 Radix 树遍历 CPU 开销达 GPU 执行时间 31.2%–51.8% 乃至数倍的问题，设计累积块哈希向量 **Chunked Hash Tree（CHT）** 将检索降至 $O(\log W)$（CPU 开销压至 GPU 执行时间的 **1% 以下**），并以 decode 吞吐为奖励的 UCB Contextual Bandit 动态决定成批停止时机，在 100 前缀组下达 `vLLM (FCFS)` 吞吐的 **10×**。
- **「计算向数据移动」的跨实例全局 KV 感知（[[Axon-ATC26]]）**：针对编码智能体「平均 33.5K 长历史 + 3.7K 短新提示词」且会话碎片散落多个实例的现实，Axon 按 `session_id` 全局追踪分布于各实例 HBM 与 CPU 内存的 KV 块，借助**非对称查询上下文并行（AQCP）**在 AxonMaster 执行线性层并仅广播轻量的 Query 张量至持有碎片的历史实例（AxonLet）原位执行注意力、回传 $(O^i, LSE^i)$ 融合归并（将 LLaMA-7B 单次搬运量从 17.6 GB 压缩 **9.8×** 至 1.8 GB）；对于被逐出的碎片，则在多欠载实例间并发调度 CPU-to-GPU 恢复以吃满集群聚合 PCIe 带宽，将 TTFT 拐点推高 **1.67×–2.25×**。
- **结构感知调度与分层 TTL 保护（[[MotifAgent-ATC26]]）**：由于传统 Serving 后端对工具执行间隙后的复用意图失明，MotifAgent 将运行时可复现工具子图（Motif）状态作为 `StructuredRequestHints` 透传给 `SGLang`，实施条件前瞻子树评分调度（SAS），并将 KV 划分为系统/Motif 稳定前缀阶梯与动态观测证据区间，分配随层级加权的保留优先级与过期 TTL，在显存受限时优先驱逐动态观测块，将早驱逐率从粗粒度保留的 5.13% 压降至 **0.77%**。
- **去中心化前缀索引（[[PlanetServe-NSDI26]]）**：中心式方案（[[SGLang]] 的 radix tree、Preble）默认「只有一份索引」，但在无中心、无稳定成员的志愿者 overlay 上，每节点存全量索引会同时炸内存与广播。HR-tree 借鉴 cuckoo filter：prompt 按变长 chunk 切分、每 chunk 存 8-bit 通用哈希，兄弟节点即前缀分叉，误判需连续命中 d 层（约 1/256 每层），命中后返回**持有该前缀的节点列表**而非单点，节点间每 **5 秒**同步增量。它同时把两项此前被忽略的代价摆上台面：索引的广播是 O(N²)（未计入测量），以及它超越的只是**不带 KV 共享**的中心式基线。
- **程序边界决定命中率的不对称（[[Agentix-NSDI26]]）**：同一程序的多次调用前缀命中率在各输入长度下都 **>90%**，跨程序则随输入长度指数衰减（只共享 system prompt）。这条观测把「前缀局部性」从硬件现象变成**调度单元问题**：既然命中只在程序内成立，路由就得保住程序亲和（≤2048 token 的请求例外，它们在任意引擎上都有 ≥75% 命中率），而重写 swap kernel（把逐块 `cudaMemcpyAsync` 聚成一次连续搬运）使 swap 次数最多降 **18×**、swap 时间 **3–7×**。这与 [[Feather-ATC26]] 的「批内前缀同质性」互补：前者管**哪个请求该留在哪个实例**，后者管**谁和谁一起跑**。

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

## 三、卸载路线四分与「四笔税」诊断

朴素卸载失败不是因为「PCIe 太慢」这一笼统理由，而可拆成四笔互不相同的税——**缓冲税**（staging buffer 白占 HBM 且同一份 KV 搬两次）、**管理税**（CPU 侧动态分配/DMA 启动开销及 CUDA graph 断裂）、**传输税**（互联带宽与并发度不足）、**布局税**（存储切分使单次搬运行程低于满带宽一个数量级，见本节末）。每篇系统只消一笔，因此硬件依赖与适用边界完全不同：

| 系统 | 攻哪笔税 | 朴素卸载失效的量化诊断 | 核心机制 | 硬件前提与适用边界 |
|---|---|---|---|---|
| **[[ECHO-OSDI26\|ECHO]]** | 管理 + 传输 | 一次 alloc+free 约 **12 µs**；graph 对稀疏模型值 **1.5×**，但每层都 evict/recall 使 piecewise graph **在所有层被切断** | GPU 侧**定长整型元数据** + in-graph allocate/free/recall；top-$k$→top-$p$ + EMA 阈值做**选择结果不变**的预取 | 8×H20、**64 GB/s PCIe Gen5**；仅原生稀疏（DSA/MLA）解码，prefill 建议关闭卸载；C2C 会削弱 recall 成本也削弱预取价值 |
| **[[DirectKV-OSDI26\|DirectKV]]** | 缓冲 | 朴素零拷贝 PCIe 上慢 **20× 以上**（1122 vs 56 ms）、C2C 上仍慢 **2×**；L2 命中率 **77% → 32.3%** | CPU-memory-aware tiling（B 块 stationary，$O(n^3)\to O(n^2)$）+ SMEM 复用 + 投影/注意力融合 | **C2C 900 GB/s 双向 / 450 单向**（PCIe 约 **7×**）；单机 dense MHA/GQA、8B–30B；PCIe 上作者自陈只是「容量扩展」 |
| **[[Strata-OSDI26\|Strata]]** | 传输（按带宽利用率度量） | 页 32 传 8192 token 仅得 PCIe 5.0 理论带宽 **22%**，GH200 上 **5%**；**74%** prefill 阻塞、吞吐掉 **4×** | **GPU kernel 做搬运**（2 block×1024 线程 = **48 GB/s**，prefill 损失 <5%）+ layer-first/page-first 解耦 + delay-hit 调度 | H200（**64**）/ GH200（**384**）/ NVMe（7 GB/s）；dense KV、prefill 主导；带宽提升不自动变现 |

**第四极是「不搬」。** [[EcoServe-OSDI26]] 指出 LLaMA-30B 单节点 prefill 的 KV 生成速率即需 **39 GB/s = 400 Gbps**，故商品以太网（10–25 Gbps）集群上应以「时间维度分离 + KV 全程本地」的 PaDG 取代 FuDG，相对 Mooncake 提升 **2.40×**。四条路线由**网络带宽 × 注意力形态**几乎唯一确定：≤25 Gbps → 不搬（PaDG）；PCIe + dense KV + prefill 主导 → Strata；PCIe + 原生稀疏 + 解码主导 → ECHO；C2C ≥450 GB/s + dense MHA/GQA → DirectKV。四者且**不共享指标**（吞吐与 ITL、延迟与显存、同 TTFT 下吞吐、goodput），跨论文比较前须先对齐口径。

**第四笔税是布局。** [[SuperInfer-MLSys26]] 在 GH200 上给出了与 Strata 同量级、但归因不同的诊断：C2C 的可达带宽约 200 GB/s，而 vLLM 的卸载引擎实测只有约 10 GB/s（不足 5%），且与总传输量无关——因为 PagedAttention 按 (层, 页) 切成 64 KB 连续段，而 C2C 要 ≥ 8 MB 才接近满带宽。解法不是更快的 DMA，而是把 KV 存储从 layer-first 改成 block-first（同一块跨 64 层连续，64 KB 变 4 MB），再把同方向拷贝合并成批量提交；配合 dirty/synced 块分类让 H2D 与 D2H 真正全双工后，端到端时间从指标下限的 **37.4×** 收到 **1.1×**。这与 [[DittoCache-ATC26]] 的 GDRCopy 拼装、[[Strata-OSDI26]] 的 128 字节 I/O kernel 是同一病灶的第三种解：**搬运效率由并发度、传输尺寸与内存布局三者共同决定，缺一项就掉一个数量级**。

### 1. 三种「正确性契约」+ 互联代际决定瓶颈形态

ATC 2026 的卸载谱系基本是一条精度—带宽曲线（见 §四 表）。OSDI 三条路线都拒绝再动精度，但契约互不相同：ECHO 是**选择结果等价**（guaranteed recall 补齐 top-$k$，预取只影响时机）、DirectKV 是**数值等价**（attention 数学不变，只删 staging 缓冲）、Strata 是**语义不变、时机可变**（延迟后果交调度器）。后果是三者收益无法放进同一张「精度—加速比」图。

互联代际决定瓶颈落在哪一层，三篇构成一组反证：DirectKV 证明带宽是**必要条件**（同一 kernel 在 C2C 上把 attention 延迟降最多 **4.2×**，而 PCIe 上零拷贝本身慢 20×）；Strata 证明带宽**不充分**（GH200 的 384 GB/s 只被用出 150 GB/s，Strata-IO-GH 仍打不过 PCIe 上的完整 Strata）；ECHO 指出带宽提升会**反向削弱某些优化**（C2C 让 recall 变便宜，同时让「用预取隐藏 recall」贬值并移动 indexer/recall 交叉点）。判据：换互联代际时瓶颈从「搬运」迁移到「布局与调度」，此时 kernel 重铺与 GPU 辅助 I/O + 调度互补而非替代。

### 2. 它们如何修正/限定 ATC 2026 的卸载与分级缓存结论

- **【印证】「带宽不够」的真因是并发度与小传输尺寸。** [[DittoCache-ATC26]] 用 GDRCopy posted writes 把 A40 有效 PCIe 推到 **20.97 GB/s（峰值 80.7%）**；[[Strata-OSDI26]] 以 Little's Law（$X=C\cdot S/L$）给出解析解释，并分别用 GPU 并发与 I/O kernel 打满 $C$、$S$。同病灶两条解，且 Strata 证明该病灶在高带宽平台上**更严重**（GH200 上页 32 只有 5%）。
- **【演进】ATC 的「计算窗口预算 + 超限重算」只是半个解。** [[CacheSched-ATC26]] 以批量计算时间折算可加载上限、超出部分改由 GPU 重算，消除 9.8%–27.4% 停顿；Strata 的归因把它拆开：**仅调度**（等价思路）**1.8×**、**仅 I/O** **2.3×**、叠加 **3.2×–5×**，低请求率下调度收益更大、高请求率下 I/O 成主瓶颈——即「放弃加载改重算」只是把 I/O 暴露转成算力消耗。Strata 的 `loading_bound=100` 与 CacheSched 的 $L_{load}$ 是同一思想的两实现（先验比值 vs 在线模型）。
- **【冲突/限定】ATC 的「精度/稀疏换带宽」在 C2C 域内被重新定价。** [[JetFire-ATC26]]、[[Octopus-ATC26]]、[[Mosaic-ATC26]]、[[DittoCache-ATC26]] 都以 PCIe 约 64 GB/s 为隐含前提，用复杂度换字节数。[[DirectKV-OSDI26]] 给出边界：互联升到 450 GB/s 后重复搬运的 20× 惩罚降到 2× 且可被 tiling 抹平——「压字节」的边际收益下降、「改访问顺序把压力搬回 HBM」上升。这不是推翻 ATC，而是补上定义域：**互联 ≤ 约 64 GB/s 时成立**。
- **【冲突】「近似预取」与「无损预取」划出两条可信度预算。** [[ECHO-OSDI26]] 以 InfiniGen（跨层）、FreeKV（跨步）为反例，主张近似预取必引入精度损失；[[JetFire-ATC26]] 则用低比特全扫描 + 有限全精度修正保住 NIAH 96.5%–100%。场景因此分成「需逐位可复现质量审计的在线服务」与「可容忍 NIAH 掉分的吞吐场景」，混用两套口径得出「无损」结论是常见误读。
- **【演进】「不做搬运优化」也可以是解。** [[LocalityAware-BeamScheduling-MLSys26]] 不动 KV 体积、不做量化与淘汰，只把执行顺序改成「组内一次推完再驱逐」（beam group + 贪心前缀重叠分组 + balanced grouping 预留预取空间），在消费级 RTX 4090/PCIe x8 上把 KV 搬运量压到基线的 **3.7%/1.8%/0.9%**（step 32/64/128）、I/O 时间占比从 **70%–90%** 降到 **15%** 以下，端到端 **3.39×–9.72×**。这从反面印证了本节开篇的判断：朴素卸载的病不只在带宽，更在「同一段 KV 在被驱逐前只用一次」。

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
| **[[FlexiCache-MLSys26]]** | 单卡长上下文长生成解码 | GPU 只留稳定头 top-K 页 + 主机全量；不稳定头整份驻留 GPU | 头稳定性（RCO 重叠）划分 + 16 步周期重排 + per-head 块表与物理块改派 | 显存降约 **75%**、在线 TPOT 降 **2.1×**；前提是头稳定性跨任务可复用（不稳定头集合交集 **0.76–0.83**） |
| **[[Kitty-MLSys26]]** | 单卡长上下文 2-bit KV | Sink 32 + Local 128 FP16；Key 按 12.5%/25% 通道抬到 INT4 | 通道幅值启发式选 top-$\kappa$ + 混合精度页拆两个 2-bit 张量统一合并访问 | KV 内存降近 **8×**、同显存 batch 8×、吞吐 **2.1–4.1×**；只试了一种启发式且 Value 未做通道级提升 |
| **[[OPKV-MLSys26]]** | 单机可召回稀疏解码 | GPU 池 + Ordered/OP 双 CPU 池 | 五回调插件 + 页命中率阈值贪心聚合 + S3FIFO 淘汰 | 吞吐较 InfiniGen/OmniKV 原型高 **32.94%–77.39%**；收益依赖被选 token 的页内离散度与时间局部性 |
| **[[SkipKV-MLSys26]]** | 推理模型长 CoT 解码 | 句子级淘汰 + 引导向量抑制冗长 | 句向量相似度去冗余 + 生成空间到缓存空间区间映射 + 批内按长度分组 | AIME-24 低 **6.7×** KV 同精度、生成长度降 **28%**；需离线引导向量与固定相似度阈值 |
| **[[SuperInfer-MLSys26]]** | GH200 C2C 卸载与时间片轮转 | Grace DRAM 400 GB 作 KV 池 | block-first 布局 + dirty/synced 块分类 + VLT 驱动的 Largest-VLT-First 轮转 | 双向 16 GB 传输达理想全双工的 **1.1×**、TTFT 达标率 +**74.7%**；依赖 C2C ≥ 200 GB/s 与调度器–引擎配套 |
| **[[SHIP-MLSys26]]** | 千卡 SRAM 流水线推理 | 片上 SRAM 页 + 每节点 DDR4 两级前缀缓存 | BlockTrie（块大小与页对齐）+ chunk 可小到 1 token + decode 优先的 capacity-filling prefill | DRAM 命中率 **50–75%**（跨组织严格隔离下）、功耗 **388 W**/LPU；容量仍受 SRAM 约束，低 P:D + 高 CL 是失效区 |
| **[[MAC-Attention-MLSys26]]** | 单卡长上下文解码 | 不增存储层级，仅 GPU 侧 $O(K)$ 的 query/summary ring | pre-RoPE L2 匹配 + 窄带重算 + 三 kernel 微流水 | 256K/batch 32 下 attention **46×**、每 token 延迟降超 **60%**；小 batch 低 skip 比会回退 |

### 关键架构张力与演进脉络

1. **「数据向计算移动」vs.「计算向数据移动」的设备边界重构**：在存储卸载谱系中，[[DittoCache-ATC26]] 与 [[Octopus-ATC26]] 坚守以 GPU 为计算核心，通过 GDRCopy 直写、多 SSD 并行条带与跨层预取加速「数据拉回 GPU」；[[Chorus-ATC26]] 与 [[Mosaic-ATC26]] 则突破设备边界，将长尾稠密解码或高性价比块稀疏任务主动卸载/动态调度至具备高容量 DDR5 或 AMX 算力的 CPU；而 [[Axon-ATC26]] 在集群尺度完成范式反转——不再跨网络搬运十余 GB 的会话 KV 碎片，而是只广播轻量的 Query 向量让注意力计算直接奔赴驻留节点，与单机端到端搬运形成鲜明代际对照。**OSDI 2026 推进到第三形态「计算下沉到访存路径」**：[[DirectKV-OSDI26]] 的 kernel 直接解引用 host-pinned KV（计算去找数据、数值不变），[[Strata-OSDI26]] 让 GPU 用小 kernel 承担 I/O 本身，而 [[ECHO-OSDI26|ECHO]] 保留「数据回 GPU」形态、把战斗转移到图执行与管理面。分野不再是「谁搬数据」，而是**哪一侧承担搬错的代价**。MLSys 2026 补上第四形态与一条正交轴：[[SHIP-MLSys26]] 干脆取消 HBM——权重与 KV 全部驻留片上 SRAM，用数千芯片的同步流水线换容量，于是「搬运」变成编译器静态调度的片间总线，低 batch 反而成了优势；[[LocalityAware-BeamScheduling-MLSys26]] 则证明在字节数、带宽、策略全不变的前提下，仅重排「谁先跑、和谁一起跑、何时预取」就能把搬运量降到基线的 **3.7%/1.8%/0.9%**；[[SuperInfer-MLSys26]] 又指出同一份 KV 在 block-first 与 layer-first 两种布局下的可达带宽差一个数量级——布局本身成了第五种「谁搬」的答案。
2. **「加载/传输」「局部重计算」与「近似—修正」的精度—延迟博弈**（OSDI 2026 新增第四条：**「无损但不能零成本」**——[[ECHO-OSDI26]] 的无损预取在 0.97–0.99 命中率下端到端只有 **4%** 收益，[[Strata-OSDI26]] 即便优化 I/O 后仍有 **24%** prefill 在等加载）：面对慢速介质恢复瓶颈，各系统展现出差异化的补偿哲学：[[CacheSched-ATC26]] 在严格数学等价前提下利用计算空窗决定放弃加载并由 GPU 重算；[[KVLite-ATC26]] 与 [[AgentMesh-ATC26]] 以可控精度假设换取数倍加速（仅重算关键头或屏蔽兄弟分支交叉注意力）；[[JetFire-ATC26]] 则敏锐区分排序精度与重构精度，用低比特全扫描加少量全精度异步修复规避硬驱逐不可逆的信息丢失；而 [[HACK-ATC26]] 直接将压缩格式同态贯通至计算内核，从源头消除格式转换损耗。MLSys 2026 给这条谱系开了新口：[[MAC-Attention-MLSys26]]、[[BLASST-MLSys26]]、[[SparseSpec-MLSys26]] 与 [[CDLM-MLSys26]] 既不加载更多、也不全量重算，而是把「已算过的结果」或「可安全跳过的块」做成**有界判据**（见 §二.5）——它们的代价不是精度而是额外的匹配/元数据状态（MAC 为 KV 的约 **5%**，BLASST 为 0% 稀疏率下 0.99–1.03× 的常驻开销），因此修正了本条张力的前提：精度—延迟平面上还存在第四象——「表示与语义全不变，只删重复计算」。
3. **「严格前缀匹配（Prefix）」vs.「位置无关组装（Non-Prefix / Graph）」**：[[Feather-ATC26]]、[[CacheSched-ATC26]] 与 [[MotifAgent-ATC26]] 均在严格前缀树语义下深耕硬件 L2 局部性、成本路由或抗工具间隙逐出，保持与原生注意力绝对无损的数学等价；而面向多智能体交错拼装与知识图谱注入的 [[KVLite-ATC26]]、[[AgentMesh-ATC26]] 与 [[DAG-KV-ATC26]]，则依靠 RoPE 位置重对齐与受控注意力传播解除了前缀位置锁定，使复用单位下探至局部片段甚至单条三元组（2 个 KV token）。MLSys 2026 把这条张力推到语义层：[[SpanQuery-MLSys26]] 用带交换性约束的表达式树（`✶` 不可交换 / `+` 可交换）把「哪些片段可以重排」变成客户端可声明的语法，块哈希遇到 `(` 就暂停累积、遇到 `)` 恢复，命中块只付 ReROPE 重定位成本（CIDRA 峰值 **500 token/ms**），于是「前缀」由唯一契约降为一个特例（详见 [[Prefix-Caching]]）。
4. **「静态孤立预留」vs.「全系统资源与生命周期协同」**：[[xMaaS-ATC26]] 揭示的「个位数 KV 实占却占满 99% 显存」、[[CacheFS-ATC26]] 指出的「Host DRAM 权重缓存与 KV 卸载静态争用」、[[RS-Infer-ATC26]] 面临的「安全内存滞留挤压移动 OS 应用」以及 [[PrefixFlow-ATC26]] 解决的「训练图耦合阻塞激活卸载与并行策略」，共同印证 KV Cache 管理已不再是推理引擎内孤立的分配器问题，而演变为横跨 OS 内存管理、集群冷启权重分发、分布式并行调度与安全边界的全局资源协同问题。MLSys 2026 把其中两条从「推论」变成「可测量」：[[MorphServe-MLSys26]] 证明压缩决策可以做成运行时可逆的（只扩容不压缩，SLO 违规降 **92.45%**），[[Helios-MLSys26]] 则指出早退省下的显存最终换成了更多 KV 页——「省显存」本身不是目标，把显存重新分配到哪里才是。
5. **硬件微架构与控制面协同的精细化**（OSDI 2026 追加：[[ECHO-OSDI26]] 把元数据改为 GPU 定长整型 tensor 以进入 CUDA graph，卸载专属开销降到 **1.15 ms = 全层解码延迟的 0.28%**；[[DirectKV-OSDI26]] 用 SMEM 分区复用把「无 buffer」的成本转嫁给 L1 容量与 tile 上限）：多个系统证明软件层数据结构必须贴合底层硬件边界——[[DittoCache-ATC26]] 借助流内双标志与双粒度彻底消除主机侧调度气泡；[[Feather-ATC26]] 用扁平哈希向量 CHT 替代高 CPU 消耗的基数树并对齐 GPU L2 预取特征；[[FLASH-ATC26]] 利用 PagedAttention 连续块分配特性以 2 MB 写错误摊销 512 倍缺页开销；[[STRIDE-ATC26]] 将增量 KV 维护与 FHE BSGS 旋转偏移合并，将密码学旋转开销压缩逾 60 倍。
6. **「字节数」是唯一变量吗：容量墙正在被硬件层级与部署形态重写**：ATC 与 OSDI 的绝大部分结论都以「PCIe 带宽 × 稠密 KV × HBM 容量」为前提，而 MLSys 2026 的四类平台把这三个前提各自改了一角：[[SHIP-MLSys26]] 用 SRAM 取代 HBM，使限制从带宽变成容量（230 MB SRAM 逼出数千芯片流水线）；[[SuperInfer-MLSys26]] 用 C2C 取代 PCIe，使瓶颈从「搬运」退到「布局与软件栈」（可达 200 GB/s 只得 10 GB/s）；[[LocalityAware-BeamScheduling-MLSys26]] 用消费级 PCIe x8 与 24 GB 显存把 KV 的相对体量放大（16 beam 即占 55%）；[[MorphServe-MLSys26]] 则在突发负载的边缘实例上把可逆性本身当成资源。四者的共同含义是：**「多大的 KV 可以接受」不是一个常数，而是硬件层级、互联代际、部署规模与负载突发性的函数**，这也是跳代际引用加速比时最常见的偏差源。

---

## 五、开放挑战

1. **宿主机 DRAM 与 PCIe 总线的多组件动态争用治理**：在现代推理节点中，P2P 权重缓存（[[CacheFS-ATC26]]）、分级前缀 KV（[[CacheSched-ATC26]]）、全精度或稀疏 KV 卸载（[[JetFire-ATC26]]、[[DittoCache-ATC26]]）、CPU 协同解码（[[Chorus-ATC26]]、[[Mosaic-ATC26]]）及 SSD 通道（[[Octopus-ATC26]]）同时共享同一片 Host DRAM、内存控制器与 PCIe 通道。如何建立统一、负载感知的跨子系统动态内存配额与 PCIe 带宽 QoS 调度（而非依赖静态手工上限），仍是生产落地的首要空白。OSDI 2026 把这条空白**变成硬约束**：[[BatchGen-OSDI26]] 稳态 decode 每 64 token 就把全批 KV 回写主机、[[Strata-OSDI26]] 的 I/O kernel 与 prefill 抢 SM（默认仅 2 个 block）、[[Prism-OSDI26]] 的权重加载占用同一 PCIe（每卡仅留约 30 MB 缓冲）、[[DirectKV-OSDI26]] 把全部 KV 放进**不可换出的 pinned** 内存。三者目前没有任何跨子系统仲裁。
2. **面向新型注意力架构（MLA / 原生稀疏 / 线性注意力）的适配迁移**：当前多项高精度低成本优化高度依赖标准 MHA/GQA 头特征或二次 Prefill 开销假设——如 [[Mosaic-ATC26]] 在原生 token 级稀疏索引器（如 DeepSeek MLA/Lightning Indexer）上其输出感知预算机制不再直接适用；[[STRIDE-ATC26]] 仅适配标准 MHA 解码；[[CacheSched-ATC26]] 亦指出随着稀疏与线性注意力大幅压低 Prefill 访存计算比，依赖计算窗口掩盖加载的收益空间将被重塑。OSDI 2026 从两侧收窄了这一缺口：[[ECHO-OSDI26]] 首个把**原生稀疏（DSA）**卸载做完整（但明言 block-wise 稀疏 NSA/MoBA 与 GQA 需改元数据粒度与 kernel），[[DirectKV-OSDI26]] 坦承融合 kernel 要求显式 K/V 张量、MLA 与线性/稀疏注意力需重写 tiling。合起来说明：**可迁移的是控制面（元数据、调度、图兼容），数据面必须按注意力形态重写**——[[Strata-OSDI26]] 的「页」语义在 MLA latent cache 下同样需重定义，三家在同一处收口。MLSys 2026 在两侧各添一条边界：[[Kitty-MLSys26]] 的 2-bit KV 依赖「少数 Key 通道幅值偏高」这一观测，按通道幅值抬到 INT4，作者自陈只试了一种启发式与一个随机基线；[[FlexiCache-MLSys26]] 的稳定性划分则允许离线 profile 长期复用（不同任务的不稳定头集合平均交集 **0.76–0.83**），但划分类别只有「稳定 / 不稳定」两档。
3. **离线预处理摊销与高动态可变工作负载的矛盾**：[[Octopus-ATC26]]（平均 12.15 分钟构图）、[[DAG-KV-ATC26]]（1–26 小时三元组抽取与 17.5–19 小时适配器训练）、[[Mosaic-ATC26]]（约 8 小时偏差标注）及 [[BMV-ATC26]]（Tuned Lens 训练）均存在显著的离线准备开销；同时，[[Axon-ATC26]] 假定历史只读追加、[[MotifAgent-ATC26]] 依赖静态冻结 Motif 库、[[KVLite-ATC26]] 假定系统提示词决定关键头。面对上下文动态改写（如摘要压缩）、高频繁微调模型迭代与复杂动态分支 Agent 轨迹，仍缺乏免离线、低抖动的在线自适应 KV 演进机制。MLSys 2026 给出了两条摊销证据：[[FlexiCache-MLSys26]] 用 GovReport 的 profile 去跑其他所有 LongBench 任务（交叉使用本身就是对「可复用」的检验）；[[OPKV-MLSys26]] 则把调参空间压到页大小一个维度，实测合理区间只有 16–32，超出则检索/元数据开销或 I/O 放大任一側恶化。
4. **路线选择的硬件定义域尚未被系统化**：[[DirectKV-OSDI26]] 的结论只在 GH200 单机、8B–30B、dense KV 上成立，[[Strata-OSDI26]] 只在 H200/H20/GH200 三档互联上验证，[[ECHO-OSDI26]] 只有 8×H20 + 64 GB/s 一套平台，三家都缺**同一模型跨互联代际的对照曲线**。GB200 双 GPU 共享 C2C、Vera 预期 1.8 TB/s 与 CXL 内存池会同时改变三家的收益结构；建立「互联带宽 × 模型形态 → 卸载路线」的定量选择模型比在单一平台上微调更有价值。
5. **异构集群拓扑约束下的弹性伸缩与安全演进**：[[xMaaS-ATC26]] 指出生产机房内接入交换机（ASW）域的同构 GPU 约束使跨卡型 PD 分离面临带宽墙，如何与 [[HACK-ATC26]] 的同态压缩、[[Chorus-ATC26]] 的本地 AMX 协同及 [[Axon-ATC26]] 的跨实例调度有机整合尚待探索；而在机密计算侧，随着 Intel TDX Connect、AMD SEV-TIO 与 NVIDIA Blackwell TEE-I/O 等硬件 Trusted I/O 消除软件 bounce buffer（[[FLASH-ATC26]]），如何在无中介拷贝的硬件加密直通路径下重建细粒度 KV 状态追踪、热迁移与防侧信道保护亦是下一步关键课题。

6. **粒度选择的跨维度语义尚未定义**：新增的两类粒度都缺少跨并行度与跨模型的语义。一是**按层淘汰**（[[Symphony-NSDI26]]）在 TP 下要跨卡协调（每卡各持 head 分片），在 PP 下低层与高层分居不同节点，「低层优先保留」的语义会变形，而实验只到 8 卡、13B；二是**跨模型复用**（[[DroidSpeak-NSDI26]]）要求 KV 从 A 模型的计算路径进入 B 模型，既没有格式契约（MLA/线性注意力根本不在覆盖范围内），也没有信任模型——一条被污染的 cache 就是一次投毒。此外它们的控制面也不统一：HR-tree 的块哈希（[[PlanetServe-NSDI26]]）是 5 秒增量广播、[[Strata-OSDI26]] 的 token-ID 键与 [[HYPIC-ATC26]] 的转移算子二元组互不兼容，跨集群共享仍无共同抽象。
