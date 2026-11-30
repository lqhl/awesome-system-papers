---
type: paper
title: UniSketch：面向高效通用流扩散度测量的统一 Sketch
full_title: "UniSketch: A Unified Sketch for Efficient General Flow Spread Measurement"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857008.pdf]]"
source_md: "[[3828523.3857008.md]]"
tags: [networking, network-measurement, sketch, programmable-switch, flow-spread]
updated: 2026-11-29
---

# UniSketch：面向高效通用流扩散度测量的统一 Sketch

> **原题**：UniSketch: A Unified Sketch for Efficient General Flow Spread Measurement

## 核心问题与洞察

高速网络测量中，**流扩散度（flow spread / cardinality）**统计每个流关联的去重元素数量（如同一目的 IP 对应的不同源 IP、端口或 URL 数量）。与只需累加计数器的流大小（flow size）测量不同，流扩散度必须在受限的高速内存（如交换机 SRAM）中完成元素去重，算法与硬件实现复杂度显著更高（§1）。

现代网络监控（如 DDoS 检测与突发事件分析）常需对同一批流同时执行四类扩散度衍生任务（§2.1）：
1. **Per-Flow Spread Estimation (PFSE)**：查询任意流在指定时间窗口内的扩散度，要求高内存效率；
2. **$k$-Persistent Spread Estimation (KPSE)**：查询在连续 $t$ 个周期中至少出现在 $k$ 个周期内的去重元素数，要求底层草图保留元素存在性信息并支持跨周期合并；
3. **Super-Spreader Detection (SSD)**：实时输出单周期内扩散度 Top-$k$ 的流，要求数据平面支持 $O(1)$ 在线查询；
4. **Heavy Spread Changer Detection (HSCD)**：识别相邻两个周期之间扩散度变化最大的 Top-$k$ 流。

**现有瓶颈**：为每个任务独立部署单任务 sketch（如 Virtual Bitmap、rSkt、SpreadSketch 等）会造成状态冗余与多倍访存开销；而此前唯一尝试统一多任务的通用方案 `M2D` 基于 Count-Min 风格的 `on-vHLL`，仍需在草图内部对同一元素多次记录，导致吞吐下降与精度恶化，且 HyperLogLog 寄存器结构无法保留位级存在信息，从而不支持 KPSE（§1, §2.3）。

**核心洞察**：UniSketch 提出“**每包仅记录一次**”的统一框架，将面向离线/跨周期精确查询的**可合并位图压缩结构（MV2B）**与面向在线 Top-$k$ 追踪的**Heavy Part**解耦并协同；通过引入 **Virtual Martingale Estimator (VME)** 与重尾自适应去噪机制，在不扫描虚拟位图的前提下以 $O(1)$ 开销完成在线扩散度增量估计（§3.1–§3.4）。

---

## 核心设计

UniSketch 由 **Record-All（MV2B，占 $M_1$ 内存）** 与 **Heavy Part（桶数组 $B$，占 $M_2$ 内存，默认 $M_1:M_2 = 7:3$）** 两部分构成（§3.2，图 1）。每周期结束时导出约数 MB 的快照至控制面归档并重置（如每分钟 5 MB 快照仅占低于 0.1 MB/s 传输带宽、压缩前约 7.2 GB/天，§4.1，图 3）。

### 1. Multi-Virtual 2D Bit Arrays (MV2B)
- **分层虚拟位图池**（§3.3，图 2）：物理结构为 $l$ 层 $\times$ $m$ 列的二维位数组 $M$（默认 $l=16$）。每个流 $f$ 通过 $s$ 个哈希列 $V_f[][j] \equiv M[][H_m(f \oplus R[j]) \bmod m]$ 共享物理位池（默认 $s=128$），使小流未利用空间可被大流复用。
- **单次几何分层编码**：到达元素 $(f, e)$ 仅置位 1 个 bit：层索引 $i = \phi(H_v(f \oplus e))$（前导零个数，对应几何分布概率 $0.5^{i+1}$），列索引 $j = H_m(f \oplus R[H_s(f \oplus e) \bmod s]) \bmod m$。分层编码以 $O(s \times l)$ 位宽压缩覆盖 $O(s \times 2^l)$ 扩散度量程，并保留 bitmap 语义以支撑 KPSE。
- **列连续内存布局**：同一列跨 $l$ 层的比特在内存中连续存放，读取一列仅需 1 次内存访问，使查询整个 $V_f$ 的访存次数从 $s \times l$ 降至 $s$ 次（§3.3）。

