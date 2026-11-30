の

USENIX

THE ADVANCED COMPUTING SYSTEMS ASSOCIATION

# Uber’s Failover Architecture: Reconciling Reliability and Efficiency in Hyperscale Microservice Infrastructure

Mayank Bansal, Milind Chabbi, Kenneth Bøgh, Srikanth Prodduturi, Kevin Xu,   
Amit Kumar, David Bell, Ranjib Dey, Yufei Ren, Sachin Sharma, Juan Marcano, Shriniket Kale, and Subhav Pradhan, Uber Technologies; Ivan Beschastnikh, University of British Columbia; Miguel Covarrubias, Chien-Chih Liao, Sandeep Koushik Sheshadri, Wen Luo, Kai Song, Ashish Samant, Sahil Rihan, Nimish Sheth, Albert Greenberg, and Uday Kiran Medisetty, Uber Technologies

https://www.usenix.org/conference/nsdi26/presentation/bansal

This paper is included in the Proceedings of the 23rd USENIX Symposium on Networked Systems Design and Implementation.

May 4–6, 2026 • Renton, WA, USA

ISBN 978-1-939133-54-0

Open access to the Proceedings of the 23rd USENIX Symposium on Networked Systems Design and Implementation is sponsored by

# Uber’s Failover Architecture: Reconciling Reliability and Efficiency in Hyperscale Microservice Infrastructure

Mayank Bansal, Milind Chabbi, Kenneth Bøgh, Srikanth Prodduturi, Kevin Xu, Amit Kumar, David Bell, Ranjib Dey, Yufei Ren, Sachin Sharma, Juan Marcano, Shriniket Kale, Subhav Pradhan, Ivan Beschastnikh<sup>†</sup>, Miguel Covarrubias, Chien-Chih Liao, Sandeep Koushik Sheshadri, Wen Luo, Kai Song, Ashish Samant, Sahil Rihan, Nimish Sheth, Albert Greenberg, Uday Kiran Medisetty Uber Technologies <sup>†</sup>University of British Columbia

{mabansal, milind, bgh, sproddut, kevinxu, amitkr, dastbe, ranjib, yufeir, sachins}@uber.com {marcano, skale, subhav, miguel.covarrubias, ccliao, sandeep.sheshadri}@uber.com {wenl, kaisong, asamant, rihan, nimish, albert.greenberg, udaym}@uber.com, <sup>†</sup>bestchai@cs.ubc.ca

## Abstract

Operating a global, real-time platform at Uber’s scale requires infrastructure that is both resilient and cost-efficient. Historically, reliability was ensured through a costly 2× capacity model—each service provisioned to handle global traffic independently across two regions—leaving half the fleet idle. We present Uber’s Failover Architecture (UFA), which replaces the uniform 2× model with a differentiated architecture aligned to business criticality. Critical services retain failover guarantees, while non-critical services opportunistically use failover buffer capacity reserved for critical services during steady state. During rare “full-peak” failovers, non-critical services are selectively preempted and rapidly restored, with differentiated Service-Level Agreements (SLAs) using on-demand capacity. Automated safeguards, including dependency analysis and regression gates, ensure critical services continue to function even while non-critical services are unavailable. The quantitative impact is significant: UFA reduces steady-state provisioning from 2× to 1.3×, raising utilization from ∼20% to ∼30% while sustaining 99.97% availability. To date, UFA has hardened over 4,000 unsafe dependencies, eliminated over one million CPU cores from a baseline of about four million cores.

## 1 Introduction

At hyperscale, distributed systems face a persistent tension between reliability and cost of capacity [9, 54]. For Uber, where millions of earners rely on the platform for their livelihood and hundreds of millions depend on it for mobility and delivery services, reliability has always been paramount—even at the expense of significant redundancy in compute resources to ensure failure safety. For years, Uber operated with a dualregion active-active model [6, 10], where each region could absorb 100% of global traffic during a regional failure. While robust, this design effectively doubled our steady-state capacity requirements.

Compounding the issue, our reliability strategy was homogeneous: every service, from critical trip-matching to developer testing workloads, was provisioned with the same SLAs. This uniformity simplified software design, development and operations but imposed significant and unnecessary costs. The impetus for change came from a data-driven analysis of four years of failover events, which revealed a striking insight: catastrophic, full-peak failovers, the very events justifying the 2× model, were exceedingly rare, occurring less than 20 hours per year on average. This finding provided a principled justification for abandoning our rigid, “one-size-fits-all” model and designing a more cost-effective architecture for handling failures.

Capitalizing on this insight, however, has been a formidable undertaking. The primary challenge lay in the structural complexity of our microservices. A mesh of over 6,000 microservices deployed in over 16,000 environments had evolved with a tangled dependency graph [29, 65]. Critical, user-facing services had developed unsafe, “fail-close” dependencies on non-critical services, meaning the failure or absence of a noncritical service could cascade upwards and trigger a core business outage. Some of this behavior was accidental, but some was because of a general practice of propagating downstream RPC failures up to their callers. Furthermore, our platform lacked native mechanisms to safely differentiate workloads. Ensuring high availability of any service required the same level of availability for the transitive closure of its dependencies, irrespective of their business-criticality. As a result, all services were over-provisioned for failover. These technical hurdles were magnified by a decentralized engineering culture, where hundreds of teams deploy services independently, making any top-down architectural change a massive socio-technical challenge.

To overcome these obstacles, we developed Uber’s Failover Architecture (UFA). A key feature of UFA is a differentiated, business-aligned availability model that replaces uniform SLA with tiered SLAs. Under UFA, only the most critical services retain instantaneous failover guarantees by maintaining a standby failover buffer. These buffers, however, are not sitting idle. A second key feature is an architecture for intelligent capacity oversubscription, where non-critical services are opportunistically scheduled onto the unused failover buffers of critical services. During a rare peak regional failover, these less critical services are quickly but preferentially preempted from the failover buffers to make room for critical services. The evicted, non-critical services are then rapidly restored within a strict but differentiated Recovery Time Objective (RTO) by provisioning them into elastic cloud capacity and/or by evicting batch jobs that can tolerate higher downtime.

This paper details the journey of UFA, from its data-driven inception to its architectural design, phased implementation, and measured impact. In summary, the key contributions of this work are:

• Real data on hyperscale microservice compute infrastructure at Uber.

• An architecture for intelligent failure management via oversubscription and workload shedding: A novel architecture where non-critical workloads, during non-failure situations, run within idle failover buffer capacity designated for critical services, coupled with an automated system to shed and restore these workloads.

• A multi-layered safety and regression prevention strategy: A suite of analysis tools and an automated regression detection system in the CI/CD pipeline to proactively detect and prevent unsafe “fail-close” dependencies.

• Large-scale deployment and evaluation on a production system of over 6,000 microservices: UFA eliminated about one million CPU cores out of a baseline of about four million CPU cores, demonstrating a significant increase in resource utilization from ∼20% to ∼30%. We also present a series of operational lessons learned.

## 2 Background and Terminology

Uber’s platform is built on a dual-region active-active mi-This archi croservice architecture depicted in Figure 1. Understandingcurrent inf the scale, complexity, and inherent inefficiencies of this architecture is essential context for UFA.

Uber’s microservices are deployed in two regions, or geographically distributed data centers. Each region comprises multiple zones spread both on-premise (capital expenses model) and in the cloud (operating expenses model). Each region comprises stateless and stateful services.

During normal operations (steady state), each city’s traffic is routed to exactly one region. However, every microservice is provisioned with enough compute resources (CPU, memory, and disk) to be able to handle a regional failover, i.e., when one region becomes unavailable due to issues such as software faults, hardware problems, or large-scale infrastruc ture disruptions, while the other region continues to operate, absorbing extra traffic. Since a failure is to be expected at any time, each region is provisioned with twice the peak expected capacity. A failure is treated as peak if the number of users on a trip is more than 85% of the weekly peak; non-peak otherwise. A failure is consideredfull if more than 50% of the cities fail over; partial otherwise. A full-peak failover happens when both conditions are true.

![](images/b28b66334207f835acdc8e945a2626eb10952856fffef2b8e70c9e62e06a49d9.jpg)

Figure 1: Legacy architecture (pre-UFA).
<table><tr><td>Tier</td><td>Description</td><td>Baseline # CPUs</td></tr><tr><td>TO</td><td>Infrastructure and critical applications</td><td>201K</td></tr><tr><td>T1</td><td>Critical trip flow</td><td>3.03M</td></tr><tr><td>T2</td><td>Business critical applications</td><td>400K</td></tr><tr><td>T3</td><td>Internal tools critical to applications</td><td>254K</td></tr><tr><td>T4</td><td>Internal tools used by Employees</td><td>23.1K</td></tr><tr><td>T5</td><td>Test versions and the rest</td><td>22.1K</td></tr><tr><td>NP</td><td>Non-production (staging, shadow, etc)</td><td>249K</td></tr></table>

Table 1: Tiers, their semantics, and baseline core counts.

