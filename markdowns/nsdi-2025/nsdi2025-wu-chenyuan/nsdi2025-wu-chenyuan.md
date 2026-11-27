# BFTBrain: Adaptive BFT Consensus with Reinforcement Learning

Chenyuan Wu and Haoyun Qin, University of Pennsylvania; Mohammad Javad Amiri, Stony Brook University; Boon Thau Loo, University of Pennsylvania; Dahlia Malkhi, UC Santa Barbara; Ryan Marcus, University of Pennsylvania

https://www.usenix.org/conference/nsdi25/presentation/wu-chenyuan

# This paper is included in the Proceedings of the 22nd USENIX Symposium on Networked Systems Design and Implementation.

April 28–30, 2025 • Philadelphia, PA, USA

978-1-939133-46-5

Open access to the Proceedings of the 22nd USENIX Symposium on Networked Systems Design and Implementation is sponsored by

King Abdullah University of Science and Technology

# BFTBrain: Adaptive BFT Consensus with Reinforcement Learning

Chenyuan Wu University of Pennsylvania

Boon Thau Loo University of Pennsylvania

Haoyun Qin University of Pennsylvania

Dahlia Malkhi UC Santa Barbara

Mohammad Javad Amiri Stony Brook University

Ryan Marcus University of Pennsylvania

## Abstract

This paper presents BFTBrain, a reinforcement learning (RL) based Byzantine fault-tolerant (BFT) system that provides significant operational benefits: a plug-and-play system suitable for a broad set of hardware and network configurations, and adjusts effectively in real-time to changing fault scenarios and workloads. BFTBrain adapts to system conditions and application needs by switching between a set of BFT protocols in real-time. Two main advances contribute to BFT-Brain’s agility and performance. First, BFTBrain is based on a systematic, thorough modeling of metrics that correlate the performance of the studied BFT protocols with varying fault scenarios and workloads. These metrics are fed as features to BFTBrain’s RL engine in order to choose the best-performing BFT protocols in real-time. Second, BFTBrain coordinates RL in a decentralized manner which is resilient to adversarial data pollution, where nodes share local metering values and reach the same learning output by consensus. As a result, in addition to providing significant operational benefits, BFT-Brain improves throughput over fixed protocols by 18% to 119% under dynamic conditions and outperforms state-of-theart learning based approaches by 44% to 154%.

## 1 Introduction

Byzantine fault-tolerant (BFT) consensus protocols are the core engines powering the state machine replication (SMR) paradigm, ensuring that non-faulty replicas execute client requests in the same order, despite the existence of f Byzantine replicas. The ability to tolerate up to f arbitrary failures makes BFT protocols a key component in various distributed systems, including permissioned blockchains [6, 48], distributed file systems [19, 22], locking services [23], firewalls [33, 34], key-value stores [27, 35], and SCADA systems [9, 45].

While various BFT protocols have been proposed (e.g., PBFT [18, 19], Zyzzyva [46], CheapBFT [43], Prime [4], SBFT [40] and HotStuff-2 [52]), there is no one-size-fits-all solution. The performance ranking of BFT protocols varies significantly depending on client workloads, network configurations, and application needs. For example, protocols that reduce message complexity by increasing communication phases exhibit better throughput but worse latency. In addition, adversarial behaviors in the system also affect the best-performing protocol choice. The lack of a clear “winner” among BFT protocols makes it difficult for application developers to choose one and may invalidate their choice if workloads or attacks change. This is exacerbated in blockchain systems where application workloads and potential attacks are diverse and dynamic [37].

To address this challenge, two prior systems, Abstract [8, 38] and ADAPT [10] have been proposed. Both systems combine multiple protocols under a single framework and switch between protocols adaptively in real-time. Specifically, Abstract creates an adaptive framework whereby there is a predefined switching order of BFT protocols. If one protocol does not make sufficient progress, it is aborted and the next protocol in the predefined order is selected. Such an approach lacks flexibility and is unlikely to work in all scenarios.

ADAPT enhances protocol selection using supervised learning, but it faces operational limitations. First, it relies on a single replica to collect data, train the machine learning model, and then distribute the decision to all other replicas. In a Byzantine environment, such centralized control is not realistic and runs counter to the entire BFT approach. Second, its requirement for prolonged upfront data collection and supervised learning hinders its ability to adapt to unforeseen conditions and workloads. Lastly, as our experiments will demonstrate, ADAPT’s incomplete feature space design renders it ineffective under diverse fault scenarios.

To embrace the idea of a multi-protocol BFT engine while considerably enhancing its practicality, we propose BFTBrain, a reinforcement learning (RL) based BFT system. At a high level, given a performance metric to optimize, BFTBrain smartly switches between a set of BFT protocols at run-time under dynamic workloads. BFTBrain is practical in two aspects — it not only maintains adaptivity under various adversarial behaviors, but also provides significant operational benefits when deployed on different hardware and system configurations: instead of manually choosing from multiple alternative systems for deployment, or running a prolonged data collection process prior to the deployment, BFTBrain only requires running one system that automatically re-configures itself to implement a top-performing protocol in real-time.

To leverage RL, BFTBrain measures in real-time performance metrics obtained locally by replicas. Beyond standard metrics like commit throughput, BFTBrain employs finegrained metrics that offer deeper performance insights, such as the ratio of requests that are committed in the fast path of dual-path protocols, the number of received messages per slot, and the interval between consecutive leader proposals. These new metrics are measured in a distributed manner and serve as features for BFTBrain’s RL engine. By modeling the selection of a BFT protocol as a contextual multi-armed bandit problem, the RL engine strategically tests different protocols at run-time to learn which ones are well-suited to the current system conditions. BFTBrain coordinates RL in a decentralized manner, where nodes share local features/rewards by consensus and reach the same learning output, achieving resilience to adversarial data pollution. Our extensive evaluation shows that BFTBrain significantly outperforms fixed protocols and existing adaptive systems in dynamic workloads and faults.

Specifically, this paper makes the following contributions. BFT based on reinforcement learning. To our best knowledge, BFTBrain is the first BFT system that utilizes reinforcement learning to achieve run-time adaptability. It does not rely on a lengthy data collection process prior to every deployment and effectively adapts to unforeseen system conditions.

Adaptivity to fault scenarios. BFTBrain is the first BFT consensus system that not only automatically adapts to dynamic user workloads under a broad set of hardware and system configurations, but also adapts to various fault scenarios.

Dissecting BFT performance. Through a suite of workload and fault parameters, we conducted a large-scale study examining the relationship between protocol algorithmic design and performance, encompassing a wide range of well-known BFT protocols, including PBFT, Zyzzyva, CheapBFT, Prime, SBFT, and HotStuff-2. Our experiments highlight the vast state space, rendering existing solutions impractical.

Prototype and experimental evaluation. We developed a prototype of BFTBrain and integrated it with the six BFT protocols listed above. Our CloudLab evaluation demonstrates that BFTBrain improves throughput by 18%-119% over fixed protocols under dynamic conditions and outperforms the stateof-the-art learning-based approach by 44%-154% depending on how many data are polluted by adversaries.

## 2 Landscape of BFT Performance

To motivate BFTBrain, we first conduct an in-depth performance study to examine how various BFT protocols perform under different conditions. The key takeaway is that no single BFT protocol is always “better” or “worse” than others, but rather that different protocols perform better/worse than others under different circumstances.

Table 1: Our observed best-performing BFT protocols under different conditions. The advantage over the second-best protocol is shown in the last column.
<table><tr><td>f</td><td># of absentees</td><td>request size</td><td>proposal slowness</td><td>best protocol</td></tr><tr><td>1</td><td>0</td><td>4KB</td><td>0ms</td><td>Zyzzyva (15.6%)</td></tr><tr><td>4</td><td>0</td><td>4KB</td><td>0ms</td><td>Zyzzyva (34.3%)</td></tr><tr><td>4</td><td>0</td><td>100KB</td><td>0ms</td><td>CheapBFT (8.5%)</td></tr><tr><td>4</td><td>4</td><td>4KB</td><td>0ms</td><td>CheapBFT (13.1%)</td></tr><tr><td>4</td><td>0</td><td>0KB</td><td>20ms</td><td>HotStuff-2 (45.4%)</td></tr><tr><td>4</td><td>0</td><td>1KB</td><td>20ms</td><td>HotStuff-2 (44.8%)</td></tr><tr><td>4</td><td>0</td><td>0KB</td><td>100ms</td><td>Prime (16.9%)</td></tr><tr><td>1</td><td>0</td><td>0KB</td><td>20ms</td><td>Prime (71.5%)</td></tr></table>

## 2.1 Comparing Representative BFT Protocols

We picked six representative BFT protocols as our exploration targets: PBFT [18], Zyzzyva [46], CheapBFT [43], Prime [4], SBFT [40], and HotStuff-2 [52]. All six protocols are leader-based, working in the partial synchrony settings with networks of $n = 3 f + 1$ nodes<sup>1</sup>. Detailed background on these protocols is provided in Appendix A. These protocols and the benchmarking tools were implemented under a common software framework Bedrock [5]; hence, our evaluation below focuses on the impact of algorithmic logic of these protocols on performance, rather than the effect of the implementation details of a specific system.

Our experiments were conducted on CloudLab [28] where each replica is an xl170 bare metal server. We ran these six protocols under diverse workloads and fault scenarios, and compared their average throughput during 120 second runs that were stably reproduced 10 times. For a fair comparison, the common internal parameters (e.g., batch size and viewchange timer) of all six protocols were configured with the same values. For simplicity and facilitating protocol switching, as described in later sections, we added f extra replicas to the original CheapBFT acting as active replicas (see [43]). This approach affects the hardware resource consumption and scalability of the original CheapBFT, but does not change its performance under our setups. We also emulated the overhead of the trusted subsystem CASH by injecting 60 µs delay for creating and verifying message certificates.

Table 1 summarizes our evaluation results. Importantly, it demonstrates that no single protocol dominates in all conditions. The first four columns indicate the workloads and fault scenarios: system size, number of non-responsive nodes, client request size, and slowness of leader proposals; a more detailed description is provided in Section 4.2. The last column shows the best-performing protocol under each condition as well as its relative percentage advantage in throughput over the second-best protocol; the throughput of all six protocols under each condition is provided in Appendix D.1.

It is worth underscoring that a “slowness-attack”, capturing the interval between two consecutive leader proposals, appears in many studies [4, 8, 23]. It captures a Byzantine attack where a malicious leader deliberately postpones its proposal before the view-change timer expires. In addition, it could also happen naturally in a heterogeneous deployment, where a leader has weaker compute or network resources compared to other replicas. Below, we navigate through the table and explain the insights behind the results.

Row 1-3. The first three rows are in an ideal world where every replica is benign and responsive, with no obvious slowness in leader proposals, while varying the network and request sizes. When n = 4 (f = 1) and the request size is 4KB, Zyzzyva outperforms the next best protocol CheapBFT by 15.6%. When increasing the network size to n = 13 (f = 4), Zyzzyva outperforms CheapBFT by 34.3%. However, when the request size increases to 100KB, a flip of ranking occurs: CheapBFT becomes the best-performing protocol and outperforms the second best protocol HotStuff-2 by 8.5%, which then slightly outperforms Zyzzyva. The comparison of rows 2 and 3 suggests that different protocols have different “sweet spots” depending on the request size and quorum size. When requests are small, optimistically waiting for 3f + 1 votes is reasonable, but when requests become larger, waiting for the slowest f nodes to vote on a leader proposal takes a long time, especially when f is large. In the latter scenario, protocols that only need 2f + 1 replicas to vote on the leader proposal perform better, even at the cost of an extra phase of exchanging small hashes and extra computation. Note that due to the separation of transaction dissemination from consensus logic, only the leader proposals contain the actual requests.

Two of the protocols we studied require a 3f + 1 quorum in their fast paths: Zyzzyva and SBFT. Across rows 1 to 3 in Table 1, Zyzzyva’s performance leads or almost equals SBFT since it has fewer phases of communication. However, we found that with weaker clients, SBFT outperforms Zyzzyva in some cases. More specifically, we reran row 1 on a different hardware setup, where the client machine (which hosts mul tiple client threads) is configured with fewer CPU cores and higher network latency: this is done by limiting the available CPU cores on a 10-core machine to 6 using taskset and injecting an extra 20ms RTT. In this new setup, SBFT outperforms Zyzzyva by 8.5%. These two protocols demonstrate a design trade-off between the number of phases and the choice of commit collector. Since SBFT moves the collector role from clients to certain replicas, it is beneficial when clients have weak network connectivity and compute power.

Row 4. Row 4 demonstrates the effect of non-responsive replicas, referred to as absentees in the table. When certain replicas are non-responsive, the performance of dual-path protocols is adversely impacted, since a slow path is activated only after a timer expiration when failing to gather 3 f + 1 votes on the fast path. Conversely, single-path protocols are less impacted and even have better performance due to fewer message validations and less bookkeeping. In this setting, CheapBFT is the best-performing protocol in our evaluation, which outperforms the next best protocol HotStuff-2 by 13.1% since it has fewer phases of communication. Due to their slow paths, Zyzzyva and SBFT become the bottom-performing protocols. It is worth mentioning that in our evaluation, HotStuff-2 is equipped with a reputation-based leader rotation mechanism, Carousel [24], which tracks active replica participation via their signed votes during the committed chain prefix in order to select the next leaders. For a HotStuff-2 implementation without leader reputation mechanisms, CheapBFT will outperform it by an even larger margin, since it suffers from a non-responsive leader periodically.

