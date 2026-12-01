# Modern Agent Taxonomy Migration & Pre-Multi-Engine Preparation Report (Part 3)

**Target System:** `Modern_Agent_Design` (`V10107-PKG110`, 23 active `ComponentRouter` slots, 161 passing tests)
**Series Context:** Final report following Part 1 (*74-Feature Coverage & Integration Roadmap*) and Part 2 (*Multi-Engine Architecture & Implementation Blueprint*)
**Date:** November 29, 2026

---

## 1. Executive Audit of Today's Active Engine Taxonomy

Before adding the 24 drop-in engines specified in Part 2 (`ExtendedToolExecutor`, `PolicyRuleGatekeeper`, `BwrapContainmentEngine`, `StreamingCachedAICoreTransport`, `ParallelHookedOrchestrator`, etc.), `Modern_Agent` needs a clean, deterministic **module, class, interface, and config taxonomy**. Right now, the active codebase carries seven structural and naming debts that work fine for a single-engine runtime but will cause import collisions, config key clashes, and broken engine swaps the moment sibling engines are introduced.

### Verified Active Engine Snapshot (`config/config.json`)

Inspecting `config/config.json`, `agent_core/engines/*_components.py`, and `agent_core/registry/*_composer.py` reveals the exact state of all **23 currently active engine slots**:

- **22 of 23 slots** point to `Default*` aliases in `agent_core/engines/lib_bejson_modern_agent_<subsystem>_components.py`.
- **1 of 23 slots** (`component.provider.provider_transport.implementation`) points to `AICoreTransport`, which is the only engine whose actual class (`AICoreProviderTransport`) lives directly inside `agent_core/engines/lib_bejson_modern_agent_ai_core_transport.py`.
- **The other 22 concrete implementations** live outside `agent_core/engines/` inside `agent_core/primitives/`, `agent_core/process/`, `agent_core/session/`, `agent_core/provider/`, `agent_core/action/`, and `agent_core/event_loop/`, and are only re-exported as aliases in `agent_core/engines/*_components.py`.

### Seven Concrete Taxonomy Defects Identified in the Active Codebase

| # | Defect | Exact Evidence in `Modern_Agent.zip` | Multi-Engine Risk If Unfixed |
| :---: | :--- | :--- | :--- |
| **1** | **Opaque `Default*` Masking** | 22 active slots use `DefaultActionGatekeeper`, `DefaultActionExecutor`, `DefaultProcessContainment`, `DefaultOrchestrator`, etc. | `config.json` hides *which* strategy is running (e.g., `DefaultProcessContainment` is env-scrubbing only, not `bwrap`; `DefaultActionExecutor` is the 4-tool core). |
| **2** | **Split-Brain Engine Placement** | `AICoreProviderTransport` lives in `agent_core/engines/`, while its sibling `RestProviderTransport` lives in `agent_core/provider/` and `DefaultToolExecutor` lives in `agent_core/action/`. | New engines have no canonical home; `agent_core/engines/` will turn into an unindexed 30+ file flat directory. |
| **3** | **Default Identity Drift** | `lib_bejson_modern_agent_provider_components.py` aliases `DefaultProviderTransport = RestProviderTransport`, and `dev/dead_code.md` states `RestProviderTransport` is the default, while `config/config.json` activates `AICoreTransport`. | Ambiguous fallback semantics when `EngineSwitchCoordinator` cascades to a "default" engine. |
| **4** | **Concrete-Class Lock-In in `session_composer.py`** | `compose_session_stack()` resolves `state_machine` against concrete `StateMachineValidator` and `audit_trail` against concrete `AuditTrailManager`, whereas `session_manager` and `reconciler` use `SessionManagerInterface` and `ReconcilerInterface`. | Impossible to swap `state_machine` or `audit_trail` engines via `ComponentRouter` without inheriting concrete implementations. |
| **5** | **Mixed Domain Primitives & Engines** | `agent_core/action/lib_bejson_modern_agent_gatekeeper.py` mixes reusable helpers (`resolve_confined_path`, `risk_rank`) with two engines (`PolicyConfirmationDispatcher`, `DefaultGatekeeper`). | Sibling engines (`PolicyRuleGatekeeper`, `InteractiveTtyDispatcher`) must import from the default engine module, creating tight coupling. |
| **6** | **Flat Engine-Specific Config Keys** | `config/config.json` mixes engine-specific settings flatly at root (`provider_ai_core_provider`, `gatekeeper_auto_approve_up_to`, `containment_require_namespace_sandbox`). | Multiple engines per slot (e.g., `PolicyRuleGatekeeper` vs. `StarlarkPolicyGatekeeper`) will collide on flat setting names. |
| **7** | **Residual Direct Imports & Drift** | `entity_documents.py` calls `sanitizer`/`row_digest` directly instead of via SPI; `run_agent.py` uses short names (`rule`, `converse` per `dev/variable_naming_issues.md`) and reports `V10106-PKG106` vs. `bejson_project.json` `V10107-PKG110`. | Bypassing SPI breaks engine substitution for `sanitizer`/`row_digest`; version drift undermines release tracking. |

---

## 2. Canonical Multi-Engine Naming Taxonomy

To keep 100% compatibility with Elton Boehnen's `lib_bejson_<Family>_<submodule>` heritage convention and `ComponentRouter`'s `component_import_allow_prefixes = ["agent_core.engines."]` security boundary, adopt six deterministic naming rules across the entire repository.

### 2.1 Directory & Package Grammar

Partition `agent_core/engines/` into **six subsystem subpackages** mirroring the six tiers in `config/config.json`, plus a `shims/` (or root `*_components.py`) compatibility layer during migration:

- **Shared Domain Primitives (Non-Swappable Helpers & Data Contracts):**
  `agent_core/<tier_domain>/lib_bejson_modern_agent_<domain>_<helper>.py`
  *(Contains pure functions, parsers, validators, path confinement, digest math, and data structures imported by multiple engines.)*
- **Swappable Concrete Engines (Routed Exclusively by `ComponentRouter`):**
  `agent_core/engines/<subsystem>/lib_bejson_modern_agent_engine_<subsystem>_<strategy>.py`
