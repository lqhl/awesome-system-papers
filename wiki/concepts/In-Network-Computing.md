---
type: concept
title: 网内计算与可编程数据平面
aliases: ["In-Network Computing", "Programmable Data Plane", "Programmable Switches"]
tags: [in-network-computing, programmable-data-plane, programmable-switches, p4, fpga, rdma, sketch]
updated: 2026-11-29
---

# 网内计算与可编程数据平面 (In-Network-Computing)

网内计算（In-Network Computing, INC）与可编程数据平面（Programmable Data Plane）旨在将传统上由端侧主机 CPU 承担的网络协议状态维护、流量调度、集合通信加速、遥测分析乃至应用层算子执行，下沉至处于网络路径上的可编程交换机 ASIC（如基于 PISA/RMT 架构的 Intel Tofino / Tofino2）或网络直连硬件加速器（如无主机 FPGA）中，以线速（数百 Gbps 至 Tbps 级）和纳秒至微秒级延迟完成计算与转发协同。

## 1. 问题空间与硬件约束

将计算引入网络数据平面的核心驱动力，在于端侧通用处理路径已无法匹配高速网络与分布式系统的增长需求：
1. **主机 CPU 与 PCIe 瓶颈**：在微秒级 Serverless 函数调用与 TB 级深度学习推荐模型（DLRM）训练中，RPC/驱动软件控制面、PCIe DMA 搬运以及端侧局部视野导致的冗余流量占据了主导开销（例如 [[EMDedup-ATC26]] 中跨节点 all-to-all 占 Criteo 训练/推理迭代时间的 60%/65%；[[fRAC-ATC26]] 中传统 CPU–FPGA DMA 与驱动 API 调用耗时数十微秒，远超算子本身执行时间）。
2. **网络在途（In-Path）全局视野优势**：交换机位于流量汇聚点，天然掌握跨流、跨节点的全局状态，能够实现端侧单主机无法完成的多点去重、亚 RTT 级多路径拥塞汇总与在途丢包识别（[[SAIL-ATC26]]、[[CAVER-ATC26]]、[[EMDedup-ATC26]]）。

然而，数据平面硬件并非通用图灵机，线速转发目标施加了严苛的物理约束：
- **流水线深度与单阶段访存限制**：RMT 交换机流水线级数固定（Tofino1 为 12 级，Tofino2 为 20 级），数据包单向通过且同一寄存器数组在一个 stage 内仅能访问一次（通常限 64 B 或固定位宽对齐），无法直接回访前序 stage 或编写循环（[[LifeSketch-ATC26]]、[[UniSketch-ATC26]]、[[CAVER-ATC26]]、[[Resi-DINC-ATC26]]）。
- **片上算子与内存天花板**：交换机 ASIC 缺乏原生浮点、对数与除法指令，SRAM（Tofino1 约 15 MB，Tofino2 不超过 20 MB）与 PHV 资源极其有限；多应用共存时，基础转发逻辑（如 `switch.p4`）即可消耗约 70% 资源，生产交换机实测 stage 利用率达 100%、SRAM 利用率达 39.5%–98.8%（[[Medivh-ATC26]]）。
- **无主机 FPGA 的流式与重配置约束**：虽然 FPGA 可承载完整硬件 TCP/IP 栈与复杂计算算子，但其片上 BRAM 容量有限，且硬件流水线无法像 CPU 进程那样廉价上下文切换，分片等待易导致加速器空转（invocation bubbles）（[[fRAC-ATC26]]）。

---

## 2. 技术谱系与核心机制分类

围绕上述物理约束，ATC 2026 的 8 篇代表性研究覆盖了从传输辅助、计算卸载、草图遥测到分布式运行时的完整网内计算技术栈：

