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

## 三、跨论文技术主题与结构性局限剖析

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

---

## 四、关联概念与脉络

- **核心技术概念**：[[LLM-Serving]]、[[KV-Cache]]、[[Prefix-Caching]]、[[Chunked-Prefill]]、[[Disaggregated-Serving]]、[[GPU-Memory-Management]]、[[CUDA-Graph]]、[[Quantization]]、[[MoE]]、[[Long-Context-Inference]]、[[Memory-Tiering]]
- **新兴交叉领域**：[[AI-Agent-Systems]]、[[RAG]]、[[Serverless-Computing]]、[[Confidential-Computing]]、[[Snapshot-Restore]]、[[LLM-RL-Training]]、[[RDMA]]