- **Composable Decorator Wrappers (Stacked via `component.<subsys>.<comp>.wrappers`):**
  `agent_core/engines/<subsystem>/lib_bejson_modern_agent_wrapper_<subsystem>_<capability>.py`
- **SPI Interfaces (Abstract Contracts Only — Zero Concrete Logic):**
  `agent_core/spi/lib_bejson_modern_agent_interfaces.py` *(or split per tier under `agent_core/spi/` if >800 lines)*

Because every engine path starts with `agent_core.engines.`, the existing security policy `component_import_allow_prefixes = ["agent_core.engines."]` remains **100% unchanged**.

### 2.2 Class Naming Grammar (Banning Opaque `Default*` on New Engines)

Every engine class name must declare **Strategy + Role + `Engine`** (or **`Wrapper`** for decorators), never `Default*`:

| Artifact Type | Naming Pattern | Canonical Examples |
| :--- | :--- | :--- |
| **SPI Interface** | `<Role>Interface` | `GatekeeperInterface`, `StateMachineInterface`, `AuditTrailInterface`, `ToolExecutorInterface` |
| **Concrete Engine** | `<Strategy><Role>Engine` | `ShlexConfinementGatekeeperEngine`, `Core4ToolExecutorEngine`, `EnvScrubContainmentEngine`, `AiCoreGeminiRestTransportEngine` |
| **Decorator Wrapper** | `<Capability><Role>Wrapper` | `McpAugmentedToolExecutorWrapper`, `HookedToolExecutorWrapper`, `MemoryIndexShardStoreWrapper` |
| **Legacy Compatibility Alias** | `Default<Role>` *(deprecated shim only)* | `DefaultActionGatekeeper = ShlexConfinementGatekeeperEngine` (kept 1 release in `*_components.py`) |
| **Runtime Profile File** | `config/profiles/<profile_slug>.104a.bejson` | `baseline_v1.104a.bejson`, `interactive_dev.104a.bejson`, `headless_ci.104a.bejson`, `termux_lite.104a.bejson` |

### 2.3 Configuration Key & Discriminator Grammar

Separate **routing**, **gates**, and **engine-scoped parameters** cleanly in `config/config.json`:

| Namespace Prefix | Discriminator | Purpose | Example |
| :--- | :--- | :--- | :--- |
| `subsystem.<subsys>.enabled` | `SUBSYSTEM` | Master on/off switch for an entire tier | `subsystem.action.enabled = true` |
| `component.<subsys>.<comp>.enabled` | `COMPONENT` | On/off switch for one SPI slot | `component.action.containment.enabled = true` |
| `component.<subsys>.<comp>.implementation` | `COMPONENT` | Primary active engine class path | `agent_core.engines.action.lib_bejson_modern_agent_engine_action_containment_envscrub.EnvScrubContainmentEngine` |
| `component.<subsys>.<comp>.wrappers` | `COMPONENT` | Ordered list of decorator wrapper paths | `["agent_core.engines.action.lib_bejson_modern_agent_wrapper_action_mcp.McpAugmentedToolExecutorWrapper"]` |
| `component.<subsys>.<comp>.fallbacks` | `COMPONENT` | Ordered fallback engine paths on `health_check()` fail | `["agent_core.engines.action.lib_bejson_modern_agent_engine_action_containment_envscrub.EnvScrubContainmentEngine"]` |
| `engine.<subsys>.<strategy>.<param>` | `ENGINE_PARAM` | Engine-private setting (never collides with sibling engines) | `engine.provider.aicore_geminirest.use_key_rotation = true` |
| `gate.<domain>.<policy>` | `SECURITY` / `PROVIDER` / `STORAGE` / `EXECUTION` | Cross-engine invariant guard | `gate.security.path_confinement_enabled = true` |

---

## 3. Complete 23-Slot Active-to-Target Taxonomy Migration Matrix

The table below maps **every single one of the 23 active engine slots** in `config/config.json` today from its current opaque `Default*` alias to its canonical strategy-named engine class, target module path under `agent_core/engines/<subsystem>/`, and future multi-engine siblings.

