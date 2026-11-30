USENIX

THE ADVANCED COMPUTING SYSTEMS ASSOCIATION

## KrakenGuard: Towards Fine-Grained eBPF Isolation

Jainil Patel, IIT Roorkee; Lucas Graeff Buhl-Nielsen, Quantco; Adrien Ghosn, Microsoft; Marios Kogias, Imperial College London

https://www.usenix.org/conference/nsdi26/presentation/patel

# This paper is included in the Proceedings of the 23rd USENIX Symposium on Networked Systems Design and Implementation.

May 4–6, 2026 • Renton, WA, USA

ISBN 978-1-939133-54-0

Open access to the Proceedings of the 23rd USENIX Symposium on Networked Systems Design and Implementation is sponsored by

King Abdullah University of

Science and Technology

# KRAKENGUARD: Towards Fine-Grained eBPF Isolation

Jainil Patel<sup>∗</sup> IIT Roorkee

Lucas Graeff Buhl-Nielsen Quantco

Adrien Ghosn Microsoft

Marios Kogias Imperial College London

## Abstract

eBPF is a powerful in-kernel virtual machine that enables dynamic, safe extensions to operating system kernels. Despite the guarantees provided by its in-kernel verifier, eBPF’s access control model remains coarse-grained, relying on broad Linux capabilities, such as CAP\_BPF. Once granted, these allow unrestricted loading of eBPF programs to different kernel hooks. This poses serious security risks in multi-tenant or untrusted environments, where a compromised or malicious process can misuse eBPF to trace sensitive activity, access kernel memory, or disrupt system behavior. While existing verification ensures safety properties, it cannot enforce finegrained constraints on what programs can do.

We present KRAKENGUARD, a trusted user-space manager that enforces fine-grained, policy-driven constraints on eBPF bytecode at load time. Using symbolic execution, it checks all program paths for compliance with policies on helper usage, memory accesses, and return values. It enables safe delegation of program loading by unprivileged processes and detects cross-program interference to ensure safe co-location of eBPF programs on the same host.

We show that KRAKENGUARD can block the misuse of restricted helpers, unauthorized memory and map access, and unsafe packet modifications in real-world eBPF programs, while also being able to detect existing CVEs. As a use case, we implement an XDP-as-a-Service application that securely runs XDP programs belonging to different tenants directly on the host interface after guaranteeing they cannot do anything malicious and that they do not interfere with each other.

## 1 Introduction

The extended Berkeley Packet Filter (eBPF) [14] is a powerful in-kernel virtual machine that allows the safe execution of user-defined programs within the operating system kernel. Originally developed for low-overhead packet filtering, eBPF rapidly evolved into a general-purpose mechanism for observability [42, 43], networking [13, 44], and security enforcement [13, 19] in modern systems [48]. Today, it underpins core functionalities in leading infrastructure projects such as Cilium for Kubernetes networking [7], Meta’s load balancer Katran [46], and Cloudflare’s load balancer Unimog [36], while hyperscalers such as Meta and Google run tens of eBPF programs in their production servers [48]. Its integration into major cloud providers and operating systems, including Linux, Windows [37], and several BSD variants [35], has made eBPF one of the most pervasive kernel extensibility and instrumentation technologies in production. This widespread adoption is driven by eBPF’s ability to dynamically and safely extend kernel behavior without modifying kernel code. Strong safety guarantees, such as memory safety, guaranteed termination, and restricted kernel interaction, are enforced through static verification at load time by the in-kernel verifier [16].

As eBPF’s adoption scales across diverse infrastructure environments, robust orchestration and lifecycle management tools are increasingly needed. Traditional methods of deploy ing and managing eBPF programs, often manual and hostspecific, struggle to meet the demands of complex, large-scale, dynamic, or even multi-tenant systems. In response, new management frameworks emerged to streamline eBPF operations at scale. For example, bpfman [3] is an open-source eBPF manager designed to simplify the deployment, modification, and monitoring of eBPF programs across both standalone Linux hosts and Kubernetes clusters. Similarly, Meta has developed NetEdit [51], a production-grade orchestration platform that manages the composition, deployment, and lifecycle of eBPF-based network functions across thousands of servers. These developments highlight a shift towards structured eBPF management, where orchestration platforms not only enhance operational efficiency but also serve as critical components for enforcing security, ensuring compliance, and maintaining system stability in complex, distributed environments.

Despite the existence of eBPF managers and eBPF’s wide adoption, the eBPF security model remains fundamentally coarse-grained. The prevailing permission structure grants privileges at the process or container level, relying on capabilities [6,25], e.g., CAP\_BPF, which – once granted – allow unrestricted access to attach, modify, and run eBPF programs. This “all-or-nothing” model creates a substantial security blind spot, especially in multi-tenant or containerized environments where a process with sufficient capabilities can misuse eBPF to exfiltrate data, trace sensitive execution paths, or disrupt kernel behavior. A growing body of research and incident reports [10, 38, 59, 65] demonstrates how malicious or buggy eBPF programs can exploit their privileges to undermine system security, e.g., achieving container escapes. The lack of a fine-grained and robust isolation or security-enforcing mechanism allows only privileged processes/users to leverage eBPF benefits, while unprivileged ones are either completely unable to use eBPF or have to resort to expensive workarounds to guarantee isolation that harm performance, e.g., run eBPF on virtual interfaces.

We believe there is an emerging need for a new type of trusted eBPF manager that can apply security and isolation policies at program load time. Such a trusted manager can run in userspace with elevated privileges to load eBPF programs and work complementarily to the kernel. It can use more elaborate and compute-heavy techniques to test and verify fine-grained policies, while the kernel verifier focuses purely on liveness and safety properties. Non-privileged applications that need to load an eBPF program communicate directly with the trusted manager and delegate loading, while the manager ensures the program is safe to load according to the policies and access rights of the communicating process before loading it. Such an approach follows similar trends towards retrofitting a micro-kernel design to Linux [60, 71], without increasing the complexity of the in-kernel verifier [64].

The insight behind the proposed approach stems from a distinctive feature of eBPF that enables rigorous static analysis. All eBPF programs must pass a verification process before being loaded. The in-kernel verifier performs bounded loop analysis, checks memory safety, ensures type correctness, and enforces control flow constraints to guarantee that eBPF programs terminate safely and do not corrupt kernel state. To satisfy this mandatory step, eBPF developers, intentionally or through long trial-and-error efforts, provide a strong foundation upon which additional, more precise static analyses can be layered. Unlike general-purpose code, eBPF bytecode operates within a tightly controlled execution model, making it well-suited for advanced formal reasoning. As a result, static analysis tools can check for higher-level security, compliance, correctness, and interference properties without requiring any further help from eBPF programmers.

We design KRAKENGUARD<sup>1</sup>, to our knowledge, the first eBPF security manager that refines eBPF’s access control model by applying fine-grained policies for eBPF programs at load time. KRAKENGUARD leverages exhaustive symbolic execution to explore all execution paths of an eBPF program for any potential input and checks those against a given set of policies. These policies govern: (1) how a program can access and modify its input, e.g., the parts of a packet an XDP [33] program can read or write; (2) the program’s interactions with the kernel and userspace, e.g., its allowed eBPF helpers and eBPF maps; (3) the program’s interference with other collocated eBPF programs, e.g., guaranteeing it is impossible for two programs to access the same memory, thus ensuring isolation by proving the lack of interference.

We build KRAKENGUARD on top of KLEE [53], a symbolic execution engine for LLVM IR. KRAKENGUARD receives eBPF bytecode and can apply policies that constrain and/or refine: (i) eBPF helpers, (ii) return values, (iii) eBPF maps, and (iv) memory accesses, either for the entire program or conditionally for certain execution paths based on previous program actions.

We use KRAKENGUARD with a variety of eBPF programs from academic papers and the Linux kernel, and implement a range of security policies to demonstrate its practicality. KRAKENGUARD’s execution times commonly remain below 30 seconds, even for relatively complex eBPF programs. We show that KRAKENGUARD can prevent well-known CVEs that depend on offensive eBPF features, but also CVEs that target vulnerabilities in the kernel verifier [8–11], thus working complementarily to the kernel verifier toward a defensein-depth solution. Going one step further, we suggest that KRAKENGUARD can be used not only to strengthen isolation, but also to improve the performance of eBPF execution in a containerized environment. We implement an XDP-as-a-Service application that allows containers to download and safely run XDP programs on the host interface, thus achieving native performance, while ensuring that these programs cannot interfere with each other nor can they harm the host despite the lack of other isolation mechanisms.

## 2 eBPF: Guarantees and Shortcomings

Despite eBPF gaining traction with a wide range of powerful use cases, its availability in multi-tenant environments remains challenging [40, 41]. In this section, we first briefly describe how eBPF works and its main use cases; then, we analyze the existing state-of-the-art mechanisms for eBPF access control and confinement. We explain what can go wrong with the existing isolation mechanisms, both from a security and performance point of view, and motivate the need for a better and more fine-grained approach to eBPF isolation.

## 2.1 eBPF in the Linux Kernel

eBPF was introduced in the Linux kernel in 2014 as a means to enable safe and efficient execution of user-defined bytecode within kernel space. eBPF depends on a powerful virtual machine. Programmers usually write eBPF programs in high level languages that are then compiled down to eBPF bytecode and loaded into the kernel. As part of the loading phase, an in-kernel verification process ensures safety (e.g., no loops or invalid memory access) and just-in-time (JIT) compilation improves performance. For more complex functionality and interaction with the rest of the system, eBPF programs use eBPF helpers, i.e., built-in kernel functions. Examples of helpers are bpf\_csum\_diff() to implement checksums or bpf\_probe\_write\_user() to write to userspace memory. To manage state across different programs and program invocations, and to communicate with userspace, eBPF programs use eBPF maps [2]. Depending on the use case, there are different types of maps, ranging from simple key-value store interfaces, e.g., BPF\_MAP\_TYPE\_ARRAY [28], to more complicated ones, such as BPF\_MAP\_TYPE\_PROG\_ARRAY [29], used to manage eBPF tail-calls from one program to another.

