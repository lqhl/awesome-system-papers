---
type: index
title: Wiki 目录
updated: 2026-11-30
---

# Awesome System Papers Wiki

本目录是整个 LLM Wiki 的内容索引。每次 Query 先从这里定位相关页面；每次 Ingest 或 Lint 后同步更新。

当前收录：**ATC 2026**（135 篇）与 **OSDI 2026**（136 篇）两届全量论文，交叉综合出 47 个概念页与 30 个实体页。

- 全局概览：[[overview]]
- 演化日志：[[log]]

## Papers（论文笔记，共 271 篇）

### ATC 2026（135 篇）

##### LLM Serving & AI Infra (36)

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

##### AI Agents & Tooling (7)

- [[AgentMesh-ATC26]] — AgentMesh：面向多智能体系统的无冗余与无阻塞数据流运行时：多智能体数据流增量检索、分支并行预填充与动态平衡流式运行时
- [[Dasheng-ATC26]] — Dasheng：面向云 Overlay 网络的 LLM 驱动可靠性工程助手：阿里云 Overlay 网络 LLM 运维助手，两年服务 70k 次诊断
- [[DeltaBox-ATC26]] — DeltaBox：面向有状态 AI 智能体的毫秒级沙箱检查点与回滚：增量耦合文件系统与进程快照，实现智能体沙箱毫秒级回滚与 RL 扇出
- [[MCPGateway-ATC26]] — 扩展 LLM Agent 工具访问：云规模 MCP Gateway 系统：云规模 MCP 网关：协议适配、混合工具检索与有状态会话路由
- [[MotifAgent-ATC26]] — MotifAgent：基于结构—语义分离的 LLM Agent 运行时与推理协同设计：基于结构—语义分离的 Motif 图 Agent 运行时与推理协同
- [[TraJudger-ATC26]] — TraJudger：面向大模型多智能体系统的结构引导式故障归因：基于分层认知图与传导步溯源的 MAS 故障归因系统
- [[WorkflowPage-ATC26]] — WorkflowPage：面向自进化端云协同 LLM 智能体的分页记忆系统：端云智能体工作流分页记忆与技能迁移系统

##### OS, Virtualization & Serverless (22)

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

##### Storage & Filesystems (14)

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

##### Memory, CXL & Far Memory (6)

- [[CBC-ATC26]] — CBC：CXL 时代面向内存分级与大页优化的无键紧凑型 KV 索引：无键 2 MiB 大页 Cuckoo 索引与纯索引 CXL 内存分级
- [[Chameleon-ATC26]] — Chameleon：面向分离式虚拟机的自适应内存超卖框架：基于动态 mTHP 与延迟 EPT 失效的分离式虚拟机冷内存超卖框架
- [[FM2-ATC26]] — FM2：基于 CXL 内存池的快速虚拟机实时迁移：基于 CXL 内存池的影子同步与快速 VM 实时迁移框架
- [[HeapLENS-ATC26]] — HeapLENS：面向多线程 C/C++ 应用的堆内存布局评估与导航套件：C/C++ 多线程堆内存布局剖析与可视化工具
- [[Spectra-ATC26]] — Spectra：面向分级内存的带宽忠实数据放置：跨层遥测恢复真实内存流量（AMAI），实现带宽忠实的分级内存放置
- [[Starfish-ATC26]] — Starfish：低资源与性能开销的容错远端内存系统：对象优先容错远端内存，借路径复用与按需编码降本提效

##### Networking & RDMA (20)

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

##### Security, Verification & Testing (24)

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

##### Data Analytics, Compilers & Quantum (6)

