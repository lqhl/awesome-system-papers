---
type: paper
title: Mica：面向不可信组件云流水线的可证明机密计算扩展架构
full_title: "Sharing is caring: Attestable and Trusted Cloud Pipelines out of Distrustful Components"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857024.pdf]]"
source_md: "[[3828523.3857024.md]]"
tags: [tee, confidential-computing, arm-cca, attestation, ai-agent-security]
updated: 2026-11-29
---

# Mica：面向不可信组件云流水线的可证明机密计算扩展架构

> **原题**：Sharing is caring: Attestable and Trusted Cloud Pipelines out of Distrustful Components

## 核心问题与洞察

现有 Trusted Execution Environments (TEEs) 如 Intel TDX、AMD SEV-SNP 与 Arm CCA 仅提供了“半套”机密性保障：硬件保护 TEE 的私有内存不被高特权软件读取，并在启动时度量其初始代码与配置（如 Arm CCA 的 RIM/REM）。然而，TEE 既不约束也不证明（attest）**共享通道**——包括与不可信宿主机或其它 TEE 共享的内存、I/O 通信缓冲区（如 virtio、ACPI）以及向宿主机移交控制权的转换路径（图 1）。

这一盲区导致**机密性（Confidentiality）与代码功能正确性信任（Trust in Code）被强耦合**：只要 TEE 内部任何代码能访问共享通道，租户就必须将该组件全量纳入 TCB，假设其稳定、可审计且绝不出错或主动泄密。这在两类现代云工作负载中彻底失效：
- **Agentic 应用**：Agent 逻辑常根据 LLM 输出与外部工具调用在运行时动态生成或选择代码，无法在部署时静态度量。
- **多方协作 CVM 流水线**：由互不信任的独立厂商运维（如 Agent、本地模型、安全护栏、媒体处理节点），各方代码闭源且拒绝相互审计。

此前方案（如 Ryoan、CHANCEL 等应用层沙箱，或基于 AMD VMPL / Intel TDX 的 Veil、Verismo、OpenHCL、Erebor 等 Paravisor 隔离方案，图 2）要么需要重编译并强行束缚不可信代码，要么只能在单个 CVM 内部做隐式隔离，无法跨多个独立管理的 TEE 提供整条流水线级别的显式可证明保证。

**核心洞察**：参考 Lampson 的 Confinement Problem，将机密性从“信任 TEE 内部代码不泄密”解耦为“**对跨边界共享通道实施显式策略约束与群体远程证明**”。只要把所有外部通信（共享内存与控制流转换）显式化并交由固件层强制仲裁与传递性验证，即使中间处理节点运行完全不可信的代码，敏感数据流也只能沿经授权的拓扑结构流动，从而将应用层 TCB 锚定在极少数可信入口/出口网关组件上。

---

## 核心设计

Mica 作为 TEE 架构固件扩展（本文在 Arm CCA 的 Realm Management Monitor, RMM 上实现，无需硬件改动），将多个同机部署的协作 TEE 组织为一个 **Mica Group**（图 3），通过以下四项机制实现跨组件机密性：

### 1. 半动态策略模型与策略语言（§3.3、附录 A 图 7）
为了兼顾引导兼容性（TEE 启动期依赖不可信 Hypervisor 协助）与运行期强约束，Mica 采用**半动态生命周期**：TEE 在上传策略前可正常使用非保护内存完成启动；一旦调用 `RSI_UPLOAD_POLICY` 上传策略，策略立即生效且**不可更改**；若校验失败或与组内对端冲突，Mica 直接终止该 TEE。JSON 策略包含三部分：
- **Peers**：声明 `Self` 及对端节点的本地 ID、可选的初始证明哈希 `hash`，以及两个关键布尔属性：`is_gateway`（是否允许访问非保护内存/与宿主机交互）与 `strict`。设置 `strict = false` 允许松耦合更新，无需枚举该对端的所有外部通道；`strict = true` 则要求将对端的所有通道与邻居全部纳入策略约束，实现**传递性约束（Transitive Constraints）**。
- **MemChannels**：定义共享内存区域的 `size`、`type`（`PROTECTED` 或 `UNPROTECTED`）以及各对端的 `mappings`（含可选 `gpa` 与最大 `R/W/X` 权限）。支持通配符 `ANY` 及连接数上限 `count`（负数表示无上限），使网关或代理服务可被未知客户端安全复用。Mica 强制每个受保护共享物理页在单个 TEE 地址空间内仅映射一次，防止 GPA 别名（aliasing）攻击。
- **TransChannels（控制流通道）**：通过 `owner`、`type`（主动 `call` 或被动 `exception`）、事件 `range` 与动作 `policy`（`ALLOW`、`SCRUB` 擦除寄存器/中断信息、`BLOCK` 默认丢弃）限制 TEE 向宿主机切换时可能携带的隐蔽信道信息，同时保留对特定活性事件（如安全定时器或 IPI）执行 `SCRUB` 以防止独占核心。

