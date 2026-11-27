![](images/a8f2620bec37996a45e042e5de91de4836387d0cbc5ded1c22a8197c298e2134.jpg)

THE ADVANCED COMPUTING SYSTEMS ASSOCIATION

Optimizing RLHF Training for Large Language Models with Stage Fusion

Yinmin Zhong, Zili Zhang, Bingyang Wu, and Shengyu Liu, School of Computer Science, Peking University; Yukun Chen, Changyi Wan, Hanpeng Hu, Lei Xia, Ranchen Ming, and Yibo Zhu, StepFun; Xin Jin, School of Computer Science, Peking University

https://www.usenix.org/conference/nsdi25/presentation/zhong

This paper is included in the Proceedings of the 22nd USENIX Symposium on Networked Systems Design and Implementation.

April 28–30, 2025 • Philadelphia, PA, USA

978-1-939133-46-5

Open access to the Proceedings of the 22nd USENIX Symposium on Networked Systems Design and Implementation is sponsored by

King Abdullah University of Science and Technology

# Optimizing RLHF Training for Large Language Models with Stage Fusion

Yinmin Zhong<sup>1</sup> Zili Zhang<sup>1</sup> Bingyang Wu<sup>1</sup> Shengyu Liu<sup>1</sup> Yukun Chen<sup>2</sup> Changyi Wan<sup>2</sup> Hanpeng Hu<sup>2</sup> Lei Xia<sup>2</sup> Ranchen Ming<sup>2</sup> Yibo Zhu<sup>2</sup> Xin Jin<sup>1</sup>

<sup>1</sup>School of Computer Science, Peking University <sup>2</sup>StepFun

## Abstract

We present RLHFuse, an efficient training system with stage fusion for Reinforcement Learning from Human Feedback (RLHF). Due to the intrinsic nature of RLHF training, i.e., the data skewness in the generation stage and the pipeline bubbles in the training stage, existing RLHF systems suffer from low GPU utilization. RLHFuse breaks the traditional view of RLHF workflow as a composition of individual tasks, splitting each task into finer-grained subtasks, and performing stagefusion to improve GPU utilization. RLHFuse contains two key ideas. First, for generation and inference tasks, RLH Fuse splits them into sample-level subtasks, enabling efficient inter-stagefusion to overlap the execution of generation and inference stages, thus mitigating the original generation bottleneck dominated by long-tailed samples. Second, for training tasks, RLHFuse breaks them into subtasks of micro-batches and performs intra-stage fusion to concurrently execute these subtasks in the training stage with a fused pipeline schedule, effectively mitigating the pipeline bubbles. The experiments show that RLHFuse increases the training throughput by up to 3.7×, compared to existing systems.

## 1 Introduction

The rise of Large Language Models (LLMs) marks a revolutionary leap in generative AI. Despite the impressive capabilities of LLMs, many studies [1–3] have shown that LLMs often display unintended behaviors. To address these issues, Reinforcement Learning from Human Feedback (RLHF) [4] has been introduced, aiming to align LLMs with human intent after pre-training. With a concrete and well-defined reward tar get, RLHF enhances the ability of LLMs in multiple domains. Figure 1 shows the typical RLHF training workflow, which involves six different tasks divided into three stages. The Actor model first generates samples with the input prompts and passes them to the Reference, Critic, and Reward models for inference, finally the loss is calculated to train both the Actor and Critic models, while the other two models remain frozen. There are barriers between stages due to the data and weight dependencies.

![](images/bceddbcafee69c6a1afed6807e3de1c38d041fa500e01bb6e65e6a870f31d667.jpg)  
Figure 1: RLHF workflow [4] and the problems in the generation and training stages of existing RLHF training frameworks.

To enable efficient training of RLHF, existing frameworks [5–7] have proposed a series of optimizations, such as select ing tailored parallel strategies for each task and optimizing the data exchange during stage transitions. However, these techniquesfundamentally treat the RLHF workflow as a sim ple composition of individual tasks, failing to delve into the inherent characteristics and structure inside the tasks, thereby missing significant optimization opportunities. In production deployments, we have observed two issues within current frameworks that severely impact training efficiency, as indicated by the grey area in Figure 1.

The first issue arises from the data skewness in the generation stage, where the output length of generated samples follows a long-tailed distribution. This phenomenon is broadly observed during LLM generation (§2.2) and this data diversity is critical to the robustness of RL training. On the one hand, during the latter part of the generation stage, only a small number of long-tailed samples remain processing, but a large batch size is required for generation to improve GPU utilization (§2.1). On the other hand, later tasks cannot start in advance due to data dependencies. As a result, the generation time is dominated by the longest sample and the GPU utilization is low, as shown in the upper right of Figure 1. Although numerous optimization techniques [8–12] are proposed to improve the generation speed and throughput, they cannot alter the inherent long-tail phenomenon and thus fail to solve the problem. Making the problem even worse, as the maximum output length of LLMs continues to grow [13, 14], this long-tail phenomenon will become more significant.

The second issue stems from the pipeline bubbles in the training stage. With the explosive growth in the size of LLMs, higher pipeline parallelism (PP) size is needed to scale train ing. When LLMs reach hundreds of billions of parameters, it is quite common for PP size to reach a few dozen [15, 16]. However, the proportion of pipeline bubbles increases with PP size, significantly reducing training efficiency. In RLHF, there are two training tasks, each may evolve a specific LLM with hundreds of billions of parameters, which amplifies this inefficiency. Despite that various approaches have been proposed to reduce pipeline bubbles when training individual models [17–20], the remaining bubbles still pose a significant challenge under synchronous training semantics.

To this end, we propose RLHFuse, which tackles the longtailed generation issue and pipeline bubbles by employing subtask-level optimizations. By breaking down the task into finer-grained subtasks, RLHFuse opens up new design space to fuse the stage execution. This is orthogonal to current RLHF frameworks [5–7] that optimizes on the task-level to choose the optimal parallel strategies for each task or reduce the task switching overhead. RLHFuse focuses on how to execute the RLHF workflow efficiently with stage fusion after the parallel strategies are chosen. RLHFuse exploits the opportunities at the subtask level and proposes two new techniques, i.e., data-aware inter-stagefusion and model-aware intra-stage fusion. These two techniques leverage the unique system characteristics of RLHF training to fuse the execution across different tasks, thus effectively addressing the data skewness and pipeline bubbles, respectively.

For data skewness, we split the generation and inference tasks into sample-level subtasks and then the dependency granularity between the generation and inference stage can be refined from stage-level to sample-level. This is due to the fact that the computation of the two stages is essentially independent for different samples. To leverage this insight, we design a lightweight and efficient migration algorithm to automatically detect when the generation stage enters the inefficient long-tail processing phase and migrate the remaining long-tailed samples to a limited number of GPUs. The freed-up resources are used to launch the inference tasks. This approach enables inter-stage fusion and dynamically adjusts the migration timing in each iteration according to the work load, thereby maximizing overall efficiency.

For pipeline bubbles, we break the training task into subtasks of micro-batches. Pipeline bubbles are essentially caused by dependencies between subtasks of the same model. Fortunately, in the RLHF training stage, there are two independent models, and their subtasks are mutually independent. Based on this observation, we employ a fused pipeline schedule to enable intra-stage fusion, which executes the training tasks on the same set of GPUs with bidirectional pipelines, effectively filling each other’s pipeline bubbles. We design a lightweight schedule generation algorithm that can produce near-optimal schedules for Actor and Critic models of any size and parallel configurations.

In addition, we apply a series of system optimizations covering each RLHF stage, transforming RLHFuse into a production-ready framework to support the RLHF training of our internal products. We evaluate RLHFuse on various LLMs and real-world datasets. Compared to state-of-the-art solutions, RLHFuse improves the throughput up to 3.7×.

In summary, we make the following contributions:

• We identify the key issues within current RLHF training frameworks and propose to view the RLHF workflow from a finer-grained subtask-level perspective.

• We present RLHFuse, a highly efficient RLHF training framework that utilizes inter- and intra-stage fusion to improve the training throughput.

• We conduct a comprehensive evaluation of RLHFuse and compare it with state-of-the-art RLHF training solutions.

## 2 Motivation

In this section, we first introduce the basics of RLHF training (§2.1) and then point out the problems in existing RLHF training systems (§2.2).

## 2.1 Background

One complete RLHF process consists of three key steps: supervised fine-tuning, reward model training, and model alignment using the PPO algorithm [21]. The first two stages both train a single LLM, which has been studied by previous work like Megatron-LM [15] and MegaScale [16]. The third stage, which this paper focuses on, is unique and complex in terms that it involves multiple models and stages. Next, we provide a detailed overview of the RLHF models and workflow.

RLHF models. Typically, RLHF training involves four LLMs in total: Actor, Ref, Critic, and RW. The Actor model, which is the primary model to be trained and the final product after RLHF, serves as the agent in the RL semantics. Given a prompt, each token it generates autoregressively is considered an action, and the goal of the PPO algorithm is to guide it to produce actions that align with the reward target. The Reference model (Ref) is initialized from the original Actor model, but is frozen (i.e., weights do not update) during training. It provides Kullback-Leibler (KL) divergence regularization to ensure the Actor model does not deviate excessively from its original version during training or generate nonsensical outputs. The Reward model (RW) is trained on human-labeled preference data to score each sample generated by the Actor model, which guides the Actor model to generate responses that align with human preferences. It is also frozen during the RLHF training. The Critic model, initialized from the RW model, serves as the value model to evaluate the actions taken by the Actor. It provides finer-grained feedback on the action level to guide Actor towards better decisions.

RLHF workflow. The workflow of one RLHF training iteration contains three main stages:

