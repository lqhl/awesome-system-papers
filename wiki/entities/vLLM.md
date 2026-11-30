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

在 **MLSys 2026** 的 26 篇论文页中，vLLM 的角色再换了一次：它不再是「被注入策略的宿主」，而是**被测量、被自动化配置、被当作对照组的上界**。[[Breaking-the-Ice-MLSys26|Breaking the Ice]] 把启动拆成六步逐点剖析，[[SpecDecode-Bench-MLSys26|SpecDecode-Bench]] 在未改动的生产配置上量化投机解码的真实上限，[[OPTIKIT-MLSys26|OPTIKIT]] 把量化与部署参数交给自动搜索，[[Charon-MLSys26|Charon]] 用它反向校准模拟器的 decode 误差。与此同时，仍有工作选择在它内部改（[[Stream2LLM-MLSys26|Stream2LLM]] 只改调度器与 KV 管理器就得 11×，[[SpanQuery-MLSys26|SpanQuery]] 只改 492 行就解开位置绑定），但这类改造的收益与失效边界在 MLSys 2026 被第一次写得同样清楚。

在 **OSDI 2026** 的 22 篇论文页（共 23 处 `[[vLLM]]` 引用，含 1 处概念页链接）中，vLLM 的角色发生了一次不易察觉但重要的迁移：它依然是最常见的基线（NoDG 共置的默认代表、纯 TP 的性能上界、纯负载均衡调度的代名词），但**不再是主要的改造宿主**——ATC 2026 时期「在 vLLM 调度器内注入策略」的主流范式，在 OSDI 2026 被三条外力包夹：下沉到 GPU runtime 的 shim（[[Prism-OSDI26|Prism]] 的 `kvcached`，在 SGLang 上只需 22 行）、上移到编译期与 GPU 常驻调度（[[MPK-OSDI26|MPK]]）、以及直接替换执行模型（[[BatchGen-OSDI26|BatchGen]] 的序列协程）。与此同时，vLLM 在 **RL 后训练 rollout** 场景获得了新的规模化角色（[[Seer-OSDI26|Seer]]、[[RLinf-OSDI26|RLinf]]、[[RollArt-OSDI26|RollArt]]、[[DynaRL-OSDI26|DynaRL]]、[[Weave-OSDI26|Weave]]）。

---

## 一、五类交互模式：从算子插件到被测量对象

综合 ATC 2026 的 23 篇与 MLSys 2026 的 26 篇论文，研究者与系统工程师对 vLLM 的使用和演进呈现五类模式。前四类在 ATC 2026 已定型，第五类是 MLSys 2026 新增出来的：vLLM 不再只被改造，也被告知它的默认值到底值多少。

1. **核心模块可插拔扩展（算子、注意力与 KV Connector）**：借助 vLLM 模块化的 Attention/GEMM 后端接口与 KV 传输连接器，研究工作在不重写整体服务框架的情况下替换底层计算与显存布局（如 [[TensorBridge-ATC26]]、[[JetFire-ATC26]]、[[HACK-ATC26]]、[[AgentMesh-ATC26]]、[[ELDR-ATC26]]）。
2. **调度与控制面重构（V1 引擎与跨实例编排）**：在单机 V1 调度器内注入模态感知或前缀同质性感知策略（[[RPS-Serve-ATC26]]、[[Feather-ATC26]]、[[TwinCache-ATC26]]），或在多个独立 vLLM 实例之上构建跨节点全局控制面以应对 PD 分离、智能体长上下文或后训练 Rollout（[[ATP-ATC26]]、[[Axon-ATC26]]、[[KVLite-ATC26]]、[[InfiniLoRA-ATC26]]、[[FlexMARL-ATC26]]）。
3. **无侵入基础设施层协同（系统调用、驱动与存储拦截）**：将 vLLM 视为不可修改或仅需极少适配的黑盒上层负载，通过 FUSE 文件系统（[[CacheFS-ATC26]]）、CUDA 驱动/UVM 钩子（[[gKSM-ATC26]]、[[FLASH-ATC26]]）、GPU-initiated NVMe I/O（[[ShaperIO-ATC26]]）、`pyNVML`/MPS 能耗控制（[[Festina-ATC26]]）及 TLS 远程证明代理（[[Janus-ATC26]]）补齐系统层能力。
4. **冷启动剖析与生产栈基线对标**：深度解剖 vLLM V1 启动关键路径中的编译与 [[CUDA-Graph]] 瓶颈（[[IgniteServe-ATC26]]、[[Breaking-the-Ice-MLSys26|Breaking the Ice]]），或将 `vLLM (FCFS)`、`vLLM Production Stack + LMCache` 与 `vLLM disaggregated encoder` 作为核心性能对标基线（[[Feather-ATC26]]、[[CacheSched-ATC26]]、[[RPS-Serve-ATC26]]）。
5. **被测量与被自动化配置**：把 vLLM 当成需要先量清楚、再交给搜索器优化的对象——逐步骤的启动延迟模型（[[Breaking-the-Ice-MLSys26|Breaking the Ice]]）、投机解码在生产 batch 下的真实加速（[[SpecDecode-Bench-MLSys26|SpecDecode-Bench]]）、基础设施变更后的功能翻转率（[[DriftBench-MLSys26|DriftBench]]），以及把量化方案与部署参数联合搜索的自动流水线（[[OPTIKIT-MLSys26|OPTIKIT]]）。这一类的产出不是更快的引擎，而是**关于引擎的数字**，且这些数字普遍低于论文与厂商给出的上限。

