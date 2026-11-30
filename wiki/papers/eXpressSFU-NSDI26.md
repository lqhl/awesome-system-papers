---
type: paper
title: "eXpressSFU：用 SmartNIC 卸载把视频会议 SFU 的处理时延压到八分之一"
full_title: "eXpressSFU: Toward Super-Scalable Video Conferencing with SmartNICs"
venue: NSDI
year: 2026
source_pdf: "[[nsdi2026-tran.pdf]]"
source_md: "[[nsdi2026-tran.md]]"
tags: [smartnic, video-conferencing, sfu-offload, webrtc, datapath-offload]
updated: 2026-11-30
---

# eXpressSFU：用 SmartNIC 卸载把视频会议 SFU 的处理时延压到八分之一

> **原题**：eXpressSFU: Toward Super-Scalable Video Conferencing with SmartNICs

## 核心问题与洞察

视频会议里的 SFU 不解码、只按接收者逐个复制转发，所以「每个入包要被复制 N 份」这件事把单包处理时延乘上了接收者数量。论文先把这条乘法关系推成硬预算（§3.1，图 3）：24 fps 要求一帧的包在 41 ms 内到齐，1080p@24fps 每帧约 2 个包，于是**单包处理预算只有 20.5 ms**；一个包要为 N 个客户端复制，则每客户端看到的包间隔约等于「单包处理时延 × N」。实测（§3.1，图 4、图 5）Jitsi 在 125 用户时单包约 0.25 ms，乘以 125 就是 31.25 ms，越过 20.5 ms 后接收端丢帧率陡升、反馈把码率压下去。单流能力因此只有 1080p 100 客户端、720p 180、360p 200。

摘要给出的分解是：加密、内存与 I/O 合计约 **79%** 的每包处理时延。作者在 SmartNIC 的 ARM 核上用 DPDK 做同样的数据面操作做对照（§3.2，表 1，单核口径）：包克隆 1029 → 241 ns（约 4×）、解密 9732 → 1253 ns（约 8×）、加密 3380 → 1247 ns（约 3×）、包 I/O 966 → 24 ns。两个原因：入包本来就要被复制成多份，天然形成批，DPDK 批处理把密码学与克隆成本摊薄；收发由网卡 DMA 引擎完成，ARM 核只发异步 DMA，省掉 PCIe 往返。

**核心洞察**（§4.2）：码率控制器其实只需要包头与包大小——VP9 payload descriptor 里的 TID/SID 已经足够做速率估计，**不需要载荷**。于是可以把一条包流劈成两条：完整媒体包留在 SmartNIC 上走快路径，只有 RTP 头与 payload descriptor 被 tail-trim 后送到主机做码率估计。这条「控制面读头、数据面读体」的拆分同时带来一个副产品——媒体内容不再出现在应用层，隐私面反而变窄了。

## 核心设计

三段解耦（图 6、图 7），慢控制面留在主机、快控制面与数据面一起搬上 SmartNIC：

- **慢控制面**（主机 CPU）：DTLS 密钥协商、数据通道、会议成员管理（join/leave），以及最重要的码率控制。它只做「选哪个质量档」的决策，**不参与媒体包收发**。
- **快控制面**（SmartNIC）：Forwarding Logic Unit，含 Selective Replication Engine（SRE）与 Stream Mapper，负责把慢控制面的质量决策逐包执行。
- **数据面**（SmartNIC）：Forwarding Execution Engine，含 Media Crypto Engine、Path Demultiplexer、Packet Replication & Rewriter。

**主机到网卡只有四个 API**（§5.1，表 2）：`send_keys`（每流加密与 salt 密钥）、`send_mapping`（入/出流 SSRC 映射与 seq 偏移）、`send_layers`（出流的 TID/SID 目标）、`expire_stream`（成员离开时释放 DPDK crypto 会话与密钥缓冲，顺带防止 SSRC 复用时旧密钥被误用）。控制消息走 PCIe 上的 DOCA Comm Channel，只有 root 可访问；tail-trim 后的媒体头与 RTCP 走网卡面向主机的接口。

**两种自适应码率都要在网卡上原生支持**，且对接收端完全透明（§5.2，图 9）：
- Simulcast：入流是多个独立 SSRC。切档时等新流的关键帧到达再替换映射，`tx_ssrc` 不变，只换 `rx_ssrc`；Stream Mapper 三步重写 RTP——出向 seq 加 1（首次用 `delta_seqNo` 对齐）、时间戳按帧内递增、源 SSRC 换成接收者的。
- SVC：单 SSRC 内含多层。降时域层任意时刻可做，升时域层要等 VP9 描述符的 **U bit**（算法 1）；降空域层要等 **B bit**（新帧起点），升空域层要求 **P bit = 0**（无帧间预测）且一次只能升一层（算法 2）。另外因为低空域层包更少，还必须重写 RTP 的 **M bit** 来正确标示帧尾。

**多核负载分配**（§5.3）：master 核收包并轮转把流分给 worker；接收者多时改成把解密与复制上移到 master，各 worker 只负责互不重叠的接收者子集，避免单点排队累积。每个核持有独立的 DPDK crypto session（`rte_crypto_sym_xform`），无跨核锁。

**实现**（§6）：主机侧改 Jitsi Videobridge，**254 / 69,409 行**；网卡侧是 BlueField-2 上 8 个 ARM 核的 DPDK 程序，配 OVS 与 Scalable Functions 把入包先导进 DPDK，加密用 Cryptodev Scheduler PMD。

## 关键证据

平台（§7.1，表 3）：100 台裸金属客户端跑 Chrome Driver，SFU 侧 Intel i9-14900K（24 核）+ 100 GbE BlueField-2；会议规模 15/50/100，均为 1080p 或 720p@24fps、单发送者多接收者。跑 Jitsi 时把网卡配成纯网卡、包绕过 ARM 核，保证同硬件对照。

