---
type: paper
title: GraCE：用编译支持为 ML 负载解锁 CUDA Graph 的全部收益
full_title: "GraCE: Unlocking CUDA Graphs with Compiler Support for ML Workloads"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-ghosh.pdf]]"
source_md: "[[osdi26-ghosh.md]]"
tags: [cuda-graph, ml-compiler, launch-overhead, pytorch2, parameter-indirection]
updated: 2026-11-30
---

# GraCE：用编译支持为 ML 负载解锁 CUDA Graph 的全部收益

> **原题**：GraCE: Unlocking CUDA Graphs with Compiler Support for ML Workloads

## 核心问题与洞察

GPU 算力增长远快于 CPU 侧发射能力：峰值 FP16 从 A100 的 312 TFLOP/s 涨到 H100 的约 1 PFLOP/s、B200 的约 4 PFLOP/s，而单次 kernel launch 仍需 **5–10 µs**，很多 kernel 本身只跑几微秒（§2.1）。DALLE2（推理、batch 1）的一个计算片段发射 **740+** 个 kernel、GPU 执行仅 **3.4 ms**，端到端却是 **14 ms**——意味着 **75%** 的延迟来自 CPU 发射延迟。TP 并行进一步恶化：切分让每卡 kernel 更短，同时新增集合通信 kernel。这正是「GPU 利用率常年低于 50%」的机理之一。

CUDA Graph（CG）理论上能解决：捕获一次、重放时由 GPU 硬件内部发射。但作者对 **60+** 个 workload 的定性与定量分析（§2.3）发现三类阻碍，而且它们相互叠加：

1. **程序与 CG 的语义约束不匹配**：CG 按**值**记录 kernel 参数。典型反例是 speech transformer 的 `temperature` 标量——它是 numpy 返回值、驻留 CPU DRAM，一旦被捕获就永久固化，重放会拿到**陈旧值**（图 2）；另一种常见模式是把张量放在 CPU 上、每次迭代拷到 GPU，捕获后 CPU 端可能已释放该地址，导致间歇性崩溃。定量后果极其不对称：手工把这类张量搬到 GPU，在**不用** CG 时平均只提升 **6.29%**（最高 18%，XLNET），但配合 CG 后 XLNET 与 ST 分别提速 **3.17×** 与 **2.28×**（图 3）——因为「一个 offending 分配就能让整条长 kernel 链无法被捕获」。
2. **参数拷贝开销进入重放关键路径**：PyTorch2 的做法是给可变参数留静态占位符，每次重放前把真实参数拷进去。在 DALLE2 与 NVIDIA Deep Recommender 上，这项拷贝占端到端执行时间的 **24%** 与 **17%**（§2.3.2）。
3. **CG 有时反而降速，却被盲目部署**：对 63 个 PyTorch 应用的 **116** 个 CG 做统计分析，**25%（29/116）** 的 CG 拖慢性能，最差达 **397%**；20 个多 CG 应用里近一半同时包含「有益的」与「有害的」CG（图 4）。例：DALLE2 中一个 CG 执行 75 µs，而其中 kernel 不走 CG 只需 70 µs。

**核心洞察**：这些问题的本质是「高层程序语义」与「硬件特性约束」之间的鸿沟，而 **编译器而非程序员**才应该负责跨越它——程序结构、约束满足与收益判断都可以自动化（§2.2 末）。

## 核心设计

GraCE 建在 PyTorch2（Torch Dynamo + Torch Inductor）的编译流水线上，全部优化都在**慢路径**（编译 + 图捕获）完成，使**快路径**（重放）受益，且不需要用户改一行代码（§4，图 6）。

### 1. CUDA Graph-aware Code Transformation（CGCT，§4.1）
先诊断再改写：当 Inductor 的 CG 资格判定否决某个 FxGraph 时，GraCE 检查失败原因，并借助 InductorIR 的 debug 元数据**回溯到 Dynamo 生成的字节码**，做针对性 IR 重写：

