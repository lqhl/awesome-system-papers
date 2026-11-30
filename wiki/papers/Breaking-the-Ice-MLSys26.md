---
type: paper
title: Breaking the Ice：vLLM 冷启动延迟剖析
full_title: "Breaking the Ice: Analyzing Cold Start Latency in vLLM"
venue: MLSys
year: 2026
source_pdf: "[[32bb90e8976aab5298d5da10fe66f21d.pdf]]"
source_md: "[[32bb90e8976aab5298d5da10fe66f21d.md]]"
tags: [llm-serving, cold-start, performance-characterization, vllm, serverless-computing, startup-latency]
updated: 2026-11-30
---

# Breaking the Ice：vLLM 冷启动延迟剖析

> **原题**：Breaking the Ice: Analyzing Cold Start Latency in vLLM

## 核心问题与洞察

无服务器 LLM 服务的扩缩容决策，本质上依赖「起一个 worker 要多久」这个数字：容器化推理蓝图（如 NVIDIA Dynamo、LLM-D、AIBrix、vLLM Production Stack）要求 autoscaler 能估算每个 worker 实例的启动成本，而 NVIDIA 的实践建议是先做数小时离线 profiling 再持续在线监控。但在这些系统里，启动被当作推理生命周期的一部分，从未被单独拆开（§1）。

vLLM 恰好是这个空白最贵的地方。它的启动时间不是一个常量：过去 1.5 年的九个主要版本之间，启动延迟差异超过 4×，且 v0.9 到 v0.10 之间出现 2× 的下降（图 1，OPT-6.7B on H100）。同期代码库到 v0.10 已约 28 万行 Python，V1 API 与 `torch.compile` 这类架构级改动会让旧的启动优化直接失效。生态侧的压力同样具体：2024 年有十余种加速器在实际承载 vLLM；pepy.tech 统计显示三个月内从 v0.3 的约 3 万次下载到 v0.10 的约 130 万次下载同时并存；对 Azure、上海 AI Lab、Mooncake、阿里四份公开 trace 的分析显示请求到达率的峰均比为 2–20×（§1）。已经存在的冷启动优化（checkpoint 快速加载、runtime 初始化削减、状态物化、流水并行）都只针对单个组件，缺少共享的步骤分解，因而无法回答「这次慢在哪一步」。

作者的关键洞察是：**启动过程可以被切成彼此独立、各有单调标度律的六个步骤，而且切分之后整条路径由 CPU 主导**。以 Llama3.2-3B 为例，端到端启动 20.32 s，只有最后两步（KVCache profiling、CUDA graph capture）是 GPU-bound（图 2）。于是问题被重新定义为：既然每步对「模型参数 / 系统参数」的依赖简单且大多近线性，那么启动时间就可以用白盒可加回归解析地预测，而不是靠黑盒端到端测量（§4）。

## 核心设计

### 1. 六步分解（§2）

论文把启动定义为「引擎初始化开始」到「打印 Application startup complete」之间的区间，在 22 个模型（表 1，覆盖 MoE / MHA / GQA / MQA / MLA）上界定出六个基础步骤，并逐一定位其资源瓶颈：

- **框架自举（Framework Bootstrapping）**：平台探测、依赖导入（PyTorch / Transformers / tokenizer 库 / 插件）、取模型信息、worker 初始化（Ray 或 multiprocessing、共享内存、GPU context）四个子步。耗时由实现决定，与模型无关；同一环境里对所有模型稳定。
- **Tokenizer 初始化**：只加载词表与配置，不做编码。与 tokenizer 文件大小线性相关（PCC 0.99，图 3），与 tokenizer 类型（SentencePiece 或 BPE）几乎无关。
- **模型加载**：拆成「建结构」与「加载权重」两半。建结构恒为 0.1 ± 0.05 s，与参数量、hidden size、FFN 维度都无关；权重加载与模型体积线性（PCC = 1，图 4）。
- **torch.compile**：Dynamo 字节码变换 + 加载/存储编译图两个子步。前者随层数与每层复杂度增长，后者由图文件大小决定，两者都用「编译图总大小」当代理变量。
- **KVCache profiling**：跑一次 dummy forward 测峰值显存，剩余显存分给 KV cache。测量需显式关闭 `torch.compile`，否则编译开销会污染这一阶段（§2.5）。
- **CUDA graph capture**：为每个唯一 batch size 单独捕获一次图，故其成本同时随模型大小与 batch size 数量增长。

实验口径：vLLM v0.10.1.1，H100 与 L40S 两种 GPU，AMD EPYC 9354 与 Intel Xeon Platinum 8568Y+ 两种 CPU，全部实验重复五次取平均，权重与配置默认在 Linux buffer cache 中预热（即实际从 DRAM 读）。