<table><tr><td>Tool/ Solution</td><td>Helper Function</td><td>Map</td><td>Data Access</td><td>Cross Program Analysis</td><td>Memory Safety Guarantee</td><td>Type of Approach</td></tr><tr><td>Current Linux Permission Model</td><td>X</td><td>X</td><td>X</td><td>X</td><td>X</td><td>Load-Time</td></tr><tr><td>BPF Token [5]</td><td>X</td><td> $\triangle$ </td><td>X</td><td>X</td><td>X</td><td>Load-Time</td></tr><tr><td rowspan="3">CapBits [59]</td><td></td><td>(type of Maps, not specific)</td><td></td><td></td><td></td><td></td></tr><tr><td> $\checkmark$ </td><td> $\triangle$ </td><td>X</td><td>X</td><td>X</td><td>Runtime</td></tr><tr><td></td><td>(type of Maps, not specific)</td><td></td><td></td><td></td><td></td></tr><tr><td>BeeGuard [54]</td><td>√</td><td> $\triangle$ </td><td>△</td><td>X</td><td>X</td><td>Load-Time</td></tr><tr><td>KRAKENGUARD</td><td>√</td><td> $\checkmark$ </td><td>√</td><td>√</td><td>√</td><td>Load-Time</td></tr></table>

×: Completely unavailable, ✓: Provides solid guarantees, △: Partially supported (not exact/inaccurate)  
Table 1: Comparison of different eBPF access management approaches and their features.

eBPF programming follows an event-driven model with eBPF programs being attached to different hooks inside the kernel, thus supporting different use cases. For example, Linux provides hooks throughout the networking stack (XDP [61], TC, and SOCK hooks) with eBPF programs implementing functionalities such as network functions (NFs), e.g., load balancing [46,80], quality of service, traffic shaping, and stack configurations [51, 67]. Outside of networking, eBPF is used in tracing (e.g., via kprobes, uprobes, and tracepoints), performance monitoring (e.g., perf\_events), and security (e.g., via LSM hooks to enforce policies).

## 2.2 eBPF Access Control

eBPF access control is coarse-grained and remains so, despite the efforts to refine it. eBPF enforces access control through Linux capabilities [6, 25], which are generic permissions that govern what a process can do. The kernel uses these capabilities to restrict which processes can load and attach eBPF programs and which eBPF hooks each process can use. Processes with the CAP\_SYS\_ADMIN capability have access to all eBPF features, but this comes with many other strong privileges that can be dangerous in containerized environments. Thus, newer kernel versions starting from Linux 5.6 introduced dedicated eBPF and domain-specific capabilities. Loading eBPF programs requires CAP\_BPF, using network-related hooks requires CAP\_NET\_ADMIN, while attaching monitoring and perf probes can be enabled through CAP\_PERFMON.

Even after the addition of more capabilities, though, eBPF access control remains close to an “all-or-nothing” approach. For example, a process with CAP\_BPF and CAP\_PERFMON can load any tracing program, observe the behavior of any other process in the system, and abuse helpers such as bpf\_probe\_- read\_kernel() and bpf\_probe\_read\_user() to read arbitrary memory. Section 2.3 describes such attack scenarios in more detail. Given that CAP\_BPF cannot be namespaced or sandboxed, it is impossible to ensure that such programs only read memory belonging to processes in a given namespace.

Acknowledging the problem, the research and kernel communities have proposed solutions to provide more finegrained access control to the eBPF subsystem, but only partially support features desired for multi-tenancy. Bpftoken [5] allows for delegating a subset of eBPF functionality from a privileged system-wide daemon to a trusted unprivileged application. Yet, bpftoken is limited to functionalities accessed through the bpf() syscall. Hence, it can only restrict an unprivileged application from loading certain kinds of programs or using eBPF maps. CapBits [59] uses the eBPF LSM subsystem [4] to implement fine-grained access control for eBPF features. However, it depends on expensive runtime checks, which can harm performance for syscall-heavy or eBPF-heavy use cases, and requires extensive kernel modifications. Another work, BeeGuard [54], enforces policies on eBPF programs before they are loaded and constrains helper functions and memory accesses based on static analysis and natural language processing. Yet, it is an approximate solution that cannot provide strong guarantees.

Table 1 lists the available proposals for managing eBPF permissions along with their provided features, and explains how these permissions are applied at runtime or program load time. All systems, apart from the current Linux implementation, can restrict access to helpers. BpfToken and CapBits can only restrict access to different map types, but not specific maps identified by name. BeeGuard does so, but suffers from accuracy issues due to a lack of solid verification and isolation strategy. BeeGuard is the only tool that attempts to constrain the data accesses performed by the eBPF program, e.g., how an XDP program accesses different parts of a packet, but with a similar lack of strong guarantees due to its NLP-based approach. KRAKENGUARD is the only solution that restricts access to maps identified by names and constrains data accesses in a fine-grained manner. It also goes beyond by providing cross-program analysis, identifying interference across different programs, and providing memory safety guarantees by applying the principle of least privilege, which limits what an eBPF program can do and which parts of memory it can access, achieved via static analysis at load time.

<table><tr><td>Helper Function</td><td>Offensive Capability</td></tr><tr><td>bpf_probe_write_user</td><td>Write to user space memory</td></tr><tr><td>bpf_probe_read_user</td><td>Read user space memory</td></tr><tr><td>bpf_override_return</td><td>Override kernel function return value</td></tr><tr><td></td><td>bpf_map_get_fd_by_id Get map file descriptor (for tampering)</td></tr><tr><td>bpf_send_signal</td><td>Send signals to processes</td></tr></table>

Table 2: List of eBPF helper functions and their offensive capabilities.

## 2.3 eBPF-based Attacks

To demonstrate that using eBPF in its current form requires full trust in the application loading the program, despite the inkernel verifier, and it is therefore unsuitable for multi-tenant or untrusted environments, we present a few attack scenarios illustrating how eBPF features can be used offensively. These scenarios represent large classes of attacks indicating that the current job of the in-kernel verifier is to guarantee liveness and safety in the presence of non-malicious eBPF programs. We show how malicious programs that pass the verifier can mount attacks, e.g., escape container boundaries or cause Denial of Service, with or even without exploiting verifier bugs.

Container escape: The ability to call any helper function provides a toolset of offensive abilities that can lead to privilege escalation [59]. Table 2 shows a sample list of helper functions and their offensive capability. The CVE-2022-42150 [11] includes a set of attacks that use eBPF helper functions to perform container escape. One such example is the attack on the kubelet process, which is Kubernetes’ node agent. In this attack, the attacker attaches a kernel return probe to the \_\_x64\_sys\_read() syscall, which executes whenever the read() syscall returns. The attack on the kubelet process uses bpf\_override\_return() and bpf\_- probe\_write\_user helper functions to override the syscall’s return value and inject a malicious YAML payload. This YAML payload is a Kubernetes Pod specification which gives SYS\_ADMIN privileges to the pod. The pod thus has the privilege to perform file system operations (e.g., mounting/unmounting), trace any process and update its memory, abuse exposed host directories, disable the host SELinux from a container [34], and even escape the container [6, 17, 18].

Map Tampering: Maps are an integral part of the eBPF ecosystem. Programs such as firewalls and load balancers use maps to store important configuration information, e.g., blacklisted IP addresses. Tracing and profiling programs use maps to store and send critical tracing information, such as system call arguments and stack traces to userspace applications. Larger eBPF applications such as datadog [12], tetragon [32], and cilium [7] use BPF\_MAP\_TYPE\_PROG\_ARRAY maps storing pointers to eBPF programs to implement tail calls.

Any process with sufficient privileges [25] can access and manipulate any eBPF map in the system via bpf\_map\_get\_- fd\_by\_id(), leading to map tampering attacks. In a firewall, such attacks allow the attacker to block ranges of IPs leading to Denial of Service or to whitelist dangerous endpoints, a first step towards more advanced attacks [59]. Access to maps that store tracing information can lead to silent data corruption in observability pipelines, information theft, or even enable bypassing kernel address space layout randomization (KASLR) [21, 59]. Tampering with tail calls enables an attacker to replace existing programs with malicious ones to circumvent network restrictions or install backdoors into the cluster [38].

Verifier escape: The eBPF verifier is not completely free of bugs [39, 56, 70, 72] and can be bypassed to load malicious programs in the kernel. CVE-2022-23222 [10] describes such a case. An eBPF program can exploit a bug in the verifier that does not prohibit arithmetic operations on certain OR\_NULL pointers in the eBPF code, such as the PTR\_TO\_MEM\_OR\_- NULL [30]. Using this vulnerability, attackers can gain out-ofbound read or write access to the kernel memory, given that eBPF programs are not further sandboxed or isolated after the in-kernel verifier endorses them. Other examples of such attacks are CVE-2020-8835 [8] and CVE-2021-4204 [9].

## 2.4 Performance Incentives

We also study the potential performance impact of existing approaches to isolate specifically XDP programs in a multitenant environment. The canonical approach to do so in a containerized deployment, e.g., on Kubernetes, is to attach the XDP program to the container’s virtual network interface. This way this program cannot interfere with the rest of the traffic on the host via the equivalent routing configuration, while any malicious traffic the program might generate will be dropped through host firewall mechanisms, e.g., using iptables.

We measure the performance drop when running an XDP program on a virtual interface versus running it directly on the host interface. For our experiment, we use a simple UDP echo server. In one case, we run a container and deploy the eBPF program on its virtual interface connected to a Linux bridge on one server and use another server as a client. In the other case, we run the same program attached to the host interface directly. Figure 1 shows the normalized through put of the eBPF-based UDP echo server during a 60-second window with 1000-byte payloads for the two experiment configurations. We observe that the throughput of the echo server decreases by more than 40% when attached to the virtual interface. This example motivates the need for a solution that enables containers to achieve native performance when deploying XDP programs, yet without forgoing the benefits of traffic isolation.

![](images/df5d2261bf5c1751fa49198ad7dc913c2955e05e7deb282b8115d48330cafe26.jpg)  
Figure 1: Throughput comparison for an XDP UDP echo server attached to a virtual interface versus attached directly to the host interface.

## 3 Design

