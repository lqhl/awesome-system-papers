---
type: concept
title: 端侧推理 (On-Device Inference)
aliases: ["On-Device Inference", "Edge Inference", "TinyML", "Mobile LLM", "MCU Deployment", "VRAM-Constrained Inference"]
tags: [on-device, edge-inference, tinyml, mcu, quantization, integer-arithmetic, dvfs, sparse-activation, vram-offload, framework-runtime]
updated: 2026-11-30
---

# 端侧推理 (On-Device Inference)

**端侧推理**的约束不是「模型大一点慢一点」，而是四条**硬边界同时收紧**：存储以 KB 或 GB 计且不可扩、可用算力没有数据中心那样的超配、能源来自电池因而热与功耗预算直接决定用户体验、而软件栈往往是 Android/嵌入式而非 PyTorch/CUDA。

这四条边界导致一个与云端完全不同的判据结构：云端优化的是**吞吐/美元**，端侧优化的是**首 token 时间、每 token 时间、每次迭代的能耗、以及烧进 flash 的字节数**。[[ExecuTorch-MLSys26]] 把「可部署体积」压到 13–26 KiB 的运行时，[[HyperTinyPW-MLSys26]] 把权重压到 225 kB 的生成式表示，[[CORE-MLSys26]] 则说明**同一个模型在同一台手机上，只改调频策略就能让 TPOT 降 27.8%**——后者是本页最容易被忽视的一层：端侧的最后一个数量级往往不在算法里，而在频率、内存控制器与调度器之间的互相拖累里。

---

## 一、问题轴

| 问题 | 量化锚点 | 谁在回答 |
|---|---|---|
| 部署要脱离 PyTorch 生态、为每个后端重写模型 | 反序列化快 **5.3×**、初始化快 **37.4×**；MCU 上运行时仅 **13–26 KiB** | 两级 IR + delegate + 静态内存规划（[[ExecuTorch-MLSys26]]） |
| 端侧显存装不下高精度 LLM/VLM | TTFT 平均 **2×**（最高 6.7×）、TPS 平均 **3.7×**（最高 30×） | 亚层切分 + CPU offload + 流水化拷贝-计算（[[PipelinedSharding-MLSys26]]） |
| 量化后 softmax 的整数-浮点往返成为瓶颈 | 相对 FP16 **2.1–3.7×**，能耗只需基线的 **39.18%** | 整数裁剪 + LUT 指数 + 整数归一化（[[IntAttention-MLSys26]]） |
| MCU 的 KB 级存储被 1×1 逐点卷积权重占满 | **225.46 kB** 匹敌 **1422.00 kB**（6.31×、少 84.15% 字节），macro-F1 保留 **95.4%** | 共享生成器按层合成权重（[[HyperTinyPW-MLSys26]]） |
| 多级调频器各自决策，互相拖慢 | TPOT 降 **27.8%**、E2E 降 **23.2%**，总能耗基本持平 | 两阶段离线搜索 GPU→CPU 频率（[[CORE-MLSys26]]） |
| 卫星图像全量下传造成数小时延迟 | 高优先级影像 P90 从 **51 分钟降到 21 分钟**，内存降 **55.7%**、精度掉不到 0.5% | 共享主干 + 解耦的头 + 地面站查询调度（[[EarthSight-MLSys26]]） |
| 「无损稀疏」难以适配新模型 | **70%** 稀疏下精度损失小于 **5%** | 归因误差的可证界 + 期望修正项（[[Attribution-Sparse-Activation-MLSys26]]） |

---

## 二、机制谱系

四条预算需要分开管，因为它们的度量单位不同、优化手段互不替代：**执行栈预算**（代码与运行时字节）、**存储层级预算**（VRAM / sysRAM / flash）、**算术预算**（每 token 的整数或稀疏运算量）、**能源预算**（频率与功率）。

### 1. 执行栈：把「框架依赖」整条移除

