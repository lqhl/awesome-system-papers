の

USENIX

THE ADVANCED COMPUTING SYSTEMS ASSOCIATION

# Ava: Towards Agentic Video Analytics with Vision Language Models

Yuxuan Yan, Zhejiang University; Shiqi Jiang, Microsoft Research;   
Ting Cao, Tsinghua University; Yifan Yang, Microsoft Research; Qianqian Yang and   
Yuanchao Shu, Zhejiang University; Yuqing Yang and Lili Qiu, Microsoft Research https://www.usenix.org/conference/nsdi26/presentation/yan

# This paper is included in the Proceedings of the 23rd USENIX Symposium on Networked Systems Design and Implementation.

May 4–6, 2026 • Renton, WA, USA

ISBN 978-1-939133-54-0

Open access to the Proceedings of the 23rd USENIX Symposium on Networked Systems Design and Implementation is sponsored by

# AVA: Towards Agentic Video Analytics with Vision Language Models

Yuxuan Yan<sup>1</sup>, Shiqi Jiang<sup>2,†</sup>, Ting Cao<sup>3</sup>, Yifan Yang<sup>2</sup>, Qianqian Yang<sup>1</sup> Yuanchao Shu<sup>1,†</sup> , Yuqing Yang<sup>2</sup>, Lili Qiu<sup>2</sup> <sup>1</sup>Zhejiang University <sup>2</sup>Microsoft Research <sup>3</sup>Tsinghua University

## Abstract

AI-driven video analytics has become increasingly important across diverse domains. However, existing systems are often constrained to specific, predefined tasks, limiting their adaptability in open-ended analytical scenarios. The recent emergence of Vision Language Models (VLMs) as transformative technologies offers significant potential for enabling open-ended video understanding, reasoning, and analytics. Nevertheless, their limited context windows present challenges when processing ultra-long video content, which is prevalent in real-world applications. To address this, we introduce AVA, a VLM-powered system designed for open-ended, advanced video analytics. AVA incorporates two key innovations: (1) the near real-time construction of Event Knowledge Graphs (EKGs) for efficient indexing of long or continuous video streams, and (2) an agentic retrieval-generation mechanism that leverages EKGs to handle complex and diverse queries. Comprehensive evaluations on public benchmarks, LVBench and VideoMME-Long, demonstrate that AVA achieves state-of-the-art performance, attaining 62.3% and 64.1% accuracy, respectively, significantly surpassing existing VLM and video Retrieval-Augmented Generation (RAG) systems. Furthermore, to evaluate video analytics in ultra-long and open-world video scenarios, we introduce a new benchmark, AVA-100. This benchmark comprises 8 videos, each exceeding 10 hours in duration, along with 120 manually annotated, diverse, and complex question-answer pairs. On AVA-100, AVA achieves top-tier performance with an accuracy of 75.8%.

The source code of AVA is available at https://github. com/I-ESC/Project-Ava. AVA-100 benchmark could be accessed at https://huggingface.co/datasets/iesc/ Ava-100.

## 1 Introduction

Video analytics [7,20,21,30] has emerged as a transformative technology across a wide array of domains, such as environment monitoring, intelligent transportation systems, industrial automation, and retail monitoring. By leveraging the capabilities of deep learning (DL) models, video analytics systems are able to extract patterns, derive meaningful insights, and generate actionable information from video data, thereby facilitating more efficient and precise monitoring, detection, and response to events. The desired features of video analytics systems necessitate a variety of capabilities. As shown in Fig. 1, We categorize the intelligence levels of both current and prospective video analytics systems into five tiers, designated as L1 through L5:

![](images/019e3c3dd97315518af8017a005bf02dcf0a133dd4e1cb5839ca01eb8884062d.jpg)  
Figure 1: Intelligence levels of video analytics systems.

L1 systems for specific classification, segmentation, and detection using models e.g., ResNet [17] and EfficientDet [38] to extract spatial information from video data, including object classes and bounding boxes, etc [7, 20, 21].

L2 systems go beyond spatial information extraction by enabling causal event detection and analytics, i.e., identifying short-term events. They use models like C3D [41] and ActionFormer [49] to detect and localize events (e.g., actions, activities, anomalies) through spatiotemporal modeling.

L3 systems advance beyond L2’s spatiotemporal detection by integrating neural language processing (NLP) capabilities. Leveraging models such as CLIPBERT [23], these systems are able to interpret and respond to natural language queries e.g., "What animals appeared in the videos?" rather than simply detecting (manually) predefined events. Although query handling remains confined to specific domains, L3 systems significantly enhance user interaction and accessibility in video analytics.

Despite significant advancements, current video analytics systems [7,20,21,27,31,37,51,52] primarily focus on L1 to L3 levels. These systems are designed for closed-end analytics, relying on specialized models for specific tasks, which limits their flexibility and adaptability. Consequently, we envision L4 and L5 systems to enable open-end analytics.

L4 systems represent a significant leap forward by enabling open-ended video comprehension, reasoning, and analytics. These systems support general-purpose video analytics, effectively processing natural language queries and generating contextually appropriate responses, while also facilitating complex, long-term spatiotemporal reasoning. For instance, L4 systems can address inquiries such as: "What abnormal events occurred in the past ten hours?", "What caused the per son to fall?", or "How did the animals behave after appearing on camera?"

L5 systems advance beyond L4 by autonomously integrating external public and domain-specific knowledge sources to uncover both explicit and implicit relationships between video content and broader world knowledge. This capability fulfills the ultimate objective of video analytics: deriving profound insights and delivering actionable, automated solutions.

In this paper, we delve into the development of L4 video analytics systems, leveraging the transformative potential of vision language models (VLMs). By combining vision and language understanding, VLMs enable generalized visual detection and advanced video comprehension, including causal reasoning, key information retrieval, and human-interpretable explanations. The integration of perception, reasoning, and interaction makes VLMs highly adaptable, positioning them as a key foundation for L4 systems.

However, integrating VLMs into video analytics poses significant challenges, primarily due to the limited context window of current VLMs compared to the extensive duration of video sources in typical video analytics scenarios. While L1 to L3 systems handle spatial and short-term causal event detection by processing frames independently or within small sliding windows (e.g., a few seconds), L4 systems require collective analysis of related frames for long-term causal detection, summarization, and reasoning. Current VLMs, like QwenVL [42], can process up to 768 frames, covering minutes or hours of video. However, video analytics often involves much longer sources, spanning hundreds of hours or continuous streams, far beyond the capabilities of existing VLMs.

Recent studies [35,36,44] that attempt to extend the context window of VLMs remain inadequate for processing video sources spanning hundreds of hours. Retrieval-augmented generation (RAG) frameworks [12, 13, 16, 34] aim to address similar limitations by first retrieving relevant frames from massive contents and then generating final answers. However, these approaches still face significant challenges in handling the video modality (as detailed in §7), leading to both reduced analytics accuracy and substantial computational overhead.

In this paper, we present AVA, a system that integrates VLMs into video analytics to enable L4 capabilities. The core innovation of AVA is its efficient indexing mechanism, designed to handle extremely long video sources or unlimited video streams, and by leveraging the index, AVA effectively retrieves relevant information for a given query and generates accurate, robust responses. Specifically, AVA introduces the following key features that distinguish it from existing systems: 1) analyzing extremely long videos, spanning hundreds of hours or even unlimited video streams; 2) supporting near-real-time (e.g., at more than 1 FPS) index construction and analytics; and 3) handling diverse and complex queries including temporal grounding and reasoning, summarization, event and entity understanding, and key information retrieval.

Particularly, AVA introduces two key components: nearreal-time index construction and agentic retrieval and generation. During the index construction phase (§4), we propose event knowledge graphs (EKGs) as an indexing mechanism for video analytics. Unlike traditional knowledge graphs (KGs) used in text-based RAG systems [12,16,34], EKGs represent a flow of insightful events, effectively capturing video dynamics and temporal consistency. Using a small VLM, such as Qwen2.5-VL-7B, AVA extracts information to construct the EKG. To optimize this process, we introduce techniques that enable near-real-time index construction, achieving more than 5 FPS on typical edge servers equipped with 2 4090 GPUs.

In the retrieval and generation phase (§5), AVA employs an agentic search mechanism instead of directly retrieving information from the constructed index. This approach allows AVA to proactively retrieve more relevant information by utilizing contextual hints captured within the EKG, enables AVA to handle complex queries, including summarization and multihop reasoning etc. Furthermore, we introduce techniques to enhance AVA to robustly generate answers based on the retrieved information.

We evaluate AVA on multiple public video understanding benchmarks, including LVBench [43] and VideoMME-Long [14]. These benchmarks collectively comprise approximately 400 videos and 2,500 questions. We compare AVA against a diverse range of baselines, including state-of-the-art (SOTA) VLMs such as GPT-4o [5], Gemini-1.5-pro [39], Phi-4-Multimodal [2], Qwen2.5-VL-7B [42], InternVL2.5-8B [9], and LLaVA-Video-7B [53], as well as typical video-RAG systems such as VideoTree [47], VideoAgent [45], DrVideo [29], and VCA [48]. On both benchmarks, AVA establishes new SOTA performance, achieving 62.3% on LVBench and 64.1% on VideoMME-Long, respectively, significantly surpassing baselines by up to 16.9% and 5.2%.

In addition to the public video understanding benchmarks, we introduce a new benchmark, AVA-100, specifically designed to evaluate L4 video analytics tasks. AVA-100 comprises 8 ultra-long videos, each exceeding 10 hours in duration, and includes a total of 120 manually annotated questions and answers. The videos are carefully curated from typical video analytics scenarios, and the questions cover multiple key categories relevant to video analytics systems. Evaluation results show that AVA achieves significantly better performance on AVA-100 compared to various baselines, with improvements of approximately 20.8%. In summary, we make the following contributions in this paper:

• We propose AVA, the first L4 video analytics system powered by VLMs, to the best of our knowledge.

• AVA introduces near-real-time index construction and agentic retrieval and generation, along with innovative techniques that enable key features for L4 video analytics, including open-ended analytics on extremely long video sources in near-real-time.

