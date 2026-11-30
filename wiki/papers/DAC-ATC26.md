---
type: paper
title: DAC：绕过 Android 系统服务以加速 UI 响应的内核—应用协同设计
full_title: "Bypassing Android System Services for Fast UI Responsiveness: A Kernel-Application Co-Design Approach"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857121.pdf]]"
source_md: "[[3828523.3857121.md]]"
tags: [android, kernel-bypass, ui-responsiveness, display-system, kernel-application-codesign]
updated: 2026-11-29
---

# DAC：绕过 Android 系统服务以加速 UI 响应的内核—应用协同设计

> **原题**：Bypassing Android System Services for Fast UI Responsiveness: A Kernel-Application Co-Design Approach

## 核心问题与洞察

现代移动操作系统的事件驱动交互高度依赖低延迟的输入捕获与界面渲染，但现有显示架构（无论是集中式的 X-Window 还是 Android 的 APP-Service 模型）均将关键交互路径置于用户态系统服务的中介之下（§1、§2.1、图 1）。在 Android 中，触摸等输入事件必须经过内核驱动、文件节点、用户态 `InputFlinger` 解析并通过 Binder IPC 派发给应用；应用渲染完成的图形缓冲区则必须通过 IPC 提交至 `SurfaceFlinger` 进行软件/调度合成，再交由 `HWComposer` 提交给显示驱动（§2.1、图 1(b)）。

作者在 Android 14 真机平台上对 1,000 次流行应用交互事件进行延迟拆解，揭示了用户态系统服务导致高延迟与扩展性恶化的核心根源（§2.2、图 2）：
1. **输入路径瓶颈**：`InputFlinger` 的处理与 IPC 开销单独占据端到端输入延迟的 **78% 以上**。
2. **显示路径瓶颈**：`SurfaceFlinger` 的合成及前置 IPC 消耗了端到端显示延迟的 **接近 49%**。
3. **竞争与单点故障**：用户态服务在多任务 CPU 竞争下易被抢占或发生优先级反转，导致上下文切换、缓冲区拷贝与文件接口串行化开销剧增，甚至成为拖垮整机 UI 响应（Slow UI Responsiveness）的单点瓶颈（§1、§2.2、§5.3）。

在对比了「仅优化系统服务」「用户态去中心化合成（如 Wayland）」与「共享内存/环形缓冲区（如 `io_uring`）」等替代方案后（§2.3、表 1），作者指出仅在用户态引入优化或通用异步 I/O 仍将 `InputFlinger`/`SurfaceFlinger` 留在关键路径上，无法解决窗口管理、`z-order` 与硬件平面合成的本质瓶颈。**核心洞察**在于提出 **Direct App Control（DAC）** 内核—应用协同设计（§1、§3.1）：彻底绕过 `InputFlinger` 与 `SurfaceFlinger`，将其职责切分为内核态的 **Screen Manager** 模块与进程地址空间内的 **Screen 段及适配库**，使未修改的 Android 应用能够直接通过内存与内核 DRM 接口完成输入消费与帧提交，从关键路径上消除 IPC 与用户态服务调度开销。

---

## 核心设计

DAC 通过进程内存布局扩展、内核 Screen Manager 模块及应用侧兼容库三部分协同重构输入与显示管线（§3–§4、图 1(c)、图 3–10）：

### 1. 进程内存布局扩展与无侵入适配（§3.2、§4、图 3）
- **新增 Screen 段**：在传统进程虚拟内存布局（Stack、Heap、Data、Code）基础上，于内核 `task_struct` 与 `mm_struct` 中引入 `screen_segment`（内核修改仅 22 LoC，§4）。该段记录应用逻辑窗口的矩形几何元数据（`top`、`left`、`height`、`width` 与层级 `z-order`），并持有进程空间内三块专用缓冲区的指针：**Input Event Buffer**（接收内核输入事件）、**Vsync Signal Buffer**（接收垂直同步信号）与 **Surface Buffer**（存放渲染帧）。
- **应用侧线程与库适配**：修改应用底层的 `MainThread` 与 `AsyncThread`（直接从本地 Input Event Buffer 拉取输入事件）以及 `RenderThread`（通过显示库从本地 Vsync Signal Buffer 获取同步信号并将图形缓冲区句柄直交内核，线程改造共 265 LoC，§4），而对上层视图树（view tree）回调与开发者 API 保持完全不变，确保现有应用零代码修改直接受益。

