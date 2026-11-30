---
type: paper
title: Strata：长上下文服务的分层上下文缓存与 GPU 辅助 I/O
full_title: "Strata: Hierarchical Context Caching for Long Context Language Model Serving"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-xie-zhiqiang.pdf]]"
source_md: "[[osdi26-xie-zhiqiang.md]]"
tags: [long-context, prefix-caching, hierarchical-caching, io-efficiency, scheduling]
updated: 2026-11-30
---

# Strata：长上下文服务的分层上下文缓存与 GPU 辅助 I/O

> **原题**：Strata: Hierarchical Context Caching for Long Context Language Model Serving

## 核心问题与洞察

长上下文请求的复用性极强（文档问答、RAG、agent 记忆），因此生产系统普遍采用跨 GPU HBM、CPU DRAM、SSD 的**分层上下文缓存**（CachedAttention、Pensieve、LMCache、Mooncake 等）。但 Strata 指出，朴素的分层设计会退化为 **I/O-bound**：把历史 KV 从 CPU 搬回 GPU 的代价超过了「prefill 新 token 的计算量」，而这恰恰是大多数系统的隐含假设。

量化证据（图 1，Qwen2.5-14B + LooGLE，SGLang 卸载到 CPU）：**74% 的 prefill 时间阻塞在 KV 传输上**，端到端吞吐最多掉 **4×**。即便换用本文优化后的 I/O 机制（达到 PCIe 理论带宽的 75%），**仍有最多 24% 的 prefill 时间在等缓存加载**。容量压力也具体：**40 GB HBM 对 Llama-8B 只能装约 0.3M token**，几篇长文档或几百轮对话就填满。

作者把成因拆成两个正交问题：

**问题一：KV 布局导致带宽利用率极低（§3.1）。** 用 Little's Law 把吞吐写成 $X = C\cdot S/L$——受限于驱动队列深度与应用层并行度，$C$ 很快触顶，于是**增大 $S$ 成为唯一现实杠杆**（打满 PCIe 5.0 的 75–80% 需要 **1–2 MB** 级传输）。但 LLM 系统恰恰需要**小页**（典型 32 / 16 / **1** token，对应 TensorRT-LLM / vLLM / SGLang），因为缓存匹配以页为粒度。实测（图 2，Mistral-24B + ShareGPT）页大小从 1 增到 512 会让平均 TTFT 最多涨 **2×**、P90 涨 **2.9×**。于是页 32 下传输 8192 token 的 KV 只能拿到 PCIe 5.0 理论带宽的约 **22%**；在峰值带宽高 6× 的 Grace-Hopper 上跌到 **5%**。

还有一个被忽视的布局冲突（§4.2.1，图 6）：GPU 侧偏好 **layer-first**（同层所有 token 连续，attention kernel 一次读一大段），但对传输是灾难——一个逻辑页（一个 token 跨所有层）被切成 $L$ 个仅数 KB 的不连续碎片；**page-first** 对传输友好但会给 attention kernel 加一层地址间接。这个矛盾在纯 DMA 方案下无解。

**问题二：调度器对缓存加载成本与 delay hit 视而不见（§3.2）。** 既有系统或假设「prefill 的计算足以隐藏第 $N+1$ 层 KV 的加载」（layer-wise overlap），或在重算更划算时选择重算——长上下文下两者都失效。更微妙的是 **delay hit**（借自网络缓存文献）：同一上下文的多个请求在首次 miss 尚未解析完成时到达，后续请求被当作 miss 处理，尽管首次完成后本应命中。Mooncake agent tool trace 中 **38% 的请求与另一请求共享至少 6k token 的前缀且在 1 秒窗口内到达**；现代异步调度器把「miss 解析窗口」拉长到整个批的执行时间，进一步放大该效应。

## 核心设计

Strata 已合入 [[SGLang]] 并在多家 AI 公司生产部署，分数据面（Cache Controller）与控制面（Scheduler），元数据载体是把 SGLang 的 RadixTree 扩展成的 **HiRadixTree**（兼具页表与每页元数据）（§4.1，图 4）。系统采用 **P-D 共置**、按时间片交替执行 prefill 与 decode 批，并沿用 prefill-first 以优化 TTFT 并做大 decode 批。

