![](images/e8b0ac3becf1ca095f3b5a917ae1cc633476dbd12d407cd1cdeb2a71326a5528.jpg)

# Empower Programmable Pipeline for Advanced Stateful Packet Processing

Yong Feng and Zhikang Chen, Tsinghua University; Haoyu Song, Futurewei Technologies; Yinchao Zhang, Hanyi Zhou, Ruoyu Sun, Wenkuo Dong, Peng Lu, Shuxin Liu, and Chuwen Zhang, Tsinghua University; Yang Xu, Fudan University; Bin Liu, Tsinghua University

https://www.usenix.org/conference/nsdi24/presentation/feng-yong

This paper is included in the Proceedings of the 21st USENIX Symposium on Networked Systems Design and Implementation.

April 16–18, 2024 • Santa Clara, CA, USA

978-1-939133-39-7

Open access to the Proceedings of the 21st USENIX Symposium on Networked Systems Design and Implementation is sponsored by

King Abdullah University of Science and Technology

# Empower Programmable Pipeline for Advanced Stateful Packet Processing

Yong Feng<sup>1†</sup>, Zhikang Chen<sup>1†</sup>, Haoyu Song<sup>2</sup>, Yinchao Zhang<sup>1</sup>, Hanyi Zhou<sup>1</sup>, Ruoyu Sun<sup>1</sup>, Wenkuo Dong<sup>1</sup>, Peng Lu<sup>1</sup>, Shuxin Liu<sup>1</sup>, Chuwen Zhang<sup>1</sup>, Yang Xu<sup>3</sup> and Bin Liu<sup>1</sup>

<sup>1</sup>Tsinghua University, <sup>2</sup>Futurewei Technologies, <sup>3</sup>Fudan University

## Abstract

Programmable pipeline offers flexible and high-throughput packet processing capability, but only to some extent. When more advanced dataplane functions beyond basic packet processing and forwarding are desired, the pipeline becomes handicapped. The fundamental reason is that most stateful operations require backward cross-stage data passing and pipeline stalling for state update and consistency, which are anomalous to a standard pipeline. To solve the problem, we augment the pipeline with a low-cost, yet fast side ring to facilitate the backward data passing. We further apply the speculative execution technique to avoid pipeline stalling. The resulting architecture, RAPID, supports native and generic stateful function programming using the enhanced P4 language. We build an FPGA-based prototype to evaluate the system, and a software emulator to assess the cost and performance of an ASIC implementation. We realize several stateful applications enabled by RAPID to show how it extends a programmable dataplane’s potential to a new level.

## 1 Introduction

Dataplane devices equipped with high-performance, programmable switch chips are changing the landscape of networks in a profound way. More and more potentials, from realizing customized forwarding and middlebox functions to enabling in-network computing applications, are unleashed. The high-throughput demand makes the hardware Match-Action Table (MAT) pipeline [23] the chief choice of the switch chip architecture. For example, Intel Tofino [7] and Broadcom Trident [2] are both pipeline-based. Pipeline is also used in high-performance NIC (e.g., PANIC [38], nanoPU [33], and RingLeader [37]) for packet processing. Although a pipeline has unmatched throughput, it assumes a forward processing flow, impeding the efficient support for stateful functions essential to many valuable applications.

A stateful dataplane function can be generalized as an Extended Finite State Machine (EFSM) [42]. The state of a packet is read from a flow state table; the corresponding actions are executed based on the current state and input; the action may result in a state update, which is written back to the state table. We discuss several real use cases in Sec. 2.1.

Trivial stateful functions (e.g., counter) can be realized as atomic operations using registers in a single pipeline stage. However, Most stateful functions need state writeback beyond the capability of a pipeline. For such functions, determining the next state often requires multiple actions and table accesses, causing delayed cross-stage state writeback. For certain applications [35,40], the size of state tables size surpasses the memory capacity of a single stage, compelling cross-stage table writebacks even with straightforward logic. To preserve state consistency, potentially impacted packets are blocked until writeback completion. The only recourse for data writeback is recirculation (i.e., looping the data back to the head of the pipeline). Both these inefficiencies can reduce the pipeline throughput to an unacceptable level.

Pure pipelines therefore falter in supporting stateful packet processing. There is a clear call for a new chip architecture that prevents pipeline stalls while facilitating fast, unobtrusive packet and data backtracking. One tentative method decouples the stage processors by placing all tables in a separate memory pool, allowing stages to interface with the same table, obviating writeback paths. However, pipeline stalling persists, accompanied by notable interconnection expenses and table access scheduling intricacies [26].

In this paper, we target a cost-effective, high-performance solution for arbitrary stateful functions via the MAT pipeline. We augment the pipeline with a simple side ring and make each pipeline stage interface with it. On the ring, data flows in the reverse direction of the pipeline, providing a fast backward communication path. The new architecture, Ring-Augmented PIpeline Dataplane (RAPID), is illustrated in Fig. 1. RAPID introduces a new “dataplane writable table” abstraction to enhance the programming language such as P4 [22] for flexible and easy stateful function composition and implementation.

![](images/247cbd87489d5ee1785c580266b928e5d8a47e0e700b2f929ba27115592f4d60.jpg)  
Figure 1: RAPID high-level architecture.

The ring serves two main purposes. First, it provides a fast path for new state writebacks to an earlier pipeline stage. Second, it is used to handle the failures of speculative execution. The speculative execution allows packets of the same flow to enter the pipeline without being blocked. But once the state is changed, the packets that read the stale state are resubmitted to the first stage of the stateful function through the ring for reprocessing, avoiding expensive packet recirculation.

This paper presents the design, implementation and evaluation of RAPID. Our key contributions are as follows:

• Cross-stage table writeback: The architecture support and language abstraction enable programming stateful functions on a pipeline-based dataplane;

• Speculative execution: RAPID uses it and ring-based failure resubmission to ensure state consistency and good pipeline throughput.

• Multi-level consistency support: RAPID supports different consistency levels based on application needs.

We prototype RAPID on FPGA and evaluate its cost and performance. Estimations for area and power are made for a 45nm ASIC setup [10]. We enhance the P4 language for stateful functions, developing its compiler. A software ASIC emulator is used to emulate RAPID’s behavior for parameter tuning and performance insights. Several use cases demonstrate the capability of RAPID.

The remaining of the paper is organized as follows. Sec.2 outlines stateful processing needs and our architectural rationale. Sec.3 reviews prior work. The architecture of RAPID is elaborated in Sec.4. Sec.5 presents the enhanced P4 language and compiler issues. Implementation and evaluations appear in Sec.6 and Sec.7. We discuss design choices in Sec.8 and conclude in Sec.9.

## 2 Background

## 2.1 Motivating Stateful Functions

Stateful functions are ubiquitous in network applications. The generic support for stateful functions enriches the programmable network dataplane devices, as embodied in the following motivating use cases.

• Stateful Load Balancer. Load balancers (LBs) are pivotal in cloud networks, where stateful LBs preponderate over stateless ones due to their flexibility [19, 34, 40, 62]. LBs need to ensure connection affinity. If a packet matches an existing flow in the state table, it adopts the old connection; otherwise, it triggers a strategy to set up the connection with a new server, and subsequently updates the state table. The strategy may entail intricate logic. Typically, the state table is updated through a controller, inducing queue buildup and lower throughput. Recent efforts [19, 40] champion dataplane-centric solutions, but when applied on a pipeline architecture, these necessitate cross-stage data writebacks.

• DDoS Detection and Mitigation. DDoS attacks (e.g., TCP SYN floods) persist as major security concerns. Conventional server or middlebox solutions are costly and constrained in throughput [63]. Thus, in-network dataplane solutions start to gain traction [31, 36, 39, 59, 63]. However, prevalent switch-driven DDoS defenses [1, 12, 27, 63] often lean on controllers or middleboxes for detection. We advocate a pure dataplane solution for better performance and efficiency. Packets undergo initial categorization using list tables (denylist, allowlist, graylist) and subsequent analysis by a detection module. This module, possibly a sketch or header-check series, re-categorizes suspicious packets from the allowlist to graylist. Such a method necessitates crossstage writebacks in a pipeline to update tables.

• Traffic Shaping and Policing. Traffic shaping and policing are essential in enforcing Quality of Service (QoS) policies and ensuring optimal bandwidth allocation. During the process, packets are first classified by user-defined header fields, and then evaluated by rate control or scheduling algorithms based on the current queue or link status. Next, packets are queued or dropped, and the queue status is updated (i.e., a writeback to the evaluation module). In this case, the writeback would be from the egress pipeline to the ingress pipeline. Since the seminal work of PIFO [51], many efforts have been made to make packet scheduling programmable [18, 45–47, 61]. However, most of them cannot avoid data writebacks. On today’s pipeline-based chips, these schemes have to use packet recirculation or approximation which influences the scheduling performance or accuracy.

• Stateful Firewall with Connection Tracking. A stateful firewall tracks active connections, discerning malicious traffic via flow context and a finite state machine. It consults a table to determine if a packet belongs to a current connection, updating connection details as necessary. For new packets, predefined rules dictate connection permission. Approved connections prompt state table updates with details like flow ID. Given complex state transitions and inter-module messaging, a direct dataplane pipeline cannot be realized without cross-stage data writebacks.

• Heavy Hitter Detection. Top-K heavy hitters aid in traffic routing, engineering, and real-time monitoring [20,32,52,56]. For in-dataplane detection, the sizable hash table is spread across multiple pipeline stages. Packets traverse each stage to find an appropriate location, and then the flow data is written back to a chosen stage. Present pipeline devices lean on controllers or packet recirculation for these tasks. A data writeback channel would be both practical and efficient.

## 2.2 Architecture Considerations

We can dissect a stateful function as state lookup, state calculation, and state update processes as shown in Fig. 2. State consistency issues may arise when a packet is updating a state from s0 to s while another packet of the same flow reads the stale state s0. Two major chip architectures (pipeline-based and RTC-based) use different strategies to ensure consistency but so far none are ideal.

![](images/b6d445f87deaf349eb15cd28d23b44bedb0cac26a7f0fae70ea53f4badc03394.jpg)  
Figure 2: Stateful function abstraction.

• Pipeline-based Architecture. For a pipeline, there is no direct dataplane path for state updates if the function occupies more than one stage. Single-stage stateful functions [42] or atomic stateful functions [51] limit the scope of applications. Due to the unpredictable complexity of stateful functions, it is implausible to try to design a single stage processor to support an arbitrary stateful function which could make the resource intractable.