**NSDI 2026 把这五种模式收敛回前两类，并且批判口径变了一次**：[[Agentix-NSDI26]]（v0.6.1，约 5K 行）、[[Libra-NSDI26]]（v0.7.2，约 4K 行）、[[JITServe-NSDI26]]（约 2.8K 行）依旧在调度器内改，但都不再拿裸 vLLM 当分母——Agentix 自报相对 `vLLM-opt` **2×**、相对 MLFQ **1.5×**（裸 vLLM 的 8× 里混着前缀缓存），JITServe 把 `Autellix`/`LTR`/`Sarathi-Serve` 当主基线，Libra 同时对标 chunked-prefill 共存式与 PD 分离式。这是对 MLSys 2026 「把基线能力缺口与算法收益拆开」那条要求的直接回应。另外两类交互出现了新的形态：[[HydraServe-NSDI26]] 在 vLLM 上改约 3200 行，但改的**不是调度而是初始化流程**（延后 CPU KV swap 空间分配、用中间结果尺寸直接算空闲显存以跳过在线 profiling、用参数管理器的 GPU 张量覆盖元数据）并把 PP 当启动加速手段；[[Cortex-NSDI26]] 则在 tool call 出口拦截，把 vLLM 当作“模型侧的尾巴”。

---

## 二、按改动位置分层的交互全景表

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
| [[ELDR-ATC26]] | v0.21.0rc1 + ROCm 7.2 + NIXL | 约 2,000 行 Python 扩展 Prefill 钩子、与 KV 块共索引的 `int8` 签名缓存及均衡聚类路由器 | MI300X 8P16D 上相对 RR 降低 P50 TPOT 5.4%–14.5%（峰值 17.8%），签名内存占 KV Cache 不足 1% |
| [[InfiniLoRA-ATC26]] | 无 LoRA 状态基座实例 | 剥离 MoE 专家 FFN LoRA 至 $EP_x\text{--}PP_y$ LoRA Server，经 IBGDA Push RDMA 流水线协同 | 较集成于 vLLM 的 `S-LoRA` 平均提升可服务请求率 **3.05×**、SLO 达标率提升 **54.0%** |
| [[Axon-ATC26]] | 分布式多实例扩展 | 约 14K 行扩展 `session_id` 全局 KV 管理、ZMQ 控制面与 NCCL/RDMA AQCP 原语 | TTFT 容量上限较最佳基线推高 1.67×–2.25×，KV 命中率较单实例 vLLM 提升近 20%（7B/13B）与 9.5%（72B） |
| [[IgniteServe-ATC26]] | v0.9.2（V1 引擎） | 约 4k 行重构启动流为状态感知 DAG，实现双元数据并行编译与热点 CUDA Graph 适配 | 全冷态启动平均降 **69.3%**、缓存驻留启动降 **56%**，突发负载 P99 TTFT 平均降 **69%** |
| [[CacheFS-ATC26]] | FUSE 无修改加载 | 通过 `go-fuse` 挂载只读权重，利用启动与 CUDA 初始化 30–60 s 空窗执行主动 `preload` | 主动 `preload` 使读取耗时降 7%–41%（均值 27%）；大规模突发扩容较 NFS/对象存储快 44×–56× |
| [[gKSM-ATC26]] | 驱动层零修改拦截 | 拦截 CUDA 分配/拷贝并结合 UVM 缺页实现 2 MB 物理页去重与 COW | 单卡 A100 混部 4 个 Llama3-8B 实例时吞吐达原生 offload 的 **2.05×–2.15×**，5 实例避免 OOM |
| [[ShaperIO-ATC26]] | KV-Cache SSD Offload 场景 | 替换 BaM 作为底层 GPU-initiated NVMe I/O 栈，抑制并发写入引起的 SSD 碎片化 | ShareGPT 长上下文下相比 BaM 在 Llama-3.1-8B 提速 **1.58×**、Qwen3-14B 提速 **2.54×** |
| [[Festina-ATC26]] | 底层引擎（PagedAttention/FlashAttention） | 约 2,800 行依托 `asyncio`、`pyNVML` 与 CUDA MPS 实现两层能耗感知分发与联合调频 | 跨模型频率偏斜（EWR）降低逾 85%，基线相对功耗最高达 Festina 的 1.30×–1.56× |
| [[Janus-ATC26]] | H100 TEE 机密推理负载 | 在 SEV-SNP + H100 机密 GPU 上部署 Llama-3.1-8B-Instruct 评估安全负载均衡 | `JANUS-proxy` 模式 TTFT（156 ms）与原生 TLS 持平，`JANUS-redirection` 为 285 ms |
| [[FLASH-ATC26]] | v0.8.5（`AsyncLLMEngine`） | 结合 UVM 写错误追踪 2 MB 脏页并复用 PagedAttention 连续分配，恢复时重注入 block table | 平均 stop-and-copy 停顿降至 **1.2 s**（较 PhOS 降 9.4×），在推理负载下维持稳定延迟表现 |
| [[WorkflowPage-ATC26]] | 端云推理后端 | 部署端侧 Qwen3-1.7B / 4-bit Qwen3-4B、云侧 Qwen3-32B 与共享 Qwen3-Embedding-0.6B | 支撑自进化工作流分页记忆系统，端云协同准确率提升最高 12.74%、平均延迟降低最高 37.29% |
| [[FlexMARL-ATC26]] | v0.9.1 Rollout 引擎 | 在 48 节点 Ascend NPU 集群中承担依赖并行采样与基于 D2D 权重同步的跨 Agent 实例迁移 | 端到端 MARL 训练较 `MAS-RL` 加速 4.5×–7.3×、较 `MARTI` 平均加速 1.4× |
| [[BatchLLM-MLSys26\|BatchLLM]] | v0.6.4 `batching` 函数 | 隐式 LRU 前缀缓存换成前缀树上的 DP 化简，调度单位由请求改为前缀组，限流器由「请求数 256」改为 KV 显存 | KV 复用率 40.1% → **85.2%**（前缀 2000/共享度 16）、产业负载 35.8% → **58.1%**；端到端 1.3–10.8× |
| [[BEAM-MLSys26\|BEAM]] | v0.11+，约 1,100 行 | 事件驱动地把 chunk size 与 GPU 频率放进同一个联合搜索，S1 管 TTFT、S2 管 TBT | Llama3.3-70B 能耗降至 vanilla 的 **49%**；SLO 达成率 TTFT 94.9%、TBT 94.5% |
| [[Breaking-the-Ice-MLSys26\|Breaking the Ice]] | V1 引擎，22 个模型 | 启动拆成六步并逐步建解析预测器，不做优化 | 权重加载只占 **7–10%**，torch.compile 与 graph capture 主导；H100 相对 L40S 多数步骤无加速 |
| [[SpecDecode-Bench-MLSys26\|SpecDecode-Bench]] | 生产配置，5 种提议机制 | 在未改动的 vLLM 上测投机解码 | batch 1→128 使 EAGLE 加速从 **1.73× 降到 1.21×**；验证阶段占 42%–95%，系统开销 3%–12% |
| [[Stream2LLM-MLSys26\|Stream2LLM]] | v1 引擎调度器 + GPU/CPU 双块池 | 新增 `is_streaming_prompt` / `is_prompt_update` 三个标志与 LCP 失效 | append 模式 QPS 4.0 时 TTFT 快 **10.8–11.0×**；KV 池打满时默认流式调度的 P99 掉到 **0.19×** |
| [[OPKV-MLSys26\|OPKV]] | v0.7.2 PagedAttention backend | 五个回调的稀疏插件接口 + 每 worker 一个 Sub Block Manager | InfiniGen 上解码吞吐 **+77.39%**（OPT-6.7B）；OmniKV 上 +55.62%，且 GPU 预算更小 |
| [[FlexiCache-MLSys26\|FlexiCache]] | Triton Flash-Decoding 内核 | 按头稳定性只留 top-K 页，块表从 `(B,N)` 扩到 `(B,L,H,N)` | 单请求显存节省趋于 **70%**（20k token 以上）；0.4 req/s 下 TPOT 34.6 对 71.5 |
| [[SpanQuery-MLSys26\|SpanQuery]] | **492 行 / 260,000 行** | 块哈希遇 `(` 暂停累积、遇 `)` 恢复，配 CIDRA 并发重定位 | RAG 用例 TTFT 降 **10–20×**；缓存全未命中时仍因跨度稀疏把 prefill 负载降 **3×** |
| [[DAS-MLSys26\|DAS]] | RL rollout 宿主 | 用历史 rollout 的 suffix tree 做无参 drafter，绕过策略漂移 | rollout 总时间降 **50%+** 而 reward 曲线与 VeRL 基线一致；长度感知预算比无限预算好 **15%** |
| [[OPTIKIT-MLSys26\|OPTIKIT]] | `LLMCompressorBackend` + Ray Tune Tuner | 量化 recipe 与部署参数分阶段自动搜索 | 严格 SLO 下「仅调优」即 **1.33–1.55×**，量化 + 调优端到端 **2× 以上**；此前两类收益常被混报 |
| [[Charon-MLSys26\|Charon]] | vLLM 内推理轨迹作模拟对照 | 算子级混合后端模拟器 | 总体误差 **<5.35%**；TTFT 与 Vidur 都准，TPOT 因小算子误差而偏离 |
| [[TriInfer-MLSys26\|TriInfer]] | vLLM 0.11.0 基线 | 分离 encode/prefill/decode 并做 stage 级批调度 | goodput 超 vLLM **1.2–3.7×**（LLaVA-1.5 / LLaVA-NeXT） |
| [[RaidServe-MLSys26\|RaidServe]] | Standard-TP 基线 | 循环 KV 放置 + Hybrid Attention + 主动 KV 备份 | 相对 Standard TP 吞吐 **1.28×**（LLaMA-70B）；恢复延迟降两个数量级 |
| [[PipelinedSharding-MLSys26\|PipelinedSharding]] | 反面参照（全量驻留 HBM 的假设） | 亚层切分 + CPU offload + 流水化拷贝 | 2 GB 预算下 qwen235b（磁盘 77 GB）仍达 **7.7 TPS**，直接挑战「权重全在显存」这一前提 |
| [[Agentix-NSDI26]] | v0.6.1 调度器 + swap kernel | 改调度器为程序级（PLAS/ATLAS）并把逐块 `cudaMemcpyAsync` 聚成一次连续搬运 | 相对 vLLM **8×**（含缓存收益）、vLLM-opt **2×**、MLFQ **1.5×**；swap 次数最多降 **18×** |
| [[Libra-NSDI26]] | v0.7.2，约 4K 行 | 任意 token 切点（微请求）+ 全局双侧均衡 + chunk 级 append-only 传输 | 相对共存式 goodput **+91%**、相对 PD 分离式 **+61%**；调度开销 <**0.51%** |
| [[JITServe-NSDI26]] | 约 2.8K 行，保留 API 与 chunked prefill | QRF 长度上界 + GMAX 定价式组批 + 按代价抢占 | token goodput 比 LTR **1.3–1.7×**、比 Autellix **5.3–6.1×**；相对 Sarathi 吞吐达 **96–98%** |
| [[HydraServe-NSDI26]] | 初始化流程（约 3200 行改造） | 延后 CPU KV swap 分配、用中间结果尺寸跳过在线 profiling、参数管理器覆盖元数据 + PP 流水拉取与 consolidation | 冷启动相对 serverless vLLM **2.1–4.7×**、SLO 达成率 **1.43–1.74×**；TPOT 仅 +1.06× |
| [[FastServe-NSDI26]] | v0.6.1 基线 | 对照 skip-join MLFQ 与主动 KV 换出 | 自研引擎相对 vLLM 吞吐 **2.1–6.1×**、P95 最多 **8.1×**；作者自述基线为 2023–2024 年状态 |

