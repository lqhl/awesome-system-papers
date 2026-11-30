USENIX

THE ADVANCED COMPUTING SYSTEMS ASSOCIATION

# KeepON: Supporting Deterministic Traffic on Standard NICs

Chuanyu Xue, University of Connecticut; Tianyu Zhang, University of Iowa; Andrew Loveless, NASA Johnson Space Center; Song Han, University of Connecticut https://www.usenix.org/conference/nsdi26/presentation/xue-chuanyu

# This paper is included in the Proceedings of the 23rd USENIX Symposium on Networked Systems Design and Implementation.

May 4–6, 2026 • Renton, WA, USA

ISBN 978-1-939133-54-0

Open access to the Proceedings of the 23rd USENIX Symposium on Networked Systems Design and Implementation is sponsored by

# KeepON: Supporting Deterministic Traffic on Standard NICs

Chuanyu Xue∗ Tianyu Zhang<sup>†</sup> Andrew Loveless<sup>‡</sup> Song Han∗

∗University of Connecticut <sup>†</sup>University of Iowa <sup>‡</sup>NASA Johnson Space Center

## Abstract

Networked mission-critical applications (e.g., avionics control and industrial automation) demand deterministic packet transmissions to meet stringent sensing and control timing requirements. While specialized infrastructures such as Time-Triggered Ethernet and Time-Sensitive Networking (TSN) ensure deterministic data delivery across switches, end devices still require specialized NICs (e.g., TSN NICs or NVIDIA Mellanox) to eliminate endpoint indeterminism. However, deploying such NICs at every endpoint is costly and hinders compatibility with legacy systems. To address this challenge, we propose KeepON, a novel software-based driver model that enables deterministic packet transmission on commodity NICs. The core idea is to continuously transmit fixed-size placeholder packets, establishing a predictable transmission pattern. Mission-critical packets are then precisely inserted into this stream by replacing placeholders at their scheduled transmission slots, ensuring timing accuracy. The placeholder packets are efficiently dropped at the first-hop switch, avoiding negative impacts on network performance. We prototype KeepON by modifying the standard NIC driver of a Raspberry Pi<sup>1</sup>, and integrate it into a real-world TSN testbed. Experimental results show that KeepON achieves up to 130× improvement in scheduling accuracy compared to the default driver, and 2.1× improvement over a hardware-based solution.

## 1 Introduction

Many networked mission-critical applications (e.g., aircraft and spacecraft control [15, 21, 35], automotive systems [13, 32], industrial manufacturing plants [16, 62], and power generation facilities [51, 58]) impose stringent timing constraints on their sensing and control flows to ensure safe and reliable operations. In these applications, correctness hinges not only on the functional delivery of data but also on strict timing guarantees, requiring packets to be transmitted within bounded delays and with minimal jitter. To meet such guarantees, various deterministic networking technologies have been developed (e.g., Time-Sensitive Networking (TSN) [2] , Time Triggered Ethernet (TTE) [35], EtherCAT [25], FlexRay [9]).

![](images/9b3906546310d742820b484279a05ec4e8e38d6e0327561e0c992010f47feb5c.jpg)  
Figure 1: (a) Example of an extraterrestrial habitat system; (b) Subsystems of the habitat system interconnected by TSN; (c) Cyber-Physical Testbed with heterogeneous end devices [53].

Among these, TSN has gained significant attention by integrating network-wide clock synchronization with time-aware scheduling and per-hop shaping, thereby enabling deterministic and reliable communication. However, in TSN systems, ensuring determinism solely at the network switches is insufficient; determinism at the end devices, particularly at the originating endpoints where packets are generated, is equally critical [8, 12, 15, 61]. As an illustrative example, we consider the design of NASA’s extra-terrestrial habitat system to highlight its system-level determinism requirements and demonstrate how improper behavior at end devices can disrupt overall system determinism as shown in Figure 1.

Deterministic use case. NASA’s Resilient Extra-Terrestrial Habitats Institute (RETHi) is an ongoing initiative aimed at developing technologies for resilient and autonomous habitat systems to support deep-space exploration. As a prerequisite to field deployment, the team is constructing a high-fidelity, hardware-in-the-loop emulator to evaluate the habitat’s control logic under realistic conditions. To this end, the RETHi team has developed Cyber-Physical Testbed (CPT), a testbed emulating key subsystems essential for habitat resilience [53], comprising both physical components and virtual elements in computing model, as shown in Figure 1(c). Each subsystem is equipped with sensors, actuators, and computational units, and exchanges information with other subsystems in real time under strict timing constraints. For instance, the Environmental Control and Life Support System (ECLSS)

periodically reports external pressure, thermal conditions, and other metrics to the Health Management System (HMS) every 75 µs during crewed operations, while the Interior Environ ment Monitoring (IE) subsystem must report air pressure to ECLSS every 30 µs in the event of an air leakage emergency.

To provide such timing guarantees, CPT employs TSN as its communication backbone, interconnecting subsystems through multiple TSN switches. Based on the flow specifications across subsystems (e.g., period, deadline, source, and destination), the TSN network manager computes per-flow routes along with a network-wide schedule, realized as gate control lists (GCLs) on each switch. This schedule precisely dictates when each flow is released from its originating end device and how it traverses intermediate switches to ensure that end-to-end deadlines are satisfied.

While TSN switches can enforce schedules through hardware-based time gating, the habitat’s subsystems are deployed on heterogeneous physical and computing platforms tailored to their functionality, and some general-purpose hosts lack native timing support. For example, the CPT deployed at UConn integrates legacy devices (e.g., power supplies and sensors) through three Raspberry Pi 4B gateways (see the details in §7). Such timing misalignment at end devices intro duces two critical issues: (1) frames may be released later than their GCL-mandated transmission times, leading to end-toend deadline violations; and (2) frames released either earlier or later than expected can disrupt queue ordering at downstream switches, causing gate window violations that may cascade into a network-wide schedule failure [8]. Consequently, TSN system determinism relies not only on deterministic forwarding within the switches but also on transmission (TX) determinism at the end devices [8, 12, 15, 30, 61].

Background. To achieve TX determinism at end devices, existing approaches primarily rely on proprietary hardware support (e.g., Intel’s LaunchTime feature on i210/i225 controllers [4, 27], NVIDIA Mellanox’s Accurate Scheduling technology [41]), which offloads precise packet timing control from the operating system (OS) to the network interface card (NIC). This offloading circumvents the non-deterministic delays inherent at both the OS level (e.g., dynamic socket buffer tuning, interrupts, and context switches [37, 54, 61]) and the architecture level (e.g., PCIe contention, I/O operations, and batching mechanisms [12, 18, 40, 45, 50, 61]). Implementing this approach requires the NIC to provide two key capabilities: (1) an onboard hardware clock capable of high-precision synchronization via the IEEE 1588 Precision Time Protocol (PTP) [26], and (2) dedicated logic to schedule packet transmissions based on timestamps derived from this synchronized clock [16, 21, 42].

However, this hardware-dependent paradigm presents several significant limitations. First, the cost of deploying specialized NICs is prohibitively high, particularly in large-scale systems. For example, a modern spacecraft may include 50–100 end devices [6, 36], and with per-NIC costs in the tens of thousands of dollars [57], the total expense for NICs alone can exceed \$1 million per system. Second, many industrial systems (e.g., civil avionics [38], smart grid [29], automotive [28]) incorporate numerous legacy devices that are already certified, precluding the addition of new specialized NICs. Additionally, these systems often rely on small embedded devices without peripheral slots or expansion capabilities for hardware upgrades. Third, NICs with scheduling capabilities are scarce: only 13 of 341 surveyed Ethernet drivers (3.8% §A.2) support this feature, resulting in vendor lock-in and limited system flexibility.

KeepON. To address this gap, we propose KeepON, a software-based driver model that enables deterministic packet transmission on standard NICs without requiring specialized hardware. KeepON’s key insight is that by maintaining continuous line-rate transmission of fixed-size dummy packets, we can create a stable and predictable timing reference directly in software. When data packets need transmission at specific times, KeepON replaces dummy packets at precise positions in the continuous stream, enabling deterministic transmission without hardware support. Dummy packets will be directly dropped by the first-hop switch via CRC check.

Building on this insight, KeepON addresses three fundamental challenges. First, to enable precise and efficient packet insertion, we develop a replacement-based insertion mechanism alongside DMA-path optimization to minimize padding overhead. Second, to align end device local clocks with the absolute timings prescribed by the TSN network-wide schedule, we propose a PTP-based synchronization approach, further enhanced by our Dual Clock Mechanism to achieve sub microsecond precision. Third, to support heterogeneous industrial traffic types, we design ring buffer partitioning that isolates real-time flows from best-effort traffic, ensuring that critical transmissions remain unaffected while residual capacity is used efficiently.

Results. We prototype KeepON on Raspberry Pi 4B to demonstrate low-cost and generality, and evaluate it in both controlled experiments and a real-world NASA habitat testbed. Microbenchmarks demonstrate that KeepON achieves 3.7 ns inter-arrival jitter at the MAC layer, representing a 130 improvement over the baseline GENET driver’s 480.1 ns, and outperforms even hardware-offloaded approaches, which achieve 7.7 ns. In the case study of the habitat testbed, KeepON successfully maintains deterministic communication for mission-critical control loops, while the standard driver causes cascading timing failures.

## 2 System Design

## 2.1 Dummy Packets-Enabled Precise Timing

To enable KeepON to achieve TX determinism in a softwarebased manner without reliance on specialized hardware, a central requirement is a precise software-based timing mech-

10<sup>7</sup>

anism at the end device. Existing literature [17, 31, 56] has explored the concept of using dummy packets to regulate packet transmission, where intentionally corrupted/unused packets are inserted into the transmission stream to space out data bursts or control inter-packet intervals. Inspired by this idea, we propose a novel technique that leverages dummy packets not only to shape the stream but to realize a time reference that allows the NIC to control the absolute transmission time and order of data packets so that they conform to the TSN schedule.

Specifically, our approach involves instructing the NIC to continuously transmit fixed-size corrupted packets at the line rate, and thus, we can accurately measure elapsed time by counting the number of transmitted corrupted packets, effectively creating a software-based clock. When a data packet is scheduled for transmission, it is inserted into the transmission stream by replacing a corrupted packet at a specific position. In effect, the dummy stream acts as a metronome that advances in equal steps, and each data packet is inserted at the correct step so that its transmission time and relative order match the schedule.

For this approach to be viable, two key conditions must be satisfied: 1) the NIC must sustain continuous transmission at the line rate with stable and predictable per-packet timing, and 2) corrupted packets must be discarded at the first hop to prevent them from flooding the network, and must not introduce additional overhead that degrades host/network performance. We validate these conditions with two experiments conducted on two machines directly connected via their Ethernet interfaces over a 1 Gbps link, using different commodity NICs on the sender and an Intel i210 NIC on the receiver.

In the first set of experiments, we employed a variety of common commodity NICs and OSs to measure the transmission finish times of fixed-size Ethernet frames (1500 bytes) under varying network utilization levels. As shown in Figure 2, across all tested NIC and OS configurations, when the NIC operates below line rate (e.g., at 50% and 80% utilization), the transmission finish times exhibit noticeable fluctuations. In contrast, when the NIC operates at 100% line rate, the transmission finish times reveal a clear and consistent linear relationship with the packet index, indicating that the time intervals between successive transmissions become effectively constant and predictable. This behavior arises because at line rate, the NIC always has a frame ready for transmission, and both the per-frame transmission time and the inter-frame gap (IFG) are determined at the physical layer, eliminating any upper-level-induced timing variability.

In the second set of experiments, we inserted varying numbers of corrupted packets into the data packet transmission stream and measured the RX throughput as well as the interarrival times of the received data packets. In Figure 3 (left), the RX throughput matches exactly the fraction of data packets transmitted from the sender, indicating that all corrupted packets are effectively discarded. In Figure 3 (right), the results demonstrate that, upon uniformly inserting different numbers of corrupted packets, the packet inter-arrival times at the receiver scale proportionally, confirming that the process of dropping corrupted packets incurs no additional timing overhead.

![](images/c9ea4777e1b5fc623f17bd4cb0b267ac4f6e86c1d92e2da36aeec54de123da82.jpg)

![](images/2d1330c2e68a24966015f37a560a9a3077ecb3ee730eae9d32a558f670f1a737.jpg)  
(b) RTL8111-Linux

(a) Intel i210-Linux  
![](images/f8e80f7daa49e891b5f0fa432e5eb03173f17328e1fcbfa291c5da364a2455ae.jpg)

![](images/26ac2298ab06cca0fb8b85ae920911dccda70b4a168409ad50f6aeb1f96c08a2.jpg)  
(c) BCM2711-Linux  
(d) BCM57762-MacOS

Figure 2: Packet transmission finish time for fixed-size Ethernet frames under varying network loads across 4 different NIC/OS configurations.  
![](images/3a515f5ee7393b251d1677fa49e2fb36f2dd4fb0342312e93e72adc60b9bb9fe.jpg)  
Corrupted Pkts [Num.]

![](images/bed5e6d243399967de1bba2d71a55098d63a8771da1829d760dae7ad84dc8935.jpg)  
Corrupted Pkts [Num.]  
Figure 3: Throughput and packets inter-arrival time at the receiver under varied numbers of corrupted packets.

Distinctions from prior dummy-packet techniques. Although prior work utilizes dummy packets for transmission regulation but falls short of achieving TX determinism, KeepON draws inspiration from it while introducing novelties in both the manner of dummy packet deployment and the capabilities achieved. First, prior work inserts dummy packets of various sizes between data packets to enlarge interpacket gaps and thereby space out bursts or enforce a target rate. In contrast, KeepON maintains a continuous stream of fixed-size dummy packets at the line rate and determines each data packet’s send time by replacing the dummy packet at a specific position. Second, prior work does not provide precise control over the absolute packet send time nor allow arbitrary control of packet order. KeepON provides both: absolute timing precision (through our proposed EPHC §3.2 and synchronization mechanism §4) and arbitrary packet ordering.

## 2.2 KeepON Architecture

Building on the dummy-packet–enabled precise timing mechanism, KeepON addresses several key challenges to realize software-based TX determinism, enabling its deployment in industrial applications. The overall architecture of KeepON is given in Figure 4.

![](images/e2b6464b7ba3226ae9a6d39a8689ffaefce2bd9e9169868927a9462b5c27891e.jpg)  
Figure 4: The overall architecture of KeepON with the grey blocks highlighting our newly designed components. Dashedline blocks represent optional components for performance tuning (e.g., RX-EPHC and RX timestamping).

Challenge 1: Hardware-independent precise local timing. We design a KeepON driver model (➀) with three cooperating components: 1) the Continuous-Pacing Poll Mode Driver (CP-PMD) module, which maintains a continuous stream of transmissions at the line rate to establish a stable baseline for timing; 2) the Emulated PTP Hardware Clock (EPHC) module, which emulates a high-precision clock function by leveraging the predictable cadence of the dummy packet stream; and 3) the Scheduled Packet Insertion module, which precisely inserts data packets into the continuous stream by replacing designated dummy packets, thereby enforcing scheduled transmission times.

Challenge 2: Aligning local time with the network schedule. While the KeepON driver model establishes an accurate local clock at the end device, adhering to the absolute transmission times specified in the TSN network-wide schedule requires aligning this local clock with the global network time. To address this, we propose a Synchronization module (➁) that synchronizes the EPHC across multiple devices, utilizing lightweight protocols to achieve sub-microsecond accuracy and ensure coherent timing throughout the TSN system.

Challenge 3: Supporting heterogeneous traffic. Industrial applications carry both critical real-time flows with determinism requirements and non-critical best-effort flows [16,42,63]. To support heterogeneous industrial traffic, we design a Traffic Management module (➂) that handles diverse traffic types through traffic isolation via Direct Memory Access (DMA) ring partitioning and traffic pre-buffering using dedicated queues for different flow types.

In the following sections, we elaborate on the detailed design of each KeepON component.

![](images/7cb1a013d4fc3b2ea593a364a14eb69343b704d9234775b062a954ae0145ba1b.jpg)

Figure 5: DMA ring management operations in the KeepON driver model, illustrating both the Continuous-Pacing PMD (§3.1) and Scheduled Packet Insertion (§3.3).  
![](images/fe0c76ad9c73ac43afee81d9d7684af9346ab439e2bdeababf3079d06cc5f2f8.jpg)

