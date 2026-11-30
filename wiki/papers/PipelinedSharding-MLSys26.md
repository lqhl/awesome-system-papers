---
type: paper
title: pipelined sharding：显存受限的端侧大模型推理
full_title: "Efficient, VRAM-Constrained xLM Inference on Clients"
venue: MLSys
year: 2026
source_pdf: "[[eb160de1de89d9058fcb0b968dbbbd68.pdf]]"
source_md: "[[eb160de1de89d9058fcb0b968dbbbd68.md]]"
tags: [client-inference, vram-budget, cpu-gpu-hybrid, profiling, moe, vision-language-model]
updated: 2026-11-30
---

# pipelined sharding：显存受限的端侧大模型推理

> **原题**：Efficient, VRAM-Constrained xLM Inference on Clients

## 核心问题与洞察

端侧要跑高精度 LLM/VLM（论文合称 xLM），真正的一等约束是显存预算，而不是模型能不能塞进内存。作者把目标定成一个具体的产品问题：给定用户指定的 VRAM 预算，为给定模型取得最好的 TTFT 与 TPS（§1）。以交互可用性为尺，人默读约 238 WPM、按 0.75 词/token 折算约 4–5 TPS，这条线被当作评测的硬门槛（§2）。

现有做法为何不够（§1、§3）：

- 量化、蒸馏、剪枝、token 压缩都会掉精度，作者把它们判为「最后手段」，因为端侧应用要的是高精度模型的**无损**推理。
- CPU-GPU offload 是无损的，但没有单一方案同时覆盖交互与批处理、高分辨率 VLM、dense 与 MoE、以及系统条件（CPU 线程数、PCIe 带宽、VRAM 预算）与推理条件（执行阶段、上下文长度）的自适应；Table 1 就是这张能力对照表。
- 最直接的产品级缺口：没有框架把 VRAM 预算当命令行参数。llama.cpp 只能手调 `-ngl`，而实际占用取决于中间张量、batch 与分配器行为，只能靠「装—跑—量—调」的试错搜索（§6）。

关键洞察来自一个朴素的观察：调度单元选得对，最优策略其实只有少数几种。作者把层在 attention 与 FFN 之间切开，因为算力强度在这里发生跳变，切出的 sub-layer 是**计算同质**的，于是可以按优先级做粗粒度放置；再把「每次迭代新处理的 token 数」作为唯一自变量——token 多则计算受限、少则带宽受限——整个宽谱工作负载就被离散成少数档位（§7 的经验总结）。于是不必枚举所有映射，只需生成少数几套本质不同的方案，用 profile 驱动的成本模型选一个。

## 核心设计

### 1. 三阶段：install / planning / inference（图 1、算法 1）

install 阶段跑一次约 15 分钟的 kernel 基准，覆盖 matmul、GQA、MHA、MoE routing 与 element-wise，跨张量尺寸、量化类型、上下文长度与 KV head 数；CPU 侧同时变线程数，并且**在并发 PCIe 流量下**测量（以捕获内存控制器争用），GPU 侧用 10 次异步 kernel 启动的总完成时间来隐式捕捉并发能力。产物约 170 KB（§4）。

planning 阶段按 sub-layer 切图，按优先级 attention > KV cache > FFN > outputs 把尽量多的 shard 钉在 VRAM 的 pinnable 区（§4，优先级借鉴 EdgeMoE）。剩余 shard 生成三套方案：

- Plan One（GPU-only）：全部留在 sysRAM，执行前拷到 VRAM 的 scratch 双缓冲；高 token 数的批次用计算掩盖拷贝，低 token 数时 PCIe 就是瓶颈。
- Plan Two（Static）：按优先级永久划分 CPU/GPU，跨 PCIe 只传中间输出，适合上下文长、KV 张量大的场景。
- Plan Three（Dynamic）：更少 shard 走 CPU，更多 shard 通过超额占用 scratch 双缓冲上 GPU，权重流式与前一 CPU shard 重叠；作者明确指出 CPU 计算与 PCIe 共享内存控制器，两者互相拖慢但总吞吐可以更高。

### 2. token tier 查表（§4「Planning Phase」「Inference Phase」）

