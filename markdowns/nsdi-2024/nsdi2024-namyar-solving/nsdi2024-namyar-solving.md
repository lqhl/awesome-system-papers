# Solving Max-Min Fair Resource Allocations Quickly on Large Graphs

Pooria Namyar, Microsoft and University of Southern California; Behnaz Arzani and Srikanth Kandula, Microsoft; Santiago Segarra, Microsoft and Rice University; Daniel Crankshaw and Umesh Krishnaswamy, Microsoft; Ramesh Govindan, University of Southern California; Himanshu Raj, Microsoft

https://www.usenix.org/conference/nsdi24/presentation/namyar-solving

This paper is included in the Proceedings of the 21st USENIX Symposium on Networked Systems Design and Implementation.

April 16–18, 2024 • Santa Clara, CA, USA

978-1-939133-39-7

Open access to the Proceedings of the 21st USENIX Symposium on Networked Systems Design and Implementation is sponsored by

King Abdullah University of Science and Technology

# Solving Max-Min Fair Resource Allocations Quickly on Large Graphs

Pooria Namyar<sup>†‡</sup>, Behnaz Arzani<sup>†</sup>, Srikanth Kandula<sup>†</sup>, Santiago Segarra<sup>†⋆</sup>, Daniel Crankshaw<sup>†∗</sup>, Umesh Krishnaswamy<sup>†</sup>, Ramesh Govindan<sup>‡</sup>, Himanshu Raj<sup>†</sup> <sup>†</sup>Microsoft, <sup>‡</sup>University of Southern California, <sup>⋆</sup>Rice University

Abstract– We consider the max-min fair resource allocation problem. The best-known solutions use either a sequence of optimizations or waterfilling, which only applies to a narrow set of cases. These solutions have become a practical bottleneck in WAN traffic engineering and cluster scheduling, especially at larger problem sizes. We improve both approaches: (1) we show how to convert the optimization sequence into a single fast optimization, and (2) we generalize waterfilling to the multi-path case. We empirically show our new algorithms Pareto-dominate prior techniques: they produce faster, fairer, and more efficient allocations. Some of our allocators also have theoretical guarantees: they trade off a bounded amount of unfairness for faster allocation. We have deployed our allocators in Azure’s WAN traffic engineering pipeline, where we preserve solution quality and achieve a roughly 3× speedup.

## 1 Introduction

Multi-resource fair allocators have become essential for cloud operators as multi-tenancy, availability, and efficiency grow in importance. These allocators divide the resources fairly among different requests (applications, users, or network flows). Operators use them to meet customer expectations, especially during congestion and for network neutrality.

Recent works present fair allocators in settings such as WAN traffic engineering [17, 30, 34, 38] and GPU scheduling [14, 42, 56]. We show these allocators achieve fairness at the cost of speed (crucial for maintaining high utilization as loads change [4]) and efficiency<sup>1</sup> (essential for profit).

We aim to achieve a better balance between fairness, effi ciency, and speed, and our novel algorithms offer operators greater flexibility to control the trade-off between them. We focus on max-min fairness — where we cannot allocate more to one request without reducing the allocation of another with an equal or smaller value — because it is simple, commonly used in practice [30, 34, 39, 56], and can promote efficiency.<sup>2</sup>

The definition of max-min fairness naturally leads to iterative solutions that prioritize smaller requests over larger ones and assign rates in order from smallest to largest. In multiresource settings, these solutions solve either mixed-integer or linear optimizations [52, 59] at each step. Their scalability depends on the size of each individual optimization and the number of iterations – typically a function of the number of

![](images/c9d42146fa0c9e7b728acd81fbadf3c4562ad8fef16bece81bdcdfcdc457a42c.jpg)  
FIGURE 1: Comparing the new allocators with state-of-theart. Soroush offers parameterizable max-min fair allocators. The axes are fairness and speed; the marker size corresponds to efficiency (larger is more efficient). Our new allocators empirically Pareto-dominate other schemes, and some of them have theoretical guarantees on fairness (§4).

resources and requests.

Operators need to invoke resource allocators when workloads change or failures occur. However, today’s exact [17,56] or approximate solutions (e.g., that trade-off fairness for speed [30]) are too slow in reacting to these events at the production scale. They take tens of minutes to hours (§4) on WANs with 100s of routers that serve millions of flows or clusters with 1000s of jobs.

We ask: are iterative optimizations necessary for max-min fair resource allocation? Max-min fair algorithms must maximize smaller allocations before assigning more capacity to larger ones. Current solutions iterate because they do not know the sorted order of these rate allocations apriori. One of our ideas is to (1) use sorting networks [7] to discover the sorted order of max-min fair allocations dynamically within the optimization and (2) use a linear weighted objective that explicitly incentivizes the optimization to allocate more rates to requests with smaller indices in the sorted order. The result is a single-shot optimization for max-min fair allocation.

The above single-shot optimization is not always practical as modeling sorting networks within an optimization can significantly increase its size, and the linear weighted objective can cause double-precision issues when there are many requests. To develop a practical solution, we combine this idea with an approximate max-min fair allocator from SWAN [30]. This combination results in a new allocator, GeometricBinner (or GB), which is fundamentally faster than SWAN, does not need sorting networks, has no double precision issues, and provides the same fairness guarantees as SWAN.

Waterfilling-based algorithms [8] can be faster than blackbox optimizations, but they are specialized for cases where each request seeks rates on a single path. In a broad class of problems [14,17,30,34,38,42,56], requests ask for allocation from multiple paths. In these cases, the global fair share is not locally fair along each path, and waterfilling does not apply. Our solution, AdaptiveWaterfiller (or AW), extends waterfilling to multi-path settings. AW is faster than GB but does not have a worst-case fairness guarantee. We prove AW can converge to a small set of allocations that contain the optimal.

![](images/81f0355b8397a5f50a399cbb3a2c5f576fd1d24a81bdeb091ef58f3562907c74.jpg)

<table><tr><td>Allocator</td><td>Properties</td><td>Parameters</td></tr><tr><td>Geometric</td><td>(T) α-approx fairness guarantee</td><td>α</td></tr><tr><td>Binner</td><td>(E) Faster than other α-approx methods</td><td>€</td></tr><tr><td>Adaptive</td><td>(T) Solution in a small set containing optimal</td><td>#iterations</td></tr><tr><td>Waterfiller</td><td>(E) Fastest</td><td></td></tr><tr><td>Equi-depth</td><td>(T) Better than Adaptive Waterfiller</td><td>#iterations</td></tr><tr><td>Binner</td><td>(E) Fairest and fast</td><td>#bins, €</td></tr></table>

TABLE 1: The Soroush allocators, their properties (Theoretical and Empirical), and their parameters. These allocators provide different trade-offs among fairness, efficiency, and speed.

Our third algorithm, which is empirically the fairest, combines the above approaches. We apply GB with one change: use the allocations from AW to spread requests more uniformly among bins (instead of the fixed geometrically increasing bin sizes in GB). This allocator, EquidepthBinner (or EB), is slower than both AW and GB (executes each once) but intuitively improves fairness for the same reason that equi-depth binning reduces histogram approximation error [32].

Soroush<sup>3</sup> is the collection of these algorithms, each providing a different trade-off among fairness, efficiency, and speed. Operators can use our simple decision process to choose the allocator (and its hyper-parameters) that achieves their desired trade-off. Table 1 lists our allocators, their theoretical and empirical properties, and their parameters.

To show Soroush is general, we introduce a graph model for multi-resource, max-min fair resource allocation problems where edges model resources and paths capture groups of resources the allocator must assign together. Requests (demands) can then ask for resources on any choice of multiple paths. This compact and general model subsumes problems from at least two domains: traffic engineering (TE) and cluster scheduling (CS). Soroush can solve any future max-min fair allocation problem if the user can specify it in this model.

Our extensive evaluation in both TE and CS (which we summarize in Fig. 1) show the new allocators Pareto-dominate the state-of-the-art in fairness, speed, and efficiency.

We deployed GeometricBinner in the production TE pipeline at Azure where it provides a 2.4× average speedup (up to 5.4× in some cases) without any impact on fairness and efficiency compared to the previous allocator.

## 2 Motivation and Overall Approach

Faster workload dynamics [4] and higher availability requirements [45] have made fast resource allocation a necessity.

FIGURE 2: Slow max-min fair resource allocators cause under-utilization and unfairness. We compare two instances of the SWAN solver – one computes the allocations instantly while the other needs two windows – on a 5-hour trace from Azure’s WAN. The results indicate a large gap between the two solutions in fairness and efficiency.

Operators of multi-tenant clouds further require solutions that ensure fairness and maintain high efficiency [30, 34]. Prior work ( [4, 45, 55, 66] in TE or [56] in CS) fails to meet one or more of these requirements.

Efficient and fair solvers [17, 30, 56] cannot adapt quickly to conditions that frequently change. Some production environments [4] use the most recent previous allocation when the solver cannot allocate resources within a fixed time window. This is sub-optimal: nodes that increase their demands in the new window do not get enough resources, and others who request less may receive more than they need.

We quantify the impact of this strategy in the TE setting using a 5-hour trace from Azure’s production WAN (Fig. 2), which uses a 5-minute window. We observe a solver that needs two windows (10 minutes) to allocate resources reduces fairness by 20% – 60% and efficiency by 10% – 30% relative to a solver that completes within one window.

How often do solvers miss their deadline? We use traces from [4] to show the distribution of the number of windows an exact solver (Danna et al. [17]) and Microsoft’s approximate solver (SWAN [30]) need to compute max-min fair allocations. For nearly half of the traffic trace, these solvers exceed the 5-minute window and often need 2 to 3 windows to finish (Fig. 3, left). This is because these approaches invoke expensive optimizations multiple times (Fig. 3, right).

Soroush invokes at most one optimization and always completes within a single window. Whether a one-shot optimization is faster than an iterative approach that solves multiple optimizations depends on two factors: (a) the number of optimizations in the iterative approach, and (b) the size of the optimization in the one-shot approach compared to those in the iterative solution<sup>4</sup>. Our one-shot optimizations are faster than previous solutions [17, 30, 56] because we only add a small number of variables to convert the problem into one that can be solved in one shot, and we avoid the overhead in solving multiple optimizations. See §F for a detailed analysis.

![](images/b29d3f53fb5d5811aaeb5bf8f29c848725630aa7cc9b5bdec803fb37928e855f.jpg)

![](images/c7b424c9d1e1c68b240af318d1257e4ce3fa604ce3e2001422f3d2803634eba4.jpg)  
FIGURE 3: State-of-the-art methods can not keep up with frequently changing demands. We capture the number of windows (left) and the number of iterations (right) each approach needs. To keep up with demands, they must finish within a single 5-minute window. However, SWAN [30] and Danna et al. [17] often need more than one window and miss their deadline. The results are on a topology with ∼200 nodes and ∼500 edges. Left captures 160 different scenarios. Right is a highly loaded scenario [4] – the results hold across all the algorithms in Soroush.

While examples here are from TE, CS resource allocators are similar [56]. We omit the details for brevity.

## 2.1 Our model

We model the max-min fair resource allocation problem as a capacitated graph<sup>5</sup>. Each edge represents a different resource, and edge capacities show the amount of available resources. Paths in the graph encode a collection of resources we must allocate together (e.g., GPU and memory), and demands can request resources on a subset of these paths. Our model also supports other affine constraints over graph variables (e.g., text in maroon below). Soroush solves any max-min fair resource allocation problem we can specify in this model.

Our model takes as input:

• A set of resources $\mathcal { E } ,$ , each with capacities $c _ { e } , e \in \mathcal { E }$

• A set of paths P where each path is a group of dependent resources that we must allocate together.

• A set of demands D where each demand $k \in \mathcal { D } ;$

– Requests some rate $d _ { k }$

– Has weight $w _ { k }$ (for weighted max-min fairness).

– Can be routed over a set of multiple paths $P _ { k } \in \mathcal { P } ,$

– Consumes $r _ { k } ^ { e }$ of the capacity on edge e for each unit rate we assign.

– Has utility $q _ { k } ^ { p }$ on path $p$ for each unit rate.

A max-min fair allocator assigns rates to demands such that the weighted ratios $\{ \frac { f _ { k } } { w _ { k } } \}$ are max-min fair: to increase the allocation of any demand, we have to reduce the allocation of another demand with a smaller ratio.

<table><tr><td>Term</td><td>Interpretation</td></tr><tr><td> $\overline { { \mathcal { E } , \mathcal { D } , \mathcal { P } } }$ </td><td>sets of resources, demands and paths</td></tr><tr><td> $c _ { e }$ </td><td>capacity of resource  $\overline { { \boldsymbol { e } \in \mathcal { E } } }$ </td></tr><tr><td> $\overline { { \mathbf { f } , f _ { k } ^ { p } } }$ </td><td>rate allocation vector and rate for demand k on path p</td></tr><tr><td> $d _ { k } , w _ { k }$ </td><td>requested rate and weight for demand  $\overline { { k \in \mathcal { D } } }$ </td></tr><tr><td> $\overline { { r _ { k } ^ { e } , q _ { k } ^ { p } } }$ </td><td>scaling resource consumption and rate utility for demand k</td></tr></table>

TABLE 2: Notation for our max-min fair resource allocation model. (more details in Table A.1)

![](images/b86cffff78d6490624e395837a4ed9c132f78d3c2b4df831d37f1f462c31e3f5.jpg)  
FIGURE 4: Choosing allocators (and their parameters).

We can use this model to specify max-min fair allocation problems in traffic engineering (TE) [30, 34] and cluster scheduling (CS) [22, 25, 56].

TE. The actual links in the network are the resources, and demands are services that require a specific rate between nodes in the network. The TE scheme picks the paths for each demand. Weights describe how the operator wants to divide the rates (e.g., split rate between search and ads services).

CS. Each path corresponds to a server and contains multiple edges. Each edge models a different type of resource on each server (e.g., CPU, memory, or GPU). Demands are jobs that require a number of workers. We model heterogeneity (workers may progress at different rates on different servers) with the utility term $q _ { k } ^ { p }$ and scale how much of each resource the worker uses with $r _ { k } ^ { e } . ^ { 6 }$ We also support extensions, such as jobs with varying resource requirements [22, 25].