Generation stage. The Actor model generates responses for the prompts in the current batch. This process involves a prefill phase and a decoding phase. The prefill phase processes the prompt to generate the first output token. Then the decoding phase sequentially generates subsequent tokens in multiple steps autoregressively (i.e., each decoding step generates a new token based on tokens generated in previous steps until reaching a termination token). Ultimately, each prompt and its corresponding response form one training sample for this iteration, referred to as a rollout or trajectory in the context of RL. To increase sample efficiency, it is common to generate many samples in one iteration.

Inference stage. The Ref, RW, and Critic models each perform a forward pass on the generated samples. It is similar to the prefill phase in the generation stage but does not generate the next token. Instead, the output logits are used to calculate the training loss in the Training stage. Note that the execution time of each inference task depends on the model size and is generally not the same.

Training stage. In the PPO algorithm, unlike traditional LLM training, all the samples are divided into several mini-batches and the model weights need to be updated after training on each mini-batch. Concretely, for each mini-batch, the Actor and Critic models first perform a forward pass, then calculate the loss using the results from the inference stage and performing a backward pass to update the parameters. After the Actor completes training on all mini-batches, it uses the up-to-date parameters for the generation in the next iteration.

LLM parallelization. Various parallelism methods are proposed to scale training, guided by the scaling law [22]. Data Parallelism (DP) replicates the model weights and distributes the data among the replicas to execute in parallel. It requires gradient synchronization across the replicas after each iteration. Tensor Parallelism (TP) assigns individual operators over multiple GPUs, with each executing part of the computation in parallel. It requires significant communication, so it is typically used within a node to leverage the high-bandwidth NVLINK connections. Pipeline Parallelism (PP) organizes LLM layers into stages, each running on a separate device or node. It partitions the input batch into multiple “microbatches” to form pipeline execution and accumulate the gradients of the entire input batch. Each parallel method has its own advantages, so in practice all three parallel strategies are used together to scale training, such as Megatron-LM [15] and

![](images/920f5ef7959dd72843ec9df8c76790521dd734317d5413e9653a0fc5c06e79c2.jpg)

![](images/2f08774eac6c75c410309000004fe6706e144c82b2c380ef230543e8e0a62558.jpg)  
Figure 2: Left: The output length CDF of models in the LMSYS-Chat-1M dataset. The vertical dotted line indicates the P99.9 output length. Right: The RLHF training iteration breakdown on the internal model and datasets under different maximum output lengths.

MegaScale [16] in pre-training [15] as well as ReaLHF [6] and HybridFlow [5] in RLHF training.

## 2.2 Problems in RLHF Training

During our practical deployment of RLHF training, we identified two key issues in the Generation and Training stage within existing RLHF training systems that contribute to substantial GPU under-utilization.

Generation Stage: data skewness. One major problem in the generation stage is that the response length of generated samples exhibits a long-tailed distribution, meaning that a few samples are significantly longer than the others. Due to data dependencies, the inference tasks cannot start until the generation task finishes. Consequently, even only a few longtailed samples force the inference tasks to wait. This leads to significantly low GPU utilization in the generation stage because the decoding phase of LLM generation is memorybandwidth-bound, requiring a large batch size (typically a few hundred) to maintain high GPU utilization.

This long-tail phenomenon is prevalent and pronounced in the LLM generation. Figure 2 (left) shows the CDF of output length distribution in LMSYS-Chat-1M dataset [23], which collects one million user requests and corresponding responses from various models on the popular LLM evaluation platform Chatbot Arena. We observe this long-tail distribution across models of varying sizes, both open-source and proprietary. The vertical dotted lines mark the 99.9-th percentile length corresponding to each model, which is more than ten times the median length. In practice, it is common to generate over 1,000 samples in each iteration, meaning that almost every iteration will encounter long-tailed samples.

Internally, we also observe this pattern during the RLHF training of a proprietary model with hundreds of billions of parameters. Figure 2 (right) presents the iteration time breakdown under different maximum output length settings. The time spent generating long-tailed samples (dark blue bar) accounts for more than half of the total generation time. The situation gets worse as the maximum generation length increases, which leads to a substantial rise in iteration time. It is worth noting that this change only affects the long-tailed samples (< 1%), but the results indicate that this very small portion of long-tailed samples can have a significant impact on the overall system performance. As user applications increasingly demand lengthy outputs [13, 14, 24], the inclusion of samples with long response lengths in RLHF training becomes more common and important, making the long-tail phenomenon an urgent problem in real deployment.

![](images/f1a76140ee4bfa0252836001da9653a2ebe5e7c0bb21606547986281c6b3c765.jpg)  
Figure 3: The timeline of 1F1B [18] and interleaved 1F1B [15] pipeline schedule with 4 pipeline stages and 4 micro-batches.

Training Stage: pipeline bubbles. With the exponential growth in the size of LLMs, higher parallelism is required to scale training. While TP size is generally limited to the number of GPUs within a single node (typically 8) due to the significant communication overhead, and DP size increases the memory consumption of model weights linearly. Consequently, PP has become a critical method for scale training.

Scaling the PP size is not a free lunch, as pipeline bubbles can significantly impact training efficiency. Concretely, in the most commonly used 1F1B pipeline schedule [18] as shown in Figure 3 (upper), the pipeline bubble percentage is $\frac { N - 1 } { N - 1 + M }$ with N PP stages and M micro-batches. One simple way to reduce the bubble percentage is to increase M. However, the global batch size is constrained by the converging conditions and cannot be increased indefinitely. Additionally, in RLHF, the global batch is first divided into several mini-batches, then distributed among the DP groups, and finally split into microbatches, further limiting M. As N scales with the model size to approach M, which is quite common when scaling LLMs to hundreds of billions of parameters, the bubble percentage is about 50%. This means that about half of the GPUs are idle during training, leading to a significant waste of resources.

Interleaved 1F1B scheduling [15] is proposed to mitigate the pipeline bubbles. As shown in Figure 3 (bottom), it divides the LLM into more fine-grained model chunks, with each stage hosting $K ( K > 1 )$ model chunks, reducing the pipeline bubble percentage to $\frac { N - 1 } { N - 1 + K M }$ . However, it not only introduces a K-fold communication overhead but also exacerbates the imbalances across PP stages. As a result, K is typically set to a small constant in practice, leaving room for further optimizations.

Other works [18, 20] aim to eliminate pipeline bubbles; however, they either violate the synchronous training semantics [18] or rely on specific assumptions [20]. As a result, pipeline bubbles still pose a significant problem in LLM training, especially when the model size keeps scaling.

![](images/c7ef36e744f116dc765bc984cb3d2b38bf55fb381062ae562357fb8ab080aa78.jpg)  
Figure 4: RLHFuse architecture.

Summary. Essentially, the above issues are caused by the inherent characteristics of RLHF, which are difficult to eliminate through task-level optimizations. Existing systems treat the task as the smallest execution unit and overlook its internal structure, thereby missing a huge optimization opportunities.

## 3 RLHFuse Overview

To this end, we present RLHFuse to address data skewness in the generation stage through data-aware inter-stage fusion (§4) and mitigates pipeline bubbles in the training stage with model-aware intra-stage fusion (§5). Additionally, RLHFuse adopts a series of system optimizations (§6) tailored for RLHF training. Here we provide a brief overview of RLHFuse as shown in Figure 4.

Workflow. With specific algorithm, model, and cluster configurations as input, RLHFuse first configures efficient paral lel and deployment strategies following the approach in ReaLHF [6] and HybridFlow [5]. For each task within the RLHF workflow, RLHFuse assigns it a tailored parallel strategy to maximize GPU utilization. At runtime, RLHFuse launches each task with its corresponding parallel strategy on the designated device mesh following the workflow dependency and handle the weight redistribution and data transmission between different tasks to ensure synchronous training semantics. Meanwhile, RLHFuse utilizes data-aware inter-stage fusion to fuse the generation and inference tasks and modelaware intra-stage fusion to fuse the training tasks.

Inter-stage fusion. As depicted in the left part of Figure 4, during the generation stage, there are multiple model instances, each managing complete model weights and part of the samples. RLHFuse actively monitors each generation instance and triggers migration when the number of remaining samples is below a particular threshold. The remaining samples are migrated to some dedicated generation instances which are designated to handle long-tailed samples. Subsequently, the resources of the original generation instances are repurposed to launch inference tasks, thereby allowing for the overlap of inference tasks with the generation of long-tailed samples and fusing the execution of the two stages.

Intra-stage fusion. As shown in the right part of Figure 4, in the training stage, RLHFuse leverages the insight that another inverse pipeline can complement current pipeline execution. It utilizes a lightweight algorithm to generate a fused pipeline schedule based on the model size and parallel strategies of the Actor and Critic model, which minimizes the pipeline bubbles and activation memory usage.

## 4 Data-aware Inter-Stage Fusion

In this section, we first analyze the opportunities of fusing the generation and inference stages (§4.1). We then introduce the fused execution plan to maximize the overlap between the two stages while preserving the data dependency (§4.2).

## 4.1 Opportunities and Challenges

Opportunities. The dependency between the two stages is predicated on the sample level, implying that once a sample completes its generation stage, it can seamlessly advance to the inference stage. This key observation motivates us to break the task into sample-level subtasks without violating original synchronous training semantics. Consequently, we can initiate inference tasks as soon as there exist completed samples in the generation stage.