- **CPU 驻留标量** → 用字节码重写把变量构造在 GPU 上（如补 `device='cuda'`），使周围 kernel 可被捕获（图 7 即 `temperature` 的例子）。
- **CPU→GPU memcpy 阻断捕获** → 顺 debug 元数据找到持有该 CPU 张量的 Python 对象，把拷贝**提升（hoist）**到对象构造函数中，从而移出捕获区间。
- **节点输出是 CPU 张量** → 修改对应 TorchIR 节点的元数据把输出标记为 GPU 张量，再重新 lower 到 InductorIR。

改写后 Dynamo 重新生成 TorchIR、Inductor 重新 lower，整个过程对应用语义透明。

### 2. Parameter Indirection（PI，§4.2，图 5）
既然每次重放输入数据都会变，只要 kernel 能读到**新**张量即可，无需把数据搬进旧地址。PI 于是把每个参数从「指针」改为「指针的指针」：重放前只更新 8 字节指针（而非数千字节数据），kernel 在开头解引用。

- **JIT kernel（Triton）**：在代码生成阶段标记需间接化的参数，挂到 `torch.jit` 装饰器上；一个自定义 **LLVM pass** 从装饰器取出参数表，改写 PTX 签名并在 kernel 开头插入解引用指令，其余代码不变。
- **厂商库 kernel（cuBLAS/CUTLASS）不可改写**：在 CG 开头插入一个 **prelude kernel**（NVRTC 即时编译），它持有指向参数的指针的指针，用 **CUDA 12.4** 新增的 device 侧 API `cudaGraphKernelNodeSetParam` 在重放时把解引用后的值写进对应 kernel 节点的参数缓冲。难点是找出参数在缓冲中的偏移：用 `cuFuncGetParamInfo` 拿到句柄，再与捕获时记录的占位指针做**字节模式匹配**（图 8）。作者实测 prelude 路线在参数较多时超过 **10 µs** 且扩展性差（图 9），因此优先用 JIT 改写、只在厂商 kernel 上退回 prelude。
- 附带好处：PI 不再为输入张量长期保留静态占位符，重放期峰值显存最多降低 **15%**。

### 3. Selective CUDA Graphs（SCG，§4.3）
编译期为每个 CG 候选实测三种形态——① 无 CG、② 有 CG 无 PI、③ 有 CG 有 PI——选最优并缓存。之所以要区分 ②③：PI 把「GPU 内 device-to-device 拷贝」换成「PCIe 上 host-to-device 指针拷贝」，对象很小时 PCIe 传输反而更贵，且两者带宽随硬件不同（这也是 SCG 必须在**目标硬件**上剖析的原因）。

## 关键证据

平台为 H100 NVL（94 GB HBM3）+ 64 核 Xeon 8462Y+ + 512 GB DDR5，PyTorch 2.4 / CUDA 12.8；多卡为 4×H100 80GB NVLink。负载为 TorchBench、HuggingFace、TIMM 中 **25** 个对 CG 敏感的模型，覆盖视觉/NLP/HPC、训练与推理；指标为每次迭代耗时（100 次不同输入取平均）（§5）。基线为 PyTorch2-No-CG 与 PyTorch2-CG。

