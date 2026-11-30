---
type: paper
title: HyperTinyPW：TinyML 的生成式权重压缩
full_title: "Once-for-All Channel Mixers (HyperTinyPW): Generative Compression for TinyML"
venue: MLSys
year: 2026
source_pdf: "[[6512bd43d9caa6e02c990b0a82652dca.pdf]]"
source_md: "[[6512bd43d9caa6e02c990b0a82652dca.md]]"
tags: [tinyml, weight-generation, mcu-deployment, model-compression, ecg-classification, energy-efficiency]
updated: 2026-11-30
---

# HyperTinyPW：TinyML 的生成式权重压缩

> **原题**：Once-for-All Channel Mixers (HyperTinyPW): Generative Compression for TinyML

## 核心问题与洞察

MCU 只有几十 KB flash/SRAM 与有限的 DSP 扩展，而可分离 1D CNN 的参数分布极不均衡：depthwise 卷积吃掉大部分 multiply–accumulate，1×1 pointwise（PW）卷积却集中了绝大多数参数。即使做过 INT8 量化，多个 PW 层依然主导 flash，常把总存储推过 64 kB，于是「瓶颈是 PW mixer，而不是 depthwise」成为论文的出发点（Abstract、§1）。

现成路线各有硬伤（§1、§2）：

- 量化、剪枝、低秩/张量分解都仍然为每个 PW 层存一份完整权重，攻击的是层内冗余，捕获不到跨层规律；在 32–64 kB 区间里还剩多个 PW 矩阵放不下。
- HyperNetworks、DFN、CondConv 这类动态权重生成按输入生成 kernel，带来分支、SRAM 峰值与延迟抖动，正是实时 MCU 负载不能接受的。
- 用 NAS 直接删 PW 会破坏 channel reuse、掉精度；NAS 之后残余 PW 仍主导 flash。

关键观察是：PW 权重里存在大量**跨层冗余**，可以由一组共享生成因子解释；而只要把「生成」从每次输入搬到**加载时一次**，生成就不进入实时路径。于是问题被重新定义为：不是「如何压缩每个 PW 矩阵」，而是「如何在不改整数 kernel、不引入 per-example 控制流的前提下，用共享生成器 + 每层极小 code 换掉每层的完整 PW 矩阵」。这个切入点同时满足 MCU 的三条硬约束：无运行时分支、SRAM 增量小、推理算子不变。

## 核心设计

### 1. 层常量合成（§3.2，式 1–3）

每层分配一个极小 code `z_l ∈ R^{dz}`，共享生成器 `g_φ` 把它映射成隐向量 `h_l ∈ R^{dh}`；再由每层轻量 head `H_l` 把隐向量投影成向量化 kernel 并 reshape 成完整 PW 矩阵。为继续压缩，`H_l` 可分解为每层 adapter `A_l` 与共享矩阵 `B`，使大部分容量落在共享的 `B` 上，每层只存 `A_l`。生成是 **layer-constant**：合成结果被缓存，之后由标准整数 kernel 复用，`g_φ` 永不进入每次推理。

### 2. 保留第一层 PW（§3.2 末、§7）

只合成 PW2:L，PW1 保留为存储的 INT8 层。理由写在设计里：早期 mixing 对波形形态（morphology）敏感，需要一个稳定的锚点，否则量化误差在最早的特征混合处被放大。

### 3. 敢于对账的 packed-byte 记账（§3.3，式 4）

每个张量按元素数与位宽算字节，总 flash 明确包含生成器、heads（或 `A_l`/`B` 分解）、每层 codes、保留的 PW1 与 backbone 五部分。`{φ, H_l, z_l}` 量化到 4/6/8 bit，stem、DW、PW1 与分类器保持 INT8。这一节的作用不是理论，而是把「可训练参数量」换成「真正会烧进 flash 的字节」，避免 TinyML 文献里常见的口径漂移。

### 4. 训练目标与稳定性（§3.4，式 5）

AdamW 优化，用 GN(1) 替代 BN 以适应小/变 batch，配 NaN-safe 初始化、梯度裁剪与权重 EMA。复合损失同时包含 CE、focal（类不平衡）、KL 蒸馏 + feature matching、soft-F1（直接对准评估指标）、spectral 正则（约束层平滑）与 L1（压 code/head 体积）。作者的主张是这些项联合把「精度、类不平衡鲁棒性、可部署体积」放进同一个目标，而不是先训再压。