![](images/9cd43cb1580c70ecc634c2a1348852ff27be2b1945aa2ba0cc2db1d6007ea80e.jpg)  
Figure 6: Comparison of CPU utilization of KeepON and GENET under different batch size and slot size settings. The error bars represent standard deviations.

## 3 KeepON Driver Model

## 3.1 Continuous-Pacing PMD (CP-PMD)

Unlike conventional drivers that perform on-demand packet transmission, CP-PMD aims to enable constant NIC transmission by filling idle bandwidth with corrupted packets, operating over a pre-initialized ring buffer populated with descriptors for fixed-size corrupted frames.

Figure 5 shows an example of a DMA ring buffer with 12 descriptors (➊). It implements a persistent polling loop in three steps: 1) Identify Transmitted Packets: The driver queries the current consumer index, identifying descriptors whose transmission has been completed. For example, the consumer index (black arrow) moves from 2 to 5, signifying that 3, 4, and 5 are transmitted (➌); 2): Reclaim and Reset Descriptors: It resets the completed descriptors (4, 5) back to the placeholder state with corrupted-CRC (➌), marking them as available for subsequent overwrites by the packet insertion mechanism (to be discussed in §3.3); 3) Advance Producer Index: PMD consistently advances the producer index by a certain batch size, informing the NIC how far it should continue to process descriptors in the ring buffer (➍). This continuous cycle of querying, resetting, and advancing indices ensures that the NIC hardware maintains continuous line-rate operation, regardless of whether any new application packets are inserted into the ring.

Parameter settings. In CP-PMD, the setting of two parameters, i.e., slot size and batch size, affects the system performance, e.g., real-time performance, CPU usage, and clock ac-

Period [µs]

curacy. The slot size determines the time granularity of packet transmissions, where a smaller slot size enables finer-grained timing control but increases system overhead due to more fre quent packet handling. The batch size specifies the number of descriptors that the producer index advances in each polling iteration (e.g., batch size is 5 in Fig. 5 (➍)). A larger batch size reduces per-packet processing costs, thus lowering CPU and PCIe overheads. But it comes at the expense of reduced time granularity, lower clock accuracy, and the flexibility in packet scheduling (immediate insertion window in §3.3).

Experimental validation. We evaluate CP-PMD’s continuous transmission efficiency by measuring receiver throughput and sender CPU utilization across slot sizes from 100 to 1500 bytes with a batch size fixed at 16. We compare CP-PMD (KeepON) against the conventional default driver (GENET), sending with raw socket with the same hardware settings. Figure 6 shows that CP-PMD consistently outperforms the conventional approach. CP-PMD achieves line-rate $( \geq 9 9 . 9 \%$ capacity) throughput at 300-byte packets and maintains CPU utilization $\leq 5 0 \%$ for packets at 800 bytes. In contrast, GENET requires 700-byte packets to reach line-rate and exhibits full CPU utilization across all packet sizes due to its on-demand transmission model.

## 3.2 Emulated PTP Hardware Clock

EPHC aims to provide a clock domain derived from the NIC’s packet counter via mapping the desired time instant to a specific DMA ring slot.

Clock specification. EPHC maps the constant-rate physical layer activity, enforced by CP-PMD, to a time base. To realize the mapping, we employ a linear clock model comprising three key components. The current time is calculated as: cyclecount  cycle-period + offset.

Cycle-count is derived by the packet counter, which increments with each transmitted packet and serves as the "ticks" of the emulated clock.

Cycle-period defines the duration of each transmission cycle and equals the division of slot size by line rate.

Offset serves as the clock’s epoch, aligning the origin of the emulated clock to a meaningful global time reference, such as UTC time [3]. It is obtained in the initialization phase.

Clock stability measurements. We compare the clock stability of the proposed EPHC with the Intel i210 NIC’s hardware PTP clock (PHC). Since the software-emulated EPHC cannot be directly interfaced with measurement equipment, we assess stability by using each clock to toggle a GPIO pin, generating a square wave with a $3 6 \mu \mathrm { s }$ period (as a multiple of $\mathrm { E P H C } \mathrm { s }$ clock granularity at 1500-byte slot size). The resulting periods are measured using a Tektronix TBS2000B oscilloscope.

As shown in Figure 7, the EPHC achieves a mean and median period closely matching the target, demonstrating comparable central tendency to the hardware clock. However,

![](images/cfe973162cc64a736b58746c8ad759f204a0f56e29fb44f2c7a70f0c47580b1c.jpg)

![](images/a223d8bfbf0956862222639435f394dda8be205301c882216e2ceca2e99e4300.jpg)  
Time of Period Start [s] (a) KeepON EPHC  
Period [µs]  
(b) KeepON EPHC

![](images/098daacda55489a33056f101d84c9317929b7f26a85f64c430240a305160471b.jpg)

![](images/bf0f48b200a84335fd8a49b5218ae41b5b58f3a9e3fea71ed9f4fb28952ddd50.jpg)  
(c) IEEE 1588 PHC  
(d) IEEE 1588 PHC

Figure 7: Comparison of clock stability of KeepON’s EPHC (Fig.(a)&(b)) and IEEE 1588 hardware clock (Fig.(c)&(d)), both targeting a 36 µs period.  
![](images/8560e9c48b6c808e26c21f2fdc1a5a3888b0b7d422de7ad8221860201c24545e.jpg)

![](images/49335366da8d96b71e2e1089315ed1b63adf37bbc73abd2436bc6cdd732cafb5.jpg)  
(a) Slot Size [bytes]  
(b) Batch Size  
Figure 8: Impact of slot size and batch size on the EPHC clock stability, evaluated by measuring the absolute time offset between the EPHC clock and system UTC clock.

EPHC exhibits higher jitter, reflected in the wider distribution of its measured periods in Figure 7(b) compared to the tighter distribution for the PHC in Figure 7(d). This increased jitter primarily stems from the granularity limits of EPHC’s packet-counting-based time estimation. Nevertheless, most of EPHC’s jitter remains within $\leq 1 \mu \mathrm { s }$ of the mean, indicating relatively controlled variation.

We further investigate how the slot size and batch size settings affect the clock stability of EPHC by continuously measuring the absolute offset between the EPHC and the system UTC clock. Figure 8 shows that both a larger slot size and a larger batch size lead to larger clock offsets. The former is due to the larger clock granularity and the latter is caused by the less frequent clock update. In the experiments, we also notice that the offset is negligible $( \leq 1 \mu \mathrm { s } )$ when the batch size is set smaller than 39.

Clock adjustment: To enable the EPHC clock to synchronize with other clocks in the network, two types of clock adjustments are supported. 1) Offset Adjustment aligns the EPHC’s time reference by either applying a fixed offset correction or directly setting the clock to a specified time. 2) Rate adjustment modifies the cycle-period, effectively adjusting the emulated clock’s progression rate to correct for frequency drift and maintain long-term alignment with a reference clock. These clock adjustments never modify the cycle count, which remains a monotonic counter tied solely to packet transmissions. This design principle ensures that transmission scheduling remains undisrupted during clock synchronization.

![](images/1dd86c8b3313e17ede198d5185893bd9c7e53e8659287c8f189ea0dcfd3796cc.jpg)  
Figure 9: Latency comparison for different padding strategies. Heatmaps show latency for padding (lighter is lower/better) based on packet size (y-axis) vs. target DMA slot size (x-axis).

## 3.3 Scheduled Packet Insertion

Unlike traditional drivers, which process packet descriptors in an FIFO manner, KeepON performs scheduled packet insertion and overwrites placeholder descriptors at specific indices in the DMA ring to achieve scheduled transmissions.

Insertion process. When an outgoing packet arrives at the driver with its designated scheduled time $( t _ { s c h } )$ in the EPHC clock domain, the driver calculates the target slot index as $( ( t _ { s c h } - \mathrm { o f f s e t } )$ / cycle-period) % $N ,$ where N is the DMA ring size, and performs three validation checks. 1) It verifies that the target slot is occupied by a placeholder descriptor associated with a corrupted CRC. 2) The target slot must be sufficiently ahead of the NIC’s current consumer index by at least one batch size, and before the consumer index wraps around in the next cycle to maintain a safe temporal margin, i.e., within immediate insertion window [c\_index + batch size, c\_index + N). This means a packet must arrive at the driver at least advance time of batch-size slot-size before its scheduled transmission time. 3) It verifies that the incoming packet’s application has ownership of the target slot (more details are discussed in §5.1). If all the validation checks succeed, the driver pads the packet to match the slot size and inserts it into the ring buffer at the target slot index. For example, as shown in Figure 5, packets are inserted at slots 4, 5, and 8 (➋), rather than being appended sequentially to the queue as in a conventional driver. After insertion, the driver updates the corresponding descriptor to mark the slot as valid by setting the CRC field to a correct value. If any validation check fails, the driver discards the packet and returns an error code to the application.

One challenge in packet insertion is padding outgoing packets to match fixed-size slots, which introduces significant memory write delays. Traditional drivers use zero-copy transmission with standard streaming DMA, directly mapping packet buffers (skbs) to the NIC’s DMA engine and unmapping them after transmission. This incurs a small and sizeindependent per-packet map/unmap overhead $( \leq 0 . 5 \mu \mathrm { s } )$ , as shown in Figure 9(a). However, zero-copy transmission loses its performance advantage when packets require padding, where the driver must write zeros to fill empty slot space, creating significant overhead for small packets in large slots, as shown in Figure 9(b). Even worse, if the skb lacks sufficient tailroom, a costly re-allocation, copy, padding (memset), and remapping sequence is triggered, adding significant and unpredictable latency. Figure 9(c) shows that this reallocation path often incurs latency exceeding 2 µs. Tests on Linux kernel 6.12 with uniformly distributed packet sizes reveal how frequently this occurs: for UDP and raw sockets, 37.5% of packets lack sufficient skb tailroom for slot padding, and for TCP, tailroom is always zero. This confirms that relying on streaming DMA for padding frequently triggers the costly reallocation behavior.

Packet padding. To address the padding overhead, we propose to use consistent DMA by pre-allocating and permanently mapping fixed-size packet buffers that match the transmission slot size (see implementation details in §A.3). When a new packet arrives, its payload is copied directly into the designated pre-mapped buffer, trading map/unmap overhead for a predictable memory copy cost. As shown in Figure 9(d), this approach keeps the packet insertion latency within 1.5 µs, primarily determined by the payload size. More importantly, since the buffers are fixed-size and reused, padding (zeroing the unused portion) can be efficiently deferred to CP-PMD’s polling phase (➌ in Figure 5) when resetting descriptors. This shifts the memory write overhead off the critical packet insertion path, leaving only the payload memcpy cost during scheduling.

We compare the total latency in the driver’s transmit path, measured from the moment when a packet arrives at the driver to the time when it is handed over to the NIC. Figure 10(a) shows the median delay of the KeepON driver and GENET. KeepON consistently achieves lower latency, with an average delay of $7 \mu \mathrm { s }$ compared to 11 µs for the baseline. This improvement primarily results from eliminating the DMA mapping/unmapping overhead and avoiding the IOMMU doorbell operation typically required to notify the NIC for transmission. By moving NIC notifications out of the critical data path (handled by the PMD), KeepON reduces transmission overhead and latency. Figure 10(b) compares the impact of different padding strategies. When using streaming DMA (square-mark line), its performance is close to that of consistent DMA, when all incoming packets have sufficient tailroom for padding and large packets are handled $( \geq 1 2 0 0 \ \mathrm { b y t e s } )$ . However, when tailroom is insufficient and reallocation is required, streaming DMA incurs significantly higher latency (diamond-mark line) due to padding, with an average delay of 17 $\mu \mathrm { s }$

![](images/66547fdbdfc0a403de1d3b86b586dc08a4a06f5ef6b2b43038cbe7fd643139a1.jpg)  
(a) vs. Driver Models

![](images/6a27607f5217634a493104cff8566a5b319c1c61acbab583f8c2fdca6d1244c2.jpg)  
(b) vs. Padding Approaches  
Figure 10: Comparison of total driver transmit path latency. (a) Median delay of KeepON and GENET. (b) Median delay of different padding approaches, comparing streaming DMA (w/o sufficient tailroom) versus consistent DMA.

## 4 Network-Wide Synchronization

To achieve end-to-end deterministic packet transmission, the EPHC clock must synchronize across other nodes to enable network-wide synchronization.

## 4.1 PTP Synchronization

We synchronize the EPHC clock using the IEEE 1588 PTP [26], which corrects both time offset and frequency drift relative to a master clock. As illustrated in Figure 11, PTP operates via a timed message exchange requiring four timestamps: sync sent by master at $t _ { 1 }$ , sync received by slave at $t _ { 2 } ,$ delay\_req sent by slave at $t _ { 3 }$ , and delay\_req received by master at $t _ { 4 }$ . Assuming symmetric network delay [26], the slave estimates the time offset each round of message exchange (➀) as $[ ( t _ { 2 } - t _ { 1 } ) - ( t _ { 4 } - t _ { 3 } ) ] / 2$ , which is used to adjust the EPHC’s Offset. Frequency differences, estimated by observing the change in offset over time, $e . g .$ , using two successive sync message timestamps $t _ { 1 } / t _ { 2 }$ and $t _ { 1 } ^ { n e x t } / t _ { 2 } ^ { n e x t }$ , are used to adjust the EPHC’s rate parameter (➁).

Obtaining precise timestamps $( t _ { 1 } , t _ { 2 } , t _ { 3 } , t _ { 4 } )$ within a driver or OS is challenging due to the inherent and random transmit delay and receive delay, $i . e . , J ^ { o u t }$ and $J ^ { i n }$ in Figure 11, respectively. Since KeepON enables the deterministic packet scheduling function, we are able to mitigate the uncertainty in TX timestamping by calculating the outgoing EPHC time. For RX timestamps, we follow the software timestamping approach where receive delays are inevitable.

Synchronization accuracy measurements. We compare the

![](images/8eccd90b8907cf423e61ad3418b799953474ed080d2d64135571f1dd2a3dc4da.jpg)  
Figure 11: Single-hop packet exchange and timestamping for PTP synchronization between master and slave demonstrating the calculation of clock offset and frequency adjustments.

![](images/ed63e4cc84a6800ee96d8f06ff80b982113b183fa507908b46c4424f41f8440e.jpg)

![](images/15483422e35a1556b7962af1211f4a4f91ed1f402f3c308be0a4175f42f59df2.jpg)  
(a) Master Clock  
(b) Slave Clock  
Figure 12: PTP synchronization accuracy comparison among KeepON, GENET, and IGB in a single-hop network.

PTP synchronization accuracy among KeepON, GENET, and IGB in a single-hop network with slot size and batch size in DMA set to 300 bytes and 1, respectively. As shown in Figure 12, hardware timestamping achieves the highest accuracy as expected (around 0.015 µs act as both master and slave). On the other hand, KeepON demonstrates significantly improved synchronization accuracy (0.3 µs as master and $3 . 7 \mu \mathrm { s }$ as slave) over software timestamping $( 0 . 5 \mu \mathrm { s }$ as master and $6 . 9 \mu \mathrm { s }$ as slave), due to more precise TX timestamps. To better understand the synchronization offset that arises from inaccurate TX/RX timestamping, we also conduct a theoretical synchronization analysis (detailed in Appendix §A.9), which shows that both clock granularity and timestamping jitter linearly affect synchronization accuracy.

## 4.2 Dual Clock Mechanism

To address the inherent inaccuracy of receive timestamps, we develop a Dual Clock Mechanism (optional) that maintains two distinct EPHC clocks simultaneously. We establish a second RX-EPHC, driven by a packet counter tracking incoming packets on the receive path. This requires the remote peer device also to transmit packets continuously at the line rate, to ensure a stable stream of incoming packets to drive the RX counter. The receive path utilizes another CP-PMD polling loop dedicated to monitoring the RX DMA ring.

Clock merging. The proposed dual EPHC setup provides two independent clocks and more accurate timestamping mechanism for both transmit and receive paths. However, the system requires a unified time reference for overall consistent operation and PTP synchronization. Therefore, we propose a clock merging algorithm to derive a unified clock time by dynamically merging the instantaneous values from the TX-EPHC $T _ { t x }$ and RX-EPHC $T _ { r x }$ . The algorithm handles two cases:

![](images/80180b9a739505103b30cbe5b5c7a05710a87b49a062aa76f7151ae2d897da2d.jpg)  
(a) Internal Clock Sync

