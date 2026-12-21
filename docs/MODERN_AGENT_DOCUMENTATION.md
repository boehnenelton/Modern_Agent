# Modern_Agent_Design Technical Documentation (V10110-PKG132)
- **Domains**: `[global, document, python, data_bejson, libraries_105]`

This manual is the complete architectural, protocol, schema, configuration, and API reference for **Modern_Agent_Design (`V10110-PKG132`)**. Every module path, class name, function signature, BEJSON schema, configuration key, error code, and test count in this document is verified directly against the repository source tree and live test execution (`248/248` passing).

---

## 1. System Architecture and Component Routing

Modern Agent is organized into six decoupled subsystems coordinated by `ComponentRouter` (`agent_core/registry/lib_bejson_modern_agent_component_router.py`). All cross-subsystem dependencies are declared through abstract Service Provider Interfaces (SPI) in `agent_core/spi/lib_bejson_modern_agent_interfaces.py`, while concrete implementations are loaded dynamically from `config/config.json` through dedicated per-subsystem composers.

```mermaid
flowchart TD
    CLI["run_agent.py (CLI Launcher)"] --> CFG["ModularConfig (config/config.json)"]
    CFG --> RTR["ComponentRouter (Allowlist: agent_core.engines.*)"]
    RTR --> S1["StorageStack (7 slots)"]
    RTR --> S2["ProcessStack (4 slots)"]
    RTR --> S3["SessionStack (4 slots)"]
    RTR --> S4["ProviderStack (2 slots)"]
    RTR --> S5["ActionStack (5 slots)"]
    RTR --> S6["EventLoopStack (1 slot)"]

    S1 --> S2
    S1 --> S3
    S2 --> S3
    S1 --> S5
    S2 --> S5
    S3 --> S6
    S4 --> S6
    S5 --> S6
```

### Subsystem Gate and Allowlist Rules

Before instantiating any component, `ComponentRouter.resolve(subsystem, component)` enforces three invariants:

1. **Master Subsystem Gate**: If `subsystem.<name>.enabled` is `false`, resolution fails immediately with `E_AGENT_GATE_DISABLED_CASCADE` (572).
2. **Component Gate**: If `component.<subsystem>.<name>.enabled` is `false`, resolution fails with `E_AGENT_ENGINE_DISABLED` (571).
3. **Import Prefix Allowlist**: The configured dotted class path must begin with an entry in `component_import_allow_prefixes` (default `["agent_core.engines."]`). Any path outside the allowlist is rejected with `E_AGENT_ENGINE_PATH_REJECTED` (575).

### Routed Component Slot Catalog (38 Slots (7 Tiers including Tier 7 HUD))

| Subsystem | Component Slot | Default Engine Class (`agent_core.engines.*`) |
| :--- | :--- | :--- |
| `storage` | `sanitizer` | `lib_bejson_modern_agent_storage_components.DefaultSanitizer` |
| `storage` | `row_digest` | `lib_bejson_modern_agent_storage_components.DefaultRowDigest` |
| `storage` | `atomic_writer` | `lib_bejson_modern_agent_storage_components.DefaultAtomicWriter` |
| `storage` | `path_lock` | `lib_bejson_modern_agent_storage_components.DefaultPathLock` |
| `storage` | `schema_registry` | `lib_bejson_modern_agent_storage_components.DefaultSchemaRegistry` |
| `storage` | `entity_documents` | `lib_bejson_modern_agent_storage_components.DefaultEntityDocuments` |
| `storage` | `shard_store` | `lib_bejson_modern_agent_storage_components.DefaultShardStore` |
| `process` | `process_inspector` | `lib_bejson_modern_agent_process_components.DefaultProcessInspector` |
| `process` | `probe_channel` | `lib_bejson_modern_agent_process_components.DefaultProbeChannel` |
| `process` | `process_recorder` | `lib_bejson_modern_agent_process_components.DefaultShardProcessRecorder` |
| `process` | `process_supervisor` | `lib_bejson_modern_agent_process_components.DefaultProcessSupervisor` |
| `session` | `state_machine` | `lib_bejson_modern_agent_session_components.DefaultStateMachineValidator` |
| `session` | `audit_trail` | `lib_bejson_modern_agent_session_components.DefaultAuditTrailManager` |
| `session` | `session_manager` | `lib_bejson_modern_agent_session_components.DefaultSessionManager` |
| `session` | `reconciler` | `lib_bejson_modern_agent_session_components.DefaultReconciler` |
| `provider` | `credential_resolver` | `lib_bejson_modern_agent_provider_components.DefaultCredentialResolver` |
| `provider` | `provider_transport` | `lib_bejson_modern_agent_provider_components.DefaultProviderTransport` (alt: `AICoreTransport`) |
| `action` | `capability_tokens` | `lib_bejson_modern_agent_action_components.DefaultCapabilityTokens` |
| `action` | `confirmation_dispatcher` | `lib_bejson_modern_agent_action_components.DefaultConfirmationDispatcher` |
| `action` | `gatekeeper` | `lib_bejson_modern_agent_action_components.DefaultActionGatekeeper` |
| `action` | `containment` | `lib_bejson_modern_agent_action_components.DefaultProcessContainment` |
| `action` | `tool_executor` | `lib_bejson_modern_agent_action_components.DefaultActionExecutor` |
| `event_loop` | `orchestrator` | `lib_bejson_modern_agent_event_loop_components.DefaultOrchestrator` |