档位集合为 `J = {1, 4, 16, 32, 64, 512, 1K, 2K, 4K, 8K, 16K}`，每个档位预先生成三套方案、用成本模型选最优并存表。推理时每次迭代取使 `⌈batchwideNewTokens / tierSize⌉ × estimatedSchedTime` 最小的档位。对处于 context 阶段的请求，档位大小顺带充当 chunked prefill 的 chunk size，因此这套机制天然兼容混合批次。

### 3. 成本估算：精确匹配 + roofline（§4「Profiler-based timing estimation」）

kernel 先按 op 名、量化级别、线程数、维度做精确匹配取 FLOPS；只匹配上前三项时，在维度空间做最近邻，再用 roofline 判断该 kernel 是计算受限还是带宽受限，分别以 FLOPS 或字节/带宽估算。11,126 个 op 中 24% 精确匹配、32% 部分匹配、44% 被跳过（主要是 RESHAPE/VIEW 这类元数据操作）。一个 shard 的估计时间是 compute 与并发 PCIe 传输时间的较大者。

### 4. VLMOpt：三个已知技巧的工程落地（§5）

针对 Qwen2.5-VL 家族（含 CR1）：(a) 把全部视觉权重张量分配并钉在 CPU，执行时流入 GPU；(b) 在视觉编码器里启用 FlashAttention，并对 Q 张量分块——分块会破坏 FlashAttention 的 cache 友好工作集并要拼接部分输出，但能把 1440p 的视觉显存压到 2 GB 以下；(c) 重排代码，使视觉编码完成并释放其 GPU 分配之后才初始化语言上下文，于是峰值 VRAM 取「视觉 / 语言」的较大者而非两者之和。三项都不新，价值在于把高分辨率 VLM 在 llama.cpp 里变得可跑。

## 关键证据

评测在 llama.cpp branch 6097 上做，六个模型（IGI SDK 的两个 LLM 与一个 VLM、CR1、两个 MoE），三台 Windows 11 客户机：笔记本 cli1、常规台式 cli2、高端台式 cli3，默认用满物理核（cli1/cli3 各 16 线程，cli2 8 线程）（§6、表 2、表 3）。

- cli3 上交互模式（batch=1）：TTFT 平均 2×（最高 6.7×）、TPS 平均 3.7×（最高 30×，qwen235b 在 64K 上下文）、E2EL 平均 2×（最高 4.3×），对照物是逐模型逐预算搜索出最大 `-ngl` 的 llama-cpp-baseline（§1 贡献 3、§7、图 2）。
- 极限压缩下的可用性：qwen235b 磁盘 77 GB（相对 2G 预算约 39× 压缩）在 1K 上下文得 7.7 TPS，16K 上下文仍有 5.2 TPS，跨过 4–5 TPS 门槛（§7、表 4）。
- 批处理（batch > 1）：batch-wide TPS 平均 2.3×，最高 8.2×（qwen30b、4K 上下文、batch 16、unified KV），非 unified KV 下同一配置为 5.2×（§7「Batching」、图 7）。
- 规划器有效性：105 个配置（nemo8b/qwen30b、PCIe gen3/gen5、1/16 线程、4K/16K、多个预算）上，规划器 105/105 选中真正最优的那套方案；单方案延迟预测的中位误差约 10%，但不影响排序。三套方案各自被选中过：Static 76 次（72%）、Dynamic 19 次（18%）、GPU-only 10 次（10%），没有一套在任何条件下都最优（§7「Profiler effectiveness」）。
- 敏感性：8G 预算、16K 上下文下 qwen30b 从 1 线程 10.3 TPS 升到 16 线程 24.0 TPS；PCIe 由 gen3（16 GBps）换到 gen5（64 GBps），TTFT 加速比从 1.2× 升到 2.4×，TPS 只变 4–6%（此时解码期选中了几乎不碰 PCIe 的 Static 方案）（图 5）。
- 与手调旋钮比较：对 qwen30b 叠 `-cmoe`/`-kvo` 的基线，本文在多数条件下胜出，64K 上下文 TPS 最高提升 21.8×；手调方案在低预算小上下文时能追平 TPS 但 TTFT 持续变差（图 3）。
- VLM：vnemo4b 的 E2EL 最高改善 1.78×，并能在 2G 预算下工作，且「低 2G 预算仍取得与基线相当的 E2EL」；CR1 的显存需求从 20 GB 降到 2 GB（10×），使 1440p 这类原本跑不动的配置可跑（§7「VLM Performance」、表 6、表 7、表 8）。

## 隐含假设与批判性分析