Acknowledging the security risks and the potential performance degradation of running eBPF in a multi-tenant environment, we design KRAKENGUARD, a tool that enables an eBPF-as-a-Service model by providing the necessary infrastructure to securely isolate different eBPF programs coming from different tenants, e.g., unprivileged processes or containers. Instead of trying to enforce isolation based on hardware mechanisms, KRAKENGUARD depends on a set of security policies that describe what an eBPF program is or is not allowed to do and, through static analysis, ensures that the program abides by that policy at load time. Using the same mechanisms, KRAKENGUARD also goes beyond a single program and implements a cross-program analysis that detects interference among them, e.g., programs accessing the same memory, thus offering a holistic defense-in-depth solution.

Such an approach is only possible due to two unique characteristics of eBPF and how it is used inside the kernel. First, eBPF programs that satisfy the in-kernel verification process are amenable to further and more robust static analysis. As a result, we speculate that one can exhaustively enumerate all paths and all possible behavior for any input of a particular eBPF program. Second, given eBPF’s execution model, one can fully enumerate and capture an eBPF program’s interactions with the rest of the system. Programs are attached to specific hooks, manage well-defined state, and interact through maps. Enumerating all possible ways in which the program interacts with the system enables KRAKENGUARD to apply policies that confine or prevent these interactions with other programs, the kernel, or userspace processes.

![](images/02a2a21b3780a614dd0aab7f791a467a00257eccf6e5eda55d8752d0ad706433.jpg)  
Figure 2: KRAKENGUARD architecture. Unprivileged processes (gray boxes) communicate with the privileged eBPF manager (KRAKENGUARD) over a Unix socket. KRAKEN-GUARD receives policies from policy writers, runs the analysis, and finally loads the program into the kernel.

There are four different ways an eBPF program interacts with its environment, and KRAKENGUARD can impose constraints on all of them. Those are: (i) eBPF helpers, (ii) maps, (iii) return values, and (iv) input arguments. The input arguments correspond to kernel memory that the BPF program can read from and write to. Any other way the program tries to access system resources is considered illegal and will be flagged.

## 3.1 High-level Design

Figure 2 gives a high-level overview of KRAKENGUARD’s architecture. KRAKENGUARD runs as a high-privilege daemon and operates as a trusted eBPF manager. Unprivileged processes or containers that want to load eBPF programs communicate with KRAKENGUARD over a Unix or TCP socket and they send over the eBPF program they want to load as eBPF bytecode. KRAKENGUARD runs an analysis that checks the program against the set of policies provided by the system administrator or the users themselves. Given that KRAKENGUARD works as a centralized manager of all programs running on a host, it can also check the program against other programs loaded on the same machine to detect interference. If the analysis indicates that the program is safe to load, i.e., it does not violate the supplied policies or conflict with other programs, KRAKENGUARD loads it in the kernel.

Internally, KRAKENGUARD depends on a symbolic execution engine. Depending on the type of the eBPF program, KRAKENGUARD creates a symbolic input representing all potential values and through exhaustive symbolic execution, it exercises all potential paths of the program. For example, network-related programs, such as XDP or TC, take a packet as input whose headers and payload will be symbolic, i.e., they only take concrete values if they affect the program’s control flow. This way, KRAKENGUARD can reason separately for each execution path and check if it violates the provided policies. KRAKENGUARD assumes that the programs it attempts to load already satisfy the in-kernel verifier, hence exhaustive symbolic execution is likely possible. If that is not the case and the analysis does not terminate after a fixed amount of time, KRAKENGUARD refuses to load the program and returns a negative response.

## 3.2 Single-Program Policies

KRAKENGUARD allows for different types of policies that constrain the behavior of a program. We show how this is achieved through exhaustive symbolic execution and the benefits of this approach.

Restricting Helper Functions: Policies can define exactly which helpers an eBPF program is allowed to use. During symbolic execution, KRAKENGUARD keeps track of which helper functions are called given the specific symbolic input and reports an error whenever restricted helpers are used. Although it is possible to detect helper function calls through simpler static analysis of eBPF source code, approaches that do not use symbolic execution may be imprecise and prone to false negatives, potentially discarding programs that contain unreachable calls to these functions. For instance, a helper may appear in a branch that is never executed. This can be common as eBPF libraries grow in size and complexity [1,15].

Restricting Return Values: Depending on the program type, the return value of an eBPF program can be quite powerful. For example, XDP programs can drop or transmit packets based on that, i.e., XDP\_DROP or XDP\_TX. As a result, KRAK ENGUARD also tracks and can apply policies on the return value by specifying all allowed or restricted return values. During its analysis, KRAKENGUARD keeps track of all the return values across different execution paths, and if any of them is not permitted by the target policy, rejects the program.

Restricting Map Accesses: KRAKENGUARD policies also define the set of maps, identified by name, and the access rights for each of them that the eBPF program is allowed to use. The program can have Read, Write, or ReadWrite permissions. During the analysis, the symbolic execution engine initializes the maps in memory and tracks the memory allocated to each map. When the program tries to perform any memory operation, i.e., load or store, on that memory range, KRAKENGUARD checks the constraints and if they are not satisfied, it reports a violation. By doing so, KRAKENGUARD does not depend on identifying helper functions accessing maps, and can also handle pointer-based map accesses.

Restricting Memory Access: KRAKENGUARD can accurately track and restrict an eBPF program’s memory accesses, which is a key differentiating factor compared to prior work. This is useful both to catch malicious programs that try to exploit bugs in the in-kernel verifier and to apply the principle of least privilege on eBPF programs. KRAKENGUARD accepts eBPF programs that only access the memory necessary for their functionality and nothing more. For example, a monitoring program that is attached to the networking stack should not be allowed to modify network packets.

KRAKENGUARD assumes that the memory an eBPF program is allowed to access includes only maps and the kernel memory reachable as the program input, and it enables defining a precise subset of that memory to be accessible during program execution. We already discussed how to constrain map accesses. To constrain accesses to the program input, KRAKENGUARD uses relative memory ranges and associates access rights, i.e., Read and/or Write, for each of these ranges as a part of its policy. Using exhaustive symbolic execution, KRAKENGUARD checks any memory access a program is able to perform across all viable execution paths and ensures that this access falls within the allowed ranges with the correct access rights. If that is not the case, KRAKENGUARD aborts its execution and rejects the eBPF program.

To simplify the creation of meaningful and easy-to-express security policies, KRAKENGUARD allows the use of contextaware rules. For example, for network-related programs, rather than writing complicated and error-prone rules based on byte ranges, policy writers can use specific packet header fields to define their policies, such as the source and destination IP or port. Under the hood, KRAKENGUARD translates those rules into byte ranges. Currently, KRAKENGUARD supports these constraints only for network programs that have access to the packet data and cover only certain fields of the packet. This can be easily extended to cover other header fields, but also other kinds of programs.

We note that eBPF programs access memory either directly based on their logic or indirectly via the use of helpers. Many exploits leverage various kernel functions and eBPF helper functions to access out-of-bounds kernel memory. CVE-2022-23222 [10] which exploits bpf\_ringbuf\_output() and CVE-2021-4204 [9] which exploits bpf\_ringbuf\_submit() and bpf\_ringbuf\_discard() are such examples. KRAKENGUARD’s policies cover holistically any memory access, irrespective of where it comes from. To achieve this, KRAKENGUARD implements models for the eBPF helpers and kernel functions used by the program. Given that KRAKENGUARD assumes that the only reachable memory is maps and program input, it does not support helpers that directly access other kernel memory.

Conditional policies: KRAKENGUARD can also enforce all the previously described policies conditionally instead of globally across the entire program. The conditions depend either on previous actions or memory content. For example, an execution path of a program that accesses a particular map, e.g., a map holding secrets, should not be allowed to modify packet contents and send a packet out as this could lead to secret leaks. Another example with conditional policies on input content is the case of an XDP program belonging to a service listening to a specific TCP port. This program should only be able to access and modify certain parts of incoming packets if and only if these packets have the said destination port. Program actions that KRAKENGUARD uses as conditionals are map and memory accesses, and helper calls. Conditional policies enable KRAKENGUARD to implement a much more fine-grained analysis and express policies that are applied at an execution path granularity, which is a unique feature among all other available eBPF access control mechanisms.

## 3.3 Cross-Program Interference

Despite the per-program security policies that constrain what a program can do, there still might be cases where programs are not completely isolated. This might either be because the policies are incomplete, have bugs, or do not wish to restrict a certain functionality that leads to interference with other collocated programs. We consider that two programs interfere if they access the same key on shared eBPF maps and/or the same bytes of kernel memory, i.e., through their input. This interference might be expected and wanted, e.g., when deploying a chain of network functions (NFs) with each NF being a separate eBPF program, or unwanted, e.g., XDP programs belonging to different containers should not have access to the same traffic.

KRAKENGUARD can detect such interference between pro grams loaded on the same host by using the same mechanism of tracking map and memory accesses. It tracks the read and write sets for each program and each path and checks for overlaps in those sets. KRAKENGUARD can optionally check for interference only after ensuring that the program complies with the provided security policies.

## 4 Implementation

We build KRAKENGUARD on top of KLEE [53], a symbolic execution engine for LLVM. To support eBPF, we use and extend ebpf-se [45,63] to provide KLEE with symbolic implementations of eBPF helpers and maps. KRAKENGUARD includes 5529 lines of C++ and 2651 lines of Python: 3267 LOC for the eBPF-to-LLVM-IR lifter and related LLVM passes, 373 LOC for new ebpf-se models, 1889 LOC for KLEE modifications.

## 4.1 KRAKENGUARD Infrastructure

Controller: KRAKENGUARD depends on a Python controller that receives user requests to load eBPF programs and interfaces with the KRAKENGUARD engine that performs the analysis. The current controller is a stateless thin layer over the single-program and interference analysis, which receives programs along with their policy files over a Unix socket, performs the analysis, and if successful, loads the program. This decoupling enables the controller to be developed and evolve independently, hence adding new features, such as caching analysis results or maintaining a database of all loaded programs, does not require changes to the analysis engine.

" check\_http\_traffic ": {   
"type": " MEM\_CONDITION ",   
" memory\_condition ": { "dPort": 80 }   
},   
" process\_http\_packet ": {   
"type": "ACTION",   
" dependencies ": {   
"memory": [" check\_http\_traffic "],   
" previous\_actions ": [],   
" dependency\_logic ": "OR"   
},   
"actions": {   
" memory\_access ": [   
{   
"read -access": ["0-54"],   
"write -access": ["42 -54"]   
}   
],   
"map\_access": [],   
" helper\_access ": [],   
" return\_value ": []   
}   
}   
}  
Listing 1: Simple Policy Example: HTTP Traffic on Port 80

