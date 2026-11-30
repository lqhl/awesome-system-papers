---
type: paper
title: Rakaia：在 TCP 接收路径内做消息级调度以消除 RPC 队头阻塞
full_title: "Rakaia: Scalable In-Kernel Scheduling for TCP-Based RPCs"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-yang-rui.pdf]]"
source_md: "[[osdi26-yang-rui.md]]"
tags: [rpc, tcp, hol-blocking, kernel, scheduling, grpc, ktls]
updated: 2026-11-30
---

# Rakaia：在 TCP 接收路径内做消息级调度以消除 RPC 队头阻塞

> **原题**：Rakaia: Scalable In-Kernel Scheduling for TCP-Based RPCs

## 核心问题与洞察

数据中心几乎全部通信都是 RPC，而生产环境仍普遍把 RPC 复用在 TCP 之上（gRPC、Thrift、Memcached 皆然）。矛盾在于：**TCP 是字节流抽象，RPC 是消息**。POSIX 把 per-connection 的无结构字节流暴露给用户态，内核不为消息划界，于是出现两种队头（HOL）阻塞（§2.1）：

- **连接内 HOL**：同一 TCP 流上的若干 RPC 默认被顺序处理，一个慢 RPC 拖住其后全部；
- **连接间 HOL**：请求在不同连接上分布不均，导致核间负载严重失衡。

已有系统用两种方式回避这块「错配」，但都牺牲可部署性：自造消息级传输（Homa、SIRD、dcPIM）或绕开内核用用户态协议栈（eRPC、Shinjuku、ZygOS、Caladan）——需改造客户端、专用硬件或非标基础设施，在多租户云里难以落地（§1）。论文要回答的问题是：**能否不引入复杂用户态机制、也不牺牲可部署性，得到无 HOL 阻塞的高性能 RPC？**

作者的答案建立在两条洞察上（§1、§3）：

1. **解析与调度应该发生在处理入包的同一个 softirq 上下文里**。内核本来就在每个包到达时执行 TCP 接收路径，在此处顺带做消息切分与调度，边际开销极小，并且完全省掉了用户态那条「I/O 线程 → 工作队列 → worker 池」的流水线及其同步、上下文切换代价。
2. **消息必须与它所在的 TCP 连接解耦**，才能做全局调度、实现真正的工作守恒（work conservation），并把一个**完全不感知连接**的消息 API 暴露给用户态。

第二条洞察正是 Linux 现有内核方案 **KCM（Kernel Connection Multiplexor）** 的失败点：KCM 采纳了第一条（用 strparser 在内核切分消息），却把消息绑在各自的 TCP 连接上、只做本地调度，因此仍受**连接间** HOL 阻塞；而且它为每个连接、每个应用线程各建一个 KCM socket，$T$ 线程 × $C$ 连接 = **$T\times C$ 个 socket**，高连接数下二次爆炸（§2.4）；当前 KCM 也不支持 kTLS。

论文用排队论把这层直觉量化（§2.2，图 1–2）：**CP**（连接分区 FIFO，靠 RSS 静态绑定）、**CS**（连接共享 FIFO，空闲线程可 poll 任一连接，但处理期间连接仍被独占）、**MS**（消息共享 FIFO，消息进入共享队列，任意空闲 worker 可取）。离散事件仿真（20 核、Poisson 到达、零系统开销）显示：CP 即使 5,000 连接也难均衡负载；CS 消除连接间 HOL 但保留连接内 HOL；**而 CS-5,000 几乎等同 MS**。于是有两条约束：(i) MS 能降尾延迟；(ii) **连接/核比越大，HOL 影响越小**——但集中式 MS 的实现开销必须足够低，否则收益被自身机制吃掉。

## 核心设计

Rakaia 以约 3,000 行 C 的**可动态加载内核模块**实现（Linux v6.8），另有约 60 行内核补丁仅用于注册新 socket 类型，不改动 TCP 栈语义（§4）。它不改 TCP/IP 栈——这也意味着底层栈的任何优化都被自动继承。