Scale and service tiering: Uber operates approxi-- A comprehensive network diagram il<sub>mately 6,000 microservices across 16,000 environments</sub> l-region architecture - Traffic flow from mobile u(e.g., prod, staging, canary), with services organized into dge Gateway → Microservices - Equal capacitybusiness-criticality tiers T0 (higher-priority aka critical) to T5 (lower-priority aka non-critical) as shown in Table 1. Nonproduction represents a special tier where services are not directly involved in production but may receive test or shadow traffic from production. Prior to UFA, the baseline steady-state allocation was about 2 million CPU cores per region and 4 ral diagram reveals the fundamental design prinmillion globally. These figures provide context for the magnitude of the fleet and the cost of treating all tiers as equally mission-critical.

The complexity of service interactions is immense, as shown in Table 2, which captures cross-tier remote-procedure calls (RPCs) over a randomly selected week in 2025. The system handles about 62 trillion total requests in a week. Notably, 32 trillion of these RPCs (∼50%) flow from a higher-priority tier to a lower-priority tier. This is especially relevant to our work, as we later demonstrate the significant risks posed by these “tier-inverted” dependencies. Each service exposes one or more endpoints callable via RPC, and Table 3 provides statistics on the number of unique endpoints per tier, along with their percentile distribution, which illustrates the system’s scale and diversity.

Next, we describe the infrastructure components needed to understand the rest of the paper.

• Up [53]: Uber’s service deployment platform. Up places and migrates services across federated Kubernetes [26] (k8s) clusters in multiple zones in both regions. Deployment granularity is at the service-environment pair, where an en-

<table><tr><td rowspan="2">caller</td><td colspan="7">Callee Tier</td><td rowspan="2">to lower-tier</td></tr><tr><td>T0</td><td>T1</td><td>T2</td><td>T3</td><td>T4</td><td>T5</td><td>NP</td></tr><tr><td>TO</td><td>47.1B</td><td>940B</td><td>2.30T</td><td>1.82T</td><td>144B</td><td>100B</td><td>1.77T</td><td>7.07T</td></tr><tr><td>T1</td><td>10.7B</td><td>21.8T</td><td>2.24T</td><td>387B</td><td>6.07B</td><td>70.4B</td><td>18.6T</td><td>21.3T</td></tr><tr><td>T2</td><td>25.3B</td><td>2.02T</td><td>663B</td><td>77.0B</td><td>30.9M</td><td>1.17B</td><td>2.70T</td><td>2.78T</td></tr><tr><td>T3</td><td>7.95B</td><td>288B</td><td>119B</td><td>16.9B</td><td>192M</td><td>6.09B</td><td>1.06T</td><td>1.07T</td></tr><tr><td>T4</td><td>788M</td><td>11.5B</td><td>599M</td><td>228M</td><td>1.19B</td><td>12.1M</td><td>22.1B</td><td>22.1B</td></tr><tr><td>T5</td><td>290M</td><td>76.1B</td><td>266M</td><td>849M</td><td>1.30M</td><td>4.52B</td><td>14.1B</td><td>14.1B</td></tr><tr><td>NP</td><td>107B</td><td>1.53T</td><td>471B</td><td>126B</td><td>12.8B</td><td>18.3B</td><td>3.13T</td><td>0</td></tr></table>

Table 2: Cross-tier requests during a week in 2025. M=Million, B=Billion, T=Trillion.

vironment may be production, canary, non-production, etc.   
Up orchestrates about 700K such deployments per week.

• Compute [52]: Uber’s container orchestration layer, built atop a customized Kubernetes with Uber-specific control plane, resource definitions, and service discovery. Compute manages the low-level scheduling and resource allocation for services, launching over a million pods [28] per day and handling instantaneous scale-ups during failover.

• Batch clusters: Computational resources on clusters dedicated to non-real-time workloads (analytics and ML training) using engines powered by Spark [46], Presto [42] and managed by orchestrators like YARN [59] and Kubernetes.

• Canary zone: A designated zone where every new deployment begins before proceeding to the remaining zones. It receives 2% of regional traffic.

• Outage Mitigator (OMG): A tool to orchestrate region-to-region city migrations during failovers. In the legacy system, OMG was semi-automatic and limited to city migrations. It was not capable of the orchestrations required for UFA failover/failback. As a result, failover/failback could be slow, risky, and operationally intensive.

In this paper, a region is in failover state if it is serving traffic from a different primary region, which has been determined to be unhealthy. We use the term failback to mean the process of recovering from a failure by moving service traffic back from the failover region to the original, now-healthy, region.

Scope. UFA targets Uber’s stateless microservices. These constitute the vast majority of compute capacity shown in Table 1 and account for about 75% of compute cores. Extending UFA’s differentiated model to stateful services (e.g., databases, caches) is future work.

## 3 Problems, Key Insights, and Constraints

The existing architecture faced two critical problems:

<table><tr><td>tier</td><td>#services</td><td>#endpoints</td><td colspan="3">Endpoints/Service</td></tr><tr><td></td><td></td><td></td><td>p50</td><td>p90</td><td>max</td></tr><tr><td>T0</td><td>96</td><td>1452</td><td>7</td><td>79</td><td>153</td></tr><tr><td>T1</td><td>607</td><td>17643</td><td>10</td><td>96</td><td>1416</td></tr><tr><td>T2</td><td>561</td><td>12362</td><td>11</td><td>82</td><td>629</td></tr><tr><td>T3</td><td>1550</td><td>15255</td><td>3</td><td>38</td><td>1059</td></tr><tr><td>T4</td><td>283</td><td>1672</td><td>2</td><td>22</td><td>116</td></tr><tr><td>T5</td><td>882</td><td>5170</td><td>2</td><td>13</td><td>1953</td></tr><tr><td>NP</td><td>18K</td><td>77K</td><td>1</td><td>18</td><td>1594</td></tr></table>

Problem 1: Low CPU utilization. Identical SLA for all tiers leaves half the fleet idle at steady state. Analysis of multi-year incident data before UFA (Figure 2) showed that full-peak regional failovers average fewer than 20 hours annually, just 0.23% of the time<sup>1</sup>. The frequency of failovers (Figure 3)

Table 3: Statistics of unique endpoints/tier observed during nine months in 2024/25.  
![](images/e4f362f245e34c4629721df04d6075aa865eb48abf607679138bdc5e87a9711b.jpg)  
Figure 2: Full-peak failover minutes is a small (0.23%) fraction of time in a year and on a reduction trend.

<table><tr><td>Year</td><td># regional failovers</td></tr><tr><td>2020</td><td>25</td></tr><tr><td>2021</td><td>24</td></tr><tr><td>2022</td><td>16</td></tr><tr><td>2023</td><td>13</td></tr></table>

Figure 3: Yearly count of regional failovers.

also steadily declined between 2020 and 2023. Such rarity means most failover buffers sit idle almost always. The current model depresses the average fleet-wide CPU utilization down to ∼ 20%.

Problem 2: Fail-close outages: Over a decade of operations shows that even a highly over-provisioned architecture is not immune to critical outages. A common root cause is the dependency between critical and non-critical services: when the latter fail, critical services could degrade too, violating their SLAs. Critical services are typically built and operated with stricter safety and isolation standards, while lesscritical services are not. This asymmetry becomes risky when dependencies—direct or transitive, intentional or accidental— emerge across tiers. Failures in a less critical service, whether due to hardware faults, bugs, misconfigurations, or overload, cascade into critical service outages. Identifying and eliminating such cross-tier fail-close dependencies is both a technical and organizational challenge, echoing dependency-safety concerns seen in other hyperscale systems [31].

Low CPU utilization can be improved through capacity sharing, but only after eliminating fail-close dependencies. Low CPU utilization enables capacity oversubscription: lower-priority services can run opportunistically in the reserved headroom of higher-priority services during steady state [32]. During a failover, we can swiftly evict lowerpriority services to make room for the continued operation of higher-priority services. Crucially, such eviction is only safe once cross-tierfail-close edges are eliminated, so that critical servicesfail open (do not propagate downstream failures to upstream) when lower-priority services are unavailable.

One program, two goals. Systematically fixing cross-tier fail-close dependencies and introducing differentiated eviction and reinstatement of lower-tier services during a failover solves both problems at once. It turns idle buffers into useful capacity in steady state (improving utilization) and reduces outage blast radius by removing unsafe dependencies. This insight is at the core of the UFA program.

Constraints to ensure safety. Safe adoption of the UFA model requires:

• Tiered reliability. Critical services must retain sub-second Recovery Time Objective (RTO) in all scenarios; noncritical services should tolerate up to one hour RTO only in full-peak failovers.

• Dependency isolation. Critical services that survive during a failover must not have fail-close dependencies on services that may be preempted.

• Resource bounds. System oversubscription must remain within safe operating conditions validated by prior studies.

• Elastic recovery. Sufficient compute capacity must be available to restore evicted services within their SLAs.

• Automated workflow. Failover workflows must be fully automated to reclaim and repurpose buffers within minutes.

The goal state: Reduce steady-state capacity from 2× to 1.3×, raising host utilization above 30%, while preserving reliability for critical services and ensuring graceful degradation and recovery of non-critical services.

Ruling out an obvious solution: An obvious solution would be to dedicate only steady-state compute capacity and elastically expand into the cloud during failovers in a “payfor-use” model [57]. This approach, however, breaks down at Uber’s scale, where several hundred thousand to a million CPU cores are needed within a matter of seconds to minutes, which none of the large-scale cloud providers can guarantee. Large cloud providers such as AWS [3], Azure [37], GCP [16], and OCI [41] apply regional and/or per-account quotas on the number of CPUs. Scaling beyond these default limits requires quota increase requests, which is often a semi-manual process taking several days.

