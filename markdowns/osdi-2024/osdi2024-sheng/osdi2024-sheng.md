![](images/2f4abdcc141bd0ead19b6089ac869f30940460578882a227cb45fd5741cb7a69.jpg)

# Fairness in Serving Large Language Models

Ying Sheng, UC Berkeley and Stanford University; Shiyi Cao, Dacheng Li, Banghua Zhu, and Zhuohan Li, UC Berkeley; Danyang Zhuo, Duke University; Joseph E. Gonzalez and Ion Stoica, UC Berkeley

https://www.usenix.org/conference/osdi24/presentation/sheng

# This paper is included in the Proceedings of the 18th USENIX Symposium on Operating Systems Design and Implementation.

July 10–12, 2024 • Santa Clara, CA, USA

978-1-939133-40-3

Open access to the Proceedings of the 18th USENIX Symposium on Operating Systems Design and Implementation is sponsored by

King Abdullah University of Science and Technology

# Fairness in Serving Large Language Models

Ying Sheng<sup>1,2</sup> Shiyi Cao<sup>1</sup> Dacheng Li<sup>1</sup> Banghua Zhu<sup>1</sup> Zhuohan Li<sup>1</sup> Danyang Zhuo<sup>3</sup> Joseph E. Gonzalez<sup>1</sup> Ion Stoica<sup>1</sup>

<sup>1</sup>UC Berkeley <sup>2</sup>Stanford University <sup>3</sup>Duke University

## Abstract

High-demand LLM inference services (e.g., ChatGPT and BARD) support a wide range of requests from short chat conversations to long document reading. To ensure that all client requests are processed fairly, most major LLM inference services have request rate limits, to ensure that no client can dominate the request queue. However, this rudimentary notion of fairness also results in under-utilization of the resources and poor client experience when there is spare capacity. While there is a rich literature on fair scheduling, serving LLMs presents new challenges due to their unpredictable request lengths and their unique batching characteristics on parallel accelerators. This paper introduces the definition of LLM serving fairness based on a cost function that accounts for the number of input and output tokens processed. To achieve fairness in serving, we propose a novel scheduling algorithm, the Virtual Token Counter (VTC), a fair scheduler based on the continuous batching mechanism. We prove a 2× tight upper bound on the service difference between two backlogged clients, adhering to the requirement of work-conserving. Through extensive experiments, we demonstrate the superior performance of VTC in ensuring fairness, especially in contrast to other baseline methods, which exhibit shortcomings under various conditions. The reproducible code is available at https://github.com/Ying1123/VTC-artifact.

## 1 Introduction

In a very short time, Large Language Models (LLMs), such as ChatGPT-4 Turbo [36], have been integrated into various application domains, e.g., programming assistants, customer support, document search, and chatbots. The core functionality rendered by LLM providers to these applications is serving their requests. In addition to the response accuracy, the request response time is a key metric that determines the quality of service being provided. Furthermore, LLM providers seek to utilize their resources efficiently so they can reduce costs and increase their competitiveness in the market.

Today’s LLM serving systems [20, 24] typically use First-Come-First-Serve (FCFS) to schedule incoming requests. While simple, this scheduling discipline has several drawbacks. One such drawback is the lack of isolation: a client sending a disproportionate number of requests can negatively impact the service of all the other clients sharing the same server (i.e., slow down their requests or even cause timeouts) even when they send very little traffic. In multi-tenant personalized serving (S-LoRA [43], Punica [8]) that uses a dedicated adapter for each user, it is important to ensure fairness among the adapters as well. One solution to address this problem is to limit the incoming load of each client. Many of the existing LLM services do this today by imposing a request-per-minute (RPM) limit [37] for each client.

Unfortunately, RPM can lead to low resource utilization. A client sending requests at a high rate will be restricted even if the system is underutilized. This leads to wasted resources, an undesirable situation given the cost and the scarcity of GPUs. Thus, we want a solution that provides not only isolation (like RPM limit) but also high resource utilization.

This is a common problem in many other domains like networking and operating systems. The solution of choice to achieve both isolation and high resource utilization in those domains has beenfair queueing [30]. Fair queueing ensures that each client will get their “fair share”. In the simplest case, if there are n clients sharing the same resource, the fair share is at least 1/n of the resource, which means that each client gets at least 1/n of the resource. Furthermore, if some clients do not use their share, other clients with more demands can use it, hence leading to higher resource utilization.

In this paper, we apply fair sharing to the domain of LLM serving at the token granularity. We do it at the token rather than request granularity to avoid unfairness due to request heterogeneity. Consider two clients, client A sends requests of 2K tokens each (both input and output), and client B sends requests of 200 tokens each. Serving an equal number of requests for each client would be unfair to client B as her requests consume much fewer resources than client A’s requests. This is similar to networking where fair queuing is typically applied to the bit granularity, rather than packet granularity.

Despite these similarities, we cannot directly use the algorithms developed for networking and operating systems, as LLM serving has several unique characteristics. First, the request output lengths are unknown in advance. In contrast, in networking, the packet lengths are known before the packet is scheduled. Second, the cost of each token can vary. For instance, the cost of processing an input (prompt) token is typically lower than that of an output token, because input token processing is parallelizable. In contrast, the cost of sending a bit or the cost of a CPU time slice are the same irrespective of the workload. Third, the effective capacity of an LLM server (i.e., processing rate expressed in token/sec when the request queue is non-empty) can vary over time. For example, longer input sequences take more memory. This limits the number of batched parallel requests during generation, leading to GPU under-utilization and a lower processing rate. In contrast, the network or CPU capacity is assumed to be fixed.

In this paper, we discuss the factors that need to be considered when defining fairness in the context of LLM serving. We show how different definitions can be incorporated into a configurable service cost function in Section 3. While the cost function can be customized, a simple metric of counting input and output tokens at different prices is extensively used in analysis for the sake of simplicity. We then present a fair scheduling algorithm called Virtual Token Counter (VTC) that can be easily adapted for different service cost functions. At a high level, VTC tracks the services received for each client and will prioritize the ones with the least services received, with a counter lift each time a client is new to the queue. It updates the counters at a token-level granularity on the fly, which addresses the unknown length issue. VTC integrates seamlessly with current LLM serving batching techniques (Section 2.1), and its scheduling mechanism does not depend on the server’s capacity, overcoming the problem of the dynamically fluctuating server capacity. We also provide theoretical bounds of fairness for VTC in Section 4.1. The serving architecture of VTC is illustrated in Figure 1.

In summary, this paper makes the following contributions:

• This is the first work to discuss the fair serving of Large Language Models to the best of our knowledge. We identify its unique challenges and give the definition of LLM serving fairness (Section 3).

• We propose a simple yet effective fair-serving algorithm called VTC. We provide rigorous proofs for VTC on fairness guarantee, which gives fairness bound within 2× of the optimal bound (Section 4).

• We conduct in-depth evaluations on our proposed algorithm VTC. Results confirm that our proposed algorithms are fair and work-conserving (Section 5).

![](images/561c63374a7fe33db212f73988b218c6fe148ab0be9e7507865d86a113e2f214.jpg)  
Figure 1: Serving architecture with Virtual Token Counter (VTC), illustrated with two clients. VTC maintains a queue of requests and keeps track of tokens served for each client. In each iteration of the LLM execution engine, some tokens from some clients are generated. The counters of these clients are correspondingly updated. When the condition of adding new requests is satisfied (e.g. memory is released when some other requests finish), VTC will be invoked to choose the requests to be added. VTC achieves fairness by prioritizing clients with the lowest counter and carefully handling clients leave and rejoin (Section 4.1).

## 2 Background

In this section, we first introduce how an LLM serving system operates. Then we describe existing methods for ensuring fairness in LLM serving.

## 2.1 Large Language Models Serving

LLM serving with a single request First, a request contains information about its arrival time (a), input tokens (x), and its associated client (u). Formally, we represent a request using a three-tuple (a, x, u). The system generates output tokens based on the input tokens. For instance, the input tokens can be an incomplete sentence, and the system generates the rest of the sentence [35].

The generation procedure consists of two stages: the initial prefilling stage, and the decoding stage [39]. Mathematically, x is a sequence of tokens $\left( x _ { 1 } , x _ { 2 } , . . . , x _ { n } \right)$ . In the prefilling stage, the LLM computes the probability of the first new tokens: $P ( x _ { n + 1 } | x _ { 1 } , . . . , x _ { n } )$ . In the decoding stage, the system autoregressively generates a new token. At time $t \left( t \geq 1 \right)$ , the process is written as: $P ( x _ { n + t + 1 } | x _ { 1 } , . . . , x _ { n + t } )$

The decoding stage ends when the LLM generates a special end-of-sentence (EOS) token or the number of generated tokens reaches a pre-defined maximal length.

LLM serving with multiple requests In the online serving scenarios, multiple clients submit requests to the serving system. To process these requests, the system maintains two concurrent streams: A monitoring stream adds requests to a waiting queue; an execution stream selects and executes request(s) from the waiting queue.

Naively, the execution stream can choose to execute requests one by one. However, this is highly GPU inefficient due to various natures of the LLM generation procedure. For instance, the decoding steps must be carried out sequentially where the arithmetic intensity is relatively low in a single step. Contemporary serving systems usually perform batching that executes multiple requests concurrently to maximize the system throughput. The most widely used approach in LLM serving is continuous batching [50]. Algorithm 1 shows the pseudocode for continuous batching.<sup>2</sup> The monitoring stream enqueues requests to a waiting queue. The execution stream performs a check on whether there are finished requests at the end of each decoding step. If there are, the system removes these requests and adds new requests from the queue.

Fairness with continuous batching We can naturally integrate fairness policies into the continuous batching algorithm, by designing a fair select\_new\_requests() function in Algorithm 1. Intuitively, the execution stream should keep track of how much service a particular client has received, and prioritize clients that haven’t received much service in the next selection. We formally define fairness in the LLM serving context in Section 3 and design a method with theoretical guarantee in Section 4.

We adopt a continuous batching scheme in which a request only leaves the batch when it generates an EOS token or reaches the pre-defined maximum number of generated tokens (i.e., no preemption). This paper focuses on integrating fair scheduling with continuous batching, and we leave an investigation on preemption as an orthogonal future work (discussed in Appendix C.3).

Algorithm 1 LLM serving with Continuous batching   
1: Initialize current batch $B  \varnothing ,$ waiting queue $Q  \emptyset$   
2: ▷ with monitoring stream:   
3: while True do   
4: if new request r arrived then   
5: $Q  Q + r$   
6: ▷ with execution stream:   
7: while True do   
8: if can\_add\_new\_request() then   
9: $B _ { n e w } $ select\_new\_requests(Q)   
10: prefill $( B _ { n e w } )$   
11: $B  B + B _ { n e w }$   
12: decode(B)   
13: B ← filter\_finished\_requests(B)

## 2.2 Existing Fairness Approaches

Fairness is a key metric of interest in computer systems that provide service to multiple concurrent clients [5]. A fair LLM serving system should protect clients from a misbehaving client who may try to overload the serving system by submitting too many requests.

RPM Limit Per Client As a common practice of API management (e.x. [37]), specific rate limits are established for each client’s API usage to prevent potential abuse or misuse of the API and ensure equitable access for all clients. This limitation is on the metric request-per-minute (RPM). Once a client reaches the RPM limit, the client is only allowed to submit more requests in the next time window. However, it’s important to note that while these limits are effective in managing resource allocation during periods of high demand, they may not be work-conserving when the number of active clients is low. In such scenarios, the system’s capacity might be underutilized, as the imposed limits prevent the full exploitation of available resources.

Fair Queueing [30] The fairness problem has been extensively studied in the past for traditional compute resources, such as CPU cycles and network bandwidth. Fair queuing and its variants (e.g., Weighted Fair Queuing (WFQ) [11], Selfclocked Fair Queueing [15], and Start-time Fair Queueing (SFQ) [17]) have been proposed to achieve the fair allocation of link bandwidth in packet-switching networks.

In the traditional packet-switching network, a flow $f$ is referred to as a sequence of packets $p _ { f } ^ { 0 } , p _ { f } ^ { 1 } , \ldots p _ { f } ^ { n }$ transmitted by a source. Each packet $p _ { f } ^ { j }$ is of length $l _ { f } ^ { j }$ . A flow is backlogged during the time interval $[ t _ { 1 } , t _ { 2 } )$ if it has one or more outstanding packets waiting in the queue at any time $t \in [ t _ { 1 } , t _ { 2 } )$

All fair queueing algorithms maintain a system virtual time, v(t), which intuitively measures the service received by a continuously backlogged flow in terms of bits forwarded. Each packet, p is associated two tags: Start tag $S ( p )$ and a Finish tag $F ( p ) = S ( p ) + l _ { p }$ . The Start tag (a.k.a. packet’s virtual starting time) is computed based on both the system virtual time and the Finish tag (a.k.a. packet’s virtual finishing time). These algorithms schedule packets in the ascending order of either the Finish or Start tags.

In networking, fairness is simply defined as follows: for any two flows, $f$ and $g ,$ , that are backlogged during time interval $[ t _ { 1 } , t _ { 2 } )$ , we have

$$
\left| W _ { f } ( t _ { 1 } , t _ { 2 } ) - W _ { g } ( t _ { 1 } , t _ { 2 } ) \right| \leq U ( f , g ) ,\tag{1}
$$

where $W _ { f } ( t _ { 1 } , t _ { 2 } )$ and $W _ { g } ( t _ { 1 } , t _ { 2 } )$ denote the service received in bits by flow $f$ and $^ { g , }$ respectively, during interval $[ t _ { 1 } , t _ { 2 } )$ , and $U ( f , g )$ is a function of the properties of flows $f$ and g (e.g., maximum packet length) and the system (e.g., link capacity).

Intuitively, for packets-switching networks, the allocation of a link bandwidth is fair if, for any time interval during which two flows are backlogged, each of these flows receives approximately the same service in terms of the number of bits being forwarded during that interval. A scheduling algorithm is said to be work-conserving if a link always forwards packets when the queue is not empty [23].

There exists a distinct strand of research [3, 6, 47] focusing on the fair scheduling of preemptible tasks (e.g., CPU scheduling). The Completely Fair Scheduler (CFS) [1], implemented in Linux 2.6.23 and applying fair queuing to CPU scheduling, is closely related to our algorithm. In CFS, a “vruntime” is maintained for each task, and the task with the smallest “vruntime” is scheduled next. The tasks can be presented with a small time slice, aiming to maximize overall CPU utilization while also maximizing interactive performance.

## 2.3 Challenges

There are several unique challenges in LLM serving that prevent a direct application of fair-queuing-like algorithms. The first challenge is that the definition of fairness in the context of LLM serving is unexplored, and likely very different than that discussed in fair-queuing literature.

Traditional fairness is defined by measuring the cost of requests, which is usually a fixed value that is easy to estimate in either network or operating systems. For example, in networking, requests correspond to packets, and the cost is usually the number of bits of a packet. However, in LLM generations, how to define the cost of a request is not obvious. The cost per token can vary. Especially, processing an input (prompt) token is typically less expensive than processing an output token, as input tokens are processed in parallel while output tokens must be generated sequentially. Batching the output tokens from different requests can parallelize the fully connected layers but is still slower than processing input tokens for the attention layers.

Additionally, in LLM serving, the server has variable tokenrate capacity, although the memory allocated for a batch is constant. Firstly, even if the request queue is not empty, we are not guaranteed that each batch is full. This is because we need to preserve spaces for future generated tokens, and also because the tokens added to the batch are not at the token but the request granularity. Secondly, the number of tokens processed highly depends on the requests’ arrival patterns because of the continuous batching mechanism (Section 2.1). Furthermore, the capacity depends on the mix between input and output tokens of existing requests. If all requests have long past tokens, then the capacity is likely to be low (See Figure 2). Then there is no way to define a fixed amount of equal share.

