---
type: paper
title: AutoTailor：面向异构边缘设备的自动化高效自适应模型部署框架
full_title: "AutoTailor: Automatic and Efficient Adaptive Model Deployment for Diverse Edge Devices"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857084.pdf]]"
source_md: "[[3828523.3857084.md]]"
tags: [edge-inference, supernet, adaptive-deployment, compiler, ir, latency-predictor]
updated: 2026-11-29
---

# AutoTailor：面向异构边缘设备的自动化高效自适应模型部署框架

> **原题**：AutoTailor: Automatic and Efficient Adaptive Model Deployment for Diverse Edge Devices

## 核心问题与洞察

端侧设备硬件差异悬殊（从 NVIDIA Jetson Orin 开发板到手机 SoC 乃至 MCU），且应用对实时性与能耗的要求各异，静态部署单一固定架构的 DNN 难以兼顾效率与精度（§1, §2.1）。自适应模型部署通过从预训练模型派生多种延迟–精度权衡变体并按需选型来解决这一问题。早期方案（如 NestDNN 的均匀剪枝、LegoDNN 的非均匀块级剪枝与 AdaptiveNet 的宽度+跳层块缩放）需要为每个独立块变体单独重训或蒸馏，内存与训练开销随变体数量线性膨胀（§2.2, 图 3(a)）。将 AdaptiveNet 扩展到与超网等价的搜索空间（不含输入分辨率变化）需要 27 倍独立块与 27 倍训练迭代次数（§2.2, 图 3(c)）。

基于权重共享的 **SuperNet**（如 OFA、ElasticViT）将大量子网（SubNet）参数共享在同一超网中联合训练，在 ResNet50 上相比 AdaptiveNet 可实现同精度下最高 **60.03%** 的延迟降低或同延迟下 **15.6%** 的绝对精度提升（§2.2, 图 1）。然而，SuperNet 在实际系统落地中面临两大核心障碍（§2.3）：

1. **手工构建门槛高**：开发者必须手动将静态 DNN 改写为支持多种结构变换的动态网络（如 ElasticViT 改造 LeViT 使代码行数从 406 行膨胀至 1,638 行，§1）。即便使用 Retiarii 等基于 `Mutator` 的框架，仍要求用户具备架构专业知识以人工标注算子并防止张量形状（tensor shape）不匹配，且修改逻辑与原模型代码紧耦合（§1, §3）。
2. **软硬件 Profiling 开销巨大**：SuperNet 变体规模达 $10^{13}$ 至 $10^{22}$ 甚至 $10^{45}$（表 1, 表 3），离线穷举或在线搜索实测均不可行（单变体手机延迟测算需 0.2–3.85 s，GPU 精度评估需 31–47 s）。现有的学习型预测器（如 OFA 的 MLP、nn-Meter、LitePred）仍需数小时数据采集与模型调参，且在有限采样下预测精度有限（图 7）。

**核心洞察**（§1, §2.4）：作者发现 SuperNet 具有两项可利用的结构规律：
- **图结构一致性（Graph Structural Consistency）**：SuperNet 由静态 DNN 派生而来，其最大 SubNet 与原模型一致，整体计算图拓扑保持不变（图 5(a)），因此可直接从静态计算图出发自动识别并替换可变换模块，无需人工介入（O#1）。
- **跨 SubNet 架构相似性（Cross-SubNet Architectural Similarity）**：对 1,000 个随机采样 SubNet 的统计表明（图 8），唯一算子（unique operators）数量随采样迅速收敛，跨 SubNet 算子重复率高达 **96%–98%**（部分算子重复出现 414–3,590 次）。这使直接枚举并实测所有唯一算子以构建**免训练（learning-free）查找表（LUT）预测器**成为可能（O#2）。

## 核心设计

AutoTailor 由计算图引导编译、免训练预测器构建与自动模型探索三部分构成（§3, 图 9）：输入静态 DNN 的计算图后，系统自动编译生成基于 TailorIR 的 SuperNet 并完成微调，随后针对目标边缘设备构建免训练延迟与精度预测器，最终搜索最优子网并导出可执行格式（如 NCNN）。