In Section 4, we describe how UFA operates during a failover, assuming all fail-close dependencies are eliminated. In Section 6, we describe the mechanism we put in place to detect and eliminate fail-close dependencies.

## 4 The UFA Design & Architecture

UFA classifies services into four failover behavior classes based on their behavior during a failover, shown in Table 4. The Always-On class services are not preempted during a failover; they scale up into their dedicated failover CPU buffers; typically, T0 and T1 services are in this class. The Active-Migrate class services are brought up elsewhere before being terminated from their original hosts, ensuring continuous availability; typically, T2 services are in this class. The Restore-Later class services are instantly terminated and restored later elsewhere, with an up to 1-hour service disruption; all T3-T5 services are in this class. The Terminate class services are instantly terminated, causing interruption until they are restored after failback; all nonproduction (NP) services are in this class. The mechanism determines where to restore terminated services: UFA repurposes batch clusters first, then the cloud. We refer to the compute clusters that host services during normal operation as “steady-state” clusters, and to batch clusters that are repurposed during a failover to host evicted services as “burst” clusters.

<table><tr><td rowspan="2">Failure Class</td><td colspan="2">On failover</td><td rowspan="2">RTO</td></tr><tr><td>Container</td><td>Network</td></tr><tr><td>Always-On</td><td>In-place expand</td><td>Uninterrupted</td><td>secs</td></tr><tr><td>Active-Migrate</td><td>Live but migrated to batch</td><td>Reconfigured</td><td>secs</td></tr><tr><td>Restore-Later</td><td>Stop and revive in batch/cloud</td><td>Brief Downtime</td><td>1hr</td></tr><tr><td>Terminate</td><td>Stop and no restore</td><td>Downtime</td><td>none</td></tr></table>

Table 4: Failure profile classes and their failover behaviors.

![](images/95315e5d0fea8a36eb470aa87de060a9756ccc0b565a639dd14a620bd31e98d6.jpg)  
Figure 4: Key components involved in handling a failover from RegionA to RegionB.

In a nutshell, the goal during a peak failover is to free enough capacity in the surviving region for Always-On services to absorb 2× traffic, while preserving Active-Migrate availability and restoring Restore-Later services within one hour. The process, orchestrated by the Outage Mitigator (OMG), proceeds in order shown in Figure 5: (1) Terminate and Restore-Later services are immediately evicted from steady-state clusters, freeing CPU headroom for Always-On services to scale up. (2) Batch clusters are simultaneously converted into “burst” clusters by evicting batch jobs and prefetching container images for fast launch. (3) Active-Migrate service instances are brought up in the burst clusters, network traffic is redirected to them, and their old instances in the steady-state cluster are terminated. This progressively makes room for Always-On to expand. This repeats city by city until the entire 2× traffic is served. (4) Concurrently, Restore-Later services are restored in batch and/or cloud capacity within a 1-hour RTO.

Next, we detail each component involved in this workflow (Figure 4): failover orchestration (§ 4.1), networking and traffic isolation (§ 4.2), service re-deployment (§ 4.3), resource partitioning and oversubscription (§ 4.4), batch conversion and cloud bursting (§ 4.5, § 4.6), and the recovery process (§ 4.7).

![](images/b8fb0e50f54c5012663b929c43bd9c1d2b48f2d7a419fdb7e75fe9757f184301.jpg)  
Figure 5: Events coordinated during a UFA failover.

## 4.1 Failover Orchestration with OMG

OMG is the UFA failover orchestration entry point. To support UFA, existing failover and failback workflows in OMG were changed to automatically (a) detect mode of operation, (b) ensure availability of burst capacity, and (c) migrate ser vices between steady-state and burst clusters.

A key feature of the orchestrator is detecting the failover mode, which can be either peak or non-peak. This is done based on: (a) the peak traffic volume observed during the past week $( t \nu _ { p e a k } ) _ { : }$ , (b) the traffic volume at failover time $( t \nu _ { f a i l o \nu e r } ) _ { : }$ and (c) a threshold that is periodically computed based on the failover multiplier (T). The mode of a failover will be peak if $t \nu _ { f a i l o \nu e r } \geq T \times t \nu _ { p e a k }$

This mode detection is critical because, in non-peak mode, both the failover and failback workflows are responsible only for moving city traffic between regions. However, in peak mode, both of these workflows are more complex.

During a peak failover, the orchestrator begins by locking down services of all failure classes other than Always-On, to prevent changes during the process. It then ensures sufficient burst capacity by preparing on-prem batch clusters to host bursted services, while dynamically provisioning cloud capacity if batch resources prove insufficient. Next, it disables services in the Restore-Later and Terminate failure classes within the steady-state cluster, which involves throttling their traffic and suppressing alerts. The orchestrator then migrates services in the Restore-Later and Active-Migrate classes to the burst cluster. Note that the Terminate class services do not qualify and therefore remain disabled throughout a failover. Finally, it completes the failover by enabling Restore-Later services that successfully respawn in the burst cluster and moving traffic from the source region to the destination region.

During peak failback, the orchestrator first moves traffic back to the source region. It then initiates the migration of all previously bursted services back to the steady-state cluster. It also enables Terminate class services in the steady-state cluster, and finally, it unlocks all previously locked services.

## 4.2 Networking During Failover

UFA’s differentiated SLA model requires precise traffic isolation: Always-On and Active-Migrate services must maintain connectivity while Restore-Later and Terminate services are blocked during failovers. This isolation serves two purposes: (1) allowing critical services to gracefully handle the absence of non-critical dependencies, and (2) preventing thundering herd [39] effects when Restore-Later services are terminated and later restored. Traffic isolation is enforced through two complementary mechanisms.

First, Uber’s L7 service mesh coordinates hundreds of thousands of client-side load balancers using look-aside load balancing and rate limiting. For UFA, we augmented the ratelimiting system to apply cross-cutting policies based on caller and callee. To limit the blast radius of these new policies, we added zonal and regional isolation to the configuration pipeline, while retaining global convergence within approximately 30 seconds.

Second, Uber operates a security overlay with per-workload access controls. We extended it to support “global policies” that block all connectivity into Restore-Later and Terminate services during failover, and re-enable it once those services are restored. This ensures fail-fast behavior even for peer-to-peer traffic that bypasses the load balancers.

The service mesh also provides observability during failovers: blocked requests carry error messages identifying the cause, and failover-related events are tagged so that alert and SLA calculations exclude them, avoiding noise for service owners.

## 4.3 Rapid Service Re-deployment with Up

During a failover, Up uses two migration strategies: breakbefore-make (BBM) for Restore-Later services, which tolerate brief downtime, and make-before-break (MBB) for Active-Migrate services requiring zero downtime.

During UFA failovers, Up coordinates a multi-phase orchestration process. Upon receiving a “preheat” signal from OMG, Up triggers Docker image prefetching into burst datacenter zones and signals batch clusters to evict preemptible workloads, preparing capacity for incoming stateless services. When the failover signal arrives, Up executes immediate termination of Restore-Later and Terminate class service environments across all steady-state clusters, bypassing the normal workflow overhead by directly signaling cluster-level kills. Simultaneously, Up begins tier-by-tier migration of Active-Migrate services, moving up to 2,000 environments in parallel with dynamic routing reconfiguration. Up’s massive parallelism is enabled by Uber’s asynchronous workflow engine [5].

A key enabler is image prefetching via a peer-to-peer Docker registry [25]. On-demand image pulls during mass migrations cause severe bottlenecks due to origin server saturation and kubelet [27] backoff. By proactively downloading several terabytes of image data into burst zones during batch conversion, Up reduces service startup time by up to 30%.

Beyond failover, Up continuously manages service eligibility for UFA through an automated reconciliation system that onboards and offboards services. It validates service tiers, detects fail-close dependencies, checks hardware requirements, and enforces deny-list policies. Services with special needs (e.g., GPUs) are automatically excluded, while new services are onboarded after a seven-day stabilization period.

## 4.4 Smart Over-Subscription with Compute

The Compute subsystem is the core of UFA’s intelligent oversubscription [4, 54]. While Up orchestrates the high-level service migrations, Compute handles the low-level resource partitioning, workload co-location, and rapid failover execution.

CPU Resource Partitioning and Oversubscription. Each host’s CPU capacity is partitioned into two resource pools: stateless.cpu for Always-On services and overcommit.cpu for differentially preemptible workloads. This is implemented via Kubernetes extended resources: a node agent advertises additional CPU capacity based on cluster configuration. For example, a host with 100 physical CPUs advertises 150 total: 100 in the stateless pool and 50 in the overcommit pool. The Kubernetes scheduler treats these as separate resource types, so overcommit pods cannot interfere with critical service placement.