### 2. 内核 Screen Manager 与窗口抽象（§3.3、§3.4.2、§4、图 4、图 6）
- **核心数据结构**：Screen Manager 作为 Linux 内核模块实现（734 LoC，§4），维护三类核心结构（图 4）：**window list**（记录各 PID 注册窗口的坐标、尺寸与 `z-order`）、**event queue subsystem**（输入事件队列与 Vsync 信号队列）与 **buffer handler list**（待合成图形缓冲区句柄列表）。
- **进程派生即注册**：新增系统调用 `add_window(id, left, top, height, width, zorder)`（系统调用表扩展共 152 LoC，图 6），并在 `do_fork` 中触发调用以绑定进程 PID 与内核窗口，同时在注册阶段完成屏幕区域合法性与权限校验。

### 3. 绕过 InputFlinger 的输入管线（§3.4、图 5、图 7–8）
- **统一输入捕获（§3.4.1、图 5）**：利用 Linux 输入子系统的 **input compatibility layer** 作为各类硬件驱动（触控屏、键鼠等）的天然汇聚点，仅修改该层接口（驱动层总改动 54 LoC）即可统一捕获所有原始输入事件并送入 Screen Manager 队列，避免逐一改动厂商驱动。
- **坐标路由与直接拷贝（§3.4.3、图 7）**：Screen Manager 根据事件坐标 `(x, y)` 遍历 window list，按最高 `z-order` 定位前景目标窗口；应用侧调用新增系统调用 `fetch_event(char __user * event_buffer)`，内核通过 `copy_to_user` 将事件直接写入目标进程的 Input Event Buffer，跳过文件节点锁与 Binder IPC。
- **进程内事件翻译与视口同步（§3.4.4、图 8）**：为兼容丰富的 Android 输入设备语义，DAC 将原 `InputFlinger` 中的 C++ 库 `LibEventHub` 与 `LibInputReader` 封装进进程空间，在检测到新设备类型时动态创建对应 `InputMapper`；同时引入跨 Java/JNI 层的 `LibInputManager` 向 `WindowManager` 服务同步动态视口（viewport）变更（用户态 Java/JNI/C++ 库合计 23,013 LoC，表 3）。

### 4. 绕过 SurfaceFlinger 与 HWComposer 的显示管线（§3.5、图 9–10）
- **Vsync 信号直达（§3.5.1、图 9）**：省去原有 `HWComposer` 轮询线程与 `SurfaceFlinger` 内部 5 个协作线程（DispSync、Event 线程、Looper 等）的多跳转发，由内核 Screen Manager 直接调用 `drm_crtc_wait_one_vblank` 与 `drm_crtc_vblank_count` 从 DRM 显示驱动获取 Vsync，并写入进程 Vsync Signal Buffer。
- **图形缓冲区直交与内核 DRM 合成（§3.5.2–§3.5.3、图 10）**：改造应用侧 `BufferQueueProducer`，由 `RenderThread` 经 `LibDRM`（`drmModeSetCrtc`、`drmModeSetPlane`）将渲染好的图形缓冲区句柄直接提交至 Screen Manager。每个 Vsync 周期到来时，Screen Manager 按 `z-order` 从后向前遍历活跃窗口，调用 DRM 原子模式设置（`drmModeAtomicCommit`）优先将各窗口缓冲区绑定至硬件叠加平面（overlay planes）；当重叠窗口数量超出硬件平面上限时，余下缓冲区通过 DRM render node 交由 GPU 合成为单个中间平面，实现遮挡裁决与呈现的一体化。

