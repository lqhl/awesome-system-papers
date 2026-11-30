---
type: paper
title: Sereno：把推测解码改造成移动端 LLM 推理的内存带宽让路机制
full_title: "Inference in the Shadows: Taming Memory Bandwidth Contention in Mobile LLM Inference with Sereno"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-xin.pdf]]"
source_md: "[[osdi26-xin.md]]"
tags: [mobile-inference, memory-bandwidth, speculative-decoding, qos, npu]
updated: 2026-11-30
---

# Sereno：把推测解码改造成移动端 LLM 推理的内存带宽让路机制

> **原题**：Inference in the Shadows: Taming Memory Bandwidth Contention in Mobile LLM Inference with Sereno

## 核心问题与洞察

手机上常驻的端侧 LLM（通知摘要、智能回复、实时翻译、屏幕搜索、mobile agent）不是连续服务，而是**由通知/消息触发的零星后台突发**，却在毫秒尺度上与前台渲染重叠（§1）。作者在 OnePlus 13（Snapdragon 8 Elite）上用 PowerServe 跑 Llama-3.1-8B（W4A16），与 25 个流行 App 逐个共跑（每次约 30 s 连续滑动、1024 prefill + 256 decode token），得到一组**严重不对称**的结论（§3.1，图 2）：

- **前台 QoS 崩塌**：聚合 jank rate 上升 **153%**，平均每 App 归一化 jank 达 **3.13×**，Discord 接近原生的 **18×**；系统峰值性能（Geekbench 6 CPU / 3DMark GPU）下降 **37.2%–49.6%**——"千美元旗舰掉到三四年前、乃至 400 美元机型的档位"。
- **后台几乎无痛**：同一时间 LLM prefill 吞吐只降 **1.01%**，decode 只降 **1.64%**。

这是典型的**优先级反转**：延迟关键的前台被牺牲，去喂 best-effort 的后台任务。

**物理归因（§3.2，图 3）**：Simpleperf + Snapdragon Profiler 排除法——IPC、CPU/GPU Util 贴近 1.0（非算力饱和），核心频率无异常下降（非热降频），L2/LLC/TLB miss rate 基本不变（非缓存争用）；唯一剧变的是内存子系统：**Memory Stall Cycles 升 3.8×、LLC Miss Latency 升 3.5×、GPU memory stall 升 3.1×**。瓶颈锁定为移动 SoC 统一内存架构（UMA）上的 DRAM 带宽争用。

**架构层根因（§3.3，表 1）**：阅读 Snapdragon 8 Elite、Dimensity 9400、Exynos 2400 三家的内核与 device tree 源码可知，这不是 bug 而是**遗留实时设计**的副作用：NPU 走专用片上通道（`nsp_noc` → `SLAVE_EBI1`）绕开共享多媒体 fabric 拥塞，并获 **priority 0 + urgency forwarding（urg_fwd=1）** 的最高仲裁等级，与延迟关键的显示通路同级；治理机制则全面缺位——CPU 侧有 ARM MPAM 带宽分区、memlat stall 记账、thermal cooling map 降频，**NPU 三者皆无**；唯一可能介入的共享带宽 DVFS 治理器迟滞窗口约 **64 ms**，而 120 Hz 渲染要求 **< 8.3 ms** 帧延迟。设计初衷合理（4K60 录像时 ISP/NPU 必须 **< 16 ms** 处理完每帧），问题在于硬件**无法区分 NPU 指令的语义意图**——后台 LLM 与前台相机拿到同等待遇。

**核心洞察（§4.2）**：硬件改不了（厂商会持续维护该偏置，QNN 等 SDK 又把图编译成不透明静态可执行体、只暴露聚合指标），只能在软件层做"协作式让路"。**推测解码的结构天然匹配**：draft 细粒度且访存密集，verify 重量级且计算密集；draft 每一步天然把推理切成小窗口，且 **draft 中间结果可丢弃**——让路只损失试探性工作，已提交解码状态与目标模型验证不受影响。这与"把目标模型切层"有本质区别：切层的最小可运行单元对 8B 模型仍有 **5–8 ms**，是控制周期上界（按 Nyquist 采样 $\Delta t_{ctrl} \le T_{comp}/2 \approx 1.125$ ms，其中 SurfaceFlinger 合成突发 $T_{comp} \approx 2.25$ ms）的 **4 倍以上**；放宽静态图约束的动态图方案代价则是 prefill/decode 吞吐降 **90% / 50% 以上**（§4.1）。