The existing architectures (e.g., FlowBlaze [42]) assume that all packets entering a stateful function may change the state, and to guarantee state consistency (i.e., avoid reading stale states), they block all the subsequent packets during the stateful processing of a packet, which creates a performance bottleneck. However, stateful functions often target a flow subset; distinct flows may access separate states, and packets within the same flow might not modify the state [41, 42, 63]. Therefore, it is rare for back-to-back packets to concurrently read and update the same state. Speculative execution techniques can prevent pipeline stalls. Once a speculative failure happens, reprocessing affected packets is essential for state consistency, manifesting another backward data passing requirement. Packet recirculation, retracing the whole pipeline, or controller detours involving a slower path are suboptimal. A dataplane path for fast and direct data writeback is desired.

• RTC Architecture. The Run-to-Completion (RTC) mode on multi-core, multi-thread processors (e.g., Trio [60] and dRMT [26]) supports stateful functions, but requires complex access scheduling and table locking to ensure state consistency if shared memory is used. To prevent state inconsistency during state calculation, the conflict-avoidance algorithm in dRMT needs to schedule halts for the cores with data dependency. Trio uses read-modify-write engines to do stateful operations. However, a long latency in state access (from read to write) results in extended suspension for other threads. Alternatively, each thread can maintain its own copy of the state table, but this demands table synchronization and consumes much more memory.

• Consistency Levels. Depending on applications, state consistency can be either strict or loose. For instance, a stateful firewall may tolerate a transitory state inconsistency whereby some packets employ outdated states [30]; on the contrary, NAT and MAC learning demand strict consistency to guarantee accurate packet processing and forwarding [62]. Enforcing strict consistency requires more resource and may affect the throughput. A good design should be able to adapt to the application requirements with a sound tradeoff.

• Ring Topology. When unidirectional data passing is the predominant communication pattern, a ring is the simplest and most efficient interconnection topology. On a unidirectional ring, there exists a unique path for a node to send messages to another node. Although a crossbar or other interconnection networks can provide more flexible communication paths [26, 28], they are an overkill to our problem and incur high implementation cost.

## 2.3 Traffic Trace Analysis

Before delving into the new architecture details, under various traffic traces and the assumption of different stateful processing latency cycles, we test the pipeline’s throughput and latency using the conventional blocking scheme to expose the problem and motivate our work.

We collect 10 traffic traces (Table 8 in Appendix A) from campus, data center, and IoT networks and analyze the flows based on different specifications (i.e., five-tuple and sIP-dIP pair). Ignoring the timestamp, we feed the packets from the traces back-to-back into a 1GHz 64Byte pipeline. We define the Conflict Ratio (CR) as the ratio of the packets from the same flow which are spaced less than n clock cycles by packets of other flows, suggesting a potential consistency violation provided the state update latency of a stateful function is n. Table 8 in Appendix A shows the CR results for n = 16. As the value of n increases, maintaining state consistency through packet blocking and pipeline stalling reduces the pipeline throughput progressively.

Flow queues in front of a stateful function can mitigate the Head-of-line blocking (HOL) issue, enabling more flows to process packets in the stateful function pipeline, but may cause inter-flow packet reordering. Consider four queues, each holding 32 packets. The packets are scheduled in a round-robin manner as long as there is no packets of the same queue in the stateful function. We evaluate packet processing throughput and latency multiplication ratio over the stateless processing with five packet traces from Table 8 under varied state update latency cycles, shown in Fig. 3. With fewer cycles (e.g., 20-30 cycles), the queues buffer incoming packets effectively. As cycles rise, queues become overwhelmed, leading to increased packet drops, reduced throughput, and heightened latency that plateaus.

![](images/3160e817e680cc422e946006a95631d02e1614e0d546b23d0da77b0aae0a5c2a.jpg)

![](images/6925d821da091b657a905b0babb19e64506d58f75b14d27d457a6f3d5549d3c4.jpg)  
(a) Throughput.  
(b) Latency ratio.  
Figure 3: Packet throughput and latency under different stateful processing cycles (i.e., state update latency).

Our analysis, as well as the results from others [24], confirms that the state consistency does require pipeline to stall for real traffic. A coarser flow specification makes the problem even more severe. While more flow queues can reduce the HOL blocking probability, the system cost increases. All these point to the conclusion that the speculative execution is not only beneficial, but also imperative.

## 3 Related Work

There have been a long track of works concerning the stateful function support in programmable dataplane. The works range from new abstractions, new chip architectures, and solutions based on existing chips.

• Abstraction. OpenState [21] proposes a dataplane abstraction that uses eXtensible Finite State Machine (XFSM) to do stateful flow processing in switches. It relies on the Open-Flow protocol and has no real hardware support. Fast [41] uses multiple tables to simplify the flow-level state transition. The state transitions need data writeback to previous tables which can only be implemented in software.

• Architecture. Banzai [51] is the first hardware architecture for stateful functions. However, the stateful functions supported are limited to those that can be compiled as an atomic operation in a single pipeline stage. FlowBlaze [42] extends the OpenState abstraction to EFSM and modifies the stage processor of the conventional Reconfigurable Match Tables (RMT) pipeline to support stateful functions that can be implemented in a single stage. Due to the state processing latency, it needs to stall the pipeline for state consistency. SDPA [54] and SDP-CDP [29] use a co-processor to handle packets that need stateful processing and keep the pipeline for stateless processing only. Since a packet can only take one path, the scheme degrades into a software-based solution if most packets require stateful processing. dRMT [26] and Trio [60] are both multi-core-based architectures working in RTC mode. When supporting stateful functions, due to the state writeback and synchronization, their performance deteriorates. Banzai-based MP5 [49] further allows communication between multiple pipelines via crossbars, but it does not solve the cross-stage state writeback problem. Thanos [48] supports multidimensional packet filtering using a series of condition assertions in the pipeline, but it does not involve flow tables and thus cannot support functions that need state tables.

• Solution. The flexible match-action tables for the DPDKbased t4p4s target [50] are dataplane writable, so softwarebased stateful functions can be supported. Lucid [53] is a high-level programming language supporting event-driven dataplane packet processing. It relies on packet recirculation for stateful functions. Deterministic Finite Automaton (DFA) can be used to reduce certain complex stateful functions to basic atomic operations supported by the Banzai architecture [25]. However, its limited capability cannot support most of the use cases we discussed. RIBOSOME [44] leverages external CPUs or FPGAs to perform stateful packet processing. The programmable chip sends the packet headers and payloads to different external devices for processing, and then the processed packets are sent back to the pipeline for packet reassembly and forwarding. The processing latency and system cost are both high.

## 4 RAPID Architecture

## 4.1 Overview

While the concept of a side ring is simple and convenient, many details need to be considered to make it work. A stateful function involves a sequence of stage processors in a pipeline. The first processor $( P _ { R } )$ maintains the flow state table. It retrieves the states of incoming packets, and updates the states of flows as instructed by the last processor $( P _ { W } )$ after the intermediate processors finish the stateful processing and calculate the new states. $P _ { W }$ communicates with $P _ { R }$ through the ring. The “packet” processed in a pipeline is actually just a Packet Header Vector (PHV) which contains the parsed headers and other metadata pertaining to the packet. As shown in Fig. 4, a scheduler module can be configured as a ¨ Read Scheduler (rd\_sched) in $P _ { R }$ or a ≠ Write Scheduler (wr\_sched) in $P _ { W }$ . Each stage processor is attached with a Æ Ring Node Scheduler, which is responsible for resolving access conflicts between different types of data on the ring. Traversing a ring node requires only one cycle in most cases, much faster than the data flow on the pipeline.

We elaborate RAPID by answering the following critical questions:

• How to prevent packets who read stale states from being wrongly processed and forwarded? (Sec. 4.2)

• How to write back the updated states? (Sec. 4.3)

• How to ensure state consistency and in-order processing under speculative execution? (Sec. 4.4)

• How to support different levels of consistency? (Sec. 4.5)

![](images/f7d8f7a6c62c5419e863c9d4e81d91bc4ed8c87896d40e0012a5ccae7a998fe3.jpg)  
Figure 4: RAPID’s architecture.

## 4.2 Stale State Safeguard

Before a new state is potentially calculated and written back, the state may be in a stale condition. Reading a stale state unattended could break the application. To prevent this, a small Content Addressable Memory (CAM) table, dTable, in both rd\_sched and wr\_sched is used to register the “dirty” flows which have packets currently under stateful processing. The search key of dTable is the flow’s state table index (e.g., a flow ID’s hash value). While dTable in wr\_sched is a key-only table, dTable in rd\_sched also contains associated data to keep the information for dirty flow handling (Sec. 4.4).

Once wr\_sched realizes that a packet causes a change of its flow state, the flow is registered in its dTable. Meanwhile, wr\_sched sends the updated state to rd\_sched, as well as notifying rd\_sched to register the flow in its own dTable. For any following packet under speculative execution, if it hits dTable at $P _ { W }$ , it means that the packet reads a stale state and it will be resubmitted to $P _ { R }$ through the ring.

A flow registered in dTable in rd\_sched serves as the safeguard to prevent newly arriving packets of the flow from entering the stateful processing. During its residency, any already admitted packets of the flow would undergo a speculation failure and are resubmitted to $P _ { R } .$ . When all the packets of the flow under speculation failure have been resubmitted, rd\_sched sends a cancel\_dirty signal to notify wr\_sched to remove the flow from its dTable. The flow is removed from local dTable after all its backlogged packets are cleared.

For fairness, the packets of the flows which are not in dTable are processed without blocking. The resubmitted and blocked packets of a “dirty” flow are opportunistically scheduled at free pipeline cycles only. Therefore, a buffer is needed for the resubmitted and blocked packets. Under normal traffic conditions, the switch pipeline is only lightly loaded, leaving enough free cycles to handle the buffered packets.

## 4.3 Fast State Writeback

At $P _ { R } ,$ the state of a packet is retrieved from a flow state table and stored as metadata which can be used as key for further table matching or as parameter for action execution. If the state is updated to a new value, the metadata is marked. If wr\_sched finds the state is updated, the update is uploaded onto the ring for a writeback to $P _ { R }$ . Meanwhile, the flow is registered in dTable to detect speculation failures.

On the ring, the data can usually pass one node per clock cycle. However, it is possible that some other cross-stage table write operations exist, so there can be race condition (e.g., a function’s resubmitted PHV may conflict with another function’s cancel\_dirty signal) delaying the data. A small buffer for the attached stage processor and another for the upstream ring node are allocated for a ring node. The ring node scheduler prioritizes control signals (including writebacks and cancel\_dirty signals) over resubmitted PHVs, and merges the signals if possible.