---

## 三、执行模型与 KV 归属的对照表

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

尽管 vLLM 已成为系统研究的基础设施共识，ATC 2026 与 MLSys 2026 的多篇论文从不同切面暴露了其默认机制在新型工作负载与大规模集群下的结构性局限：

### 1. 前缀缓存、批处理与非前缀复用的冲突
- **隐式 LRU 只对历史负责，不对当前批次负责**：[[BatchLLM-MLSys26|BatchLLM]] 在 vLLM v0.6.4 上量出这条边界——同一个产业数据集，按全局视角算出的最优 token 节省是 **58.1%**，而 vLLM 的隐式前缀缓存只做到 **35.8%**，因为淘汰只看历史、不看这一批里还有谁会复用。它同时指出第二个限流器是**请求数阈值**：vLLM 默认把每个 token-batch 的请求数卡在 256，解码主导的批次凑满 256 个请求时 token 总数还很小，即使显存富余也塞不进 prefill chunk。这与 [[KVLite-ATC26]] 的「位置强绑定」是两个独立的失效面：前者是**时间维度**（复用者尚未到达或已被逐出），后者是**位置维度**（复用者到达了但前缀不匹配）。
- **树遍历 CPU 开销与 L2 局部性破坏**：[[Feather-ATC26]] 实测表明，在 2K 请求、10K 前缀条件下，基于块表的 `vLLM RadixTree` CPU 调度耗时达 62.95 s（占 GPU 执行时间 45.2%）；同时 `vLLM (FCFS)` 只要在同质批中混入单条异构前缀请求（$f=0.002$），就会破坏 GPU L2 Cache 空间/时间局部性使 Decode 吞吐骤降近 2 倍。
- **位置强绑定与单机边界**：[[KVLite-ATC26]] 指出 vLLM 的严格位置前缀匹配无法处理多智能体下游将上游输出拼接在不同系统提示词之后的跨段复用；[[Axon-ATC26]] 则在企业编码智能体轨迹中发现约 65% 的会话跨越超过 5 个实例，单实例前缀缓存导致大量跨实例 KV 碎片浪费；在主机 DRAM 分级缓存方面，[[CacheSched-ATC26]] 也证明 `vLLM Production Stack + LMCache` 缺乏传输预算与成本感知路由能力。

