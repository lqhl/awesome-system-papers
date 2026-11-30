---
type: paper
title: DPA-Store：利用 SmartNIC 在网数据路径加速的有序 KV 存储
full_title: "DPA-Store: An Ordered Network Data Path Key-Value Store"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-schimmelpfennig.pdf]]"
source_md: "[[osdi26-schimmelpfennig.md]]"
tags: [smartnic, key-value-store, learned-index, dpa, dma, range-query]
updated: 2026-11-30
---

# DPA-Store：利用 SmartNIC 在网数据路径加速的有序 KV 存储

> **原题**：DPA-Store: An Ordered Network Data Path Key-Value Store

## 核心问题与洞察

远程内存 KV 存储的四条路线各有硬伤（§2.2）：内核路线的 Redis/Memcached 被网络栈与 NIC–主机 PCIe 边界限制；绕内核的哈希型（MICA 单节点近 **100 MOPS**、KV-DIRECT 直接在 FPGA 上服务）**不支 range** 且容量/复杂度受限；RDMA 树与学习索引（Sherman、XStore、ROLEX）有 range 但**依赖有状态客户端**；SmartNIC 穿越主机内存树的 Honeycomb 有 range，但未命中要多轮昂贵 DMA。

**核心洞察**：BlueField-3 的 **DPA（Data Path Accelerator）** 是**在网可编程 RISC-V 核心**——16 核 × 16 线程 = 256 线程（仅 **189** 可用）、1.8 GHz，可直接读 NIC 缓冲区与 NIC 侧 DDR5，也能 DMA 主机内存。于是可以：**索引树全放 NIC 侧、遍历不出卡；值放主机的树副本，只在叶子层 DMA**。这同时满足"无状态客户端 + range + 高吞吐"三个此前互斥的目标。

约束反向塑造设计：DPA 内存访问平均 **465 ns**，约为标准 CPU 访 DRAM 的 **5 倍**；主机 DMA 为 **910 ns**。所以"每层访问几条 cache line"比"树有多深"更决定性能——这正是**学习索引**的用武之地：PLA 给出 `p = a·k + b`，只需扫 `[p−ε, p+ε]` 连续窗口；同等 fanout 的 B⁺-树每层要 `O(log n)` 条 cache line（图 1）。DPA-Store 把内节点限制在**至多 2 条 DPA 内存 cache line**、叶层**至多 3 条 DMA cache line**。

## 核心设计

### 1. NIC 侧请求路径（§3.1，图 3–4）
UDP over Ethernet，一请求一包；硬件 packet matching 把每个监听端口映射到指定 DPA 线程（TIR target），匹配包**直接落到 DPA 的 L2**。客户端用共享 key 哈希均摊负载——"每 key 唯一 home 线程"意味着**缓存失效无需跨线程流量**。

内节点含 **7 个 learned model**（PLA + pivot keys + 子指针），每段至多 **128 个 pivot/指针**。切成 7 段是为了让"各段首 key + 节点元数据"正好塞进**一条 cache line**：二分段首 key 时模型已被预取；pivot 与子指针分开存放以便一次访存前比较更多 pivot。DPA **无浮点单元**，全用定点，中间运算临时扩到 **128 位**以在 64 位 key 空间保精度。

叶子 = 单 model + **16 个 KV 对的 insert buffer**。INSERT/UPDATE/DELETE **只写 buffer**，用两个原子计数器（写前、写后各一次自增）支持并发写；读侧保证"先读 value 再读 key"，故不会看到错配。GET **先扫 insert buffer**（持最新版本）命中即早退，未命中才按预测位置在主机 keys 数组扫描再 DMA 取值；RANGE 走到叶末时用"严格大于上一返回 key 的最小 key"重新下降。每 traverser 有 **256 包**接收队列（176 线程聚合 **45,056** 请求），每线程平均服务率约 **187,500 GET/s**。

