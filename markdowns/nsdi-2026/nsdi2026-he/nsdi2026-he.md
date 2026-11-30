USENIX

THE ADVANCED COMPUTING SYSTEMS ASSOCIATION

# Making Logic a First-Class Citizen in Generative ML for Networking

Hongyu Hè, Minhao Jin, and Maria Apostolaki, Princeton University https://www.usenix.org/conference/nsdi26/presentation/he

# This paper is included in the Proceedings of the 23rd USENIX Symposium on Networked Systems Design and Implementation.

May 4–6, 2026 • Renton, WA, USA

ISBN 978-1-939133-54-0

Open access to the Proceedings of the 23rd USENIX Symposium on Networked Systems Design and Implementation is sponsored by

King Abdullah University of

# Making Logic a First-Class Citizen in Generative ML for Networking

Hongyu Hè Princeton University

Minhao Jin Princeton University

Maria Apostolaki Princeton University

## Abstract

Generative ML models are increasingly popular in networking for tasks such as telemetry imputation, prediction, and synthetic trace generation. Despite their capabilities, they suffer from two shortcomings: (i) their output is often visibly violating well-known networking rules, which undermines their trustworthiness; and (ii) they are difficult to control, frequently requiring retraining even for minor changes.

To address these limitations and unlock the benefits of generative models for networking, we propose a new paradigm for integrating explicit network knowledge, in the form of firstorder logic rules, into ML models used for networking tasks. Rules capture well-known relationships among observed signals, e.g., that increased latency precedes packet loss. While the idea is conceptually straightforward, its realization is challenging: networking knowledge is rarely formalized into rules, and naively injecting rules into ML models often ham pers their effectiveness. This paper introduces NETNOMOS, a multi-stage framework that (i) learns rules directly from data (e.g., measurements); (ii) filters them to select semantically meaningful ones; and (iii) enforces them through collaborative generation between an ML model and a Satisfiability Modulo Theories (SMT) solver.

We show that NETNOMOS learns diverse, meaningful rules from four real-world datasets and is 1.6–6.5× more scalable than DuoAI, a state-of-the-art (SOTA) rule-learning method. By enforcing these rules on a generic GPT-2 model, NET-NOMOS achieves performance on par with or even surpassing specialized SOTA systems such as Zoom2Net and NetShare across three networking tasks: telemetry imputation, traffic forecasting, and synthetic data generation.

## 1 Introduction

Generative machine learning (ML) models are increasingly popular for networking tasks such as measurement imputa tion, prediction, and synthetic trace generation. Their appeal lies in their adaptability, their capacity to learn directly from abundant network data, and their efficiency during inference.

Despite their potential, generative models often fall short in networking applications. They lack the strict correctness guarantees essential for network operations and offer limited controllability, severely restricting their real-world utility. Consequently, they can make egregious errors that degrade downstream performance, erode user trust, and are notoriously difficult to fix. For example, even state-of-the-art (SOTA) synthetic generators might produce UDP packets with TCP flags, skewing network sketch evaluations, and frustrating operators. Worse, fixing these mistakes typically requires expensive fine-tuning or complete retraining, assuming a fix is even possible [29, 40, 69].

Infusing generative models with domain knowledge can steer them away from nonsensical outputs, guarantee compliance with established networking principles, and reduce training overhead by eliminating the need to learn basic rules purely from data. However, this infusion is exceptionally chal lenging. First, networking knowledge is rarely formalized in a machine-readable format. While written sources like RFCs could theoretically be converted into such a format [3], they typically only describe a single protocol in isolation, ignoring the complex cross-layer interactions of real-world networks. Second, enforcing rules within ML pipelines is non-trivial. Existing constraint methods are often either too rigid—stifling the model’s predictive ability (a known issue in large language models [72, 89])—or too loose, failing to provide meaningful guarantees. For example, best-effort enforcement in systems like NetDiffusion [40] still permits frequent rule violations, as we demonstrate in experiments (§7).

This paper introduces NETNOMOS<sup>1</sup>, a novel, modular pipeline for designing controllable network data generators that provide strict correctness guarantees. NETNOMOS bridges this gap by combining the predictive power of ML with the underlying formal rules governing network data.

NETNOMOS’s Knowledge Mining. Since formalized networking knowledge is scarce, we extract rules directly from data (e.g., packet headers, measurements), which naturally obey constraints dictated by protocols and deployment policies. Viewing data samples as feasible solutions to these hidden constraints, NETNOMOS automatically mines the underlying rules. To balance scalability and expressiveness, NET-NOMOS defines a first-order logic (FOL) grammar over observable variables and reduces the rule-learning task to the minimum hitting set problem [31].

NETNOMOS’s Filtering. A critical challenge is that rules learned purely from data can be coincidental and lack true semantic meaning. However, unlike opaque ML weights, logic rules are discrete and auditable. NETNOMOS uses LLMs—grounded in networking texts—to filter and select meaningful rules. By restricting the LLM to choose only from mathematically mined rules, we ensure that consistency guarantees are preserved.

NETNOMOS’s Knowledge Enforcement. NETNOMOS introduces a new approach to generation by embedding a Satisfiability Modulo Theories (SMT) solver directly into the language model’s token-by-token generation process. Unlike prior methods that bake rules into training or attempt post-hoc corrections, NETNOMOS provides strict guarantees with minimal invasion to the underlying model, preserving its fidelity. This inference-time enforcement also allows models to be easily repurposed for new tasks by simply swapping the rule set, eliminating the need for retraining.

We evaluate NETNOMOS’s ability to scalably learn meaningful rules and improve data generation across diverse datasets. To support this, we built and open-sourced new benchmarks for networking rules [32] alongside an extensive suite of baselines from three domains. Our results show that traditional database and ML approaches (e.g., FastDC [13,55], H-Mine [54], FlowChronicle [22]) lack the expressiveness needed to formalize network knowledge. Furthermore, NET-NOMOS is 1.6× to 6.5× more scalable than DuoAI [82], a SOTA, equally expressive rule-learning approach from the distributed systems domain.

Finally, we demonstrate the full NETNOMOS pipeline using a lightweight language model (GPT-2) across three use cases: telemetry imputation, synthetic data generation, and prediction. NETNOMOS reliably produces compliant network data—unlike heavily tailored SOTA systems (Zoom2Net [27], NetDiffusion [40], NetShare [84])—while matching or exceeding their performance metrics. Crucially, enforcing rules exclusively at inference is sufficient to tailor a single, basic GPT-2 model to all three tasks. This highlights the power of decoupling network knowledge extraction from ML inference, rather than relying on an opaque, end-to-end black box.

## 2 Motivation

We first examine two networking use cases that demand a neurosymbolic approach. While generative models have unlocked new capabilities for these use cases, they still require explicit knowledge infusion to be truly reliable. We then outline the fundamental pitfalls of prior designs that fail to effectively bridge machine learning and symbolic reasoning, hence fail to realize a truly neurosymbolic approach.

## 2.1 Motivating Use Cases

Synthetic data generation. Generative models can produce synthetic network traces (e.g., packet headers and timestamps) by learning the latent structures and dependencies in real traffic [12, 40, 42, 46, 84]. These synthetic data generators (SynGens) allow third parties to optimize downstream applications without accessing sensitive raw data. However, most SynGens rely on end-to-end pipelines that force the model to learn all networking rules purely from data. This approach is data-hungry, computationally expensive, and offers no correctness guarantees. For example, SOTA systems like NetShare generate UDP packets with TCP flags or DNS packets with out-of-range IPs, severely undermining user trust. While recent systems like NetDiffusion [40] attempt post-generation corrections to preserve semantics, they still commit glaring errors. As detailed in §6, we found that NetDiffusion frequently breaks sequence number continuity and mishandles TCP handshakes despite its explicit post-hoc constraints.

Telemetry imputation. Recent efforts improve softwarebased network monitoring by recovering fine-grained time series from coarse-grained telemetry [27]. This is possible because concurrent network signals (e.g., queue lengths, ECN marks, and retransmissions) act as correlated symptoms of underlying states like congestion. Zoom2Net [27] leverages generative models to learn these correlations and impute missing details. To improve trustworthiness, it incorporates domain knowledge via manually crafted symbolic rules. However, Zoom2Net’s pipeline has two major drawbacks. First, because rules are embedded in the training loss function, the model requires complete retraining for even minor rule adjustments, such as changing the input collection granularity. Second, its reliance on a small, manually curated rule set leaves room for basic errors. For example, when trained on Meta’s datacenter dataset to impute ingress bytes per millisecond, Zoom2Net occasionally generates ingress byte counts that are impossibly smaller than the retransmitted bytes in the same interval (§6).

## 2.2 Pitfalls in Generative ML for Networks

Existing approaches fail to integrate ML and formal reasoning for three key reasons:

End-to-end reliance. Driven by advancements like the attention mechanism [77], designers frequently use a single model to learn all correlations directly from data. While minimizing manual effort, this reliance makes systems uncontrollable and brittle. For instance, operators cannot instruct NetShare to obey basic handshake semantics and must entirely retrain Zoom2Net simply to swap an input signal.

![](images/8b6f9fc0c405c3cdc11b2a553330aa0e1c0176cc83b101cdafe6677ea7b385e4.jpg)  
Figure 1: (a): NETNOMOS finds rules that connect observable variables; these can stem from network principles, protocols, deployment decisions, or their combination. (b): NETNOMOS strikes a delicate balance between expressiveness and scalability in the trade-off space for learning network rules.

Limited rule coverage. Systems that do incorporate domainspecific rules typically include only a fraction of the necessary constraints. First, they rely on manually specifying rules, which will inevitably lead to poor coverage. Furthermore, many critical networking rules are either non-differentiable or too complex to encode in standard ML loss functions, strictly limiting systems like Zoom2Net to differentiable rules.

Knowledge competing with ML. Rules are frequently applied post-hoc to “correct” outputs, placing symbolic knowledge in direct competition with the ML model. This forces a binary choice between trusting the model or the rules. In NetDiffusion [40], for example, if post-processing cannot enforce a rule within a few iterations, the system defaults to the model’s output, inevitably yielding data that violates fundamental networking principles.

## 3 Overview

Motivated by the potential of infusing domain knowledge into ML for networking (a neurosymbolic approach), and informed by a clearer understanding of the pain points that deter designers from effectively integrating symbolic and neural components, our vision is to systematize this integration. The goal of this paper is to lay the foundations of a framework that automates rule discovery and seamlessly integrates these rules with generative models. Such a framework will empower network operators to (i) leverage the rich domain knowledge associated with networks in their systems because codifying it will not be a labor-intensive task; (ii) benefit from generative models while maintaining their control (for example, they can always add a rule); and (iii) avoid choosing between the correctness guarantees offered by domain knowledge (rules) and the predictive capability offered by ML. Next, we highlight the key insights that allow NETNOMOS to realize this vision. NETNOMOS mines rules directly from network data. We observe that the network itself can be seen as a datagenerating process constrained by underlying principles and rules (e.g., capacity limits, routing behavior, protocols) where measurements, packet traces, and other monitoring vectors are feasible solutions of these constraints [27,40,41]. Hence, NET-NOMOS reframes the problem of formalizing network knowledge into logic constraints from a manual, and error-prone task, to a constraint learning problem. At a high level, NET-NOMOS analyzes network data (e.g., measurements, packet headers) and infers rules (formulas over observable fields from data as variables). Observable variables (e.g., measurements, packet headers) obey rules that stem from protocol definition (e.g., TCP handshake), principles (e.g., packet drops happen after queue build-up), and deployment decisions (e.g., vantage point locations), but also from their combinations. These are the exact rules that NETNOMOS aims to find, as also illustrated in Fig. 1a. Observe that NETNOMOS cannot find all rules contained in RFCs or textbooks because they might connect variables that are not in the data, i.e., are not measured. Conversely, many of the rules NETNOMOS can find and stream from interactions across components cannot be mined from text, which typically explains concepts in isolation. By design, NETNOMOS produces rules that are easier to use for guiding ML models. These models are already limited to observable variables during training and are often tailored to specific deployments.

NETNOMOS reduces rule learning to the minimal hitting set problem. Treating the network as a constrained generation process introduces a trade-off between expressiveness and scalability. Capturing complex relationships requires logical expressiveness, but greater expressiveness enlarges the search space and hurts scalability. For instance, while most network rules can be expressed in first-order logic (FOL), learning arbitrary FOL rules is undecidable [6].

To address this challenge, NETNOMOS defines a constraint language Γ that restricts expressiveness to a guarded, finitedomain fragment of first-order logic (FOL). This fragment is expressive enough to capture useful rules, yet structured so that rule learning reduces to a minimal hitting set problem [65] (Fig. 2). Concretely, Γ ranges over a finite set of dataset variables with finite domains (e.g., fixed-bitwidth header fields, categorical fields, and bounded counters). Since all quantification in Γ is over this finite universe, each Γ-constraint can be grounded exactly by enumeration, yielding a propositional formula whose literals correspond to ground predicate instances (including ground arithmetic comparisons over bounded domains). This grounding is information-preserving under the finite-domain semantics, so satisfaction of a Γ-formula on a record is unchanged.

