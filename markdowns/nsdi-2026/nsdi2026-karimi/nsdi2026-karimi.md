USENIX

THE ADVANCED COMPUTING SYSTEMS ASSOCIATION

# Heuristic Analysis from Source Code via Symbolic-Guided Optimization

Pantea Karimi, MIT; Siva Kesava Reddy Kakarla and Ryan Beckett, Microsoft Research; Santiago Segarra, Rice University; Pooria Namyar, Microsoft Research; Mohammad Alizadeh, MIT; Behnaz Arzani, Microsoft Research https://www.usenix.org/conference/nsdi26/presentation/karimi

# This paper is included in the Proceedings of the 23rd USENIX Symposium on Networked Systems Design and Implementation.

May 4–6, 2026 • Renton, WA, USA

ISBN 978-1-939133-54-0

Open access to the Proceedings of the 23rd USENIX Symposium on Networked Systems Design and Implementation is sponsored by

# Heuristic Analysis from Source Code via Symbolic-Guided Optimization

Pantea Karimi<sup>1</sup> Siva Kesava Reddy Kakarla<sup>3</sup> Ryan Beckett<sup>3</sup> Santiago Segarra<sup>2</sup> Pooria Namyar<sup>3</sup> Mohammad Alizadeh<sup>1</sup> Behnaz Arzani<sup>3</sup>

<sup>1</sup>MIT <sup>2</sup>Rice University <sup>3</sup>Microsoft Research

Abstract — Large-scale systems rely on heuristics to tackle NP-hard problems such as trafic engineering, virtual machine placement, and packet scheduling. While these heuristics are efficient, they can exhibit severe performance gaps under certain workloads, which leads to outages or costly over-provisioning. This risk has motivated tools that attempt to find inputs that cause worst-case underperformance. But, to use these tools in practice, heuristic developers need to rewrite heuristics as formal mathematical models—a process that is time-consuming, error-prone, and excludes many real-world algorithms.

We introduce MetaEase,a practical general-domain analyzer that directly analyzes a heuristic’s source code and eliminates the need for formal modeling. MetaEase combines code-aware input generation with guided search to uncover worst-case scenarios eficiently, even for heuristics with randomness (e.g., various trafic engineering schemes) or non-convex behavior (e.g., bin packing for virtual machine placement).

In most cases, across five problem domains, and eight heuristics, MetaEase matched or exceeded MetaOpt, a state-of-the-art optimization-based heuristic analyzer; in the remainder, it remained competitive and often ran faster. Against black-box optimization baselines, it won in 88% of settings and ranked in the top two otherwise. MetaEase analyzed Arrow [89], a recent networking heuristic that none of the state-of-the-art heuristic analyzers can analyze. We revealed previously unknown performance gaps in Arrow.

## 1 Introduction

Network researchers routinely face challenging optimization problems where it is infeasible to compute an exact solution (NP-hard or otherwise computationally expensive) [3, 5, 9, 25, 35,52,53,57,58,69,72,77,83,86–88,88]. For practical reasons, most systems rely on heuristics—non-optimal algorithms that trade accuracy for speed and scalability. Examples include “best-fit” or “first-fit” algorithms for VM placement [15], demand pinning for trafic engineering [57], and approximate algorithms for packet scheduling [7–9,85]. However, heuristics can have severe failure modes that degrade performance and impact user experience [9, 12, 57]. For instance, Microsoft previously employed a trafic engineering heuristic in its wide area network that, for certain inputs, underperforms the optimal solution by 30% [57]. To mitigate this impact, they must either over-provision the network by 30%, drop 30% of the demand, or detect such cases and switch to an alternative heuristic [57].

Recent performance analyzers [9, 12, 33, 57] compare a heuristic’s performance against an (often optimal) benchmark, and find inputs that produce the largest performance gap to enable developers to anticipate and mitigate risks. These tools reveal problematic inputs, guide heuristic refinement, and support input-aware switching among heuristics with complementary failure modes (see [57]). They solve:

$$
I ^ { * } { = } \arg \operatorname* { m a x } _ { I \in \mathbb { R } ^ { n } } \mathrm { B e n c h m a r k } ( I ) { \mathrm { - } } \mathrm { H e u r i s t i c } ( I )\tag{1}
$$

to find the input(s) $I ^ { * }$ that maximize the performance gap between the heuristic and the benchmark for a specific instance of the problem.

For example, in trafic engineering, the input 𝐼 represents trafic demand, while Benchmark(𝐼) and Heuristic(𝐼) denote the total flow the optimal solution and the heuristic route, respectively. The objective is to find the demand $I ^ { * }$ that minimizes the trafic the heuristic routes relative to the optimal. Throughout this discussion, the input 𝐼 (e.g., demand in trafic engineering) is an unspecified variable in this problem.

Existing performance analyzers that compute 𝐼<sup>∗</sup> have two main limitations. First, they are dificult to use. To apply them, we need to express the heuristic in specialized mathematical forms, such as a convex optimization model [57], feasibility or satisfiability constraints [33, 57], or a network flow model [43, 44]. These tools demand substantial expertise in formal methods or optimization theory; it is hard to even model a simple trafic engineering heuristic (see §2). We need to re-model after each change to the heuristic.

Second, existing analyzers support a limited range of heuristics. MetaOpt [57] only analyzes heuristics that are expressed as convex optimization or a set of feasibility constraints. FPerf [9], CCAC [12], and Virelay [33] are custom-designed for specific domains (queue management, congestion control, and scheduling, respectively). Many common classes of heuristics, such as ML-based heuristics, fall outside their scope.

<table><tr><td>Tool</td><td>No Heuristic Optimization/Modeling</td><td>Structure-aware Search</td><td>General Domain</td></tr><tr><td>MetaEase</td><td></td><td></td><td></td></tr><tr><td>Black-box Search</td><td>V</td><td>X</td><td></td></tr><tr><td>MetaOpt [57]</td><td>X</td><td>V</td><td>V</td></tr><tr><td>Virelay [33]</td><td>X</td><td>V</td><td>X</td></tr><tr><td>XPlain [43]</td><td>X</td><td></td><td></td></tr><tr><td>FPerf [9]</td><td>X</td><td></td><td>X</td></tr></table>

Table 1: We compare MetaEase with prior analyzers. Unlike black-box methods, MetaEase leverages heuristic and optimal structure to guide the search, and unlike model-based approaches, it does not require a mathematical model of the heuristic. Here, we refer to tools that use information from the heuristic or the benchmark to guide their exploration (as opposed to treating them as black box) as “structure aware”.

While most heuristic developers have little experience in formal analysis to model heuristics mathematically, we observe that implementations of heuristics are often readily available – after all, one must execute the heuristic to use it! Similarly, benchmark models are usually available and rarely pose a problem<sup>1</sup>. Motivated by this, our goal is to directly find the inputs that make a heuristic implementation underperform its benchmark as much as possible, with only access to its source code.

We could treat the heuristic as a black box when we solve the problem using of-the-shelf techniques such as sample-based gradient ascent [71], Bayesian optimization [18], hill climbing [27], and simulated annealing [46]. These methods sample inputs 𝐼 ∈ ℝ<sup>𝑛</sup>, compute the performance gap for each (i.e., Benchmark(𝐼) − Heuristic(𝐼)), and iteratively move toward worse-performing regions. However, such a search quickly becomes impractical: for each sample, we must solve the benchmark — often an NP-hard or otherwise costly optimization — to evaluate the outcome and compute the next search direction. Worse, the search frequently gets stuck in local optima and requires multiple runs from diferent starting points. This approach scales poorly, especially on large problem instances (see Fig. 15 and §6.1).

We present MetaEase, a performance analyzer that enables heuristic developers to directly evaluate a heuristic implementation and overcomes the limitations of black-box search. MetaEase takes as input (1) the heuristic implementation (written in C) and (2) a benchmark, specified as an optimization model whose solution represents the best achievable performance for the problem. Developers may trade of speed and provide an implementation of the benchmark instead. MetaEase finds the input 𝐼<sup>∗</sup> that maximizes the performance gap between the benchmark and the heuristic. Developers can optionally impose constraints to restrict the search (e.g., to consider only likely inputs). Tab. 1 shows how MetaEase improves upon the state of the art. Unlike prior analyzers [9, 33, 43, 57], MetaEase does not require a mathematical model of the heuristic. It relies solely on a benchmark formulation—typically well studied and easy to specify for most problems. Crucially, users define the benchmark once per domain (e.g., multi-commodity flow for trafic engineering), while heuristics change frequently and vary widely. This separation enables MetaEase to analyze diverse heuristics without repeated modeling efort.

MetaEase addresses black-box search limitations: on the high-level MetaEase runs gradient ascent <sup>2</sup> search on Eq. 1, but unlike black-box approaches, it uses the heuristic’s structure to guide its search and has a mechanism to reduce expensive benchmark calls. It exploits the linearity of diferentiation in Eq. 1 and expresses the ascent direction as ∇Benchmark(𝐼)− ∇Heuristic(𝐼), which allows it to compute the two terms separately. This gradient-based approach provides search progress for Eq. 1 without repeatedly solving the benchmark (§8.2).

For the heuristic term, we fit a smooth surrogate (a Gaussian process [75]) to Heuristic(𝐼) within a small neighborhood of input 𝐼 and diferentiate it to estimate ∇Heuristic(𝐼). As the search progresses, MetaEase updates the surrogate to approximate Heuristic(𝐼) locally. We also show this surrogate-guided direction is more eficient than black-box approaches (Fig. 15).

By itself, when we use it to solve non-convex problems such as ours, a simple gradient-based search such as this will take a long time to converge. Even when it does (because the problem is non-convex), it may converge to local optima. Our key contribution is to exploit the structure of the problem we are trying to solve in order to mitigate these issues.

MetaEase’s second key idea is one ofthe two key innovations we introduce to enable this: we use symbolic execution tools for static analysis of the heuristic’s code to select initial seed points for the search. Black-box methods often start from random inputs, many of which fall into the same “equivalence class” where the heuristic behaves identically. Instead, MetaEase uses KLEE [19], a robust and well-known symbolic execution tool [14,20], to extract inputs that exercise diferent code paths. We then run gradient ascent from each seed in parallel and report the maximum performance gap across all searches. Our results show that MetaEase finds gaps up to 44× larger than those from random initialization (§8.1).

To our knowledge, MetaEase is the first system that lets developers analyze their existing implementations (as code) of deployed heuristics and quantify when and by how much they underperform relative to a benchmark. MetaEase can analyze heuristic implementation, and we show that it supports nonconvex and probabilistic heuristics, which prior work in this space cannot analyze. We used MetaEase to analyze heuristics from five common problem domains in networking and distributed systems (vector bin packing, WAN trafic engineering, Arrow [89], knapsack, and maximum weight matching). MetaEase matched or exceeded the performance gap the state-of-the-art found (which in most cases solves the problem optimally) in 67% of our experiments, was within 1−15% for

(a) Simple topology.

30% of cases, and within ∼ 35% in the rest. MetaEase gives up optimality guarantees (it no longer can guarantee that it finds the input that causes the worst possible underperformance) to provide ease-of-use. We have open-sourced MetaEase for the community at https://github.com/microsoft/MetaEase.

## 2 Motivation and MetaEase Overview

Our goal is to find inputs that maximize the performance gap between the heuristic and the benchmark (Eq. 1). Several tools already address this problem. We explain how existing heuristic analyzers operate and use an example to show their limitations. In this discussion,we focus on tools that supporta broad range of heuristics and exclude those limited to specific domains [9, 10, 12, 33] (we describe these works in detail in the related work).

## 2.1 How existing methods solve the problem

Heuristic analyzers. We know of two general-purpose heuristic analyzers: MetaOpt [57] and XPlain [43]. MetaOpt solves a bi-level optimization problem and takes as input a mathematical model of the heuristic (and the benchmark), provided either as an optimization problem or as a set of constraints — it supports convex or feasibility heuristics. XPlain [43] lets users model heuristics in a network-flow-based domain-specific language and compiles the model into an optimization problem that MetaOpt supports. Virelay [33] is a scheduling heuristic analyzer that uses formal methods: it encodes heuristic performance as satisfiability constraints (generalizing feasibility constraints) and uses an SMT solver (Z3 [28]) to find instances where the heuristic underperforms. Virelay’s SMT-based encoding may be adaptable to other domains.

Black-box methods. Black-box methods (e.g., multi-start hill climbing [27], simulated annealing [46], sample-based gradient [17]) treat both benchmark and heuristic as black boxes. They do not require a mathematical model but are often sample-ineficient, seed-sensitive, and stall in local optima. We discuss the challenges of these approaches in §2.3.

## 2.2 Why existing heuristic analyzers are hard to use

Consider a simple trafic engineering heuristic that operates as follows (Code 1): (1) route the largest 20% of demands optimally, ignoring the rest; (2) freeze these allocations and construct a residual graph by adjusting capacities based on the previous step; and (3) allocate the remaining demands optimally on this residual graph. The goal of this heuristic is to reduce the number of variables in the trafic engineering optimization problem, which enables faster solutions.

One might expect that it is straightforward to use existing tools to analyze this heuristic since MetaOpt and XPlain support the underlying convex trafic engineering optimization. The heuristic essentially solves two optimization instances: first for the largest 20% of demands, then for the remainder. Indeed, MetaOpt and XPlain model a similar heuristic called “demand pinning,” which fixes small demands to the shortest paths before it routes the rest.