A key challenge is determining the safe overcommit factor for a Kubernetes cluster [56]. From Table 1, the overcommit pool must cover ∼1M cores, smaller than the 3M cores reserved for Always-On services, making it the limiting factor and a source of fragmentation when allocating services to host pools. We built a simulator that models cluster configurations and workloads, which recommended a 1.5× overcommit factor. This 50% headroom is allocated to preemptible services. The core-to-memory ratio further constrains oversubscription. Let $M _ { h } = \mathrm { a v e r a g e }$ memory per host core, $M _ { s } = \mathrm { { m e m o r y } }$ per service core, $\alpha _ { m } = \mathrm { s a f e }$ memory allocation fraction, and $\mathbf { \alpha } _ { \alpha } =$ safe CPU allocation fraction. Then, $\begin{array} { r } { O _ { \mathrm { m a x } } = \frac { M _ { h } } { M _ { s } } \times \frac { \alpha _ { m } } { \alpha _ { c } } } \end{array}$ , is the maximum achievable overcommit. In our clusters, $M _ { h } = 8$ GB/core, M = 4 GB/core, $\alpha _ { m } = 0 . 7 5$ , and $\alpha _ { c } = 0 . 9$ , yielding a theoretical limit of $O _ { \operatorname* { m a x } } = 1 . 6 6 \times . ~ \alpha _ { m }$ and $\alpha _ { c }$ are deliberately set below 1.0 to account for system overheads. Specifically, this ensures that a portion of resources is reserved for host agents. It also maintains spare capacity, which is essential for operations.

Workload Prioritization and Performance Isolation. To ensure that overcommitted workloads do not degrade critical service performance, Compute implements differentiated resource allocation through Linux cgroups. Services are assigned CPU shares and limits based on their tiers, with Always-On services receiving high-priority scheduling while Restore-Later and Terminate services receive dramatically reduced shares. When contention occurs, less-critical services are automatically throttled while critical services maintain their performance guarantees.

Rapid Failover Execution and Safety Mechanisms. During failovers, Compute coordinates with Up to execute the BBM and MBB strategies described above. A failover controller terminates overcommit workloads immediately by setting replica counts to zero, bypassing normal Kubernetes workflows for speed. Three safety mechanisms complement this: (1) a QoS controller evicts pods when node CPU utilization exceeds 75%, cooling nodes to below 70% utilization; (2) a utilization-aware scheduler considers current host utilization during placement; and (3) name discovery safety circuits are temporarily disabled to allow mass service discovery cleanup.

Co-hosting Always-On and Active-Migrate services could cause CPU surges during failover, but three factors prevent this. First, traffic is migrated in city-sized groups with stability checks between migrations, providing time to spin up MBB containers before load increases. Second, hosts are provisioned with a mix of all four classes, so evicting Terminate and Restore-Later services frees enough CPU to absorb short-term spikes. Third, if host-level CPU utilization still exceeds safe thresholds, QoS agents throttle or relocate Active-Migrate instances.

## 4.5 Batch Conversion

During a failover, UFA acquires new capacity by converting existing batch clusters into burst clusters to host Active-Migrate and Restore-Later services. When the Compute Capacity Orchestrator receives a failover signal from Up, it triggers the termination of preemptible (lower priority) batch workloads. The workloads are evicted and the hosts are prepared for stateless services. This process is significantly faster than provisioning new machines. Once the batch cores are converted to a burst cluster, the orchestrator announces the new stateless capacity to Up. Up then deploys the evicted services into the new capacity. An asynchronous spawner component provisions up to 240K CPUs across 2,000 hosts in under 20 minutes, enabling UFA to re-establish thousands of service environments in parallel.

![](images/4821aa23f451c6f8a38370f27d5f8b6cf052127da494800ad86879b1dd0a91a3.jpg)  
Figure 6: Failback process.

## 4.6 Cloud Bursting as Last Resort

Cloud bursting serves as a final safety net for restoring evicted Restore-Later services within their one-hour RTO. Despite its external dependencies and cost, this capability has transformed a historically manual, multi-day process into an automated, sub-60-minute operation. The workflow is tightly integrated with the failover orchestration and is only triggered when internal burst capacity is estimated to be insufficient to restore all Restore-Later services. When activated, the orchestrator rapidly provisions tens of thousands of cores across multiple cloud zones while adhering to quotas and availability constraints. We developed this asynchronous provisioning workflow in collaboration with cloud providers to ensure rapid and reliable resource acquisition.

## 4.7 Recovery Process

The UFA failback (recovery) process (Figure 6) mirrors the failover MBB workflow. In particular, the same components are involved, and the emphasis is on releasing cloud and/or batch resources.

An operator manually triggers failback through the orchestrator once the failed region is confirmed as healthy. During failback, traffic is moved to the now-operational region, one city at a time. First, we shift services into the steady-state clusters. We then update the traffic rules to route traffic to the new instances. Finally, we terminate the previous instances. We wait for 40% of the batch capacity to be freed up before we allow the batch cluster to take on new batch jobs. If the cloud is in use, cloud resources are released.

The failback process entails many other decisions [22] that we omit due to space constraints.

<table><tr><td></td><td>Cores returned</td></tr><tr><td>Terminate class</td><td>263K</td></tr><tr><td>Tier4/5 Restore-Later class Tier3 Restore-Later class</td><td>62K 159K</td></tr><tr><td>Tier2+ Active-Migrate class</td><td>92K</td></tr><tr><td>Tier1+ Active-Migrate class</td><td>455K</td></tr></table>

Table 5: Phased cores returned via readiness reviews.

## 5 Validation Through Systematic Drills

Deploying UFA at Uber’s scale requires rigorous validation. UFA employs a comprehensive drill program to validate both individual component resilience and end-to-end failover orchestration through controlled production exercises. Drills operate through two complementary validation strategies: dependency safety certification and UFA failover certification.

Dependency safety certification validates the fail-open behavior critical to UFA’s oversubscription model by incrementally blocking (blackholing) traffic to services using the traffic isolation described earlier. Services progress through a graduated traffic blackholing from 0% to 100%, replicating the worst-case scenario in which Restore-Later and Terminate class services become completely unavailable during a failover. Only services that successfully maintain functionality under complete dependency isolation achieve dependency safety certification, ensuring they can operate safely when co-located with preemptible workloads.

UFA failover certification validates the end-to-end orchestration workflow, exercising the full sequence of traffic throttling, service termination, core scaling, cloud bursting, and failback operations described previously. These drills are conducted at both peak traffic (when riders-on-trip exceeds 85% of weekly peak) and non-peak traffic conditions, with all cities failed over to the destination region to replicate maximum stress scenarios.

To expand UFA’s scope, Uber implemented a structured readiness review process to manage risk. Each phase required stakeholder sign-off and detailed documentation of drill plans and risk mitigation strategies before proceeding. The program progressed from non-production workloads being treated as a Terminate class to other failure profile classes, as shown in Table 5.

Each drill is monitored through endpoint latency, error rates, and throughput-per-core metrics, with post-drill analytics automatically comparing against pre-drill baselines to identify regressions. This approach has enabled about 43 production drills and 70+ staging drills while maintaining production stability. This structured review process resulted in returning over one million CPU cores in 11 months, as shown in Table 5.

<table><tr><td></td><td>Tier inversion</td><td>Runtime</td><td>Static</td></tr><tr><td></td><td>Always-On—Restore-Later</td><td>1,120</td><td>337</td></tr><tr><td></td><td>Active-Migrate—Restore-Later</td><td>1,757</td><td>777</td></tr><tr><td></td><td>*—→Terminate</td><td>164</td><td>=</td></tr><tr><td></td><td>Total=4,155</td><td>3,041</td><td>1,114</td></tr></table>

Table 6: Number of fail-close violations found by runtime and static analysis across different reliability classes.

## 6 Tools for Ensuring Regression Safety

UFA’s capacity oversubscription depends on eliminating fail-close dependencies between critical (Always-On and Active-Migrate) and non-critical (Restore-Later and Terminate) services. We use a multi-layered approach [61, 62, 66] combining runtime detection, static analysis, and endto-end testing to identify and eliminate these unsafe dependencies before they reach production.

Runtime Dependency Analysis. The first layer monitors all live production traffic through Uber’s RPC framework [60], analyzing a few trillion RPCs daily (Table 2) to detect failclose dependencies. The analysis correlates every request with its downstream failures: if a caller endpoint consistently returns errors when a callee endpoint fails, that dependency is classified as fail-close. This provides comprehensive coverage that would otherwise require extensive manual testing or remain hidden until production failures.

Static Analysis for Fail-Close Detection. A complementary static analysis catches unsafe dependencies earlier by analyzing service source code before deployment. This wholeservice analysis traces call paths across Go and Java codebases to determine whether downstream RPC errors can propagate through the service to cause upstream failures. It analyzes error return patterns in Go and exception propagation in Java. Each dependency is classified as fail-close or fail-open, revealing safety violations before code reaches production.

Table 6 shows the breakdown of the total of 4,155 failclose violations found by the runtime and static analysis tools, which helped ensure our services are resilient to failures. Section 9 describes how teams resolved these violations in practice. The runtime tool was developed first and had a longer lead time, exposing an initial large number of defects. In contrast, the static analysis tool, which was developed later, detected defects missed by runtime analysis in less commonly executed paths and also found issues during continuous integration (CI). A full treatment of both analysis techniques is beyond the scope of this paper; our focus here is on their role in UFA’s safety pipeline.

The Canary Regression Gate. The canary regression gate is an automated regression testing system integrated with deployment orchestration. Always-On and Active-Migrate class of services deploying to the canary zone must pass UFA failover regression tests where traffic is blocked to all services of Restore-Later and Terminate class for five minutes. The system analyzes application metrics during isolation to detect new fail-close dependencies, automatically rolling back a deployment if it compromises UFA safety guarantees.