### 1. 计算图引导编译与 TailorIR 抽象（§4.1）

- **TailorIR 中间表示（§4.1.1, 图 10）**：为克服 Retiarii 紧耦合 PyTorch `nn.Module` 的局限，AutoTailor 设计了模型无关的 `TailorIR` 抽象，将算子、Block 与整网统一封装为独立管理自身状态的模块。每个模块维护记录元架构与当前激活架构的 `Feature`，并通过三个核心接口解耦架构管理与执行：`transform` 负责施加结构修改；`update` 通过单次推导规则自动同步依赖属性（实现**架构可追溯性**，避免人工硬编码）；`build` 生成可执行 PyTorch 模块。
- **模块库开发优化（§4.1.2, 图 11）**：
  - **静态模块旁路（Static module bypassing）**：对无参数或逐元素等无需变换的静态算子，用通用 TailorIR 静态包装模块封装，由 `update` 的默认推导规则自动推断属性，并在 `build` 时调用 `onnx2torch` 等转换工具直接从计算图生成可执行模块。
  - **模板化模块设计（Templated module design）**：提取跨网络的通用结构模式，结合 `Path` 抽象将拓扑结构与具体算子解耦，提升模块在不同模型间的复用率。
- **三步自底向上自动构建（§4.1.3）**：
  1. **算子解析**：遍历计算图将各算子映射为 TailorIR 模块，旁路静态算子；对多输出算子追踪分支直至汇聚点，打包为默认 TailorIR Block。
  2. **Block 解析**：依据拓扑模式将默认 Block 匹配并替换为模板化 TailorIR Block。
  3. **Stage 划分**：按特征图分辨率或输出通道宽度将模型划分为多个 Stage，从而支持调整 Stage 深度等高层架构修改。

### 2. 免训练预测器构建（§4.2）

- **算子级 LUT 延迟预测器（§4.2.1）**：
  - **枚举空间剪枝与免执行形状推断**：尽管唯一算子有限，但算子输入输出形状依赖整网前向配置，直接暴力枚举或逐个前向推理获取形状开销不可接受（表 2）。AutoTailor 先利用修改依赖分析剪枝独立修改（例如 Stage 深度变化仅增减同构 Block 数量，不改变单算子特征，图 12），再借助 TailorIR 的架构可追溯性在 CPU 上无执行推导所有唯一算子的参数特征，将唯一算子提取代价从传统空间的 $8.72 \times 10^5$–$1.02 \times 10^{41}$ GPU 小时（剪枝后仍需 0.0259–57.44 GPU 小时）降至 **2.2–46.5 CPU 分钟**（表 2）。
  - **算子融合感知建表**：现代推理引擎的算子融合会打破“模型总延迟等于单算子延迟之和”的假设。AutoTailor 扩展 TailorIR 支持用户定义融合规则，将可融合算子组合成单一 TailorIR 模块并作为整体在目标设备上进行实测建表。
- **修改级加性灵敏度精度预测器（§4.2.2）**：
  - 架构搜索关注候选子网的相对排序而非绝对精度（实验表明按预算分组排序选出的 Top-5 子网实际精度平均仅比 Top-1 低 0.64%–0.92%，图 13）。
  - 鉴于所有 SubNet 共享同一 SuperNet 权重，AutoTailor 在训练集上单次测量每项原子修改 $m$ 带来的精度变化（灵敏度）$\Delta_m = A_0 - A(\{m\})$，并以加性模型近似组合修改 $\mathcal{S}$ 的精度：$\widehat{A}(\mathcal{S}) = A_0 - \sum_{m \in \mathcal{S}} \Delta_m$（公式 1）。
  - 在 5 个 FLOPs 区间（每区间 100 个 SubNet）上，加性预测器的中位误差在 ResNet50 上为 0.49%–4.03%，在 ViT 上为 0.18%–1.13%（图 14）。作者进一步验证了加入成对修正项的二阶模型，发现虽然测量配置增加 14.8–33 倍，但未带来一致的精度提升（ResNet50 某一区间中位误差反而升至 40.39%），因此最终保留加性模型。