![](images/149e6e6116aa83bb36711ec412b3cbbcf26800a95618f88da1c6be62c7b5e50e.jpg)  
(b) Expressing top-20% selection in MetaOpt using its helperfunctions

Figure 1: How we can express the “top-20% of demands” as (a) code, and (b) in MetaOpt. MetaOpt’s encoding requires much more expertise and optimization background.
<table><tr><td></td><td></td><td></td><td></td><td></td><td></td></tr><tr><td></td><td></td><td><img src="images/0f842eecd619cbb0cbfb1a4560eea3d5d55f3bbbff7207840ef48a159a876fea.jpg"/></td><td></td><td></td><td></td></tr><tr><td colspan="4"></td><td colspan="2"></td></tr></table>

(b) Hill-Climbing results.  
Figure 2: Black-box approaches struggle to find large performance gaps. Hill-Climbing stalls under random initialization, yielding small gaps and long runtimes, and succeeds only with carefully selected inputs (\*).

It is trivial to select the top 20% of demands in code (Fig. 1a). In contrast, it is hard to do so in MetaOpt because demands are variables within the verifier (the input vector 𝐼 in Eq. 1), which makes it impossible to order them explicitly during problem formulation. To find the top 20%, we must encode the sorting process itself—a task that is dificult to model. We show how to achieve this in MetaOpt (Fig. 1b). Encoding sorting is inherently complex (the exact details are not critical here). A further complication is that the two optimizations must execute sequentially, which is dificult to express (see App. A for details). These challenges are not unique to our setting; similar issues arise in max–min fair trafic engineering methods [58], which also require explicit modeling of sorting-based allocations.

This example shows why it is hard to model even a simple heuristic as an optimization. The MetaOpt authors employ big-M techniques and methods to “convexify” optimizations for such cases. These techniques are dificult for non-experts to devise and apply. Similar challenges occur when one expresses the heuristic as SMT constraints in Virelay.

In our experience, encoding this simple heuristic in MetaOpt required roughly two full days of efort by an author familiar with both MetaOpt and the TE domain, even with AI assistance (see Fig. 19); whereas implementing it as code took less than five minutes. Because developers must repeat this modeling efort for every new or modified heuristic, the re-modeling efort quickly accumulates.

## 2.3 Why Black-Box search algorithms do not work

A naive approach is to treat the problem as a black-box search: we run both the benchmark and the heuristic on selected input instances and navigate the input space to find larger performance gaps. But the benchmark/optimal solution for most problems we study is slow—heuristics often approximate NP-hard problems—so each instance is expensive to evaluate. This approach also overlooks information in the heuristic’s source code and the benchmark’s mathematical representation.

Consider a highly simplified trafic engineering (TE) example (Fig. 2). We ran a multi-start hill-climbing [27] search. With random demand initializations, the search stalls (Fig. 2) and fails to uncover a meaningful performance gap. Only after we manually inject a specially crafted input (marked as \* in the table) does it discover a meaningful gap, and even then each instance takes minutes to evaluate.

These issues are common in black-box algorithms: they often converge to poor local optima, are highly sensitive to initialization, and run slowly (see also Fig. 9 and §7).

## 2.4 MetaEase overview

MetaEase strikes a balance between black-box methods and model-based analyzers. Similar to black-box methods, it does not require a mathematical formulation of the heuristic, but it uses the heuristic’s code structure to guide the search. We show MetaEase’s high-level design in Fig. 3.

MetaEase enables developers to analyze any heuristic directly from its code. It requires a mathematical model only for the benchmark. This burden is minimal because we need to model each problem domain once and MetaEase already models many. These benchmarks are often fixed, canonical, reusable, and well-optimized. For example, Arrow [89] models the optimal cross-layer Optical–IP problem and MetaOpt [57] models the optimal vector bin packing and packet scheduling solutions. Users may provide a benchmark implementation, though this may reduce eficiency.

MetaEase finds inputs that cause the heuristic to underperform relative to the benchmark. It (1) uses the linear separability of the performance gap objective (Eq. 1) to do gradient ascent, and (2) smartly generates seeds from static analysis of the heuristic’s code to improve search eficiency. We further introduce novel techniques that allow us to navigate non-diferentiable regions in (§3.4).

(1) Gradient ascent: The Gradient Ascent Module (Fig. 3) exploits the separability of Gap(𝐼) = Benchmark(𝐼) − Heuristic(𝐼) to compute gradients for the benchmark and heuristic independently. When the benchmark is provided as an optimization formulation, we derive the Lagrangian (§3.1) and compute its gradient directly,avoiding repeated (costly) optimal runs. This approach scales better and outperforms black-box methods (see §6.1 and §8.2). If the optimization formulation is unavailable, MetaEase uses the same mechanism that it uses for the heuristic to approximate the benchmark gradient.

To estimate the heuristic’s gradient, we adopt a surrogatebased approach [24, 30, 32, 40, 70], suited for unknown or non-diferentiable objectives. At each step, MetaEase fits a Gaussian process to a local region and uses it to compute the heuristic’s gradient (Fig. 5, §3.2). When gradient ascent moves beyond this region, we retrain the process. Gaussian processes approximate any function with suficient data [42, 54] and provide closed-form gradients [54].

(2) Seed generation: The seed generator module (Fig. 3) mitigates poor local optima. Unlike black-box methods that rely on random restarts, we symbolically analyze the heuristic’s code using KLEE [19]. KLEE explores branch structures (e.g., if/else conditions) and returns concrete inputs that traverse distinct execution paths (Fig. 4). Each path defines an input region where the heuristic follows the same control flow, and forms equivalence classes of distinct behaviors.

MetaEase performs “path-aware” gradient ascent within each equivalence class and reports the maximum performance gap across classes. This approach does not have to cross non-diferentiable regions of the heuristic’s code because it treats path conditions as boundaries (§3.4).

In the end, MetaEase reports the true gap by executing both the benchmark and the heuristic on the discovered final input, independent of the Lagrangian-based objective used to guide the search.

## 3 MetaEase Approach

MetaEase uses the heuristic implementation to guide the search, which allows it to handle non-convex and non-diferentiable heuristics—cases that prior methods cannot address. In this section, we show how MetaEase overcomes the key challenges outlined earlier. MetaEase:

• does not solve the costly benchmark repeatedly when it maximizes the performance gap (§3.1);

• uses a local surrogate model to estimate the gradients of arbitrary heuristics (§3.2);

• selects informed seeds for gradient-based search to prevent poor local optima (§3.3); and

• ensures stable progress even in the presence of non-diferentiabilities (§3.4).

Some of our ideas are inherently novel (e.g., symbolic execution and path-based gradients to identify equivalence classes and help avoid issues with non-diferentiable regions in the input space). Others are well-known in the optimization literature [17, 75], but we integrate them into MetaEase in way that allows it to function as a general-purpose heuristic analyzer. We aim to maximize Gap(𝐼) without repeatedly solving the costly benchmark. We use gradient ascent. Since gradients <sub>are</sub> <sub>linear,</sub> <sub>we</sub> <sub>decompose</sub> <sub>∇</sub>(<sub>Benchmark(𝐼) −</sub> <sub>Heuristic(𝐼)</sub>) as ∇Benchmark(𝐼)−∇Heuristic(𝐼), and estimate each term separately. We start with the benchmark.

![](images/5a4985e3c00142f677ffbeb156b47fb9f81bd7ffd9454edbd565c85454f32d1d.jpg)  
Figure 3: MetaEase. MetaEase has two components: a seed generator that derives equivalence classes from the heuristic implemen tation through symbolic execution, and a gradient ascent process that uses the benchmark formulation to compute the gradient of the Lagrangian and the heuristic code for an approximate gradient to guide the search.

![](images/9f65ce80dfa14b17ff25e2cd83799902fe479d1276098b8a18f2bd50e6e92e61.jpg)  
Figure 4: KLEE [19] symbolically explores the heuristic code and generates inputs for distinct code paths. Each path represents an equivalence class of inputs sharing the same control flow; here, KLEE produces one input per branch condition.

## 3.1 How MetaEase estimates ∇Benchmark(𝐼)

We use an established Lagrangian-based method to estimate the gradient [17, 26, 55]. We describe the technique below.

Benchmark as an optimization. The benchmark is itself, in general, an optimization:

$$
\begin{array} { c } { { \mathrm { B e n c h m a r k } ( I ) { = } \displaystyle { \operatorname* { m a x } _ { x ^ { o } } f _ { \mathrm { B } } ( x ^ { o } ; I ) } } } \\ { { \mathrm { s . t . } ~ g _ { i } ( x ^ { o } ; I ) { \geq } 0 , ~ i { = } 1 , . . . , m , ~ h _ { j } ( x ^ { o } ; I ) { = } 0 , ~ j { = } 1 , . . . , p . } } \end{array}\tag{2}
$$

Here, $x ^ { o }$ are the benchmark’s decision variables (e.g., how much flow to allocate on each path in trafic engineering), $g _ { i }$ are the 𝑚 inequality constraints (e.g., the capacity constraints), and $h _ { j }$ are the 𝑝 equality constraints (e.g., flow conservation). The variables 𝐼 are inputs to the benchmark problem (e.g., the demand matrix). Intuitively, the benchmark defines the optimal outcome fora given input𝐼—forexample,in trafic engineering, it computes the maximum total flow that we can route.

Step 1. Lagrangian. The gradient ∇Benchmark(𝐼) captures the change in the benchmark’s optimal value under small perturbations of 𝐼. We would have to re-solve the benchmark for each perturbation of 𝐼 to directly compute it, which is costly. Instead, we use the benchmark’s Lagrangian, which combines the objective and the constraints:

$$
\displaystyle \mathcal { L } ( x ^ { o } , \lambda , \nu ; I ) \triangleq f _ { \mathrm { B } } ( x ^ { o } ; I ) + \sum _ { i = 1 } ^ { m } \lambda _ { i } g _ { i } ( x ^ { o } ; I ) + \sum _ { j = 1 } ^ { p } \nu _ { j } h _ { j } ( x ^ { o } ; I )\tag{3}
$$

Here, $\lambda _ { i } ~ \geq ~ 0$ are dual variables for the 𝑚 inequality constraints $g _ { i } ,$ and $\nu _ { j }$ are dual variables for the 𝑝 equality constraints $h _ { j }$ . We can approximate how the benchmark’s optimal objective changes with the change of 𝐼 when we analyze the gradients of  with respect to these variables. This allows us to estimate ∇Benchmark(𝐼) without repeatedly solving the full optimization.

Step 2. Duality. The Lagrangian approximates the benchmark’s optimal value. By weak duality [17], we find an upper bound on the true benchmark value for input 𝐼 if we maximize the Lagrangian over the benchmark’s decision variables $x ^ { o . }$

$$
\mathrm { B e n c h m a r k } ( I ) \le \operatorname* { s u p } _ { x ^ { o } } \mathcal { L } ( x ^ { o } , \lambda , \nu ; I ) , \quad \lambda \ge 0 .
$$

Here sup (supremum) simply means the largest value of  over all possible choices of $x ^ { o }$

When the benchmark is convex, strong duality [17] tells us something stronger: we can exactly recover the benchmark value if we optimize in two stages— we first take the maximum over $x ^ { o }$ and then the minimum over the dual variables 𝜆,𝜈:

$$
{ \mathrm { B e n c h m a r k } } ( I ) { = } \operatorname* { m i n } _ { \nu , \lambda \geq 0 } \operatorname* { s u p } _ { x ^ { o } } \mathcal { L } ( x ^ { o } , \lambda , \nu ; I ) .
$$

This “max–min” structure is called a saddle-point: one set of variables $( x ^ { o } )$ aims to maximize the objective, while the dual variables aim to minimize it. For clarity, we denote ascent variables in green and descent variables in red.

Step 3. Compute the gradient. Our goal is to estimate ∇Benchmark(𝐼)—the sensitivity of the benchmark’s optimal value to changes in 𝐼. The saddle-point form is useful because the Lagrangian already encodes how both the objective and the constraints respond to 𝐼. Empirically, even for non-convex benchmarks, we can find a reliable direction for ∇Benchmark(𝐼) if we follow the gradients of the saddle-point expression.

We treat the saddle-point as a joint optimization and update each variable according to its role:

• maximize over variables $x ^ { o }$ (the benchmark’s decisions),

• minimize over the dual variables $\lambda , \nu$ (the penalties on constraints), and

• ascend in the input 𝐼 (the parameter we care about).

In practice, we take an ascend step for 𝑥<sup>𝑜</sup> and 𝐼, and descend for 𝜆 and 𝜈. We approximate ∇Benchmark(𝐼) through these coordinated updates, which allows us to not re-solve the benchmark optimization in each step.

When a benchmark’s optimization model is unavailable, developers can provide its implementation. In this case, to compute the benchmark’s gradient, we use the same surrogate-based method as for the heuristic. We describe how we estimate ∇Heuristic(𝐼) next.

## 3.2 How MetaEase estimates ∇Heuristic(𝐼)

Now that we can estimate ∇Benchmark(𝐼), we also need ∇Heuristic(𝐼). Unlike the benchmark, we do not have a mathematical formulation of the heuristic, only its implementation. We therefore use a surrogate-based approach [24,30,32,40,70]. The idea is to build a local surrogate around the current input 𝐼 ∈ ℝ<sup>𝑛</sup> and use the surrogate’s gradient as an estimate of the heuristic’s gradient (Fig. 5).