[[ExecuTorch-MLSys26]] 的路径是两级 IR 的逐级收紧。`torch.export` 的 Export IR 给四条强保证（形状可靠性、图规范化、张量元数据、程序元数据——后者把设备侧事件映射回源码）；再往下的 **Edge Dialect** 是完全函数化（无变异、无别名）、限制在不足 300 个 Core ATen 算子内、显式 dtype 与内存格式特化。只有最后一阶段为支持 KV cache 回写而**在非常特定的场景下**放宽变异/别名限制，且只允许非计算性的状态更新。

两处细节决定了端侧的实际可用性：delegate 声明自己能加速哪些算子，partitioner 只把**全部算子都受支持**的子图路由过去，backend 因此不会收到执行不了的子图；`.pte` 的 segments 是页对齐的独立内存块，小的 program data 常驻、大的 delegate blob 可在初始化后释放以压低峰值内存，页对齐还支持直接 mmap 免拷贝。内存在序列化**之前**静态规划（分析每个张量的尺寸与生命周期装入固定 arena，可变状态张量给无限生命周期），这是它能报出「int8 量化加算子融合把 arena 从 101.2 KiB 降到 3.8 KiB、总 RAM 约 11 KiB」的前提。

### 2. 存储层级：把「显存」变成可调度的资源

[[PipelinedSharding-MLSys26]] 把问题写成三层介质之间的调度：VRAM 的 pinnable 区、sysRAM、PCIe。install 阶段跑一次约 **15 分钟**的 kernel 基准（覆盖 matmul、GQA、MHA、MoE routing 与 element-wise，并在**并发 PCIe 流量下**测量以捕获内存控制器争用），产物约 170 KB；planning 按 sub-layer 切图、按 `attention > KV cache > FFN > outputs` 的优先级把尽量多的 shard 钉在 VRAM。

剩下三种方案各有适用区间：GPU-only（全留 sysRAM，拷到 scratch 双缓冲，高 token 数时用计算掩盖拷贝）、Static（按优先级永久划分，跨 PCIe 只传中间输出，适合长上下文与大 KV）、Dynamic（更多 shard 超额占用双缓冲上 GPU，权重流式与前一 CPU shard 重叠——作者明确指出 CPU 计算与 PCIe 共享内存控制器，两者互相拖慢但总吞吐更高）。token tier 查表把 `J = {1, 4, 16, ..., 16K}` 每档预生成三套方案，推理时取 `⌈batchwideNewTokens / tierSize⌉ × estimatedSchedTime` 最小的档位，并顺带充当 chunked prefill 的 chunk size。

[[HyperTinyPW-MLSys26]] 处理更极端的一段：MCU 的 flash 只有几百 KB，而 1×1 逐点卷积权重占了绝大部分。它的做法是给每层一个极小 code `z_l`、用共享生成器 `g_φ` 映射成隐向量、再由每层 head 投影成完整矩阵（`H_l` 还能分解成每层 adapter `A_l` 与共享 `B`）。生成是 **layer-constant**：合成结果被缓存后由标准整数 kernel 复用，`g_φ` 永不进入每次推理。一个刻意保留的例外是 PW1 不合成、仍存 INT8——早期特征混合对波形形态敏感，需要一个稳定锚点，否则量化误差在最早处被放大。它的方法论价值在于**敢于对账**：总 flash 明确包含生成器、heads、每层 codes、保留的 PW1 与 backbone 五部分，把「可训练参数量」换成了「真正会烧进 flash 的字节」。

### 3. 算术：让关键路径上没有浮点，或没有冗余神经元

[[IntAttention-MLSys26]] 的观察是量化之后瓶颈**换位**了：GEMM 之外（softmax 加量化和反量化）占时 58%–65%。它的做法是三步全部驻留整数域——先把 logits 的行内 max 减法写成 `m − A`（符号反过来使指数参数非负、落在 `[0, c]` 内，正好对齐 `exp(−x)` 的查表形式），再用离线选定的固定 `(c, b)` 做整数裁剪与 LUT gather，最后用加宽整数累加器做定点缩放产出 8-bit 概率。与 EXAQ 的差别被点得很清楚：EXAQ 用每张量的动态裁剪规则配 `b ∈ {2, 3}` 的超低分辨率表，需要全局规约与控制开销；IndexSoftmax 只需一次 gather。资源账也算得漂亮——同样 32 字节预算下，INT3 只能编码 8 个指数值，UINT8 的 32 项 LUT 能存 32 个，分辨率高 4 倍。

