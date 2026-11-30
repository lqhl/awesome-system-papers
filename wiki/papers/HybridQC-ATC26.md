---
type: paper
title: HybridQC：面向紧耦合混合量子-经典系统的硬件校准离散事件仿真器
full_title: "HybridQC: Hardware-Grounded Simulation of Tightly Integrated Hybrid Quantum-Classical Systems"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857132.pdf]]"
source_md: "[[3828523.3857132.md]]"
tags: [quantum-computing, discrete-event-simulation, hybrid-systems, scheduling, performance-modeling]
updated: 2026-11-29
---

# HybridQC：面向紧耦合混合量子-经典系统的硬件校准离散事件仿真器

> **原题**：HybridQC: Hardware-Grounded Simulation of Tightly Integrated Hybrid Quantum-Classical Systems

## 核心问题与洞察

- **紧耦合混合计算单元（HCU）的系统级仿真空白**：随着 NVIDIA NVQLink、EuroQCS 与 HPCQS 等架构推进，量子处理器（QPU）正从松耦合云端访问转向与 CPU/GPU 同节点集成的混合计算单元（HCU）。实际的混合量子-经典工作负载（如 VQE、QAOA、PES 扫描及 QA-to-DQC 序列优化）并非单次量子调用，而是包含预处理、问题映射/embedding/transpilation、控制器编程、量子执行、读出、数据传输、重构与后处理的完整流水线。
- **现有工具的维度割裂（表 1）**：电路仿真器（Qiskit Aer、QuEST、Cirq、ProjectQ）仅建模量子核；云/系统仿真器（iQuantum、QSimPy、HyperQ）停留在粗粒度云服务或虚拟化抽象；经典架构仿真器（gem5、SST/macro、CloudSim）缺乏量子后端建模；量子网络仿真器（NetSquid、SeQUeNCe、QuISP）聚焦分布式通信。上述工具均无法在同一时间轴上刻画节点内古典算力、有限容量控制器、互联链路与硬件校准 QPU 之间的资源竞争与瓶颈迁移。
- **核心洞察**：
  1. **控制器与链路是一等架构资源**：将控制器与互连链路视作有限容量的显式节点与边，而非隐藏在 QPU 服务时间内的常数，才能区分 QPU 瓶颈与控制器/传输瓶颈。
  2. **工作负载需降维为类型化阶段 DAG**：把不同阶段的资源需求、内存占用、载荷大小与依赖显式化，才能解释相同 QPU 服务时长下的端到端性能分化。
  3. **物理 QPU 占用与云端开销必须解耦**：通过将 D-Wave QPU access time、IBM quantum seconds 与云端排队、编排及客户端网络延迟剥离，既可用当代云硬件实测数据完成校准，又可避免将云开销误作未来紧耦合 HCU 的硬件常数。

## 核心设计

HybridQC 采用**Python 配置管线 + Rust 原生离散事件引擎**双层架构（§4.5.1），由四部分核心机制构成：

1. **四层抽象与可配置 HCU 资源图（§3.1–§3.4，图 1，表 2–3）**
   - 将仿真栈解耦为应用/工作负载层、运行时画像层、拓扑层与仿真层（§3.1，表 2），支持在不修改工作负载定义的前提下独立替换拓扑、调度策略或后端校准参数。
   - HCU 建模为有向资源图 $G = (V, E)$：节点涵盖 CPU 池、GPU 池、内存、量子退火（QA）设备、数字量子（DQC）设备、QA/DQC 控制器及用户自定义加速器/控制节点；边显式定义带宽 $\beta$、延迟 $\ell$ 与路由规则（表 3，支持 NVQLink 约 50 GB/s 与 3.84 µs 延迟、PCIe Gen4/Gen5、InfiniBand NDR400、100G Ethernet 及低温同轴/CMOS/光子控制链路）。

