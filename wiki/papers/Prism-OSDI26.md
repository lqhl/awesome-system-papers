---
type: paper
title: Prism：用 GPU 内存气球统一空间/时间共享的多 LLM 服务
full_title: "Prism: Cost-Efficient Multi-LLM Serving via GPU Memory Ballooning"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-yu-shan.pdf]]"
source_md: "[[osdi26-yu-shan.md]]"
tags: [llm-serving, gpu-sharing, memory-virtualization, scheduling, slo, multi-model]
updated: 2026-11-30
---

# Prism：用 GPU 内存气球统一空间/时间共享的多 LLM 服务

> **原题**：Prism: Cost-Efficient Multi-LLM Serving via GPU Memory Ballooning

## 核心问题与洞察

推理服务商必须为**大量模型**保持可用性：Hugging Face、阿里云等平台上千个 base 与 fine-tuned 模型，其中许多请求量极低但不可下线（§1）。工业界做法是为每个模型独占一个 model-parallel GPU 组，代价是 GPU 占空比常低于 **30%**（§1）。已有 GPU 共享方案分为两类，各自只能覆盖真实负载的一半：

- **空间共享**（MuxServe 等）：把多个模型同置一张 GPU，适合持续被访问的小模型；但 Novita 轨迹上模型 **超过 70% 的时间处于 idle**，静态切分会让 **50% 的 GPU 显存被占却闲置**（§3.1，§1）。
- **时间共享**（QLM、Aegaeon 等）：换入换出模型权重以回收空间；但权重加载需数秒，在请求突发期产生**模型抖动（thrashing）**，排队延迟直接击穿 SLO（§3.2，图 2a）。

作者对四份生产轨迹（Hyperbolic、Novita AI、Chatbot Arena 的 Battle 与 Chat）做了刻画，覆盖 11 天到 16 个月、**58 个异构模型**（表 1，§3）。两条关键观察：

1. **模型层：漂移的突发组（bursty group）**。模型以短促、不规则的突发接收请求，各模型的突发异步发生，因此任一时刻只有一小部分模型活跃，且这个集合**每小时变化 54–766 次**；四份轨迹上平均只有 **23%–50%** 的模型并发活跃（§3.1，图 1a，图 12a）。这种异构激活源自 compound AI / agentic 流水线：大模型（Llama-3.3-70B）作为中心推理组件持续在线，蒸馏小模型（DS-R1-Q-14B）只作为工具调用/校验的辅助组件被间歇触发。
2. **请求层：极端波动**。逐分钟请求率的变异系数 CV 普遍 **大于 1**，Hyperbolic/Novita 上许多模型每小时有 **40–100 个 idle 区间**（每个 >10 s）；且同一模型相邻两天的同时段请求率 Pearson 相关系数**接近零**，说明历史模式几乎无预测价值（§3.2，图 1b–1c，图 12b，图 13）。

两条观察互相冲突：突发组需要**时间共享**（把 idle 模型的显存腾出来），波动请求需要**空间共享**（活跃模型常驻以避免换页抖动）。图 2 的实验直接展示了两个极端都失败。**核心洞察**：GPU 显存是统一瓶颈，而两种共享策略只是切分同一块显存的不同部分——时间共享关心权重的换入换出，空间共享关心 KV cache 容量在并发模型间的伸缩。这正对应虚拟化里的**内存气球（memory ballooning）**：一个 balloon driver 从空闲模型回收显存，既可用于换入新模型权重（时间共享），也可用于压缩低速率模型的 KV 预留（空间共享），从而让两种模式在同一机制下连续切换、甚至同时存在（§4）。

## 核心设计

### 1. kvcached：LLM 的内存气球驱动（§5）

现有引擎（SGLang/vLLM）在应用层用 PagedAttention 预分配大 KV block pool 张量，物理显存一旦预留在无请求时也不释放，且不同模型 KV 布局异构（层数、head 数、head dim、token size 不同，如 Llama-3-8B 为 (32,8,128)、GPT-OSS-120B 为 (36,8,64)），因此不能共用统一张量池（§5.1，R1–R4）。Prism 把内存管理**下沉到 GPU runtime 层**，实现为引擎与显存之间的 shim `kvcached`（已开源，github.com/ovg-project/kvcached）：

