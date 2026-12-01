---
type: synthesis
title: "[Deprecated] PCIe 无 NVLink 集群的压缩式 MoE 通信栈与并行策略分水岭"
kind: research-proposal
status: deprecated
tags: [research-proposal, deprecated, moe, pcie, expert-parallelism, compression, collective-communication, llm-serving]
updated: 2026-12-01
---

# [Deprecated] PCIe 无 NVLink 集群的压缩式 MoE 通信栈与并行策略分水岭

> [!WARNING]
> **状态：Deprecated（暂缓 / 归档备忘）**。经复盘评审，本提案虽依托实验室 PCIe Gen4 / Gen5 / NVLink 三代互联真机优势，但存在两点核心局限：① **熵编码 ROI 存疑**：在 PCIe Gen5 + FP8/NVFP4 硬件原生降位宽之后，再于 GPU 上手写融合 tANS 无损熵编码的工程复杂度极高而边际收益狭窄，且在 Decode 小 batch 延迟受限区无用武之地；② **创新天花板偏工程优化**：核心有效手段（Combine 降位宽 + 同 Socket 域内归约）更偏向常规通信栈打磨，同时面临高并发场景被 PP 挤压的生态位风险。**保留本文档仅作备忘**，若后续重启建议砍掉熵编码，转向「三代互联 MoE 并行分水岭 + MoE 感知 Hybrid EP/PP」。

> **定位**：瞄准 **MLSys / ATC**（若分水岭刻画与端到端闭环足够扎实可冲 **OSDI**）的精干系统研究提案（对应 [[Small-Lab-AI-Infra-Research-2026]] 方向 3B）。不堆砌复杂调度框架，直面 PCIe 无 NVLink 多卡机跑大 [[MoE]] 的真实通信墙：**先诚实划清 PP / TP / EP 的硬件与负载分水岭，再在 EP 不可替代的生态位上，用 2 个干净机制（阶段自适应融合压缩 + PCIe 拓扑感知折叠）把 All-to-All 通信税打下来**。

---

## 1. 真实痛点与必须先回答的致命前提

### 1.1 PCIe 无 NVLink 多卡机上的 MoE 通信绝境

全 NVLink 旗舰机箱（H100/H200/B200）价格高昂且供给受限，大量企业私有化部署、高校实验室与推理专用机房实际使用的是 **PCIe 无 NVLink 多卡服务器**（如 8×L40S、8×RTX 6000D、8×RTX 4090/5090）。这类机器的单卡显存（48–96 GB）与 FP8/NVFP4 峰值算力已足够可观，但机内互联被锁死在 **PCIe Gen4/Gen5**（实测有效单向带宽仅约 20–50 GB/s，且跨双路 CPU Root Complex / UPI / Infinity Fabric 争抢严重，[[HyLink-ATC26]]），与 NVLink（450–900 GB/s）差了一个数量级。

当在这类机器上部署主流大 MoE 模型（如 `Qwen3-235B-A22B`、`Qwen3-30B-A3B`、`DeepSeek-V3/R1`、`Mixtral`）时，常规并行策略的通信税迅速成为绝对瓶颈：即便在 NVLink/IB 环境下，[[UEP-OSDI26]] 测得 EP 通信已最高占服务执行时间的 **47%**，[[MoE-Serving-Tax-MLSys26]] 指出 DP+EP 的 All-to-All 按路由扇出 $K$ 放大（DeepSeek-V3 上约 4.6×）且跨慢链路延迟可达 AllReduce 的 **7–15×**；在无 P2P 的双卡 PCIe 上，[[Wang-Hybrid-MoE-Serving-OSDI26]] 实测标准 EP 的 Dispatch+Combine 已占单层时间的 **31%**，扩展到 8 卡无 NVLink 节点后通信占比轻易飙升至 **50%–80%+**。

### 1.2 致命前提拷问：为什么不直接用 PP 或 CPU 卸载，而要死磕 EP？