Based on this, we design a fused execution plan that overlaps the generation and inference stages. Specifically, the fused plan first detects the point when the generation instance enters the long-tail decoding phase. At this juncture, most of the samples have finished their generation stage but are waiting for the inference stage to start. Each instance only leaves a few long-tailed samples to process, which is memorybandwidth-bound as discussed in §2.2. This condition facil itates the migration of samples from all instances to a few designated instances. This migration not only consolidates the GPU utilization of the receiving instances but also releases resources from the sending instances. The released resources are then promptly utilized to launch inference tasks in advance. One example of a fused execution plan is shown in Figure 5. This approach greatly improves the GPU utilization and optimizes the overall execution time of the two stages.

Challenges. With the inter-stage fusion, the problem now lies in generating an efficient fused execution plan that decides the migration timing, destination, and mechanism. These three factors significantly affect the overall execution time of the two stages, and therefore must be chosen carefully.

Given that inter-stage fusion appears so promising, a natural question arises: can we break the synchronization between the inference and training stages similarly? Unfortunately, training tasks require each mini-batch to maintain the same data distribution, which necessitates random sampling from all the generated samples. To satisfy this requirement, it implicitly introduces an unavoidable synchronization boundary.

![](images/dba1798df730e53e8b6e02adc4ae8d6064c52fb923cca84b7c68b66647f581ff.jpg)  
Figure 5: The timeline of serial (top) and fused (bottom) execution of generation and inference stages.

## 4.2 Fused Execution Plan

The objective of the inter-stage fusion is to overlap the execution of the two stages as much as possible without affecting the original generation task’s execution time, thereby minimizing the overall execution time of the two stages. Following this objective, we detail the migration triggering, destination, and mechanism below.

Migration triggering. Triggering the migration significantly influences the efficiency of overlapping the two stages. If migration is triggered too early, there remain excessive generation samples. The migration results in only a few model instances remaining available to continue the generation task, as most are redirected to handle inference tasks. This scenario places an excessive load on the few generation instances, leading to prolonged execution times for the original generation task and ultimately extending the overall process. Conversely, if the migration is triggered too late, it loses most of the overlapping opportunity. Based on the above analysis, we propose a migration threshold, denoted as $R _ { t }$ . When the number of remaining samples in the generation stages falls below $R _ { t }$ the migration is triggered. To optimize system performance and minimize total execution time, carefully determining $R _ { t }$ is essential to find the best trade-off.

To determine the optimal $R _ { t } .$ , we initially conducted offline generation trials on the training dataset to analyze the length distribution of the generated samples. This analysis enables us to estimate the computational load for both the generation and inference stages accurately and simulate the execution time of the fused execution plan. Due to the determinism and reproducibility of LLM computation, the simulation technique for LLM training [25, 26] and inference [27, 28] is well-studied. We then systematically test $R _ { t }$ values ranging from 5% to 95% of the global batch size, simulating the overall execution time under each $R _ { t }$ . The optimal $R _ { t }$ is identified as the value that yields the minimum simulated execution time. Additionally, during runtime, we refine the distribution by incorporating new generation samples, which allows us to update $R _ { t }$ as needed to continually optimize performance.

Note that it is possible to achieve finer-grained overlapping by triggering migration more than once. However, we find that in practice, the generation time of long-tailed samples often exceeds the execution time of inference tasks, so one migration is usually sufficient to fully overlap the entire inference stage, as shown in §7.2.

Migration destination. Once the migration timing is determined, we need to select m generation instances to handle the remaining samples. Assume there are n generation instances in total, then there will be $n - m$ instances to be repurposed for inference tasks. To determine m, we revisit the computation characteristics of the generation task. During the decoding phase of generation, which is highly memorybandwidth-bound, as long as the batch size does not exceed a certain threshold that saturates the GPU (denoted as $B S _ { m a x } )$ the latency of each decoding iteration remains almost con stant [28, 29] thanks to the massive parallel computing units of modern GPUs. The value of $B S _ { m a x }$ depends on the specific GPU hardware and can be determined through prior profiling. Based on this, we set the first constraint as $\begin{array} { r } { m \geq \frac { R _ { t } } { B S _ { m a x } } } \end{array}$ , which ensures that the generation time of long-tailed samples remain unchanged as before the migration.

Another factor to consider is the memory constraint. During LLM generation, the key-value cache is maintained for each token position for autoregressive generation. When the sequence length is long, this memory consumption becomes non-negligible [30]. Therefore, we need to ensure that the target instances have sufficient memory to accommodate the remaining long-tailed samples, avoiding out-of-memory issue or blocking the sample processing. Thus, we set the second constraint as $m \geq \frac { R _ { t } * \mathbf { \hat { M } } } { C }$ , where M denotes the key-value cache consumption of the sample with the maximum output length and C is the available GPU memory of the target instance allocated for key-value cache. In summary, the final m is determined by the maximum of the two constraints.

Next, we need to determine which m out of the n generation instances to process the remaining long-tailed samples. To minimize migration overhead, we select the top m instances that have the most samples remaining. This strategy minimizes the total number of samples requiring migration.

Migration mechanism. To migrate an unfinished sample to the target instance, we have two choices. The first approach is to transfer the generated key-value cache to the target instance over the network, allowing it to continue the subsequent generation immediately upon receipt. The overhead in this case primarily comes from the network transmission. The second approach is to discard the key-value cache and only transmit the generated tokens of the sample. Compared to the first approach, this method incurs minimal network latency but comes at the cost of rerunning the prefill phase to generate the key-value cache. The choice of migration mechanism depends on the GPU hardware and network bandwidth. In our experiments, thanks to the high-bandwidth RDMA connections, we choose the first approach and the migration overhead is negligible compared to the iteration time, as shown in §7.2.

After completing the migration, we can release the GPU resources of the remaining $n - m$ generation instances to launch inference tasks. This process involves weights redistribution and data transmission to prepare the context of inference tasks, which we discuss in $\ S 6$ . Once the inference tasks are launched, the remaining long-tailed samples can be streamed to the inference instances as soon as their generation stage is completed, allowing for seamless processing. Additionally, if the long-tail generation task finishes first, we release its resources for the inference tasks.

## 5 Model-aware Intra-Stage Fusion

In this section, we first analyze the opportunities of fusing the two tasks in the training stage (§5.1). Then we propose a lightweight algorithm to generate the fused pipeline schedule to minimize the pipeline bubbles and memory usage (§5.2).

## 5.1 Opportunities and Challenges

Opportunities. During the RLHF training stage, the Actor and Critic models are trained independently. Inspired by the bi-directional pipeline schedule [19] from Chimera, we can break the two training tasks into subtasks of micro-batches and co-locate these subtasks to mutually fill the pipeline bubbles of each other. Originally, Chimera enhances single-model training by replicating the model and trains the replicated model with 1F1B schedule in opposite pipeline directions, as depicted in Figure 6(a). This approach not only mitigates pipeline bubbles but also brings a balanced distribution of activation memory. RLHF training stage inherently involves two distinct models, enabling us to apply the fused pipeline schedule without extra model replication.

Challenges. In Chimera, the bi-directional pipeline schedule utilizes one identical model replica with uniform size and parallel strategy, resulting in a symmetric execution flow. In contrast, RLHF involves training heterogeneous Actor and Critic models, which differ not only in size but also in their optimal parallel strategies. Consequently, the symmetric schedule from Chimera is no longer applicable in the face of model heterogeneity in terms of size and parallel configuration. In the following, we introduce a lightweight and efficient algorithm to automatically generate the fused pipeline schedule under this more generalized setting.

## 5.2 Fused Pipeline Schedule

Problem transformation. Assume the parallel strategies for models A and B are $( d p _ { 1 } , p p _ { 1 } , t p _ { 1 } )$ and $( d p _ { 2 } , p p _ { 2 } , t p _ { 2 } )$

![](images/5e8331d58429e27c062285de2b4f6a28da543878e01a3098ec50328c5f43f231.jpg)  
(a) Chimera [19]

![](images/089a320596021f3c0d41e832e1aa3f36f9e7de73113944c7d015cfd8e98afe90.jpg)  
(b) RLHFuse

Figure 6: (a) An example of the symmetric bi-directional pipeline schedule used in Chimera [19] with four pipeline stages and four micro-batchs. (b) An example to show our method can fuse two different models with different numbers of pipeline stages.
<table><tr><td rowspan=1 colspan=1>Symbol</td><td rowspan=1 colspan=1>Description</td></tr><tr><td rowspan=1 colspan=1> $\overline { S }$ </td><td rowspan=1 colspan=1>The fused pipeline schedule.</td></tr><tr><td rowspan=1 colspan=1> $l _ { i j }$ </td><td rowspan=1 colspan=1>The latency of subtask $S _ { i j } .$ </td></tr><tr><td rowspan=1 colspan=1> $C$ </td><td rowspan=1 colspan=1>The activation memory capacity of each stage.</td></tr><tr><td rowspan=1 colspan=1> $K _ { 1 }$ </td><td rowspan=1 colspan=1>The fusion factor of model $A .$ </td></tr><tr><td rowspan=1 colspan=1> $K _ { 2 }$ </td><td rowspan=1 colspan=1>The fusion factor of model B.</td></tr><tr><td rowspan=1 colspan=1> $N$ </td><td rowspan=1 colspan=1>The total number of pipeline stages to be fused.</td></tr><tr><td rowspan=1 colspan=1> $N _ { 1 }$ </td><td rowspan=1 colspan=1>The number of pipeline stages of model A.</td></tr><tr><td rowspan=1 colspan=1> $N _ { 2 }$ </td><td rowspan=1 colspan=1>The number of pipeline stages of model B.</td></tr><tr><td rowspan=1 colspan=1> $M _ { 1 }$ </td><td rowspan=1 colspan=1>The number of micro-batches for model A.</td></tr><tr><td rowspan=1 colspan=1> $M _ { 2 }$ </td><td rowspan=1 colspan=1>The number of micro-batches for model B.</td></tr></table>

