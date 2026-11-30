---
type: paper
title: IBTpoline：兼容 Intel IBT 的灵活高效系统调用拦截框架
full_title: "IBTpoline: Flexible, Robust, and Intel IBT-compliant System Call Hooking"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857066.pdf]]"
source_md: "[[3828523.3857066.md]]"
tags: [syscall-interposition, binary-rewriting, intel-cet, ibt, shadow-stack, seccomp-bpf]
updated: 2026-11-29
---

# IBTpoline：兼容 Intel IBT 的灵活高效系统调用拦截框架

> **原题**：IBTpoline: Flexible, Robust, and Intel IBT-compliant System Call Hooking

## 核心问题与洞察

系统调用拦截（syscall interposition）是调试追踪器、沙箱监控、兼容层（如 Wine、Proton）、模糊测试与故障注入工具的底层基石（§1）。然而，现有拦截机制在**覆盖完备性、运行时开销与硬件安全兼容**之间长期处于两难（§2.1）：

1. **内核态拦截开销过高**：`ptrace`、`seccomp-bpf` 与 Syscall User Dispatch（SUD）可无修改拦截二进制，但每次拦截均涉及昂贵的用户态–内核态上下文切换或信号分发，开销比原生 `syscall` 高出数个数量级。
2. **符号级拦截不完备**：`LD_PRELOAD` 仅在动态库函数边界拦截，无法覆盖内联 `syscall`、静态链接二进制或 `libc` 内部直调路径，且易受动态链接器（`ld.so`）元数据篡改绕过。
3. **现有二进制重写与 Intel CET/IBT 根本冲突**：以 `zpoline`、`lazypoline` 和 `K23` 为代表的 `*poline` 方案利用 x86-64 上 2 字节 `syscall`（`0x0f05`）与 `call *%rax`（`0xffd0`）等长的特性，在虚拟地址 `0x0` 映射一段跨越所有系统调用号的 `nop` 滑行区（sled）作为 trampoline。然而，现代主流编译器与 Linux 发行版正默认启用硬件前向控制流完整性机制 **Intel CET IBT（Indirect Branch Tracking）**（§2.2）：IBT 强制要求所有间接跳转必须落在 4 字节 `endbr64` 着陆指令上，否则直接触发 `#CP` 异常。单字节 `nop` 滑行区在任意系统调用号偏移处无法编码 4 字节 `endbr64`，导致现有最快方案在启用 IBT 的平台上直接失效或被迫关闭 IBT。此外，零页映射还破坏空指针解引用崩溃语义、依赖 MPK/XOM 缓解且缺乏对抗控制流劫持的防绕过能力。

**核心洞察**：`call *%rax` 跳转的目标地址**并不需要等于原始系统调用号**（§1、§4）。只要在加载期同时重写 `syscall` 指令及其前序的**系统调用号加载指令**（如将 `mov $nr, %eax` 改为加载对应 stub 地址），即可将执行流直接导向位于低 2 GB 地址空间内的紧凑、独立且以 `endbr64` 开头的 per-syscall trampoline stub。这不仅从构造上原生兼容 Intel IBT 并彻底摆脱零页映射与 MPK 依赖，还能进一步将 **Intel CET Shadow Stack** 与 `seccomp-bpf` 结合，把原本阻碍重写技术的 CET 转化为硬件级防绕过安全资产。

## 核心设计

IBTpoline 以通过 `LD_PRELOAD` 注入的轻量级运行时库 `ibtpoline.so`（约 1.2K 行 C 代码）实现，核心由四部分组成（§4，图 1）：

1. **基于离线规则文件的加载期二进制重写（§4.1，图 1A，表 1，Listing 1）**：
   - 在 `main` 执行前由构造函数临时开启代码页写权限，依据环境变量 `IBTPOLINE_RULES` 指定的离线规则文件对 `libc.so.6` 等核心共享库执行确定性补丁，随后立即恢复 `R+X` 权限。
   - **规则文件解耦与校验**：每条规则记录目标偏移、补丁长度、期望原字节（完整性校验）与替换字节；通过 `+` 修饰符（`nr+`）在加载期动态解析为 `&trampoline_base + nr * stub_size`。由于 trampoline 位于低 2 GB 空间，32 位 `mov $imm32, %eax` 可直接原位覆盖并清零 `%rax` 高 32 位。
   - **Stash Spot 处理非标准站点**：针对短指令（如 `read` 中 2 字节 `xor %eax, %eax`）或运行时才能确定系统调用号的站点，IBTpoline 在函数尾部对齐填充区寻找空闲字节（stash spot），插入短跳转至该处完成地址加载或动态计算（`shl $0x7, %eax; add $&ts_base, %eax`）再跳回 `call *%rax`（Listing 1）。
   - **可验证生成与三层校验（§4.1、§5）**：基于 Egalito 离线半自动生成规则（少数非常规站点辅以 LLM 分析），并通过补丁后全页残余 `0x0f05` 字节扫描、`SECCOMP_RET_LOG` 审计模式与端到端测试套件防止遗漏。

