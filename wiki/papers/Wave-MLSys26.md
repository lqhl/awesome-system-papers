---
type: paper
title: Wave：高性能 ML 内核的符号化 Python DSL 与编译器
full_title: "Wave: A Symbolic Python DSL and Compiler for High Performance Machine Learning"
venue: MLSys
year: 2026
source_pdf: "[[68d30a9594728bc39aa24be94b319d21.pdf]]"
source_md: "[[68d30a9594728bc39aa24be94b319d21.md]]"
tags: [kernel-dsl, gpu-kernels, amd-cdna, address-generation, mlir, mma, code-generation]
updated: 2026-11-30
---

# Wave：高性能 ML 内核的符号化 Python DSL 与编译器

> **原题**：Wave: A Symbolic Python DSL and Compiler for High Performance Machine Learning

## 核心问题与洞察

现代 GPU 把算力押在专用矩阵核心上（Nvidia Tensor Core、AMD Matrix Core、TPU 脉动阵列），一旦内核没有命中这些单元而退回通用算术资源，代价是数量级性能差（§1）。问题在于 SIMT 编程模型与硬件执行模型并不对齐：线程被编成 warp（HIP 里叫 wave），由宽的 VALU 按 SIMD 处理；矩阵核心按 subgroup 而不是按单线程访问寄存器与 scratchpad，且共享 VALU 的寄存器与片上存储资源。于是每线程在发起 MMA 前必须自己算出「我这个 lane 该取哪个元素」，源码里塞满随 lane、thread、workgroup 索引变化的脆弱地址算术。

现有 kernel DSL 没有解开这个结。Triton 是 workgroup/block 级抽象，TileLang 与 cuTile 做 tile 级数据分解，它们仍把计算逻辑与 distribution、tiling、swizzling 的硬件地址算术绑在一起，跨硬件代际或跨形状就难以复用（§1）。这种不通用甚至出现在同一代内：AMD CDNA matrix core 同时提供 16x16x16 与 32x32x8 的 bfloat16 乘 f32 累加配置，数据编排约束不同（§2.1）。论文举的量化例子是：extend attention kernel 若不依赖隐式寻址，要多写 15 条语句来算访存索引（§7）。

作者的切入点是**把地址计算整体从源码里移除**，而不是再包一层更高级的循环变换。两条设计原则：隐式寻址（地址由硬件与 target 配置推导）、符号映射（tile 尺寸、映射配置、向量宽度全部保持符号形式，编译后期才代入）。抽象层级选在 **wave/subgroup**，既不像 CUDA/HIP 那样暴露线程级控制，也不像 Triton 停在 block 级。符号化带来的直接收益是同一份源码可生成 prefill（序列长度符号化）与 decode（长度为 1）两种 attention kernel（§2.3）。

为什么是 wave 而不是更粗或更细的粒度：矩阵核心本身要求「一个或数个子组同时访问」，所以数据分布的最小正确单元就是一个 wave；比它细会退化成今天的 lane 级地址算术，比它粗则无法表达子组之间 ping-pong 式的分工（§2.1、§4.2）。

## 核心设计

### 1. 计算与映射约束（§2.2–2.3）

计算写成作用于符号 shape 张量的函数，操作隐式遍历迭代域；最多允许一个剩余维度作为隐式最内层顺序循环，其余维度（含 reduction）必须用 `@iterate` 显式构造，且**不暴露循环归纳变量**——需要时构造一个携带该符号当前值的张量（用于 mask 或过滤）。

映射由约束对象描述，分三级：workgroup 内设备级 → workgroup 内 wave 级 → register 级（由 MMA 布局隐式决定），因此 block 尺寸须非递增。`WorkgroupConstraint(M, BLOCK_M, 0)` 把某维映射到 grid 的 x/y/z；`WaveConstraint(M, BLOCK_M/2)` 再把它切给并发 wave；`TilingConstraint(K, BLOCK_K)` 声明顺序维的循环分块；`HardwareConstraint(threads_per_wave=64, mma_type=...)` 指定 MMA 变体与 subgroup 宽度。没写 wave 约束时，wave 子空间等于 workgroup 子空间。整除无法证明时退化为 masking 或 padding（可调选项），partial tile 可剥离以避免 mask 开销。

### 2. Lowering：index sequence 与来源格（§3.2）

核心数据结构是 **index sequence**：每个符号维度 S 映射到三元组 `(O_S, N_S, D_S)`——基址逻辑索引、每线程元素数（向量宽度）、同一线程内相邻元素的跨步，紧凑表示元素集合 `{O + iD | 0 ≤ i < N}`。索引信息用稀疏乐观数据流分析双向传播，格元素是 `(provenance, index sequence)`，provenance 的序为 `p_mma > p_reduce > p_mem > ?`：MMA 配置从结果与操作数两侧推出分布，reduction 其次，普通访存再次，三者与初始序列做复合。这个序是启发式，动机很直白——没吃到 MMA 引擎或 subgroup 内归约会掉一个数量级。

