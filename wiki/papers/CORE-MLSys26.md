---
type: paper
title: CORE：移动 LLM 联合能效调频调度
full_title: "Rethinking DVFS for Mobile LLMs: Unified Energy-Aware Scheduling with CORE"
venue: MLSys
year: 2026
source_pdf: "[[aab3238922bcc25a6f606eb525ffdc56.pdf]]"
source_md: "[[aab3238922bcc25a6f606eb525ffdc56.md]]"
tags: [dvfs, mobile, energy-efficiency, frequency-scaling, llm-inference, android]
updated: 2026-11-30
---

# CORE：移动 LLM 联合能效调频调度

> **原题**：Rethinking DVFS for Mobile LLMs: Unified Energy-Aware Scheduling with CORE

## 核心问题与洞察

移动端 LLM 推理同时压榨 CPU、GPU 与内存：即使模型主要跑在 GPU 上，主流框架（llama.cpp + OpenCL/CLBlast）仍需 CPU 全程参与，因为 ARM Mali 这类移动 GPU 只支持很浅的硬件队列（最多 2 个待处理项），OpenCL runtime 只能在 CPU 上维护更深的软件队列并不断派发下一个 kernel（§2.2）。而 Android 的三个调频器各管一段、互不知情：

- CPU：Energy-Aware Scheduling（sched-pixel EAS），按频率无关的利用率估计挑最低可满足频率；
- GPU：Quickstep，按厂商给定的利用率上下阈值升降频，阈值是为通用图形负载调的；
- 内存：interactive governor，按总线利用率调 MIF 频率。

作者先做量化刻画：Pixel 7 / Pixel 7 Pro（Tensor G2 + Mali-G710 MP7，Android 13，Monsoon 0.2 ms 采样）上共有 18 × 12 × 13 = 2808 种 CPU/GPU/内存频率组合（§4）。在**与默认 governor 同等能耗**下，最优固定频率组合可把 prefill TTFT 与 decode TPOT 分别降低最多 40.4% 与 31.8%（TinyLlama）、23.0% 与 37.1%（StableLM）；反过来在同等延迟下，能耗可降 14.9% 与 5.0%（TinyLlama）、16.6% 与 12.3%（StableLM）。在 16 种 prefill/decode 长度组合上，Pin-Opt 平均比 Gov 端到端快 54.9%，最大一例（128 prefill / 256 decode）从 115.2 秒降到 42.5 秒，降 63%（图 2）。

**关键洞察**：问题不是某个 governor 调得不好，而是**缺少跨资源协调**。逐组件隔离实验给出三处证据：decode 阶段即使 CPU 固定在最高 2850 MHz，GPU 平均利用率也只有 70.9%，达不到 Quickstep 的目标区间，于是 GPU 频率被压低（有效频率 424.4 MHz / 411.0 MHz），而固定在 848 MHz 能把 TinyLlama 的 TPOT 从 215.1 ms 降到 126.9 ms、能耗基本不变（402.7 → 396.5 mJ）；prefill 阶段 GPU 利用率高（CPU 固定 2188 MHz 时达 82.8%），governor 反而接近最优；内存 governor 在固定 CPU/GPU 频率时已接近最优（§5.1、§5.2）；EAS 在 prefill 与 decode 都偏保守（固定 CPU 2188 MHz 时平均利用率只有 17.5% 与 25.7%）。

最严重的是**对抗性螺旋**（§5.4，图 8）：降低 CPU 频率会拖慢 OpenCL runtime 派发，GPU 利用率随之下降，GPU governor 再降频，等待变长又让 CPU 利用率更低。实测 trace 中 GPU 在 250–338 ms 内从 848 分四步降到 510 MHz，CPU 在 363 ms 从 1277 降到 1106 MHz，最终 GPU 在 821 ms 触底 151 MHz、CPU 在 935 ms 触底 500 MHz。

## 核心设计

### 1. 两阶段离线搜索

CORE 的目标是两个对偶问题：G1 在给定能耗预算下最小化延迟；G2 在给定延迟目标（prefill 用 TTFT、decode 用 TPOT）下最小化能耗。做法完全离线：

- 关键观察是**目标频率组合与输入内容无关，主要由 prefill 长度决定**。于是把 prefill 长度分为 5 个区间，每区间取一个代表长度，再加一个采样 decode 长度，共 6 个设置需要搜索（§6）。
- 离线由应用开发者为每个「设备型号–模型」对做一次，随应用分发，终端用户不承担开销；同一机型 + 同一模型的用户共享结果。

### 2. Step 1：GPU 频率搜索（§6.1）