在动笔写任何压缩代码之前，必须正面回答审稿人最致命的质疑：**在 PCIe 无 NVLink 机器上跑 MoE，为什么不直接用几乎无 All-to-All 的流水线并行（PP，呼应 [[Hwang-PipelineServing-OSDI26]]）或专家卸载（[[Wang-Hybrid-MoE-Serving-OSDI26]]、[[MoE-Lego-ATC26]]），而一定要去优化 EP？**

答案是：**PP 并非在所有场景下都优于 EP，二者在 PCIe 机器上存在清晰的物理分水岭**。我们的工作绝不宣称“EP 永远赢 PP”，而是把**量化这条分水岭**本身作为第一核心贡献：

| 并行策略 | PCIe 通信形态 | 优势区间 | 在 PCIe MoE 上的结构性短板 |
|---|---|---|---|
| **PP**（含 [[Hwang-PipelineServing-OSDI26]] 优化） | 仅相邻 stage 点对点传激活，通信量极小 | **高并发吞吐导向、TPOT 预算宽松**的稳态服务 | ① **无法加速单请求 / 紧 TPOT SLO**：单请求串行流经各卡，Decode 时每次仅用到 **1 张卡的显存带宽**读专家权重，无法聚合 8 卡带宽；② **流水线气泡与 MoE 失衡**：[[Hwang-PipelineServing-OSDI26]] 实测严格 SLO 下 PP goodput 归零，且其线性延迟预测器依赖 Dense 假设，MoE 路由激活数随批非线性跳变会放大 P-P/D-D 气泡 |
| **TP** | 每层 2 次全节点 AllReduce | 通信与 Dense 同构、无 straggler（[[MoE-Serving-Tax-MLSys26]]） | 通信量在 PCIe 上同样爆炸；且将本就细粒度的专家进一步切薄，加剧小 batch 算术强度恶化 |
| **CPU 卸载**（[[Wang-Hybrid-MoE-Serving-OSDI26]]、[[MoE-Lego-ATC26]]） | 权重经 PCIe 流式搬入或 CPU 算 Decode | 1–2 卡显存装不下模型时的**容量墙**救星 | 8×L40S（384 GB）或 8×6000D（约 672 GB，单卡 84 GB）显存已可常驻权重；中高并发下 Host DRAM 带宽迅速饱和（batch=2 时单请求速度已掉 21.7%） |
| **EP（本提案聚焦区间）** | 每层 Dispatch + Combine All-to-All | **低-中并发紧 TPOT SLO、长上下文 Prefill 加速、PD 混部**：聚合全部 8 卡显存带宽读取稀疏专家权重，零流水线气泡 | **唯一死穴是 PCIe All-to-All 通信税**——尤其 Combine 阶段需回传 BF16 激活，单 token 传输量是 FP8 Dispatch 的 2×（[[MoE-Serving-Tax-MLSys26]] 测得 p95 Combine 开销是 Dispatch 的 **2.7×**） |

以 8×L40S（单卡 GDDR6 约 864 GB/s、8 卡聚合约 6.9 TB/s）部署 `Qwen3-235B-A22B`（FP8 权重约 235 GB，8 卡可全显存常驻）为例，分水岭的物理直觉非常清晰：
- **低并发 / 紧 TPOT SLO（batch 1–16）**：Decode 严格受限于显存带宽读取活跃专家权重；PP 只能逐卡串行吃 1 张卡的 864 GB/s，而 EP 聚合 8 卡带宽并免除流水线气泡——只要 All-to-All 延迟不反噬，EP 天然占优；
- **长输入 Prefill 与 PD 混部**：[[LayeredPrefill-MLSys26]] 与 [[BatchGen-OSDI26]] 均表明 MoE 在小 chunk 下会因稀疏性侵蚀掉回访存受限区，PP 为防气泡又被迫缩小 chunk（[[Hwang-PipelineServing-OSDI26]]），导致两者在 MoE 上正面冲突；EP 允许大 chunk 跨卡并行计算专家，瓶颈纯在 PCIe 传输带宽；
- **高并发吞吐导向（宽松 TPOT SLO）**：当 batch 足够大、每级流水线被充分填满且 KV 压力可控时，PP 的零 All-to-All 优势将反超 EP。

