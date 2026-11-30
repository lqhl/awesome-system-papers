---
type: index
title: Wiki 目录
updated: 2026-11-30
---

# Awesome System Papers Wiki

本目录是整个 LLM Wiki 的内容索引。每次 Query 先从这里定位相关页面；每次 Ingest 或 Lint 后同步更新。

- 全局概览：[[overview]]
- 演化日志：[[log]]

## Papers（论文笔记，共 135 篇）

### LLM Serving & AI Infra (36)

- [[ATP-ATC26]] — ATP：面向 PD 分离与张量并行 LLM 服务的负载自适应 Goodput 优化调度：基于固定TP异构池的两级自适应PD分离调度
- [[AutoTailor-ATC26]] — AutoTailor：面向异构边缘设备的自动化高效自适应模型部署框架：基于计算图编译与免训练查找表的边缘自适应 SuperNet 部署框架
- [[Axon-ATC26]] — Axon：面向智能体工作负载的跨分布式实例异步全局 KV 感知调度：面向智能体长上下文的异步全局调度与非对称查询上下文并行系统
- [[BMV-ATC26]] — BMV：打破单体验证以实现高速投机式 LLM 推理：分阶段投机验证剪枝与KV前缀复用推理系统
- [[CacheFS-ATC26]] — CacheFS：云规模 LLM 权重分发的 P2P 协同缓存文件系统：基于哈希感知协同淘汰的云规模 LLM 权重 P2P 缓存文件系统
- [[CacheSched-ATC26]] — CacheSched：面向分级前缀缓存的高效 LLM 请求调度系统：基于性能模型的分级前缀缓存多机路由与批匹配重计算调度
- [[Chorus-ATC26]] — Chorus：面向长度偏斜解码的 GPU–CPU 协同 LLM 服务系统：面向长度偏斜的 GPU–AMX CPU 协同长解码卸载系统
- [[DAG-KV-ATC26]] — DAG-KV：面向结构感知知识复用的 DAG 引导 KV 传播系统：解耦知识 KV 复用与在线 DAG 注意力传播
- [[DittoCache-ATC26]] — DittoCache：从 CPU 编排转向 GPU 中心的 LLM 解码 KVCache 子系统：GPU 中心 KVCache 子系统，加速稀疏注意力卸载解码
- [[ELDR-ATC26]] — ELDR：面向 PD 分离式 MoE 服务的专家局部性感知解码路由：基于 Prefill 专家签名进行无损解码路由，提升批内专家权重复用
- [[Feather-ATC26]] — Feather：权衡批大小与前缀同质性的强化学习 LLM 推理调度器：以 CHT 与 RL 权衡批大小和前缀同质性的 LLM 调度器
- [[Festina-ATC26]] — Festina：共享 GPU 上无服务器 LLM 推理的能耗感知调度：基于全局频率匹配与本地SM-频点联合调控的共享GPU节能推理调度器
- [[FlashCodec-ATC26]] — FlashCodec：释放异构解码资源实现 MLLM 推理中的低延迟视频解码：异构 GOP 级协同解码与 SM 轻量管线加速 MLLM 推理
- [[FlexMARL-ATC26]] — FlexMARL：面向大规模大模型多智能体强化学习的图驱动协同设计框架：图驱动的大规模 LLM 多智能体强化学习 Rollout-Training 协同框架
- [[gKSM-ATC26]] — gKSM：面向 Serverless LLM 推理的驱动层 GPU 内存去重：CUDA 驱动层透明 GPU 内存去重框架，支持零拷贝加载与跨特权 COW
- [[HACK-ATC26]] — HACK：面向分离式 LLM 推理的 KV Cache 同态压缩加速：INT2 同态压缩 KV Cache，免反量化加速分离式推理
- [[HeadFlow-ATC26]] — HeadFlow：基于注意力头组激活驻留管理的长上下文训练系统：按注意力头组生命周期规划异步分层卸载，实现百万上下文长序列训练
- [[HybridFaaS-ATC26]] — HybridFaaS：基于混合自动扩缩容的高效 GPU Serverless 推理系统：融合 DP/PP/TP 混合扩缩容降低 GPU 推理换出与尾延迟
- [[HyLink-ATC26]] — HyLink：协同利用 PCIe 与专用互联的高吞吐集合通信框架：协同利用 PCIe 层次路由与专用互联动态多路径的集合通信框架
- [[HYPIC-ATC26]] — HYPIC：面向混合注意力大模型服务的位置无关缓存系统：混合注意力 LLM 位置无关缓存与片段并行系统
- [[IgniteServe-ATC26]] — IgniteServe：通过细粒度并行化加速 LLM 服务引擎冷启动：基于状态感知 DAG 与并行编译加速 LLM 服务冷启动
- [[InfiniLoRA-ATC26]] — InfiniLoRA：面向大语言模型的解耦式多 LoRA 服务系统：将 MoE 多 LoRA 推理与基座解耦，以双层流水线隐藏远程通信开销
- [[JetFire-ATC26]] — JetFire：面向长上下文 LLM 推理的混合内存近似—修正注意力后端：HBM 低精度扫描 + CPU 高精度异步修正的长上下文注意力后端
- [[KVLite-ATC26]] — KVLite：基于头感知 KV 共享的高效 LLM 智能体调度框架：头粒度关键头部分重算与 KV 感知 DAG 关键路径调度加速多智能体推理
- [[MoE-Lego-ATC26]] — MoE-Lego：面向动态精度 MoE 卸载的位平面粒度推理系统：基于位平面与精度桶的动态精度 MoE 专家卸载系统
- [[MoECatch-ATC26]] — MoECatch：面向混合专家模型的高效检查点与一致恢复系统：MoE 稀疏检查点选择与混合版本重放一致恢复
- [[Mosaic-ATC26]] — Mosaic：面向长上下文解码的 CPU–GPU 协同块稀疏注意力系统：CPU–GPU 协同的块稀疏注意力长上下文解码系统
- [[Octopus-ATC26]] — Octopus：面向稀疏 KVCache 检索的多 SSD 并行卸载系统：利用共激活聚类聚合多 SSD 带宽加速稀疏 KVCache 卸载
- [[PrefixFlow-ATC26]] — PrefixFlow：面向 LLM 强化学习训练调度级前缀复用的训练时 KV 缓存：以训练时 KV/gKV 解耦 LLM RL 前缀复用与并行调度
- [[RoundPipe-ATC26]] — RoundPipe：面向多消费级 GPU 的高效大模型训练：多消费级 GPU 打破权重绑定的轮询流水线卸载训练系统
- [[RPS-Serve-ATC26]] — RPS-Serve：面向多模态大语言模型推理的模态感知调度：多模态大模型推理中基于准入成本聚类与老化优先级的模态感知调度
- [[RS-Infer-ATC26]] — RS-Infer：基于可回收资源隔离的快速安全移动端 LLM 推理系统：基于可回收隔离实现高速安全的移动端 TrustZone LLM 推理
- [[SptcAttn-ATC26]] — SptcAttn：利用 Sparse Tensor Core 加速对角条纹长上下文稀疏注意力：利用确定性列置换与 2:4 SpTC 无损加速对角条纹稀疏注意力
- [[TensorBridge-ATC26]] — TensorBridge：面向 LLM 服务的微缩放 FP4 权重至 FP8 Tensor Core 桥接执行：Hopper 上基于 FPMA 寄存器桥接执行原生 NVFP4A8
- [[TwinCache-ATC26]] — TwinCache：面向高效 RAG 服务的检索与重排感知缓存系统：融合检索与重排局部性的高效 RAG 缓存
- [[xMaaS-ATC26]] — xMaaS：大规模生产级 LLM 推理集群的实证刻画：超十万卡级生产 MaaS 推理集群三层实证刻画

