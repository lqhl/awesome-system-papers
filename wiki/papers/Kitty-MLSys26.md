---
type: paper
title: Kitty：动态通道级精度提升的 2-bit KV 缓存量化
full_title: "Kitty: Accurate and Efficient 2-bit KV Cache Quantization with Dynamic Channel-wise Precision Boost"
venue: MLSys
year: 2026
source_pdf: "[[e369853df766fa44e1ed0ff613f563bd.pdf]]"
source_md: "[[e369853df766fa44e1ed0ff613f563bd.md]]"
tags: [kv-cache, quantization, mixed-precision, triton, long-context, inference-engine]
updated: 2026-11-30
---

# Kitty：动态通道级精度提升的 2-bit KV 缓存量化

> **原题**：Kitty: Accurate and Efficient 2-bit KV Cache Quantization with Dynamic Channel-wise Precision Boost

## 核心问题与洞察

KV 缓存随上下文长度与 batch 线性增长，成为长上下文推理的显存主瓶颈：LLaMA3-70B 服务 32 个 128K 序列需要超过 1.2 TB KV 存储，几乎是模型权重的十倍；而 B200 只有 192 GB 显存、单价超过 USD 30,000（§1）。量化是保留全部上下文信息（不像 token 剪枝那样丢内容）的压缩手段，但低比特很难：作者用 KIVI 做对照，Qwen3-8B 与 LLaMA3-8B 上 KV 从 16 bit 压到 4 bit 几乎不掉点，压到 2 bit 时平均准确率分别掉 15.23 与 10.15（表 1）。这解释了为什么工业界停在 4 bit。

作者把问题拆成两步。第一步做**设计空间扫描**（§3.1），得到两个可量化的结论：把开头 32 个 token（attention sink）保留全精度，可以让 KIVI-K2V2* 相对 KIVI-K2V2 平均回升 8.28（Qwen3-8B）与 5.33（LLaMA3-8B）；而在 2-bit 前提下，**抬高 Key 而非 Value 的精度**收益大得多——KIVI-K4V2* 全面优于 KIVI-K2V4* 并接近 FP16。第二步顺着"Key 更重要"继续追问：既然整份 Key 抬到 4 bit 太贵，只抬一小部分 Key 通道能不能拿到同样的精度？

支撑这个方向的观测有两个（图 2，Qwen3-8B 第 10 层）。其一是**通道间幅度极不均匀**，少数通道的 Key 幅值持续偏高；其二是**通道级量化敏感度差异巨大**：逐次把单个通道量化到 INT2 并测注意力分数的 MSE，少数通道一量化就引入大误差，多数通道则几乎无害。这两个观测把"2-bit 会掉多少点"从整份缓存的属性，变成由少数通道决定的属性——于是问题被重定义为"**给哪些通道 4 bit**"，而不是"整体降到几位"。这与 KVQuant 的离群值稀疏保留、KIVI/BitDecoding 的保留最近 token、MiniKV 的层间位宽分配都是正交的切法。

## 核心设计

### 1. 算法：动态通道级精度提升（§3.2–3.3）

按通道重要性选 top-κ 通道抬到 INT4。重要性用**一次遍历可算的启发式**近似：通道 i 在所有 token 上的平均幅值。两条直觉支撑它——幅值大的通道更容易被量化误差击中，且对注意力分数影响更大。为什么不直接算敏感度：那需要为每个通道算注意力分数并与 FP16 基线比 MSE，运行时不可承受。论文明确承认只试了这一种启发式和一个随机基线，更强的方法留作未来工作。

Kitty 在 KIVI 之上加两件事：Key 与 Value 都保留 32 个 Sink token 全精度；Key 通道按 12.5%（Kitty）或 25%（Kitty-Pro）的比例抬到 INT4，其余压到 INT2。Value 走 KIVI 式的 per-token 量化并配滑窗，最近 128 个 token 以 FP16 保留在 Local buffer。默认配置 S=32（sink）、R=128（local 窗口）、G=128（量化组），Key 以 G 个 token 为一组构成一页。

### 2. 布局：混合精度页拆成两个 2-bit 张量（§4.1）

真正的系统难点是：同一页里既有 2-bit 通道又有 4-bit 通道，直接按混合精度存会让页加载出现散读与非统一反量化。Kitty 的解法是**把每个混合精度 Key 页拆成两个统一 2-bit 的矩阵**（图 3a）：

- 稠密张量 `Tensor_2bits` 形状 `(D, G)`，装全部通道的低 2 bit（含被提升通道的低 2 bit）；
- 稀疏张量 `Tensor_High 2bits` 形状 `(D_boost, G)`，只紧凑存被提升通道的高 2 bit；
- 索引张量 `Boost_IDX uint8` 形状 `(D,)`，把逻辑通道号映射到物理偏移，未提升的通道填哨兵值 `D_boost + 1`。