| # | Active `config.json` Slot | Current Active Alias -> Underlying Class | Target Canonical Engine Class | Target Module Path (`agent_core/engines/...`) | Future Sibling Engines in Same Slot |
| :---: | :--- | :--- | :--- | :--- | :--- |
| 1 | `storage.sanitizer` | `DefaultSanitizer` -> `sanitizer.py` | `BejsonBoundarySanitizerEngine` | `storage/lib_bejson_modern_agent_engine_storage_sanitizer_boundary.py` | `RedactingSanitizerEngine` |
| 2 | `storage.row_digest` | `DefaultRowDigest` -> `row_digest.py` | `Sha256RowDigestEngine` | `storage/lib_bejson_modern_agent_engine_storage_digest_sha256.py` | `Blake2bRowDigestEngine` |
| 3 | `storage.atomic_writer` | `DefaultAtomicWriter` -> `atomic_writer.py` | `PosixAtomicWriterEngine` | `storage/lib_bejson_modern_agent_engine_storage_writer_posix.py` | `FsyncStrictAtomicWriterEngine` |
| 4 | `storage.path_lock` | `DefaultPathLock` -> `TwoTierPathLock` | `TwoTierPidPathLockEngine` | `storage/lib_bejson_modern_agent_engine_storage_lock_twotier.py` | `InMemoryAsyncLockEngine` (ephemeral CI) |
| 5 | `storage.schema_registry` | `DefaultSchemaRegistry` -> `SchemaRegistry` | `Bejson104aSchemaRegistryEngine` | `storage/lib_bejson_modern_agent_engine_storage_registry_104a.py` | `VersionedMigratingRegistryEngine` |
| 6 | `storage.entity_documents` | `DefaultEntityDocuments` -> `entity_documents.py` | `Bejson105EntityDocumentEngine` | `storage/lib_bejson_modern_agent_engine_storage_entity_105.py` | `Mfdb140EntityDocumentEngine` |
| 7 | `storage.shard_store` | `DefaultShardStore` -> `ShardWriter` | `HashChainedShardStoreEngine` | `storage/lib_bejson_modern_agent_engine_storage_shard_hashchain.py` | `CompactingShardStoreEngine`, `MemoryIndexShardStoreWrapper` |
| 8 | `process.process_inspector` | `DefaultProcessInspector` -> `ProcInspector` | `ProcfsProcessInspectorEngine` | `process/lib_bejson_modern_agent_engine_process_inspector_procfs.py` | `PsFallbackInspectorEngine` (macOS/restricted `/proc`) |
| 9 | `process.probe_channel` | `DefaultProbeChannel` -> `NullByteProbeChannel` | `Fd3NullByteProbeChannelEngine` | `process/lib_bejson_modern_agent_engine_process_probe_fd3.py` | `NoopProbeChannelEngine` (sandboxed `--unshare-all`) |
| 10 | `process.process_recorder` | `DefaultShardProcessRecorder` -> `ShardProcessRecorder` | `ShardProcessRecorderEngine` | `process/lib_bejson_modern_agent_engine_process_recorder_shard.py` | `NullProcessRecorderEngine` |
| 11 | `process.process_supervisor` | `DefaultProcessSupervisor` -> `PosixProcessSupervisor` | `PosixGroupSupervisorEngine` | `process/lib_bejson_modern_agent_engine_process_supervisor_posix.py` | `HardenedProcessSupervisorEngine`, `BackgroundTaskSupervisorEngine`, `PtySessionSupervisorEngine` |
| 12 | `session.state_machine` | `DefaultStateMachineValidator` -> `StateMachineValidator` | `StrictTurnStateMachineEngine` | `session/lib_bejson_modern_agent_engine_session_fsm_strict.py` | `SteerableTurnStateMachineEngine` |
| 13 | `session.audit_trail` | `DefaultAuditTrailManager` -> `AuditTrailManager` | `WriteAheadShardAuditEngine` | `session/lib_bejson_modern_agent_engine_session_audit_wal.py` | `OtelMirroringAuditEngine` |
| 14 | `session.session_manager` | `DefaultSessionManager` -> `MultiSessionManager` | `ShardedMultiSessionEngine` | `session/lib_bejson_modern_agent_engine_session_manager_sharded.py` | `ResumableCompactingSessionEngine`, `WorktreeSessionEngine` |
| 15 | `session.reconciler` | `DefaultReconciler` -> `StartupReconciler` | `StartupIntegrityReconcilerEngine` | `session/lib_bejson_modern_agent_engine_session_reconciler_startup.py` | `HybridWorktreeReconcilerEngine` |
| 16 | `provider.credential_resolver` | `DefaultCredentialResolver` -> `VaultCredentialResolver` | `SecureEnvVaultCredentialEngine` | `provider/lib_bejson_modern_agent_engine_provider_cred_vault.py` | `KeyringOAuthCredentialEngine`, `EnvOnlyCredentialEngine` |
| 17 | `provider.provider_transport` | `AICoreTransport` -> `AICoreProviderTransport` | `AiCoreGeminiRestTransportEngine` | `provider/lib_bejson_modern_agent_engine_provider_aicore_rest.py` | `StdlibGeminiRestTransportEngine`, `StreamingCachedAiCoreEngine`, `RoleSplitOrchestratorTransportEngine`, `MultiProviderRestEngine`, `InteractionsApiTransportEngine` |
| 18 | `action.capability_tokens` | `DefaultCapabilityTokens` -> `HmacCapabilityTokenManager` | `HmacSha256CapabilityTokenEngine` | `action/lib_bejson_modern_agent_engine_action_tokens_hmac.py` | `HierarchicalAttenuatingTokenEngine` |
| 19 | `action.confirmation_dispatcher` | `DefaultConfirmationDispatcher` -> `PolicyConfirmationDispatcher` | `ThresholdCallbackDispatcherEngine` | `action/lib_bejson_modern_agent_engine_action_confirm_threshold.py` | `InteractiveTtyDispatcherEngine`, `HeadlessSoftDenyDispatcherEngine`, `GuardianClassifierDispatcherEngine` |
| 20 | `action.gatekeeper` | `DefaultActionGatekeeper` -> `DefaultGatekeeper` | `ShlexConfinementGatekeeperEngine` | `action/lib_bejson_modern_agent_engine_action_gatekeeper_shlex.py` | `PolicyRuleGatekeeperEngine`, `StarlarkPolicyGatekeeperEngine` |
| 21 | `action.containment` | `DefaultProcessContainment` -> `DefaultContainment` | `EnvScrubContainmentEngine` | `action/lib_bejson_modern_agent_engine_action_containment_envscrub.py` | `BwrapContainmentEngine`, `ProxyBwrapContainmentEngine`, `SeatbeltContainmentEngine` |
| 22 | `action.tool_executor` | `DefaultActionExecutor` -> `DefaultToolExecutor` | `Core4ToolExecutorEngine` | `action/lib_bejson_modern_agent_engine_action_tools_core4.py` | `ExtendedToolExecutorEngine`, `McpAugmentedToolExecutorWrapper`, `HookedToolExecutorWrapper` |
| 23 | `event_loop.orchestrator` | `DefaultOrchestrator` -> `MultiSessionOrchestrator` | `SerialMultiSessionOrchestratorEngine` | `event_loop/lib_bejson_modern_agent_engine_loop_serial.py` | `ParallelHookedOrchestratorEngine`, `SubagentWorkflowOrchestratorEngine`, `AppServerAcpOrchestratorEngine` |

*Note on `RestProviderTransport`:* Today `RestProviderTransport` is inactive in `config/config.json` (superseded by `AICoreTransport`) yet still referenced in tests and `provider_components.py`. Under the new taxonomy it moves cleanly to `agent_core/engines/provider/lib_bejson_modern_agent_engine_provider_stdlib_rest.py` as `StdlibGeminiRestTransportEngine` and serves as the built-in zero-`AI_Core` fallback in `component.provider.provider_transport.fallbacks`.

---

## 4. Target Directory & Package Topology (`agent_core/` Post-Migration)

Separating **pure domain helpers** from **swappable engines** creates a crystal-clear dependency DAG where engines may import from `spi/` and domain helpers, but domain helpers and `registry/` **never** import concrete engines directly:

```text
agent_core/
├── lib_bejson_modern_agent_constants.py      # Centralized defaults, discriminators, gate descriptors
├── lib_bejson_modern_agent_errors.py         # Error registry 520-579 & deterministic exit codes
├── spi/
│   └── lib_bejson_modern_agent_interfaces.py # All 24 SPI interfaces (adds StateMachineInterface, AuditTrailInterface)
├── registry/
│   ├── lib_bejson_modern_agent_component_router.py    # Allow-listed resolve(), wrappers, fallbacks, reset()
│   ├── lib_bejson_modern_agent_engine_switcher.py     # Turn-boundary swap(), health_check(), E573/E574
│   ├── lib_bejson_modern_agent_storage_composer.py
│   ├── lib_bejson_modern_agent_process_composer.py
│   ├── lib_bejson_modern_agent_session_composer.py
│   ├── lib_bejson_modern_agent_provider_composer.py
│   ├── lib_bejson_modern_agent_action_composer.py
│   └── lib_bejson_modern_agent_event_loop_composer.py
├── primitives/                               # Shared Tier-1 pure helpers (config, bootstrap, path_lock, digest math)
├── process/                                  # Shared Tier-2 pure helpers (/proc stat parser, subreaper ctypes)
├── session/                                  # Shared Tier-3 pure helpers (ancestry graph helpers, turn builders)
├── provider/                                 # Shared Tier-4 pure helpers (action_tags, context_bubble, stream_accumulator, free_models)
├── action/                                   # Shared Tier-5 pure helpers (resolve_confined_path, risk_rank, scrub_environment)
├── engines/                                  # SOLE import-allow-listed package for all swappable engines
│   ├── storage/
│   │   ├── lib_bejson_modern_agent_engine_storage_sanitizer_boundary.py
│   │   ├── lib_bejson_modern_agent_engine_storage_digest_sha256.py
│   │   ├── lib_bejson_modern_agent_engine_storage_writer_posix.py
│   │   ├── lib_bejson_modern_agent_engine_storage_lock_twotier.py
│   │   ├── lib_bejson_modern_agent_engine_storage_registry_104a.py
│   │   ├── lib_bejson_modern_agent_engine_storage_entity_105.py
│   │   └── lib_bejson_modern_agent_engine_storage_shard_hashchain.py
│   ├── process/
│   │   ├── lib_bejson_modern_agent_engine_process_inspector_procfs.py
│   │   ├── lib_bejson_modern_agent_engine_process_probe_fd3.py
│   │   ├── lib_bejson_modern_agent_engine_process_recorder_shard.py
│   │   ├── lib_bejson_modern_agent_engine_process_recorder_null.py
│   │   └── lib_bejson_modern_agent_engine_process_supervisor_posix.py
│   ├── session/
│   │   ├── lib_bejson_modern_agent_engine_session_fsm_strict.py
│   │   ├── lib_bejson_modern_agent_engine_session_audit_wal.py
│   │   ├── lib_bejson_modern_agent_engine_session_manager_sharded.py
│   │   └── lib_bejson_modern_agent_engine_session_reconciler_startup.py
│   ├── provider/
│   │   ├── lib_bejson_modern_agent_engine_provider_cred_vault.py
│   │   ├── lib_bejson_modern_agent_engine_provider_aicore_rest.py
│   │   └── lib_bejson_modern_agent_engine_provider_stdlib_rest.py
│   ├── action/
│   │   ├── lib_bejson_modern_agent_engine_action_tokens_hmac.py
│   │   ├── lib_bejson_modern_agent_engine_action_confirm_threshold.py
│   │   ├── lib_bejson_modern_agent_engine_action_gatekeeper_shlex.py
│   │   ├── lib_bejson_modern_agent_engine_action_containment_envscrub.py
│   │   └── lib_bejson_modern_agent_engine_action_tools_core4.py
│   ├── event_loop/
│   │   └── lib_bejson_modern_agent_engine_loop_serial.py
│   ├── lib_bejson_modern_agent_storage_components.py     # Deprecated 1-release re-export shims
│   ├── lib_bejson_modern_agent_process_components.py     # Deprecated 1-release re-export shims
│   ├── lib_bejson_modern_agent_session_components.py     # Deprecated 1-release re-export shims
│   ├── lib_bejson_modern_agent_provider_components.py    # Deprecated 1-release re-export shims
│   ├── lib_bejson_modern_agent_action_components.py      # Deprecated 1-release re-export shims
│   └── lib_bejson_modern_agent_event_loop_components.py  # Deprecated 1-release re-export shims
└── cli/
    └── lib_bejson_modern_agent_slash_commands.py         # Future interactive slash & engine switch CLI
```

### Dependency Direction Enforcement Rule

Add a static AST lint test (`dev/tests/test_engine_import_boundaries.py`) enforcing three boundaries:
1. `agent_core/spi/` imports **stdlib and `errors.py` only** (zero imports from `engines/`, `registry/`, or domain folders).
2. `agent_core/registry/` imports **only from `spi/`, `constants.py`, `errors.py`, and `ModularConfig`** (never directly imports concrete classes from `agent_core/engines/` or `agent_core/session/`).
3. `agent_core/engines/<subsystem>/` imports **only from `spi/`, shared domain helpers, `constants.py`, `errors.py`, and `lib/`**—never cross-importing sibling concrete engines (except explicit decorator wrappers receiving `inner` via dependency injection).

---

## 5. Seven Pre-Multi-Engine Preparation Tasks (Do Before Writing New Engines)

Execute these seven surgical preparation tasks **before** building Wave 1 engines from Part 2. Every task keeps the 161-test baseline green and removes structural friction for all future engines.

### Prep 1: Close the Two Missing SPI Contracts (`session_composer.py`)

In `agent_core/registry/lib_bejson_modern_agent_session_composer.py` lines 16–17, `compose_session_stack()` currently imports concrete classes directly:
```python
from agent_core.session.lib_bejson_modern_agent_audit_trail import AuditTrailManager
from agent_core.session.lib_bejson_modern_agent_state_machine import StateMachineValidator
```
**Action:**
1. Define `StateMachineInterface` (`validate_transition`, `reset_tool_iterations`, `increment_tool_iterations`) and `AuditTrailInterface` (`record_intent`, `record_completion`, `is_revert_locked`) in `agent_core/spi/lib_bejson_modern_agent_interfaces.py`.
2. Make `StateMachineValidator` subclass `StateMachineInterface` and `AuditTrailManager` subclass `AuditTrailInterface`.
3. Update `session_composer.py` to resolve `"state_machine"` against `StateMachineInterface` and `"audit_trail"` against `AuditTrailInterface`, removing concrete imports from `registry/`.