传播的结果是地址自动成向量。Listing 1/3 的例子里，读 A 的 offset 被展开成 `Wx·BLOCK_M + ⌊Tx/64⌋·(BLOCK_M/2) + (Tx mod 16)` 这类 lane 内偏移，K 方向再加上 `4·((Tx mod 64)/16)`；因为 `mma` 要求每线程提供 4 个元素，`D=4` 从 MMA 反推到 read/write，于是访存自动变成宽度 4 的向量——没有 `mma` 时同样的代码只会每线程读写 1 个元素。

### 3. Expansion：从 SIMW 到 SIMD（§3.3）

按维把 wave 级操作复制成线程级操作，副本数为每 wave 的 tile 尺寸除以每线程向量宽度；第 i 份副本的偏移更新为 `O' = O + i·N·D`。沿 reduction 维展开的 `mma` 副本用累加器首尾相连形成顺序依赖，从而表达归约。展开要求每维的 tile 尺寸、每工作组 wave 数、向量宽度在编译期已知，但 workgroup 数量继续保持符号化——内层循环全展开，外层网格参数化。

### 4. 三类硬件优化（§4）

- **全局读合并**：单个 subgroup 的 mma 只读 4×16×64 = 4096 bit，而 MI300X 有 8 条 1024 bit 通道合计 8192 bit，只用了一半带宽。把相邻且下一条读会超带宽上限的读合并成更宽的向量读；若合并后跨越了不同线程的落点，则先把结果写入 LDS，同步后各线程再从 LDS 取自己那 4 个元素。这条变换只对已经 staged 到 LDS 的 global load 启用，避免抬高 LDS 占用而拉低 occupancy。
- **调度重排**：软件流水（提前 k 个迭代发读）叠加 ping-pong 式子组交替，并支持矩阵乘/attention 专用流水与一般化 modulo scheduling；关键是把工作组数加倍、把 load 与 MMA 分给不同子组，某个子组等数据时 CU 能立刻切到可算的子组。
- **工作组重排**：按条纹或 Morton order 重映射物理 workgroup 索引以改善共享 L2 的局部性，实现上只是把物理索引换成闭式重映射表达式。

## 关键证据

平台为 MI300X、MI325X 与 RX9070XT；baseline 是 PyTorch 2.8.0、Triton 3.4.0、TileLang 0.1.6、TVM 0.19（Ansor 与 MetaSchedule）（§6.1）。

- **Attention（MI300X，BHSD 布局）**：形状取自 Llama-2-13B 1×40×706×706×128、Llama-3.1-8B 1×32×642×642×128、Llama-3.3-70B 1×64×642×642×128、Mistral-7B、SDXL cross-attention 2×20×1024×1024×64。Wave 比 PyTorch eager 快 5–294%（调和平均 101.7%），比 Triton 快 6–152%（调和平均 37.8%）。
- **Attention（BSHD 布局）**：相对 PyTorch 快 20–166%（调和平均 94.3%），相对 Triton 从慢 15% 到快 74%（调和平均 8.2%）。注意：解析稿此处把「BSHD on MI325X」与「BHSD on MI300X」两处表述交错在一起，型号归属不清晰，引用时应回查原 PDF。
- **性能来源是片上复用而非 occupancy**：Llama-2-13B 上 Wave 每工作组用 25 KB LDS 而 Triton 不用 LDS，per-CU occupancy 0.566 对 Triton 0.622，用略低的占用换来更高的端到端吞吐；PyTorch 融合 kernel 的占用指标高达 7.46 waves/active CU，但阶段间 global 读写更多。
- **Matmul**：从 IREE kernel benchmark 抽 573 个（共 626 个）C = A·Bᵀ 形状（Llama 2/3、Mistral-7B、GPT-OSS-20B，剔除 M=1 的 GEMV）再加一个 8192³，全部 fp16。大模型（GPT-OSS-20B、Llama-3.3-70B）上比 Triton 与 PyTorch 快 20–30%；小模型上与 Triton 相当而 PyTorch 反超 10–20%；平均比 TileLang 快 2×，比 TVM 类方案快一个数量级（TVM 常超过 4096 次迭代仍未收敛，也缺 AMD 指令级优化）。
- **屋顶线校验**：8192³ 实测 900 TFLOP/s（FP16 MMA 峰值 940 TFLOP/s）。706×14336×4096 的算术强度约 10–20 FLOPs/Byte，卡在 L1 ridge（约 12）附近、低于 L2 ridge（约 28），实测约 350–400 TFLOP/s；目标机带宽 HBM 42 / L2 76 / L1 119 / LDS 177 TB/s，machine balance 依次 22.4 / 12.4 / 7.9 / 5.3。
- **消融（不重调优）**：关闭全局读合并慢 2.7–4.4×（调和平均 3.0×），关闭调度重排慢 24–35%（调和平均 30%）；Llama-2-13B 上合并把有效读带宽从 248 GB/s 提升到 599 GB/s，吞吐从 40.1 升到 215.6 TFLOP/s，同时 VGPR 244→192、LDS 相关指令 80→24、`s_waitcnt` 46→32。
- **可移植**：同一份算法只改 `threads_per_wave=32` 与 RDNA4 MMA 变体即可跑 RX9070XT，GEMM 比 PyTorch 快 4–47%（调和平均 13.9%）；静态对比显示 Wave IR 有 32 次 WMMA 调用（PyTorch 16 次）、2 个分支（PyTorch 34 个）。
- **评测口径**：每个 kernel 20 次 warmup、100 次测量，取设备侧时间的算术平均；attention 在 AMD 平台上用 BLOCK_M=128、BLOCK_N=128、BLOCK_K2=64 的统一 tile，自动调优本身在单 kernel 上耗时数分钟量级（§6.1、§6.2）。

