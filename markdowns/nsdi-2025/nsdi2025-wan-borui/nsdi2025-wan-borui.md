![](images/45828e6ff0cc088b3b6d9b600f313cc463f7b37135e0687dba7a15db6c2e941a.jpg)

# ByteCheckpoint: A Unified Checkpointing System for Large Foundation Model Development

Borui Wan, The University of Hong Kong; Mingji Han, Yiyao Sheng, Yanghua Peng, Haibin Lin, Mofan Zhang, Zhichao Lai, Menghan Yu, Junda Zhang, Zuquan Song, and Xin Liu, ByteDance Inc.; Chuan Wu, The University of Hong Kong

https://www.usenix.org/conference/nsdi25/presentation/wan-borui

This paper is included in the Proceedings of the 22nd USENIX Symposium on Networked Systems Design and Implementation.

April 28–30, 2025 • Philadelphia, PA, USA

978-1-939133-46-5

Open access to the Proceedings of the 22nd USENIX Symposium on Networked Systems Design and Implementation is sponsored by

King Abdullah University of Science and Technology

# ByteCheckpoint: A Unified Checkpointing System for Large Foundation Model Development

Borui Wan<sup>1,∗</sup> Mingji Han<sup>2,∗</sup> Yiyao Sheng<sup>2</sup> Yanghua Peng<sup>2</sup> Haibin Lin<sup>2</sup> Mofan Zhang<sup>2</sup> Zhichao Lai<sup>2</sup> Menghan Yu<sup>2</sup> Junda Zhang<sup>2</sup> Zuquan Song<sup>2</sup> Xin Liu<sup>2</sup> Chuan Wu<sup>1</sup>

<sup>1</sup>The University of Hong Kong <sup>2</sup>ByteDance

## Abstract

Checkpointing to preserve training states is crucial during the development of Large Foundation Models (LFMs), for training resumption upon various failures or changes in GPU resources and parallelism configurations. In addition, saved checkpoints are dispatched to evaluation tasks or transferred across different training stages (e.g., from pre-training to posttraining). All these scenarios require resharding distributed checkpoints from one parallelism to another. In production environments, different LFMs are trained with various frameworks and storage backends, depending on model sizes and training scales. A high-performance checkpointing system is needed to enable efficient checkpoint management at scale throughout the lifecycle of LFM development.

We introduce ByteCheckpoint, an industrial-grade checkpointing system for large-scale LFM training. ByteCheckpoint features: a parallelism-agnostic checkpoint representation that enables efficient load-time checkpoint resharding; a generic checkpoint saving/loading workflow to accommodate multiple training frameworks and support different storage backends; full-stack optimizations to ensure high I/O efficiency and scalability; a suite of monitoring tools to streamline large-scale performance analysis and bottleneck detection. Compared to existing open-source checkpointing systems [52, 58], ByteCheckpoint significantly reduces runtime checkpoint stalls, achieving an average reduction of 54.20×. For saving and loading times, ByteCheckpoint achieves improvements of up to 9.96× and 8.80×, respectively.

## 1 Introduction

Large Foundation Models (LFMs) in language [5, 13, 33, 43], vision [40,44], audio [59] and other modalities are revolutionizing today’s AI landscape, spawning a variety of downstream applications such as conversational agents [49, 56], coding assistants [51], painting tools [53], and video [55] generators.

Unlike traditional deep learning model training, LFM training is significantly more complex. It has multiple training stages, including pre-training [9, 25] and post-training [38, 46, 67, 70]. Furthermore, evaluation tasks are integrated into these stages to effectively assess model quality. Beyond the complexity, the development of LFMs is notably resourceintensive and time-consuming, largely due to immense model sizes and massive training datasets (e.g., DeepSeek-V3 comprises 671 billion total parameters, and is pre-trained on 14.8 trillion tokens) [13, 33]. The scale of LFM training can even be up to running on 12,288 GPUs [25].

As a fundamental technique for preserving training states, checkpointing captures snapshots of these states and stores them in persistent storage to facilitate training resuming. Additionally, during LFM training, checkpoints are required for concurrent evaluation tasks that continually assess model qual ity. Another use-case of checkpoints is dispatching those snapshots from pre-training to downstream post-training tasks, such as Supervised Fine-Tuning (SFT) or reinforcement learning. The complex development pipeline, enormous scale, and prolonged duration of LFM training present significant challenges to designing a highly efficient checkpointing system.

First, efficient and unified checkpoint management is necessary throughout the life cycle of real-world LFM development. During training, checkpoint resharding is commonly required. This procedure transforms saved distributed checkpoints so they can be correctly loaded into a new parallelism configuration that differs from the one used for their creation. In pre-training, variations in parallelism occur when problematic machines are removed, the available GPU quota fluctuates [29, 72], or training configurations (e.g., context length) and system optimization techniques [25] (e.g., kernel fusion, computation and communication overlapping ) are adjusted. Across different stages and tasks, parallelism varies according to the scales of resources and datasets in use. Highly efficient checkpoint resharding is needed to minimize extra overhead and maximize the end-to-end Effective Training Time Ratio (ETTR, calculated as the ratio between the productive training time and the wallclock time of a job) [27]. Moreover, on an industrial AI platform, LFM training jobs are initiated by various internal users or cloud customers who may choose different training frameworks (e.g., Megatron-LM [47], PyTorch FSDP [73], DDP [31], and others [63]) and select storage backends such as local disk, Hadoop Distributed File System (HDFS), or Network-Attached Storage (NAS) for storing checkpoints according to job characteristics and personal preferences. Crafting customized checkpointing modules and workflows to accommodate these ad-hoc implementations complicates system development and substantially increases maintenance costs. It is vital to provide generic workflows for different training frameworks and storage backends.

Second, Substantial I/O operations are involved in the checkpointing system for saving distributed checkpoints into persistent storage and loading them back for model training under various scenarios. To minimize I/O blocking time and promptly save training states to persistent storage, it is cru cial to expedite the I/O workloads. In addition, ensuring the scalability of the checkpointing system is also essential since modern LFM training typically operates at large scales.

Existing checkpointing systems [14, 19, 35, 66] assume consistent parallelism, and fail to address the demands for checkpoint resharding. Although some efforts from the open source community are devoted to developing checkpointing systems capable of resharding, they have several limitations. Some perform resharding in an inefficient offline manner [32], while others only support specific training frameworks and storage backends [52, 58]. Moreover, without customized optimizations and deployment experience, they suffer from suboptimal I/O performance and lack the scalability to support large-scale LFM training in real-world production.

This paper presents the design, implementation, and deployment experience of ByteCheckpoint, a checkpointing system crafted for LFM development. ByteCheckpoint incorporates a unified architecture (Sec. 3.1) featuring an automatic resharding-on-loading mechanism for distributed checkpoints (load-time checkpoint resharding) and supports multiple training frameworks and storage backends. It integrates full-stack I/O performance and scalability optimization techniques.

▷ ByteCheckpoint’s checkpoint representation is decoupled from the specific parallelism adopted during training (Sec. 3.2), enabling efficient load-time checkpoint resharding. For model and optimizer state representation, we separate each tensor shard’s metadata from its numerical values and consolidate all the metadata into one global file. The metadata of a tensor shard includes its basic runtime, position, and storage information. For the representation of dataloader states, we divide them into replicated and sharded states, storing sharded states in individual files while the replicated ones are only saved by the training worker whose global rank is 0.

▷ ByteCheckpoint offers a generic workflow for LFM training tasks employing different training frameworks and various storage backends (Sec. 3.3). It tailors a planner for each framework to generate unified saving/loading plans. These plans are then passed to a framework and storage backend agnostic engine to execute the I/O tasks. ByteCheckpoint’s workflow utilizes this isolation in architecture, executing the same saving/loading steps for users with different training frameworks and storage backends.

![](images/792a3c9aa0434d9db2af879d580538ee828f4b30b96f8cdd18c4e73272422f90.jpg)  
Figure 1: An overview of the training pipeline of LFM.

▷ ByteCheckpoint implements multiple optimizations (Sec. 4) to enhance I/O performance, including balanced and zero-redundancy plan generation, fully asynchronous execution pipelines, and efficient irregular tensor processing. We share our engineering experience in optimizing storage systems to support massive I/O requests, optimizing collective communications to guarantee stability, and designing monitoring and visualization tools for performance analysis and bottleneck detection (Sec. 5). This full-stack approach scales ByteCheckpoint to support the training of a 405B LFM on 8,960 GPUs while still maintaining high efficiency.

ByteCheckpoint is deployed on our industrial AI platform with tens of thousands of GPUs for various LFM training tasks, including pre-training and post-training of language models, multi-modal understanding, and generation models (e.g., for video generation). ByteCheckpoint demonstrates significant advantages over existing open-source checkpointing systems, including PyTorch DCP [58] and Megatron Distributed Checkpoint [52] (MCP). Compared to the baselines, ByteCheckpoint achieves improvements ranging from 12.13× to 161.50× in terms of checkpoint stalls reduction, making the end-to-end checkpoint saving and loading procedures 6.05× and 3.88× faster on average, respectively.

## 2 Background and Motivation

## 2.1 LFM development

Production pipeline. As depicted in Fig. 1, the development of LFM comprises pre-training and post-training stages. During the initial pre-training phase, The LFM is iteratively trained on extensive data collected from multiple sources to absorb knowledge about the world. Subsequently, continual pre-training is employed to enhance the foundation model’s capabilities. For instance, the pre-training of large language models (LLMs) typically involves long-context continual training to gradually increase the supported context length of LLMs. Post-training is employed to align the pre-trained model with human feedback or enhance the model’s reasoning capabilities [18,57]. Various task-specific labeled datasets (e.g., multilingual, code, math, reasoning, etc.) are involved in fine-tuning the LFMs, followed by reinforcement learning, typically including the reward modeling and then performing Proximal Policy Optimization [45] (PPO), or directly conducting Direct Preference Optimization [41] (DPO). Due to the reduced size of these datasets, relatively fewer GPUs are involved in post-training. Automatic evaluation [14, 22] is periodically triggered to get intermediate model checkpoints and assess the quality with diverse criteria.

![](images/12676c9b625a6a39517e8db5815833f1f77ade22904f811d4cc56b65365487d2.jpg)  
Figure 2: Checkpoint resharding scenarios in LFM training. We only show GPU states for clarity of the figure.

Checkpointing. Training states of LFM training jobs to be checkpointed include GPU and CPU states. GPU states are learnable parameters in the LFM model and optimizer information (e.g., the float32 precision replica of the model and its momentum and variance in Adam [26]). In state-of-the art parallel training [28], these states are sharded and placed across multiple GPUs. CPU states include dataloader module, Random Number Generator (RNG) state, global training step number, and learning-rate scheduler, all stored in CPU memory. Our dataloader module incorporates a token buffer to cache input samples of varying lengths read from the data sources; when the number of accumulated tokens reaches the context window size [13, 25, 69, 71], the dataloader assembles all cached samples into a batch (micro-batch). Due to the volatile nature of GPU and CPU memory, these training states should be periodically saved into persistent storage to tolerate any faults and prepare for evaluation tasks.

Storage backends. In production environments, separate distributed file systems (such as Tectonic [39] for Llama 3.1 training [13]) are employed to store checkpoints [14, 20] for formal tasks. Given that various hardware failures and soft ware bugs are inevitable during training [13, 22, 25], storing checkpoints at different global training steps is necessary to safeguard training. Distributed file systems (e.g., HDFS, NAS) provide adequate storage capacity to accommodate multiple checkpoints of large models.

