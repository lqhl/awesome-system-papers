---
type: paper
title: μUSB：用「录制—提升—重放」为 Arm TrustZone 复用复杂 USB 驱动
full_title: "μUSB: Practical and Safe USB Driver Reuse for Arm TrustZone"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-zhang-xuankai.pdf]]"
source_md: "[[osdi26-zhang-xuankai.md]]"
tags: [trustzone, tee, usb, driver-reuse, record-replay, taint-analysis]
updated: 2026-11-30
---

# μUSB：用「录制—提升—重放」为 Arm TrustZone 复用复杂 USB 驱动

> **原题**：μUSB: Practical and Safe USB Driver Reuse for Arm TrustZone

## 核心问题与洞察

Arm TrustZone 的 secure I/O 让 TEE 能绕过 normal world OS 直接与设备交互，但**恰恰缺少 USB 支持**——USB 是外设种类最丰富的一类（25 个 device class），也是生物识别、可信感知、可信 UI 这几类 TEE 应用最需要的数据源（§2.2）。作者的量化调查（图 2）说明了原因：OP-TEE 近十年驱动相关 commit 占比已达 **35%**，但其中 **73%** 集中在 CRYPTO/UART/GPIO 这类简单字符设备，现有 in-TEE 驱动规模均 **小于 77K SLoC**；而单个 Linux USB audio 驱动就有 **245K SLoC**（整个 OP-TEE-OS 才 300K SLoC），其依赖跨越 **600 多个头文件**、10 余个内核子系统，额外 **560K SLoC**。OPTEE 的 USB feature request 自 2017 年挂到现在仍未排期。

三条既有路线都不合用（§2.2）：
- **整体移植**：把 245K SLoC 驱动加 560K SLoC 内核依赖搬进 TCB，同时把内核 CVE 一并带入 TEE（表 6 列出 10 余个 USB/xHCI CVE 均可被此法继承）。
- **分区执行**（LDR 等）：仍需把部分 normal-world 代码纳入 TCB，暴露于 Iago attack；且切分边界跨越数千个内核函数，等于重写驱动。
- **Record-and-Replay**：driverlet 走符号执行路线，但 USB 交互由**高频指针式 DMA**主导（单个 I/O job 可超过 100K 次 isochronous transfer，间隔 1 ms 级），S2E 之类的符号/并发执行引擎跟不上时序，设备直接超时报废；因此 driverlet 只支持容忍延迟的 bulk transfer，还要在 §7.2.2 明确禁用 Start-of-Frame 来绕过 EHCI 时序。

**核心洞察**（§2.3）：USB 的 FSM 由协议规定为确定性、且基本与数据无关。给定 I/O 功能与固定输入，设备的内部状态迁移路径是「踩熟的老路（beaten path）」，反之驱动设备走同一路径即可复现同一功能。加上 xHCI 的寄存器与 TRB 数据结构是体系结构无关的，因此**不需要复用驱动代码，只需复用驱动/设备的低层交互事件**：`record → lift → replay`。作者把正确性论证类比为 duck typing（§3.3）：只要重放时观测到的交互轨迹与录制一致，就可断言设备完成了同样的状态迁移与 I/O 功能，其保证强度等同于原内核驱动的断言。

## 核心设计

三段式流水线（图 1、图 3），总计约 **4K SLoC**：

### 1. 变异录制器（§4.1，2K 行 C，QEMU + KVM，Linux v6.8）
录制什么：① **I/O 轨迹**——xHCI 寄存器访问、DMA 读写、中断；② **内核输入**——`dma_alloc_coherent`、时间戳、随机数等少量内核 API 的参数与返回值（表 1 全部列出）。此外还记录 **call trace**，因为后续静态分析离开它就不可行。

怎么录：在轻量 VM 内以 **stage-2 page fault**（利用 KVM 的 `PT_ACCESS_MASK` 触发 EPT fault）在最低层拦截，用 tinyconfig 编译 guest kernel 只启用必要 USB 驱动，只监控中断、xHCI 内存区与 USB DMA 池。作者最初的方案是 stage-1 page fault，但单次代价 **0.14 ms**，超过 isochronous 传输间隔并打断 USB 传输；stage-2 只需 **0.03 ms/事件**（中断 **0.009 ms**），整体只让驱动慢 **2.3%**。

变异策略（表 2，§4.1.2）：用户用 `record(f, [arg...], [var...])` 指定哪些参数在运行时可动态变化；录制器对这些参数施加语义感知的变异（如 sector/block 数、缓冲区对齐偏移），并在每次重跑前**重启 VM 借助 KASLR 换址**，以暴露那些「跨运行看似相同、实则被回收复用」的 DMA 地址。停止条件：多数变异轨迹与参考轨迹**同构**（事件长度、顺序、类型一致），N 至少 10；或 10 分钟超时后提示开发者减少可变参数个数。

