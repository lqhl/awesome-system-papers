---
type: catalog
title: NSDI 2026 论文目录（150 篇）
updated: 2026-11-30
---

# NSDI 2026 论文目录（150 篇）

本页收录 USENIX NSDI 2026 全部 150 篇论文笔记索引。领域全景分析与跨会议对照见 [[NSDI-2026]]，返回首页见 [[index]]。

## LLM 推理服务与 Agent 系统 (12)

- [[Symphony-NSDI26]] — Symphony：把 KV cache 存储从 GPU 解耦出去，用「建议请求」这类预取提示把搬运移出关键路径并做请求级负载均衡
- [[PlanetServe-NSDI26]] — PlanetServe：用去中心化 overlay 汇聚贡献者的算力做 LLM 服务，同时解决组织、隐私与转发三个问题
- [[SwiftEP-NSDI26]] — SwiftEP：消除冗余 buffer 拷贝并用 TMA 卸载，降低 MoE 专家并行的 SM 占用、打满互联带宽
- [[DroidSpeak-NSDI26]] — DroidSpeak：首次让一个模型复用另一个同源微调变体的前缀 KV cache
- [[HydraServe-NSDI26]] — HydraServe：用模型预分发与冷启动阶段重叠压低公有云 Serverless LLM 的冷启动
- [[Agentix-NSDI26]] — Agentix：把 LLM Agent 当通用程序来服务，同时消除单请求与程序两级的队头阻塞
- [[FlexLLM-NSDI26]] — FlexLLM：在 token 粒度融合推理与前缀微调的计算，让共享 GPU 同时满足两类 SLO
- [[Cortex-NSDI26]] — Cortex：为 LLM Agent 的跨区域知识访问建语义感知缓存，替代精确匹配缓存
- [[Libra-NSDI26]] — Libra：以微请求为单位灵活划分与调度，让共存式与分离式部署同时拿到低尾延迟与高吞吐
- [[FastServe-NSDI26]] — FastServe：利用自回归特性做逐输出 token 的抢占式调度，消除 run-to-completion 的队头阻塞
- [[ServeGen-NSDI26]] — ServeGen：生产 LLM 服务负载的刻画与可生成模型，替代失真的合成 trace
- [[JITServe-NSDI26]] — JITServe：在请求的输入/输出长度等信息不精确时仍做 SLO 感知的调度决策

## LLM 训练、后训练与集合通信 (12)

- [[Checkmate-NSDI26]] — Checkmate：数据并行中 checkpoint 所需信息已存在于网络梯度里，用多播把梯度同时送给 CPU 影子集群实现零停顿
- [[MoEvement-NSDI26]] — MoEvement：面向 MoE 的稀疏内存 checkpoint：跨迭代轮转快照专家子集，配增量恢复
- [[RollPacker-NSDI26]] — RollPacker：用 tail batching 把长尾响应折叠进少数「长轮次」，在不放宽同步语义的前提下消除 rollout 气泡
- [[HeteCCL-NSDI26]] — HeteCCL：把异构集群拓扑建模后合成近最优集合通信调度，兼顾效率与合成速度
- [[FAST-NSDI26]] — FAST：面向 All-to-All(v) 的高效调度器：服务器内重平衡抗倾斜、跨层约束抗 incast
- [[Di-PS-NSDI26]] — Di-PS：跨集群异步异构训练的系统—算法协同：容忍网络波动与算力异构，同时稳住收敛
- [[Symi-NSDI26]] — Symi：解耦 MoE 的模型参数与优化器状态，把专家负载不均从根上消掉
- [[PipeMorph-NSDI26]] — PipeMorph：抑制慢通信在流水线里引发的多米诺式级联气泡与 GPU kernel 队头阻塞
- [[RLBoost-NSDI26]] — RLBoost：用可抢占云资源承载 RL rollout，在不改训练语义的前提下大幅降本
- [[MuxTune-NSDI26]] — MuxTune：把多个 PEFT 任务的骨干做时空复用，同时消除小算子低利用率与通信停顿
- [[ForestColl-NSDI26]] — ForestColl：以广播/聚合生成树为调度骨架，对任意拓扑生成理论吞吐最优的集合通信
- [[DistRS-NSDI26]] — DistRS：把 RLVR 的奖励计算解耦成独立服务，并用批级约束做资源高效调度

