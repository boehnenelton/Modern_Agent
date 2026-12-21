# Modern_Agent — Architecture & Feature Map
- **Domains**: `[global, document, python, data_bejson, libraries_105]`

- **Project:** `Modern_Agent_Design` (`bejson_project.json`: `V10109-PKG113`, `run_agent.py`: `V10106-PKG106`)
- **Date Mapped:** `2026-11-29`
- **Test Baseline:** `python3 -m unittest discover -s dev/tests -p "test_*.py"` — **161 tests passing**
- **License:** `PolyForm-Noncommercial-1.0.0`

---

## 1. Current Architecture Overview

`Modern_Agent` is a config-routed, fail-closed Python 3.10+ agent runtime built around a 6-tier `agent_core/` package, a Service Provider Interface (`spi/`) + component router (`registry/` + `engines/`), BEJSON 104a/105a shard storage (`db/`), and vendored `libraries_105` dependencies (`lib/`).

```text
run_agent.py (CLI Entrypoint)
  └── ModularConfig (config/config.json, BEJSON 104a)
        └── ComponentRouter (agent_core/registry/lib_bejson_modern_agent_component_router.py)
              ├── Tier 1: Storage   (storage_composer -> storage_components -> primitives/)
              ├── Tier 2: Process   (process_composer -> process_components -> process/)
              ├── Tier 3: Session   (session_composer -> session_components -> session/)
              ├── Tier 4: Provider  (provider_composer -> provider_components -> provider/ + engines/ai_core_transport)
              ├── Tier 5: Action    (action_composer -> action_components -> action/)
              └── Tier 6: EventLoop (event_loop_composer -> event_loop_components -> event_loop/)
```

### Directory Layout
| Directory | Role |
|---|---|
| `run_agent.py` | Main CLI launcher (`--version`, `--register`, `--config`, `--reset --yes`, `--pull-free-models`, `--prompt`, interactive stdin loop) |
| `agent_core/spi/` | Abstract interfaces (`Protocol`/ABC) and shared dataclasses (`lib_bejson_modern_agent_interfaces.py`) |
| `agent_core/registry/` | `ComponentRouter` and per-subsystem stack composers (`*_composer.py`) |
| `agent_core/engines/` | Concrete config-routed engine implementations (`*_components.py`, `AICoreProviderTransport`) |
| `agent_core/primitives/` | Tier 1 storage & config primitives (atomic writer, path lock, row digest, sanitizer, schema registry, entity docs, shard writer, core bootstrap) |
| `agent_core/process/` | Tier 2 process group supervisor, `/proc` inspector, fd-3 probe channel, shard process recorder |
| `agent_core/session/` | Tier 3 session manager, state machine, write-ahead audit trail, startup reconciliation |
| `agent_core/provider/` | Tier 4 REST transport, credential resolver, stream accumulator, action-tag parser, context bubble, free-model puller |
| `agent_core/action/` | Tier 5 gatekeeper, risk classifier, HMAC capability tokens, containment launcher, tool executor |
| `agent_core/event_loop/` | Tier 6 turn orchestrator & signal-aware shutdown |
| `config/` | `config.json` (BEJSON 104a), `context_bubble.105a.bejson`, `schema_registry.104a.bejson` |
| `db/` | `entities/session_registry.105.bejson`, `entities/shard_index.105.bejson`, `shards/<uuid>/` |
| `data/` | `context/`, `free_models/`, `profiles/modern_agent.105.bejson`, `runtime/ai_core_config.105a.bejson`, `sessions/`, `logs/` |
| `lib/` | Vendored `Core/`, `AI_Core/`, `AI_Extensions/`, `Job/`, and `VENDOR_MANIFEST.105a.bejson` |
| `dev/` | Phase 0–13 unit/integration test suites (`dev/tests/`), generator tools (`dev/tools/`), checklists, logs |

---

## 2. Integrated Features (Implemented, Wired & Tested)

### Tier 0 & Cross-Cutting Infrastructure
- **Config-Routed SPI & Component Router**
  - `agent_core/spi/lib_bejson_modern_agent_interfaces.py`: Defines interfaces across all 6 subsystems.
  - `agent_core/registry/lib_bejson_modern_agent_component_router.py`: Enforces allow-listed import prefixes (`component_import_allow_prefixes: ["agent_core.engines."]`), boolean enable flags (`subsystem.<name>.enabled`, `component.<subsys>.<comp>.enabled`), and typed disabled/error responses (`E571`, `E572`, `E575`).
  - All 6 subsystem composers (`storage_composer`, `process_composer`, `session_composer`, `provider_composer`, `action_composer`, `event_loop_composer`) are wired into `run_agent.py:converse()`.
