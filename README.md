# Modern Agent Design (V10109-PKG113)
- **Domains**: `[global, document, python, data_bejson, libraries_105]`

Modern Agent is a modular, config-routed, security-hardened terminal execution runtime. It integrates HMAC-authenticated capability tokens, a fail-closed Gatekeeper, supervised subprocess containment, content-addressed multi-shard storage with cryptographic hash chaining, swappable provider transports, and a BEJSON 105 Context Bubble engine with built-in profiles.

---

## Table of Contents

- [Architectural Overview](#architectural-overview)
- [System Architecture Diagram](#system-architecture-diagram)
- [Core Invariants & Security Boundaries](#core-invariants--security-boundaries)
- [Layer 1 & 2: Primitives & Capability Security](#layer-1--2-primitives--capability-security)
  - [Gatekeeper & HMAC Capability Tokens](#gatekeeper--hmac-capability-tokens)
  - [Workspace Confinement](#workspace-confinement)
- [Layer 3: Process Containment & Supervision](#layer-3-process-containment--supervision)
  - [ProcessSupervisor & Subreaper Isolation](#processsupervisor--subreaper-isolation)
  - [Probe Channel & Sentinel Verification](#probe-channel--sentinel-verification)
- [Layer 4: Swappable Provider Transports](#layer-4-swappable-provider-transports)
  - [Native Function Call Channel](#native-function-call-channel)
  - [Strict XML Action Tag Channel](#strict-xml-action-tag-channel)
  - [AI_Core Integration & Key Rotation](#ai_core-integration--key-rotation)
- [Context Bubble & Built-In Profile](#context-bubble--built-in-profile)
  - [Context Bubble Allotment Allocation](#context-bubble-allotment-allocation)
  - [Core Necessity Instructions](#core-necessity-instructions)
  - [Built-In Modern Agent Profile (Format 105)](#built-in-modern-agent-profile-format-105)
- [Layer 5: Multi-Session Event Loop & Sharded Storage](#layer-5-multi-session-event-loop--sharded-storage)
  - [Turn Lifecycle & Orchestration](#turn-lifecycle--orchestration)
  - [Multi-Shard Storage & SHA-256 Hash Chaining](#multi-shard-storage--sha-256-hash-chaining)
  - [Two-Tier Concurrency Locking](#two-tier-concurrency-locking)
- [Layer 6: Centralized Constants & Categorized Configuration Gates](#layer-6-centralized-constants--categorized-configuration-gates)
  - [Discriminator Taxonomies](#discriminator-taxonomies)
  - [Config Gates Reference Matrix](#config-gates-reference-matrix)
- [CLI Reference & Usage](#cli-reference--usage)
  - [Command Flags](#command-flags)
  - [Operational Examples](#operational-examples)
- [Deterministic Exit Codes](#deterministic-exit-codes)
- [Testing & Verification](#testing--verification)
- [Dependencies & Installation](#dependencies--installation)
- [License & Attribution](#license--attribution)

---

## Architectural Overview

Modern Agent is built upon a 6-tier modular architecture designed for terminal automation environments:

1. **Layer 1: Primitives & Schemas**: Immutability helpers, atomic file operations, resilient PID-based path locks, row digests, and BEJSON 105 format validation.
2. **Layer 2: Action Containment & Gatekeeper**: Request schema validation, HMAC token generation, path sandboxing, and authorized tool execution.
3. **Layer 3: Process Supervision**: Asynchronous subprocess launching, process groups (`os.setsid`), subreaper reparenting (`PR_SET_CHILD_SUBREAPER`), bounded output byte caps, and probe channels.
4. **Layer 4: Provider Transport**: Pluggable provider communications supporting native Gemini REST API tool calls or strict XML action tag tokenization, backed by key rotation and circuit breakers.
5. **Layer 5: Session & Storage**: Deterministic turn execution, audit logging, multi-shard event ledgers, and tamper-evident SHA-256 cryptographic hash-chains.
6. **Layer 6: Composition Root & Registry**: Dynamic component resolution, centralized constants, categorized configuration gates, and unified CLI command dispatch.

---

## System Architecture Diagram

```mermaid
flowchart TD
    CLI["run_agent.py / MultiSessionOrchestrator"] --> Router["ComponentRouter / ModularConfig"]
    Router --> Provider["ProviderStack (DefaultProviderTransport / AICoreTransport)"]
    Router --> Session["SessionManager (State Machine & Audit Trail)"]
    Router --> Storage["StorageStack (Multi-Shard Ledger & Hash-Chain)"]
    
    subgraph ProviderLayer ["Provider & Context Bubble Layer"]
        Bubble["ContextBubblePreParser (7 Allotments)"] --> CoreNec["Core Necessity Instructions"]
        Bubble --> Profile["Modern Agent Profile (105 AI_Profile_v2)"]
        Bubble --> Preprocessor["AIPreprocessor"]
        Preprocessor --> Provider
    end

    subgraph ActionLayer ["Containment & Execution Layer"]
        Provider --> Dispatcher["Turn Loop Dispatcher"]
        Dispatcher --> Gatekeeper["Gatekeeper (HMAC Capability Token)"]
        Gatekeeper --> ToolExec["ToolExecutor (read, write, exec, list)"]
        ToolExec --> Supervisor["ProcessSupervisor (bwrap / setsid / subreaper)"]
        Supervisor --> Probe["ProbeChannel (Sentinel Verification)"]
    end

    subgraph PersistenceLayer ["Persistence Layer"]
        Dispatcher --> ShardWriter["MultiShardStorage"]
        ShardWriter --> Shards["Indexed Turn Shards (.105a.bejson)"]
        ShardWriter --> Chain["SHA-256 Hash Chain Verification"]
    end
```

---

## Core Invariants & Security Boundaries

The runtime enforces non-negotiable operational invariants across all subsystems:

- **Fail-Closed Execution**: Any schema invalidity, unrecognized tool name, malformed tag, or missing HMAC token aborts turn execution immediately with typed error codes.
- **Workspace Confinement**: All file reads, writes, and directory listings are strictly confined to the declared workspace directory; attempts to traverse outside via symlinks or relative references are rejected.
- **Process Isolation**: Every subprocess is assigned its own process group (`setpgid`). When timeouts or cancellations trigger, the entire tree (`killpg`) is terminated cleanly with zero orphan processes.
- **Tamper-Evident Ledgers**: Session turns are recorded into multi-shard BEJSON stores with cryptographic SHA-256 forward hash chains linking previous turns.
- **Zero-SQL Architecture**: All persistent state, configuration, session turns, and registries conform strictly to BEJSON 104a and 105 schemas without relational database daemons.

---

## Layer 1 & 2: Primitives & Capability Security

### Gatekeeper & HMAC Capability Tokens

Tool requests generated by the model are never executed directly. Every candidate action must pass through the Gatekeeper:

1. **Schema Validation**: The argument payload is validated against the tool's strict schema contract.
2. **Confinement Audit**: Target file paths are canonicalized and verified to reside inside the authorized workspace.
3. **Single-Use Capability Minting**: The Gatekeeper issues an HMAC-SHA256 capability token containing a unique decision ID, tool name, argument hash, and expiry window.
4. **ToolExecutor Verification**: `ToolExecutor` validates the single-use token against the argument payload before invoking the underlying engine. Once consumed, the token is invalidated.

### Workspace Confinement

Workspace confinement is enforced at path resolution time:
- Symbolic links resolving outside the root workspace are rejected.
- Normalization strips `..` traversal sequences before evaluation.
- Commands executing in `bash` run with the working directory set to the workspace root.

---

## Layer 3: Process Containment & Supervision

### ProcessSupervisor & Subreaper Isolation

When executing terminal commands, `ProcessSupervisor` coordinates isolation:
- **Process Group Separation**: Commands launch with `start_new_session=True` (`os.setsid`) to isolate terminal signals.
- **Subreaper Reparenting**: When supported on Linux platforms, `PR_SET_CHILD_SUBREAPER` is requested to ensure child processes spawned by shell scripts do not escape termination.
- **Stream Overflows & Timeouts**: Subprocess stdout and stderr are ingested through asynchronous accumulators enforcing strict line-length caps and total payload byte ceilings. Exceeding limits halts the process group cleanly.

### Probe Channel & Sentinel Verification

For persistent or interactive commands, `ProbeChannel` writes a cryptographically randomized 32-hex sentinel token into the command pipeline. The channel monitors execution until the sentinel token is acknowledged or an execution deadline expires, guaranteeing deterministic command lifecycle state.

---

## Layer 4: Swappable Provider Transports

Modern Agent supports multiple provider transports selectable via configuration:

| Transport | Component Class | Capabilities |
|---|---|---|
| **DefaultProviderTransport** | `RestProviderTransport` | Native REST client for Gemini with custom backoff, circuit breaking, and secure key resolution. |
| **AICoreTransport** | `AICoreProviderTransport` | Uses vendored `AI_Core` (Release 301) for model aliasing, API key rotation across rate limits (429/503), and native function calling. |

### Native Function Call Channel

Selected with `provider_tool_channel = native`:
- Provider requests pass tool declarations as structured function declarations.
- Model returns structured function call candidates with JSON argument payloads.
- Wire passthrough parts are preserved and echoed back across turns for strict multi-turn fidelity.

### Strict XML Action Tag Channel

Selected with `provider_tool_channel = xml` and `provider_action_tags_enabled = true`:
- Intended for text-only models or fallback provider routes.
- Enforces strict XML tags: `<exec>`, `<read_file>`, `<write_file>`, `<list_dir>`.
- Payloads must use CDATA enclosures; entity decoding is disabled.
- Fenced code blocks, blockquotes, inline backticks, and `<tool_output>` blocks are inert.
- Any malformed, truncated, or nested tag immediately fails the entire turn (Error 257).

### AI_Core Integration & Key Rotation

When utilizing `AICoreTransport`:
- Tool loop execution in `AI_Core` is bypassed (`tool_loop_enabled=False`); tool execution remains exclusively under Gatekeeper supervision.
- Key rotation monitors HTTP 429, 401, and 503 response codes, cycling through available API keys in `secureenv_file.json` with backoff timers.

---

## Context Bubble & Built-In Profile

Modern Agent incorporates a BEJSON 105 Context Bubble engine (`ContextBubblePreParser`) integrated into `AIPreprocessor`.

### Context Bubble Allotment Allocation

The Context Bubble allocates prompt budget across registered allotments up to the system ceiling (`BUBBLE_MAX_ALLOTMENTS = 8`):

| Allotment | Rank | Budget % | Refresh Mode | Directive Purpose |
|---|---|---|---|---|
| **core_necessity_instructions** | 1 | 15.0% | Stable | Fundamental workspace confinement, security constraints, and fail-closed rules. |
| **profile** | 2 | 20.0% | Stable | Selected agent profile, job contract, archetype, and operational instructions. |
| **persistent_policy** | 3 | 10.0% | Stable | Standing policy instructions loaded from `Persistent_Policy.md`. |
| **attachments** | 4 | 25.0% | Turn | Active attached files and structured `<file_modification>` return protocols. |
| **context** | 5 | 15.0% | Stable | Silent background learning documents (absorbed silently; never quoted). |
| **url_context** | 6 | 5.0% | Stable | Readable web URL import content. |
| **chat_history** | 7 | 10.0% | Turn (End) | Rolling multi-turn conversation history with bounded token limits. |

### Core Necessity Instructions

Stored in `data/context/Core_Necessity_Instructions.md` and compiled into rank 1 of the Context Bubble:
- Strict workspace confinement boundaries.
- Gatekeeper HMAC capability token validation on every action.
- Process supervisor output caps and timeout bounds.
- Ground truth verification against live filesystem state.
- BEJSON 105 structural preservation and audit trail requirements.

### Built-In Modern Agent Profile (Format 105)

Modern Agent provides a built-in Format 105 `AI_Profile_v2` document (`data/profiles/modern_agent.105.bejson`):
- **Name**: `Modern_Agent`
- **Archetype**: `Autonomous_System_Executor`
- **Job**: `Systems_Engineer`
- **Specialty**: `["Process_Supervision", "Workspace_Confinement", "Tool_Orchestration", "BEJSON_105_Integrity"]`
- **Affective & Temper Features**: **Completely Disabled**. `Starting_Temper`, `Stability`, `Irritations`, and `Pleasures` are bypassed to ensure 100% deterministic, emotionless, technical execution without temper drift.

---

## Layer 5: Multi-Session Event Loop & Sharded Storage

### Turn Lifecycle & Orchestration

The multi-session event loop (`MultiSessionOrchestrator`) manages turn progression:
1. Intake user request and retrieve session state from storage.
2. Inbound preprocessor evaluates the Context Bubble and injects allotments into system instructions.
3. Provider transport dispatches prompt to model.
4. Model tool requests are mapped, authorized by Gatekeeper, and dispatched through ToolExecutor.
5. Tool results are appended to messages; iteration loops continue up to the turn iteration cap (default: 16).
6. Narrative response and execution metrics are serialized into turn records.

### Multi-Shard Storage & SHA-256 Hash Chaining

Session logs are partitioned across multi-shard stores:
- Each shard contains a fixed row capacity (e.g. 50 turns).
- Upon reaching capacity, the shard is sealed and a cryptographic SHA-256 digest is generated.
- Subsequent shards record the previous shard's seal hash, creating an immutable forward hash chain.
- Oversized payloads automatically spill to content-addressed blob storage.

### Two-Tier Concurrency Locking

State modifications enforce two-tier synchronization:
1. **In-Memory Async Locks**: Prevent concurrent coroutine interleaving within the event loop.
2. **Resilient PID File Locks**: Ensure operating system process boundaries are synchronized with automatic stale-lock recovery.

---

## Layer 6: Centralized Constants & Categorized Configuration Gates

All configuration options and magic numbers are centralized in `agent_core/lib_bejson_modern_agent_constants.py` and categorized by explicit field discriminators in `config/config.json`.

### Discriminator Taxonomies

| Discriminator | Category Purpose |
|---|---|
| `SUBSYSTEM` | Master domain activators enabling or disabling major runtime stacks. |
| `COMPONENT` | Component resolution routing defining which class implements an interface. |
| `SECURITY` | Confinement, sanitization, token signing, and environment scrubbing gates. |
| `PROVIDER` | Network transports, model aliases, action tag channels, and Context Bubble toggles. |
| `STORAGE` | Persistence parameters, shard sealing, hash chains, and locking strategies. |
| `EXECUTION` | Event loop depths, signal handlers, and tool iteration ceilings. |

### Config Gates Reference Matrix

| Gate Key | Discriminator | Default | Description |
|---|---|---|---|
| `subsystem.storage.enabled` | `SUBSYSTEM` | `true` | Master gate for multi-shard storage subsystem. |
| `subsystem.process.enabled` | `SUBSYSTEM` | `true` | Master gate for process supervision subsystem. |
| `subsystem.session.enabled` | `SUBSYSTEM` | `true` | Master gate for session management state machine. |
| `subsystem.provider.enabled` | `SUBSYSTEM` | `true` | Master gate for provider transport stack. |
| `gate.security.containment_enforced` | `SECURITY` | `true` | Enforces strict directory confinement on file actions. |
| `gate.security.gatekeeper_tokens_enforced` | `SECURITY` | `true` | Mandates HMAC capability tokens for tool execution. |
| `gate.security.environment_scrubbing_enabled` | `SECURITY` | `true` | Scrubs sensitive credentials from subprocess environments. |
| `gate.provider.circuit_breaker_enabled` | `PROVIDER` | `true` | Trips circuit breaker after repeated provider failures. |
| `gate.provider.query_leak_guard_enabled` | `PROVIDER` | `true` | Rejects URLs containing auth tokens in query parameters. |
| `gate.provider.free_models_pull_enabled` | `PROVIDER` | `true` | Enables caching free model catalogs from OpenRouter. |
| `gate.provider.context_bubble_enabled` | `PROVIDER` | `true` | Enables BEJSON 105 Context Bubble engine. |
| `gate.storage.payload_blob_spill_enabled` | `STORAGE` | `true` | Spills oversized payloads to content-addressed blobs. |
| `gate.storage.shard_sealing_enabled` | `STORAGE` | `true` | Seals shards and calculates SHA-256 hash chains at cap. |
| `gate.storage.two_tier_locking_enabled` | `STORAGE` | `true` | Enforces async lock + ResilientPIDLock two-tier sync. |
| `gate.execution.signal_handlers_enabled` | `EXECUTION` | `false` | Installs OS signal handlers for graceful event loop exit. |
| `gate.execution.tool_loop_bound_enforced` | `EXECUTION` | `true` | Enforces maximum tool loop iterations per turn. |

---

## CLI Reference & Usage

### Command Flags

```
usage: run_agent.py [-h] [--prompt TEXT] [(configured via config/config.json) ID] [--config]
                    [(configured via config/config.json)] [(configured via config/config.json)] [--version]
                    [--pull-free-models] [(configured via config/config.json) DIR]
                    [(configured via config/config.json) {rest,aicore}] [(configured via config/config.json) MODEL]
                    [(configured via config/config.json) {native,xml}]
```

| Flag | Parameter | Description |
|---|---|---|
| `--prompt` | `TEXT` | Dispatches a single execution turn with the provided prompt text. |
| `(configured via config/config.json)` | `ID` | Binds execution to an existing session identifier or resumes state. |
| `--config` | *None* | Prints effective configuration values and categorized gate states. |
| `(configured via config/config.json)` | *None* | Performs schema validation and discriminator checks on `config.json`. |
| `(configured via config/config.json)` | *None* | Reports storage shard metrics, active sessions, and provider status. |
| `--version` | *None* | Displays runtime package version, package number, and schema version. |
| `--pull-free-models` | *None* | Pulls and caches the free model catalog from OpenRouter into `data/free_models/`. |
| `(configured via config/config.json)` | `DIR` | Sets the confinement root directory for tool execution (default: current directory). |
| `(configured via config/config.json)` | `TYPE` | Selects provider transport (`rest` or `aicore`). |
| `(configured via config/config.json)` | `MODEL` | Specifies provider model alias (e.g. `Gemini_3_6_Flash`). |
| `(configured via config/config.json)` | `CHANNEL` | Selects tool transport format (`native` or `xml`). |

### Operational Examples

**1. Inspect Runtime Configuration & Categorized Gates:**
```bash
python3 run_agent.py --config
```

**2. Validate Config Schema & Discriminators:**
```bash
python3 run_agent.py (configured via config/config.json)
```

**3. Execute a Confined Workspace Action:**
```bash
python3 run_agent.py (configured via config/config.json) ./workspace --prompt "Inspect repository files and compile project tests"
```

**4. Pull Free Model Catalog:**
```bash
python3 run_agent.py --pull-free-models
```

---

## Deterministic Exit Codes

Modern Agent adheres to deterministic process exit codes:

| Exit Code | Classification | Description |
|---|---|---|
| `0` | `SUCCESS` | Normal completion; all actions executed and validated cleanly. |
| `10` | `PATH_CONFINEMENT_ERROR` | Workspace boundary violation or invalid filesystem path. |
| `20` | `AUTH_OR_SECURITY_ERROR` | Missing credentials, HMAC token mismatch, or Gatekeeper rejection. |
| `30` | `SCHEMA_OR_CONFIG_ERROR` | Invalid BEJSON schema, malformed config JSON, or unknown discriminator. |
| `40` | `PROCESS_CONTAINMENT_ERROR`| Subprocess timeout, non-zero command failure, or stream overflow. |
| `50` | `PROVIDER_TRANSPORT_ERROR` | Provider network failure, circuit breaker open, or retry exhaustion. |

---

## Testing & Verification

The test suite covers 161 automated unit and integration tests across 13 phases:

```bash
python3 -m unittest discover -s dev/tests -v
```

### Test Suite Structure

- `test_phase1_primitives.py`: Atomic file operations, path locks, and row digests.
- `test_phase2_action_containment.py`: Gatekeeper capability tokens and path confinement.
- `test_phase3_process_supervisor.py`: Subprocess groups, timeouts, and byte limits.
- `test_phase4_provider_transport.py`: Gemini REST client, retries, and backoff.
- `test_phase5_storage_and_shards.py`: Multi-shard storage and SHA-256 forward chains.
- `test_phase6_event_loop.py`: MultiSessionOrchestrator turn lifecycles.
- `test_phase7_ai_core_adapter.py`: AICoreProviderTransport, key rotation, and tool loop gates.
- `test_phase8_action_tags.py`: Strict XML action tag parser, inert regions, and fuzz tests.
- `test_phase9_ai_core_e2e.py`: Native and XML end-to-end multi-turn execution.
- `test_phase12_constants_and_gates.py`: Centralized constants, discriminator schemas, and ModularConfig.
- `test_phase13_context_bubble_and_profile.py`: Context Bubble allotments, Core Necessity instructions, and temper-disabled built-in profile.

---

## Dependencies & Installation

### Requirements
- **Python**: `>= 3.10`
- **Operating System**: Linux / Android Termux ARM64
- **Core Standard Library**: `asyncio`, `hashlib`, `hmac`, `json`, `os`, `pathlib`, `re`, `shutil`, `sys`, `time`, `uuid`

### Installation
Clone the repository and verify configuration:
```bash
git clone https://github.com/boehnenelton/Modern_Agent.git
cd Modern_Agent
python3 dev/tools/make_vendor_manifest.py
python3 -m unittest discover -s dev/tests
```

---

## License & Attribution

Licensed under the **PolyForm Noncommercial License 1.0.0** (`PolyForm-Noncommercial-1.0.0`).

**Author & Architect**:
- Elton Boehnen
- Email: `boehnenelton2024@gmail.com`
- Web: `https://boehnenelton2024.pages.dev`
- GitHub: `https://github.com/boehnenelton`
- Relational ID: `0c8f6c1e-2b7a-4d41-9a53-5e1d7f0b6a92`

## CLI Surface (`run_agent.py`, V10109-PKG117)

Supported flags:
- `--version`, `--register`, `--config`, `--list-engines`, `--reset --yes`, `--pull-free-models`, `--prompt "<text>"`
- Tier 7 HUD flags: `--hud {auto,mobile,desktop,desktop-textual,headless}`, `--hud-format {text,ndjson}`, `--alt-screen {default,always,never}`, `--hud-replay <ledger.105a.bejson>`, `--strict-hud`

## Tier 7 HUD & Context Bubble Notes
- Tier 7 (`subsystem.hud`) is a router-native presentation microkernel (38 active SPI slots, 46 catalog entries, 4 core telemetry wrappers, 9 panel slots, and BEJSON 105a `hud_replay` ledger).
- Context Bubble (`config/context_bubble.105a.bejson`) defines 7 allotments summing to 115% with `Normalize_Baselines: true`.
- Verified baseline + HUD test suite: `python3 -m unittest discover -s dev/tests -p "test_*.py"` (219 tests passing).

---

## Release Update (`V10110-PKG142`, 2026-12-20)

Current tracker state (`bejson_project.json`): **`V10110-PKG142`** (`Versioned_UUID`: `c979c031-d0ea-4e18-b90d-f1a6042428d8`).

### Re-Vendored Libraries (`libraries_105 V5.9.25-PKG167`, Release 320)
- Refreshed `lib/Core/`, `lib/AI_Core/`, `lib/AI_Extensions/`, and `lib/Job/` from `libraries_105 V5.9.25-PKG167`.
- Added 4 files under `lib/AI_Core/`:
  - `lib_bejson_AI_Core_client_geminiagents.py`
  - `tests/test_ai_core_geminiagents.py`
  - `tests/data/agent_sse_golden.json`
  - `tests/data/regen_agent_sse_golden.mjs`
- Updated 16 files in `lib/AI_Core/` and 6 files in `lib/Core/`.
- Regenerated `lib/VENDOR_MANIFEST.105a.bejson` (`101` tracked files, source pinned to `PKG167`).

### Verification & Additional Test Suites
- Aligned `dev/tests/test_phase7_ai_core_adapter.py` with `PKG167` 3x inner `503` retries (`291/291` passing under `-W error::ResourceWarning`).
- Added PKG139–141 audit & hygiene test suites under `dev/tests/`:
  - `test_pkg139_resource_leaks.py`
  - `test_pkg140_resilience_audit.py`
  - `test_pkg141_static_hygiene.py`
- Added roadmap document: `dev/Modern_Agent_PKG140_PKG145_Implementation_Plan.md`.