## AI 集群可靠性、排障与仿真 (5)

- [[Flare-NSDI26]] — Flare：千卡以上 LLM 训练的全栈可扩展追踪守护进程 + 自动异常诊断引擎
- [[Eroica-NSDI26]] — Eroica：首个覆盖全机群、可在线运行的模型训练性能排障系统
- [[Wormhole-NSDI26]] — Wormhole：用记忆化与前向快进跳过训练仿真中的非稳态段与稳态段，保真度不变而算力大降
- [[Phantora-NSDI26]] — Phantora：让真实的 ML 框架代码直接跑在仿真器里，避免为性能估算重写系统
- [[Arcadia-NSDI26]] — Arcadia：面向前沿 AI 网络跨层设计与运维的大规模高保真仿真平台

## 拥塞控制与传输层 (13)

- [[FRCC-NSDI26]] — FRCC：只编码流数量而非易被噪声污染的拥塞信号，首次给出抖动下无饥饿的可证明公平性界
- [[Unum-NSDI26]] — Unum：用 Transformer 自注意力学习统一网络状态嵌入，替代瞬时值/滑动平均这类粗糙状态估计
- [[CCC-NSDI26]] — CCC：延迟型拥塞控制在调速率时同时判断「拥塞信息推导」本身是否可信
- [[XO-NSDI26]] — XO：把 L7 负载均衡的传输与请求处理按请求粒度下放到后端服务器，省掉代理的 CPU 与网络开销
- [[CCEval-NSDI26]] — CCEval：用置信区间与自适应试验次数，让 DCN 拥塞控制评测从个位数试验变成可置信估计
- [[Santa-NSDI26]] — Santa：按期望吞吐—延迟权衡给流分组排队，用多队列 AQM 近似隔离异构拥塞控制
- [[BURST-NSDI26]] — BURST：让软件 RDMA 能与商用 RNIC 互通，同时保住性能与可扩展性
- [[Mortise-NSDI26]] — Mortise：按实时网络状态在线调优规则型拥塞控制的参数以最大化 QoE
- [[PolicyCache-NSDI26]] — PolicyCache：流内学习：策略的训练与执行都限制在单条流内，兼顾响应速度与泛化
- [[KeepON-NSDI26]] — KeepON：在标准（非 TSN）网卡上通过驱动与调度支持确定性流量，免除专用硬件
- [[Oscar-NSDI26]] — Oscar：不依赖精确 INT 等特殊网络功能，也能 O(1) 步收敛的 DCN 拥塞控制
- [[Titrate-NSDI26]] — Titrate：不假设队列组成、也不要求端主机配合，即可控制 Internet 路由器的排队时延
- [[R-TCP-NSDI26]] — R-TCP：针对运营商限速网络中 TCP 过度重传（常超 20%）做端到端优化

## 流量工程与路由控制 (10)

- [[Matryoshka-NSDI26]] — Matryoshka：把逻辑 DCN 设计自动物化为可下发的具体交换机配置，填补设计到部署之间的空白
- [[Net-P4ct-NSDI26]] — Net-P4ct：把 WAN 带宽公平分配与 QoS 执行下沉到 P4 交换机数据面，消除主机侧盲区流量与资源开销
- [[Hedge-NSDI26]] — Hedge：把光网络波长级故障建模为概率容量，做链路局部 + 全网两层韧性
- [[SLATE-NSDI26]] — SLATE：把跨地理集群的微服务请求路由当作全局流量工程问题求解
- [[Geminet-NSDI26]] — Geminet：学习与拓扑无关的对偶更新算子，让 ML 流量工程能应对拓扑变化且开销轻
- [[SSDO-NSDI26]] — SSDO：顺序源—目的优化的无求解器算法，把大规模 DCN 内流量工程拆成可扩展子问题
- [[ZooRoute-NSDI26]] — ZooRoute：候选路径预置 + overlay 主动重路由，让云商替租户兜住快速故障切换
- [[PlanB-NSDI26]] — PlanB：把 IPv6 最长前缀匹配还原为二维搜索，用线性化 B+ 树做软件查表
- [[AnyPro-NSDI26]] — AnyPro：系统化利用 AS-path prepending 求全局最优 anycast 引流配置，并保持运营偏好
- [[Starfish-NSDI26]] — Starfish：为数百到数千台服务器的小规模数据中心做拓扑与路由协同设计