Row 5-8. Row 5-8 evaluate different degrees of proposal slowness, representing a Byzantine world where malicious leaders might deliberately slow down the system. When the slowness is as low as 20ms and f is large, HotStuff-2 outperforms all other protocols by up to 45.4%. This is due to HotStuff-2’s routine leader rotation, which is made possible with low cost by its linear responsive view-change and alleviates the impact of slow nodes elected as leaders. Although Prime also replaces slow leaders proactively, it has more phases and higher communication complexity than HotStuff-2 (i.e., 6 phases and quadratic complexity compared to 2 phases and linear complexity), resulting in worse performance. However, when the slowness further increases to 100ms, or when the network size reduces from 13 to 4 (f = 4 to f = 1), the ranking flips: Prime outperforms HotStuff-2 by 16.9%-71.5%. This happens since Prime replaces any deliberately slow leader with a stable benign leader. In Prime, each node measures the actual turnaround time to the leader, which is independent of the system load, and compares it with the acceptable turnaround time, which is a function of the RTT between correct servers. In HotStuff-2, when the network is small or slowness is high, slow nodes are being rotated in as leaders routinely, causing considerable slowness. This outweighs the benefits of HotStuff-2’s simpler and linear communication pattern, resulting in sub-optimal performance.

These experiments demonstrate a complex trade-off between design principles of different BFT protocols. Thus, when conditions change dynamically, no single protocol outperforms others in all scenarios.

## 2.2 The Case for Reinforcement Learning

Since no single BFT protocol is dominant in all scenarios, one could imagine building heuristics or supervised learning models that map conditions to the best-performing protocol, and switching protocols at run-time according to the current perceived conditions. However, such approaches suffer from several drawbacks.

Condition space size. The condition space is too large to search. Table 1 only presents a sample of the space. The complete condition space we monitor consists of 6 dimensions (State 1 and 2 in Section 4.2), where each dimension is either a continuous or discrete variable. Further, each point in the condition space has multiple protocols to experiment with.

Even with coarse-grained sampling and an automated toolkit, it took us more than a week to experimentally explore just a small subset of the condition space. Unfortunately, building good heuristics and supervised models requires complete data, which are hard to obtain.

Hardware and time dependence. The mapping from conditions to the best-performing protocol depends on the underlying hardware and system configuration: when changing from xl170 to m510 instances on CloudLab, or changing from a 13-node network to a 4-node network, the mapping changes. Additionally, we observe that even with the same hardware instance type but across different launches on shared facilities like CloudLab, the sweet spots (in terms of request size) of Zyzzyva and CheapBFT change due to subtle differences in physical machines and network resource availability. Worse yet, network conditions can change over time, rendering any pre-computed mapping on a specific network less useful.

Growing protocol space. When new BFT protocols emerge (e.g., HotStuff-2) or changes are introduced to existing implementations (e.g., DiemBFT-v1 to v4 [1]), any precomputed mapping would need to be recomputed. In other words, one would need to re-collect data and re-craft the heuristics, or recollect data and retrain the supervised model virtually every time a new BFT consensus protocol is proposed.

Reinforcement learning addresses this daunting and complex task, and has shown superior performance in other learned systems [20, 53, 54, 62]. Unlike supervised learning, which assumes training data is complete and requires a separate lengthy data collection process prior to deployment, one can simply plug and play an RL-based system — it learns from its mistakes and optimizes long-term rewards through trials in an online fashion. With reinforcement learning, BFT-Brain can optimize itself to whatever client workloads, faults, hardware, system configurations and BFT protocols present, providing adaptivity and significant operational benefits.

## 3 BFTBrain Overview

We provide an overview of BFTBrain, first outlining its system model followed by its overall reinforcement learning based design.

## 3.1 System Model

In BFTBrain, we assume a system consists of a fixed set of n = 3f + 1 nodes and a finite population of clients, where up to f nodes and any number of clients might experience Byzantine faults. Each node serves two roles simultaneously, validator and learning agent. A validator is responsible for totally ordering the blocks, while a learning agent coordinates online data collection, trains machine learning models, and periodically instructs the companion validator at run-time to replace the current BFT protocol.

When a node is faulty, it can behave arbitrarily in any of its roles. The faulty validators may exhibit standard malicious behavior such as double voting and message suppression or equivocation. We assume a strong adversary that can coordinate the faulty validators to compromise the replicated service. However, we do assume the adversary cannot break the cryptographic techniques. Given our use of machine learning, faulty learning agents could exhibit additional malicious behaviors related to learning, such as being non-responsive (e.g., refuse to exchange its locally measured data with other learning agents), as well as presenting arbitrarily manipulated local data points (i.e., local features and rewards) in order to disrupt the machine learning models on other agents.

Network communication is point-to-point and authenticated. BFTBrain adopts the partial synchrony model [29], where there is a known bound ∆ and an unknown Global Stabilization Time (GST), such that after GST, all transmissions between two correct nodes arrive within time ∆. For two different roles on the same node, we assume their communication in-between is always synchronous.

## 3.2 Design Overview

At a high level, BFTBrain contains three key components: (1) a reinforcement learning algorithm (i.e., the core of the learning agent) that guides the choice of BFT protocols according to the perceived underlying dynamic environment, (2) a coordination protocol that collects data distributedly at runtime, and (3) a switching mechanism that allows BFTBrain to seamlessly transition from one BFT protocol to another while ensuring safety and liveness.

BFTBrain operates in epochs, where each epoch is marked by the completion of k blocks. Here, k is a predefined constant hyper-parameter. Within one epoch, the protocol remains unchanged. When the learning agent finds a protocol candidate, it instructs the validator to use that protocol for the next epoch. We next introduce BFTBrain’s key components and workflow.

Learning agent. BFTBrain’s learning agent models the problem of selecting a BFT protocol as a contextual multi-armed bandit (CMAB) problem [67]: periodically, BFTBrain examines the most recent state of the workload and faults in the system (context), and then selects one of many BFT protocols (arms) in our protocol pool. After making the selection, it observes the performance of the newly selected protocol (reward). To be successful, BFTBrain must balance the exploration of new, untested protocols with exploiting past experience to maximize performance. That is, without a careful balance of exploration and exploitation, BFTBrain risks failing to discover an optimal protocol (too much exploitation), or performing no better than random (too much exploration). We select this CMAB formulation (as opposed to full reinforcement learning) because CMABs are exceptionally wellstudied, enable faster convergence, and many asymptotically optimal algorithms exist to solve them [2, 21]. Details about the learning algorithms are provided in Section 4.

Since BFTBrain operates in a Byzantine environment, a centralized learning agent cannot be trusted. In BFTBrain, each validator process has a companion learning agent running on the same node, and accepts instructions only from its companion learning agent. The learning agents themselves also form a state machine replication. Specifically, they start with the same initial state, i.e., the same random seed of machine learning models. For the same epoch t, as we will show later, different learning agents agree on the same sequence of operations, i.e., training data points where each data point consists of context and reward. With deterministic training, benign learning agents host the same parameters for their machine learning models. As a result, if different learning agents perceive the same context for epoch t + 1, they will render the same decision (i.e., choice of protocol) for epoch t + 1.

![](images/62be51c6f5e72567072b599d0cd880ad1ec692185b33c4d105d3ba2c5bfe4518.jpg)  
Figure 1: Overview of BFTBrain. For readability, we only present the internals of one node i.

Distributed online data collection. In a Byzantine environment, no centralized entity could be trusted to collect training data. Therefore, the learning agents in BFTBrain also participate in a protocol that coordinates distributed data collection in an online fashion. At a high level, for every epoch, each learning agent monitors its local context and reward at runtime, then exchanges them with other agents via a separate instance of BFT consensus independent of the consensus that validators are running. For each epoch, agents form agreement over an aggregation of contexts and rewards that include input from at least a quorum of two-thirds of agents. The consensus algorithm used for forming this agreement is left open for the system designer (note that it is invoked only once per epoch, hence does not need to have high throughput). Once an agreed quorum of local contexts and rewards is obtained, each learning agent can apply the same robustness filter to the quorum in order to get a global context and reward, constituting a training data point. Details about this learning-coordination protocol are provided in Section 5.

Switching BFT protocols. After a BFT protocol is selected by the learning agent, the switching mechanism allows each validator to make use of this protocol for the next epoch. Our switching mechanism is an improvement over Abstract [8], which aborts a BFT instance if a certain progress condition is not met. An epoch in BFTBrain is equivalent to a Backup instance in Abstract. Due to space limits, details on how we switch BFT protocols are provided in Appendix B.

BFTBrain workflow overview. Figure 1 presents an overview of BFTBrain, where each node in the system follows the same workflow as depicted. In the middle of epoch t, when the number of executed blocks reaches a certain watermark, the validator on node i notifies its local learning agent. The learning agent featurizes its current local state (i.e., context) observed in epoch t, and uses it to approximate the next local state stat $\stackrel { \bullet } { e } _ { i } ^ { t + 1 }$ for epoch $t + 1$ . Each agent exchanges $s t a t e _ { i } ^ { t + 1 }$ and its locally measured reward of previous epoch $r e w a r d _ { i } ^ { t - 1 }$ with other agents via the learningcoordination protocol. Therefore, each agent obtains the same global state $s t a t e ^ { t + 1 }$ and reward $r e w a r d ^ { t - 1 }$ . Subsequently, each agent adds the $( s t a t e ^ { t - 1 }$ $p r o t o c o l ^ { t - 1 }$ $r e w a r d ^ { t - 1 } )$ triplet to its experience buffer, and retrains its predictive model $M _ { \Theta }$ based on its experience buffer as well as the chosen algorithm to solve CMAB. Once retrained, the predictive model $M _ { \Theta }$ inferences the performance of each protocol candidate under $s t a t e ^ { t + 1 }$ , and selects $p r o t o c o l ^ { t + 1 }$ that is predicted to have the best performance. The learning agent then informs the validator to switch to $p r o t o c o l ^ { t + 1 }$ for epoch $t + 1$ , the reward of which is then measured locally upon reaching the end of epoch t + 1. The validator only starts epoch $t + 1$ once it receives a decision for that epoch from the companion agent.

The learning agent is designed in a way such that the BFT system is not delayed due to learning. First, within one epoch, when the model undergoes retraining and inference, the parallel validator process still commits blocks simultaneously. Second, with a lightweight model design and limiting the size of the experience buffer, model training and inference can be viewed as a synchronous process. In other words, with a reasonable epoch length, the learning agent can complete protocol selection before the validator finishes its current epoch, without impeding the start of the next epoch.

## 4 Learning Algorithms

This section delves into BFTBrain’s learning algorithms. We first formalize the learning problem and explain the use of Thompson sampling. The state and action space design is then outlined, followed by the predictive model description.

## 4.1 Problem Formulation

BFTBrain formulates the learning problem as a contextual multi-armed bandit (CMAB) problem, where an agent periodically makes decisions in a sequence of epochs. In epoch t, the agent selects an action $a _ { t }$ in its protocol pool based on a provided state $s _ { t } ,$ , and then receives a reward $r _ { t }$ . The agent’s goal is to select actions in a way that minimizes regret, i.e., the difference between the reward sum associated with an optimal selection strategy and the reward sum associated with the chosen actions. CMABs assume that epochs are independent from each other, and that the optimal action depends only on the state s . BFTBrain fits this assumption, since the current choice of protocol does not affect the pattern of workloads and faults in future epochs. Using this CMAB formulation, BFT-Brain allows users to specify any performance metric (e.g., throughput or latency) as the reward function to optimize.

Thompson sampling. Amongst different CMAB algorithms, we select Thompson sampling [2, 21] for its simplicity: at the start of each epoch, the learning agent trains a model based on current experience, and then selects the best action as predicted by the model. In Thompson sampling, instead of selecting the model parameters that are most likely given the training data as used by supervised learning, it samples model parameters proportionally to their likelihood given the training data. More formally, we can define maximum likelihood estimation as finding the model parameters θ that maximize likelihood given experience E: argmax P(θ | E) (assuming a uniform prior). Instead of maximizing likelihood, Thompson sampling simply samples from the distribution P(θ | E). As a result, if we have a lot of data suggesting that our model weights should be in a certain part of the parameter space, our sampled parameters are likely to be in that part of the space. Conversely, if we have only a small amount of data suggesting that our model weights should be in a certain part of the parameter space, we may or may not sample parameters in that part of the space during any given epoch.

## 4.2 State and Action Space

We next list factors that affect the performance of BFT protocols, broadly grouped into workloads, faults, and hardware/system configurations categories, jointly constituting the state space. Within each epoch, each learning agent leverages a window of the last w executed requests to featurize such factors, where w is a constant hyper-parameter.

State 1: Workloads (W). The first category consists of factors that are influenced by application and client dynamics.

W1: Request size. The request size is dependent on the application workload, where some requests contain little data while others are more involved and require updating files with large chunks of data. Although all our candidate protocols separate request dissemination from sequencing (i.e., only the leader proposals contain the actual requests while the remaining messages contain the hash of requests), as described in Section 2, request size is still an important factor impacting the performance of different protocols in different ways. We use the average request size to represent this feature.