### Prep 2: Extract Shared Domain Helpers Out of Engine Modules

Before creating sibling engines in `agent_core/engines/action/` and `agent_core/engines/provider/`, decouple pure shared utilities so new engines do not import from `DefaultGatekeeper` or `DefaultContainment`:

- Move `resolve_confined_path()`, `risk_rank()`, `DENIED_SHELL_EXECUTABLES`, and `DENIED_COMMAND_SUBSTRINGS` into `agent_core/action/lib_bejson_modern_agent_confinement_helpers.py`.
- Move `scrub_environment()`, `SENSITIVE_ENV_SUBSTRINGS`, and `SAFE_ENV_ALLOWLIST` into `agent_core/action/lib_bejson_modern_agent_env_scrub.py`.
- Keep re-exports in the original files (`from ... import resolve_confined_path`) so zero existing unit tests break.

### Prep 3: Eliminate Residual Direct-Import SPI Bypasses

Close the Phase 1 retrofit gaps documented in `FEATURE_MAP.md` Section 3:
- In `agent_core/primitives/lib_bejson_modern_agent_entity_documents.py`, allow `Bejson105EntityDocumentEngine` to accept injected `sanitizer: SanitizerInterface` and `row_digest: RowDigestInterface` (defaulting to the module helpers when called functionally) so swapping `storage.sanitizer` or `storage.row_digest` actually takes effect on entity document writes.
- In `run_agent.py`, route `definitions.json` loading through a clean bootstrap helper rather than calling `core_load_file` inline, and rename `rule` -> `build_rule_line` and `converse` -> `run_conversation` (resolving `dev/variable_naming_issues.md`).

### Prep 4: Standardize Composer Kwarg Forwarding (`**ignored_options`)

Today only `compose_provider_stack()` passes a rich superset of engine options while engines absorb unused kwargs via `**ignored_rest_only_options: Any`.
**Action:**
1. Pass `config=router.config` (or explicit subsystem config dict) from `compose_action_stack()`, `compose_session_stack()`, `compose_process_stack()`, `compose_storage_stack()`, and `compose_event_loop_stack()`.
2. Add `**_ignored_options: Any` to the `__init__` signatures of all 23 migrated baseline engine classes so any future engine can read its own `engine.<subsys>.<strategy>.*` keys without breaking sibling engine construction.

### Prep 5: Introduce Dual-Read Config Key Aliases in `ModularConfig`

To migrate flat engine settings (`provider_ai_core_provider`, `gatekeeper_auto_approve_up_to`, `containment_require_namespace_sandbox`) to namespaced `engine.<subsystem>.<strategy>.<param>` keys without breaking existing user `config/config.json` files:

```python
# In ModularConfig (agent_core/primitives/lib_bejson_modern_agent_config.py)
LEGACY_KEY_ALIASES = {
    "engine.provider.aicore_geminirest.provider": "provider_ai_core_provider",
    "engine.provider.aicore_geminirest.use_key_rotation": "provider_ai_core_use_key_rotation",
    "engine.provider.aicore_geminirest.max_key_retries": "provider_ai_core_max_key_retries",
    "engine.action.confirm_threshold.auto_approve_up_to": "gatekeeper_auto_approve_up_to",
    "engine.action.gatekeeper_shlex.require_confirmation_from": "gatekeeper_require_confirmation_from",
    "engine.action.containment_envscrub.require_namespace_sandbox": "containment_require_namespace_sandbox",
}
```

`ModularConfig.get_engine_setting(canonical_key, default)` checks `canonical_key` first, then falls back to `LEGACY_KEY_ALIASES[canonical_key]` with a one-time deprecation log warning.

### Prep 6: Create the BEJSON 104a Engine Catalog (`config/engine_catalog.104a.bejson`)

Create a machine-readable registry of every installed engine so `run_agent.py --list-engines`, `/engines`, and `EngineSwitchCoordinator` do not have to scan the filesystem or hardcode class lists:

```json
{
  "Format": "BEJSON",
  "Format_Version": "104a",
  "Format_Creator": "Elton Boehnen",
  "Records_Type": ["Engine_Catalog_Entry"],
  "Fields": [
    {"name": "engine_id", "type": "string"},
    {"name": "subsystem", "type": "string"},
    {"name": "component", "type": "string"},
    {"name": "class_path", "type": "string"},
    {"name": "role", "type": "string"},
    {"name": "supported_os", "type": "string"},
    {"name": "status", "type": "string"},
    {"name": "description", "type": "string"}
  ],
  "Values": [
    [
      "action.tools.core4",
      "action",
      "tool_executor",
      "agent_core.engines.action.lib_bejson_modern_agent_engine_action_tools_core4.Core4ToolExecutorEngine",
      "engine",
      "linux,termux,macos",
      "active_baseline",
      "Minimal 4-tool workspace executor (bash, read_file, write_file, list_directory)."
    ],
    [
      "provider.aicore.geminirest",
      "provider",
      "provider_transport",
      "agent_core.engines.provider.lib_bejson_modern_agent_engine_provider_aicore_rest.AiCoreGeminiRestTransportEngine",
      "engine",
      "linux,termux,macos",
      "active_baseline",
      "AI_Core Release 301 Gemini REST transport with key rotation and Context Bubble."
    ]
  ]
}
```

### Prep 7: Synchronize Version Metadata & Fix Stale Docs Before Branching

Align all version anchors to a single clean pre-multi-engine baseline (`V10108-PKG112`) before starting Wave 1:
- `bejson_project.json` (`V10107-PKG110` -> `V10108-PKG112`)
- `run_agent.py` (`PROJECT_VERSION = "10106"`, `PACKAGE_VERSION = "106"` -> `"10108"`, `"112"`)
- `dev/dead_code.md` (update stale note claiming `RestProviderTransport` is the active default; clarify it is `StdlibGeminiRestTransportEngine` fallback while `AiCoreGeminiRestTransportEngine` is active)
- `README.md`, `FEATURE_MAP.md`, and `dev/CHECKLIST.md` (update CLI flag table and active engine paths so docs match `run_agent.py` 1:1).