## 数据中心与云网络运营 (13)

- [[Bifrost-NSDI26]] — Bifrost：用 RTT 感知多路径可靠传输替代 VPC 内 guest 侧 TCP，救回不稳定的尾延迟敏感业务
- [[ZOC-NSDI26]] — ZOC：用软件定义虚拟 SmartNIC 把通用服务器变成支持裸金属与虚拟化的云物理机
- [[Harp-NSDI26]] — Harp：不依赖特定硬件或传输协议的轻量软件故障检测与快速重路由，已在腾讯云跑两年以上
- [[ExpressBackbone-NSDI26]] — ExpressBackbone：Meta 全球骨干在多平面 SDN 上的多维控制演进，应对流量增长与 AI 负载下的利用率与恢复
- [[OpticalWAN-Tuning-NSDI26]] — OpticalWAN-Tuning：为 ISP 光骨干建高斯噪声模型并搜索放大器增益，现网单波长 SNR 提升 2 dB
- [[OpenOptics-NSDI26]] — OpenOptics：用 time-flow table 抽象解耦光 DCN 软硬件，让光网络研究可复现、可组合
- [[SyncWise-NSDI26]] — SyncWise：首个为可重构光 DCN 定制的误差感知时间同步协议，给出精度上界
- [[CStar-NSDI26]] — CStar：用隧道封装把多租户 NFV 支持从 vSwitch 迁到 NF VM，配合混合数据面卸载
- [[MirrorNet-NSDI26]] — MirrorNet：覆盖控制器、数据面与流量的软件定义 WAN 生产级仿真孪生
- [[Janus-NSDI26]] — Janus：在 peering 边缘引入可编程交换机，同时处理入向与出向流量并抵御恶意流量
- [[MirSwitch-NSDI26]] — MirSwitch：面向白盒交换机模块化拼装的可组合仿真框架，而非单体黑盒固件模拟
- [[DashSmartSwitch-NSDI26]] — DashSmartSwitch：DASH 不可变可配的编程模型 + uni-box SmartSwitch，替换膨胀的 DPU 池
- [[REAL-NSDI26]] — REAL：用未修改的路由器容器获得控制面仿真精度，同时把资源开销压到仿真器水平

## 可编程数据面与网络测量 (13)

- [[SketchPipe-NSDI26]] — SketchPipe：多流水线交换机上的无分割 sketch 放置，消除切片重复测量与负载倾斜导致的精度损失
- [[MuView-NSDI26]] — MuView：把微服务指标数据面搬到贴近业务的 IPU 上，用流式 sketch 换掉粗粒度采样与海量存储
- [[NanoPL-NSDI26]] — NanoPL：复杂数据面应用代码量比 L1 I-cache 大两个数量级，用重排包处理逻辑的执行模型消解前端停顿
- [[Fenix-NSDI26]] — Fenix：交换机 ASIC 提特征、FPGA 跑 DNN 的混合在网推理，用令牌桶控制特征流速率匹配两侧带宽
- [[BayWatch-NSDI26]] — BayWatch：用动态贝叶斯网络同时处理负载均衡响应分布与时序信息，提升 Internet 拓扑监测完整性
- [[Skyline-NSDI26]] — Skyline：把「覆盖率」当成一等目标，按流量方向、故障生命周期与租户三个维度分解 Internet 监测需求
- [[CascadeNet-NSDI26]] — CascadeNet：把流聚合成时间序列再做级联建模，让合成流量保住真实的时间动态
- [[TurboTest-NSDI26]] — TurboTest：把测速提前终止建模为最优停止问题，学出「何时够了」的判定
- [[SpliDT-NSDI26]] — SpliDT：按需计算特征的决策树分区方案，突破数据面模型的特征数量上限
- [[Iris-NSDI26]] — Iris：用 Rust DSL 编译流量分析应用，跨任务消除冗余逻辑以支撑数百并发分析
- [[Queue-Mem-NSDI26]] — Queue-Mem：论证 NF 包载荷「存在哪」（网卡 vs 远端内存）对太比特级系统能耗的决定性影响
- [[MORP4-NSDI26]] — MORP4：可编程的动态网络望远镜，对抗地址空间侵蚀与望远镜黑名单
- [[PrvTel-NSDI26]] — PrvTel：用领域定制的变分自编码器替代原始遥测留存，兼顾隐私、成本与查询保真