We define a hypercube (the Δ-neighborhood) centered at 𝐼 with side length Δ > 0. We draw 𝑁 samples from this hypercube, run the heuristic implementation on each sample, and fit a Gaussian process (GP) model to the results. We then use the GP’s closed-form gradient to approximate ∇Heuristic(𝐼) and update 𝐼 along that direction. As the search progresses, MetaEase refits the GP whenever 𝐼 leaves its current hypercube to ensure the surrogate reflects local behavior.

Gaussian processes are a natural fit because they provide smooth, diferentiable surrogates with analytically computable gradients [75] (App. B). Intuitively, the GP fits a smooth curve through the heuristic’s local outputs, which lets us diferentiate the surrogate rather than the heuristic itself. This yields eficient gradient estimates and reduces runtime. Compared with finite-diference methods, where we would have to evaluate the heuristic along all 𝑛 coordinate directions<sup>3</sup>, MetaEase requires far fewer heuristic evaluations (§8.3).

## 3.3 How MetaEase avoids bad local optima

When an optimization problem is non-convex, gradient-based methods can get trapped in local optima [17]. Tools such as MetaOpt use mixed-integer solvers to solve the optimization directly and largely avoid this issue. MetaOpt supports only convex heuristics or those expressible as feasibility problems. In contrast, MetaEase accepts any heuristic implementation, which may be non-convex or otherwise ill-behaved. Therefore, we need a strategy for cases where gradient-based search converges to poor local optima.

![](images/b84a967e3f7bbe9deb0a7e110fa45c13227ab2fa00955b89cb625d6ba7af443f.jpg)  
Figure 5: MetaEase fits a localGaussian-process (GP) surrogate to heuristic evaluations near the current input and uses GP’s analytical gradient to estimate gradient of heuristic.

A common mitigation is random multi-start, which restarts the search from multiple random initial seeds [46]. Although this approach improves coverage of the input space, it does not guarantee that we find an optimal or near-optimal solution. As problem size increases, the number of starting seeds we need grows substantially [46].

MetaEase uses the heuristic code to find search seeds. To increase the likelihood that MetaEase finds larger gaps than random seeding, we use the heuristic’s implementation. We identify equivalence classes of inputs that trigger the same behavior in the heuristic and use a representative from each class as seeds. We then run the gradient search we described earlier within each class and retain the best gap across classes.

MetaEase uses KLEE to find equivalence classes. We use KLEE [19], which is a mature, robust, and well-known symbolic execution tool [2,14,19, 20], to symbolically execute the heuristic and produce representative inputs for distinct code-paths. <sup>4</sup> Symbolic execution is a well-studied concept in formal methods that is used to automatically derive test cases from a target program’s source code. For MetaEase, the test inputs serve as the seed values for its search. In most cases, each code-path corresponds to a set of distinct “choices” the heuristic makes on a given input. This means the heuristic treats inputs that follow the same code-path in the same way — the property we seek in an equivalence class. KLEE returns a set of input seeds 𝐼 ∈ KLEE(Heuristic) where each input has a diferent code-path signature, ℎ. We run gradient ascent in parallel across multiple equivalence classes starting from KLEE points. In some cases, KLEE discovers only a single code-path for a heuristic. This indicates that symbolic execution has not exposed any meaningful branching behavior; in such cases, we revert to random multi-start.

## 3.4 How MetaEase avoids heuristic non-diferentiability

Many heuristics contain conditional logic. For example, the demand pinning heuristic we studied in MetaOpt pins small demands before it optimally routes the remainder; the heuristic in §2 sorts demands and routes the top 20% first; and the first-fit decreasing heuristic for bin packing sorts items and then places them from smallest to largest. Such branching decisions create highly non-convex and non-diferentiable regions in the gap function. In these regions, the gradient can assume extreme values, which causes gradient ascent to repeatedly overshoot or undershoot the true optimum (§8.2).

![](images/3155206c557278234472ecec78e8740730625e6869b4c4742a85a3c431f8db78.jpg)  
Figure 6: One step of gradient ascent in MetaEase. We move along the estimated gap gradient (𝜂 ⋅ 𝑔); if the step remains within the same code path, we take it; otherwise, we project to teh most-aligned point 𝑧 that preserves the path. See Algo. 1.

To mitigate this, MetaEase restricts its search within an equivalence class of inputs, i.e., inputs that follow the same code path in the heuristic. Empirically, we find that within each equivalence class the heuristic is much smoother, which makes gradient ascent more stable and efective. While this is not guaranteed to always find the global optimum, in practice it consistently leads to higher gaps.

Fig. 6 and Algo. 1 show how MetaEase performs a pathaware gradient step. After it computes the benchmark gradient (§3.1) and use the GP surrogate to compute the heuristic gradient (§3.2), MetaEase first attempts a regular gradient ascent step. If the step remains in the same code path, it is taken directly. If instead it crosses into a new path, MetaEase projects the update back into the current equivalence class: from the GP training samples it selects the point whose direction is most aligned with the gradient and moves there instead.

This path-aware technique keeps the search within a single equivalence class, and avoids large jumps across non-diferentiable regions. In practice, this allows MetaEase to explore both sides of non-diferentiable boundaries separately and reliably uncover higher performance gaps (§8.2). For further details, see App. C.

## 4 Optional Optimizations

MetaEase can analyze any heuristic implementation that operates on numerical inputs. In this section, we discuss optional optimizations that improve MetaEase’s runtime and memory eficiency for larger problem instances. Users can disable these optimizations to run the vanilla MetaEase implementation, which still analyzes the heuristic and computes the worst-case gap, though with higher time and memory costs. We evaluate the benefits of these optimizations in §8.

Algorithm 1: Path-aware gradient step in MetaEase   
Input: Block size Δ, samples 𝑁, step size 𝜂   
1 ℎ←path(𝐼) // current code path   
2 𝐗←{𝑢∈SAMPLEBOX(𝐼,Δ)∣path(𝑢)=ℎ}   
3 𝐘 ← [Heuristic(𝑥) ∣ 𝑥 ∈ 𝐗]   
4 Heuristic ←FITGP(𝐗,𝐘)   
5 Compute 𝑔 ←∇Benchmark(𝐼)   
6 Compute 𝑔<sub>ℎ</sub> ←∇Heuristic<sub>𝐺𝑃</sub>(𝐼)   
7 $g  g _ { b } - g _ { h }$   
8 $\tilde { I }  I + \eta \cdot g$   
9 if path( $\tilde { I } ) = h$ then   
10 $I  \tilde { I }$ // stay in same path   
11 else   
12 Pick $z \in \mathbf { X }$ most aligned with 𝑔   
13 $I  z$ // project back into path

## 4.1 Projected gradients

When we study large problem instances, we have to look at higher dimensional inputs. This increases the runtime of two MetaEase components: (1) KLEE [19] may take longer to run; (2) we may need more samples to train the Gaussian Process.

To maintain low runtime despite these increases, we use the technique of projected gradients [21]. We select a subset of 𝐾 input dimensions andfreeze the remaining dimensions. We then apply MetaEase in the subspace defined by the selected 𝐾 dimensions. Afterward, we unfreeze these values and choose a new subset of dimensions to continue the search. This approach mitigates the slowdowns in (1) and (2) but may afect the quality of the resulting solution.

Developers can use this feature to quickly estimate the heuristic’s worst-case performance. We discuss runtime optimizations combined with this approach in App. F.

## 4.2 Domain customization

As in most verification problems, domain knowledge improves runtime. Users can input additional hints to help MetaEase. Hints are optional, domain-specific assumptions that users provide to symbolic execution. These hints help prune “obviously” uninteresting (easy) inputs and improve scalability. Hints do not afect correctness. MetaEase works without hints, but KLEE may explore many trivial cases and become slower without them. We translate hints to constraints before we use them. Developers can specify two categories of hints:

Range constraints: intervals that restrict the input range; Hardness predicates: conditions over the input space that developers believe cause the heuristic to underperform.

Consider our earlier example: developers know that demands stressing certain edge capacities in the graph are critical—if no demand overloads an edge, we can satisfy all demands without dificulty. Developers can encode this condition as a predicate in MetaEase (see App. E for an example).

![](images/b69281f7f089ae18db46f06f8013beb6e4577c8b2591805f3551007983bbe689.jpg)  
(a) Abilene

![](images/a3530e2155d178fdd1f39f038791d2f36c530daf570f1b61bb81e1d46f40f5cd.jpg)  
(b) SWAN

![](images/6438db599409ce3b071eecffbf52f2d190610a786c6bb6a2dae70b21e0cad606.jpg)  
(c) B4  
Figure 7: MetaEase and MetaOpt exhibit similar behavior and reach comparable performance gaps over time in Demand Pinning for production topologies.

## 5 Evaluation Overview

MetaEase applies across domains such as wide-area and optical-IP cross-layer trafic engineering, knapsack problems, vector bin packing, and maximum weight matching. We evaluate MetaEase on deterministic (greedy, sort-based, and conditional), randomized, and DNN-based heuristics. Our results show that MetaEase consistently ranks among the top two approaches. In 14 experiments, it matches the worst-case gap of MetaOpt, which computes the exact optimum when run to completion. In six additional experiments, it achieves at least 85–99% of MetaOpt’s performance and outperforms all black-box methods in 22 out of 25 experiments.

## 5.1 Experiment setup

Implementation. We use KLEE [19] to compute heuristic equivalence classes and OR-tools [64] to solve benchmark optimization problems. We used each problem’s optimal solution as a benchmark. To train Gaussian process surrogates for a given input, we uniformly sample 𝑁 = 100 points from a hypercube centered on that input. We set the hypercube size to Δ=1% of the input space (§3.2)<sup>5</sup>.

Metrics. We define the normalized gap as the performance diference between the benchmark and the heuristic, divided by the maximum value either can obtain on any input. For instance, in the case of trafic engineering, the normalized gap corresponds to the diference in total flow, divided by the sum of link capacities in the network. For each method, we report the maximum normalized gap they discovered. We also track runtime. Allexperiments run on an IntelXeon E5-2630 v4 CPU @ 2.20 GHz with 24 cores and 23 GB of memory, and use all available threads. See App. G for detailed MetaEase runtimes.

## 6 MetaEase vs MetaOpt

We evaluate the relative performance gap MetaEase finds compared to MetaOpt. MetaOpt is an open-source optimizationbased heuristic analyzer our team previously developed and supports several heuristics (see Tab. 2). For heuristics that are dificultorimpossible to model in MetaOpt,we compare against black-box baseline methods. For cases in which MetaOpt requires additional time to converge (and may exceed MetaEase ’s time budget), we report those extended results in §G.1.

<table><tr><td></td><td>Benchmark</td><td>Heuristic</td></tr><tr><td>TE</td><td>MaxFlow [49,57]</td><td>DP [48] (conditional) POP [61] (random) Alg in §2 (sorting) DOTE [65] (DNN)</td></tr><tr><td>VBP</td><td>Optimal [82]</td><td>FFD [63]</td></tr><tr><td>Knapsack</td><td>Optimal [82]</td><td>Sort-based greedy [31]</td></tr><tr><td>Optical-IP TE</td><td>Optimal [89]</td><td>Arrow [89]</td></tr><tr><td>MWM</td><td>Optimal [82]</td><td>Greedy [82]</td></tr></table>

Table 2: Overview of the domains and heuristics we explored in this work. (TE: Trafic Engineering, DP: Demand Pinning, VBP: Vector Bin Packing, MWM: Maximum Weight Matching). Arrow is randomized and optimization-based.

## 6.1 Trafic Engineering

We evaluated several types of trafic engineering heuristics (Tab. 2) to show MetaEase is general: Demand Pinning, which is conditional; POP, which involves randomness; and the heuristic in §2, which relies on sorting.

We use the total demand the algorithm routes as our performance metric. Following MetaOpt, we normalize the performance gap by the sum of all link capacities. We evaluate heuristics on two large topologies (Cogentco, Uninett2010) from [1] and three public production topologies: B4 [39], Abilene [79], and SWAN [35] <sup>6</sup>. The average link capacity in each topology is 200 Gbps. For Cogentco and Uninett2010, we restrict the routing to the 4-shortest paths. For other topologies, we use all the available paths. We use projected gradients with 𝐾 = 16 and allow demands to vary within 2× the average link capacity. For Demand Pinning [48], MetaEase discovers performance gaps larger or within 90% of what MetaOpt discovers across all topologies (Tab. 3); especially on larger topologies (Cogentco and Uninett2010), where MetaOpt takes longer to find the performance gap. Fig. 7 shows the evolution of the normalized maximum gap over time for production topologies, where both methods exhibit similar behavior. MetaEase finishes much faster than MetaOpt when we use it to analyze Demand Pinning. This is because of the simple control flow (e.g., threshold branches like “if demand < threshold then X, else Y”), where the maximum gap to optimal typically occurs at the boundaries. Symbolic execution eficiently generates inputs near these boundaries, which gives MetaEase an advantage.

<table><tr><td></td><td>Abilene</td><td>B4</td><td>Cogentco</td><td>Swan</td><td>Uninett2010</td></tr><tr><td>DP</td><td>122%</td><td>91%</td><td>451%</td><td>99%</td><td>129%</td></tr><tr><td>PoP</td><td>98%</td><td>89%</td><td>88%</td><td>91%</td><td>65%</td></tr></table>

