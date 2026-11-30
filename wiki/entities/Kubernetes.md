---
type: entity
title: Kubernetes
kind: system
aliases: ["Kubernetes", "K8s"]
tags: [container-orchestration, cluster-scheduling, autoscaling, serverless, resource-management]
updated: 2026-11-30
---

# Kubernetes

**Kubernetes**（常简称为 **K8s**）是开源容器编排与集群资源管理平台，提供声明式控制面（CRD / Controller）、节点代理（Kubelet）、调度器扩展框架（Scheduler Plugin）、命名空间隔离及水平自动扩缩容（HPA）等核心原语。在当前 Wiki 收录的 ATC 2026 论文中，Kubernetes 既是云原生预置资源与弹性调度系统的扩展底座及关键对比基线，也是多篇容器隔离、迁移、推理缓存与性能回归研究的核心基础设施语境。

---

## 系统定位与扩展切入点

结合 Wiki 相关论文与概念页（[[Cluster-Scheduling]]、[[Autoscaling]]、[[Resource-Oversubscription]]、[[Serverless-Cold-Start]]），Kubernetes 在云原生系统研究中的主要切入点包括：

1. **声明式控制面与调度器扩展**：借助自定义资源（CRD）控制器与 Scheduler Plugin 机制，可在不改动核心控制面与 CNI 网络栈的前提下引入跨层资源池管理、超卖感知装箱与自定义 Pod 生命周期状态机。
2. **节点级生命周期与 `cgroup` 资源隔离**：Kubelet 负责 Pod / container 两级 `cgroup` v2 树创建与动态配额下发，其节点侧执行路径直接影响并发冷启动延迟及预置容器的资源隔离精度。
3. **单层弹性基线（HPA）与多租户边界**：Horizontal Pod Autoscaler（HPA）常作为标准单层自动扩缩容对比基线；Pod 抽象、Sidecar 模式与命名空间（Namespace）则构成云上弹性服务运行与隔离的基本假设。

---

## ATC 2026 论文中的使用、扩展与批判

### 核心实现与基准对比：[[Unipool-ATC26]]

[[Unipool-ATC26]] 直接基于 **Kubernetes** 与 [[Kata-Containers]]（Azure Linux 3 VM、containerd 2.1.6、Kata 3.19.1、Cilium 1.16.5）实现跨层统一预置资源（PPR）管理系统，并在仿真评估中将 Kubernetes HPA 作为代表性单层对比基线：

- **三处非侵入式原型扩展（§4）**：Unipool 无需修改 CNI 网络、容器运行时内核、镜像格式或其他控制面组件，仅对 Kubernetes 栈做三项扩展：
  1. **PPR Controller**：监听自定义资源 `PreProvisionPool`（CRD），通过注解驱动 Pod 在 `pending → booting → active` 三态间流转，负责池规模计算、驱逐感知激活及 VM 扩缩容。
  2. **Kubelet Patch**：在状态切换时动态更新 [[Kata-Containers]] 的 Linux `cgroup` v2 配额——`booting` 阶段分配启动包络（250 millicores、256 MiB），`idle` 预置阶段收紧为空闲包络（100 millicores、64 MiB）以满足最小资源预留（MRR），`active` 激活时恢复用户请求的完整配额。
  3. **Scheduler Plugin**：基于到达压力（AP）感知的超卖视图而非原始 Pod 请求进行装箱调度，将调度记账与运行时 cgroup 执行彻底解耦。
- **单层 HPA 局限与量化对比（§2.3–§2.4、§5.3）**：论文回放生产轨迹指出，Kubernetes HPA 等单层方案无法感知上下层间的空闲预置状态，难以跳出“部署延迟 vs. 资源浪费”的权衡困局；在 24 小时 FaaS + CaaS 混合轨迹大规模仿真中，Unipool 相比 Kubernetes HPA 将 FaaS 平均部署延迟降低 **20.9%**、冷启动次数减少 **24.4%**，将 CaaS 平均部署延迟降低 **71.4%**、冷启动次数减少 **72.4%**。

### 其他 ATC 2026 论文中的相关语境

| 论文 | 关联方式 | 核心内容 |
| :--- | :--- | :--- |
| [[XCG-ATC26\|XCG]] | **Pod 两级拓扑支持与 Kubelet 适配** | 将 XCG domain 深度设为 2 以支持 Kubernetes **Pod / container** 两级 `cgroup` v2 组织（域根对应 Pod 边界、子目录对应容器）；同时指出由于 XCG 改用目录 `ioctl` 配置且不生成传统属性文件，Kubelet 需适配新接口或回退原生路径 |
| [[HybridFaaS-ATC26\|HybridFaaS]] | **Serverless 执行底座与 Sidecar** | 基于 [[Knative]] 构建 GPU Serverless 推理系统，并将每卡本地调度器中的 Batch Generator 作为 Kubernetes **sidecar** 容器运行 |
| [[SwiftBaton-ATC26\|SwiftBaton]] | **调度驱动的迁移需求背景** | 以 Kubernetes、[[Borg]] 等调度器为提升资源利用率或应对维护缩容而频繁迁移有状态容器的云平台场景为研究动机 |
| [[CacheFS-ATC26\|CacheFS]] | **多租户基础设施隔离边界** | 其云推理缓存集群内部控制面与数据面采用明文传输，当前依赖 VPC 与 Kubernetes 命名空间提供多租户基础设施隔离边界（§6.3） |
| [[Scalpel-ATC26\|Scalpel]] | **开源回归实证样本** | 将 Kubernetes 纳入 11 个主流开源服务端项目的 98 例真实性能回归实证调研，并指出其完整基准套件动辄耗时 4 至 24 小时以上，难以在每次提交后执行 |

---

## 关联页面

- 核心论文：[[Unipool-ATC26]]
- 相关论文：[[XCG-ATC26]]、[[HybridFaaS-ATC26]]、[[SwiftBaton-ATC26]]、[[CacheFS-ATC26]]、[[Scalpel-ATC26]]
- 相关系统与概念：[[Kata-Containers]]、[[Knative]]、[[Borg]]、[[Linux-Cgroup]]、[[Cluster-Scheduling]]、[[Autoscaling]]、[[Resource-Oversubscription]]、[[Serverless-Cold-Start]]