At the destination ring node, the writeback data is offloaded to $P _ { R } .$ . The flow is registered in dTable and the updated state is written into the flow state table, which is either a TCAM table or an SRAM-based hash table. Updating existing entries is straightforward, while some stateful functions (e.g., MAC learning) require generating and inserting new entries. While it is easy for an SRAM-based table (e.g., using a small stash [42]), it is complicated for a TCAM table. To resolve the priority order, significant calculation and entry relocation may be needed [57,58], incurring an intolerable delay. Fortunately, most use cases do not need TCAM table entry insertion. We leave the solution to this issue as future work.

## 4.4 Speculative Execution

The blocking scheme that blocks every packet before its predecessor completes the stateful processing is too conservative. The improvement that only blocks packets of the same flow for which a packet is under stateful processing is still not good enough: a stateful function using only one stage processor can still result in more than 20% throughput reduction [24].

Instead, we use speculative execution. If a packet is under the stateful processing, the following packets of the same flow can still enter the stateful processing pipeline until the flow is registered in dTable in rd\_sched. The packets under speculation failure must be resubmitted and reprocessed. These measures have some performance impact. The worst case, which is unlikely in reality, happens when a long sequence of back-to-back packets come from the same flow and each packet causes a state transition. Our evaluation shows that in normal cases RAPID maintains a high throughput thanks to the speculative execution.

A speculation failure is handled by three procedures: packet backhauling, packet buffering, and packet releasing, as illustrated in Fig. 6.

Packet Backhauling. Packet backhauling uses the ring to send packets back to $\overline { { P _ { R } } }$ for reprocessing. As shown in Fig. 5, a 4096-bit data bus on the ring is sufficient for transmitting either a PHV or a state data which contains a stateful function ID, a flow state table index (addr), and an updated state value (e.g., our use cases only use 128 bits for the state value). The signal type is indicated by ctrl\_tag: 0b00 for invalid signal, 0b01 for state writeback and cancel\_dirty, and 0b10 for resubmitted PHVs. The destination stage processor’s ID is encoded in the one-hot bitmap dst2.

<table><tr><td colspan="2">Ring Bus</td><td>Width (bits)</td><td>Usage</td></tr><tr><td rowspan="3">control</td><td>dst1</td><td># of processors</td><td>Heartbeat destination</td></tr><tr><td>ctrl_tag</td><td>2</td><td>Signal type</td></tr><tr><td>dst2</td><td># of processors</td><td>Signal destination</td></tr><tr><td>data</td><td>payload</td><td>PHV width</td><td>State index &amp; state value or PHV</td></tr></table>

Figure 5: Ring bus composition.

Packet Buffering. The resubmitted packets need to be buffered in a FIFO queue at $P _ { R }$ and wait for free cycles to enter the pipeline. Since the match-action unit requires a PHV to calculate the table search keys in a stage using the hash module, the buffer for resubmitted packets - Resubmitted packet Buffer (RB), is located before the hash module (Fig. 4).

Newly arriving packets from the pipeline that hit dTable in rd\_sched are kept in PHV Buffer (PB) in rd\_sched. The packets for each flow are linked in a list, and the link pointers are maintained by the corresponding flow entries in dTable.

Once the first packet in RB gets a chance to enter the pipeline, it is moved from RB to PB. In PB, the resubmitted packets for each flow are also linked in a list, and their link pointers are maintained in dTable as well.

rd\_sched can schedule a packet of a flow suffering speculative failure in PB only if (1) all resubmitted packets of the flow have arrived at $P _ { R } ,$ and (2) all the resubmitted packets of the flow in RB have been moved to PB. Condition (2) can only be satisfied after condition (1) has been met. The former is guaranteed by the flow timers (described in the next subsection), and the latter is guaranteed by the resubmitted packet counters, both maintained in dTable. Each time $P _ { R }$ receives a resubmitted packet, the corresponding counter is incremented, and each time a resubmitted packet is moved from RB to PB, the corresponding counter is decremented. A counter value 0 means the condition (2) is met.

Fig. 6 illustrates an example of packet scheduling in rd\_sched. A shows the dTable which has three flows f<sub>1</sub>, f<sub>2</sub>, and $f _ { 3 } ,$ , where “Timer Offset" means the elapsed time since the flow is last blocked or resubmitted (at most T). B shows the current status of RB and PB in which $p ( i , j )$ means the jth packet of $f _ { i } .$ In this example, all the packets of $f _ { 1 }$ have been in PB, but $f _ { 2 }$ and $f _ { 3 }$ each have one packet left in RB (i.e., p<sub>2,2</sub> and $p _ { 3 , 1 } )$ . At this moment, $f _ { 1 }$ and $f _ { 2 } \mathrm { ^ { * } s }$ timers are both expired. In summary, only $f _ { 1 }$ is legitimate to be scheduled.

<table><tr><td rowspan=2 colspan=3>dTableA</td><td rowspan=1 colspan=2>PB (Resubmmited)</td><td rowspan=1 colspan=2>PB (New)</td></tr><tr><td rowspan=1 colspan=1></td><td rowspan=1 colspan=1></td><td rowspan=1 colspan=1>head</td><td rowspan=1 colspan=1>tail</td><td rowspan=1 colspan=1>head</td><td rowspan=1 colspan=1>tail</td></tr><tr><td rowspan=1 colspan=1>f1</td><td rowspan=1 colspan=1>T(expired)</td><td rowspan=1 colspan=1>0</td><td rowspan=1 colspan=1>-1</td><td rowspan=1 colspan=1>-1</td><td rowspan=1 colspan=1>pb[0]</td><td rowspan=1 colspan=1>pb[2]</td></tr><tr><td rowspan=1 colspan=1>f2</td><td rowspan=1 colspan=1>3(expired)</td><td rowspan=1 colspan=1>1</td><td rowspan=1 colspan=1>pb[1]</td><td rowspan=1 colspan=1>pb[1]</td><td rowspan=1 colspan=1>pb[4]</td><td rowspan=1 colspan=1>pb[5]</td></tr><tr><td rowspan=1 colspan=1>f3</td><td rowspan=1 colspan=1>6</td><td rowspan=1 colspan=1>1</td><td rowspan=1 colspan=1>-1</td><td rowspan=1 colspan=1>-1</td><td rowspan=1 colspan=1>pb[3]</td><td rowspan=1 colspan=1>pb[6]</td></tr></table>

![](images/073e0401b6334ee282863e52408c62689938163f4039507afcdbe7401be93011.jpg)  
Figure 6: Scheduling dirty flows at rd\_sched. (f3 in Block Queue; $f 2$ in Suspend Queue;f1 in Schedule Queue.)

Once a flow can be scheduled by rd\_sched , the flow record should be removed from dTable in wr\_sched. To achieve this, rd\_sched sends a cancel\_dirty signal to $P _ { W }$ by setting ctrl\_tag to 0b01, the same as state writeback signal. Because the cancel\_dirty signal carries only a 64-bit index while PHV has 4096 bits, multiple cancel\_dirty signals can be merged with their indices placed in different locations in the payload in Fig. 5. Furthermore, cancel\_dirty signals can also be merged into writeback data, so they share the same ctrl\_tag. This mechanism resolved the potential conflict. Because the control signals have priority in the ring node scheduler, they are never delayed. Assume the pipeline has l stages and the stateful function occupies m stages, the cancel\_dirty signal would traverse l m + 1 ring nodes to reach P<sub>W</sub>. A reasonable design can guarantee the signal reach P earlier than any packet of the addressed flow<sup>1</sup>, to avoid the case that a newly released packet hits the dTable in wr\_sched again and is wrongly resubmitted.

Packet Releasing. From the moment rd\_sched learns a flow changes its state, it needs at least $T = c ( m ) + m + 2$ clock cycles to ensure that the speculative packets of the flow that read the stale state, if any, have all been received and buffered in RB at $P _ { R } ,$ , where m is the number of pipeline stages between $P _ { R }$ and $P _ { W }$ (each ring node takes one clock cycle to pass), $c ( m )$ is the pipeline processing latency on these stages, and 2 accounts for the cycles for uploading and downloading the PHV to and from the ring. This waiting time, T, must be observed by each flow in dTable.

Instead of maintaining a timer for each flow in dTable, we use a First-In-First-Out (FIFO) queue and two clocks to achieve the same goal: the DECREASE clock (D.clk) keeps the remaining waiting time for the first flow to be scheduled, and the INCREASE clock (I.clk) keeps the elapsed time since the arrival of the last packet from one of the flows in dTable. The reason we need only two clocks is that the flows are scheduled in the same order as they are registered in dTable.

![](images/3fc1f81beeb5e3164ac8597258f4728c18031f88534b3e7153bf775a8bee38e7.jpg)  
Figure 7: Achieve per-flow timer with two timers.