### 2. 冷启动优化阶段与权重加载空窗
- **编译与 CUDA Graph 主导冷启动**：[[IgniteServe-ATC26]] 对启用编译与 67 个 CUDA Graph 预捕获的 [[vLLM]] V1（`v0.9.2`）剖析发现，模型编译（平均占优化阶段 75.0%）与 CUDA Graph 捕获（16.9%）等推理优化阶段已占全冷启动延迟的 48.6%–83.7%（例如 Qwen3-14B 上合计占 70.3%），且各阶段间存在非必要的代码串行屏障。
- **启动的瓶颈是 CPU 而不是 GPU，且各步骤独立可测**：[[Breaking-the-Ice-MLSys26|Breaking the Ice]] 在 22 个模型上把启动拆成六步，结论与 [[IgniteServe-ATC26]] 相互印证但口径不同：H100 相对 L40S 在绝大多数步骤上**无可测加速**（唯一例外是 graph capture 的 1.2×），100 ms 采样的逐核利用率显示全程任意时刻至少一颗核跑满、两颗同时跑满的情形很少，说明启动操作基本是顺序的。它的预测器按步骤各训一个线性回归器再加和，留出模型上 MSE 2.42 s。**与 [[CacheFS-ATC26]] 的口径差异值得标注**：CacheFS 押注启动前 30–60 s 的 I/O 空窗做权重预加载，而 Breaking the Ice 测到权重加载只占总时长 **7–10%**（SSD 强制读只把端到端拖慢 1.04×）——两者并不冲突，因为前者面向远程存储与突发扩容，后者在 Linux buffer cache 预热下测量。
- **权重 I/O 与主机内存争用**：[[CacheFS-ATC26]] 利用了 vLLM 在启动与 CUDA 初始化期间 30–60 s 的 I/O 空窗执行主动权重预加载，但也指出在长上下文负载下，权重缓存系统与 vLLM 的 CPU KV-Cache Offload 会争夺同一块宿主机 DRAM，目前仍缺乏动态协同配额机制。

