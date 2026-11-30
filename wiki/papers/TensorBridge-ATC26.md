---
type: paper
title: TensorBridge：面向 LLM 服务的微缩放 FP4 权重至 FP8 Tensor Core 桥接执行
full_title: "TensorBridge: Bridging Microscaled FP4 Weights to FP8 Tensor Cores for LLM Serving"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857032.pdf]]"
source_md: "[[3828523.3857032.md]]"
tags: [llm-serving, quantization, nvfp4, fp8, gpu-kernel]
updated: 2026-11-29
---

# TensorBridge：面向 LLM 服务的微缩放 FP4 权重至 FP8 Tensor Core 桥接执行

> **原题**：TensorBridge: Bridging Microscaled FP4 Weights to FP8 Tensor Cores for LLM Serving

## 核心问题与洞察

在 LLM 推理服务中，线性投影与 FFN 层的 GEMM 占 Decode 阶段耗时 70% 以上（§2.1，图 1）。在量化部署谱系中，W4A8 因兼顾 4-bit 权重访存带宽优势与 8-bit Tensor Core 算力（H100/H200 上 FP8/INT8 达 1979 TOPS，为 FP16 989 TOPS 的两倍，图 2b）成为理想工作点。NVIDIA 推出的 **NVFP4** 格式（4-bit E2M1 负载 + 每 16 权重共享 1 字节 E4M3 块缩放因子 `group-16` + 张量级 FP32 全局缩放因子，均摊约 4.5 bits/权重）凭借细粒度浮点缩放显著优于粗粒度整数 W4，已进入 Hugging Face、TensorRT-LLM 与 vLLM 等生态并由 Blackwell/Rubin 原生支持（§1，§2.2）。

然而，生产环境中广泛部署的 **Hopper 架构 GPU（H100/H200）** 存在显著的**存储—执行鸿沟（storage-execution gap）**（§1，§3.1）：Hopper 的 `WGMMA` 指令仅支持 FP8 级操作数，无法直接消费存储的 NVFP4 checkpoint。现有替代路径均存在明显折衷：
1. **保留 NVFP4 并回退至 A16（NVFP4A16 Marlin）**：维持存储紧凑性，但错失 Hopper 2 倍吞吐的 FP8 Tensor Core 路径。
2. **离线转换为 FP8**：恢复 FP8 WGMMA 路径，但权重流量与显存占用翻倍（4.5-bit 权重较 8-bit FP8 小约 44%），挤压可用于 KV Cache 的 HBM 空间并分裂模型制品。
3. **重量化为整数 W4A8（QServe、LiquidGEMM）**：依赖粗粒度整数仿射缩放，损失 NVFP4 的精度优势且需维护硬件特定副本；若改用基于查找表（LUT）的 CUTLASS 混合精度反量化，在 `group-16` 粒度下每个 8 项 FP8 查找表带来额外 $(8 \times 8)/16 = 4\text{ bits/权重}$，总流量退化为 $4+4=8\text{ bits}$，与直接存 FP8 无异（§3.1）。

**核心洞察**（§3.3）：反量化 NVFP4 权重的本质是两个浮点编码（E2M1 负载与 E4M3 缩放因子）相乘。Hopper CUDA Core 缺乏 FP8 乘法器，常规路径需先转 BF16 相乘再舍入回 FP8，开销高昂；但每个 CUDA Core 线程均拥有 32-bit 整数加法器，可在单指令内并行处理 4 个字节通道。利用**浮点乘法近似（FPMA）**——即对正规数满足 $\log_2(1+M) \approx M$，从而将浮点乘法转化为带偏置修正的编码域整数加法 $R = X + Y - B$——将 E2M1 无符号幅值左移 2 位即可精确对齐 E4M3 的低指数位与高尾数位，通过字节级整数移位与加法直接在寄存器内构造出 FP8 兼容的 WGMMA 操作数，从而彻底免除 BF16 中间展开与共享内存回写。

## 核心设计

TensorBridge 在保持已发布 NVFP4 checkpoint 磁盘格式不变的前提下，仅在加载时执行一次无损/近似可控的轻量化重编码（仍保持 4.5 bits/权重，不写回新制品），并通过五个环环相扣的机制实现高效 Hopper NVFP4A8 执行（§4.1）：

