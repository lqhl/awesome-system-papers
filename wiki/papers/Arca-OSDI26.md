---
type: paper
title: Arca：以 continuation 捕获为核心系统调用的面向过程操作系统
full_title: "Continuation-Centric Computing with Arca"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-srivatsan.pdf]]"
source_md: "[[osdi26-srivatsan.md]]"
tags: [serverless, continuation, cps-transform, operating-system-design, snapshot, wasi]
updated: 2026-11-30
---

# Arca：以 continuation 捕获为核心系统调用的面向过程操作系统

> **原题**：Continuation-Centric Computing with Arca

## 核心问题与洞察

Serverless 平台被两股相反的压力拉扯（§2）：**兼容性**要求尽可能跑未经修改的 Linux 程序（AWS Lambda 走容器/MicroVM），**调度粒度**要求把执行切到毫秒甚至微秒级（Cloudflare Workers 走 WebAssembly 软隔离，代表研究系统如 Dandelion、Fix、σOS、Quicksand、Nu 则各自发明 DSL/eDSL/库 API）。这两者目前不可兼得：全兼容就要背整个 Linux 用户态，粒度就差；要粒度就得让开发者重写程序。

作者指出真正缺的东西很具体（§1）：一个普通 Rust/C++ 程序要做 1,000 路并行 map-reduce 然后再回到单线程继续算，在「1 路 → 1,000 路 → 1 路」这两个转换点上，**语言没有工具能把「程序剩余部分的状态」捕获成一个可以被当成新 serverless 函数调用的东西**。过去只能手工做 CPS 变换、把中间状态显式拎出来。

**核心洞察**：把 CPS 变换从「开发者的手工劳动」提升为**内核服务**。如果每次 I/O 都捕获一次 continuation，一个单体程序就自动退化成一串「纯 funclet + I/O 边界」的组合（图 1）。这正是既有 serverless 研究追求的 I/O–compute separation，但不需要 DSL、不需要改控制流、不需要开发者理解 continuation。

而「自动做这件事」的前提是捕获必须足够便宜。既有 OS 级手段（CRIU、Firecracker 快照）实测要**几百毫秒**（表 1），因为 Unix 进程累积了大量**隐式环境状态**——打开的文件描述符、socket 缓冲、共享内存映射——既难捕获也难序列化、更难在别处恢复。Arca 的答案是把操作系统从 Lauer–Needham 意义上的**消息导向（message-oriented）**结构改成**过程导向（procedure-oriented）**结构（§4）：进程不再通过管道/文件通信，而是**被调用**（传参）和**返回**（返回值）；外部副作用不再是 `read`/`write`，而是返回一个 **effect**——「想要的 I/O 描述 + 一个回调函数（通常就是自己的 continuation）」。

于是三个性质同时成立：进程状态只剩内存与寄存器（可快照、可序列化、可迁移）；每个 funclet 是纯函数；effect handler 可以是用户态进程，从而把 POSIX/WASI 翻译成云厂商的原生 API。

## 核心设计

### 1. 过程导向的进程与值（§4.1）
`struct Process { page_table, register_file, descriptors: Vec<Value> }` 对应 Linux 的 `task_struct`，但**没有 fd 表**，而是一张**值描述符表**。`enum Value` 只有六种：`Null`、`Word(u64)`、`Blob`、`Tuple`、`Page`、`Table`、`Funclet`。`Definition` 可以是 `Procedural(Process)`（机器码定义的普通函数），也可以是 `Symbolic`（调用时 trap 到最近的 effect handler）。系统调用三类（表 3）：操作 value、操作当前 funclet、以及**捕获 continuation**。后者就是 `call_cc`，整个设计里唯一真正新增的原语，也是它让「CPS 变换由 libc 免费提供」成为可能。

- **非阻塞迁移**（§5.2）：Values 概念上**不可变**——不能改元组，只能造一个改了的新元组。逐字实现会导致不可接受的拷贝量，于是借用 Koka 的 **functional but in-place**：系统调用默认线性、会消耗参数（除非显式复制），值唯一时做真正的原地修改，不唯一时退化为拷贝改写。对 `call_cc` 做了同样的优化并称之为性能关键：**绝大多数捕获 continuation 的场景都是把它当回调立刻用**，所以做成单系统调用就能避免复制，代价与内存足迹**无关**。

### 3. Effect handler 与 API adapter（§3.2，图 2）
分层很清晰：WASI 程序的 I/O 调 `musl` → `musl` 转成 POSIX 并作为 effect 交给父函数 → 第二个用户态进程（API adapter）把 POSIX 翻译成厂商特定 effect → 内核 root effect handler 用 **VirtIO** 派发到外部。关键是**adapter 每个云厂商只需写一次**，同一个 adapter 可跑任意 WASI 程序。内核不实现 I/O 语义，只做派发——这既是可移植性来源，也是安全模型里「provider 自己决定允许哪些 effect」的来源。

