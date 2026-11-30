---
type: paper
title: RS-Infer：基于可回收资源隔离的快速安全移动端 LLM 推理系统
full_title: "RS-Infer: A Fast and Secure LLM Inference System for Mobile Devices with Recallable Resource Isolation"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857080.pdf]]"
source_md: "[[3828523.3857080.md]]"
tags: [mobile-llm, arm-trustzone, tee, resource-isolation, memory-management, npu]
updated: 2026-11-29
---

# RS-Infer：基于可回收资源隔离的快速安全移动端 LLM 推理系统

> **原题**：RS-Infer: A Fast and Secure LLM Inference System for Mobile Devices with Recallable Resource Isolation

## 核心问题与洞察

端侧大语言模型（如 Llama、Phi-4、Qwen3、Gemma）在移动端提供了更强的数据隐私保护与离线可用性，且常以多模型协同方式支撑移动 Agent 应用（§1, §2.1）。然而，端侧 LLM 的模型权重训练成本高昂，推理输入输出又包含聊天记录、屏幕内容等敏感信息；而主流移动操作系统内核代码庞大且漏洞频发（例如 Android 所依赖的 Linux 内核超过 4,000 万行代码、已报告 9,756 个 CVE），攻击者一旦攻破内核即可窃取模型权重或用户数据（§2.1）。

若采用传统方式直接将 LLM 推理放入 ARM TrustZone 的安全世界（Secure World）执行，会同时恶化安全推理与普通应用（Normal World）的性能，根源在于两大挑战（§2.2）：

1. **安全资源隔离僵化（Inflexible Secure Resource Isolation）**：
   - **物理内存**：TrustZone 仅支持配置数量有限（例如 8 个）且必须**物理连续**的安全内存区域。端侧 LLM 推理需要 GB 级内存（8-bit 量化的 Llama3.1 8B 权重即达 7.5 GB），静态预留会严重挤压普通应用；而通过 Linux 连续内存分配器（CMA）动态分配则需迁移并拷贝碎片页——在 16 GB 内存、8 GB 后台负载下，CMA 分配 8 GB 耗时高达 6.44 s，而普通 `mmap` 仅需 0.56 s（图 1）。
   - **NPU 加速器**：尽管硬件层面支持 NPU 在两世界间切换，但驱动内部状态难以跨世界迁移，导致现有移动设备普遍将 NPU 固定在普通世界。安全世界被迫仅用 CPU 执行推理，Llama3.1 8B（128 tokens）的计算耗时从正常世界 NPU 的 1.94 s 暴增至 30.06 s（图 2）。
2. **安全资源管理低效（Inefficient Secure Resource Management）**：
   - 移动 OS 奉行“空闲内存即浪费”（例如 OnePlus 12 的 ColorOS 16.0.3 开机即占用 16 GB 中的 8.83 GB），依靠 `kswapd`、`lmkd` 与 PSI 持续按内存压力调度应用缓存（§2.2, §4.2）。但内存一旦划归 TrustZone 安全世界，就脱离普通世界 OS 管控，双方互不可见彼此负载：若安全世界长期滞留 8 GB 权重与 KV cache 不释放，PostgreSQL（`sysbench`）吞吐从 1545.51 TPS 跌至 882.81 TPS；若每次推理后立即释放，Llama3.1 8B 的 TTFT 又上升 2.54 倍。多模型 Agent 工作流进一步放大了跨世界内存调度难度。

**核心洞察**：将安全资源的**访问权限（access permission）**与**管理权限（management permission）**解耦（§3.3）。借助 ARM 虚拟化扩展（EL2 Stage-2 页表 `S2PT`）与 SMMU，使普通世界 OS 依然能够按常规页粒度分配、调度并回收安全资源，但完全无法读取或篡改其中的内容；同时在不增加硬件修改的前提下安全复用 NPU 驱动与现有 TrustZone 软件栈。

## 核心设计

RS-Infer 由跨越 EL2 与 EL3 的轻量级监控器 **RS-Monitor** 和运行在 TrustZone 安全世界（OP-TEE Trusted Application）中的 **RS-Infer Framework** 两部分组成（§3.3, 图 3）：

### 1. 可回收资源隔离机制（RS-Monitor，§4）