### 1. 与下层 TCP 的挂钩（§3.3）
沿用 KCM 所用的 `strparser`（内核里在 TCP 流中识别消息边界的设施），但**把它从「长度定界」扩展到 HTTP/2**。每个 TCP 连接通过 `rakaia_attach`（在 Rakaia socket 上的 ioctl）注册时，创建一个 `rakaia_psock` 包装结构，持有新的 strparser 实例与发送路径所需字段（图 4a）。

- **Memcached**：解析固定长度头取 payload 长度，并用二进制协议的 opaque 字段匹配请求与响应。
- **HTTP/2/gRPC**：每个 RPC 映射为一个 stream，由多个 frame 组成。解析器读每个 frame 的 stream ID/长度/类型/标志，把完整 frame 追加到哈希表中 per-stream 缓冲；收到 `END_STREAM` 时合并成完整消息上送。**控制帧（PING、WINDOW_UPDATE）完全在内核处理**，因此流控更新与确认无需系统调用与上下文切换（§4）。

### 2. 逻辑集中、物理分布的调度器（§3.3）
消息重建后，Rakaia 把指向对应 `rakaia_psock` 的指针**塞进消息第一个 skb** 再入队——这是「消息携带来源连接」的唯一位置。调度层为**每个核维护一条 FIFO 队列**，任何消息可进任何队列，用 **P2C（power-of-two-choices）** 采样两条队列投到较短者：若被选中队列为空（说明有 worker 空闲）则**直接递送**、零排队；本地队列耗尽时**窃取**其他活跃 socket 的工作（用位图跟踪非空队列，同样 P2C 选受害者）；全局无工作则 idle。轻载靠直递、重载靠堆积 + 窃取再平衡，从而在**不设全局队列**的前提下逼近集中式 MS。因为分发粒度是消息，**负载均衡对连接数不敏感**：即使连接很少，P2C 也能保证队列长度紧界。

### 3. 连接无关的消息 API（§3.2，表 1）
新增协议族 `AF_RAKAIA` 与协议标识 `RAKAIAPROTO_CONNECTED`。每个 worker 线程只建**一个** Rakaia socket 处理所有 TCP 流量：API 面只多了一个 `rakaia_attach` ioctl，收发仍用 `recvmsg`/`sendmsg`。因为所有传输状态都留在 TCP 栈里，Rakaia socket **不保存任何 per-connection 记账**；用 epoll 时一个线程只需监视 1 个 fd 而不是每连接一个。它借鉴 Homa/Linux 的「单 socket 收发离散消息」，但 socket 纯粹是面向内核的接口、不维护远端 peer 状态。

`recvmsg` 把消息拷到用户态时会**取出并缓存**那个 `rakaia_psock` 指针，于是后续在同一 Rakaia socket 上的 `sendmsg` 能找到正确的 TCP 连接回发响应，而**不向用户态泄露任何连接信息**。

### 4. 发送路径的两阶段委派（§3.4，算法 1）
并发向同一 TCP socket 发送必须拿 `sk_lock`，会串行化并让部分发送者睡眠。Rakaia 让每个 `rakaia_psock` 维护轻量 **`virt_queue`** 暂存队列，入队**不触碰 TCP 锁**，再查布尔标志 `tx_in_use`：若已被置位则**立即返回用户态**（委派完成）；否则自己成为指定发送者，加锁把 `virt_queue` 全部搬入 `sk_write_queue` 并调 `tcp_push`，持锁期间**反复重查** `virt_queue` 把并发新到的消息一起 flush，确认空后才清标志、解锁。

消息**逐条独立拷贝**到各自新分配的 skb，而非按目的 socket 批量打包：后者虽省 skb 分配，却引入额外延迟与复杂同步（部分拷贝失败时难释放含多条消息的 skb）。发送路径也不走 `tcp_sendmsg`（其加锁、分配、拷贝逻辑都是多余的），而是把序列号初始化、rx backlog 处理搬进 `rakaia_sendmsg`，最后调既有 `tcp_push`。

### 5. 与 TLS 组合（§3.5，图 6）
内核解析需要看到明文，而 kTLS 恰好提供：握手在用户态完成、会话密钥交给内核，记录层加解密在内核做。接收侧 kTLS 把密文切成 TLS record 交给 strparser，后者反向查询 kTLS 解密模块取明文再跑解析程序；发送侧把明文交给 kTLS 加密后经对应 TCP 连接发出。妥协之处：kTLS 现有实现**在 softirq 中并发解密不可靠、有争用**，故 Rakaia 从 workqueue 调用解密模块——这是 TLS 场景吞吐下降的直接原因，作者计划打补丁修掉。

