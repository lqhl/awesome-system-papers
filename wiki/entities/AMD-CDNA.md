---
type: entity
title: AMD CDNA
kind: hardware
aliases: ["AMD CDNA", "CDNA", "MI300X", "MI325X", "MI355X", "ROCm", "HIP", "MFMA"]
tags: [accelerator, amd, cdna, rocm, hip, mfma, kernel-dsl, gpu-programming, wave-specialization, swizzle]
updated: 2026-11-30
---

# AMD CDNA

**AMD CDNA** 是 AMD 的数据中心 GPU 架构家族（MI300X、MI325X、MI355X 等），软件侧经 HIP/ROCm 暴露给上层。它在 ML 系统里的特殊地位来自一组**与 NVIDIA 不同的硬件约束**：矩阵指令（MFMA）的寄存器类别限制、HBM 可直达共享内存、执行粒度以 wave（64 线程）而非 warp（32 线程）为单位、以及「峰值内核至今仍靠手写汇编」（AITER 是主要对手）。

这些差异把 AMD 上的内核工作逼成两条路线：**显式暴露硬件**（[[HipKittens-MLSys26]] 的寄存器 pinning 与手选 swizzle）与**符号化接管**（[[Wave-MLSys26]] 的地址自动推导）。两者对「编译器该不该替开发者决定调度」给出相反答案，而它们都同意同一件事：**Triton 式的单一抽象在 CDNA 上留了太多性能**——[[HipKittens-MLSys26]] 的 GEMM 相对 Triton 快 **1.3–3.0×**，[[Wave-MLSys26]] 的注意力相对 Triton 快 6–152%（调和平均 37.8%）。

NSDI 2026 的三篇把测量从内核级推到**集群级集合通信与训练**，也是本页第一次出现 CDNA 上的端到端训练数字：[[FAST-NSDI26]] 在 4×8 MI300X 上跑完整 MoE 训练（EP16→32 快 **1.18–4.48×**），[[ForestColl-NSDI26]] 在 2-box MI250 上生成拓扑感知调度（RCCL 平均落后 **2.98×**），[[HeteCCL-NSDI26]] 用 V100 + H20 混布验证合成调度。三篇的共同发现是：**AMD 侧的短板不在 ISA 与内核抽象，而在厂商库的调参覆盖面**。

---

## 一、四条硬约束

| 约束 | 具体表现 | 谁在应对 | 量化锚点 |
|---|---|---|---|
| MFMA 的寄存器类别限制 | HIPCC 不允许 AGPR 作为矩阵指令输入（硬件支持），编译器插入冗余 `v_accvgpr_read` | 显式寄存器 pinning（[[HipKittens-MLSys26]]） | 4-wave MHA 非因果反向从落后 AITER 到**追平** |
| 三档内存的对称性不同 | AMD 支持 HBM 直达共享内存的异步加载，绕过寄存器堆 | 对 **HBM 地址**做 swizzle 而非共享内存地址（[[HipKittens-MLSys26]]） | 注意力前向相对 AITER **1.0–2.1×**、相对 SDPA 1.3–4.5× |
| wave 粒度为 64 线程、SIMD 占用需显式配对 | 同一 SIMD 上两个 wave 需交替角色才能重叠计算与访存 | 8-wave ping-pong / 4-wave interleave（[[HipKittens-MLSys26]]） | 一套 8-wave 调度覆盖所有评测形状 |
| 矩阵核寻址复杂、手写成本高 | 地址 = 逻辑索引 + 线程内偏移 + 跨步的组合，取决于 MMA 形状 | 符号化 DSL 自动推导（[[Wave-MLSys26]]） | 注意力比 PyTorch eager 快 5–294%（调和平均 **101.7%**） |

---

## 二、两条抽象路线

### 1. 显式路线：把编译器管不好的东西交回开发者

[[HipKittens-MLSys26]] 的出发点不是「写一个更好的编译器」，而是一处具体的退化：对同时含矩阵与向量操作的 kernel（注意力反向是典型），HIPCC 会为了把数据从 AGPR 搬到 VGPR 再发矩阵指令而插入冗余搬运。它给出的解是**显式寄存器 pinning**——开发者自己把 tile 绑到具体寄存器，接口与编译器管理的 register tile 完全一致、两种方式并存，由开发者选控制力度。

三档内存的处理各自承认了「一套规则通吃不了」：寄存器层默认用**最小的 MFMA 指令形状**（因为这样调度自由度最大）；共享内存层反过来「识别经常共同出现的布局组合」、只为这些组合提供无 bank conflict 的 swizzle（例子里把 16×32 BF16 tile 的前 8 列与后 8 列自第 8 行起交换，使 `ds_read_b128` 与列主序的 `ds_read_b64_tr_b16` 都无冲突）；全局内存层则因 HBM 直达共享内存而**对 HBM 地址做 swizzle**，这与 ThunderKittens 对共享内存地址做 swizzle 是相反的落点。

