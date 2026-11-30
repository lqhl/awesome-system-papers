---
type: paper
title: NVIDIA GPU 机密计算的安全剖析
full_title: "Blueprint, Bootstrap, and Bridge: A Security Look at NVIDIA GPU Confidential Computing"
venue: MLSys
year: 2026
source_pdf: "[[812b4ba287f5ee0bc9d43bbf5bbe87fb.pdf]]"
source_md: "[[812b4ba287f5ee0bc9d43bbf5bbe87fb.md]]"
tags: [confidential-computing, gpu-tee, remote-attestation, side-channel, reverse-engineering, pcie]
updated: 2026-11-30
---

# NVIDIA GPU 机密计算的安全剖析

> **原题**：Blueprint, Bootstrap, and Bridge: A Security Look at NVIDIA GPU Confidential Computing

## 核心问题与洞察

NVIDIA GPU-CC 自 Hopper 起把机密计算的信任边界从 CPU 扩到 GPU，对应用层完全透明：启用后既有 CUDA 程序无需改动（§1）。代价是这份「无缝」由一个专有且高度复杂的软硬件栈支撑，外部研究者几乎无法判断它是否真的满足机密计算的安全要求。作者把障碍归成三条（§1）：缺公开规格（FSP、GSP、SEC2 这些引擎只在框图里出现，专利措辞又写得极宽泛）、专有生态（GPU 侧固件不开放，只有 kernel module 与 nvTrust 开源）、系统复杂度（为兼容遗留组件而在异构路径上叠加保护，同一份 CPU-GPU 传输有多条数据路径、各自格式与粒度不同）。

**关键洞察**：GPU-CC 的薄弱点不在密码算法，而在「兼容性驱动的叠加设计」留下的元数据与控制信号。作者因此不按组件、而按**时间轴**把系统切成三段，因为三段需要完全不同的方法论（§4）：

- **Blueprint**：静态状态，各架构引擎的职责。固件闭源、行为不可直接观测，只能靠拦截软件栈与引擎之间的通信、再与专利描述交叉验证。
- **Bootstrap**：初始化，系统如何进入可信状态。拦截 kernel driver 的启动序列，并量化安全机制的执行力度（例如防火墙到底挡住了多少寄存器）。
- **Bridge**：运行时，受信 CPU 域与 GPU 域之间的数据搬运。逐条数据路径做实验，评估机密性（C）与完整性（I）。

威胁模型继承 VM 级 CPU-CC 并向外扩展（§3）：攻击者控制启动固件、SMM、宿主 OS、Hypervisor、外设，可监听与篡改 CPU-GPU 互连、可通过带内工具或 BMC 改 GPU 配置、可刷 VBIOS、可拆卸重挂 GPU。可用性与物理拆封探测明确排除在外。于是攻击面收窄为三向：CVM 本身的 VM-CC 漏洞、CPU-GPU 互连上的传输数据、GPU 硬件侧信道。这个切法是全文的立足点——它把「无法审计的闭源系统」变成「三组可被拦截与测量的边界」。

## 核心设计

### 1. Blueprint：三个安全引擎与一条信任链

作者把参与 GPU-CC 的引擎归纳为四类（§6，图 1）：

| 引擎 | 形态 | 在 GPU-CC 中的角色 |
|---|---|---|
| **FSP** | RISC-V 微控制器 | 信任链早期安全启动；校验 GSP-FMC 与 GSP-RM 的签名后拉起 GSP |
| **GSP** | RISC-V + AES 硬件 | 控制面；承载 SPDM Responder 做密钥协商，跑 GSP-RM 提供 RMAPI RPC |
| **SEC2** | RISC-V，专为 GPU-CC 设计 | 建 CPR、切 GPU-CC 模式、出证明报告、安全数据传输、内存清洁、安全工作提交 |
| **CE** | 拷贝引擎 + AES | 大块数据搬运的加解密与完整性校验，配合 MMU 做 CPR 访问控制 |

两条细节值得注意。其一，SEC2 **只能解密与验签、不能加密**，所以没有 `sec2_cpu_*` 方向的反向密钥，SEC2 回传 CPU 的协调信号无处加密（§A.5）。其二，GTC 演讲把「设置 GPU-CC 模式与出证明」归给 FSP，而专利归给 SEC2；作者判断这是功能迁移而非矛盾，因为两者都在可信边界内（§6）。

### 2. Bootstrap：SPDM 派生密钥、BAR0 防火墙、五证书链

信任链顺序为 CEC EROT（Microchip CEC1736）→ FSP → GSP → SEC2，CEC EROT 与 FSP 的 Boot ROM 双层验证 FSP 固件（§7.1）。GSP 启动是五步：driver 从归档中抽出 GSP-FMC/GSP-RM 放到非保护内存并算出所需内部内存大小、构造带哈希与签名的 CoT 载荷经 MCTP 送给 FSP、FSP 验签并执行 GSP-FMC、GSP-FMC 把 GSP-RM 拷进设备内存并自校验、跳到 GSP-RM 入口（§7.1）。

