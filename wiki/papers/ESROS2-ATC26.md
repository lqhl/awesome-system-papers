---
type: paper
title: ESROS2：面向 Secure ROS2 的上下文感知应用沙箱
full_title: "ESROS2: Application Sandboxes for Secure ROS2"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857133.pdf]]"
source_md: "[[3828523.3857133.md]]"
tags: [ros2, sros2, syscall-sandboxing, ebpf, intel-mpk, intel-cet, intra-process-isolation]
updated: 2026-11-29
---

# ESROS2：面向 Secure ROS2 的上下文感知应用沙箱

> **原题**：ESROS2: Application Sandboxes for Secure ROS2

## 核心问题与洞察

**SROS2 通信沙箱存在系统调用绕过漏洞（§1，§2）**：ROS2（2025 年包下载量约 8.975 亿次、全球超 1,579 家企业采用）通过 publish/subscribe 范式构建分布式机器人系统。其安全扩展 SROS2 引入了端到端 TLS 加密、基于 X.509 证书的身份认证以及与数字签名 manifest 绑定的 topic 级访问控制（图 2）。然而，SROS2 的策略仅在 publish/subscribe API 层生效：恶意应用或因 OpenCV、zlib 等依赖库漏洞（如 CVE-2024-38923 等，§1、§2）而被劫持的节点，可直接绕过 SROS2 API，通过底层 OS 系统调用（如网络 socket、本地文件 I/O 或共享内存）进行未授权通信与数据外泄，使 SROS2 的信息流隔离失效。

**拦截 SROS2 系统调用面临两难（§2.1，§3，§8）**：
1. **不能一刀切封禁**：ROS2 本身由多层动态链接库栈构成（`rclcpp`/`rclpy`/`rcljava` → `rcl` → `rmw` → `DDS`，图 1），这些库（`ESROS2-TCB`）必须通过 UDP socket 与共享内存等系统调用实现合法的 publish/subscribe 通信。
2. **标准库用途混杂**：应用业务逻辑还会广泛调用 `libc`（以及基于 `libc` 的 `libstdc++`、`libm`），既有良性接口（`printf`、`malloc`），也有可直接读写系统资源的高危接口（`fopen`、`socket`、`execve`、`dlopen`）。
3. **现有沙箱难以适配**：无上下文感知的 `seccomp-BPF` 无法区分同一个 `socket` 调用究竟来自受信任的 ROS2 中间件还是被攻破的应用代码；而基于静/动态程序分析的系统调用序列模型或依赖 DWARF 栈回溯的 `ptrace`/eBPF 沙箱，在应对广泛使用 C++ 虚函数分发、动态链接、多线程与异步回调的 ROS2 应用时建模脆弱且代价极高（作者实测基于 DWARF 栈展开的 eBPF 原型带来 100–150% 运行时开销与约 325 MB 额外内存开销，§8）。

**核心洞察（§1，§3.1，§4）**：沙箱无需在每次系统调用时恢复完整调用栈或维护状态机模型，只需在运行时通过轻量级**域状态追踪**强制维护 **ESROS2-invariant**——即任何系统调用在发起时，其当前执行上下文必须正处于受信任的 `ESROS2-TCB` 栈帧之内（无论直接调系统调用还是经由 `libc`），而不能直接源自应用业务逻辑或未受控第三方库（图 3）；对应用确实需要调用的 `libc` 系统调用，则通过声明式包装层 **ESROS2-SCgate** 进行显式策略核验。将 **Intel MPK** 的用户态超低开销域隔离（维护每线程 `InTCB` 标记）与内核态 **eBPF** 系统调用门禁相结合，可在不修改应用源码与主体流程的前提下实现防绕过的上下文感知沙箱。

## 核心设计

ESROS2 面向 Linux 平台上的现成（off-the-shelf）SROS2 二进制构建，主要由四部分设计构成（§3–§5）：