- **处理时延（§7.3，图 13）**：150 用户下每包处理时延约为 Jitsi 的 **1/8**。图 14 进一步显示单 ARM 核下要到 **300 并发用户**才越过 20.5 ms 这条降质线。
- **吞吐（图 15）**：单核 300 用户 1080p@24fps 不降质，goodput 比 Jitsi **26×**；Jitsi 在高负载下因为接收端大量丢帧报告而彻底停止转发。
- **扩展性（§7.2，图 10–12）**：1080p 大会议下随 ARM 核数近似线性；720p 时差距收窄；15 人的小会议且低分辨率时两者表现接近。
- **功耗（§7.5，图 17）**：静态都是 113 W；250 用户时 Jitsi 的额外计算功耗到 **55 W 以上**，eXpressSFU 保持 **22 W 以下**，最多降 **60%**。
- **收益边界**：优势几乎全部来自「高分辨率 + 大会议」这个时延预算最紧的角落；分辨率或规模降下来后，ARM 核的性能劣势会抵消卸载收益。向外扩只能靠 BlueField-3（ARM 核翻倍）或一机多卡（§7.2，§8）。

## 隐含假设与批判性分析

1. **三个头条数字口径各不相同**：8× 是单包处理时延（图 13，150 用户）；3× 是 1080p@24fps 大会议可承载用户数（结论）；60% 只算「额外计算功耗」，不含两边共有的 113 W 静态功耗。按整机功率算，节能幅度会被明显摊薄。
2. **20.5 ms 被当成开关，而真实降质是渐变的**：这条线来自「一帧 2 个包 / 41 ms」的简化，且默认接收端一旦越线就整体降档（图 3 的模型）。真实 WebRTC 有 jitter buffer 与部分丢帧容忍，把跨线等同于降质会高估阈值的锐利度。
3. **带宽与包率上限完全没测**：100 用户 1080p 的单发送者会放大成 MB/s 级 egress，论文只报时延与用户数，没有给出 egress 带宽/包率饱和点，也没说 100 GbE 或 NIC 的 DMA 队列何时成为下一道墙。
4. **会议形态过于单一**（表 3c：1 发送者 + N 接收者）：没有多人同时上行的对称会议，也没有多 SFU 级联。对称会议里最贵的解密（表 1 中 9732 ns 降到 1253 ns 的那一项）会与 egress 复制争抢同一批 ARM 核，论文没扫这个混合比例。
5. **「控制流量只占 16%」是设计的支柱，但这一比例不是常数**：§3.2 用它论证主机仍有余量，可是 RTCP 报告是每接收者一份，参与者越多主机侧控制流量增长越快。这个交叉点没有被量化。
6. **对手选得少**：只与 Jitsi、Janus 两个 CPU 实现对照。§9 提到已有用 P4 交换机做 SFU 复制的方案，但没有实测对比；P4 方案的交换机本地性在多机架部署里可能更优，eXpressSFU 的独特性其实在「可透明替换既有软件 SFU」，这一点没有被量化。
7. **8× 解密收益不含硬件密码学引擎**：§6.2 明说 BlueField-2 上 DPDK 拿不到 AES-GCM 硬件加速（MLX5 crypto 只支持 IPsec），所以收益全部来自 DPDK 批处理与消除 PCIe 往返。§8 又说 BlueField-3 的第二块 crypto 模块「API 不适合 SFU」（附录 B）。这意味着换更快的网卡不一定带来等比例收益，方案的性能上限被软件密码学路径锁住。
8. **E2EE 只在背景里描述**（§2.3、图 2b）：端到端加密下载荷双加密、分层信息仍在明文头里，理论上这条路径仍成立，但论文既没实现也没评测，而 E2EE 恰恰是隐私敏感场景的真实部署形态。

## 关联脉络

- **WebRTC / SFU 谱系**：Jitsi Videobridge（本文基线，也是唯一改动的组件）、Janus、Kurento、Licode、MicroTalk；以及把 SFU 操作卸载到 P4 可编程交换机的路线（§9）。eXpressSFU 的位置是「**在保持软件 SFU 语义不变的前提下，把逐包重复操作搬到一个不经过 PCIe 的执行域**」。
- **与本批相邻工作构成完整链路**：[[Blade-NSDI26]] 处理无线侧竞争控制造成的短时投递干旱，[[LADR-NSDI26]] 处理云游戏传输的丢包与恢复，[[Stimpack-NSDI26]] 从渲染侧下调边缘开销换密度，[[SMEC-NSDI26]] 在 5G MEC 上做 SLO 感知调度。eXpressSFU 独占「服务端媒体转发」这一段，其余几篇分别覆盖接入侧、传输侧与计算侧——把它们放在一起才是一条端到端实时媒体的时延账单。
- **技术族**：[[Programmable-Data-Plane]] 的「集中决策 + 可编程执行」范式在这里变成「主机决策 + 网卡执行」；[[In-Network-Computing]] 提供更广的坐标系（交换机 ASIC、FPGA、SmartNIC 三种载体）；SFU 的码率控制本质上是接收端反馈驱动的自适应，与 [[Congestion-Control]] 的控制回路同构。上游依赖是 [[WebRTC]] 的 SRTP/DTLS 语义与 VP9 的 SVC 分层字段。
- **可迁移判据**：判定一次卸载是否值得，看「被卸载的操作是否**逐包、可批、且跨 PCIe 有固定成本**」。包克隆与加解密全部命中，复杂控制逻辑（会议管理、码率决策）一条都不命中，这正是本文三段划分的依据，也解释了为什么简单的「整机卸载」或「整机不卸载」都做不好。
