---
type: entity
title: vLLM
kind: framework
aliases: ["vLLM"]
tags: [llm-serving, kv-cache, prefix-caching, disaggregated-serving, scheduling, quantization, ai-agent-systems]
updated: 2026-11-30
---

# vLLM

**vLLM** 是开源的高吞吐大语言模型（LLM）与多模态大语言模型（MLLM）推理服务框架，围绕 **PagedAttention** 分页式 [[KV-Cache]] 显存管理、连续批处理（Continuous Batching）、[[Chunked-Prefill]]、[[Prefix-Caching]] 与分布式执行构建。在 USENIX ATC 2026 的系统研究中，vLLM 扮演了绝对主流的**实验底座、扩展宿主与核心对比基线**：共有 23 篇论文直接在其上实现系统原型、对其进行透明驱动/存储层优化或将其作为核心对比基准（涵盖从 `v0.8.5` 到 `v0.21.1` / V1 引擎的多代演进，并横跨 NVIDIA CUDA、AMD ROCm、Ascend NPU 与机密 GPU TEE 等异构硬件平台）。

在 **OSDI 2026** 的 22 篇论文页（共 23 处 `[[vLLM]]` 引用，含 1 处概念页链接）中，vLLM 的角色发生了一次不易察觉但重要的迁移：它依然是最常见的基线（NoDG 共置的默认代表、纯 TP 的性能上界、纯负载均衡调度的代名词），但**不再是主要的改造宿主**——ATC 2026 时期「在 vLLM 调度器内注入策略」的主流范式，在 OSDI 2026 被三条外力包夹：下沉到 GPU runtime 的 shim（[[Prism-OSDI26|Prism]] 的 `kvcached`，在 SGLang 上只需 22 行）、上移到编译期与 GPU 常驻调度（[[MPK-OSDI26|MPK]]）、以及直接替换执行模型（[[BatchGen-OSDI26|BatchGen]] 的序列协程）。与此同时，vLLM 在 **RL 后训练 rollout** 场景获得了新的规模化角色（[[Seer-OSDI26|Seer]]、[[RLinf-OSDI26|RLinf]]、[[RollArt-OSDI26|RollArt]]、[[DynaRL-OSDI26|DynaRL]]、[[Weave-OSDI26|Weave]]）。

---

## 一、在 ATC 2026 中的角色定位

综合 23 篇 ATC 2026 论文，研究者与系统工程师对 vLLM 的使用和演进主要呈现四类模式：

1. **核心模块可插拔扩展（算子、注意力与 KV Connector）**：借助 vLLM 模块化的 Attention/GEMM 后端接口与 KV 传输连接器，研究工作在不重写整体服务框架的情况下替换底层计算与显存布局（如 [[TensorBridge-ATC26]]、[[JetFire-ATC26]]、[[HACK-ATC26]]、[[AgentMesh-ATC26]]、[[ELDR-ATC26]]）。
2. **调度与控制面重构（V1 引擎与跨实例编排）**：在单机 V1 调度器内注入模态感知或前缀同质性感知策略（[[RPS-Serve-ATC26]]、[[Feather-ATC26]]、[[TwinCache-ATC26]]），或在多个独立 vLLM 实例之上构建跨节点全局控制面以应对 PD 分离、智能体长上下文或后训练 Rollout（[[ATP-ATC26]]、[[Axon-ATC26]]、[[KVLite-ATC26]]、[[InfiniLoRA-ATC26]]、[[FlexMARL-ATC26]]）。
3. **无侵入基础设施层协同（系统调用、驱动与存储拦截）**：将 vLLM 视为不可修改或仅需极少适配的黑盒上层负载，通过 FUSE 文件系统（[[CacheFS-ATC26]]）、CUDA 驱动/UVM 钩子（[[gKSM-ATC26]]、[[FLASH-ATC26]]）、GPU-initiated NVMe I/O（[[ShaperIO-ATC26]]）、`pyNVML`/MPS 能耗控制（[[Festina-ATC26]]）及 TLS 远程证明代理（[[Janus-ATC26]]）补齐系统层能力。
4. **冷启动剖析与生产栈基线对标**：深度解剖 vLLM V1 启动关键路径中的编译与 [[CUDA-Graph]] 瓶颈（[[IgniteServe-ATC26]]），或将 `vLLM (FCFS)`、`vLLM Production Stack + LMCache` 与 `vLLM disaggregated encoder` 作为核心性能对标基线（[[Feather-ATC26]]、[[CacheSched-ATC26]]、[[RPS-Serve-ATC26]]）。