### AI Agents & Tooling (7)

- [[AgentMesh-ATC26]] — AgentMesh：面向多智能体系统的无冗余与无阻塞数据流运行时：多智能体数据流增量检索、分支并行预填充与动态平衡流式运行时
- [[Dasheng-ATC26]] — Dasheng：面向云 Overlay 网络的 LLM 驱动可靠性工程助手：阿里云 Overlay 网络 LLM 运维助手，两年服务 70k 次诊断
- [[DeltaBox-ATC26]] — DeltaBox：面向有状态 AI 智能体的毫秒级沙箱检查点与回滚：增量耦合文件系统与进程快照，实现智能体沙箱毫秒级回滚与 RL 扇出
- [[MCPGateway-ATC26]] — 扩展 LLM Agent 工具访问：云规模 MCP Gateway 系统：云规模 MCP 网关：协议适配、混合工具检索与有状态会话路由
- [[MotifAgent-ATC26]] — MotifAgent：基于结构—语义分离的 LLM Agent 运行时与推理协同设计：基于结构—语义分离的 Motif 图 Agent 运行时与推理协同
- [[TraJudger-ATC26]] — TraJudger：面向大模型多智能体系统的结构引导式故障归因：基于分层认知图与传导步溯源的 MAS 故障归因系统
- [[WorkflowPage-ATC26]] — WorkflowPage：面向自进化端云协同 LLM 智能体的分页记忆系统：端云智能体工作流分页记忆与技能迁移系统

