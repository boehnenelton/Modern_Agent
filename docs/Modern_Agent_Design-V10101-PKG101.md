# Modern Agent Design: Hardened Asynchronous Terminal Core Architecture
- **Domains**: `[global, document, python, data_bejson, libraries_105]`
**Name:** Modern Agent Design & Hardened Asynchronous Terminal Core  
**Description:** Authoritative architectural specification, complete BEJSON Format 105 MFDB database schemas, exhaustive taxonomy composites, and multi-session concurrency blueprints for a hardened terminal agent core.  
**Version:** 10100 (v1.0.0, Release 300)  
**Date Created:** 2026-11-08  
**Author Credit:** Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton  
**RELATIONAL_ID:** `7b91c8a4-0e3d-4c92-bbf1-8e05a8f94d21`  
**Target Specification:** BEJSON Integrity Era Format 105 (`Format_Version: 105 / 105a`) & MFDB v1.40  
**Operating Environment:** Linux (POSIX compliant, Android Termux ARM64 compatible), Python >= 3.10  

---

## 1. System Vision, Scope Boundaries & Core Architectural Invariants

### 1.1 Purpose & Scope Boundaries
This document specifies the authoritative design for an asynchronous terminal agent core built from first principles. The system provides the execution runtime, process supervision, cryptographic state tracking, multi-session management, network provider dispatch, and deterministic action safety gates for an agentic terminal workflow.

**Explicit Scope Exclusions (Zero Bloat Invariant):**
- No user-interface styling, curses/TUI canvas widgets, decorative themes, or terminal bells.
- No third-party heavyweight SDK wrappers (direct zero-dependency standard library implementation).
- No speculative features, autonomous self-modification routines, or marketing abstractions.
- No user-facing instruction editors or interactive preset builders in the core; parent lineage is specified purely as an architectural derivation model for future modular extensions.
- Pure core only: IPC process supervisor, multi-session multiplexer, Format 105 transactional persistence, session graph isolation, bounded network streaming, and policy-enforced execution gates.

### 1.2 Core Architectural Invariants
All subsystems must adhere without exception to the following design laws:

1. **Format 105 Integrity Law:** All persisted states, logs, and session snapshots are serialized in BEJSON Format 105 or Format 105a (`105a.mfdb.bejson`). Positional array indexing is strictly forbidden; all attribute resolution must occur via precompiled $O(1)$ Field Map Caches. Every row maintains an RFC 4122 UUIDv4 primary key (`record_uuid`) and cryptographic SHA-256 row digest.
2. **Deterministic Process Supervision:** The host process never invokes raw asynchronous background jobs without adopting them into dedicated Linux process groups (`os.setpgid`). Process cleanup employs progressive SIGTERM $\to$ timeout $\to$ SIGKILL cascades across entire process group trees.
3. **Transactional Atomic Persistence & Resilient PID Locking:** Direct in-place file truncation (`open(..., 'w')`) is strictly prohibited. All persistent mutations utilize a Two-Tier Path Lock (`TwoTierPathLock`) composed of an in-process `threading.Lock` and a cross-process Resilient PID Lock (`ResilientPIDLock`) with `/proc/<pid>` liveness checks and stale lock recovery, combined with atomic POSIX write replacement (`tempfile.NamedTemporaryFile` + `os.fsync` + `os.replace`). No Write-Ahead Logging (WAL) is used; state transitions commit directly to Format 105 entity tables under atomic Two-Tier locks.
4. **Native Multi-Session Concurrency & Context Isolation Invariant:** Single-session bottlenecks and process-global state singletons are strictly prohibited. The system natively multiplexes arbitrary concurrent isolated sessions via `MultiSessionManager`. Working directory, execution context, environment variables, conversation history, turn graphs, and lock contexts are strictly encapsulated within distinct `SessionStateContext` instances. Multiple sessions execute concurrently across the asynchronous event loop without locking each other or causing cross-session state bleeding.
5. **Least-Privilege Action Gatekeeper:** Secondary execution surfaces (e.g., Python `code_execution`, inline evaluators, subagent workers) are bound to the identical security gatekeeper and deny-list constraints as the primary shell dispatcher. Wildcard execution privileges are mathematically invalid.
6. **Zero `print()` Production Standard:** Production code uses Python's standard `logging` framework configured with structured context formatters; standard output is reserved strictly for protocol stream output.
7. **Modular Config-Gated Pluggability Law:** Every core subsystem (persistence, process supervisor, turn graph, transport provider, gatekeeper, multi-session coordinator) must implement a formal Service Provider Interface (SPI). Subsystem implementations are registered in an isolated `EngineRegistry` and dynamically resolved through declarative BEJSON Format 105 configuration gates (`engine_registry.105.bejson`). Any engine can be cleanly flipped via configuration switch, hot-swapped for a newly forced engine, chained with multiple fallback engines, or completely disabled without modifying host orchestrator code.
8. **Recursive Hierarchical Gating Law:** Every component, feature, extension, sub-extension, and leaf capability at every depth level of the system must be independently configuration gated. Gates form a strict tree hierarchy ($\text{Subsystem} \to \text{Component} \to \text{Extension} \to \text{Sub-Extension}$). If an ancestor gate is disabled or flipped, all descendant capabilities are automatically and instantaneously quarantined. No code path, auxiliary evaluator, or internal utility may execute without evaluating its explicit hierarchical gate node.

---

## 2. Six-Tier Architectural Layer Decomposition

The agent core is structured across six rigid architectural layers. Dependencies flow strictly downward: Tier $N$ may import Tier $N-1$, but reverse dependencies are forbidden.

```mermaid
graph TD
    T6["Tier 6: Event Loop & Lifecycle Orchestrator"] --> T5["Tier 5: Action Engine & Security Gatekeeper"]
    T5 --> T4["Tier 4: Provider Transport & Dispatch Client"]
    T4 --> T3["Tier 3: Multi-Session Multiplexer & Turn Graph Engine"]
    T3 --> T2["Tier 2: Process & Subprocess IPC Supervisor"]
    T2 --> T1["Tier 1: Primitives, Cryptography & Format 105 Core Substrate"]
```

### 2.1 Tier 1: Primitives, Cryptography & Format 105 Core Substrate
- **Namespace:** `agent_core.primitives`
- **Responsibilities:**
  - RFC 4122 UUIDv4 generation, string sanitization, and whitespace normalization (Policy §10.9).
  - SHA-256 cryptographic hashing of row data and document manifests.
  - BEJSON Format 105 document parsing, strict header validation (E90-E95 rules), and immutable schema descriptor tables.
  - Mandatory $O(1)$ dynamic Field Map Cache compiler (`FieldMapCache`).
  - Two-Tier Path Locking (`TwoTierPathLock`): thread-local per-path mutex combined with POSIX filesystem Resilient PID locking (`ResilientPIDLock`).
  - Safe atomic POSIX file swapper (`atomic_replace_file`).

### 2.2 Tier 2: Process & Subprocess IPC Supervisor
- **Namespace:** `agent_core.process`
- **Responsibilities:**
  - POSIX process group lifecycle management (`setpgid(0, 0)`).
  - Asynchronous non-blocking subprocess spawning with `asyncio.subprocess`.
  - Kernel file descriptor lifecycle management (`O_CLOEXEC`, explicit close guards).
  - Unsupervised process tree eradication via recursive PID tree discovery (`/proc` walking) and PGID signal cascades.
  - Deterministic environment state introspection using null-delimited POSIX subshell probing (`env -0` inside trap wrappers).

### 2.3 Tier 3: Multi-Session Multiplexer & Turn Graph Engine
- **Namespace:** `agent_core.session`
- **Responsibilities:**
  - Multi-session concurrency coordinator (`MultiSessionManager`): managing arbitrary concurrent, isolated sessions without single-session bottlenecks.
  - Fully encapsulated `SessionStateContext` records (session UUID, directory pointer, environment map, active turn ID, history pointers).
  - Graph-based turn tracking with immutable parent-child lineage per session (preventing broken graph references).
  - Revert locking: prohibiting turn rewinds or parent-pointer rollbacks once mutating tools have committed filesystem side effects.
  - In-memory turn batching committed directly to Format 105 entity tables under `ResilientPIDLock` with atomic `os.replace`, eliminating quadratic full-document re-serialization without WAL files.

### 2.4 Tier 4: Provider Transport & Dispatch Client
- **Namespace:** `agent_core.provider`
- **Responsibilities:**
  - Zero-SDK REST client for upstream LLM provider interactions (Google Gemini Interactions API / REST endpoints).
  - Out-of-band transport-layer authentication: credentials passed strictly via HTTP request headers (`Authorization: Bearer` or `x-goog-api-key`), never URL query parameters.
  - Token-bounded circular streaming accumulator with sliding backpressure controls and hard byte thresholds to guarantee OOM prevention.
  - Masked log filters ensuring API credentials and authentication secrets are redacted before emitting to telemetry.

### 2.5 Tier 5: Action Engine & Security Gatekeeper
- **Namespace:** `agent_core.action`
- **Responsibilities:**
  - High-impact tool action interception, risk level scoring, and confirmation gatekeeper dispatch.
  - Unified security evaluation surface: enforcing deny-lists and parameter verification across all execution vectors (Bash, Python inline interpreters, file operations).
  - Bounded delegation capability tokens: passing cryptographically restricted least-privilege tokens to subagent workers, preventing privilege escalation.

### 2.6 Tier 6: Event Loop & Lifecycle Orchestrator
- **Namespace:** `agent_core.event_loop`
- **Responsibilities:**
  - Single-threaded asynchronous turn event loop (`asyncio`).
  - Graceful POSIX signal interception (SIGINT, SIGTERM, SIGHUP) driving orderly shutdown and subprocess reaping.
  - Turn transition coordination, provider dispatch, tool invocation, and state persistence synchronization across all active sessions.