Table 1: Key notations in problem formulation.

which denotes the parallel degree of each 3D-parallelism dimension. Each will utilize all the GPUs in the cluster. We require that tp is the powers of two, which is commonly adopted in practice. For the case where $t p _ { 1 } \neq t p _ { 2 }$ , the challenge for a fused pipeline schedule lies in the fact that the pipeline stage of the two models contains a different number of GPUs. Without loss of generality, we assume $t p _ { 1 } = s \times t p _ { 2 }$ . In this situation, we merge every s consecutive pipeline stages of model B into one stage, redividing model B into $\frac { p p _ { 2 } } { s }$ pipeline stages. This ensures that each stage of both models uses the same number of GPU resources. Note that here we require $p p _ { 2 }$ to be divisible by s, which is easy to realize in practice. After that, we can transform the problem into fusing $K _ { 1 }$ pipeline groups of model A with $K _ { 2 }$ pipeline groups of model B, where $K _ { i }$ denotes the fusion factor and $K _ { 1 }$ and $K _ { 2 }$ are coprime. Figure 6(b) illustrates an example of $\left( K _ { 1 } , K _ { 2 } \right) = \left( 1 , 2 \right)$ . Next, we precisely define the fused pipeline schedule and formulate the problem. Table 1 summarizes the key notations.

Problem formulation. We assume the two models to be fused each has $N _ { 1 }$ and $N _ { 2 }$ pipeline stages $( K _ { 1 } \times N _ { 1 } = K 2 \times N _ { 2 } =$ N), and each pipeline needs to process $M _ { 1 }$ and $M _ { 2 }$ microbatches, respectively. Since the global batch size is fixed, we have $K _ { 1 } \times M _ { 1 } = K 2 \times M _ { 2 }$ . The fused pipeline schedule is represented as a matrix S, where $S _ { i j }$ represents the j-th subtask (micro-batch) to be scheduled in the i-th stage. Since there are N stages in total and each stage needs to process the forward and backward computation for all micro-batches of the two models exactly once, the shape of S is $N \times 2 ( M _ { 1 } +$ $M _ { 2 } )$ . The latency of subtask $S _ { i j }$ can be profiled in advance and is denoted as $l _ { i j }$ . Note that not all S can be scheduled. A valid schedule must satisfy the following constraints:

Algorithm 1 Generate Fused Pipeline Schedule.   
1: function GENERATEFUSEDPIPELINESCHEDULE(S<sub>0</sub>)   
2: $s _ { c u r r e n t } \gets S _ { 0 }$   
3: e<sub>current</sub> ← ComputeEnergy(s)   
4: $T \gets e _ { c u r r e n t }$   
5: $s ^ { * }  s _ { c u r r e n t }$   
6: $e ^ { * } \gets e _ { c u r r e n t }$   
7: while $T > \varepsilon$ do   
8: $s _ { n e i g h b o r }  C o m p u t e N e i g h b o r ( s _ { c u r r e n t } )$   
9: $e _ { n e i g h b o r }  C o m p u t e E n e r g y ( s _ { n e i g h b o r } )$   
10: $\mathbf { i f } \ e _ { n e i g h b o r } < e ^ { * }$ then   
11: $s ^ { * }  s _ { r }$ eighbor   
12: $e ^ { * }  e _ { n e i g h b o r }$   
13: $\mathbf { i f } P ( e _ { c u r r e n t } , e _ { n e i g h b o r } , T ) > R a n d ( 0 , 1 )$ then   
14: $s _ { c u r r e n t } \gets s _ { n e i g h b o r }$   
15: $e _ { c u r r e n t }  e _ { n e i g h b o r }$   
16: $T \gets T \times \mathbf { \mathsf { \mathbf { \mathbf { \mathbf { \alpha } } } } } $   
17: return $s ^ { * }$

1. Data dependency: the forward and backward of the same micro-batch across different stages must be executed following the original data dependency.

2. Deadlock avoidance: there exists no cycles in the overall dependency graph to avoid deadlocks.

3. Memory constraint: the peak activation memory usage of each stage must be less than C to avoid out-of-memory.

The main optimization target is to find a valid schedule S that has the minimum latency. Additionally, among schedules with the same latency, we prefer the ones with lower peak activation memory to optimize resource usage.

Algorithm overview: The problem has many constraints and variables. A naive solution is to extend the bi-directional pipeline [19] greedily which always schedules feasible microbatches. If the micro-batches of two models are both ready, it favors the larger model, with the expectation that the smaller one can flexibly fill in the bubbles later. However, the greedy method lacks a global perspective. For example, certain microbatches could be deliberately delayed to fill the bubbles later. Moreover, it provides no optimization for memory usage. Thus, the greedy approach does not yield optimal performance, as we will demonstrate in §7.3.

Algorithm 2 Generate A Random Neighbor Schedule.   
1: function COMPUTENEIGHBOR(S)   
2: while True do   
3: $i  R a n d I n t ( 1 , N )$   
4: $j \gets R a n d I n t ( 1 , 2 ( M _ { 1 } + M _ { 2 } ) - 1 )$   
5: $S ^ { \prime } = S w a p ( S _ { i j } , S _ { i ( j + 1 ) } )$   
6: $\mathbf { i f } C h e c k V a l i d ( S ^ { \prime } ) $ then   
7: return $S ^ { \prime }$

Instead, we use simulated annealing [31] to search for a better solution. The motivation for using simulated annealing is that we have a huge search space with many variables. Simulated annealing is effective in finding acceptable local optimums in a reasonable amount of time while finding the global optimum is computationally expensive. Furthermore, we will show that our method can achieve the theoretical lower bound most of the time as shown in §7.3.

At a high level, we use the fused pipeline schedule S as the state in simulated annealing. We use the schedule found by the greedy algorithm mentioned above as the initial state and probabilistically jump to a neighbor state in each iteration, aiming to find a schedule with the lowest latency. Our approach has two benefits. First, it is easy to scale out. We can perform searching using different random seeds across hundreds of CPU cores and select the best result among them. Second, it can easily extend to more models, which arises in multimodal [32] and multi-agent [33] training scenarios. Now we describe the algorithm in more detail below.

Simulated Annealing (Algorithm 1): The algorithm uses the solution found by the greedy algorithm as the initial state $S _ { 0 } ,$ and its execution time as the initial temperature (line 2-3). $s ^ { * }$ is used to store the schedule with the lowest latency and $e ^ { * }$ is the energy (latency) of $s ^ { * }$ . The algorithm searches until temperature T is less than an epsilon value (lines 7-16). T is decreased by a factor of α in every iteration. At each iteration, it uses ComputeNeighbor subroutine to find a neighbor state of the current one and uses ComputeEnergy to compute the energy of the neighbor state. If the neighbor state has lower energy than $s ^ { * } ,$ , it updates $s ^ { * }$ (lines 10-12). The algorithm uses a probabilistic function P to decide whether to transition from the current state to the neighbor state. The probabilistic function P is defined as follows: if the neighbor state has a lower energy than the current state, the probability is 1; otherwise, the probability is $e ^ { ( e _ { c u r r e n t } - e _ { n e i g h b o r } ) / T }$

ComputeNeighbor (Algorithm 2): This routine finds a neighbor state of the current state. It randomly swaps two adjacent subtasks from a random stage. If the neighbor state is invalid, it will undo the change and repeat the random swapping until finding a valid schedule. We select adjacent subtasks rather than any two subtasks in one stage primarily to control the degree of disturbance, which is found to be more effective in practice.

Algorithm 3 Compute Energy   
1: function COMPUTEENERGY(S)   
2: return $m a x _ { 1 \leq i \leq N } { \mathrm { C o m p u t e F i n i s h T i m e } } ( S _ { i , M } )$   
3: function $\mathrm { C O M P U T E F I N I S H T I M E } ( S _ { i j } )$   
4: if $S _ { i j } \in M e m o$ then return Memo.get $( S _ { i j } )$   
5: $S ^ { i n t r a } \gets G e t I n t r a D e p e n d e n c y ( S _ { i j } )$   
6: $S ^ { i n t e r } \gets G e t I n t e r D e p e n d e n c y ( S _ { i j } )$   
7: $I n t r a T i m e  C o m p u t e F i n i s h T i m e ( S ^ { i n t r a } )$   
8: $I n t e r T i m e  C o m p u t e F i n i s h T i m e ( S ^ { i n t e r } )$   
9: $F i n i s h T i m e = m a x ( I n t r a T i m e , I n t e r T i m e ) + l _ { i j }$   
10: Memo $. p u t ( S _ { i j }$ , FinishTime)   
11: return FinishTime

ComputeEnergy (Algorithm 3): This function computes the execution time for a given valid schedule S. We use a memoized recursion to calculate the finish time of the last subtask in each stage and pick the maximum as the execution time. For subtask $S _ { i j }$ , its start time is decided by two dependencies: inter-stage data dependency and intra-stage data dependency. The inter-stage dependency is the completion of subtask in the upstream pipeline stage corresponding to the same microbatch. The intra-stage dependency is the completion of the preceding subtask in the same pipeline stage. Consequently, the end time of $S _ { i j }$ is determined by the maximum of these two dependencies plus its own computation time, $l _ { i j } .$ The detailed algorithm is shown in Algorithm 3. It has time complexity of $O ( N \times ( M _ { 1 } + M _ { 2 } ) )$ .

Optimizing memory usage. When we obtain a latencyoptimized solution $S ^ { * }$ , we use it as the initial state to run another round of simulated annealing similar to Algorithm 1. However, this time we replace the ComputeEnergy function with one that calculates the peak activation memory for the given schedule. Additionally, we only allow state transitions when the neighbor’s latency does not degrade. In this way, we can achieve a solution that not only has promising latency but also optimizes the activation memory usage.

