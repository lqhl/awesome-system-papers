USENIX

THE ADVANCED COMPUTING SYSTEMS ASSOCIATION

# FRCC: Towards Provably Fair and Robust Congestion Control

Anup Agarwal, Carnegie Mellon University; Venkat Arun, University of Texas at Austin; Srinivasan Seshan, Carnegie Mellon University https://www.usenix.org/conference/nsdi26/presentation/agarwal-anup

# This paper is included in the Proceedings of the 23rd USENIX Symposium on Networked Systems Design and Implementation.

May 4–6, 2026 • Renton, WA, USA

ISBN 978-1-939133-54-0

Open access to the Proceedings of the 23rd USENIX Symposium on Networked Systems Design and Implementation is sponsored by

# FRCC: Towards Provably Fair and Robust Congestion Control

Anup Agarwal, Venkat Arun<sup>†</sup>, Srinivasan Seshan Carnegie Mellon University, <sup>†</sup>University of Texas at Austin

## Abstract

Congestion control algorithms (CCAs) play a critical role in network bandwidth allocation. Recent work [3] showed that a large class of CCAs, including BBR, Copa, and Reno, starve flows in the presence of network jitter. Starvation occurs because CCAs coordinate fairness by encoding fair rates into congestion signals. For example, Reno’s throughput scales as 1/ loss rate. Even a small amount of noise in these signals leads to large errors in inferring fair rates.

We present FRCC (Fair and Robust Congestion Controller), the first CCA that provably bounds unfairness (avoids starvation) even under network jitter. Our key insight is to encode only the flow count (or equivalently, the fair link fraction) into the congestion signals, and independently estimate the link capacity to calculate the fair rate. In this way, we bound jitter’s impact on fairness. We implement FRCC in the Linux kernel and evaluate it in a variety of network conditions, including synthetic jitter, heterogeneous RTTs, and multi-bottleneck settings. FRCC closely matches the bounds predicted by our theoretical analysis, and consistently achieves fairness, even when state-of-the-art CCAs exhibit starvation.

## 1 Introduction

End-to-end congestion control algorithms (CCAs) play a critical role in allocating network bandwidth. Finding a good CCA is a challenging and long-standing problem in networking. Fairness, in particular, has been hard to achieve. While the community desires fairness across different CCAs [5, 15, 30, 35], and explored sophisticated notions of fairness that incorporate application-level objectives [10, 26, 29, 37], existing CCAs fail to provide even the simplest property: per-flow fairness even when allflows use the same CCA. Fig. 1 and Fig. 2 show how Cubic [16], BBR [7] and Copa [5], three widely deployed CCAs, experience extreme unfairness between flows as a result of differences in ACK aggregation or round-trip propagation delays $( R T p r o p s ) ^ { 1 }$ ; phenomena that are common on the Internet. Appendix E shows unfairness in other CCAs.

The starvation theorem [3] suggests that these are not isolated failures. The theorem states that any CCA with small self-induced delay or delay variation can starve in the presence ofjitter (from sources like ACK aggregation or OS scheduling delays). To our knowledge, all existing CCAs that are buffer-bloat resistant (i.e., bound delays) cause little to no self-induced delay variations and, therefore, starve. This happens on realistic paths as shown above.

![](images/88ec8e65a4134a1ee633b90707247d1bd7b82bd6fbe9fbbf3caa2728b2119476.jpg)  
Time (s)

![](images/302f14caef445133fbde97c60e76853329bbe75039260c1caef6f9eafcb97965.jpg)  
Time (s)

Figure 1: Throughput (Tput) of three flows with round-trip propagation delay (RTprop or R) of 10, 20 and 30 ms. BBR starves the (blue) flow with R =10 ms.  
![](images/ee04504211cf7bbb99399b1f16c52287cd1c41c420b6ef6ad82600135fcc1467.jpg)

![](images/5fb83e7f9786de82cf8063c612cc22408196f3063759c0d2dd55b70fbccf1261.jpg)

Time (s)  
![](images/3ff39966e408566625ad0fca59e8c0b71ebd9d4091ab6046c0f96efa6dd1487f.jpg)  
Time (s)

Time (s)  
![](images/ca7a41d86c775ffbf7d9b2ba2bd1a16065d7eee1ba95b57e9380d8917010e275.jpg)  
Time (s)  
Figure 2: Three flows with RTprop = 32 ms. The blue flow experiences 32 ms of ACK aggregation. Copa and Cubic starve flows.

We ask if there exists an end-to-end CCA that sidesteps this result to provably bound unfairness and the maximum delay, albeit at the cost of large (enough) self-induced delay and delay variations. We design FRCC (Fair and Robust Congestion Controller), the first such CCA with formal guarantees of fairness and efficiency under the same pessimistic, worst-case model used by [3]. With this, we can be confident that our design is robust in any real networks that can be emulated by the worst-case model, which includes components like token bucket filters and ACK aggregation.

Starvation occurs because of the way existing CCAs coordinate with other competing flows. They do not know how many other flows exist and cannot directly communicate with each other. To coordinate what is the fair rate, CCAs (implicitly) agree on a contract that encodes the fair rate into observable congestion signals. For instance, Reno uses fair rate ∝ 1/ loss rate [25]. Because of such coupling, even small noise in the congestion signals translates to large errors in inferring fair rates, potentially causing flows disagree on the fair rate creating unfairness. To our knowledge, all existing CCAs that share bandwidth fairly incorporate such a map in their design, either implicitly (e.g., Reno [25], Vegas [24]), or explicitly (e.g., TFRC [12], Swift [21], Poseidon [34]).

FRCC incorporates two key ideas to enable fairness in the presence of jitter. First, rather than coordinating fair rates through congestion signals, FRCC coordinates flow count or fair linkfractions. Flows independently estimate the bottleneck link capacity to know if the fraction of link they currently consume is more or less than the target fraction encoded in the congestion signals. Flows adjust their cwnd to consume the same fraction of the link as communicated in the congestion signals. This reduces the bits of information communicated through congestion signals, thereby reducing the impact of noise.

Second, capacity estimation is notoriously hard ([11], § 5.3), often requiring large probes for high accuracy. Our key idea is that FRCC only needs the capacity estimation to be accurate enough for flows to know if their current link fraction is above or below the target fraction. We precisely compute how large and long our probes need to be to build an accurate enough capacity estimator. This creates the delay variations that we know are necessary to sidestep the pre-conditions in the starvation theorem [3].

Our proofs model the execution ofFRCC as a dynamical system, describing both its transient and steady-state performance (§ 6). We cover a range of scenarios from ideal links (without jitter), links with jitter, and even flows vastly different RTprops and multiple-bottleneck links. To exhaustively reason about network behaviors, we use a number of analysis tools, including the Z3 SMT (satisfiability modulo theory) solver [27], and numerical methods [32]. Our formal approach also uncovered previously undocumented behaviors in cwnd-based CCAs that occur due to ACK-clocking (§ 5.3.2) and are unrelated to jitter. These are interesting in their own right independent of FRCC.

We implement FRCC in the Linux kernel and empirically evaluate it. FRCC’s behavior closely matches our theoretical analysis for all the challenging scenarios listed above and consistently achieves fairness and efficiency, even when state-of-the-art CCAs exhibit starvation (e.g., Fig. 1, Fig. 2).

Note that our goal was to investigate if it is possible to design a CCA that operates at the limits of existing theoretical tradeoffs. FRCC’s current design does not consider important practical issues such as coexistence with other CCAs, shallow-buffers, etc. (§ 2). Further, we had to make several assumptions (listed in Appendix C) to make our proofs tractable. We conjecture that our results are true even without these assumptions as supported by our empirical evaluation (§ 7).

We have open sourced our code at https://github.com/ 108anup/frcc/tree/main described in Appendix A.

![](images/6c0c4fc8f57256a36c9faf795dc11d56d5a44bca8efc697f3af2ea7af6fa0a63.jpg)

![](images/97fbcf254cde5221a66b70c9886fc544d6301bd198f69dbf27b05df106dab529.jpg)  
Figure 3: [Left] To distinguish between the two scenarios, the red (lower) flow must coordinate with the green (upper) flows. [Right] Reno uses loss rate to communicate fair rates.

## 2 Related work and motivation

Starvation theorem statement [3]. On networks with jitter, no end-to-end CCA can simultaneously achieve three desirable properties: (P1) avoid starvation, i.e., ensure a finite bound on the ratio of flow throughputs (s-fairness in [3]), (P2) scale to arbitrarily large link capacities (f-efficiency in [3]), and (P3) incur only small self-induced delay variation (delay convergence in [3]).

This result applies only to end-to-end schemes, not to those relying on in-network support (e.g., XCP [20]) or active queue management (e.g. fair queuing). We focus on end-to-end CCAs because in-network mechanisms have been historically hard to deploy: explicit schemes require header changes (via IP or TCP options), which risk packet drops at legacy routers and incompatibility with encryption [14].

Goal. Our goal is to design a CCA that bounds unfairness (P1) and scales to arbitrary link capacities (P2). To do so, we give up (P3) and create “large” self-induced delay variations.

Fig. 1 and Fig. 2 illustrate the importance of (P1) and (P2). They show common Internet scenarios where starvation (P1) occurs even at modest link rates of 100 Mbps (P2). For example, two users in a household may have different RTprops when downloading from separate CDNs (e.g., YouTube and Amazon CloudFront, both using BBR), causing one flow to starve. Likewise, when one user connects via Ethernet and another via WiFi, the resulting differences in jitter lead to starvation under Cubic, Reno, or Copa.

Note, “large” in giving up (P3) is a relative term. The delay variations need to be larger than the amount of jitter in the network, but their absolute value can still be small. Hence, we can still bound the maximum delay we create and avoid buffer-bloat unlike traditional CCAs like Reno and Cubic. Existing delay bounding CCAs either do not create delay variations at all or their variations vanish with increasing link capacity. Consequently, their unfairness increases with the capacity, culminating in starvation.

Starvation freedom is a challenging theoretical problem. To date, no delay-bounding end-to-end CCA has been proven to avoid starvation, particularly when faced with arbitrary jitter patterns as modeled by the CBR-delay network model (Fig. 13 and [3]). The model is intentionally pessimistic to account for a wide range of network behaviors. Designing a CCA for it will make it robust to all modeled behaviors.

Non-goals. Beyond our primary objectives of bounded unfairness, high utilization (scaling to arbitrarily large bandwidths), and bounded maximum delay (and delay variation), our secondary goal was to design a practical CCA. We partially achieve this goal. FRCC converges exponentially fast to both efficient and fair rate allocations (its convergence time is $O ( N _ { G } \mathrm { l o g } \mathsf { B } \mathsf { D } \mathsf { P } )$ RTTs), where $N _ { G }$ is the number of flows.

We do not address other properties that may be desirable for a CCA, including, coexistence with other CCAs, operation under shallow buffers, handling losses (including detection, recovery, and reaction), or short/application-limited flows.

Our analysis assumes buffers are sufficiently large to avoid loss. Here, sufficiently large is relative to the amount ofjitter and not RTprop. Specifically, FRCC maintains a steady-state queueing delay of $O ( N _ { G } \mathcal { D } )$ (§ 6). Where, D is the amount of jitter we want FRCC to tolerate. If RTprop = 100 ms, $N _ { G } = 4$ flows, and $\mathcal { D } = 1 0$ ms, FRCC needs $4 \times 1 0 = 4 0$ ms of buffering. In contrast, CCAs like Reno/Cubic/BBR need O(RTprop) or 100 ms of buffering. We recently showed that buffering smaller than jitter is also an extremely challenging scenario involving an additional tradeoff between amount of packet loss and convergence time [1].

Similarly, our community has luxurious desires from CCAs, including coexistence with legacy TCP [5, 15, 30, 35] and sophisticated fairness notions based on latency or applicationvisible metrics [10, 26, 29, 37]. However, today’s CCAs fail to ensure even basic flow-level throughput fairness on simple dumbbell topologies where all flows are using the same CCA. We need to solve this before pursuing higher ambitions.

Contracts. The starvation result stems from the way CCAs coordinate fair rates with each other. CCAs do not know the number of competing flows. To determine their fair rate, they must establish some form of agreement. Consider the scenarios in Fig. 3. If the green (upper) flow in scenario B exactly emulates the cumulative effect of the three green flows in scenario A, then the red flow cannot tell the difference. Without disambiguating the scenarios, the flow cannot have different actions (sending rates) in the two scenarios. Yet, its fair rate is different (1 and 2 Mbps in scenario A and B, respectively).

In practice, the red flow assumes the green flow is cooperating through a “contract”—an a priori agreed-upon encoding of fair rates into observable network signals. For example, Reno uses the contract function “rate = const/ loss rate” [12, 25]. While this is not explicit in the algorithm, the emergent behavior is that all flows measure the average packet loss rate and calculate a “target rate” using this formula. Then they update their actual sending rate to move towards this target (Fig. 3). Returning to scenario B from Fig. 3, both the red and the green flows measure the same loss rate, and hence, have the same target rate, but they have different sending rates. Thus, at least one of them will adjust their rate until they reach equal sending rates in steady-state.

To our knowledge, all existing CCAs employ similar coordination methods, though the signals they use and the shape of the contract function may vary. E.g., Vegas, FAST, Copa, and Swift, use delay instead of loss [5, 6, 21].

![](images/cad11ee4d7208555ae9e73366e4feb54579586d58c5b9e437e8b48536676fa9f.jpg)

![](images/d4fc20606e41fb2019d97ad1357633487992771c8dbb0973243f2babc9dbfe3c.jpg)  
Figure 4: [Left] Noise creates discrepancies in inferring fair rates. The discrepancy increases with increasing link capacity. [Right] Link fraction gets rid of the asymptote on the Y-axis, ensuring bounded error in inferring fair link fraction for bounded jitter.

Why does the starvation occur? The issue with this coordination is that rate gets coupled with noise in congestion signals. The contract maps a small range of congestion signals to a large range of rates. As a result, even small noise in congestion signals creates large errors in inferring fair rates, causing different flows to disagree on what is the fair rate (Fig. 4). This disagreement increases with increasing link capacity, and due to the asymptote on Y-axis, creates arbitrarily large ratios of flow throughputs (starvation) for arbitrarily large capacity.

## 3 Key insights to overcome starvation

Why do strawman solutions fail and key learnings. From Fig. 3, to coordinate fairness, we need some form of contract (e.g., rate-vs-delay mapping). And, the asymptote in such contracts is the main culprit causing starvation (Fig. 4). The problem is that there is no rate-vs-delay curve that (1) is asymptote-free, (2) scales to arbitrarily large rates, and (3) is monotonically decreasing. Monotonic decrease is needed as increasing rate with delay creates a positive feedback loop.

This explains why decades of research have failed to resolve starvation: no amount of noise filtering or parameter tuning can eliminate the asymptote. At high link capacities, even microsecond-level jitter causes large divergence in the inferred fair rates. Adjusting parameters only shifts the asymptote rather than removing it. For example, Vegas uses the contract rate $= \alpha _ { \sf V e g a s } / \mathsf { d e } \alpha \mathsf { y }$ Increasing $\alpha _ { \mathsf { V e g a s } }$ allows Vegas to tolerate up to 10 ms ofjitter on a 100 Mbps link by maintaining a 10 ms queueing delay. However, this tuning dramatically increases delay at lower capacities—e.g., 1 s of queueing at 1 Mbps—and the asymptote resurfaces at higher capacities (e.g., 1 Gbps). Similarly, changing the contract shape (e.g., rate $= 1 / \mathsf { d e l a y } ^ { 2 }$ [21]) does not eliminate the asymptote, and contract proposals such as “rat $\mathsf { a } = C _ { m a x } e ^ { - \mathsf { d e l a y } \cdot \mathsf { 3 } } \left[ 3 \right.$ ] only eliminate the asymptote by give up scaling to arbitrary bandwidths.

First key insight. Instead of relying on a contract that coordinates the fair rate across flows, we split the challenge for determining fair rate into two parts. Our first insight is that inter-flow coordination should focus on thefair linkfraction, i.e., the fraction of the bottleneck link that flows should occupy in steady-state. For example, we use the contract: “target\_link\_fraction $\mathbf { \Sigma } = \mathbf { \Sigma } \operatorname* { m i n } ( 1 , \mathbf { \Sigma } \mathcal { D } / \mathsf { d e l a y } ) ^ { , , }$ (shown in Fig. 4). This eliminates the asymptote in the contract since the link fraction is naturally bounded by 1. Consequently, bounded noise in delay measurements creates bounded errors in inferring the fair link fraction. Here, D is a tunable bound on the amount of network jitter that we want to tolerate.

Each flow updates its cwnd to ensure that the fraction of the link it consumes is equal to the globally observable target fraction, so that in steady-state, all flows occupy the same fraction of the link (fairness). Flows increase their cwnd if their current fraction is less than the target and decrease otherwise.

Second key insight. The above requires that flows estimate the fraction ofthe link they currently consume. One way to achieve this is by estimating their throughput and the bottleneck link capacity, i.e., current\_fraction = throughput/capacity. To estimate capacity, flows can “probe” the link by temporarily increasing their cwnd. However, estimating link capacity is a surprisingly difficult problem [11, 22, 23], with accurate estimates requiring large probes (§ 5.3). Our second key insight is that our capacity estimates only need to be accurate enough for flows to determine iftheir current fraction is above or below the target so that they can change their cwnd in the correct direction.

We precisely compute how large capacity probes need to be, allowing us to make our probes, and hence, delay variation smaller than otherwise needed (§ 5.3). Specifically, our probes increase the cwnd by:

$$
E = \frac { \mathrm { \ t h r o u g h p u t } } { \mathbf { t a r g e t \_ f r a c t i o n } } \cdot \gamma \mathcal { D }\tag{3.1}
$$

where $\gamma > 1$ is a constant. This probe increases queuing delay by $E / C$ seconds, i.e., all packets packets have to wait behind (the transmission delay of) the increased inflight. The starvation theorem does not apply to this design due to the resulting delay variation.

This probe is large enough for us to compare the target and current fraction. The intuition is that when the target and current fractions are close (their ratio is close to 1), the flow’s throughput ≈ target\_fraction ∗ C. As a result, the probe size (Eq. 3.1) is close to $C \gamma \mathcal { D }$ , and creates γD delay. Jitter can only impact the expected delay $\boldsymbol { \mathrm { b y } } \pm \boldsymbol { \mathcal { D } }$ . If the measured delay is more than $\gamma \mathcal { D } + \mathcal { D }$ , then the probe must have created more than γD delay, which can only happen if the flow’s throughput is larger than the target fraction of the link. Conversely, if the excess delay is less than $\gamma \mathcal { D } - \mathcal { D } ,$ , flow’s throughput is smaller. When all flows’ excess delays are close to γD, they consume a fraction of the link that is close to the target fraction (fairness).

Summary. We use delays larger than jitter to (accurately enough) coordinate fair link fractions, and delay variations larger than jitter to (accurately enough) estimate link capacity (and current link fraction). These allow us to ensure that the link fractions of all flows (and correspondingly the throughputs of the flows) are close to each other (fairness).

![](images/9b1dcd94a69bc20c435a3090485aa64b81617f4338dcc2dccafe1f852d730f6a.jpg)  
Figure 5: Timeseries of FRCC’s cwnd and RTT.

## 3.1 Leveraging the insights

We combine these insights to build a practical congestion control loop. For reference, Alg. 2 in § B.1 provides FRCC’s pseudocode. For convenience in implementation and analysis, we perform a change of variables:

$$
\begin{array} { r l } & { \mathsf { c u r r e n t \_ f l o w \_ c o u n t } = 1 / \mathsf { c u r r e n t \_ l i n k \_ f r a c t i o n } } \\ & { \mathsf { t a r g e t \_ f l o w \_ c o u n t } = 1 / \mathsf { t a r g e t \_ l i n k \_ f r a c t i o n } } \end{array}
$$