固定 CPU/内存时，energy-per-token 关于 GPU 频率是 U 形曲线（图 3）。对 G1，从最高 GPU 频率逐档下降，停在**第一个能耗低于预算**的频率；因为更低频率虽然可能仍满足预算但延迟更长，所以同时保留第一个满足预算的 F 与它前一档 F′ 两个候选（F′ 也许存在某个 CPU 频率能把它拉回预算内）。对 G2，先找“最低能耗频率”（从最高频下降，直到能耗开始回升），再看延迟目标 L 落在哪：若目标高于最低能耗频率的延迟（如 L1）就直接选它，否则取延迟在目标两侧的相邻两档（如 L2）。

### 3. Step 2：CPU 频率搜索

由于默认 CPU governor 系统性偏低，第二步在 Step 1 选出的（至多两个）GPU 频率上搜索 CPU 频率：G1 从最高 CPU 频率下降，停在首个能耗低于预算者，输出该候选下延迟最低的 CPU/GPU 组合；G2 从最高 CPU 频率下降，停在首个延迟超过目标者，输出能耗最低的组合。**内存 governor 保持默认**，因为 §5.2 显示它已接近最优。

### 4. 为什么只搜 GPU 再搜 CPU（关键取舍）

搜索顺序不是任意选的，它直接来自 §5 的两条发现：其一，GPU 频率是主要影响因子，所以先定 GPU 再微调 CPU 能把搜索压缩到线性量级（相对 2808 种组合减少 374×）；其二，两个 governor 会互相拖低频率，所以 Step 1 必须**钉住** GPU 频率来观察能耗-延迟的真曲线，而不是让 Quickstep 自己去选。三步搜索（GPU 候选 → CPU 候选 → 选优）的代价是放弃了 GPU/CPU 的联合非凸区域：若某个低频 GPU 配高频 CPU 的组合更优，而该 GPU 频率在 Step 1 就因能耗超预算被淘汰，则不会被重新考虑。作者用 U 形曲线论证这种组合不会更优，但该论证只在固定内存频率下成立。

### 5. 原型与运行时

在 Android 上以 2K 行 Python 代码作为 llama.cpp（tag b2202）的扩展实现（§6.2）。运行时按推理框架发出的 phase 起止通知，为每个请求套用预计算的频率组合。论文强调这是用户态原型，并明确把「进入 OS 原生支持」列为未来方向（§8）。

## 关键证据

平台同 §3；模型为 4-bit 量化（TinyLlama 1.1B、StableLM-Zephyr 3B、Llama-2 7B，评测中还含 DeepSeek-R1-Distill-Qwen，简写 DS-Qwen）；负载是从 ShareGPT 随机采样的 200 条请求（prefill ≤512、decode ≤384，平均 prompt 236.1、平均 decode 139.0 token）；基线是默认 governor 组合（Gov），且 CORE 的能耗预算/延迟目标直接取自 Gov 的实测值。

- **单设置频率搜索效果**（图 10a，G1）：在同等 energy-per-token 下，跨模型平均 TPOT 降 41.0%、TTFT 降 24.8%。示例：DS-Qwen 在 460.5 mJ（Gov 459.0 mJ）下 TPOT 从 346.8 ms 降到 229.6 ms（降 33.8%），对应 GPU 701 MHz（Gov 448.5 MHz）与 CPU 1582 MHz（Gov 1134.5 MHz）。
- **G2 单设置**（图 10b）：在 TTFT 不高于 Gov、TPOT 也不高于 Gov 的前提下，prefill 与 decode 的 energy-per-token 平均降 6.9% 与 10.3%。
- **真实 trace（G1）**：TinyLlama 总能耗基本持平（865.5 vs 859.4 mAh），TTFT 降 14.6%（10.8 → 9.2 s）、TPOT 降 27.8%（212.1 → 153.1 ms）、E2E 降 23.2%（31.0 → 23.8 s）；DS-Qwen（1288.3 vs 1225.2 mAh）分别降 17.7%、39.6%、28.8%；StableLM 降 8.5%、38.3%、27.9%。
- **真实 trace（G2）**：TinyLlama 在同等平均 TTFT（10.3 vs 10.8 s）下总能耗降 7.5%（865.5 → 800.6 mAh），且 TPOT 与 E2E 还分别低 17.8% 与 18.3%；DS-Qwen 与 StableLM 的能耗分别降 15.8%（1288.3 → 1084.7 mAh）与 6.3%（2185.6 → 2047.9 mAh）。
- **搜索成本**：G1 每个设置在 Step 1 与 Step 2 平均只需 2.4 与 5.1 次推理（6 个设置合计 14.5 与 30.8 次），相对 2808 种组合减少 374×；全部设置搜索耗时 17.7（TinyLlama）、43.1（StableLM）、78.5（Llama-2）分钟。G2 为 3.6 与 4.8 次/设置，耗时 19.7、48.1、87.7 分钟。
- **边界**：论文明确 CORE 只针对手机处于正常模式（非系统强制低功耗态）的常见工况。G1 与 G2 各需一套配置表，运行时按应用声明的目标查表；同一模型在 Pixel 7（8 GB）与 Pixel 7 Pro（12 GB）上需分别 profile，因为大模型只能跑在后者上（§3）。

