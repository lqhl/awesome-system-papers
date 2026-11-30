---
type: paper
title: StriaTrace：在线 LLM 推理的低开销常态化追踪与异常归因
full_title: "StriaTrace: Efficient Tracing and Diagnosis for Online LLM Inference (Operational Systems)"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-wu-haonan.pdf]]"
source_md: "[[osdi26-wu-haonan.md]]"
tags: [tracing, llm-serving, tail-latency, roofline, production]
updated: 2026-11-30
---

# StriaTrace：在线 LLM 推理的低开销常态化追踪与异常归因

> **原题**：StriaTrace: Efficient Tracing and Diagnosis for Online LLM Inference (Operational Systems)

## 核心问题与洞察

在线 LLM 推理的 SLO 是**细粒度且双指标**的：TTFT 约 5–10 s、TPOT 约 50–100 ms（§2）。与吞吐导向的训练不同，**偶发的单次抖动**就足以击穿 SLO 并被用户直接感知。作者在阿里一个 **2K 实例、每天 1400 万请求**的商业对话服务上实测（§3.1，图 2）：平均 TTFT 3.06 s、TPOT 24.83 ms 都远在界内，但 **5.34% 的请求击穿 TTFT SLO、1.18% 的 token 击穿 TPOT SLO**，且尾部方差极大——慢 token 可能只是一次性事件。

论文对"长尾"做了重要限定：**只统计系统引发的延迟，不统计语义方差**。例如前缀缓存未命中会让 TTFT 变长，但在引擎视角那只是"prefill 要多算一些 token"，不算长尾；剔除语义方差后，剩余系统性延迟直接表现为 TTFT/TPOT 上的**停顿（stall）**。这让异常检测成为可判定问题。

现有工具为何都不行（§3.2，表 1）：**通用追踪工具开销不可接受**——Neutrino 因密集内存 I/O 损失约 **5%** 吞吐，TorchProfiler 实测更重（TPOT 中位 +83.6%、P99 +84.1%），Nsight 也有 +34.3%/+32.0%；在 GPU 集群 CapEx/OpEx 与推理规模下，5% 即数百万美元量级，因此只能用于少数严重异常的离线调试。**训练向诊断工具范式不匹配**——Mycroft 用**秒级**粗阈值找持久 straggler、Minder 甚至要**数分钟**才定位；训练有固定 batch、静态图与 BSP 全局屏障可做 peer 对比，而推理的 batch 与序列长度持续变化、请求彼此异步，这些规则直接失效。此外，全局前缀 KV 缓存、PD 分离、TP/EP 并行（图 1）每项优化都在栈上引入新的跨进程/跨机同步，同时让离线复现几乎不可能。

于是需求被精确定义为：**端到端、细粒度、可持续常开（always-on）的追踪**，且开销必须可忽略。

## 核心设计

作者从生产经验提炼三条原则（§4），各对应一个机制。

### 原则 1 → 只埋同步屏障（§5.2.1）

实测一个推理步内 vLLM 的 EngineCore 有 **10,000+ 次函数调用**，GPUWorker 在 prefill 阶段也有数千次（表 2），全量插桩会让延迟涨几十毫秒。但真正门控请求推进的只是少数**关键同步点**，两类：① **引擎内部跨进程 RPC**（前端 API server ↔ EngineCore ↔ 各 GPUWorker，图 3 标注 ②）；② **与外部进程的同步调用**（如 KV cache connector 对分布式前缀缓存的查询与写回，图 3 标注 ①）。再加上**语义 span** 划分（把两个屏障之间的单体阶段切成 `schedule`、`execute_model`、`sample_tokens` 等逻辑段）并为 span 附带运行时上下文（schedule span 记录本批请求数与各请求 token 状态），插桩点从 **O(1000) 降到 O(10)**，覆盖不到总函数的 **1%**（§8）。

**细粒度上下文用采样补足（§5.2.2）**：宏观 span 不足以定位代码路径，于是用 py-spy 非阻塞地每 **10 ms** 快照线程栈与 GIL 归属。典型应用是识别 **GIL 争用**（图 5）：异常 rank 上 `model_forward` span 被拉长且中间有大段 "Blocked"，实为后台线程抢走 GIL、主线程无法执行下发 kernel 所需字节码——**没有 py-spy 只能看到"model_forward 慢"，会误判为计算瓶颈**。