> **核心立意**：在 8×L40S / 8×RTX 6000D 这类显存足够装下模型权重、但互联带宽受限的节点上，**当业务要求低单请求延迟（紧 TPOT）或低气泡响应时，EP 在带宽聚合与零气泡上不可替代；压缩通信栈的使命，就是把 EP 的可用区间显著向左/向下扩张，夺回原本被 PCIe 带宽吃掉的红利。**

---

## 2. 极简核心机制（仅 2 个可验证技术点）

严禁 Kitchen-sink 式的复杂堆叠。围绕 PCIe 机器「**带宽极窄（20–50 GB/s）但 GPU SM 算力相对过剩**」与「**双路 Root Complex 拓扑高度非对称**」两大物理事实，本方案只做两个干净、可独立消融的机制：

```mermaid
flowchart LR
    T["MoE Router 输出<br/>(Token → 专家映射)"] --> Gate{"消息体量 S vs 阈值 S*"}
    Gate -->|"小消息 (Decode 小 Batch)<br/>延迟受限"| Bypass["直通路径 (Zero-Codec)<br/>Combine 轻量化 FP8/INT8 打包"]
    Gate -->|"中大消息 (Prefill / 大 Batch)<br/>带宽受限"| Fuse["融合压缩 Epilogue (寄存器/SMEM)<br/>动态位平面截断 + 轻量无损编码"]
    Bypass --> Fold["PCIe 拓扑感知域内折叠<br/>① 高频共现专家同 Switch 放置<br/>② Combine 域内局部归约再跨 NUMA"]
    Fuse --> Fold
    Fold --> Out["解包融合进下一算子<br/>零额外 HBM 往返"]
```

### 机制 1：阶段自适应的融合压缩通信数据面（Adaptive Fused Compression Plane）

- **核心物理赌注**：在 8×L40S / 8×6000D 上，PCIe 传输耗时远大于几条轻量算术/查表指令的 SM 执行时间。借鉴 [[Shannonic-MLSys26]] 的链路-编解码通用判据，发送 $S$ 字节在压缩比 $\text{CSR}$ 下获得净延迟收益的充要条件为：
  $$T_{\text{enc}}(S) + \frac{\text{CSR} \cdot S}{BW_{\text{PCIe}}} + T_{\text{dec}}(S) < \frac{S}{BW_{\text{PCIe}}}$$
- **必须避开的两个致命工程陷阱**：
  1. **Decode 小 batch 是延迟受限（Latency-bound）而非带宽受限**：[[SHIP-MLSys26]] 与 [[GPU-Collective-Communication]] 均指出，在 32–256 KiB 区间固定每跳开销压倒带宽。当 batch 为 1–16 时，单对 GPU 间的 MoE 激活仅数 KB 至数十 KB；若盲目运行 20–30 µs 的熵编码核，总延迟必然反噬变慢。
  2. **浮点无序性与额外 HBM 往返**：[[Shannonic-MLSys26]] 的分区 tANS 仅针对有序 INT8（状态仅 530 B），直接套用于 BF16/FP8 浮点会失效；同时 [[FP8-Flow-MoE-MLSys26]] 证明，多余的独立 Q/DQ 核与 HBM 读写会把通信收益从 0.6× 削到 0.4×。