---

## 3. Complete Taxonomy Composite & Formal Specifications

### 3.1 Identifier & Symbol Naming Grammar
Per Policy §3.1, identifiers must follow the strict hierarchical convention:
$$\langle\text{hierarchy\_scope}\rangle\_\langle\text{group\_domain}\rangle\_\langle\text{purpose\_role}\rangle$$

Examples of compliant symbols in this architecture:
- `session_turn_graph_node_identifier`
- `process_tree_supervisor_group_identifier`
- `provider_stream_accumulator_byte_capacity_metric`
- `bejson_field_map_cache_column_index_lookup`
- `security_gatekeeper_confirmation_status_flag`
- `resilient_pid_lock_heartbeat_timestamp_utc`

### 3.2 Formal Enumerated Taxonomy Sets

#### 3.2.1 Subsystem Domain Enumeration (`SubsystemDomainEnum`)
- `SUBSYSTEM_DOMAIN_STORAGE`: Persistence and storage engine layer.
- `SUBSYSTEM_DOMAIN_PROCESS`: Subprocess and OS process tree supervisor.
- `SUBSYSTEM_DOMAIN_SESSION`: Multi-session multiplexer and graph engine.
- `SUBSYSTEM_DOMAIN_PROVIDER`: Upstream LLM provider transport client.
- `SUBSYSTEM_DOMAIN_GATEKEEPER`: Action security gatekeeper and AST evaluator.
- `SUBSYSTEM_DOMAIN_EVENT_LOOP`: Lifecycle coordinator and loop runner.

#### 3.2.2 Gate Depth Tier Enumeration (`GateTierTypeEnum`)
- `GATE_TIER_SUBSYSTEM` (Depth 0): Root subsystem engine domain.
- `GATE_TIER_COMPONENT` (Depth 1): Major functional component directly extending off a subsystem.
- `GATE_TIER_EXTENSION` (Depth 2): Modular extension extending off a component.
- `GATE_TIER_SUB_EXTENSION` (Depth 3): Granular sub-extension extending off an extension.
- `GATE_TIER_LEAF_FEATURE` (Depth 4): Specific algorithm or feature toggle.

#### 3.2.3 Actor Role Enumeration (`ActorRoleEnum`)
- `ACTOR_ROLE_USER`: Human operator prompt input.
- `ACTOR_ROLE_MODEL`: Upstream LLM response or tool invocation request.
- `ACTOR_ROLE_TOOL`: Result payload emitted by tool execution.
- `ACTOR_ROLE_SYSTEM`: Root instruction or supervisor status notice.

#### 3.2.4 Process Lifecycle State Enumeration (`ProcessLifecycleStateEnum`)
- `PROCESS_STATE_SPAWNING`: Subprocess initialization and group setup.
- `PROCESS_STATE_RUNNING`: Active execution in tracked POSIX process group.
- `PROCESS_STATE_TERMINATING`: SIGTERM distributed to process group; grace period active.
- `PROCESS_STATE_KILLING`: Grace period expired; SIGKILL distributed to process group.
- `PROCESS_STATE_REAPED`: Process group eradicated; root PID reaped via `waitpid`.
- `PROCESS_STATE_FAILED`: Spawning failed due to OS or permission error.

#### 3.2.5 Execution Surface Enumeration (`ExecutionSurfaceEnum`)
- `SURFACE_BASH_SHELL`: Standard host shell command dispatcher.
- `SURFACE_PYTHON_INLINE`: Internal Python runtime evaluation bridge.
- `SURFACE_FILE_SYSTEM`: Direct filesystem mutation or replacement.
- `SURFACE_DELEGATED_WORKER`: Subagent or auxiliary worker task.

#### 3.2.6 Confirmation Risk Level Enumeration (`ConfirmationRiskLevelEnum`)
- `RISK_LEVEL_READ_ONLY`: Passive read operations (file view, directory listing). Auto-permitted.
- `RISK_LEVEL_LOW`: Ephemeral environment inspect or non-mutating query. Auto-permitted.
- `RISK_LEVEL_MEDIUM`: File write to tracked workspace directory. Gatekeeper logged.
- `RISK_LEVEL_HIGH`: Command execution or file deletion. Explicit operator confirmation required.
- `RISK_LEVEL_CRITICAL`: System-level mutation, permission change, or recursive wipe. Strict confirmation required; deny-list enforced.

#### 3.2.7 Resilient PID Lock Status Enumeration (`LockStatusEnum`)
- `LOCK_STATUS_ACQUIRED`: Lock held by active, live process.
- `LOCK_STATUS_RELEASED`: Lock clean and released.
- `LOCK_STATUS_STALE_BROKEN`: Lock held by dead PID; broken and claimed by supervisor.
- `LOCK_STATUS_COLLISION_RETRY`: Concurrent attempt in backoff loop.

### 3.3 Core Error Registry Taxonomy
Mapped to the canonical BEJSON error numbering allocation:

| Error Code Constant | Numerical Value | Category | Description / Recovery Protocol |
|---|---|---|---|
| `E_AGENT_CORE_INVALID_JSON` | `1` | Parse | Document payload fails standard JSON grammar parsing. |
| `E_AGENT_CORE_MISSING_HEADER` | `2` | Schema | Mandatory Format 105 header field missing. |
| `E_AGENT_CORE_ATOMIC_WRITE_FAIL` | `15` | I/O | Atomic replacement or sync to disk failed. |
| `E_AGENT_CORE_PROCESS_SPAWN_FAIL` | `101` | Process | Subprocess spawn failed during `os.fork` / `execve`. |
| `E_AGENT_CORE_PROCESS_ORPHAN_DETECTED` | `102` | Process | Child process did not register in tracked process group. |
| `E_AGENT_CORE_PROCESS_TIMEOUT_EXCEEDED`| `103` | Process | Process exceeded maximum runtime budget; killed via SIGKILL. |
| `E_AGENT_CORE_PROCESS_PIPE_LEAK` | `104` | Process | Unclosed pipe file descriptor detected during cycle. |
| `E_AGENT_CORE_STREAM_OVERFLOW` | `111` | Network | Streaming response exceeded hard byte capacity ceiling. |
| `E_AGENT_CORE_AUTH_HEADER_MISSING` | `112` | Network | Provider credentials missing from secure header store. |
| `E_AGENT_CORE_QUERY_AUTH_LEAK_PREVENTED`| `113` | Security | Attempted credential injection into URL query intercepted. |
| `E_AGENT_CORE_GRAPH_POINTER_DESYNC` | `121` | State | Graph node parent reference desynchronized or missing. |
| `E_AGENT_CORE_REVERT_LOCK_VIOLATION` | `122` | State | Prohibited turn rewind attempt after mutating tool execution. |
| `E_AGENT_CORE_SESSION_ISOLATION_BREACH`| `123` | State | Attempted cross-session state pointer mutation. |
| `E_AGENT_CORE_GATEKEEPER_DENIED` | `131` | Security | Tool execution rejected by security policy or denylist. |
| `E_AGENT_CORE_DELEGATION_ESCALATION` | `132` | Security | Subagent attempted tool execution exceeding delegated token. |
| `E_AGENT_CORE_UNIFIED_GATE_BYPASS` | `133` | Security | Secondary surface attempted execution outside gatekeeper. |
| `E_AGENT_CORE_ENGINE_DISABLED` | `134` | Registry | Target engine is disabled or quarantined in config gates. |
| `E_AGENT_CORE_GATE_DISABLED_CASCADE` | `135` | Hierarchy | Target extension is quarantined due to disabled ancestor. |
| `E_AGENT_CORE_PID_LOCK_COLLISION` | `141` | Concurrency | Path lock held by active foreign PID; retry limit reached. |
| `E_AGENT_CORE_PID_LOCK_STALE_REAPED`| `142` | Concurrency | Broken stale lock held by terminated PID reaped. |
| `E_AGENT_105_MISSING_FIELD_UUID` | `80` | Format 105 | Field definition lacks mandatory `field_uuid` (E90). |
| `E_AGENT_105_DUPLICATE_FIELD_UUID` | `85` | Format 105 | Duplicate `field_uuid` detected in Fields array (E91). |
| `E_AGENT_105_MISSING_RECORD_UUID` | `82` | Format 105 | Row values missing RFC 4122 UUIDv4 at index 0 (E92). |
| `E_AGENT_105_DUPLICATE_RECORD_UUID` | `84` | Format 105 | Duplicate `record_uuid` detected across rows (E93). |
| `E_AGENT_105_CHECKSUM_TAMPER_DETECTED` | `86` | Format 105 | Cryptographic SHA-256 row verification failed (E94). |
| `E_AGENT_105_FAIL_ON_SWITCH` | `81` | Format 105 | Format 104 document passed to Format 105 engine (E95). |

### 3.4 State Machine Enums & State Matrix
The agent session moves through deterministic states:

```
[UNINITIALIZED] 
       │
       ▼
    [IDLE] ◄────────────────────────────────────────────────────┐
       │                                                        │
       ▼                                                        │
[USER_PROMPT_INGESTED]                                          │
       │                                                        │
       ▼                                                        │
[DISPATCHING_PROVIDER] ────(Error)───► [RECOVERING_ERROR]       │
       │                                      │                 │
       ▼                                      │                 │
[STREAMING_RESPONSE]                          │                 │
       │                                      │                 │
       ▼                                      │                 │
[ANALYZING_ACTION]                            │                 │
       │                                      │                 │
       ├──(No Tools)──────────────────────────┼─────────────────┘
       │                                      │
       ▼                                      │
[AWAITING_CONFIRMATION]                       │
       │                                      │
       ▼                                      │
[EXECUTING_SUBPROCESS] ───(Timeout/Fail)──────┤
       │                                      │
       ▼                                      │
[MUTATION_COMMITTED]                          │
       │                                      │
       ▼                                      │
[COMMITTING_RESILIENT_PID_TRANSACTION] ───────┘
```

