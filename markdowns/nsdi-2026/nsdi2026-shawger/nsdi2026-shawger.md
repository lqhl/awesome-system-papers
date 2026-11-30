USENIX

THE ADVANCED COMPUTING SYSTEMS ASSOCIATION

# XLL: Cross-Layer Logging for Data Deduplication in Consensus-Based Storage

John Shawger, Arnav Jhingran, Andrea Arpaci-Dusseau, and Remzi Arpaci-Dusseau, University of Wisconsin – Madison https://www.usenix.org/conference/nsdi26/presentation/shawger

# This paper is included in the Proceedings of the 23rd USENIX Symposium on Networked Systems Design and Implementation.

May 4–6, 2026 • Renton, WA, USA

ISBN 978-1-939133-54-0

Open access to the Proceedings of the 23rd USENIX Symposium on Networked Systems Design and Implementation is sponsored by

King Abdullah University of

# XLL: Cross-Layer Logging for Data Deduplication in Consensus-Based Storage

John Shawger, Arnav Jhingran, Andrea Arpaci-Dusseau, Remzi Arpaci-Dusseau

University of Wisconsin – Madison

## Abstract

Modern distributed storage systems exhibit cross-layer data duplication, writing data to disk once during a consensus phase and again during a local database logging phase. The result is poor performance and significant write amplification. To remedy this cross-layer redundancy, we design and implement Cross-Layer Log (XLL), a shared log built upon the principle of key-value separation. We use XLL to deduplicate updates within a distributed key-value store (TiKV), leading to a 5.5x increase in write throughput while reducing write amplification by 73%. We also demonstrate the effectiveness of our crash recovery protocol in maintaining data integrity.

## 1 Introduction

Distributed storage systems are notoriously complex [20, 57, 59, 64]. The distributed database CockroachDB [59] is implemented in 477K lines of Go; the distributed file system Ceph [64] has 1.6 million lines of C++ code; the database Postgres [57] has 1.6 million lines of C code. Along with the interface visible to clients, each of these systems implements complex distributed consensus protocols, transaction management, fault tolerance machinery, and numerous durability mechanisms.

Large systems manage complexity with classic systems construction techniques: layering and abstraction [45]. By dividing the large-scale system into well-defined subsystems, the complexity of building, testing, and maintaining each layer is reduced [13]. However, strict isolation of system components has costs. Previously studied phenomena include log-onlog [65] and journal-on-journal [28, 29] problems, which arise when log-structured application writes are layered atop log-structured filesystems [53], journals, or flash FTLs [23].

We identify a new problem, cross-layer data duplication, which arises in systems that persist data in separately constructed logging and storage layers. Due to their utility in building highly available and fault tolerant systems, persistent logs appear in a diverse set of local and distributed [17] storage applications including databases [39, 42, 55, 57], filesystems [22, 36, 58], and key-value stores [3, 59, 60, 68].

In this paper, we focus particularly on cross-layer data duplication in consensus-based distributed key-value stores. Systems first log data during the execution of the consensus protocol (e.g., Paxos [32], Raft [43]) to ensure correct replication despite node failures; then, when writing the data to disk in a local key-value store upon each node (e.g., RocksDB [3]), write the same data again when applying the commands of the consensus state machine. This results in multiple unnecessary internal disk writes for each logical write, harming end-to-end latency for write operations and increasing write amplification.

To remedy this problem, we design and implement Cross-Layer Log (XLL), a shared library for append-only logging. XLL extends ideas found in key-value separation systems [5, 7, 27, 30, 34, 62]; however, existing techniques are not flexible enough to share values across multiple system layers. With XLL, a system can log commands safely to disk during consensus while keeping a reference to persisted data; later, a local database can record just the reference instead of rewriting the entire data payload. XLL thus enables data payloads to be written to disk once instead of twice, increasing performance and reducing write amplification significantly.

XLL is realized with three novel techniques. The first is coordination-free write sharing. This technique extends nameless writes [67] (in which the storage library returns the byte-offset of the write), utilizing the temporal flow of data through application layers to avoid cross-layer coordination. The second is compiler-assisted targeted reads. Multi-layer systems store data payloads in serialized messages. To avoid extra overheads while reading data from XLL, it is vital to reference specific data within each message without additional deserialization overhead. The third is a consensus-directed crash recovery protocol. We develop a two-phase recovery protocol using data stored in XLL, first replaying a bounded segment of Raft commands from the log, then restoring the state of the database before resuming operation.

To show the benefits of the XLL approach, we integrate it into TiKV [60], a production-quality distributed key value store. Through detailed evaluation, we show that a deduplicated write path improves overall write throughput by up to 5.5x on a write-only workload compared to TiKV. This represents an additional performance benefit over a version of the system that solely separates keys and values without cross-layer data deduplication. Write amplification in our deduplicated system is 73% lower than the baseline system due to the elimination of redundant write-ahead logging, while read throughput matches traditional key-value separated designs. We demonstrate the effectiveness of our crash recovery protocol by inserting synthetic failures in key parts of the system’s critical write path.

The rest of this paper is organized as follows: we discuss the organization of layers in consensus-based storage systems and introduce the cross-layer data duplication problem (§2). We then discuss why well-known deduplication techniques are not well-suited to solving the problem, and identify several challenges in doing so (§3). We describe our implementation of XLL and its integration with RocksDB and TiKV to produce our prototype system, TiKV-XLL (§4). Lastly, we evaluate the benefits of our approach (§5).

![](images/be4983a89fb97b4d4a44a331b3f3b365234c337981dea6a1acaa2a32e5dbb173.jpg)  
Figure 1: The critical path of a single client Put request is divided into Propose, Commit, and Apply phases. Each phase involves communication and disk writes.

## 2 Background and Motivation

Persistent logs are used for crash recovery, operation idempotency, atomicity, transaction replay, and other uses. Commonly, systems synchronously record operations in the log as they are received to guarantee consistency in case of failure. For data intensive systems, log records contain data payloads (e.g., key-value data, filesystem data blocks, database rows) as well as system metadata (e.g., record size, operation type). In distributed systems, an additional layer of metadata is introduced, as data arrives in serialized messages suitable for wire transfer and may be written to disk directly in this format.

For simplicity, in this paper we focus on a distributed storage system that implements and exports a key-value store: the commands sent by clients are Put and Get operations on keys in the store. Specifically, we consider the replicated state machine model [33, 54], which is commonly used for highly available, fault-tolerant, and consistent distributed storage systems.

In the replicated state machine model, distributed nodes reach consensus, or agreement, on commands (e.g. Put) before applying the command to their own local state machine. In practice, these typically have multiple layers that are independently responsible for the two tasks: first, consensus for consistently ordering operations, and, second, storage for durably recording the state or data. We adopt the terminology of the Raft protocol [44] for the remainder of the paper.

Figure 1 shows a simplified model for a Put operation across nodes in a distributed storage system. The consensus runtime (e.g., Raft) on the leader node receives commands (Put) either from a client or another node in the system. Upon receiving a command, the leader persistently appends the command to a consensus log (RaftWrite) and interacts with multiple follower nodes to commit the command (the exact steps vary by consensus protocol). After the leader has been notified that the commit is complete, commands are sent to the state machine runtime, where the command is deserialized and executed, or applied; applying the commands involves another disk write (KV-Write). While not necessary for correctness, many systems wait until the apply phase is complete before responding to the client to ensure read-after-write consistency. Thus, from the perspective of the client, the end-to-end latency of a request includes communication time and execution of all phases of the consensus protocol, including the apply phase. Without further optimizations [19, 40], clients typically wait for two disk write operations.

![](images/850ed9ea851b1b11e971ed785e8d8b148a30a02262518dc322122e7944c5711f.jpg)  
Figure 2: Data in a distributed key-value store is processed in multiple runtimes and storage layers. Committed commands are sent asynchronously via a message channel to the state machine runtime where they are applied.

Figure 2 focuses on the separate layers and runtimes within a single node of the distributed storage system. The consensus runtime is responsible for appending commands to a persistent consensus log; operations in the log are tracked via index as either proposed, committed, or applied (e.g., the Put of value v to key k has been applied, but the Put of value x to key k<sub>3</sub> has only been committed). The state machine runtime is responsible for applying committed commands within the local storage layer (e.g., the values for keys $k _ { 1 }$ and $k _ { 2 }$ are appropriately updated). In the figure, data v and w are duplicated on disk and appear in each layer.

Table 1 shows the distinct layers used by many state-of-theart distributed storage systems [12, 18, 25, 31, 59] to isolate consensus and storage data. While these systems use a variety of consensus protocols and messaging protocols, each system uses either two separate storage libraries or two distinct instances of the same library for the consensus log versus storage. These libraries are either standalone key-value storage systems like RocksDB, Pebble and BoltDB, or structured file formats that store key-value mappings like Tablets and SSTables.

We describe the consensus and storage layers in more detail.

## 2.1 Consensus Layer

Consensus systems such as Raft [44] and Paxos [32] maintain a persistent consensus log on disk, prioritizing data safety and availability over speed [2]. After receiving a command, nodes write it to the consensus log and vote over a series of terms until a quorum is reached. If a quorum is found, the command is considered committed and nodes must apply the command to the underlying state machine. Commands are linearizable [24], meaning concurrent updates are serialized as each achieves consensus. Linearizable semantics on a distributed key-value store make it an attractive platform on which to build more complex transactional storage systems [4, 47, 59].

