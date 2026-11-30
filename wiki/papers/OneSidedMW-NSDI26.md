---
type: paper
title: "OneSidedMW：用 RNIC 卸载在远端内存侧做细粒度、安全的内存管理"
full_title: "OneSidedMW: Managing Disaggregated Memory Efficiently, Flexibly, and Securely with RNIC Offloading"
venue: NSDI
year: 2026
source_pdf: "[[nsdi2026-wang-zixuan.pdf]]"
source_md: "[[nsdi2026-wang-zixuan.md]]"
tags: [memory-disaggregation, rdma, rnic-offloading, memory-window, memory-isolation]
updated: 2026-11-30
---

# OneSidedMW：用 RNIC 卸载在远端内存侧做细粒度、安全的内存管理

> **原题**：OneSidedMW: Managing Disaggregated Memory Efficiently, Flexibly, and Securely with RNIC Offloading

## 核心问题与洞察

解耦内存（DM）把算力和内存拆成两个池子：计算节点（CN）CPU 强内存少，内存节点（MN）内存多但 CPU 极弱。CN 通过 RDMA 直接读写远端内存，绕过 MN 的弱 CPU。本文只关心一件事：**MN 怎么给 CN 分配和回收内存**。这件事被三股力量同时挤压——内存利用率、访问性能、跨租户隔离（表 1）。

四条既有路线各有死角（§2.2）：

1. **MR 注册**：注册要 pin 页并建 RNIC 页表，在弱 CPU 上极慢，因此实际系统都粗粒度注册（1 GB 级）。后果是内部碎片严重——ODRP 报告真实应用的内存利用率只有 **8.3%–58.3%**。
2. **RPC + 内存窗口（MW，Patronus）**：MW 绑定只作用于已注册 MR 内的细粒度区域，开销远小于 MR 注册，能做到 1 MB 粒度。但仍要靠 RPC 唤醒 MN CPU，实测可带来 27.7% 的性能损失，且弱 CPU 一旦饱和就是硬瓶颈。
3. **MW 的两种类型是个陷阱**：type-1 MW 允许任意 QP 凭 rkey 访问、且支持 rebinding，但 rkey 重绑时**只改低 8 位**（高 24 位被 RNIC 硬件用于索引片上元数据），恶意 CN 枚举 256 个 rkey 就能访问别人刚被重新分配的内存（§2.3）。type-2 MW 强制「只有执行绑定的那个 QP 能访问/解绑」，安全但每 QP 独占。
4. **RNIC 卸载（ODRP）**：把地址翻译和页分配逻辑做成 WR chain 挂在网卡上，MN CPU 完全不参与，做到 4 KB 页级分配。代价是**每次访问都要过一次翻译**：11.9 µs，是一侧 RDMA 的 3.2 倍；且只支持固定 4 KB，对变长访问的 KV 存储不可用。

**核心洞察**（§3）：RNIC 卸载不必承担「访问路径」，只需承担「控制路径」。把 MW 的 bind/unbind 做成卸载的 WR chain，就得到一个**不需要 MN CPU 的一侧内存分配/释放原语**；再坚持用 type-2 MW，就同时拿到了细粒度、低开销和强隔离。至于类型-2 的代价（QP 独占），可以靠多绑几个 MW 绕开。

## 核心设计

MN 侧把内存切成可配置大小的 chunk，每个 chunk **预先分配一组未绑定的 type-2 MW**。两份元数据：**MWTable**（每条记录一个 chunk 的基址 + 其 MW 组的全部 rkey）与**free MW 队列**（环形缓冲，元素指向 MWTable 条目）。实现基于 RedN + libibverbs 4.9（§5）。

### 1. 卸载的执行链（§4.3，图 5）
RDMA 的 `WAIT` WR 能让网卡在 SQ 上挂起、等某个 WR 完成后自动执行后续预投递的 WR chain——这条链里可以有 READ/WRITE/CAS/FAA，且全程不碰 CPU（图 1）。分配链：CN 向 Alloc QP 发 SEND（参数含 Access QP 号与回传缓冲）→ 链首的 RECV 收到参数，**就地改掉后续 BIND MW WR 的 qpn 字段与末尾 WRITE 的 dst** → 对队列头做 FAA 领一个元素 → READ 该元素指向的 MWTable 条目 → 用条目里的 rkey/addr 填充后续 BIND MW → 逐个绑定到同一 chunk 并指派给不同 Access QP → 最后一个 WRITE 把元数据送回 CN。释放链以 MWTable 条目地址为参数，读回元数据后 UNBIND，最后对队列尾做 FAA 归还。

