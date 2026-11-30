---
type: paper
title: Joseph：面向内核旁路远程 MicroVM SnapStart 的 Hypervisor–RDMA 协同设计
full_title: "Joseph: Hypervisor–RDMA Co-Design for Kernel-Bypass Remote MicroVM SnapStart"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857060.pdf]]"
source_md: "[[3828523.3857060.md]]"
tags: [microvm, snapstart, rdma, kernel-bypass, serverless, disaggregated-memory]
updated: 2026-11-29
---

# Joseph：面向内核旁路远程 MicroVM SnapStart 的 Hypervisor–RDMA 协同设计

> **原题**：Joseph: Hypervisor–RDMA Co-Design for Kernel-Bypass Remote MicroVM SnapStart

## 核心问题与洞察

Serverless 平台（如 AWS Lambda SnapStart）广泛利用基于 MicroVM 的快照恢复来兼顾强隔离与低冷启动延迟。当快照存放于远端分离式内存池（disaggregated memory）时，传统方案沿 `NIC → 宿主机内核 → VMM → 客户机` 路径按需将页面载入本地 DRAM，使快照恢复本身成为高并发突发场景下的主要性能瓶颈（§1，图 1a）。

作者在 [[Firecracker]] v0.21.0 与 200 Gbps ConnectX-6 RDMA 网络上对 `SeBS`、`FunctionBench` 负载及代表性系统（[[TrEnv]]、[[FaaSnap]]）进行了量化诊断（§2）：
1. **远程路径由软件层主导而非网络带宽**：4 KB 本地 SSD 读取（约 20 µs）与宿主机介导栈下的 RDMA 远程分页（约 5–20 µs）延迟相近，但在网络内存文件系统上，缺页处理消耗了总运行时间的 78–93%（本地 SSD 为 19–58%），使远程 SnapStart 总开销高出本地 20–74%（§2.1，图 2）。
2. **宿主机内核介导的 RDMA 仅为“半内核旁路”**：将基于 swap 的 [[TrEnv]] 部署到 200 Gbps RDMA 硬件后，缺页处理仍占 hypervisor 事件的 41–77% 和端到端延迟的 81–97%，单次缺页耗时达 15–24 µs，相对不可避免的硬件下限（约 2 µs 本地 EPT 处理加约 1 µs RDMA READ，共约 3 µs）高出 5–8×（§2.2，表 1）。根因在于每次缺页均伴随**双拷贝惩罚**（RDMA READ 先落入内核缓冲区，再拷贝/换入客户机内存）及两次额外的**用户态–内核态切换**（完成回调入核拷贝、内核 swap 通知用户态 VMM 更新 EPT）。
3. **高并发下宿主机预取引发 CPU 与 I/O 争用**：即便采用工作集预取，[[FaaSnap]] 在 64 并发下 `pagerank` 与 `ffmpeg` 的执行时间仍分别膨胀 4.88× 与 4.36×，源于主机侧快照反序列化、页缓存填充及并发预取对 CPU 与共享网络资源的争抢（§2.3，图 3）。

**核心洞察**：用户态 VMM 是恢复路径上唯一同时观测到 RDMA 元数据、客户机物理地址（GPA）与客户机内存可见性的层级（§1，§3.1）。此前系统将“网络传输”与“客户机内存可见性”割裂为两个阶段；Joseph 提出**网络到客户机放置契约（network-to-guest placement contract）**——以 VMM 为协同锚点，直接针对缺页目标对应的客户机物理帧发起单边 `RDMA_READ`，并在 RDMA 完成之后才由控制路径安装 EPT 映射，从而构建真正零拷贝、内核旁路的 `RNIC → 客户机` 数据面，同时保持客户机操作系统完全无修改（§1，图 1b，§3.1）。

## 核心设计