W2: Reply size. Depending on the application, request and reply size can be asymmetric. Reply size also impacts different protocols in different ways, but with a distinct boundary from that of request size. For instance, in our experiments, when all other factors remain the same, CheapBFT performs best for either 0KB/4KB (request size/reply size) or 40KB/0KB, while Zyzzyva is best with 4KB/0KB. Furthermore, different protocols have different sensitivity to an increase in reply size. For instance, SBFT reduces the per-client linear reply cost to just one message by adding an execution aggregation phase. We use the average reply size to represent this feature.

W3: Load on system. The load on the BFT system is dependent on the number of clients and the rate at which clients send new requests. Specifically, each honest client allows a quota of outstanding unacknowledged requests before issuing new ones, controlling the rate at which requests are generated relative to the system’s capacity to process them.

In our experiments, we observed that lowering the load affects different protocols in the same direction, but to different extents: for example, there is a sharper drop in the throughput of Zyzzyva and SBFT compared with other protocols. The reason is that lower load increases batching delay, which has a larger impact in terms of both latency and throughput on protocols with fewer phases (i.e., Zyzzyva and SBFT in our protocol pool). BFTBrain derives the per-client sending rate according to the request timestamps, and uses the aggregated client sending rate to represent this feature.

W4: Execution overhead. Execution overhead captures the computational cost of request execution, which impacts the system in two ways. First, it directly affects the execution latency in state machine replication. Second, it indirectly affects other components of the BFT protocol that are also compute intensive. For instance, requests with high execution overhead compete for CPU resources that are otherwise used to sign and verify messages, especially when machines have limited compute capacity or a small number of cores. Higher compute load results in excessive context switching, and potentially pushes the system towards being compute-bound instead of network-bound. We use the CPU cycles consumed by the executor thread to represent this feature.

State 2: Faults (F). The next category of factors is tied to faulty behaviors. BFT protocols make different assumptions about “steady state” and “common faults”, and hence, each protocol is often optimized for specific fault scenarios. The features below enable BFTBrain to tell what type of fault scenarios the system is experiencing and choose the most promising protocol accordingly.

Note that BFTBrain does not aim to defend against transient or broad-spectrum faults. The reason is, transient faults are already handled timely at the protocol level and require no protocol switching. An example would be a crashed leader or a malicious leader which equivocates, such that no progress is made and a view-change will be triggered to replace the leader. For broad-spectrum faults, effective and orthogonal solutions already exist. Examples of broad-spectrum faults include network flooding which can be resolved via resource isolation [8], and malformed client requests which can be handled by enforcing client signatures (instead of MACs) [23]. F1: Absencefrom participation. Measuring absence is tricky in a Byzantine environment, since information reported by malicious nodes could deviate from their actual participation. Moreover, a collusion of f malicious participants could taint validator participation simply by excluding some alive benign validators (up to f) and progressing without them. For example, a malicious leader could deliberately avoid sending leader proposals to them, while the f malicious validators work together with the remaining f + 1 benign ones to make sure all requests are committed successfully on these 2f + 1 validators. We refer to such excluded, non-faulty validators as being placed in-dark. In-dark validators could further be excluded in other protocol phases, in addition to leader proposals, by f malicious validators. Since no state transition is ever triggered on in-dark validators, they remain in the initial state and are thus absent from participation. Although they will timeout and complain, since fewer than f + 1 validators complain, view-change is not triggered to replace the malicious leader and they are in-dark continuously.

All protocols tolerate the absence of up to f validators by design, but the performance of different protocols is impacted differently. As illustrated in Section 2, dual-path protocols (i.e., Zyzzyva, SBFT) are adversely impacted since the more expensive slow paths are initiated, while single-path protocols (i.e., PBFT, CheapBFT, Prime, HotStuff-2) could be positively impacted due to less resource consumption.

The learning agents in BFTBrain featurize absence by utilizing information that is already collected locally during protocol execution. First, fast path ratio captures the percentage of slots committed in the fast path over the total number of committed slots. For single-path protocols, all slots are committed in the slow path. Second, for each slot, the agent sums the number of (valid) distinct messages from each sender, deriving the number ofreceived messages per slot. Note that this feature does not incur more messages to be sent or received; it simply counts messages as they arrive and pass preliminary processing (de-serializing and sender verification) before they can be excluded from protocol steps like voting. In fact, these two features could capture a sufficiently big subset of abnormal behaviors, encompassing not only omission failures but also leader equivocation and network partitions.

F2: Slowness of proposal. In leader-based BFT protocols, every slot is initiated by a leader proposal, which significantly affects the system’s end-to-end performance. In the case of a faulty leader, validators use a timer to trigger view-change, which will replace the leader, hence guaranteeing liveness. However, a malicious leader can deliberately slow down its proposals without being replaced, resulting in poor latency and throughput. Slowness may not necessarily be a deliberate act by a malicious leader, it could result simply from a weak or overloaded leader, albeit to a lighter extent.

Section 2 illustrates the effect of this factor. Protocols with routine or proactive leader replacement (i.e., HotStuff-2, Prime) maintain good performance under such slowness, but perform sub-optimally in other normal cases. To featurize this factor, each node in BFTBrain timestamps every leader proposal received, and measures the average time interval between receiving two consecutive proposals.

State 3: Hardware and system configurations. The last category comprises hardware and system configurations. Hardware-level factors include network settings that affect latency and bandwidth, and also machine configurations such as CPU frequency and the number of cores. We assume the network latency and bandwidth follow certain non-shifting distributions that capture noises in the network. System-level configurations include the number of nodes in the system and the geo-distribution of the nodes. Compared to State 1 and 2, both hardware and system configurations are fairly static and do not change rapidly at the timescale of a consensus deployment. Thus, BFTBrain does not explicitly featurize these factors because (1) the impact of these factors is implicitly encoded in the predictive model trained online, and (2) CMABs will converge even without any explicit features [12], the purpose of which is to accelerate convergence so that the optimal action is reached before the world changes.

Actions. BFTBrain’s action space consists of the same set of leader-based protocols that are studied in Section 2, namely, PBFT, Zyzzyva, CheapBFT, Prime, SBFT, and HotStuff-2. As we will show later, since BFTBrain builds a separate model for each candidate protocol, features of the protocol design are encoded in the model itself. Thus, BFTBrain does not require protocol-specific feature engineering for encoding the action space, making it easy to incorporate new protocols into the BFTBrain framework. Although BFTBrain focuses on choosing the best-performing protocol, configuring protocol internal parameters (e.g., values of different timers and the interval for rotating leaders) intelligently at run-time can be an interesting future extension.

## 4.3 Predictive Model

Each learning agent hosts some predictive models, which follow the value based RL approach: given the featurized current state, predict the performance (i.e., reward) of each action (i.e., protocol). The simplest implementation would be to build a single predictive model for all protocols, but this has a major drawback. While features W1-W4 in the workloads category are completely independent from the previous action, the featurized absence-from-participation F1 and slowness-of-proposal F2 have a “one-step dependency”: the current observed $s t a t e _ { F 1 , F 2 } ^ { t + 1 }$ is dependent on the previous protocol<sup>t</sup>. When the workload and fault scenario shift, such one-step dependency might prevent convergence to the new optimal protocol. For instance, if BFTBrain has converged to protocols whose leader has lower parallelism (e.g., Prime due to message aggregation in global ordering), the measured slowness of proposals will be higher than other protocols, regardless of whether a fault is actually happening or not. In other words, the interpretation of the slowness-of-proposal feature changes based on the previous action. If the model learns that a high slowness-of-proposal is bad for Zyzzyva, then once Prime is chosen, slowness-of-proposal will always seem high, and Zyzzyva may not ever be selected again.

Luckily, unlike in the general case of Markov decision processes, the dependency observed here is limited to a single time step. That is, the prediction of the next best action is independent given the immediately prior action. To solve this issue rooted in one-step dependency, the learning agent trains a separate model for each possible (previous protocol, protocol) pair, and divides the experience buffer into several smaller buckets according to the (previous protocol, protocol) pair as well. In terms of bandit theory, assuming there are K protocols in our action space, BFTBrain’s approach is equivalent to playing K bandit games where each game has K arms. In each game, the current observed $s t a t e _ { F 1 , F 2 } ^ { t + 1 ^ { - } }$ is independent from the previous action protocol<sup>t</sup>.

It is worth mentioning that this transformation does not completely remove the one-step dependency. The action made at epoch t will determine which of the K bandit games is being played at epoch t + 1. A multi-armed bandit algorithm will not be able to take advantage of the fact that some of the K bandits may have significantly better reward distributions than others. Thus, the convergence bound on regret of bandit algorithms will not apply to our scenario. However, since each of the K bandits will be played an unbounded number of times eventually (assuming the probability of any action never fully reaches 0), regret is still bounded in the limit.

Specifically, for each possible (protocol<sup>t</sup>,protocol<sup>t+1</sup>) pair, BFTBrain uses a lightweight random forest [15] as the predictive model, which is trained exclusively on the corresponding experience bucket. The model takes the featurized state as input, and outputs the predicted performance for the corresponding candidate action protocol<sup>t+1</sup>. Thus, at inference time, given a known previous protocol and the current state, the learning agent enumerates K models to get the predicted performance for each candidate protocol, and then chooses the candidate with the best predicted performance to be carried out. Once there is a tie on the best predicted performance, we break the tie randomly to avoid local maxima. When an experience bucket is empty, BFTBrain prioritizes exploring this bucket by choosing the corresponding candidate protocol to be carried out.

Integration with Thompson sampling. Integrating a predictive model with Thompson sampling requires the ability to sample model parameters from $P ( \Theta \mid E )$ — the distribution of model parameters given the current experience. The simplest technique (which has been shown to work well in practice [55]) is to train the model as usual, but only on a bootstrap [14] of the training data. In other words, the predictive model is trained using |E| random samples drawn with replacement from experience E, inducing the desired sampling properties. BFTBrain uses this bootstrapping technique on each experience bucket and predictive model for its simplicity.

Overhead of learning. First, BFTBrain’s training overhead is not larger than the strawman of building a single predictive model, since in every epoch, only one model which corresponds to the updated bucket needs to be retrained. For such a bucket, the time complexity for training a single random forest is O(n log n), where n is the number of data points. Thus, given the same total population of data, it even incurs less training overhead than the strawman solution, since the bucket contains fewer data points than the single unified experience buffer. Second, BFTBrain’s inference overhead is $O ( K )$ , where K is the number of candidate protocols. Lastly, BFTBrain has the same memory overhead as the strawman for storing training data. However, it incurs $O ( K ^ { 2 } )$ memory overhead for storing the models. Since random forest is a very lightweight model as compared to deep neural networks, such model storage overhead is negligible.

## 5 Learning Coordination

The goal of the learning-coordination mechanism is to form an agreement at each epoch on a report quorum that includes local metrics collected from $2 f + 1$ nodes.

Specifically, learning coordination is performed in every epoch t. After executing w requests (a hyper-parameter) in epoch t, each node i gathers local performance indicators $p _ { i } ^ { { \bar { t } } - 1 }$ measured during epoch t − 1, featurizes the next state $f _ { i } ^ { t + 1 }$ , and broadcasts both metrics inside a report message. To ensure that at least $f + 1$ metrics in the report quorum are honest measurements, it is important that the metrics reported by honest nodes are measured by themselves. That is, if a node j has been placed in-dark (defined in Section 4.2) or temporarily slows down during epoch t, it may not have executed w requests by itself. Rather, node j will have recovered the consensus state through a state-transfer from other nodes. In this case, j should avoid reporting the state features it has copied from others, and likewise, avoid reporting performance indicators collected from partial or no execution. Therefore, node j will not report any metrics for epoch t. Note that in addition to the f benign nodes being placed in-dark, in the meantime, the f Byzantine nodes that contributed to committing requests can refuse to report their metrics. Hence, there may not be enough $2 f + 1$ nodes reporting for the epoch.

In order for nodes to agree on a quorum of (valid) reports to be used as input for the learning engine, any “blackbox” validated Byzantine consensus primitive (VBC) seeded with a leader collecting reports from 2f + 1 nodes can be utilized. Specifically, for each epoch $t ,$ the leader of VBC initiates VBC-PROPOSE((t, reportQC<sup>t</sup>), P) once it receives valid report messages $( p _ { i } ^ { t - 1 } , f _ { i } ^ { t + 1 } )$ where both fields are non-null from $2 f + 1$ nodes, or when a timer expires. Here, P is an external validity predicate that checks if reportQC<sup>t</sup> includes at least f + 1 distinct reports.

Each node participating in VBC gates voting for a leader proposal it receives by applying the validity predicate P to it. Once a quorum of reports reportQC<sup>t</sup> is decided by VBC, if it includes sufficient $2 f + 1$ reports, each node takes the median value of each field in order to obtain a robust global performance measurement $p ^ { t - 1 }$ and state feature $f ^ { t + 1 }$ , thereby triggering the retraining and inference process. Taking the median value from an aggregated set of metrics guarantees that despite f arbitrarily manipulated values from Byzantine nodes, the global value taken is between two honest measurement values. Otherwise, if reportQC<sup>t</sup> does not include sufficient reports, each node retains the decision from the previous epoch instead of deriving any new learning deci sion, and complains about the leader in VBC as well as the leader in the current protocol used by the node for committing client requests. Note that since VBC is a separate consensus instance, the leader of VBC can be different from the leader of the current protocol in BFTBrain. Either of them acting maliciously can result in insufficient reports being collected.

For completeness, Appendix C.1 presents in Algorithm 1 a detailed learning coordination protocol where VBC is implemented using PBFT. Due to space limitations, the safety, liveness, and robustness guarantees of BFTBrain’s learning agents are discussed and proved in Appendix C.2.