• We evaluate AVA on two widely-used video understanding benchmarks, achieving SOTA performance with 62.3% on LVBench and 64.1% on VideoMME-Long.

• Furthermore, we present AVA-100, a benchmark specifically designed for L4 video analytics systems, where AVA demonstrates significant improvements, outperforming baselines by approximately 20.8%.

## 2 Related Work and Motivation

## 2.1 Video Analytics System and VLMs

The field of video analytics has seen significant advancements in recent years [7,19,21,27,31,37,51,52]. Leveraging emerging deep learning models, modern video analytics systems can extract insightful information, such as object locations or counts, from video streams processed on edge or cloud servers.

Existing video analytics systems predominantly support closed-end analytics (L1 to L3 systems as mentioned in §1), often relying on shallow neural networks to extract predefined, task-specific, and constrained information. For instance, Remix [20] leverages fine-tuned EfficientDet [38] to generate bounding boxes for pedestrians. Consequently, the flexibility and adaptability of video analytics systems are fundamentally limited by the inherent constraints of the specific models they employ.

Recently, VLMs like GPT-4o [5], Gemini [39, 40], QwenVL [6, 42] and Phi [2–4], have demonstrated their transformative potential in video analytics tasks. By leveraging the extensive world knowledge embedded in large language models (LLMs), VLMs not only achieve generalized visual grounding but also exhibit advanced video comprehension capabilities, such as zero-shot temporal and spatial reasoning, contextual retrieval, and semantic understanding. More importantly, VLMs enable natural language interaction, allowing users to dynamically query video content. This makes them particularly well-suited for addressing diverse and unstructured open-ended analytics in real-world scenarios, towards L4 video analytics systems.

<table><tr><td colspan="2">Short (1.4 minutes)</td><td colspan="2">Medium (9.7 minutes)</td><td colspan="2">Long (39.7 minutes)</td></tr><tr><td>Total</td><td>Needed</td><td>Total</td><td>Needed</td><td>Total</td><td>Needed</td></tr><tr><td>2144.8</td><td>12.1 (0.5%)</td><td>13924.1</td><td>68.1 (0.4%)</td><td>66847.1</td><td>82.3 (0.1%)</td></tr></table>

Table 1: Only a small portion of the frames are necessary to answer each particular question across the short, medium, and long video subsets of VideoMME [14] benchmark using Qwen2-VL.

However, adopting VLMs in video analytics systems is far from straightforward. Existing L1 to L3 video analytics systems, which rely on traditional DNNs, typically process each video frame independently. In contrast, VLMs require related frames to be processed collectively to infer causal relationships and temporal dependencies across frames. This shift introduces significant complexity, as existing VLMs are generally capable of handling only minute-level or sub-hourlevel videos due to the limited context window inherent in language models.

In real-world video analytics scenarios, the scale of videos to be analyzed is often vastly larger—spanning hundreds of hours or more (e.g., monitoring wildlife behavior over an entire month, as illustrated in Fig. 3). This creates a fundamental gap between the capabilities of VLMs and the demands of video analytics systems, as the limited context window length of VLMs directly restricts their ability to process videos of such extensive durations effectively.

## 2.2 Long Video Understandings

Recent research also increasingly focuses on enabling long video understandings [35, 44]. Current autoregressive language models inherently have the constrained context window length, therefore efforts have been directed toward reducing the redundancy in video inputs to facilitate the processing of extended video durations. For instance, LongVU [35] and AdaRETAKE [44] introduce dynamic compression mechanisms that prioritize video content based on its relevance, selectively retaining frames or regions most pertinent to downstream language tasks. Similarly, NVILA [25] addresses the efficiency-accuracy trade-off by optimizing sampling strategies and resolution to fit within limited token budgets.

While these approaches have succeeded in increasing the number of frames that models can process and mitigating the constraints of context windows to some extent, they fall short of achieving a fundamental breakthrough. Given that SOTA LLMs typically support context lengths ranging from 128K to 1M tokens, most existing approaches are thereby restricted to processing video segments of at most one hour in duration [32], which is inadequate for the requirements of video analytics. Furthermore, as video length increases, the associated inference cost rises proportionally, thereby compounding the scalability challenges inherent to these systems.

## 2.3 Retrieval Augmented Generation

While the videos to be analyzed may span extensive durations, the frames necessary to respond to a specific query are often limited. To validate this observation, we conducted an experiment on VideoMME [29] using Qwen2-VL [42]. Specifically, we first identified all questions for which Qwen2- VL produced correct answers by uniformly sampling frames from the videos at a rate of 1 FPS. For these questions, we then determined the minimal set of frames required for the VLM to generate the correct answer by iteratively reducing the number of input frames using a binary search strategy. <sup>1</sup> The results indicate that, owing to significant temporal redundancy in video data, the frames required to answer a specific query represent only a small fraction of the total frames, as shown in Table 1.

Based on this observation, an intuitive approach would be to first retrieve the relevant frames corresponding to a specific query and then generate the final answer based on these frames, a method commonly referred to as Retrieval Augmented Generation (RAG). To retrieve potentially relevant frames, a straightforward strategy involves vectorized retrieval, where each frame of the video is embedded using a vision-language model, such as CLIP [33]. At query time, the embedding of the query is used to retrieve relevant frames by comparing the similarity between the query embedding and the vectorized frames.

However, the vectorized retrieval method’s limitations stem from the detailed information contained in the query. Notably, such an approach struggles to handle query-focused summaries [12] (e.g., "What happened in the last few hours?") or multi-hop queries [54] (e.g., "What did the man do after he opened the fridge?"), as the retrieved frames often fail to capture key contexts that are not explicitly mentioned in the query descriptions.

To enable effective retrieval, recent research has explored two prominent approaches: video structuring and iterative retrieval. For example, Video-RAG [28] structures videos by utilizing various tools to extract information such as automatic speech recognition (ASR), optical character recognition (OCR) results, and object detection outputs. It then applies RAG techniques to the structured information. However, this method is inherently constrained by the tools employed for video structuring. It is often impractical to predict in advance what types of information need to be extracted and what corresponding tools should be utilized, limiting its adaptability to diverse and dynamic video analytics scenarios.

Alternatively, researchers have proposed obtaining relevant frames through multiple iterative retrieval processes [29, 45, 47, 48]. For instance, VideoAgent [45] typically begins with a coarse-grained sampling of video segments to establish an initial high-level understanding. Based on this, the VLM is prompted to decide which finer-grained segments to retrieve and analyze in subsequent iterations. However, these approaches face significant challenges when applied to video analytics scenarios involving extremely long videos. On one hand, the initial coarse-grained sampling may become insufficient as video length increases, potentially missing critical information. On the other hand, the iterative retrieval and analysis process becomes increasingly computationally expensive as video duration grows, making it impractical for large-scale video analytics tasks.

Recent studies have advanced RAG techniques [12, 13, 16, 34] by incorporating knowledge graph construction to enhance the retrieval process. However, these works primarily focus on text-only RAG problems, and adapting such approaches to video analytics remains a significant challenge due to the complexity and multimodal nature of video data. In this paper, we propose AVA, which, to the best of our knowledge, is the first system to enable VLM-powered video analytics by effectively addressing the aforementioned challenges.

## 3 AVA System Overview

The key idea of AVA lies in leveraging a small VLM to efficiently structure video streams into discrete events, then linking these events by extracting insights from each to construct a comprehensive index. Given a specific query, AVA leverages this index to proactively retrieve relevant information from both the index and the associated raw frames. Ultimately, the retrieved data are utilized by the VLM to produce a coherent and contextually appropriate response.

To build AVA as the L4 video analytics system, we established the following design principles: 1) The analytics should be scalable to any volume of video data, i.e., exceeding hundreds of hours, while ensuring that the computational overhead remains independent of the video length; 2) The index construction must operate in near-real-time, allowing the system to support timely event analytics; 3) The system should accommodate not only fact-based retrieval queries but also query-focused summarization and multi-hop queries, supporting open-ended analytics.

To this end, as depicted in Fig. 2, AVA system is composed of two primary components: near-real-time index construction and agentic retrieval and generation. Within each component, we introduce a set of techniques designed to effectively realize the established design principles.

![](images/dd1e772dcba5a72fcb04760f822b131f91735b21be44f1b280f9556bf2536c8c.jpg)  
Figure 2: The system overview of AVA.

In the index construction phase, our objective is to design an effective index while ensuring construction efficiency. To achieve this, we introduce the event knowledge graph (EKG) to structure video streams (§4.1). An EKG is a specialized form of a knowledge graph (KG) designed to represent and organize at the granularity of events and their interconnec tions. Recognizing that events unfold across varying temporal scales, we propose semantic chunking (§4.2) to extract meaningful events from video streams. Specifically, video streams are segmented into small, uniform chunks (e.g., 3-second intervals), and a small VLM, such as Qwen2.5-VL-7B, is periodically employed to generate detailed content descriptions for these chunks using carefully crafted prompts. Subsequently, neighboring chunks are merged into larger semantic chunks by identifying semantically equivalent textual descriptions with BERTScore [11]. For each semantic chunk, the small VLM extracts entities and their relationships. Identical entities across different events are linked to ensure consistency and coherence. Ultimately, AVA facilitates the continuous construction of an EKG for a given video stream, regardless of its length, providing a comprehensive representation of semantic events, entities, and their interrelations in near-real-time on typical edge servers.

In the retrieval and generation process, we aim to leverage the constructed index for efficiently retrieving essential and minimal information, and to robustly generate the final answer based on the retrieved data. To achieve this, we first introduce the concept of tri-view retrieval. Specifically, a given query undergoes simultaneous retrieval across three dimen sions: events, entities, and visual embeddings. This approach ensures the acquisition of comprehensive and relevant information pertaining to the query. To further support complex queries in L4 video analytics systems e.g., query-focused summarization and multi-hop queries, we propose an agentic searching mechanism. In particular, by utilizing the LLM as an agent, AVA proactively explores to retrieve additional information from events linked to those retrieved in earlier steps. AVA explores multiple pathways to gather information and formulates a response to the query based on the collected data. Finally, we introduce the thoughts-consistency strategy, which selects the most coherent and accurate final answer from multiple generated candidates.