## 关键证据

CloudLab xl170（Xeon E5-2640v4，10 核→服务器用 **20 超线程**；Ubuntu 24.04 + Linux 6.8），全部实验 compute-bound；负载生成器为 Lancet 扩展版（一次性建连 + Poisson 开环发压），报告客户端观测的 P99 尾延迟 vs 吞吐（§5.1）。服务时间取 fixed / exponential / bimodal（90% 为 $\bar S/2$、10% 为 $5.5\bar S$），粒度 100 µs 与 20 µs，连接数 20 / 80 / **5,000**。

- **是否真的贴合 MS 模型（§5.2，图 7–8）**：100 µs 任务、仅 20 连接时 Rakaia 稳定约 **160 KQPS**，TCP-CS 在 bimodal 下只有约 **40 KQPS**（连接内 HOL 最严重时 Rakaia 约 **4×**）；连接增到 5,000 后 TCP-CS 大幅改善（与仿真一致），但仍落后 Rakaia **7%**。KCM 在 bimodal 下约 **30 KQPS**，仅为 Rakaia 的 **19%**；TCP-CP 因 HOL 阻塞而基本无竞争力。20 µs 任务下系统开销占比更高：Worker Pool 对配置极敏感（fixed 下尚可，exponential/bimodal 下明显退化），KCM 甚至不如朴素 TCP-CP/CS，Rakaia 则保持优势。
- **gRPC-Go（§5.3，图 9a，表 2）**：80 连接时 gRPC-Rakaia 已比 gRPC-POSIX 多承载 **39%** 负载；gRPC-POSIX 在 5,000 连接时吞吐比 80 连接时**下降 11%**，而 gRPC-Rakaia 几乎不变，优势扩大到 **1.56×**。CPU 分解（170 KQPS）显示根因：POSIX 版 goroutine 从 80 连接的 **1,077** 个涨到 5,000 连接的约 **17,000** 个（**16×**），Go 调度器占 **6–8%** CPU、栈增长（morestack）最高占 **12.3%**；Rakaia 版始终只保留**几十个** goroutine（20 worker + 少量 runtime）。5,000 连接时下沉到内核使内核时间仅增 **1.8 个百分点**，用户态时间减少 **22.7 个百分点**。
- **gRPC-C++（§5.3，图 9b）**：对 async 与 callback 两种 API（sync 因其线程池随活跃 RPC 动态增长被排除），80 连接下分别提升 **2×** 与 **2.33×**，5,000 连接下 **2.69×** 与 **2.67×**——高于 Go 是因为 C++ 线程模型开销更大。
- **TLS（§5.4，图 10）**：100 µs 任务下 Rakaia-kTLS 约 **120–130 KQPS**，与 TCP-CS-TLS / Worker Pool TLS 的约 130–140 KQPS 接近；20 µs 下 TLS 开销凸显，Rakaia-kTLS 仍有约 **320–340 KQPS**（TCP-CS-TLS 约 380），而 Worker Pool TLS 掉到约 **200–220 KQPS**（其 I/O 线程数按无加密情形调优，加密后提前饱和）。
- **真实应用（§5.5，图 11–12）**：Silo 跑 TPC-C（关闭 GC、不做 SQL 编解码）服务时间多峰。**500 µs** 尾延迟约束下 Rakaia 达 **350 KQPS**，TCP-CS-80 为 **309**、Worker Pool 为 **299 KQPS**；TCP-CP-80 与 KCM 早崩。经 gRPC-Go 承载 Silo 时，gRPC-Rakaia 在 80 / 5,000 连接下分别提升 **1.25×** 与 **1.39×**。OpenTelemetry Collector（OTLP over gRPC，每请求 10 个 span、batch 8192 spans / 200 ms）在 2 ms P99 SLO 下：noop exporter 从 **142 → 192 KQPS（1.35×）**；Jaeger 后端配置（后端导出路径不经 Rakaia 加速）仍从 **92 → 131 KQPS（1.42×）**。