### 5. 存储与复杂度的账（§3.6）

标准 PW 栈要存 `Σ_l C_out^(l)·C_in^(l)` 个 INT8 参数；本文只存生成器、heads（或 `A_l`/`B`）、codes、保留的 PW1 与主干，当 `(dz, dh, r)` 远小于每层 `C_out·C_in` 时 packed bytes 陡降，而推理成本与基线相同。boot/lazy 合成的一次性成本与总 PW 体积成正比，这也是为什么「一次性」这个前缀必须配上实测才有意义。

### 6. 部署调度：boot 与 lazy（§3.5，算法 1）

合成只在每层发生一次。boot 方案在启动时生成全部 PW2:L（启动慢、无首帧停顿），lazy 方案在首次使用时生成该层（启动快、一次性停顿）；两者稳态推理完全一致，因为都在缓存的 INT8 权重上跑。峰值 SRAM 由「最大 PW 张量」与 workspace 的较大者决定；若可写 flash 存在，可把合成结果流回 flash 以压低 SRAM，否则逐层合成并复用 buffer。合成的 PW 张量按 CMSIS-NN/TFLM 的 1×1 conv/GEMV 布局落地，因此部署退化为一次「权重安装」加普通整数推理，无图重写。

## 关键证据

评测覆盖三个单导联 ECG 语料（§5.1）：Apnea-ECG（18 s 窗、100 Hz、按记录 80/10/10 切分）、PTB-XL（21,837 条记录 / 18,885 名病人，降到 100 Hz、lead II、10 s 窗、8/1/1 折叠）、MIT-BIH（AAMI 二分类、47 名受试者）。窗级评测，验证集上用中值滤波 `k=5` 与 19 点阈值网格选 `t*`，主指标 macro-F1，配 1,000 次按记录/病人分组的 bootstrap 95% CI（§5.4、§5.5）。

- 每数据集 21 次运行：`(dz, dh) ∈ {(4,12), (6,16)}`、`{φ,H,z}` 位宽 `{8,6}`、KD 可选（α=0.7、T=2），再加 TinyVAE-Head、CNN3/ResNet1D/TinySeparable/RegularCNN 与 16 维 HRV 特征基线（§5.2、§5.3）。
- 头部数字：225.46 kB 对 1422.00 kB（1.422 MB）的 `regularcnn1d`，压缩 6.31×、少 84.15% 字节，macro-F1 在 Apnea-ECG 上保留 95.4%、在 PTB-XL 上基本持平（§6.4、§6.5、表 13）。
- 每字节效率：PTB-XL 为 0.6291/225.46 对 0.6293/1422.00（约 6.3×），Apnea-ECG 为 0.7172/225.46 对 0.7518/1422.00（约 6.0×）（§6.4）。
- PTB-XL 上与 RegularCNN 的 macro-F1 差落在 bootstrap 95% CI 内（绝对差 ≤0.5 点），作者据此主张部署尺度上的「实际非劣」（§7）。
- 预算曲线：≤64 kB 时紧凑 CNN 占优；200–250 kB 出现「中预算肘部」，越过之后每字节收益递减（§6.3、§6.6、图 3）。
- MIT-BIH 为临时结果：macro-F1 0.565、AUC 0.962，作者把高 AUC 低 F1 归因于 6–10% 阳性率下的阈值脆弱，而非可分性不足（§6.1、§6.6）。
- 证据边界：稳态延迟/能量表（表 11、12）只覆盖 Apnea-ECG 与 PTB-XL，MIT-BIH 没有对应的测量；三份语料又都是单导联、100 Hz、10–18 s 窗，12 导联与多模态都未涉及。
- 延迟与能量来自虚拟 MCU（Arm FVP / Renode / QEMU）上 CMSIS-NN/TFLM kernel 的指令/周期模型，能量经 datasheet 校准的板级电流模型换算为 nJ/inference，作者自己界定为模型间可比的代理，不是具体板卡实测（§4、§5.5）。