Table 3: Gap Ratio (%) of MetaEase relative to MetaOpt.
<table><tr><td>Topology</td><td>∆ Time (h) (MetaOpt− MetaEase)</td><td>MetaEase Gap (%)</td><td>MetaOpt Gap (%)</td></tr><tr><td>Abilene</td><td>0.50</td><td>30%</td><td>0.02%</td></tr><tr><td>B4</td><td>0.88</td><td>25.47%</td><td>25.47%</td></tr><tr><td>Uninett2010</td><td>11.6</td><td>12.86%</td><td>0%</td></tr><tr><td>Cogentco</td><td>10.4</td><td>4.36%</td><td>0%</td></tr></table>

Table 4: For the heuristic in §2, MetaEase finds the same or a larger performance gap faster than MetaOpt on all topologies.

For POP [61], we compare MetaEase against MetaOpt in Tab. 3. POP divides node pairs and their demands uniformly at random into partitions and assigns each partition an equal share of link capacities. It then solves the original optimization problem (e.g., max-flow) independently for each partition. We report the expected gap. MetaEase’s results are within 12% of MetaOpt on most topologies and within 35% for Uninett2010. MetaOpt ran faster than MetaEase for POP. Analyzing POP using MetaEase is slower because POP runs separate optimizations for each partition and lacks distinct code paths. Thus, KLEE produces no output, impacting convergence.

For the example heuristic in §2, Tab. 4 shows the comparison results. We observe an unexpected result: the heuristic is optimal on the SWAN topology, and neither MetaEase nor MetaOpt found a scenario where it underperforms. On larger topologies, MetaEase finds scenarios with up to 30% larger performance gaps than MetaOpt within the same time. We set MetaOpt’s timeout to 4× that of MetaEase and applied its partitioning technique for eficiency. Despite these adjustments, MetaOpt still could not find scenarios where the heuristic underperforms on most topologies.

## 6.2 Vector Bin Packing (VBP)

MetaEase finds equal or better performance gaps than MetaOpt in 4 of 6 settings (Tab. 5). VBP is commonly used in Virtual Machine Placement [63], where the goal is to pack multi-dimensional items into bins of fixed capacity. Performance in VBP depends on the number of used bins, with fewer being better. The optimal form of VBP is APX-hard [84], so many practitioners use first fit decreasing (FFD), a greedy and iterative heuristic [63].

![](images/379cab97207fb2bec05f6037ccdea9e56ea37f0c7573cc6643ddcb8ebaf5295e.jpg)  
Figure 8: ForDemand Pinning,MetaEase finds largergaps compared to all the black-box baselines for the same time budget. We normalize the gap by the total capacity in each topology.