### 1. GPU 辅助 I/O：用小 kernel 做大数据搬运（§4.2）
不反复调用 `cudaMemcpyAsync`，而是**启动一个 CUDA kernel**：数千线程，每线程把一小块数据从源（GPU 全局内存或 CPU 注册的 pinned 内存）读进寄存器，再流式写到目的端。三个优势精确对应 Little's Law 的三项：
- **提高 $C$**：GPU 可提供数千并发 I/O，而 CPU 侧通常只有数十；
- **兼容小 $S$**：高效粒度只要 **128 字节**（多数架构），足以容纳 KB 级的单页 KV，**不必为效率而放大页**；
- **免费布局变换**：I/O kernel 里的轻量计算几乎零成本，线程只需对目标偏移多做一次算术即可完成 layer-first ↔ page-first 转换。

这最后一点是全文最漂亮的一手：**GPU 侧保持 layer-first，host/disk 侧采用 page-first**，两个内存层次的布局需求被解耦。

代价是 kernel 与计算争抢 SM。作者的处理不是「尽量少用」，而是**反其道用小数量的大 CUDA block**，诱导硬件调度器把 I/O kernel 限制在极少数 SM（可少至 1 个）上，并用底层指令绕过 cache 减少污染。微基准（图 5，H200，I/O kernel 与 prefill（2 请求 × 4k）+ decode（16 请求 × 4k）并发）：**2 个 block × 1024 线程**即可达 **48 GB/s**，prefill 性能损失 **<5%**、decode **<10%**。故默认配额为 CPU→GPU 加载（关键路径）用 2 个 block，GPU→CPU 备份（非关键路径）用 1 个 block。

外部存储只做「机会式」处理（§4.2.1）：检测到存储层命中就把数据预取进 host，预取延迟与请求排队时间重叠；一旦调度器选中该请求，**终止在途预取**并只用已经就绪的部分（best-effort 策略），另可选 wait-complete 或 timeout 策略。

### 2. 三段式缓存感知调度（§4.3）

**（a）delay hit 延迟化（§4.3.1）。** 在 HiRadixTree 中引入 **transient node**：同样以 token ID 为遍历键，但不指向内存索引，而携带 `in-queue`（有新请求引用了该上下文）或 `in-flight`（对应缓存正在计算）标记。若请求命中已有 transient 节点，则**推迟到下一轮、但置于等待队列头部**，以享受即将变热的缓存并尽量少伤 TTFT。为避免把偶然短前缀匹配当 delay hit，阈值设为 **100 token**。

**（b）均衡批构造（§4.3.2，算法 1）。** 默认 FIFO 组批不考虑 I/O。Strata 用 HiRadixTree 取得每请求的 load 与 compute 需求，维护 `loading_bound` 判据（聚合 load/compute 之比，默认 **100**，对应图 1 中停顿开始出现的点）。若加入某请求会使批 loading-bound 则移入降级列表，否则加入并**优先补入与它有 bundle hit 的请求**（bundle hit 是 delay hit 的对偶：多请求共享同一上下文，同批执行既均衡 load 又省显存与片上带宽）。降级请求保留原顺序、每轮从队首开始以防饥饿。

**（c）气泡填充（§4.3.3）。** 仍为 loading-bound 时，把准备好的 prefill 批推后，先发一个 **decode 批**与上下文加载并发：decode 压 HBM 带宽、加载压 PCIe，两者几乎不重叠。

### 3. 三种写策略（§4.4）
不同负载在写带宽、容量、持久性与复用间权衡不同：**write-back**（仅濒临淘汰时备份，省带宽但可能阻塞关键路径）、**write-through**（每次生成即备份，适合内容须持久化的对话）、以及默认的 **selective-write-through**（HiRadixTree 节点带计数器，访问次数超过阈值才备份；阈值 1 即等价 write-through，默认 **2**）。所有层次默认 LRU。

## 关键证据

三套平台（§5.1）：**H200**（8×H200 + NVLink，Sapphire Rapids，1.6 TB DRAM，每卡 **PCIe 5.0 x16 = 64 GB/s 单向**）、**H20-storage**（8×H20 + Intel P5510 NVMe，**7 GB/s** 读）、**GH200**（H100 + Grace 64 核 ARM，464 GB LPDDR5X，**384 GB/s 单向**）。模型 Llama-3.1-8B（单卡）、Qwen2.5-14B-1M（单卡）、Llama-3.1-70B（4 卡 TP）；数据集 LooGLE（Wikipedia 部分）、NarrativeQA（过滤超 128K 后取 50 篇）、ReviewMT（多智能体审稿对话）、ShareGPT（短上下文对照）。Poisson 到达、在飞请求上限 128、CPU 侧 **1 TB pinned DRAM**（GH200 因平台限制 400 GB）。基线：vLLM v0.8.5 + LMCache v0.2.1（chunk 256、页 32）、TensorRT-LLM v0.17.0 + HiCache（页 32）、SGLang v0.4.5 上的 SGLang-HiCache（layer-wise overlap + `cudaMemcpyAsync`，对齐 CachedAttention/Pensieve/FlashGen 的做法）。