## 隐含假设与批判性分析

1. **「在 softirq 里做调度」的隐含前提是调度足够便宜且不与 socket 锁冲突**。接收侧如此，发送侧却必须用委派规避 `sk_lock`，而委派意味着**同一时刻只有一个线程能真正推进某条连接**，其余线程把消息丢进 `virt_queue` 就返回。当连接很少（如 20）而线程很多时，发送会成为新的串行点，而论文未给出「每连接发送方数量 vs 吞吐」的敏感性分析。
2. **TCP 的传输层缺陷被完整继承**（§6 作者自述）：丢包/乱序会阻塞整条连接的进展，发送端驱动拥塞控制在 incast 下远逊于 Homa/SIRD 这类接收端驱动协议。因此 Rakaia 消除的是**应用层消息多路复用造成的 HOL**，不是**传输层 HOL**；在微突发丢包场景，其尾部优势可能被 TCP 重传吞掉——这与标题给人的印象存在落差。
3. **kTLS 路径有已知性能缺陷，且实验覆盖不完整**：解密被迫在 workqueue 而非 softirq 执行，直接压低 TLS 场景吞吐（20 µs 下 320–340 vs 380 KQPS）。更关键的是 **gRPC-Rakaia 的 TLS 评测缺失**（Go 标准库尚不支持 kTLS），即「gRPC + Rakaia + TLS」这一最贴近生产的组合尚无数据；同时 KCM 在现内核上不能直接配合 kTLS 而被排除，使 TLS 一节的对比集比非 TLS 一节弱。
4. **可部署性依赖「不修改客户端」，但服务端仍需改造**：客户端可以是未改动的 TCP 客户端（相对 NetChannel、QUIC 的核心优势），但服务端需加载内核模块、修改 gRPC 运行时，并要求长度自描述的消息协议。
5. **与 SmartNIC 全卸载 TCP 不兼容**（§6）：Rakaia 依赖内核 TCP 流水线提取与排队消息，完全卸载 TCP 的 SmartNIC 会绕过它，在 DPU 普及趋势下属结构性约束。
6. **评测规模偏小、硬件偏旧**：单机 10 核（20 超线程）E5-2640v4，连接数上限 5,000；扩展性主要靠 20 核仿真与 KCM 的 $T\times C$ 分析论证，缺少 NUMA、跨机架 RTT 与更大规模的实测，§1 所称「内核 TCP 轻松处理百万连接」量级下 Rakaia 的行为未被验证。

## 关联脉络

- **两条主流解法**：(a) 改造传输——Homa、SIRD、dcPIM 用接收端驱动 + 消息级调度，QUIC 用连接内多流，代价是改造客户端/基础设施；(b) 内核旁路用户态栈——IX/Arrakis/mTCP/MICA 靠 RSS 静态绑流（非工作守恒），ZygOS/Shenango/Caladan 加工作窃取但仍停留在**连接共享（CS）模型**，保留连接内 HOL。Rakaia 的定位是**在未修改的 Linux TCP 栈之上拿到 MS 模型**。
- **内核内消息抽象的谱系**：KCM 是直接前作与主要对手；MegaPipe 做 per-core 通道与批量系统调用但仍面向连接；NetChannel 把 virtual socket 与 channel 解耦但需双端支持；Minion 用乱序交付缓解传输层 HOL 却把连接语义暴露给应用；Syrup 允许 eBPF 自定义调度但仅限 UDP。
- **调度器构造手法**：P2C + per-core 队列 + 工作窃取 + 直接递送是 [[Linux]] 生态与微秒级调度文献（Shinjuku、Perséphone、Tiny Quanta）的通用配方；Rakaia 的新意在于把它搬进**内核接收软中断**，并以「消息」而非「请求/连接」为调度单元。
- **协议与安全**：gRPC（HTTP/2 多路复用已消除协议层 HOL，但用户态重建语义代价高）、kTLS（把解密下沉内核，是 Rakaia 看到明文的必要条件）；相关概念可参 [[Network-Telemetry]]（OpenTelemetry 用例）与 [[RDMA]]（另一条绕过内核 I/O 的 RPC 数据平面）。