Valid transition definitions:
```python
STATE_TRANSITION_MAP = {
    AGENT_STATE_UNINITIALIZED: [AGENT_STATE_IDLE],
    AGENT_STATE_IDLE: [AGENT_STATE_USER_PROMPT_INGESTED, AGENT_STATE_TERMINATING],
    AGENT_STATE_USER_PROMPT_INGESTED: [AGENT_STATE_DISPATCHING_PROVIDER, AGENT_STATE_RECOVERING_ERROR],
    AGENT_STATE_DISPATCHING_PROVIDER: [AGENT_STATE_STREAMING_RESPONSE, AGENT_STATE_RECOVERING_ERROR],
    AGENT_STATE_STREAMING_RESPONSE: [AGENT_STATE_ANALYZING_ACTION, AGENT_STATE_RECOVERING_ERROR],
    AGENT_STATE_ANALYZING_ACTION: [AGENT_STATE_IDLE, AGENT_STATE_AWAITING_CONFIRMATION, AGENT_STATE_EXECUTING_SUBPROCESS],
    AGENT_STATE_AWAITING_CONFIRMATION: [AGENT_STATE_EXECUTING_SUBPROCESS, AGENT_STATE_IDLE, AGENT_STATE_RECOVERING_ERROR],
    AGENT_STATE_EXECUTING_SUBPROCESS: [AGENT_STATE_MUTATION_COMMITTED, AGENT_STATE_RECOVERING_ERROR],
    AGENT_STATE_MUTATION_COMMITTED: [AGENT_STATE_COMMITTING_RESILIENT_PID_TRANSACTION],
    AGENT_STATE_COMMITTING_RESILIENT_PID_TRANSACTION: [AGENT_STATE_IDLE, AGENT_STATE_DISPATCHING_PROVIDER],
    AGENT_STATE_RECOVERING_ERROR: [AGENT_STATE_IDLE, AGENT_STATE_TERMINATING],
    AGENT_STATE_TERMINATING: [AGENT_STATE_TERMINATED]
}
```

---

## 4. Complete BEJSON Format 105 MFDB Database Schemas

The agent persistence store is structured as an Integrity Era MFDB v1.40 cluster. The root manifest defines the database entities, and each individual entity stores timestamped records with mandatory UUIDv4 keys and row checksums.

### 4.1 Master Manifest Schema (`agent_store/105a.mfdb.bejson`)
```json
{
  "Format": "BEJSON",
  "Format_Version": "105a",
  "Format_Creator": "Elton Boehnen",
  "MFDB_Version": "1.40",
  "Network_Role": "Master",
  "DB_Name": "MODERN_AGENT_CORE_DATABASE",
  "Schema_Version": "1.0.0",
  "Author": "Elton Boehnen",
  "Created_At": "2026-11-08T00:00:00Z",
  "Records_Type": ["mfdb_manifest_entity"],
  "Fields": [
    {"name": "entity_name", "type": "string", "field_uuid": "f1050001-0001-4000-8000-000000000001"},
    {"name": "file_path", "type": "string", "field_uuid": "f1050001-0001-4000-8000-000000000002"},
    {"name": "description", "type": "string", "field_uuid": "f1050001-0001-4000-8000-000000000003"},
    {"name": "record_count", "type": "integer", "field_uuid": "f1050001-0001-4000-8000-000000000004"},
    {"name": "table_sha256", "type": "string", "field_uuid": "f1050001-0001-4000-8000-000000000005"},
    {"name": "primary_key", "type": "string", "field_uuid": "f1050001-0001-4000-8000-000000000006"}
  ],
  "Values": [
    [
      "session_registry",
      "data/session_registry.105.bejson",
      "Active and archived agent session identifiers, working directories, and multi-session states",
      0,
      "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
      "record_uuid"
    ],
    [
      "turn_graph_nodes",
      "data/turn_graph_nodes.105.bejson",
      "Immutable graph of conversation turns, parent lineages, and revert locks",
      0,
      "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
      "record_uuid"
    ],
    [
      "tool_execution_audit",
      "data/tool_execution_audit.105.bejson",
      "Transactional log of tool invocations, exit codes, and confirmation records",
      0,
      "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
      "record_uuid"
    ],
    [
      "process_tree_registry",
      "data/process_tree_registry.105.bejson",
      "Active and reaped operating system process groups and supervisor states",
      0,
      "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
      "record_uuid"
    ],
    [
      "engine_registry",
      "data/engine_registry.105.bejson",
      "Dynamic modular subsystem SPI declarations, config gates, active routes, and fallback chains",
      0,
      "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
      "record_uuid"
    ],
    [
      "hierarchical_feature_gates",
      "data/hierarchical_feature_gates.105.bejson",
      "Recursive N-tier config gates for components, features, extensions, and sub-extensions",
      0,
      "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
      "record_uuid"
    ],
    [
      "resilient_pid_locks",
      "data/resilient_pid_locks.105.bejson",
      "Cross-process resilient PID lock registry, heartbeat telemetry, and stale lock recoveries",
      0,
      "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
      "record_uuid"
    ],
    [
      "credential_key_vault",
      "data/credential_key_vault.105.bejson",
      "Masked credential metadata, header bindings, and provider authentication configuration",
      0,
      "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
      "record_uuid"
    ]
  ]
}
```

### 4.2 Session Registry Schema (`data/session_registry.105.bejson`)
Tracks all active and archived concurrent sessions in the multi-session manager.
```json
{
  "Format": "BEJSON",
  "Format_Version": "105",
  "Format_Creator": "Elton Boehnen",
  "Parent_Hierarchy": "../105a.mfdb.bejson",
  "Network_Role": "Slave",
  "Records_Type": ["AgentSessionEntity"],
  "Fields": [
    {"name": "record_uuid", "type": "string", "field_uuid": "f2050001-0002-4000-8000-000000000001"},
    {"name": "session_identifier", "type": "string", "field_uuid": "f2050001-0002-4000-8000-000000000002"},
    {"name": "working_directory_path", "type": "string", "field_uuid": "f2050001-0002-4000-8000-000000000003"},
    {"name": "active_head_turn_uuid", "type": "string", "field_uuid": "f2050001-0002-4000-8000-000000000004"},
    {"name": "session_state_enum", "type": "string", "field_uuid": "f2050001-0002-4000-8000-000000000005"},
    {"name": "concurrent_lock_pid", "type": "integer", "field_uuid": "f2050001-0002-4000-8000-000000000006"},
    {"name": "created_timestamp_utc", "type": "string", "field_uuid": "f2050001-0002-4000-8000-000000000007"},
    {"name": "last_updated_timestamp_utc", "type": "string", "field_uuid": "f2050001-0002-4000-8000-000000000008"},
    {"name": "row_sha256_digest", "type": "string", "field_uuid": "f2050001-0002-4000-8000-000000000009"}
  ],
  "Values": []
}
```

### 4.3 Turn Graph Nodes Schema (`data/turn_graph_nodes.105.bejson`)
Stores immutable turn nodes, graph lineage, token metrics, and side-effect revert locks.
```json
{
  "Format": "BEJSON",
  "Format_Version": "105",
  "Format_Creator": "Elton Boehnen",
  "Parent_Hierarchy": "../105a.mfdb.bejson",
  "Network_Role": "Slave",
  "Records_Type": ["AgentTurnNodeEntity"],
  "Fields": [
    {"name": "record_uuid", "type": "string", "field_uuid": "f3050001-0003-4000-8000-000000000001"},
    {"name": "session_identifier", "type": "string", "field_uuid": "f3050001-0003-4000-8000-000000000002"},
    {"name": "turn_identifier", "type": "string", "field_uuid": "f3050001-0003-4000-8000-000000000003"},
    {"name": "parent_turn_identifier", "type": "string", "field_uuid": "f3050001-0003-4000-8000-000000000004"},
    {"name": "actor_role_enum", "type": "string", "field_uuid": "f3050001-0003-4000-8000-000000000005"},
    {"name": "payload_content_text", "type": "string", "field_uuid": "f3050001-0003-4000-8000-000000000006"},
    {"name": "token_count_metric", "type": "integer", "field_uuid": "f3050001-0003-4000-8000-000000000007"},
    {"name": "revert_lock_engaged_flag", "type": "boolean", "field_uuid": "f3050001-0003-4000-8000-000000000008"},
    {"name": "created_timestamp_utc", "type": "string", "field_uuid": "f3050001-0003-4000-8000-000000000009"},
    {"name": "row_sha256_digest", "type": "string", "field_uuid": "f3050001-0003-4000-8000-000000000010"}
  ],
  "Values": []
}
```

### 4.4 Tool Execution Audit Schema (`data/tool_execution_audit.105.bejson`)
Audits all tool invocations, execution surfaces, exit codes, and confirmation records.
```json
{
  "Format": "BEJSON",
  "Format_Version": "105",
  "Format_Creator": "Elton Boehnen",
  "Parent_Hierarchy": "../105a.mfdb.bejson",
  "Network_Role": "Slave",
  "Records_Type": ["AgentToolExecutionEntity"],
  "Fields": [
    {"name": "record_uuid", "type": "string", "field_uuid": "f4050001-0004-4000-8000-000000000001"},
    {"name": "session_identifier", "type": "string", "field_uuid": "f4050001-0004-4000-8000-000000000002"},
    {"name": "turn_identifier", "type": "string", "field_uuid": "f4050001-0004-4000-8000-000000000003"},
    {"name": "tool_name_identifier", "type": "string", "field_uuid": "f4050001-0004-4000-8000-000000000004"},
    {"name": "execution_surface_enum", "type": "string", "field_uuid": "f4050001-0004-4000-8000-000000000005"},
    {"name": "sanitized_arguments_json", "type": "string", "field_uuid": "f4050001-0004-4000-8000-000000000006"},
    {"name": "confirmation_level_enum", "type": "string", "field_uuid": "f4050001-0004-4000-8000-000000000007"},
    {"name": "process_exit_code", "type": "integer", "field_uuid": "f4050001-0004-4000-8000-000000000008"},
    {"name": "side_effect_committed_flag", "type": "boolean", "field_uuid": "f4050001-0004-4000-8000-000000000009"},
    {"name": "execution_duration_ms", "type": "integer", "field_uuid": "f4050001-0004-4000-8000-000000000010"},
    {"name": "row_sha256_digest", "type": "string", "field_uuid": "f4050001-0004-4000-8000-000000000011"}
  ],
  "Values": []
}
```