### 5. 内核态安全与隔离机制（§3.6、表 2）
- **空间与权限隔离**：进程 Screen 段受硬件 MMU 隔离防止跨进程窃取；`add_window` 根据调用进程 UID 限制最大 `z-order` 并阻止占领系统保留屏幕区域。
- **防劫持与防注入**：基于内核权威 `z-order` 路由输入事件，且显式校验并拒绝透明或零尺寸窗口，从根源阻断可绕过 `WindowManager` 检测的点击劫持（tapjacking）；同时要求输入事件携带硬件同步标记，丢弃无有效硬件标记的事件以防御软件合成的触控注入攻击。
- **显示边界校验**：Screen Manager 仅存储 DRM 缓冲区句柄而非裸指针，结合内核维度的边界检查、区域裁剪与 DRM 原子提交，防止越界绘制或半成品帧显示，并与原有 SELinux 强制访问控制正交互补。

---

## 关键证据

作者在 **LubanCat-5-RK3588** 开发板（4× Cortex-A76 + 4× Cortex-A55、ARM Mali-G610 GPU、16 GB LPDDR4X、Android 14 AOSP、1920×1080 10.1 英寸 HDMI 显示屏与 USB 触控，配 UNI-T 0.01 V/0.01 A 精度功率计，§5.1、表 4、图 11）上实现了总计 24,231 LoC 的原型（其中 OS 内核及线程核心改动仅 1,218 LoC，表 3），选取 Google Play 4 类（聊天、电子书、视频、游戏）共 12 款热门未修改应用与 `monkey` 负载对比原生 `Android_14`（§5.1）：

- **端到端延迟大幅削减（§5.2、图 12–13）**：
  - **输入延迟**：跨全部分类均值从 `Android_14` 的 **0.66 ms** 降至 DAC 的 **0.06 ms**，降低 **90.91%**。
  - **显示延迟**：均值从 **14.91 ms** 降至 **1.80 ms**，降低 **87.93%**。
- **高并发后台多任务扩展性（§5.3、图 14）**：在前台电子书应用持续交互的同时将并发后台应用从 1 个增至 32 个：
  - `Android_14` 输入延迟从 0.24 ms 恶化至 **0.98 ms**（增幅超 300%），显示延迟从 13.43 ms 飙升至 **67.32 ms**（近 5 倍增长，总交互延迟达 68.30 ms，突破 4 个 60 Hz VSYNC 周期导致明显卡顿）。
  - DAC 的输入延迟始终稳定在 **约 0.06 ms**，显示延迟稳定在 **约 1.8 ms**（总延迟 1.86 ms，甚至远低于 120 Hz 屏幕的 8.33 ms VSYNC 阈值）。
- **系统资源与功耗收益（§5.4、图 15–16、表 5）**：
  - **常规交互（图 15）**：移除 `InputFlinger` 与 `SurfaceFlinger` 常驻进程后，整机内存占用从 1522.20 MB 降至 1471.71 MB（降低 **3.32%**），CPU 利用率从 65.89% 降至 52.11%（降低 **20.92%**），功耗从 7.60 W 降至 7.26 W（降低 **4.43%**）。
  - **高刷显示密集型负载（视频通话，表 5）**：在 WhatsApp、Zoom 与 Google Meet 三款应用中，DAC 将平均功耗从 9.18 W 降至 7.09 W（降低 **22.77%**），CPU 利用率从 107.38% 降至 69.80%（降低 **34.99%**），内存占用从 1841.92 MB 降至 1774.52 MB（降低 **3.66%**）。
  - **8 小时混合长程评测（图 16）**：交替进行息屏待机与 5 组 50 分钟混合前台会话（含 8 个后台常驻应用），待机功耗差约 2.3%；活跃阶段节能随渲染强度显著放大，功耗降低 **14.35%–24.85%**，CPU 占用降低 **23.21%–35.02%**，内存降低 **3.93%–4.29%**。

