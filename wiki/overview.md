---
type: overview
title: 领域全局概览
updated: 2026-11-30
---

# 领域全局概览

本页汇总当前已读入论文所形成的高层认知、主要技术脉络与未解问题，随每次 `/wiki-ingest` 持续演化。当前 Wiki 已完整收录 **USENIX ATC 2026（ACM SIGOPS ATC '26）** 全部 **135 篇**论文（见 `wiki/papers/`），并构建了 **35 个核心概念页**（`wiki/concepts/`）与 **30 个系统/框架实体页**（`wiki/entities/`）。

---

## 宏观图景与范式转移

从 ATC 2026 的整体分布来看，系统领域正沿着**「AI 原生系统重构」**与**「异构硬件与内核精细化协同」**两条主线加速演进：

1. **AI 工作负载从“适配通用底座”走向“全栈原生重构”**：围绕 [[LLM-Serving]]、[[AI-Agent-Systems]]、[[MoE]] 与 [[LLM-RL-Training]]，推理调度、[[KV-Cache]] 分级存储、集合通信（[[NCCL]]）、权重分发与端云协同记忆都在脱离传统通用系统假设，依据请求阶段（Prefill/Decode）、注意力结构与智能体工作流拓扑进行专精化设计。
2. **硬件异构性与“去中心化/跨层协同”成为常态**：面对 [[CXL]] 内存池、[[RDMA]]、可编程交换机（[[Intel-Tofino]] / [[P4]]）、NVMe FDP SSD 与机密计算 TEE，单靠硬件升级或单层软件优化已难以突破带宽墙与尾延迟瓶颈，研究焦点集中于软硬件契约重塑与 [[Compute-IO-Overlap]]。

---

## 主要技术方向

### 1. 大模型推理、训练与 AI 基础设施（LLM Serving & AI Infra）
- **[[Disaggregated-Serving]] 与自适应调度**：生产级集群刻画（[[xMaaS-ATC26]]）揭示了显存过度预留与 SM 低利用并存的矛盾。针对异构与多模态负载，[[ATP-ATC26]] 以固定 TP 异构池与两级自适应调度提升可持续 Goodput，[[ELDR-ATC26]] 利用 Prefill 阶段暴露的专家激活签名优化 MoE 解码路由，[[RPS-Serve-ATC26]] 与 [[Festina-ATC26]] 分别解决多模态时空跨度调度与共享 GPU 能耗感知缩放，[[HybridFaaS-ATC26]] 则在 Serverless 场景下解耦 TP 与 DP/PP 自动扩缩容。
- **[[KV-Cache]] 管理、[[Prefix-Caching]] 与长上下文优化**：围绕 [[vLLM]]、[[SGLang]]、[[Mooncake]] 与 [[CacheBlend]] 等生态，研究重点从单纯显存复用转向跨设备协同与结构感知复用。[[Axon-ATC26]] 将注意力计算下推至持有 KV 碎片的实例；[[CacheSched-ATC26]] 与 [[Chorus-ATC26]] 分别通过加载预算重计算与请求级 AMX CPU 卸载消除主机侧停顿；[[DittoCache-ATC26]] 转向 GPU 中心化管理并实现整步 [[CUDA-Graph]] 捕获；[[HYPIC-ATC26]]、[[DAG-KV-ATC26]] 与 [[TwinCache-ATC26]] 分别探索混合注意力位置无关缓存、DAG 引导知识复用与 [[RAG]] 检索重排感知缓存；[[Feather-ATC26]] 通过在线强化学习权衡批大小与前缀同质性；[[JetFire-ATC26]]、[[Mosaic-ATC26]]、[[Octopus-ATC26]] 与 [[SptcAttn-ATC26]] 结合 [[Sparse-Attention]] 与多 SSD/CPU 协同突破 [[Long-Context-Inference]] 带宽限制；[[HACK-ATC26]] 则通过同态压缩直接调用 INT8 Tensor Core 计算量化 KV。
- **[[MoE]]、[[Quantization]]、投机推理与系统底座**：[[MoE-Lego-ATC26]] 以位平面粒度实现动态精度 MoE 卸载，[[MoECatch-ATC26]] 针对专家更新偏斜优化检查点，[[InfiniLoRA-ATC26]] 解耦多 LoRA 与 MoE 基座服务；[[TensorBridge-ATC26]] 在 Hopper 上实现 FP4 至 FP8 Tensor Core 桥接执行；[[BMV-ATC26]] 通过剪枝与同构前缀零拷贝打破投机推理单体验证瓶颈；[[IgniteServe-ATC26]]、[[gKSM-ATC26]]、[[CacheFS-ATC26]]、[[FlashCodec-ATC26]] 与 [[RS-Infer-ATC26]] 分别优化引擎冷启动、驱动层 [[GPU-Memory-Management]] 去重、P2P 权重分发、MLLM 视频解码与移动端安全推理。
- **[[LLM-RL-Training]] 与分布式训练**：[[FlexMARL-ATC26]] 针对多智能体强化学习的执行图偏斜与长尾同步重构异步流水线，[[PrefixFlow-ATC26]] 将训练时 KV 复用引入 RL rollout 阶段，[[HeadFlow-ATC26]] 与 [[RoundPipe-ATC26]] 分别通过头组激活卸载与无状态 GPU 池化突破显存墙，[[HyLink-ATC26]] 协同聚合 PCIe 与专用互联带宽。