## 4 Near-Real-Time Index Construction

## 4.1 Event Knowledge Graph

An Event Knowledge Graph (EKG) is a structured representation of events and their interconnections, linking entities, timestamps, locations, and other contextual information to offer a holistic understanding of events and their dependencies. By employing an EKG, the content of a video can be organized into a sequence of events, associating groups of entities with specific events and capturing their intricate relationships.

Although existing works, such as GraphRAG [12] and LightRAG [16], utilize knowledge graphs (KGs) to construct retrieval indices, we argue that EKGs are more suitable for video data. The rationale lies in the fundamental difference between the two: KGs focus on static entities (e.g., people, locations, concepts) and their attribute-based relationships, whereas EKGs prioritize modeling dynamic events and their

![](images/e0f769a083a306685041fc495789cfdbec6210abba82b7a5049ad92cc64f5c2d.jpg)  
Figure 3: An example of a constructed event knowledge graph and a knowledge graph from wildlife monitoring scenarios for video analytics.

spatiotemporal evolution.

Fig. 3 illustrates an example video alongside its corresponding KG and EKG. As depicted, the EKG effectively captures key events and their transitions, while representing entities with finer granularity within specific events. This enables EKG-based retrieval to support more sophisticated queries, such as event summaries, multi-hop temporal reasoning, and other complex analyses. In contrast, KGs, which only encapsulate entities across the entire video, lack the capability to fundamentally support such advanced queries.

Formally, we define our EKG $\mathcal { G }$ as follows:

$$
\mathcal { G } = ( \mathcal { E } , \mathcal { U } , \mathcal { R } ) ,\tag{1}
$$

where $\mathcal { E } = \{ e _ { i } \} _ { i = 1 } ^ { | \mathcal { E } | }$ represents the temporally ordered set of events, $\mathcal { U } = \{ u _ { j } \} _ { j = 1 } ^ { | \mathcal { U } | }$ denotes the entities extracted from the video within each event, and $\mathcal { R } = \mathcal { R } _ { e e } \cup \mathcal { R } _ { u u } \cup \mathcal { R } _ { u e }$ encompasses three types of relationships: 1) temporal event-event relations $\mathcal { R } _ { e e }$ , such as before and after, which encode temporal logic constraints; 2) semantic entity-entity relations ${ \mathcal { R } } _ { u u } ,$ akin to the relationships found in conventional KGs; and 3) participation relations $\mathcal { R } _ { u e } .$ , which associate entities with their contextual roles within specific events.

## 4.2 Semantic Chunking

To construct the EKG as an index, it is essential to extract events and their corresponding descriptions from videos. Although current VLMs demonstrate remarkable capabilities in event detection and transcription, their application in video analytics scenarios remains challenging.

On one hand, large VLMs, such as Qwen2.5-VL-72B, can achieve high accuracy in event detection and transcription, but their substantial computational overhead makes it difficult to process video streams in near-real-time, particularly on resource-constrained edge servers [55]. On the other hand, small VLMs, such as Qwen2.5-VL-7B, offer reduced latency but suffer from performance degradation as the length of the video increases. Furthermore, both large and small VLMs are limited by their constrained context windows. To handle long video content, a common approach is to partition the content uniformly, a process known as chunking. However, events in videos naturally occur at varying and diverse temporal scales. Inaccurate chunking can disrupt the coherence of individual events, thereby increasing the difficulty for VLMs to accurately detect and transcribe them.

To address this, we propose a semantic chunking approach. The core idea involves processing a video stream in the following steps: First, we perform uniform buffering, $e . g . ,$ , dividing the video into fixed-length chunks of 3 seconds each. Next, a small VLM, e.g., Qwen2.5-VL-7B, is employed to extract representative event descriptions from these chunks with proper prompts. Based on the generated event descriptions, we utilize a text embedding model, such as BERT [11], to measure the similarity between neighboring events. Adjacent events with high similarity are then merged into a single event. Ultimately, this process enables AVA to partition the entire video into semantically meaningful chunks while simultaneously extracting their corresponding descriptions.

Particularly, an input video V is initially divided into uniform chunks $c _ { i } ,$ and a small VLM is employed to generate textual descriptions $d _ { i }$ for each chunk $c _ { i } .$ . Subsequently, the semantic similarity between any two uniform chunks is measured by computing the pairwise BERTScore [50] for $( d _ { i } , d _ { j } )$ Higher similarity scores suggest that the same event may occur across these chunks, making them candidates for semantic merging. Specifically, we adopt two criteria to determine whether certain uniform chunks can be merged into a single semantic chunk: 1) Within a semantic chunk, the similarity between any two uniform chunks must exceed a predefined threshold (e.g., 0.65 in our implementation); 2) After merging, the similarity between the boundaries of adjacent semantic chunks must fall below a sufficiently low threshold. Fig. 4 illustrates the semantic chunking process, where a video initially divided into 18 uniform chunks is successfully merged into 9 semantic chunks. Once merged, the small VLM is further utilized to summarize each semantic chunk.

It is important to highlight, although pairwise BERTScore computations are performed multiple times, AVA efficiently schedules these computations in parallel, leveraging the hardware parallelism (§6). Consequently, the semantic chunking process does not become a bottleneck in the near-real-time index construction phase, as detailed in §7.

## 4.3 Entity Extraction and Linking

In addition to extracting event information from videos, AVA also identifies entities and their relationships, as illustrated in Fig. 2. Similar to the approach in [12], we utilize a small

![](images/8d52eece0c657932cf5321386562ee1bb625f889725dccde935ad58f7d0322e6.jpg)  
Figure 4: Merging uniform chunks into semantic chunks guided by the pairwise BERTScore distribution.

VLM to extract entities and their relationships from videos using carefully designed prompts for each event.

The identified entities, however, tend to be highly redundant across events within the EKG. Such redundancy not only increases storage requirements but also hampers retrieval efficiency. Thus, it is necessary to de-duplicate and link these entities. Existing works [12, 13, 16], which primarily focus on text-only RAG problems, typically rely on exact string matching strategies for entity de-duplication. However, in the context of video analytics and EKG, entities are independently extracted from each event by the VLM, leading to potential inconsistencies in entity descriptions for the same concept across different events, e.g.,, "raccoon" and "procyon lotor".

To address this, AVA employs a text embedding model $e . g .$ JinaCLIP [22], to encode all extracted entities into vector representations. Using embedding similarities as a metric, we apply a standard K-means clustering algorithm to group entities. This approach ensures that semantically similar entities are de-duplicated and linked by forming unified clusters. To represent each cluster, we compute the centroid of the embedding vectors of all entities within that cluster, which serves as the representative feature of the merged entity.

Ultimately, the constructed EKG is stored in a database comprising five tables: events, entities, event-to-event relationships, entity-to-entity relationships, and entity-to-event relationships. Additionally, the raw video frames are vectorized using JinaCLIP [22] and linked to their corresponding events, enabling comprehensive retrieval in the following phase.

## 5 Agentic Retrieval and Generation

In the agentic retrieval and generation stage, our primary objectives are to effectively retrieve relevant information using the constructed EKG and to generate robust, contextually accurate responses based on the retrieved data. To achieve this, we introduce an agentic searching mechanism that explores multiple retrieval pathways within the index to gather the necessary information. Additionally, we propose a thought consistency strategy, enabling AVA to generate and evaluate multiple responses from different retrieval pathways, ultimately selecting the most appropriate one.

![](images/87ab1857f482542c14ad6f9752275f48ad92b82162cec8c75b94c75840169a33.jpg)  
Figure 5: An illustration of tri-view retrieval and borda counting on the retrieved events.

## 5.1 Tri-View Retrieval

To comprehensively retrieve relevant information from the index for a given query, AVA employs a tri-view retrieval process: the first view targets events, enabling retrieval at the event level to provide information for event summary-related queries. Specifically, the query is encoded using the text encoder JinaCLIP [22] and matched against the events table in the constructed EKG. The second view focuses on entities, offering insights into basic facts or item-specific queries. For this, we leverage the entity centroids extracted and aggregated as detailed in §4.3 to facilitate retrieval. The third view utilizes vision embeddings of raw video frames as complementary information. The retrieved entities and raw frames are subsequently linked to their associated events through the constructed EKG.

It is important to note that the retrieved events should be ranked. Ranking is not only crucial for filtering noise from the retrieved results but also essential for enabling agentic searching, as detailed in §5.2. A straightforward ranking method, such as similarity-based ranking, cannot be directly applied to AVA due to the retrieved events originating from three distinct views. To integrate these results, we propose to use a weighted Borda counting approach.

Fig. 5 illustrates the process of using Borda counting to integrate and rank retrieved events from the three views in AVA. Specifically, we select the top K events from each view and rank them based on their calculated similarities within that view. Subsequently, the similarities of these K events are normalized to compute their Borda scores:

$$
s _ { m } ( e _ { j } ) = \frac { \sin _ { m } ( e _ { j } ) } { \sum _ { e _ { k } \in \mathcal { Z } _ { m } } \sin _ { m } ( e _ { k } ) } ,\tag{2}
$$

where $\mathcal { E } _ { m }$ represents the set of events retrieved from view m. The final Borda score for each event $e _ { j }$ is then obtained by summing its scores across all views:

![](images/668dd9339f95ae1769eb9c0f8b78f147a11febcdaf33f8549c7a32fd6a374851.jpg)  
Figure 6: An example of agentic tree search with four actions and a depth of three, yielding 13 distinct pathways for infor mation gathering and response generation.

$$
s ( e _ { j } ) = \sum _ { m } s _ { m } ( e _ { j } ) ,\tag{3}
$$

Finally, the aggregated Borda scores $s ( e _ { j } )$ are used to rank all retrieved events.

## 5.2 Agentic Searching on Graph