## 6 Implementation

We implement RLHFuse based on Megatron-LM [15] with 7K lines of code in Python, C++, and CUDA. Megatron-LM applies 3D-parallelism for single-model training. We extend it to support multiple device meshes to launch different tasks asynchronously with tailored parallelism and deployment strategy.

Parallel strategy configuration. Optimizing the parallel strategy for LLM training task is a well-studied problem [6, 15, 26, 34]. Due to the deterministic nature of LLM computation [35], the execution time and memory cost can be accurately modeled through minimal profiling [25, 27, 28]. An optimal solution can then be found through optimizations [6, 18, 26, 34]. The generation and inference task involves only the forward pass, which can be modeled as a simplified problem of LLM training [27,28]. ReaLHF [6] is a state-of-the-art solution that optimizes the parallel strategy for RLHF tasks and we adopt a similar model-then-optimize approach. We build a simulator to accurately estimate the runtime statistics of the RLHF task under a specific parallel strategy and workload pattern. Then we follow the guidelines in the Megatron-LM [15] paper to prune the design space and brute-force search the optimal strategy for each RLHF task.

Inter-stage fusion. We extend the simulator mentioned above from the task level to the workflow level. Given the parallel strategies, workload pattern, and migration threshold $R _ { t }$ , it considers the task dependencies and data transmission overhead and simulates the overall execution time of the generation and inference stages. Then we can choose the best migration threshold $R _ { t }$ to minimize the fused execution time.

Intra-stage fusion. We use MPI [36] to parallelize the simulated annealing algorithm used for fused pipeline schedule generation (§5.2). Under different random seeds, the computations are completely independent, so that we can easily scale the computation to hundreds of CPU cores, making it highly likely to find the optimal solution (§7.3). After finding the best solution, it will generate the sequences of NCCL [37] operations on each device following the fused pipeline schedule. The underlying execution engine will follow the instruction flow to execute the exact schedule during runtime. The code of the intra-stage fusion algorithm is publicly available<sup>1</sup>.

System optimizations. We adopt a series of system optimiza tions tailored for RLHF training. Since the RLHF training workflow is well-known, many of the following optimizations are also implemented or partially supported in a similar way in other RLHF frameworks like ReaLHF [6], HybridFlow [5], OpenRLHF [38], DeepSpeed-Chat [39], and PUZZLE [7].

For the generation stage, we implement an in-house inference engine which integrates most of the modern techniques optimized for LLM autoregressive generation like continuous batching [9], prefix sharing [10], and chunked-prefill [40]. For the inference stage, we optimize the computation for Generalized Advantage Estimation [41], which unrolls its original recursive formula along the output length dimension and transforms the recursive computation into a single matrix multiplication, greatly reducing the kernel launch overhead. For the training stage, we evenly distribute each mini-batch across the DP groups [6] based on the sequence length of the samples to ensure that the workloads are roughly balanced across the DP groups, effectively tackling the straggler issue. To reduce the task switching overhead [5–7], we minimize the cross-node communication [42] for the Actor and Critic models whose latest weights after the training stage need to be redistributed to the appropriate devices according to the new parallel strategies. For the Ref and RW models whose weights remain unchanged, we keep them in CPU memory and swap them into GPU memory as needed [5, 6], overlapping with the computation of previous tasks.

To separate the differences in low-level system implementations from the core techniques (inter-stage fusion in §4 and intra-stage fusion in §5), our evaluation in $^ { \ S 7 }$ uses RLHFuse-Base that includes these optimizations but without inter- and intra-stage fusion as an additional baseline.

## 7 Evaluation

In this section, we evaluate RLHFuse under different sizes of LLMs ranging from 13B to 65B on real-world datasets.

Cluster testbed. We deploy RLHFuse on a production cluster for RLHF training with 32 nodes and 256 GPUs. Each node has 2TB of memory and 8 NVIDIA Hopper GPUs connected with NVLINK. Nodes are connected by 8 ∗ 200 Gbps RDMA network based on RoCEv2 with rail-optimized topology. The simulated annealing algorithm in $\ S 5$ is conducted on four CPU nodes, each with 2 AMD 9654 CPUs and there are 768 physical cores in total.

Models and datasets. Following previous work [7], we choose the LLaMA models [43] ranging from 13B to 65B, which is a popular LLM family used in academia and industry. The detailed specifications are listed in Table 2. We use the HH-RLHF [44] dataset, which is open-sourced by Anthropic to train a helpful and harmless assistant with RLHF.

Settings. Since the Actor and Ref models are of the same size, as are the Critic and RW models, we choose four different model size settings for Actor/Critic pair : 13B/33B, 33B/13B, 33B/65B, and 65B/33B. We also vary the maximum output length to see the performance under different generation settings. In each training iteration, we use a global batch size of 512, a mini-batch size of 64, and take one gradient step per mini-batch following the LLaMA technical report [45].

Metrics. For the end-to-end experiment, we measure the sample throughput following previous work [7]. Sample through put is defined as the average number of samples processed per second. Under each setting, we record the sample throughput over 20 consecutive training iterations after warm-up.

## 7.1 End-to-End Results

We compare the end-to-end performance of RLHFuse against the following RLHF training frameworks.

• DeepSpeed-Chat [39] (DSChat) colocates all the models on the same set of devices and only supports ZeRO-3 data parallelism [46] during training. It utilizes a HybridEngine to switch from ZeRO-3 DP to TP in the generation stage. Since each GPU requires at least one sample during training and it only supports ZeRO-3 DP, we increase its mini-batch size to 256 while maintaining the original global batch size in order to run it successfully on our testbed. Note that with a larger mini-batch size, this adjustment is more favorable for its throughput performance.

![](images/9cd170664b65947aa96dec1bf98765161b1f3eaf25145df72124b8634c50eb03.jpg)

![](images/870128b65c6588859a1aedcddc4e12287483de7d53a02c50702ea1bc8f5291c4.jpg)

![](images/33141313b63bab18942665aeed83138f8900d9d4d4ec2c61428a16ea31bcbeed.jpg)

Figure 7: End-to-end throughput of RLHF training systems under different generation and model size settings.
<table><tr><td>Models</td><td># of Layers</td><td># of Heads</td><td>Hidden Size</td><td>Intermediate Size</td></tr><tr><td>LLaMA-13B</td><td>40</td><td>40</td><td>5120</td><td>20480</td></tr><tr><td>LLaMA-33B</td><td>60</td><td>52</td><td>6656</td><td>26624</td></tr><tr><td>LLaMA-65B</td><td>80</td><td>64</td><td>8192</td><td>32768</td></tr></table>

Table 2: LLM specifications.

• ReaLHF [6] proposes parameter reallocation to flexibly redistribute parameters between tasks, enabling tailored 3D-parallel strategy for each task. However, as discussed in §2.2, it suffers from the issues of data skewness and pipeline bubbles without employing the subtask-level optimizations.

• RLHFuse-Base is RLHFuse without inter- and intra-stage fusion but with all the system optimizations enabled as described in §6. We include this baseline to demonstrate the performance improvements brought by our fusion techniques in §4 and §5, eliminating any unfair comparisons caused by the differences in underlying framework implementations and other optimization techniques in LLM generation and training which are orthogonal to the proposed stage fusion techniques.

Figure 7 shows the end-to-end performance of the RLHF training systems under three generation settings. We set the maximum generation length to 512, 1024, and 2048, respectively. Under a specific generation setting, the configuration X/Y denotes parameter counts in actor and critic models, mirrored in the reference and reward models, respectively. Compared to DSChat, RLHFuse achieves 2.5×–3.7× higher throughput. This is because DeepSpeed-Chat colocates all the models on the same set of GPUs, making it impossible to adopt the most suitable parallel strategy for each task, which introduces additional computation and communication overhead. ReaLHF implements a flexible execution plan generator, which selects the most efficient 3D-parallel strategy for each task, such as balancing between DP and PP sizes to reduce the number of pipeline stages while avoiding OOM, thereby partially mitigating pipeline bubbles. However, RLH-Fuse goes further by eliminating the vast majority of bubbles and addressing the long-tail issue in the generation stage with intra- and inter-stage fusion. Additionally, RLHFuse integrates production-grade optimizations in the underlying framework tailored for large-scale training scenarios (§6). As a result, RLHFuse achieves 1.4×–2.4× higher throughput compared to ReaLHF. Compared to RLHFuse-Base, our system achieves a relative improvement of 1.2×–1.4× on the throughput. This improvement is entirely from stage fusion, which significantly alleviates the issues of data skewness in the generation stage and pipeline bubbles in the training stage. In the following, we conduct a detailed breakdown analysis to show the performance improvement.

## 7.2 Performance Analysis

To further understand the performance improvement of RLH-Fuse, we show its RLHF iteration breakdown and compare it with RLHFuse-Base. As shown in Figure 8, each row represents a generation setting, and each column represents a model setting X/Y. We divide one RLHF iteration into three main parts: the generation plus inference stage (Gen.+Inf.), the training stage (Train), and all other overheads (Others), such as the data transmission and weights redistribution time.

For Gen.+Inf., since RLHFuse-Base does not perform inter-stage fusion and executes the two stages in serial, we use light and dark colors to represent the time spent on the generation and inference stages respectively to better show the speedup of inter-stage fusion. It can be seen that as the maximum generation length increases, the processing time of longtailed samples is long enough for RLHFuse to fully overlap the inference stage execution, achieving 1.2×–1.6× speedup. For the training stage, similarly, we use light and dark colors to represent the Actor and Critic training time in RLHFuse-Base. Through intra-stage fusion, RLHFuse greatly mitigates pipeline bubbles and reduces the execution time of the training stage by 1.2×–1.3×. As for the other overhead, thanks to our optimizations in task switching (§6), it only accounts for less than 3% of the total iteration time, and the migration overhead of inter-stage fusion is also negligible.