### 2. AI 智能体系统与工具基础设施（AI Agents & Tooling）
- 随着 [[AI-Agent-Systems]] 向多轮长轨迹与外部工具生态（[[MCP]]）演进，系统瓶颈从单次 LLM 推理转向工具抓取、状态管理与跨 Agent 协作：[[AgentMesh-ATC26]] 通过残差工具检索与拓扑独立注意力加速多智能体数据流；[[MotifAgent-ATC26]] 将结构控制权从 Prompt 剥离至可执行 Motif 图并向 [[SGLang]] 透传调度提示；[[MCPGateway-ATC26]] 在云规模下解决海量遗留 API 适配与有状态会话亲和；[[DeltaBox-ATC26]] 将 MCTS 沙箱检查点与回滚压缩至毫秒级；[[WorkflowPage-ATC26]] 构建端云协同分页记忆；[[TraJudger-ATC26]] 与 [[Dasheng-ATC26]] 则分别针对多智能体轨迹归因与云网络运维故障排查提出结构引导方案。

### 3. 操作系统、虚拟化与 Serverless（OS, Virtualization & Serverless）
- **[[eBPF]] 与内核策略演进**：[[Qin-OS-Policies-ATC26]] 系统梳理了 [[Linux]] 6.6.42 的 338 项性能策略与跨子系统冲突；[[BPF-Ext-ATC26]] 通过验证与执行解耦及 Lean 4 等价性证明安全扩展原生指令；[[BPFFoundary-ATC26]] 在超大规模多租户生产环境解决 eBPF 组合冲突与跨内核测试难题。
- **[[Serverless-Computing]] 与 [[Snapshot-Restore]]**：针对 [[Firecracker]]、[[FaaSnap]] 与 [[SeBS]] 等平台，[[Joseph-ATC26]] 与 [[PAVE-ATC26]] 分别通过 Hypervisor–[[RDMA]] 协同与预构建嵌套 EPT02 大幅压缩冷启动尾延迟；[[Mosaic-Serverless-ATC26]] 延迟绑定原生依赖库实现跨 ISA 可移植性；[[Faastion-ATC26]] 结合 PKU 与命名空间实现高密度原生库隔离；[[FaaSRep-ATC26]]、[[Unipool-ATC26]] 与 [[SwiftBaton-ATC26]] 分别优化有状态工作流严格可串行化、跨层预置资源超卖与容器实时迁移。
- **内核优化、虚拟化与硬件直通**：[[A2-ATC26]] 修复 MGLRU 代际回收失衡，[[ZswapBoost-ATC26]] 消除内存压缩路径簿记开销，[[XCG-ATC26]] 扁平化 Cgroup 控制以提升高并发启动扩展性，[[brg-pk-ATC26]] 为 OpenBSD 引入经形式化验证的高吞吐内核锁；[[Courier-ATC26]]（面向 [[QEMU]] / [[Kata-Containers]] 安全容器）与 [[fRAC-ATC26]] 分别推进透明直接网络 I/O 与无主机 FPGA 远程调用；[[DAC-ATC26]] 绕过 [[SurfaceFlinger]] 等 Android 系统服务将交互延迟压至亚 2 ms；[[Plurio-ATC26]]、[[Fiddle-ATC26]]、[[PTracer-ATC26]]、[[PAMOS-ATC26]] 与 [[CoreCapture-ATC26]] 覆盖了微内核扩展、冷补丁、二进制内存追踪、大规模离线 VM 调度与移动端异常采样。