We are unaware of any model as general as ours for maxmin fair allocation. However, solving this general model is hard: when we must allocate resources along multiple paths (groups of resources), local fairness does not imply global fairness, so single-path solutions [36] are ineffective. In Soroush, we focus on this model and leave the extension to problems that we cannot model as graphs [21] for future work.

## 2.2 Soroush Overview

Soroush offers a suite of allocators that produce approximate solutions for graph-based max-min fair allocation problems. An allocator is either an algorithm or optimization (or a combination of both) that assigns max-min fair rates that meet the demand and capacity constraints.

Table 1 lists our allocators, their key properties, and salient parameters that let the user trade-off between fairness, speed, and efficiency (see §3 for more details). We have many choices here and naïvely running multiple allocators in parallel can waste computational resources. We suggest a simple decision process along with a hyperparameter search to help practitioners choose a suitable allocator (Fig. 4 and 5). A sensitivity analysis in §4 indicates that this decision process is robust. We do not claim any credit for it but use it as evidence that we have effective mechanisms to make the choice.

![](images/7d40ce60cc910e225eaa055ba2477eaa123d0592724a3ee54f97192cbbe97437.jpg)  
FIGURE 5: An example of how to pick the right allocator.

The GeometricBinner (§3.1) is the only allocator in Soroush with worst-case fairness guarantees: for a given $\alpha > 1$ , it provably assigns rates to each demand within $[ \alpha ^ { - 1 } , \alpha ]$ times its optimal max-min fair rate. EquidepthBinner (§3.3) is the best choice for users who prefer fairness and efficiency but do not need formal worst-case guarantees. AdaptiveWaterfiller (§3.2) is suitable for users who prefer speed over efficiency.

## 3 Max-Min Fair Resource Allocators

We present two novel kinds of multi-resource max-min fair resource allocation algorithms.

## 3.1 One-shot Optimizations

Overview. We can think of max-min fair resource allocation as an optimization with a prioritized list of objectives: first, we maximize the smallest allocation, then the second smallest, and so on. This intuition naturally leads to a sequence of linear optimization problems (LPs) [17, 30].

Prior exact methods are slow since they solve nearly as many LPs as the number of unique resources [17] (number of edges in a network or machines in a cluster).

We will show how to linearize a prioritized list of objectives such that we can solve one optimization instead of a (long) sequence. The optimization we arrive at is analytically interesting but can encounter double-precision errors, requires a sorting network to sort allocations, and is consequently slower in practice — we instead linearize an approximate version.

SWAN [30] uses an approximate solution that needs to solve fewer LPs. It gradually and geometrically increases the maximum possible rate for each demand and guarantees the final allocations are within α× their optimal fair rates. Users pick an α based on their requirements for fairness and speed (e.g., α = 2 in SWAN). A larger α requires fewer LPs but results in less fair allocations.<sup>7</sup> Microsoft has been using SWAN in production for many years [39].

<table><tr><td>Term</td><td>Meaning</td></tr><tr><td> $\mathbf { t } , t _ { i }$ </td><td>sorted rate vector and the  $i ^ { \mathrm { t h } }$  smallest rate</td></tr><tr><td> $N _ { \beta } , \mathcal { D } _ { b }$ </td><td>number of bins and set of demands in bin b</td></tr><tr><td> $\ell _ { b } , s _ { b }$ </td><td>boundary and slackness of bin b</td></tr><tr><td> $\mathbf { f } _ { b } , f _ { k b }$ </td><td>bin allocation vector and rate of demand k in bin b</td></tr></table>

TABLE 3: Additional notation for Soroush.

We develop an approximate one-shot optimization by linearizing SWAN’s approximate geometric method. Our idea is to define “bins” that capture the geometric rate increase at each iteration and introduce new variables to model each flow’s allocation from each bin instead of the cumulative total. This combination of techniques is novel and has the same worst-case fairness guarantees as SWAN. By linearizing at the granularity of bins, we no longer encounter double precision issues, do not need a sorting network, and achieve an empirically faster solution.

We flesh out the details next (Tables 2 and 3 show our notations). We discuss why this one-shot optimization is fundamentally smaller and faster than SWAN’s sequence of optimizations. We present results from our production deployment in §4.2.

Max-min fair allocation as a sequence of LPs. If we have n demands, we can use n LPs to compute max-min fair allocations — the $i ^ { \mathrm { t h } } \ \mathrm { L P }$ in the sequence maximizes the $i ^ { \mathrm { u } }$ smallest rate. Let $t _ { i }$ be the $i ^ { \mathrm { { u } } }$ smallest rate, then:

$$
\begin{array} { r l } & { \mathsf { M a x M i n } _ { i } ( \mathcal { E } , \mathcal { D } , \mathcal { P } ) \overset { \triangle } { = } \operatorname { \arg m a x } t _ { i } } \\ & { \quad \mathrm { s . t . } \qquad ( t _ { 1 } , \ldots , t _ { i - 1 } ) \in \mathsf { M a x M i n } _ { i - 1 } ( \mathcal { E } , \mathcal { D } , \mathcal { P } ) , } \\ & { \qquad f _ { k } \geq t _ { i } , \qquad \forall k \mathrm { ~ w h o s e ~ r a t e ~ i s ~ n o t ~ y e t ~ f r o z e n } } \\ & { \qquad \mathbf { f } \in \mathsf { F e a s i b l e A l l o c } ( \mathcal { E } , \mathcal { D } , \mathcal { P } ) . } \end{array}\tag{1}
$$

Note that the algorithm freezes demands that can not receive more than $t _ { i }$ in each iteration. These demands will not receive any allocations in later iterations.

Our one-shot optimal max-min fair solution. We change Eqn. 1 (changes are in color) to a single optimization by (1) using a sorting network [7, 35, 45] to sort the rates as part of the optimization (Fig. A.1), and (2) using a linear weighted objective where the weight of a demand decreases based on its rank in the sorted order — these weights incentivize the optimization to increase the smaller rates.

Eqn. 1 does not need sorting because each LP maximizes the next smallest rate. The one-shot optimization, however, must explicitly sort the allocations in order to weight them appropriately in the objective. Let $\epsilon < 1$ , then:

$$
\begin{array} { r l } { \displaystyle \mathsf { O n e S h o t O p t } ( \mathcal { E } , \mathcal { D } , \mathcal { P } ) \triangleq \arg \underset { \mathbf { f } } { \operatorname* { m a x } } \sum _ { i = 1 } ^ { n } \epsilon ^ { i - 1 } t _ { i } } & { } \\ { \displaystyle \mathrm { s . t . } \qquad } & { \left( t _ { 1 } , \ldots , t _ { n } \right) = \mathsf { s o r t e d r a t e s } ( \mathbf { f } ) , } \\ { \displaystyle } & { \mathbf { f } \in \mathsf { F e a s i b l e A l l o c } ( \mathcal { E } , \mathcal { D } , \mathcal { P } ) . } \end{array}\tag{2}
$$

We prove OneShotOpt leads to max-min fair rates:

Theorem 1. There exist values of ϵ for which the optimization in Eqn. 2 yields the same max-minfair rate allocations as the sequence of optimizations shown in Eqn. 1.

Proof Sketch. Let $\mathbf { t } ^ { \dagger }$ be the rate vector solution from Eqn. $2 .$ Notice that the optimal max-min fair rate vector, say $\mathbf { t } ^ { * }$ , is a feasible solution to Eqn. 2. Thus, $\textstyle \sum _ { i } \epsilon ^ { i - 1 } t _ { i } ^ { \dagger } \geq \sum _ { i } \dot { \epsilon } ^ { i - 1 } t _ { i } ^ { * }$ (otherwise $\mathbf { t } ^ { \dagger }$ is not the optimal solution to Eqn. 2). We can rearrange and get $\begin{array} { r } { t _ { 1 } ^ { * } - t _ { 1 } ^ { \dagger } \le \epsilon \left( \sum _ { i > 1 } \epsilon ^ { i - 1 } t _ { i } ^ { \dagger } - \sum _ { i > 1 } \epsilon ^ { i - 1 } t _ { i } ^ { * } \right) } \end{array}$

By definition of max-min fairness, we have $t _ { 1 } ^ { * } \geq t _ { 1 } ^ { \dagger }$ since $t _ { 1 } ^ { * }$ is the smallest allocation in the optimal max-min fair solution. If we can find a feasible assignment where the smallest rate $t _ { 1 } ^ { \dagger }$ is higher, then $t ^ { * }$ cannot be max-min fair — we can increase the smallest rate without hurting any other demand with an smaller allocation (because no such demand exists). These statements together imply the smallest rates must match as $\epsilon \to 0$ . The rest follows by induction. □

OneShotOpt is not practical. We need a small ϵ to find an optimal solution (see proof), but we will encounter double precision errors if the smallest weight $( \epsilon ^ { n - 1 } )$ is too small. In this case, the formulation may have to sacrifice optimality and use a large ϵ to solve the one-shot optimization (especially when there are many demands). Even with a large $\epsilon ,$ we find that solving LPs with a full sorting network is slow [35, 45] since sorting networks add $O ( n l o g ^ { 2 } ( n ) )$ ) additional constraints.

Our one-shot GeometricBinner (or GB) linearizes the following approximate max-min fair technique. Compared to Eqn. 1, Eqn. 3 shows a shorter sequence of LPs inspired by SWAN [30] (changes in color) but also differs from $\bar { \mathsf { S W A N } } ^ { \mathrm { ~ 8 ~ } }$ in one crucial way (it introduces new variables to track the increase in the allocation of each demand in each iteration):

$$
\mathsf { A p p r o x M a x M i n } _ { b } ( { \mathcal E } , { \mathcal D } , { \mathcal P } ) \ \triangleq \ \arg \operatorname* { m a x } \sum _ { k \in { \mathcal D } } f _ { k }\tag{3}
$$

$$
\begin{array} { r l r } & { f _ { k } = \displaystyle \sum _ { b \mathrm { i n s } \ j \leq b } f _ { k j } , } & { \forall k \in \mathcal { D } } \\ & { \mathrm { b i n s } \ j \leq b } \\ & { f _ { k 1 } \leq U , } & { \forall k \in \mathcal { D } } \\ & { f _ { k b } \leq U ( \alpha ^ { b - 1 } - \alpha ^ { b - 2 } ) , } & { \forall b > 1 , \forall k \in \mathcal { D } } \\ & { f _ { k b } = 0 \quad \ \mathrm { i f } \ \displaystyle \sum _ { j < b } f _ { k j } < U \alpha ^ { b - 2 } , } & { \forall b > 1 , \forall k \in \mathcal { D } } \\ & { ( \mathbf { f } _ { 1 } , . . . , \mathbf { f } _ { b - 1 } ) \in \mathsf { A p p r o x M a x M i n } _ { b - 1 } , } \\ & { \mathbf { f } \in \mathrm { F e a s i b l e A l i l o c } ( \mathcal { E } , \mathcal { D } , \mathcal { P } ) . } \end{array}
$$

The changes cause the b<sup>th</sup> LP, where index b begins at $^ { 1 , }$ to allocate only up to $U ( \alpha ^ { b - 1 } - \alpha ^ { b - 2 } )$ for $b > 1$ and up to $U$ for $b = 1$ . The algorithm also freezes any demand that does not receive the full rate from the previous iteration. α and $U$ are input parameters that control the fairness guarantee and the minimum rate, respectively. Observe that each LP in the sequence allocates rates unfairly, but the unfairness is bounded as each LP allocates rates only within a small range.

![](images/a5f121c42e769b250ce9872283e07808bf0d8dca229c3a8fbc0dc337e85189de.jpg)  
FIGURE 6: Geometric Binning: Approximate one-shot maxmin fair allocations. We can model the problem in one shot because we add a new variable to track the allocation to each demand from each bin. With this idea, we can then change the objective to incentivize the optimization to make sure its allocation saturates smaller bins before allocating from subsequent bins.

Fig. 6 shows the key idea behind our one-shot geometric binner. If we consider each allocation as the sum of contributions from different, geometrically-sized bins, we can use ϵ-weighting per bin to incentivize the optimization to allocate more from the smaller bins. The resulting formulation is:

$$
\mathsf { G e o B i n n i n g } ( \mathcal { E } , \mathcal { D } , \mathcal { P } ) \stackrel { \triangle } { = } \operatorname * { a r g m a x } _ { \mathbf { f } } \sum _ { k \in \mathcal { D } } \sum _ { \mathrm { b i n s } \ : b } \epsilon ^ { b - 1 } f _ { k b }\tag{4}
$$

$$
\begin{array} { r l r } { \mathrm { s . t . } \qquad } & { f _ { k } = \displaystyle \sum _ { \mathrm { b i n s } ~ b } f _ { k b } , } & { \qquad } & { \forall k \in \mathcal { D } } \\ & { } & { f _ { k 1 } \leq U , } \\ & { } & { f _ { k b } \leq U ( \alpha ^ { b - 1 } - \alpha ^ { b - 2 } ) , \qquad \forall b > 1 , \forall k \in \mathcal { D } } \\ & { } & { \mathbf { f } \in \mathsf { F e a s i b l e A l l o c } ( \mathcal { E } , \mathcal { D } , \mathcal { P } ) . } \end{array}
$$

The geometric binner (Eqn. 4):

• Applies to various bin choices beyond the geometric ones we used here. We use a similar intuition from equidepth binning in databases [32] to show in §3.3 that we can choose bin boundaries to improve fairness.

• Offers the same fairness guarantee as SWAN [30] when using the same (geometric) bins. GeoBinning allocates rates within an α ratio of the optimal max-min fair rates for any demand.

Theorem 2. Eqn. 4 assigns resources to a demand k in bin b only ifit has assigned demand k thefull ratefrom all ofthe larger-weighted bins.

Proof Sketch. Assume otherwise: Eqn. 4 has assigned a non-zero rate to some demand k in some bin b without assigning the full rate from some other bin $j < b .$ Then, we can move some $\delta$ rate from bin b to $j$ and not violate any constraints yet improve the objective value.<sup>9</sup> □ We can combine Theorem 2 with the proof technique of Theorem 1 to prove Eqn. 4 will allocate the same rates as Eqn. 3, so the approximation ratio proof from [30] applies directly.

• Lets users adjust α to balance the trade-off between fairness approximation guarantee and the solver time.