The second challenge is the characteristic of unknown output length before finishing a request. This prevents a direct adaptation of classical algorithms like SFQ and Deficit Round Robin (DRR) [45] into the LLM serving. SFQ-style algorithms can provide good bounds in fairness by setting the Start and Finish tags through virtual time, as introduced in Section 2.2. However, computing Start and Finish tags requires knowing the request length in advance. DRR performs round-robin scheduling with a “deficit counter” mechanism to achieve fair scheduling of packets of variable length. In DRR, each client is assigned a specific quantum of service. It tracks the “deficit” of service for each client to ensure fairness over time. During each round, the scheduler allows each client to dispatch as many requests as possible, provided that the total length of these requests does not exceed the sum of the client’s assigned quantum for that round and any accumulated deficit from previous rounds. Without knowing the length in advance, DRR cannot determine how many jobs can be scheduled within the quantum. Compared to CPU scheduling, although exploring adequate preemption is worthwhile in LLM serving, it cannot occur frequently. We need to define service fairness in LLM serving and operate at the granularity of individual tokens when frequent preemption is not possible. Additionally, the Completely Fair Scheduler (CFS) in CPU scheduling does not account for the concurrency of each task. It seeks fairness among individual tasks rather than among streams of tasks that can be executed concurrently.

![](images/24f195f868de5818e3c200c8b807919052263c3850f881b6b755ee158e01e7cc.jpg)  
Figure 2: An illustration of how request length can affect the cost and server capacity in terms of throughput. The visualized length is not precise but for illustration purposes only.

We will give the definition for LLM serving fairness in Section 3 and give a scheduling algorithm to achieve the LLM serving fairness in Section 4. We will outline our algorithm in a basic format for clarity, while details on its general form and integration with existing serving frameworks can be found in Appendix C.1. Although our algorithm is closely related to CFS, we also discuss the adaptation of DRR in Appendix C.2. Further discussions on future work are included in Appendix C.3.

## 3 Definition of Fairness in LLM Serving

In this section, we discuss the cost of a request, and the measurement of the service a client has received (Section 3.1). After defining the measurement of service, we can define fairness among clients in Section 3.2.

<table><tr><td rowspan=1 colspan=1>Notation</td><td rowspan=1 colspan=1>Explanation</td></tr><tr><td rowspan=1 colspan=1> $W _ { f } ( t _ { 1 } , t _ { 2 } )$  $n _ { p }$  $n _ { q }$  $w _ { p }$  $w _ { q }$  $h ( n _ { p } , n _ { q } )$ </td><td rowspan=1 colspan=1>service received by f during interval $[ t _ { 1 } , t _ { 2 } )$ (writeas $W ( t _ { 1 } , t _ { 2 } )$ when f is clear in the context)number of processed input tokensnumber of processed output tokensweight of input tokens in the cost functionweight of output tokens in the cost functioncustomized cost function</td></tr><tr><td rowspan=1 colspan=1> $c _ { i }$  $Q$  $i \in { \mathcal { Q } }$  $L _ { i n p u t }$  $L _ { o u t p u t }$  $M$  $U$ </td><td rowspan=1 colspan=1>virtual token counter for client iwaiting queue of requests to be processed $\exists r \in Q ,$ r is a request from client imaximum number of input tokens in a requestmaximum number of output tokens in a requestmaximum number of tokens that can be fitted in arunning batchinvariant bound: max $\left( w _ { p } \cdot L _ { i n p u t } , w _ { q } \cdot M \right)$ </td></tr></table>

Table 1: The upper half includes notations for service measurement. The lower half includes notations for the VTC algorithm and its analysis. The terms $n _ { p } , n _ { q }$ can refer to either a single request or a single client, depending on the context.

## 3.1 Measurement of Service

In this subsection, we discuss the measurement of the service a client has received. Specifically, we define $W _ { f } ( t _ { 1 } , t _ { 2 } )$ and $W _ { g } \big ( t _ { 1 } , t _ { 2 } \big )$ from Equation (1) in the context of LLM serving. We omit the subscript and write $W ( t _ { 1 } , t _ { 2 } )$ when the client is clear from the context or is irrelevant. The number of processed input and output tokens are denoted as $n _ { p } , n _ { q }$ . Notations that will be introduced and used multiple times in this paper are summarized in Table 1.

Number of tokens A straightforward way to measure the service provided to a client is by summing the number of input tokens that have been processed and the number of output tokens that have been generated so far, i.e., $W ( t _ { 1 } , t _ { 2 } ) =$ $n _ { p } ( t _ { 1 } , t _ { 2 } ) + n _ { q } ( t _ { 1 } , t _ { 2 } )$ during the time window $[ t _ { 1 } , t _ { 2 } )$

Number of FLOPs Alternatively, one can measure the total FLOPs used in each stage, i.e., $W ( t _ { 1 } , t _ { 2 } ) = F L O P _ { i n p u t } ( t _ { 1 } , t _ { 2 } ) +$ $F L O P _ { o u t p u t } ( t _ { 1 } , t _ { 2 } )$ . This can be more precise because it captures the difference among tokens in attention computation, where tokens with longer prefixes require more computation.

However, both of these formulations cannot accurately reflect the actual LLM serving cost: The computation of the tokens at the prefill stage can be parallelized and achieve high GPU utilization. However, at the generation stage, we can only generate tokens one by one, as each token depends on all previous tokens as described in Section 2.1.

Weighted number of tokens To better reflect the actual LLM serving cost, a more accurate measure should capture the difference in costs of the prefilling and generation phases. One simple way to implement this idea is by using a weighted combination of the prefilling (input) tokens and decoding (output) tokens, inspired by the pricing mechanism used in

OpenAI’s $\mathrm { \ A P I ^ { 4 } }$ . Formally, let $w _ { p }$ be the weight of input tokens and $w _ { q }$ be the weight of output tokens. Then, we have $W ( t _ { 1 } , t _ { 2 } ) = \mathbf { \dot { w } } _ { p } \cdot n _ { p } ( t _ { 1 } , t _ { 2 } ) + \mathbf { w } _ { q } \cdot n _ { q } ( t _ { 1 } , t _ { 2 } )$ . Due to its simplicity, we will use this measure extensively in our analysis and evaluation.

Customized, unified representation. The definition of fairness in LLM serving can also be extended to other aspects, such as the weighted number of FLOPs or a more sophisticated method introduced in [31] that uses piecewise linear functions for the number of input and output tokens. Generally, the service can be represented as a function of the number of input and output tokens $( n _ { p } , n _ { q } ,$ , respectively). Let $h ( n _ { p } , n _ { q } )$ be the cost function that is monotonically increasing according to $n _ { p }$ and $n _ { q } .$ . Our method can easily accommodate different h (Section 4.2).

## 3.2 Fairness in LLM Serving

In this paper, we apply fair sharing to the domain of LLM serving to provide performance isolation across multiple clients sharing the same LLM server. In particular, we employ the classic formulation of max-min fairness [5], which computes afair share for the clients sharing a given server. In a nutshell, given the metric of service fairness, if a client sends requests at no more than its fair share, all its requests are served. In contrast, if a client sends requests at more than its fair share, its excess requests will be delayed or even dropped. As a result, a misbehaving client cannot deny the service to other clients, no matter how many requests it sends. To achieve maxmin fairness, an idealized serving system follows desirable properties as below:

1. Backlogged clients Any two clients $f , g$ that are continuously backlogged during a given time interval $[ t _ { 1 } , t _ { 2 } )$ should receive the same service during this interval, i.e. $W _ { f } ( t _ { 1 } , t _ { 2 } ) = W _ { g } ( t _ { 1 } , t _ { 2 } )$

2. Non-backlogged clients Client f that is continuously backlogged during time interval $[ t _ { 1 } , t _ { 2 } )$ should not receive less service than another client, g, that is not continuously backlogged during the same time interval, i.e., $W _ { f } ( t _ { 1 } , t _ { 2 } ) \geq W _ { g } ( t _ { 1 } , t _ { 2 } )$ .

3. Work-conservation As long as there are requests in the queue, the server should not be idle.

The first property means that two clients sending requests at more than their fair share will get the same service, regardless of the discrepancy between their sending rates. The second property says that a client sending requests at a higher rate will not get less service than a client sending at a lower rate. Basically, the first two properties say that a misbehaving client is contained (i.e., doesn’t receive more service than other backlogged clients), and not punished (i.e., doesn’t receive less service than other non-backlogged clients). Finally, the work conserving property aims to maximize the utilization, addressing a key weakness of the RPM-based solutions.

The three properties above assume an idealized fair serving system. A practical system will approximate these properties. In general, the best we can achieve is deriving bounds that are independent of the length of the time interval, $\mathrm { e . g . }$ , in the first property, the difference between $W _ { f } ( t _ { 1 } , t _ { 2 } )$ and $W _ { g } \big ( t _ { 1 } , t _ { 2 } \big )$ is bounded by a value that is independent of $t _ { 2 } - t _ { 1 }$ . We give the formal guarantees provided by our method in Section 4.1.

## 4 Achieving Fairness

In this section, we present our algorithm VTC with proved fairness properties in Section 4.1, and show its generalization for customized service measurement in Section 4.2. Variants of VTC, including weighted VTC and VTC with length prediction, are introduced in Section 4.3 and Section 4.4.

## 4.1 Virtual Token Counter (VTC)

Based on insights from prior discussions, we’ve identified key challenges inherent in large language model (LLM) serving that hinder direct adaptation of existing algorithms to deliver approximately fair LLM service. We then propose the Virtual Token Counter (VTC), a mechanism for achieving fair sharing in LLM Serving (Algorithm 2). To quantify the service received by a client we use the weighted number of tokens metric, as described in Section 3.1. We discuss the generalization to other metrics in Section 4.2.

Intuitively, VTC tracks the services received for each client and will prioritize the ones with the least services received, with a counter lift each time a client is new to the queue. The counter lift is needed to fill the gap created by a low load period of the client, so that it will not be unfairly served more in the future. In other words, the credits for a client are utilized immediately and cannot be carried over or accumulated. The virtual counters are updated each time a new token is generated, which can reflect the services received instantly. This operates at the token-level granularity, and thus addresses the unknown length issue. VTC can be easily integrated into the continuous batching mechanism, and its scheduling mechanism does not depend on the server’s capacity, overcoming the problem of variable token-rate capacity.

Algorithm 2 shows how VTC can be implemented in the continuous batching framework described in Section 2.1. A more general integration for VTC is described in $\mathsf { A p - }$ pendix C.1. It maintains a virtual counter for each client, denoted as {c }. The counters are initialized as 0 (line 2). The program runs with two parallel streams.

The monitoring stream listens to the incoming requests, described in lines 5-14. The new request will be added to the waiting queue Q immediately. If the new request is the only request in Q for its sender client, a counter lift (lines 8-13)

Algorithm 2 Virtual Token Counter (VTC)   
Input: request trace, input token weight $w _ { p } ,$ output token   
weight $w _ { q } ,$ upper bound from Equation (2) denoted as U.   
1: let current batch $B \gets \emptyset$   
2: let $c _ { i } \gets 0$ for all client i   
3: let Q denote the waiting queue, which is dynamically   
changing.   
4: ▷ with monitoring stream:   
5: while True do   
6: if new request r from client u arrived then   
7: if not $\exists r ^ { \prime } \in Q , c l i e n t ( r ^ { \prime } ) = u$ then   
8: if $Q = \emptyset$ then   
9: let $l \gets$ the last client left $Q$   
10: $c _ { u } \gets \operatorname* { m a x } \{ c _ { u } , c _ { l } \}$   
11: else   
12: $P \gets \{ i | \exists r ^ { \prime } \in Q , c l i e n t ( r ^ { \prime } ) = i \}$   
13: $c _ { u } \gets \operatorname* { m a x } \{ c _ { u } , \operatorname* { m i n } \{ c _ { i } | i \in P \} \}$   
14: $Q  Q + r$   
15: ▷ with execution stream:   
16: while True do   
17: if can\_add\_new\_request() then   
18: $B _ { n e w }  0$   
19: while True do   
20: let $k \gets \arg \operatorname* { m i n } _ { i \in \{ c l i e n t ( r ) | r \in Q \} } c _ { i }$   
21: let r be the earliest request in $Q$ from k.   
22: if r cannot fit in the memory then   
23: Break   
24: $c _ { k } \gets c _ { k } + w _ { p } \cdot i n p u t \_ l e n g t h ( r )$   
25: $B _ { n e w }  B _ { n e w } + r$   
26: $Q  Q - r$   
27: forward\_prefill $B _ { n e w } )$   
28: $B  B + B _ { n e w }$   
29: forward\_decode(B)   
30: $c _ { i }  c _ { i } + w _ { q } \cdot | \{ r | c l i e n t ( r ) = i , r \in B \} |$   
31: B ← filter\_finished\_requests(B)

will happen. Because this client could have been underloaded before, its counter could be smaller than the other active counters. However, since the credits cannot be carried over, we need to lift it to the same level as other active counters, thus maintaining fairness among this client and others. Lines 9-10 address the scenario where the entire system was in an idle state. We do not reset all the counters to avoid nullifying a previously accumulated deficit upon a system restart.

The execution stream is the control loop of an execution engine that implements continuous batching. Line 17 controls the frequency of adding a minibatch $B _ { n e w }$ of new requests into the running batch B. Commonly, the server will add a new minibatch after several decoding steps. The minibatch $B _ { n e w }$ is constructed by iteratively selecting the request from the client with the smallest virtual counter (lines 20-26). The counters will be updated when adding new requests according to the service invoked by the input tokens (line 24). After each decoding step (line 29), $\left\{ c _ { i } \right\}$ will be updated immediately according to the service invoked by the newly generated output tokens (line 30).

The VTC algorithm is (mostly) work-conserving because it only manipulates the dispatch order and does not reject a request if it can fit in the batch.

## 4.1.1 Fairness for backlogged clients in VTC

In this subsection, we provide the theoretical guarantee for fairness among overloaded clients in VTC. More precisely, the overload of a client is reflected by its backlog, which can be formally defined as follows. Intuitively, a client being backlogged means its requests are queued up.

Definition 4.1 (Backlog). A client f is backlogged during time interval $[ t _ { 1 } , t _ { 2 } )$ , if at any time $t \in [ t _ { 1 } , t _ { 2 } ) ,$ f has a request that is waiting in the queue.

We adapt the traditional definition of fairness for backlogged clients in the network to our scenario. The following definition formally defined the item 1 introduced in Section 3.2, that for any interval, and any two continuously backlogged clients during the time interval, the difference of their received service should be bounded by a value that is independent of the interval length.

Definition 4.2 (Fairness adapted from [16]). Let $W _ { f } ( t _ { 1 } , t _ { 2 } )$ be the aggregated service received by client f in the interval $[ t _ { 1 } , t _ { 2 } )$ . A schedule is fair w.r.t. $\delta ,$ if for any clients $f$ and $^ { g , }$ for all intervals $\left[ t _ { 1 } , t _ { 2 } \right)$ in which clients $f$ and $g$ are backlogged, we have $| W _ { f } ( t _ { 1 } , t _ { 2 } ) - W _ { g } ( t _ { 1 } , t _ { 2 } ) | \le \delta$

In the rest of the paper, as in Algorithm 2, we let $Q$ denote the set of requests in the waiting queue. We abuse the notation of $i \in Q$ for a client i to indicate there exists $r \in { \cal Q }$ , such that r is a request from client i. Let $L _ { i n p u t }$ and $L _ { o u t p u t }$ be the maximum number of input and output tokens in a request. Let M be the maximum number of tokens that can be fitted in a running batch. Lemma 4.3 reflects the core design of Algorithm 2, that the virtual counters for active clients are chasing each other to ensure their maximum difference is bounded. The missing proof for Lemma 4.3 and all following theorems are in Appendix A.