## 2.2 Checkpoint Resharding Scenarios

During the life cycle of LFM development, checkpoint resharding is consistently required due to changes in parallelism under different scenarios (Fig. 2):

(1) Training Resumption. GPU quota allocated for an LFM training job can vary due to the removal of faulty machines [22, 25], adding new machines released from completed tasks, or running on tidal resources [12, 29, 68, 72]. It is often necessary to adjust training parallelism in response to the resource changes, to maximize resource utilization. Additionally, at the onset of large-scale pre-training, AI engineers often need to experiment with various model configurations and optimization techniques [25], since conclusions from small-scale profiling or simulations do not always translate to optimal performance in large-scale training. In this phase, adjusting parallelism configurations is common, resulting in frequent training resumption. Moreover, long-context training changes the context length, which also requires GPU quota or parallelism adjustment. As shown in the example in Fig. 2, 8 distributed checkpoint files are initially stored, then loaded into 6 training workers upon resuming.

(2) Cross-Stage Transition. When entering post-training , the number of GPUs involved typically decreases due to reduced training data in the latter. Checkpoints saved from pre-training are frequently resharded to align with the specific workloads of each post-training task. As depicted in Fig. 2, only 4 GPUs are involved for a fine-tuning task in the post-training stage, so the checkpoints are resharded accordingly.

(3) Evaluation. Evaluation tasks in both stages require loading model checkpoints and conducting inference on separate resources; their parallelism needs to be adjusted to align with assigned GPUs used for specific datasets. Fig. 2 shows a 4- GPU eval task reshards model checkpoints from pre-training.

We collected the number of times of checkpoint resharding demands on our AI platform (training text, image, and video generation models) over the past six months and identified 1,870 instances of checkpoint resharding during pre-training resumption, 13,080 due to cross-stage reconfiguration, and 19,844 for running evaluation tasks.

## 2.3 LFM Checkpointing Requirements

Load-time checkpoint resharding. As a critical step in the life cycle of LFM development, the efficiency of checkpoint resharding is vital to minimize extra overheads. In our AI platform, the previous common practice is to develop offline checkpoint resharding scripts and adapt the scripts whenever a new checkpoint resharding scenario arises. This approach is inefficient and labor-intensive (see Appendix A for further details). In addition to the development costs, running resharding scripts leads to a substantial waste of GPU time and resources. Table 1 presents the cost of executing resharding jobs in various scenarios. Before training can resume or new evaluation tasks can begin, independent jobs that execute the resharding scripts must be submitted in advance. These jobs download checkpoints from the storage systems, reshard distributed checkpoints to given parallelism configurations and upload new checkpoints back to the storage systems. The targeted training or evaluation jobs cannot be executed until the completion of resharding jobs, resulting in prolonged pending time. Moreover, since checkpoints created by resharding scripts are coupled with specific parallelism, they cannot be reused freely, which in turn increases the storage overhead.

Table 1: Average completion time of executing offline resharding jobs under different scenarios.
<table><tr><td>Training Resumption</td><td>Cross-Stage Transition</td><td>Evaluation</td></tr><tr><td>1870.38s</td><td>650.34s</td><td>593.21s</td></tr></table>

Table 2: Top three training frameworks used on our platform
<table><tr><td>Framework</td><td>Pre-training</td><td>Post-training</td><td>Average #GPUs Per Job</td></tr><tr><td>Megatron-LM</td><td>13727</td><td>68621</td><td>301</td></tr><tr><td>FSDP</td><td>16842</td><td>†</td><td>25</td></tr><tr><td>DDP</td><td>25393</td><td>†</td><td>6</td></tr></table>

Instead of executing scripts in independent jobs for check point resharding, load-time checkpoint resharding [58] (also known as online resharding) is preferred for LFM training. It automatically identifies and retrieves necessary data from existing distributed checkpoints during the loading procedure. To achieve this, the storage representation of checkpoints should be designed to be independent of specific parallelism. Multiple frameworks and storage backends. On our AI platform, a wide range of training frameworks are used, such as Megatron-LM [47], DDP [31], FSDP [73], veScale [25,63], etc. Table 2 lists the top three preferred training frameworks on our platform, based on six months of trace analysis. Users typically adopt Megatron-LM [47] for training large language foundation models. FSDP [73] is preferred for training tasks involving text-to-video or text-to-speech models, and DDP [31] is commonly used to train image encoder com ponents of multimodal foundation models or for routine algorithm testing. In addition, users can choose from various storage backends for checkpoint persistence depending on the scenario, ranging from local disks for debugging to HDFS or NAS for formal training tasks. Each training framework comes with its own checkpoint module, file format, and ad hoc implementation of the save/load logic. However, these modules lack critical features for production, such as load time resharding, asynchronous checkpointing, and support for remote persistent storage. Integrating these features for each framework’s checkpoint module and tailoring optimized implementations requires repeated engineering efforts. This leads to inconsistent checkpointing interfaces across training frameworks and storage backends, complicating the codebase. Moreover, the maintenance of diverse checkpoint file formats from different frameworks adds to the complexity of implementing checkpoint transfer logic across training stages and deploying models for evaluation and inference tasks. There fore, it is vital to provide generic workflows for different training frameworks and storage backends.

Efficient and scalable I/O performance. Mainstream LFMs feature extensive model sizes, reaching hundreds of billions of parameters [13]. Consequently, the size of training states also increases significantly, imposing substantial overhead for checkpoint saving and loading. By analyzing our previous LFM training jobs, we observe that the average end-to-end time required to save checkpoints of a GPT 175B model, trained on 4096 GPUs, to HDFS can be 200 seconds. This duration substantially exceeds the time required for a single training iteration. Even though this time-consuming procedure can be partially removed from the critical path of model training by adopting asynchronous checkpointing [25, 34, 35, 65], expediting end-to-end checkpointing remains crucial to minimize training progress loss [66] caused by inevitable frequent failures in large-scale training [25]. As depicted in Fig. 3, although checkpointing overlaps with training, its rapid completion allows more intermediate checkpoints to be stored before a failure occurs, enabling resumption from more recent states and improving ETTR. Besides, evaluation tasks are triggered during training, and intermediate checkpoints are periodically pulled for these tasks. Faster checkpointing ensures their timely execution, reducing blocking time due to preparing these checkpoints in remote persistent storage.

![](images/21573647b3cac6d79d383db34577473b7c774a87abe913e08ac4aecbb4b9a1b8.jpg)  
Figure 3: Checkpointing efficiency impacts failure recovery and evaluation tasks. D2H denotes the Device-to-Host copy.

Scaling the checkpointing system while maintaining the high I/O performance is non-trivial. Sub-optimal and risky designs, which are hard to detect in small-scale settings, can lead to severe performance bottlenecks or even catastrophic job failures in large-scale training. For example, massive read/write requests for checkpoint files from the training cluster to the storage systems (e.g., HDFS) can overload the master node, causing delays in file metadata operations. Additionally, naive implementations of collective communications, such as integrity-checking barriers, introduce substantial initialization and synchronization overheads. These overheads can even result in communication timeouts, ultimately causing the entire training job to fail. Furthermore, as training scales up, efficiently analyzing system performance and detecting errors among training and I/O workers across multiple machines becomes increasingly challenging.

Existing checkpointing systems, such as CheckFreq [35], Check-N-Run [14], and Gemini [66], operate under the assumption of consistent parallelism and do not address the need for checkpoint resharding. DCP [58] and MCP [58] incorporate checkpoint resharding capabilities but are limited in terms of supported parallelism strategies and training frameworks, I/O performance, and scalability. A comprehensive discussion with related works is provided in Appendix F. In ByteCheckpoint, we design decoupled storage representation for efficient load-time checkpoint resharding, propose generic saving/loading workflows to support multiple frameworks and storage backends, integrate full-stack optimizations to enhance I/O performance and share our experience in scaling the checkpointing system to support real-world LFM training.

<table><tr><td>Megatron-LM</td><td>DDP</td><td>FSDP</td><td>veScale</td></tr><tr><td>User Code</td><td>User Code</td><td>User Code</td><td>User Code</td></tr><tr><td>4</td><td>4</td><td>↓</td><td>↓</td></tr><tr><td></td><td colspan="3">ByteCheckpoint API</td></tr><tr><td>Megatron Planner</td><td>DDP Planner</td><td>FSDP Planner</td><td>veScale Planner</td></tr><tr><td colspan="4">Execution Engine</td></tr><tr><td>Memory I/O</td><td>Disk I/O</td><td>HDFS I/O</td><td>NAS I/O</td></tr><tr><td></td><td></td><td></td><td></td></tr><tr><td>Memory</td><td>Disk</td><td>HDFS</td><td>NAS</td></tr></table>

Figure 4: Architecture of ByteCheckpoint.

## 3 System Design

Based on the above observations, we design ByteCheckpoint according to the following key principles:

(1) Decoupling. The checkpoint representation remains independent of specific runtime parallelism. Interfaces of training frameworks and storage backends are separated from the core execution engine, ensuring robust extensibility.

(2) User-friendliness. The APIs should be concise, making it seamless for AI researchers and engineers to integrate them into their code and runtime environments.

## 3.1 Unified Architecture

The architecture of ByteCheckpoint is illustrated in Fig. 4. Each component is introduced in detail as follows:

API. ByteCheckpoint’s APIs (bytecheckpoint.save and bytecheckpoint.load) provide a unified entrypoint for user code across various training frameworks. For instance, to save checkpoints, users first prepare the corresponding training states, checkpoint path, framework name, and performancerelated options, then call bytecheckpoint.save. This high level entrypoint abstracts underlying system complexities, such as sharding specification, save/reshard plan generation, and I/O operations.

Planner. The Planner serves as the interface for training frameworks. It receives arguments (training states, checkpoint path, etc.) from the API layer, creates ShardMeta (Sec. 3.2) for each tensor shard based on the worker’s rank and frameworkspecific sharding specification such as Megatron ShardedTensor or FSDP DTensor, and determines the tensors and other states to save/load for each worker. Each worker leverages the Planner to initially create local plans and subsequently collaborates to create global plans. We implement a tailored planner for each training framework to extract information from these specifications and generate plans.

![](images/17b7e4a5fcad8953cb567ce66d84859e512621e1ca1224cd56ec6bb79513d823.jpg)  
Figure 5: Examples of using ByteCheckpoint’s APIs.

Execution Engine. The Engine, running on each training worker, executes the saving/loading plans generated by the Planner when the respective API is called. It analyzes the given checkpoint path to determine the appropriate storage backend, then interacts with the Storage I/O layer to execute the actual I/O tasks specified in the plans.

Storage I/O. Analogous to the design of the Planner layer, the Storage I/O layer encapsulates different storage backends and manages backend-specific read/write operations and optimizations. The interface between the Engine layer and the Storage I/O layer remains unified across different storage backends, facilitating the seamless integration of new storage backends. ByteCheckpoint supports multiple storage options, including in-memory checkpoint storage [66], local disk storage, and remote storage systems.

Fig. 5 illustrates a typical use case of ByteCheckpoint. Initially, users define a dictionary specifying the states to be saved or loaded, encompassing the model, optimizer, dataloader, and additional states. At the outset of training resumption, stage transition, or evaluation, bytecheckpoint.load is invoked to load saved checkpoints. Checkpoint resharding occurs automatically during loading when there are changes in parallelism. During training, bytecheckpoint.save is periodically invoked to save checkpoints.

## 3.2 Decoupled Checkpoint Representation