- [[EntangledEdge-ATC26]] — EntangledEdge：面向在轨量子传感与学习的分布式系统：星地端到端量子传感与联邦学习分布式系统
- [[GraphDIB-ATC26]] — GraphDIB：面向图模式匹配的轻量级不相交集合交集旁路机制：512-bit 签名与 FPP 投影学习旁路 GPM 空交集，均提速 1.56×
- [[HybridQC-ATC26]] — HybridQC：面向紧耦合混合量子-经典系统的硬件校准离散事件仿真器：面向紧耦合混合量子-经典系统的硬件校准离散事件仿真器
- [[Loom-ATC26]] — 调度即求解符号：数据流架构上 Tile 程序的免调优编译：数据流架构上免调优的符号化 Tile 编译器
- [[Shi-AIKernelDSL-ATC26]] — 面向自主内核调优的 AI 原生 GPU 内核编程语言：面向 AI 自主调优的解耦 GPU 内核 DSL 与编译器，性能超越厂商库
- [[SynDebug-ATC26]] — SynDebug：面向容错量子计算程序的逻辑缺陷调试框架：基于稳定子抽象的零空间开销 FTQC 逻辑断言调试框架

### OSDI 2026（136 篇）
##### LLM Serving & AI Infra (13)

- [[BatchGen-OSDI26]] — BatchGen：以「序列协程」重构批量推理的执行模型
- [[DirectKV-OSDI26]] — DirectKV：面向 NVLink-C2C 超级芯片的零拷贝 KV Cache 卸载
- [[ECHO-OSDI26]] — ECHO：原生稀疏注意力 LLM 的无损预取式 KV Cache 卸载服务系统
- [[EcoServe-OSDI26]] — EcoServe：面向廉价以太网 GPU 集群的部分分离式 LLM 服务
- [[Hwang-PipelineServing-OSDI26]] — Hwang：重新审视流水线并行在 LLM 服务中的流水气泡
- [[Kairox-OSDI26]] — Kairox：在线神经元再平衡驱动的 GPU–CPU 混合 LLM 推理
- [[OpenTela-OSDI26]] — OpenTela：把碎片化 HPC 集群联邦成统一 LLM 服务平台
- [[Prism-OSDI26]] — Prism：用 GPU 内存气球统一空间/时间共享的多 LLM 服务
- [[Sereno-OSDI26]] — Sereno：把推测解码改造成移动端 LLM 推理的内存带宽让路机制
- [[Strata-OSDI26]] — Strata：长上下文服务的分层上下文缓存与 GPU 辅助 I/O
- [[StriaTrace-OSDI26]] — StriaTrace：在线 LLM 推理的低开销常态化追踪与异常归因
- [[Wang-Hybrid-MoE-Serving-OSDI26]] — 用 CPU–GPU 混合设计在本地达到云端级 MoE 推理 SLO
- [[Zhang-SimpleScheduler-OSDI26]] — LMETRIC：用一次乘法取代超参调优的 LLM 请求路由

##### LLM Training & RL Post-Training (12)

- [[DynaRL-OSDI26]] — DynaRL：以动态超图重分配异构 RL 流水线的算力
- [[GraCE-OSDI26]] — GraCE：用编译支持为 ML 负载解锁 CUDA Graph 的全部收益
- [[Hetu-v2-OSDI26]] — Hetu v2：用层级异构 SPMD 注解统一表达空间与时序异构性的训练系统
- [[MPK-OSDI26]] — MPK：把多卡张量程序自动编译成单个 mega-kernel 的编译器与运行时
- [[RLinf-OSDI26]] — RLinf：把 RL 工作流从宏观逻辑流变换为微观执行流
- [[RobustRL-OSDI26]] — RobustRL：面向 RL 后训练的角色化容错系统
- [[RollArt-OSDI26]] — RollArt：解耦式多任务 Agentic RL 训练的硬件亲和编排
- [[Seer-OSDI26]] — Seer：用组内上下文在线学习加速同步式 LLM RL 的 rollout
- [[Syncopate-OSDI26]] — Syncopate：以 chunk 为中心的自动算通重叠多卡 kernel 编译
- [[Tessera-OSDI26]] — Tessera：面向万亿参数异构 MoE 训练的流水线划分与通信重叠协同优化
- [[VTC-OSDI26]] — VTC：用虚拟张量消除 DNN 编译中的数据搬运算子
- [[Weave-OSDI26]] — Weave：用共执行组填补解耦式 RL 后训练的依赖气泡

##### Training Reliability, Energy & Cluster Ops (12)

