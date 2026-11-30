---
type: paper
title: MoonBright：把页表构建搬到 GPU、用"新地址"消除 TLB 同步的显存分配器
full_title: "MoonBright: A GPU Memory Allocator with Device-Side Page Table Materialization and Deferred TLB Coherence"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-zhang-yangyu.pdf]]"
source_md: "[[osdi26-zhang-yangyu.md]]"
tags: [gpu-memory-management, virtual-memory, tlb-coherence, allocator, fragmentation]
updated: 2026-11-30
---

# MoonBright：把页表构建搬到 GPU、用"新地址"消除 TLB 同步的显存分配器

> **原题**：MoonBright: A GPU Memory Allocator with Device-Side Page Table Materialization and Deferred TLB Coherence

## 核心问题与洞察

B200 级别的 GPU 已进入千 TFLOPS 量级，许多 kernel 只需几微秒就跑完，于是**CPU 侧的分配控制路径被推到关键路径上**（§1）。问题的根源不是某个 API 实现得不好，而是 GPU 虚拟内存的控制面仍完全由 CPU 掌握：权威页表在 host，分配/释放/重映射都要过驱动串行化后再传播到 GPU 侧副本，映射变更还要由 host 发起 TLB shootdown。作者把 `cudaMalloc` 的延迟拆成四段（表 2，A100，128 MB 分配约 **1 ms**）：逻辑簿记、物理页获取、**页表构建与传输**、TLB flush；其中页表构建与传输在评测的各尺寸下占 **80%–99%**。关键观察是：编码上千条独立叶子 PTE 本身是完全数据并行的任务，却被驱动的顺序循环串行化了。

三条既有路线各缺一角（表 1）：
- `cudaMalloc` / `cudaMallocAsync` / 框架池（TensorFlow BFC、PyTorch caching allocator）：靠复用池化块降低延迟，但**无法改页表**，因此无法消除外部碎片；一旦池出现空洞，只能继续扩张 reserved 内存。
- CUDA/HIP VMM：能任意重映射物理页，但每次 `cuMemMap`/`cuMemSetAccess` 都走 host 驱动 + 保守全局 TLB flush，映射延迟比 kernel 执行高约三个数量级。GMLake 能用 VMM 做“虚拟内存拼接”消碎片，但受制于这个延迟，只能采用 512 MB 这种粗粒度，留下残余 slack。
- vAttention：用 VMM 重映射承载 KV cache，但只是**用调度把延迟藏起来**，根因未动。

**两条洞察**（§2.2）：
1. **页表应驻留设备并被设备写**。一旦 host 只提供物理帧列表，PTE 生成就退化为对独立页的数据并行操作，可以直接用 GPU 的 TB/s 级带宽批量刷写。表 2 中 128 MB 的页表更新因此从毫秒级降到 **32 µs**。
2. **GPU 需要的 TLB 一致性事件远少于 CPU**。CPU 频繁改写已有地址空间（上下文切换、权限变更），而 GPU 负载以“分配新内存”为主。只要保证新映射拿到的是**从未用过的虚拟地址**（Always-Fresh VA），就不可能存在同地址的陈旧 TLB 项，于是常见路径可以**完全跳过 flush**——把一次全局 shootdown 换成一次注定发生的 TLB miss（首次访问）。

## 核心设计

整体是 driver 层 + runtime 层两层结构（图 1）。driver 层暴露底层原语，runtime 层把它们编排成 `Malloc` / `MallocAsync` / VMM 风格 API，对 CUDA/HIP 应用与 PyTorch 透明（§3）。

### 1. 线性化页表视图（Bootstrap，§3.1，图 2）

CUDA context 创建时执行：取得多级页表（PD3→PD2→PD1→PT）所在物理页，把它们映射到一段连续的虚拟区间 `VA(gPGT)`，于是 GPU kernel 可以把页表当成**扁平数组** `gPGT[va_idx]` 读写，CPU 也能用 `Base + VPN × sizeof(PTE)` 纯算术定位任意 PTE，无需 PCIe 往返回读状态。

