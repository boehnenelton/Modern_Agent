# AGENTS.md — Modern_Agent

**Name:** agents.md (Modern_Agent)  
**Description:** Project-scoped agent guidance, active research goal, and architectural invariants for the Modern_Agent 6-tier BEJSON 105 terminal execution runtime.  
**Version:** 1.0.0  
**Date Updated:** 2026-12-08  
**Author:** Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton  
**License:** PolyForm-Noncommercial-1.0.0  

---

## Active Goal

> **GOAL:** Research `Modern_Agent` and research potential tooling and file-access tools best suited for `Modern_Agent`.

### Goal Scope & Research Targets
1. **Current Runtime & Tooling Audit:** Map `Modern_Agent`'s 6-tier architecture (`primitives`, `action`, `process`, `provider`, `session`, `event_loop`, `hud`, `engines`, `registry`, `spi`) and evaluate the existing 4 built-in tools (`bash`, `read_file`, `write_file`, `list_directory`) in `agent_core/action/lib_bejson_modern_agent_tool_executor.py`.
2. **Potential Tooling Research:** Identify high-value, gatekeeper-compatible tool categories suited to `Modern_Agent` (e.g., line-range reads, surgical patch/diff edits, recursive search/grep, BEJSON/MFDB validation & query tools, cognitive MFDB tools, JobMaker sequential job tools, dynamic tool discovery, and on-demand context pull tools).
3. **File-Access Tool Design:** Evaluate safe, confined file-access tool contracts that integrate cleanly with `resolve_confined_path()`, single-use HMAC-SHA256 capability tokens, `AtomicWriterInterface`, `HUDConfirmationBridge`, and `ProcessSupervisor` (including read-only vs. writable zones, symlink/secret-pattern blocking, byte/line pagination, and audit logging).
4. **Cross-Architecture Comparison:** Compare `Modern_Agent` against sibling runtimes (such as `NewAgent` and `Chat105`) to extract reusable patterns without breaking `Modern_Agent`'s fail-closed security boundaries.

---

## Grounded Architecture Snapshot (As of 2026-12-08)

- **Entrypoint:** `run_agent.py` (config-routed via `ComponentRouter`, `EngineSwitcher`, `config/engine_catalog.105a.bejson`, `config/config.json`).
- **Current Built-In Tools (`BUILTIN_TOOL_DECLARATIONS`):**
  - `bash` — POSIX shell command via `ContainmentInterface` + `ProcessSupervisor` (`setsid`/subreaper/`ProbeChannel`).
  - `read_file` — UTF-8 file read confined to workspace.
  - `write_file` — Atomic UTF-8 write via `AtomicWriterInterface`.
  - `list_directory` — Confined workspace directory listing.
- **Security Invariants (Non-Negotiable):**
  - Every tool execution MUST pass `Gatekeeper` schema + path confinement audit and consume a single-use HMAC-SHA256 `AuthorizationDecision` token before execution.
  - All file paths MUST resolve through `resolve_confined_path()` (no `..` traversal, no symlink escape outside workspace).
  - All persistent state, config, and multi-shard hash-chained ledgers MUST remain BEJSON 104a / 105 (zero SQL).
  - Keep `PYTHONDONTWRITEBYTECODE=1` and route all temporary files to `tempfile.gettempdir()`.
- **Existing Extension Surfaces:**
  - `config/cognitive_core_gate.105a.bejson` + `data/cognitive/104a.mfdb.bejson`
  - `config/context_bubble.105a.bejson` + `data/context/`
  - `agent_core/hud/` (slot registry, confirmation bridge, redactor, replay)
  - `agent_core/provider/lib_bejson_modern_agent_ai_core_transport.py` (`AI_Core` transport)

---

## Historical Design Notes (Preserved)
- Potential architectural paths previously brainstormed by the maintainer:
  - Extending the automation library family pipeline with conditional pipes.
  - Integrating the JobMaker jobs library so the agent can create and fulfill sequential jobs.
  - Upgrading profiles with optional fieldsets to act as subagents and introducing a coordinator layer.