### 3. 多模态与智能体流水线的端到端耦合瓶颈
- **前置编码与视频解码阻塞**：[[RPS-Serve-ATC26]] 指出全卡 TP 的 vLLM 默认 FCFS 会在图像/视频与短文本混部时引发严重队头阻塞，而复用其默认重计算抢占机制压低轻量请求延迟时，又会推高被抢占长请求（Rocks/Pebbles）的尾部 TPOT；[[FlashCodec-ATC26]] 实证在 vLLM 服务 Qwen2.5-VL-32B 时，默认单视频解码占 TTFT 的 53.7%–63.6%，且与共置推理产生 2.4×–3.1× 的 SM 与带宽干扰。
- **智能体分支串行等待与 RAG 重排阻塞**：[[AgentMesh-ATC26]] 通过自定义 KV Connector 解耦多智能体并发分支的 Prefill 阻塞；[[TwinCache-ATC26]] 则依赖 vLLM 的 [[Chunked-Prefill]] 接口在重排未全完成前提前启动预填充，但仍需主动回滚接口处理低概率的头部证据推翻。
- **「输入在 prefill 开始前已经完整」这一隐含前提被打破**：[[Stream2LLM-MLSys26|Stream2LLM]] 把检索与爬虫的流式到达当成正常形态，发现 vLLM 的默认调度既看不到「chunk 何时到」也看不到「序列是否被更新」，于是一旦上下文在中途变化就只能全量重算。它只改 v1 引擎的调度器与 KV 管理器（给三个新标志加 LCP 失效），在 append 模式下 QPS 4.0 时把 TTFT 压低 **10.8–11.0×**；但也量出了代价：KV 池打满时默认流式调度的 P99 掉到 **0.19×**，即「流式 + 调度不当」比完全不流式更差。
- **多模态的阶段耦合不是调度问题而是「阶段数与实例形态」问题**：[[TriInfer-MLSys26|TriInfer]] 在 vLLM 0.11.0 与 SGLang 0.5.3 的 32 实例 round-robin 上拿到 1.2–3.7× goodput，其消融显示把 hybrid 分离降回三段均分的 E+P+D 就直接从 3.9 掉到 2.6 req/s——收益来自让 encode 拥有独立实例，而不是更细的核内调度。这与 [[RPS-Serve-ATC26]] 在 vLLM 内部消除队头阻塞形成两种规模不同的答案。

### 4. 多租户资源共享、MoE 与跨节点分离扩展
- **显存冗余与 MoE LoRA 紧耦合**：[[gKSM-ATC26]] 揭示单卡混部多个独立 vLLM 实例时，模型权重长期主导显存占用，仅 4 个 Llama3-8B 实例便会触发原生 vLLM 退化至 CPU offloading 甚至在 5 实例 OOM；[[InfiniLoRA-ATC26]] 则指出将多租户 MoE LoRA 紧耦合在 vLLM 实例内会因单适配器膨胀（Qwen3-30B-A3B 达 6.18 GB）导致缓存溢出与有效批大小萎缩。
- **分离式架构下的粒度与网络瓶颈**：[[ATP-ATC26]] 绕过运行期重组 TP 通信域的高代价，在调度层协调固定 TP 的异构 vLLM 实例池；[[ELDR-ATC26]] 补齐了 vLLM 在 PD 分离式 MoE 服务中 Decode 路由缺乏专家局部性感知的问题；[[HACK-ATC26]] 则针对低带宽云实例（10–50 Gbps）扩展其分离式 KV 传输与同态压缩计算，同时缓解了 Decode 阶段 HBM 显存与访存瓶颈。
- **SSD 卸载碎片与高能效控制缺失**：[[ShaperIO-ATC26]] 展示了 vLLM KV-Cache NVMe 卸载在高并发写交织下的 FTL 碎片退化；[[Festina-ATC26]] 指出依赖默认硬件频率调控会使多模型共置下的推理系统产生显著的频率偏斜与高功耗浪费。
- **能耗控制的两个层级：外挂 vs 内联**：[[Festina-ATC26]] 的做法是在 vLLM 之外通过 `pyNVML` 与 MPS 做两层能耗感知分发，仍把调度器当黑盒；[[BEAM-MLSys26|BEAM]] 则把 DVFS 拉进 vLLM 的调度循环，并且只在新 prefill 到达或任意请求完成这两类事件上重新决策（稳态零控制开销）。它的关键论证是 **chunk size 与 microbatch 数对性能与能耗的影响都通过「单次前向 token 数」这一中间量体现**，于是三维联合搜索降成二维。Llama3.3-70B 上只用 vanilla vLLM **49% 的能耗**，相对每 5 秒周期采样的 Window-DVFS 再降 **30%**——两者差别不在 DVFS 本身（单开 DVFS 已到 73%），而在「何时重配」。
- **单卡故障是新的一维失败模式**：[[RaidServe-MLSys26|RaidServe]] 指出 TP 推理中一张卡故障会中断全局，并因均匀分片而迫使全局重算 KV。它的答案是循环 KV 放置（任意连续 n 层总量均衡，相对朴素放置 KV 容量利用率提升约 50%）加 Hybrid Attention，在 LLaMA-3.1-70B 上相对 Standard TP 拿 **1.28×** 吞吐、恢复延迟降两个数量级。这一维度在 ATC 2026 的多租户讨论里完全缺席。