2. **IBT 兼容的局部 Trampoline Stub（§4.2，图 1B，图 2）**：
   - 在低 2 GB 地址空间映射连续只读可执行区（512 个槽位 × 128 字节 = 64 KB，默认基址 `0x200000`，可通过 `IBTPOLINE_ASLR` 启用 `MAP_32BIT` 13-bit 随机化或扩展至 `MAP_FIXED_NOREPLACE` 19-bit 随机化）。
   - 每个 128 字节（64 字节对齐）槽位均以 `endbr64` 起始。未挂钩时填入 12 字节默认直通 stub（`endbr64; mov $nr, %eax; syscall; ret`）；挂钩时根据描述符替换为四种变体之一（图 2）：
     - **Pre-syscall（40 B）**：保存 6 个参数寄存器并额外压入 `%rsp` 作为第 7 个参数（`syscall_frame_t *sf`），调整 `%r10` 至 `%rcx` 以匹配 System V 调用约定后调用 hook，允许读写与修改系统调用参数。
     - **Post-syscall（42 B）**：在 `syscall` 返回后增加 `push %rax`/`pop %rax` 保存并传递返回值，支持读取参数及读写/篡改返回值。
     - **Prepost-syscall（70 B）**：在系统调用前后两次保存与恢复寄存器并分别触发 pre/post hook（亦是槽位设为 128 B 的原因）。
     - **Replace（33 B）**：直接以用户态 hook 函数替代内核 `syscall` 执行。

3. **独立命名空间隔离的 Hook 模型（§4.3，图 1C，表 2）**：
   - 使用 `dlmopen(..., LM_ID_NEWLM)` 将用户 hook 库（`IBTPOLINE_LIB`）及其私有依赖（如独立的未重写 `libc.so`）加载至隔离的 link namespace，并置于 trampoline 的 `rel32` 可达范围内。
   - 由于私有依赖未被补丁，hook 函数内部可自由调用标准库（如 `fprintf`）发起系统调用而不会引发无限递归重入，开发者只需导出 `syscall_hooks` 数组与 `syscall_hooks_len` 即可按系统调用号注册四种类型的 hook（表 2）。

4. **硬件辅助 Lockdown 防绕过模式（§4.4，Listing 2，Listing 3）**：
   - 面对具备任意读写或控制流弯曲能力的攻击者（§3），IBTpoline 将重写地址编码为不可变代码立即数、在只读内存使用直接调用，并在构造函数末尾安装 `seccomp-bpf` 过滤器（Listing 2）：仅当 `syscall` 的指令指针 `%rip` 位于 `[tramp_base, tramp_base + TRAMP_LEN)` 范围内时才放行，否则 `SECCOMP_RET_KILL_PROCESS`。
   - **Shadow Trampoline + Shadow Stack 回溯**：为允许 hook 库的隔离命名空间依赖合法发起少量系统调用，同时禁止攻击者直接跳转利用这些系统调用绕过拦截，IBTpoline 仅对 hook 依赖所需的最小子集系统调用重写至**影子 trampoline（shadow trampoline）**。影子 stub（Listing 3）通过 `rdsspq %rcx` 读取硬件保护的 CET Shadow Stack 指针并向上遍历验证：确认栈中存在来自主 trampoline 区间内的合法返回地址后方可执行 `syscall`；同时在 shadow stack 顶部映射 guard page 防止越界（避免引入 `wrss` gadget），并显式拒绝包含信号帧标记（bit 63）的栈帧以防信号伪造绕过。

## 关键证据

作者在配备 8 核 Intel Core i7-11800H（Tiger Lake，锁频 2 GHz、16 GB DDR4、Debian 13、Linux v6.17.1 打补丁开启用户态 IBT 与原生 Shadow Stack 支持、glibc v2.41-12+deb13u2）的平台上进行了对比评估（§6）：

