---
type: paper
title: ExecuTorch：PyTorch 原生端侧部署框架
full_title: "ExecuTorch: A Unified PyTorch Solution to Run AI Models On-Device"
venue: MLSys
year: 2026
source_pdf: "[[a5bfc9e07964f8dddeb95fc584cd965d.pdf]]"
source_md: "[[a5bfc9e07964f8dddeb95fc584cd965d.md]]"
tags: [edge-deployment, pytorch, runtime, backend-delegation, quantization, ahead-of-time-compilation, mobile]
updated: 2026-11-30
---

# ExecuTorch：PyTorch 原生端侧部署框架

> **原题**：ExecuTorch: A Unified PyTorch Solution to Run AI Models On-Device

## 核心问题与洞察

PyTorch 支撑了 70% 以上的 AI 研究，但把模型送上端侧却要离开这个生态。论文把现有路子的问题归成四类（§1）：ONNX、TensorFlow Lite 这类**换中间表示**的方案会在转换处引入语义缺口（PyTorch 的 QAT 未必忠实映射到 ONNX 的量化语义）；llama.cpp 这类**要求重写**的方案把一个模型架构重实现一遍；SNPE、CoreML 这类**厂商绑定**方案把部署版图割裂成多份并行实现；PyTorch Mobile/TorchScript 则有不可忽视的运行时代价与偏窄的硬件覆盖。代价体现在实验-部署这个环上：转换、单独验证、数值对不上、再回头 debug。

**关键洞察**是提出「实验一致性（experimentation parity）」这条设计原则：导出产物应当**同时**是在设备上运行的二进制和可在 PyTorch 里直接执行的图。于是量化、delegate 切分、性能都可在提交生产之前在 PyTorch 内验证，不需要另开一套验证链路。做到这一点的技术支点有两个：`torch.export` 把模型抓成受约束的静态图（算子集合压到不足 300 个 Core ATen 原语，去掉 Python 依赖但保留调试符号，且与 ONNX 不同、仍可在 PyTorch 里跑），以及 **AOT 图级编译**——量化、子图委派、内存规划都在导出期做完，运行时只负责执行一段指令列表，从而摆脱解释器开销。

覆盖范围被明确写成一个量程：从 0.01 W 的微控制器到 800 W 的机器（图 1）。

## 核心设计

### 1. 两级 IR 与导出栈（§4.1，图 2）

`torch.export` 产出的 Export IR 是带四条强保证的 Torch FX 图：形状可靠性（每个算子的形状规则成立）、图规范化（无 Python 语义、节点限于定义好的算子集）、张量元数据可得（输入/中间值/输出都有形状信息）、程序元数据可得（记录原 `nn.Module` 层级与 Python 调用栈，用于把设备侧事件映射回源码）。

在此之上定义更严格的 **Edge Dialect**：完全函数化（无变异、无别名）、限制在不足 300 个 Core ATen 算子内（压低自定义 kernel 与 delegate 的实现负担）、显式 dtype 与内存格式特化（含描述张量内存布局的 dim order）。Edge Dialect 是自定义图 pass 与 delegate lowering 的输入；在最后阶段，为了支持 KV cache 回写这类需要原地更新的优化，会**在非常特定的场景下放宽**变异/别名限制，且只允许非计算性的状态更新（纯数据拷贝）。delegate 在 lowering 时可以偏离约束，但必须保证计算等价。

### 2. 委托接口与序列化（§4.4、§4.5）

每个 delegate 提供两件东西：AOT 编译器（把兼容的 Edge Dialect 子图降成 backend 专属的 delegate blob）与运行时库（反序列化并在目标处理器上执行）。delegate 声明自己能加速哪些算子，partitioner 只把全部算子都受支持的子图路由过去，因此 backend 不会收到执行不了的子图。

`.pte` 文件的结构直接服务于低开销：program 部分把每个 method 表示成指令列表（`KernelCall` 调算子、`DelegateCall` 跑委派子图，参数是指向共享 EValue 列表的下标），线性执行加 `Jump` 支持控制流；segments 是页对齐的独立内存块，小 program data 常驻，大的 delegate blob 在模型初始化后可释放以压低峰值内存，页对齐还支持直接 mmap 免拷贝。另有 `.ptd` 存具名张量与 delegate 数据，用于跨 PTE 共享权重、端侧训练的 checkpoint、以及程序与数据分离部署。