- **端到端（图 10）**：相对 PyTorch2-CG 几何平均提升 **29%**，最高 **3.36×**（XLNET 推理）——该模型因 FxGraph 中**一个** CPU 张量而使 **413** 个 kernel 全部无法捕获，CGCT 后 **>99%** 的 kernel 走 CG。DALLE2 推理从 PyTorch2-CG 的 1.9× 提升到 **2.72×**。同时 GraCE 在每个应用上都不劣于两个基线的最佳者（PyTorch2-CG 本身在 25 个应用中使 **4 个**降速至少 3%，最差 EOS **−29%**、Deep Recommender 推理 **−15%**）。
- **CGCT 单独贡献**：XLNET-I **3.14×**、MMC **2.31×**、ST **2×**、DALLE2 **43%**、XLNET-T **16%**、VM **11%**；CG 覆盖率 ST 从 **5.14%→74.22%**、VM 从 **58.84%→71.01%**，MMC/XLNET-I 从 0 到 >99%（表 2）。
- **PI 单独贡献**：TKE **+23%**、DR-I **+18%**，另有 12 个应用 >4%。拷贝字节数从 MTCG-T 的 **1 GB**、DGPT2 的 **953 MB**、STCLM 的 **850 MB**、DMLM 的 **548 MB** 分别降到 **312 B、136 B、136 B、136 B**（降幅 >99%），GraCE 下最大剩余拷贝仅 **336 B**（表 3）。但也有反例：DALLE2 完全不受益，因为其单一 CG 内对象太小，PCIe 指针拷贝更贵。
- **SCG 单独贡献**：在 **123** 个候选 CG 中只启用 **97** 个；VM 暴露 21 个候选仅启用 4 个，端到端 **+6%**；EOS 的唯一 CG 被禁用从而消除 **−29%** 回归。
- **多卡 TP（图 12，4×H100 NVLink）**：TP 度越高收益越大（kernel 更短、发射延迟占比更高），XLNET 在 TP-4 上相对 PyTorch2-No-CG 达 **3.48×**、跨 TP 设置平均 **2.41×**；相对 PyTorch2-CG 最高 **3.56×**、平均 **75%**。作者指出 XLNET（batch 128）在 4 卡 TP 下新增 **48** 个集合通信 kernel、其中 **250+** 个 kernel 运行时间降 **50–75%**，但若有几处变量留在 CPU DRAM，会让 **450+** 个 kernel 失去捕获资格。
- **弱硬件（A6000）**：PyTorch2-CG 在 EOS 上最多降速 **32%**，而 GraCE 从不降速，相对 PyTorch2-No-CG 最高 **3.25×**、相对 PyTorch2-CG 平均 **1.18×**（对应 PyTorch2-CG 自身平均仅 1.06×）。
- **编译开销（图 13）**：编译时间平均 **2.21×**、最差 **3.2×**（BSCG，因 SCG 剖析大量候选模块），绝对时间最高 **506 s**（TEFD，原 220 s）；编译期峰值显存 **+12%**，但重放期峰值显存最多 **−15%**。作者强调这些都是一次性成本。

## 隐含假设与批判性分析