Commands must be persisted before a node may vote on them. For persistence, some systems use their own log implementation (e.g., etcd), but many systems store the consensus log in a key-value store (e.g., TiKV, Cockroach). In these latter systems, keys correspond to the position of the command in the log (i.e., its index number), and the values are the commands. The keys in the consensus log are used internally and not exposed to clients.

<table><tr><td>System</td><td>Consensus</td><td>C-Log / Storage</td><td>Message</td></tr><tr><td>TiKV</td><td>Raft</td><td>RocksDB/RocksDB</td><td>Protobuf</td></tr><tr><td>Cockroach</td><td>Raft</td><td>Pebble/Pebble</td><td>Protobuf</td></tr><tr><td>etcd</td><td>Raft</td><td>CLog/BoltDB</td><td>Protobuf</td></tr><tr><td>Spanner</td><td>Paxos</td><td>Tablet/Tablet</td><td>Protobuf*</td></tr><tr><td>Cassandra</td><td>Gossip</td><td>CommitLog/SSTable</td><td>Custom</td></tr></table>

Table 1: Consensus, storage and message serialization methods used in distributed storage systems.

## 2.2 Storage Layer

The storage layer of the system is the materialized view of the state machine. All of the systems in Table 1 use key-value stores to organize data in their storage layer. Cassandra and Spanner manage key-value pairs in structured files like SSTables and tablets, while TiKV, CockroachDB, and etcd use a self-contained key-value store (i.e., LSM trees RocksDB and Pebble, or B-tree BoltDB). For the rest of this paper, we focus on Log-Structured Merge trees (RocksDB), which are popular choices for node-local storage in distributed storage systems [1, 15, 37]

RocksDB: During a key-value write to RocksDB, the data is written to an on-disk write-ahead log (WAL) [39] and inserted into an in-memory skiplist, known as a memtable. Once the memtable reaches a threshold size, it is made immutable and flushed to disk as a sorted-string table (SSTable). SSTables store the persistent data in the LSM tree in successively larger levels. Flushed memtables make up the highest and smallest level of the LSM tree (level 0). In case of a crash or power outage in which unflushed data is still in memory, RocksDB uses its WAL for data recovery. Writes to the WAL, while needed to protect against data loss, limit the throughput of the system because writing to disk is much slower than memory.

Writes to the WAL and level 0 of the LSM tree form the foreground write path of RocksDB. Every key-value pair must be written twice – once immediately to the WAL, and once more when the memtable is flushed. When a level reaches a size threshold, RocksDB asynchronously runs a compaction routine which consolidates data in one level into larger SSTables stored in the next level, gradually pushing old data further into the tree and deleting stale data. Compactions form the background write path and contribute to total write amplification, but are scheduled internally by RocksDB, not as an immediate response to a key being inserted into the system.

When reading a key, RocksDB searches the entire tree, starting with the memtable and progressing from higher to lower levels on disk. Overwritten keys appear higher in the tree, but the old values are not removed until compaction. By reading from higher levels of storage first, reads are guaranteed to return the most recent version of a key.

## 2.3 Deduplicating Consensus and Storage

Distributed storage systems thus write similar, but not identical, data to both the consensus layer and the storage layer within each node. This double writing has two problems. First, writing data to disk twice results in significant write amplification, requiring more local storage capacity and consuming more local disk bandwidth. Second, as shown in Figure 1, writing data twice harms the request end-to-end latency observed by clients, two synchronous writes (consensus log, WAL) occur on the critical path.

Existing generic deduplication methods are not well-suited to deduplicating cross-layer data within a distributed storage system. Offline deduplication, while effective for reducing space consumption, does not reduce foreground write activity; for this reason, offline deduplication is more suitable for archival and backup systems. Online filesystem deduplication [16, 56], in which deduplication occurs on the critical write path, unacceptably lengthens end-to-end write latency, particularly for synchronous writes [66]; these techniques incur high computational cost to identify duplicate blocks via block fingerprinting and significant memory overhead to maintain the fingerprint index.

Previous application-level optimizations have focused on eliminating extra copies from the data path. PASV [26] identifies double writing within MyRocks, a MySQL database built on top ofRocksDB, between the database binlog and RocksDB write-ahead log. While removing a write-ahead log eliminates one unnecessary write in the system, it does not remove the data duplication problem across different layers. An implementation goal of the SMARTER [9] Paxos-driven storage system was to minimize the number of critical path writes; the authors observe that a single critical path write would be possible using log-structured storage, but they did not explore this solution.

## 3 Deduplicating Cross-layer Data

In this section, we describe our approach for eliminating crosslayer data duplication with XLL. We discuss our design goals and examine three approaches for data organization in TiKV, a representative production-level distributed key-value store. Finally, we describe three important challenges for deduplication and our novel solutions for addressing each of them.

## 3.1 Design goals

Our cross-layer deduplication system for replicated consensus storage systems has the following goals.

1. Transparent to clients. The use of deduplication should not change client-facing interfaces, including the crash-recovery or data consistency semantics of the service. While it is acceptable to change some internal system interfaces to enable deduplication, these changes should not preclude other system-specific optimizations (e.g., operation batching and application-native serialized data formats).

2. Minimal disk usage. Performing fewer writes is beneficial for both saving disk capacity and improving throughput. We note that cross-layer duplication is only one source of write amplification: our approach should combine well with other techniques for removing redundant writes of data within each layer, such as removing write-ahead logs.

![](images/ba99603345f611c82685f435a1595e84f5bffd50ce30b80df73b8a89de4b0c58.jpg)  
Figure 3: Each figure shows Raft and State Machine (SM) runtimes and associated storage on a single node. (1) uses separate LSM trees for Raft and KV storage. (2) stores values in logs external to each LSM tree. (3) is a layer-deduplicated system using XLL as a single external log. The two LSM trees in (3) contain references to data in XLL – \* denotes byte-offset within log.

3. Performance. To fully realize performance benefits, the system should avoid extra computation on critical read and write paths; our approach should not require extra work to identify duplicate data in the write path or to deserialize data in the read path.

## 3.2 Consensus and Storage in TiKV

In this paper, we use TiKV, a production-quality distributed key-value store, as our representative storage system. Figure 3 shows how TiKV can be progressively restructured so that its two LSM trees can efficiently refer to deduplicated data.

Figure 3 part (1) describes the original version of TiKV. TiKV uses Raft [44] as its consensus layer and persists Raft and State Machine data in two separate LSM trees (marked as Raft-LSM and KV-LSM). Each layer (Raft and State Machine) is a separate runtime within TiKV, implemented internally as an asynchronous event loop. Steps 1 - 6 describe the flow of data through each runtime in the system, while steps A - D are internal steps within each LSM tree.

When a client request 1 arrives in the Raft layer, it is serialized 2 to a protocol buffer and written to Raft-LSM 3 ; its log index (ENTRY in the figure) is used as its key. Asynchronously, after the command is committed, the Raft loop sends a message to the state machine loop via a channel. The state machine runtime deserializes and parses the command 4 , executes it (i.e. writes to KV-LSM) 5 and sends an acknowledgment to the client 6 .

Internally to each LSM tree, data is written in the foreground to both the write-ahead log (WAL) and in-memory memtable (steps A and B ). As memtables become full, they are converted to immutable memtables C and written to disk as SSTables D . Serialized Raft commands are written to Raft-LSM in step 3 using their Raft entry number as a key. During step 5 , when the command is applied by the state machine event loop, v is written to KV-LSM using the key k from the command. Thus, in the original version of TiKV, the value payload is duplicated across both layers and ultimately written to disk four times – twice to the two WALs, and twice more to SSTables in each LSM tree.

In Figure 3 part (2), we consider an intermediate version of the system that separates keys and values in each LSM tree and eliminates the WALs. This version of the system is akin to running TiKV on a key-value store like Wisckey [34] or Titan [62]. When used within TiKV, the runtime steps 1 - 6 are the same, so we omit them for brevity. The main difference is that, for each LSM tree, step A writes the data to an external log rather than the WAL; the memtable is then modified to contain a reference to the location of the data in the log in step B , e.g. \*E and \*k. Steps C - D are the same. Key and value separation has many performance benefits including reducing the size of the LSM tree, improving write performance, lowering compaction overhead and write amplification, and improving read performance due to better caching of the tree [34]; however, key-value separation does not resolve the cross-layer duplication issue.

Figure 3 part (3) shows a new optimized system with crosslayer deduplication, where the on-disk logs from part (2) are merged into a single cross-layer log, XLL. While the execution steps for the Raft runtime are the same, the state machine runtime must now know the location of the written data in XLL after step 3A . After step 3 , we add 3\* , in which the Raft loop writes the location of data, \*E, to an in-memory hashmap called the KeyManager; every key in the Raft command is mapped to \*E in the KeyManager. Prior to writing each key to KV-LSM in step 5 , the state machine runtime fetches \*E from the KeyManager 4\* , and calculates a new location, \*v, the byte-offset of value v within XLL. Note that there is no step 5A . The SM loop writes a locator to KV-LSM which holds the location and size of v, sufficient information to read v from XLL. There is no additional log write step 5A . The remaining steps are identical to the earlier systems. Thus, the data is written only a single time to XLL, which is then referenced by both LSM trees.