### 2.1 在网传输辅助与拥塞感知选路
- **跨组件解耦的精准丢包恢复（[[SAIL-ATC26]]）**：针对长距跨数据中心 RDMA 中 BDP（约 500 MB）远超交换机片上缓冲（20–200 MB）与 RNIC 窗口（约 512 包）的扩展性瓶颈，SAIL 不在 DCI 交换机缓存乱序载荷，而是通过**宏流聚合 + 延迟元数据捎带（delayed-piggyback）**在交换机侧以常量空间实现 $O(1)$ 丢包识别（仅需 **360 B SRAM** 与 **31.2 KB** 额外缓冲，对比 [[LR2]] 的 2469–2875 MB 缓冲与 3.5–4.6 MB SRAM），并注入合法 dummy packet 掩盖空洞以防止未修改的商用 RNIC 回退至 Go-Back-N，最终由用户态代理通过备用 UC QP 零拷贝精准覆盖主机内存。
- **随路 ACK 矢量共享与非单一最优路径分散（[[CAVER-ATC26]]）**：针对数据中心 RDMA 拥塞在亚 RTT 尺度剧变且传统方案（如 [[HULA]]）追逐单一最优路径易引发并发流冲突的问题，CAVER 利用 RoCEv2 大量随路 ACK 报文，通过 **Give-and-Take** 策略在交换机 `BestTable` 与 `GoodTable` 间每跳仅交换一条 `BestPath` 与一条满足残余带宽比例 $\beta$ 的 `GoodPath`（可接受路径），在无探测包、无环回与无组播的前提下实现 2–3 RTT 冷启动的全网路径视野与无冲突流选路。

### 2.2 在网计算卸载与无主机硬件调用
- **在网请求去重与集合通信融合（[[EMDedup-ATC26]]）**：针对 TB 级 multi-hot 稀疏嵌入层通信瓶颈，EMDedup 将去重决策移至位于汇聚中心的可编程 ToR/rail-optimized 叶子交换机。交换机在单个 batch 生命周期内维护轻量的 `key bitmap` 与 `state bitmap`，对重复 `REQ` 包打无效标记，对唯一 `RESP` 包线速组播，并在反向阶段直接衔接 [[ATP-ATC26|ATP]] 执行在网梯度聚合；配合单轮 all-to-all 合并、multi-hot 整体哈希及按全局 TID/SID 对齐的 $P=8$ 位置感知多键打包，实现了不依赖交换机持久化存储的线速冗余消除。
- **无主机 FPGA 的端到端远程加速器调用（[[fRAC-ATC26]]）**：将可编程数据面从交换机 ASIC 拓展至直连 100G 网络的 AMD Alveo U280 FPGA。fRAC 裁剪掉 PCIe 与 [[XRT]] shell（使 [[EasyNet]] 硬件 TCP/IP 栈 LUT/BRAM 开销降低约 45%），在传输层之上构建加速器无关的共享片上 BRAM 重组缓冲与单分片快车道（Eligible RR 调度），在完整请求就绪后再触发加速器运行，消除分片到达间隙导致的“调用气泡”，并通过 ICAP 部分重配置实现 4.12–9.92 ms 的多租户算子动态切换。

### 2.3 硬件受限数据平面 Sketch 遥测
- **生命周期感知的流基数估计（[[LifeSketch-ATC26]]）**：解决固定/滑动窗口对长寿命低速率流低估、对已关闭短流高估的偏差，在草图中显式建模流的状态转移并支持 `delete` 原语。通过“飞镖盘”自适应指纹采样与虚拟桶 guard 阈值 $G$（及峰值回落后的两阶段阈值再生 `LifeSketch+RE`），配合原子 `RegisterAction`、选择性低频环回（0.01%–0.15%）、跨 stage 类冒泡比较与单阶段 ternary/range 查表，在 Tofino1 的 11 个 stage 内实现 9,672 Mpps 线速部署。
- **面向通用流扩散度的统一草图（[[UniSketch-ATC26]]）**：在“每包仅记录一次”原则下将可合并二维位图（MV2B）与 Heavy Part 协同，借助 Virtual Martingale Estimator（VME）与重尾自适应去噪统一 PFSE、KPSE、SSD、HSCD 四类扩散度任务。针对 Tofino1 硬件限制，采用 TCAM LPM 匹配替代前导零计算、范围查表映射起始层 $\gamma$、线性右移定点近似替代浮点指数运算、寄存器拆分与极低频重提交（0.0244%–0.0323%），在 12 个 stage 内实现 2978.81 Mips（吞吐损失低于 0.04%）。
- **基于稀疏性虚拟化的多租户兼容测量（[[Medivh-ATC26]]）**：正视生产交换机残余资源极少（边缘低于 1%、非边缘约 5%）的现实，利用网络重尾流量使草图槽位长期保持高稀疏性（通常超过 75%–95% 为零值）的特征，由 **Sketchlet Placer**（两级分组 MILP 加速）将多个 Sketch 拆解为行级 sketchlet 部署到沿途残余空间，并由 **Sketchlet Hypervisor** 将多条逻辑 sketchlet 映射到同一张共享物理哈希表。碰撞旧表项通过隔离专用回流端口的 TTL 有界回流构成“轻量二级存储”，配合首跳索引捎带（Stage Saving，减少 26%–32% stage）、Hash Reuse 与同级更新标签，在 1 Tbps 压测下实现零吞吐损失（仅增 10 ns 延迟）与 24.4%–88.7% 的精度提升。