### 4. 兼容性路径（§3.1，§6.5）
两条路。第一条是直接 POSIX：基于 musl 实现一部分 POSIX（文件 I/O 的 `open`/`close`/`read`/`write`、网络的 `socket`/`connect`/`accept`），所有 continuation 逻辑都封在 libc 里，开发者写的还是普通 C（Listing 1 那个数文件字节数的程序在 Arca 上被拆成 **8 个 funclet**）。第二条是 WebAssembly：用 **wasm2c** 把任意 Wasm/WASI 二进制转成 POSIX C，再链上自定义 WASI 实现——过程完全机械化。最后用 FFmpeg 做复杂度检验。

### 5. 安全模型（§4.3）
- 拒绝高精度计时器（x86_64 TSC）；因为进程**没有共享内存线程**可用于模拟计时器、且不能绕过 runtime 做 I/O，所以**计时侧信道被结构性堵死**。
- 进程间不共享状态；开启 SMAP/SMEP；内核用 Rust 写，靠类型系统与内存安全模型兜底。
- 程序**无法直接产生副作用**，effect 白名单由 provider 决定。作者指出这个负担是实质性的：给出任意网络访问就等于给攻击者一条通向互联网高精度计时器的路。

**非目标**（§4.4）：无法表达共享内存并行线程（与 Wasm 同限制）；不适合长驻、资源需求稳定、状态持久的数据库/守护进程。

## 关键证据

- **continuation 微基准（图 3）**：不复制时 Arca **恒定 2.55 µs**，与目标程序内存大小无关；需复制时随大小线性增长，但仍比 Linux CRIU 与 Firecracker 快一个数量级，且基线足迹小得多（Arca 地址空间可小到 **12 KiB**，Linux 进程默认 **2.75 MiB**，Firecracker 启动 Linux 需 **64 MiB 内存 + 512 KiB 磁盘**）。摘要口径是**快五个数量级**。测试机 2×AMD EPYC 7702、160 GiB。
- **沙箱创建/销毁（图 4，128 核机器，128 路进程测表 1）**：理论极限 SHAREDOBJECT 约 **100 ns**；单线程 WASMTIME **1.5 µs**、ARCA **5 µs**；**4 路并行起 ARCA 就超过 WASMTIME**；**256 路时 ARCA 30 µs（退化约 6×），WASMTIME 200 µs（退化 133×）**。DKVM（Dandelion 的 KVM 后端，用 VM 状态重置而非重建）单线程落后 Arca 约一个数量级、且随并行**反向扩展**；PROC 约 **6 ms**，FCKVM 约 **30 ms**。
- **真实计算负载（图 5，128×128 32-bit 整数矩阵乘，开环、32 路并行、Ryzen 9 7950X）**：无隔离理论上限 **18,000 req/s**；ARCA **17,000**、WASMTIME **15,000**、DKVM **10,000**、PROC **1,000**；FCKVM 只有 **200 req/s @ p95 42 ms**，差到被排除出图。稳定性判据是「60 秒内 p95 延迟劣化超过中位数 10% 即判不稳定」，这个判据本身比单点延迟更有说服力。
- **局部性收益（图 6，SeBS 图像缩略图 + AWS c6a.metal）**：镜像数据在另一节点时，传统做法 98% 时间在传数据、只有 1% 在缩放，吞吐 **9.42 req/s**；continuation-centric 把**续延**（远小于图像）压缩后发到数据所在机器再恢复，只有 **9%** 时间做传输、**61%** 在做缩放，吞吐 **557.3 req/s**——即摘要里的 **50–60×**。半局部场景 CCC **889.62** vs 传统 **18.21 req/s**。
- **I/O 开销（表 4，静态文件 "hello, world"，ApacheBench 65,536 请求 × 32 并发）**：pooled 模式与 Apache 2.4.66 延迟相当（Arca 方差略大，作者归因于 KVM 进出的开销）；individual 模式（每请求一个函数）**比 Apache + CGI 快 4×**，原因是 Arca 进程启动开销远低于 Linux 进程。
- **兼容性（§6.5）**：用第三方编译的 FFmpeg 5.1 WASI 二进制（clang 14.0.4 / WASI SDK）→ wasm2c → 自写 WASI shim → 链 Arca musl，成功转码多种音频文件。**WASI shim 到能支撑 FFmpeg 花了 1 位开发者约两周兼职时间**，且可复用，作者预期此后 WASI→Arca 完全自动化。
- **调试/性能分析（§3.5）**：父函数可通过改子函数 CPU flags 实现单步、通过改子函数页面插断点、通过带超时执行 + 观察超时后状态做基本 profiling。但**跨 logical function 的调用栈在 Arca 内核里根本不存在**，组合调试只能靠 funclet 是纯函数这一点做抽象。

## 隐含假设与批判性分析