The resulting propositional clauses are combined into candidate constraints C as disjuncts. NETNOMOS mutates these candidates (e.g., by adding or removing clauses) and retains those consistent with the dataset while concise. We solve the search as a minimal hitting set problem (§4.5), followed by semantic filtering (§5).

![](images/8a12bb43c1d16a8d4e51297ecd94e8134d223a404e4ae9608d5bf8b3c0a7a151.jpg)  
Figure 2: NETNOMOS consists of three stages: Rule Learning, where NETNOMOS identifies the minimum set of constraints that are consistent with data $( i . e . ,$ , are consistent and strongest) after reducing the problem into the minimum hitting set problem; Rule Filtering, where an LLM (or a human) filters out some of the learned rules as meaningless; and Rule Enforcement: where an SMT solver enforces rules during the token-by-token generation of a language model by invalidating the tokens that if selected by the LM would result in an inconsistent output (e.g., a sequence of packets with header fields that violate protocol rules or an imputed fine-grained vector of measurements that defy network principles).

NETNOMOS interjects an SMT solver into the token-bytoken generation of a language model (LM). Instead of using knowledge for training or post-inference, NETNOMOS includes a true constraint solver that intersects the LM’s tokenby-token inference to guide it towards rule-compliant generation as shown in Fig. 2 top right. Tokens are illustrated as blue squares, with color intensity reflecting the probability assigned by the LM. Before each token is selected according to these probabilities by the model, the solver dynamically computes the set of valid next tokens based on the logic rules learned in earlier NETNOMOS steps and the sequence of tokens generated so far. This approach enables easy repurposing of LMs by modifying the rules that are applied during inference rather than retraining or fine-tuning. It also allows network operators to focus on defining useful rules without worrying whether they are differentiable, appear enough in training, or can be embedded in prompts. Finally, NETNOMOS enforces rules during inference in a minimally invasive way and preserves the statistical fidelity of ML-learned data distribution. The process of enforcing rules is explained in §6.

## 3.1 End-to-end View of NETNOMOS

To better understand NETNOMOS end-to-end, let’s consider an operator seeking to recover fine-grained (1ms) granularity ingress byte counts of server ports using coarse-grained (50ms) timeseries of congested, retransmitted, dropped, ingress, and egress packet counts. This is the imputation use case described in §2.1. Instead of using Zoom2Net [27], which requires the operator to manually write rules, the operator uses the first stage of NETNOMOS with two inputs: Meta’s dataset [26] and the set of variables among the observable ones (those in the dataset) that they believe are correlated. NETNOMOS first stage computes a set of non-redundant (later defined as strongest) constraints that are consistent with that dataset D. Let us assume that NETNOMOS first stage finds the following rules:

$$
\forall t , 0 \leq k < K : 0 \leq I _ { t + k } \leq \mathbf { B } \mathbf { W } ,
$$

$$
\forall t : { \mathrm { I n g r e s s } } _ { t } ^ { K } = \sum _ { k = 1 } ^ { K - 1 } I _ { t + k } ,\tag{R0}
$$

(R1)

$$
\forall t : { \mathrm { C o n g e s t i o n } } _ { t } ^ { K } > 0 \implies \exists 0 \leq k < K : I _ { t + k } \geq { \frac { 1 } { 2 } } \mathbf { B W } ,\tag{R2}
$$

$$
\forall t : \mathsf { C o n n e c t i o n s } _ { k } ^ { K } > \mathsf { T H } \implies
$$

$$
\big ( \mathtt { C o n g e s t i o n } _ { t } ^ { K } > 0 \vee \mathtt { I n R x m i t } _ { t } ^ { K } > 0 \big ) ,\tag{R3}
$$

$$
\forall t : \mathtt { E q r e s s } _ { t } ^ { K } > \mathtt { I n R x m i t } _ { t } ^ { K } + \mathtt { O u t R x m i t } _ { t } ^ { K } ,\tag{R4}
$$

where BW stands for link bandwidth and TH stands for connection count threshold for incast.

In the second stage, an LLM will filter out meaningless rules in our example, R4. The remaining constraints $\mathbf { C ^ { \prime } }$ are passed to an SMT solver, which computes the set of invalid tokens before each new layer of token generation. At each step, the SMT solver incorporates the tokens already generated into the constraint problem at hand. The output of NETNOMOS is an input Ingress byte sequence that follows logic rules enforced by the SMT solver and statistical properties enforced by the LM. Visually, NETNOMOS aims to constrain the generation to a region that is subject to learned rules (i.e., shaded region) in Fig. 5. Note that the ground truth is always within the shaded region, whereas Zoom2Net’s output is not.

## 4 Extracting Knowledge from Network Data

## 4.1 Formulation of Constraint Modeling

We view the network as a data-generating process constrained by rules arising from three sources: network principles, protocols, and deployment specifics. Each rule is expressed in formal logic as a symbolic constraint C. The network data D thus consists of examples that satisfy these constraints.<sup>2</sup> An example $e \in D$ depends on the data type: a flow record in NetFlow traces, a sequence of packet headers in PCAP traces, or a time series in performance measurements. C is consistent if it is satisfied by all examples: $D \models C$

Given a set C of consistent constraints, each constraint corresponds to a model set $\mathcal { M } ( C ) = \{ e \in D : e \mid = C \}$ . A constraint C is stronger than $C ^ { \prime }$ if $\mathcal { M } ( C ) \subset \mathcal { M } ( C ^ { \prime } )$ , and two constraints $C , C ^ { \prime }$ are equivalent if $\mathcal { M } ( C ) = \mathcal { M } ( C ^ { \prime } )$ . A constraint is in its strongest form if there is no non-equivalent $C ^ { \prime } \in \mathbf { C }$ such that $\mathcal { M } ( C ^ { \prime } ) \subset \mathcal { M } ( C )$ . Formally, C is strongest iff $\forall C ^ { \prime } \in \mathbf { C } , C ^ { \prime } \not \equiv C \Longrightarrow \mathcal { M } ( C ) \subset \mathcal { M } ( C ^ { \prime } )$

A constraint C is redundant if there exists some $C ^ { \prime } \in \mathbf { C }$ with $C ^ { \prime } \left| = C \right.$ , in which case C adds no new information beyond what is already entailed by $C ^ { \prime }$ . Equivalently, redundancy arises whenever $\mathcal { M } ( C ) \supseteq \mathcal { M } ( C ^ { \prime } )$ . Therefore, a constraint is nonredundant precisely when it is maximally strong: it cannot be replaced by a strictly stronger consistent constraint while preserving equivalence.

Each C captures relationships among fields in D, which we treat as variables V, such as, source/destination IPs and ports, frame/packet/segment sizes, or ECN marked bytes in collected measurements. Relationships among V can be complex, as they arise from various sources shown in Fig. 1a. Capturing these intricate relationships in a concise and straightforward way requires C to be expressed in first-order logic (FOL).

Goal. Given a network dataset D and its variables of interest V, we aim to learn a minimal constraint theory, defined as ${ \mathrm { T h } } ( \mathbf { C } ) : = \bigwedge _ { C \in \mathbf { C } ^ { \prime } } C ,$ where $\mathbf { C } ^ { \prime } \subseteq \mathbf { C }$ is the subset of consistent and strongest constraints. This formulation ensures that $\mathrm { T h } ( \mathbf { C } )$ avoids thousands of weaker reformulations of the same constraint, which contribute no additional information.

⟨type⟩ ::= τ ∈ {TIME,SIZE,ID,FLAG,COUNT}   
⟨variable⟩ ::= v<sup>⟨type⟩</sup> ∈ V   
$\begin{array} { r l r } { \langle \mathrm { i n d e x } \rangle \qquad } & { { } \mathrel { \mathop : } = } & { 0 \mathbin { \left| \begin{array} { l } { 1 } \end{array} \right| } \dots \mathbin { \left| K - 1 \right. } } \end{array}$   
$\begin{array} { r l r l } { \langle \mathtt { s v a r } \rangle } & { { } \quad } & { } & { { } \quad : : = } & { \langle \mathtt { v a r i a b l e } \rangle ^ { \{ \langle \mathrm { i n d e x } \rangle \} } } \end{array}$   
$\begin{array} { r l r } { \langle \mathsf { c o n t e x t } \rangle \quad } & { { } \quad } & { \mathrm { : : = } \quad \{ \langle \mathsf { s v a r } \rangle ( , \langle \mathsf { s v a r } \rangle ) ^ { * } \} } \end{array}$   
⟨constant⟩ ::= D(V) ∪ B(D)   
$\begin{array} { r l r } { \langle \mathsf { o p e r a t o r } \rangle } & { { } } & { \because = \mathrm { ~  ~ \nabla ~ } + | \mathsf { \nabla \times } | < | \mathsf { \nabla } > | \leq | \ge | = | \ne } \end{array}$   
⟨connective⟩ ::= ∨ | ∧ | =⇒   
⟨aggregator⟩ ::= max | min | ∑ | avg   
⟨avar⟩ ::= ⟨aggregator⟩(⟨svar⟩<sup>+</sup>)   
⟨lhs⟩ [⟨constant⟩⟨operator⟩]⟨svar⟩<sup>⟨type⟩</sup>   
⟨term⟩ ::= ⟨constant⟩   
| $[ \langle \mathsf { c o n s t a n t } \rangle \langle \mathsf { o p e r a t o r } \rangle ] \langle \mathsf { s v a r } \rangle ^ { \langle \mathsf { t y p e } \rangle }$   
⟨rhs⟩ ::= $\left. \mathrm { t e r m } \right. \big | \left[ \langle \mathrm { c o n s t a n t } \rangle \langle \mathrm { o p e r a t o r } \rangle \right] \left. \mathrm { a v a r } \right.$   
⟨predicate⟩ $( \ \langle \mathtt { l h s } \rangle ^ { \tau } \ \langle \mathtt { o p e r a t o r } \rangle \ \langle \mathtt { r h s } \rangle ^ { \tau } \ )$   
⟨pred\_lit⟩ ::= [¬]⟨predicate⟩   
⟨predicates⟩ ::= ⟨pred\_lit⟩ ( ⟨connective⟩ ⟨pred\_lit⟩ )<sup>∗</sup>   
⟨qf⟩ ::= ⟨predicates⟩   
⟨qblock⟩ ::= ε   
| ∀ ⟨context⟩ | ∀ ⟨context⟩ ∃ ⟨svar⟩   
⟨constraint⟩ ::= ⟨qblock⟩ : ⟨qf⟩  
Table 1: Grammar Γ for the phrase structure of network rules with context window $K ,$ and user-defined aggregations (shaded). Well-formedness of Γ requires that variables in ⟨lhs⟩ and ⟨rhs⟩ of a predicate share the same type τ.

Complexity. Learning FOL formulas from D is an undecidable problem, and therefore, one has to restrict FOL to a decidable fragment, e.g., the Bernays-Schönfinkel class [64]. Learning a minimal constraint theory even within a decidable fragment is NP-complete [20, 36, 50]. Consequently, the effectiveness of a rule-leaning method comes down to the efficiency of its search algorithm operating in a huge combinatorial space.

## 4.2 Expressive Grammar for Network Data

Rich expressiveness. Within the decidable fragment of FOL, we define the grammar Γ such that it is sufficiently expressive to capture most network rules observable from data.

Table 1 summarizes the phrase structures of Γ. It supports arbitrary combinations of variables and constants as terms, together with a variety of arithmetic operations. While being flexible, Γ tags every $\nu \in V$ with one of five types and enforces type checking on predicates. This typing avoids meaningless constraint candidates, for example, FlowBytes > Duration, where FlowBytes is of type COUNT while Duration is of type TIME. Constants in Γ come from two sources: (1) known variable domains D(V) derived from existing documentation/specifications, and (2) background knowledge $\mathcal { B } _ { D }$ obtained via profiling. By default, Γ includes a set of wellknown constants (e.g., ports, protocols, valid combinations of TCP flag bits). For variables without predefined domains, NETNOMOS extracts constants directly from D: it selects the top-10 most frequent values for discrete V, and for continuous V, the five quartiles plus the 90th percentile (p90). Finally, Γ supports user-defined functions such as numerical aggregations. During evaluation on a concrete record (or context window), we treat these functions as uninterpreted operators and compute their outputs directly, without applying symbolic rewriting or additional constraints.