1. **收益天花板就是 CPU 发射延迟，而且随 GPU 变快而放大、随 GPU 变慢而消失**：GraCE 的绝对上限是「被消除的 launch + 参数拷贝 + 调度开销」。H100 上平均 29%，A6000 上只剩 18%（相对 PyTorch2-CG 的 6%），作者自己也承认「GPU 越慢 CG 的收益空间越小」。这意味着在成本敏感的推理部署（常用旧卡/中端卡）里，GraCE 的实际价值会被显著压缩。
2. **PI 把 D2D 拷贝换成 PCIe H2D 拷贝，这个交易在硬件演进下会失效**：PI 成立的前提是「8 字节指针走 PCIe 比数千字节走 HBM 便宜」。作者已观察到小对象下反例（DALLE2），并用 SCG 兜住。但当 PCIe 被 NVLink-C2C / Grace-Hopper 式紧耦合取代、或参数总量少而 kernel 极多时，H2D 指针拷贝的相对成本会变化；论文只在 H100 NVL 与 A6000 上验证，没有覆盖 C2C 互连形态，SCG 的**每硬件重新剖析**要求也因此成为部署负担（需在每种目标机型上重跑一次耗时可达数百秒的编译）。
3. **评测完全绕开了当下最热的两类负载**：25 个 workload 全部来自 TorchBench/HuggingFace/TIMM，**没有** vLLM/SGLang/[[TensorRT-LLM]] 这类 LLM 服务栈。作者在 §4.4 解释「vLLM 目前只部分兼容 `torch.compile`，社区正在推进」——这恰恰说明 GraCE 最想服务的动态、迭代式 LLM 推理（变长 KV、continuous batching、按请求变化 shape）正是 CG 最难覆盖的场景，而这部分完全没有数据。相比之下 [[MPK-OSDI26]] 直接在 LLM 服务上对比 SGLang/vLLM，两者的可比较性受限。
4. **CGCT 的「把 Tensor 搬到 GPU」是一个有副作用的语义变换**：把 CPU 张量/标量迁到 GPU 会**永久增加 GPU 显存占用**，对依赖 CPU offload 才能放下的大模型（ZeRO-Offload、weight offloading）可能直接 OOM；论文以「吞吐收益」为唯一目标，没有讨论显存受限情形的回退策略。同时，把标量变 GPU 张量后，若该值又被用于 Python 侧控制流（`if temperature > ...`），会引入新的 device 同步点，论文未讨论此类交互。
5. **SCG 的「静态决策」假设了运行期行为与编译期剖析一致**：它只对编译时所测的那一种配置（batch size、shape、输入分布）判断收益并缓存决定。推理服务里 batch 与序列长度是动态的，而 PyTorch2 的 CG 本身也是按图实例化，一旦形状变化就要重新捕获——论文没有给出「形状变化频率」对 SCG 决策有效性的敏感性分析。
6. **正确性验证以功能测试为主**：PI 用字节模式匹配定位参数偏移（`cuFuncGetParamInfo` + 占位指针匹配），这是一个脆弱启发式——若同一 kernel 的参数缓冲中恰好出现与占位指针相同的字节序列（例如重复的等值指针），匹配可能指错偏移，从而在重放时静默写坏参数。论文没有讨论这种别名风险，也没有对 PTX 改写做形式化或差分验证。
7. **「无需程序员干预」的边界被低估**：CGCT 依赖 Dynamo 字节码重写与 Inductor 的 debug 元数据映射（TorchIR↔InductorIR↔Python 对象），这条链与 PyTorch2 内部实现强耦合；作者自己说「不绑定 PyTorch2、只需编译器产出稳定的 kernel-launch DAG」，但对 JAX/XLA 的实现留作展望（§4.4），迁移成本并未量化。

## 关联脉络

- **CUDA Graph 的既有用法**：Grape 是同域最接近的工作，通过谓词重写、元数据压缩与别名预测优化 CG，但需要大量手改 kernel 与 CUDA driver（GPT beam search 超过 400 行改动）且别名预测器与 PyTorch2 不兼容，因此无法量化对比；serverless 推理中「预捕获图 + 物化/恢复」的工作（参见 [[ServerlessLLM]]、[[Snapshot-Restore]]）关注图的**持久性**，与 GraCE 的「更广、更高效地部署」互补。
- **编译基础设施**：Torch Dynamo/Torch Inductor、Triton、[[LLVM]]（自定义 pass 改写 PTX）、NVRTC 是 GraCE 的四个改造点；与 [[VTC-OSDI26]] 同类——都是在既有编译器流水线里加一个语义感知的 pass，但 VTC 优化数据搬运、GraCE 优化发射与重放开销；与 [[MPK-OSDI26]] 构成对立路线：MPK 用单个持久 mega-kernel **取代** kernel 边界（因而也取代 CUDA Graph），GraCE 则**修好** CUDA Graph 这一既有硬件特性。两者都在同一年给出「消除 launch 开销」的答案，值得并列阅读。
- **服务与分布式语境**：TP 下 kernel 变短、launch 占比升高是 GraCE 最强动机，这与 [[Model-Parallelism]]、[[NCCL]] 生态直接相关；对服务系统而言，CPU 侧调度（[[Disaggregated-Serving]]、[[Chunked-Prefill]]）与 CG 静态性的冲突是共同难题。
- **与调度/重叠类工作的分工**：[[Syncopate-OSDI26]] 在 kernel 内部做算通重叠、[[Tessera-OSDI26]] 在流水级做重叠，GraCE 解决的是「它们辛苦优化出的短 kernel，不要被 CPU 发射延迟吃掉」这一前置问题。