- **页粒度可回收安全内存（RS-Memory，§4.1, 图 4）**：将物理内存划分为未保护内存、RS-Memory 与 TrustZone 原生安全内存三类。分配 RS-Memory 时，EL2 层的 RS-Monitor 从普通世界 `S2PT` 中移除对应页的 IPA 到 PA 映射并刷新 S1PT/S2PT TLB，再由安全世界 Trusted OS（TOS）将其映射进 RS-Infer Framework 地址空间；同时通过截获 SMMU MMIO 配置寄存器写操作，从普通世界 SMMU 页表中移除 RS-Memory 映射并刷新 IOTLB，阻断 DMA 侧窃取。
- **跨世界协同内存管理与异步回收（§4.2）**：
  - 维护三态页所有权状态机（`Normal` $\leftrightarrow$ `RS-Memory` $\leftrightarrow$ `Reclaim-pending`）。内核态的 RS-Memory manager 处于 TCB 之外，负责响应 `rsmem_alloc(size)`（通过 `vmalloc()` 等全有或全无接口向 Linux 申请页，经 EL2 隔离验证后移交安全世界）与 `rsmem_reclaim(size)`（挂钩至 Linux `kswapd`/直接回收与 Android `lmkd`/PSI 机制；低负载时也主动预充池）。
  - **异步回收（Asynchronous Reclamation）**：利用“内核回收物理页”与“普通应用实际写入页”之间的时间窗口，框架选定待回收页后立即将其标为 `Reclaim-pending` 并返回 OS，而模型权重清零、KV cache 加密写回存储、安全页表解绑及恢复普通世界 `S2PT` 映射等耗时步骤异步完成。若应用提前访问该页，会触发 `S2PT` 缺页异常并阻塞至清理完成。
- **可回收安全 NPU（RS-NPU，§4.3）**：不重写第二套安全 NPU 驱动，而是复用普通世界 NPU 驱动并在 EL2 为其构造专用 `S2PT` 沙箱。切入安全推理时，RS-Monitor 切换至沙箱 `S2PT`，将驱动代码/数据及 NPU MMIO 从普通世界 `S2PT` 中摘除，重新初始化任务队列指针、任务计数与 IOMMU 域绑定并校验电源等配置状态，同时将 NPU 的 SMMU 映射严格限定在 RS-Memory 范围内。释放 NPU 前等待计算与 DMA 完成，通过软硬件复位清空内部缓冲与寄存器文件后再恢复普通世界映射。
- **按需保护（On-demand Protection，§4.4）**：在无活跃安全推理且所有 RS-Memory 均已回收后（且无其他保护虚拟机占用 Stage-2），位于 EL3 的组件对连续存放的 EL2 组件代码、数据及 `S2PT` 计算哈希并保存于 TrustZone 安全内存，随后关闭 `S2PT` 以消除普通应用虚拟化开销；新任务到达时由 EL3 恢复 `S2PT` 并校验哈希完整性。

### 2. 安全世界推理框架（RS-Infer Framework，§5）

- **层间安全推理流水线（§5.1）**：针对端侧冷启动重加载加密权重的开销，在 Prefill 阶段按层流水化重叠资源互斥的四个步骤：将第 $i+1$ 层的内存分配、密文权重加载与解密，与第 $i$ 层的 NPU/CPU 计算重叠。对于并发软件解密造成的内存带宽争用（实验测得在有缓存时可使 Llama3.1 8B TTFT 从 2.825 s 增至 3.332 s，增加 17.95%），设计了与 RS-NPU 相同的 `S2PT`/IOMMU 动态隔离方法以接入内联加解密硬件（如 Qualcomm ICE、Google UFS ISE），在存储 DMA 路径上直接完成解密。
- **工作流感知的动态缓存策略（§5.2）**：依据近期调用率（如超过厂商设定阈值 25%，否则取 Top-3）、调用频次及历史 Prompt 长度分配各模型的缓存预算——较长 Prompt 的计算能更好掩盖 I/O 延迟，因此分配相对更小的权重缓存预算；预算不足整模型时优先缓存前部网络层的权重与精选 KV cache 以便尽早启动流水线。此外，记录 Agent 常见的 `<model, prompt KV cache>` 稳定工作流序列，在上一模型 Decode 阶段异步预取后续模型权重与 KV cache。
- **LLM 感知的两阶段内存回收（§5.3）**：由于回收权重仅需清零，而回收 KV cache 需先加密写回存储，回收代价与缓存淘汰优先级并不一致。框架采用两阶段回收：第一阶段优先归还回收代价最低的页（按调用率由低到高归还权重页，以及在低负载期通过异步换出提前写回存储的 KV cache 页），立即响应 OS 压力；第二阶段再异步按动态缓存优先级重整缓存（换出低优 KV cache 并重载权重）。
- **生命周期与完整性证明（§5.4, §8.1）**：依托 GlobalPlatform TEE `TEEC_OpenSession` 建立安全通道并支持远程证明；输出完成后返回带签名（请求哈希 + 响应哈希 + TA 私钥签名）的响应证明；写回存储的 KV cache 采用认证加密与基于可信版本计数器的防回滚保护。