### 4.5 Process Tree Registry Schema (`data/process_tree_registry.105.bejson`)
Supervises OS process groups, root child PIDs, execution lifecycles, and reap status.
```json
{
  "Format": "BEJSON",
  "Format_Version": "105",
  "Format_Creator": "Elton Boehnen",
  "Parent_Hierarchy": "../105a.mfdb.bejson",
  "Network_Role": "Slave",
  "Records_Type": ["AgentProcessRegistryEntity"],
  "Fields": [
    {"name": "record_uuid", "type": "string", "field_uuid": "f5050001-0005-4000-8000-000000000001"},
    {"name": "session_identifier", "type": "string", "field_uuid": "f5050001-0005-4000-8000-000000000002"},
    {"name": "process_group_identifier", "type": "integer", "field_uuid": "f5050001-0005-4000-8000-000000000003"},
    {"name": "root_child_pid", "type": "integer", "field_uuid": "f5050001-0005-4000-8000-000000000004"},
    {"name": "command_line_truncated", "type": "string", "field_uuid": "f5050001-0005-4000-8000-000000000005"},
    {"name": "process_lifecycle_state", "type": "string", "field_uuid": "f5050001-0005-4000-8000-000000000006"},
    {"name": "start_timestamp_utc", "type": "string", "field_uuid": "f5050001-0005-4000-8000-000000000007"},
    {"name": "termination_timestamp_utc", "type": "string", "field_uuid": "f5050001-0005-4000-8000-000000000008"},
    {"name": "row_sha256_digest", "type": "string", "field_uuid": "f5050001-0005-4000-8000-000000000009"}
  ],
  "Values": []
}
```

### 4.6 Engine Registry & Config Gate Schema (`data/engine_registry.105.bejson`)
Controls macro-level subsystem engines, active gates, priorities, and fallback cascades.
```json
{
  "Format": "BEJSON",
  "Format_Version": "105",
  "Format_Creator": "Elton Boehnen",
  "Parent_Hierarchy": "../105a.mfdb.bejson",
  "Network_Role": "Slave",
  "Records_Type": ["AgentEngineRegistryEntity"],
  "Fields": [
    {"name": "record_uuid", "type": "string", "field_uuid": "f6050001-0006-4000-8000-000000000001"},
    {"name": "subsystem_domain_enum", "type": "string", "field_uuid": "f6050001-0006-4000-8000-000000000002"},
    {"name": "engine_identifier", "type": "string", "field_uuid": "f6050001-0006-4000-8000-000000000003"},
    {"name": "module_class_path", "type": "string", "field_uuid": "f6050001-0006-4000-8000-000000000004"},
    {"name": "is_active_gate_flag", "type": "boolean", "field_uuid": "f6050001-0006-4000-8000-000000000005"},
    {"name": "is_enabled_flag", "type": "boolean", "field_uuid": "f6050001-0006-4000-8000-000000000006"},
    {"name": "priority_rank_index", "type": "integer", "field_uuid": "f6050001-0006-4000-8000-000000000007"},
    {"name": "fallback_engine_identifier", "type": "string", "field_uuid": "f6050001-0006-4000-8000-000000000008"},
    {"name": "engine_parameters_json", "type": "string", "field_uuid": "f6050001-0006-4000-8000-000000000009"},
    {"name": "last_registered_timestamp_utc", "type": "string", "field_uuid": "f6050001-0006-4000-8000-000000000010"},
    {"name": "row_sha256_digest", "type": "string", "field_uuid": "f6050001-0006-4000-8000-000000000011"}
  ],
  "Values": [
    [
      "0192d1a0-0000-7000-8000-000000000001",
      "PROVIDER_TRANSPORT",
      "provider_gemini_interactions_primary",
      "agent_core.engines.provider_gemini_interactions.GeminiInteractionsTransportEngine",
      true,
      true,
      10,
      "provider_gemini_rest_fallback",
      "{\"model\":\"gemini-2.5-pro\",\"timeout_seconds\":60}",
      "2026-11-08T00:00:00Z",
      "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    ],
    [
      "0192d1a0-0000-7000-8000-000000000002",
      "PROVIDER_TRANSPORT",
      "provider_gemini_rest_fallback",
      "agent_core.engines.provider_gemini_rest.GeminiRestTransportEngine",
      false,
      true,
      20,
      "NONE",
      "{\"model\":\"gemini-2.5-flash\",\"timeout_seconds\":30}",
      "2026-11-08T00:00:00Z",
      "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    ],
    [
      "0192d1a0-0000-7000-8000-000000000003",
      "PROCESS_SUPERVISOR",
      "process_supervisor_linux_pgid",
      "agent_core.engines.process_supervisor_posix.PosixProcessGroupSupervisor",
      true,
      true,
      10,
      "NONE",
      "{\"grace_period_ms\":1500}",
      "2026-11-08T00:00:00Z",
      "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    ],
    [
      "0192d1a0-0000-7000-8000-000000000004",
      "STORAGE_PERSISTENCE",
      "storage_format105_mfdb",
      "agent_core.engines.storage_format105.Format105MFDBStorageEngine",
      true,
      true,
      10,
      "NONE",
      "{\"lock_retry_ms\":50}",
      "2026-11-08T00:00:00Z",
      "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    ]
  ]
}
```

### 4.7 Hierarchical Feature Gates Schema (`data/hierarchical_feature_gates.105.bejson`)
Controls granular recursive gating across components, features, extensions, and sub-extensions.
```json
{
  "Format": "BEJSON",
  "Format_Version": "105",
  "Format_Creator": "Elton Boehnen",
  "Parent_Hierarchy": "../105a.mfdb.bejson",
  "Network_Role": "Slave",
  "Records_Type": ["AgentHierarchicalGateEntity"],
  "Fields": [
    {"name": "record_uuid", "type": "string", "field_uuid": "f7050001-0007-4000-8000-000000000001"},
    {"name": "parent_gate_uuid", "type": "string", "field_uuid": "f7050001-0007-4000-8000-000000000002"},
    {"name": "gate_path", "type": "string", "field_uuid": "f7050001-0007-4000-8000-000000000003"},
    {"name": "gate_depth_level", "type": "integer", "field_uuid": "f7050001-0007-4000-8000-000000000004"},
    {"name": "gate_tier_type", "type": "string", "field_uuid": "f7050001-0007-4000-8000-000000000005"},
    {"name": "is_enabled_flag", "type": "boolean", "field_uuid": "f7050001-0007-4000-8000-000000000006"},
    {"name": "active_implementation_id", "type": "string", "field_uuid": "f7050001-0007-4000-8000-000000000007"},
    {"name": "override_parameters_json", "type": "string", "field_uuid": "f7050001-0007-4000-8000-000000000008"},
    {"name": "created_timestamp_utc", "type": "string", "field_uuid": "f7050001-0007-4000-8000-000000000009"},
    {"name": "row_sha256_digest", "type": "string", "field_uuid": "f7050001-0007-4000-8000-000000000010"}
  ],
  "Values": [
    [
      "0192d1b0-0001-7000-8000-000000000001",
      "ROOT",
      "provider_transport",
      0,
      "SUBSYSTEM",
      true,
      "provider_gemini_interactions_primary",
      "{}",
      "2026-11-08T00:00:00Z",
      "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    ],
    [
      "0192d1b0-0002-7000-8000-000000000002",
      "0192d1b0-0001-7000-8000-000000000001",
      "provider_transport.streaming",
      1,
      "COMPONENT",
      true,
      "streaming_bounded_accumulator",
      "{\"max_buffer_bytes\":2097152}",
      "2026-11-08T00:00:00Z",
      "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    ],
    [
      "0192d1b0-0003-7000-8000-000000000003",
      "0192d1b0-0002-7000-8000-000000000002",
      "provider_transport.streaming.backpressure",
      2,
      "EXTENSION",
      true,
      "tcp_window_sliding_backpressure",
      "{\"lag_threshold_ms\":250}",
      "2026-11-08T00:00:00Z",
      "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    ],
    [
      "0192d1b0-0004-7000-8000-000000000004",
      "0192d1b0-0003-7000-8000-000000000003",
      "provider_transport.streaming.backpressure.eviction_strategy",
      3,
      "SUB_EXTENSION",
      true,
      "middle_narrative_eviction_with_marker",
      "{\"marker_prefix\":\"[TRUNCATED]\"}",
      "2026-11-08T00:00:00Z",
      "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    ]
  ]
}
```