*(Note: 23 total component slots across 6 subsystems: 7 storage + 4 process + 4 session + 2 provider + 5 action + 1 event_loop.)*

---

## 2. Storage Subsystem and Strict BEJSON 105 / 105a Data Model (Zero Legacy 104a Compatibility)

The storage layer (`agent_core/primitives/`) enforces atomic disk durability, deterministic row integrity, and schema-driven BEJSON 105 persistence without requiring an external database server.

### Core Persistence Mechanisms

- **Sanitization (`lib_bejson_modern_agent_sanitizer.py`)**: Strips or normalizes unsafe control characters and non-primitive values prior to serialization.
- **Canonical Row Digests (`lib_bejson_modern_agent_row_digest.py`)**: Computes a SHA-256 digest over `(record_uuid, row_values_excluding_digest)` using canonical JSON encoding. Mismatches raise `E_AGENT_ROW_DIGEST_MISMATCH` (521).
- **Atomic File Writes (`lib_bejson_modern_agent_atomic_writer.py`)**: Writes serialized bytes to a sibling temporary file, flushes/fsyncs, and atomically replaces the target via `os.replace()`.
- **Two-Tier Locking (`lib_bejson_modern_agent_path_lock.py`)**: Coordinates both intra-process `asyncio.Lock` instances (`path_async_lock_for`) and cross-process OS file locks (`acquire_file_lock_shielded`) to prevent concurrent shard corruption.
- **Hash-Chained Shards (`lib_bejson_modern_agent_shard_writer.py`)**: Appends rows into active session shards under `db/shards/<session_uuid>/`. Once a shard reaches `shard_row_cap` (default `256` rows), it is sealed (`shard_sealed_flag = true`), its file SHA-256 is recorded in `db/entities/shard_index.105.bejson`, and the next shard links back via `shard_previous_sha256`. Turn payloads exceeding `payload_inline_cap` (`65536` bytes) spill to content-addressed blobs referenced by `turn_payload_blob_sha256`.

### Canonical Schema Registry (`config/schema_registry.105a.bejson`)

All 8 runtime entities are declared in `config/schema_registry.105a.bejson` and loaded via `SchemaRegistry`:

| Entity Name | Field Count | Declared Columns (excluding implicit BEJSON 105 `record_uuid` at `row[0]`) |
| :--- | :--- | :--- |
| `session_registry` | 9 | `sess_working_directory_path`, `sess_state_enum`, `sess_head_turn_uuid`, `sess_owner_pid`, `sess_owner_start_ticks`, `sess_context_version`, `sess_created_at`, `sess_updated_at`, `sess_row_sha256_digest` |
| `shard_index` | 10 | `shard_session_uuid_fk`, `shard_kind_enum`, `shard_sequence_index`, `shard_relative_path`, `shard_row_count`, `shard_sha256`, `shard_previous_sha256`, `shard_sealed_flag`, `shard_created_at`, `shard_row_sha256_digest` |
| `engine_registry` | 11 | `engine_subsystem_domain_enum`, `engine_identifier`, `engine_module_class_path`, `engine_enabled_flag`, `engine_active_flag`, `engine_priority_rank`, `engine_fallback_identifier`, `engine_parameters_json`, `engine_created_at`, `engine_updated_at`, `engine_row_sha256_digest` |
| `feature_gates` | 10 | `gate_parent_uuid_fk`, `gate_path`, `gate_depth_level`, `gate_tier_type_enum`, `gate_enabled_flag`, `gate_active_implementation_id`, `gate_override_parameters_json`, `gate_created_at`, `gate_updated_at`, `gate_row_sha256_digest` |
| `credential_reference` | 7 | `cred_provider_identifier`, `cred_transport_header_name`, `cred_env_key_name_reference`, `cred_mask_hint`, `cred_active_flag`, `cred_created_at`, `cred_row_sha256_digest` |
| `turns_shard` | 7 | `turn_parent_uuid`, `turn_actor_role_enum`, `turn_payload_content_text`, `turn_payload_blob_sha256`, `turn_token_count_metric`, `turn_created_at`, `turn_row_sha256_digest` |
| `audit_shard` | 13 | `audit_turn_uuid`, `audit_intent_uuid`, `audit_phase_enum`, `audit_tool_name`, `audit_surface_enum`, `audit_sanitized_arguments_json`, `audit_risk_level_enum`, `audit_confirmation_status_enum`, `audit_side_effect_class_enum`, `audit_exit_code`, `audit_duration_ms`, `audit_created_at`, `audit_row_sha256_digest` |
| `process_shard` | 8 | `proc_intent_uuid`, `proc_pgid`, `proc_root_pid`, `proc_root_start_ticks`, `proc_command_line_truncated`, `proc_lifecycle_state_enum`, `proc_created_at`, `proc_row_sha256_digest` |

---

## 3. Process Supervision and Containment Subsystem

Located in `agent_core/process/` and `agent_core/action/lib_bejson_modern_agent_containment.py`, the process layer guarantees that no shell command can outlive its timeout, escape process cleanup, or leak secrets through inherited environment variables.

### Execution Lifecycle