## 关键证据

作者在 NanoPC-T6 开发板（8 核 CPU、16 GB 内存、6 TOPS NPU、2.65 GB/s SSD；Linux 6.1.57 + OP-TEE 4.5.0；RS-Monitor 约 4.5K LoC，RS-Infer Framework 约 8.3K LoC，基于社区逆向项目 `rk3588-npu` 实现 INT8 矩阵分块与 CPU/NPU 流水化 GEMM 并自适应切换 4 GB IOMMU 页表窗口覆盖 8 GB 空间）上进行了系统评估（§6, §7）。基线包括普通世界不保护基线 `NW-Base`、TrustZone+CMA+CPU 的 `Strawman`，以及启用流水线与 NPU 但仍用 CMA 的 `Strawman-OPT`（注意测试平台缺少内联存储加解密硬件，该特性在消融中通过仿真评估）：

- **关键原语微基准（§7.2, 表 1）**：
  - 8 GB 内存分配从 CMA 的 6440.67 ms 降至 568.58 ms（快 **11.33 倍**）；8 GB 回收从 503.64 ms 降至 157.69 ms（快 **3.19 倍**）。
  - RS-NPU 模式切换仅耗时 **0.21 ms**；8 GB SMMU 建立（435.48 ms vs. 429.74 ms）与任务启动（1.28 ms vs. 1.26 ms）分别仅增加 1.34% 与 1.59% 开销。
  - 异步与两阶段优化将 128 MB 内存回收延迟从 74.69 ms 降至 **2.89 ms**；按需保护重启（恢复 `S2PT` 并校验哈希）总耗时 **2.96 ms**。
- **无缓存单模型冷启动性能（§7.3, 图 5–7）**：
  - 在 1.7B–8B INT8 模型上，TTFT 相比 `Strawman` 平均加速 **7.15 倍**（最高 14.44 倍），相比 `Strawman-OPT` 平均加速 **1.85 倍**（1.43–2.42 倍），相对不保护的 `NW-Base` 仅增加 **4.85%** 开销；Decode 吞吐相比 `Strawman` 平均提升 **37.63%**，相对 `NW-Base` 仅下降 0.57%–5.92%（平均 2.88%）。
  - 在 0 GB 至 10 GB 不同后台内存压力下，TTFT 相比 `Strawman-OPT` 平均加速 **1.87 倍**（最高 3.05 倍）。
- **有缓存多模型与 Agent 工作流（§7.4, 图 8–9, 表 2）**：
  - 在 4 组双模型共享 4 GB 缓存测试（UltraChat、OpenAssistant、Dolly、Alpaca 数据集）中，TTFT 相比 `Strawman` 平均加速 **8.84 倍**，相比 `Strawman-OPT` 平均加速 **2.53 倍**（综合全套评测，摘要与结论报告平均 TTFT 加速分别为 8.00 倍与 2.19 倍）。
  - 在 10 个双阶段移动 Agent 工作流（表 2，涵盖 Fact-Checking、Privacy-Guard、GUI-Agent、Meeting-Assistant 等）上，端到端响应延迟（Model A 总耗时 + Model B TTFT）相比 `Strawman` 平均加速 **14.15 倍**（最高 24.30 倍），相比 `Strawman-OPT` 平均加速 **2.94 倍**（最高 4.05 倍）。