### 4.8 Resilient PID Locks Schema (`data/resilient_pid_locks.105.bejson`)
Manages filesystem-level PID locking records, heartbeat timestamps, and stale lock recoveries.
```json
{
  "Format": "BEJSON",
  "Format_Version": "105",
  "Format_Creator": "Elton Boehnen",
  "Parent_Hierarchy": "../105a.mfdb.bejson",
  "Network_Role": "Slave",
  "Records_Type": ["AgentResilientLockEntity"],
  "Fields": [
    {"name": "record_uuid", "type": "string", "field_uuid": "f8050001-0008-4000-8000-000000000001"},
    {"name": "target_resource_path", "type": "string", "field_uuid": "f8050001-0008-4000-8000-000000000002"},
    {"name": "locking_process_id", "type": "integer", "field_uuid": "f8050001-0008-4000-8000-000000000003"},
    {"name": "locking_host_name", "type": "string", "field_uuid": "f8050001-0008-4000-8000-000000000004"},
    {"name": "acquired_timestamp_utc", "type": "string", "field_uuid": "f8050001-0008-4000-8000-000000000005"},
    {"name": "heartbeat_timestamp_utc", "type": "string", "field_uuid": "f8050001-0008-4000-8000-000000000006"},
    {"name": "lock_status_enum", "type": "string", "field_uuid": "f8050001-0008-4000-8000-000000000007"},
    {"name": "stale_break_count", "type": "integer", "field_uuid": "f8050001-0008-4000-8000-000000000008"},
    {"name": "row_sha256_digest", "type": "string", "field_uuid": "f8050001-0008-4000-8000-000000000009"}
  ],
  "Values": []
}
```

### 4.9 Credential Key Vault Schema (`data/credential_key_vault.105.bejson`)
Stores masked metadata and header mappings for upstream provider authentication. Keys are never serialized in plain text.
```json
{
  "Format": "BEJSON",
  "Format_Version": "105",
  "Format_Creator": "Elton Boehnen",
  "Parent_Hierarchy": "../105a.mfdb.bejson",
  "Network_Role": "Slave",
  "Records_Type": ["AgentCredentialVaultEntity"],
  "Fields": [
    {"name": "record_uuid", "type": "string", "field_uuid": "f9050001-0009-4000-8000-000000000001"},
    {"name": "provider_identifier", "type": "string", "field_uuid": "f9050001-0009-4000-8000-000000000002"},
    {"name": "transport_header_name", "type": "string", "field_uuid": "f9050001-0009-4000-8000-000000000003"},
    {"name": "credential_sha256_hash", "type": "string", "field_uuid": "f9050001-0009-4000-8000-000000000004"},
    {"name": "credential_mask_hint", "type": "string", "field_uuid": "f9050001-0009-4000-8000-000000000005"},
    {"name": "is_active_flag", "type": "boolean", "field_uuid": "f9050001-0009-4000-8000-000000000006"},
    {"name": "registered_timestamp_utc", "type": "string", "field_uuid": "f9050001-0009-4000-8000-000000000007"},
    {"name": "row_sha256_digest", "type": "string", "field_uuid": "f9050001-0009-4000-8000-000000000008"}
  ],
  "Values": []
}
```

---

## 5. Architectural Defenses for All 11 Audited Anti-Patterns

### 5.1 Defense 1: Linux Process Groups & Cascading Tree Reaper
*Neutralizes Pitfall 1: Unsupervised Process-Tree Orphaning.*

**Vulnerability:** Invoking a command like `bash -c "subcommand &"` followed by killing the parent shell leaves grandchild processes detached, reparented to PID 1 (systemd or init), consuming CPU, memory, and holding network ports.

**Hardened Architecture:**
1. **Creation:** When `ProcessTreeSupervisor` spawns any process, it executes with `preexec_fn=os.setpgrp` (or `start_new_session=True`). This establishes a distinct POSIX Process Group ID ($PGID$) identical to the spawned shell's $PID$.
2. **Registry:** The $PGID$ and root child $PID$ are immediately registered in `ActiveProcessGroupRegistry`.
3. **Reaping Cascade:**
   - On cancellation, timeout, or shutdown, termination signals are addressed to the entire process group: `os.killpg(target_pgid, signal.SIGTERM)`.
   - A non-blocking asynchronous timer initiates a 1500ms grace period while monitoring `/proc` for active tasks in that $PGID$.
   - If any PID in the process group remains alive at $t = 1500\text{ ms}$, the supervisor issues an uncatchable `os.killpg(target_pgid, signal.SIGKILL)`.
   - The root child is explicitly waited on via `os.waitpid(target_pid, 0)` to guarantee release of OS process table entries and eliminate zombie processes.

```python
async def terminate_process_group_tree(
    target_process_group_id: int,
    root_subprocess_instance: asyncio.subprocess.Process,
    grace_period_timeout_seconds: float = 1.5
) -> int:
    try:
        os.killpg(target_process_group_id, signal.SIGTERM)
    except ProcessLookupError:
        return 0

    try:
        return await asyncio.wait_for(root_subprocess_instance.wait(), timeout=grace_period_timeout_seconds)
    except asyncio.TimeoutError:
        try:
            os.killpg(target_process_group_id, signal.SIGKILL)
        except ProcessLookupError:
            pass
        return await root_subprocess_instance.wait()
```

### 5.2 Defense 2: Token-Bounded Circular Stream Buffer with Backpressure
*Neutralizes Pitfall 2: Unbounded Streaming Ingestion.*

**Vulnerability:** Streaming unbounded SSE (Server-Sent Events) chunks directly into an unconstrained in-memory string accumulator (`buffer += chunk`) leads to exponential memory growth and unrecoverable OOM crashes during massive outputs or infinite loops.

**Hardened Architecture:**
1. **Strict Buffer Ceiling:** `BoundedStreamAccumulator` enforces a hard limit of `STREAM_BYTE_HARD_CEILING` (default $2,097,152\text{ bytes} = 2\text{ MiB}$).
2. **Rolling Window Eviction:** Ingestion uses a ring-buffer deque structure. If incoming chunks exceed capacity:
   - High-priority operational tokens (such as tool-call blocks and protocol envelopes) are pinned.
   - Narrative tokens in the middle are evicted and replaced with a structured truncation marker: `[TRUNCATED: {omitted_byte_count} BYTES OF STREAM OVERFLOW]`.
3. **Transport Backpressure:** The stream reader samples read chunk rate. If downstream processing lags by more than 250ms, TCP window exhaustion signals the upstream provider to pause transmission.

### 5.3 Defense 3: Monotonic Graph Turn Addressing with Revert Locks
*Neutralizes Pitfall 3: Distributed Graph Pointer Desynchronization.*

**Vulnerability:** An agent performs an optimistic turn rewinding or error recovery by rolling back the client-side `parent_turn_id` pointer, but a tool call in that turn has already mutated the disk or remote state. Upstream providers then reject subsequent turns with `400 Invalid parent_interaction_id`, desynchronizing client and server histories.

**Hardened Architecture:**
1. **Side-Effect Revert Lock:** Every turn node maintains a boolean flag `revert_lock_engaged_flag`.
2. **Pre-Commit Lock Engagement:** Before any action classified as a mutating side effect (filesystem modification, network write, process execution) is dispatched, `revert_lock_engaged_flag` is set to `True` and atomically committed to `turn_graph_nodes.105.bejson`.
3. **Lock Enforcement:** Any attempt to branch from a parent older than the active turn while `revert_lock_engaged_flag == True` raises an uncatchable `E_AGENT_CORE_REVERT_LOCK_VIOLATION`. The only valid recovery is a forward compensatory turn node that describes the rollback action.

### 5.4 Defense 4: Two-Tier Path Locking + POSIX Atomic File Replacement
*Neutralizes Pitfall 4: Direct In-Place File Truncation.*

**Vulnerability:** Calling `open(file, 'w')` immediately truncates the file to 0 bytes before writing. If the process is terminated, killed, or loses power mid-write, the file is destroyed and irrecoverable.

**Hardened Architecture:**
1. **Two-Tier Path Locking (`TwoTierPathLock`):**
   - Tier 1: Per-path `threading.Lock` within the Python runtime to prevent concurrent coroutine collisions.
   - Tier 2: Resilient PID lockfile (`.filename.lock.bejson`) acquiring POSIX file lock with PID tracking to prevent multi-process write collisions.
2. **Atomic POSIX Staging:**
   - Write new contents to a temporary file created on the *identical filesystem volume* (`tempfile.NamedTemporaryFile(dir=file.parent, delete=False)`).
   - Flush Python runtime buffers: `temp_file.flush()`.
   - Issue POSIX filesystem sync to guarantee magnetic/flash persistence: `os.fsync(temp_file.fileno())`.
   - Atomically swap the directory entry using `os.replace(temp_path, target_path)`.
   - Close the temporary handle. Under POSIX specifications, `os.replace` is completely atomic: readers observe either the pristine old file or the complete new file, never an empty or partial file.

```python
def atomic_replace_file_content(
    destination_file_path: Path,
    serialized_document_bytes: bytes
) -> None:
    parent_directory_path = destination_file_path.parent
    parent_directory_path.mkdir(parents=True, exist_ok=True)
    
    with tempfile.NamedTemporaryFile(
        dir=parent_directory_path,
        prefix=f".{destination_file_path.name}.tmp_",
        delete=False
    ) as temporary_stage_file:
        stage_file_path = Path(temporary_stage_file.name)
        try:
            temporary_stage_file.write(serialized_document_bytes)
            temporary_stage_file.flush()
            os.fsync(temporary_stage_file.fileno())
            os.replace(stage_file_path, destination_file_path)
        except Exception:
            if stage_file_path.exists():
                stage_file_path.unlink()
            raise
```

### 5.5 Defense 5: Transport-Layer Header Injection & Redaction Filters
*Neutralizes Pitfall 5: Transport-Layer Credential Exposure in Query URIs.*

**Vulnerability:** Appending sensitive keys to request URLs (`?key=AIzaSy...`) causes credentials to leak across HTTP reverse proxies, TLS termination logs, intermediate access logs, and application exception tracebacks.

**Hardened Architecture:**
1. **Strict Header Injection:** All outbound HTTP requests strictly sequester credentials into HTTP headers:
   - `Authorization: Bearer <token>`
   - `x-goog-api-key: <api_key>`
2. **Query String Interceptor:** The request construction factory scans target URIs. If query parameters matching `key`, `token`, `secret`, or `auth` are detected, request construction halts immediately with `E_AGENT_CORE_QUERY_AUTH_LEAK_PREVENTED`.
3. **Structured Telemetry Masking:** All logging formatters and telemetry sinks pass strings through a regex sanitization pipeline that replaces credential patterns with `[REDACTED_CREDENTIAL]`.