2. **分块传输、可行性检查与分段服务模型（§3.5–§3.6，公式 1–3）**
   - **容量与分块传输**：当载荷 $B$ 字节超过端点内存或控制器缓冲区上限 $C$ 时，按块收取链路延迟：$T_{\mathrm{edge}}(B) = \lceil B/C \rceil \ell + B/\beta$（公式 1）；流式阶段按持续分块占用容量，超出后端量子容量且未启用分解的配置直接标记为不可行（infeasible）。
   - **跨模态接力与五段拆分**：QA-to-DQC 默认通过主机与控制器中继（除非拓扑显式配置控制器交叉链路或 QPU 直连），并将单段 QA/DQC 服务拆分为输入传输、控制器服务、物理执行（独占锁定 QPU）、控制器读出返回与输出传输五部分（公式 2–3）。

3. **类型化阶段 DAG 与多轴负载缩放（§4.1–§4.3，图 2，表 4–5）**
   - 将 11 类工作负载（QA-heavy 如 Bin Packing、Vehicle Routing；DQC-heavy 如 VQE、PES scan、Job Shop Scheduling、Feature Selection；跨模态如 Portfolio Optimization、Unit Commitment、Transmission Switching、Cloud Scheduling、Pipeline；以及混合负载包，表 4–5）降低为类型化阶段 DAG，并将编译、circuit cutting 与量子错误缓解（QEM）作为参数化扩展阶段挂接。
   - 显式分离 **data-only、shot-only、depth-only、circuit-only、circuit-shot、circuit-shot-depth 与 all-field** 七种缩放轴（§4.3），以定位不同增长维度触发的系统饱和点。

4. **硬件校准运行时画像（§4.4，公式 4–5，表 7）**
   - 基于 D-Wave Advantage 1/2（Ocean SampleSets）与 IBM Kingston/Marrakesh/Fez（Qiskit/Runtime）实测数据进行分后端建档：
     - **D-Wave QA 模型（公式 4）**：$T_{\mathrm{QA,access}} = T_{\mathrm{program}} + N_{\mathrm{reads}}(T_{\mathrm{anneal}} + T_{\mathrm{readout}} + T_{\mathrm{delay}})$，以实测 QPU access time 拟合。
     - **IBM DQC 模型（公式 5）**：以电路数 $N_C$、shots $S$、电路深度 $D_i$ 与比特-深度积 $Q_i D_i$ 线性拟合 IBM quantum seconds。
   - 集成模式（integrated mode）仅使用校准后的物理设备占用；云代理模式（cloud-proxy mode）额外叠加排队与编排开销以复现现网云执行。

5. **策略协同设计与流水线重叠（§4.5，表 6，公式 6–7）**
   - 支持多资源联合预留及批次粒度前驱重叠（例如 QA 产出首批结果后即可触发传输与 DQC 细化）。
   - 将调度策略作为一等 HCU 参数（§4.5.3，表 6），在 Rust 引擎中支持 FIFO、Timeout Batching、Adaptive Batch-Optimal（ABO，按公式 7 权衡设置开销与等待成本）、Max-Pressure、Greedy Max Pressure（GMP，公式 6 结合上下游负载差 $\Delta L(q)$、队列年龄 $a(q)$、服务时长 $s(q)$ 与量子喂料奖励 $F(q)$）以及 Hybrid Overhead-Balanced Adaptive（HOBA）。

## 关键证据

论文围绕硬件校准精度（V1）、拓扑均衡性（E1）、调度策略影响（E2）及多轴缩放（S1）展开评估（§5）：