### 4. 存储系统与文件系统（Storage & Filesystems）
- **GPU 存储栈与向量检索（[[ANNS]]）**：[[ShaperIO-ATC26]] 通过 GPU 并行 LBA 重排解决大规模并发写入导致的 Flash Die 碰撞；[[GPipeANN-ATC26]] 与 [[UBASE-ATC26]] 分别在持久化内核与万亿级向量引擎中协同优化图遍历、量化与缓存；[[DiGiT-ATC26]] 协同图分组与原子采样以适配核外 GNN 训练。
- **闪存管理、存储引擎与实证分析**：[[FDP-Rocks-ATC26]] 为 [[RocksDB]] 引入寿命感知的弹性 FDP 数据放置，[[REFlash-ATC26]] 联合优化 SSD–SSD 分层的总耐久成本；[[SeaStore-ATC26]] 重构 [[Ceph]] 后端移除串行瓶颈以释放 NVMe 性能；[[SplineFS-ATC26]] 在 [[ext4]] 上构建自适应学习型目录索引；[[AccFS-ATC26]] 将细粒度 NVM 拷贝聚合后卸载至 Intel DSA；[[RSM-ATC26]]、[[SOLO-ATC26]]、[[BC-EH-ATC26]]、[[BigData-Storage-ATC26]] 与 [[Sunway-Storage-ATC26]] 则在缓存驱逐、单本地副本推荐存储、SCSI 错误边界隔离及超算/大数据存储演进上提供了系统性方案与实证。

### 5. 内存系统、CXL 与远端内存（Memory, CXL & Far Memory）
- 围绕 [[CXL]]、[[Memory-Tiering]] 与 [[Disaggregated-Memory]]，[[CBC-ATC26]] 针对大页与分层环境设计无键紧凑 KV 索引，[[Spectra-ATC26]] 基于跨层硬件计数器还原真实内存访问强度（超越 [[Memtis]] 等传统采样方案），[[FM2-ATC26]] 利用 CXL 内存池时间复用实现亚秒级虚拟机实时迁移，[[Chameleon-ATC26]] 在分离式虚拟机中以 mTHP 粒度自适应超卖内存，[[Starfish-ATC26]] 实现低开销容错远端内存，[[HeapLENS-ATC26]] 则为多线程 C/C++ 应用提供堆内存布局诊断并引导 LLM 自动优化。

### 6. 网络、RDMA 与在网计算（Networking & RDMA）
- **[[RDMA]]、[[Congestion-Control]] 与 [[In-Network-Computing]]**：[[Breuil-RDMA-KVS-ATC26]] 对比了服务端中心与内存解耦 KV 架构的真实瓶颈；[[SymRDMA-ATC26]] 在无硬件改动下实现商用 RDMA 乐观远端虚拟内存共享；[[SAIL-ATC26]] 与 [[CAVER-ATC26]] 分别实现跨数据中心可扩展丢包恢复与基于 ACK 交换的拥塞感知负载均衡；[[EMDedup-ATC26]] 与 [[Resi-DINC-ATC26]] 基于 [[Intel-Tofino]] 与 [[P4]] 落地在网嵌入去重与分布式在网计算闭环自愈。
- **[[Programmable-Data-Plane]]、[[Network-Telemetry]] 与运维**：[[LifeSketch-ATC26]]、[[Medivh-ATC26]] 与 [[UniSketch-ATC26]] 持续压榨交换机流水线资源以支持高精度在线测量；[[FACT-ATC26]]、[[D-Pingmesh-ATC26]] 与 [[Astragalus-ATC26]] 聚焦受限遥测下的 RoCE 故障定位、可重构数据中心动态探测与配置自动修复。
- **实时通信、仿真与协议栈**：[[LetItGo-ATC26]]、[[LiveART-ATC26]] 与 [[OpenNetLab-ATC26]] 围绕 [[WebRTC]] 推进包级丢包恢复、直播推流与 AI 带宽估计基准；[[Clockwork-ATC26]] 与 [[Rattan-ATC26]] 分别在仿真调度器编译与高速模块化路径仿真上实现数量级加速；[[Wang-KernelBypassTCP-ATC26]] 解构了用户态 TCP 栈的性能来源；[[Lean-ATC26]] 与 [[ATLAS-ATC26]] 分别优化对象存储网络成本与离网卫星回传。