### 2. QP 与 MW 分组（§4.1，图 4）
针对「type-2 MW 只认绑定它的 QP 会导致同 chunk 的请求互相干扰」这一挑战。关键观察是**不同 MW 可以绑到重叠的内存区域**，于是把 MW↔chunk 的一对一改成多对一：MN 为每个 chunk 预分配一组 MW，CN 侧对应建一个 QP 组，每个 MW 指派给其中一个 QP。这样同一个 chunk 可以有多条访问通路，应用可让「同步换入」与「异步预取」走不同 QP，干扰自然消失。Fastswap 上 MW 组大小取 3，RACE hashing 上取 2。

### 3. 管理与访问 QP 分离（§4.2）
第二个挑战更隐蔽：**把逻辑卸载到 RNIC 会拖慢该网卡上的一侧 RDMA**（作者与 NVIDIA 工程师确认这是硬件资源竞争的预期行为，此前 Hyperloop/RedN/ODRP 都没报告过）。实测 MN 侧有 96 个带卸载逻辑的 QP 时，一侧 READ 延迟增加 **12.6%**。而 type-2 MW 的排他性会让每个访问 QP 都想要自己的卸载链——直接撞上这个退化。观察是「分配是控制路径、频率远低于访问」，于是只保留少量 Alloc/Free QP 承载卸载链，其余 QP 只做访问。**跨 QP 指派**靠的是 BIND MW WR 里的 `qpn` 字段：默认填执行者的 QP 号，但因为链上的 WR 是预先投递、延后执行的，执行前可以把它改成目标 Access QP 号——于是「由 Alloc QP 发起绑定、把 MW 交给 Access QP」。

### 4. 空闲队列耗尽与 CN 崩溃（§4.3）
分配链里额外插一个 WRITE 把领到的队列元素清零；下次在空队列上分配就摸到空指针，触发 RDMA protection error 通知 MN CPU，由它广播「无空闲 MW」，并在归还补齐后再广播恢复。每个 MWTable 条目有 `owner id`，分配时写入、释放时清零，MN 据此回收崩溃 CN 的内存。

### 5. 安全论证（§4.4）
威胁模型：MN 可信，CN 可能被攻破且互不信任。三条性质：chunk 同一时刻只属一个 CN；只有属主能释放；不能访问他人 chunk。
- **分配干扰**：FAA 保证一个条目只被一个 CN 领走；非法参数（乱填 qpn 或回传缓冲）最坏只坑自己。
- **非法释放**：MW 组的**第一个 MW 被强制指派给 Free QP**，恶意 CN 拿别人的 MWTable 条目地址去释放时，第一个 UNBIND 会因「MW 不属于它的 Free QP」直接触发 RNIC 错误。其余 UNBIND 由 MN 配置为**跳过 qpn 检查**。
- **非法访问**：type-2 MW 的排他性由硬件保证。
- **DoS**：限制每 CN 可分配的 chunk 数，MN CPU 周期性读 RDMA 硬件计数器执法，超预算就断开其管理 QP。

## 关键证据

平台（§6）：1 MN + 6 CN，InfiniBand 交换机；每节点 2×12 核 Xeon E5-2650 + 100 Gbps ConnectX-5；CN 各 32 GB swap，MN 224 GB DRAM；MN 只用 1 个核（模拟弱 CPU，沿用既有工作），OFED 4.9 / Linux 4.15，THP 关闭。基线：Static-MR（粗粒度）、RPC-MW(type-1)、RPC-MW(type-2)、ODRP。

