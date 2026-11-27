![](images/d63bddef2f6d7bfa0eb3ca20adec7941f3d55006b9326a9cee0c98c0d674193c.jpg)

# Sequence Abstractions for Flexible, Line-Rate Network Monitoring

Andrew Johnson, Princeton University; Ryan Beckett, Microsoft Research; Xiaoqi Chen, Princeton University; Ratul Mahajan, University of Washington; David Walker, Princeton University

https://www.usenix.org/conference/nsdi24/presentation/johnson

This paper is included in the Proceedings of the 21st USENIX Symposium on Networked Systems Design and Implementation.

April 16–18, 2024 • Santa Clara, CA, USA

978-1-939133-39-7

Open access to the Proceedings of the 21st USENIX Symposium on Networked Systems Design and Implementation is sponsored by

King Abdullah University of Science and Technology

# Sequence Abstractions for Flexible, Line-Rate Network Monitoring

Andrew Johnson Princeton University

Ryan Beckett

Microsoft Research

Xiaoqi Chen

Princeton University

Ratul Mahajan University of Washington

David Walker Princeton University

## Abstract

We develop FLM, a high-level language that enables network operators to write programs that recognize and react to specific packet sequences. To be able to examine every packet, our compilation procedure can transform FLM programs into P4 code that can run on programmable switch ASICs. It first splits FLM programs into a state management component and a classical regular expression, then generates an efficient implementation of the regular expression using SMT-based program synthesis. Our experiments find that FLM can express 15 sequence monitoring tasks drawn from prior literature. Our compiler can convert all of these programs to run on switch hardware in way that fit within available pipeline stages and consume less than 15% additional header fields and instruction words when run alongside switch programs.

## 1 Introduction

Many network management tasks involve recognizing and reacting to a user-defined sequence of packets. Such sequence monitors can enforce security policies, prioritize traffic, mitigate attacks, ensure protocol compliance, and more. For example, they can identify and de-prioritize video flows using a fingerprint based on successive packets to improve the network for other traffic [23, 24] or verify that network clients faithfully implement protocols such as the Dynamic Host Configuration Protocol (DHCP) by observing the protocol exchange [28].

Ideal sequence monitors are i)flexible: can express a broad range of monitoring tasks; and ii) line-rate: can perform all processing directly in the data plane (hardware). Being linerate allows sequence monitors to analyze all traffic passing through the switch, without needing the switch CPU or a remote server. Switch CPUs cannot process all packets at line rate, and using remote servers incurs high network overhead and reaction delays.

Existing sequence monitors sacrifice either flexibility or line-rate processing. Systems such as Aragog [28] can express most sequence monitoring tasks, but they run entirely in software (i.e., are not line rate). Programmable switches based on Protocol Independent Switch Architecture (PISA) [5] enable hardware-based sequence monitoring, but are programmed in languages such as P4 [4, 26] that are too low level, making it hard to express and debug sophisticated tasks [15, 29, 32]. Hybrid systems like Marple and Sonata [11, 21] run only partially on switches. Their core abstractions focus on data transformations such as filter, map, and fold operations rather than packet sequences. They are line-rate only if strong restrictions are placed on the allowed functions or if hardware could be redesigned [21].

In this paper, we present an abstraction of a packet sequence pattern that is both flexible and compiled directly to PISA-based hardware. It enables line-rate sequence monitoring without mirroring traffic to the switch CPU or a central controller. Recognizing patterns for sequence monitors directly in hardware is difficult due to stringent data access constraints in current programmable switches. PISA-based switches process packets using a series of stages. Each stage contains its own local memory and a number of arithmetic and logic units (ALUs) to perform computation. While some sequence monitors such as packet counting fit this architecture naturally, others that require tracking state across multiple packets are significantly more challenging to realize.

Our system, called FLM, allows programmers to write sequence monitors using a high-level, pattern-based language. Patterns are specified as regular expressions over packets, with the added ability to record packet parameters for later use. FLM programs can trigger local switch actions immediately upon matching a pattern, and they can monitor packets at any desired granularity (e.g., flow, host).

We convert FLM programs into imperative code using a novel core data structure, which represents a state machine maintaining a variable environment. We transform operations on this data structure into operations on PISA switch registers by carefully dividing them into variable update and transition code for a deterministic finite automaton (DFA), reflecting the pattern’s match progress. Our implementation prioritizes line rate execution on existing network hardware like the Intel Tofino [13], for any accepted packet sequence. We have formally proven that our compilation process from patterns to pipeline stages preserves the original pattern semantics.

We evaluated FLM by encoding 15 monitoring tasks drawn from prior work [10, 15, 18, 21, 24, 25, 28, 29, 31, 32]. We find that we can express all of these tasks in 10-41 lines of FLM code, which demonstrates the flexibility of FLM. We also find that we can compile all of these tasks to the Intel Tofino switch, which demonstrates FLM’s ability to provide linerate monitoring. All of these tasks fit within the number of stages on the switch and consume less than 15% of additional metadata memory or instruction words when run alongside switch programs.

In summary, this work makes three main contributions:

• FLM, a language to express sequence monitors that can run at line-rate on a switch with a novel definition of a pattern syntax and semantics.

• Provably correct compilation from an FLM program to a state machine representation that runs on PISA hardware using a minimal number of stages.

• Evaluation that shows that FLM can express a wide variety of sequence monitoring tasks and compile them to existing network hardware.

## 2 Background

Our programming abstractions are broadly applicable to contexts where real-time recognition of event sequences is useful, (programmable ASICs, FPGAs, NICs, or software switches). Our implementation is designed for the PISA model. PISA architectures rely on a series of stages. To achieve a high processing rate and avoid memory access hazards such as contention, each stage has its own nearby memory region. Due to this memory layout, data can only be accessed by a single stage, and can only flow forward in the pipeline by changing the packet being processed. Within each stage, the switch is able to perform a Read-Modify-Write instruction on a value stored in its memory, where the modify step is specified by a micro-program called a Register Action. A core problem we tackled is writing a DFA transition function in such a way that it fits into one Register Action in order to be applied to packets at line rate. In this work, we consider a monitor recognizing patterns in packets passing through a single switch pipeline. A switch containing multiple pipelines operating in parallel could contain multiple monitors.

To simplify our implementation, we build on Lucid [25], an event-driven programming language for PISA switches. Lucid programs declare events (i.e., notifications of data plane packet arrival or network control signals) and corresponding handlers (i.e., code to react to events). Lucid programs are compiled to P4 code that runs on PISA switches. Both P4 and

Lucid are useful intermediate languages simplify our implementation, but are not critical for FLM’s key abstractions.

## 3 Example walk through

In this section, we walk through an example monitoring task for the DHCP protocol step-by-step to show how FLM enables network programmers to more easily build flexible, line-rate packet sequence monitors.

## 3.1 DHCP Anomaly Detection

Suppose a network operator wants to verify that DHCP, which enables clients to lease IP addresses from a server, is not being misused. DHCP begins with the client broadcasting a "Discover" message, to which the server responds with an "Offer" message with available IP addresses. The client sends a "Request" message for an address, which is confirmed with an "Acknowledge" from the server. The client is then expected to use the acknowledged IP until the end of its lease.

The operator wants to ensure that clients only use their assigned IP. This monitoring task can be performed on the access switch that processes all client communication, includ ing that with the DHCP server. Misuse would appear as a packet sequence belonging to a client, identified by its MAC (link-layer address), of some number of packets (the DHCP protocol), a DHCP "Acknowledge," and then a packet whose source IP does not match the acknowledged one. Below, we show how FLM’s core abstractions help achieve this goal.

Events. FLM programs are written in terms of events. For our task, we can define these two events:

```c
event DHCP_Ack(int cip, int cmac);
event IP_Pkt(int sip, int smac);
```

Events are detected by parsing packets that arrive at the switch. From the DHCP\_Ack packet, the system parses the DHCP message payload and extracts the client’s MAC and new IP. Other packets are parsed as generic IP\_Pkts, from which the source IP (sip) and MAC (smac) are extracted.

Patterns. FLM patterns are regular expressions over events, including concatenation (.) and closure (∗). To begin to tackle the problem DHCP misuse, a programmer might create the following pattern, which identifies the presence of a DHCP\_Ack amongst any number of other IP packets:

$$
\mathrm { I P \_ P k t ^ { * } } \mathrm { ~ . ~ } \mathsf { D H C P \_ A c k } \mathrm { ~ . ~ } \mathsf { I P \_ P k t ^ { * } }
$$

Recording parameters. The pattern above would match any use of the DHCP server. It recognizes an event sequence, but not the event parameters. Including one character for every possible IP address in the regular expression alphabet would make it too large. Instead, FLM patterns allow for the binding of parameters to recognize patterns over very large alphabets (e.g., all IP addresses). The operator can record the value of the client’s assigned IP in the DHCP\_Ack messsage by writing:

FLM Program FLM Intermediate Representation   
entry event DHCP\_Ack(int cip, int cmac); re<2048> dhcp\_misuse =   
entry event IP\_Pkt(int sip, int smac);   
spec<2048> dhcp\_misuse = 2 IP\_Pkt<sup>∗</sup>   
IDX = { 3 .DHCP\_Ack(@int assigned = cip)   
| DHCP\_Ack −> {hash(cmac)} 4 .(IP\_Pkt(sip == assigned))<sup>∗</sup>   
6 | IP\_Pkt −> {hash(smac)} 5 .IP\_Pkt(sip != assigned);   
7 } 6 entry event DHCP\_Ack(int cip, int cmac) {   
8 DETECT { 7 idx = hash(cmac);   
9 IP\_Pkt<sup>∗</sup> 8 if (transition(dhcp\_misuse, idx, this)) {   
10 .DHCP\_Ack(@int assigned = cip) 9 (...user−defined response...);   
10 }}   
11 .(IP\_Pkt(sip == assigned))<sup>∗</sup>   
11 entry event IP\_Pkt(int sip, int smac) {   
12 .IP\_Pkt(sip != assigned)   
12 idx = hash(smac);   
13 } => { 13 if (transition(dhcp\_misuse, idx, this)) {   
14 (...Some user response here...);   
15 }; 14 15 }} (...user−defined response...);  
Figure 1: An FLM program that monitors for DHCP misuse, and its translation with explicit state machine transitions.

DHCP\_Ack(@int assigned = cip)

This pattern will match any DHCP\_Ack packet, and record the value of its cip parameter in the new variable assigned. To check whether future packets use this IP, the operator can add a predicate over the parameters of an IP\_Pkt by writing:

```python
IP_Pkt(sip == assigned)
```

This pattern will match any IP\_Pkt event whose sip parameter equals assigned. In our application, we also need the negation (IP\_Pkt(sip != assigned)). Hence, using binding and predicates, the operator can now construct the following FLM pattern to detect DHCP misuse from a client:

IP\_Pkt<sup>∗</sup>   
.DHCP\_Ack(@int assigned = cip)   
.IP\_Pkt(sip == assigned)<sup>∗</sup>   
.IP\_Pkt(sip != assigned)

Arrays of patterns. The above pattern characterizes an anomaly in the communications with a single client. In reality, an operator wants to monitor many clients. To track multiple clients, one specifies an array of patterns (in this case of size 2048), which will all be active simultaneously:

spec<2048> dhcp\_misuse = ...

Next, one must specify a mapping of events to patterns, so all clients with the same MAC are identified and applied to the same pattern. The operator provides an indexing function, which computes an array index from the values carried by each event. For DHCP\_Ack events, the index is the hash of the client MAC. For IP\_Pkt events (to catch the outgoing packets), the index is the hash of the source MAC.

IDX = {   
| DHCP\_Ack −> {hash(cmac)}   
| IP\_Pkt −> {hash(smac)}   
}

The expressions for each index calculation are user-defined. If the operator wishes to prevent hash collisions, they can implement algorithms such as probabilistic data structures or detect collisions by storing keys and siphoning overflows to a software controller, as in Sonata and Aragog [11, 28].

Responses. Finally, the operator will want to react to detected misuse somehow—perhaps by blocking the client or logging the anomaly. FLM allows users to react however they choose by invoking an arbitrary Lucid subroutine.

Putting it all together. The left side of Figure 1 shows the combination of all the features above in an FLM program implementing the DHCP specification. The spec declaration generates an array of size 2048, where each index represents one copy of the FLM pattern. The IDX block identifies the flows, the DETECT block contains the pattern, and the block after "=>" contains the response.

## 3.2 Compilation Overview

We compile FLM programs to Lucid and use the Lucid compiler to generate P4. While Lucid frees us from defining event parsers in P4, we must still map our pattern-based programs to PISA stages. This presents two key challenges:

1. To match a pattern, the program must both update the register holding the values of the variables stored in the pattern (for example, storing a particular client IP in the assigned variable in the DHCP example) and update the register holding the position in the pattern. However, this requires too much memory and computation to fit into a single stage and register, as it must in order to keep the state of the pattern up-to-date.

2. It is not even clear how to implement an arbitrary pattern that does not contain variable bindings. For example, consider a state machine representing a pattern without any variable bindings. A simple implementation of its transitions would take the form of:

```c
1 //Compute the character using the old variables
2 if (event.type == DHCP_Ack) {
3 c = ACK;
4 //On ack, update the store value
5 assigned := event.cip;}
6 if (event.type == IP_Pkt and sip != assigned) {
7 c = IP0;}
8 if (event.type == IP_Pkt and sip == assigned) {
9 c = IP1;}
10 // Synthesized mapping f from character to value
11 f(c){ if (c == ACK) {return 12;}
12 if (c == IP0) {return 0;}
13 if (c == IP1) {return 12;}}
14 // Synthesized mapping g from character to value
15 g(c){ if (c == ACK) {return 2;}
16 if (c == IP0) {return 8;}
17 if (c == IP1) {return 9;}}
18 // Synthesized update function to do transition
19 update_state(curr, x, y) {
20 if(curr + y < 3){
21 return x ⊕ 5;}
22 else{
23 return curr & 3;}}
24 //Update the stored state using the f and g maps
25 state := update_state(state, f(c), g(c));
```

![](images/44ef175729da4e3352e9d404686fd6cd70a54879f23086d879f896dd5c157592.jpg)  
Figure 2: A DFA representation of the translated DHCP FLM pattern the memop for its transition function, and preamble code to compute the input character and variable updates. All integers are 4 bits, and the update function uses addition overflow to model the transitions correctly.

transition (state, input):   
if(state == s1 and input == i1):   
return s2;   
else if (state == s1 and input == i2):   
return s3;

This will contain more branches than are allowed in a single stage for most machines. However, the transition must fit into a single stage in order to read and write at line rate. The reason for this is that the transition de pends on the current state of the machine, which is only available after reading a register. In PISA, registers can only be accessed once per pipeline pass, so the transition must occur at the same time as the read.

Solution overview. We solve these challenges by carefully compiling an FLM program in a series of steps. In a preprocessing step, we transform the FLM program to an intermediate representation. This step inserts explicit "transition" statements into each event handler that will be compiled away later, and keeps the FLM pattern definition as a global definition. In the first step, we break a pattern into a series of variable updates and predicate computations that computes an input character from a finite set determined by the event type and predicate evaluations. This solves the first challenge above, as we can move all of the variable storage and predi cate computation into earlier stages. In the second step, we transform a pattern without bindings into a classical regular expression over the input characters from the first step, and synthesize an implementation of the corresponding DFA in a single stage. Condensing the transition function into a single stage solves problem 2, but is difficult as it requires searching through all possible state numberings and bit-wise ALU operations for one that satisfies all transitions. We offload this hard work to an automated SMT solver.

Preprocessing on DHCP. We translate the DHCP FLM program into an intermediate representation that allows for more control of the inputs to an underlying state machine. The core data structure is re<size>, which defines an array of state machines with size indices that match an FLM pattern. The pattern is copied from the high-level program. To interact with it, the expression transition(name, idx, ev) applies the event ev to the state machine at index idx, and evaluates to a boolean indicating whether or not the sequence of events applied to it so far matches the FLM pattern name. For the DHCP example, in the handler of each event, we compute the index using the expressions provided in the highlevel program (hashing the MAC address). Then, we add transition(dhcp\_misuse, idx, this), where this represents the event for the current handler. If that returns true, we run the user-defined response code. The right side of Figure 1 shows the intermediate representation with explicit transition statements in event handlers.

Step 1 for DHCP. The next two steps compile the remaining FLM pattern and transition statements from the intermediate representation into simple assignments and register operations. We will refer to the pseudocode in Figure 2, which represents the implementation of one transition statement. First, we separate out the variable bindings. For the DHCP ex ample, it is enough to store the parameter of the first DHCP\_Ack event in the variable assigned. Furthermore, we wish to compute an input character c from a finite alphabet by evaluating the predicates in the FLM pattern. This alphabet is composed of all of the event types of the original, followed by bit strings representing the values of the predicates. Because IP\_Pkt appears with a predicate, it is expanded to the letters IP\_Pkt1 and IP\_Pkt0. DHCP\_Ack does not appear with one, so it stays as is. These translations are shown in Lines 1–9 of Figure 2.

Step 2 for DHCP. In this step, we will translate the FLM pattern into a classical regex over the alphabet described above, and then implement its transition in a single stage. To translate the pattern, events that appear with a predicate become unions of any event with the same type where that predicate is true; similarly, events without a predicate are unions of any event of their respective type. Other constructs such as concatenation and closure remain as they are. For this example, the translated alphabet is the set {DHCP\_Ack, IP\_Pkt0, IP\_Pkt1} and the classical regex is:

(IP\_Pkt0 + IP\_Pkt1)<sup>∗</sup>   
.DHCP\_Ack   
.IP\_Pkt1<sup>∗</sup>   
.(IP\_Pkt0)

Next, we translate this classical regex into a DFA and synthesize its implementation in a single pipeline stage. This is required as a naive implementation of the transitions would not fit in the limited computation available in one stage. Instead, we search through all of the state numberings and bit-wise operations to find ALU operations that complete all transitions correctly. On the right side of Figure 2, we show a picture of the DFA representing the above regex. To implement it, we take advantage of the fact that a single register read-modifywrite action can take up to two arguments computed in prior stages. Given a DFA, we search for the following:

• A mapping from states to integers, as shown by numbers preceding each state in Figure 2 (e.g. Start is numbered 0).

• Two mappings (f and g) from the alphabet to integers that will be used as inputs to the read-modify-write instruction. These are shown on lines 11 and 15 of Figure 2. Because they can be computed in earlier stages, we can use lookup tables to implement them, which are not available when updating the DFA state.

• A read-modify-write instruction that implements the transition function of the DFA using operations available on the switch and results from the f and g mappings. This is shown on line 19 of Figure 2.

The code in Figure 2 is laid out on the switch to compute c, f, and g. In Figure 1, the re definition is replaced with a register definition, and each transition statement is replaced with the code in Figure 2: it first reads and updates the variables at the current index, then computes the input character and its corresponding mapping values, and finally applies the transition function to the state register with those values. It outputs whether the result represents an accepting state in the DFA (in this example, result was 5 for "Acc").

## 4 FLM Language Definitions

In this section, we describe the FLM language, provide its regular-expression-like syntax, and define the language’s semantics over packet traces. In section 6, we prove that our compiler translations are correct: the low-level switch program correctly implements the high-level pattern semantics.

## 4.1 FLM Language

The FLM language is a wrapper to provide access to the expressive FLM patterns. An FLM program consists of:

1. A name and size, written spec<i> myname = ... where i is the number of replicated state machines.