Joseph 将数据移动卸载至用户态驱动的 `RNIC → 客户机` 零拷贝通道，并将缺页投递、物理帧准备与 EPT 发布保留在显式的宿主机内核控制路径中（§3.2–§3.3，图 4）。原型在 [[Firecracker]] 0.21.0 与 Linux 5.15 内核补丁之上以约 7.2 KLOC 实现（2K Rust hypervisor、3.7K C/C++ RDMA 与远端服务端、1.5K Go 请求处理器，§7，表 2），由三层紧耦合机制构成：

### 1. 主动式 RDMA 字节可寻址映射（§4，图 5）
- **连续不可变远程快照与一次性注册**：远端内存服务器为每个部署版本的快照分配连续、1 GB 对齐且钉扎在远端 DRAM 中的区域，在部署期仅向远端 RNIC 注册一次 MR 并建立持久 RC 连接，同时通过 CRC-64 校验提交快照与零页元数据（§4.1–§4.2）。各计算节点缓存紧凑描述符 `F -> (remote_snap_base, rkey)`。
- **闭式常数时间地址转换**：对于 $0 \le \text{GPA} < 2^{30}$ 的 1 GB 客户机物理地址空间，VMM 通过纯本地位运算 $\text{remote\_addr} = \text{remote\_snap\_base} + (\text{GPA} \ \& \ \text{0x3FFFFFFF})$ 直接派生远端地址，无需每次缺页陷入内核查表（§4.1）。
- **按需空间预留与本地写时复制**：计算节点通过 `KVM_SET_USER_MEMORY_REGION` 登记 1 GB GPA 槽位但不预分配或预钉扎全量物理页；所有远程快照读取走只读单边 `RDMA_READ`，客户机后续写入通过本地 Copy-on-Write 隔离，保持远端快照跨实例只读共享（§4.2）。

### 2. 硬件聚合与流水线化页传输（§5，图 6）
- **启动关键工作集急切聚合**：离线分析追踪 VM 启动阶段（不含用户函数代码），识别内核正文、`init` 进程、系统库及运行时初始化状态；恢复启动时 VMM 直接通过少量聚合 `RDMA_READ` 急切预拉取这些页面（§5.1.1）。
- **按需聚合、搭便车预读与动态窗口 $W$**：不同于 [[FaaSnap]] 独立发起易受预测误差影响的预取流，Joseph 将向前局部性窗口 $[p, p+W)$ 直接并入当前缺页触发的 `RDMA_READ`：远端连续区段合并为单条带本地 scatter–gather list（SGE）的 `RDMA_READ` 直接写入各目标帧；不连续区段构造多条链式（linked）工作请求单次批量提交（最多 32 个工作请求，图 6）。窗口 $W$ 根据 QP 占用率与 CQ 延迟动态缩扩，兼顾 doorbell/PCIe 摊销与并发公平性（§5.1.2）。
- **持久 RC QP 池跨 VM 多路复用**：系统初始化时按远端服务器预建固定数量的持久 RC QP 池与共享用户态 CQ，恢复路径无每 VM 建连开销；每条请求通过 `(remote_addr, rkey, len)` 寻址，使多个 MicroVM 得以安全交错复用同一 QP 池（§5.2，§7）。

### 3. RNIC 卸载的客户机内存直接获取与延迟发布（§6–§7，图 7）
- **按需扩展的每 VM 本地帧池**：每个 MicroVM 维护按需扩容的已钉扎帧池（默认每池 16 MB，由内核通过 `ib_alloc_mr`、`ib_map_mr_sg` 与 `IB_WR_REG_MR` 激活独立本地 MR 与 `lkey`，§6.1，§7）。EPT 违例时，内核路径（`kprefault` / `prefault(gpa)`）分配池帧，VMM 将该帧的 MR 相对 IOVA 填入 `sge.addr`、`lkey` 填入 `sge.lkey`，RNIC 经 IOMMU 校验后直接 DMA 写入该物理帧，消除主机 bounce buffer 与 `memcpy`（§6.1，图 7）。对启动关键帧则提前初始化 MTT 表项以消除首次触页转换停顿（§6.1）。
- **异步完成判定与 `UFFDIO_MAP` 零拷贝发布**：传输请求关联包含 VM、池帧、GPA 范围与页位图的传输组记录，并使用分组信号（grouped signaling）降低 CQE 流量（§6.2，§7）。专用轮询线程在 `mmap` 内存上忙轮询用户态 CQ；待组 CQE 成功后标记位图就绪，VMM 随即通过定制的 `UFFDIO_MAP`（区别于需要拷贝数据的 `UFFDIO_COPY`）通知内核将同一物理帧作为第二视图映射至客户机 HVA 并发布 EPT 条目（§6.2，§7）。单次按需缺页仅包含 VM exit 加三次无拷贝的用户态/内核态切换（`userfaultfd` 事件读取、`prefault(gpa)`、`UFFDIO_MAP`，§7）。