To achieve parallelism-agnostic checkpointing to enable automatic load-time resharding, we develop a formal specification of model and optimizer tensors in distributed training. Our design conforms to the Distributed Tensor and Checkpoint concepts in the PyTorch Distributed library [31].

Model and optimizer states. Each tensor is uniquely identified by a "fully qualified name" (FQN) and has a global shape, representing its original shape before sharding. Tensors can be either sharded or replicated across ranks (aka training workers). For sharded tensors, the specific shard held by a worker is determined by three factors: the parallelism (e.g., tensor parallelism) applied to the tensor, the sharding dimension, and the group rank within the corresponding parallelism group. Based on a tensor’s FQN, global shape, and sharding specification, ByteCheckpoint creates the tensor shard metadata (ShardMeta) for each rank, which is utilized in checkpoint storage to represent the tensor shard, independent of parallelism. More precisely, ShardMeta for a tensor shard is an index tuple (fqn, nD\_offsets, nD\_lengths), where nD\_offsets and nD\_lengths indicate the local shard’s offsets and lengths along the original multi-dimensional axes in its global shape.

![](images/644e12ff0f691d3a2450752d4f3aba95a1d3737c4e01eb31254f81e47743b0e2.jpg)  
Figure 6: Checkpoint representation in ByteCheckpoint. The pipeline parallelism is applied in this example.

Dataloader and extra states. The dataloader states can be categorized into two types: replicated states and sharded states. Replicated states include the number of data reading workers, paths to source datasets, and sampling ratios, and are identical across all I/O workers (subprocesses) in different ranks. Sharded states are unique to each I/O worker, including the token buffer and data retrieval offsets for different data sources. In ByteCheckpoint, sharded states are saved in in dividual files, while replicated states are saved only by the I/O worker in rank 0. This reduces overall size of dataloader states to be saved and facilitates dataloader resharding when parallelism configurations change since the separation of data states into distinct files simplifies states merging and redistributing according to the new parallelism. For other extra states such as the RNG state, we pack and serialize them into one compact byte object before dumping them into storage.

Checkpoint representation. Fig. 6 illustrates the checkpoint representation in ByteCheckpoint. Distributed checkpoints comprise a global metadata file and multiple storage files. Each rank generates three distinct files: a model state file, an optimizer state file, and an extra state file. The Dataloader state file is generated only by training workers whose ranks for all parallelism degrees, except for DP degrees, are 0. For tensor shards in model and optimizer states, their Metadata consists of three parts: BasicMeta, which records essential information of individual tensor shards such as stride and device, critical for recovering the runtime state; ShardMeta, as previously introduced, recording relative position information of shards in the complete tensor; ByteMeta, which specifies the byte start offset and length of each tensor shard within the storage file. All tensor metadata are consolidated into the global metadata file, and a mapping, termed Tensor-ShardtoBasicByteMap, is established between saved tensor shards and storage files based on the ShardMeta, BasicMeta, and ByteMeta of each tensor shard, ensuring accurate data retrieval. The global metadata file also includes a Loader-ShardtoByteMap, which records the file index information of sharded states in each dataloader. All storage files and the global metadata file are stored in the specified storage backend designated by the checkpoint path.

![](images/ba198db905c998ce183129c7b08a74f61b409ecfc99ae9629a65634c1589e6a2.jpg)  
Figure 7: ShardMeta of irregular tensors in optimizer states.

Decomposing irregular tensors. We define irregular tensors as those which, when flattened before sharding, cannot be reshaped back to their original dimensions. These tensors typically arise when applying the Zero Redundancy Optimizer (ZeRO) [42], as implemented in Megatron-LM ZeRO2 and FSDP ZeRO3 [73]. In these implementations, optimizer states within a DP group are flattened, concatenated, and sharded. Consequently, the resulting 1D tensor slices often cannot be directly represented using n-dimensional shapes and offsets. Fig. 7 illustrates an example of irregular tensor sharding: Unlike tensors A and C, tensor B, with an original shape of (3, 2), is evenly split into two shards. Each shard, containing three elements, cannot be directly represented as a two-dimensional shape with corresponding offsets. One intuitive approach to addressing the challenge of irregular tensor shards is to merge all tensor shards into complete tensors before saving checkpoints, thereby simplifying the generation of Shard-Meta. For example, to eliminate potential irregular tensors in DCP [58], FSDP performs synchronous all-gather communication operations, interleaved with D2H copy operations for each tensor shard, regardless of whether the shard is irregularly sharded. However, this approach incurs significant communication overhead and requires frequent synchronization between GPU and CPU, substantially impeding efficiency.

To mitigate the overhead associated with merging tensor shards, ByteCheckpoint employs a tensor decomposition strategy for managing irregular tensor shards. Specifically, ByteCheckpoint decomposes an irregular tensor into a series of regular ones, representing each with index tuples. For example, consider the irregular tensor shard of tensor B with three elements on rank 0 in Fig. 7. ByteCheckpoint decomposes this shard into two regular tensors that can be directly represented by nD\_o f f sets and nD\_lengths. This approach allows ByteCheckpoint to use multiple ShardMeta entries to represent a single irregular tensor shard. Although such decomposition slightly increases the metadata size and adds steps to the loading procedure, as reconstructing the target tensor may require looking up multiple smaller segments of irregular shards, it avoids the costly communication of tensor shards without extra blocking time during saving.

![](images/469d6b7ba97e615b3c7d4e1ec2f72ee13dba077fdb49fabfeb6a25e88b636041.jpg)  
Figure 8: Load-time tensor resharding workflow. Checkpoint k denotes the checkpoint saved by a previous live worker k.

## 3.3 Checkpoint Resharding Workflow

ByteCheckpoint implements a generic workflow for saving and loading, automatically resharding checkpoints during the loading process. Leveraging the independence between the Engine Layer, Planner Layer, and Storage I/O Layer, we can execute consistent saving and loading steps across different training frameworks and storage backends. We take tensor resharding as an example in Fig. 8, emphasizing how our checkpoint representation enables flexible load-time resharding. The process for checkpoint saving and loading without resharding follows a similar procedure.

Step 1. To initiate load-time checkpoint resharding, each rank invokes the bytecheckpoint.load() API, specifying the checkpoint path along with the model/optimizer to be restored. All ranks then load the global metadata file from the path.

Step 2. For each tensor shard in the given model/optimizer, each rank queries the TensorShardToBasicByteMap within the global metadata file, identifying matching segments between the saved tensor shards and the sharding specification of new shards. After identifying these matches, the planner constructs a local load plan, which includes BasicMeta and ByteMeta tailored to the specific shard. This identification mechanism is illustrated at the bottom of Fig. 8.

Step 3. The coordinator planner, typically residing in rank 0, initiates a gather operation to aggregate loading plans from all ranks. It then optimizes each local plan by applying the redundant elimination optimization (Sec. 4.1) to distribute tensor shard loading workloads for reduced completion time. Step 4. The coordinator initiates a scatter operation to distribute the finalized loading plan. Each rank then receives its final loading plan from the coordinator.

![](images/eebaad47addc651f319924d0b0f8ab20110d814f4a4226341d0247c308ab369f.jpg)  
Figure 9: Examples of dataloader resharding. Sharded states such as cumulative token buffers are resharded according to the changes of parallelism configurations. We do not depict data retrieval offsets for clarity of the figure.

Step 5. The execution engine on each rank selects the storage backend wrapper in the Storage I/O layer based on the checkpoint path and then executes the loading pipeline (Sec. 4.2). Step 6. Upon completion of the loading pipeline, each rank utilizes the optimized asynchronous collective barrier primitive ensuring the atomicity of the distributed loading. Further details can be found in Appendix B.

Dataloader resharding. Similar to tensor resharding in Fig 8, ByteCheckpoint reshards the dataloader by querying the LoaderShardtoByteMap. The illustration of dataloader resharding is depicted in Fig. 9. When parallelism configuration changes, for the dataloader checkpoints, common items in the dataloader checkpoints can be loaded directly, whereas unique items such as accumulative token buffers and data retrieval offsets require resharding. Specifically, when the DP degree size remains constant while other parallel degrees are altered (TP degree changes in the example of Fig. 9), the token buffers should be copied to the destination workers for bitwise-correct resuming. when there is a change in the DP degree size, the token buffers must be either split or merged accordingly to ensure that the resumed dataloaders do not discard cached data and do not retrain data that has already been sampled and fed. Thanks to the split storage strategy designed for the dataloader module, ByteCheckpoint can precisely identify the unique items that require resharding and process them efficiently.

## 4 Performance Optimization

We now elaborate on ByteCheckpoint’s performance optimization techniques, focusing on minimizing the overhead associated with checkpoint saving and loading.

## 4.1 Optimized Plan Generation

Balancing saving workload. In training scenarios employing data parallelism (DP), model states are replicated across all DP groups, resulting in duplicated model states. Existing checkpointing systems [52, 58] address this issue by designating the first DP group to save all model states. However, this approach leads to workload imbalance, potentially causing training workers in the first DP group to become stragglers. To address this challenge, we implement a workload-balancing deduplication mechanism during the planning procedure, utilizing a Worst-Fit algorithm. Specifically, the coordinator planner distributes the saving workload based on the size of each tensor shard, assigning the current tensor shard to the rank with the smallest cumulative tensor shard size. This approach ensures a more equitable distribution of the saving workload across ranks. This balances workloads across all workers, improving saving efficiency.

Eliminating redundant loading. When loading checkpoints into parallelism configurations that include data parallelism, ByteCheckpoint optimizes the process by eliminating repetitive tensor reading across DP groups, effectively combining storage file reading with tensor transferring. A crucial observation is that idle inter-GPU bandwidth can be utilized to concurrently transfer loaded tensors to peer GPUs during the file reading process. As illustrated in Fig. 10, tensor reading workloads across DP groups are evenly distributed among training workers during the planning phase, thereby avoiding duplication of reads. Subsequently, I/O threads are launched to read the allocated tensor shards. Concurrently, in the main thread, shards read into CPU memory are first copied into GPU memory and then transferred to other workers that require them, utilizing all-to-all collective communication.

Plan and metadata cache. In large-scale training, the execution of the planning procedure can introduce significant communication overhead, particularly when checkpoint saving occurs frequently. For example, planning the saving procedure for a 405B transformer model distributed across 8960 GPUs requires 62 seconds. However, we have observed that both the save plans and the global metadata file, although coupled with specific parallelism, remain constant throughout a single training session. This allows for caching strategies to reduce planning times and associated overheads in subsequent checkpoint operations. We introduce plan metadata caching, transforming the planning into a one-time cost. Once established for the first time, the save plans and global metadata file are cached for future reuse, eliminating repetitive planning.

## 4.2 Fully Asynchronous Engine Pipeline

ByteCheckpoint Engine optimizes operation execution during checkpoint saving and loading (resharding) through pipelining. Using loading as an example (Fig. 10), we pipeline file reading, deserialization, Host-to-Device (H2D) copy, and inter-GPU communication for each tensor shard, thereby achieving higher efficiency. The read operation downloads files containing desired tensors from the storage system and places them into shared memory (e.g., the dev/shm directory). The deserialize operation deserializes tensors from shared memory. ByteCheckpoint employs multiple threads for parallel file downloading and deserialization. The H2D copy operation transfers tensors from CPU memory to GPUs, while All2All facilitates tensor transferring within the DP group. For saving, we implement a symmetrical, fully asynchronous pipeline comprising D2H copy, serialization, and file uploading operations. To mitigate the performance impact of D2H copy on training, we employ a pinned CPU memory pool combined with a Ping-Pong buffering mechanism to accelerate this operation. We run multiple parallel processes to serialize tensors and dump files into shared memory. Uploading threads actively monitor and initiate file uploading upon the completion of the dumping phase.