- **虚拟/物理解耦**：为每个引擎预留一大段连续虚拟地址空间，让它以为在独占显存；物理页按需创建并惰性映射，以 **2 MB 页粒度**、**毫秒级开销**透明重分配（§5.2，图 4）。
- **D1 权重与 KV 统一管理**：kvcached 管理的显存与语义无关，权重与 KV 可跨引擎互相挪用；模型被换出时**动态下调其他模型的物理配额**，立即为新模型腾出空间。
- **D2 token block 自动映射**：内部 KV cache manager 把 token block 映射到虚拟/物理页，把不同模型的 token block 隔离到不同页，避免尺寸冲突并保持架构可移植。
- **D3 开销与碎片优化**：把每层独立 K/V 张量（共 2L 次分配）在虚拟空间重排为「一个 token 的所有层 K/V 连续」，从而一次批分配完成，作者称获得 **2L× 加速**；用预分配线程异步维护小页缓冲（引擎先取缓冲、释放页先回缓冲，仅超限或被回收时才真正释放）；优先使用部分填充页以降低碎片。
- **D4 弹性张量（eTensor）**：用 PyTorch 扩展接口抽象物理页分配，attention kernel **零改动**，且与 CUDA graph 兼容。集成到 SGLang 只需 **22 行**改动（§7）。

### 2. 快速模型加载与引擎池（§5.3）

冷启动原需数十秒，远超在线 TTFT SLO（数秒级）。Prism 解耦引擎与模型生命周期：每张 GPU 维护**预初始化引擎池**（已持有虚拟地址空间与分布式上下文），模型激活时直接取用；被换出时只释放物理内存、引擎归还池中。由于引擎按索引访问 token、依赖模型特定布局，Prism 增加 KV cache 虚拟内存管理器，在加载新模型时**一次性对齐**预留虚拟空间到新布局。权重加载方面，作者发现单 GPU 上多线程 `cudaMemcpyAsync` 无法打满互连带宽（驱动/硬件使其串行），于是把权重**分块、在同节点多 GPU 上并行加载再经 NVLink 汇聚**到目标 GPU；为避免干扰在跑任务，按单个权重张量为粒度流式加载，每卡只保留约 **30 MB** 缓冲。

### 3. 内存中心控制平面（§6）

联合优化放置、请求调度与内存分配是 $N^M$ 量级（$M$ 模型 $N$ GPU）且与调度耦合，在线不可解。Prism 的简化是把目标收敛到**内存竞争**这一个量上，分两级：

- **全局（集群级）负载感知放置（§6.1，算法 1）**：定义 **KV Pressure Ratio**，$KVPR = \frac{token\_rate \times token\_size / SLO}{shared\_kv}$，其中 token_rate 同时计入新准入请求的输入 token 与在跑请求的 decode token，SLO 取 TPOT（decode 对 KV 竞争最敏感）。按 $w\_token\_rate$ 降序贪心，把每个模型放到使 KVPR 最小的 GPU 上，从而**天然形成高低需求互补共置**；若迁移带来的 KVPR 改善不超过阈值 $\tau$ 则不动，避免无谓迁移。附录 A.2 仿 Graham 界给出 $KVPR_{max} \le KVPR_{OPT}\cdot(1 + \frac{C}{S_{g_{max}} - w_k})$。TP 模型被拆成 $tp\_size$ 份、加反亲和约束，保证分落不同 GPU。
- **局部（GPU 级）slack 感知请求仲裁（§6.2，算法 2）**：不用每模型独立队列，而用**每 GPU 共享请求队列**仲裁物理内存池。以请求 slack（deadline 与所需执行时间之差）为序，采用 **Moore-Hodgson 算法**（最小化误期请求数）：按 prefill 完成 deadline 升序追加，若当前时刻超过某请求 deadline 则**弹出执行时间最长的请求**。在 chunked-prefill 每步都有 prefill 在跑的前提下（由准入控制保证），$e_r = p_r/c_r$ 可估，调度对 TTFT 达成率最优。