FRCC tracks estimates forfour independent quantities: (1) RTT (rRTT d ), (2) RTprop $( { \widehat { R } } )$ , (2) throughput $\widehat { ( { \bf r t p u t } ) }$ , and (4) link capacity $( \widehat { C } )$ , where rRTTd $- \widehat { R }$ gives delay. These give us the current $( \widehat { N _ { C } } )$ and target $\widehat { ( N _ { T } ) }$ flow counts as:

$$
\widehat { N _ { C } } = \frac { \widehat { C } } { \widetilde { \mathrm { r t p u t } } } \quad \mathrm { a n d } \quad \widehat { N _ { T } } = { \mathsf { c o n t r a c t } } _ { \mathsf { F u n c } } \big ( \widehat { \mathbf { r } { \mathsf { R } } { \mathsf { T } } { \mathsf { T } } } - \widehat { R } \big )\tag{3.2}
$$

Where $\mathsf { C o n t r a c t } _ { \mathsf { F u n c } }$ is our contract function (§ 5.1).

Since we cannot simultaneously measure all four quantities [7], we use a structure similar to BBR [7] to obtain estimates over time $( \mathrm { F i g . ~ } 5 )$ . We divide time into rounds, which are further divided into slots. There are two types of slots: (1) probe and (2) cruise. Each flow independently selects exactly one slot in the round as its probe slot. Flows make this choice uniformly randomly and freshly for each round.

In the probe slot, FRCC temporarily increases cwnd to estimate link capacity $( \widehat { C } )$ . In the cruise slot, FRCC retains its cwnd to measure throughput (rtput<sup>\</sup>) and RTT (rRTTd ). In addition to the slots, every $T _ { R } = 3 0$ seconds, FRCC flows launch a synchronized RTprop probe to empty queues and estimate RTprop (Rb), similar to BBR [7]. To ensure synchronized draining, we assume clock synchronization (through the Network Time Protocol) to keep implementation simple, though we could use BBR’s implicit synchronization as well (§ B.4). Finally, at the end of the probe slot, FRCC updates cwnd to move the current and target flow counts closer to each other.

Note, we use a cwnd instead of rate to keep a closed-loop system and bound queues. We pace packets at the rate of 2·cwnd $/ \widehat { R }$ to avoid transmitting bursts while ensuring we do not get rate-limited. This is a common-case optimization and does not affect performance under worst-case jitter.

## 4 Design requirements

Notation. We use hats to denote estimates $( \mathrm { e . g . , } \ \widehat { N _ { C _ { i } } } , \widehat { N _ { T _ { i } } } )$ and no annotation to denote true values $( { \bf e } . { \bf g } . , N _ { C _ { i } } , N _ { T } )$ , and subscript of i for flow $f _ { i } .$ We drop the subscript when clear from context. You can find our glossary in Table 1 and Table 2.

Desired bounds. Flows update their cwnd based on their local estimates, $\widehat { N _ { T _ { i } } }$ and $\widehat { N _ { C _ { i } } }$ . To ensure throughput ratios are bounded, we need to ensure: (D1) the target flow counts of all flows are within a multiplicative bound of each other, and (D2) each flow is able to infer when its true current flow count $( N _ { C _ { i } } )$ (inverse link fraction) is multiplicatively far from its local target $( \widehat { N _ { T _ { i } } } )$ . On combining these, the true current flow count (inverse link fraction) $N _ { C _ { i } }$ is close to local target $( \widehat { N _ { T _ { i } } } )$ , which is close to the single true global target $( N _ { T } )$ . So the true link fractions $( N _ { C _ { i } } )$ (and thus throughputs) are close to each other.

Meeting D1/D2. From Eq. 3.2, $\widehat { C }$ and rtput<sup>\</sup> affects error in $\widehat { N _ { C } }$ and the shape of our Contract<sub>Func</sub> affects how errors in delay $\widehat { ( \mathbf { r } \mathbf { R } \mathbf { T } \mathbf { T } } - \widehat { R } )$ propagate to $\widehat { N _ { T } } \left( \mathrm { D 1 } \right)$ . Finally, errors in both $\widehat { N _ { C } }$ and $\widehat { N _ { T } }$ affect (D2). It is challenging to directly reason about necessary error bounds on the four individual estimates to meet (D1/D2). We build $\widehat { C }$ using our second key insight (§ 3) and we build other estimates rRTT d , ${ \widehat { R } } ,$ , and rtput <sup>\</sup> to be the best achievable under our error model below. We then show that our estimates are indeed sufficient to meet (D1/D2). We do this by encoding all the error bounds in the Z3 SMT solver [27] and show that FRCC converges to bound fairness (§ 6.3).

Error model. We need to consider three sources of errors: (E1) network jitter, (E2) RTT (and throughput) variations due to a combination of multiple hops (§ 5.3), difference in feedback delay (RTprop) of flows (§ 5.3), and interleaving of packets across flows (§ B.3), and (E3) self-induced delay variations due to our capacity probes.

Tolerating E1/E2. (E2) errors are unrelated to network jitter and even occur on smooth, non-time varying links. In two instances, we were able to model these and mitigate their impact (§ 5.3, § B.3). Outside of these two instances, we treat (E2) same as (E1). We design FRCC to tolerate a bounded (configurable) amount of cumulative errors due to (E1) and (E2). We model these errors as non-deterministic (or arbitrary) similar to prior work [1, 3, 4], as opposed to stochastic (or random). Arbitrary delays (as opposed to stochastic delays) can express causal effects and correlations, allowing us to be provably robust to a number of sources ofjitter in real networks [4].

Tolerating E3. (E3) affect us in two ways. First, when a flow probes, it temporarily inflates RTT and reduces throughput for other flows, potentially skewing their estimates of rRTT d , Rb, and rtput <sup>\</sup>. Fortunately, these are one-sided errors: RTTs only increase and throughputs only decrease. We filter them by computing rRTT d and Rb as the min over RTT samples, and rtput <sup>\</sup> as the max over throughput samples collected in cruise slots. This bounds additive error in rRTTd (best achievable under (E1/E2)). For rtput <sup>\</sup>, we measure throughput over packet-timed RTT intervals (i.e., the interval starts with sending a packet and ends with receiving its ACK) which bounds multiplicative error (also the best achievable [1]). We show in § B.3 that measuring throughput over other (even potentially longer) intervals is either sub-optimal or provides no additional benefit.

![](images/1e8e7ee1422e83b7f1b841ef20bb679c9544fd88e709ad2bfcf794edee6ce5f2.jpg)  
Figure 6: Contract used by FRCC. FRCC updates cwnd so that the target and estimated flow counts move towards each other.

Second, if two flows probe for capacity together, their induced delays add up and they misestimate capacity $( \widehat { C } )$ . Our round and slot design is specifically to address the second issue. Probing in exactly one slot of the round reduces the likelihood of simultaneous probes from multiple flows (§ 5.4) and helps retain fairness despite probe collisions.

## 5 Design

We begin by describing FRCC’s contract which governs its steady-state performance (§ 5.1). Then we describe how we perform cwnd updates to reach this steady-state (§ 5.2). The remaining subsections detail the design of our estimates and slots (§ 5.3, § 5.4, § B.4). In these, tolerating the error bounds directly guides our design of estimates: $\widehat { N _ { T } } \left( \ S \ - 5 . 1 \right) , \widehat { C } \left( \mathrm { a n d } \widehat { N _ { C } } \right)$ $( \ S \underline { { 5 } } . 3$ for (E1/E2), and § 5.4 for (E3)). We covered rRTTd and <sup>\</sup>rtput in § 4, and Rb in § 3 and § B.4.

## 5.1 FRCC’s Contract

We use the contract (Fig. 6):

$$
\mathsf { F l o w \ c o u n t { = } c o n t r a c t { _ { F u n c } ( d e l a y ) = d e l a y / \theta } }\tag{5.1}
$$

We interpret it in two ways: (1) “target flow count as a function of current delay” $\mathbf { \xi } ( N _ { T } = { \mathsf { d e l a y } } / { \mathsf { \Theta } } )$ , and $( 2 ) ^ { \cdot }$ “target delay as a function of current flow count” $\mathbf { \Psi } ( \mathbf { d e l a y } = \mathbf { \Theta } \mathbf { \cdot } \boldsymbol { N _ { C } } )$ The constant θ>0 denotes the seconds of delay we maintain per flow in steady-state, and amount of noise we tolerate: ∆R of noise in delay creates $\Delta R / \theta$ of additive error in $\widehat { N _ { T } }$ . Increasing θ increases error tolerance at the expense of delay. In steadystate, without jitter, $N _ { T } = N _ { C } = N _ { G }$ , where $N _ { G }$ is the ground truth number of competing flows (§ 6.2). I.e., all link fractions (and throughputs) are equal and there is $\theta N _ { G }$ of queuing delay.

Past CCAs have employed different contract shapes, e.g., linear (Copa/Vegas/FAST, delay=1/rate [5, 6, 36]), squareroot (Swift, del $\mathsf { a } \mathsf { y } = 1 / \sqrt { \mathsf { r a t e } } [ 2 1 ] )$ , square (Reno [18, 25], loss $\mathbf { \_ r a t e } = 1 / \mathbf { r a t e } ^ { 2 } )$ . The shape affects three metrics [2]: (M1) delay growth with flow count, (M2) tolerance to jitter, and (M3) fairness with multiple bottlenecks (e.g., Reno achieves minimum potential delay fairness, while Copa/Vegas/FAST achieves proportional fairness [31]). Since a single choice affects all these metrics, they are at odds with each other [2].

While our contract bounds additive error in $\widehat { N _ { T } } ,$ we only needed to bound multiplicative errors (for D1 in § 4). The logarithmic contract, ${ \mathsf { d e l a y } } = { \mathsf { \theta l o g } } ( N _ { C } )$ , gives the optimal tradeoff between delay (M1) and noise tolerance (M2) [2, 3]. Delay grows logarithmically with flow count and multiplicative error in $\widehat { N _ { T } }$ is bounded $( \widehat { N _ { T } } { = } e ^ { ( \mathsf { d e l a y } { \pm } \Delta R ) / \theta } { = } e ^ { { \pm } \Delta R / \theta } \cdot N _ { T } ) .$ However, this creates unfairness with multiple bottlenecks (M3) (§ 6.5), so we use do not use this contract.

## 5.2 Congestion window update

At the end of the probing slot, flows update their cwnd to move the current and target flow counts closer to each other $\mathrm { ( F i g . 6 ) }$ When current exceeds target $\widehat { ( N _ { C } } > \widehat { N _ { T } } )$ , FRCC increases cwnd. This decreases the current flow count (increases link fraction), and increases the target (due to the increased delay). Likewise, when current is below target $( \widehat { N _ { C } } < \widehat { N _ { T } } )$ , FRCC decreases cwnd.

The cwnd updates are proportional to the gap between $\widehat { N _ { C } }$ and $\widehat { N _ { T } } .$ . This enables: (1) exponentially fast convergence to both efficiency (link utilization) and fairness in O(log BDP) rounds, and (2) stability, as proportional updates dampen as FRCC gets closer to steady-state, similar to [17, 36].

Algorithm 1: FRCC cwnd update.   
1 Function updateCwnd()   
2 $\widehat { N _ { T } }  ( \widehat { \mathbf { r e f } \mathbf { } } - \widehat { R } ) / \theta$ ▷ cwnd ←cwnd $\delta _ { H }$ i $\widehat { \mathrm { f } N _ { T } } = 0$   
3 $\widehat { C } \gets E / \widehat { \Delta d } \triangleright \widehat { C } \gets \infty \mathrm { i f } \widehat { \Delta d } \le 0 ( \mathrm { S e e \ \ S \ 5 . 3 } )$   
4 $\widehat { N _ { C } } \gets \mathrm { m a x } ( \widehat { C } / \widehat { \mathbf { r t p u t } } , 1 ) \ \triangleright \mathrm { A s }$ rtput $\leq C$   
5 $\widehat { N _ { C } } \gets \operatorname* { m i n } ( \operatorname* { m a x } ( \widehat { N _ { C } } , \widehat { N _ { T } } / \delta _ { L } ) , \widehat { N _ { T } } \delta _ { H } )$ ▷ Clamps   
6 target\_cwnd ←cwnd $\widehat { \cal N _ { C } } / \widehat { \cal N _ { T } }$ ▷ Alternate cwnd update   
7 target\_cwnd ←cwnd $( \widehat { R } + \Theta \widehat { N _ { C } } ) / ( \widehat { R } + \Theta \widehat { N _ { T } } )$   
8 cwnd $ ( 1 - \alpha )$ ·cwnd+α·target\_cwnd $\triangleright \mathsf { Q } = 1$   
9 cwnd ← ceil(cwnd) ▷ Ensures at least 1 packet inflight   
10 end

Alg. 1 shows two cwnd updates: line 7 (main) and line 6 (alternate). The main update is more stable and we use it in all our analysis and implementation. We only use the alternate update in our proof for the jittery link in § 6.3 as Z3 times out for the main update (Assumption 6.).

The main update focuses on moving only the “queuing delay” portion of the RTT towards our target delay from $\widehat { \Theta N _ { T } }$ to ${ \theta } \widehat { N _ { C } }$ . Intuitively, cwnd maps to “packets in queue + packets in pipe”. The main update isolates and scales the term for “packets in queue”, i.e., it is same as: target\_cwnd = $\mathbf { r a t e * t a r g e t \_ R T T } = \mathbf { c u n d } \ / \widehat { \mathbf { r R T T } } * \widehat { ( R + \Theta N c ) }$ In contrast, the alternate update is more aggressive (less stable) and scales the entire cwnd. Specifically, the alternate update requires $\theta N _ { G } > R$ for stability, i.e., the queuing portion of the cwnd is more dominant than the pipe portion.

Clamps on cwnd. The clamps (line 4 and line 5) help manage the impact of noise in estimates in three ways. First, while without jitter, FRCC converges to a fixed-point, with (worstcase) jitter, FRCC converges to a region around the fixed-point (§ 6.3). The clamps (among other parameters, and the amount of jitter) affect the size of the region. Tighter clamps imply a smaller region but slower convergence. Second, our capacity estimate is more accurate for some flows than others (§ 5.3.1). With worst-case errors, some flows may move away from the steady-state region. The clamps curb these bad movements. The onus is on the flows with accurate estimates to bring the system to convergence. Lastly, clamps help curb perturbations when FRCC misestimates capacity due to probe collisions.

![](images/24e30d21ce11fc815b9ad61f9f82fe692d81e5a8e05db56c9bfa5e0918cafbef.jpg)  
Figure 7: Lines show increasing E. A small range of excess delays map to a large range of potential link capacities. For $C = 6 0 0 .$ , only the largest three probes create more than ∆R of excess delay.

## 5.3 Link capacity estimate

Prior work has explored various capacity estimation techniques, including packet-pairs/packet-trains [22, 23] and max ACK rate [7, 15]. All these methods have known issues, e.g., instead of estimating capacity, max ACK rate and packet-trains may only measure available bandwidth and asymptotic dispersion rate [11] when other flows consume a part of the link.

The three sources of errors (E1/E2/E3) make capacity estimation hard. We elaborate why and describe our solutions. Specifically, for (E1) we ensure that our capacity probes are large enough (§ 5.3.1), for (E2) we measure persistent change in delay created by the probes as opposed to transient change (§ 5.3.2) and for (E3) we have our slot/round design (§ 5.4).

## 5.3.1 Probe size

Problem (Fig. 7). Consider the simple estimator we used in § 3. It increases cwnd by E packets, and measures the excess delay created by the probe $\widehat { ( \Delta d = \Delta R T T ) }$ to estimate capacity as: $\widehat { C } = E / \widehat { \Delta d }$ . When there is no noise, the estimator is correct (as $\widehat { \Delta d } = \Delta d = E / C )$ . When there is noise, i.e., $\widehat { \Delta { d } } = \Delta { d } \pm \Delta { R } .$ this estimator has a similar issue as we saw in Fig. 4. It maps a small range of $\widehat { \Delta d }$ values to a large range of $\widehat { C }$ values (Fig. 7). Small noise in $\widehat { \Delta { d } } \left( = \Delta { d } \pm \Delta { R } \right)$ creates large errors in ${ \widehat { C } } .$ . The same issue happens for an estimator based on the increase in throughput (or ACK rate) due to probe.

Unless $E > C \Delta R _ { \mathrm { { i } } }$ , the excess delay is less than jitter, and the CCA cannot disambiguate between queueing delay and noise. C is the quantity we are trying to estimate, so we cannot set such a probe size a priori, to bound the error in $\widehat { C }$ and consequently $\widehat { N _ { C } }$ . Though it may be possible to binary search for such a probe size on the fly.

![](images/00aeb45fc38e4111e291ed2325d546544fb56f7567546b35291509c9b0136e8a.jpg)  
Figure 8: Life-cycle of a probe slot.

Solution. We only need to decipher if our current flow count is above or below target. For this purpose $E = \widehat { N _ { T } } \widehat { \mathbf { r t p u t } }$ ·γD is enough. Under this probe size, if we propagate the impact of errors from $\widehat { \Delta d }$ to $\widehat { N _ { C } } .$ , we get (derivation in § B.2):

$$
\widehat { \widetilde { N _ { T } } } = \frac { \widehat { \bf { r t p u t } } } { \bf { r t p u t } } \widehat { \widetilde { N _ { T } } } \pm \frac { \Delta R } { \gamma \mathcal { D } } = \gamma _ { R } \frac { \widehat { N _ { T } } } { N _ { C } } \pm \frac { 1 } { \gamma }\tag{5.2}
$$

Here, rtput and $N _ { C }$ are the true throughputs and current flow count (inverse fraction) of the flow, $\gamma _ { R }$ is the multiplicative error in throughput, and $\gamma \mathcal { D }$ controls the tradeoff between the seconds of delay variation we create, and the accuracy of our estimate. We get the second equality whenever $\Delta R \leq \mathcal { D } .$ Thus, the total error in $\widehat { N _ { T } } / \widehat { N _ { C } }$ is bounded and the flows update cwnd in the correct direction when $\widehat { N _ { T } }$ and $N _ { C }$ are far (D2).

Note, the additive error in $\widehat { N _ { T } } / \widehat { N _ { C } }$ causes some flows to have more accurate estimates than others. This asymmetry occurs in two ways. First, the estimate is more accurate for flows whose $\widehat { N _ { T } }$ and $N _ { C }$ are far apart $\widehat { ( N _ { T } } / N _ { C }$ is too large or too small). Second, when $\widehat { N _ { T } } / N _ { C } \in ( 0 , 1 )$ , i.e., additive error has greater impact than when $\widehat { N _ { T } } / N _ { C } \in ( 1 , \infty )$ . In essence, flows getting more than their fair share have better estimates. While not all flows may move towards the steady-state region in a given round, flows that are too fast or too far from the fair share are more likely to move in the correct direction and update the global $N _ { T }$ to help bring the system to convergence.

Note, bounding multiplicative error in $\widehat { N _ { T } } / \widehat { N _ { C } }$ relative to $\widehat { N _ { T } } / N _ { C }$ , to avoid asymmetries, is same bounding error in $\widehat { N _ { C } }$ which requires O(C) probe size as shown above.

## 5.3.2 Probe timing

With different RTprops, or multiple hops (either bottleneck or non-bottleneck), probes incur transient variations in RTT (and throughput) even without jitter. Bottleneck hops are those that have other competing FRCC flows (Fig. 17), while non-bottleneck hops do not have any competing flows (Fig. 9). With different RTprops and multiple bottleneck hops there is also persistent bias in excess delay, i.e., the ground truth $\Delta d \neq E / C$ . We explain the cause and impact of persistent bias in $\ S 6 . 5$ . Here, we discuss the transient variations. Both the variations and biases are interesting in their own right, they even occur in packet-level simulation, and to our knowledge have not been documented before.

Multiple hops. Fig. 9 shows that the immediate excess delay created by the probe is more than the transmission delay of the probe. Initially, the sending rate of the probe is higher than the capacity of the hops. As a result, transient packets queue up at the non-bottleneck hop, before also queuing at the bottleneck hop where the other flow is competing. The extra delay subsides when the packets become ACK-clocked in the next RTT.

![](images/438f66a99a77a2dec2ff1d3cf25140e4d1b24eab65be6675244a6b51f5c94691.jpg)  
Time (ms)