### 2. 通道预标记与图遍历策略验证（§3.4、§4.2–§4.3）
Mica 将共享内存的**建立**与**激活**解耦：
1. **预分配与无权映射**：宿主机通过扩展的 `RMI_DATA_CREATE_UNKNOWN_SHARED` 将物理页标记为受保护共享页并记录于全局 **Shared Granule Table (SGT)**（通过 `RMI_SGT` 分配），同时在 Realm 的二阶段页表（RTT）中建立**无任何访问权限**的映射，并利用 `RMI_REALM_PD` 为每个 Realm 分配 RMM 独占的策略元数据页（PD）。
2. **锁定与图遍历校验**：当 Realm 上传策略后，RMM 锁定其内存映射，取消所有未在策略中显式列出的非保护内存映射，校验策略中的受保护通道与 SGT 中标记的物理页一一对应且无重复物理页。随后从当前节点出发执行工作队列图遍历：通过证明哈希或 SGT 中的 PA-to-Realm 映射解析本地 ID，检查两端策略在通道大小、类型、访问权限、网关/严格属性及控制流策略上是否一致。仅当至少两个已验证策略的 Peer 均映射同一受保护通道时，该通道才转为 `active` 并开放 RTT 访问权限；同时将策略摘要写入 CCA 的 REM 扩展度量寄存器。

### 3. 群体远程证明（Group Attestation，§3.5、§4.4）
Mica 保留原生单 Realm 证明以兼容非 Mica 服务，并新增 `RSI_ATTEST_TOKEN_INIT_GROUP` 与 `RSI_ATTEST_TOKEN_CONTINUE_GROUP`。RMM 遍历 SGT 中所有通过活跃通道可达的 Realm，将每个成员的标准平台证明报告、策略配置、通道激活状态（`active`/`inactive`）连同验证者提供的 Nonce 与 RMM 度量值汇总签名。只有策略中的 Gateway 节点能将该群体证明发送给外部验证者；一旦发生快照恢复、重启或 Realm 终止，原群体证明即失效。

### 4. Arm CCA 与虚拟化栈集成（§4–§5、表 1–表 2）
原型基于 OpenCCA 与 QEMU (`cca/2025-06-12`) 实现：
- **TF-RMM (`cca/v8`)**：新增 3,723 LoC（约占 RMM 代码量的 7%），新增 3 个 RMI 与 3 个 RSI（表 2）。
- **Host/Guest 内核与 QEMU**：Host 内核新增 537 LoC（<1%），引入 `KVM_MEMORY_ATTRIBUTE_PRIVATE_SHARED`；QEMU 新增 219 LoC（<1%），为 `ivshmem` 设备增加 `protected` 标志复用现有共享内存设施；Guest 内核新增 1,786 LoC（<1%），提供 `/dev/rsi_upload` 字符设备（将 JSON 编译为二进制 Blob 并预缺页）与群体证明 `ioctl`。
- **形式化验证**：内置转换器将 JSON 策略编译为 Alloy 谓词，利用 Alloy Analyzer 模型检验配置兼容性及是否存在通往宿主机的非法数据流路径。

---

## 关键证据

1. **性能与开销评估（OpenCCA 平台，§6.1，图 4–图 5）**
   在 Radxa Rock 5B（16GB RAM，4× Cortex-A76 + 4× Cortex-A55）上对 512 MB 内存的 Realm 与 256 KB（64 页）受保护通道进行测试（10 次取平均）：
   - **启动与建立开销**：额外 RMI 使 Realm 启动时间增加 2–4%；策略上传与校验耗时约 1.5 s；受保护 `ivshmem` 通道需向 Realm 世界委派新物理页，初始化耗时约 0.06 s/页（非保护 `ivshmem` 为约 0.012 s/页），属于一次性开销。
   - **群体证明开销（图 4）**：相比单 Realm 原生 CCA 证明，2 个 Realm 群体证明延迟为 246 ms（增加约 34%），报告体积增长约 35%；3 个 Realm 群体证明延迟为 598 ms（约 3 倍），报告体积增长约 60%（延迟上升源于原型每次证明需对 SGT 做平方级扫描，未做结构缓存）。
   - **跨 TEE 通信延迟（图 5）**：通道激活后的数据面直接读写受保护共享内存，无需 RMM 介入或软件加解密。在 256 KB 共享区域上对比通过非保护内存进行的 OpenSSL 加密通信（AES-256-CTR+HMAC-SHA256 与 AES-256-CBC+PBKDF2+HMAC-SHA256），Mica 保持了 **2.5×–14.5×** 的端到端消息延迟优势（复现并强化了 CAEC 的数据面性能）。

