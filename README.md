<!-- Domains: [global, docs, python, bejson105, agent_harness] -->
# Modern Agent Design (`Modern_Agent_Design`)

**Release:** `V10110-PKG159`  
**Author:** Elton Boehnen (`boehnenelton2024@gmail.com` | `boehnenelton2024.pages.dev` | `github.com/boehnenelton`)  
**Data Standard:** BEJSON `105` / `105a` & MFDB `v1.40` (vendored `libraries_105 V5.9.25 PKG167`, Release `320`)  
**Verification Baseline:** `349/349` tests passing (`-W error::ResourceWarning`), `198/198` canonical domain headers `ok`, `0` missing public annotations, `0` `print()` calls in `agent_core/`, `80/80` BEJSON files valid.

`Modern_Agent_Design` is a config-routed, fail-closed agent runtime engineered for deterministic local execution, strict workspace confinement, hash-chained session persistence, declarative BEJSON MFDB lifecycle hooks, domain-scoped governance, and multi-surface operation across terminal HUDs, headless CLI, Flask HTTP API, and autonomous heartbeat loops.

---

## Table of Contents

1. [Design Philosophy & Core Invariants](#1-design-philosophy--core-invariants)
2. [High-Level Architecture](#2-high-level-architecture)
3. [Repository Layout](#3-repository-layout)
4. [Quick Start & Installation](#4-quick-start--installation)
5. [Entrypoints & CLI Reference](#5-entrypoints--cli-reference)
6. [Configuration & BEJSON / MFDB Persistence](#6-configuration--bejson--mfdb-persistence)
7. [7-Tier Engine Architecture & Hot-Swap Registry](#7-7-tier-engine-architecture--hot-swap-registry)
8. [Core Subpackages Reference (`agent_core/`)](#8-core-subpackages-reference-agent_core)
9. [Built-In Tools Catalog (34 Tools)](#9-built-in-tools-catalog-34-tools)
10. [Gatekeeper, Read-Only Plan Mode & Containment](#10-gatekeeper-read-only-plan-mode--containment)
11. [Declarative BEJSON MFDB v1.40 Lifecycle Hooks](#11-declarative-bejson-mfdb-v140-lifecycle-hooks)
12. [Canonical Domain Registry & Header Governance (29 Domains)](#12-canonical-domain-registry--header-governance-29-domains)
13. [Tier 7 HUD & Operator Slash Commands](#13-tier-7-hud--operator-slash-commands)
14. [Provider Transport, Interactions API & Free Models](#14-provider-transport-interactions-api--free-models)
15. [Five-Stage Pre-Call Context Compaction](#15-five-stage-pre-call-context-compaction)
16. [Service Layer, Heartbeat Runner & Autonomous FSM](#16-service-layer-heartbeat-runner--autonomous-fsm)
17. [Flask HTTP Wrapper & API Endpoints (15 Routes)](#17-flask-http-wrapper--api-endpoints-15-routes)
18. [Security Model & Red-Team Hardening Summary](#18-security-model--red-team-hardening-summary)
19. [Backup, Checkpointing, Diff & Rollback System](#19-backup-checkpointing-diff--rollback-system)
20. [Session Checklist System](#20-session-checklist-system)
21. [Observability, Logging & Diagnostics](#21-observability-logging--diagnostics)
22. [Testing & Verification Suite (44 Test Modules)](#22-testing--verification-suite-44-test-modules)
23. [Packaging, Versioning & Vendored Libraries Policy](#23-packaging-versioning--vendored-libraries-policy)
24. [Release Lineage (`PKG143` - `PKG159`)](#24-release-lineage-pkg143---pkg159)
25. [Troubleshooting & Operational Notes](#25-troubleshooting--operational-notes)
26. [Known Limitations & Roadmap](#26-known-limitations--roadmap)

---

## 1. Design Philosophy & Core Invariants

`Modern_Agent_Design` is built around seven non-negotiable engineering invariants:

1. **Fail-Closed by Default:** Ambiguous permissions, unreadable killswitches, unknown domains, conflicting domain tags, missing workspace roots, control characters in target paths, and symlinks escaping the workspace always deny or halt rather than silently proceeding.
2. **Explicit Default-Mutating Tool Safety:** Every `ToolDeclaration` defaults to `is_read_only: bool = False`. Only explicitly allowlisted read-only tools bypass mutation restrictions during Read-Only Plan Mode (`/plan`).
3. **Config-Routed, Swappable Engines:** Core subsystems are wired through `config/config.json` and `config/engine_catalog.105a.bejson` via `agent_core/registry/` composers and validated against SPI contracts in `agent_core/spi/`.
4. **BEJSON-First Persistence:** Runtime configurations, registries, audit trails, hook definitions, hook execution logs, domain registries, checklists, backups, and transcript exports use strict BEJSON `105` / `105a` or MFDB `v1.40` schemas (`bejson_project.json` is the sole legacy `104a` project tracker exception).
5. **Least-Privilege Execution:** Shell hooks execute inside a new POSIX session (`start_new_session=True`) with a strict allowlisted environment (`_SAFE_HOOK_ENV_KEYS`), dropping host API keys, tokens, and loader-hijack variables (`LD_PRELOAD`, `PYTHONPATH`, `BASH_ENV`, `IFS`, etc.).
6. **Zero Unverified Output & Clean Hygiene:** Production modules under `agent_core/` maintain `0` `print()` statements, `0` bare `except:` clauses, `0` hardcoded user/system absolute paths, `100%` public function/method type annotations, and `0` `ResourceWarning`s under `python3 -W error::ResourceWarning`.
7. **Termux & Cross-Platform Portability:** Designed to run cleanly without root on Android Termux (including 57-column portrait terminals) as well as standard Linux and macOS environments using Python 3.10+ stdlib-first dependencies.

---

## 2. High-Level Architecture

The runtime separates interfaces, orchestration, tool execution, persistence, and UI rendering into clean, decoupled layers:

```text
+-------------------------------------------------------------------------+
|                           Entrypoint Surfaces                           |
|  run_agent.py | advanced_launcher.py | flask_wrapper.py | heartbeat_    |
|  (CLI / HUD)  | (Interactive Menu)   | (15 HTTP routes) | runner.py     |
+------------------------------------+------------------------------------+
                                     |
                                     v
+-------------------------------------------------------------------------+
|                  Service & Autonomous Control Layer                     |
|  agent_core/service/ (EngineService, HeartbeatRunner, Killswitch)       |
|  agent_core/autonomous/ (8-state FSM, VerifierJudge, VFS Checkpoints)   |
+------------------------------------+------------------------------------+
                                     |
                                     v
+-------------------------------------------------------------------------+
|                   Orchestrator & Compaction Layer                       |
|  agent_core/event_loop/ (MultiSessionOrchestrator, 5-Stage Compactor)   |
|  agent_core/session/ (SessionManager, Hash-Chained Audit, StateMachine) |
+------------------------------------+------------------------------------+
                                     |
            +------------------------+------------------------+
            v                                                 v
+-------------------------------+         +-------------------------------+
|       Provider Layer          |         |        Action Layer           |
|  agent_core/provider/         |         |  agent_core/action/           |
|  - AI_Core Transport          |         |  - Gatekeeper (PLAN_ONLY)     |
|  - Interactions API Transport |         |  - Capability Tokens          |
|  - Context Bubble & Profile   |         |  - Env Scrub & Containment    |
|  - Action Tags & Stream Acc.  |         |  - 34 Built-In Tool Handlers  |
|  - Free Model Discovery       |         |  - MFDB Lifecycle HookRunner  |
+-------------------------------+         |  - 29-Domain Registry         |
                                          |  - Workspace Backup/Rollback  |
                                          |  - BEJSON Session Checklist   |
                                          +---------------+---------------+
                                                          |
                                                          v
+-------------------------------------------------------------------------+
|                Process Supervision & Tier 7 HUD Layer                   |
|  agent_core/process/ (ProcessGroup, ProbeChannel, Inspector, Recorder)  |
|  agent_core/hud/ (Controller, Reducer, SlotRegistry, 25 Slash Commands) |
+------------------------------------+------------------------------------+
                                     |
                                     v
+-------------------------------------------------------------------------+
|                   Primitives, SPI & Vendored Core                       |
|  agent_core/spi/ (Interfaces & Contracts)                               |
|  agent_core/primitives/ (AtomicWriter, PathLock, RowDigest, Bootstrap)  |
|  lib/ (Vendored libraries_105 V5.9.25 PKG167, Release 320 - Immutable)  |
+-------------------------------------------------------------------------+
```

---

## 3. Repository Layout

```text
Modern_Agent/
|-- AGENTS.md                          # Workspace governance & reuse rules
|-- LICENSE                            # Project license
|-- README.md                          # Full-spectrum documentation (this file)
|-- bejson_project.json                # Project tracker (V10110-PKG159, 104a)
|-- run_agent.py                       # Primary CLI & interactive HUD entrypoint
|-- advanced_launcher.py               # Unified operator launcher
|-- flask_wrapper.py                   # HTTP/REST wrapper (15 API routes)
|-- heartbeat_runner.py                # Autonomous goal/heartbeat daemon CLI
|-- agent_core/                        # Core runtime package (12 subpackages)
|   |-- action/                        # Tools, Gatekeeper, Hooks, Domains, Backups
|   |-- autonomous/                    # 8-state FSM, VerifierJudge, VFS checkpoints
|   |-- engines/                       # Concrete swappable engine implementations
|   |-- event_loop/                    # Turn orchestrator & 5-stage compactor
|   |-- hud/                           # HUD bus/reducer/slots & slash commands
|   |-- primitives/                    # Atomic I/O, locking, digest, bootstrap
|   |-- process/                       # Process groups, probes, inspection
|   |-- provider/                      # AI_Core & Interactions API transports
|   |-- registry/                      # Config-driven composers & hot-swapper
|   |-- service/                       # EngineService & native HeartbeatRunner
|   |-- session/                       # Sessions, FSM, hash-chained audit trail
|   `-- spi/                           # Abstract contracts & data models
|-- config/                            # Runtime configs, profiles & Hooks MFDB
|   |-- config.json                    # Active engine & runtime routing config
|   |-- cognitive_core_gate.105a.bejson
|   |-- context_bubble.105a.bejson
|   |-- engine_catalog.105a.bejson
|   |-- hooks.105a.bejson              # Legacy single-file fallback hook config
|   |-- hud_slots.105a.bejson
|   |-- schema_registry.105a.bejson
|   |-- profiles/
|   |   |-- baseline_v1.105a.bejson
|   |   `-- hud_interactive.105a.bejson
|   `-- hooks/                         # BEJSON MFDB v1.40 Lifecycle Hooks DB
|       |-- 105a.mfdb.bejson           # Central MFDB manifest (8 entities)
|       `-- data/
|           |-- domains.bejson         # 29 canonical ecosystem domains
|           |-- hook_runs.bejson       # Append-only HookRun audit log
|           |-- pre_tool_use.bejson
|           |-- post_tool_use.bejson
|           |-- pre_compact.bejson
|           |-- session_start.bejson
|           |-- session_end.bejson
|           `-- on_stop.bejson
|-- backups/                           # Workspace backup root (runtime)
|-- data/                              # Persistent runtime BEJSON data
|-- db/                                # Persistent session/audit DB storage
|-- dev/
|   |-- change-log.md                  # Timestamped release ledger
|   |-- tests/                         # 44 unittest suites (349 tests)
|   `-- tools/                         # Developer & live smoke-test scripts
|-- docs/                              # Supplemental specs & design docs
|-- images/                            # Project assets
|-- lib/                               # Vendored libraries_105 V5.9.25 PKG167
|   |-- VENDOR_MANIFEST.105a.bejson    # SHA-256 manifest (101 entries)
|   |-- Core/
|   |-- AI_Core/
|   |-- AI_Extensions/
|   `-- Job/
`-- logs/                              # Rotating structured runtime logs
```

---

## 4. Quick Start & Installation

### Requirements

- Python `3.10+` (verified on Python `3.11`; portable to Termux Python `3.12` / `3.14`)
- POSIX shell environment (`/bin/sh`) for subprocess and hook execution
- Optional: `flask` for `flask_wrapper.py`, `textual` for the `desktop-textual` HUD engine

Core runtime execution, BEJSON/MFDB storage, Gatekeeper enforcement, Plan Mode, lifecycle hooks, domain registry governance, and all 34 built-in tools require **zero third-party SDKs** beyond the vendored `lib/` bundle.

### Verify Your Environment

```bash
# Check CLI version and confirm runtime loads cleanly
python3 run_agent.py --version

# Inspect all configured engines in config/engine_catalog.105a.bejson
python3 run_agent.py --list-engines

# Run the complete regression test suite with strict ResourceWarning gating
python3 -W error::ResourceWarning -m unittest discover -s dev/tests -p "test_*.py"
```

### Run a Single Prompt (Headless)

```bash
python3 run_agent.py --hud headless --prompt "List files and run /domains audit"
```

### Launch Interactive HUD

```bash
# Auto-select best HUD for current terminal size
python3 run_agent.py

# Explicit viewport modes
python3 run_agent.py --hud mobile
python3 run_agent.py --hud desktop
python3 run_agent.py --hud desktop-textual
python3 run_agent.py --hud headless
```

### Run the HTTP Wrapper

```bash
python3 flask_wrapper.py
```

### Run the Heartbeat Daemon

```bash
python3 heartbeat_runner.py --help
```

---

## 5. Entrypoints & CLI Reference

### `run_agent.py`

Primary CLI and interactive HUD entrypoint. Supported flags:

| Flag | Description |
|---|---|
| `--version` | Print current runtime version (`V10110-PKG159`) and exit. |
| `--register` | Register runtime metadata / project entry. |
| `--config <path>` | Load an alternate `config.json` path. |
| `--list-engines` | Display registered active and standby engines. |
| `--reset` | Reset local configuration/state to baseline defaults. |
| `--yes` | Non-interactive confirmation bypass for setup/reset prompts. |
| `--pull-free-models` | Discover and persist free-tier LLM models into BEJSON `105a`. |
| `--prompt <text>` | Execute a prompt directly (single-turn / headless mode). |
| `--hud <mode>` | Select HUD viewport (`mobile`, `desktop`, `desktop-textual`, `headless`). |
| `--hud-format <fmt>` | Specify HUD output formatting mode. |
| `--alt-screen` | Control terminal alternate-screen buffer behavior. |
| `--hud-replay <file>` | Replay a recorded HUD event transcript. |
| `--strict-hud` | Fail instead of falling back if requested HUD engine is unhealthy. |

### `advanced_launcher.py`

Interactive operator launcher for starting CLI/HUD sessions, Flask service mode, heartbeat goals, and diagnostics from a single unified menu.

### `flask_wrapper.py`

Thread-safe HTTP API wrapper exposing `ModernAgentEngineService`, session management, confirmation polling/resolution, heartbeat killswitch controls, autonomous loop invocation, and SSE/event polling across 15 routes.

### `heartbeat_runner.py`

Standalone autonomous runner driving `ModernAgentHeartbeatRunner` with fail-closed BEJSON `105a` killswitch verification (`VERSION = "V10110-PKG159"`).

---

## 6. Configuration & BEJSON / MFDB Persistence

`Modern_Agent_Design` enforces strict Integrity Era BEJSON (`105` / `105a`) and Multi-File Database (`MFDB v1.40`) standards across its persistent state.

### Key Configuration Artifacts (`config/`)

| File | Format | Purpose |
|---|---|---|
| `config/config.json` | JSON | Active subsystem engine bindings, thresholds, and runtime flags. |
| `config/engine_catalog.105a.bejson` | BEJSON `105a` | Registered engine implementations across tiers and slots. |
| `config/hud_slots.105a.bejson` | BEJSON `105a` | Tier 7 HUD panel/slot definitions and layout metadata. |
| `config/schema_registry.105a.bejson` | BEJSON `105a` | Canonical runtime schema registry. |
| `config/context_bubble.105a.bejson` | BEJSON `105a` | Context injection bubble configuration. |
| `config/cognitive_core_gate.105a.bejson` | BEJSON `105a` | Cognitive extension gate configuration. |
| `config/profiles/baseline_v1.105a.bejson` | BEJSON `105a` | Minimal baseline runtime profile. |
| `config/profiles/hud_interactive.105a.bejson` | BEJSON `105a` | Interactive terminal HUD profile. |
| `config/hooks/105a.mfdb.bejson` | MFDB `v1.40` | Central manifest for lifecycle hooks, domains, and run audits. |
| `config/hooks.105a.bejson` | BEJSON `105a` | Legacy single-file fallback (used only if MFDB manifest absent). |

### Hooks MFDB (`config/hooks/105a.mfdb.bejson`)

The Hooks MFDB runs with `MFDB_Version: "1.40"` and `Ref_Integrity: "true"`, managing 8 entity tables:

| Entity Name | Relative Path | Format | Role |
|---|---|---|---|
| `PreToolUseHook` | `data/pre_tool_use.bejson` | `105` | Pre-execution tool gate hooks (`block_on_timeout`, `domain_scope`). |
| `PostToolUseHook` | `data/post_tool_use.bejson` | `105` | Post-execution checks (`inject_stdout_to_model`, `domain_scope`). |
| `PreCompactHook` | `data/pre_compact.bejson` | `105` | Context compaction hooks (`min_token_pct`, `trigger_stage`, `domain_scope`). |
| `SessionStartHook` | `data/session_start.bejson` | `105` | Session start hooks (`inject_env_json`, `domain_scope`). |
| `SessionEndHook` | `data/session_end.bejson` | `105` | Session teardown hooks (`run_on_cancel`, `domain_scope`). |
| `OnStopHook` | `data/on_stop.bejson` | `105` | Final-reply verification hooks (`max_retry_loops`, `require_zero_exit`, `domain_scope`). |
| `DomainRegistry` | `data/domains.bejson` | `105` | 29 canonical ecosystem domains with aliases, boundaries, and conflicts. |
| `HookRun` | `data/hook_runs.bejson` | `105` | Append-only audit log of hook executions (`exit_code`, `duration_ms`, `timed_out`, `blocked`, `output_excerpt`, `executed_at`). |

---

## 7. 7-Tier Engine Architecture & Hot-Swap Registry

All runtime subsystems are resolved through `agent_core/registry/` composers and validated by `ComponentRouter`. When a primary engine fails `health_check()` (for example, a terminal is too small for `DesktopTextualHudEngine`), the router automatically falls back through the configured standby chain without crashing.

| Composer Module | Responsibility |
|---|---|
| `lib_bejson_modern_agent_action_composer.py` | Wires Gatekeeper, containment, env scrubber, tool executor, and hooks. |
| `lib_bejson_modern_agent_event_loop_composer.py` | Wires `MultiSessionOrchestrator` and `Compactor`. |
| `lib_bejson_modern_agent_hud_composer.py` | Wires viewport HUD engine (`mobile`, `desktop`, `desktop-textual`, `headless`). |
| `lib_bejson_modern_agent_process_composer.py` | Wires POSIX process group supervisor, probes, and recorder. |
| `lib_bejson_modern_agent_provider_composer.py` | Wires `AI_Core` or Interactions API transport and credentials. |
| `lib_bejson_modern_agent_session_composer.py` | Wires `SessionManager`, state machine, and hash-chained audit trail. |
| `lib_bejson_modern_agent_storage_composer.py` | Wires atomic writers, path locks, and shard persistence. |
| `lib_bejson_modern_agent_component_router.py` | Health-checked primary/fallback resolution across registered engines. |
| `lib_bejson_modern_agent_engine_switcher.py` | Safe hot-swapper permitting live engine changes while `IDLE`. |

Hot-swap an engine interactively:

```text
/engine <subsystem> <component> <class_path>
```

---

## 8. Core Subpackages Reference (`agent_core/`)

Every non-`__init__` module in `agent_core/` carries a canonical `# Domains: [...]` header and full public type annotations.

### `agent_core/action/` (16 modules)

- `lib_bejson_modern_agent_bejson_tools.py` - Native BEJSON `105`/`105a`/`105SF` create, inspect, validate, project, add-field, cell-update, add-row, and delete-row primitives.
- `lib_bejson_modern_agent_capability_tokens.py` - Scoped authorization tokens for confirmed tool calls.
- `lib_bejson_modern_agent_confinement_helpers.py` - Path confinement and symlink validation helpers.
- `lib_bejson_modern_agent_containment.py` - Execution containment boundary enforcement.
- `lib_bejson_modern_agent_domain_registry.py` - 29-domain canonical registry, alias normalization, conflict detection, Reuse-Before-Creation `propose_new_domain()`, symlink-safe header parser, repo-wide `audit_repo_domain_headers()`, and BEJSON `105a` audit writer.
- `lib_bejson_modern_agent_env_scrub.py` - Secret/unsafe environment variable scrubbing for tool subprocesses.
- `lib_bejson_modern_agent_gatekeeper.py` - Risk classification, confirmation gating, dry-run mode, `resolve_confined_path()`, and fail-closed `PLAN_ONLY` enforcement.
- `lib_bejson_modern_agent_hook_runner.py` - Declarative MFDB `v1.40` (and legacy `105a`) lifecycle hook loader, domain-filtered matcher, allowlisted POSIX subprocess runner, `HookRun` auditor, `set_hook_enabled_in_mfdb()`, `load_recent_hook_runs_from_mfdb()`, `reload()`, and confined `run_hook_by_id()`.
- `lib_bejson_modern_agent_seeded_hooks.py` - Extracted factory (`build_default_seeded_hooks()`) providing the 10 ready-to-enable, disabled-by-default domain-scoped lifecycle hooks.
- `lib_bejson_modern_agent_session_checklist.py` - Persistent BEJSON `105a` session checklist CRUD.
- `lib_bejson_modern_agent_tool_executor.py` - `BUILTIN_TOOL_DECLARATIONS` (34 tools), `ToolDeclaration` (`is_read_only: bool = False`), and execution dispatcher.
- `lib_bejson_modern_agent_tool_handlers.py` - `ToolExecutionContext`, core filesystem/bash/backup/diff handlers, `TOOL_HANDLERS` map, and re-exports for extracted submodules (`756` LOC).
- `lib_bejson_modern_agent_tool_handlers_bejson.py` - Extracted handlers for BEJSON CRUD, `verify_python_syntax`, and session checklist tools.
- `lib_bejson_modern_agent_tool_handlers_search.py` - Extracted handlers for `find_files`, `fuzzy_find`, `search_workspace_text`, `search_text`, and `count_matches`.
- `lib_bejson_modern_agent_tool_schemas.py` - Strict argument schemas for built-in tools.
- `lib_bejson_modern_agent_workspace_backup.py` - Pre-write backup snapshots, unified diffs, named checkpoints, and atomic restores.

### `agent_core/autonomous/` (4 modules)

- `lib_bejson_modern_agent_autonomous_fsm.py` - 8-state autonomous execution finite state machine.
- `lib_bejson_modern_agent_autonomous_schemas.py` - Typed state/result schemas persisted in BEJSON.
- `lib_bejson_modern_agent_verifier_judge.py` - Automated verification judge gating autonomous completion.
- `lib_bejson_modern_agent_vfs_checkpoints.py` - Workspace VFS snapshot creation and rollback recovery.

### `agent_core/event_loop/` (2 modules)

- `lib_bejson_modern_agent_event_loop.py` - `MultiSessionOrchestrator` driving turns, tool calls, lifecycle hooks, domain filtering, and compaction triggers.
- `lib_bejson_modern_agent_compactor.py` - Five-stage pre-call context compaction pipeline.

### `agent_core/hud/` (14 modules)

- `lib_bejson_modern_agent_hud_capabilities.py` - Terminal capability probing (size, color, alt-screen).
- `lib_bejson_modern_agent_hud_confirmation_bridge.py` - Interactive confirmation prompt bridging.
- `lib_bejson_modern_agent_hud_controller.py` - HUD event loop and command routing.
- `lib_bejson_modern_agent_hud_formatting.py` - Safe wrapping, badges, and width-bounded formatting (57-col Termux compatible).
- `lib_bejson_modern_agent_hud_init_args_factory.py` - Engine initialization argument factory.
- `lib_bejson_modern_agent_hud_logging_bridge.py` - Structured log forwarding to HUD slots.
- `lib_bejson_modern_agent_hud_redactor.py` - Secret/token redaction before HUD rendering.
- `lib_bejson_modern_agent_hud_reducer.py` - Pure state reducer driving HUD snapshots.
- `lib_bejson_modern_agent_hud_replay.py` - Deterministic HUD transcript replay.
- `lib_bejson_modern_agent_hud_slot_registry.py` - Panel/slot registration backed by `config/hud_slots.105a.bejson`.
- `lib_bejson_modern_agent_hud_terminal_guard.py` - Terminal state restoration (cursor/alt-screen cleanup).
- `lib_bejson_modern_agent_slash_commands.py` - Unified slash command parser, `SLASH_COMMAND_HELP`, core action handlers, and re-exports (`584` LOC).
- `lib_bejson_modern_agent_slash_governance.py` - Extracted `/plan`, `/hooks`, and `/domains` command handlers.
- `lib_bejson_modern_agent_slash_session_ops.py` - Extracted `/export` and `/compact` session helpers.

### `agent_core/primitives/` (9 modules)

- `lib_bejson_modern_agent_atomic_writer.py` - Crash-safe atomic temp-file + fsync + replace writes.
- `lib_bejson_modern_agent_config.py` - Hierarchical configuration loader.
- `lib_bejson_modern_agent_core_bootstrap.py` - Single import bridge to vendored `lib/Core` (`BEJSON_Core`, `MFDB_Core`, `MFDB_Validator`, including `mfdb_core_update_entity_record_105` and `mfdb_core_query_entity`).
- `lib_bejson_modern_agent_entity_documents.py` - Typed entity document helpers.
- `lib_bejson_modern_agent_path_lock.py` - Cross-process path locking.
- `lib_bejson_modern_agent_row_digest.py` - Deterministic row hashing for audit chaining.
- `lib_bejson_modern_agent_sanitizer.py` - Input sanitization and output encoding primitives.
- `lib_bejson_modern_agent_schema_registry.py` - Schema lookup and validation helpers.
- `lib_bejson_modern_agent_shard_writer.py` - Bounded append-only shard writer.

### `agent_core/process/` (4 modules)

- `lib_bejson_modern_agent_process_group.py` - Isolated POSIX process group spawning and `SIGKILL` group reaping.
- `lib_bejson_modern_agent_probe_channel.py` - Liveness/output probing channel.
- `lib_bejson_modern_agent_process_inspector.py` - Runtime process inspection helpers.
- `lib_bejson_modern_agent_process_recorder.py` - Execution telemetry recording.

### `agent_core/provider/` (8 modules)

- `lib_bejson_modern_agent_ai_core_transport.py` - Adapter to vendored `lib/AI_Core`.
- `lib_bejson_modern_agent_provider_transport.py` - Provider retry/backoff transport wrapper (HTTP 429/503 handling).
- `lib_bejson_modern_agent_action_tags.py` - Structured action-tag parser for tool dispatch.
- `lib_bejson_modern_agent_context_bubble.py` - Context bubble framing and injection.
- `lib_bejson_modern_agent_credentials.py` - Environment/key resolution with zero plaintext persistence.
- `lib_bejson_modern_agent_extensions_pipeline.py` - Cognitive extension pipeline adapter.
- `lib_bejson_modern_agent_free_models.py` - Free-tier model discovery persisted to `free_models.105a.bejson`.
- `lib_bejson_modern_agent_stream_accumulator.py` - Streaming delta accumulator.

### `agent_core/service/` (2 modules)

- `lib_bejson_modern_agent_engine_service.py` - Thread-safe `ModernAgentEngineService` facade bridging sync callers (Flask/Heartbeat) to async orchestrator (`version_tag = "V10110-PKG159"`).
- `lib_bejson_modern_agent_heartbeat.py` - Native `ModernAgentHeartbeatRunner` with fail-closed BEJSON `105a` killswitch verification.

### `agent_core/session/` (4 modules)

- `lib_bejson_modern_agent_session_manager.py` - Session lifecycle, workspace/cwd tracking, and message hydration.
- `lib_bejson_modern_agent_audit_trail.py` - Hash-chained append-only session audit records.
- `lib_bejson_modern_agent_reconciliation.py` - Crash recovery and state reconciliation.
- `lib_bejson_modern_agent_state_machine.py` - Session state transitions and concurrency guards.

### `agent_core/spi/` (2 modules)

- `lib_bejson_modern_agent_interfaces.py` - Core SPI protocols and immutable dataclasses (`ActionRequest`, `AuthorizationDecision`, `ToolExecutionResult`, `ProviderMessage`, etc.).
- `lib_bejson_modern_agent_hud_interfaces.py` - HUD protocols (`HudCommand`, `HudSnapshot`).

---

## 9. Built-In Tools Catalog (34 Tools)

All 34 built-in tools are declared in `BUILTIN_TOOL_DECLARATIONS` (`tool_executor.py`). The `Read-Only` column reflects the explicit `ToolDeclaration.is_read_only` boolean (`False` by default, allowing only the 16 `READ_ONLY_FS_TOOLS` during Plan Mode):

| Tool | Read-Only | Purpose |
|---|---|---|
| `bash` | No | Execute a POSIX shell command inside the confined session workspace. |
| `read_file` | Yes | Read UTF-8 text from a workspace file (optional line range). |
| `read_tail` | Yes | Stream and read the last N lines (default 40, max 500) of a workspace file. |
| `file_info` | Yes | Inspect path kind, byte size, UTC mtime, line count, and digest metadata. |
| `write_file` | No | Atomically write UTF-8 text to a workspace file (snapshots pre-write backup). |
| `append_file` | No | Atomically append UTF-8 text to a workspace file with backup snapshot. |
| `edit_file` | No | Surgically replace `old_text` with `new_text` in an existing workspace file. |
| `copy_file` | No | Copy a file within the confined workspace (snapshots overwritten destination). |
| `move_file` | No | Move or rename a file within the confined workspace. |
| `list_directory` | Yes | List directory entries inside the session workspace. |
| `tree_view` | Yes | Render a bounded recursive directory tree (depth <= 6, entries <= 300). |
| `find_files` | Yes | Glob-match files inside the session workspace (capped at 200 results). |
| `fuzzy_find` | Yes | Fuzzy-rank workspace paths by partial name/subsequence (capped at 100 results). |
| `search_text` | Yes | Search UTF-8 workspace files for regex or literal patterns. |
| `count_matches` | Yes | Count regex or literal occurrences per file and in total. |
| `make_dir` | No | Create a directory and missing parents inside the session workspace. |
| `delete_file` | No | Snapshot and delete a file inside the session workspace. |
| `diff_file` | Yes | Compute unified diff against the latest pre-write backup snapshot. |
| `list_backups` | Yes | List recent pre-write backup snapshots recorded in BEJSON. |
| `checkpoint` | No | Save a named rollback checkpoint referencing current backup state. |
| `restore_file` | No | Restore a file from a `backup_id` or roll back a named checkpoint. |
| `bejson_create` | No | Create a validated BEJSON `105a` file from `records_type` and `fields_json`. |
| `bejson_fields` | Yes | Inspect `Format_Version`, `Records_Type`, row count, and typed `Fields`. |
| `bejson_validate` | Yes | Validate a BEJSON `105`/`105a`/`105SF` file via vendored `BEJSON_Core`. |
| `bejson_columns` | Yes | Project selected columns and bounded row slices from a BEJSON file. |
| `bejson_add_field` | No | Backup, append a typed primitive field, and null-pad existing rows. |
| `bejson_set_value` | No | Backup, type-check, validate, and atomically update one BEJSON cell. |
| `bejson_add_row` | No | Pre-validate, backup, and atomically append a typed row. |
| `bejson_delete_row` | No | Pre-validate, backup, and atomically delete one row by 0-based `row_index`. |
| `verify_python_syntax` | Yes | Zero-execution `ast.parse` syntax check on a file or bounded directory. |
| `checklist_create` | No | Create a persistent BEJSON `105a` session checklist. |
| `checklist_add` | No | Append a task item to the active BEJSON `105a` session checklist. |
| `checklist_check` | No | Mark a checklist `task_id` complete (or reopen with `done=false`). |
| `checklist_view` | Yes | Display the active BEJSON `105a` session checklist and completion counts. |

---

## 10. Gatekeeper, Read-Only Plan Mode & Containment

`DefaultGatekeeper` (`agent_core/action/lib_bejson_modern_agent_gatekeeper.py`) enforces three orthogonal control planes on every tool call:

1. **Workspace Path Confinement:** `resolve_confined_path(ws_root, cwd, raw_path)` resolves symlinks and rejects any path escaping `ws_root`.
2. **Risk Threshold Confirmation:** Tools are classified as `READ_ONLY`, `MEDIUM`, `HIGH`, or `DYNAMIC` (`bash`). Operators adjust the confirmation gate live via `/gate [level]`.
3. **Dry-Run Mode (`/dryrun`):** Mutating tools simulate their action and return a `[DRY-RUN]` preview without modifying disk state.
4. **Read-Only Plan Mode (`/plan`):**
   - When enabled (`PLAN_ONLY`), **all mutating tools are denied fail-closed** except writes exclusively targeting `dev/active_plan.md`.
   - Only tools explicitly marked `is_read_only=True` may inspect the workspace while drafting the plan.
   - Unlock mutations with `/plan approve` or `/plan off`.

---

## 11. Declarative BEJSON MFDB v1.40 Lifecycle Hooks

Lifecycle hooks execute declaratively around agent events from `config/hooks/105a.mfdb.bejson` (falling back to `config/hooks.105a.bejson` only if the MFDB manifest is absent).

### Supported Events

| Event | MFDB Table | Trigger Point | Key Event Fields |
|---|---|---|---|
| `PreToolUse` | `PreToolUseHook` | Before tool execution | `matcher`, `block_on_timeout`, `domain_scope` |
| `PostToolUse` | `PostToolUseHook` | After tool execution | `matcher`, `inject_stdout_to_model`, `domain_scope` |
| `PreCompact` | `PreCompactHook` | Before context compaction | `min_token_pct`, `trigger_stage`, `domain_scope` |
| `SessionStart` | `SessionStartHook` | On session initialization | `inject_env_json`, `domain_scope` |
| `SessionEnd` | `SessionEndHook` | On session teardown | `run_on_cancel`, `domain_scope` |
| `OnStop` | `OnStopHook` | Before committing final reply | `max_retry_loops`, `require_zero_exit`, `domain_scope` |

### 10 Seeded Hooks (Disabled by Default)

All seeded hooks live in `agent_core/action/lib_bejson_modern_agent_seeded_hooks.py` and are persisted in `config/hooks/105a.mfdb.bejson`:

| Hook ID | Event | Domain | Matcher | Fail Mode | Timeout | Purpose |
|---|---|---|---|---|---|---|
| `hook_pre_tool_guard` | `PreToolUse` | `global` | write/edit/append/delete | `block` | `5.0s` | Global PreToolUse policy gate template. |
| `hook_pre_guid_protection` | `PreToolUse` | `packaging` | write/edit/append | `block` | `5.0s` | Checks `GUID_PLACEHOLDER` presence in `bejson_project.json`. |
| `hook_post_python_syntax` | `PostToolUse` | `python` | write/edit/append | `feedback` | `10.0s` | Runs `python3 -m py_compile` on modified `.py` files. |
| `hook_post_shell_syntax` | `PostToolUse` | `shell` | write/edit/append | `feedback` | `5.0s` | Runs `sh -n --` on modified `.sh` scripts. |
| `hook_post_bejson105_validate` | `PostToolUse` | `bejson105` | write/edit/append | `feedback` | `10.0s` | JSON well-formedness check on `.105/.105a/.105SF.bejson`. |
| `hook_post_bejson104_validate` | `PostToolUse` | `bejson104` | write/edit/append | `feedback` | `10.0s` | JSON well-formedness check on `.104/.104a.bejson`. |
| `hook_post_security_secret_scan` | `PostToolUse` | `security` | write/edit/append | `feedback` | `5.0s` | Regex scan (`grep -En --`) warning on hardcoded API key patterns. |
| `hook_post_web_unsafe_sink_check` | `PostToolUse` | `web_global` | write/edit/append | `feedback` | `5.0s` | Flags `innerHTML=`, `document.write(`, `eval(` in HTML/JS/JSX/TSX. |
| `hook_pre_compact_notice` | `PreCompact` | `global` | `*` | `warn` | `5.0s` | Optional checkpoint/telemetry hook before 5-stage compaction. |
| `hook_on_stop_proof_check` | `OnStop` | `global` | `*` | `warn` | `10.0s` | Optional verification hook before committing a final reply. |

### Hook Management Commands

```text
/hooks list                              # List all hooks, state, event, domain, matcher
/hooks enable hook_post_python_syntax    # Persist enabled=true to MFDB and reload
/hooks disable hook_post_python_syntax   # Persist enabled=false to MFDB and reload
/hooks test hook_post_python_syntax a.py # Run one confined test execution and log to HookRun
/hooks runs 10                           # Show 10 most recent HookRun audit records
```

### Subprocess Security Contract

Every hook runs via `/bin/sh -c` with `start_new_session=True`, process-group `SIGKILL` timeout reaping (exit code `124`), output truncation (`4,000` chars), `HookRun` excerpt truncation (`512` chars), and a strict environment allowlist:
- **Allowed host keys:** `PATH`, `HOME`, `TMPDIR`, `TEMP`, `TMP`, `LANG`, `LC_ALL`, `LC_CTYPE`, `TERM`, `PREFIX`, `USER`, `LOGNAME`, `SHELL`.
- **Injected runtime keys:** `MODERN_AGENT_HOOK_ID`, `MODERN_AGENT_HOOK_EVENT`, `MODERN_AGENT_HOOK_TOOL`, `MODERN_AGENT_WORKSPACE`, plus confined `MODERN_AGENT_TARGET_PATH`.
- **Blocked `env_extras` keys:** `LD_PRELOAD`, `LD_LIBRARY_PATH`, `LD_AUDIT`, `DYLD_INSERT_LIBRARIES`, `PYTHONPATH`, `PYTHONSTARTUP`, `PYTHONHOME`, `BASH_ENV`, `ENV`, `IFS`, `CDPATH`, and any key matching `API_KEY`, `SECRET`, `TOKEN`, `PASSWORD`, `PASSWD`, `PRIVATE_KEY`, or `CREDENTIAL`.

---

## 12. Canonical Domain Registry & Header Governance (29 Domains)

`DomainRegistry` (`config/hooks/data/domains.bejson`) defines **29 collision-free canonical domains** used to scope lifecycle hooks, validate file headers, and prevent policy drift.

### Mutual Exclusion Rules

- `bejson104` conflicts with `bejson105` (Foundational Era vs Integrity Era cannot be mixed on the same target).
- `web_react`, `web_angular`, and `web_vue` are pairwise mutually exclusive.

### Full 29-Domain Catalog

| Domain ID | Aliases | Conflicts | Scope |
|---|---|---|---|
| `global` | `all`, `default` | - | Always-active safety, containment, and hygiene floor. |
| `security` | `sec`, `appsec`, `hardening` | - | Auth, secret scrubbing, allowlists, confinement, XSS/CSRF/injection guards. |
| `python` | `py`, `python3` | - | Python 3.10+ syntax, typing, zero stdout print logging, ResourceWarnings. |
| `javascript` | `js`, `nodejs`, `ecmascript` | - | Vanilla JavaScript and Node.js ESM/CJS modules. |
| `typescript` | `ts`, `tsc` | - | Strict TypeScript typing, interfaces, and compiler configs. |
| `shell` | `bash`, `sh`, `posix_sh` | - | POSIX/Bash scripts, safe quoting, exit codes, signal trapping. |
| `sql` | `sqlite`, `postgres`, `rdbms` | - | Relational SQL schemas, migrations, and parameterized queries. |
| `bejson105` | `data_bejson`, `bejson_105`, `fmt105`, `mfdb`, `integrity_105` | `bejson104` | Integrity Era BEJSON `105`/`105a`/`105SF` and MFDB `v1.40`. |
| `bejson104` | `bejson_104`, `fmt104`, `legacy_104` | `bejson105` | Foundational Era legacy BEJSON `104`/`104a`/`104db`. |
| `libraries_105` | `lib_105`, `vendored_core` | - | Vendored `libraries_105` Release `320` immutability boundary. |
| `data_serialization` | `json`, `yaml`, `csv`, `xml` | - | General non-BEJSON data formats and formula-injection guards. |
| `web_global` | `web`, `frontend`, `browser` | - | Shared web baseline: output encoding, CSP, safe URLs, semantic HTML. |
| `web_app_html` | `html_app`, `spa_html`, `webapp_html` | - | Interactive vanilla HTML/CSS/JS web apps and Canvas tools. |
| `web_site_html` | `website_html`, `static_site`, `html_site` | - | Static multi-page HTML/CSS sites and documentation portals. |
| `web_react` | `react`, `jsx`, `tsx` | `web_angular`, `web_vue` | React/JSX/TSX component trees and hooks rules. |
| `web_angular` | `angular`, `ng` | `web_react`, `web_vue` | Angular TypeScript modules, standalone components, signals. |
| `web_vue` | `vue`, `vuejs` | `web_react`, `web_angular` | Vue single-file components and composables. |
| `flask` | `http_api`, `flask_api`, `backend_api` | - | Flask/HTTP API servers, request-ID allowlists, security headers. |
| `cli` | `console`, `cmd` | - | Non-interactive CLI tools, flag contracts, exit codes. |
| `hud` | `tui`, `slash_commands` | - | Tier 7 HUD slots, slash commands, 57-col Termux TUI. |
| `termux` | `android`, `mobile_shell` | - | Android/Termux portability, no-root rules, portrait terminal limits. |
| `ai_llm` | `llm`, `ai_core`, `gemini_api` | - | LLM transports, Gemini Interactions API, key rotation, token budgets. |
| `agent_harness` | `harness`, `orchestrator`, `agent_loop` | - | Orchestrator loops, Plan Mode, compaction, hooks, verifiers. |
| `automation` | `cron`, `daemon`, `dropzone`, `heartbeat` | - | Heartbeat daemons, scheduled jobs, drop-zone pipelines, killswitches. |
| `media` | `ffmpeg`, `audio`, `video`, `image` | - | FFmpeg pipelines, media transforms, SVG sanitization, Canvas graphics. |
| `docs` | `markdown`, `readme`, `changelog` | - | READMEs, changelogs, specifications, user manuals. |
| `testing` | `tests`, `qa`, `unittest` | - | Unit, integration, regression, and invariant test suites. |
| `packaging` | `release`, `zip`, `versioning` | - | `bejson_project.json`, `Versioned_UUID`, `Project_GUID`, release ZIPs. |
| `devops` | `ci`, `docker`, `ops`, `observability` | - | CI/CD, Git workflows, rotating logs, readiness/health telemetry. |

### Domain Governance Commands

```text
/domains list                            # List all 29 canonical domains
/domains set python,bejson105,security   # Set active session domain filter
/domains check run_agent.py              # Validate confined file # Domains: header
/domains propose my_domain "desc..."     # Reuse-Before-Creation overlap check
/domains audit                           # Scan repo & export BEJSON 105a audit report
```

All `198/198` Python/shell source files in `V10110-PKG159` pass `/domains audit` with `status=ok` (`0` aliases, `0` missing, `0` errors).

---

## 13. Tier 7 HUD & Operator Slash Commands

The HUD supports 4 viewport modes (`mobile`, `desktop`, `desktop-textual`, `headless`), driven by a pure reducer (`HudSnapshot`) and 25 slash commands routed via `SLASH_ACTION_HANDLERS`:

| Command | Purpose |
|---|---|
| `/help` | Show available interactive slash commands. |
| `/status` | Show session UUID, workspace, cwd, provider/model, gate, dry-run, plan mode, and backup count. |
| `/cd <path>` | Change session-confined working directory. |
| `/model [id]` | Show or switch active provider model. |
| `/engine [subsys comp cls]` | Show active engines or hot-swap an engine when `IDLE`. |
| `/dryrun [on\|off]` | Toggle mutating-tool dry-run simulation mode. |
| `/plan [on\|off\|approve\|show]` | Toggle read-only Plan Mode (`dev/active_plan.md` only). |
| `/hooks [list\|enable\|disable\|test\|runs]` | Manage MFDB lifecycle hooks, run confined tests, or view `HookRun` audit records. |
| `/domains [list\|set\|check\|propose\|audit]` | Manage canonical domains, run Reuse-Before-Creation gate, or export BEJSON `105a` audit report. |
| `/gate [level]` | Show or set Gatekeeper confirmation risk threshold. |
| `/diff <path>` | Show unified diff against latest pre-write backup. |
| `/backups [limit]` | List recent pre-write backup snapshots in the workspace. |
| `/checkpoint <label>` | Create a named rollback checkpoint snapshot. |
| `/checkpoints [limit]` | List named rollback checkpoints. |
| `/rollback [id\|label]` | Restore latest backup, `backup_id`, or named checkpoint. |
| `/export [md\|bejson] [file]` | Export active session transcript to `exports/` (Markdown or BEJSON `105a`). |
| `/compact [keep_turns]` | Compact older in-memory session messages into a summary. |
| `/grep [-F] <pattern> [path]` | Workspace-confined text/regex search without spending LLM tokens. |
| `/validate <path>` | Validate a BEJSON `105`/`105a`/`105SF` file in the workspace. |
| `/syntax [path]` | Zero-execution `ast.parse` syntax check on a file or directory. |
| `/tools [filter]` | List registered agent tools and their Gatekeeper risk levels. |
| `/checklist` | Show active BEJSON `105a` session checklist. |
| `/hud <mode>` | Switch HUD viewport (`mobile\|desktop\|desktop-textual\|headless`). |
| `/engines \| /sessions \| /slots \| /config` | Open corresponding HUD panel slot. |
| `/thinking \| /clear \| /exit` | Toggle thinking display, clear transcript, or quit. |

---

## 14. Provider Transport, Interactions API & Free Models

- **Vendored `AI_Core` Integration:** Delegates key rotation, quarantine on HTTP `401`, rate-limit cooldown on HTTP `429`, and model failover on HTTP `503` to `lib/AI_Core`.
- **Transient Retry Wrapper:** `provider_transport.py` applies bounded retry/backoff on transient `429`/`503` responses.
- **Free Model Discovery:** `python3 run_agent.py --pull-free-models` queries available free models and atomically writes `free_models.105a.bejson`.
- **Context Bubble & Profiles:** `context_bubble.py` injects scoped context overlays governed by `config/context_bubble.105a.bejson` and `config/cognitive_core_gate.105a.bejson`.

---

## 15. Five-Stage Pre-Call Context Compaction

Implemented in `agent_core/event_loop/lib_bejson_modern_agent_compactor.py`, pre-call compaction bounds prompt growth automatically before hitting provider token limits:

1. **Micro-compaction:** Trims verbose old tool results while preserving recent turns verbatim.
2. **Blob Offloading:** Stores oversized payloads cleanly as external references instead of flooding inline context.
3. **Rule-Based Pruning:** Drops redundant/superseded intermediate tool noise.
4. **Structured Summarization:** Folds older conversational spans into compact structured summary messages.
5. **PreCompact Hook Gate:** Fires configured `PreCompactHook` entries (filtered by `min_token_pct`, `trigger_stage`, and active `domain_scope`) prior to committing compaction.

Operators can also trigger manual compaction at any time via `/compact [keep_turns]`.

---

## 16. Service Layer, Heartbeat Runner & Autonomous FSM

- **`ModernAgentEngineService` (`agent_core/service/lib_bejson_modern_agent_engine_service.py`):** Thread-safe sync-over-async facade allowing Flask workers and background daemons to invoke turns, inspect sessions, and manage confirmations safely.
- **`ModernAgentHeartbeatRunner` (`agent_core/service/lib_bejson_modern_agent_heartbeat.py`):** Drives multi-turn goal loops gated by a **fail-closed BEJSON `105a` killswitch** (`heartbeat_killswitch.105a.bejson`). If the killswitch file is missing, unreadable, malformed, or engaged, execution halts immediately.
- **Autonomous 8-State FSM (`agent_core/autonomous/`):** Coordinates goal execution, VFS checkpoint snapshots (`vfs_checkpoints.py`), and `VerifierJudge` validation with automatic workspace rollback on failed verification.

---

## 17. Flask HTTP Wrapper & API Endpoints (15 Routes)

`flask_wrapper.py` exposes the following routes:

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/` | Minimal web status page. |
| `GET` | `/api/health` | Liveness check (auth-protected where configured). |
| `GET` | `/api/ready` | Readiness check (returns `503` when engine/dependencies unready). |
| `GET` | `/api/engines` | List active and standby engines. |
| `GET` | `/api/sessions` | List active sessions. |
| `POST` | `/api/sessions` | Create a new session (`201`). |
| `POST` | `/api/sessions/<session_uuid>/turn` | Run a single turn against a session. |
| `GET` | `/api/confirmations` | Poll pending Gatekeeper confirmation requests. |
| `POST` | `/api/confirmations/<request_id>` | Approve or deny a pending confirmation. |
| `GET` | `/api/heartbeat` | Inspect heartbeat runner status and killswitch state. |
| `POST` | `/api/heartbeat/killswitch` | Engage or clear the fail-closed heartbeat killswitch. |
| `POST` | `/api/heartbeat/stop` | Stop an active heartbeat loop. |
| `POST` | `/api/sessions/<session_uuid>/goal` | Start a bounded heartbeat goal loop on a session. |
| `POST` | `/api/sessions/<session_uuid>/autonomous` | Invoke the 8-state autonomous loop with VFS checkpoints. |
| `GET` | `/api/events` | Read recent structured engine/session events. |

---

## 18. Security Model & Red-Team Hardening Summary

Multiple dedicated red-team audits (`PKG130`, `PKG136`, `PKG148`, `PKG156`, `PKG157`) have hardened the runtime:

- **Path Confinement Everywhere:** `resolve_confined_path()` enforces strict workspace confinement across tools, `/cd`, `/diff`, `/validate`, `/syntax`, `/grep`, `/domains check`, `/hooks test`, and directly inside `BejsonHookRunner.run_hook_by_id()`.
- **Symlink & Non-Regular File Defenses:** `audit_repo_domain_headers()`, `parse_file_domain_header()`, `write_domain_audit_bejson()`, and `/domains audit` reject symlink escapes, symlink write redirections, and non-regular files (via `os.lstat()` + `stat.S_ISREG()`).
- **Bounded Reads & Outputs:** `parse_file_domain_header()` streams at most 5 lines capped at 8 KB each and enforces a 1 MB JSON cap. Tool reads, searches, tails, and hook outputs all enforce hard byte/line caps.
- **Secret Env Isolation:** Hook subprocesses receive only `_SAFE_HOOK_ENV_KEYS` plus `MODERN_AGENT_*`; `env_extras` drops loader-hijack keys (`LD_PRELOAD`, `PYTHONPATH`, `BASH_ENV`, `IFS`, etc.) and secret-matching names.
- **Control-Char & Option-Injection Guards:** `run_hook_by_id()` rejects `\x00`, `\r`, and `\n` in `target_path`. Seeded shell hooks prefix targets with `--` or `./` and guard with `[ -f "$MODERN_AGENT_TARGET_PATH" ]`.
- **Static Security Scan (`agent_core/`):** `0` `shell=True`, `0` `eval(`, `0` `exec(`, `0` `os.system(`, `0` `pickle.load(`, `0` unsafe `yaml.load(`, `0` non-local `http://`, and `0` secret-like literals.
- **Export Safety:** `/export` enforces simple filenames matching `^[A-Za-z0-9._-]+$` confined to `exports/` and uses adaptive tilde fencing in Markdown exports to prevent fence-escape injection.

---

## 19. Backup, Checkpointing, Diff & Rollback System

Every mutating file tool (`write_file`, `append_file`, `edit_file`, `copy_file` overwrite, `move_file`, `delete_file`, `bejson_add_field`, `bejson_set_value`, `bejson_add_row`, `bejson_delete_row`) snapshots the pre-write file state into the workspace backup store with SHA-256 digests and UTC timestamps:

- View history: `/backups [limit]` or tool `list_backups`
- Inspect changes: `/diff <path>` or tool `diff_file`
- Save named rollback point: `/checkpoint <label>` or tool `checkpoint`
- Restore atomically: `/rollback [id|label]` or tool `restore_file`

---

## 20. Session Checklist System

Workspaces can track active multi-step tasks using a persistent BEJSON `105a` checklist managed either by the agent (`checklist_create`, `checklist_add`, `checklist_check`, `checklist_view`) or the operator (`/checklist`).

---

## 21. Observability, Logging & Diagnostics

- **Zero `print()` Policy:** All `agent_core/**.py` modules log via stdlib `logging.getLogger("modern_agent.*")`.
- **HUD Secret Redaction:** `hud_redactor.py` scrubs secret patterns before displaying logs or tool outputs in the HUD.
- **Hook Audit Trail:** Every executed hook appends a structured record to `config/hooks/data/hook_runs.bejson` (`HookRun` entity), inspectable via `/hooks runs [limit]`.
- **Domain Header Audit:** `/domains audit` exports a strict BEJSON `105a` report to `exports/domain_audit_report.105a.bejson`.
- **Cleanup Observability:** Hook timeout process-group reaping logs at `DEBUG` level instead of silently discarding errors.

---

## 22. Testing & Verification Suite (44 Test Modules)

Run the full suite with strict `ResourceWarning` checking:

```bash
python3 -W error::ResourceWarning -m unittest discover -s dev/tests -p "test_*.py"
```

Current verified baseline (`V10110-PKG159`): **`349/349` tests OK**, `0` failures, `0` errors, `0` `ResourceWarning`s.

| Category | Test Modules |
|---|---|
| Core & Invariants | `test_phase0_phase1.py`, `test_phase10_integration_invariants.py`, `test_component_routing.py`, `test_engine_import_boundaries.py`, `test_taxonomy_migration_parity.py`, `test_db_mfdb_105_integrity.py` |
| Process / Session / Provider | `test_phase2_process.py`, `test_phase3_session.py`, `test_phase4_provider.py`, `test_phase5_gatekeeper.py`, `test_phase6_orchestrator.py`, `test_phase7_ai_core_adapter.py`, `test_phase8_action_tags.py`, `test_phase9_ai_core_e2e.py`, `test_phase11_free_models.py`, `test_phase12_constants_and_gates.py`, `test_phase13_context_bubble_and_profile.py`, `test_phase14_cognitive_wrapper.py`, `test_phase15_interactions_transport.py` |
| Tools, Slash & HUD | `test_phase16_integrated_tools_slash_hud.py`, `test_hud_01_constants_and_gates.py`, `test_hud_02_bus_reducer_confirm.py`, `test_hud_03_mobile_tuipref_compliance.py`, `test_hud_04_desktop_hud_engines.py`, `test_hud_05_hotswap_and_logging.py`, `test_hud_06_replay_and_placeholders.py`, `test_pkg137_slash_features.py` |
| Resilience, Service & Autonomy | `test_pkg139_resource_leaks.py`, `test_pkg140_resilience_audit.py`, `test_pkg141_static_hygiene.py`, `test_pkg143_launcher_and_flask.py`, `test_pkg144_modern_agent_heartbeat.py`, `test_pkg145_continuous_autonomous_loop.py`, `test_pkg146_five_stage_compaction.py`, `test_pkg147_observability_diagnostics.py`, `test_pkg148_input_sanitization_encoding.py`, `test_pkg149_cohesion_audit.py` |
| Plan Mode, Hooks, Domains & Red-Team | `test_pkg150_plan_mode.py`, `test_pkg151_hooks_mfdb.py`, `test_pkg152_domain_registry.py`, `test_pkg155_hooks_domain_mgmt.py`, `test_pkg156_redteam_audit.py`, `test_pkg157_hostile_redteam.py`, `test_redteam_pkg136_hardening.py` |

---

## 23. Packaging, Versioning & Vendored Libraries Policy

- **Dual-Version Tracking:** `bejson_project.json` tracks `Project_Version` (`10110`), solid-integer `Package_Version` (`159`), `Versioned_UUID`, `Archive_Filename` (`Modern_Agent_Design-V10110-PKG159.zip`), and `Change_Log`.
- **Immutable `Project_GUID`:** `Project_GUID` stays `"GUID_PLACEHOLDER"` inside the repository and must never be overwritten.
- **Changelog Sync:** Every bumped package updates both `bejson_project.json` (`Change_Log`) and `dev/change-log.md`.
- **Vendored `lib/` Integrity:** `lib/` contains vendored `libraries_105 V5.9.25 PKG167 (Release 320)` verified by `lib/VENDOR_MANIFEST.105a.bejson` (`101` SHA-256 entries). Never edit vendored files directly; only revendor from newer upstream archives.

---

## 24. Release Lineage (`PKG143` - `PKG159`)

| Release | Summary |
|---|---|
| `PKG143` | Added `ModernAgentEngineService`, `flask_wrapper.py`, and `advanced_launcher.py`. |
| `PKG144` | Added native `ModernAgentHeartbeatRunner` and fail-closed BEJSON `105a` killswitch. |
| `PKG145` | Added `agent_core/autonomous/` 8-state FSM, `VerifierJudge`, and VFS checkpoints. |
| `PKG146` | Added five-stage pre-call context compaction pipeline. |
| `PKG147` | Logging and observability diagnostics hardening. |
| `PKG148` | Input sanitization and output encoding audit and remediations. |
| `PKG149` | Cohesion audit top-3 remediations. |
| `PKG150` | Read-Only Plan Mode (`/plan`), explicit `is_read_only: bool = False`, and BEJSON `105a` lifecycle hooks. |
| `PKG151` | Upgraded lifecycle hooks to BEJSON MFDB `v1.40` with 6 event tables + `HookRun` audit log. |
| `PKG152` | Added `DomainRegistry` (initial 7 domains), `domain_scope` hook filtering, and `/domains`. |
| `PKG153` | Added 5 canonical web domains (`web_global`, `web_app_html`, `web_site_html`, `web_react`, `web_angular`). |
| `PKG154` | Expanded `DomainRegistry` to 29 collision-free canonical ecosystem domains. |
| `PKG155` | Seeded 10 disabled-by-default MFDB hooks; added `/hooks enable\|disable\|test\|runs`, `/domains propose`, and `/domains audit`. |
| `PKG156` | First red-team audit: confined `/domains check` and `/hooks test`, blocked symlink escapes, bounded header reads, added `--` option-injection guards. |
| `PKG157` | Hostile second-pass red-team audit: allowlisted hook env scrubbing secrets/hijacks, API-boundary confinement in `run_hook_by_id()`, symlink-write refusal, `S_ISREG()` check. |
| `PKG158` | Normalized all `194/194` domain headers (`120` aliases + `71` missing), extracted `seeded_hooks.py`, debug-logged hook cleanup guards, preserved newer `libraries_105 PKG167`. |
| `PKG159` | Decomposed `tool_handlers.py` (`1,145 -> 756` LOC) and `slash_commands.py` (`939 -> 584` LOC) into 4 cohesive submodules (`198/198` headers `ok`, `349/349` tests passing). |

---

## 25. Troubleshooting & Operational Notes

- **`hook_runner` skips a hook:** Confirm both `enabled=true` (`/hooks list`) and that the hook's `domain_scope` matches either `global` or the active session's domains (`/domains set ...`).
- **`/domains check` or `/hooks test` returns `denied`:** The target path is outside the active session workspace root or points through a symlink escaping the workspace. Use a workspace-relative path inside `ws_root`.
- **Heartbeat refuses to run:** Check `heartbeat_killswitch.105a.bejson`; missing, corrupt, or enabled killswitches intentionally halt execution (fail-closed).
- **Terminal HUD falls back to simpler renderer:** Normal behavior when terminal width/height is below `DesktopTextualHudEngine` (`100` cols) or `DesktopDecstbmHudEngine` (`80x12`) minimums. Pass `--strict-hud` only if you want hard failure instead of fallback.
- **Validating hooks MFDB manually:**

```bash
python3 - << 'EOF'
from agent_core.action.lib_bejson_modern_agent_hook_runner import DEFAULT_HOOKS_MFDB_MANIFEST
from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import validate_mfdb_database
print(validate_mfdb_database(str(DEFAULT_HOOKS_MFDB_MANIFEST), strict_fk=True))
EOF
```

---

## 26. Known Limitations & Roadmap

- **Known Limitations:**
  - Server-side stateful Interactions provider extensions remain partially unsupported depending on upstream API mode.
  - OpenRouter and Groq provider routing remain deferred to `AI_Core` Phase 5.
  - Approximately `41` intentional/teardown `except ...: pass` blocks remain across older `agent_core/` modules outside `hook_runner.py`.
- **Planned Enhancements:**
  - Add a declarative `DomainPolicy` entity table inside `config/hooks/105a.mfdb.bejson` linking per-domain rulebooks directly to `/domains show <id>`.
  - Finish observability review of the remaining teardown `except ...: pass` blocks.
  - Revendor `libraries_105` once an archive newer than `V5.9.25-PKG167` is available.
  - Add full E2E runtime smoke coverage chaining `/plan` -> `/hooks enable` -> file edit -> `PostToolUse` feedback -> `HookRun` -> `/domains audit` -> `/export bejson`.