1. **「continuation 不被复制」是全部性能优势的前提，而它恰恰是分布式的对立面**：2.55 µs 的常数时间来自 `call_cc` 的 functional-but-in-place 优化（§5.2），即把续延当回调**原地**用。可一旦要跨机器迁移——也就是论文最亮眼的 50–60× 局部性收益所依赖的场景——就必须复制，此时性能随内存线性增长（图 3）。作者诚实地把结论写成「只要续延generally在不复制的情况下捕获与恢复，Arca 就是可行的」，但这句话把最有价值的用法排除在最优路径之外。
2. **共享内存线程的禁令是根本性的，不是工程性的**：§4.4 与 §8 都强调这一点。后果是：任何依赖线程池并行的程序（现代 C++/Rust 服务的默认形态）在 Arca 上**只剩单线程性能**。作者的替代建议是「改用 provider 的并行原语」，这正是它想消灭的那种「重写程序」负担，只是换了个位置。论文也承认 monitor 的实验「早期结果不错但设计未成型」。
3. **网络 I/O 的两难被承认但没有解**：socket 状态无法干净地装进 continuation，所以支持 socket 就丢掉续延收益、不支持就丢兼容性（§3.3）。论文的立场是「二者取一，由用例决定」，这实际上意味着 Arca 在**最典型的 serverless 负载**（HTTP 服务、调用外部 API）上要么退化成普通进程，要么收益打折。Table 2 里那批 `✍`（需 provider 显式支持）的调用就是这条裂缝的清单。
4. **安全模型依赖「无共享内存 + 无直接 I/O」两条强假设**：§4.3 说计时侧信道被结构性堵死，前提是程序既没有共享内存线程也没有任何绕过 runtime 的 I/O 路径。可 §4.3 同时承认「provider 若给出任意网络访问，恶意函数可以经互联网访问高精度计时器」——也就是说安全性最终是**provider 配置的属性**，不是系统的属性。另外 Rust 内核、「不共享进程间状态」这类论证是定性的，论文没有对应形式的验证或攻击面度量。
5. **兼容性是定性论证，样本只有一个**：FFmpeg 是作者自己选的「合理复杂度」样本，且明确指出它 **compute-heavy 所以性能上不是困难案例**。一个两周的 WASI shim 能撑起 FFmpeg，不足以说明能撑起 Python 运行时、数据库客户端或任何依赖 fork/信号/多线程的软件。§1 自己列出的限制（只支持最常见 POSIX 调用、无 mmap/shm_open/clone）比摘要里的「comparable to Cloudflare Workers」更接近实情。
6. **评测的虚拟化层会掩盖/放大某些效应**：Arca 全部跑在 KVM 里（分别分配 4 / 16 / 32 GiB），对比系统跑在裸 Linux 上。作者在 web server 一节把 Arca 更大的方差归因于 KVM 进出，这是诚实的，但也意味着「与 Wasmtime 相当」这一结论是在 Arca 已付了虚拟化税的前提下取得的。Table 1 的 128 路并发只测了 create/destroy，没覆盖「高并发下续延迁移」这一真正困难的组合。
7. **调度器缺失**：Arca 只是内核与运行时原型，没有 placement、准入控制、计费、监控（§9 明确列为未来工作）。所以「continuation-centric computing 更快」目前只在**单机闭环**与**两节点手工编排**两种设置下被验证过，端到端的 serverless 系统级收益仍是推断。

## 关联脉络

- **直接前作与同类**：Fix（同组前作，显式把网络 I/O 外置）、Dandelion（DSL + KVM 后端 + I/O–compute 分离）、σOS（统一 serverless 与微服务）、Quicksand（资源可替代性）、Nu（logical process / proclet 二分）、CIEL（在语言层用 continuation 支持数据相关控制流——本文的贡献是把 continuation 提升为 **OS 概念**）。
- **被挑战的基线**：[[Firecracker]]（MicroVM 冷启动与快照，本文表 1 的对手之一）、[[Snapshot-Restore]] 与 CRIU（进程快照，数百毫秒）、Groundhog（VM 状态重置避免重建）、Wasmtime / FAASM（软件隔离路线）、SOCK（serverless 优化容器）、[[Serverless-Computing]]、[[QEMU]]（Arca 的宿主层是 KVM）。实验负载取自 [[SeBS]]。
- **OS 结构理论**：Lauer & Needham 的消息导向/过程导向对偶（§4 的整个立论基础）、Exokernel 与 Denali（把硬件抽象直接暴露给 libOS）、Spice（改善快照恢复）、Shreds / Orbits（细粒度隔离单元，作者称 Arca 进程是它们的「过程导向对偶」）。
- **语言与运行时**：Koka 的 Perceus / functional-but-in-place（`call_cc` 零拷贝的来源）、Wasm/k（Wasm 的定界续延）、Asyncify（Wasm 的 pause/resume 变通，作者指出它干扰优化）、Reynolds/Appel 关于 CPS 与函数式等价的经典论述。
- **同批次相关**：[[Holmes-ProcessSnapshot-OSDI26]] 正是参考文献里那篇（Holmes 等，OSDI'26）「重新思考进程快照」的工作，与本篇构成直接对话：一个改进**现有进程快照**，一个主张**换掉进程模型让快照变便宜**；[[Lamprou-Semisolates-OSDI26]] 与 [[hS-OSDI26]] 在做「效果的捕获与延迟应用」，与 effect handler 是同一种思路在 shell 层的变体；[[Chai-Serverless-Batch-OSDI26]] 从共置角度讨论 serverless 范式，可与本文的粒度论点对照。