During a 45-day trailing observation period, the canary re gression gate analyzed approximately 8,000 deployments per week and identified three regressions. The sparsity of defects found during canary testing is a testament to the power of static analysis, which finds defects sooner in the CI pipeline.

If any of the checks/tools find a fail-close violation between a higher-priority service and a lower-priority Restore-Later or Terminate service, then the lower-priority service is offboarded from UFA termination until the team for the higherpriority service resolves the violation.

AI-Powered End-to-End Validation. The final layer integrates a GenAI-powered mobile testing platform [12, 34] with a fault injection system to provide comprehensive endto-end validation of UFA’s impact on critical use-cases. This combination addresses the challenge of validating UFA’s fail-open assumptions across complete customer experiences without requiring manual test authoring or risking production stability. The testing platform autonomously navigates mobile applications using high-level intent specifications, while the fault injection system simulates downstream failures where calls to Restore-Later and Terminate class of services are blocked.

The integrated system operates through nightly regression testing and pre-drill validation, achieving 99.27% pass rates compared to 98.39% for traditional tests while requiring no maintenance. When tests fail under fault injection, the system correlates failures with specific service pairs and opens actionable tickets for service owners to address dependency violations. This automation ensures that UFA dependency violations are systematically identified and resolved.

The end-to-end validation system onboarded 47 core flows, which represent the most critical customer experiences to run with fault injection for UFA. The combined system identified 23 resilience risks that would have impacted customers and conducted pre-validation for 43 UFA drills.

## 7 Phased Rollout

Deploying UFA across 6,000+ microservices and hundreds of engineering teams required a systematic, risk-managed approach spanning two years. The rollout followed a carefully orchestrated progression from Terminate-class nonproduction workloads to increasingly higher-priority service tiers, with each phase gated by readiness reviews and drill validation. Phase 1 (2024) targeted non-production environments and T3-T5 services, reducing capacity from 2.0× to 1.65× while proving the model’s viability with minimal business risk. Phase 2 (2025) expanded to T2 services and will include selective T1 oversubscription, reaching the ultimate goal of 1.3× capacity.

The phased approach proved essential not only for risk management but also for tool maturation and integration. Early phases relied primarily on runtime dependency analysis and basic traffic isolation, while later phases incorporated the full suite of safety tools, including static analysis and AI-powered end-to-end validation. Each tier progression required extensive drills to validate both the architecture and our processes, with lessons from earlier phases informing the design of subsequent rollout strategies.

![](images/58d590e9691018eeeadeab12d8ea408fde8498aaf6c54973b737f6b0104a1916.jpg)

Figure 7: Demonstration of capacity conversion from batch to failover during a real 17-hour failover event. Different colored lines represent different burst clusters.  
![](images/cf3ee104398c5ad899d77f558fd2aff1612683dd2aa70339c8f1edb943a8c025.jpg)  
Figure 8: The overall average availability of core trips for the top 100 cities remains consistently above 99.97%. The highlighted failover window (1/26/2026 8:15 AM - 1/27/2026 1:30 AM) shows no degradation in city-level availability compared to the period outside the failover.

## 8 Quantitative Impact of UFA

We now present empirical evidence from production deployments and a real-world failover situation that validates the system’s core design. We choose to show a failover that happened on Jan/26/2026 at 8:15 AM lasting for around 17 hours.

Rapid Capacity Conversion. Figure 7 demonstrates UFA’s ability to rapidly convert batch capacity to burst capacity during the 17-hour failover. For the failover initiated at 8:15 AM, the full capacity was available in about eight minutes by 8:22 AM. The different-colored lines represent various availability zones within the failover region, indicat ing consistent performance. This rapid resource availability is critical for UFA to achieve its SLAs.

![](images/5183c20ae894c738a68762a3477bdc4a26ab6801eed27564c1c846be166a82f6.jpg)  
Figure 9: Conversion of various containers during a real failover from 8:20 AM to failback completion at next day 1:30 AM (17 hours).

Service Availability During Failover. The overall availability of our services across the top 100 cities is shown in Figure 8, along with the time window during which the failover and failbacks occurred. For reference, the average availability before the failover is 99.97% and remains at 99.97% throughout the failover and failback windows. Furthermore, the availability remains at 99.97% during the first ten minutes of the failover, during which the capacity conversion happens, and also during the first thirty minutes when not all Restore-Later instances are ready yet. This demonstrates that UFA’s differentiated SLA model maintains service quality for critical workloads even during the most resourceconstrained periods of a failover.

Container Orchestration at Scale. Figure 9 illustrates the conversion of containers of various failure classes during the failover starting at 8:15 AM. Failback starts the next day at 1:15 AM and completes at 1:30 AM. It highlights the coordinated movement of services with different reliability profiles during the failover process, with Always-On and Active-Migrate services maintaining priority access to resources.

The solid blue line (RL+T:steady) represents the Restore-Later and Terminate class service environments (SEs) running under a steady state (before failover). It drops sharply right after the failover begins at 8:15 AM, since they are terminated immediately to free resources. It stays at zero until failback restores it the next day, starting at 1:15 AM and finishing at 1:30AM. The gray-colored Terminate represents the Terminate class of SEs that are never restored anywhere during the failover.

The solid black AM:steady line represents the Active-Migrate class of SEs that are restored with priority and cannot be terminated without restoring in the burst capacity. It starts to drop in synchrony with its complement dotted black AM:bursted line. As new AM:bursted containers are brought up, the old ones in AM:steady are terminated. This conversion finishes within the first 15 minutes (8:30 AM). The converse is true the next day, 1:15 AM, when the failback begins.

![](images/dcab063d969dca29b09a606a9a24469371d847202e11ce6ca1b9595438498315.jpg)  
Figure 10: CPU utilization of two regions over time, showing the peaks during a 17-hour failover on 1/26/2026. RegionB sustains a peak failover reaching an average utilization of 50.2%.

The solid red-line RL:not\_bursted and the dotted redline RL:bursted are complementary lines belonging to the Restore-Later class. RL:not\_bursted spikes as soon as the Restore-Later containers are terminated and stays at that level for about 15 minutes (until 8:25 AM) until the burst capacity comes online. At that point, it starts to drop and its complement, RL:bursted, starts to rise. RL:bursted stays for the duration of the failover and starts to decrease as the failback begins. Unlike Active-Migrate, these don’t drop immediately. They maintain a stable baseline until new capacity is activated.

CPU Utilization During a Failover. Figure 10 illustrates regional CPU utilization during the failover. RegionB sustained a peak failover on Jan/26/2026 with an average utilization reaching 50.2%. Importantly, utilization remained within safe operational thresholds, demonstrating that the UFA design enabled effective capacity utilization without overshooting high-risk levels. The result confirms that failover buffers can absorb peak loads while preserving headroom and stability for critical services.

To evaluate system stability during UFA failover, we further analyzed the frequency of container evictions triggered by host CPU utilization exceeding the 75% safety threshold, comparing these results against a non-UFA baseline. Within a deployment of 850K pods, the peak eviction rate during failover reached 312 per hour—approximately 2× the baseline peak of 160 per hour. This spike was heavily concentrated within the initial hour of the failover event; for the remainder of the period, eviction rates subsided to near-zero, aligning with the overall average observed during standard operating conditions. While the peak eviction count was elevated, it represented only a negligible fraction of the total deployment, ensuring that overall service availability remained unimpacted throughout the transition.

Fleet Utilization Improvements. Figure 11 demonstrates that global CPU utilization increased from an average of 20% (P99 30%) to 31% (P99 42%), representing a noticeable improvement in resource utilization during the 11 months as UFA was rolled out to the fleet. This increase in utilization directly translated to cost reduction. During this time, 1.025M cores were reduced through UFA’s phased resource release.

![](images/f80b2d309b4e2776aa8dc1d8fb2d8e62b019335943d940ee966407485044b243.jpg)  
Figure 11: Global CPU utilization grew from an average of 20% (P99 30%) to 31% (P99 42%).

A dissection of the 1.025M cores saved revealed that ∼550K (54%) cores were attributed to the break-before-make strategy and another ∼475K (46%) cores to the make-beforebreak strategy, signifying the importance of both approaches.

## 9 Experience and Lessons Learned

UFA’s deployment across 6,000+ microservices and hundreds of engineering teams revealed operational insights that extend beyond the technical architecture. This section distills key lessons learned from over a year of production deployment, systematic drills, and systems development.

Global Scale Brings Unexpected Complexity. Despite comprehensive testing, Uber’s global diversity surfaced challenges impossible to anticipate in staging. The platform behaves differently from country to country and city to city due to varying regulations, cultural patterns, and operational constraints. During drills, we discovered location-specific issues, such as longer driver response times at certain airports, that our broad testing missed. This reinforced that no amount of pre-deployment validation can substitute for careful, graduated production rollout with comprehensive monitoring across all operational contexts.

Fast Regional Failover Mitigates Gray Failures. In practice, UFA benefits from Uber’s existing practice of proactively initiating regional failovers as soon as gray failures [20] are detected, rather than waiting for a full outage. Once a failover begins and traffic shifts to the target region, UFA is triggered and operates normally. We found that even when the target region experiences minor degradation, the impact is contained to non-critical services draining to burst clusters and does not cascade to critical services. We also learned that when failures originate from UFA-managed services themselves, restarting them in burst clusters often resolves the issue, since the services come up on fresh infrastructure that eliminates non-code-related problems.