![](images/140c83c2647c690368e058e0a402d1736d6f20240ed8c4bb76efbdb829dba053.jpg)  
Time (ms)

Figure 9: Packet trains may not measure the true link capacity. TX shows RTT of a packet vs. its transmission time, while ACK shows the RTT of a packet vs. its ACK time. [Top] $C _ { 1 }$ and $C _ { 2 }$ are non-bottleneck hops, $C _ { 0 }$ is the bottleneck hop. Behavior in left plot occurs whenever $C _ { 1 } , C _ { 2 } \ge C _ { 0 } / 2$ . [Left] with extra hop $( \mathbf { e } . \mathbf { g } . , C _ { 1 } , C _ { 2 } )$ [Right] with only the bottleneck hop.  
![](images/7e7569bc6823e3f3e0bb34c421dd9fbae0991c8a35ceb6097d561403d235a883.jpg)  
Time (ms)

![](images/e3df385f28cad69ee7dd32ad00ad7052ef1b03644b54f5de14461d9c8231f177.jpg)  
Figure 10: Oscillations occur during probes when flows have different RTprops. The excess delay without oscillations $\neq$ the transmission delay of excess packets. Oscillations dampen over time. Left shows probe of short RTprop flow and right shows long.

![](images/69248e1727c0e82ada7e3d17f6fdf0d81866e2ea0c2139d768df3111c51d8717.jpg)  
Time (ms)

![](images/29e48de93f5ebb73afb25c1ca61dab1618f9674cb2c171be047fd1c3b93586e6.jpg)  
Time (ms)  
Figure 11: Paced probes reduce oscillation magnitudes. Left shows probe of short RTprop flow, and right shows long.

Different RTprops. Fig. 10 shows oscillations in RTT caused by differences in feedback delay of flows. We provide intuition for the case when the longer RTprop flow probes (the other case is similar). At the start of the probe, the long flow’s sending rate is high (increased delay). This reduces the ACK rate (and sending rate) of the short flow. The burst packets take a while to trigger new transmissions (in response to their ACKs) as the probing flow’s RTprop is long (decreased delay). Each time the burst gets paced by the bottleneck and reduces in rate and eventually dies out.