---

## 二、ATC 2026 论文全景交互表

| 论文 | vLLM 版本 / 组件 | 集成与交互方式 | 关键发现或量化结果 |
|---|---|---|---|
| [[TensorBridge-ATC26]] | v0.20.2 GEMM 后端 | 接入编码域 FPMA 反量化桥接内核，将 NVFP4 权重衔接 Hopper FP8 `WGMMA` | 离线服务吞吐较 BF16 提升 1.64×、较 W4A8 提升 1.13×、较 NVFP4A16 Marlin 提升 1.35× |
| [[JetFire-ATC26]] | Decode 注意力与 PagedAttention 管理器 | 扩展为索引对齐的 GPU 低精度（K3V2/K4V4）与 Host 全精度双分页 KV 池，以微批替代通用 chunked prefill | 同框架内较 TurboQuant 加速 1.3×–3.0×，Llama-3.3-70B 可在 2×H100 上跑通 128k 推理 |
| [[HACK-ATC26]] | FlashAttention-2 Triton 后端与分离传输 | 修改 `attn_prefill`/`attn_decode` 融合内核并补全以太网分离式 KV 传输，实现 INT2 同态矩阵乘 | Llama-3.1 70B 上平均 JCT 较 BF16 降 59.3%–70.9%，Decode 峰值显存从 65.3%–93.7% 降至 51.4%–63.0% |
| [[AgentMesh-ATC26]] | v0.13.0 自定义 KV Connector | 实现 Branch-Parallel Attention 与低于 1 ms 的 RoPE 原地旋转位置重对齐 | Deep Research 平均耗时降 40.6%–62.4%，SWE-bench Lite 解题数（77）与 `OpenCode + vLLM` 基线（78）持平 |
| [[TwinCache-ATC26]] | v0.15.1 服务底座 | 将优先级增量重排与 [[Chunked-Prefill]] 重叠（`StartChunkedPrefill` + `InvalidateErrorKVCache` 回滚） | 稳态下相对标准 vLLM RAG 最高提升 **2.44×** 服务吞吐 |
| [[Feather-ATC26]] | 调度层插件与对比基线 | 替代块表前缀树（`RadixTree`）与 FCFS，接入 $O(\log W)$ CHT 与 UCB Bandit 决策 | 100 req/s 下吞吐达 `vLLM (FCFS)` 的 **4×**（100 前缀组下 **10×**、LongChat 13B 最高 **22×**） |
| [[RPS-Serve-ATC26]] | v0.21.1（V1 引擎） | 通过调度分值接入 Sand/Pebbles/Rocks 队列，复用重计算抢占与 Chunked Prefill 穿插，并复现分离 encoder 基线 | 相比全卡 TP vLLM 降低归一化延迟 5%–30%（GPU 空闲率 1%–15%），消除多模态队头阻塞 |
| [[KVLite-ATC26]] | PagedAttention 运行时 | 实现约 3K 行原型，扩展 `store`/`evict`/`fetch`/`partial_prefill` 层粒度卸载与部分预填充原语 | 克服严格前缀缓存失配，TTFT 较 Full Prefill 降 2.1×–3.9×、SLO 吞吐升 2.3×–4.6× |
| [[FlashCodec-ATC26]] | 4×A100 PD 分离 MLLM 底座 | 将 Qwen2.5-VL-32B 默认视频解码器替换为异构 GOP 级 `AsyncOmniDecoder` | 0.3 req/s 下 P90/P99 TTFT 降低 4.9–7.7×，可支撑最高 **7.1×** 更严格的 TTFT SLO |
| [[CacheSched-ATC26]] | Production Stack + LMCache | 作为分级前缀缓存主对比基线参与单节点 L40S PCIe 评估 | CacheSched 在多轮对话与 ShareGPT4 上分别快于该基线最高 **3.16×** 与 **2.55×** |
| [[ATP-ATC26]] | 底层执行实例池 | 之上构建约 3000 行 Python 全局调度器管理固定 TP 异构池与无迁移排空切换 | 单请求决策耗时 94–310 µs，实现 `DistServe` 的 **2.07×** 与 `LoongServe` 的 **2.27×** Goodput |
| [[ELDR-ATC26]] | v0.21.0rc1 + ROCm 7.2 + [[NIXL]] | 约 2,000 行 Python 扩展 Prefill 钩子、与 KV 块共索引的 `int8` 签名缓存及均衡聚类路由器 | MI300X 8P16D 上相对 RR 降低 P50 TPOT 5.4%–14.5%（峰值 17.8%），签名内存占 KV Cache 不足 1% |
| [[InfiniLoRA-ATC26]] | 无 LoRA 状态基座实例 | 剥离 MoE 专家 FFN LoRA 至 $EP_x\text{--}PP_y$ LoRA Server，经 IBGDA Push RDMA 流水线协同 | 较集成于 vLLM 的 `S-LoRA` 平均提升可服务请求率 **3.05×**、SLO 达标率提升 **54.0%** |
| [[Axon-ATC26]] | 分布式多实例扩展 | 约 14K 行扩展 `session_id` 全局 KV 管理、ZMQ 控制面与 NCCL/RDMA AQCP 原语 | TTFT 容量上限较最佳基线推高 1.67×–2.25×，KV 命中率较单实例 vLLM 提升近 20%（7B/13B）与 9.5%（72B） |
| [[IgniteServe-ATC26]] | v0.9.2（V1 引擎） | 约 4k 行重构启动流为状态感知 DAG，实现双元数据并行编译与热点 CUDA Graph 适配 | 全冷态启动平均降 **69.3%**、缓存驻留启动降 **56%**，突发负载 P99 TTFT 平均降 **69%** |
| [[CacheFS-ATC26]] | FUSE 无修改加载 | 通过 `go-fuse` 挂载只读权重，利用启动与 CUDA 初始化 30–60 s 空窗执行主动 `preload` | 主动 `preload` 使读取耗时降 7%–41%（均值 27%）；大规模突发扩容较 NFS/对象存储快 44×–56× |
| [[gKSM-ATC26]] | 驱动层零修改拦截 | 拦截 CUDA 分配/拷贝并结合 UVM 缺页实现 2 MB 物理页去重与 COW | 单卡 A100 混部 4 个 Llama3-8B 实例时吞吐达原生 offload 的 **2.05×–2.15×**，5 实例避免 OOM |
| [[ShaperIO-ATC26]] | KV-Cache SSD Offload 场景 | 替换 [[BaM]] 作为底层 GPU-initiated NVMe I/O 栈，抑制并发写入引起的 SSD 碎片化 | ShareGPT 长上下文下相比 BaM 在 Llama-3.1-8B 提速 **1.58×**、Qwen3-14B 提速 **2.54×** |
| [[Festina-ATC26]] | 底层引擎（PagedAttention/FlashAttention） | 约 2,800 行依托 `asyncio`、`pyNVML` 与 CUDA MPS 实现两层能耗感知分发与联合调频 | 跨模型频率偏斜（EWR）降低逾 85%，基线相对功耗最高达 Festina 的 1.30×–1.56× |
| [[Janus-ATC26]] | H100 TEE 机密推理负载 | 在 SEV-SNP + H100 机密 GPU 上部署 Llama-3.1-8B-Instruct 评估安全负载均衡 | `JANUS-proxy` 模式 TTFT（156 ms）与原生 TLS 持平，`JANUS-redirection` 为 285 ms |
| [[FLASH-ATC26]] | v0.8.5（`AsyncLLMEngine`） | 结合 UVM 写错误追踪 2 MB 脏页并复用 PagedAttention 连续分配，恢复时重注入 block table | 平均 stop-and-copy 停顿降至 **1.2 s**（较 PhOS 降 9.4×），在推理负载下维持稳定延迟表现 |
| [[WorkflowPage-ATC26]] | 端云推理后端 | 部署端侧 Qwen3-1.7B / 4-bit Qwen3-4B、云侧 Qwen3-32B 与共享 Qwen3-Embedding-0.6B | 支撑自进化工作流分页记忆系统，端云协同准确率提升最高 12.74%、平均延迟降低最高 37.29% |
| [[FlexMARL-ATC26]] | v0.9.1 Rollout 引擎 | 在 48 节点 Ascend NPU 集群中承担依赖并行采样与基于 D2D 权重同步的跨 Agent 实例迁移 | 端到端 MARL 训练较 `MAS-RL` 加速 4.5×–7.3×、较 `MARTI` 平均加速 1.4× |