- **CLI Launcher (`run_agent.py`)**
  - Supports `--version`, `--register` (resolves `PROJECT_CHUNKER` / `PROJECT_INDEX_ROOT` from `definitions.json`), `--config` (redacts secrets), `--reset --yes`, `--pull-free-models`, `--prompt`, and line-by-line interactive stdin turns.
  - Standardized exit codes (`0`, `10`, `20`, `30`) and 49-column terminal dividers.
- **Error Governance (`agent_core/lib_bejson_modern_agent_errors.py`)**
  - Reserved Agent Core error range `520–579` with collision tests (`test_phase0_phase1.py`, `test_phase12_constants_and_gates.py`).

### Tier 1: Storage Substrate (`agent_core/primitives/`, `engines/lib_bejson_modern_agent_storage_components.py`)
- **Atomic File Writes (`AtomicFileWriter` / `DefaultAtomicWriter`)**: Crash-safe temp-file + POSIX replace.
- **Two-Tier Path Locking (`TwoTierPathLock` / `DefaultPathLock`)**: Process + file-level locking.
- **Row Digest & Sanitization (`lib_bejson_modern_agent_row_digest.py`, `lib_bejson_modern_agent_sanitizer.py`)**: Boundary sanitization and SHA-256 row digests.
- **Schema Registry & Entity Documents (`lib_bejson_modern_agent_schema_registry.py`, `lib_bejson_modern_agent_entity_documents.py`)**: `config/schema_registry.104a.bejson` (8 entities) and BEJSON 105 entity I/O via vendored `lib/Core`.
- **Sharded Turn/Process/Audit Storage (`ShardWriter` / `DefaultShardStore`)**: Enforces `shard_row_cap` (`256`), `payload_inline_cap` (`65536` bytes) with blob spill, hash-chained sealing, and shard files under `db/shards/<uuid>/` (`turns_0001.105a.bejson`, `audit_0001.105a.bejson`, `process_0001.105a.bejson`).

### Tier 2: Process Supervisor (`agent_core/process/`, `engines/lib_bejson_modern_agent_process_components.py`)
- **Process Group Lifecycle (`lib_bejson_modern_agent_process_group.py`)**: `create_subprocess_exec` with `start_new_session=True`, return-code polling (prevents Python 3.12 pipe-inheritance hangs), `SIGTERM` -> grace (`1.5s`) -> `SIGKILL`, descendant snapshot, escapee sweep, and optional `PR_SET_CHILD_SUBREAPER`.
- **`/proc` Inspector (`lib_bejson_modern_agent_process_inspector.py`)**: Reads `pgid`/start ticks with graceful fallback (`E535`) if `/proc` is unreadable.
- **fd-3 Probe Channel (`lib_bejson_modern_agent_probe_channel.py`)**: Null-delimited sentinel capture of post-command `cwd` and environment updates (`1 MiB` cap, volatile vars excluded).
- **Shard Process Recorder (`lib_bejson_modern_agent_process_recorder.py`)**: Persists active process metadata to `process_0001.105a.bejson`.

### Tier 3: Session, State Machine & Recovery (`agent_core/session/`, `engines/lib_bejson_modern_agent_session_components.py`)
- **Multi-Session Manager (`lib_bejson_modern_agent_session_manager.py`)**: Create/get/list sessions, CAS context updates (`MappingProxyType` env), session-confined working directories (`data/sessions/<uuid>/`), and turn commits.
- **State Machine (`lib_bejson_modern_agent_state_machine.py`)**: Validated state transitions (`E554`) and per-turn tool-loop bound (`max_tool_iterations_per_turn = 16`, `E555`).
- **Write-Ahead Audit Trail (`lib_bejson_modern_agent_audit_trail.py`)**: `INTENT` / `COMPLETED` rows and derived revert locks (`E552`).
- **Startup Reconciliation (`lib_bejson_modern_agent_reconciliation.py`)**: Cleans stale locks/temp files, reconciles `INTENT -> UNKNOWN`, verifies shard chains, and sweeps orphaned process records on startup.