### 2. Virtual Martingale Estimator (VME) 与重尾自适应去噪
- **共享草图的在线更新难题**：传统 Martingale 估计器针对单流独立状态，而 MV2B 中各流的虚拟位图彼此重叠，精确计算状态变更概率 $p_f$ 需读取 $s \times l$ 位（§3.4）。
- **轻量概率近似**：VME 利用当前追踪总扩散度 $n = n_f + n_s$（$n_f$ 查自 Heavy Part，未入桶流视为 0；$n_s$ 为共享列噪声）估算工作负载不超过阈值 $\rho = 2.6744$ 的起始层 $\gamma(n, s) = \lceil \log_2 \max\{\frac{n}{\rho s}, 1\} \rceil$（式 1），并在起始层起的 $g$ 层（默认 $g=4$）上通过指数近似计算变更概率（式 2）：
  $$p(n, s, g) = 2^{-(\gamma(n,s)+1)} \sum_{i=0}^{g-1} 2^{-i} e^{-2^{-i}x}, \quad x = \frac{n}{2^{\gamma(n,s)+1}s}$$
  当元素将 $M[i][j]$ 从 0 置 1 且 $i \in [\gamma, \gamma+g-1]$ 时，产生扩散度增量 $\delta = 1/p(n,s,g)$；其余情况 $\delta = 0$（§4.2）。
- **重尾自适应去噪（Heavy-tail Adaptive Denoising）**：维护全局变更概率 $p_M$（初值 $1-2^{-l}$）与平均每 V2B 噪声 $n_s$（初值 0）。每当第 $i$ 层有 bit 从 0 变 1 时更新 $p_M \leftarrow p_M - \frac{2^{-i-1}}{m}$ 与 $n_s \leftarrow n_s + \frac{s}{m} \times \frac{1}{p_M}$（§3.4）。由于超大流最多仅能影响其映射的 $s$ 列（至多使 $p_M$ 下降 $\frac{s}{m}$），该更新天然过滤重尾大流对背景噪声估计的扭曲。