密钥全部从 kernel driver 内 SPDM Requester 与 GSP 内 Responder 协商出的 master secret 派生（§7.2）。按引擎分类：GSP 六把（`*_locked_rpc` 保护 RMAPI 双向、`*_dma` 保护内存传输、两把 fault 密钥分 replayable/non-replayable）、SEC2 六把（data 与 hmac 各配 user/kernel、外加 scrubber 两把）、每个逻辑 CE 四把（user/kernel × h2d/d2h），H100 支持 8 个逻辑 CE，合计 **32 把**。

防火墙是 BAR0 Decoupler：正常模式下管理员可经 BAR 读写全部寄存器与设备内存，GPU-CC 下这些访问被挡，只留少量管理必需字段（§7.3）。证明侧，设备内置 DIK 与对应证书，验证者拿五张证书（Attestation、Device Identity 由 GPU 提供，Provisioner、Model、Root 由 driver 提供）反向验证并用本地 Root 替换根、逐张查 OCSP，再取证明报告；报告含 64 条结构化 measurement，验证者按 driver/VBIOS ID 从 RIM 服务取基准值逐项比对（§7.4，图 3）。

### 3. Bridge：六条数据路径的「staging buffer」范式

运行时数据必须先经 staging buffer（CVM 与 GPU 都能访问的非加密共享内存）中转：写入方在私有内存里加密/签名，放进 staging，接收方验签/解密再落到 CPR（§8，图 4）。作者用「driver 代码分析 + 运行时监控」识别出六类路径（§8、§A）：CPU-GSP RPC、CPU-GSP 内存传输、GPU 内存缺页、UVM、内存清洁、CUDA。逐条结论都是「payload 保住了，元数据没保住」：

- **RPC**：只有 command/status payload 加密，physical address table、队列头与元素头全明文。
- **缺页**：UVM driver 在非保护内存开两个 shadow buffer（replayable / non-replayable），GSP 加密后写入，但 shadow buffer 的 PUT 指针被复用 BAR0 访问计数器暴露给 CPU。
- **UVM**：变成两阶段多通道——SEC2 Channel 先验签建立 **16 对** WLC/LCIC，再由 WLC 间接拉起 UVM CE push；WLC/LCIC/CE 的 GPFIFO、GPPUT、tracking semaphore 都在 CPR 或密文里，唯独 SEC2 Channel 自己的这三样既未签名也未加密。
- **清洁**：SEC2 scrubber 通道的方法只签名不加密，完成信号无保护，`cpu_sec2_data_scrubber` 已派生但从未使用。
- **CUDA**：用户态驱动闭源，只能由 `GetKMB` 取到的 `cpu_sec2_{data,hmac}_user` 与 `lce{x}_{h2d,d2h}_user` 反推哪五类数据需要保护，作者明确标注这是「reasoned speculation」。

## 关键证据

测试平台为双路 AMD EPYC 9634（开 SEV-SNP）加 8 张 H100 SXM5（各 80 GB，VBIOS 96.00.61.00.01），宿主 Ubuntu 22.04.5 + Linux 5.19.0；因当时代码不支持多 GPU，只直通一张给 CVM，两个 guest 分别跑 RHEL 9.4 + driver 550.54.15 + CUDA 12.4 与 Ubuntu 22.04 + 570.86.15 + CUDA 12.8（§5）。原文表 1（密钥清单）与表 2（路径安全等级矩阵）在解析稿里是图片，下列数字均取自正文叙述。

1. **防火墙覆盖率**：以 4 字节步长扫完 H100 的 16 MB BAR0（共 0x400000 次读）。非 GPU-CC 模式 7.94% 字段返回值、80.25% 返回错误；GPU-CC 模式 **99.78% 返回 0**，仅 **0.02%（1,042 个字段）** 返回非零，0.19% 返回错误（§7.3，图 2）。归零本身也构成混淆：攻击者分不清「未映射」还是「被保护」。
2. **RPC 元数据泄露面**：解出 **1,588** 种 RMAPI 命令编码。physical address table 共 **129** 项（1 项自指 + 1 项 command 队列头 + 63 项 command 元素 + 1 项 status 队列头 + 63 项 status 元素）；首项存自己的物理地址，于是按 4096 字节步长扫全机物理内存、找「值等于自身地址」的页即可唯一定位该表（§A.1，图 5）。
3. **计时信道**：整个 CVM 生命周期拦截到 **4,394** 次 CPU-GSP 传输（453 读、3,941 写），尺寸 8 至 4,096 字节。8–256 字节区间的耗时被 RPC 固有开销主导、与尺寸无关；4,096 字节明显右移，两者直方图呈双峰（§A.2，图 6）。
4. **UVM 的结构不对称**：SEC2 Channel 只有 1 个，WLC/LCIC 各 16 个且一一配对，对应最大 16 路并发 push（§A.4，图 7）。
5. **清洁通道的三个缺口**：签名不加密、completion semaphore 无保护、data scrubber 密钥闲置；又因 SEC2 无加密能力，回传信号在架构上就无法加保护（§A.5）。
6. **CUDA 的密钥归属**：user 态只用 `cpu_sec2_{data,hmac}_user` 与 `lce{x}_{h2d,d2h}_user` 两类密钥，kernel 空间对 kernel launch 与数据搬运无可见性（§A.6）。