- **KV 存储（RACE hashing，§6.1.1，图 6）**：24 线程、1 KB value。Static-MR **吞吐最高**（分配请求最少）但回收率为 0。OneSidedMW 4 KB 分配 → 回收 **65.6%**、吞吐只降 **8.73%**；2 KB 分配 → 回收 **81.1%**、吞吐降 **18.4%**。相对 RPC-MW 吞吐高 **2.71 倍**。延迟上 Static-MR 的 P99 最接近，OneSidedMW 只多 10–15 µs；RPC-MW 在 MN CPU 未饱和时 P99 是 OneSidedMW 的 **2.17 倍**，饱和后到 **5.26 倍**。
- **扩展性（§6.1.2，图 7）**：6 CN × 48 线程打满 MN 网卡。RPC-MW 在 4 KB 粒度下只有 Static-MR 峰值吞吐的 **6.0%**；OneSidedMW 在 8 KB/4 KB 粒度下分别是 **80.2%/63.8%**，同时省下 43%/65.6% 的 MN 内存；相对 RPC-MW 吞吐最高 **10.6 倍**、P99 低 **97.7%**。即便给 RPC-MW **不限核数**，也只到 OneSidedMW 峰值的 44.9%——说明瓶颈不只是弱 CPU，还有 RPC 通知路径本身。
- **Swap 系统（Fastswap，§6.2.1，图 8）**：Kmeans 32 GB、Memcached（FB ETC）、PageRank/Betweenness（GAPBS + Twitter，14 GB），6 CN 共享 1 MN，本地内存 50%/25%。OneSidedMW 在 25% 本地内存下额外开销 **≤3.8%**；RPC-MW(type-2) 最多退化 **23.6%**，type-1 最多 12.2%。OneSidedMW 相对 type-1/type-2/ODRP 分别快 **8.7%/19.7%/25.8%**。内存利用率：Static-MR 只有 **34%–56%**，OneSidedMW 等细粒度方案 >90%，即 **1.54–2.38 倍**。作为对照的 Fine-MR(1 MB) 利用率相当但要付 **34.5%** 性能代价。
- **Swap 扩展性（§6.2.2，图 9）**：48 个 Kmeans 任务时，OneSidedMW 比 Static-MR 利用率高 **1.67 倍**、只多 **6.3%** 开销；比 ODRP 快 **32.3%**，比 type-2 快 **21.5%**，比 type-1 快 **10.4%**。
- **微基准（§6.3，图 10）**：分配延迟 1 线程 **10.7 µs**，24 线程高竞争下升到 **22.5 µs**；RPC-MW 在 24 线程下恶化到 **170 µs**。ODRP 分配延迟与 OneSidedMW 相当，但**访问**延迟在 24 线程下是一侧 RDMA 的 **3.2 倍**。开启管理/访问分离后访问延迟降 **10.6%**，回到「无卸载」的水平；QP/MW 分组让同步换入请求平均延迟降 **24.3%**，端到端最多改善 **6.9%**，再叠加分离最多 **7.6%**。

## 隐含假设与批判性分析