- [[Chen-Pretrain-DataPipeline-OSDI26]] — 老树新枝：为大规模 LLM 预训练构建高效数据流水线
- [[Kareus-OSDI26]] — Kareus：联合优化大模型训练的动态能耗与静态能耗
- [[Lei-SDC-Detection-OSDI26]] — AEGIS：3,500 万 GPU 小时生产验证的在线 SDC 检测框架
- [[Li-Heterogeneity-Hyperscale-OSDI26]] — 超大规模下的异构性：阿里 ASI 生产 AI 集群的刻画与调度实践
- [[OpGuard-OSDI26]] — OpGuard：以 bitwise 对齐作为生产 LLM 训练的正确性判据与调试原语
- [[QuotaMarketplace-OSDI26]] — Quota Marketplace：用动态定价与信用货币为异构价值分配 ML 训练算力
- [[Soi-WarpSpecialization-OSDI26]] — Soi 等：把软件流水与 warp 特化统一为约束求解，自动推导 Tensor Core GPU 的最优流水线
- [[TileLoom-OSDI26]] — TileLoom：为空间数据流加速器自动规划 tile 级程序的数据流
- [[TrainMover-OSDI26]] — TrainMover：把中断恢复的初始化搬离关键路径的弹性训练运行时
- [[UCCL-Tran-OSDI26]] — UCCL-Tran：把 RDMA 控制路径搬进软件 CPU，实现可扩展的多路径 GPU 传输层
- [[UEP-OSDI26]] — UEP：用 CPU 代理打破 GPU 与网卡的垂直绑定，实现可移植的专家并行通信
- [[Zheng-SDC-Wild-OSDI26]] — SDCHUNTER：以确定性重放定位生产训练中的 SDC 故障 GPU

##### GPU, Accelerators & Compilers (12)

- [[ADAngel-OSDI26]] — ADAngel：用自适应计算映射加速任意精度量化 LLM 推理
- [[CoPilotIO-OSDI26]] — CoPilotIO：把 CPU 当作 GPU I/O 的副驾驶以释放 GPU 算力
- [[DrsNAS-OSDI26]] — Drs.NAS：用零成本代理实现推荐系统的超高效架构搜索
- [[Hu-AppDefined-Resources-OSDI26]] — gigiprofiler：诊断应用自定义资源引发的性能问题
- [[MoonBright-OSDI26]] — MoonBright：把页表构建搬到 GPU、用"新地址"消除 TLB 同步的显存分配器
- [[NEMO-OSDI26]] — NEMO：内存控制器里可编程的匹配—更新—通知遥测引擎
- [[Nixie-OSDI26]] — Nixie：消费级 GPU 上透明高效的时间复用
- [[SANI-OSDI26]] — SANI：让移动端 AMP CPU 的所有核心都用于 DNN 推理的异构感知框架
- [[TypeCraft-OSDI26]] — TypeCraft：把数据类型与字段标注到每条访存指令上的轻量剖析器
- [[Zhong-SpecToT-OSDI26]] — SPEX：用推测式探索打破 Tree-of-Thought 的奖励依赖屏障
- [[muShell-OSDI26]] — μShell：把微内核原则搬进 FPGA shell，用 IPC 串起可复用硬件模块
- [[qTPU-OSDI26]] — qTPU：用混合张量网络统一量子—经典程序的表达、编译与运行时

##### Storage & Filesystems (12)

- [[DPA-Store-OSDI26]] — DPA-Store：利用 SmartNIC 在网数据路径加速的有序 KV 存储
- [[DeLFS-OSDI26]] — DeLFS：面向众核的去中心化日志结构文件系统
- [[DeclarativeIO-OSDI26]] — Declarative IO：用声明式接口跨越 HDD 的 IO 墙
- [[Espresso-OSDI26]] — Espresso：把 SSD 拆成 compute-end 与 data-end，用 CXL 在盘间共享算力造低价 JBOF
- [[LogDrive-OSDI26]] — LogDrive：把共享日志的持久化与定序解耦，用云存储做可组合的 RAID 式元数据层
- [[MDK-OSDI26]] — MDK：数据中心内存回收的目标与约束对调，需要一套全新工具
- [[Oxbow-OSDI26]] — Oxbow：内核、用户态与计算型 SSD 三方协同的文件系统架构
- [[SMARTTalk-OSDI26]] — SMARTTalk：把 SMART 日志翻译成趋势短语，让 LLM 能推理 SSD 健康与剩余寿命
- [[TimelockDrive-OSDI26]] — Timelock Drive：把定时锁下沉到物理块，让版本系统整体移出 TCB
- [[Umap-OSDI26]] — Umap：在分离式存储上重建 mmap，让矩阵访问回到近内存性能
- [[WiseCode-OSDI26]] — WiseCode：用模板展开结构让宽条带向量码在 100 宽条带下真正可用
- [[WriteGuards-OSDI26]] — WriteGuards：用区间级写入栅栏支撑强一致的分布式缓存