![](images/d1dcbe412da6a18a6d843b2bf83c0bfe002582edef40b6dc40e00cd636ea4b27.jpg)  
Figure 10: Comparison between ByteCheckpoint’s loading pipeline and the naive implementation.

## 4.3 High Performance Read/Write

We optimize the read and write throughput of checkpointing by tailoring our implementation to optimal I/O usage of commonly used storage backends. For example, while HDFS is not primarily designed for random data access, it does offer some random read capabilities via its SDK, allowing applications to access specific file offsets and retrieve data from those positions. We leverage this feature and enable multi-threaded reading of a single file, significantly accelerating the download speed of checkpoint files from HDFS. In our production platform, single-file read speed has improved from 400 MB/s to 2-3 GB/s, all tested on H800 servers equipped with over 100 CPU cores, TB-level memory, and a 200Gbps NIC.

For file writing, HDFS’s append-only write makes it impractical to split a single file into multiple parts based on offsets for multi-threaded writing. To overcome this limitation, we split the target file into several sub-files of fixed size and concurrently write them into HDFS using multi-threading. After the upload is complete, we perform metadata-level concatenation to seamlessly merge the sub-files back into a single entity, ensuring the integrity of the stored data blocks. Without network congestion, single-file upload speed can reach 3 GB/s, far exceeding the average read/write throughput of a single HDFS client (under 100 MB/s [48]).

## 4.4 Prefetching Dataloader States

Each dataloader employs multiple subprocesses, referred to as read workers, to handle data loading and preprocessing. When checkpointing is initiated, the main read worker signals all other read workers to prepare their states. The training process is paused until all states are collected to ensure accuracy, as any update in the main process would result in the state change of workers. The duration of this blocking period depends on both the number of workers and the size of the accumulated token buffers. For instance, when using a dataloader configured with 4 workers and a total state size of approximately 1GB, the state collection process typically takes around 8 seconds.

To alleviate this overhead, we adopt prefetching. Based on the pre-set checkpoint frequency, each read worker prepares its state during the training step just before checkpointing and puts the state into its state queue. At the checkpointing step, the main read worker gathers those prepared states immediately through queue polling. This optimization allows ByteCheckpoint to achieve near-zero dataloader state gathering delays.

## 5 Checkpointing at Scale

This section explores in depth the methods employed to opti mize checkpointing for large-scale LFM training.

## 5.1 Storage Support

High throughput, scalable storage system. HDFS is the primary storage backend for ByteCheckpoint, we have implemented several optimizations to enhance throughput and scalability for large-scale checkpointing. We have rewritten all HDFS components, including NameNode, DataNode, and SDK [15], in C++, effectively doubling performance compared to the original Java-based implementation. Additionally, we have refined its architecture by introducing a new component named NNProxy [1]. NNProxy functions as a stateless RPC proxy for HDFS NameNode, facilitating large-scale federated deployments of NameNodes while maintaining minimal querying latency. The NNProxy design addresses the QPS bottleneck of HDFS NameNode metadata requests, a challenge intensified by the high volume of distributed checkpoints. NNProxy also provides additional features such as authentication, rate limiting, and metadata query caching. These capabilities enable more granular management of checkpoints in production environments. Our optimized HDFS achieves a substantial capacity of hundreds of PBs, 10 TB/s read/write bandwidth, and approximately 100,000 metadata QPS.

Checkpoint cool-down strategy. We have implemented a two-tier hot-cold storage architecture using a combination of SSD and HDD storage servers. Our key observation is that newly stored checkpoint files are typically downloaded by evaluation tasks shortly after their creation. However, where no training anomalies such as loss spikes occur, the access frequency of these files decreases significantly after being downloaded by evaluation tasks. Nonetheless, all checkpoint files must be preserved for traceability. To efficiently manage storage space while ensuring data availability, we have developed a data cool-down mechanism that migrates data from SSD to HDD storage, thus ensuring that high-performance hot storage consistently has sufficient space for operations. Specifically, we cool down all files that exceed the retention threshold based on their last modification time. We then remap the original file paths to the new HDD storage locations through pure metadata operations. This strategy applies to HDFS directories and preserves the original access paths of the cooled-down files, providing a seamless user experience.

## 5.2 Collective Communication

Collective communications (e.g., scatter, gather, barrier) are crucial in ByteCheckpoint’s workflow (Sec.3.3), particularly for planning and checkpoint integrity guarantee. We initially used NCCL [54] as the communication backend to execute gather and scatter operations at the coordinator. However, when scaling a pre-training task to 8960 GPUs, we observed that NCCL requires a long time to lazily build communication channels and allocate GPU memory during the planning stage of ByteCheckpoint’s saving workflow. In some cases, it becomes unresponsive or causes CUDA out-of-memory (OOM) errors, as scatter or gather operations necessitate establishing peer-to-peer communication with each GPU. These GPU OOM issues and long initialization times are not apparent in small-scale trials but become significant at larger scales.

To enhance communication stability during planning, we have re-implemented the procedure using the gRPC framework [17], which eliminates GPU memory usage during planning. However, when scaling training to tens of thousands of GPUs, centralized gathering and scattering operations continued to impose a significant burden on the coordinator, leading to communication failures. We further improved its stability by implementing a tree-based hierarchical communication topology. Training workers on a single machine are organized into first-level subtrees, with the worker of local rank 0 designated as the root. For inter-machine communication, we iteratively group multiple machines, designating the worker with the lowest global rank in each group as the root. This procedure continues until all workers are integrated into a hierarchy converging at the global root (i.e., the coordinator). In large-scale 3D parallel training scenarios, a TP-DP-PP communication tree naturally forms, removing extra connections.

## 5.3 Monitoring and Analysis

During training, ByteCheckpoint continuously collects critical performance measurements and visualize them for realtime performance monitoring and analysis. This approach enables quick checkpointing issues detection, such as low read/write throughput, stragglers, and upload failures and retries.

![](images/019e27f0d1d3b57ab5c5b5c97a818ff0e734eb0cad0560cacce0c9f3dd179b08.jpg)

Figure 11: End-to-end checkpoint saving time heat map from a 3D parallel training task with Megatron-LM on 32 GPUs. The color denotes the time of a selected phase on a rank.  
![](images/6d1a459882073b34fe65b3c71e383ae21b688af48c9a56e263f1975f533a94eb.jpg)  
Figure 12: Time breakdown of checkpoint saving on rank 0.

Data collection. We have designed a user-friendly metrics system based on Python’s context manager and decorator syntax to monitor critical procedures flexibly. It automatically captures the duration and I/O size of each operation, along with relevant metadata such as each worker’s rank, the file path, and the current step. All collected metrics are transferred to a remote database via a background message queue.

Visualization. ByteCheckpoint provides users with a comprehensive topological performance overview of all ranks associated with different checkpoint phases, as well as detailed duration breakdowns for any specific rank. Fig. 11 presents an exemplary heat-map visualization of checkpoint saving times within a 3D parallel training topology. The visualization highlights that ranks 0, 4, 8, and 12 experience the longest saving times as their checkpoints including dataloader states. Additional metrics visualizations are also available for detailed analysis, such as blocking time and fine-grained phases like planning and D2H copy. These visualizations enable users to easily pinpoint straggler nodes or phases for both system development and in production environments. For instance, if certain nodes experience network issues, increased upload or download times during the HDFS transfer phase would be readily apparent. Furthermore, detailed timeline breakdowns of checkpointing procedures at each rank are accessible via the heat map topology overview, enabling users to thoroughly evaluate all optimizations in the system. Fig. 12 illustrates the execution details of each checkpoint-saving phase for a specific rank.

Storage-side monitoring. On the storage client side, we monitor the latency and I/O size of each atomic read/write operation at the I/O chunk level. All collected metrics are periodically transmitted via a message queue to a ClickHouse service, where the data are aggregated and analyzed. Unexpectedly high latency or low bandwidth triggers alerts to engineers for further investigation. On the storage cluster side, our primary focus is on overall performance metrics, including metadata request QPS, cluster-level read/write throughput, and storage capacity utilization. This comprehensive monitoring system plays a crucial role in identifying issues such as slow checkpoint reads and writes, and even complete system unavailability due to storage capacity exhaustion, facilitating the implementation of preventive measures for enhancing system reliability and efficiency.

## 6 Evaluation

In this section, we detail our deployment and operational experiences with ByteCheckpoint. ByteCheckpoint is built upon DCP [58] (commit hash: 80c07df), a state-of-the-art open-source checkpointing system that supports checkpoint resharding for FSDP [73]. The implementation of ByteCheckpoint consists of about 20,000 lines of Python code.

## 6.1 Checkpointing Efficiency

We demonstrate checkpointing performance of ByteCheckpoint relative to baselines [52, 58] with different workloads. Workloads. We adopt two different transformer-based [62] structures, i.e. DiT [40] and GPT-3 [9] to implement two models referred to as vDiT and tGPT, respectively. The vDiT model is fine-tuned with the FSDP framework for video generation on a cluster of NVIDIA A100 80GB GPUs, while the tGPT model is trained for text generation with Megatron-LM [47] on NVIDIA H800 80GB GPUs. Detailed configurations for model and parallelism are provided in Table 3, where the source number of GPUs and parallelism pertain to the saving and loading evaluations, while the target number of GPUs and parallelism correspond to the configurations used for load-time resharding evaluations. All machines in the training clusters are interconnected via InfiniBand, with HDFS selected as the persistent storage solution for all experiments. We integrate the test models into our LFM training trials, conducting training over 500 steps and saving checkpoints every 100 steps. We then resume training under two scenarios: with and without changes in GPU numbers and parallelism configurations, to assess the performance of loadtime resharding and standard checkpoint loading. Saving performance is evaluated based on average additional overheads, specifically checkpoint stalls (training blocking time) and end-to-end checkpoint saving time (from the save API call to the completion of checkpoint integrity checking). Additionally, we measure the end-to-end checkpoint loading time (the blocking time of the load API call) for both load-time resharding and standard loading scenarios. We use the average ETTR as the metric to evaluate the end-to-end system performance. Following GEMINI [66], we assume a consistent occurrence of failures within each checkpointing interval (100 steps), calculating the average wasted time to derive the achieved ETTR. Calculation details can be found in Appendix C.

Table 3: Model and parallelism configurations.
<table><tr><td>Model</td><td>Hidden Size</td><td>#Heads</td><td>#Layers</td><td>#Parameters</td><td>Source #GPUs</td><td>Soure Parallelism</td><td>Target #GPUs</td><td>Target Parallelism</td></tr><tr><td rowspan="2">vDiT</td><td rowspan="2">1664</td><td rowspan="2">16</td><td rowspan="2">48</td><td rowspan="2">4B</td><td>32</td><td>ZeRO-2</td><td>64</td><td>ZeRO-2</td></tr><tr><td>128</td><td>ZeRO-2</td><td>64</td><td>ZeRO-2</td></tr><tr><td rowspan="2">tGPT</td><td>8192</td><td>64</td><td>80</td><td>70B</td><td>2400</td><td>TP=4, DP=75, PP=8</td><td>4800</td><td>TP=4, DP=150, PP=8</td></tr><tr><td></td><td></td><td></td><td></td><td>4800</td><td>TP=4, DP=150, PP=8</td><td>2400</td><td>TP=4, DP=75, PP=8</td></tr></table>