![](images/e78fb4b408079650d955f26735570dc580044d8683e7d86a9e1af0af968c8a6b.jpg)  
(b) External Clock Sync  
Figure 13: Comparison of clock stability and synchronization accuracy for single clock (KeepON), dual clock (KeepON ❐), software clock (GENET) and hardware clock (IGB).

Large divergence: If the absolute difference $\left| T _ { t x } - T _ { r x } \right|$ exceeds a predefined 2<sub>τ</sub> worst-case clock jitter, we set the lagging clock to the leading clock. This is based on our practical observation of PMD that if the two clocks diverge significantly, it indicates a potential fault in the slower clock due to traffic burst or system jitter.

Small divergence: If the clocks are consistent with $\left| T _ { t x } - \right.$ $T _ { r x } | \leq 2 \tau$ , their values are combined using a heuristic function to produce a merged timestamp. Under a non-faulty state, we observe that clock jitter is predominantly due to delayed clock updates. Thus, we implement the merging function as [max $\cdot ( T _ { t x } , T _ { r x } ) + m i n ( T _ { t x } + \tau , T _ { r x } + \tau ) ] / 2$ . Then, assuming $T _ { t x }$ and $T _ { r x }$ have equal clock performance, the maximum possible jitter of the merged timestamp is reduced from <sub>τ</sub> to $\tau / 2$

Experimental validation. Experimental results show that the dual clock mechanism not only significantly improves synchronization accuracy but also improves clock stability. Figure 13(a) compares the clock stability, where the dual clock mechanism (KeepON ❐) achieves slightly better stabil ity with an absolute offset of 0.58 µs, compared to the single clock mechanism (KeepON) with an absolute offset of 0.64 µs. More importantly, KeepON ❐ has a much better 99th value of 5.3 µs, compared to that of KeepON (16.4 µs). This is because KeepON ❐ tends to merge two clocks with a large divergence to correct potential faults. Figure 13(b) shows the synchronization accuracy by comparing the offset with external clock. KeepON ❐ achieves higher accuracy with an absolute offset of 10 ns, compared to KeepON with 3.8 µs. Moreover, KeepON ❐ is shown to be slightly better than the hardware clock with an average absolute offset of 15 ns.

## 5 Heterogeneous Traffic Management

To support heterogeneous industrial traffic, the designed traffic management module aims to isolate real-time traffic and best-effort traffic through DMA ring partitioning.

![](images/2c5211e4001409bc259159914d6d6b0fd962c7fafe39f611e1393e84eb142b61.jpg)  
Figure 14: An illustration of traffic pre-buffering and traffic isolation mechanisms, including partitions for two realtime traffic classes (critical App#a and App#b), and two bestefforts traffic classes (general services and PTP).

## 5.1 Traffic Isolation

To achieve traffic isolation, we partition the DMA ring buffer into dedicated regions, with each region assigned to a specific traffic class. For example, as shown in Figure 14(b), the DMA ring buffer is partitioned into four distinct regions, each serving either a critical application (e.g., App #a and App #b) or best-effort traffic. This partitioning ensures strict isolation, if the packet of an application intends to be inserted into a slot in the ring buffer that is reserved for another traffic class (e.g., App #a inserts t=11, belongs to App #b ➌), the packet will be dropped.

Based on the partitioning mechanism, we need to determine the partition allocated to each traffic class to ensure that the resources specified by the partition can meet the timing requirements of the critical application. Unlike traditional time-triggered scheduling, our problem uniquely maps continuous-time transmissions onto a circular buffer where a packet scheduled at time t must occupy the slot determined by slot-size and ring size, and transmissions at different time compete for the same physical slot. To achieve this, we model this as a resource partitioning and traffic scheduling problem and provide the definition of a feasible schedule guaranteeing their timing requirements. The detailed modeling and formal constraints for this partitioning problem are provided in §A.8.

We employ Satisfiability Modulo Theories (SMT) [7] to translate the above variables and constraints into a system of logical and arithmetic constraints. An SMT solver, such as Z3 [14], can systematically search for a solution that satisfies all these constraints. If a solution is found, it readily provides a feasible partition and schedule; conversely, if the solver returns unsatisfiability, it indicates that no available partition exists under the given parameters. In this case, one can either increase the DMA ring size or change the efficiency parameters of PMD, e.g., reducing the slot size.

## 5.2 Traffic Pre-Buffering

If applications submit packets too early before the scheduled times that fall out of the range of the immediate insertion window discussed in §3.3, the packets need to be pre-buffered until the available window. To address this, we introduce the traffic pre-buffering mechanism. This involves maintaining intermediate software queues that decouple packet submission from immediate DMA insertion, allowing for orderly management and timely hand-off based on traffic class. Figure 14(a) illustrates this concept, where packets are pre-buffered in soft ware queues before being inserted into the DMA ring buffer. Real-time traffic with application-defined target transmission times $( t _ { s c h } )$ , are managed in a min-heap pre-buffering queue ordered by their scheduled timestamps [49]. A sepa rate software component periodically checks the heap’s root packet (earliest schedule) against the EPHC’s current time. If the root packet’s $t _ { s c h }$ enters immediate insertion window, it’s removed from the heap and sent to the PMD for scheduled insertion. The min-heap ensures real-time packets are inserted in earliest-deadline-first order.

Best-effort traffic without precise deadlines, uses a simpler FIFO queue for pre-buffering, with packets enqueued as received. When the Traffic Isolation logic identifies an available slot in the designated DMA ring partition (e.g., a placeholder slot at near future), a packet is dequeued from the FIFO’s head. This packet is then sent to PMD to be placed into the next available placeholder slot within its assigned partition.

## 6 Microbenchmarks

We evaluate the performance of KeepON across two complementary scenarios: 1) controlled microbenchmarks on a point-to-point link with two end devices directly connected via Ethernet to quantify KeepON’s core metrics (§6); and 2) a real-world case study on a multi-hop TSN testbed with switches to demonstrate end-to-end effectiveness (§7).

In this section, we focus on the microbenchmark results, assessing KeepON’s performance at the end devices by measuring TX jitter/latency, bandwidth efficiency, CPU utilization, and energy efficiency, in comparison to the default driver and hardware-offloading baselines. KeepON is implemented atop the GENET driver for the BCM2711 SoC’s Ethernet controller (see Appendix §A.3 for implementation details).

## 6.1 Experiment Setup

Two end devices are directly connected via an Ethernet cable. The sender runs on either: 1) a Raspberry Pi 4 Model B (Cortex-A72 @ 1.5GHz, 8GB LPDDR4 RAM) with its onboard Ethernet adapter for testing both the original GENET driver and KeepON; 2) a Raspberry Pi CM4 with PCIe I/O board equipped with an Intel i210 NIC running the IGB driver. We configure Linux ETF Qdisc differently for each approach: KeepON/IGB use it solely for pre-buffering due to their scheduling capabilities, while GENET relies on ETF for software-based timing control. We use default driver settings for GENET and IGB unless otherwise specified. All experiments operate at 1 Gbps line rate. The receiver consistently uses an Intel i210 NIC with IEEE 1588 PTP hardware timestamping (8 ns resolution) to measure jitter and delay at the MAC layer, excluding receiver network stack effects from our analysis.

![](images/25c32f2acdc7cb06ef1fdac72e11c4671b34b0ac8861052ff102bf7c1ff1a841.jpg)

![](images/3f6600212b411c083bbb7bc24d5704111dad3f0514136512982e85048ce9f5bd.jpg)  
(a) Packet Size [bytes] (Idle) (b) Packet Size [bytes] (Busy)  
Figure 15: TX jitter comparison with varied packet sizes and background traffic conditions.

## 6.2 TX Determinism

We evaluate TX determinism by measuring the inter-arrival times of packets at the receiver side over a back-to-back Ethernet connection, which directly reflects the sender’s transmission timing accuracy. We compare KeepON with GENET and IGB under two background traffic conditions, idle and busy, while varying the packet size of real-time traffic. In each experiment, we transmit $1 \times 1 0 ^ { 6 }$ packets with a target period of 1 ms, where the application issues packets 100 µs ahead of their scheduled transmission time.

Figure 15(a) presents the results under idle background traffic. KeepON consistently achieves the lowest inter-arrival jitter, recording 3.7 ns, compared to 7.7 ns for IGB and 480.1 ns for GENET. Under busy background traffic (Figure 15(b)), we observe similar trends, confirming that KeepON provides the most accurate scheduling across varying stream sizes and traf fic conditions. KeepON outperforms IGB because it schedules transmissions by aligning them to the line-rate byte flow at byte-level (8 ns) granularity, whereas the i210’s LaunchTime logic operates at a coarser 32 ns granularity [27].

## 6.3 TX Latency

We further evaluate transmission path latency by examining how close to the scheduled transmission time an application can generate data while still maintaining low jitter. A shorter transmission path latency enables fresher data delivery, thereby reducing data aging. To assess this, we vary the advance time $( 5 - 5 0 \mu \mathrm { s } )$ and the traffic period (20–100 µs), and measure receiver-side jitter following the same methodology as in the previous jitter analysis. This indirect approach avoids the timestamp synchronization challenges that complicate direct delay measurements.

Figure 16(a) shows that, for a 1 ms traffic period, KeepON maintains low jitter $( \leq 1 0 \mathrm { n s } )$ even with only $5 \mu \mathrm { s }$ advance time, whereas IGB requires at least $3 0 \mu \mathrm { s }$ to achieve stable operation and still exhibits much higher jitter $( \geq 0 . 3 \mu \mathrm { s } )$ . This demonstrates KeepON’s ability to accept data closer to transmission deadlines. Figure 16(b) evaluates varied traffic periods with a fixed $1 0 0 \mu \mathrm { s }$ advance time. KeepON successfully handles $2 0 \mu \mathrm { s }$ periods with jitter below 10 ns, while IGB fails to sustain reliable operation at any period $\leq 1 0 0 \mu \mathrm { s }$ . These results highlight KeepON’s efficient interrupt-free PMD operations and lightweight scheduling mechanism, enabling tighter timing guarantees than hardware-offloading solutions.

![](images/b20686cc0033b9bb7525d983bb83fccc1748078eaa954f4182005a7cd190f9fe.jpg)  
(a) Advance Time [µs]

![](images/afe2ac3ec370c45253ddc495de728693a794ac210c021a7501746c8cb611f196.jpg)  
(b) Traffic Period [µs]  
Figure 16: TX latency comparison under varying advance times and traffic periods.

## 6.4 Bandwidth Efficiency

Packet padding. This experiment quantifies the bandwidth overhead incurred by fixed-size transmission slots when packet payloads are smaller than the allocated slot size. The overhead arises only when the slot size exceeds the payload length, whereas perfectly matching the slot size to the payload eliminates any overhead.

Figure 17 reports bandwidth measurements for 100-byte and 500-byte payloads under varying UDP slot sizes. For 100- byte payloads (Figure 17(a)), throughput peaks at 218 Mbps with 200–300 byte slots but drops to 73.3 Mbps with 1500- byte slots due to excessive padding. For 500-byte payloads (Figure 17(b)), 600-byte slots achieve nearly 895 Mbps, whereas 1500-byte slots deliver only 367 Mbps. These results indicate that selecting the smallest slot size that accommodates the typical payload maximizes efficiency. This is particularly relevant for control systems, where packet sizes are usually uniform (e.g., our TSN case study pairs 200-byte packets with 200-byte slots). Larger slot sizes are preferable only when reducing CPU overhead and packets-per-second (PPS) handling is prioritized over payload efficiency (§6.5).

Traffic isolation. This experiment evaluates the effectiveness of the traffic isolation mechanism by measuring best-effort (BE) traffic bandwidth under different slot allocation settings. We use iPerf2 to generate BE traffic and vary the reserved slots as follows: KeepON-25% (8/32 slots), KeepON-50% (16/32 slots), and KeepON-100% (32/32 slots). Tests are conducted with UDP packets of 200, 400, 600, and 1400 bytes. Each run lasts 60 seconds and is repeated 10 times, with results averaged across repetitions.

Figure 18 demonstrates that KeepON effectively regulates BE traffic throughput via traffic isolation, providing predictable bandwidth control. With KeepON-100%, BE throughput closely matches that of GENET across all packet sizes and bandwidth settings. For 1400-byte packets, both GENET and KeepON-100% approach the target bandwidth of 800 Mbps before reaching saturation. For smaller packets (200 bytes), lower saturation points are observed due to higher per-packet processing overhead on a single CPU core. Notably, KeepON-100% occasionally outperforms GENET under high loads (above 600 Mbps), benefiting from PMD’s more efficient processing compared to interrupt-driven handling.

![](images/bd2d3292532e6aca2815b95ba44884a986c668ebdb232fde1707abfeb354eca1.jpg)  
Slot Size [bytes]

![](images/d5d8dd5c79a07035a67f4f06b34055e07a0678d809fcf7b91fde5e534f6b1270.jpg)  
Slot Size [bytes]  
Figure 17: Evaluation of KeepON’s fixed slot size mechanism and the impact of padding on UDP throughput.

These results demonstrate that KeepON provides precise isolation without incurring additional bandwidth overhead. Best-effort throughput closely follows the configured slot share (25%, 50%, 100%) across different packet sizes, confirming accurate enforcement of isolation. When provisioned at 100%, KeepON matches and occasionally exceeds the baseline GENET driver, showing that best-effort performance is not compromised when full resources are available.

## 6.5 CPU Utilization

The PMD operation in KeepON consumes CPU resources to support periodic ring reclamation and line-rate transmission. Figure 19 reports CPU utilization of PMD cores, measured with mpstat, under varying batch sizes and slot sizes in both single-clock and dual-clock configurations. Each measurement represents the average utilization over a 60-second run with idle background traffic. When varying batch size, the slot size is fixed at 300 bytes; when varying slot size, the batch size is fixed at 1.

Batch size. CPU utilization is highly sensitive to batch size in both configurations. In single-clock mode (Figure 19(a)), utilization remains near 100% for batch sizes below 39, then drops sharply as the batch size increases, reaching 6.3% at a batch size of 54. Dual-clock mode (Figure 19(b)) exhibits similar behavior across both TX and RX cores, with utilization decreasing from 100% to approximately 6% at batch size 54. Slot size. CPU utilization is strongly influenced by slot size in both configurations. In single-clock mode (Figure 19(c)), PMD core utilization remains at 100% for slot sizes 370 bytes, decreases to 26.9% at 400 bytes, and stabilizes around 1.7% for 790-byte slots. Dual-clock mode (Figure 19(d)) exhibits the same trend across both TX and RX cores.

These results indicate that PMD CPU overhead is highly sensitive to batch and slot size. Proper tuning can reduce utilization to minimal levels while sustaining full performance.

Batch Size  
![](images/fef47775c1648576af2a8b2b9fb24eef99cff9025aa06cbb52749f7d351161e9.jpg)  
(a) 200 Bytes

![](images/ebc7a5e5f490a76eca19eac17bfcf09d4b1501da8a0945ce39e7942090cb79f8.jpg)  
(b) 400 Bytes

![](images/d6456e6a8b9aba863dc58d0657861f63ba33816dff824ddf09da0f212894c4d6.jpg)  
Target Bandwidth [Mbits/s]  
(c) 600 Bytes

![](images/7c2fe61e0d01c45bef7457e612cfb3e1af92d90fcdbc8e1105cfb41ee34ad9f3.jpg)  
Target Bandwidth [Mbits/s]  
(d) 1400 Bytes

Figure 18: Best-effort traffic throughput under KeepON’s traffic isolation mechanism with varying UDP packet sizes.  
![](images/ce3364f84918e01d4c8b31750d8f5c707c4af23d1fca7a3f3a4bdf5b851a3265.jpg)

![](images/810dae4ed5abee9ce1d283799ff098a56db396033cc7c43fe48b924644dd7f12.jpg)  
(b) KeepON ❐

(a) KeepON  
![](images/98aa09ec4eee451a24e528e131b48653d68d6d794e18c4634cc5eb92bfa5b5b9.jpg)  
(c) KeepON

![](images/37c877059e8f20e0c3f477bf38abfff6a61c0c0a4a13ec8572987afcadafb922.jpg)  
(d) KeepON ❐  
Figure 19: Sender CPU utilization of KeepON’s CP-PMD as a function of batch size and slot size. CPU utilization was measured using mpstat with the system under idle state.

## 6.6 Energy Efficiency