### 2. 五个可组合原语（§3.1）

| 原语 | 职责 | 关键性质 |
|---|---|---|
| `alloc_va` | CPU 侧红黑树管理 VA 布局与 valid/free 元数据 | 纯逻辑操作，不碰物理资源 |
| `alloc_pfn` | 向 GSP / HIP buddy 申请物理帧，附带 Allocation Layout State | 不要求物理连续 |
| `pgt_create` | 补齐稀疏的页目录层级，用 kernel 安装目录指针 | 结构性实例化 |
| `pte_pop` | **核心**：把 PFN 缓冲 + 权限位合成 PTE 并写入 `gPGT` | 单 kernel，满带宽并行 |
| `tlb_flush` | 仅在可能产生同 VA 陈旧项时触发（unmap／改权限／重映射） | 引入 GPU 全局同步点 |

`pte_pop` 是整套设计的关键（图 3）：PFN 源缓冲与 `gPGT` 目标都在显存内，所以它变成一次纯粹的设备内数据搬运——线程读 PFN、位运算拼出带读写权限的 PTE、写目标槽位。因为它是**普通 CUDA kernel**，天然服从 stream 语义，可以和相邻计算 kernel 做依赖跟踪甚至重叠执行。这一点直接补上了 CUDA “Map 与 SetAccess 分离”带来的驱动 trap 问题。

### 3. Always-Fresh VA：把 shootdown 换成冷 miss（§3.2.2）

不变量：新装上的映射绝不复用可能被缓存过有效同址翻译的 VA；对全新 VA 而言不存在陈旧项，硬件预取器缓存的**负项**只记录“无映射”，无法把访问重定向到旧物理帧，因此不破坏正确性。

VA 空间预算用 Robson 最坏情况界 `M(1 + 1/log n)` 保守估计：80 GB 显存、2 MB 页 ⇒ 约 **693 GB**；因 NVIDIA 预取对齐需要 32 MB padding，乘 16 后约 **11 TB**，仍在 128 TB 用户态 VA 内。epoch 用尽时进入慢路径：等待引用旧 epoch 的 GPU 工作收敛 → 一次全局 TLB 失效 → 开新 epoch。

### 4. 三层分配器与“免搬数据的碎片整理”（§3.2.2）

- **快路径**：用户态 BFC（Best-Fit + Coalescing）缓存，命中不出用户态；
- **慢路径**：`alloc_va` → `alloc_pfn` → `pgt_create` → `pte_pop`，按需补齐；
- **Defragmentation**：当池内没有连续空闲块但碎片物理页总量足够时，直接分配一段新的连续 VA 并把不连续的物理页贴上去——**逻辑连续化，零数据搬移、零 flush**（fresh VA 路径）。
- **VA 环 + 延迟回收**：释放时把 VA 隔离（quarantine）而不是立刻归还，到环回绕的 recycle epoch 才做一次批量 `tlb_flush`，把同步成本摊到大量分配上。
- **`MemMapAsync`** 还支持把多个 VA 区间映射到同一批物理页做零拷贝别名，作者点出这在 prefix sharing 与 beam search 状态分叉上有用（§3.2.4）。

## 关键证据

实现 **≈14.1 KLoC**，基于 NVIDIA 开源内核模块 560.35.03 与 ROCm 6.4.0；NVIDIA A100 / H100 与 AMD MI210（§4、§5.1）。