### 2. 环境敏感性（§3）

四组对照把「CPU 主导」这一判断钉住：H100 换 L40S 后多数步骤几乎无加速，唯一例外是 CUDA graph capture 的 1.2×；换成另一颗 CPU（AMD EPYC 9354 对比 Intel Xeon Platinum 8568Y+）影响明显更大但方向不一致，逐 step 各有胜负。100 ms 采样的逐核利用率显示：启动全程任意时刻至少有一颗核跑满 100%，而两颗核同时跑满的情形很少（图 12，Qwen-4B），说明大多数启动操作是顺序的、并行度有限。存储侧，强制从 SSD 读取只显著影响权重加载这一步，其余 CPU-bound 步骤不受影响。

另有一组负面结果值得记录：容器化（Docker）、不同的 PyTorch 与 Python 版本、以及 `--max-model-len` 等常用运行时参数，都未测出可测量的启动时间差异（§3 开头）。这实际上排除了「换镜像基础层或调大 max-model-len 就能改善冷启动」这类常见运维猜测。

### 3. 白盒可加预测器（§4）

预测器刻意不做成单体黑盒：每个步骤一个线性回归器，独立训练后用求和聚合（图 16）。理由是可解释性与可维护性——硬件或模型更新时只需重训对应的那一个回归器，且某项优化（例如 vLLM 的 sleep mode 快速重建）对总时长的影响可以直接按步骤重算。流程是：抓模型配置、自动跑 vLLM 采日志里的分段耗时（通常数小时）、分步训练、预测。作者明确只覆盖非 MoE 模型。

它还有第二个用途：当作诊断基线。当实测启动时间出现回归时，逐 step 对比预测值即可定位是哪一步变慢，而不必对着端到端数字猜——这正是社区 issue 里反复出现的困境（§1 引用了多条此类报告）。

### 4. 与已有冷启动优化的分工（§1、§6）

论文把前人工作按「加速 checkpoint 加载」「削减 runtime 初始化」「快速状态物化」「流水并行」四类归档，并指出它们都在优化某个组件而缺少共同分解。本文的定位不是替代这些手段，而是提供一把尺子：把优化放进对应的步骤，才能判断它是否值得做。例如权重加载只占总时长 7–10%，再快也压不动大盘；而占大头的 torch.compile 与 CUDA graph capture 才是主战场。

## 关键证据

- **端到端分解**：Llama3.2-3B 启动 20.32 s，六步中仅 KVCache profiling 与 CUDA graph capture 为 GPU-bound（图 2）。
- **硬件不敏感**：H100 相对 L40S 在绝大多数步骤上无可测加速，只有 CUDA graph capture 1.2×（图 10，前十个模型平均）。H100 的理论 TFLOPs 优势没有转化为更短启动。
- **tokenizer 标度**：Llama2-7B 与 Falcon-7B 约 0.08 s，词表更大的 Llama3-3B 约 0.29 s；Qwen 系列因共享 6.8 MB tokenizer，不同参数规模初始化时间完全一致（0.25 s）。回归 PCC 0.99。
- **权重加载标度**：Qwen-1.8B、Llama3-3B 约 0.5–1 s，DeepSeek-V2-Lite-16B 接近 5 s，PCC = 1；实验在 Linux buffer cache 预热的条件下进行（即实际从 DRAM 读）。
- **编译标度**：Dynamo 变换 Llama2-7B 4.86 s、Llama2-13B 5.97 s（同为该架构，差别来自 32 对 40 层），PCC 0.96；加载编译图从 Qwen-MoE-14.3B 的 2.89 s（808 KB）到 Yi-9B 的 5.66 s（1.69 MB），PCC 0.95。关闭编译缓存后，图存储时间从 3–6 s 涨到 11–21 s。
- **GPU 图的 batch 效应**：Llama2-7B 捕获 3 个 batch size 需 0.33 s，捕获 60 个需 1.8 s（图 9），PCC = 1——这是一个运维可调的旋钮。
- **I/O 影响被摊薄**：强制从 SSD 读只拖慢权重加载，端到端启动时间差异仅 1.04×，因为该步只占总时长的 7–10%（§3.3）；换加载后端时 Tensorizer 只需 Safetensors 的 53–60%（图 14）。
- **KVCache profiling**：关闭 `torch.compile` 后，Qwen-0.5B 与 Qwen-1.8B 约 0.67 s，Qwen-4B / 7B 为 0.69–0.72 s，Yi-9B、Llama2-13B、Qwen-14B 为 0.74–0.79 s，两个 MoE 模型升到 0.94–0.97 s；非 MoE 拟合 PCC 0.92。
- **CUDA graph 捕获**：随模型大小线性（PCC 0.99），Qwen-0.5B 约 0.91 s、Qwen-MoE-14.3B 约 1.51 s。
- **预测精度**：留出 Falcon-11B、Gemma-7B、Mistral-7B、Llama3-3B、Qwen-7B 做验证，MSE 2.42 s，最大误差 2.08 s（出现在 Llama3-3B）；在 v0.11 上重测 MSE 2.62 s。