---

## 6. Zero-Downtime 5-Phase Migration Execution Protocol

Execute the taxonomy migration in five strictly isolated commits so rollback is trivial and all 161 existing tests pass after every single phase:

| Phase | Scope of Changes | Compatibility Guarantee | Verification Command |
| :---: | :--- | :--- | :--- |
| **Phase A: SPI & Helper Decoupling** | Add `StateMachineInterface`, `AuditTrailInterface`, `EngineHealthReport`, and `EngineLifecycleMixin` to `spi/`; extract `confinement_helpers.py` and `env_scrub.py`; update `session_composer.py` to use SPI interfaces. | 100% additive; zero file moves or config edits. | `python3 -m unittest discover -s dev/tests -v` (161 pass) |
| **Phase B: Create `agent_core/engines/<subsystem>/` Tree** | Move/wrap all 23 concrete baseline engines into `agent_core/engines/<subsystem>/lib_bejson_modern_agent_engine_*.py` with canonical strategy names and `**_ignored_options`. | Legacy `agent_core/engines/*_components.py` re-export all old `Default*` & `AICoreTransport` aliases pointing to the new canonical classes. | `python3 -m unittest discover -s dev/tests -v` (161 pass) |
| **Phase C: Config Migration & `engine_catalog.104a.bejson`** | Add `LEGACY_KEY_ALIASES` in `ModularConfig`; run `dev/tools/migrate_engine_taxonomy.py --dry-run` then `--apply` to rewrite `config/config.json` to canonical `agent_core.engines.<subsystem>.*` paths and generate `config/profiles/baseline_v1.104a.bejson`. | Any external script or test still referencing `DefaultActionExecutor` resolves identically via the shim layer. | `python3 run_agent.py --config` + `python3 -m unittest discover -s dev/tests -v` |
| **Phase D: Router v2 (`wrappers`, `fallbacks`, `EngineSwitchCoordinator`)** | Extend `ComponentRouter` with `wrappers` decorator stacking and `fallbacks` health cascade; add `EngineSwitchCoordinator` wired to `E573`/`E574`; add `test_engine_import_boundaries.py` and `test_taxonomy_migration_parity.py`. | Default config has empty `wrappers: []` and baseline fallback, preserving identical runtime behavior. | `python3 -m unittest discover -s dev/tests -v` (161 + new parity tests pass) |
| **Phase E: Clean Sync & Pre-Wave-1 Tag** | Rename `rule`/`converse` in `run_agent.py`, sync versions to `V10108-PKG112`, update `dev/dead_code.md` & `FEATURE_MAP.md`, and remove deprecated `*_components.py` shims **only** in the following major release (`V10109+`) after Wave 1–2 engines stabilize. | Zero-breakage transition window across `V10108`. | Full suite + `python3 run_agent.py --version` + `git status` clean |

### Automated Migration Helper Specification (`dev/tools/migrate_engine_taxonomy.py`)

Build a small stdlib-only migration tool in `dev/tools/migrate_engine_taxonomy.py` supporting two modes:
- `--dry-run`: Reads `config/config.json`, prints every `component.*.implementation` path that still points to a legacy `*_components.py` `Default*` alias, verifies the target canonical class is importable and passes `issubclass(..., <SPI>)`, and exits `0` without modifying disk.
- `--apply`: Creates a timestamped backup in `backups/config.json.<timestamp>.bak`, rewrites `component.*.implementation` rows to canonical `agent_core.engines.<subsystem>.*` paths via `AtomicFileWriter`, writes `config/engine_catalog.104a.bejson`, and runs `ModularConfig.from_file()` validation before exiting `0`.

---

## 7. Summary of Pre-Multi-Engine Readiness Criteria

`Modern_Agent` is officially ready to begin Wave 1 multi-engine development (`ExtendedToolExecutorEngine`, `ResumableCompactingSessionEngine`, `PolicyRuleGatekeeperEngine`, `BwrapContainmentEngine`, `StreamingCachedAiCoreEngine`) when all six readiness gates pass:

1. Every active `component.*.implementation` row in `config/config.json` resolves to a strategy-named class under `agent_core/engines/<subsystem>/` (zero opaque `Default*` paths in active config).
2. `agent_core/registry/` has zero imports from concrete engine or domain implementation files (`test_engine_import_boundaries.py` green).
3. All 24 SPI slots (including `StateMachineInterface` and `AuditTrailInterface`) are enforced by `ComponentRouter.resolve()`.
4. `ComponentRouter` supports `wrappers`, `fallbacks`, and `EngineSwitchCoordinator.swap()` with verified `E573` / `E574` error handling.
5. `config/engine_catalog.104a.bejson` and `config/profiles/baseline_v1.104a.bejson` validate cleanly against BEJSON 104a rules.
6. All 161 baseline tests plus the new taxonomy/boundary parity tests pass under both legacy shim aliases and canonical engine paths on Linux and Termux.

---

## 8. Concrete Code Templates for Pre-Multi-Engine Preparation

### 8.1 Missing SPI Interfaces (`agent_core/spi/lib_bejson_modern_agent_interfaces.py`)

Add `StateMachineInterface` and `AuditTrailInterface` directly inside `agent_core/spi/lib_bejson_modern_agent_interfaces.py` so `compose_session_stack()` drops its concrete imports from `agent_core.session`:

```python
class StateMachineInterface(ABC):
    """SPI contract for Tier 3 session turn state-machine validation."""

    @abstractmethod
    def validate_transition(self, session_uuid: str, current_state: str, target_state: str) -> None:
        """Raise E_AGENT_INVALID_STATE_TRANSITION (554) if current -> target is illegal."""

    @abstractmethod
    def check_tool_loop_bound(self, session_uuid: str, iteration_count: int) -> None:
        """Raise E_AGENT_TOOL_LOOP_DEPTH_EXCEEDED (555) when iteration_count exceeds cap."""


class AuditTrailInterface(ABC):
    """SPI contract for Tier 3 write-ahead INTENT/COMPLETED audit logging and revert locks."""

    @abstractmethod
    async def record_intent(self, session_uuid: str, intent_request: AuditIntentRequest) -> str:
        """Persist a write-ahead INTENT row and return its intent_uuid."""

    @abstractmethod
    async def record_completion(self, session_uuid: str, completion_request: AuditCompletionRequest) -> str:
        """Persist a COMPLETED or CANCELLED row closing intent_uuid."""

    @abstractmethod
    def is_revert_locked(self, session_uuid: str, target_turn_uuid: str, ancestry_path: List[str]) -> bool:
        """Return True if any mutating side effect occurred after target_turn_uuid."""
```