### 7. 安全、形式化验证与测试（Security, Verification & Testing）
- **[[Confidential-Computing]] 与隐私计算**：[[FLASH-ATC26]] 面向机密 GPU 实现混合密钥高速检查点，[[Janus-ATC26]] 与 [[Mica-ATC26]] 分别解决机密云服务负载均衡与多组件流水线信道隔离，[[STRIDE-ATC26]] 与 [[SwiftMPC-ATC26]] 加速安全 Transformer 推理与 MPC 机器学习，[[Flitter-ATC26]] 揭示了跨核电压毛刺与频率抖动构成的新型隐蔽信道。
- **[[Memory-Safety]]、[[Formal-Verification]] 与系统加固**：[[DeSan-ATC26]]、[[RunaSan-ATC26]] 与 [[SubSan-ATC26]] 分别从读写语义消除、Rust MIR 上下文敏感分析与减法校验降低 Sanitizer 开销；[[URBench-ATC26]] 量化了 Unsafe Rust 的真实运行时暴露面；[[DVSR-ATC26]]、[[ESROS2-ATC26]] 与 [[IBTpoline-ATC26]] 加强数据值空间随机化、ROS2 上下文沙箱与 Intel IBT 兼容系统调用拦截；[[UniMM-ATC26]] 与 [[MBCheck-ATC26]] 分别推进跨 ISA 内存模型自动提取与弱内存模型下的内核内存序违例检测。
- **[[Fuzzing]]、[[Static-Program-Analysis]] 与 [[Concurrency-Bug-Detection]]**：[[Boomslang-ATC26]]、[[Davis-ATC26]] 与 [[NosRacer-ATC26]] 覆盖分布式数据库隔离性/原子性缺陷与端侧 NOS 竞争条件；[[EBFuzz-ATC26]] 与 [[EvoFuzz-ATC26]] 分别针对编译器结构假设与 JIT 节点演化开展深度 Fuzzing；[[Fourier-CrossContextAPI-ATC26]]、[[Paznikov-TSanOpt-ATC26]]、[[RAIF-ATC26]] 与 [[Scalpel-ATC26]] 在跨上下文 API 误用、动态竞争插桩裁剪、IPC 状态感知测试与提交级性能回归定位上取得显著突破。

### 8. 数据分析、编译器与量子系统（Data Analytics, Compilers & Quantum）
- **AI 原生编译与数据流架构**：[[Shi-AIKernelDSL-ATC26]] 证明提供完备硬件控制且紧凑的 AI 原生 DSL 基板比调优算法更能释放自主内核生成潜力；[[Loom-ATC26]] 通过符号化约束求解在数据流架构上实现免 Profiling 编译；[[GraphDIB-ATC26]] 以轻量投影旁路图模式匹配中的空交集。
- **量子系统工程化**：[[EntangledEdge-ATC26]]（在轨量子传感与学习）、[[HybridQC-ATC26]]（硬件校准混合量子-经典仿真器）与 [[SynDebug-ATC26]]（容错量子程序统计断言调试）标志着量子计算正加速迈向分布式系统与软件工程抽象层。

---

## 关键共识