### 2. 分析提升器（§4.2，基于 SUTURE，500 行 C++ + 1K 行 Python）
- **符号化差分分析**（§4.2.1）：三条符号化规则——索引符号（base 地址、内核输入、设备读值均按索引赋符号）、地址匹配（具体地址按最近 base 做相对寻址）、参数匹配（写值为地址时也做相对 symbolize）。随后跨轨迹差分：`val[i]` 在所有变异轨迹中符号/数值等价则判定为 invariant，否则为 variant。这解决了「`SCSI read(10)` 的 `0x28` 命令码与 block count 看起来毫无区别」的难题，并能**隐式重建 TRB 的 scatter/gather 拓扑**（图 4）。
- **限定污点追踪（qualified taint tracking）**（§4.2.2）：这是本文的静态分析贡献。把可变参数、内核输入、设备读值设为 source，消费它们的驱动代码为 sink；以 call trace 作为 **path qualifier**，在分支处只走 trace 指示的路径，并收集该分支上依赖污点值的路径条件作为约束；跨 user/kernel 边界的 `copy_from_user` 做字段级传播；对 URB 链表这类递归数据结构的别名分析，用草稿模板中的符号化地址作 oracle（trace-guided alias analysis）。若某个 variant 无法回溯到任何 source，则把它当作新 source 做反向污点追踪，并把新发现的内核输入补进表 1 后触发重录。
- **循环回卷**：peephole 大小 30，把 400K+ 事件的 isochronous 轨迹压成固定迭代次数的循环。

### 3. 重放器（§4.3，500 行 C，OP-TEE v4.4）
模板与重放器静态链接进 TEE OS，成为「μUSB driver」。维护 CPU 与中断两个上下文，各持一个「PC」指向下一条事件。写操作重新执行累积的污点运算并校验目标地址是合法 DMA/MMIO 且不可执行；读操作匹配 invariant、忽略 variant。**不做节流/人为延时**，因为 USB 协议容忍更快的响应，不容忍迟到。失败处理分两类：API 调用非法（选错模板、参数违反路径约束）直接返回错误码；读到与 invariant 不符的值或出现未记录的 IRQ 则说明 FSM 偏离老路（拔线、固件崩溃），此时 halt → reset 设备 → 重试一次 → 仍失败则返回错误并释放 DMA，**不执行任何设备特定的恢复逻辑**——因为原驱动在此情形下同样不会继续，失败本身就是原驱动的决策（§3.3）。

## 关键证据

平台：Raspberry Pi 5（BCM2712，两个 xHCI 控制器，其中一个划归 TrustZone，预留 8 MB TEE RAM 做 DMA）+ QEMU/KVM 录制机（表 3）。覆盖 4 个 class、**6 个设备、5 家厂商**（Mass Storage、1080P@5FPS 与 480P@30FPS 两款摄像头、Audio、键盘、鼠标），生成 **8 个模板**，事件数从 **1K 到 400K+**（表 4）。

- **功能与性能（§6.3.2，图 6–8）**：存储读/写平均 **16.26 / 11.01 MiB/s**，对标 native 的 **17.42 / 6.68 MiB/s**（写比 native 还快）；小随机块写这类 CPU-bound 场景比 native 快 **5×**。摄像头单帧延迟 **2964 ms**（1080P）与 **87 ms**（480P），分别比 native 快 **3% / 20%**，LongBurst 下 480P 快 **26%**。音频 10 秒录音与 native 波形几乎重合，MFCC 余弦相似度全部 **> 0.99**，无丢包。HID 平均比 native 快 **4.5×**、比 baremetal Circle 快 **1.3×**（模板只有 8–12 条无分支事件）。
- **模板体积（表 7）**：μUSB driver 可执行体 **15–400 KB**，比 native 内核模块小 **1–2 个数量级**。
- **生成开销（§6.3.3，图 9，表 8）**：平均 **56.9 s** 生成一个模板，最长 **135.1 s**（10 秒采集）。其中 Audio/Video 有 **84.9% / 70.6%** 的时间花在录制，Storage/HID 则是 **44.6% / 54.3%** 花在提升。符号化差分分析对 400K+ 事件的 Video 只需 **3.29 s**；限定污点追踪平均 **11.6 s**（Audio 最慢 18.14 s）。**关闭 call trace 限定后静态分析 12 小时未完成、中间状态占用 64 GB 磁盘**——这是限定污点追踪必要性的最有力证据。
- **端到端（§6.3.4，图 10）**：纯 TEE 内的可信监控应用（摄像头采集 + 落盘到 USB 存储）持续跑一天以上，1080P **1.92 FPS** / 480P **11.6 FPS**，native 为 **1.94 / 10.7 FPS**。
- **工程成本（§6.1）**：从零写驱动每类需数月；移植需 ≥ **5K SLoC** 且数月；μUSB 学习 xHCI 内存布局花几天、搭框架两周（一次性），之后每个 I/O 功能一分钟内出模板。对比 driverlet 支持 USB storage 需 1–3 天。