### 2.4 分布式网内计算编排与闭环运行时保障
- **Day-2 闭环运维框架（[[Resi-DINC-ATC26]]）**：将分布式网内计算（DINC）从 Day-0 静态拆解部署推进至 Day-2 自动化弹性保障。前端整合 [[Lucid]]、[[P4RROT]] 与 [[SPEED]] 风格跨应用 MAT 合并，控制面通过拓扑事件监听、解析 Tofino 编译日志构建剩余资源视图 $G_{res}$，以及最小开销 MAT 锚点注入 32-bit 计数器（每 500 ms 采样）持续感知硬故障与软 SLA 违约；决策引擎采用 **ILP 引导的两阶段 GNN-PPO 多专家架构**（配合硬/软两层动作掩码）在 26–44 ms 内输出接近全局最优的增量迁移解（归一化成本 NC 为 1.00–1.08），并由 uONOS + Stratum/P4Runtime 并行编译下发，将故障与 SLA 恢复时间从人工/串行的数十分钟至 1.74 小时压缩至 11–13 s。

---

## 3. 跨论文对比与关键权衡

下表汇总了 8 项工作在部署平台、核心机制、状态与流水线开销以及量化收益上的主要差异：

| 论文 | 部署平台与粒度 | 核心数据面/系统机制 | 硬件资源与环回代价 | 代表性量化收益 |
|---|---|---|---|---|
| [[SAIL-ATC26]] | Tofino1 DCI 交换机 + 主机代理 | 宏流聚合 + 延迟元数据捎带 + Dummy 包注入 + 备用 UC QP | 仅 **360 B SRAM**、31.2 KB 缓冲（8.13% SRAM）；Tofino1 队列模拟每包约 1 次环回 | 1% 丢包下 goodput 为 RNIC-GBN **8.8×**；P99 FCT 降 **74.6%–86.9%**；CPU 较 Flor-1KB 降 **92%** |
| [[CAVER-ATC26]] | Tofino1 交换机（流/包粒度） | 跨流 ACK Give-and-Take + 可接受路径 $\beta$ 筛选 | **0 环回/镜像/组播**；1 万主机 ToR SRAM 占 **16.5%–17.4%**；包头 +4 B、ACK +10 B | 较 [[ConWeave]] 平均/p99 FCT slowdown 降 **47%/32%**；冷启动 2–3 RTT（20 μs） |
| [[EMDedup-ATC26]] | Tofino / Tofino2 ToR 或 Rail 叶子 | 在网稀疏特征去重 + 组播 + [[ATP-ATC26\|ATP]] 梯度聚合 + SID 槽位对齐 | 单遍无环回解析 $P=8$ 键；Tofino1 梯度仅聚前 16 B（Tofino2 最高 Dim=64） | 物理测试床训练/推理平均提速 **1.74×/1.94×**；大规模仿真达 **39.05×/8.32×** |
| [[fRAC-ATC26]] | AMD Alveo U280 无主机 FPGA | 精简 100G 硬件 TCP 栈 + 共享 BRAM 重组缓冲 + ICAP 热重配置 | TCP/IP 降耗约 **45%**；fRAC 层仅占 0.4% LUT；重配置 **4.12–9.92 ms** | 达约 **90 Gbps**、延迟 **<7.8 μs**；较 CPU/[[BlueField-3]] 降延 **46%–98%**；功耗降 **6–8×** |
| [[LifeSketch-ATC26]] | Tofino1 交换机（11 stages） | 飞镖盘自适应采样 + 显式删除 + `LifeSketch+RE` 再生 | 16 KB 内存：单 stage 峰值 **50.0% Meter ALU**；选择性环回 **0.01%–0.15%** | 9,672 Mpps 线速；MRE 较 HLL 降 **68.03–73.53×**、较 SHE 降 **41.67–46.73×** |
| [[UniSketch-ATC26]] | Tofino1 交换机（12 stages） | MV2B + Heavy Part + VME 估测 + TCAM/右移定点近似 | 800 KB（$g=1,b=2$）：5.0% SRAM（单级峰值 47.5%）；重提交 **0.0244%–0.0323%** | 2978.81 Mips（吞吐损失 <0.04%）；软件版 PFSE MRE 降 16.14–479.35× |
| [[Medivh-ATC26]] | Tofino2（20 stages）+ 多跳残余空间 | 行级 sketchlet + 稀疏共享哈希表 + 专用端口 TTL 有界回流 | CM 增量仅 **2.1% PHV、0.42% SRAM、0.01% Recirc.**；Stage Saving 省 **26%–32%** stage | 严苛残余配额下精度提升 **24.4%–88.7%**；1 Tbps 零吞吐损失（+10 ns） |
| [[Resi-DINC-ATC26]] | 多台 Tofino2 + uONOS/Stratum | [[SPEED]] MAT 合并 + ILP 引导 GNN-PPO 多专家 + 最小 MAT 锚点 | 每应用 1 个 32-bit 计数器（500 ms 轮询）；DRL 推理 **26–44 ms** | 故障与 SLA 恢复成功率 **100%**（NC 1.00–1.08）；端到端 **11–13 s**（提速 **150–480×**） |