---

## 三、在 OSDI 2026 论文中的角色总览

| 论文 | 与 vLLM 的关系 | 涉及版本 / 组件 | 关键量化结果 |
|---|---|---|---|
| [[EcoServe-OSDI26\|EcoServe]] | **NoDG 代表基线 + macro instance 内的单机运行时底座** | vLLM 0.7.3（单机执行），跨设备用 Ray | L20 以太网 32 卡上 P90 goodput 超 vLLM **2.01×**（吞吐口径 1.96×）、H100 上 **1.34×**；SLO 收紧到 (1 s,50 ms) 时 vLLM P99 吞吐 16→**6.4 rps（−60.0%）** |
| [[Hwang-PipelineServing-OSDI26\|Hwang]] | TP 路线的默认实现，且是「请求归属终身固定」的批判对象 | PCIe 4.0、4×A100 | 真实 AzureConv trace 上 **TP（vLLM 式）SLO 达成率仅 1.9%**，离线搜出的 PP_static 达 **92.5%**；但按 MLPerf 预算 TP 仍可支撑比 PP 高约 **1.2×** 的请求率 |
| [[ECHO-OSDI26\|ECHO]] | 纯 TP 基线，亦是被 MLA 显存布局反噬的对象 | vLLM v0.11.1 TP8（**不支持 DP+TP 组合**） | 最大吞吐 ECHO 超 vLLM **4.1×**；vLLM 因 MLA 的 KV 无法按 TP 切分，8 卡总池仅 **180K token**、有效批约 **1.5** |
| [[Strata-OSDI26\|Strata]] | 分层 KV 缓存基线 | vLLM v0.8.5 + LMCache v0.2.1，页 32 | 同 TTFT 下吞吐超 vLLM-LMCache **2.6×/2.1×/5×**（8B/14B/70B）；页 1→512 使平均 TTFT 涨 **2×**、P90 涨 2.9× |
| [[DirectKV-OSDI26\|DirectKV]] | 上游 KV allocator 的整合目标；swap 式卸载的代表 | 不改调度，只替换 attention 执行路径 | HBM 常驻（SGLang/vLLM 式）平均 **92 GB** vs DirectKV **47 GB**（−43%）；swap 的 `cudaMemcpyAsync` 地址变化会**强制 CUDA Graph 重捕获** |
| [[Prism-OSDI26\|Prism]] | 生态被「下沉改造」的直接证据 | 原版 MuxServe 构建于 vLLM 且只支持 Llama-2，Prism 后端改为 SGLang | 用 `kvcached` 把 MuxServe 迁到 SGLang（MuxServe++）后性能相当或更好（表 2）；58 模型/32×H100 上 Prism 用 **16 卡**达 99% TTFT，MuxServe++ 需 32 卡 |
| [[BatchGen-OSDI26\|BatchGen]] | 「延迟优先 + 一次前向原子」执行模型的同罪基线 | vLLM v0.11.2 | 128×H20 上 BatchGen 超 SGLang-Optimized **2.2–2.3×**；即便相对 TensorRT-LLM 仍优 **10%**，说明协程调度的收益与 kernel 优化**正交** |
| [[Zhang-SimpleScheduler-OSDI26\|LMETRIC]] | 生产调度器基线 + router 重实现对象 | vLLM-v1 v0.12.0（含 chunked prefill），16×H20 | LMETRIC 相对 vLLM 平均 TTFT 降 **92%**、TPOT 降 **24%**；**仅给 vLLM 加 KV 感知**即 TTFT −84%、TPOT −17%；但在 BAILIAN 一个 thinking 热点窗口内 LMETRIC **反输给 vLLM** |
| [[MPK-OSDI26\|MPK]] | 直接对标基线，且被视为「CPU 侧调度」范式的代表 | FlashInfer/FlashAttention + cuBLAS/CUTLASS，开 paged attention 与 continuous batching | Qwen3-8B/A100 每 token 解码 **14.5 ms → 12.5 ms**（按 16 GB/1.6 TB/s 估算的硬件下界约 10 ms）；8 卡相对 SGLang/vLLM **1.1–1.4×** |
| [[MoonBright-OSDI26\|MoonBright]] | PagedAttention「软件分页」路线的正面竞争对象 | block table 元数据在 CPU 上 `deepcopy` | beam width 2/4 时每请求 **452/780 次 fork**；batch 128 下吞吐 **2.5×（w=2）/3.6×（w=4）** |
| [[UEP-OSDI26\|UEP]] | EP 通信后端的 drop-in 接入面（非基线） | 以 20.8K 行 C++ 扩展 DeepEP，API 兼容 | 可 drop-in 接入 vLLM/SGLang/Megatron-LM；SGLang 实测 CPU 利用率仅由 8% 升至 22% |
| [[StriaTrace-OSDI26\|StriaTrace]] | 被观测的生产服务栈 | vLLM EngineCore / GPUWorker 分层与异步调度 | 单推理步 **10,000+ 次函数调用**；粗粒度插桩把点从 O(1000) 降到 **O(10)**、不到总函数 1%；内置 OpenTelemetry 导出因 GIL 争抢阻塞可 **>100 ms** |
| RL 后训练族：[[Seer-OSDI26\|Seer]]、[[RLinf-OSDI26\|RLinf]]、[[RollArt-OSDI26\|RollArt]]、[[DynaRL-OSDI26\|DynaRL]]、[[Weave-OSDI26\|Weave]] | **rollout 引擎**（vLLM 0.8.4 及内部衍生版，prefix caching 与 CUDA graphs 常开） | `max_running_requests`、KV 驱逐语义 | RollArt 以 vLLM 0.8.4 rollout + Mooncake 0.3.7 做跨集群权重中转，隐藏 **67–78%** 拉取开销、暴露开销 38.6–157.0 s → ≤**9.6 s**、端到端 1.10–1.16×；RLinf 中 rollout 与训练争显存迫使 `max_running_requests` 从 256 下调 |
| [[Kairox-OSDI26\|Kairox]]、[[Murakkab-OSDI26\|Murakkab]] | 语义边界与云端参照系 | — | Kairox 指出 vLLM/Mooncake 假设**基座模型全量驻留 GPU**，不适用于消费级神经元级 offload；Murakkab 用 vLLM v0.9 承载全部自托管模型 |