The retrieved events mentioned above can be directly utilized to generate the final answer. However, to support complex queries, such as query-focused summaries and multihop queries, AVA searches for additional relevant information by leveraging the relationships between events and entities within the constructed EKG. To enable efficient exploration, we propose the agentic searching on graph approach.

The proposed approach is inspired from human strategies for information retrieval and reasoning within video content. Typically, individuals initiate this process by locating salient segments guided by retrieval keywords (i.e., query), subsequently enriching their understanding by examining the temporal context in adjacent clips (i.e., forward and backward). For a more thorough comprehension, they may iteratively refine their search using alternative keywords as necessary (i.e., re-query). Similarly, in our agentic searching process, we define the agentic action space as follows:

Forward (F): this action extends the current retrieval by including temporally subsequent events on the EKG for all events in the event list. It reflects the natural tendency of humans to seek forward narrative progression when trying to understand what happens next or how a situation evolves over time.

Backward (B): complementing the forward action, this action retrieves temporally preceding events, enabling a backward exploration of the narrative to uncover prior context or causal factors.

Re-query (RQ): this action generates a new query represented by a list of keywords via an LLM and retrieves complementary events as outlined in §5.1. It reflects the human tendency to gather information from multiple perspectives to achieve a more comprehensive understanding.

Summary and Answer (SA): this action utilizes the descriptions of the retrieved events from the EKG and generates the response to the specific query by employing an LLM.

Utilizing these predefined agentic actions, we structure the agentic search process within a tree search framework. The search is initiated by performing an initial retrieval based on the original query, yielding a set of relevant events that constitute the root node of the search tree, as outlined in §5.1. For each node, a single-step rollout is conducted in which four predefined actions, namely, forward, backward, re-query, and summary and answer, are executed on every events on the node. Upon reaching the SA action, the corresponding search trajectory is terminated by generating an answer. The rollout proceeds iteratively until the predefined maximum tree depth is reached. This tree search mechanism systematically explores multiple pathways to extract information from the EKG. As depicted in Fig. 6, a tree of depth 3 yields 13 distinct information-gathering paths along with their respective answers. All generated answers are subsequently evaluated, with the optimal answer selected via the thought consistency method elaborated in §5.3.

A practical issue in the tree search process is the exponential growth in the number of retrieved events as the tree depth increases. This not only introduces computational overhead but also results in the accumulation of noisy or irrelevant information. To mitigate this, we use a length constraint on the maintained event list during the search process, i.e., 16 in our implementation. When the number of retrieved events exceeds this limit, we employ a drop strategy to discard less relevant events based on their rankings described in §5.1.

## 5.3 Consistency Enhanced Generation

During the agentic tree search, multiple candidate answers are generated at SA nodes across different pathways. To determine the final answer, it is necessary to either select or synthesize from these candidates. A straightforward approach would be majority voting. However, due to the diversity of retrieval paths, only a small subset of these nodes is likely to access the essential information with minimal noise, producing high-quality answers. To this end, we introduce the thoughts-consistency mechanism to identify and select the most reliable final answer.

At each SA node, instead of generating the answer a single time, we repeatedly generate answers multiple times using a Chain-of-Thought (CoT) prompting scheme. Following the principle of self-consistency [46], correct answers are more likely to emerge consistently across multiple valid reasoning trajectories during repeated generations. Specifically, we evaluate the consistency not only across the generated answers but also within their associated CoT traces. Nodes demonstrating strong internal coherence, where the reasoning process aligns logically with the conclusion, are assigned higher scores.

To formalize this process, we propose a scoring framework that integrates both answer agreement and thought consistency. At each SA node, we perform n rounds of sampling using a temperature setting between 0.5 and 0.7, resulting in a set of n candidate outputs denoted as $\{ ( a _ { i } , r _ { i } ) \} _ { i = 1 } ^ { n }$ , where $a _ { i }$ is the answer and r<sub>i</sub> is the associated reasoning trace.

Let $\mathcal { A } = \{ a ^ { ( 1 ) } , a ^ { ( 2 ) } , \ldots , a ^ { ( T ) } \}$ be the set of unique answers among the n samples, where T is the number of distinct answers. The answer agreement score $S _ { a } ^ { ( t ) }$ for a candidate answer $a ^ { ( t ) }$ is defined as the proportion of times it appears in the samples:

$$
S _ { a } ^ { ( t ) } = \frac { | \{ i \ : | \ : a _ { i } = a ^ { ( t ) } \} | } { n }\tag{4}
$$

The thought consistency score $S _ { r } ^ { ( t ) }$ for $a ^ { ( t ) }$ is computed as the average BERTScore between all pairs of reasoning traces associated with $a ^ { ( t ) }$ :

$$
S _ { r } ^ { ( t ) } = \frac { 2 } { k ( k - 1 ) } \sum _ { 1 \le i < j \le k } \mathrm { B E R T S c o r e } ( r _ { i } , r _ { j } ) ,\tag{5}
$$

where k is the number of times $a ^ { ( t ) }$ appears in the n samples. The final score for each candidate answer combines these two components:

$$
S _ { \mathrm { f i n a l } } ^ { ( t ) } = \lambda S _ { a } ^ { ( t ) } + ( 1 - \lambda ) S _ { r } ^ { ( t ) } ,\tag{6}
$$

where $\lambda \in [ 0 , 1 ]$ is a weighting parameter controlling the tradeoff between answer agreement and thought consistency. In our implementation, we set it to 0.3, the parameter tuning would be discussed in §8.

For each SA node, the candidate answer with the highest $S _ { \mathrm { f i n a l } } ^ { ( t ) }$ is selected as its definitive response. To enhance the reliability of this final answer, we propose an additional agentic action, Check Frames and Answer (CA). This action retrieves the raw video frames associated with the events from the EKG and utilizes the VLM to generate a refined response to the specific query. By doing so, this action effectively supplements any missing information relevant to the query that may have been overlooked during the construction phase.

Specifically, after ranking all candidate answers from the SA nodes using the consistency-enhanced scoring mechanism, the top-2 nodes with differing answers are selected. The video frames corresponding to their retrieved events are extracted, and the VLM is prompted to generate a new response by directly attending to the visual evidence. Furthermore, the thought-consistency mechanism is applied to the CA nodes to bolster the reliability of the final generated answer.

## 6 Implementation

In AVA we use Qwen2.5-VL-7B for constructing EKGs, Qwen2.5-32B for SA, and Gemini-1.5-Pro for CA. We utilize AWQ [24] and LMDeploy [10] to accelerate the ondevice inference. These particular LLMs are selected for

AVA due to our two-step principle: we first determine an appropriate model size that is feasible for edge deployment, and then, within that size range, choose the best-performing model available according to the public benchmarks [14, 35]. Additionally, AVA adopts batch inference for several key stages—including description generation, description merging, entity extraction, and tree search—to improve efficiency and maximize GPU utilization. For text and vision embedding, we utilize JinaCLIP [22]. And we employ BERTScore with the deberta-xlarge-mnli [18] checkpoint. The storage of EKG and vector representations is based on the implementation of [16], upon which we make further modifications to suit the specific requirements of AVA.

During the EKGs construction stage, we carefully design prompts to guide the extraction of structured information from video. For general-purpose video understanding, we employ a unified prompt that avoids introducing bias or prior assumptions:

"...Your task is to extract and provide a detailed description of the video segment, focusing on all key visible details...".

For scenario-specific videos, we design the prompts to emphasize scenario-relevant information. For example, in the case of wildlife Monitoring scenario, key information may includes the timestamps of the recording, animal activities (e.g., presence, species, number, specific behaviors, etc.), and environmental changes. Particularly the prompts used in AVA are listed in §A.3

The hyperparameters in AVA are determined through a parameter tuning procedure conducted on the selected datasets. Specifically, for the semantic chunking methodology described in §4.2, we set the BERTScore threshold for merging and summarizing descriptions at 0.65. Empirically, this threshold yielded partitions that exhibited greater alignment with human annotations across various scenarios. Additionally, the maximum tree search depth is set to 3, more details are provided in §7.4.2.

## 7 Evaluation

## 7.1 Evaluation Settings

## 7.1.1 Benchmarks

AVA is evaluated on two widely used public long-video benchmarks and one ultra-long video benchmarks proposed by us, covering a broad range of video scenarios and problem types.

LVBench [43] stands out among publicly available benchmarks for its exceptionally long average video duration, approximately 4100 seconds per video. It comprises 103 videos with a total of 1549 questions, covering six distinct video domains and addressing six task types including temporal grounding, summarization, and reasoning.

VideoMME-Long [14] is a subset of the VideoMME benchmark, focusing on videos exceeding 20 minutes in duration, with an average length of 2400 seconds. Comprising a total of 300 videos and 900 questions, the benchmark covers a wide range of video themes, spanning 6 primary visual domains with 30 subfields to ensure broad scenario generaliz ability, and includes 12 distinct task types.

![](images/c7830a9f20c78612ab4207e1db084ac9abff54ee42f56727c272e3e244ee83ca.jpg)  
(a) LVBench

![](images/3c1d0a9dfd02510b0f625849a8418c65f6a5a53fc3af0fed0a80abdbedb92727.jpg)  
(b) VideoMME-Long

![](images/f8a16e85bdbedeb539f03e195c606b004858926b2fbd2a3900b35255145aaac4.jpg)  
(c) AVA-100  
Figure 7: The achieved accuracy of AVA and various baselines on the LVBench, VideoMME-Long, and AVA-100 benchmarks.

AVA-100 is proposed by us, which is an ultra-long video benchmark specially designed to evaluate video analysis capabilities AVA-100 consists of 8 videos, each exceeding 10 hours in length, and includes a total of 120 manually annotated questions. The benchmark covers four typical video analytics scenarios: human daily activities, city walking, wildlife monitoring, and traffic monitoring, each scenario contains two videos. The human daily activity scenario features egocentric videos selected and stitched from the Ego4D [15]. City walking and wildlife monitoring videos are curated from publicly available recordings on YouTube, capturing urban exploration and animal monitoring respectively. Traffic monitor videos are composed from clips in the Bellevue Traffic Video Dataset [7]. All questions are carefully designed by human annotators, who also provide reference answers as the ground truth. In addition, GPT-4o is utilized to generate plausible distractor options. The accuracy is evaluated by analyzing AVA’s responses to multiple-choice questions included in the benchmarks. More details regarding AVA-100 are provided in §A.