- **对普通世界应用的影响（§7.5, 图 10）**：
  - 与 7 GB SQLite 内存数据库混跑并分配 8 GB 安全内存时，`Strawman-OPT` 引起的数据库 p90 与 p95 延迟分别是 RS-Infer 的 **6.95 倍**与 **6.09 倍**。
  - 在内存仅够容纳单一负载、需与 `sysbench`、`pgbench`、`memtier`、`app-startup` 交替运行的端到端实验（图 10）中，RS-Infer 在保持低 TTFT 的同时保留了普通应用无推理基线 **97.2%** 的性能。
  - SPEC CPU 2017 测得开启 `S2PT` 时的虚拟化平均开销为 **2.46%**，且空闲期可通过按需保护完全消除。
- **消融实验（§7.6, 图 11）**：以 128-token Prompt 逐步叠加优化，RS-NPU 与 RS-Memory 贡献最大，平均分别降低 TTFT **49.72%** 与 **37.89%**；在此及流水线基础上，动态缓存进一步平均降低 **36.59%**；仿真内联加解密硬件可再平均降低 **16.06%**。

## 隐含假设与批判性分析

1. **普通世界客户端的 I/O 暴露与拒绝服务边界**：当调用方是普通世界 App 时，被攻破的内核仍可直接截获/篡改输入输出或绕过客户端验证代码（§3.2, §8.1），只有当调用方同样为安全世界 TA 时才能实现端到端输入输出机密性；同时，由于将内存分配与回收权交给普通世界 OS，恶意内核仍可拒绝分配（DoS）或频繁触发 `rsmem_reclaim`，只是无法窃取秘密或破坏模型权重机密性（DoS、物理攻击与侧信道均不在威胁模型内）。
2. **闭源 NPU 驱动与硬件接口兼容性风险**：尽管文中强调方案为纯软件且只需 TrustZone、ARM 虚拟化（EL2）与 SMMU 三项标准硬件特性（§8.3），但实现中因厂商闭源运行时（`rknn-llm`）呈黑盒状态而不得不依赖社区逆向项目实现 INT8 GEMM（§6）。在商用手机平台上，如何验证闭源 NPU 固件/驱动在沙箱隔离下不存在越权 DMA、隐藏内部持久状态或特定型号缺少硬件复位清理接口，仍是工程落地时的关键信任假设。
3. **测试平台硬件限制导致内联加解密未实机验证**：NanoPC-T6 硬件缺少 Qualcomm ICE / Google UFS ISE 等内联存储加解密引擎，相关收益（16.06% 额外 TTFT 降幅）仅通过仿真评估（§7.1, §7.6），且该硬件在安全隔离切换下的真实驱动状态清理与 SMMU 延迟尚未在实机上测量。
4. **按需保护与并发 Stage-2 用户的耦合**：EL3 冻结机制仅在无活跃推理、RS-Memory 清空且无其他 `S2PT` 用户（如 Android pVM）存在时才能关闭 `S2PT`（§4.4, §8.3）。在未来端侧同时常驻安全隔离虚拟机与安全 LLM 服务的场景下，该按需消除虚拟化开销的收益将被削弱。

## 关联脉络

- **与同期 TrustZone / pVM 机密推理方案对比**：相较纯 TrustZone 方案（如 `TZ-LLM` 通过流水线掩盖 CMA 合并延迟，或 `SmartZone`、`Confidential DL`），RS-Infer 通过页粒度 [[TEE-Resource-Isolation]] 彻底消除了连续内存迁移合并开销并引入跨世界协同内存调度；相较基于 Android pVM / Linux pKVM 的 `ASGARD`（§8.2, §9），RS-Infer 无需在 Guest VM 内维护完整内核与软件栈，复用 TrustZone 现有生态且空闲期可关闭 Stage-2 虚拟化开销。
- **与异构加速器 TEE 脉络衔接**：在面向 GPU/NPU 的可信执行环境研究（如 `StrongBox`、`XpuTEE`、`Graviton`、`SAGE`）中，底层机制多聚焦单个加速器本身的隔离；RS-Infer 则从系统级视角整合了内存管理、[[KV-Cache]] 持久化、[[On-Device-LLM-Serving]] 流水线与 [[ARM-TrustZone]] / EL2 `S2PT` 资源复用，面向 [[Confidential-AI-Inference]] 解决了端侧多模型 Agent 工作流下的全栈瓶颈。