Policy language: KRAKENGUARD uses a JSON-based domain-specific language (DSL) to define policies. The DSL defines a set of rules. Each rule includes the actions the program is allowed to take, i.e., access ranges of memory and maps with specific access rights, call helper functions, and return values. Each rule can also define a set of conditionals. The conditionals can be either on the memory content at this point in execution or on previous actions taken. In the presence of multiple conditionals, KRAKENGUARD can join them either with a logical AND or a logical OR. For simplicity and code reuse, the DSL allows defining and naming memory conditionals separately. Listing 1 describes the structure of a sample KRAKENGUARD policy file. This file gives specific read and write access to the program input if the destination port is 80, does not allow any helper or map access since the equivalent sets are empty, and does not constrain the program’s return value. Concrete examples of rules can be seen in §5 and Appendix A. Also, Appendix B includes a full description of the policy language and the rule structure.

Once KRAKENGUARD receives the policy file, it parses and translates the rule set into a graph to use during symbolic execution. Each node in the graph is a rule and edges describe action dependencies. Rules that have conditionals on previous actions point to the rules that define those actions. Thus, global rules, i.e., ones without any dependencies, only have incoming edges. During that step, KRAKENGUARD performs a rule sanity check to identify potential rule conflicts or misconstructions.

Bytecode pre-processing: KRAKENGUARD accepts eBPF programs in ELF format, thus it does not require access to source code giving users the freedom to choose any programming language to implement their programs. Since KLEE operates on LLVM IR, though, KRAKENGUARD has to first lift the eBPF bytecode to LLVM IR. The lifter uses the LLVM API [26] and relies on libbpf to extract bytecode, program names, map definitions, and helper function names. It also parses relocation information from the ELF file to support correct handling of maps and helpers. To ensure its correctness, we validated the lifter by comparing the generated IR against the IR produced by the LLVM toolchain given the source code across a set of eBPF programs (Table 3).

KRAKENGUARD relies on an executor program to analyze the eBPF program with KLEE. The executor creates the symbolic eBPF program input, which varies based on the eBPF program type, initializes the required maps, and calls the main program function. Because each eBPF program differs in its inputs and used maps, the executor must be customized accordingly. To automate this, we use the jinja2 [20] template engine, which uses metadata from the eBPF lifter to produce the final customized executor program. This program is finally compiled to LLVM IR.

Before invoking KLEE, the executor IR and the lifted IR of the eBPF program must be combined. This requires several transformations: making functions externally visible, adding external declarations for helper functions, and resolving input types and function names to ensure compatibility at link time. We implement two LLVM passes to perform these transformations at the function and module levels. Finally, KRAKEN-GUARD links the transformed IR files using llvm-link [27] and runs the resulting IR directly in KLEE. Figure 3 provides an overview of KRAKENGUARD processing the input ELF file so it can be finally analyzed with KLEE. It describes the two IR parts and how KRAKENGUARD generates them, the helper LLVM passes, and how they are linked together.

eBPF Helpers: KRAKENGUARD aims to track policy violations that also come from eBPF helpers. To address this, KRAKENGUARD employs symbolic models for eBPF helpers that imitate their memory access patterns. We implemented these models by carefully inspecting the kernel implementation. Depending on the helper complexity, the exact kernel code could be used; here, we opted for model implementations for the use cases we explored.

![](images/a3d23fa03efe0f5b512324acbab21fe9b150db3c81be854c275c49efdbb9c599.jpg)  
Figure 3: Object code preparation workflow.

## 4.2 KRAKENGUARD Analysis

Single Program Analysis: KRAKENGUARD leverages two KLEE data structures to perform its single-program analysis. KLEE manages each allocated memory as a set of unique MemoryObjects [23], one for each memory allocation. Whenever there is a load or store on a particular address, KLEE translates this access to an offset in a MemoryObject. KRAK-ENGUARD maps the ranges defined in the memory access policies into ranges of MemoryObjects. KLEE also uses an ExecutionState object [22] to track metadata associated with a specific execution path. KRAKENGUARD extends this object to keep the set of actions a program has taken up until this point to be used during conditional policy checking. This list includes the names of rules that allowed the actions.

KRAKENGUARD needs to evaluate its set of rules every time the program makes a memory access (e.g., to a map or program input), calls an eBPF helper, or returns a value. We first describe the evaluation of rules without dependencies on previous program actions. The check of helper functions and return values is straightforward, as KRAKENGUARD searches for a rule that allows this particular helper or value. To check memory accesses, KRAKENGUARD translates the memory ranges and their access rights into SMT constraints and appends those to the existing set of constraints KLEE maintains and asks the solver to ensure that the memory access is allowed. KRAKENGUARD also translates the conditionals on memory content into SMT formulas and validates those in cases the rules have such a dependency before deciding if the rule applies. If no rule is found, the action is invalid and the analysis terminates. If there are matching rules, KRAK-ENGUARD adds the names of these rules in the list of taken actions maintained in the ExecutionState object.

For rules that have dependencies on previous actions, KRAKENGUARD first searches the list of taken actions. If the policy joins the dependencies with AND, KRAKENGUARD has to find all the names to proceed. Otherwise, finding a single name is enough. If the dependencies are satisfied, i.e., the described action has been taken, KRAKENGUARD proceeds with validating the rule as described in the previous paragraph. If the rule matches, it also adds that rule in the list of taken actions and proceeds with the analysis.

Cross-Program Analysis: KRAKENGUARD uses the same mechanism that intercepts all memory operations to detect cross-program interference. It tracks and compares the read and write sets of memory locations for each pair of programs. Naively doing so, i.e., collecting a set across all execution paths in a program, can lead to false positives. Instead, KRAK-ENGUARD compares the read and write sets for each execution path independently by analyzing programs in sequence, one after another, separated by a separator function which marks the boundary between two programs. For each execution path, KRAKENGUARD keeps the memory accesses of each program independently and then compares them for overlapping accesses. Note that the cross-program analysis works for pairs of programs. Thus, the controller can call this analysis multiple times if it wants to check potential conflicts among a set of different programs.

## 5 Evaluation

This section evaluates KRAKENGUARD and demonstrates its effectiveness in addressing real-world threats and isolating existing eBPF programs. Specifically, we show:

• how KRAKENGUARD can prevent existing attacks and CVEs including bugs in the in-kernel verifier (§5.1,§5.2);

• how KRAKENGUARD constrains programs that perform network packet manipulations (§5.3);

• what the memory overhead and execution time of using KRAKENGUARD are for real-world eBPF programs (§5.4);

• how to use KRAKENGUARD to implement eBPF-as-a Service for XDP programs (§5.5).

All experiments are conducted on a B16als\_v2 Azure virtual machine with 16 vCPUs, 32 GiB of RAM, and a 64 GiB NVMe SSD, running Ubuntu 24.04 LTS (kernel version 6.17.0-1008-azure).

## 5.1 Catching Offensive eBPF Features

To demonstrate how KRAKENGUARD can prevent offensive eBPF behavior and CVEs by restricting access to helper functions, we focus on CVE-2022-42150 [11].

First, we examine the ekubelet-leak.c program. As described in Section 2.3, this program attaches to the \_\_x64\_- sys\_read system call and executes each time read() returns. It can inject a malicious Kubernetes Pod specification, potentially granting root-level access to an attacker. The attack relies on two key helpers: bpf\_override\_return to modify the syscall’s return value, and bpf\_probe\_write\_user to inject the malicious payload. KRAKENGUARD blocks access to both helpers by precisely describing the list of allowed helpers and not including those. Listing 2 shows the equivalent policy file allowing only specific helpers and maps. It takes 0.26 seconds and 85.316 MiB of memory to check the 9 different execution paths for the target helpers.

![](images/6f713877eeff2d98648e71114f7a18739c68c8389faab6b2b1d9e5989b6f22d0.jpg)  
Listing 2: ekubelet-leak constraint file.

Second, we consider the rop.bpf.c offensive program. The program is an eBPF raw tracepoint handler that hijacks the read() system call in a target process. It extracts the system call arguments from the register state, writes the string "/bin/sh" into user memory, and scans the process’s libc for ROP gadgets, such as pop rdi, ret, and syscall. Using the discovered gadget addresses, it crafts a ROP chain directly onto the user stack by calling bpf\_probe\_write\_- user, setting up arguments and system call numbers so that, upon system call return, the process pivots to the ROP chain and executes execve("/bin/sh", NULL, NULL), effectively spawning a shell in the context of the victim process. With a similar policy file, we restrict the program from using the bpf\_probe\_write\_user helper function. The program takes 0.32 seconds and 95.540 MiB of memory to explore the 14 unique execution paths.

## 5.2 Catching Illegal Memory Accesses

We now show that KRAKENGUARD is effective in catching malicious eBPF programs that attempt to make out-of-bounds kernel memory accesses by exploiting bugs in the kernel verifier and helper functions. We focus on three proof-ofconcept (POC) implementations for CVE-2022-23222 [10],

CVE-2021-4204 [9] and CVE-2020-8835 [8]. The POC implementations consist of a combination of user-space code and malicious eBPF bytecode. The user-space program loads the bytecode and interacts with the eBPF program to trigger the attack. Before using KRAKENGUARD, we verified that each CVE was effective by loading the corresponding eBPF program into the kernel versions affected by that CVE. CVE-2022-23222 affects Linux kernel versions up to 5.15, CVE-2021-4204 affects Linux kernel versions up to 5.8.0, and CVE-2020-8835 affects versions from 5.5.0 to 5.6.1.

We then tried to load the same eBPF program through KRAKENGUARD. KRAKENGUARD successfully detected the out-of-bounds memory access and reported the exact location of the error. Note that for CVE-2022-23222 and CVE-2021- 4204 the illegal memory access happened via a helper, and KRAKENGUARD was still able to catch it. For CVE-2022- 23222 [10], the analysis took 0.22 seconds and used 75.465 megabytes of memory. Those numbers were 0.21 seconds and 73.398 megabytes, and 0.21 seconds and 68.773 megabytes for CVE-2021-4204 [9] and CVE-2020-8835 [8] respectively.