We evaluate KeepON’s energy efficiency by measuring power consumption under various experimental settings. The baseline driver GENET exhibits load-dependent power consumption, starting at 1.9W at idle and increasing linearly with traffic load to 4.6W at 1 Gbps throughput. In contrast, KeepON’s power profile depends significantly on PMD configuration, revealing two distinct operational regimes: 1) Non-optimized configs: KeepON consumes 3.4W at idle, which is 1.5W higher than GENET but maintains nearly constant power consumption regardless of bandwidth utilization; 2) Optimized configurations: With larger batch-size or slot size reduce KeepON’s idle power to 2.7W (only 0.8W above GENET) while preserving the constant consumption profile. Crucially, this configuration makes KeepON more energy-efficient than GENET at traffic rates 300 Mbps. For example, at 1 Gbps, GENET consumes 4.6W while KeepON maintains 2.7W with a 41% reduction in power consumption.

## 7 Case Study

We evaluate KeepON’s effectiveness through a case study on the Cyber-Physical Testbed (CPT) deployed at UConn, a multi-hop heterogeneous TSN network (Figure 20). Using the CPT’s network topology (Figure 20(b)) and traffic flows (Table 4), we replicate the network backbone on a TSN testbed (Figure 20(e)) to conduct experiments. This setup allows direct capture of MAC-layer timestamps for accurate measurement of delay and jitter, while providing flexible adjustment of flow sampling rates for long-duration evaluations.

RETHi Cyber-Physical Testbed (CPT). CPT supports deepspace habitat research by integrating hardware and simulation components over a 1 Gbps TSN network (Figure 20(a,b)). Cyber components, e.g., the modular space habitat model, nuclear power system, and environmental control and life sup port system (ECLSS), run on a real-time simulation platform (e.g., Opal-RT). Physical components—including structural elements, power distribution and consumption systems, and a robotic arm—are implemented as hardware under test.

The CPT includes both TSN-capable and legacy components due to cost and operational constraints. Highperformance real-time devices, such as Opal-RT, feature TSN NICs with IEEE 1588 PTP hardware clocks and scheduling offloading, enabling deterministic communication. In contrast, many physical components rely on legacy interfaces—for example, the power supply uses RS-232 and power relays receive analog signals (Figure 20(c,d)). To integrate these devices, we employ three Raspberry Pi 4B units as network gateways, which are cost-effective, easily updatable, and support multiple I/O interfaces (serial, GPIO, WiFi, Ethernet). Since the RPi 4B’s BCM2711 NIC lacks scheduled transmission support, we prototype KeepON on this platform and compare its performance against the original GENET Ethernet driver in TSN integration.

TSN Testbed. Figure 20(e) shows our TSN testbed, which consists of four TTTech FPGA-based network bridges, three RPi 4B devices running KeepON to emulate legacy components, four RPi CM4 units with TSN NICs emulating realtime components, and a Central Network Controller (CNC) on an RPi 4B responsible for schedule computation and distribution. The RPi CM4 listeners use IEEE 1588 hardware timestamping to capture MAC-layer packet arrival times.

![](images/bacf54aa9121ae1a77baeb1adab3b20f260038e2611e10e0dd28d7532b667189.jpg)  
Figure 20: Overview of the RETHi Cyber-Physical Testbed (a-d) and TSN testbed (e).

Table 1: Delay comparison across 7 critical flows.
<table><tr><td rowspan=2 colspan=1>FlowId</td><td rowspan=1 colspan=3>GENET Delay [µs]</td><td rowspan=1 colspan=3>KeepON Delay [µs]</td></tr><tr><td rowspan=1 colspan=1>Mean</td><td rowspan=1 colspan=1>P99</td><td rowspan=1 colspan=1>Max</td><td rowspan=1 colspan=1>Mean</td><td rowspan=1 colspan=1>P99</td><td rowspan=1 colspan=1>Max</td></tr><tr><td rowspan=1 colspan=1>1</td><td rowspan=1 colspan=1>8.8</td><td rowspan=1 colspan=1>8.8</td><td rowspan=1 colspan=1>8.8</td><td rowspan=1 colspan=1>8.8</td><td rowspan=1 colspan=1>8.8</td><td rowspan=1 colspan=1>12.7</td></tr><tr><td rowspan=1 colspan=1>2</td><td rowspan=1 colspan=1>15.5</td><td rowspan=1 colspan=1>15.6</td><td rowspan=1 colspan=1>19.7</td><td rowspan=1 colspan=1>12.4</td><td rowspan=1 colspan=1>12.4</td><td rowspan=1 colspan=1>16.5</td></tr><tr><td rowspan=1 colspan=1>3</td><td rowspan=1 colspan=1>29.2</td><td rowspan=1 colspan=1>1008.8</td><td rowspan=1 colspan=1>1008.8</td><td rowspan=1 colspan=1>12.4</td><td rowspan=1 colspan=1>12.4</td><td rowspan=1 colspan=1>12.4</td></tr><tr><td rowspan=1 colspan=1>4</td><td rowspan=1 colspan=1>936.7</td><td rowspan=1 colspan=1>1010.5</td><td rowspan=1 colspan=1>1010.5</td><td rowspan=1 colspan=1>12.1</td><td rowspan=1 colspan=1>12.1</td><td rowspan=1 colspan=1>12.1</td></tr><tr><td rowspan=1 colspan=1>7</td><td rowspan=1 colspan=1>980.6</td><td rowspan=1 colspan=1>1009.2</td><td rowspan=1 colspan=1>1009.2</td><td rowspan=1 colspan=1>12.4</td><td rowspan=1 colspan=1>12.4</td><td rowspan=1 colspan=1>12.4</td></tr><tr><td rowspan=1 colspan=1>8</td><td rowspan=1 colspan=1>10.3</td><td rowspan=1 colspan=1>10.5</td><td rowspan=1 colspan=1>12.4</td><td rowspan=1 colspan=1>8.5</td><td rowspan=1 colspan=1>8.5</td><td rowspan=1 colspan=1>8.6</td></tr><tr><td rowspan=1 colspan=1>12</td><td rowspan=1 colspan=1>5.2</td><td rowspan=1 colspan=1>5.2</td><td rowspan=1 colspan=1>5.2</td><td rowspan=1 colspan=1>5.2</td><td rowspan=1 colspan=1>5.2</td><td rowspan=1 colspan=1>5.2</td></tr></table>

We evaluate 12 critical flows representative of RETHi CPT traffic patterns (details in Appendix §A.5). Among these, flows F2–F4 and F7–F8 are generated by KeepON/GENET, while the remaining flows are handled via hardware scheduling offload from TSN NICs. All flows transmit uniform 200- byte packets with 1-ms periods, forming a 1-ms hyperperiod. The TSN schedule is generated using [43]. KeepON’s PMD slot size matches the packet size, and ring buffer isolation is configured according to each flow’s period and offset to ensure compliance with the global TSN schedule.

Results. We measure schedule-to-delivery delay for seven critical flows traversing the multi-hop TSN testbed. Table 1 shows that KeepON maintains deterministic delays closely matching the expected TSN schedule, with sub-microsecond jitter. In contrast, under the same TSN schedule, GENET exhibits significantly higher delays, with P99 delays for flows F3, F4, and F7 exceeding their 1-ms period.

## 8 Related Work

Existing solutions for end devices to achieve deterministic communications fall into two categories (see Appendix §A.1 for detailed discussion).

Hardware-dependent approaches include FPGA/SoCbased systems [30, 33, 44] that achieve precise timing but lack flexibility and require specialized platforms. More practical solutions widely use general systems with specialized

NICs that support hardware offloading [10, 12, 23, 61], offering better integration, but still requiring specific hardware that is unavailable in legacy and embedded systems.

Hardware-independent approaches focus on reducing average latency rather than providing TX determinism [5, 24, 46– 48, 59, 64]. While the kernel provides software TSN mechanisms like TAPRIO and ETF for traffic shaping and scheduling, their deterministic performance degrades significantly without hardware support [49, 60]. For specialized network stack targets determinism, pure software approaches still suffer from tens of microseconds ofjitter, inherent random delays from the OS and PCIe, and fail the TSN requirements [11,19].

## 9 Conclusion

This paper presents KeepON, a novel software-based network driver model supporting deterministic traffic on end devices equipped with standard NICs. KeepON’s driver model integrates three key components, Continuous-Pacing PMD, Emulated PTP Hardware Clock, and Scheduled Packet Insertion, to achieve precise and deterministic traffic scheduling. To extend support for end-to-end determinism for network integration and heterogeneous traffic types, we further propose two additional modules: the Synchronization module and the Traffic Management module. Extensive evaluations of our prototype, including both microbenchmarks and testbed integration, demonstrate that KeepON outperforms standard drivers and achieves performance comparable to hardwarebased solutions. These results mark a significant step toward enabling deterministic communication on commodity platforms, offering a more flexible and accessible path to deploying deterministic networking in real-world systems.

## 10 Acknowledgement

The work is supported in part by the National Science Foundation Grant CNS-2008463, CNS-2432533 and the NASA STRI Resilient Extraterrestrial Habitats Institute (RETHi) under grant number 80NSSC19K1076.

## References

[1] IEEE standard for local and metropolitan area networks – bridges and bridged networks - amendment 25: Enhancements for scheduled traffic. IEEE Std 802.1Qbv-2015, 2016.

[2] IEEE standard for local and metropolitan area networks– bridges and bridged networks, July 2018.

[3] Time and phase synchronization aspects of packet networks, October 2020. Series G: Transmission systems and media, digital systems and networks.

[4] Intel ethernet controller i225 series - product documents. https://www.intel.com/content/ www/us/en/products/details/ethernet/ gigabit-controllers/i225-controllers/docs. html, 2023.

[5] Albert Gran Alcoz, Alexander Dietmüller, and Laurent Vanbever. SP-PIFO : Approximating Push-In First-Out behaviors using Strict-Priority queues. In 17th USENIX Symposium on Networked Systems Design and Implementation (NSDI 20), pages 59–76, 2020.

[6] Ahmed Amari and Ahlem Mifdaoui. Specification and performance indicators of aeroring—a multiple-ring ethernet network for avionics embedded systems. Sensors, 18(11):3871, 2018.

[7] Clark Barrett, Roberto Sebastiani, Sanjit A Seshia, and Cesare Tinelli. Satisfiability modulo theories. In Handbook ofsatisfiability, pages 1267–1329. IOS Press, 2021.

[8] Mohammadreza Barzegaran, Niklas Reusch, Luxi Zhao, Silviu S Craciunas, and Paul Pop. Real-time traffic guarantees in heterogeneous time-sensitive networks. In Proceedings of the 30th International Conference on Real-Time Networks and Systems, pages 46–57, 2022.

[9] Josef Berwanger, Christian Ebner, Anton Schedl, Ralf Belschner, Sven Fluhrer, Peter Lohrmann, Emmerich Fuchs, Dietmar Millinger, Michael Sprachmann, Florian Bogenberger, et al. Flexray–the communication system for advanced automotive control systems. SAE transactions, pages 303–314, 2001.

[10] Marcin Bosk, Filip Rezabek, Kilian Holzinger, Angela Gonzalez Marino, Abdoul Aziz Kane, Francesc Fons, Jörg Ott, and Georg Carle. Methodology and infrastructure for TSN-based reproducible network experiments. IEEE Access, 10, 2022.

[11] Alex Brinkman, Justin Morris, Irene Chen, Nabeel Sheikh, and Patrick Warren. Fastcat: an open-source library for composable ethercat control systems. In 2021 IEEE Aerospace Conference (50100), pages 1–8, 2021.

[12] James Coleman, Sara Almalih, Alexander Slota, and Yann-Hang Lee. Emerging cots architecture support for real-time TSN ethernet. In Proceedings ofthe 34th ACM/SIGAPP Symposium on Applied Computing, 2019.

[13] Xiaotian Dai, Shuai Zhao, Yu Jiang, Xun Jiao, Xiaobo Sharon Hu, and Wanli Chang. Fixed-priority scheduling and controller co-design for time-sensitive networks. In Proceedings of the 39th International Conference on Computer-Aided Design, pages 1–9, 2020.

[14] Leonardo De Moura and Nikolaj Bjørner. Z3: An efficient SMT solver. In International conference on Tools and Algorithms for the Construction and Analysis of Systems, 2008.

[15] Rob Donnelly. TSN time synchronization: NASA’s use cases and needs. Presented at IEEE P802.1DP/SAE AS6675 Ad Hoc, May 2022. Available: https: //www.ieee802.org/1/files/public/docs2022/ dp-donnelly-NASA-needs-0522-v00.pdf.

[16] Josef Dorr, Karl Weber, and Steven Zuponcic. Use Cases IEC/IEEE 60802. 2018.

[17] Paul Emmerich, Sebastian Gallenmüller, Daniel Raumer, Florian Wohlfart, and Georg Carle. Moongen: A scriptable high-speed packet generator. In Proceedings ofthe 2015 Internet Measurement Conference, pages 275–287, 2015.

[18] Paul Emmerich, Maximilian Pudelko, Simon Bauer, and Georg Carle. User space network drivers. In Proceedings of the 2018 Applied Networking Research Workshop, pages 91–93, 2018.

[19] Dario Faggioli, Juri Lelli, Claudio Scordino, and Luca Abeni. SCHED\_DEADLINE scheduling in the Linux kernel, 2014. Earliest Deadline First scheduler with Constant Bandwidth Server, available since Linux 3.14.

[20] Daniel Firestone, Andrew Putnam, Sambhrama Mundkur, Derek Chiou, Alireza Dabagh, Mike Andrewartha, Hari Angepat, Vivek Bhanu, Adrian Caulfield, Eric Chung, et al. Azure accelerated networking: SmartNICs in the public cloud. In 15th USENIX Symposium on Networked Systems Design and Implementation (NSDI 18), pages 51–66, 2018.

[21] Wolfgang Fischer, Joseph Gelish, and Michael Hegarty. Aerospace TSN use cases, traffic types, and requirements. 2021.

[22] Thomas Frühwirth, Wilfried Steiner, and Bernhard Stangl. Ttethernet sw-based end system for autosar. In 10th IEEE International Symposium on Industrial Embedded Systems (SIES), pages 1–8. IEEE, 2015.

[23] Alexej Grigorjew, Philip Diederich, Tobias Hoßfeld, and Wolfgang Kellerer. Affordable measurement setups for networking device latency with sub-microsecond accuracy. 2022.

[24] Jinho Hwang, K K\_ Ramakrishnan, and Timothy Wood. Netvm: High performance and flexible networking using virtualization on commodity platforms. IEEE Transac tions on Network and Service Management, 12(1):34– 47, 2015.

[25] IEC. Industrial communication networks - fieldbus specifications. Standard IEC 61158, International Electrotechnical Commission, Geneva, Switzerland, 2019.

[26] ieee. Ieee standard for a precision clock synchroniza tion protocol for networked measurement and control systems. IEEE Std 1588-2019 (Revision ofIEEE Std 1588-2008), pages 1–499, 2020.

[27] Intel Corporation. Intel Ethernet Controller I210 Datasheet, March 2023. Revision 3.7.

[28] ISO. Road vehicles – functional safety. International Standard ISO 26262:2018, International Organization for Standardization, Geneva, Switzerland, 2018. Parts 1-12.

[29] Shantanu Kumar, Ahmed Abu-Siada, Narottam Das, and Syed Islam. Review of the legacy and future of iec 61850 protocols encompassing substation automation system. Electronics, 12(15):3345, 2023.

[30] Eleftherios Kyriakakis, Maja Lund, Luca Pezzarossa, Jens Sparsø, and Martin Schoeberl. A time-predictable open-source ttethernet end-system. Journal of Systems Architecture, 2020.

[31] Ki Suh Lee, Han Wang, and Hakim Weatherspoon. SoNIC : Precise realtime software access and control of wired networks. In 10th USENIX Symposium on Networked Systems Design and Implementation (NSDI 13), pages 213–225, 2013.

[32] Ao Li and Ning Zhang. Data-flow availability: Achieving timing assurance in autonomous systems. In 18th USENIX Symposium on Operating Systems Design and Implementation (OSDI 24), pages 445–463, 2024.

[33] Chenglong Li, Zonghui Li, Tao Li, Cunlu Li, and Baosheng Wang. A deterministic embedded end-system tightly coupled with TSN schedule. IEEE Transactions on Computer-Aided Design ofIntegrated Circuits and Systems, 2023.