## 6 Implementation

We implemented BFTBrain in Java using Bedrock [5], a unified platform for BFT protocol implementation and experimentation. The Bedrock platform consists of four main components: the core unit, the state machine manager, the plugin manager, and the coordination unit. The core unit defines entities (e.g., clients and validators), maintains the application logic, enables users to specify different workloads and benchmarks, and track the execution of requests via sequence numbers and views. The state machine manager parses Bedrock’s domain-specific language (DSL) for rapidly prototyping BFT protocols, and defines the states and transitions of the specific BFT protocol for each entity. The plugin manager enables implementing protocol-specific behaviors that cannot be captured by Bedrock’s DSL, while the coordination unit manages the run-time execution of Bedrock.

All protocol candidates in BFTBrain’s action space utilize Bedrock. On top of it, we implemented a workload and fault generator, which allows users to specify time-varying dynamics inside a YAML configuration file, enabling parameterized random sampling and scheduling of predefined sequences of events. To enable switching among BFT protocols, we implemented a new state machine manager which loads all plugins required by BFTBrain when the system boots, and uniquely tags each protocol state and transition such that different pro tocols do not interfere. This approach has negligible overhead since such loading and tagging only happens when the system boots, and lookup for states and transitions at run-time takes a (small) constant time. We implemented the learning agent separately in Python using scikit-learn, which communicates with the companion validator process in Bedrock via gRPC. Our implementation is publicly available<sup>2</sup>.

## 7 Evaluation

Our evaluation aims to answer the following questions: 1. How fast can BFTBrain converge to the best-performing protocol under static conditions without pre-training? 2. How does BFTBrain compare to fixed protocols and existing learning-based approaches in dynamic environments?

3. How does the hardware setup affect the performance of fixed protocols? How does BFTBrain compare to existing learning approaches under different hardware setups?

4. How robust is BFTBrain and how does it compare to existing learning approaches under adversarial data pollution?

5. What learning overhead does BFTBrain introduce?

In the rest of this section, we present the experimental setup and then answer each of the above questions.

## 7.1 Experimental Setup

Testbed. Unless otherwise specified, our testbed consists of several bare-metal xl170 machines on CloudLab, each with a 10-core Intel E5-2640v4 processor at 2.4 GHz, 64GB ECC Memory, and two dual-port Mellanox ConnectX-4 25 GB NIC. Each server is connected via a 10Gbps control link and a 25Gbps experimental link to Mellanox 2410 switches in groups of 40 servers. Our experiments are conducted using the experimental link.

System configuration. Our experiments are carried over networks of two sizes: n = 4 and n = 13. In all experiments, we run multiple client threads on a separate xl170 server, where each client follows the standard closed-loop buffer design, i.e., allows at most 100 outstanding unacknowledged requests before issuing new ones. The number of clients is a parameter in our workload space. We use batch sizes of 10 requests throughout the experiments. Every experiment of BFTBrain starts with PBFT as its initial protocol. We use throughput as the reward function for BFTBrain to optimize.

## 7.2 Convergence under Static Conditions

Our first set of experiments evaluates how quickly can BFT-Brain converge to the best-performing protocol under static conditions. We picked three representative settings from Table 1 where the size of the network is small: row 1, a variant of row 4 where f = 1, and row 8. Under each setting, we ran all six fixed protocols and BFTBrain for 10 minutes on a LAN. We note that the other rows in Table 1 yielded similar conclusions and are omitted for brevity.

Table 2 summarizes our results, listing for each static condition the average throughput (tps) of each protocol in the last 20 epochs. The last column reports the convergence time of BFTBrain, defined as the time BFTBrain spent to reach the stable peak throughput. Although each setting has a different best-performing protocol, BFTBrain always learns to select it within 0.81-5.39 minutes<sup>3</sup>. As we will show soon, the convergence is significantly accelerated the second time BFTBrain encounters the same conditions.

Obviously, in this experiment, BFTBrain is not able to surpass the best-performing protocol in any given setting. Additionally, as shown in the table, it experiences a marginal increase in switching overhead when compared to the leading protocol in each specific setting. Nevertheless, owing to its adaptability, BFTBrain does deliver the best average and best worst-case performance across all settings in the table. In contrast, fixed protocols exhibit subpar average and worst-case throughput, underscoring our initial premise that no single fixed protocol excels under all circumstances.

Table 2: Throughput of protocols and the convergence time of BFTBrain under various static conditions. The highest throughput in each row is highlighted in blue.
<table><tr><td rowspan="2">Condition</td><td colspan="7">Average Throughput (tps)</td><td rowspan="2">Conv. Time (minutes)</td></tr><tr><td>PBFT</td><td>Zyzzyva</td><td>CheapBFT</td><td>Prime</td><td>SBFT</td><td>HotStuff-2</td><td>BFTBrain</td></tr><tr><td>Row 1 (LAN)</td><td>9133</td><td>13664</td><td>11822</td><td>4601</td><td>11067</td><td>6882</td><td>13100</td><td>0.81</td></tr><tr><td>Row 4 (LAN)*</td><td>10303</td><td>1025</td><td>12297</td><td>3749</td><td>2920</td><td>5156</td><td>11803</td><td>2.08</td></tr><tr><td>Row 8 (LAN)</td><td>989</td><td>988</td><td>989</td><td>4527</td><td>989</td><td>2640</td><td>4329</td><td>5.39</td></tr><tr><td>Row 1 (WAN)</td><td>5325</td><td>9503</td><td>12201</td><td>1639</td><td>8261</td><td>2882</td><td>11101</td><td>1.58</td></tr><tr><td>Average</td><td>6438</td><td>6295</td><td>9327</td><td>3629</td><td>5809</td><td>4390</td><td>10083</td><td>2.47</td></tr><tr><td>Worst</td><td>989</td><td>988</td><td>989</td><td>1639</td><td>989</td><td>2640</td><td>4329</td><td>5.39</td></tr></table>

![](images/ff5f2e040362e908ee5cf654d8ed5ca11edda06da8436d7e1a494e8811258c1a.jpg)  
Figure 2: Adaptivity of BFTBrain under changing conditions. The vertical dashed lines indicate when conditions change. Labels indicate the dominant protocol that BFTBrain and ADAPT choose under each condition.

![](images/ad58d3b7cf1e69f76ac0f46b3361dfbb50ce06e35640896f4355410ccbe72d14.jpg)  
(a) Row 2 first seen

![](images/893be603d19a5c81e27b7e634670df5b5366639838cf59495bf81f8a31d59d74.jpg)  
Figure 3: BFTBrain’s throughput (a) during minutes 0-30, and (b) during minutes 180-210. In both periods, it encounters the system conditions captured in row 2 of Table 1.

## 7.3 Adaptivity under Changing Conditions

Our next set of experiments evaluate BFTBrain under dynamic conditions, demonstrating clear performance benefits.

Cycle back conditions. In the initial series of experiments, we selected rows 2-7 from Table 1, each characterized by an identical network size (f = 4). We ran the settings of each row for 30 minutes each, employing a round-robin approach to switch to the next row and repeating the cycle from the beginning after reaching row 7. We compared BFTBrain against five baselines: the fixed protocols with the best and worst performance (based on the number of committed requests throughout the entire experiment), ADAPT, ADAPT#, and an expert heuristic. Details on the last three are explained below.

To be faithful to ADAPT’s design [10], we excluded all features capturing faults (i.e., State 2 in Section 4.2), and pre-trained ADAPT with complete data that we collected in these changing conditions when running BFTBrain for hours spanning multiple protocols. To study the effect of unseen conditions in supervised learning, we implemented another baseline named ADAPT#. In ADAPT#, we used the same set of complete features as BFTBrain, but pre-trained it on partial data that we collected in these changing conditions, i.e., excluding data corresponding to the settings of rows 5-7. In both ADAPT and ADAPT#, for fair comparison, we used the same set of BFT protocols as BFTBrain in their action space. The expert heuristic we used is designed based on insights gleaned from Table 1, namely: if proposal slowness is greater than 20ms, use Prime; otherwise, use Zyzzyva.

Figure 2 shows the cumulative number of committed requests over time, where the slope of each line indicates its current throughput. Throughout the 4-hour experiment, BFT-Brain successfully converges to the best-performing protocols whenever the conditions change. In terms of the number of requests committed, BFTBrain demonstrates 18% improvement over the best fixed protocol (i.e., HotStuff-2), 119% over the worst fixed protocol (i.e., PBFT), 14% over ADAPT, 19% over ADAPT#, and 43% over heuristic.

As expected, both ADAPT and ADAPT# exhibit similar performance to BFTBrain for the first 60 minutes, as the system is operating without faults and their features and training data encompass these conditions. However, both methods encounter challenges when the conditions shift to rows 4-7. ADAPT struggles since it fails to recognize the changes in conditions, as faults are not captured in its feature space. While ADAPT# does detect the changes due to its expanded feature set, these conditions were absent during its pre-training phase.

Two things are worthy of noting. First, BFTBrain not only outperforms both supervised learning based approaches, but also completely removes the cumbersome data collection and pre-training process prior to deployment. Second, in common stable conditions corresponding to row 2, BFTBrain outperforms HotStuff-2 by 57% while being able to switch to HotStuff-2 when conditions become advantageous for it.

Figure 3 further demonstrates how BFTBrain’s throughput changes over time: (a) during minutes 0-30, and (b) during minutes 180-210. In both periods, it encounters the conditions captured in row 2 of Table 1. Obviously, when the system condition cycles back to what it has seen before, BFTBrain converges to the best-performing protocol much faster than the first time (2s vs. 70s). The blips in both throughput plots indicate that certain sub-optimal protocols have been chosen for a few epochs. These are the explorations made by the Thompson sampling algorithm when it samples the less likely model parameters. When conditions are dynamic, such sampling is crucial to avoid being stuck at a local sub-optimal decision, since the predictive model can gain insights on the performance of unexplored protocols in the current condition.

Randomized sampling. Our next experiment evaluates BFT-Brain’s adaptivity when there are more variations in the state space and when the variations are morefrequent. Specifically, each dimension in the state space follows a certain normal distribution. We varied each dimension every 1s by randomly sampling from its distribution, and shifted the mean and variance of such distribution every 20 minutes. Appendix D.2 presents the detailed experiment setup and results. In a nutshell, during the entire 2-hour deployment, BFTBrain commits 44% more requests than ADAPT. This is a much larger improvement than the 14% improvement demonstrated in the cycle back experiment and can be explained as follows. Certain input factors in the cycle back experiment are correlated, e.g., a request size near zero is correlated with high proposal slowness. Thus, although ADAPT suffers from incomplete features, it indirectly learns the best-performing protocol under high proposal slowness using other features, as shown in Figure 2 between 90-150 minutes. However, randomized sampling breaks such correlations, and as a result, ADAPT does not have enough information to know how the surrounding environment changes which leads to poor performance.

## 7.4 Adaptivity to Changing Hardware

The next set of experiments evaluate BFTBrain under different hardware setups from our initial protocol evaluation, and compare with the adaptivity of ADAPT to these new setups. Specifically, we reran the settings of row 1 from Table 1 on a live WAN (RTT=38.7ms, bandwidth=559Mbps) instead of on a LAN, where we placed two nodes in Cloudlab’s Utah data center on xl170 machines and the other two nodes in the Wisconsin data center on c220g5 machines. We compared BFTBrain with fixed protocols and with ADAPT in this setup.

The results are summarized under “Row 1 (WAN)” in Table 2; the detailed performance plot of BFTBrain and ADAPT is provided in Appendix D.3. Interestingly, compared to “Row 1 (LAN)” where Zyzzyva is the best protocol and leads by 15.6%, running the same workload and fault conditions on WAN with different instance types renders CheapBFT the best protocol, which outperforms Zyzzyva by 28.4%. The reason is that Zyzzyva commits via the fast path and requires votes from all nodes, resulting in high end-to-end latency, given the high RTT between some nodes. CheapBFT, on the other hand, requires a smaller quorum of voters, which could be co-located inside a single data center, thus achieving lower latency. With a moderate number of clients (i.e., 50 in our workload), this results in CheapBFT also achieving higher throughput than Zyzzyva due to finite parallelism. Under this unseen hardware setup, BFTBrain converges to the bestperforming protocol within 1.58 minutes. We also observe that when running in a live WAN for hours, BFTBrain remains robust to noises in the network which occasionally cause sig nificant drops in the transient throughput of certain epochs. On the contrary, ADAPT cannot transfer the knowledge it learned on different hardware setups. As a result, when ADAPT is pretrained with complete data we collected on “Row 1 (LAN)”, it remains stuck at the sub-optimal decision Zyzzyva.

![](images/2c973e696d334fb988a99befa1e32624721a91319590e3ded1ae7915c044fe21.jpg)  
Figure 4: Robustness of BFTBrain against data pollution. The vertical dashed lines indicate when conditions change. Labels indicate the dominant protocol that ADAPT (before and after pollution) chooses under each setting.

This experiment demonstrates the operational benefits of BFTBrain when hardware configurations may differ across deployments. BFTBrain can rapidly converge to the bestperforming protocol for new hardware settings without any human intervention. As discussed before, it may not be practical to recollect data and pre-train a supervised approach such as ADAPT on every new hardware setup.

## 7.5 Robustness of BFTBrain

