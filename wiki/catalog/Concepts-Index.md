---
type: catalog
title: 核心概念索引（60 篇）
updated: 2026-11-30
---

# 核心概念索引（60 篇）

跨论文提炼的系统机制与技术主题目录。返回首页见 [[index]]。

- [[AI-Agent-Systems]] — AI Agent 系统：工具调用、多智能体运行时、工作流编排与 Agentic RL 的系统层抽象
- [[Agent-Memory]] — 智能体记忆：窗口外状态的写入/检索/失效三笔账，复用单位从内容上移到计划转移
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
- [[Datacenter-Network-Design]] — 数据中心网络架构与运营：拓扑、卸载点、设计到配置的物化与运维孪生四层嵌套
- [[Diffusion-LLM]] — 扩散语言模型：并行去噪的步数与双向注意力不可缓存，两条独立的一阶延迟项
- [[Disaggregated-Memory]] — 分离式内存与内存池化：无一致性共享内存上的对象、缓存与同步三难
- [[Disaggregated-Serving]] — 分离式推理 (PD Disaggregation)：阶段边界的三次重构与「双重分离税」
- [[Energy-Efficient-Computing]] — 能效计算：频率、SM 配额与启动时机的联合优化，以及空闲的能量账
- [[Federated-Learning]] — 联邦学习：通信字节、保证强度、掉线与异构四量互挤，与可验证的归因/遗忘证据
- [[Formal-Verification]] — 形式化验证：验证成本、TCB 规模与神经符号证明生成
- [[Fuzzing]] — 模糊测试：从字节级变异到欠约束执行、变形测试与环境合成
- [[GPU-Collective-Communication]] — GPU 集合通信：控制面软件化与硬件 offload、垂直整合与可移植
- [[GPU-Memory-Management]] — GPU 显存管理：控制面下移、设备侧页表与显存气囊
- [[Generative-Media-Systems]] — 生成式媒体系统：逐帧 deadline、访存受限与可连续度量的质量三件套
- [[Graph-Processing]] — 图处理：图分析、图向量检索与图索引三条负载线上的「减法」
- [[In-Network-Computing]] — 在网计算：载体扩张与「少一次搬运」vs「多一份算力」
- [[KV-Cache]] — KV Cache 管理与卸载：缓冲税/管理税/传输税三笔账与硬件定义域判据
- [[Kernel-Scheduling]] — 内核与系统调度：调度单元语义、可调常量与「不改内核」的真相
- [[LLM-Agentic-Optimization]] — LLM 驱动的系统优化：外部判据回路替代人工调参，收益主要来自搜索成本
- [[LLM-RL-Training]] — 大模型强化学习训练：解耦弹性调度 vs 单体执行流变换，与有界陈旧
- [[LLM-Serving]] — 大模型推理服务：多模型长尾、尾延迟、调度器复杂度与平台联邦
- [[Long-Context-Inference]] — 长上下文推理与训练：四重瓶颈中的上下文驻留与搬运
- [[ML-Compilers-and-Kernels]] — ML 编译与 Kernel 生成：编译期搜索 vs 运行期自适应，与复用半径
- [[ML-Hardware-Codesign]] — 软硬件协同设计：对称缩放停止后，收益只能从算法结构与硬件瓶颈的对齐处挤出来
- [[ML-Performance-Modeling]] — 性能建模：唯一能在系统做完之前给出答案的手段，与 profiler/benchmark 分工
- [[Memory-Observability]] — 内存与资源可观测性：观测→动作闭环时延分层与语义获取层位
- [[Memory-Safety]] — 内存安全与隔离：可验证分配器、TCB 收缩与副作用截获
- [[Memory-Tiering]] — 分层内存管理：热度信号的双重失真与对象级布局/回收解耦
- [[Microservice-Systems]] — 微服务与集群管理：冗余容量、控制面可扩展性、收益外推与运维程序可靠性
- [[MoE]] — 混合专家模型：通信可移植性、容量层外移与训练侧异构
- [[Model-Parallelism]] — 模型并行：并行度从编译期常量变为运行时变量，与表达层/调度层之争
- [[Network-Telemetry]] — 网络遥测与测量：弃权作为一等公民，与数据落中心还是端侧
- [[On-Device-Inference]] — 端侧推理：存储、算力、能源与软件栈四条硬边界同时收紧
- [[Prefix-Caching]] — 前缀缓存：加载 vs 重算的成本反转、延迟命中与准入侧时机
- [[Programmable-Data-Plane]] — 可编程数据平面：可编程性外溢到 DPU 核、内存控制器与内核
- [[Quantization]] — 模型与 KV Cache 量化：位划分参数化、量化进入容量账本，与瓶颈从 I/O 转向 compute
- [[RAG]] — 检索增强生成：检索、重排与上下文拼装的系统级协同
- [[RDMA]] — RDMA 远程直接内存访问：固定功能网卡的三重语义赤字与控制面归属五分方案
- [[Real-Time-Media]] — 实时媒体传输与会话控制：同一 deadline 下的编码器、传输与边缘成本结构
- [[Semantic-Caching]] — 语义缓存：以语义等价替代精确匹配的复用机制
- [[Serverless-Computing]] — Serverless 计算与冷启动优化：从 VM 边界到进程与续延边界
- [[Snapshot-Restore]] — 快照恢复与热迁移：快照粒度从 VM → 进程 → 续延的演进
- [[Sparse-Attention]] — 稀疏注意力与高效注意力：原生稀疏（DSA）带来的容量受限反转
- [[Speculative-Execution]] — 推测执行：按回滚代价分四层，净收益 = 命中×节省 − 失败×回滚 − 常驻税
- [[Static-Program-Analysis]] — 静态程序分析：在动态语言与无类型环境中的复兴
- [[Storage-Reliability]] — 存储可靠性：可靠性职责住在哪一层，与五个数量级的延迟判据
- [[Traffic-Engineering]] — 流量工程与路由优化：目标函数可解性、执行位置、容量不确定性与域间引流
- [[VM-Isolation-and-Introspection]] — VM 隔离与内省：隔离边界重划与观察者自身放在哪
- [[Wireless-Networks]] — 无线与移动网络：标准与实现的自由度、最后一跳排队、频谱与多连接
- [[eBPF]] — eBPF 内核扩展与可观测性：从一等调度对象到多租户虚拟化