## 隐含假设与批判性分析

1. **「gold driver」假设是全部正确性论证的支点**：§3.1 明确假设被录制的 Linux 驱动是 gold——它实现了足够的交互以判定设备状态迁移是否完成。作者在 §6.2.2 承认存在一个 corner case：重放完全匹配录制（无错误码、所有交互一致）但数据被静默丢弃；这种情况恰恰说明被录制的原驱动本身不充分。这意味着 μUSB 的安全性/正确性**上限等于原始驱动质量**，而原驱动的 bug 会以「录制下来的约束」形式被继承（§6.2.1 承认 integer overflow 一类 taint-style 漏洞可能被编码进输入约束）。
2. **只覆盖「老路」意味着功能面被刻意收窄**：模板只包含被录制的 I/O 功能，不含动态接口发现、热插拔、电源管理等。这既是安全优势（BadUSB 无法通过动态枚举伪装成 HID），也是功能局限：**任何未被录制的 I/O 功能、任何设备固件版本差异导致的路径分叉都直接拒绝服务**。作者的辩护是「失败即安全」，但对面实时音视频场景，一次 reset 就意味着数据丢失。
3. **确定性假设在真实设备上偏脆弱**：整个方案建立在「USB FSM 确定性、数据无关」之上。多摄像头同时接入、带宽调度抖动、设备内部缓冲策略、省电状态迁移都可能引入录制时未出现的交互差异。评测只用了 6 个设备，且明确把 USB hub 与 networking 排除在外（§3.1），而真实手机 SoC 上 USB 往往经 hub 扩展。
4. **变异录制是否「足够」无法判定**：差分分析只能发现可变输入下**实际发生变化**的 variant；停止条件是同构收敛，而非覆盖判据。作者自己也说这是「不 sound 但够用」（§4.2.1）。若某个地址只在特定负载下才被回收复用，录制期未触发就会把它误判为 invariant，重放时直接匹配失败。
5. **TEE 侧资源与并发被弱化**：预留 8 MB TEE RAM 做 DMA 池，端到端演示采用「设备独占端口、粗粒度共享 host controller」的极简拓扑（图 10）。多个 in-TEE TA 共享同一控制器、或需要同时跑采集+播放+存储的复合负载时，模板之间没有仲裁机制——论文刻意禁止 in-TEE app 之间的细粒度共享来换取安全性（§6.2.1）。
6. **形式化保证仍是 future work**：附录只给出与录制驱动 trace equivalence 的 sketch proof，§6.2.2 明确把完整形式化验证留作后续。当前正确性证据主要是「与 call trace/驱动/spec 交叉核对 + 1K 次读写请求 + 24 小时压力测试 + 两周稳定性」这类工程性验证。

## 关联脉络

- **前身与直接对手**：driverlet（EuroSys'22，最小可用 TEE 驱动，符号执行路线，仅支持 USB bulk）、GPURplay（50 KB GPU stack 进 TrustZone，record-and-replay 的先例）、LDR（NDSS'24，Linux 驱动运行时分区的路线，正是本文批评的 partitioning）、RevNIC（二进制驱动逆向重写）。
- **TEE 与 I/O 隔离**：[[Confidential-Computing]] 语境下的 secure I/O 讨论；OPTEE-OS 是重放器的宿主；[[QEMU]]/KVM 是录制器宿主。相关工作还对比了 RT-TEE、Secloak、ProvCam、StreamBox-TZ 等 TEE 侧 I/O 方案——它们或依赖 normal OS、或只支持简单传感器。
- **静态分析与去膨胀**：SUTURE（本文 lifter 的基础，高阶 taint-style 漏洞发现）、Dr. Checker（taint 规则来源）、[[Static-Program-Analysis]] 中关于路径敏感与递归数据结构别名分析的经典难点；debloating 工作（Hacksaw、IRQDebloat）保留原代码仍留大 TCB，而 μUSB 选择完全丢弃驱动代码。
- **同批次相关**：[[Lamprou-Semisolates-OSDI26]] 同样处理「不透明组件」的副作用控制，但走的是 OS 抽象（semisolate + try）而非录制重放；[[Janus-OSDI26]] 处理安全容器中的跨世界协作；[[jwmalloc-OSDI26]] 则以形式化验证（bounded model checking + 弱内存模型）替代录制式证据，两者构成「验证 vs 录制」的对照。