### 3. 内存规划与量化（§4.2、§4.3）

内存在序列化前静态规划：分析每个张量的尺寸与生命周期，装入固定大小的 arena，可变状态张量给无限生命周期以免被覆盖；默认贪心 best-fit，有可复用的小块就用最小适配，否则线性分配以减少碎片。量化走两条路：PyTorch 2 Export 量化（PTQ 与 QAT，每个 backend 用自己的 Quantizer 类，通过注释 API 指定算子/模式的量化意图）与 Eager 模式量化（直接在 `nn.Module` 上把权重换成量化张量子类）。底层依托 TorchAO，含 SpinQuant 等算法。

### 4. 运行时与内核（§5、§6）

核心运行时是 C++17，**不使用动态内存分配、同步原语与异常**，也不用会自行管理内存的 STL 类型；所有内存由用户通过 `MemoryManager` 提供（这也让张量能放进 SRAM 等特殊区域），`FreeableBuffer` 管生命周期，PAL 允许覆写日志/取时/panic。可选扩展提供类 PyTorch 的 Module API、零拷贝 `TensorPtr`，以及 iOS（Objective-C/Swift）与 Android（Java/Kotlin）原生绑定。

内核分两套 CPU 库：Portable（Core ATen 的参考实现，无外部依赖，始终可用，约 2.3 MiB）与 Optimized（SIMD 内建 + SLEEF/OpenBLAS）。**选择性构建**按模型实际用到的算子裁剪：再叠加 dtype 选择性构建，只保留实际会走的数据类型分支，体积可从 MiB 降到 KiB 量级。运行期注册 API 则绕开了 PyTorch 在静态初始化时解析字符串 DSL 解析算子 schema 的启动开销——改为从导出图直接记录参数序列与类型信息。

### 5. 后端矩阵（§7）

XNNPACK（CPU，静态/动态 int8、per-channel 与 group-wise int4 权重、权重缓存支持 LoRA 换权重）、Vulkan（移动 GPU，76 个 ATen 算子以 GLSL compute shader 实现，一个算子可对应多个 shader 按存储类型/布局/扩展/形状/架构在运行时选，int8 走硬件整数点积累加）、Arm Ethos-U（NPU，降为 TOSA 再由 Vela 编译，对称 int8 与混合精度）、QNN（Hexagon DSP，A8W8 与 A16W4，静态形状最优、有限动态形状，支持 Spill-fill buffer 与可调功率模式）、CoreML（CPU/GPU/ANE，8 位静态与 weight-only 量化，静态/枚举/动态形状，支持有状态模型）。可观测性由两个产物支撑：导出期的 ETRecord（Edge Dialect 图 + 指向 Python 源码的调试元数据）与执行期的 ETDump（算子延迟、内存生命周期、delegate/kernel 事件、可选中间张量），再用 Inspector API 分析。

### 6. LLM 与 MCU 两条极端路径（§9）

LLM 侧：prefill 与 decode 可合并为一张把序列长度标为动态的图；对要求静态形状的后端（如 QNN）则导出两份模型（prefill 按最大上下文补齐、decode 为单 token）。关键优化包括 flash attention（不物化中间注意力张量）、per-channel 量化 KV cache 配量化注意力、以及 local-global 注意力模型（如 Gemma 3）的滑窗注意力——把 cache 位置记在独立数组里生成因果掩码，避免搬移整个 KV cache。QNN 与 CoreML 还支持投机解码。多模态模型在导出时切成文本嵌入、文本解码器、多模态编码器，在 C++ runner 里拼接；cross-attention 模型通过外部 KV cache 接口支持。Hugging Face 文本生成榜单上 80% 以上的模型可通过 Optimum ExecuTorch 导出。

## 关键证据

评测覆盖 LLM（Qwen3 0.6B、Llama 3.2 1B、Phi4 Mini）与视觉模型（MobileNet V3、ResNet50、ViT-B/16、Swin-T），对比 llama.cpp、ONNX Runtime、LiteRT、CoreML，框架版本取 2026 年 3 月 31 日；设备为三星 Galaxy S25 Ultra（Snapdragon 8 Elite，Adreno 830，Hexagon）、Pixel 9 Pro XL（Tensor G4，Mali-G715，Edge TPU）与 iPhone 15 Pro。LLM 统一 256 prompt + 256 生成 token、最大上下文 2048、每次之间冷却 60 秒、跑 3 次取最小/最大值（§11）。