Lemma 4.3. The following invariant holds at any time in Algorithm 2 when $Q \neq \emptyset .$

$$
\operatorname* { m a x } _ { i \in Q } c _ { i } - \operatorname* { m i n } _ { i \in Q } c _ { i } \leq \operatorname* { m a x } \big ( w _ { p } \cdot L _ { i n p u t } , w _ { q } \cdot M \big )\tag{2}
$$

We then introduce our main theorem which provides a bound for Definition 4.2.

Theorem 4.4 (Fairness for overloaded clients). For any clients f and g,for any time interval $[ t _ { 1 } , t _ { 2 } )$ in which f and $g$

are backlogged, Algorithm 2 guarantees $5$

$$
\begin{array} { r } { | W _ { f } ( t _ { 1 } , t _ { 2 } ) - W _ { g } ( t _ { 1 } , t _ { 2 } ) | \le 2 \operatorname* { m a x } ( w _ { p } \cdot L _ { i n p u t } , w _ { q } \cdot M ) . } \end{array}
$$

Proof. For any $f ,$ if f is backlogged during time $t _ { 1 }$ to t<sub>2</sub>, we have $W _ { f } ( t _ { 1 } , t _ { 2 } ) = c _ { f } ^ { ( t _ { 2 } ) } - c _ { f } ^ { ( t _ { 1 } ) }$ . This is because the line 7 will not be reached for client $\bar { \boldsymbol { f } }$ during $t _ { 1 }$ to t<sub>2</sub>, and the $c _ { f }$ keeps increasing during $t _ { 1 }$ to $t _ { 2 }$ by adding $w _ { p }$ product the number of served input tokens and $w _ { q }$ product the number of served output tokens. By Lemma 4.3, from Equation (2), we have

$$
\begin{array} { r l } & { | W _ { f } ( t _ { 1 } , t _ { 2 } ) - W _ { g } ( t _ { 1 } , t _ { 2 } ) | \leq | c _ { f } ^ { ( t _ { 1 } ) } - c _ { g } ^ { ( t _ { 1 } ) } | + | c _ { f } ^ { ( t _ { 2 } ) } - c _ { g } ^ { ( t _ { 2 } ) } | } \\ & { \qquad \leq 2 \operatorname* { m a x } ( w _ { p } \cdot L _ { i n p u t } , w _ { q } \cdot M ) } \end{array}
$$

Remark 4.5. An empirical illustration of this theorem can be found in Figure 3a, where the difference between services received by backlogged clients is bounded, regardless of how long they have been backlogged.

Remark 4.6. Line 13 can be modified to take any value between min $\{ c _ { i } | \exists r ^ { \prime } \in Q , c l i e n t ( r ^ { \prime } ) = i \}$ and max $\{ c _ { i } | \exists r ^ { \prime } \in$ $Q , c l i e n t ( r ^ { \prime } ) = i \}$ . The proof of Theorem 4.4 should still hold. Remark 4.7. To tighten the bound in Theorem 4.4, we can restrict the memory usage for each client in the running batch. This might compromise the work-conserving property, as we will demonstrate in Theorem 4.8. Therefore, there is a tradeoff between achieving a better fairness bound and maintaining work conservation. Heuristically, predicting the request length in advance could result in a smaller discrepancy, as detailed in Section 4.4. Additionally, preemption is another method to achieve smaller differences, discussed in Appendix C.3.

We also prove in the next theorem that the bound in Theorem 4.4 is tight within a factor of 2 for a family of workconserving schedulers. We say a scheduler is work-conserving if it stops adding requests to a partially-filled minibatch (line 22 in Algorithm 2) only when it runs out of memory<sup>6</sup> but not for fairness reasons.

Theorem 4.8. For any work-conserving schedule without preemption, there exists some query arrival sequence such thatfor client $f , g$ and a time period $t _ { 1 } , t _ { 2 } ,$ , such that

$$
| W _ { f } ( t _ { 1 } , t _ { 2 } ) - W _ { g } ( t _ { 1 } , t _ { 2 } ) | \geq w _ { q } \cdot M ,
$$

where clients $f , g$ are backlogged during the time $[ t _ { 1 } , t _ { 2 } )$

As we mentioned before, output tokens are more expensive than input tokens, so normally we have $w _ { q } > w _ { p }$ . Therefore the right-hand side of the inequality in Theorem 4.4 is $2 w _ { q } \cdot M$ which is $2 \times$ of the lower bound in Theorem 4.8.

## 4.1.2 Fairness for non-backlogged clients in VTC

In this subsection, we discuss item 2 in Section 3.2. A back logged client will not receive less service than another client. This can be reflected in the following theorem.

Theorem 4.9. If a client f is backlogged during time interval $[ t _ { 1 } , t _ { 2 } )$ , for any client g, there is

$$
W _ { f } ( t _ { 1 } , t _ { 2 } ) \geq W _ { g } ( t _ { 1 } , t _ { 2 } ) - 4 U .
$$

Here U is the upper boundfrom Equation (2).

In addition to that, clients who send requests constantly less than their share should have their requests serviced nearly instantly. This property intuitively can be implied by the first item in Section 3.2, as if a low-rate client cannot be served on time, it becomes backlogged, which requires the same level of service with backlogged clients. We formally prove this property to offer a fairness assurance for clients who are not overloaded. This intuitively acts as a safeguard against misbehaving clients [10].

We start with Definition 4.10 and Theorem 4.11 discussing the aspect of latency bounds. Intuitively, if a client is not backlogged and has no requests running, the next request from it will be processed within a latency bound that is independent of the request rate of other clients.

Definition 4.10. Assume there are n active clients during $[ t _ { 1 } ,$ $t _ { 2 } )$ , and the server capacity at time $t \in [ t _ { 1 } , t _ { 2 } )$ is defined as $S ( t )$ , where

$$
\int _ { t _ { 1 } } ^ { t _ { 2 } } S ( t ) d t = \sum _ { i = 1 } ^ { n } W _ { i } ( t _ { 1 } , t _ { 2 } )
$$

Because the server capacity is always positive and bounded, there exists $a , b \in \mathbf { R } ^ { + }$ such that ∀ $\mathfrak { t } , a < S ( t ) \le b$

Theorem 4.11. Let $A ( r )$ and $D ( r )$ denote the arrival time and dispatch time $o f a$ request r. Assume there are in total n clients, $\forall t _ { 1 } , t _ { 2 } ,$ , ifat t<sub>1</sub>, a clientfis not backlogged and has no requests in the running batch, then the next request r<sub>f</sub> with $t _ { 1 } < A ( r _ { f } ) < t _ { 2 }$ will have its response time bounded:

$$
D ( r _ { f } ) - A ( r _ { f } ) \leq 2 \cdot ( n - 1 ) \cdot { \frac { \operatorname* { m a x } \bigl ( w _ { p } \cdot L _ { i n p u t } , w _ { q } \cdot M \bigr ) } { a } }\tag{3}
$$

Here a is the lower bound ofthe capacity in Definition 4.10.

Remark 4.12. The bound in Theorem 4.11 is irrelevant to the request rate of others, giving an upper bound for latency against ill-behavior clients.

The above is about one request not getting delayed. The following theorem shows that during time period $[ t _ { 1 } , t _ { 2 } )$ , if there are n active clients sending requests, and client $f$ is sending requests with a rate constantly less than $1 / n$ of the server’s capacity (with some constant gap), client f should have all its requests been served.

Theorem 4.13. (Fairness for non-overloaded clients) For any time interval $[ t _ { 1 } , t _ { 2 } )$ , we claim thefollowing.

Assume a client f is not backlogged at time t andfor any time interval $[ t , t _ { 2 } ) , t _ { 1 } \leq t < t _ { 2 }$ , f has requested services less than $\frac { T ( t , t _ { 2 } ) } { n ( t , t _ { 2 } ) } - 5 U$ , where $T ( t , t _ { 2 } )$ is the total services received for all clients during the interval $\left[ t , t _ { 2 } \right)$ , n(t,t ) is the number ofclients that have requested services during the interval, and U is the upper boundfrom Equation (2).

Then, all ofthe services requestedfrom f during the interval $[ t _ { 1 } , t _ { 2 } )$ will be dispatched.

## 4.2 Adapt to Different Fairness Criteria

Algorithm 2 is designed for fairness with the service function $W ( t _ { 1 } , t _ { 2 } )$ as a linear combination of the number of processed input tokens and the number of generated tokens. For a different definition of $W ( t _ { 1 } , t _ { 2 } )$ , Algorithm 2 can be easily modified to update the counter according to the other definitions described in Section 3.1.

Assume we aim for fairness using $\begin{array} { r } { \sum _ { r } h ( n _ { p } ^ { r } , n _ { q } ^ { r } ) } \end{array}$ as the metric of service, where h is a specific function. In this context, r indexes the served requests, and $n _ { p } ^ { r } , n _ { q } ^ { r }$ represent the number of input and output tokens served for request r, respectively. Line 24 will be changed to

$$
c _ { k }  c _ { k } + h ( n _ { p } ^ { r } , 0 ) .
$$

Line 30 will be changed to

$$
c _ { i }  c _ { i } + \sum _ { \substack { r | c l i e n t ( r ) = i , r \in B } } ( h ( n _ { p } ^ { r } , n _ { q } ^ { r } ) - h ( n _ { p } ^ { r } , n _ { q } ^ { r } - 1 ) ) .
$$

The fairness bound will also be changed according to $h ( \cdot , \cdot )$ Under the assumption that output tokens are more expensive than input tokens, the bound will become the maximum value of aggregated $h ( \cdot , \cdot )$ for a set of requests that can be fitted in one running batch. Algorithm 4 in Appendix C.1 is the pseudocode of a general VTC framework.

## 4.3 Weighted VTC

VTC can be applied when clients have tiers. Similar to weighted fair queuing, clients can have different weights to represent their priority in service. If a client f has a weight $w _ { 1 }$ , that is twice the weight $w _ { 2 }$ of client $^ { g , }$ client $f$ is expected to receive twice the service than client $g .$ When they are continuously backlogged during the interval $[ t _ { 1 } , t _ { 2 } )$ , we want $\boxed { \frac { W _ { f } ( t _ { 1 } , t _ { 2 } ) } { w _ { 1 } } - \dot { \frac { W _ { g } ( t _ { 1 } , t _ { 2 } ) } { w _ { 2 } } } }$ to be bounded instead of $\left| W _ { f } ( t _ { 1 } , t _ { 2 } ) - W _ { g } ( t _ { 1 } , t _ { 2 } ) \right|$

Weighted VTC can be easily implemented by modifying the lines that update the virtual tokens. For example, the line 22 in Algorithm 4 will be changed to

$$
c _ { i }  c _ { i } + \frac { \sum _ { r | c l i e n t ( r ) = i } ( h ( n _ { p } ^ { r } , n _ { q } ^ { r } ) - h ( n _ { p } ^ { r ( o l d ) } , n _ { q } ^ { r ( o l d ) } ) ) } { w _ { i } } .
$$

Here c is the virtual counter of client i, and w is its corresponding weight.

## 4.4 VTC with Length Prediction

As mentioned in Remark 4.7, using VTC with length pre diction can heuristically reduce the service discrepancy. In standard VTC, the counters only reflect served tokens. Tokens generated in the future can only be passively added to the counter. This results in a large service discrepancy because requests are overly added due to underestimation of their costs at the time of prompting, leading to the forced serving of over-compensated output tokens. Incorporating a prediction mechanism can help reduce this variance.

The theoretical worst-case scenario won’t change, according to the lower bound proved in Theorem 4.8. But practically, the average-case service discrepancy could be smaller.

The modified pseudocode of VTC with length prediction is described in Algorithm 3 in Appendix B.3. Intuitively, when a request r is selected, the cost associated with the predicted number of output tokens is immediately added to the virtual counter of the client sending the request. During the actual decoding process, adjustments are made to the virtual counter based on the actual number of output tokens produced. If the actual number of tokens exceeds the prediction, the virtual counter is increased accordingly. Conversely, if fewer tokens are generated than predicted when finished, the virtual counter is reduced. The effectiveness of the length predictor is contingent upon both the workload and the accuracy of predictions, as demonstrated in our evaluations.

## 5 Evaluations

In this section, we evaluate VTC against other alternatives under different workloads. The results confirm the fairness properties introduced in Section 3 of VTC, and show that all other alternatives will fail in at least one workload.

## 5.1 Setup

Implementation We implement our VTC and other baseline schedulers in S-LoRA [43], a system that serves a large amount of LoRA adapters concurrently. Its backbone is a general serving system adapted from LightLLM [29]. It includes the implementation of continuous batching [50] and PagedAttention [24]<sup>7</sup>. Our VTC scheduler is built on top of those two techniques. Our implementation is elegant and can be implemented as a thin layer on top of the existing scheduler, it contains only about 100 lines of code on top of S-LoRA. The simplicity demonstrates its wide applicability. Fairness can be considered among general clients, and our experiments are done in this way. But we would like to note that fairness also could be taken into consideration among adapters, especially under the scenario of personalization that uses one adapter per customer, which originally motivated this paper.

Baselines In this section, we benchmark VTC and the baselines as below:

• First Come First Serve (FCFS): In the First-Come-First-Serve method, requests are handled strictly in the order they are received, irrespective of the requesting client. This is the default scheduling strategy in many prevalent LLM serving systems, including vLLM [24] and Huggingface TGI [20].

• Request per minute (RPM): This method limits the maximum number of requests that a client can make to the server within a one-minute timeframe. The definition of service corresponds to Section 3. When a client exceeds this limit, subsequent requests are blocked until the limit resets at the start of the next minute.

• Least Counter First (LCF): This is a variant of VTC without the counter lift component. Each client will maintain a counter for the service it received so far. The request from the client with the smallest counter will be scheduled each time.

We also benchmark the VTC with length predictions as described below:

• VTC (predict): This variant of VTC, detailed in Algorithm 3, utilizes the average output length of the last five requests from each client to predict the output length.

• VTC (oracle): This variant employs a hypothetical output length predictor that achieves 100% accuracy.

Synthetic Workload We run Llama-2-7b on A10G (24GB), using the memory pool for the KV cache with size 10000<sup>8</sup>. We use various workloads to demonstrate different aspects of fairness, and compare VTC with other baselines. The detailed results are in Section 5.2. We start with synthetic workloads to give a clear message for fairness properties.

Real Workload To validate the effectiveness of VTC in more complex real-world scenarios, we also experiment with VTC and other baselines under workloads constructed from the trace log of LMSYS Chatbot Arena [52, 53], which is an LLM serving platform for real-world clients.

Ablation Study In the ablation study, to evaluate the impact of different memory pool sizes and request lengths on the scheduling fairness, we run Llama-2-13b on A100 (80GB) with a memory pool of size 35000 and 65000 respectively. For each memory pool size, we evaluate the absolute difference in the accumulated service of two clients.

Metrics We apply the weighted number of tokens described in Section 3.1 as the measurement of services in our evaluation. Following OpenAI pricing, we set $w _ { p } = 1$ and $w _ { q } = 2$

• The service received by client i at time t is measured as $W _ { i } ( t - T , t + T )$ for a certain T.

• The absolute difference in service between clients is quantified based on accumulated services, represented as $\mathrm { m a x } _ { i , j } \left| W _ { i } ( 0 , t ) - W _ { j } ( 0 , t ) \right|$ |.

• The response time of client i at time t is measured as the average first token latency of the requests sent by client i during the time window $\left[ t - T , t + T \right]$

In all settings, we set $T = 3 0$ seconds.

We employ service difference as a quantitative metric to assess the deviation from ideal fairness. A smaller difference in service indicates more equitable scheduling. Formally, the service difference between two clients is defined as the minimum of two values: the difference between their received services, and the difference between the lower service and its corresponding request rate. For example, consider two clients that received services $s _ { 1 }$ and $s _ { 2 } .$ , such that $s _ { 1 } \leq s _ { 2 }$ , and let r<sub>1</sub> denote the request rate sent from the first client. Then the service difference is defined as min $\left( s _ { 2 } - s _ { 1 } , \left| \boldsymbol { r } _ { 1 } - \boldsymbol { s } _ { 1 } \right| \right)$ ).