<table><tr><td>Setting (#Balls, #Dims)</td><td>(10,1)</td><td>(10,2)</td><td>(15,1)</td><td>(15,2)</td><td>(20,1)</td><td>(20,2)</td></tr><tr><td>Gap Ratio (%) MetaEase / MetaOpt</td><td>100%</td><td>66%</td><td>100%</td><td>75%</td><td>100%</td><td>250%</td></tr></table>

Table 5: MetaEase finds comparable gaps to MetaOpt across diferent problem sizes for FFD.

For FFD, MetaEase nearly always matches MetaOpt. In one large-scale setting, MetaEase’s performance gap is 2.5× larger than that of MetaOpt – MetaOpt failed to improve its objective even after 80 hours. Although MetaEase takes longer (due to KLEE), it continues to progress to a higher gap.

## 7 MetaEase vs Black-Box Approaches

We compare MetaEase and black-box methods including random sampling, hill climbing [27], simulated annealing [46], and sample-based gradient ascent. We run each baseline 10 times with diferent random seeds under the same time budget as MetaEase and report the maximum gap across runs.

## 7.1 MetaEase can analyze any numerical heuristic

For Demand Pinning [48], compared to black-box baselines, MetaEase finds up to 7.3× larger performance gaps under the same time budget (Fig. 8). Fig. 9 shows the progress of each algorithm over time for publicly available topologies. We set the demand pinning threshold to 5% of average link capacities. DOTE [65]. We evaluate DOTE, a DNN-based trafic engineering heuristic that MetaOpt does not support. In this case, we compare MetaEase against the DNN analyzerin [59]. MetaEase finds the largest performance gap among all the baselines (Tab. 6). We used the open-source DOTE implementation [66] and trained it on the Abilene topology until it reached 99.95% testaccuracy. We compare againstthe solution from [59] (which the authors provided) as well as black-box search methods.

For POP [61], Fig. 10 shows that MetaEase finds larger performance gap compared to black-box baselines across production topologies (Abilene, B4, SWAN) under the same time budget. For the example heuristic in §2, MetaEase also outperforms black-box algorithms (Fig. 20).

![](images/d01fab35122775479e8e59054c41a3fac95b23c80dcd6bbc67d3b8c7b362cb17.jpg)  
(a) Abilene

![](images/c8836b18cb7244a4d6e6d0a73a9a12f630dd7ed5936e4dc97d5fac11929d9231.jpg)  
(b) SWAN

![](images/4e39e3f7999476a5994b11cbb8aa068d2f8bdbf96b6790d8dfb1ee0b74b63365.jpg)  
(c) B4  
Figure 9: MetaEase finds larger performance gaps faster compared to black-box approaches. For a fair comparison, we allow all methods to fully utilize all threads available on the machine.

![](images/15da91cf13e0f438844a0e8d1d09039391b163c7425421a571f13cf854895a3d.jpg)  
Figure 10: MetaEase finds a larger performance gap than blackbox baselines for POP across production topologies under the same time budget.

![](images/77e406cdc15ccb216df00bd8512d4accb466b541d8a166c77541a94bf13795ae.jpg)  
Figure 11: MetaEase outperforms all the baselines when it analyzes knapsack problems for 20, 30, 40, and 50 items. We normalized the gaps by number ofitems multiplied by the upper bound on each item’s weight.

## 7.2 MetaEase can analyze diverse problem domains

Domains where the optimal benchmark solution is convex, such as trafic engineering, are well-suited for MetaEase. We show MetaEase also performs well on other (non-convex) problems using four examples (Tab. 2):

For Knapsack, MetaEase again shows larger performance gaps relative to all black-box baselines (Fig. 11). Given a set of items with associated weights and values, the knapsack problem determines which subset of items maximizes the total value while ensuring the total weight does not exceed a specified limit. It is NP-complete [82] and is used to solve problems such as LTE downlink scheduling [31]. We analyze the commonly used greedy heuristic [31], which computes (1) each item’s value-to-weight ratio, (2) sorts items by this ratio, and (3) picks items in order until capacity is exhausted.

<table><tr><td>Method</td><td>Normalized Max Gap</td></tr><tr><td>MetaEase</td><td>73.13%</td></tr><tr><td>DNN Analyzer in [59]</td><td>71.84%</td></tr><tr><td>Random</td><td>63.02%</td></tr><tr><td>Simulated Annealing</td><td>61.39%</td></tr><tr><td>Hill Climbing</td><td>58.78%</td></tr><tr><td>Sample-based Gradient</td><td>58.78%</td></tr></table>

Table 6: For DOTE, MetaEase finds the largest performance gap on the Abilene topology.

![](images/940daa72fb247ad01b1c756f29c017c6cc3b44e0acdaa8a190ba9b4ad85d5a20.jpg)  
Figure 12: For Arrow, MetaEase finds larger gaps in the same time budget. We show the maximum gaps normalized by the total capacity of the healthy network.

Black-box approaches also perform well here: when item values and weights vary widely, the greedy heuristic is more likely to underperform, and random sampling is more likely to encounter these adverse cases.

For Arrow [89], MetaEase outperforms black-box baselines (Fig. 12). To our knowledge, no other heuristic analyzer, including MetaOpt, can analyze Arrow since it solves a non-convex optimization with an objective. Arrow jointly assigns optical resources (wavelengths and fibers) after a fiber cut. It introduces a randomized heuristic through its LotteryTickets concept and models the heuristics as a mixed-integer optimization. As a result, the heuristic has a single code path, and although we lose the advantages of using KLEE, MetaEase is still able to find competitive performance gaps.

![](images/107da89eb6402e50d6f18a08a42070a49025dcd72fe351d96b46134f547f5335.jpg)  
Figure 13: MetaEase finds the largest performance gap across most topologies when we use it to analyze a greedy heuristic that solves the maximum weight matching problem.

![](images/0c2fbefb8204e94c4ac3fa3d3211d85c2ee05e386f978d046c046b795bc0b59e.jpg)  
Figure 14: MetaEase with hints consistently produces larger performance gaps overthe baselines,followedclosely by vanilla MetaEase. All MetaEase variants outperform the baselines.

Random search also performs well in this problem because it is very lightweight and explores more samples than other methods. In contrast, MetaEase incurs overhead to run KLEE and train a Gaussian Process; the former provides minimal benefit.

We use the B4 topology (12 nodes, 39 optical links) and the IBM topology (17 nodes, 154 optical links) in our experiments [89]. We run Arrow with 3 LotteryTickets and consider 3 single-fiber cut scenarios. We repeat each setting 10 times and verified that this sample size captures Arrow’s variance.

For Maximum Weight Matching, MetaEase shows the largest performance gap on the Abilene, Cogentco, and Uninett2010 topologies and consistently ranks among the top two approaches (Fig. 13). Given a graph with weighted edges, maximum weight matching selects a set of non-overlapping edges to maximize the sum of their weights. Prior work used it to understand the throughput limits of datacenter topologies [41, 60]. We analyze a greedy heuristic from [82] and omit the details for brevity.

## 8 Evaluating MetaEase’s Design Choices

We now demonstrate how each module in MetaEase contributes to its improved performance where we analyze the demand pinning heuristic using public topologies.

## 8.1 Seed generation module

MetaEase uses KLEE to partition inputs into equivalence classes and seeds the gradient-based search with samples from each class. Developers may optionally provide domain knowledge to select better starting points for each class (see §4.2).

We compare MetaEase w/ hints with three alternatives in Fig. 14: (i) MetaEase without hints; (ii) using 30 random starting points; and (iii) replacing KLEE with an LLM that analyzes the code and generates equivalence classes. For the latter, we prompted GPT-5 in reasoning mode to analyze the heuristic’s code along with the topology and generate diverse demand matrices exposing diferent heuristic behaviors (see Fig. 21).

MetaEase with hints consistently finds gaps that are larger or comparable to vanilla MetaEase, and it is on average 1.6× faster. MetaEase also discovers substantially larger performance gaps than other methods. Surprisingly, the LLM-based equivalence classes did not improve the gradient-based search — this may mean we need to engineer a better prompt, but it may also indicate that LLMs are not well suited to this problem.

## 8.2 Gradient ascent module

Path-based gradients help with non-diferentiability. We analyze the Demand Pinning heuristic on the Abilene topology. In this case, KLEE returned a starting point for an equivalence class that fell exactly at the demand pinning threshold. The gradient-based search then identified a larger performance gap than this initial point. Using a path-based gradient allowed us to find an even greater gap compared to a search that did not remain within the same equivalence class (Fig. 15–left).

Efectiveness of Gaussian Process-Based Search. We compared gradient ascent using Gaussian Process surrogates with two sample-based variants: (1) directly estimating heuristic’s gradient and running gradient ascent for each code path, and (2) the traditional sample-based gradient ascent search. Both sample-based approaches were slower (Fig. 15–middle).

Sample-based gradient ascent is less eficient than the Gaussian Process approach (Fig. 15–right), requiring 4× more heuristic calls than MetaEase. For 𝑑 variables, it requires 𝑑 +1 heuristic calls per step, whereas MetaEase makes only 𝑁 calls, regardless of the number of variables. This gap widens on larger topologies: MetaEase is 16.6× faster for Demand Pinning on B4 and 2.8× faster on Abilene (Fig. 15–middle).

## 8.3 The impact of hyperparameters

MetaEase has three main hyper-parameters: the number of dimensions for projected gradients (𝐾), the block size for training the Gaussian Process (Δ), and the number of samples per block (𝑁). 𝐾 introduces a trade-of between input space exploration and the time required to run KLEE and train the

![](images/e73d49a4edcb29a35bcf1f338c2f19ae87796bfc099fa331a5fd23dd1dcd8382.jpg)  
Time (seconds)

![](images/ee885631450a4683fa1333416764d97cf5864b3c3ca76b882da45eae60e09ae4.jpg)

![](images/8fb25540d594352a1fb21d5e3933b740d661e9d3a5a39492ea8a3542aa083fdb.jpg)  
Total Heuristic Calls

Figure 15: “Path-based” and “Surrogate-based” methods are efective: (left) MetaEase’s gradient ascent improves upon the initial point and handles the discontinuities; (middle) surrogate-based is faster than sample-based variants, including vanilla sample-based and one where it only estimates heuristic’s gradient; (right) MetaEase reduces the number of heuristic calls.  
![](images/979f8f448398771aed4cef96c7d275ac6b1854e9900f1f283387b4109e1d4b7f.jpg)  
Figure 16: The number of dimensions in projected gradients (𝐾) introduces a tradeof between the quality of the discovered performance gap and the runtime.

Gaussian Process (Fig. 16). Block size introduces another trade-of: larger blocks reduce the accuracy of the Gaussian Process surrogate and the gradient estimate, while very small blocks increase MetaEase’s runtime (Fig. 17). The number of samples per block, 𝑁, directly afects the accuracy of the Gaussian Process (Fig. 18). We evaluate the Gaussian Process using 200 held-out samples. We observe that increasing 𝑁 improves surrogate quality but also increases runtime.

![](images/05cdc9c40ede746c9ff31a07e304816a615aeb3c80b0f5b9e398db6ba0ab667e.jpg)  
Figure 17: The block size Δ introduces a tradeof: a larger Δ reduces the quality of the approximate gradient (which causes oscillations in MetaEase), while a smaller Δ increases runtime.

## 9 Related Work

General domain heuristic analyzers. To our knowledge, MetaEase is the first general heuristic analyzer that operates without a mathematical model of the heuristic, instead exploiting its structure to guide search. Prior approaches either encode heuristics into analytic abstractions—such as XPlain’s network-flow model [43] or MetaOpt’s optimization formulation [57]—or treat them as black boxes, using simulated annealing, hill climbing [27,46], sample-based gradient methods [71], Bayesian/surrogate optimization [18, 30, 32, 40, 42, 54, 70, 75], or derivative-free global search [24]. Symbolic execution tools likewise generate targeted adversarial test cases [19, 23, 62]. Domain-specific analysis and anomaly detection. Several systems focus on specific domains: Virelay verifies scheduling heuristics with SMT [33], and FPerf synthesizes adversarial packet schedules to expose throughput and fairness issues [9]. For congestion control, CCAC symbolically explores adversarial traces [12], constraint-guided templates yield provable guarantees [6], and prior work identifies starvation pathologies [11]. Analytic models reveal stability and fairness problems, from classic TCP fluid models [56] to modern analyses of high-bandwidth flow control [29] and CCAs like BBR [73]. HotCocoa adds NIC-oriented abstractions for implementing and analyzing CCAs [10]. Other works motivate solver- or test-based analyzers: Bufy ofers a solver-agnostic language for performance analysis [76]; DNS studies find combined performance and security bugs [51]; Dote exposes adversarial samples in learning-enabled systems [59]; and Raha detects WAN degradation [13]. Control-plane verification has advanced significantly [4,16,67,68,74,78,80,81]. Collie extends these eforts to RDMA subsystems [47]. A number of prior works have used symbolic execution to analyze performance in specific domains [22, 36–38]. None are as comprehensive nor as easy to use as MetaEase (or MetaOpt even). MetaEase uses symbolic execution as a guide not to directly solve the problem.

![](images/2aeb5c9938b41370dc7ae033bf3e9f12d3852537bf9e0ba45061dd41fd00d955.jpg)  
Figure 18: Training the Gaussian Process with more samples improves accuracy but increases runtime.

## 10 Limitations and Scope

Scope. MetaEase analyzes heuristics directly from their implementation. In principle, it applies to any heuristic that takes concrete inputs and ultimately produces a numeric performance output; if the outcome is purely categorical with no meaningful numeric interpretation, MetaEase does not apply. MetaEase assumes piecewise-smooth functions in its pathaware gradients. We assume, within a fixed code-path, the heuristic is approximately smooth — this is when the local GP surrogate provides a useful direction. If the heuristic remains highly discontinuous even within a code-path, surrogate gradients can become noisy and search quality degrades.

Scalability, symbolic execution limits, and failure cases. Symbolic execution is hard to scale. Heuristics where the implementation creates extreme path explosion, deep input-independent loops, or complex stateful data structures are dificult for KLEE (or similar symbolic-execution tools) to cover exhaustively. In such cases, MetaEase may start from incomplete seed coverage and can fall back to random multi-start or user-guided seeding constraints. Likewise, as input dimensionality and benchmark complexity increase, runtime grows and convergence may slow. MetaEase is a heuristic search method and is not guaranteed to find the global maximum gap.

## 11 Discussion

MetaEase extends beyond heuristic analysis. Raha [13] shows worst-case network degradation can be found by searching over adversarial conditions. MetaEase can similarly treat failure scenarios as inputs 𝐼 (e.g.,link or node failures) and maximize the performance gap subject to plausibility constraints (e.g., at most 𝑘 simultaneous failures). This yields the same Stackelberg-style formulation as in our main objective [57]. A full empirical study of this setting is left to future work.

Alternative definitions of equivalence classes may also work. Our goal was to find regions in the input space where the heuristic makes the same decision, which motivated our use of KLEE. However, other mechanisms may perform better for certain heuristics, and we leave this for future work.

We can find equivalence classes in the benchmark,too. Users can provide the benchmark implementation instead of the optimization model. In such cases,we can apply KLEE to the benchmark and define equivalence classes as the Cartesian product of the classes returned for the benchmark and the heuristic.

MetaEase and MetaOpt are complementary. MetaOpt is preferable when the heuristic can be cleanly modeled as a mathematical program and its solver scales. It provides stronger guarantees, but it is impractical for heuristics with complex control flow, sorting, randomness, or machine learning components that are hard to encode. In such cases,MetaEase is preferable because it analyzes the source code directly without re-modeling.

Random black-box methods may sufice in some cases. For some heuristics (e.g., Arrow), the performance curve is nearly flat. In such scenarios, random black-box techniques can explore the search space quickly and achieve a performance gap close (though still smaller) to that of MetaEase. Detecting when a heuristic falls into this category could enable switching to these faster methods when appropriate.

We can make MetaEase faster. Since we run MetaEase’s gradient ascent from diferent seeds in parallel, we can improve speed without an inherent upper limit by using more threads.

MetaEase can help with heuristic design. MetaEase’s output is not just a gap value; it is a set of concrete worst-case inputs together with the decision regimes that lead to large degradation. This enables an actionable workflow to improve heuristics: (i) root-cause analysis by inspecting which branches are triggered, (ii) safe deployment by converting recurring failure patterns into runtime checks and fallbacks, (iii) regression testing by adding discovered inputs to a stress-test suite, and (iv) heuristic improvement and robustness by using these hard cases for manual refinement or automated LLM-based tools [34, 45].

## 12 Conclusion

To our knowledge, MetaEase is the first general-domain heuristic analyzer that analyzes a heuristic’s implementation and enables heuristic developers to quantify the performance risk it imposes on their networks. Unlike prior approaches, MetaEase requires no mathematical formulation of a heuristic, making it more accessible to developers. MetaEase combines symbolic execution and gradient-based search to find the maximum gap between heuristics and benchmarks. Our evaluation across diverse heuristics and domains demonstrates its efectiveness. We plan to open-source MetaEase to support developers in assessing heuristic risks.

## Acknowledgements

This work was funded in part by Microsoft Research internship and the U.S. National Science Foundation under Award No. 2212102. We sincerely thank Amin Khodaverdian for his valuable support. We also thank Frank Wang for his feedback. Finally, we thank our shepherd, Chang Lou, and the NSDI committee for their valuable guidance and feedback.

## References

[1] Internet topology zoo. http://www.topology-zoo.o rg/. Accessed: 2025-09-11.

[2] Klee documentation (v2.1). https://klee-se.org/ releases/docs/v2.1/docs/. Accessed: 2025-09-18.

[3] Soheil Abbasloo, Chen-Yu Yen, and H. Jonathan Chao. Classic meets modern: a pragmatic learning-based congestion control for the internet. In Proceedings ofthe Annual Conference of the ACM Special Interest Group on Data Communication on the Applications, Technologies, Architectures, and Protocols for Computer Communication, SIGCOMM ’20, page 632–647, New York, NY, USA, 2020. Association for Computing Machinery.

[4] Anubhavnidhi Abhashkumar, Aaron Gember-Jacobson, and Aditya Akella. Tiramisu: Fast and general network verification. In USENIX Symposium on Networked Systems Design and Implementation (NSDI), pages 201–219, 2020.

[5] Vamsi Addanki, Maria Apostolaki, Manya Ghobadi, Stefan Schmid, and Laurent Vanbever. Abm: Active bufer management in datacenters. In Proceedings of the ACM SIGCOMM 2022 Conference, pages 36–52, New York, NY, USA, 2022. Association for Computing Machinery.

[6] Anup Agarwal, Venkat Arun, Devdeep Ray, Ruben Martins, and Srinivasan Seshan. Towards provably performant congestion control. In 21st USENIX Sympo sium on Networked Systems Design and Implementation (NSDI 24), pages 951–978, 2024.

[7] Albert Gran Alcoz, Alexander Dietmüller, and Laurent Vanbever. {SP-PIFO}: Approximating {Push-In}{First-Out} behaviors using {Strict-Priority} queues. In 17th USENIX Symposium on Networked Systems Design and Implementation (NSDI 20), pages 59–76, 2020.

[8] Albert Gran Alcoz, Balázs Vass, Pooria Namyar, Behnaz Arzani, Gábor Rétvári, and Laurent Vanbever. Everything matters in programmable packet scheduling. In 22nd USENIX Symposium on Networked Systems Design and Implementation (NSDI 25), pages 1467–1485, 2025.

[9] Mina Tahmasbi Arashloo, Ryan Beckett, and Rachit Agarwal. Formal methods for network performance analysis. In 20th USENIX Symposium on Networked Systems Design and Implementation (NSDI 23), 2023.

[10] Mina Tahmasbi Arashloo, Monia Ghobadi, Jennifer Rexford, and David Walker. Hotcocoa: Hardware congestion control abstractions. In Proceedings of the 16th ACM Workshop on Hot Topics in Networks, HotNets ’17, page 108–114, New York, NY, USA, 2017. Association for Computing Machinery.

[11] Venkat Arun, Mohammad Alizadeh, and Hari Balakrishnan. Starvation in end-to-end congestion control. In Proceedings of the ACM SIGCOMM 2022 Conference, pages 177–192, 2022.

[12] Venkat Arun, Mina Tahmasbi Arashloo, Ahmed Saeed, Mohammad Alizadeh, and Hari Balakrishnan. Toward formally verifying congestion control behavior. In Proceedings ofthe 2021 ACM SIGCOMM 2021 Conference, SIGCOMM ’21, 2021.

[13] Behnaz Arzani, Sina Taheri, Pooria Namyar, Ryan Beckett, Siva Kakarla, and Elnaz Jallilipour. Raha: A general tool to analyze wan degradation. In Proceedings of the ACM SIGCOMM 2025 conference, 2025.

[14] Roberto Baldoni, Emilio Coppa, Daniele Cono D’Elia, Camil Demetrescu, and Irene Finocchi. A survey of symbolic execution techniques. ACM Computing Surveys, 51(3), 2018.

[15] Hugo Barbalho, Patricia Kovaleski, Beibin Li, Luke Marshall, Marco Molinaro, Abhisek Pan, Eli Cortez, Matheus Leao, Harsh Patwari, Zuzu Tang, et al. Virtual machine allocation with lifetime predictions. Proceedings of Machine Learning and Systems, 5:232–253, 2023.

[16] Ryan Beckett, Ratul Mahajan, Jitendra Padhye, and David Walker. A general approach to network configuration verification (minesweeper). In ACM SIGCOMM, pages 321–334, 2017.

[17] Stephen Boyd and Lieven Vandenberghe. Convex Optimization. Cambridge University Press, 2004.

[18] Eric Brochu, Vlad M Cora, and Nando De Freitas. A tutorial on bayesian optimization of expensive cost functions, with application to active user modeling and hierarchical reinforcement learning. arXiv preprint arXiv:1012.2599, 2010.

[19] Cristian Cadar, Daniel Dunbar, Dawson R Engler, et al. Klee: Unassisted and automatic generation of high-coverage tests for complex systems programs. In OSDI, volume 8, pages 209–224, 2008.

[20] Cristian Cadar and Koushik Sen. Symbolic execution for software testing: Three decades later. Communications of the ACM, 56(2):82–90, 2013.

[21] Paolo H. Calamai and Jorge J. More. Projected gradient methods for linearly constrained problems. In Nonlinear Programming 3, pages 71–116. Springer, 1987.

[22] Yiyang Chang, Sanjay Rao, and Mohit Tawarmalani. Robust validation of network designs under uncertain demands and failures. In 14th USENIX Symposium on Networked Systems Design and Implementation (NSDI

17), pages 347–362, Boston, MA, March 2017. USENIX Association.

[23] Koen Claessen and John Hughes. Quickcheck: a lightweight tool for random testing of haskell programs. In Proceedings ofthefifth ACM SIGPLAN international conference on Functional programming, pages 268–279, 2000.

[24] Andrew R. Conn, Katya Scheinberg, and Luis N. Vicente. Introduction to Derivative-Free Optimization. SIAM, 2009.

[25] Emilie Danna, Subhasree Mandal, and Arjun Singh. A practical algorithm for balancing the max-min fairness and throughput objectives in trafic engineering. In 2012 Proceedings IEEE INFOCOM. IEEE, 2012.

[26] John M. Danskin. The theory of max–min, with applications. SIAM Journal on Control, 5(1):64–104, 1967.

[27] Lawrence Davis. Bit-climbing, representational bias, and test suite design. In Proc. 4th Int’l Conf. on Genetic Algorithms, pages 18–23. Morgan Kaufmann, 1991.

[28] Leonardo De Moura and Nikolaj Bjørner. Z3: An eficient smt solver. In International conference on Tools and Algorithms for the Construction and Analysis of Systems, pages 337–340. Springer, 2008.

[29] Nandita Dukkipati and Nick McKeown. Flow control in fast long-distance networks. In IEEE INFOCOM, pages 1079–1088, 2006.

[30] David Eriksson, Michael Pearce, Jacob Gardner, Ryan D. Turner, and Matthias Poloczek. Scalable global optimization via local bayesian optimization. In NeurIPS, 2019.

[31] Nasim Ferdosian, Mohamed Othman, Borhanud din Mohd Ali, and Kweh Yeah Lun. Greedy–knapsack algorithm for optimal downlink resource allocation in lte networks. Wireless Networks, 22(5):1427–1440, 2016.

[32] Alexander Forrester, András Sobester, and Andy Keane. Engineering Design via Surrogate Modelling: A Practical Guide. Wiley, 2008.

[33] Saksham Goel, Benjamin Mikek, Jehad Aly, Venkat Arun, Ahmed Saeed, and Aditya Akella. Quantitative verification of scheduling heuristics, 2023.

[34] Pouya Hamadanian, Pantea Karimi, Arash Nasr-Esfahany, Kimia Noorbakhsh, Joseph Chandler, Ali ParandehGheibi, Mohammad Alizadeh, and Hari Balakrishnan. Glia: A human-inspired ai for automated systems design and optimization, 2025.

[35] Chi-Yao Hong, Srikanth Kandula, Ratul Mahajan, Ming Zhang, Vijay Gill, Mohan Nanduri, and Roger Wattenhofer. Achieving high utilization with software-driven wan. In Proceedings of the ACM SIGCOMM 2013 Conference on SIGCOMM, pages 15–26, 2013.

[36] Yigong Hu, Gongqi Huang, and Peng Huang. Automated reasoning and detection of specious configuration in large systems with symbolic execution. In 14th USENIX Symposium on Operating Systems Design and Implementation (OSDI 20), pages 719–734. USENIX Association, November 2020.

[37] Rishabh Iyer, Katerina Argyraki, and George Candea. Automatically reasoning about how systems code uses the CPU cache. In 18th USENIX Symposium on Operating Systems Design and Implementation (OSDI 24), pages 581–598, Santa Clara, CA, July 2024. USENIX Association.

[38] Rishabh Iyer, Luis Pedrosa, Arseniy Zaostrovnykh, Solal Pirelli, Katerina Argyraki, and George Candea. Performance contracts for software network functions. In 16th USENIX Symposium on Networked Systems Design and Implementation (NSDI 19), pages 517–530, 2019.

[39] Sushant Jain, Alok Kumar, Subhasree Mandal, Joon Ong, Leon Poutievski, Arjun Singh, Subbaiah Venkata, Jim Wanderer, Junlan Zhou, Min Zhu, et al. B4: Experience with a globally-deployed software defined wan. ACM SIGCOMM Computer Communication Review, 43(4):3–14, 2013.

[40] Donald R. Jones, Matthias Schonlau, and William J. Welch. Eficient global optimization of expensive black-box functions. Journal ofGlobal Optimization, 13(4):455–492, 1998.

[41] Sangeetha Abdu Jyothi, Ankit Singla, P. Brighten Godfrey, and Alexandra Kolla. Measuring and understanding throughput of network topologies. In SC ’16: Proceedings of the International Conference for High Performance Computing, Networking, Storage and Analysis, pages 761–772, 2016.

[42] Motonobu Kanagawa, Philipp Hennig, Dino Sejdinovic, and Bharath K Sriperumbudur. Gaussian processes and kernel methods: A review on connections and equivalences. arXivpreprintarXiv:1807.02582,2018. Posterior mean of GP regression equals kernel ridge regression.

[43] Pantea Karimi, Solal Pirelli, Siva Kesava Reddy Kakarla, Ryan Beckett, Santiago Segarra, Beibin Li, Pooria Namyar, and Behnaz Arzani. Towards safer heuristics with xplain. In Proceedings ofthe 23rdACM Workshop on Hot Topics in Networks, pages 68–76, 2024.

[44] Pantea Karimi, Solal Pirelli, Siva Kesava Reddy Kakarla, Ryan Beckett, Santiago Segarra, Beibin Li, Pooria Namyar, and Behnaz Arzani. Towards safer heuristics with xplain, 2024.

[45] Pantea Karimi, Dany Rouhana, Pooria Namyar, Siva Kesava Reddy Kakarla, Venkat Arun, and Behnaz Arzani. Robust heuristic algorithm design with llms, 2025.

[46] Scott Kirkpatrick, C Daniel Gelatt Jr, and Mario P Vecchi. Optimization by simulated annealing. science, 220(4598):671–680, 1983.

[47] Xinhao Kong, Yibo Zhu, Huaping Zhou, Zhuo Jiang, Jianxi Ye, Chuanxiong Guo, and Danyang Zhuo. Collie: Finding performance anomalies in {RDMA} subsystems. In 19th USENIX Symposium on Networked Systems Design and Implementation (NSDI 22), pages 287–305, 2022.

[48] Umesh Krishnaswamy, Rachee Singh, Nikolaj Bjørner, and Himanshu Raj. Decentralized cloud wide-area network trafic engineering with {BLASTSHIELD}. In 19th USENIX Symposium on Networked Systems Design and Implementation (NSDI 22), pages 325–338, 2022.

[49] Umesh Krishnaswamy, Rachee Singh, Paul Mattes, Paul-Andre C Bissonnette, Nikolaj Bjørner, Zahira Nasrin, Sonal Kothari, Prabhakar Reddy, John Abeln, Srikanth Kandula, et al. {OneWAN} is better than two: Unifying a split {WAN} architecture. In 20th USENIX Symposium on Networked Systems Design and Implementation (NSDI 23), pages 515–529, 2023.

[50] Averill M. Law. Simulation Modeling and Analysis. McGraw-Hill Education, New York, 5 edition, 2015.

[51] Si Liu, Huayi Duan, Lukas Heimes, Marco Bearzi, Jodok Vieli, David Basin, and Adrian Perrig. A formal framework for end-to-end dns resolution. In Proceedings ofthe ACMSIGCOMM2023 Conference, pages 932–949, 2023.

[52] Kshiteej Mahajan, Arjun Balasubramanian, Arjun Singhvi, Shivaram Venkataraman, Aditya Akella, Amar Phanishayee, and Shuchi Chawla. Themis: Fair and eficient {GPU} cluster scheduling. In 17th USENIX Symposium on Networked Systems Design and Implementation (NSDI 20), pages 289–304, 2020.

[53] Nick McKeown. The islip scheduling algorithm for input-queued switches. IEEE/ACM transactions on networking, 2002.

[54] Charles A Micchelli, Yuesheng Xu, and Haizhang Zhang. Universal kernels. Journal of Machine Learning Research, 7:2651–2667, 2006.

[55] Paul Milgrom and Ilya Segal. Envelope theorems for diferential and nondiferentiable optimization. Econometrica, 70(2):583–601, 2002.

[56] Vishal Misra, Wei-Bo Gong, and Don Towsley. Fluidbased analysis of a network of aqm routers supporting tcp flows with an application to red. In ACM SIGCOMM, pages 151–160, 2000.

[57] Pooria Namyar, Behnaz Arzani, Ryan Beckett, Santiago Segarra, Himanshu Raj, Umesh Krishnaswamy, Ramesh Govindan, and Srikanth Kandula. Finding adversarial inputs for heuristics using multi-level optimization. In 21st USENIX Symposium on Networked Systems Design and Implementation (NSDI 24), pages 927–949, 2024.

[58] Pooria Namyar, Behnaz Arzani, Srikanth Kandula, Santiago Segarra, Daniel Crankshaw, Umesh Krishnaswamy, Ramesh Govindan, and Himanshu Raj. Solving {Max-Min} fair resource allocations quickly on large graphs. In 21st USENIX Symposium on Networked Systems Design and Implementation (NSDI 24), 2024.

[59] Pooria Namyar, Michael Schapira, Ramesh Govindan, Santiago Segarra, Ryan Beckett, Siva Kesava Reddy Kakarla, and Behnaz Arzani. End-to-end performance analysis of learning-enabled systems. In Proceedings of the 23rd ACM Workshop on Hot Topics in Networks, HotNets ’24, page 86–94, New York, NY, USA, 2024. Association for Computing Machinery.

[60] Pooria Namyar, Sucha Supittayapornpong, Mingyang Zhang, Minlan Yu, and Ramesh Govindan. A throughputcentric view of the performance of datacenter topologies. In Proceedings of the 2021 ACM SIGCOMM 2021 Conference, SIGCOMM ’21, page 349–369, New York, NY, USA, 2021. Association for Computing Machinery.

[61] Deepak Narayanan, Fiodar Kazhamiaka, Firas Abuzaid, Peter Kraft, Akshay Agrawal, Srikanth Kandula, Stephen Boyd, and Matei Zaharia. Solving large-scale granular resource allocation problems eficiently with pop. In Proceedings of the ACM SIGOPS 28th Symposium on Operating Systems Principles, pages 521–537, 2021.

[62] Carlos Pacheco, Shuvendu K Lahiri, Michael D Ernst, and Thomas Ball. Feedback-directed random test generation. In 29th International Conference on Software Engineering (ICSE’07), pages 75–84. IEEE, 2007.

[63] Rina Panigrahy, Kunal Talwar, Lincoln Uyeda, and Udi Wieder. Heuristics for vector bin packing. January 2011.

[64] Laurent Perron and Vincent Furnon. Or-tools.

[65] Yarin Perry, Felipe Vieira Frujeri, Chaim Hoch, Srikanth Kandula, Ishai Menache, Michael Schapira, and Aviv Tamar. {DOTE}: Rethinking (predictive){WAN} trafic

engineering. In 20th USENIX Symposium on Networked Systems Design and Implementation (NSDI 23), pages 1557–1581, 2023.

[66] PredWanTE. Predwante/dote: Implementations for dote trafic engineering. https://github.com/PredWan TE/DOTE, 2023. Accessed: 2025-09-03.

[67] Divya Raghunathan, Ryan Beckett, Aarti Gupta, and David Walker. Acorn: Network control plane abstraction using route nondeterminism. arXiv preprint arXiv:2206.02100, 2022.

[68] Divya Raghunathan et al. Abstract interpretation of distributed network control planes (shapeshifter). In ACM Symposium on Principles of Programming Languages (POPL), pages 213–227, 2020.

[69] Sudarsanan Rajasekaran, Manya Ghobadi, and Aditya Akella. {CASSINI}:{Network-Aware}job scheduling in machine learning clusters. In 21st USENIX Symposium on Networked Systems Design and Implementation (NSDI 24), pages 1403–1420, 2024.

[70] Carl Edward Rasmussen and Christopher K. I. Williams. Gaussian Processes for Machine Learning. MIT Press, 2006.

[71] Herbert Robbins and Sutton Monro. A stochastic approximation method. The Annals ofMathematical Statistics, 22(3):400–407, 1951.

[72] Ahmed Saeed, Nandita Dukkipati, Vytautas Valancius, Vinh The Lam, Carlo Contavalli, and Amin Vahdat. Carousel: Scalable trafic shaping at end hosts. In Proceedings ofthe Conference ofthe ACM Special Interest Group on Data Communication, pages 404–417, 2017.

[73] Simon Scherrer, Markus Legner, Adrian Perrig, and Stefan Schmid. Model-based insights on the performance, fairness, and stability of bbr. In Proceedings ofthe 22nd ACM Internet Measurement Conference, pages 519–537, 2022.

[74] Johann Schlamp,Matthias Wählisch,Thomas C. Schmidt, Georg Carle, and Ernst W. Biersack. Cair: Using formal languages to study routing, leaking, and interception in bgp. arXiv preprint arXiv:1605.00618, 2016.

[75] Matthias Seeger. Gaussian processes for machine learning. International journal of neural systems, 14(02):69–106, 2004.

[76] Amir Seyhani, Junyi Zhao, Aarti Gupta, David Walker, and Mina Tahmasbi Arashloo. Bufy: A formal languagebased framework for network performance analysis. In Proceedings of the 23rd ACM Workshop on Hot Topics in Networks, HotNets ’24, page 95–102, New York, NY, USA, 2024. Association for Computing Machinery.

[77] Aashaka Shah, Vijay Chidambaram, Meghan Cowan, Saeed Maleki, Madan Musuvathi, Todd Mytkowicz, Jacob Nelson, Olli Saarikivi, and Rachee Singh. {TACCL}: Guiding collective algorithm synthesis using communication sketches. In 20th USENIX Symposium on Networked Systems Design and Implementation (NSDI 23), pages 593–612, 2023.

[78] Xiaozhe Shao, Zibin Chen, Daniel Holcomb, and Lixin Gao. Accelerating bgp configuration verification through reducing cycles in smt constraints (binode). IEEE/ACM Transactions on Networking, 2021.

[79] Stanford University IT. Abilene core topology. Technical web page, 2015. Accessed: 2025-09-11.

[80] S. Stefen et al. Probabilistic verification of network configurations (netdice). In ACM SIGCOMM, 2020.

[81] Alan Tang, Ryan Beckett, Steven Benaloh, Karthick Jayaraman, Tejas Patil, Todd Millstein, and George Varghese. Lightyear: Using modularity to scale bgp control plane verification. In Proceedings ofthe ACM SIGCOMM 2023 Conference, ACM SIGCOMM ’23, page 94–107, New York, NY, USA, 2023. Association for Computing Machinery.

[82] V.V. Vazirani. Approximation Algorithms. Springer Berlin Heidelberg, 2013.

[83] Guohui Wang, David G. Andersen, Michael Kaminsky, Konstantina Papagiannaki, T.S. Eugene Ng, Michael Kozuch,and Michael Ryan. c-through: part-time optics in data centers. In Proceedings oftheACMSIGCOMM2010 Conference, SIGCOMM ’10, page 327–338, New York, NY, USA, 2010. Association for Computing Machinery.

[84] Gerhard J. Woeginger. There is no asymptotic ptas for two-dimensional vector packing. Information Processing Letters, 64(6):293–297, 1997.

[85] Zhuolong Yu, Chuheng Hu, Jingfeng Wu, Xiao Sun, Vladimir Braverman, Mosharaf Chowdhury, Zhenhua Liu, and Xin Jin. Programmable packet scheduling with a single queue. In Proceedings of the 2021 ACM SIGCOMM 2021 Conference, pages 179–193, 2021.

[86] Haoyu Zhang, Logan Stafman, Andrew Or, and Michael J Freedman. Slaq: quality-driven scheduling for distributed machine learning. In Proceedings of the 2017 Symposium on Cloud Computing, pages 390–404, 2017.

[87] Yiwen Zhang, Xumiao Zhang, Ganesh Ananthanarayanan, Anand Iyer, Yuanchao Shu, Victor Bahl, Z Morley Mao, and Mosharaf Chowdhury. Vulcan: Automatic query planning for live {ML} analytics. In 21st USENIX Symposium on Networked Systems Design and Implementation (NSDI 24), pages 1385–1402, 2024.

[88] Liangyu Zhao, Siddharth Pal, Tapan Chugh, Weiyang Wang, Jason Fantl, Prithwish Basu, Joud Khoury, and Arvind Krishnamurthy. Eficient {Direct-Connect} topologies for collective communications. In 22nd USENIX Symposium on Networked Systems Design and Implementation (NSDI 25), pages 705–737, 2025.

[89] Zhizhen Zhong,Manya Ghobadi,Alaa Khaddaj,Jonathan Leach, Yiting Xia, and Ying Zhang. Arrow: restorationaware trafic engineering. In Proceedings ofthe 2021 ACMSIGCOMM2021 Conference, pages 560–579, 2021.

## A Encoding a New TE Heuristic in MetaOpt

We wanted to analyze a new sort-based heuristic in MetaOpt. This heuristic routes the demands and selects the top 20% as critical demands,route those demands on the network optimally in stage 1, and then route the rest of the non-critical demands on the residual capacities optimally in stage 2 (see Code 1).

Code 1: New Sort-based Trafic Engineering Heuristic

```c
double SortBasedHeuristic(Graph *G) {
// collect and sort demands
Demands D = positive_demands(G);
sort_desc(D);
// split top 20% as critical
int k = max(1, 0.2 * size(D));
Demands Critical = top_k(D, k);
Demands Remaining = rest(D, Critical);
// solve optimal on critical demands first
Routing
criticalRoutes = SolveOptimal(G, Critical);
// Adjust the capacities
Graph G = AdjustCapacities(G, criticalRoutes);
// solve optimal on non critical demands
Routing
nonCriticalRoutes = SolveOptimal(G, Remaining);
return G->total_met_demands;
}
```

We formulated this heuristic in MetaOpt (see Fig. 19). This formulation is convoluted despite the helper functions MetaOpt provides. The user has to find a way to extract the non-convex parts of the optimization into the outer problem (Raha [13] describes a similar challenge).

To see why this is hard in MetaOpt, let us go through how we can sort the top 20% of demands as part of the optimization. First, we need to introduce binary variables $c _ { i }$ which indicate whether a demand is in the top 20% or not. We face two challenges: (1) since binary variables are non-convex we need to make sure that we do not use them directly to model the heuristic; (2) we need to set the values such that $c _ { i }$ is 1 if the demand falls in the top 20% and to 0 otherwise (since we do not know the values of the demands before we solve the optimization problem we cannot set these values ahead oftime). Constraints 10-15 in Fig. 19 allows us to solve the second problem and we also have to apply tricks to move the values $c _ { i }$ out of the heuristic model to avoid the non-convexity they introduce.

Note that optimization formulation is error-prone and it requires careful considerations and testing. Consequently, it’s not straightforward to just ask LLMs to write them. There needs to be human interventions to make sure the formulations are correct.

## B Gaussian Process Surrogate Gradient

A Gaussian Process (GP) is a function of the form:

$$
\mathrm { H e u r i s t i c } _ { G P } ( I ) { = } m ( I ) { + } C o v ( I , { \bf X } ) { \bf K } ^ { - 1 } \left( { \bf y } { - } m ( { \bf X } ) \right)
$$

which we need to train in order to find the mean function $m ( \cdot )$ , and the covariance kernel $C o v ( \cdot )$ . To train it, we use data $( \mathbf { X } , \mathbf { y } )$ , where $\mathbf { X } = \{ x _ { 1 } , \ldots , x _ { N } \}$ are samples from the input region $\Delta ^ { n }$ and they all are in the same code-path, and $\mathbf { y } = { \big ( } { \mathrm { H e u r i s t i c } } ( x _ { 1 } ) , . . . , { \mathrm { H e u r i s t i c } } ( x _ { N } ) { \big ) } ^ { \intercal }$ are the outputs when we run the heuristic on the input samples.

The analytic gradient of the Gaussian process at 𝐼 is

$$
\nabla \mathrm { H e u r i s t i c } _ { G P } ( I ) = \nabla m ( I ) + \nabla C o v ( I , { \bf X } ) { \bf K } ^ { - 1 } \big ( { \bf y } - m ( { \bf X } ) \big ) ,
$$

where

$$
\nabla C o v ( I , \mathbf { X } ) = \left[ \nabla _ { I } C o v ( I , x _ { 1 } ) , . . . , \nabla _ { I } C o v ( I , x _ { N } ) \right] .
$$

The gradient of the GP is closed-form and we leverage that in estimating the gradient of the heuristic in region $\Delta ^ { n }$

## C How MetaEase Restricts the Search within One Code Path

For each seed 𝐼 returned by KLEE [19], we run Heuristic(𝐼) and record its code-path signature $h { = } \mathrm { p a t h } ( I )$ . This signature defines the equivalence class $C l a s s _ { h }$

At iteration 𝑡 of updates, given the current point $I _ { t }$ (path ${ \mathbf { \Omega } } ( I _ { t } ) { = } h )$ , we draw a batch ofsamples in a small box around $I _ { t }$ (side length 2Δ). We evaluate the heuristic on these candidates and retain those with signature $h ,$ forming a training set $\mathbf { X } _ { t }$ From $\mathbf { X } _ { t } ,$ we select 𝑁 points to fit a Gaussian Process surrogate, Heuristi $\ _ { G P } ( x )$ . We then compute the objective gradient

$$
\begin{array} { r } { \boldsymbol { g } _ { t } = \nabla \mathrm { B e n c h m a r k } ( \boldsymbol { I } _ { t } ) - \nabla \mathrm { H e u r i s t i c } _ { G P } ( \boldsymbol { I } _ { t } ) , } \end{array}
$$

according to §2.4, and propose the next step

$$
I _ { t + 1 } = I _ { t } + \eta g _ { t } .
$$

If path $( I _ { t + 1 } ) { = } h .$ , we accept the step. Otherwise, we project the move back into the same class: specifically, we choose the point $z \in \mathbf { X } _ { t }$ whose direction from $I _ { t }$ has the smallest acute angle with $g _ { t } , \mathrm { i . e . }$

$$
z = \arg \operatorname* { m a x } _ { u \in { \bf X } _ { t } } \frac { g _ { t } ^ { \top } ( u - I _ { t } ) } { \| u - I _ { t } \| } \quad \mathrm { s . t . } \quad \frac { g _ { t } ^ { \top } ( u - I _ { t } ) } { \| u - I _ { t } \| } > 0 .
$$

We then set $I _ { t + 1 } = z$ . This ensures progress while staying inside $C l a s s _ { h }$

The process repeats until convergence, budget exhaustion, or until all candidate angles are obtuse $( g _ { t } ^ { \top } ( u - I _ { t } ) < 0 )$ , at which point the ascent terminates.

<table><tr><td>Tool</td><td>Heuristic format as input</td><td>Guarantee worst-case type</td><td>Heuristic Type</td></tr><tr><td>MetaEase</td><td>C implementation (Code)</td><td>Empirical best found (symbolic-guided)</td><td>Domain agnostic. Any heuristic (non-convex, DNN-based, randomized, etc)</td></tr><tr><td>MetaOpt [57]</td><td>Optimization form</td><td>Formal lower bound</td><td>Domain agnostic. Only convex or feasibility heuristic</td></tr><tr><td>Virelay [33]</td><td>Model + assumptions (SMT)</td><td>Formal (model-level)</td><td>General Domain (focuses on scheduling). Any heuristic expressible in SMT</td></tr><tr><td>XPlain [43]</td><td>Network-flow Abstraction</td><td>Formal lower bound</td><td>Domain agnostic. Only convex or feasibility heuristic</td></tr><tr><td>FPerf [9]</td><td>Queueing model + Query</td><td>Witness (existence)</td><td>Queue management. Discrete-event, rule-based, non-convex (e.g., FIFO)</td></tr><tr><td>Black-box Search</td><td>Executable</td><td>Empirical best found (blind search)</td><td>Domain agnostic. Any heuristic</td></tr></table>

Table 7: MetaEase compared to prior performance analyzers and black-box baselines. Unlike prior tools, MetaEase operates directly on heuristic code and leverages symbolic-guided search to uncover large performance gaps of heuristic compared to a benchmark.

Two-Stage Heuristic in MetaOpt — Selection & Stage 1   
Input: $D , \mathcal { E } , \{ \mathcal { P } _ { k } \} , \{ \mathrm { C a p } _ { e } \} , \{ d _ { k } \}$   
Vars: $\begin{array} { r } { f _ { k , p } \ge 0 , g _ { k , p } \ge 0 ; ~ z _ { k } = \sum _ { p \in \mathcal { P } _ { k } } f _ { k , p } , t _ { k } = \sum _ { p \in \mathcal { P } _ { k } } g _ { k , p } } \end{array}$   
Selection (Top-20%)   
$\tau  \lfloor 0 . 2 \vert D \vert \rfloor$   
$r _ { k } \gets \mathrm { R a n k } \left( d _ { k } , [ d _ { i } ] _ { i \in D } \right)$   
$c _ { k } \gets \mathrm { I s L e q } ( r _ { k } , \tau ) \quad ( c _ { k } \in \{ 0 , 1 \} )$   
$\sum _ { k } c _ { k } = \tau$   
<sup>5:</sup> <sub>6:</sub> $d _ { k } ^ { \mathrm { c r i t } } \gets \mathtt { M u l t i p l i c a t i o n } ( c _ { k } , d _ { k } )$   
$d _ { k } ^ { \mathrm { n o n } } \gets \mathtt { M u l t i p l i c a t i o n } ( 1 - c _ { k } , d _ { k } )$   
Stage 1 (Critical on full capacity)   
Constraints: ∀𝑒∶ $\begin{array} { r } { \sum _ { k } \sum _ { p \in \mathcal { P } _ { k } } f _ { k , p } \le \mathrm { C a p } _ { e } } \end{array}$   
7: $z _ { k } \le d _ { k } ^ { \mathrm { c r i t } }$   
8: IfThen $\left( 1 - c _ { k } , [ ( z _ { k } , 0 ) ] \right)$   
Path aggregation   
9: $z _ { k } = \sum _ { p \in \mathcal { P } _ { k } } f _ { k , p }$

Two-Stage Heuristic in MetaOpt — Residual & Stage 2   
Residual capacity (from Stage 1 flows)   
10: $\mathrm { r a w R e s } _ { e } \gets \mathrm { C a p } _ { e } - \sum _ { k } \sum _ { p \in \mathcal { P } _ { k } } f _ { k , p }$   
𝑒∈𝑝   
11: ResCap<sub>𝑒</sub> ←MAX([rawRes<sub>𝑒</sub>],0)   
Stage 2 (Non-critical on residual capacity)   
Constraints: $\begin{array} { r } { \forall e : \sum _ { k } \sum _ { p \in \mathcal { P } _ { k } } g _ { k , p } \le \mathring \mathrm { R e s C a p } _ { e } } \end{array}$   
𝑒∈𝑝   
12: $t _ { k } \le d _ { k } ^ { \mathrm { n o n } }$   
13: $\mathtt { I f T h e n } { \left( c _ { k } , [ ( t _ { k } , 0 ) ] \right) }$   
Path aggregation   
14: $t _ { k } = \sum _ { p \in \mathcal { P } _ { k } } g _ { k , p }$   
Objective:   
15: IfThenElse $\therefore \big ( 1 , [ \sum _ { k } z _ { k } + \sum _ { k } t _ { k }$ <sub>,</sub> <sub>MaxFlow()],</sub> <sub>[,]</sub>)   
(equivalently, maximize $\begin{array} { r } { \sum _ { k } z _ { k } + \sum _ { k } t _ { k } ) } \end{array}$   
Optional Big-M gating: $z _ { k } \le M c _ { k } , t _ { k } \le M ( 1 - c _ { k } ) ;$ ; using Multiplication   
avoids tuning 𝑀.

Figure 19: Encoding of Trafic Engineering heuristic in MetaOpt. This heuristic selects the top-20% of demands as critical (1) route critical set optimally, (2) then route remaining non-critical demands on residual capacities. This required a lot of attention and LLMs can’t do it without human supervision to check for correctness.
<table><tr><td>Symbol</td><td>Meaning</td></tr><tr><td>Δ</td><td>Block size for GP sampling around a point §3.2</td></tr><tr><td>N</td><td>Number of samples for fitting the GP§3.2</td></tr><tr><td>η</td><td>Learning rate for gradient ascent §3.4</td></tr><tr><td>K</td><td>Number of variables in projected gradient technique§4.1</td></tr></table>

Table 8: Parameters in MetaEase’s gradient ascent

## D How MetaEase Handles Randomness

In many cases, developers may be dealing with randomized heuristics, or they may want to measure the performance gap over diferent scenarios. For example, in studying Arrow’s heuristic in §7.2, we look at the performance gap across diferent standards of fiber cut. In these cases, MetaEase maximizes the expected performance gap. Let 𝐼 ∈  denote the input, 𝜉 the exogenous “scenario” randomness (diferent scenarios of fiber cut), and 𝜏 the heuristic’s internal randomness (e.g., number of tickets in Arrow (§7.2), random partitions in POP (§6.1).

<table><tr><td>Topology</td><td>#Nodes</td><td>#Edges</td></tr><tr><td>Cogentco</td><td>197</td><td>486</td></tr><tr><td>Uninett2010</td><td>74</td><td>202</td></tr><tr><td>Abilene</td><td>10</td><td>26</td></tr><tr><td>B4</td><td>12</td><td>38</td></tr><tr><td>Swan</td><td>8</td><td>24</td></tr></table>

Table 9: Detail of topologies used for evaluation. We used similar topologies to MetaOpt [57].

Objective. We denote the expected performance gap as

$$
\operatorname* { m a x } _ { I \in { T } } \mathbb { E } _ { \tau , \xi } \left[ \mathrm { B e n c h m a r k } ( I ; \xi ) - \mathrm { H e u r i s t i c } ( I ; \tau , \xi ) \right]\tag{4}
$$

By linearity of expectation,

$$
\operatorname* { m a x } _ { I \in { T } } \mathbb { E } _ { \xi } \left[ \mathrm { B e n c h m a r k } ( I ; \xi ) \right] - \mathbb { E } _ { \tau , \xi } \left[ \mathrm { H e u r i s t i c } ( I ; \tau , \xi ) \right] .\tag{5}
$$

Gradients. Under mild regularity (diferentiation under the expectation),

$$
\nabla _ { I } \mathbb { E } _ { \xi } \left[ \mathrm { B e n c h m a r k } ( I ; \xi ) \right] = \mathbb { E } _ { \xi } \left[ \nabla _ { I } \mathrm { B e n c h m a r k } ( I ; \xi ) \right] ,\tag{6}
$$

$$
\nabla _ { I } \mathbb { E } _ { \tau , \xi } \big [ \mathrm { H e u r i s t i c } ( I ; \tau , \xi ) \big ] = \mathbb { E } _ { \tau , \xi } \big [ \nabla _ { I } \mathrm { H e u r i s t i c } ( I ; \tau , \xi ) \big ] .\tag{7}
$$

We keep the same decomposition used in the deterministic case:

$$
\underbrace { \nabla \mathrm { G a p } ( I ) { = } \nabla \mathrm { B e n c h m a r k } ( I ) } _ { \mathrm { v i a d u a l / L a g r a n g i a n } } { } _ { \mathrm { v i a l o c a l G P s u r r o g a t e } } ^ { \mathrm { \tiny ~ V H e u r i s t i c } ( I ) } ,
$$

now interpreted in expectation per (6)–(7).

Averaging over Samples. We approximate these expec tations by averaging over random samples, reusing the same random draws across both benchmark and heuristic to reduce variance [50]. At each ascent step, we approximate the expectations by averages over $n _ { \xi }$ scenarios and $n _ { \tau }$ heuristic draws (often $n _ { \tau } = 1$ if the heuristic’s randomness is embedded in the scenario). Draw paired samples

$$
\left\{ \xi _ { i } \right\} _ { i = 1 } ^ { n _ { \xi } } , \quad \left\{ ( \tau _ { i , j } , \xi _ { i } ) \right\} _ { j = 1 } ^ { n _ { \tau } } \mathrm { f o r } \mathrm { e a c h } i ,
$$

reusing the same $\xi _ { i }$ across the benchmark and heuristic to reduce variance [50].

Benchmark term. When the benchmark admits the Lagrangian in Eq. 3, for each scenario $\xi _ { i }$ we form

$$
\phi _ { i } ( \lambda _ { i } , \nu _ { i } ; I , \xi _ { i } ) \triangleq \operatorname* { s u p } _ { x ^ { o } } \mathcal { L } \big ( x ^ { o } , \lambda _ { i } , \nu _ { i } ; I , \xi _ { i } \big ) ,
$$

and compute its 𝐼-gradient (no solver call). The MC gradient estimator is

$$
\widehat { \nabla } \mathrm { B e n c h m a r k } ( I ) = \frac { 1 } { n _ { \xi } } \sum _ { i = 1 } ^ { n _ { \xi } } \nabla _ { I } \phi _ { i } ( \lambda _ { i } , \nu _ { i } ; I , \xi _ { i } ) .\tag{8}
$$

Heuristic term. For stochastic heuristics, we directly roll out the C implementation 𝐼 ↦ Heuristic $( I ; \tau , \xi )$ across $n _ { \tau }$ random seeds 𝜏 and $n _ { \xi }$ random scenarios $\xi .$ We report the average performance over these runs:

$$
\overline { { \mathrm { H e u r i s t i c } } } ( I ) = \frac { 1 } { n _ { \xi } n _ { \tau } } \sum _ { i = 1 } ^ { n _ { \xi } } \sum _ { j = 1 } ^ { n _ { \tau } } \mathrm { H e u r i s t i c } ( I ; \tau _ { i , j } , \xi _ { i } ) .
$$

We then fit a local Gaussian Process surrogate to Heuristic(𝐼) in the current neighborhood, and take its analytic gradient:

$$
\widehat { \nabla } \mathrm { H e u r i s t i c } ( I ) = \nabla _ { I } \mathrm { H e u r i s t i c } ^ { \mathrm { G P } } ( I ) .\tag{9}
$$

Notes. We use this rolled out C implementation to find KLEE points as well. This way, the randomness also takes effect on the seed generation. If only the heuristic is randomized, we set $n _ { \xi } { = } 1$ forthe benchmark and average over𝜏 (POP in §6.1); if both the scenarios and heuristic are randomized(Arrow in §7.2), we couple the same $\xi _ { i }$ across both terms.

## E Example ofHint in MetaEase

Hints in MetaEase are optional, domain-specific assumptions that guide symbolic execution toward more informative regions of the input space. They do not afect correctness; rather, they improve scalability by pruning inputs that are trivial or unlikely to produce meaningful performance gaps.

In trafic engineering with the Demand Pinning heuristic, we provide two types of hints:

(1) Range constraints. We restrict each demand to lie within a reasonable interval. This reduces the search space explored by KLEE, allowing it to focus on practically relevant demand magnitudes.

(2) Hardness predicates. If the total demand traversing every edge is strictly below that edge’s capacity, the instance is trivial: both the heuristic and the benchmark can satisfy all demands, resulting in no performance gap. Therefore, we guide KLEE to generate only inputs that place at least one edge under pressure, i.e., where aggregate demand exceeds capacity on some edge. This increases the likelihood of exposing worst-case behavior.

Code 2: Example of domain-specific hint for Trafic Engineering

```c
for (int k = 0; k < K; ++k) {
// Restrict
each demand to a bounded interval.
klee_assume(0 <= demand[k] && demand[k] <= D_MAX);
}
bool any_edge_overloaded = false;
for (int e = 0; e < num_edges; ++e) {
// Compute the total
load induced on edge e by all demands.
int edge_load
= sum_demands_on_edge(demand, edges[e]);
// Track whether
this input stresses at least one edge.
// We want: exists
e such that edge_load(e) > capacity(e).
any_edge_overloaded = any_edge_overloaded
|| (edge_load > edges[e].Capacity);
}
// Hardness predicate:
// If no edge is overloaded
, the instance is typically "easy",
// and is unlikely to expose a gap
between the heuristic and the benchmark.
klee_assume(any_edge_overloaded);
```

## F Other MetaEase Runtime Optimizations

Developers may want to do quick initial tests to make sure the heuristic they designed performs well in the majority of the input space. MetaEase provides options that allow users to control whether it should analyze the heuristic comprehensively. These options:

![](images/8c2969e964b46e271f53179a3d5d1011631529ee787d0dd76f9b271e879c711d.jpg)  
Figure 20: MetaEase delivers top-2 gaps compared to blackbox searches when we analyze the example heuristic in §2.

Prune equivalence classes. MetaEase can first evaluate the representative points KLEE returns for each equivalence class and remove those with no performance gap (it assumes those regions are probably areas where the heuristic performs well). Prioritize equivalence classes. MetaEase normally runs gradient ascent in each equivalence class in parallel; but it also has an option where it orders the equivalence classes before it runs gradient ascent based on the performance gap of the representative point for that class — if we assume the representative point is a good estimate of how hard that region is for the heuristic, then this would allow MetaEase to prioritize search over regions that are likely to produce bad outcomes. Early stop (timeouts). MetaEase also has a timeout feature that limits how long it searches each equivalence class.

## G Evaluation Details

Fig. 20 shows the details of comparison of MetaEase with black-box approaches for the example heuristic in §2. MetaEase delivers top-2 gaps.

We also report the raw end-to-end runtime for MetaEase in Tab. 11 across all the problems and all the heuristics in the paper.

## G.1 Extended MetaOpt Comparisons

For Demand Pinning [48], MetaOpt has longer runtimes than MetaEase. We run MetaOpt until convergence for Demand Pinning. MetaEase discovers performance gaps within 90% to 100% of what MetaOpt discovers but does so in significantly less time (up to 8 hours faster) across most topologies (Tab. 10). The only exception is on the Uninett2010 topology where MetaEase’s gap is 65% of MetaOpt’s.

## H Seed Generation using LLM

To complement symbolic execution seeds, we also explored using large language models (LLMs) to automatically generate diverse seed inputs. The idea is to frame seed generation as a prompt-driven task: given the heuristic code and network topology, the LLM is asked to propose synthetic demand samples that exercise qualitatively diferent behaviors of the heuristic. Fig. 21 shows the prompt template we use for the Demand Pinning heuristic. Based on the results, naïvely prompting the LLM did not work. The LLM often produced trivial or redundant trafic demands. More work is needed to make this approach work.

<table><tr><td>Topology</td><td>∆ Time (h) (MetaOpt – MetaEase)</td><td>Gap Ratio (%) (MetaEase / MetaOpt)</td></tr><tr><td>Abilene</td><td>0.60</td><td>91.23%</td></tr><tr><td>B4</td><td>0.61</td><td>100.0%</td></tr><tr><td>Swan</td><td>0.46</td><td>100.0%</td></tr><tr><td>Uninett2010</td><td>2.23</td><td>63.4%</td></tr><tr><td>Cogentco</td><td>8.00</td><td>90.8%</td></tr></table>

Table 10: For Demand Pinning, MetaEase finds performance gaps comparable to MetaOpt, but in less time in most cases.

![](images/c2af69268e1e28d681473709975c80485449c6e138efa98447ab80e6dc40f44f.jpg)  
Figure 21: Prompt given to the LLM to generate seed demands for Demand Pinning.

<table><tr><td>Problem</td><td>Instance</td><td>Time (s)</td></tr><tr><td rowspan="5">TE: Demand Pinning §6.1</td><td>Abilene</td><td>230</td></tr><tr><td>B4</td><td>5002</td></tr><tr><td>Swan</td><td>599</td></tr><tr><td>Uninett2010</td><td>7714</td></tr><tr><td>Cogentco</td><td>1558</td></tr><tr><td rowspan="5">TE: POP §6.1</td><td>Abilene</td><td>4883</td></tr><tr><td>B4</td><td>24528</td></tr><tr><td>Swan</td><td>898</td></tr><tr><td>Uninett2010</td><td>202320</td></tr><tr><td>Cogentco</td><td>51480</td></tr><tr><td rowspan="5">TE: Heuristic in §2</td><td>Abilene</td><td>100</td></tr><tr><td>B4</td><td>250</td></tr><tr><td>Swan</td><td>500</td></tr><tr><td>Uninett2010</td><td>1640</td></tr><tr><td>Cogentco</td><td>5971</td></tr><tr><td>DOTE §6.1</td><td>Abilene</td><td>2478</td></tr><tr><td rowspan="6">VBP:FFD §6.2 (# items, # Dim)</td><td>10-1</td><td>2839</td></tr><tr><td>10-2</td><td>215066</td></tr><tr><td>15-1</td><td>5857</td></tr><tr><td>15-2</td><td>8449</td></tr><tr><td>20-1</td><td>71277</td></tr><tr><td>20-2</td><td>280748</td></tr><tr><td rowspan="4">Knapsack §7.2 (# items)</td><td>20</td><td>8673</td></tr><tr><td>30</td><td>10676</td></tr><tr><td>40</td><td>12931</td></tr><tr><td>50</td><td>15518</td></tr><tr><td rowspan="2">Arrow §7.2</td><td>B4</td><td>143098</td></tr><tr><td>IBM</td><td>6907</td></tr><tr><td rowspan="5">Maximum Weight Matching §7.2</td><td>Abilene</td><td>108</td></tr><tr><td>B4</td><td>1628</td></tr><tr><td>Swan</td><td>200</td></tr><tr><td>Uninett2010</td><td>1751</td></tr><tr><td>Cogentco</td><td>2548</td></tr></table>

Table 11: MetaEase end-to-end execution times for diferent problems and heuristics.