Table 4: I/O performance comparison among ByteCheckpoint, DCP and MCP.
<table><tr><td>Model and Framework</td><td>Source #GPUs</td><td>Method</td><td> $\mathbf { T _ { B l o c k } }$  (s)</td><td> $\mathbf { T _ { S a v e } } \left( \mathbf { s } \right)$ </td><td> $\mathbf { T _ { L o a d } }$  (s)</td><td>TReshard (s)</td><td>ETTR (%)</td></tr><tr><td>vDiT 4B</td><td>32</td><td>DCP ByteCheckpoint (GPU states)</td><td>16.25 0.54 (30.09×)</td><td>86.82 27.47 (3.16×)</td><td>50.12 11.69 (4.29×)</td><td>74.89 16.01 (4.68×)</td><td>38.60 46.22 (1.20×)</td></tr><tr><td>FSDP</td><td>128</td><td>DCP ByteCheckpoint (GPU states)</td><td>61.37 0.38 (161.50×)</td><td>236.34 23.74 (9.96×)</td><td>105.74 12.01 (8.80×)</td><td>91.01 13.64 (6.67×)</td><td>41.62 48.92 (1.18×)</td></tr><tr><td>tGPT 70B</td><td>2400</td><td>MCP ByteCheckpoint (GPU states) ByteCheckpoint (full states)</td><td>4.73 0.39 (12.13×) 0.50</td><td>28.97 13.11 (2.21×) 20.55</td><td>69.87 49.48 (1.41×) 72.35</td><td>126.30 62.10 (2.03×) 401.21</td><td>34.61 40.18 (1.16×) 28.80</td></tr><tr><td>Megatron-LM</td><td>4800</td><td>MCP ByteCheckpoint (GPU states) ByteCheckpoint (full states)</td><td>4.70 0.36 (13.06×) 0.43</td><td>76.21 8.59 (8.87×) 25.04</td><td>123.80 64.39 (2.00×) 83.56</td><td>64.62 54.31 (1.19×) 115.95</td><td>31.28 40.29 (1.29×) 34.70</td></tr></table>

Baselines. In experiments with FSDP, we use DCP (commit hash: c7338f4) as the baseline, while for Megatron-LM, MCP [52] (commit hash: 3fb5c51) serves as the baseline. We ensure that all hyper-parameters, such as batch size and context length, remain consistent across systems for a fair compar ison. Both baselines support asynchronous checkpointing and load-time checkpoint resharding for the model and optimizer, but not for dataloader states. Consequently, we compare I/O performance with these baselines only for GPU states and additionally evaluate the performance of ByteCheckpoint for the full training states. Since neither DCP nor MCP supports HDFS, we implement the logic to enable HDFS access for them, using the same configurations (e.g., thread count, file chunk size, etc.) as those employed in ByteCheckpoint.

Saving performance. As shown in Table 4, ByteCheckpoint significantly reduces checkpoint stalls during runtime, with reductions ranging from 13.06× to 161.50×. This improvement reduces the average checkpoint stall time from minutes or seconds to sub-second durations, outperforming both DCP and MCP. In terms of end-to-end saving time, ByteCheckpoint delivers an average speedup of 6.05×, primarily driven by our fine-grained performance optimizations. Notably, the acceleration provided by ByteCheckpoint scales with the size of the training workload, increasing from 2.21× for 2400 GPUs to 8.87× for 4800 GPUs. This can be attributed to the workload balancing mechanism, which becomes more effective with larger DP sizes. Additionally, we observe a particularly significant reduction in blocking time for FSDP workloads. This results from the high communication and synchronization overheads caused by FSDP’s irregular tensor shard processing when using DCP for distributed checkpoint storage. These overheads grow as the training scale increases, making DCP less suitable for large-scale training. In contrast, ByteCheckpoint’s decomposition representation strategy incurs zero communication overhead during metadata generation, leading to improved training efficiency. We also provide a detailed overhead breakdown in Appendix D for further investigation. For training with Megatron-LM, we report I/O performance for the handling of full training states.

Loading and resharding performance. In experiments involving the loading of distributed checkpoints into unchanged parallelism configurations, ByteCheckpoint achieves performance improvements ranging from 1.41× to 8.80× compared to baseline methods. Our approach leverages an asynchronous loading pipeline, which overlaps tensor reading and transferring, significantly reducing blocking time before training begins. When it comes to the resharding efficiency of model and optimizer states, ByteCheckpoint delivers an average acceleration of 3.64×. By eliminating the need for running costly offline resharding jobs, ByteCheckpoint enables flexible and efficient checkpoint transformations across various scenarios. However, we observe that including CPU states, primarily dataloader states, increases the end-to-end load-time resharding time. This is largely due to the time-consuming processing of unique components within the dataloader states, such as the token buffer, which can grow as large as 20GB in textto-video LFM training. Additionally, since only a subset of workers hold these dataloader states, they often become stragglers during the checkpoint saving and loading (resharding) procedures. We leave the design of a more efficient dataloader to our future works.

Table 5: Saving optimization microbenchmark.
<table><tr><td>Workload</td><td>Parallel Config.</td><td>Optimization</td><td>Saving Time (s)</td></tr><tr><td rowspan="4">tGPT 13B</td><td rowspan="4">TP=2, DP=8, PP=2</td><td>No Optim.</td><td>50.26</td></tr><tr><td>Async.</td><td>34.68 (1.45×)</td></tr><tr><td>Async. + WB.</td><td>20.28 (2.48×)</td></tr><tr><td>Async. + WB. + Cache.</td><td>19.97 (2.52×)</td></tr><tr><td rowspan="4">tGPT 30B</td><td rowspan="4">TP=2, DP=8, PP=4</td><td>No Optim.</td><td>46.34</td></tr><tr><td>Async.</td><td>25.56 (1.81×)</td></tr><tr><td>Async. + W.B.</td><td>18.83 (2.46×)</td></tr><tr><td>Async. + W.B. + Cache.</td><td>18.56 (2.50×)</td></tr></table>

Table 6: Loading optimization microbenchmark.
<table><tr><td>Model</td><td>Parallel Config.</td><td>Optimization</td><td>Loading Time (s)</td></tr><tr><td>tGPT 13B</td><td>TP=2, DP=8, PP=2</td><td>No Optim. Async. Async. + Overlap.</td><td>63.48 48.43 (1.31×) 41.38 (1.53×)</td></tr><tr><td>tGPT 30B</td><td>TP=2, DP=8, PP=4</td><td>No Optim. Async. Async. + Overlap.</td><td>77.02 74.54 (1.03×) 48.73 (1.58×)</td></tr></table>

Table 7: Resharding optimization microbenchmark.
<table><tr><td>Model</td><td>Parallel Config.</td><td>Optimization</td><td>Processing Time (s)</td></tr><tr><td>tGPT 13B</td><td>ZeRO-2 32 GPUs</td><td>All-gather + D2H. Decompose.</td><td>4.12 0.21 (19.80×)</td></tr><tr><td>tGPT 30B</td><td>ZeRO-2 64 GPUs</td><td>All-gather + D2H. Decompose.</td><td>5.84 0.19 (30.50×)</td></tr></table>

End-to-end performance. ByteCheckpoint outperforms both DCP and MCP in terms of the average end-to-end ETTR, achieving improvements ranging from 1.16× to 1.29×. Leveraging full-stack optimizations, ByteCheckpoint improves the execution efficiency of each checkpoint-related operation, thereby effectively minimizing training downtime.

## 6.2 Microbenchmarks

We conduct several micro-benchmarks (Table 5, Table 6 and Table 7) to highlight the performance improvements. To evaluate different model sizes, We modify the tGPT 70B model to create tGPT 13B and tGPT 30B. For saving and loading microbenchmarks, we used the Megatron-LM training framework, while for resharding, we employed FSDP.

In Table 5, we compare the end-to-end saving times with and without ByteCheckpoint features, as described in Sec. 4. The results demonstrate that asynchronous saving pipeline achieves significant reduction in saving time compared to the unoptimized settings, yielding speedups of 1.45× and 1.81× for tGPT 13B and tGPT 30B, respectively. The workload balancing mechanism and plan cache of ByteCheckpoint can further boost these improvements. When applying all I/O optimization techniques to both model and optimizer states, the average saving time for these models is reduced from 48.3 seconds to 19.27 seconds. In Table 6, we present the performance gains achieved by the asynchronous loading pipeline and read-communication overlap techniques. For tGPT 13B and tGPT 30B, the baseline loading times were 1.53× and 1.58× longer than those achieved with ByteCheckpoint.

For load-time resharding, we compared the irregular tensor processing time between FSDP and ByteCheckpoint’s irregular tensor decomposition strategy. As shown in Table 7, ByteCheckpoint incurs an average blocking time ofjust 0.20s, which is 25.15× shorter than that of FSDP. Moreover, our approach consistently achieves microsecond-level blocking times, regardless of the training scale. (see results in Sec. 6.1 and Sec. 6.4).

## 6.3 Correctness Verification

In Fig. 13, we depict normalized training loss curves of tGPT 13B before and after resharding with ByteCheckpoint in various situations. For PP and TP resharding, the normalized loss curve after resharding can smoothly match that in the previous phase and continue to display a consistent decline trend. Unit testing confirms that ByteCheckpoint can correctly transform distributed checkpoints across varying parallelism. Results of DP and hybrid resharding are in Appendix E.

We further verify the bit-wise alignment ability of ByteCheckpoint when training resumes without changes in parallelism configurations. We show the normalized loss curve from real production in Fig. 14, where a 175B language foundation model is trained. As highlighted, the normalized loss before and after resuming are exactly the same.

## 6.4 Checkpointing in Real LFM Production

We share our experience deploying ByteCheckpoint in realworld LFM production environments, highlighting the issues we encountered and resolved.

Scalabilty. As shown in Table 8, ByteCheckpoint was used to train two transformer-based LFMs for image and text generation on H800 GPUs, respectively. ByteCheckpoint consistently maintained average checkpoint stalls under 600ms, even at the largest scale with 8,960 GPUs. Additionally, endto-end checkpointings were completed efficiently, typically within a few seconds.

Table 8: I/O performance of ByteCheckpoint in large-scale LFM training.
<table><tr><td>Model and Framework</td><td>#GPUs</td><td>Parallelism</td><td> $\mathbf { T _ { B l o c k } } \left( \mathbf { s } \right)$ </td><td> $\mathbf { T } _ { \mathbf { S a v e } }$  (s)</td><td> $\mathbf { T _ { L o a d } } \left( \mathbf { s } \right)$ </td></tr><tr><td>Vision Transformer 7B FSDP</td><td>1488</td><td>ZeRO-2</td><td>0.34</td><td>20.13</td><td>265.73</td></tr><tr><td>Text Transformer 405B Megatron-LM</td><td>8960</td><td> $\mathrm { T P = } 8 , \mathrm { D P = } 7 0 , \mathrm { P P = } 1 6$ </td><td>0.59</td><td>51.06</td><td>129.49</td></tr></table>

![](images/1cd4f8b4905b7183ca0aa427f1e4a460d00fc3d67f531eb6d092e67e0ad32f0b.jpg)

![](images/5ffed9afa54b48f5dc272b90b772d506c0f586e64084ff63e4baef0ee1041ea5.jpg)  
(a) PP resharding from TP=1, (b) TP resharding from TP=1, DP=4, PP=4 to TP=1, DP=4, DP=4, PP=4 to TP=2, DP=4, PP=8. PP=4.