VTC Variants The experiments for weighted VTC are presented in Appendix B.1, demonstrating its capability to serve clients with varying priorities. To illustrate the versatility of the service function beyond the linear model used in our primary analysis, we evaluate a profiled service cost function in Appendix B.2, which is a quadratic function. Additional experiments on VTC with length prediction are detailed in Appendix B.3.

## 5.2 Results on Synthetic Workloads

We design a set of experiments to visualize the fairness properties of VTC. We start with synthetic traces to show plots reflecting the ideal case’s fairness. We experiment from the simplest setting, where clients send requests following a uniform distribution with the same input and output length, to complex settings, where requests arrive stochastically, with various input and output lengths.

Constant request rates We start with scenarios where requests arrive deterministically with the same input and output length. In Figure 3, two clients send requests at different rates, but are both constantly overloaded. In this case, Figure 3a shows VTC can keep the difference between services received by both clients to be small. FCFS cannot maintain fairness, which always serves more for the client who is sending re quests at a higher rate. Figure 3b shows the real-time received service rate for two clients in VTC, which confirms that the two received the same level of services at any time interval. This experiment empirically validates Theorem 4.4.

![](images/549bf65f92af1cacc312998f7230e0f6b34389977b93a0f9e472027a6be98d01.jpg)

![](images/cce7e147f7df83dc78d10be31c99e8846ae717d4346aae328d3f191e7158dcfa.jpg)  
(a) Absolute difference for accumulated service  
(b) Received service rate, calculated as an average of 60s time windows. (VTC)

Figure 3: Two clients with different request rates and both overloaded. Client 1 sends 90 requests per minute. Client 2 sends 180 requests per minute, both evenly spaced out so that each request is sent at a consistent time interval throughout the minute. Every request has input lengths of 256 and output lengths of 256. Both clients are backlogged because they exceed the server capacity.  
![](images/1ed581add8d357063b59a33b15dea5e375da727449f0ce4533b34822ba6199ac.jpg)

![](images/b427254659751a2f8de1e7f4d898c94ffcec045ad9858e459cb5b5718a1f8906.jpg)  
(a) Received service rate (VTC).  
(b) Response time (VTC).  
Figure 4: Client 3 who is overloaded can consume more than its share as Clients 1 and 2 are sending requests lower than their share. Clients 1, 2, and 3 send 15, 30, and 90 requests per minute, respectively, under uniform distribution. Requests have input lengths of 256 and output lengths of 256. Client 3 is backlogged, while Clients 1 and 2 are not.

In Figure 4, three clients send requests at around 2/13, $4 / 1 3 ,$ and $> 7 / 1 3$ of the server’s capacity, respectively. In this case, Clients 1 and 2 can be served immediately when their requests arrive (Figure 4b), and Client 3 will consume the remaining capacity (more than 1/3), which is an empirical illustration of the work-conserving property of VTC. The service received for Client 1 and Client 2 have a ratio 1 : 2, which is consistent with their request rates (15 versus 30).

ON/OFF request pattern In real-world applications, clients usually do not always send requests to the server. They may occasionally be idle (“OFF” phase). We call this the “ON/OFF” pattern. In Figure 5, Client 2 is always in the “ON” phase, sending requests at a rate of 120 per minute. Client 1 sends 30 requests per minute (less than half of the capacity) during the ON phase and switches to OFF phase periodically. Since Client 1 uses less than half the system capacity when it is in the ON phase, its requests are mostly processed before it switches to the OFF phase (Figure 5b). When it is in the OFF phase, Client 1 thus takes all the system capacity. The total service rate remains the same, which confirms VTC’s flexibility in achieving work-conserving.

On the contrary, in Figure 6, client 1 sends much more than half the capacity during the ON phase, and makes itself always backlogged. Thus, even when it is in the OFF phase, it is still in the backlog status. In this case, Client 1 and Client 2 should still receive the same level of service rate.

![](images/7ebe109b74a814ba0ea9ad08ee8beab0423aa49a8f89b204b8f9625c82288e6c.jpg)  
(a) Received service rate (VTC).

![](images/6dc4ff1cf5ef04152d1e96fb4b01885622e2fc4c88b37a67f4dfa32432a40b92.jpg)  
(b) Response time (VTC).

Figure 5: ON/OFF request pattern. Client 1 sends 30 requests per minute (less than half of the capacity) during the ON phase and switches to OFF phase periodically. Client 2 is always in the ON phase, sending requests at a rate of 120 requests per minute (larger than half of the capacity). Requests have input lengths of 256 and output lengths of 256.

![](images/5a6784f32a95fe28e9d4f8d6b78fc6dd8f11a0ead4e99f27dffd614511f5332a.jpg)  
(a) Received service rate (VTC).

![](images/f2de73d377b61187af89825733aac023cdc4db141f00555da9bb93037d31f72c.jpg)  
(b) Response time.  
Figure 6: ON/OFF request pattern. Client 1 sends 120 requests per minute constantly during the ON phase (over its share), and stops sending during the OFF phase. Client 2 sends 180 requests per minute all the time (over its share). Requests have input lengths of 256 and output lengths of 256.

Variable input/output length and poisson process In this experiment, we simulate scenarios where requests arrive stochastically. Furthermore, they send requests with different input and output lengths. In both Figure 7 and Figure 8, Client 1 sends requests with a high rate and Client 2 sends requests with a rate lower but still over its share. Requests arrive according to a Poisson process with the coefficient of variance 1. In Figure 7, client 1 sends short requests, and client 2 sends long requests. In Figure 8, Client 1 sends requests with short input and long output, while Client 2 sends requests with long input and short output. Similarly, with the observation before, VTC maintains a bounded difference between the services received by two clients. FCFS cannot preserve fairness according to Figure 7b and Figure 8b. This confirms that VTC can work under stochastic workloads with variable lengths.

![](images/5633f4d8a56774d41a31a8f63ef5249f72be58a746d9b137124d0680745bbe54.jpg)  
(a) Received service rate (VTC).

![](images/70e28835fa86297831e3dd52b0718382a8bddbd10b0ac756567d9abe814a244e.jpg)  
(b) Absolute difference for accumulated service.

Figure 7: Client 1 sends 480 requests per minute. Client 2 sends 90 requests per minute. Requests arrive according to a Poisson process with the coefficient of variance 1. Requests sent from Client 1 have input lengths of 64 and output lengths of 64. Requests sent from Client 2 have input lengths of 256 and output lengths of 256.  
![](images/995aed2c6506b8bb23ff1bf3c0d98986d2077a37c3b691b22ca63a2b8d31e6d6.jpg)

![](images/d915c040daad200306d3692debe157cb9c993eaac79519c6ef7f62798d12c70d.jpg)  
(a) Received service rate (VTC).  
(b) Absolute difference for accumulated service.  
Figure 8: Client 1 sends 480 requests per minute. Client 2 sends 90 requests per minute. Requests arrive according to a Poisson process with the coefficient of variance 1. Requests sent from Client 1 have input lengths of 64 and output lengths of 512. Requests sent from Client 2 have input lengths of 512 and output lengths of 64.

Isolation To illustrate the isolation property, we use the setup with a deterministic arrival pattern and the same input length and output length of 256. In Figure 9, Client 1 sends 30 requests per minute, which is under half of the server’s capacity. Client 2 acts as an "ill-behaved" client. It sends requests at a linearly increasing rate, and gradually over half of the system capacity. We observe that the response time of requests from client 1 is roughly unchanged, empirically validating the property stated in Theorem 4.13.

Distribution shift In reality, clients’ behavior may change over time. To this end, we evaluate the robustness of VTC

![](images/341b9039d7fc94e3f6ce1fb13a40c3b2124453c077fce03d10083c326590b140.jpg)  
(a) Received service rate (VTC).

![](images/6b633a10eac745a5433f466e141968c094223f2a2a2eaa0e87072d97e6a58824.jpg)  
(b) Response time (VTC).

Figure 9: Client 1 sends 30 requests per minute, Client 2 sends 120 requests per minute, in a uniform arrival pattern. Requests have input lengths of 256 and output lengths of 256. Client 1 sends 30 requests per minute, which is under half of the server’s capacity. Client 2 sends requests at a linearly increasing rate, and gradually over half of the system capacity.

![](images/6a897e2fab163aa00557997635d26d9b2647466a96e0f5245d0524c645f80edd.jpg)

![](images/ae1fae983b4a48101e4be8c77d5668cd1940fedefd87fe560642cf7d0c5e2735.jpg)  
(a) Received service rate (VTC). (b) Received service rate (LCF).

Figure 10: Clients send requests in three phases, all with uniform arrival patterns. The first 5 minutes is ON/OFF phase. Client 1 sends 30 requests per minute during the ON phase (less than its share) and stops sending during the OFF phase. Each ON or OFF phase has 60 seconds. The second 5 minutes is the overload phase. Both Client 1 and Client 2 send 60 requests per minute, which causes the server to be overloaded. In the last 5 minutes, Client 1 sends 30 requests per minute (less than its share), and Client 2 sends 90 requests per minute, which causes the server to be still overloaded. Requests all have input lengths of 256 and output lengths of 256.

when the distribution of client requests shifts. In Figure 10, we construct a 15-minute workload comprising three phases. The first phase is an ON/OFF phase, in which Client 1 sends requests less than its share only during the ON phase and stops during the OFF phase. Client 2 sends requests at a constant rate, which makes the server overloaded. We can observe the pattern for the first phase to be similar to Figure 5a, which maintains a constant total service. During the second phase, because the two clients both send requests over their share, a fair server should let them receive the same level of service. Figure 10a demonstrates that VTC yields a desired pattern, similar to that shown in Figure 3b. Figure 10b reveals that LCF disproportionately serves Client 1, as it inherits Client 1’s deficit from the first phase. In the last phase, the serving pattern for VTC and LCF are similar, because they simply serve all requests from Client 1 immediately as Client 1 sends requests under its share.

![](images/96b4b39b7a86c5ffcee384ac382422d5651d933f73a7c164bf6ccf6717be2b23.jpg)  
Time (s)

![](images/9e6373fdcee737a8e7b41071eb151509baf7263f4e3ab0099ae3015fdb6ed620.jpg)  
Figure 11: Request rate distribution during the sampled 10 minutes duration with re-scale. The figure on the left denotes the real-time request rate for the 27 clients. A few clients have sent many more requests than others, reflecting the original trace of a few most popular models. The figure on the right depicts the total request rate from all 27 clients.

![](images/0d158d4e37e891d1ba89fe5f3f4aa4cdc7e32698d60943a13f8aca8097853fab.jpg)

![](images/88d447956d2b9f31d5964474cbdbb3763cf2fe580377c84eea80bc748e3ff5ec.jpg)  
Figure 12: Response time of 4 selected clients when using FCFS (Left) and VTC (Right) in real traces. Each curve corresponds to one client. There are some curves that show disconnected because, during some periods, a client may have no requests served. Requests distribution see Figure 11.

## 5.3 Results on Real Workloads

We construct real workload traces from the traces of LMSYS Chatbot Arena [52, 53], following a similar process in [43]. The trace is from a server that serves multiple LLMs. To adapt it to our setting, we treat each LLM as a client. In total, there are 27 clients. To sample from this log, we define D, the duration, and R, the request rate. We then sample R ∗ D requests from the trace, and re-scale the real-time stamps to [0, D]. We use a duration of 10 minutes to be consistent with previous experiments, and a request rate of 210 requests per minute for the whole system. With the adapted workload, we run Llama-2-7b on A10G (24GB). In summary, the prompts from the 27 clients are collected from the real world interactions, which will be sent to the server for inference on Llama-2-7b. The timestamps are re-scaled from the real-world trace.

For better visualization of the evaluation results, we select two clients that send the most requests and two clients that send a medium number of requests. We sort 27 clients according to the number of requests they send, and depict the statistics of the 13<sup>th</sup>, 14<sup>th</sup> and 26<sup>th</sup>, 27<sup>th</sup> clients. We do not choose clients that send the least requests because they typically only send requests in a small interval.

Request distribution The request rate distribution is visualized in Figure 11. The request rate of individual clients and the total request rate are all highly dynamic. The input and output length distribution is depicted in Figure 20 in the Appendix. The average input length is 136, and the average output length is 256. The input and output lengths have the range of [2, 1021] and [2, 977], respectively.

![](images/8e1dce9a7dbda5104c4ec664e12a036628ff3d34f738fa7c008d4a8ace41e6f4.jpg)

![](images/4f362c091b63f25cf315067645d24e4bc04d048216dfc9c71bab38cf286b6f56.jpg)

![](images/3ad27d23b2d33a0fb0d0f8bd7a439c9c29d97586899172b8893324e8a1261fc6.jpg)

![](images/97a981deade7e84d88d557614f64c490d3cf340b4718b13e4695012fe7c9ede1.jpg)  
Figure 13: Response time of 4 selected clients (all 27 clients when rpm=5) when using RPM in real traces. Left-upper to right-bottom corresponds to a different rate limit (5, 15, 20, 30 requests per minutes, respectively). There are some curves that show disconnected because, during some periods, a client may have no requests served.

![](images/2e992c3785de2ef12552d96c38e6614cbb6ddb63c5c329e5224872d887e7dcda.jpg)  
Figure 14: Throughput of RPM versus different number of requests per minute threshold. Compared with VTC, RPM consistently exhibits a lower throughput.

Effect on response time Figure 12 shows the response time of 4 selected clients on the real trace. With FCFS scheduling, the response time of all clients increases drastically because some clients send over their share, monopolizing the service and impacting other clients. With VTC, only clients that send requests over its share will have a drastic increase in the response time.

Analysis of request rate per limit approach In Figure 13, we show the response of RPM approach with different rate limits. In Figure 14, we show the corresponding throughput comparison with VTC. These plots reveal a core dilemma of the RPM approach - the system has to choose between fairness or throughput, but not both. If the rate limit is low, then the system rejects many requests from clients that send over their share. This opens the capacity for clients with fewer requests. As demonstrated in the uppermost plot in Figure 13, all requests have a similar response time. However, this low rate limit rejects more requests than needed, causing a lower throughput (cluster-wise throughput is ≈ 340 output tokens per second when RPM=5, as opposed to ≈ 779 tokens per second in VTC or FCFS). When the rate limit is set higher, the system throughput is gradually increasing, i.e., increasing from 340 tokens to 747 tokens per second. However, the response time for all requests grows up. When the request rate is set higher and higher, the response time curve converges to the one in FCFS, and there is no fairness guarantee anymore. In other words, the RPM approach can be summarized as follows: it functions as an FCFS (First-Come, First-Served) approach with admission control (rate limiting), rather than as a truly fair scheduler. Its fairness is achieved by rejecting numerous requests from other clients, which compromises the overall system throughput.

Quantitative Measurement We measured the maximum and average service difference described in Section 5.1 during the time window (10 minutes) in which we ran the experiments. Table 2 is a summary for all baselines using this quantitative measurement for real workload trace.

<table><tr><td>Scheduler</td><td>Max Diff</td><td>Avg Diff</td><td>Diff Var</td><td>Throu</td><td>Isolation</td></tr><tr><td>FCFS</td><td>759.97</td><td>433.53</td><td>32112.00</td><td>777</td><td>No</td></tr><tr><td>LCF</td><td>750.49</td><td>323.82</td><td>29088.90</td><td>778</td><td>Some9</td></tr><tr><td>VTC</td><td>368.40</td><td>251.66</td><td>6549.16</td><td>779</td><td>Yes</td></tr><tr><td>VTC(predict)</td><td>365.47</td><td>240.33</td><td>5321.62</td><td>773</td><td>Yes</td></tr><tr><td>VTC(oracle)</td><td>329.46</td><td>227.51</td><td>4475.76</td><td>781</td><td>Yes</td></tr><tr><td>RPM(5)</td><td>143.86</td><td>83.58</td><td>1020.46</td><td>340</td><td>Some</td></tr><tr><td>RPM(20)</td><td>446.76</td><td>195.71</td><td>7449.79</td><td>694</td><td>Some</td></tr><tr><td>RPM(30)</td><td>693.66</td><td>309.45</td><td>24221.31</td><td>747</td><td>Some</td></tr></table>