1. **ESROS2-invariant 与可信计算基（TCB）界定（§2.2，§3.1，图 1，图 3）**：
   - 将 ROS2 用户态支持库栈（`rclcpp`/`rclpy`/`rcljava`、`rcl`、`rmw`、DDS）、被其依赖的系统库（`libc`、`libstdc++`、`libm`）、`ESROS2-SCgate` 包装层及内核 eBPF 强制模块共同划入 `ESROS2-TCB`。
   - **不变量定义（图 3）**：当线程陷入内核执行系统调用时，用户态激活记录栈顶与最近一次进入应用业务逻辑的入口栈帧之间，必须包含 `ESROS2-TCB` 函数的栈帧（满足图 3a/3b 则允许；图 3c 应用内联 `syscall` 绝对禁止；图 3d 应用直调 `libc` 则违规，除非经过 `ESROS2-SCgate`）。当 ROS2 向应用触发回调时，回调栈帧成为最新的应用入口，内部系统调用仍须再次经由 `ESROS2-TCB`。

2. **`libc` 生态实证分析与 ESROS2-SCgate 声明式门控（§3.2，图 4–6）**：
   - **生态边界摸底（§3.2.1–§3.2.2，图 4–5）**：作者按 OS 教材分类体系对 GNU `libc` 2.35 的 1,425 个原语进行人工分诊，确认前 5 类高风险类别（进程控制 272、设备管理 179、文件管理 331、保护 117、通信 369，含跨类）共涵盖 721 个可能用于绕过 SROS2 的原语；扫描逾 500 个 SROS2 二进制未发现内联 `syscall`，且 `libstdc++`/`libm` 均经由 `libc` 发起系统调用。随后对 Ubuntu ROS-Humble 仓库全部 456 个 ELF 二进制（含 GOT/PLT 与非 TCB 共享库依赖）做静态可达性分析，发现单个二进制静态可达前 5 类 `libc` 原语的中位数仅为 **27** 个（22–26 区间峰值含 222 个二进制，最大 336 个），表明逐应用编写细粒度策略具有工程可行性。
   - **GOT/PLT 重定向与稳定引用检查（§3.2.3，图 6）**：ESROS2-SCgate 为前 5 类 `libc` API 自动生成同原型包装器，并在加载期重写应用 GOT/PLT（配合 `dlopen` 拦截、符号即时解析 `eager resolution` 与 GOT 写保护，§5），将应用发出的 `libc` 调用透明导向包装器。以 `fopen_wrapper` 为例（图 6），包装器先通过 `open` 获取文件描述符 `fd`，再将其传入安全分析人员用 C/C++ 编写的策略回调函数检查权限（避免路径名引发的 TOCTOU 竞态，§3.2.3）；若策略指针为 `NULL` 或返回假，则直接关闭并拒绝访问。

3. **基于 Intel MPK 与 eBPF 的双层运行时强制机制（§4，图 7）**：
   - **进程内双域隔离（图 7）**：借助 Intel MPK（`PKRU` 寄存器控制页表 4-bit 域权限）将进程地址空间划分为 **A-Dom**（存放应用代码/数据及 `dlopen` 加载的非 TCB 库）与 **S-Dom**（存放 `ESROS2-TCB`、`libc`、`ESROS2-SCgate` 及每线程安全标志 `InTCB`）。应用进入 `main` 前，eBPF 对 S-Dom 施加写保护。
   - **Gate 切换与上下文跟踪**：在 `ESROS2-TCB` 所有对外 API 入口及 `ESROS2-SCgate` 检查通过后插入 `mpk_entry_gate()`（通过 `wrpkru` 临时放开 S-Dom 写权限并置 `InTCB = TRUE`）；在 API 返回前与派发应用回调前插入 `mpk_exit_gate()`（置 `InTCB = FALSE` 并收回 S-Dom 写权限）。应用代码虽可执行 S-Dom 内如 `strlen` 等良性只读代码，但既无法直接篡改 `InTCB`，也无法在绕过 gate 时让后续系统调用通过内核核验。
   - **eBPF 自举校验与运行时核验（§4）**：进程启动加载动态库阶段暂不开启拦截；eBPF 挂载 `mmap_file` 安全钩子记录 `ESROS2-TCB` 映射地址范围，并调用自定义内核 `kfunc` 计算库二进制的 SHA256 哈希以验证版本完整性（规避纯 eBPF 验证器对复杂哈希循环的限制），随后写保护 GOT/PLT 并激活拦截。此后所有 `syscall` 入口均由内核 eBPF 程序读取当前线程的 `InTCB` 标志，仅 `InTCB == TRUE` 方可放行。
   - **异步原语语义保持（§4）**：
     - **POSIX 信号**：拦截 `signal`/`sigaction` 注册通用信号处理器，信号到达时将 PC 与 `PKRU` 压入位于 S-Dom 的每线程专用信号栈（原生支持嵌套信号），切回 A-Dom 并置 `InTCB = FALSE` 后执行用户处理器，返回时恢复可信栈状态。
     - **ROS2 回调**：定位并插桩 SROS2 源码中订阅、定时器、服务、action-client、action-server 五类回调分发点，出入回调时自动切换 `InTCB` 与 `PKRU`。
     - **C++ 异常**：拦截 `__cxa_begin_catch`，依据目标 `catch` 块位于 A-Dom 或 S-Dom 动态重构 `InTCB` 与 `PKRU`，无需额外状态栈即可支持嵌套异常。