**导出路径的确定性化（§5.2.3）**：vLLM 内置的 OpenTelemetry SDK 会带来不可接受抖动——OTel 异步批导出在缓冲满时启后台线程做 Protobuf 序列化，而序列化必须持 GIL、与主推理线程争抢，阻塞可**超过 100 ms**。StriaTrace 改为**确定性 I/O 隐藏**：在 GPU worker 已下发 kernel、CPU 等待 GPU 完成的空闲窗口主动 flush，把开销藏进 GPU 执行的影子里。

### 原则 2 → 只追关键路径（§5.3.1）

Nsight/TorchProfiler 的昂贵源于"全订阅"CUPTI：既抓 CUDA Runtime/Driver API 又抓硬件执行，而一次 kernel 前往往有级联 API 调用（参数设置、launch 配置），抓这些高频流量正是主要开销（TorchProfiler 延迟惩罚约 **192%**）。StriaTrace 的观察是：**仅靠硬件层信息就足以重建关键路径**——kernel 事件的时间线密度本身就是瓶颈代理（图 6）：CPU-bound 时 kernel 稀疏、GPU 大量空泡；GPU-bound 时 kernel 密集堆叠。两者都不需要 API 追踪即可区分，于是只记 **GPU kernel 与 memcpy 的起止时间戳**，GPU 侧开销最多降 **97.5%**。

### 原则 3 → 只在异常时保留高保真数据（§5.3.2 + §5.4）

即使只记时间戳，footprint 仍然可怕：该模型上每 GPU worker 每步约 **1600 条 kernel 记录**，步延迟 12 ms，一个 8 卡节点即产生 **3.54 GiB/min**；外推到 10,000 GPU 集群聚合带宽需求达 **590 Gbps**（§5.3.2）。于是改为"**发生异常才存**"：正常步只留聚合指标，仅当步被 roofline 判为离群时才持久化全保真追踪，传输量降到原始流的约 **1.6%**。

**动态 Roofline（§5.4.1，图 7）**：固定阈值必然失败（步延迟随 token 数变化），解析式 roofline 又因"模型 × GPU × 并行策略 × 服务范式"的组合爆炸无法预先求解。StriaTrace 改为**逐实例回归学习经验 roofline**：历史数据按 token 数分桶取 P99，再用线性回归拟合该边界（**R² = 0.98**，RANSAC 增强鲁棒性），其上区域定义为 **Outlier Zone**；启动阶段 bootstrap、运行期周期重训，prefill 用同一套「收集–拟合–更新」范式。

**分层归因（§5.4.2，图 8）**：异常报告含**三层语义时间线**（Request 层：端到端生命周期与排队延迟；Framework 层：调度决策、KV block 分配、worker 协调；Kernel 层：GEMM/Attention kernel 与 PCIe/NVLink 传输，统一映射到 Perfetto UI）与**首要嫌疑**（找出贡献最大的 dominant span，关联 py-spy 栈定位到具体函数与 GIL 状态，并标出 GPU kernel 离群项）。

## 关键证据

环境（§6.1）：双路 Xeon（160 核）+ 1.3 TiB DDR5 + **8× H20-3e（144 GiB/卡，NVLink）**，Ubuntu 24.04.1 / Python 3.12.3 / PyTorch 2.7.0 / CUDA 12.8，引擎为 vLLM；模型 Qwen3-Coder-30B-Instruct-FP8（MoE + FP8），按生产形态部署为 **PD 分离 + 两个 TP=8 实例**，自研分布式 KV cache 互联；负载为 vLLM 原生 benchmark，固定输入输出长度、Poisson 到达、**8 req/s**，并发 8→256。