## 验证、测试与配置正确性 (13)

- [[Themis-Race-NSDI26]] — Themis-Race：静态分析找潜在竞态 + LLM 生成测试 + 定向模糊测试精化参数，检测分布式并发 bug
- [[UpFuzz-NSDI26]] — UpFuzz：针对升级场景的高初始化成本，精准挑选可能触发数据格式不兼容的升级路径去测
- [[NetNomos-NSDI26]] — NetNomos：从网络数据自动学出一阶逻辑规则，并在解码期用 SMT 强制执行，约束生成式 ML 的输出
- [[MetaEase-NSDI26]] — MetaEase：直接分析启发式源码而非要求形式化建模，用符号引导搜索找最坏输入
- [[CrossCheck-NSDI26]] — CrossCheck：在 SDN 控制器输入进入网络前做合法性校验，避免控制面 bug 演化为现网中断
- [[Fest-NSDI26]] — Fest：受灰盒模糊测试启发的反馈引导自适应调度生成，测试分布式系统形式模型
- [[PilotExecution-NSDI26]] — PilotExecution：基于 75 起真实恢复故障，提出在生产系统中就地「试运行」恢复动作的执行模型
- [[NIDS-Rule-NSDI26]] — NIDS-Rule：系统化验证 NIDS 规则的「意图」与实际执行之间的差距
- [[Eywa-NSDI26]] — Eywa：用 LLM 从 RFC 等自然语言源自动构建协议模型，并抑制幻觉、降低人工建模门槛
- [[FPerf-NSDI26]] — FPerf：用计数抽象让竞争点的性能验证能扩展到真实缓冲容量（几十包以上）
- [[Iceberg-NSDI26]] — Iceberg：用即时摘要（JIT summarization）自动验证 DNS 权威引擎实现
- [[S2Sim-NSDI26]] — S2Sim：从错误配置推导一组「契约」，再用选择性符号仿真系统化诊断并修复路由配置
- [[FIDEX-NSDI26]] — FIDEX：追踪重写过程，准确识别存档系统在哪些页面违反保真度并定位到具体 bug

## 存储、内存解耦与缓存 (15)

- [[Sandook-NSDI26]] — Sandook：机架级块存储把所有 SSD 性能波动（磨损、读写干扰、GC）放到一个逻辑集中架构里统一调度
- [[MemChannel-NSDI26]] — MemChannel：为交换机式 CXL 内存池建端到端传输层，治理主机内竞争、fabric 拥塞与主机—远端 DIMM 交互
- [[StillWater-NSDI26]] — StillWater：定位云块存储尾延迟根因是少数 VD 引发的突发，用轻量双桶限流抑制
- [[PipelineCache-NSDI26]] — PipelineCache：把缓存策略拆成一组正交流水线阶段，按各阶段偏差自适应分配空间并处理 delayed hits
- [[StreamBus-NSDI26]] — StreamBus：把网络变成文件系统之下的语义虚拟存储总线，让应用无需安装即可按需流式执行
- [[PD3-NSDI26]] — PD3：让 DPU 在处理请求前把远端数据预取过来，从源头消除计算侧 cache miss
- [[XLL-NSDI26]] — XLL：用键值分离的共享日志消除共识层与本地 DB 日志之间的跨层重复写
- [[NVMeoF-SAN-NSDI26]] — NVMeoF-SAN：对比 switched 与 switchless SAN，并提出 INT 辅助的对称路由做流量控制协同设计
- [[ZipLLM-NSDI26]] — ZipLLM：基于 Hugging Face 全量刻画，让模型感知的去重与压缩互补生效
- [[OneSidedMW-NSDI26]] — OneSidedMW：用 RNIC 卸载在远端内存侧实现高效、灵活且安全的内存管理
- [[FalconFS-NSDI26]] — FalconFS：发现深度学习流水线里客户端元数据缓存反而有害，改用无状态客户端
- [[DistVS-NSDI26]] — DistVS：用计算—内存解耦的三层存储布局，缓解向量检索的存储与细粒度 IO 成本
- [[Themis-Buffer-NSDI26]] — Themis-Buffer：把缓冲管理与包调度联动，避免 HBM 混合缓冲里「把丢弃转成延迟」的老问题
- [[Pyrocumulus-NSDI26]] — Pyrocumulus：用 SmartNIC 在迁移中同时守住一致性与性能，支持本地盘 VM 在线迁移
- [[Octopus-NSDI26]] — Octopus：打破「pod 必须全互联」的假设，用稀疏拓扑改造 CXL 内存 pod