---

## 四、跨论文技术主题与结构性局限剖析

尽管 vLLM 已成为系统研究的基础设施共识，ATC 2026 的多篇论文从不同切面暴露了其默认机制在新型工作负载与大规模集群下的结构性局限：

### 1. 前缀缓存、批处理与非前缀复用的冲突
- **树遍历 CPU 开销与 L2 局部性破坏**：[[Feather-ATC26]] 实测表明，在 2K 请求、10K 前缀条件下，基于块表的 `vLLM RadixTree` CPU 调度耗时达 62.95 s（占 GPU 执行时间 45.2%）；同时 `vLLM (FCFS)` 只要在同质批中混入单条异构前缀请求（$f=0.002$），就会破坏 GPU L2 Cache 空间/时间局部性使 Decode 吞吐骤降近 2 倍。
- **位置强绑定与单机边界**：[[KVLite-ATC26]] 指出 vLLM 的严格位置前缀匹配无法处理多智能体下游将上游输出拼接在不同系统提示词之后的跨段复用；[[Axon-ATC26]] 则在企业编码智能体轨迹中发现约 65% 的会话跨越超过 5 个实例，单实例前缀缓存导致大量跨实例 KV 碎片浪费；在主机 DRAM 分级缓存方面，[[CacheSched-ATC26]] 也证明 `vLLM Production Stack + LMCache` 缺乏传输预算与成本感知路由能力。