[34] Linux Foundation Real-Time Project. PREEMPT\_RT real-time Linux kernel patches, 2024. Real-time patches for Linux kernel, merged into mainline kernel 6.12.

[35] Andrew Loveless. On time-triggered Ethernet in NASA’s Lunar Gateway. In Avionics Architectures Community of Practice, Houston, Texas, July 2020. NASA Johnson Space Center. NASA Technical Report 20205005104. Available: https: //ntrs.nasa.gov/api/citations/20205005104/ downloads/2020-07-26-AA-CoP.pdf.

[36] Andrew Loveless. Impact of switch plane redundancy on network availability. In Artemis Network Validation and Integration Laboratory (ANVIL) Education and Training, 2022.

[37] Michael M Madden. Challenges using the linux network stack for real-time communication. In AIAA Scitech 2019 Forum, page 0503, 2019.

[38] G Frank McCormick, CR Spitzer, U Ferrell, and T Ferrell. Certification of civil avionics. Digital Avionics Handbook, 3:9–1, 2015.

[39] Naresh Ganesh Nayak, Frank Dürr, and Kurt Rothermel. Time-sensitive software-defined network (tssdn) for real-time applications. In Proceedings of the 24th International Conference on Real-Time Networks and Systems, pages 193–202, 2016.

[40] Rolf Neugebauer, Gianni Antichi, José Fernando Zazo, Yury Audzevich, Sergio López-Buedo, and Andrew W Moore. Understanding pcie performance for end host networking. In Proceedings ofthe 2018 Conference of the ACM Special Interest Group on Data Communication, pages 327–341, 2018.

[41] NVIDIA Corporation. Accurate Scheduling - NVIDIA 5T Technology User Manual v1.0. NVIDIA, 2024. Accessed: 2024.

[42] Description of Converged Traffic Types Industry IoT Consortium. time sensitive networks for flexible manufacturing testbed characterization and mapping of converged traffic types. 2019.

[43] Maryam Pahlevan, Nadra Tabassam, and Roman Obermaisser. Heuristic list scheduler for time triggered traffic in time sensitive networks. ACM Sigbed Review, 16(1):15–20, 2019.

[44] Wei Quan, Wenwen Fu, Jinli Yan, and Zhigang Sun. OpenTSN: an open-source project for time-sensitive networking system development. CCF Transactions on Networking, 3, 2020.

[45] Sivasankar Radhakrishnan, Yilong Geng, Vimalkumar Jeyakumar, Abdul Kabbani, George Porter, and Amin Vahdat. SENIC : Scalable NIC for End-Host rate limiting. In 11th USENIX Symposium on Networked Systems Design and Implementation (NSDI 14), pages 475–488, 2014.

[46] Deepti Raghavan, Shreya Ravi, Gina Yuan, Pratiksha Thaker, Sanjari Srivastava, Micah Murray, Pedro Henrique Penna, Amy Ousterhout, Philip Levis, Matei Zaharia, et al. Cornflakes: Zero-copy serialization for microsecond-scale networking. In Proceedings of the 29th Symposium on Operating Systems Principles, pages 200–215, 2023.

[47] Hugo Sadok, Nirav Atre, Zhipeng Zhao, Daniel S Berger, James C Hoe, Aurojit Panda, Justine Sherry, and Ren Wang. Enso¯ : A streaming interface for NIC-Application communication. In 17th USENIX Symposium on Operating Systems Design and Implementation (OSDI 23), pages 1005–1025, 2023.

[48] Ahmed Saeed, Yimeng Zhao, Nandita Dukkipati, Ellen Zegura, Mostafa Ammar, Khaled Harras, and Amin Vahdat. Eiffel: Efficient and flexible software packet scheduling. In 16th USENIX Symposium on Networked Systems Design and Implementation (NSDI 19), pages 17–32, 2019.

[49] Jesus Sanchez-Palencia and Vinicius Costa Gomes. ETF - Earliest TxTime First. The Linux Foundation, 2023. Linux Traffic Control Manual.

[50] Henry N Schuh, Arvind Krishnamurthy, David Culler, Henry M Levy, Luigi Rizzo, Samira Khan, and Brent E Stephens. Cc-nic: a cache-coherent interface to the nic. In Proceedings of the 29th ACM International Conference on Architectural Supportfor Programming Languages and Operating Systems, Volume 1, pages 52– 68, 2024.

[51] Maik Seewald. Iec tr 61850-90-13: Deterministic networking in power automation. Presentation, IEEE 802.1 Working Group, November 2018. IEC TC57, WG10.

[52] Naveen Kr Sharma, Chenxingyu Zhao, Ming Liu, Pravein G Kannan, Changhoon Kim, Arvind Krishna murthy, and Anirudh Sivaraman. Programmable calendar queues for high-speed packet scheduling. In 17th USENIX Symposium on Networked Systems Design and Implementation (NSDI 20), pages 685–699, 2020.

[53] Christian E Silva, Herta Montoya, Shirley J Dyke, Seungho Rhee, Motahareh Mirfarah, Manuel Salmeron, Hyunjin Park, Zhiwei Chu, Jie Ma, Murali Krishnan Rajasekharan Pillai, et al. Development of a cyber– physical testbed for smart and resilient space habitats. ASCE OPEN: Multidisciplinary Journal of Civil Engineering, 3(1):04025007, 2025.

[54] Livio Soares and Michael Stumm. FlexSC : Flexible system call scheduling with Exception-Less system calls. In 9th USENIX Symposium on Operating Systems Design and Implementation (OSDI), 2010.

[55] Brent Stephens, Aditya Akella, and Michael Swift. Loom: Flexible and efficient NIC packet scheduling. In 16th USENIX Symposium on Networked Systems Design and Implementation (NSDI 19), pages 33–46, 2019.

[56] Ryousei Takano, Tomohiro Kudoh, Yuetsu Kodama, Motohiko Matsuda, Hiroshi Tezuka, and Yutaka Ishikawa. Design and evaluation of precise software pacing mechanisms for fast long-distance networks. PFLDnet 2005, 2005.

[57] TTTech. Aviation & space products. https: //www.tttech.com/aerospace/products?field\_ tags\_target\_id\_3=194, 2025. Accessed: 2025-09- 18.

[58] TTTech Industrial. TTTech Industrial’s distributed control system integrated in world’s first 15 MW wind turbine built by Vestas. Press Release, September 2022.

[59] William Tu, Yi-Hung Wei, Gianni Antichi, and Ben Pfaff. Revisiting the open vswitch dataplane ten years later. In Proceedings of the 2021 ACM SIGCOMM 2021 Conference, pages 245–257, 2021.

[60] Marian Ulbricht, Stefan Senk, Hosein K Nazari, How-Hang Liu, Martin Reisslein, Giang T Nguyen, and Frank HP Fitzek. Tsn-flextest: Flexible tsn measurement testbed. IEEE Transactions on Network and Service Management, 21(2):1387–1402, 2023.

[61] Chuanyu Xue, Tianyu Zhang, and Song Han. Towards cost-effective real-time high-throughput end station design for time-sensitive networking (tsn). In Proceedings ofthe 61st ACM/IEEE Design Automation Conference, pages 1–6, 2024.

[62] Tianyu Zhang, Gang Wang, Chuanyu Xue, Jiachen Wang, Mark Nixon, and Song Han. Time-sensitive networking (tsn) for industrial automation: Current advances and future directions. ACM Computing Surveys, 57(2):1–38, 2024.

[63] Tianyu Zhang, Chuanyu Xue, Jiachen Wang, Zelin Yun, Natong Lin, and Song Han. A survey on industrial internet of things (iiot) testbeds for connectivity research. arXiv preprint arXiv:2404.17485, 2024.

[64] Yang Zhou, Xingyu Xiang, Matthew Kiley, Sowmya Dharanipragada, and Minlan Yu. DINT : Fast In-Kernel distributed transactions with eBPF . In 21st USENIX Symposium on Networked Systems Design and Implementation (NSDI 24), pages 401–417, 2024.

## A Appendix

## A.1 Detailed Related Work

Existing works supporting deterministic communication on end devices can be broadly classified into hardware-dependent and hardware-independent solutions.

Hardware-Dependent Solutions. Several hardware-based approaches have been developed to enhance network performance and scheduling efficiency by leveraging specialized hardware features. For instance, SENIC [45] demonstrates scalable NIC rate limiting on NetFPGA. Loom [55] provides flexible NIC packet scheduling through hardware modifications to improve scheduling efficiency. Azure Accelerated Networking [20] demonstrates the production-scale deployment of FPGAs, achieving low VM-VM latencies and 32 Gbps throughput. Programmable Calendar Queues [52] enable time-aware priority escalation on programmable switches, such as Barefoot Tofino, for algorithms requiring dynamic packet priority changes. While these approaches significantly improve performance and scheduling flexibility, they focus on throughput optimization and average latency reduction rather than providing strict timing determinism.

There are several hardware-dependent solutions that aim to achieve deterministic communication at end devices by leveraging specific hardware features, which provide highly precise scheduling and synchronization capabilities.

Specialized Platform. One type of solution relies on FPGAs or specialized System-on-Chip (SoC). For instance, Quan et al. [44] propose an SDN-based TSN control mechanism using Xilinx FPGA with a novel management protocol. Kyriakakis et al. [30] present the design and implementation of a timepredictable TTEthernet end system based on the open-source Patmos processor. In [33], an open-source FPGA TSN end device implementation is proposed to support precise timetriggered task release. However, the specialized nature of these FPGA/SoC-based solutions limits their applicability and easy integration into existing systems.

General Systems with Specialized NICs. Another common and more widely adopted hardware-dependent approach utilizes general-purpose OS (e.g., Linux) augmented with specialized NICs that support hardware offloading. In this thread of work, several research efforts have been conducted to improve delay, jitter, and system throughput [10,12,23]. Besides interacting via standard Linux APIs, some other works employ user-space frameworks, e.g., DPDK, to bypass kernel overhead and gain finer control [39, 61]. This approach is flexible since it leverages a standard OS and typically does not require extensive, ground-up development, making it costeffective. However, it still requires specific NIC hardware, which is unavailable in legacy systems, and some embedded systems may not even have an available PCIe port to install such an extension NIC, such as Raspberry Pi and Arduino.

![](images/eae7685e4d8a739a86b12d08ab0baa7be6b2501d25351beb0029002b9e876db9.jpg)  
Figure 21: Comparison of packet transmission timing control methods on end devices.

Hardware-Independent Design Several existing studies aim to reduce packet transmission latency at the network stack or OS level using hardware-independent techniques, including kernel bypass [24], accelerated eBPF/XDP processing [59,64], and streamlined network stacks [47]. Recent software packet scheduling advances, such as Eiffel [48], which uses integerbased priority queues to achieve O(1) scheduling operations, and SP-PIFO [5], which approximates complex scheduling on commodity hardware, demonstrate significant efficiency improvements. However, these approaches focus on packet ordering (priority) rather than precise transmission time. Corn flakes [46] demonstrates µs-scale networking via zero-copy serialization, achieving higher throughput than pure software approaches. Although these methods can reduce average latency, they do not guarantee strict timing determinism.

Purely software-based approaches for deterministic communication remain rare and typically suffer from performance limitations compared to hardware solutions, largely due to inherent sources of random delay, as discussed in §1. Although the Linux kernel provides software TSN mechanisms like TAPRIO and ETF for traffic shaping and scheduling (operable even without hardware offloading), their deterministic performance degrades significantly without using with specialized NICs [49, 60]. The PREEMPT\_RT Linux kernel patches [34] provide a foundation for kernel-level realtime networking, achieving 100µs worst-case scheduling latency, while SCHED\_DEADLINE offers EDF scheduling with temporal isolation for time-critical tasks [19]. Frühwirth et al. [22] propose a software-based TTEthernet end system that achieves 30 µs jitter for time-triggered transmissions. Similarly, Fastcat [11], an open-source C++ library for EtherCAT end devices using standard NICs, supports 1 kHz real-time communication but lacks evaluation of its deterministic performance and remains limited to 100 Mbps EtherCAT networks.

## A.2 Background

Delay Components on End Devices. In this section we discuss why scheduling offloading is necessary and simply reducing average delay cannot guarantee TX determinism. When a real-time flow is transmitted over a deterministic network, the data originates from the application layer on the end device, typically through a system call (e.g., send\_msg) that requests the operating system to dispatch the packet toward the network interface, as shown in Figure 21(a). The path of this data flow from the user space to the physical medium, however, includes a series of processing stages that collectively introduce non-deterministic delay. These delays originate from both operating system behavior and architectural constraints, and together they pose significant challenges to the deterministic timing performance of end systems.

Architecture-level delay. One major source of timing variability stems from contention on the PCIe fabric (➊), where multiple concurrent data transfers can cause unpredictable access latencies in the order of 10 µs [12, 40, 61]. Memory-mapped I/O (MMIO) operations (➊) may also experience fluctuating delays depending on the system load (e.g., worsened by small-write bursts) and cache coherency mechanisms [18, 50]. Other sources of architecture-level delay include batching mechanisms used by modern PCIe and NICs (➊, ➋), fetching policies implemented on NICs (➋), and latency introduced by I/O Memory Management Unit [1, 4, 10, 23, 41].

OS-level delay (➌). Further sources of non-determinism emerge due to the general-purpose nature of modern kernels, even when enabled with real-time capabilities. For example, dynamic resource management mechanisms, e.g., dynamic socket buffer tuning, introduce delay variability from buffer reallocation or page fault under memory pressure [37]. In addition, interrupts, context switches and task preemption in the network stack and scheduling process can both result in unpredictable delays [54, 61].

To deal with these non-deterministic timing variability, an increasingly adopted approach is to offload the responsibility of precise packet timing control from the OS (e.g., real-time scheduling, interrupt management) to the NIC [10, 12, 23, 39, 61]. Examples include Intel’s LaunchTime feature on i210/i225 controllers, NVIDIA Mellanox’s Accurate Scheduling technology, and IEEE 802.1Qbv Time-Aware Shaper [1, 4, 41]. This approach fundamentally changes the timing control paradigm. As shown in Figure 21(b), rather than relying on the CPU to initiate transmission at a specific time, the driver specifies a future transmission timestamp, and the NIC independently takes responsibility to enforce it. Once the timestamp is set, the packet resides in the NIC’s hardware queue until the scheduled time when it is released onto the network medium. This strategy essentially bypasses all the previously discussed sources of non-deterministic delay.

Limited Support for Standard NICs. Supporting scheduling offloading functionality requires the NIC to have two distinct hardware capabilities: 1) a local onboard hardware clock with high-precision synchronization (typically via IEEE 1588 Precision Time Protocol), and 2) specific logic to schedule packet transmissions according to timestamps using that clock. These capabilities enable two primary offloading mechanisms in modern networking stacks. SO\_TXTIME is a Linux socket option that allows applications to specify the exact transmission time for individual packets, enabling the NIC to hold packets in its hardware queue and transmit them precisely at the designated timestamp. TAPRIO (Time-Aware Priority) implements the IEEE 802.1Qbv Time-Aware Shaper standard, which divides time into repeating cycles with scheduled time slots (gates) for different traffic classes, ensuring deterministic transmission windows for time-sensitive traffic. However, after surveying 341 drivers from Linux kernel 6.12, we identify that only 46 drivers (13.5%) support IEEE 1588 PTP hardware clock functionality, which provides the fundamental time synchronization required for any form of time-based scheduling. More critically, only 13 drivers (3.8%) support hardware offloading for scheduled transmission through either SO\_TXTIME or TAPRIO mechanisms (see Table 2). Among these 13 drivers, the support is further fragmented: only 5 drivers support SO\_TXTIME for per-packet scheduling granularity, while 11 drivers support TAPRIO for timeslotted scheduling, with merely 3 drivers (Intel igb/igc and NXP enetc) supporting both mechanisms. This severe limitation means that NICs with the requisite hardware support for time-based scheduling remain absent in most standard commodity networking equipment, creating a significant barrier to the widespread deployment of time-sensitive networking applications.

## A.3 Driver Implementation