## 视频分发与视频分析 (8)

- [[Morphe-NSDI26]] — Morphe：借助视觉基础模型的视频理解能力做生成式流媒体，在差网下同时保住时延与视觉保真
- [[CacheCatalyst-NSDI26]] — CacheCatalyst：高速网络下延迟取代带宽成为瓶颈，重设计缓存再验证路径以消掉其延迟代价
- [[Remembrall-NSDI26]] — Remembrall：针对 SoC GPU 的统一内存与带宽约束，用内存换精度重构视频分析流水线
- [[AZEEM-NSDI26]] — AZEEM：用少样本预测为新设备快速推荐播放参数，替代昂贵的逐设备贝叶斯优化
- [[Medley-NSDI26]] — Medley：直播无法预载，针对 CDN 节点间（midgress）带宽做协同优化
- [[HCDN-NSDI26]] — HCDN：用协同流调度降低直播 CDN 的交付成本
- [[HyperEdge-NSDI26]] — HyperEdge：把闲置边缘设备与常规 CDN 融合，用容错调度吃到边缘的成本优势
- [[Ava-NSDI26]] — Ava：用 VLM + agent 编排突破上下文窗口，做开放式超长视频分析

## 实时通信、云游戏与无线边缘 (14)

- [[KDC-NSDI26]] — KDC：用多模态基础模型把源数据抽象成语义 token 传输，让通信目标对齐下游任务而非逐比特重建
- [[BBC-NSDI26]] — BBC：用 BLE 硬件直接收发原始 FSK 比特、其余 Classic 操作在驱动里模拟，让 BLE 芯片接经典耳机
- [[Blade-NSDI26]] — Blade：发现 Wi-Fi 竞争控制标准导致短时投递干旱，做自适应竞争控制压低云游戏/XR 尾延迟
- [[Stimpack-NSDI26]] — Stimpack：观察到有损传输下高画质渲染的边际收益递减，自适应下调渲染开销换边缘服务器密度
- [[RASC-NSDI26]] — RASC：为智能空间的 IoT 动作提供 Request-Acknowledge-Start-Complete 抽象，补上可观测性与可编程性
- [[QCON-NSDI26]] — QCON：利用商用 5G 多连接（同时连多个基站）做 QoE 感知的实时视频流调度
- [[RFID-RSSI-NSDI26]] — RFID-RSSI：揭示 RFID 读数里的 RSSI 压缩偏差，用动态 RCS 建模与标签内在功率指标向上修正整栈
- [[MAE-NSDI26]] — MAE：让视频编码器更快收敛到新目标码率，消除 RTC 尾延迟的内容源侧根因
- [[Syntra-NSDI26]] — Syntra：从符号模型与声明式性能目标自动合成跨层（码率/CC/跳帧/FEC）联合控制器
- [[Law-NSDI26]] — Law：从分层排队、速率自适应与重传三处系统性原因消除 Wi-Fi 家宽链路延迟抖动
- [[eXpressSFU-NSDI26]] — eXpressSFU：测量发现 SFU 处理时延 79% 来自加密/内存/IO，用 SmartNIC 卸载换扩展性
- [[LADR-NSDI26]] — LADR：从生产测量定位云游戏丢包根因（基础设施偏好），再做精准 FEC 与恢复
- [[GOODPUT-NSDI26]] — GOODPUT：用 ML 预测 goodput 需求 + 实时频谱感知，求解 AP 信道分配/绑定与站点映射
- [[SMEC-NSDI26]] — SMEC：不依赖 RAN—边缘协调，也能在商用 5G MEC 里做 SLO 感知调度