## 隐含假设与批判性分析

1. **「对抗性螺旋」的机理绑死在 Mali 的浅队列上。** 整个论证链条依赖 §2.2 那条硬件事实：Mali GPU 只支持 2 个 outstanding entry，所以 CPU 必须在场派发、CPU 降频会直接压低 GPU 利用率。换成硬件队列更深的 GPU，或把推理搬到 NPU/DSP 上（QNN、Ethos 这类路径），CPU 的参与度大幅下降，跨组件耦合就弱得多。论文没有 NPU 实验，也没有跨 SoC 验证（只有 Tensor G2 一代），因此"必须统一协调 CPU/GPU/内存"这个结论的普适性未被检验。
2. **搜索空间里没有热。** 移动端真正的主导变量是热节流与外壳温度，而 CORE 的配置搜索只按 prefill 长度分 5 档 + 一个 decode 长度，输入是延迟/能耗两个维度；论文把"在同样能效的配置里选发热最小的"写在未来工作里（§8），并声明只针对正常模式。也就是说，长时间连续推理导致的降频——恰是移动用户最常见的场景——不在模型内。测温设备还被旁路电池、关闭屏幕，进一步偏离真实使用。
3. **评测基准是基线自己。** G1 的能耗预算与 G2 的延迟目标都直接取自 Gov 的实测值。由于论文同时证明了 Gov 离最优很远（最多差 40.4% 延迟或 16.6% 能耗），这种"以基线为锚"的设定会天然放大相对收益，也无法回答"离能效前沿还有多远"。缺少绝对下界（例如按 §4 的 2808 种组合穷举出的帕累托前沿）作为参照。
4. **频率"钉住"比真实 governor 接口更强。** 实验通过令 `scaling_min_freq = scaling_max_freq` 实现固定频率，这等价于直接锁频；而 CORE 在用户态所做的也是这类设置。真实 governor 是"给定目标后按利用率反馈调整"，存在毫秒到数十毫秒级的调节周期与过冲。论文没有量化每个请求切换频率的建立开销，也没说明在 prefill→decode 边界切换时是否会损失已经获得的收益。
5. **batch=1 单用户假设随部署形态变化而失效。** 全文以 batch size 为 1 为前提（§2.1），这决定了「decode 是访存受限、GPU 利用率低」的画像。一旦端侧引入连续批处理、投机解码或并行多请求（端侧 agent 场景很常见），GPU 利用率区间会整体上移，Quickstep 的失效模式与 CORE 的 U 形曲线都会变；论文的多路径/多请求扩展性未讨论。
6. **能耗收益的口径是 per-token，不是 per-request。** 指标定义为 prefill 的 `P · TTFT / N_p` 与 decode 的 `P · TPOT`（§3）。因为 TTFT/TPOT 同时被压低，per-token 能耗自然好看；但对用户真正重要的是整段会话的总电量，而论文只在 G2 的真实 trace 里报了总能耗（mAh），G1 侧的总能耗是"持平"——即 G1 的卖点严格来说是"同样电量换更低延迟"，这一点在摘要里以"without increasing energy per token"表述，容易被读成能耗下降。

## 关联脉络

- [[Energy-Efficient-Computing]]：本文是"组件级 DVFS 最优 ≠ 系统级最优"的干净案例，跨资源耦合导致次优、以及用离线 profile 替代在线反馈控制，是能效调度里的通用模式。
- [[Linux]]：EAS、Quickstep、interactive 三个 governor 都落在 Linux/Android 内核的 devfreq/cpufreq 子系统里，本文的批评对象是这些内核策略的**目标函数设定**（各管一段的利用率目标），而不是实现质量。
- [[LLM-Serving]]：prefill 与 decode 的能耗-延迟画像截然不同、需要分开调参，与数据中心里 PD 分离的动机同源，只是这里的分裂发生在频率维度而非机器维度。
- 同批次 [[BEAM-MLSys26]] 同样把频率与批处理/chunk 放在一起联合优化（GPU 能耗降 51%），两者可对照：BEAM 在 vLLM 里联合调频与 chunk/微批，CORE 在移动 SoC 上联合三组件频率但不碰批处理。
- 同批次 [[PipelinedSharding-MLSys26]] 面对的是端侧显存受限下的拷贝-计算流水，与 CORE 共享"端侧资源紧、必须按预算调度"的问题设定，但一个调频率、一个调切分与 offload。