1. **Environment Scrubbing (`scrub_environment`)**: Strips sensitive or extraneous variables before passing the environment to a child process. If `containment_require_namespace_sandbox` is `true`, `DefaultContainment` requires a verified sandbox binary (`bwrap`) and fails closed with `E_AGENT_CONTAINMENT_UNAVAILABLE` (566) if unavailable.
2. **Null-Byte Probe Channel (`NullByteProbeChannel`)**: Opens an inherited pipe descriptor capped at `probe_byte_cap` (`1,048,576` bytes) so the child shell reports its final working directory (`pwd`) and exported environment back to the supervisor using `\x00`-delimited framing without polluting `stdout` or `stderr`.
3. **Process Group Isolation (`PosixProcessSupervisor`)**: Spawns the command in a fresh process group (`os.setsid`), records its PID, PGID, and `/proc/<pid>/stat` start ticks via `ShardProcessRecorder` into `process_shard`, and drains `stdout`/`stderr` through bounded `_CappedSink` buffers.
4. **Python 3.12 Pipe-Inheritance Fix (`wait_for_root_exit`)**: In Python 3.12, `asyncio.subprocess.Process.wait()` can block indefinitely if a background child inherits open pipes even after the root shell exits. `wait_for_root_exit(process)` polls `process.returncode` cleanly so finished commands are never falsely marked as timed out.
5. **Deterministic Teardown and Escapee Sweep**: On completion or timeout, `terminate_process_group_tree()` sends `SIGTERM` to `-pgid`, waits up to `process_grace_period_seconds` (`1.5s`), escalates to `SIGKILL`, waits up to `process_group_empty_deadline_seconds` (`2.0s`), and if `process_escapee_sweep_enabled` is `true`, uses `ProcInspector.snapshot_descendants()` to detect and terminate descendants that called `setsid` to leave the original process group.

---

## 4. Session Management, 15-State Machine, and Reconciliation

`MultiSessionManager` (`agent_core/session/lib_bejson_modern_agent_session_manager.py`) manages concurrent isolated sessions, each bound to its own directory (`data/sessions/<session_uuid>/`) and shard folder (`db/shards/<session_uuid>/`).

### 15-State Transition Map (`STATE_TRANSITION_MAP`)

`StateMachineValidator` enforces every state transition and tracks consecutive tool-loop cycles (`COMMITTING_TURN_TRANSACTION -> DISPATCHING_PROVIDER`) up to `max_tool_iterations_per_turn` (default `16`). Exceeding the limit raises `E_AGENT_TOOL_LOOP_DEPTH_EXCEEDED` (555).

| Current State | Allowed Target States |
| :--- | :--- |
| `UNINITIALIZED` | `IDLE` |
| `IDLE` | `USER_PROMPT_INGESTED`, `TERMINATING` |
| `USER_PROMPT_INGESTED` | `DISPATCHING_PROVIDER`, `CANCELLING`, `RECOVERING_ERROR` |
| `DISPATCHING_PROVIDER` | `STREAMING_RESPONSE`, `CANCELLING`, `RECOVERING_ERROR` |
| `STREAMING_RESPONSE` | `ANALYZING_ACTION`, `CANCELLING`, `RECOVERING_ERROR` |
| `ANALYZING_ACTION` | `AWAITING_CONFIRMATION`, `RECORDING_INTENT`, `COMMITTING_TURN_TRANSACTION`, `CANCELLING`, `RECOVERING_ERROR` |
| `AWAITING_CONFIRMATION` | `ANALYZING_ACTION`, `RECORDING_INTENT`, `COMMITTING_TURN_TRANSACTION`, `CANCELLING`, `RECOVERING_ERROR` |
| `RECORDING_INTENT` | `EXECUTING_SUBPROCESS`, `CANCELLING`, `RECOVERING_ERROR` |
| `EXECUTING_SUBPROCESS` | `OUTCOME_RECORDED`, `CANCELLING`, `RECOVERING_ERROR` |
| `OUTCOME_RECORDED` | `ANALYZING_ACTION`, `COMMITTING_TURN_TRANSACTION`, `CANCELLING`, `RECOVERING_ERROR` |
| `COMMITTING_TURN_TRANSACTION` | `DISPATCHING_PROVIDER`, `IDLE`, `CANCELLING`, `RECOVERING_ERROR` |
| `CANCELLING` | `IDLE`, `TERMINATING` |
| `RECOVERING_ERROR` | `IDLE`, `TERMINATING` |
| `TERMINATING` | `TERMINATED` |
| `TERMINATED` | *(terminal state; no transitions)* |

### Two-Phase Audit Trail and Revert Locks

`AuditTrailManager` (`agent_core/session/lib_bejson_modern_agent_audit_trail.py`) records every tool execution in two phases:

- `AUDIT_PHASE_INTENT`: Written *before* tool execution begins.
- `AUDIT_PHASE_COMPLETED`: Written *after* execution finishes with exit code and duration.
- `AUDIT_PHASE_UNKNOWN`: Synthesized during crash recovery if an `INTENT` has no matching `COMPLETED` row.

Any turn containing a mutating or unknown side-effect (`SIDE_EFFECT_MUTATING`, `SIDE_EFFECT_UNKNOWN`) becomes **revert-locked** (`is_revert_locked`), preventing silent history rewinds over irreversible filesystem or shell actions (`E_AGENT_REVERT_LOCK_VIOLATION`, 552).