### OS, Virtualization & Serverless (22)

- [[A2-ATC26]] — A²：面向生产规模 MGLRU 回收失衡表征与主动老化缓解：主动老化修复 MGLRU 回收失衡，提升手机保活与缓存
- [[BPF-Ext-ATC26]] — BPF-Ext：以原生操作安全扩展 eBPF 编译流水线：解耦验证与原生执行，以证明序列安全扩展 eBPF JIT
- [[BPFFoundary-ATC26]] — BPFFoundary：超大规模多租户 eBPF 程序的安全组合与自动化测试：超大规模多租户 eBPF 安全组合与多内核自动化测试框架
- [[brg-pk-ATC26]] — brg-pk：面向 OpenBSD 的实用、经形式化验证的高吞吐内核锁：OpenBSD 默认高吞吐内核互斥锁，结合插队与停放机制并完成形式化验证
- [[CoreCapture-ATC26]] — CoreCapture：面向资源受限移动设备的异常感知系统 Trace 采样：端侧双流检测与时空上下文裁剪的移动系统 Trace 采样
- [[Courier-ATC26]] — Courier：云虚拟机中面向安全容器的宿主机透明直接网络 I/O：云VM内安全容器的宿主机透明Shadow IOMMU网络直通
- [[DAC-ATC26]] — DAC：绕过 Android 系统服务以加速 UI 响应的内核—应用协同设计：内核与应用协同绕过 Android 输入显示服务，大幅降低 UI 延迟
- [[FaaSRep-ATC26]] — FaaSRep：基于工作流协调的高效严格可串行化有状态 Serverless 工作流：以校验期依赖图引导函数级有序重试的严格可串行化 Serverless 事务框架
- [[Faastion-ATC26]] — Faastion：面向高密度 Serverless 平台的弹性可扩展原生库隔离：结合 LBI 与动态 PKU 复用的 Serverless 原生库隔离运行时
- [[Fiddle-ATC26]] — 面向更快编辑-编译-运行周期的冷补丁技术：离线冷补丁工具 Fiddle，以动态加载替代重链接并省去中间目标文件
- [[fRAC-ATC26]] — fRAC：无主机 FPGA 上的远程加速器调用：无主机 FPGA 远程加速器调用，全硬件请求重组与毫秒级热切换
- [[Joseph-ATC26]] — Joseph：面向内核旁路远程 MicroVM SnapStart 的 Hypervisor–RDMA 协同设计：Hypervisor–RDMA 协同零拷贝远程 MicroVM 快照恢复
- [[Mosaic-Serverless-ATC26]] — Mosaic：通过延迟硬件绑定实现性能可移植的 Serverless 平台：用 Wasm 与延迟原生库绑定实现 Serverless 异构性能可移植
- [[PAMOS-ATC26]] — PAMOS：超越目标放置的大规模统一多目标路径感知离线虚拟机调度：端到端路径感知的多目标大规模离线 VM 调度系统
- [[PAVE-ATC26]] — PAVE：面向快速嵌套 MicroVM 快照恢复的地址转换预构建：嵌套 KVM 下预构建并跨 VM 共享只读 EPT02 加速快照恢复
- [[Plurio-ATC26]] — Plurio：通过服务局部化与内存池化扩展微内核操作系统：通过动态服务合并与全局内存池化降低微内核跨核 IPC 开销
- [[PTracer-ATC26]] — PTracer：基于通用二进制分析与离线重构的轻量级内存追踪：结合二进制静态切片、Intel PT 与离线重构实现 3.1× 开销轻量内存追踪
- [[Qin-OS-Policies-ATC26]] — Linux 内核操作系统策略全景研究：系统盘点 Linux 五大子系统三百余项策略，指导可编程与学习型 OS 设计
- [[SwiftBaton-ATC26]] — SwiftBaton：面向有状态容器实时迁移的依赖感知分阶段重建：分阶段依赖重建与按需页完成，将有状态容器迁移停机压至 40 ms
- [[Unipool-ATC26]] — Unipool：面向容器平台的统一跨层预置资源高效管理系统：跨层整合与自适应超卖预置容器池，大幅降低资源浪费与部署延迟
- [[XCG-ATC26]] — XCG：通过扁平映射将控制与配置解耦以提升 Cgroup 可扩展性：扁平映射解耦控制与配置，提升并发 Cgroup 扩展性
- [[ZswapBoost-ATC26]] — Zswap Boost：加速云环境中的透明内存压缩：以 PTE 直指压缩页消除 zswap 磁盘税