### 1. 编码域 FPMA 反量化桥接与边界修复（§4.2，图 5–7，算法 1）
- **防溢出缩放预折叠（Scale Prefolding，§4.2.1）**：E4M3 最大缩放因子 448 与最大 E2M1 幅值 6.0 的乘积达 2688，直接编码相加会溢出至符号位或相邻字节通道。TensorBridge 令寄存器内计算缩小的乘积 $s_{\text{FP8}} \cdot q_w / 6$，并将因子 6 精确补偿至张量级 FP32 全局缩放因子（$s'_{\text{FP32}} = 6 s_{\text{FP32}}$）。在编码域，将除 6 偏移（$\text{0x4C} - \text{0x38} = \text{0x14}$）与 FPMA 恒等偏置（$\text{0x08}$）合并为离线常数 $\Delta = \text{0x1C}$（公式 4），加载时一次性计算 $\widetilde{s}_{\text{FP8}} = s_{\text{FP8}} - \text{0x1C}$。运行时仅需执行 $\widetilde{s}_{\text{FP8}} + (q_w \ll 2)$。对于极少数低于安全下界 $\text{0x1C}$ 的缩放组（表 1 显示所有测试模型均低于 1%，如 Llama-3.3-70B 为 0.82%、Nemotron-3-120B 为 0.115%、Gemma-4-31B 为 0%），加载时将其置为结构化零。Qwen3-14B 全 280 层预处理仅耗时 0.50 s（对比加载与 H2D 拷贝 2.06 s）。
- **正规数域误差界（§4.2.2，图 6）**：穷举所有 $16 \times 256 = 4096$ 种组合，到达 FPMA 路径的 1,584 对正规输入中，1,092 对结果精确匹配，其余 484 对仅相差 1 ULP；由于预处理引入因子 6，负载 $\pm 1.5, \pm 3.0, \pm 6.0$ 均无误差，$\pm 1.0, \pm 2.0, \pm 4.0$ 至多偏离 1 E4M3 ULP。
- **次正规数转换（SNC）与零标记掩码（§4.2.3，图 7）**：E2M1 的 `0`（000）与次正规数 `0.5`（001）不满足 FPMA 正规数假设。TensorBridge 在加载期通过 **SNC** 将 `0.5` 重编码为 `000`（恰比 `1.0` 的 `010` 低一个指数步，使 FPMA 自动产生一半值），并将释放的 `001` 编码赋予真零作为零标记（丢弃符号位）。运行时利用 `prmt` 指令**在解包前直接作用于原始 32-bit 紧缩字**生成 `0xff`/`0x00` 非零掩码，最后通过按位与清除真零通道，避免逐元素分支且将掩码生成开销减半。对 `±0.5`，198 对有效组合中 72 对精确、118 对差 1 ULP、仅 8 对在最小缩放码 `0x1C`–`0x1F` 下相差 2–4 ULP（绝对误差上限 $2^{-7}$）。

### 2. 面向 WGMMA 的操作数映射与分块（§4.3，图 8）
Hopper FP8 `WGMMA`（`m64nNk32`）要求 $B$ 操作数必须来自共享内存（SMEM），仅 $A$ 操作数可来自寄存器。为此，TensorBridge 在 CTA 索引层面将逻辑乘法 $Y = X W^T$ 重写为转置等价形式 $Y^T = W X^T$，从而将寄存器内构造的 FP8 权重片段绑定至 $A$ 操作数，将激活 $X^T$ 置于 SMEM 的 $B$ 操作数。该映射同时使变长 Token/Batch 维度落入硬件可灵活配置的 WGMMA $n$ 维度（即负载调节旋钮 $B_M$），而固定 $B_N = 128$（两个 Consumer Warp Group 各负责 64 行）与 $B_K = 128$（4 个 `m64nNk32` 子迭代）。