Figure 13: Resharding correctness verification.  
![](images/a1180ff999d1fbcf19ec30deb66307c027d24b2ef9d97e9f4a5493d13ea9969e.jpg)  
Figure 14: Training resuming with ByteCheckpoint in real production run on 2080 H800 GPUs for several days. Color changes indicate training resuming.

Dataloader stragglers. By analyzing the performance visualization results from our monitoring tools (Sec. 5.3), we identified prolonged uploading time for dataloader checkpoint files. To support dataloader state resharding, ByteCheckpoint divides the states of a dataloader into multiple parts (e.g., 6 parts for the tGPT experiments in Sec. 6.1) and stores them as individual files. These files can be independently loaded during resharding. However, uploading these small files sequentially leads to low bandwidth utilization, causing performance degradation. In cases like the 7B vision transformer, uploading time of dataloader states can account for 73.16% of total saving time. To fix this issue, we implemented a process pool for concurrent uploads, significantly reducing saving time.

HDFS metadata bottleneck. Through monitoring, we identified several bottlenecks related to HDFS. Despite applying the parallel optimization techniques for single-file uploads described in Sec. 4.3, the actual HDFS upload performance fell short of our expectations. A detailed profiling revealed that the metadata concatenation operation in the HDFS NameNode was performed serially, making it a significant performance bottleneck when large volumes of checkpoint files were generated. We mitigated this issue by enabling parallel execution of the concatenation operation. Another issue that emerged was related to our initial use of the HDFS SDK. For the convenience of the users, the SDK encapsulates a lot of safeguard logic, leading to unnecessary overheads introduced by checking, creating parent directories, and verifying target files. To address this, we optimized ByteCheckpoint by ensuring directory existence and file uniqueness prior to invoking HDFS APIs, reducing redundant metadata operations and improving performance significantly. By addressing these issues, we reduced the maximum metadata overhead of HDFS write operations for a single checkpoint file from 3s to 150ms.

## 7 Conclusion

This paper presents the design, implementation, and deployment of ByteCheckpoint, a production-grade checkpointing system built for LFM development. ByteCheckpoint advocates a unified architecture for checkpoint representation and workflow, enables efficient load-time resharding and supports multiple training frameworks and storage backends. It enables full-stack I/O performance and scalability optimizations and incorporates efficient performance monitoring and analysis tools for LFM development at scale. Compared to state-ofthe-art baselines [52,58], ByteCheckpoint reduces checkpoint stalls by up to 161.50× and shortens end-to-end checkpointing completion time by up to 9.96×. Additionally, the loading (resharding) procedure is optimized to be 3.88× faster on average. We believe our system not only provides valuable practical experience to those building checkpointing systems for real-world LFM development but also offers deep insights for future research in the community.

## 8 Acknowledgments

We would like to thank our shepherd Ayush Goel and the anonymous reviewers for their constructive feedback. We thank Juncai Liu and Xiang Li for their efforts in facilitating our large-scale experiments. We thank Shibiao Nong, Shuaishuai Cao, Wei Jia, Jingzhe Tang, Jun Wang, Xi Wang, Sa Wang, and other contributors for refining our system and extending its functionalities. We thank Liyang Zhao and the HDFS team of ByteDance for their support. This work was supported in part by a ByteDance Research Collaboration Project, and grants from Hong Kong RGC under the contracts HKU 17204423 and C7004-22G (CRF).

## References

[1] HDFS Federation Solution: NameNodeProxy. https: //github.com/bytedance/nnproxy, 2016.

[2] Safetensors. https://huggingface.co/docs/ safetensors/index, 2024.

[3] TensorStore. https://google.github.io/ tensorstore/, 2024.

[4] Zarr. https://zarr.dev/, 2024.

[5] Josh Achiam, Steven Adler, Sandhini Agarwal, Lama Ahmad, Ilge Akkaya, Florencia Leoni Aleman, Diogo Almeida, Janko Altenschmidt, Sam Altman, Shyamal Anadkat, et al. GPT-4 technical report. arXiv preprint arXiv:2303.08774, 2023.

[6] Wei An, Xiao Bi, Guanting Chen, Shanhuang Chen, Chengqi Deng, Honghui Ding, Kai Dong, Qiushi Du, Wenjun Gao, Kang Guan, et al. Fire-Flyer AI-HPC: A cost-effective software-hardware co-design for deep learning. arXiv preprint arXiv:2408.14158, 2024.

[7] Sanjith Athlur, Nitika Saran, Muthian Sivathanu, Ramachandran Ramjee, and Nipun Kwatra. Varuna: scalable, low-cost training of massive deep learning models. In Proceedings of the Seventeenth European Conference on Computer Systems, pages 472–487, 2022.

[8] Jimmy Lei Ba, Jamie Ryan Kiros, and Geoffrey E Hinton. Layer normalization. arXiv preprint arXiv:1607.06450, 2016.

[9] Tom Brown, Benjamin Mann, Nick Ryder, Melanie Subbiah, Jared D Kaplan, Prafulla Dhariwal, Arvind Neelakantan, Pranav Shyam, Girish Sastry, Amanda Askell, et al. Language models are few-shot learners. Advances in Neural Information Processing Systems, 33:1877– 1901, 2020.

[10] Trishul Chilimbi, Yutaka Suzue, Johnson Apacible, and Karthik Kalyanaraman. Project adam: Building an efficient and scalable deep learning training system. In 11th USENIX Symposium on Operating Systems Design and Implementation (OSDI 14), pages 571–582, 2014.

[11] et al. DeepSeek-AI. Deepseek-v2: A strong, economical, and efficient mixture-of-experts language model, 2024.

[12] Jiangfei Duan, Ziang Song, Xupeng Miao, Xiaoli Xi, Dahua Lin, Harry Xu, Minjia Zhang, and Zhihao Jia. Parcae: Proactive,{Liveput-Optimized}{DNN} training on preemptible instances. In 21st USENIX Symposium on Networked Systems Design and Implementation (NSDI 24), pages 1121–1139, 2024.

[13] Abhimanyu Dubey, Abhinav Jauhri, Abhinav Pandey, Abhishek Kadian, Ahmad Al-Dahle, Aiesha Letman, Akhil Mathur, Alan Schelten, Amy Yang, Angela Fan, et al. The Llama 3 herd of models. arXiv preprint arXiv:2407.21783, 2024.

[14] Assaf Eisenman, Kiran Kumar Matam, Steven Ingram, Dheevatsa Mudigere, Raghuraman Krishnamoorthi, Krishnakumar Nair, Misha Smelyanskiy, and Murali Annavaram. Check-N-Run: A checkpointing system for training deep learning recommendation models. In 19th USENIX Symposium on Networked Systems Design and Implementation (NSDI 22), pages 929–943, 2022.

[15] Apache Software Foundation. Hadoop Distributed File System. https://hadoop.apache.org/docs/ current/hadoop-project-dist/hadoop-hdfs/ HdfsDesign.html, 2024.

[16] Yao Fu, Leyang Xue, Yeqi Huang, Andrei-Octavian Brabete, Dmitrii Ustiugov, Yuvraj Patel, and Luo Mai. {ServerlessLLM}:{Low-Latency} serverless inference for large language models. In 18th USENIX Symposium on Operating Systems Design and Implementation (OSDI 24), pages 135–153, 2024.

[17] gRPC Team. grpc: A high performance, open source universal rpc framework get started! https://grpc. io/, 2024.

[18] Daya Guo, Dejian Yang, Haowei Zhang, Junxiao Song, Ruoyu Zhang, Runxin Xu, Qihao Zhu, Shirong Ma, Peiyi Wang, Xiao Bi, et al. Deepseek-r1: Incentivizing reasoning capability in llms via reinforcement learning. arXiv preprint arXiv:2501.12948, 2025.

[19] Tanmaey Gupta, Sanjeev Krishnan, Rituraj Kumar, Abhishek Vijeev, Bhargav Gulavani, Nipun Kwatra, Ramachandran Ramjee, and Muthian Sivathanu. Just-In-Time Checkpointing: Low cost error recovery from deep learning training failures. In Proceedings of the Nineteenth European Conference on Computer Systems, pages 1110–1125, 2024.

[20] Tao He, Xue Li, Zhibin Wang, Kun Qian, Jingbo Xu, Wenyuan Yu, and Jingren Zhou. Unicron: Economizing self-healing llm training at scale. arXiv preprint arXiv:2401.00134, 2023.

[21] Frank Herold, Sven Breuner, and Jan Heichler. An introduction to BeeGFS. ThinkParQ, Kaiserslautern, Germany, Tech. Rep, 2014.

[22] Qinghao Hu, Zhisheng Ye, Zerui Wang, Guoteng Wang, Meng Zhang, Qiaoling Chen, Peng Sun, Dahua Lin, Xiaolin Wang, Yingwei Luo, et al. Characterization of large language model development in the datacenter.

In 21st USENIX Symposium on Networked Systems Design and Implementation (NSDI 24), pages 709–729, 2024.

[23] Drew A Hudson and Christopher D Manning. GQA: A new dataset for real-world visual reasoning and compositional question answering. In Proceedings of the IEEE/CVF conference on computer vision and pattern recognition, pages 6700–6709, 2019.

[24] Insu Jang, Zhenning Yang, Zhen Zhang, Xin Jin, and Mosharaf Chowdhury. Oobleck: Resilient distributed training of large models using pipeline templates. In Proceedings of the 29th Symposium on Operating Systems Principles, pages 382–395, 2023.

[25] Ziheng Jiang, Haibin Lin, Yinmin Zhong, Qi Huang, Yangrui Chen, Zhi Zhang, Yanghua Peng, Xiang Li, Cong Xie, Shibiao Nong, et al. MegaScale: Scaling large language model training to more than 10,000 GPUs. In 21st USENIX Symposium on Networked Systems Design and Implementation (NSDI 24), pages 745–760, 2024.

[26] Diederik P Kingma and Jimmy Ba. Adam: A method for stochastic optimization. arXiv preprint arXiv:1412.6980, 2014.

[27] Apostolos Kokolis, Michael Kuchnik, John Hoffman, Adithya Kumar, Parth Malani, Faye Ma, Zachary De-Vito, Shubho Sengupta, Kalyan Saladi, and Carole-Jean Wu. Revisiting reliability in large-scale machine learning research clusters. arXiv preprint arXiv:2410.21680, 2024.

[28] Vijay Anand Korthikanti, Jared Casper, Sangkug Lym, Lawrence McAfee, Michael Andersch, Mohammad Shoeybi, and Bryan Catanzaro. Reducing activation recomputation in large transformer models. Proceedings of Machine Learning and Systems, 5:341–353, 2023.

[29] Jiamin Li, Hong Xu, Yibo Zhu, Zherui Liu, Chuanxiong Guo, and Cong Wang. Lyra: Elastic scheduling for deep learning clusters. In Proceedings of the Eighteenth European Conference on Computer Systems, pages 835–850, 2023.

[30] Mingzhen Li, Wencong Xiao, Hailong Yang, Biao Sun, Hanyu Zhao, Shiru Ren, Zhongzhi Luan, Xianyan Jia, Yi Liu, Yong Li, et al. Easyscale: Elastic training with consistent accuracy and improved utilization on gpus. In Proceedings of the International Conference for High Performance Computing, Networking, Storage and Analysis, pages 1–14, 2023.

[31] Shen Li, Yanli Zhao, Rohan Varma, Omkar Salpekar, Pieter Noordhuis, Teng Li, Adam Paszke, Jeff Smith,