### Storage & Filesystems (14)

- [[AccFS-ATC26]] — AccFS：面向非易失性内存的加速器感知文件系统：协同 Intel DSA 的高扩展容错 NVM 文件系统
- [[BC-EH-ATC26]] — BC-EH：基于边界闭包的 Linux SCSI 错误处理机制：基于边界闭包的 Linux SCSI 错误隔离与快速恢复
- [[BigData-Storage-ATC26]] — 面向机器学习与数据分析的生产级 BigData-Storage 集群工作负载分析：字节 BigData-Storage 生产负载特征分析与统计轨迹重构
- [[DiGiT-ATC26]] — DiGiT：面向核外 GNN 训练加速的算法与存储 I/O 协同设计：算法与存储协同的核外 GNN 训练加速框架
- [[FDP-Rocks-ATC26]] — FDP-Rocks：面向 RocksDB 的生命周期感知弹性数据放置系统：ML预测与主动纠偏协同优化RocksDB的NVMe FDP放置
- [[GPipeANN-ATC26]] — GPipeANN：破解 GPU-SSD 向量近似近邻搜索的吞吐-延迟权衡：内核态确定性查询切换实现高吞吐低延迟 GPU-SSD ANNS
- [[REFlash-ATC26]] — REFlash：通过跨层写均衡降低闪存分层存储的总耐久成本：面向 TLC+QLC 分层存储的跨层写均衡与耐久成本优化
- [[RSM-ATC26]] — RSM：基于工作负载偏好中层的鲁棒且可扩展缓存驱逐框架：通过工作负载偏好中层解耦模型学习与关键路径驱逐，兼顾鲁棒命中率与高吞吐
- [[SeaStore-ATC26]] — SeaStore：面向 CPU 高效 NVMe 性能重构 Ceph 存储后端：以每核分片、混合布局与乐观流水线重构 Ceph NVMe 存储后端
- [[ShaperIO-ATC26]] — GPU 改变了一切：大规模并发下 GPU I/O 栈的重构：面向海量 GPU 并发重构 I/O 调度、Victim Buffer 缓存与带宽感知准入控制
- [[SOLO-ATC26]] — SOLO：面向跨地域分布式推荐模型训练的实用单本地副本存储系统：单本地副本与负载感知编排降低跨机房推荐训练存储与功耗税
- [[SplineFS-ATC26]] — SplineFS：面向内存受限文件系统的自适应学习型目录索引：基于子树局部性的自适应学习型目录索引，大幅缩减内存与元数据开销
- [[Sunway-Storage-ATC26]] — 面向 E 级超算的存储系统演进：从神威太湖之光到海洋之光的经验教训：两代神威超算 8 年 60 TB 追踪：混合负载与 E 级存储演进剖析
- [[UBASE-ATC26]] — UBASE：字节跳动面向万亿级向量数据管理的 AI 搜索引擎：字节跳动万亿级向量搜索引擎，对称量化构图与记录缓存降本提效

### Memory, CXL & Far Memory (6)

- [[CBC-ATC26]] — CBC：CXL 时代面向内存分级与大页优化的无键紧凑型 KV 索引：无键 2 MiB 大页 Cuckoo 索引与纯索引 CXL 内存分级
- [[Chameleon-ATC26]] — Chameleon：面向分离式虚拟机的自适应内存超卖框架：基于动态 mTHP 与延迟 EPT 失效的分离式虚拟机冷内存超卖框架
- [[FM2-ATC26]] — FM2：基于 CXL 内存池的快速虚拟机实时迁移：基于 CXL 内存池的影子同步与快速 VM 实时迁移框架
- [[HeapLENS-ATC26]] — HeapLENS：面向多线程 C/C++ 应用的堆内存布局评估与导航套件：C/C++ 多线程堆内存布局剖析与可视化工具
- [[Spectra-ATC26]] — Spectra：面向分级内存的带宽忠实数据放置：跨层遥测恢复真实内存流量（AMAI），实现带宽忠实的分级内存放置
- [[Starfish-ATC26]] — Starfish：低资源与性能开销的容错远端内存系统：对象优先容错远端内存，借路径复用与按需编码降本提效

### Networking & RDMA (20)

