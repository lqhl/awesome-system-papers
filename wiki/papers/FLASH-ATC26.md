---
type: paper
title: FLASH：面向机密 GPU 的故障驱动可认证安全混合密钥检查点系统
full_title: "FLASH: Fault-Led, Attested, Secure Hybrid-Key Checkpoint for Confidential GPU"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857076.pdf]]"
source_md: "[[3828523.3857076.md]]"
tags: [confidential-computing, gpu-checkpoint, tee, llm-serving, uvm]
updated: 2026-11-29
---

# FLASH：面向机密 GPU 的故障驱动可认证安全混合密钥检查点系统

> **原题**：FLASH: Fault-Led, Attested, Secure Hybrid-Key Checkpoint for Confidential GPU

## 核心问题与洞察

随着 GPU 机密计算（Confidential Computing，如 Intel TDX / AMD SEV-SNP 搭配 NVIDIA Hopper H100 / Blackwell B200 GPU TEE）被用于保护生产环境 LLM 推理中的模型权重与用户数据，长周期运行（尤其是累积大量 KV cache 的 Agentic 推理会话）的高可用与容错成为紧迫需求（§1）。然而，在 GPU CC 威胁模型下，云厂商和 Hypervisor 不可信，既无法直接读取或快照 GPU 显存，也明确声明不支持机密 GPU VM 的备份与热迁移。同时，在机密 GPU 上构建检查点/恢复（Checkpoint/Restore，C/R）面临两重结构性瓶颈（§4）：

1. **PCIe 加密路径的 5.5× 带宽惩罚与双重加解密开销（§4.1，表 1）**：由于 CPU–GPU 间的 PCIe 总线不可信，任何离开 GPU HBM 的数据都必须先由 GPU Copy Engine（CE）在 Compute Protected Region（CPR）内部使用 SPDM 会话密钥 $K_{D2H}$ 进行 AES-GCM 加密，再通过非受保护的 bounce buffer 完成 push-pull 传输，最后在 CVM 内解密。实测 H100 PCIe 开启 TDX CC 后，无论是同步还是异步 `cudaMemcpy`，H2D/D2H 带宽均从 Legacy 模式的 40.88 / 40.81 GB/s 暴跌至 7.31 / 7.37 GB/s（约 5.5× 下降），其中 AES-GCM 加解密占 49.6%、bounce buffer 拷贝占 30.6%，合计 80.2% 开销位于主机侧。一次 stop-the-world 全量转储（80 GB HBM）需停顿 10.9 s；基线安全 C/R 模型（§3，图 2）还需在 CPU 侧将 $K_{D2H}$ 密文解密后再用检查点密钥 $K_{CKPT}$ 重新加密落盘，引入冗余密码学开销。
2. **传统脏页追踪粒度与 LLM 推理特征不匹配（§4.2，图 3）**：LLM 推理实际脏数据写速率较低（≤ 1 GB/s），但 GPU 缺乏硬件脏位（dirty bit）。现有基于缓冲区的追踪（如 [[PhoenixOS-SOSP25|PhoenixOS]]）只要内核传入可变指针便标记整个预分配 KV cache 缓冲区，导致平均脏速率虚高至 2.8 GB/s（并发拷贝窗口内几乎全量变脏，停顿仍达 11.3 s）；而基于离线 PTX 静态分析的字节级追踪（如 GCR）依赖特定内核实现，遇到运行时编译或间接寻址即退化为缓冲区粒度，且其采用的增量检查点（incremental checkpoint）会导致停顿时间随检查点间隔拉长而逼近全量拷贝。

**核心洞察**：一方面，并发检查点（concurrent checkpoint）的 stop-and-copy 停顿仅取决于脏数据速率与 D2H 带宽，而不随检查点间隔增长；另一方面，驱动层本就通过 bounce buffer 接收已经由 GPU 硬件加密的 $K_{D2H}$ 密文，且 GPU 内存管理单元（GMMU）借助 Unified Virtual Memory（UVM）原生支持基于写保护的缺页拦截。因此，只要在**检查点路径直接保留 $K_{D2H}$ 密文**，并在 **UVM 驱动边界以写错误（write-fault）追踪 2 MB 脏页**，即可在不修改上层推理框架源码或离线分析 PTX 的前提下，将加密路径与脏追踪同时与硬件隔离边界对齐（§4.3）。

