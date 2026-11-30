---
type: catalog
title: OSDI 2026 论文目录（136 篇）
updated: 2026-11-30
---

# OSDI 2026 论文目录（136 篇）

本页收录 USENIX OSDI 2026 全部 136 篇论文笔记索引。领域全景分析与跨会议对照见 [[OSDI-2026]]，返回首页见 [[index]]。

## LLM Serving & AI Infra (13)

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

## LLM Training & RL Post-Training (12)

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

## Training Reliability, Energy & Cluster Ops (12)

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

## GPU, Accelerators & Compilers (12)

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

## Storage & Filesystems (12)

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

## GC, Vector Search & Graph (12)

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

## Memory, CXL & Tiering (11)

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

## OS, Kernel & Virtualization (12)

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

## Serverless, Cloud Ops & Datacenter (15)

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

## Networking, RDMA, eBPF & Consensus (14)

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

## Verification, Testing & Security (11)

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