## 安全、隐私与共识 (12)

- [[OTMPSI-NSDI26]] — OTMPSI：单收集方的 over-threshold 多方隐私求交，让协作式入侵检测在不暴露 IP 明文的前提下找共同地址
- [[Obsidian-NSDI26]] — Obsidian：恶意模型下可用的安全二价拍卖：MPC 友好的编码与延迟隐藏使其满足在线广告时延
- [[AFCSecurity-NSDI26]] — AFCSecurity：首个针对 6 GHz AFC 频谱协调系统的信任假设分析与实际攻击
- [[Lemonshark-NSDI26]] — Lemonshark：把 DAG 重新解释到交易粒度，识别「足够但非必要」的提交条件，让非 leader 区块也能早终结
- [[SketchVision-NSDI26]] — SketchVision：用视觉启发的 sketch 编码包级时序，再以扩散模型做生成式推断，在边缘识别 slow-and-low 威胁
- [[KrakenGuard-NSDI26]] — KrakenGuard：把 eBPF 访问控制从粗粒度 capability 细化为程序与钩子级别，支撑多租户隔离
- [[Wallet-NSDI26]] — Wallet：把机密虚拟机与函数执行模型真正融合的轻量机密 Serverless 方案
- [[EZ-SAVE-NSDI26]] — EZ-SAVE：首次横向评估多种易部署 SAV 方案大规模落地的实际效果
- [[Canopy-NSDI26]] — Canopy：可编程交换机做预处理再交给下游检测服务器集群，把 DDoS 检测推到 100 Tbps 级
- [[Securitas-NSDI26]] — Securitas：学习引导的分片 + 插入混合混淆，并可在 Tofino/FPGA/eBPF 多种数据面落地
- [[cc-pipe-NSDI26]] — cc-pipe：用并发无冲突流水线打破 RPKI 数据供应链中 RP 校验单体的瓶颈
- [[SwitchBFT-NSDI26]] — SwitchBFT：借交换机做包源认证与共识执行，去掉签名开销并让 BFT 达到 CFT 速度

## Serverless、微服务与集群管理 (10)

- [[Uber-Failover-NSDI26]] — Uber-Failover：按业务重要性分级容灾，用非关键服务复用关键服务的冗余缓冲，取代统一的 2× 容量模型
- [[WasmServerless-NSDI26]] — WasmServerless：在 Serverless 栈中分层集成 Wasm，兼顾隔离效率、启动速度与既有云平台的互操作
- [[OperatorReliability-NSDI26]] — OperatorReliability：基于 412 起真实故障刻画 Kubernetes operator 程序的可靠性来源与设计挑战
- [[SpareCPU-NSDI26]] — SpareCPU：在不牺牲延迟敏感容器尾延迟的前提下，收割临时空闲的 CPU 核跑延迟容忍负载
- [[MoCE-NSDI26]] — MoCE：把根因分析从「造算法」变成「造系统」：上下文感知专家混合支撑覆盖度与可扩展性
- [[Fractal-NSDI26]] — Fractal：为未修改的 shell 脚本提供容错分布式执行：区分副作用区、子图级进度追踪与 exactly-once
- [[KubeDirect-NSDI26]] — KubeDirect：绕开 API Server 的消息传递瓶颈，让原生 Kubernetes 撑住 FaaS 突发扩容
- [[Galileo-NSDI26]] — Galileo：用运行时「性能鲁棒性证书」为控制器决策提供尾部延迟的统计界
- [[Slowpoke-NSDI26]] — Slowpoke：不依赖 tracing 与调用图先验，也能回答「优化某服务能带来多少端到端吞吐」
- [[HybridMesh-NSDI26]] — HybridMesh：软硬协同卸载 service mesh 入口网关的流量分析与转发路径