## 核心设计

FLASH 围绕“混合密钥封装、UVM 写错误追踪、静态分配剔除”三项机制重构了面向 GPU CC 的并发 C/R 流水线（§5.1，约 2,876 行 NVIDIA 开源驱动修改，配套应用层 `LD_PRELOAD` 拦截库）：

1. **混合密钥检查点与异步流水线（Hybrid-Key Checkpoint，§5.2，图 4）**：
   - **免除热路径二次加解密**：通过自定义 NVIDIA 驱动 IOCTL 直接从 bounce buffer 提取已由 GPU CE 加密的 $K_{D2H}$ 密文及其 AES-GCM 元数据（每页对应的硬件递增 IV 计数器与认证标签），原封不动写入检查点镜像；仅 CPU 侧状态（进程状态、框架元数据）及被封装的源端 $K_{D2H}$ 本身使用 $K_{CKPT}$ 加密（$K_{CKPT}$ 通过双向认证信道托管至第三方可信 Remote Attestation Service，即 RAS）。
   - **异步生产者–消费者架构**：消除 CPU 侧加解密后，瓶颈转移至存储落盘。FLASH 将其拆分为高优先级生产者线程（通过 IOCTL 批量拉取 $K_{D2H}$ 密文与元数据入环形缓冲区）和多线程消费者池（并发序列化流式写入存储），避免存储 I/O 反压阻塞 PCIe 数据面。
   - **跨生命周期安全保障（§3，§6）**：每次检查点在 CVM 私密内存中递增单调计数器 `ctr`，结合全局认证清单 $M$（记录每页 VRAM 偏移、IV、$K_{D2H}$ 轮次及标签）的哈希生成由 TDX 硬件根信任（RoT）签名的报告 $\text{Report} = ctr \parallel H(M) \parallel H(CVM_{id}) \parallel ts$（式 1）并提交 RAS，防御篡改、跨间隔拼接与回滚重放攻击；每次恢复生成新 $K_{CKPT}$ 确保 $(key, IV)$ 唯一性。恢复时才在离线非关键路径解封 $K_{D2H}$、解密 GPU 页并通过 `cudaMemcpy` 经目标端 $K_{H2D}$ 重新注入显存（§7.4）。

2. **基于 UVM 写错误的细粒度脏页追踪（§5.3，图 5）**：
   - **零源码改动的 UVM 接管**：通过 `LD_PRELOAD` 将应用层的 `cudaMalloc` 拦截替换为 `cudaMallocManaged`，并立即调用 `cudaMemPrefetchAsync` 将分配页预取驻留至 GPU HBM，既避免内核启动时产生昂贵的页迁移缺页，又将全部显存纳入 UVM 页权限管理。
   - **并发拷贝–停顿拷贝追踪流程**：检查点启动时将受管页设为只读（Read-Only，RO）并启动异步 IOCTL 并发拷贝；窗口期内的任意 CUDA 内核写操作在提交前被 GPU MMU 拦截为写错误，UVM 驱动将其记入脏位图并恢复为读写（RW）权限，此后该页在当前窗口内不再触发缺页；当应用运行至原生 `cudaDeviceSynchronize` 静默点时进入 stop-and-copy 阶段，仅通过单次多区域聚合 IOCTL 拷贝脏位图标记的增量页面，随后全部恢复 RW。
   - **抑制缺页放大（Fault Amplification）**：若按 4 KB 追踪会产生海量缺页风暴，而原生 UVM 需 512 个连续 4 KB 页同时缺页才会合并为 2 MB。FLASH 在某 2 MB 区域首次发生 4 KB 写错误时**主动将其升级为单个 2 MB 页错误**（将最多 512 次缺页摊销为 1 次，单次往返延迟约 25 µs），虽相比字节级追踪引入约 1.9× 的过标记，但高度契合 [[vLLM]] [[PagedAttention]] 连续分配与顺序写块的特性，且仅在并发拷贝窗口期开启追踪。