## 7.2 Baselines

We conduct a comprehensive comparison between AVA and a wide range of baseline models, encompassing both mainstream VLMs and specialized Video-RAG methods. The VLM baselines include GPT-4o [5], Gemini-1.5-Pro [39], Phi-4-Multimodal [3], Qwen2.5-VL-7B [6], InternVL2.5-8B [9], and LLaVA-Video-7B [53]. Each of these models is evaluated with two typical strategies: uniform sampling and vectorized retrieval, where a CLIP-based retriever selects the top-K relevant frames based on the user query. In addition to VLMs, we benchmark AVA against SOTA Video-RAG frameworks, including VideoTree [47], VideoAgent [45], DrVideo [29], and VCA [48]. Among these, VideoTree, VideoAgent, and VCA are built upon GPT-4o, while DrVideo leverages GPT-4.

![](images/8fd97714402410d77ccdf97f3bfd3338bc0114658ecd0886c82cb66c781062f8.jpg)  
Figure 8: The accuracy achieved by AVA and the baselines across typical query categories on LVBench: Temporal Grounding (TG), Summarization (SU), Reasoning (RE), Entity Recognition (ER), Event Understanding (EU), and Key Information Retrieval (KIR).

## 7.3 Overall Evaluation

## 7.3.1 Overall Performance

Fig. 7 illustrates the overall accuracy achieved by AVA compared to various baselines on the LVBench, VideoMME-Long, and AVA-100 benchmarks. Across all three benchmarks, AVA consistently outperforms the baselines. Specifically, on LVBench, AVA delivers a remarkable 16.9% improvement, while on VideoMME-Long, it advances the SOTA by approximately 5.2%. On the AVA-100 benchmark, AVA achieves an accuracy of 75.8%, significantly surpassing all competing methods.

In detail, compared to video-RAG methods, AVA achieves improvements of 21% and 7.8% on LVBench and VideoMME-Long, respectively. When compared to vectorized retrievalbased methods, AVA demonstrates gains of 16.9% on LVBench and 20.8% on AVA-100. Furthermore, against uniform sampling baselines, AVA improves performance by approximately 19.6% and 26.9% on LVBench and AVA-100,

![](images/f1ef293e9ab57a6b26145332845d65d9b0539b3dcd674e6d0be167ad965c62e5.jpg)  
Figure 9: The accuracy achieved by AVA and baselines across three benchmarks when utilizing different LLMs and VLMs.

respectively.

Notably, on AVA-100, when evaluated with extremely long videos, AVA maintains robust performance, whereas the baselines degrade significantly. This highlights the effectiveness of AVA in handling L4 video analytics tasks.

## 7.3.2 Performance on Different Query Categories

We also evaluate the accuracy achieved by AVA across typical query categories on LVBench. As illustrated in Fig. 8, our approach achieves improvements of 16%, 5.3%, 35.6%, 21.2%, 17.5%, and 18.9% across six key task types: Temporal Grounding, Summarization, Reasoning, Entity Recognition, Event Understanding, and Key Information Retrieval, respectively, compared to the uniform sampling and vectorized retrieval baselines powered by Gemini-1.5-Pro. Notably, AVA demonstrates particularly strong performance on reasoning tasks, which require identifying causal relationships between events and linking preceding and succeeding events within the video. This highlights AVA’s ability to effectively locate and extract critical information from long videos, thereby enabling advanced L4 video analytics systems.

## 7.3.3 Performance under Different Configurations

Fig. 9 shows the performance of AVA using different models configurations for SA and CA. For SA, two models were used: Qwen2.5 14B and 32B. For CA, two models were used: Qwen2.5-VL-7B and Gemini-1.5-Pro. The results show that across the three benchmarks, AVA using Gemini-1.5-Pro for CA achieved improvements of 18.9%, 5.2%, and 20.8% respectively compared to the best baseline result using the same model, while using Qwen2.5-VL-7B yielded improvements of 13%, 7.2%, and 15% respectively, fully demonstrating the effectiveness of our method. Notably, even when only using Qwen2.5-32B and Qwen2.5-7B based on the textual content from EKG without accessing raw frames, AVA can surpass the performance of Qwen2.5-VL-7B on the three benchmarks and also outperform most models shown in Figs. 7a, 7b, and 7c.

![](images/c85d870138d812d3039a98cf19d51dbc5fba2e351998e21e90b937e8d6d5de70.jpg)  
Figure 10: The accuracy achieved by AVA and the baselines across varying video lengths via concatenating videos from LVBench.

## 7.3.4 Performance on Different Video Lengths

To evaluate the robustness of AVA with respect to video length, we conducted experiments on videos of varying durations. Specifically, sequences of 3.3, 6.6, and 10 hours were created by concatenating videos from the VideoMME-Long benchmark. Performance was measured using identical questions across these varying video lengths. As illustrated in Fig. 10, both Qwen2.5-VL-7B and Gemini-1.5-Pro baselines exhibit significant performance degradation as video length increases. When extended to 10 hours, their performance declines by 4.6% and 8.2%, respectively, under the uniform sampling method, compared to the original VideoMME-Long benchmark. For the vectorized retrieval setting, the performance drops are 4.6% and 5.5%, respectively. These results highlight the limitations of these methods in scaling effectively with increasing video length. In contrast, AVA consistently maintains stable performance across all video lengths, underscoring its robustness and scalability in handling video data of any duration.

## 7.3.5 System Overhead

AVA is designed to enable the near real-time construction of EKGs. As shown in Fig. 11, we measured the average processing speed (in FPS) of AVA while constructing EKGs from LVBench videos across various hardware platforms, with the input video stream fixed at 2 FPS. On 2 A100 GPUs, AVA achieved an impressive processing speed of 6.7 FPS, significantly exceeding the input stream rate. On a single RTX 4090, a typical edge server hardware, AVA maintained a processing speed of 4.4 FPS, still well above the input frame rate. Even on a single RTX 3090, AVA performed effectively, achieving 2.5 FPS. This performance demonstrates its capability to support efficient, near real-time EKG construction for L4 video analytics. The overhead during the retrieval and generation phases will be discussed further in §7.4.

![](images/e2113185729f00a992e101b7aa16104afdfa2c764d5e8ba9f7a032bb80e7008f.jpg)

Figure 11: Total index construction overhead evaluated on various types of typical edge server hardware.
<table><tr><td>Stage</td><td>Model</td><td>Latency (s)</td><td>GPU Memory (GB)</td></tr><tr><td>Tri-View Retrieval</td><td>JinaCLIP</td><td>0.44</td><td>0.8</td></tr><tr><td rowspan="2">Agentic Searching</td><td>Qwen2.5-14B</td><td>101.5</td><td>30</td></tr><tr><td>Qwen2.5-32B</td><td>174.2</td><td>40</td></tr><tr><td rowspan="2">Consistency Enhanced Gen.</td><td>Qwen2.5-VL-7B</td><td>45.8</td><td>31</td></tr><tr><td>Gemini-1.5-Pro</td><td>14.2</td><td>-</td></tr></table>

Table 2: The breakdown of latency and GPU memory consumption across the three stages of the generation phase in AVA. All measurements are performed on a single A100 GPU, with LLMs deployed via LMDeploy [10] utilizing AWQ [24].

To evaluate system overhead during the generation phase, we conducted a detailed latency analysis of three stages within the generation pipeline, as summarized in Table 2. The experiment is performed on one A100 GPU with LMDeploy [10]. 2 The retrieval stage utilizing JinaCLIP demonstrates notable efficiency, requiring only 0.44 seconds per query and consuming less than 1 GB of GPU memory on average. The agentic search stage presents the predominant source of latency: 101.5 seconds with Qwen2.5-14B, rising to 174.2 sec onds with the larger Qwen2.5-32B, thereby underscoring the inference time of LLMs as the principal runtime overhead. During the consistency-enhanced generation stage, Qwen2.5- VL-7B incurs a latency of 45.8 seconds and approximately 31 GB of memory usage, whereas the API-based Gemini-1.5-Pro achieves substantially lower latency at 14.2 seconds. The results demonstrate that the agentic searching stage represents the principal performance bottleneck, underscoring the importance of strategic model selection to balance accuracy and computational efficiency. Furthermore, the results also highlight the imperative of optimizing the agentic searching process, which we identify as a key direction for future research.

## 7.4 Ablation Evaluation

We randomly sampled 20 videos and 305 corresponding questions from LVBench for our ablation study. All ablation ex-

<table><tr><td>Method</td><td>Acc.</td><td>Overhead(h)</td></tr><tr><td>MiniRAG</td><td>28.1</td><td>3.49</td></tr><tr><td>LightRAG</td><td>30.6</td><td>3.52</td></tr><tr><td>AVA</td><td>39.7</td><td>0.31</td></tr></table>

Table 3: The achieved accuracy and construction overhead evaluated when using EKG and KG as index in AVA and baseline models on the subset of LVBench. The total video duration is around 1.2 hours.

periments were conducted on $2 \times \mathrm { A 1 0 0 ~ G P U s }$

## 7.4.1 Different Index Construction Methods

We compare AVA’s EKG construction method with two representative knowledge graph-based construction methods: Ligh tRAG [16] and MiniRAG [13]. Since both of them only support text-only construction, we use the full set of descriptions obtained through the semantic chunking (§4.2) as their input textual corpus. We use Qwen2.5 7B to construct EKG and KG for AVA and baselines, respectively. In the retrieval and generation phase, we use the same LLM, Qwen2.5 14B and the same settings, e.g., maximum number of tokens of retrieved events or entities.