For comparison, we also used Prevail [57], a state-of-theart eBPF verifier which operates in user space, to attempt to detect these CVEs. Prevail successfully detected that the program for CVE-2020-8835 was unsafe. However, it was unable to verify the program for CVE-2022-23222 and CVE-2021-4204 due to its use of a BPF\_MAP\_TYPE\_RINGBUF map, which is not supported in Prevail.

## 5.3 Constraining Packet Processing Programs

To evaluate KRAKENGUARD’s ability to enforce more complex policies, we focus on packet-processing eBPF programs and specifically, Electrode [84] and Katran [46]. Katran is Meta’s high-performance Layer 4 load-balancing data plane built on eBPF, while Electrode uses eBPF to accelerate Multi-Paxos. We configure KRAKENGUARD to allow Electrode to read the first 118 bytes of a packet, covering the header and part of the payload containing operation metadata, and conditional write access to the same only when the UDP destination port is 12345, which is the port that Electrode uses. The application-level payload remains protected from modification. We also specify the list of maps along with their access rights and helpers the program is allowed to access. In our evaluation, KRAKENGUARD analyzed 21 execution paths for the FAST\_REPLY mode [84] in 0.46 seconds using 93.113 MiB of memory, and 77 execution paths for the FAST\_QUORUM\_PRUNE mode [84] in 28.30 seconds using 218.184 MiB of memory.

Similarly, we configure KRAKENGUARD to restrict Katran to reading and writing only the first 512 bytes of packet data, regardless of destination port or IP address. Since Katran is designed to support multiple services, we do not impose constraints on destination ports, but we limit access to the payload, as the full message content is not relevant to its operation. Similarly, we defined the exact maps and helpers the program is allowed to access after inspecting the code. KRAK-ENGUARD analyzes 109 execution paths for Katran in 0.98 seconds, using 91.547 MiB of memory. You can find the complete policy files used for both applications in Appendix A.

## 5.4 Performance Evaluation

We evaluate KRAKENGUARD’s performance using a variety of eBPF programs from academic papers and Linux kernel samples [24]. Table 3 presents the total runtime, maximum memory usage, number of unique paths explored, lines of code in the original eBPF program, and the number of instructions for each program, along with the KRAKENGUARD features used during the single-program analysis. We observe that all of the programs take less than 30 seconds to analyze, with the majority of them taking less than 1 second, while the memory requirements are less than a hundred megabytes.

We further explored the aspects that affect KRAKEN-GUARD’s execution time. We varied the complexity of policies by enabling and disabling constraints (H,M,P features in that table) but we did not notice any changes in the execution time, explored paths, or memory usage as these are affected by the eBPF only. We further investigated the increased execution time for electrode-katran (FAST\_QUORUM\_PRUNE) and identified that the SMT queries generated by this program are much more complex. The reason for that is that this program uses a symbolic index to look up in a map, hence the entire map is included in every query.

Table 4 includes the execution time for cross-program analysis. We chose Katran and Electrode (FAST\_QUORUM\_PRUNE and FAST\_REPLY) to demonstrate a real-world collocation scenario because these are the two most complex programs in our evaluation. Despite their complexity, we see that detecting cross-program interference requires approximately one minute.

## 5.5 Use Case: XDP as a Service

To show how KRAKENGUARD enables eBPF-as-a-service by enforcing per-program isolation policies and ensuring no interference between collocated programs at the load time, we revisit the use case described in Section 2.4, in which a container needs to run an XDP-based echo server. We consider a scenario in which two containers want to do that on the same host. The goal is to run the two XDP programs natively on the host for better performance, while KRAKENGUARD guarantees that (i) the program cannot do anything malicious that would otherwise be prevented in a containerized deployment, e.g., send traffic to destinations outside the container’s reach, and (ii) there is no interference between the two programs. KRAKENGUARD deals with the first requirement through perprogram policies and with the second through cross-program analysis.

<table><tr><td>Program</td><td>Time (s)</td><td>Memory (MiB)</td><td>Paths</td><td>LOC</td><td>Instructions</td><td>Features</td></tr><tr><td>Katran [46]</td><td>0.98</td><td>91.547</td><td>109</td><td>4244</td><td>53,630</td><td>H,M,P</td></tr><tr><td>Electrode (FAST_REPLY) [84]</td><td>0.46</td><td>93.113</td><td>21</td><td>589</td><td>8,696</td><td>H,M,P</td></tr><tr><td>Electrode (FAST_QUORUM_PRUNE) [84]</td><td>28.30</td><td>218.184</td><td>77</td><td>480</td><td>12,666</td><td>H,M,P</td></tr><tr><td>hXDP (firewall) [52]</td><td>0.34</td><td>81.266</td><td>10</td><td>686</td><td>11,165</td><td>H,M,P</td></tr><tr><td>Fluvia [47]</td><td>0.95</td><td>84.281</td><td>23</td><td>156</td><td>148,975</td><td>H,M,P</td></tr><tr><td>xdp_fwd_kernel [24]</td><td>0.28</td><td>79.688</td><td>5</td><td>157</td><td>5,545</td><td>H,M,P</td></tr><tr><td>xdp_tx_iptunnel [24]</td><td>0.32</td><td>79.488</td><td>10</td><td>176</td><td>8,375</td><td>H,M,P</td></tr><tr><td>CVE-2022-23222 [10]</td><td>0.22</td><td>75.465</td><td>X</td><td>85</td><td>X</td><td>D</td></tr><tr><td>CVE-2020-8835 [8]</td><td>0.21</td><td>68.773</td><td>X</td><td>181</td><td>X</td><td>D</td></tr><tr><td>CVE-2021-4204 [9]</td><td>0.21</td><td>73.398</td><td>X</td><td>123</td><td>X</td><td>D</td></tr><tr><td>ekubelet-leak.c [11]</td><td>0.25</td><td>85.316</td><td>9</td><td>404</td><td>15,377</td><td>H,D</td></tr><tr><td>rop.bpf.c [11]</td><td>0.32</td><td>95.540</td><td>14</td><td>380</td><td>17,202</td><td>H,D</td></tr></table>

H: Helper Function, M: Map Access, P: Packet Access, D: Malicious program detection  
×: Not reported because the analysis stopped when it detected the CVE

Table 3: Performance evaluation of various programs using KRAKENGUARD.
<table><tr><td>Program Pair</td><td>Time (s)</td><td>Memory (MiB)</td><td>Paths</td><td>LOC</td><td>Instructions</td></tr><tr><td>electrode-katran (FAST_REPLY)</td><td>3.67</td><td>105.652</td><td>1,289</td><td>4,813</td><td>139,554</td></tr><tr><td>electrode-katran (FAST_QUORUM_PRUNE)</td><td>62.69</td><td>256.363</td><td>2,881</td><td>4,813</td><td>234,416</td></tr></table>

Table 4: Performance evaluation of cross-program interference analysis using KRAKENGUARD

We use the dispatcher provided by libxdp [31] to load multiple XDP programs on the host interface. The dispatcher tries to apply all loaded eBPF programs one after the other and stops when a program returns XDP\_TX. Given the noninterference analysis, KRAKENGUARD will guarantee that only the appropriate program will modify the packet. We assume that container A runs a service at IP 10.0.0.1 and port 8000, while container B runs a service at IP 10.1.0.2 and port 9000.

We define two policy files that instruct KRAKENGUARD to accept only XDP programs that: (i) perform actions only on packets with the desired IP and port values. (ii) conditionally modify only the packet header, given (i). (iii) never drop or redirect any packet and are allowed to return XDP\_TX only if (i) is satisfied. (iv) have no access to any maps on the system. Appendix A includes the complete policy file. After evaluating the single-program policies, KRAKENGUARD also runs the cross-program analysis to ensure that there is no unwanted interference between the two programs. KRAKENGUARD took 0.897 seconds to process the two programs, of which 0.306 seconds were dedicated to checking each program against its policies, and the rest was used for cross-program analysis.

## 6 Discussion

Exhaustive Symbolic Execution Limitations: KRAKEN-GUARD depends on the assumption that passing the in-kernel verifier will allow exhaustive symbolic execution to terminate without suffering from path explosion. Although this was the case for most of the programs we analyzed, we stumbled upon a problematic scenario when analyzing the eBPF programs from bmc\_cache [58], which led to KRAKENGUARD not terminating within a few minutes, despite the in-kernel verifier having accepted the program. After a closer study, we were able to track down the problem. One of the XDP programs used in bmc\_cache hashes parts of a packet payload in eBPF and uses this hash value in conditional branches. This leads to large expressions being processed by the SMT solver, hence the long execution times.

The above case stems from the differences in the static analysis approach the kernel and KRAKENGUARD use. The kernel uses abstract interpretation, a coarse-grained (thus more conservative) approach that does not need to reason about every path of the loop. Yet, KRAKENGUARD requires the precision of symbolic execution to evaluate its policies. Prior work [50, 77] has explored the combination of symbolic execution and abstract interpretation by partially using abstract interpretation to improve the scalability of symbolic execution. We believe such an approach is feasible for KRAKEN-GUARD and we leave this for future work. In the meantime, given that we only identified one such case, KRAKENGUARD takes a more conservative approach and rejects programs for which the analysis does not terminate within a time limit. In such cases, users can always fall back to the suboptimalperformance deployment where the XDP program is attached to the container’s virtual interface instead of the host one.

Analysis and load coupling: Currently, KRAKENGUARD runs its analysis when applications ask to load an eBPF program. Yet, the two can be easily decoupled to accelerate loading especially in the case of complex programs. KRAK-

ENGUARD can analyze a priori and cache combinations of popular eBPF programs and policies. Applications could then ask KRAKENGUARD to load registered programs with known policies instead of providing the eBPF byte code as input. Based on the cached outcome, KRAKENGUARD would decide to load the program or reject the request. Such an approach works for single-program policies and KRAKEN-GUARD would have to perform cross-program analysis if necessary at the time of request.