### 2. NIC 侧热缓存（§3.1.2，图 5）
每线程一个缓存：**3 路 Bloom filter** 仅 **256 bit**，正好填满线程上下文残留的那条 cache line（同 line 还存 RX/TX 队列元数据，故**几乎不会被 L1 驱逐，Bloom 检查零额外访存**）；加 bucket 数组（每 bucket 4 个 KV 对、cache-line 大小）。容量 **96 条/线程**，假阳性 **31%**——只多一次 bucket 探测，且**不可能返回错值**。176 线程共 **16,896** 条，在 200M 条目、Zipf α=1 下覆盖**超过 50%** 请求。准入刻意极轻：GET 命中时随机决定是否准入（α=1 命中率 **25%**），UPDATE/DELETE 使槽失效但**故意不更新 Bloom**，INSERT 不主动入缓存以防冷数据污染。作者试过 Space-Saving 重尾变体，命中率可达 **50%**（α=1.1），但每请求多一次读 + 一次写，**GET 吞吐反而没超过随机准入**。

### 3. 更新周期与 RCU 缝合（§3.2，图 6–8）
DPA 遍历**永远无锁**：树只在主机侧修改，再以 **RCU 语义**（节点不原地改，只做原子指针交换）缝合回 NIC。主机 **patcher 线程**（默认 4 个、不绑核）：纯 UPDATE 只改主机值并让 stitcher 清空该叶子 buffer；含 INSERT/DELETE 时先把旧叶子与 buffer 归并成有序数组，用 `ε_leaf` 做 PLA 分段、每段成一新叶子；需分裂时用 **0.25×容量** 的 retrain bound 使新叶子较稀疏、后续 patch 可被吸收；然后自底向上重建父节点（`ε_inner` 分段）。**不用显式父指针**（并发下维护双向引用太复杂），改为从根下降定位父节点并加排他锁。

NIC 侧 **stitcher 线程**（默认 4 个、独占一物理核）按序执行 `COPY`（把新节点写入主机预先算好的 DPA 地址，**不做内存分配**）与 `CONNECT`（一次指针交换使之前 COPY 生效）。为并发缝合，树在第一层内节点之下**分区**。根分裂是唯一冲突点：用 UID 探测 CONNECT 目标是否已装好（否则延迟），装新根的 stitch 被**队列 fence** 挡住直到更早更新完成。旧节点用 **epoch-based 回收**，epoch 由全部 DPA 线程的收发包计数算出。

### 4. 一致性与传输语义（§3.1.3）
写的**线性化点**是"追加进叶子 insert buffer"——追加即对所有 GET/RANGE 可见，与子树是否已缝合无关。因每次读都先查 buffer、且 stitch 原子，**对被投递的请求不存在可观测一致性缺口**。**不实现 TCP**：完整 TCP 需每流窗口、重传缓冲与定时重传，与 DPA 事件驱动模型和几条 cache line 的线程上下文根本不匹配。GET/RANGE 可安全重试，重复写由 patcher 重建叶子时忽略，但**没有 exactly-once**：延迟写若与同 key 冲突写交错，副本可能被排到后面。过载时客户端以"响应/请求比"作启发式，GET 超时后用**替代哈希**把 key 映射到非 home traverser 重试（会绕过热缓存）。

## 关键证据

测试床（§4.1）：1 台服务器（32 核 EPYC 9354P、128 GB DDR5、BlueField-3 B3140L，**NIC 模式**即 DPA 可 DMA 主机、ARM 核禁用）+ 6 台客户端（双路 EPYC 7301、ConnectX-5、DPDK），经 **100 Gb/s** Dell S5232F 交换机（RoCE）。不用 DPA 时 BlueField-3 等价于 ConnectX-7，故同硬件可公平跑相关系统。数据集用 SOSD，默认 **25M 条目**、64 位 key/value、Zipf **α=0.99**。