As shown in Table 3, AVA demonstrates a significant performance advantage over the baselines. Specifically, it achieves 11.6% higher accuracy than MiniRAG and 9.1% higher accuracy than LightRAG. Crucially, this improved performance comes with substantially less construction overhead, requiring only 0.31 hours compared to 3.49 and 3.52 hours for the baselines. The rationale is that baselines construct KG based on massive uniform chunks, while AVA utilizes the semantic chunks. This substantial gap in both effectiveness and efficiency highlights that AVA’s EKG construction method not only yields higher-quality knowledge representations but also drastically reduces the time needed to build the graph.

## 7.4.2 Different Tree Search Depths

We also evaluate the achieved accuracy and overhead applying different settings in the retrieval phase, i.e., tree search depth. The effect of tree depth lies in a crucial trade-off: while shallower depths may struggle to retrieve comprehensive information, increasing the depth allows access to richer information from deeper nodes. However, this comes with a significant increase in tree search overhead, and the information from deeper levels can introduce more noise, potentially negatively impacting the final generation quality. Table 4 presents the results comparing different tree search depths on performance and tree search overhead. As shown, performance generally increases with increasing tree depth up to a certain point. Specifically, for all three AVA configurations evaluated, the highest accuracy is achieved at a tree search depth of 3. Accuracy decreases when the depth is further increased to 4, suggesting that excessive depth leads to the retrieval of detrimental noise or irrelevant information, out weighing the benefit of additional context. Conversely, the tree search overhead increases sharply with depth. Expanding the search from depth 1 (6.7s) to depth 2 (27.3s) incurs a moderate increase. Comparing the accuracy improvements and the overhead increase, a tree search depth of 3 offers the optimal balance.

<table><tr><td rowspan="2">Method</td><td colspan="4">Tree Search Depth</td></tr><tr><td>1</td><td>2</td><td>3</td><td>4</td></tr><tr><td>AVA(Qwen2.5 14B)</td><td>34.1</td><td>36.1</td><td>40.9</td><td>39.5</td></tr><tr><td>AVA(Qwen2.5 14B + Qwen2.5VL 7B)</td><td>49.3</td><td>52.1</td><td>53.8</td><td>50.2</td></tr><tr><td>AvA(Qwen2.5 14B + Gemini-1.5-Pro)</td><td>54.2</td><td>58.4</td><td>61.5</td><td>52.7</td></tr><tr><td>Tree Search Overhead(s)</td><td>6.7</td><td>27.3</td><td>90.1</td><td>370.3</td></tr></table>

Table 4: The achieved accuracy and overhead when applying different tree search depths in the agentic search of AVA evaluated on the subset of LVBench.

## 7.4.3 Different Consistency Evaluation Settings

For consistency-enhanced generation, AVA incorporates two key parameters: λ, which governs the balance between the contributions of thought consistency and answer consistency, and the number of generations for self-consistency evaluation. Fig. 12a illustrates the impact of varying λ values on the ac curacy achieved by AVA. Notably, the optimal performance is observed when λ is set to 0.3, highlighting the importance of jointly considering both intermediate thought consistency and final answer consistency to ensure robust results. As depicted in Fig. 12b, the accuracy of AVA gradually improves as the number of self-consistency iterations increases. How ever, this improvement comes at the expense of significantly higher computational overhead. For example, increasing the self-consistency iterations from 8 to 16 yields only a 0.9% accuracy gain, while nearly doubling the computational cost. This demonstrates a clear trade-off between marginal accuracy improvements and resource efficiency. Balancing this trade-off, we adopt 8 self-consistency iterations in the implementation of AVA, ensuring a practical balance between performance and computational overhead.

## 8 Limitations and Future Work

There are also limitations in the current design of AVA, which we explore for future work. Specifically: 1) The existing agentic retrieval and generation mechanism relies on a fixed treesearch strategy based on the Monte Carlo approach. While effective, this method is computationally expensive. The trajectories collected during the search process could be leveraged as training data to develop a model capable of dynamically selecting optimal search actions and depths based on the query and context. 2) Although the integrated VLM demonstrates robust general video understanding and reasoning capabilities, it may encounter challenges in certain specialized visual tasks, such as precise object counting. Incorporating lightweight, task-specific vision models as tools within the system could improve accuracy for such queries. Our future work will focus on enabling the VLM, functioning as an autonomous agent, to intelligently invoke these specialized tools, thereby addressing its limitations in handling specific tasks.

![](images/b6f08e0a776bc96a5c350b40c11bca0c323701f5a902e4267a8e69fc9a6e90e6.jpg)  
(a) Balance between thoughts and answer consistency

![](images/5eb2b777ee023ec81605b6dcb227752708e19178b65279e4e554eafcd2a21798.jpg)  
(b) Trade-offs using different self-consistency times  
Figure 12: Performance of AVA under varying consistency evaluation settings on a subset of LVBench.

## 9 Conclusion

This paper presents AVA, an advanced L4 video analytics system powered by VLMs. AVA enables comprehensive understanding and open-ended query analysis of large-scale, long-duration video data, overcoming the constraints of existing video analytics systems that are predominantly tailored to specific, pre-defined tasks. The system introduces novel designs, including near-real-time Event Knowledge Graph index construction and an agentic retrieval and generation mechanism, facilitating efficient organization and analysis of extended video content to address complex queries. We demonstrate AVA’s superior performance on public video understanding benchmarks, as well as on our newly proposed benchmark, AVA-100, specifically designed to evaluate video analytics tasks.

## Acknowledgements

This work is partially supported by NSFC under grant No. 92467301, Key Research and Development Program of Zhejiang Province (Grant No: 2025C01012), and the ZJUCSE-Enflame cloud and edge intelligence joint laboratory.

## References

[1] 4KWorldWandering. 4kworldwandering youtube channel. https: //www.youtube.com/@4KWorldWandering, 2025.

[2] Marah Abdin, Jyoti Aneja, Hany Awadalla, Ahmed Awadallah, Ammar Ahmad Awan, Nguyen Bach, Amit Bahree, Arash Bakhtiari, Jian min Bao, Harkirat Behl, et al. Phi-3 technical report: A highly

capable language model locally on your phone. arXiv preprint arXiv:2404.14219, 2024.

[3] Marah Abdin, Jyoti Aneja, Harkirat Behl, Sébastien Bubeck, Ronen Eldan, Suriya Gunasekar, Michael Harrison, Russell J Hewett, Mojan Javaheripi, Piero Kauffmann, et al. Phi-4 technical report. arXiv preprint arXiv:2412.08905, 2024.

[4] Abdelrahman Abouelenin, Atabak Ashfaq, Adam Atkinson, Hany Awadalla, Nguyen Bach, Jianmin Bao, Alon Benhaim, Martin Cai, Vishrav Chaudhary, Congcong Chen, et al. Phi-4-mini technical report: Compact yet powerful multimodal language models via mixture-ofloras. arXiv preprint arXiv:2503.01743, 2025.

[5] Josh Achiam, Steven Adler, Sandhini Agarwal, Lama Ahmad, Ilge Akkaya, Florencia Leoni Aleman, Diogo Almeida, Janko Altenschmidt, Sam Altman, Shyamal Anadkat, et al. Gpt-4 technical report. arXiv preprint arXiv:2303.08774, 2023.

[6] Shuai Bai, Keqin Chen, Xuejing Liu, Jialin Wang, Wenbin Ge, Sibo Song, Kai Dang, Peng Wang, Shijie Wang, Jun Tang, et al. Qwen2.5-vl technical report. arXiv preprint arXiv:2502.13923, 2025.

[7] Romil Bhardwaj, Zhengxu Xia, Ganesh Ananthanarayanan, Junchen Jiang, Yuanchao Shu, Nikolaos Karianakis, Kevin Hsieh, Paramvir Bahl, and Ion Stoica. Ekya: Continuous learning of video analytics models on edge compute servers. In USENIX Symposium on Networked Systems Design and Implementation (NSDI), 2022.

[8] Arkansas Critter Cam. Arkansas critter cam youtube channel. https: //www.youtube.com/@arkansascrittercam611, 2025.

[9] Zhe Chen, Weiyun Wang, Yue Cao, Yangzhou Liu, Zhangwei Gao, Erfei Cui, Jinguo Zhu, Shenglong Ye, Hao Tian, Zhaoyang Liu, et al. Expand ing performance boundaries of open-source multimodal models with model, data, and test-time scaling. arXiv preprint arXiv:2412.05271, 2024.

[10] LMDeploy Contributors. Lmdeploy: A toolkit for compressing, deploying, and serving llm. https://github.com/InternLM/lmdeploy, 2023.

[11] Jacob Devlin, Ming-Wei Chang, Kenton Lee, and Kristina Toutanova. Bert: Pre-training of deep bidirectional transformers for language understanding. In Proceedings of conference of the North American chapter ofthe associationfor computational linguistics (NAACL), 2019.

[12] Darren Edge, Ha Trinh, Newman Cheng, Joshua Bradley, Alex Chao, Apurva Mody, Steven Truitt, Dasha Metropolitansky, Robert Osazuwa Ness, and Jonathan Larson. From local to global: A graph rag approach to query-focused summarization. arXiv preprint arXiv:2404.16130, 2024.

[13] Tianyu Fan, Jingyuan Wang, Xubin Ren, and Chao Huang. Minirag: Towards extremely simple retrieval-augmented generation. arXiv preprint arXiv:2501.06713, 2025.

[14] Chaoyou Fu, Yuhan Dai, Yongdong Luo, Lei Li, Shuhuai Ren, Renrui Zhang, Zihan Wang, Chenyu Zhou, Yunhang Shen, Mengdan Zhang, et al. Video-mme: The first-ever comprehensive evaluation benchmark of multi-modal llms in video analysis. In Conference on Computer Vision and Pattern Recognition (CVPR), 2025.

[15] Kristen Grauman, Andrew Westbury, Eugene Byrne, Zachary Chavis, Antonino Furnari, Rohit Girdhar, Jackson Hamburger, Hao Jiang, Miao Liu, Xingyu Liu, et al. Ego4d: Around the world in 3,000 hours of egocentric video. In Conference on Computer Vision and Pattern Recognition (CVPR), 2022.