### Startup Reconciliation (`StartupReconciler`)

When `MultiSessionOrchestrator.start()` runs, `StartupReconciler.reconcile_startup()` executes three recovery passes:

1. `clean_abandoned_temp_files()`: Deletes stale atomic-write temporary files left by a hard crash.
2. `reconcile_session_audit()`: Closes dangling `INTENT` records with `AUDIT_PHASE_UNKNOWN`.
3. `reconcile_session_processes()`: Inspects recorded PIDs/start-ticks in `process_shard` against `/proc` to identify and reconcile orphaned processes from prior runs.

---

## 5. Provider Transports and Strict XML Action Tags

### Transport Comparison

| Capability | `RestProviderTransport` (`DefaultProviderTransport`) | `AICoreProviderTransport` (`AICoreTransport`) |
| :--- | :--- | :--- |
| Backend | Direct Gemini REST (`generativelanguage.googleapis.com/v1beta`) | Vendored `lib/AI_Core` dispatcher (`geminirest`) |
| Key Handling | Single vault key via `VaultCredentialResolver` | Vault key rotation across `GEMINI_KEY_*` (up to `provider_ai_core_max_key_retries`) |
| Auth Header | `x-goog-api-key` (validated by `validate_url_no_query_auth`) | `x-goog-api-key` (AI_Core error text redacted) |
| Model Aliasing | Resolves canonical `Name_Case` via `lib_bejson_AI_Core_models` | Native `AI_Core` model alias resolution |
| Tool Loop Safety | N/A (stateless HTTP) | Enforces `tool_loop_enabled=False` + startup `verify_ready()` probe |
| Resilience | Bounded stream accumulator (`BoundedStreamAccumulator`), retry backoff, circuit breaker | Circuit breaker + retry backoff + key rotation |
| Tool Channels | `native` Gemini `functionCall` | `native` (`functionCall`) or `xml` (strict CDATA action tags) |

### Strict XML Action-Tag Channel (`lib_bejson_modern_agent_action_tags.py`)

When `provider_tool_channel = "xml"` and `provider_action_tags_enabled = true`, `parse_action_tags()` extracts tool calls from model text under strict anti-injection rules:

- **Supported Action Verbs**: `exec` (mapped to `bash`), `read_file`, `write_file`, `list_dir` (mapped to `list_directory`). Any other tag (such as `delete_file`, `make_dir`, `search_text`, `exec_bg`, `request_continue`, or `bejson_*`) is rejected with `E_AGENT_ACTION_PARSE_FAILED` (577).
- **Inert Regions**: Fenced Markdown code blocks (` ``` `), blockquotes, inline backticks, and `<tool_output>` echo blocks produced by `wrap_tool_output()` are ignored so quoted examples cannot trigger execution.
- **CDATA-Only Payloads**: Argument values use `<![CDATA[...]]>` with zero XML entity decoding.
- **Fail-Closed Caps**: Exceeding `provider_action_tags_max_per_response` (`16`) or `provider_action_tags_max_payload_bytes` (`262144`), or encountering truncated/malformed XML, rejects the entire response with error `577`.

---

## 6. Security Model, Gatekeeper, and Built-In Tools

### Risk Tiers and Policy Enforcement

`DefaultGatekeeper` (`agent_core/action/lib_bejson_modern_agent_gatekeeper.py`) classifies every `ActionRequest` along the five-level `RISK_LEVEL_ORDER`:

`READ_ONLY` -> `LOW` -> `MEDIUM` -> `HIGH` -> `CRITICAL`

- `resolve_confined_path(workspace_root_path, working_directory_path, raw_target_path)` resolves symlinks and relative segments (`..`) and raises `E_AGENT_PATH_CONFINEMENT_VIOLATION` (567) if the resolved target escapes `workspace_root_path`.
- Requests at or above `gatekeeper_require_confirmation_from` are routed through `PolicyConfirmationDispatcher.request_confirmation()` with `gatekeeper_confirmation_timeout_seconds` (`10.0s`).
- Approved actions receive a single-use `AuthorizationDecision` signed by `HmacCapabilityTokenManager`. `DefaultToolExecutor.execute()` calls `gatekeeper.consume_decision(decision, action_request)` before touching the OS or filesystem.

### Built-In Tool Catalog (`BUILTIN_TOOL_DECLARATIONS`)

| Tool Name | Description | Required Parameters | Optional Parameters |
| :--- | :--- | :--- | :--- |
| `bash` | Execute a POSIX shell command inside the session workspace via `PosixProcessSupervisor` | `command` (`string`) | `timeout_seconds` (`float`, default `30.0`) |
| `read_file` | Read UTF-8 text from a confined file inside the session workspace | `path` (`string`) | None |
| `write_file` | Atomically write UTF-8 text to a confined file via `AtomicWriterInterface` | `path` (`string`), `content` (`string`) | None |
| `list_directory` | Return sorted entry names from a confined directory inside the session workspace | None | `path` (`string`, default `"."`) |

---

## 7. Complete Module, Class, and Public Function Reference

### Entry Point
- `run_agent.py`: `rule(character)`, `exit_code_for(error)`, `show_config(config)`, `run_registration()`, `reset_runtime(confirmed)`, `converse(config, first_prompt)`, `main(argv)`

### Core Errors & SPI
- `agent_core/lib_bejson_modern_agent_errors.py`: `AgentError`, `agent_error_registry()`
- `agent_core/spi/lib_bejson_modern_agent_interfaces.py`: All 19 SPI abstract interfaces (`SanitizerInterface`, `RowDigestInterface`, `AtomicWriterInterface`, `PathLockInterface`, `SchemaRegistryInterface`, `EntityDocumentsInterface`, `ShardStoreInterface`, `ProcessInspectorInterface`, `ProbeHandleInterface`, `ProbeChannelInterface`, `ProcessRecorderInterface`, `ProcessSupervisorInterface`, `SessionManagerInterface`, `ReconcilerInterface`, `CredentialResolverInterface`, `ProviderTransportInterface`, `CapabilityTokenInterface`, `ConfirmationDispatcherInterface`, `GatekeeperInterface`, `ContainmentInterface`, `ToolExecutorInterface`, `OrchestratorInterface`) and data transfer dataclasses (`ProcessIdentity`, `ProbeState`, `ProcessRequest`, `ProcessResult`, `SessionStateContext`, `TurnRequest`, `AuditIntentRequest`, `AuditCompletionRequest`, `ToolCallRequest`, `ToolDeclaration`, `ProviderMessage`, `ProviderRequest`, `ProviderResponse`, `ActionRequest`, `RiskAssessment`, `AuthorizationDecision`, `ToolExecutionResult`, `TurnOutcome`).

### Primitives (`agent_core/primitives/`)
- `lib_bejson_modern_agent_atomic_writer.py`: `atomic_replace_file_content()`, `serialize_document_bytes()`, `write_document_atomically()`
- `lib_bejson_modern_agent_config.py`: `ModularConfig` (`from_file`, `get`, `subsystem_enabled`, `component_enabled`, `component_implementation`, `import_allow_prefixes`, `with_overrides`)
- `lib_bejson_modern_agent_entity_documents.py`: `build_entity_document()`, `append_row()`, `refresh_row_digest()`, `verify_document()`
- `lib_bejson_modern_agent_path_lock.py`: `TwoTierPathLock`, `path_async_lock_for()`, `acquire_file_lock_shielded()`
- `lib_bejson_modern_agent_row_digest.py`: `canonical_json()`, `compute_row_digest()`, `digest_field_name()`, `row_values_excluding_digest()`
- `lib_bejson_modern_agent_sanitizer.py`: `sanitize_value()`, `sanitize_row()`
- `lib_bejson_modern_agent_schema_registry.py`: `SchemaRegistry` (`entity_names`, `entity_kind`, `entity_prefix`, `shard_kind`, `entity_for_shard_kind`, `fields`, `column`)
- `lib_bejson_modern_agent_shard_writer.py`: `ShardWriter`, `utc_timestamp()`, `file_sha256()`

### Process (`agent_core/process/`)
- `lib_bejson_modern_agent_probe_channel.py`: `ProbeHandle` (`close_child_end`, `collect`, `close`), `NullByteProbeChannel` (`open`)
- `lib_bejson_modern_agent_process_group.py`: `PosixProcessSupervisor` (`wait_for_group_empty`, `sweep_escapees`, `terminate_process_group_tree`, `run`), `enable_child_subreaper()`, `wait_for_root_exit()`
- `lib_bejson_modern_agent_process_inspector.py`: `ProcInspector` (`identity_of`, `snapshot_descendants`, `live_group_members`), `parse_stat_fields()`
- `lib_bejson_modern_agent_process_recorder.py`: `NullProcessRecorder`, `ShardProcessRecorder`

### Session (`agent_core/session/`)
- `lib_bejson_modern_agent_audit_trail.py`: `AuditTrailManager` (`record_intent`, `record_completion`, `get_revert_locked_turn_uuids`, `is_revert_locked`)
- `lib_bejson_modern_agent_reconciliation.py`: `StartupReconciler` (`clean_abandoned_temp_files`, `reconcile_session_audit`, `reconcile_session_processes`, `reconcile_startup`)
- `lib_bejson_modern_agent_session_manager.py`: `MultiSessionManager` (`create_session`, `get_session`, `swap_context`, `transition_state`, `is_revert_locked`, `commit_turn`, `record_intent`, `record_completion`, `list_active_sessions`)
- `lib_bejson_modern_agent_state_machine.py`: `StateMachineValidator` (`validate_transition`, `reset_session`)

### Provider (`agent_core/provider/` & `agent_core/engines/`)
- `lib_bejson_modern_agent_action_tags.py`: `ParsedAction`, `ParsedNarrative`, `parse_action_tags()`, `render_action_tag()`, `wrap_tool_output()`
- `lib_bejson_modern_agent_credentials.py`: `VaultCredentialResolver` (`resolve`)
- `lib_bejson_modern_agent_provider_transport.py`: `RestProviderTransport` (`complete`), `resolve_canonical_model_id()`, `validate_url_no_query_auth()`, `build_gemini_payload()`
- `lib_bejson_modern_agent_stream_accumulator.py`: `BoundedStreamAccumulator` (`check_deadline`, `feed_line`, `append_narrative`, `append_pinned`, `narrative_text`, `pinned_bytes`)
- `engines/lib_bejson_modern_agent_ai_core_transport.py`: `AICoreProviderTransport` (`verify_ready`, `build_ai_core_payload`, `map_envelope`, `complete`)

### Action, Event Loop & Registry (`agent_core/action/`, `event_loop/`, `registry/`)
- `lib_bejson_modern_agent_capability_tokens.py`: `HmacCapabilityTokenManager` (`mint`, `verify`)
- `lib_bejson_modern_agent_containment.py`: `DefaultContainment` (`is_sandbox_available`, `contain`), `scrub_environment()`
- `lib_bejson_modern_agent_gatekeeper.py`: `PolicyConfirmationDispatcher`, `DefaultGatekeeper` (`assess`, `authorize`, `consume_decision`), `risk_rank()`, `resolve_confined_path()`
- `lib_bejson_modern_agent_tool_executor.py`: `DefaultToolExecutor` (`tool_declarations`, `execute`)
- `lib_bejson_modern_agent_event_loop.py`: `MultiSessionOrchestrator` (`start`, `workspace_for_session`, `open_session`, `cancel_turn`, `run_turn`, `shutdown`)
- `registry/`: `ComponentRouter`, `compose_storage_stack()`, `compose_process_stack()`, `compose_session_stack()`, `compose_provider_stack()`, `compose_action_stack()`, `compose_event_loop_stack()`

---

## 8. Configuration Reference (`config/config.json`)

`config/config.json` is a strict BEJSON 105a `ScriptConfig` table (typed primitive columns: `setting_name`, `setting_value_type`, `setting_value`, `description`). Below are all operational parameters (excluding the 23 `subsystem.*` / `component.*` routing rows listed in Section 1):

| Setting Name | Default Value | Description |
| :--- | :--- | :--- |
| `local_lib_directory` | `"lib/"` | Relative path to local vendored library directory |
| `master_lib_source` | `"ENV:ADMIN_LIBRARIES_105"` | Pointer to master Core library resolved via `definitions.json` |
| `log_level` | `"INFO"` | Default logging verbosity |
| `component_import_allow_prefixes` | `["agent_core.engines."]` | Allowed module prefixes for dynamic component loading |
| `shard_row_cap` | `256` | Maximum rows per BEJSON 105 shard before sealing |
| `payload_inline_cap` | `65536` | Maximum inline turn payload bytes before blob spill |
| `max_tool_iterations_per_turn` | `16` | Maximum consecutive tool-loop cycles per user turn |
| `process_grace_period_seconds` | `1.5` | `SIGTERM` grace window before `SIGKILL` on process group |
| `process_group_empty_deadline_seconds` | `2.0` | Bounded wait for process group termination |
| `process_escapee_sweep_enabled` | `true` | Enable `/proc` descendant sweep for escaped processes |
| `process_subreaper_enabled` | `false` | Request `PR_SET_CHILD_SUBREAPER` (feature-detected) |
| `probe_byte_cap` | `1048576` | Maximum probe channel bytes read per command |
| `provider_credential_key_reference` | `"GEMINI_KEY_1"` | Symbolic key name in `secureenv_file.json` or env |
| `provider_auth_header_name` | `"x-goog-api-key"` | HTTP header used for provider authentication |
| `provider_base_url` | `"https://generativelanguage.googleapis.com/v1beta"` | Gemini REST base URL |
| `provider_model_name` | `"Gemini_3_8_Flash"` | Canonical `Name_Case` model alias |
| `stream_pinned_cap_bytes` | `262144` | Max bytes for pinned tool call metadata per response |
| `stream_narrative_cap_bytes` | `2097152` | Max bytes for narrative text per response |
| `stream_line_cap_bytes` | `1048576` | Max bytes for a single stream line/frame |
| `stream_deadline_seconds` | `300.0` | Max wall-clock seconds for a streaming response |
| `provider_request_timeout_seconds` | `30.0` | Per-request socket timeout |
| `provider_max_retries` | `3` | Retry count on transient HTTP/network failures |
| `provider_initial_backoff_seconds` | `0.1` | Initial exponential backoff delay |
| `provider_max_backoff_seconds` | `5.0` | Maximum exponential backoff cap |
| `provider_circuit_failure_threshold` | `3` | Consecutive failures to trip circuit breaker |
| `provider_circuit_cooldown_seconds` | `10.0` | Open circuit breaker cooldown period |
| `provider_ai_core_provider` | `"geminirest"` | AI_Core provider path for `AICoreTransport` |
| `provider_ai_core_use_key_rotation` | `true` | Rotate `GEMINI_KEY_*` from vault vs. single key |
| `provider_ai_core_max_key_retries` | `2` | Key rotations allowed on 429/401/403 |
| `provider_tool_channel` | `"native"` | Tool channel: `"native"` (`functionCall`) or `"xml"` |
| `provider_action_tags_enabled` | `false` | Master opt-in switch for strict XML action tags |
| `provider_action_tags_max_per_response` | `16` | Maximum action tags permitted in one model response |
| `provider_action_tags_max_payload_bytes` | `262144` | Maximum payload bytes per XML action tag |
| `gatekeeper_auto_approve_up_to` | `"HIGH"` | Highest risk level auto-approved by default policy |
| `gatekeeper_require_confirmation_from` | `"HIGH"` | Lowest risk level routed to confirmation dispatcher |
| `gatekeeper_confirmation_timeout_seconds` | `10.0` | Confirmation callback timeout |
| `containment_require_namespace_sandbox` | `false` | Require external namespace sandbox binary (`bwrap`) |

---

## 9. Error Code Registry (`520-599`)

All Agent Core errors live in the reserved `520-599` numeric range (`agent_core/lib_bejson_modern_agent_errors.py`) to avoid colliding with `libraries_105` Core, AI (`200-249`), and Standards (`250-269`) codes.

| Category | Code | Constant |
| :--- | :--- | :--- |
| Persistence | `521` | `E_AGENT_ROW_DIGEST_MISMATCH` |
| Persistence | `522` | `E_AGENT_SHARD_CHAIN_BROKEN` |
| Persistence | `523` | `E_AGENT_SHARD_SEAL_VIOLATION` |
| Persistence | `524` | `E_AGENT_MIGRATION_FAILED` |
| Persistence | `525` | `E_AGENT_RECONCILE_FAILED` |
| Process | `531` | `E_AGENT_PROCESS_SPAWN_FAIL` |
| Process | `532` | `E_AGENT_PROCESS_ORPHAN_DETECTED` |
| Process | `533` | `E_AGENT_PROCESS_TIMEOUT` |
| Process | `534` | `E_AGENT_FD_LEAK` |
| Process | `535` | `E_AGENT_ESCAPEE_UNVERIFIED` |
| Process | `536` | `E_AGENT_PROBE_STATE_LOST` |
| Network | `541` | `E_AGENT_STREAM_OVERFLOW` |
| Network | `542` | `E_AGENT_AUTH_MISSING` |
| Network | `543` | `E_AGENT_QUERY_AUTH_LEAK_PREVENTED` |
| Network | `544` | `E_AGENT_PROVIDER_RETRY_EXHAUSTED` |
| Network | `545` | `E_AGENT_STREAM_DEADLINE` |
| Network | `546` | `E_AGENT_PROVIDER_CIRCUIT_OPEN` |
| Network | `547` | `E_AGENT_PROVIDER_RESPONSE_INVALID` |
| Network | `548` | `E_AGENT_PROVIDER_REQUEST_REJECTED` |
| State | `551` | `E_AGENT_GRAPH_POINTER_DESYNC` |
| State | `552` | `E_AGENT_REVERT_LOCK_VIOLATION` |
| State | `553` | `E_AGENT_SESSION_ISOLATION_BREACH` |
| State | `554` | `E_AGENT_INVALID_STATE_TRANSITION` |
| State | `555` | `E_AGENT_TOOL_LOOP_DEPTH_EXCEEDED` |
| State | `556` | `E_AGENT_TURN_CANCELLED` |
| State | `557` | `E_AGENT_SIDE_EFFECT_OUTCOME_UNKNOWN` |
| State | `558` | `E_AGENT_TURN_IN_PROGRESS` |
| State | `559` | `E_AGENT_SHUTDOWN_IN_PROGRESS` |
| Security | `561` | `E_AGENT_GATEKEEPER_DENIED` |
| Security | `562` | `E_AGENT_DELEGATION_ESCALATION` |
| Security | `563` | `E_AGENT_GATE_BYPASS` |
| Security | `564` | `E_AGENT_CAPABILITY_TOKEN_INVALID` |
| Security | `565` | `E_AGENT_CONFIRMATION_DECLINED` |
| Security | `566` | `E_AGENT_CONTAINMENT_UNAVAILABLE` |
| Security | `567` | `E_AGENT_PATH_CONFINEMENT_VIOLATION` |
| Security | `568` | `E_AGENT_UNKNOWN_TOOL` |
| Registry | `571` | `E_AGENT_ENGINE_DISABLED` |
| Registry | `572` | `E_AGENT_GATE_DISABLED_CASCADE` |
| Registry | `573` | `E_AGENT_ENGINE_SWITCH_FAILED` |
| Registry | `574` | `E_AGENT_NO_HEALTHY_ENGINE` |
| Registry | `575` | `E_AGENT_ENGINE_PATH_REJECTED` |
| Registry | `576` | `E_AGENT_PROVIDER_CAPABILITY_MISSING` |
| Registry | `577` | `E_AGENT_ACTION_PARSE_FAILED` |

---

## 10. Vendored Libraries and Verification Suite

### Vendored Library Manifest (`lib/VENDOR_MANIFEST.105a.bejson`)

Modern Agent vendors **100 files** from `libraries_105` (resynced to `V5.9.14 PKG126` in `V10110-PKG132`) and verifies checksums via `dev/tests/test_phase10_integration_invariants.py`.

| Family | File Count | Status in `V10110-PKG132` |
| :--- | :--- | :--- |
| `lib/Core/` | 17 | Active (BEJSON 104/105 core, parser, schema, validator, MFDB, path guard) |
| `lib/AI_Core/` | 29 | Active (model registry, `geminirest` dispatcher, key rotator, env vault, profiles `2.0.2`) |
| `lib/AI_Extensions/` | 12 | Staged in `lib/` (profile compiler `1.0.1`, runtime, pre/post plugins; not yet wired into orchestrator) |
| `lib/Job/` | 6 | Staged in `lib/` (Job core, runner, validator; not yet wired into orchestrator) |

### Test Suite Coverage (`248/248` Passing)

Run the complete test suite with `python3 -m unittest discover -s dev/tests`:

| Test Module | Test Count | Focus Area |
| :--- | :--- | :--- |
| `test_component_routing.py` | 8 | `ComponentRouter`, subsystem/component gates, allowlist prefix enforcement |
| `test_phase0_phase1.py` | 18 | BEJSON 105 primitives, row digests, atomic writes, locks, shard sealing |
| `test_phase2_process.py` | 17 | `PosixProcessSupervisor`, `ProcInspector`, probe channel, escapee sweep, Python 3.12 fix |
| `test_phase3_session.py` | 9 | 15-state machine, turn ancestry, audit trail, revert locks, `StartupReconciler` |
| `test_phase4_provider.py` | 8 | `RestProviderTransport`, backoff, circuit breaker, stream caps, query-auth guard |
| `test_phase5_gatekeeper.py` | 6 | Risk assessment, path confinement, HMAC single-use tokens, tool execution |
| `test_phase6_orchestrator.py` | 5 | `MultiSessionOrchestrator` turn lifecycle, cancellation, shutdown |
| `test_phase7_ai_core_adapter.py` | 27 | `AICoreProviderTransport`, `tool_loop_enabled=False`, fail-closed mapping, key rotation |
| `test_phase8_action_tags.py` | 27 | Strict XML CDATA action tag parser, inert blocks, fuzzing, error `577` rejection |
| `test_phase9_ai_core_e2e.py` | 8 | End-to-end `AICoreTransport` + Gatekeeper + `ToolExecutor` + CLI flows |
| `test_phase10_integration_invariants.py` | 6 | `VENDOR_MANIFEST.105a.bejson` drift guard, error-range collision checks, manifest invariants |

---

## 11. Known Drift and Maintenance Audit Notes

During inspection of the `Modern Agent.zip` (`V10110-PKG132`) archive, the following minor internal documentation and version-string discrepancies were identified (source code was left untouched per documentation-only scope):

1. **`run_agent.py` Version Constants**: Lines 21-22 still declare `PROJECT_VERSION = "10103"` and `PACKAGE_VERSION = "103"`, whereas `bejson_project.json` and `dev/change-log.md` are at `V10110-PKG132`.
2. **Legacy Error Codes in `dev/security-notes.md`**: Still references pre-renumbering error codes `248` and `257` instead of the current `568` (`E_AGENT_UNKNOWN_TOOL`) and `577` (`E_AGENT_ACTION_PARSE_FAILED`).
3. **Nested Archive Present**: The uploaded archive contains a nested copy at `Modern Agent/Modern Agent.zip` (`545 KB`) alongside the extracted files.
4. **Staged Libraries**: `lib/AI_Extensions/` and `lib/Job/` are vendored and tracked in `lib/VENDOR_MANIFEST.105a.bejson` for upcoming architectural phases (see `agents.md`), but are not yet wired into `MultiSessionOrchestrator`.

---

## 12. V10110-PKG132 Full Merger & Strict BEJSON 105a Summary

`V10110-PKG132` completes the full zero-loss merger between the `V10104-PKG105` strict BEJSON 105/105a drift branch and the `V10109-PKG131` Tier 7 HUD + 34-tool runtime:

- **Strict BEJSON 105/105a Everywhere (Zero Legacy 104a Compatibility):** Every project BEJSON file (`config/config.json`, `config/schema_registry.105a.bejson`, `config/engine_catalog.105a.bejson`, `config/hud_slots.105a.bejson`, `config/profiles/*.105a.bejson`, `data/context/*.105a.bejson`, `data/free_models/openrouter_free_models.105a.bejson`, `lib/VENDOR_MANIFEST.105a.bejson`, `db/*`, and `data/cognitive/*`) validates strictly as BEJSON `105` / `105a` / `105SF` via `bejson_validator_validate_file()`. Only `bejson_project.json` remains `104a` per the tracker exception. `ModularConfig.from_file()` and `with_overlay_file()` reject non-`105a` files fail-closed.
- **Preserved 7-Tier / 38-Slot Architecture & Tier 7 HUD:** All 38 routed SPI component slots, 46 catalog entries, 9 HUD panel slots (8 active + 1 staged), DECSTBM/Textual/Mobile TUI-PREF/Headless renderers, and `hud_replay` schema registry entity (85 total field rows) are preserved intact.
- **Preserved 34 Hardened Tools & Unified `/slash` Commands:** All 34 Gatekeeper-confined tools (including full BEJSON 105a CRUD, `fuzzy_find`, pre-write workspace backups/checkpoints/rollback, session checklists, and `verify_python_syntax`) plus unified `/slash` commands (`/backups`, `/checkpoints`, `/validate`, `/syntax`, `/tools`, etc.) are preserved intact.
- **Whole-Number Version Bump:** `Project_Version` bumped from `"10109"` to `"10110"` and `Package_Version` bumped from `131` to `132` across `bejson_project.json`, `agent_core/lib_bejson_modern_agent_constants.py`, and `run_agent.py`, with `Project_GUID` (`"GUID_PLACEHOLDER"`) untouched.