- **极简两档执行设计**：
  - **小消息直通档（$S < S^*$，如 Decode 小 batch）**：**完全关闭熵编码**，零额外 kernel 启动；仅在 Combine 打包核内顺手将 BF16 激活在线转为带共享 block scale 的 FP8/INT8（直接把 Combine 字节数砍半，消除 Combine 为 Dispatch 2.7× 瓶颈的不对称）。
  - **中大消息压缩档（$S \ge S^*$，如 Prefill 与中大 batch Decode）**：将压缩/解压直接**融进 Dispatch 打包核与 Combine 解包核的 epilogue**（零额外 HBM 往返），在寄存器与 Shared Memory 中完成两步轻操作：
    1. **路由感知的紧凑表示**：借鉴 [[MoE-Lego-ATC26]] 的分级精度思想，按专家路由权重对低贡献 token 尾数做有界截断（或直接采用共享 scale 的 INT8 / Blackwell 原生 NVFP4），先把浮点映射到有序低比特域；
    2. **Warp 级并行轻量无损编码**：针对残余高度偏斜的符号分布，将每个 token 向量按 warp 切成独立子流并行编码，把 530 B 极小分区 tANS 查找表（[[Shannonic-MLSys26]]）常驻 Shared Memory，规避传统熵编码的跨线程串行位流依赖。在 PCIe Gen4（约 25 GB/s）下，只要 GPU 融合编解码吞吐超过 **200 GB/s**（仅需极少数空闲 SM 即可达成）且相对 BF16 达成 **2.5–4×** 有效压缩，编解码算力税即可控制在传输节省的 15% 以内。

### 机制 2：PCIe 拓扑感知的分层专家折叠与域内局部归约（Topology-Aware PCIe Folding）

- **硬件根因**：典型 8 卡 PCIe 服务器呈双路树形拓扑（每 CPU Socket 挂 4 卡，同 PCIe Switch 下 P2P 带宽高、跨 Socket 走 UPI/Infinity Fabric 争抢剧烈且有效带宽腰斩；[[HyLink-ATC26]] 证实仅靠 NUMA 感知路由即可减少 **33.3%** 跨 NUMA 流量）。
- **两项零重型求解器的轻量改动**：
  1. **共现专家同域折叠**：利用离线校准轨迹的专家共现矩阵（[[ELDR-ATC26]]）与层间偏斜度（[[CRAFT-MLSys26]]），静态/低频将高频共激活专家群折叠至同一 PCIe Switch / Socket 域内，最大化本地及同 Switch P2P 命中率，减少跨 Root Complex 扇出。
  2. **Combine 阶段域内局部加权归约 + 单跳跨 NUMA 压缩（避免二次编解码）**：当单 token 路由到同一远端 Socket 上的多个专家时，先在该 Socket 内通过带宽充裕的同 Switch P2P 直接以低比特（FP8/INT8，**不跑熵编码**）完成局部加权求和，再仅对**跨 UPI / Root Complex 回传源卡的这一跳最慢链路**，将归约后的单份 hidden state 经机制 1 的融合核做一次压缩传输（吸收 [[Wang-Hybrid-MoE-Serving-OSDI26]] SmallEP 的局部归约思想，同时避免“域内压一次、归约解压、跨 NUMA 再压一次”的二次编解码税）。

---

## 3. 依托实验室真机的天然对照实验台

多数研究要么只有高端 NVLink 集群、要么靠模拟器外推弱互联。实验室现有硬件天然构成业界稀缺的 **「PCIe Gen4 vs PCIe Gen5 vs NVLink」三代互联对照实验台**：

| 实验节点 | 互联形态与实测带宽量级 | 显存与算术特征 | 在本提案中的对照角色 |
|---|---|---|---|
| **1 × 8×L40S** | **PCIe Gen4 无 NVLink**（单向约 20–25 GB/s） | 48 GB GDDR6/卡（总 384 GB），高 FP8 算力 | **主战场 1**：算通比最悬殊，验证压缩栈与拓扑折叠的最大净收益 |
| **突发 8×RTX 6000D** | **PCIe Gen5 无 NVLink**（单向约 45–55 GB/s） | 大显存、原生 **FP8 / NVFP4**（Blackwell） | **主战场 2**：验证 PCIe 带宽翻倍 + 原生 NVFP4 下，阈值 $S^*$ 与 PP/EP 分水岭的迁移规律 |
| **2 × 8×H20** + **1 × 8×A100** | **NVLink**（450–900 GB/s） | 大 HBM（H20 可完整承载 235B–671B MoE） | **NVLink 黄金对照组**：对齐通信几乎不瓶颈时的理想性能上界，画出完整跨互联分水岭图谱 |