##### GC, Vector Search & Graph (12)

- [[Arctic-OSDI26]] — Arctic：首个在性能上超越锁实现的无锁自适应基数树
- [[Duhu-OSDI26]] — Duhu：让分布式数据处理框架以 pass-by-reference 直接共享分离式内存
- [[FORGE-OSDI26]] — FORGE：抑制分离式内存缓存系统的同步放大
- [[Helmsman-OSDI26]] — Helmsman：RedNote 用「聚类索引 + 全闪存 + 用户态 I/O」重建十亿级 ANNS
- [[Huang-CryptoFree-DB-OSDI26]] — ZENO：用无加密映射加速机密数据库
- [[LAH-OSDI26]] — LAH：用预训练基础模型为静态启发式配参的缓存淘汰框架（S4-FIFO）
- [[LifeLine-OSDI26]] — LifeLine：对齐对象与页生命周期的移动端 GC，用页重映射替代对象拷贝
- [[Lyu-DisaggregatedGC-OSDI26]] — DGC：把并发标记外置为共享服务，削掉 JVM 的 GC 尾延迟尖峰
- [[Merlin-OSDI26]] — Merlin：以细粒度对象刻画驱动的自适应缓存淘汰算法
- [[Pluto-OSDI26]] — Pluto：用「静态部分镜像」与「无镜像架构」把分布式图分析的镜像开销砍掉
- [[Zhang-GPU-EvolvingGraph-OSDI26]] — POEGA：用代理图 + 快照级并发，把 GPU 演化图分析从 I/O 墙搬到算力墙
- [[Zhao-GraphVectorSearch-OSDI26]] — FlowANN：把「步级依赖」拆成「节点级依赖」，让单卡 GPU 跑十亿级图向量检索

##### Memory, CXL & Tiering (11)

- [[Blowfish-OSDI26]] — Blowfish：客户机跟踪热度、宿主机搬数据，让 VM 冷内存回收进入微秒级
- [[Ichnaea-OSDI26]] — Ichnaea：基于保护键的精确、无损内存对象访问追踪框架
- [[LiteSwitch-OSDI26]] — LiteSwitch：用位置相关内存分支收割亚微秒级 CXL 停顿
- [[M3U-OSDI26]] — M3U：面向高端虚拟机 post-copy 迁移的可扩展内核内存管理
- [[MAC-OSDI26]] — MAC：把内核元数据遍历卸载到 CXL DRAM 的近数据处理，稳住长尾延迟
- [[Megalon-OSDI26]] — Megalon：在部分一致的 CXL 内存上解耦元数据，让 TB 级数据可跨主机共享
- [[OBASE-OSDI26]] — OBASE：用对象级地址空间工程修复内存分级的冷热碎片
- [[RamRyder-OSDI26]] — RamRyder：用软件定义内存通道，让云的容量与带宽解耦弹性分配
- [[Sepia-OSDI26]] — Sepia：DDIO 遇上页着色，重审「漏 DMA」问题并提升每核网络吞吐
- [[Soul-OSDI26]] — Soul：把缓存一致性在时空上「泛化」，用 GCP 实现分离式共享内存的高效同步
- [[Zeng-CompactionFree-Defrag-OSDI26]] — INFINIDEFRAG：用「无限 GPA 空间」实现虚拟化环境下的免压缩内存碎片整理