- **映射延迟（图 4）**：单页 2 MB 新映射从 CUDA VMM 的 **≈45 µs** 降到 **2.6 µs**（此时只用 1 个 GPU 线程调 1 条 PTE，延迟由固定设备侧开销主导）；2 GB 新映射从 **36 ms** 降到 **14 µs**，超过 **2,500×**。reserve 与 create 因仍在同一条驱动关键路径（红黑树、GSP 调用）上与 VMM 持平——这是诚实的负面结果。
- **多卡扩展（图 5）**：同一节点并发映射 2 GB 时，CUDA VMM 随 GPU 数线性恶化（1 卡 36 ms → 2 卡 86 ms → 4 卡 180 ms），MoonBright 基本恒定，4 卡下达 **12,700×**；原因在于 MoonBright 每卡本地并行执行，而 VMM 每条映射都要重复驱动与内核的 lock/unlock。
- **泛化分配性能（图 6）**：CUDA Samples + ROCm Samples + HeCBench 共 **1,013** 个用例（HeCBench 占 864），拦截所有 `cudaMalloc`/`hipMalloc`；NVIDIA 上峰值降 **99.3%**、平均 **76.5%**，AMD 上峰值 **98.3%**、平均 **60.3%**，且分配越密集收益越大。
- **训练碎片（图 7，4×A100）**：Memory Efficiency（`M_alloc/M_reserved`）上 DenseNet 从 **57.6% → 97.7%**；GPT-2、Llama-2-7B、Qwen1.5-MoE 均保持 ≥**96.1%**；最动态的 Qwen1.5-MoE Z+O+R 组合下 PyTorch 掉到 **72.8%**，MoonBright 达 **97.8%**；GMLake 用 512 MB 粒度仍有残余 slack。
- **LLM 推理（图 8，单 A100）**：长上下文（192K）时计算占比已达 85%，MoonBright 仅快约 **5%**；但前缀缓存场景把瓶颈推到映射上，TTFT 在 Llama-2-7B 上最多低 **8.2×**、Llama-3-8B 上 **2.9×**——差距来自 GQA 让 KV head 更少、需要重映射的块更少。
- **Beam search（图 9）**：对比 vLLM（每次 fork 在 CPU 上 deepcopy block 元数据），beam width 2/4 时每请求分别有 **452/780** 次 fork；batch 128 时 MoonBright 吞吐高 **2.5×**（w=2）与 **3.6×**（w=4）。
- **两处 NVIDIA 私有硬件行为（§5.4）**：GSP 物理帧分配在 **约 512 MB** 处有延迟悬崖，MoonBright 因不要求物理连续而把大请求拆小绕过；TLB 预取窗口为 **32 MB**，新 VA 落在窗口内会引发可重放 fault（首访 >40k cycles），拉开到 32 MB 后降到约 **1.2k cycles**，故 VA 按 32 MB 对齐，fault 延迟降低 **40.2×**。
- **Always-Fresh 代价核算（图 12）**：A100 上 TLB 命中 **533 cycles**，强制 miss 走到有效 PTE 为 **1,489 cycles**，仅多 **956 cycles**；而驱动保守 flush 路径需 **26.8 µs**（硬件 flush 本身 6.3 µs，其余是 host–device 同步）。epoch 用尽时的批量 flush 是微秒级；256 GB epoch 压平只需 <2 MB 页表内存，1 TB epoch 约 8 MB（图 13）。

## 隐含假设与批判性分析