| 评估维度 | 实验配置与基线 | 关键量化结果 | 来源 |
|---|---|---|---|
| **V1：D-Wave 硬件校准** | Advantage 2（n=263）训练与 Advantage 1（n=240）验证 | QPU access time MAPE 分别为 3.92%（$R^2=0.981$）与 8.04%（$R^2=0.994$） | §5.4，表 7 |
| **V1：IBM 硬件校准** | Fez（n=7）、Kingston（n=80）、Marrakesh（n=21） | Quantum seconds MAPE 分别为 5.26%（$R^2=0.978$）、16.45%（$R^2=0.978$）与 19.01%（$R^2=0.967$） | §5.4，表 7 |
| **E1：单资源 1x–4x 副本扫描** | 11 类负载各 30 作业（HOBA），含编译/cutting/QEM | 仅复制 QA 设备或 DQC 控制器时平均吞吐停留在 2.58 jobs/s；复制 QA 控制器 1x→4x 使平均吞吐提升 164%（2.58 → 6.83 jobs/s），p95 仅变 -2 s；复制 DQC 设备 1x→4x 使 p95 降至 467.5 s（原 610.5 s），吞吐仅升 1% 且控制器 CPF 上升 | §5.5，表 8，图 4–5 |
| **E1：成对与全均衡扩展** | QPU+对应控制器成对扩展，及均衡 10× HCU 扩展 | QA+控制器成对扩展使平均吞吐从 2.85 升至 9.75 jobs/s（3.43×）；DQC+控制器使 p95 从 7601 s 降至 6348 s（约降 16.5%）；均衡 10× 扩展整体 makespan 仅加速 2.19×–3.42× | §5.5 |
| **E2：混合负载调度策略** | 6 类负载混部（每类 20 作业，共 120 作业） | HOBA 完成时间 3812.66 s、Max-Pressure 4876.15 s、FIFO 6862.32 s（HOBA 较 FIFO 快 1.80×）；全局策略前沿上 GMP 吞吐最高，FIFO 最差 | §5.6，图 3 |
| **S1：100× 多轴缩放分化** | 固定 HCU 与 10× 更大 HCU 上按单轴/组合轴缩放 100× | 100× data-only 固定 HCU 中位耗时约 306 s；100× circuits+shots+depth 在固定 HCU 达约 $4.806 \times 10^7$ s，在 10× HCU 仍达 $1.280 \times 10^7$ s；10× HCU 相对加速随轴分化（data-only 4.24×、circuit-only 4.62×、c+s 4.05×、c+s+d 3.75×、all-fields 2.31×） | §5.7，图 6 |

## 隐含假设与批判性分析

- **不包含量子态演化与算法质量建模**：HybridQC 是纯系统性能与资源竞争仿真器，不模拟量子态演化、门保真度或优化解质量（§6），也未实现具体编译器、circuit cutting 或 QEM 算法本身；不同编译/切割方案若显著改变门数与电路结构，需要重新参数化阶段开销。
- **评估关闭 QEC 且采用作业级独占锁定**：虽然架构支持将量子纠错（QEC）的解码与反馈环作为阶段接入，但全文实验均关闭了 QEC（§3.6、§6）；同时当前后端画像将 QPU 在整个作业服务区间内视为独占锁定（§3.6），未建模空间多道程序设计（multi-programming）下的量子比特级共享干扰。
- **跨量级外推的校准有效域**：IBM Fez（n=7）与 Marrakesh（n=21）受机时额度限制样本较少，且 10×/100× 缩放推向数千逻辑量子比特与 200,000 电路深度（§5.7），远超当前 NISQ 硬件规模；线性回归模型（公式 5）在该区间的数值仅代表基于现有系数外推的受控压力测试，而非对未来纠错量子设备的精确预测。
- **控制平面调度与遥测零开销假设**：仿真引擎假定调度决策与状态统计采集耗时可忽略（§4.5.1）；但在 NVQLink（约 3.84 µs）等亚微秒至微秒级紧耦合控制回路下，若复杂压力感知策略（如 GMP/HOBA）需频繁扫描全局队列状态，古典调度器自身的计算与同步延迟可能成为新的边界条件。
- **代码开源状态**：辅助数据集已公开，但源码发布在论文发表时仍待 Fordham University 机构授权审批（§7）。

## 关联脉络

- **同领域量子系统与云仿真**：与侧重量子虚拟化的 [[HyperQ]]、聚焦量子云任务调度的 [[iQuantum]] 与 [[QSimPy]] 相比，HybridQC 将建模粒度下沉到节点内控制器、缓冲区与互连边；与经典系统仿真器 [[gem5]]、[[SST-macro]]、[[CloudSim]] 及量子网络仿真器 [[NetSquid]]、[[SeQUeNCe]] 形成互补（表 1）。
- **核心概念**：[[Quantum-Classical-Hybrid-Systems]]、[[Discrete-Event-Simulation]]、[[Resource-Contention]]、[[QPU-Controller-Bottleneck]]。
- **关键实测硬件与生态实体**：[[D-Wave-Advantage]]、[[IBM-Quantum]]、[[Qiskit]]、[[NVIDIA-NVQLink]]。
