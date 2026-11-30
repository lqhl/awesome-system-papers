---
type: paper
title: SymRDMA：面向商用 RDMA 硬件的原位远程虚拟内存共享
full_title: "SymRDMA: Enabling In-Situ Remote Virtual Memory Sharing"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857051.pdf]]"
source_md: "[[3828523.3857051.md]]"
tags: [rdma, virtual-memory, iommu, on-demand-paging, optimistic-concurrency]
updated: 2026-11-29
---

# SymRDMA：面向商用 RDMA 硬件的原位远程虚拟内存共享

> **原题**：SymRDMA: Enabling In-Situ Remote Virtual Memory Sharing

## 核心问题与洞察

以内存计算（如 Apache Spark）、分级企业存储与指针密集型图遍历为代表的数据密集型分布式应用，亟需**原位远程虚拟内存共享（In-Situ Remote Virtual Memory Sharing）**：远程对等端直接读写本地应用管理的、通常未固定（unpinned）且动态变化的原生虚拟地址空间（如 Spark 的 live JVM heap 或标准 C++ 容器），从而彻底消除序列化与中间缓冲拷贝开销（§1、§2.1）。

然而，现有商用 RDMA NIC 依赖片上静态虚拟-物理地址转换表（Memory Translation Table, MTT），强迫系统在三难困境中做出妥协（§2.2–2.3）：
1. **数据拷贝或动态注册（Option A）**：将数据拷贝至小型预固定通信缓冲（如 Spark UCX transport）或按操作动态注册/注销 MR。前者消耗 40%–60% 本地 CPU 周期；微基准测试表明（§2.2.1，图 1），拷贝与动态注册相对静态固定分别引入 39%–97% 的延迟开销。
2. **全局内存固定（Option B）**：提前固定全部潜在访问内存，导致峰值物理内存占用膨胀 3–7 倍（§5.1.1），剥夺 OS 换页与内存紧缩（compaction）弹性，且与移动式垃圾回收器（如 Java G1GC）架构不兼容。
3. **硬件按需分页（ODP）**：虽然支持非固定内存，但硬件 ODP 将每次缺页视为同步异常，阻塞关联的 Queue Pair（QP）并触发中断与传输层保守重传超时（§2.3，图 2）。一次约 5 µs 的 OS minor fault 会被硬件同步放至约 250 µs，远程缺页超时更长达 2 ms（ConnectX-5）至 16 ms 以上（ConnectX-6），放大开销超 3000 倍；在 ConnectX-7 上一次 32 KB 远程 ODP Read 甚至卡顿 8.6 s（对比无 ODP 仅 5.95 µs）。在主机 CPU 同步进行内存分配、GC 或换页的**对称环境**中，高频 **Host-Remote Race** 引发严重队头阻塞与吞吐崩溃。

**核心洞察**：与远端仅作为被动内存池的内存解耦（memory disaggregation）不同，原位共享要求在主机 OS 与远端 RDMA 并发争夺内存管理权的环境下保持高性能。SymRDMA 提出**乐观并发执行模型**：将缺页从“致命硬件异常”重定义为“可恢复的常规软件事件”。通过把动态地址翻译下放至系统 IOMMU/SMMU 并拦截缺页 DMA 重定向到特殊页面，常驻热数据路径保持纯单边线速，偶发缺页与竞态则由轻量级检测与服务端反向修复兜底；对于已静态固定的区域则完全旁路检查，零开销回退至原生 RDMA。

## 核心设计

SymRDMA 由用户态拦截库 `libnprdma`（约 5,500 LoC，支持 `LD_PRELOAD` 零修改接入）与 Mellanox OFED 5.8 内核驱动补丁（约 2,800 LoC）构成（§4，图 7），围绕“重定向 → 检测 → 修复”流水线展开（图 3）：