- **代表性评测模型**：`Qwen3-30B-A3B`（128 专家 top-8，细粒度高扇出）、`Qwen3-235B-A22B`（FP8，真实大 MoE 跨 8 卡部署）、`DeepSeek-V2-Lite` / `DeepSeek-R1` 量化版。
- **对比基线与消融矩阵**（统一落地于 [[SGLang]] / [[vLLM]]，避免跨引擎口径偏差）：
  - **并行策略基线**：原生 [[NCCL]] PCIe EP、TP、以及带 [[Hwang-PipelineServing-OSDI26]] 动态 Chunk 调优的 PP；
  - **机制消融基线**：`仅 Combine FP8/INT8 轻量化`、`仅融合压缩（无拓扑折叠）`、`仅 PCIe 拓扑折叠（无压缩）`、`完整方案（自适应融合压缩 + 拓扑折叠）`；
  - **性能上界对照**：8×H20 / 8×A100 NVLink 同构部署，用于直观标定本方案把 PCIe 无 NVLink 节点的 MoE 性能拉回到了 NVLink 上界的多少百分比。
- **核心交付物（Part I + Part II 双核闭环）**：
  1. **跨互联并行策略分水岭图谱**：首次在真实 **NVLink / PCIe Gen5 / PCIe Gen4** 三代互联硬件上，量化给出不同模型粒度、batch size、序列长度与 TPOT SLO 下的 PP / TP / EP 决策边界与简洁解析判据；
  2. **极简可插拔压缩通信栈**：作为 [[SGLang]] / [[vLLM]] 的轻量 EP 通信后端替换插件开源，零模型重训、零侵入调度主循环。

---

## 4. Phase 0（1–2 周）极简真机摸底与硬性 Go/No-Go 判据

**纪律**：前 2 周不改调度框架、不写大系统，只用极简 microbenchmark + 现有 [[vLLM]] / [[SGLang]] 在 **8×L40S** 与 **8×RTX 6000D**（辅以 8×H20 对照）上测清三组硬数据：

1. **实验 A（PP vs TP vs EP 真实曲线）**：固定模型与显存，扫描 batch size（1 / 4 / 16 / 64 / 256）与输入长度（512 / 2K / 8K），实测原生 EP、TP、PP（调优固定 chunk）的 TTFT、TPOT 与 Goodput，定位 **EP 胜过 PP 的真实负载区间**。
2. **实验 B（EP All-to-All 耗时解剖）**：剖析不同 batch 下 Dispatch（FP8）与 Combine（BF16）的真实消息大小分布、同 PCIe Switch vs 跨 NUMA 传输耗时，以及通信占端到端单层延迟的精确比例。
3. **实验 C（压缩融合核微基准盈亏测算）**：用 200 行独立 CUDA/Triton 原型在真实 MoE 激活张量上实测「FP8/INT8 量化 + Shared-Memory 分区 tANS / 位平面打包」的压缩率 $\text{CSR}$、融合编解码耗时 $T_{\text{enc}} + T_{\text{dec}}$，与省下的 PCIe 传输时间 $\Delta T_{\text{PCIe}}$ 直接相减，求出真实盈亏平衡点 $S^*$。

### 硬性 Go / No-Go 判据