1. **控制面、状态持久化与关键路径彻底解耦**：无论是 [[KV-Cache]] 卸载（[[Chorus-ATC26]]、[[DittoCache-ATC26]]）、有状态智能体沙箱（[[DeltaBox-ATC26]]）、MicroVM 快照恢复（[[Joseph-ATC26]]、[[PAVE-ATC26]]），还是机密计算认证（[[Janus-ATC26]]、[[FLASH-ATC26]]），主流方案均将阻塞性的序列化、证明、加密与同步搬运移出关键路径，依托异步流水线与 [[Compute-IO-Overlap]] 掩盖代价。
2. **“静态固定粒度”全面让位于“负载与语义感知自适应”**：在张量并行度（[[ATP-ATC26]]）、内存回收页阶（[[Chameleon-ATC26]]）、分级数据放置（[[Spectra-ATC26]]）与模型精度位平面（[[MoE-Lego-ATC26]]）中，单一固定配置在复杂生产轨迹下均会出现严重性能退化，跨层动态反馈已成为系统设计标配。
3. **硬件卸载必须经过软件语义重塑**：直接向加速器或存储设备下发细粒度操作往往因提交开销或硬件冲突导致性能倒挂（如 [[AccFS-ATC26]] 的 Intel DSA 卸载、[[ShaperIO-ATC26]] 的 GPU SSD 并发写碰撞、[[MoE-Lego-ATC26]] 的碎核启动），需在软件层完成时空聚合、地址重排或算子融合。
4. **生产轨迹与实证研究正在重塑学术假设**：[[xMaaS-ATC26]]、[[BigData-Storage-ATC26]]、[[Qin-OS-Policies-ATC26]] 与 [[URBench-ATC26]] 等大规模实证揭示了真实生产中的极度偏斜、隐蔽跨层冲突与基准失真问题，推动系统研究从“合成负载局部最优”转向“复杂约束下的端到端鲁棒性”。

---

## 开放张力与争议

1. **内核旁路 vs. 内核内演进**：[[Wang-KernelBypassTCP-ATC26]] 解构指出用户态 TCP 的 3.81 倍优势主要源于特性精简与无共享架构，而非旁路系统调用本身，全部优化均可在 [[Linux]] 内核复现；然而在极低延迟内存共享、[[RDMA]] 快照恢复与存储直通领域（[[Joseph-ATC26]]、[[GPipeANN-ATC26]]、[[Courier-ATC26]]），内核旁路依然是突破微秒级瓶颈的首选。两者在安全性、生态兼容性与调度灵活性之间的边界仍在拉锯。
2. **资源解耦（Disaggregation）的边界与收益陷阱**：[[Breuil-RDMA-KVS-ATC26]] 指出内存解耦未降低总 CPU 消耗且高度依赖客户端缓存；[[InfiniLoRA-ATC26]] 与 [[RPS-Serve-ATC26]] 证明了朴素解耦会恶化尾延迟或造成 60%–80% 算力闲置；[[xMaaS-ATC26]] 进一步表明物理同构与运维边界限制了跨代异构 PD 分离。如何量化“解耦收益”与“通信/一致性税”尚缺乏统一理论模型。
3. **扩展性（[[eBPF]] / 编译扩展）与可信基（TCB）的平衡**：[[BPF-Ext-ATC26]] 与 [[BPFFoundary-ATC26]] 暴露出单程序静态验证无法覆盖硬件惯用法缺失与多租户组合冲突；虽然离线形式化证明（Lean 4）与运行时 Chainer 提供了解法，但如何在快速演进的云原生基础设施中持续控制验证成本与 TCB 膨胀仍具挑战。
4. **AI 自主调优与代理系统的可控性边界**：[[Shi-AIKernelDSL-ATC26]] 与 [[HeapLENS-ATC26]] 展示了结构化抽象引导下 LLM 超越人工系统优化的潜力，但 [[TraJudger-ATC26]] 与 [[MotifAgent-ATC26]] 也警示了端到端 LLM 决策的幻觉与延迟代价。如何划分“确定性系统运行时”与“概率性语义推理”的职责边界，是下一代 [[AI-Agent-Systems]] 的核心命题。