2. **真实应用场景与 TCB 缩减（QEMU 9.2.4 功能原型，§6.2，图 6）**
   实现并验证了四类典型工作流：
   - **(a) 网络代理 Agent (`RAgent <-> RNet`)**：LangChain Agent 只能经由使用 `ANY` 策略的极简网关 `RNet` 访问外网，防止动态生成的 Agent 代码直接映射宿主网络接口。
   - **(b) 本地机密推理 Agent (`RModel <-> RAgent <-> RNet`)**：`RModel`（llama.cpp）隔离运行专有模型，既不向 `RAgent` 泄露权重，也不接触宿主机网络。
   - **(c) 带护栏的推理流水线 (`RModel <-> RGuard <-> RAgent <-> RNet`)**：通过策略在平台层强制要求所有提示词与模型输出必须经由 `RGuard` 仲裁，无法绕过。
   - **(d) 多阶段视频内容审核（`RNet -> REnc (ffmpeg) -> RNudity (NudeNet) -> RNet`）**：策略严格限定单向有向数据流（仅读前驱、仅写后继），即使解码或审核组件被攻破也无法将明文视频外泄至宿主机。
   - **TCB 对比**：以仅增加 7% 的 RMM 固件 TCB 为代价，将应用层需信任的组件数量（TCB）较原生 CCA 缩减约 **2–3×**（仅网关 `RNet` 留在应用层 TCB 内）。

---

## 隐含假设与批判性分析

1. **硬件平台假设与真实硅片验证缺失**：Mica 依赖“固件层可拦截控制流转换”以及“跨 TEE 独占受保护共享内存（源自 CAEC）”两大前提，在 Arm CCA 的开放软件/固件架构下自然成立，但尚未在 AMD SEV-SNP（封闭 PSP 固件）或 Intel TDX（SEAM 模块及有限 TD 分区）上验证；且全部性能基准均跑在 OpenCCA 模拟器与 QEMU 上（QEMU 甚至受限于 3 GB 宿主内存上限），缺乏量产 CCA 硅片上的真实内存加密与 GPC 硬件开销数据。
2. **侧信道与可用性边界**：威胁模型明确排除时序与微架构侧信道以及拒绝服务攻击。尽管 `TransChannels` 通过 `BLOCK` / `SCRUB` 缓解了显式异常参数与中断触发频率泄露，但恶意组件仍可能借助共享缓存、内存带宽争用或共享内存写入时序向宿主机传递低带宽信息。
3. **动态性受限与证明扩展性瓶颈**：策略一旦上传即冻结不可修改，若流水线拓扑需动态扩缩容（例如新增非网关计算节点），受限于 `strict = true` 或对端静态哈希绑定时灵活性不足；此外，当前原型在 `RSI_ATTEST_TOKEN_*_GROUP` 中采用无缓存的平方复杂度 SGT 扫描，当流水线规模从 2 个扩展到 3 个 Realm 时证明延迟即跳升至 3 倍，大规模微服务图场景下需引入缓存或索引优化。
4. **“网关必可信”的最后一公里假设**：Mica 成功将中游计算组件移出 TCB，但并未消除对 `is_gateway = true` 组件（如 `RNet`）功能正确性的信任。如何通过形式化验证或极简化接口确保网关自身不被攻破或被上游恶意输入（如 Prompt Injection 诱导合法外连）滥用，仍需上层应用逻辑配合。

---

## 关联脉络

- **底层机制基础**：直接建立在 [[Arm-CCA]] 固件扩展模型与 CAEC 的跨 Realm 受保护共享内存机制之上，通过将内存分配与策略激活解耦来消除 CAEC 原本的组件互信前提。
- **对比同代隔离方案**：与 [[Ryoan]]、[[Veil]]、[[Erebor]]、[[VeriSMo]] 等在单 TEE 内做沙箱或 Paravisor 隔离的路线形成互补/替代关系——Mica 将隔离边界外移至平台固件层（RMM），支持原生未修改组件与跨 TEE 传递性证明。
- **典型受益场景**：高度契合 [[AI-Agent-Systems]] 中不可信动态代码执行、本地 [[LLM-Serving]] 模型保护与安全护栏（Guardrails）强制编排，以及多方联合数据处理流水线。
