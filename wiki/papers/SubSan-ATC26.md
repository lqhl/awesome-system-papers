---
type: paper
title: SubSan：基于减法校验的高效内存错误检测
full_title: "SubSan: Efficient Memory Error Detection via Subtraction Checks"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857103.pdf]]"
source_md: "[[3828523.3857103.md]]"
tags: [sanitizer, memory-safety, tagged-pointer, hw-assisted-security, fuzzing]
updated: 2026-11-29
---

# SubSan：基于减法校验的高效内存错误检测

> **原题**：SubSan: Efficient Memory Error Detection via Subtraction Checks

## 核心问题与洞察

C/C++ 程序的内存安全漏洞长期占主流软件严重安全缺陷的约 70%，内存 Sanitizer 的运行时效率直接决定了固定时间预算下的测试与 Fuzzing 吞吐量（§1）。现有高性能方案分化为两类路线，各有明显权衡（§1–§2）：
- **基于 Redzone 的 Sanitizer**（如 ASan、ASan--、RSan、GiantSan）：在对象间布置中毒区（redzone），单次检查仅需简单的 shadow 查表，运行时较快；但只验证对象间隙而非指针指向的对象身份，容易漏报跳过 redzone 直接落入另一合法对象的非线性越界（non-linear OOBA），且依赖有限堆隔离区（quarantine）检测 Use-After-Free，推高内存开销。
- **基于标签的 Sanitizer**（如 HWASan）：借助 Arm Top-Byte Ignore（TBI）或 Intel Linear Address Masking（LAM）在指针高位携带随机对象标签，并在 shadow memory 中为每个 16 字节粒度（granule）记录内存标签，可检出非线性越界并通过释放重标（retagging）免隔离区检出时序错误。然而，HWASan 仍使原生执行时间接近翻倍（SPEC CPU2017 上 Arm TBI 开销 83.7%、Intel LAM 开销 186.2%，§7.2）。

**根因与核心洞察**：作者通过实证排除短粒度（short granule）填充路径的影响（关闭后 Arm TBI 仅降 1.2–1.6 个百分点，§3.1），指出 HWASan 的核心瓶颈在于**元数据仅含单粒度语义**——每次标签校验只能证明指针有权访问当前 16 字节粒度，导致跨粒度访问（如结构体、数组、`memcpy` 或循环访存）必须拆分为逐粒度重复校验（图 1(a)）。若在每条粒度元数据中同时存入对象的上界（upper bound），即可将跨粒度访问压缩为“起始粒度标签校验 + 末字节上界校验”（图 1(b)）。然而，朴素实现会引入双重代价（§3.3）：**谓词代价（C1）**需分别校验身份与边界两个条件，**元数据消费代价（C2）**需两次访存或位域拆解。SubSan 的关键洞察在于提出**减法校验（Subtraction Check）**：将元数据字构造为与带标签指针完全对称的布局（标签位存放内存标签，地址位存放对象末有效地址 $UB - 1$），通过**单次无符号减法与单次零值测试**同时暴露标签不匹配与越界下溢，从而在不拆分字段的前提下兼顾标签级检测能力与接近顶尖 Redzone 方案的执行速度（§4，§5.1）。

## 核心设计

SubSan 基于 LLVM 16.0.6 实现，由编译器插桩 Pass（基于 SafeStack）与运行时库组成，同时支持 Arm TBI 与 Intel LAM（`LAM_U48` 与 `LAM_U57`）（§5–§6，图 2）。

### 1. 扩展粒度元数据布局（§3.2，§5.2）
SubSan 按 16 字节粒度划分内存，并为对象所占的**每一个粒度**复制写入同一份 64 位元数据字（图 1(b)，§3.2）。因为指针算术可能产生指向对象内部任意粒度的指针并发起跨粒度访问，所有粒度都必须独立提供对象身份（$T_m$）与对象上界（$UB - 1$）。同时，存储精确到字节的末有效地址 $UB - 1$ 直接排除了末尾粒度的填充字节（padding），消除了 HWASan 单独处理 short granule 的额外逻辑（§3.2，§5.2）。

为区分未分配或已释放内存，SubSan 使用 `xoshiro256**` 伪随机数生成器分配标签并**禁用标签 0**（§5.2，§6）；通过 `mmap(MAP_ANONYMOUS)` 预留的 shadow memory 默认全零，悬垂指针携带非零标签即可在减法校验中直接暴露（§5.2，§6）。