DMA Ring Initialization. We initialize the driver by preallocating static packet buffers (skb) using dev\_alloc\_skb for all descriptors in the transmit DMA ring. These buffers all have the same fixed size (by the slot size parameter) and are initialized with corrupted CRC values. We create the DMA mappings for these buffers using the streaming DMA API (dma\_map\_single) at startup. While streaming mappings are typically transient, we retain these mappings for the lifetime of the driver. This requires explicit synchronization before the NIC accesses the data (after CPU writes), we choose this over the dma\_alloc\_coherent API to have finer control and avoid cache overhead associated with coherent buffers. Each descriptor has flags added to track its status and ownership (belonging to which traffic class). Initially, the NIC’s consumer/- completion index is set to 0, and the driver’s producer index is set to batch size. We disable NIC interrupts and the NAPI subsystem for TX, which is standard practice for polling-mode drivers (PMDs) to minimize PCIe transaction overhead and processing latency. Finally, a dedicated polling thread is created for transmit operations using kthread\_create\_on\_cpu, ensuring it runs on a specific CPU core for minimum preemption.

Identify Transmitted Packets. Two approaches are generally available to determine when the NIC has finished transmitting packets. 1) The driver periodically reads a NIC register (via MMIO), which indicates how many descriptors the NIC has processed (e.g., a completion or consumer index). The driver compares this NIC index with its own record of submitted packets (its producer index) to identify completed transmissions. This method is simple and compatible with most standard NICs. 2) Some NICs update status directly within the descriptor memory itself, e.g., Intel i210/i225 using Descriptor Done (DD) bits, or others using Completion Queue Entries (CQEs) [4,27]. The driver can poll this memory location, which involves less overhead compared to MMIO register reads, to check for completion flags. This can be more efficient, but requires specific NIC hardware support. In our implementation, we select the first approach (i.e., Index Comparison) for broader compatibility. Once the PMD identifies that a packet has been transmitted, we intentionally modify its CRC field in the buffer, setting it to 0x00 as corrupted, assuming a low probability of collision with any valid CRC needed. We use solution 1) in our prototype.

Table 2: 13 out of 341 Ethernet drivers in Linux 6.14 has hardware support for scheduled transmission offloading.
<table><tr><td>Driver</td><td>igb/igc</td><td>enetc</td><td>mlx4/5</td><td>bnxt</td><td>atlantic</td><td>cpsw</td><td>stmmac</td><td>rtsn</td><td>xilinx</td><td>engleder</td><td>lan966x</td></tr><tr><td>Vendor</td><td>Intel</td><td>NXP</td><td>Nvidia</td><td>Broadcom</td><td>Aquantia</td><td>TI</td><td>STMicro</td><td>Renesas</td><td>Nvidia</td><td>Engleder</td><td>Microchip</td></tr><tr><td>SO_TXTIME</td><td>√</td><td>√</td><td>√</td><td>√</td><td>√</td><td>-</td><td></td><td></td><td></td><td></td><td></td></tr><tr><td>TAPRIO</td><td>√</td><td>√</td><td></td><td></td><td></td><td>√</td><td>√</td><td>V</td><td>√</td><td>√</td><td>√</td></tr></table>

Polling Period. Our polling thread reclaims transmitted buffer descriptors in batches, controlled by the batch size parameter. The polling frequency (period) is critical for achieving stable line-rate performance without overwhelming the CPU. It must be fast enough to free up descriptors before the transmit ring fills. The polling period is determined by the packet transmission time (depending on PMD’s slot size) and the number of packets processed per poll (batch size). Specifically, the polling period must satisfy the following relationship to keep pace with the line rate: polling period line-rate / (slot size batch size) - polling overhead. Here, polling overhead represents the worst-case time the driver takes to process one batch of completed packets. Table 3 validates parameter combinations (slot size and batch size) by measurements that satisfy this condition in the above equation and enable line-rate throughput. In practice, the polling thread uses usleep\_range(lb, ub) to control polling period, yielding the CPU. We set the sleep range based on the calculated maximum polling period and use a pessimistic overhead value of 100 µs in our implementation.

Packet Insertion. For packet insertion, the driver first obtains the target TX ring descriptor index from the scheduler. The scheduler implements different insertion strategies based on traffic type:

Real-time Traffic: For packets with SO\_TXTIME timestamps, the scheduler calculates the target slot according to the scheduled transmission time. If the target slot is available and the packet arrived on time, it is placed in the target slot. Otherwise, the driver implementation supports two modes: (i) Strict Mode drops the packet to maintain hard realtime guarantees, and (ii) Relaxed Mode (used only when isolation is not aligned with schedule) finds the earliest available slot within the traffic class’s allocated slots, trading timing precision for higher delivery rates. The slot index is calculated based on the expected scheduled time as $( ( t _ { s c h } - \mathrm { o f f s e t } ) \ ,$ / cycle-period) % N, where N is the size of DMA ring.

Table 3: Relative Throughput (%) under varying batch size and polling period (µs) settings. Packet size is 300 bytes.
<table><tr><td rowspan="2">Batch size</td><td colspan="4">Polling-period [μs]</td></tr><tr><td>0</td><td>10</td><td>100</td><td>1000</td></tr><tr><td>1</td><td>99.99%</td><td>16.77%</td><td>2.18%</td><td>0.00%</td></tr><tr><td>8</td><td>100.00%</td><td>100.00%</td><td>18.31%</td><td>1.89%</td></tr><tr><td>64</td><td>100.00%</td><td>100.00%</td><td>100.00%</td><td>15.30%</td></tr><tr><td>512</td><td>100.00%</td><td>100.00%</td><td>100.00%</td><td>100.00%</td></tr></table>

Best-effort Traffic: Packets without timing constraints use any available slot not reserved for real-time traffic classes, ensuring they only utilize unreserved bandwidth.

After obtaining a valid slot index, the driver copies (memcpy) the packet data into a pre-allocated buffer on the transmit ring. A dma\_sync\_single\_for\_device call ensures the NIC observes the data by flushing cache, and the descriptor is marked as ready by setting its state flag. For PTP packets, the driver passes the scheduled timestamp to the kernel using skb\_tstamp\_tx for hardware timestamping. Since packet insertion operates in parallel with the polling mechanism, a spinlock protects the shared ring buffer from concurrent access. It is worth noting that we implement a ‘Lazy Doorbell’ mechanism. The expensive MMIO doorbell write to the NIC’s producer index is batched and moved from ‘xmit’ to CP-PMD at the end of every poll cycle.

Dual Clock Mode. In dual-clock mode, Continuous-Pacing PMD creates another separate polling-based thread for the RX path to avoid the interrupt overhead. Compared with the TX polling mechanism, there is a timestamping problem on the RX side, where the NIC drops corrupted packets directly in hardware (as discussed in Section 2). This means the software driver, operating in the polling RX thread, only sees the genuine packets arriving in memory (i.e., the DMA ring). Because the dropped packets are invisible to the driver, it loses the original sequence of arrivals. While a hardware counter (e.g., bcmgenet’s DMA\_P\_INDEX\_DISCARD\_CNT) might report the number of dropped packets, the driver doesn’t know when they were dropped relative to the packets it received. This prevents accurate timestamping of the receiving packet as it initially hits the NIC. There are two potential solutions: 1) Disable the NIC’s hardware CRC check, forcing it to pass all packets (corrupted and genuine) to the driver, thus preserving the sequence for timestamping; 2) Use a smaller batch size when polling and timestamping, which could offer relatively improved accuracy. We pick the first one for dual-clock mode.

![](images/94abc241968e95f58128b14112389f0d7e3ba86bda8cdf1c7229a30694fd3345.jpg)  
Figure 22: Convergence time of PTP synchronization of KeepON under Single-Clock vs. Dual-Clock mode.

We identify two threats to the validity of the implementation of dual clock mode. 1) Even though the dual clock mode can achieve accurate time synchronization after it converges, the convergence time is unpredictable and can be up to sev eral minutes. For example, Figure 22 shows a case where the single clock mode is synchronized within 5 seconds, but the dual clock mode takes more than 80 seconds. We believe this is due to the algorithm of the dual clock combination used to merge the TX and RX clocks. 2) We noticed that if we delay adding necessary padding data (discussed in Section 3.3) in reclaiming steps during PMD polling, it becomes harder to hit the line-rate target in dual-clock mode. This might be caused by cache pollution, where the two separate threads access the memory in an interleaved manner, leading to cache misses. Thus, for dual-clock mode, we add the padding on demand when it just reaches the driver.

## A.4 Supplementary Results

Dual Clock. Figure 23 shows the deterministic performance comparison of single clock (KeepON) and dual clock (KeepON ❐) modes by varying packet size<sup>2</sup>. The results show that the KeepON ❐ further improves determinism, achieving consistently low PDV (packet delay variation) and interarrival jitter, averaging 141 ns and 150 ns, respectively, compared to 381 ns and 416 ns in the single-clock mode. These results clearly demonstrate that clock synchronization between KeepON-enabled devices in dual-clock mode substantially enhances deterministic network performance.

![](images/856e0350707cab84ccf97769a9174131d7b472617dba6a6d85413e950bcbce08.jpg)

![](images/20135a4b2c316e8593f7c28edbaca8efaf00bbd61fbf9ea6420bb24ec1fb94a9.jpg)  
Figure 23: Deterministic performance comparisons of KeepON under single clock (KeepON) and dual clock (KeepON ❐) modes, measured by software timestamping.

Thermal Efficiency. We also compared the thermal impact of KeepON and the original GENET driver. Figure 24 shows CPU temperatures over time for GENET, a high-stress PMD KeepON configuration, and an optimized KeepON setup. The unoptimized KeepON (slot size = 300 byte, batch size = 1) stabilized CPU temperatures at 54-56°C, significantly higher than GENET’s 43-45°C, illustrating the thermal cost of aggressive polling for determinism. However, optimizing PMD settings (slot size = 1500, batch size = 32) in KeepON (Optimized) improved thermal efficiency, maintaining a lower 47- $4 9 ^ { \circ } \mathbf { C } .$ These results show that carefully tuned PMD parameters allow KeepON’s energy efficiency to approach GENET’s while preserving deterministic communication.

![](images/42c7574fc78db654412912db9fa753940f80a8218d88b3f907429d5dfe4fa603.jpg)  
Figure 24: CPU thermal status comparisons.

Energy Efficiency. We evaluate the energy efficiency of KeepON by monitoring its power consumption under different experimental settings. As shown in Figure 25, the original GENET driver exhibits a lower idle power consumption of approximately 1.9 W, which then scales with the traffic load, reaching up to 4.6 W at 1 Gbps. In contrast, KeepON’s power profile is highly dependent on the polling parameter settings.

Under non-optimized settings (Figure 25(a)(c)), such as a small batch size of 20 or a small packet size of 500 bytes, KeepON exhibits a significantly higher idle power consumption of approximately 3.4 W. However, the power consumption remains relatively stable as the bandwidth increases. By optimizing the polling parameters (Figure 25(b)(d)), such as increasing the batch size to 40 or the packet size to 1500 bytes, KeepON’s idle power is reduced to 2.7 W, and KeepON becomes more energy-efficient than GENET at target band widths exceeding approximately 300 Mbps. This demonstrates that while KeepON’s polling-based mechanism inherently consumes more power in an idle state, it becomes more efficient under high network loads by avoiding the significant overhead of frequent interrupts. Furthermore, this advantage is maximized through careful tuning of its PMD parameters.

![](images/d66a8eaa9d94c670198fcc2e7ce235363dda0d1661ee58b8b7aab21040f52c91.jpg)  
Figure 25: Power consumption comparisons of KeepON and GENET under different settings.

Case Study Analysis. To investigate the cause of out-ofbound delay and jitter in GENET, Figure 26 plots the scheduleto-delivery delay of the first 500 packets. The results reveal a domino effect in GENET’s jitter propagation, where a single misplaced packet cascades to subsequent scheduling. For example, when F2 misses its scheduled slot and occupies F3’s slot, F3 displaces F4, forcing F4 to wait until the next hyperperiod, resulting in a 1-ms delay spike. This disruption persists across hyperperiods: F2 continues to use F3’s slot because F4 from the previous hyperperiod occupies F2’s original slot, creating a permanent +2 µs delay for F2. This behavior occurs because TSN’s queuing-based scheduling relies on temporal isolation from previous hops; when multiple flows share the same queue, timing violations at the end system propagate downstream, making the network vulnerable to such disruptions.

![](images/498f297a337b587e5eca5484320c6f4447857aa7ca2640d632a7f78be31a12dd.jpg)  
Figure 26: Time series analysis showing cascading jitter propagation in GENET vs. deterministic timing in KeepON.

Table 4: Critical flows in the experimental testbed. Asterisks (\*) indicate legacy devices connected through RPi gateway rather than direct TSN-capable end-stations.
<table><tr><td>FlowId</td><td>Flow Path</td><td>Payload Description</td></tr><tr><td>1</td><td>Power Load → RT simulator</td><td>Load Telemetry (V/I/P, status)</td></tr><tr><td>2</td><td>Power Supply* → RT simulator</td><td>Supply Telemetry (V/I, status)</td></tr><tr><td>3</td><td>Power Amplifier* → RT simulator</td><td>Amplifier Telemetry (gain, temp)</td></tr><tr><td>4</td><td>PV simulator* → RT simulator</td><td>PV simulator telemetry (V/I curve)</td></tr><tr><td>5</td><td>RT simulator → Power Load</td><td>Setpoints (current/voltage, enable)</td></tr><tr><td>6</td><td>RT simulator → Power Amplifier*</td><td>Commands (amplitude/gain, enable)</td></tr><tr><td>7</td><td>Pressure Sensor* → RT simulator</td><td>Pressure readings</td></tr><tr><td>8</td><td>Thermocouple* → RT simulator</td><td>Temperature readings</td></tr><tr><td>9</td><td>RT simulator → Heatpad*</td><td>Setpoints (power/temperature)</td></tr><tr><td>10</td><td>RT simulator → Compressor*</td><td>Commands (speed/duration)</td></tr><tr><td>11</td><td>Structural Sensor → GPU workstation</td><td>Dense spatial vibration data</td></tr><tr><td>12</td><td>GPU workstation → Structural Sensor</td><td>State estimates</td></tr></table>

## A.5 CPT Flow Specifications

Table 4 details the 12 critical flows evaluated in our TSN testbed experiments. Flows marked with asterisks (\*) represent legacy devices that lack native TSN support and require gateway integration through Raspberry Pi 4B devices running either KeepON or GENET drivers. These gateway-mediated flows (F2-F4, F7-F8) are particularly important for evaluating KeepON’s performance, as they demonstrate the challenge of integrating non-TSN devices into a deterministic network. The remaining flows originate from TSN-capable end-stations with hardware scheduling offloading, providing a baseline for comparison.

Our end-to-end measurements are limited to flows F1-F4 and F7-F8 F12 that terminate at the RT simulator, as it is equipped with IEEE 1588 hardware timestamping capability for accurate MAC-layer delay measurement. Flows F5-F6 and F9-F10, which terminate at Raspberry Pi gateways, cannot be accurately measured due to the lack of hardware timestamping support on the BCM2711 NIC, which would introduce significant measurement uncertainty.

## A.6 System-Level Optimization

We use the line rate of 1 Gbps for all experiments, which is the maximum for RPi’s default NIC. We use the default energy governor, such as CPU frequency scaling and idle state power adaptation. We set the energy mode as on-demand for Figure 25 to observe true power consumption. We set the Linux socket buffer to a large value of 250MB to avoid potential packet loss. To reduce the impact of the system scheduler and accurately show how PMD parameters affect system performance, we isolate one or two cores to run the polling thread of KeepON for single-clock and dual-clock mode, respectively, affixing the PMD thread to each core. We disable the CPU periodic timer interrupt and IRQ for isolated cores. The single clock mode for KeepON is applied unless otherwise specified. We use default driver settings for GENET and IGB, and same system settings for all unless specified otherwise, consistently in our evaluations. By default setting, in the baseline GENET driver, TX interrupts are coalesced with a default timeout of 5 ms. The IGB driver uses adaptive interrupt moderation which dynamically adjusts the interrupt rate based on traffic patterns.

## A.7 Traffic Isolation: Model and Constraints

Traffic scheduling model. 1) DMA Ring Buffer: A ring buffer B is equally divided into N descriptor slots $s \in \{ 0 , 1 , \ldots , N -$ 1 . The transmission time of each slot is constant as δ (depend ing on the slot size), and slot s is available for a transmission to start as t, when $s \equiv \lfloor t / \delta \rfloor$ mod N. We assume each slot only handles one packet transmission.

2) Critical Apps: A critical application set $\boldsymbol { \mathcal { A } } \ : =$ $\left\{ A _ { 1 } , A _ { 2 } , \ldots , A _ { K } \right\}$ share the single buffer with best-effort applications. Each critical application $A _ { i }$ runs a set of real-time flows. Each flow $j \in A _ { i }$ is characterized by its packet release period $p _ { i , j }$ and maximum allowed jitter $j _ { i , j }$ relative to the release period. Assume $p _ { i , j }$ is multiples of $\mathfrak { d } .$ The hyperperiod H is the least common multiple of all the flow periods in all the critical applications, i.e., $H = L C M ( \{ p _ { i , j } | A _ { i } \in \mathcal { A } , j \in A _ { i } \} )$