1. **“特权状态暴露给设备代码”是整个设计的安全代价，论文把它明确推到 future work**。§6 自述只面向可信单租户环境，恶意 kernel 可以滥用页表视图改写任意映射；MPS 不能防（它面向协作而非隔离），只能靠 MIG 的硬件分区收窄影响，KASLR 式随机化“不是安全边界”。这意味着 MoonBright 在公有云多租户 GPU 上是不可直接部署的——而这恰恰是碎片问题最严重的场景（长时间运行、多框架、弹性租户）。它解决了一个运营痛点，却引入了一个部署前提。
2. **Always-Fresh 的 VA 消耗速率是隐藏瓶颈**。每个新映射单调推进 VA frontier，只有 epoch 边界才回收；论文用“cache-defeating”合成负载验证了 VA 有界（图 13），但只给了 256 GB 阈值下的一张图，没有给出**真实负载下的 VA 消耗速率**和 epoch wrap 频率。若某框架做出“高频小块分配 + 长生命周期”的组合（典型的推理服务中 per-request KV 分页），wrap 会变频繁，每次 wrap 都要等 GPU 静止——这正好退回到它想消灭的 stop-the-world。作者没有报告 wrap 停顿的绝对时长。
3. **收益高度依赖“重映射强度”，而多数主流负载重映射并不密集**。长上下文场景只有约 5% 提升（图 8 左侧），作者自己也承认计算占 85%。真正的大收益（8.2×、2.5–3.6×）都出现在**前缀缓存 / beam search / 碎片整理**这类映射密集路径上。换句话说，MoonBright 是把一类原本“慢到不能用”的机制变得可用，而不是普遍加速显存分配——这对系统设计者的启示是“VMM 重新成为选项”，而非“分配不再是瓶颈”。
4. **8.2× 与 2.9× 的差异暴露了收益模型的脆弱性**。作者把它归因于 GQA 减少 KV head，但这也说明收益与模型结构、块数量强耦合；换成 MLA、跨层共享 KV 或更激进的前缀复用（如 [[CacheBlend]] 式的非前缀复用）时，重映射次数会呈现完全不同的量级，8.2× 不可外推。
5. **依赖厂商未文档化的硬件行为，可移植性有实质风险**。32 MB 预取窗口与 512 MB GSP 悬崖都来自黑盒观测，作者明说 GSP 固件未公开、无法确认根因；ROCm 后端恰好不需要这两条启发式。若未来驱动改变预取宽度或页表布局（尤其 Blackwell 之后的保密计算模式、CC 下的加密页表），这两条“只是标定后端参数”的假设可能直接失效，而 `gPGT` 这种“把页表当数组”的做法对页表格式的依赖比 VMM API 深得多。
6. **未做端到端训练吞吐的对照**。§5.3.1 只报 Memory Efficiency 与“保持端到端训练性能”，但没给 steps/s 数字；碎片整理的收益最终应体现为**可用更大 batch** 或**减少 OOM 重试**，论文用 batch size sweep 到 OOM 间接表达，缺少与 GMLake 在同 batch 下的吞吐直接对比。

## 关联脉络

- **被直接取代/对比的机制**：CUDA VMM（`cuMemAddressReserve`/`cuMemCreate`/`cuMemMap`/`cuMemSetAccess`）、`cudaMalloc`、`cudaMallocAsync`；框架池 TensorFlow BFC 与 PyTorch caching allocator；VMM 拼接类系统 GMLake（ASPLOS'24）、PyTorch expandable segments、STAlloc（时空规划）、vAttention（KV cache 重映射）。
- **上层受益者**：[[vLLM]] 的 PagedAttention 走的是软件分页（block table + 专用 kernel），MoonBright 主张回到硬件 MMU 的虚拟连续性，两者在长上下文与前缀缓存场景形成直接路线竞争；[[Prefix-Caching]] 与 [[KV-Cache]] 管理（Mooncake、CacheGen、Pensieve、DroidSpeak）都在 MoonBright 之上做策略。beam search 的状态 fork 属于同一类“写时复制”语义，`MemMapAsync` 的零拷贝别名是其天然实现。
- **与 [[GPU-Memory-Management]] 的关系**：这一页的经典问题是“显存不够怎么换出/共享”，MoonBright 提出的是更底层的一问——“分配本身为什么这么慢”，答案是把控制面数据面化。它与 UVM 互补（UVM 走 fault 驱动做透明共享，MoonBright 走主动安装映射做低延迟设备驻留）。
- **同批次对照**：[[CoPilotIO-OSDI26]] 同样针对“GPU 显存不足 → 必须依赖外部资源”的处境，但走的是 I/O 通路（把 CQ 轮询交给 CPU）而非页表通路；[[Nixie-OSDI26]] 在消费级 GPU 上做时间复用，其上下文切换同样要面对 TLB/页表一致性成本，可与本文的 Deferred Coherence 对照阅读；[[DirectKV-OSDI26]]、[[ECHO-OSDI26]] 的 KV 零拷贝/无缓冲卸载在数据布局上依赖连续的虚拟地址，正是 MoonBright 能低成本提供的原语。