## 核心设计

Sereno 是一个 **sub-millisecond 的 Sense–Decide–Act 闭环**（图 4），全在用户态实现、不改厂商内核、兼容黑盒静态图 NPU（§5）。

### 1. Elastic Speculative Decoding（§5.1）

- **可抢占的 draft 执行**：用 QNN 把 draft 模型**按单个 Transformer 层**编译成 subgraph，形成亚毫秒执行单元；在任意 subgraph 边界可立即抢占——丢弃剩余 draft 步、直接转入 verify。关键是保留静态图（不退化为低效动态算子），只把"run-to-completion 黑盒"变成"可在边界让路的任务"。
- **N-gram Filling 补偿**：draft 被抢占后验证批留空位，用本地 n-gram 缓存填补候选、仍由目标模型统一验证，因此**语义无损**。三个增强：① 多源构建（verify 输出高权重、prompt 中、**被拒绝的 draft 序列**低权重）；② 自净化缓存；③ 长度自适应加权（长匹配高权重）。
- **Selective Batching**：预编译多个共享权重、batch 不同的 verify 图。以 B=1 的平均带宽需求归一化为 1.00，则 **B=8/16/32 → 0.82/0.79/0.74，B=64/128 → 0.61/0.38**。大 batch 在"一次目标模型权重遍历"上摊薄更多候选、降低平均带宽需求，但原子验证突发更长、需要更多候选——由此形成带宽档位阶梯。

### 2. 内生争用感知（§5.2）

不做指针追逐式主动探测（开销不可接受且本身争抢带宽）。观察：LLM 解码步本身就是 DMA 序列，天然绕过 host cache，且单步数据量巨大、鲁棒性远高于合成探针，因此直接把 **draft subgraph 执行延迟**当探针。静态图融合使不同 Transformer 块延迟差异显著（Llama-3.2-1B 上达 **37%**），但同一 subgraph 的延迟时间上高度稳定，故做**一次性离线标定**记录无争用基线 $T_{baseline}$；运行时计算归一化争用分数 $CS = (T_{actual}-T_{baseline})/T_{baseline}$，与物理 Memory Stall Cycles per LLC Miss 的 Pearson 相关 **R ≈ 0.86**（125,060 个样本，CPLM ≤ 22 区间，图 11）。作者明确选**反应式**而非预测式：前台行为由用户输入、App 私有渲染路径与 OS 合成时机主导，预测需逐 App 建模且会系统性过度限流。

### 3. 三层原语 + PI 控制器（§5.3）

按让路激进程度排序：① **Draft Preemption**（draft 阶段，瞬时释放总线，因 draft 为 B=1、访存最密集）；② **Selective Batching**（verify 图选择，粗粒度离散调节）；③ **Micro-Sleeps**（verify subgraph 之间，1–2 ms 睡眠使 verify 平均带宽占空比降 **10%–25%**）。

控制器是标准 **PI**（$u(t)=K_p e(t)+K_i\int e$），误差 $e=CS_{measured}-CS_{target}$；**刻意去掉微分项**——移动系统信号含调度抖动与瞬时 DRAM 争用噪声，D 项会放大成震荡。相位感知映射：draft 阶段禁用 micro-sleep 且 **u(t) 极低也立即抢占**（宁可少投机也不阻塞总线）；verify 阶段先映射到 batch 选择、再线性映射到 micro-sleep 时长。另加迟滞滤波（需连续多个违规样本才触发抢占）。

**最小吞吐护栏（Token Bucket）**：桶按瞬时生成速率注入、按基线速率泄漏，三级——① 正常执行；② 桶低于下界（如容量 10%）时抬高 $CS_{target}$ 放宽让路；③ 持续亏空则临时关闭 QoS 干预。作者承认这会重新引入干扰，但属保证服务连续性的妥协。

### 4. 实现与策略（§6）

Qualcomm QNN 2.39 + 开源 PowerServe，新增 **约 6.4k 行** C++（EDL 2.8k、Controller 2.7k、Sensor 0.9k），并提供 Ziegler–Nichols 标定脚本（扫 $K_p$ 求极限增益 $K_u$ 与振荡周期再推 $K_p,K_i$）以适配不同 SoC。两个策略：**Balanced**（$CS_{target}=0.15$，允许 15% 延迟上浮，开 12 tokens/s 护栏）与 **UI-First**（$CS_{target}=0.07$，关护栏，面向竞技游戏）。