### 2. 减法校验原语（Subtraction Check，§5.1）
以 Arm TBI（48 位用户虚拟地址）为例，带标签指针与元数据字采用相同位布局（公式 1–2）：
$$\text{Pointer} = (T_p \ll 56) \mid Addr, \qquad \text{Metadata} = (T_m \ll 56) \mid (UB - 1)$$
对访问范围 `[ptr, ptr + size - 1]`，SubSan 将指针调整至末访问字节 `ptr + size - 1` 后执行单次无符号减法（公式 3，Listing 1）：
$$\text{Res} = \text{Metadata} - (\text{Pointer} + \text{size} - 1)$$
- **合法访问**（$T_m = T_p$ 且 $Addr < UB$，表 1 Case 1）：高位标签相消，地址段无借位，结果高 16 位 `Res[63:48]` 为 `0x0000`。
- **关键边界角例（Case 4）与 Test Field 设计**：若仅检查标签位，当 $T_m = T_p + 1$ 且 $Addr \ge UB$ 时，标签差值 `1` 会被低位地址下溢产生的借位抵消，导致标签位恰好归零（`Res[63:48] = 0x00FF`，表 1）。为此，SubSan 将**标签域紧邻下方的一个零值地址位**纳入检查范围（称为 **Test Field**）：Arm TBI 检查 `Res[63:55]`（`test >> 55 != 0`，公式 4）；Intel `LAM_U48`（标签在 `[62:48]`，第 63 位为用户态符号扩展零位）检查 `Res[62:47]`（右移 47 位）；`LAM_U57`（标签在 `[62:57]`）检查 `Res[62:56]`（右移 56 位）。
- **未插桩代码兼容（Listing 1）**：仅当 `test != 0` 的冷路径分支进入时，进一步检查 `(ptr >> 56) != 0`（LAM 分别为 48/57），若指针标签为 0（来自未插桩外部库）则放行，热路径零额外指令开销（§5.3）。

### 3. 插桩、释放校验与编译器优化（§5.3–§5.4）
- **访问与释放插桩（§5.3，Listing 2）**：编译器在标量读写前插入 `sub_check(ptr, size)`，并将 `memset`/`memcpy`/`memmove` 等内存内建函数整体映射为单次（或源/目各一次）`sub_check`，避免展开为逐粒度循环。在 `free()` 时，运行时依次验证 16 字节对齐、前一粒度标签不等于指针标签（防止释放内部指针），再执行 `sub_check()`（以捕获 Double-Free 与重分配后的 UAF），随后将对应元数据清零。
- **冗余消除优化（§5.4，Listing 3）**：借助上界元数据提供的对象范围语义，SubSan 将既有边界优化迁移至 `sub_check()`（均受限于中间无结束对象生命周期的调用）：
  1. **冗余检查消除（RCE）**：若支配路径上已有检查覆盖后继访问区间，直接移除后者；
  2. **循环检查外提（LCH）**：对可推导迭代范围的循环（如 `p + i` 访问 `n * 4` 字节），将循环内校验外提为入口处的单次 `sub_check(p, n * 4)`；
  3. **检查合并（CM）**：将同一基指针派生且必将一起执行的相邻校验（如三个相邻偏移访问）合并为覆盖最低到最高字节的单次 `sub_check(q, 12)`。

## 关键证据

论文在 Arm TBI（Apple M1, Fedora Asahi Remix 42）与 Intel LAM（Core Ultra 9 285K, Ubuntu 24.04）平台上对比了 HWASan、ASan、ASan--、RSan（Arm）和 GiantSan（Intel）（§7）：

1. **消融实验（SPEC CPU2017 Arm TBI，§7.1，图 4）**：
   - 使用扩展元数据但分开校验标签与上界（`UNOPT`）的几何平均运行时开销为 **123.1%**；替换为减法校验（`SC`）直接降至 **82.5%**（下降 40.6 个百分点）；叠加既有优化（`EXT`）、RCE、LCH 与 CM 后依次降至 70.6%、64.4%、58.1% 与 **53.3%**，累计降低 69.8 个百分点。
   - 完整 SubSan 的 53.3% 开销中，运行时检查占 34.1 个百分点，栈/堆/全局元数据管理分别占 8.5%、6.0% 与 4.7%（图 4(b)）。
2. **SPEC CPU 性能与内存权衡（§7.2，图 5–7，表 2）**：
   - **Arm TBI**：SPEC CPU2006 / CPU2017 运行时开销为 **65.2% / 53.3%**，较 HWASan 分别降低 59.9 与 30.4 个百分点（HWASan CPU2017 为 83.7%），在 CPU2017 上优于当时最快的 Redzone 方案 RSan（55.2%，CPU2006 上 RSan 为 47.5%）。峰值 RSS 内存开销为 **60.6% / 50.8%**，高于 HWASan（9.2% / 11.2%），但大幅低于 RSan（266.7% / 172.4%）与 ASan（226.6% / 123.1%）。
   - **Intel LAM**：CPU2006 / CPU2017 运行时开销为 **67.5% / 55.3%**，较 HWASan 分别大幅降低 209.9 与 130.9 个百分点（HWASan CPU2017 高达 186.2%），并全面优于 GiantSan（72.6% / 60.3%）；峰值 RSS 内存开销为 **73.4% / 70.4%**，显著低于 GiantSan（223.0% / 121.3%）。
