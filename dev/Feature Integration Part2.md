# Modern Agent Multi-Engine Architecture & Implementation Blueprint (Part 2)

**Target System:** `Modern_Agent_Design` (`V10107-PKG110`, 161 passing tests, Python 3.10+ stdlib-first, Linux & Android Termux ARM64, BEJSON 104a/105a/105 zero-SQL persistence)
**Companion Document:** Part 1 — *Modern Agent 74-Feature Coverage & Integration Roadmap* (Claude Code, OpenAI Codex, and Google Antigravity CLI)
**Date:** November 29, 2026

---

## 1. Multi-Engine Design Philosophy & Core Invariants

Part 1 audited 74 features across [Claude Code](https://www.google.com/search?q=https%3A%2F%2Fgithub.com%2Fanthropics%2Fclaude-code), [OpenAI Codex](https://www.google.com/search?q=https%3A%2F%2Flearn.chatgpt.com%2Fdocs%2Fconfig-file%2Fconfig-reference), and [Google Antigravity CLI](https://www.google.com/search?q=https%3A%2F%2Fantigravity.google%2Fdocs%2Fcli%2Freference%2F) and identified 37 high-impact, low-effort quick wins for `Modern_Agent`. However, treating those upgrades as in-place edits to `DefaultToolExecutor`, `DefaultActionGatekeeper`, `DefaultProcessContainment`, `AICoreTransport`, or `DefaultOrchestrator` would underuse Modern Agent's strongest architectural property: **config-routed, SPI-enforced engine replacement and turn-boundary switching**.

Inspecting `agent_core/registry/lib_bejson_modern_agent_component_router.py` and `agent_core/lib_bejson_modern_agent_errors.py` confirms that Modern Agent was explicitly engineered for multi-engine operation:

1. **Strict SPI Verification:** `ComponentRouter.resolve()` imports the configured class path from `config/config.json`, enforces `component_import_allow_prefixes` (`["agent_core.engines."]`), and validates `issubclass(implementation_class, interface)` before instantiation (`E_AGENT_ENGINE_PATH_REJECTED = 575`).
2. **Fail-Closed Gate Cascades:** Every subsystem and component sits behind a boolean gate (`subsystem.<name>.enabled` AND `component.<subsystem>.<component>.enabled`). Disabled subsystems raise `E_AGENT_GATE_DISABLED_CASCADE (572)`; disabled components raise `E_AGENT_ENGINE_DISABLED (571)`.
3. **Turn-Boundary Reset Hook:** `ComponentRouter.reset(subsystem_name, component_name)` drops cached singletons so a new implementation can be resolved cleanly between turns without restarting the process.
4. **Reserved Multi-Engine Error Codes:** `lib_bejson_modern_agent_errors.py` already reserves `E_AGENT_ENGINE_SWITCH_FAILED (573)` and `E_AGENT_NO_HEALTHY_ENGINE (574)` specifically for runtime switching and health-gated fallback chains.
5. **Multi-Engine Kwarg Tolerance:** `compose_provider_stack()` already demonstrates the poly-engine factory convention—passing a superset of config kwargs while concrete engines accept `**ignored_options: Any` for parameters owned by sibling engines.

### Non-Negotiable Invariants Across Every New Engine

Every drop-in engine specified in this blueprint must uphold all six Modern Agent invariants:

- **Zero Regressions to `Default*` Baselines:** All existing `Default*` engine classes remain untouched as verified fallback engines. The 161-test baseline (`python3 -m unittest discover -s dev/tests`) must remain 100% green at every commit.
- **Zero-SQL BEJSON Persistence:** All new state, profiles, hook trust hashes, MCP caches, and memory indexes persist in BEJSON 104a/105a/105 files via `AtomicWriterInterface` and `TwoTierPathLock`.
- **Python 3.10+ Stdlib-First Portability:** Every Wave 1–3 engine runs on pure Python standard library (`asyncio`, `urllib`, `hmac`, `hashlib`, `shlex`, `pathlib`, `json`, `re`, `difflib`, `resource`, `ctypes`) so Android Termux ARM64 stays a first-class host without `pip` compilation failures.
- **Fail-Closed Security Choke Point:** No tool engine, MCP adapter, skill injector, or subagent orchestrator may execute a side effect without passing through `GatekeeperInterface.assess()`, `GatekeeperInterface.authorize()`, and single-use `GatekeeperInterface.consume_decision()`.
- **Allow-Listed Engine Placement:** Every swappable engine class lives under `agent_core/engines/` so `ComponentRouter` allow-list enforcement never needs to be weakened.
- **Typed Error Governance:** New engine failures reuse Modern Agent's reserved error block (`520–579`) and deterministic CLI exit codes (`0`, `10`, `20`, `30`).

---

## 2. Multi-Engine Control Plane (`ComponentRouter` v2 & Switch Coordinator)

Today, `ComponentRouter` resolves a single static class path per `(subsystem, component)` key. To support live engine switching, host-adaptive fallback (e.g., `BwrapContainment` on Linux falling back to `DefaultProcessContainment` on Termux), and composable decorator stacks (e.g., `HookedToolExecutor` wrapping `McpAugmentedToolExecutor` wrapping `ExtendedToolExecutor`), Tier 6 needs three lightweight additions in `agent_core/registry/`.

### 2.1 Turn-Boundary Engine Switch Coordinator

Create `agent_core/registry/lib_bejson_modern_agent_engine_switcher.py` to operationalize the already-reserved error codes `E_AGENT_ENGINE_SWITCH_FAILED (573)` and `E_AGENT_NO_HEALTHY_ENGINE (574)`.

#### Switching Protocol (Strict 6-Step Transaction)

1. **Quiescence Gate:** Verify the target session is in `AGENT_STATE_IDLE` (reject mid-turn switches with `E_AGENT_TURN_IN_PROGRESS = 558` or `E_AGENT_ENGINE_SWITCH_FAILED = 573`).
2. **Allow-List & Interface Preflight:** Validate the candidate class path starts with `config.import_allow_prefixes()` and subclasses the slot's SPI `interface`.
3. **Isolated Instantiation & Health Check:** Instantiate the candidate outside the router cache and call `candidate.health_check()` (if provided by `EngineLifecycleMixin`). If instantiation or `health_check()` fails, leave the active engine untouched and raise `E_AGENT_ENGINE_SWITCH_FAILED (573)`.
4. **Atomic Swap:** Call `router.reset(subsystem, component)`, update the in-memory `ModularConfig` override table (or persist if requested), and bind the verified candidate into `router._instances[(subsystem, component)]`.
5. **Dependent Stack Re-Wiring:** Re-bind only the downstream reference affected by the swap (e.g., updating `orchestrator.provider_transport` after a provider swap or `tool_executor.containment` after a containment swap) without dropping open session state or active shard locks.
6. **Graceful Old-Engine Teardown:** Invoke `old_instance.close()` asynchronously if implemented (closing MCP stdio pipes, proxy sockets, or HTTP pools).

#### Health-Gated Fallback Chains (`E_AGENT_NO_HEALTHY_ENGINE = 574`)

Every component slot in `config/config.json` gains an optional companion key `component.<subsystem>.<component>.fallbacks` (list of class paths):

```json
[
  "component.action.containment.implementation",
  "agent_core.engines.lib_bejson_modern_agent_containment_engines.BwrapContainmentEngine",
  "Primary OS containment engine."
],
[
  "component.action.containment.fallbacks",
  [
    "agent_core.engines.lib_bejson_modern_agent_action_components.DefaultProcessContainment"
  ],
  "Ordered fallback engines if primary fails health_check()."
]
```

When `resolve_with_fallback()` runs at startup:
- On a Linux host with unprivileged user namespaces, `BwrapContainmentEngine.health_check()` succeeds and activates automatically.
- On Android Termux (where `bwrap` or user namespaces are absent), `BwrapContainmentEngine.health_check()` returns `(False, "bwrap unavailable")`, logs a structured warning, and cleanly falls back to `DefaultProcessContainment`—matching [Antigravity CLI's graceful sandbox degradation](https://www.google.com/search?q=https%3A%2F%2Fantigravity.google%2Fdocs%2Fsandbox%2F).
- If every candidate in `[primary, *fallbacks]` fails `health_check()`, the router fails closed with `E_AGENT_NO_HEALTHY_ENGINE (574)`.

### 2.2 Composable Decorator Chains (Solving Single-Slot Composition)

Several high-value features from both reference reports are naturally cross-cutting wrappers rather than monolithic replacements—for example, layering MCP tools on top of built-in tools, or layering `hooks.json` interception around `GatekeeperInterface` or `ToolExecutorInterface`.

Add optional `component.<subsystem>.<component>.wrappers` support to `ComponentRouter.resolve()`:

```python
# Resolution order: inner concrete engine -> wrapper[0] -> wrapper[1] ...
# Example config for action.tool_executor:
#   implementation: "agent_core.engines.lib_bejson_modern_agent_tool_engines.ExtendedToolExecutor"
#   wrappers: [
#       "agent_core.engines.lib_bejson_modern_agent_mcp_engines.McpAugmentedToolExecutor",
#       "agent_core.engines.lib_bejson_modern_agent_hook_engines.HookedToolExecutor"
#   ]
```

Each wrapper:
- Subclasses the exact same SPI interface (`ToolExecutorInterface`), so `ComponentRouter` validates every layer in the chain via `issubclass(wrapper_cls, interface)`.
- Accepts `inner=<instance>` plus `config=<ModularConfig>` in `__init__`.
- Can be toggled on or off independently via `config/config.json` without editing any other engine's source code.

### 2.3 Named Multi-Engine Runtime Profiles

Borrowing [OpenAI Codex's named profiles](https://www.google.com/search?q=https%3A%2F%2Flearn.chatgpt.com%2Fdocs%2Fconfig-file%2Fconfig-reference) (`$CODEX_HOME/<profile>.config.toml`) and [Claude Code's layered settings](https://www.google.com/search?q=https%3A%2F%2Fcode.claude.com%2Fdocs%2Fen%2Fsettings), store named BEJSON 104a profile overlays under `config/profiles/<profile_name>.104a.bejson`. Selecting `--profile <name>` merges the profile's `component.*` and `gate.*` rows over `config/config.json` before `ComponentRouter` initializes:

| Runtime Profile | `action.tool_executor` | `action.gatekeeper` | `action.confirmation_dispatcher` | `action.containment` | `provider.provider_transport` | `event_loop.orchestrator` |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `default` (Baseline) | `DefaultActionExecutor` | `DefaultActionGatekeeper` | `DefaultConfirmationDispatcher` | `DefaultProcessContainment` | `AICoreTransport` | `DefaultOrchestrator` |
| `interactive_dev` | `ExtendedToolExecutor` + `McpAugmentedToolExecutor` | `PolicyRuleGatekeeper` (`accept-edits`) | `InteractiveTtyDispatcher` | `BwrapContainmentEngine` (fallback: `Default`) | `StreamingCachedAICoreTransport` | `ParallelHookedOrchestrator` |
| `headless_ci` | `ExtendedToolExecutor` | `PolicyRuleGatekeeper` (`dontAsk`) | `HeadlessSoftDenyDispatcher` | `BwrapContainmentEngine` (required) | `StreamingCachedAICoreTransport` | `ParallelHookedOrchestrator` |
| `strict_audit` | `ExtendedToolExecutor` (read-only subset) | `PolicyRuleGatekeeper` (`plan`) | `InteractiveTtyDispatcher` (`strict`) | `ProxyBwrapContainmentEngine` | `RoleSplitOrchestratorTransport` | `DefaultOrchestrator` |
| `termux_lite` | `ExtendedToolExecutor` | `PolicyRuleGatekeeper` (`default`) | `InteractiveTtyDispatcher` | `DefaultProcessContainment` | `StreamingCachedAICoreTransport` | `ParallelHookedOrchestrator` |
| `autonomous_swarm` | `ExtendedToolExecutor` + `McpAugmentedToolExecutor` | `PolicyRuleGatekeeper` (`auto`) | `GuardianClassifierDispatcher` | `ProxyBwrapContainmentEngine` | `RoleSplitOrchestratorTransport` | `SubagentWorkflowOrchestrator` |

---

## 3. Minimal Backward-Compatible SPI Extensions

Auditing all 22 classes in `agent_core/spi/lib_bejson_modern_agent_interfaces.py` shows that **19 of 22 interfaces need zero changes** to support every drop-in engine in this specification. Only **3 additive default methods** and **1 optional lifecycle mixin** are required, all 100% backward-compatible with existing `Default*` implementations.

```python
# Additive extensions to agent_core/spi/lib_bejson_modern_agent_interfaces.py
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple


@dataclass(frozen=True)
class EngineHealthReport:
    healthy: bool
    engine_name: str
    reason_text: str = ""
    capabilities: Tuple[str, ...] = ()


class EngineLifecycleMixin:
    """Optional mixin for drop-in engines supporting preflight health checks and clean swap teardown."""

    def health_check(self) -> EngineHealthReport:
        return EngineHealthReport(healthy=True, engine_name=type(self).__name__)

    def capabilities(self) -> Tuple[str, ...]:
        return ()

    async def close(self) -> None:
        return None


# 1. ProviderTransportInterface (additive default method)
#    Default delegates to complete() so DefaultProviderTransport / AICoreTransport keep working unchanged.
async def stream_complete(
    self,
    request: "ProviderRequest",
    on_text_delta: Optional[Callable[[str], Awaitable[None]]] = None,
    on_thought_delta: Optional[Callable[[str], Awaitable[None]]] = None,
) -> "ProviderResponse":
    response = await self.complete(request)
    if on_text_delta and response.narrative_text:
        await on_text_delta(response.narrative_text)
    return response


# 2. SessionManagerInterface (additive default methods)
#    Enables --resume, /fork, and /compact without reaching directly into shard files from run_agent.py.
def hydrate_messages(self, session_uuid: str, max_turns: int = 200) -> List["ProviderMessage"]:
    raise NotImplementedError("hydrate_messages not implemented by this session_manager engine")

async def compact_session(
    self,
    session_uuid: str,
    summary_text: str,
    kept_tail_turns: int = 4,
) -> str:
    raise NotImplementedError("compact_session not implemented by this session_manager engine")


# 3. OrchestratorInterface (additive default method)
#    Enables Codex turn/steer and Antigravity send-immediately mid-turn steering.
async def steer_turn(self, session_uuid: str, prompt_text: str) -> bool:
    return False
```

### Composer Forward-Compatibility Rule

Update `compose_action_stack()`, `compose_session_stack()`, `compose_process_stack()`, and `compose_event_loop_stack()` to pass `config=router.config` (or filtered subsystem kwargs) alongside required positional/named dependencies—mirroring `compose_provider_stack()`. Every new engine constructor accepts `**ignored_options: Any` so switching engines never fails with `TypeError: unexpected keyword argument`.

---

## 4. Tier-by-Tier Multi-Engine Blueprints (24 Drop-In Engines)

Each tier below specifies the exact module path under `agent_core/engines/`, the SPI interface implemented, the `config/config.json` slot, the concrete features absorbed from Claude Code, Codex, and Antigravity CLI, and the failure/fallback contract.

---

### 4.1 Tier 1: Storage Engines (`agent_core/engines/lib_bejson_modern_agent_storage_engines.py`)

#### Engine 1: `CompactingShardStore`
- **Slot:** `component.storage.shard_store.implementation`
- **SPI:** `ShardStoreInterface` (`append`, `load_shards`, `verify_chain`, `write_blob`)
- **Features Absorbed:** Claude Code `/compact` & idle compaction, Codex local `compact.rs`, Antigravity `AGY_CLI_AUTO_COMPACT_OVERRIDE`.
- **Mechanics:**
  - Wraps or extends `DefaultShardStore` with a `COMPACTION_CHECKPOINT` marker row written into `turns_*.105a.bejson` while keeping every prior sealed shard and SHA-256 forward hash chain 100% intact (never deletes historical shards).
  - Adds `load_active_window(session_uuid)` which scans backward from the newest shard and stops at the most recent `COMPACTION_CHECKPOINT` row, cutting prompt reconstruction from `O(total_history)` to `O(since_checkpoint)`.
  - Preserves blob-spill references (`payload_inline_cap = 65536`) for oversized tool outputs and hook output spills.

#### Engine 2: `MemoryIndexShardStore`
- **Slot:** `component.storage.shard_store.implementation` (or decorator wrapper on `shard_store`)
- **SPI:** `ShardStoreInterface`
- **Features Absorbed:** Claude Code `MEMORY.md` auto-memory (200-line / 25 KB startup cap), Antigravity `/learn`, Codex `features.memories` (`$CODEX_HOME/memories/`).
- **Mechanics:**
  - Maintains a per-workspace BEJSON 105a memory table (`data/memory/<workspace_hash>.105a.bejson`) with columns `memory_key`, `category` (`user`, `feedback`, `project`, `reference`), `content`, `updated_at`, and `active`.
  - Exports a deterministic `MEMORY.md` projection capped at 200 lines / 25 KB so `ContextRulesBubbleBuilder` loads it into the static prompt prefix without breaking prompt caching.
  - Supports atomic `/learn` proposals: appends new rows only after explicit user confirmation in interactive mode.

---

### 4.2 Tier 2: Process Supervision Engines (`agent_core/engines/lib_bejson_modern_agent_process_engines.py`)

#### Engine 3: `HardenedProcessSupervisor`
- **Slot:** `component.process.process_supervisor.implementation`
- **SPI:** `ProcessSupervisorInterface` (`run`)
- **Features Absorbed:** Codex `codex-process-hardening` (`RLIMIT_CORE=0`, `PR_SET_DUMPABLE=0`, `LD_PRELOAD`/`DYLD_*` scrub), Antigravity `v1.5.14+` UNC/NT path rejection and hook process-group kills, Claude Code `BASH_MAX_OUTPUT_LENGTH` + 64 MiB spill-to-file + Linux cgroup/rlimit caps.
- **Mechanics:**
  - Applies `preexec_fn` hardening on POSIX child processes: `resource.setrlimit(RLIMIT_CORE, (0, 0))`, optional `RLIMIT_AS`/`RLIMIT_FSIZE`, and Linux `ctypes` `prctl(PR_SET_DUMPABLE, 0)`.
  - Rejects UNC (`\\server\share`), Windows device (`\\?\`), and NT object paths in command arguments before spawning (`E_AGENT_PATH_CONFINEMENT_VIOLATION = 567`).
  - Spills stdout/stderr exceeding inline thresholds (default 30 KB on exit `0`, 10 KB on non-zero exit, matching [Claude Code Bash limits](https://www.google.com/search?q=https%3A%2F%2Fcode.claude.com%2Fdocs%2Fen%2Ftools-reference)) into `data/sessions/<uuid>/blobs/` and returns a head+tail preview plus blob path so large compiler logs never trigger `E_AGENT_STREAM_OVERFLOW (541)`.

#### Engine 4: `BackgroundTaskProcessSupervisor`
- **Slot:** `component.process.process_supervisor.implementation`
- **SPI:** `ProcessSupervisorInterface`
- **Features Absorbed:** Claude Code auto-backgrounding on timeout + `Monitor` streaming watch, Antigravity `manage_task` (`list`, `status`, `send_input`, `kill`) and `/tasks`.
- **Mechanics:**
  - Tracks running background process groups in an in-memory registry keyed by `task_id` (`bg_<hex8>`) and persisted to `process_0001.105a.bejson`.
  - When a `ProcessRequest` specifies `wait_ms_before_async` (or exceeds its foreground timeout with `auto_background=True`), detaches stdout/stderr readers into background `asyncio.Task` ring buffers and returns immediately with `task_id` and partial output.
  - Exposes `list_tasks()`, `task_status(task_id)`, `send_input(task_id, text)`, `kill_task(task_id)`, and `watch_lines(task_id, callback)` for `ExtendedToolExecutor` and `/tasks`.
  - On `orchestrator.shutdown()`, reaps all active background process groups via `killpg` (`SIGTERM` -> 1.5s grace -> `SIGKILL`).

#### Engine 5: `PtySessionProcessSupervisor`
- **Slot:** `component.process.process_supervisor.implementation` (Linux/macOS optional engine)
- **SPI:** `ProcessSupervisorInterface`
- **Features Absorbed:** OpenAI Codex `unified_exec` (`exec_command` + `write_stdin`) and shell snapshots ([Inside the Codex Sandbox](https://www.google.com/search?q=https%3A%2F%2Fopenai.com%2Findex%2Finside-the-codex-sandbox%2F)).
- **Mechanics:**
  - Uses Python stdlib `pty.openpty()` + non-blocking `asyncio` FD readers to host persistent interactive shell sessions (REPLs, `pdb`, `git rebase -i`, build watchers).
  - Implements `health_check()` checking `pty.openpty()` availability; falls back cleanly to `HardenedProcessSupervisor` on restricted containers or non-POSIX hosts.
  - Enforces `background_terminal_max_timeout` (default 300s) and caps concurrent open PTYs per session (default 4).

---

### 4.3 Tier 3: Session & Reconciliation Engines (`agent_core/engines/lib_bejson_modern_agent_session_engines.py`)

#### Engine 6: `ResumableCompactingSessionManager`
- **Slot:** `component.session.session_manager.implementation`
- **SPI:** `SessionManagerInterface` + additive `hydrate_messages()` & `compact_session()`
- **Features Absorbed:** Claude Code `--resume`/`--continue`/`--fork-session`/`/rewind`, Codex `thread/resume` & `thread/fork`, Antigravity `v1.5.12+` zero-copy `/fork` and `/compact`.
- **Mechanics:**
  - `hydrate_messages(session_uuid)`: Reads `turns_*.105a.bejson` from the most recent `COMPACTION_CHECKPOINT` (or shard 1), restores content-addressed blobs when `payload_blob_sha256` is set, and reconstructs `List[ProviderMessage]` so `run_agent.py --resume <uuid>` and `--continue` work immediately.
  - `fork_session(source_uuid, from_turn_uuid=None)`: Allocates a new `session_uuid` in `session_registry.105.bejson`, copies turn metadata pointers up to `from_turn_uuid`, and symlinks/references immutable `blobs/` rather than deep-copying large workspace scratch directories.
  - `rewind_session(session_uuid, target_turn_uuid)`: Calls existing `is_revert_locked()` first—if any mutating side effect occurred after `target_turn_uuid`, fails closed with `E_AGENT_REVERT_LOCK_VIOLATION (552)` unless explicitly acknowledged as history-only revert (matching Codex `thread/revert`).
  - `compact_session(session_uuid, summary_text, kept_tail_turns=4)`: Appends a `COMPACTION_CHECKPOINT` turn row containing the summary and tail references while preserving the full immutable shard chain.

#### Engine 7: `WorktreeSessionManager`
- **Slot:** `component.session.session_manager.implementation`
- **SPI:** `SessionManagerInterface`
- **Features Absorbed:** Claude Code `--worktree` / `isolation: worktree` + anti-escape guards, Codex `codex exec --worktree`, Antigravity `Workspace: branch` subagent isolation.
- **Mechanics:**
  - On `open_session(..., isolate_worktree=True)` (when workspace is a Git repo), executes `git worktree add -b agy-wt-<short_id> <data_root>/worktrees/<uuid> HEAD` and binds `SessionStateContext.working_directory_path` and `workspace_root_path` to the isolated worktree.
  - Records `worktree_path` and `main_repo_path` in session metadata so `PolicyRuleGatekeeper` blocks `git -C <main_repo>`, `GIT_DIR=...`, and CWD escapes back into the main checkout.
  - Auto-removes clean worktrees (zero uncommitted changes and zero new commits) on session close; preserves dirty worktrees and prints the branch name for user review.

#### Engine 8: `HybridMemoryReconciler`
- **Slot:** `component.session.reconciler.implementation`
- **SPI:** `ReconcilerInterface` (`reconcile_startup`)
- **Features Absorbed:** Modern Agent startup reconciliation + Codex/Antigravity stale worktree sweep + hook trust-hash verification.
- **Mechanics:**
  - Runs all `DefaultReconciler` passes (stale PID locks, `INTENT -> UNKNOWN`, shard chain verification, orphan process sweep).
  - Additionally audits `data/worktrees/` for orphaned Git worktrees whose owner PIDs are dead, prunes expired hook-output spill files older than `hook_spill_ttl_hours`, and validates `.agents/hooks.json` SHA-256 digests against the user's trust ledger.

---

### 4.4 Tier 4: Provider & Context Engines (`agent_core/engines/lib_bejson_modern_agent_provider_engines.py`)

#### Engine 9: `StreamingCachedAICoreTransport`
- **Slot:** `component.provider.provider_transport.implementation`
- **SPI:** `ProviderTransportInterface` + additive `stream_complete()`
- **Features Absorbed:** Claude Code SSE streaming + 3-layer exact prefix caching + `system/api_retry` telemetry, Codex append-only prefix preservation, Antigravity `v1.5.17` 503 continuation resilience + `/thinking` inline thoughts.
- **Mechanics:**
  - Implements `stream_complete()` using Gemini `streamGenerateContent?alt=sse` via stdlib `urllib` + `StreamAccumulator`, invoking `on_text_delta` and `on_thought_delta` callbacks live as chunks arrive while enforcing `stream_pinned_cap_bytes`, `stream_narrative_cap_bytes`, and `stream_deadline_seconds`.
  - **Prefix-Cache Stability:** Freezes Context Bubble ranks 1–3 (`core_necessity_instructions`, `profile`, `persistent_policy`) and sorted `tool_declarations` into an immutable static system prefix. Any mid-session changes (new CWD, newly activated glob rule, mode change) are appended as trailing context messages rather than mutating the system prompt, preserving high cache hit rates.
  - **503 Continuation Recovery:** On mid-stream `503` / capacity exhaustion after partial text (with zero emitted tool calls), retries with exponential backoff + jitter and honors `Retry-After` headers; discards any partial/truncated tool calls on cancel or non-`STOP` finish reasons.

#### Engine 10: `RoleSplitOrchestratorTransport`
- **Slot:** `component.provider.provider_transport.implementation`
- **SPI:** `ProviderTransportInterface` (composite/meta-transport)
- **Features Absorbed:** Claude Code `opusplan` model alias, Antigravity CLI `v1.5.14–v1.5.17` independent Planner/Executor model + effort selector with single-agent collapse.
- **Mechanics:**
  - Holds two configured inner `ProviderTransportInterface` instances: `planner_transport` (e.g., `Gemini_4_Pro` or high-effort model) and `executor_transport` (e.g., `Gemini_3_6_Flash` / `Gemini_3_8_Flash`).
  - Routes initial planning turns, `/plan` mode turns, and post-failure recovery turns to `planner_transport`; routes routine multi-step tool execution iterations (`tool_iterations > 0`) to `executor_transport`.
  - **Automatic Collapse:** Mirrors Antigravity `v1.5.17`: if `planner_model == executor_model` and `planner_effort == executor_effort`, collapses directly to a single transport instance with zero routing overhead.

#### Engine 11: `MultiProviderRestTransport`
- **Slot:** `component.provider.provider_transport.implementation`
- **SPI:** `ProviderTransportInterface`
- **Features Absorbed:** OpenAI Codex `wire_api = "responses"` + `--oss` Ollama/LMStudio (`http://localhost:11434/v1`) + custom `[model_providers.<id>]`, Modern Agent's existing `openrouter_free_models.104a.bejson` catalog.
- **Mechanics:**
  - Pure-stdlib HTTP client speaking both OpenAI Chat Completions / Responses JSON wire formats and Gemini REST, selected by `provider_wire_protocol` (`geminirest`, `openai_responses`, `openai_chat`).
  - Enables offline local models (`ollama` / `lmstudio` on localhost) and free OpenRouter models already pulled by `run_agent.py --pull-free-models`, with automatic fallback to strict XML `<action>` tags (`lib_bejson_modern_agent_action_tags.py`) for models lacking native function calling.
  - Retains header-only auth, `E_AGENT_QUERY_AUTH_LEAK_PREVENTED (543)`, circuit breaking, and key rotation.

#### Engine 12: `InteractionsApiTransport`
- **Slot:** `component.provider.provider_transport.implementation`
- **SPI:** `ProviderTransportInterface`
- **Features Absorbed:** Vendored `lib/AI_Core/lib_bejson_AI_Core_client_geminiinteractions.py` (`/v1beta/interactions`, `steps[]` parsing, model-bound `previous_interaction_id` chaining).
- **Mechanics:**
  - Resolves the reconciliation blocker noted in `lib_bejson_modern_agent_ai_core_transport.py` line 38 (`# Interactions keeps state server-side: needs a written reconciliation first`) by storing `last_interaction_id` and `bound_model` in `SessionStateContext` metadata.
  - Automatically resets `previous_interaction_id` and falls back to full local message replay whenever the user switches models, forks a session, rewinds, or hits a `404` expired-interaction error.

#### Engine 13: `ContextRulesBubbleBuilder` (Context Extension Engine for Tier 4)
- **Slot:** `component.provider.context_builder.implementation` (new optional slot in `provider_composer`, defaulting to existing `setup_modern_agent_context_bubble`)
- **Features Absorbed:** Claude Code `CLAUDE.md` + `.claude/rules/*.md` (`paths:` globs) + `@import` (4 hops), Codex root-down `AGENTS.md`/`AGENTS.override.md` + 32 KiB cap, Antigravity `.agents/rules/*.md` (`always_on`, `model_decision`, `glob`), 24 KB per-file / 20K-token rule ceiling with auto-demotion to path pointers, and `SKILL.md` progressive disclosure + `!`cmd`` injection.
- **Mechanics:**
  - **Root-Down Discovery:** Walks from Git repo root (or workspace root) down to `cwd`, collecting `AGENTS.override.md` -> `AGENTS.md` -> `CLAUDE.md` -> `GEMINI.md` with canonical-path deduplication.
  - **Frontmatter Rule Loader:** Scans `.agents/rules/*.md` and `~/.gemini/config/rules/*.md` (1-level depth). `always_on` rules inject into Context Bubble rank 3; `model_decision` rules inject only `(path, description)`; `glob` rules register file patterns and lazy-load when `read_file`/`edit_file`/`write_file` touches a matching path.
  - **Budget Guard & Auto-Demotion:** Enforces a 24,000-byte per-file ceiling (line-boundary truncation) and a 20,000-token aggregate rule ceiling; when exceeded, demotes the largest rules to lightweight `- <path>: <description>` pointers so the model reads them on demand.
  - **Skill Discovery (`SKILL.md`):** Scans `.agents/skills/*/SKILL.md`, `~/.agents/skills/*/SKILL.md`, and `~/.gemini/config/skills/*/SKILL.md`, injecting only `name` + `description` upfront. On `/<skill>` or model `load_skill(name)`, reads the full body and evaluates `` !`command` `` blocks through `GatekeeperInterface` before injection.

---

### 4.5 Tier 5: Action, Policy, Confirmation & Containment Engines

Tier 5 has **five independent swappable slots** in `compose_action_stack()` (`capability_tokens`, `confirmation_dispatcher`, `gatekeeper`, `containment`, `tool_executor`). This makes Tier 5 the single highest-leverage target for multi-engine expansion.

#### Engine 14: `ExtendedToolExecutor`
- **Slot:** `component.action.tool_executor.implementation`
- **SPI:** `ToolExecutorInterface` (`tool_declarations`, `execute`)
- **Features Absorbed:** Claude Code `Edit`, bounded `Read`, `Grep`, `Glob`, `WebFetch`, `AskUserQuestion`; Codex V4A `apply_patch`; Antigravity `replace_file_content`, `multi_replace_file_content`, `grep_search`, `find_by_name`, `update_steps`.
- **Mechanics:** Every tool call consumes its single-use Gatekeeper `AuthorizationDecision` before execution and resolves paths via `resolve_confined_path()`. Full 10-tool catalog:

| Tool Name | Risk / Side Effect | Core Contract & Guardrails |
| :--- | :--- | :--- |
| `read_file` | `READ_ONLY` | Optional `start_line`, `end_line` (1-indexed); prefixes line numbers (`1: ...`); enforces 256 KB / 25,000-token cap with truncation notice. |
| `edit_file` | `MEDIUM` / `MUTATING` | Exact unique `old_string` -> `new_string` replacement (`replace_all: false` default); fails closed if 0 or >1 matches; writes via `AtomicWriterInterface`. |
| `apply_patch` | `MEDIUM` / `MUTATING` | Pure-Python V4A multi-file diff parser (`*** Begin Patch` / `*** Add File:` / `*** Update File:` / `*** Delete File:` / `@@` context hunks); validates all hunks in memory before committing atomically. |
| `write_file` | `MEDIUM` / `MUTATING` | Full UTF-8 atomic write (retained from `DefaultToolExecutor` for new files). |
| `list_directory` | `READ_ONLY` | Confined directory listing with optional `recursive` and `max_depth` (default 1). |
| `grep_search` | `READ_ONLY` | Prefers bundled/system `rg` (`--json` or `--line-number`) with pure-Python `re` fallback; respects `.gitignore`, caps matches (default 200), never invokes shell interpolation. |
| `glob_files` | `READ_ONLY` | Confined `Path.rglob` / `fnmatch` pattern search sorted by `mtime` descending, capped at 100 entries (matching Claude Code `Glob`). |
| `bash` | `READ_ONLY` or `HIGH` | Delegated through `ContainmentInterface` + `ProcessSupervisorInterface` with fd-3 probe capture and 30 KB/10 KB spill-to-blob. |
| `web_fetch` | `MEDIUM` / `READ_ONLY` | Stdlib `urllib` GET with 15m in-memory/disk cache, HTML-to-Markdown/text stripping, 100 KB cap, and strict SSRF block on `localhost`, `127.0.0.0/8`, `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, `169.254.0.0/16`, `::1`, `fc00::/7`. |
| `update_steps` | `READ_ONLY` | Updates session step checklist (`[{step, status: pending|in_progress|completed}]`) emitted to CLI/NDJSON stream. |

#### Engine 15: `McpAugmentedToolExecutor` (Decorator Engine)
- **Slot:** `component.action.tool_executor.wrappers`
- **SPI:** `ToolExecutorInterface`
- **Features Absorbed:** Claude Code MCP client (`stdio` + `streamable-http`), Discovery Cache, `mcp__<server>__<tool>` namespacing; Codex `required = true` server init gating; Antigravity disk-backed lazy tool loading + `call_mcp_tool` meta-tool ([Antigravity MCP](https://www.google.com/search?q=https%3A%2F%2Fantigravity.google%2Fdocs%2Fmcp%2F)).
- **Mechanics:**
  - Reads `<workspace>/.agents/mcp_config.json` (only if workspace is trusted) and `~/.gemini/config/mcp_config.json`.
  - Pure-stdlib `asyncio` JSON-RPC 2.0 client supporting `stdio` (managed by `ProcessSupervisorInterface` with `SIGINT -> 100ms -> SIGTERM -> 400ms -> SIGKILL` teardown) and `streamable_http` (via `urllib` / `asyncio.to_thread`).
  - **Lazy Loading Default:** Writes discovered tool JSON schemas to `data/mcp_cache/<server>/<tool>.json` and exposes only the server/tool index plus a single `call_mcp_tool(server_name, tool_name, arguments)` declaration to the model—preventing 100+ MCP tools from bloating prompt tokens. Servers marked `"eager": true` register directly as `mcp__<server>__<tool>`.
  - Every MCP invocation routes through `GatekeeperInterface` (`mcp(<server>/<tool>)`) before hitting the transport.

#### Engine 16: `PolicyRuleGatekeeper`
- **Slot:** `component.action.gatekeeper.implementation`
- **SPI:** `GatekeeperInterface` (`assess`, `authorize`, `consume_decision`)
- **Features Absorbed:** Claude Code 6 execution modes + `deny -> ask -> allow` evaluation + compound Bash parser; Antigravity `action(target)` unified rule syntax + write-implies-read + shell substitution fallback; Codex composable `[permissions.<name>]` profiles protecting `.git`/`.env`/`hooks.json`.
- **Mechanics:**
  - **Execution Modes (`agent_execution_mode`):**
    - `default`: Read-only tools auto-approved; mutating file edits (`MEDIUM`) and non-read-only shell commands (`HIGH`) route to `ConfirmationDispatcherInterface`.
    - `accept-edits`: Auto-approves workspace `edit_file`, `apply_patch`, `write_file`; still prompts on `HIGH` shell/network actions.
    - `plan`: Forces read-only mode—blocks all `MUTATING` tools (`E_AGENT_GATEKEEPER_DENIED = 561`) except writing a plan artifact.
    - `auto`: Routes `HIGH` actions to `GuardianClassifierDispatcher` while keeping protected dotfiles (`.git/`, `.env`, `config/config.json`, `hooks.json`, `mcp_config.json`) strictly gated.
    - `dontAsk`: Auto-denies any action that would prompt (`E_AGENT_CONFIRMATION_DECLINED = 565`); ideal for CI.
  - **Declarative Rule Engine (`Deny > Ask > Allow`):** Evaluates `action(target)` descriptors (`read_file(glob)`, `write_file(glob)`, `command(prefix)`, `command(regex:...)`, `web_fetch(domain)`, `mcp(server/tool)`) with implicit `write_file(P) => read_file(P)` and `deny read_file(P) => deny write_file(P)`.
  - **Hardened Shell Construct Parser:** Splits compound commands on `&&`, `||`, `;`, `|`, `|&`, `&`, and newlines; strips transparent wrappers (`timeout`, `time`, `nice`, `nohup`, `env`) to inspect the inner executable; **disables prefix auto-approval** and escalates to `HIGH` + full-line exact match whenever command substitution (`$(...)`, backticks, `<(...)`), brace expansion (`{a,b}`), exec wrappers (`watch`, `setsid`, `flock`, `xargs`), destructive `find` flags (`-exec`, `-delete`), or commands >10,000 chars appear.
  - Preserves 100% of `DefaultGatekeeper`'s HMAC capability token verification (`_verify_capability_token`) and single-use `consume_decision()` anti-bypass guard (`E_AGENT_GATE_BYPASS = 563`).

#### Engine 17: `StarlarkPolicyGatekeeper` (Optional Policy Engine)
- **Slot:** `component.action.gatekeeper.implementation`
- **SPI:** `GatekeeperInterface`
- **Features Absorbed:** OpenAI Codex `codex-execpolicy` `.rules` files (`prefix_rule`, `forbidden > prompt > allow`, inline `match`/`not_match` load-time unit tests) ([Codex Rules](https://www.google.com/search?q=https%3A%2F%2Flearn.chatgpt.com%2Fdocs%2Fagent-configuration%2Frules)).
- **Mechanics:**
  - Uses a safe restricted Python AST evaluator (zero imports, zero loops, zero attribute access—pure `prefix_rule(...)` declarations) so `.rules` files work in pure stdlib Python without a Rust Starlark binary.
  - Validates all `match` and `not_match` test cases at startup; fails closed (`E_AGENT_SCHEMA_VALIDATION_FAILURE`) if any rule's own unit tests fail.

#### Engine 18: `InteractiveTtyDispatcher`
- **Slot:** `component.action.confirmation_dispatcher.implementation`
- **SPI:** `ConfirmationDispatcherInterface` (`request_confirmation`)
- **Features Absorbed:** Claude Code / Antigravity inline syntax/unified diff preview, `y` approve / `n` reject / `a` always-allow-for-session / `f` reject-with-feedback.
- **Mechanics:**
  - For `edit_file`, `apply_patch`, and `write_file`, computes a unified diff via stdlib `difflib.unified_diff()` with ANSI red/green line coloring and prints it to `stderr` before prompting on `/dev/tty`.
  - For `bash` and `mcp`, prints the normalized command/arguments, risk level, and working directory.
  - Supports session-scoped "Always Allow" grants stored in memory (never mutating `config/config.json` without explicit save).

#### Engine 19: `HeadlessSoftDenyDispatcher`
- **Slot:** `component.action.confirmation_dispatcher.implementation`
- **SPI:** `ConfirmationDispatcherInterface`
- **Features Absorbed:** Antigravity CLI `-p` soft-denial behavior and Claude Code `--permission-prompts none`.
- **Mechanics:**
  - Immediately returns `CONFIRMATION_DECLINED` without blocking on stdin, writing a structured diagnostic to `stderr` naming the exact `action(target)` rule needed in `permissions.allow` to pre-authorize the call in CI.

#### Engine 20: `GuardianClassifierDispatcher`
- **Slot:** `component.action.confirmation_dispatcher.implementation`
- **SPI:** `ConfirmationDispatcherInterface`
- **Features Absorbed:** OpenAI Codex `approvals_reviewer = "auto_review"` (`guardian/review.rs`), Antigravity `auto` mode safety evaluator (Gemini Flash with low/medium thinking), Claude Code `auto` mode classifier.
- **Mechanics:**
  - Evaluates escalated `HIGH` actions using a fast, dedicated, tool-less Flash call returning strict JSON `{"decision": "approve" | "escalate" | "deny", "reason": "..."}`.
  - Auto-approves reversible workspace commands (unit tests, linters, formatters, `git status`/`diff`); escalates irreversible or out-of-workspace operations (`git push`, `rm -rf`, network egress) to `InteractiveTtyDispatcher` (or denies in headless mode).
  - Fails closed (`CONFIRMATION_DECLINED`) on classifier timeout or malformed JSON.

#### Engine 21: `BwrapContainmentEngine`, `ProxyBwrapContainmentEngine`, and `SeatbeltContainmentEngine`
- **Slot:** `component.action.containment.implementation`
- **SPI:** `ContainmentInterface` (`contain`)
- **Features Absorbed:** Anthropic `sandbox-runtime` (`srt`) Linux `bwrap` + pinned ancestors + `O_TMPFILE` profile passing + host HTTP/SOCKS5 DNS-rebinding-safe proxy; Codex `bwrap.rs` & `seatbelt.rs`; Antigravity OS-native terminal sandbox.
- **Mechanics:**
  - **`BwrapContainmentEngine` (Linux):** Implements `health_check()` running a 50ms probe `bwrap --ro-bind / / --unshare-pid -- /bin/true`. Wraps `ProcessRequest.command_text` with `--unshare-all` (or `--unshare-net` unless network is allowed), `--die-with-parent`, `--ro-bind /usr /usr`, `--ro-bind /lib /lib`, `--bind <workspace> <workspace>`, `--tmpfs /tmp`, and explicit `--ro-bind` / `--dev-bind /dev/null` overlays pinning `.git/hooks`, `.git/config`, `.env`, and `config/config.json` read-only. Scrubs sensitive environment variables identically to `DefaultProcessContainment`.
  - **`ProxyBwrapContainmentEngine` (Linux + Network Policy):** Spins up an in-process `asyncio` localhost HTTP `CONNECT` proxy enforcing `allowed_domains` and `denied_domains`, resolving DNS once and rejecting RFC1918/loopback/cloud-metadata IPs (`169.254.169.254`, `100.100.100.200`, `fc00::/7`) to prevent DNS-rebinding SSRF, then bridges the proxy into the network-isolated `bwrap` namespace via a Unix socket (`socat` or host loopback when `--share-net` is scoped).
  - **`SeatbeltContainmentEngine` (macOS):** Generates dynamic `(version 1) (deny default)` SBPL profiles invoked via `/usr/bin/sandbox-exec -p` with workspace RW grants and optional network proxy port binding.
  - **Termux Parity:** `DefaultProcessContainment` stays configured as the fallback engine so Android Termux runs without errors.

---

### 4.6 Tier 6: Event Loop & Orchestration Engines (`agent_core/engines/lib_bejson_modern_agent_event_loop_engines.py`)

#### Engine 22: `ParallelHookedOrchestrator`
- **Slot:** `component.event_loop.orchestrator.implementation`
- **SPI:** `OrchestratorInterface` + additive `steer_turn()`
- **Features Absorbed:** Parallel read-only tool batching (`asyncio.gather`), Claude/Codex/Antigravity `hooks.json` lifecycle engine (`SessionStart`, `PreToolUse`, `PostToolUse`, `PreCompact`, `Stop`), SHA-256 hook trust review, async hooks + 2,500-token output spill, automatic context compaction, and wiring vendored `lib/AI_Extensions` (`pre`/`post`/`render` stages).
- **Mechanics:**
  - **Safe Parallel Tool Batching:** Inspects `response.tool_calls` after `gatekeeper.assess()`. Contiguous batches of `SIDE_EFFECT_READ_ONLY` calls (`read_file`, `grep_search`, `glob_files`, `list_directory`, read-only `bash`) execute concurrently via `asyncio.gather()`, preserving deterministic result order in `messages`; any `SIDE_EFFECT_MUTATING` call acts as a serial barrier.
  - **Deterministic `hooks.json` Engine:** Loads `~/.gemini/config/hooks.json` and trusted `<workspace>/.agents/hooks.json`. Pipes JSON over `stdin` (`session_id`, `cwd`, `hook_event_name`, `tool_name`, `tool_input`, `permission_mode`) with 30s default timeout and full process-group kill on timeout.
    - Exit `2` or `{"permissionDecision": "deny"}` blocks `PreToolUse` and surfaces `stderr`/`reason` to the model.
    - `updatedInput` / `overwrite` performs a shallow merge on `tool_call.arguments` **before** `gatekeeper.authorize()` runs, guaranteeing rewritten arguments still undergo full path confinement and HMAC token signing.
    - `Stop` hooks returning `{"decision": "block"|"continue", "reason": "..."}` re-enter the turn loop up to `max_tool_iterations_per_turn`.
    - `"async": true` hooks run in a bounded `asyncio.Semaphore(8)` background pool, spilling output >2,500 tokens to session blobs.
    - **Trust Gate:** Computes SHA-256 of every workspace hook command; untrusted hashes pause for user approval (or skip in headless mode unless `--trust-hooks` is set).
  - **Vendored `lib/AI_Extensions` Activation:** Runs `AI_Extensions` `pre`, `post`, and `render` plugins (verifying SHA-256 manifest pins in `extension.105a.bejson`) at turn ingress, post-model response, and final output rendering.
  - **Auto-Compaction:** Checks cumulative `token_count_metric` after each turn; when exceeding `auto_compact_threshold_ratio` (default `0.80`), fires `PreCompact` hooks, generates a structured summary via `provider_transport`, and calls `session_manager.compact_session()`.

#### Engine 23: `SubagentWorkflowOrchestrator`
- **Slot:** `component.event_loop.orchestrator.implementation`
- **SPI:** `OrchestratorInterface`
- **Features Absorbed:** Claude Code `.claude/agents/*.md`, Codex `.codex/agents/*.toml` + `spawn_agent`/`wait_agent`/`close_agent` + `spawn_agents_on_csv`, Antigravity `invoke_subagent` / `send_message` / `manage_subagents` (max nesting depth 10, clean-slate context, `branch` git worktrees) + `/run-workflow` Python DSL (`phase`, `agent(schema=...)`, `parallel`, `pipeline`) + vendored `lib/Job` sequential job runner.
- **Mechanics:**
  - **Clean-Slate Child Sessions:** `spawn_agent(role, prompt, agent_type, workspace_mode="inherit"|"branch", max_turns=12)` opens an isolated child session in `MultiSessionManager` with zero parent chat history and a strict nesting depth ceiling (`max_subagent_depth = 10`).
  - **Cryptographic Capability Attenuation:** Mints a child HMAC capability token via `CapabilityTokenInterface.mint()` whose `allowed_tools`, `allowed_surfaces`, and `maximum_risk_level` are strictly a subset of the parent's grant (`E_AGENT_DELEGATION_ESCALATION = 562` if a subagent attempts privilege escalation).
  - **Built-In Agent Types:** Ships three built-in Format 105 / Markdown agent definitions: `explorer` (read-only tools only, skips `Persistent_Policy` overhead, fast Flash model), `planner` (read-only + plan output), and `worker` (full workspace tools + optional git worktree isolation).
  - **Vendored `lib/Job` & Dynamic Workflow Bridge:** Wires `lib/Job/lib_bejson_Job_job_runner.py` so the agent can create BEJSON 104a multi-task jobs and execute them sequentially one task at a time with context handoff, or execute bounded `parallel(items, fn)` / `pipeline(items, fn)` Python workflow coroutines with JSON-Schema-validated outputs.

#### Engine 24: `AppServerAcpOrchestrator`
- **Slot:** `component.event_loop.orchestrator.implementation` (or companion host runner `run_server.py`)
- **SPI:** `OrchestratorInterface`
- **Features Absorbed:** OpenAI Codex `codex app-server` bidirectional JSON-RPC 2.0 (`stdio`, Unix socket, WebSocket) and Google Antigravity `agy acp` (Agent Client Protocol v1 for Zed, JetBrains, VS Code, Android Studio).
- **Mechanics:**
  - Frames one JSON-RPC 2.0 object per line over `stdio` (or Unix domain socket / authenticated localhost WebSocket with `--ws-token-file` Bearer auth).
  - Exposes canonical lifecycle methods mapped directly onto `MultiSessionManager` and `OrchestratorInterface`:
    - `initialize` / `initialized` (negotiates capabilities and active engines)
    - `thread/start`, `thread/resume`, `thread/fork`, `thread/list`, `thread/compact/start`, `thread/revert`
    - `turn/start`, `turn/steer`, `turn/interrupt`
    - `engine/list`, `engine/switch`, `engine/health` (Modern Agent-native RPCs exposing live `ComponentRouter` control to external UIs!)
  - Streams `item/started`, `item/agentMessage/delta`, `item/commandExecution/requestApproval`, `item/completed`, and `turn/completed` notifications, allowing any IDE extension or Termux/Flask web frontend to drive Modern Agent over one unified wire contract.

---

## 5. Revised 74-Feature Multi-Engine Mapping & Difficulty Re-Scoring

Isolating new capabilities into drop-in engines under `agent_core/engines/` lowers implementation difficulty across **8 high-impact features** because engineers no longer need to untangle monolithic conditionals, cross-OS branches, or regression-prone refactors inside `Default*` classes.

| Domain | Part 1 Feature Count | Primary Swappable Engine(s) | `config.json` Slot(s) | SPI Change Required | Difficulty Shifts Unlocked by Multi-Engine Design |
| :--- | :---: | :--- | :--- | :--- | :--- |
| **1. Core Loop & Transport** | 9 | `StreamingCachedAICoreTransport`, `RoleSplitOrchestratorTransport`, `MultiProviderRestTransport`, `InteractionsApiTransport` | `provider.provider_transport` | Additive (`stream_complete`) | Planner/Executor split **2 -> 1**; Multi-provider routing **3 -> 2** (isolated per-protocol classes) |
| **2. Built-In Tool Suite** | 11 | `ExtendedToolExecutor`, `BackgroundTaskProcessSupervisor`, `PtySessionProcessSupervisor` | `action.tool_executor`, `process.process_supervisor` | None | Zero risk to 4-tool baseline; `ExtendedToolExecutor` deploys and tests in isolation |
| **3. Context, Rules & Memory** | 6 | `ContextRulesBubbleBuilder`, `MemoryIndexShardStore` | `provider.context_builder`, `storage.shard_store` | None | `AGENTS.md`, frontmatter rules, and `MEMORY.md` toggle cleanly via config gate |
| **4. Config & Policy Engines** | 9 | `PolicyRuleGatekeeper`, `StarlarkPolicyGatekeeper`, `InteractiveTtyDispatcher`, `HeadlessSoftDenyDispatcher`, `GuardianClassifierDispatcher` | `action.gatekeeper`, `action.confirmation_dispatcher` | None | Guardian auto-review **3 -> 2**; Starlark policy **4 -> 3** (optional engine, zero core bloat) |
| **5. OS Sandboxing & Hardening** | 7 | `HardenedProcessSupervisor`, `BwrapContainmentEngine`, `ProxyBwrapContainmentEngine`, `SeatbeltContainmentEngine` | `process.process_supervisor`, `action.containment` | None | Linux `bwrap` **3 -> 2**; Host proxy **4 -> 3** (Termux keeps `DefaultProcessContainment` via fallback chain) |
| **6. Lifecycle Hooks** | 5 | `ParallelHookedOrchestrator` (+ `HookedToolExecutor` wrapper) | `event_loop.orchestrator`, `action.tool_executor.wrappers` | None | Decorator chaining isolates hook execution from tool implementation |
| **7. Extensibility (MCP, Skills, Plugins)** | 7 | `McpAugmentedToolExecutor`, `ContextRulesBubbleBuilder` | `action.tool_executor.wrappers`, `provider.context_builder` | None | MCP client + lazy cache **3 -> 2** (wraps any `ToolExecutorInterface` behind `GatekeeperInterface`) |
| **8. Subagents & Orchestration** | 6 | `SubagentWorkflowOrchestrator`, `WorktreeSessionManager` | `event_loop.orchestrator`, `session.session_manager` | None | Reuses `CapabilityTokenInterface` attenuation + `lib/Job` without touching `DefaultOrchestrator` |
| **9. Headless, Sessions & IPC** | 7 | `ResumableCompactingSessionManager`, `AppServerAcpOrchestrator` | `session.session_manager`, `event_loop.orchestrator` | Additive (`hydrate_messages`, `compact_session`, `steer_turn`) | Headless CI profile swaps `HeadlessSoftDenyDispatcher` cleanly without CLI-flag sprawl |
| **10. Interactive TUI & Observability** | 7 | `run_agent.py` slash router + `lib_bejson_modern_agent_logging` | CLI layer + `storage` | None | Statusline/title scripts and slash commands query `ComponentRouter` directly |

### Revised Top 12 Multi-Engine Quick Wins (Maximum ROI)

1. **`ExtendedToolExecutor`** (`edit_file`, `grep_search`, `glob_files`, bounded `read_file`, `apply_patch`, `update_steps`) — **Impact 5 / Difficulty 1**, zero SPI change.
2. **`ResumableCompactingSessionManager`** (`--resume`, `--continue`, `/fork`, `/rewind`, `/compact`) — **Impact 5 / Difficulty 1**, tiny additive SPI.
3. **`run_agent.py` Structured Headless CLI** (`--output-format json|stream-json`, `--json-schema`, `--profile`, `--engine`) — **Impact 5 / Difficulty 1**, zero SPI change.
4. **`ContextRulesBubbleBuilder`** (`AGENTS.md`/`CLAUDE.md` root walk, glob frontmatter rules, 24 KB/20K-token demotion, `SKILL.md` progressive disclosure) — **Impact 5 / Difficulty 1–2**, zero SPI change.
5. **`PolicyRuleGatekeeper`** (`Deny > Ask > Allow`, execution modes `plan`/`accept-edits`/`auto`/`dontAsk`, hardened shell substitution parser) — **Impact 5 / Difficulty 2**, zero SPI change.
6. **`InteractiveTtyDispatcher` & `HeadlessSoftDenyDispatcher`** (inline unified diff approval + CI soft-deny) — **Impact 5 / Difficulty 1–2**, zero SPI change.
7. **`StreamingCachedAICoreTransport`** (live SSE token/thought deltas, 3-layer static prefix pinning, 503 recovery) — **Impact 5 / Difficulty 2**, additive `stream_complete()`.
8. **`ParallelHookedOrchestrator`** (`asyncio.gather` read-only tool batches, `hooks.json` with SHA-256 trust review, `lib/AI_Extensions` wiring) — **Impact 5 / Difficulty 2**, zero SPI change.
9. **`HardenedProcessSupervisor`** (`RLIMIT_CORE=0`, `PR_SET_DUMPABLE=0`, UNC path block, 30 KB/10 KB blob spill) — **Impact 4 / Difficulty 1**, zero SPI change.
10. **`BwrapContainmentEngine`** (real Linux `bwrap` namespace wrapping with automatic Termux fallback via `health_check()`) — **Impact 5 / Difficulty 2** (downgraded from 3), zero SPI change.
11. **`McpAugmentedToolExecutor`** (decorator `stdio`/`streamable_http` MCP client + disk-cached lazy `call_mcp_tool`) — **Impact 5 / Difficulty 2** (downgraded from 3), zero SPI change.
12. **`SubagentWorkflowOrchestrator` + `WorktreeSessionManager`** (`spawn_agent` with attenuated HMAC tokens, `explorer`/`planner`/`worker`, git worktrees, `lib/Job`) — **Impact 5 / Difficulty 2**, zero SPI change.

---

## 6. Canonical BEJSON 104a Multi-Engine Configuration Blueprints

### 6.1 `config/config.json` Multi-Engine Extension Rows

Append these categorized rows to `config/config.json` (preserving BEJSON 104a `["setting_name", value, "description"]` tuple format and existing discriminators):

```json
[
  "engine.active_profile",
  "interactive_dev",
  "Active multi-engine profile overlay loaded from config/profiles/<name>.104a.bejson."
],
[
  "gate.engine.turn_boundary_switching_enabled",
  true,
  "Allow ComponentRouter.reset() and EngineSwitchCoordinator swaps while session is IDLE."
],
[
  "gate.engine.health_fallback_enabled",
  true,
  "Automatically cascade through component.<subsys>.<comp>.fallbacks on health_check() failure."
],
[
  "component.action.tool_executor.implementation",
  "agent_core.engines.lib_bejson_modern_agent_tool_engines.ExtendedToolExecutor",
  "Primary Tier 5 tool executor engine."
],
[
  "component.action.tool_executor.wrappers",
  [
    "agent_core.engines.lib_bejson_modern_agent_mcp_engines.McpAugmentedToolExecutor"
  ],
  "Ordered decorator engines wrapping action.tool_executor."
],
[
  "component.action.tool_executor.fallbacks",
  [
    "agent_core.engines.lib_bejson_modern_agent_action_components.DefaultActionExecutor"
  ],
  "Fallback tool executor if primary engine fails health_check()."
],
[
  "component.action.gatekeeper.implementation",
  "agent_core.engines.lib_bejson_modern_agent_policy_engines.PolicyRuleGatekeeper",
  "Declarative Deny>Ask>Allow and execution-mode gatekeeper engine."
],
[
  "component.action.confirmation_dispatcher.implementation",
  "agent_core.engines.lib_bejson_modern_agent_policy_engines.InteractiveTtyDispatcher",
  "Interactive TTY diff confirmation engine (swap to HeadlessSoftDenyDispatcher in CI)."
],
[
  "component.action.containment.implementation",
  "agent_core.engines.lib_bejson_modern_agent_containment_engines.BwrapContainmentEngine",
  "Linux bwrap namespace containment engine."
],
[
  "component.action.containment.fallbacks",
  [
    "agent_core.engines.lib_bejson_modern_agent_action_components.DefaultProcessContainment"
  ],
  "Termux/POSIX fallback containment engine when bwrap is unavailable."
],
[
  "component.provider.provider_transport.implementation",
  "agent_core.engines.lib_bejson_modern_agent_provider_engines.StreamingCachedAICoreTransport",
  "Streaming SSE and prefix-cache-pinned AI_Core transport engine."
],
[
  "component.session.session_manager.implementation",
  "agent_core.engines.lib_bejson_modern_agent_session_engines.ResumableCompactingSessionManager",
  "Session engine supporting --resume, /fork, /rewind, and /compact."
],
[
  "component.event_loop.orchestrator.implementation",
  "agent_core.engines.lib_bejson_modern_agent_event_loop_engines.ParallelHookedOrchestrator",
  "Event loop engine with parallel read-tool batching, hooks.json, and auto-compaction."
],
[
  "action_execution_mode",
  "accept-edits",
  "PolicyRuleGatekeeper mode: default | accept-edits | plan | auto | dontAsk."
],
[
  "auto_compact_threshold_ratio",
  0.8,
  "Trigger auto-compaction when session tokens reach this fraction of context window."
],
[
  "hooks_trust_ledger_path",
  "config/hooks_trust.104a.bejson",
  "SHA-256 trust ledger for workspace hooks.json commands."
],
[
  "mcp_lazy_loading_enabled",
  true,
  "Cache MCP tool schemas to disk and expose call_mcp_tool meta-tool by default."
],
[
  "subagent_max_nesting_depth",
  10,
  "Hard recursion cap for nested spawn_agent calls."
]
```

### 6.2 Unified `hooks.json` Schema (Claude / Codex / Antigravity Compatible)

Stored at `~/.gemini/config/hooks.json` (global) or `<workspace>/.agents/hooks.json` (project, SHA-256 trust-gated):

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "bash|edit_file|apply_patch",
        "hooks": [
          {
            "type": "command",
            "command": "python3 .agents/hooks/policy_guard.py",
            "timeout": 15,
            "async": false
          }
        ]
      }
    ],
    "PostToolUse": [
      {
        "matcher": "edit_file|apply_patch|write_file",
        "hooks": [
          {
            "type": "command",
            "command": "python3 .agents/hooks/syntax_check.py",
            "timeout": 30,
            "async": true,
            "additionalContextLimit": 2500
          }
        ]
      }
    ],
    "Stop": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "python3 .agents/hooks/verify_tests.py",
            "timeout": 60
          }
        ]
      }
    ]
  }
}
```

### 6.3 Unified `mcp_config.json` Schema

Stored at `~/.gemini/config/mcp_config.json` (global) or `<workspace>/.agents/mcp_config.json` (trusted projects only):

```json
{
  "mcpServers": {
    "local_git": {
      "command": "python3",
      "args": ["-m", "mcp_server_git", "--repository", "${MODERN_AGENT_WORKSPACE}"],
      "env": {},
      "eager": false,
      "required": false,
      "timeoutSeconds": 60
    },
    "docs_remote": {
      "type": "streamable-http",
      "serverUrl": "https://docs.example.com/mcp",
      "headers": {
        "Authorization": "Bearer ${DOCS_MCP_TOKEN}"
      },
      "eager": false,
      "required": false,
      "disabledTools": ["delete_document"]
    }
  }
}
```

---

## 7. CLI Surface Expansion (`run_agent.py`) for Engine Switching & Parity

Extend `run_agent.py` with minimal, deterministic CLI flags and interactive slash commands that expose Modern Agent's multi-engine architecture directly to users and CI pipelines.

### 7.1 New Startup Flags

| Flag | Parameter | Behavior |
| :--- | :--- | :--- |
| `--profile <name>` | `NAME` | Loads `config/profiles/<name>.104a.bejson` overlay before composing stacks. |
| `--engine <slot=Class>` | `SPEC` | Repeatable one-shot override (e.g., `--engine action.containment=DefaultProcessContainment`); validated against `component_import_allow_prefixes`. |
| `--list-engines` | *None* | Prints every subsystem slot, active implementation, configured wrappers, fallback chain, and live `health_check()` status. |
| `--mode <mode>` | `MODE` | Sets `PolicyRuleGatekeeper` mode (`default`, `accept-edits`, `plan`, `auto`, `dontAsk`) for the session. |
| `--resume <uuid>` / `-r` | `UUID` | Resumes an existing session via `SessionManagerInterface.hydrate_messages()`. |
| `--continue` / `-c` | *None* | Resumes the most recently updated session in `session_registry.105.bejson` for the current workspace. |
| `--worktree` | *None* | Activates `WorktreeSessionManager` isolation for the session. |
| `--output-format <fmt>` | `text\|json\|stream-json` | Emits final JSON envelope (`session_id`, `status`, `response`, `structured_output`, `usage`) or NDJSON events on `stdout`; routes all logs to `stderr`. |
| `--input-format <fmt>` | `text\|stream-json` | Keeps one warm `run_agent.py` process alive reading NDJSON `{"event": "user", "message": {"content": "..."}}` turns from `stdin`. |
| `--json-schema <spec>` | `JSON\|PATH` | Validates final model output against JSON Schema and populates `structured_output` in `json`/`stream-json` mode. |
| `--bare` | *None* | Skips auto-discovery of `AGENTS.md`, `SKILL.md`, `hooks.json`, `mcp_config.json`, and `MEMORY.md` for deterministic CI runs. |

### 7.2 Interactive Slash Command Router (`agent_core/cli/lib_bejson_modern_agent_slash_commands.py`)

Intercept `/`-prefixed inputs in `run_agent.py` before dispatching to `orchestrator.run_turn()`:

| Slash Command | Multi-Engine / Runtime Action |
| :--- | :--- |
| `/engines` | Displays active engine per slot, health status, and wrapper chains. |
| `/engine swap <slot> <Class>` | Calls `EngineSwitchCoordinator.swap()` at the current idle turn boundary (`E573` on failure, keeping old engine live). |
| `/profile <name>` | Hot-swaps multiple engine slots atomically to match a named profile overlay. |
| `/mode [default\|accept-edits\|plan\|auto\|dontAsk]` | Inspects or updates `PolicyRuleGatekeeper` execution mode mid-session. |
| `/model [planner\|executor] <alias>` | Switches active model or updates `RoleSplitOrchestratorTransport` planner/executor roles. |
| `/compact [focus]` | Triggers `PreCompact` hooks and calls `session_manager.compact_session()`. |
| `/fork` / `/rewind <turn_id>` | Clones session with zero-copy blobs or rolls back subject to `is_revert_locked()`. |
| `/diff` | Runs confined `git diff` in the active workspace and prints unified diff output. |
| `/context` | Displays Context Bubble allotment byte/token usage, loaded `AGENTS.md`/rules, and auto-compact headroom. |
| `/hooks` / `/skills` / `/mcp` / `/tasks` | Lists loaded hooks (with SHA-256 trust state), discovered `SKILL.md` skills, connected MCP servers, and background process tasks. |
| `/learn <note>` | Proposes a persistent entry for `MEMORY.md` / `.agents/rules/` and writes upon confirmation. |

---

## 8. Multi-Engine Verification, Contract Testing & 4-Wave Rollout Plan

### 8.1 Parameterized SPI Contract Parity Suite (`dev/tests/test_engine_contract_parity.py`)

Because every new engine implements an existing SPI interface, write a single parameterized `unittest` contract suite that runs identically against **both** the `Default*` engine and every new sibling engine:

1. **Gatekeeper Parity Contract (`DefaultActionGatekeeper`, `PolicyRuleGatekeeper`, `StarlarkPolicyGatekeeper`):**
   - Path traversal (`../outside`), symlink escape, and UNC paths must raise `E_AGENT_PATH_CONFINEMENT_VIOLATION (567)`.
   - Executing without a valid `AuthorizationDecision` or replaying a consumed decision must raise `E_AGENT_GATE_BYPASS (563)`.
   - Exceeding an attenuated HMAC capability token's `allowed_tools`, `allowed_surfaces`, or `maximum_risk_level` must raise `E_AGENT_DELEGATION_ESCALATION (562)`.
   - Command substitution (`git status $(id)`), backticks, and `find . -exec` must never auto-approve as `READ_ONLY`.
2. **Tool Executor Parity Contract (`DefaultActionExecutor`, `ExtendedToolExecutor`, `McpAugmentedToolExecutor`):**
   - Rejects unconsumed/invalid Gatekeeper decisions (`E_AGENT_GATE_BYPASS = 563`).
   - Rejects unknown tool names (`E_AGENT_UNKNOWN_TOOL = 568`).
   - Verifies `edit_file` fails closed on non-unique matches and `apply_patch` rolls back cleanly if any hunk fails validation.
3. **Containment Parity Contract (`DefaultProcessContainment`, `BwrapContainmentEngine`, `ProxyBwrapContainmentEngine`):**
   - Strips `GEMINI_KEY_1`, `API_KEY`, `SECRET`, `TOKEN`, and `DEFINITIONS_FILE` from child environments while preserving `SAFE_ENV_ALLOWLIST`.
   - Verifies `health_check()` triggers clean fallback to `DefaultProcessContainment` when `bwrap` is mocked unavailable, and raises `E_AGENT_NO_HEALTHY_ENGINE (574)` when all fallbacks fail.
4. **Engine Switching & Reset Contract (`test_engine_switching.py`):**
   - Proves `EngineSwitchCoordinator.swap()` succeeds cleanly while `AGENT_STATE_IDLE` and preserves session turn history and open shard handles.
   - Proves mid-turn swap attempts fail closed with `E_AGENT_TURN_IN_PROGRESS (558)` / `E_AGENT_ENGINE_SWITCH_FAILED (573)`.
   - Proves a failing `health_check()` on a candidate engine leaves the previously active engine intact and callable.

### 8.2 Phased 4-Wave Multi-Engine Rollout Schedule

| Wave | Engines & Modules Delivered | Target Tests Added | Baseline Risk |
| :--- | :--- | :--- | :--- |
| **Wave 1: Core Ergonomics & Engine Switcher** | `EngineSwitchCoordinator` + decorator `wrappers` in `ComponentRouter`; additive SPI defaults; `ExtendedToolExecutor`; `ResumableCompactingSessionManager`; `HardenedProcessSupervisor`; `run_agent.py` (`--resume`, `--continue`, `--output-format json|stream-json`, `--json-schema`, `--profile`, `--list-engines`). | `test_phase14_engine_switching.py`, `test_phase15_extended_tools.py`, `test_phase16_session_resume_compact.py` | **Zero** (`Default*` untouched) |
| **Wave 2: Policy, Modes, Streaming & Rules** | `PolicyRuleGatekeeper`; `InteractiveTtyDispatcher`; `HeadlessSoftDenyDispatcher`; `StreamingCachedAICoreTransport`; `ContextRulesBubbleBuilder` (`AGENTS.md`, frontmatter rules, `SKILL.md`); slash command router (`/mode`, `/engines`, `/diff`, `/compact`, `/context`). | `test_phase17_policy_modes.py`, `test_phase18_streaming_cache.py`, `test_phase19_rules_skills.py` | **Zero** (`Default*` untouched) |
| **Wave 3: Isolation, Hooks, MCP & Memory** | `BwrapContainmentEngine` (with Termux fallback); `ParallelHookedOrchestrator` (`asyncio.gather`, `hooks.json` + SHA-256 trust, `lib/AI_Extensions` wiring); `McpAugmentedToolExecutor` (lazy disk cache + `call_mcp_tool`); `MemoryIndexShardStore` (`MEMORY.md` + `/learn`). | `test_phase20_bwrap_containment.py`, `test_phase21_hooks_extensions.py`, `test_phase22_mcp_lazy.py` | **Zero** (`Default*` untouched) |
| **Wave 4: Multi-Agent, Multi-Provider & IPC** | `SubagentWorkflowOrchestrator` + `WorktreeSessionManager` (`lib/Job` + attenuated HMAC tokens); `RoleSplitOrchestratorTransport`; `GuardianClassifierDispatcher`; `MultiProviderRestTransport`; `InteractionsApiTransport`; `AppServerAcpOrchestrator`. | `test_phase23_subagents_worktrees.py`, `test_phase24_multi_provider.py`, `test_phase25_app_server_acp.py` | **Zero** (`Default*` untouched) |

### 8.3 Packaging & Version Hygiene Checklist

Before cutting the first multi-engine release (`V10108-PKG112+`):
1. Synchronize `PROJECT_VERSION` / `PACKAGE_VERSION` across `bejson_project.json`, `run_agent.py`, `README.md`, and `FEATURE_MAP.md` (closing the version-drift gap noted in `FEATURE_MAP.md` Section 3).
2. Register every new config key and discriminator in `agent_core/lib_bejson_modern_agent_constants.py` and verify `python3 run_agent.py --validate-config` exits `0`.
3. Run the complete baseline plus new contract suites (`python3 -m unittest discover -s dev/tests -v`) under both `--profile default` and `--profile interactive_dev` / `--profile headless_ci`.

---

## 9. References & Grounded Specifications

1. Modern Agent Codebase (`Modern_Agent.zip`, `V10107-PKG110`: `agent_core/spi/lib_bejson_modern_agent_interfaces.py`, `agent_core/registry/lib_bejson_modern_agent_component_router.py`, `agent_core/registry/*_composer.py`, `agent_core/lib_bejson_modern_agent_errors.py`, `config/config.json`, `FEATURE_MAP.md`, `README.md`).
2. Anthropic Claude Code Documentation: [Hooks](https://www.google.com/search?q=https%3A%2F%2Fcode.claude.com%2Fdocs%2Fen%2Fhooks), [MCP](https://www.google.com/search?q=https%3A%2F%2Fcode.claude.com%2Fdocs%2Fen%2Fmcp), [Skills](https://www.google.com/search?q=https%3A%2F%2Fcode.claude.com%2Fdocs%2Fen%2Fskills), [Subagents](https://www.google.com/search?q=https%3A%2F%2Fcode.claude.com%2Fdocs%2Fen%2Fsub-agents), [Headless Mode](https://www.google.com/search?q=https%3A%2F%2Fcode.claude.com%2Fdocs%2Fen%2Fheadless), [Sandbox Runtime (srt)](https://www.google.com/search?q=https%3A%2F%2Fgithub.com%2Fanthropics%2Fsandbox-runtime), [Claude Agent SDK (Python)](https://www.google.com/search?q=https%3A%2F%2Fgithub.com%2Fanthropics%2Fclaude-agent-sdk-python).
3. OpenAI Codex Documentation: [Configuration Reference](https://www.google.com/search?q=https%3A%2F%2Flearn.chatgpt.com%2Fdocs%2Fconfig-file%2Fconfig-reference), [Execpolicy Rules](https://www.google.com/search?q=https%3A%2F%2Flearn.chatgpt.com%2Fdocs%2Fagent-configuration%2Frules), [Hooks](https://www.google.com/search?q=https%3A%2F%2Flearn.chatgpt.com%2Fdocs%2Fhooks), [Subagents](https://www.google.com/search?q=https%3A%2F%2Flearn.chatgpt.com%2Fdocs%2Fagent-configuration%2Fsubagents), [App Server](https://www.google.com/search?q=https%3A%2F%2Flearn.chatgpt.com%2Fdocs%2Fapp-server), [Codex SDK](https://www.google.com/search?q=https%3A%2F%2Flearn.chatgpt.com%2Fdocs%2Fcodex-sdk), [Non-Interactive Mode](https://www.google.com/search?q=https%3A%2F%2Flearn.chatgpt.com%2Fdocs%2Fnon-interactive-mode).
4. Google Antigravity CLI Documentation: [CLI Reference](https://www.google.com/search?q=https%3A%2F%2Fantigravity.google%2Fdocs%2Fcli%2Freference%2F), [Execution Modes](https://www.google.com/search?q=https%3A%2F%2Fantigravity.google%2Fdocs%2Fcli%2Fmodes%2F), [Permissions](https://www.google.com/search?q=https%3A%2F%2Fantigravity.google%2Fdocs%2Fpermissions%2F), [Terminal Sandbox](https://www.google.com/search?q=https%3A%2F%2Fantigravity.google%2Fdocs%2Fsandbox%2F), [Hooks](https://www.google.com/search?q=https%3A%2F%2Fantigravity.google%2Fdocs%2Fhooks%2F), [MCP](https://www.google.com/search?q=https%3A%2F%2Fantigravity.google%2Fdocs%2Fmcp%2F), [Headless Mode](https://www.google.com/search?q=https%3A%2F%2Fantigravity.google%2Fdocs%2Fcli%2Fheadless%2F), [ACP Server](https://www.google.com/search?q=https%3A%2F%2Fantigravity.google%2Fdocs%2Fide%2Fextensions%2Facp%2F), [Dynamic Workflows](https://www.google.com/search?q=https%3A%2F%2Fantigravity.google%2Fdocs%2Fdynamic-workflows%2F), [Antigravity Python SDK](https://www.google.com/search?q=https%3A%2F%2Fgithub.com%2Fgoogle-antigravity%2Fantigravity-sdk-python).