### 3. 双层级重叠流水线（§4.4，图 9）
- **Level 1（Producer-Consumer Warp Specialization）**：每个 CTA 配置 1 个 Producer Warp Group（通过 TMA 预取激活、紧缩权重与缩放因子至多阶段 SMEM 缓冲）和 2 个 Consumer Warp Group，并联合自动调优 Tile 形状与流水线阶段数。
- **Level 2（Issue-First Consumer 调度）**：为避免 Consumer 内“SMEM→寄存器加载（S2R）→ FPMA 转换 → WGMMA 发射”串行阻塞，TensorBridge 跨 $K$ 切片交错调度：当切片 $k$ 的 `WGMMA` 异步执行时，并行执行切片 $k+1$ 的 FPMA 转换与切片 $k+2$ 的 S2R 加载（最多 3 组 `WGMMA` 同时在途），将转换开销完全隐藏在 Tensor Core 执行窗口内，并避免引入专门写入 SMEM 的独立反量化 Warp Group。

### 4. Dual-MMA 预交织权重布局（§4.5）
受 LiquidGEMM 启发，在加载期执行单遍离线重排，将紧缩 E2M1 半字节按 WGMMA $A$ 操作数及 FPMA 字节通道顺序预先交织，并将连续两个 `k=32` 子迭代的线程片段连续存放，使单次 128-bit S2R 读取即可同时喂给两次 WGMMA 发射，将 S2R 指令数减半并消除主循环内的地址计算与半字节洗牌（nibble shuffle）。

### 5. 负载感知调度后端与 vLLM 集成（§4.6–§4.7，图 10）
针对 LLM 服务中 Prefill 与 Decode 形态差异，运行时轻量预测器基于输出 Tile 数 $mn_{\text{tiles}}$ 与有效 SM 槽位数 $S$（H100 上 $S=132$）计算波次填充率 $f = mn_{\text{tiles}} / (w S)$（公式 7）：当无尾波（$t=0$）或 $f \ge 0.85$ 时采用**数据并行（Data-Parallel）**调度避免跨 CTA 归约；当 $f \le 0.75$ 时切换至 **Stream-K** 沿 $K$ 维切分尾波 Tile 以填满空闲 SM；介于两者之间时则评估归约足迹 $E_{\text{red}} = t \max(r-1, 0) B_M B_N \le R_{\text{max}}$ 后择优。最终作为即插即用的 GEMM 后端集成至 vLLM v0.20.2。

## 关键证据

实验在 8×H100 节点（CUDA 12.8、PyTorch 2.11.0、vLLM v0.20.2、TensorRT-LLM v1.0.0）上开展（§5.1）：
- **模型精度保持（§5.2，表 2–4）**：在 Llama2-7B、Llama3-8B、Qwen3-8B、Qwen3-14B 与 Qwen3.6-35B-A3B 上（GPTQ 校准），TensorBridge 的 WikiText2 PPL 与精确 NVFP4A8 的差距在所有模型上不超过 0.07（其中 4 个模型甚至更低），较粗粒度整数 W4A8 改善 0.06–0.24；若关闭 SNC，Qwen3-14B 的 PPL 退化达 0.41。在 5 项零样本任务（ARC-C/E、WinoGrande、HellaSwag、PIQA）上平均准确率为 **71.98%**，仅比 BF16（72.26%）低 0.28 个百分点，比 W4A8（71.39%）高 0.59 个百分点。
- **算子级 GEMM 性能（§5.3，图 11）**：覆盖 Qwen3-8B、Llama3-70B 与 DeepSeek-V3 的 10 种形状 × 4 档 $M \in \{16, 128, 512, 4096\}$（40 组配置），TensorBridge 取得几何平均加速：**1.91×** vs cuBLAS BF16、**1.30×** vs cuBLAS FP8、**1.15×** vs vLLM CUTLASS W4A8、**2.26×** vs QServe W4A8、**1.37×** vs TRT-LLM FP8、**1.45×** vs TRT-LLM W4A8、**1.86×** vs TRT-LLM W4A16，以及 **2.62×** vs NVFP4A16 Marlin。
- **端到端服务性能（§5.4，图 12–13）**：
  - **离线服务**（1024 输入 / 512 输出，FP8 KV Cache，batch 1–256）：四模型几何平均吞吐较 BF16 提升 **1.64×**（Llama-3.3-70B-Instruct 达 2.33×），较 FP8 提升 **1.09×**，较 W4A8 提升 **1.13×**，较 NVFP4A16 Marlin 提升 **1.35×**（高并发下达 1.90×–2.41×）；在 batch 256 处维持最佳 W4A8 的 0.98–0.99×。
  - **在线服务**（ShareGPT 负载）：峰值吞吐达 73.1 / 66.7 / 44.6 / 19.5 req/s，为 BF16 的 1.16×–1.63×、NVFP4A16 Marlin 的 1.82×–2.18×，且在饱和前中低负载区间超越所有基线并拥有最低 p90 TPOT（70B 模型低负载下 20.4 ms，对比 W4A8 为 22.4 ms）。