这样两种精度都变成 2-bit 元素的读写，页加载的合并访问与反量化路径得以统一。Value 缓存同样按页切分，另有 Sink、Q-Buffer、Local 三类 FP16 缓冲区常驻 GPU。

### 3. 反量化内核：位运算拼回 FP16（§4.2）

Triton 伪代码（Algorithm 1）的思路是：先载入形状 `(D, T)` 的 uint8 张量（每个字节编码四个连续 2-bit 值，因此同一字节在被逻辑上复用四次，片上内存有刻意的冗余）；用移位与掩码 `(x >> shift) & 0x3` 取出低 2 bit；再按 boost mask **条件地**从次要张量取高 2 bit，`Boost_IDX` 提供从稠密索引到紧凑子空间的直接地址映射；最后 `X = X_low | (X_high << 2)`，乘 per-channel scale、加 zero-point，在片上还原出完整 FP16 页。关键在于没有按通道分支的散读，掩码是数据驱动的而非硬编码。

### 4. 执行流水：三段式（§4.3）

KV 缓存在 Kitty 里分散在 FP16 缓冲（Sink、Q-Buffer、Local）与量化页（HBM）两类介质，必须显式协调：

1. **插入**：新 KV 先写全精度缓冲。Sink 未满就进 Sink；否则 Key 进 Q-Buffer（由第 3 步保证未满）；Value 先进 Local，Local 满则把最老的 token 挤进 Q-Buffer，从而保证一个固定长度的局部窗口。
2. **注意力**：两个自定义 Triton kernel（qk、sv）加一个 PyTorch softmax 组成——qk 载入 query 与量化 Key 算 logits，softmax 出全精度分数，sv 与量化 Value 相乘。三 kernel 的融合被明确留作未来工作。
3. **量化打包**：Q-Buffer 满时启动，把其中所有 KV 量化并打包成一页。因为每步最多插入一个向量，这次打包最频繁也只是每 G 个解码步一次，开销被自然摊薄。

## 关键证据

精度评测在 HuggingFace Transformers 上做仿真，系统评测用自建推理引擎；框架为 lm-evaluation-harness，CoT prompt（GSM8K 8-shot、MATH 4-shot、GPQA 5-shot），采样温度 0.6、top-p 0.95、top-k 20，每实验重复 3 到 10 次并报告平均与最大偏差。模型覆盖 Qwen3（8B/14B/32B）与 LLaMA 3（8B/70B），8B 规模在 A100、更大模型在 H100（§5.1）。

- **精度恢复**（表 3，最大生成长度 4096）：Kitty 相对 KIVI-K2V2* 在 Qwen3-8B 上平均高 5.17；Kitty-Pro 把提升比例从 12.5% 提到 25% 后在 Qwen3-14B 与 LLaMA3.3-70B-Instruct 上达到与 FP16 持平甚至略高。被测任务为 GSM8K、MATH-Algebra、HumanEval、GPQA-Diamond，另加 AIME24/25。
- **长生成下差距更明显**（表 4，最大生成长度 32768）：AIME24/25 上 2-bit 的伤害被放大，KIVI-K2V2 平均掉约 13 分，KIVI-K2V2* 仍落后 6–8 分，Kitty 把差距收窄到 3–4 分。
- **提升比例消融**（图 4，Qwen3-8B）：GSM8K 与 MATH-Algebra 上准确率随 boost 比例近乎单调上升，25% 时基本回到 FP16 水平；随机选择通道也能涨，但明显不如按幅值启发式选择。
- **系统效率**（图 5，Qwen3-8B，单卡 A100 80 GB，prompt 约 100 token、生成到 8192 token）：在同一显存预算下 Kitty-Pro 支持 8× 的 batch size，吞吐达 FP16 baseline 的 2.1–4.1×。baseline 包括 HF Dynamic FP16、HF Static FP16 与 HF KIVI INT4（KIVI 的再实现）。因为 prompt 很短，这个数字基本只反映 decode 阶段的收益。

## 隐含假设与批判性分析