### 2. 冷启动优化阶段与权重加载空窗
- **编译与 CUDA Graph 主导冷启动**：[[IgniteServe-ATC26]] 对启用编译与 67 个 CUDA Graph 预捕获的 [[vLLM]] V1（`v0.9.2`）剖析发现，模型编译（平均占优化阶段 75.0%）与 CUDA Graph 捕获（16.9%）等推理优化阶段已占全冷启动延迟的 48.6%–83.7%（例如 Qwen3-14B 上合计占 70.3%），且各阶段间存在非必要的代码串行屏障。
- **权重 I/O 与主机内存争用**：[[CacheFS-ATC26]] 利用了 vLLM 在启动与 CUDA 初始化期间 30–60 s 的 I/O 空窗执行主动权重预加载，但也指出在长上下文负载下，权重缓存系统与 vLLM 的 CPU KV-Cache Offload 会争夺同一块宿主机 DRAM，目前仍缺乏动态协同配额机制。

### 3. 多模态与智能体流水线的端到端耦合瓶颈
- **前置编码与视频解码阻塞**：[[RPS-Serve-ATC26]] 指出全卡 TP 的 vLLM 默认 FCFS 会在图像/视频与短文本混部时引发严重队头阻塞，而复用其默认重计算抢占机制压低轻量请求延迟时，又会推高被抢占长请求（Rocks/Pebbles）的尾部 TPOT；[[FlashCodec-ATC26]] 实证在 vLLM 服务 Qwen2.5-VL-32B 时，默认单视频解码占 TTFT 的 53.7%–63.6%，且与共置推理产生 2.4×–3.1× 的 SM 与带宽干扰。
- **智能体分支串行等待与 RAG 重排阻塞**：[[AgentMesh-ATC26]] 通过自定义 KV Connector 解耦多智能体并发分支的 Prefill 阻塞；[[TwinCache-ATC26]] 则依赖 vLLM 的 [[Chunked-Prefill]] 接口在重排未全完成前提前启动预填充，但仍需主动回滚接口处理低概率的头部证据推翻。