### 3. Heavy Part 更新与每包 $O(1)$ 处理
当 $M[i][j]$ 由 0 置 1 时，计算桶索引 $u = H_{m'}(f) \bmod m'$ 并访问桶 $B[u]$（每桶 $b$ 个槽位，默认 $b=4$，§4.2）：
- **命中**：将 $\delta$ 直接累加至记录值 $B[u].C_f$；
- **未命中且有空槽**：以 $(f, \delta)$ 插入空槽；
- **未命中且桶满**：找出桶内最小值流 $(f_{tmp}, C_{tmp})$，以概率 $\frac{\delta}{C_{tmp}}$ 将其替换为 $(f, C_{tmp})$。
每包至多执行 4 次哈希、2 次访存与常数次算术运算，实现严格 $O(1)$ 更新时间复杂度（§4.2）。

### 4. 可编程交换机（Intel Tofino）数据平面适配
针对硬件受限环境（R1 无浮点/对数/除法/循环，R2 单阶段单次寄存器访问且限 64 B，R3 stage 数量受限），论文设计了三项关键改造（§4.3，图 4–图 7）：
1. **查表与定点移位近似**：用 TCAM LPM 匹配替代前导零计算 $\phi(\cdot)$（图 5），用范围查表替代 $\gamma$ 计算；通过线性拟合 $\delta = \alpha(n_f+n_s)+\beta$ 并将斜率 $\alpha$ 近似为右移位组合（如 $s=128$ 时以 $2^{-7}+2^{-8}$ 近似 0.011），配合 32 位定点数（低 10 位作小数）消除浮点与除法运算。
2. **寄存器拆分与低频 Resubmission**：将多槽位字段拆分为独立寄存器数组（图 6）；需要修改 Heavy Part 的数据包通过重提交（resubmission）回到入口完成二次写回。
3. **并行阶段调度**：将 MV2B 与 Heavy Part 索引计算及读操作合并于同级流水线并行执行（图 7），最终压缩至 12 个 stage 内运行。

### 5. 控制面四任务查询（§4.4）
- **PFSE**：优先读取 Heavy Part 中的 $C_f$；未命中时扫描其 V2B，选定空比例高于 $e^{-\rho}$ 的起始层 $\gamma$，利用 Linear Counting 公式计算 $\hat{n}_f = -n_s + \frac{2^\gamma}{1-2^{-g}}\sum_{i=\gamma}^{\gamma+g-1}(-s\ln V_i)$（式 3），并取 $\min\{n_{tmp}, \hat{n}_f\}$ 输出。
- **KPSE**：读取连续 $t$ 个周期快照中流的 $l$ 层 V2B，逐层调用 KPSE 按位求和算法得到至少在 $k$ 个周期出现的元素数 $n_{f,i,j}$，经几何比例系数缩放聚合（式 4）。
- **SSD / HSCD**：遍历 Heavy Part 桶直接提取单周期 Top-$k$ 超大扩散流，或对比相邻周期快照中候选大流的扩散度差值排序输出 Top-$k$ 剧变流。

---

## 关键证据

### 1. 理论保障（§3.4）
在均匀哈希与 $m \gg s$ 假设下，MV2B 估计器的相对标准差有明确上界：$SD\big[\frac{\hat{n}_f}{n_f}\big] \leq \frac{0.7979}{n_f}\sqrt{\frac{n_f^2}{s} + \frac{2n_f n_M}{m} + \frac{n_M^2 s}{m^2}}$（$n_M$ 为全流总扩散度），且 Heavy Part 的在线 VME 估计具有渐近无偏性。

### 2. 软件全任务对比（§5.1–§5.3）
在 4 个真实数据集（CAIDA-2016: 31.3M 包 / 161K 流；CAIDA-2019: 35.6M 包 / 757K 流；Flickr: 22.6M 边 / 1.69M 流；LiveJournal: 77.4M 边 / 4.86M 流）上，对比通用草图 `M2D`、最小组合基线 `STR`（Virtual Bitmap + SpreadSketch）以及各任务 SOTA 三分空间组合 `COM`（`rSkt` + `SpreadSketch` + `Virtual Bitmap`）：

| 任务 | 指标 | UniSketch 表现与对比结论 | 对应图表 |
|---|---|---|---|
| PFSE | MRE | 0.5–2.5 MB 下比基线低 1 个以上数量级；CAIDA-2016 上比 `STR` 小 16.14–97.90 倍、比 `COM(rSkt)` 小 17.34–62.73 倍、比 `M2D` 小 154.95–479.35 倍 | 图 8 |
| KPSE | MRE | 0.5 MB ($t=5$) 下 `M2D` 不支持；CAIDA-2019 全区间优于 `COM(VB)`，高扩散区间 MRE 降至 0.07（`STR` 为 0.30、`COM(VB)` 为 0.45） | 图 9 |
| SSD | $F_1$-Score | CAIDA-2019 ($M=2$ MB, $k=100\text{–}500$) 保持 97.20%–94.43%（`STR` 91.09%–65.61%，`COM(SS)` 84.16%–44.31%，`M2D` 1.00%–6.02%） | 图 10–11 |
| HSCD | $F_1$-Score | CAIDA-2016 (0.5–2.5 MB, $k=300$) 达 64.85%–79.86%（`STR` 9.53%–58.08%，`COM(SS)` 11.66%–39.90%，`M2D` 17.97%–25.22%） | 图 12 |
| 吞吐 | Mips | 凭借每包 $O(1)$ 更新，插入速度比所有基线提升 **1.86× 至 13.67×** | 图 13 |

### 3. Intel Tofino 硬件原型验证（§5.5，表 1–表 2）
在 3.2 Tbps Intel Tofino 交换机上使用 CAIDA-2016（$M = 500\text{–}800$ KB、受限参数 $g=1, b=2$）测试：
- **极低重提交开销**：Resubmission Ratio 仅为 **0.0244%–0.0323%**，吞吐损失低于 0.04%（理论峰值由 2980 Mips 仅降至 2978.81 Mips，约软件实测吞吐的 47.18×）。
- **可控资源占用**：800 KB 内存配置共使用 12 个流水线 stage，整体占用 5.0% SRAM（分布于 6 个 stage，最高单 stage 47.5%）、2.4% TCAM、6.6% Hash Bit、6.3% VLIW 与 12.0% Gateway。
- **软硬件精度对齐**：PFSE 与 SSD 精度接近同参数软件版，KPSE 因未改动 MV2B 读写语义而与软件版完全一致。

---

## 隐含假设与批判性分析

1. **受限硬件参数下多任务精度出现显著分化**：表 1 显示在 Tofino 资源受限配置（$g=1, b=2$）下，HW 版 HSCD 的 $F_1$-Score 仅为 0.4000–0.5446（低于 §5.2 软件版 $g=4, b=4$ 时的 64.85%–79.86%），说明重变检测任务对桶槽位数量 $b$ 与参与估测层数 $g$ 较为敏感，硬件资源紧张时仍需在 stage 深度与复杂任务精度间妥协（§5.4–§5.5）。
2. **近似假设与未入桶小流的线性传播误差**：VME 依赖“未入 Heavy Part 的流当前扩散度 $n_f = 0$”、“噪声在 $m$ 列上随机均匀分布（$m \gg s$）”以及硬件端 $\delta = \alpha(n_f+n_s)+\beta$ 线性拟合（§3.4, §4.3）。在极端突发流量或哈希冲突高度倾斜的场景下，这些近似可能放大在线替换误差。
3. **重提交率报告为周期均值且局限于单点测量**：尽管平均 Resubmission Ratio 低于 0.04%，但在周期初位图全零、大量新元素集中触发 $0 \to 1$ 跳变的瞬态阶段，重提交压力可能高于周期均值；此外，§4.4 明确指出当前理论推导与硬件评测均局限于单交换机场景，多点全网空间聚合尚属未来工作。
4. **正文未包含完整证明与敏感度细节**：渐近无偏性与相对标准差上界的完整数学推导、算法伪代码及 §5.4 完整参数敏感度曲线均外置在 GitHub 补充材料中。

---

## 关联脉络

- **核心概念**：[[Flow-Spread-Measurement]] · [[Sketch-Data-Structures]] · [[Martingale-Estimation]] · [[Programmable-Switches]]
- **相关系统与平台**：[[UniSketch]] · [[Intel-Tofino]] · [[M2D]] · [[SpreadSketch]] · [[rSkt]]
- **评测数据集**：[[CAIDA]] · [[Flickr]] · [[LiveJournal]]