### 5. 执行模型与放置粒度：ATC 的「改调度器」被 OSDI 的「换执行模型」包夹

ATC 2026 的主流范式是在 vLLM 内部注入或替换调度策略（[[Feather-ATC26]]、[[HYPIC-ATC26]]、[[TwinCache-ATC26]]、[[RPS-Serve-ATC26]]），单点收益普遍在 2–4×。OSDI 2026 从三条互不重叠的路径否定了「继续在 vLLM 调度器内部加策略」这一前提：

- **下沉到 GPU runtime**：[[Prism-OSDI26]] 把显存管理放到引擎与驱动之间（`kvcached`），权重与 KV 可跨模型互相挪用，集成只需 **22 行**（§5.2、§7），并顺手把 MuxServe 从 vLLM 移植到 SGLang。
- **上移到编译期与 GPU 常驻调度**：[[MPK-OSDI26]] 把 continuous batching 与 paged attention 搬进 mega-kernel，用一个 task 完成「移除完成请求、接纳新请求、更新 KV 元数据」，消掉 host–device 同步（14.5 → 12.5 ms）。
- **直接替换执行模型**：[[BatchGen-OSDI26]] 把 vLLM/SGLang/TensorRT-LLM 归为「序列静态绑定固定 GPU + 一次前向原子」的继承性错误，改用序列协程后在 128 卡上取得 2.2–2.3×。

**反向证据**：[[StriaTrace-OSDI26]] 恰恰依赖 vLLM 的 CPU 侧分层（EngineCore ↔ GPUWorker ↔ 前端）来定位关键同步点，把插桩点从 O(1000) 降到 O(10)。被 MPK/BatchGen 判为性能税的结构，同时是可运维性的唯一锚点——这是同一批论文内未被调和的张力。

MLSys 2026 补充了两条不在上述三路径内的答案，它们既不换执行模型也不下沉显存，而是换了「谁来改」：

- **把调参从人移到搜索器**：[[OPTIKIT-MLSys26|OPTIKIT]] 不动权重也不动内核，只把量化 recipe 与部署参数（并行度、最大并发、max token batch）交给分阶段 pipeline 自动搜，端到端 2× 以上。它最有价值的输出不是倍数，而是归因：在严格 SLO 下「仅调优」就有 **1.33–1.55×**，说明以往报出的压缩收益里有一部分其实来自部署参数。
- **仍在调度器内部改，但先量清楚边界**：[[Stream2LLM-MLSys26|Stream2LLM]] 的 11× 来自调度器与 KV 管理器，但同一个系统在 KV 池打满时 P99 掉到 0.19×。这与 [[Zhang-SimpleScheduler-OSDI26|LMETRIC]] 的处境同构——调度层改造的收益上限高度依赖内存余量，而不是算法本身。

因此「不要在 vLLM 调度器里加策略」这个结论需要限定：**在内存成为第一约束时**，调度层改造的收益会反向；在内存宽裕且瓶颈是信息缺失（输入未到齐、前缀未识别）时，调度层仍是收益最高的改动点。

NSDI 2026 正好落在后一种情形，并给出了两个“换调度对象而非换执行模型”的样本：[[Agentix-NSDI26]] 把调度单位从请求抬到**程序**（累计服务量做优先级，非透视代理指标），[[Libra-NSDI26]] 把请求切成**微请求**（切点成为连续参数）。两者都没有动 kernel 与执行模型，却分别拿到 2× 与 1.9× 量级——这反向印证了上述限定：当瓶颈是「调度器看不见的信息」（程序边界、可切的 token 位置），在引擎内部加策略仍是性价比最高的改动，而与 [[MPK-OSDI26]]、[[BatchGen-OSDI26]] 那种「调度器本身是性能税」的诊断并不矛盾。

### 6. KV 归属：五条互斥路线共用同一个基线

在「KV 该放在哪」上，已有四条互斥答案与一条粒度更细的新答案，共同参照点都是 vLLM 式「KV 常驻 HBM 的 NoDG 实例」：

| 路线 | 代表 | 相对 vLLM 的量级 | 失效条件 |
|---|---|---|---|
| 不搬（分时扮演 P/D） | [[EcoServe-OSDI26]] | P90 goodput **2.01×**（L20 以太网）/ **1.34×**（H100 IB） | 超大模型或极紧 SLO；作者自述甜区仅 30B–130B |
| 搬到 CPU 但零拷贝 | [[DirectKV-OSDI26]] | 显存 −**43%**，延迟 1.55–3.95 s → **0.75 s** | 纯 PCIe 上「只是容量扩展机制」；MLA/稀疏注意力需重写 tiling |
| 搬到 host + graph 化 + 无损预取 | [[ECHO-OSDI26]] | **2.15×**（vs SGLang）/ **4.1×**（vs vLLM） | GPU 池命中率 0.97–0.99 时预取只值 4% |
| 分层缓存 + 带宽感知调度 | [[Strata-OSDI26]] | **2.6×/2.1×/5×**（同 TTFT 吞吐） | 仅在 prefill 主导时成立（ReviewMT 上 8B 降到 1.7×） |
| 按头/页粒度条件性分层（只动 decode） | [[FlexiCache-MLSys26\|FlexiCache]]、[[OPKV-MLSys26\|OPKV]] | 显存节省趋于 **70%**，TPOT 34.6 对 71.5（0.4 req/s）；插件化稀疏解码 **+77.39%** | 只优化 decode；FlexiCache 需头间稳定性（不稳定头全量留 GPU）；OPKV 在页大小为 8 时吞吐陡降 |
| 分层但不粘性（存算解耦） | [[Symphony-NSDI26]] | TPOT 降 **1.4–1.9×**、TTFT 最高 **2.4×**；并发用户数最高 **8×** | 需应用侧 advisory 提示（三行 JS）；仅 8B/13B、8 卡；无 TP/PP 下的按层淘汰语义 |