- **开销（图 9a，decode 侧 TPOT，并发 8）**：TProf 中位 **+83.6%** / P99 **+84.1%**；NSys **+34.3%/+32.0%**；Scalene（10 ms）**+21.4%/+111.8%**，放到 100 ms 采样仍有 +18.7%/+56.9%。**Stria-C（仅 CPU 侧）在所有设置下中位与 P99 均 < 1%**；完整 Stria 的成本主要在 GPU 侧且随吞吐摊薄，并发 8→256 时中位 TPOT 开销从 **5.2% 降到 0.6%**。
- **TTFT 侧（图 9b）**：TProf 使中位/P99 TTFT 变为基线的 **3.0× / 3.2×**；NSys +4.7%/+6.3%；完整 Stria 从 **2.7% 摊薄到 0.8%**。总体"追踪开销降低 **97.8%**"。
- **数据 footprint（表 3）**：固定 8 req/s 下，decode 实例上 NSys 与 TProf 的追踪带宽是 StriaTrace 的**至少 38×**。
- **检测有效性（§6.3，图 10）**：TP=4 集群上做受控故障注入——SIGSTOP 挂起 worker（host-side stall）与 Numba 注入占满 SM 的高优先级后台 kernel（device-side contention），随机化目标 rank 与时长。两类均取得 **100% recall**，所有注入异常都明确偏离学到的 roofline，且能区分 Injected / Intrinsic（系统固有方差）/ Normal 三类点。
- **生产部署（§6.4）**：**6 个月**、**2 个旗舰模型服务**、**1700+ 实例**、**每天 1.8 亿+ 请求**，覆盖 TP 与 DP 两种并行、单体与 PD 分离两种架构；共诊断**数百个异常、归为 19 类根因**（表 4，硬件/配置/代码三类）。作者明确它不是全自动 RCA oracle 而是**快速分诊机制**；约 **7%** 被标记异常最终判为自然负载波动（典型误报：MoE 中 EP 负载严重倾斜导致某 rank 落后）。
- **Case 13（§7.1，图 11）**：8 卡 decode 实例在负载稳定（无请求进出）时，步延迟偶发从 **75 ms 跳到 160 ms 以上**；追踪显示 rank 1 拖慢导致其余 rank 同步等待，rank 1 的 `sample` span 异常拉长且 Kernel 流上出现约 **80 ms** 空泡。py-spy 栈显示主线程持 GIL 却卡在 `make_ndarray_with_pad`（`torch_utils.py:349`）——该函数在请求带 frequency/length penalty 时触发，用原生 Python 切片把所有请求补齐到最大序列长度，产生海量临时对象并反复 malloc/free。改为 C++ 自定义算子（Torch JIT 接入、预分配连续内存）后该函数 **P99 从 110 ms 降到 43 ms**。
- **Case 17（§7.2）**：周回归发现 decode 吞吐下降，当周合并 **400+ commit** 使 git bisect 不可行。追踪显示平均 decode 步从约 **5 ms 涨到 7 ms** 且 `model_forward` 是唯一贡献者；GPU kernel 追踪进一步指向 `16FlashAttnFwdSm90INS1`。**利用 mangled name 编码的模板参数**发现 tile 从 `(64,128,128)` 变成 `(128,128,128)`；离线复现证实 H20 上小 tile 每次 **140 µs**、大 tile **210 µs**，每次多 **70 µs** 而每步调用数十次。根因是构建脚本漏编译部分模板，FlashAttention 运行时静默回退到次优变体。
- **其它案例**：Case 19——`torch.compile` 装饰的自定义采样函数触发 **Triton JIT 同步编译**，吃掉该步 **99% 以上**时长；以及 draft 提议数少于验证提交数所暴露的"ghost token"（修 EAGLE-3 的补丁破坏了 N-gram 路径）。

## 隐含假设与批判性分析