- **运行时开销**（表 1，最小 mul+add 模型，单位 CPU cycle）：相对 TorchScript 版 PyTorch Mobile Interpreter，FlatBuffer 反序列化快 5.3×，初始化快 37.4×。
- **MCU 侧**（§9.3，Raspberry Pi Pico 2：Cortex-M33、520 KiB SRAM、4 MiB Flash、MNIST）：选择性构建把 FP32 Portable 配置的代码从 1322 KiB 压到 253 KiB（5.2×），int8 CMSIS-NN 从 1248 KiB 压到 203 KiB（6.2×）；ExecuTorch 运行时本身只占 13–26 KiB。int8 量化加算子融合把内存规划 arena 从 101.2 KiB 降到 3.8 KiB，总 RAM 约 11 KiB。int8 相对 FP32 推理快 16.46×（3.5 ms vs 57.6 ms），模型小 3.6×、RAM 少 10×。
- **CPU LLM**（表 5，附录 A.1）：XNNPACK 的 linear 层与 llama.cpp 基本持平（Llama 3.2 1B decode 11.22 vs 12.10 ms），差距集中在单 token decode 的 SDPA——llama.cpp 快 1.1–2.3×（Llama 1.71 vs 1.95 ms，Qwen3 2.39 vs 5.37 ms，Phi4 4.36 vs 10.01 ms）。prefill 方向反过来：XNNPACK 的自定义 SDPA 快 2.1–2.6×，linear 层快 6–19%，净结果 prefill 大致持平。llama.cpp 在 Galaxy S25 上 Qwen3 与 Phi4 的 decode 更高，原因是它的注意力实现针对单 token decode 做了专门调整。
- **GPU LLM**（Vulkan，表 5）：全部模型实现整图委派、无算子回退 CPU；Galaxy S25 上 prefill 不如 llama.cpp 但 token 生成通常更好；Pixel 9 Pro XL 上 prefill 大幅领先，但部分原因是 llama.cpp 目前只对 Adreno 写了优化 shader。量化 group size 从 32 改到 128，Qwen3 与 Llama 3.2 的 prefill 吞吐提升约 25–30%，Phi4 Mini 提升约 56%——作者解释为 group size 32 时需取回的唯一量化参数太多，造成 GPU cache thrashing。
- **视觉 GPU 的切图代价**（§11）：ViT-B/16 有 4 类不支持算子（共 72 个实例）导致 25 个 Vulkan 分区，CPU 回退算子占执行时间约 29%，但图断点造成的张量拷贝只占 5%–6%；Swin-T 有 7 类（约 160 个实例）、12 个分区，回退约占 22%。
- **NPU**：QNN delegate 在 Llama 3.2 1B 上 prefill 强于 QAIRT，decode 弱于 QAIRT（后者用 per-channel 量化）；LiteRT 与 ONNX 的 NPU 路径只认领了图中少量节点，多数推理回落到 CPU。iPhone 15 Pro 上 CoreML delegate 与原生 CoreML 持平或略优，且是唯一跑出 Swin-T 结果的配置。
- **代价**：ExecuTorch 的模型产物普遍更大——XNNPACK 尚不支持 tied embeddings 导致 embedding 表重复，Vulkan 在导出期预先算好每组整数权重和并写进产物（group size 越小开销越大），QNN/QAIRT 用 16 位 embedding 与 8 位 LM head 也无法共享权重。

## 隐含假设与批判性分析