前四条的共同前提是「一次搬一整层或一整块」；MLSys 2026 的第五条把这个粒度拆到**头与页**，代价是块表从 `(B,N)` 膨胀到 `(B,L,H,N)`（[[FlexiCache-MLSys26|FlexiCache]] 用脏追踪、物理块复用与自写拷贝内核压回成本），或需要引入带阈值约束的集合覆盖近似与每 worker 一个 Sub Block Manager（[[OPKV-MLSys26|OPKV]]）。换来的好处是 **KV 管理第一次被做成插件而不是伪入式改造**：OPKV 在 vLLM v0.7.2 之上用五个回调（`register` / `preprocess` / `select` / `fetch` 等）接入，把「每个稀疏方法各自改一遍 KV 管理」变成一次性容器。这与 ATC 2026 里 [[DittoCache-ATC26]] 式的整体替换形成对照。

量级差异几乎完全由**互联带宽**决定：EcoServe 在 10 Gbps 以太网得 2.01×、在 8×400 Gbps IB + NVLink 只 1.34×；DirectKV 在 NVLink-C2C 上比 PCIe 快最多 4.2×。因此 vLLM 的「KV 全在 HBM」不是缺陷而是**硬件前提**，OSDI 2026 的价值在于把这个前提显式化成一张决策表。

### 7. 调度智能的边际收益衰减（对 ATC 2026 的一处反证）

ATC 2026 的显学是「更精细的建模」：性能模型驱动的批匹配（[[CacheSched-ATC26]]）、$O(\log W)$ 哈希前缀树（[[Feather-ATC26]]）、模拟器辅助放置（[[ATP-ATC26]]）。OSDI 2026 给出两条反证：[[Zhang-SimpleScheduler-OSDI26|LMETRIC]] 用 4 行乘法取代全部超参调优，并指出把一个为 Qwen2-7B 调好的模拟器直接用于 Qwen3-30B，TTFT/TPOT 尾延迟相差 **75.6%/79.7%**；[[Prism-OSDI26]] 把 $N^M$ 量级的联合优化收敛成单一标量 **KVPR**。但两者都有硬边界：LMETRIC 只在**同构单模型单集群**成立，且在 BAILIAN 一个 thinking 热点窗口内反输给 vLLM；Prism 的跨节点迁移只能退化为「驱逐 + 重激活」。分歧点不在算法优劣，而在**部署异构度的假设**。

MLSys 2026 把这条反证从「算法 vs 简单启发式」推到「收益到底算什么」：[[OPTIKIT-MLSys26|OPTIKIT]] 的四档对照拆出「仅量化」「仅调优」「量化 + 调优」三份来源，结论是相当一部分增益来自部署参数；[[BatchLLM-MLSys26|BatchLLM]] 的公平对照更直接——只给 vLLM 加一步把所有同前缀请求排到一起，吞吐就从 6 升到 13.02（自己为 18）。也就是说，**部分被归功于新算法的收益，实际是基线实现的能力缺口**。两者共同支持一个更保守的结论：在报出「相对 vLLM 的倍数」时，需要同时报出「只调 vLLM 的默认参数能拿多少」。

### 8. 生产化门槛：CUDA Graph 从「成本」升级为「可行性前提」

ATC 2026 把 CUDA Graph 当作启动成本（[[IgniteServe-ATC26]]：V1 全冷启动中编译与 graph 捕获占优化阶段 48.6%–83.7%）。OSDI 2026 把它升级为系统是否可行的判据：[[ECHO-OSDI26]] 指出 SGLang allocator 的动态 slicing 使**整条解码路径无法进图**，[[DirectKV-OSDI26]] 指出 swap 式 memcpy 的地址变化会强制重捕获，[[MPK-OSDI26]] 则以按 batch size 2 的幂预生成多张 tGraph 规避。换言之，引擎的可扩展面不只取决于调度接口，还取决于**其显存分配器能否被图捕获**。

MLSys 2026 又给这条判据加了一个反向条件：**能进图不等于该进图**。[[LAPS-MLSys26|LAPS]] 在 SGLang 上按 2 的幂预定义 `L × B` 桶网格并逐桶捕获（单张图 7B/14B/32B 分别 228 MB、240 MB、279 MB 量级），但它明确报告「只开 CUDA Graph 有时反而降低吞吐」——图资格检查与启动开销不可忽略，只有在长度分离把批攼大之后收益才转正；与 decode 混跑时预填 RPS 也会下降。[[Breaking-the-Ice-MLSys26|Breaking the Ice]] 则从成本侧量化同一个旋钮：Llama2-7B 捕获 3 个 batch size 需 0.33 s，捕获 60 个需 1.8 s（PCC 1）。三篇合起来说明 graph 粒度的真正约束是**形状分布的集中度**，而不是引擎是否支持。