In a Byzantine environment, malicious nodes might arbitrarily manipulate (i.e., pollute) their collected metrics in order to misguide the machine learning models. Our next experiment compares the resilience of BFTBrain and ADAPT under data pollution. We ran the same dynamic benchmark as the “cycle back conditions” experiment in Section 7.3, and compared BFTBrain with ADAPT’s performance under two types of data pollution: slight and severe. In the slight pollution scenario, only the reward (i.e., throughput) of SBFT was increased to

2.5x of its true value. In the severe pollution, regardless of the protocol, for every single data point, both its state and reward were polluted by replacing the true values with random values. The random value was chosen uniformly between 0 and 5x the maximal true value for the polluted dimension. Note that when polluting BFTBrain, f learning agents were malicious and hence reported polluted values as their local measurements; when polluting ADAPT, the malicious centralized entity polluted training data and distributed the same data to all nodes in the system.

Figure 4 shows the number of committed requests with respect to time, under different types of pollution. Compared to non-polluted scenarios, under slight pollution, BFTBrain incurs only a 0.7% performance drop, while ADAPT suffers from a 12% drop. Thus, after such slight pollution where only less than 0.01% of the data population is polluted, BFT-Brain outperforms ADAPT by 28%. Under severe pollution, although the f malicious learning agents cause a distribution shift in BFTBrain’s global state and reward, BFTBrain only incurs a 0.5% performance drop. The reason is, as proved in Section C.2, the learning-coordination protocol guarantees that the global feature and reward always fall into the range between two honest local observations. On the contrary, when all features and rewards can be arbitrarily manipulated by the centralized entity in ADAPT, it performs no better than randomly choosing protocols. In the worst case, a smart pollution strategy misguides ADAPT to pick the worst protocol for each condition (as shown by the ADAPT (severe pollution) line in Figure 4), resulting in a 55% performance drop. In such a scenario, BFTBrain outperforms ADAPT by 154%.

## 7.6 Overhead of BFTBrain

Our last experiment evaluates the overhead incurred by BFT-Brain’s learning framework. We repeated the “cycle back conditions” experiment in Section 7.3, and plot BFTBrain’s training and inference overhead in each epoch in Figure 15 (provided in Appendix D.4). Labels indicate the dominant protocol that BFTBrain chooses in each segment of the figure.

The training overhead increases quasi-linearly in each segment, but zigzags across different segments. The reason is that BFTBrain’s training overhead increases with the number of data points in the experience bucket, and the bucket used for training (i.e., one out of K<sup>2</sup>) depends on the previous and current protocol. Within one segment, since BFTBrain chooses the best-performing protocol dominantly after convergence, a certain bucket is selected dominantly and accumulates training data. The drops of overhead in the figure is caused by BFTBrain’s exploration of other protocol, resulting in other smaller buckets being retrained. On the contrary, the inference overhead is always constant with the number of epochs.

We also measured the duration of epochs in this experiment: 0.88s in minimum and 1.31s in average. During the entire 4-hour deployment, compared to the duration of epochs, even the maximum training and inference overhead is negligible, due to the lightweight nature of random forests. More importantly, the learning agent and validator are two parallel processes. Thus, the overhead of learning does not adversely affect the node’s throughput, as long as there are some spare CPU cycles devoted to the learning agent. When BFTBrain is deployed for a longer run, techniques such as periodic resampling and limiting the size of the experience bucket can be utilized [54] to control the overhead of learning.

## 8 Related Work

The BFT consensus problem has been studied extensively, and surveying it is beyond the scope of this work; readers may find introductory material in textbooks, various surveys, and measurement studies, e.g., [7, 17, 25, 26, 51, 56, 58, 61, 66].

BFTBrain employs a mechanism similar to reconfiguration which allows the system to switch the parameters of a BFT algorithm by agreement at certain positions within a sequence of decisions. The reconfiguration problem has been formalized in several works, both in the benign fault settings and the Byzantine setting, e.g., [8, 13, 16, 38, 42, 49, 50, 57].

To our knowledge, the first work to propose switching between a set of BFT protocols in real-time to adapt to dynamic conditions is Abstract [8]. It was followed by ADAPT [10], which further enhanced the approach by training a supervised learning model to govern switching. BFTBrain embraces the idea of a multi-protocol BFT engine while considerably enhancing its practicality via a decentralized reinforcement learning engine that provides significant operational benefits and by introducing deep performance metrics, capturing faults, and being hardware agnostic.

At the core of BFTBrain, learning in untrusted distributed settings is made resilient against intentional data pollution via robust aggregation and agreement. Similar techniques have been explored in robust distributed learning studies [3, 11, 32, 39, 44, 64]. More generally, harnessing learning to enhance performance has been done successfully in many systems under the umbrella of machine programming [36]: indexing [47], query optimization [54, 63, 68], database tuning [59], software analysis [41], scheduling [53], concurrency control [60], and transaction management in blockchains [62].

## 9 Conclusion

Existing BFT protocols lack flexibility and adaptability, leading to suboptimal performance in various scenarios. In this paper, we propose a practical reinforcement learning-based BFT system called BFTBrain, which dynamically selects the top-performing BFT protocols in real-time. Our extensive evaluation demonstrates that BFTBrain significantly outperforms existing solutions under various conditions, including dynamic environments and adversarial attacks.

## Acknowledgements

We thank the anonymous reviewers for their insightful feedback and suggestions. This work is funded by NSF grants CNS-2104882 and CNS-2107147.

## References

[1] The diem team. https://developers.diem.com/papers/diemconsensus-state-machine-replication-in-the-diemblockchain/2021-08-17.pdf, 2021.

[2] Shipra Agrawal and Navin Goyal. Further optimal regret bounds for thompson sampling. In The International Conference on Artificial Intelligence and Statistics, AIS-TATS ’13.

[3] Youssef Allouah, Rachid Guerraoui, Nirupam Gupta, Rafael Pinot, and Geovani Rizk. Robust distributed learning: Tight error bounds and breakdown point under data heterogeneity. In Conf. on Neural Information Processing Systems (NeurIPS), 2023.

[4] Yair Amir, Brian Coan, Jonathan Kirsch, and John Lane. Prime: Byzantine replication under attack. Transactions on Dependable and Secure Computing, 8(4):564–577, 2011.

[5] Mohammad Javad Amiri, Chenyuan Wu, Divyakant Agrawal, Amr El Abbadi, Boon Thau Loo, and Mohammad Sadoghi. The bedrock of byzantine fault tolerance: A unified platform for {BFT} protocols analysis, implementation, and experimentation. In 21st USENIX Symposium on Networked Systems Design and Imple mentation (NSDI 24), pages 371–400, 2024.

[6] Elli Androulaki, Artem Barger, Vita Bortnikov, Christian Cachin, Konstantinos Christidis, Angelo De Caro, David Enyeart, Christopher Ferris, Gennady Laventman, and Yacov Manevich. Hyperledger fabric: a distributed operating system for permissioned blockchains. In European Conf. on Computer Systems (EuroSys), pages 30:1–30:15. ACM, 2018.

[7] Hagit Attiya and Jennifer Welch. Distributed computing: fundamentals, simulations, and advanced topics, volume 19. John Wiley & Sons, 2004.

[8] Pierre-Louis Aublin, Rachid Guerraoui, Nikola Kneževic, Vivien Quéma, and Marko Vukoli´ c. The next 700 bft´ protocols. Transactions on Computer Systems (TOCS), 32(4):12, 2015.

[9] Amy Babay, John Schultz, Thomas Tantillo, Samuel Beckley, Eamon Jordan, Kevin Ruddell, Kevin Jordan, and Yair Amir. Deploying intrusion-tolerant scada for the power grid. In Int. Conf. on Dependable Systems and Networks (DSN), pages 328–335. IEEE, 2019.

[10] Jean-Paul Bahsoun, Rachid Guerraoui, and Ali Shoker. Making bft protocols really adaptive. In Int. Parallel and Distributed Processing Symposium, pages 904–913. IEEE, 2015.

[11] Gilad Baruch, Moran Baruch, and Yoav Goldberg. A little is enough: Circumventing defenses for distributed

learning. Advances in Neural Information Processing Systems, 32, 2019.

[12] Omar Besbes, Yonatan Gur, and Assaf Zeevi. Stochastic multi-armed-bandit problem with non-stationary rewards. In Advances in neural information processing systems, NIPS ’14, pages 199–207.

[13] Alysson Bessani, Joao Sousa, and Eduardo EP Alchieri. State machine replication for the masses with bft-smart. In Int. Conf. on Dependable Systems and Networks (DSN), pages 355–362. IEEE, 2014.

[14] Leo Breiman. Bagging predictors. In Machine Learning, Maching Learning ’96.

[15] Leo Breiman. Random forests. 45(1):5–32.

[16] Mike Burrows. The chubby lock service for looselycoupled distributed systems. In Symposium on Operating Systems Design and Implementation (OSDI), pages 335–350. USENIX Association, 2006.

[17] Christian Cachin and Marko Vukolic. Blockchain con-´ sensus protocols in the wild. In Int. Symposium on Distributed Computing (DISC), pages 1–16, 2017.

[18] Miguel Castro and Barbara Liskov. Practical byzantine fault tolerance. In Symposium on Operating Systems Design and Implementation (OSDI), pages 173–186. USENIX Association, 1999.

[19] Miguel Castro and Barbara Liskov. Practical byzantine fault tolerance and proactive recovery. Transactions on Computer Systems (TOCS), 20(4):398–461, 2002.

[20] Lujing Cen, Ryan Marcus, Hongzi Mao, Justin Gottschlich, Mohammad Alizadeh, and Tim Kraska. Learned garbage collection. In Proceedings ofthe 4th ACM SIGPLAN International Workshop on Machine Learning and Programming Languages, MAPL @ PLDI ’20. ACM.

[21] Olivier Chapelle and Lihong Li. An empirical evaluation of thompson sampling. In Advances in neural information processing systems, NIPS’11.

[22] Allen Clement, Manos Kapritsos, Sangmin Lee, Yang Wang, Lorenzo Alvisi, Mike Dahlin, and Taylor Riche. Upright cluster services. In Symposium on Operating Systems Principles (SOSP), pages 277–290. ACM, 2009.

[23] Allen Clement, Edmund L Wong, Lorenzo Alvisi, Michael Dahlin, and Mirco Marchetti. Making byzantine fault tolerant systems tolerate byzantine faults. In Symposium on Networked Systems Design and Implementation (NSDI), volume 9, pages 153–168. USENIX Association, 2009.

[24] Shir Cohen, Rati Gelashvili, Lefteris Kokoris Kogias, Zekun Li, Dahlia Malkhi, Alberto Sonnino, and Alexander Spiegelman. Be aware of your leaders. In Int. Conf. on Financial Cryptography and Data Security, pages 279–295. Springer, 2022.

[25] Miguel Correia, Giuliana Santos Veronese, Nuno Ferreira Neves, and Paulo Verissimo. Byzantine consensus in asynchronous message-passing systems: a survey. Int. Journal ofCritical Computer-Based Systems, 2(2):141– 161, 2011.

[26] Tobias Distler. Byzantine fault-tolerant state-machine replication from a systems perspective. ACM Computing Surveys (CSUR), 54(1):1–38, 2021.

[27] Dan Dobre, Ghassan Karame, Wenting Li, Matthias Majuntke, Neeraj Suri, and Marko Vukolic. Powerstore:´ Proofs of writing for efficient and robust storage. In Conf. on Computer and communications security (CCS), pages 285–298. ACM, 2013.

[28] Dmitry Duplyakin, Robert Ricci, Aleksander Maricq, Gary Wong, Jonathon Duerig, Eric Eide, Leigh Stoller, Mike Hibler, David Johnson, Kirk Webb, et al. The design and operation of {CloudLab}. In Annual Technical Conf. (ATC), pages 1–14. USENIX Association, 2019.

[29] Cynthia Dwork, Nancy Lynch, and Larry Stockmeyer. Consensus in the presence of partial synchrony. Journal ofthe ACM (JACM), 35(2):288–323, 1988.

[30] Amr El Abbadi, Dale Skeen, and Flaviu Cristian. An efficient, fault-tolerant protocol for replicated data management. In SIGACT-SIGMOD symposium on Principles ofdatabase systems, pages 215–229. ACM, 1985.

[31] Amr El Abbadi and Sam Toueg. Availability in partitioned replicated databases. In SIGACT-SIGMOD symposium on Principles ofdatabase systems, pages 240– 251. ACM, 1986.

[32] Sadegh Farhadkhani, Rachid Guerraoui, Nirupam Gupta, Rafael Pinot, and John Stephan. Byzantine machine learning made easy by resilient averaging of momentums. In Int. Conf. on Machine Learning (ICML), pages 6246–6283. PMLR, 2022.

[33] Miguel Garcia, Nuno Neves, and Alysson Bessani. An intrusion-tolerant firewall design for protecting siem systems. In Conf. on Dependable Systems and Networks Workshop (DSN-W), pages 1–7. IEEE, 2013.

[34] Miguel Garcia, Nuno Neves, and Alysson Bessani. Sieveq: A layered bft protection system for critical services. IEEE Transactions on Dependable and Secure Computing, 15(3):511–525, 2016.

[35] Garth R Goodson, Jay J Wylie, Gregory R Ganger, and Michael K Reiter. Efficient byzantine-tolerant erasurecoded storage. In Int. Conf. on Dependable Systems and Networks (DSN), pages 135–144. IEEE, 2004.