Table 2: The service difference is counted by summing the service difference between each client and the client who received the maximum services. Throughput is the total number of tokens (including input and output tokens) processed divided by the total execution time.

## 5.4 Ablation Study

In Figure 15, we evaluate how different memory pool sizes and request lengths will affect scheduling fairness. As shown in Figure 15a, with a larger memory pool size, the attainable batch size becomes larger. Therefore, there is greater variation in the absolute difference of accumulated services received by the clients when the memory pool is 65000 than that is 35000, which empirically validates Theorem 4.4. Figure 15b demonstrates that larger request lengths will also lead to greater variations in the service difference. This is caused by the unknown output length of request generation. At line 24 in Algorithm 2, the most conservative way of only counting the input tokens leads to over-compensation for the smallest counter, as all the potential output tokens are not counted. A shorter request length has a milder effect of overcompensation. The curves of (512 ∗ 2) and (768 ∗ 2) show the same variance. This is because at length (512 ∗ 2), the upper bound given by VTC has been reached.

![](images/4c955ab634e4e8d1b799de7eb73f7f4ade26f545666a4281ff71a3e9cbe2df5a.jpg)  
(a) Different memory pool size.

![](images/50b6342e5b33e5a4355c4dff70f57dd42c81b3bc0ce128608302facd1dcc67bd.jpg)  
(b) Different request length.  
Figure 15: In all settings, both clients are sending requests of the same lengths with uniform arrival patterns. They send requests with different request rates but are both backlogged. Three different request lengths (256\*2, 512\*2 and 768\*2) are evaluated for the 35000 KV cache setting.

## 6 Related Works

Fairness in scheduling Achieving fairness in scheduling resources in a multi-client environment has been a longstanding topic in computer science [14, 41, 42, 51]. Among these, Fair Queuing [30] has been adapted into many variants for different contexts such as CPU scheduling [3], link bandwidth allocation [11, 15, 17, 23, 38], and memory allocation [33]. Deficit round robin [45] and stochastic fair queuing [27] are non-real-time fair queuing algorithms for variable-size packets, providing guarantees for long-term fairness. There are also real-time fair queuing algorithms (e.g., WFQ [11] and SFQ [17]) that can make more strict short-term delay guarantees [12]. Our scheduling algorithm is different from these algorithms because we need to consider the batching effects across multiple clients’ requests and deal with unknown request length. Further, we need to accommodate a flexible notion of fairness on both performance and GPU resource consumption.

Fairness in ML training Within the realm of deep learning, research has delved into scheduling jobs in shared clusters [7, 26, 32, 40], with a primary focus on long-duration training jobs. Machine Learning training jobs have unique characteristics and traditional fair schedulers [18,22] designed for big-data workflow usually fail [26]. In particular, Themsis [26] points out that ML jobs are device placement sensitive, where jobs will be envious of other’s placement even if they are assigned the same number of resources. It then defines a finish-time fairness metric to measure fairness in ML training scenarios. Pollux [40] further points out that ML jobs should jointly consider the throughput and the statistical efficiency, and develop a goodput-based scheduler that further improves the finish-time fairness of ML jobs. In this paper, we consider fairness in LLM serving. The fairness problem in LLM serving is quite different from the fairness problem in model training. In model training, different clients’ GPUs are isolated and the problem is which GPUs are assigned to each client. Achieving fairness in LLM serving requires design for a different set of issues, including how to batch requests from multiple clients to achieve high GPU utilization.

LLM Serving Systems How to improve the performance of LLM serving systems has recently gained significant attention. Notable techniques cover advanced batching mechanisms [13, 50], memory optimizations [24, 44], GPU kernel optimizations [2, 9, 34, 48], model parallelism [2, 25, 39], parameter sharing [55], and speculative execution [28, 46] were proposed. FastServe [49] explored preemptive scheduling to minimize job completion time (JCT). However, none of these works consider fairness among clients. Our work bridges this gap, and our proposed scheduling methods can be easily integrated with many of these techniques. Our implementation used for this paper is built atop continuous batching (iterationlevel scheduling) [50]<sup>10</sup> and PagedAttention [24].

## 7 Conclusion

We studied the problem of fair serving in Large Language Models (LLMs) with regard to the service received by each client. We identified unique characteristics and challenges associated with fairness in LLM serving, as compared to traditional fairness problems in networking and operating systems. We then defined what constitutes fairness and proposed a fair scheduler, applying the concept of fair sharing to the domain of LLM serving at the token granularity.

## Acknowledgment

We thank Aurick Qiao, Shu Liu, Stephanie Wang, Hao Zhang for helpful discussions and feedback. This research was supported by gifts from Anyscale, Astronomer, Google, IBM, Intel, Lacework, Microsoft, Mohamed Bin Zayed University of Artificial Intelligence, Samsung SDS, Uber, and VMware. Ying is partly supported by the Stanford Center for Automated Reasoning. We thank Clark Barrett for academic advising and funding support.

## References

[1] Linux 2.6.23. Completely fair scheduler. https://docs.kernel.org/scheduler/ sched-design-CFS.html.

[2] Reza Yazdani Aminabadi, Samyam Rajbhandari, Ammar Ahmad Awan, Cheng Li, Du Li, Elton Zheng, Olatunji Ruwase, Shaden Smith, Minjia Zhang, Jeff Rasley, Shaden Smith, Olatunji Ruwase, and Yuxiong He. Deepspeed-inference: enabling efficient inference of transformer models at unprecedented scale. In SC22: International Conferencefor High Performance Computing, Networking, Storage and Analysis, pages 1–15. IEEE, 2022.

[3] Jens Axboe. Linux block io—present and future. In Ottawa Linux Symp, pages 51–61, 2004.

[4] Jon CR Bennett and Hui Zhang. Hierarchical packet fair queueing algorithms. IEEE/ACM Transactions on networking, 5(5):675–689, 1997.

[5] Dimitri Bertsekas and Robert Gallager. Data networks. Athena Scientific, 2021.

[6] Bogdan Caprita, Wong Chun Chan, Jason Nieh, Clifford Stein, and Haoqiang Zheng. Group ratio round-robin: O(1) proportional share scheduling for uniprocessor and multiprocessor systems. In USENIX Annual Technical Conference (ATC), pages 337–352. USENIX, 2005.

[7] Shubham Chaudhary, Ramachandran Ramjee, Muthian Sivathanu, Nipun Kwatra, and Srinidhi Viswanatha. Balancing efficiency and fairness in heterogeneous gpu clusters for deep learning. In Proceedings ofthe Fifteenth European Conference on Computer Systems, pages 1– 16, 2020.

[8] Lequn Chen. Potentials of multitenancy fine-tuned llm serving. https://le.qun.ch/en/blog/2023/ 09/11/multi-lora-potentials/, 2023.

[9] Tri Dao. Flashattention-2: Faster attention with better parallelism and work partitioning. arXiv preprint arXiv:2307.08691, 2023.

[10] Alan Demers, Srinivasan Keshav, and Scott Shenker. Analysis and simulation of a fair queueing algorithm. ACM SIGCOMM Computer Communication Review, 19(4):1–12, 1989.

[11] Alan J. Demers, Srinivasan Keshav, and Scott Shenker. Analysis and simulation of a fair queueing algorithm. In Lawrence H. Landweber, editor, ACM Symposium on Communications Architectures & Protocols (SIG-COMM), pages 1–12. ACM, 1989.

[12] Peter L Dorlan. An introduction to computer networks. Autoedición, 2016.

[13] Jiarui Fang, Yang Yu, Chengduo Zhao, and Jie Zhou. Turbotransformers: an efficient gpu serving system for transformer models. In Proceedings of the 26th ACM SIGPLAN Symposium on Principles and Practice of Parallel Programming, pages 389–402, 2021.

[14] Ali Ghodsi, Matei Zaharia, Benjamin Hindman, Andy Konwinski, Scott Shenker, and Ion Stoica. Dominant resource fairness: fair allocation of multiple resource types. In Proceedings ofNetworks and Systems Design and Implementation (NSDI), 2011.

[15] S. Jamaloddin Golestani. A self-clocked fair queueing scheme for broadband applications. In Proceedings IEEE INFOCOM ’94, The Conference on Computer Communications, Thirteenth Annual Joint Conference ofthe IEEE Computer and Communications Societies, Networking for Global Communications, pages 636–646. IEEE Computer Society, 1994.

[16] P. Goyal, H.M. Vin, and Haichen Cheng. Start-time fair queueing: a scheduling algorithm for integrated services packet switching networks. IEEE/ACM Transactions on Networking, 5(5):690–704, 1997.

[17] Pawan Goyal, Harrick M. Vin, and Haichen Cheng. Start-time fair queueing: A scheduling algorithm for integrated services packet switching networks. In Conference on Applications, Technologies, Architectures, and Protocols for Computer Communication (SIGCOMM), pages 157–168. ACM, 1996.

[18] Robert Grandl, Mosharaf Chowdhury, Aditya Akella, and Ganesh Ananthanarayanan. Altruistic scheduling in Multi-Resource clusters. In 12th USENIX Symposium on Operating Systems Design and Implementation (OSDI 16), pages 65–80, Savannah, GA, November 2016. USENIX Association.

[19] Mohammad Hedayati, Kai Shen, Michael L Scott, and Mike Marty. {Multi-Queue} fair queuing. In 2019 USENIX Annual Technical Conference (USENIX ATC 19), pages 301–314, 2019.

[20] Hugging Face. Text generation inference. https://github.com/huggingface/ text-generation-inference. Accessed: 2023- 11.

[21] HuggingFace. Text-generation-inference(tgi). https://github.com/huggingface/ text-generation-inference, 2023.

[22] Michael Isard, Vijayan Prabhakaran, Jon Currey, Udi Wieder, Kunal Talwar, and Andrew Goldberg. Quincy: Fair scheduling for distributed computing clusters. In ACM Symposium on Operating Systems Principles (SOSP), page 261–276. Association for Computing Machinery, 2009.

[23] Wei Jin, Jeffrey S. Chase, and Jasleen Kaur. Interposed proportional sharing for a storage service utility. In International Conference on Measurements and Modeling of Computer Systems (SIGMETRICS), pages 37–48. ACM, 2004.

[24] Woosuk Kwon, Zhuohan Li, Siyuan Zhuang, Ying Sheng, Lianmin Zheng, Cody Hao Yu, Joseph Gonzalez, Hao Zhang, and Ion Stoica. Efficient memory management for large language model serving with pagedattention. In Proceedings of the 29th Symposium on Operating Systems Principles, pages 611–626, 2023.

[25] Zhuohan Li, Lianmin Zheng, Yinmin Zhong, Vincent Liu, Ying Sheng, Xin Jin, Yanping Huang, Zhifeng Chen, Hao Zhang, Joseph E Gonzalez, et al. {AlpaServe}: Statistical multiplexing with model parallelism for deep learning serving. In 17th USENIX Symposium on Operating Systems Design and Implementation (OSDI 23), pages 663–679, 2023.

[26] Kshiteej Mahajan, Arjun Balasubramanian, Arjun Singhvi, Shivaram Venkataraman, Aditya Akella, Amar Phanishayee, and Shuchi Chawla. Themis: Fair and efficient gpu cluster scheduling. In 17th USENIX Symposium on Networked Systems Design and Implementation (NSDI 20), pages 289–304, 2020.

[27] P.E. McKenney. Stochastic fairness queueing. In Proceedings. IEEE INFOCOM ’90: Ninth Annual Joint Conference ofthe IEEE Computer and Communications Societies@m\_The Multiple Facets of Integration, pages 733–740 vol.2, 1990.

[28] Xupeng Miao, Gabriele Oliaro, Zhihao Zhang, Xinhao Cheng, Zeyu Wang, Rae Ying Yee Wong, Zhuoming Chen, Daiyaan Arfeen, Reyna Abhyankar, and Zhihao Jia. Specinfer: Accelerating generative llm serving with speculative inference and token tree verification. arXiv preprint arXiv:2305.09781, 2023.

[29] ModelTC. Lightllm: Python-based llm inference and serving framework. https://github.com/ModelTC/ lightllm, 2023. GitHub repository.

[30] J. Nagle. On packet switches with infinite storage. IEEE Transactions on Communications, 35(4):435–438, 1987.

[31] Deepak Narayanan, Keshav Santhanam, Peter Henderson, Rishi Bommasani, Tony Lee, and Percy Liang.

Cheaply estimating inference efficiency metrics for autoregressive transformer models. In Thirty-seventh Conference on Neural Information Processing Systems, 2023.

[32] Deepak Narayanan, Keshav Santhanam, Fiodar Kazhamiaka, Amar Phanishayee, and Matei Zaharia. {Heterogeneity-Aware} cluster scheduling policies for deep learning workloads. In 14th USENIX Symposium on Operating Systems Design and Implementation (OSDI 20), pages 481–498, 2020.

[33] Kyle J. Nesbit, Nidhi Aggarwal, James Laudon, and James E. Smith. Fair queuing memory systems. In 2006 39th Annual IEEE/ACM International Symposium on Microarchitecture (MICRO’06), pages 208–222, 2006.

[34] NVIDIA. Fastertransformer. https://github.com/ NVIDIA/FasterTransformer.

[35] OpenAI. Openai api reference. https://platform. openai.com/docs/api-reference. Accessed: 2023- 11.

[36] OpenAI. Gpt-4 turbo, 2023.

[37] OpenAI. Rate limit. https://platform.openai. com/docs/guides/rate-limits?context= tier-free, 2023.

[38] A.K. Parekh and R.G. Gallager. A generalized processor sharing approach to flow control in integrated services networks: the single-node case. IEEE/ACM Transactions on Networking, 1(3):344–357, 1993.

[39] Reiner Pope, Sholto Douglas, Aakanksha Chowdhery, Jacob Devlin, James Bradbury, Jonathan Heek, Kefan Xiao, Shivani Agrawal, and Jeff Dean. Efficiently scaling transformer inference. Proceedings of Machine Learning and Systems, 5, 2023.

[40] Aurick Qiao, Sang Keun Choe, Suhas Jayaram Subramanya, Willie Neiswanger, Qirong Ho, Hao Zhang, Gregory R Ganger, and Eric P Xing. Pollux: Co-adaptive cluster scheduling for goodput-optimized deep learning. In 15th {USENIX} Symposium on Operating Systems Design and Implementation ({OSDI} 21), 2021.

[41] Bozidar Radunovic and Jean-Yves Le Boudec. A unified framework for max-min and min-max fairness with applications. IEEE/ACM Transactions on networking, 15(5):1073–1083, 2007.

[42] Uwe Schwiegelshohn and Ramin Yahyapour. Fairness in paralleljob scheduling. Journal ofScheduling, 3(5):297– 320, 2000.

[43] Ying Sheng, Shiyi Cao, Dacheng Li, Coleman Hooper, Nicholas Lee, Shuo Yang, Christopher Chou, Banghua Zhu, Lianmin Zheng, Kurt Keutzer, Joseph E. Gonzalez, and Ion Stoica. S-lora: Serving thousands of concurrent lora adapters. arXiv preprint arXiv:2311.03285, 2023.