- **端到端（§5.2.1，图 8，LooGLE，同 TTFT 下比较吞吐）**：Llama-8B 相对 SGLang-HiCache / vLLM-LMCache / TRT-LLM-HiCache 为 **3.2× / 2.6× / 1.9×**；Qwen-14B 为 **3.9× / 2.1× / 1.9×**；Llama-70B 为 **5× / 5× / 3.75×**（摘要口径的 5× 与 3.75× 即出于此）。ReviewMT 上 decode 更长、prefill 占比下降，Llama-8B 仍为 **1.7× / 2.3× / 2.3×**。启用分层缓存的系统能稳定达到约 **95% 命中率**，而无分层缓存在 LooGLE 上迅速耗尽显存、反复重算。
- **热缓存稳态（§5.2.2，NarrativeQA）**：先预热 CPU 侧全部上下文 KV、再清空 GPU 缓存后重放，Strata 相对 vLLM-LMCache 在 8B/14B/70B 上分别提升 **2.3× / 2.6× / 2.5×**（TRT-LLM-HiCache 不支持预热故缺席）。
- **短上下文不退化（§5.2.3）**：ShareGPT 上平均 TTFT 与其他系统可比；作者坦白 SGLang 引擎本身在 8B/70B 上因 kernel 差异略逊于 vLLM/TRT-LLM，已把这部分扣除。
- **组件归因（§5.3.1，图 9）**：以 SGLang-HiCache 为底，仅加调度的 Strata-Schedule-Only 峰值吞吐最高 **1.8×**，仅加 I/O 的 Strata-IO 最高 **2.3×**。**低请求率下调度收益更大**（批小、I/O 压力轻），高请求率下 I/O 成为主瓶颈，GPU 辅助 I/O 不可替代。与同为 CUDA-kernel I/O 的 vLLM-LMCache / TRT-LLM-HiCache 相比，低率时相当，高率时 Strata-IO 更优——作者归因于更强的干扰规避。另一个对照 **Strata-IO-LPM**（longest prefix match）在低率下靠提高设备页复用获益，但高率因更频繁淘汰而失去优势。
- **页大小敏感性被消解（§5.3.2，图 10）**：SGLang-HiCache 增大页先升后降，**即便取最优的页 512 也只有 Strata-IO 的 93%**，主因是命中率低 **2.4%**。这直接支撑「不必为传输效率牺牲缓存粒度」的主张。
- **四类优化在不同 cache distance 下的归因（§5.3.3，图 11）**：最小距离（同上下文请求相邻）下延迟化收益最大，峰值吞吐 **+42%**；最大距离下延迟化无效（相似请求天然被拉开）。I/O 效率在 shuffle 与最大距离下分别 **+76% / +95%**（距离越大命中越靠 CPU DRAM）；均衡批再各加 **+11% / +12%**；气泡填充 **+8% / +3%**（shuffle 因方差大而受益更多）。这组数字说明**四项技术的相对价值完全由负载模式决定**，是本文最诚实的部分。
- **delay hit 的两个放大因子（§5.3.4，图 12）**：缓存解析时间（由 prefill 与调度延迟决定）与系统吞吐；1k token 输入的解析时间典型在**数百毫秒到数秒**。该实验用 Mooncake trace 的模拟执行（缓存容量设为无限以排除淘汰干扰），因为实测平台吞吐不够高。
- **解耦布局对磁盘缓存的作用（§5.3.5，图 13）**：DeepSeek-V3 在 8×H20、页 32、12 req/s 下，page-first 把平均 TTFT 改善 **2.1×**、吞吐 **1.3×**。
- **GH200 对照（§5.4，图 14–15）**：384 GB/s 的硬件提升对 SGLang 基线帮助有限；Strata-IO 把持续带宽从 **40 GB/s 提到 150 GB/s**，但**仅靠 Strata-IO 仍打不过 PCIe 上的完整 Strata**——必须有带宽感知调度才能吃到新硬件红利，完整 Strata-GH 才逼近「无限带宽」的 Oracle。

## 隐含假设与批判性分析