##### OS, Kernel & Virtualization (12)

- [[Arca-OSDI26]] — Arca：以 continuation 捕获为核心系统调用的面向过程操作系统
- [[GoodKit-OSDI26]] — GoodKit：把 VMI 观察者做成同 VMM 下的兄弟虚机，从内侧直接看外部
- [[Janus-OSDI26]] — Janus：为安全容器重构嵌套虚拟化，CPU 在 L1 切换、内存由 L0 托管
- [[Lamprou-Semisolates-OSDI26]] — Semisolates 与 try：在现有环境里截获并操纵不透明组件的副作用
- [[Mohabi-OSDI26]] — Mohabi：把 Firefox 的 SpiderMonkey 从浏览器中拆分出来并用 SFI 沙箱化
- [[NestedSEV-OSDI26]] — Nested SEV：在 SEV 云主机里跑受保护的 L1 与多个 L2 机密虚机
- [[Xiao-MobileCPUSched-OSDI26]] — MUSCHED：把「交互能力」变成移动端一等调度目标并落地两千万设备
- [[Xkernel-OSDI26]] — Xkernel：把内核性能常量变成可在线安全调优的旋钮
- [[jwmalloc-OSDI26]] — jwmalloc：为移动设备从零重建并用有界模型检验验证的内存分配器
- [[kSTEP-OSDI26]] — kSTEP：Linux CPU 调度器缺陷的系统刻画与确定性测试平台
- [[muUSB-OSDI26]] — μUSB：用「录制—提升—重放」为 Arm TrustZone 复用复杂 USB 驱动
- [[vBOIDs-OSDI26]] — vBOIDs：用粗粒度 BOID 抽象为容器重建 vCPU 式的调度稳定性

##### Serverless, Cloud Ops & Datacenter (15)

- [[Blink-OSDI26]] — Blink：为扁平化移动负载提供可信的性能采样与插桩框架
- [[CORESEC-OSDI26]] — CoreSec：用 PAM 式"弃权代数"做 Clos 网络的根因分析
- [[Chai-Serverless-Batch-OSDI26]] — Quark：用 Serverless 范式重构混部批处理，消除四类空闲
- [[DVLA-OSDI26]] — DVLA：面向寿命分布漂移与长寿命 VM 放置欠账的动态调度
- [[DiTing-OSDI26]] — DiTing：用中心–节点协同在云上统一日志、指标与追踪
- [[ECO-OSDI26]] — ECO：在万级机队上用 LLM 做代码效率优化的生产系统
- [[Holmes-ProcessSnapshot-OSDI26]] — Spice：用 SHELF 格式与 spliceVMA 把进程快照恢复到近热启动
- [[Jaber-StatefulModels-OSDI26]] — Jaber 等：用高保真参考模型守护 S3 API 的行为不变性
- [[Li-PowerPlanning-OSDI26]] — 硬件生命周期感知的机房电力规划：20% 超订与 PowerSight 无传感器预测
- [[LibDSE-OSDI26]] — libDSE：用分布式推测执行消除持久化执行的同步落盘开销
- [[Murakkab-OSDI26]] — Murakkab：把 Agent 工作流当作可优化计算图的资源高效编排系统
- [[MwaitSched-OSDI26]] — mwait-sched：让 mwait 空闲对 hypervisor 可见，解掉超卖的死锁
- [[PIMS-OSDI26]] — PIMS：用维护契约与机架搬迁把集群维护容量缓冲压到 3%
- [[SPADE-OSDI26]] — SPADE：面向时变外部信号的 DAG 调度与动态供给联合决策
- [[Svalinn-OSDI26]] — Svalinn：面向多资源瓶颈的模块化过载控制与内存带宽信号量

##### Networking, RDMA, eBPF & Consensus (14)