4. **多维防绕过加固（§5）**：结合 **Intel CET** 限制间接跳转只能落入合法函数入口（防止跳过 `ESROS2-SCgate` 策略检查逻辑直接进入 `mpk_entry_gate`）；采用 ERIM 风格二进制扫描确保 A-Dom 不可写代码页中不含任何可解码为 `wrpkru`/`rdpkru`/`xrstor` 的指令序列；并通过内核 eBPF 终审抵御纯 PKU 沙箱易遭系统调用 confused-deputy 绕过的已知攻击向量（[12, 79]）。

## 关键证据

作者在 Ubuntu 22.04.5（Linux 6.8.0-79）、SROS2 Humble Hawksbill 与 Gazebo 仿真环境下（36 核 Intel Xeon Gold 6150 @ 2.70 GHz，251 GB RAM）开展了三组真实机器人案例研究与两类基准评测（§6，§7）：

- **三组真实机器人应用案例研究（§6，图 8）**：均先在审计模式（audit mode）下观测合法 `libc` 调用并编写对应 `ESROS2-SCgate` 策略，再切换至强制模式（enforcing mode）验证无违规中断与端到端开销：
  1. **机械臂控制（Franka Emika Panda + MoveIt）**：`move_group` 静态分析可达 186 个 `libc` 函数，但运行时仅实际触发 **16** 个（含初始化阶段利用 `socket`/`socketpair` 配合 `package://` Unix 域套接字读取本地配置，经审计确认良性后按参数细粒度放行）；其余节点 `ros2_control_node` 触发 9 个、`robot_state_publisher` 5 个、`static_transform_publisher` 2 个。5 轮往返运动平均耗时从 SROS2 的 9486.4±1006.6 ms 升至 9880.8±452.8 ms，延迟开销约 **4.16%**。
  2. **夜视图像处理管道（USB 摄像头 + V4L2 + OpenCV/Intel TBB）**：`v4l2_camera_node` 触发 38 个 `libc` 调用（含 `ioctl`、`mmap`、`std::thread` 及直接 `syscall` 调 `futex`）；`night_vision` 触发 38 个调用（OpenCV 调度最多 16 个 TBB 线程及匿名 `mmap`）；`showimage` 触发 7 个调用。流水线平均帧率从 SROS2 的 29.231 FPS 降至 27.249 FPS，吞吐量下降约 **6.78%**。
  3. **自主导航（TurtleBot3 + SLAM Toolbox + Nav2）**：覆盖 9 个节点（图 8c，`async_slam_toolbox` 11 个、`bt_navigator` 8 个、`smoother_server` 8 个，其余节点 2–4 个），主要涉及日志等本地文件操作。5 轮地图往返导航平均耗时增加 **5.25%**。
- **iRobot 标准性能基准（§7，图 9，6 轮均值）**：
  - **启动时间**（`execve` 至 `main` 首指令）：Cedar 从 24.53±0.12 ms 增至 85.93±1.19 ms，Sierra Nevada 从 24.87±0.18 ms 增至 80.92±0.12 ms，Mont Blanc 从 25.84±0.19 ms 增至 88.28±0.06 ms（倍率 3.2×–3.5×，主要来自加载期 `ESROS2-TCB` 的 SHA256 哈希校验，绝对耗时仍低于 90 ms）。
  - **端到端大消息延迟**（100 MB 消息沿去环后最长 publish/subscribe 路径传输）：Cedar 从 739.44±0.02 ms 增至 750.12±0.01 ms（**+1.44%**），Sierra Nevada 从 840.50±0.04 ms 增至 853.74±0.04 ms（**+1.58%**），Mont Blanc 从 1423±0.3 ms 增至 1507±0.9 ms（**+5.90%**）。