Brian Vaughan, Pritam Damania, et al. Pytorch distributed: Experiences on accelerating data parallel training. arXiv preprint arXiv:2006.15704, 2020.

[32] Xinyu Lian, Sam Ade Jacobs, Lev Kurilenko, Masahiro Tanaka, Stas Bekman, Olatunji Ruwase, and Minjia Zhang. Universal checkpointing: Efficient and flexible checkpointing for large scale distributed training. arXiv preprint arXiv:2406.18820, 2024.

[33] Aixin Liu, Bei Feng, Bing Xue, Bingxuan Wang, Bochao Wu, Chengda Lu, Chenggang Zhao, Chengqi Deng, Chenyu Zhang, Chong Ruan, et al. Deepseek-v3 technical report. arXiv preprint arXiv:2412.19437, 2024.

[34] Avinash Maurya, Robert Underwood, M Mustafa Rafique, Franck Cappello, and Bogdan Nicolae. DataStates-LLM: Lazy asynchronous checkpointing for large language models. arXiv preprint arXiv:2406.10707, 2024.

[35] Jayashree Mohan, Amar Phanishayee, and Vijay Chidambaram. CheckFreq: Frequent, fine-Grained DNN checkpointing. In 19th USENIX Conference on File and Storage Technologies (FAST 21), pages 203–216, 2021.

[36] Deepak Narayanan, Mohammad Shoeybi, Jared Casper, Patrick LeGresley, Mostofa Patwary, Vijay Korthikanti, Dmitri Vainbrand, Prethvi Kashinkunti, Julie Bernauer, Bryan Catanzaro, et al. Efficient large-scale language model training on gpu clusters using Megatron-LM. In Proceedings of the International Conference for High Performance Computing, Networking, Storage and Analysis, pages 1–15, 2021.

[37] Bogdan Nicolae, Jiali Li, Justin M Wozniak, George Bosilca, Matthieu Dorier, and Franck Cappello. Deepfreeze: Towards scalable asynchronous checkpointing of deep learning models. In 2020 20th IEEE/ACM International Symposium on Cluster, Cloud and Internet Computing (CCGRID), pages 172– 181. IEEE, 2020.

[38] Long Ouyang, Jeffrey Wu, Xu Jiang, Diogo Almeida, Carroll Wainwright, Pamela Mishkin, Chong Zhang, Sandhini Agarwal, Katarina Slama, Alex Ray, et al. Training language models to follow instructions with human feedback. Advances in neural information processing systems, 35:27730–27744, 2022.

[39] Satadru Pan, Theano Stavrinos, Yunqiao Zhang, Atul Sikaria, Pavel Zakharov, Abhinav Sharma, Mike Shuey, Richard Wareing, Monika Gangapuram, Guanglei Cao, et al. Facebook’s tectonic filesystem: Efficiency from exascale. In 19th USENIX Conference on File and Storage Technologies (FAST 21), pages 217–231, 2021.

[40] William Peebles and Saining Xie. Scalable diffusion models with transformers. In Proceedings of the IEEE/CVF International Conference on Computer Vision, pages 4195–4205, 2023.

[41] Rafael Rafailov, Archit Sharma, Eric Mitchell, Christopher D Manning, Stefano Ermon, and Chelsea Finn. Direct preference optimization: Your language model is secretly a reward model. Advances in Neural Information Processing Systems, 36, 2024.

[42] Samyam Rajbhandari, Jeff Rasley, Olatunji Ruwase, and Yuxiong He. ZERO: Memory optimizations toward training trillion parameter models. In SC20: International Conference for High Performance Computing, Networking, Storage and Analysis, pages 1–16. IEEE, 2020.

[43] Machel Reid, Nikolay Savinov, Denis Teplyashin, Dmitry Lepikhin, Timothy Lillicrap, Jean-baptiste Alayrac, Radu Soricut, Angeliki Lazaridou, Orhan Firat, Julian Schrittwieser, et al. Gemini 1.5: Unlocking multimodal understanding across millions of tokens of context. arXiv preprint arXiv:2403.05530, 2024.

[44] Robin Rombach, Andreas Blattmann, Dominik Lorenz, Patrick Esser, and Björn Ommer. High-resolution image synthesis with latent diffusion models. In Proceedings of the IEEE/CVF conference on computer vision and pattern recognition, pages 10684–10695, 2022.

[45] John Schulman, Filip Wolski, Prafulla Dhariwal, Alec Radford, and Oleg Klimov. Proximal policy optimization algorithms. arXiv preprint arXiv:1707.06347, 2017.

[46] Guangming Sheng, Chi Zhang, Zilingfeng Ye, Xibin Wu, Wang Zhang, Ru Zhang, Yanghua Peng, Haibin Lin, and Chuan Wu. Hybridflow: A flexible and efficient rlhf framework. arXiv preprint arXiv:2409.19256, 2024.

[47] Mohammad Shoeybi, Mostofa Patwary, Raul Puri, Patrick LeGresley, Jared Casper, and Bryan Catanzaro. Megatron-LM: Training multi-billion parameter language models using model parallelism. arXiv preprint arXiv:1909.08053, 2019.

[48] Konstantin V. Shvachko. HDFS Scalability: The limits to growth. USENIX Magazine, 35, 2010.

[49] Character AI Team. Character.ai. https://character. ai/, 2024.

[50] DeepSeek Team. Fire-flyer file system. https:// github.com/deepseek-ai/3FS, 2025.

[51] Github Team. The world’s most widely adopted ai developer tool. https://github.com/features/ copilot/, 2024.

[52] Megatron Team. Dist checkpointing package. https://docs.nvidia.com/megatron-core/ developer-guide/latest/api-guide/dist\_ checkpointing.html, 2024.

[53] Midjourney Team. Midjourney. https://www. midjourney.com/home, 2023.

[54] NVIDIA NCCL Team. Nvidia collective communications library (nccl). https://developer.nvidia. com/nccl, 2024.

[55] OpenAI Team. Creating video from text. https:// openai.com/index/sora/, 2024.

[56] OpenAI Team. Introducing ChatGPT. https:// openai.com/index/chatgpt/, 2024.

[57] OpenAI Team. Introducing OpenAI o1. https:// openai.com/o1/, 2024.

[58] PyTorch Team. Getting started with Distributed Checkpoint (DCP). https://pytorch.org/tutorials/ recipes/distributed\_checkpoint\_recipe.html, 2023.

[59] Suno Team. Bark is a transformer-based text-toaudio model created by suno. https://github.com/ suno-ai/bark, 2023.

[60] Zarr Team. Zarr: chunked, compressed, n-dimensional arrays. https://zarr.dev/, 2024.

[61] John Thorpe, Pengzhan Zhao, Jonathan Eyolfson, Yifan Qiao, Zhihao Jia, Minjia Zhang, Ravi Netravali, and Guoqing Harry Xu. Bamboo: Making preemptible instances resilient for affordable training of large DNNs. In 20th USENIX Symposium on Networked Systems Design and Implementation (NSDI 23), pages 497–513, Boston, MA, April 2023. USENIX Association.

[62] A Vaswani. Attention is all you need. Advances in Neural Information Processing Systems, 2017.

[63] veScale Team. veScale: A PyTorch Native LLM Training Framework. https://github.com/volcengine/ veScale, 2024.

[64] Marcel Wagenländer, Guo Li, Bo Zhao, Luo Mai, and Peter Pietzuch. Tenplex: Dynamic parallelism for deep learning using parallelizable tensor collections. In Proceedings of the ACM SIGOPS 30th Symposium on Operating Systems Principles, pages 195–210, 2024.

[65] Yuxin Wang, Shaohuai Shi, Xin He, Zhenheng Tang, Xinglin Pan, Yang Zheng, Xiaoyu Wu, Amelie Chi Zhou, Bingsheng He, and Xiaowen Chu. Reliable and efficient in-memory fault tolerance of large language model pretraining. arXiv preprint arXiv:2310.12670, 2023.

[66] Zhuang Wang, Zhen Jia, Shuai Zheng, Zhen Zhang, Xinwei Fu, TS Eugene Ng, and Yida Wang. Gemini: Fast failure recovery in distributed training with in-memory checkpoints. In Proceedings of the 29th Symposium on Operating Systems Principles, pages 364–381, 2023.

[67] Jason Wei, Maarten Bosma, Vincent Y Zhao, Kelvin Guu, Adams Wei Yu, Brian Lester, Nan Du, Andrew M Dai, and Quoc V Le. Finetuned language models are zero-shot learners. arXiv preprint arXiv:2109.01652, 2021.

[68] Wencong Xiao, Shiru Ren, Yong Li, Yang Zhang, Pengyang Hou, Zhi Li, Yihui Feng, Wei Lin, and Yangqing Jia. {AntMan}: Dynamic scaling on {GPU} clusters for deep learning. In 14th USENIX Symposium on Operating Systems Design and Implementation (OSDI 20), pages 533–548, 2020.

[69] Aohan Zeng, Xiao Liu, Zhengxiao Du, Zihan Wang, Hanyu Lai, Ming Ding, Zhuoyi Yang, Yifan Xu, Wendi Zheng, Xiao Xia, et al. GLM-130b: An open bilingual pre-trained model. arXiv preprint arXiv:2210.02414, 2022.

[70] Chi Zhang, Guangming Sheng, Siyao Liu, Jiahao Li, Ziyuan Feng, Zherui Liu, Xin Liu, Xiaoying Jia, Yanghua Peng, Haibin Lin, et al. A framework for training large language models for code generation via proximal policy optimization.

[71] Susan Zhang, Stephen Roller, Naman Goyal, Mikel Artetxe, Moya Chen, Shuohui Chen, Christopher Dewan, Mona Diab, Xian Li, Xi Victoria Lin, et al. OPT: Open pre-trained transformer language models. arXiv preprint arXiv:2205.01068, 2022.

[72] Juntao Zhao, Borui Wan, Yanghua Peng, Haibin Lin, Yibo Zhu, and Chuan Wu. QSync: Quantizationminimized synchronous distributed training across hybrid devices. arXiv preprint arXiv:2407.02327, 2024.

[73] Yanli Zhao, Andrew Gu, Rohan Varma, Liang Luo, Chien-Chin Huang, Min Xu, Less Wright, Hamid Shojanazeri, Myle Ott, Sam Shleifer, et al. Pytorch FSDP: Experiences on scaling fully sharded data parallel. arXiv preprint arXiv:2304.11277, 2023.

[74] Yuchen Zhong, Guangming Sheng, Juncheng Liu, Jinhui Yuan, and Chuan Wu. Swift: Expedited failure recovery for large-scale dnn training. In Proceedings of the 28th ACM SIGPLAN Annual Symposium on Principles and Practice of Parallel Programming, pages 447–449, 2023.

[75] Qihao Zhu, Daya Guo, Zhihong Shao, Dejian Yang, Peiyi Wang, Runxin Xu, Y Wu, Yukun Li, Huazuo Gao,

Shirong Ma, et al. DeepSeek-Coder-V2: Breaking the Barrier of Closed-Source Models in Code Intelligence. arXiv preprint arXiv:2406.11931, 2024.

![](images/628e896452d50a5053ac99a16ff58ae7dd414a91d5e96e8150e61159a9eb25e7.jpg)  
Figure 15: Examples of running offline scripts for checkpoint resharding.

## A More Background on Maintaining Resharding Scripts