- [[Aletheia-OSDI26]] — Aletheia：用 ER 模型 + 关系代数静态检测微服务的数据完整性违规
- [[Ambulance-OSDI26]] — Ambulance：用「协议操纵的赛跑」替代超时检测，让 BFT 兼具低延迟与抗减速能力
- [[BALBOA-OSDI26]] — BALBOA：可扩展的开源 100G RoCEv2 RDMA 卸载引擎
- [[Bodega-OSDI26]] — Bodega：用 all-to-all roster lease 在任意节点、任意时刻提供本地线性一致读
- [[Cocoon-OSDI26]] — Cocoon：面向相关噪声差分隐私训练的跨 CPU/GPU/NMP 噪声历史系统架构
- [[FARLock-OSDI26]] — FARLock：在非对称 RDMA 锁上恢复严格的先到先得公平性
- [[Jetpack-OSDI26]] — Jetpack：把 1-RTT 快路径做成可插拔层，并揭示视图切换隐患
- [[Ote-OSDI26]] — Ote：从遗留 Web 应用中提取数据库访问控制策略
- [[PeeR-OSDI26]] — PeeR：让 softirq 中的延迟关键 eBPF 程序可抢占、可调度
- [[Rakaia-OSDI26]] — Rakaia：在 TCP 接收路径内做消息级调度以消除 RPC 队头阻塞
- [[SBB-OSDI26]] — SBB：用 User Interrupt 消除用户态网络运行时中的三处集中式瓶颈
- [[ValScope-OSDI26]] — ValScope：集合与值语义统一的 DBMS 逻辑错误蜕变测试
- [[Zhang-OrderedConsensus-OSDI26]] — Equal Opportunity：有序共识的公平性正确性条件与 Pompe-SRO 协议
- [[vBPF-OSDI26]] — vBPF：用晚绑定把 eBPF 虚拟化成多租户运行时

##### Verification, Testing & Security (11)

- [[Acumen-OSDI26]] — Acumen：用累加器与安全 GC 实现加密且可问责的实时协同编辑
- [[He-NeuroSymbolic-Verification-OSDI26]] — Neuro-Symbolic Proof Search：用微调小模型 + ITP 工具链把 seL4 证明自动化率推到 77.6%
- [[Incr-OSDI26]] — Incr：以「外挂式增量计算」加速 Shell 程序的重复执行
- [[Mimesys-OSDI26]] — Mimesys：用扩散模型把资源使用轨迹反解成可执行的「噪声邻居」负载
- [[Osprey-OSDI26]] — Osprey：利用内容无关性让安全计算的分页变成透明、零误预测的推测执行
- [[RT-OSDI26]] — RT：为流式 Shell 设计的正则类型系统
- [[Spain-OSDI26]] — Spain：为数值计算生成简洁证明的「近似约束」体系
- [[UCSan-OSDI26]] — UCSan：把任意 C/C++ 函数集编译成自包含可执行体的欠约束执行引擎
- [[USEC-OSDI26]] — USEC：以资源为中心、按需开启的 Linux 强制访问控制框架（生产部署 800 万端点）
- [[hS-OSDI26]] — hS：子进程粒度的 Shell 脚本推测式乱序执行
- [[iLand-OSDI26]] — iLand：在无 JIT 的 iOS 沙箱里做指令级动态二进制插桩

## Concepts（核心概念与机制，共 47 篇）