### 8.2 One-Release Deprecation Shim Pattern (`agent_core/engines/*_components.py`)

During the `V10108` transition release, keep all six `agent_core/engines/lib_bejson_modern_agent_<subsystem>_components.py` files as thin, zero-logic re-export shims so existing user `config/config.json` files and legacy test imports never break:

```python
"""
lib_bejson_modern_agent_action_components.py | Deprecated V10108 compatibility shim re-exporting canonical Tier 5 engines.
Remove in V10109+ after all config/config.json files migrate to agent_core.engines.action.* paths.
"""
import warnings

from agent_core.engines.action.lib_bejson_modern_agent_engine_action_confirm_threshold import (
    ThresholdCallbackDispatcherEngine,
)
from agent_core.engines.action.lib_bejson_modern_agent_engine_action_containment_envscrub import (
    EnvScrubContainmentEngine,
)
from agent_core.engines.action.lib_bejson_modern_agent_engine_action_gatekeeper_shlex import (
    ShlexConfinementGatekeeperEngine,
)
from agent_core.engines.action.lib_bejson_modern_agent_engine_action_tokens_hmac import (
    HmacSha256CapabilityTokenEngine,
)
from agent_core.engines.action.lib_bejson_modern_agent_engine_action_tools_core4 import (
    Core4ToolExecutorEngine,
)

VERSION = 10108

warnings.warn(
    "agent_core.engines.lib_bejson_modern_agent_action_components is deprecated; "
    "point config/config.json to agent_core.engines.action.* canonical engine paths.",
    DeprecationWarning,
    stacklevel=2,
)

DefaultCapabilityTokens = HmacSha256CapabilityTokenEngine
DefaultConfirmationDispatcher = ThresholdCallbackDispatcherEngine
DefaultActionGatekeeper = ShlexConfinementGatekeeperEngine
DefaultProcessContainment = EnvScrubContainmentEngine
DefaultActionExecutor = Core4ToolExecutorEngine
```

Apply the identical shim pattern to `storage_components.py`, `process_components.py`, `session_components.py`, `provider_components.py` (mapping `AICoreTransport -> AiCoreGeminiRestTransportEngine` and `RestTransport` / `DefaultProviderTransport -> StdlibGeminiRestTransportEngine`), and `event_loop_components.py` (`DefaultOrchestrator -> SerialMultiSessionOrchestratorEngine`).

### 8.3 Static Import-Boundary Lint Test (`dev/tests/test_engine_import_boundaries.py`)

Add this automated AST boundary check to `dev/tests/` so future contributors and coding agents cannot accidentally reintroduce cross-engine or concrete-registry coupling:

```python
"""Verify strict SPI dependency direction across spi/, registry/, and engines/."""
import ast
import unittest
from pathlib import Path

AGENT_CORE_ROOT = Path(__file__).resolve().parents[2] / "agent_core"


def _imported_modules(file_path: Path) -> set[str]:
    tree = ast.parse(file_path.read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found.add(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
    return found


class TestEngineImportBoundaries(unittest.TestCase):
    def test_spi_has_zero_engine_or_registry_imports(self) -> None:
        spi_file = AGENT_CORE_ROOT / "spi" / "lib_bejson_modern_agent_interfaces.py"
        for mod in _imported_modules(spi_file):
            self.assertFalse(
                mod.startswith(("agent_core.engines", "agent_core.registry", "agent_core.action",
                                "agent_core.provider", "agent_core.session", "agent_core.process")),
                f"SPI must stay pure; forbidden import {mod!r}",
            )

    def test_registry_never_imports_concrete_engines(self) -> None:
        registry_dir = AGENT_CORE_ROOT / "registry"
        for py_file in sorted(registry_dir.glob("*.py")):
            for mod in _imported_modules(py_file):
                self.assertFalse(
                    mod.startswith("agent_core.engines"),
                    f"{py_file.name} must resolve engines via ComponentRouter, not import {mod!r}",
                )

    def test_engines_do_not_cross_import_sibling_engines(self) -> None:
        engines_dir = AGENT_CORE_ROOT / "engines"
        for sub_dir in ("storage", "process", "session", "provider", "action", "event_loop"):
            tier_path = engines_dir / sub_dir
            if not tier_path.is_dir():
                continue
            for py_file in sorted(tier_path.glob("lib_bejson_modern_agent_engine_*.py")):
                for mod in _imported_modules(py_file):
                    if mod.startswith("agent_core.engines.") and not mod.endswith(py_file.stem):
                        self.fail(f"{py_file.name} cross-imports sibling engine {mod!r}; use SPI DI instead.")
```

---

## 9. Complete Legacy-to-Canonical Config Key Migration Table

Every flat engine-specific setting currently in `config/config.json` maps to an engine-namespaced key below. Cross-engine invariants (`gate.*`, `subsystem.*`, `component.*`, `log_level`, `component_import_allow_prefixes`) remain unchanged at root level.