1. **最响的数字不是对最强基线的**。摘要「最多 10.6 倍」是对 RPC-MW 说的；对 Static-MR，KV 里 OneSidedMW 只有其峰值吞吐的 **63.8%–80.2%**，swap 里也有 3.8%–6.3% 的额外开销。换句话说，本文买到的是**内存利用率**，付出的代价是吞吐；论文的表述顺序容易让人误读成全面胜出。
2. **两个应用的效率指标口径不一致**。KV 用「deallocation rate」（工作负载结束后 MN 内存被释放的比例），swap 用「运行期平均利用率」。前者是**一个时间点的快照**，无法反映运行过程中的碎片与峰值占用；用一个终态回收率来论证「内存效率提高 65.6%」，比运行期平均利用率要弱得多。
3. **类型-2 MW 的安全论证依赖若干非标准行为**。「执行前改 `qpn` 字段」「释放链对后续 MW **跳过 qpn 检查**」都是在规范边缘操作网卡语义。安全论证把整条信任链压在「MW 组的第一个 MW 被强制指派给 Free QP」这一条上：只要 Free QP 的连接或那个强制指派被绕过，跳过 qpn 检查的 UNBIND 就成了可利用面。论文没有做任何攻击实现或 fuzzing，安全结论是**论证性的**，且强依赖某一代 ConnectX 固件的行为。
4. **规模与形态都很窄**。6 CN + 1 MN、100 Gbps CX-5、MN 224 GB。作者引用「8–16 个 CPU socket 的池化就足以兑现大部分收益」来正当化规模，但现代 DM 部署往往是多 MN、数百 CN、多租户共享；论文没有跨 MN 的分配、没有 MN 侧多核（基线里「不限 CPU」只是作为对照），也没有任何 CXL 形态的讨论——而在 load/store 语义下「一侧 RDMA 原语」这条主线根本不存在。
5. **崩溃处理与网络分区被混为一谈**。用 `owner id` 回收崩溃 CN 的内存，但分区中的 CN 在 MN 看来和崩溃一致。内存被回收并重新绑定给别的 CN 后，原 CN 若恢复并继续访问，就是数据破坏——论文只写了「promptly identify and reclaim」，没有提重连协议、lease/超时策略，也没有测这部分。
6. **DoS 执法粒度粗**。靠 MN CPU 周期性读硬件计数器、超预算断链，本质是事后统计；一个 CN 在一个周期内突发申请大量 chunk 仍会挤占他人。而且这条执法路径恰恰**又把 MN CPU 拉回了控制路径**，与「零 MN CPU 参与」的叙事有张力。
7. **MW 组大小没有敏感性分析**。§4.1 说组大小按应用需求可配置，§5 直接给了 3（swap）和 2（KV），却没有任何「组大小 vs 吞吐/网卡资源」的扫描。考虑到每个 MW 都占 RNIC 片上元数据，而 §3.2 已经证明卸载会消耗硬件资源并拖慢访问，这个参数很可能存在明显的最优点与拐点。
8. **论文自己承认的功能限制**：一个 chunk 同一时刻只能被一个 CN 访问，因此在解耦 KV 里「某个 key 的查询只能来自单个 CN」，作者建议用键空间分区绕开。这条限制会实质影响负载均衡与热点迁移能力，只给了一句展望。

## 关联脉络

- **解耦内存管理谱系**：Static-MR 型粗粒度注册（Fastswap、Infiniswap 一线）、Patronus 的 RPC + MW、ODRP 的全路径卸载、并发的 FineMem（靠 CN 侧可信分配服务 + type-1 MW）与 CoRM；硬件路线则有定制网卡/ASIC 方案。OneSidedMW 的定位是**只用商品 RNIC、只卸载控制路径、坚持 type-2 隔离**，把「安全」当成不可交易的约束而非可调参数。
- **RNIC 卸载谱系**：RedN 证明 RDMA 图灵完备并演示了链式卸载（本文的实现基础）、Hyperloop 用卸载加速复制事务。本文是**第一个把 MW 的 bind/unbind 也做成卸载原语**的工作，跨过了「只能卸载 READ/WRITE 一类基本操作」的门槛。
- **与同批工作的关系**：[[PD3-NSDI26]] 同样把 RNIC/DPU 放在解耦内存的关键位置，但它在**计算侧**做请求预取（消除 miss），本文在**内存侧**做分配与隔离；二者是同一架构的上下两端，天然互补——PD3 决定「拉什么」，OneSidedMW 决定「远端那块内存归谁、怎么安全地给出去」。[[MemChannel-NSDI26]] 处理交换机式 CXL 内存池的传输层与拥塞，是另一条 fabric 路线，可与本文对照看「内存解耦到底该用一侧 RDMA 还是 load/store 语义」。[[Sandook-NSDI26]] 在设备侧治理波动，与本文在资源管理层治理利用率，目标函数不同但都在回答「池化之后的效率损失从哪来」。
- **技术族归属**：归入 [[Disaggregated-Memory]] 与 [[RDMA]] 的交叉，并直接与 [[Memory-Tiering]]（远端内存作为慢层）和 [[Confidential-Computing]]（多租户互不信任下的隔离边界）相邻。最有迁移价值的判据是：**把控制路径卸载、把数据路径留在最快的那条路上**——ODRP 的 3.2 倍访问延迟正是把两者一起卸载的代价。