### Tier 4: Provider Transport & Context (`agent_core/provider/`, `engines/lib_bejson_modern_agent_ai_core_transport.py`)
- **AI_Core Provider Transport (`AICoreProviderTransport`)**: Currently active default in `config/config.json` (`provider_ai_core_provider: "geminirest"`, `provider_model_name: "Gemini_3_6_Flash"`, key rotation enabled). Wraps vendored `lib/AI_Core` (`geminirest`, model registry, `env_vault` credential resolution).
- **Zero-SDK REST Transport (`RestProviderTransport`)**: Native `urllib`/asyncio client with header-only auth, query-leak guard (`E543`), retry with jitter/`Retry-After`, and circuit breaker.
- **Bounded Stream Accumulator (`lib_bejson_modern_agent_stream_accumulator.py`)**: Enforces pinned (`256 KiB`), narrative (`2 MiB`), line (`1 MiB`), and deadline (`300s`) caps.
- **Credential Resolver (`lib_bejson_modern_agent_credentials.py`)**: Resolves key references (e.g., `GEMINI_KEY_1`) from `secureenv_file.json` without exposing secrets.
- **Action-Tag Parser (`lib_bejson_modern_agent_action_tags.py`)**: Strict opt-in XML `<action>` tag parsing/rendering (`provider_action_tags_enabled: false` by default).
- **Free OpenRouter Model Puller (`lib_bejson_modern_agent_free_models.py`)**: `run_agent.py --pull-free-models` writes `data/free_models/openrouter_free_models.104a.bejson`.
- **Context Bubble & Built-in Profile (`lib_bejson_modern_agent_context_bubble.py`)**: Builds/loads `data/profiles/modern_agent.105.bejson`, `config/context_bubble.105a.bejson`, `data/context/Core_Necessity_Instructions.md`, and `data/context/Persistent_Policy.md`.

### Tier 5: Gatekeeper, Containment & Tools (`agent_core/action/`, `engines/lib_bejson_modern_agent_action_components.py`)
- **Action Gatekeeper (`lib_bejson_modern_agent_gatekeeper.py`)**: Central `authorize()` choke point with `shlex` risk classification, symlink-resolved path confinement, and bypass detection (`E563`).
- **HMAC-SHA256 Capability Tokens (`lib_bejson_modern_agent_capability_tokens.py`)**: Single-use decision token minting, attenuation, and consumption.
- **Containment Launcher (`lib_bejson_modern_agent_containment.py`)**: Resource limits (`rlimits`), scrubbed environment, and `unshare`/`bwrap` detection (`E566`).
- **Built-in Tool Executor (`DefaultToolExecutor` in `lib_bejson_modern_agent_tool_executor.py`)**: Executes `bash`, `read_file`, `write_file`, and `list_directory` within workspace confinement.

### Tier 6: Event Loop (`agent_core/event_loop/`, `engines/lib_bejson_modern_agent_event_loop_components.py`)
- **Orchestrator (`lib_bejson_modern_agent_event_loop.py`)**: Multi-turn tool loop, `SIGINT`/`SIGTERM`/`SIGHUP` signal handling, and shielded cancellation (`COMPLETED(CANCELLED)`).

---

## 3. Partially Integrated Features

| Feature | Current State on Disk | Gap / Missing Piece |
|---|---|---|
| **`lib/AI_Extensions` Integration** | Vendored in `lib/AI_Extensions/` (`profile_compiler`, `profile_runtime`, `manifest_tool`, `post_think_stripper`, `pre_whitespace_normalizer`, `render_plain_text`). | Only `ProfileCompiler2` is optionally imported by `lib_bejson_modern_agent_context_bubble.py` (with a built-in fallback). The extension runtime (`profile_runtime`) and the 3 bundled pre/post/render extensions are **not wired** into the turn/provider pipeline. |
| **MFDB v1.40 Manifest (`db/104a.mfdb.bejson`)** | `db/entities/session_registry.105.bejson` and `db/entities/shard_index.105.bejson` exist and are read/written via `entity_documents.py`. | No `db/104a.mfdb.bejson` manifest exists tying the `db/entities/` tables together via Core MFDB create/validate routines (noted in `dev/CHECKLIST.md`). |
| **Phase 1 Component Routing Retrofit** | Storage components are routed through `ComponentRouter`, and `ShardWriter` accepts injected interfaces. | `entity_documents.py` still calls `sanitizer`/`row_digest` helpers directly, and `core_load_file` is imported directly in `run_agent.py` and primitives rather than exclusively behind SPI interfaces. |
| **Version & Documentation Sync** | `bejson_project.json` is `V10109-PKG113`; `run_agent.py` reports `V10106-PKG106`; `dev/CHECKLIST.md` is `V10101-PKG101`. | Version strings and doc files (`README.md`, `docs/technical_overview.md`, `docs/Modern_Agent_Design-V10101-PKG101.md`, `dev/CHECKLIST.md`) lag behind `V10109-PKG113`. |
| **Scale Benchmark (`TC_STATE_05`)** | Reduced-scale shard cap/seal/chain tests pass in `dev/tests/test_phase0_phase1.py`. | Full-scale 20,000-turn flat-latency benchmark script is still pending. |