Examples of offline resharding with customized scripts are given in Fig. 15. Customizing offline scripts is labor-intensive. For GPU state resharding, the offline scripts must cover all different components in the LFM and its optimizer and cater to the diverse behavior of each component under different parallelism strategies. For example, with Tensor Parallelism (TP), GEMM operators in attention and MLP blocks are sharded along different dimensions, while other operators like LayerNorm [8] are replicated across GPUs. When hybrid 3D parallelism [36] is adopted, TP-sharded tensors of one layer (module) in the distributed optimizer are first flattened and then merged before being sharded according to the designated Data Parallelism (DP) degree. Offline scripts must implement resharding logic that is tightly coupled with combinations of model (optimizer) components and parallelism strategies. Additionally, special algorithmic optimization techniques such as GQA [23] and MLA [75] change the tensor layout of certain operators (e.g., the query-key-value projection GEMM operator in the attention block), necessitating corresponding resharding support. To handle various cases in our production environment, our largest script even includes 3193 lines of Python code. This complexity results in significant engineering efforts for both development and maintenance.

## B Efficient Integrity Guarantee

A complete checkpoint consists of multiple files stored by different workers. The failure of any single worker can corrupt the entire checkpoint. To prevent such issues, a barrier mechanism is essential to achieve atomic save/load operations among all training workers.

Checkpointing modules in training frameworks like Megatron-LM [47] rely on the barrier function in torch.distributed to perform integrity checks. This ap proach synchronizes training workers to ensure that all checkpoint saving/loading operations are finished. We observed that when scaling training to involving approximately 10,000 GPUs, this behavior results in stalls of about 20 seconds each time. To address this inefficiency, we re-implement the barrier function using the aforementioned method (gRPC with tree-based communication topology) and conduct the integrity checks asynchronously, effectively eliminating the blocking time. We also incorporate upload/download retry mechanisms in ByteCheckpoint’s I/O workers and integrate failure logging, which records the exact stage of failure within the checkpoint saving/loading pipelines in workers who fail to complete checkpointing tasks.

## C Average ETTR Calculation

Failures that happened during training introduce progress loss and the last checkpoint loading overhead. Assume failures are evenly distributed within one checkpoint interval [66], the best case is that a failure occurs just after the completion of a checkpoint end-to-end saving procedure whereas the worst case is just before that. Given the per iteration training time $T _ { i t e r } ,$ checkpoint interval $N ,$ , end-to-end checkpoint saving time $T _ { s a \nu e }$ and loading (resharding) time $T _ { l o a d }$ , we derive the average wasted time $T _ { w a s t e d }$ as:

$$
T _ { w a s t e d } = T _ { s a \nu e } + T _ { l o a d } + \frac { N \cdot T _ { i t e r } } { 2 }\tag{1}
$$

Therefore, the average ETTR is:

$$
E T T R = 1 - \frac { T _ { w a s t e d } } { T _ { s a \nu e } + T _ { l o a d } + N \cdot T _ { i t e r } }\tag{2}
$$

The end-to-end ETTR results presented in Table 4 are averaged across standard loading and resharding settings.

## D Checkpointing Overhead Breakdown

We break down the end-to-end checkpoint saving time $\mathbf { ( T _ { s a v e } ) }$ for rank 0 by dividing it into several phases and investigating the overhead of each part. The results are depicted in Table 9, Plan refers to the overhead when using the plan and metadata cache for subsequent checkpointing operations. Costs of other phases are averaged over various checkpointing steps. We find that the communication overhead of planning increases as training scales up, leading to significant stalls. Thanks to the caching strategy (Sec. 4.1), it becomes a one-time expense for each (resumed) training session. In addition, the adoption of the pinned memory CPU pool renders the blocking time of D2H almost negligible, while our asynchronous engine pipeline overlaps the execution time of serialization, shared memory dumping, and HDFS uploading, diminishing the end-to-end time. Furthermore, the load-balancing mechanism exploits the capabilities for parallel uploading within each DP group and achieves more performance gains at larger training scales (e.g., the uploading speed of model states with 4800 GPUs is 3.03× faster than that with 2400 GPUs).

Table 9: Detailed overhead breakdown of the checkpoint saving procedure for rank 0.
<table><tr><td>Model and Framework</td><td>Source #GPUs</td><td>State</td><td> $\mathbf { T _ { P l a n } ^ { F i r s t } }$  (s)</td><td> $\mathbf { T } _ { \mathbf { P l a n } } ^ { \mathbf { C a c h e } }$  (s)</td><td> $\mathbf { T _ { D 2 H } } \left( \mathbf { s } \right)$ </td><td> $\mathbf { T _ { S e r i a l i z e } } \left( \mathbf { s } \right)$ </td><td> $\mathbf { T _ { D u m p } } \left( \mathbf { s } \right)$ </td><td> $\mathbf { T _ { U p l o a d } } \left( \mathbf { s } \right)$ </td></tr><tr><td rowspan="3">vDiT 4B</td><td rowspan="3">32</td><td>Model</td><td>0.05</td><td>0.00</td><td>0.15</td><td>0.52</td><td>0.50</td><td>11.04</td></tr><tr><td>Optimizer</td><td>0.65</td><td>0.00</td><td>0.37</td><td>0.93</td><td>1.03</td><td>14.60</td></tr><tr><td>Model</td><td>0.35</td><td>0.00</td><td>0.06</td><td>0.29</td><td>0.12</td><td>10.57</td></tr><tr><td>FSDP</td><td>128</td><td>Optimizer</td><td>0.89</td><td>0.00</td><td>0.06</td><td>0.29</td><td>0.26</td><td>9.85</td></tr><tr><td rowspan="2">tGPT 70B</td><td>2400</td><td>Model</td><td>8.39</td><td>0.00</td><td>0.08</td><td>1.93</td><td>0.48</td><td>6.67</td></tr><tr><td></td><td>Optimizer</td><td>5.02</td><td>0.00</td><td>0.17</td><td>2.00</td><td>2.23</td><td>2.30</td></tr><tr><td rowspan="2">Megatron-LM</td><td>4800</td><td>Model</td><td>17.09</td><td>0.00</td><td>0.08</td><td>1.95</td><td>0.47</td><td>2.20</td></tr><tr><td></td><td>Optimizer</td><td>6.46</td><td>0.00</td><td>0.03</td><td>1.69</td><td>0.35</td><td>1.67</td></tr></table>

![](images/49c169b53363832d68e40ca3ce8c91333358d0ee1de231039a7dcb3acabc9886.jpg)

![](images/828f70e9d0277e6d5b7a508979fa0928d50504b629fe21440722df726263bf81.jpg)  
(a) DP resharding from TP=1, (b) Hybrid resharding from TP=1, DP=4, PP=4 to TP=1, DP=8, DP=4, PP=4 to TP=2, DP=8, PP=4. PP=2.

Figure 16: Resharding correctness verification.  
![](images/bf2464aaaf7d444acc961d3a0ebe35e374329747d0e129b9b448bb05d7fa04b2.jpg)  
Figure 17: The normalized sample length curves of the dataloader with multiple training restarts.

## E More Resharding Correctness Experiments

The normalized loss curves for DP and hybrid resharding correctness are shown in Fig. 16. In the case of DP and hybrid resharding, since we also increase the global batch size, the loss curve after resharding declines more rapidly.

We further show that ByteCheckpoint can achieve bit-wise correct resuming for dataloader states. Since the RNG state is fixed, correct resumptions should yield the same data sampling trajectory. Therefore, we use the normalized data sample length curve (Fig. 17) for evaluation. As highlighted, the normalized data sample length before and after restarts is identical.

## F Related Work

Checkpointing frameworks. Some industrial initiatives focus on developing checkpointing systems for deep learning. Prior to DCP [58], PyTorch provided torch.save and torch.load APIs for local checkpoint management, without native resharding support. DCP [58] introduced resharding capabilities for FSDP but lacks support for parallelism strategies such as TP and PP. DeepSpeed-UCP [32] provides a unified format for DeepSpeed checkpoints and offers resharding capabilities through offline scripts. Megatron MCP [52] builds upon the workflow of DCP [58] and extends storage options to formats like Zarr [60]. All these frameworks provide limited support for various parallelism strategies and training frameworks, and their I/O performance does not scale well in large-scale training.

Checkpointing optimizations. Several works [10, 37] investigated reducing checkpointing costs from different perspectives. Check-N-Run [14], designed for recommendation models, employs differential checkpointing to store only the modified portions of the model, alongside quantization to reduce checkpoint size. CheckFreq [35] pipelines snapshot and save operations with computation to minimize checkpoint stalls and introduces an online algorithm for tuning checkpoint frequency to further lower costs. Gemini [66] advocates for in-memory checkpointing with inter-machine backup for fast recovery, interleaving checkpoint communication with training traffic to enable frequent checkpoints per iteration. JIT-Checkpointing [19] adopts just-in-time checkpointing for low-cost error recovery. In industrial use cases, it is crucial to store checkpoints in separate persistent storage for various tasks such as auto-evaluation [22], hyper-parameter tuning, and model debugging. ServerlessLLM [16] focuses on the demand for loading optimizations which is critical in serverless inference scenarios. It proposes a chunk-based, multi-tier loading pipeline to accelerate checkpoint loading. Unlike existing solutions, ByteCheckpoint champions both optimized I/O performance and flexible load-time checkpoint resharding, supporting general LFM development.

Checkpoint representation. PyTorch’s torch.save/load functionality relies on pickle for serialization and deserialization. This format lacks crucial tensor shard metadata, such as global shape information, precluding automatic resharding. DCP [58] addresses this limitation by introducing a disaggregated format that separates metadata from tensor data. This metadata, which includes global shape and offset details, enables automatic resharding in DCP. Tenplex [64] introduces Parallelizable Tensor Collection (PTC) to flexibly represent and transform tensor states across diverse parallelism configurations. To build a PyTorch-native checkpointing system, ByteCheckpoint adopts the representation of DCP and incorporates necessary adaptations to handle irregular tensor sharding. Array-based storage systems like Zarr [4] and TensorStore [3] allow tensors to be saved as individual arrays, supporting concurrent reads and writes. MCP [52] supports distributed checkpointing using the Zarr format. For secure and efficient tensor storage, Safetensors [2] is a file format for saving tensors safely and loading them efficiently. To improve compatibility with the Hugging Face open-source ecosystem, ByteCheckpoint incorporates functionality to export checkpoints in the Safetensors format.

Storage systems for LFM. Large-scale checkpointing requires robust storage systems. The LLaMA 3.1 report [13] highlights Tectonic [39], Meta’s general-purpose file system, as the backbone for storing checkpoints during pre-training. One of the key challenges for this system is managing highfrequency checkpoint writes. Similarly, FireFlyer [6], the AI-HPC system developed by DeepSeek [11, 18, 33] for LFM training, utilizes the custom-built 3FS Distributed File System [50], which is akin to other parallel file systems like BeeGFS [21], to manage checkpoint storage.

Elastic training systems. Some orthogonal efforts are devoted to enhancing the elasticity of DL training jobs [7, 12, 24, 30, 61, 74]. For instance, Varuna introduces job morphing to reconfigure training jobs in both pipeline and data parallelism degrees, without changing the hyper-parameters. Bamboo [61] leverages cross-stage redundant computations into the pipeline for elastic training on spot instances. Oobleck [24] implements a pipeline instantiation mechanism via predefined templates to tolerate concurrent failures in different pipelines. These works are limited to specific parallelism strategies (e.g., DP without ZeRO), while ByteCheckpoint does not assume any specific parallelism, supporting real-world production. The flexibility of elastic training systems can be significantly enhanced by adopting our checkpoint representation for training state management.