- **吞吐**：GET **33 MOPS**、RANGE **13 MOPS**、纯 UPDATE **12.1 MOPS**、INSERT 仅 **1.7 MOPS**。
- **线程配置**（§4.2.2）：BlueField-3 硬件调度器**优先处理 NIC doorbell 事件**（调起 traverser 从而阻塞 stitcher），故必须把 189 个可用线程分成 **176 traverser（占 11 个物理核）+ 4 stitcher（独占一核）**，剩 9 个不用；两者混在同核会让 **INSERT 吞吐掉 14%**。客户端队列深度 **32**（共 **5,952** 在途请求）前吞吐线性上升，之后延迟不可接受；GET 用 32，INSERT/RANGE 用 18。
- **学习索引 vs B⁺-树**（§4.2.5，图 12）：B⁺-树基线为完全紧凑的 **2 KiB 节点 / 128 条目**，元数据开销 **145%**。默认 ε 下学习索引在 sparse、sparseBig、amzn 上吞吐更高；但 **osmc 用 ε=16 时 B⁺-树反超**——扫 32 个 key 的学习窗口已接近在紧凑节点上二分，故"权衡由 ε 与节点内扫描长度共同支配"。
- **解析性能模型**（§4.2.6）：内节点平均 **4.5 条 cache line**（元数据 1 + 模型 1 + pivot 1–2 + 子指针 1），叶子 1 条元数据 + 至多 3 次 DMA 取 key + 1 次取值。深度 3 全遍历 **6.47 µs** → 上限 **27.2 MOPS**；根节点首几行在 L3（64 ns）时 δ_root = **1.2905 µs** → **31.05 MOPS**，与实测吻合。**预取优化实测 +19%**。反事实：DPA 内存延迟降到 **100 ns** 则 GET 可到 **< 2.82 µs**、吞吐超 **62 MOPS**。
- **块加载与 INSERT 瓶颈**（§4.2.7–4.2.8）：50M sparse、4 stitcher，总耗时 **1,643 ms**，其中 stitch 拷贝与处理累计 **1,605 ms**；**192 MB** 树数据写入 DPA 内存，主机→DPA 带宽仅 **120 MB/s**——stitcher 必须先轮询 DMA 拉到本地上下文再写。INSERT 需自底向上 retrain 并发 COPY（内节点要传全部 pivot 与子指针），于是被这条路径卡死；作者另用 NVIDIA FlexIO 做了"主机主动 push"实现以排除"DPA 拉取方向"是原因——吞吐相当甚至略差，证明**瓶颈是 BlueField-3 的 host→DPA 写路径本身**。
- **型号对比**（§4.2.9，图 14）：B3220（双通道 DPA 内存 + 双网口）在**偏斜** GET 下 **48.5 MOPS** 对 B3140L **39.9 MOPS**；空转 ping 达 **44.9 MOPS**，B3220 高 **69%**；而**均匀**分布下两者几乎一致——说明 GET 由 DPA 内存延迟主导，B3220 优势来自**更强的 packet-matching 硬件**。
- **对比 ROLEX**（§4.3，图 15，YCSB A–F + 纯 insert + 10 个相邻 key 的 range）：在 amzn/osmc 的 YCSB-A 与**全部 RANGE 负载**上吞吐超 ROLEX；GET-only 在 sparse、amzn 上更好，但 **osmc 上 ROLEX 更好**（其 ε ∈ {128,256} 更适配）；**INSERT 全面落后**（ROLEX 客户端用单边 RDMA 直写大缓冲区、把 retrain 摊到客户端）。YCSB-D/E 这类新键稀少负载下接近 ROLEX。**所有实验中 DPA-Store 延迟均低于 ROLEX**——热缓存与 insert buffer 压掉了查找路径上的 DMA。

## 隐含假设与批判性分析