![](images/a6608cbfb47a9c5c76ffb5b063fdff626e0fd3ced66603f201d10fe144eac8ee.jpg)  
Figure 4: A detailed two-entry segment of the XLL log. On-disk metadata is shown in gray. Values referenced from either LSM tree are shown in white. σ(x) refers to the offset ofx, while ℓ(x) refers to the length ofx. The tables show the contents of each LSM tree given the state of the log.

## 3.3 Challenges

There are three fundamental challenges that must be solved to design a system that leverages a cross-layer log. Each of these challenges presents an opportunity to design an efficient mechanisms for writes, reads, and crash consistency, respectively.

1. Cross-layer data referencing. References of data (such as \*E) must be shared with each layer of the system.

2. Targeted reads. Locations such as \*v should be known without extra deserialization overhead on the write path.

3. Efficient crash consistency. Data stored in KV-LSM is memory-durable between memtable flushes. A recovery protocol which does not depend on additional write-ahead logging is necessary to recover data in KV-LSM.

## 3.4 Solutions

We describe three techniques for handling these challenges efficiently: coordination-free write sharing, compiler-assisted targeted reads, and consensus-directed crash recovery.

## 3.4.1 Coordination-free write sharing

Writes to the cross-layer log must be ordered, and each TiKV runtime must be able to determine the location of data within the log. In layered storage systems like TiKV, data accesses follow a temporal flow: the Raft runtime writes to the cross-layer log, and the state-machine runtime later references those writes. To efficiently share write locations and avoid contention, we introduce nameless appends, an extension of nameless writes [67].

In a nameless write, clients submit write requests, and the storage device or library returns the location of the data after it has been written. The cross-layer log supports nameless appends, maintaining a small amount of internal state to track the head of the log. Given the temporal flow between Raft and the state machine, nameless appends provide a natural mechanism for coordination-free sharing. Once the Raft layer publishes the data location in the KeyManager, no additional coordination is needed to reserve space in the log, nor must the Raft layer maintain sequencing state for log writes.

The application manages log offsets of serialized Raft entries in the KeyManager hashmap. As Raft entries are written to Raft-LSM and the cross-layer log, each key in the Raft entry is mapped to the log offset of the entry in KeyManager. Entries may have more than one command. Later, when the commands are applied, the offset for the entry holding the key is retrieved from the KeyManager using the command index number to reconstruct the entry key. After all the commands in the entry have been applied, its offset is removed from the hashmap.

## 3.4.2 Compiler-assisted targeted reads

Reads (i.e., Gets) must be serviced quickly within the key-value store. TiKV provides strong consistency via leader read [61] on keys written with Raft; however, this means keyvalue data is buried within serialized Raft entries in XLL. We introduce a new technique called compiler-assisted targeted reads to support targeted access within serialized Protobufs.

To illustrate the additional complexity of accessing data in the log, Figure 4 shows a segment of XLL in detail: the log segment has two serialized Raft entries, RAFT<sub>0</sub> and RAFT . Raft entries are written to the log with XLL metadata describing the key size, value size, and LSM column ID. The top portion of the figure shows the contents of RAFT<sub>0</sub>, a Raft entry containing multiple Put operations along with their keys and values. Raft entry metadata has been simplified and serialization headers (for example, variable-width integers denoting serialized field length) have been omitted for clarity.

Consider the steps for reading v from RAFT . Serialized formats like Protobuf do not support random reads because string and byte fields (along with the integers encoding their length) are variably sized. Thus, Protobufs traditionally require full deserialization before data can be read. Naively, reading v<sub>1</sub> requires reading RAFT<sub>0</sub> fully, deserializing the entire Protobuf, and extracting v<sub>1</sub> from within. Unfortunately, this results in extra computation overheads for reads that are not present in layer-duplicated systems that store values separately from the consensus log.

Compiler-assisted targeted reads enable targeted access within serialized Protobufs. The Protobuf compiler generates serialization and deserialization code for Protobuf messages defined in a .proto file. It also generates a language-native structure with fields corresponding to the fields in the Protobuf definition, and accessor and modifier methods to access fields in the struct. When a Protobuf is deserialized, a new structure is allocated in memory, its data fields are populated with deserialized data, and accessor methods may be used to access its data. Our modifications to the Rust-Protobuf compiler generate an additional offset (or vector of offsets for repeated fields) data member to track the byte-offset of each string and byte field in the protobuf during the deserialization process. We access this new data member with a generated get\_FIELD\_offset() method for each string and byte field in the Protobuf.

![](images/407ae5c7d0a2dcf8089fb59ae2511c4a9646d12de291491aedcc90294c932599.jpg)  
Figure 5: Recovery procedure. Phase 1 of recovery loads persisted Raft log entries back into Raft-LSM. Phase $\textcircled{2}$ loads memory-durable key-value pairs into KV-LSM.

Raft entries are deserialized within the State Machine runtime as part of command execution. Without performing an additional deserialization, we use the offsets of data fields within the Raft entry to infer the byte offsets for each value within the cross-layer log. For example, the location of $\nu _ { 1 }$ or $\sigma ( \nu _ { 1 } )$ in Figure 4 is σ(RAFT<sub>0</sub>) plus the byte offset of v within RAFT , which can be found with the generated method get\_v1\_offset. When writing $k _ { 1 }$ to KV-LSM, we set its value to a locator, a 16-byte concatenation of the corresponding value’s offset and length in the log, shown in the figure as $\sigma ( \nu _ { 1 } )$ and $\ell ( \nu _ { 1 } )$ (the length is trivially known at write-time). On reads, the locator is retrieved from the LSM tree and used to read the value directly from the log.

## 3.4.3 Consensus-directed crash recovery

Deduplicating data across the Raft and storage layers must not harm data durability or crash consistency. For Raft consensus to operate correctly, nodes must not be able to vote multiple times in the same term and must not lose entries that have been committed; this requires that each node must persist its current term, vote, and log entries [43]; TiKV with XLL provides identical durability guarantees. After any crash, our system recovers successfully regardless of whether a particular Raft entry was applied or whether the applied data in the storage layer is disk durable; this guarantee is achieved with two-phase consensus-directed crash recovery that successively restores data to each LSM tree.

We consider the durability and data safety properties for data stored within XLL. Raft consensus operates correctly as long as earlier entries in its log are persisted correctly, given that a later entry is successfully committed. To guarantee this, each

Raft entry is appended to XLL and fsync is called prior to it being inserted in the Raft LSM tree. If a crash occurs between the write and fsync and only some entries are persisted, the system relies on the local file system property of prefix consistency, which ensures that there are no invalid (partial or corrupted) Raft entries before persistent valid entries; prefix consistency is provided by many modern filesystems [48], including ext4 in ordered mode. Checksums can trivially be added to guarantee data integrity of entries following the valid prefix, but this is not needed for correctness.

Following the initial write of a Raft entry, the data in the entry can always be recovered. Figure 5 illustrates consensus-directed crash recovery when some data is only memory durable in each LSM tree. The figure shows four Raft entries $\mathrm { E } _ { 0 } , . . . , \mathrm { E } _ { 3 } ;$ each entry has been inserted into Raft-LSM, but only $\mathrm { E } _ { 0 }$ and $\mathrm { E } _ { 1 }$ have been flushed to disk. Each Raft entry stores key-value data, which has been applied and stored in KV-LSM. KV-LSM also tracks $I _ { a p p }$ , the last applied index, which is flushed atomically with key-value data; in the figure, in memory $I _ { a p p }$ is set to $\operatorname { E } 3 ,$ , as all entries have been applied, while on disk, there is an older value of $I _ { a p p }$ which is $\mathrm { E } _ { 0 }$

After a crash, the system initiates the two-phase recovery process. Figure 5 illustrates these steps for a system with some state in memory and some persisted to disk; on a crash, in-memory data is lost from each LSM tree. In the first phase, commands from the Raft-LSM are replayed. As an optimization, to avoid replaying the entire log, the offset of the most recently stored log entry is tracked in tail. On reboot, Raft-LSM starts with $\mathrm { E } _ { 0 }$ and $\mathrm { E } _ { 1 }$ , and tail points to the end of $\mathrm { E } _ { 1 }$ . Raft-LSM replays the log starting from $\mathrm { E } _ { 2 }$ and recovers the next two Raft commands. The headers of each entry contain its size and are used to scan the log.

In the second phase, the state of the KV-LSM is restored. The system first reads the key for each entry from Raft-LSM; these keys are then placed within the in-memory hashmap used for writing offsets of data to the KV-LSM tree. Then, commands within entries starting from $\mathrm { E } _ { 1 }$ are re-executed (because the recovered $I _ { a p p }$ is $\mathrm { E } _ { 0 } )$ and $k \nu _ { 1 } , . . . , k \nu _ { 3 }$ are restored to KV-LSM. By flushing $I _ { a p p }$ atomically with the key-value data, Raft entries are only applied once, even following a crash.

## 4 Cross-Layer Log (XLL)

XLL is a shared library which is designed to be linked with storage applications. We link XLL with TiKV and RocksDB during compilation. At runtime, a single XLL object is instantiated in TiKV and registered with both instances of RocksDB. In this section, we describe the interfaces of XLL as well as several implementation subtleties for integrating XLL with RocksDB.