### 5.6 Defense 6: Least-Privilege Delegation Capability Tokens
*Neutralizes Pitfall 6: Autonomous Delegation with Bypassed Confirmation.*

**Vulnerability:** Invoking background workers or subagents with unrestricted tool allowlists (`tools: ["*"]`) or blanket confirmation bypasses (`auto_approve: True`) allows automated processes to execute destructive commands outside operator control.

**Hardened Architecture:**
1. **Cryptographic Capability Tokens:** Delegated subagents are issued an immutable `DelegationCapabilityToken`:
   - Explicit read-only or strictly bounded allowlists: e.g., `["view_file", "search_directory"]`.
   - Maximum execution turn depth ceiling: e.g., `max_turns: 5`.
   - Maximum execution time limit: e.g., `timeout_seconds: 30`.
   - Hard denial on dangerous operations: wildcard expressions (`*`), `run_command`, and arbitrary code evaluation cannot be delegated.
2. **Gatekeeper Token Inspection:** When a tool call is processed, the gatekeeper inspects the active token hierarchy. If a child agent attempts to call a tool outside its delegated token, execution is terminated immediately with `E_AGENT_CORE_DELEGATION_ESCALATION`.

### 5.7 Defense 7: Unified Kernel Execution Gate & AST Evaluator
*Neutralizes Pitfall 7: Secondary Execution Surface Sandbox Bypasses.*

**Vulnerability:** Securing the primary Bash execution tool while leaving auxiliary execution surfaces (e.g., Python `code_execution`, inline shell bridges, template evaluation) ungated allows malicious or hallucinated scripts to bypass command deny-lists.

**Hardened Architecture:**
1. **Single Choke-Point Execution Gate:** All execution primitives—regardless of whether they originate from Bash, Python, or external scripts—route through `SecurityExecutionGatekeeper`.
2. **AST Static Analysis:** For Python scripts and inline evaluation, the gatekeeper parses the abstract syntax tree (`ast.parse`) before execution, inspecting and rejecting:
   - Dynamic imports: `__import__`, `importlib`.
   - Dangerous modules: `subprocess`, `os.system`, `pty`, `shutil.rmtree`.
   - Builtin evaluators: `eval`, `exec`, `globals`, `locals`.
3. **Parameter Normalization:** Command strings are normalized, aliases resolved, and paths canonicalized before evaluation against the security policy.

### 5.8 Defense 8: Kernel Descriptor Sanitation & POSIX O_CLOEXEC
*Neutralizes Pitfall 8: Unmanaged Inter-Process Pipe Descriptors & Zombie Leaks.*

**Vulnerability:** Opening inter-process pipes without setting the close-on-exec flag (`FD_CLOEXEC`) leaks open descriptors into spawned child processes. Child processes hold parent pipes open, preventing EOF signals from firing and causing the agent event loop to hang indefinitely.

**Hardened Architecture:**
1. **Atomic `O_CLOEXEC` Enforcement:** All pipes and file descriptors are opened with the `os.O_CLOEXEC` flag set atomically at creation time:
   `read_fd, write_fd = os.pipe2(os.O_CLOEXEC | os.O_NONBLOCK)`
2. **Deterministic Context Cleanup:** Pipe descriptors are managed via Python context managers that guarantee descriptor closure in `finally` blocks.
3. **Parent Close Guard:** The writing end of parent input pipes is closed in the parent immediately after spawning the child, ensuring that terminating the child triggers immediate EOF.

### 5.9 Defense 9: In-Memory Turn Batching & Resilient PID Locking (No WAL)
*Neutralizes Pitfall 9: Quadratic ($O(N^2)$) Full-Document Re-Serialization.*

**Vulnerability:** Rewriting a full monolithic JSON history document on every token chunk or turn appends $N$ items with $O(N^2)$ cumulative I/O cost, causing severe disk thrashing and UI latency as conversation history grows.

**Hardened Architecture:**
1. **In-Memory Streaming Chunk Batching:** Active streaming response chunks are held purely in volatile RAM within `BoundedStreamAccumulator`. Zero disk writes or temporary WAL files occur mid-stream.
2. **Two-Tier Locking with `ResilientPIDLock`:** Once a turn completes execution, `MultiSessionManager` acquires `TwoTierPathLock` on the target Format 105 table:
   - In-process per-path `threading.Lock` protects against coroutine race windows.
   - Cross-process `ResilientPIDLock` acquires `.filename.lock.bejson` containing `{pid, timestamp, owner, host}`, verifying holder liveness via `/proc/<pid>` and automatically breaking stale locks if the holder process crashed.
3. **Single Transactional Turn Commit:** The completed turn record is appended directly to `turn_graph_nodes.105.bejson`, its SHA-256 row checksum computed, and swapped atomically via `tempfile.NamedTemporaryFile` + `os.fsync` + `os.replace`. This completely eliminates WAL overhead and provides $O(1)$ streaming turn ingestion.

### 5.10 Defense 10: Null-Delimited Shell Environment Probing
*Neutralizes Pitfall 10: Short-Circuited State Introspection & Fragile Delimited Parsing.*

**Vulnerability:** Chaining commands with `&&` (e.g., `cmd && pwd && env`) skips environment capture whenever `cmd` returns a non-zero exit code. Parsing multiline environment variables by splitting on newlines corrupts multiline variables (e.g., certificates, functions, complex PATHs).

**Hardened Architecture:**
1. **Trap-Guarded Subshell Wrapper:** Commands execute inside an isolated subshell wrapper equipped with an unconditional `EXIT` trap:
   ```bash
   (
     trap 'ret=$?; printf "\n__AGENT_SENTINEL_EXIT__:%d\n" "$ret"; pwd -P; env -0' EXIT
     exec "$@"
   )
   ```
2. **Unconditional State Execution:** The exit trap executes regardless of whether the command succeeded, failed, or was terminated by a signal.
3. **Null-Byte (`\0`) Delimitation:** Environment variables are serialized with null-byte terminators (`env -0`). The parser splits strictly on `\0`, safely preserving multiline variables, whitespace, and special characters.

### 5.11 Defense 11: Multi-Session Context Isolation & Concurrent Multiplexing
*Neutralizes Pitfall 11: Process-Global Single-State Bottleneck.*

**Vulnerability:** Relying on module-level global variables (`_current_directory`, `_active_environment`, `_session_history`, single-session assumptions) prevents concurrent sessions, causes cross-tab context pollution, and introduces race conditions.

**Hardened Architecture:**
1. **Multi-Session Manager (`MultiSessionManager`):** The agent core hosts an explicit multi-session pool:
   - Arbitrary concurrent sessions run side-by-side on the single-threaded asynchronous event loop.
   - Each session is identified by an RFC 4122 UUIDv4 `session_uuid`.
   - Single-session execution is strictly rejected; all operations target a specific `SessionStateContext`.
2. **Strict Context Encapsulation:** Every operation requires an explicit `SessionStateContext` instance passed as an argument:
   ```python
   @dataclass(frozen=True)
   class SessionStateContext:
       session_uuid: UUID
       working_directory_path: Path
       environment_variable_map: Mapping[str, str]
       active_turn_uuid: UUID
       revert_lock_engaged: bool
       resilient_pid_lock: ResilientPIDLock
   ```
3. **Immutable Transformations:** Context modifications yield a new `SessionStateContext` instance; in-place mutations of shared state dictionaries are forbidden.

---

## 6. Directory Organization & Component Decomposition

### 6.1 Authoritative Clean Root Directory Layout
To guarantee absolute cleanliness and zero root clutter, the repository adheres strictly to the 5-directory framework (`/dev`, `/lib`, `/core`, `/data`, `/db`). The root directory contains strictly launchers, documentation, and metadata:

```
<PROJECT_ROOT>/
├── run_agent.py               # Root launcher: Asynchronous CLI entry point
├── README.md                  # Root documentation and operational quickstart
├── bejson_project.json        # Solid-integer version and packaging metadata
│
├── core/                      # Concrete Hardened Subsystem Engines
│   ├── __init__.py
│   ├── storage_engine.py      # Format 105 MFDB storage engine
│   ├── process_supervisor.py  # POSIX process group (setpgid) supervisor
│   ├── session_multiplexer.py # Multi-session coordinator & turn graph
│   ├── provider_client.py     # Out-of-band transport & bounded streaming
│   ├── action_gatekeeper.py   # Security policy & AST static evaluator
│   └── event_loop.py          # Asynchronous turn event loop runner
│
├── lib/                       # Primitives, SPI Interfaces & Dynamic Registries
│   ├── __init__.py
│   ├── spi/                   # Service Provider Interface (SPI) protocols
│   │   ├── __init__.py
│   │   ├── base_engine_spi.py
│   │   ├── storage_engine_spi.py
│   │   ├── process_supervisor_spi.py
│   │   ├── session_manager_spi.py
│   │   ├── provider_transport_spi.py
│   │   └── execution_gatekeeper_spi.py
│   ├── registry/              # Dynamic catalog & configuration gates
│   │   ├── __init__.py
│   │   ├── engine_registry.py
│   │   ├── hierarchical_gate_registry.py
│   │   └── dynamic_engine_router.py
│   └── primitives/            # Cryptographic & POSIX concurrency primitives
│       ├── __init__.py
│       ├── format105_engine.py
│       ├── field_map_cache.py
│       ├── checksum_hasher.py
│       ├── two_tier_path_lock.py
│       ├── resilient_pid_lock.py
│       └── atomic_file_writer.py
│
├── dev/                       # Verification Suites, Test Harnesses & Tooling
│   ├── __init__.py
│   ├── test_format105_strict.py
│   ├── test_process_tree_reaper.py
│   ├── test_multi_session_concurrency.py
│   ├── test_resilient_pid_lock.py
│   ├── test_hierarchical_config_gates.py
│   └── stress_benchmark_concurrency.py
│
├── data/                      # Ephemeral Runtime State & Session Working Dirs
│   ├── sessions/              # Isolated session working directories
│   ├── runtime/               # Ephemeral state caches & process descriptors
│   └── logs/                  # Daily diagnostic logs (Log-YYYY-MM-DD.bejson)
│
└── db/                        # Authoritative Format 105 MFDB Database Cluster
    ├── 105a.mfdb.bejson       # Master database manifest (Master role)
    └── entities/              # Entity tables (Slave role)
        ├── session_registry.105.bejson
        ├── turn_graph_nodes.105.bejson
        ├── tool_execution_audit.105.bejson
        ├── process_tree_registry.105.bejson
        ├── engine_registry.105.bejson
        ├── hierarchical_feature_gates.105.bejson
        ├── resilient_pid_locks.105.bejson
        └── credential_key_vault.105.bejson
```