---

## 4. Foundational / Conceptual Features

| Feature | Location / Evidence | Status & Notes |
|---|---|---|
| **Vendored `lib/Job` Family** | `lib/Job/` (`job_core.py`, `job_runner.py`, `job_validator.py`, `test_job_family.py`) | **Vendored / Staged only.** Not imported or wired anywhere in `agent_core/` or `run_agent.py`. |
| **Migrations Library (`lib_bejson_modern_agent_migrations`)** | Listed in `dev/CHECKLIST.md` (Phase 1) | **Conceptual / Not started.** Forward-only schema migration with backup/restore (`E524`) does not exist as a module yet. |
| **Dedicated Logging & Redaction Library (`lib_bejson_modern_agent_logging`)** | Listed in `dev/CHECKLIST.md` (Phase 1) | **Conceptual / Not started.** `run_agent.py` currently uses stdlib `logging.basicConfig` to `stderr`; JSON-lines + `TimedRotatingFileHandler` + centralized redaction filter module is not built. |
| **Subagent / Profile-Extension Architecture & Conditional Pipelines** | `agents.md` | **Conceptual.** Architectural proposals for upgrading profiles with optional fieldsets into subagents, integrating `lib/Job` for sequential job execution, and building conditional automation pipelines / coordinators. |
| **Vendored `lib/Core/cli/` Tools** | `lib/Core/cli/` (`bejson_server.py`, `bejson_upgrade_cli.py`, `CLI_Doc_Chunker`, `showcase`) | **Vendored Core utilities.** Present as part of `lib/Core` copy, not integrated into `Modern_Agent` runtime. |

## Tier 7 — HUD Presentation Microkernel (`subsystem.hud`)
- **Telemetry Bus**: `AsyncRingTelemetryBusEngine` (bounded thread-safe ring, `HudRedactor`, `MappingProxyType` payloads, monotonic `event_seq` with drop-accounted `hud.bus_dropped` gap markers).
- **Telemetry Wrappers (D11)**: `SessionTelemetryWrapper`, `ProviderTelemetryWrapper`, `ToolTelemetryWrapper`, `OrchestratorTelemetryWrapper` (context-injected via `ComponentRouter`, kill-switch gated by `subsystem.hud.enabled`).
- **Renderers**: `HeadlessCliHudEngine` (49-col / NDJSON), `MobileTuiPrefHudEngine` (57-col 7-Laws, `tty.setcbreak` + `loop.add_reader`, 44-col submenus), `DesktopDecstbmHudEngine` (>=80x12 DECSTBM, 15-cell context meter), `DesktopTextualHudEngine` (>=100 cols, optional `textual==8.2.8`).
- **Panel Slots (9)**: 5 active (`conversation`, `sessions`, `engine_router`, `gatekeeper`, `config_gates`) + 4 staged (`context_bubble`, `job_runner`, `subagents`, `mfdb_logs` with MFDB 1.40/1.31 + `TaskQueue`).
- **Control & Replay**: `HudController`, `RenderScheduler` (<=10 Hz, injectable clock), `HudConfirmationBridge` (request-bound `y <nonce>` / `n`, 350ms arming, cancel propagation), `TerminalGuard` (chaining SIGINT/SIGTERM/SIGHUP), `HudLoggingBridgeHandler`, and registered `hud_replay` `.105a.bejson` ledger.