[44] Ying Sheng, Lianmin Zheng, Binhang Yuan, Zhuohan Li, Max Ryabinin, Beidi Chen, Percy Liang, Christopher Ré, Ion Stoica, and Ce Zhang. Flexgen: high-throughput generative inference of large language models with a single gpu. In International Conference on Machine Learning, pages 31094–31116. PMLR, 2023.

[45] M. Shreedhar and George Varghese. Efficient fair queueing using deficit round-robin. IEEE/ACM Trans. Netw., 4(3):375–385, 1996.

[46] Mitchell Stern, Noam Shazeer, and Jakob Uszkoreit. Blockwise parallel decoding for deep autoregressive models. Advances in Neural Information Processing Systems, 31, 2018.

[47] Ion Stoica, Hussein M. Abdel-Wahab, Kevin Jeffay, Sanjoy K. Baruah, Johannes Gehrke, and C. Greg Plaxton. A proportional share resource allocation algorithm for realtime, time-shared systems. In IEEE Real-Time Systems Symposium (RTSS), pages 288–299. IEEE Computer Society, 1996.

[48] Xiaohui Wang, Ying Xiong, Yang Wei, Mingxuan Wang, and Lei Li. Lightseq: A high performance inference library for transformers. In Proceedings of the 2021 Conference of the North American Chapter of the Associationfor Computational Linguistics: Human Language Technologies: Industry Papers, pages 113–120, 2021.

[49] Bingyang Wu, Yinmin Zhong, Zili Zhang, Gang Huang, Xuanzhe Liu, and Xin Jin. Fast distributed inference serving for large language models. arXiv preprint arXiv:2305.05920, 2023.

[50] Gyeong-In Yu, Joo Seong Jeong, Geon-Woo Kim, Soojeong Kim, and Byung-Gon Chun. Orca: A distributed serving system for transformer-based generative models. In 16th USENIX Symposium on Operating Systems Design and Implementation (OSDI 22), pages 521–538, 2022.

[51] Matei Zaharia, Dhruba Borthakur, Joydeep Sen Sarma, Khaled Elmeleegy, Scott Shenker, and Ion Stoica. Delay scheduling: a simple technique for achieving locality and fairness in cluster scheduling. In Proceedings of the 5th European conference on Computer systems, pages 265–278, 2010.

[52] Lianmin Zheng, Wei-Lin Chiang, Ying Sheng, Tianle Li, Siyuan Zhuang, Zhanghao Wu, Yonghao Zhuang, Zhuohan Li, Zi Lin, Eric Xing, et al. Lmsys-chat-1m: A large-scale real-world llm conversation dataset. arXiv preprint arXiv:2309.11998, 2023.

[53] Lianmin Zheng, Wei-Lin Chiang, Ying Sheng, Siyuan Zhuang, Zhanghao Wu, Yonghao Zhuang, Zi Lin, Zhuohan Li, Dacheng Li, Eric Xing, et al. Judging llm-as-ajudge with mt-bench and chatbot arena. In Conference on Neural Information Processing Systems, Datasets and Benchmarks Track, 2023.

[54] Lianmin Zheng, Liangsheng Yin, Zhiqiang Xie, Jeff Huang, Chuyue Sun, Cody Hao Yu, Shiyi Cao, Christos Kozyrakis, Ion Stoica, Joseph E Gonzalez, et al. Efficiently programming large language models using sglang. arXiv preprint arXiv:2312.07104, 2023.

[55] Zhe Zhou, Xuechao Wei, Jiejing Zhang, and Guangyu Sun. Pets: A unified framework for parameter-efficient transformers serving. In 2022 USENIX Annual Technical Conference (USENIX ATC 22), pages 489–504, 2022.

## A Missing Proofs in Proving Fairness of VTC

Lemma A.1. In Algorithm 2, min<sub>i</sub> $\underline { { \underline { { \mathbf { \Pi } } } } } _ { Q } \mathbf { \left( \right)} c _ { i } $ is non-decreasing during the time when $Q \neq \emptyset .$