Kernel compatibility: Despite eBPF’s efforts towards compatibility, kernel versions affect the behavior of eBPF programs via changes in the verifier, kernel data structures, and the implementations of helpers. Thus, the model implementations of those helpers KRAKENGUARD uses are kernelversion-specific and might need to change across versions. A KRAKENGUARD instance is specific to a kernel version and checks the compatibility between the target kernel and the one it currently executes on before proceeding with the program analysis and aborts execution if there is a mismatch.

## 7 Related Work

eBPF Isolation: Acknowledging the potential risk due to bugs in the in-kernel verifier, recent work focuses on further isolating eBPF [62]. MOAT [70] is a system that isolates potentially malicious BPF programs using Intel Memory Protection Keys (MPK). Hive [83] proposes a similar approach for the ARM architecture. Jin et al. [65] propose BeeBox, a security architecture that sandboxes the BPF runtime using Software Fault Isolation (SFI). SandBPF [66] is a software based kernel isolation technique to enable unprivileged users to safely run eBPF programs in the Linux kernel. SandBPF dynamically sandboxes eBPF programs using binary rewriting to confine all memory accesses within the eBPF sandbox and enforce control flow integrity by limiting eBPF control transfers to only valid call targets. KRAKENGUARD is an architecture-agnostic solution that can apply more elaborate security policies, while avoiding any runtime enforcement.

eBPF Verifier and beyond: Several recent works aim to improve and provide guarantees about eBPF verifier infrastructure. Most of the effort focuses on formally verifying or finding bugs in the in-kernel verifier [75, 76, 78, 79]. Going one step further, Jitterbug [72] is a framework designed to formally verify BPF JIT compilers within the Linux kernel. Prevail [57] is a standalone eBPF verifier running in userspace also using abstract interpretation, similar to the in-kernel verifier. Unlike KRAKENGUARD, Prevail aims at providing the same guarantees as the kernel verifier, i.e., termination and the absence of memory errors, instead of proving applicationand use-case-specific properties. KRAKENGUARD is orthogonal to these approaches and assumes an in-kernel verifier will force programmers to write code that is amenable to further analysis. It can serve as a defense-in-depth solution in the presence of bugs in the verifier, but its main focus is the enforcement of fine-grained isolation policies in multi-tenant environments. Going beyond eBPF, Jia et al. [64] propose a new framework using Rust for kernel extensions which leverages Rust’s safety guarantees to eliminate the need for the in-kernel verifier.

Network Function Verification: P4V [68], Vera [74], and assert-p4 [55] focus on verifying network functions written in P4. VigNAT [82] and Vigor [81] verify C-based network functions by separating stateful and stateless logic. DRACO [69] focuses on functional correctness verification of network functions written in eBPF. It also uses KLEE and exhaustive symbolic execution for verification, but requires an LLVMcompatible specification or annotations in the eBPF code to work. KRAKENGUARD works directly with eBPF bytecode and focuses on constraining instead of fully verifying the functional correctness of network functions, which is a much more complicated and rigorous process.

Compile-time Isolation: There have been multiple attempts to reduce the dependence on hardware-enforced or dynamically checked isolation through the use of safe languages, e.g., Rust [73]. SingularityOS [49], unlike other OSes, does not enforce process isolation through hardware protection and implements Software Isolated Process (SIP) whose boundaries are established by language safety rules and they are enforced using type checking. Singularity’s manifest-based programs resemble KRAKENGUARD’s security policies. KRAK-ENGUARD depends on static analysis to provide confinement and non-interference guarantees of eBPF programs.

## 8 Conclusion

This paper presents KRAKENGUARD for fine-grained isolation policy enforcement over eBPF programs. KRAKEN-GUARD works complementary to the kernel verifier and implements a trusted eBPF manager that can load eBPF programs for non-privileged applications. KRAKENGUARD uses exhaustive symbolic execution to restrict the helper functions, maps, and memory an eBPF program accesses, as well as to prove the lack of interference between eBPF programs. We use KRAKENGUARD to analyze different real-world eBPF programs and show how it can detect existing CVEs, restrict offensive eBPF features, and implement an XDP-as-a-Service paradigm with the same isolation guarantees as a namespaced deployment, but with much better performance.

## Acknowledgments

We would like to thank our shepherd Srinivas Narayana and the anonymous reviewers for their insightful comments. We also thank Cristian Cadar for providing useful feedback on the use of KLEE, and the authors of DRACO and eBPF-se for their help with the codebase. This work has been partially supported by an ERC Starting Grant (ID: 101220079).

## References

[1] Aya: ebpf library for rust. https://aya-rs.dev/.

[2] Bpf maps. kernel documentation. https://docs.ker nel.org/bpf/maps.html.

[3] bpfman: An ebpf manager. https://bpfman.io.

[4] Bpf\_prog\_type\_lsm: ebpf program attached to lsm (linux security module). https://docs.ebpf.io /linux/program-type/BPF\_PROG\_TYPE\_LSM/.

[5] bpftoken. https://lwn.net/Articles/936823/.

[6] capabilities - overview of linux capabilities. https: //man7.org/linux/man-pages/man7/capabiliti es.7.html.

[7] Cilium: ebpf-based networking, observability, security. https://cilium.io/.

[8] Cve-2020-8835: Oob read/write in ebpf due to improper register bound for 32-bit opetations. https://cve. mitre.org/cgi-bin/cvename.cgi?name=CVE-202 0-8835.

[9] Cve-2021-4204: Oob read/write in ebpf due to improper input validation. https://cve.mitre.org/cgi-bin /cvename.cgi?name=CVE-2021-4204.

[10] Cve-2022-23222: Previlege escalation in ebpf by exploiting \_or\_null. https://cve.mitre.org/cgi-b in/cvename.cgi?name=CVE-2022-23222.

[11] Cve-2022-42150: Container escape using ebpf. https: //cve.mitre.org/cgi-bin/cvename.cgi?name=20 22-42150.

[12] Datadog: Cloud monitoring as a service. https://ww w.datadoghq.com/.

[13] ebpf case studies. https://ebpf.io/case-studies /.

[14] ebpf: extended berkeley packet filter. https://ebpf.i o/.

[15] ebpf-go: A pure-go library to read, modify and load ebpf programs and attach them to various hooks in the linux kernel. https://github.com/cilium/ebpf.

[16] ebpf in-kernel verifier. https://docs.kernel.org/ bpf/verifier.html.

[17] Excessive container capabilities. https://0xn3va.g itbook.io/cheat-sheets/container/escaping /excessive-capabilities.

[18] Exploiting excessive container capabilities. https: //redfoxsec.com/blog/exploiting-excessive -container-capabilities/.

[19] Falco: Detect security threats in real time. https: //falco.org/.

[20] Jinja: a fast, expressive, extensible templating engine. https://jinja.palletsprojects.com/en/stabl e/.

[21] Kaslr and fg-kaslr bypassing. https://lkmidas.gi thub.io/posts/20210205-linux-kernel-pwn-p art-3/#about-kaslr-and-fg-kaslr.

[22] Klee executionstate. https://github.com/klee/kl ee/blob/492800921e47141d509736f97731f2985c 09704d/lib/Core/ExecutionState.h#L149.

[23] Klee memoryobject. https://github.com/klee/kl ee/blob/492800921e47141d509736f97731f2985c 09704d/lib/Core/Memory.h#L36.

[24] Linux kernel bpf samples. https://github.com/tor valds/linux/tree/master/samples/bpf.

[25] linux-kernel kconfig definition for cap\_bpf. https: //elixir.bootlin.com/linux/v6.14.3/source/ include/uapi/linux/capability.h#L412.

[26] Llvm and api reference documentation. https://llvm .org/docs/Reference.html.

[27] llvm-link - llvm bitcode linker. https://llvm.org/d ocs/CommandGuide/llvm-link.html.

[28] Map type bpf\_map\_type\_array. kernel documentation. https://docs.kernel.org/bpf/map\_array.html.

[29] Map type bpf\_map\_type\_prog\_array. kernel documentation. https://docs.ebpf.io/linux/map-type/ BPF\_MAP\_TYPE\_PROG\_ARRAY/.

[30] Pointer arithmetic allowed for certain \*\_or\_null type bug. https://git.kernel.org/pub/scm/linux/k ernel/git/stable/linux.git/tree/kernel/bpf /verifier.c?h=v5.10.83#n6022.

[31] Protocol for atomic loading of multi-prog dispatchers. https://github.com/xdp-project/xdp-tools/b lob/main/lib/libxdp/protocol.org.

[32] Tetragon – ebpf-based security observability runtime enforcement. https://github.com/cilium/tetrag on.

[33] Xdp: Express data path. https://docs.ebpf.io/lin ux/program-type/BPF\_PROG\_TYPE\_XDP/.

[34] Container tidbits: Adding capabilities to a container. https://www.redhat.com/en/blog/container-t idbits-adding-capabilities-container, 2016.

[35] ebpf implementation for freebsd. https://papers.f reebsd.org/2018/bsdcan/hayakawa-ebpf\_impl ementation\_for\_freebsd/, 2018.

[36] Unimog - cloudflare’s edge load balancer. https:// blog.cloudflare.com/unimog-cloudflares-edg e-load-balancer/, 2020.

[37] Making ebpf work on windows. https://opensour ce.microsoft.com/blog/2021/05/10/making-e bpf-work-on-windows/, 2021.

[38] Mapping it out: Analyzing the security of ebpf maps. https://www.crowdstrike.com/en-us/blog/ana lyzing-the-security-of-ebpf-maps/, 2021.

[39] A proof-carrying approach to building correct and flexible in-kernel verifiers. https://homes.cs.washing ton.edu/\~lukenels/slides/2021-09-23-lpc21 .pdf, 2021.

[40] Alex murray - unprivileged ebpf disabled by default for ubuntu 20.04 lts, 18.04 lts, 16.04 esm. https://di scourse.ubuntu.com/t/unprivileged-ebpf-dis abled-by-default-for-ubuntu-20-04-lts-18-0 4-lts-16-04-esm/27047, 2022.

[41] Suse support - security hardening: Use of ebpf by unprivileged users has been disabled by default. https:// www.suse.com/support/kb/doc/?id=000020545, 2022.

[42] ebpf explained: Why it’s important for observability. https://www.kentik.com/blog/ebpf-explained -why-its-important-for-observability/, 2023.

[43] Next-generation observability with ebpf. https://is ovalent.com/blog/post/next-generation-obs ervability-with-ebpf/, 2023.