3. **静态分配分类（Static Allocation Classification，§5.4）**：
   - 推理期间模型权重在加载后永不写入。FLASH 初始将全部页标记为静态候选页，一旦某页在脏位图中出现即永久晋升为动态页，数轮检查点后迅速收敛。
   - 静态页仅在首次检查点以 $K_{D2H}$ 密文捕获一次，后续并发拷贝与 stop-and-copy 均跳过这些页以大幅缩短拷贝窗口。为保证正确性，静态页在追踪窗口结束后**保持 RO 权限不恢复 RW**，持续接受全生命周期写监控——一旦意外被写立即触发写错误并晋升为动态页，在下次检查点捕获；恢复时先加载静态区再覆盖动态区，并由框架接口重新注入保存的 block table 与请求元数据。

## 关键证据

作者在搭载 1× NVIDIA H100 PCIe（CC 模式）与 Intel Xeon Gold 6548Y+（TDX 开启）的服务器上，基于 CUDA 12.4、驱动 550.163.01 与 vLLM v0.8.5（`AsyncLLMEngine` 泊松到达负载）评估了 Llama-3.2-1B、Qwen-2.5-7B（GQA）与 Llama-2-13B（MHA）在短上下文高并发 Chatbot 与长上下文 Reasoning 负载下的表现（§7.1，表 2–3）：

- **检查点停顿延迟与吞吐（§7.2，图 6–7，表 4）**：
  - **stop-and-copy 停顿大幅降低**：FLASH 平均 stop-and-copy 延迟为 **1.2 s**（Llama-1B / Qwen-7B / Llama-13B 平均脏数据量分别为 12.0 / 11.1 / 9.6 GB），相比复现的 PhOS（平均 11.3 s，拷贝 62.7 / 52.0 / 42.1 GB）降低 **9.4×**，相比 1 分钟间隔的 GCR（Llama-1B 13.0 s / 37.5 GB、Qwen-7B 11.3 s / 28.4 GB、Llama-13B 5.8 s / 24.2 GB）降低 **7.8×**。GCR 在 GQA 模型（Llama-1B / Qwen-7B）上因小块 KV cache 分散导致 `cudaMemcpy` 有效带宽跌至 2.75 GB/s，3–5 分钟间隔下更是逼近全量拷贝（最高 16.0 s / 58.0 GB）。
  - **三重收益拆解**：相较 PhOS，自定义多区域聚合 IOCTL 将有效 D2H 带宽从 4.2 GB/s 提升至 **8.9 GB/s**（约 2×），2 MB 页追踪将脏速率降低 3.6×，追踪窗口缩短 1.3×（比 GCR 1M 缩短 4.7×）。在 Llama-1B 上，FLASH 仅占总运行时间的 2.1% 停顿比例（GCR 在不同间隔下恒定占 22%）。
  - **原生同步对齐表现**：因不强行插入同步点，并发拷贝阶段平均占整个追踪窗口的 43.2%；在同步点与拷贝完成自然对齐的 Qwen-7B Reasoning 负载中（占比达 86%），FLASH 的 stop-and-copy 延迟可进一步降至平均 0.58 s（最优仅 0.66 s / 6.73 GB）。
- **对在线推理延迟（TTFT / TBT）的影响（§7.3，表 5–6）**：
  - **UVM 分配器替换零开销**：`Baseline (UVM)` 相对无检查点 `Baseline` 在 TTFT 与 TBT 上的差异均在约 1 ms 的运行波动范围内（Llama-13B 平均 TBT 均为 54.5 ms）。
  - **Reasoning 负载（60 s 高压间隔，表 5）**：在 Llama-1B 上，FLASH 消除极端长尾，P99 TTFT 为 75.8 ms（仅高出 P95 的 70.1 ms 约 8%，Mean/P95 为 1.05），远优于发生灾难性长尾爆炸的 PhOS（P99 达 14,364.9 ms，高出 189×）和 GCR（P99 达 6,385.6 ms，高出 84×）；在稳态裕度充足的 Qwen-7B 上，FLASH 表现出 14 ms 的固有追踪 P95 TTFT 开销（65.3 ms 对比基线 51.5 ms，占 100 ms SLO 的 13.8%）；各模型 P95 TBT 均稳定增加约 6–8 ms。
  - **Chatbot 负载与“计算缓冲（Compute Cushion）”效应（表 6）**：Qwen-7B 与 Llama-13B 因致密矩阵乘法耗时较长，具备足够的计算缓冲吸收写错误开销（Qwen-7B P95 TTFT 91.1 ms 对比基线 74.6 ms，显著优于 PhOS 的 160.8 ms 与 GCR 的 135.1 ms；Llama-13B 为 100.2 ms 对比 PhOS 的 8,094.4 ms）；但极轻量级的 Llama-1B 在 30 RPS 短文本且 60 s 高频检查点下缺乏计算缓冲，所有系统均出现高延迟（FLASH P95 TTFT 13,314.8 ms，PhOS 6,630.6 ms，GCR 8,549.0 ms），25 µs 写错误与 TLB 失效开销直接暴露于关键路径。