- **微基准极致开销（§6.1.1）**：循环执行 1 亿次未实现系统调用 `#500`（`zpoline` 滑行区最短的最优场景，5 轮平均）。`IBTpoline Default` 仅带来 **1.49%** 开销，而 `zpoline Default` 高达 **10.69%**（超出 7 倍以上）。
- **真实应用宏基准（§6.1.2，表 3，10 轮平均）**：
  - **SQLite v3.51.3**（内存模式 `speedtest`，scale 1000）：IBTpoline 五种配置开销均为 **0.29%**（`zpoline` 小于 0.01%）。
  - **Redis v8.6.3**（`memtier_benchmark` 回环压测，2 线程 × 128 客户端，10:1 GET/SET）：IBTpoline 开销为 **0.49%**（Default/Pre）、**0.88%**（Post/Prepost）和 **1.43%**（Replace），全面优于 `zpoline` 的 **2.18%**（Default）与 **2.32%**（Replace）。
  - **Nginx v1.30.2**（`wrk` 回环压测，8 线程 1024 并发）：在 1 KB 静态文件负载下，IBTpoline 开销为 **0.44%–1.11%**，显著低于 `zpoline` 的 **2.85%–2.98%**；100 KB 与 1 MB 负载下 IBTpoline 开销降至 **0.15%–0.19%** 与 **0%–0.11%**。
- **Shadow Trampoline 遍历开销（§6.2，图 3）**：随 shadow stack 遍历深度（1–10 帧）呈线性增长（$R^2 = 0.999$），每多遍历 1 帧增加约 3 个周期（约 **0.91%/帧**）；在深度为 10 时相对 331 周期的 Default 基线开销为 **9.36%**（约 31 周期），在真实内核处理与 I/O 面前可被充分掩盖。
- **正确性与表达力验证（§6.3，§7.1，表 4）**：覆盖 glibc 头文件中 **305/375** 个系统调用（剔除 56 个无权限/未实现/vDSO 调用后覆盖率达 **95.6%**）与 270 个可执行站点，全配置运行 **零 `#CP` 异常、零语义回归**；并基于 4 类 stub 实现了 6 个实用 hook 库（系统调用追踪器、性能剖析器、路径重映射、故障注入、延迟注入、确定性重放）。

## 隐含假设与批判性分析

- **静态可见性与动态加载盲区（§7.3、§7.4）**：当前原型依赖 `LD_PRELOAD` 在加载期按离线规则打补丁，尚不支持运行时 `dlopen` 延迟加载的库、JIT 生成的 `syscall` 指令以及 **vDSO** 快速路径（需通过禁用 vDSO 或改写链接器指针扩展）。在 Lockdown 模式下，来自上述未打补丁区域的系统调用会因 `seccomp-bpf` 校验而直接终止进程，保证不会静默逃逸，但也限制了直接开箱即用于重度依赖 JIT 或静态链接的程序。
- **CoW 内存共享折中与 Stash Spot 假设（§4.1、§7.2）**：在线重写 `libc.so.6` 的 423 个站点会触发约 64 页（256 KB）代码页的 Copy-on-Write，削弱多进程物理内存共享；若改用离线预补丁共享库保留页共享，则无法同时开启 `IBTPOLINE_ASLR` 随机化。此外，非内联重写依赖编译器对齐产生的填充字节作为 stash spot，对 `-Os` 等极限空间优化二进制可能需预先扩展 `.text` 段。
- **内核补丁现状与 Lockdown 边缘约束（§3、§4.4、§6）**：用户态 Intel IBT 在主流 Linux 内核中仍在合入进程中，本文评估基于自行打补丁的 Linux v6.17.1 内核。Lockdown 模式下若 hook 函数自身派生新线程并发起系统调用，shadow stack 遍历无法可靠区分其与伪造调用；此外，IBTpoline 引入的额外 `call *%rax` 间接分支仍依赖宿主机具备硬件 Spectre-v2 缓解（微架构攻击不在威胁模型内）。

## 关联脉络

- **前序 `*poline` 演进路线**：直接继承并革新了 [[zpoline-ATC23]]、[[lazypoline-DSN24]] 与 [[K23-Middleware25]] 的等长指令替换思路，彻底解决了三者在 [[Intel-CET]] / IBT 硬件上的兼容性失效以及零页映射与 [[Intel-MPK]] 依赖问题。
- **系统调用拦截与安全机制**：与传统内核机制 [[seccomp-bpf]]、Syscall User Dispatch（SUD）及 `ptrace` 形成互补；其中 Lockdown 模式可结合 [[SysXCHG-CCS23]] 等自适应过滤器解决 `execve` 继承与 ASLR 协同问题，二进制规则生成则依托 [[Egalito-ASPLOS20]] 等静态二进制分析框架。
- **典型上层应用生态**：文中展示的 6 类原型（表 4）直接对应了轻量级 `strace`、[[DTrace-ATC04]] 风格性能剖析、[[RR-ATC17]] 确定性重放及故障注入等经典系统工具的底层需求。