- [[Astragalus-ATC26]] — Astragalus：面向生产网络的语法驱动配置自动修复：基于SBFL与AST嫁接的生产网络配置自动修复，较SMT提速4–5数量级
- [[ATLAS-ATC26]] — ATLAS：面向离网野生动物监测的专家引导可持续卫星回传系统：结合基础模型语义评分与约束强化学习的离网 LEO 卫星边缘视频回传调度系统。
- [[Breuil-RDMA-KVS-ATC26]] — RDMA 分布式键值存储架构对比研究：统一代码基座重评三类 RDMA 键值存储的性能与资源权衡
- [[CAVER-ATC26]] — CAVER：通过搜寻较轻拥塞路径增强 RDMA 负载均衡：跨流 ACK 矢量共享拥塞并搜寻可接受路径的 RDMA 数据面负载均衡框架
- [[Clockwork-ATC26]] — Clockwork：面向可组合网络仿真调度器的编译器：将可组合网络仿真调度 DSL 编译为无分发开销的特化执行器
- [[D-Pingmesh-ATC26]] — D-Pingmesh：面向可重构数据中心网络的动态探测与故障定位：面向 OCS 可重构网络的协同动态探测与故障定位系统
- [[EMDedup-ATC26]] — EMDedup：基于在网嵌入层去重的 DLRM 加速：P4 交换机在网去重与组播协同加速分布式 DLRM 训练与推理
- [[FACT-ATC26]] — FACT：受限遥测条件下基于 RoCE 的 AI 云网络故障检测与定位：基于商用交换机与协议原生信号实现 RoCE AI 云无主机侵入故障检测定位
- [[Lean-ATC26]] — Lean：通过应用-基础设施协同设计降低对象存储网络成本：基于 SRv6 协同调度与光层隔离降低 OSS 网络成本 55.6%
- [[LetItGo-ATC26]] — LetItGo：面向超低延迟视频通信的包级内容感知细粒度丢包恢复：基于包位置先验与预解码的 WebRTC 选择性丢包恢复
- [[LifeSketch-ATC26]] — LifeSketch：面向可编程交换机的生命周期感知活跃流计数：基于自适应采样与虚拟桶的 P4 生命周期感知活跃流计数
- [[LiveART-ATC26]] — LiveART：面向大规模低延迟直播的 WebRTC 推流系统：基于 WebRTC 的大规模低延迟直播推流与码率控制
- [[Medivh-ATC26]] — Medivh：基于稀疏性虚拟化的兼容且高精度 Sketch 网络测量：利用稀疏性虚拟化实现兼容并发网络功能的高精度 Sketch 测量
- [[OpenNetLab-ATC26]] — OpenNetLab：面向实时通信中基于 AI 的带宽估计的开放平台：面向 RTC AI 带宽估计的仿真、模拟与实网开放平台
- [[Rattan-ATC26]] — Rattan：可扩展、可伸缩的模块化互联网路径仿真器：解耦路径表达与执行的模块化互联网路径仿真器
- [[Resi-DINC-ATC26]] — Resi-DINC：面向分布式网内计算的闭环运行时弹性保障框架：ILP 引导多专家 DRL 实现分布式网内计算闭环自愈
- [[SAIL-ATC26]] — SAIL：面向跨数据中心 RDMA 的可扩展网内辅助丢包恢复：DCI交换机与主机协同的可扩展跨数据中心RDMA选择重传
- [[SymRDMA-ATC26]] — SymRDMA：面向商用 RDMA 硬件的原位远程虚拟内存共享：基于 IOMMU 重定向实现非固定内存的高效原位 RDMA 共享
- [[UniSketch-ATC26]] — UniSketch：面向高效通用流扩散度测量的统一 Sketch：以单次写入 MV2B 与虚拟鞅估计器统一四大流扩散度任务
- [[Wang-KernelBypassTCP-ATC26]] — 内核旁路 TCP 协议栈性能来源解构：用 11 项内核消融实验解构用户态 TCP 的 3.81 倍性能差距来源

### Security, Verification & Testing (24)