| Current Flat Key in `config/config.json` | Target Canonical Key (`engine.<subsys>.<strategy>.<param>`) | Owning Engine | Discriminator |
| :--- | :--- | :--- | :--- |
| `shard_row_cap` | `engine.storage.shard_hashchain.row_cap` | `HashChainedShardStoreEngine` | `STORAGE` |
| `payload_inline_cap` | `engine.session.manager_sharded.payload_inline_cap` | `ShardedMultiSessionEngine` | `STORAGE` |
| `max_tool_iterations_per_turn` | `engine.session.fsm_strict.max_tool_iterations` | `StrictTurnStateMachineEngine` | `EXECUTION` |
| `process_grace_period_seconds` | `engine.process.supervisor_posix.grace_period_seconds` | `PosixGroupSupervisorEngine` | `EXECUTION` |
| `process_group_empty_deadline_seconds` | `engine.process.supervisor_posix.group_empty_deadline_seconds` | `PosixGroupSupervisorEngine` | `EXECUTION` |
| `process_escapee_sweep_enabled` | `engine.process.supervisor_posix.escapee_sweep_enabled` | `PosixGroupSupervisorEngine` | `EXECUTION` |
| `process_subreaper_enabled` | `engine.process.supervisor_posix.subreaper_enabled` | `PosixGroupSupervisorEngine` | `EXECUTION` |
| `probe_byte_cap` | `engine.process.probe_fd3.byte_cap` | `Fd3NullByteProbeChannelEngine` | `EXECUTION` |
| `provider_credential_key_reference` | `engine.provider.cred_vault.key_reference` | `SecureEnvVaultCredentialEngine` | `PROVIDER` |
| `provider_auth_header_name` | `engine.provider.cred_vault.auth_header_name` | `SecureEnvVaultCredentialEngine` | `PROVIDER` |
| `provider_base_url` | `engine.provider.stdlib_rest.base_url` | `StdlibGeminiRestTransportEngine` | `PROVIDER` |
| `provider_model_name` | `engine.provider.shared.model_name` | All `ProviderTransportInterface` engines | `PROVIDER` |
| `provider_ai_core_provider` | `engine.provider.aicore_rest.ai_core_provider` | `AiCoreGeminiRestTransportEngine` | `PROVIDER` |
| `provider_ai_core_use_key_rotation` | `engine.provider.aicore_rest.use_key_rotation` | `AiCoreGeminiRestTransportEngine` | `PROVIDER` |
| `provider_ai_core_max_key_retries` | `engine.provider.aicore_rest.max_key_retries` | `AiCoreGeminiRestTransportEngine` | `PROVIDER` |
| `provider_tool_channel` | `engine.provider.aicore_rest.tool_channel` | `AiCoreGeminiRestTransportEngine` | `PROVIDER` |
| `provider_action_tags_enabled` | `engine.provider.aicore_rest.action_tags_enabled` | `AiCoreGeminiRestTransportEngine` | `PROVIDER` |
| `provider_action_tags_max_per_response` | `engine.provider.aicore_rest.action_tags_max_per_response` | `AiCoreGeminiRestTransportEngine` | `PROVIDER` |
| `provider_action_tags_max_payload_bytes` | `engine.provider.aicore_rest.action_tags_max_payload_bytes` | `AiCoreGeminiRestTransportEngine` | `PROVIDER` |
| `provider_context_bubble_rebuild_interval` | `engine.provider.context_bubble.rebuild_interval` | `ContextRulesBubbleBuilder` / `AiCoreGeminiRestTransportEngine` | `PROVIDER` |
| `gatekeeper_auto_approve_up_to` | `engine.action.confirm_threshold.auto_approve_up_to` | `ThresholdCallbackDispatcherEngine` | `SECURITY` |
| `gatekeeper_require_confirmation_from` | `engine.action.gatekeeper_shlex.require_confirmation_from` | `ShlexConfinementGatekeeperEngine` | `SECURITY` |
| `gatekeeper_confirmation_timeout_seconds` | `engine.action.confirm_threshold.timeout_seconds` | `ThresholdCallbackDispatcherEngine` | `SECURITY` |
| `containment_require_namespace_sandbox` | `engine.action.containment_envscrub.require_namespace_sandbox` | `EnvScrubContainmentEngine` | `SECURITY` |

---

## 10. Existing Test Suite Impact Analysis (`dev/tests/`)

Auditing all 15 test suites in `dev/tests/` confirms that the 1-release shim layer allows **zero test rewrites during Phases A–C**:

| Test File | Current Direct Imports | Impact Under Phase A–D | Phase E Cleanup Action |
| :--- | :--- | :--- | :--- |
| `test_component_routing.py` | Imports `ComponentRouter` and resolves `Default*` via `config.json` | Zero breakage (shims resolve identically) | Add assertions for `wrappers`, `fallbacks`, and canonical `agent_core.engines.<subsys>.*` paths |
| `test_phase0_phase1.py` | Imports Tier 1 `primitives/` directly | Zero breakage (pure helpers remain in `primitives/`) | Add `Bejson105EntityDocumentEngine` injected-SPI test |
| `test_phase2_process.py` | Imports `process/` classes directly | Zero breakage (re-exported in `process/` during transition) | Point engine tests to `agent_core.engines.process.*` |
| `test_phase3_session.py` | Imports `session/` classes directly | Zero breakage | Add `StateMachineInterface` & `AuditTrailInterface` contract assertions |
| `test_phase4_provider.py` | Imports `RestProviderTransport` | Zero breakage | Update class reference to `StdlibGeminiRestTransportEngine` |
| `test_phase5_gatekeeper.py` | Imports `DefaultGatekeeper`, `PolicyConfirmationDispatcher`, `DefaultContainment`, `DefaultToolExecutor` | Zero breakage | Parameterize against both `ShlexConfinementGatekeeperEngine` and future `PolicyRuleGatekeeperEngine` |
| `test_phase6_orchestrator.py` | Imports `MultiSessionOrchestrator` | Zero breakage | Parameterize against `SerialMultiSessionOrchestratorEngine` and future `ParallelHookedOrchestratorEngine` |
| `test_phase7_ai_core_adapter.py` & `test_phase9_ai_core_e2e.py` | Imports `AICoreProviderTransport` from `agent_core.engines.lib_bejson_modern_agent_ai_core_transport` | Keep thin shim at old module path for 1 release | Point to `agent_core.engines.provider.lib_bejson_modern_agent_engine_provider_aicore_rest` |
| `test_phase8_action_tags.py`, `test_phase11_free_models.py`, `test_phase13_context_bubble_and_profile.py` | Import pure shared helpers in `agent_core/provider/` | **Unchanged permanently** (these remain shared helpers, not engines) | None required |
| `test_phase10_integration_invariants.py` & `test_phase12_constants_and_gates.py` | Validate error codes (`520–579`), discriminators, and `ModularConfig` | Add `ENGINE_PARAM` discriminator + `LEGACY_KEY_ALIASES` assertions | Update expected config key count |