- [[AI-Agent-Systems]] — AI Agent 系统：工具调用、多智能体运行时、工作流编排与 Agentic RL 的系统层抽象
- [[ANNS]] — 近似最近邻检索：图索引与聚类索引在内存、SSD、GPU 上的取舍与 I/O 瓶颈
- [[CUDA-Graph]] — CUDA Graph 调度：整步捕获、图内协调与可抢占性之间的三角权衡
- [[CXL]] — CXL 内存扩展与互联：分层、部分一致共享、近数据计算与设备侧算力
- [[Cache-Eviction]] — 缓存驱逐：学习增强启发式、细粒度刻画与「以命中率为目标」的前提之争
- [[Chunked-Prefill]] — 分块预填充：批内切块、流水线气泡控制与全局路由的时间基准
- [[Cloud-Production-Operations]] — 云生产运营：生产轨迹如何推翻容量、隔离、超订与变更所依赖的信号
- [[Compute-IO-Overlap]] — 计算与 I/O 重叠：从 GPU 直连存储到权重流、通信重叠与发起权/完成权分离
- [[Concurrency-Bug-Detection]] — 并发缺陷检测与内存一致性：竞态、内存序与确定性重放
- [[Confidential-Computing]] — 机密计算与 TEE：机密性之外的可问责性、差分隐私效用与映射免加密
- [[Congestion-Control]] — 网络拥塞控制：端侧算法、交换机信号与 ML 流量的低熵突发
- [[Consensus-Protocols]] — 共识协议：故障检测范式（超时 vs 赛跑）、快路径可插拔性与定序正确性条件
- [[Disaggregated-Memory]] — 分离式内存与内存池化：无一致性共享内存上的对象、缓存与同步三难
- [[Disaggregated-Serving]] — 分离式推理 (PD Disaggregation)：阶段边界的三次重构与「双重分离税」
- [[Energy-Efficient-Computing]] — 能效计算：频率、SM 配额与启动时机的联合优化，以及空闲的能量账
- [[Formal-Verification]] — 形式化验证：验证成本、TCB 规模与神经符号证明生成
- [[Fuzzing]] — 模糊测试：从字节级变异到欠约束执行、变形测试与环境合成
- [[GPU-Collective-Communication]] — GPU 集合通信：控制面软件化与硬件 offload、垂直整合与可移植
- [[GPU-Memory-Management]] — GPU 显存管理：控制面下移、设备侧页表与显存气囊
- [[Graph-Processing]] — 图处理：图分析、图向量检索与图索引三条负载线上的「减法」
- [[In-Network-Computing]] — 在网计算：载体扩张与「少一次搬运」vs「多一份算力」
- [[KV-Cache]] — KV Cache 管理与卸载：缓冲税/管理税/传输税三笔账与硬件定义域判据
- [[Kernel-Scheduling]] — 内核与系统调度：调度单元语义、可调常量与「不改内核」的真相
- [[LLM-RL-Training]] — 大模型强化学习训练：解耦弹性调度 vs 单体执行流变换，与有界陈旧
- [[LLM-Serving]] — 大模型推理服务：多模型长尾、尾延迟、调度器复杂度与平台联邦
- [[Long-Context-Inference]] — 长上下文推理与训练：四重瓶颈中的上下文驻留与搬运
- [[ML-Compilers-and-Kernels]] — ML 编译与 Kernel 生成：编译期搜索 vs 运行期自适应，与复用半径
- [[Memory-Observability]] — 内存与资源可观测性：观测→动作闭环时延分层与语义获取层位
- [[Memory-Safety]] — 内存安全与隔离：可验证分配器、TCB 收缩与副作用截获
- [[Memory-Tiering]] — 分层内存管理：热度信号的双重失真与对象级布局/回收解耦
- [[MoE]] — 混合专家模型：通信可移植性、容量层外移与训练侧异构
- [[Model-Parallelism]] — 模型并行：并行度从编译期常量变为运行时变量，与表达层/调度层之争
- [[Network-Telemetry]] — 网络遥测与测量：弃权作为一等公民，与数据落中心还是端侧
- [[Prefix-Caching]] — 前缀缓存：加载 vs 重算的成本反转、延迟命中与准入侧时机
- [[Programmable-Data-Plane]] — 可编程数据平面：可编程性外溢到 DPU 核、内存控制器与内核
- [[Quantization]] — 模型与 KV Cache 量化：位划分参数化、量化进入容量账本，与瓶颈从 I/O 转向 compute
- [[RAG]] — 检索增强生成：检索、重排与上下文拼装的系统级协同
- [[RDMA]] — RDMA 远程直接内存访问：固定功能网卡的三重语义赤字与控制面归属五分方案
- [[Semantic-Caching]] — 语义缓存：以语义等价替代精确匹配的复用机制
- [[Serverless-Computing]] — Serverless 计算与冷启动优化：从 VM 边界到进程与续延边界
- [[Snapshot-Restore]] — 快照恢复与热迁移：快照粒度从 VM → 进程 → 续延的演进
- [[Sparse-Attention]] — 稀疏注意力与高效注意力：原生稀疏（DSA）带来的容量受限反转
- [[Speculative-Execution]] — 推测执行：按回滚代价分四层，净收益 = 命中×节省 − 失败×回滚 − 常驻税
- [[Static-Program-Analysis]] — 静态程序分析：在动态语言与无类型环境中的复兴
- [[Storage-Reliability]] — 存储可靠性：可靠性职责住在哪一层，与五个数量级的延迟判据
- [[VM-Isolation-and-Introspection]] — VM 隔离与内省：隔离边界重划与观察者自身放在哪
- [[eBPF]] — eBPF 内核扩展与可观测性：从一等调度对象到多租户虚拟化