[16] Zirui Guo, Lianghao Xia, Yanhua Yu, Tu Ao, and Chao Huang. Ligh trag: Simple and fast retrieval-augmented generation. In Conference on Empirical Methods in Natural Language Processing (EMNLP), 2024.

[17] Kaiming He, Xiangyu Zhang, Shaoqing Ren, and Jian Sun. Deep residual learning for image recognition. In Conference on Computer Vision and Pattern Recognition (CVPR), 2016.

[18] Pengcheng He, Xiaodong Liu, Jianfeng Gao, and Weizhu Chen. Deberta: Decoding-enhanced bert with disentangled attention. arXiv preprint arXiv:2006.03654, 2020.

[19] Samvit Jain, Xun Zhang, Yuhao Zhou, Ganesh Ananthanarayanan, Junchen Jiang, Yuanchao Shu, Paramvir Bahl, and Joseph Gonzalez. Spatula: Efficient Cross-camera Video Analytics on Large Camera Networks. In ACM/IEEE Symposium on Edge Computing (SEC), 2020.

[20] Shiqi Jiang, Zhiqi Lin, Yuanchun Li, Yuanchao Shu, and Yunxin Liu. Flexible high-resolution object detection on edge devices with tunable latency. In ACM International Conference on Mobile Computing and Networking (Mobicom), 2021.

[21] Mehrdad Khani, Ganesh Ananthanarayanan, Kevin Hsieh, Junchen Jiang, Ravi Netravali, Yuanchao Shu, Mohammad Alizadeh, and Victor Bahl. Recl: Responsive resource-efficient continuous learning for video analytics. In USENIX Symposium on Networked Systems Design and Implementation (NSDI), 2023.

[22] Andreas Koukounas, Georgios Mastrapas, Michael Günther, Bo Wang, Scott Martens, Isabelle Mohr, Saba Sturua, Mohammad Kalim Akram, Joan Fontanals Martínez, Saahil Ognawala, et al. Jina clip: Your clip model is also your text retriever. arXiv preprint arXiv:2405.20204, 2024.

[23] Jie Lei, Linjie Li, Luowei Zhou, Zhe Gan, Tamara L Berg, Mohit Bansal, and Jingjing Liu. Less is more: Clipbert for video-and-language learning via sparse sampling. In Conference on Computer Vision and Pattern Recognition (CVPR), 2021.

[24] Ji Lin, Jiaming Tang, Haotian Tang, Shang Yang, Wei-Ming Chen, Wei-Chen Wang, Guangxuan Xiao, Xingyu Dang, Chuang Gan, and Song Han. Awq: Activation-aware weight quantization for on-device llm compression and acceleration. In International Conference on Machine Learning Systems (MLSys), 2024.

[25] Zhijian Liu, Ligeng Zhu, Baifeng Shi, Zhuoyang Zhang, Yuming Lou, Shang Yang, Haocheng Xi, Shiyi Cao, Yuxian Gu, Dacheng Li, et al. Nvila: Efficient frontier visual language models. In Conference on Computer Vision and Pattern Recognition (CVPR), 2025.

[26] Nature Live. Nature live youtube channel. https://www.youtube. com/@nature-live, 2025.

[27] Yan Lu, Shiqi Jiang, Ting Cao, and Yuanchao Shu. Turbo: Opportunis tic enhancement for edge video analytics. In Proceedings of ACM Conference on Embedded Networked Sensor Systems (Sensys), 2022.

[28] Yongdong Luo, Xiawu Zheng, Xiao Yang, Guilin Li, Haojia Lin, Jinfa Huang, Jiayi Ji, Fei Chao, Jiebo Luo, and Rongrong Ji. Video-rag: Visually-aligned retrieval-augmented long video comprehension. In Advances in Neural Information Processing Systems (NeurIPS), 2025.

[29] Ziyu Ma, Chenhui Gou, Hengcan Shi, Bin Sun, Shutao Li, Hamid Rezatofighi, and Jianfei Cai. Drvideo: Document retrieval based long video understanding. In Conference on Computer Vision and Pattern Recognition (CVPR), 2025.

[30] Ya Nan, Shiqi Jiang, and Mo Li. Large-scale video analytics with cloud–edge collaborative continuous learning. ACM Trans. Sen. Netw., 2023.

[31] Arthi Padmanabhan, Neil Agarwal, Anand Iyer, Ganesh Ananthanarayanan, Yuanchao Shu, Nikolaos Karianakis, Guoqing Harry Xu, and Ravi Netravali. Gemel: Model merging for memory-efficient,real time video analytics at the edge. In USENIX Symposium on Networked Systems Design and Implementation (NSDI), 2023.

[32] Rui Qian, Xiaoyi Dong, Pan Zhang, Yuhang Zang, Shuangrui Ding, Dahua Lin, and Jiaqi Wang. Streaming long video understanding with large language models. In Advances in Neural Information Processing Systems (NeurIPS), 2024.

[33] Alec Radford, Jong Wook Kim, Chris Hallacy, Aditya Ramesh, Gabriel Goh, Sandhini Agarwal, Girish Sastry, Amanda Askell, Pamela Mishkin, Jack Clark, et al. Learning transferable visual models from natural language supervision. In International Conference on Machine Learning (ICML), 2021.

[34] Microsoft Research. Lazygraphrag: Setting a new standard for quality and cost. lazygraphrag-setting-a-new-standard-for-quality-and-cost, 2024.

[35] Xiaoqian Shen, Yunyang Xiong, Changsheng Zhao, Lemeng Wu, Jun Chen, Chenchen Zhu, Zechun Liu, Fanyi Xiao, Balakrishnan Varadarajan, Florian Bordes, et al. Longvu: Spatiotemporal adaptive compression for long video-language understanding. In International Confer ence on Machine Learning (ICML), 2025.

[36] Yunhang Shen, Chaoyou Fu, Shaoqi Dong, Xiong Wang, Peixian Chen, Mengdan Zhang, Haoyu Cao, Ke Li, Xiawu Zheng, Yan Zhang, et al. Long-vita: Scaling large multi-modal models to 1 million tokens with leading short-context accuray. arXiv preprint arXiv:2502.05177, 2025.

[37] Vibhaalakshmi Sivaraman, Pantea Karimi, Vedantha Venkatapathy, Mehrdad Khani, Sadjad Fouladi, Mohammad Alizadeh, Frédo Durand, and Vivienne Sze. Gemino: Practical and robust neural compression for video conferencing. In USENIX Symposium on Networked Systems Design and Implementation (NSDI), 2024.

[38] Mingxing Tan, Ruoming Pang, and Quoc V Le. Efficientdet: Scalable and efficient object detection. In Conference on Computer Vision and Pattern Recognition (CVPR), 2020.

[39] Gemini Team, Rohan Anil, Sebastian Borgeaud, Jean-Baptiste Alayrac, Jiahui Yu, Radu Soricut, Johan Schalkwyk, Andrew M Dai, Anja Hauth, Katie Millican, et al. Gemini: a family of highly capable multimodal models. arXiv preprint arXiv:2312.11805, 2023.

[40] Gemini Team, Petko Georgiev, Ving Ian Lei, Ryan Burnell, Libin Bai, Anmol Gulati, Garrett Tanzer, Damien Vincent, Zhufeng Pan, Shibo Wang, et al. Gemini 1.5: Unlocking multimodal understanding across millions of tokens of context. arXiv preprint arXiv:2403.05530, 2024.

[41] Du Tran, Lubomir Bourdev, Rob Fergus, Lorenzo Torresani, and Manohar Paluri. Learning spatiotemporal features with 3d convolutional networks. In International Conference on Computer Vision (ICCV), 2015.

[42] Peng Wang, Shuai Bai, Sinan Tan, Shijie Wang, Zhihao Fan, Jinze Bai, Keqin Chen, Xuejing Liu, Jialin Wang, Wenbin Ge, et al. Qwen2-vl: Enhancing vision-language model’s perception of the world at any resolution. arXiv preprint arXiv:2409.12191, 2024.

[43] Weihan Wang, Zehai He, Wenyi Hong, Yean Cheng, Xiaohan Zhang, Ji Qi, Xiaotao Gu, Shiyu Huang, Bin Xu, Yuxiao Dong, et al. Lvbench: An extreme long video understanding benchmark. In International Conference on Computer Vision (ICCV), 2025.

[44] Xiao Wang, Qingyi Si, Jianlong Wu, Shiyu Zhu, Li Cao, and Liqiang Nie. Adaretake: Adaptive redundancy reduction to perceive longer for video-language understanding. arXiv preprint arXiv:2503.12559, 2025.

[45] Xiaohan Wang, Yuhui Zhang, Orr Zohar, and Serena Yeung-Levy. Videoagent: Long-form video understanding with large language model as agent. In European Conference on Computer Vision (ECCV), 2024.

[46] Xuezhi Wang, Jason Wei, Dale Schuurmans, Quoc V Le, Ed H Chi, Sha ran Narang, Aakanksha Chowdhery, and Denny Zhou. Self-consistency improves chain of thought reasoning in language models. In Interna tional Conference on Learning Representations (ICLR), 2023.

[47] Ziyang Wang, Shoubin Yu, Elias Stengel-Eskin, Jaehong Yoon, Feng Cheng, Gedas Bertasius, and Mohit Bansal. Videotree: Adaptive treebased video representation for llm reasoning on long videos. In Conference on Computer Vision and Pattern Recognition (CVPR), 2025.

[48] Zeyuan Yang, Delin Chen, Xueyang Yu, Maohao Shen, and Chuang Gan. Vca: Video curious agent for long video understanding. In International Conference on Computer Vision (ICCV), 2025.

[49] Chen-Lin Zhang, Jianxin Wu, and Yin Li. Actionformer: Localizing moments of actions with transformers. In European Conference on Computer Vision (ECCV), 2022.

[50] Tianyi Zhang, Varsha Kishore, Felix Wu, Kilian Q Weinberger, and Yoav Artzi. Bertscore: Evaluating text generation with bert. In International Conference on Learning Representations (ICLR), 2020.