## 关键证据

测试床：OnePlus 13（Snapdragon 8 Elite）为主、OnePlus 12（8 Gen 3）验证泛化，CPU/GPU/Hexagon NPU 共享 **24 GB LPDDR5X**；Llama-3.1-8B-Instruct（W4A16），draft 为 Llama-3.2-1B；30 个前台 App（25 流行 + 5 重度游戏）分 Tools/Social/Media/Gaming 四类逐个共跑；GSM8K 的 15 个 prompt、每实验 15 次取均值（§7.1）。

- **端到端（图 5）**：相对 PowerServe，jank 最高降 **92.6%**、吞吐最高升 **67.9%**，平均降 **58.5%** / 升 **26.4%**；相对 llama.cpp-NPU，jank 低 **37.1%**、吞吐高 **82.2%**。全类平均 jank **6.21%**（原生 4.91%）、slow rendering **0.44%**（原生 0.35%）。Social 类：原生 6.18%、PowerServe 22.12%、Sereno **8.14%** 且保持 16.00 tokens/s；MNN 13.55% 但吞吐仅 3.78 tokens/s。
- **对朴素限流策略（图 5 下排）**：Speculative（EAGLE-2 类）吞吐最高 19.84 tokens/s 但 jank 15.38%；Freq-Limit（NPU 频率压到 50%）**既慢又吵**——6.74 tokens/s 配 18.55% jank，对微突发毫无响应；Chunk-Sleep 类似。Sereno 在这组基线之上取得 **2.5×** 吞吐且 slow rendering 更低；相对 vanilla 推测解码 jank 最高降 **72.1%** 而吞吐只退 **6.2%**。
- **系统峰值性能（图 6）**：Gaming 下无控推理把 Geekbench 分数压到原生 **51%**；Balanced 恢复至 **73%** 且仍有 10.56 tokens/s；UI-First 恢复至 **84%**（GPU 分 **92%**，PowerServe 仅 59%）。MNN 的 88% 是靠把推理掐到 **2.25 tokens/s**，Sereno 严格策略同场景仍有 **5.25 tokens/s**。
- **时延与物理瓶颈（图 7–8）**：端到端 10.21 s vs PowerServe 11.25 s（低 **9%**）——prefill 因可抢占变慢（2.09 s vs 0.99 s），decode 被投机加速补偿。CPLM 从原生 2.76 cycles → PowerServe **7.15**（2.6×）→ Sereno **4.17**（降 **42%**），最饥饿的 Gaming 仍比 Chunk-Sleep 的 6.41 低 **14%**。
- **消融（图 12）**：spec 基线 19.7 tokens/s / jank 8.5%（原生 3.0%）→ +Draft Preemption jank 降 **47%** 至 4.5% → +Selective Batching 4.2%（13.3 tok/s）→ +Micro-Sleeps 3.6%（12.9 tok/s）→ +N-gram Filling 回到 **15.6 tokens/s（+20.9%）**。N-gram 增强单独消融（12 draft token 撑到 32 verify）：朴素 0.64% 接受率 / 14.42 tok/s → 多源构建 16.40（+13.7%）→ 加自净化与长度加权 2.59% 接受率、18.06 tok/s，**回收 25.2%** 被抢占损失。
- **零散负载（图 10）**：固定 50 s 周期、扫 20%/40%/60%/80% 占空比，PowerServe jank 1.64%→2.51%，Sereno 稳定在 **0.72%–1.16%**（约减半），有效吞吐 3.38/6.78/8.48/11.32 tokens/s。
- **能耗与开销（图 13，§7.5）**：Sereno 3.52 tokens/J，纯 CPU 方案 1.81、Chunk-Sleep 2.07、吞吐导向 spec 3.78（差约 **7%**）——差距主要来自控制面开销与强制让路而非被拒 draft，且"race-to-sleep" 用高能效工作点做完再让路、回收静态漏电。单核 CPU 利用率 +**4.7%**；内存 +**0.86 GB（+19%）**（主要是 draft 权重），Sereno 自身静态图 **< 70 MB**。
- **泛化（图 14）**：8 Gen 3 上 Tools/Social 的 jank 削减 58.79%/62.34%（Elite 56.82%/59.23%），Gaming 却从 52.03% 掉到 **29.70%**——弱 GPU/CPU 上 jank 更多源于算力饱和，带宽调节触及天花板。