1. **两组头部数字都不在「同预算、同无损」的条件下取得。** 其一，论文以「无损」为由排除量化类方案，但也没比较被引用却未实验的并行 CPU-GPU 推理工作（MoE-Lightning、Fan 等、HeteGen、TwinPilots）：30× TPS 的分母是作者自己逐预算调优 `-ngl` 的 llama.cpp，而不是该问题上已知最好的无损系统。其二，CR1 的 10× 显存对照的是 vLLM 峰值：作者自述 vLLM 低于 20 GB 无法运行、峰值处差异「更多源于 vLLM 对多模态输入的处理」，而 llama-cpp-baseline 在 1440p 全预算、1080p ≤10G、720p ≤4G、480p 2G 直接 OOM。两组数字证明的都是「我们能跑、它们跑不了」，而不是同条件下的更快。
2. **档位切换成本没有被计量。** 每档都预生成三套方案，推理时逐迭代选档；但重钉 shard、重建双缓冲、重新布局张量的代价在成本模型里看不到，实验批次也是同质的（每请求上下文统一为 1K 或 4K）。真实混合批次里「一个 prefill + 若干 decode」会让档位在相邻迭代间跳动，这种抖动是这套设计的结构性风险，却未测。
3. **profile 的有效期假设承担了关键重量。** 安装期一次的 15 分钟 profile 要跨会话复用，作者只说「只有在核心 GPU 软件库更新时才需要重新 profile」，并明确「目前不处理温度」——尽管同一段又提出可以按电源状态预先 profile。笔记本与游戏本恰恰是频率随温度漂移最厉害的形态，而评测三台机器全是 Windows 11 台式/笔记本固定配置。
4. **设备模型把最需要这个方案的一类硬件排除了。** 前提是 sysRAM 容量大于模型加 KV、主存带宽 50–300 GBps、单块独显走 PCIe、实现绑定 CUDA。统一内存的核显机器（正是显存最紧张的那一端）不在适用范围内；六个模型也全是 NVIDIA 系或 Qwen GGUF，跨厂商的可移植性只有「算法与 GPU 厂商无关」一句声明（§2）。
5. **「与其他应用并发」这一动机只做了手工演示。** 与 Cyberpunk 2077 同跑的实验里，甜点预算由人工实验找出，进程间是时间片而非并发 kernel，作者自己说真正的自动协同调度需要另一套调度器（AMP 或 CiG），并把它划到工作范围之外。所以「让 LLM 与游戏共存」目前是现象观察，不是系统能力。
6. **规划器 100% 命中最优是一个分布内测试。** 105 个配置取自 2 个模型、2 代 PCIe、2 个线程数、2 个上下文长度，正好覆盖 profile 库所刻画的维度；「三套方案都各有用武之地」的结论因此是自洽性验证，而不是对未见模型/未见 op 的泛化验证——尤其当 44% 的 op 在成本模型里被直接跳过时。

## 关联脉络

- [[LLM-Serving]]：本文把 serving 的调度问题搬到单机端侧，自变量从「吞吐 vs 延迟」变成「VRAM 预算」，但 token 档位与 chunked prefill 的复用说明两边的最优结构是同一个。
- [[KV-Cache]]：KV cache 在这里既是放置对象（优先级仅次于 attention 的 shard）又是上下文长度的函数，30× 的 TPS 提升主要来自「把 KV 也纳入 shard 调度」，而不是权重搬运本身。
- [[Chunked-Prefill]]：token 档位顺带充当 prefill 的 chunk size，是「调度粒度」与「批处理粒度」合流的一个干净例子。
- [[Compute-IO-Overlap]]：三套方案的本质区别就是重叠方式——GPU-only 用计算掩盖拷贝、Static 消除拷贝、Dynamic 让 CPU 计算与权重流式重叠；「CPU 与 PCIe 抢内存控制器」这条竞争关系是它比一般 overlap 论述更细的地方。
- [[MoE]]：MoE 模型让 FFN 成为可整体外置的单元，优先级表里 FFN 排在最后正是利用这一点；dense 模型上同一套方案仍然成立，但收益来源不同。
- [[FlashAttention]]、[[vLLM]]：前者的 Q 分块被用来把视觉显存换成可调的旋钮，后者作为 CR1 的对照暴露出多模态路径的工程差距；[[Model-Parallelism]] 则是被显式放弃的另一条路（跨层切分优于跨层内切分）。