### 4. 多租户资源共享、MoE 与跨节点分离扩展
- **显存冗余与 MoE LoRA 紧耦合**：[[gKSM-ATC26]] 揭示单卡混部多个独立 vLLM 实例时，模型权重长期主导显存占用，仅 4 个 Llama3-8B 实例便会触发原生 vLLM 退化至 CPU offloading 甚至在 5 实例 OOM；[[InfiniLoRA-ATC26]] 则指出将多租户 MoE LoRA 紧耦合在 vLLM 实例内会因单适配器膨胀（Qwen3-30B-A3B 达 6.18 GB）导致缓存溢出与有效批大小萎缩。
- **分离式架构下的粒度与网络瓶颈**：[[ATP-ATC26]] 绕过运行期重组 TP 通信域的高代价，在调度层协调固定 TP 的异构 vLLM 实例池；[[ELDR-ATC26]] 补齐了 vLLM 在 PD 分离式 MoE 服务中 Decode 路由缺乏专家局部性感知的问题；[[HACK-ATC26]] 则针对低带宽云实例（10–50 Gbps）扩展其分离式 KV 传输与同态压缩计算，同时缓解了 Decode 阶段 HBM 显存与访存瓶颈。
- **SSD 卸载碎片与高能效控制缺失**：[[ShaperIO-ATC26]] 展示了 vLLM KV-Cache NVMe 卸载在高并发写交织下的 FTL 碎片退化；[[Festina-ATC26]] 指出依赖默认硬件频率调控会使多模型共置下的推理系统产生显著的频率偏斜与高功耗浪费。