- [[Boomslang-ATC26]] — Boomslang：面向数据库事务隔离性检查的模块化框架：用 Superposition IR 统一编码不确定性的模块化事务隔离检查框架
- [[Davis-ATC26]] — Davis：分布式数据库事务机制中的原子性违例缺陷实证研究与检测框架：分布式事务原子性违例实证研究与跨分片状态感知检测框架 Davis
- [[DeSan-ATC26]] — DeSan：基于读写语义感知的冗余 Sanitizer 检查消除框架：读写语义感知的 LLVM IR 冗余 Sanitizer 消除框架
- [[DVSR-ATC26]] — DVSR：基于语义任意值数据值空间随机化的程序加固：加载期随机化语义任意决策常量防御纯数据攻击
- [[EBFuzz-ATC26]] — EBFuzz：利用扩展内联汇编模糊测试编译器隐含结构假设：借扩展内联汇编破边变异，暴露编译器隐含结构假设的模糊测试框架
- [[ESROS2-ATC26]] — ESROS2：面向 Secure ROS2 的上下文感知应用沙箱：基于 MPK 与 eBPF 的 SROS2 上下文感知系统调用沙箱
- [[EvoFuzz-ATC26]] — EvoFuzz：从节点演化视角实现面向 JIT 编译器的 IR 感知模糊测试：基于节点演化反馈与马尔可夫组合调度的 JVM JIT 模糊测试框架
- [[FLASH-ATC26]] — FLASH：面向机密 GPU 的故障驱动可认证安全混合密钥检查点系统：面向机密 GPU 的混合密钥与 UVM 写错误驱动低停顿检查点系统
- [[Flitter-ATC26]] — Flitter：利用电压毛刺与频率抖动构建现代 CPU 跨核隐蔽信道：利用 PDN 电压毛刺诱发的跨核时序方差构建高鲁棒隐蔽信道（125 bps）
- [[Fourier-CrossContextAPI-ATC26]] — 检测 Linux 内核驱动中跨上下文边界的 API 误用：借参数复用统计与Wrapper发现检测内核跨上下文API误用
- [[IBTpoline-ATC26]] — IBTpoline：兼容 Intel IBT 的灵活高效系统调用拦截框架：兼容 Intel IBT 的双指令重写与硬件影子栈防绕过系统调用拦截框架
- [[Janus-ATC26]] — JANUS：面向机密云服务的实用负载均衡架构：结合前端 TEE 证明证书与 RFC 9345 委托凭证实现机密云服务弹性负载均衡
- [[MBCheck-ATC26]] — MBCheck：弱内存模型下基于静态分析的内核内存序违例检测框架：自动合成全内核 litmus test 检测 WMM 内存序违例
- [[Mica-ATC26]] — Mica：面向不可信组件云流水线的可证明机密计算扩展架构：借显式信道策略与群体证明解耦机密性与 TEE 代码信任
- [[NosRacer-ATC26]] — NosRacer：面向端侧网络操作系统的动态竞争条件检测：面向端侧 NOS 的两阶段浓缩与消息扰动动态竞争检测框架
- [[Paznikov-TSanOpt-ATC26]] — 面向实用动态数据竞争检测的插桩优化：面向 TSan 的静动态结合插桩优化框架，最高加速 1.91 倍且不增漏报
- [[RAIF-ATC26]] — RAIF：面向基于 IPC 的操作系统服务的资源状态感知模糊测试：围绕服务端资源状态与提交边界调度并引导 IPC 模糊测试
- [[RunaSan-ATC26]] — RunaSan：面向 Rust 的精准且上下文敏感的原生 Sanitizer 框架：基于 Rust MIR 分析与指针标记的上下文敏感低开销 Sanitizer
- [[Scalpel-ATC26]] — Scalpel：面向现代开源服务端应用的提交级性能回归理解与检测：结合基本块筛选与局部符号执行的提交级性能回归检测工具 Scalpel
- [[STRIDE-ATC26]] — STRIDE：基于跨算子协议与算子协同设计的高效安全 Transformer 推理：通过代价驱动协议分配、跨头交错对齐与多卡调度消除安全解码算子间开销
- [[SubSan-ATC26]] — SubSan：基于减法校验的高效内存错误检测：扩展粒度上界元数据并以单次减法合并校验标签与边界
- [[SwiftMPC-ATC26]] — SwiftMPC：基于安全芯片辅助单向通信的 MPC 机器学习加速架构：单方安全芯片实现单向 Beaver 乘法，消除广域网 MPC 推理阻塞
- [[UniMM-ATC26]] — UniMM：自动化统一内存模型描述框架：表格化自动提取内存模型，用于跨 ISA 栅栏优化与合规测试
- [[URBench-ATC26]] — URBench：Unsafe Rust 的运行时动态行为实证分析与安全防御基准套件：首份 Unsafe Rust 动态行为实证及安全防御基准套件

### Data Analytics, Compilers & Quantum (6)