![](images/12eac7cec453ffa2ae734798837dcc8e79462c65f4bb1630e047ad4262fa5635.jpg)

![](images/a5473ccc7d3cff0c6a1dd62802eef9cc4822795112f4c407e5c612f6d0628e54.jpg)

![](images/9149d193a391cacafabf093181df25878b8f43664d1b6a40579f33fc128d25bb.jpg)

![](images/5a586a070441a801b93f5a6683f66dba7357a04390cc92370b195a6a67ba56f3.jpg)  
Figure 8: The RLHF iteration breakdown under different generation and model size settings.

![](images/a517430c3e073a759ca6e2231c20c7eadbe8066b0030bd20fa63afc46bebeca7.jpg)

![](images/0be231762b2893d634d60645d6539ce90dff2c7ac0416b4d280839a618595195.jpg)  
Figure 9: The fused generation and inference stage execution time of RLHFuse under different migration ratios and model settings. The maximum generation length is set to 1024.

## 7.3 Effectiveness of Stage Fusion

In this section, we show the effectiveness of RLHFuse’s key techniques in $\ S 4$ and §5.

Inter-stage fusion. One key parameter in inter-stage fusion is the migration threshold $R _ { t } .$ . As $R _ { t }$ increases from zero, it shifts from fully serial execution to more aggressive fused execution. However, if $R _ { t }$ is set too large, the long-tail generation instances may be overloaded, extending the original generation time. We measure the execution time of the fused generation and inference stage under different migration ratios $( R _ { t } / B S )$ as shown in Figure 9. We can see the optimal latency is achieved when the remaining samples account for about 20% of the batch size. Note that $R _ { t }$ is related to the output length distribution of the model and this experiment is conducted during the early stage of training. As training progresses, $R _ { t }$ requires periodic adjustments to adapt to the distribution change. In practice, such changes are usually not too drastic, so the adjustment frequency remains low.

Intra-stage fusion. We compare RLHFuse’s simulated annealing algorithm against the greedy approach mentioned in §5.2 and show the latency speedup and peak activation memory usage relative to the serial execution of the two models with 1F1B schedule in Table 3. For the latency, a naive solution (denoted as 1F1B+) that does not employ a fused pipeline involves using a smaller PP size without out-ofmemory errors. However, this approach increases the DP size and results in fewer micro-batches allocated to each pipeline, thereby partially negating the benefits brought by shallower pipelines. Consequently, this solution is less effective compared to the fused pipeline schedule. We also include a lower bound (denoted as LB) estimation calculated as follows: we first compute the earliest possible completion time for each stage, which consists of three parts: the earliest possible arrival time of the first task, the total time required to process all the tasks, and the remaining time needed for the subsequent pipeline stages of the final task; we then take the maximum of these times across all stages as the lower bound of the fused pipeline schedule. Note that there may not necessarily exist a schedule that reaches this lower bound, but we can use it as a metric to assess how close our algorithm is to the optimal solution. Under all the settings, our approach outperforms the baseline methods and achieves the theoretical lower bound except for the last case.

<table><tr><td rowspan=1 colspan=4>Settings</td><td rowspan=1 colspan=4>Latency Speeduprelative to 1F1B</td><td rowspan=1 colspan=2>Peak Memoryrelative to 1F1B</td></tr><tr><td rowspan=1 colspan=1>Models</td><td rowspan=1 colspan=1>PP0|</td><td rowspan=1 colspan=1>PP1</td><td rowspan=1 colspan=1>GBS</td><td rowspan=1 colspan=1>1F1B+</td><td rowspan=1 colspan=1>Greedy</td><td rowspan=1 colspan=1>Ours</td><td rowspan=1 colspan=1>LB</td><td rowspan=1 colspan=1>Greedy</td><td rowspan=1 colspan=1>Ours</td></tr><tr><td rowspan=4 colspan=1>33B/13B</td><td rowspan=4 colspan=1>8</td><td rowspan=3 colspan=1>4</td><td rowspan=3 colspan=1>81632</td><td rowspan=3 colspan=1>1.101.061.03</td><td rowspan=3 colspan=1>1.291.121.10</td><td rowspan=3 colspan=1>1.381.301.15</td><td rowspan=1 colspan=1>1.38</td><td rowspan=3 colspan=1>1.512.142.75</td><td rowspan=3 colspan=1>1.01.01.26</td></tr><tr><td rowspan=1 colspan=1>1.30</td></tr><tr><td rowspan=1 colspan=1>1.15</td></tr><tr><td rowspan=1 colspan=1>8</td><td rowspan=1 colspan=1>81632</td><td rowspan=1 colspan=1>1.071.051.03</td><td rowspan=1 colspan=1>1.41.151.08</td><td rowspan=1 colspan=1>1.41.321.17</td><td rowspan=1 colspan=1>1.41.321.17</td><td rowspan=1 colspan=1>1.512.002.75</td><td rowspan=1 colspan=1>1.01.191.31</td></tr><tr><td rowspan=5 colspan=1>65B/33B</td><td rowspan=5 colspan=1>16</td><td rowspan=2 colspan=1>8</td><td rowspan=2 colspan=1>163264</td><td rowspan=2 colspan=1>1.051.031.02</td><td rowspan=2 colspan=1>1.281.141.12</td><td rowspan=2 colspan=1>1.481.271.15</td><td rowspan=1 colspan=1>1.48</td><td rowspan=2 colspan=1>1.612.232.88</td><td rowspan=2 colspan=1>1.01.01.26</td></tr><tr><td rowspan=1 colspan=1>1.271.15</td></tr><tr><td rowspan=3 colspan=1>16</td><td rowspan=2 colspan=1>1632</td><td rowspan=2 colspan=1>1.031.02</td><td rowspan=2 colspan=1>1.271.16</td><td rowspan=2 colspan=1>1.51.33</td><td rowspan=1 colspan=1>1.5</td><td rowspan=2 colspan=1>1.57</td><td rowspan=2 colspan=1>1.01.22</td></tr><tr><td rowspan=1 colspan=1>1.33</td><td rowspan=1 colspan=1>2.00</td></tr><tr><td rowspan=1 colspan=1>64</td><td rowspan=1 colspan=1>1.01</td><td rowspan=1 colspan=1>1.09</td><td rowspan=1 colspan=1>1.16</td><td rowspan=1 colspan=1>1.17</td><td rowspan=1 colspan=1>2.88</td><td rowspan=1 colspan=1>1.47</td></tr></table>

Table 3: The latency speedup and peak activation memory cost of pipeline schedules found by different algorithms under different models, pipeline stages, and global batch size settings.

As for the memory cost, the serial 1F1B execution serves as the lower bound for the fused schedule. Our method also greatly outperforms the greedy approach and often reaches the lower bound. Even when it does not achieve the lower bound, the extra overhead remains within an acceptable range.

![](images/4558d8bb4ace87b73a815e2e9e4c14a10fa9fbabdac33c0f953884a2bbd23573.jpg)  
Figure 10: The fused pipeline schedule of 65B Actor and 33B Critic model generated by RLHFuse. The two models have 16 and 8 PP stages respectively and #micro-batches is set equal to PP. Top: the GPU execution timeline. Bottom: the peak activation memory usage timeline. The red dotted horizontal line denotes the memory cost of serial 1F1B execution, which is the lower bound.

## 7.4 Deep Dive

In this section, we deep dive into RLHFuse by showing a fused pipeline schedule produced by RLHFuse for the 65B/33B model setting. The upper of Figure 10 shows the GPU execution timeline, with forward and backward tasks in light and dark colors, respectively. With intra-stage fusion, RLHFuse strategically fuses one 65B model of 16 PP stages (blue grids) with two 33B models that each have 8 PP stages (pink grids) to fill the pipeline bubbles of each other in reversed pipeline directions. Ultimately, the execution time of this fused pipeline schedule is the same as individually executing the 65B model using the 1F1B schedule, which means we completely overlap the training of the 33B model, achieving the theoretical lower bound. Meanwhile, as shown at the bottom of Figure 10, the peak activation memory usage also achieves the lower bound of executing the two models in serial with 1F1B schedule.

## 8 Related Work

RLHF training systems. As RLHF gradually becomes the primary approach for LLM alignment, many frameworks are specifically designed for RLHF training. OpenRLHF [38] uses Ray [47] to distribute models onto separate GPUs and adopts vLLM [8] to accelerate the generation stage. HybridFlow [5] proposes a hierarchical hybrid programming model for the RLHF dataflow and optimizes the GPU allocation and placement of each RLHF model. ReaLHF [6] proposes to design custom parallel strategies for different RLHF tasks to avoid GPU under-utilization. PUZZLE [7] utilizes a lightweight context-switching algorithm to reduce the task switching overhead. These solutions do not consider subtask-level optimization opportunities, thus suffering from data skewness and pipeline bubble issues.

LLM generation optimizations. Many systems focus on optimizing the LLM generation performance [9, 10, 12, 30, 48], and most of them have been adopted by RLHFuse to accelerate the generation stage. Besides, AlpaServe [27] multiplexes the LLM execution with colocated parallelism to improve the throughput under the bursty workload. FastServe [29] proposes preemptive scheduling on iteration-level to mitigate the head-of-line blocking caused by long-tailed samples. Splitwise [49] and DistServe [28] split the prefill and decoding phases to avoid interference between them. These works are orthogonal to RLHFuse and can be integrated into RLHFuse.