Restrictions. Without restrictions, a constraint grammar leads to an unbounded search space of candidate formulas [15]. Even with bounded arity a (number of variables), the predicate space $\mathcal { P }$ grows as $| \mathcal { P } | = O ( r | V | ^ { 2 } )$ ), where r is the number of operators. The corresponding formula space $\mathcal { F }$ then explodes doubly exponentially, $| \mathcal { F } | = 2 ^ { | \mathcal { P } | }$ . An overly general grammar design leads to such intractable complexity. Therefore, it is imperative to specialize Γ by enforcing restrictions on its phrase structure, so that the search space becomes tractable while still expressive enough to capture most observable network rules.

Γ imposes two main restrictions on constraint candidates. First, predicates may only contain terms with a single variable on one side of the operator and a single or aggregated variable on the other side. We observe that such this form of predicates is sufficient in capturing most relationships we can observe from four diverse network datasets (Table $2 , 5 \mathrm { - } 7 )$ This restriction limits the size of the predicate space $( | \mathcal { P } | )$ which in turn bounds the combinatorial search space of all possible constraints, i.e., $O ( 2 ^ { | \mathcal { P } | } )$ . Moreover, it confines the computation domain to Linear Rational Arithmetic (LRA), which keeps Γ decidable [9]. Second, the quantifier ∃ may only appear after ∀ within the context size K. In other words, Γ disallows global ∃ quantification; instead, ∃ is only effective within K consecutive observations. We impose this restriction for two reasons: (1) evaluating ∃ is prohibitively expensive, even within a limited time window (e.g., a protocol execution [30, 82, 83]); and (2) network data D typically contains millions of records and is unbounded in time $( i . e .$ , does not have the notion of a single run/execution), making global existential learning impractical.

We argue that the two restrictions do not fundamentally undermine the expressiveness of NETNOMOS. In practice, the wide variety of predicates $( | \mathcal { P } | )$ supported by Γ still reaches the thousands even with restrictions, whereas prior work [13, 43, 47, 55, 83] supports fewer than 100 predicates. Moreover, while global existential properties are valuable, network operators rarely analyze them in practice since doing so requires substantial compute and/or memory [24, 26, 34, 45, 85, 87].

## 4.3 Limitations of Existing Work

Existing methods for learning logical rules fall into two categories: data profiling and protocol invariant learning. The former lacks expressiveness, while the latter fails to scale to the complexity of network data.

Decades of work in data profiling (e.g., association rule learning [54,79,86], functional dependency discovery $[ 5 2 , 5 3 ] )$ has produced methods with limited formal grammars. These methods cannot capture the diversity of network rules. As shown in Fig. 6a, their expressiveness bounds the rules they can learn, preventing full coverage of network behaviors.

Protocol learning methods (e.g., I4 [47], FOL-IC3 [43], DistAI [83], SWISS [30], DuoAI [82], Basilisk [88]) are expressive but unsuitable for network data. They face three fundamental limitations. First, they assume protocol models are known and use these as ground truth with verifiers like IVy [51]. NETNOMOS, in contrast, has no model of the entire network. Second, they rely on direct input-output traces from simulation. NETNOMOS operates in a passive setting, learning only from collected traces. Without interactive feedback, learning an equivalent automaton is provably infeasible [2]. Third, they are designed for learning one protocol at a time. This assumption restricts their predicate space $\mathcal { P }$ to variables of a single entity, keeping $| \mathcal P |$ small. Network data D is heterogeneous, containing many entities and their interactions. As a result, NETNOMOS ’s predicate space is 2–15× larger, and since the search space is exponential in $| \mathcal P |$ , scalability becomes the key barrier. As shown in Fig. 6b, a SOTA protocol learning method learns only a fraction of benchmark rules, while NETNOMOS learns nearly all within the same time budget.

## 4.4 From Constraints to Hitting Sets

Prior work enumerates the formula space $\mathcal { F } .$ . This approach does not scale for two fundamental reasons. First, evaluating the strength of each candidate constraint requires scanning all examples. The cost is $O ( | D | \cdot 2 ^ { | \mathcal { P } | } )$ ). In networking, |D is often in the millions. Second, instantiating all constraints at the same strength causes exponential level-wise growth. Weakening produces more candidates at the next level than the current level provides. For example, if $P _ { 1 } \lor P _ { 2 }$ is too strong (where $P _ { i }$ are predicates), weakening by adding $P _ { 3 }$ yields $| \mathcal P |$ new candidates to evaluate.

NETNOMOS takes an indirect route, reducing the search for strongest constraints to a Minimal Hitting Set problem [13,65]. We design Γ so that all variables range over finite domains (e.g., bounded counters, finite-width header fields, and a finite context window K). Under these finite-domain semantics, any Γ-constraint can be grounded exactly by enumerating quantified variables, yielding a finite Boolean formula whose literals are ground predicate instances (including ground arithmetic comparisons). This grounding is information-preserving for

Γ and enables solving the search via hitting set. Thus every constraint C can be represented as a set of clauses in propositional logic, $e . g . , C = \left( c _ { 0 } \vee c _ { 1 } \vee c _ { 2 } \right) \equiv \left\{ c _ { 0 } , c _ { 1 } , c _ { 2 } \right\}$ . A clause is composed of one or more propositions, $e . g .$ ., protocol is TCP: $\mathsf { E q } ( \mathsf { P r o t o } , T C P )$ . Fewer clauses mean a stronger constraint: $C ^ { \prime } = \{ c _ { 0 } , c _ { 2 } \}$ is stronger than $C , i . e . , C ^ { \prime } \vdash C$ . Each clause c satisfies a subset of examples. Define its evidence set as $\textstyle E _ { c } : = \bigcup _ { e } ^ { D } e \left| = c \right.$ . All clauses in a consistent C together must satisfy D. Equivalently, $C | = D \Longleftrightarrow ( \bigcup _ { c } ^ { C } E _ { c } = D )$

Intuitively, learning a consistent constraint means finding clauses whose evidence sets include D. This process reduces to the Hitting Set problem: given a set of clauses, find a subset H of size at most s whose evidence sets together “hit” all examples in D. The bound s limits the number of clauses a constraint may contain.

Theorem 1. Learning a consistent constraint C on examples D is equivalent to finding a hitting set H ofclauses whose evidence sets hit $D . ^ { 3 }$

A hitting set H is minimal if no proper subset of H is also a hitting set. In that case, $C : = \Lambda _ { c } ^ { H }$ c uses the fewest possible clauses and is therefore the strongest:

Lemma 2. A minimal hitting set corresponds to a constraint that is the strongest.

This reduction gives NETNOMOS two scaling advantages. First, it avoids exhaustive per-candidate evaluation on D. As explained in $\ S 4 . 5$ , NETNOMOS scans D once to construct evidence sets, yielding complexity $O ( | D | \cdot | \mathcal { P } | )$ instead of $O ( | D | \cdot 2 ^ { | \mathcal { P } | } )$ . Second, it traverses the search space without level-by-level instantiation by strength, thereby avoiding exponential search space explosion. Next, we explain the learning process step by step.

## 4.5 Rule Learning Method of NETNOMOS

Search space projection. The first step of the learning process is constructing the search space. NETNOMOS starts by populating the space $\mathcal { P }$ of FOL predicates that are allowed by $\Gamma \colon \mathbf { \bar { \mathcal { P } } } : = \mathbf { \bar { \{ I } n g r e s s }  _ { t } ^ { K } = \sum _ { k = 0 } ^ { \bar { K } - 1 } I _ { t + k }$ <sub>k</sub>, Ingress<sup>K</sup><sub>t</sub> > $\textstyle \sum _ { k = 0 } ^ { K - 1 } I _ { t + k } ,$ , Congestion $\mathsf { \Pi } _ { { t } } ^ { K } = 0$ , Congestio $\mathbb { 1 } _ { t } ^ { K } > 0 , \exists \mathbf { 0 } \leq k <$ $\begin{array} { r } { K - 1 : I _ { t + k } \geq \frac 1 2 \mathbf { B } \mathbf { W } , \ldots \} } \end{array}$

Then, NETNOMOS propositionalizes $\mathcal { P }$ by projecting all predicates therein to propositional clauses $( \mathcal { C } )$ . Specifically, this process unrolls quantifier ∃ in FOL and translates aggregation functions to basic propositions:

(c<sub>0</sub>)

$$
\begin{array} { r l } & { \mathcal { C } : = \{ \mathrm { E q } ( \mathrm { I n g } \mathrm { r e s s } _ { t } ^ { K } , I _ { t } + I _ { t + 1 } + \cdots + I _ { t + K - 1 } ) , } \\ & { \quad \mathrm { G t } ( \mathrm { I n g } \mathrm { r e s s } _ { t } ^ { K } , I _ { t } + I _ { t + 1 } + \cdots + I _ { t + K - 1 } ) , \ \ldots } \\ & { \quad \mathrm { E q } ( \mathrm { C o n g e s t i o n } _ { t } ^ { K } , 0 ) , } \\ & { \quad \mathrm { G t } ( \mathrm { C o n g e s t i o n } _ { t } ^ { K } , 0 ) , \ \ldots , } \\ & { \quad ( \mathrm { G e } ( I _ { t } , 6 ) \vee \mathrm { G e } ( I _ { t + 1 } , 6 ) \vee \ldots \vee \mathrm { G e } ( I _ { t + K - 1 } , 6 ) ) , } \\ & { \quad \ldots \} , } \end{array}\tag{c<sub>2</sub>}
$$

(c<sub>5</sub>)

where constants are materialized in Gbps for simplicity.

This process produces a clause space $\mathcal { C }$ , from which constraint formulas are constructed.

Building evidence sets. For each $c \in \mathcal { C } .$ , NETNOMOS builds an evidence set $E _ { c }$ containing indices of all examples satisfying $c \colon \forall i \in E _ { c } : D _ { i } \lceil = c$ . In Fig. 3, six clauses $c _ { 0 } - c _ { 5 }$ and five examples (0–4) yield six sets $E _ { 0 } \mathrm { - } E _ { 5 }$ . For example, all examples satisfy $c _ { 0 } ,$ while only $D _ { 3 }$ satisfies $c _ { 1 }$ . This step runs in $O ( | D | \cdot | \mathcal { P } | )$

Finding minimal hitting sets. NETNOMOS then solves the minimal hitting set problem using branch and bound $( \operatorname { F i g } . 3 )$ Clauses are ranked by cover, the number of uncovered examples they hit: Cover $\cdot ( c ) = \mid E _ { c } \setminus \bigcup _ { c ^ { \prime } } ^ { H } E _ { c ^ { \prime } } \mid$ . The highest-cover clause becomes the pivot. For example, $c _ { 0 }$ is chosen first, producing $H = c _ { 0 }$ which hits all examples and forms a valid hitting set. Unhit examples are tracked as $M = D \setminus \bigcup _ { c \in H } E _ { c }$ When $M = 0 , H$ is valid; otherwise, NETNOMOS branches on new pivots. For instance, branching on $c _ { 5 }$ yields $M = \{ 1 , 2 \}$ and further branching on $c _ { 2 }$ produces another hitting set $\{ c _ { 5 } , c _ { 2 } \}$ . Non-minimal sets, such as $\left\{ c _ { 5 } , c _ { 4 } , c _ { 2 } \right\}$ , are discarded. Bounding search. To prune, NETNOMOS computes the maximum possible cover $\Psi { = } \operatorname* { m a x } _ { c } \mathbf { C o v e r } ( c )$ and stops search when $s - | H | < | M | / \Psi .$ , where s is the maximum formula size. This optimistic bound prevents exploring subtrees that cannot yield valid sets.

Minimal constraint theory & proof system. The process yields minimal hitting sets such as $\{ c _ { 0 } \}$ and $\{ c _ { 5 } , c _ { 2 } \}$ , which correspond to constraints R1 and R2:

$$
\begin{array} { c } { { \left\{ c _ { 0 } \right\} \mapsto c _ { 0 } \equiv C 1 \equiv \mathrm { R 1 , ~ a n d } } } \\ { { \left\{ c _ { 5 } , c _ { 2 } \right\} \mapsto \left( c _ { 5 } \vee c _ { 2 } \right) \equiv \left( \neg c _ { 5 } \implies c _ { 2 } \right) \equiv C 2 \equiv \mathrm { R 2 } . } } \end{array}
$$

NETNOMOS then constructs a constraint theory ${ \mathrm { T h } } ( \mathbf { C } ) =$ $\scriptstyle \bigwedge _ { C \in \mathbf { C } } C$ and supports reasoning with the Fitch proof system [23], which is sound and complete for propositional clauses. Given a query $q ,$

$$
f _ { \mathrm { F i t c h } } : q \mapsto \{ { \mathsf { T } } , \bot , ? \} = \mathrm { T h } ( \mathbf { C } ) \vdash q ,\tag{1}
$$