Design of probe. In lieu of these transient variations, we make two choices (illustrated in Fig. 8): (1) we increase and decrease our cwnd over an RTT instead of abruptly (this reduces the magnitude of oscillations (Fig. 11), and (2) we wait for two RTTs before starting to measure excess delay. This eliminates the variations due to multiple hops, but the feedback delay based variations may not fully vanish.

We account any oscillations that do not vanish under (E1). This is okay because these oscillations are bounded independent of our design parameters, i.e., (P1) they largely depend on the differences in RTprops, and (P2) do not asymptotically grow with our probe sizes. As a result, the relative impact of these vanishes as we increase our delay/delay variations. We found it hard to mathematically prove (P1/P2) and empirically validated them (not shown).

We measure excess delay as the minimum RTT over the “packets part of probe” in Fig. 8 minus the minimum RTT in the slot before the probe.

## 5.4 Duration and number of slots

Duration of slots. Since slots allow us to coordinate probes, all slots, including probe and cruise, need to have the same duration, i.e., 4RTTs (§ 5.3.2). We conservatively set the slot size as the 4× the maximum RTT observed in the slot (for both probe and cruise slots). Note, slot durations may differ across flows as RTTs may differ due to noise or differences in RTprops. Empirically, FRCC works despite this (§ 7). Our formal proofs assume that slot durations are equal (Assumption 2.). We experimented with a design that hard-codes a large enough slot duration, but deprecated this as FRCC empirically worked without it.

Number of slots. When probes overlap, flows may underestimate capacity (and $N _ { C } )$ and incorrectly decrease cwnd. Underestimation occurs because excess delays add up (∆cd is larger so $\widehat { C } = E / \widehat { \Delta d }$ is smaller).

More slots decrease the probability of such overlaps at the cost of increasing convergence time. We dynamically set the number of slots to be linear in flow count as $k \widehat { N _ { T } } .$ , with the intuition that $\widehat { N _ { T } } = N _ { G }$ in steady-state. In transient state, $\widehat { N _ { T } }$ may not equal $N _ { G }$ . To ensure enough slots, we set the minimum number of slots to $K _ { \operatorname* { m i n } } = 6$ . When there are too many probes for the number of slots, the natural increase in delay will increase $\widehat { N _ { T } }$ and the number of slots. For practical reasons, our implementation also clamps slot count above $( K _ { \operatorname* { m a x } } = 2 0 )$ . C.f. BBR [7] uses 8 slots. We investigate the impact of the upper clamp empirically (Appendix E).

Note that with slot count linear in $N _ { G }$ , while the probability of some probes colliding is high due to the birthday paradox, the probability of a particular flow colliding is low (§ B.5). Thus, each flow has infinitely many rounds where its probes do not collide, and it makes progress towards fairness. Additionally, flows that collide yield bandwidth to other flows, but each flow is equally likely to collide, so on average, the flow throughputs are still equal (§ 6.4, § 7).

![](images/5199fdfd3c5def457841c59dbddf6466b85c5e23ad58f437636159b94680606a.jpg)  
Figure 12: Process for deriving state transition function.

![](images/9237376eea5e869c4efc63c3e00245b8630ee4dd10473231312072b4bdabb859.jpg)  
Figure 13: Jittery link (CBR-delay model from [3]). $N _ { G }$ flows, $f _ { 1 }$ to $f _ { N _ { G } }$ , on a dumbbell topology, with capacity C pkts/sec, infinite buffer, and RTprop of R for flow $f _ { i } .$ . The jitter boxes can delay packets by $D$ seconds non-deterministically (or arbitrarily) to model (E1/E2) errors in § 5. Ideal link uses $D = 0$

## 6 Analysis and proofs

We describe highlights of our analyses, with details in Appendix C. We use three network models corresponding to our error models (§ 4): (1) jittery link (E1/E2/E3) (Fig. 13), (2) ideal link (E2/E3), and (3) fluid model (E3) only.

We analyze FRCC under four different settings, each providing unique insights into the FRCC’s dynamics and performance guarantees. Our split of these four settings is governed by the tractability of the analyses tools under non-linearity (different RTprops and multiple bottlenecks), stochasticity (probe collisions) and non-determinism (jitter).

§ 6.2 Ideal link, $N _ { G }$ flows, equal RTprop, no probe collisions.

§ 6.3 Jittery link, 2 flows, equal RTprop, no probe collisions.

§ 6.4 Ideal link, 2 flows, equal RTprop, with collisions.

§ 6.5 Fluid model, different RTProps & multiple bottlenecks.

Based on our analysis of these settings, we conjecture that FRCC guarantees bounded unfairness with high probability (over the algorithm’s randomness in choosing the probe slot) on well-behaved network topologies (i.e., full rank routing matrix [36]), including those with jitter and multiple hops.

## 6.1 Approach

Our analyses proceed by deriving a state transition function that describes how the system state evolves after each round of FRCC’s cwnd updates. We use a three step process to derive this function (Fig. 12):

Notation. We represent state in terms of the current and target flow counts. We use the suffix [r+1] to denote state in next round, $\left. N _ { C _ { i } } [ { \bf r + } 1 ] , N _ { T } [ { \bf r + } 1 ] \right.$ ⟩, and no suffix for current round.

1 Fluid reference execution. We want to make statements about the gap between flow throughputs and error between our estimates and true values. However, due to (E1/E2), even when all cwnds, link capacities, flow count are fixed (non-time varying), there are variations in RTT and throughput. So there is no single true value of RTT, throughput, or link fraction. To deal with this, we define a “fluid reference execution”, to define true values. Our proofs describe how these reference values (or state) evolve over time. The real state, RTT, and throughput hover around the reference values (§ 6.3).

We define the hypothetical fluid reference execution as one that runs parallel to the real one but without (E1/E2). It shares the same network parameters as the real execution $( \mathrm { e . g . , } C , N _ { G } , R _ { i } , \mathrm { e t c . } )$ . Given some initial $\mathsf { c u n d } _ { \mathrm { i } } ,$ we define the reference (true) values for rRTT, rtput, (and consequently, $N _ { C _ { i } } , N _ { T } )$ , as the RTT and throughput in the fluid execution. These are solutions to the two fluid model equations: (1) $\mathbf { r t p u t _ { i } } = \mathbf { c u n d _ { i } } / \mathbf { r R T T _ { i } }$ and (2) $\begin{array} { r } { \sum _ { i } \mathbf { r t p u t _ { i } } = C } \end{array}$ . These yield a unique solution to rRTT and $\mathrm { { r t p u t } _ { i } } \ [ 3 6 ]$ , and consequently $N _ { C _ { i } } ( = C / { \bf r t p u t _ { i } } )$ and $N _ { T } \left( = { { \left( { { \bf { r R T T } } _ { \bf { i } } } - { R _ { i } } \right) } \mathord { \left/ { \vphantom { { \left( { { \bf { r R T T } } _ { \bf { i } } } - { R _ { i } } \right)}  } } \right. \kern - delimiterspace } { \Theta } }  \right)$ . Note, we use the same reasoning to define the excess delay created by a probe of size E as $\Delta d { = } E / C$

2 Bounds on estimates. We respectively define ∆R and $\gamma _ { R } { } ^ { 2 }$ as additive error in a RTT measurement and multiplicative error in a throughput measurement in the real execution relative to the reference $\mathtt { r t p u t } _ { \mathrm { i } }$ and $\mathbf { r R T T _ { i } }$ . These represent cumulative errors due to (E1/E2). Using these, we derive bounds on FRCC’s estimates $\widehat { ( { \bf r R T T _ { i } } , \widehat { \bf r t p u t _ { i } } } , \widehat { N _ { C _ { i } } } , \widehat { N _ { T _ { i } } } )$ relative to the reference state (similar to Eq. 5.2).

3 Next state(s). We plug-in the bounds into FRCC’s cwnd update rules (§ 5.2). This yields the (possible) $\mathsf { c u n d } _ { \mathrm { i } } [ \mathbf { r } + 1 ]$ in the next round and consequently the next reference state $\left. N _ { C _ { i } } [ { \bf r + } 1 ] , N _ { T } [ { \bf r + } 1 ] \right.$ , as a function of the current state, design (γ, θ, etc.) and network parameters (∆R, R , C, etc.).

Our analyses study the evolution of this function, assuming non-time varying link capacity and flow count. When these change, we restart the evolution from a new initial state, similar to CCmatic [1]. We show convergence for all initial states.

Assumptions. Since we model FRCC’s execution at the granularity of rounds, we make several simplifying assumptions about the slot-level execution. For instance, we assume that rounds and slots of flows align (they have the same durations and start/end times). We assume that flows update cwnds synchronously (i.e., all flows first make estimates, then update their cwnd), in reality flows may update cwnd one-after-another (sequentially) (we relax this assumption in § 6.4). We detail all these assumptions and more in § C.2.

Apart from describing FRCC’s dynamics and performance, the primary purpose of our analysis is to demonstrate that FRCC correctly handles jitter—a worst-case (or adversarial) element controlled by the network. Since, aspects like the randomness we use to decide probing slots which affects probe collisions are not in control of the adversary, we believe it is okay to rely on numerical and empirical methods for validating these components like any other CCA evaluation.

These assumptions make our analysis tractable. Empirically, FRCC works even though these assumptions do not hold (§ 7).

## 6.2 Ideal link (Theorem 6.1)

THEOREM 6.1. On an ideal link (Fig. 13) with equal RTprops, assuming no probe collisions occur, under assumptions in $\ S \ C . 2 ,$ FRCC ensures fairness, i.e., every flow’s steady-state sending rate is $C / N _ { G } ,$ , and RTTis $R { + } { \Theta } N _ { G }$

Proof sketch. The proof (Appendix C) mathematically describes for an arbitrary number of flows what we see in Fig. 14 (a) for the behavior of two flows. $N _ { C _ { i } }$ and $N _ { T }$ move towards $N _ { G } ,$ , and in steady-state, ∀i. $N _ { C _ { i } } = N _ { T } = N _ { G }$ . This implies (1) 100% utilization (since del $\mathsf { a } \mathsf { y } = \mathsf { \Theta } N _ { T } = \mathsf { \Theta } N _ { G } > 0 )$ and (2) fairness (equal $N _ { C _ { i } }$ imply equal throughputs, since $N _ { C _ { i } } { = } C / \mathbf { r t p u t _ { i } }$ (definition of N<sub>C</sub> (§ 6.1)).

Our proof shows that with equal RTprops, there are no (E2) errors and the ideal link is equivalent to the fluid model (Lemma C.1). Thus, our estimates are error-free $( \widehat { N _ { C _ { i } } } = N _ { C _ { i } }$ , $\widehat { N _ { T _ { i } } } = N _ { T _ { i } } )$ . We substitute these into the cwnd update to get the next state, and state transition function (Eq. C.6, Eq. C.7).

We show that under the transition function, the gap between N<sub>T</sub> and $N _ { G } , \mathrm { i . e . , } | N _ { T } [ \mathbf { r } ] - N _ { G } |$ decreases multiplicatively (or exponentially fast) each round. Likewise, the gap between $N _ { C _ { i } } [ \mathbf { r } ]$ and $N _ { G } ,$ , decreases multiplicatively.

For the ideal link, our proof works for all design parameter choices as long as they are non-zero and positive. Since there are no errors in estimates, we do not need clamps on the cwnd $( \mathrm { i } . \mathrm { e } . , \delta _ { H } = \infty , \delta _ { L } = \infty )$ . Our probes just need to create non-zero delay $( \gamma { > } 0 , \mathcal { D } { > } 0 )$ , and we need to create non-zero seconds of queueing per flow $( \Theta > 0 )$ .

## 6.3 Jittery link (Theorem 6.2)

THEOREM 6.2. On a jittery link (Fig. 13), with $N _ { G } = 2 f o w s ,$ both having equal RTprops, assuming no probe collisions, and under assumptions in $\begin{array} { r } { \ S \ C . 2 , } \end{array}$ FRCC bounds unfairness (avoids starvation). Specifically, it ensures that the ratio of steady-state flow throughputs (in the corresponding fluid reference execution), i.e., rtput, is at most 6.6×.

Proof. The evolution of FRCC on jittery link is similar to ideal link. The key difference is the state transition function gives a set of possible next states instead of a unique next state and consequently FRCC converges to region instead of a fixed-point. The lemmas (Lemma C.6, Lemma C.7, Lemma C.8, proved in $\textrm { \tiny 8 C . 4 }$ , summarized in Fig. 15, show that for all initial states, all trajectories (despite jitter) converge to the shaded region, and then stay in that region. As a result in steady-state, $N _ { C _ { i } } \in [ 6 . 6 , 6 . 6 / 5 . 6 ]$ . This implies that the reference throughputs $( \mathrm { { r t p u t } _ { i } ) }$ are at most off by 6.6× (as $N _ { C _ { i } } { = } C / \mathbf { r t p u t _ { i } } )$

Since jitter can emulate different “effective” RTprops , the real throughputs can be slightly off this guarantee: if jitter doubles the RTT for one flow, but not the other, its throughput halves, and the throughput ratio could go from 6.6× to 13.2×.

![](images/9a2aa855d3b710128a6295c5027aa7b300ed3c21dc7a6e29377be93752c978fc.jpg)  
Figure 14: Evolution of $\langle N _ { C _ { i } } , N _ { T } \rangle$ over rounds on ideal link for $N _ { G } = 2$ flows. In all the overlaps, $N _ { T }$ moves towards 1. With partial overlap, $N _ { C _ { i } }$ increases (link fraction decreases) for the flow that witnesses combined excess delay (d) and decreases for the other flow (e).

![](images/7adbd33d6c406912b2f62bc559b5a19a8e0a0ed90966de81e19d31ecf2439ec2.jpg)

![](images/156818f3384a2f7c1d1c05f84c6fa216804f5f607806d63d88e17cf11d78062f.jpg)  
Figure 16: Probe overlap scenarios. Rectangles represent probe slots during which cwnd is high. The red hatched portions show intervals where flows measure excess delay. (a) Flow 1 measures combined delay while flow 2 does not. (b) Neither flow measures combined delay. (c) Both flows measure combined delay.

Note, we were only tractably able to write and check the proofofTheorem 6.2 for $N _ { G } = 2$ flows since the number ofstate variables, and hence the solving time for Z3, grows with $N _ { G }$

Parameters. There is a one-to-one relation between the design/network parameters and the performance bounds (e.g., 6.6× in the theorem). Given design/network parameters, we find the performance bounds using binary search (§ C.4). We iterated this a few times to find a reasonable combination of parameters and performance bounds. We set the design parameters as: $\gamma = 4 , \alpha = 1 , \delta _ { H } = 1 . 3 , \delta _ { L } = 1 . 2 5$ . In terms of the amount of jitter, our design works as long as: delay is larger than jitter $( \Theta > \Delta R / 2 )$ , delay variation is larger than jitter $( \mathcal { D } > \Delta R )$ , and RTT is large enough to bound throughput variations due to RTT variations $( \gamma _ { R } < 2 )$

Additionally, we also need $\Theta * N _ { G } > R$ for stability, as we use the alternate cwnd update (§ 5.2), i.e., less stable update, for jittery link proof. This condition is also needed for ideal link if we use the alternate update.

## 6.4 Impact of probe collisions (overlaps)

Types of probe collisions. When the probes of two flows collide, either one, neither, or both of them may underestimate capacity, depending on exactly how their probes overlap (Fig. 16). A probe underestimates capacity when it measures the combined excess delay from multiple probes. Since we take the minimum of RTT samples in the probe’s measurement interval $( T _ { P } )$ , we measure the combined delay only if the entirety of $T _ { P }$ overlaps with another flow’s probe slot.

Transition function(s). We update the ideal link transition function to include the impact of probe collisions by updating $\widehat { \Delta d }$ . Specifically, if two flows have probe sizes $E _ { 1 }$ and $E _ { 2 }$ , the total excess delay is $\left( E _ { 1 } + E _ { 2 } \right) / C$ . The flows could see either $\widehat { \Delta d _ { i } }$ $= E _ { i } / C ,$ or the combined delay. We substitute both these possibilities for both the flows, to get different transition functions.

State trajectories. Fig. 14 shows the state trajectories of the system under different alignment of probe slots. We get 5 different functions for the possible probe slot alignments. The first two cases are when the probes do not collide. Two flows may measure the same state and update their cwnds together (synchronous), or one flow may first update the cwnd, causing the second flow’s round RTT and throughput estimates (rRTTd and rtput<sup>\</sup>) to change before its cwnd update (sequential).<sup>3</sup> In both cases, the system state converges to the fair and efficient fixed-point $( N _ { T } = N _ { C _ { i } } = N _ { G } = 2 )$ , shown by the green circle.

With probe collisions, both flows may measure the combined excess delay (full overlap), or only one of them may measure the combined excess delay (partial overlap). In full overlap, both flows update their cwnd by the same ratio, and this does not change their link fractions (no motion along the $N _ { C _ { i } }$ axis). With partial overlap, the flow that underestimates capacity yields bandwidth to the other flow. Fig. 14 (d) shows the perspective of the flow that yields bandwidth and (e) shows the flow that receives bandwidth.

Note, for two flows, the state of one flow is enough to represent the state of the system because $N _ { C _ { 2 } } = \frac { N _ { C _ { 1 } } } { N _ { C _ { 1 } } - 1 }$ . (d) and (e) are images of each other under this transformation. This is because link fractions sum to $1 , \Sigma _ { \mathrm { i } } 1 / N _ { C _ { i } } { = } 1$ . Since the fixed point in (e) is ⟨1,1⟩, the fixed point in $( \mathrm { d } ) \mathrm { i s } \left. \infty , 1 \right.$

FRCC is fair despite collisions. The phase portraits show system evolution if the same transition function is taken in every round. In reality, the system state will evolve under a superposition of these transition functions each taken with some probability. (a), (b) move the system towards fairness and (c) does not change fairness (no change to link fractions). (d) and (e) do cause one flow to yield bandwidth to another, but the system is equally likely to take any of these transitions. This is because, both flows have equal slot and measurement durations, and we resample probing slot in each round. Hence they are equally likely to measure combined excess delay. This explains why FRCC is fair despite probe collisions as the effects of (d, e) cancel out and (a, b, c) do not cause unfairness.

![](images/349aac896184adde00a45ce76a9a61a333a91587cddbde70d3b81cf9b47aca09.jpg)  
Figure 17: Parking lot topology. Flow $f _ { 0 }$ gets observations from both hops, $f _ { 1 } , f _ { 2 }$ only see a single hop.

![](images/730ab9cd332eb153fa5b1946078c367fa2f045cab7556dd68a7e8c6e0d536c3d.jpg)

![](images/fe330a12d101aa8b7e8692cea633d9a9ee778b346a4b1f266c1338d81e26b734.jpg)  
Figure 18: Throughput ratios at the fixed point with different RTprops (Left), and parking lot topology (Right). The different lines correspond to different choices of probe size (γD) relative to the RTprop of the short flow (with $\gamma \mathcal { D } / R$ ranging from $2 ^ { - 7 } \mathrm { t o } 2 ^ { 8 } )$ Large probe size yields better (lower) throughput ratios.

Note, collisions do cause $N _ { T }$ to decrease creating instability and unfairness at short time scales (Appendix E).

## 6.5 Fluid model analysis (different RTprops and multiple bottlenecks)

With different RTprops or multiple bottlenecks, the excess delay (∆d) is no longer equal to the transmission delay of the probe, i.e., $\Delta d \neq E / C$ . This creates a bias in our capacity estimate, and consequently rate allocation. Instead of equal throughputs, FRCC’s throughput ratio may be as bad as the RTT ratio (not RTprop ratio). With parking lot topology, instead of proportional fairness [26] (i.e., a throughput ratio of hops), FRCC’s throughput ratio may be as large as hops<sup>2</sup>.

Different RTprops. When the short RTT flow probes, the excess delay is more than expected. Conversely, when the long flow probes, the excess delay is less than expected. We give intuition for the short flow probe. During the probe, short flow’s rate increases and long’s decreases by the same amount. However, since the long flow has larger RTprop, the packets in its pipe reduce by a larger amount. These go into the queue, increasing the delay beyond the probe’s transmission delay.

We compute the exact value of the biased excess delay using the fluid model (Appendix D). This yields bias in ${ \widehat { C } } ,$ , and consequently bias in $\hat { N _ { C } }$ . We include these biases in the transition function and solve for the fixed-point (i.e., next state = current state). We use numerical methods to approximate the fixedpoint as we do not get closed-form expressions for the transition function in this analysis (Appendix D). Fig. 18 shows the throughput ratios at the fixed-point. The ratio depends on the size of our probes $( \mathrm { i } . \mathrm { e } . , \gamma \mathcal { D } )$ relative to the short flow’s RTprop. With large probes, the throughput ratio approaches 1, while with small probes, it approaches the RTT ratio between flows.

Multi-bottleneck parking lot topology. Fig. 17 illustrates the parking lot topology where different flows witness congestion signals from different number of hops. As a result, if f estimates the queuing delay to be delay, then f witnesses a delay of hops·delay. Since CCAs coordinate fairness through congestion signals (§ 2), this creates bias in all end-to-end CCAs, shifting the rate allocation away from max-min fairness [2, 26, 34] (equal rates for all flows). For instance, Copa/Vegas/FAST achieve proportional fairness [26, 36], where flows using more bottleneck resources receive proportionally less bandwidth. While FRCC would achieve proportional fairness with just the contract bias, the bias in FRCC’s capacity estimate results in throughput ratios larger than proportional fairness.

Similar to the different RTprop case, we compute this bias and FRCC’s fixed-point (Appendix D). Fig. 18 shows the resulting throughput ratios, with FRCC’s throughput ratio falling between hops and hops<sup>2</sup> depending on the probe size.

## 7 Empirical evaluation

We evaluate FRCC with four goals in mind: (1) illustrate the performance properties of FRCC, while (2) validating our proofs, (3) measure performance relative to existing CCAs, and (4) explore when FRCC breaks.

Implementation & Methodology. We implement FRCC in the Linux kernel as a pluggable kernel module. We set FRCC’s design parameters as guided by our jittery link proof (§ 6.3), we set: $\gamma = 4 , \alpha = 1 , \delta _ { H } = 1 . 3 , \delta _ { L } = 1 . 2 5 , \mathcal { D } = \theta = 1 0 \mathrm { m s }$ $T _ { R } = 3 0$ seconds, and $T _ { P } = 1 \mathrm { R T T }$ . Our whole goal was to scale to arbitrarily large link capacities. Our proof shows that these parameter choices work for all link capacities and RTprops, as long as the buffers are large enough (§ 2, § 6.3). Note, even though we set $\mathcal { D } { = } \Theta { = } 1 0 \mathrm { m s }$ , this is for worst-case jitter, our design handles much more than 10 ms ofjitter in experiments.

We compare against Cubic [16], Reno [18], BBRv1 [7] (Linux kernel v5.15.0), BBRv3 [13], and Copa [5, 33]. We use mahimahi [28] and mininet [9] to emulate and test a variety of network scenarios. We perform various network parameter sweeps. By default, we use a dumbbell topology with $C { = } 4 8$ Mbps, $R = 5 0 \mathrm { m s } , N _ { G } = 3$ flows, and buffer size = ∞ (we set buffer =3BDP for Reno/Cubic, otherwise they set cwnd =∞).

We use tcpdump at the senders to measure the throughput and RTT. We study the link utilization, flow throughput, fairness (Jain’s fairness index (JFI) [19], and throughput ratio $\left( \mathrm { m a x } _ { i , j } \frac { \mathrm { t h r o u g h p u t } _ { \mathrm { i } } } { \mathrm { t h r o u g h p u t } _ { \mathrm { j } } } \right)$ ), RTTs (latency), and convergence time. We run experiments for 5 mins, and measure these metrics in steady-state (i.e., minute 3 onward).

![](images/2fb907dd145ee742826bf014752a25bcc5aa000e5b48922ac988cb324b7473c0.jpg)

![](images/b7d751f0f4cff19295586564d4754972b0712a8d4cbfe3b0084e46672bb6decb.jpg)

![](images/cb76238f35a7f0eae7558cb609c61dc86fb486314a1016ed8f14da95242ffd67.jpg)

![](images/f0bb08fd62535ece38a860270eaf64620d61dcfcb0528024ed1fb27dd77bde9c.jpg)

![](images/5cddea6213411c6f47085503307b3500b654b80388b65707a90bf8aed9acbf73.jpg)  
RTprop (ms)

![](images/6112952fb105dd05af4a67395bea590c6539d22e280ed9cbcefc546ee1a2be03.jpg)  
RTprop (ms)  
Figure 19: Parameter sweeps with ideal link. We omit RTT for Cubic, it bloats buffers building very high delays and skews the plot.

Parameter sweeps without jitter. We sweep flow count (1 to 8 flows), link capacity (12 to 96 Mbps), and RTprop (10 to 200 ms). This is a wide sweep that is at the limits of what mahimahi emulation can support. Fig. 19 shows that across all sweeps—flow count, capacity, and RTprop—all CCAs achieve fairness $( \mathrm { J } \mathrm { F I } \approx 1 )$ , except Copa, which struggles at high RTprops. All flows maintain non-zero queueing in steady-state yielding a link utilization of roughly 100% (not shown).

The RTT plots agree with the expected RTTs of the CCAs. With increasing flow count, FRCC’s RTT increases linearly by $\theta = 1 0$ ms per flow $( \mathrm { R T T } = R + \theta N _ { G } )$ . BBR’s RTT also increases linearly. It operates in cwnd-limited mode (when $N _ { G } > 1 )$ and maintains α<sub>BBR</sub> packets (not seconds) per flow $( \mathbf { c w n d _ { i } } = 2 \widehat { C } _ { i } \widehat { R _ { i } } + \mathbf { { \alpha } } _ { \mathbf { { B B R } } } , \mathbf { R T T } = 2 R + N _ { G } \mathbf { { \alpha } } _ { \mathbf { { B B R } } } / C \ [ 3 ] )$ Copa’s RTT also increases linearly maintaining $1 / \delta _ { \mathsf { c o p a } }$ packets of queueing per flow $( \mathrm { R T T } = R + N _ { G } / ( \delta _ { \mathsf { C o p a } } C ) [ 3 , 5 ] )$ Reno/Cubic fill up buffers and have an RTT of 4R independent of the flow count $( \mathrm { R T T } = R + \mathsf { b u f f e r } / C , \mathsf { b u f f e r } = 3 \mathsf { B D P } )$

Looking at the capacity sweep, FRCC’s RTT remains constant regardless of link capacity. Similarly, Cubic and Reno maintain constant RTT of 4R. In contrast, BBR’s RTT decreases with increasing capacity as the seconds of queueing (transmission delay) of its $\alpha _ { B B R }$ packets in queue diminishes. Copa follows the same pattern, with its RTT decreasing as capacity increases. This vanishing queueing delay (or delay variation) with increasing link capacity is precisely what leads to starvation under jitter. FRCC avoids this pitfall by maintaining delay and delay variation that remain larger than network jitter regardless of link capacity.

Finally, the RTT vs RTprop plot is also consistent with the expected RTTs. The slope of RTT vs RTprop is 4 for Reno/Cubic, 2 for BBR, and 1 for FRCC and Copa.

![](images/98be8e9661e1994503b5912d5496aaf86471f1c3b7ca8b89f499aba12a851976.jpg)

![](images/c457406a05b5f709d64be7a9b8182f6deaee23d3c98fab3e50c9175b92e25edd.jpg)  
Figure 20: Jitter (different RTprops). [Left] Three flows with RTprop of 10, 20, and 30 ms, with varying link capacity. [Right] Two flows with varying RTprop ratio. FRCC’s throughput ratio is between 1 and RTprop ratio even when RTprops are off by 60×.

![](images/bfe712b4a62cfbef67d41493cab9c7d3c1a36509c19a7b4e3004980059992154.jpg)

![](images/d5732fec25b9f40c6dc7bb638ba5a94703ef9e5dd89af99904d7466fdcf025d9.jpg)  
Link capacity (Mbps)  
Jitter (ms)  
Figure 21: Jitter (ACK aggregation). Three flows with R =32 ms. Flow f ’s path has 32 ms of ACK aggregation. [Left] Varying link capacity. [Right] Varying amount ofACK aggregation on flow $f _ { 0 } ^ { \mathrm { ~ } } \mathrm { { s p a t h } . }$

The absolute RTTs (and RTT ranking across CCAs) varies depending on the design parameters, flow count, link capacity (transmission delay), RTprop, and buffer size. Trends in RTTs matter more than the absolute values.

Sweeps with jitter. We study two manifestations ofjitter: (1) different RTprops and (2) ACK aggregation. These are settings where FRCC shines. Fig. 20 [Left] shows flows with slightly different RTprops (10, 20, and 30 ms), FRCC/Cubic/Reno yield close to equal throughputs (ratio ≈ 1). BBR causes unfairness which increases with link capacity and ends up starving the shorter RTprop flow (e.g., Fig. 1). Copa also causes increasing unfairness with increasing link capacity.

To emulate ACK aggregation, we implement an aggregator parameterized with a burst size in milliseconds and a burst rate. The aggregator collects all ACKs in the burst size period and sends them at the burst rate. We set the burst rate to ensure that the aggregator does not become the bottleneck. We sweep the link capacity in Fig. 21 [Left] and burst size in Fig. 21 [Right].

Copa and Cubic/Reno cause unfairness which increases with link capacity, eventually starving flows. Copa starves the flow with aggregation while Reno/Cubic starve the other flows (Fig. 2). FRCC maintains roughly equal throughputs for flows even when the jitter is 128 ms—10× what FRCC was tuned to tolerate. BBR exhibits slight unfairness.

Vastly different RTprops and multiple bottlenecks. Fig. 20 [Right] shows throughput ratios of two flows with varying RTprop ratio. The throughput ratios for all CCAs increase with RTprop ratio. FRCC’s throughput ratio is lower (more fair) than other CCAs even when the RTprops are off by 64×. FRCC’s throughput ratio lies between 1 and RTT ratio and is consistent with our analysis (§ 6.5). Note, RTprop ratio > RTT ratio.

Fig. 22 shows results with the parking lot topology with C=

![](images/03a21729e21ac103de6110d0fe56b442fdad58ce081478e673cfc51925a9ff57.jpg)  
Figure 22: Parking lot topology. FRCC’s empirical throughput ratio is between hops and hops<sup>2</sup>. We do not show BBRv3 as we have separate VMs for BBRv3 and mininet (for emulating parking lot).

![](images/947f24c084020b12e2c728ca0a77d5f6e30d4fbd2659d2dd29ff0c8e12f96642.jpg)  
Figure 23: FRCC converges to fair rates as flows enter and leave. Each line shows the throughput of a different flow.

100 Mbps and $\mathrm { R T p r o p } { = } 1 0 \mathrm { m s }$ for all flows. FRCC’s throughput ratio lies between hops and $\mathsf { h o p s } ^ { 2 }$ , consistent with our analysis (§ 6.5). The throughput ratio for Copa is ≈ hops (proportional fairness), while that for BBR/Cubic is worse than hops<sup>2</sup>.

Convergence time. Fig. 23 shows 8 flows competing on a 96 Mbps link with 50 ms RTprop. Each flow enters 90 seconds after the previous one and runs for $8 \times 9 0 = 7 2 0$ seconds. Practically, FRCC’s convergence time is slow and takes tens of seconds to converge. FRCC takes O(log(BDP)) rounds to converge. When there are four flows, a slot is 4 RTTs or 360 ms $( \mathrm { R T T } = R + \Theta N _ { G } = 5 0 + 4 * 1 0 )$ , and a round is $k N _ { G } = 8$ slots or 3 seconds. C.f. a round for BBR is 8∗R = 0.4 seconds.

## 8 Discussion

Summary. We presented FRCC, the first CCA that provably achieves fairness despite network jitter, using our key insight of of decoupling fair rate coordination. Our formal analysis demonstrates that FRCC converges exponentially fast to efficient and fair rate allocations with bounded throughput ratios even under worst-case jitter patterns. Our empirical evaluation validates these theoretical guarantees, showing that FRCC maintains fairness in scenarios where existing CCAs starve.

Limitations and future work. While FRCC represents significant progress, three key limitations may need to be addressed for a practical deployment: (L1) operation with shallow buffers, (L2) coexistence with other CCAs, and (L3) convergence time. Of these, we believe the convergence time is the most critical. For instance, even widely deployed CCAs like Reno, Cubic, and BBR struggle with shallow buffers [8] and coexisting with each other [35].

We outline three promising directions for addressing these limitations. First, to handle shallow buffers, a contract based on packet loss [12, 25] rather than delay could be explored. However, directly adopting Reno’s loss-rate encoding is insuf ficient, as its sawtooth behavior causes under-utilization when buffers are smaller than the BDP. Second, our current contract encodes information in the magnitude of delay. Future work could explore encoding the fair rate in the frequency or pattern ofdelay variations. A prior proposal for AIMD on delay [3] follows this direction, but we found this specific design can lead to starvation on multi-bottleneck paths even without jitter [2].

Third, while FRCC’s asymptotic convergence time of log(N BDP) RTTs is competitive, its practical convergence is longer due to (1) a long, multi-RTT probing slot, and (2) O $( N _ { G } )$ slots in a round. Further research on capacity estimation could reduce the probing duration. Alternatively, an initial deployment could trade theoretical robustness in favor of convergence time. For instance, the long probing slot helps deal with transient RTT variations with different RTprops and multiple bottlenecks (Figures 9, 10, and 11). A shorter slot duration and fewer slots per round would help improve convergence at the cost of modest unfairness in those specific cases, while still solving the core starvation problem in Figures 1 and 2.

Takeaways. Our work may influence the CCA landscape in at least four ways. First, FRCC could be deployed with a pragmatic tuning (as described above) or after further research addresses its limitations. Second, parts ofFRCC (e.g., link frac tion coordination, link capacity estimation, transient/persistent RTT variations) may inform other CCA designs. Third, further research may conclude that fairness is a much harder problem where end-to-end methods like FRCC come at an unbearable cost, bolstering the case for deployment of in-network solutions or informed over-provisioning of the Internet.

Finally, our design would not have been possible without formal reasoning and worst-case modeling of the network. We began by stating assumptions about the network and desired performance guarantees, then worked backwards to derive a CCA that meets these requirements. This (1) revealed high-level key insights and (2) guided our low-level design decisions. We believe this is a promising methodology in general for developing robust network control algorithms with predictable performance in challenging environments.

## Acknowledgments

We are grateful to the anonymous reviewers and our shepherd, Srikanth Sundaresan, for their comments that helped improve our paper. This work was supported in part by NSF grants CNS-2403026, CNS-2212102, CNS-2212390, CNS-2403026, and CCF-2422130.

In memory of Prateesh Goyal

## References

[1] Anup Agarwal, Venkat Arun, Devdeep Ray, Ruben Martins, and Srinivasan Seshan. “Towards provably performant congestion control”. In: 21st USENIX Symposium on Networked Systems Design and Implementation (NSDI24). Santa Clara, CA: USENIX Association, Apr. 2024, pp. 951–978. URL: https://www.usenix.org/ conference/nsdi24/presentation/agarwal-anup.

[2] Anup Agarwal, Venkat Arun, and Srinivasan Seshan. Contracts: A unified lens on congestion control robustness,fairness, congestion, and generality. 2025. arXiv: 2504.18786 [cs.NI]. URL: https://arxiv.org/abs/ 2504.18786.

[3] Venkat Arun, Mohammad Alizadeh, and Hari Balakrishnan. “Starvation in End-to-End Congestion Control”. In: Proceedings of the 2022 ACM SIGCOMM 2022 Conference. SIGCOMM ’22. Amsterdam, Netherlands: Association for Computing Machinery, 2022.

[4] Venkat Arun, Mina Tahmasbi Arashloo, Ahmed Saeed, Mohammad Alizadeh, and Hari Balakrishnan. “Toward Formally Verifying Congestion Control Behavior”. In: Proceedings ofthe 2021 ACM SIGCOMM 2021 Conference. SIGCOMM ’21. Virtual Event, USA: Association for Computing Machinery, 2021, pp. 1–16. URL: https://doi.org/10.1145/3452296.3472912.

[5] Venkat Arun and Hari Balakrishnan. “Copa: Practical Delay-Based Congestion Control for the Internet”. In: 15th USENIX Symposium on Networked Systems Design and Implementation (NSDI 18). Renton, WA: USENIX Association, Apr. 2018, pp. 329–342. URL: https : / / www . usenix . org / conference / nsdi18 / presentation/arun.

[6] L.S. Brakmo and L.L. Peterson. “TCP Vegas: end to end congestion avoidance on a global Internet”. In: IEEE Journal on Selected Areas in Communications 13.8 (1995), pp. 1465–1480.

[7] Neal Cardwell, Yuchung Cheng, C. Stephen Gunn, Soheil Hassas Yeganeh, and Van Jacobson. “BBR: Congestion-Based Congestion Control”. In: ACM Queue 14, September-October (2016), pp. 20–53. URL: http://queue.acm.org/detail.cfm?id=3022184.

[8] Neal Cardwell, Ian Swett, and Joseph Beshay. BBR Congestion Control. Internet-Draft draft-ietf-ccwg-bbr 01. Work in Progress. Internet Engineering Task Force, Oct. 2024. 79 pp. URL: https://datatracker.ietf. org/doc/draft-ietf-ccwg-bbr/01/.

[9] Mininet Project Contributors. Mininet: An Instant Virtual Network on Your Laptop (or Other PC) - Mininet. [Online; accessed 2025-04-17]. URL: https : / / mininet.org/.

[10] Mo Dong, Qingxi Li, Doron Zarchy, P Brighten Godfrey, and Michael Schapira. “PCC: Re-architecting congestion control for consistent high performance”. In: 12th USENIX Symposium on Networked Systems Design and Implementation (NSDI 15). 2015, pp. 395– 408.

[11] Constantinos Dovrolis, Parameswaran Ramanathan, and David Moore. “What do packet dispersion techniques measure?” In: Proceedings IEEE INFO-COM 2001. Conference on Computer Communications. Twentieth Annual Joint Conference ofthe IEEE Computer and Communications Society (Cat. No. 01CH37213). Vol. 2. IEEE. 2001, pp. 905–914.

[12] Sally Floyd, Mark Handley, Jitendra Padhye, and J¨ org Widmer. “Equation-based congestion control for unicast applications”. In: Proceedings of the Conference on Applications, Technologies, Architectures, and Protocolsfor Computer Communication. SIGCOMM ’00. Stockholm, Sweden: Association for Computing Machinery, 2000, pp. 43–56. URL: https://doi.org/ 10.1145/347059.347397.

[13] google/bbr at v3. [Online; accessed 2025-04-17]. URL: https://github.com/google/bbr/tree/v3.

[14] Prateesh Goyal, Anup Agarwal, Ravi Netravali, Mohammad Alizadeh, and Hari Balakrishnan. “ABC: A Simple Explicit Congestion Controller for Wireless Networks”. In: 17th USENIX Symposium on Networked Systems Design and Implementation (NSDI 20). Santa Clara, CA: USENIX Association, Feb. 2020, pp. 353– 372. URL: https://www.usenix.org/conference/ nsdi20/presentation/goyal.

[15] Prateesh Goyal, Akshay Narayan, Frank Cangialosi, Srinivas Narayana, Mohammad Alizadeh, and Hari Balakrishnan. “Elasticity detection: a building block for internet congestion control”. In: Proceedings of the ACM SIGCOMM 2022 Conference. SIGCOMM ’22. Amsterdam, Netherlands: Association for Computing Machinery, 2022, pp. 158–176. URL: https: //doi.org/10.1145/3544216.3544221.

[16] Sangtae Ha, Injong Rhee, and Lisong Xu. “CUBIC: A New TCP-Friendly High-Speed TCP Variant”. In: SIGOPS Oper. Syst. Rev. 42.5 (July 2008), pp. 64–74. URL: https://doi.org/10.1145/1400097.1400105.

[17] Feixue Han, Qing Li, Peng Zhang, Gareth Tyson, Yong Jiang, Mingwei Xu, Yulong Lan, and ZhiCheng Li. “ETC: An Elastic Transmission Control Using Endto-End Available Bandwidth Perception”. In: 2024 USENIXAnnual Technical Conference (USENIXATC 24). Santa Clara, CA: USENIX Association, July 2024, pp. 265–284. URL: https://www.usenix.org/ conference/atc24/presentation/han.

[18] Janey C. Hoe. “Improving the Start-up Behavior of a Congestion Control Scheme for TCP”. In: Conference Proceedings on Applications, Technologies, Architectures, and Protocols for Computer Communications. SIGCOMM ’96. Palo Alto, California, USA: Association for Computing Machinery, 1996, pp. 270–280. URL: https://doi.org/10.1145/248156.248180.

[19] Rajendra K Jain, Dah-Ming W Chiu, William R Hawe, et al. “A quantitative measure of fairness and discrim ination”. In: Eastern Research Laboratory, Digital Equipment Corporation, Hudson, MA 21.1 (1984).

[20] Dina Katabi, Mark Handley, and Charlie Rohrs. “Congestion Control for High Bandwidth-Delay Product Networks”. In: SIGCOMM Comput. Commun. Rev. 32.4 (Aug. 2002), pp. 89–102. URL: https://doi.org/10. 1145/964725.633035.

[21] Gautam Kumar, Nandita Dukkipati, Keon Jang, Hassan M. G. Wassel, Xian Wu, Behnam Montazeri, Yaogong Wang, Kevin Springborn, Christopher Alfeld, Michael Ryan, David Wetherall, and Amin Vahdat. “Swift: Delay is Simple and Effective for Congestion Control in the Datacenter”. In: Proceedings of the Annual Conference of the ACM Special Interest Group on Data Communication on the Applications, Technologies, Architectures, and Protocolsfor Computer Communication. SIGCOMM ’20. Virtual Event, USA: Association for Computing Machinery, 2020, pp. 514–528. URL: https://doi.org/10.1145/3387514.3406591.

[22] K. Lai and M. Baker. “Measuring bandwidth”. In: IEEE INFOCOM ’99. Conference on Computer Communications. Proceedings. Eighteenth Annual Joint Con ference ofthe IEEE Computer and Communications Societies. The Future is Now (Cat. No.99CH36320). Vol. 1. 1999, 235–245 vol.1.

[23] Kevin Lai and Mary Baker. “Measuring link bandwidths using a deterministic model of packet delay”. In: Proceedings of the Conference on Applications, Technologies, Architectures, and Protocols for Computer Communication. SIGCOMM ’00. Stockholm, Sweden: Association for Computing Machinery, 2000, pp. 283– 294. URL: https : / / doi . org / 10 . 1145 / 347059 . 347557.

[24] Steven H. Low, Larry L. Peterson, and Limin Wang. “Understanding TCP Vegas: a duality model”. In: J. ACM 49.2 (Mar. 2002), pp. 207–235. URL: https: //doi.org/10.1145/506147.506152.

[25] Matthew Mathis, Jeffrey Semke, Jamshid Mahdavi, and Teunis Ott. “The Macroscopic Behavior of the TCP Congestion Avoidance Algorithm”. In: SIGCOMM Comput. Commun. Rev. 27.3 (July 1997), pp. 67–82. URL: https://doi.org/10.1145/263932.264023.

[26] J. Mo and J. Walrand. “Fair end-to-end window-based congestion control”. In: IEEE/ACM Transactions on Networking 8.5 (2000), pp. 556–567.

[27] Leonardo de Moura and Nikolaj Bjørner. “Z3: An Efficient SMT Solver”. In: Tools and Algorithmsfor the Construction andAnalysis ofSystems. Ed. by C. R. Ramakrishnan and Jakob Rehof. Berlin, Heidelberg: Springer Berlin Heidelberg, 2008, pp. 337–340.

[28] Ravi Netravali, Anirudh Sivaraman, Somak Das, Ameesh Goyal, Keith Winstein, James Mickens, and Hari Balakrishnan. “Mahimahi: Accurate Record-and-Replay for HTTP”. In: 2015 USENIX Annual Technical Conference (USENIX ATC 15). Santa Clara, CA: USENIX Association, July 2015, pp. 417–429. URL: https://www.usenix.org/conference/atc15/ technical-session/presentation/netravali.

[29] Adithya Abraham Philip, Rukshani Athapathu, Ranysha Ware, Fabian Francis Mkocheko, Alexis Schlomer, Mengrou Shou, Zili Meng, Srinivasan Seshan, and Justine Sherry. “Prudentia: Findings of an Internet Fairness Watchdog”. In: Proceedings of the ACM SIGCOMM 2024 Conference. ACM SIGCOMM ’24. Sydney, NSW, Australia: Association for Computing Machinery, 2024, pp. 506–520. URL: https: //doi.org/10.1145/3651890.3672229.

[30] Adithya Abraham Philip, Ranysha Ware, Rukshani Athapathu, Justine Sherry, and Vyas Sekar. “Revisiting TCP Congestion Control Throughput Models & Fairness Properties at Scale”. In: Proceedings ofthe 21st ACM Internet Measurement Conference. IMC ’21. Virtual Event: Association for Computing Machinery, 2021, pp. 96–103. URL: https://doi.org/10.1145/ 3487552.3487834.

[31] Rayadurgam Srikant and Tamer Ba¸sar. The mathematics of Internet congestion control. Springer, 2004.

[32] SymPy. [Online; accessed 2025-04-25]. URL: https: //www.sympy.org/en/index.html.

[33] venkatarun95/genericCC. [Online; accessed 2025-04- 17]. URL: https : / / github . com / venkatarun95 / genericCC.

[34] Weitao Wang, Masoud Moshref, Yuliang Li, Gautam Kumar, T. S. Eugene Ng, Neal Cardwell, and Nandita Dukkipati. “Poseidon: Efficient, Robust, and Practical Datacenter CC via Deployable INT”. In: 20th USENIX Symposium on Networked Systems Design and Implementation (NSDI 23). Boston, MA: USENIX Association, Apr. 2023, pp. 255–274. URL: https://www. usenix . org / conference / nsdi23 / presentation / wang-weitao.

[35] Ranysha Ware, Matthew K. Mukerjee, Srinivasan Seshan, and Justine Sherry. “Modeling BBR’s Interac-

tions with Loss-Based Congestion Control”. In: Proceedings ofthe Internet Measurement Conference. IMC ’19. Amsterdam, Netherlands: Association for Computing Machinery, 2019, pp. 137–143. URL: https: //doi.org/10.1145/3355369.3355604.

[36] David X. Wei, Cheng Jin, Steven H. Low, and Sanjay Hegde. “FAST TCP: Motivation, Architecture, Algorithms, Performance”. In: IEEE/ACM Transactions on Networking 14.6 (2006), pp. 1246–1259.

[37] Keith Winstein and Hari Balakrishnan. “TCP Ex Machina: Computer-Generated Congestion Control”. In: Proceedings ofthe ACM SIGCOMM 2013 Conference on SIGCOMM. SIGCOMM ’13. Hong Kong, China: Association for Computing Machinery, 2013, pp. 123–134. URL: https : / / doi . org / 10 . 1145 / 2486001.2486020.

## A Artifact Appendix

Abstract. We release (1) FRCC’s Linux kernel module implementation, (2) code for theoretical analysis and proofs, and (3) scripts to run and plot empirical experiments.

Scope. We hope our artifact allows others to verify our theoretical and empirical claims as well as build upon our work.

For the theoretical analysis and proofs, we include code to reproduce Figures 14, 15, 18 and Theorems 6.1, 6.2.

For the empirical experiments, we include code to reproduce Figures 1, 2, 19, 20, 21, 23. We do not include code to reproduce experiments with BBRv3 and the parking lot topology (i.e., Figure 22) as we have separate VMs for these experiments.

Contents. Our artifact is organized across three repositories:

(1) https://github.com/108anup/frcc/tree/main. This is the main repository that includes the other two repositories as submodules. It contains documentation and the code for reproducing FRCC’s theoretical analysis and proofs.

(2) https://github.com/108anup/frcc\_kernel/tree/ main. This contains FRCC’s Linux kernel module implementation.

(3) https://github.com/108anup/cc\_bench/tree/main. This contains the scripts for running and plotting empirical experiments.

The main repository (https://github.com/108anup/ frcc/tree/main) contains a detailed README.md documenting dependencies, setup, known issues, and commands for reproducing all the experiments.

Hosting. At the time of submission, the main repository (https://github.com/108anup/frcc/tree/main) is at commit 4cedada281fb2d7df04f6dad476a30e44be6fd19 on the main branch. This commit includes the kernel and benchmarking repositories as submodules.

Requirements. The artifact does not require specialized hardware. Since our artifact modifies the kernel through the kernel module, we recommend running experiments in a virtual machine or on a dedicated host. All evaluations in the paper were performed on an x86\_64 server-class machine with 64 cores and 256 GB RAM, allowing multiple concurrent experiments. Users with fewer resources can scale down the degree of concurrency (see README.md for details).

## B Design details

## B.1 FRCC Pseudocode

For simplicity we do not show (1) RTprop probes (§ B.4), and (2) pacing the probe’s gain and drain over an RTT (instead the pseudocode just shows abrupt changes in cwnd) (§ 5.3), and (3) pacing rate.

```csv
Algorithm 2: FRCC pseudocode.
1 Function OnACK(Seq ack, RTT rtt)
2 updateEstimates(ack, rtt)
3 if probing & shouldInitProbeEnd() then ▷ See § 5
4 cwnd ←prev_cwnd ▷ Drain probe’s excess
5 end
6 if slotEnded(ack, rtt) then ▷ See § 5
7 if probing then
8 probing←False
9 updateCwnd() ▷ See Alg. 1
10 end
11 if shouldProbe() then ▷ See § 5
12 startProbe()
13 end
14 startSlot() ▷ Reset sRTTd (if not probing)
15 end
16 if roundEnded() then ▷ kN<sub>max</sub> slots elapsed
17 ▷ Reset rRTTd , rtput<sup>\</sup>
18 end
19 end
20 Function updateEstimates(Seq ack, RTT rtt)
21 Rb ← min(Rb,rtt)
22 rRTT d ←min(rRTT d ,rtt)
23 if probing & partOfProbe(ack) then ▷ See § 5
24 ∆cd =min(∆cd,rtt−sRTTd )
25 else if not probing then
26 sRTT d ←min(sRTT d ,rtt)
27 rtput<sup>\</sup> ←max(rtput<sup>\</sup>,cwnd/rtt)
28 end
29 end
30 Function startProbe()
31 probing←True
32 ∆cd←<sub>∞</sub>
33 prev_cwnd ←cwnd
34 Nc ←(rRTTd −Rb)/θ
35 E ←max(γNc<sub>T</sub>rtput\D,1)
36 cwnd ←cwnd+E
37 end
```

![](images/27cb0cebeafa001b7d3a2fbc9c0c03a3a6661d164bd24822529aaec10f79112c.jpg)  
Figure 24: Measuring rtput <sup>\</sup> over non-RTT-aligned intervals can yield a measurement of 0 or C. Measuring over RTT-aligned intervals better matches throughput.

## B.2 Probe size derivation

Under our probe size $\scriptstyle ( E = \gamma \widehat { N _ { T } } \widehat { \mathbf { r t p u t } } \mathcal { D } )$ , we derive the impact of ∆R noise in $\widehat { \Delta d }$ on our $\widehat { C }$ estimate and consequently its impact on deciphering which of $N _ { C } \thinspace \mathrm { o r } \widehat { N _ { T } }$ is bigger.

We used this derivation in inverse (from bottom to top) to derive the probe size in the first place.

$$
\widehat { C } = \frac { E } { \widehat { \Delta d } } = \frac { E } { \Delta d \pm \Delta R } = \frac { C E } { E \pm C \Delta R }
$$

We get the last equality by substituting $\Delta d { = } E / C$ . Substituting our probe size,

$$
\widehat { C } = \frac { C \widetilde { \gamma N _ { T } } \widetilde { \mathbf { r t p u t } } \mathcal { D } } { \widetilde { \gamma N _ { T } } \widetilde { \mathbf { r t p u t } } \mathcal { D } \pm C \Delta R }
$$

Substituting $\widehat { C }$ into $\widehat { N _ { C } }$ computation,

$$
\widehat { N _ { C } } = \frac { \widehat { C } } { \widehat { \mathbf { r t p u t } } } = \frac { C \gamma \widehat { N _ { T } } \mathcal { D } } { \gamma \widehat { N _ { T } } \widehat { \mathbf { r t p u t } } \mathcal { D } \pm C \Delta R }
$$

Substituting $\widehat { N _ { C } }$ in,

$$
\frac { \widehat { N _ { T } } } { \widehat { N _ { C } } } = \frac { \widehat { \gamma N _ { T } } \widehat { \mathbf { r t p u t } } \mathcal { D } \pm C \Delta R } { C \gamma \mathcal { D } } = \frac { \widehat { N _ { T } } \widehat { \mathbf { r t p u t } } } { C } \pm \frac { \Delta R } { \gamma \mathcal { D } }
$$

Substituting $C { = } N _ { C }$ ·rtput (definition of $N _ { C }$ (Appendix D)),

$$
\frac { \widehat { N _ { T } } } { \widehat { N _ { C } } } = \frac { \widehat { \mathbf { r t p u t } } } { \mathbf { r t p u t } } \frac { \widehat { N _ { T } } } { N _ { C } } \pm \frac { \Delta R } { \gamma \mathcal { D } }
$$

Note, we define the “true” quantities $\Delta d , N _ { C }$ , rtput based on the fluid model and define ∆R as error in observations in jittery link relative to fluid model (§ 6.1, § C.1). This is why it is okay to use the substitutions $\Delta d { = } E / C$ and $C { = } N _ { C } { \cdot } \mathbf { r t p u t }$

## B.3 Measuring throughput over packet-timed RTTs

We argue that for cwnd-based CCAs (1) rtput<sup>\</sup> should be measured over intervals aligned with packet-timed RTTs (i.e., the interval starts with sending a packet and ends with receiving its ACK), and (2) that measuring over multiple aligned intervals (to get longer intervals) provides no additional benefit.

As shown in Fig. 24, the throughput measured over non-RTT-aligned intervals can be anywhere between 0 and C (the link capacity). This occurs due to packet interleaving across flows and exists even on ideal links without jitter. Specifically, in interval $\otimes ,$ only packets of flow 1 are served, resulting in throughput equal to C, while in interval Y , only packets of flow 2 are served, yielding zero throughput for flow 1.

In contrast, in the RTT-aligned interval Z , the packets ACKed, between sending a packet and receiving its ACK, are exactly those that were in flight when the packet was sent, which equals the flow’s cwnd. This gives a throughput estimate of cwnd/RTT, where RTT is the round-trip time seen by the last ACK in the interval. While this RTT value may contain noise due to jitter, such noise can persist indefinitely under our network model, causing the same throughput measurement to repeat. Consequently, throughput measurements over multiple RTT-aligned intervals offer no improvement in the worst-case.

Note, this does not contradict [1], which showed that longer measurement intervals yield better estimates, as this is true for rate-based control. Specifically, with rate-based control, packets transmitted (and ACKed) within an RTT may not equal cwnd (when the cwnd cap is not hit, or if there is no cwnd).

Note, pacing may only partially address interleaving. Jitter before the bottleneck can still reorder packets across flows. Further, with cwnd-based control, pacing yields no improvement over RTT-aligned estimates anyway.

## B.4 RTprop estimate

We can only measure RTprop when queues are drained [7]; however, FRCC maintains $\theta N _ { G }$ seconds of delay in steadystate. To drain this queue, we launch RTprop probes every $T _ { R } = 3 0$ seconds, similar to BBR [7]. During these probes, FRCC reduces cwnd to 4 packets for one “max RTT”, a conservative upper bound on the RTT of competing flows. This ensures that the probe lasts long enough for all flows, with potentially different RTprops, to simultaneously observe the drain.

We set max RTT to $^ { \ast } R _ { m a x } +$ max slot delay”, where max slot delay is the maximum of $\mathrm { R T T } - \widehat { R }$ samples in the latest slot. We use $R _ { m a x } = 1 0 0$ ms. This is similar to BBR’s RTT probe duration of (hard-coded) 200 ms [7].

Note, this only works if the RTprop probes occur together. We assume that senders’ clocks are synchronized and launch the probe every 30th second on the clock. This keeps our implementation simple. Today, NTP (network time protocol) makes it relatively easy to get clock synchronization with < 10 millisecond-level accuracy. Note, this accuracy depends on RTprop between NTP servers and senders, and not on the RTprop between senders or between senders and receivers.

Note that we could instead use BBR’s mechanism of launching RTT probes when the $\widehat { R }$ expires (i.e., 10 seconds elapsed since Rb last changed) to implicitly synchronize the RTT probes. In our empirical evaluation, BBR’s RTT probe always synchronize regardless of injected jitter, though we do not have a formal proof for this.

## B.5 Probability of probe collisions

If there are kN slots and N flows probing. The probability of a particular flow not colliding is:

$$
\left( \frac { k N - 1 } { k N } \right) ^ { N - 1 } \to e ^ { - 1 / k } \mathrm { a s } N { \to } \infty
$$

Hence, the probability of a particular flow colliding is bounded by $1 - e ^ { - 1 / \bar { k } }$

## C Proof details

## C.1 Preliminaries

Fluid reference execution. Say flow $f _ { i }$ has congestion window cwnd<sub>i</sub>, round-trip propagation delay $R _ { i }$ . We look at the execution of these choices on a fluid model of the network with link capacity C and infinite buffer.

Under this execution, below we define “reference” state variables: $( 1 )$ “current flow count” (from the point of view flow $i ) \left( N _ { C _ { i } } \right)$ , and (2) “target flow count” $( N _ { T } )$ . Recall, the current flow count is inverse of the fraction of link the flow consumes, and target flow count is based on the contract’s target delay function, i.e., $, N _ { T } { = } { \tt c o n t r a c t { } } _ { \tt F u n c } ( { \tt d e l a y } ) { = } { \tt d e l a y } / { \theta }$

$$
N _ { T } \mathrm { s o l v e s } \sum _ { i } { \frac { \mathrm { c u n d } _ { \mathrm { i } } } { \mathrm { r R T } \mathrm { \bf ~ _ { i } } } } { = } \sum _ { i } { \frac { \mathrm { c u n d } _ { \mathrm { i } } } { N _ { T } \Theta + R _ { i } } } { = } C\tag{C.1}
$$

$$
N _ { C _ { i } } { = } \frac { \sum _ { j } { \bf r t p u t _ { j } } } { { \bf r t p u t _ { i } } } { = } \frac { C } { { \bf r t p u t _ { i } } } \mathrm { , w i t h , r t p u t _ { j } } { = } \frac { \tt c w n d _ { j } } { { \bf r R T } _ { j } }\tag{C.2}
$$

$$
\operatorname { F o r } R _ { i } = R , N _ { T } = \frac { \sum _ { i } \mathbf { c u n d _ { i } } - C R } { C \Theta }\tag{C.3}
$$

We also define $ { \mathrm { ~ \bf ~ \ddot { ~ } r R T T _ { i } ~ } } ^ { \prime \prime } ( = N _ { T } \Theta + R _ { i } )$ and $\mathrm { { \ddot { r } t p u t _ { i } } ^ { \mathrm { { , 3 } } } } \left( = \right.$ cwnd $\mathbf { \Gamma _ { i } } / \mathbf { r R T T _ { i } } )$ as the “reference” RTT and throughput values. Summary of notation. We track four variables: rRT $\mathsf { T } _ { \mathrm { i } } ,$ rtpu $\mathbf { t _ { i } } , N _ { C _ { i } } , N _ { T } \left( \mathrm { T a b l e } \ 2 \right)$

For each of these variables there are: (1) values in the reference execution, and (2) estimates maintained by the FRCC. Further, all these quantities change as rounds progress. We use the following notation to differentiate between these uses.

• Symbols without any annotation or with [r] suffix (e.g., $\mathbf { r R T T _ { i } } \ \mathrm { o r } \ \mathbf { r R T T _ { i } } [ \mathbf { r } ] )$ denote the state variables in round r of the reference execution. We also use symbols without [r] suffix to refer to state after a probe (in addition to at boundaries of rounds).

• Symbols with hats $\widehat { ( \mathbf { e } . \mathbf { g } . , \widehat { \mathbf { r R T T _ { i } } } [ \mathbf { r } ] ) }$ denote the estimates or state variables maintained by FRCC.

• As a shorthand we drop the [r] suffix when clear from context, e.g., we use $\widehat { N _ { C _ { i } } } [ { \bf r } _ { \mathsf { F } } ] = \widehat { N _ { C _ { i } } } [ { \bf r } + 1 ]$ and $\widehat { N _ { C _ { i } } }$ to denote state in the next round and current round respectively.

## C.2 Assumptions

Since our analyses are at the level of rounds, we make several assumptions about the slot-level behavior.

“The purpose of abstraction is not to be vague, but to create a new semantic level in which one can be absolutely precise.” — Edsger Dijkstra

Assumption 1. RTprop probe works. We assume that our RTprop probing mechanism works; i.e., flows can simultaneously drain queues and get an RTT measurement without queueing delays. This may still have errors due to (E1/E2). Note, there is no error due to capacity probes (E3) because FRCC stops any ongoing capacity probes when its time for an RTprop probe.

Assumption 2. Slots align. Slots of flows are the same duration. This is true for ideal link with equal RTprops (§ C.3). On jittery link, slot durations may differ due to differences in the RTTs of the flows. Further, with different propagation delays also slot durations differ. Despite this our analyses yields interesting and empirically valid insights (§ 6.3, § 6.5, § 7).

Assumption 3. Rounds align. Between two cwnd updates of a flow, all other flows have a cwnd update. For the purpose of analysis, we define rounds at the boundaries of such intervals where each flow probes and updates cwnd exactly once. In reality, a flow may probe twice between the probes of another flow, e.g., a flow may probe at the end of one round and at the start of the next round, without other flows updating their cwnds in between. Note, when slot durations are the same, there can be at most two cwnd updates of a flow between other flow’s cwnd updates, as a full round needs to elapse between the first and third cwnd update of a flow, during which all other flows will probe at least once.

Assumption 4. Synchronous updates. (We relax this for § 6.4) All cwnd updates occur synchronously. I.e., in a round, all flows first update their estimates and then use these to update their cwnd. In reality, the cwnd updates may happen sequentially, i.e., one flow probes and updates their cwnd, resulting a new reference state, then another flow estimates the new state, and then updates its cwnd.

Assumption 5. At least one non-colliding cruise before probe. Before every capacity probe, there is at least one cruise measurement that does not collide with a probe of some other flow. This ensures we get an estimate of $\widehat { \mathbf { r } \mathsf { R } \mathsf { T } \mathsf { I } _ { \mathbf { i } } }$ and $\widehat { \mathbf { r } \ t \mathsf { p u t } _ { \mathrm { i } } }$ that is not biased by the probe of other flows (i.e., no impact of (E3)). Note, our design ensures that there is at least one cruise slot before a probe. Further, over a round there will be many cruise slots that do not collide with probe (from the pigeon-hole principle, there are $k N _ { G }$ in steady-state and only $N _ { G }$ flows or probe slots). But all the measurements in the cruise slot before a flow’s probe may collide with other probes, we assume that this does not happen.

Assumption 6. Use alternate cwnd update. Only for Theorem 6.2, we use the alternate update (line 6) instead of the main update (line 7).

Assumption 7. Known RTprop and one-sided error in RTT, throughput. Only for Theorem 6.2, we assume that there is no error due to (E1/E2) in RTprop, i.e., $\forall i , \widehat { R } _ { i } = R _ { i }$ We also assume that the error due to (E1/E2) in RTT and throughput measurements is one-sided, i.e., RTTs only increase due to noise and throughputs only decrease. This does not hold in reality. Fig. 11 shows that RTTs oscillate and thus can be both more or less than the fluid reference. Likewise, if one flow’s throughput drops because of RTT inflation then the other flows’ throughput increases with a closed-loop system.

We believe these assumptions are not needed for Theorem 6.2. We made them historically and hope to remove them. We designed our estimates so that errors vanish with increasing delay and delay variations, and the polarity of the errors has little consequence. For instance, for the capacity estimate, the excess delay is a difference of two potentially erroneous RTT measurements, and we model both positive and negative errors in excess delay. Removing this assumption may change the guidance on design parameter choices. However, empirically, the current design parameters work fine (§ 7).

## C.3 Ideal link

## C.3.1 Bounds on estimates

LEMMA C.1. For an ideal link, with equal propagation delays, when the link is utilized, and there are no cwnd changes, there are no RTT variations due to (E2), i.e., effects of packet interleaving or differences infeedback delay.

Proof. When the link is utilized, every 1/C seconds $( \mathrm { i . e . }$ , a transmission delay), a packet is dequeued by the bottleneck link, due to the ACK-clock, this dequeue triggers an enqueue exactly R seconds later (as all $R _ { i } = R )$ . As a result every $1 / C$ seconds a packet is enqueued and dequeued, and there is no variation in queuing delay or RTT. Note, this is not true when RTprops are different, which is why we see the oscillations in Fig. 10. □

It suffices for us to look at the execution when the link is already utilized, as FRCC ensures that the bottleneck link is utilized exponentially fast. This is because there is at least one flow in the network, and FRCC increases cwnd until, the minimum RTT is 1∗θ more than R. As a result, there is always a queuing delay, and link is utilized. So we can use Lemma C.1 in deriving the state transition function. This derivation then works for states that start with a utilized link.

Due to Lemma C.1, since all RTTs are the same, they are equal to rR $\Gamma \mathsf { T } _ { \dot { \mathbf { \lambda } } }$ , and so our RTT estimates are correct: $\widehat { \mathbf { r } { \mathsf { R } } { \mathsf { T } } { \mathsf { I } } _ { \mathrm { i } } } =$ $\mathbf { r R T T _ { i } } , \widehat { \Delta d _ { i } } = \Delta d _ { i }$ , and ${ \widehat { R _ { i } } } = R _ { i } = R$ (equal RTprops, and draining occurs synchronously (Assumption 1.)).

Further, since we measure throughput over packet-timed RTT the rtput<sup>\</sup> is cwnd/RTT which is same as the rtput =cwnd/rRTT on the fluid reference (as all RTTs are equal to rRTT due to Lemma C.1).

Note, we used the fact that updates are synchronous in computing these bounds, i.e., the estimates are not impacted by other flows’ cwnd updates within the round Assumption 4. (and consequently Assumption 3. and Assumption 2.). We also assumed that probes do not collide and that there is a cruise slot before the probe that did not collide with any probe (Assumption 5.).

As a result, $\widehat { N _ { T _ { i } } } = N _ { T } , \widehat { C } _ { i } = C , \widehat { N _ { C _ { i } } } = N _ { C _ { i } }$ , i.e., there is no error in estimation compared to reference execution.

## C.3.2 Next state, and state transition function

Now, we derive how the state variables evolve over rounds. We re-write the cwnd update equations (§ 5.2) given that the estimates are the same as the reference state, and then consider the reference state after all flows have updated their cwnd. Note, in reality, flows may update their cwnd one by one (but we assume updates are synchronous Assumption 4.).

Reference state after a round is $\left( \operatorname { E q . C . 3 } \right)$

$$
N _ { T } [ \mathbf { r } _ { \mathsf { F } } ] = { \frac { \sum _ { i } \mathbf { c } { \mathsf { w n d } } _ { \mathrm { i } } [ \mathbf { r } _ { \mathsf { F } } ] - C R } { C \Theta } }\tag{C.4}
$$

$$
N _ { C _ { i } } [ \mathbf { r } _ { \mathsf { F } } ] = \frac { \sum _ { i } \mathsf { c w n d } _ { \mathrm { i } } [ \mathbf { r } _ { \mathsf { F } } ] - C R } { C \Theta }\tag{C.5}
$$

Substituting next cwnds, $( \mathrm { i . e . , c w n d _ { i } [ r _ { F } ] = ( 1 - \alpha ) { \cdot } c w n d _ { i } [ r ] + }$ α·target\_cwnd $| _ { \mathbf { i } } ,$ where target\_cwnd $\mathbf { \tau _ { i } } = \mathbf { c w n d _ { i } } { \cdot } N _ { C _ { i } } / N _ { T } )$ , i.e., the alternate cwnd update (line 6) and simplifying:

$$
N _ { C _ { i } } [ \mathbf { r } _ { \mathsf { F } } ] { = } \frac { N _ { C _ { i } } ( ( 1 - \alpha ) N _ { T } + \alpha N _ { G } ) } { ( 1 - \alpha ) N _ { T } + \alpha N _ { C _ { i } } }\tag{C.6}
$$

$$
N _ { T } [ \mathbf { r } _ { \mathsf { F } } ] = ( 1 - \alpha ) N _ { T } + \alpha N _ { G } + \frac { \alpha R } { \theta } \left( \frac { N _ { G } } { N _ { T } } - 1 \right)\tag{C.7}
$$

Note, for the proof on ideal link, we do not need the clamps $( \delta _ { H } , \delta _ { L } )$ . So we just use: target\_cwn $\mathbf { i _ { i } } { = } \mathbf { c u n d _ { i } } { \cdot } N _ { C _ { i } } / N _ { T } .$ . The clamps are needed in the jittery link execution to bound the impact of potentially wrong cwnd updates when estimates have errors. Further, in the simplification, we also substituted $\begin{array} { r } { \sum _ { i = 1 } ^ { N _ { G } } \frac { 1 } { N _ { C _ { i } } } = 1 } \end{array}$ (follows from the definition of $N _ { C _ { i } }$ in Eq. C.2). We get the $N _ { G }$ from $\begin{array} { r } { \sum _ { i = 1 } ^ { N _ { G } } 1 } \end{array}$

## C.3.3 State trajectories (alternate cwnd update line 7)

We now follow these state update equations to see what happens at round large enough (time large enough). This is visualized in Fig. 14.

LEMMA C.2. $N _ { T }  N _ { G }$ exponentially fast (as long as $N _ { T } \Theta > R )$ .

Proof. Rewriting $\mathrm { E q . C . 7 }$ , we get:

$$
{ \frac { N _ { T } [ \mathbf { r } + 1 ] - N _ { G } } { N _ { T } [ \mathbf { r } ] - N _ { G } } } = ( 1 - \alpha ) + \alpha { \frac { - R } { \Theta N _ { T } [ \mathbf { r } ] } }
$$

Based on this equation, if the magnitude of RHS is less than 1 (say $0 < | \mathrm { R H S } | \leq \beta < 1 )$ , then the gap between $N _ { T }$ and $N _ { G }$ decays exponentially fast. Here, |x| is the absolute value (magnitude) of x.

$$
\left| \frac { N _ { T } [ \mathbf { r } + 1 ] - N _ { G } } { N _ { T } [ \mathbf { r } ] - N _ { G } } \right| = \left| ( 1 - \alpha ) + \alpha \frac { - R } { \theta N _ { T } [ \mathbf { r } ] } \right| \le \beta
$$

Substituting $\left| N _ { T } [ \mathbf { r } ] - N _ { G } \right|$ by x[r],

$$
\begin{array} { c } { { x [ \mathbf { r } + 1 ] \leq x [ \mathbf { r } ] \beta } } \\ { { \implies x [ \mathbf { r } + k ] \leq x [ \mathbf { r } ] \beta ^ { k } } } \end{array}
$$

$\Longrightarrow x {  } 0 , \mathrm { o r } N _ { T } {  } N _ { G }$ exponentially fast, as $k \to \infty$

The RHS is average of 1 and a negative number, so it is always less than 1. We just need to show that it is greater than $- 1 . \operatorname { I f } { N _ { T } \theta } > R$ , then RHS $\mathrm { i s } > - 1$ . If we set $\Theta = 2 R$ (we know R from Assumption 1.), then we just need $N _ { T } { > } 1 / 2$

Recall, $N _ { T }$ comes from queueing delay in the reference execution. Also recall that $\widehat { N _ { C _ { i } } } = N _ { C _ { i } } \geq 1 \ ( N _ { C _ { i } } \geq 1 $ from definition of $N _ { C _ { i } }$ in Eq. C.2). Whenever $N _ { T } < 1$ , the cwnd for all flows increases as target $\mathsf { \_ c m n d } = \mathsf { c u n d } \frac { N _ { C _ { i } } } { N _ { T } } = \mathsf { c u n d } \frac { ( \geq 1 ) } { < 1 } > \mathsf { c u n d }$ . As a result, the queueing delay and in-turun $N _ { T }$ increase. Once $N _ { T } > 1 / 2$ , it will not decrease below half, as the distance between $N _ { T }$ and $N _ { G }$ always decreases (from the proof above) and $N _ { G }$ is always ≥ 1. □

## LEMMA C.3. Given $N _ { T } { = } N _ { G } , N _ { C _ { i } } {  } N _ { G }$ exponentially fast.

Proof. Substituting $N _ { T } { = } N _ { G }$ , and $\begin{array} { r } { x [ \mathbf { r } ] = \frac { N _ { G } } { N _ { C _ { i } } [ \mathbf { r } ] } } \end{array}$ in Eq. C.6, we get:

$$
\begin{array} { c } { { \displaystyle \frac { N _ { G } } { x [ { \bf r } + 1 ] } = \frac { N _ { G } } { x [ { \bf r } ] } \frac { N _ { G } } { ( 1 - \alpha ) N _ { G } + \alpha \frac { N _ { G } } { x [ { \bf r } ] } } } } \\ { { \displaystyle \Longrightarrow x [ { \bf r } + 1 ] = ( 1 - \alpha ) x [ { \bf r } ] + \alpha } } \\ { { \displaystyle \Longrightarrow x [ { \bf r } + k ] = ( 1 - \alpha ) ^ { k } x [ { \bf r } ] + ( 1 - ( 1 - \alpha ) ^ { k } ) } } \\ { { \displaystyle \Longrightarrow x  1 , \mathrm { o r } N _ { C _ { i } }  N _ { G } \mathrm { e x p o n e n t i a l l y f a s t } , \mathrm { a s } k  \infty } } \end{array}
$$

## C.3.4 State trajectories (main cwnd update line 6)

While target $\begin{array} { c c l } { . \mathsf { c w n d } _ { \mathrm { i } } } & { = } & { \mathsf { c w n d } _ { \mathrm { i } } \cdot \widehat { N _ { C _ { i } } } / \widehat { N _ { T _ { i } } } } \end{array}$ (line 7) was the alternate target cwnd, our main target cwnd is: target $\mathtt { \_ c u n d _ { i } } = \mathtt { c u n d _ { i } } \cdot ( R _ { i } + \widehat { N _ { C _ { i } } } \Theta ) / ( R _ { i } + \widehat { N _ { T _ { i } } } \Theta )$

This update is more stable/robust than the original one. Specifically, this does not require $N _ { T } \Theta > R$

Under the main target\_cwnd choice , the state variables evolve as (by substituting the new cwnd in Eq. C.4 and Eq. C.5):

$$
N _ { T } [ \mathbf { r } + 1 ] = ( 1 - \alpha ) N _ { T } + \alpha N _ { G }\tag{C.8}
$$

$$
N _ { C _ { i } } [ \mathbf { r } + 1 ] = N _ { C _ { i } } \frac { R + \boldsymbol { \Theta } ( ( 1 - \alpha ) N _ { T } + \alpha N _ { G } ) } { R + \boldsymbol { \Theta } ( ( 1 - \alpha ) N _ { T } + \alpha N _ { C _ { i } } ) }\tag{C.9}
$$

LEMMA C.4. $N _ { T } {  } N _ { G }$ exponentially fast.

Proof. From $N _ { T }$ state update equation $\left( \mathrm { E q . C . 8 } \right)$

$$
\begin{array} { c } { { N _ { T } [ { \bf { r } } + k ] = ( 1 - \alpha ) ^ { k } N _ { T } [ { \bf { r } } ] + ( 1 - ( 1 - \alpha ) ^ { k } ) N _ { G } } } \\ { { \Longrightarrow N _ { T }  N _ { G } \mathrm { e x p o n e n t i a l l y f a s t } , \mathrm { a s } k  \infty } } \end{array}
$$

LEMMA C.5. Given $N _ { T } { = } N _ { G } , N _ { C _ { i } } {  } N _ { G }$ exponentiallyfast.

Proof. In Eq. C.9, substituting $N _ { T } { = } N _ { G } ,$ , and re-writing:

$$
{ \frac { N _ { C _ { i } } [ \mathbf { r } + 1 ] - N _ { G } } { N _ { C _ { i } } - N _ { G } } } = { \frac { R + \Theta ( 1 - \alpha ) N _ { G } } { R + \Theta ( ( 1 - \alpha ) N _ { G } + \alpha N _ { C _ { i } } ) } }
$$

Since $N _ { C _ { i } } \geq 1$ (from the definition of $N _ { C _ { i } } , \mathrm { i . e . , E q . } \ C . 2 )$ , the RHS is $< 1$ , also $\mathrm { R H S } > 0$ (as all quantities are non-negative). Say $0 { < } \mathrm { R H S } \leq \beta { < } 1$ , then:

$$
{ \begin{array} { r l } & { \Longrightarrow { \frac { N _ { C _ { i } } [ \mathbf { r } + 1 ] - N _ { G } } { N _ { C _ { i } } - N _ { G } } } \leq \beta < 1 } \\ & { \Longrightarrow N _ { C _ { i } } [ \mathbf { r } + k ] - N _ { G } \leq ( N _ { C _ { i } } [ \mathbf { r } ] - N _ { G } ) \beta ^ { k } } \\ & { \Longrightarrow N _ { C _ { i } }  N _ { G } { \mathrm { ~ e x p o n e n t i a l l y ~ f a s t } } , \arg k  \infty ( \mathrm { a s } \ \beta ^ { k }  0 ) } \end{array} }
$$

Note, since $\alpha = 1$ , without clamps, FRCC actually converges $N _ { T }$ in 1 round with the main update and $N _ { C _ { i } }$ in 1 round with the alternate update.

## C.4 Jittery link

## C.4.1 Bounds on estimates

We compute bounds on the estimates made by FRCC, assuming each RTT can increase by up to ∆R/2 and throughput can decrease by $\gamma _ { R }$ due to (E1/E2) (Assumption 7.). As a result, the error in a RTT difference measurement is $\pm \Delta R$ (since $( R _ { 1 } \pm \Delta R / 2 ) - ( R _ { 2 } \pm \Delta R / 2 ) = ( R _ { 1 } - R _ { 2 } ) \pm \Delta R )$

In these estimates we do not incorporate impact of (E3). We assume there is a cruise measurement before probe that does not overlap with other probes (Assumption 5.), hence (E3) errors for cruise slot estimates (rtput<sup>\</sup>, rRTTd , Rb) get filtered out by max/min. The theorem statement also assumes probes do not collide so (E3) does not affect capacity estimate.

1. ${ \widehat { R } } = R$ . We have assumed that $\widehat { R }$ is correct (no error) (Assumption 1., Assumption 7.).

2. $\begin{array} { r } { \widehat { \mathbf { r R } \mathsf { T } \mathsf { T } _ { \mathbf { i } } } \in \lbrack \mathbf { r R } \mathsf { T } \mathsf { T } _ { \mathbf { i } } , \mathbf { r R } \mathsf { T } \mathsf { T } _ { \mathbf { i } } + \Delta R / 2 ] . } \end{array}$

3. $\widehat { \mathbf { r t p u t } _ { \mathbf { i } } } \in \left[ \mathbf { r t p u t } _ { \mathbf { i } } / \gamma _ { R } , \mathbf { r t p u t } _ { \mathbf { i } } \right]$ . This implies that $\frac { C } { \tt r t p u t _ { i } } \in$ $\left[ N _ { C _ { i } } , N _ { C _ { i } } \gamma _ { R } \right] \mathrm { a s } C / \mathrm { r t p u t } _ { \mathrm { i } } = N _ { C _ { i } }$ . We will use this later.

$$
4 . \widehat { \Delta d } _ { i } \in [ E _ { i } / ( C + \Delta R ) , E _ { i } / ( C - \Delta R ) ] . \ ( \mathrm { F o r } \widehat { C } _ { i } \operatorname { i n } \widehat { N _ { C _ { i } } } ) .
$$

$$
5 . \widehat { N _ { T _ { i } } } = ( \widehat { \mathbf { r } \mathbf { R } \mathsf { T } \mathsf { T } } _ { \mathrm { i } } - R _ { i } ) / \theta \in [ N _ { T } , N _ { T } + \Delta R / 2 \theta ]
$$

6. Error in current flow count estimate:

$$
\begin{array} { r l } & { \widehat { N _ { C _ { i } } } = \frac { \widehat { C } _ { i } } { \widetilde { \mathbf { r t p u t } _ { \mathrm { i } } } } = \frac { E _ { i } } { \widehat { \Delta d _ { i } } } \frac { 1 } { \widehat { \mathbf { r t p u t } _ { \mathrm { i } } } } = \frac { \gamma \widehat { \mathbf { r t p u t } _ { \mathrm { i } } } \widehat { N _ { T _ { i } } } \mathcal { D } } { E _ { i } / C \pm \Delta R } \frac { 1 } { \widehat { \mathbf { r t p u t } _ { \mathrm { i } } } } } \\ & { \quad \quad = \frac { \widehat { \gamma N _ { T _ { i } } } \mathcal { D } } { \gamma \widehat { \mathbf { r t p u t } _ { \mathrm { i } } } \widehat { N _ { T _ { i } } } \mathcal { D } / C \pm \Delta R } } \end{array}
$$

When D ≥∆R,

$$
= \frac { \widehat { \gamma N _ { T _ { i } } } } { \widehat { \gamma \mathbf { r } \mathbf { t p u t } _ { \mathrm { i } } } \widehat { N _ { T _ { i } } } / C \pm 1 }
$$

Substituting $C / \widehat { \mathbf { r t p u t } _ { \mathrm { i } } }$ derived in step 3:

$$
\widehat { N _ { C _ { i } } } \in \left[ N _ { C _ { i } } \frac { \gamma \widehat { N _ { T _ { i } } } } { \gamma \gamma _ { R } \widehat { N _ { T _ { i } } } + N _ { C _ { i } } } , N _ { C _ { i } } \frac { \gamma \widehat { N _ { T _ { i } } } } { \gamma \widehat { N _ { T _ { i } } } - N _ { C _ { i } } } \right]\tag{C.10}
$$

Note, we used the fact that updates are synchronous in computing these bounds, i.e., the estimates are not impacted by other flows’ cwnd updates within the round Assumption 4. (and consequently Assumption 3. and Assumption 2.).

Note, the upper bound in Eq. C.10 may be very big (e.g., when $N _ { C _ { i } }$ is close to ${ \widehat { \gamma N _ { T _ { i } } } } )$ . The clamps on $\widehat { N _ { C _ { i } } }$ allow us to manage the impact of errors during such situations.

## C.4.2 Next state, state transition function

We re-write the cwnd update equations (using the alternate update line 1, using Assumption 6.) given the errors in estimates, and then consider the stabilized state after all flows have updated their cwnd (Assumption 4.). In reality, not all flows may update their cwnd in a round, and the flows may not make measurements and updates in lock-step.

Consider the next reference state (Eq. C.3). We plug the values of $\mathsf { c u n d } _ { \mathrm { i } } [ \mathbf { r } _ { \mathsf { F } } ]$ from line 1 in Eq. C.4 and Eq. C.5, and simplifying, we get the following state update equations. Note, these equations are in terms of $\widetilde { N _ { C _ { i } } }$ , this term is after the clamps have been applied.

$$
{ N _ { C _ { i } } } [ { \bf { r } } _ { \mathsf { F } } ] = \frac { \sum _ { j } ( \prod _ { k \neq j } { N _ { C _ { k } } \widehat { N _ { T _ { k } } } } ) ( ( 1 - \alpha ) \widehat { N _ { T _ { j } } } + \alpha \widehat { N _ { C _ { j } } } ) } { ( \prod _ { k \neq i } { N _ { C _ { k } } \widehat { N _ { T _ { k } } } } ) ( ( 1 - \alpha ) \widehat { N _ { T _ { i } } } + \alpha \widehat { N _ { C _ { i } } } ) }\tag{C.11}
$$

$$
\begin{array} { l } { { \displaystyle N _ { T } [ { \bf r _ { F } } ] = \frac { R + \Theta N _ { T } } { \Theta } \left( ( 1 - \alpha ) \sum _ { j } \frac { 1 } { N _ { C _ { j } } } + \alpha \sum _ { j } \frac { \widehat { N _ { C _ { j } } } } { N _ { C _ { j } } } \frac { 1 } { \widehat { N _ { T _ { j } } } } \right) - \frac { R } { \Theta } } } \\ { { \displaystyle ~ = \frac { R + \Theta N _ { T } } { \Theta } \left( ( 1 - \alpha ) + \alpha \sum _ { j } \frac { \widehat { N _ { C _ { j } } } } { N _ { C _ { j } } } \frac { 1 } { \widehat { N _ { T _ { j } } } } \right) - \frac { R } { \Theta } } } \end{array} \qquad \mathrm { C . }\tag{12}
$$

We verified our algebraic steps using sympy [32]. To get Eq. C.12, we used $\begin{array} { r } { \sum _ { i = 1 } ^ { N _ { G } } \frac { 1 } { N _ { C _ { i } } } = 1 } \end{array}$ (from the definition of $N _ { C _ { i } }$ , i.e., Eq. C.2). Also observe that if we substitute $\widehat { N _ { T _ { i } } } = N _ { T } ,$ and $\widehat { N _ { C _ { i } } }$ $= N _ { C _ { i } }$ , we get the ideal link equations (Eq. C.6 and Eq. C.7). For two flows, these equations simplify to:

$$
{ \cal N } _ { { \cal C } _ { 1 } } [ { \bf r } _ { \bar { \tau } } ] = 1 + \frac { { \cal N } _ { { \cal C } _ { 1 } } \widehat { { \cal N } _ { T _ { 1 } } } ( ( 1 - \alpha ) \widehat { { \cal N } _ { T _ { 2 } } } + \alpha \widehat { { \cal N } _ { { \cal C } _ { 2 } } } ) } { { \cal N } _ { { \cal C } _ { 2 } } \widehat { { \cal N } _ { T _ { 2 } } } ( ( 1 - \alpha ) \widehat { { \cal N } _ { T _ { 1 } } } + \alpha \widehat { { \cal N } _ { { \cal C } _ { 1 } } } ) }\tag{C.13}
$$

$$
N _ { T } [ \mathbf { r } _ { \mathsf { F } } ] = { \frac { R + \Theta N _ { T } } { \mathsf { \Theta } } } \left( ( 1 - \alpha ) + \alpha \left( { \frac { \widehat { N _ { C _ { 1 } } } } { N _ { C _ { 1 } } \widehat { N _ { T _ { 1 } } } } } + { \frac { \widehat { N _ { C _ { 2 } } } } { N _ { C _ { 2 } } \widehat { N _ { T _ { 2 } } } } } \right) \right)\tag{R}
$$

(C.14)

These equations describe the reference state in the next round as a function of the reference state in the current round and estimates. In the previous section (§ C.4.1), we had derived bounds on estimates relative to the reference state. Using these, we obtain an expressions showing bounds on the reference state in the next round $\langle N _ { C _ { i } } [ { \bf r } _ { \mathsf { F } } ] , N _ { T } [ { \bf r } _ { \mathsf { F } } ] \rangle$ in terms of the reference state in the current round $\langle N _ { C _ { i } } , N _ { T } \rangle$ , and design/network parameters, eliminating all estimates $( \mathrm { e . g . , } \widehat { N _ { C _ { i } } } , \widehat { C } _ { i } , \widehat { \mathrm { r t p u t _ { i } } } , \widehat { \mathrm { r R T T _ { i } } }$ etc.). We do not show these expressions for brevity.

## C.4.3 State trajectories. Lemmas in Theorem 6.2

We encode the transition function into Z3 to prove lemmas about state evolution over rounds. We ask Z3 to find a counterexample to our lemma. A counterexample is an assignment to the variables, i.e., current state $( \langle N _ { C _ { i } } , N _ { T } \rangle )$ design parameters (D, θ) and network parameters (C, R, D, $\gamma _ { R } )$ , for which our lemma evaluates to False. If Z3 outputs UNSAT, i.e., there is no counterexample, then our lemma is True. We also used Z3 to come up with the lemmas to begin with. This is an iterative trial and error process where we ideate lemmas, get potential counterexamples and update the lemmas. We describe this process more in § C.4.4.

We list the lemmas part of Theorem 6.2. We prove these lemmas for the design parameters: $\gamma = 4 , \alpha = 1$ $\delta _ { H } = 1 . 3 , \delta _ { L } = 1 . 2 5$ . Our design works whenever the network parameters satisfy: $\mathcal { D } \geq \Delta R , \theta * N _ { G } > R , \theta > \Delta R / 2 , \gamma _ { R } \leq 2$ Note, $\Theta * N _ { G } > R$ was also needed when analyzing the less stable cwnd update in § 6.2. This was not needed for the more stable cwnd update. We believe this will also not be needed for the jittery link for the more stable cwnd update.

For readability, we use the following substitutions in our lemmas:

$$
\begin{array} { l l l } { { N _ { C _ { i } } ^ { \tt I } = N _ { C _ { i } } [ { \bf r } ] } } & { { \quad \quad } } & { { N _ { C _ { i } } ^ { \tt F } = N _ { C _ { i } } [ { \bf r } + 1 ] } } \\ { { \quad \quad } } & { { \quad } } & { { N _ { C _ { i } } ^ { \tt L B } = \frac { N _ { T } ^ { \tt I B } } { N _ { T } ^ { \tt I B } - 1 } = 6 . 6 / 5 . 6 } } \\ { { \quad \quad } } & { { N _ { T } ^ { \tt I } = N _ { T } [ { \bf r } ] } } & { { \quad \quad } } & { { N _ { T } ^ { \tt I B } = 6 . 6 } } \\ { { \quad \quad } } & { { \quad } } & { { N _ { T } ^ { \tt I B } = 0 . 1 5 } } \\ { { \quad \quad } } & { { \quad } } & { { N _ { T } ^ { \tt I B } = 0 . 3 } } \\ { { \quad \quad } } & { { \quad } } & { { N _ { T } ^ { \tt I B - B A M D } = 1 . 8 } } \\ { { \quad \quad } } & { { \quad } } & { { { \quad \large ( } } } \end{array}
$$

We obtained these non-trivial constants using binary search. We find the most extreme values at which the lemmas continue to hold. $\operatorname { E } . { \mathrm { g } } .$ , if we decrease $N _ { C _ { i } } ^ { \mathsf { U B } }$ from 6.6 to 6.5, Lemma C.6 breaks. Note, these are worst-case performance bounds, i.e., over worst-case jitter patterns. Empirical performance of FRCC is better $\ S 7 .$ . Further, the lemmas also only describe worst-case progress, e.g., N<sub>T</sub> may only show minor progress (σ = 1.01) when it is already close to converging, but it shows major progress when it is far from converging because of asymmetry in our capacity estimate (§ 5.3.1).

Note, these lemmas are for a two flow system $( N _ { G } = 2 )$ with flowsf and $f _ { j } .$ . Since $\begin{array} { r } { N _ { C _ { j } } = \frac { N _ { C _ { i } } } { N _ { C _ { i } } - 1 } } \end{array}$ (from the definition of $N _ { C _ { i } }$ in Eq. C.2, along with $N _ { G } = 2 ) , N _ { C _ { i } }$ represents the state of both the flows, and we state the lemmas only in terms of $N _ { C _ { i } }$ without losing generality. The bounds $N _ { C _ { i } } ^ { \mathsf { L B } }$ and $N _ { C _ { i } } ^ { \mathsf { U B } }$ also satisfy $N _ { C _ { i } } ^ { \mathsf { U B } } = \frac { N _ { C _ { i } } ^ { \mathsf { L B } } } { N _ { C _ { i } } ^ { \mathsf { L B } } - 1 }$ . As a result, $N _ { C _ { i } } \in [ N _ { C _ { i } } ^ { \mathsf { L B } } , N _ { C _ { i } } ^ { \mathsf { U B } } ]$ if and only if $N _ { C _ { j } } \in [ N _ { C _ { i } } ^ { \mathsf { L B } } , N _ { C _ { i } } ^ { \mathsf { U B } } ]$

The lemmas also assume that $N _ { T } ~ > ~ 0$ always. When $N _ { T } < N _ { T } ^ { \mathsf { L B } } = 0 . 1 5$ , Lemma C.7 shows that $N _ { T }$ increases multiplicatively, so as long as we start with $N _ { T } > 0 , N _ { T } > 0$ will keep remaining True. $N _ { T } ~ > ~ 0$ is true whenever the bottleneck queue occupancy is non-zero (this also ensures that the bottleneck link is utilized). It is okay to assume $N _ { T } > 0$ because FRCC increases cwnd whenever $\widehat { N _ { T _ { i } } } < 1$ (because there is always at least one flow in the system). Since $\widehat { N _ { T _ { i } } } \leq N _ { T } + \Delta R / 2 \Theta ( \ S \mathrm { ~ \stackrel { . } { C . } 4 . 1 ) ~ }$ , as long as $\Delta R / 2 6 < 1$ (which is what we are designing $\mathrm { f o r } ) , \widehat { N _ { T _ { i } } }$ will always be < 1, whenever $N _ { T } { \le } 0$ , so FRCC will keep increasing cwnd (multiplicatively), so that $N _ { T } > 0$ happens exponentially fast.

LEMMA C.6 (N<sub>T</sub> and $N _ { C _ { i } }$ bounded). If initial $N _ { T }$ and $N _ { C _ { i } }$ are converged to a bounded range, then they remain converged. $I . e .$

$$
\begin{array} { r l } & { N _ { C _ { i } } ^ { I } \in [ N _ { C _ { i } } ^ { L B } , N _ { C _ { i } } ^ { U B } ] \Longrightarrow N _ { C _ { i } } ^ { F } \in [ N _ { C _ { i } } ^ { L B } , N _ { C _ { i } } ^ { U B } ] a n d , } \\ & { N _ { T } ^ { I } \in [ N _ { T } ^ { L B } , N _ { T } ^ { U B } ] \Longrightarrow N _ { T } ^ { F } \in [ N _ { T } ^ { L B } , N _ { T } ^ { U B } ] } \end{array}
$$

LEMMA C.7 $( N _ { T }$ converges). If initial $N _ { T }$ is outside its bounded range, it converges towards the range exponentially fast without overshooting (e.g., ifit is above the range it does not reduce to a value below the range), $I . e .$

$$
\begin{array} { r l } & { N _ { T } ^ { I } > N _ { T } ^ { U B } \Longrightarrow \left( N _ { T } ^ { F } \leq N _ { T } ^ { I } / \sigma \vee N _ { T } ^ { F } \leq N _ { T } ^ { U B } \right) \wedge N _ { T } ^ { F } \geq N _ { T } ^ { L B } a n d , } \\ & { N _ { T } ^ { I } < N _ { T } ^ { L B } \Longrightarrow \left( N _ { T } ^ { F } \geq N _ { T } ^ { I } \sigma \vee N _ { T } ^ { F } \geq N _ { T } ^ { L B } \right) \wedge N _ { T } ^ { F } \leq N _ { T } ^ { U B } } \end{array}
$$

LEMMA $\mathbf { C } . 8 \left( N _ { C _ { i } } \right.$ converges). Ifeither the initial N<sub>T</sub> or initial $N _ { C _ { i } }$ is not converged, then either both converge or two things happen: (1) at least one of them (one that is not already converged) improves (exponentially fast without overshooting) while (2) neither moves away from the bounded range. $I . e . ,$

$$
\begin{array} { r l } & { \quad \neg ( N _ { C _ { i } } ^ { I } \in [ N _ { C _ { i } } ^ { L B } , N _ { C _ { i } } ^ { U B } ] \wedge N _ { T } ^ { I } \in [ N _ { T } ^ { L B } , N _ { T } ^ { U B } ] ) } \\ & { \Longrightarrow ( N _ { C _ { i } } ^ { F } \in [ N _ { C _ { i } } ^ { L B } , N _ { C _ { i } } ^ { U B } ] \wedge N _ { T } ^ { F } \in [ N _ { T } ^ { L B } , N _ { T } ^ { U B } ] ) } \\ & { \quad \vee ( ( b a d N _ { C _ { i } } i m p r o v e s \vee b a d N _ { T } i m p r o \nu e s ) } \\ & { \quad \wedge N _ { C _ { i } } d o e s n o t d e g r a d e } \\ & { \quad \wedge N _ { T } d o e s n o t d e g r a d e ) } \end{array}
$$

Where “bad $N _ { C _ { i } }$ improves” means that $N _ { C _ { i } }$ is outside its converged range, implies and it moves exponentially fast towards the range without overshooting, i.e.,

$$
\begin{array} { r l } & { N _ { C _ { i } } ^ { \bar { I } } > N _ { C _ { i } } ^ { U B } \land N _ { C _ { i } } ^ { F } \ge N _ { C _ { i } } ^ { L B } \land \left( N _ { C _ { i } } ^ { F } \le N _ { C _ { i } } ^ { \bar { I } } / \sigma \lor N _ { C _ { i } } ^ { F } \le N _ { C _ { i } } ^ { U B } \right) o r , } \\ & { N _ { C _ { j } } ^ { \bar { I } } > N _ { C _ { i } } ^ { U B } \land N _ { C _ { j } } ^ { F } \ge N _ { C _ { i } } ^ { L B } \land \left( N _ { C _ { j } } ^ { F } \le N _ { C _ { j } } ^ { \bar { I } } / \sigma \lor N _ { C _ { j } } ^ { F } \le N _ { C _ { i } } ^ { U B } \right) } \end{array}
$$

“bad $N _ { T }$ improves” means that $N _ { T }$ is outside the [N<sup>LB-BAND</sup><sub>T</sub> , N<sup>UB-BAND</sup><sub>T</sub> ] band, implies and it moves towards it exponentiallyfast without overshooting:

$$
\begin{array} { r l } & { N _ { T } ^ { I } > N _ { T } ^ { U B - B A N D } \wedge N _ { T } ^ { F } \geq N _ { T } ^ { L B - B A N D } \wedge } \\ & { \qquad \quad ( N _ { T } ^ { F } \leq N _ { T } ^ { I } / \sigma \vee N _ { T } ^ { F } \leq N _ { T } ^ { U B - B A N D } ) ~ o r , } \\ & { N _ { T } ^ { I } < N _ { T } ^ { L B - B A N D } \wedge N _ { T } ^ { F } \leq N _ { T } ^ { U B - B A N D } \wedge } \\ & { \qquad \quad ( N _ { T } ^ { F } \geq N _ { T } ^ { I } * \sigma \vee N _ { T } ^ { F } \geq N _ { T } ^ { L B - B A N D } ) } \end{array}
$$

${ } ^ { \ast } N _ { C _ { i } }$ does not degrade” means that $i f N _ { C _ { i } }$ is not converged then it does not move awayfrom its converged range, i.e.,

$$
( N _ { C _ { i } } ^ { I } < N _ { C _ { i } } ^ { L B } \Longrightarrow N _ { C _ { i } } ^ { F } \geq N _ { C _ { i } } ^ { I } ) \land ( N _ { C _ { i } } ^ { I } > N _ { C _ { i } } ^ { U B } \Longrightarrow N _ { C _ { i } } ^ { F } \leq N _ { C _ { i } } ^ { I } )
$$

Similarly, “N<sub>T</sub> does not degrade” means:

$$
( N _ { T } ^ { \bar { I } } { < } N _ { T } ^ { L B } \Longrightarrow N _ { T } ^ { F } { \geq } N _ { T } ^ { \bar { I } } ) \wedge ( N _ { T } ^ { \bar { I } } { > } N _ { T } ^ { \underline { { { U B } } } } \Longrightarrow N _ { T } ^ { F } { \leq } N _ { T } ^ { \bar { I } } )
$$

In “bad $N _ { C _ { i } }$ improves”, you will notice that both the conjunctions use the upper bound. Instead of writing the second conjunction in terms of the lower bound, we write it in terms of $N _ { C _ { j } }$ which refers to the other flow. $\mathrm { I f } \ : N _ { C _ { i } }$ is below its lower bound then $N _ { C _ { j } }$ has to be above the upper bound. This follows from $\begin{array} { r } { N _ { C _ { j } } = \frac { N _ { C _ { i } } } { N _ { C _ { i } } - 1 } } \end{array}$ (from the definition of $N _ { C _ { i } }$ in Eq. C.2, along with $N _ { G } = 2 )$ , and $N _ { C _ { i } } ^ { \mathsf { U B } } = \frac { N _ { C _ { i } } ^ { \mathsf { L B } } } { N _ { C _ { i } } ^ { \mathsf { L B } } - 1 }$ (from the constant values). We wrote it this way because the relative change in $N _ { C _ { i } }$ is higher when $N _ { C _ { i } } { \ge } 1 { \ge } N _ { C _ { i } }$ , (i.e., the flow that is consuming lesser fraction of the link has higher relative change in their fraction after the round updates).

We need the “neither degrades” part to ensure that the $N _ { C _ { i } }$ and N do not oscillate in a way where one of them improves and the other degrades and vice versa without making any progress towards convergence. Similarly, we also need the “one which is not converged improves”, or “bad” in “bad $N _ { T }$ improves”. If we replace “bad $N _ { T }$ improves”, with just ${ } ^ { \left\lceil 4 \right\rceil } N _ { T }$ improves”, we would get ${ } ^ { 6 6 } N _ { T }$ above the $\left[ N _ { T } ^ { \mathsf { L B - B A N D } } , \bar { N } _ { T } ^ { \mathsf { U B - B A N D } } \right]$ band implies it decreases and $N _ { T }$ below the band implies it increases”. This formula is true when $N _ { T }$ is inside the band, and as a result satisfies the post condition of the lemma without forcing $N _ { C _ { i } }$ to ever converge towards its range.

Summary. Going back to Fig. 15, ifN<sup>I</sup> is outside its converged range (top or bottom) then it eventually converges from Lemma C.7. I.e., the system is in the left, center, or right boxes in Fig. 15. If state is in the center box, we are done (i.e., system is in steady-state, it stays that way from Lemma C.6 and we deliver the steady-state performance bounds). Left and right boxes are symmetric (one of $N _ { C _ { i } }$ or $N _ { C _ { j } }$ lies in the right box if the system is in left or right boxes). Without loss of generality, say $N _ { C _ { i } }$ is in the right box. Then from Lemma C.8, if $N _ { C _ { i } }$ does not improve, then $N _ { T }$ must move towards the narrow band if it is outside the band, whenever it is inside the band, $N _ { C _ { i } }$ must improve. $N _ { T }$ can exit the narrow band but not leave its converged range, and the process repeats. $N _ { C _ { i } }$ can never move away from the converged range. The result of these movements is that eventually $N _ { C _ { i } }$ must converge. These movements are shown using blue arrows in Fig. 15.

All the movements are multiplicative without any overshoots, thus asymptotically the system converges to steady-state in logarithmic steps in the total amount of movement. Each step is a round that lasts for $O ( N _ { G } )$ slots, with each slot being 4RTTs, and the total movement is bounded by the steady-state cwnd $= C / N _ { G } * ( R + \Theta N _ { G } ) = { \tt B D P } / N _ { G } + C \Theta N _ { G }$ (this is cwnd FRCC maintains in steady-state on ideal link). Giving a total convergence time of O(N log(BDP)) RTTs.

Note, $N _ { T }$ may enter and exit the band multiple times, these are all hidden in the big-O notation.

## C.4.4 How we come up with the lemmas

Coming up with the lemmas is an iterative process. We start by identifying a region in the state space such that if initial state is in the region, then the final state is in the region. This gives us the shaded region. A rectangular region worked for us. Note, the proof is not tight, the real region could be a different shape. Then we ideate lemmas to describe motions the state makes then it is outside the shaded region. Z3 may prove that the lemma is correct, or give us a counterexample showing how the state moves instead of what our lemma described. Based on this feedback, we update the lemma and iterate.

## D Fluid model analysis (different RTprops and multiple bottlenecks)

Different RTprops. We compute value of biased excess delay from the fluid model as follows. Say in the current state, the RTTs (not RTprops) ofthe two flows are R and ρR (i.e., RTT ratio of ρ), and throughputs are $f C$ and $( 1 - f ) C$ . Consequently, the cwnds of the flows are: cwnd $\mathsf { I } _ { 1 } = \boldsymbol { R } \cdot \boldsymbol { f C } , \mathsf { c w n d } _ { 2 } = \boldsymbol { R } \cdot ( 1 - \boldsymbol { f } ) \boldsymbol { C }$ (using throughput = cwnd/RTT). When flow $f _ { 1 }$ probes, the delay increase seen by the probe ∆d is given by:

$$
\frac { \mathsf { c u n d } _ { 1 } + E } { R + \Delta d } + \frac { \mathsf { c u n d } _ { 2 } } { \rho R + \Delta d } = C\tag{D.1}
$$

I.e., the RTTs of both flows increase by $\Delta d$ and the sum of the throughputs during the probe are equal to C. We substitute the cwnds and solve for ∆d as a function of ρ, R, E (γD), $f ,$ and C. This expression is complicated and we do not show it. But $\Delta d \neq E / C$ . Note, if we substitute $\rho = 1$ in Eq. D.1, then $\Delta d = E / C$ . If $\rho > 1$ (short RTprop flow probes), $\Delta d > E / C$ while $\Delta d < E / C$ , when $\rho < 1$ (long flow probes).

Since ∆d is a complicated expression we not substitute it all the way through to get an updated transition function, instead we solve for the fixed-point indirectly. Specifically, the system is in steady-state when no flow has incentive to change its cwnd, $\mathrm { i . e . , } \widehat { N _ { T _ { i } } } = \widehat { N _ { C _ { i } } }$ . Since flows measure the same queueing delay, $\widehat { N _ { T _ { 1 } } } = \widehat { N _ { T _ { 2 } } }$ Thus, steady-state happens when $\widehat { N _ { C _ { 1 } } } = \widehat { N _ { C _ { 2 } } }$ . We substitute the biased $\Delta d$ in $\widehat { N _ { C } } \mathrm { ~ ( = ~ } \widehat { C } / \widehat { \mathrm { \mathbf { r t p u t } } } = E / ( \widehat { \Delta d \mathrm { \mathbf { r t p u t } } } ) )$ We $\operatorname* { g e t } \widehat { N _ { C _ { i } } }$ as a function of the system state and design/network parameters. Solving $\widehat { N _ { C _ { 1 } } } = \widehat { N _ { C _ { 2 } } }$ , gives us the fixed-point state as a function of design/network parameters. Note, in the fluid model, hats $( \widehat { N _ { C _ { i } } } )$ and non-hat $( N _ { C _ { i } } )$ variables are the same.

Solving $\widehat { N _ { C _ { 1 } } } = \widehat { N _ { C _ { 2 } } }$ requires finding roots of a high degree polynomial, we use numerical methods (secant method in sympy [32]) to approximate the root.

Multi-bottleneck parking lot topology. The setup and computation of the fixed-point is similar to the different RTprop case. We write fluid model equations for each hop in the parking lot. This time, the excess delay, ∆d, when the long flow $( f _ { 0 }$ in Fig. 17) probes is given by:

$$
\frac { \mathsf { c u n d } _ { \Theta } + E } { R _ { 0 } + \Delta d } + \frac { \mathsf { c u n d } _ { 1 } } { R _ { 1 } + \Delta d / \mathsf { h o p s } } = C\tag{D.2}
$$

![](images/0ff9b30691c8b0aff62e952c6301125bc5f5eb167f441852a6dee5ec82e0ace6.jpg)

![](images/f90c0b12b1cde486e865040c8283f03f8de80f0f22dcd5a5d419f064f99b9812.jpg)  
Figure 25: FRCC with more flows.

The main difference is that if before the probe the RTTs of flow $f _ { 0 }$ (long flow) and $f _ { 1 }$ (short flow) were $R _ { 0 }$ and $R _ { 1 }$ , then after the probe the RTTs become $R _ { 0 } + \Delta d$ and $R _ { 1 } + \Delta d _ { / }$ hops respectively. I.e., the increase in the RTT of the short flow is 1/hops times less than the increase in the RTT of the long flow. This is because the RTTs of all the short flow $( f _ { 1 } \mathrm { t o } f _ { h o p s } )$ increases and $f _ { 0 }$ witnesses the sum of the delays over all hops. The delay at each hops is the same (due to symmetry fluid equations for each hop). So the total increase in RTTs of all the short flows matches the increase in RTT of the long flow.

When solving for the fixed-point, $\widehat { N _ { T _ { i } } } = \widehat { N _ { C _ { i } } }$ . Due to the same reason as above, this time, $\widehat { N _ { T _ { 0 } } } = \mathsf { h o p s } \widehat { N _ { T _ { 1 } } }$ . So we solve for $\widehat { N _ { C _ { 0 } } } = \mathsf { h o p s } \widehat { N _ { C _ { 1 } } }$ to determine the fixed-point.

## E Supplementary empirical evaluation

Fig. 26 and Fig. 27 complement Fig. 1 and Fig. 2 to show that BBRv3 and Reno also cause starvation in the scenarios with different propagation delays and jitter.

Impact of upper clamp with higher flow counts. Fig. 25 shows FRCC with more flows. The upper clamp on slot count is $K _ { \operatorname* { m a x } } = 2 0$ , and the dynamic slot count is $k \widehat { N _ { T } }$ , with $k = 2$ With up to 10 flows the upper clamp is not hit and JFI is close to 1. Beyond that there are less than $k N _ { G }$ slots and collisions become more likely creating some unfairness.

Note, since FRCC’s practical convergence speed is slow, to ensure flows reach steady-state, we ran this experiment with RTprop of 10 ms instead of our default of 50 ms (§ 7).

## F Glossary

Table 1 and Table 2 parameter and state variable definitions.

![](images/d6516f348b6a102bb356b757a24ac278e09b46c84fc31914972b041ec726f381.jpg)  
Time (s)

![](images/c45b351fbabc9204802d7c8cf62367c619e67fd86c90588595653161fcbf3ea3.jpg)

![](images/0169377d455f9934434e6c7f175b0b2fa1474e46d00bc60f0e13fa2a891b9ed7.jpg)  
Time (s)

Time (s)  
![](images/5abdb9d737e399a2e77958c6bd5bed0b804ca73cc60becba1eeb07ce03920f04.jpg)

![](images/5f05e0f6577c7cf0fe0990d6e990f4123f54c3ca0cd44c5d997999b46796d0f1.jpg)  
Time (s)

Time (s)  
![](images/f7fe0b5baefda37e4b736abe23dafab2df6e084e484c975e44c96d4e31ebab52.jpg)  
Time (s)  
Figure 26: Flows with round-trip propagation delay (Rtprop or R) of 10, 20 and 30 ms. BBR starves the (blue) flow with lower Rtprop.

![](images/b34cd590d1db7675846d75ca70687a073535bfe44624ecb343323e0e3f941486.jpg)  
Time (s)

![](images/7e5458bcdef90beefd2effa1c7d968ddcfc8484a4275619c03c30a6d827fbf3c.jpg)

![](images/f23a04f3f07bd309cd2b94c1d1bb257123a313e88f143ee8c7caa948ccf3c9db.jpg)

![](images/bc769720601371bd7cec546190c169eafa81d34536c2ee798f46a1e0cd93aad5.jpg)

Time (s)  
![](images/a4e1638b1e28d232d898570f332d3ef7a177976d4f4038e1efa1c68e4c191e2e.jpg)

Time (s)  
![](images/db9fee5191dfa9527968e2093eb6b952bae5efd4145cddf4e05f65a10d47af66.jpg)  
Figure 27: Three flows with $R = 3 2$ ms. The blue flow experiences 32 ms of ACK aggregation. Cubic and Copa starve flows.

<table><tr><td>Symbol</td><td>Unit</td><td>Domain</td><td>Description</td></tr><tr><td colspan="4">Network parameters</td></tr><tr><td>C  ${ \tt B D P }$ </td><td>r</td><td> $\mathbb { R } _ { > 0 }$ </td><td>Link capacity</td></tr><tr><td> $R _ { i } , R$ </td><td>p S</td><td> $\mathbb { R } _ { > 0 }$   $\mathbb { R } _ { > 0 }$ </td><td>Bandwidth delay product Round-trip propagation delay</td></tr><tr><td> $D _ { i } , D$ </td><td>S</td><td></td><td>Maximum network jitter per-packet</td></tr><tr><td> $N _ { G }$ </td><td>u</td><td> $\mathbb { Z } _ { \geq 1 }$ </td><td>Number of flows (ground truth)</td></tr><tr><td> $\Delta R$ </td><td>S</td><td></td><td>Max (additive) error in RTT difference</td></tr><tr><td> $\gamma _ { R }$ </td><td>u</td><td> $\mathbb { R } _ { \geq 1 }$ </td><td>Max (multiplicative) error in Tput</td></tr><tr><td colspan="4">Design parameters</td></tr><tr><td> $\overline { { R _ { m a x } } }$   $\mathcal { D }$ </td><td>S</td><td> $\mathbb { R } _ { > 0 }$ </td><td>Assumption about maximum R</td></tr><tr><td></td><td>S</td><td> $\mathbb { R } _ { > 0 }$ </td><td>Amount of ∆R we want to tolerate</td></tr><tr><td> $\theta$ </td><td>S</td><td> $\mathbb { R } _ { > 0 }$ </td><td>Delay we maintain per flow</td></tr><tr><td> $\gamma$ </td><td>u</td><td> $\mathbb { R } _ { > 1 }$ </td><td>Gain multiplier for probing</td></tr><tr><td> $\alpha$ </td><td>u</td><td> $^ { ( 0 , 1 ] }$ </td><td>cwnd update weight</td></tr><tr><td> $\delta _ { L } , \delta _ { H }$ </td><td>u</td><td> $\mathbb { R } _ { > 1 }$ </td><td>Clamps for cwnd update</td></tr><tr><td> $k$ </td><td>u</td><td> $\mathbb { R } _ { > 1 }$ </td><td>kNτ = Number of slots in a round</td></tr><tr><td> $T _ { P }$ </td><td>S</td><td> $\mathbb { R } _ { > 0 }$ </td><td>Probe duration (= 1 RTT)</td></tr><tr><td> $T _ { R }$ </td><td>S</td><td> $\mathbb { R } _ { > 0 }$ </td><td>Time between RTprop probes (= 30 s)</td></tr></table>

Table 1: Glossary of parameters. For the units: r = rate (i.e., packets/seconds), s = seconds, p = packets, u = unit-less. By default, the domain is $\mathbb { R } _ { \geq 0 }$ . Subscript i denotes quantity seen/maintained by flow i. We drop the subscripts when clear from context.

<table><tr><td>Symbol</td><td>Unit</td><td>Domain</td><td>Description</td></tr><tr><td> $\mathsf { c u n d } _ { \mathrm { i } }$ </td><td>p</td><td> $\overline { { \mathbb { R } _ { \geq 1 } } }$ </td><td>Congestion window size</td></tr><tr><td> $\widehat { C } _ { i }$ </td><td>r</td><td></td><td>Link capacity estimate</td></tr><tr><td> $\widehat { R _ { i } }$ </td><td>S</td><td></td><td>R estimate</td></tr><tr><td> $\widehat { \mathbf { r R T T _ { i } } } , \widehat { \mathbf { r R T T _ { i } } }$ </td><td>S</td><td></td><td>RTT in a round</td></tr><tr><td> $\widehat { \mathbf { r t p u t } _ { \mathrm { i } } , \widehat { \mathbf { r t p u t } _ { \mathrm { i } } } }$ </td><td>r</td><td></td><td>Throughput in a round</td></tr><tr><td> $N _ { T } , N _ { T _ { i } } , \widehat { N _ { T _ { i } } }$ </td><td>u</td><td></td><td>Target flow count</td></tr><tr><td> $N _ { C _ { i } } , \widehat { N _ { C _ { i } } }$ </td><td>u</td><td> $N _ { C _ { i } } \ \geq 1 ,$ </td><td>Current flow count (from the</td></tr><tr><td rowspan="2"> $E _ { i }$ </td><td></td><td> $\widehat { N _ { C _ { i } } } \geq 0$ </td><td>perspective of flow i)</td></tr><tr><td>p</td><td> $\mathbb { R } _ { \geq 1 }$ </td><td>Excess packets sent by probe</td></tr><tr><td> $\Delta d _ { i } , \widehat { \Delta d _ { i } }$ </td><td>S</td><td> $\Delta d _ { i } \geq 0 ,$   $\widehat { \Delta d _ { i } } \in \mathbb { R }$ </td><td>Excess delay due to probe</td></tr></table>

Table 2: Glossary of state variables. We use hats $\widehat { ( \mathbf { r } \mathbf { R } \mathbf { I } \mathbf { I } _ { \mathrm { i } } ) }$ to denote estimates made by FRCC, and no annotation $( \mathbf { r R T T _ { i } } )$ to denote the value of the state variable in the fluid reference execution. We use a suffix of [r] to denote the round number $( \mathrm { e . g . , r R T T _ { i } [ r ] , \widehat { r R T T _ { i } } [ r ] ) }$ . See Table 1 for convention on units, domain, and subscript i.