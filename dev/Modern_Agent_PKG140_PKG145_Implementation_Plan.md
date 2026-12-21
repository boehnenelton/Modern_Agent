# Modern_Agent PKG140 to PKG145 Engineering Implementation Plan (Rev 2 - Claude Code + Gemini CLI Synthesis)
- **Domains**: `[global, document, python, data_bejson, libraries_105]`

**Baseline:** `Modern_Agent_Design` `V10110-PKG139` (`15,686` runtime LOC across `127` `agent_core/` files + `run_agent.py`, `280/280` unit tests passing under `-W error::ResourceWarning`, `34` built-in tools, `27` slash commands, `46` cataloged engines, `8/9` active Tier 7 HUD slots)  
**Target State:** `V10110-PKG145` (`~17,840` runtime LOC, `334/334` unit tests passing, `9/9` active HUD slots, zero external runtime dependencies)  
**Date:** 2026-12-20  
**Revision Note:** Revised after side-by-side synthesis of **Claude Code (2026)** and **Gemini CLI (2026)** to combine Claude Code's endurance/parallelism patterns with Gemini CLI's auditability, loop detection, approval modes, hard subagent recursion blocking, and headless CI/CD ergonomics.

---

## What Changed in Rev 2 (Seven Upgrades From Gemini CLI vs. Claude Code)

1. **Three-Mode Approval Policy (`default` / `auto_edit` / `plan`) + `config/policy.105a.bejson` (`PKG140`):** Upgrades Plan Mode into Gemini CLI's clean 3-mode `ApprovalMode` plus workspace/subagent declarative allow/deny rules (including tool wildcards), avoiding opaque ML classifiers while eliminating approval fatigue on safe workspace file edits.
2. **Concurrent Read-Only Batching + Sequential Mutating Execution (`PKG140` + `PKG143`):** Fixes Gemini CLI's sequential-read bottleneck without sacrificing safety - once `ToolDeclaration.is_read_only` exists, consecutive `is_read_only=True` tool calls execute concurrently via `asyncio.gather()`, while all mutating calls remain strictly sequential through `DefaultGatekeeper`.
3. **Dedicated `LoopDetector` Circuit Breaker (`PKG143`):** Borrows Gemini CLI's `LoopDetectionService` to detect identical `(tool_name, canonical_args)` hashes or oscillating `A -> B -> A -> B` retry cycles and halt runaway loops early before burning all turn iterations.
4. **Expanded 8-Event Lifecycle Hooks (`BeforeAgent` / `AfterAgent`) (`PKG142`):** Adds Gemini CLI's turn-level `BeforeAgent` and `AfterAgent` hooks alongside `PreToolUse` / `PostToolUse` / `PreCompact` / `SessionStart` / `SessionEnd` / `OnStop` for deterministic loop-entry/exit gating.
5. **First-Class Headless Mode (`-p` / `--output-format json|bejson` / `--max-turns N`) (`PKG143`):** Matches both Claude Code (`-p`) and Gemini CLI (`-p --output-format json`) by exposing `run_turn_stream()` directly through `run_agent.py` for Termux scripting and CI/CD pipelines.
6. **Hard Recursion Blocking & Declarative Subagent Profiles (`PKG145`):** Adopts Gemini CLI's hard recursion guard (`subagent_depth >= 1` cannot spawn subagents) and declarative specialist profiles (`config/subagents.105a.bejson`, invocable as tools or via `@subagent_name`).
7. **Built-In Dual-Model Role Routing via `AI_Core` (`PKG145`):** Implements the 2026 Dual-Agent Playbook natively inside one CLI by mapping `plan_model` (wide-context fast discovery), `exec_model` (precision multi-file edits), `subagent_model` (cheap parallel research), and `grader_model` (clean-context verification) in `config/config.json`.

---

## Executive Summary & Target Metrics