LLM training optimizations. LLM training has been studied by many works from various aspects. In particular, [17, 20, 50, 51] use pipeline parallelism to improve the training throughput and reduce memory footprint. Alpa [26] automatically generates the optimal parallel strategy to improve training performance. MegaScale [16] provides a detailed experience in building a production LLM training system at a large scale. DistTrain [52] focuses on addressing the model and data heterogeneity in multimodal LLM training. These works are agnostic to RLHF thus do not utilizes the characteristics to optimize the RLHF training stage.

## 9 Conclusion

We present RLHFuse, an efficient RLHF training system. RLHFuse views the RLHF workflow from a finer-grained subtask-level perspective and opens up opportunities for efficient inter- and intra-stage fused execution, mitigating data skewness and pipeline bubbles in existing systems. The evaluation shows that RLHFuse can significantly increase GPU utilization, boosting training throughput by up to 3.7× compared to existing systems.

Acknowledgments. We thank our shepherd, Peter Pietzuch, and the anonymous reviewers for their valuable feedback. We thank Shihong Deng, Shilei Jiang, and Heng Wang for providing algorithmic and data support in this work. We thank Wei Fu and Yi Wu for their assistance in running the baseline and for their valuable feedback on the paper.

## References

[1] S. Gehman, S. Gururangan, M. Sap, Y. Choi, and N. A. Smith, “Realtoxicityprompts: Evaluating neural toxic degeneration in language models,” 2020.

[2] E. M. Bender, T. Gebru, A. McMillan-Major, and S. Shmitchell, “On the dangers of stochastic parrots: Can language models be too big?,” in Proceedings of the 2021 ACM Conference on Fairness, Accountability, and Transparency, (New York, NY, USA), pp. 610–623, 2021.

[3] S. Lin, J. Hilton, and O. Evans, “Truthfulqa: Measuring how models mimic human falsehoods,” 2022.

[4] L. Ouyang, J. Wu, X. Jiang, D. Almeida, C. L. Wainwright, P. Mishkin, C. Zhang, S. Agarwal, K. Slama, A. Ray, J. Schulman, J. Hilton, F. Kelton, L. Miller, M. Simens, A. Askell, P. Welinder, P. Christiano, J. Leike, and R. Lowe, “Training language models to follow instructions with human feedback,” 2022.

[5] G. Sheng, C. Zhang, Z. Ye, X. Wu, W. Zhang, R. Zhang, Y. Peng, H. Lin, and C. Wu, “Hybridflow: A flexible and efficient rlhf framework,” arXiv preprint arXiv:2409.19256, 2024.

[6] Z. Mei, W. Fu, K. Li, G. Wang, H. Zhang, and Y. Wu, “Realhf: Optimized rlhf training for large language models through parameter reallocation,” arXiv preprint arXiv:2406.14088, 2024.

[7] K. Lei, Y. Jin, M. Zhai, K. Huang, H. Ye, and J. Zhai, “{PUZZLE}: Efficiently aligning large language models through {Light-Weight} context switch,” in 2024 USENIX Annual Technical Conference (USENIX ATC 24), pp. 127–140, 2024.

[8] W. Kwon, Z. Li, S. Zhuang, Y. Sheng, L. Zheng, C. H. Yu, J. Gonzalez, H. Zhang, and I. Stoica, “Efficient memory management for large language model serving with pagedattention,” in Proceedings of the 29th Symposium on Operating Systems Principles, pp. 611–626, 2023.

[9] G.-I. Yu, J. S. Jeong, G.-W. Kim, S. Kim, and B.- G. Chun, “Orca: A distributed serving system for {Transformer-Based} generative models,” in USENIX OSDI, 2022.

[10] L. Zheng, L. Yin, Z. Xie, C. Sun, J. Huang, C. H. Yu, S. Cao, C. Kozyrakis, I. Stoica, J. E. Gonzalez, C. Barrett, and Y. Sheng, “Sglang: Efficient execution of structured language model programs,” 2024.

[11] T. Dao, D. Y. Fu, S. Ermon, A. Rudra, and C. Ré, “Flashattention: Fast and memory-efficient exact attention with io-awareness,” 2022.

[12] K. Hong, G. Dai, J. Xu, Q. Mao, X. Li, J. Liu, K. Chen, H. Dong, and Y. Wang, “Flashdecoding++: Faster large language model inference on gpus,” arXiv preprint arXiv:2311.01282, 2023.

[13] “Gpt-4o long output.” https://openai.com/ gpt-4o-long-output/, 2024.

[14] “Introducing openai o1.” https://openai.com/o1/, 2024.

[15] M. Shoeybi, M. Patwary, R. Puri, P. LeGresley, J. Casper, and B. Catanzaro, “Megatron-lm: Training multi-billion parameter language models using model parallelism,” 2020.

[16] Z. Jiang, H. Lin, Y. Zhong, Q. Huang, Y. Chen, Z. Zhang, Y. Peng, X. Li, C. Xie, S. Nong, et al., “{MegaScale}: Scaling large language model training to more than 10,000 {GPUs},” in 21st USENIX Symposium on Networked Systems Design and Implementation (NSDI 24), pp. 745–760, 2024.

[17] Y. Huang, Y. Cheng, A. Bapna, O. Firat, D. Chen, M. Chen, H. Lee, J. Ngiam, Q. V. Le, Y. Wu, et al., “GPipe: Efficient Training of Giant Neural Networks using Pipeline Parallelism ,” in NeurIPS, 2019.

[18] D. Narayanan, A. Harlap, A. Phanishayee, V. Seshadri, N. R. Devanur, G. R. Ganger, P. B. Gibbons, and M. Zaharia, “Pipedream: Generalized pipeline parallelism for dnn training,” in ACM SOSP, 2019.

[19] S. Li and T. Hoefler, “Chimera: efficiently training largescale neural networks with bidirectional pipelines,” in Proceedings of the International Conference for High Performance Computing, Networking, Storage and Anal ysis, pp. 1–14, 2021.

[20] P. Qi, X. Wan, G. Huang, and M. Lin, “Zero bubble pipeline parallelism,” arXiv preprint arXiv:2401.10241, 2023.

[21] J. Schulman, F. Wolski, P. Dhariwal, A. Radford, and O. Klimov, “Proximal policy optimization algorithms,” 2017.

[22] J. Kaplan, S. McCandlish, T. Henighan, T. B. Brown, B. Chess, R. Child, S. Gray, A. Radford, J. Wu, and D. Amodei, “Scaling laws for neural language models,” 2020.

[23] L. Zheng, W.-L. Chiang, Y. Sheng, T. Li, S. Zhuang, Z. Wu, Y. Zhuang, Z. Li, Z. Lin, E. P. Xing, J. E. Gonzalez, I. Stoica, and H. Zhang, “Lmsys-chat-1m: A largescale real-world llm conversation dataset,” 2024.

[24] DeepSeek-AI, D. Guo, D. Yang, H. Zhang, J. Song, R. Zhang, R. Xu, Q. Zhu, S. Ma, P. Wang, X. Bi, X. Zhang, X. Yu, Y. Wu, Z. F. Wu, Z. Gou, Z. Shao, Z. Li, Z. Gao, A. Liu, B. Xue, B. Wang, B. Wu, B. Feng, C. Lu, C. Zhao, C. Deng, C. Zhang, C. Ruan, D. Dai, D. Chen, D. Ji, E. Li, F. Lin, F. Dai, F. Luo, G. Hao, G. Chen, G. Li, H. Zhang, H. Bao, H. Xu, H. Wang, H. Ding, H. Xin, H. Gao, H. Qu, H. Li, J. Guo, J. Li, J. Wang, J. Chen, J. Yuan, J. Qiu, J. Li, J. L. Cai, J. Ni, J. Liang, J. Chen, K. Dong, K. Hu, K. Gao, K. Guan, K. Huang, K. Yu, L. Wang, L. Zhang, L. Zhao, L. Wang, L. Zhang, L. Xu, L. Xia, M. Zhang, M. Zhang, M. Tang, M. Li, M. Wang, M. Li, N. Tian, P. Huang, P. Zhang, Q. Wang, Q. Chen, Q. Du, R. Ge, R. Zhang, R. Pan, R. Wang, R. J. Chen, R. L. Jin, R. Chen, S. Lu, S. Zhou, S. Chen, S. Ye, S. Wang, S. Yu, S. Zhou, S. Pan, S. S. Li, S. Zhou, S. Wu, S. Ye, T. Yun, T. Pei, T. Sun, T. Wang, W. Zeng, W. Zhao, W. Liu, W. Liang, W. Gao, W. Yu, W. Zhang, W. L. Xiao, W. An, X. Liu, X. Wang, X. Chen, X. Nie, X. Cheng, X. Liu, X. Xie, X. Liu, X. Yang, X. Li, X. Su, X. Lin, X. Q. Li, X. Jin, X. Shen, X. Chen, X. Sun, X. Wang, X. Song, X. Zhou, X. Wang, X. Shan, Y. K. Li, Y. Q. Wang, Y. X. Wei, Y. Zhang, Y. Xu, Y. Li, Y. Zhao, Y. Sun, Y. Wang, Y. Yu, Y. Zhang, Y. Shi, Y. Xiong, Y. He, Y. Piao, Y. Wang, Y. Tan, Y. Ma, Y. Liu, Y. Guo, Y. Ou, Y. Wang, Y. Gong, Y. Zou, Y. He, Y. Xiong, Y. Luo, Y. You, Y. Liu, Y. Zhou, Y. X. Zhu, Y. Xu, Y. Huang, Y. Li, Y. Zheng, Y. Zhu, Y. Ma, Y. Tang, Y. Zha, Y. Yan, Z. Z. Ren, Z. Ren, Z. Sha, Z. Fu, Z. Xu, Z. Xie, Z. Zhang, Z. Hao, Z. Ma, Z. Yan, Z. Wu, Z. Gu, Z. Zhu, Z. Liu, Z. Li, Z. Xie, Z. Song, Z. Pan, Z. Huang, Z. Xu, Z. Zhang, and Z. Zhang, “Deepseek-r1: Incentivizing reasoning capability in llms via reinforcement learning,” 2025.