Algorithm 1: Waterfilling algorithm to compute   
single-path weighted max-min fair rates.   
Input: Γ where $T [ e , k ]$ is the weight of single-path demand   
k on link e.   
Input: c: link capacity vector.   
Output: f: max-min rate allocation vector.   
1 $\mathcal { D } _ { a } \gets [ 0 , \dots , K - 1 ]$ initial list of active demands   
2 $\mathbf { f }  \mathbf { 0 }$ initial rate vector   
3 while $| \mathcal { D } _ { a } | > 0$ do   
4 $\mathbf { n }  T \mathbf { 1 }$ total weight per link   
5 $\zeta \gets \frac { \mathbf { c } } { \mathbf { n } }$ vector division, fairshare per link   
6 e ← argmin $\zeta$ link with minimum fair share   
7 $\mathcal { D } _ { e } \gets \{ k : T [ e , k ] > 0 \}$ active demands on link e   
8 foreach $k \in \mathcal { D } _ { e }$ do   
9 $\mathbf { f } \left[ \mathcal { D } _ { a } [ k ] \right] \gets \zeta [ e ] { \cal T } [ e , k ]$ fix to weighted fair share   
10 foreach $l : T [ l , k ] > 0$ do   
11 $| \mathrm { ~ \bf ~ c [ } l ] \gets \mathbf { c } [ \dot { l } ] - \mathbf { \dot { f } } [ \mathcal { D } _ { a } [ k ] ]$ deduct allocations   
12 end   
13 end   
14 $\mathbf { c } \gets \mathbf { c } [ \backslash \{ e \} ]$ remove link e   
15 $r  \dot { r } \dot { \backslash } \{ e \} ; \backslash \mathcal { D } e ]$ remove link e and its demands   
16 $\mathcal { D } _ { a }  \mathcal { D } _ { a } \setminus \mathcal { D } _ { e }$ update set of active demands   
17 end   
18 return f

• Is less likely to run into precision issues compared to Eqn. 2 since there are fewer bins than demands.

• Requires no sorting constraints unlike Eqn. 2.

• Is only slightly larger in size compared to each of the optimizations in Eqn. 3 (see §F for more details). The key difference is that we can now run one LP instead of many. The one-shot optimization is empirically faster, likely due to redundant computation between the LPs in the sequence of optimizations in Eqn. 3.

## 3.2 Multi-path Waterfilling

We also generalize the classical waterfilling algorithm for max-min fair allocation over multiple resources. We present parallelizable combinatorial algorithms (and not optimizations) with better empirical performance compared to §3.1 but weaker fairness guarantees.

Waterfilling is a well-known method that applies to scenarios where all the demands are unconstrained and require resources on exactly one path [36]. Under these conditions, we can achieve max-min fairness by visiting resources in the ascending order of their fair share and splitting their capacities fairly among the demands [67] (see Alg. 1<sup>10</sup>)

We extend this approach to constrained demands by adding a virtual edge with a capacity equal to the requested rate for each demand. This augmented topology ensures that demands receive at most what they asked for. For small requests, the virtual edge becomes the bottleneck and limits the allocation.

It is harder to generalize waterfilling to multi-path settings because the local max-min fair allocation at individual resources is not globally fair. Fig. 7 shows a simple example where the blue demand — which has access to more paths — must receive a locally unfair share on the common link in order to produce a globally max-min fair solution. We next modify waterfilling to produce approximate, globally maxmin fair rates in the general multi-resource setting.

![](images/c426f088315d579256e8f276e5931e03bf9e94326e4a2d8a8322cc7c7b5ef900.jpg)  
(a) Global and Local (per-link) max-min fairness are different.

<table><tr><td># iteration t 7</td><td colspan="6"></td></tr><tr><td>θ1</td><td></td><td>11</td><td>15 2</td><td>31 14716</td><td>63 92</td><td></td><td>2313</td></tr><tr><td>θ2</td><td>1212 3525</td><td>4 ī</td><td>23</td><td>47</td><td>95</td><td></td><td></td></tr><tr><td></td><td>1 1</td><td>1</td><td>1</td><td>1</td><td>1</td><td></td><td>1</td></tr><tr><td>f1</td><td>121323</td><td>124</td><td>128</td><td>12</td><td>1-2</td><td>e</td><td>1-21-434</td></tr><tr><td>f</td><td>1-22757</td><td>15</td><td>31</td><td>16 63</td><td>32</td><td></td><td></td></tr><tr><td>f2</td><td></td><td>15</td><td>23 31</td><td>47 63</td><td></td><td></td><td></td></tr></table>

(b) AW’s weight multipliers and allocations converge to global max-min fair allocation.  
FIGURE 7: An example to illustrate the difficulty in extending waterfilling to multi-path settings and how our AdaptiveWaterfiller effectively tackles the issue. Waterfilling (single-path) computes local fair shares and is ineffective in multi-path settings as it ignore the dependencies between different paths of a single demand.

ApproxWaterfiller (or aW): For each demand, aW creates several “subdemands”, each going through one of the demand’s paths. Subdemands of each demand pass through a shared virtual edge to ensure the algorithm does not allocate more than the requested rate. We then use waterfilling to assign rates to these subdemands. This algorithm simply ignores the coupling between multiple paths and does not reach global max-min fair rates, but we use it as the starting point to generalize waterfilling. As a solution, it is fast, and we also use a variant of Alg. 1 to speed it up further (Alg. 2).

The new algorithm simplifies Alg. 1 by retaining the initial order of the links in subsequent iterations. In each iteration, it only recomputes the fair share for the link under consideration and fixes the rates for the demands bottlenecked by that link. It is approximate (even in the one-path case [5, 54]) but is faster and more parallelizable.

Global max-min fairness assigns lower rates to subdemands that are on congested paths but their corresponding demand can get enough allocation from its other paths. For example, the blue demand in Fig. 7(a) should receive a lower allocation on the path through the congested link. Intuitively, the allocator can get closer to global max-min fair assignments by moving each demand’s allocation from more congested paths to less congested ones. We can achieve this by iteratively seeking more rates from subdemands that have received higher rates (i.e., on less-contended paths) in previous iterations.

Algorithm 2: Our Approx. Waterfilling algorithm to   
compute single-path weighted max-min fair rates.   
Input: Γ where $T [ e , k ]$ is the weight of single-path demand   
k on link e.   
Input: c: link capacity vector.   
Output: f: max-min rate allocation vector.   
1 f ← ∞ initial max-min rate set to ∞   
2 n ← Γ1 total weight per link   
3 L ← arg sort $\frac { \mathbf { c } } { \mathbf { n } }$ vector division, sort links in ascending order   
4 foreach $z \in { \mathcal { L } }$ do   
5 $\mathcal { D } _ { e } \gets \{ k : T [ e , k ] > 0 \}$ demands on link e   
6 while $\mathcal { D } _ { e } \neq \emptyset$ do   
c   
7 $\zeta \gets \frac { \mathbf { \boldsymbol { \mathsf { c } } } _ { \lfloor } \mathbf { \boldsymbol { \mathsf { c } } \rfloor } } { \sum _ { \boldsymbol { k } \in \mathcal { D } _ { e } } \boldsymbol { T } [ e , \boldsymbol { k } ] }$ fair share of link e   
8 $B  \{ k \in \bar { \mathcal { D } _ { e } } : \mathbf { f } [ k ] < \zeta T [ e , k ] \}$   
9 if $B = \varnothing$ then if no flows bottlenecked elsewhere,   
10 $\mathbf { f } [ \mathcal { D } _ { e } ]  \zeta { \cal T } [ e , \mathcal { D } _ { e } ]$ fix rate to weighted share.   
11 break   
12 else otherwise, remove those bottlenecked elsewhere.   
13 $\begin{array} { r } { \mathbf { c } [ e ]  \mathbf { c } [ e ] - \sum _ { k \in \mathcal { B } } \mathbf { f } [ k ] } \end{array}$   
14 $\mathcal { D } _ { e }  \mathcal { D } _ { e } \setminus B$   
15 end   
16 end   
17 end   
18 return f

AdaptiveWaterfiller (or AW): Motivated by this intuition, AW uses a weighted version of aW (using Alg. 1 or Alg. 2) and adjusts the input weights (Γ) to seek more rate from subdemands on less congested paths.