- [[EntangledEdge-ATC26]] — EntangledEdge：面向在轨量子传感与学习的分布式系统：星地端到端量子传感与联邦学习分布式系统
- [[GraphDIB-ATC26]] — GraphDIB：面向图模式匹配的轻量级不相交集合交集旁路机制：512-bit 签名与 FPP 投影学习旁路 GPM 空交集，均提速 1.56×
- [[HybridQC-ATC26]] — HybridQC：面向紧耦合混合量子-经典系统的硬件校准离散事件仿真器：面向紧耦合混合量子-经典系统的硬件校准离散事件仿真器
- [[Loom-ATC26]] — 调度即求解符号：数据流架构上 Tile 程序的免调优编译：数据流架构上免调优的符号化 Tile 编译器
- [[Shi-AIKernelDSL-ATC26]] — 面向自主内核调优的 AI 原生 GPU 内核编程语言：面向 AI 自主调优的解耦 GPU 内核 DSL 与编译器，性能超越厂商库
- [[SynDebug-ATC26]] — SynDebug：面向容错量子计算程序的逻辑缺陷调试框架：基于稳定子抽象的零空间开销 FTQC 逻辑断言调试框架

## Concepts（核心概念与机制，共 35 篇）

- [[AI-Agent-Systems]] — AI Agent 系统：AI Agent 系统概念页已存在且完整，无需重写
- [[ANNS]] — 近似最近邻检索 (ANNS)：已综合 GPipeANN 与 UBASE 新建 ANNS 概念页
- [[Chunked-Prefill]] — 分块预填充 (Chunked Prefill)：已存在完整分块预填充概念页，已综合ATC26三篇论文。
- [[Compute-IO-Overlap]] — 计算与 I/O 重叠及 GPU 直连存储：已综合四篇ATC26论文撰写计算与I/O重叠概念页。
- [[Concurrency-Bug-Detection]] — 并发缺陷检测与内存一致性模型：综合6篇ATC26论文，完成并发缺陷检测与内存模型概念页
- [[Confidential-Computing]] — 机密计算与可信执行环境 (TEE)：已综合 7 篇 ATC 26 论文并写入机密计算概念页。
- [[Congestion-Control]] — 网络拥塞控制：已综合 6 篇 ATC26 论文撰写网络拥塞控制概念页。
- [[CUDA-Graph]] — CUDA Graph 调度优化：已撰写 CUDA-Graph 概念页，综合对比整步捕获与分层冷启动调度。
- [[CXL]] — CXL 内存扩展与互联：已综合三篇 ATC26 论文并创建 CXL 概念页
- [[Disaggregated-Memory]] — 分离式内存与内存池化：已综合四篇ATC26论文撰写分离式内存与内存池化概念页
- [[Disaggregated-Serving]] — 分离式推理架构 (PD Disaggregation)：分离式推理架构概念页已完整涵盖7篇ATC26论文。
- [[eBPF]] — eBPF 内核扩展与可观测性：已综合 6 篇 ATC 2026 论文并编写 eBPF 概念页
- [[Formal-Verification]] — 形式化验证：已完成形式化验证概念页编写，综合六篇 ATC26 论文。
- [[Fuzzing]] — 模糊测试 (Fuzzing)：已综合4篇ATC26论文撰写模糊测试概念页
- [[GPU-Memory-Management]] — GPU 显存管理与共享：已综合 6 篇 ATC26 论文并生成 GPU 显存管理与共享概念页
- [[In-Network-Computing]] — 在网计算：在网计算概念页已存在且内容完整，无需重写。
- [[KV-Cache]] — KV Cache 管理与卸载：已综合 20 篇 ATC26 论文撰写 KV-Cache 概念页。
- [[LLM-RL-Training]] — 大模型强化学习训练：概念页 LLM-RL-Training 已完整存在，无需重写。
- [[LLM-Serving]] — 大模型推理服务：已综合11篇ATC26论文并完成大模型推理服务概念页撰写
- [[Long-Context-Inference]] — 长上下文推理与训练：已综合三篇ATC26论文并创建长上下文推理与训练概念页
- [[Memory-Safety]] — 内存安全与隔离：已综合 6 篇 ATC26 论文撰写内存安全与隔离概念页
- [[Memory-Tiering]] — 分层内存管理：已综合六篇 ATC26 论文撰写分层内存管理概念页
- [[Model-Parallelism]] — 模型并行：已综合 9 篇 ATC 2026 论文更新模型并行概念页。
- [[MoE]] — 混合专家模型 (MoE)：MoE 概念页已完整存在，汇总5篇ATC26论文，无需重写。
- [[Network-Telemetry]] — 网络遥测与测量：已完成 Network-Telemetry 概念页综合与撰写
- [[Prefix-Caching]] — 前缀缓存 (Prefix Caching)：完成前缀缓存概念页编写，综合6篇ATC26论文
- [[Programmable-Data-Plane]] — 可编程数据平面：已综合五篇 ATC26 论文并创建可编程数据平面概念页。
- [[Quantization]] — 模型与 KV Cache 量化：已综合 5 篇 ATC 2026 论文更新 Quantization 概念页。
- [[RAG]] — 检索增强生成 (RAG)：已综合四篇ATC26论文更新RAG概念页。
- [[RDMA]] — RDMA 远程直接内存访问：已确认 RDMA.md 概念页完整覆盖11篇论文，无需重写。
- [[Semantic-Caching]] — 语义缓存：语义缓存概念页已存在且内容完整，未作重写。
- [[Serverless-Computing]] — Serverless 计算与冷启动优化：已合成 Serverless 计算与冷启动优化概念页（10篇ATC26）
- [[Snapshot-Restore]] — 快照恢复与热迁移：已综合8篇ATC26论文并撰写快照恢复与热迁移概念页
- [[Sparse-Attention]] — 稀疏注意力与高效注意力：已综合五篇 ATC 2026 论文撰写稀疏注意力概念页
- [[Static-Program-Analysis]] — 静态程序分析：已综合 7 篇 ATC 2026 论文撰写静态程序分析概念页。