[[Attribution-Sparse-Activation-MLSys26]] 走的是另一条路：不量化而**去激活**。技术核心是一条可证的界——把模型拆成 L1 与 L2，裁掉 L1 神经元后的误差上界能化为只依赖 L1 的量 `|x_i| · sqrt(Σ_k (∂F/∂x_k)²)`（Lemma 5.1 + 5.2 → Theorem 5.3，两端可达故紧），于是「需要重算 `g(X')`」被消掉。把它当成 `[0, 上界]` 上的分布取期望得到修正项 `½ · |x_i| · sqrt(...)`，因子 ½ 来自实测可用的截断正态近似。部署上沿用离线打标 + 轻量 MLP 预测器的两段式；关键工程决策是 **mask 必须打在权重上**——只把神经元输出置零不省任何东西（零值仍占内存、仍参与稠密运算），必须把相连的权重列清零并绕开只支持稠密的 `torch.nn.Linear`。

### 4. 能源与调度：频率、功率与网络一起算

[[CORE-MLSys26]] 的起点是「默认 CPU governor 系统性偏低」与「两个 governor 会互相拖低频率」，因此搜索必须是**分层且钉住**的：先固定 CPU/内存搜 GPU 频率（因为 GPU 是主要影响因子，搜索量相对 2808 种组合缩减 **374×**），再在至多两个 GPU 候选上搜 CPU 频率，内存 governor 保持默认。它还有一个可直接复用的洞察——**目标频率组合与输入内容无关、主要由 prefill 长度决定**，于是把 prefill 分成 5 个区间各取代表长度，只需 6 个设置。

[[EarthSight-MLSys26]] 把能源预算接到调度判定上：星上运行时按 DNF 公式逐项评估 filter，置信度低于固定下阈值 `β` 直接判为中间优先级，高于动态上阈值 `α` 则取已满足项中的最高优先级，`α` 随「当前功率/目标功率（最大电量的 70%）」与「被判低优先级的比例 vs 目标拒绝率」调整——功率紧或带宽紧时放松选择性。它的模型侧决策同样值得记：按域聚类而不是把所有任务塞进一个主干（海上与沙漠场景内特征高度相似、跨组几乎无交互），并把计算图显式切成主干与头，使「跳过某个任务」成为零成本的图操作。

---

## 三、判据与边界

**判据一：端侧的定义跨度极大，跨论文比较前必须先对齐「端」在哪**。[[HyperTinyPW-MLSys26]] 的目标是几百 KB flash 的 MCU，[[ExecuTorch-MLSys26]] 的 MCU 侧实测平台是 520 KiB SRAM 的 Raspberry Pi Pico 2；而 [[PipelinedSharding-MLSys26]] 的「端侧」是三台 Windows 台式机、最大 2 GB 预算的 VRAM 场景；[[Attribution-Sparse-Activation-MLSys26]] 则在单张 H100 上以 batch size 1 模拟端侧单流。**四篇用的是同一个词，指的却是四个差三个数量级的硬件层**。这一族最缺的是统一的预算刻度（例如「每瓦多少 token」外加「多少可用字节」）。

**判据二：报告的加速比必须绑定它压掉了哪一项**。[[IntAttention-MLSys26]] 的 3.7× 与 2.0× 分别对应 RK3588S2 的上界与 quant-only 的上界，两个平台的区间宽度不同（Apple M2 更窄），作者归因于微内核效率与访存流量而非算法本身的固定收益。[[Attribution-Sparse-Activation-MLSys26]] 的端到端收益**从 AR = 60% 才开始**为正——AR=30% 时延迟降 35%、显存降 43%，但 BLEU 从 33.9 掉到 26.8；稀疏化只有在收益超过 CSR/COO 索引开销之后才成立。