We use an example in Fig. 7 to show how this works. When the first packet of the first flow $f _ { 1 }$ arrives, the initial value of I.clk, $T ,$ is copied to D.clk and $f _ { 1 } \mathbf { \dot { s } }$ timer offset field in dTable, and then I.clk is reset to 0 (¨ ≠); both clocks start to work. When the first packet of flow $f _ { 2 }$ arrives at the D-th cycle, the value of I.clk, D, is copied to $f _ { 2 } { ' } \mathrm { s }$ timer offset (which means $f _ { 2 }$ can be scheduled D cycles after $f _ { 1 }$ is scheduled), and then I.clk is reset to 0 (Æ Ø). After T-D cycles, D.clk decrements to 0, so $f _ { 1 }$ meets its scheduling condition (1). Now $f _ { 2 }$ becomes the next flow to be considered (∞). Its timer offset, D, is copied to D.clk (±). As a result, $f _ { 2 }$ will meet its scheduling condition (1) after D cycles and its total waiting time is also T cycles.

During a race condition on the ring, a resubmitted packet may be delayed by the ring node scheduler. Thus, a constant value of T is no longer accurate. To address this problem, we introduce a heartbeat signal, dst1, on the ring bus as shown in Fig. 5. dst1 is a one-hot bitmap. Each $P _ { W }$ sets the corresponding bit for $P _ { R }$ to one. At each cycle, if $P _ { W }$ generates another type of data, the heartbeat is piggybacked on it. If $P _ { W }$ has no other data to send to the ring and the ring is free, a heartbeat-only data is generated by setting ctrl\_tag to 0b11; if the ring is not free (i.e., a data from an upstream node on the ring is scheduled), the heartbeat signal is overloaded to that data by setting the corresponding bit for $P _ { R }$ in dst1 of the data. Thus, for each cycle of delay a resubmitted packet experiences, rd\_sched will not receive the heartbeat for the flow for one cycle, which causes both I.clk and D.clk to halt for a cycle, so the scheduling time for the flow is compensated. A ring node can combine non-conflicting signals (e.g., different heartbeats or heartbeat with updated states) to use the ring bus bandwidth more efficiently.

A and B of Fig. 6 show that in PB, the resubmitted packets and the newly arriving packets of a flow in dTable are maintained in two linked lists (e.g., the resubmitted packet $p _ { 2 , 1 }$ is in a linked list and the newly arriving packets $p _ { 2 , 3 }$ and $p _ { 2 , 4 }$ are in another linked list. When the timer of a flow expires and all the resubmitted packet of the flow are moved to PB, the resubmitted packet list is prepended to the newly arriving packet list, and the flow can be scheduled to release its packet from the newly arriving packet list. C in Fig. 6 illustrates the flow scheduling process. The Block FIFO queue stores the flows in dTable which have not met the scheduling condition (1) . The Suspend FIFO queue stores the flows which have met condition (1) but not condition (2). A flow removed from the Block queue may not enter the Suspend queue if its resubmitted packets are all moved to PB before its timer expires. Such a flow or a flow removed from the Suspend queue has met both conditions, so it is transferred to a circular Schedule queue. Flows in the Schedule queue are scheduled in a round-robin manner. When all the packets of a flow are sched uled, the flow is removed from the Schedule queue, and its record is removed from dTable as well. Thus, the process of a flow suffering speculation failure ("Block Queue - Suspend Queue - Schedule Queue" in the read scheduler of Fig. 4) is illustrated.

If a scheduled packet is resubmitted to $P _ { R }$ again before all the backlogged packets of the same flow are cleared, the flow is removed from the Schedule queue and inserted to the back of the Block queue. Its timer is restarted. The corresponding flow entry in dTable is updated accordingly. Appendix B illustrates that the probability of hash collisions in dTable is so negligible that it can effectively be disregarded.

## 4.5 Multi-level Consistency

SwiSh [62] categorizes stateful functions by their consistency needs: strict, weak, and bounded staleness. Applying strict consistency universally may sacrifice performance unnecessarily. In RAPID, an FSM guides wr\_sched to accommodate these varied consistency levels.

For strict consistency, every packet hitting dTable in wr\_sched should be resubmitted. With weak consistency, state changes trigger writebacks without dTable registration, avoiding future resubmissions. This model works for scenarios where the state can eventually converges even some packets read stale states (e.g., a flow rate limiter).

Bounded staleness consistency tolerates stale state reads for up to K packets. Once this limit is met, state synchronization is mandatory before continuing. Fig. 8 presents the FSM. In the Run state, no flow exists in dTable of wr\_sched. On a state change, the FSM shifts to Expiring with a counter set to K. Here, K packets can proceed without resubmission. At counter zero, the FSM enters Expired, registering the flow in dTable for strict synchronization. Only a cancel\_dirty from rd\_sched can deregister the flow and return to the Run state.

![](images/cdfed0044a0ed9b182a8c7f0785e9ddf8f24d1347030d49ca7b2bc726f753559.jpg)  
Figure 8: Multi-consistency support.

Key applications for this model are packet scheduling and sketch-based DDoS detection. Sketch-based DDoS detection risks measurement inaccuracies. Using weak consistency can delay state convergence, while strict consistency can burden the pipeline. Bounded staleness offers a balance between accuracy and efficiency with a configurable K threshold.

## 4.6 Handling High State Update Rate

Consider a flow with n back-to-back packets and a state update latency of T cycles between P<sub>R</sub> and P<sub>W</sub>. RAPID struggles with elevated state update rates, leading to more writebacks and speculation failures. When the state update rate exceeds a = $\frac { 2 ^ { \cdot } T - 3 } { 2 T + n }$ , RAPID starts to exhibit even worse performance than the blocking scheme (Appendix C). Although this scenario is highly unlikely, it can be handled by introducing an additional field resubmit\_cycle in dTable to downgrade the RAPID scheme to the blocking scheme once a high state update rate is observed on the per-flow basis.

![](images/ace4cc1b98cccad99f4230ab76136fcd10651e4d2c627dcf1dffb54ca27e6249.jpg)  
Figure 9: FSM for the blocking mode in RAPID.

When the packets of a flow have not been fully scheduled to be reprocessed, a new state for this flow may be written back, followed by some resubmitted packets again. In this case, the flow resets its timer to T (re-enqueued into the Block queue), and its resubmit\_cycle increments by one. When the resubmit\_cycle exceeds a threshold, the blocking scheme is applied to the flow. At the same time a cancel\_dirty signal is transmitted. The blocking scheme lasts until PB of the flow is cleared. Consequently, the resubmit\_cycle serves as an indicator of the state writeback rate. PB drives an FSM in the blocking mode. As depicted in the FSM in Fig. 9, if packets of the flow are present in PB, the flow enters a Suspend state, requiring the timer (no need for heartbeat) to expire before a packet can be scheduled. Once the packet is scheduled, if remaining packets of the flow still reside in PB (PB non-empty), the flow re-enters the Suspend state; otherwise, the flow transitions to the Wait state and is removed from dTable when the timer expires.

## 5 Programming Language and Compiler

## 5.1 P4 Language Enhancement

P4 [22] only supports atomic stateful operations using registers in a single stage (i.e., the Banzai architecture). NPL [11] does not support stateful functions at all. XL [55] requires intricate design to extract usable state transitions [25]. After evaluating the existing dataplane programming languages, we take $\mathrm { P 4 } _ { 1 6 }$ as the baseline and enhance it to support general stateful function programming on the RAPID architecture.

/\* can be written by the data plane or the control plane;   
can be compiled as registers or flow state tables \*/   
muTable packet\_filter {   
keys = {   
hdr.ipv4.src\_addr;   
hdr.ipv4.dst\_addr;   
hdr.ipv4.protocol;   
}   
values = {   
bit<2> state;   
}   
type = exact; // ternary, lpm, direct   
consistency = STRICT; // WEAK, BS(K)   
size = 4096;   
}   
/\* read out the current state \*/   
cur\_state = packet\_filter.read(hdr);   
/\* get new state with calculations \*/   
new\_state = cal\_state(...);   
/\* write back the new state \*/   
packet\_filter.write(hdr, new\_state);  
Figure 10: P4 language enhancement.

We introduce muTable, akin to table of P4, but modifiable by the dataplane, suitable for flow state tables. Unlike table, muTable leverages various memory types (e.g., SRAM, TCAM) for multi-stage functions or registers for single-stage atomic stateful functions. As depicted in Fig.10, keys index states, values store state data, type defines the match method (i.e., exact, ternary, LPM, or direct), and consistency sets consistency levels. muTable supports both read and write primitives, enabling customized stateful processing logic. The compiler determines if a stateful function spans single or multiple stages based on complexity. A port\_knocking example using muTable is presented in Fig. 25 of Appendix H.

## 5.2 Data Renaming

If the stateful processing involves modifying some data (e.g., decrementing ipv4.ttl), packet resubmission may cause the data to be modified more than once, leading to incorrect result. The compiler uses the “field renaming” technique to solve the problem, which is similar to the “register renaming” used for instruction-level parallelism in computer processor architecture [43].

![](images/50ff76ff6704029ece2a341f00554f8c7724786be38cace32433b5a49ffd3bf7.jpg)  
Figure 11: Field Renaming.

Fig. 11 shows an example. In the first packet processing round, D is used as an rvalue for calculating A before it is updated. Without field renaming, if this packet is resubmitted and reprocessed, D will use its new value to calculate A again. Instead, for a “Write-after-Read” (RAW) data, the compiler renames it to avoid such errors, and the new field D1 remains to be used for processing beyond the stateful function.

## 6 Implementation

## 6.1 Hardware Prototypes

We build hardware prototypes on a Xilinx UltraScale+ XCVU13P-based programmable switch. XCVU13P has up to 1.7M LUTs, 3.5M FFs, and 2.7K BRAMs. We implement PISA [23], Banzai [51], FlowBlaze [42], and RAPID with 2,584, 2,292, 3,627, and 4,676 lines of Scala code, respectively. For RAPID, 1,822 lines of code are dedicated to the ring. The prototypes of PISA, Banzai, and RAPID contain 4 physical pipeline stages; the prototype of FlowBlaze has only 3 stages due to its high resource consumption. All the prototypes use a 512-byte PHV. Each prototype has 4 hash modules, 4 parallel matching tables (FlowBlaze has one additional TCAM-based EFSM table), and a number of SRAMs and ALUs. We set 4 queues for FlowBlaze with each having a depth of 64. The RAPID ring bus is 4,114-bit wide (8-bit dst1, 8-bit dst2, 2-bit ctrl, and 4,096-bit payload for PHV or state data). The configuration of the RAPID schedulers is shown in Table 1. All prototypes run at 100 MHz clock frequency. A stage processor of PISA, Banzai, FlowBlaze, and RAPID takes 16, 16, 21, and 18 clock cycles, respectively.

<table><tr><td>Type</td><td>Size</td></tr><tr><td>Resubmitted Packet Buffer (RB)</td><td>16</td></tr><tr><td>dTable</td><td>64</td></tr><tr><td>PHV Buffer (PB)</td><td>32</td></tr><tr><td>Block Queue</td><td>64</td></tr><tr><td>Suspend Queue</td><td>64</td></tr><tr><td>Schedule Queue</td><td>64</td></tr><tr><td>Ring Buffer from pipeline</td><td>8</td></tr><tr><td>Ring Buffer from ring bus</td><td>8</td></tr></table>

Table 1: Configuration of RAPID schedulers.

## 6.2 Software ASIC Emulator

We develop software emulators for RAPID [14] (2,557 lines) and FlowBlaze (1,440 lines) using C++ on the Ubuntu 20.04 LTS server which can emulate the ASIC behavior. Users can write stateful packet processing programs using the the enhanced P4 language to test it on the emulator. The virtual clock of the emulators is set to 1 GHz. Since FlowBlaze only supports single-stage SRAM-based state updates, we test it with a simple case, the elephant flow detector. The emulators are configured to support 16x 100Gbps ports per pipeline.

## 6.3 Compiler and Controller

We develop a compiler (5,606 lines) in C++ to compile programs in the enhanced P4 language. The compiler generates a JSON file that describes configurations of every stage processor which can be directly used by the software target. For the hardware target, we further use Python to convert the JSON file into a binary file which can be downloaded to the FPGA. We also implement a controller (1,967 lines) in Python to communicate with the pipeline at runtime.

## 6.4 Implemented Use Cases

We implement and verify the following three use cases in both hardware and software. These use cases use 2, 3, and 4 stage processors, respectively.

• Port knocking stateful firewall. Port knocking [21] enables a firewall to accept connection attempts on a sequence of closed ports, and upon receiving the correct sequence, modifies rules to grant access. Using muTable in Proc<sub>1</sub>, packets retrieve the current state. Proc<sub>2</sub>, integrating this state and the port of the packet, updates the knocking state table in Proc<sub>1</sub>. Packets matching the “pass” state are forwarded; others are dropped.

• DDoS detection and mitigation. We implement a cookiebased SYN flood detection and mitigation approach. Proc<sub>1</sub> keeps an Access Control List (ACL) table for admission control, and Proc<sub>2</sub> maintains a bloom filter to identify the first packet of a new flow. In Proc<sub>3</sub>, for a new flow, the hash value of the packet’s five-tuple is sent back to the sender as a cookie; otherwise, the packet is dropped, and the five-tuple is written back to Proc<sub>1</sub>’s ACL for blocking. For a packet of monitored

TCP flow, if the bloom filter reports positive match and the packet carries the correct cookie with the right ACK, its flow will be added to Proc<sub>1</sub>’s ACL as an admitted flow.

• NAT with load balancing. We adopt the method from SilkRoad [40]: at the load balancer, a packet looks up a ConnTable using the carried VIP. If found, the associated DIP is retrieved and used for forwarding; otherwise, the VIP is used to look up a VIPTable, selecting a DIP with the lowest load from a list. The load is then updated, and the new {VIP: DIP} mapping is added to the ConnTable. The ConnTable resides in Proc<sub>1</sub>, with writebacks issued from Proc<sub>4</sub>.

## 7 Evaluation

• Methodology. We use Vivado Design Suite [17] to synthesize the four prototypes (PISA, Banzai, FlowBlaze, and RAPID), obtaining the FPGA resources usage. To evaluate the throughput and latency performance, we feed three real traffic traces (ISP DC, Equinix, and MAWI22) to the FPGA prototypes. We feed three synthetic traces to the ASIC emulator to test RAPID’s sensitivity to different factors.

• Testbed. The testbed comprises the switch prototype with four 100Gbps ports, a server as the controller, and two servers for traffic sending and receiving through two 100Gbps NICs.

## 7.1 FPGA Resource Consumption

Table 2 compares the FPGA resource consumption for a processor of different architectures. RAPID consumes more resources than PISA and Banzai, but less than FlowBlaze. Consider RAPID’s capability, the overhead is well-justified.

<table><tr><td>Architecture</td><td>LUT</td><td>FF</td><td>BRAM</td></tr><tr><td>PISA</td><td>13.91%</td><td>1.71%</td><td>14.08%</td></tr><tr><td>Banzai</td><td>15.77%</td><td>1.73%</td><td>14.08%</td></tr><tr><td>FlowBlaze</td><td>27.32%</td><td>2.48%</td><td>25.99%</td></tr><tr><td>RAPID</td><td>20.22%</td><td>2.35%</td><td>19.55%</td></tr></table>

Table 2: Resources for different architectures.

Table 3 breaks down the resource of the scheduler components in a RAPID processor. As the three queues only use pointers, they consume a few LUTs and FFs. The BRAMs are mainly used for storing PHVs in RB and PB.

<table><tr><td>Component</td><td>LUT</td><td>FF</td><td>BRAM</td></tr><tr><td>RB</td><td>9.273%</td><td>5.255%</td><td>9.324%</td></tr><tr><td>dTable</td><td>6.869%</td><td>4.476%</td><td>0</td></tr><tr><td>PB</td><td>3.104%</td><td>0.543%</td><td>18.649%</td></tr><tr><td>Block Queue</td><td>0.050%</td><td>0.063%</td><td>0</td></tr><tr><td>Suspend Queue</td><td>0.101%</td><td>0.034%</td><td>0</td></tr><tr><td>Schedule Queue</td><td>0.055%</td><td>0.034%</td><td>0</td></tr><tr><td>Ring Node</td><td>9.003%</td><td>10.667%</td><td>0</td></tr><tr><td>Sum</td><td>28.455%</td><td>21.073%</td><td>27.973%</td></tr></table>

Table 3: Resource breakdown of scheduler components.

We can feed the traces at 100Gbps rate to the RAPID prototype running different use cases and find no packet drop.

## 7.2 ASIC Implementation Cost

We run Design Compiler [15] to synthesize the prototypes on an open-source 45nm ASIC technology library [10], and show the chip area and power consumption of single stage processor in Table 4. The clock frequency of the RAPID prototype reaches 1GHz. While FlowBlaze’s cost is significantly higher than PISA, RAPID’s cost is only slightly higher.

<table><tr><td></td><td>Area (mm2)</td><td>Power (mW)</td></tr><tr><td>PISA</td><td>94.33</td><td>65000</td></tr><tr><td>Banzai</td><td>95.17</td><td>66100</td></tr><tr><td>FlowBlaze</td><td>176.08</td><td>86900</td></tr><tr><td>RAPID</td><td>99.45</td><td>67500</td></tr></table>

Table 4: Area and power of different architectures.

Table 5 summarizes the cost breakdown of the scheduler components in a RAPID processor. The area and power overhead of the scheduler accounts for only 4.18% and 1.2% of the entire processor, exhibiting a low implementation cost.

<table><tr><td></td><td>Area (mm2)</td><td>cost</td><td>Power (mW)</td><td>cost</td></tr><tr><td>RB</td><td>0.5263</td><td>0.5292%</td><td>108</td><td>0.1600%</td></tr><tr><td>dTable</td><td>0.0740</td><td>0.0744%</td><td>7.724</td><td>0.0114%</td></tr><tr><td>PB</td><td>2.4874</td><td>2.5009%</td><td>516</td><td>0.7644%</td></tr><tr><td>Block Queue</td><td>0.0074</td><td>0.0074%</td><td>1.56</td><td>0.0023%</td></tr><tr><td>Suspend Queue</td><td>0.0036</td><td>0.0036%</td><td>0.728</td><td>0.0011%</td></tr><tr><td>Schedule Queue</td><td>0.0036</td><td>0.0036%</td><td>0.729</td><td>0.0011%</td></tr><tr><td>Ring Node</td><td>1.0515</td><td>1.0573%</td><td>178</td><td>0.2637%</td></tr><tr><td>Total</td><td>4.1537</td><td>4.1764%</td><td>812.7</td><td>1.2041%</td></tr></table>

Table 5: Area and power overhead of scheduler components.

In both FPGA and ASIC, the hardware overhead (i.e., LUTs, FFs, ASIC area and power) to support stateful operations is moderate and constant. When there is no speculation failure, the pipeline latency and throughput remain unaffected. RAPID’s dTables and the three extra queues are functioning in parallel with the main processing engine (MAUs), so the scheduling cycles do not incur extra clock cycles.

## 7.3 Parameter Setting

It is important to set the right size for the key performance and cost influencers (i.e., RB, PB, dTable, and Ring Node Buffer). We study this with the ASIC emulator. Assuming 90% pipeline throughput (i.e., 10% free pipeline cycles), we vary the number of stateful function stages and state update rates (i.e., the proportion of packets that trigger state updates to the total packets). We use three traces, ISP DC, Equinix, and MAWI22, for the test, and replicate each trace multiple times to get 1-minute worth of traffic. The results on Equinix are shown in Fig. 12, and the other results can be found in Appendix D. In general, the required component sizes increase as the state update rate and stateful function stage count grow. However, the sizes remain in an acceptable range. In real network scenarios, the pipeline throughput, the state update rate, and the stateful function stage are mostly at their low end of the scope, implying our configuration in Table 1 is sufficient.

![](images/c65cb8e0e46a7c9788566466495dd7cee75336ee889814d5b1346579600c0823.jpg)  
(a) RB.

![](images/9a7d6952df361ff92354cc6548931fbb33fcf321e677cd2a851b535d2e3d721c.jpg)  
(b) PB.

![](images/b02fec1fb301777afd93ff6a3017353136ce66440dff33afebb221cb2cc15fe2.jpg)  
(c) dTable.

![](images/a7ea512fffd38e42ca1c9c03452709858c0fa1ae050021b1302a6e21032930d5.jpg)  
(d) Ring Node Buffer.  
Figure 12: Scheduler parameters under CAIDA Equinix trace.

## 7.4 Influence of Stateful Function Stages

The length of a stateful function pipeline determines the state update latency. We test RAPID and the blocking scheme with different number of stateful function stages (2, 3 and 4) which take 36, 54 and 72 clock cycles, respectively. The blocking scheme uses 4 queues of size 32. We synthesize three traces with packet lengths of 256 bytes, 384 bytes, and 512 bytes, respectively. The characteristics of three traces are shown in Table 6. We orchestrate the packet headers for each trace to achieve a consistent state update rate of 30%.

<table><tr><td rowspan="2">Trace</td><td rowspan="2">packet size</td><td colspan="3">spacing probability of two packets in a flow</td></tr><tr><td>&lt; 36 cycles</td><td>&lt; 54 cycles</td><td>&lt; 72 cycles</td></tr><tr><td>Trace 1</td><td>256 B</td><td>31.42%</td><td>35.59%</td><td>39.33%</td></tr><tr><td>Trace 2</td><td>384 B</td><td>26.83%</td><td>31.42%</td><td>34.67%</td></tr><tr><td>Trace 3</td><td>512 B</td><td>21.65%</td><td>26.83%</td><td>31.42%</td></tr></table>

Table 6: Features of three synthetic traces.

We get the packet throughput and latency performance in terms of the number of function stages under Trace 2 as shown in Fig. 13 (other results are in Appendix E). As the number of stages increases, both the blocking scheme and RAPID exhibit a declining performance, but RAPID outperforms the blocking scheme and maintains a stable low latency.

![](images/cf3c414e51e857b35688f7d9c330df574c4281a229697e698bff232f6ccc9136.jpg)  
(a) Throughput.

![](images/c071107f7a0fd5c8b82cb6eefa3e43fd433ff5efcec0f009f9b1b6508c1a8010.jpg)  
(b) Latency.  
Figure 13: Performance with < 0.1% and 0 packet drop rate on Trace 2.

## 7.5 Influence of State Update Rate

A high state update rate predictably leads to a poorer pipeline throughput. To test how RAPID performs under different state update rate, we run Trace 2 on three hypothetical stateful functions with 2, 3, and 4 stages, and adjust the state update rate to examine its impact on the system. The throughput with no packet loss is derived. Fig. 14(a) shows that, as the state update rate increases, RAPID’s throughput gradually declines, but its performance remains better than the blocking scheme. From Fig. 14(b) shows that RAPID’s packet processing latency gradually rises with the increase of state update rate, and approaches the latency of the blocking scheme. The reason is that, when state update rate increases, packets may be resubmitted more than one time, leading to longer latency. Same conclusion can be drawn from results on Trace 1 and Trace 3 in Appendix F.

![](images/4a6d20da735918be29c0f2a6fcc5449bb90fe77ab70649f835bb1a370b2da46b.jpg)  
(a) Throughput.

![](images/da78dfac58f5a46f329b32bb1bf411478165b72fd4fb147bc82acebef39b39a8.jpg)  
(b) Latency.  
Figure 14: Performance on different state update rates of Trace 2.

## 7.6 Influence of Intra-flow Packet Gap

A larger intra-flow packet gap means that, for RAPID, it is less likely for the packets to be resubmitted or blocked, and for the blocking scheme, it is less likely for a packet to experience

HOL blocking. A gap larger than the state update latency can make both problems disappear. We devise experiments to validate this. Based on the Trace 2, we generate three additional traces (Table 7) with different intra-flow packet gap distribution. We set the state update rate to 30%. The result is shown

<table><tr><td rowspan="2">Trace</td><td rowspan="2">packet size</td><td colspan="3">spacing probability of two packets in a flow</td></tr><tr><td>&lt; 36 cycles</td><td>&lt; 54 cycles</td><td>&lt; 72 cycles</td></tr><tr><td>Trace 4</td><td>384 B</td><td>24.57%</td><td>26.83%</td><td>31.42%</td></tr><tr><td>Trace 5</td><td>384 B</td><td>21.65%</td><td>24.57%</td><td>28.62%</td></tr><tr><td>Trace 6</td><td>384 B</td><td>17.74%</td><td>21.65%</td><td>26.83%</td></tr></table>

Table 7: Features of three additional synthetic traces.

in Fig. 15. Fig. 15(a) demonstrates that as the packet gap within a flow increases, the throughput of both RAPID and the blocking scheme rises, which aligns with our hypothesis. RAPID approaches full throughput progressively. Fig. 15(b) confirms that the processing latency of the two approaches remains stable, and RAPID’s performance gradually converges to that of stateless processing.

![](images/9a265b2b9ff9a1d7c8b6fffbec1601e080a3fe61139329c2170d600de0e1d787.jpg)  
(a) Throughput.

![](images/f7371ea95de200a8f84fe66f73e9ed25c9c655536f0e759830d2f0387da85a09.jpg)  
(b) Latency.  
Figure 15: Performance on different intra-flow packet gaps.

## 7.7 Influence of Consistency Level

![](images/28174fe290aa1d8c983ad3eda616788c553f495cacab9a19099d005317afd165.jpg)  
(a) Throughput.

![](images/0e8a5af7cc6040534814165fbcbee7e5c25881e32fa13afe9f4f4cbfbc8fe385.jpg)  
(b) Latency.  
Figure 16: Performance on different consistency levels.

Different consistency levels affect packet resubmission rates and packet blocking. To compare RAPID’s performance under different consistency levels, we test RAPID on a twostage stateful function (i.e., 36-cycle state update latency). We run three traces with six different consistency level configurations: STRICT, BS(1), BS(2), BS(3), BS(4), and WEAK. The state update rate is fixed to 30%. As shown in Fig. 16, as the consistency requirement becomes looser, the throughput of RAPID keeps increasing until it reaches the full throughput, and the latency keeps decreasing. Results on 54-cycle (3-stage) and 72-cycle (4-stage) functions are shown in Appendix G, which lead to a similar conclusion.

## 8 Discussion

• Potential Scalability of the Ring: We investigate the application of the ring within a single pipeline. A ring can also be concurrently leveraged by multiple pipelines. For instance, if one pipeline utilizes only 10% of the Ring’s bandwidth for data transfer, it would be feasible for two or more pipelines to share the ring. Similar with MP5 [49], this approach provides a viable design for collaborative task execution across multiple pipelines. Moreover, if the necessity for "cancel\_dirty" communication between the Read and Write schedulers can be eliminated, allowing for independent scheduling on both sides, then the unidirectional ring could be evolved into a unidirectional backward path.

• Priority of Resubmitted Packets: When handling speculation failures, we currently give priority to new packets. We can also prioritize flows suffering speculation failures to speed up their processing to align with user-specific needs. This is reserved for future exploration.

• Potential Optimization of RTC: Compared to pipelines, RTC offers enhanced flexibility in function support. Moreover, RTC’s multi-threading can leverage speculative execution too. Instead of stalling threads during state access conflicts, packets are reprocessed if errors are detected.

## 9 Conclusion

RAPID makes it possible to support advanced stateful packet processing functions on a pipeline-based programmable dataplane. A side ring is used to support cross-stage state writeback and speculative execution. The non-blocking speculative execution reduces the packet buffer requirements necessary for traditional stateful support, leading to diminished backpressure and fewer congestion in the network. The application programming is enabled by a simple extension to the P4 language. When it comes to hardware, RAPID is not only efficient but also excels in performance across real-world use cases. As a result, tasks that traditionally require ASIC-CPU collaboration can now be executed by RAPID solely, saving the system cost and improving the system performance.

Acknowledgement. We thank the anonymous reviewers and our shepherd Nofel Yaseen for their insightful comments and suggestions which help improve this paper. The authors from Tsinghua University are supported by NSFC (62032013, 62272258) and NSFC-RGC (62061160489). Corresponding author: Bin Liu (lmyujie@gmail.com).

## References

[1] ARBOR NETWORKS APS Data Sheet. https://www.netscout.com/sites/default/ files/2018-04/DS\_APS\_EN.pdf.

[2] Broadcom Trident. https://www.broadcom.com/ products/ethernet-connectivity/switching/ strataxgs/bcm56880-series.

[3] CAIDA Equinix Trace. https://catalog.caida. org/dataset/passive\_2019\_pcap.

[4] CIC-IOT Trace. http://205.174.165.80/ IOTDataset/CIC\_IOT\_Dataset2022/CICIOT/ 5-Active.

[5] CTU2 Trace. https://mcfp.felk.cvut.cz/ publicDatasets/CTU-Mixed-Capture-2.

[6] CTU4 Trace. https://mcfp. felk.cvut.cz/publicDatasets/ CTU-Malware-Capture-Botnet-4.

[7] Intel Tofino. https://www.intel.com/ content/www/us/en/products/network-io/ programmable-ethernet-switch/tofino-series. html.

[8] MAC Trace. https://download.netresec.com/ pcap/maccdc-2012.

[9] MAWI22 Trace. http://mawi.wide.ad.jp/mawi/ samplepoint-F/2022.

[10] NCSU FreePDK45. https://eda.ncsu.edu/ freepdk/freepdk45/.

[11] NPL Specification. https://nplang.org/ specifications.

[12] NSFOCUS Anti-DDoS System Datasheet. https://nsfocusglobal.com/wp-content/ uploads/2018/05/Anti-DDoS-Solution.pdf.

[13] Simple Web Trace. https://www.simpleweb.org/ wiki/index.php/Traces.

[14] Software ASIC Emulator. https://github.com/ jijinfanhua/RPISA-sw.

[15] Synopsys Design Compiler. https://www. synopsys.com/implementation-and-signoff/ rtl-synthesis-test/dc-ultra.html.

[16] UNIV Trace. https://pages.cs.wisc.edu/ \~tbenson/IMC\_DATA.

[17] Xilinx Vivado Design Suite. https://www.xilinx. com/products/design-tools/vivado.html.

[18] Albert Gran Alcoz, Alexander Dietmüller, and Laurent Vanbever. SP-PIFO: Approximating Push-In First-Out Behaviors using Strict-Priority Queues. In NSDI, pages 59–76, 2020.

[19] Tom Barbette, Chen Tang, Haoran Yao, Dejan Kostic, Gerald Q Maguire Jr, Panagiotis Papadimitratos, and Marco Chiesa. A High-Speed Load-Balancer Design with Guaranteed Per-Connection-Consistency. In NSDI, pages 667–683, 2020.

[20] Ran Ben-Basat, Xiaoqi Chen, Gil Einziger, and Ori Rottenstreich. Efficient measurement on programmable switches using probabilistic recirculation. In 2018 IEEE 26th International Conference on Network Protocols (ICNP), pages 313–323. IEEE, 2018.

[21] Giuseppe Bianchi, Marco Bonola, Antonio Capone, and Carmelo Cascone. Openstate: Programming platformindependent stateful openflow applications inside the switch. ACM SIGCOMM Computer Communication Review, 44(2):44–51, 2014.

[22] Pat Bosshart, Dan Daly, Glen Gibb, Martin Izzard, Nick McKeown, Jennifer Rexford, Cole Schlesinger, Dan Talayco, Amin Vahdat, George Varghese, et al. P4: Programming protocol-independent packet processors. ACM SIGCOMM Computer Communication Review, 44(3):87–95, 2014.

[23] Pat Bosshart, Glen Gibb, Hun-Seok Kim, George Varghese, Nick McKeown, Martin Izzard, Fernando Mujica, and Mark Horowitz. Forwarding metamorphosis: Fast programmable match-action processing in hardware for SDN. ACM SIGCOMM Computer Communication Review, 43(4):99–110, 2013.

[24] Carmelo Cascone, Roberto Bifulco, Salvatore Pontarelli, and Antonio Capone. Relaxing state-access constraints in stateful programmable data planes. ACM SIGCOMM Computer Communication Review, 48(1):3–9, 2018.

[25] Xiaoqi Chen, Andrew Johnson, Mengying Pan, and David Walker. Synthesizing state machines for data planes. In Proceedings of the Symposium on SDN Research, pages 81–88, 2022.

[26] Sharad Chole, Andy Fingerhut, Sha Ma, Anirudh Sivaraman, Shay Vargaftik, Alon Berger, Gal Mendelson, Mohammad Alizadeh, Shang-Tse Chuang, Isaac Keslassy, et al. dRMT: Disaggregated programmable switching. In Proceedings of the Conference of the ACM Special Interest Group on Data Communication, pages 1–14, 2017.

[27] Seyed K Fayaz, Yoshiaki Tobioka, Vyas Sekar, and Michael Bailey. Bohatei: Flexible and elastic ddos defense. In 24th USENIX Security Symposium (USENIX Security 15), pages 817–832, 2015.

[28] Yong Feng, Zhikang Chen, Haoyu Song, Wenquan Xu, Jiahao Li, Zijian Zhang, Tong Yun, Ying Wan, and Bin Liu. Enabling In-situ Programmability in Network Data Plane: From Architecture to Language. In 19th USENIX Symposium on Networked Systems Design and Imple mentation (NSDI 22), 2022.

[29] Nadeen Gebara, Alberto Lerner, Mingran Yang, Minlan Yu, Paolo Costa, and Manya Ghobadi. Challenging the stateless quo of programmable switches. In Proceedings ofthe 19th ACM Workshop on Hot Topics in Networks, pages 153–159, 2020.

[30] Mohamed G Gouda and Alex X Liu. A model of stateful firewalls and its properties. In 2005 International Conference on Dependable Systems and Networks (DSN’05), pages 128–137. IEEE, 2005.

[31] Garegin Grigoryan and Yaoqing Liu. Lamp: Prompt layer 7 attack mitigation with programmable data planes. In Proceedings ofthe 2018 Symposium on Architectures for Networking and Communications Systems, pages 158–159, 2018.

[32] Rob Harrison, Qizhe Cai, Arpit Gupta, and Jennifer Rexford. Network-wide heavy hitter detection with commodity switches. In Proceedings of the Symposium on SDN Research, pages 1–7, 2018.

[33] Stephen Ibanez, Alex Mallery, Serhat Arslan, Theo Jepsen, Muhammad Shahbaz, Changhoon Kim, and Nick McKeown. The nanoPU: A Nanosecond Network Stack for Datacenters. In OSDI, pages 239–256, 2021.

[34] Naga Katta, Mukesh Hira, Changhoon Kim, Anirudh Sivaraman, and Jennifer Rexford. Hula: Scalable load balancing using programmable data planes. In Proceedings ofthe Symposium on SDN Research, pages 1–12, 2016.

[35] Daehyeok Kim, Zaoxing Liu, Yibo Zhu, Changhoon Kim, Jeongkeun Lee, Vyas Sekar, and Srinivasan Seshan. Tea: Enabling state-intensive network functions on programmable switches. In Proceedings of the Annual conference ofthe ACM Special Interest Group on Data Communication on the applications, technologies, architectures, and protocols for computer communication, pages 90–106, 2020.

[36] Guanyu Li, Menghao Zhang, Cheng Guo, Han Bao, Mingwei Xu, Hongxin Hu, and Fenghua Li. Imap: Fast and scalable in-network scanning with programmable

switches. In 19th USENIX Symposium on Networked Systems Design and Implementation (NSDI 22), pages 667–681, 2022.

[37] Jiaxin Lin, Adney Cardoza, Tarannum Khan, Yeonju Ro, Brent E Stephens, Hassan Wassel, and Aditya Akella. Ringleader: Efficiently offloading intra-server orchestration to nics. In 20th USENIX Symposium on Networked Systems Design and Implementation (NSDI 23), pages 1293–1308, 2023.

[38] Jiaxin Lin, Kiran Patel, Brent E Stephens, Anirudh Sivaraman, and Aditya Akella. PANIC: A highperformance programmable NIC for multi-tenant networks. In Proceedings of the 14th USENIX Conference on Operating Systems Design and Implementation, pages 243–259, 2020.

[39] Zaoxing Liu, Hun Namkung, Georgios Nikolaidis, Jeongkeun Lee, Changhoon Kim, Xin Jin, Vladimir Braverman, Minlan Yu, and Vyas Sekar. Jaqen: A High-Performance Switch-Native Approach for Detecting and Mitigating Volumetric DDoS Attacks with Programmable Switches. In USENIX Security Symposium, pages 3829–3846, 2021.

[40] Rui Miao, Hongyi Zeng, Changhoon Kim, Jeongkeun Lee, and Minlan Yu. Silkroad: Making stateful layer-4 load balancing fast and cheap using switching asics. In Proceedings ofthe Conference ofthe ACM Special Interest Group on Data Communication, pages 15–28, 2017.

[41] Masoud Moshref, Apoorv Bhargava, Adhip Gupta, Minlan Yu, and Ramesh Govindan. Flow-level state transition as a new switch primitive for SDN. In Proceedings of the third workshop on Hot topics in software defined networking, pages 61–66, 2014.

[42] Salvatore Pontarelli, Roberto Bifulco, Marco Bonola, Carmelo Cascone, Marco Spaziani, Valerio Bruschi, Da vide Sanvito, Giuseppe Siracusano, Antonio Capone, Michio Honda, et al. Flowblaze: Stateful packet processing in hardware. In Proceedings ofthe 16th USENIX Symposium on Networked Systems Design and Implementation, NSDI 2019, pages 531–547. USENIX ASSOC, 2019.

[43] Elham Safi, Andreas Moshovos, and Andreas Veneris. Two-stage, pipelined register renaming. IEEE transactions on very large scale integration (VLSI) systems, 19(10):1926–1931, 2010.

[44] Mariano Scazzariello, Tommaso Caiazzi, Hamid Ghasemirahni, Tom Barbette, Dejan Kostic, and Marco Chiesa. A High-Speed Stateful Packet Processing Approach for Tbps Programmable Switches. In Proceedings of the 20th USENIX Symposium on

Networked Systems Design and Implementation (NSDI 23), 2023.

[45] Naveen Kr Sharma, Ming Liu, Kishore Atreya, and Arvind Krishnamurthy. Approximating fair queueing on reconfigurable switches. In 15th USENIX Sympo sium on Networked Systems Design and Implementation (NSDI 18), pages 1–16, 2018.

[46] Naveen Kr Sharma, Chenxingyu Zhao, Ming Liu, Pravein G Kannan, Changhoon Kim, Arvind Krishnamurthy, and Anirudh Sivaraman. Programmable Calendar Queues for High-speed Packet Scheduling. In NSDI, pages 685–699, 2020.

[47] Vishal Shrivastav. Fast, scalable, and programmable packet scheduler in hardware. In Proceedings of the ACM Special Interest Group on Data Communication, pages 367–379. 2019.

[48] Vishal Shrivastav. Programmable multi-dimensional table filters for line rate network functions. In Proceed ings of the ACM SIGCOMM 2022 Conference, pages 649–662, 2022.

[49] Vishal Shrivastav. Stateful multi-pipelined programmable switches. In Proceedings of the ACM SIG-COMM 2022 Conference, pages 663–676, 2022.

[50] Manuel Simon, Henning Stubbe, Dominik Scholz, Sebastian Gallenmüller, and Georg Carle. High-Performance Match-Action Table Updates from within Programmable Software Data Planes. In Proceedings of the Symposium on Architectures for Networking and Communications Systems, pages 102–108, 2021.

[51] Anirudh Sivaraman, Alvin Cheung, Mihai Budiu, Changhoon Kim, Mohammad Alizadeh, Hari Balakrishnan, George Varghese, Nick McKeown, and Steve Licking. Packet transactions: High-level programming for line-rate switches. In Proceedings ofthe 2016 ACM SIGCOMM Conference, pages 15–28, 2016.

[52] Vibhaalakshmi Sivaraman, Srinivas Narayana, Ori Rottenstreich, Shan Muthukrishnan, and Jennifer Rexford. Heavy-hitter detection entirely in the data plane. In Proceedings of the Symposium on SDN Research, pages 164–176, 2017.

[53] John Sonchack, Devon Loehr, Jennifer Rexford, and David Walker. Lucid: A language for control in the data plane. In Proceedings of the 2021 ACM SIGCOMM 2021 Conference, pages 731–747, 2021.

[54] Chen Sun, Jun Bi, Haoxian Chen, Hongxin Hu, Zhilong Zheng, Shuyong Zhu, and Chenghui Wu. SDPA: Toward a stateful data plane in software-defined networking. IEEE/ACM Transactions on Networking, 25(6):3294– 3308, 2017.

[55] Angelo Tulumello, Giacomo Belocchi, Marco Bonola, Salvatore Pontarelli, and Giuseppe Bianchi. Pushing services to the edge using a stateful programmable dataplane. In 2019 European Conference on Networks and Communications (EuCNC), pages 389–393. IEEE, 2019.

[56] Belma Turkovic, Jorik Oostenbrink, and Fernando Kuipers. Detecting heavy hitters in the data-plane. arXiv preprint arXiv:1902.06993, 2019.

[57] Ying Wan, Haoyu Song, Hao Che, Yang Xu, Yi Wang, Chuwen Zhang, Zhijun Wang, Tian Pan, Hao Li, Hong Jiang, et al. FastUp: Fast TCAM Update for SDN Switches in Datacenter Networks. In 2021 IEEE 41st International Conference on Distributed Computing Systems (ICDCS), pages 887–897. IEEE, 2021.

[58] Zhijun Wang, Hao Che, Mohan Kumar, and Sajal K Das. CoPTUA: Consistent policy table update algorithm for TCAM without locking. IEEE Transactions on Computers, 53(12):1602–1614, 2004.

[59] Jiarong Xing, Wenqing Wu, and Ang Chen. Ripple: A programmable, decentralized link-flooding defense against adaptive adversaries. In USENIX Security, 2021.

[60] Mingran Yang, Alex Baban, Valery Kugel, Jeff Libby, Scott Mackie, Swamy Sadashivaiah Renu Kananda, Chang-Hong Wu, and Manya Ghobadi. Using trio: juniper networks’ programmable chipset-for emerging in-network applications. In Proceedings of the ACM SIGCOMM 2022 Conference, pages 633–648, 2022.

[61] Zhuolong Yu, Chuheng Hu, Jingfeng Wu, Xiao Sun, Vladimir Braverman, Mosharaf Chowdhury, Zhenhua Liu, and Xin Jin. Programmable packet scheduling with a single queue. In Proceedings of the 2021 ACM SIGCOMM 2021 Conference, pages 179–193, 2021.

[62] Lior Zeno, Dan RK Ports, Jacob Nelson, Daehyeok Kim, Shir Landau-Feibish, Idit Keidar, Arik Rinberg, Alon Rashelbach, Igor De-Paula, and Mark Silberstein. SwiSh: Distributed Shared State Abstractions for Programmable Switches. In 19th USENIX Symposium on Networked Systems Design and Implementation (NSDI 22), pages 171–191, 2022.

[63] Menghao Zhang, Guanyu Li, Shicheng Wang, Chang Liu, Ang Chen, Hongxin Hu, Guofei Gu, Qianqian Li, Mingwei Xu, and Jianping Wu. Poseidon: Mitigating volumetric ddos attacks with programmable switches. In the 27th Network and Distributed System Security Symposium (NDSS 2020), 2020.

<table><tr><td rowspan="2">Traces</td><td rowspan="2"># of pkts (K)</td><td rowspan="2">average pkt size (B)</td><td colspan="6"># of flows, average # of pkts per flow, and conflict ratio</td></tr><tr><td>five-tuple</td><td>avg.</td><td>CR</td><td>sIP-dIP</td><td>avg.</td><td>CR</td></tr><tr><td>CTU4 [6]</td><td>24392</td><td>93</td><td>1422109</td><td>17.2</td><td>68.81%</td><td>8655</td><td>2818.3</td><td>84.27%</td></tr><tr><td>MACCDC [8]</td><td>6598</td><td>142</td><td>73071</td><td>90.3</td><td>8.76%</td><td>9594</td><td>687.8</td><td>43.38%</td></tr><tr><td>Equinix [3]</td><td>31540</td><td>482</td><td>1085931</td><td>29</td><td>1.47%</td><td>870685</td><td>36.2</td><td>1.49%</td></tr><tr><td>CIC-IOT [4]</td><td>1836</td><td>484</td><td>78799</td><td>23.3</td><td>46.46%</td><td>3774</td><td>486.6</td><td>56.81%</td></tr><tr><td>MAWI22 [9]</td><td>121308</td><td>606</td><td>13607494</td><td>8.9</td><td>9.53%</td><td>9627481</td><td>12.6</td><td>11.18%</td></tr><tr><td>ISP DC</td><td>33514</td><td>642</td><td>1199269</td><td>27.9</td><td>11.16%</td><td>873011</td><td>38.4</td><td>20.79%</td></tr><tr><td>UNIV1 [16]</td><td>912</td><td>673</td><td>10945</td><td>83.4</td><td>16.66%</td><td>2719</td><td>335.8</td><td>17.98%</td></tr><tr><td>CTU2 [5]</td><td>685</td><td>750</td><td>24274</td><td>28.2</td><td>27.21%</td><td>2312</td><td>296.6</td><td>29.51%</td></tr><tr><td>UNIV2 [16]</td><td>11772</td><td>780</td><td>33987</td><td>346.4</td><td>23.27%</td><td>19006</td><td>619.4</td><td>23.30%</td></tr><tr><td>Simple Web [13]</td><td>2636</td><td>836</td><td>51194</td><td>51.5</td><td>26.08%</td><td>4917</td><td>536.2</td><td>27.34%</td></tr></table>

Table 8: Statistics of the packet traces.

## A Trace Statistics

Table 8 lists the statistics of the 10 traffic traces. Specifically, the ISP DC trace is collected from the data center of an ISP.

## B Hash collision in dTable

dTable records the hash values of flows. In the case of hash collision, a flow might be mistakenly blocked and its packets resubmitted, but this will not cause catastrophic consequences. The victim flow only experiences an increased latency.

Given that a flow is hashed to a M-bit hash value, the probability of hash collision among this flow and another incoming flow is $\textstyle P = { \frac { 1 } { \gamma M } }$ . Assuming M=64, the collision probability is $5 . 4 2 \times 1 0 ^ { - 2 0 }$ , which is low enough to make its impact negligible to the overall performance.

## C Writeback Rate Calculation

Assuming that within T clock cycles, a flow has n back-toback packets arriving, and the writeback rate is a. We investi gate the performance similarity point between the blocking scheme and RAPID by considering the maximum scheduling latency experienced by the last packet in both approaches. Set the latency of the blocking scheme is $t _ { b } ( T , n , \mathbf { \alpha } )$ and RAPID is $t _ { R } ( T , n , \mathbf { Q } )$

Based on the properties of the Blocking scheme, it is evident that its performance remains stable across varying writeback rates, i.e.,

$$
t _ { b } ( T , n , \mathbf { \alpha } ) = ( n - 1 ) T\tag{1}
$$

Suppose $\textstyle { \mathfrak { a } } = { \frac { 1 } { n } } , { \mathrm { i . e . } }$ ., only one out of n packets updates states, the latency of the last packet being scheduled is: the cycles it will pass through (T) and the cycles it waits to be scheduled (n). So the time is

$$
t _ { R } ( T , n , \frac { 1 } { n } ) = n + T\tag{2}
$$

When a $\textstyle { \mathrm { : > } } { \frac { 1 } { n } } .$ , we assume that the first packet updates states and the later packets update state evenly. We can get the latency in terms of a:

$$
t _ { R } ( T , n , \alpha ) = \sum _ { n \alpha } ^ { i = 1 } ( \frac { i } { n \alpha } n + T ) = n \alpha T + \frac { n \alpha + 1 } { 2 } n\tag{3}
$$

Combining Eq. 1 and Eq. 3, we can get the a in which two schemes perform similarly:

$$
\alpha = { \frac { 2 T - 3 } { 2 T + n } }\tag{4}
$$

When $n = 6 0$ and T = 60, packets will experience similar latency for both RAPID and the blocking scheme if the writeback rate is 65%.

## D Parameter Setting

Fig. 17 and Fig. 18 show the scheduler parameters under ISP DC trace and MAWI22 trace, respectively. Based on these two traces, we can draw similar conclusions as in Sec. 7.3.

![](images/f43c976efb01c784be1d76f5748f5ef4cd3107f89de1cebae27670c9953a00cf.jpg)  
(a) RB.

![](images/ce028840a7f26f47164e5987153bb40c5c7feb4871a0858666ecb65a4dad3955.jpg)  
(b) PB.

![](images/9aa314c49bb038c13da95865f69bc9a9c0d98f27ba3e7e52deaaec5a76bfcbf0.jpg)  
(c) dTable.

![](images/ddc91c0944bcbb6226c0c8471b785d62e8f367b9d1209ba5a3049b7c9013c850.jpg)  
(d) Ring Node Buffer.

Figure 17: Scheduler Parameters under ISP DC trace.  
![](images/9272d464d181de13f1d9d52df7d448d00b23f46bfcd73cd7078594541f9de80b.jpg)  
(a) RB.

![](images/5f173cac6cca700b4d1b28111d9ef45640ac2295a7f4633c3812cc5c5bf823a4.jpg)  
(b) PB.

![](images/67d0dea8295c405112245fd973702b42e8bdee0ed47bc148ebf2e281e7aa167f.jpg)  
(c) dTable.

![](images/e8fd8e169da111fc99ddc156838ad3e21b32ee604cd2beaaa82830ff5e9f4d0b.jpg)  
(d) Ring Node Buffer.  
Figure 18: Scheduler Parameters under MAWI22 trace.

## E Different used stages on Trace 1 and 3

The system throughput and latency performance in terms of the number of function stages under Trace 1 and Trace 3 can be seen in Fig. 19 and Fig. 20 respectively.

![](images/39f4469840d35f8f0edfbdd6ff982600f6245029c2f8f72712083d1740063926.jpg)  
(a) Throughput.

![](images/f69c6f53eda05c7acf7163855980b325ad4187c2b3e0601b681fa4b10b52a302.jpg)  
(b) Latency.

Figure 19: Throughput and latency with different consistency levels under Trace 1.  
![](images/9e35de174299a835f81617070ff33edc6648b01ff8ed83a350623107b60a5fd5.jpg)  
(a) Throughput.

![](images/fcc70cb923807637aa0809301f969be809a65b98cdcd77f56efe0768cd6cfff7.jpg)  
(b) Latency.  
Figure 20: Throughput and latency with different consistency levels under Trace 3.

## F Different State Update Rates on Trace 1 and Trace 3

The system throughput and latency performance in terms of different state update rates under Trace 1 and Trace 3 can be seen in Fig. 21 and Fig. 22 respectively.

![](images/85027dba6d5161e9d366e590a8d8c0a4c44276f97ca5d8fbee3362f5b09cd567.jpg)  
(a) Throughput.

![](images/836ba5da93e50fa9317bedda7e219e65158ca6f1189f101f466512c933c00011.jpg)  
(b) Latency.  
Figure 21: Performance on different state update rates of Trace 1.

(b) Latency.  
![](images/93d58e458ac61dd962be0ce2e2985958325c0f7f3ff717f0eafa840cc0fc36c9.jpg)  
(a) Throughput.

![](images/52e21c427ea9e4301711e7497627acb5737fa3edbdf52efeabeab180d2f0927a.jpg)  
Figure 22: Performance on different state update rates of Trace 3.

## G Influence of Consistency Level under 54- cycle and 72-cycle

The system throughput and latency performance in terms of different consistency levels under 54-cycle and 72-cycle functions can be seen in Fig. 23 and Fig. 24.

![](images/6786bd70cae8f28ab87ee4205fec35027ad9c0b7f85c8b44d3c20f25334a0f39.jpg)

![](images/0f886d377f5e3ad9d8861d0a0ed1b1a5269eaf4280ff0138d602b9643f52c664.jpg)  
Figure 23: Performance on different consistency level under 54-cycle functions.

![](images/65b2f28991a4df760a572b829bbf89c0703a0c4ab6d716947836bef3be732ddf.jpg)

![](images/a01530e48790c9f26d2fc04b9268d03eca0c34e09fdcecc0c0ae32e7d43a32e5.jpg)  
Figure 24: Performance on different consistency level under 72-cycle functions.

## H Simple Example with muTable

Fig. 25 shows a simple code example (port knocking [21]) written in the enhanced P4 language. The flow state table port\_knocking stores the current state. The state can be read out with the stateful primitive read. Then with another stateless flow table, the packet can get the next state of the flow and write it back to the port\_knocking state table.

/\* define stateful table \*/   
muTable port\_knocking {   
keys = {   
hdr.ipv4.src\_addr;   
hdr.ipv4.dst\_addr;   
}   
values = {   
bit<8> state;   
}   
type = exact;   
consistency = STRICT;   
size = 4096;   
}   
table port\_FSM {   
keys = {   
meta.cur\_state;   
hdr.ipv4.dst\_port;   
};   
actions = {   
get\_new\_state; // modify meta.new\_state   
};   
}   
/\* read out the cur\_state \*/   
meta.cur\_state = port\_knocking.read(hdr);   
/\* get new\_state to look up table \*/   
portFSM.apply();   
/\* write back the new\_state \*/   
port\_knocking.write(hdr, meta.new\_state);  
Figure 25: A simple port knocking example with muTable.