## 隐含假设与批判性分析

1. **评测平台单一指向 AMD**。三块被测硬件全是 AMD（CDNA3 的 MI300/MI325 与 RDNA4 的 RX9070XT）。论文自己承认在 Nvidia 上「技术可行」，但 Hopper/Blackwell 的 `wgmma` 直接读共享内存，只有访存优化还适用（§7）——也就是说，占市场主体的平台恰恰是这个抽象收益最不确定的地方。
2. **调优协议并不对称，结论需要打折**。Triton 每个形状自动搜 6 组预设；Wave 是每个布局人工试 6 组配置后选一个跨形状统一使用（§6.1）。这既说明 Wave 对配置不如 Triton 敏感，也意味着 Wave 的数据里混入了人工先验，换成"同等自动调优预算"未必还能领先。
3. **消融的最大收益项不是 DSL 抽象带来的**。"关闭全局读合并慢 3.0×"这项对比的是它自己的未优化版本，而读合并 + LDS staging 是任何手写或 Triton 内核都会做的常规优化；真正属于隐式寻址的红利，在报告里体现为 attention 上相对 Triton 的 37.8%（调和平均）差距。
4. **只测内核，没有端到端服务证据**。虽然集成进了 SGLang 并实现了 extend / paged decode / prefill 三种变体（§5.2），但全文没有 TTFT、吞吐或调度层面的结果。attention 与 GEMM 的 kernel 级领先不一定线性传导到 serving，尤其 paged decode 的 KV 布局与 page 粒度未被评估。
5. **抽象覆盖的是块跨步（block-strided）访存**。index sequence 表达的是仿射式的 `(offset, size, stride)` 三元组，稀疏与不规则张量被明确列为未来工作（§9）；同时"最多一个隐式顺序最内层循环"的限制意味着多级 reduction 仍需手写显式循环，用户负担只是从地址算术转移到循环与约束设计。
6. **搜索空间没有被自动消除**。tile 尺寸、每工作组 wave 数、MMA 变体、masking 还是 padding、是否 stage 到 LDS，全部由用户以约束形式给出（§2.3）。Wave 消掉的是地址算术的正确性与可移植性问题，不是调优问题——论文的对照也印证了这点：配置仍需人工试。

## 关联脉络

- [[ML-Compilers-and-Kernels]]：Wave 补上的是 GPU 内核 DSL 光谱里缺失的一档——thread 级（CUDA/HIP）与 block 级（Triton）之间的 wave/subgroup 级抽象，并把"索引推理"从调度里独立出来。
- [[Triton]]：最直接的对照物。Triton 用显式地址计算的 block 抽象，Wave 用约束 + 索引序列推导地址；论文的立场是"声明式而非过程式调度"（§8），性能上在大形状领先、在小形状打平。
- [[LLVM]]：实现上走 torch.fx 抓图 → MLIR（arith/vector/scf 与 amdgpu 方言）→ LLVM JIT 的产业级路径，符号表达式用 Sympy 编码，这也是它能复用成熟后端优化而非自建 codegen 的原因。
- [[HipKittens-MLSys26]]：同批次工作，同样盯住 AMD CDNA 上"峰值内核还得靠手写汇编"的缺口，但路线是把 tile 抽象迁移到 CDNA 并重思算法；Wave 则坚持 Python 内嵌 DSL 与编译器自动推导，两者构成"手工库 vs 编译器"的对照。
- [[ParallelKittens-MLSys26]]：把内核编程的抽象问题推到多 GPU 互连层（用八个原语写重叠通信内核）。与 Wave 合看，可以看出内核抽象的战场正从单卡地址算术扩展到跨卡通信编排。
- [[TritorX-MLSys26]]：另一条替代路线——用 LLM 智能体为新 ASIC 生成算子内核，而不是让人类写 DSL。它绕过了"人写地址算术"的问题，但也放弃了对映射的可控性；Wave 的价值主张正建立在可控性上。