3) Partitions: A partition set $\mathcal { F } = \{ f _ { 1 } , f _ { 2 } , \ldots , f _ { K } \}$ consists of disjoint partitions each of which corresponds to a subset of slots in the ring buffer, $i . e . , f _ { i } \subseteq B _ { }$ , and is allocated to $A _ { i }$

Per-application schedule definition. A schedule $S _ { i }$ is defined for each application $A _ { i }$ specifying the transmission time for all its flows in the hyperperiod using the slots in partition $f _ { i } .$ . Each flow j releases $M _ { j } = H / p _ { i , j }$ instances in the hyperperiod, and the transmission time for any instance, denoted as $t _ { i , j , l }$ , is determined by schedule S . Correspondingly, the slot used for transmitting the instance is $s _ { i , j , l } = \lfloor t _ { i , j , l } / \delta \rfloor$ mod $N .$

Valid schedule. A schedule $\mathcal { S } _ { i }$ generated for application $A _ { i }$ using the allocated partition $f _ { i }$ is valid if $S _ { i }$ satisfies the following constraints for all flows $j \in A _ { i }$

1) The slot used for transmitting each instance of application

![](images/a78479bd1efbc329c2eded4ffda99566572f9138b8a74e87444e8b981078d28e.jpg)

![](images/96184d8f1fd341a9b24979a144370fb861f5bea4f8c656b390b7d4142e5aac2b.jpg)  
Figure 27: Schedulability analysis across utilization levels. (a) Percentage of flowsets with feasible isolation and schedules. (b) Average Z3 solving time showing exponential growth with utilization.

$A _ { i } { ' } \mathrm { s }$ flows must be within the partition allocated to $A _ { i } , i . e .$

$$
\forall i , j , l , s _ { i , j , l } = \lfloor t _ { i , j , l } / \delta \rfloor \mathrm { ~ m o d ~ } N \in f _ { i } .\tag{1}
$$

2) The time difference between any two packet transmissions $( | t _ { i , j , a } - t _ { i , j , b } | )$ must not deviate from the difference in their specified release times $( | ( a - b ) | \cdot p _ { i , j } )$ by more than the jitter $j _ { i , j } , i . e .$ ，

$$
\forall i , j , a \neq b , \left| \left| \left( t _ { i , j , a } - t _ { i , j , b } \right) \right| - \left| \left( a - b \right) \right| \cdot p _ { i , j } \right| \leq j _ { i , j } .\tag{2}
$$

3) Any two packets within the same application cannot transmit at the same time, $i . e . , \forall i , j \neq j ^ { \prime } , l \neq l ^ { \prime } , t _ { i , j , l } \neq t _ { i , j ^ { \prime } l ^ { \prime } }$

The partitioning problem is to find a feasible partition set $\mathcal { F }$ such that at least one valid schedule $\mathcal { S } _ { i }$ exists for each $A _ { i }$ using partition $f _ { i } .$

## A.8 Isolation Configuration

To evaluate the feasibility and tractability of our traffic isolation scheduling model, we conducted extensive simulation experiments using the Z3 SMT solver to analyze schedulability under varying real-time traffic loads.

Experimental Setup. We generate synthetic flowsets with system utilization ranging from 5% to 50%. The utilization is calculated as the ratio of total packet instances per ring cycle to the number of slots. Given each utilization value, we created 64 different flow configurations using the parameters summarized in Table 5.

Table 5: Flowset parameters for schedulability analysis
<table><tr><td>Parameter</td><td>Configuration</td></tr><tr><td>System utilization</td><td>{5%, 10%, 15%, ..., 50%}</td></tr><tr><td>Number of flows</td><td>{2, 4, 8, 12, 16}</td></tr><tr><td>Flow periods</td><td>{80, 160, 240, ..., 1600 µs}</td></tr><tr><td>Max jitter</td><td>5 – 20% of flow period</td></tr><tr><td>Slot size</td><td>10μs</td></tr><tr><td>Ring size</td><td>32 slots</td></tr><tr><td>Traffic classes</td><td>≤ 8 classes</td></tr><tr><td>Datasets per experiment</td><td>64</td></tr></table>

Z3 Scheduling Analysis. For each flowset, we employed Z3 to determine whether a feasible partition $\mathcal { F }$ and schedule $S _ { i }$ exist that satisfy all constraints (in Section 5.1). The solver searches for slot allocations to traffic classes and transmission times within the hyperperiod, with a 150-second timeout for complex instances. If the solver cannot find a feasible solution within the given time period limit, the flowset is considered infeasible. All flow periods are chosen as harmonic to ensure bounded hyperperiods.

Results. Figure 27 presents the schedulability results across 896 flowsets:

1) Schedulability: As shown in figure $2 7 ( \mathrm { a } )$ , the schedulability reaches almost 100% at low utilization (5-20%) and decreases sharply when the utilization is larger than 25%. This demonstrates that our isolation model effectively handles typical industrial real-time workloads while revealing the fundamental limits of static partitioning.

2) Runtime: As shown in figure 27(b), Z3 solving time increases exponentially (less than 0.5 seconds at 5% utilization and over 100 seconds at 40-50% utilization), reflecting the growing constraint complexity as the solution space becomes more constrained.

## A.9 PTP Performance Analysis

To further understand the synchronization performance, we analyze the maximum time offset between the master and slave clocks caused by inaccurate timestamping at a single hop. We consider two sources of timestamping uncertainty: 1) Random timestamping delay, $\mathrm { i . e . , } j _ { M } ^ { i n } , j _ { M } ^ { o u t } , j _ { S } ^ { i n }$ , and ${ j _ { S } ^ { o u t } } ;$ 2) Clock granularity, denoted as $g _ { M } .$ , and $g _ { S }$ , representing the resolution of the master and slave clocks, respectively. Below, we analyze the maximum offset inaccuracy $( \delta _ { T S } )$ and maximum drift accumulation $( \delta _ { D r i f t } )$ caused by potentially inaccurate timestamping.

Offset Inaccuracy: The PTP slave corrects its clock based on the offset between the master and slave clocks. The offset is calculated as $O = [ ( t _ { 2 } - t _ { 1 } ) - ( t _ { 4 } - t _ { 3 } ) ] / 2$ , as shown in Fig. 11 (➀). Ideally, the corrected time matches the master’s time without any offset. In practice, inaccurate timestamping causes each timestamp to deviate from the true event time $t _ { i , e s t } = t _ { i , t r u e } + \pmb { \varepsilon } _ { i }$ . The error in this offset calculation is $( ( \pmb { \mathfrak { E } } _ { 2 } - \pmb { \mathfrak { E } } _ { 1 } ) - ( \pmb { \mathfrak { E } } _ { 4 } - \pmb { \mathfrak { E } } _ { 3 } ) ) / 2$

The error range for each timestamp is based on its granularity and jitter. That is:

$$
\begin{array} { l l } { { { \pmb { \varepsilon } } _ { 1 } \in \left[ - \displaystyle \frac 1 2 g _ { M } , \displaystyle \frac 1 2 g _ { M } + j _ { M } ^ { o u t } \right] \qquad } } & { { { \pmb { \varepsilon } } _ { 2 } \in \left[ - \displaystyle \frac 1 2 g _ { S } , \displaystyle \frac 1 2 g _ { S } + j _ { S } ^ { i n } \right] } } \\ { { { \pmb { \varepsilon } } _ { 3 } \in \left[ - \displaystyle \frac 1 2 g _ { S } , \displaystyle \frac 1 2 g _ { S } + j _ { S } ^ { o u t } \right] \qquad } } & { { { \pmb { \varepsilon } } _ { 4 } \in \left[ - \displaystyle \frac 1 2 g _ { M } , \displaystyle \frac 1 2 g _ { M } + j _ { M } ^ { i n } \right] } } \end{array}\tag{3}
$$

The maximum absolute value of the offset calculation error, which represents the uncertainty in the offset correction

![](images/b0206061c347e9d99b452d74390949e700d45638451b96fe3c09caa510a9dd14.jpg)  
(a) Granularity [ms] vs. offset

![](images/d87bea8c59fb5ff71815749444145f3d21efa39fdd9b5de23f3e9069eb3082ce.jpg)  
(b) Jitter [µs] vs. offset

![](images/d8502e119091c462e59a92f05148415f413fa7b9a7905446b28a0b79be3bb63b.jpg)  
(c) Granularity [ms] vs. drift

![](images/5dcf09f6fafc00576d75df8bf0d46b82c1d8739956585f37e70841c04977bd3d.jpg)  
(d) Jitter [µs] vs. drift  
Figure 28: Impact of timestamp error parameters on PTP synchronization accuracy in simulation.

applied by the slave, can then be bounded by:

$$
\delta _ { T S } = \frac { 1 } { 2 } \left( g _ { M } + g _ { S } + \operatorname* { m a x } \left( j _ { M } ^ { \mathrm { i n } } + j _ { M } ^ { \mathrm { o u t } } , j _ { S } ^ { \mathrm { i n } } + j _ { S } ^ { \mathrm { o u t } } \right) \right)\tag{4}
$$

Drift Accumulation: Even with frequency correction $( \textcircled { 2 } ) , \textmd a$ residual frequency error persists due to timestamp errors in frequency ratio estimation. The frequency ratio is estimated as $( t _ { 1 } ^ { n e x t } - t _ { 1 } ) / ( t _ { 2 } ^ { n e x t } - t _ { 2 } )$ , and the measured ratio casued by timestamp errors is:

$$
r _ { m e a s } = \frac { \Delta t _ { M } + \pmb { \varepsilon _ { M } } } { \Delta t _ { S } + \pmb { \varepsilon _ { S } } }\tag{5}
$$

where $\mathfrak { E } _ { M } \in [ - ( g _ { M } + j _ { M } ^ { o u t } ) , g _ { M } + j _ { M } ^ { o u t } ]$ and $\mathfrak { E } _ { S } \in [ - ( g _ { S } +$ $j _ { S } ^ { i n } ) , g _ { S } + j _ { S } ^ { i n } ]$ represent the timestamp error differences between consecutive sync messages.

After frequency correction using $r _ { m e a s } ,$ the residual frequency difference is $\Delta \rho = \rho _ { S } ( r - r _ { m e a s } )$ , where $r = \rho _ { M } / \rho _ { S }$ is the true ratio. The worst-case drift occurs when $r _ { m e a s }$ deviates maximally from $r .$ For synchronized clocks where $\Delta t _ { M } \approx \Delta t _ { S } \approx I ,$ the maximum drift over interval I is:

$$
\begin{array} { r l } & { \delta _ { D r i f t } = I \times \operatorname* { m a x } ( | \Delta \rho _ { m a x } | , | \Delta \rho _ { m i n } | ) } \\ & { = I \times \rho _ { M } \times \operatorname* { m a x } \left[ \cfrac { g _ { S } + j _ { S } ^ { i n } } { I - g _ { S } - j _ { S } ^ { i n } } , \cfrac { g _ { M } + j _ { M } ^ { o u t } } { I + g _ { S } + j _ { S } ^ { i n } } \right] } \end{array}\tag{6}
$$

The first term represents drift from overestimating the frequency ratio when master timestamps have positive errors and slave timestamps have negative errors, while the second term represents underestimation.

Simulation Results. To validate our theoretical analysis, we implement a PTP synchronization simulator with the following settings: a synchronization interval of 100 ms, a symmetric network delay of $1 0 \mu \mathrm { s } ,$ , and a 1 ppm frequency offset between the master and slave clocks in initialization. We use a moving average window size of 10 to smooth the frequency in the simulation. Figure 28 shows the impact of timestamping jitter and clock granularity (decided by slot-size) on synchronization performance. As shown in Figure 28(a,c), clock granularity increases from 0.8 to $1 2 \mu \mathrm { s } ,$ both offset and drift errors grow linearly, with median offset errors increasing from 0.5 to 2.7 µs as 5.4 increase. As shown in Figure 28(b,d), jitter has a more pronounced effect as its offset error increases from 0.03 to 1.5 µs by 50 , demonstrating that jitter has more impact on synchronization accuracy.

![](images/26561fee75a8b543b2ee94735a57b32fa8c6a984215749e78d90a08f9cafa249.jpg)  
(a) Offset Error

![](images/66677301e5325db35d5f03b47a2330d87c99ea916b40785889ca6a64451007ff.jpg)

![](images/9c9375bb8aeaf6f5b15bedd026bd24881b9decacc6cccbe3b135c23061318c24.jpg)  
(c) Drift Error

(b) Est. drift ratio  
![](images/4ddc9cf2d95fc92336f2593f6ab124d3012b0586ce6d532cb88d54093a22deab.jpg)  
(d) Est. drift error  
Figure 29: Comparison of PTP synchronization in simulation with and without frequency filtering.

It is worth noting that our analysis result bounds the maximum drift within a single synchronization interval but does not account for this multi-interval accumulation effect. Figure 29(b,c,d) grey line simulates a common limitation in PTP’s drift correction that the estimated frequency ratio oscillates randomly due to random timestamping delay, which eventually causes drift errors to grow unbounded. To address this accumulation, many real PTP implementations apply different servo algorithms to filter the frequency ratio estimate. In our simulation, we implemented a simple 10-sample moving average filter to smooth the frequency. With filtering (black line in Figure ${ 2 9 ( \mathbf { b } , \mathbf { c } , \mathbf { d } ) } )$ , the frequency ratio converges smoothly to the true value, reducing average drift errors by 12.2 and keeping them near the single-interval bound. This demonstrates that while the theoretical analysis accurately predicts per-interval errors, practical implementations require frequency filtering to prevent the random walk accumulation that occurs over multiple synchronization cycles.

## A.10 Parameter Selection

The selection of CP-PMD parameters (i.e., slot size and batch size) has great impact on both real-time performance (feasibility, jitter, latency, clock accuracy) and system performance (CPU usage, bandwidth, energy efficiency). This section provides a practical guideline to assist users in selecting appropriate parameters, with the objective of satisfying real-time constraints while minimizing system overhead. Our discussion uses the integration with a TSN network as an example.

Trade-off Analysis. Table 6 summarizes how the two primary CP-PMD parameters (i.e., slot-size and batch-size) affect key system metrics, which are elaborated below.

• Time Granularity (§3.2): The time granularity equals the slot transmission time δ = slot-size/line-rate, so a larger slotsize directly coarsens the time granularity. Batch-size does not affect δ.

• Advance Time (§3.3): A data packet must arrive at the driver before the start of the immediate insertion window, requiring a minimum lead time of $L _ { \mathrm { m i n } } = \mathrm { b a t c h } { \mathrm { - s i z e } } \times \delta .$ Since δ is proportional to slot-size, both parameters linearly increase the advance time and thus the data age at transmission.

• Synchronization Accuracy (§4, Eq. 4): The PTP offset bound $\delta _ { T S }$ depends on clock granularity g, which grows linearly with slot-size. For batch-size, the EPHC is updated only once per polling iteration, so the effective granularity becomes $g _ { \mathrm { e f f } } = \mathrm { b a t c h } { \cdot } \mathrm { s i z e } \times \delta ;$ however, the degradation is masked by other system jitter until $g _ { \mathrm { e f f } }$ exceeds a threshold, producing the abrupt transition observed in Figure 8(b).

• Bandwidth Efficiency (§6.4): Fixed-size slots require padding when the payload P is smaller than the slot-size, yielding a payload efficiency of $P / { \mathrm { s l o t - s i z e } } .$ . Larger slot-sizes therefore waste more bandwidth on padding. Batch-size does not affect the data-to-padding ratio on the wire.

• CPU Efficiency (§6.5): The polling budget batch-size δ determines the time available between consecutive PMD iterations (§A.3). When budget is smaller than the per-batch processing overhead, the polling thread saturates the CPU core; once budget exceeds this overhead, idle time appears and utilization drops sharply, exhibiting threshold behavior for both parameters (Figure 19).