Proof. We prove the lemma by case study on each line of changing the $c _ { i } \mathbf { \ ' } _ { \mathbf { s } }$

• In the initialization, all $c _ { i } = 0$ , lemma holds.

• If the condition of line 7 is satisfied, at lines 8-14, a new client will be added to $Q .$ If lines 9-10 are reached, the mi $\mathbf { 1 } _ { i \in Q } ( c _ { i } )$ is equals to its value at the last time when $Q \neq \emptyset$ . If lines 12-13 are reached, since $c _ { u } =$ max $\{ c _ { u } , \operatorname* { m i n } _ { i \in \mathcal { Q } } c _ { i } \}$ , the min<sub>i</sub> $\scriptstyle \in Q \left( c _ { i } \right)$ will not change.

• At line 24 and line 30, the $c _ { i } \mathrm { ^ { * } s }$ can only increase, so that $\operatorname* { m i n } _ { i \in Q } ( c _ { i } )$ is non-decreasing.

• At line 26, if a client has cleared all its requests from $Q ,$ that the client is removed from $Q ,$ min $. _ { i \in Q } ( c _ { i } )$ cannot decrease.

Lemma A.2. The following invariant holds at any time in Algorithm 2 when $Q \neq \emptyset .$

$$
\operatorname* { m a x } _ { i \in Q } c _ { i } - \operatorname* { m i n } _ { i \in Q } c _ { i } \leq \operatorname* { m a x } \big ( w _ { p } \cdot L _ { i n p u t } , w _ { q } \cdot M \big )\tag{2}
$$

Proof. We prove the lemma by induction. During the induction, for each line of change of $c _ { i }$ in Algorithm 2, we use $c _ { i } ^ { \prime }$ to denote the new value and $c _ { i }$ to denote the original value. Similarly, we use $Q ^ { \prime }$ to donate the new value and $Q$ to denote the original value. We also use $c _ { i } ^ { ( t ) }$ to denote the value of $c _ { i }$ at time t, and $Q ^ { ( t ) }$ to denote the value of $Q$ at time t.

1. In the initialization, all $c _ { i } = 0$ , Equation (2) holds.

2. If a client u $\not \in Q$ receive a new request and thus $Q ^ { \prime } =$ $Q \cup \{ u \}$ , line 12-13 will be reached, and thus $c _ { u } ^ { \prime } =$ max $\left\{ c _ { u } , \mathrm { m i n } _ { i \in { \mathcal { Q } } } c _ { i } \right\} \ge \mathrm { m i n } _ { i \in { \mathcal { Q } } } c _ { i }$ . Then we have,

$$
\operatorname* { m i n } _ { i \in Q ^ { \prime } } c _ { i } ^ { \prime } = \operatorname* { m i n } \{ c _ { u } ^ { \prime } , \operatorname* { m i n } _ { i \in Q } c _ { i } \} = \operatorname* { m i n } _ { i \in Q } c _ { i } .\tag{4}
$$

Let t be the last time that u was in $Q$ before the change, and thus $c _ { u } ^ { ( t ) } = c _ { u }$ . From Equation (2), there is

$$
\operatorname* { m a x } _ { i \in Q ^ { ( t ) } } c _ { i } ^ { ( t ) } - \operatorname* { m i n } _ { i \in Q ^ { ( t ) } } c _ { i } ^ { ( t ) } \leq \operatorname* { m a x } ( w _ { p } \cdot L _ { i n p u t } , w _ { q } \cdot M ) .
$$

Then we have

$$
c _ { u } ^ { ( t ) } \leq \operatorname* { m a x } _ { i \in Q ^ { ( t ) } } c _ { i } ^ { ( t ) } \leq \operatorname* { m i n } _ { i \in Q ^ { ( t ) } } c _ { i } ^ { ( t ) } + \operatorname* { m a x } ( w _ { p } \cdot L _ { i n p u t } , w _ { q } \cdot M ) .
$$

From Theorem A.1, there is min ${ \bf \Phi } _ { i \in Q ^ { ( t ) } } c _ { i } ^ { ( t ) } \le \operatorname* { m i n } _ { i \in \mathcal { Q } } c _ { i } ,$ , so we have

$$
c _ { u } = c _ { u } ^ { ( t ) } \leq \operatorname* { m i n } _ { i \in Q } c _ { i } + \operatorname* { m a x } ( w _ { p } \cdot L _ { i n p u t } , w _ { q } \cdot M ) ,
$$

which can derive

$$
c _ { u } ^ { \prime } = \operatorname* { m a x } \{ c _ { u } , \operatorname* { m i n } _ { i \in Q } c _ { i } \} \leq \operatorname* { m i n } _ { i \in Q } c _ { i } + \operatorname* { m a x } \{ w _ { p } \cdot L _ { i n p u t } , w _ { q } \cdot M ) .
$$

Combine with Equation (2) and Equation (4), there is

$$
\begin{array} { l } { \displaystyle \operatorname* { m a x } _ { i \in Q ^ { \prime } } c _ { i } ^ { \prime } = \operatorname* { m a x } \{ c _ { u } ^ { \prime } , \displaystyle \operatorname* { m a x } _ { i \in Q } c _ { i } \} } \\ { \displaystyle \qquad \leq \displaystyle \operatorname* { m i n } _ { i \in Q } c _ { i } + \operatorname* { m a x } \bigl ( w _ { p } \cdot L _ { i n p u t } , w _ { q } \cdot M \bigr ) } \\ { \displaystyle \qquad \leq \displaystyle \operatorname* { m i n } _ { i \in Q ^ { \prime } } c _ { i } ^ { \prime } + \operatorname* { m a x } \bigl ( w _ { p } \cdot L _ { i n p u t } , w _ { q } \cdot M \bigr ) } \end{array}
$$

Therefore, Equation (2) holds after the change.

3. If a client u is left from $Q$ at line 26, the difference $\mathrm { m a x } _ { i \in Q } c _ { i } - \mathrm { m i n } _ { i \in Q } c _ { i }$ will not increase. Because ma $\mathrm { { \ x } } ( C ^ { \prime } ) - \operatorname* { m i n } ( C ^ { \prime } ) \leq \operatorname* { m a x } ( C ) - \operatorname* { m i n } ( C ) , \forall C \geq C ^ { \prime } , C ^ { \prime } \neq$ 0/ . Therefore, Equation (2) still holds.

4. At line $^ { 2 4 , }$ since $c _ { k } = \operatorname* { m i n } _ { i \in \mathcal { Q } } c _ { i }$ , there is

$$
\operatorname* { m i n } _ { i \in Q } c _ { i } \le \operatorname* { m i n } _ { i \in Q } c _ { i } ^ { \prime } \le c _ { k } ^ { \prime } \le \operatorname* { m i n } _ { i \in Q } c _ { i } + w _ { p } \cdot L _ { i n p u t } .\tag{5}
$$

From Equation (2), we have

$$
\operatorname* { m a x } _ { i \in Q } c _ { i } \leq \operatorname* { m i n } _ { i \in Q } c _ { i } + \operatorname* { m a x } _ { } \big ( w _ { p } \cdot L _ { i n p u t } , w _ { q } \cdot M \big ) .
$$

Because:

$$
\operatorname* { m a x } _ { i \in \mathcal { Q } } c _ { i } ^ { \prime } = \operatorname* { m a x } ( \operatorname* { m a x } _ { i \in \mathcal { Q } } c _ { i } , c _ { k } ^ { \prime } )
$$

We have:

$$
\operatorname* { m a x } _ { i \in Q } c _ { i } ^ { \prime } \leq \operatorname* { m a x } ( \operatorname* { m i n } _ { i \in Q } c _ { i } + \operatorname* { m a x } ( w _ { p } \cdot L _ { i n p u t } , w _ { q } \cdot M ) , c _ { k } ^ { \prime } )\tag{6}
$$

In Equation (5) we have derived that:

$$
c _ { k } ^ { \prime } \leq \operatorname* { m i n } _ { i \in \mathcal { Q } } c _ { i } + w _ { p } \cdot L _ { i n p u t }
$$

Thus:

$$
\begin{array} { r l } & { c _ { k } ^ { \prime } \leq \underset { i \in Q } { \operatorname* { m i n } } c _ { i } + w _ { p } \cdot L _ { i n p u t } } \\ & { \qquad \leq \underset { i \in Q } { \operatorname* { m i n } } c _ { i } + \operatorname* { m a x } \big ( w _ { p } \cdot L _ { i n p u t } , w _ { q } \cdot M \big ) } \end{array}
$$

Thus:

$$
\begin{array} { l } { \operatorname* { m a x } ( \underset { i \in Q } { \operatorname* { m i n } } c _ { i } + \operatorname* { m a x } ( w _ { p } \cdot L _ { i n p u t } , w _ { q } \cdot M ) , c _ { k } ^ { \prime } ) = } \\ { \underset { i \in Q } { \operatorname* { m i n } } c _ { i } + \operatorname* { m a x } ( w _ { p } \cdot L _ { i n p u t } , w _ { q } \cdot M ) . } \end{array}
$$

Thus Equation (6) gives:

$$
\operatorname* { m a x } _ { i \in Q } c _ { i } ^ { \prime } \leq \operatorname* { m i n } _ { i \in Q } c _ { i } + \operatorname* { m a x } \big ( w _ { p } \cdot L _ { i n p u t } , w _ { q } \cdot M \big )\tag{7}
$$

Finally, combining the inequality from Equation (5) that

$$
\operatorname* { m i n } _ { i \in Q } c _ { i } \leq \operatorname* { m i n } _ { i \in Q } c _ { i } ^ { \prime } ,
$$

we arrive at:

$$
\operatorname* { m a x } _ { i \in Q } c _ { i } ^ { \prime } \leq \operatorname* { m i n } _ { i \in Q } c _ { i } ^ { \prime } + \operatorname* { m a x } \big ( w _ { p } \cdot L _ { i n p u t } , w _ { q } \cdot M \big ) .
$$

Therefore, Equation (2) holds.

5. At line 30, let $k = \arg \operatorname* { m a x } _ { i \in \mathcal { Q } } c _ { i } ^ { \prime } .$ , so that $c _ { k } ^ { \prime } = \operatorname* { m a x } _ { i \in \mathcal { Q } } c _ { i } ^ { \prime } .$ Let r be the last one among requests from k that have been scheduled. Let t be the time when r was selected at line 21. Since r is the last one been scheduled from $k ,$ there is

$$
\operatorname* { m a x } _ { i \in Q } c _ { i } ^ { \prime } = c _ { k } ^ { \prime } \leq c _ { k } ^ { ( t ) } + w _ { q } \cdot M\tag{8}
$$

Because request $r$ from client k has been scheduled at time t, from line 20, there is $\begin{array} { r } { c _ { k } ^ { ( t ) } = \operatorname* { m i n } _ { i \in \mathcal { Q } ^ { ( t ) } } c _ { i } ^ { ( t ) } } \end{array}$ . From Lemma $\mathrm { A . 1 }$ , we have min $\begin{array} { r } { \mathsf { \Phi } _ { i \in Q ^ { ( t ) } } c _ { i } ^ { ( t ) } \le \mathsf { m i n } _ { i \in { \mathcal { Q } } } c _ { i } ^ { \prime } . } \end{array}$ . Combine with Equation (8), we have

$$
\operatorname* { m a x } _ { i \in \mathcal { Q } } c _ { i } ^ { \prime } - \operatorname* { m i n } _ { i \in \mathcal { Q } } c _ { i } ^ { \prime } \leq w _ { q } \cdot M .
$$

Therefore, Equation (2) holds.

Theorem 4.8. For any work-conserving schedule without preemption, there exists some query arrival sequence such thatfor client $f , g$ and a time period $t _ { 1 } , t _ { 2 } ,$ , such that

$$
| W _ { f } ( t _ { 1 } , t _ { 2 } ) - W _ { g } ( t _ { 1 } , t _ { 2 } ) | \geq w _ { q } \cdot M ,
$$

where clients $f , g$ are backlogged during the time $[ t _ { 1 } , t _ { 2 } )$

Proof. Consider at time 0 the client f sends a list of requests which cannot fit in the memory at once. Because of workconserving, client $f$ will fill the whole running batch. In this case, client $f$ is backlogged, and any new query is not processed until the existing queries finish processing. Assume that all existing queries finish at time $T _ { \ast }$ , and that at time ε with ε close to $0 ,$ a second client $g$ sends another batch of requests. Now during the time interval [ε, T], both clients $f , g$ are backlogged since there exist queries from both clients in the queue. At time $T _ { \ast }$ , client f received service from the first batch of processing, which can be up to $w _ { q } \cdot M$ if the memory is luckily fully utilized. Thus we have

$$
W _ { f } ( \mathfrak { E } , T ) = w _ { q } \cdot M .
$$

On the other hand, client g did not receive any service during the time period [ε,T]. Thus $W _ { g } ( \mathfrak { E } , T ) = 0$ . In this case, we have constructed an instance with

$$
| W _ { f } ( t _ { 1 } , t _ { 2 } ) - W _ { g } ( t _ { 1 } , t _ { 2 } ) | \ge w _ { q } \cdot M .
$$

Theorem 4.11. Let $A ( r )$ and $D ( r )$ denote the arrival time and dispatch time ofa request r. Assume there are in total n clients, $\forall t _ { 1 } , t _ { 2 }$ , if at $t _ { 1 } ,$ , a clientfis not backlogged and has no requests in the running batch, then the next request $r _ { f }$ with $t _ { 1 } < A ( r _ { f } ) < t _ { 2 }$ will have its response time bounded:

$$
D ( r _ { f } ) - A ( r _ { f } ) \leq 2 \cdot ( n - 1 ) \cdot { \frac { \operatorname* { m a x } \bigl ( w _ { p } \cdot L _ { i n p u t } , w _ { q } \cdot M \bigr ) } { a } }\tag{3}
$$

Here a is the lower bound ofthe capacity in Definition 4.10.

Proof. Let the counter for $f$ be $c _ { f }$ after line 13 for $r _ { f } .$ . Before $D _ { r _ { f } } .$ , since $r _ { f }$ is always in the queue, the counter for f will not be lifted. Since there is no running batch of f in the server, line 21 will select $r _ { f }$ to be the next one for $f .$ Lemma 4.3 shows that for any other client $\mathrm { g } ,$

$$
c _ { g } - c _ { f } < \operatorname* { m a x } ( w _ { p } \cdot L _ { i n p u t } , w _ { q } \cdot M ) .
$$

In the worst case where these counters are incremented sequentially, it will take at most $2 * \left( n - 1 \right) * \frac { \operatorname* { m a x } \left( w _ { p } \cdot L _ { i n p u t } , w _ { q } \cdot M \right) } { a }$ Thus, giving a bound for the dispatch time of $r _ { f } . \quad \quad \sqcup \quad \quad \quad \bigsqcup$

Theorem 4.9. If a client f is backlogged during time interval $[ t _ { 1 } , t _ { 2 } )$ ,for any client g, there is

$$
W _ { f } ( t _ { 1 } , t _ { 2 } ) \geq W _ { g } ( t _ { 1 } , t _ { 2 } ) - 4 U .
$$

Here U is the upper bound from Equation (2).

Proof. If g is not backlogged during the entire $[ t _ { 1 } , t _ { 2 } )$ , then $W _ { g } ( t _ { 1 } , t _ { 2 } ) \le U$ , the theorem trivially holds. Next, assume $g$ is backlogged at some point during $[ t _ { 1 } , t _ { 2 } )$ . Let $t _ { 1 } ^ { \prime } , t _ { 2 } ^ { \prime }$ be the first time and the last time $\mathbf { g }$ is backlogged between $[ t _ { 1 } , t _ { 2 } )$ . Since there is no request submitted in $[ t _ { 1 } , t _ { 1 } ^ { \prime } )$ and $[ t _ { 2 } ^ { \prime } , t _ { 2 } )$ , we have

$$
W _ { g } ( t _ { 1 } , t _ { 1 } ^ { \prime } ) \leq U , \quad W _ { g } ( t _ { 2 } ^ { \prime } , t _ { 2 } ) \leq U .\tag{9}
$$

Since $c _ { i } \mathrm { ^ { * } s }$ in Algorithm 2 are non-decreasing,

$$
c _ { f } ^ { ( t _ { 1 } ) } \leq c _ { f } ^ { ( t _ { 1 } ^ { \prime } ) } \leq c _ { f } ^ { ( t _ { 2 } ^ { \prime } ) } \leq c _ { f } ^ { ( t _ { 2 } ) } ,\tag{10}
$$

$$
c _ { g } ^ { ( t _ { 1 } ) } \leq c _ { g } ^ { ( t _ { 1 } ^ { \prime } ) } \leq c _ { g } ^ { ( t _ { 2 } ^ { \prime } ) } \leq c _ { g } ^ { ( t _ { 2 } ) } .
$$

According to Lemma 4.3 there is,

$$
c _ { g } ^ { ( t _ { 2 } ^ { \prime } ) } \leq c _ { f } ^ { ( t _ { 2 } ^ { \prime } ) } + U , \quad c _ { g } ^ { ( t _ { 1 } ^ { \prime } ) } \geq c _ { f } ^ { ( t _ { 1 } ^ { \prime } ) } - U .\tag{11}
$$

By Equation (10) and Equation (11):

$$
c _ { g } ^ { ( t _ { 2 } ^ { \prime } ) } \leq c _ { f } ^ { ( t _ { 2 } ) } + U , \quad c _ { g } ^ { ( t _ { 1 } ^ { \prime } ) } \geq c _ { f } ^ { ( t _ { 1 } ) } - U .
$$

Since $W _ { g } ( t _ { 1 } ^ { \prime } , t _ { 2 } ^ { \prime } ) \leq c _ { g } ^ { ( t _ { 2 } ^ { \prime } ) } - c _ { g } ^ { ( t _ { 1 } ^ { \prime } ) }$ , there is

$$
W _ { g } ( t _ { 1 } ^ { \prime } , t _ { 2 } ^ { \prime } ) \leq c _ { f } ^ { ( t _ { 2 } ) } - c _ { f } ^ { ( t _ { 1 } ) } + 2 U .
$$

Combine with Equation (9), there is:

$$
\begin{array} { r l } & { W _ { g } ( t _ { 1 } , t _ { 2 } ) = W _ { g } ( t _ { 1 } , t _ { 1 } ^ { \prime } ) + W _ { g } ( t _ { 1 } ^ { \prime } , t _ { 2 } ^ { \prime } ) + W _ { g } ( t _ { 2 } ^ { \prime } , t _ { 2 } ) } \\ & { \qquad \leq c _ { f } ^ { ( t _ { 2 } ) } - c _ { f } ^ { ( t _ { 1 } ) } + 4 U . } \end{array}
$$

Since f is backlogged during $( t _ { 1 } , t _ { 2 } )$

$$
W _ { f } ( t _ { 1 } , t _ { 2 } ) = c _ { f } ^ { ( t _ { 2 } ) } - c _ { f } ^ { ( t _ { 1 } ) }
$$

Thus:

$$
W _ { f } ( t _ { 1 } , t _ { 2 } ) \geq W _ { g } ( t _ { 1 } , t _ { 2 } ) - 4 U
$$

Theorem 4.13. (Fairness for non-overloaded clients) For any time interval $[ t _ { 1 } , t _ { 2 } )$ , we claim thefollowing.

Assume a client f is not backlogged at time t<sub>1</sub> and for any time interval $[ t , t _ { 2 } ) , t _ { 1 } \leq t < t _ { 2 }$ , f has requested services less than $\frac { T ( t , t _ { 2 } ) } { n ( t , t _ { 2 } ) } - 5 U$ , where $T ( t , t _ { 2 } )$ is the total services received for all clients during the interval $\left[ t , t _ { 2 } \right)$ , $\mathbf { \Omega } _ { l } ( t , t _ { 2 } )$ is the number ofclients that have requested services during the interval, and $U$ is the upper boundfrom Equation (2).

Then, all ofthe services requestedfrom f during the interval $[ t _ { 1 } , t _ { 2 } )$ will be dispatched.

Proof. We prove by contradiction. Assume there is a request from f that has not been dispatched in $t _ { 2 } .$ , i.e., f is backlogged at $t _ { 2 }$ . Since $f$ is not backlogged at $t _ { 1 } .$ , there exists a (nonempty) set of time steps such that $f$ becomes backlogged. We let t be the largest element in the set, i.e. $f$ is backlogged at any time in $\left[ t , t _ { 2 } \right)$ . We claim that $\begin{array} { r } { W _ { f } ( t , t _ { 2 } ) \geq \frac { T ( t , t _ { 2 } ) } { n ( t , t _ { 2 } ) } - 4 U } \end{array}$

From the pigeonhole principle, there is at least one client g who has received services $\begin{array} { r } { W _ { g } ( t , t _ { 2 } ) \geq \frac { T ( t , t _ { 2 } ) } { n ( t , t _ { 2 } ) } } \end{array}$ $\operatorname { I f } f = g .$ , the claim holds. If not, from Theorem 4.9, we have

$$
W _ { f } ( t , t _ { 2 } ) \geq W _ { g } ( t , t _ { 2 } ) - 4 U \geq \frac { T ( t , t _ { 2 } ) } { n ( t , t _ { 2 } ) } - 4 U .
$$

Since $f$ swicthes from non-backlogged to backlogged at $t ,$ requests sent before t at most contributes a U increase in $W _ { f } ( t , t _ { 2 } )$ . Thus, requests sent in $\left( t , t _ { 2 } \right)$ at least contribute $\mathrm { t o } \ { \frac { T ( t , t _ { 2 } ) } { n } } - 5 U$ , which contradicts to the assumption in the theorem. □

## B Advanced VTC Variants

This section presents additional experiments on various variants of VTC. Appendix B.1 evaluate weighted VTC, which is introduced in Section 4.3. In Appendix B.2, we show concretely how VTC can be tailored to specific cost functions, using a profiled service cost function as an example. In $\mathsf { A p - }$ pendix B.3, we include more analysis of VTC with length prediction, which is introduced in Section 4.4. We empirically show its effectiveness in obtaining a better service discrep ancy.

For all experiments shown in this section, we run Llama-2- 7b on A10G (24GB), using the memory pool of 10000 tokens for KV cache.

## B.1 VTC for Weighted Fairness

Figure 16 demonstrates the effectiveness of the weighted VTC in managing clients with varied priority levels. We conducted a test using a synthetic workload involving four overloaded clients. The results depicted in Figure 16a were achieved using standard VTC, which illustrates the comparable levels of service received by all four clients. In contrast, Figure 16b, which was obtained through the application of weighted VTC, shows differentiated service levels. The clients were assigned weights of 1, 2, 3, and 4, respectively, and the resulting service distribution closely adhered to these ratios.

![](images/b48447c8d8c8d4af086ff964a91a6ee6c5c8adafc99e289dbffa3fab5c420a8f.jpg)

![](images/720faf46463e8c132c9d20f2653cd40e783520cf809c399c08f4672789d68c08.jpg)  
(a) VTC  
(b) Weighted VTC  
Figure 16: Received service during the 10 minutes of the synthetic overloaded workload with input and output length both at 256. The figure on the left is obtained through standard VTC. The figure on the right is obtained through weighted VTC with weights 1:2:3:4 for the 4 clients.

## B.2 VTC with Profiled Cost Function

In this section, we demonstrate the generalizability of the token cost function used in VTC (see Section 4.2) by using a profiled service cost function.

To match our experimental setup, we profiled the inference time for Llama-2-7b on an A10G (24GB) across various conditions, as shown in Figure 17. We employed a batch size that utilizes the entire memory pool for each data point corresponding to specific input and output lengths. Consequently, shorter lengths allow for larger batch sizes, while longer lengths necessitate smaller ones. The prefill time is determined by dividing the total prefill time of the batch by the batch size. Similarly, the decode time is calculated by dividing the time taken to decode all tokens in the batch by the batch size. The function $h ( n _ { p } , n _ { q } )$ is defined as the sum of prefill and decode times for the data point with input length $n _ { p }$ and output length $n _ { q } .$

When considering the same total number of input and output tokens, the decode time for scenarios involving all output tokens is about 2 to 5 times the prefill time for scenarios involving all input tokens. The profiled cost function does not follow a linear model. We proceeded to fit the profiled data points and adjusted the coefficients to derive the following cost function:

$$
h ( n _ { p } , n _ { q } ) = 2 . 1 \cdot n _ { p } + n _ { q } + 0 . 0 4 \cdot n _ { p } n _ { q } + 0 . 0 3 2 \cdot n _ { q } ^ { 2 } + 1 1 . 4 6
$$

We conducted real trace experiments using this profiled cost function as the metric, the results of which are presented in Table 3. The disparity between VTC and other baseline methods is insignificant because clients with low request rates, when starved, do not substantially impact the overall service difference. However, as observed in Figure 18, VTC successfully maintains low response times for clients with low request rates, a feat not matched by other baselines except for LCF. In the case of LCF, clients with consistently high request rates face undue penalties, resulting in excessively high response times. We reinforce our findings by assessing the profiled cost function on a synthetically overloaded workload to highlight the differences between VTC and FCFS, as shown in Table 4.

![](images/96f86c4943b35af56e06b67694aafa87d7436649fe2aeb97c7e5f44acb2dc085.jpg)  
(a) Prefill Time

![](images/019b071ac60ccd916e8983223fafc2eac4c3aadc9fd6b4af0577353d0c2ea803.jpg)  
(b) Decode Time  
Figure 17: Profiled prefill and decode time in different settings. For each data point, the batch size is set to the maximum to fulfill the memory pool (full utilization). The prefill time and decode time are all divided by the batch size. For the figure on the right, the legend for each curve denotes its number of input tokens.

The results empirically show that VTC can achieve fairness using a customized cost function. However, our goal is not to determine the optimal cost function or pricing model, as these can vary based on numerous factors in a production environment and may change over time. The investigation into the cost function and pricing model is designated for future research.

<table><tr><td>Scheduler</td><td>Max Diff</td><td>Avg Diff</td><td>Diff Var</td><td>Throu</td><td>Isolation</td></tr><tr><td>FCFS</td><td>743.23</td><td>457.29</td><td>26645.42</td><td>777</td><td>No</td></tr><tr><td>LCF</td><td>709.35</td><td>384.78</td><td>23299.20</td><td>778</td><td>Some</td></tr><tr><td>VTC</td><td>707.35</td><td>368.74</td><td>21918.67</td><td>780</td><td>Yes</td></tr><tr><td>VTC(predict)</td><td>617.22</td><td>337.05</td><td>11803.41</td><td>778</td><td>Yes</td></tr><tr><td>VTC(oracle)</td><td>387.43</td><td>277.18</td><td>4541.57</td><td>783</td><td>Yes</td></tr><tr><td>RPM(5)</td><td>230.78</td><td>151.00</td><td>823.15</td><td>340</td><td>Some</td></tr><tr><td>RPM(20)</td><td>445.34</td><td>270.51</td><td>5938.52</td><td>694</td><td>Some</td></tr><tr><td>RPM(30)</td><td>801.16</td><td>377.22</td><td>25980.39</td><td>747</td><td>Some</td></tr></table>

Table 3: Results run on real workload under the profiled cost function introduced in Appendix B.2. The service difference is counted by summing the service difference between each client and the client who received the maximum services. Throughput is the total number of tokens (including input and output tokens) processed divided by the total execution time.

<table><tr><td>Scheduler</td><td>Max Diff</td><td>Avg Diff</td><td>Diff Var</td><td>Throughput</td></tr><tr><td>FCFS</td><td>323.18</td><td>317.13</td><td>15.98</td><td>876</td></tr><tr><td>VTC</td><td>137.27</td><td>74.87</td><td>2819.40</td><td>900</td></tr><tr><td>VTC(oracle)</td><td>4.28</td><td>0.34</td><td>0.91</td><td>893</td></tr></table>

Table 4: Results run on the synthetic overloaded workload with 2 clients under the profiled cost function introduced in Appendix B.2. The work difference is counted by summing the work difference between each client and the client who received the maximum services.

## B.3 VTC with Length Prediction

The adapted pseudocode for VTC with length prediction is detailed in Algorithm 3. In line 25, the cost associated with the predicted number of output tokens is preemptively calculated. Lines 32-37 describe the adjustments made to the cost to correspond with the actual number of output tokens produced.

Figure 19 demonstrates how length prediction reduces service discrepancies among clients in a synthetic workload scenario where all clients are overloaded. "VTC (oracle)" refers to a simulation using a predictor with 100% accuracy. "VTC (±50%)" simulates a predictor that randomly selects a value within 50% of the actual output length, either above or below. While standard VTC ensures that the absolute differences in services received by clients remain bounded and do not grow over time, VTC with length prediction significantly lowers these differences throughout the test period, even with a prediction error margin of 50%. Table 5 and Table 6 provide quantitative assessments of the service discrepancies among overloaded clients under the same conditions.

<table><tr><td>Scheduler</td><td>Max Diff</td><td>Avg Diff</td><td>Diff Var</td><td>Throughput</td></tr><tr><td>VTC</td><td>192.88</td><td>103.77</td><td>6981.24</td><td>893</td></tr><tr><td>VTC (±50%)</td><td>33.98</td><td>12.54</td><td>111.94</td><td>904</td></tr><tr><td>VTC (oracle)</td><td>5.87</td><td>0.51</td><td>1.71</td><td>895</td></tr></table>

Table 5: Results run on 10-minute synthetic workload same with Figure 19 for 2 clients. The service difference is counted by summing the work difference between each client and the client who received the maximum services. Throughput is the total number of tokens (including input and output tokens) processed divided by the total execution time.

## C Discussions

## C.1 VTC Integration in Real Systems

In Algorithm 2, we have shown an example of VTC integration with continuous batching. In implementation, VTC integration should be a simple change in the request scheduler. Generally, for an existing serving system, there are three modules that need to be modified. First, the monitoring stream handles counter-lifting when a new request comes, as shown in Algorithm 4, which is the same as in Algorithm 2. Second, when new tokens have been processed, the counters should be updated according to a pre-defined cost function as discussed in Section 4.2. Third, when new requests need to be selected for processing, we schedule the request from a user with the lowest counter first. The added modules are demonstrated in Algorithm 4. We are assuming a customized cost function $h ( n _ { p } , n _ { q } )$ as introduced in Section 3.1. At line 22, $n _ { p } ^ { r } , n _ { q } ^ { r }$ denote the number of processed input and output tokens, and $n _ { p } ^ { r ( o l d ) } , n _ { q } ^ { r ( o l d ) }$ denote the number of processed input and output tokens before processing the new tokens.

![](images/4c09cb62721f95be8fe1b0f522c6bd43f1065f78806b423391b9421cc2d76393.jpg)  
(a) VTC (oracle)

![](images/84c431fd457a6dd22aa0d3a51089f9590e8a5f772433f69ad893550f829b1212.jpg)  
(b) VTC

![](images/70c8e8f8326d1f8465104a781aad82f6707c7a3c88786902518012e38d54a146.jpg)  
(c) RPM(20)

![](images/f36a3366815a84f7e7a5cb9610a7f577b76fcff85b1fd46f13d64d957a849676.jpg)  
(d) RPM(30)

![](images/3024ddeb3b91b641cd306478484b5b363d4555da685c02a5e50c7f5cbeaf096d.jpg)  
(e) FCFS

![](images/13ea598be9522ffba5c1aa2f75f100fe17a2aa5811f9fcdd6028341a0488db96.jpg)  
(f) LCF  
Figure 18: Response time of the 27 clients during the 10 minutes of real trace simulation using different schedulers. The VTC style schedulers are using the profiled cost function introduced in Appendix B.2. There are some curves that show disconnected because, during some periods, a client may have no requests served. Requests distribution see Figure 11.

Those modules for maintaining the virtual token counters and selecting requests according to the counters could be additive features of an existing serving system. However, in some cases, VTC is possibly in conflict with a scheduling algorithm that optimizes performance while being against fairness. Cache-aware scheduling introduced in [54] is an example in which requests with shared prefixes will always be prioritized. A natural solution to combine the two is adding a policy of switching between the two schedulers by setting tolerable fairness bounds. We leave such exploration as future research.

![](images/58a4589d6b63606a64c7aa721bac54023dc1e961e0291daf15842d783dafbef5.jpg)  
(a) 2 Clients

![](images/258716ab802ed05f11e41a303df52039c194f7b8d1a069f69fd1c9164d375290.jpg)  
(b) 8 Clients

Figure 19: The figures illustrate the maximum difference in accumulated service received by clients during a 10-minute period of synthetic workload, where both the input and output lengths are set at 256. The left figure is derived from a simulation involving two clients, while the right figure comes from a simulation involving eight clients. In both scenarios, the request rate for each client surpasses the available capacity, resulting in continuous backlogging of each client.
<table><tr><td>Scheduler</td><td>Max Diff</td><td>Avg Diff</td><td>Diff Var</td><td>Throughput</td></tr><tr><td>VTC</td><td>322.16</td><td>162.20</td><td>5151.49</td><td>875</td></tr><tr><td>VTC (± 50%)</td><td>99.43</td><td>66.32</td><td>487.10</td><td>875</td></tr><tr><td>VTC (oracle)</td><td>43.23</td><td>36.34</td><td>56.52</td><td>875</td></tr></table>

Table 6: Results run on 10-minute synthetic workload same with Figure 19 for 8 clients. The service difference is counted by summing the work difference between each client and the client who received the maximum services. Throughput is the total number of tokens (including input and output tokens) processed divided by the total execution time.

![](images/2320dcb02e558b0e3b4d13d06d41aa4e1508a1a7fdbf5900c899e4553edeed74.jpg)

![](images/6665230535e3e014df6b0fc94a48e47fdb8f8448b334b15b78a9b5d86cd5d370.jpg)  
Figure 20: Request input and output length distribution in the real workload trace during the sampled 10 minutes duration with re-scale. The average input length is 136, and the average output length is 256. The input and output lengths have the range of [2, 1021] and [2, 977], respectively.

## C.2 Adapted Deficit Round Robin

We have briefly discussed in Section 2.3 why Deficit Round Robin (DRR) cannot be directly applied. In this section, we discuss an adaptation of Deficit Round Robin [45] and show it is equivalent to our proposed VTC scheduler.

Algorithm 3 VTC with Length Prediction   
Input: request trace, input token weight $w _ { p } ,$ , output token   
weight $w _ { q } ,$ upper bound from Equation (2) denoted as $U .$   
1: let current batch $B \gets \emptyset$   
2: let $c _ { i } \gets 0$ for all client i   
3: let Q denote the waiting queue, which is dynamically   
changing.   
4: ▷ with monitoring stream:   
5: while True do   
6: if new request r from client u arrived then   
7: if not $\exists r ^ { \prime } \in Q , c l i e n t ( r ^ { \prime } ) = u$ then   
8: if $Q = \emptyset$ then   
9: let $l \gets$ the last client left $Q$   
10: $c _ { u } \gets \operatorname* { m a x } \{ c _ { u } , c _ { l } \}$   
11: else   
12: $P \gets \{ i | \exists r ^ { \prime } \in Q , c l i e n t ( r ^ { \prime } ) = i \}$   
13: $c _ { u } \gets \operatorname* { m a x } \{ c _ { u } , \operatorname* { m i n } \{ c _ { i } | i \in P \} \}$   
14: $Q  Q + r$   
15: ▷ with execution stream:   
16: while True do   
17: if can\_add\_new\_request() then   
18: $B _ { n e w }  \emptyset$   
19: while True do   
20: let $k \gets \arg \operatorname* { m i n } _ { i \in \{ c l i e n t ( r ) | r \in Q \} } c _ { i }$   
21: let r be the earliest request in $Q$ from $k .$   
22: if r cannot fit in the memory then   
23: Break   
24: $c _ { k }  c _ { k } + w _ { p }$ · input\_lengt $h ( r )$   
25: $c _ { k }  c _ { k } + w _ { q }$ · predicted\_output\_length(r)   
26: $B _ { n e w }  B _ { n e w } + r$   
27: $Q  Q - r$   
28: forward\_prefill $( B _ { n e w } )$   
29: $B  B + B _ { n e w }$   
30: forward\_decode(B)   
31: ▷ Adjust the cost of output tokens   
32: for each $r \in B$ do   
33: δ ← out put\_len(r) − predicted\_out put\_len(r)   
34: if $\delta > 0$ then   
35: $c _ { c l i e n t ( r ) } \gets c _ { c l i e n t ( r ) } + w _ { q }$   
36: if r is finished and $\delta < 0$ then   
37: $c _ { c l i e n t ( r ) } \gets c _ { c l i e n t ( r ) } + w _ { q } \cdot \delta$   
38: B ← filter\_finished\_requests(B)

The original DRR can be described as follows:

1. The algorithm maintains a constant $Q ,$ which is the quantum that each client has.

2. Every client maintains a variable $C _ { i }$ that represents its deficit, which is initialized as 0.

3. On each round, the algorithm visits each client with a non-empty queue and schedules its requests as many as possible if the incurred cost P is less than or equal to $Q + C _ { i } .$ The $C _ { i }$ is then updated to $Q + C _ { i } - P \operatorname { i f } P > C _ { i }$ or $C _ { i } - P$ if else.

Algorithm 4 General VTC   
Input: request trace, input token weight $w _ { p } ,$ output token   
weight $w _ { q } ,$ upper bound from Equation (2) denoted as $U .$   
1: let current batch $B \gets \emptyset$   
2: let $c _ { i } \gets 0$ for all client i   
3: let $Q$ denote the waiting queue, which is dynamically   
changing.   
4: ▷ with monitoring stream:   
5: while True do   
6: if new request r from client u arrived then   
7: if not $\exists r ^ { \prime } \in Q , c l i e n t ( r ^ { \prime } ) = u$ then   
8: if $Q = \emptyset$ then   
9: let $l \gets$ the last client left $Q$   
10: $c _ { u } \gets \operatorname* { m a x } \{ c _ { u } , c _ { l } \}$   
11: else   
12: $P \gets \{ i | \exists r ^ { \prime } \in Q , c l i e n t ( r ^ { \prime } ) = i \}$   
13: $c _ { u } \gets \operatorname* { m a x } \{ c _ { u } , \operatorname* { m i n } \{ c _ { i } | i \in P \} \}$   
14: $Q  Q + r$   
15: ▷ when process new request:   
16: if add\_new\_request() then   
17: let $k \gets \arg \operatorname* { m i n } _ { i \in \{ c l i e n t ( r ) | r \in Q \} } c _ { i }$   
18: let r be the earliest request in $Q$ from $k .$   
19: $Q  Q - r$   
20: original process when selecting $r .$   
21: ▷ when new tokens been processed:   
22: $\begin{array} { r } { c _ { i } \gets c _ { i } + \sum _ { r | c l i e n t ( r ) = i } \left( h ( n _ { p } ^ { r } , n _ { q } ^ { r } ) - h ( n _ { p } ^ { r ( o l d ) } , n _ { q } ^ { r ( o l d ) } ) \right) } \end{array}$

The obstacle to applying DRR in LLM serving is that we do not know how many requests we should schedule to meet the requirement of $P \leq Q + C _ { i }$ since the number of output tokens is unknown in advance.

We then give an adapted version for LLM serving:

1. The algorithm maintains a constant $Q ,$ which is still the quantum that each client has.

2. Every client maintains a variable $C _ { i }$ that represents its debt, which is initialized as 0.

3. In each round, the algorithm processes each client. If $C _ { i } \leq 0 ,$ , it refills $C _ { i }$ by adding $Q$ to it. Should the updated $C _ { i }$ become positive, the algorithm schedules as many requests as possible, such that the cost associated with the prompt tokens P slightly exceeds $C _ { i }$ with the addition of the last scheduled request. After scheduling, P is subtracted from $C _ { i }$   
4. Each time a new token is decoded, the associated cost is deducted from the respective $C _ { i } .$ . Consequently, $C _ { i }$ may become negative, exceeding the value of Q multiple times, and it might require waiting through several

rounds before it can be scheduled again.

Fairness is no longer strictly bounded by Q, yet a smaller $Q$ promotes a tighter constraint. When $Q = \varepsilon$ is extremely small, smaller than the cost of a single prompt token, the algorithms revert to functioning like the VTC algorithm. This is because each round results in one of two outcomes: either all $C _ { i }$ values remain non-positive, prompting another round, or the highest $C _ { i }$ turns positive and the corresponding client is scheduled. The client with the highest $C _ { i }$ is the one who has received the least service, which corresponds to having the smallest virtual counter in VTC.

If a client has no requests in the queue at a given time, it will cease to be refilled once $C _ { i } \geq 0$ . When a new request arrives, its $C _ { i }$ will be within (0, ε], approximating $\operatorname* { m a x } _ { i } C _ { i }$ The $\operatorname* { m a x } _ { i } C _ { i }$ remains within the range of (0,ε] because the algorithm persistently adds ε to $C _ { i }$ to maintain it positive, but then rapidly pulls it back into the negative by scheduling new requests. This process mirrors the counter lift mechanism in VTC.

In addition to its similarity to VTC, practically, simulating repeated round-robin with a small quantum $Q$ is inefficient. Therefore, we focus solely on analyzing VTC in this paper, leaving the discussion of the round-robin simulation here for reference.

## C.3 Future Work

Preemption As we mentioned in Section 2.1, this paper focuses on how to integrate fair scheduling with continuous batching, and leaving an investigation on preemption as an orthogonal future work. But we still would like to discuss how preemption will affect the VTC algorithm, and point out a possible future research on it.

The nature of unpredictable length in a no-preemption framework directly affects the fairness bound in the main theorem Theorem 4.4, which is $U = 2 \operatorname* { m a x } ( w _ { p } \cdot L _ { i n p u t } , w _ { q } \cdot M )$ Intuitively, the worst case occurs when many requests from one client are added, generating a large number of tokens that cannot be preempted. During the process, other clients cannot catch up arbitrarily because the memory is occupied. Essentially, this is caused by an underestimation of a future number of tokens, similarly explained in the ablation study (Section 5.4) and VTC with length prediction (Section 4.4).

In Theorem 4.7, we mentioned that we could restrict the memory usage for each client in the running batch to obtain a better bound. However, this can potentially lower the overall throughput because the memory may not always be fully utilized. Having a preemption mechanism could be a good solution to address the problem of underestimating and tightening the bound. Basically, if the difference in service is larger than a threshold, we can preempt the requests in processing and swap in requests from clients with lower counters.

VTC for distributed systems Integrating VTC in a distributed LLM serving system is an interesting direction for future work. For a distributed setup where there are many replicas of serving engines, we will have a central request dispatcher where we can keep the token counter and enforce the algorithm (this is similar to hierarchical fair sharing [4] in the network domain, and multi-queue fair queuing [19]). The bound now is dependent on the total memory capacity of all the serving engines. However, in the distributed setting, the counter will be updated by different serving engines concurrently, raising the problem of counter synchronization, which will be interesting to explore as a future work.

VTC and Auto-scaling The VTC algorithm does not rely on a constant capacity. Adding and removing GPUs will not affect the algorithm but may need a hierarchical virtual counter as discussed in the paragraph about distributed systems. However, auto-scaling is a possible approach to mitigate the issue of throughput degradation in RPM. The resources can be auto-scaled to fit the fluctuating traffic, but this requires flexible and responsive resource management. Auto-scaling has its own challenges, including operational cost overhead, inaccurate workload prediction, and delays. A combination of VTC and auto-scaling is a future direction worth exploring.