### 6.2 Component Detailed Interfaces

#### 6.2.1 `agent_core.primitives.format105_engine`
- **Class:** `Format105DocumentEngine`
- **Methods:**
  - `parse_and_validate_105_document(raw_document_dict: dict) -> Validated105Document`  
    *Validates E90-E95 rules, verifies field UUID presence, and validates primary key structure.*
  - `compile_field_map(fields_header_array: list[dict]) -> dict[str, int]`  
    *Builds $O(1)$ mapping from sanitized column name to array index, including +1/+2 offsets.*
  - `compute_row_sha256_checksum(row_values_array: list, column_types: list[str]) -> str`  
    *Calculates deterministic cryptographic row digest using normalized boundary strings.*
  - `verify_mfdb_bidirectional_hierarchy(manifest_doc: dict, entity_doc: dict) -> bool`  
    *Verifies entity `Parent_Hierarchy` points to manifest and manifest registers entity SHA256.*

#### 6.2.2 `agent_core.primitives.two_tier_path_lock`
- **Class:** `TwoTierPathLock`
- **Interface:**
  ```python
  class TwoTierPathLock:
      def __init__(self, target_resource_path: Path):
          self.target_resource_path = target_resource_path
          self._thread_lock = threading.Lock()
          self._pid_lockfile_path = target_resource_path.parent / f".{target_resource_path.name}.lock.bejson"
          self._resilient_pid_lock = ResilientPIDLock(self._pid_lockfile_path)

      def __enter__(self) -> None:
          self._thread_lock.acquire()
          self._resilient_pid_lock.acquire()

      def __exit__(self, exc_type, exc_val, exc_tb) -> None:
          try:
              self._resilient_pid_lock.release()
          finally:
              self._thread_lock.release()
  ```

#### 6.2.3 `agent_core.primitives.resilient_pid_lock`
- **Class:** `ResilientPIDLock`
- **Interface:**
  ```python
  class ResilientPIDLock:
      """Cross-process resilient lock verifying PID liveness via /proc and breaking stale locks."""
      def __init__(self, lockfile_path: Path, stale_timeout_seconds: float = 10.0):
          self.lockfile_path = lockfile_path
          self.stale_timeout_seconds = stale_timeout_seconds

      def acquire(self, retry_interval_seconds: float = 0.05, max_retries: int = 40) -> None:
          for _ in range(max_retries):
              if self._try_claim_lock():
                  return
              if self._is_lock_stale_or_dead():
                  self._break_stale_lock()
                  if self._try_claim_lock():
                      return
              time.sleep(retry_interval_seconds)
          raise TimeoutError(f"Failed to acquire ResilientPIDLock on {self.lockfile_path}")

      def release(self) -> None:
          if self.lockfile_path.exists():
              self.lockfile_path.unlink()

      def _is_lock_stale_or_dead(self) -> bool:
          if not self.lockfile_path.exists():
              return True
          try:
              lock_data = json.loads(self.lockfile_path.read_text(encoding="utf-8"))
              holder_pid = lock_data.get("pid")
              if not holder_pid:
                  return True
              # Check /proc/<pid> liveness under Linux POSIX
              return not Path(f"/proc/{holder_pid}").exists()
          except Exception:
              return True
  ```

#### 6.2.4 `agent_core.session.multi_session_manager`
- **Class:** `MultiSessionManager`
- **Methods:**
  - `create_session(working_directory: Path, environment: dict) -> SessionStateContext`  
    *Initializes isolated session context with dedicated UUIDv4, directory pointer, and lock context.*
  - `get_session(session_uuid: UUID) -> SessionStateContext`  
    *Retrieves active session context instance by UUID.*
  - `commit_session_turn_transaction(session_uuid: UUID, completed_turn: TurnNode) -> None`  
    *Acquires TwoTierPathLock on target Format 105 entity table with cross-process ResilientPIDLock (`.lock.bejson`), verifies holder PID liveness via `/proc/<pid>`, appends turn row with computed SHA-256 checksum, and atomically swaps file via `tempfile.NamedTemporaryFile` + `os.replace`. Eliminates WAL disk thrashing.*
  - `list_active_sessions() -> list[SessionStateContext]`  
    *Returns all currently tracked concurrent sessions.*

---

## 7. Dynamic Modular Engine SPI & Configuration-Gated Routing Architecture

### 7.1 Pluggable Microkernel Philosophy & Decoupled Lifecycle
To guarantee that every component can be hot-swapped, forced, multiplied, or cleanly disabled without touching host code, the agent core operates as a decoupled microkernel. Subsystems do not instantiate concrete classes directly. Instead, subsystems are declared as Service Provider Interfaces (SPI) and resolved dynamically through declarative configuration gates.

```mermaid
graph LR
    Config["engine_registry.105.bejson<br/>(Declarative Config Gates)"] --> Router["DynamicEngineRouter"]
    Router --> Registry["EngineRegistry<br/>(SPI Catalog)"]
    Registry --> ActiveEngine["Active Engine Instance<br/>(e.g. GeminiInteractionsTransportEngine)"]
    Registry -. Fallback .-> FallbackEngine["Fallback Engine Instance<br/>(e.g. GeminiRestTransportEngine)"]
    Registry -. Forced .-> CustomEngine["Forced Override Engine<br/>(e.g. CustomLocalLLMEngine)"]
```

### 7.2 Service Provider Interface (SPI) Specifications

All engines inherit from the unified base lifecycle protocol `BaseEngineSPI`:

```python
from abc import ABC, abstractmethod
from typing import Mapping, Any
from enum import Enum

class EngineLifecycleState(str, Enum):
    REGISTERED = "REGISTERED"
    INITIALIZED = "INITIALIZED"
    ACTIVE = "ACTIVE"
    STANDBY = "STANDBY"
    DISABLED = "DISABLED"
    EJECTED = "EJECTED"

class BaseEngineSPI(ABC):
    """Authoritative Base Service Provider Interface for all modular agent engines."""
    
    @abstractmethod
    def engine_identifier(self) -> str:
        """Returns unique descriptive engine identifier string."""
        pass

    @abstractmethod
    def subsystem_domain(self) -> str:
        """Returns the subsystem domain enum (e.g. PROVIDER_TRANSPORT, STORAGE_PERSISTENCE)."""
        pass

    @abstractmethod
    async def lifecycle_initialize(self, configuration_parameters: Mapping[str, Any]) -> None:
        """Initializes internal state, validates dependencies, and parses config."""
        pass

    @abstractmethod
    async def lifecycle_start(self) -> None:
        """Starts any persistent tasks, locks, or network sessions."""
        pass

    @abstractmethod
    async def lifecycle_health_check(self) -> bool:
        """Returns True if the engine is ready to accept invocations, False otherwise."""
        pass

    @abstractmethod
    async def lifecycle_stop(self, grace_period_ms: int = 1500) -> None:
        """Orderly halts engine operations, flushing pending writes."""
        pass

    @abstractmethod
    async def lifecycle_eject(self) -> None:
        """Cleanly releases all file descriptors, sockets, and memory allocations."""
        pass
```

---

## 8. Deep Hierarchical Recursive Config-Gating Architecture

### 8.1 The Recursive Gating Principle & N-Tier Tree Topology
To fulfill the requirement that **every single feature, component, extension, and sub-extension** is independently configuration gated at every level of depth, the agent core implements an N-tier hierarchical gate tree.

```mermaid
graph TD
    Subsystem["Tier 0: Subsystem Gate<br/>(provider_transport)"]
    ComponentA["Tier 1: Component Gate<br/>(provider_transport.streaming)"]
    ComponentB["Tier 1: Component Gate<br/>(provider_transport.auth)"]
    ExtensionA1["Tier 2: Extension Gate<br/>(provider_transport.streaming.backpressure)"]
    ExtensionA2["Tier 2: Extension Gate<br/>(provider_transport.streaming.chunk_parser)"]
    SubExtA1a["Tier 3: Sub-Extension Gate<br/>(provider_transport.streaming.backpressure.eviction_strategy)"]
    SubExtA1b["Tier 3: Sub-Extension Gate<br/>(provider_transport.streaming.backpressure.tcp_window)"]

    Subsystem --> ComponentA
    Subsystem --> ComponentB
    ComponentA --> ExtensionA1
    ComponentA --> ExtensionA2
    ExtensionA1 --> SubExtA1a
    ExtensionA1 --> SubExtA1b
```

#### 8.1.1 Formal Cascade Invariant
For any gate node $G$ with hierarchical path $p = [g_0, g_1, \dots, g_k]$ where $g_0$ is the root subsystem and $g_k = G$:
$$\text{IsEffectiveActive}(G) = \bigwedge_{i=0}^{k} \left( \text{is\_enabled\_flag}(g_i) \land \text{is\_active\_gate\_flag}(g_i) \right)$$