[36] Justin Gottschlich, Armando Solar-Lezama, Nesime Tatbul, Michael Carbin, Martin Rinard, Regina Barzilay, Saman Amarasinghe, Joshua B. Tenenbaum, and Tim Mattson. The three pillars of machine programming. In Proceedings of the 2nd ACM SIGPLAN International Workshop on Machine Learning and Programming Languages, MAPL 2018, pages 69–80. Association for Computing Machinery.

[37] Vincent Gramoli, Rachid Guerraoui, Andrei Lebedev, Chris Natoli, and Gauthier Voron. Diablo: A benchmark suite for blockchains. In European Conf. on Computer Systems (EuroSys). ACM, 2023.

[38] Rachid Guerraoui, Nikola Kneževic, Vivien Quéma, and´ Marko Vukolic. The next 700 bft protocols. In ´ European conf. on Computer systems (EuroSys), pages 363–376. ACM, 2010.

[39] Rachid Guerraoui, Sébastien Rouault, et al. The hidden vulnerability of distributed learning in byzantium. In Int. Conf. on Machine Learning (ICML), pages 3521–3530. PMLR, 2018.

[40] Guy Golan Gueta, Ittai Abraham, Shelly Grossman, Dahlia Malkhi, Benny Pinkas, Michael K Reiter, Dragos-Adrian Seredinschi, Orr Tamir, and Alin Tomescu. Sbft: a scalable decentralized trust infrastructure for blockchains. In Int. Conf. on Dependable Systems and Networks (DSN), pages 568–580. IEEE/IFIP, 2019.

[41] Niranjan Hasabnis and Justin Gottschlich. ControlFlag: a self-supervised idiosyncratic pattern detection system for software control structures. In Proceedings of the 5th ACM SIGPLAN International Symposium on Machine Programming, MAPS ’21, pages 32–42. Association for Computing Machinery.

[42] Patrick Hunt, Mahadev Konar, Flavio P Junqueira, and Benjamin Reed. {ZooKeeper}: Wait-free coordination for internet-scale systems. In Annual Technical Conf. (ATC). USENIX Association, 2010.

[43] Rüdiger Kapitza, Johannes Behl, Christian Cachin, Tobias Distler, Simon Kuhnle, Seyed Vahid Mohammadi, Wolfgang Schröder-Preikschat, and Klaus Stengel. Cheapbft: resource-efficient byzantine fault tolerance. In European Conf. on Computer Systems (EuroSys), pages 295–308. ACM, 2012.

[44] Sai Praneeth Karimireddy, Lie He, and Martin Jaggi. Learning from history for byzantine robust optimization. In Int. Conf. on Machine Learning (ICML), pages 5311– 5319. PMLR, 2021.

[45] Jonathan Kirsch, Stuart Goose, Yair Amir, Dong Wei, and Paul Skare. Survivable scada via intrusion-tolerant replication. IEEE Transactions on Smart Grid, 5(1):60– 70, 2013.

[46] Ramakrishna Kotla, Lorenzo Alvisi, Mike Dahlin, Allen Clement, and Edmund Wong. Zyzzyva: speculative byzantine fault tolerance. Operating Systems Review (OSR), 41(6):45–58, 2007.

[47] Tim Kraska, Alex Beutel, Ed H. Chi, Jeffrey Dean, and Neoklis Polyzotis. The case for learned index structures. In Proceedings ofthe 2018 International Conference on Management of Data, SIGMOD ’18. ACM.

[48] Jae Kwon. Tendermint: Consensus without mining. 2014.

[49] Leslie Lamport. Paxos made simple. ACM Sigact News, 32(4):18–25, 2001.

[50] Leslie Lamport, Dahlia Malkhi, and Lidong Zhou. Vertical paxos and primary-backup replication. In symposium on Principles of distributed computing (PODC), pages 312–313. ACM, 2009.

[51] Dahlia Malkhi. Concurrency: the works of Leslie Lamport. ACM, 2019.

[52] Dahlia Malkhi and Kartik Nayak. Hotstuff-2: Optimal two-phase responsive bft. Cryptology ePrint Archive, 2023.

[53] Hongzi Mao, Malte Schwarzkopf, Shaileshh Bojja Venkatakrishnan, Zili Meng, and Mohammad Alizadeh. Learning scheduling algorithms for data processing clusters.

[54] Ryan Marcus, Parimarjan Negi, Hongzi Mao, Nesime Tatbul, Mohammad Alizadeh, and Tim Kraska. Bao: Making learned query optimization practical. In Proceedings of the 2021 International Conference on Management of Data, SIGMOD ’21. Award: ’best paper award’.

[55] Ian Osband and Benjamin Van Roy. Bootstrapped thompson sampling and deep exploration.

[56] Marco Platania, Daniel Obenshain, Thomas Tantillo, Yair Amir, and Neeraj Suri. On choosing server-or clientside solutions for bft. ACM Computing Surveys (CSUR), 48(4):1–30, 2016.

[57] Peiyao Sheng, Chenyuan Wu, Dahlia Malkhi, Michael K. Reiter, Chrysoula Stathakopoulou, Michael Wei, and Maofan Yin. On orchestrating parallel broadcasts for distributed ledgers. Cryptology ePrint Archive, Paper 2024/923, 2024.

[58] Atul Singh, Tathagata Das, Petros Maniatis, Peter Druschel, and Timothy Roscoe. Bft protocols under fire. In Symposium on Networked Systems Design and Imple mentation (NSDI), volume 8, pages 189–204. USENIX Association, 2008.

[59] Dana Van Aken, Andrew Pavlo, Geoffrey J. Gordon, and Bohan Zhang. Automatic database management system tuning through large-scale machine learning. In Proceedings ofthe 2017 ACM International Conference on Management of Data, SIGMOD ’17, pages 1009– 1024. ACM.

[60] Jiachen Wang, Ding Ding, Huan Wang, Conrad Christensen, Zhaoguo Wang, Haibo Chen, and Jinyang Li. Polyjuice: {High-Performance} transactions via learned concurrency control. OSDI ’21, pages 198–216.

[61] Xin Wang, Sisi Duan, James Clavin, and Haibin Zhang. Bft in blockchains: From protocols to use cases. ACM Computing Surveys (CSUR), 54(10s):1–37, 2022.

[62] Chenyuan Wu, Bhavana Mehta, Mohammad Javad Amiri, Ryan Marcus, and Boon Thau Loo. AdaChain: A learned adaptive blockchain. Proc. ofthe VLDB Endowment, 16(8):2033–2046, 2023.

[63] Zongheng Yang, Wei-Lin Chiang, Sifei Luan, Gautam Mittal, Michael Luo, and Ion Stoica. Balsa: Learning a query optimizer without expert demonstrations. In Proceedings of the 2022 International Conference on Management of Data, SIGMOD ’22, pages 931–944. Association for Computing Machinery.

[64] Dong Yin, Yudong Chen, Ramchandran Kannan, and Peter Bartlett. Byzantine-robust distributed learning: Towards optimal statistical rates. In Int. Conf. on Machine Learning (ICML), pages 5650–5659. PMLR, 2018.

[65] Maofan Yin, Dahlia Malkhi, Michael K Reiter, Guy Golan Gueta, and Ittai Abraham. Hotstuff: Bft consensus with linearity and responsiveness. In Symposium on Principles of Distributed Computing (PODC), pages 347–356. ACM, 2019.

[66] Gengrui Zhang, Fei Pan, Michael Dang’ana, Yunhao Mao, Shashank Motepalli, Shiquan Zhang, and Hans-Arno Jacobsen. Reaching consensus in the byzantine empire: A comprehensive review of bft consensus algorithms. arXiv preprint arXiv:2204.03181, 2022.

[67] Li Zhou. A survey on contextual multi-armed bandits.

[68] Rong Zhu, Wei Chen, Bolin Ding, Xingguang Chen, Andreas Pfadler, Ziniu Wu, and Jingren Zhou. Lero: A learning-to-rank query optimizer. 16(6):1466–1479.

![](images/0fd10750139e3eed73d9a1334f4ffbe49cd836a7f1d3d94018725e5797575b55.jpg)  
Figure 5: PBFT protocol

![](images/556891b866aac0cf3296ea998e5188c894854f85da8e867f05dddc80121d2dbf.jpg)  
Figure 6: HotStuff-2 protocol

## A Background on Selected BFT Protocols

In this section, we provide background on BFT protocols that are experimentally studied in Section 2.

PBFT [18, 19]. PBFT (Figure 5) is a leader-based protocol that operates in a succession of configurations called views [30,31]. Each view is coordinated by a stable leader (primary). PBFT consists of pre-prepare, prepare, and commit phases. The pre-prepare phase assigns an order to the request, the prepare phase guarantees the uniqueness of the assigned order, and the commit phase guarantees that the next leader after view-change can safely assign the order.

During a normal case execution of PBFT, clients send their signed request messages to the leader. In the pre-prepare phase, the leader assigns a sequence number to the request to determine the execution order of the request and multicasts a pre-prepare message to all backups. Upon receiving a valid pre-prepare message from the leader, each backup node multicasts a prepare message to all nodes and waits for prepare messages from 2f different nodes (including the node itself) that match the pre-prepare message. The goal of the prepare phase is to guarantee safety within the view, i.e., 2f nodes received matching pre-prepare messages from the leader node and agree with the order of the request.

Each node then multicasts a commit message to all nodes. Once a node receives 2 f + 1 valid commit messages from different nodes, including itself, that match the pre-prepare message, it commits the request. The goal of the commit phase is to ensure safety across views, i.e., the request has been voted on a majority of non-faulty nodes and can be recovered after (leader) failures. The second and third phases of PBFT follow the clique topology, i.e., have O(n<sup>2</sup>) message complexity. If the node has executed all requests with lower sequence numbers, it executes the request and sends a reply to the client. The client waits for f + 1 matching results from different nodes.

![](images/fc8f15bd0938c406026f8f7f986e9529a31f57397864ca8f7610e94cfd1aab80.jpg)  
Figure 7: Zyzzyva protocol (fast path)

![](images/3b80e47a47c472c63ecba5b8c6fb4745c03e0fd2d6d3b08f54b82e48bfa1e2b9.jpg)  
Figure 8: Zyzzyva protocol (slow path)

HotStuff-2 [52]. HotStuff-2 (Figure 6) HotStuff-2 is a leaderbased BFT protocol with two main properties. First, it provides linear communication complexity (rather than quadratic as in PBFT). Specifically, each all-to-all communication phase of PBFT is replaced with two linear phases in HotStuff; one from the replicas to the leader and one from the leader to the replicas. Second, HotStuff-2 uses the leader rotation tech nique, where the leader is replaced after every single proposal in a predetermined manner (round-robin). This is in contrast to most existing protocols that rely on a stable leader, and the leader is changed only when it is suspected to be faulty. Compared to the original HotStuff [65], HotStuff-2 reduces one phase of communication, improving the overall performance of the protocol. Chaining (also proposed in [65]) is an optimization technique that is applicable to both HotStuff and HotStuff-2. The chaining optimization involves executing some phases which are deemed identical in a pipelined manner in order to reduce the latency of request processing.

Zyzzyva [46]. Zyzzyva (Figure 7) optimistically assumes that the leader and all backups are non-faulty. Hence, upon receiving an order message from the primary node which includes the request, nodes speculatively execute requests without running any agreement and send reply messages to the client. The client waits for 3 f + 1 matching replies to accept the results. If the client timer is expired and the client has received matching replies from between 2 f + 1 and 3 f nodes, as presented in Figure 8, two more linear rounds of communication are needed to ensure that at least 2 f +1 nodes

![](images/51b008e8d97e2359f7f91d3338557b063b38c96ed32e2b44be3a5408435b68b3.jpg)  
Figure 9: SBFT protocol (fast path)

![](images/174db195df8b8d6da1c74c24d65e1c66315971c5eadfec92e716bd4ce3440849.jpg)  
Figure 10: SBFT protocol (slow path)

have committed the request.

SBFT [40]. SBFT<sup>4</sup> presents a linear optimistic fast path (Figure 9), assuming all nodes are non-faulty. In SBFT, upon receiving a pre-prepare message from the primary node, all nodes send sign-share messages to the commit collector (i.e., the primary in our figure). If the commit collector is able to collect 3 f + 1 sign-share messages, it puts them together to generate a commit message and broadcasts it to the backups. Otherwise (the commit collector does not receive messages from all backups in the sign-share phase and its timer is expired), SBFT switches to its slow path (Figure 10) and requires two more linear rounds of communication (prepare phase). The dual-path nature of SBFT requires nodes to sign each message with two schemes (i.e., 2 f + 1 and 3 f + 1). To send replies to the client, a single (execution collector) node receives replies from all nodes and sends a single (threshold) signed reply message.

CheapBFT [43]. CheapBFT (Figure 11) differs from PBFT in two major ways. First, it puts f nodes as passive nodes by optimistically assuming all nodes participating in the quorum (i.e., called active nodes) are honest. Second, it relies on trusted hardware to prevent equivocation. CheapBFT reduces the required quorum of active nodes to f+1 (the total number of nodes becomes 2f + 1) in its normal case execution, and reduces the number of phases from three to two as compared with PBFT (i.e., no pre-prepare phase). If an active node becomes faulty, it is replaced with a passive node.