- **Go 判据 1（痛点与生态位同时成立）**：在紧 TPOT SLO 或低-中并发 / Prefill 场景下，EP 相对 PP 具有明确的结构性延迟优势区间，且该区间内 All-to-All 通信占端到端延迟 **$\ge 35\%$**。
- **Go 判据 2（压缩净收益明确为正）**：在 Prefill 与中大 batch 区间（$S \ge S^*$），融合压缩使 All-to-All 传输耗时净降 **$\ge 30\%$**（等效带宽 $\ge 1.5\times$），且端到端模型质量（WikiText-2 PPL / GSM8K / HumanEval）下降在可控噪声内（**<0.5%**）。
- **No-Go 止损与转向预案**：
  - **情形 1（PP 全面碾压）**：若调优后的 PP 在全部实用延迟/吞吐区间都碾压压缩后的 EP → **立即停止 EP 压缩**，转向「面向 MoE 非线性路由失衡的 PCIe 拓扑感知 PP 调度」（直接填补 [[Hwang-PipelineServing-OSDI26]] 仅限 Dense 的空白）。
  - **情形 2（熵编码反噬收益）**：若 GPU 端无损熵编码的串行位流依赖导致 $T_{\text{codec}}$ 吃光全部 PCIe 节省 → **果断砍掉熵编码**，收敛为更轻的「硬件原生 FP8/NVFP4 Combine 降位宽 + PCIe 域内局部归约」组合，或切换至 [[Small-Lab-AI-Infra-Research-2026]] 方向 3A（阶段反均衡）。

---

## 5. 诚实的审稿人灵魂拷问与投稿定位

### Q1：「为什么不直接用 PP（[[Hwang-PipelineServing-OSDI26]]）完全避开 All-to-All？」
- **诚实回应**：在高并发、TPOT 预算宽松的吞吐型负载上，PP 确实更优——我们**绝不否认这一点**。但 PP 无法将 8 张卡的显存带宽聚合给单条低延迟请求（紧 TPOT SLO 下 [[Hwang-PipelineServing-OSDI26]] 自己也报告 goodput 归零），且 MoE 路由波动加剧了 PP 气泡。本论文的 Part I 就是用 NVLink / PCIe Gen5 / PCIe Gen4 三代真机画出**可操作的 PP vs EP vs TP 决策分水岭**，只在 EP 真正赢过 PP 的延迟敏感与混部区间启用压缩通信栈。

### Q2：「Decode 小 batch 是延迟受限的，压缩编码的算力与启动开销会不会反噬延迟？」
- **诚实回应**：**如果对小 batch 盲目上熵编码，一定会反噬延迟。** 因此我们的设计核心恰恰是「**按消息体量 $S^*$ 自适应直通**」+「**将轻量化打包/压缩融进 Dispatch/Combine epilogue，零额外 kernel 启动与 HBM 读写**」。在 Decode 小 batch（$S < S^*$）下，系统自动绕过熵编码，仅靠 Combine 降位宽（BF16→FP8/INT8）与 PCIe 域内局部归约压低跨 NUMA 跳数与字节数，保证延迟只降不升。

### Q3：「这算不算『买不起 NVLink 的局部妥协』？在 MLSys / ATC / OSDI 上的真实价值是什么？」
- **诚实回应与投稿定位**：这不是小众妥协，而是算力民主化与跨代硬件演进下的**共性物理问题**——除 8×L40S / 8×RTX 6000D 等海量企业私有化与公有云 PCIe 实例外，跨节点以太网/低速 RoCE 集群同样面临「算力充裕而互联带宽窄一个数量级」的同构瓶颈，且 [[MoE-Serving-Tax-MLSys26]] 明确将弱互联/跨拓扑 MoE 刻画留作了未解空白。
  - **首选投稿**：**MLSys / ATC**（高度契合「硬件真机分水岭刻画 + 极简可部署通信系统」的录用口味）；若在三代真机上建立起简洁准确的跨互联解析分水岭模型并实现 [[SGLang]]/[[vLLM]] 端到端显著加速，可进一步冲刺 **OSDI**。