**判据三：没有一个方案在所有预算下都最优**。[[PipelinedSharding-MLSys26]] 的 105 个配置上规划器选中了真正最优的方案（105/105），三套方案各自被选中过：Static **76 次（72%）**、Dynamic 19 次（18%）、GPU-only 10 次（10%）；单方案延迟预测中位误差约 **10%** 但不影响排序。[[HyperTinyPW-MLSys26]] 的预算曲线同样非单调：≤64 kB 时紧凑 CNN 占优，200–250 kB 出现「中预算肘部」，越过之后每字节收益递减。

**已知失效与边界**：
- [[ExecuTorch-MLSys26]] 的 MCU 数字依赖选择性构建——FP32 配置的代码从 1322 KiB 压到 253 KiB（5.2×）、int8 从 1248 KiB 压到 203 KiB（6.2×），如果不剪枝，这个运行时并不小。
- [[CORE-MLSys26]] 主动放弃 GPU/CPU 的联合非凸区域：若某个低频 GPU 配高频 CPU 更优、而该 GPU 频率在第一步就因能耗超预算被淘汰，就永远不会被重新考虑；作者的 U 形曲线论证**只在固定内存频率下成立**。
- [[HyperTinyPW-MLSys26]] 的 MIT-BIH 结果是临时的（macro-F1 0.565、AUC 0.962），且只在单导联 ECG 上验证。
- [[EarthSight-MLSys26]] 的收益随场景反转：高计算负载场景收益最大，自然灾害场景因事件稀疏、小模型就够用，基线本来就能处理大部分帧，收益转为省电。
- [[Attribution-Sparse-Activation-MLSys26]] 的层间差异很大：裁 80% MLP 神经元掉点仍小于 5%，而 attention 层裁 60% 就明显掉点。

**显式冲突：「无损」有三种互不兼容的含义**。[[HyperTinyPW-MLSys26]] 的无损是统计上的（macro-F1 差落在 bootstrap 95% CI 内、绝对差 ≤0.5 点）；[[ExecuTorch-MLSys26]] 的无损是**语义等价**（delegate 在 lowering 时可以偏离约束但必须保证计算等价）；[[Attribution-Sparse-Activation-MLSys26]] 的无损则是概率近似的（把误差当分布取期望，且实测 AR 从 100% 降到 80–90% 时部分模型精度反而略升——保留归因符号、裁掉冗余神经元的负分相当于去噪）。同一个词在这里分别是置信区间、等价性证明与经验现象。

---

## 四、关联

- [[Quantization]]：[[IntAttention-MLSys26]] 是 W8A8 之上把 softmax 也整数化的结构性延伸，[[Attribution-Sparse-Activation-MLSys26]] 则用稀疏替代低比特——两者对「每 token 运算量」的削减路径不同。
- [[PyTorch]]：[[ExecuTorch-MLSys26]] 是 PyTorch 官方端侧栈，其两级 IR 与 delegate 划分直接决定哪个后端有生存空间。
- [[Memory-Tiering]] 与 [[GPU-Memory-Management]]：[[PipelinedSharding-MLSys26]] 的 VRAM/sysRAM/PCIe 三层与 [[HyperTinyPW-MLSys26]] 的 flash/生成器分层是同一介质语义在极端预算下的两端。
- [[Energy-Efficient-Computing]]：[[CORE-MLSys26]] 的 DVFS 与 [[EarthSight-MLSys26]] 的功率感知阈值都属于「把能耗当一阶约束」。
- [[Sparse-Attention]]：[[Attribution-Sparse-Activation-MLSys26]] 的 head 级裁剪与稀疏注意力在「省哪些乘加」上同构，但它按归因分数而非位置模式选择。
- [[Compute-IO-Overlap]]：[[PipelinedSharding-MLSys26]] 的双缓冲与权重流式重叠是 PCIe 带宽受限下的重叠问题，与 [[ParallelKittens-MLSys26]] 的 NVLink 侧同构。
- [[LLM-Serving]]：端侧是 serving 的最窄一段——batch 1、无 SLO 违约空间、能耗进分母。
- [[MLSys-2026]]：本页证据的出处索引。