## 隐含假设与批判性分析

1. **记账只覆盖 flash 字节，不覆盖「在 MCU 上跑生成器」的代价。** latency/energy 明确是虚拟指令模型加 datasheet 电流模型的代理，论文写「计划在 camera-ready 阶段补 on-device 测量」（§7）。但生成器与 heads 恰好在启动时执行矩阵乘与反量化，这一段 boot 时间、合成期间的峰值 SRAM 与能量全部没有实测点；「一次性」三个字把这一成本叙事性地消解了，而它恰好是本文相对结构化压缩唯一新增的运行开销。
2. **「稳态与基线等价」的等式靠 kernel 不变成立，却回避了权重落地路径。** §3.5 说可把合成 PW 写回 flash 以压 SRAM，但没给三个数据集各自的峰值 SRAM 实测、也没讨论 flash 写回的开销与擦写寿命。若目标板没有可写 flash，则必须逐层合成并复用 buffer，此时峰值 SRAM 就是「最大 PW 张量」，而正文没有把它与基线（同样需要激活 workspace）逐项对比。
3. **结论建立在未跑完的扫描上。** §6.1 直接写 MIT-BIH「marked provisional while the sweep completes」，表 10 又注明 Apnea-ECG 与 PTB-XL 只报「current best (no sweep yet)」。肘部位置与 6.31× 因此来自部分网格；另外 bootstrap CI 衡量的是数据抽样方差（记录/病人分组），不是多随机种子的训练方差。
4. **报告口径存在二次选择偏差。** 阈值 `t*` 已在验证集上按 macro-F1 网格搜索（19 点 + 中值滤波），§6 又写明「we report the better branch unless noted」，即在 RAW 与 EMA 两个 checkpoint 之间挑更优者再报测试集。这多出的一次、未计入 CI 的选择会让测试数字偏乐观，也正是 PTB-XL 上「EMA 有时更好」这类结论难以复核的原因。
5. **因果归因偏弱。** 论文把收益归给「跨层共享生成」（§2、§7），但正文唯一的直接对照是 §3.7 的 VAE-head，而作者自己承认这个基线测的是隐空间压缩而非权重生成，只能算「对比探针」。共享 `B` 与「每层独立 head」在**同等 packed bytes** 下的对照没有量化，而 L1、spectral、focal、soft-F1 与 KD 同时开启，因此「跨层共享」与「额外正则化」的贡献无法分离。
6. **动机与工作点不匹配。** 出发点写的是「几十 KB flash」，但方法只在约 225 kB 形成肘部，且论文自认 ≤64 kB 区间紧凑 CNN 更强。它实际解决的是「256 kB 级 MCU 上逼近 1.4 MB 模型的精度」，而不是摘要里 KB 级预算的原始约束；至于哪些 MCU 型号、flash 容量、有无外部 flash，全文没有列举，而这三个参数直接决定 §3.5 的 boot/lazy 选择是否可行。

## 关联脉络

- [[Quantization]]：本文的 packed-byte 记账把 4/6/8 bit 的生成器/head/code 与 INT8 主干混在一个口径里，属于量化与结构压缩在 MCU 约束下的组合使用，而不是新的数值格式。
- [[Energy-Efficient-Computing]]：其「少存即少搬、少搬即少能耗」的论证目前只停在周期模型（§4），缺 on-device 能耗点，这是该类工作共有的证据缺口，本文也自认如此。
- [[PipelinedSharding-MLSys26|pipelined sharding]]：同属「小内存跑大模型」，但路径相反——那边是运行时按显存预算搬权重，这边是一次性把权重「长」出来再缓存；两者的共同方法论是把一次性/加载成本与稳态成本分开计价。
- 与 HyperNetworks/CondConv 的分界线是**生成时机**（加载时 vs 每输入），这条判据可跨论文复用：凡把生成搬进实时路径的动态权重方案，在 MCU 上先撞 SRAM 峰值与延迟抖动，而不是参数量。
- 值得记住的负结果：≤64 kB 时 TinySeparableCNN、ResNet1D small 与 HRV 特征模型仍占优。压缩省下的字节只有在中预算区间才能换成精度，这条边界比 6.31× 更有信息量。