### 3. 自动模型探索与部署（§4.3, §5）

用户无需编写模型修改代码，仅需通过简洁的 TOML 配置文件声明目标 Block 及全局、Stage 级与 Block 级候选变量（如 `resolution`、`reduce_depth`、`expand_ratio`）。`Tuner` 基于 PyTorch DDP 驱动分布式 SuperNet 微调（兼容 CompOFA、ElasticViT 等采样策略）；`Optimizer` 结合双预测器运行遗传算法（并引入 beam search 初始化加速大空间搜索）寻找 Pareto 最优架构，最终经 PNNX 导出为 NCNN 可执行格式部署至端侧。系统以 Python 实现，共 12,500 余行代码（含 4,700 余行 TailorIR 模块库）。

## 关键证据

作者在四种边缘计算环境（Samsung A54 手机 Exynos 1380 的大核与小核、NVIDIA Jetson Orin Nano 与 AGX Orin GPU，推理后端采用 FP16 NCNN，Jetson 上的 ViT 采用 PyTorch）以及 7 个代表性模型（ResNet50、MobileNetV2、MobileNetV3、ProxylessNet、ConvNeXt-Tiny、ViT-Base、LeViT，变体空间达 $8 \times 10^{10}$ 至 $1 \times 10^{45}$，表 3）上基于 ImageNet-1K 开展评测（§6.1）：

- **自适应部署端到端收益（§6.2, 图 15–17）**：
  - 在 92% 的延迟约束点上，AutoTailor 的精度–延迟 Pareto 前沿优于所有基线（AdaptiveNet、LegoDNN、基于 Torch-Pruning 的 NestDNN\* 及静态模型）。在 ResNet50 上相比 AdaptiveNet 平均精度提升 **2.27%**、延迟降低 **10.37%**；在 MobileNetV2 上平均精度提升 **4.12%**、延迟降低 **21.48%**（在并行度更低的手机端收益尤为显著）。综合全套对比，相比现有最佳方法最高取得 **15.60%** 绝对精度提升与 **60.03%** 延迟降幅（§1, §2.2）。
  - 在 AdaptiveNet 与 LegoDNN 不支持的 Transformer 类模型上，相比 NestDNN\*，AutoTailor 在 ConvNeXt 上提升精度 **5.12%** 并降低延迟 **29.62%**，在 ViT 上提升精度 **3.36%** 并降低延迟 **15.04%**。
  - 在额外开销上，精度敏感度测量仅需 1 小时，设备端延迟建表仅需 20 分钟；微调迭代次数虽为 AdaptiveNet 的 3.3 倍，但远低于将其扩至同等空间所需的 27 倍（图 17）。
- **代码工程量大幅下降（§6.3, 图 18–19）**：
  - 在 ResNet50、MobileNetV3、ProxylessNet 与 LeViT 上，相比 Retiarii（NNI 实现），AutoTailor 将构建 SuperNet 的改动代码行数（LoC）减少了 **10.8–34.5 倍**，同时相对原生 OFA/ElasticViT 实现彻底消除了模型侵入式改写。
  - TailorIR 模块库中，12 个模板化 Block 占约 51% 代码量但通过复用节省了近 50% LoC；28 个算子中有 7 个完全旁路、10 个部分旁路，其余 21 个算子仅需 632 LoC。
- **免训练预测器精度与效率（§6.4, 图 20–21）**：
  - 在变体空间最大的 LeViT 上，唯一算子 LUT 构造时间比 LitePred 最大预算减少 **8–9 倍**且预测准确率更高；在 MobileNetV3（A54 小核）与 LeViT（A54 大核）各 1,000 个随机子网上，绝大多数模型的端到端延迟预测误差落在 ±10% 范围内（图 21(b,c)），而忽略算子融合会导致高达 **1.47 倍**的误差（图 21(a)）。
  - 精度预测器的构建时间相比 OFA MLP 减少 **2.2–11.5 倍**，达到 **78%–98%** 的 Top-5 排序准确率（图 20(b)）。