### 9. 引擎默认值本身就是行为变量（新开的测量轴）

前八节讨论的都是「性能与容量」，MLSys 2026 多出一条轴：同一套权重在引擎默认值下可能给出**不同的功能输出**。

- **基础设施漂移是可预测且量级不小的**：[[DriftBench-MLSys26|DriftBench]] 固定权重与输入，只在 5 模型 × 4 GPU × 3 框架（vLLM 0.11.0 / SGLang 0.5.2 / TensorRT-LLM 1.0.0）× 3 精度上扫 105 个配置、23.7 万条问答对。math 类负载的翻转率 16.74% 对 code 的 0.09%（186×），chat 的语义漂移率 12.4%；在 PRI 特征重要性里**框架占 25.1%、硬件低于 0.3%**（同一精度下降）。一个具体的生产案例是 H100/FP16/SGLang → B200/FP8/SGLang，AdvBench 520 条里翻转 124 条（23.85%），但净不安全率只从 314 升到 320（+1.15%）——即翻转率高不等于风险等比例上升。这直接限定了「相对 vLLM 的加速倍数」这类结论的可迁移范围：换了硬件或精度，「同一个模型」已经不是同一个函数。
- **采样参数也是系统参数**：[[BOA-MLSys26|BOA]] 把越狱搜索写成超阈值判定问题后，发现同一套权重仅把 top-p 换成 top-k 就能把越狱率（JDR）从低于 90% 拉到稳定超过 90%，Llama 3.1 8B 在 `ϵ = 10^-8` 下 JDR 为 31.25% 而 `ϵ = 1` 时只有 12.50%。对服务系统而言，这意味着**采样配置是需要被审计的输出变量**，而不是性能旋钮。
- **「生产级配置」本身会改变结论**：[[SpecDecode-Bench-MLSys26|SpecDecode-Bench]] 在未改动的 vLLM 上测四种投机解码变体，得到两条与原型实验相反的结论：batch 从 1 增到 128 使 EAGLE 加速比从 **1.73× 降到 1.21×**（模型越大越陡），且验证阶段占总时间 **42%–95%**，拒绝采样不到 1.7%。树式验证只在 batch 1 有用。这解释了为何 [[DAS-MLSys26|DAS]] 与 [[ReSpec-MLSys26|ReSpec]] 都不再调投机配置本身，而是分别去改 drafter 的**来源**（历史 rollout 的 suffix tree）与**更新方式**（奖励加权蒸馏）。

这条轴对引擎的含义是：vLLM 的可观测面不能只包含吞吐与延迟，还必须包含「换个框架 / 换个精度 / 换个采样参数后输出变了多少」。[[StriaTrace-OSDI26]] 提供的是调用链级的可观测性，[[DriftBench-MLSys26|DriftBench]] 提供的是功能级的，两者目前尚未对接。

---

## 五、关联概念与脉络

- **MLSys 2026 直接交互**：[[BatchLLM-MLSys26]]、[[BEAM-MLSys26]]、[[Breaking-the-Ice-MLSys26]]、[[SpecDecode-Bench-MLSys26]]、[[Stream2LLM-MLSys26]]、[[OPKV-MLSys26]]、[[FlexiCache-MLSys26]]、[[SpanQuery-MLSys26]]、[[DAS-MLSys26]]、[[OPTIKIT-MLSys26]]、[[Charon-MLSys26]]、[[TriInfer-MLSys26]]、[[RaidServe-MLSys26]]、[[PipelinedSharding-MLSys26]]、[[DriftBench-MLSys26]]

- **OSDI 2026 直接交互**：[[EcoServe-OSDI26]]、[[ECHO-OSDI26]]、[[Strata-OSDI26]]、[[DirectKV-OSDI26]]、[[Prism-OSDI26]]、[[BatchGen-OSDI26]]、[[Hwang-PipelineServing-OSDI26]]、[[Zhang-SimpleScheduler-OSDI26]]、[[MPK-OSDI26]]、[[MoonBright-OSDI26]]、[[StriaTrace-OSDI26]]、[[UEP-OSDI26]]
- **NSDI 2026 直接交互**：[[Agentix-NSDI26]]、[[Libra-NSDI26]]、[[JITServe-NSDI26]]、[[HydraServe-NSDI26]]、[[FastServe-NSDI26]]、[[Symphony-NSDI26]]、[[DroidSpeak-NSDI26]]、[[PlanetServe-NSDI26]]、[[FlexLLM-NSDI26]]
- **核心技术概念**：[[LLM-Serving]]、[[KV-Cache]]、[[Prefix-Caching]]、[[Chunked-Prefill]]、[[Disaggregated-Serving]]、[[GPU-Memory-Management]]、[[CUDA-Graph]]、[[Quantization]]、[[MoE]]、[[Long-Context-Inference]]、[[Memory-Tiering]]
- **新兴交叉领域**：[[AI-Agent-Systems]]、[[RAG]]、[[Serverless-Computing]]、[[Confidential-Computing]]、[[Snapshot-Restore]]、[[LLM-RL-Training]]、[[RDMA]]、[[Speculative-Execution]]、[[Energy-Efficient-Computing]]、[[Kernel-Scheduling]]