where $f _ { \mathrm { F i t c h } }$ returns ⊤ if q is derivable from $\mathrm { T h } ( \mathbf { C } )$ , and ⊥ if it creates a contradiction, and $? \operatorname { i f } q$ is contingent. Thus, all derived constraints are correct, and all entailed constraints are derivable.

![](images/c9b6b7eeebb25cd32a79fa2f75cdcc9983389955417f7ff4e43d1208be01a7f4.jpg)  
Figure 3: NETNOMOS learns complex FOL constraints by systematically finding minimal hitting sets.

![](images/2f7daeda55e4996cea801b8b9bd9a88cee81329ad25d83246de2ffb40f991dd2.jpg)  
Figure 4: NETNOMOS invokes a solver during inference to filter out invalid tokens that will cause rule violations.

## 5 Semantic Filtering

A learned constraint can be syntactically valid but semantically meaningless (for example, R4). This occurs because NETNOMOS, like all rule-learning methods, reasons about syntax but not meaning. The problem is severe: thousands or even millions of valid formulas may align with the data [4, 30, 47, 55, 82, 83], and the issue grows with grammar expressiveness.

The consequences are twofold: (1) reduced interpretability of the learned rules, and (2) heavy overhead when applying or enforcing them. Although experts can often spot meaningless rules, manually filtering such large sets is infeasible.

NETNOMOS addresses this challenge using large language models (LLMs).<sup>4</sup> While LLMs can hallucinate, the risk here is bounded: (1) they only filter rules already valid with respect to the data, and (2) they are tasked with semantic reasoning, not generation, which plays to their strength.