[51] Xu Zhang, Yiyang Ou, Siddhartha Sen, and Junchen Jiang. Sensei: Aligning video streaming quality with dynamic user sensitivity. In USENIX Symposium on Networked Systems Design and Implementation (NSDI), 2021.

[52] Yiwen Zhang, Xumiao Zhang, Ganesh Ananthanarayanan, Anand Iyer, Yuanchao Shu, Victor Bahl, Z Morley Mao, and Mosharaf Chowdhury. Vulcan: Automatic query planning for live ml analytics. In USENIX Symposium on Networked Systems Design and Implementation (NSDI), 2024.

[53] Yuanhan Zhang, Jinming Wu, Wei Li, Bo Li, Zejun Ma, Ziwei Liu, and Chunyuan Li. Video instruction tuning with synthetic data. arXiv preprint arXiv:2410.02713, 2024.

[54] Siyun Zhao, Yuqing Yang, Zilong Wang, Zhiyuan He, Luna K Qiu, and Lili Qiu. Retrieval augmented generation (rag) and beyond: A comprehensive survey on how to make your llms use external data more wisely. arXiv preprint arXiv:2409.14924, 2024.

[55] Yue Zheng, Yuhao Chen, Bin Qian, Xiufang Shi, Yuanchao Shu, and Jiming Chen. A review on edge large language models: Design, execution, and applications. ACM Comput. Surv., 2025.

## A AVA-100 Benchmark A.1 Benchmark overview

![](images/d7fa096e66786118232b6b1fb28faaf5a3bf8fe66eb1f1ed3873da8699980c45.jpg)  
Figure 13: Scenarios and QA examples in AVA-100.

AVA-100 is established as a benchmark to advance research in L4 video analytics systems, with a particular focus on ultra-long-duration video understanding and complex reasoning tasks. In contrast to existing datasets that primarily focus on short video clips or domain-specific activities, AVA-100 centers on real-world, continuous video streams often spanning several hours. This design enables the evaluation of video analytics systems under realistic and challenging scenarios, including long-horizon temporal reasoning, sparse event detection, and cross-segment summarization, etc.

The benchmark currently comprises eight ultra-long videos encompassing diverse scenarios including egocentric recordings of daily activities, city tours, as well as third-person fixed-camera capturing traffic monitoring and wildlife monitoring. Each video is annotated with multiple question–answer (QA) pairs: human annotators generate ground-truth QAs, while GPT-4o is employed to produce multiple-choice options, subsequently verified through manual review. In total, AVA-100 contains approximately 100 hours of video content and 120 annotated QA pairs, offering a valuable resource for the evaluation of both video-language models and specialized video analytics systems.

Fig. 13 illustrates the representative scenarios and QA examples featured in AVA-100. Table 5 presents detailed statistics of the AVA-100 dataset, encompassing video duration and the number of QA pairs. The bench mark is publicly available at https://huggingface.co/datasets/iesc/ Ava-100.

## A.2 Selected Scenarios and Data Sources

## A.2.1 Human Daily Activities

The egocentric daily-life scenario videos in AVA-100 are primarily sourced from the Ego4D dataset [15]. Ego4D is one of the largest existing egocentric video datasets, containing more than 3,600 hours of video collected across multiple countries, focusing on a wide range of daily activities such as household routines, cooking, shopping, and social interactions. It was originally designed to support research in egocentric perception, including tasks like ac tion recognition, episodic memory, forecasting, and hand–object interaction understanding.

Ego4D does not typically provide single, continuous clips exceeding 10 hours in duration. To construct long-form egocentric videos for AVA-100, we employed the concatenation strategy. Specifically, we prioritized the preservation of event diversity over maintaining the identity of the camera wearer. Accordingly, we selected and concatenated sub-clips from distinct Ego4D videos to generate extended sequences surpassing 10 hours. Throughout this process, we guarantee that the concatenated sub-clips encompassed a wide spectrum of human activities and contexts, thereby enhancing the richness of the video content while mitigating potential annotation ambiguities.

<table><tr><td>Video ID</td><td>Duration (hours)</td><td>#QA Pairs</td><td>Views</td></tr><tr><td>ego-1</td><td>12.7</td><td>22</td><td>First-person (moving)</td></tr><tr><td>ego-2</td><td>11.7</td><td>19</td><td>First-person (moving)</td></tr><tr><td>citytour-1</td><td>12.0</td><td>19</td><td>First-person (moving)</td></tr><tr><td>citytour-2</td><td>10.5</td><td>20</td><td>First-person (moving)</td></tr><tr><td>traffic-1</td><td>14.9</td><td>12</td><td>Third-person (fixed)</td></tr><tr><td>traffic-2</td><td>13.9</td><td>13</td><td>Third-person (fixed)</td></tr><tr><td>wildlife-1</td><td>12.0</td><td>8</td><td>Third-person (fixed)</td></tr><tr><td>wildlife-2</td><td>11.5</td><td>7</td><td>Third-person (fixed)</td></tr><tr><td>Total</td><td>99.2</td><td>120</td><td>一</td></tr></table>

Table 5: Statistics of the AVA-100 dataset, including video duration, number of QA pairs, and perspective attributes for each video. The first four entries correspond to egocentric videos capturing moving perspectives, whereas the last four represent fixed third-person recordings.

## A.2.2 City Walking

The first-person city tour videos in AVA-100 are sourced from the YouTube channel 4K World Wandering [1], which features high-resolution walking tour videos recorded in various locations around the globe. These videos capture natural human navigation experiences in public spaces, making them a valuable complement to the daily-life egocentric content. The videos typically span up to four hours in length. To construct long-form sequences for AVA-100, we adopted the same concatenation strategy as described above. Specifically, we aimed to compose extended videos by combining multiple sub-clips, while preserving both geographic and contextual coherence.

In particular, we curated sub-videos predominantly from the same region or country to construct each long-form video. Meanwhile we intentionally enhanced diversity by integrating segments filmed under various weather conditions (e.g., sunny, snowy, rainy) and at different times of day (e.g., daytime, night) into the concatenated sequences. This design enriches the video contents, rendering the city walking videos in AVA-100 more representative of real-world navigation scenarios across diverse geographic and temporal conditions.

The city walking videos prioritize large-scale spatial cognition, long-term trajectory tracking, and environmental variability. Consequently, they present added challenges for QA annotation, as the questions frequently require reasoning about landmarks, navigation routes, or temporal dynamics within the environment.

## A.2.3 Traffic Monitoring

The traffic monitoring videos in AVA-100 are sourced from the Bellevue Traffic dataset [7], which comprises continuous, fixed-camera recordings of real-world traffic scenes. This dataset is particularly well-suited for the study of long-term temporal dynamics, vehicle-pedestrian interactions, and congestion analysis.

For AVA-100, we selected two intersections: Bellevue\_150th\_Newport (spanning from 2017-09-11 03:08:29 to 2017-09-11 16:08:32) and Bellevue\_Bellevue\_NE8th (spanning from 2017-09-11 03:08:29 to 2017-09-11 15:08:32). These extensive, continuous recordings encompass a broad spectrum of traffic events across different periods of the day, including both peak hours and quieter intervals, thereby providing a rich and diverse dataset.

To construct QA pairs, we target the fine-grained traffic events, such as vehicle movements, pedestrian crossings, and congestion incidents. For example, whether a red car passed through the intersection between 4:30 and 4:40 and in which direction it traveled; the presence of pedestrians or cyclists at specific times. Such temporally anchored, detail-oriented QAs highlight the unique value of traffic monitoring videos for evaluating long-duration reasoning.

## A.2.4 Wildlife Monitoring

The wildlife monitoring videos in AVA-100 are sourced from publicly avail able YouTube live-streaming channels, which continuously capture activities in natural habitats through fixed outdoor cameras. Particularly, we select four sources. The first source is the Arkansas Critter Cam Channel [8], from which we used the video titled "Wildlife Live – African Waterhole 24/7", originally published on June 17, 2020. This stream features footage from a wildlife camera located in Arkansas, USA. The second source is the "Nature Live Cams" channel [26], which specializes in streaming diverse natural environments worldwide, including forests, rivers, and savannahs. We selected the video "African Safari Live 24/7 – Watering Hole and Savannah" and extracted two segments from its April 12, 2025 livestream: 05:03–11:03 and 17:49–23:49. These segments were concatenated to form one ultra-long video. We try to ensure the coverage of animal activities across different times of the day, from early morning to late night. It is worth noting that wildlife scenes are inherently random and unpredictable, resulting in key events occurring infrequently and at indeterminate times within long-duration videos, posing additional challenges for L4 video analytics systems.

## A.3 Prompts

In AVA-100, we employ a scenario-specific prompt design strategy, predicated on the view that prompts should be tailored to the deployment contexts of video analytics systems in order to optimize VLM performance by extracting salient information under varying conditions. For instance, prompts for first-person daily life videos are tailored to emphasize object interactions and activity sequences, whereas prompts for traffic monitoring footage prioritize vehicle trajectories, traffic flow, and pedestrian dynamics. Crucially, we regard prompt optimization as an integral component of system-level optimization within a fully VLM-driven video analytics framework. Thoughtfully crafted prompts can substantially mitigate redundant reasoning, enhance the efficiency of long-range temporal information extraction, and thereby elevate overall system performance.

The prompts employed in our experiments are detailed as follows.

![](images/8fc84f5a9d92ddd18f87df866c8c712b7f73edbf2ddb0d955ce27bd633b4d4af.jpg)  
Listing 1: Description generation prompt for Human Daily Activities Scenario

![](images/1dda52b6e30645c01c912067ce25981e0438a933d3684954afe1de1bf36ca473.jpg)  
Listing 2: Description generation prompt for City Walking Scenario

![](images/ed1fcdcea493752b15441581e2df3ab3e4ae2965ed32b991366174bee36f7029.jpg)  
Listing 3: Description generation prompt for Traffic Monitoring Scenario

![](images/48ca08bfc29e62690c376dd147ef4d5a675af258f5aafe25d5483893489b5b09.jpg)  
Listing 4: Description generation prompt for Wildlife monitoring Scenario