## Entities（系统、框架与 Benchmark，共 30 篇）

- [[CacheBlend]] — CacheBlend：KV 复用与位置移动后的重算代价，在 OSDI 2026 中退为坐标系上的一点
- [[Ceph]] — Ceph：ATC 的「被重构对象」→ OSDI 的「纠删码插件宿主」
- [[DeepSpeed]] — DeepSpeed：ZeRO 在异构 SPMD 消融中成为代价来源
- [[ext4]] — ext4：退化为吞吐下限、CPU 效率上限与「内核免费品」保有者三重角色
- [[FaaSnap]] — FaaSnap：从「被适配的基线」到「被否定的边界」
- [[Firecracker]] — Firecracker：讨论重心从「恢复得多快」转向「该不该用 VM 做恢复边界」
- [[FlashAttention]] — FlashAttention：warp 特化求解器的对齐基准
- [[HDFS]] — HDFS：块粒度与张量粒度的错配成为新瓶颈
- [[Intel-Tofino]] — Intel Tofino：从「被编程对象」退化为「可信互连」
- [[Kata-Containers]] — Kata Containers：嵌套税被拆成内存翻译、机密性传递与可观测性三笔账
- [[Kubernetes]] — Kubernetes：角色降级为部署外壳，暴露出四个结构性缺口
- [[LLVM]] — LLVM：编译器补丁规模与版本迁移成本的新基线
- [[Linux]] — Linux：从「策略写错了」升级为「某些抽象本身不该被继承」
- [[MCP]] — Model Context Protocol：抽象上移到编排器算子与接口类型
- [[Memtis]] — Memtis：从基线到「被增强的底座 / 被替换的机制」
- [[Mooncake]] — Mooncake：跨节点 KV 池范式的适用域被带宽与 KV-to-compute 比封定
- [[NCCL]] — NCCL：集合通信的所有权与 RCCL/NCCL 生态分裂
- [[P4]] — P4：可编程性外溢到内存控制器，且「可编程 ≠ 可迭代」
- [[QEMU]] — QEMU：收缩为「外科手术式修改的控制面 + 设备模型」
- [[RULER]] — RULER：长上下文评测基准
- [[Redis]] — Redis：从「被重写对象」到「尾延迟标尺」
- [[RocksDB]] — RocksDB：瓶颈层级整体上移，评测口径出现分裂
- [[SGLang]] — SGLang：从「被改写的调度器」到「被包裹的运行时」
- [[SeBS]] — SeBS：使用维度从语言/隔离迁移到数据局部性与负载合成
- [[ServerlessLLM]] — ServerlessLLM：从「冷启动基线」退化为「一个组件」
- [[SurfaceFlinger]] — SurfaceFlinger：从优化对象变成延迟常数
- [[TensorRT-LLM]] — TensorRT-LLM：KV 缓存粒度成为新软肋，评价轴转移
- [[Triton]] — Triton：内核 DSL 的生成目标与性能对标物
- [[WebRTC]] — WebRTC：实时通信协议栈与带宽估计基准
- [[vLLM]] — vLLM：执行模型被 runtime 下沉、编译期上移与整体替换三面包夹

## Syntheses（对比、综述与专题沉淀，共 2 篇）

- [[ATC-2026]] — ATC 2026 会议全景综述：135 篇论文的方向分布、八大领域技术脉络、关键共识与开放争议。
- [[OSDI-2026]] — OSDI 2026 会议全景综述：136 篇论文的方向分布、十一大领域技术脉络、跨会议反转与开放争议。