- **消融实验与跨任务通用性（§6.5–§6.6, 图 22–23）**：
  - 完整搜索空间使 ResNet50 与 MobileNetV3 的 FLOPs 覆盖范围分别拓宽 44.9% 与 22.5%；大空间会放大基线学习型预测器的排序误差，而 AutoTailor 预测器在同 FLOPs 与同 A54 延迟下分别带来 10.43%/2.90% 与 11.36%/3.14% 的精度提升（图 22）。
  - 扩展到目标检测（ResNet-style TailorIR backbone + YOLOv8，HardHat 数据集）仅需 **0 额外 LoC**（12.24–21.15 GFLOPs 下达 56.21%–60.10% mAP）；扩展到自回归语言模型（GPT-2，WikiText-103，4–12 层）仅需 395 LoC（Parser 134 LoC + 模板 Block 261 LoC），在 130.6–291.6 GFLOPs 下取得 17.66–41.62 的 perplexity（图 23）。

## 隐含假设与批判性分析

1. **静态图假设与新架构适配边界**：计算图引导编译依赖模型可导出为静态计算图（如 ONNX），且算子与子图结构已被 TailorIR 算子库与模板化 Block 规则覆盖（§4.1.2, §5）。对于包含复杂动态控制流、非标准自定义算子或全新网络拓扑（例如从视觉 CNN/ViT 跨越到自回归 GPT-2）的模型，仍需为 `Parser` 与模板 Block 补充一定代码（如 GPT-2 案例需 395 LoC，§6.6）。
2. **算子融合规则依赖人工先验且假设执行环境静态**：虽然融合感知 LUT 有效消除了高达 1.47 倍的误差（图 21(a)），但 TailorIR 需要用户预先定义目标推理后端的融合规则（§4.2.1）。当部署后端升级、切换编译器（如 TVM、TensorRT 与 NCNN 之间）或面临跨芯片异构调度、后台内存/热节流竞争时，静态 LUT 仍需重新建表且假定运行时执行栈固定（§7）。
3. **高延迟预算下的超网欠拟合风险**：在 8% 的宽松延迟预算下，AutoTailor 略逊于部分独立精调或原始静态基线（§6.2），作者归因于实验仅沿用 CompOFA 较短的 150-epoch 微调策略，在较大子网上权衡充分度不足，需引入 OFA 渐进训练或 AlphaNet 自蒸馏（训练轮次增加 1.25–3 倍）以弥合差距。
4. **加性精度灵敏度的理论局限**：公式 (1) 假设各结构修改对最终精度的影响相互独立且可线性叠加。虽然作者经验证明其在视觉分类等任务上足以支持 Top-5 排序，且二阶成对修正因高阶耦合未受控而表现不稳（§4.2.2），但在强非线性耦合的跨模块修改（如注意力头剪枝与深度裁剪同时剧烈变化）或生成式长程推理任务上，加性假设的排序稳定性仍有待进一步验证。

## 关联脉络

- **SuperNet 与自动化架构探索脉络**：承接 Once-for-All（OFA）、ElasticViT 与 HAT 等 [[SuperNet]] 路线，并通过 [[Neural-Architecture-Compilation]]（`TailorIR`）解决了 [[Retiarii]] 仍需手工标注 `Mutator` 与易触发形状冲突的痛点，为工业级弹性基础模型（如 Gemma 3n、Nemotron Elastic）的自动超网化提供了系统基础设施（§7）。
- **边缘自适应推理与预测器脉络**：面向 [[Adaptive-Model-Deployment]]，从 NestDNN、LegoDNN 与 [[AdaptiveNet]] 的块级缩放跨入自动化大空间 SuperNet 范式；在 [[Latency-Prediction]] 上以基于唯一算子枚举与 [[Operator-Fusion]] 感知的免训练 LUT 替代 nn-Meter 与 [[LitePred]] 等学习型预测器，大幅降低新硬件适配的 profiling 成本；同时可与 [[SuperServe]] 等云端自适应服务系统及 [[TVM]]、DNNFusion 等底层内核优化正交协同（§7）。