2. An IDX = {...} block which determines which index to use for each event.

3. Optionally, a DATA {...} block that declares one or more registers to be used for a stateful response to a sequence match (for example, counting matches).

4. A DETECT{pat} => {response} block, where pat is an FLM pattern and response is Lucid code indicating what to do when the pattern is recognized.

Finally, to recognize properties such as liveness or timeouts, such as detecting half-open TCP queries [21], we provide a special event called maintenance. This event is guaranteed to eventually visit every state machine in a spec, so it acts as a final event to match a pattern that might never observe any more packets arriving. More about maintenance events is included in the Appendix.

## 4.2 Syntax and Semantics of Patterns

In each FLM program, there is a finite set A of event types, such as DHCP\_Ack and IP\_Pkt. An event is a pair of an event type a ∈ A and an integer z, written a⟨z⟩. While this only includes events with a single parameter, it generalizes easily to any number of parameters. The top of Figure 3 shows the syntax of an FLM pattern. We allow predicates over the parameters of events $( a \langle p \rangle )$ to denote events of type a whose parameter satisfies p. We also allow binding parameters in events (a⟨@y; p⟩) for use in predicates.

Patterns (and their contained predicates) are evaluated under an environment. An environment E is a mapping from variables to integers, with its domain denoted by Dom(E).

![](images/2d24e7f6eb92a3a06938403fa5ffe7722d924ccefcf4a37aee822eb492090108.jpg)  
Figure 3: Technical cheat sheet. Definitions for FLM patterns and their derivatives.

The empty environment is denoted by ".". A predicate p is a function from integer to boolean that may contain one or more free variables, and is closed under an environment E if the free variables of $p$ are contained in $D o m ( E )$ . The evaluation of a predicate p applied to an integer z under an environment E is denoted by $[ [ p ( z ) ] ] _ { E } ,$ , and exists if $p$ is closed under E.

In this section (except for the DHCP pattern, for continuity), we use lambda notation to define predicates. For example, $\lambda x . ( x \geq 1 0 )$ is a predicate that returns true if the given integer is at least 10. We use the standard semantics of lambda functions. Finally, an FLM pattern r is closed under an environment E if all of its free variables appear in E.

On the bottom of Figure 3, we show the semantics of an FLM pattern. Each FLM pattern defines a set of strings of events that belong to its language. A binding has a scope for its variable. Predicates within the scope can use the variable. For example, $[ { a } \langle @ y ; \lambda x . t r u e \rangle . ( { b } \langle \lambda x . ( x = = y ) \rangle ) ]$ <sub>.</sub> is the set of any event of type a (the predicate is always true) followed by one of type b with the same parameter $( \mathbf { e . g . } a \langle 1 2 \rangle . b \langle 1 2 \rangle )$ Constructors of FLM patterns are defined similarly to those of classical regular expressions; $[ [ r + s ] ] _ { E }$ and $[ [ r \& s ] ] _ { E }$ represent union and intersection of the sets $[ [ r ] ] _ { E }$ and $[ [ s ] ] _ { E }$ , respectively, and $[ [ r ^ { * } ] ] _ { E }$ represents zero or more copies of $[ [ r ] ] _ { E }$

## 4.3 FLM Intermediate Representation

The FLM intermediate representation simplifies the higherlevel language features to leave just the patterns. It includes two new features not present in Lucid:

1. re<i> myname = pat is a statement that defines an array of i finite state machines named myname, which each recognize the FLM pattern pat.

2. transition(myname, idx, ev) is an expression that applies a transition with the event ev to the state machine at index idx of myname. It evaluates to true if the state machine is in an accepting state (the pattern has been recognized), and false otherwise.

An FLM program is transformed into the definition of a state machine with the same pattern, size and name. Then, at the beginning of each event handler, the compiler adds the following code:

if (transition(myname, idx, this)) {   
response;   
}

myname is the name of the state machine, this is the event to transitioned with (the current event for the handler), idx is computed using the IDX block, and response is the userdefined response.

## 5 From FLM patterns to Regular Expressions

We showed in section 3 how to build a DFA and some preamble code for the DHCP example. Here, we describe more generally how to translate an FLM pattern into a regular expression, which we translate to a DFA in section 7. Due to hardware restrictions, we cannot complete all of the actions necessary to store variables, evaluate predicates, and transition pattern state machines in one stage, so our plan is to carefully separate those operations into a series of stages. First, we lift variable bindings out of patterns, then remove predicates to reduce the problem to implementing a finite state machine over a finite alphabet where events are paired with bits representing the predicates in a pattern.

## 5.1 Lifting out variable bindings

A binding FLM pattern has the form $b \langle \textcircled { a } y ; p \rangle . r .$ These may occur deep within a pattern, posing a problem for implementing the variable bindings in a pipeline stage before the pattern state. In order to place bindings in an earlier stage, binding occurrences must depend only on the incoming event and environment, not the state of the pattern. We move the bindings to the top-level of a pattern while preserving its semantics by introducing a new form of patterns:

$$
b \langle \ @ y \rangle \triangleright r
$$

Intuitively, this construct binds the first occurrence of an event with type $b \mathbf { \bar { s } }$ value to the variable y, and then proceeds with matching r. The key aspect of the ▷ syntax is that it separates the binding out from the rest of the pattern. Our goal is to move these bindings all the way to the top-level using rewrite rules, to get a pattern that is written as a series of bindings, followed by a pattern without any variable changes at all. We show how this works on the DHCP example:

IP\_Pkt<sup>∗</sup>   
.DHCP\_Ack(@int assigned = cip)   
.(IP\_Pkt(sip == assigned))<sup>∗</sup>   
.IP\_Pkt(sip != assigned)

The first rule converts an $" \ @ "$ binding into a $" \triangleright "$ one in place.

```lisp
IP_Pkt<sup>∗</sup>
.DHCP_Ack(@int assigned = cip)▷
(DHCP_Ack
.IP_Pkt(sip == assigned)<sup>∗</sup>
.IP_Pkt(sip != assigned))
```

The second rule moves the binding up by one level.

```lisp
DHCP_Ack(@int assigned = cip)▷
(IP_Pkt<sup>∗</sup>
.DHCP_Ack
.IP_Pkt(sip == assigned)<sup>∗</sup>
.IP_Pkt(sip != assigned))
```

This pattern has the same semantics as the original, but is in prefix form: a binding followed by a binding-free pattern.

Definition 1. An FLM pattern s is binding-free ifit contains neither ▷ nor @.

In the last DHCP example above, the binding-free pattern is the portion after the ▷.

Definition 2. An FLM pattern r is in prefix form if it is written as $B \triangleright s ,$ where B is a series of bindings $( b _ { 1 } \langle @ y _ { 1 } \rangle$ ▷ $b _ { 2 } \langle \textcircled { a } y _ { 2 } \rangle _ { \cdot \cdot \cdot } ) _ { \cdot }$ , and s is binding-free.

The last version of the DHCP pattern above is in prefix form. FLM patterns in prefix form cannot contain @ bindings, as they are all converted to the ▷ syntax. The semantics of the ▷ operator is the union of two sets. The first covers cases when the binding is required. In this case, the binding $b \langle \ @ y \rangle \triangleright r$ should bind the value of the first occurrence of event b to the variable y. The second covers cases when the variable y is not used to match the pattern. For example, the pattern:

$$
b \langle @ y \rangle \mathstrut _ { \mathbb { P } } \left( a \langle \lambda x . t r u e \rangle + ( b \langle \lambda x . t r u e \rangle . a \langle \lambda x . x = = y \rangle ) \right)
$$

is meant to define either any string with a single event of type a, or a sequence of an event of type b followed by a where their parameters match. However, in the case of a single a event, the binding is not needed. For this case, we quantify over all possible values for y when defining it, which ensures the value of y does not matter for matching.

Definition 3.