## 4.1 XLL Interface and Usage

Table 2 shows the raw interface for XLL and RocksDB extensions for XLL. The extensions, which exist side-by-side with the original RocksDB interface, use the raw XLL interface internally. They are not exposed to clients of the storage application. XLL could be integrated into more storage applications either by using the raw interface directly, or by developing new sets of extensions for other storage libraries (e.g., Pebble, MySQL binlog).

XLL Raw API
<table><tr><td rowspan=1 colspan=2>off_t Append(string data)int Get(off_t offset, string* data, size_t len)off_t Head()int Sync()Iter NewIter(), Seek(offset), Next(), Valid()XLL RocksDB Extensions    Usage</td></tr><tr><td rowspan=1 colspan=1>RegisterXLL(w)</td><td rowspan=1 colspan=1>Enable XLL extensions withXLL object w.</td></tr><tr><td rowspan=1 colspan=1>off_t PutExternal(k, v)</td><td rowspan=1 colspan=1>Write v to log, k → (σ(v),l(ν)&gt;in LSM tree. Return σ(v).</td></tr><tr><td rowspan=1 colspan=1>string GetExternal(k)</td><td rowspan=1 colspan=1>Return v stored in XLL.</td></tr><tr><td rowspan=1 colspan=1>DBIterator*XLLDBIterator()</td><td rowspan=1 colspan=1>Return a DB iterator to readvalues from XLL.</td></tr></table>

Table 2: XLL Interface

The XLL raw interface supports nameless appends (Append) and byte-offset reads of arbitrary length (Get). Sync may be called to force log durability after appends. The XLL iterator sequentially scans the log using XLL metadata to advance the iterator. Sequential log scans are used during recovery 3.4.3.

The semantics of PutExternal and GetExternal are the same as Put and Get in RocksDB; they use 16-byte locators (8-byte offset and 8-byte length) stored in the LSM tree to reference data in the XLL log. Like the standard DBIterator, XllDBIterator iterates over keys in the LSM tree using Seek, Next, and Prev, but reads the values from XLL.

## 4.2 Implementation

We implement TiKV-XLL by modifying parts of the original TiKV codebase. An approximation of the effort, measured in LOC changed, is found in Table 3. The modifications to some components, such as Rust-RocksDB and parts of TiKV, were mainly boilerplate to extend the XLL and new RocksDB extension interfaces into the application.

Lastly, we describe three more practical concerns which arose in our integration of XLL with TiKV.

## 4.2.1 Batch Writes and Group Commits

To avoid contention at the head of the XLL log, PutExternal is implemented with careful consideration of RocksDB’s multi-threaded write path. RocksDB internally converts all single-key writes to batch writes. Since writes to XLL return the location of each value written to the LSM tree, batch writes are supported by returning vectors of offsets from RocksDB.

RocksDB, to reduce the number of small synchronous writes to the WAL, uses group commit operations to coalesce multiple writer threads. Waiting writers are added to a waiting list (via lock-free compare and exchange); when a write com pletes, a single writer is selected as group leader which then batches all waiting operations and writes them all to the WAL.

Writes with PutExternal skip the WAL, replacing it with XLL appends, but still use the optimized group commit mechanism in RocksDB. During group commit, XLL log offsets are carefully managed to ensure correctness across writing threads. First, for each write batch, we build an XLL segment (e.g., Figure 4) and track the offset of each value in the segment. While building the XLL segment, we create a new write batch of keys and XLL locators, which is written to the LSM-tree. Second, because writes from multiple threads are batched non-deterministically, we maintain per-thread state for XLL offsets, which is later returned to the caller. Without per-thread state, write operations may return empty vectors if their operations are executed by a different thread.

<table><tr><td>Component</td><td>LOC</td></tr><tr><td>TiKV (§3)</td><td>1896</td></tr><tr><td>RocksDB (§4.2) Rust-RocksDB</td><td>1073 1104</td></tr><tr><td>Rust-Protobuf Compiler (§3.4.2)</td><td>137</td></tr><tr><td>XLL (§4)</td><td>537</td></tr></table>

Table 3: LOC Added/Modified per Component

## 4.2.2 Range Scans

RocksDB provides an iterator to perform sequential scans in the LSM tree. Traditional LSM trees store values alongside keys, making this iterator very efficient. XllDBIterator returns values from XLL, requiring an additional read from the log. Since keys and values are not stored together in XLL, this is effectively an extra random read; while random reads have prohibitive cost on spinning disk hard drives, SSDs have good random read performance and internal parallelism. Prior work on key-value separation [34] implements multi-threaded prefetch for range scans; this could also be applied to our work.

## 4.2.3 Garbage Collection

While LSM trees naturally clean deleted and old versions of data with compaction, XLL needs separate garbage collection so that the log does not grow indefinitely. Garbage collection must determine the liveness of data in the log and relocate live data efficiently, without harming crash consistency. Raft implements a simple garbage collection scheme – any Raft entries with an index lower than the last applied index may be truncated from the log. The complication for XLL is that it must additionally check that candidates for GC are not live within the KV-LSM.

Garbage collection in XLL is done with a sequential scan. Each iteration appends a chunk of valid data at the head of the log, truncates the tail using fallocate, deletes unneeded Raft entry keys in Raft-LSM, and updates keys with new references to the log in KV-LSM. To determine whether or not a Raft entry may be garbage collected, the key of the entry is compared to the last persisted applied index. Note that this comparison does not require a separate LSM tree lookup, and is simply an integer comparison with the key stored in XLL. It is crucial to compare against the on-disk applied index, as more recent updates to the applied index are only memory-durable. Garbage collecting those entries would break crash recovery. To guarantee the persistence of the applied index, we flush the

KV-LSM memtables prior to garbage collection.

Raft entries may be garbage collected if they contain no live data referenced in KV-LSM. Data liveness is determined by building a list of all Put keys in the entry. For each key, we query KV-LSM and verify the offset returned by the query matches the position of the associated value in the entry. If the offsets match, the key matches the most recent version of the key in KV-LSM; therefore, the key is live and we append the entry to the head of the log and update the key with the location of relocated value.

In our current implementation of TiKV-XLL, garbage collection simply runs every two seconds in a background thread. Numerous heuristics could be used to reduce this frequency (e.g., wait until the applied index has increased by a minimum amount or until a minimum amount of data has been written to the log). We leave their study for future work.

## 5 Evaluation

We evaluate our deduplicated distributed key-value store, TiKV-XLL, with the following questions in mind:

1. Does TiKV-XLL have lower write amplification than TiKV and other layered storage systems?

2. What impact does XLL have on the end-to-end latency of key-value workloads? How does XLL impact the propose, commit, and apply phases of consensus protocol?

3. Does XLL maintain strong crash consistency semantics?

4. How does the XLL approach compared to applicationagnostic methods for data deduplication?

TiKV, our baseline system, refers to the publicly-available TiKV 5.4. TiKV-XLL is our deduplicated version of TiKV using XLL. Unless otherwise noted, XLL garbage collection is disabled. To isolate the effect of cross-layer data deduplication, we compare against an ablation, TiKV-XLL-SO (Cross-Layer Log Separation Only), that uses two separate instances of XLL, one each for the Raft and storage layers; TiKV-XLL-SO is equivalent to part (2) of Figure 3 and provides the benefits of KV-separation [34, 62]. TiKV-XLL-SO retains the other read and write path optimizations in XLL, including disabling the WAL for both LSM trees, using RocksDB group commit, and reading values directly from the log using locators stored in the LSM tree.

All versions of TiKV range-partition the key space amongst replicas, with each replica acting as a leader for a range-partitioned region; regions are periodically split when they grow too large. For TiKV-XLL and TiKV-XLL-SO, we range partition according to the number of keys in the region rather than size, as LSM tree size is a poor measure of region size when values are stored outside the LSM tree.

Experiments are run on five Cloudlab r6615 nodes with Ubuntu 22.04 unless noted. Each has an AMD 9354P processor with 32 cores, 192GB memory, and two 800GB NVMe SSD hard drives. The nodes are connected by 100Gb ethernet. We use three nodes as a replicated TiKV cluster to ensure data replication and majority quorum for Raft operations. The other two nodes are configured as benchmark clients, and the TiKV placement driver runs on one of the client nodes. All TiKV data, including XLL, is stored in an ext4-formatted partition on the second hard drive.

![](images/4c853ee79ddf06a73198fde9aca4520cf63c8ba51c51761970a80557824e7c02.jpg)  
Figure 6: Total bytes written during small database load. Numbers above each column are the write amplification ratio.

## 5.1 Write Amplification

Our first experiments examine the amount of foreground data written across several distributed key-value stores. Reducing the amount of written data is beneficial not only because it can improve performance, but also helps with device lifetime and filesystem aging [49]. In addition to TiKV and our TiKV variants, we also evaluate CockroachDB and EtcD: CockroachDB and TiKV use two LSM trees to store Raft data and committed key-value data, while Etcd uses a custom log for Raft and a persistent B-tree for key-value data.

Figure 6 compares the foreground requests written to disk on a single node (using strace); the numbers above each bar show the amount of write amplification. We load small databases of 64MB, 128MB, and 256MB using 1KB records to avoid background compaction. All of the systems except TiKV-XLL have cross-layer data duplication, leading to write amplification of at least 2x. Of these, TiKV-XLL-SO and etcd have the lowest write amplification because they do not perform separate write-ahead logging. In contrast, TiKV-XLL has only 1-2% write overhead for each experiment. Compared to TiKV, TiKV-XLL reduces write amplification by 73%.

## 5.2 Latency of Consensus Phases

We next show that TiKV-XLL significantly improves the per-request latency of write operations relative to TiKV. We use detailed per-request measurements on the leader node to show the cumulative distribution of request latency during the propose, commit, and apply phases of the consensus protocol (matching Figure 1). The time to propose and commit a command is the interval between the request arrival at the leader and the commit being complete (i.e., proposal to followers, local log persistence, and notification from the follower nodes). Apply is the time between commitment of the request and successful application of the request to the KV-LSM tree.

The two CDF plots on the left side of Figure 7 show the completion time of each phase for 16KB write requests while loading a 50GB database. TiKV-XLL has dramatically faster phases than TiKV: the latency of propose+commit is lower due largely to key-value separation and the elimination of extra write ahead logging; the apply phase is faster because updates to the KV-LSM can simply refer to the persistent XLL written to the Raft-LSM in the propose+commit phase.

![](images/63964669639931f98718d131a2db164c8d18a4e7cae45fecf8d51c08474fe3b3.jpg)

![](images/e2278d9523f7bf2f215ee3050208f0bed246504f1985544a32f6b3d9b67e2d0e.jpg)  
Time (msec)  
Figure 7: CDF of elapsed time prior to operation commit and apply. The right plot shows a detailed breakdown of TiKV operations during the prepare and commit phases.

![](images/cfb554767dd6a87a2786618b5551a836a59071cc8f12d7aeba56e31657312211.jpg)  
Figure 8: Write operation latency vs. increasing throughput.

![](images/e9aee88915b98e60d2f963cd9cefd2bbf8fc7a1257d3671f8fa875a2190ed3f7.jpg)

The right plot of Figure 7 further breaks down the time per operation. In both systems, the propose phase is dominated by queuing time at the leader and so XLL does not improve latency. The commit phase has two substantial costs: writing to the consensus log on the leader and receiving acknowledgment from a quorum of followers. Although these steps are performed concurrently, in our measurements, acknowledgments were always received after writing to the consensus log; therefore, Commit-disk is the time for the consensus log write, and Commit-followers is the additional time waiting for a quorum. Consensus log writes on both the leader and followers are made faster due to key-value separation, so end-to-end commit time is improved for the median write operation. The apply phase is faster with XLL because updates to the storage layer (KV-LSM) do not write the complete key-value and simply point to the persistent XLL.

## 5.3 YCSB Performance

Figure 9 compares the throughput of TiKV to TiKV-XLL and TiKV-XLL-SO for the YCSB [11] workloads, normalized to TiKV. We use go-ycsb [21] with 64 client threads, which obtained the maximum throughput for each system; memory was restricted to 32GB using cgroups. To ensure data is not read from memory, we load a 100GB dataset and drop the page cache between workloads. To show how deduplication affects performance differently depending on record sizes, we run YCSB with 1KB and 16KB records.

Both systems using key-value separation outperform TiKV for all write-intensive workloads (Load, A, F). TiKV-XLL outperforms TiKV by roughly 2.9x for loading 1KB records and roughly 3.2x for loading 16KB records. While key and value separation in TiKV-XLL-SO provides much of the performance benefit, TiKV-XLL shows an additional performance benefit from its efficient single-write design. This is most apparent in write-intensive workloads with large values, as TiKV-XLL has higher absolute write throughput.

Workload E emphasizes the importance of our iterator for range scans (Section 4.2.2). To evaluate this optimization, we implemented a single-threaded iterator in TiKV-XLL without prefetch. While prior work [34] has investigated multithreaded iterators and prefetching to mitigate the cost of random reads to an external log, we find that a single-threaded iterator outperforms range scans in TiKV. Range scans consist of a seek followed by iteration over sequential keys. Upon further measurement, we find that the performance improvement in YCSB E for TiKV-XLL and TiKV-XLL-SO is due to significantly faster seek operations for the first key in the range.

Write and Read Throughput vs. Latency: Cross-layer deduplication is primarily a write optimization. We find that TiKV-XLL improves write performance while keeping read performance the similar to TiKV-XLL-SO. Figure 8 compares write throughput and latency for TiKV, TiKV-XLL-SO, and TiKV-XLL under a 100% write workload (YCSB LOAD of 50GB). We increase the number of client threads in go-ycsb to vary throughput, and measured the median latency of write operations. TiKV-XLL has higher maximum throughput and lower latency at the same throughput than either TiKV or TiKV-XLL-SO due to reduced I/O.

Figure 10 shows that uniformly random read-only workloads are not impacted by deduplication, as long as the targeted read optimization is used. To demonstrate the importance of targeted reads, we measure TiKV-XLL-SR (Slow Read), which removes this optimization. XLL-SR has poor read scalability because it reads from the log at the granularity of Raft commands, rather than KV data. Not only must Raft commands be deseralized before returning the data, but since multiple KV pairs are batched within a single Raft command, more I/O must be performed to read the data. We find TiKV-XLL-SR reads 7x more data and consumes 36x more CPU time than TiKV-XLL (not shown).

Read Caching: Previous systems with key-value separation reported performance advantages for read-heavy workloads because the resulting LSM tree is smaller, improving its caching [34]. However, in our environment with a fast network and NVMe disk, the read bottleneck of TiKV lies elsewhere – reading from memory is not faster than from NVMe. To demonstrate that key-value separation can help read-heavy workloads when the storage system is slower, Figure 11 shows performance with a slower SATA SSD (using only a single node for simplicity). With an SATA SSD, the performance of TiKV is substantially slower than the the KV-separated systems; we note that TiKV-XLL and TiKV-XLL-SO have identical read paths due to the read optimizations in TiKV-XLL.

![](images/76853cb33e8c02c1d4ce26892e0d717f12fd45ea813c9efe261694f6f81c7d3d.jpg)  
(a) 1KB Records

![](images/7b3307cd0961cd5290cccab5e4b55ca5689d3743a6a2480fab6f667ebf7d8bbc.jpg)  
(b) 16KB Records  
Figure 9: YCSB load and workloads (A: 50% read/50% update, B: 95% read/5% update, C: 100% read, D: 95% read-latest / 5% update, E: 95% range / 5% update, F: 50% read-modify-write / 50% read) normalized to TiKV performance. Numbers above each column show TiKV-XLL KOPS/sec for that workload.

![](images/7a3656e86db622ec6524ad45ffb71d928599f0a55a05c24faabdffbf60517b27.jpg)  
Throughput (MB/Sec)

![](images/c76f7c5af91951a60f06b265858a3bd26de9f3ad91fbb938d49bda05e5a9ac78.jpg)  
Throughput (MB/Sec)

Figure 10: Read throughput in fast distributed configuration (100Gb network, NVMe SSD).  
![](images/6efdf3e81248ff7a7fe8b86300769015f73a5aad3eeab38ee47fad6335373f0d.jpg)

![](images/f612ae4bb1121a00ddf4405ab3171a1b88036b579181ea8b1bfbf1091405e478.jpg)  
Throughput (MB/Sec)  
Throughput (MB/Sec)  
Figure 11: Read throughput on a single node with slower disk.

Finally, to better understand the write optimizations in

<table><tr><td>Failpoint</td><td>TiKV</td><td>TiKV-XLL</td></tr><tr><td>Before Raft Append</td><td>√10/10</td><td>√10/10</td></tr><tr><td>During Raft Append</td><td>√10/10</td><td>√10/10</td></tr><tr><td>After Raft Append</td><td> $\checkmark + 1 0 / 1 0$ </td><td> $\surd + 1 0 / 1 0$ </td></tr><tr><td>Before Apply</td><td> $\checkmark + 1 0 / 1 0$ </td><td> $\surd + 1 0 / 1 0$ </td></tr><tr><td>Before Callback</td><td> $\checkmark + 1 0 / 1 0$ </td><td> $\surd + 1 0 / 1 0$ </td></tr><tr><td>After Apply</td><td> $\checkmark + 1 0 / 1 0$ </td><td> $\surd + 1 0 / 1 0$ </td></tr></table>

Table 4: Table of injected crashpoints within TiKV. Checkmarks denote successful read-back of original 100K keys. Plus denotes the same for all additional keys written.

TiKV-XLL, we compare TiKV-XLL and TiKV-XLL-SO in mixed workloads with varying proportions of uniformly random writes and reads on a 50GB database. Figure 12 shows that write throughput is significantly better for XLL and read throughput is slight better. Specifically, as the proportion of writes increases, TiKV-XLL has better throughput relative to TiKV-XLL-SO. Because our workload enforces a strict proportion of reads and updates, reducing write bottlenecks in TiKV-XLL also leads to higher read throughput.

## 5.4 Crash Consistency

To evaluate crash consistency, we show that TiKV-XLL matches TiKV’s data recovery for crashes that occur across the write path. Table 4 summarizes the results for injected failures that occur any time between when a client request is written in a Raft entry to its being stored in the storage layer. As desired, commands successfully appended to the Raft log are recoverable in any subsequent failure state.

The original TiKV protocol is as follows. Write requests are durable once appended to the Raft log. Once a quorum of nodes in the Raft group have voted for the entry, it is considered committed. Committed entries are applied to the storage layer. TiKV returns write success to the client only after the entry has been applied to the storage layer, which is relatively conservative since committed entries in Raft are tolerant to node failures. Since any entry that was appended to the leader’s WAL is durable, it can be successfully applied upon system recovery following a crash. TiKV re-applies the entry on reboot even if the system failed before returning to the client.

![](images/53c1b975f42e98648781e83b77f78e4826b471c7ec75821186b8afebeb866978.jpg)  
Write Proportion %

![](images/28e4498cfa1f25e9a933369a84f1c7448cb3b64fb951bc59943a2b23e188c18d.jpg)  
Write Proportion %  
Figure 12: Mixed 16KB update and read workload.

To evaluate crash consistency, we consider two parts of the write path: first, the write to Raft and second, the write to the storage layer. The former is when the entry becomes durable within the system, and the latter is when the write is exposed to clients of the system. The first three failure points in Table 4 occur during the Raft runtime: Before Raft append is before any data is written to eitherLSM tree; During Raft append is between the small write of configuration state to the key-value LSM tree and the entry write to the Raft LSM tree; After Raft append is after the entry has been logged, but before the execution process has started. The final three failpoints in Table 4 take place during the state machine runtime: Before Apply occurs after a command is committed, but before it is applied to storage; Before Callback occurs after the write is applied to the storage layer, but before success has been returned to the client; After Apply occurs after the write operation is applied and the client is notified. Because XLL removes the WAL from the storage layer instance of RocksDB, applied writes are only memory-durable until the memtable is flushed. By crashing the system immediately after write commands are applied, we rely on Raft to replay committed writes from the log.

We trigger each of the six failpoints multiple times in TiKV and TiKV-XLL. For each failpoint, we load 100K keys, restart the system, and then load an additional randomly-chosen number of keys between 10–60K, at which point a failure is induced. Following the failure, we reboot the system and read back all the keys. We repeat each test 10 times with different numbers of keys for each failpoint.

As summarized in Table 4, TiKV and TiKV-XLL both successfully read back all keys for all failure points after the entry is appended to the Raft log. Before and during the Raft append operations, the new keys may or may not have been added; we verify that the initial 100K keys have not been corrupted and that keys added later are not visible if earlier ones are not. Thus, for this workload, TiKV-XLL achieves the same crash-consistency guarantees as TiKV by recovering data from the Raft log.

## 5.5 Garbage Collection

To determine the maximum performance impact of the XLL garbage collector, we use a write-only workload. We compare the performance of TiKV-XLL and TiKV-XLL-GC using YCSB LOAD (100% write) with 16KB records, which achieved maximum write throughput in previous experiments. During the experiment, the garbage collector runs every two seconds (the TiKV default); we find that adjusting this interval between 1-5 secs has little impact on performance. We simulate garbage collection of different percentages of live data between 0 (all data is invalid and not appended to log) and 1 (all data is valid and appended) by generating a random number for each garbage-collected value; we refer to this as the garbage collection hit rate.

![](images/1409da117f8bc0645872a9d4d3131582cb09623c87ab7da672f16de196e6e27d.jpg)  
Figure 13: Evaluation of XLL-GC. Write-only workload.

Figure 13 shows the impact of garbage collection on foreground write throughput; we find that write latency remained the same even with the garbage collector. As expected, throughput depends on the percentage of live data, or the hit rate: when there is no live data, there is no performance impact. When there is live data, writes by the garbage collector to append that valid data do impact throughput as they must lock the head of the log. However, even in the extreme case of garbage collection hit rates of 100%, the write throughput of XLL-GC is well above TiKV.

## 5.6 Comparison with Generic Deduplication

Finally, we investigate generic approaches to deduplication. Across Figures 14 to 16, we quantify the per-write overhead for different chunking methods commonly used in on-line deduplication filesystems, show that even small amounts of overhead have a significant impact on user end-to-end latency. Moreover, these approaches do not identify duplicate data as well as XLL.

To quantify the per-write overheads of on-line deduplication methods, we developed a FUSE [63] filesystem, LPFS (Low Persistence File System). LPFS absorbs application writes in memory, performs one of several chunking algorithms, and writes the chunk to LevelDB using its hash as the key. We evaluate three different chunking algorithms: fixed size static chunks; Rabin chunks using fingerprinting [41] to identify boundaries and produce variable-sized chunks around a target size (1KB, 2KB, or 4KB); and AppHint chunks, in which LPFS scans for START..END markers around data payloads.

Our workloads are modeled on the data written by TiKV. We run two instances of LevelDB on LPFS and insert 10-byte keys and 4KB values (32MB) to each instance; the records across the two similar: the values written to the second instance are a concatenation of the key and original 4KB of data. This is a similar write pattern to TiKV and other layered distributed key-value stores, since duplicate data is unaligned across LSM trees.

![](images/d25253e9bc0fcab869f3d609b1a65b20378f6db1e1926e997206e441914a46a0.jpg)  
Figure 14: Deduplication costs

![](images/755252b00df017c0a7f747d0a40b54928b83263916d15276edf32c950a81841b.jpg)  
Figure 15: Write latency + synthetic delay

![](images/36688a78730f6812055bac18339b0170261cc203b9aca2d836dd80c8ba7efd57.jpg)  
Generic Dedup Techniques  
Figure 16: Dedup write amplification

In Figure 14, we show the cost of each step of deduplication in LPFS. Each write operation is split into five steps: blk-id divides the written data into chunks; blk-hash computes a hash for its identifier; member determines if the chunk is a duplicate of one already in the system; meta-wr updates metadata structures on disk; finally, store-wr persistently writes the chunk. For identifying blocks, static chunking spends nearly zero time because it only computes a modulo function; however, application hinting is slow because it must scan all input data for substring matching, and Rabin fingerprinting must compute a rolling hash. Overall, each chunking approach adds between 80 (hinting) and 150 (Rabin-1KB) µsec to each write operation.

Figure 15 shows that even a 10 µsec per-write delay increases end-to-end latency for clients in TiKV by 500 µsec. In these experiments, we add a simple synthetic computational delay to the write path of TiKV, as shown along the x-axis. Realistic delays closer to 100 µsec increase client latency by 1.3 ms.

The amount of identified duplicated data for each approach is shown in Figure 16. Static chunking does not effectively find duplicate data across LSM trees since the duplicates are shifted by headers and other metadata. Rabin fingerprinting finds more duplication as the chunk size is decreased, but smaller chunks increase its computational cost. Application hinting is effective, but requires app-specific knowledge of data formats and adds nearly 80 µsec to the critical path of each write. In summary, no generic strategy finds duplicates as well as XLL, and XLL has none of the extra costs associated with generic deduplication.

## 6 Related Work

Separating keys and values in LSM trees has been shown to reduce write amplification and improve read and write performance [34]. Other prior work has used LSM trees as an index for accessing larger objects, for example by storing file system metadata within the LSM tree [1, 51]. Our approach to sharing objects between two LSM trees is novel, as far as we know.

Deduplication is often used for backup and archival systems. Venti [50] identifies duplicate blocks by their hash and stores them in an append-only log. SnapMirror [46] reduces system write latency and bandwidth utilization by mirroring data on the backup server asynchronously. The Data Domain deduplicating filesystem [70] improves write bandwidth by optimizing the index of block hashes, avoiding extra disk lookups in a cache which does not fit in memory. LBFS [41] identifies duplicate blocks using Rabin fingerprinting.

Primary deduplication identifies duplicates in the critical write path, incurring extra I/O and latency [56]. This can occur within the filesystem [10, 52, 66], or on a block device [69]. Deduplication at the filesystem level may be done at block-level or whole-file granularity. Block-level deduplication generally results in a better deduplication ratio [38], but can increase fragmentation on disk [71].

Double logging has been shown to have adverse effects on system performance. Log-on-log andjournal-on-journal writes result in garbage collection overhead [65], increased write amplification [28], and extraneous synchronous writes [29]. At the device level, new interfaces [8] have been designed to avoid these resultant behaviors. XLL helps eliminate the double-write problem [26] common to log-on-log systems.

Distributed shared-log systems like Corfu [6] and LazyLog [35] provide a linearizable and fault tolerant log abstraction. These systems achieve linearizable consistency by eagerly ordering appends via sequencing [6,14] or late binding of entries to log positions [35]. Since writes to XLL are orchestrated within the same local process, XLL uses lightweight nameless appends rather than sequencers. Data written to XLL is already fault-tolerant per the distributed consensus protocol.

## 7 Conclusion

Modular design, in which large-scale systems are built with separate subsystems for data management, can result in multiple persistent writes of data payloads. We term this problem cross-layer data duplication. Our approach to application-level data dededuplication uses a single instance of an append-only log, XLL. We implement XLL and integrate it with TiKV, a production-quality distributed key-value store. By managing references ofdata in the log, we develop techniques for efficient read-back of values from the log and strong crash consistency semantics, while eliminating redundant write-ahead logging. Our evaluation demonstrates that deduplicating the data path within the application carries numerous benefits, including higher overall write throughput and lower write amplification.

## 8 Acknowledgement

We thank our shepherd, Ji-Yong Shin, and the anonymous reviewers for their feedback. This work was supported by NSF grant CNS-2402859. Any opinions, findings, conclusions, or recommendations expressed do not necessarily reflect the views of the NSF.

## References

[1] Abutalib Aghayev, Sage Weil, Michael Kuchnik, Mark Nelson, Gregory R. Ganger, and George Amvrosiadis. File systems unfit as distributed storage backends: Lessons from 10 years ofCeph evolution. In Proceedings ofthe 27th ACM Symposium on Operating Systems Principles, SOSP ’19, pages 353–369, New York, NY, USA, October 2019. Association for Computing Machinery.

[2] Ramnatthan Alagappan, Aishwarya Ganesan, Jing Liu, Andrea Arpaci-Dusseau, and Remzi Arpaci-Dusseau. Fault-Tolerance, Fast and Slow: Exploiting Failure Asynchrony in Distributed Systems. In 13th USENIX Symposium on Operating Systems Design and Implementation (OSDI 18), pages 390–408, 2018.

[3] RocksDB Authors. Rocksdb | a persistent key-value store. http://rocksdb.org/.

[4] David F. Bacon, Nathan Bales, Nico Bruno, Brian F. Cooper, Adam Dickinson, Andrew Fikes, Campbell Fraser, Andrey Gubarev, Milind Joshi, Eugene Kogan, Alexander Lloyd, Sergey Melnik, Rajesh Rao, David Shue, Christopher Taylor, Marcel van der Holst, and Dale Woodford. Spanner: Becoming a SQL System. In Proceedings ofthe 2017ACM International Conference on Management of Data, SIGMOD ’17, pages 331–343, New York, NY, USA, May 2017. Association for Computing Machinery.

[5] BadgerDB authors. Badgerdb. https://github.com/hypermodeinc/badger, 2024.

[6] Mahesh Balakrishnan, Dahlia Malkhi, Vijayan Prabhakaran, Ted Wobbler, Michael Wei, and John D Davis. {CORFU}: A shared log design for flash clusters. In 9th USENIX Symposium on Networked Systems Design and Implementation (NSDI 12), pages 1–14, 2012.

[7] Vinay Banakar, Kan Wu, Yuvraj Patel, Kimberly Keeton, Andrea C. Arpaci-Dusseau, and Remzi H. Arpaci-Dusseau. Wiscsort: External sorting for byte-addressable storage. Proc. VLDB Endow., 16(9):2103–2116, May 2023.

[8] Matias Bjørling, Abutalib Aghayev, Hans Holmberg, Aravind Ramesh, Damien Le Moal, Gregory R. Ganger, and George Amvrosiadis. ZNS: Avoiding the Block Interface Tax for Flash-based SSDs. In 2021 USENIX Annual Technical Conference (USENIX ATC 21), pages 689–703, 2021.

[9] William J. Bolosky, Dexter Bradshaw, Randolph B. Haagens, Norbert P. Kusters, and Peng Li. Paxos replicated state machines as the basis of a {High-Performance} data store. In 8th USENIX Symposium on Networked Systems Design and Implementation (NSDI 11), 2011.

[10] Jeff Bonwick, Matt Ahrens, Val Henson, Mark Maybee, and Mark Shellenbaum. The zettabyte file system. In Proc. of the 2nd Usenix Conference on File and Storage Technologies, volume 215, 2003.

[11] Brian F. Cooper, Adam Silberstein, Erwin Tam, Raghu Ramakrishnan, and Russell Sears. Benchmarking cloud serving systems with YCSB. In Proceedings of the 1st ACM Symposium on Cloud Computing, SoCC ’10, pages 143–154, New York, NY, USA, June 2010. Association for Computing Machinery.

[12] James C. Corbett, Jeffrey Dean, Michael Epstein, Andrew Fikes, Christopher Frost, J. J. Furman, Sanjay Ghemawat, Andrey Gubarev, Christopher Heiser, Peter Hochschild, Wilson Hsieh, Sebastian Kanthak, Eugene Kogan, Hongyi Li, Alexander Lloyd, Sergey Melnik, David Mwaura, David Nagle, Sean Quinlan, Rajesh Rao, Lindsay Rolig, Yasushi Saito, Michal Szymaniak, Christopher Taylor, Ruth Wang, and Dale Woodford. Spanner: Google’s Globally Distributed Database. ACM Trans. Comput. Syst., 31(3):8:1–8:22, August 2013.

[13] Edsger W. Dijkstra. The humble programmer. Commun. ACM, 15(10):859–866, October 1972.

[14] Cong Ding, David Chu, Evan Zhao, Xiang Li, Lorenzo Alvisi, and Robbert Van Renesse. Scalog: Seamless reconfiguration and total order in a scalable shared log. In 17th USENIX Symposium on Networked Systems Design and Implementation (NSDI 20), pages 325–338, 2020.

[15] Siying Dong, Andrew Kryczka, Yanqin Jin, and Michael Stumm. RocksDB: Evolution of Development Priorities in a Key-value Store Serving Large-scale Applications. ACM Trans. Storage, 17(4):26:1–26:32, October 2021.

[16] Ahmed El-Shimi, Ran Kalach, Ankit Kumar, Adi Ottean, Jin Li, and Sudipta Sengupta. Primary Data Deduplication—Large Scale Study and System Design. In 2012 USENIXAnnual Technical Conference (USENIX ATC 12), pages 285–296, 2012.

[17] Elmootazbellah Nabil Elnozahy, Lorenzo Alvisi, Yi-Min Wang, and David B Johnson. A survey of rollback-recovery protocols in message-passing systems. ACM Computing Surveys (CSUR), 34(3):375–408, 2002.

[18] etcd authors. etcd. https://etcd.io/.

[19] Aishwarya Ganesan, Ramnatthan Alagappan, Andrea C Arpaci-Dusseau, and Remzi H Arpaci-Dusseau. Exploiting nil-externality for fast replicated storage. In Proceedings ofthe ACM SIGOPS 28th Symposium on Operating Systems Principles, pages 440–456, 2021.

[20] Sanjay Ghemawat, Howard Gobioff, and Shun-Tak Leung. The Google File System. In Symposium on Operating Systems Principles, pages 29–43, 2003.

[21] Go-YCSB authors. go-ycsb. https://github.com/pingcap/go-ycsb, September 2024.

[22] Robert Hagmann. Reimplementing the cedar file system using logging and group commit. In Proceedings of the eleventh ACM Symposium on Operating systems principles, pages 155–162, 1987.

[23] Jun He, Sudarsun Kannan, Andrea C. Arpaci-Dusseau, and Remzi H. Arpaci-Dusseau. The Unwritten Contract of Solid State Drives. In Proceedings of the Twelfth European Conference on Computer Systems, EuroSys ’17, pages 127–144, New York, NY, USA, April 2017. Association for Computing Machinery.

[24] Maurice P. Herlihy and Jeannette M. Wing. Linearizability: A correctness condition for concurrent objects. ACM Trans. Program. Lang. Syst., 12(3):463–492, July 1990.

[25] Dongxu Huang, Qi Liu, Qiu Cui, Zhuhe Fang, Xiaoyu Ma, Fei Xu, Li Shen, Liu Tang, Yuxing Zhou, Menglong Huang, Wan Wei, Cong Liu, Jian Zhang, Jianjun Li, Xuelian Wu, Lingyu Song, Ruoxi Sun, Shuaipeng Yu, Lei Zhao, Nicholas Cameron, Liquan Pei, and Xin Tang. TiDB: A Raft-based HTAP database. Proc. VLDB Endow., 13(12):3072–3084, August 2020.

[26] Kecheng Huang, Zhaoyan Shen, Zhiping Jia, Zili Shao, and Feng Chen. Removing Double-Logging with Passive Data Persistence in LSM-tree based Relational Databases. In 20th USENIX Conference on File and Storage Technologies (FAST22), pages 101–116, 2022.

[27] George U. Hubbard. Some characteristics of sorting computing systems using random access storage devices. Commun. ACM, 6(5):248–255, May 1963.

[28] Sooman Jeong, Kisung Lee, Seongjin Lee, Seoungbum Son, and Youjip Won. I/O Stack Optimization for Smartphones. In 2013 USENIX Annual Technical Conference (USENIX ATC 13), pages 309–320, 2013.

[29] Wook-Hee Kim, Beomseo Nam, Dongil Park, and Youji Won. Resolving Journaling of Journal Anomaly in Android I/O: Multi-Version B-tree with Lazy Split. In 12th USENIX Conference on File and Storage Technologies (FAST14), pages 273–285, 2014.

[30] Chunbo Lai, Song Jiang, Liqiong Yang, Shiding Lin, Guangyu Sun, Zhenyu Hou, Can Cui, and Jason Cong. Atlas: Baidu’s key-value storage system for cloud data. In 2015 31st Symposium on Mass Storage Systems and Technologies (MSST), pages 1–14. IEEE, 2015.

[31] Avinash Lakshman and Prashant Malik. Cassandra: a decentralized structured storage system. ACM SIGOPS operating systems review, 44(2):35–40, 2010.

[32] Leslie Lamport. Paxos Made Simple. ACM SIGACT News (Distributed Computing Column) 32, 4 (Whole Number 121, December 2001), pages 51–58, December 2001.

[33] Butler W. Lampson. How to build a highly available system using consensus. In Gerhard Goos, Juris Hartmanis, Jan Leeuwen, Özalp Babaoglu, and Keith Marzullo, ed-˘ itors, Distributed Algorithms, volume 1151, pages 1–17. Springer Berlin Heidelberg, Berlin, Heidelberg, 1996.

[34] Lanyue Lu, Thanumalayan Sankaranarayana Pillai, Hariharan Gopalakrishnan, Andrea C. Arpaci-Dusseau, and Remzi H. Arpaci-Dusseau. WiscKey: Separating Keys from Values in SSD-Conscious Storage. ACM Trans. Storage, 13(1):5:1–5:28, March 2017.

[35] Xuhao Luo, Shreesha G Bhat, Jiyu Hu, Ramnatthan Alagappan, and Aishwarya Ganesan. Lazylog: A new shared log abstraction for low-latency applications. In Proceedings of the ACM SIGOPS 30th Symposium on Operating Systems Principles, pages 296–312, 2024.

[36] Avantika Mathur, Mingming Cao, Suparna Bhattacharya, Andreas Dilger, Alex Tomas, and Laurent Vivier. The new ext4 filesystem: current status and future plans. In Proceedings of the Linux symposium, volume 2, pages 21–33, 2007.

[37] Yoshinori Matsunobu, Siying Dong, and Herman Lee. MyRocks: LSM-tree database storage engine serving Facebook’s social graph. Proceedings of the VLDB Endowment, 13(12):3217–3230, August 2020.

[38] Dutch T. Meyer and William J. Bolosky. A study of practical deduplication. ACM Trans. Storage, 7(4):14:1–14:20, February 2012.

[39] C. Mohan, Don Haderle, Bruce Lindsay, Hamid Pirahesh, and Peter Schwarz. ARIES: A transaction recovery method supporting fine-granularity locking and partial rollbacks using write-ahead logging. ACM Trans. Database Syst., 17(1):94–162, March 1992.

[40] Iulian Moraru, David G Andersen, and Michael Kaminsky. There is more consensus in egalitarian parliaments. In Proceedings of the Twenty-Fourth ACM Symposium on Operating Systems Principles, pages 358–372, 2013.

[41] Athicha Muthitacharoen, Benjie Chen, and David Mazières. A low-bandwidth network file system. In Proceedings of the Eighteenth ACM Symposium on Operating Systems Principles, SOSP ’01, pages 174–187, New York, NY, USA, October 2001. Association for Computing Machinery.

[42] MySQL authors. MySQL Database. https://mysql.com, 1995.

[43] Diego Ongaro. Consensus: Bridging Theory and Practice. PhD thesis, Stanford University, United States – California, 2014.

[44] Diego Ongaro and John Ousterhout. In Search of an Understandable Consensus Algorithm. In 2014 USENIX Annual Technical Conference (USENIX ATC 14), pages 305–319, 2014.

[45] D. L. Parnas. On the criteria to be used in decomposing systems into modules. Commun. ACM, 15(12):1053–1058, December 1972.

[46] R. Hugo Patterson and Stephen Manley. SnapMirror: File-System-Based Asynchronous Mirroring for Disaster Recovery. In Conference on File and Storage Technologies (FAST02), 2002.

[47] Daniel Peng and Frank Dabek. Large-scale incremental processing using distributed transactions and notifications. In Proceedings ofthe 9th USENIX Conference on Operating Systems Design and Implementation, OSDI’10, pages 251–264, USA, October 2010. USENIX Association.

[48] Thanumalayan Sankaranarayana Pillai, Vijay Chidambaram, Ramnatthan Alagappan, Samer Al-Kiswany, Andrea C. Arpaci-Dusseau, and Remzi H. Arpaci-Dusseau. All File Systems Are Not Created Equal: On the Complexity of Crafting {Crash-Consistent} Applications. In 11th USENIX Symposium on Operating Systems Design and Implementation (OSDI 14), pages 433–448, 2014.

[49] Jiansheng Qiu, Yanqi Pan, Wen Xia, Xiaojia Huang, Wenjun Wu, Xiangyu Zou, Shiyi Li, and Yu Hua. Light-dedup: A light-weight inline deduplication framework for non-volatile memory file systems. In 2023 USENIXAnnual Technical Conference (USENIX ATC 23), pages 101–116, 2023.

[50] Sean Quinlan and Sean Dorward. Venti: A New Approach to Archival Data Storage. In Conference on File and Storage Technologies (FAST 02), 2002.

[51] Kai Ren, Qing Zheng, Swapnil Patil, and Garth Gibson. IndexFS: Scaling File System Metadata Performance with Stateless Caching and Bulk Insertion. In SC ’14: Proceedings of the International Conference for High Performance Computing, Networking, Storage and Analysis, pages 237–248, November 2014.

[52] Ohad Rodeh, Josef Bacik, and Chris Mason. Btrfs: The linux b-tree filesystem. ACM Trans. Storage, 9(3):9:1–9:32, August 2013.

[53] Mendel Rosenblum and John K. Ousterhout. The design and implementation of a log-structured file system. ACM Trans. Comput. Syst., 10(1):26–52, February 1992.

[54] Fred B. Schneider. Implementing fault-tolerant services using the state machine approach: A tutorial. ACM Comput. Surv., 22(4):299–319, December 1990.

[55] SQLite authors. SQLite. https://sqlite.org, 2000.

[56] Kiran Srinivasan, Timothy Bisson, Garth R Goodson, and Kaladhar Voruganti. iDedup: Latency-aware, Inline Data Deduplication for Primary Storage. In 10th USENIX Conference on File and Storage Technologies (FAST12), volume 12, pages 1–14, 2012.

[57] Michael Stonebraker and Greg Kemnitz. The POST-GRES next generation database management system. Communications of the ACM, 34(10):78–92, October 1991.

[58] Adam Sweeney, Doug Doucette, Wei Hu, Curtis Anderson, Mike Nishimoto, and Geoff Peck. Scalability in the xfs file system. In USENIX Annual Technical Conference, volume 15, page 2, 1996.

[59] Rebecca Taft, Irfan Sharif, Andrei Matei, Nathan VanBenschoten, Jordan Lewis, Tobias Grieger, Kai Niemi, Andy Woods, Anne Birzin, Raphael Poss, Paul Bardea, Amruta Ranade, Ben Darnell, Bram Gruneir, Justin Jaffray, Lucy Zhang, and Peter Mattis. CockroachDB: The Resilient Geo-Distributed SQL Database. In Proceedings ofthe 2020 ACM SIGMOD International Conference on Management of Data, SIGMOD ’20, pages 1493–1509, New York, NY, USA, May 2020. Association for Computing Machinery.

[60] TiKV authors. Tikv. https://tikv.org/.

[61] TiKV authors. Tikv. https://tikv.org/blog/lease-read.

[62] Titan authors. Titan. https://github.com/tikv/titan, September 2024.

[63] Bharath Kumar Reddy Vangoor, Vasily Tarasov, and Erez Zadok. To FUSE or not to FUSE: Performance of User-Space file systems. In 15th USENIX Conference on File and Storage Technologies (FAST 17), pages 59–72, 2017.

[64] Sage Weil, Scott A. Brandt, Ethan L. Miller, Darrell DE Long, and Carlos Maltzahn. Ceph: A scalable, highperformance distributed file system. In Proceedings of the 7th Conference on Operating Systems Design and Implementation (OSDI’06), pages 307–320, 2006.

[65] Jingpei Yang, Ned Plasson, Greg Gillis, Nisha Talagala, and Swaminathan Sundararaman. Don’t Stack Your Log On My Log. In 2nd Workshop on Interactions of NVM/Flash with Operating Systems and Workloads (INFLOW 14), 2014.

[66] Tiangmeng Zhang, Renhui Chen, Zijing Li, Congming Gao, Chengke Wang, and Jiwu Shu. Design and Implementation of Deduplication on F2FS. ACM Trans. Storage, 20(4):21:1–21:50, August 2024.

[67] Yiying Zhang, Leo Prasath Arulraj, Andrea C. Arpaci-Dusseau, and Remzi H. Arpaci-Dusseau. De-indirection for flash-based SSDs with nameless writes. In FAST, 2012.

[68] Jingyu Zhou, Meng Xu, Alexander Shraer, Bala Namasivayam, Alex Miller, Evan Tschannen, Steve Atherton, Andrew J Beamon, Rusty Sears, John Leach, et al. Foundationdb: A distributed unbundled transactional key value store. In Proceedings ofthe 2021 International Conference on Management ofData, pages 2653–2666, 2021.

[69] You Zhou,Qiulin Wu,Fei Wu,Hong Jiang,Jian Zhou,and Changsheng Xie. Remap-SSD: Safely and Efficiently Exploiting SSD Address Remapping to Eliminate Duplicate Writes. In 19th USENIX Conference on File and Storage Technologies (FAST21), pages 187–202, 2021.

[70] Benjamin Zhu, Kai Li, and R. Hugo Patterson. Avoiding the disk bottleneck in the data domain deduplication file system. In Fast, volume 8, pages 1–14, 2008.

[71] Xiangyu Zou, Jingsong Yuan, Philip Shilane, Wen Xia, Haijun Zhang, and Xuan Wang. The Dilemma between Deduplication and Locality: Can Both be Achieved? In 19th USENIX Conference on File and Storage Technologies (FAST21), pages 171–185, 2021.