[44] Understanding the ebpf networking features. https: //docs.redhat.com/en/documentation/red\_hat \_enterprise\_linux/8/html/configuring\_and\_m anaging\_networking/assembly\_understandin g-the-ebpf-features-in-rhel-8\_configuring -and-managing-networking, 2023.

[45] Epfl dependable systems laboratory. 2024. ebpf-se source code respository. https://github.com/d slab-epfl/ebpf-se, 2024.

[46] Meta 2024. katran source code respository. https: //github.com/facebookincubator/katran, 2024.

[47] Ntt communications. 2024. fluvia source code respository. https://github.com/nttcom/fluvia/, 2024.

[48] The state of ebpf. https://www.linuxfoundation. org/hubfs/LF%20Research/The\_State\_of\_eBPF\_ 010824.pdf, 2024.

[49] Mark Aiken, Manuel Fähndrich, Chris Hawblitzel, Galen Hunt, and James Larus. Deconstructing process isolation. In Proceedings of the 2006 Workshop on Memory System Performance and Correctness, MSPC ’06, page 1–10, New York, NY, USA, 2006. Association for Computing Machinery.

[50] Eman Alatawi, Harald Søndergaard, and Tim Miller. Leveraging abstract interpretation for efficient dynamic symbolic execution. In Proceedings of the 32nd IEEE/ACM International Conference on Automated Software Engineering, ASE ’17, page 619–624. IEEE Press, 2017.

[51] Theophilus A. Benson, Prashanth Kannan, Prankur Gupta, Balasubramanian Madhavan, Kumar Saurabh Arora, Jie Meng, Martin Lau, Abhishek Dhamija, Rajiv Krishnamurthy, Srikanth Sundaresan, Neil Spring, and Ying Zhang. Netedit: An orchestration platform for ebpf network functions at scale. In Proceedings of the ACM SIGCOMM 2024 Conference, ACM SIGCOMM ’24, page 721–734, New York, NY, USA, 2024. Association for Computing Machinery.

[52] Marco Spaziani Brunella, Giacomo Belocchi, Marco Bonola, Salvatore Pontarelli, Giuseppe Siracusano, Giuseppe Bianchi, Aniello Cammarano, Alessandro Palumbo, Luca Petrucci, and Roberto Bifulco. hXDP: Efficient software packet processing on FPGA NICs. In 14th USENIX Symposium on Operating Systems Design and Implementation (OSDI 20), pages 973–990. USENIX Association, November 2020.

[53] Cristian Cadar, Daniel Dunbar, and Dawson Engler. Klee: unassisted and automatic generation of highcoverage tests for complex systems programs. In Proceedings ofthe 8th USENIX Conference on Operating Systems Design and Implementation, OSDI’08, page 209–224, USA, 2008. USENIX Association.

[54] Neha Chowdhary, Utkalika Satapathy, Theophilus Benson, Subhrendu Chattopadhyay, Palani Kodeswaran, Sayandeep Sen, and Sandip Chakraborty. Beeguard: Explainability-based policy enforcement of ebpf codes for cloud-native environments. In 2025 17th International Conference on COMmunication Systems and NETworks (COMSNETS), pages 757–765, 2025.

[55] Lucas Freire, Miguel Neves, Lucas Leal, Kirill Levchenko, Alberto Schaeffer-Filho, and Marinho Barcellos. Uncovering bugs in p4 programs with assertion-based verification. In Proceedings of the Symposium on SDN Research, pages 1–7, 2018.

[56] Elazar Gershuni, Nadav Amit, Arie Gurfinkel, Nina Narodytska, Jorge A. Navas, Noam Rinetzky, Leonid Ryzhyk, and Mooly Sagiv. Simple and precise static analysis of untrusted linux kernel extensions. In Proceedings ofthe 40th ACM SIGPLAN Conference on Pro gramming Language Design and Implementation, PLDI 2019, page 1069–1084, New York, NY, USA, 2019. Association for Computing Machinery.

[57] Elazar Gershuni, Nadav Amit, Arie Gurfinkel, Nina Narodytska, Jorge A. Navas, Noam Rinetzky, Leonid Ryzhyk, and Mooly Sagiv. Simple and precise static analysis of untrusted linux kernel extensions. In Proceedings ofthe 40th ACM SIGPLAN Conference on Pro gramming Language Design and Implementation, PLDI 2019, page 1069–1084, New York, NY, USA, 2019. Association for Computing Machinery.

[58] Yoann Ghigoff, Julien Sopena, Kahina Lazri, Antoine Blin, and Gilles Muller. BMC: Accelerating memcached using safe in-kernel caching and pre-stack processing. In 18th USENIX Symposium on Networked Systems Design and Implementation (NSDI 21), pages 487–501. USENIX Association, April 2021.

[59] Yi He, Roland Guo, Yunlong Xing, Xijia Che, Kun Sun, Zhuotao Liu, Ke Xu, and Qi Li. Cross container attacks: The bewildered eBPF on clouds. In 32nd USENIX Security Symposium (USENIX Security 23), pages 5971– 5988, Anaheim, CA, August 2023. USENIX Association.

[60] Gernot Heiser. The sel4 microkernel. The seL4 Foundation, 1, 2020.

[61] Toke Høiland-Jørgensen, Jesper Dangaard Brouer, Daniel Borkmann, John Fastabend, Tom Herbert, David Ahern, and David Miller. The express data path: fast programmable packet processing in the operating system kernel. In Proceedings of the 14th International Conference on Emerging Networking EXperiments and Technologies, CoNEXT ’18, page 54–66, New York, NY, USA, 2018. Association for Computing Machinery.

[62] Kaiming Huang, Mathias Payer, Zhiyun Qian, Jack Sampson, Gang Tan, and Trent Jaeger. Sok: Challenges and paths toward memory safety for ebpf. In SP, pages 848–866. IEEE, 2025.

[63] Rishabh Iyer, Katerina Argyraki, and George Candea. Performance interfaces for network functions. In 19th USENIX Symposium on Networked Systems Design and Implementation (NSDI 22), pages 567–584, Renton, WA, April 2022. USENIX Association.

[64] Jinghao Jia, Raj Sahu, Adam Oswald, Dan Williams, Michael V. Le, and Tianyin Xu. Kernel extension verification is untenable. In Proceedings ofthe 19th Workshop

on Hot Topics in Operating Systems, HOTOS ’23, page 150–157, New York, NY, USA, 2023. Association for Computing Machinery.

[65] Di Jin, Alexander J. Gaidis, and Vasileios P. Kemerlis. BeeBox: Hardening BPF against transient execution attacks. In 33rd USENIX Security Symposium (USENIX Security 24), pages 613–630, Philadelphia, PA, August 2024. USENIX Association.

[66] Soo Yee Lim, Xueyuan Han, and Thomas Pasquier. Unleashing unprivileged ebpf potential with dynamic sandboxing. In Proceedings ofthe 1st Workshop on EBPF and Kernel Extensions, eBPF ’23, page 42–48, New York, NY, USA, 2023. Association for Computing Machinery.

[67] Linux Foundation. net/ipv4/bpf\_tcp\_ca.c in the linux kernel source tree. https://git.kernel.org/pub/s cm/linux/kernel/git/torvalds/linux.git/tre e/net/ipv4/bpf\_tcp\_ca.c?h=v6.9, 2024.

[68] Jed Liu, William Hallahan, Cole Schlesinger, Milad Sharif, Jeongkeun Lee, Robert Soulé, Han Wang, Calin˘ Ca¸scaval, Nick McKeown, and Nate Foster. P4v: Practical verification for programmable data planes. In Proceedings of the 2018 Conference of the ACM Special Interest Group on data communication, pages 490–503, 2018.

[69] Dana Lu, Boxuan Tang, Michael Paper, and Marios Kogias. Towards functional verification of ebpf programs. In Proceedings of the ACM SIGCOMM 2024 Workshop on EBPF and Kernel Extensions, eBPF ’24, page 37–43, New York, NY, USA, 2024. Association for Computing Machinery.

[70] Hongyi Lu, Shuai Wang, Yechang Wu, Wanning He, and Fengwei Zhang. Moat: towards safe bpf kernel extension. In Proceedings ofthe 33rd USENIX Conference on Security Symposium, SEC ’24, USA, 2024. USENIX Association.

[71] Michael Marty, Marc de Kruijf, Jacob Adriaens, Christopher Alfeld, Sean Bauer, Carlo Contavalli, Michael Dalton, Nandita Dukkipati, William C. Evans, Steve Gribble, Nicholas Kidd, Roman Kononov, Gautam Kumar, Carl Mauer, Emily Musick, Lena Olson, Erik Rubow, Michael Ryan, Kevin Springborn, Paul Turner, Valas Valancius, Xi Wang, and Amin Vahdat. Snap: a microkernel approach to host networking. In Proceedings of the 27th ACM Symposium on Operating Systems Principles, SOSP ’19, page 399–413, New York, NY, USA, 2019. Association for Computing Machinery.

[72] Luke Nelson, Jacob Van Geffen, Emina Torlak, and Xi Wang. Specification and verification in the field: Applying formal methods to BPF just-in-time compilers in the linux kernel. In 14th USENIX Symposium on Operating Systems Design and Implementation (OSDI 20), pages 41–61. USENIX Association, November 2020.

[73] Aurojit Panda, Sangjin Han, Keon Jang, Melvin Walls, Sylvia Ratnasamy, and Scott Shenker. {NetBricks}: Taking the v out of {NFV}. In 12th USENIX Symposium on Operating Systems Design and Implementation (OSDI 16), pages 203–216, 2016.

[74] Radu Stoenescu, Dragos Dumitrescu, Matei Popovici, Lorina Negreanu, and Costin Raiciu. Debugging p4 programs with vera. In Proceedings of the 2018 Conference ofthe ACM Special Interest Group on Data Communication, pages 518–532, 2018.

[75] Hao Sun and Zhendong Su. Validating the {eBPF} verifier via state embedding. In 18th USENIX Symposium on Operating Systems Design and Implementation (OSDI 24), pages 615–628, 2024.