- **恢复开销与最优周期分析（§7.4–§7.5）**：全量恢复（约 66–67 GB）在非关键路径耗时 18.7 s（Llama-1B）、17.1 s（Qwen-7B）和 18.1 s（Llama-13B）。按 Young–Daly 最优检查点公式 $\sqrt{2CM}$，在 MTBF $M = 3$ 天时，FLASH（$C = 1.1$ s）最优检查点周期为 12 分钟，时间浪费仅 0.29%，相比 PhOS（40 分钟 / 0.93%）减少 3.2×。

## 隐含假设与批判性分析

- **硬件演进（Trusted I/O）对核心优化的生命周期影响（§8）**：混合密钥检查点精准针对 Hopper H100 等基于软件 bounce buffer 传输的现役 GPU TEE。在支持 Trusted I/O（如 Intel TDX Connect、AMD SEV-TIO 与 NVIDIA Blackwell TEE-I/O）的新一代平台上，设备通过 PCIe 链路内联硬件加密直接 DMA 写入 CVM 私密内存，CPU 侧不再存在 bounce buffer 密文，混合密钥优化将随之失去作用空间（不过 UVM 2 MB 页追踪与静态分配分类依然有效）。
- **单卡边界与恢复重放局限**：论文当前仅评估单卡场景（§3，§8）；多卡机密并行中的 NVLink 对等写入会绕过目标卡 GMMU，因此只能保守将 peer-mapped 与 IPC 导出页排除出静态集合。此外，控制流状态在 CC 模式下不可抓取（`cuda-checkpoint` 不可用），恢复时需重启推理框架并重新注入 KV cache block table 与请求元数据（§2.1，§5.4），这意味着其仍保留了少量框架耦合，且全量恢复受限于 H2D 加密带宽需近 19 s。
- **小模型高并发下的追踪开销与侧信道残留**：正如表 6 所示，在缺乏计算缓冲的小参数模型高 RPS 场景下，2 MB 写错误追踪与权限切换仍会在窗口期推高 TTFT 延迟；此外，检查点体积与增量分布仍会向不可信宿主机暴露粗粒度的脏工作集大小与静/动态内存布局侧信道（§6.3），且新增的驱动 IOCTL 与特权检查点代理扩大了 CVM 内的可信计算基（TCB，§6.4）。

## 关联脉络

- **GPU 检查点/恢复演进**：早期 stop-the-world 方案（CheCUDA、CRAC、NVIDIA `cuda-checkpoint`、CRIUgpu）在 GPU CC 下不可用或受 5.5× 带宽惩罚导致停顿长达 11 s；[[PhoenixOS-SOSP25|PhoenixOS]] 引入基于 API 追踪与 COW 的并发检查点，GCR（FAST 26）引入基于 PTX 阴影执行的字节级增量检查点，FLASH 则针对机密计算场景填补了加密语义与驱动层页追踪的空白。
- **机密计算与状态连续性**：建立在 [[Intel-TDX]]、[[NVIDIA-Confidential-Computing]]（SPDM、CPR、Copy Engine AES-GCM）及 TEE 状态连续性与抗回滚机制（Memoir、[[ROTE-USENIXSec17|ROTE]]）之上，并与针对 GPU TEE 协同训练的 GPU Travelling（CCS 25）及机密 IO 演进方向（[[Trusted-IO]]）形成对比与衔接。
- **LLM 推理与驱动层内存拦截**：利用了 [[vLLM]] / [[PagedAttention]] 的连续 KV cache 池分配特性来控制 2 MB 过标记代价，在通过拦截 CUDA 分配接口与修改开源 UVM 驱动提供透明系统能力方面，与同会议面向显存去重的 [[gKSM-ATC26]] 异曲同工。