1. **"只追关键路径"依赖执行模型的稳定性**：GPU 侧只记 kernel 起止时间戳，前提是"kernel 密度足以判定 CPU-bound / GPU-bound"。该推理在**多流并发 + CUDA Graph 重放 + 通信计算重叠**时会失效：时间线看似"密集"，跨 rank 的等待却未被表达（Case 13 的 straggler 正是靠**同步屏障 span** 而非 kernel 密度发现的）。作者在 §8 承认这是"必要妥协"、用"kernel 间空泡启发式推断 host-to-device 瓶颈"，但对 NVLink/PCIe 争用与 NCCL 集合通信的内部阻塞毫无可观测性——表 1 脚注甚至直接称"完整 GPU 追踪可覆盖 Comm 追踪，因为集合通信都由 GPU kernel 发起"，实际上是**放弃了通信语义**只留 kernel 时序。
2. **Roofline 以 token 数为唯一自变量，隐含"线性标度"假设**：R²=0.98 来自一个 MoE 模型 + 一个 TP=8 配置 + 固定输入输出长度的合成负载。真实生产里 batch 组成、KV 长度分布、prefix 命中率同时变化，步延迟更接近 max(compute, memory) 的分段函数而非线性；用单一 token 计数回归会把"结构不同的重计算"错认成"自然的重负载"，从而**系统性漏检**——这也解释了为什么 Case 8（CUDA Graph 被误关）这类**持续性退化**完全逃过 roofline：基线本身就在退化状态下学出来（§6.4）。作者诚实地交给"保留执行现场 + 人工交叉比对"，但那已不是自动诊断。而 7% 的误报在 1.8 亿请求/天量级并不便宜——大量 SRE 工时被 EP 负载倾斜这类"真异常但非缺陷"事件消耗，论文却没给误报数量、分诊耗时或 MTTR 改善，**运营类论文最关键的成本收益比缺失**。
3. **归因依赖 py-spy 的 10 ms 采样，无法覆盖亚毫秒 stall**：作者在 §8 承认，并靠"持续退化高度可复现"兜底。这意味着对**短促且不可复现**的 stall（恰是推理长尾的主形态）的定位能力取决于是否恰好落在快照窗口内；论文未报告"roofline 检出但 py-spy 未捕获 culprit"的比例。py-spy 还依赖 CPython 内存布局，**对 Python 版本与 GIL 实现（如 3.13 free-threading）敏感**，而实验用的是 3.12.3。
4. **框架与平台耦合集中在最易腐化的层**：作者论证 py-spy 与 GPU 追踪框架无关、CPU 粗粒度插桩依赖框架但"关键路径 6 个月只变过一次（同步→异步调度）"。该论证假设**被追踪引擎就是 vLLM**；对 SGLang、TensorRT-LLM 混布的集群，每个引擎要单独维护 span 语义且随版本漂移，论文对"跨引擎统一"无方案。GPU 侧完全依赖 CUPTI（§8 称换 ROCTracer 即可移植 AMD），实测只在 H20-3e 上做过，对国产加速器或 NPU 形态（对比 [[Sereno-OSDI26]] 的黑盒移动 NPU）无可迁移性论证。
5. **与作者自述局限的差异**：作者列的局限是"覆盖 vs 开销""框架可移植性""CUPTI 依赖"。**未提及**的是：① 生产规模数据全为内部服务、无法被外部复现，1700 实例/1.8 亿请求这些数字不可验证；② 追踪系统自身在异常风暴（大量请求同时越界）时的**放大效应**——此时 1.6% 留存率会急剧上升，论文却没给突发异常期的带宽峰值曲线；③ 未讨论追踪数据含请求 ID 与 prompt 长度的**隐私/合规**面。

## 关联脉络

- **被观测的服务栈**：[[vLLM]]（其 EngineCore/GPUWorker 分层与异步调度决定了同步屏障位置）、[[SGLang]]（作者声称同样适用的 Python 引擎）、[[KV-Cache]] 与 [[Prefix-Caching]]（分布式前缀缓存连接器正是关键同步点）、[[Disaggregated-Serving]]（PD 分离让 TTFT/TPOT 分属不同实例，追踪须跨池关联）、[[Model-Parallelism]] 与 [[MoE]]（TP/EP 下的 straggler 与 EP 负载倾斜是主要误报源）、[[CUDA-Graph]]（Case 8/17 的核心：模板配置与图重放对 kernel 选择的影响）、[[FlashAttention]] 与 [[Triton]]（两个案例的直接肇事者）。
- **诊断谱系的分水岭**：训练向的 Mycroft / Minder / Aegis / PerfTracker 靠 BSP 屏障与 peer 对比抓持久 straggler，本文用**回归 roofline + 异常驱动保留**应对偶发异常。同批次中 [[Lei-SDC-Detection-OSDI26]]、[[Zheng-SDC-Wild-OSDI26]]、[[OpGuard-OSDI26]] 处理训练的静默数据损坏与位级对齐，[[DiTing-OSDI26]] 讨论云上可观测性三难，[[Blink-OSDI26]] 讨论采样偏差，[[Hu-AppDefined-Resources-OSDI26]] 讨论应用自定义资源的诊断，[[NEMO-OSDI26]] 讨论内存可观测性的表达力——StriaTrace 最接近"为特定 SLO 形态定制的生产级遥测裁剪"。
- **同批次相邻系统**：[[Kairox-OSDI26]] 与 [[Sereno-OSDI26]] 都被 StriaTrace 类工具视为"被观测对象"，反过来它们的 CPU/I-O 双瓶颈判定与内生延迟探针又是把这类观测信号直接闭进控制环——观测→决策，而 StriaTrace 停留在观测→人。