[25] J. Bang, Y. Choi, M. Kim, Y. Kim, and M. Rhu, “vtrain: A simulation framework for evaluating cost-effective and compute-optimal large language model training,” 2024.

[26] L. Zheng, Z. Li, H. Zhang, Y. Zhuang, Z. Chen, Y. Huang, Y. Wang, Y. Xu, D. Zhuo, E. P. Xing, J. E. Gonzalez, and I. Stoica, “Alpa: Automating inter- and Intra-Operator parallelism for distributed deep learning,” in USENIX OSDI, 2022.

[27] Z. Li, L. Zheng, Y. Zhong, V. Liu, Y. Sheng, X. Jin, Y. Huang, Z. Chen, H. Zhang, J. E. Gonzalez, et al., “Al paserve: Statistical multiplexing with model parallelism for deep learning serving,” arXiv, 2023.

[28] Y. Zhong, S. Liu, J. Chen, J. Hu, Y. Zhu, X. Liu, X. Jin, and H. Zhang, “Distserve: Disaggregating prefill and decoding for goodput-optimized large language model serving,” arXiv preprint arXiv:2401.09670, 2024.

[29] B. Wu, Y. Zhong, Z. Zhang, G. Huang, X. Liu, and X. Jin, “Fast distributed inference serving for large language models,” arXiv preprint arXiv:2305.05920, 2023.

[30] W. Kwon, Z. Li, S. Zhuang, Y. Sheng, L. Zheng, C. H. Yu, J. Gonzalez, H. Zhang, and I. Stoica, “Efficient memory management for large language model serving with pagedattention,” in Proceedings ofthe 29th Symposium on Operating Systems Principles, pp. 611–626, 2023.

[31] S. Kirkpatrick, C. D. Gelatt Jr, and M. P. Vecchi, “Optimization by simulated annealing,” science, pp. 671–680, 1983.

[32] Z. Zhang, Y. Zhong, R. Ming, H. Hu, J. Sun, Z. Ge, Y. Zhu, and X. Jin, “Disttrain: Addressing model and data heterogeneity with disaggregated training for multimodal large language models,” 2024.

[33] C. Sun, S. Huang, and D. Pompili, “Llm-based multiagent reinforcement learning: Current and future directions,” arXiv preprint arXiv:2405.11106, 2024.

[34] X. Miao, Y. Wang, Y. Jiang, C. Shi, X. Nie, H. Zhang, and B. Cui, “Galvatron: Efficient transformer training over multiple gpus using automatic parallelism,” Proceedings ofthe VLDB Endowment, pp. 470–479, 2022.

[35] A. Gujarati, R. Karimi, S. Alzayat, W. Hao, A. Kaufmann, Y. Vigfusson, and J. Mace, “Serving DNNs like clockwork: Performance predictability from the bottom up,” in USENIX OSDI, 2020.

[36] E. Gabriel, G. E. Fagg, G. Bosilca, T. Angskun, J. J. Dongarra, J. M. Squyres, V. Sahay, P. Kambadur, B. Barrett, A. Lumsdaine, et al., “Open mpi: Goals, concept, and design of a next generation mpi implementation,” in Recent Advances in Parallel Virtual Machine and Message Passing Interface, 2004.

[37] “Optimized primitives for collective multi-gpu communication.” https://github.com/NVIDIA/nccl, 2024.

[38] J. Hu, X. Wu, W. Wang, D. Zhang, Y. Cao, et al., “Open rlhf: An easy-to-use, scalable and high-performance rlhf framework,” arXiv preprint arXiv:2405.11143, 2024.

[39] Z. Yao, R. Y. Aminabadi, O. Ruwase, S. Rajbhandari, X. Wu, A. A. Awan, J. Rasley, M. Zhang, C. Li, C. Holmes, Z. Zhou, M. Wyatt, M. Smith, L. Kurilenko, H. Qin, M. Tanaka, S. Che, S. L. Song, and Y. He, “Deepspeed-chat: Easy, fast and affordable rlhf training of chatgpt-like models at all scales,” 2023.

[40] A. Agrawal, N. Kedia, A. Panwar, J. Mohan, N. Kwatra, B. Gulavani, A. Tumanov, and R. Ramjee, “Taming Throughput-Latency tradeoff in LLM inference with

Sarathi-Serve,” in 18th USENIX Symposium on Operating Systems Design and Implementation (OSDI 24), pp. 117–134, 2024.

[41] J. Schulman, P. Moritz, S. Levine, M. Jordan, and P. Abbeel, “High-dimensional continuous control using generalized advantage estimation,” 2018.

[42] Y. Zhuang, H. Zhao, L. Zheng, Z. Li, E. P. Xing, Q. Ho, J. E. Gonzalez, I. Stoica, and H. Zhang, “On optimizing the communication of model parallelism,” 2024.

[43] H. Touvron, T. Lavril, G. Izacard, X. Martinet, M.-A. Lachaux, T. Lacroix, B. Rozière, N. Goyal, E. Hambro, F. Azhar, A. Rodriguez, A. Joulin, E. Grave, and G. Lample, “Llama: Open and efficient foundation language models,” 2023.

[44] Y. Bai, A. Jones, K. Ndousse, A. Askell, A. Chen, N. DasSarma, D. Drain, S. Fort, D. Ganguli, T. Henighan, N. Joseph, S. Kadavath, J. Kernion, T. Conerly, S. El-Showk, N. Elhage, Z. Hatfield-Dodds, D. Hernandez, T. Hume, S. Johnston, S. Kravec, L. Lovitt, N. Nanda, C. Olsson, D. Amodei, T. Brown, J. Clark, S. McCandlish, C. Olah, B. Mann, and J. Kaplan, “Training a helpful and harmless assistant with reinforcement learning from human feedback,” 2022.

[45] H. Touvron, L. Martin, K. Stone, P. Albert, A. Almahairi, Y. Babaei, N. Bashlykov, S. Batra, P. Bhargava, S. Bhosale, D. Bikel, L. Blecher, C. C. Ferrer, M. Chen, G. Cucurull, D. Esiobu, J. Fernandes, J. Fu, W. Fu, B. Fuller, C. Gao, V. Goswami, N. Goyal, A. Hartshorn, S. Hosseini, R. Hou, H. Inan, M. Kardas, V. Kerkez, M. Khabsa, I. Kloumann, A. Korenev, P. S. Koura, M.- A. Lachaux, T. Lavril, J. Lee, D. Liskovich, Y. Lu, Y. Mao, X. Martinet, T. Mihaylov, P. Mishra, I. Molybog, Y. Nie, A. Poulton, J. Reizenstein, R. Rungta, K. Saladi, A. Schelten, R. Silva, E. M. Smith, R. Subramanian, X. E. Tan, B. Tang, R. Taylor, A. Williams, J. X. Kuan, P. Xu, Z. Yan, I. Zarov, Y. Zhang, A. Fan, M. Kambadur, S. Narang, A. Rodriguez, R. Stojnic, S. Edunov, and T. Scialom, “Llama 2: Open foundation and fine-tuned chat models,” 2023.

[46] S. Rajbhandari, J. Rasley, O. Ruwase, and Y. He, “Zero: Memory optimizations toward training trillion parameter models.” ArXiv, May 2020.

[47] P. Moritz, R. Nishihara, S. Wang, A. Tumanov, R. Liaw, E. Liang, M. Elibol, Z. Yang, W. Paul, M. I. Jordan, and I. Stoica, “Ray: A distributed framework for emerging AI applications,” in 13th USENIX Symposium on Operating Systems Design and Implementation (OSDI 18), 2018.

[48] L. Chang, W. Bao, Q. Hou, C. Jiang, N. Zheng, Y. Zhong, X. Zhang, Z. Song, Z. Jiang, H. Lin, et al., “Flux: Fast software-based communication overlap on gpus through kernel fusion,” arXiv preprint arXiv:2406.06858, 2024.

[49] P. Patel, E. Choukse, C. Zhang, A. Shah, Í. Goiri, S. Maleki, and R. Bianchini, “Splitwise: Efficient generative llm inference using phase splitting,” in 2024 ACM/IEEE 51st Annual International Symposium on Computer Architecture (ISCA), pp. 118–132, 2024.

[50] S. Fan, Y. Rong, C. Meng, Z. Cao, S. Wang, Z. Zheng, C. Wu, G. Long, J. Yang, L. Xia, et al., “Dapple: A pipelined data parallel approach for training large models,” in Proceedings ofthe 26th ACM SIGPLAN Symposium on Principles and Practice of Parallel Programming, pp. 431–445, 2021.

[51] D. Narayanan, M. Shoeybi, J. Casper, P. LeGresley, M. Patwary, V. A. Korthikanti, D. Vainbrand, P. Kashinkunti, J. Bernauer, B. Catanzaro, A. Phanishayee, and M. Zaharia, “Efficient large-scale language model training on gpu clusters using megatron-lm,” 2021.

[52] Z. Zhang, Y. Zhong, R. Ming, H. Hu, J. Sun, Z. Ge, Y. Zhu, and X. Jin, “Disttrain: Addressing model and data heterogeneity with disaggregated training for multimodal large language models,” arXiv preprint arXiv:2408.04275, 2024.