- **消融与流水线剖析（§5.5，图 14）**：在计算受限的 Prefill 形状 `(4096, 24576, 4096)` 上，完整版实现 78.8% Tensor Core 利用率（ALU 36.8%）；去掉 Issue-First 调度降至 74.4%，再去掉预交织布局则骤降至 61.7%（ALU 升至 44.0%，陷入转换瓶颈）。在延迟受限的 Decode 形状 `(16, 8192, 28672)` 上，Stream-K 将 DRAM 利用率从数据并行的 36.5% 提升至 **58.8%**（vLLM CUTLASS W4A8 为 39.7%）。

## 隐含假设与批判性分析

1. **单次加载期重编码的内存驻留前提**：TensorBridge 虽不更改磁盘上的 NVFP4 checkpoint，但仍需在加载时完成一次性预折叠、SNC 与 Dual-MMA 排列（§4.1，§4.2.1）。在弹性 Serverless 冷启动或极高换入频率的多租户模型卸载场景下，加载后额外的 GPU/CPU 重编码时间（如 10.5 GB 模型 0.50 s）与内存布局转换耦合仍会构成冷启动尾延迟的一部分，且要求同一份内存中不能同时由期望原始字节序的异构内核直接共享读取。
2. **极小缩放因子的结构化截断假设**：为防止 FPMA 字节和溢出，低于 $\text{0x1C}$ 的缩放组被统一置零（§4.2.1）。尽管在当前测试的大模型上比例低于 1% 且影响微乎其微，但对于权重分布极端长尾、极小缩放组集中于敏感层（如 MoE 特定专家或极低位微调残差）的模型，静默截断行为可能带来不可忽略的局部数值偏差。
3. **Hopper ISA 与 H100 拓扑的强绑定耦合**：虽然 FPMA 数学思想与离线 SNC 具有架构无关性，但 $Y^T = W X^T$ 转置映射、面向 `m64nNk32` 的双交织排列、3 级 `WGMMA` 错峰调度及基于 $S=132$ 标定的 Stream-K 阈值均高度特化于 Hopper 架构（§5.6）。迁移至不同 MMA 指令形态（如 Ampere `mma.sync` 或 AMD CDNA MFMA）或不同 SM 数量的 GPU 型号（如 H200、L40S）需重新推导布局并重标定预测器常数 $R_{\text{max}}$。
4. **未展开对 Hopper 之后或跨卡通信重叠的评估**：在 TP=2 等多卡张量并行配置下（§5.4.1），Stream-K 切分与通信同步/持久化内核（Persistent Kernels）的交互未见深入量化；此外在 Batch=256 的极限高并发饱和区，其峰值吞吐仍略逊于纯整数 W4A8（差约 2.6%–6.5%），说明高度计算受限下仍存在少量无法完全掩蔽的指令发射开销。

## 关联脉络

- **核心技术依赖与前驱工作**：[[AxCore]]（提出面向低比特推理的浮点乘法近似 FPMA 思想）、[[LiquidGEMM]]（提供 Dual-MMA 预交织布局与 W4A8 反量化掩蔽思路）、[[MARLIN]]（W4A16/NVFP4A16 基准内核）、[[QServe]]（W4A8KV4 粗粒度整数服务基准）、[[Quant-LLM]]（FP6 细粒度权重反量化与 GPU 协同设计）。
- **底层生态与硬件标准**：[[NVFP4]]（微缩放 E2M1 + group-16 E4M3 量化格式）、[[WGMMA]] / [[Hopper]]（H100/H200 Tensor Core 异步矩阵乘指令与 TMA）、[[Blackwell]]（原生支持 NVFP4 Tensor Core 的下一代架构）、[[FP8]]。
- **系统集成与对比基线**：[[vLLM]]（端到端服务引擎集成与对比基线）、[[TensorRT-LLM]]、[[SGLang]]、[[CUTLASS]]（混合精度 LUT 反量化基线）、[[GPTQ]] / [[llmcompressor]]。