1. **两层地址转换与三 MR 逻辑拆分（§3.1、§4.2，图 4）**：
   - **旁路 MTT、复用 IOMMU**：NIC 侧 MTT 采用设备端 2 GB 大页配置为恒等映射（identity mapping），128 GB MR 仅占数十条表项，片上 MTT 缓存几乎零未命中；真正的动态 VA→PA 转换交由系统 IOMMU/SMMU。SymRDMA 有意不开启 SVA/PASID 共享 CPU 页表，而是维护独立 IOMMU 页表以支持缺页重定向。
   - **单句柄三 MR 映射**：应用调用 `ibv_reg_mr` 时，SymRDMA 内部创建 **Read MR**（供本地 NIC 读取应用内存）、**Write MR**（供本地 NIC 写入应用内存）与 **Version MR**（固定内存，每页 4 B 版本号），但仅向应用返回单个常规 MR 句柄与 key，并在 QP 首次传输时经控制命令透明同步辅助 `rkey`（仅首包多 1 RTT，后续新 MR 随 QP 捎带，§4.1）。

2. **面向小消息（<4 KB）的哨兵页与黑洞页缺页抑制（§3.1.1，图 4b、图 5a–b）**：
   - **Sentinel Page（哨兵页）**：Read MR 将非驻留页映射至填充特定魔数（如 `0xdeadbeef`）的全局共享哨兵页。发起端乐观读取后在 CPU 检查返回数据，若命中魔数（含极低概率真值碰撞假阳性）则转入修复路径。
   - **Black-Hole Page（黑洞页）**：DMA 写若直接写入哨兵页会破坏魔数，因此 Write MR 将非驻留页映射至只写不读的黑洞页。小消息乐观写在同一 QP 上背靠背追加一个辅助 Read 读回目标数据，若读回值等于写入值且非魔数即确认成功；针对连续 unsignaled Write，SymRDMA 将辅助 Read 推迟到后续首个 signaled WR 统一执行，避免 PCIe 写后读冲刷导致的 1.5 µs 延迟及 90% 小包吞吐暴跌。
   - **PCIe TLP 粒度校验与本地预检**：利用 MMU notifier 刷新 IOMMU 时会排空在途 PCIe TLP（ConnectX-5/6 上最大 256 B，原子传输），保证每个 256 B 块要么全来自真实页要么全来自哨兵页，因此按每 256 B 块校验对齐 4 字节即可保证完备性（§3.1.1）。发起端在发包前以约 10 ns/页检查本地缓冲是否匹配魔数，可直接拦截本地缺页免去 1 RTT 浪费。

3. **面向大消息（≥4 KB）的 Remote Seqlock 竞态检测（§3.1.2，图 4c、图 5c）**：
   - 为避免小消息写回读机制使大消息带宽翻倍，≥4 KB 传输改用固定的 Version MR：初始值 1（驻留）或 0（非驻留），每次换出/换入递增（奇数为驻留）。
   - 发起端先读远端版本、再执行数据 Read/Write、最后再读远端版本（本地页版本仅需无网络开销的本地内存比较）；仅当两次远程版本号一致且为奇数时判定成功，每页仅增加 8 B 读（约 0.2% 带宽开销）。

4. **MMU Notifier 同步换出与惰性换入（§4.2）**：
   - 内核驱动注册 Linux MMU notifiers，在 OS 回收页面前同步将 Read/Write IOMMU 页表改指哨兵/黑洞页、递增 Version MR 并刷新 IOTLB（为 OS swap-out 增加约 8 µs 开销：约 1.7 µs 页表更新与约 6.4 µs IOTLB 失效；表 2 中 swap-out 总耗时从 75 µs 增至 78 µs）。
   - 页面换入时采用惰性策略，暂不更新 IOMMU，待首次远程访问触发哨兵/版本失败后由修复路径顺带同步映射。

5. **Server-Initiated Repair（服务端发起修复，§3.2，图 6）**：
   - 每个 QP 配备一条带小型固定缓冲（64 B × 深度）的 Control QP。检测失败后共分四步：发起端固定本地缓冲发修复请求 → 目标端临时固定对应页（由内核引用计数哈希表防并发固定/解固定竞态）并更新 IOMMU → 目标端发起**反向 RDMA** Read/Write 代为完成传输（≤1 KB 小消息直接经控制通道 inline 传输省去 RTT 与固定开销）→ 完成后双方解固定并向上递交 CQE。每进程共享单一轮询线程服务所有 CQ（亦支持约 +5 µs 延迟的中断模式）。