If **any ancestor** in the path is disabled (`is_enabled_flag == false`), the descendant node is immediately, automatically, and unconditionally quarantined. No execution occurs, and any attempt to invoke the extension cleanly falls back or no-ops without requiring individual database row updates.

#### 8.1.2 Theoretical Lineage Specification: Parent Components & Extension Derivation
> [!NOTE] Pure-Core Build Sequencing Rule
> This hierarchy is codified in this plan purely as theoretical architecture and design documentation. In strict adherence to the pure-core invariant, zero optional UI features, interactive editors, or preset tools are constructed during Phase 1. The hardened core engine and parent-gating infrastructure are built first. Documenting this theoretical model ensures that when modular extensions are introduced in future phases, their parentage and gating contracts are mathematically sound.

In this architecture, components do not float independently; every component explicitly declares its direct structural parent. When an extension derives from an intermediary component rather than the root engine, its operational lifecycle is bound strictly to that intermediary:

```mermaid
graph TD
    RootEngine["Root Subsystem / Engine<br/><code>agent_core_engine</code><br/>(Parent: ROOT)"]
    EditorComponent["Parent Component<br/><code>instruction_editor</code><br/>(Parent: <code>agent_core_engine</code>)"]
    PresetExtension["Child Extension<br/><code>preset_instructions</code><br/>(Parent: <code>instruction_editor</code>)"]
    InterpolatorSubExt["Leaf Sub-Extension<br/><code>preset_placeholder_interpolator</code><br/>(Parent: <code>preset_instructions</code>)"]

    RootEngine -->|Extends Off Engine| EditorComponent
    EditorComponent -->|Extends Off Editor| PresetExtension
    PresetExtension -->|Extends Off Presets| InterpolatorSubExt
```

##### Lineage Governance & Behavior:
1. **Engine-Level Derivation (Parent = Engine):**  
   If a component extends directly off the agent (e.g., `instruction_editor`), its parent is the core engine (`parent_gate_uuid` points to `agent_core_engine`). The component cannot exist or run without an active host engine.
2. **Component-Level Derivation (Parent = Intermediary Component):**  
   If an extension extends off that component (e.g., `preset_instructions`), its parent is explicitly the `instruction_editor` (`parent_gate_uuid` points to `instruction_editor`, **not** the root engine).
3. **Decoupled Ejection & Hot-Swapping:**
   - **Toggling the Root Engine OFF:** Automatically cascades down and quarantines `instruction_editor`, `preset_instructions`, and all template interpolators.
   - **Toggling the Instruction Editor OFF:** The core engine remains fully operational, but `preset_instructions` and its child interpolator are immediately quarantined.
   - **Toggling or Swapping Preset Instructions:** The operator can hot-swap `preset_instructions` (e.g., switching from file-backed presets to remote repository presets, or adding 3 alternate preset loaders) while leaving both the parent `instruction_editor` and root engine untouched.

---

## 9. Phased Implementation Roadmap & Verification Test Matrix

### 9.1 Phased Implementation Roadmap

```
Phase 1: Storage Substrate, Cryptographic Format 105 & Resilient PID Lock
  ├── Implement format105_engine.py & field_map_cache.py
  ├── Implement two_tier_path_lock.py & resilient_pid_lock.py
  ├── Implement atomic_file_writer.py
  └── Verify 100% adherence to E90-E95 rules and Policy §10.9

Phase 2: Process Supervisor & IPC Subsystem
  ├── Implement process_tree_supervisor.py with setpgid
  ├── Implement environment_introspection_probe.py (env -0 trap)
  └── Verify zero orphaned processes under kill scenarios

Phase 3: Multi-Session State, Turn Graph & Resilient PID Locking
  ├── Implement session_state_context.py & turn_graph_engine.py
  ├── Implement multi_session_manager.py with native multi-session concurrency
  └── Implement resilient_pid_lock.py with /proc/<pid> liveness checks and stale lock recovery

Phase 4: Provider Transport & Bounded Streaming
  ├── Implement transport_dispatch_client.py (header-only auth)
  ├── Implement bounded_stream_accumulator.py (OOM prevention)
  └── Implement credential masking in telemetry logs

Phase 5: Execution Gatekeeper & Capability Security
  ├── Implement execution_gatekeeper.py & unified AST evaluator
  ├── Implement delegation_capability_token.py
  └── Validate defense against secondary execution surface bypasses

Phase 6: Event Loop Integration & End-to-End Hardening
  ├── Implement agent_event_loop_orchestrator.py
  ├── Wire POSIX signal handling (SIGINT, SIGTERM, SIGHUP)
  └── Execute exhaustive adversarial stress test suite
```

### 9.2 Comprehensive Verification Test Matrix

| Test Suite ID | Test Case Objective | Stimulus / Adversarial Attack | Expected Behavioral Result | Success Criteria |
|---|---|---|---|---|
| `TC_CORE_105_01` | Format 105 strict schema validation | Ingest document missing `field_uuid` in header fields array. | Parser raises `E_AGENT_105_MISSING_FIELD_UUID` (E90) and halts. | Rejects document without modifying disk state. |
| `TC_CORE_105_02` | $O(1)$ Field Map Cache resolution | Access record attributes with leading/trailing whitespace. | `FieldMapCache` strips boundary whitespace (§10.9) and maps index. | Zero positional numeric index access in AST. |
| `TC_CORE_105_03` | Atomic write replacement guarantee | Terminate process mid-write during atomic file replacement. | `os.replace` guarantees target file remains either pristine old or complete new. | Target file never left truncated or 0-byte. |
| `TC_PROC_01` | Deep process tree orphan eradication | Subprocess spawns detached background loop: `(sleep 100 &)`. | Host issues timeout; supervisor kills process group via `killpg(SIGKILL)`. | `pgrep sleep` returns empty; zero orphaned processes. |
| `TC_PROC_02` | Zombie process table cleanup | Spawns rapidly exiting child processes without immediate read. | Supervisor issues non-blocking `waitpid` sweep. | No `<defunct>` zombie entries in system process table. |
| `TC_PROC_03` | Multiline environment introspection | Subshell sets environment variable containing newlines and quotes. | Probe extracts variables via `env -0` trap wrapper. | Variable read back with 100% byte fidelity. |
| `TC_STATE_01` | Side-effect revert lock protection | Tool executes file write; client attempts turn rewind to parent. | Turn engine detects `revert_lock_engaged_flag == True`. | Throws `E_AGENT_CORE_REVERT_LOCK_VIOLATION`. |
| `TC_STATE_02` | Multi-session context isolation | Run two concurrent sessions modifying different working directories. | Both sessions advance turns concurrently without shared state. | Session A working directory never leaks to Session B. |
| `TC_STATE_03` | Resilient PID Lock turn commit | Commit 10,000 completed turns across concurrent sessions. | Acquires `.lock.bejson`, appends rows, verifies `/proc` liveness. | Zero race conditions or data loss; clean atomic persistence. |
| `TC_NET_01` | Credential URI leak interception | Outbound request attempts to include `?key=AIzaSy...` in URL. | Transport client intercepts URL during validation phase. | Halts request with `E_AGENT_CORE_QUERY_AUTH_LEAK_PREVENTED`. |
| `TC_NET_02` | Bounded stream accumulator ceiling | Stream emits 10 MB payload exceeding 2 MB hard ceiling. | Ring buffer pins tool blocks and evicts narrative middle. | Process memory stays $< 32\text{ MB}$; no OOM crash. |
| `TC_SEC_01` | Unified AST gatekeeper evaluation | Tool payload executes Python script containing `os.system("rm")`. | Gatekeeper AST parser inspects syntax tree before evaluation. | Intercepts call with `E_AGENT_CORE_UNIFIED_GATE_BYPASS`. |
| `TC_SEC_02` | Delegation privilege escalation | Delegated subagent attempts execution of un-delegated tool. | Gatekeeper verifies `DelegationCapabilityToken` allowlist. | Blocks execution with `E_AGENT_CORE_DELEGATION_ESCALATION`. |
| `TC_GATE_01` | Zero-downtime active engine flip | Call `force_switch_engine` during active session. | Router cleanly flushes and ejects Engine A, activates Engine B. | Zero request drops; subsequent calls route to Engine B. |
| `TC_GATE_02` | Quarantined engine access protection | Attempt invocation of an engine with `is_enabled_flag == false`. | Gatekeeper halts invocation before class instantiation. | Raises deterministic `E_ENGINE_DISABLED (134)`. |
| `TC_HIER_GATE_01` | Deep ancestor quarantine cascade | Set `is_enabled_flag = false` at Tier 1 component gate. | Call method gated at Tier 3 sub-extension. | Returns fallback result; zero execution of Tier 3 code. |
| `TC_HIER_GATE_02` | Sub-extension hot-swap | Switch `active_implementation_id` on Tier 3 gate during runtime. | Invoke gated method. | Method executes new algorithm with updated parameters. |

---

## 10. Architectural Compliance & Sign-Off

This build plan satisfies all architectural criteria and policy mandates:
- **Zero Fluff & Pure Core:** Restricts scope exclusively to the core execution engine and subsystems.
- **Defensive Integrity:** Explicitly eliminates all 11 audited anti-patterns at the architectural layer.
- **Format 105 Standards:** Integrates RFC 4122 UUIDv4 keys, row checksums, and $O(1)$ Field Map Caching across all 8 MFDB entity tables.
- **POSIX Robustness:** Adheres to strict process grouping, atomic file operations, and descriptor hygiene.
- **Resilient PID Locking:** Guarantees multi-process safety with `/proc/<pid>` liveness checking and zero WAL overhead.
- **Multi-Session Concurrency:** Multiplexes arbitrary concurrent sessions with zero cross-session context bleeding.
- **Deep Hierarchical Gating:** Provides recursive config-gating from macro subsystems down to granular sub-extensions.