Prime [4]. Prime (Figure 12) is a robust protocol by incorporating a pre-ordering stage. In the pre-ordering stage, nodes exchange the requests they receive from clients and periodically share a vector of all received requests, expecting the leader to globally order requests following those vectors. In this way, nodes can also monitor the leader to order requests in a fair manner. Prime also uses timers to periodically check performance of the protocol and replace the primary node if it does not provide acceptable performance (e.g., under slowness attack) corresponding to the current network condition.

![](images/fdfec42371b5fbbdbe2f7bae9af79f5ec96670cb86440612704c8e0272cabb87.jpg)  
Figure 11: CheapBFT protocol

![](images/45dbe33e5c8ebe72be34dfd5181b69f03ea9cff20aabb51b4919628f7ca8df62.jpg)  
Figure 12: Prime protocol

## B Switching BFT Protocols

In this section, we describe how BFTBrain performs the actual switching from BFT protocol t to t + 1.

Similar to Abstract, BFTBrain operates in epochs. Each epoch in BFTBrain can be considered as a Backup instance in Abstract, which is marked by the completion of k requests, where k is a predefined constant hyper-parameter. For each epoch, an existing BFT protocol in our action space (i.e., PBFT, Zyzzyva, CheapBFT, Prime, SBFT, and HotStuff-2) is selected by the learning agent and remains unchanged throughout the epoch.

The Backup instance in Abstract is a thin wrapper that can be put around an existing BFT protocol. Backup works as follows: it is inactive until it receives a request containing a valid init history, which is an unforgeable history generated by the preceding BFT instance. At this point, Backup sets its state by executing the requests in the init history it received. Then, it simply executes the first k requests committed by the underlying BFT protocol, aborts all subsequent requests, and returns the signed sequence of executed requests as the init history for the next BFT instance. A client can switch from a Backup instance t to instance t + 1 as soon as it receives f+1 signed messages from different replicas, containing an identical init history. The client uses the init history to invoke instance t+1. Once instance t aborts some requests and switches to t + 1, it cannot commit any subsequently invoked requests.

Optimizations of Abstract. Abstract also implements the following optimization for the switching procedure above: align switching from a Backup instance with a checkpoint in order to minimize the size of init history, which is transferred through clients. In Abstract, BFT instances t and t + 1 might be run on two different clusters, and not every instance is a Backup instance whose progress condition is k committed requests. For example, an instance could be Quorum whose progress condition is $3 f + 1$ matching history, or Chain whose progress condition is one correct reply, both of which require an honest client to validate the progress condition and initiate the switching. On the contrary, in BFTBrain, all BFT instances are run on the same cluster of machines, and every BFT instance is a Backup instance. Thus, the optimization can be taken one step further inside BFTBrain. First, instead of relying on the client, each replica has enough information to decide whether to switch or not. Once executing k requests, each replica multicasts an init history (i.e., checkpoint) to all other replicas. Second, an honest replica does not need to be blocked and wait for $f + 1$ signed matching init history and execute it before starting the new epoch, since the init history is already reflected in its local service state. Once k requests are committed in epoch t and the BFT protocol for t + 1 is derived by the learning agent, epoch t + 1 is invoked. In other words, the switching can be performed asynchronously inside BFTBrain with low overhead.

Speculative Backup instances. Backup can be easily implemented over an existing BFT protocol, except for speculative protocols where clients are the commit collectors, e.g., Zyzzyva. This is because such protocols rely on clients to decide if a request has been committed, while the replicas might not have enough information to tell. Specifically, in Zyzzyva, if a request commits in the slow path where the client only receives $2 f + 1$ replies with matching history (instead of $3 f + 1$ replies in its fast path) and multicasts a commit certificate to all replicas, the replicas can deterministically commit the request as well. However, if a request commits in the fast path, the client directly completes the request without notifying the replicas. Thus, the replicas can not decide whether the current epoch is finished.

To address this issue, when running speculative protocols in epoch t, BFTBrain enforces the k-th request (i.e., the last request in t) to be a special NOOP request and to be committed in the slow path. On each replica, the view-change timer for this request is only removed when it can be considered as committed. Specifically, for the k-th request, the leader acts as a dummy client and multicasts a commit certificate even if $3 f + 1$ replies with matching history are received. Upon receiving the commit certificate or f + 1 signed matching init history for epoch t + 1, replicas can safely consider the k-th request of epoch t as completed. Note that a malicious dummy client might refuse to multicast the commit certificate. In this case, view-change is triggered and a new leader will be elected, which will act as a new dummy client for this request.

Then, in the NEW-VIEW message, for this k-th request, the new leader always inserts a ORDER-REQ message where the original NOOP request is replaced by the NOOP request proposed by its own dummy client. For this special request, no safety issues exist since its content is not part of the service state. The mechanisms above guarantee that each honest replica will successfully commit this request (i.e., liveness), and thus concluding the current epoch.

Correctness of switching. Below, we discuss the safety and liveness of switching between epochs.

Safety. Abstract’s idempotency theorem [8] specifies that if individual BFT instances are correct, irrespectively of each other, then the system composed through switching is also correct. Since each BFT instance in BFTBrain is an existing protocol whose safety has been previously proven (instead of our newly invented protocol), the composed system is safe. Liveness. Abstract guarantees liveness if a request is not aborted by all instances, which can be made simple by reusing an existing BFT protocol as one of the instances. Apparently, BFTBrain satisfies this requirement too.

Moreover, to ensure liveness, Abstract exponentially increases the parameter k with every new instance of Backup by default. This is to prevent a corner case with very slow clients: k requests committed by a single Backup instance i might all be invoked by the same, fast client, while a slow client can then get its requests aborted by i. The same can happen with a subsequent Backup instance, and so forth. By exponentially increasing k, this liveness issue is resolved since no realistic load increases faster than exponentially. Alternatively, by having the replicas across different Backup instances share a client input buffer, such an issue can also be prevented without exponentially increasing k. BFTBrain takes the latter approach, since all epochs run on the same cluster, so the client input buffer is naturally shared across epochs.

## C Learning Coordination

In this section, we present BFTBrain’s learning coordination protocol and discuss the correctness of BFTBrain.

## C.1 Detailed Description of The Protocol

Algorithm 1 presents the detailed learning coordination protocol, where VBC (i.e., any “blackbox” validated Byzantine consensus primitive) is implemented using PBFT. As shown in lines 1-7, after executing w requests (a hyper-parameter) in epoch t, each node i collects local performance indicators $p _ { i } ^ { t - 1 }$ measured during epoch t − 1, featurizes the next state $f _ { i } ^ { t + 1 }$ , and broadcasts both metrics inside a report message. Each agent i collects the received valid report messages where $p _ { j } ^ { t - 1 }$ and $f _ { j } ^ { t + 1 }$ are non-null, into a local set report $\boldsymbol { Q } \boldsymbol { C } _ { i } ^ { t }$ Upon collecting $\dot { \boldsymbol { f } } + 1$ report messages from different agents, the agent triggers the coordination protocol for epoch t and starts a view-change timer $\tau _ { c , 1 }$ to track the progress (lines 8-11).

Each time an agent l becomes the leader, as shown in lines 12-15 (the view-change leader is omitted), it starts an additional timer $\tau _ { c , 2 }$ for collecting $2 f + 1$ reports. Once the size of $r e p o r t Q C _ { l } ^ { t }$ reaches $2 f + 1$ or $\tau _ { c , 2 }$ expires, the leader multicasts ⟨C-PROPOSE, $\nu _ { c } , n _ { c } , t , d \rangle _ { \sigma _ { l } }$ , reportQC<sup>t</sup>⟩ message to all agents, where $\nu _ { c }$ is the view in the coordination protocol, $n _ { c }$ is the sequence number in the coordination protocol, t is the epoch id, and d is the digest of reportQC<sup>t</sup>.

Table 3: The throughput of each studied protocol under different conditions. Each row characterizes a different condition, where the best throughput is highlighted in blue.
<table><tr><td colspan="6">Condition Parameters</td><td colspan="6">Throughput (tps)</td></tr><tr><td>f</td><td># of clients</td><td># of absentees</td><td>request size</td><td>proposal slowness</td><td>PBFT</td><td> $\mathrm { Z y z z y v a }$ </td><td>CheapBFT</td><td>Prime</td><td>SBFT</td><td>HotStuff-2</td></tr><tr><td>1</td><td>50</td><td>0</td><td>4KB</td><td>0ms</td><td>9133</td><td>13664</td><td>11822</td><td>4601</td><td>11067</td><td>6882</td></tr><tr><td>4</td><td>100</td><td>0</td><td>4KB</td><td>0ms</td><td>4316</td><td>10699</td><td>7966</td><td>4239</td><td>6414</td><td>7124</td></tr><tr><td>4</td><td>100</td><td>0</td><td>100KB</td><td>0ms</td><td>4261</td><td>6513</td><td>7353</td><td>4177</td><td>6518</td><td>6779</td></tr><tr><td>4</td><td>100</td><td>4</td><td>4KB</td><td>0ms</td><td>5386</td><td>1929</td><td>10011</td><td>4440</td><td>5347</td><td>8848</td></tr><tr><td>4</td><td>100</td><td>0</td><td>0KB</td><td>20ms</td><td>2435</td><td>2424</td><td>2433</td><td>4265</td><td>2432</td><td>6201</td></tr><tr><td>4</td><td>100</td><td>0</td><td>1KB</td><td>20ms</td><td>2435</td><td>2424</td><td>2432</td><td>4211</td><td>2433</td><td>6099</td></tr><tr><td>4</td><td>100</td><td>0</td><td>0KB</td><td>100ms</td><td>497</td><td>498</td><td>497</td><td>4257</td><td>497</td><td>3641</td></tr><tr><td>1</td><td>50</td><td>0</td><td>0KB</td><td>20ms</td><td>989</td><td>988</td><td>989</td><td>4527</td><td>989</td><td>2640</td></tr></table>

Once a coordinator agent i receives a valid c-propose with coordination sequence $n _ { c }$ that it has not voted for, it accepts that proposal and multicasts a c-prepare message if: (1) the size of corresponding report $\boldsymbol { Q } \boldsymbol { C } _ { l } ^ { t }$ is at least $f + 1 , ( 2 ) t$ is not committed and (3) $n _ { c } - 1$ is committed (lines 16-18).

Then, similar to PBFT, after the c-prepare and c-commit phases, the predicate c-committed $( \nu _ { c } , n _ { c } , t , r e p o r t Q C _ { l } ^ { t } )$ becomes true if $2 f + 1$ matching c-commit messages from different agents have been received. Once committed, agent i checks the size of $r e p o r t Q C _ { l } ^ { t }$ . If smaller than $2 f + 1$ , the learning algorithm $( \mathrm { i . e . }$ , retraining and inference based on predictive models) is not invoked, and the agent utilizes the same protocol for epoch $t + 1$ as in the current epoch t. It also initiates a view-change on the current BFT protocol used by its validator and multicasts a c-view-change message to all other agents. Here, $s _ { c }$ stands for the last stable checkpoint known to i in the coordination protocol, $C _ { c }$ is a set of c-checkpoint messages proving the correctness of $s _ { c } ,$ , and $P _ { c }$ is a set containing a set $P _ { r e p o r t Q C }$ for each reportQC that prepared at i with a coordination sequence number higher than $s _ { c } .$ . Each $P _ { r e p o r t Q C }$ contains the c-propose and c-prepare messages (lines 23-26). Otherwise, if the size is $2 f + 1$ , for reward and each state dimension, the median value is taken as the global reward $p ^ { t - 1 }$ and state $f ^ { t + 1 }$ . The state-action-reward triplet for epoch $t - 1$ is then added to the experience buffer, the predictive models are re-trained, and a promising BFT protocol is inferred for epoch $t + 1$ based on state $f ^ { t + \overline { { 1 } } }$ (lines 27-31). Finally, regardless of the size of report $\cdot Q C _ { l } ^ { t }$ , a c-checkpoint message is multicast to all coordination agents.

Upon timer $\tau _ { c , 1 }$ expires, each coordination agent multicasts a c-view-change message to all agents. Once receiving $2 f +$ 1 c-view-change messages from different agents, the new leader l begins the c-new-view phase similar to PBFT. At the end of this phase, l<sup>′</sup> checks all $P _ { r e p o r t Q C }$ of $P _ { c }$ components collected in the view-change quorum. If none of them includes a reportQC for epoch $t , l ^ { \prime }$ will multicast a c-propose message to all agents which carries the $r e p o r t Q C _ { l ^ { \prime } } ^ { t }$ it has collected.

We argue that the leader agent could also deliberately delay c-propose messages. However, unlike the active BFT instance in each epoch that has tens of thousands of requests to commit, this coordination protocol runs only once every epoch. Thus, the performance impact of such malicious behavior is negligible.

## C.2 Proof Sketch

Below, we formalize the safety, liveness, and robustness guarantees of BFTBrain, followed by the proof sketch.

Safety. For each epoch t, each honest learning agent will agree on the same feature and the same reward if its learning algorithm is invoked.