- **Releases:** 6 sequential solid-integer packages (`PKG140` through `PKG145`)
- **Projected Net LOC:** `~2,150` LOC total (full runtime stays under `17,850` LOC - still ~29x leaner than Claude Code's `~512,000` LOC)
- **Test Coverage:** `+54` new unit and fault-injection tests (`280 -> 334` tests under `PYTHONDONTWRITEBYTECODE=1 python3 -W error::ResourceWarning`)
- **HUD Completion:** Promotes `slot.subagents` from `STGD` to `ACTV` (`9/9` active slots in `PKG145`)

---

## Phase-by-Phase Engineering Specifications

### PKG140 - Three-Mode Approval Policy (`/plan`, `auto_edit`, `default`), `policy.105a.bejson` & Default-Mutating Tool Flag
- **Estimated Scope:** `~240` LOC | `+8` tests (`280 -> 288`) | **Depends on:** `PKG139` baseline
- **Core Changes:**
  1. Add `is_read_only: bool = False` to `ToolDeclaration` in `agent_core/spi/lib_bejson_modern_agent_interfaces.py` so every tool defaults to mutating unless explicitly audited and whitelisted in `agent_core/action/lib_bejson_modern_agent_tool_schemas.py`.
  2. Add `set_approval_mode(mode: str, plan_file_relpath: str = "dev/active_plan.md")` to `DefaultGatekeeper` supporting three explicit modes:
     - `default`: prompts on mutating tools per configured risk threshold (existing behavior).
     - `auto_edit`: auto-approves workspace-confined `write_file`/`edit_file`/`append_file` mutations while still prompting on `bash`, `delete_file`, `move_file`, and high-risk operations.
     - `plan`: denies every tool with `is_read_only=False` except `write_file`/`edit_file` targeting the exact normalized `plan_file_relpath` (blocking symlink or traversal escapes), and restricts `bash` strictly to read-only inspection commands.
  3. Add optional `config/policy.105a.bejson` loaded fail-closed by `DefaultGatekeeper` for workspace-scoped and subagent-scoped allow/deny rules (including tool wildcards like `bejson_*`).
  4. Add `/plan [on|off|show|approve]` and `/mode [default|auto_edit|plan]` in `agent_core/hud/lib_bejson_modern_agent_slash_commands.py`. Running `/plan approve` transitions out of `plan` mode and injects the approved `dev/active_plan.md` into the next turn context.

### PKG141 - Five-Stage Pre-Call Compaction & Microcompact Blob Spill
- **Estimated Scope:** `~280` LOC | `+8` tests (`288 -> 296`) | **Depends on:** `PKG140`
- **Core Changes:**
  1. Create `agent_core/event_loop/lib_bejson_modern_agent_compactor.py` exposing `ContextCompactor.compact_messages(messages, token_budget, blob_dir)`.
  2. Wire `ContextCompactor` into `MultiSessionOrchestrator._execute_turn_lifecycle()` immediately before every provider call, executing five deterministic stages:
     - **Stage 1 (Budget Guard):** Estimate active prompt tokens (`chars // 4`) against `context_token_budget` in `config/config.json` (respecting wide-context models like Gemini 1M vs. tighter tiers).
     - **Stage 2 (Microcompact):** Any single tool output exceeding `4,096` chars and older than 2 turns is atomically spilled to `data/blobs/<sha256>.txt` via `atomic_replace_file_content()` and replaced inline with a 600-char head/tail preview plus exact blob path pointer.
     - **Stage 3 (Snip):** At `> 65%` budget utilization, drop superseded duplicate read-only outputs for the same file path.
     - **Stage 4 (Context Collapse):** At `> 78%` utilization, fold completed tool loops older than 4 turns into 1-line deterministic digests while keeping the last 4 turns verbatim.
     - **Stage 5 (Auto-Compact):** At `> 88%` utilization, invoke the existing PKG137 summarizer automatically while preserving active `checklist` state, modified file paths, and unresolved errors.

### PKG142 - Declarative BEJSON `105a` Lifecycle Hooks (8 Events)
- **Estimated Scope:** `~290` LOC | `+9` tests (`296 -> 305`) | **Depends on:** `PKG141`
- **Core Changes:**
  1. Create `config/hooks.105a.bejson` (strict Format `105a`, validated fail-closed via `core_validate()`) and `agent_core/action/lib_bejson_modern_agent_hook_runner.py`.
  2. Support eight lifecycle events: `BeforeAgent`, `AfterAgent`, `PreToolUse`, `PostToolUse`, `PreCompact`, `SessionStart`, `SessionEnd`, and `OnStop`.
  3. Execute all hook commands through `PosixProcessSupervisor` so hooks inherit finite timeouts (`default 15.0s`, `max 60.0s`), `DANGEROUS_EXECUTION_ENV_VARS` scrubbing, Termux Bionic guards, and guaranteed process-group reaping.
  4. When a `PostToolUse` hook (e.g., `verify_python_syntax` or targeted `unittest` after `write_file`/`edit_file`) exits non-zero, append its bounded output (capped at `2,048` chars) directly onto the tool result returned to the model so it self-corrects on the next iteration.
  5. When a `PreToolUse` or `BeforeAgent` hook with `block_on_nonzero=true` exits non-zero, veto execution and return the hook's reason string.

### PKG143 - Async-Generator Stream, Concurrent Read Batching, `LoopDetector`, `/goal` & Headless CLI
- **Estimated Scope:** `~380` LOC | `+10` tests (`305 -> 315`) | **Depends on:** `PKG142`
- **Core Changes:**
  1. Refactor `MultiSessionOrchestrator._execute_turn_lifecycle()` in `agent_core/event_loop/lib_bejson_modern_agent_event_loop.py` to back a `run_turn_stream()` async generator yielding typed `TurnStepEvent` records while keeping `run_turn()` as a 100% backwards-compatible consumer.
  2. **Hybrid Tool Scheduling:** When a model emits multiple tool calls in one turn, execute contiguous `is_read_only=True` calls concurrently via `asyncio.gather()`, while executing every `is_read_only=False` call strictly sequentially through `DefaultGatekeeper`.
  3. **Dedicated `LoopDetector`:** Track rolling SHA-256 hashes of `(tool_name, canonical_args)` and error signatures within a turn; if an identical call repeats 3 times or oscillates `A -> B -> A -> B`, halt early with a structured loop-break diagnostic instead of burning all remaining iterations.
  4. **Goal Loops & Grader:** Add `/goal <shell_command> [--max-retries N] [--grade]` (default `N=5`, hard ceiling `10`). On text-only reply, execute the verifier command via `PosixProcessSupervisor`; inject non-zero failures into the next turn until exit code `0` or ceiling. Optional `--grade` runs a clean-context verification pass via `AI_Core`.
  5. **Headless Mode (`run_agent.py`):** Add `-p "<prompt>"`, `--output-format [text|json|bejson]`, and `--max-turns N` consuming `run_turn_stream()` directly for CI/CD and shell scripting.

### PKG144 - Three-Tier Skeptical Memory & Idle Consolidation
- **Estimated Scope:** `~360` LOC | `+8` tests (`315 -> 323`) | **Depends on:** `PKG143`
- **Core Changes:**
  1. Create `agent_core/session/lib_bejson_modern_agent_memory_store.py` implementing `ThreeTierMemoryStore`:
     - **Tier 1:** Compact pointer index `data/memory_index.105a.bejson` (`pointer_summary` capped at `150` chars), always injected into system context.
     - **Tier 2:** On-demand topic files confined strictly to `data/memory/`.
     - **Tier 3:** Raw MFDB `105` turn shards accessed strictly via `search_text` / `/grep` (never reloaded in full).
  2. Enforce **Strict Write Discipline**: Tier 1 index rows are updated atomically only after the referenced Tier 2 file write succeeds and passes SHA-256 verification.
  3. Inject a skeptical-memory preamble instructing the model to treat memory rows as hints and verify claims against live workspace files before acting.
  4. Add `/memory [list|show|dream]` and register an idle consolidation job via `lib/Job` (`slot.job_runner`) to deduplicate pointers and mark stale file references.

### PKG145 - Activate `slot.subagents` (Fork + Worktree + Hard Recursion Block), Dual-Model Role Routing & Deferred Tool Search
- **Estimated Scope:** `~600` LOC | `+11` tests (`323 -> 334`) | **Depends on:** `PKG144`
- **Core Changes:**
  1. Promote `slot.subagents` from `STGD` to `ACTV` in `config/hud_slots.105a.bejson` and `dev/tools/patch_hud_config_105a.py` (`9/9` active HUD slots).
  2. Create `config/subagents.105a.bejson` (declarative specialist profiles invocable as tools or via `@subagent_name`) and `agent_core/action/lib_bejson_modern_agent_subagent_runner.py` with **hard recursion blocking** (`subagent_depth >= 1` strips all subagent-spawning tools and is rejected fail-closed by `DefaultGatekeeper`):
     - **`fork_subagent` (Read-Only Research):** Restricted strictly to `is_read_only=True` tools, routed to `subagent_model`, returning a single bounded summary (`max 4,096` chars).
     - **`worktree_subagent` (Parallel Coding Isolation):** Creates an isolated `git worktree` checkout, confines the child `DefaultGatekeeper` to that worktree path, surfaces the resulting diff, and removes the worktree in a `finally` block.
  3. **Dual-Model Role Routing (`AI_Core`):** Add role-to-model mapping keys in `config/config.json` (`model.role.plan`, `model.role.exec`, `model.role.subagent`, `model.role.grader`) so wide-context discovery and precision editing run natively inside one CLI.
  4. **Deferred Tool Search (`search_tools`):** Split `BUILTIN_TOOL_DECLARATIONS` into 12 always-loaded Core tools and 24+ deferred Extended tools unlocked on demand by keyword, keeping baseline prompt schema overhead flat.

---

## New BEJSON `105a` Registry Schemas

All four new registries enforce strict BEJSON `105a` primitive-only types, mandatory `record_uuid` at column 0, `core_get_field_map()` O(1) indexing, and fail-closed `core_validate()` before atomic write.

| Registry File | Field Name | Type | Default / Constraint | Operational Purpose |
| :--- | :--- | :--- | :--- | :--- |
| `config/policy.105a.bejson` | `scope_type` / `scope_pattern` | `string` / `string` | `workspace` or `subagent` / glob | Scopes allow/deny policy rules to specific workspaces or subagent profiles. |
| `config/policy.105a.bejson` | `tool_pattern` / `effect` | `string` / `string` | Glob (e.g. `bejson_*`) / `allow\|deny\|prompt` | Explicit deny-first override evaluated by `DefaultGatekeeper.assess()`. |
| `config/hooks.105a.bejson` | `hook_event` / `tool_pattern` | `string` / `string` | 8 lifecycle events / `"*"` or glob | Binds hook to `BeforeAgent`, `AfterAgent`, `PreToolUse`, `PostToolUse`, `PreCompact`, `SessionStart`, `SessionEnd`, or `OnStop`. |
| `config/hooks.105a.bejson` | `command_text` / `timeout_seconds` / `block_on_nonzero` | `string` / `float` / `bool` | Non-empty / `15.0` (max `60.0`) / `false` | Executed via `PosixProcessSupervisor`; vetoes or appends stderr to tool output. |
| `data/memory_index.105a.bejson` | `topic_key` / `pointer_summary` | `string` / `string` | Unique `snake_case` / max `150` chars | Compact Tier 1 hint injected into system context; never stores raw transcripts. |
| `data/memory_index.105a.bejson` | `topic_relpath` / `content_sha256` / `verified_at_utc` / `stale_flag` | `string` / `string` / `string` / `bool` | Confined to `data/memory/` / 64-hex / ISO-8601 / `false` | Enforces Strict Write Discipline, drift detection, and idle `lib/Job` consolidation. |
| `config/subagents.105a.bejson` | `agent_name` / `mode` / `model_role` / `allowed_tools_csv` | `string` / `string` / `string` / `string` | Unique / `fork\|worktree` / role key / CSV | Declarative specialist subagent profiles invocable via tool or `@agent_name` with hard recursion blocking. |

---

## File-by-File Modification & Creation Blueprint

| Package | Action | Target Paths | Exact Symbols & Invariants |
| :--- | :--- | :--- | :--- |
| `PKG140` | Create + Modify | `config/policy.105a.bejson` (new), `agent_core/spi/lib_bejson_modern_agent_interfaces.py`, `agent_core/action/lib_bejson_modern_agent_tool_schemas.py`, `agent_core/action/lib_bejson_modern_agent_gatekeeper.py`, `agent_core/hud/lib_bejson_modern_agent_slash_commands.py` | Add `is_read_only: bool = False` to `ToolDeclaration`; add `set_approval_mode()` (`default\|auto_edit\|plan`) + `policy.105a.bejson` loader to `DefaultGatekeeper`; add `/plan` and `/mode`. |
| `PKG141` | Create + Modify | `agent_core/event_loop/lib_bejson_modern_agent_compactor.py` (new), `agent_core/event_loop/lib_bejson_modern_agent_event_loop.py` | `ContextCompactor.compact_messages()` implementing 5 stages + atomic spill to `data/blobs/`; call before provider dispatch in `_execute_turn_lifecycle()`. |
| `PKG142` | Create + Modify | `config/hooks.105a.bejson` (new), `agent_core/action/lib_bejson_modern_agent_hook_runner.py` (new), `agent_core/action/lib_bejson_modern_agent_tool_executor.py`, `agent_core/event_loop/lib_bejson_modern_agent_event_loop.py` | `HookRunner.run_hooks(event, context)` via `PosixProcessSupervisor`; wire all 8 events (`BeforeAgent`, `AfterAgent`, `PreToolUse`, `PostToolUse`, etc.). |
| `PKG143` | Create + Modify | `agent_core/event_loop/lib_bejson_modern_agent_loop_detector.py` (new), `agent_core/event_loop/lib_bejson_modern_agent_event_loop.py`, `agent_core/hud/lib_bejson_modern_agent_slash_commands.py`, `run_agent.py` | `run_turn_stream()` async generator; hybrid concurrent read-only / sequential mutating tool scheduler; `LoopDetector`; `/goal` + `--grade`; `run_agent.py -p --output-format --max-turns`. |
| `PKG144` | Create + Modify | `agent_core/session/lib_bejson_modern_agent_memory_store.py` (new), `agent_core/hud/lib_bejson_modern_agent_slash_commands.py` | `ThreeTierMemoryStore` managing `data/memory_index.105a.bejson` + `data/memory/` + `/memory [list|show|dream]` idle consolidation job. |
| `PKG145` | Create + Modify | `config/subagents.105a.bejson` (new), `agent_core/action/lib_bejson_modern_agent_subagent_runner.py` (new), `agent_core/engines/hud/slots/lib_bejson_modern_agent_engine_hud_slot_subagents.py`, `config/hud_slots.105a.bejson`, `dev/tools/patch_hud_config_105a.py` | `fork_subagent`, `worktree_subagent` with hard recursion block, `@agent_name` dispatch, `AI_Core` role-based model routing, `search_tools` deferred tier, promote `slot.subagents` to `ACTV`. |

---

## Non-Negotiable Engineering Guardrails & Rollback Gates

Every package from `PKG140` to `PKG145` must pass all six gates before bumping `Package_Version` or packaging the release ZIP:

1. **Zero Resource Warnings:** Full test suite passes under `PYTHONDONTWRITEBYTECODE=1 python3 -W error::ResourceWarning` (every subprocess, pipe, worktree, and asyncio task obeys PKG139 cleanup discipline).
2. **Termux / Android & Stdlib Portability:** Zero new external dependencies; exact-case `os.listdir()` checks for FUSE/sdcardfs; all subprocesses routed through `NullByteProbeChannel` with Bionic `LD_PRELOAD` scrubbing.
3. **Strict BEJSON `105`/`105a` Compliance:** All new configs and stores validate strictly as Format `105`/`105a`; `bejson_project.json` remains the sole `104a` tracker exception with `Project_GUID` untouched as `"GUID_PLACEHOLDER"`.
4. **Vendored Library Immutability:** Zero edits under `lib/`.
5. **Static Hygiene:** AST parse clean across all `agent_core/**.py` files with `0` `print()` calls, fresh UUIDv4 header fingerprints on every modified file, and `migrate_engine_taxonomy.py --dry-run` + `patch_hud_config_105a.py --verify --strict-defaults` passing.
6. **Release Packaging:** Clean `__pycache__`/`*.pyc`, single-tier ZIP excluding `.git`, `testzip() == None`, SHA-256 checksum recorded, and synchronized `dev/change-log.md` + `bejson_project.json`.

---

## Automated Regression Test Matrix (`280 -> 334` Tests)

| Package | New Test Module | Tests | Mandatory Adversarial & Edge-Case Assertions |
| :--- | :--- | :--- | :--- |
| `PKG140` | `dev/tests/test_pkg140_plan_mode.py` | `+8` | Blocks mutating tools in `plan` mode (except `dev/active_plan.md`); rejects symlink/traversal escape; verifies `auto_edit` approves workspace edits while prompting on `bash`/`delete_file`; tests deny-first `policy.105a.bejson` wildcards; confirms `is_read_only` defaults to `False`. |
| `PKG141` | `dev/tests/test_pkg141_compaction.py` | `+8` | Verifies Microcompact spills `> 4 KB` tool output atomically to `data/blobs/`; confirms lossless re-read via blob path; tests Snip duplicate-read pruning, Collapse digest formatting, and Auto-Compact checklist preservation. |
| `PKG142` | `dev/tests/test_pkg142_hooks.py` | `+9` | Verifies `BeforeAgent`/`PreToolUse` non-zero block vetoes execution; verifies `PostToolUse`/`AfterAgent` stderr feeds back to model; verifies hook timeout reaping (zero orphan processes/FDs); rejects invalid non-105a `hooks.105a.bejson`. |
| `PKG143` | `dev/tests/test_pkg143_goal_loop.py` | `+10` | Verifies `run_turn_stream()` event order; verifies concurrent execution of `is_read_only=True` batch vs. sequential mutating calls; verifies `LoopDetector` halts 3x identical and `A->B->A->B` cycles; tests `/goal` + `--grade`; tests `run_agent.py -p --output-format json --max-turns`. |
| `PKG144` | `dev/tests/test_pkg144_memory.py` | `+8` | Verifies 150-char Tier 1 pointer cap; verifies Strict Write Discipline (index rollback if Tier 2 write fails); verifies SHA-256 mismatch detection; tests idle consolidation deduplication and stale-path pruning. |
| `PKG145` | `dev/tests/test_pkg145_subagents.py` | `+11` | Verifies `fork_subagent` denies mutations; verifies hard recursion blocking (`subagent_depth >= 1` cannot spawn subagents); verifies `worktree_subagent` cleans up worktree on exception; verifies `@agent_name` + `subagents.105a.bejson`; verifies role-based model routing + `search_tools` + `slot.subagents` `ACTV` badge. |

---

## Next Step

Approve **PKG140** (or a batch such as **PKG140 + PKG141**) to begin implementation sequentially with full test and audit verification per release.