The Critical Role of Shift-Left Safety Tooling. The multilayered safety approach proved indispensable, but with some nuance. Our static analysis capabilities have been key to preventing regression by enabling developers to quickly identify fail-close dependencies during development. By shifting left, we not only achieve high reliability initially but also maintain it long-term as teams continue deploying changes. However, AI-powered end-to-end testing revealed both opportunities and limitations. While it simplifies mobile testing by enabling specification through natural language intents, its LLM-driven action selection can introduce flakiness, complicating fault attribution. We learned to establish stable baseline tests without fault injection, then use differential analysis against faultinjected executions to isolate failures attributable to UFA.

The Staging-Production Gap. Testing failover workflows across multiple infrastructure layers is inherently risky. An isolated staging environment was essential as the foundation for automated tests, but the gap between staging and production complexity remained significant. Systematic production drills and comprehensive observability were critical to bridging this gap.

Failure Class Hygiene Improves Quality. Each failure class carries different expectations for rollout safety, testing, and monitoring. UFA prompted service owners to re-evaluate and re-classify their services, which in turn raised operational standards to match the rigor expected of each class.

Engineering Investment and Adoption. Rolling out UFA required substantial engineering and organizational effort. Principal investigators had to secure buy-in from all organizations, addressing nervousness around failure and positioning UFA as an Uber-wide reliability program. A centralized platform team of about 50 engineers drove the initiative, but adoption required every product organization and team to remediate fail-close dependencies through the readiness review process.

Three main strategies emerged for addressing fail-close dependencies: (1) code-level fixes to convert fail-close dependencies into fail-open, (2) up-tiering a callee service with direct involvement from the UFA program team, and (3) service re-design. For example, Uber’s delivery business introduced “Lite Mode” feeds to ensure continuity during failovers, which is similar to Defcon’s approach at Meta [36]. This saves tens of thousands of CPU cores. About 200 previously lower priority services were re-tiered into the Active-Migrate class.

Limits to on-demand cloud capacity. Cloud providers cannot guarantee on-demand capacity at the scale UFA requires (§ 4.6). Engaging with providers earlier to contractually secure some burst capacity could help. However, an inherent tension exists: cloud providers also prefer to maximize utilization and are reluctant to reserve large idle capacity at affordable rates. Fully relying on cloud burst buffers for failover is therefore not realistic.

Retrospective: What We Would Change. With the benefit of hindsight, two decisions stand out as areas we would approach differently.

(1) Avoiding batch displacement during failovers. UFA currently evicts batch workloads to convert batch clusters into burst capacity (§ 4.5). An alternative is to coordinate with service owners to temporarily avoid scheduling non-critical services on batch clusters during the few hours of a regional failover. This would eliminate the batch capacity bottleneck without permanently reserving extra capacity.

(2) Cleaning up inter-service dependencies. The internal dependency graph between services is complex and not always well understood. Cleaning up these dependencies would yield a clearer structure and more predictable behavior during service termination. While this would ideally precede UFA, it is a multi-year effort whose scope must be carefully weighed.

Open Problems and Future Research Directions. UFA’s deployment surfaced several challenges that we believe are relevant beyond Uber and warrant further research.

Certifying fail-open behavior at scale. Our three-layer pipeline (runtime analysis, static analysis, and canary regression testing) has proven effective, but scaling it to thousands of services required significant engineering effort. Generalpurpose tools for automatically certifying fail-open behavior across large service meshes remain an open problem.

Guaranteed elastic capacity at hyperscale. UFA relies on pre-negotiated burst capacity because on-demand cloud provisioning cannot guarantee hundreds of thousands of cores within minutes. New infrastructure primitives for rapid, guaranteed elastic capacity at hyperscale would reduce the need for such pre-negotiation. This would also improve steadystate utilization: with more guaranteed burst capacity available during failovers, more services can be safely placed in overcommit pools, raising fleet-wide utilization beyond its current levels.

Sacrificing batch for real-time availability. UFA repurposes batch clusters as burst capacity during failovers, temporarily displacing analytics and ML training workloads. The tradeoffs behind this pattern, including impact on batch SLAs and job restart costs, deserve further study. A related opportunity is selectively bursting only the services that truly need failover capacity, rather than displacing all batch workloads. This would lead to more balanced capacity usage during failovers and reduce unnecessary disruption to batch jobs.

Extending to disaggregated storage. As storage architectures move toward disaggregation, storage starts to resemble stateless services. This opens the possibility of applying UFA’s oversubscription and differentiated SLA principles to the large storage fleet, which is currently outside UFA’s scope.

UFA builds on research in distributed systems reliability, failure handling, and resource management.

Data-Driven Reliability Analysis. Like UFA, several studies have leveraged operational data to inform design decisions. Microsoft Azure built an online oversubscription prediction engine using workload characteristics [7]; our overcommit simulator is similar in intent, though it operates offline. Google’s storage system availability analysis [14] used production data to evaluate design choices, similar to how we analyzed four years of failover data to justify differentiated SLAs. Hardware failure studies [43,44] demonstrate the value of empirical analysis in understanding real-world failure patterns. The “Designing for disasters” work [21] shares our philosophy of using financial objectives to automate disastertolerant system design.

Failure Detection and Recovery. UFA’s reliance on human operators contrasts with automated systems like FAL-CON [30] and Pigeon [18]. We deliberately chose human-inthe-loop failover due to the complexity and cost implications of regional failovers [20], aligning with network reliability studies [15,63] that acknowledge operator roles in large-scale infrastructure.

Multi-Tenant Resource Management. Co-locating different service tiers or batch with stateless has been extensively explored [4, 11, 19, 32, 33, 54, 56, 64]. The emphasis of these prior works is on performance isolation. However, UFA’s differentiated reliability model requires services to maintain failopen behavior when lower-priority services are preempted, a dependency safety requirement beyond traditional resource fairness.

Meta’s Defcon [36] takes a complementary approach and performs graceful feature degradation within services during overload to protect availability. UFA instead preempts entire non-critical service containers and combines workload-level shedding with cross-tier dependency safety. Phoenix [1] similarly sheds non-critical containers using criticality tags, but does not address cross-tier dependency isolation.

Oversubscribing limited resources, whether execution units [51], memory [55], power [13], network [2,17], to name a few, is a popular method to increase utilization and reduce idleness. UFA follows a similar idea, but the tiered SLA and fail-close resiliency are unique.

High Availability Architectures. Traditional approaches like Remus [8] provide transparent VM-level failover but treat all software uniformly. Google’s CAPA [31] shares our emphasis on dependency safety through its “Low-Dependency Requirement.” UFA’s microservice-granular approach enables more flexible failover strategies and differentiated SLAs that optimize for both reliability and efficiency.

Correlated Failures and System Resilience. Research on correlated failures [40, 61, 62] highlights challenges that UFA addresses through its comprehensive drill programs and numerous tools (Section 6). Our approach considers servicelevel dependencies and their impact on cascading failures. Tang et al. [50] show that such cross-system interaction failures are a leading cause of production incidents at Google, Azure, and AWS. The Alibaba Cloud work on rapid low-cost failover [58] shares similar concerns about massive-scale reliability but emphasizes state recovery.

Microarchitectural Optimizations for Microservices. Prior work has examined microservice inefficiencies and proposed optimizations at both the system and microarchitectural levels [23, 24, 35, 38, 45, 47–49]. For instance, SoftSKU [48] tunes server configurations to microservice needs, while Accelerometer [47] identifies acceleration opportunities for common orchestration overheads. Orthogonal to these approaches, UFA focuses on differentiated SLAs and CPU oversubscription with failure isolation to improve utilization.

## 11 Conclusions and Future Work

UFA demonstrates that the long-standing tension between reliability and efficiency in hyperscale systems is not inevitable. Guided by a data-driven insight that catastrophic failovers occur less than 20 hours annually, we transformed a wasteful 2× capacity model into an intelligent oversubscription architecture that has already returned over a million CPU cores. The true complexity was not in any individual technical innovation, but in orchestrating a socio-technical transformation across 6,000 microservices developed by hundreds of independent teams through systematic drills, rigorous validation, and multi-layered safety tooling.

Future UFA extensions will go beyond stateless services to offer differentiated SLAs for stateful services. Several open directions remain: combining static analysis with generative AI to automatically fix fail-close issues, developing generalpurpose tools for certifying fail-open behavior at scale, and working with cloud providers toward guaranteed elastic capacity at hyperscale. We hope our work inspires further research in this space.

## Acknowledgments

We thank people from various teams at Uber for their invaluable contributions to this project: Abhishek Jha, Aditya Jain, Arturo Bravo Rovirosa, Arun Krishnan, Christoffer Hansen, Darshil Kapadia, Deepanker Sachdeva, Egor Grishechko, Eric Chin, Gaurav Bansal, Haarith Devarajan, Jeffrey Chang, Kamran Massoudi, Kamran Zargahi, Krishna Gupta, Lingchao Chen, Long Zhen, Matt Loughney, Milos Radic, Monojit Dey, Pawandeep Singh, Prasanna Vijayan, René Just, Riikka Lahenius, Sarah Ahmed, Scott Brown, Sonal Mahajan, Srikar Paruchuru, Sumit Singh, Ting Wang, Vlad Sandu, Yufan Xu, and Yuxin Wang. We also thank David A. Maltz, our paper shepherd, for his feedback and support.