Proof: We prove by contradiction that only one reportQC can be committed for the same epoch t. First, by reduction to PBFT, c-propose, c-prepare, c-commit phases guarantee that for each coordination sequence $n _ { c } ,$ only one reportQC can be committed. Then, assume two different reportQC for the same epoch t are committed at different $n _ { c } \colon r e p o r t Q C _ { j } ^ { t }$ committed at $n _ { c , 1 }$ , and report $\mathcal { Q } C _ { k } ^ { t }$ at $n _ { c , 2 }$ , where $n _ { c , 1 } < n _ { c , 2 }$ and $D ( r e p o r t Q C _ { j } ^ { t } ) \neq D ( r e p o r t Q \ddot { C } _ { k } ^ { t } )$ . At least one honest agent i needs to accept the c-propose for both reportQC. Since the network is asynchronous, we consider two cases. If $n _ { c , 1 }$ is committed before $^ { n _ { c , 2 } }$ on i, i needs to accept c-propose with $r e p o r t Q C _ { k } ^ { t }$ when t is already committed. Otherwise if $n _ { c , 1 }$ is committed at the same time with or after $n _ { c , 2 } .$ , i needs to accept report $\boldsymbol { Q C } _ { k } ^ { t }$ whose coordination sequence is $n _ { c , 2 }$ , before $n _ { c , 2 } - 1$ is committed. Both cases contradict with line 17 of Algorithm 1. Thus, only one reportQC can be committed for the same epoch t. Finally, since an honest learning agent takes the median value of the same committed reportQC, they agree on the same feature and reward if reportQC includes $2 f + 1$ reports.

Following this safety property, through deterministic training $( \mathrm { i . e . }$ , using the same random seed on each learning agent), each honest learning agent in BFTBrain derives the same action (i.e., BFT protocol) for the same epoch t.

Liveness. BFTBrain guarantees that every honest agent eventually invokes its learning algorithm in the same epoch.

Proof: If fewer than $2 f + 1$ reports are collected, the learning algorithm will be ineffective (i.e. not invoked) for one epoch, and the BFT protocol chosen for the next epoch will be the same as the current one. We first show agents are able to commit a reportQC of $2 f + 1$ reports within f consecutive epochs (Part 1). We then show if such reportQC is committed for epoch t, every honest agent will invoke its learning algorithm in epoch t (Part 2).

Algorithm 1 Learning coordination   
▷ On each agent i   
1: Upon execution of w requests in epoch t   
2: if no state transfer happens during epoch $t - 1$ then   
3: Record performance $p _ { i } ^ { t - 1 }$   
4: if no state transfer happens during epoch t then   
5: Extract features $f _ { i } ^ { t + 1 }$ from executed requests in window w   
6: if $p _ { i } ^ { t - 1 } \neq$ null $\backslash f _ { i } ^ { t + 1 } \neq$ null then   
7: Multicast ⟨REPORT $, t , i , p _ { i } ^ { t - 1 } , f _ { i } ^ { t + 1 } \rangle _ { \sigma _ { i } }$ to all agents   
8: Upon receiving valid REPORT message m   
9: Add m to reportQC<sup>t</sup>   
10: if reportQC<sup>t</sup>. $s i z e = \stackrel { \cdot } { \boldsymbol { f } } + 1$ then   
11: Start timer $\tau _ { c , 1 }$   
▷ On the leader agent l   
12: Upon report $\boldsymbol { Q } \boldsymbol { C } _ { l } ^ { t }$ .size reaching $f + 1$   
13: Start timer $\tau _ { c , 2 }$ $\triangleright \tau _ { c , 2 } < \tau _ { c , 1 }$   
14: Upon timer $\tau _ { c , 2 }$ timeouts ∨ report $Q C _ { l } ^ { t } . s i z e = 2 f + 1$   
15: Multicast ⟨C-PROPOSE, $\nu _ { c } , n _ { c } , t , d \dot { \rangle } _ { \sigma _ { l } } , r e p o r t Q C _ { l } ^ { t } \rangle$ to all agents   
▷ On each agent i   
16: Upon receiving a valid C-PROPOSE from the leader   
17: if reportQC<sup>t</sup>.size ≥ f + 1 ∧ t is not committed $\wedge n _ { c }$ − 1 is committed   
then   
18: Multicast ⟨C-PREPARE, $, \nu _ { c } , n _ { c } , t , d , i \rangle _ { \sigma _ { i } }$ to all agents   
19: Upon receiving valid matching C-PREPARE from $2 f + 1$ different   
agents   
20: Multicast ⟨C-COMMIT, $, \nu _ { c } , n _ { c } , t , d , i \rangle _ { \sigma _ { i } }$ to all agents   
21: Upon receiving valid matching C-COMMIT from $2 f + 1$ different agents   
22: Commit $( \nu _ { c } , n _ { c } , t$ , reportQC<sup>t</sup>)   
23: i $\cdot r e p o r t Q C _ { l } ^ { t } . s i z e < 2 f + 1$ then   
24: protoco $l ^ { t + 1 } \gets { \boldsymbol { \mathit { \varepsilon } } } _ { k }$ rotocol<sup>t</sup>   
25: Initiate view change on validator i in protocol<sup>t</sup>   
26: Multicast ⟨C-VIEW-CHANGE, $, \nu _ { c } + 1 , s _ { c } , C _ { c } , P _ { c } , i \rangle _ { \sigma _ { i } }$ to all agents   
27: else   
28: $p ^ { t - 1 } \gets$ ← median $\{ m . p _ { j } ^ { t - 1 }$ |m ∈ reportQC<sup>t</sup>}   
29: $f ^ { t + 1 } \gets$ ← median $\{ m . f _ { j } ^ { t + 1 }$ |m ∈ reportQC<sup>t</sup>}   
30: Add $( f ^ { t - 1 } ,$ , prot $o c o l ^ { i - 1 } , p ^ { t - 1 } )$ to experience buffer   
31: protoco ${ \boldsymbol { \imath } } t { + } 1 \gets \mathrm { B }$ ESTPREDICTEDPROTOCOL $( f ^ { t + 1 } )$   
32: Multicast $\langle \mathsf { C } \cdot \mathsf { C } \mathsf { H } \mathsf { E } \mathsf { C } \mathsf { K } \mathsf { P } \mathsf { O } | \mathsf { N } \mathsf { T } , n _ { c } , t , i , r e p o r t { Q } C _ { l } ^ { n } \rangle _ { \sigma _ { i } }$ to all agents   
33: Upon timer $\tau _ { c , 1 }$ timeouts   
34: Multicast ⟨C-VIEW-CHANGE, $\nu _ { c } + 1 , s _ { c } , C _ { c } , P _ { c } , i \rangle _ { \sigma _ { i } }$ to all agents   
▷ On the leader agent l<sup>′</sup> of view $\nu _ { c } + 1$   
35: if no set in the $P _ { c }$ components has report $\boldsymbol { Q } \boldsymbol { C } _ { l } ^ { t }$ then   
36: Multicast ⟨C-PROPOSE, $\nu _ { c } + 1 , n _ { c } , t , d \rangle _ { \sigma _ { l ^ { \prime } } }$ , report $Q C _ { l ^ { \prime } } ^ { t } \rangle$ to all agents   
▷ The remaing view change routine are omitted here

Part 1: In the active BFT protocol of any certain epoch, there can be at most f honest validators placed in-dark by the malicious leader, since otherwise, f + 1 validators will trigger a view-change to replace the leader in the epoch. The agents on these in-dark validators will not send report messages accord ing to our protocol. In addition, at most f malicious agents can deliberately refuse to send report messages. Thus, each agent is guaranteed to receive at least $f + 1$ reports for epoch t, which starts a timer $\tau _ { c , 2 }$ on leader agent l for collecting $2 f + 1$ reports in reportQC<sup>t</sup> and a timer $\tau _ { c , 1 }$ on each agent for tracking the progress of coordination protocol. If reportQC<sup>t</sup> is committed, a view-change in the active BFT protocol used by validators will be initiated if it contains less than $2 f + 1$ reports. Since such coordination is run once every epoch, an honest leader validator will be found within at most f consecutive epochs. Otherwise, if $r e p o r t Q C _ { l } ^ { t }$ is not committed, the leader agent will be replaced while the current epoch waits for a report quorum to be committed.

Part $\underline { { 2 } } \colon$ If a reportQC of size $2 f + 1$ is committed on an agent, it is committed on at least $2 f + 1$ agents, otherwise c-viewchange is triggered and it will be committed in view $\nu _ { c } + 1$ or above. Thus, at least $f + 1$ honest agents will multicast a c-checkpoint message containing the $r e p o r t Q C$ as the service state of the coordination protocol. Every honest agent, even if it is placed in dark by the malicious leader agent, will receive this stable checkpoint and thus invoke its learning algorithm. Robustness. If honest feature/reward values form a range [r<sub>l</sub> , $r _ { h } ]$ , the global feature/reward taken by the learning agent always falls into this range.

Proof: According to our protocol, honest nodes never report invalid (e.g., zero or null) values to others, even when they are placed in-dark and recover their service state from others.

The learning agent only takes the median value of reportQC of size $2 f + 1$ , where at most f can be arbitrary values reported by malicious replicas, and the remaining $f + 1$ is guaranteed to be honest. Now we prove by contradiction: w.l.o.g., assume the median value of reportQC is $r _ { m } ,$ where $r _ { m } > r _ { h }$ . Since there are at least $f + 1$ honest values smaller than $r _ { m } ,$ to make $r _ { m }$ the median, at least $f + 1$ dishonest values larger than $r _ { m }$ need to be reported. This contradicts the fact that, at most f can be arbitrary values in reportQC.

## D Additional Experiment Results

## D.1 Comprehensive Performance Comparison

Table 3 presents the comprehensive performance comparison results, which were previously summarized by Table 1 in Section 2. Under each different condition (i.e., row), we list the throughput of each protocol in terms of transactions per second. For a fair comparison, the common internal parameters of all six protocols are configured with the same value: we set the batch size to be 10 and the view-change timer to be 100ms. The protocol-specific internal parameters (e.g., leader rotation interval of HotStuff-2, the aggregation delay for global ordering in Prime, the timer that distinguishes fast path vs. slow path in Zyzzyva) are configured with a reasonable value such that the protocol has good performance on all conditions.

## D.2 Randomized Sampling

Compared to the “cycle back conditions” experiment in Section 7.3, we created a benchmark that has more variations in the state space and introduced the variations more frequently. Specifically, each dimension in category State 1 and 2 (except F1) follows a certain normal distribution independently. We vary each dimension every 1s by randomly sampling from its distribution, and shift the mean and variance of such distribution every 20 minutes. During the first hour of the experiment, all validators (n = 13) are responsive, whereas during the second hour, f validators are non-responsive. The entire experiment lasts 2 hours. Compared to other dimensions, we varied F1 at a lower frequency, since in real deployment scenarios, client workloads vary more frequently than faults in the system. The exact distribution we used and their shifting pattern can be found here<sup>5</sup>.

![](images/faa1a5d5cc302cbd0cfba6725b456d86584a10e2b4eba78b320cbd437a050f3c.jpg)  
Figure 13: Adaptivity of BFTBrain compared to ADAPT under randomly sampled conditions.

![](images/f4d6c9b502830d9c9a5ff88f099dc1372217a3d0aba7d348adadc41384b59d3e.jpg)  
Figure 14: Adaptivity of BFTBrain compared to ADAPT under different hardware (WAN).

We compare BFTBrain with state-of-the-art learning based approach ADAPT, which is pre-trained with complete data that we collected in this setup when running BFTBrain. Figure 13 shows the number of committed requests with respect to time. During the first 40 minutes, ADAPT performs even slightly better than BFTBrain. This is because BFTBrain incurs a few explorations (i.e., chooses sub-optimal protocols) when starting the system from scratch and the experience buckets are all empty, while ADAPT exploits its prior knowledge and thus avoids all such explorations. However, starting from 40 minutes, when the condition varies towards a more Byzantine setup (i.e., with persistent in-dark attacks and leaders that appear randomly slow), BFTBrain gradually outperforms ADAPT since the latter does not featurize faults in the system. Thus, although pre-trained with complete data, ADAPT consistently picks sub-optimal protocols since its predictive model does not have enough information to tell how the condition changed. As a result, during the entire 2-hour deployment, BFTBrain commits 44% more requests than ADAPT.

![](images/33e266215f54d2149d42367b7a862b0b75b3a5662e3c2c99ad856a66aa59de3d.jpg)  
Figure 15: Learning overhead of BFTBrain in each epoch.

Compared to the 14% improvement in the “cycle back” experiment, BFTBrain improves ADAPT by a larger margin in this experiment. The reason is that some input factors in the cycle back experiment are correlated, e.g., a request size near zero is correlated with high proposal slowness. Thus, although ADAPT suffers from incomplete features, it indirectly learns the optimal protocol under high proposal slowness using other features, as shown in Figure 2 between 90-150 minutes. However, the randomized sampling in this experiment breaks such a correlation.

## D.3 Adaptivity under WAN

Figure 14 plots BFTBrain and ADAPT’s throughput with respect to time on the “Row 1 (WAN)” setup described in Section 7.4. Here, ADAPT is pre-trained with complete data we collected on “Row 1 (LAN)”, while BFTBrain is started from scratch. BFTBrain converges to the optimal protocol Cheap-BFT after a few explorations. On the contrary, ADAPT does not perform any explorations and performs relatively well from the very beginning, but is stuck at the sub-optimal decision Zyzzyva. This is because the supervised model ADAPT trained is dependent on the hardware. Therefore, ADAPT cannot transfer what it learned on a LAN setup to a WAN setup, unless running a prolonged data re-collection process and re-training the supervised model before this new deployment.

## D.4 Overhead of BFTBrain

Figure 15 plots BFTBrain’s training and inference overhead in each epoch. Labels indicate the dominant protocol that BFTBrain chooses in each segment of the figure.