## 隐含假设与批判性分析

1. **推测解码被当作前提，而非可选优化**：机制完全依赖 draft/verify 结构。若厂商为省内存不用 draft（1B draft 带来 +0.86 GB、+19% 内存占用，对 8 GB 机型并不便宜），细粒度让路点就全部消失。作者在 §8 提到 early-exit 也可提供类似窗口、MoE 与 SSM 需要架构特定的状态回滚，但都未实现验证。**把加速技术当成调度原语，本质是把两个正交目标耦合进同一机制**——一旦投机收益在某些任务上不成立（如高熵任务接受率崩塌），QoS 控制也随之失效；实测接受率仅 **18.9%**（吞吐导向基线 30.4%）说明耦合已在起作用。此外 Token Bucket 护栏在桶空时会**自动抬高 $CS_{target}$**，即为不让后台饿死而主动放弃前台保护——Gaming 场景已承认（Balanced 只恢复到 73%），但没有"护栏触发频率 vs 前台 jank"的联合分布。
2. **"无损"的边界比声称的窄**：正确性论证对**输出 token 序列**成立，但 Sereno 改变的是**批大小与 draft 深度**，batched verify 与逐 token 自回归的浮点等价性依赖实现（论文未评估输出精度，§7.5 直接称"by design 无损"），在不同 NPU 后端上并非自动成立。
3. **反应式感知无前瞻，首个突发必丢帧**：拒绝预测式有充分理由（逐 App 建模不现实），代价是**首个争用突发必然造成至少一帧损失**。论文未给出"从争用发生到带宽释放"的端到端延迟分布，只给了 CS 相关性（R=0.86）与 CPLM 均值——控制环的**最坏响应时间**是缺失的关键指标。且 R≈0.86 只在 CPLM ≤ 22 内测过（图 11），重度负载越出该区间时 $CS$ 是否仍单调映射到物理延迟未知，而 PI 控制稳定性完全依赖这一单调性假设。
4. **单一模型族 + 单一 SoC 厂商的外部效度**：模型只用 Llama 系，芯片只用 Snapdragon（架构证据扩到 Dimensity/Exynos 但无实测）。Apple SoC 与统一内存笔记本"很可能类似"却因闭源工具链无法验证，"纯软件可移植"目前只有两家高通芯片的实证。
5. **与作者自述局限的差异**：作者列的局限是平台范围、模型架构范围、1B draft 使开销偏保守。**未提及**的是：① 30 个 App 是逐个共跑的基准套件而非多 App 并发；② 实验排除 DVFS 非控降频、关闭热节流，长时间运行下热与带宽的耦合会改变最优工作点；③ 未对照"直接用 NPU 侧 vendor QoS/BTS 接口"能走多远。

## 关联脉络

- **同批次与相邻工作**：[[Kairox-OSDI26]] 同样做资源受限设备上的双设备调度（PC 上争 PCIe、手机上争 DRAM 带宽；Kairox 迁移计算，Sereno 迁移带宽）、[[Wang-Hybrid-MoE-Serving-OSDI26]] 是云端 CPU–GPU 混合的 SLO 视角、[[StriaTrace-OSDI26]] 提供在线推理的可观测性（与 Sereno 的"内生信号替代硬件计数器"哲学互为镜像）。
- **移动端系统与渲染**：[[SurfaceFlinger]]（其 $T_{comp}\approx2.25$ ms 合成突发决定控制周期上界）、[[Linux]]（memlat / MPAM / thermal cooling map 的治理缺口）。
- **技术谱系与更大图景**：[[Sparse-Attention]]/[[Quantization]] 等端侧压缩与控制面正交、可叠加其上；推测解码族（EAGLE-2/EAGLE-3、Medusa）此前只被当作加速手段，本文把它重新定位为**调度原语**——这是最可迁移的观念。服务端带宽管理依赖硬件强制（RDT/MPAM、BWLOCK 类节流），移动 NPU 既无便携流控也无调度器可见的带宽记账，只能在推理框架内重构执行形态——与 [[eBPF]]、[[Programmable-Data-Plane]] 的"在可控层做细粒度调度"同源。