1. **无状态客户端是最大卖点，代价是把权威状态挪到 NIC 的易失内存**：索引树与 insert buffer 全在 SmartNIC 易失内存，论文没有任何持久化或 NIC 故障恢复讨论——NIC 一挂，整棵树与未缝合的写缓冲一起消失。ROLEX 的"有状态客户端"确实带故障面，但客户端持有的只是可重建的 learned cache；DPA-Store 让**唯一的权威副本**落在最易失效的部件上。
2. **无 exactly-once + 无 TCP + 无流控，语义空洞很大**：理由各自成立（DPA 上下文放不下 TCP、去重元数据破坏无状态、流控留待未来），但串起来看，系统在**丢包 + 重试 + 同 key 冲突写交错**时会静默产生错误顺序，出路只有"应用自己串行化"。对论文自己引用的目标负载（广告竞价、金融交易这类最在乎顺序的场景）而言，这个语义档位相当低。§3.1.3 用"被投递的请求"界定一致性缺口——该措辞把"未投递/已丢失"的请求排除在正确性论证之外。
3. **INSERT 比 GET 低 19×，根因是硬件缺陷**：作者做了诚实且有价值的剖析（并用 FlexIO 排除实现选择），但也意味着**DPA-Store 只适用于读密集、新键增长缓慢的负载**。YCSB-D/E（5% insert）接近 ROLEX 是因为插入比例低，不是因为它快；批量装载或频繁分裂的负载（按天分片的时序数据、日志型 KV）都会撞墙。
4. **热缓存收益建立在"极强偏斜 + 极小缓存"两个极端上**：96 × 176 = 16,896 条在 200M 条目下只占 **0.008%**，却覆盖 >50% 请求——完全依赖 Zipf α=1 的重尾。作者自己在 §4.3 明确"YCSB 对比用均匀分布以削弱热缓存的影响"，即在公平对比里关掉了自己一半的优势来源。而偏斜越强**尾延迟越差**（图 11）：每 key 唯一 home 线程，热 key 会打爆单线程。
5. **"超越 SOTA"的结论被 ε 显著调节**：osmc 上 ROLEX 更好、B⁺-树在 ε=16 时反超学习索引，两处都说明优势不是结构性的而是**参数与数据集耦合**；ε 又被 **NIC 侧内存容量**绑定（face/osmc 在 ε=4/8 下开销最大，只好放到 16）。于是"学习索引优于 B⁺-树"在这里只是**条件成立**。
6. **B3220 对比削弱了可比性**：因缺对等客户端，只能用另一块 B3220 的 DPA 程序生成请求，**无法测延迟**，且 B3140L 侧解除了在途请求限制——"48.5 vs 39.9 MOPS"的负载条件与主实验不同。
7. **与作者自述局限的差异**：作者列的是"INSERT 受 host→DPA 写路径限制""无流控/无 TCP""更复杂准入在 DPA 上不划算"。本文认为更关键的是**耐久性与语义**：把权威状态放在 SmartNIC 易失内存、且明确放弃 exactly-once 的系统，部署门槛不在性能而在"能用它承载什么"。反过来，本文最扎实的贡献是**对 BlueField-3 的深度逆向剖析**（189 可用线程、doorbell 优先导致 14% 损失、465 ns 内存延迟、120 MB/s host→DPA 写带宽）——这些数字对做 DPU 卸载的人都直接可用。

## 关联脉络

- **直接对手**：ROLEX（FAST'23，RDMA 学习索引 KV，客户端维护 learned cache）、Sherman（写优化的 RDMA B⁺-树 + 层次化 NIC 片上锁）、SMART（ASPLOS'24，解决 RDMA-NIC scale-up 瓶颈）、XStore（服务端 B⁺-树 + 客户端 learned cache）、dLSM 与 DeFT（分离式内存上的树/LSM 索引）。
- **SmartNIC 卸载谱系**：KV-DIRECT（SOSP'17，FPGA 直接服务点查，微秒级尾延迟但容量受限）、Honeycomb（FPGA 上 B-tree 遍历 + DMA 访主机内存，有 range 但往返多）、SKV 与 DPU-KV（集群/边缘 DPU 卸载）、HiDPU（FAST'25，用华为 Hi1823 的 DPA 做分离式存储地址翻译——同用 DPA + 学习索引但目标不同）、DALDEX（卸载学习索引的**训练**而非网络服务）。
- **学习索引基础**：PGM-index（本文直接用其贪心算法算参数）、ALEX、HYPER、XINDEX、FINEdex、SALI、DILI、RadixSpline。
- **绕内核的对照**：MICA（DPDK + 并行分区的哈希 KV）、DPDK、以及 PCIe 边界与主机网络栈开销的经典剖析。
- **同期网络与存储工作**：[[BALBOA-OSDI26]]（SmartNIC 上的 RoCE 增强 RDMA 卸载引擎——同为"把服务语义放进网卡"）、[[SBB-OSDI26]]（消除用户态网络运行时的中心化瓶颈）、[[DeclarativeIO-OSDI26]]（接口层重构）。
- **实现与生态**：[[Redis]]（主机内核路线代表，也是"存储会是瓶颈"的原始证据）、[[RocksDB]]（YCSB 负载的现实来源，Zipf 偏斜假设依据）、ConnectX-7（BlueField-3 不启用 DPA 时的等价形态）。