重叠模式也按负载形态二分：**8-wave ping-pong** 用于计算访存大致均衡的情形（每线程块 8 个 wave、每 SIMD 驻留 2 个，同一 SIMD 上两个 wave 交替只发 MFMA 或只发访存指令，用条件屏障翻转）；**4-wave interleave** 用于负载不均衡的情形（每 SIMD 只放一个 wave）。

### 2. 符号路线：让编译器从 MMA 形状反推地址

[[Wave-MLSys26]] 站在完全相反的一侧。它的核心数据结构是 **index sequence**：每个符号维度映射到三元组（基址逻辑索引、每线程元素数、同一线程内相邻元素的跨步），紧凑表示元素集合。索引信息用稀疏乐观数据流分析双向传播，格元素的 provenance 序为 `p_mma > p_reduce > p_mem`——即「没吃到 MMA 引擎或 subgroup 内归约会掉一个数量级」这条经验被直接编码成传播优先级。于是 `mma` 要求每线程提供 4 个元素这件事会反推到 read/write，**访存自动变成宽度 4 的向量**，没有 `mma` 时同样的代码只会读写 1 个元素。

映射约束分三级（workgroup 内设备级 → wave 级 → register 级由 MMA 布局隐式决定），因此 block 尺寸须非递增；整除无法证明时退化为 masking 或 padding，partial tile 可剥离以避免 mask 开销。

它的性能来源与直觉相反：Llama-2-13B 上 Wave 每工作组用 25 KB LDS 而 Triton 完全不用 LDS，per-CU occupancy 是 **0.566 对 0.622**——**用略低的占用换来更高的端到端吞吐**，因为收益来自片上复用而不是并发度。

---

## 三、跨厂商移植性的证据缺口

「Kittens 式 tile 抽象能不能跨厂商」这个问题的直接对照是 [[ParallelKittens-MLSys26]]：它来自同一族抽象，但测试床是 **8×H100 + 第四代 NVLink/NVSwitch**，用的是 TMA、`multimem` 网络内归约这类 NVIDIA 专有机制。它给出的机制选择判据本身很有价值——copy engine 效率最高（达理论峰值 **81%**）但要 **≥256 MB** 连续消息才饱和；TMA 只需 **2 KB** 就到 **74%**；寄存器级 `ld/st` 在 128 B 粒度可用却需要约 **76 个 SM** 才能压满带宽，而 TMA 只要 **15 个**——但这些数字全部是 NVLink 语境。

两篇合起来说明的事实是：**抽象层面的可移植性（tile、原语、模板）已经有证据，机制层面的可移植性（哪些传输通道、哪些归约指令）没有**。HipKittens 在同一篇里也承认了反向的差距：M=N=K=8192 的 BF16 GEMM 上，AMD 侧（MI355X）只有在输出 tile 取 256×256 且 **producer 数为 0**（完全不做 wave specialization）时才能达到与 B200 可比的位置，producer 越多越差。

[[Flashlight-MLSys26]] 提供了第三个数据点：它通过 PyTorch 编译器生成 Triton kernel，测试床是 A100/H100，对 `score_mod` 类变体最快 **1.48×** 于 FlexAttention。Triton 后端理论上可跨到 ROCm，但这篇的测量同样不在 CDNA 上——**「Triton 缩小了跨厂商差距」这一常见说法，在这四篇里没有一篇在 AMD 上直接验证过**。

**集合通信层的对应证据（NSDI 2026）**：前面几节讨论的是内核抽象能不能跨厂商，通信层给出的是同一问题的另一半，而这次两侧都有实测。

- **Infinity Fabric 与 scale-out 的比值直接决定机制选择**：MI300X 上 scale-up 448 GB/s 对 scale-out 12.5 GB/s 是 **35:1**（H200 上只有 9:1）。[[FAST-NSDI26]] 的全部设计就建立在这个比值上——用快的那一层把倾斜揉平；于是在强倾斜负载下 AMD 侧的相对收益远大于 NVIDIA 侧（相对 RCCL **1.3–2.6×**，而相对 NCCL 最多 **1.3×**）。
- **厂商库的调参边界被量出来了**：RCCL 的 allgather/reduce-scatter 只有 ring 一种算法，在 MI250 的直连拓扑上平均落后 ForestColl **2.98× / 2.86×**；更关键的是它只对「满 16 卡」的固定拓扑调过参，只启用每箱左半 8 张卡的形态直接崩塌。[[FAST-NSDI26]] 在 MI300X 上看到的是同一现象的另一面：RCCL 把所有流一次性并发发射、不做调度，EP32 时单个接收 GPU 同时接 **24** 条流，出厂 DCQCN 下吞吐直接崩。
- **一个值得记住的反常**：RCCL 在强倾斜下的相对差距（**1.3–2.6×**）比在随机负载下（**1.1–10×**）反而更小——因为倾斜把流量集中成少数大象流、其余是老鼠流，广泛碰撞反而减少。这与“倾斜必然伤性能”的直觉相反，也说明在 AMD 上调通信参数不能照搬均衡负载的经验。