## 关键证据

作者在两节点 200 Gbps InfiniBand 集群上开展评估（每节点 64 核 Intel Xeon Platinum 8562Y+ 关超线程、128 GB DDR4 DRAM、200 Gbps Mellanox ConnectX-6 RNIC，Ubuntu 22.04.3 / Linux 5.15.0），MicroVM 设为 1 vCPU / 1 GB DRAM（Debian，4.14 内核），每轮实验前清空 OS 页缓存（§8.1）。对比对象包括原生 [[Firecracker]]、适配至 ConnectX-6 RDMA 存储后端的 [[FaaSnap]] 与 [[TrEnv]]，以及快照全驻留本地 DRAM 的理想上界 `DRAM-Cached`（§8.1）：

| 评估维度 | 对比基线 | 关键量化结果 | 归因与出处 |
|---|---|---|---|
| 端到端 SnapStart 延迟（7 个 FunctionBench 负载） | `Firecracker` / `FaaSnap` / `TrEnv` / `DRAM-Cached` | 21 组对比降低延迟 **8.4%–96.4%**（均值 **53.4%**）；较 `Firecracker` 降 57%–96%（均值 77%）、较 `FaaSnap` 降 22%–77%（均值 39%）、较 `TrEnv` 降 8%–87%（均值 44%）；距 `DRAM-Cached` 仅高 **0.5%–43.5%**（均值 20.6%，`pyaes`/`ffmpeg` 仅差 0.5%–7%） | 直接池帧 DMA 放置、地址驱动聚合与零拷贝发布接近本地 DRAM 上界（§8.2，图 8） |
| 微观缺页拆解（`chameleon`） | `FaaSnap` / `TrEnv` | 总时间 **127 ms** vs. 251 ms（2×）/ 413 ms（3.2×）；平均单次缺页 **4.5 µs** vs. 24.8 µs / 14.3 µs；总缺页数 **5,111** vs. 6,290 / 23,566 | 仅 15.6% 缺页等待按需 RDMA READ（均值 12.9 µs），84.4% 被预读吸收（均值 2.9 µs）；16 MB 池注册耗时 270 µs 均摊至全池（§8.2，表 4） |
| 高并发可扩展性（1–64 并发） | `FaaSnap` / `TrEnv` | `pagerank` 从 1 到 64 并发延迟仅增 **2.3×**（对比 4.8× 与 12.9×）；64 并发下跨 `pagerank`/`ffmpeg` 较 `FaaSnap` 与 `TrEnv` 最高分别提速 **78%** 与 **82%**（均值 72% 与 59%） | 持久 QP 池复用与动态窗口 $W$ 避免建连和队列拥塞（§8.3，图 9） |
| 生产工作负载轨迹（P50 / P99） | `FaaSnap` / `TrEnv` | Azure 轨迹 P50 快 1.10× / 1.87×，P99 快 **1.72×**（1.08–5.57×）/ **2.49×**（1.06–3.45×）；Huawei 轨迹 P50 快 1.09× / 1.83×，P99 快 **1.71×**（1.12–3.43×）/ **2.47×**（1.26–3.92×） | 消除主机侧预取抖动与内核 swap 同步，强力压低 P99 尾延迟（§8.3，图 10–11） |
| 最大并发密度（`chameleon`） | `FaaSnap` / `TrEnv` | 47 GB 内存支撑 **200** 个活跃实例，为 `FaaSnap`（96 VM @ 96 GB）的 **2.1×**、`TrEnv`（64 VM @ 67 GB）的 **3.1×** | `TrEnv` 受限于控制面同步扩展性，`FaaSnap` 受限于每 VM 页缓存线性膨胀（§8.3，图 12） |
| 内存占用（跨负载与并发） | `FaaSnap` / `TrEnv` | 平均省内存 **58.5%**（最高 **81.1%**）与 **34.6%**（最高 **56.1%**）；64 并发相对单并发仅增约 **22×**（基线均超 63×） | 按实际触页以 16 MB 池粒度按需钉扎，不预先占用全量 1 GB 空间（§8.4，图 14） |
| 机制消融（64 并发 `chameleon`） | `Firecracker` | 仅主动式 RDMA 映射降 **20%** → 叠加聚合流水线传输累计降 **38%** → 全系统（含 RNIC 卸载取页）降 **55%** | 三层设计对端到端加速均有实质贡献（§8.5，图 13） |