## References

[1] Kapil Agrawal and Sangeetha Abdu Jyothi. Cooperative Graceful Degradation in Containerized Clouds. In International Conference on Architectural Support for Programming Languages and Operating Systems (ASPLOS), page 214–232, New York, NY, USA, 2025. Association for Computing Machinery.

[2] Mohammad Al-Fares, Sivasankar Radhakrishnan, Barath Raghavan, Nelson Huang, and Amin Vahdat. Hedera: Dynamic Flow Scheduling for Data Center Networks. In USENIX Symposium on Networked Systems Design and Implementation (NSDI). USENIX Association, April 2010.

[3] Amazon Corp. Cloud Computing Services: Amazon Web Services (AWS), Sep 2025. https://aws.amaz on.com/.

[4] Brendan Burns, Brian Grant, David Oppenheimer, Eric Brewer, and John Wilkes. Borg, Omega, and Kubernetes. Commun. ACM, 59(5):50–57, April 2016.

[5] Cadence Open Source. Cadence, Sep 2025. https: //cadenceworkflow.io/.

[6] James C. Corbett, Jeffrey Dean, Michael Epstein, Andrew Fikes, Christopher Frost, JJ Furman, Sanjay Ghemawat, Andrey Gubarev, Christopher Heiser, Peter Hochschild, Wilson Hsieh, Sebastian Kanthak, Eugene Kogan, Hongyi Li, Alexander Lloyd, Sergey Melnik, David Mwaura, David Nagle, Sean Quinlan, Rajesh Rao, Lindsay Rolig, Dale Woodford, Yasushi Saito, Christopher Taylor, Michal Szymaniak, and Ruth Wang. Spanner: Google’s Globally-Distributed Database. In USENIX Symposium on Operating Systems Design and Implementation (OSDI), 2012.

[7] Eli Cortez, Anand Bonde, Alexandre Muzio, Mark Russinovich, Marcus Fontoura, and Ricardo Bianchini. Resource Central: Understanding and Predicting Workloads for Improved Resource Management in Large Cloud Platforms. In Symposium on Operating Systems Principles (SOSP), page 153–167, New York, NY, USA, 2017. Association for Computing Machinery.

[8] Brendan Cully, Geoffrey Lefebvre, Dutch Meyer, Mike Feeley, Norm Hutchinson, and Andrew Warfield. Remus: High Availability via Asynchronous Virtual Machine Replication. In USENIX Symposium on Networked Systems Design and Implementation (NSDI), San Francisco, CA, April 2008. USENIX Association.

[9] Jeffrey Dean and Luiz André Barroso. The Tail at Scale. Communications ofthe ACM, 56:74–80, 2013.

[10] Giuseppe DeCandia, Deniz Hastorun, Madan Jampani, Gunavardhan Kakulapati, Avinash Lakshman, Alex Pilchin, Swaminathan Sivasubramanian, Peter Vosshall, and Werner Vogels. Dynamo: amazon’s highly available key-value store. SIGOPS Oper. Syst. Rev., 41(6):205–220, October 2007.

[11] Christina Delimitrou and Christos Kozyrakis. Quasar: resource-efficient and QoS-aware cluster management. SIGPLAN Not., 49(4):127–144, February 2014.

[12] Uber Engineering. DragonCrawl: Generative AI for High-Quality Mobile Testing, April 2024. https://ww w.uber.com/en-CA/blog/generative-ai-for-h igh-quality-mobile-testing/.

[13] Xiaobo Fan, Wolf-Dietrich Weber, and Luiz André Barroso. Power provisioning for a warehouse-sized computer. In The 34th ACM International Symposium on Computer Architecture, 2007.

[14] Daniel Ford, François Labelle, Florentina I. Popovici, Murray Stokely, Van-Anh Truong, Luiz Barroso, Carrie Grimes, and Sean Quinlan. Availability in globally distributed storage systems. In USENIX Symposium on Operating Systems Design and Implementation (OSDI), page 61–74, USA, 2010. USENIX Association.

[15] Phillipa Gill, Navendu Jain, and Nachiappan Nagappan. Understanding network failures in data centers: measurement, analysis, and implications. SIGCOMM Comput. Commun. Rev., 41(4):350–361, August 2011.

[16] Google. Google Cloud Platform, Sep 2025. https: //cloud.google.com/.

[17] Albert Greenberg, James R Hamilton, Navendu Jain, Srikanth Kandula, Changhoon Kim, Parantap Lahiri, David A Maltz, Parveen Patel, and Sudipta Sengupta. Vl2: A scalable and flexible data center network. In Proceedings of the ACM SIGCOMM Conference, pages 51–62, 2009.

[18] Trinabh Gupta, Joshua B. Leners, Marcos K. Aguilera, and Michael Walfish. Improving availability in distributed systems with failure informers. In USENIX Symposium on Networked Systems Design and Implementation (NSDI), pages 427–441, Lombard, IL, April 2013. USENIX Association.

[19] Benjamin Hindman, Andy Konwinski, Matei Zaharia, Ali Ghodsi, Anthony D. Joseph, Randy Katz, Scott Shenker, and Ion Stoica. Mesos: a platform for finegrained resource sharing in the data center. In USENIX Symposium on Networked Systems Design and Implementation (NSDI), page 295–308, USA, 2011. USENIX Association.

[20] Peng Huang, Chuanxiong Guo, Lidong Zhou, Jacob R. Lorch, Yingnong Dang, Murali Chintalapati, and Randolph Yao. Gray Failure: The Achilles’ Heel of Cloud-Scale Systems. In Workshop on Hot Topics in Operating Systems (HotOS), page 150–155, New York, NY, USA, 2017. Association for Computing Machinery.

[21] Kimberley Keeton, Cipriano Santos, Dirk Beyer, Jeffrey Chase, and John Wilkes. Designing for disasters. In USENIX Conference on File and Storage Technologies (FAST), San Francisco, CA, March 2004. USENIX Association.

[22] Kimberly Keeton, Dirk Beyer, Ernesto Brau, Arif Merchant, Cipriano Santos, and Alex Zhang. On the road to recovery: restoring data after disasters. SIGOPS Oper. Syst. Rev., 40(4):235–248, April 2006.

[23] Tanvir Ahmed Khan, Nathan Brown, Akshitha Sriraman, Niranjan K Soundararajan, Rakesh Kumar, Joseph Devietti, Sreenivas Subramoney, Gilles A Pokam, Heiner Litz, and Baris Kasikci. Twig: Profile-guided btb prefetching for data center applications. In IEEE/ACM International Symposium on Microarchitecture (MI-CRO), 2021.

[24] Tanvir Ahmed Khan, Dexin Zhang, Akshitha Sriraman, Joseph Devietti, Gilles Pokam, Heiner Litz, and Baris Kasikci. Ripple: Profile-guided instruction cache replacement for data center applications. In International Symposium on Computer Architecture (ISCA), pages 734–747, 2021.

[25] Kraken library. Kraken, Sep 2025. https://github .com/uber/kraken.

[26] Kubernetes. Production-Grade Container Orchestration, Sep 2023. https://kubernetes.io.

[27] Kubernetes documentation. kubelet, Sep 2025. https: //kubernetes.io/docs/reference/command-lin e-tools-reference/kubelet/.

[28] Kubernetes documentation. Kubernetes Pods, Sep 2025. https://kubernetes.io/docs/concepts/worklo ads/pods/.

[29] I-Ting Angelina Lee, Zhizhou Zhang, Abhishek Parwal, and Milind Chabbi. The tale of errors in microservices. Proc. ACM Meas. Anal. Comput. Syst., 8(3), December 2024.

[30] Joshua B. Leners, Hao Wu, Wei-Lun Hung, Marcos K. Aguilera, and Michael Walfish. Detecting failures in distributed systems with the Falcon spy network. In ACM Symposium on Operating Systems Principles (SOSP), page 279–294, New York, NY, USA, 2011. Association for Computing Machinery.

[31] Bingzhe Liu, Colin Scott, Mukarram Tariq, Andrew Ferguson, Phillipa Gill, Richard Alimi, Omid Alipourfard, Deepak Arulkannan, Virginia Jean Beauregard, Patrick Conner, P. Brighten Godfrey, Xander Lin, Joon Ong, Mayur Patel, Amr Sabaa, Arjun Singh, Alex Smirnov, Manish Verma, Prerepa V Viswanadham, and Amin Vahdat. CAPA: An architecture for operating cluster networks with high availability. In USENIX Symposium on Networked Systems Design and Implementation (NSDI), pages 1995–2010, Santa Clara, CA, April 2024. USENIX Association.

[32] David Lo, Liqun Cheng, Rama Govindaraju, Parthasarathy Ranganathan, and Christos Kozyrakis. Heracles: improving resource efficiency at scale. In International Symposium on Computer Architecture (ISCA), page 450–462, New York, NY, USA, 2015. Association for Computing Machinery.

[33] Jonathan Mace, Peter Bodik, Rodrigo Fonseca, and Madanlal Musuvathi. Retro: Targeted resource management in multi-tenant distributed systems. In USENIX Symposium on Networked Systems Design and Implementation (NSDI), pages 589–603, Oakland, CA, May 2015. USENIX Association.