• Power Efficiency (§6.6): Since KeepON’s power consumption is primarily determined by CPU utilization of the polling thread, power efficiency follows the same relationship as CPU utilization for both parameters. Experiments in Figure 25 confirms this relationship.

Parameter Selection. Slot size and batch size jointly determine KeepON’s timing accuracy and system overhead (Table 6). We recommend selecting them sequentially: first the slot size (as it affects the isolation model), and then the batch size.

Slot-size should be as small as possible to preserve finer time granularity, synchronization accuracy and bandwidth, but large enough to avoid fragmenting packets. A good starting point is to pick candidates that are multiples of the GCD of all real-time flow periods, which minimizes the hyperperiod and improves scheduling feasibility (§A.8). Among these candidates, choose the smallest one that is at least as large as the maximum packet size, so no fragmentation is needed. Then verify that the resulting synchronization error (Eq. 4) stays within the network’s tolerance. If the isolation feasibility test (§A.8) fails at this slot-size, reduce it further (accepting that some packets will need fragmentation) and re-check the sync error bound.

Table 6: Impact of slot-size and batch-size on system metrics. / : metric increases/decreases with larger parameter value; : no direct effect; (thres): exhibits threshold behavior.
<table><tr><td>Metric</td><td>Slot-size</td><td>Batch-size</td></tr><tr><td>Time Granularity</td><td>↑</td><td></td></tr><tr><td>Advance Time (Delay)</td><td>↑</td><td>↑</td></tr><tr><td>Synchronization Accuracy</td><td>↓</td><td>↓(thres)</td></tr><tr><td>Bandwidth Efficiency</td><td>↓</td><td></td></tr><tr><td>CPU Efficiency</td><td>↑(thres)</td><td>↑(thres)</td></tr><tr><td>Power Efficiency</td><td>↑</td><td>↑</td></tr></table>

Selecting batch-size is simpler since it does not affect the isolation model. We recommend choosing the largest batchsize such that: a) the synchronization error (Eq. 4) remains within budget, and b) batch-size does not exceed the application’s maximum tolerable data age. Within that range, the user can increase batch-size until the CPU utilization decreases to an acceptable value.

## A.11 Additional Discussion

Scheduling Accuracy. A counter-intuitive finding in §6 is that KeepON’s software pacing achieves tighter timing precision (3.7 ns) than the Intel i210’s hardware offload (7.7 ns). This gap stems from how the i210’s LaunchTime mechanism makes its release decision: the NIC uses a digital time comparator that matches the current system time against the programmed launch timestamp at a discrete resolution. Specifically, the i210 compares SYSTIML[29:5] (i.e., it ignores the lower 5 bits) yielding a transmission-time granularity of 0.032 µs (Sec. 7.2.7.5.3 [27]). In contrast, KeepON does not depend on a discrete timer comparison. Instead, it aligns packet transmissions to the continuous physical flow of bytes on the wire by keeping the link saturated using CP-PMD and inserting real packets by overwriting placeholders. At a 1 Gbps line rate, transmitting one byte takes 8 ns, so the pacing mechanism naturally operates at an 8 ns byte-time granularity, enabling finer timing alignment than the i210’s comparator-based LaunchTime offload.

Isolation by DMA Partition. Conventional drivers isolate traffic classes using hardware multi-queueing (e.g., mqprio), mapping traffic with different levels of real-time requirements (e.g., best-effort, AVB, critical traffic) to separate TX queues.

In contrast, CP-PMD achieves accurate scheduling by continuously polling a single DMA ring to sustain strict linerate pacing, making multi-queue isolation incompatible with KeepON’s driver model. Instead, we exploit KeepON’s temporal and spatial relationship: as discussed in § 3.2, a packet’s ring index determines when it is transmitted. Thus, partitioning the ring into disjoint index ranges provides isolation by partitioning the corresponding transmission time windows.

Portability. We implement the prototype of KeepON based on Raspberry Pi’s bcmgenet driver. The implementation added about 1100 lines of code, primarily in four areas: 1) implementing TX data path and scheduling logic ( 200 lines), 2) adding EPHC and dual-clock logic ( 500 lines), 3) CP-PMD polling and initialization ( 200 lines), and 4) modifying driver interfaces ( 200 lines). The underlying code about hardware initialization and PHY layer interactions remain largely untouched. Since most modern NIC drivers share a similar ring-descriptor architecture, the core logic of KeepON is driver-agnostic and broadly applicable to other drivers.

Applicability. KeepON is best suited for scenarios where two conditions are met. First, deploying a specialized NIC is impractical, either because the device lacks a PCIe expansion slot (e.g., Raspberry Pi), or the platform is already certified and cannot be modified, or the per-NIC cost is prohibitive at scale. Second, the device has idle CPU cores available for the PMD polling thread. This is typical of network gateways where the primary workload is communication rather than computation, such as the RPi gateways in our case study (§7) that bridge legacy serial and analog devices to the TSN backbone. For other cases, we recommend hardware offloading approaches using specialized NICs [12, 61].

## A.12 API Design

We implement the Synchronization module and the Traffic Management module with existing Linux APIs to provide easy-to-use interfaces for seamless integration.

Timestamp delivering. To keep compatibility with existing Linux APIs, we use the standard SO\_TXTIME socket option to deliver the scheduled transmission time from user-space, as shown in Listing 1. The socket option conveys the desired timestamp via control messages CMSG within the sendmsg call, and the driver can parse the timestamp from the kernel’s socket buffer (skb) structure.

Pre-Buffering. We utilize the queuing discipline (qdisc) framework in the Linux Traffic Control (TC) subsystem to implement traffic pre-buffering and prioritization [49]. First, we use the mqprio qdisc to create multiple logical traffic classes depending on the number of applications. While mqprio maps traffic classes to multiple hardware queues, in our configuration, these logical classes are mapped to partitions (§5.1) of a single hardware queue. Listing 2 shows an example: 1) For real-time traffic: (e.g., 1:3 and 1:4), we attach an Earliest Time First (etf) qdisc to each respective class. This qdisc buffers packets and dequeues them based on their SO\_TXTIME timestamp, which is set by the application to indicate the desired transmission time. The etf qdisc uses an efficient data structure, often a red-black tree, for ordering packets by their release time. The delta parameter specifies an offset before the packet’s scheduled timestamp when it should be released to the network driver. This accounts for worst-case packet transmisison latencies, e.g., caused by system jitter and batching effects. 2) For best-effort traffic: (e.g., traffic mapped to parents such as 1:1 and 1:2 in a four-class setup), a standard pfifo qdisc is attached to each of these classes. This qdisc provides basic queuing without prioritization beyond the initial class assignment, ensuring that packets in the order they are received within their class. Traffic classification is determined at the application layer: real-time packets are identified by their SO\_TXTIME timestamp set via the socket interface, while packets without a designated timestamp are treated as best-effort and routed through standard Linux traffic control (qdisc) class mapping.

```c
// Enable SO_TXTIME socket option
setsockopt(fd , SOL_SOCKET , SO_TXTIME , &sk_txtime ,
sizeof(sk_txtime));
// Set scheduled time in CMSG
cmsg = CMSG_FIRSTHDR (& msg);
cmsg -> cmsg_level = SOL_SOCKET ;
cmsg -> cmsg_type = SO_TXTIME ;
cmsg -> cmsg_len = CMSG_LEN (sizeof( __u64 ));
*(( __u64 *) CMSG_DATA(cmsg)) = txtime;
// Send message
ret = sendmsg(fd , &msg , 0);
```  
Listing 1: API: Example of userspace application to enable SO\_TXTIME socket option and send scheduled packet.

## Application 0-7 use class 0, 8 use class 1   
## 9-11 use class 2, 12 -15 use class 3   
sudo tc qdisc add dev eth0 root handle 1: mqprio   
num\_tc 4 \   
map 0 0 0 0 0 0 0 1 2 2 2 2 3 3 3 3 \   
queues 1@0 1@1 1@2 1@3 \   
hw 0   
## Set class 1-2 as FIFO qdisc   
sudo tc qdisc replace dev eth0 parent 1:1 pfifo   
sudo tc qdisc replace dev eth0 parent 1:2 pfifo   
## Set class 3-4 as ETF qdisc   
sudo tc qdisc replace dev eth0 parent 1:3 etf   
clockid CLOCK\_TAI delta 50000   
sudo tc qdisc replace dev eth0 parent 1:4 etf   
clockid CLOCK\_TAI delta 50000  
Listing 2: API: Example for pre-buffering set up by Linux Qdisc.

Synchronization. To integrate with standard Linux time synchronization mechanisms, our driver exposes its EPHC capabilities through the PTP Hardware Clock (PHC) kernel API.

This creates character devices in the /dev/ directory (e.g., /dev/ptp0, /dev/ptp1), allowing userspace tools to access and control these hardware clocks. The specific /dev/ptpX device corresponding to the network interface’s timestamps (e.g., a TX-EPHC in single-clock setup or a combined-EPHC in dual-clock setup) is used by the PTP demon for internal or external synchronization. Listing 3 shows a typical synchronization setup with default settings.

phc2sys synchronizes the system clock (e.g., CLOCK\_REALTIME) to the internal PTP hardware clock (/dev/ptpX).

ptp4l implements the IEEE 1588 PTP protocol to synchronize the hardware clock (/dev/ptpX) with an external PTP clock over the network.

```shell
# Master
sudo phc2sys -s /dev/ptp0 -O 0 -m
sudo ptp4l -i eth0 -m -P
# Slave
sudo phc2sys -s /dev/ptp0 -O 0 -m
sudo ptp4l -i eth0 -m -P -s -p / dev / ptp1
```  
Listing 3: API: Example of synchronization setup.

Driver Parameters. KeepON driver’s PMD behaviors can be configured through module parameters during initialization. Key parameters include:

slot\_masks: Specifies slot allocation for each traffic class using bitmasks. Each bit represents a slot in the fixed-size (by default 32) ring buffer. For example, Listing 4 allocates slot 0 to class 0 and slots 1,17 to class 1, with the pattern repeating every 3.2ms cycle (32 slots 100µs).

pkt\_size: Sets the slot size in bytes (up to 1518). This determines the line-rate packet transmission time.

batch\_size: Controls how many descriptors the polling thread processes per iteration (1-512), affecting CPU efficiency and synchronization performance.

# Load driver with two real -time classes   
sudo insmod genet.ko slot\_masks =0x01 ,0 x20002 ,0,0,0   
pkt\_size =1230 batch\_size =8  
Listing 4: API: Example of loading KeepON driver.

## Artifact Appendix

This artifact provides a prototype implementation of KeepON on the Broadcom bcmgenet NIC driver of the Raspberry Pi 4B. The artifact includes the modified kernel driver source code with kernel 6.14.7 and user space test examples that enable deterministic packet transmission on standard NICs. The artifact is publicly available on Github: https://github. com/ChuanyuXue/KeepON-rpi

## Build

Compile as module:

```shell
make -C /lib/modules/$(uname -r)/build M=$(pwd) \
modules EXTRA_CFLAGS ="-DENABLE_DUAL_CLOCK_MODE =0
II
```

Note: /drivers/net/ethernet/broadcom/unimac.h must be copied to an upper-level path when compiling as a module.

```batch
ethtool -T eth0
Time stamping parameters for eth0:
Capabilities :
hardware -transmit
software -transmit
hardware -receive
software -receive
software -system -clock
hardware -raw -clock
PTP Hardware Clock: 0
```

After successful installation, you should see the emulated PTP hardware clock (EPHC):

## Examples

Example 1: Real-Time Traffic Only

```shell
# Allocate all slots to tc -0
sudo insmod genet.ko \
slot_masks =0 xffffffff ,0 ,0 ,0 ,0 pkt_size =1230
# Configure pre -buffering heap for tc -0
sudo tc qdisc add dev eth0 root handle 1: \
mqprio num_tc 2 \
map 1 1 1 1 1 1 1 1 0 0 0 0 0 0 0 0 \
queues 1 @0 1 @1 hw 0
sudo tc qdisc replace dev eth0 parent 1:1 \
etf clockid CLOCK_TAI delta 150000
# Synchronize system clock
sudo systemctl stop systemd -timesyncd
sudo phc2sys -s / dev / ptp0 -O 0 -m
# Send strictly periodic traffic
sudo ./ test/cyclic 100000 200000 100
```

Receiver should see strictly 100µs period:

```shell
sudo tcpdump -Q in -ttt -ni eth0 \
--time - stamp - precision = nano -j adapter_unsynced
# 00:00:00.000100000 [| ether]
```

```srt
00:00:00.000100000 [| ether]
00:00:00.000099992 [| ether]
00:00:00.000100000 [| ether]
00:00:00.000100000 [| ether]
```

## Example 2: Heterogeneous Traffic Management

<sup>Allocate</sup> <sup>for</sup> <sup>isolation</sup>tc -0: slot 0 (1 slot/cycle)   
tc -1: slot 1, 17 (2 slots/cycle)   
tc -2: remaining (best -effort)   
Repeats every 3.2ms cycle (32 slots x 100us)   
sudo insmod genet.ko \   
slot\_masks =0x01 ,0 x20002 ,0,0,0 pkt\_size =1230   
# Configure pre -buffering for tc -0, tc -1   
sudo tc qdisc add dev eth0 root handle 1: \   
mqprio num\_tc 3 \   
map 2 2 2 2 2 2 2 2 0 0 0 0 1 1 1 1 \   
queues 1@0 1@1 1@2 hw 0   
sudo tc qdisc replace dev eth0 parent 1:1 \   
etf clockid CLOCK\_TAI delta 150000   
sudo tc qdisc replace dev eth0 parent 1:2 \   
etf clockid CLOCK\_TAI delta 150000   
# Synchronize system clock   
sudo systemctl stop systemd -timesyncd   
sudo phc2sys -s /dev/ptp0 -O 0 -m

tc-2 (best-effort): no guarantee on periodicity.

sudo ./ test/cyclic 100000 200000 100 0   
00:00:00.000140000 [| ether]   
00:00:00.000099992 [| ether]   
00:00:00.000120000 [| ether]   
00:00:00.000080000 [| ether]

tc-0 (real-time): strictly 320µs period (1 slot per cycle).

sudo ./ test/cyclic 100000 200000 100 8   
# 00:00:00.000320000 [| ether]   
00:00:00.000319992 [| ether]   
00:00:00.000320000 [| ether]   
00:00:00.000320000 [| ether]

tc-1 (real-time): strictly 160µs period (2 slots per cycle).

sudo ./ test/cyclic 100000 200000 100 12   
# 00:00:00.000160000 [| ether]   
00:00:00.000160000 [| ether]   
00:00:00.000159992 [| ether]   
00:00:00.000160000 [| ether]

Example 3: TSN Testbed Integration

```shell
# Talker (KeepON) <-> Switch (TTTech) <-> Listener
(igb)
sudo insmod genet . ko pkt_size =1230
sudo tc qdisc add dev eth0 root handle 1: \
mqprio num_tc 2 \
map 1 1 1 1 1 1 1 1 0 0 0 0 0 0 0 0 \
queues 1@0 1@1 hw 0
sudo tc qdisc replace dev eth0 parent 1:1 \
etf clockid CLOCK_TAI delta 150000
# Synchronize with TSN grandmaster
sudo systemctl stop systemd - timesyncd
sudo phc2sys -s / dev / ptp0 -O 0 -m
sudo ptp4l -i eth0 -f gptp . cfg -m -P
```

# Send 1ms periodic traffic (PCP=5 , VLAN =0)   
sudo ./ test/cyclic 1000000 200000 100 8 0 5 0

Without TSN schedule, receiver observes 1 ms period with µs-level variation.

1520607476.439987235 [| ether]   
1520607476.440987549 [| ether]   
1520607476.441987511 [| ether]   
1520607476.442987472 [| ether]   
1520607476.443987426 [| ether]   
1520607476.444987380 [| ether]

After enabling the TSN schedule on the TTTech switch:

# TSN schedule: 1ms cycle , 40us gate for queue 5   
# test.cfg:   
# sgs 40000 0x20 (queue 5, for real -time)   
# sgs 40000 0x03 (queue 1 -2 , for BE and PTP)   
tsntool st wrcl sw0p2 test. cfg   
tsntool st configure 0.0 1/1000 0 sw0p2

Jitter reduces to 10 ns:

1520607628.694000238 [| ether]   
1520607628.695000240 [| ether]   
1520607628.696000241 [| ether]   
1520607628.697000243 [| ether]   
1520607628.698000236 [| ether]   
1520607628.699000238 [| ether]