$$
\begin{array} { r l } { \mathbb { [ } b \langle \ @ y \rangle \mathsf { \tiny \triangleright } r \mathbb { ] } _ { E } } & { = \{ w _ { 1 } . b \langle z \rangle . w _ { 2 } \in \mathbb { [ } r \mathbb { I } _ { E , y  z } \mid b \notin w _ { 1 } \} } \\ & { \cup \{ w \mid b \notin w a n d \forall z . w \in \mathbb { [ } r \mathbb { I } _ { E , y  z } \} } \end{array}
$$

In section 6, we show that if the rewrite rules can transform a regular expression into a new one that is in prefix form, it can always be implemented in a pipeline. A full list of rewrite rules is contained in the Appendix. For all of these rules, we show that if r is rewritten to $r ^ { \prime } ,$ , then for all environments E under which r is closed, $[ [ r ] ] _ { E } = [ [ r ^ { \prime } ] ] _ { E }$

Unimplementable patterns The rewrite rules are not complete. Some patterns cannot be easily rewritten into prefix form to be recognized in a pipeline. For example, the following pattern fails to reach prefix form:

$$
a \langle \lambda x . t r u e \rangle . a \langle \ @ y \rangle . a \langle \lambda x . x = = y \rangle
$$

This is meant to define a sequence of three events of type a, where the parameters of the second and third events match. This is semantically well defined, but it cannot be implemented easily because the variable updates happen before accessing the pattern state. When an a event arrives, the decision to record y must be made without knowledge of previous events. Our rewrite rules would reject this pattern. This could arise in some compound monitors: for example, extending the DHCP example to bind the unassigned $\mathtt { s i p }$ and check that it is subsequently used as part of another pattern, such as one for a generic TCP handshake. This would fail because the binding would not be with the first IP\_Pkt. We included some explicit rejected patterns in the Appendix.

## 5.2 Translating events

Now, we will focus on recognizing a binding-free pattern by translating it into a DFA over a new alphabet.

Alphabet. The alphabet is formed by combining all of the event types of the pattern with all possible combinations of values of the predicates. As shown in subsection 3.2, the alphabet for the DHCP example is {DHCP\_Ack, IP\_Pkt0, IP\_Pkt1}. IP\_Pkt appears with a bit representing the value of the associated predicate, and DHCP\_Ack remains as it is because it does not appear with a predicate.

In general, the alphabet for the translation of an FLM pattern r is defined as follows, where bin(n) is the binary representation of a natural $n , P ( a )$ is the list of all of the predicates in r for event type a, and A is all of the event types:

$$
\{ a . \mathrm { b i n } ( n ) | a \in A \land n < 2 ^ { l e n ( P ( a ) ) } \}
$$

Events. We need to take a single concrete event $a \langle z \rangle$ and output a character in the new alphabet. To do this, we define the letter translation $T _ { l } ,$ , which keeps the event type and appends each predicate’s evaluation under the given environment. In our example, consider an IP\_Pkt event where $\mathtt { s i p } = \mathtt { 1 0 . 0 . 0 . 1 }$ . If the environment contains the mapping from assigned to 10.0.0.1, then the translated letter is IP\_Pkt1. Otherwise, it is IP\_Pkt0.

Definition 4. The event translation

$$
T _ { l } ( a \langle z \rangle , E , P ) = a [ [ p _ { 1 } ( z ) ] ] _ { E } . . . [ [ p _ { n } ( z ) ] ] _ { E }
$$

## 5.3 Eliminating predicates from patterns

Now, we translate a binding-free pattern into a classic regular expression over a finite alphabet by eliminating all remaining predicates. The translation, called $T _ { r e } ,$ maps events with predicates to unions of characters with the same event and the corresponding predicate being true. The formal definition is in the Appendix. For example, IP\_Pkt(sip == assigned) is translated to the pattern IP\_Pkt1. Because IP\_Pkt alone specifies no predicates, it is translated to the pattern (IP\_Pkt0 + IP\_Pkt1). Union, intersection, concatenation, and closure all just apply the translation recursively. The full translation of the DHCP pattern is:

```c
(IP_Pkt0 + IP_Pkt1)<sup>∗</sup>
.DHCP_Ack
.IP_Pkt1<sup>∗</sup>
.IP_Pkt0
```

## 6 Translation Correctness

In this section, we present the theorem of correctness for our translations. Intuitively, this means that a translated string of events is accepted by a translated regular expression exactly when the original string of events is in the language of the original pattern, assuming that the variable updates are performed correctly. We first introduce the concept of derivatives, which formalize what should happen when a single event is processed. Then, we state our main theorem, which relates a series of derivatives to processing using our translations.

## 6.1 FLM Pattern Derivatives

Derivatives of FLM patterns formalize what happens when one event arrives. We will define one for binding-free FLM patterns and one for lists of bindings. A derivative of a pattern, $D _ { r e } ,$ is taken with an event and an environment. It outputs a new pattern, which represents the remaining pattern to be matched. We illustrate this by example with the DHCP pattern matching a string of events on the left of Figure 4. The last pattern is ε, which means that the original DHCP pattern accepts the string of events. The full derivative rules used are shown on the right of Figure 4. This also shows the binding derivative, which takes a series of bindings, an event, and an environment, and outputs a new binding and environment with the correct variable updates.

Formally, we show that the outputted pattern of a derivative contains all the strings that would form word in the language of the input pattern when concatenated to the input event:

Theorem 1. For all $a , z , s , E$ where s is binding-free and closed under E:

$$
\begin{array} { r } { \mathbb { [ } D _ { r e } ( a \langle z \rangle ; s ; E ) \mathbb { I } _ { E } = \{ w \mid a \langle z \rangle . w \in \mathbb { [ } s \mathbb { I } _ { E } \} } \end{array}
$$

## 6.2 Correctness Theorem

Our translations are correct if, after we translate an FLM pattern into a DFA with $T _ { r e } ,$ , and feed it a string of events translated with $T _ { l } ,$ the DFA accepts only when the original string of events is in the language of the original pattern.

We show that the relation between a pattern s and its translated DFA via $T _ { r e }$ is preserved when transitioning the DFA using characters translated with T<sub>l</sub>. In particular, taking the FLM pattern derivative of s with an event and then translating it to a DFA is the same as transitioning $T _ { r e } ( s )$ with a translated event. At the end of a string of events, we test whether the translated DFA is accepting, which is equivalent to string being in the language of the original pattern.

To state this formally, we define the translation of a word (a string of events), which repeatedly applies T<sub>l</sub> and $D _ { b i n d }$ to transform the word into a string of finite-alphabet characters, given a list of bindings, an inital environment, and a list of predicates. The translated example word from Figure 4 would be DHCP\_Ack.IP\_Pkt1.IP\_Pkt0.

Definition 5. The word translation

$$
\begin{array} { r l } & { T _ { w } ( a _ { 1 } \langle z _ { 1 } \rangle \dots a _ { n } \langle z _ { n } \rangle , B , E , P ) = } \\ & { } \\ & { T _ { l } ( a _ { 1 } \langle z _ { 1 } \rangle , E , P ) . T _ { w } ( a _ { 2 } \langle z _ { 2 } \rangle \dots a _ { n } \langle z _ { n } \rangle , B ^ { \prime } , E ^ { \prime } , P ) } \\ & { \cdot B ^ { \prime } , E ^ { \prime } = D _ { b i n d } ( a \langle z \rangle ; B ; E ) } \end{array}
$$

The word translation of ε is ε. The rewrite rules described in subsection 5.1 preserve the semantics of patterns. They also preserve a property we call implementability, which means that the derivative of a pattern with events that are not binding is semantically equivalent no matter the assignments to unbound variables. This property holds if input patterns bind variables using the first occurrence of an event type, and always use variables after they are bound. We show an unimplementable pattern in section 5. For the technical definition, see the Appendix. Finally, we have our correctness theorem, which states we can check whether a translated word is in the language of a translated regular expression to determine if a word matches a pattern. Asgn0(B) simply assigns 0 to each variable of B, so that there are never undefined variables. The proof is by induction on the length of a word and is contained in the Appendix.

Theorem 2. For any word w, binding list B, pattern s, environment $E ,$ and predicates P, ifB ▷ s is in prefixform, closed under E, and implementable, then:

$$
T _ { w } ( w , B , ( E , A s g n 0 ( B ) ) , P ) \in L ( T _ { r e } ( s , P ) ) \iff w \in [ [ B \triangleright s ] ] _ { E }
$$

![](images/f48a9f6bf2c9acea6f06c5773e6f7d7940cd3a9f2dade1f5400b397cf4f33023.jpg)

![](images/c6ee6f0b7c52c771edf6ca8a282dce9c6725a2b6609839f254a9b7f6727fef3f.jpg)  
Figure 4: The progress of matching a string with the DHCP example. The left column contains the binding-free patterns, and the right tracks the environment. The arrows indicate the pattern derivative with the incoming event and current environment Acceptance is indicated by the empty string, ε.

![](images/6a74621cac6b910dfa2bfb32c3f0d12e3a65a9438264472e200180e745167b7b.jpg)  
Figure 5: A syntax template for a single register action to be synthesized. Blue-bubbled brackets represent choices between the expressions in the brackets. Red-bubbled brackets represent choices between the operators in the brackets. Each c<sub>i</sub> represents a constant chosen by the synthesizer.

## 7 DFA Synthesis

The previous section reduced the problem of matching FLM patterns to matching specially constructed regular expressions, but it is still not clear how to do this at line rate. In this section, we show how to synthesize code to perform the classical regex derivative (a DFA transition) in order to use theorem 2. We use SMT-based synthesis to fit a transition function into at most four register actions, the maximum allowed on the Tofino.

## 7.1 Synthesis goal

To implement a DFA’s transition function within the allowed register actions, the synthesizer will attempt to cleverly assign numbers to the DFA states and alphabet while generating a short function composed of a fixed number of simple instructions like bitwise operations, arithmetic operations, and conditional branches. The function will calculate the next state given the current state and input event without the need to enumerate DFA transitions.

We take as input a DFA and a bitvector length l. A DFA is a five-tuple $( Q , \Sigma , \ S , q _ { 0 } , F )$ , where: $Q = \{ q _ { 0 } , q _ { 1 } , \cdots \}$ is a finite set of states with initial state $q _ { 0 } , \Sigma = \{ \pmb { \sigma } _ { 0 } , \pmb { \sigma } _ { 1 } \cdot \cdot \cdot \}$ is a finite set of alphabet symbols, $\delta : Q \times \Sigma  Q$ is the transition function, and $F \subseteq Q$ is the set of accepting states. For the DHCP example from subsection 3.1, the DFA has $Q =$ {Start,Acked,Acc,Re j}, $\Sigma = \{ A c k , I P 0 , I P 1 \}$ $F = \left\{ A c c \right\}$ and δ as shown in Figure 2.

We output a function to implement the state machine’s transition on the Tofino or any other hardware whose memory update is at least as expressive. Specifically, we output:

• A mapping R from Q to $\{ 0 , \ldots , 2 ^ { l } - 1 \}$ that uniquely numbers the states, and by convention we fix $R ( q _ { 0 } ) = 0$

• Two mappings f and g from Σ to $\{ 0 , \ldots , 2 ^ { l } - 1 \}$ . These are passed as arguments to the register actions.

• A mapping whichop from Σ to {0,1,2,3} that indicates which register action each character will use.

• Up to four register actions that take the values of the maps $R , f ,$ and $g$ on the current state q and input character σ, and output $R ( \delta ( q , \sigma ) )$ for all the letters in Σ that use them. Furthermore, the functions must follow the syntax from Figure 5 in order to fit into a single register action.

An example of correct outputs for the DHCP example is also shown in Figure 2 (all characters use the same function).

## 7.2 Synthesis implementation

To come up with these outputs, we use an SMT solver to do syntax-guided synthesis [1]. We make one bitvector variable for each state (the values of R), two bitvectors for each letter (f and g), and booleans to determine whichop. To make the templates, we make boolean indicator variables for which operations, comparisons, and boolean comparisons are used. Then, we encode the templates as constraints over the state variables. If a satisfying assignment is found, we read it to get the output. An interesting problem is to find the best template for synthesis. This is discussed more in subsection 9.3.

## 8 Implementation

We implement the FLM compiler atop the Lucid framework [19, 25] using approximately 1500 lines of OCaml available on GitHub<sup>1</sup>. We implemented DFA synthesis code in the compiler in OCaml using the z3 SMT solver [30]. It first transforms each FLM pattern into prefix form and translates it to a classical regular expression. Then, it converts the pattern into a DFA and runs syntax-guided synthesis to generate the corresponding mappings and memops, expressed as an intermediate representation Lucid program. This program is subsequently compiled using the existing Lucid framework’s backend and vendor-provided P4 compiler (bf-p4c) to generate the final data plane program binary. We use ocamlc 4.14.0, z3 4.11.2, and bf-p4c 9.13.0.

## 9 Evaluation

We evaluate FLM by using it to implement a diverse set of sequence monitoring tasks of interest to network operators. We identified 15 such tasks from prior work, and implemented them alongside a Lucid program that used the same events. All of the monitored patterns are listed in the Appendix.

Figure 6a shows these programs and summarizes our results, including the lines of code needed to express the examples, the synthesized DFA complexity and synthesis time, and the stages used. We are able to express each of the 15 tasks in the FLM language, pointing to its flexibility. The table shows lines of code as a proxy for ease of use. We see that FLM programs are short and all tasks are expressed in a few 10s of lines. In contrast, when translated to Lucid these programs are 5-10x bigger, which is a proxy for implementation effort of expressing these tasks directly in P4.

Our compiler is able to compile each of the programs to the Intel Tofino, which demonstrate the line-rate monitoring capabilities of FLM.

## 9.1 Compilation time

Figure 6b shows the compilation time for each program on an AWS EC2 t3.medium server with 4GB memory and 2 vCPU (unlimited burst). We break the total compilation time into the frontend (Lucid compiling) and backend (P4 compiling). Note that the Lucid time includes the synthesis time from Figure 6a. We see that most programs need little time (seconds) to complete our compilation steps. Although the DFA synthesis step depends on the complexity of the pattern and is theoretically NP-Hard, all tasks finish in a few minutes.

Programs decorated with FLM have slower compilation time for both the Lucid compiler backend and the vendor P4 compiler. This is caused by the additional statements added to the IR and the resulting overhead for optimizing the pipeline layout, and mostly depends on the complexity of the original program. The complexity of the pattern (aside from additional variables) does not affect the backend’s and vendor compiler’s compiling time. All implementations take roughly the same time to compile once synthesized.

## 9.2 Hardware Resource Utilization

Figure 6c shows the hardware resource usage of the Tofino binaries for each program. The three most relevant metrics for FLM are the number of pipeline stages used (Figure 6a), the percentage of metadata fields (PHV) allocated, and the percentage of instruction words (VLIW) allocated.

Depending on the complexity of pre-processing involved in translating events (packets) to letters in the pattern, FLM compiles programs into 6-10 stages, all comfortably fitting within the Intel Tofino v1 (12 stages). The DFA itself always uses a single stage, regardless of the complexity of the pattern. The additional stages take care of the Lucid event handling and control flow, as well as predicate computation. Because there are data dependencies between stages arising from control flow, these stages are not always "full;" additional unrelated programs can fit alongside them without using more stages, as the preprocessing steps are parallelized with existing logic.

Meanwhile, FLM programs use reasonable resources: adding FLM to an existing Lucid program only consumes 1-15% additional PHV and VLIW, much of which is for setup (parsing and pre-processing). Interestingly, the resourge usage for some tasks goes down with added FLM monitoring due to the additional stage usage.

<table><tr><td rowspan=2 colspan=1></td><td rowspan=1 colspan=3>Lines of code</td><td rowspan=1 colspan=1>DFA</td><td rowspan=1 colspan=1>FLMTime(s)</td><td rowspan=2 colspan=1>Stages</td></tr><tr><td rowspan=1 colspan=1>Lucid</td><td rowspan=1 colspan=1>IR</td><td rowspan=1 colspan=1>P4</td><td rowspan=1 colspan=1>(Q,Σ)</td><td></td></tr><tr><td rowspan=1 colspan=1>A: Cuckoo Firewall [25]</td><td rowspan=1 colspan=1>171</td><td rowspan=1 colspan=1>388</td><td rowspan=1 colspan=1>1795</td><td rowspan=1 colspan=1></td><td rowspan=1 colspan=1></td><td rowspan=1 colspan=1>10</td></tr><tr><td rowspan=1 colspan=1>A1: Cuckoo Insertion</td><td rowspan=1 colspan=1>+14</td><td rowspan=1 colspan=1>+268</td><td rowspan=1 colspan=1>+616</td><td rowspan=1 colspan=1>(9,5)</td><td rowspan=1 colspan=1>7.6</td><td rowspan=1 colspan=1>+0</td></tr><tr><td rowspan=1 colspan=1>B: Stateful Firewall [25]</td><td rowspan=1 colspan=1>34</td><td rowspan=1 colspan=1>91</td><td rowspan=1 colspan=1>578</td><td rowspan=1 colspan=1>-</td><td rowspan=1 colspan=1>-</td><td rowspan=1 colspan=1>6</td></tr><tr><td rowspan=1 colspan=1>B1: Firewall Correctness</td><td rowspan=1 colspan=1>+10</td><td rowspan=1 colspan=1>+100</td><td rowspan=1 colspan=1>+308</td><td rowspan=1 colspan=1>(4,4)</td><td rowspan=1 colspan=1>.8</td><td rowspan=1 colspan=1>+4</td></tr><tr><td rowspan=1 colspan=1>C: SipHash [29]</td><td rowspan=1 colspan=1>185</td><td rowspan=1 colspan=1>260</td><td rowspan=1 colspan=1>2072</td><td rowspan=1 colspan=1></td><td rowspan=1 colspan=1>1</td><td rowspan=1 colspan=1>8</td></tr><tr><td rowspan=1 colspan=1>C1: SipHash Rounds</td><td rowspan=1 colspan=1>+30</td><td rowspan=1 colspan=1>+125</td><td rowspan=1 colspan=1>+981</td><td rowspan=1 colspan=1>(17,3)</td><td rowspan=1 colspan=1>19.9</td><td rowspan=1 colspan=1>+0</td></tr><tr><td rowspan=1 colspan=1>D: Chain Replication [31]</td><td rowspan=1 colspan=1>126</td><td rowspan=1 colspan=1>223</td><td rowspan=1 colspan=1>1319</td><td rowspan=1 colspan=1>-</td><td rowspan=1 colspan=1>-</td><td rowspan=1 colspan=1>10</td></tr><tr><td rowspan=1 colspan=1>D1: Sequence Numbers</td><td rowspan=1 colspan=1>+10</td><td rowspan=1 colspan=1>+75</td><td rowspan=1 colspan=1>+299</td><td rowspan=1 colspan=1>(4,2)</td><td rowspan=1 colspan=1>.5</td><td rowspan=1 colspan=1>+0</td></tr><tr><td rowspan=1 colspan=1>D2: Double Write</td><td rowspan=1 colspan=1>+11</td><td rowspan=1 colspan=1>+85</td><td rowspan=1 colspan=1>+336</td><td rowspan=1 colspan=1>(5,2)</td><td rowspan=1 colspan=1>1.3</td><td rowspan=1 colspan=1>+0</td></tr><tr><td rowspan=1 colspan=1>E: Simple RIP [25]</td><td rowspan=1 colspan=1>121</td><td rowspan=1 colspan=1>219</td><td rowspan=1 colspan=1>1158</td><td rowspan=1 colspan=1></td><td rowspan=1 colspan=1>1</td><td rowspan=1 colspan=1>8</td></tr><tr><td rowspan=1 colspan=1>E1: DHCP Anomaly [3]</td><td rowspan=1 colspan=1>+24</td><td rowspan=1 colspan=1>+160</td><td rowspan=1 colspan=1>+1184</td><td rowspan=1 colspan=1>(4,3)</td><td rowspan=1 colspan=1>.6</td><td rowspan=1 colspan=1>+0</td></tr><tr><td rowspan=1 colspan=1>E2: Fingerprint [24]</td><td rowspan=1 colspan=1>+41</td><td rowspan=1 colspan=1>+224</td><td rowspan=1 colspan=1>+2264</td><td rowspan=1 colspan=1>(10,8)</td><td rowspan=1 colspan=1>14.2</td><td rowspan=1 colspan=1>+2</td></tr><tr><td rowspan=1 colspan=1>E3: Port Knocking [10]</td><td rowspan=1 colspan=1>+19</td><td rowspan=1 colspan=1>+168</td><td rowspan=1 colspan=1>+1548</td><td rowspan=1 colspan=1>(6,16)</td><td rowspan=1 colspan=1>114.4</td><td rowspan=1 colspan=1>-1</td></tr><tr><td rowspan=1 colspan=1>E4: DNS TTL [21]</td><td rowspan=1 colspan=1>+15</td><td rowspan=1 colspan=1>+118</td><td rowspan=1 colspan=1>+830</td><td rowspan=1 colspan=1>(4,2)</td><td rowspan=1 colspan=1>.4</td><td rowspan=1 colspan=1>+2</td></tr><tr><td rowspan=1 colspan=1>E4: DNS Tunneling [21]</td><td rowspan=1 colspan=1>+18</td><td rowspan=1 colspan=1>+191</td><td rowspan=1 colspan=1>+1382</td><td rowspan=1 colspan=1>(13,5)</td><td rowspan=1 colspan=1>10.7</td><td rowspan=1 colspan=1>+1</td></tr><tr><td rowspan=1 colspan=1>E6: SwiSh Local [32]</td><td rowspan=1 colspan=1>+13</td><td rowspan=1 colspan=1>+147</td><td rowspan=1 colspan=1>+1123</td><td rowspan=1 colspan=1>(7,3)</td><td rowspan=1 colspan=1>1.0</td><td rowspan=1 colspan=1>+0</td></tr><tr><td rowspan=1 colspan=1>E7: NetChain [15]</td><td rowspan=1 colspan=1>+13</td><td rowspan=1 colspan=1>+89</td><td rowspan=1 colspan=1>+521</td><td rowspan=1 colspan=1>(4,2)</td><td rowspan=1 colspan=1>.4</td><td rowspan=1 colspan=1>+0</td></tr><tr><td rowspan=1 colspan=1>E8: Paxos Recovery [28]</td><td rowspan=1 colspan=1>+25</td><td rowspan=1 colspan=1>+279</td><td rowspan=1 colspan=1>+1048</td><td rowspan=1 colspan=1>(5,32)</td><td rowspan=1 colspan=1>15.7</td><td rowspan=1 colspan=1>+0</td></tr><tr><td rowspan=1 colspan=1>E9: ATP Sequence [18]</td><td rowspan=1 colspan=1>+23</td><td rowspan=1 colspan=1>+147</td><td rowspan=1 colspan=1>+668</td><td rowspan=1 colspan=1>(6,8)</td><td rowspan=1 colspan=1>6.0</td><td rowspan=1 colspan=1>+0</td></tr><tr><td rowspan=1 colspan=1>E10: ATP JobID [18]</td><td rowspan=1 colspan=1>+35</td><td rowspan=1 colspan=1>+140</td><td rowspan=1 colspan=1>+662</td><td rowspan=1 colspan=1>(19,3)</td><td rowspan=1 colspan=1>11.4</td><td rowspan=1 colspan=1>+0</td></tr></table>

(a) The results from compilation of our 15 example monitors. The gray rows show the base programs. The following white rows show one or more monitors that we added to the base programs. For the base programs, we show the lines of code of the source program (Lucid), the intermediate representation before compiling to P4 (IR), and the resulting P4 program (P4), as well as the number of stages used. For the monitoring tasks, we show the additional lines of code and stages added by FLM as well as the size of the DFA in terms of states (Q) and the alphabet (Σ) as well as the time required to compile FLM to Lucid.

## 9.3 DFA Synthesis

We measured the size of each DFA in our examples, noted in the "DFA" column of Figure 6a as a pair (|Q|,|Σ|) to show the number of states and the size of the alphabet. These varied from small automata with only a few states and symbols to ones with dozens of states and alphabet characters. The step of synthesizing an implementation, included in the "FLM Time", was relatively quick for all of them. In prior work [6], we further evaluated the difficulty of state machine synthesis.

We found that it was possible to generate implementations for state machines representing simple networking tasks such as tracking a TCP handshake. We also tested combinations of state machines via union (tracking multiple at once) or concatenation (tracking one after another) via video finger printing examples. While union was usually easier than concatenation, there were many examples of the same size DFA (as measured by states and alphabet) where some worked and some did not. There are other qualities of DFA complexity that show up only in some fingerprinting patterns. For example, states with many incoming or outgoing edges place many constraints on the same variables and make a solution more difficult to find.

Finally, we tried five different synthesis templates of varying complexity, ranging from simple assignment to using Tofino-specific tricks such as representing states with two integers in a paired array and updating both simultaneously. We also varied the choices of bitwise operators available in each template. We found that the template shown in Figure 5 was the best balance between expressiveness (ability to represent a wide variety of DFAs) and synthesis time.

![](images/0b3912c6b96c2e4b57f0f8871c31f3163da2fe1e3110663bba3ad04cfa954e1a.jpg)

(b) The compilation time of each example, with the base programs in blue and the monitors in orange.  
![](images/9c1dab61b7bda1d1016e5c7e9d256cddc4ad6aebb6f2fd7bd2c64d707f39364d.jpg)  
(c) The PHV and VLIW utilization of each compiled program, with the base programs in vlue and the monitors in orange.

## 10 Related Work

The syntax for FLM programs is inspired by Aragog [28], a system that focused on recognizing issues in distributed systems by specifying regex-like patterns. The patterns were checked by a global verifier that had specific events forwarded to it by all the systems. Aragog operates entirely in the control plane, whereas our work focuses on recognizing packet sequences appearing on a single data plane switch at line rate.

Many works use data plane switches to recognize regular expressions appearing in packets for the purposes of content inspection. Some early work appeared before P4 was released [20, 22]. More recent work has built on further hardware advances, and includes frameworks specialized for matching strings in a packet [14, 27]. DBVal [17] focuses on verifying the data plane execution of a single packet. DeepMatch [12] focuses on searching for regular expressions within the payload of packets, and developed some techniques to hold state between payloads for a single flow. Our work differs in that it focuses on patterns of sequences of packets, where all the computation happens in a single stage used once per packet, rather than a series of stages that can search for patterns within packet content. We also allow more expressive patterns with the binding of event values and predicates.

Our patterns draw inspiration from previous work on parametric verification [3], as well as studies of various forms of automata for wide-ranging applications. Timed automata [2] can record the timing of events and place time constraints on transitions. Symbolic automata [8, 9] permit a very wide variety of predicates on transitions without memory other than their state, while register automata [16] can record charac ters in registers, and check only equality. Recently, symbolic register automata [7] were proposed, which combines the two.

Our preliminary paper [6] presented an algorithm for synthesizing DFA transitions using SMT solvers. FLM extends that core with a new pattern-based language and compiler that separates bindings and predicates from classical regular expressions which are turned into DFAs.

## 11 Discussion

Limitations. One limitation for recognizing FLM patterns, and the reason for the rewrite rules, is the difficulty of cor rectly updating variables under the constraints on PISA switches. Other hardware or computation models might pro vide an easier path to computing the environment derivative (on a general purpose CPU with unlimited memory, it could just be computed directly), which would increase the number of FLM patterns that are recognizable. Still, we show in our evaluations that the subset of implementable patterns is expressive enough for many applications. An interesting research question for the future is to characterize which FLM patterns can be implemented under which computation models, and how best to do so while minimizing resource use.

Another limitation comes from the amount of computation available in a single stage, which dictates the size of implementable DFAs. Very long or complicated patterns could translate to DFAs that are too large to fit into one read-modifywrite action. For more details, see the paragraph on synthesis hardness above. Our work is only platform-specific in that the template defined in Figure 5 is tailored to compilation on the Intel Tofino. Other hardware that has different computation available in a single stage would likely permit a more or less expressive template. A solution to this that applies for some DFAs is to carefully use more than one stage to implement it. For preliminary details about this approach, see the Appendix. As hardware improves, we hope to see both more computation available within a stage and more stages, alleviating this restriction from two angles.

Scalability and flexibility. In our examples, we used a variety of indexing functions to represent individual state machines, including per-flow, per-port, and per-MAC. However, in some networks, there is not enough memory available on current hardware to store this many values, risking index collisions. Other works [21] have dealt with this problem using complex data structures, sampling, or grouping flows to be considered together. While FLM does not employ any of these by default, it is flexible enough that a programmer could implement any of these techniques to compute an index before applying transitions to the FLM state machine array. Furthermore, if the high-level language is too restricting, a programmer can write code directly in the FLM intermediate representation, allowing them to intersperse arbitrary code for how the index is computed, which event is used to transition the state machine, and where in the control flow to transition.

Monitoring scope. We built our FLM compiler to target the Intel Tofino, but the core ideas are not reliant on any particular piece of hardware. The main requirement for an FLM program is a single pipeline with atomic updates and persistent memory that is updated per-packet. This applies to any switch implementing the PISA architecture.

We did not solve the problem of recognizing patterns in a distributed system of switches, instead focusing on how to properly compile to a single pipeline. A switch with multiple pipelines would implement multiple FLM monitors independently. For most monitoring tasks, properly configuring how ports map to pipelines (essentially slicing the index space across monitors) should preserve the monitor’s reliability by sending packets intended for the same state machine through the same pipeline. We consider distributed monitoring an interesting task for future research.

## 12 Conclusion

We introduce FLM, a programming language that uses new abstractions to recognize and react to user-defined packet and event sequences at a switch. We develop a compilation procedure that transforms FLM programs into a series of match-action tables and register update functions, using a combination of rewrite rules and SMT-based program synthesis. Our evaluation using 15 sequence monitoring finds that FLM is flexible and supports line-rate processing on current networking hardware. This work raises no ethical concerns.

## Acknowledgments

We would like to thank our shepherd, Macro Chiesa, and all of the anonymous reviewers for their insightful comments. This material is based upon work supported by the National Science Foundation Grants CNS-2007073, FMiTF-2219862, and FMiTF-2219863. Any opinions, findings, and conclusions or recommendations expressed in this material are those of the author and do not necessarily reflect the views of the National Science Foundation.

## References

[1] Rajeev Alur, Rastislav Bodik, Garvit Juniwal, Milo M. K. Martin, Mukund Raghothaman, Sanjit A. Seshia, Rishabh Singh, Armando Solar-Lezama, Emina Torlak, and Abhishek Udupa. Syntax-guided synthesis. In 2013 Formal Methods in Computer-Aided Design, pages 1–8, 2013.

[2] Rajeev Alur and David L. Dill. A theory of timed automata. Theoretical Computer Science, 126(2):183–235, 1994.

[3] Étienne André, Michał Knapik, Didier Lime, Wojciech Penczek, and Laure Petrucci. Parametric Verification: An Introduction, pages 64–100. Springer Berlin Heidelberg, Berlin, Heidelberg, 2019.

[4] Pat Bosshart, Dan Daly, Glen Gibb, Martin Izzard, Nick McKeown, Jennifer Rexford, Cole Schlesinger, Dan Talayco, Amin Vahdat, George Varghese, and David Walker. P4: Programming protocol-independent packet processors. SIGCOMM Comput. Commun. Rev., 44(3):87–95, jul 2014.

[5] Pat Bosshart, Glen Gibb, Hun-Seok Kim, George Varghese, Nick McKeown, Martin Izzard, Fernando Mujica, and Mark Horowitz. Forwarding metamorphosis: Fast programmable match-action processing in hardware for SDN. In ACM SIGCOMM 2013, pages 99–110, 2013.

[6] Xiaoqi Chen, Andrew Johnson, Mengying Pan, and David Walker. Synthesizing state machines for data planes. In Proceedings ofthe Symposium on SDN Research, SOSR ’22, page 81–88, New York, NY, USA, 2022. Association for Computing Machinery.

[7] Loris D’Antoni, Tiago Ferreira, Matteo Sammartino, and Alexandra Silva. Symbolic register automata. In Isil Dillig and Serdar Tasiran, editors, Computer Aided Verification, pages 3–21, Cham, 2019. Springer International Publishing.

[8] Loris D’Antoni, Zachary Kincaid, and Fang Wang. A symbolic decision procedure for symbolic alternating finite automata. Electronic Notes in Theoretical Com puter Science, 336, 10 2016.

[9] Loris D’Antoni and Margus Veanes. The power of symbolic automata and transducers. In Rupak Majumdar and Viktor Kuncak, editors,ˇ Computer Aided Verification, pages 47–67, Cham, 2017. Springer International Publishing.

[10] Rennie Degraaf, John Aycock, and Michael Jacobson. Improved port knocking with strong authentication. In 21stAnnual Computer Security Applications Conference (ACSAC’05), pages 10–pp. IEEE, 2005.

[11] Arpit Gupta, Rob Harrison, Marco Canini, Nick Feamster, Jennifer Rexford, and Walter Willinger. Sonata: Query-driven streaming network telemetry. In Proceedings ofthe 2018 Conference ofthe ACM Special Interest Group on Data Communication, SIGCOMM ’18, page 357–371, New York, NY, USA, 2018. Association for Computing Machinery.

[12] Joel Hypolite, John Sonchack, Shlomo Hershkop, Nathan Dautenhahn, André DeHon, and Jonathan M. Smith. Deepmatch: Practical deep packet inspection in the data plane using network processors. In Proceedings ofthe 16th International Conference on Emerging Networking EXperiments and Technologies, CoNEXT ’20, page 336–350, New York, NY, USA, 2020. Association for Computing Machinery.

[13] Intel. Intel tofino series programmable ethernet switch asic. https://www. intel.com/content/www/us/en/products/ network-io/programmable-ethernet-switch/ tofino-series/tofino.html, 2022.

[14] Theo Jepsen, Daniel Alvarez, Nate Foster, Changhoon Kim, Jeongkeun Lee, Masoud Moshref, and Robert Soulé. Fast string searching on PISA. In Proceedings of the 2019 ACM Symposium on SDN Research (SOSR 19), pages 21–28, 2019.

[15] Xin Jin, Xiaozhou Li, Haoyu Zhang, Nate Foster, Jeongkeun Lee, Robert Soulé, Changhoon Kim, and Ion Stoica. Netchain: Scale-free sub-rtt coordination. In 15th USENIX Symposium on Networked Systems Design and Implementation (NSDI 18), pages 35–49, 2018.

[16] Michael Kaminski and Nissim Francez. Finite-memory automata. Theoretical Computer Science, 134(2):329– 363, 1994.

[17] K Shiv Kumar, Ranjitha K, P S Prashanth, Mina Tahmasbi Arashloo, Venkanna U., and Praveen Tammana. Dbval: Validating p4 data plane runtime behavior. In Proceedings of the ACM SIGCOMM Symposium on SDN Research (SOSR), SOSR ’21, page 122–134, New York, NY, USA, 2021. Association for Computing Machinery.

[18] ChonLam Lao, Yanfang Le, Kshiteej Mahajan, Yixi Chen, Wenfei Wu, Aditya Akella, and Michael Swift. Atp: In-network aggregation for multi-tenant learning. In 18th USENIX Symposium on Networked Systems Design and Implementation (NSDI 21), pages 741–761, 2021.

[19] Devon Loehr and David Walker. Safe, modular packet pipeline programming. Proc. ACM Program. Lang., 6(POPL), jan 2022.

[20] Chad R. Meiners, Jignesh Patel, Eric Norige, Eric Torng, and Alex X. Liu. Fast regular expression matching using small tcams for network intrusion detection and prevention systems. In Proceedings ofthe 19th USENIX Conference on Security, USENIX Security’10, page 8, USA, 2010. USENIX Association.

[21] Srinivas Narayana, Anirudh Sivaraman, Vikram Nathan, Prateesh Goyal, Venkat Arun, Mohammad Alizadeh, Vimalkumar Jeyakumar, and Changhoon Kim. Languagedirected hardware design for network performance monitoring. In Proceedings of the Conference of the ACM Special Interest Group on Data Communication, SIG-COMM ’17, page 85–98, New York, NY, USA, 2017. Association for Computing Machinery.

[22] Derek Chi-Wai Pao and Xing Wang. Multi-stride string searching for high-speed content inspection. Comput. J., 55:1216–1231, 2012.

[23] Julien Piet, Dubem Nwoji, and Vern Paxson. Ggfast: Automating generation of flexible network traffic classifiers. In Proceedings of the ACM SIGCOMM 2023 Conference, ACM SIGCOMM ’23, page 850–866, New York, NY, USA, 2023. Association for Computing Machinery.

[24] Roei Schuster, Vitaly Shmatikov, and Eran Tromer. Beauty and the burst: Remote identification of encrypted video streams. In USENIX Security Symposium, pages 1357–1374, 2017.

[25] John Sonchack, Devon Loehr, Jennifer Rexford, and David Walker. Lucid: A language for control in the data plane. In ACM SIGCOMM 2021, pages 731–747, 2021.

[26] The P4 Language Consortium. P4<sub>16</sub> language specification. https://p4.org/p4-spec/docs/P4-16-v1.1. 0-spec.html, November 2018.

[27] Shicheng Wang, Menghao Zhang, Guanyu Li, Chang Liu, Zhiliang Wang, Ying Liu, and Mingwei Xu. Bolt: Scalable and cost-efficient multistring pattern matching with programmable switches. IEEE/ACM Transactions on Networking, pages 1–16, 2022.

[28] Nofel Yaseen, Behnaz Arzani, Ryan Beckett, Selim Ciraci, and Vincent Liu. Aragog: Scalable runtime verification of shardable networked systems. In Operating systems and implementations (OSDI), October 2020.

[29] Sophia Yoo and Xiaoqi Chen. Secure keyed hashing on programmable switches. In Proceedings of the ACM SIGCOMM 2021 Workshop on Secure Programmable network INfrastructure, pages 16–22, 2021.

[30] z3. z3 solver, publisher = GitHub, howpublished = https://github.com/z3prover/z3/, urldate=2022- 06-28, year=2022.

[31] Lior Zeno, Dan R. K. Ports, Jacob Nelson, and Mark Silberstein. Swishmem: Distributed shared state abstractions for programmable switches. In Proceedings of the 19th ACM Workshop on Hot Topics in Networks, HotNets ’20, page 160–167, New York, NY, USA, 2020. Association for Computing Machinery.

[32] Lior Zeno, Dan RK Ports, Jacob Nelson, Daehyeok Kim, Shir Landau-Feibish, Idit Keidar, Arik Rinberg, Alon Rashelbach, Igor De-Paula, and Mark Silberstein. {SwiSh}: Distributed shared state abstractions for programmable switches. In 19th USENIX Symposium on Networked Systems Design and Implementation (NSDI 22), pages 171–191, 2022.

## 13 Appendix

## 13.1 Translating patterns

The full definition of translating patterns uses $B i g O r ,$ which translates an individual event and predicate.

Definition 6. $B i g O r ( b \langle p \rangle , P ) =$

$\mathsf { V } ( \{ b \} \circ \{ b i n ( i ) \mid i < 2 ^ { l e n ( P ) }$ and the bit representing $p i s 1 \}$

$B i g O r ( b \langle p _ { 1 } \rangle , [ p _ { 1 } , p _ { 2 } ] ) = ( b 1 0 + b 1 1 )$ , as above. Similarly, $B i g O r ( b \langle p _ { 2 } \rangle , [ p _ { 1 } , p _ { 2 } ] ) = ( b 0 1 + b 1 1 )$ . The other pattern translations are defined recursively. All of the constructors $( + , \& , \ast , . )$ stay the same, as they have similar semantics for classical regular expressions and patterns, and we translate all of the event patterns with $B i g O r$

Definition 7. The FLM pattern translation $T _ { r e } ( r , P )$

$$
T _ { r e } ( \mathfrak { e } , P ) \ = \ \mathfrak { E }
$$

$$
T _ { r e } ( 0 , P ) = 0
$$

$$
T _ { r e } ( a \langle p _ { i } \rangle , P ) = B i g O r ( a \langle p _ { i } \rangle , P )
$$

$$
\begin{array} { r c l } { T _ { r e } ( s _ { 1 } . s _ { 2 } ) } & { = } & { T _ { r e } ( s _ { 1 } , P ) . T _ { r e } ( s _ { 2 } , P ) } \end{array}
$$

$$
\begin{array} { r c l } { T _ { r e } ( s _ { 1 } + s _ { 2 } ) } & { = } & { T _ { r e } ( s _ { 1 } , P ) + T _ { r e } ( s _ { 2 } , P ) } \end{array}
$$

$$
\begin{array} { r l r } { T _ { r e } ( s _ { 1 } \& s _ { 2 } ) } & { { } = } & { T _ { r e } ( s _ { 1 } , P ) \& T _ { r e } ( s _ { 2 } , P ) } \end{array}
$$

$$
\begin{array} { r c l } { T _ { r e } ( s ^ { * } ) } & { = } & { ( T _ { r e } ( s , P ) ) ^ { * } } \end{array}
$$

## 13.2 Implementability

The following is a list of the rewrite rules we use:

$b \langle \ @ y ; p \rangle . r \overset { r w } { \longrightarrow } b \langle \ @ y \rangle \triangleright b \langle p \rangle . r .$ This rule always applies, and is how we introduce the ▷ operator. It splits a binding into two parts, and removes it from the expression.

$r . ( b \langle \ @ y \rangle \triangleright s ) \stackrel { r w } { \longrightarrow } b \langle \ @ y \rangle \triangleright ( r . s )$ . This rule only applies if b and y do not appear in r. This ensures that no word in r contains an event $^ { b , }$ mirroring the semantics of ▷.

$\left( b \langle @ y _ { 1 } \rangle \subsetneq s _ { 1 } \right) + \left( b \langle @ y _ { 2 } \rangle \subsetneq s _ { 2 } \right) \overset { r w } { \longrightarrow } b \langle @ y _ { 1 } \rangle \subsetneq \left( s _ { 1 } + [ y _ { 1 } / y _ { 2 } ] s _ { 2 } \right)$ . Here $[ y _ { 1 } / y _ { 2 } ] s _ { 2 }$ denotes the capture-avoiding substitution of y for y<sub>2</sub> in s<sub>2</sub>. This rule only applies when s<sub>2</sub> contains no references to y<sub>1</sub>. An equivalent rule applies for &.

$\left( a \big \langle @ y _ { 1 } \big \rangle \vartriangleright s _ { 1 } \right) + \left( b \big \langle @ y _ { 2 } \big \rangle \vartriangleright s _ { 2 } \right) \xrightarrow { r w } a \big \langle @ y _ { 1 } \big \rangle \vartriangleright b \big \langle @ y _ { 2 } \big \rangle \vartriangleright ( s _ { 1 } + s _ { 2 } )$ . This rule applies if s contains no occurrences of y , s contains no occurrences of $y _ { 1 } .$ , and $a \neq b .$ An equivalent rule applies for &.

$\left( b \langle \ @ y \rangle \triangleright s _ { 1 } \right) + s _ { 2 } \overset { r w } { \longrightarrow } b \langle \ @ y \rangle \triangleright \left( s _ { 1 } + s _ { 2 } \right)$ . This rule applies if $s _ { 2 }$ contains no occurrences of y. An equivalent rule applies for &.

These contain side conditions that ensure rewritten expressions have the same semantics after rewriting. For example, we check that variables are not contained in out-of-scope expressions before hoisting bindings to an outer scope. However, they also preserve a key property of FLM patterns that can be written without the new binding form that uses ▷. We call this property implementability. First, we define a shorthand for an environment defined over the variables in a list of bindings.

Definition 8. An environment G is compatible with a binding list B $i f D o m ( G ) = R a n g e ( B )$ . That is, G contains one assignment for each variable in B. We will use the metavariable G for compatible environments to differentiate from general environments denoted by E.

For example, the environment $( y _ { 1 } \gets 1 , y _ { 2 } \gets 1 5 )$ is compatible with $b _ { 1 } \langle \textcircled { a } y _ { 1 } \rangle \triangleright b _ { 2 } \langle \textcircled { a } y _ { 2 } \rangle$ . We will write $A s g n 0 ( B )$ to mean the environment that assigns every variable in B to 0. Next, we define implementability, which intuitively means that the pattern derivatives are not affected by assignments to variables in a binding list for event types that do not appear in the bindings.

Definition 9. An FLM pattern in prefix form B ▷ s is implementable if and only if for any event type $a \notin B ,$ any integer z, any environment E where $B \triangleright s$ is closed under E, and any two environments $G _ { 1 }$ and $G _ { 2 }$ which are compatible with B:

$$
\begin{array} { r } { \mathbb { [ } D _ { r e } ( a \langle z \rangle ; s ; E , G _ { 1 } ) ] _ { E , G _ { 2 } } = \mathbb { [ } D _ { r e } ( a \langle z \rangle ; s ; E , G _ { 2 } ) ] _ { E , G _ { 2 } } } \end{array}
$$

All of the patterns we introduce in the main paper are implementable. An example pattern which does not have this property is:

$$
b \langle @ y \rangle \triangleright a \langle \lambda x . ( x = = y ) \rangle . b \langle \lambda x . t r u e \rangle
$$

This pattern is semantically well-defined: it is the set of events of type a followed by b with equal parameters. However, the value of y is not known when the event a appears, and so it cannot be implemented at line-rate (in general, this type of pattern would require some look-back capability). This fails the implementability property because the assignment to y will change the result of $D _ { r e }$ for events of type a. We show that our rewrite rules preserve this property: $\operatorname { i f } r { \xrightarrow { r w } } r ^ { \prime }$ and r is implementable, then so is $r ^ { \prime } .$ Now, we define a theorem that captures the semantic meaning of both the binding and pattern derivatives. Intuitively, it is similar to theorem 1, but uses an environment produced by $D _ { b i n d }$ instead of a constant one.

Theorem 3. $\forall B , s , a , z , E : i f B$ ▷ s is in prefix form, closed under E, and implementable, then:

$$
\begin{array} { r } { \mathbb { [ } D _ { r e } ( a \langle z \rangle ; s ; E ^ { \prime } , A s g n 0 ( B ^ { \prime } ) ) \mathbb { I } _ { E ^ { \prime } , A s g n 0 ( B ^ { \prime } ) } = \{ w | a \langle z \rangle . w \in \mathbb { [ } B \triangleright s \mathbb { J } _ { E } \} } \end{array}
$$

Where B<sup>′</sup>, $E ^ { \prime } = D _ { b i n d } ( a \langle \boldsymbol { z } \rangle ; B ; E )$

As an example, consider the one from section 5, where $p _ { 1 } = \lambda x . x \ge 1 0$ and $p _ { 2 } = \lambda x . x = = y ;$

$$
b \langle @ y \rangle \triangleright \left( b \langle p _ { 1 } \rangle . b \langle p _ { 2 } \rangle \right)
$$

Starting with an empty environment and an event b⟨12⟩, $D _ { b i n d } ( b \langle 1 2 \rangle ; b \langle \ @ y \rangle ; . ) = ( . ; ( y  1 2 ) )$ . Taking the pattern derivative using the new environment:

$$
D _ { r e } ( b \langle 1 2 \rangle ; b \langle \lambda x . x \geq 1 0 \rangle . b \langle p _ { 1 } \rangle ; y \gets 1 2 ) = b \langle p _ { 2 } \rangle
$$

The semantics of this remaining pattern when $y  1 2$ contains just $b \langle 1 2 \rangle$ , which is correct according to the theorem: the only string starting with $b \langle 1 2 \rangle$ in $[ [ b \langle { p } _ { 1 } \rangle . b \langle { p } _ { 2 } \rangle ] ] _ { y  1 2 } \mathrm { i s } b \langle 1 2 \rangle b \langle 1 2 \rangle$

## 13.3 Example patterns

Below is a full list of the example patterns that were used for evaluation. They range from simple checks to more complicated patterns about high-level protocols.

A1 Cuckoo Firewall [25]

```lisp
(ip_pkt(@int saved_src=src, @int saved_dst=dst)
.(((cuckoo_insert(fst_src==saved_src) && cuckoo_insert(fst_dst==saved_dst))∗
.(cuckoo_insert(!(fst_src==saved_src)) || cuckoo_insert(!(fst_dst==saved_dst)))
)||((cuckoo_insert(fst_src==saved_src) && cuckoo_insert(fst_dst==saved_dst))
.(cuckoo_insert(fst_src==saved_src) && cuckoo_insert(fst_dst==saved_dst))
.(cuckoo_insert(fst_src==saved_src) && cuckoo_insert(fst_dst==saved_dst))
.(cuckoo_insert(fst_src==saved_src) && cuckoo_insert(fst_dst==saved_dst)))))
```

This checks whether the cuckoo firewall insertion algorithm is working properly.

## B1 Stateful FW Timeout [25]

ip\_pkt (@int start\_time = Sys.time(); ip#tos == TOS\_TRUSTED)   
.(ip\_pkt(ip#tos == TOS\_TRUSTED)   
|| ((ip\_pkt(!(ip#tos == TOS\_TRUSTED))   
&& ip\_pkt(Sys.time() − start\_time < 10000))))∗   
.((ip\_pkt(!(ip#tos == TOS\_TRUSTED))   
&& ip\_pkt(!(Sys.time() − start\_time < 10000))))

This is a general specification of firewall correctness. It checks that packets from inside (TOS\_TRUSTED) are allowed out, and that return packets are not allowed back in past the timeout threshold.

## C1 SipHash [29]

```ignorefile
iptcp_to_server_syn
.siphash_intermediate
.siphash_intermediate
.siphash_intermediate
.siphash_intermediate
```

```ignorefile
.siphash_intermediate
.siphash_intermediate
.siphash_intermediate
.siphash_intermediate
.siphash_intermediate
.siphash_intermediate
.siphash_intermediate
.siphash_intermediate
.siphash_intermediate
.iptcp_craft_out_dummy
```

This checks whether or not the siphash implementation is completing the proper number of hashing rounds.

D1 Chain replication 1 [31]   
write(@int saved\_seq=seq)   
.write(seq<saved\_seq)

This checks whether there are write events with sequence numbers out of order.

D2 Chain replication 2 [31]   
write()   
.write()   
.ack()

This checks whether there are two write events to the same index before the first one is ACKed.

## E1 DHCP Anomaly (section 3)

IP\_Pkt<sup>∗</sup>   
.DHCP\_Ack(@int assigned = cip)   
.(IP\_Pkt(sip == assigned))   
.IP\_Pkt(sip != assigned)

This is the example from the paper.

E2 Fingerprint ( [24])   
S1.S5.S1.S4.S7.S8.S1.S2

This represents one example video fingerprint. S1 - S8 denote different packet sizes. The fingerprint is 8 packets in sequence, with the denoted sizes.

## E3 Port Knocking (len=4) [10]

```python
ip_in(dport==1234)
.ip_in(dport==5678)
.ip_in(dport==9012)
.ip_in(dport==3456)
```

This pattern represents an example port knocking sequence. dport is the destination port of a packet.

## E4 DNS TTL Change Count [21]

DNS\_packet\_fwd(@int<<32>> fst\_ttl = ttl)   
.(DNS\_packet\_fwd(fst\_ttl != ttl))

This checks whether the ttl of packets changes when using DNS by recording the first in a flow and checking the second.   
The intent is to count the number of TTL changes.

E5 DNS Tunneling [21]

```lisp
DNS_resp(@int d1=dip, @int d2=dip2)
.( (ip_packet(dip!=d1) && ip_packet(dip!=d2))
.(ip_packet(dip!=d1) && ip_packet(dip!=d2))
.(ip_packet(dip!=d1) && ip_packet(dip!=d2))
.(ip_packet(dip!=d1) && ip_packet(dip!=d2))
.(ip_packet(dip!=d1) && ip_packet(dip!=d2))
.(ip_packet(dip!=d1) && ip_packet(dip!=d2))
.(ip_packet(dip!=d1) && ip_packet(dip!=d2))
.(ip_packet(dip!=d1) && ip_packet(dip!=d2))
.(ip_packet(dip!=d1) && ip_packet(dip!=d2))
.(ip_packet(dip!=d1) && ip_packet(dip!=d2))
```

This checks that, upon receiving a DNS response, the receiver goes on to contact the requested IP. Tunneling is suspected if the receiver of a DNS response never uses the information.

E6 SwiSh Local View [32]   
(S1||S2||S3)∗   
.( (S2.S1)||   
(S3.S2)||   
(S1.S3))

This denotes any of the switches in a chain of 3 SwiShMem switches forwarding an update to the wrong neighbor.

## E7 NetChain [15]

NetChainUpdate(@int v=version)  
.NetChainUpdate(version < v)

This shows an algorithm running improperly, as detected by having an earlier version after a newer one.

## E8 Paxos Recovery [28]

```lisp
Paxos(@int a=l1,@int c=l2,@int e=l3; ty==RECOVER).
(
(Paxos(l1<a) && Paxos(ty==RECOVER)) ||
(Paxos(l2<c) && Paxos(ty==RECOVER)) ||
(Paxos(l3<e) && Paxos(ty==RECOVER))
).
Paxos(ty==RECOVERED)
```

This shows the sequence of exchanges of a Paxos recovery.

## E9 ATP sequence [18]

ATP\_add(@int x = cnt)   
.ATP\_add(cnt==x+1)   
.ATP\_add(cnt==x+2)   
.ATP\_add(cnt==x+3)

This shows a sequence of 4 consecutive add events with an increasing count variable.

## E10 ATP JobID [18]

ATP\_add(@int saved\_jobid=jobid)   
.(ATP\_add(jobid==saved\_jobid)   
.ATP\_add(jobid==saved\_jobid)   
.ATP\_add(jobid==saved\_jobid)   
.ATP\_add(jobid==saved\_jobid)   
.ATP\_add(jobid==saved\_jobid)   
.ATP\_add(jobid==saved\_jobid)   
.ATP\_add(jobid==saved\_jobid)   
.ATP\_add(jobid==saved\_jobid)   
.ATP\_add(jobid==saved\_jobid)   
.ATP\_add(jobid==saved\_jobid)

```lisp
.ATP_add(jobid==saved_jobid)
.ATP_add(jobid==saved_jobid)
.ATP_add(jobid==saved_jobid)
.ATP_add(jobid==saved_jobid)
.ATP_add(jobid==saved_jobid)
.ATP_release(jobid==saved_jobid))
```

This shows a sequence of 16 consecutive add events with the same job ID.

Unimplementable patterns Below are a few patterns that are rejected:

## R1 DHCP Example Reject

IP\_Pkt<sup>∗</sup>   
.DHCP\_Ack(@int assigned = cip)   
.(IP\_Pkt(sip == assigned))<sup>∗</sup>   
.IP\_Pkt(@int unassigned = sip; sip != assigned)   
.IP\_Pkt(sip == unassigned)   
.IP\_Pkt(sip == unassigned)

This pattern is rejected because the binding of the variable unassigned will not be on the first occurrence of the event IP\_Pkt. A similar limitation applies to any compound, related patterns. It is meant to represent a device that uses the same wrong IP three times.

## R2 ATP Sequence Version 2

(ATP\_add(@int x = cnt; cnt == x+1))∗

This pattern has two problems. First, the variable x is used before it is defined (the predicate cnt == x+1 does not have the variable x in scope). Second, bindings can never occur under a closure. It is meant to loosely specify a similar pattern to E9, but of any length.

## R3 Chain Replication Reject

write(@int saved\_seq=seq)   
write(@int saved\_seq2=seq; seq > saved\_seq)   
.write(seq<saved\_seq2)

This pattern is rejected for a reason similar to R1: the binding of variable saved\_seq2 will not occur on the first write event (even though the first write event does bind a variable). This does not apply when binding two variables with the same event (see E5).

## 13.4 Extensions

In this section, we go over various extensions to FLM to improve its expressiveness and usability.

## 13.4.1 Maintenance events

Some patterns, such as those that wait for a timeout, can be difficult to express as a sequence. Consider a sequence to check tha received requests are replied to with decisions in a timely manner:

request(@t1 = Sys.time())   
.request<sup>∗</sup>   
.decision(Sys.time() − t1 > Threshold)

Here, we are ignoring the indexing and response code to focus on the pattern. This pattern seems reasonable to detect late decisions, but what if a decision never comes? Intuitively, that should be a violation as well, but if there is never another packet for this flow, one will never be reported. The problem is that examples such as timeouts are examining a liveness property. Our solution to this is to add maintenance events, which do not represent incoming network events. Instead, they are guaranteed to visit every index of an array of FLM patterns eventually. To fix the above example, we can write the following, using maintenance for the new events.

maintenance<sup>∗</sup>   
.request(@t1 = Sys.time())   
.(maintenance(Sys.time() − t1 <= Threshold) + request)<sup>∗</sup>   
.(decision(Sys.time() − t1 > Threshold) +   
(maintenance(Sys.time() − t1 > Threshold)))

The placement of maintenance events will not interfere with detecting late decisions, but it will now also detect decisions that never arrive because the maintenance event will eventually come along and match the last disjunction. These can be implemented easily with a packet that repeatedly circulates through the array one index at a time, perhaps with a delay to reduce overhead.

## 13.4.2 Longer patterns

Some sequence monitors are too complicated to be expressed using the original syntax, causing the compiler to reject them. This could be for one of two reasons:

1. The pattern is unable to be rewritten into prefix form, usually because the programmer desires to bind variables using the same event type in two places. This would violate the rewrite rule for concatenation.

2. The pattern is able to be rewritten successfully, but an implementation of the transition function for the translated DFA cannot be found. The synthesis algorithm might either time out, or return "unsat."

The solution to both of these is to pay more stages for the ability to implement a pattern. To do so, we introduce unambiguous concatenation, which allows a pattern to be split into two parts that can be implemented sequentially.

Unambiguous concatenation We say that two FLM patterns in prefix form are unambiguously concatenated with a semantic condition that allows us to split it across stages. First, we define the prefixes of a pattern, which are all the prefixes of any accepted word:

Definition 10. The prefixes of an FLM pattern r, denoted prefix(r), is the set:

$$
\{ u | \exists E , \nu s u c h t h a t u . \nu \in \ [ r ] _ { E } \}
$$

Next, we define the continuations of a pattern, which are all the words which can be appended to an accepted word to get another accepted word:

Definition 11. The Continuations of an FLM pattern r, denoted continuation(r) is the set:

$$
\{ \nu | \exists E , u , w s u c h t h a t u \in [ [ r ] ] _ { E } a n d u . \nu . w \in [ [ r ] ] _ { E } \}
$$

As a simple example with the pattern a.b , the prefixes and continutations can be defined with the languages of the following patterns:

$$
\begin{array} { l } { { p r e f i x ( a . b ^ { * } ) = \varepsilon + a . b ^ { * } } } \\ { { \nonumber } } \\ { { c o n t i n u a t i o n ( a . b ^ { * } ) = b ^ { * } } } \end{array}
$$

Finally, we say that two patterns $r _ { 1 }$ and $r _ { 2 }$ are unambiguously concatenated, denoted $r _ { 1 } ! ! r _ { 2 }$ , if the prefixes of $r _ { 1 }$ and the continuations of $r _ { 2 }$ only intresect with ε, or more formally:

$$
r _ { 1 } ! ! r _ { 2 } \iff ( p r e f i x ( r _ { 1 } ) \cap c o n t i n u a t i o n ( r _ { 2 } ) ) \setminus \{ \mathbf { \{ \varepsilon \} } = 0
$$

Using the above example, $a . b ^ { * } ! ! a . b ^ { * }$ is a valid unambiguous concatenation. ε is excluded because it is always both a prefix and continuation of any non-empty language.

Implementation The unambiguous concatenation condition lets us compile a single pattern into multiple stages, which will either allow a programmer to reuse events for variable bindings or compile a larger pattern to switch actions. In principle, there could be many patterns connected with !!. We assume that this is at the top level, and call each concatenated pattern a section. We compile a series of sections in three steps, after compiling each section individually:

1. For each DFA except the last section, add one new state, called "done." Add a self-loop for every character to "done." For each transition from any accepting state to the rejecting state, replace it with a transition to "done."

2. For each section’s code except the first, add a clause to only run it if the previous section’s state was "done."

3. In each section’s DFA, if any later sections are not nullable, change all of its accepting states to non-accepting ones. The transition statement returns whether or not the last section run ended in an accepting state.

Step one allows us to track when each section has finished matching characters. This is the step where the unambiguous concatenation condition is important. The transitions from accepting states to non-reject states correspond to the continuations of a section, while the transitions from the initial state correspond to its $p r e f i x e s$ . The condition guarantees that the prefixes of a later section do not coincide with the continuations of an earlier one, so we never miss a transition.

Step two ensures that we are running the patterns in sequence, not in parallel. Note that if there are new variables to be bound, they are only bound after previous sections are "done."

Step three ensures that the series of sections only accepts when the current string matches the unambiguously concatenated pattern. We leave accepting states if all later states are nullable because otherwise, we would miss some strings that only match the earlier sections.

## 13.5 Proofs of Theorems

Theorem 4. "Derivatives commute":

$\forall a , z , s , E , P$ where s is bindingfree, both s and each predicate in P is closed under E, and $p r e d s ( s ) \subseteq P .$

$$
D _ { c l a s } ( T _ { l } ( a \langle z \rangle , E , P ) ; T _ { r e } ( s , P ) ) = T _ { r e } ( D _ { r e } ( a \langle z \rangle ; s ; E ) , P )
$$

Proof. By induction on the structure of s

□

Theorem 5. For all $a , z , s , E$ where s is binding-free and s is closed under E:

$$
\begin{array} { r } { \mathbb { [ } D _ { r e } ( a \langle z \rangle ; s ; E ) \mathbb { I } _ { E } = \{ w ^ { \prime } | a \langle z \rangle . w ^ { \prime } \in \mathbb { [ } s \mathbb { I } _ { E } \} } \end{array}
$$

Proof. Proof by induction on the structure of s. Base cases:

1. 0/ :

$$
\begin{array} { c } { \mathbb { [ } D _ { r e } ( a \langle z \rangle ; \emptyset ; E ) \mathbb { E } } \\ { = \mathbb { [ } \emptyset \mathbb { I } _ { E } = \emptyset = \{ w | a \langle z \rangle . w \in \emptyset \} } \end{array}
$$

2. ε:

$$
\begin{array} { c } { \displaystyle \big [ \big . D _ { r e } ( a \langle z \rangle ; \pm , E ) \big ] \big | _ { E } } \\ { = \big [ \pmb { 0 } \big ] | _ { E } = \pmb { 0 } = \big \{ w | a \langle z \rangle . w \in \{ \pmb { \varepsilon } \} \big \} } \end{array}
$$

3. $a \langle p \rangle : a \langle z \rangle \in [ [ a \langle p \rangle ] _ { E } { \mathrm { ~ i f f ~ } } [ p ( z ) ] _ { E } . { \mathrm { ~ S o , ~ } } \{ w | a \langle z \rangle . w \in [ a \langle z \rangle ] _ { E } \} = \{ \mathfrak { E } \} { \mathrm { ~ i f ~ } } [ [ p ( z ) ] ] _ { E }$ and 0/ else, which is the derivative.

Induction cases:

1. r + s:

$$
\begin{array} { c } { \mathbb { [ } D _ { r e } ( a \langle z \rangle ; r + s ; E ) \mathbb { I } _ { E } } \\ { = \mathbb { [ } D _ { r e } ( a \langle z \rangle ; r ; E ) \mathbb { I } _ { E } \cup \mathbb { [ } D _ { r e } ( a \langle z \rangle ; s ; E ) \mathbb { I } _ { E } } \end{array}
$$

By induction:

$$
\begin{array} { r l } { \quad } & { = \left\{ w | a \langle z \rangle . w \in \mathbb { [ } r \mathbb { I } _ { E } \right\} \cup \left\{ w | a \langle z \rangle . w \in \mathbb { [ } s \mathbb { I } _ { E } \right\} } \\ { \quad } & { = \left\{ w | a \langle z \rangle . w \in \mathbb { [ } r \mathbb { I } _ { E } \cup \mathbb { [ } s \mathbb { I } _ { E } \right\} } \\ { \quad } & { = \left\{ w | a \langle z \rangle . w \in \mathbb { [ } r + s \mathbb { I } _ { E } \right\} } \end{array}
$$

2. r & s: Very similar to above, substituting & and ∩ for + and ∪.

3. s<sup>∗</sup>:

The following together show that $\begin{array} { r } { \mathbb { [ } D _ { r e } ( a \langle z \rangle ; s ^ { * } ; E ) \mathbb { I } _ { E } = \{ w | a \langle z \rangle . w \in \mathbb { [ } s ^ { * } \mathbb { I } _ { E } \} } \end{array}$

(a) $\{ w | a \langle z \rangle . w \in \ [ s ^ { * } ] _ { E } \} \subseteq \mathbb { [ } D _ { r e } ( a \langle z \rangle ; s ^ { * } ; E ) \mathbb { ] } _ { E } \mathrm { . }$

If $a \langle z \rangle . w \in [ [ s ^ { * } ] ] _ { E } .$ , then $a \langle z \rangle . w \in [ [ s ^ { i } ] ] _ { E }$ for some smallest natural i. i cannot be 0. Since $a \langle z \rangle . w \in [ [ s ^ { i } ] ] _ { E } = [ [ s . s ^ { i - 1 } ] ] _ { E }$ $a \langle z \rangle . w = w _ { 1 } . w _ { 2 }$ s.t. $w _ { 1 } \in \mathbb { \mathbb { \mathbb { \left[ | s \right] } } } _ { E } \wedge w _ { 2 } \in \mathbb { \mathbb { \left[ | s ^ { i - 1 } \right] } } _ { E } . \ s _ { 1 }$ cannot be ε, otherwise i could be smaller. So, $w _ { 1 } = a \langle z \rangle . w _ { 1 } ^ { \prime }$ and $w = w _ { 1 } ^ { \prime } . w _ { 2 }$

By induction,

$$
\begin{array} { r } { \mathbb { [ } D _ { r e } ( a \langle z \rangle ; s ; E ) \mathbb { I } _ { E } = \{ w | a \langle z \rangle . w \in \mathbb { I } \mathbb { s } \mathbb { I } _ { E } \} } \end{array}
$$

$$
\begin{array} { r } { \mathrm { S o } , w _ { 1 } ^ { \prime } \in \mathbb { [ } D _ { r e } ( a \langle z \rangle ; s ; E ) \mathbb { ] } _ { E } . w _ { 2 } \in \mathbb { [ } s ^ { * } \mathbb { ] } _ { E } , \mathrm { s o } w \in \mathbb { [ } D _ { r e } ( a \langle z \rangle ; s ; E ) . s ^ { * } \mathbb { ] } _ { E } = \mathbb { [ } D _ { r e } ( a \langle z \rangle ; s ^ { * } ; E ) \mathbb { ] } _ { E } } \end{array}
$$

(b) $\begin{array} { r } { \mathbb { [ } D _ { r e } ( a \langle z \rangle ; s ^ { * } ; E ) \mathbb { I } _ { E } \subseteq \{ w | a \langle z \rangle . w \in \mathbb { [ } s ^ { * } \mathbb { J } _ { E } \} ; } \end{array}$

If $w \in \mathbb { } [ D _ { r e } ( a \langle z \rangle ; s ^ { * } ; E ) ] \mathbb { } _ { E }$ , then: $w = s _ { 1 } . s _ { 2 }$ , where:

$$
s _ { 1 } \in [ [ D _ { r e } ( a \langle z \rangle ; s ; E ) ] _ { E } \ \mathrm { a n d } \ s _ { 2 } \in [ [ s ^ { * } ] ] _ { E }
$$

By induction, $a \langle z \rangle . s _ { 1 } \in [ [ s ] ] _ { E } . \mathrm { S o } , s _ { 1 } . s _ { 2 } \in [ [ s ^ { * } ] ] _ { E }$

4. r.s:

The following together show that $\mathbb { [ } D _ { r e } ( a \langle z \rangle ; r . s ; E ) \mathbb { ] } _ { E } = \{ w | a \langle z \rangle . w \in \mathbb { [ } r . s \mathbb { ] } _ { E } \}$

$$
\{ w | a \langle z \rangle . w \in \ [ r . s ] _ { E } \} \subseteq \mathbb { [ } D _ { r e } ( a \langle z \rangle ; r . s ; E ) \mathbb { ] } _ { E } \mathrm { . }
$$

If a word $a \langle z \rangle . w \in [ [ r . s ] ] _ { E }$ , then by definition $a \langle z \rangle . w = w _ { 1 } . w _ { 2 } \mathrm { s . t }$ $w _ { 1 } \in [ [ r ] ] _ { E } \land w _ { 2 } \in [ [ s ] ] _ { E }$ . By definition, $\begin{array} { r } { \mathbb { [ } D _ { r e } ( a \langle z \rangle ; r . s ; E ) \mathbb { I } _ { E } = \mathbb { [ } D _ { r e } ( a \langle z \rangle ; r ; E ) . s \mathbb { I } _ { E } \cup \mathbb { I } \nu ( r ) . D _ { r e } ( a \langle z \rangle ; s ; E ) \mathbb { I } _ { E } } \end{array}$ . There are two cases

i. $w _ { 1 } = a \langle z \rangle . w _ { 1 } ^ { \prime }$ . Then by induction, $w _ { 1 } ^ { \prime } \in \mathbb { [ } D _ { r e } ( a \langle z \rangle ; r ; E ) ] _ { E } , \mathrm { s o } w _ { 1 } ^ { \prime } . w _ { 2 } \in \mathbb { [ } D _ { r e } ( a \langle z \rangle ; r ; E ) . s ] _ { E }$

ii. $w _ { 1 } = \varepsilon ,$ , and $w _ { 2 } = a \langle z \rangle . w _ { 2 } ^ { \prime }$ . Since $w _ { 1 } = \mathfrak { E } \in \mathbb { [ } r ] _ { E } , \nu ( r ) = \mathfrak { E }$ . By induction, $w _ { 2 } ^ { \prime } \in \mathbb { [ } D _ { r e } ( a \langle z \rangle ; s ; E ) \mathbb { ] } _ { E }$ , so $w \in$ $[ [ \nu ( r ) . D _ { r e } ( a \langle z ) ; s ; E ) ] ] _ { E }$

This includes all possibilities for any word in $\{ w | a \langle z \rangle . w \in [ [ r . s ] ] _ { E } \}$

(b) $\begin{array} { r } { \mathbb { \mathbb { D } } _ { r e } ( a \langle z \rangle ; r . s ; E ) \mathbb { \mathbb { E } } \subseteq \{ w | a \langle z \rangle . w \in \mathbb { \mathbb { [ } } r . s \mathbb { ] } _ { E } \} \mathrm { . ~ } } \end{array}$

If $\prime \in \left[ \mathbb { D } _ { r e } ( a \langle z \rangle ; r . s ; E ) \right] \rvert _ { D _ { b i n d } ( a \langle z \rangle ; r . s ; E ) }$ , then either:

i. $w \in \mathbb { } [ D _ { r e } ( a \langle z \rangle ; r ; E ) . s ] _ { E }$ . By induction, $w = w _ { 1 } ^ { \prime } . w _ { 2 }$ such that $a \langle z \rangle . w _ { 1 } ^ { \prime } \in [ [ r ] ] _ { E }$ and $w _ { 2 } \in [ [ s ] ] _ { E } . \mathrm { S o } , a \langle z \rangle . w \in [ [ r . s ] ] _ { E }$ ii. $w \in \mathbb { [ } \nu ( r ) . D _ { r e } ( a \langle z \rangle ; s ; E ) \mathbb { ] } _ { E }$ .Then either $\nu ( r ) = 0$ and there are no such w, or $\nu ( r ) = \mathfrak { E }$ and by induction, $a \langle z \rangle . w \in$ s <sub>E</sub>. Since r is nullable, $[ [ s ] ] _ { E } \subseteq [ [ r . s ] ] _ { E }$

This includes all possibilities for any word in $[ [ D _ { r e } ( a \langle z \rangle ; r . s ; E ) ] ] _ { E }$

Lemma 1. For any $B \triangleright b _ { 1 } \langle \ @ y _ { 1 } \rangle \triangleright b _ { 2 } \langle \ @ y _ { 2 } \rangle \triangleright B ^ { \prime } \triangleright s$ in prefix form and any E it is closed under:

$$
\begin{array} { r } { \big [ \underline { { B } } \triangleright b _ { 1 } \big \langle \ @ y _ { 1 } \big \rangle \triangleright b _ { 2 } \big \langle \ @ y _ { 2 } \big \rangle \triangleright B ^ { \prime } \triangleright s \big \| _ { E } = \big [ \underline { { B } } \triangleright b _ { 2 } \big \langle \ @ y _ { 2 } \big \rangle \triangleright b _ { 1 } \big \langle \ @ y _ { 1 } \big \rangle \triangleright B ^ { \prime } \triangleright s \big \| _ { E } } \end{array}
$$

Proof. By induction on the length of B preceding the two to be exchanged. In the base case, expand the definitions twice. In the induction case, just exchange the smaller list. □

Lemma 2. $\mathit { I f b } \langle @ y \rangle \triangleright B \triangleright s$ is implementable, then so is $B \triangleright s .$

Proof. By expanding the semantics to get some value for y, and then using impl property on the compatible environments with B. □

Lemma 3. If $B \triangleright s$ is implementable, then for any a $\notin B , z , ~ E$ where $B \triangleright s$ is closed, and compatible environment G, ${ B } \triangleright { D } _ { r e } ( a \langle z \rangle ; s ; ( E , G ) )$ is implementable as well.

Proof. By induction on the structure of s.

Theorem 6. Restatement ofTheorem 3: For all $a , z , B , s , E$ where B ▷ s is in prefix form (B is a non-redundant list of bindings and s is binding-free) and implementable:

$$
\begin{array} { r } {  { [ { B ^ { \prime } } \circ D _ { r e } ( a \langle z \rangle ; s ; E ^ { \prime } , A s g n 0 ( B ^ { \prime } ) ) ] } _ { E ^ { \prime } , A s g n 0 ( B ^ { \prime } ) } = \{ w ^ { \prime } | a \langle z \rangle . w ^ { \prime } \in [ [ B \triangleright s ] _ { E } \} } \end{array}
$$

where $B ^ { \prime } , E ^ { \prime } = D _ { b i n d } ( a \langle \boldsymbol { z } \rangle , B , E )$

Proof. By induction on the number of bindings in B. When B has no bindings, just use 1. When B has a binding with event b, proceed by cases on whether $a \in B$

1. If $a \in B ,$ then by 1, we can assume without loss of generality that it is the first binding in $B ( \mathrm { i . e . } B = a \langle \ @ y \rangle \triangleright B ^ { \prime } \triangleright s .$ Also, since B is not redundant, $D _ { b i n d } ( a \langle z \rangle ; B ^ { \prime } ; E , y \gets z ) = ( B ^ { \prime } , E , y \gets z )$ . Then $D _ { b i n d } ( a \langle z \rangle ; B ; E ) = ( B ^ { \prime } , ( E , y \gets z ) )$ . Next, we can expand the definition of $[ [ B \triangleright s ] ] _ { E } ;$

$$
[ a \langle \langle \emptyset  y \rangle \rangle \triangleright B ^ { \prime } \triangleright s ] ] _ { E } = \underbrace { \{ w _ { 1 } . a \langle z ^ { \prime } \rangle . w _ { 2 } \in [ [ B ^ { \prime } \triangleright s ] ] _ { E , y \ast z ^ { \prime } } \mathrm { ~ a n d ~ } a \notin w _ { 1 } \} } _ { \le 1 } \cup \underbrace { \{ w | \forall z ^ { \prime } . w \in [ [ B ^ { \prime } \triangleright s ] ] _ { E , y \ast - z ^ { \prime } } \mathrm { ~ a n d ~ } a \notin w \} } _ { \le 2 }
$$

There are clearly no $a \langle z \rangle . w \in \mathbf { S } 2$ , since they cannot contain the event a. Furthermore, if any word $a \langle z \rangle . w = w _ { 1 } . a \langle z \rangle . w _ { 2 } \in { \bf S 1 }$ w must be ε. So:

$$
\begin{array} { r l } & { \{ w ^ { \prime } | { a } \langle { z } \rangle . w ^ { \prime } \in \mathbb { I } { a } \langle { @ y } \rangle  B ^ { \prime }  s \mathbb { I } _ { E } \} } \\ & { \quad \quad = \{ w ^ { \prime } | { a } \langle { z } \rangle . w ^ { \prime } \in \mathbf { S } \mathbf { 1 } \} } \\ & { \quad = \{ w ^ { \prime } | { a } \langle { z } \rangle . w ^ { \prime } \in \mathbb { I } B ^ { \prime } \triangleright s \mathbb { I } _ { E , y  z } \} } \end{array}
$$

We now want to show that this set is equal to $\begin{array} { r l } & { \ [ B ^ { \prime } \triangleright D _ { r e } ( a \langle z \rangle ; s ; E , y  z , A s g n 0 ( B ^ { \prime } ) ) ] _ { E , y  z , A s g n 0 ( B ^ { \prime } ) } . } \end{array}$ , which is true directly by the induction hypothesis. :

$$
\begin{array} { r l } { \mathbb { [ } B ^ { \prime } \triangleright D _ { r e } ( a \langle z \rangle ; s ; E , y  z , A s g n 0 ( B ^ { \prime } ) ) \mathbb { ] } _ { E , y  z , A s g n 0 ( B ^ { \prime } ) } } & { } \\ { = \{ w ^ { \prime } | a \langle z \rangle . w ^ { \prime } \in \mathbb { [ } B ^ { \prime } \triangleright s \mathbb { ] } _ { E , y  z } \} } & { \mathrm { B y ~ i n d u c t i o n } } \end{array}
$$

2. If $a \notin B ,$ , then $B = b \langle @ y \rangle \triangleright B ^ { \prime } \triangleright s . \ D _ { b i n d } ( a \langle z \rangle ; B ; E ) = ( B , E )$ , since a doesn’t appear in the bindings. So, we can expand the definition of $[ [ B \triangleright s ] ] _ { E } { : : }$

$$
[ b \langle \ @ y \rangle \triangleright B ^ { \prime } \triangleright s ] ] _ { E } = \underbrace { \{ w _ { 1 } . b \langle z ^ { \prime } \rangle . w _ { 2 } \in [ [ B ^ { \prime } \triangleright s ] ] _ { E , y \ast z ^ { \prime } } \mathrm { ~ a n d ~ } b \notin w _ { 1 } \} } _ { \le 1 } \cup \underbrace { \{ w | \forall z ^ { \prime } . w \in [ [ B ^ { \prime } \triangleright s ] ] _ { E , y \ast - z ^ { \prime } } \mathrm { ~ a n d ~ } b \notin w \} } _ { \le 2 }
$$

Next, we can expand the definition of $\begin{array} { r } { \big [ { b } \langle { @ y } \rangle \mathclose { > } { B ^ { \prime } } \mathclose { > } { D _ { r e } } \big ( a \langle { z } \rangle \mathinner { : } s \mathclose { : } E , A s g n 0 \big ( { b } \langle { @ y } \rangle \mathinner { \sim } { B ^ { \prime } } \big ) \big ) \big ] _ { \mathinner { \| { E , A s g n 0 } } \left( { b } \langle { @ y } \rangle \mathinner { \sim } { B ^ { \prime } } \right) } \mathinner { \ | { \mathstrut } } } \end{array}$

$$
\begin{array} { r l } & { \qquad \underbrace { [ { b } \langle \ @ y \rangle \triangleright B ^ { \prime } \triangleright D _ { r e } ( a \langle z \rangle ; s ; E , A s g n 0 ( b \langle \ @ y \rangle \triangleright B ^ { \prime } ) ) } ] _ { E , A s g n 0 ( b \langle \ @ y \rangle \triangleright B ^ { \prime } ) } } \\ & { \qquad = [ { b } \langle \ @ y \rangle \triangleright B ^ { \prime } \triangleright D _ { r e } ( a \langle z \rangle ; s ; E , y  0 , A s g n 0 ( B ^ { \prime } ) ) ] _ { E , y  0 , A s g n 0 ( B ^ { \prime } ) } } \\ & { = \underbrace { \{ w _ { 1 } . b \langle z ^ { \prime } \rangle \cdot w _ { 2 } \in \mathbb { I } B ^ { \prime } \triangleright D _ { r e } ( a \langle z \rangle ; s ; E , y  0 , A s g n 0 ( B ^ { \prime } ) ) ] _ { E , y  z ^ { \prime } , A s g n 0 ( B ^ { \prime } ) } \mathrm { ~ a n d ~ } b \notin w _ { 1 } \} } _ { \mathrm { S 3 } } } \\ &  \qquad \cup \underbrace { \{ w \} \forall z ^ { \prime } \cdot w \in \mathbb { I } B ^ { \prime } \triangleright D _ { r e } ( a \langle z \rangle ; s ; E , y  0 , A s g n 0 ( B ^ { \prime } ) ) \mathbb { I } _ { E , y  z ^ { \prime } , A s g n 0 ( B ^ { \prime } ) } \} _ { \mathrm { S 4 } } } \end{array}
$$

Because $b \langle \textcircled { a } y \rangle \triangleright B ^ { \prime }$ ▷ s is implementable, so is $B ^ { \prime } \triangleright D _ { r e } ( a \langle z \rangle ; s ; E , y \gets 0 , A s g n 0 ( B ^ { \prime } ) )$ by using 2 and 3. Using this, we have the following in both S3 and S4:

$$
\begin{array} { r l } & { \quad \mathbb { [ } B ^ { \prime } \triangleright D _ { r e } ( a \langle z \rangle ; s ; E , y \gets 0 , A s g n 0 ( B ^ { \prime } ) ) ] _ { E , y \gets z ^ { \prime } , A s g n 0 ( B ^ { \prime } ) } } \\ & { } \\ & { = \mathbb { [ } B ^ { \prime } \triangleright D _ { r e } ( a \langle z \rangle ; s ; E , y \gets z ^ { \prime } , A s g n 0 ( B ^ { \prime } ) ) ] _ { E , y \gets z ^ { \prime } , A s g n 0 ( B ^ { \prime } ) } } \end{array}
$$

This lets us use the induction hypothesis on S3 and S4, since $B ^ { \prime } \triangleright D _ { r e } ( a \langle z \rangle ; s ; E , y \gets 0 , A s g n 0 ( B ^ { \prime } ) )$ is implementable by 2 and 3:

$$
\begin{array} { r } { \mathbb { [ } B ^ { \prime } \triangleright D _ { r e } ( a \langle z \rangle ; s ; E , y  z ^ { \prime } , A s g n 0 ( B ^ { \prime } ) ) \mathbb { I } _ { E , y  z ^ { \prime } , A s g n 0 ( B ^ { \prime } ) } = \{ w | a \langle z \rangle . w \in \mathbb { R } ^ { J } \triangleright s \mathbb { I } _ { E , y  z ^ { \prime } } \} } \end{array}
$$

Plugging this into the definitions above gives the following:

$$
\begin{array} { r l } & { \mathbb { [ } b \langle @ y \rangle \triangleright B ^ { \prime } \triangleright D _ { r e } ( a \langle z \rangle ; s ; E , A s g n 0 ( b \langle @ y \rangle \triangleright B ^ { \prime } ) ) ] _ { E , A s g n 0 ( b \langle @ y \rangle \triangleright B ^ { \prime } ) } } \\ & { \quad = \underbrace { \{ w ^ { \prime } = w _ { 1 } . b \langle z \rangle . w _ { 2 } | a \langle z \rangle . w ^ { \prime } \in \mathbb { [ } B ^ { \prime } \triangleright s \mathbb { ] } _ { E , y  z ^ { \prime } } \mathrm { a n d } b \notin w _ { 1 } \} } _ { \mathrm { S 3 } ^ { \prime } } } \\ & { \qquad \cup \underbrace { \{ w ^ { \prime } | \forall z ^ { \prime } . a \langle z \rangle . w ^ { \prime } \in \mathbb { [ } B ^ { \prime } \triangleright s \mathbb { ] } _ { E , y  z ^ { \prime } } \mathrm { a n d } b \notin w \} } _ { \mathrm { S 4 } ^ { \prime } } } \end{array}
$$

This concludes the proof, since these two sets are the same as S1 and $\mathbf { S } 2 ,$ except for the requirement that the words start with $a \langle z \rangle$ . Finally, it is clear that b is not in a word $a \langle z \rangle$ .w if b is not in w.

Lemma 4. For all $a , z , E$ , and B:

$$
D _ { b i n d } ( a \langle z \rangle ; B ; E , A s g n 0 ( B ) ) = B ^ { \prime } , ( E ^ { \prime } , A s g n 0 ( B ^ { \prime } )
$$

Where B<sup>′</sup>, $E ^ { \prime } = D _ { b i n d } ( a \langle \boldsymbol { z } \rangle ; B ; E )$

Proof. Observe that the initial values in E do not matter for $D _ { b i n d }$ . If $a \in B ,$ , then afterwards it is not in B, and each variable that was paired with a now has a value in $E ^ { \prime } .$ These values would have overwritten the 0 added from $A s g n 0 ( B )$ . The values of all other variables do not change. If a $\sharp B _ { : }$ , then neither B nor E change. □

Lemma 5. For all $a , z , E , B ,$ s where B ▷ s is closed under $E \cdot$

$$
\ [  { \boldsymbol { B } } \triangleright  { \boldsymbol { s } } ] \| _ { E } = \ [  { \boldsymbol { B } } \triangleright \smash { \boldsymbol { s } } ] \| _ { E , A s g n 0 ( B ) }
$$

Proof. By induction on the length of B.

Base case: When B is empty, Asgn0(B) adds no variables, so they are the same.

Induction step: $B = b \langle \textcircled { a } y \rangle \triangleright B ^ { \prime } .$

$$
\begin{array} { r l } { \left. B \triangleright s \right. _ { E , A s p a n ( \theta ) } } & { = \left\{ w _ { 1 } . b \langle z \rangle . w _ { 2 } \in \left. B ^ { \prime } \triangleright s \right. _ { E , A s p a n ( B ) , s \diamond - } \right\} \cup \xi \ w _ { 1 } \right\} \cup \left\{ w \left. b \notin w \mathrm { ~ a n d ~ } \forall z , w \in \left. B ^ { \prime } \triangleright s \right. _ { E , A s p a n ( B ) , s \diamond - } \right\} } \\ & { = \left\{ w _ { 1 } . b \langle z \rangle . w _ { 2 } \in \left. B ^ { \prime } \triangleright s \right. _ { E , s \succ z , A s p a n ( B ^ { \prime } ) } \right\} b \notin w _ { 1 } \right\} \cup \left\{ w \left. b \notin w \mathrm { ~ a n d ~ } \forall z , w \in \left. B ^ { \prime } \triangleright s \right. _ { E , s \succ z , A s p a n ( B ^ { \prime } ) } \right\} } \\ { \mathrm { B y ~ i n d u c t i o n : } } & { = \left\{ w _ { 1 } . b \langle z \rangle . w _ { 2 } \in \left. B ^ { \prime } \triangleright s \right. _ { E , s \succ z } \left. \phi \widecheck w _ { 1 } \right\} \cup \left\{ w \right. b \notin w \mathrm { ~ a n d ~ } \forall z , w \in \left. B ^ { \prime } \triangleright s \right. _ { E , s \succ z } \right\} } \\ & { = \left. B \triangleright s \right. _ { E } } \end{array}
$$

Theorem 7. Restatement ofTheorem 2: For any word w, bindings B, environment $E ,$ and predicates $P ,$ ifan FLM pattern B ▷ s is in prefixform, B ▷ s is closed under E, and B ▷ s is implementable, then: $T _ { w } \big ( w , B , ( E , A s g n 0 ( B ) ) , P ) \in L ( T _ { r e } ( s , P ) )$ if and only $i f$ $w \in [ [ B \triangleright s ] ] _ { E }$

Proof. By induction on the length of w.

For the base case, $T _ { r e }$ does not change the length of accepted words. So, $\mathfrak { \mathfrak { E } } \in T _ { r e } ( s , P ) \iff \mathfrak { \mathfrak { E } } \in \mathbb { [ B \triangleright s ] } _ { E }$ (ε is the only word of length 0).

For the induction step: $w = a \langle z \rangle . w ^ { \prime } ; s ^ { \prime } = D _ { r e } ( a \langle z \rangle ; s ; E , A s g n 0 ( B ) ) ; \mathrm { a n d } B ^ { \prime } ; E ^ { \prime } = D _ { r e } ( a \langle z \rangle ; B ; E ) .$

Starting with:

$$
T _ { w } ( a \langle z \rangle . w ^ { \prime } , B , ( E , A s g n 0 ( B ) ) , P ) \in L ( T _ { r e } ( s , P ) )
$$

By the definition of $T _ { w }$ and applying 4, This is equivalent to:

$$
T _ { l } ( a \langle z \rangle , ( E ^ { \prime } , A s g n 0 ( B ^ { \prime } ) ) , P ) . T _ { w } ( w ^ { \prime } , B ^ { \prime } , ( E ^ { \prime } , A s g n 0 ( B ^ { \prime } ) , P ) \in L ( T _ { r e } ( s , P ) )
$$

Where $B ^ { \prime } , ( E ^ { \prime } , A s g n 0 ( B ^ { \prime } ) = D _ { b i n d } ( a \langle z \rangle , B , ( E , A s g n 0 ( B ) ) )$ . By the definition of the classic derivative, this is equivalent to:

$$
T _ { w } ( w ^ { \prime } , B ^ { \prime } , ( E ^ { \prime } , A s g n 0 ( B ^ { \prime } ) , P ) \in L ( D _ { c l a s } ( T _ { l } ( a \langle z \rangle , ( E ^ { \prime } , A s g n 0 ( B ^ { \prime } ) , P ) ; T _ { r e } ( s , P ) ) )
$$

By 4, this is equivalent to:

$$
w ^ { \prime } \in \mathbb { [ } B ^ { \prime } \circ D _ { r e } ( a \langle z \rangle , s , ( E ^ { \prime } , A s g n 0 ( B ^ { \prime } ) ) ] _ { ( E ^ { \prime } , A s g n 0 ( B ^ { \prime } ) }
$$

By 6, this is true if and only if:

$$
a \langle z \rangle . w ^ { \prime } \in \mathbb { \left[ \left[ B \triangleright s \right] \right] } _ { E , A s g n 0 ( B ) }
$$

Finally, we can use 5 to get the result:

$$
w \in \mathbb { } ^ { \left[ B \triangleright s \right] } E
$$

Lemma 6. $I f r \xrightarrow { r w } r ^ { \prime }$ and r is implementable, thenfor all E such that r and $r ^ { \prime }$ are closed under E, $[ [ r ] ] _ { E } = [ [ r ^ { \prime } ] ] _ { t }$ .

Proof. By cases on which rewrite rule is used.

$$
1 . \ r = b \langle \ @ y ; p \rangle . s \ \xrightarrow { r w } b \langle \ @ y \rangle \triangleright b \langle p \rangle . s
$$

$$
\begin{array} { c } { [ b \langle @ y \rangle \mathsf { v } b \langle p \rangle . s ] _ { E } } \\ { = \{ w _ { 1 } . b \langle z \rangle . w _ { 2 } \in [ [ b \langle p \rangle . s ] _ { E , y  z } ] b \notin w _ { 1 } \} \cup \{ w \} \forall z . w \in [ [ b \langle p \rangle . s ] _ { E , y  z } \wedge b \notin w \} } \end{array}
$$

The right-hand set is empty, since any word in it must start with a b event.Similarly, $w _ { 1 }$ must be ε for any word in the left-hand set.

$$
\begin{array} { l } { { \displaystyle \ = \{ b \langle z \rangle . w _ { 2 } \in \mathbb { [ } b \langle p \rangle . s \mathbb { ] } _ { E , y  z } \} } \ ~ } \\ { { \displaystyle = \bigcup _ { z \in { \cal Z } } ( \{ b \langle z \rangle | \mathbb { [ } p ( z ) \mathbb { ] } _ { E } \} \circ \mathbb { [ } r \mathbb { ] } _ { E , y  z } ) } \ ~ } \\ { { \displaystyle \ = \mathbb { [ } b \langle @ y ; p \rangle . s \mathbb { ] } _ { E } } } \end{array}
$$

2. $r = B _ { 1 } \triangleright \left( s _ { 1 } . ( b \langle @ y \rangle \triangleright s _ { 2 } \right) \overset { r w } { \longrightarrow } \left( B _ { 1 } \triangleright b \langle @ y \rangle \triangleright s _ { 1 } . s _ { 2 } \right)$

In this case, we know that $b \langle \textcircled { \omega } y \rangle \triangleright s _ { 2 }$ and $B _ { 1 } \triangleright s _ { 1 }$ are implementable, that $b \notin B _ { 1 } \triangleright s _ { 1 }$ , and that $y \notin B _ { 1 }$ . We can now show the two are equivalent by induction on the length of $B _ { 1 }$ . In the base case, we use the fact that y is out of scope in $s _ { 1 } \colon$

$$
\begin{array} { r l } & { \qquad \| s _ { 1 } . ( b \middle \langle \widehat { \varpi } y  \middle \vert s s _ { 2 } ) \| _ { E } } \\ & { \qquad = \{ w _ { 1 } . w _ { 2 } \middle \vert w _ { 1 } \in [  \mathrm { s } _ { 1 } ] _ { E } \wedge w _ { 2 } \in [  ( b \middle \langle \widehat { \varpi } y  \middle \vert s s _ { 2 } ) ] _ { E } \} } \\ & { \qquad = \{ w _ { 1 } . w _ { 2 } \middle \vert ( \forall z , w _ { 1 } \in [  \mathrm { s } _ { 1 } ] _ { E , \mathrm { s } \mathrm { s } ^ { \prime } - z } ) \wedge w _ { 2 } \in [  [ b \middle \langle \widehat { \varpi } y  \middle \vert s s _ { 2 } ) ] _ { E } \} } \\ & { = \{ w _ { 1 } . w _ { 2 } \middle \vert ( \forall z , w _ { 1 } \in [  \mathrm { s } _ { 1 } ] _ { E }  -  ( b  _ { 1 } ^ { \prime } , b \middle \langle z     } \\ & { =  \{ w _ { 1 } . w _ { 2 } \middle \vert ( \forall z , w _ { 1 } \in [  \mathrm { s } _ { 2 } ] _ { \ell } ) \in [ w _ { 1 } ^ { \prime } , b \middle \langle z  , w _ { 2 } ^ { \prime } \in [  \mathrm { s } _ { 2 } ] _ { E , \mathrm { s } ^ { \prime } - z }  b \middle \langle \omega _ { 1 } ^ { \prime }  \cup \{ w \middle \vert \forall z , w \in [  \mathrm { s } _ { 2 } ] _ { E , \mathrm { s } \mathrm { s } ^ { \prime } - z } \wedge b \notin w \} ) \} } \end{array}
$$

Because we are quantifying over z for w<sub>1</sub>, it is clear that any $w _ { 1 } . w _ { 2 }$ in this set must also be in $\mathbb { [ } b \langle \ @ y \rangle \triangleright s _ { 1 } . s _ { 2 } \mathbb { ] } _ { E }$ , depending on which set $w _ { 2 } ^ { \prime }$ is in:

$$
\begin{array} { c } { { [ | b \langle @ y \rangle \triangleright s _ { 1 } . s _ { 2 } ] | _ { E } } } \\ { { = \{ w _ { 1 } ^ { \prime \prime } . b \langle z \rangle . w _ { 2 } ^ { \prime \prime } \in [ | s _ { 1 } . s _ { 2 } ] _ { E , y  z } | b \notin w _ { 1 } ^ { \prime \prime } \} \cup \{ w ^ { \prime } | \forall z . w ^ { \prime } \in [ | s _ { 1 } . s _ { 2 } ] _ { E , y  z } \wedge b \notin w ^ { \prime } \} } } \end{array}
$$

$\textnormal { I f } w _ { 2 } ^ { \prime }$ is in the right-hand set, then $w _ { 1 } ^ { \prime \prime } = w _ { 1 } . w _ { 1 } ^ { \prime }$ and $w _ { 2 } ^ { \prime \prime } = w _ { 2 } ^ { \prime }$ . Otherwise, $w ^ { \prime } = w _ { 1 } . w .$ . The same expansions show membership the other way; if a word $w _ { 1 } ^ { \prime \prime } . b \langle z \rangle . w _ { 2 } ^ { \prime \prime } \in \ [ s _ { 1 } . s _ { 2 } ] \ ] _ { E , y \gets z } ,$ then a prefix of $w _ { 1 } ^ { \prime \prime } \in [ [ s _ { 1 } ] ] _ { E , y  z } = [ [ s _ { 1 } ] ] _ { E }$ , and the rest is in the right-hand set above. Otherwise, a prefix of $w ^ { \prime }$ is in $s _ { 1 }$ and the rest is in the left-hand set above.

The induction case follows directly from expanding the definition:

$$
\begin{array} { r l } & { \qquad \| b _ { 1 } \langle \ @ y _ { 1 } \rangle \triangleright B _ { 1 } ^ { \prime } \triangleright ( s _ { 1 } . ( b \langle \ @ y \rangle \triangleright s _ { 2 } ) \| _ { E } } \\ & { \qquad = \{ w _ { 1 } . b \langle z \rangle , w _ { 2 } \in [ B _ { 1 } ^ { \prime } \triangleright ( s _ { 1 } . ( b \langle \ @ y \rangle \triangleright s _ { 2 } ) ] _ { E , y _ { 1 }  z } | b \notin w _ { 1 }  \} \cup \{ w | \forall z , w \in [ B _ { 1 } ^ { \prime } \triangleright ( s _ { 1 } . ( b \langle \ @ y \rangle \triangleright s _ { 2 } ) ] _ { E , y _ { 1 }  z } \wedge b \notin w \} } \\ & { \qquad \mathrm { U s i n g ~ i n d u c t i o n : } } \\ & { \qquad = \{ w _ { 1 } . b \langle z \rangle , w _ { 2 } \in [ B _ { 1 } ^ { \prime } \triangleright b \langle \ @ y \rangle \triangleright ( s _ { 1 } . s _ { 2 } ) ] _ { E , y _ { 1 }  z } | b \notin w _ { 1 }  \} \cup \{ w | \forall z , w \in [ B _ { 1 } ^ { \prime } \triangleright b \langle \ @ y \rangle \triangleright ( s _ { 1 } . s _ { 2 } ) ] _ { E , y _ { 1 }  z } \wedge b \notin w \} } \end{array}
$$

3.

$$
\left( b \langle @ y _ { 1 } \rangle \triangleright s _ { 1 } \right) + \left( b \langle @ y _ { 2 } \rangle \triangleright s _ { 2 } \right) \overset { r w } { \longrightarrow } b \langle y _ { 1 } \rangle \triangleright \left( s _ { 1 } + [ y _ { 1 } / y _ { 2 } ] s _ { 2 } \right)
$$

Here, we assume both $b \langle \textcircled { a } y _ { 1 } \rangle \triangleright s _ { 1 }$ and $b \langle \textcircled { a } y _ { 2 } \rangle \triangleright s _ { 2 }$ are implementable. The proof follows directly from expanding the two ▷ expressions, and substituting the variables in $s _ { 2 }$

$$
\begin{array} { r l } & { \qquad \| b \langle \mathcal { Q } y _ { 1 } \rangle \triangleright ( s _ { 1 } + [ y _ { 1 } / y _ { 2 } ] s _ { 2 } ) \| _ { E } } \\ & { \qquad = \{ w _ { 1 } . b \langle z \rangle , w _ { 2 } \in [  [ s _ { 1 } + [ y _ { 1 } / y _ { 2 } ] s _ { 2 } ] z _ { 1 }  \varepsilon _ { B _ { 1 } + \varepsilon } \} \cup  \psi _ { w _ { 1 } } \} \cup \langle v \rangle \| \zeta _ { Z } w \in [ [ s _ { 1 } + [ y _ { 1 } / y _ { 2 } ] s _ { 2 } ] \mathbb { E } _ { g _ { 1 } + \varepsilon } \wedge b \notin w \}  } \\ & { = \{ w _ { 1 } . b \langle z \rangle , w _ { 2 } \in [ s _ { 1 } ] \mathbb { E } _ { g _ { 1 } + \varepsilon } \neg \{  [ [ y _ { 1 } / y _ { 2 } ] s _ { 2 } ] \} \mathbb { E } _ { g _ { 1 } y _ { 1 } } \gets z | b \notin w _ { 1 } \} \cup  \{ w \} \forall \langle z , w \in [  [ s _ { 1 } ] \mathbb { E } _ { g _ { 1 } + \varepsilon } \neg \{ [ [ y _ { 1 } / y _ { 2 } ] s _ { 2 } \} \mathbb { E } _ { g _ { 1 } \times \varepsilon }  \wedge b \notin w \}   } \\ & { \qquad =   \{ w _ { 1 } . b \langle z \rangle , w _ { 2 } \in [  [ s _ { 1 } ] \mathbb { E } _ { g _ { 1 } + \varepsilon } \cup [  \mathbb { E } _ { g _ { 2 } \backslash E }  \} \cup  \mathbb { E } _ { w _ { 1 } } \} \cup \langle w  \forall z , w \in [ \mathbb { E } _ { 1 } ] \mathbb { E } _ { g _ { 1 } + \varepsilon } \cup [ \mathbb { E } _ { g _ { 2 } \backslash E }    } \\ &  \qquad \quad    = [ ( b \langle \mathcal \end{array}
$$

$$
\left( b \langle @ y _ { 1 } \rangle \triangleright s _ { 1 } \right) + \left( c \langle @ y _ { 2 } \rangle \triangleright s _ { 2 } \right) \overset { r w } { \longrightarrow } b \langle @ y _ { 1 } \rangle \triangleright c \langle @ y _ { 2 } \rangle \triangleright \left( s _ { 1 } + s _ { 2 } \right)
$$

We assume that $b \langle \textcircled { a } y _ { 1 } \rangle \triangleright s _ { 1 }$ and $c \langle \textcircled { a } y _ { 2 } \rangle \triangleright s _ { 2 }$ are implementable. The proof follows directly from expanding the definitions of the two ▷ expressions.

$$
\begin{array} { r l } & { \mathbb { I } ( b \langle @ y _ { 1 } \rangle \triangleright s _ { 1 } ) + ( c \langle \ @ y _ { 2 } \rangle \triangleright s _ { 2 } ) \mathbb { I } _ { E } } \\ & { \qquad = \mathbb { I } b \langle \ @ y _ { 1 } \rangle \triangleright s _ { 1 } \mathbb { I } _ { E } \cup \mathbb { I } c \langle \ @ y _ { 2 } \rangle \triangleright s _ { 2 } \mathbb { I } _ { E } } \\ & { = S 1 : \{ w | w = w _ { 1 } . b \langle z _ { 1 } \rangle \cdot w _ { 2 } \in \mathbb { I } s _ { 1 } \mathbb { I } _ { E , y _ { 1 }  z _ { 1 } } \wedge b \notin w _ { 1 } \} \cup S 2 : \{ w | \forall z . w \in \mathbb { I } s _ { 1 } \mathbb { I } _ { E , y _ { 1 }  z } \wedge b \notin w \} } \\ & { \cup S 3 : \{ w | w = w _ { 1 } . c \langle z _ { 2 } \rangle . w _ { 2 } \in \mathbb { I } s _ { 2 } \mathbb { I } _ { E , y _ { 2 }  z _ { 2 } } \wedge c \notin w _ { 1 } \} \cup S 4 : \{ w | \forall z . w \in \mathbb { I } s _ { 2 } \mathbb { I } _ { E , y _ { 2 }  z } \wedge c \notin w \} } \end{array}
$$

Expanding the other definition:

$$
\begin{array} { r l } & { \qquad \left\| b \langle @ y _ { 1 } \rangle \triangleright c \langle @ y _ { 2 } \rangle \triangleright \big ( s _ { 1 } + s _ { 2 } \big ) \right\| _ { E } } \\ & { = \{ w | w = w _ { 1 } . b \langle z _ { 1 } \rangle . w _ { 2 } \in \mathbb { R } \ z \in [ c \langle \ @ y _ { 2 } \rangle \triangleright ( s _ { 1 } + s _ { 2 } ) ] _ { E , y _ { 1 } + z _ { 2 } \setminus A } b \notin w _ { 1 } \} \cup \{ w | \forall z , w \in \mathbb { I } c \langle \ @ y _ { 2 } \rangle \triangleright ( s _ { 1 } + s _ { 2 } ) \mathbb { I } _ { E , y _ { 1 } + z _ { 2 } \setminus A } \land b \notin w \} } \end{array}
$$

After expanding this to another 4 sets, it is clear that $\mathbb { [ } \bigl ( b \langle \ @ y _ { 1 } \rangle \vartriangleright s _ { 1 } \bigr ) + \bigl ( c \langle \ @ y _ { 2 } \rangle \vartriangleright s _ { 2 } \bigr ) \mathbb { ] } _ { E } \subseteq \mathbb { [ } b \langle \ @ y _ { 1 } \rangle \vartriangleright c \langle \ @ y _ { 2 } \rangle \vartriangleright ( s _ { 1 } + s _ { 2 } ) \mathbb { ] } _ { E } \ b \mathbf { y }$ cases on which set (S1, S2, S3, S4) a word is in, and similarly in the reverse direction.

$$
\begin{array} { r } { \left( b \langle \ @ y \rangle \mathsf { P } s _ { 1 } \right) + s _ { 2 } \stackrel { r w } { \longrightarrow } b \langle \ @ y \rangle \mathsf { P } \left( s _ { 1 } + s _ { 2 } \right) } \end{array}
$$

This proof is very similar to the above with one fewer expansion, because the binding-free $s _ { 2 }$ is always implementable.

The rules (equivalent to 3,4, and 5) for & have similar proof structure, but are simplified by using intersection rather than union. □

## Lemma 7. $I f r \xrightarrow { r w } r ^ { \prime }$ and r is implementable, then so is $r ^ { \prime } .$

Proof. By cases on which rewrite rule is used.

$$
1 . \ r = b \langle \ @ y ; p \rangle . s \ \xrightarrow { r w } b \langle \ @ y \rangle \triangleright b \langle p \rangle . s
$$

We assume that s is binding free, so that $b \langle \ @ y \rangle \triangleright b \langle p \rangle . s$ is in prefix form. Now, we show that it is implementable, for any $a \neq b ,$ the derivative of s is the same no matter the environment, since the following does not depend on $z _ { 1 }$ at all:

$$
\begin{array} { c } { { D _ { r e } ( a \langle z \rangle ; b \langle p \rangle . s ; E , y \gets z _ { 1 } ) } } \\ { { \ } } \\ { { = D _ { r e } ( a \langle z \rangle ; b \langle p \rangle ; E , y \gets z _ { 1 } ) . s + \nu ( b \langle p \rangle . D _ { r e } ( a \langle z \rangle ; s ; E , y \gets z _ { 1 } ) } } \\ { { \ = \ 0 . s + 0 . D _ { r e } ( a \langle z \rangle ; s ; E , y \gets z _ { 1 } ) } } \\ { { \ \ = \ 0 } } \end{array}
$$

$$
2 . \ r = ( B _ { 1 } \triangleright s _ { 1 } ) . ( b \langle @ y \rangle \triangleright s _ { 2 } ) \ \overset { r w } { \longrightarrow } \left( B _ { 1 } \triangleright b \langle @ y \rangle \triangleright s _ { 1 } . s \right)
$$

In this case, we know that $b \langle \textcircled { a } y \rangle \triangleright s _ { 2 }$ and $B _ { 1 } \triangleright s _ { 1 }$ are implementable, that $b \notin B _ { 1 } \triangleright s _ { 1 }$ , and that y ̸∈ $B _ { 1 }$ . Now, we can expand the expression, for some $\boldsymbol { a } \left. \boldsymbol { z } \right. \notin B _ { 1 } \triangleright b$ and compatible environments $G _ { 1 } , G _ { 2 }$ to $B _ { 1 } \triangleright b$ . We will write these as $G _ { 1 } ^ { \prime } , y \gets z _ { 1 }$ and $G _ { 2 } ^ { \prime } , y \gets z _ { 2 }$ , separating out the compatible environments to $B _ { 1 }$ and $B _ { 2 }$ , and expand definitions:

$$
\begin{array} { r l } & { \left\| D _ { r e } ( a \langle z \rangle ; s _ { 1 } . s _ { 2 } ; ( E , G _ { 1 } ) ) \right\| _ { E , G _ { 2 } } } \\ & { \quad \quad \quad \quad = \left\| D _ { r e } ( a \langle z \rangle ; s _ { 1 } ; ( E , G _ { 1 } ) ) . s _ { 2 } + \nu ( s _ { 1 } ) . D _ { r e } ( a \langle z \rangle ; s _ { 2 } ; ( E , G _ { 1 } ) ) \right\| _ { E , G _ { 2 } } } \\ & { \quad \quad \quad = \left\| D _ { r e } ( a \langle z \rangle ; s _ { 1 } ; ( E , G _ { 1 } ) ) . s _ { 2 } \right\| _ { E , G _ { 2 } } \left\| \nu ( s _ { 1 } ) . D _ { r e } ( a \langle z \rangle ; s _ { 2 } ; ( E , G _ { 1 } ) ) \right\| _ { E , G _ { 2 } } } \\ & { \quad \quad \quad = \left\| D _ { r e } ( a \langle z \rangle ; s _ { 1 } ; ( | E , J _ { 1 } ) ) . s _ { 2 } \right\| _ { ( E , \forall \langle z _ { 2 } \rangle ) , G _ { 2 } ^ { \prime } } \cup \left\| \nu ( s _ { 1 } ) . D _ { r e } ( a \langle z \rangle ; s _ { 2 } ; ( ( E , G _ { 1 } ^ { \prime } ) , y \langle \quad z _ { 1 } ) ) \right\| _ { ( E , G _ { 2 } ^ { \prime } ) , y \in \ z _ { 2 } } } \\ & { \quad \quad \quad = \left\| D _ { r e } ( a \langle z \rangle ; s _ { 1 } ; ( ( E , y \langle \rangle , s _ { 1 } ) ) . s _ { 2 } \right\| _ { ( E , \forall \langle z _ { 2 } \rangle ) , G _ { 2 } ^ { \prime } } \cup \left\| \nu ( s _ { 1 } ) . D _ { r e } ( a \langle z \rangle ; s _ { 2 } ; ( ( E , G _ { 1 } ^ { \prime } ) , y \langle \quad z _ { 1 } ) ) \right\| _ { ( E , G _ { 2 } ^ { \prime } ) , y \in \ z _ { 2 } } } \end{array}
$$

On the left, because y is not in scope in $s _ { 1 }$ , its value does not change the semantics of its derivative, so we can replace z<sub>1</sub> with $z _ { 2 } .$ . Similarly, on the right we can replace $G _ { 1 } ^ { \prime }$ with $G _ { 2 } ^ { \prime }$ because those variables are out of scope in s<sub>2</sub>:

$$
= \mathbb { [ } D _ { r e } ( a \langle z \rangle ; s _ { 1 } ; ( ( E , y \gets z _ { 2 } ) , G _ { 1 } ^ { \prime } ) ) . s _ { 2 } \mathbb { ] } _ { ( E , y \gets z _ { 2 } ) , G _ { 2 } ^ { \prime } } \cup \mathbb { [ } \nu ( s _ { 1 } ) . D _ { r e } ( a \langle z \rangle ; s _ { 2 } ; ( ( E , G _ { 2 } ^ { \prime } ) , y \gets z _ { 1 } ) ) \mathbb { ] } _ { ( E , G _ { 2 } ^ { \prime } ) , y \gets z _ { 2 } }
$$

$$
= \left[ D _ { r e } ( a / z ) ; s _ { 1 } ; ( ( E , y + - z _ { 2 } ) , G _ { 1 } ^ { \prime } ) \right] \right] \left[ \varepsilon _ { B ^ { * } = z _ { 2 } } \right] , G _ { 2 } ^ { \circ } \left[ 5 \varepsilon \right] \left[ \varepsilon _ { S ^ { * } = z _ { 2 } } \right] , G _ { 2 } ^ { \prime } \left[ \left[ \nu ( s _ { 1 } ] \left| _ { ( E , G _ { 2 } ^ { \prime } ) , y \left. z _ { 2 } \right.}  \right. \right. \right. \left. \left. \left[ D _ { r e } ( a / z ) ; s _ { 2 } ; ( ( E , G _ { 2 } ^ { \prime } ) , y \left. z _ { 1 } ) \right] \right] \left[ \varepsilon _ { U } , G _ { 2 } ^ { \prime } \right) , y \varepsilon \right. - z _ { 1 }
$$

Finally, we can apply the inductive hypothesis for $s _ { 1 }$ and $s _ { 2 }$ and roll back up the definitions to get the desired result:

$$
\begin{array} { r l } & { = \left\| D _ { r e } ( a ( z ) ; s _ { 1 } ; ( ( E , y + z _ { 2 } ) , G _ { 2 } ^ { \prime } ) ) \right\| _ { ( E , y + z _ { 2 } ) , G _ { 2 } ^ { \prime } } \left\| s _ { 2 } \right\| _ { ( E , y + z _ { 2 } ) , G _ { 2 } ^ { \prime } } \| \mathbb { J } | \nu ( s _ { 1 } ] _ { ( E , G _ { 2 } ^ { \prime } ) , y + z _ { 2 } } \circ \left\| D _ { r e } ( a ( z ) ; s _ { 2 } ; ( ( E , G _ { 2 } ^ { \prime } ) , y + z _ { 2 } ) ) \right\| _ { ( E , G _ { 2 } ^ { \prime } ) , y + z _ { 2 } } } \\ & { \qquad = \left\| D _ { r e } ( a ( z ) ; s _ { 1 } ; ( ( E , y + z _ { 2 } ) , G _ { 1 } ^ { \prime } ) ) \cdot s _ { 2 } \right\| _ { ( E , y + z _ { 2 } ) , G _ { 2 } ^ { \prime } } \left\| \nu ( s _ { 2 } ) . D _ { r e } ( a ( z ) ; s _ { 2 } ; ( ( E , G _ { 2 } ^ { \prime } ) , y + z _ { 2 } ) ) \right\| _ { ( E , G _ { 2 } ^ { \prime } ) , y + z _ { 2 } } } \\ & { \qquad = \left\| D _ { r e } ( a ( z ) ; s _ { 1 } ; ( ( E , y + z _ { 2 } ) , G _ { 1 } ^ { \prime } ) ) \cdot s _ { 2 } + \nu ( z _ { 2 } ) . D _ { r e } ( a ( z ) ; s _ { 2 } ; ( ( E , G _ { 2 } ^ { \prime } ) , y + z _ { 2 } ) ) \right\| _ { ( E , G _ { 2 } ^ { \prime } ) , y + \ z _ { 2 } } } \\ & { \qquad = \left\| D _ { r e } ( a ( z ) ; s _ { 1 } , s _ { 2 } ; E , G _ { 2 } ) \right\| _ { E , G _ { 2 } } } \end{array}
$$

3.

$$
\left( b \langle @ y _ { 1 } \rangle \vartriangleright s _ { 1 } \right) + \left( b \langle @ y _ { 2 } \rangle \vartriangleright s _ { 2 } \right) \stackrel { r w } { \longrightarrow } b \langle y _ { 1 } \rangle \vartriangleright \left( s _ { 1 } + [ y _ { 1 } / y _ { 2 } ] s _ { 2 } \right)
$$

Here, we assume both $b \langle \textcircled { a } y _ { 1 } \rangle \triangleright s _ { 1 }$ and $b \langle \textcircled { a } y _ { 2 } \rangle \triangleright s _ { 2 }$ are implementable. Then, we can expand definitions, writing $G _ { 1 } a s ( y _ { 1 } \gets$ $z _ { 1 } )$ and $G _ { 2 }$ as $\left( y _ { 1 } \gets z _ { 2 } \right)$

$$
\begin{array} { r l } & { \qquad \mathbb { [ } D _ { r e } ( a \langle z \rangle ; s _ { 1 } + [ y _ { 1 } / y _ { 2 } ] s _ { 2 } ; E , y _ { 1 } \gets z _ { 1 } ) \mathbb { I } _ { E , y _ { 1 } \gets z _ { 2 } } } \\ & { \qquad = \mathbb { [ } D _ { r e } ( a \langle z \rangle ; s _ { 1 } ; E , y _ { 1 } \gets z _ { 1 } ) + D _ { r e } ( a \langle z \rangle ; [ y _ { 1 } / y _ { 2 } ] s _ { 2 } ; E , y _ { 1 } \gets z _ { 1 } ) \mathbb { I } _ { E , y _ { 1 } \gets z _ { 2 } } } \\ & { = \mathbb { [ } D _ { r e } ( a \langle z \rangle ; s _ { 1 } ; E , y _ { 1 } \gets z _ { 1 } ) \mathbb { I } _ { E , y _ { 1 } \gets z _ { 2 } } \cup \mathbb { [ } D _ { r e } ( a \langle z \rangle ; [ y _ { 1 } / y _ { 2 } ] s _ { 2 } ; E , y _ { 1 } \gets z _ { 1 } ) \mathbb { I } _ { E , y _ { 1 } \gets z _ { 2 } } } \end{array}
$$

On the left, we can apply the induction hypothesis directly. On the right, we undo the substitution and use it, then roll back up the definition.

$$
\begin{array} { r l } & { \quad = \mathbb { [ } D _ { r e } ( a \langle z \rangle ; s _ { 1 } ; E , y _ { 1 }  z _ { 1 } ) \mathbb { ] } _ { E , y _ { 1 }  z _ { 2 } } \cup \mathbb { [ } D _ { r e } ( a \langle z \rangle ; s _ { 2 } ; E , y _ { 2 }  z _ { 1 } ) \mathbb { ] } _ { E , y _ { 2 }  z _ { 2 } } } \\ & { \quad = \mathbb { [ } D _ { r e } ( a \langle z \rangle ; s _ { 1 } ; E , y _ { 1 }  z _ { 2 } ) \mathbb { ] } _ { E , y _ { 1 }  z _ { 2 } } \cup \mathbb { [ } D _ { r e } ( a \langle z \rangle ; s _ { 2 } ; E , y _ { 2 }  z _ { 2 } ) \mathbb { ] } _ { E , y _ { 2 }  z _ { 2 } } } \\ & { \quad = \mathbb { [ } D _ { r e } ( a \langle z \rangle ; s _ { 1 } ; E , y _ { 1 }  z _ { 2 } ) \mathbb { ] } _ { E , y _ { 1 }  z _ { 2 } } \cup \mathbb { [ } D _ { r e } ( a \langle z \rangle ; [ y _ { 1 } / y _ { 2 } ] s _ { 2 } ; E , y _ { 1 }  z _ { 2 } ) \mathbb { ] } _ { E , y _ { 1 }  z _ { 2 } } } \\ & { \quad \quad \quad \quad \quad \quad \quad \quad \quad \quad \quad \quad \quad \quad \quad \quad \quad \quad \quad \quad \quad \quad \quad \quad \quad \quad \quad \quad \quad \quad \quad \quad \quad } \\ & { \quad \quad = \mathbb { [ } D _ { r e } ( a \langle z \rangle ; s _ { 1 } + s _ { 2 } ; E , G _ { 2 } ) \mathbb { ] } _ { G _ { 2 } } } \end{array}
$$

4.

$$
\left( b \langle @ y _ { 1 } \rangle \triangleright s _ { 1 } \right) + \left( c \langle @ y _ { 2 } \rangle \triangleright s _ { 2 } \right) \overset { r w } { \longrightarrow } b \langle @ y _ { 1 } \rangle \triangleright c \langle @ y _ { 2 } \rangle \triangleright \left( s _ { 1 } + s _ { 2 } \right)
$$

We assume that $b \langle \textcircled { a } y _ { 1 } \rangle \triangleright s _ { 1 }$ and $c \langle \textcircled { a } y _ { 2 } \rangle \triangleright s _ { 2 }$ are implementable, and expand definitions, writing $G _ { 1 }$ as $y _ { 1 }  z _ { 1 } , y _ { 2 }  z _ { 2 }$ and $G _ { 2 }$ as $y _ { 1 }  z _ { 1 } ^ { \prime } , y _ { 2 }  z _ { 2 } ^ { \prime } ;$

$$
\begin{array} { r l } & { \qquad \overset { \prod D _ { r e } ( a  z ) ; s _ { 1 } + s _ { 2 } ; E , y _ { 1 }  z _ { 1 } , y _ { 2 }  z _ { 2 } ) \prod _ { E , y _ { 1 }  z _ { 1 } , y _ { 2 }  z _ { 2 } ^ { \prime } } } } \\ & { = \overset { \prod D _ { r e } ( a  z  ; s _ { 1 } ; E , y _ { 1 }  z _ { 1 } , y _ { 2 }  z _ { 2 } ) + D _ { r e } ( a  z  ; s _ { 2 } ; E , y _ { 1 }  z _ { 1 } , y _ { 2 }  z _ { 2 } ) \prod _ { E , y _ { 1 }  z _ { 1 } ^ { \prime } , y _ { 2 }  z _ { 2 } ^ { \prime } } } } \\ & { = \overset { \prod D _ { r e } ( a  z  ; s _ { 1 } ; E , y _ { 1 }  z _ { 1 } , y _ { 2 }  z _ { 2 } ) \prod _ { E , y _ { 1 }  z _ { 1 } ^ { \prime } , y _ { 2 }  z _ { 2 } ^ { \prime } } \cup [ D _ { r e } ( a  z  ; s _ { 2 } ; E , y _ { 1 }  z _ { 1 } , y _ { 2 }  z _ { 2 } ) ] E _ { , y _ { 1 }  z _ { 1 } ^ { \prime } , y _ { 2 }  z _ { 2 } ^ { \prime } } } } \end{array}
$$

$y _ { 1 }$ is out of scope in $s _ { 2 }$ , and $y _ { 2 }$ is out of scope in $s _ { 1 } . \mathbf { S } \mathbf { o } .$ , we can assign any value to them without changing the derivative:

$$
= \mathbb { D } _ { r e } ( a \langle z \rangle ; s _ { 1 } ; E , y _ { 1 } \gets z _ { 1 } , y _ { 2 } \gets z _ { 2 } ^ { \prime } ) \mathbb { I } _ { E , y _ { 1 } \gets z _ { 1 } ^ { \prime } , y _ { 2 } \gets z _ { 2 } ^ { \prime } } \cup \mathbb { D } _ { r e } ( a \langle z \rangle ; s _ { 2 } ; E , y _ { 1 } \gets z _ { 1 } ^ { \prime } , y _ { 2 } \gets z _ { 2 } ) \mathbb { I } _ { E , y _ { 1 } \gets z _ { 1 } ^ { \prime } , y _ { 2 } \gets z _ { 2 } ^ { \prime } }
$$

Finally, we can apply the induction hypothesis for the other variables, using the implementability property. Then, we roll back up the definitions.

$$
\begin{array} { r l } & { = \mathbb { [ } D _ { r e } ( a \langle z \rangle ; s _ { 1 } ; E , y _ { 1 } \gets z _ { 1 } ^ { \prime } , y _ { 2 } \gets z _ { 2 } ^ { \prime } ) \mathbb { ] } _ { E , y _ { 1 } \gets z _ { 1 } ^ { \prime } , y _ { 2 } \gets z _ { 2 } ^ { \prime } } \cup \mathbb { [ } D _ { r e } ( a \langle z \rangle ; s _ { 2 } ; E , y _ { 1 } \gets z _ { 1 } ^ { \prime } , y _ { 2 } \gets z _ { 2 } ^ { \prime } ) \mathbb { ] } _ { E , y _ { 1 } \gets z _ { 1 } ^ { \prime } , y _ { 2 } \gets z _ { 2 } ^ { \prime } } } \\ & { \qquad = \mathbb { [ } D _ { r e } ( a \langle z \rangle ; s _ { 1 } + s _ { 2 } ; E , y _ { 1 } \gets z _ { 1 } ^ { \prime } , y _ { 2 } \gets z _ { 2 } ^ { \prime } ) \mathbb { ] } _ { E , y _ { 1 } \gets z _ { 1 } ^ { \prime } , y _ { 2 } \gets z _ { 2 } ^ { \prime } } } \end{array}
$$

5.

$$
\left( b \langle \ @ y \rangle \triangleright s _ { 1 } \right) + s _ { 2 } \overset { r w } { \longrightarrow } b \langle \ @ y \rangle \triangleright \left( s _ { 1 } + s _ { 2 } \right)
$$

This proof is very similar to the above, because the binding-free $s _ { 2 }$ is always implementable.

$$
\begin{array} { c } { { [ [ D _ { r e } ( a \langle z \rangle ; s _ { 1 } + s _ { 2 } ; E , y  z _ { 1 } ) ] _ { E , y  z _ { 2 } }  } } \\ { {  \qquad } } \\ { {  = [ [ D _ { r e } ( a \langle z \rangle ; s _ { 1 } ; E , y  z _ { 1 } ) ] _ { E , y  z _ { 2 } } \cup [ [ D _ { r e } ( a \langle z \rangle ; s _ { 2 } ; E , y  z _ { 1 } ) ] _ { E , y  z _ { 2 } }  } } \end{array}
$$

y is out of scope in $s _ { 2 } .$ , so we can replace its value with anything without changing the derivative.

$$
= \mathbb { [ } D _ { r e } ( a \langle z \rangle ; s _ { 1 } ; E , y \gets z _ { 1 } ) \mathbb { ] } _ { E , y \gets z _ { 2 } } \cup \mathbb { [ } D _ { r e } ( a \langle z \rangle ; s _ { 2 } ; E , y \gets z _ { 2 } ) \mathbb { ] } _ { E , y \gets z _ { 2 } }
$$

Now, we apply the induction hypothesis for $s _ { 1 }$ , and get the require result:

$$
\begin{array} { r l } {  { = \mathbb { \mathbb { \mathbb { \mathbb { D } } } _ { r e } ( a \langle z \rangle ; s _ { 1 } ; E , y \gets z _ { 2 } ) \mathbb { \mathbb { \mathbb { E } } } _ { k , y \gets z _ { 2 } } \cup \mathbb { \mathbb { \mathbb { D } } } _ { r e } ( a \langle z \rangle ; s _ { 2 } ; E , y \gets z _ { 2 } ) \mathbb { \mathbb { \mathbb { E } } } _ { k , y \gets z _ { 2 } } } } \quad } & { } \\ & { \quad = \mathbb { \mathbb { \mathbb { D } } } _ { r e } ( a \langle z \rangle ; s _ { 1 } + s _ { 2 } ; E , y \gets z _ { 2 } ) \mathbb { \mathbb { E } } _ { E , y \gets z _ { 2 } } } \end{array}
$$

The & forms of rules 3, 4, and 5 above have very similar proofs, replacing + and ∪ with & and ∩.