## 隐含假设与批判性分析

1. **「CPU-bound」是在严格隔离下得出的结论，而真实冷启动最贵的部分被排除在外。** 作者自己限定只研究引擎初始化（因素 iii），刻意控制容器启动、远程存储、网络（§5）。可无服务器场景里冷启动延迟往往由镜像拉取、远端 checkpoint 下载、调度排队决定——这些恰好是本文不测的部分。因此「加 CPU 核」的处方只在镜像与权重已就地的条件下成立。
2. **预测器把 MoE 与混合架构排除在适用范围外，而这正是当下的增长方向。** KVCache profiling 对 MoE 明显偏离线性（0.94–0.97 s 对比非 MoE 的 0.67–0.79 s，PCC 0.92 只拟合非 MoE），作者也把 MoE、SSM-Transformer 混合、diffusion 列为需要更强表达能力的非线性区间。落在训练集外的模型形态只能靠重训回归器，而重训成本是「数小时」级的自动运行。
3. **模型池偏小，外推边界未测。** 22 个模型覆盖 OPT、Llama、Qwen、Falcon、Gemma、Mistral、Yi、DeepSeek-V2-Lite，最大约 16B 参数，全部单节点单卡或单机范围内。Llama3.1-405B 级别的权重加载、张量并行分片的多进程初始化、以及多节点同时起 worker 时的 CPU 争用，都超出已验证区间，而 autoscaler 真正要预算的正是那个量级。
4. **步骤边界本身带测量误差，且 KVCache profiling 是在非默认配置下测的。** 时间来自 vLLM 内部日志粒度，作者承认可能带来数百毫秒误差（§5）。更要紧的是 profiling 段只有在显式关闭 `torch.compile` 后才能得到一致趋势（§2.5）——也就是说，报告的那个 0.67–0.97 s 并不是默认配置下的真实贡献，六步之和与 20.32 s 之间的对应关系因此打了折扣。
5. **I/O 影响的量级在正文里自相矛盾。** §3.3 一处说权重加载「放慢 0.5×」，另一处说整体启动时间「只改善 1.04×」，两个方向相反的表述无法同时成立，读者无法据此判断 SSD 与 DRAM 场景的差距究竟是数十个百分点还是几个百分点。这削弱了论文关于「存储不是主要矛盾」的论证力度。
6. **绝对参数快速过期，作者只承诺方法论长寿。** 九个版本间 4× 的延迟抖动、v0.9 到 v0.10 的 2× 下降都说明每一步的具体系数会随版本漂移；v0.11 引入的 model class 元数据缓存已经把 Get Model Info 从约 4.47 s 压到约 0.12 s，而本文的实验全部在 v0.10.1.1 上完成、未启用该特性。框架自举这一步在论文发表时已经不再是它测到的样子。

## 关联脉络

- [[vLLM]]：本文是第一个对 vLLM 启动路径做端到端分解的研究，六步划分可以直接当作该引擎的启动成本清单；也解释了为什么 [[Snapshot-Restore]] 类「直接物化状态」的思路对 KVCache profiling + CUDA graph capture 这两步特别有效。
- [[Serverless-Computing]]：把启动延迟从「推理系统内部细节」提升为扩缩容决策的输入参数，与峰均比 2–20× 的突增流量共同构成弹性调度问题的两端。
- [[LLM-Serving]]：论文的结论（启动 CPU-bound、GPU 型号几乎无影响）修正了「换更强 GPU 就能更快扩容」的直觉，对容量规划是可操作的负面结论。
- 同批次 [[FaaScale-MLSys26]] 从传输侧处理无服务器 LLM 扩展（组播加跨节点流水线降低尾部 TTFT），本文则量化引擎自身的启动构成：一个改「模型怎么更快到达」，一个测「到了之后还要多久才能服务」，两者拼起来才是完整的扩缩容时延预算。
- 同批次 [[ProfInfer-MLSys26]] 用 eBPF 探针在运行时采集算子级视图，与本文基于日志分段与寄存器级采样的离线刻画互补：前者面向稳态推理的可观测性，后者面向启动瞬态。