6. **宽松顺序模型、原子操作与双边原语（§3.3–3.4、§4.3）**：
   - **重叠内存启发式保序**：由于修复请求可能被后续命中请求超越，发起端追踪在途地址范围，仅阻塞地址重叠请求及同 QP 后续请求，无冲突请求可并发，并按 post 顺序递交完成事件；同时复用 `ibv_send_wr` 两个保留位提供 `order-before` / `order-after` 显式提示（及 `SYMRDMA_STRICT_ORDERING` 全局开关）。
   - **非幂等原子操作与非固定 Send/Recv**：CAS/FAA 不可安全重放，改由双边 RPC 交远端 CPU 通过 `lock cmpxchg` / `lock xadd` 经原生 MMU 执行；Send/Recv 缓冲支持临时固定或 rendezvous 延迟固定，Write-with-immediate 通过 Write + Send 并在接收端校验哨兵实现。

## 关键证据

作者在配备 100 Gbps Mellanox ConnectX-5/6 网卡（Linux 5.11.1，OFED 5.8，Intel VT-d）的测试床上，通过三大真实系统与微基准验证了 SymRDMA（§5）：

- **Apache Spark（§5.1.1，图 8，8 节点集群，TPC-DS）**：
  - **初始化与内存**：128 GB JVM 堆注册从全局固定方案的 51 s 降至 2.6 s（约 20 倍加速）；峰值物理内存占用比全局固定减少 3–7 倍。
  - **端到端速度**：稳态执行时间与全局固定 RDMA 几乎持平（仅 0.0%–5.4% 差异，处于约 5% 的运行间方差内），较生产级 Spark UCX 拷贝方案提速 1.5–1.7 倍，较硬件 ODP 快 5–6 倍。
- **企业级分级存储（§5.1.2，图 9，16 节点集群，128 GB DRAM 缓存 1 TB NVMe SSD，IO-500 8 KB I/O）**：
  - 当物理内存从 1 TB 压减至 200 GB（5 倍容量扩展）时，SymRDMA 平均 I/O 延迟仅由 397 µs 升至 431 µs（+9%），而缓冲拷贝增加 45%，ODP 恶化至约 6 倍。此时 SymRDMA 平均延迟比缓冲拷贝低 24%，比 ODP 低 5.7 倍；P95 尾延迟稳定在 628–689 µs（仅多约 200 µs 换入耗时），对比缓冲拷贝 801–854 µs 与 ODP 3,328–3,513 µs。
- **Call-by-Reference 图遍历 RPC（§5.1.3，图 10，8 节点，LDBC SNB SF-10 C++ `std::unordered_map`）**：
  - 在 1–4 跳查询（IC1/IC2/IC9/IC14）上，SymRDMA 延迟比 gRPC 降低 11–14 倍，比缓冲拷贝降低 2.2–2.4 倍，比 ODP 降低 5–7 倍。
- **微基准测试（§5.2，图 11–14，表 1–2）**：
  - **缺页竞态性能（§5.2.1）**：Minor fault 下 Read/Write 延迟分别为 3.5 µs 与 5.7 µs，较 ODP 快 594 倍（Read）与 364 倍（Write）；Major fault 仅 60 µs（Read）/ 57 µs（Write），主要由 SSD 换入主导，比 ODP 低 1–1.5 个数量级。2 字节消息 minor fault 吞吐高 600 倍；1 MB 消息下 Read/Write 吞吐分别领先 ODP 19 倍与 7 倍并消除队头阻塞。
  - **无缺页稳态开销（§5.2.2）**：Read 延迟仅增 0.4%–1%，吞吐与原生 RDMA 几乎一致；<4 KB Write 增加 0.5 µs（批量 unsignaled Write 吞吐贴近原生，全 signaled 小写因双 RTT 吞吐减半）；≥4 KB 靠 Seqlock 打满 100 Gbps 线速。CPU 消耗在 64 KB–1 MB 仅多 5–16K cycles/op（<1 核跑满 100 Gbps），对比缓冲拷贝在 1 MB 时高达约 617K cycles/op（约 2.4 核）。
  - **控制面与原子操作（§5.2.3–5.2.4）**：每页状态开销 12 B，每 QP 固定状态约 1.16 MB（表 1）；1 GB MR 创建耗时从 50 µs + 400 ms/GB 降至 135 µs + 20 ms/GB（表 2）。CAS/FAA 延迟仅多 1–2 µs，而在高流水线深度（$2^7$）下因远端 CPU 批处理优势吞吐反超原生 RDMA 原子操作 10%–60%。