## 隐含假设与批判性分析

- **单一可信 PD 与租户隔离边界（§7，§8.6）**：为支持跨 VM 复用持久 QP 池，同一恢复 VMM 进程下的所有 MicroVM 共享同一个 host-wide 可信保护域（PD）。这意味着任意同 PD 数据 QP 在硬件层面可携带任意池 `lkey`，IOMMU 仅能把 DMA 限制在“该 VMM 所有池帧的并集”；租户间访存隔离完全依赖可信 VMM 在发包前校验传输组归属记录，且共享 QP/CQ/RNIC 队列不提供硬性性能隔离（§7，§8.6）。
- **RNIC MTT 容量约束与缺乏优雅降级路径（§6.1，§8.6）**：本地按需帧池依赖 RNIC 的 Memory Translation Table（MTT）容量。若高并发下 RNIC 注册或转换表项耗尽，新池扩容必须阻塞等待其他 VM 释放容量，系统**未设计**回退至主机缓冲拷贝的路径（§8.6）。同时，专用 CQ 轮询线程在 `mmap` 内存上的忙等待在低负载阶段可能带来额外 CPU 消耗（§6.2）。
- **1 GB 固定规格、4 KB 粒度与离线代价（§4.1，§4.2，§8.6）**：闭式位掩码映射 `GPA & 0x3FFFFFFF` 假设单实例 GPA 不超过 1 GB 且远程快照连续对齐，面对更大内存的推理型 MicroVM 或混合 2 MB 大页与 4 KB 小页的镜像时需改造为分段地址索引（§8.6）。此外，快照更新依赖版本化不可变区域与停顿旧读者（§4.1，§8.6），且离线快照传输（含 CRC-64 校验）及启动关键集画像开销均未计入在线 SnapStart 延迟（§4.2，§5.1.1）。

## 关联脉络

- **远程快照与 Serverless 内存复用谱系**：直接针对 [[FaaSnap]]（主机侧工作集预取）与 [[TrEnv]]（基于内核 swap 的远端共享池）的宿主机中介瓶颈提出替代方案；与基于持久内存的 [[PASS]]、聚焦嵌套虚拟化下 `EPT02` 预构建的 [[PAVE-ATC26]]、硬件快照压缩 [[Sabre]] 以及聚焦远端容器分叉的 [[MITOSIS]]、[[CXLfork]]、[[FaasMem]] 共同构成快速冷启动与状态恢复的协作图景。
- **关联概念与系统**：[[MicroVM-SnapStart]]、[[Snapshot-Restore]]、[[RDMA]]、[[Kernel-Bypass]]、[[Disaggregated-Memory]]、[[Copy-on-Write]]、[[Firecracker]]、[[FaaSnap]]、[[TrEnv]]。