---

## 四、判据与边界

1. **AMD 的基线是汇编，不是厂商库**。[[HipKittens-MLSys26]] 的自评口径始终是 AITER（汇编实现）：GEMM 与 AITER、HipBLASLT 持平，注意力前向 1.0–2.1×，反向 1.8–2.5×，访存受限 kernel（融合 dropout-residual-layernorm 与 RoPE）1.1–2.2×。相对 PyTorch SDPA 的 1.3–4.5× 是另一个分母，不能混用。
2. **「追平手写汇编」是可复现的工程结论，不只是峰值**。用这批 kernel 在 Slim Pajama 上预训练 Llama 1B 与 BERT 110M，训练 **10B token** 后困惑度与 PyTorch、AITER 训练的模型持平——这把「内核能跑得快」推进到「训练不发散」。
3. **Wave 的收益与占用反向关联**。它在 BHSD 布局上对 PyTorch eager 的调和平均提升 101.7%、对 Triton 37.8%；但 BSHD 布局上对 Triton 是从慢 15% 到快 74%（调和平均只有 8.2%）。同一份代码在两种布局上差两个数量级，说明**符号化不是免费的通用解**。
4. **数据口径存在已知瑕疵**。[[Wave-MLSys26]] 的解析稿把「BSHD on MI325X」与「BHSD on MI300X」两处表述交错在一起，型号归属不清晰，引用这些数字时需要回查原 PDF——本页因此只把布局与平台的对应写成「BHSD 在 MI300X、BSHD 跨机型」这一较弱的陈述。
5. **平台代际差会改写结论**。[[HipKittens-MLSys26]] 的 B200 对照显示 AMD 在「不做 wave specialization」时最接近对手，而 wave specialization 正是它自己在 Hopper/Blackwell 语境下的主要收益来源——同一个机制在两边的收益符号相反。
6. **缺少端到端服务数据**。这四篇全部是内核级或编译级测量（GEMM、attention 前向/反向、访存受限 kernel、注意力变体），没有一篇给出在 CDNA 上跑完整推理引擎的吞吐或延迟。[[vLLM]] 与 [[SGLang]] 在 ROCm 上的行为仍是空白。NSDI 2026 部分改写了这条：[[FAST-NSDI26]] 在 4×8 MI300X + Megatron-LM 上给出了 MoE 训练的端到端吞吐，[[ForestColl-NSDI26]] 在 2-box MI250 上给出了集合通信的带宽—尺寸曲线；但**推理引擎**（vLLM / SGLang on ROCm）仍无公开数据，而它恰是 MI300X 的主力负载。
7. **「AMD 慢」这个判断必须指明层次**。内核层 HipKittens 已能追平手写汇编（AITER），通信层 RCCL 在固定拓扑外被打到 **2.98×**——两件事并不矛盾：前者说明 ISA 与 tile 抽象够用，后者说明厂商库的**调参覆盖面**才是短板。因此引用 AMD 数字时必须写清对照物是 AITER、RCCL 还是 NCCL，三者不可互换。

---

## 五、关联

- [[ML-Hardware-Codesign]]：[[HipKittens-MLSys26]] 与 [[Wave-MLSys26]] 是该概念页「抽象对齐」一节的 CDNA 实例。
- [[ML-Compilers-and-Kernels]]：[[Wave-MLSys26]] 是符号化 DSL 路线的代表，[[Flashlight-MLSys26]] 是编译器 pass 路线的代表。
- [[Triton]]：三篇都以 Triton 为对照基线，且都报告了显著领先——这条一致性本身就是 CDNA 抽象缺口的最强证据。
- [[PyTorch]]：[[Flashlight-MLSys26]] 扩展的是 TorchInductor 的归约 IR，[[HipKittens-MLSys26]] 与 [[Wave-MLSys26]] 则绕开它直接对接 HIP。
- [[FlashAttention]]：[[HipKittens-MLSys26]] 的注意力反向追平 AITER、前向声称在其可比设置下与 FlashAttention-3 竞争；[[FlashAttention-4-MLSys26]] 是 NVIDIA 侧同代际的对照（Blackwell 非对称缩放下的流水线重设）。
- [[GPU-Collective-Communication]]：[[ParallelKittens-MLSys26]] 的传输机制选型与网络内归约属跨卡一侧，与片上 NoC 的 [[DirectComputeAccess-MLSys26]] 互补。
- [[MLSys-2026]]：本页证据的出处索引。
- **NSDI 2026 相关论文**：[[FAST-NSDI26]]（MI300X 上 EP16→32 的端到端 MoE 训练）、[[ForestColl-NSDI26]]（MI250 直连拓扑上的树调度合成）、[[HeteCCL-NSDI26]]（V100 与 H20 混布的合成调度）。