1. **多处对照不是同一种计算，因此"统一且领先"的说法被削弱。** 论文自己承认 llama.cpp 的 LM head 是 6 位组量化、而 ExecuTorch Vulkan 是 4 位，"两边执行的并非同一份计算"（附录 A.2），还观察到 6 位 shader 比 4 位慢 3.8–6.7×；QNN 用 group-wise 量化对 QAIRT 的 per-channel 量化；LiteRT/ONNX 的 GPU、NPU 数据因段错误或导出失败大量缺失（Swin-T 在 LiteRT 上直接没有数据）。于是表 5、表 6 的胜负混合了量化精度、算子融合程度与"对手能否跑起来"三重因素，很难拆出框架本身贡献了多少。
2. **导出可行性才是真正的边界，而论文只在简单模型上证明了它。** 局限一节列了三类硬骨头：数据相关的控制流（动态 padding、数据相关切片、beam search）、动态形状（dynamic LSTM、Mask R-CNN）、自定义算子（如 FlashAttention 需要注册 fake-tensor 实现并在每个 delegate 里再实现一遍）。修法是改写控制流为 `torch.cond`/`torch.scan`/`torch.while_loop`/`torch.where`、把不可追踪的算子包成自定义算子、加 `torch.check` 约束形状。这些都是**侵入式改造**，与"不必离开 PyTorch 生态重写"的卖点存在张力；而评测里的 LLM 只有 0.6B–4B 量级，恰好是导出最容易的一档。
3. **AOT 特化与"一份产物到处跑"互相拉扯。** 要拿到论文里的数字，产物是按特定硬件编译的；Android 生态里 Qualcomm、MediaTek、三星的 NPU 各不相同，作者给出的工程解法是运行时查询设备能力后从分发服务下载匹配的模型文件，或在一个 APK 里塞多份硬件专属文件（可能配一份共享权重）。这也被明确写做相对 ONNX/LiteRT 这类可运行时重定向方案的不利之处。所谓"统一"实际是"统一的开发路径 + 分发的多份产物"。
4. **产物变大的代价被放在性能对比之外。** 重复的 embedding 表、预计算的每组整数权重和，都直接增加设备侧存储与冷启动读取量；在手机上也许只是几十 MiB 的差异，但在只有 4 MiB Flash 的 MCU 或需要频繁换模型的应用里就是硬约束。论文解释了原因，但没有给出"体积-吞吐"的联合权衡曲线。
5. **「实验一致性」是核心主张，却没有被直接测量。** 全文没有给出 eager PyTorch 与各后端之间的数值偏差分布、也没有量化 delegate 分区的搜索代价与收益（只给了切图后的分区数与回退占比）。端侧训练只报了一个 CIFAR-10 分类模型在 Android 上用 XNNPACK 微调的定性结果，缺少收敛性或与云端训练的对比。稀疏支持、桌面 CUDA/Metal 后端都还是"探索中"，因此"从 0.01 W 到 800 W"目前是能力边界而非已验证的连续量程。
6. **算子集限制把优化负担转移给了 delegate，代价以分解开销的形式显形。** 限制在不足 300 个 Core ATen 算子内大幅降低了移植负担，但 RMSNorm、SiLU、RoPE 等在 lowering 时被分解成基础算子，论文自己的 CPU/GPU 分解剖析就把部分差距归因于此（RoPE 甚至被计入 "Other" 无法单独归类）。换句话说，对齐 PyTorch 语义与贴近手写 kernel 的性能是此消彼长的，论文选择了前者并把后者外包给各 backend。

## 关联脉络

- [[Quantization]]：本文把量化做成一等流程（PyTorch 2 Export 的 PTQ/QAT 注释、Eager 模式的量化张量子类），并让 backend 声明能力、由框架按能力应用量化；这条"能力协商"路线与常见的固定量化 recipe 不同。
- [[ML-Compilers-and-Kernels]]：`torch.export` + Edge Dialect + 图 pass + 选择性构建，本质是把编译器前端的思路搬到端侧部署；不足 300 个原语的算子集是一条刻意的"窄 IR"取舍。
- [[KV-Cache]]：per-channel 量化 KV cache 与量化注意力、以及滑窗注意力用独立位置数组生成因果掩码而不搬移 cache，是长上下文在端侧落地的两个具体手段。
- 同批次 [[IntAttention-MLSys26]] 把边缘推理的注意力做成全整数流水线（提速 3.7 倍、省 61% 能耗），与本文"量化 KV cache + 量化注意力"的目标一致，但一个改算子内部的数值表示，一个改部署与委派路径。
- 同批次 [[HyperTinyPW-MLSys26]] 从权重生成的角度压 TinyML 的存储（225 kB 匹敌 1.4 MB CNN），与本文 MCU 侧的选择性构建（代码 1322 KiB 降到 253 KiB）是同一枚硬币的两面：一个压模型，一个压运行时。
- 同批次 [[EarthSight-MLSys26]] 在星上把模型钉死在 Coral Edge TPU 与 Jetson 上、按功耗预算手工裁剪多任务模型；本文提供的是可移植的通用部署路径，两者的取舍正好构成端侧部署的两端。