放置策略还负责驱逐（idle 阈值，敏感性分析得约 **45 s** 最优，图 15a）与迁移：迁移时**源实例继续服务**直到目标就绪，仅承担极短切换延迟，因此不依赖快速互连；有 NVLink 时作为捷径，否则用 GPUDirect RDMA，都可退化为「驱逐+重激活」（<70B 模型数秒内）。

## 关键证据

原型约 **10,400 行 Python + 774 行 C++**，后端 SGLang，前端 Redis 队列，全局调度器为独立 Python 进程（ZeroMQ 通信），TP 模型只在 rank 0 跑本地调度后广播（§7）。测试床为 4 节点 × 8×H100-80G，节点内 **600 GB/s NVLink**，节点间 **100 Gbps 以太网**，双 52 核 Xeon 8480+、1.7 TB DRAM、PCIe Gen5（§7.1）。SLO 由独占 GPU 实测 P95 得到，TTFT **0.04–0.13 s**、TPOT **5.2–50.9 ms**，再按比例缩放。基线为 Static partition、MuxServe++（作者用 kvcached 把 MuxServe 移植到 SGLang 并泛化到异构模型，先验证其与原生 MuxServe 性能相当，表 2）、QLM、ServerlessLLM。

- **端到端（§7.2，图 5）**：8 模型 / 2 GPU 下，Hyperbolic 轨迹上在 **99%** SLO 达成时 Prism 支持的请求量是 MuxServe++ 的 **2.3×**、静态切分的 **3.5×**；Arena-Chat 上超过所有基线 **3×**。SLO 缩放实验中没有任何基线能在最大缩放档达到 99% TTFT，MuxServe++ 最好也只有 **84.79%** 与 **67.22%**。18 个 1B–8B 模型场景，Prism 只用 **4 张 / 5 张** GPU 就达到 99% TTFT 与 TPOT，而基线 8 张仍不达 99% TTFT。摘要给出的总体区间是 TTFT 达成率最高 **3.3×**、TPOT 最高 **2×**，同等达成率下成本降低 **2×** 以上或吞吐提升 **3.5×**。
- **大规模（§7.4，图 9）**：58 个模型（32B 用 TP=4、70B 用 TP=4/8）在 32×H100 上，Prism 用 **16 张 GPU** 即近 99% TTFT，MuxServe++ 需 **32 张**；SLO scale 5 / TPOT scale 2.0 时 Prism 16 卡达 99%，MuxServe++ 需 20 卡且要 SLO scale ≥30。QLM 随 GPU 增多反而恶化（空队列时选首个可用 GPU，触发无谓 swap，且其 swap 需重启引擎）。
- **消融（§7.3，图 6–8）**：跨模型弹性共享在 Model1 需求下降、Model2 突增后（第 20 s 起）显著扩大总 KV 用量与吞吐；开启全局放置后两卡负载更均衡（关闭时 GPU1 在 800–1000 s 近乎零可用显存，说明 GPU0 过载）；本地仲裁让 Model2 的 SLO 达成率提升 **超过 40%**。
- **开销（§7.5，图 10，图 14）**：模型激活 1B–8B **0.7 s** 内、14B **1.3 s**、>70B **1.5 s**；10 分钟窗口内只发生 2 次 idle 激活与 3 次跨 GPU 迁移，8B 模型迁移在 NVLink 上约 **20 ms**。最坏情况（恒定速率、无共享机会）下两个 Llama-3.2-3B 同置 A100-40G：32 req/s 时 TTFT 仅增 **3 ms（4%）**、TPOT 增 **4 ms（13%）**；28 req/s 时为 **2 ms（3.5%）/ 3 ms（7%）**。
- **生产部署（§7.6，图 11）**：kvcached 已在 **10K+ GPU** 集群的生产环境使用。用影子回放（同一请求流镜像到两个相同集群）隔离变量：Company A（3B–70B 混合共享池）每 GPU token 吞吐平均提升 **3.89×**，无 SLO 违规、尾延迟不变；Company B（商业推理商）每 GPU 收入提升 **2.86×**。