1. **"近 8×"是位宽比的算术推论，不是实测的端到端内存比**。16 bit 降到约 2.1 bit 对应约 7.6×，摘要里的"nearly 8×"与"8× larger batch"都沿着这条线索；真正测出来的收益是 2.1–4.1× 吞吐，因为算力、softmax、FP16 缓冲以及反量化开销都不随位宽缩减。两者混在一起引用容易高估收益。
2. **页内元数据与 FP16 缓冲区被排除在 8× 之外**。每个量化组要存 scale 与 zero-point，被提升通道还要各自一套（两种精度分别反量化），另有 `Boost_IDX`、32 个 Sink token、128 token 的 FP16 Local 窗口、容量为 G 的 Q-Buffer。长上下文下这些是常数项，但在短上下文或小 batch 场景占比会显著上升，论文没有给出实际 bits-per-element。
3. **提升比例与"哪些通道"都是全局静态决定**。12.5% / 25% 对所有层、所有模型一视同仁；而通道敏感度的证据只来自 Qwen3-8B 第 10 层（图 2），跨层差异被"类似模式也出现在其他层"一句带过。而已有工作（KVQuant、MiniKV、KVTuner）恰恰主张层间位宽应当差异化，Kitty 放弃了这个维度却未做对比。
4. **敏感性代理量很粗，且只验证了一种**。"平均幅值"在运行时对流经的 token 求均值，意味着每个量化组内被提升的通道集合会随数据漂移，`Boost_IDX` 与高 2-bit 张量每页都要重写。论文自己承认只试了一种启发式和一个基线；随机选择的曲线虽然更差，但差距幅度没有被量化成数字。
5. **精度与系统是两套实现，端到端未被联合验证**。精度来自 HF 上的仿真框架，吞吐来自自建引擎的 Triton kernel。反量化 kernel 的位运算与仿真中的数值路径是否完全等价，论文没有做逐层或逐 token 的一致性对照；因此"仿真里 99% 精度"与"引擎里 2.1–4.1× 吞吐"是两个分开的证据。
6. **系统评测的负载形状偏窄**。prompt 约 100 token、生成 8192 token，是纯 decode 主导的极端形状；prefill 阶段的打包、页分配与 Sink/Q-Buffer 迁移代价基本未被测量。硬件只有单卡 A100 与单模型 Qwen3-8B，32B/70B 只测了精度。作者也承认 Triton 是概念验证、换 CUDA 还能更快——这既是乐观预期，也说明当前数字是下界而非上限。
7. **反量化路径的指令开销没有被拆开计量**。qk kernel 要对每页做位解包、条件读高 2-bit、再乘 scale 加 zero-point，理论上比直接读 FP16 多出可观的整数指令；论文给出的只有端到端吞吐，没有 kernel 级的时间分解，因此无法判断在 batch 更小或序列更短时这部分开销是否会盖过访存节省。

## 关联脉络

- [[KV-Cache]]：把 KV 压缩的粒度从"token / 层 / 页"推进到"通道"，并给出一个可复用的判据——压 Key 比压 Value 敏感得多，抬 Key 的精度收益最大。
- [[Quantization]]：属于后训练、运行时动态量化这一支；与 KVQuant 的离群值稀疏保留、QuaRot 的旋转去离群、KIVI 的 per-channel Key + per-token Value 构成同一问题的不同切法，Kitty 的差异点在"混合精度但统一存储格式"。
- [[Triton]]：整个系统是 Triton 写的概念验证（qk、sv、量化打包三个 kernel），论文明确把 CUDA 化与 kernel 融合列为后续优化，这本身提示 Triton 在低位宽位运算上的表达力足够但性能仍有余量。
- [[FlashAttention]]：精度评测环境用 FlashAttention 2.7.4.post1 作 FP16 参考，说明其 baseline 是标准注意力实现而非另一个量化方案。
- [[FlexiCache-MLSys26]]：同批次工作，方向互补——Kitty 让每个页变小，FlexiCache 把不常用的页搬到主机。但两者叠加有真实摩擦：FlexiCache 依赖常驻 GPU 的 per-channel min–max 元数据，Kitty 依赖每页的 scale/zero-point 与 boost 索引，元数据本身也需要分层放置策略。
- [[ContextPilot-MLSys26]]：同批次工作，从"少算"而不是"少存"入手，靠前缀复用来跳过重复 prefill；与 Kitty 的压缩路线不冲突，一个降 token 数、一个降每 token 的比特数。
- [[Hippocampus-MLSys26]]：同批次工作，把智能体记忆的检索成本压到二进制签名上；它与 Kitty 共享"用低比特表示换系统效率"的思路，但对象是检索索引而非 KV 缓存。
- [[IntAttention-MLSys26]]：同批次工作，同样认为"低比特不是简单降位宽"，但它的解法是在注意力计算链上做全整数化与查表近似（提速 3.7 倍、省 61% 能耗），而不是给部分通道保精度；两者可以叠加，也可以在反量化路径上直接冲突。
- [[MixLLM-MLSys26]]：同批次工作，把"并非所有权重同等重要"用在输出特征位宽分配上（困惑度增量降到 0.2 内），与 Kitty 的通道级精度提升是同一思想在不同张量上的投影，可对照其粒度选择与选择准则。