Let $\theta _ { k } ^ { p }$ be the weight multiplier for the subdemand of demand k on path p. AW initializes these multipliers as $\begin{array} { r } { \theta _ { k } ^ { p } = \frac { 1 } { \| \{ p \in \mathcal { P } _ { k } \} \| } } \end{array}$ . In each iteration, AW first computes Γ directly from θ. $\displaystyle \big ( r [ e , k _ { p } ]$ is the weight of the subdemand $k _ { p }$ (demand k on path p) on link $e ^ { 1 1 }$ . Following the definition, $\begin{array} { r } { { \cal T } [ e , k _ { p } ] = \theta _ { k } ^ { p } } \end{array}$ 1[e ∈ p]. AW then invokes one of the waterfilling algorithms $_ { 1 2 } \cdot$ with these weights Γ. For iteration t + 1, AW sets $\theta _ { k } ^ { p } ( t { + } 1 ) = \frac { f _ { k } ^ { p } ( t ) } { \sum _ { p } f _ { k } ^ { p } ( t ) }$ where $f _ { k } ^ { p } ( t )$ is the rate demand k obtains from path $p$ in iteration t. We show how multipliers and rates evolve in our example in Fig. 7(b).

AW converges when $\theta _ { k } ^ { p } ( t + 1 ) = \theta _ { k } ^ { p } ( t )$ . We can prove that adapting weight multipliers gets close to global max-min fairness: we say a rate assignment in the multi-path setting is bandwidth-bottlenecked if for all demands k, (i) each of its subdemands $f _ { k } ^ { p }$ is bottlenecked on some link l, and (ii)

$f _ { k } \geq f _ { j }$ , for all demands j that have any subdemand on any such link l. We prove in §D.1 that:

Theorem 3. If the adaptive waterfiller converges, it converges to a bandwidth bottlenecked assignment.

We prove the global max-min fair allocation is bandwidthbottlenecked (see §D.2). The converse is not true — not all bandwidth-bottlenecked allocations are max-min fair. However, the set of bandwidth-bottlenecked allocations is significantly smaller than the set of all feasible allocations. We also prove that AW converges when its assignment is bandwidthbottlenecked (i.e., it stops iterating). Empirically, AW’s allocations stabilize within 5 – 10 iterations on average (§4.4).

Adaptive waterfiller produces allocations that belong to a constrained set containing the optimal max-min fair rates. It is slower than approximate waterfiller because it iterates and updates weight multipliers. It is faster than the Geometric Binner as it does not solve an LP. Users can tune the maximum number of iterations to trade-off between fairness and speed.

## 3.3 Combinations and Extensions

Empirically, we find that the geometric binner (§3.1) is fairer than what its worst-case guarantee suggests (recall, we prove the rates will be within $[ \bar { \alpha } ^ { - 1 } , \alpha ]$ times the optimal max-min fair rate). We can attribute most of the unfairness to bins that happen to contain many demands (Fig. A.5): can we set the bin boundaries differently to improve fairness?

We use the generalized waterfillers (§3.2) — which are fast but lack worst-case guarantees — to set bin boundaries in a way that spreads demands more uniformly across bins:

Equi-depth Binner (or EB) applies GeoBinning (Eqn. 4) with a few changes: it uses the rate allocation from AdaptiveWaterfiller to approximate the order across demands; distributes demands more uniformly over bins; and finds the bin boundaries as part of the optimization. Specifically, EB divides demands D into $N _ { \beta }$ equi-sized sets $( \mathcal { D } _ { 1 } . . . \mathcal { D } _ { n } )$ based on their increasing order of rates from AW. In EB, the demands in a set $D _ { b }$ only receive rates from one bin with index b. EB dynamically chooses bin boundaries: $\forall k \in D _ { b } , \ell _ { b - 1 } \leq f _ { k } < \ell _ { b } + s ( b )$ where $s ( b )$ is a small constant that helps reducing the impact of inaccuracies from AW. We provide a more formal definition of EB in §E.

EB is slower than GB and AW because it executes both but we expect it to be fairer than GB — it spreads demands more uniformly across bins. We empirically confirm this hypothesis. It is hard to formally analyze EB but we suspect it also offers tighter worst-case guarantees. This is subject for future work.

Extensions: We did not explicitly account for weighted maxmin fairness $( \mathbf { e } . \mathbf { g } . , w _ { k }$ in §2.1) when describing our one-shot optimization. This extension is straightforward. For example, we can replace the first constraint in the geometric binner (GB) in Eqn. 4 with $\begin{array} { r } { f _ { k } / w _ { k } = \sum _ { \mathrm { b i n s } \ b } f _ { k b } } \end{array}$ . Algorithm 2, which we use in our generalized waterfillers in §3.2, already supports weights. We compute the per-edge per-subdemand weighted routing matrix as ${ \cal T } [ e , k _ { p } ] = w _ { k } \theta _ { k } ^ { p } \mathbb { 1 } \left[ e \in p \right]$

We have also omitted the heterogeneous utilities, different resource consumption scales, and other affine functions in our model (§2.1) when describing the solutions. These extensions are also straightforward and we show them in $\ S \mathrm { A }$ . The key is to appropriately manipulate the constraints that determine when an allocation is feasible (FeasibleAlloc, Eqn. 5).

## 4 Evaluation

Implementation. We implemented Soroush in Python and C# using Gurobi 9.1.1 [27] as the solver.

Summary of results. We apply Soroush to traffic engineering (TE) and cluster scheduling (CS). We show Soroush captures the trade-off between speed, fairness, and efficiency. We also show the results from integrating Soroush with Azure’s production TE system where it reduces the run-times by up to 5.4× without any impact on efficiency and fairness.

In TE, all the allocators in Soroush are faster than both the optimal algorithm by Danna et al. [17] (referred to as Danna) and the more practical α-approximate SWAN [30]. Soroush contains algorithms that match or exceed the efficiency or fairness of these methods while running orders of magnitude faster. Soroush can also trade-off (a little) fairness and effi ciency for up to 3 orders of magnitude speed up.

Our solution scales to one of the largest WAN topologies (over 1000 nodes and 1000 edges), which is significantly larger than those in [10, 17, 30, 34, 75] and matches the size of topologies in [4]. We also analyze the sensitivity of Soroush to demand variations and other relevant inputs.

In CS, we show Soroush outperforms two variants of Gavel [56]. Our Equi-depth binner (EB) has the same fairness and efficiency as the optimal variant of Gavel (the one with waterfilling), but is 2 orders of magnitude faster.

## 4.1 Benchmarks and Metrics

Benchmarks. We use state-of-the-art solutions in both WAN-TE and CS as benchmarks to evaluate Soroush:

WAN-TEs. We use Danna [17], SWAN [30], and a modified version of the k-waterfilling algorithm [36] as benchmarks. We also provide limited comparisons with B4 [34] for completeness (see §4.2). The k-waterfilling algorithm only applies to single-path, infinite-demand scenarios — we extend it to multi-path, demand-constrained cases. We tune each benchmark for maximum speed (see §G.1). Following [30], we set α = 2 for SWAN and GB unless mentioned otherwise.

CS. We compare with two variants of Gavel [56], the stateof-the-art max-min fair allocator in CS (with and without waterfilling). We use Gavel’s public implementation.

Metrics. We use the following metrics for comparisons:

Fairness. We report fairness of a particular allocation (f) as its distance from the optimal max-min fair allocation $( \mathbf { f } ^ { * } ) ^ { 1 3 }$ For fairness distance, we use the $q _ { \vartheta }$ metric [46, 47]. This metric is resilient to numerical instability and is computed as min $\Big ( \frac { \operatorname* { m a x } ( f _ { k } , \vartheta ) } { \operatorname* { m a x } ( f _ { k } ^ { * } , \vartheta ) } , \frac { \operatorname* { m a x } ( f _ { k } ^ { * } , \vartheta ) } { \operatorname* { m a x } ( f _ { k } , \vartheta ) } \Big )$ for a given demand k. We report the geometric mean of $q _ { \vartheta }$ across all the demands as the overall fairness measure (the geometric mean is less sensitive than the arithmetic mean to outliers). For our evaluations, we use $\vartheta = 0 . 0 1 \%$ of the resource (link or GPU) capacities.

<table><tr><td>Topology</td><td># Nodes</td><td># Edges</td></tr><tr><td>WANLarge</td><td>~1000s</td><td>~1000s</td></tr><tr><td>WANSmall</td><td>~100s</td><td>~1000s</td></tr><tr><td>Cogentco</td><td>197</td><td>486</td></tr><tr><td>UsCarrier</td><td>158</td><td>378</td></tr><tr><td>GtsCe</td><td>149</td><td>386</td></tr><tr><td>TataNld</td><td>145</td><td>372</td></tr></table>

TABLE 4: Topologies used for the evaluation of Soroush.

Efficiency. We measure efficiency in TE as the total rate allocated to flows relative to Danna $( i . e . , \frac { e } { e _ { d a n n a } } )$ . For CS, we measure the effective throughput which is the progress rate of a job given an allocation. We report CS efficiency relative to Gavel $( i . e . , \frac { e } { e _ { g a v e l } } )$

Runtime. In most cases, we report speed up $( i . e . ,$ , relative runtime compared to a baseline $\frac { s _ { b a s e l i n e } ^ { \star } } { s } )$ . Our runtimes consist of the time each algorithm needs to compute the allocations. We measure runtimes on an AMD Operaton 2.4GHz CPU (6234) with 24 cores and 64GB of memory.

## 4.2 WAN Traffic Engineering

Experiment Setup. Table 4 summarizes the topologies in our evaluation. We show the results for both Azure’s production WAN topology and the topologies from the Topology Zoo [1]. We use K-shortest paths [73] to find the paths between node pairs (K=16 unless mentioned otherwise).

For topologies from Topology Zoo, we generate traffic using Poisson [6], Uniform, Bimodal, and Gravity [6, 62] distributions. We follow [4] and generate traffic at different scalefactors. Our traffic spans a range of loads: light (scale factors {1, 2, 4, 8}), medium ({16, 32}), and high ({64, 128}). At higher loads, more flows compete for traffic than at medium or light loads. We report results of over 640 experiments, which capture different traffic and topology combinations.

Comparison to benchmarks (Fig. 8 and 9). All algorithms in Soroush are faster than SWAN and Danna (Fig. 8). Each approach is in a different color in this figure, and each point corresponds to a single traffic demand on a single topology. The plot also shows the mean and standard deviations along the fairness and speedup axes.

We see the trade-off across these different max-min fair resource allocators: (a) Danna is optimal but also by far the slowest (on average taking 4.3× longer than the second slowest algorithm, SWAN, under high-load); (b) 1-waterfilling is the fastest of the baselines but does not consider flow-level fairness (30% less fair than Danna on average but 4 orders of magnitude faster); (c) SWAN sits somewhere in between. It is faster than Danna (solves fewer optimizations), but slower than 1-waterfilling (1-waterfilling does not solve any optimization). It is fairer than 1-waterfilling but unlike Danna does not achieve optimal max-min fairness; (d) Soroush empirically Pareto-dominates these baselines as each of its algorithms provide a different point on the trade-off space.

![](images/2019f34da14fcc5195658120e651be3bda112095cf0a48ea4597b7231f3c951f.jpg)  
(a) High Load (scale factor ∈ {64, 128})

![](images/0682a4b393ceed6db246a345d7d0bad194f1852c85f4c89f5e8d83c79fad1396.jpg)  
(b) Medium Load (scale factor ∈ {16, 32})

![](images/f515108adc2e5d0812d854810d497460ffba87c4095dc6b0049547a35feb0dfa.jpg)  
(c) Light Load (scale factor ∈ {1, 2, 4, 8})

FIGURE 8: The fairness vs speed trade-off across different approaches. As in [4], we use the scale-factor to denote the level of load. We observe even the slowest algorithm in Soroush is faster than SWAN and Danna. While 1-waterfilling is faster than most of the algorithms in Soroush, it has to sacrifice much more in terms of fairness (it is 30% less fair than Danna in the high load case).  
![](images/6fc57f385177572fae52a1a82c5ecdda846065e8f1bce7312a4cf51004c86a7d.jpg)  
(a) High Load (scale factor ∈ {64, 128})

![](images/b4c919b5f9ee55ddee83525e633a9c3d54dd13747761467fcff9d91651a1c8e6.jpg)  
(b) Medium Load (scale factor ∈ {16, 32})

![](images/cf43562f0b3b52da70d829c8599d46ed094e0e763b8e10d760ab691a0b9e5c43.jpg)  
(c) Light Load (scale factor ∈ {1, 2, 4, 8})  
FIGURE 9: The efficiency of Soroush’s algorithms and our benchmarks. We report numbers relative to Danna. Empirically, Soroush Pareto-dominates SWAN, 1-waterfilling, and Danna on the efficiency, agility, and fairness. In (c), the error bar is small because of light load — most solutions can satisfy all the demands (fairness is also close to one for most algorithms in these cases.)

Our algorithms are most effective under high loads (arguably, speed and fairness matter most). Soroush’s Geometric Binner (GB) is faster than SWAN by 4.5× on average (6× in the 90<sup>th</sup> percentile) because it only solves a single optimization. GB also has worst-case fairness guarantees. The Equidepth Binner (EB) is faster than SWAN, slightly slower than GB, and fairer than both. Soroush’s Approximate Waterfiller is even faster than 1-waterfilling (by an order of magnitude) with the same flow-level fairness. Soroush’s Adaptive Waterfiller improves fairness (19% higher on average) at a slight speed reduction (still 21.4× faster than SWAN on average).

Fig. 9 compares the efficiency of different methods. Under low loads, all schemes are comparable. The differences become evident at higher loads, where EB is approximately as efficient as Danna. GB and SWAN are more efficient, likely because they sacrifice fairness.

We can see these differences more clearly when we focus on a single topology and workload in Fig. 10. Soroush’s allocators Pareto-dominate other approaches. The Approximate Waterfiller, Adaptive Waterfiller (number of iterations = 3 and 10), and EB are faster than SWAN and Danna. Adaptive Waterfiller and EB are also fairer than SWAN while having comparable efficiency. Operators can use GB to get strong worst-case guarantees (at the cost of reduced fairness). B4 [34]’s TE algorithm is just as fast and fair as GB (albeit slightly less efficient) but does not have fairness guarantees. Note that we can control the fairness and runtime of GB by tuning α, whereas we can not control either in B4.

In summary, in settings where Danna is impractical, Soroush outperforms other TE algorithms (SWAN, 1-waterfilling, B4). Depending on the requirements, users can opt for Adaptive or Approximate Waterfillers, or EB (or GB if fairness guarantees are important). They can also customize the parameters in each allocator to further tune the balance.

Production deployment (Fig. 11). We have successfully deployed Soroush in the production TE pipeline of Azure. Microsoft opted for GB as it has the same fairness guarantees as their existing TE solver. Fig. 11(a) shows cumulative density function (CDF) of the relative speed up of Soroush compared to the provider’s previous allocator. These measurements are over a month-long deployment in a WAN with thousands of nodes. Soroush reduces the run-time on average by 2.4× (up to 5.4×) without impacting fairness or efficiency.

![](images/98bbaa3993d96809eaa566d0e90584656e151713a1d918aaa217760c56dc692c.jpg)

(a) Fairness vs Run-time  
![](images/ef9872488780da15eb65e69135e11ba39c047a3ce220bed111b669834b37205d.jpg)  
(b) Efficiency wrt Danna  
FIGURE 10: The empirical Pareto-dominance of Soroush over all of our baselines on an example topology (Cogentco) and an example workload with 64× scale factor. The size of the markers in (a) are in proportion to the efficiency of each algorithm — we report exact comparisons in (b).

We compare Soroush with the previous allocator on production demands at different loads (Fig. 11(b)). Soroush’s speedup increases with the load because the previous iterative solver invokes more optimizations at higher loads. Soroush’s efficiency also increases because its ϵ-trick can exploit minor fairness violations to improve efficiency. In all cases, Soroush is within 1% of the previous solver’s fairness.

Tracking Changing Demands (Fig. 12). We evaluated each method on a sequence of traffic, arriving every five minutes (a window), starting from a medium load traffic demand. Our methodology is the same as NCFlow [4]. In this scenario, SWAN needs two windows to compute each allocation – it only computes allocations for half of the demands. This results in up to 10% reduction in fairness compared to an instant SWAN (a hypothetical scheme that computes the allocation instantly). However, EB<sup>14</sup> reacts to changes quickly and meets all the deadlines. In general, SWAN’s inability to keep track of demands leads to even higher unfairness than EB (rela tive to what we reported in Fig. 8). Also, as we move from medium to high load, we expect the difference to be more as SWAN is even slower and needs to solve more optimizations.

## 4.3 Cluster Scheduling

Experiment Setup. We generate job requests from Gavel’s job generator: we consider 3 types of GPUs (V100, P100,

![](images/3f51516393f7ed0805eb2e10c8afc2840cb150003e79a72da0e6c0856e35862e.jpg)

(a) Speedup  
![](images/79cbf5dda13a4315b3d02d4f55f067c78441ca533f4d17b3a3c7fd717e853de4.jpg)  
(b) Impact of load

FIGURE 11: Results from deploying Soroush in production. (a) Month-long measurements show substantial speedup with no impact on efficiency or fairness compared to the provider’s previous max-min fair allocator. (b) Using production traces, we show the benefit of Soroush improves as loads [4] increase.  
![](images/e367af17d4eaf17d808b65a83f3272373a1b93ed0f0929b6a36a25ac4c1608fd.jpg)  
FIGURE 12: Impact of solver runtimes on fairness when demands change. SWAN can not react to the new demands quickly and faces another 10% reduction in fairness whereas EB can keep track of the changes. These results are on Cogentco following NCFlow’s change distribution [4] on medium load traffics.

K80) and uniformly sample jobs from the 26 different job types available in Gavel (see §G.2). Jobs are heterogeneous: they require a different number of workers (which we derive from the Microsoft public trace [3]) and have different priorities (which we sample uniformly from the set {1, 2, 4, 8}).

Comparison to benchmarks. We report results on over 40 different scenarios, which capture different number of available GPUs and competing jobs (see §G.2 for more details). Our results match our observations from WAN-TE; Soroush Pareto-dominates both Gavel and Gavel with waterfilling. We present these results in Fig. A.2 in §G.2 for space.

We provide further insight into Soroush’s performance through an example scenario where 8192 jobs compete for resources (Fig. 13). Adaptive Waterfiller outperforms standard Gavel in fairness, efficiency, and speed. For CS, GB is slower than Gavel but fairer (more than 10%) and more efficient (more than 30%). We can augment Gavel with waterfilling [56] to improve it, but with a substantial slowdown. In contrast, EB provides comparable fairness and efficiency as Gavel with waterfilling and is ∼ 2 orders of magnitude faster.

![](images/3efbd80e7b7773c6163d3e99ed80e308ab449bb93e6ebe56b1c5953cb4aacd81.jpg)

(a) Fairness vs Run-time  
![](images/d552c7abe3bcd37f0da884d5d6d5b634d57669400280a9f348c1ce2249af486d.jpg)  
(b) Efficiency wrt Gavel w-waterfilling  
FIGURE 13: Trade-off between efficiency, fairness, and speed in CS on an example scenario (with 8192 jobs). (a) shows the fairness vs run-time behavior of the different approaches; (b) shows the efficiency relative to the Gavel w waterfilling. Empirically, Soroush Pareto-dominates both variants of Gavel.

## 4.4 Convergence and Sensitivity Analysis

Convergence. We empirically evaluate the convergence of the Adaptive Waterfiller. In §D, we proved the algorithm in §3.2 only converges to and stops if it finds a bandwidthbottlenecked allocation but may not converge if it does not find one. We empirically find that Adaptive Waterfiller always converges. Fig. 14(a) shows how its weights and fairness properties change with the number of iterations: the weights stabilize after 5 iterations.

Impact of number of bins. Fig. 14(b) and 14(c) show fairness and efficiency of binners (GB/EB) for different number of bins. Soroush uses this parameter to tune the trade-off between efficiency, fairness, and run-time. Using more bins increases fairness because the number of demands within each bin decreases but at the cost of higher run-time (more variables in the optimization). EB is fairer than GB for up to 16 bins because GB suffers from bin-imbalance. However, GB does not incur bin-imbalance for ≥ 32 bins and both methods have roughly the same fairness. The slightly lower fairness of EB is due to Adaptive Waterfiller making small mistakes when estimating the order of rates and influencing EB’s binning.

## 4.5 Other Experiments

Impact of number of paths. We explore how sensitive our solutions are to the number of paths by varying this parameter and comparing our fairest methods (i.e., Adaptive Waterfill ing and EB) to SWAN (Fig. 15). Increasing the number of paths improves the benefit of Soroush in both speedup and fairness. With more paths, each optimization of SWAN becomes more expensive, while Adaptive Waterfiller as well as EB can exploit path diversity better to achieve higher fairness.

Impact of topology size. The benefit of Soroush’s allocators increases with the topology size (Fig. 16): SWAN needs to solve more optimizations for larger topologies while Soroush solves a fixed number of optimizations (=1 for EB/GB and =0 for adaptive waterfilling).

![](images/f2b4c75311f6e3e10900ad2a00d3696050f7c62f39ccff557e76be84a6bb2ff2.jpg)

(a) Convergence of the Adaptive Waterfiller  
![](images/b54d87e67e6a99aa0b16f338edc198d7ee3470f5da7e8fe0bb92aa4db2e1c5df.jpg)

(b) Impact of the number of bins on the fairness  
![](images/d6990eb6b59fb332107ee8c033efa6c9198694d0b322529d4d5905bd5b18c173.jpg)  
(c) Impact of the number of bins on the efficiency  
FIGURE 14: Convergence and sensitivity analysis. (a) Adaptive Waterfiller empirically converges within 5 – 10 iterations. (b, c) The number of bins controls the trade-off between fairness and efficiency in EB and GB (fewer bins lead to higher efficiency and lower fairness). Results are on the Cogentco topology and Gravity traffic distribution (scale factor = 64). (see Fig. A.3 for Poisson)

Comparison to NCFlow and POP. NCFlow [4] and POP [55] decompose the resource allocation problem to scale but do not directly address max-min fairness [65]. NCFlow only maximizes the total flow, and the authors mention in the paper that it is hard to extend it to max-min fairness objective [4]. Similarly, POP maximizes total flow and maximum concurrent flow (i.e., the smallest fractional allocation) but does not provide any results on max-min fairness. To understand how POP compares to Soroush, we adapt both SWAN and Soroush to use it. We randomly divide demands (with client splitting as needed per POP’s guidelines) among different partitions and run SWAN or Soroush in parallel on each partition (Fig. 17, extended evaluation in §G.3).

We use GB to ensure a fair comparison to SWAN: it has the same theoretical guarantees, is more than 10× faster, and maintains the same level of fairness. When we apply POP to SWAN, we lose the worst-case guarantee [53] and have to sacrifice over 10% in fairness to achieve the same speed as Soroush. We also observe that applying POP to Soroush results in the same fairness as SWAN for the same number of partitions (but is also substantially faster).

![](images/ca8efb431e70f474cc86687d40664d075aada2e723f62d72eb26cc1dae86f0ef.jpg)

![](images/4d199868b6b5f24c54ef1fb71a1eda452592f21a582704d80c36f3411ec1e9df.jpg)  
FIGURE 15: Increasing the number of paths improves the fairness and speedup of Soroush compared to SWAN. Results are on the Cogentco topology and Gravity traffic distribution (scale factor = 64). (see Fig. A.4 for Poisson)

![](images/e03a4adb77d5ce890495876c033223df4675977142d09f67a61a7e52a2973420.jpg)  
FIGURE 16: Impact of topology size. Soroush’s speed up rela tive to SWAN improves with the size of the topology.

## 5 Discussion

Soroush allows operators to adjust the trade-off between fairness, speed, and efficiency. We focus on multi-path allocations but our solutions apply to single-path settings too [5,54]. Under this setting, our experiments show the Approximate Waterfiller is an order of magnitude faster than the fastest single-path allocator with only a slight decrease in efficiency. We defer the following to future work:

Other fairness metrics. Soroush does not apply to other, less commonly used, fairness metrics [11, 12, 33].

Other problem domainss. Soroush applies to any graphbased resource allocation problem which seeks to achieve max-min fairness. We demonstrate significant benefit of Soroush using examples from CS and WAN-TE. To use Soroush in other domains [5, 24, 36, 43, 50, 54, 64, 71], users need to model the additional constraints in our graph model. We aim to provide tools to simplify this in future work.

Distributed extension. Soroush applies to centralized resource allocation problems. Our future work aims to extend it to distributed settings [36, 61, 70, 74].

## 6 Related Work

TE and CS resource allocation. Prior approaches to both TE and CS aim to produce fast and efficient allocations [14, 16, 17, 23, 30, 34, 36, 37, 42, 56, 59]. In §4, we show Soroush outperforms the sate-of-the-art in multi-resource max-min fair allocation (SWAN, Danna, B4, waterfilling, and Gavel).

![](images/0618a11dc1711af5ce530dcb9067746712c205c9b920a481dcfb2b363d3a7fb6.jpg)  
FIGURE 17: Impact of POP [55]. The results are on 3 randomly generated traffic, following Poisson distribution with a scale factor 64, on the Cogentco topology. Consistent with POP, we use client splitting (ratio= 0.75) for this traffic distribution. ["X" indicates that POP is not used, and "Numbers" = number of POP partitions.]

Prior work employs ML in TE [58, 68, 72] to optimize objectives that are already solved using a single LP (e.g., max flow). These objectives are either convex or quasi-convex [58]. However, the exact from of max-min fairness is sequential and we are unaware of any work that considers end-to-end training on a sequence of LPs. In fact, it may be more tractable for ML methods to learn our GB which is a single LP. Applying ML to further speed up Soroush is an interesting future direction.

Recent work [4,55] uses decomposition techniques to scale resource allocation problems. However, they focus on simpler objectives such as max flow or max concurrent flow that require single LPs and do not explicitly support max-min fairness. Extending NCFlow to max-min fairness is nontrivial as the authors mentioned [4]. We have extended POP to support max-min fairness and empirically compare it with Soroush. Our results show POP’s performance depends on the traffic distribution, whereas Soroush works consistently well. POP also does not have worst-case fairness guarantees [53], whereas Soroush has allocators that do (GB).

Algorithms for computing max-min fair rates. Prior work has expanded our understanding of max-min fair resource allocation [57, 60]. These are largely theoretical and do not provide a practical and fast solution. Bandit-based solutions [9] lack worst-case guarantees and do not allow users to control the trade-off between fairness, efficiency and speed.

## 7 Conclusion

Soroush enables fast max-min fair resource allocation for graph-based problems such as traffic engineering and cluster scheduling. It provides a suite of allocators that Paretodominate state-of-the-art in both of these domains. Some of the allocators in Soroush have theoretical guarantees, and all of them have parameters for users to control the trade-offs. We have deployed Soroush in Azure’s WAN traffic engineering pipeline. Future work can explore other applications and other notions of fairness.

Acknowledgements: We thank Ymir Vigfusson and the anonymous reviewers for their feedback on this paper. We also thank Luis Irun-Briz for his support of this work. This material is based upon work supported by Microsoft and the U.S. National Science Foundation under grant No. CNS-1901523.

## References

[1] Internet topology zoo. http://www.topologyzoo.org/.

[2] Imagenet training in pytorch. https://github.com/ pytorch/examples/tree/main/imagenet, 2020.

[3] Microsoft philly trace. https://github.com/msrfiddle/philly-traces, 2022.

[4] Firas Abuzaid, Srikanth Kandula, Behnaz Arzani, Ishai Menache, Matei Zaharia, and Peter Bailis. Contracting wide-area network topologies to solve flow problems quickly. In 18th USENIX Symposium on Networked Systems Design and Implementation (NSDI 21), pages 175–200. USENIX Association, April 2021.

[5] Omid Alipourfard, Jiaqi Gao, Jeremie Koenig, Chris Harshaw, Amin Vahdat, and Minlan Yu. Risk based planning of network changes in evolving data centers. In Proceedings of the 27th ACM Symposium on Operating Systems Principles, SOSP ’19, page 414–429, New York, NY, USA, 2019. Association for Computing Machinery.

[6] David Applegate and Edith Cohen. Making intradomain routing robust to changing and uncertain traffic demands: Understanding fundamental tradeoffs. In Proceedings of the 2003 Conference on Applications, Technologies, Architectures, and Protocols for Computer Communications, SIGCOMM ’03, page 313–324, New York, NY, USA, 2003. Association for Computing Machinery.

[7] K. E. Batcher. Sorting networks and their applications. In Proceedings of the April 30–May 2, 1968, Spring Joint Computer Conference, AFIPS ’68 (Spring), page 307–314, New York, NY, USA, 1968. Association for Computing Machinery.

[8] Dimitri Bertsekas and Robert Gallager. Data Networks. Prentice-Hall, Inc., USA, 1987.

[9] Ilai Bistritz, Tavor Baharav, Amir Leshem, and Nicholas Bambos. My fair bandit: Distributed learning of maxmin fairness with multi-player bandits. In International Conference on Machine Learning, pages 930–940. PMLR, 2020.

[10] Jeremy Bogle, Nikhil Bhatia, Manya Ghobadi, Ishai Menache, Nikolaj Bjørner, Asaf Valadarsky, and Michael Schapira. Teavar: striking the right utilizationavailability balance in wan traffic engineering. In Proceedings of the ACM Special Interest Group on Data Communication, pages 29–43. Association for Computing Machinery, 2019.

[11] Thomas Bonald, Laurent Massoulié, Alexandre Proutiere, and Jorma Virtamo. A queueing analysis of max-min fairness, proportional fairness and balanced fairness. Queueing systems, 53(1):65–84, 2006.

[12] Thomas Bonald and Alexandre Proutiere. On performance bounds for balanced fairness. Performance Evaluation, 55(1-2):25–50, 2004.

[13] Stephen Boyd, Stephen P Boyd, and Lieven Vandenberghe. Convex optimization. Cambridge university press, 2004.

[14] Shubham Chaudhary, Ramachandran Ramjee, Muthian Sivathanu, Nipun Kwatra, and Srinidhi Viswanatha. Balancing efficiency and fairness in heterogeneous gpu clusters for deep learning. In Proceedings ofthe Fifteenth European Conference on Computer Systems, EuroSys ’20, New York, NY, USA, 2020. Association for Computing Machinery.

[15] Michael B. Cohen, Yin Tat Lee, and Zhao Song. Solving linear programs in the current matrix multiplication time. Journal of the ACM, 2021.

[16] Emilie Danna, Avinatan Hassidim, Haim Kaplan, Alok Kumar, Yishay Mansour, Danny Raz, and Michal Segalov. Upward max-min fairness. J. ACM, 64(1), mar 2017.

[17] Emilie Danna, Subhasree Mandal, and Arjun Singh. A practical algorithm for balancing the max-min fairness and throughput objectives in traffic engineering. In 2012 Proceedings IEEE INFOCOM, pages 846–854, 2012.

[18] Jia Deng, Wei Dong, Richard Socher, Li-Jia Li, Kai Li, and Li Fei-Fei. Imagenet: A large-scale hierarchical image database. In 2009 IEEE Conference on Computer Vision and Pattern Recognition, pages 248–255, 2009.

[19] Steven Diamond and Stephen Boyd. Cvxpy: A pythonembedded modeling language for convex optimization. J. Mach. Learn. Res., 17(1):2909–2913, jan 2016.

[20] Desmond Elliott, Stella Frank, Khalil Sima’an, and Lucia Specia. Multi30K: Multilingual English-German image descriptions. In Proceedings of the 5th Workshop on Vision and Language, pages 70–74, Berlin, Germany, August 2016. Association for Computational Linguistics.

[21] Alexander Gersht and Robert Weihmayer. Joint optimization of data network design and facility selection. IEEE Journal on Selected Areas in Communications, 8(9):1667–1681, 1990.

[22] Ali Ghodsi, Matei Zaharia, Benjamin Hindman, Andy Konwinski, Scott Shenker, and Ion Stoica. Dominant

resource fairness: Fair allocation of multiple resource types. In NSDI. USENIX, 2011.

[23] Ali Ghodsi, Matei Zaharia, Scott Shenker, and Ion Stoica. Choosy: Max-min fair sharing for datacenter jobs with constraints. In Proceedings of the 8th ACM European Conference on Computer Systems, pages 365–378, 2013.

[24] Ada Gogu, Dritan Nace, Supriyo Chatterjea, and Arta Dilo. Max-min fair link quality in wsn based on sinr. Journal of applied mathematics, 2014, 2014.

[25] Robert Grandl, Ganesh Ananthanarayanan, Srikanth Kandula, Sriram Rao, and Aditya Akella. Multiresource packing for cluster schedulers. In SIGCOMM, 2014.

[26] David Griffis. Rl a3c pytorch. https://github.com/ dgriff777/rl\_a3c\_pytorch, 2020.

[27] Gurobi Optimization, LLC. Gurobi Optimizer Reference Manual, 2022.

[28] F. Maxwell Harper and Joseph A. Konstan. The movielens datasets: History and context. ACM Trans. Interact. Intell. Syst., 5(4), dec 2015.

[29] Kaiming He, Xiangyu Zhang, Shaoqing Ren, and Jian Sun. Deep residual learning for image recognition. In 2016 IEEE Conference on Computer Vision and Pattern Recognition (CVPR), pages 770–778, 2016.

[30] Chi-Yao Hong, Srikanth Kandula, Ratul Mahajan, Ming Zhang, Vijay Gill, Mohan Nanduri, and Roger Watten hofer. Achieving high utilization with software-driven wan. In Proceedings ofthe ACM SIGCOMM 2013 Conference on SIGCOMM, SIGCOMM ’13, page 15–26, New York, NY, USA, 2013. Association for Computing Machinery.

[31] Yu-Hsiang Huang. Attention is all you need: A pytorch implementation. https: //github.com/jadore801120/attention-isall-you-need-pytorch, 2020.

[32] Hosagrahar Visvesvaraya Jagadish, Nick Koudas, S Muthukrishnan, Viswanath Poosala, Kenneth C Sevcik, and Torsten Suel. Optimal histograms with quality guarantees. In VLDB, 1998.

[33] Raj Jain, Arjan Durresi, and Gojko Babic. Throughput fairness index: An explanation. In ATM Forum contribution, volume 99, 1999.

[34] Sushant Jain, Alok Kumar, Subhasree Mandal, Joon Ong, Leon Poutievski, Arjun Singh, Subbaiah Venkata, Jim Wanderer, Junlan Zhou, Min Zhu, Jon Zolla, Urs Hölzle, Stephen Stuart, and Amin Vahdat. B4: Experience with a globally-deployed software defined wan. In

Proceedings ofthe ACM SIGCOMM 2013 Conference on SIGCOMM, SIGCOMM ’13, page 3–14, New York, NY, USA, 2013. Association for Computing Machinery.

[35] Virajith Jalaparti, Ivan Bliznets, Srikanth Kandula, Brendan Lucier, and Ishai Menache. Dynamic pricing and traffic engineering for timely inter-datacenter transfers. SIGCOMM ’16, page 73–86, New York, NY, USA, 2016. Association for Computing Machinery.

[36] Lavanya Jose, Stephen Ibanez, Mohammad Alizadeh, and Nick McKeown. A distributed algorithm to calculate max-min fair rates without per-flow state. Proc. ACM Meas. Anal. Comput. Syst., 3(2), jun 2019.

[37] Srikanth Kandula, Dina Katabi, Bruce Davie, and Anna Charny. Walking the tightrope: Responsive yet stable traffic engineering. SIGCOMM Comput. Commun. Rev., 35(4):253–264, aug 2005.

[38] Umesh Krishnaswamy, Rachee Singh, Nikolaj Bjørner, and Himanshu Raj. Decentralized cloud wide-area network traffic engineering with BLASTSHIELD. In 19th USENIX Symposium on Networked Systems Design and Implementation (NSDI 22), pages 325–338, Renton, WA, April 2022. USENIX Association.

[39] Umesh Krishnaswamy, Rachee Singh, Paul Mattes, Paul-Andre C Bissonnette, Nikolaj Bjørner, Zahira Nasrin, Sonal Kothari, Prabhakar Reddy, John Abeln, Srikanth Kandula, Himanshu Raj, Luis Irun-Briz, Jamie Gaudette, and Erica Lan. OneWAN is better than two: Unifying a split WAN architecture. In 20th USENIX Symposium on Networked Systems Design and Implementation (NSDI 23), pages 515–529, Boston, MA, April 2023. USENIX Association.

[40] Alex Krizhevsky, Vinod Nair, and Geoffrey Hinton. The cifar-10 dataset. http://www.cs.toronto.edu/kriz/ cifar.html, 2014.

[41] kuang liu. Train cifar10 with pytorch. https:// github.com/kuangliu/pytorch-cifar, 2020.

[42] Tan N. Le, Xiao Sun, Mosharaf Chowdhury, and Zhenhua Liu. Allox: Compute allocation in hybrid clusters. In Proceedings ofthe Fifteenth European Conference on Computer Systems, EuroSys ’20, New York, NY, USA, 2020. Association for Computing Machinery.

[43] Rui Li and Paul Patras. Max-min fair resource allocation in millimetre-wave backhauls. IEEE Transactions on Mobile Computing, 19(8):1879–1895, 2019.

[44] Erik Linder-Noren.˚ Pytorch-gan. https: //github.com/eriklindernoren/PyTorch-GAN#cyclegan, 2020.

[45] Hongqiang Harry Liu, Srikanth Kandula, Ratul Mahajan, Ming Zhang, and David Gelernter. Traffic engineering with forward fault correction. In Proceedings of the 2014 ACM Conference on SIGCOMM, SIGCOMM ’14, page 527–538, New York, NY, USA, 2014. Association for Computing Machinery.

[46] Yao Lu, Srikanth Kandula, Arnd Christian König, and Surajit Chaudhuri. Pre-training summarization models of structured datasets for cardinality estimation. Proceedings ofthe VLDB Endowment, 15(3):414–426, 2021.

[47] Ryan Marcus, Parimarjan Negi, Hongzi Mao, Chi Zhang, Mohammad Alizadeh, Tim Kraska, Olga Papaemmanouil, and Nesime Tatbul. Neo: A learned query optimizer. arXiv preprint arXiv:1904.03711, 2019.

[48] Stephen Merity, Caiming Xiong, James Bradbury, and Richard Socher. Pointer sentinel mixture models. 2016.

[49] Volodymyr Mnih, Adria Puigdomenech Badia, Mehdi Mirza, Alex Graves, Timothy Lillicrap, Tim Harley, David Silver, and Koray Kavukcuoglu. Asynchronous methods for deep reinforcement learning. In Maria Florina Balcan and Kilian Q. Weinberger, editors, Proceedings of The 33rd International Conference on Machine Learning, volume 48 of Proceedings ofMachine Learning Research, pages 1928–1937, New York, New York, USA, 20–22 Jun 2016. PMLR.

[50] Sourav Mondal and Marco Ruffini. A min-max fair resource allocation framework for optical x-haul and du/cu in multi-tenant o-rans. In ICC 2022-IEEE International Conference on Communications, pages 3016– 3021. IEEE, 2022.

[51] Abdallah Moussawi. Towards large scale training of autoencoders for collaborative filtering. ArXiv, abs/1809.00999, 2018.

[52] Dritan Nace, Linh Nhat Doan, Olivier Klopfenstein, and Alfred Bashllari. Max-min fairness in multi-commodity flows. Comput. Oper. Res., 35(2):557–573, feb 2008.

[53] Pooria Namyar, Behnaz Arzani, Ryan Beckett, Santiago Segarra, Himanshu Raj, and Srikanth Kandula. Minding the gap between fast heuristics and their optimal counterparts. In Proceedings ofthe 21st ACM Workshop on Hot Topics in Networks, HotNets ’22, page 138–144, 2022.

[54] Pooria Namyar, Behnaz Arzani, Daniel Crankshaw, Daniel S. Berger, Kevin Hsieh, Srikanth Kandula, and Ramesh Govindan. Mitigating the performance impact of network failures in public clouds, 2023.

[55] Deepak Narayanan, Fiodar Kazhamiaka, Firas Abuzaid, Peter Kraft, Akshay Agrawal, Srikanth Kandula, Stephen Boyd, and Matei Zaharia. Solving large-scale granular resource allocation problems efficiently with pop. In Proceedings of the ACM SIGOPS 28th Symposium on Operating Systems Principles, SOSP ’21, page 521–537, New York, NY, USA, 2021. Association for Computing Machinery.

[56] Deepak Narayanan, Keshav Santhanam, Fiodar Kazhamiaka, Amar Phanishayee, and Matei Zaharia. Heterogeneity-Aware cluster scheduling policies for deep learning workloads. In 14th USENIX Symposium on Operating Systems Design and Implementation (OSDI 20), pages 481–498. USENIX Association, November 2020.

[57] Nhan-Tam Nguyen, Trung Thanh Nguyen, and Jörg Rothe. Approximate solutions to max-min fair and proportionally fair allocations of indivisible goods. In Proceedings of the 16th Conference on Autonomous Agents and MultiAgent Systems, pages 262–271, 2017.

[58] Yarin Perry, Felipe Vieira Frujeri, Chaim Hoch, Srikanth Kandula, Ishai Menache, Michael Schapira, and Aviv Tamar. DOTE: Rethinking (predictive) WAN traffic engineering. In 20th USENIX Symposium on Networked Systems Design and Implementation (NSDI 23), pages 1557–1581. USENIX Association, 2023.

[59] Michal Pióro, Gábor Fodor, Pål Nilsson, and Eligijus Kubilinskas. On efficient max-min fair routing algorithms. In Proceedings ofthe Eighth IEEE Symposium on Computers and Communications. ISCC 2003, ISCC’03, page 365, USA, 2003. IEEE Computer Society.

[60] Bozidar Radunovic and Jean-Yves Le Boudec. A unified framework for max-min and min-max fairness with applications. IEEE/ACM Transactions on networking, 15(5):1073–1083, 2007.

[61] Jordi Ros-Giralt and Wei Kang Tsai. A theory of convergence order of maxmin rate allocation and an optimal protocol. In Proceedings IEEE INFOCOM 2001. Conference on Computer Communications. Twentieth Annual Joint Conference of the IEEE Computer and Communications Society (Cat. No. 01CH37213), volume 2, pages 717–726. IEEE, 2001.

[62] Matthew Roughan, Albert Greenberg, Charles Kalmanek, Michael Rumsewicz, Jennifer Yates, and Yin Zhang. Experience in measuring backbone traffic variability: Models, metrics, measurements and meaning. In Proceedings ofthe 2nd ACM SIGCOMM Workshop on Internet Measurment, IMW ’02, page 91–92, New York, NY, USA, 2002. Association for Computing Machinery.

[63] Mark Saroufim. Word-level language modeling using rnn and transformer. https://github.com/pytorch/ examples/tree/main/word\_language\_model, 2020.

[64] Adrian Schad and Marius Pesavento. Max-min fair transmit beamforming for multi-group multicasting. In 2012 International ITG Workshop on Smart Antennas (WSA), pages 115–118. IEEE, 2012.

[65] Rachee Singh, Nikolaj Bjørner, and Umesh Krishnaswamy. Traffic engineering: From isp to cloud wide area networks. In Proceedings of the Symposium on SDN Research, SOSR ’22, page 50–58, 2022.

[66] Rachee Singh, Manya Ghobadi, Klaus-Tycho Foerster, Mark Filer, and Phillipa Gill. Radwan: Rate adaptive wide area network. In Proceedings of the 2018 Conference of the ACM Special Interest Group on Data Communication, SIGCOMM ’18, page 547–560, New York, NY, USA, 2018. Association for Computing Machinery.

[67] Ion Stoica, Scott Shenker, and Hui Zhang. Core-Stateless Fair Queueing: A Scalable Architecture to Approximate Fair Bandwidth Allocations in High Speed Networks. In SIGCOMM, 1998.

[68] Asaf Valadarsky, Michael Schapira, Dafna Shahaf, and Aviv Tamar. Learning to route. In Proceedings of the 16th ACM Workshop on Hot Topics in Networks, HotNets-XVI, page 185–191, New York, NY, USA, 2017. Association for Computing Machinery.

[69] Ashish Vaswani, Noam Shazeer, Niki Parmar, Jakob Uszkoreit, Llion Jones, Aidan N Gomez, Ł ukasz Kaiser, and Illia Polosukhin. Attention is all you need. In I. Guyon, U. Von Luxburg, S. Bengio, H. Wallach, R. Fergus, S. Vishwanathan, and R. Garnett, editors, Advances in Neural Information Processing Systems, volume 30. Curran Associates, Inc., 2017.

[70] Weitao Wang, Masoud Moshref, Yuliang Li, Gautam Kumar, T. S. Eugene Ng, Neal Cardwell, and Nandita Dukkipati. Poseidon: Efficient, robust, and practical datacenter CC via deployable INT. In 20th USENIX Symposium on Networked Systems Design and Implementation (NSDI 23), pages 255–274, Boston, MA, April 2023. USENIX Association.

[71] Yiting Xia, Ying Zhang, Zhizhen Zhong, Guanqing Yan, Chiun Lin Lim, Satyajeet Singh Ahuja, Soshant Bali, Alexander Nikolaidis, Kimia Ghobadi, and Manya Ghobadi. A social network under social distancing: Risk-Driven backbone management during COVID-19 and beyond. In 18th USENIX Symposium on Networked Systems Design and Implementation (NSDI 21), pages 217–231. USENIX Association, April 2021.

[72] Zhiying Xu, Francis Y. Yan, Rachee Singh, Justin T. Chiu, Alexander M. Rush, and Minlan Yu. Teal: Learning-accelerated optimization of wan traffic engineering, 2023.

[73] Jin Y. Yen. Finding the K Shortest Loopless Paths in a Network. Management Science, 17(11):712–716, 1971.

[74] Liangcheng Yu, John Sonchack, and Vincent Liu. Cebinae: Scalable in-network fairness augmentation. In Proceedings of the ACM SIGCOMM 2022 Conference, SIGCOMM ’22, page 219–232, New York, NY, USA, 2022. Association for Computing Machinery.

[75] Zhizhen Zhong, Manya Ghobadi, Alaa Khaddaj, Jonathan Leach, Yiting Xia, and Ying Zhang. Arrow: restoration-aware traffic engineering. In Proceedings of the 2021 ACM SIGCOMM 2021 Conference, pages 560–579, 2021.

[76] Jun-Yan Zhu, Taesung Park, Phillip Isola, and Alexei A. Efros. Unpaired image-to-image translation using cycleconsistent adversarial networks. In 2017 IEEE International Conference on Computer Vision (ICCV), pages 2242–2251, 2017.

![](images/34004b31912f0f2bb318583ccfaedae0be85c651fc261cfd2da7e7f9f006be34.jpg)  
FIGURE A.1: Sorting Network Example.

## A Max-min fair allocation optimization

Soroush offers a range of general algorithms that can solve any max-min fair resource allocation problem expressed using the model described in §2.1. In this section, we present the formulation behind this model. Table A.1 describes all the notations, their meanings, and their mappings to WAN Traffic Engineering (WAN-TE) and Cluster Scheduling (CS).

Feasible Allocation. Given a set of demands and a set of paths over a group of resources, an allocation is feasible if it satisfies demand and capacity constraints. We define the feasible allocation as:

$$
\begin{array}{c} \begin{array} { l l } { { \displaystyle { \mathrm { F e a s i b l e A l o c } ( \mathcal { E } , \mathcal { D } , \mathcal { P } , \mathcal { Q } , \mathcal { R } ) \overset { \leq } { = } \left\{ \mathbf { f } \ | \ \right.} } & { { ( \mathsf { S } ) } } \\ { { \displaystyle f _ { k } = \sum _ { p \in \mathcal { P } _ { k } } q _ { k } ^ { p } f _ { k } ^ { p } , } } & { { \forall k \in \mathcal { D } ( \mathrm { a l l o c a t i o n \ f o r \ d e m a n d } \ k ) } } \\ { { \displaystyle \sum _ { p \in \mathcal { P } _ { k } } f _ { k } ^ { p } \leq d _ { k } , } } & { { \forall k \in \mathcal { D } ( \mathrm { a l l o c a t i o n \ b e l o w \ v o l u m e } ) } } \\ { { \displaystyle \sum _ { k , p \mid p \in \mathcal { P } _ { k } , \mathcal { C } \in \mathcal { P } _ { k } } r _ { k } ^ { e } f _ { k } ^ { p } \leq C _ { e } \ ~ } } & { { \forall e \in \mathcal { E } ( \mathrm { a l l o c a t i o n \ b e l o w \ c a p a c i t y } ) } } \\ { { \displaystyle f _ { k } ^ { p } \geq 0 ~ } } & { { \forall p \in \mathcal { P } _ { k } , k \in \mathcal { D } ( \mathrm { n o n \mathrm { - r e g a t i v e \ a l l o c a i t o n } } ) } \end{array}  } } \end{array}
$$

Max-Min Fairness. Among all the feasible allocations, the optimal max-min fair solution seeks:

$$
\begin{array} { r l r } { \mathrm { O p t F a i r } ( \mathcal { E } , \mathcal { D } , \mathcal { P } , \mathcal { Q } , \mathcal { R } ) } & { \triangleq } & { \mathrm { a r g m a x } \quad \mathrm { \mathrm { ~ f a i r } } ( \mathbf { f } / \mathbf { w } ) \quad \mathrm { ~ \Lambda } ( 6 ) } \\ & { } & { \mathrm { s . t . } \quad \mathbf { f } \in \mathsf { F e a s i b } | \mathrm { e A } | | \mathrm { o c } ( \mathcal { E } , \mathcal { D } , \mathcal { P } , \mathcal { Q } , \mathcal { R } ) } \end{array}
$$

where the function fair(x) encodes the max-min fairness objective. To our knowledge, prior works do not present a closed form of this function. In §B, we introduce two potential candidates (one exact and one that converges in the limit).

## B Closed-form max-min fair objective

We present two closed form representations of the max-min fair objective: one exact, and one that converges to the maxmin fair objective in the limit. The exact form is the following:

$$
\mathrm { f a i r } ( \mathbf { f } ) = \underset { \mathbf { f } } { \arg \operatorname* { m a x } } \bigcup _ { \{ \mathcal { F } _ { A } | \mathcal { F } _ { A } \subseteq \mathbf { f } \} } \operatorname* { m i n } ( \{ f _ { k } \mid f _ { k } \in \mathcal { F } _ { A } \} )\tag{7}
$$

Intuitively, this is a collection of maximization problems, where each maximizes the smallest flow in a given subset of f (a total of $\mathbf { \partial } \cdot _ { 2 } | \mathbf { f } |$ maximizations). We next prove that this objective, in the instance that f are bounded, results in maxmin fair allocations.

Proof. Without loss of generality, we assume if $\dot { \textit { i } } < j$ then $f _ { i } \leq f _ { j }$ for all $f _ { i } , f _ { j } \in { \bf f }$

Suppose the theorem is not true: there exists an allocation $\mathbf { f } ^ { * }$ which is optimum as measured by the objective in 7 but is not max-min fair. Three scenarios might have caused this;

Case 1. A flow i exists with unbounded $f _ { i } ^ { * }$ , which can not be true as we assume all the flows are bounded.

Case 2. A flow i exists that we can improve its rate without hurting other flows with $\leq$ rate. One of the constraints in Eqn. 7 is to maximize $f _ { i }$ as a result such i can not exist.

Case 3. Two flows i and j exist $( i < j )$ with optimal maxmin fair rates of ${ \hat { f } } _ { i }$ and ${ \hat { f } } _ { \hat { \jmath } }$ such that $\hat { f } _ { j } < f _ { i } ^ { * }$ and $f _ { i } ^ { * } < \hat { f } _ { i }$ . This means that in the solution from Eqn. 7, flow $j$ is receiving more than its share and is hurting flow i. This also can not happen since it violates one of the constraints in Eqn. 7 that maximizes the minimum of i and $j .$ (Note that this holds even if ${ \hat { f } } _ { i } = { \hat { f } } _ { j }$ since maximizing the minimum of these two ensures they get equal rates.)

As a result, each flow is guaranteed to be bounded, achieve its maximum possible rate, and can not hurt any other flow with less than or equal rate. This is the definition of max-min fairness $( \mathbf { f } ^ { * }$ is max-min fair). □

An alternate closed form representation of max-min fair is the following:

$$
\mathrm { f a i r } ( \mathbf { f } ) = \arg \operatorname* { m a x } _ { \mathbf { f } } \sum _ { i } \epsilon ^ { \sum _ { j \neq i } \mathbb { I } ( f _ { i } \leq f _ { j } ) } f _ { i }\tag{8}
$$

We can prove this converges to the max-min fair rate allocations as $\epsilon \to 0$ similar to the proof of Theorem 1.

## C SWAN as a sequence of LPs

The original formulation of the $b ^ { \mathrm { u } }$ iteration of SWAN [30] is the following:

$$
\mathsf { S W A N M a x M i n } _ { b } ( { \mathcal E } , { \mathcal D } , { \mathcal P } ) \ \triangleq \quad \mathrm { a r g m a x } \sum _ { k \in { \mathcal D } } f _ { k b }\tag{9}
$$

$$
\begin{array} { r l r l } { \mathrm { s . t . ~ } } & { f _ { k b } \leq U \alpha ^ { b - 1 } , } & & { \forall k \in \mathcal { D } } \\ & { f _ { k b } \ \left\{ \begin{array} { l l } { = f _ { k ( b - 1 ) } } & { \mathrm { i f ~ } f _ { k ( b - 1 ) } < U \alpha ^ { b - 2 } } \\ { \geq f _ { k ( b - 1 ) } } & { \mathrm { o t h e r w i s e } } \end{array} \right. , } & & { \forall b > 1 } \\ & { ( \mathbf { f } _ { 1 } , \ldots , \mathbf { f } _ { b - 1 } ) \in \mathsf { S W A N M a x M i n } _ { b - 1 } , } \\ & { \mathbf { f } \in \mathsf { F e a s i b l e A l l o c } ( \mathcal { E } , \mathcal { D } , \mathcal { P } ) . } \end{array}
$$

where $f _ { k b }$ is the total allocated rate to demand k up to iteration b.

<table><tr><td>Term</td><td>Meaning</td><td>CS</td><td>WAN-TE</td></tr><tr><td> $\mathbf { w }$ </td><td>inverse of coefficient vector in the objective of fair(.) where  $w _ { k }$  indicates the weight for the k-th demand and encodes the desired proportional max-min fair allocations.</td><td>priority of job k (In [56] = user specified prior- ity × effective average throughput / number of workers)</td><td>priority of different services (e.g., search and ads)</td></tr><tr><td> $q _ { k } ^ { p }$ </td><td>the utility obtained by demand k when assigned 1 unit on path p.</td><td>progress rate of the k-th job when assigned 1 unit on server p</td><td>=1</td></tr><tr><td> $r _ { k } ^ { e }$ </td><td>capacity consumed on resource e (i.e., link or GPU) when allocating 1 unit to demand k</td><td>capacity consumed by job k from resource e (CPU, GPU or memory)</td><td>=1</td></tr><tr><td> $c _ { e }$ </td><td>capacity of resource  ${ \mathfrak { s } } \in { \mathcal { E } }$ </td><td>capacity of CPU, GPU or any other resources on a server</td><td>capacity of link e</td></tr><tr><td> $d _ { k }$ </td><td>the resource requested by the k-th demand</td><td>job  $k ^ { * } s$  requested duration of time (= 1 in [56]]</td><td>flow k&#x27;s requested rate</td></tr><tr><td> $f _ { k } , f _ { k } ^ { p }$ </td><td> $f _ { k }$  : demand  $k ^ { * } s$  total utility  $\overset { \cdot } { f _ { k } ^ { p } }$  : demand k&#x27;s obtained allocation from path p</td><td>fk : job k’s total progress rate  $f _ { k } ^ { p } { : }$  fraction of time server p is assigned to job</td><td> $f _ { k } { \mathrm { : } }$  flow k&#x27;s total rate  $f _ { k } ^ { p } { : }$  flow k&#x27;s rate on path p</td></tr></table>

TABLE A.1: Additional notation for the general multi-resource max-min fair formulation in $\ S \operatorname { A } .$

## D Proofs of results for AdaptiveWaterfiller

We present the proofs of the various results mentioned in §3.2 for Adaptive Waterfiller.

## D.1 Proof of Theorem 3

If we denote by $\mathbf f ( \theta )$ , the solution of solving the weighted waterfilling sub-flow problem with weights $\theta = \{ \theta _ { k } ^ { p } \}$ , then convergence implies that

$$
\theta _ { k } ^ { p } = \frac { f _ { k } ^ { p } ( \theta ) } { f _ { k } ( \theta ) } ,\tag{10}
$$

so that $\theta _ { k } ^ { p } ( t + 1 ) = \theta _ { k } ^ { p } ( t )$ for all $p , k .$ . From the definition of single-path weighted waterfilling, it must be that if $f _ { k } ^ { p }$ is bottlenecked at link l, then $\frac { f _ { k } ^ { p } } { \theta _ { k } ^ { p } } \geq \frac { f _ { j } ^ { \hat { p } } } { \theta _ { j } ^ { \hat { p } } }$ for all non-zero $f _ { j } ^ { \hat { p } }$ going through that link. Using Eqn. 10 to replace the weights in this inequality, it immediately follows that $f _ { k } \geq f _ { j }$ . Since this must hold for every j such that there exists a non-zero subflow $f _ { j } ^ { \hat { p } }$ going through link l, it must be that f is bandwidthbottlenecked (see definition before Theorem 3).

## D.2 Other results

In the discussion after Theorem 3, two results are stated without proof: the max-min fair rate allocation is bandwidthbottlenecked and the adaptive waterfiller converges when it finds a bandwidth-bottlenecked rate allocation. Here, we provide their proofs in the form of the two following lemmas:

Lemma 1. If f is a max-min fair rate allocation then it must be bandwidth-bottlenecked.

Proof. Suppose that this is not true and a max-min rate allocation is not bandwidth-bottlenecked. This must mean that for some subflow $f _ { k } ^ { p }$ bottlenecked on link l, there is another nonzero subflow $f _ { j } ^ { \hat { p } }$ going through that link and $f _ { j } > f _ { k }$ . This implies that we can increase the subflow $f _ { k } ^ { p }$ at the expense of $f _ { j } ^ { \hat { p } }$ . Ultimately, this increases the allocation of $f _ { k }$ without reducing the allocation of any other equal or smaller allocation (only reducing the allocation of $f _ { j }$ , which was larger to start with). We arrived at a contradiction since this violates the definition of max-min fair allocation. □

Lemma 2. Every bandwidth-bottlenecked rate allocation f is afixed point ofthe adaptive waterfiller algorithm.

Proof. Assume that f is bandwidth-bottlenecked and we use these flows (and subflows) to construct weights $\theta _ { k } ^ { p } = f _ { k } ^ { p } / f _ { k }$ Let us denote by <sup>˜</sup>f the solution of solving the weighted waterfilling with those weights. We want to show that $\mathbf { f } = \tilde { \mathbf { f } }$ . Notice that the following must hold for a subflow $f _ { k } ^ { p }$ bottlenecked at link l:

$$
\frac { f _ { k } ^ { p } } { \theta _ { k } ^ { p } } = \frac { f _ { k } ^ { p } } { f _ { k } ^ { p } } f _ { k } = f _ { k } \ge f _ { j } = f _ { j } \frac { f _ { j } ^ { \hat { p } } } { f _ { j } ^ { \hat { p } } } = \frac { f _ { j } ^ { \hat { p } } } { \theta _ { j } ^ { \hat { p } } } ,\tag{11}
$$

where the inequality follows from the definition of bandwidth bottleneck (prior to Theorem 3) and the equality after that one assumes that $f _ { j } ^ { \hat { p } }$ is a non-zero subflow also going through link l. Hence, we have established that for every $f _ { k } ^ { p }$ bottlenecked at link l, it must hold that $\frac { f _ { k } ^ { p } } { \theta _ { k } ^ { p } } \geq \frac { f _ { j } ^ { \hat { p } } } { \theta _ { j } ^ { \hat { p } } }$ for all non-zero flows $f _ { j } ^ { \hat { p } }$ going through that link. This implies that f is a solution to the weighted waterfilling problem. However, we denoted by <sup>˜</sup>f the solution to this problem. From uniqueness of the weighted waterfilling solution, it must be that f = <sup>˜</sup>f. □

## E Equi-depth binner formulation

In this section, we present two variants of Equi-depth binner — one where boundaries are elastic but the demands get allocation from exactly one bin, and the other where the bin boundaries are fixed but the demands are allowed to get allocation from multiple bins.

Equi-depth binner with elastic bin boundaries. In this variant, we use the output of AdaptiveWaterfiller to sort demands by their estimated max-min fair rates. We then divide the demands from smallest to largest into equal-sized bins $( D _ { b } ) .$ each assigned to one specific bin. The order of bins is maintained using bin boundaries $\ell _ { b } ,$ which are determined by the optimization. During the allocation process, we prioritize bins with smaller demands, following a similar linearization technique described in §3.1:

ElasticBoundaryEquiBinning $( \mathcal { E } , \mathcal { D } , \mathcal { P } ) \overset { \Delta } { = }$

$$
\begin{array} { r l r } {  { \arg \operatorname* { m a x } _ { \mathbf { f } , \boldsymbol { \ell } } \sum _ { \mathrm { i } \in \mathcal { D } _ { b } } \sum _ { b \in \mathcal { D } _ { b } } \epsilon ^ { b - 1 } f _ { k } } } \\ { \mathrm { s . t . } \quad } & { } & { f _ { k } < \ell _ { b } + s _ { b } , \qquad \forall b < N _ { \beta } , \forall k \in \mathcal { D } _ { b } } \\ & { } & { f _ { k } \geq \ell _ { b - 1 } , \qquad \forall b > 1 , \forall k \in \mathcal { D } _ { b } } \\ & { } & { \ell _ { b } \geq 0 , \qquad \forall b } \\ & { } & { \mathbf { f } \in \mathrm { F e a s i b l e A l l o c } ( \boldsymbol { \mathcal { E } } , \mathcal { D } , \mathcal { P } ) . } \end{array}\tag{12}
$$

where $N _ { \beta }$ is the number of bins, $D _ { b }$ denotes the set of demands in bin $b , \ell _ { b }$ shows the boundary of bin b (determined by the optimization), and $s _ { b }$ is the slack in quantization boundary of bin b (input to the optimization).

Equi-depth binner with multi-bin allocations. In this variant, we use the output of AdaptiveWaterfiller to compute the bin boundaries $\ell _ { b }$ that result in roughly the same number of demands per bin. Then, we reuse the Geometric Binner’s formulation from Eqn. 4 but with the estimated bin boundaries instead of geometrically increasing sizes:

MultiBinEquiBinning $( \mathcal { E } , \mathcal { D } , \mathcal { P } , \{ \ell _ { b } \} ) \ \triangleq$

$$
\begin{array} { r l r } {  { \operatorname * { a r g m a x } _ { \mathbf { f } } \sum _ { k \in \mathcal { D } } \sum _ { \mathrm { b i n s } ~ b } \epsilon ^ { b - 1 } f _ { k b } } } \\ { \mathrm { s . t . } \quad } & { f _ { k } = \sum _ { \mathrm { b i n s } ~ b } f _ { k b } , } & { \forall k \in \mathcal { D } } \\ & { f _ { k 1 } \leq \ell _ { 1 } , } & { \forall k \in \mathcal { D } } \\ & { f _ { k b } \leq \ell _ { b } - \ell _ { b - 1 } , } & { \forall k > 1 , \forall k \in \mathcal { D } } \\ & { f _ { k b } \leq \ell _ { b } \mathrm { s i b } \vert \mathrm { e A l l o c } ( \mathcal { E } , \mathcal { D } , \mathcal { P } ) . } & \end{array}\tag{13}
$$

## F Expected Run-time Benefit of GB and EB

Solving a linear program (with #constraints = Ω(#variables) – holds for resource allocation problems such as TE and CS) has worst-case time complexity of $O ( \nu ^ { a } )$ where $a \approx 2 . 3 7 3 [ 1 5 ]$ and ν is the number of variables in the optimization.

One can argue that simply solving a single optimization (as in the case of EB and GB) does not guarantee lower run-times compared to solving multiple optimizations (e.g., SWAN). Solving multiple optimizations adds a multiplicative term to the time complexity. However, a naive single-shot optimization may use too many additional variables and ends up being slower. In this part, we theoretically analyze the expected run-time benefit of GB and EB. We show that the speed up of Soroush’s optimization-based methods is due to their carefully designed approaches that only require a small number of additional variables compared to each optimization in the multi-shot variant.

SWAN uses 1 variable per demand per path to demonstrate the allocation from an specific path $( \nu = P K$ where $P$ is the number of paths and $K$ is the number of demands). Therefore, if SWAN needs $N _ { \beta } ^ { S }$ iterations, its worst-case complexity is $O ( N _ { \beta } ^ { S } P ^ { a } K ^ { a } )$

GB needs 1 extra variable per demand per bin to measure the allocation from each bin $( \nu = ( N _ { \beta } ^ { G } + P ) K$ – note that the number of bins in GB $( N _ { \beta } ^ { G } )$ is the same as the number of iterations in SWAN $( N _ { \beta } ^ { S } ) )$ . This leads to a worst-case complexity of $O ( ( N _ { \beta } ^ { G } + P ) ^ { a } K ^ { a } )$ . Compared to SWAN, the run-time saving of GB is proportional to $N _ { \beta } \left[ 1 + \frac { N _ { \beta } } { P } \right] ^ { - a }$ . For $P = 1 6$ paths and $N _ { \beta } = 8$ bins, we expect GB to be $\sim 3 . 0 6 \times$ faster.

Our analysis of GB is only valid when the number of bins is small. When there are many bins, GB’s allocation may have too many zero variables. For example, if we have 128 bins, and a demand only needs allocation from the first bin, the remaining 127 bin variables will be zero. Existing solvers such as Gurobi [27] exploit this sparsity to improve their runtime.

$\mathbf { E B } ^ { 1 5 }$ only uses 1 extra variable per bin to show the bin boundaries $( \nu \doteq N _ { \beta } ^ { E } + P K )$ . Therefore, its worst-case complexity is $O ( ( N _ { \beta } ^ { E } + P K ) ^ { a } )$ . Compared to SWAN, EB has a run-time saving proportional to $N _ { \beta } ^ { S } \big [ 1 + \frac { N _ { \beta } ^ { E } } { P K } \big ] ^ { - a }$ . Since the number of demands is usually substantially larger than the number of bins $N _ { \beta } ^ { E }$ , we can approximate the run-time saving by $N _ { \beta } ^ { S }$ For $N _ { \beta } ^ { S } = 8$ , we expect EB to be $\sim 8 \times$ faster.

Although theoretical analysis can help us understand the speedup of Soroush, solvers can typically perform better than their worst-case and can take advantage of the structure of the optimization $( e . g .$ , sparsity). In $\ S 4 .$ , we empirically show that the speedup of GB compared to SWAN is larger than what our theoretical analysis predicted. In fact, it is even faster than EB. Similarly, we found that the speed up of EB compared to SWAN is only slightly less than the theoretical analysis.

## G Extended Evaluation

In this section, we provide both additional experiment details as well as an extended evaluation of Soroush.

<table><tr><td>Model</td><td>Task</td><td>App/Dataset</td><td>#Batch sizes</td></tr><tr><td>ResNet-18 [29,41]</td><td>Image Classification</td><td>CIFAR-10 [40]</td><td>16, 32, 64, 128,256</td></tr><tr><td>ResNet-50 [2,29]</td><td>Image Classification</td><td>ImageNet [18]</td><td>16,32, 64, 128</td></tr><tr><td>CycleGAN [44,76]</td><td>Image-to-Image Translation</td><td>monet2photo [76]</td><td>1</td></tr><tr><td>LSTM [63]</td><td>Language Modeling</td><td>Wikitext2 [48]</td><td>5, 10, 20, 40,80</td></tr><tr><td>Transformer [31,69]</td><td>Language Translation</td><td>Multi30k [20] (de-en)</td><td>16, 32, 64, 128,256</td></tr><tr><td>A3C [26,49]</td><td>Deep RL</td><td>Pong</td><td>4 512, 1024,</td></tr><tr><td>Autoencoder [51]</td><td>Recommendation</td><td>ML-20M [28]</td><td>2048, 4096, 8192</td></tr></table>

TABLE A.2: Type ofjobs used for the evaluation of Soroush. We use Gavel’s job generator [56].

## G.1 Tuning benchmarks for performance

• We warm start SWAN’s and Danna’s optimizations for iterations > 1 to reduce the run-times. We further tune Gurobi’s solver parameters using 5% of the traffic demands to achieve the best run-time.

• Our Danna’s implementation is that of Figure 2 in [17] (i.e., binary and linear search): we found this algorithm is faster than the other proposed by the same work (i.e., binary then linear search in Figure 4) as it can find and eliminate more demand-constrained flows.

• Our modified K-waterfilling algorithm uses K=1 which is the fastest and most parallelizable version of the Kwaterfilling [36].

• For cluster scheduling (CS), we changed Soroush’s implementation to use CVXPY [19] to match Gavel’s implementation and ensure fair run-time comparisons.

## G.2 Evaluation on CS

Experiment details. We consider 3 different types of GPUs (V100, P100, K80) and base the number of GPUs on the number of jobs. We randomly select jobs from a set of 26 different job types available in Gavel (see Table A.2). Each job has a specific priority and requires a certain number of workers. We determine the number of workers by randomly sampling from the distribution obtained from the Microsoft public trace [3] – 70% of jobs need a single worker, 25% need between 2 and 4, and the remaining 5% need 8. We also sample job priorities uniformly from {1, 2, 4, 8}. To compute the weights in the weighted max-min fair objective, we use the job throughput estimations from Gavel.

Results. In Fig. A.2, we compare Soroush to two variants of Gavel (with and without waterfilling) in 40 different scenarios. The number of competing jobs in each scenario is selected from the set {1024,2048,4096,8192} – 10 scenarios from each. Following Gavel, we set the number of each type of GPU to one-fourth of the total number of jobs and generate each job using the methodology explained above.

![](images/e0bf42186615fb39c3110876be0c34224afdc4c824cc88031a5667bcbaa2bd5c.jpg)  
(a) Fairness vs Speed up.

![](images/4b5e92efe7fd3b5a3a0f1d6f4a8d8e5e7d862b728d2d87f1b8d850ed3c708463.jpg)  
(b) Efficiency (total effective rate)  
FIGURE A.2: Soroush empirically Pareto-dominates Gavel. These results are on 40 different scenarios with varying number of jobs and GPUs.

The results are in line with our observations from WAN-TE; (a) Gavel with waterfilling is an optimal max-min fair algorithm, but it is more than 20× slower than other methods, (b) Gavel is ∼ 100× faster than the Gavel w waterfilling but at the cost of ∼ 40% drop in fairness and ∼ 15% drop in efficiency, and (c) Soroush’s algorithms empirically Paretodominate both Gavel and Gavel w waterfilling.

We also observe that GB is slower than the rest of the methods except (Gavel with waterfilling), but it provides worstcase per-demand fairness guarantees.

## G.3 Evaluation of POP

POP [55] is a decomposition technique used to scale granular resource allocations. It involves dividing demands uniformly at random into partitions, assigning an equal share of each resource to each partition, and then, solving the resource allocation for each partition in parallel. This procedure is called resource splitting.

For large demands, POP incorporates an additional method called client splitting, where demands are divided among multiple partitions. [55] recommends using client splitting for Poission traffic distribution, as this can improve resource utilization. However, it is unnecessary for the other distributions such as Gravity.

POP focuses on objectives such as maximizing utilization or maximizing the minimum allocation, a different objective than max-min fairness. To assess the impact of POP on maxmin fairness, we adapt POP to work with both Soroush and SWAN; We use the same procedure for partitioning the problem (resource splitting and client splitting as needed). We then allocate resources in each partition using a max-min fair solver such as SWAN or Soroush.

![](images/58a53eca44cd50870b4bdcaaf746842bec1c83c4f3d9768f4c76ca7f056df916.jpg)

(a) Impact of the number of bins on the fairness  
![](images/f824d97298d23cb8459bde75a6fccfb8037bc08a3734cec10928f18e4310be42.jpg)  
(b) Impact of the number of bins on the efficiency  
FIGURE A.3: Impact of number of bins on fairness and efficiency of GB and EB. These results are on the Cogentco topology and Poisson traffic distribution (scale factor = 64).

![](images/4b9b77db77f1c11f000f53ab9653d7edc22ac71ef4492e15803973caf2b68797.jpg)

![](images/aecc0c786264d5dfc3918c55c0fcbecdcb77098184d07cf24dc7a1b5b765ff8d.jpg)  
FIGURE A.4: Impact of number of paths in TE. These results are on the Cogentco topology and Poisson Traffic distribution (scale factor = 64).

Theoretical Guarantee. POP results in losing all the theoretical guarantees (α-approximation for Soroush and SWAN). In fact, [53] shows a substantial worst-case optimality gap for POP. However, Soroush is faster than SWAN because of its single optimization reformulation, while maintaining the same theoretical guarantees.

Empirical Evaluation. In Fig. A.6, we evaluate the performance of POP when applied to Soroush (specifically, GB) and SWAN for two different topologies, two load factors and two traffic distributions.

We find that the performance of POP depends on the traffic distribution whereas Soroush maintains the same level of fairness in all cases while being up to 15× faster than SWAN. For distributions with granular demands such as Gravity, POP speeds up both SWAN and Soroush with only a minor drop in fairness. However, using POP causes significant fairness degradation – more than 10% to match the run-time of Soroush– for traffic distributions such as Poisson that are not granular and require client splitting to avoid resource underutilization. This unfairness is a result of per-partition max-min fairness in POP, which differs from global max-min fairness in Soroush or SWAN.

![](images/bc149b20b85ad9c2913a0bfd468f317b17d9f8e5f3670cd5c5666cbad37ca5c8.jpg)  
FIGURE A.5: Example of imbalanced bins in GB for the TE usecase.

We also observe that applying POP to Soroush results in the same fairness level as SWAN for the same number of partitions. In each partition, Soroush is guaranteed to produce an allocation similar to SWAN (see §3.1), and therefore, the aggregated allocation is guaranteed to be the same. Since Soroush is faster in each partition, the overall run-time of Soroush + POP is substantially lower.

![](images/5e6ba93b4e4b7d09a0baddb761aed81606d22600991c8cf5be44e9f827afed07.jpg)  
run time (s)  
(a) Topo: Cogentco, Traffic: Poisson, Scale factor=16, w client splitting

![](images/a37aa76a649dc7ee2c73ad13352830dc788f7ede380b9ea3b974d7a15900ecc1.jpg)  
run time (s)

![](images/19b11da9c3328cc5672348f8ef625df226718a48ed1f4974ed4f5ec10266be42.jpg)  
run time (s)  
(c) Topo: Cogentco, Traffic: Gravity, Scale factor=16, no client splitting

(b) Topo: Cogentco, Traffic: Poisson, Scale factor=64, w client splitting  
![](images/324919d9c3ab456ed56c214a3dcb329709598dcbc30136d01473bde2621861e2.jpg)

![](images/30f6f6395cbe07fc1f76a95b0f96017a2f74a8ac154465aab69debc5721f7e92.jpg)  
(e) Topo: GtsCe, Traffic: Poisson, Scale factor=16, with client splitting

(d) Topo: Cogentco, Traffic: Gravity, Scale factor=64, no client splitting  
![](images/dbbeeb6b24f5a9161fe4e5488164992f559aa794ecce83001291cf828916a8ac.jpg)

![](images/daab10559ccf77bc4f19494485f9a93f92ed841412d575dbb9a2820e85281128.jpg)  
run time (s)

(f) Topo: GtsCe, Traffic: Poisson, Scale factor=64, with client splitting  
![](images/12f6f719324247ddff84bb391c6c3e4f6383c700299b2fd94532e8209cf11000.jpg)  
(g) Topo: GtsCe, Traffic: Gravity, Scale factor=16, no client splitting  
(h) Topo: GtsCe, Traffic: Gravity, Scale factor=64, no client splitting

FIGURE A.6: Impact of POP [55]. POP is not designed for max-min fair allocation and can cause drop in fairness depending on the traffic distribution (both on Soroush and SWAN). In contrast, Soroush achieves lower runtime compared to SWAN while maintaining the same level of fairness and theoretical guarantees. The figure reports the average over 3 randomly generated demands. "X" indicates that POP is not used, and the "Numbers" represent the number of POP partitions.