## 隐含假设与批判性分析

1. **「显存是唯一瓶颈」的模型在同节点混布下不总成立**。KVPR 只按 token 速率与共享 KV 容量算压力，把算力（SM 占用）、互连与 L2/带宽干扰排除在外。两个都是 compute-heavy 的长 prompt 模型被判定「互补」而共置时，chunked-prefill 会互相抢 SM；论文的最坏情况开销实验（§A.3）刻意用恒定速率、禁用全局与本地调度器，恰好回避了这一交叉干扰，因此 **3–13%** 的开销数字是偏乐观的下界。
2. **SLO 用 TPOT 而调度目标用 TTFT**。KVPR 分母选 TPOT SLO、仲裁算法优化 TTFT 误期数（§6.1，§6.2），二者在负载下并不一致。作者以「TTFT 门控请求何时开始、TPOT 由内存余量决定」论证，但这一论证依赖 decode 请求很少被抢占；在 KV 严重紧张、长 decode 请求被频繁 preempt 的场景下，TTFT 最优的接纳顺序会与 TPOT 达成率冲突，文中未给出该拐点的刻画。
3. **2 MB 页 + 多模型共享池的内碎片在极端异构下会放大**。论文的碎片优化（部分填充页优先、页隔离不同模型）在 58 模型 32 卡规模上表现良好，但每个模型至少占用整数个 2 MB 页并按层对齐，若模型集合进一步碎片化（例如大量 <1B 的 LoRA/adapter 级部署），固定 2 MB 粒度与「不同模型不共页」的隔离规则会让有效利用率下降；文中没有给出页粒度敏感性分析（只给了 idle 阈值与监控窗口，图 15）。
4. **迁移与激活的低延迟依赖同节点 NVLink / 预置引擎池**。跨节点（100 Gbps 以太网）时只能退化为「驱逐+重激活」，作者承认这需要「数秒」，而实测 TTFT SLO 低至 **0.04 s**。也就是说，当放置决策需要跨节点搬模型时，Prism 的收益实际来自「少搬」，KVPR 贪心 + 阈值 $\tau$ 是否足以在跨节点集群上避免抖动，论文的大规模实验全部在单集群 32 卡内完成，未验证。
5. **对 autoscaling 的正交性声明需要更细的边界**。§4 声明 Prism 与 autoscaling（Dynamo、llm-d、OME）正交，但两者都在改「副本数 × 放置」，Prism 的 KVPR 反馈与 autoscaler 的队列长度反馈可能形成振荡；文中未讨论二者的控制环耦合与稳定条件。

## 关联脉络

- **直接对比基线**：MuxServe（空间共享，模型即使 idle 也被钉在设备上）、QLM（SLO 感知的队列管理 + 时间共享）、[[ServerlessLLM]]（无服务器式换入换出，冷启动主导延迟）、Aegaeon（PD 分离式时间共享，需权重复制）、Static partition / MIG 式静态切分。
- **显存虚拟化路线**：vAttention 与 vTensor 同样用 CUDA VMM 解耦虚拟/物理内存，但目标是单模型下的编程简化与 kernel 效率，且需重写大量引擎栈；Prism 的差异是**保留 PagedAttention 兼容性**并跨模型收割。MSched 在超卖后做 GPU–CPU paging，Prism 则用协调放置**预防**超卖。
- **同批次相关**：[[EcoServe-OSDI26]]（商品 GPU 集群上的跨实例编排，同样以「减少数据搬运/协调开销」换取成本）、[[OpenTela-OSDI26]]（去中心化、异构资源的统一调度，与 Prism 的「集群级内存压力视角」构成互补的调度层）、[[Strata-OSDI26]] 与 [[DirectKV-OSDI26]]（KV/上下文缓存侧的容量与零拷贝优化，Prism 可视为把这类 KV 弹性扩展到跨模型维度）。
- **概念页**：[[LLM-Serving]]、[[KV-Cache]]、[[GPU-Memory-Management]]、[[Disaggregated-Serving]]、[[Prefix-Caching]]、[[vLLM]]、[[SGLang]]。