The semantic filter (Fig. 2) takes as input the constraints learned by NETNOMOS. It first interprets raw SMT-LIB formulas into logical expressions with semantic values. For example, (assert (forall ((e Flow)) (=> $\begin{array}{c} \begin{array} { l l l l l l } { \mathit { \left( \mathrm { n o t } \right)} } & { \mathit { \left( \mathrm { = } \right } } & { \mathit { \left( \mathrm { P r o t o } \ \Theta \in \right) } } & { 6) } & { \mathit { \left( \mathrm { = } } } & { \mathit { \left( \mathrm { F } \mathrm { 1 } \mathsf { a g s } \ \Theta \Theta \left( \right) \ 0 \right) \ \right) } } \end{array}   \end{array}$ ) becomes "∀e : e.Proto ̸= TCP ⇒ e.Flags = 0/" (Rule #6, Table 6). This can also be translated into plain English, though experiments (Fig. 7) show no added benefit for filtering. Next, NETNOMOS queries an external LLM with the interpreted rules and an instruction to identify semantically meaningful ones.<sup>5</sup> The LLM can also be augmented with lightweight tools such as web search or retrieval-augmented generation (RAG) over RFCs, specifications, and related papers. Rules marked as meaningful are kept; the rest are discarded.

![](images/3d64c9c56211fb0501190e09a5871cc958a87dacd82eba58f7ca9e4ece81f215.jpg)  
Figure 5: (Upper) NETNOMOS enforces learned rules at inference time, guaranteeing that model outputs remain within the feasible region defined by constraints. (Lower) In contrast, outputs of Zoom2Net [27] frequently exceed the boundaries.

As shown in Fig. 7, this approach is highly effective. Leveraging the interpretability of NETNOMOS ’s rules, the semantic filter removes meaningless rules with over 98% precision and under 0.73% false positive rate.

## 6 Rule Enforcement

We present NETNOMOS ’s inference-time rule enforcement. The method interleaves with the LM’s token-by-token decoding and steers generation toward rule-compliant outputs (Fig. 4). An SMT solver adds some latency, yet it lets NET-NOMOS combine neural and symbolic reasoning. Symbolic reasoning enforces diverse constraints, including arithmetic and non-differentiable ones, without manual rule checks by operators. At the same time, NETNOMOS preserves the benefit of statistical learning by intervening only when needed.

Example. Consider imputing $[ I _ { 0 } , \ldots , I _ { 4 } ]$ under constraints R0–R2. After the LM emits a complete value $( e . g . , I _ { 2 }$ at 1 ), NETNOMOS calls the solver with all three constraints, instantiated with the values generated so far. This partial instantiation identifies which constraints are active and what they imply for the next symbol. If a rule such as R2 is already satisfied by earlier values, NETNOMOS deactivates it when computing the feasible region for $I _ { 3 }$ . If not, the solver uses all relevant rules to derive the valid range for I ( 2 ). NETNOMOS then prunes any candidate value of $I _ { 3 }$ that lies outside this region ( 3 ). The chosen value $( e . g . , I _ { 3 } = 3 9 )$ is therefore guaranteed to satisfy all constraints ( 4 ). With aggregation rules such as R1, the feasible region may collapse to a single value, which the LM then emits ( 5 ).

Fine-grained, minimally invasive control. A key challenge is granularity mismatch: The LM generates opaque tokens from a tokenizer, while the solver reasons over interpretable variables such as ingress bytes or ECN markings. For example, the solver may require $I _ { 4 } = 6$ to satisfy R2, while the LM’s vocabulary may not contain a standalone token "6". Instead, the digit may appear only inside subword tokens such as $" 0 6 2 "$ or $" \_ 6 "$ . This mismatch can force invasive control that harms generation quality [5, 25, 57].

NETNOMOS resolves this mismatch with per-field vocabularies and character-level control. For each variable in the dataset, NETNOMOS instantiates a field-specific vocabulary. For numerical fields (e.g., ingress volume, packet count), NET-NOMOS treats numbers as plain text [63] and uses characterlevel tokenization [73], generating digits one by one. For categorical fields (e.g., protocols, ports), NETNOMOS tokenizes entire values as single units. For example, TCP is never split into T and CP. This design gives NETNOMOS control that is at least as fine as the solver’s variable granularity.

During inference, NETNOMOS builds token transition systems on the fly. Given solver-derived feasible ranges, it constructs a labeled transition system [14,75,76] across variables and an unlabeled one within the digits of a numerical variable. The current state corresponds to the last emitted token, and the next states include all tokens that keep the partial value within the feasible region. Fig. 5 shows this process in action. NETNOMOS keeps imputed values within the valid (shaded) region at every step, while outputs of Zoom2Net [27] frequently exceed the boundaries.

![](images/73062886ae017026659173df571ae016c2a24b4856a0d6bdc0669e25c484b097.jpg)  
(a)

![](images/6b242d630ba0b8ffc327d9b8cfb15e38e28d92c4bf7e59b9289a439b64de84f8.jpg)  
(b)  
Figure 6: (a): NETNOMOS is much more expressive in capturing network rules than existing SOTA methods from other domains. Theoretically, Γ can express all benchmark rules $( \ S 7 . 1 )$ and its coverage result is bounded by scalability. (b): NET-NOMOS outscales DuoAI, achieving >75% rule coverage in half the time and up to 6.5× better scalability compared to DuoAI. NETNOMOS enables practical learning of complex real-world network rules from data within a reasonable time budget. (Full results: Fig. 11, 12. Appendix F, G).

## 7 Evaluation

Our evaluation answers the following questions:

E1.1 Can NETNOMOS learn complex network rules that require sufficient grammatical expressiveness?

E1.2 Is NETNOMOS more scalable than equally expressive SOTA rule-learning methods?

E2. Can NETNOMOS reliably filter out syntactically valid but semantically meaningless rules?

E3. Can the same GPT-2 model, without retraining or finetuning, achieve on-par performance for distinct tasks (imputation, generation, prediction) with SOTA systems tailored to each task, only by enforcing rules at inference?

Testbed setup for the experiments is reported in Appendix N.

## 7.1 Benchmark Rulesets

Rule learning rulesets. To address E1.1 and E1.2, we curate a comprehensive benchmark ruleset for each dataset to compare NETNOMOS against baseline rule-learning methods. We leverage the benchmark rules from prior papers on the corresponding datasets, as well as from RFCs and IANA standards. As shown in Table 2 in Appendix B, these rulesets together cover all three types of network rules (Fig. 1a). We manually translate the rules into formal logic; example rules and their semantics are presented in Tables 5–7 in Appendix C. For all datasets, we set the formula size limit to 12 for NETNOMOS. Rule filtering rulesets. To answer E2., we build rulesets that contain both meaningful and meaningless rules for evaluating the semantic rule filter of NETNOMOS. Meaningful rules are consistent by definition, while not all consistent rules are meaningful (§4.1). We generate meaningless rules from the benchmark rulesets (Table 2). The benchmark rules are both consistent and meaningful. To create meaningless ones, we apply Semantic Fusion [80]. Specifically, we mix the premises and conclusions of logical implications. For example, given two benchmark rules $X \implies Y$ and $Z \Longrightarrow Q .$ we construct $X \implies Q$ and $Z \implies Y$ . We then evaluate these fused rules on the corresponding datasets. The ones that remain consistent with the network data are treated as meaningless rules. This process produces cases such as ${ \mathrm { S r c P t } } = 8 0 \Longrightarrow { \mathrm { S r c P t } } \neq 4 3 3$ , which is consistent but meaningless. Table 3 in Appendix D summarizes the resulting rulesets used for evaluating the semantic filter.

## 7.2 Rule Learning

Baselines. We compare NETNOMOS with representative rule-learning methods from three domains: logic programming (LP), databases (DB), and machine learning (ML). Specifically„ we evaluate LP-based DuoAI [82]; DB-based FastDC [13, 55] and H-Mine [54]; ML-based FlowChronicle [18] and Decision tree (DT). Details are provided in Appendix E.

Metric. We evaluate the coverage of all rule-learning methods on the benchmark rulesets (§7.1). We run NETNOMOS, as well as baselines, for 24 hours on each dataset. We then collect their learned rules C and feed them into NETNOMOS’s proof system (Eqn. 1) for evaluation. We then query the proof system with each benchmark rule. A rule is counted as learned if the system returns ⊤ (i.e., the benchmark rule is derivable from Th(C)). Otherwise, we consider that rule as not learned, i.e., the result is ? or ⊥. Rule coverage is then computed as: $\mathrm { C o v e r a g e } = \frac { \# } { \mathrm { T o t a l } \# }$ # of learned rules of rules in benchmark

Expressiveness results. We first evaluate the expressiveness of NETNOMOS. All baselines, except for DuoAI, are limited in expressiveness; that is, their underlying rulelearning methods cannot capture all types of network rules in the benchmarks. Fig. 6a compares NETNOMOS against these expressiveness-bounded methods (full results shown in Fig. 11, Appendix F). NETNOMOS is able to capture nearly all benchmark rules, missing only 2 rules in the Netflix benchmark and 6 rules in MAWI. The grammar Γ of NETNOMOS can, in principle, express all benchmark rules. The few rules not learned are long and complex protocol rules that exceed the current scalability of NETNOMOS. Improving scalability to cover such rules is an avenue for future work.

Scalability results. Fig. 6b depicts the rule coverage and running time for NETNOMOS and DuoAI (full results in Fig. 12, Appendix G). Both methods are bound by scalability rather than expressiveness. Within the first 12 hours, NETNOMOS achieves over 75% coverage on all four benchmarks, while DuoAI reaches at most 60% coverage after 24 hours. The advantage of NETNOMOS is most pronounced on the Netflix and MAWI benchmarks, where constraint sizes are mostly larger than 8: here, NETNOMOS scales 5.7–6.5× better than

![](images/74277e1c90225896519c4c162ee6d797c188c6d841312664a096ac466ce3656f.jpg)  
Figure 7: NETNOMOS’s filtering stage can effectively avoid carrying meaningless (albeit consistent) rules to the next stage, achieving a 9.2% FPR. NETNOMOS also integrates simple interpretation (Interpreted\*) and lightweight tools with the LLM such as web search or RAG, which leads to >98.1% precision and <0.73% FPR. (Full results: Fig. 13, Appendix I)

DuoAI. In contrast, the CIDDS and MetaDC benchmarks consist mostly of smaller constraints of size less than 5, where the gap is relatively narrower.

## 7.3 Rule Filtering

We use the GPT-4.1 API from OpenAI as the LLM component of NETNOMOS’s semantic filter. The API is invoked with a fixed prompt (shown in Appendix M). Each query appends the rules in one of three forms: Raw formulas in SMT-LIB format, Interpreted formula expressions, or plain English translations.

Metrics. We collect the indices of rules that the LLM marks as meaningful. From these results, we compute recall (TP / (TP + FN)), precision $\left( \mathrm { T P } / \left( \mathrm { T P } + \mathrm { F P } \right) \right)$ , and false positive rate (FP / (FP + TN)) with the following definitions:

(TP) True positives: correctly identified meaningful rules.   
(FP) False positives: meaningless rules wrongly marked.

Results. Fig. 7 shows the performance of NETNOMOS’s semantic filtering (full results in Fig. 13, Appendix I). Even raw logic formulas (Raw) achieve 82.5% precision with only 9.2% FPR. Interpreting the raw SMT-LIB format as logical formulas with semantic values further improves performance: precision rises by 5.9% (from 86.4% to 91.5%), and FPR drops by 633.6% (from 6.9% to 0.82%). We then improve filtering by enabling web search and giving the LLM access to a vector database that indexes relevant documents such as protocol RFCs [7,8,16,17,19,33,58–60,74,78] and dataset-related papers (e.g., [11, 39, 66–68]). With this lightweight tool use, the semantic filter reaches at least 98.1% precision and at most 0.73% FPR. Translating formulas into plain English provides no additional gain, which indicates that NETNOMOS ’s interpretable rules are already sufficient for reliable selection. The filtering performance on MetaDC is slightly lower since there is little standard documentation on network principles compared to the abundant protocol specifications.

The main drawback of this approach is recall: even with interpretation and tool use, recall across all four datasets remains below 76.1%. In practice, the LLM is more likely to reject a rule as meaningless, even when given supporting resources. We argue that this conservative behavior is beneficial. NETNOMOS often learns thousands of syntactically valid rules (Table 4 in Appendix H). Enforcing all of them during model inference would put excessive strain on the solver and increase latency. High precision in filtering therefore reduces overhead and ensures practical deployment. We acknowledge the recall limitation but improvements in LLM performance are likely to strengthen filtering in the future.

![](images/3b502588178ca9240ebd6da05a2490b25bd61671e26728be14e3c10f3cbdd827.jpg)  
Figure 8: NETNOMOS generates synthetic data of higher fidelity, achieving both lower JSD and EMD across four datasets compared to NetShare [84], NetDiffusion [40], FlowChronicle [18], and other generative ML models. For the Netflix and MAWI datasets, the EMD values are truncated to improve the visibility of the lower range. Average (Avg.) JSD and EMD values are computed without considering the maximum. (Full results are reported in Fig. 14, Appendix J.)

![](images/2599c11435120d436b9d47ba2c908d422cad8fe959f3d2e374b97bb6a4e7e1ab.jpg)  
Figure 9: By enforcing learned rules, NETNOMOS is able to improve the generic GPT-2 (marked by dashed line) by 15.04%–42.67% across various metrics and achieve competitive performance against regression and the specialized model, ASTGN [56]. (All six evaluation metrics are reported in Fig. 15, Appendix K).

## 8 End-to-end NETNOMOS Case Studies

For E3., we evaluate NETNOMOS end-to-end on (i) data synthesis (§8.1); (ii) traffic forecasting (§8.2); and (iii) telemetry imputation (§8.3).

NETNOMOS uses GPT-2. NETNOMOS is LM-agnostic and can naturally benefit from a more powerful model. Still, to ensure that improvements come from rule learning and enforcement rather than the inherent strength of the LM, we deliberately choose a generic, weaker LM: GPT-2 [62].

NETNOMOS tailors the GPT-2 per task by inference rules. We use the same GPT-2 model, trained once on the network data synthesis task, for all three use cases without retraining or fine-tuning. What varies across tasks is the set of rules enforced by NETNOMOS to contain those that involve taskrelated variables. For data synthesis, all rules are applied because every field is generated. We acknowledge an approximately 5× inference-time efficiency cost from enforcing NETNOMOS rules [35], due to the overhead of validating the LM’s decisions with an SMT solver. We leave performance optimization to future work.

## 8.1 Network Data Synthesis

Baselines. We evaluate NETNOMOS against three networkspecific generators: NetShare [84], NetDiffusion [40], and FlowChronicle [18], as well as four general-purpose tabular data generators: E-WGAN-GP [28], CTGAN [81], TVAE [81], and REaLTabFormer [70].<sup>6</sup> This selection covers a broad range of generative models, including GANs, Diffusion models, Variational Autoencoders, and Transformers. For comparison, we also include vanilla GPT-2 [62] and GPT-2 with rejection sampling. In the latter, the model resamples whenever an inconsistent output is detected, repeating until enough consistent samples are produced.

Metrics. For each dataset, we generate 10K samples (flow records for CIDDS, packets for Netflix and MAWI, and measurements for MetaDC). We compare the Jensen–Shannon Divergence (JSD) and Wasserstein/Earth Mover’s Distance (EMD) of the synthetic data generated from different frameworks against the distributions of the original data. For both metrics, the lower, the better.

Fidelity results. As shown in Fig. 8 (and Fig. 14 in Appendix J), NETNOMOS achieves on average 1.94× lower JSD and 27.9× lower normalized EMD across the four datasets (excluding the maximum in each case). Unlike other frameworks such as NetDiffusion, which perform well on one metric (JSD) but poorly on another (EMD), NETNOMOS delivers consistently strong performance on both.

Rule-compliance results. Fig. 16 in Appendix L shows the evaluation of data generators in terms of violations against our benchmark rules. By enforcing rules during inference, NETNOMOS guarantees compliance and achieves zero violations on all datasets except MAWI. In contrast, other frameworks exhibit high violation rates, exposing serious breaks in network semantics within their generated data. Critically, network-specific frameworks do not outperform generalpurpose models in rule compliance, suggesting that domain knowledge is not well integrated into their designs. Moreover, as shown in Fig. 17 in Appendix L, the CDF of rule violations reveals that more than 50% of the rules are violated by multiple generated samples.

## 8.2 Network Traffic Forecasting

Baselines. For traffic forecasting, we compare NETNOMOS against four traditional regression methods: XGBoost, Light-GBM, ARIMA, and ConvLSTM, as well as vanilla Transformer, RealTabFormer [70], vanilla GPT-2 [62], and ASTGN (Attention-based Spatial-Temporal Graph Network) [56]. Note that ASTGN is specifically designed for time-series network traffic forecasting.

Metrics. We provide all models with network signals (ECN markings, connection count, and ingress/egress retransmissions) of the past five 50ms-intervals and asking them to predict ingress/egress traffic volume of the next 50ms interval. We evaluate forecasting performance using six metrics: mean absolute error (MAE), root mean squared error (RMSE), normalized scale-free RMSE (NRMSE), symmetric mean absolute percentage error (sMAPE), explained variance (R2), and linear correlation (PearsonR).

Results. Fig. 9 shows the performance of nine forecasting methods ranked from best to worst. Without enforcing rules, vanilla GPT-2 ranks near the bottom as generic LMs are not inherently good at handling numbers [1, 49, 61]. (Full results are reported in Fig. 15, Appendix K.) By enforcing learned network rules, NETNOMOS boosts the vanilla GPT-2 model by 15.04%–42.67% across different metrics, demonstrating knowledge enforcement that can reduce the need for expen sive retraining for every task. While NETNOMOS is not the top performer, it achieves accuracy comparable to the specialized traffic predictor ASTGN [56].

## 8.3 Network Telemetry Imputation

Methodology. The goal of this use case is to impute 1ms ingress values given aggregated network signals sampled at

![](images/4f3da913b630b8f655ee7c1754e5ca68446928fccfc58cf5fc933350be96ff15.jpg)  
Figure 10: NETNOMOS improves both imputation accuracy (left) and downstream task performance (right) of the generic GPT-2 via logic enforcement, achieving on-par (and often better) results compared to SOTA Zoom2Net [27].

50ms intervals. We compare NETNOMOS against three baselines: the SOTA telemetry imputer Zoom2Net [27], vanilla GPT-2, and GPT-2 with rejection sampling. For NETNOMOS, we evaluate two rule sets: manual and learned. The manual rules correspond to the four constraints manually identified by the authors of Zoom2Net (C4–C7 in [27]), while the learned rules are automatically learned by NETNOMOS.

Results. Fig. 10 reports performance both on imputation accuracy and on a downstream task, burst analysis [26]. Enforcing manual rules improves GPT-2’s accuracy (Fig. 10, left), but still lags behind Zoom2Net. Rejection sampling, by contrast, reduces accuracy: it distorts the LM’s distribution by suppressing near-correct outputs and forcing sampling from unrelated regions. With its learned rules, NET-NOMOS matches or surpasses Zoom2Net on EMD and p99 accuracy.When guided by NETNOMOS, GPT-2 outperforms Zoom2Net on all downstream tasks except Burst Position for which Zoom2net uses a specially crafted rule. This demonstrates that automatically learned rules improve the performance of the downstream tasks (not just direct output), even compared to hand-picked rules. The remaining shortfall on time-sensitive metrics (e.g., autocorrelation, Burst Position) likely arises from two factors: GPT-2’s general-purpose architecture and the limited temporal expressiveness of learned rules, constrained by the context window of Γ. Developing methods to learn richer temporal constraints is an important direction for future work and could unlock even greater benefits for NETNOMOS.

## 9 Conclusion

We present NETNOMOS, the first framework that automatically learns rules from large volumes of network data and enforces them during language model generation to produce compliant outputs. This work takes an important step toward building practical neurosymbolic systems for networking.

## Acknowledgment

We thank the anonymous reviewers for their helpful feedback. We also thank Aarti Gupta for her insightful suggestions and guidance during the revision of the manuscript. We appreciate our shepherd, Suman Nath, for his support and thoughtful feedback. This work was supported by the National Science Foundation (NSF) through Grants CNS-2442625 and CNS-2319442.

## References

[1] Janice Ahn, Rishu Verma, Renze Lou, Di Liu, Rui Zhang, and Wenpeng Yin. Large language models for mathematical reasoning: Progresses and challenges. arXiv preprint arXiv:2402.00157, 2024.

[2] Dana Angluin. Learning regular sets from queries and counterexamples. Information and computation, 75(2):87–106, 1987.

[3] David Basin, Nate Foster, Kenneth L. McMillan, Kedar S. Namjoshi, Cristina Nita-Rotaru, Jonathan M. Smith, Pamela Zave, and Lenore D. Zuck. It takes a village: Bridging the gaps between current and formal specifications for protocols. Commun. ACM, 68(8):50–61, July 2025.

[4] Matan Ben-Tov, Daniel Deutch, Nave Frost, and Mahmood Sharif. Cafa: Cost-aware, feasible attacks with database constraints against neural tabular classifiers. In 2024 IEEE Symposium on Security and Privacy (SP), pages 1345–1364. IEEE, 2024.

[5] Luca Beurer-Kellner, Marc Fischer, and Martin T. Vechev. Guiding llms the right way: Fast, non-invasive constrained generation. International Conference on Machine Learning (ICML), abs/2403.06988, 2024.

[6] George S. Boolos, John P. Burgess, and Richard C. Jeffrey. Computability and Logic. Cambridge University Press, Cambridge, UK, 5 edition, 2007.

[7] E. Borman, B. Braden, V. Jacobson, and R. Scheffenegger. Tcp extensions for high performance. RFC 7323, September 2014.

[8] R. Braden. Requirements for internet hosts – communication layers. RFC 1122, October 1989.

[9] Aaron R Bradley and Zohar Manna. The calculus of computation: decision procedures with applications to verification. Springer, 2007.

[10] Francesco Bronzino, Paul Schmitt, Sara Ayoubi, Guil herme Martins, Renata Teixeira, and Nick Feamster. Inferring streaming video quality from encrypted traffic:

Practical models and deployment experience. Proceedings ofthe ACM on Measurement and Analysis ofComputing Systems, 3(3):1–25, 2019.

[11] Kenji Cho, Koushirou Mitsuya, and Akira Kato. The mawi working group traffic archive. In Proceedings of the 2000 USENIX Annual Technical Conference (FREENIX Track), pages 263–270, 2000.

[12] Andrew Chu, Xi Jiang, Shinan Liu, Arjun Bhagoji, Francesco Bronzino, Paul Schmitt, and Nick Feamster. Netssm: Multi-flow and state-aware network trace generation using state-space models. arXiv preprint arXiv:2503.22663, 2025.

[13] Xu Chu, Ihab F Ilyas, and Paolo Papotti. Discovering de nial constraints. Proceedings of the VLDB Endowment, 6(13):1498–1509, 2013.

[14] Andreas Classen, Maxime Cordy, Pierre-Yves Schobbens, Patrick Heymans, Axel Legay, and Jean-François Raskin. Featured transition systems: Foundations for verifying variability-intensive systems and their application to ltl model checking. IEEE Trans actions on Software Engineering, 39(8):1069–1089, 2012.

[15] David Cohen and Peter Jeavons. The complexity of constraint languages. In Foundations ofArtificial Intelligence, volume 2, pages 245–280. Elsevier, 2006.

[16] A. Conta, S. Deering, and M. Gupta. Internet control message protocol (icmpv6) for the internet protocol version 6 (ipv6) specification. RFC 4443, March 2006.

[17] M. Cotton, L. Eggert, J. Touch, M. Westerlund, and S. Cheshire. Internet assigned numbers authority (iana) procedures for the management of the service name and transport protocol port number registry. RFC 6335, August 2011.

[18] Joscha Cüppers, Adrien Schoen, Gregory Blanc, and Pierre-Francois Gimenez. Flowchronicle: Synthetic network flow generation through pattern set mining. Proceedings ofthe ACM on Networking, 2(CoNEXT4):1– 20, 2024.

[19] S. Deering and R. Hinden. Internet protocol, version 6 (ipv6) specification. RFC 8200, July 2017.

[20] Nachum Dershowitz, Ziyad Hanna, and Alexander Nadel. A scalable algorithm for minimal unsatisfiable core extraction. In Theory and Applications ofSatisfiability Testing-SAT 2006: 9th International Conference, Seattle, WA, USA, August 12-15, 2006. Proceedings 9, pages 36–41. Springer, 2006.

[21] Pedro Domingos. The master algorithm: How the quest for the ultimate learning machine will remake our world. Basic Books, 2015.

[22] Andrew Ferraiuolo, Mark Zhao, Andrew C Myers, and G Edward Suh. Hyperflow: A processor architecture for nonmalleable, timing-safe information flow security. In Proceedings of the 2018 ACM SIGSAC Conference on Computer and Communications Security, pages 1583– 1600, 2018.

[23] Frederic B Fitch. A logical analysis of some value concepts1. The journal of symbolic logic, 28(2):135– 142, 1963.

[24] Aaron Gember-Jacobson, Wenfei Wu, Xiujun Li, Aditya Akella, and Ratul Mahajan. Management plane analytics. In Proceedings of the 2015 Internet Measurement Conference, pages 395–408, 2015.

[25] Saibo Geng, Martin Josifoski, Maxime Peyrard, and Robert West. Grammar-constrained decoding for structured nlp tasks without finetuning. arXiv preprint arXiv:2305.13971, 2023.

[26] Ehab Ghabashneh, Yimeng Zhao, Cristian Lumezanu, Neil Spring, Srikanth Sundaresan, and Sanjay Rao. A microscopic view of bursts, buffer contention, and loss in data centers. In Proceedings of the 22nd ACM Internet Measurement Conference, pages 567–580, 2022.

[27] Fengchen Gong, Divya Raghunathan, Aarti Gupta, and Maria Apostolaki. Zoom2net: Constrained network telemetry imputation. In Proceedings of the ACM SIG-COMM 2024 Conference, pages 764–777, 2024.

[28] Ishaan Gulrajani, Faruk Ahmed, Martin Arjovsky, Vincent Dumoulin, and Aaron C Courville. Improved training of wasserstein gans. Advances in neural information processing systems, 30, 2017.

[29] Satyandra Guthula, Roman Beltiukov, Navya Battula, Wenbo Guo, and Arpit Gupta. netfound: Foundation model for network security. arXiv preprint arXiv:2310.17025, 2023.

[30] Travis Hance, Marijn Heule, Ruben Martins, and Bryan Parno. Finding invariants of distributed systems: It’s a small (enough) world after all. In 18th USENIX symposium on networked systems design and implementation (NSDI 21), pages 115–131, 2021.

[31] Juris Hartmanis. Computers and intractability: a guide to the theory of np-completeness (michael r. garey and david s. johnson). Siam Review, 24(1):90, 1982.

[32] Hongyu Hè. Netnomos code repository. https:// github.com/HongyuHe/NetNomos.

[33] R. Hinden and G. Fairhurst. Ipv6 hop-by-hop options processing procedures. RFC 9673, October 2024.

[34] Kevin Hsieh, Mike Wong, Santiago Segarra, Sathiya Kumaran Mani, Trevor Eberl, Anatoliy Panasyuk, Ravi Netravali, Ranveer Chandra, and Srikanth Kandula. {NetVigil}: Robust and {Low-Cost} anomaly detection for {East-West} data center security. In 21st USENIX Symposium on Networked Systems Design and Implementation (NSDI 24), pages 1771–1789, 2024.

[35] Hongyu Hè and Maria Apostolaki. Just-in-time logic enforcement: A new paradigm of combining statistical and symbolic reasoning for network management. In Proceedings ofthe 24th ACM Workshop on Hot Topics in Networks (HotNets), 2025.

[36] Alexey Ignatiev, Alessandro Previti, Mark Liffiton, and Joao Marques-Silva. Smallest mus extraction with minimal hitting set dualization. In International Conference on Principles and Practice of Constraint Programming, pages 173–182. Springer, 2015.

[37] Internet Assigned Numbers Authority. Assigned internet protocol numbers. https://www.iana.org/ assignments/protocol-numbers/, 2025. Last Updated: 2025-07-11.

[38] Internet Assigned Numbers Authority. Service name and transport protocol port number registry. https://www.iana.org/assignments/ service-names-port-numbers/, 2025. Last Updated: 2025-08-26.

[39] Arthur S. Jacobs, Roman Beltiukov, Walter Willinger, Ronaldo A. Ferreira, Arpit Gupta, and Lisandro Z. Granville. AI/ML for Network Security: The Emperor has no Clothes. In Proceedings of the 2022 ACM SIGSAC Conference on Computer and Communications Security (CCS ’22), Los Angeles, CA, USA, 2022. ACM.

[40] Xi Jiang, Shinan Liu, Aaron Gember-Jacobson, Arjun Nitin Bhagoji, Paul Schmitt, Francesco Bronzino, and Nick Feamster. Netdiffusion: Network data augmentation through protocol-constrained traffic generation. Proceedings of the ACM on Measurement and Analysis of Computing Systems, 8(1):1–32, 2024.

[41] Minhao Jin and Maria Apostolaki. Robustifying mlpowered network classifiers with pants. In 34th USENIX Security Symposium (USENIX Security 25), 2025.

[42] Minhao Jin, Hongyu He, and Maria Apostolaki. Assessing user privacy leakage in synthetic packet traces: An attack-grounded approach. arXiv preprint arXiv:2508.11742, 2025.

[43] Jason R Koenig, Oded Padon, Neil Immerman, and Alex Aiken. First-order quantified separators. In Proceedings of the 41st ACM SIGPLAN conference on programming language design and implementation, pages 703–717, 2020.

[44] Roger J Lewis et al. An introduction to classification and regression tree (cart) analysis. In Annual meeting of the society for academic emergency medicine in San Francisco, California, volume 14, page 106. Department of Emergency Medicine Harbor-UCLA Medical Center Torrance San . . . , 2000.

[45] Ruihan Li, Fangdan Ye, Yifei Yuan, Ruizhen Yang, Bingchuan Tian, Tianchen Guo, Hao Wu, Xiaobo Zhu, Zhongyu Guan, Qing Ma, et al. Reasoning about network traffic load property at production scale. In 21st USENIX Symposium on Networked Systems Design and Implementation (NSDI 24), pages 1063–1082, 2024.

[46] Zinan Lin, Alankar Jain, Chen Wang, Giulia Fanti, and Vyas Sekar. Generating high-fidelity, synthetic time series datasets with doppelganger. arXiv preprint arXiv:1909.13403, 2019.

[47] Haojun Ma, Aman Goel, Jean-Baptiste Jeannin, Manos Kapritsos, Baris Kasikci, and Karem A Sakallah. I4: incremental inference of inductive invariants for verification of distributed protocols. In Proceedings of the 27th ACM Symposium on Operating Systems Principles, pages 370–384, 2019.

[48] Qian Ma, Ashwin Bharambe, Mor Harchol-Balter, and Alan Scheller-Wolf. Neural networks for modeling netflix’s dynamic pricing system. In Proceedings of the 2017 ACM SIGMETRICS International Conference on Measurement and Modeling of Computer Systems, pages 1–13, 2017.

[49] Iman Mirzadeh, Keivan Alizadeh, Hooman Shahrokhi, Oncel Tuzel, Samy Bengio, and Mehrdad Farajtabar. Gsm-symbolic: Understanding the limitations of mathematical reasoning in large language models. arXiv preprint arXiv:2410.05229, 2024.

[50] Alexander Nadel. Boosting minimal unsatisfiable core extraction. In Formal methods in computer aided design, pages 221–229. IEEE, 2010.

[51] Oded Padon, Kenneth L McMillan, Aurojit Panda, Mooly Sagiv, and Sharon Shoham. Ivy: safety verification by interactive generalization. In Proceedings of the 37th ACM SIGPLAN Conference on Programming Language Design and Implementation, pages 614–630, 2016.

[52] Thorsten Papenbrock, Jens Ehrlich, Jannik Marten, Tommy Neubert, Jan-Peer Rudolph, Martin Schönberg, Jakob Zwiener, and Felix Naumann. Functional dependency discovery: An experimental evaluation of seven algorithms. Proceedings of the VLDB Endowment, 8(10):1082–1093, 2015.

[53] Thorsten Papenbrock and Felix Naumann. A hybrid approach to functional dependency discovery. In proceedings ofthe 2016 International Conference on Management ofData, pages 821–833, 2016.

[54] Jian Pei, Jiawei Han, Hongjun Lu, Shojiro Nishio, Shiwei Tang, and Dongqing Yang. H-mine: Fast and spacepreserving frequent pattern mining in large databases. IIE transactions, 39(6):593–605, 2007.

[55] Eduardo HM Pena, Fabio Porto, and Felix Naumann. Fast algorithms for denial constraint discovery. Proceedings of the VLDB Endowment, 16(4):684–696, 2022.

[56] Yufei Peng, Yingya Guo, Run Hao, and Chengzhe Xu. Network traffic prediction with attention-based spatial–temporal graph network. Computer Networks, 243:110296, 2024.

[57] Gabriel Poesia, Oleksandr Polozov, Vu Le, Ashish Tiwari, Gustavo Soares, Christopher Meek, and Sumit Gulwani. Synchromesh: Reliable code generation from pre-trained language models. arXiv preprint arXiv:2201.11227, 2022.

[58] Jon Postel. User datagram protocol. RFC 768, August 1980.

[59] Jon Postel. Internet protocol. RFC 791, September 1981.

[60] Jon Postel. Transmission control protocol. RFC 793, September 1981.

[61] Jing Qian, Hong Wang, Zekun Li, Shiyang Li, and Xifeng Yan. Limitations of language models in arithmetic and symbolic induction. arXiv preprint arXiv:2208.05051, 2022.

[62] Alec Radford, Jeffrey Wu, Rewon Child, David Luan, Dario Amodei, and Ilya Sutskever. Language models are unsupervised multitask learners. OpenAI Blog, 1(8), 2019. https://cdn.openai.com/ better-language-models/language\_models\_ are\_unsupervised\_multitask\_learners.pdf.

[63] Colin Raffel, Noam Shazeer, Adam Roberts, Katherine Lee, Sharan Narang, Michael Matena, Yanqi Zhou, Wei Li, and Peter J Liu. Exploring the limits of transfer learning with a unified text-to-text transformer. Journal ofmachine learning research, 21(140):1–67, 2020.

[64] Frank P Ramsey. On a problem of formal logic. In Classic Papers in Combinatorics, pages 1–24. Springer, 1987.

[65] Raymond Reiter. A theory of diagnosis from first prin ciples. Artificial intelligence, 32(1):57–95, 1987.

[66] Markus Ring, Daniel Schlör, Dieter Landes, and Andreas Hotho. Flow-based network traffic generation using generative adversarial networks. Computers & Security, 82:156–172, 2019.

[67] Markus Ring, Sarah Wunderlich, Dominik Grüdl, Dieter Landes, and Andreas Hotho. Creation of flow-based data sets for intrusion detection. Journal of Information Warfare, 16:40–53, 2017.

[68] Adrien Schoen, Gregory Blanc, Pierre-François Gimenez, Yufei Han, Frédéric Majorczyk, and Ludovic Me. A tale of two methods: Unveiling the limitations of gan and the rise of bayesian networks for synthetic network traffic generation. In 2024 IEEE European Symposium on Security and Privacy Workshops (EuroS&PW), pages 273–286. IEEE, 2024.

[69] Nirhoshan Sivaroopan, Kaushitha Silva, Chamara Madarasingha, Thilini Dahanayaka, Guillaume Jourjon, Anura Jayasumana, and Kanchana Thilakarathna. A comprehensive survey on network traffic synthesis: From statistical models to deep learning. arXiv preprint arXiv:2507.01976, 2025.

[70] Aivin V. Solatorio and Olivier Dupriez. Realtabformer: Generating realistic relational and tabular data using transformers. arXiv preprint arXiv:2302.02041, 2023.

[71] Žiga Stupan and Iztok Fister. Niaarm: a minimalistic framework for numerical association rule mining. Journal ofOpen Source Software, 7(77):4448, 2022.

[72] Zhi Rui Tam, Cheng-Kuang Wu, Yi-Lin Tsai, Chieh-Yen Lin, Hung-yi Lee, and Yun-Nung Chen. Let me speak freely? a study on the impact of format restrictions on performance of large language models. arXiv preprint arXiv:2408.02442, 2024.

[73] Yi Tay, Vinh Q Tran, Sebastian Ruder, Jai Gupta, Hyung Won Chung, Dara Bahri, Zhen Qin, Simon Baumgartner, Cong Yu, and Donald Metzler. Charformer: Fast character transformers via gradient-based subword tokenization. arXiv preprint arXiv:2106.12672, 2021.

[74] J. Touch. Recommendations on using assigned transport port numbers. RFC 7605, August 2015.

[75] Jan Tretmans. Model based testing with labelled transition systems. In Formal Methods and Testing: An Outcome of the FORTEST Network, Revised Selected Papers, pages 1–38. Springer, 2008.

[76] Johan Van Benthem and Jan Bergstra. Logic of transition systems. Journal of Logic, Language and Information, 3:247–283, 1994.

[77] Ashish Vaswani, Noam Shazeer, Niki Parmar, Jakob Uszkoreit, Llion Jones, Aidan N Gomez, Ł ukasz Kaiser, and Illia Polosukhin. Attention is All you Need. In I. Guyon, U. Von Luxburg, S. Bengio, H. Wallach, R. Fergus, S. Vishwanathan, and R. Garnett, editors, Advances in Neural Information Processing Systems, volume 30. Curran Associates, Inc., 2017.

[78] Ed. W. Eddy. Transmission control protocol (tcp). RFC 9293, August 2022.

[79] Ke Wang, Liu Tang, Jiawei Han, and Junqiang Liu. Top down fp-growth for association rule mining. In Pacific-Asia conference on knowledge discovery and data mining, pages 334–340. Springer, 2002.

[80] Dominik Winterer, Chengyu Zhang, and Zhendong Su. Validating smt solvers via semantic fusion. In Proceedings of the 41st ACM SIGPLAN Conference on programming language design and implementation, pages 718–730, 2020.

[81] Lei Xu, Maria Skoularidou, Alfredo Cuesta-Infante, and Kalyan Veeramachaneni. Modeling tabular data using conditional gan. Advances in neural information processing systems, 32, 2019.

[82] Jianan Yao, Runzhou Tao, Ronghui Gu, and Jason Nieh. {DuoAI}: Fast, automated inference of inductive invariants for verifying distributed protocols. In 16th USENIX Symposium on Operating Systems Design and Implementation (OSDI 22), pages 485–501, 2022.

[83] Jianan Yao, Runzhou Tao, Ronghui Gu, Jason Nieh, Suman Jana, and Gabriel Ryan. {DistAI}:{Data-Driven} automated invariant learning for distributed protocols. In 15th USENIX symposium on operating systems design and implementation (OSDI 21), pages 405–421, 2021.

[84] Yucheng Yin, Zinan Lin, Minhao Jin, Giulia Fanti, and Vyas Sekar. Practical gan-based synthetic ip header trace generation using netshare. In Proceedings of the ACM SIGCOMM 2022 Conference, pages 458–472, 2022.

[85] Minlan Yu, Lavanya Jose, and Rui Miao. Software {Defined}{Traffic} measurement with {OpenSketch}. In 10th USENIX symposium on networked systems design and implementation (NSDI 13), pages 29–42, 2013.

[86] Chengqi Zhang and Shichao Zhang. Association rule mining: models and algorithms. Springer, 2002.

[87] Peng Zhang, Aaron Gember-Jacobson, Yueshang Zuo, Yuhao Huang, Xu Liu, and Hao Li. Differential network analysis. In 19th USENIX Symposium on Networked Systems Design and Implementation (NSDI 22), pages 601–615, 2022.

[88] Tony Nuda Zhang, Keshav Singh, Tej Chajed, Manos Kapritsos, and Bryan Parno. Basilisk: Using provenance invariants to automate proofs of undecidable protocols. In 19th USENIX Symposium on Operating Systems Design and Implementation (OSDI 25), pages 1–17, 2025.

[89] Ruiwen Zhou, Wenyue Hua, Liangming Pan, Sitao Cheng, Xiaobao Wu, En Yu, and William Yang Wang. Rulearena: A benchmark for rule-guided reasoning with llms in real-world scenarios. arXiv preprint arXiv:2412.08972, 2024.

## A Proof for Theorem 1

We construct a proof using a modified formulation of the reduction from clause learning to finding minimal set covers [13]. Let C denote the set of propositional clauses derived from the grammar Γ. For each clause $c \in C$ , define its evidence set

$$
E _ { c } : = \{ e \in D \mid e \mid = c \} .
$$

A constraint of disjuncts is a finite set of clauses $C \subseteq C$ interpreted as $\mathsf { V } _ { c \in C } c .$ . By construction,

$$
C { \mathrm { ~ i s ~ c o n s i s t e n t ~ w i t h ~ } } D \iff \bigcup _ { c \in C } E _ { c } = D .
$$

=⇒ Suppose $C \subseteq C$ is consistent. Then by the equivalence above, $\textstyle \bigcup _ { c \in C } E _ { c } = D$ . Hence C itself is a hitting set of clauses that covers D.

⇐= Conversely, suppose $H \subseteq C$ is a hitting set: $\textstyle \bigcup _ { c \in H } E _ { c } = D$ Consider the constraint $\textstyle C _ { H } = \bigvee _ { c \in H } c$ . For any $e \in D .$ , since $e \in \bigcup _ { c \in H } E _ { c }$ , there exists $c \in H$ with $e \left| = c . \right.$ Thus $e \models C _ { H }$ so $C _ { H }$ is consistent with D.

Therefore, learning a consistent constraint is equivalent to finding a hitting set of clauses covering D. □

## B Network Dataset and Corresponding Benchmark Rulesets

Table 2 describes the datasets used for evaluation and the corresponding benchmark rulesets.

## C Samples of Benchmark Rules

Tables 5–7 provide samples of the network rules and their corresponding semantics.

<table><tr><td>Dataset</td><td>Format</td><td>Benchmark Ruleset</td><td>Description</td></tr><tr><td>CIDDS [66–68]</td><td>NetFlow</td><td>Total rules: 72 • Deployment: 30 • Protocol: 42 • Principle: 0</td><td>Normal and attack traffic col- lected from an enterprise net- work.</td></tr><tr><td>Netflix [10]</td><td>PCAP</td><td>Total rules: 33 • Deployment: 0 • Protocol: 33 • Principle: 0</td><td>Video streaming traffic with typical client-server interac- tions.</td></tr><tr><td>MAWI [11]</td><td>PCAP</td><td>Total rules: 32 • Deployment: 0 • Protocol: 32 • Principle: 0</td><td>Backbone Internet traffic traces collected at a trans- Pacific link.</td></tr><tr><td>MetaDC [26]</td><td>Datacenter logs</td><td>Total rules: 10 • Deployment: 0 • Protocol: 0 • Principle: 10</td><td>Millisecond-scale traffic traces from Meta&#x27;s datacenters, cap- turing burstiness, buffer con-</td></tr></table>

Table 2: Datasets used together with statistics of their corresponding benchmark rulesets for evaluation. NETNOMOS generalizes across diverse real-world network datasets.

## D Evaluation Rulesets for Evaluating Semantic Filtering

Table 3 summarizes the rulesets used for evaluating semantic filtering.
<table><tr><td>Dataset</td><td>Meaningful Rules</td><td>Meaningless Rules</td></tr><tr><td>CIDDS</td><td>72</td><td>176</td></tr><tr><td>Netflix</td><td>33</td><td>82</td></tr><tr><td>MAWI</td><td>35</td><td>24</td></tr><tr><td>MetaDC</td><td>10</td><td>18</td></tr></table>

Table 3: Rulesets used for evaluating semantic rule-filtering.

## E Baselines for Rule Learning

We compare NETNOMOS to five rule-learning methods from three domains, namely, logic programming (LP), database (DB), and machine learning (ML):

• (LP) DuoAI [82]: a SOTA method for learning invariants of distributed protocols. It constructs a minimal implication graph and enumerates the formula space, starting from the strongest and weakening iteratively. Because we do not assume the existence of formal models of the networks of the corresponding datasets, we omit DuoAI’s post-learning refinement with IVy [51] and only compare against its method for learning candidate invariants.

• (DB) FastDC [13, 55]: a SOTA method for discovering denial constraints (DCs) in databases. DCs are the most expressive integrity constraints. We negate learned DCs to derive positive rules, since a DC specifies what must not happen.

![](images/eb44951e5c1269957ab4b33c269fa13d129d22656c34e23f68cd3071a56b98fa.jpg)  
Figure 11: Expressiveness evaluated under four datasets. NET-NOMOS is much more expressive than other existing works.

• (DB) H-Mine [54]: a SOTA association rule mining method that learns “if-then” implication patterns between variables in large datasets. To apply it to network data, we encode records as boolean variable-value transactions. It does not support numerical variables.<sup>7</sup>

• (ML) FlowChronicle [18]: a SOTA network data generator that employs sequential pattern mining and defines a constraint language for network rules. Its implementation is tailored to the CIDDS dataset, and adapting it to other datasets would require substantial changes. Thus, we only evaluate it on CIDDS.

• (ML) Decision tree (DT): Decision paths in DTs correspond to linear combinations of propositions [21]. We train a CART-style DT [44] on each dataset and extract their decision paths as logical implications.

• (ML) DTs from GANs: We train DTs as student models on the decisions made by discriminators of NetShare [84] and CTGAN [81]. We then extract decision paths from these student models as learned rules.

## F Expressiveness of Rule Learning

Fig. 11 shows the full results of NETNOMOS’s expressiveness evaluated on four network datasets.

## G Scalability of Rule Learning

Fig. 12 shows the full results of NETNOMOS’s learning scalability evaluated on four network datasets.

![](images/4b0266cd517e9669006aa42f63977e4b6109fc038513ce9bd5d464f18c0614bc.jpg)  
Figure 12: NETNOMOS outscales DuoAI under four evaluated datasets.

## H Rule Filtering Rate

<table><tr><td>Dataset</td><td>Learned Rules</td><td>Filtered Rules</td><td>Filtering Rate</td></tr><tr><td>CIDDS</td><td>1,203</td><td>1,150</td><td>0.96</td></tr><tr><td>Netflix</td><td>11,479</td><td>10,098</td><td>0.88</td></tr><tr><td>MAWI</td><td>50,989</td><td>44,859</td><td>0.88</td></tr><tr><td>MetaDC</td><td>5,934</td><td>5,322</td><td>0.91</td></tr></table>

Table 4: Number of rules learned by NETNOMOS after 24h and number of rules filtered out by its semantic filter.

Table 4 describes the filtering rate when using a semantic filter against the learned rules associated with the data sets.

## I LLM Filtering Result

Fig. 13 describes the performance of the LLM filtering under four evaluated datasets.

## J Synthetic Data Fidelity

Fig. 14 shows the performance of various data generators across datasets.

## K Traffic Forecasting Performance

Fig. 15 shows traffic forecasting performance evaluated on the MetaDC dataset [26] with six metrics.

## L Rule Compliance of ML-Generated Data

Fig. 16 describes rule violation rates of various data generators. Fig. 17 is the CDF of the number of violating samples per rule.

<table><tr><td>You are given a list of logical rules extracted from network data. These rules aim to describe relationships between fields in network data.</td></tr><tr><td>##Task Identify which rules are semantically meaningful. A rule is meaningful only if it reflects real network be- havior or expresses a sound integrity constraint.</td></tr><tr><td>##Sources of rules 1. Protocol specifications (e.g., RFCs) describing stan- dard behaviors such as port assignments and TCP handshakes.</td></tr><tr><td>2. Deployment patterns specific to certain datasets such as no occurrence of public-to-public IP flows. 3. Principles such as queueing, congestion, bandwidth limits, etc.</td></tr><tr><td>##Output format Return a Python-style list of the rule IDs that are consistent. Example: [0, 2, 5] Do not return anything else and be critical. ##Rules: {rules}</td></tr></table>

![](images/27182a443b1f456a1b6b507fe13a3fcb477e237866f09de5116c94ad8fae6016.jpg)  
Figure 13: Similar to the Fig. 7, the use of LLM in NETNOMOS is able to filter out meaningless rules when testing under four different datasets.

## M Prompt Used for Semantic Filtering

We attach the prompt template used for semantic filtering below.

## N Testbed

For fair evaluation, we conduct all the experiments on a twosocket server with 40 logical CPUs of Intel Xeon E5-2660v3 with a frequency of 2.60GHz and 256GiB of DRAM. Training and inference of ML models are all conducted on an A100 NVIDIA GPU.

![](images/5c476079ff3db62a6d450529ca2fa294d9df24bf71c867a824332ed5eae7044d.jpg)  
Figure 14: By imposing learned network rules, NETNOMOS generates high-fidelity synthetic data across diverse datasets compared to SOTA data generators.

![](images/4a70f79ecc7d505403b0eb75e4b7fbd4e49197eb09be1d76b5031db7fa6d8ff3.jpg)  
Figure 15: By enforcing learned rules, NETNOMOS improves generic GPT-2 (marked by dashed line) on traffic forecasting by 15.04%–42.67% across six metrics and achieve competitive performance against regression and specialized model, ASTGN [56].

![](images/d89b13d994791045a0920a1cf049e9361e82b6f8953f10faaabb83f6ca6132a0.jpg)  
Figure 16: NETNOMOS ensures compliance with the learned rules by enforcing them during inference, achieving zero violations on all datasets except MAWI. In contrast, other frameworks show high violation rates, revealing severe infringements of network semantics in the generated data. Notably, network-specificframeworks do not display a clear advantage over general models in preserving network semantics, suggesting insufficient integration ofdomain knowledge.

![](images/136eaa65ffe24ad553a287d1706f07115d50dc986fc96cbe68b72bbc7c32293e.jpg)  
Figure 17: More than 50% of the rules are violated by multiple samples from the synthetic data generators. The presence of long tails further indicate limited diversity, as many samples tend to violate the same subset of rules. For instance, on the MetaDC dataset, GPT-2 and RealTabFormer generate considerably more diverse samples than the other models.

Table 5: Sample PCAP constraints from our Netflix and MAWI benchmark rulesets. SameBiFlow(·) and SameDir(·) are shorthand notations for flow matching.
<table><tr><td>Network Constraint</td><td>Meaning</td><td>Expressible by</td><td>Reference</td></tr><tr><td>1.  $\forall t , p \quad : \quad \mathrm { S a m e B i F l o w } ( p _ { t } , p _ { t + 1 } , p _ { t + 2 } ) \quad \land$   $S Y N \quad \in \quad p _ { t } . \mathrm { F l a g s } \quad \land \quad S Y N . A C K \quad \in$   $p _ { t + 1 } . \mathrm { { F l a g s } } \land A C K \in p _ { t + 2 } . \mathrm { { F l a g s } } \implies$   $\begin{array} { r c l } { p _ { t + 2 } . 5 \mathsf { e q } } & { = } & { p _ { t + 1 } . \mathsf { A c k } \ \wedge \ p _ { t + 1 } . \mathsf { A c k } } \end{array} =$   $\left( p _ { t } . 5 \mathsf { e q } + 1 \right) \wedge p _ { t + 2 } . \mathsf { A c k } = \left( p _ { t + 1 } . 5 \mathsf { e q } + 1 \right)$ </td><td>[Protocol] TCP three-way handshake.</td><td>NETNOMOS</td><td>[40], [48], RFC 9293 [78], 1122 [8]</td></tr><tr><td>2.  $\forall t , p : p . \operatorname { I p V e r s i o n } = 4 \lor p . \operatorname { I p V e r s i o n } =$  6</td><td>[Protocol] Correct IP version number.</td><td>NETNOMOS, H-Mine [54], FastDC [13,55], Decision Trees</td><td>IANA [37], RFC 791 [59], 4443 [16], 8200 [19], 9293 [78]</td></tr><tr><td>3.  $\forall t , p \qquad : \qquad \mathrm { S a m e B i F l o w } ( p _ { t } , p _ { t + 1 } ) \qquad \land$   $P S H \mathrm { - } A C K \in \ p _ { t } . \mathrm { F l a g s } \quad \Longrightarrow \quad A C K \in$   $p _ { t + 1 } . \mathrm { { F l a g s } } \lor R S T \in p _ { t + 1 } . \mathrm { { F l a g s } }$ </td><td>[Protocol] PSH data packet followed NETNOMOS by ACK.</td><td></td><td>RFC 1122 [8], 9293 [78]</td></tr><tr><td>4.  $\forall t , p \quad : \quad \mathrm { S a m e B i F l o w } ( p _ { t } , p _ { t + 1 } , p _ { t + 2 } ) \quad \land$   $S Y N ~ \in ~ \mathfrak { p } _ { t } . \mathbb { F } \mathrm { l a g s } ~ \land ~ S Y N \ – A C K ~ \implies$   $p _ { t } . \mathtt { T c p W i n S i z e } > 0 \land p _ { t + 2 } . \mathtt { T c p W i n S i z e } >$  0</td><td>[Protocol] TCP rwnd negotiation.</td><td>NETNOMOS</td><td>[48], RFC 1122 [8], 9293 [78], 7323 [7]</td></tr><tr><td>5.  $\forall t , p : p . \operatorname { T c p U r g P o i n t e r } > 0 \Longleftrightarrow U R G \in$   $p . \mathrm { { F } } \mathrm { { 1 } } \mathsf { { a g s } } \lor R S T \in p . \mathrm { { } }$  Flags</td><td>[Protocol] Urgent pointer is set if only if URG flag bit is active.</td><td>NETNOMOS, FastDC [13,55], Decision Trees</td><td>RFC 9293 [78]</td></tr><tr><td>6.  $\begin{array} { r l r l r } { \forall t , p } & { { } : } & { p . \mathtt { I p H d r L e n } \% } & { = } & { 0 \quad \wedge } \end{array}$   $p . \mathrm { T c p H d r L e n } \% 4 = 0$ </td><td>[Protocol] Header length alignment.</td><td>NETNOMOS</td><td>[11], RFC 791 [59], 9293 [78], 1122 [8], 8200 [19], 9673 [33]</td></tr><tr><td>7  $\begin{array} { r } { \cdot \forall t , p \qquad : \qquad \mathrm { S a m e D i r } ( p _ { t } , p _ { t + 1 } ) \qquad \wedge } \end{array}$   $S Y N { \mathcal { E } } \{ p _ { t } . { \mathrm { F l a g s ~ ~ } } \cup \quad p _ { t + 1 } . { \mathrm { F l a g s } } \} \quad \wedge$   $\begin{array} { r l } { F I N { \mathcal { E } } \{ p _ { t } . \mathbb { F } { \mathrm { l a g s ~ \cup ~ } } p _ { t + 1 } . \mathbb { F } { \mathrm { l a g s } } \} } & { { } \implies } \end{array}$   $p _ { t + 1 } . { \mathsf { S e q } } = p _ { t } . { \mathrm { T c p L e n } } + p _ { t } . { \mathsf { S e q } }$ </td><td>[Protocol] TCP sequence number con- NETNOMOs tinuity.</td><td></td><td>[12], [40], RFC 1122 [8], 9293 [78]</td></tr><tr><td>8.  $\forall t , p : 0 \leq p . \mathrm { I p T t } 1 \leq 2 5 5$ </td><td>[Protocol] Valid TTL number.</td><td>NETNOMOS</td><td>RFC 791 [59], 1122 [8], 8200 [19]</td></tr></table>

Table 6: Sample NetFlow constraints from our CIDDS benchmark ruleset.
<table><tr><td>Network Constraint</td><td>Meaning</td><td>Expressible by</td><td>Reference</td></tr><tr><td>1.  $\forall e : e . S \Sigma \subset \mathrm { I p } \mathcal { E } \{ M u l t i c a s t \cup B r o a d c a s t \} \wedge$   $e . \mathrm { D s t I p } \neq 0 . 0 . 0 . 0$ </td><td>[Protocol] Multicast or broadcast IPs can only appear as destination IP ad- dresses, and wildcard mask can only be used in source IP.</td><td>NETNOMOS</td><td>RFC 1122 [8], 791 [59], 4443 [16], 8200 [19]</td></tr><tr><td>2.  $\begin{array} { r }  \forall e : e . \mathrm { D s t P t } \in \{ 8 0 , 4 4 3 \} \implies \ \mathrm { S r c I p } \in \ \end{array}$ </td><td>[Deployment] Web traffic only origi- nates from within internal network.</td><td>NETNOMOS, H-Mine [54], FastDC [13,55], Decision Trees</td><td>[39,66, 68]</td></tr><tr><td>3.  $\forall e : e . \mathsf { D s t P } \in \mathsf { D N S } \implies e . \mathsf { D s t P t } = 5 3$ </td><td>[Protocol] DNS service employs port 53 by IANA convention.</td><td>NETNOMOS, H-Mine [54], FastDC [13,55], Decision Trees, FlowChronicle [18]</td><td>RFC 768 [58], 7605 [74], IANA [38]</td></tr><tr><td>4.  $\forall e : e . \mathrm { B y t e s } \leq 6 5 5 3 5 \times e . \mathrm { E }$  ackets</td><td>[Protocol] Total amount of transmitted data in a flow is bounded by the number of packets and MTU.</td><td>NETNOMOS</td><td>RFC 1122 [8], 791 [59], 9293 [78], 4443 [16]</td></tr><tr><td>5.  $\forall e : e . \mathsf { D s t P t } \in \{ 1 3 7 , 1 3 8 \} \implies e . \mathsf { S r c I p } \in$  Private∧e.Dst Ip ∈ Broadcast</td><td>[Deployment] NetBIOS flows contain only broadcast packets and use ports 137/138.</td><td>NETNOMOS, H-Mine [54], FastDC [13,55], Decision Trees</td><td>[66,68]</td></tr><tr><td>6.  $\forall e : e . \operatorname { P r o t o } \neq \operatorname { T C P } \implies e . \operatorname { F l a g s } = 0$ </td><td>[Protocol] Non-TCP flow records do not contain flag information.</td><td>NETNOMOS, H-Mine [54], FastDC [13,55], Decision Trees</td><td>RFC 9293 [78], 768 [58], 791 [59]</td></tr><tr><td>7.  $\begin{array} { r } { \begin{array} { l l } { \forall e : e . \mathrm { D s t z I p } \in P u b l i c \iff e . \mathrm { S r c I p } \in } \\ { P r i v a t e } \end{array} } \end{array}$ </td><td>[Deployment] No public-to-public traf- fic, since the vantage point was located behind the gateway.</td><td>NETNOMOS, H-Mine [54], FastDC [13,55], Decision Trees</td><td>[39,66, 68]</td></tr><tr><td>8. ∀e  $: e . \mathrm { P r o t o } = U D P \Longrightarrow { e . \mathrm { B y t e s } \geq 8 \times }$  e.Packets</td><td>[Protocol] A UDP flow entry contains at least one packet.</td><td>NETNOMOS</td><td>RFC 1122 [8]</td></tr></table>

Table 7: Sample constraints from our MetaDC benchmark rulesets.
<table><tr><td>Network Constraint</td><td>Meaning</td><td>Expressible by</td><td>Reference</td></tr><tr><td>1. ∀e:e.Ingress ≥e.InRxmit  $\land e . \mathrm { E g r e s s } \geq$  e.OutRxmit</td><td>[Principle] Retransmitted traffic is con- tained in the total traffic volume.</td><td>NETNOMOS, FastDC [13,55],</td><td></td></tr><tr><td>2.  $\forall t , e$  : e.Congestion,  $> 0$  e.Ingresst  $> 0$ </td><td>[Principle] Congestion markings indi- cate ingress traffic.</td><td>NETNOMOS, FastDC [13,55], Decision Trees</td><td></td></tr><tr><td>3. ∀t,e : e.Connectionst  $> 2 6 7 0 0 \quad \implies$  (e.InCongessiont  $> 0 ) \vee ( e . \mathtt { I n R x m i t } _ { t } >$  0)</td><td>[Principle] Large number of active con- NETNOMOs, nections (p90) indicate congestion or retransmission (incast).</td><td>Decision Trees</td><td></td></tr><tr><td>4. ∀t,e : e.Connectionst  $\qquad \quad \implies \mathrm { ~ 0 ~ } \quad \implies$   $( e . \mathrm { I n g r e s s } _ { t } > 0 ) \lor ( e . \mathrm { E g r e s s } _ { t } > 0 )$ </td><td>[Principle] Active connection leads to traffic.</td><td>NETNOMOS, Decision Trees</td><td></td></tr><tr><td>5.  $\begin{array} { r l r } { \forall t , e } & { { } : } & { \sum _ { k = 1 } ^ { K = 5 0 } e . \mathbb { I n C } \mathsf { o n g e s t i o n } _ { t + k } \quad > } \end{array}$  206305  $\begin{array} { r l r l r l } {  { \stackrel { \cdot } { \longrightarrow } } \longrightarrow } & { { } } & { \exists i } & { { } \in } & { { } [ 1 , 5 ] } & { \ \pmb { \mathrm { ! } } } \end{array}$  e.IngressRate1  $0 \mathrm { m } \mathsf { s } _ { t + i } > 5 3 5 7$ </td><td>[Principle] Heavy congestion implies NETNOMOs micro-bursts.</td><td></td><td></td></tr></table>