### 5. 执行模型与放置粒度：ATC 的「改调度器」被 OSDI 的「换执行模型」包夹

ATC 2026 的主流范式是在 vLLM 内部注入或替换调度策略（[[Feather-ATC26]]、[[HYPIC-ATC26]]、[[TwinCache-ATC26]]、[[RPS-Serve-ATC26]]），单点收益普遍在 2–4×。OSDI 2026 从三条互不重叠的路径否定了「继续在 vLLM 调度器内部加策略」这一前提：

- **下沉到 GPU runtime**：[[Prism-OSDI26]] 把显存管理放到引擎与驱动之间（`kvcached`），权重与 KV 可跨模型互相挪用，集成只需 **22 行**（§5.2、§7），并顺手把 MuxServe 从 vLLM 移植到 SGLang。
- **上移到编译期与 GPU 常驻调度**：[[MPK-OSDI26]] 把 continuous batching 与 paged attention 搬进 mega-kernel，用一个 task 完成「移除完成请求、接纳新请求、更新 KV 元数据」，消掉 host–device 同步（14.5 → 12.5 ms）。
- **直接替换执行模型**：[[BatchGen-OSDI26]] 把 vLLM/SGLang/TensorRT-LLM 归为「序列静态绑定固定 GPU + 一次前向原子」的继承性错误，改用序列协程后在 128 卡上取得 2.2–2.3×。

**反向证据**：[[StriaTrace-OSDI26]] 恰恰依赖 vLLM 的 CPU 侧分层（EngineCore ↔ GPUWorker ↔ 前端）来定位关键同步点，把插桩点从 O(1000) 降到 O(10)。被 MPK/BatchGen 判为性能税的结构，同时是可运维性的唯一锚点——这是本届会议内未被调和的张力。

### 6. KV 归属：四条互斥路线共用同一个基线

OSDI 2026 在「KV 该放在哪」上同时给出四条互斥答案，共同参照点都是 vLLM 式「KV 常驻 HBM 的 NoDG 实例」：

| 路线 | 代表 | 相对 vLLM 的量级 | 失效条件 |
|---|---|---|---|
| 不搬（分时扮演 P/D） | [[EcoServe-OSDI26]] | P90 goodput **2.01×**（L20 以太网）/ **1.34×**（H100 IB） | 超大模型或极紧 SLO；作者自述甜区仅 30B–130B |
| 搬到 CPU 但零拷贝 | [[DirectKV-OSDI26]] | 显存 −**43%**，延迟 1.55–3.95 s → **0.75 s** | 纯 PCIe 上「只是容量扩展机制」；MLA/稀疏注意力需重写 tiling |
| 搬到 host + graph 化 + 无损预取 | [[ECHO-OSDI26]] | **2.15×**（vs SGLang）/ **4.1×**（vs vLLM） | GPU 池命中率 0.97–0.99 时预取只值 4% |
| 分层缓存 + 带宽感知调度 | [[Strata-OSDI26]] | **2.6×/2.1×/5×**（同 TTFT 吞吐） | 仅在 prefill 主导时成立（ReviewMT 上 8B 降到 1.7×） |