[34] Juan Marcano, Ashish Samant, Kai Song, Lingchao Chen, Kaelan Mikowicz, Tim Smyth, Mengdie Zhang, Ali Zamani, Arturo Bravo Rovirosa, Sowjanya Puligadda, Srikanth Prodduturi, and Mayank Bansal. Scaling Mobile Chaos Testing with AI-Driven Test Execution. In International Conference on Software Engineering (ICSE), 2026.

[35] Jason Mars, Lingjia Tang, Robert Hundt, Kevin Skadron, and Mary Lou Soffa. Bubble-up: increasing utilization in modern warehouse scale computers via sensible colocations. In IEEE/ACM International Symposium on Microarchitecture (MICRO), page 248–259, New York, NY, USA, 2011. Association for Computing Machinery.

[36] Justin J. Meza, Thote Gowda, Ahmed Eid, Tomiwa Ijaware, Dmitry Chernyshev, Yi Yu, Md Nazim Uddin, Rohan Das, Chad Nachiappan, Sari Tran, Shuyang Shi, Tina Luo, David Ke Hong, Sankaralingam Panneerselvam, Hans Ragas, Svetlin Manavski, Weidong Wang, and Francois Richard. Defcon: Preventing Overload with Graceful Feature Degradation. In USENIX Symposium on Operating Systems Design and Implementation (OSDI), pages 607–622, Boston, MA, July 2023. USENIX Association.

[37] Microsoft Corp. Microsoft Azure: Cloud Computing Services, Sep 2025. https://azure.microsoft.co m/.

[38] Amirhossein Mirhosseini, Akshitha Sriraman, and Thomas F. Wenisch. Enhancing server efficiency in the face of killer microseconds. In International Symposium on High-Performance Computer Architecture (HPCA), pages 185–198. IEEE, 2019.

[39] Jeffrey C. Mogul and K. K. Ramakrishnan. Eliminating receive livelock in an interrupt-driven kernel. ACM Trans. Comput. Syst., 15(3):217–252, August 1997.

[40] Suman Nath, Haifeng Yu, Phillip B. Gibbons, and Srinivasan Seshan. Subtleties in tolerating correlated failures in wide-area storage systems. In USENIX Symposium on Networked Systems Design and Implementation (NSDI), page 17, USA, 2006. USENIX Association.

[41] Oracle Corp. Oracle Cloud Infrastructure (OCI), Sep 2025. https://www.oracle.com/cloud/.

[42] Presto documentation. Presto, Sep 2025. https://pr estodb.io/.

[43] Bianca Schroeder and Garth A. Gibson. Disk failures in the real world: What does an MTTF of 1,000,000 hours mean to you? In USENIX Conference on File and Storage Technologies (FAST), San Jose, CA, February 2007. USENIX Association.

[44] Bianca Schroeder, Eduardo Pinheiro, and Wolf-Dietrich Weber. Dram errors in the wild: a large-scale field study. In International Joint Conference on Measurement and Modeling of Computer Systems (SIGMETRICS), page 193–204, New York, NY, USA, 2009. Association for Computing Machinery.

[45] Shixin Song, Tanvir Ahmed Khan, Sara Mahdizadeh Shahri, Akshitha Sriraman, Niranjan K Soundararajan, Sreenivas Subramoney, Daniel A. Jiménez, Heiner Litz, and Baris Kasikci. Thermometer: profile-guided btb replacement for data center applications. In International Symposium on Computer Architecture (ISCA), page 742–756, 2022.

[46] Spark documentation. Unified engine for large-scale data analytics, Sep 2025. https://spark.apache.o rg/.

[47] Akshitha Sriraman and Abhishek Dhanotia. Accelerom eter: Understanding acceleration opportunities for data center overheads at hyperscale. In International Conference on Architectural Support for Programming Languages and Operating Systems (ASPLOS), page 733–750. Association for Computing Machinery, 2020.

[48] Akshitha Sriraman, Abhishek Dhanotia, and Thomas F. Wenisch. Softsku: Optimizing server architectures for microservice diversity @scale. In International Symposium on Computer Architecture (ISCA), page 513–526. Association for Computing Machinery, 2019.

[49] Akshitha Sriraman and Thomas F Wenisch. µTune: Auto-Tuned Threading for OLDI Microservices. In USENIX conference on Operating Systems Design and Implementation (OSDI), 2018.

[50] Lilia Tang, Chaitanya Bhandari, Yongle Zhang, Anna Karanika, Shuyang Ji, Indranil Gupta, and Tianyin Xu. Fail through the Cracks: Cross-System Interaction Failures in Modern Cloud Systems. In European Conference on Computer Systems (EuroSys), page 433–451, New York, NY, USA, 2023. Association for Computing Machinery.

[51] Dean M Tullsen, Susan J Eggers, and Henry M Levy. Simultaneous multithreading: maximizing on-chip parallelism. In 25 years of the international symposia on Computer architecture (selected papers), pages 533– 544, 1998.

[52] Uber Engineering Blog. Migrating Uber’s Compute Platform to Kubernetes: A Technical Journey, Sep 2023. https://www.uber.com/blog/migrating-ubers -compute-platform-to-kubernetes-a-technic al-journey/.

[53] Uber Engineering Blog. Up: Portable Microservices Ready for the Cloud, Sep 2023. https://www.uber.c om/en-DK/blog/up-portable-microservices-r eady-for-the-cloud.

[54] Abhishek Verma, Luis Pedrosa, Madhukar R. Korupolu, David Oppenheimer, Eric Tune, and John Wilkes. Largescale cluster management at Google with Borg. In Proceedings ofthe European Conference on Computer Systems (EuroSys), Bordeaux, France, 2015.

[55] Carl A. Waldspurger. Memory resource management in vmware esx server. SIGOPS Oper. Syst. Rev., 36(SI):181–194, December 2003.

[56] Zibo Wang, Pinghe Li, Chieh-Jan Mike Liang, Feng Wu, and Francis Y. Yan. Autothrottle: A Practical Bi-Level Approach to Resource Management for SLO-Targeted Microservices. In USENIX Symposium on Networked Systems Design and Implementation (NSDI), pages 149– 165, Santa Clara, CA, April 2024. USENIX Association.

[57] Timothy Wood, Emmanuel Cecchet, K.K. Ramakrishnan, Prashant Shenoy, Jacobus Van der Merwe, and Arun Venkataramani. Disaster Recovery as a Cloud Service: Economic Benefits & Deployment Challenges. In USENIX Workshop on Hot Topics in Cloud Computing (HotCloud), Boston, MA, June 2010. USENIX Association.

[58] Renyu Yang, Yang Zhang, Peter Garraghan, Yihui Feng, Jin Ouyang, Jie Xu, Zhuo Zhang, and Chao Li. Reliable

computing service in massive-scale systems through rapid low-cost failover. IEEE Transactions on Services Computing, 10(6):969–983, 2017.

[59] YARN Federation . Apache Hadoop YARN, Sep 2025. https://hadoop.apache.org/docs/stable/hado op-yarn/hadoop-yarn-site/YARN.html.

[60] YARPC library. YARPC, Sep 2025. https://pkg.go .dev/go.uber.org/yarpc.

[61] Ennan Zhai, Ang Chen, Ruzica Piskac, Mahesh Balakrishnan, Bingchuan Tian, Bo Song, and Haoliang Zhang. Check before You Change: Preventing Correlated Failures in Service Updates. In USENIX Symposium on Networked Systems Design and Implementation (NSDI), pages 575–589, Santa Clara, CA, February 2020. USENIX Association.

[62] Ennan Zhai, Ruichuan Chen, David Isaac Wolinsky, and Bryan Ford. Heading off correlated failures through independence-as-a-service. In USENIX Symposium on Operating Systems Design and Implementation (OSDI), page 317–334, USA, 2014. USENIX Association.

[63] Shenglin Zhang, Ying Liu, Weibin Meng, Zhiling Luo, Jiahao Bu, Sen Yang, Peixian Liang, Dan Pei, Jun Xu, Yuzhi Zhang, Yu Chen, Hui Dong, Xianping Qu, and Lei Song. PreFix: Switch Failure Prediction in Datacenter Networks. Proc. ACM Meas. Anal. Comput. Syst., 2(1), April 2018.

[64] Yunqi Zhang, George Prekas, Giovanni Matteo Fumarola, Marcus Fontoura, Inigo Goiri, and Ricardo Bianchini. History-Based Harvesting of Spare Cycles and Storage in Large-Scale Datacenters. In USENIX Sympo sium on Operating Systems Design and Implementation (OSDI), pages 755–770, 2016.

[65] Zhizhou Zhang, Murali Krishna Ramanathan, Prithvi Raj, Abhishek Parwal, Timothy Sherwood, and Milind Chabbi. CRISP: Critical path analysis of Large-Scale microservice architectures. In USENIX Annual Technical Conference (USENIX ATC), pages 655–672, Carlsbad, CA, July 2022. USENIX Association.

[66] Xiang Zhou, Xin Peng, Tao Xie, Jun Sun, Chao Ji, Wenhai Li, and Dan Ding. Fault Analysis and Debugging of Microservice Systems: Industrial Survey, Benchmark System, and Empirical Study. IEEE Transactions on Software Engineering, 47(2):243–260, 2021.