3. **真实服务器应用（Arm TBI，20 次均值，§7.3，表 3）**：
   - 在 Apache、Nginx、Redis（GET/SET）四组负载上，SubSan 平均吞吐仅下降 **9.4%**，优于 HWASan（20.0%）与 ASan（21.5%）。其中 Nginx 吞吐达 201,190 req/s（下降 9.8%，p99 延迟增幅不超过 12.1%），Redis GET/SET 吞吐分别仅降 6.5% 与 7.8%（各分位延迟增幅低于 9%）。
4. **安全性与 Fuzzing 效能（§7.4–§7.5，表 4–7）**：
   - **MSET（表 5）**：SubSan 总体检出率达 **81.8 ± 0.3%**（所有基线最高），高于 HWASan（77.8%）、ASan（59.5%）、RSan（54.3%）与 GiantSan（45.7%）；在非线性越界（74.7% vs Redzone 方案 25.0%）与 Use-after-\*（100% vs ASan/RSan 50.0%）上充分保留了标签模型的优势，同时弥补了 HWASan 因未拦截 `snprintf`/`strncat` 或释放校验不完备导致的漏报（Juliet 表 4 与 MSET Misuse-of-free）。
   - **真实 CVE（表 6）**：成功检出 LinuxFlaw 与 UAFBench 全部 14 个空间与时序漏洞。
   - **AFL++ Fuzzing（Arm TBI，8 个目标 24h × 10 次，§7.5，表 7）**：几何平均执行吞吐较 HWASan 提升 **59.9%**、较 ASan-- 提升 **62.5%**、较 RSan 提升 **4.8%**，并在未过早饱和的目标（如 `size` +13.9%、`libxml2` +7.3%、`objdump` +4.9%）上转化为显著的边覆盖率增长（相对 HWASan 几何平均 +8.6%）。

## 隐含假设与批判性分析

1. **8 倍 Shadow 内存膨胀换取计算降耗**：HWASan 每 16 字节粒度仅存 1 字节标签（1/16 内存比例），而 SubSan 为每个 16 字节粒度存储 8 字节元数据字（1/2 内存比例），使 SPEC CPU2017 峰值 RSS 从 HWASan 的 11.2% 升至 50.8%（Arm）与 70.4%（Intel）（表 2）。虽然仍远低于依赖 Redzone 与隔离区的方案，但对于内存极度受限的大规模并发容器或超大内存负载，该空间代价不可忽略。
2. **大对象高频重分配的逐粒度元数据写瓶颈**：虽然 SubSan 通过减法校验消除了*访存检查*的逐粒度循环，但*分配与释放时的元数据写入/清零*仍必须遍历对象的每一个 16 字节粒度（§3.2，§5.2）。这一结构性弱点在 AFL++ 的 `libpng` 测试中直接暴露（§7.5，表 7）：由于测试桩每次迭代都重分配 `width × height × 4` 解码缓冲区，仅维护对象级元数据的 RSan 反而比 SubSan 快 47.2%（尽管 SubSan 仍比 HWASan 快 73.6%）。
3. **对象内子对象越界与概率碰撞边界**：与所有对象粒度 Sanitizer 一样，SubSan 无法检测同一分配对象内部的子对象（sub-object）越界（§8）；且非零随机标签存在 $1/(2^n - 1)$ 的碰撞概率（Arm TBI 8-bit 约 0.39%，`LAM_U48` 15-bit 约 0.003%，`LAM_U57` 6-bit 约 1.59%），未来需结合诸如 ClusterTag 等标签分配策略降低碰撞（§8）。
4. **对硬件地址掩码与位宽布局的强依赖**：减法校验要求标签位与地址位之间必须留出至少 1 个恒零位作为借位探测位（如 Arm TBI 假定 48 位虚拟地址以保留 `[55:48]` 为零，Intel `LAM_U48`/`LAM_U57` 依赖硬件屏蔽位与第 63 位符号位分离，§5.1）。若系统启用 52 位/57 位超大虚拟地址（如 ARMv8.2 LVA），可用零位窗口或标签位宽将受到挤压。

## 关联脉络

- **直接基线与演进来源**：针对 HWASan（及依赖 Arm-TBI / Intel-LAM 的 Tagged-Pointer 体系）因单粒度标签导致的跨粒度检查瓶颈，与同期追求极致低开销的 Redzone 路线代表（RSan、GiantSan、ASan--）形成正面对比与融合。
- **同期编译期 Sanitizer 优化工作**：同届 ATC 2026 的 [[DeSan-ATC26]] 聚焦于在 LLVM IR 上基于读写语义消除冗余 Sanitizer 检查切片，而 [[RunaSan-ATC26]] 利用 Rust MIR 语义与指针第 63 位标记动态区分安全/不安全路径；三者共同构成“元数据表达重构（SubSan）—静态切片裁剪（DeSan）—语言级选择性插桩（RunaSan）”的互补优化谱系。
- **正交增强方向**：结合标签防碰撞分配器（如 ClusterTag）可进一步压缩随机标签碰撞率（§8），结合静态冗余消除与硬件辅助 [[Fuzzing]] 可进一步释放长周期模糊测试的边覆盖潜力。