## 隐含假设与批判性分析

- **全 signaled 小写吞吐折半与控制面权衡**：对于无法批量发出 unsignaled Write 的事务型小写负载（<4 KB 且每笔均需完成确认），背靠背辅助 Read 带来的双 RTT 会直接使单 QP 写吞吐减半（§5.2.2）。同时，每进程需维护 1 个专用轮询线程（切中断模式则增加约 5 µs 缺页延迟）且 QP 深度扩为 3 倍（尽管作者论证在途 WQE 不会同时驻留 3 倍，对 NIC SRAM 压力有限，§7），在核资源极度受限的多租户环境下仍有一定资源税。
- **对特定驱动补丁与 IOMMU/ATC 局部性的依赖**：尽管不需要修改硬件或应用程序，SymRDMA 依赖 Mellanox OFED 5.8 内核驱动补丁、RC 传输模式（不支持 UD 或 Mellanox Direct Verbs 等扩展接口）以及 BIOS/内核开启 IOMMU（§4.1–4.2）。此外，在宿主内存碎片化严重导致 IOMMU 只能以 4 KB 页表映射时，热集翻译依赖 PCIe ATS 的设备端 ATC（约 1024 项）缓冲（§4.2），若随机工作集远超 ATC 容量仍会面临 IOTLB 缺失开销。
- **驻留状态侧信道与主机-远端并发边界**：跨页重定向至统一魔数哨兵页使具备读权限的对等端能够直接探测页面是否被换出（§7）；尽管 ODP 同样存在基于延迟的侧信道，多租户共享 MR 时仍需改为每 MR 随机化哨兵值以防跨租户探测。在语义上，SymRDMA 的检查聚焦于 OS 换页竞态，若应用自身让主机 CPU 与远端同时无同步地写入同一缓冲，其行为与原生固定 RDMA 一致（仅保证 256 B TLP 原子性），仍需应用层显式同步（§3.1.1）。

## 关联脉络

- **与硬件 ODP 及编程模型的演进关系**：直接针对商用 [[RDMA]] 网卡 [[On-Demand-Paging]] 的同步阻塞与超长重传超时缺陷，在无需类似 PART 的全新网卡硬件或 SVA/PASID 硬件级 I/O 缺页改造（§6、§7）下，突破“拷贝 vs. 全局固定 vs. ODP 崩溃”三难困境。
- **与内存解耦及存储分页系统的对比**：[[ODRP-NSDI25]] 将分页逻辑卸载至 SmartNIC，[[TeRM-FAST24]] 基于 IOMMU 支持 SSD 扩展内存的单边读并让所有写和原子操作退回 RPC；二者均针对远端为被动内存池的非对称场景，而 SymRDMA 首次系统解决主机 CPU 与远端并发竞争内存的对称环境（[[Host-Remote-Race]] / [[Virtual-Memory-Sharing]]）。
- **上层生态受益系统**：无缝支撑 [[Spark]] 等 JVM 托管运行时的零拷贝 Shuffle、分层存储的透明 [[Memory-Overcommitment]]，以及替代 [[gRPC]] 序列化与 [[eRPC]] 固定内存分配器的 Call-by-Reference 图计算与 RPC 框架。