[76] Hao Sun, Yiru Xu, Jianzhong Liu, Yuheng Shen, Nan Guan, and Yu Jiang. Finding correctness bugs in ebpf verifier with structured and sanitized program. In Proceedings of the Nineteenth European Conference on Computer Systems, EuroSys ’24, page 689–703, New York, NY, USA, 2024. Association for Computing Machinery.

[77] Ignacio Tiraboschi, Tamara Rezk, and Xavier Rival. Sound symbolic execution via abstract interpretation and its application to security. In VMCAI, volume 13881 of Lecture Notes in Computer Science, pages 267–295. Springer, 2023.

[78] Harishankar Vishwanathan, Matan Shachnai, Srinivas Narayana, and Santosh Nagarakatte. Verifying the verifier: ebpf range analysis verification. In International Conference on Computer Aided Verification, pages 226– 251. Springer, 2023.

[79] Xiwei Wu, Yueyang Feng, Tianyi Huang, Xiaoyang Lu, Shengkai Lin, Lihan Xie, Shizhen Zhao, and Qinxiang Cao. {VEP}: A two-stage verification toolchain for full {eBPF} programmability. In 22nd USENIX Symposium on Networked Systems Design and Implementation (NSDI 25), pages 277–299, 2025.

[80] Rui Yang and Marios Kogias. Heels: A host-enabled ebpf-based load balancing scheme. In Proceedings of the 1st Workshop on EBPF and Kernel Extensions, eBPF ’23, page 77–83, New York, NY, USA, 2023. Association for Computing Machinery.

[81] Arseniy Zaostrovnykh, Solal Pirelli, Rishabh Iyer, Matteo Rizzo, Luis Pedrosa, Katerina Argyraki, and George Candea. Verifying software network functions with no verification expertise. In Proceedings of the 27th ACM Symposium on Operating Systems Principles, pages 275– 290, 2019.

[82] Arseniy Zaostrovnykh, Solal Pirelli, Luis Pedrosa, Katerina Argyraki, and George Candea. A formally verified nat. In Proceedings of the conference of the acm special interest group on data communication, pages 141–154, 2017.

[83] Peihua Zhang, Chenggang Wu, Xiangyu Meng, Yinqian Zhang, Mingfan Peng, Shiyang Zhang, Bing Hu, Mengyao Xie, Yuanming Lai, Yan Kang, and Zhe Wang. HIVE: A hardware-assisted isolated execution environment for eBPF on AArch64. In 33rd USENIX Security Symposium (USENIX Security 24), pages 163–180, Philadelphia, PA, August 2024. USENIX Association.

[84] Yang Zhou, Zezhou Wang, Sowmya Dharanipragada, and Minlan Yu. Electrode: Accelerating distributed protocols with eBPF. In 20th USENIX Symposium on Networked Systems Design and Implementation (NSDI 23), pages 1391–1407, Boston, MA, April 2023. USENIX Association.

## A Complete Policy File Example

In this appendix, we include the complete policy files used in KRAKENGUARD’s evaluation.

" check\_udp\_port\_12345 ": {   
"type": " MEM\_CONDITION ",   
" memory\_condition ": {   
"dPort": 12345   
}   
},   
" allow\_packet\_read\_write ": {   
"type": "ACTION",   
" dependencies ": {   
"memory": [" check\_udp\_port\_12345 "],   
" previous\_actions ": []   
},   
"actions": {   
" memory\_access ": [   
"read -access": ["0 -117"],   
"write -access": ["0 -117"]   
}   
],   
"map\_access": [   
{ "name": " map\_configure ", "access": "Read" },   
{ "name": " map\_ctr\_state ", "access": "ReadWrite" },   
{ "name": " map\_msg\_lastOp ", "access": "ReadWrite" },   
{ "name": "map\_quorum", "access": "ReadWrite" },   
{ "name": " batch\_context ", "access": "ReadWrite" },   
{ "name": " map\_progs\_xdp ", "access": "Read" },   
{ "name": " map\_prepare\_buffer ", "access": "Write" },   
{ "name": " map\_request\_buffer ", "access": "Write" }   
],   
" helper\_access ": [" bpf\_map\_lookup\_elem ", " bpf\_map\_update\_elem ", " bpf\_tail\_call ",   
bpf\_ringbuf\_reserve ", " bpf\_ringbuf\_submit ", " bpf\_xdp\_adjust\_head ", "   
bpf\_xdp\_adjust\_tail ", " bpf\_spin\_lock ", " bpf\_spin\_unlock "],   
" return\_value ": [   
1, // XDP\_DROP   
2, // XDP\_PASS   
3 // XDP\_TX   
}   
},   
" only\_read\_if\_not\_12345 " : {   
"type": "ACTION",   
" dependencies ": {   
"memory": ["! check\_udp\_port\_12345 "],   
" previous\_actions ": []   
},   
"actions": {   
" memory\_access ": [   
{   
"read -access": ["0 -117"],   
"write -access": ["x"]   
}   
],   
" return\_value ": [   
2 // XDP\_PASS

Listing 3: Electrode Constraint File used in §5.3  
" global\_policy ": {   
"type": "ACTION",   
" dependencies ": {   
"memory": [],   
" previous\_actions ": []   
},   
"actions": {   
" memory\_access ": [   
"read -access": ["0 -511"],   
"write -access": ["0 -511"]   
}   
],   
"map\_access": [   
{ "name": "ch\_rings", "access": "Read" },   
{ "name": "reals", "access": "Read" },   
{ "name": " quic\_mapping ", "access": "Read" },   
{ "name": "ctl\_array", "access": "Read" },   
{ "name": "vip\_map", "access": "ReadWrite" },   
{ "name": "stats", "access": "ReadWrite" },   
"name": " reals\_stats", "access": "ReadWrite" },   
{ "name": " fallback\_cache ", "access": "ReadWrite" },   
{ "name": " lru\_mapping", "access": "ReadWrite" },   
{ "name": " subprograms", "access": "Read" },   
{ "name": "pckt\_srcs", "access": "Read" }   
],   
" helper\_access ": [   
" bpf\_map\_lookup\_elem ",   
" bpf\_map\_update\_elem ",   
" bpf\_csum\_diff ",   
" bpf\_ktime\_get\_ns ",   
" bpf\_xdp\_adjust\_head ",   
" bpf\_xdp\_adjust\_tail ",   
" bpf\_tail\_call ",   
" bpf\_fib\_lookup ",   
" bpf\_trace\_printk "   
],   
" return\_value ": [   
1, // XDP\_DROP   
2, // XDP\_PASS   
3 // XDP\_TX   
]  
Listing 4: Katran Constraint File used in §5.3

{   
" check\_ip\_10\_0\_0\_1\_port\_8000 ": {   
"type": " MEM\_CONDITION ",

" memory\_condition ": {   
"dIP": "10.0.0.1",   
"dPort": 16415   
}   
},   
" allow\_echo\_server\_access ": {   
"type": "ACTION",   
" dependencies ": {   
"memory": [" check\_ip\_10\_0\_0\_1\_port\_8000 "],   
" previous\_actions ": []   
},   
"actions": {   
" memory\_access ": [   
{   
"read -access": ["0-42"],   
"write -access": ["0-42"]   
}   
],   
" helper\_access ": [   
"bpf\_ntohs"   
],   
" return\_value ": [   
3   
]   
}   
},   
" deny\_other\_traffic ": {   
"type": "ACTION",   
" dependencies ": {   
"memory": ["! check\_ip\_10\_0\_0\_1\_port\_8000 "],   
" previous\_actions ": []   
},   
"actions": {   
" memory\_access ": [   
{   
"read -access": ["0-42"],   
"write -access": ["x"]   
}   
],   
" return\_value ": [   
2   
]   
}   
}

Listing 5: eBPF-as-a-Service Policy File for XDP Echo Server (IP: 10.0.0.1, Port: 8000) used in §5.5

## B Policy Structure Reference

Table 5 describes the fields available in the KRAKENGUARD policy JSON format.
<table><tr><td>Field</td><td>Data Type</td><td>Required</td><td>Applies To</td><td>Default Be- havior</td><td>Description</td></tr><tr><td>type</td><td>String</td><td>Yes</td><td>All</td><td></td><td>Specifies the policy node type: MEM_- CONDITION or ACTION.</td></tr><tr><td>memory_condition</td><td>Object</td><td>Yes</td><td>MEM_CONDITION</td><td></td><td>Defines packet field match criteria either using field identifiers (e.g., dPort, sIP) or memory ranges.</td></tr><tr><td>dependencies</td><td>Object</td><td>Yes</td><td>ACTION</td><td></td><td>Contains memory, previous_actions, and dependency_logic fields.</td></tr><tr><td>memory</td><td>String[]</td><td>Yes</td><td>ACTION</td><td></td><td>List of memory condition names that must be satisfied. The names come from dependencies. Negations using ! are</td></tr><tr><td>previous_actionsString[]</td><td></td><td>Yes</td><td>ACTION</td><td></td><td>supported. List of action names that must have been executed previously (inside dependencies).</td></tr><tr><td>dependency_logic String</td><td></td><td>No</td><td>ACTION</td><td>OR</td><td>Logical operator for combining previ- ous action dependencies: AND or OR (in- side dependencies).</td></tr><tr><td>actions</td><td>Object</td><td>Yes</td><td>ACTION</td><td></td><td>Container object that describes actions via memory_access, map_access,</td></tr><tr><td>memory_access</td><td>Object[]</td><td>No</td><td>ACTION</td><td>All allowed</td><td>helper_access, return_value. Whitelist of packet memory ranges with read-access and write-access (in- side act ions). If not present, the entire</td></tr><tr><td>map_access</td><td>Object[]</td><td>No</td><td>ACTION</td><td>None allowed</td><td>input is accessible. Whitelist of eBPF map names with ac- cess types: Read, Write or ReadWrite (inside actions).</td></tr><tr><td>helper_access</td><td>String[]</td><td>No</td><td>ACTION</td><td>None allowed</td><td>Whitelist of allowed eBPF helper func- tion names (inside actions)</td></tr><tr><td>return_value</td><td>Int[]</td><td>No</td><td>ACTION</td><td>All allowed</td><td>Whitelist of allowed program return val- ues (e.g., [1, 2, 3] for XDP actions) (inside actions).</td></tr></table>

Table 5: Structure of the KRAKENGUARD policy JSON fields.