- **LMBench 微基准（§7，图 10，各运行 50 轮）**：覆盖 17 项系统调用、IPC 与文件吞吐测试，相对 SROS2 的平均开销仅为 **3.98%**。单项中 Null IO（+11.7%）、`sig install`（+10.3%）、RPC/TCP（+6.3%）、`2p/0k ctxsw`（+5.8%）偏高，而 UDP（+1.0%）、TCP（+1.0%）及文件创建/删除吞吐量降幅均控制在 **0.7%–2.0%**。

## 隐含假设与批判性分析

- **审计覆盖率与物理功能安全（Safety）张力（§3.2.3，§6）**：虽然实测运行时触发的 `libc` 接口远少于静态可达集（如 `move_group` 为 16 vs. 186），但依赖 audit mode 观测生成 `ESROS2-SCgate` 策略意味着任何未在测试期覆盖到的冷门错误处理或异常分支一旦在真实机器人运行中调用了未授权 `libc` 接口，enforcing mode 会直接终止节点进程，这对机械臂、无人车等实时物理系统的安全停机与可靠性构成潜在风险。同时，一旦应用获准通过 `ESROS2-SCgate` 调用 `socket` 或 `fopen`，策略函数的严谨程度将直接决定是否仍留有隐蔽信道。
- **TCB 规模与定制内核 `kfunc` 的部署权衡（§2.2，§4，§9）**：`ESROS2-TCB` 将整个 ROS2 用户态栈（`rclcpp`/`rcl`/`rmw`/DDS）连同 `libc`、`libstdc++`、`libm` 一并纳入可信基，意味着这些底层库自身的解析或内存安全漏洞仍处于隔离边界内部。此外，自举阶段为了绕开 eBPF 验证器限制而在内核引入自定义 `kfunc` 执行 SHA256 校验（§4），在生产环境中仍要求内核支持相应 `kfunc`（或加载辅助内核模块），一定程度上折损了纯 eBPF 方案“零内核改动即插即用”的便携性。
- **静态链接、JIT 与多语言运行时盲区（§2，§3.2.2，§3.2.3，§4）**：当前设计依赖动态链接 GOT/PLT 改写与 `dlopen` 拦截，无法防护静态链接 `libc` 的二进制（§3.2.3）；原型在异常与异步支持上主要面向 C++，尚未涵盖 `setjmp`/`longjmp`，也未在基于解释器或 JIT 的 `rclpy`/`rcljava` 大型应用中验证跨语言运行时与代码页只读不变量（W^X）的兼容性。硬件实现当前绑定 Linux + x86-64 Intel MPK/CET。
- **模型外攻击面（§2.2）**：不改变系统调用足迹的数据篡改（如被攻破传感器节点在合法 topic 下发布伪造坐标，或利用既有合法系统调用轮廓实施攻击）需结合控制流完整性（CFI）或数据流完整性（DFI）；跨应用微架构侧信道与隐蔽信道亦明确在威胁模型之外。

## 关联脉络

- **ROS2 安全机制演进**：直接构建于 [[SROS2]]（TLS 加密与 manifest topic 授权）之上并修补其绕过漏洞；与从 OS 强制访问控制视角约束节点间端到端信息流的 [[ROS-AppArmor]]、[[Privaros-CCS20]] 形成“**进程内系统调用上下文隔离 vs. 跨节点全局流控**”的互补防线。
- **进程内隔离与系统调用沙箱**：融合了 [[Intel-MPK]] 与 [[ERIM-USENIXSec19]] 的双域隔离及二进制指令消除思路，并借助内核 [[eBPF]] 检查弥补 [[Jenny-USENIXSec22]] 所揭示的纯 PKU 沙箱系统调用绕过缺陷；在技术定位上可与同届基于加载期二进制重写和 CET Shadow Stack 的通用拦截框架 [[IBTpoline-ATC26]]，以及传统 [[seccomp-BPF]]、基于控制流模型的上下文沙箱对照阅读。