1. **「长上下文 = prefill 主导」的范围声明是整篇的前提**：§3 明确承认短上下文、长生成、单轮负载存在，但把优化目标锁定在 prefill 主导的长上下文。这解释了为何短上下文只做「不退化」验证，也意味着在 agentic 长输出场景（如 ReviewMT 中 decode 占比上升）收益会从 5× 掉到 1.7×。读者不应把 5× 当作通用数字。
2. **「机会式预取 + 终止在途预取」的代价缺分析**：§4.2.1 说一旦请求被选中就终止预取、只用已就绪部分，这会把延迟转嫁回关键路径。虽提供 wait-complete 与 timeout 替代，但没有三者在 SSD 层面的定量对比（§5.3.5 只测布局收益）。
3. **GPU 辅助 I/O 的干扰测量是小规模单点**：图 5 的结论（2 block × 1024 线程 = 48 GB/s，prefill 损失 <5%）只基于一个批配置与 Llama-8B。而在 70B + 4 卡 TP 下集合通信对 SM/L2 的压力模式不同，I/O kernel 与 [[NCCL]] 通信争抢 SM 的可能性未被测量。
4. **公平性与 SLO 是自认的软肋**：算法 1 以聚合 I/O 效率与吞吐为目标，降级列表虽保留顺序，但**个体请求仍可能被反复推后**；§6 承认「可能对个别请求造成 SLO 违约」。在多租户环境里这是比吞吐更硬的约束。
5. **delay hit 治理依赖可配置阈值，而阈值缺少鲁棒性证据**：默认 100 token（delay hit 判定）、100（loading_bound 比值）、2（selective-write-through 计数）。这三个数都直接决定「延迟化 vs 饿死」「均衡 vs 批小」「写带宽 vs 命中率」三组权衡，论文只给出选定值的动机（如 100 对应停顿起点），未做敏感性扫描。生产环境中 trace 变化时，这会是首要调参负担。
6. **缓存一致性的隐含假设**：延迟化等价于假设**同一上下文的计算结果完全确定**。若同一前缀伴随不同采样参数、tokenizer 版本或 adapter/LoRA，transient node 的 token-ID 匹配就不足以保证可复用——ReviewMT 与 LooGLE 都是单一模型、无 adapter 的设置。
7. **稀疏/线性注意力是空白（作者自述）**：§6 承认 Strata 面向 dense KV，hybrid 注意力在内存管理与调度策略上都需重新设计；HiRadixTree 的「页」语义在 MLA/latent cache 下需重定义。
8. **硬件趋势的自我设限**：§5.4 显示 GH200 的高带宽被软件浪费（40→150 GB/s 仍远低于 384 GB/s），且 Strata-IO-GH 都打不过 Strata-PCIe——这是对「等新硬件解决一切」的否证，也间接支持了 [[DirectKV-OSDI26]] 那类零拷贝方案（GPU 辅助 I/O 在 150 GB/s 处撞墙，说明搬运范式本身有上限）。

## 关联脉络

- **分层上下文缓存谱系**：CachedAttention（layer-wise overlap + 异步备份）、Pensieve（多层 KV 缓存，方法论被本文沿用，如 60 s thinking time）、FlashGen（re-order 执行调度，已合入 SGLang 并作为本文基线）、[[Mooncake]]（跨节点 KV 池 + 集中式调度）、MemServe（全局调度 + 弹性内存池）、[[CacheBlend]] / CacheGen（近似 KV 复用，与本文的 exact caching 正交）。Strata 的差异化在于**不依赖专用网络硬件**，只在单计算实例内做内存管理与调度。
- **前缀缓存机制**：SGLang 的 RadixTree（本文扩展为 HiRadixTree）、vLLM 与 Mooncake 的 hash 方案、LMDeploy 的粗粒度 trie；概念页 [[Prefix-Caching]]、[[KV-Cache]]、[[Memory-Tiering]]。
- **host–GPU I/O 技术族**：GDRCopy 与 CUDA Unified Memory 提供低延迟细粒度传输但难以维持大 KV 带宽；CUDA 12.8 新增的 `cudaMemcpyBatchAsync` 走 DMA 引擎、不争 SM，实测 **38 GB/s vs 48 GB/s**，作者建议用于非关键的备份路径。
- **同批次工作对照**：[[DirectKV-OSDI26]] 用零拷贝彻底消掉 staging 与双倍搬运（把瓶颈从互联搬回 HBM），[[ECHO-OSDI26]] 用 graph 化 + 无损预取消掉管理与传输开销，二者是 Strata 之外的另两条「搬运效率」路线；[[EcoServe-OSDI26]] 论证弱网络集群上「不搬」；[[Prism-OSDI26]] 同属多请求共置下的显存与缓存重排。