关键结论落在「部分完整性损失」而非「机密性全面失守」：payload 有 HMAC 与签名兜底，攻击者改的是 `readPtr`/`writePtr`、GPFIFO/GPPUT、tracking semaphore 这些顺序与协调信号，能改 RPC 的顺序、重复与遗漏，能观察传输尺寸与清洁活动（§8 末）。

## 隐含假设与批判性分析

1. **结论被平台配置限死在「单 GPU + Hopper」**。当时代码不支持多 GPU，论文显式把 Multi-GPU 与 Trusted I/O 推到附录概念讨论（§2、§B）。而作者自己在 §B.1 承认 Protected PCIe 模式只加密 PCIe、NVLink 与 NVSwitch 上的 GPU 间传输「出于性能考虑不加密」，加密要等 Blackwell。也就是说多卡训练这个最需要机密计算的场景，恰好落在实测证据之外，而它的 staging buffer 语义与单卡完全不同（跨 GPU 的 peer-to-peer 密钥）。
2. **Blueprint 的因果链是二手的**。FSP 与 SEC2 的职责划分依赖开发者论坛的一条工程师回复、专利措辞与二进制拦截三者的交叉印证，作者反复用「evidence indicates」「likely reflects a migration」。这意味着「哪些引擎负责什么」这一层结论的置信度低于后面的实验测量，读者无法区分「观测到的」与「对齐专利后认为合理的」。
3. **CUDA 路径的结论是推测而非测量**。CUDA 运行时与用户态驱动闭源，作者只能拦截 OpenSSL 与 kernel driver 的交互，再由密钥类型反推五类数据「should be protected」。因此表 2 里 CUDA 一行大量是未知或潜在风险标记，而 CUDA 恰是唯一直接承载用户模型与数据的路径。全文最关键的路径，证据最弱。
4. **寄存器扫描量化的是「可访问字段数」，不是「可利用性」**。99.78% 归零被当作防火墙生效的证据，但剩下的 1,042 个字段语义未知——作者只能呼吁 NVIDIA 披露。于是「0.02% 是否构成漏洞」这个问题在论文里没有被回答，它把一个安全判断降级成了一个可复现的计数。
5. **计时信道停在「潜在」层面**。4,394 次样本里读写严重不均（453 对 3,941），尺寸只取 8/256/4,096 三档，论文没有做端到端的信息恢复实验，只展示了双峰分布。所以它是「可观测的尺寸依赖信号」，不是「已被利用的信道」；建议的 constant-time 或加噪也没有成本评估，而 RPC 在 GPU-CC 下已在关键路径上。
6. **所有缓解建议都在扩大加密范围，却不谈代价**。给 RPC 元数据加密、给 SEC2 Channel 的 GPFIFO 加密、给 scrubber pushbuffer 加密，都会落在 CPU-GSP 这条已经很慢的路径上（§8 的「Key Takeaway」只提安全收益）。对机密推理这类本就因 staging buffer 双向加解密而性能受损的场景，这个成本是决策相关的。

## 关联脉络

- [[Confidential-Computing]]：本文是该概念页「异构加速器 TEE」一栏在安全侧的实证补位——那里记录的是 H100 开 CC 后 H2D/D2H 带宽的暴跌，本文则说明这条被加密保护的路径上有哪些元数据仍然裸奔，性能惩罚与残留泄露是同一套设计的两个后果。
- [[VM-Isolation-and-Introspection]]：方法论同源。CVM 里跑被测负载、在宿主侧拦截、再用参数空间扫描（这里是 16 MB BAR0 逐 4 字节）刻画「隔离到底隔离了什么」，是这类工作共同的取证手段。
- [[Hawkeye-MLSys26]]：同批次、同属「闭源 NVIDIA 硬件上的逆向」。Hawkeye 用定向测试反推张量核的舍入与累加语义，本文用定向实验反推引擎职责与数据路径保护；两者都把「无法读源码」转成「可以设计的实验」，也都只能给出被测架构范围内的结论。
- [[ZK-APEX-MLSys26]]：互补的另一条信任路线。本文处理「硬件替我保密」，同批次的 ZK-APEX 处理「我用证明替自己作证」，两者在同一个部署里可以叠起来：GPU-CC 保数据不被宿主看见，密码学证明保计算结果不被服务方替换。
- 论文自身留下的空白值得记录：附录 B 讨论的 TDISP/SPDM/IDE 与 TSM/DSM 那套 Trusted I/O 一旦上 Blackwell，staging buffer 这个「软件加解密中转」范式会被硬件直通取代，本文的全部发现都是那一代之前的快照。所有漏洞已按流程报给 NVIDIA PSIRT（摘要）。