### 核心演进脉络与设计张力

1. **零环回纯粹流水线 vs. 受控微环回/专用回流二级存储**
   - [[CAVER-ATC26]]（用 Give-and-Take 将单次 ACK 交换约束为 1 条 `GoodPath`，严格顺序访问 `BestTable` 与 `GoodTable`）与 [[EMDedup-ATC26]]（全局 TID/SID 对齐确保同一键必落入固定流水线阶段）代表了**严格单遍零环回**路线，彻底避免带宽折损。
   - [[LifeSketch-ATC26]] 与 [[UniSketch-ATC26]] 面对 RMT 依赖冲突与写回限制，分别通过原子 `RegisterAction` 过滤与条件触发，将 recirculation/resubmission 压低至 **万分之一到千分之一量级**，以几乎可忽略的吞吐代价换取在 Tofino1 上完成复杂逻辑。
   - [[Medivh-ATC26]] 则进一步演进：利用 Tofino2 隔离的专用 recirculation 端口将环回转化为与主业务带宽解耦的“二级存储”，在 1 Tbps 线速下实现零业务吞吐损耗。与之形成对比的是 [[SAIL-ATC26]] 在 Tofino1 上因缺乏可编程队列而用 recirculation 模拟有序队列，满载时平均每包环回 1 次（消耗等倍处理带宽），暴露出旧代 ASIC 在队列可编程性上的局限。

2. **网内状态轻量化 / 跨层解耦 vs. 片上大容量承载**
   - 早期网内方案常因在交换机缓存全量数据而撞上 SRAM 天花板。[[SAIL-ATC26]] 明确否定了如 [[LR2]] 般在 DCI 交换机缓存 BDP 级乱序包的做法，将“存储职责”剥离回主机内存；[[EMDedup-ATC26]] 也区别于 NetCache 等在网 KV 缓存，仅在单批生命期内维护轻量级键/端口位图，使交换机内存需求与 TB 级模型解耦。
   - 测量类工作同样遵循极简状态原则，但路径分化：[[LifeSketch-ATC26]] 与 [[UniSketch-ATC26]] 通过指纹采样、分层位图和固定大小 Heavy Part 将自身状态压至 KB 级；[[Medivh-ATC26]] 则从共享复用角度，利用流量稀疏性把多条逻辑草图折叠进同一物理哈希表。相反，[[fRAC-ATC26]] 在无主机 FPGA 场景下必须承担端侧接收缓冲职责（保留数 MB BRAM），以换取彻底移除主机 CPU 和消除加速器调用气泡。

3. **跨流/跨跳元数据捎带（Piggybacking）与 PHV/包头开销的张力**
   - 借助报文自身携带紧凑状态是突破单跳单流水线视野的通用模式：[[SAIL-ATC26]] 捎带前序包 23 B 元数据、[[CAVER-ATC26]] 在 ACK 捎带 10 B 路径拥塞矢量、[[Medivh-ATC26]] 首跳计算哈希索引并跨跳捎带以省去下游 26%–32% stage、[[EMDedup-ATC26]] 传递 `DedupTag` 与 `ATP Bitmap`。
   - 但这一模式直接受制于生产交换机极度紧张的 PHV 资源（[[Medivh-ATC26]] 指出生产环境 PHV 占用最高已达 85.9%）及协议头长度限制（[[CAVER-ATC26]] 的 4 B 路径编码假设网络深度不超过 4 跳），跨多域或深层拓扑时面临封装膨胀压力。