## Entities（系统、框架与 Benchmark，共 30 篇）

- [[CacheBlend]] — 已创建 CacheBlend 实体页，综合 ATC26 论文基准与批判。
- [[Ceph]] — 已创建 Ceph 实体页，综合 ATC 2026 后端重构与架构对照。
- [[DeepSpeed]] — 已创建 DeepSpeed 实体页并综合相关 ATC26 论文
- [[ext4]] — 完成实体页 ext4 编写，综合 3 篇 ATC 2026 论文。
- [[FaaSnap]] — 已撰写 FaaSnap 实体页，综合两篇 ATC 2026 论文对比与演进
- [[Firecracker]] — 已创建 Firecracker 实体页并综合相关 ATC 2026 论文。
- [[FlashAttention]] — 已创建 FlashAttention 实体页并关联相关论文
- [[HDFS]] — 已完成 HDFS 实体页撰写，综合两篇 ATC 2026 论文。
- [[Intel-Tofino]] — 已撰写 Intel-Tofino 实体页，综合 ATC 2026 相关论文硬件设计。
- [[Kata-Containers]] — 已写入 Kata-Containers 实体页，汇总相关论文。
- [[Kubernetes]] — 已创建 Kubernetes 实体页并综合 ATC 2026 相关论文
- [[Linux]] — 已完成 Linux 实体页编写，综合 6 篇 ATC 2026 论文。
- [[LLVM]] — 已综合 6 篇 ATC 2026 论文并生成 LLVM 实体页
- [[MCP]] — 已综合 ATC 2026 相关论文并创建 MCP 实体页。
- [[Memtis]] — 已新建 Memtis 实体页，汇总 ATC 2026 对比与批判。
- [[Mooncake]] — 已综合ATC 2026相关论文并创建Mooncake实体页
- [[NCCL]] — 已创建 NCCL 实体页并综合 ATC 2026 相关论文。
- [[P4]] — 已创建 P4 实体页，综合多篇 ATC 2026 论文。
- [[QEMU]] — 已编写 QEMU 实体页，综合 UniMM 与 FM2 等 ATC26 扩展与评测。
- [[Redis]] — 已综合 ATC 2026 论文并编写 Redis 实体页。
- [[RocksDB]] — 已创建 RocksDB 实体页，综合 ATC 2026 相关研究。
- [[RULER]] — 已创建并综合完成基准实体页 [[RULER]]，关联 Mosaic、HACK 与 DittoCache。
- [[SeBS]] — 已综合 4 篇 ATC 2026 论文并生成 SeBS 实体页
- [[ServerlessLLM]] — 已新建 ServerlessLLM 实体页并综合 ATC 2026 对比结果
- [[SGLang]] — 已综合10篇ATC26论文并创建SGLang实体页
- [[SurfaceFlinger]] — 已综合 ATC 2026 两篇论文撰写 SurfaceFlinger 实体页。
- [[TensorRT-LLM]] — 已完成实体页 TensorRT-LLM.md 编写。
- [[Triton]] — 已撰写 Triton 实体页并关联 6 篇 ATC 2026 论文。
- [[vLLM]] — 已综合 23 篇 ATC26 论文撰写 vLLM 实体页
- [[WebRTC]] — 已合成并写入 WebRTC 实体页，关联 3 篇 ATC 2026 论文。

## Syntheses（对比、综述与专题沉淀，共 1 篇）

- [[ATC-2026]] — ATC 2026 会议全景综述：135 篇论文的方向分布、八大领域技术脉络、关键共识与开放争议。