量级差异几乎完全由**互联带宽**决定：EcoServe 在 10 Gbps 以太网得 2.01×、在 8×400 Gbps IB + NVLink 只 1.34×；DirectKV 在 NVLink-C2C 上比 PCIe 快最多 4.2×。因此 vLLM 的「KV 全在 HBM」不是缺陷而是**硬件前提**，OSDI 2026 的价值在于把这个前提显式化成一张决策表。

### 7. 调度智能的边际收益衰减（对 ATC 2026 的一处反证）

ATC 2026 的显学是「更精细的建模」：性能模型驱动的批匹配（[[CacheSched-ATC26]]）、$O(\log W)$ 哈希前缀树（[[Feather-ATC26]]）、模拟器辅助放置（[[ATP-ATC26]]）。OSDI 2026 给出两条反证：[[Zhang-SimpleScheduler-OSDI26|LMETRIC]] 用 4 行乘法取代全部超参调优，并指出把一个为 Qwen2-7B 调好的模拟器直接用于 Qwen3-30B，TTFT/TPOT 尾延迟相差 **75.6%/79.7%**；[[Prism-OSDI26]] 把 $N^M$ 量级的联合优化收敛成单一标量 **KVPR**。但两者都有硬边界：LMETRIC 只在**同构单模型单集群**成立，且在 BAILIAN 一个 thinking 热点窗口内反输给 vLLM；Prism 的跨节点迁移只能退化为「驱逐+重激活」。分歧点不在算法优劣，而在**部署异构度的假设**。

### 8. 生产化门槛：CUDA Graph 从「成本」升级为「可行性前提」

ATC 2026 把 CUDA Graph 当作启动成本（[[IgniteServe-ATC26]]：V1 全冷启动中编译与 graph 捕获占优化阶段 48.6%–83.7%）。OSDI 2026 把它升级为系统是否可行的判据：[[ECHO-OSDI26]] 指出 SGLang allocator 的动态 slicing 使**整条解码路径无法进图**，[[DirectKV-OSDI26]] 指出 swap 式 memcpy 的地址变化会强制重捕获，[[MPK-OSDI26]] 则以按 batch size 2 的幂预生成多张 tGraph 规避。换言之，引擎的可扩展面不只取决于调度接口，还取决于**其显存分配器能否被图捕获**。

---

## 五、关联概念与脉络

- **OSDI 2026 直接交互**：[[EcoServe-OSDI26]]、[[ECHO-OSDI26]]、[[Strata-OSDI26]]、[[DirectKV-OSDI26]]、[[Prism-OSDI26]]、[[BatchGen-OSDI26]]、[[Hwang-PipelineServing-OSDI26]]、[[Zhang-SimpleScheduler-OSDI26]]、[[MPK-OSDI26]]、[[MoonBright-OSDI26]]、[[StriaTrace-OSDI26]]、[[UEP-OSDI26]]
- **核心技术概念**：[[LLM-Serving]]、[[KV-Cache]]、[[Prefix-Caching]]、[[Chunked-Prefill]]、[[Disaggregated-Serving]]、[[GPU-Memory-Management]]、[[CUDA-Graph]]、[[Quantization]]、[[MoE]]、[[Long-Context-Inference]]、[[Memory-Tiering]]
- **新兴交叉领域**：[[AI-Agent-Systems]]、[[RAG]]、[[Serverless-Computing]]、[[Confidential-Computing]]、[[Snapshot-Restore]]、[[LLM-RL-Training]]、[[RDMA]]