4. **单应用功能最大化 vs. 多应用共存与硬件参数退化**
   - 单个功能往往倾向占满流水线以换取精度或维度：[[LifeSketch-ATC26]]（11 stages）与 [[UniSketch-ATC26]]（12 stages）均逼近 Tofino1 上限，且 [[UniSketch-ATC26]] 在 Tofino1 受限参数（$g=1, b=2$）下 HSCD 任务 $F_1$ 从软件版的 64.85%–79.86% 降至 0.4000–0.5446；[[EMDedup-ATC26]] 也受流水线阶段与寄存器争夺限制，在 Tofino1 只能部分聚合梯度前 16 B，即便在 Tofino2 联合模式也仅支持最高 Dim=64（无法支撑需要 Dim ≥ 128 的 column-wise 训练）。
   - [[Medivh-ATC26]]（针对测量任务的稀疏虚拟化与残余空间利用）和 [[Resi-DINC-ATC26]]（跨应用 MAT 合并与分布式切片重规划）正是从系统层缓解这一单机资源墙的直接演进。

5. **交换机 ASIC 与无主机 FPGA 的能力边界互补**
   - 7 篇交换机论文围绕固定流水线与定点/查表近似优化转发路径上的轻量状态；而 [[fRAC-ATC26]] 证明了当卸载需求上升到有状态可靠传输（完整 TCP）、多变长度应用消息重组以及量化 CNN 等复杂算子时，包级交换机与传统 SmartNIC 存在语义鸿沟，无主机 FPGA 以 100G 线速与毫瓦级每算力功耗比填补了这一中间层。

---

## 4. 开放挑战与演进方向

1. **有状态网内计算的无损热迁移与多点状态同步**：[[Resi-DINC-ATC26]] 明确当前不迁移由数据包实时更新的寄存器可变状态，跨机重部署后连接上下文会丢失；同样，[[Medivh-ATC26]] 跨交换机拆解后在广域网异步窗口边界的精确对齐、[[UniSketch-ATC26]] 从单交换机走向全网多点协同聚合，以及 [[SAIL-ATC26]] 在跨数据中心多路径负载下宏流状态随路径数线性扩张的问题，均尚未完全解决。
2. **打破秒级重编译底线与硬件自主闭环**：[[Resi-DINC-ATC26]] 尽管将 DRL 规划压至 26–44 ms，但端到端恢复仍受限于 P4 全量编译与 Stratum 加载所需的 11–13 s，尚无法应对微秒/亚毫秒级无损保护倒换；[[fRAC-ATC26]] 的 ICAP 重配置虽仅 4.12–9.92 ms，仍依赖外部控制平面触发，缺乏硬件队列水位驱动的自主扩缩容闭环。
3. **极端对抗/非偏斜负载下的鲁棒性退化**：[[Medivh-ATC26]] 的面积放大依赖重尾稀疏性，持续非偏斜或对抗流量下溢出上送控制面的条目会急剧攀升（CAIDA 100 K 窗口下已记录 62,229 条上送）；[[EMDedup-ATC26]] 的单键整体哈希与低位寄存器索引在均匀分布下会降低去重率；[[LifeSketch-ATC26]] 的阈值再生在短于超时期 $T$ 的高频震荡中可能迟滞；[[CAVER-ATC26]] 在同步冷启动（如集体通信 barrier 后）或单向稀疏 ACK 场景下仍会短暂回退 ECMP。
4. **主机协议栈、应用框架与网内原语的标准化抽象**：当前多项工作仍需深度侵入端侧或定制协议格式——如 [[SAIL-ATC26]] 依赖双端用户态代理且暂不支持 `RDMA READ`/Atomic、[[EMDedup-ATC26]] 需修改 PyTorch DataLoader 提前暴露特征缓冲、[[fRAC-ATC26]] 依赖首分片 64 B 自定义头且尚不支持跨调用 HBM 持久状态。如何在不牺牲透明性与通用性的前提下统一端网协作原语，仍是网内计算大规模落地的核心命题。