---

## 隐含假设与批判性分析

1. **进程派生期静态窗口注册与 Android 动态多窗口模型的语义张力**：DAC 在 `do_fork` 阶段通过 `add_window` 注册窗口矩形区域与 `z-order`（§3.4.2）。然而在真实 Android 生态中，应用进程通常由 `Zygote` 预派生，单个进程内会动态创建/销毁多个 `Activity`、软键盘（IME）、系统弹窗、分屏及画中画窗口，窗口几何与 `z-order` 随生命周期高频演化。虽然文中通过 `LibInputManager` 同步视口变更，但未充分交代运行时窗口增删、尺寸动态重排及跨进程动画期间内核 `window list` 的更新协议与锁竞争表现。
2. **复杂系统合成特效与无障碍/录屏等生态能力的缺失边界**：传统 `SurfaceFlinger` 与 `HWComposer` 除基础平面叠加外，还负责跨应用窗口转场动画、高斯模糊/圆角阴影、色彩管理、系统级截屏录屏（`MediaProjection`）以及面向无障碍服务/自动化测试的软件事件注入。DAC 策略明确丢弃无硬件同步标记的软件注入事件（§3.6），且将硬件平面不足时的合成回退至 DRM render node（§3.5.3），其对复杂 GPU 特效、系统级屏幕共享及自动化测试工具（如部分基于软件注入的辅助功能）的兼容边界有待进一步补齐。
3. **测试硬件选型与闭源驱动生态的落地门槛**：作者在 §5.1 明确说明选择 RK3588（外接 HDMI 屏与 USB 触控）是因为无法获取高通骁龙（Qualcomm Snapdragon）等主流消费级 SoC 的闭源 GPU 与显示驱动源码。此外，性能测试采用 `monkey` 每 10 秒触发一次的轻度节奏（§5.1），高帧率重负载游戏或密集手势滑动下内核 DRM 平面回退 GPU 合成时的开销分布并未单独拆解；方案向商业移动端上游推进仍面临厂商专有显示栈的现实壁垒。
4. **内核可信计算基（TCB）与故障隔离域的权衡**：尽管 Screen Manager 仅新增 734 LoC 且剔除了历史漏洞较多的用户态系统服务（§3.6），但将输入队列、Vsync 轮询、DRM 合成调度乃至与 GPU render node 的交互全部纳入内核上下文执行，意味着原本仅会导致系统服务重启恢复的边界异常或驱动交互故障，在 DAC 下可能直接演变为内核崩溃（Kernel Panic）。

---

## 关联脉络

- **内核旁路与关键路径去中介化**：DAC 延续了操作系统中通过 [[Kernel-Bypass]] 与内核—应用协同消除用户态服务代理及 IPC 开销的经典思想（§1、§2.3），但与专注网络/存储的 `io_uring` 或用户态协议栈不同，本文指出通用环形缓冲区无法替代显示子系统的 `z-order` 裁决与 DRM 平面编排，从而选择将轻量控制面下沉至 Linux 内核 [[DRM-KMS]] 栈与进程 [[Screen-Segment]] 内存映射。
- **移动与桌面显示系统演进**：直接面向 [[Android]]（[[InputFlinger]]、[[SurfaceFlinger]]、[[HWComposer]]）的 APP-Service 架构痛点，并与集中式 [[X-Window]] 及去中心化用户态合成器 [[Wayland]] 形成架构谱系对照（§2.1、§2.3、§6、表 1）。
- **操作系统安全与隔离机制**：在绕过用户态可信代理的背景下，通过扩展 `task_struct`/`mm_struct` 边界检查、硬件同步标记校验与 DRM 原子提交实现内核态防劫持与防注入，与 [[SELinux]] 等传统强制访问控制机制协同工作（§3.6、表 2）。
