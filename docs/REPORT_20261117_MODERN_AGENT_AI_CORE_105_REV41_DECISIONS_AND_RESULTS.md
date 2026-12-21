- **Domains**: `[global, document, python, data_bejson, libraries_105]`
Modern_Agent_Design — Tier 7 HUD Full-Spectrum Integration Plan (Consolidated Rev 4)
Document:        Modern_Agent_HUD_Integration_Plan_Rev4_Consolidated.md
Role:            Single-document plan — Architecture, Decisions, Roadmap (Part 1) +
                 Engineering Spec, Schemas, Drop-In Artifacts (Part 2)
Revision:        4 (supersedes Rev 2 & Rev 3 parts in full)
Closes:          Audit V2 (B1–B6, H1–H11, M1–M12) · Audit V3 (C1–C3, M1–M4) · textual external check
Target Codebase: Modern_Agent_Design — bejson_project.json: V10109-PKG114
                 run_agent.py: PROJECT_VERSION="10109" / PACKAGE_VERSION="113" (docstring stale 10102 — PR 4 sync)
Baseline Suite:  python3 -m unittest discover -s dev/tests -p "test_*.py"
                 Recorded ground truth: 182/182 green (PKG114 change-log + project file).
                 Audit #1's "1 failure" was a sandbox run — reconciled per D1, never assumed.
Target Runtime:  Linux (POSIX) & Android Termux ARM64, Python >= 3.10
                 (stdlib-only baseline; optional textual==8.2.8 — PyPI-verified June 2026, py >=3.9)
Audit Status:    CLOSED against PKG114 disk state. Build against this document only.

§1. Architectural Vision — Tier 7 Presentation Microkernel
Tier 7 (subsystem.hud) is a config-routed, event-driven presentation microkernel above run_agent.py and Tiers 1–6. Concrete Tier 1–6 classes stay byte-untouched. All observation flows through router-registered decorator wrappers (D11) that receive the bus via router-owned wrapper context (Rev 4 · C2) and are kill-switch-gated (Rev 4 · C3).
Tiers 1–6 (concrete engines UNCHANGED)
    |  observed via component.<s>.<c>.wrappers             ^  async decision_callback
    |  wrappers receive bus via router wrapper context      |  (HudConfirmationBridge)
    v                                                       |
 +----------------------------------------------------------+-------------------+
 | Tier 7: HUD Microkernel (agent_core/hud/ + compose_hud_stack)                |
 |  |- TelemetryBusEngine (bounded ring; thread-safe emit; HudRedactor;         |
 |  |    drop-accounted hud_replay .105a ledger)                                |
 |  |- Telemetry Wrappers (engines/hud/wrappers/ — session, provider,           |
 |  |    tool_executor, orchestrator; failure-proof; context-injected)          |
 |  |- Pure State Reducer (clock-free, immutable, tail-capped)                  |
 |  |- RenderScheduler (<= 10 Hz; injectable clock for replay)                  |
 |  |- Capability & Viewport Detector (TTY, cols, rows >= 12, Termux, DECSTBM)  |
 |  |- HudConfirmationBridge (per-request pending dict; cancel-propagating;     |
 |  |    sha256 nonce; set_interactive_enabled degrade hook)                    |
 |  |- HudLoggingBridgeHandler (thread-marshaled stderr capture)                |
 |  |- Panel Slot Registry (9 router-resolved slots; placeholder-first)         |
 |  |- TerminalGuard (chaining SIGINT/SIGTERM/SIGHUP; atexit backstop)          |
 |  `- Hot-Swappable HudEngineInterface renderers:                              |
 |       renderer_headless        (49-col CLI / NDJSON — PR 1 vertical slice)   |
 |       renderer_mobile          (<= 57 col, 7 Laws, cbreak buffer, stdlib)    |
 |       renderer_desktop         (>= 80 col, rows >= 12, DECSTBM, stdlib)      |
 |       renderer_desktop_textual (>= 100 col, optional textual==8.2.8)         |
 +-------------------------------------------------------------------------------+

Wrapper context flow (C2/C3 closure): run_agent.py step 2 resolves hud.telemetry_bus → router.set_wrapper_context(telemetry_bus=bus) → every subsequent resolve() and every EngineSwitchCoordinator.swap() re-wrap injects the bus. _apply_wrappers() skips any agent_core.engines.hud.* wrapper path unless subsystem.hud.enabled is true and a telemetry_bus context is attached. Consequences, all test-enforced:
 * subsystem.hud.enabled=False is a true master kill switch — core engines resolve 100% unwrapped.
 * All 182 baseline tests (which never attach context) see concrete engines unchanged — test_phase7 isinstance assertions stay green without modification (C3b).
 * Post-swap engines automatically re-receive the active bus (H11).
Lockstep counts (used throughout): implementation keys 23 core + 15 HUD (6 infra + 9 slots) = 38 · catalog 27 + 19 = 46 · .wrappers rows = 4 (not implementation keys).
§2. Ground-Truth PKG114 Briefing
2.1 Verified disk state
| Area | Disk state | Consequence |
|---|---|---|
| Test baseline | change-log + project file: 182/182 pass; Audit #1 failure sandbox-specific pending D1 | PR 0 never assumes a failure |
| Engine catalog | 27 entries; opt-in IDs break dotted-strategy pattern (provider.provider_transport.aicore_interactions, action.tool_executor.cognitive_wrapper) | HUD rows canonical; legacy IDs normalized PR 4 |
| SPI reality | complete() only; hydrate_messages/compact_session are NotImplementedError defaults; no stream_complete (PKG112 change-log overstatement — PR 4 doc fix) | provider.stream_delta capability-gated seam only |
| Session APIs | create_session(existing_uuid) appends duplicate record_uuid → E93; no resume path | D13 staged resume |
| Router | wrappers invoked wrapper_class(inner=…, config=…); swap() bypassed wrapper loop (H11); no sink injection existed (C2) | _apply_wrappers() extraction + wrapper context + kill-switch guard |
| Config | gate_enabled() is val is True; GENERAL discriminator rows coexist; no overlay loader exists | Native JSON everywhere; overlay loader added PR 1 |
| Context Bubble | 7-allotment registry = config/context_bubble.105a.bejson (pct 115, Normalize_Baselines: true); data/context/Context_Bubble.104a.bejson = 3-row chunk container | slot.context_bubble reads config registry + bubble_state.json |
| MFDB | db/104a.mfdb.bejson = 1.40; data/cognitive/104a.mfdb.bejson = 1.31 | slot.mfdb_logs labels both distinctly |
| Digest law | trailing *_row_sha256_digest; <prefix>_<suffix> columns | hud_replay, prefix event, event_row_sha256_digest |
| Launcher | real argparse: --version --register --config --list-engines --reset --yes --pull-free-models --prompt; README CLI is phantom | compat baseline = real flags; README rewrite PR 4 |
2.2 Items closed with disk/external evidence (no PR 0 check needed)
| Item | Evidence |
|---|---|
| Atomic writer symbol (M3a) | Disk defines both atomic_replace_file_content(Path, bytes) and write_document_atomically(Path, dict) — patcher call correct as written |
| Switcher module name (M3d) | agent_core/registry/lib_bejson_modern_agent_engine_switcher.py confirmed |
| ModularConfig signature (M3c) | __init__(settings, discriminators=None) confirmed |
| hud_replay shard-kind safety (M4) | Reconciliation iterates db/shards/ dirs with hardcoded ("TURNS","AUDIT","PROCESS"); MFDB validator is manifest-scoped; test_tc_core_105_04 passes headerless shard docs. kind="log" would force Format 105 — breaks the 105a requirement. Keep shard |
| Textual pin | PyPI latest 8.2.8 (June 2026); Requires-Python >=3.9,<4.0; App.run_async(headless=…, inline=…) matches plan call |
2.3 Still open (execution-only, PR 0)
lib/ contents + VENDOR_MANIFEST 90-file parity · Libraries_105 errors.bejson freedom of 580–599 and 760–779 · identity of Audit #1's sandbox failure · live Termux behavior (incl. optional pip install textual==8.2.8 on-device).
§3. Non-Negotiable Architectural Invariants (I1–I14, Rev 4)
I1 — Zero Core UI Pollution. Tiers 1–6 never print(), emit ANSI, or import agent_core.hud / agent_core.engines.hud / the HUD SPI. Wrappers-only (D11). No telemetry_bus kwargs on any Tier 1–6 constructor or composer.
I2 — Zero print() in agent_core/**.py. test_tc_arch_01 regex-scans everything including engines/hud/. All HUD output via sys.stdout.write() / os.write() + flush. Restated in every PR gate.
I3 — Router-Native Component Model. All HUD engines/bus/wrappers/slots under agent_core/engines/hud/ (wrappers under wrappers/, slots under slots/), cataloged, resolved via ComponentRouter under the agent_core.engines. allow-list. Zero static engine imports in hud/, registry/, spi/.
I4 — Real Engine Lifecycle. Synchronous EngineLifecycleMixin (health_check() -> EngineHealthReport, capabilities(), close()) + async hud_start/hud_stop/hud_eject driven by HudController. DECSTBM health requires cols ≥ 80 and rows ≥ 12 (M12).
I5 — Wrapper Contract, Context & Kill Switch (C2/C3/H11).
 * ComponentRouter gains _wrapper_context: dict + set_wrapper_context(**kwargs); _apply_wrappers() (shared by resolve() and swap()) constructs wrapper_class(inner=instance, config=self.config, **self._wrapper_context).
 * Guard: wrapper paths starting agent_core.engines.hud. are skipped unless config.subsystem_enabled("hud") and "telemetry_bus" in _wrapper_context. Non-HUD wrappers unaffected.
 * Wrapper contract: __init__(self, inner, config=None, telemetry_bus=None, **ignored); implements the wrapped interface; delegates close()/health_check()/capabilities() to inner; emission try/except-wrapped — never raises, never blocks, never alters return values; no-ops safely when telemetry_bus is None.
 * CognitiveToolExecutorWrapper.__init__ gains config=None, **ignored.
 * Patcher merge-appends list-valued rows (.wrappers, .fallbacks) — never silently skips an existing list (C3c).
 * Mandatory tests: post-swap re-wrap with live bus; kill-switch unwraps; no-context unwraps (baseline guarantee); merge-append idempotence.
I6 — Acyclic Composition Order. Config (+overlay) → router → bus → set_wrapper_context → bridge → Tiers 1–4 → Tier 5 (decision_callback) → Tier 6 → Tier 7. Identical in run_agent.py and §10.
I7 — Pure Reducer / Scheduler Split. reduce_hud_state 100% pure, zero I/O, zero time.*, dataclasses.replace() only, tails 500/64/200. ≤10 Hz lives only in RenderScheduler with injectable clock (virtual time/unthrottled for replay, M10). hud.refresh_hz clamped to HUD_MAX_REFRESH_HZ.
I8 — Provider Streaming Reality. No stream_complete citation anywhere; provider.stream_delta capability-gated only.
I9 — Request-Bound Fail-Closed Approvals (M1 closed).
 * Exact tokens "APPROVED"/"DECLINED"/"TIMEOUT"; PolicyConfirmationDispatcher is single timeout owner; bridge guard = timeout + HUD_CONFIRM_GUARD_MARGIN_SEC.
 * request_id = secrets.token_hex(8) fresh per request; nonce = sha256(request_id)[:3]; TCIFLUSH + 350 ms arming; y <nonce>/yes <nonce> approves, n/no declines, everything else ignored with lowercase [X] feedback.
 * _pending is a dict keyed by request_id (concurrent-session safe); operator input routes to the active session's pending entry; snapshot.pending_confirmation projects that entry.
 * TimeoutError → emit CONFIRM_RESOLVED(TIMEOUT), return "TIMEOUT". CancelledError → emit CONFIRM_RESOLVED(CANCELLED), clear entry, re-raise — cancellation must reach the orchestrator so the turn ends CANCELLED with a CANCELLED audit row, never FAILED/E565.
 * bridge.set_interactive_enabled(bool) called by HudController on viewport swap/degrade; flipping to False resolves all pending entries DECLINED immediately.
 * Headless auto-DECLINE applies only when the interactive overlay is active; default headless policy untouched (HIGH auto-approves upstream).
 * TCIFLUSH discards the operator's draft prompt — documented tradeoff.
I10 — Safe Config Authoring (C1/M3 closed). Rev 4 patcher only; generate_component_config.py deprecated (destructive: 3-column schema, legacy shim paths, non-atomic write).
 * Native JSON types everywhere; verify() asserts type(actual) is bool for every boolean key and actual is expected per key under --strict-defaults (plain --verify type-checks + structural invariants, so operator-customized gates don't false-fail). C1 regression test mandatory.
 * All 9 slot rows from PR 1; 3 renderer .fallbacks arrays; 4 .wrappers rows via merge-append; literal wrapper paths (no string hacks); --catalog/--slots/--promote-active-slots fully implemented; writes via write_document_atomically.
 * with_overlay_file() coerces overlay strings to the existing key's native type (bool/int/float/list) or raises a typed config error — overlays can never reintroduce stringified booleans.
 * Discriminators reused (D3); KNOWN_DISCRIMINATORS untouched.
I11 — Error-Range & Sync Governance. AGENT_ERROR_RANGE_MAXIMUM = 599 (+docstring "codes 520-599"); test_phase10 hardcoded bound → 520–599 (intentional edit); sync window 521..599, synced range rewrite 700/779, PR 0 dry-run diff; 587 permanently reserved-unused (documented so it is never silently assigned); never modify lib/.
I12 — Baseline Profile Immutability. baseline_v1.104a.bejson byte-stable (23 rows test-enforced). Parity test intentionally updated: 23 core + 15 HUD = 38, enumerated. The intentional existing-test edit list is exactly three files (parity, phase10, import-boundaries) — the I5 guard keeps every other baseline test green unmodified.
I13 — Clean Test Namespacing. test_hud_01..06; phase14/15 untouched.
I14 — Thread-Safe, Drop-Accounted Telemetry. call_soon_threadsafe marshaling for off-loop emitters; MappingProxyType payloads; dropped_event_count in snapshot; ledger gap-marker rows; replay permits seq gaps only where a marker precedes. Silent loss is never valid.
§4. Error Codes, Constants & Range Governance
4.1 Errors 580–599 (append to agent_core/lib_bejson_modern_agent_errors.py)
AGENT_ERROR_RANGE_MAXIMUM = 599          # was 579 — REQUIRED (test_tc_err_01 bounds by this constant)
# module docstring: "codes 520-599"

# HUD (Tier 7) — 587 permanently reserved-unused (native "TIMEOUT" token)
E_AGENT_HUD_DISABLED = 580               # subsystem/component off → legacy stdin/stdout loop
E_AGENT_HUD_RENDER_OVERFLOW = 581        # strict guard: main >57 / submenu >46 visible cols
E_AGENT_HUD_SLOT_COLLISION = 582         # duplicate slot_id/hotkey or unknown router_component_name
E_AGENT_HUD_ENGINE_UNAVAILABLE = 583     # renderer + all .fallbacks unhealthy
E_AGENT_HUD_SWAP_FAILED = 584            # live viewport swap failed during hud_start()
E_AGENT_HUD_REPLAY_CORRUPT = 585         # replay schema/digest/gap-marker validation failure
E_AGENT_HUD_CAPABILITY_UNSUPPORTED = 586 # forced viewport conflicts with environment

Companion edits (enumerated in PR 1 manifest):
 * dev/tests/test_phase10_integration_invariants.py — self.assertTrue(520 <= code <= 599, ...) (was 579). FOREIGN_RANGES unchanged (no foreign family owns 580–599).
 * dev/tools/sync_to_libraries_105.py:
if 521 <= code <= 599:                      # was 579
    ln = f"{m.group(1)}{code + 180}{m.group(3)}\n"
...
new_lines.append("AGENT_ERROR_RANGE_MINIMUM = int(700)\n")
new_lines.append("AGENT_ERROR_RANGE_MAXIMUM = int(779)\n")   # was 759

PR 0 gate: --dry-run diff shows HUD codes → 760–766, range → 700/779.
4.2 Exit mapping (PR 4, run_agent.exit_code_for(error, strict_hud=False))
| Code | Exit |
|---|---|
| E585 | 20 |
| E583 / E586 | 20 only under --strict-hud; otherwise degrade via .fallbacks |
| E581 / E582 / E584 | 1 (typed message) |
| E580 | no error exit — legacy loop |
show_engines() label becomes a dynamic count (no hardcoded "23 SPI slots").
4.3 Constants block (agent_core/lib_bejson_modern_agent_constants.py, additive)
# === Tier 7 HUD (Rev 4) ===
PROJECT_VERSION = "10109"                  # single source for HUD version tag; repo sync PR 4 (D8)

HUD_MOBILE_MAX_COLS = 57
HUD_SUBMENU_FRAME_COLS = 44                # D5: fixed outer frame within 30–46 law
HUD_SUBMENU_MIN_FRAME_COLS = 30
HUD_SUBMENU_MAX_COLS = 46
HUD_CLI_MAX_COLS = 49

HUD_DESKTOP_MIN_COLS = 80
HUD_DESKTOP_WIDE_COLS = 120
HUD_DESKTOP_TEXTUAL_MIN_COLS = 100
HUD_DESKTOP_MIN_ROWS = 12                  # M12: DECSTBM health_check requires rows >= 12
HUD_TEXTUAL_MIN_VERSION = "8.0.0"          # floor; recommended pin textual==8.2.8 (PyPI-verified June 2026; run_async(inline=False))

HUD_MAX_REFRESH_HZ = 10                    # clamp: min(int(config), HUD_MAX_REFRESH_HZ)
HUD_MIN_FRAME_INTERVAL_SEC = 1.0 / HUD_MAX_REFRESH_HZ
HUD_EVENT_QUEUE_MAXSIZE = 1024
HUD_TRANSCRIPT_RING_MAX_ITEMS = 500
HUD_TOOL_TIMELINE_MAX_ITEMS = 64
HUD_LOG_RING_MAX_ITEMS = 200
HUD_CONTEXT_BAR_SEGMENTS = 15
HUD_REPLAY_PAYLOAD_MAX_BYTES = 8192

HUD_CONFIRM_RESULT_APPROVED = "APPROVED"   # exact PolicyConfirmationDispatcher tokens
HUD_CONFIRM_RESULT_DECLINED = "DECLINED"
HUD_CONFIRM_RESULT_TIMEOUT = "TIMEOUT"
HUD_CONFIRM_ARMING_DELAY_SEC = 0.350
HUD_CONFIRM_NONCE_HEX_LEN = 3
HUD_CONFIRM_GUARD_MARGIN_SEC = 0.5         # bridge guard = dispatcher timeout + margin (H6)

HUD_ESC_SEQUENCE_WINDOW_SEC = 0.050        # M9: bare Esc vs Alt+M disambiguation
HUD_DOUBLE_INTERRUPT_WINDOW_SEC = 1.5      # D12: double Ctrl+C while IDLE exits

HUD_ACCENT_HEX = "#DE2626"
HUD_ACCENT_RGB = (222, 38, 38)

HUD_VIEWPORT_AUTO = "auto"
HUD_VIEWPORT_MOBILE = "mobile"
HUD_VIEWPORT_DESKTOP = "desktop"
HUD_VIEWPORT_DESKTOP_TEXTUAL = "desktop-textual"
HUD_VIEWPORT_HEADLESS = "headless"
HUD_ALTSCREEN_DEFAULT = "default"
HUD_ALTSCREEN_ALWAYS = "always"
HUD_ALTSCREEN_NEVER = "never"

# Non-rebindable safety actions (M9: extended; cbreak delivers \x04 for Ctrl+D, not EOF)
HUD_PROTECTED_KEYBIND_IDS = frozenset({
    "cli.exit", "cli.escape", "cli.enter", "cli.eof",
    "cli.interrupt", "cli.tool_timeline", "cli.viewport_mobile",
})

# state -> (mobile_badge, desktop_badge, osc_prefix) — all 15 AGENT_STATE_*
HUD_STATE_DISPLAY_MAP = {
    "UNINITIALIZED": ("INIT", "initializing", "INIT"),
    "IDLE": ("IDLE", "idle", "READY"),
    "USER_PROMPT_INGESTED": ("INGEST", "ingesting", "BUSY"),
    "DISPATCHING_PROVIDER": ("SEND", "dispatching", "THINK"),
    "STREAMING_RESPONSE": ("STREAM", "streaming", "THINK"),
    "ANALYZING_ACTION": ("PARSE", "analyzing", "WORK"),
    "AWAITING_CONFIRMATION": ("GATE!", "CONFIRM REQ", "ACTION"),
    "RECORDING_INTENT": ("AUDIT", "audit-intent", "WORK"),
    "EXECUTING_SUBPROCESS": ("TOOL", "tool-exec", "TOOL"),
    "OUTCOME_RECORDED": ("RECORD", "recorded", "WORK"),
    "COMMITTING_TURN_TRANSACTION": ("COMMIT", "committing", "WORK"),
    "CANCELLING": ("CANCEL", "cancelling", "STOP"),
    "RECOVERING_ERROR": ("ERROR", "recovering", "ERR"),
    "TERMINATING": ("STOPNG", "terminating", "STOP"),
    "TERMINATED": ("EXIT", "terminated", "EXIT"),
}

§5. PR 0 Owner Decisions Gate — D1–D15
Recorded in dev/hud_decisions.md (drop-in §13.1). Status PENDING_SIGN_OFF until PR 0.
| ID | Decision | Locked Default (Rev 4) |
|---|---|---|
| D1 | Baseline reconciliation | Recorded 182/182 green; PR 0 re-runs the suite; name Audit #1's sandbox failure if it reproduces, else record sandbox-specific. No assumed failure |
| D2 | Interactive gatekeeper threshold | hud_interactive overlay: gatekeeper_auto_approve_up_to="MEDIUM"; interactive TTY only; headless/CI untouched |
| D3 | Discriminators | Reuse SUBSYSTEM/COMPONENT/EXECUTION/SECURITY; test_known_discriminators untouched |
| D4 | Config authoring | Rev 4 patcher only; legacy generator deprecated |
| D5 | Submenu width | Fixed 44-col outer frame; per-line ≤46 visible cols |
| D6 | Mobile input protection | tty.setcbreak + MobileInputBuffer re-rendered every \033[2J\033[H frame; canonical-mode redraw-pause fallback without termios |
| D7 | Anti-typeahead | TCIFLUSH + 350 ms arming + y <sha256(fresh request_id)[:3]>; n declines immediately |
| D8 | Version sync | HUD reads constants.PROJECT_VERSION; repo-wide sync PR 4 per §12 ledger |
| D9 | Naming & offset | test_hud_01..06; verify 580–599 and 760–779 free in the real Libraries_105 errors.bejson ledger |
| D10 | Cognitive visibility | slot.mfdb_logs (STGD) surfaces cognitive gate config, TaskQueue, MFDB 1.40 + 1.31 manifests, redacted logs |
| D11 | Instrumentation | Wrappers-only (engines/hud/wrappers/) with router wrapper-context injection + kill-switch guard (I5). Zero Tier 1–6 edits; H11 swap re-wrap; CognitiveWrapper config=None, **ignored |
| D12 | SIGINT ownership | Chaining TerminalGuard: restore terminal → delegate to prior handler / orchestrator cancel_turn. Double Ctrl+C within 1.5 s while IDLE exits. atexit/try-finally/chained sys.excepthook as backstop. Orchestrator's own handlers remain gated by gate.execution.signal_handlers_enabled (default false) |
| D13 | Session resume | PR 2: in-process switching + read-only TURNS hydration. PR 4: non-duplicating resume_session() + open_session existence guard + duplicate-UUID regression test. compact_session feature-detected against NotImplementedError |
| D14 | Replay storage | Registered hud_replay entity: kind shard, prefix event, shard_kind HUDREPLAY, digest event_row_sha256_digest. Shard-kind consumer safety verified closed (§2.2/M4) |
| D15 | Telemetry strip | Geometry authoritative: 2 lead + 8/8/6/6/6/6/7/5 = 54 ≤ 57, named HudSnapshot fields; telemetry_col_header metadata only. Fixture law (M2): rule lines exactly 57 (main) / 44 (submenu), zero leading space; content lines keep indents within the ceiling; test_hud_03 fixtures generated from measured constants, never hand-typed |
§6. Component, Slot & Viewport Architecture
6.1 Router-registered components (subsystem="hud")
6 infra components (bus, 4 renderers, placeholder) + 9 slot components — all 9 slot config rows exist from PR 1 (B6): staged/unbuilt point at PlaceholderSlotEngine; PR 2 flips 5 values via --promote-active-slots. No registry substitution special-case; E582 fails closed on unknown names. Renderer fallbacks: textual → desktop → mobile → headless; desktop → mobile → headless; mobile → headless; headless terminal.
4 telemetry wrappers register via core .wrappers rows (merge-appended), activated only under the I5 guard.
6.2 Slots & badges
Nine slots, hotkeys 1–9. Badge precedence: GATED (parent subsystem gate off) > STGD ("staged" in engine.capabilities()) > live badge (≤6 chars). slot.context_bubble reads config/context_bubble.105a.bejson + bubble_state.json; slot.mfdb_logs labels MFDB 1.40/1.31 distinctly; slot.sessions feature-detects compact_session.
6.3 Telemetry strip (D15 — single authority)
cols:  1–2   3–10    11–18   19–24  25–30  31–36  37–42  43–49   50–54
       lead  STATE   ENG     CTX    LOOP   JOBS   SUB    GATE    SHARD
       (2)   (8)     (8)     (6)    (6)    (6)    (6)    (7)     (5)   = 54

Fields fed by named snapshot values: agent_state badge, provider engine short name, context_metrics.used_percentage, tool_iteration_current/max, job/subagent slot badges, gatekeeper_status, active_shard_index zero-padded 4. SESS/CFG have no strip column; LOOP has no owning slot — documented, not a layout driver. The no-Key: Value | linter rule is scoped to the two strip rows only; the title line (MODE:MOBILE | SESS:7f3a) is exempt by design.
6.4 Mode resolution, hot-swap & kill switch
Precedence: CLI --hud > hud.viewport.mode > auto. Auto: non-TTY or --prompt → headless; cols<80 or (Termux ∧ cols≤70) → mobile; else textual-if-healthy → desktop → mobile → headless via .fallbacks.
Viewport swap (safe mid-turn): pause scheduler → hud_stop() + hud_eject() → terminal reset \033[r\033[?1049l\033[2J\033[H\033[?25h → router.reset("hud", old) → resolve + start target → paint current snapshot; atomic rollback on failure (E584), headless last resort. Zero dropped events (assert via event_seq).
Core swaps: EngineSwitchCoordinator.swap() only at AGENT_STATE_IDLE (E558), with context-preserving re-wrap (§11.1) and ComponentInitArgsFactory kwargs (§11.5). Runtime swaps mutate router.config._settings in memory only; restart reverts — stated in the swap UI.
subsystem.hud.enabled=False unwraps all core engines at next resolve/swap and routes the launcher to the legacy loop (E580).
6.5 Input & commands
Mobile globals S/A/B/M/R/X/Q; desktop slash commands /hud /engines /sessions /slots /config /thinking /clear /exit (/thinking → toggle_thinking, /clear → clear_transcript). Protected: Ctrl+C (D12 chaining), Ctrl+D (cli.eof, cbreak \x04 mapping), Ctrl+O, Esc, Alt+M (/hud mobile universal fallback). HudCommand includes resume_session (PR 4). Esc vs Alt+M: 50 ms sequencing window.
§7. Authoritative SPI, Reducer & Scheduler
7.1 agent_core/spi/lib_bejson_modern_agent_hud_interfaces.py (full)
"""Tier 7 HUD SPI | Rev 4 | imports base SPI only — zero engine/registry imports."""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Mapping, Optional, Tuple

from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    AGENT_STATE_IDLE, EngineLifecycleMixin,
)

HUD_EVENT_SESSION_CREATED = "session.created"
HUD_EVENT_SESSION_SELECTED = "session.selected"
HUD_EVENT_STATE_CHANGED = "session.state_changed"
HUD_EVENT_TURN_STARTED = "turn.started"
HUD_EVENT_STREAM_DELTA = "provider.stream_delta"      # optional seam; capability-gated only
HUD_EVENT_TOKEN_METRICS = "provider.token_metrics"
HUD_EVENT_TURN_COMPLETED = "turn.completed"
HUD_EVENT_TOOL_STARTED = "action.tool_started"
HUD_EVENT_TOOL_OUTPUT = "action.tool_output"
HUD_EVENT_TOOL_COMPLETED = "action.tool_completed"
HUD_EVENT_CONFIRM_REQUESTED = "action.confirm_requested"
HUD_EVENT_CONFIRM_RESOLVED = "action.confirm_resolved"
HUD_EVENT_ENGINE_SWAPPED = "router.engine_swapped"
HUD_EVENT_GATE_CHANGED = "router.gate_changed"
HUD_EVENT_LOG_RECORD = "runtime.log_record"
HUD_EVENT_VIEWPORT_RESIZED = "hud.viewport_resized"
HUD_EVENT_FEEDBACK_SET = "hud.feedback_set"
HUD_EVENT_SLOT_UPDATED = "hud.slot_updated"
HUD_EVENT_BUS_DROPPED = "hud.bus_dropped"             # gap marker (I14)
HUD_EVENT_THINKING_TOGGLED = "hud.thinking_toggled"
HUD_EVENT_TRANSCRIPT_CLEARED = "hud.transcript_cleared"

FEEDBACK_KIND_SUCCESS = "SUCCESS"   # Law 3: [✓] Bold White ALL CAPS
FEEDBACK_KIND_ERROR = "ERROR"       # Law 3: [X] Bold Red lowercase
FEEDBACK_KIND_INFO = "INFO"         # Law 3: [*] Neutral White mixed case

@dataclass(frozen=True)
class TerminalCapabilities:
    is_tty: bool
    cols: int
    rows: int
    color_depth: int                 # 0 | 16 | 256 | 16777216
    supports_decstbm: bool
    supports_alt_screen: bool
    supports_sync_output: bool       # DEC mode 2026
    is_termux: bool
    is_tmux_or_screen: bool

@dataclass(frozen=True)
class HudEvent:
    ts_monotonic: float              # bus stamps if 0.0
    ts_utc: str                      # bus stamps if ""
    event_seq: int                   # bus assigns monotonic seq at emit; emitters pass 0
    session_uuid: str
    tier_origin: str                 # "T1".."T7"
    event_type: str
    status: str = "OK"               # OK | RUNNING | WARN | ERROR
    confidence: str = "official"     # official | high | medium | estimated
    payload: Mapping[str, Any] = field(default_factory=dict)
    # bus wraps payload in MappingProxyType post-redaction (I14)

@dataclass(frozen=True)
class HudFeedbackBanner:
    kind: str
    raw_message: str
    ts_monotonic: float = 0.0

@dataclass(frozen=True)
class HudToolActivityItem:
    call_id: str
    tool_name: str
    target_summary: str
    status: str                      # RUNNING | OK | DECLINED | ERROR
    started_monotonic: float
    duration_ms: int = 0
    risk_level: str = "LOW"

@dataclass(frozen=True)
class HudPendingConfirmation:
    request_id: str                  # secrets.token_hex(8), fresh per request
    confirm_nonce: str               # sha256(request_id)[:3]
    session_uuid: str
    tool_name: str
    risk_level: str
    reason: str
    sanitized_args_preview: str
    arm_after_monotonic: float
    deadline_monotonic: float

@dataclass(frozen=True)
class HudContextMetrics:
    used_tokens: int = 0
    max_tokens: int = 128000
    used_percentage: float = 0.0
    confidence: str = "estimated"
    active_shard_index: int = 1

@dataclass(frozen=True)
class HudSlotViewModel:
    slot_id: str
    router_component_name: str
    mobile_hotkey: str
    mobile_label: str
    desktop_title: str
    telemetry_col_header: str        # metadata only (D15)
    telemetry_badge: str             # <= 6 chars; GATED > STGD > live
    is_staged: bool
    parent_subsystem_gate: str
    summary_lines: Tuple[str, ...] = ()

@dataclass(frozen=True)
class HudSnapshot:
    version_tag: str                 # constants.PROJECT_VERSION
    viewport_mode: str
    capabilities: TerminalCapabilities
    active_session_uuid: str
    known_session_uuids: Tuple[str, ...]
    agent_state: str = AGENT_STATE_IDLE
    active_model_name: str = "Gemini_3_6_Flash"
    active_provider_engine: str = "aicore"
    tool_iteration_current: int = 0
    tool_iteration_max: int = 16
    gatekeeper_status: str = "ARMED"
    context_metrics: HudContextMetrics = field(default_factory=HudContextMetrics)
    feedback: HudFeedbackBanner = field(
        default_factory=lambda: HudFeedbackBanner(FEEDBACK_KIND_INFO, "Ready."))
    transcript: Tuple[Tuple[str, str, str], ...] = ()   # (role, ts_hhmmss from event.ts_utc, text)
    tool_timeline: Tuple[HudToolActivityItem, ...] = ()
    pending_confirmation: Optional[HudPendingConfirmation] = None
    active_slot_id: str = "slot.conversation"
    slots: Tuple[HudSlotViewModel, ...] = ()
    recent_logs: Tuple[str, ...] = ()
    engine_inventory: Tuple[Tuple[str, str, str, str], ...] = ()
    thinking_visible: bool = False
    dropped_event_count: int = 0     # H7 drop accounting surfaced in snapshot
    last_event_seq: int = 0

@dataclass(frozen=True)
class HudCommand:
    command_type: str
    # "prompt" | "switch_viewport" | "swap_engine" | "select_session" | "new_session"
    # | "resume_session" (PR 4) | "confirm_decision" | "cancel_turn" | "select_slot"
    # | "refresh" | "quit" | "toggle_thinking" | "clear_transcript"
    payload: Mapping[str, Any] = field(default_factory=dict)

class TelemetryBusInterface(EngineLifecycleMixin, ABC):
    @abstractmethod
    def emit_nowait(self, event: HudEvent) -> bool: ...
    @abstractmethod
    def subscribe(self, callback: Callable[[HudEvent], None]) -> str: ...
    @abstractmethod
    def unsubscribe(self, subscription_id: str) -> None: ...
    @abstractmethod
    def dropped_event_count(self) -> int: ...
    @abstractmethod
    async def drain(self) -> None: ...

class HudPanelSlotInterface(EngineLifecycleMixin, ABC):
    @abstractmethod
    def slot_id(self) -> str: ...
    @abstractmethod
    def telemetry_badge(self, snapshot: HudSnapshot) -> str: ...
    @abstractmethod
    def render_mobile_submenu_lines(self, snapshot: HudSnapshot, max_width: int) -> Tuple[str, ...]: ...
    @abstractmethod
    def render_desktop_pane_lines(self, snapshot: HudSnapshot, width: int, height: int) -> Tuple[str, ...]: ...
    @abstractmethod
    def handle_slot_input(self, raw_input: str, snapshot: HudSnapshot) -> Optional[HudCommand]: ...

class HudEngineInterface(EngineLifecycleMixin, ABC):
    @abstractmethod
    def engine_mode_id(self) -> str: ...
    @abstractmethod
    async def hud_start(self, initial_snapshot: HudSnapshot,
                        command_sink: Callable[[HudCommand], Awaitable[None]]) -> None: ...
    @abstractmethod
    def render_snapshot(self, snapshot: HudSnapshot) -> None: ...
    @abstractmethod
    async def hud_stop(self) -> None: ...
    @abstractmethod
    async def hud_eject(self) -> None: ...

7.2 Reducer & scheduler rules
 * Reducer: pure; ts_hhmmss derived from event.ts_utc (bus-stamped) — never a clock call. hud.bus_dropped updates dropped_event_count; hud.thinking_toggled flips thinking_visible; hud.transcript_cleared empties transcript.
 * HudRedactor runs inside emit_nowait() before enqueue/persistence: AIza[0-9A-Za-z\-_]{35}, sk-[A-Za-z0-9]{20,}, x-goog-api-key, Authorization: Bearer …, plus secrets registered from CredentialResolverInterface and SECRET_MARKERS.
 * RenderScheduler (in HudController): owns coalescing; flushes immediately on CONFIRM_REQUESTED, CONFIRM_RESOLVED, VIEWPORT_RESIZED, [R]. Effective Hz = min(int(config.get("hud.refresh_hz", 10)), HUD_MAX_REFRESH_HZ). Clock/sleep injectable for replay.
§8. BEJSON Schemas
8.1 config/hud_slots.104a.bejson (created PR 1)
{
  "Format": "BEJSON", "Format_Version": "104a", "Format_Creator": "Elton Boehnen",
  "Records_Type": ["hud_slot_descriptor"],
  "Schema_Name": "ModernAgentHudSlots", "Schema_Version": "4.0.0",
  "Fields": [
    {"name": "slot_id", "type": "string"},
    {"name": "router_component_name", "type": "string"},
    {"name": "parent_subsystem_gate", "type": "string"},
    {"name": "mobile_hotkey", "type": "string"},
    {"name": "mobile_label", "type": "string"},
    {"name": "desktop_title", "type": "string"},
    {"name": "telemetry_col_header", "type": "string"},
    {"name": "placeholder_badge", "type": "string"},
    {"name": "default_order", "type": "integer"},
    {"name": "description", "type": "string"}
  ],
  "Values": [
    ["slot.conversation",   "slot_conversation",   "subsystem.event_loop.enabled", "1", "Prompt/Chat",  "Conversation",      "STATE", "ACTV", 1, "Turn prompts, completed responses, tool timeline."],
    ["slot.sessions",       "slot_sessions",       "subsystem.session.enabled",    "2", "Sessions",     "Session Manager",   "SESS",  "ACTV", 2, "In-process switching; read-only TURNS hydration; compact feature-detected."],
    ["slot.engine_router",  "slot_engine_router",  "subsystem.hud.enabled",        "3", "Engine Swap",  "Engine Router",     "ENG",   "ACTV", 3, "Catalog health matrix; IDLE-only core swaps with wrapper re-application."],
    ["slot.gatekeeper",     "slot_gatekeeper",     "subsystem.action.enabled",     "4", "Gate/Approve", "Gatekeeper Queue",  "GATE",  "ACTV", 4, "Request-bound y <nonce> approvals for HIGH-risk actions."],
    ["slot.context_bubble", "slot_context_bubble", "subsystem.provider.enabled",   "5", "Ctx Bubble*",  "Context Bubble",    "CTX",   "STGD", 5, "Staged: config/context_bubble.105a.bejson (7 allotments) + bubble_state.json."],
    ["slot.job_runner",     "slot_job_runner",     "subsystem.hud.enabled",        "6", "Jobs/Ext*",    "Jobs & Extensions", "JOBS",  "STGD", 6, "Staged: lib/Job sequential runner + lib/AI_Extensions toggles."],
    ["slot.subagents",      "slot_subagents",      "subsystem.hud.enabled",        "7", "Subagents*",   "Subagent Board",    "SUB",   "STGD", 7, "Staged: subagent workers + delegated capability token badges."],
    ["slot.mfdb_logs",      "slot_mfdb_logs",      "subsystem.storage.enabled",    "8", "MFDB/Logs*",   "Shards & Logs",     "SHARD", "STGD", 8, "Staged: MFDB 1.40 (db) + 1.31 (cognitive), gate status, redacted logs."],
    ["slot.config_gates",   "slot_config_gates",   "subsystem.hud.enabled",        "9", "Config Gates", "Config Gates",      "CFG",   "ACTV", 9, "Read-only gate inspector; secrets redacted via SECRET_MARKERS + HudRedactor."]
  ]
}

8.2 config/profiles/hud_interactive.104a.bejson (PR 0)
Exact Runtime_Profile_Overlay schema of baseline_v1 (3 string columns). Loaded only when --hud resolves to an interactive TTY engine, via the type-coercing overlay loader (§11.4). baseline_v1.104a.bejson is byte-stable (I12). Full artifact in §13.3.
8.3 Replay ledger — registered entity (D14, H9 closed)
data/logs/hud_replay_<session_uuid>.105a.bejson, Format 105a, written through entity_documents.append_row + verify_document + repo atomic writer. Never bespoke digests.
Append to generate_schema_registry.py ENTITY_DEFINITIONS (the only place raw field literals live) and regenerate/patch config/schema_registry.104a.bejson in the same PR:
("hud_replay", "shard", "event", "HUDREPLAY", "HudReplayLedger", [
    ("ts_utc", "string", "", ""),
    ("seq", "integer", "", ""),
    ("session_uuid", "string", "", ""),
    ("tier_origin", "string", "", ""),
    ("type", "string", "", ""),
    ("agent_state", "string", "", ""),
    ("status_enum", "string", "", ""),
    ("confidence_enum", "string", "", ""),
    ("payload_json", "string", "", ""),
]),

Resulting columns: event_ts_utc, event_seq, event_session_uuid, event_tier_origin, event_type, event_agent_state, event_status_enum, event_confidence_enum, event_payload_json, event_row_sha256_digest — satisfies both the <prefix>_<suffix> law and DIGEST_FIELD_SUFFIX. Document headers: Session_Identifier, Shard_Kind="HUDREPLAY", Shard_Sequence_Index=1, Shard_Previous_SHA256="", Shard_Sealed=False. Written directly (not via ShardWriter/shard_index); test_tc_core_105_04 iterates entities dynamically — registration is test-safe.
Gap semantics (H7/I14): queue overflow → bus increments dropped_event_count, emits best-effort hud.bus_dropped marker (payload={"dropped_count": n, "seq_gap": [first, last]}); ledger persists marker rows. Replay validates per-row digests always; seq gaps legal only where a preceding marker covers them → else E585.
8.4 Engine catalog additions (19 rows → 46 total)
Appended idempotently by patch_hud_config_104a.py --catalog (§13.2). IDs follow <subsystem>.<component>.<strategy>:
| engine_id | component | class (under agent_core.engines.hud.) | role / status |
|---|---|---|---|
| hud.bus.async_ring | telemetry_bus | …engine_hud_bus_async.AsyncRingTelemetryBusEngine | engine / active_baseline |
| hud.renderer.headless_cli | renderer_headless | …engine_hud_headless_cli.HeadlessCliHudEngine | engine / active_baseline |
| hud.renderer.mobile_tuipref | renderer_mobile | …engine_hud_mobile_tuipref.MobileTuiPrefHudEngine | engine / active_baseline |
| hud.renderer.desktop_decstbm | renderer_desktop | …engine_hud_desktop_decstbm.DesktopDecstbmHudEngine | engine / active_baseline |
| hud.renderer.desktop_textual | renderer_desktop_textual | …engine_hud_desktop_textual.DesktopTextualHudEngine | engine / opt_in_available |
| hud.slot.placeholder | slot_placeholder | slots.…slot_placeholder.PlaceholderSlotEngine | engine / active_baseline |
| hud.slot.conversation … hud.slot.config_gates (9) | slot_* | slots.…slot_<name>.<Name>SlotEngine (placeholder until promoted) | engine / active_baseline |
| hud.wrap.session | session.session_manager | wrappers.…engine_hud_wrap_session.SessionTelemetryWrapper | wrapper / opt_in_available |
| hud.wrap.provider | provider.provider_transport | wrappers.…engine_hud_wrap_provider.ProviderTelemetryWrapper | wrapper / opt_in_available |
| hud.wrap.tool | action.tool_executor | wrappers.…engine_hud_wrap_tool.ToolTelemetryWrapper | wrapper / opt_in_available |
| hud.wrap.orchestrator | event_loop.orchestrator | wrappers.…engine_hud_wrap_orchestrator.OrchestratorTelemetryWrapper | wrapper / opt_in_available |
§9. Terminal Rendering — Formatting Utility & Measured Wireframes
9.1 Zero-drift width utility (M1 fixed) — agent_core/hud/lib_bejson_modern_agent_hud_formatting.py
Two Rev 2 defects closed: Mn/Me zero-width categories (VS16, Indic marks) counted as width 1; clip dropped combining marks instead of preserving them.
import re
import unicodedata

ANSI_ESCAPE_RE = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[78])")
_ZERO_WIDTH_CATEGORIES = frozenset({"Mn", "Me", "Cc", "Cf"})

def strip_ansi(text: str) -> str:
    return ANSI_ESCAPE_RE.sub("", text)

def _char_width(ch: str) -> int:
    if unicodedata.category(ch) in _ZERO_WIDTH_CATEGORIES:
        return 0
    return 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1

def visible_width(text: str) -> int:
    return sum(_char_width(ch) for ch in strip_ansi(text))

def clip_visible(text: str, max_cols: int, ellipsis: str = "..") -> str:
    plain = strip_ansi(text).replace("\r", " ").replace("\n", " ")
    if visible_width(plain) <= max_cols:
        return plain
    ell_w = visible_width(ellipsis)
    target = max(0, max_cols - ell_w)
    out, acc = [], 0
    for ch in plain:
        w = _char_width(ch)
        if w == 0:
            if out:                      # preserve accents/marks attached to kept base chars
                out.append(ch)
            continue
        if acc + w > target:
            break
        out.append(ch)
        acc += w
    return "".join(out) + (ellipsis if max_cols >= ell_w else "")

def pad_visible(text: str, width: int, align: str = "left") -> str:
    clipped = clip_visible(text, width)
    pad = max(0, width - visible_width(clipped))
    if align == "right":
        return (" " * pad) + clipped
    if align == "center":
        left = pad // 2
        return (" " * left) + clipped + (" " * (pad - left))
    return clipped + (" " * pad)

Known limitation (documented, tested): ZWJ emoji sequences count per-component. Law 6: clip/pad plain text before ANSI wrapping — these helpers strip ANSI by design. Unit tests: "✓\ufe0f", Devanagari, CJK, ZWJ family, pad_visible alignment at exact widths.
9.2 Machine-measured wireframes (M2 closed — D15 fixture law)
Measured, not hand-typed: 17/17 main lines ≤57; rules exactly 57, zero lead; strip rows 54; submenu frame exactly 44; all submenu lines ≤46. test_hud_03 fixtures are generated from these constants.
Palette: RED_TRUECOLOR="\033[38;2;222;38;38m" (#DE2626), RED_FALLBACK="\033[1;31m", BOLD_WHITE="\033[1;37m", DIM_GRAY="\033[90m", RESET="\033[0m".
Main mobile dashboard (max 57):
=========================================================
  MODERN AGENT HUD [105a]         MODE:MOBILE | SESS:7f3a
---------------------------------------------------------
    [ Selected: 7f3a | Gemini_3_6_Flash | IDLE ]
 - S) Select  - A) Action  - M) Desktop  - X) Exit
---------------------------------------------------------
  STATE   ENG     CTX   LOOP  JOBS  SUB   GATE   SHARD
  IDLE    aicore  42%   0/16  STGD  STGD  ARMED  0001
---------------------------------------------------------
  [*] Ready. 5 active slots, 4 staged placeholders.
=========================================================
  [1] Prompt/Chat   [2] Sessions      [3] Engine Swap
  [4] Gate/Approve  [5] Ctx Bubble*   [6] Jobs/Ext*
  [7] Subagents*    [8] MFDB/Logs*    [9] Config Gates
  [R] Refresh       [M] Desktop HUD   [Q] Quit Clean
=========================================================
 Action > _

44-col drill-down submenu (per-line ≤46):
============ ENGINE SWAP [44-COL] ==========
 [ Selected: provider.transport ]
- S) Select - A) Apply - B) Back - X) Exit
--------------------------------------------
 ID  ENGINE                       STATUS
 1)  AiCoreGeminiRestTransport    ACTIVE
 2)  StdlibGeminiRestTransport    READY
--------------------------------------------
 [✓] ENGINE HEALTH CHECK PASSED
============================================
Choice > _

Gate prompt (≤57):
  [!] HIGH: bash — rm build/ (workspace-confined)
  Approve? y 4f9 / n   (armed 0.3s | 10s limit)

9.3 Mobile engine mechanics
tty.setcbreak(stdin_fd) (ISIG preserved → Ctrl+C fires SIGINT), loop.add_reader(stdin_fd, …), engine-owned MobileInputBuffer re-rendered at the bottom of every \033[2J\033[H frame. Non-termios streams: pause background redraws while awaiting a line. Prompt transition None → pending: clear buffer + termios.tcflush(stdin_fd, termios.TCIFLUSH).
9.4 Desktop DECSTBM & optional Textual
Sequence: \033[?2026h → \0337 → 3-row header (rows 1–3) + 15-cell context meter (█▓▒░·; RED ≥90%, YELLOW ≥60%, WHITE <60%) → \033[4;{H-3}r → 3-row sticky chrome (H-2 divider/alert, H-1 single-line │ bar at W≥120 or two-line ╭─/╰─ at 80≤W<120, H prompt) → \0338 → \033[?2026l. OSC 0 title when hud.osc_title_enabled=true. health_check() requires cols ≥ 80 AND rows ≥ 12 — short terminals fall back to mobile via .fallbacks.
Textual: health_check() = find_spec("textual") + version ≥ HUD_TEXTUAL_MIN_VERSION (8.0.0; recommended pin 8.2.8) + alt_screen_mode != "never" + cols ≥ 100. Launch inside hud_start() via asyncio.create_task(self._app.run_async(inline=False)) — never App.run(). TCSS: #000000 / #FFFFFF / #DE2626. Fallbacks: desktop → mobile → headless.
9.5 Headless
DIVIDER_49 narrative via sys.stdout.write(...) + flush (I2). --hud-format ndjson: one redacted JSON line per event. Diagnostics → stderr. Confirmations reaching headless while the interactive overlay is active return "DECLINED" immediately; default headless policy untouched.
§10. Acyclic Wiring & Startup Order (run_agent.py, I6)
 * ModularConfig.from_file(); if resolved viewport is interactive TTY → merge hud_interactive overlay via with_overlay_file() (§11.4). Precedence: CLI > overlay > config.
 * ComponentRouter(config) → resolve hud.telemetry_bus → router.set_wrapper_context(telemetry_bus=bus) → construct HudConfirmationBridge(bus, interactive_enabled, timeout_seconds=float(config.get("gatekeeper_confirmation_timeout_seconds", 10.0))).
 * Tiers 1–4: compose_storage_stack, compose_process_stack, compose_session_stack, compose_provider_stack — signatures unchanged; no telemetry_bus kwargs anywhere (I1). Wrapper config rows attach observation at resolve time via the context.
 * Tier 5: compose_action_stack(router, storage_stack, process_stack, decision_callback=confirmation_bridge.decision_callback).
 * Tier 6: compose_event_loop_stack(...) — unchanged.
 * Tier 7: compose_hud_stack(router, config, storage_stack, session_stack, provider_stack, action_stack, orchestrator, bridge) → constructs HudReplayLedger(storage_stack) and bus.subscribe(ledger.append_event) (bus resolved at step 2 performs no I/O; pre-attach events flush from the ring on attach), HudSlotRegistry, RenderScheduler, HudController; starts the active renderer.
PR 1 wires minimal --hud {headless,auto} (auto→headless until PR 2/3) + bridge callback. PR 4 adds the full flag surface (--hud {auto,mobile,desktop,desktop-textual,headless}, --hud-format, --alt-screen, --hud-replay, --strict-hud) preserving the real existing argparse set. No flag → exact legacy loop (E580 path).
§11. Mechanics — Wrappers, Bridge, Bus, Guard, Sessions
11.1 Router & switcher diffs (C2/C3/H11 — exact)
lib_bejson_modern_agent_component_router.py:
# __init__ addition:
self._wrapper_context: Dict[str, Any] = {}

def set_wrapper_context(self, **context) -> None:
    self._wrapper_context.update(context)

def _wrappers_active_for_hud(self) -> bool:
    return (self.config.subsystem_enabled("hud")
            and "telemetry_bus" in self._wrapper_context)

def _apply_wrappers(self, instance, subsystem_name, component_name, interface):
    for wrapper_path in self.config.component_wrappers(subsystem_name, component_name):
        if wrapper_path.startswith("agent_core.engines.hud.") and not self._wrappers_active_for_hud():
            continue                                            # kill switch / no-context guard
        wrapper_class = self._load_validated_class(wrapper_path, interface)
        instance = wrapper_class(inner=instance, config=self.config, **self._wrapper_context)
    return instance

resolve() replaces its inline wrapper loop with instance = self._apply_wrappers(instance, subsystem_name, component_name, interface).
lib_bejson_modern_agent_engine_switcher.py — after the candidate health check passes:
wrapped_instance = self.router._apply_wrappers(
    candidate_instance, subsystem_name, component_name, interface)
...
self.router.reset(subsystem_name, component_name)
self.router._instances[cache_key] = wrapped_instance
# teardown: previous_instance is the WRAPPED instance; wrapper.close() delegates to inner.close()
...
return wrapped_instance

With no wrappers configured (all existing tests), _apply_wrappers returns the candidate unchanged — test_taxonomy_migration_parity type-name assertions stay green.
CognitiveToolExecutorWrapper: def __init__(self, inner, gatekeeper=None, config_dir=None, base_dir=None, config_manager=None, config=None, **ignored) — behavior otherwise identical; Phase 14 tests unaffected.
Wrapper emission points:
| Wrapper | Wraps | Emits |
|---|---|---|
| SessionTelemetryWrapper | transition_state, create_session | session.state_changed, session.created |
| ProviderTelemetryWrapper | complete | turn.started (dispatch), provider.token_metrics |
| ToolTelemetryWrapper | execute | action.tool_started/output/completed |
| OrchestratorTelemetryWrapper | run_turn | turn.started/completed |
Confirmation events come from the bridge — no gatekeeper wrapper needed.
class _HudTelemetryWrapperBase:                    # shared base in engines/hud/wrappers/
    def __init__(self, inner, config=None, telemetry_bus=None, **ignored):
        self._inner = inner
        self._bus = telemetry_bus
    def _emit(self, event_type: str, payload: Mapping[str, Any], session_uuid: str, tier: str) -> None:
        if self._bus is None:
            return
        try:
            self._bus.emit_nowait(HudEvent(0.0, "", 0, session_uuid, tier, event_type, payload=payload))
        except Exception:
            pass                                   # failure-proof: never raises / blocks / alters returns
    def health_check(self):  return self._inner.health_check()
    def capabilities(self):  return self._inner.capabilities()
    def close(self):         return self._inner.close()

11.2 Confirmation bridge (M1 closed — pseudocode)
class HudConfirmationBridge:
    def __init__(self, bus, interactive_enabled: bool, timeout_seconds: float):
        self._bus = bus
        self._interactive_enabled = interactive_enabled
        self.timeout_seconds = timeout_seconds
        self._pending: Dict[str, _PendingEntry] = {}      # request_id -> entry (M1: not scalar)
        self._active_session_uuid = ""

    def set_active_session(self, session_uuid: str) -> None:
        self._active_session_uuid = session_uuid          # called by HudController on session.selected/created

    async def decision_callback(self, action_request, assessment) -> str:
        if not self._interactive_enabled:
            return HUD_CONFIRM_RESULT_DECLINED            # fail-closed headless fallback
        request_id = secrets.token_hex(8)                 # fresh — never call_identifier
        nonce = hashlib.sha256(request_id.encode("utf-8")).hexdigest()[:HUD_CONFIRM_NONCE_HEX_LEN]
        now = time.monotonic()
        future = asyncio.get_running_loop().create_future()
        entry = _PendingEntry(request_id, action_request.session_uuid, future, nonce,
                              tool_name=action_request.tool_name,
                              risk_level=str(assessment.risk_level),
                              reason=str(assessment.reason),
                              sanitized_args_preview=self._redactor.redact_text(str(action_request.arguments))[:240],
                              arm_after=now + HUD_CONFIRM_ARMING_DELAY_SEC,
                              deadline=now + self.timeout_seconds)
        self._pending[request_id] = entry
        self._emit(HUD_EVENT_CONFIRM_REQUESTED, {         # immediate-flush event
            "request_id": request_id, "confirm_nonce": nonce,
            "session_uuid": entry.session_uuid, "tool_name": entry.tool_name,
            "risk_level": entry.risk_level, "reason": entry.reason,
            "sanitized_args_preview": entry.sanitized_args_preview,
            "arm_after_monotonic": entry.arm_after, "deadline_monotonic": entry.deadline,
        })
        try:
            return await asyncio.wait_for(future,
                                          self.timeout_seconds + HUD_CONFIRM_GUARD_MARGIN_SEC)
        except asyncio.TimeoutError:
            self._resolve(request_id, HUD_CONFIRM_RESULT_TIMEOUT, status="TIMEOUT")
            return HUD_CONFIRM_RESULT_TIMEOUT
        except asyncio.CancelledError:
            self._resolve(request_id, None, status="CANCELLED")
            raise                                         # M1: cancellation MUST propagate

    def set_interactive_enabled(self, enabled: bool) -> None:
        self._interactive_enabled = enabled
        if not enabled:                                   # degrade hook: fail closed fast
            for request_id in list(self._pending):
                self._resolve(request_id, HUD_CONFIRM_RESULT_DECLINED, status="DECLINED")

    def submit_operator_input(self, raw_input: str) -> Optional[str]:
        entry = self._focused_pending()                   # active session's newest pending, else newest overall
        if entry is None:
            return None
        text = raw_input.strip().lower()
        if text in ("n", "no"):
            self._resolve(entry.request_id, HUD_CONFIRM_RESULT_DECLINED, status="DECLINED")
            return HUD_CONFIRM_RESULT_DECLINED
        if text in (f"y {entry.nonce}", f"yes {entry.nonce}"):
            if time.monotonic() < entry.arm_after:
                self._feedback_error("too early — prompt is still arming")
                return None
            self._resolve(entry.request_id, HUD_CONFIRM_RESULT_APPROVED, status="APPROVED")
            return HUD_CONFIRM_RESULT_APPROVED
        self._feedback_error(f"ignored; approve with: y {entry.nonce}")
        return None

    def _resolve(self, request_id: str, result: Optional[str], status: str) -> None:
        entry = self._pending.pop(request_id, None)       # clears pending_confirmation always
        if entry is None:
            return
        if result is not None and not entry.future.done():
            entry.future.set_result(result)
        self._emit(HUD_EVENT_CONFIRM_RESOLVED,
                   {"request_id": request_id, "status": status})

Dispatcher interaction: PolicyConfirmationDispatcher wraps the callback in its own wait_for(timeout) (single timeout owner). On dispatcher timeout or orchestrator.cancel_turn, cancellation reaches the bridge → CancelledError branch emits CANCELLED, clears pending, re-raises → the turn ends CANCELLED with a CANCELLED audit row, never FAILED/E565.
11.3 Bus mechanics (H7/I14)
 * emit_nowait: redact → wrap payload MappingProxyType → bus stamps ts/seq (bus-owned monotonic counter) → enqueue. Off-loop callers (REST asyncio.to_thread workers, logging threads) marshal via loop.call_soon_threadsafe; RuntimeError (loop closed) → return False. Never blocks.
 * Queue full: increment dropped_event_count, record gap range, best-effort hud.bus_dropped marker when space frees. drain() delivers events and markers to subscribers in seq order; reducer + ledger both consume.
 * 10k-burst test asserts: no block, bounded memory, drop accounting exact, ledger gaps always marker-covered.
11.4 Overlay loader (M3c — additive on ModularConfig)
def with_overlay_file(self, overlay_path: Path) -> "ModularConfig":
    document = core_load_file(str(overlay_path))
    field_map = core_get_field_map(document)
    merged = dict(self._settings)
    for row in document["Values"]:
        key = str(row[field_map["setting_name"]])
        merged[key] = self._coerce_overlay_value(key, merged.get(key), row[field_map["setting_value"]])
    return ModularConfig(merged, discriminators=self._discriminators)

@staticmethod
def _coerce_overlay_value(key: str, existing: Any, value: Any) -> Any:
    if isinstance(existing, bool):
        if isinstance(value, bool):
            return value
        if isinstance(value, str) and value.strip().lower() in ("true", "false"):
            return value.strip().lower() == "true"
        raise AgentError(f"overlay value for {key!r} cannot coerce to bool", E_AGENT_HUD_CAPABILITY_UNSUPPORTED)
    if isinstance(existing, int) and not isinstance(existing, bool):
        try:
            return int(str(value))
        except ValueError as exc:
            raise AgentError(f"overlay value for {key!r} cannot coerce to int", E_AGENT_HUD_CAPABILITY_UNSUPPORTED) from exc
    if isinstance(existing, float):
        try:
            return float(str(value))
        except ValueError as exc:
            raise AgentError(f"overlay value for {key!r} cannot coerce to float", E_AGENT_HUD_CAPABILITY_UNSUPPORTED) from exc
    if isinstance(existing, list) and isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError as exc:
            raise AgentError(f"overlay value for {key!r} cannot coerce to list", E_AGENT_HUD_CAPABILITY_UNSUPPORTED) from exc
    return value

hud_interactive sets only gatekeeper_auto_approve_up_to="MEDIUM" (string→string, passthrough). Coercion exists so no future overlay can reintroduce B1.
11.5 ComponentInitArgsFactory (H10)
Lives in agent_core/hud/ (SPI + config imports only; live stacks injected). Mirrors composer kwarg construction so slot [3] can call EngineSwitchCoordinator.swap(..., **factory.kwargs_for(subsystem, component)):
| Component | kwarg source |
|---|---|
| provider.provider_transport | credential_resolver=provider_stack.credential_resolver + config caps (same keys as compose_provider_stack) |
| session.session_manager | registry/shard_store/audit/state_machine/inspector from storage+session stacks |
| action.tool_executor | gatekeeper/containment from action stack, supervisor from process stack, atomic_writer from storage |
| process.process_recorder | shard_store/registry from storage |
| event_loop.orchestrator | all stack refs + data_root |
11.6 TerminalGuard & SIGINT chaining (D12)
 * Capture termios.tcgetattr once; idempotent restore() emits \033[r\033[?1049l\033[?25h\033[0m\n + termios restore. Hooked to atexit, try/finally, chained sys.excepthook. Never couples to /proc.
 * Signals via signal.signal(sig, chained), capturing signal.getsignal(sig) before installation (does not clobber orchestrator loop handlers). Chained handler: restore terminal → SIGINT: double-press within HUD_DOUBLE_INTERRUPT_WINDOW_SEC while IDLE → quit; else controller on_interrupt (cancel active turn); other signals → delegate to prior handler if callable.
 * Coroutine scheduling from the handler via loop.call_soon_threadsafe.
11.7 Sessions (D13/H2)
 * PR 2: switching restricted to in-process sessions. Transcript hydration read-only via shard_store.load_shards(sid, "TURNS") (role map USER/MODEL/TOOL; blob spill read from data/sessions/<uuid>/blobs/<sha>). compact_session feature-detected: try/except NotImplementedError → "unsupported by active engine" badge.
 * PR 4: non-duplicating resume + guard:
async def open_session(self, session_uuid=None, environment=None):
    if session_uuid and self._session_exists_on_disk(session_uuid):
        raise AgentError(f"session {session_uuid} exists; use resume_session",
                         E_AGENT_SESSION_ISOLATION_BREACH)
    ...  # existing create path unchanged

async def resume_session(self, session_uuid: str) -> SessionStateContext:
    ctx = self.session_manager.get_session(session_uuid)         # hydrates from registry
    self._session_workspaces[session_uuid] = self.workspace_for_session(session_uuid)
    self._session_messages[session_uuid] = self._hydrate_messages_from_turns(session_uuid)
    return ctx

Regression test: open_session(existing_uuid) raises the typed error; registry record_uuid set stays duplicate-free (E93 never reachable via HUD).
11.8 Logging bridge
HudLoggingBridgeHandler(logging.Handler): on interactive start detach StreamHandlers bound to stdout/stderr from root; route redacted single-line records through the bus (thread-safe per §11.3); restore originals on hud_stop()/crash. run_agent.main() keeps logging.basicConfig(stream=sys.stderr) for the legacy path.
11.9 Replay
--hud-replay: load ledger → verify_document (Core integrity + per-row digests) → seq continuity with marker-covered gaps only → drive reduce_hud_state with recorded ts → RenderScheduler in virtual-clock/unthrottled mode → render via target engine. Tamper or unmarked gap → E585, exit 20.
§12. File-by-File Build Matrix & Test Acceptance (PR 0–PR 4)
Gates run python3 -m unittest discover -s dev/tests -p "test_*.py". I2 applies to every new file in every PR.
| PR | Create / Update | Acceptance Gate |
|---|---|---|
| 0 | dev/hud_decisions.md (D1–D15), dev/tools/patch_hud_config_104a.py (§13.2), config/profiles/hud_interactive.104a.bejson | D1 reconciled; patcher self-test passes on its own False defaults (C1 regression); --verify/--repair heals stringified booleans; native-type assertion subsystem_enabled("hud") is True; overlay type-coercion test (M3c); 580–599 + 760–779 verified free in real Libraries_105 ledger; sync window/range update + dry-run diff; .fallbacks wire encoding confirmed; D1–D15 signed. (Textual, atomic-writer, switcher-filename, ModularConfig-signature, shard-kind checks: already closed — §2.2) |
| 1 | Create: HUD SPI; agent_core/hud/{capabilities,redactor,reducer,confirmation_bridge,slot_registry,terminal_guard,logging_bridge}.py; engines/hud/{bus_async,headless_cli}.py; engines/hud/wrappers/ (4); engines/hud/slots/placeholder.py; registry/…hud_composer.py; config/hud_slots.104a.bejson; test_hud_01_constants_and_gates.py, test_hud_02_bus_reducer_confirm.py. Update (enumerated): errors (MAXIMUM=599, docstring); constants (§4.3); config via patcher (46 rows); catalog (+19→46); test_taxonomy_migration_parity.py (38 enumerated; baseline_v1 stays 23 byte-stable); test_phase10 (520–599); test_engine_import_boundaries.py (+"hud", recursive over engines/hud/ incl. wrappers/slots); router (_wrapper_context, set_wrapper_context, _apply_wrappers + guard); switcher (re-wrap); CognitiveWrapper (config=None, **ignored); ModularConfig.with_overlay_file; run_agent.py (minimal `--hud headless | auto`, bus context attach, bridge callback) |
| 2 | Create: hud_formatting.py (§9.1); engine_hud_mobile_tuipref.py; 5 active slot engines; test_hud_03_mobile_tuipref_compliance.py. Update: --promote-active-slots (5 impl flips; count stays 38); in-process switching + TURNS hydration; compact feature-detect | \033[2J\033[H prefix; machine-measured fixtures: rules exactly 57 zero-lead, all main lines ≤57, strip rows 54 (D15 fixture law — M2); submenu ≤46 on 44 frame; strip-scoped no-Key: Value | linter; Law 3 casing; MobileInputBuffer survives 20 background redraws; TerminalGuard.restore(); Mn/Me/VS16/ZWJ width tests; GATED>STGD>live badge precedence |
| 3 | Create: engine_hud_desktop_decstbm.py, engine_hud_desktop_textual.py (pin textual==8.2.8), test_hud_04_desktop_hud_engines.py | DECSTBM margins + \0337/\0338; 15-cell meter at 0/59/60/89/90/100%; W=100 vs W=130; rows<12 → mobile fallback; textual-absent fallback; <16 ms p95 render; 50 ms ESC/Alt disambiguation test |
| 4 | Create: hud_controller.py, hud_replay.py, test_hud_05_hotswap_and_logging.py, test_hud_06_replay_and_placeholders.py. Update: full CLI surface preserving real flags; exit_code_for + dynamic show_engines; resume_session + open_session guard + duplicate-UUID regression test; schema_registry + generate_schema_registry.py (hud_replay); ComponentInitArgsFactory; doc-sync ledger below; D8 version sync | Mid-turn viewport swap zero drops; core swap E558 mid-turn and re-wraps at IDLE; logging capture/restore; ≤10 Hz; replay determinism via virtual clock + E585 tamper + marker-covered gaps; staged slots [5]–[8] safe; manual Linux/tmux/Termux pass (DECSTBM scrollback, Alt+M, SIGWINCH, ✓ alignment, cbreak) |
PR 4 doc-sync & version ledger: bejson_project.json · run_agent.py (constants + 10102 docstring) · dev/CHECKLIST.md (10101 header; close stale items: MFDB built, rename done, LICENSE done) · dev/change-log.md (correct PKG112 stream_complete overstatement) · dev/security-notes.md (248/257→568/577; Termux nuance — Rev 3 records a full Termux run on 3.14.8, 138/138; the 3.12-specific fix remains unverified on-device) · README.md (phantom CLI removal, real flags, 182-test reality, bubble table vs disk) · FEATURE_MAP.md · docs/technical_overview.md · diagram JSON/HTML (add Tier 7) · RestProviderTransport.DEFAULT_MODEL_NAME 3_8→3_6 · GATE_REGISTRY "14-state"→15 · bubble 115% normalization note · opt-in catalog ID normalization.
§13. Ready-to-Drop-In PR 0 Artifacts
13.1 dev/hud_decisions.md
# Tier 7 HUD — PR 0 Owner Decisions & Baseline Gate (Rev 4)
Status: PENDING_SIGN_OFF | Target: Modern_Agent_Design V10109-PKG114

| ID | Decision | Locked Default | Sign-Off |
|---|---|---|---|
| D1 | Baseline reconciliation | Recorded 182/182 green. Re-run; name Audit #1's sandbox failure if it reproduces, else record sandbox-specific. No assumed failure. | [ ] |
| D2 | Interactive gatekeeper | hud_interactive overlay: gatekeeper_auto_approve_up_to="MEDIUM"; interactive TTY only; headless/CI untouched | [ ] |
| D3 | Discriminators | Reuse SUBSYSTEM/COMPONENT/EXECUTION/SECURITY; test_known_discriminators untouched | [ ] |
| D4 | Config authoring | Rev 4 patcher only; generate_component_config.py deprecated (destructive) | [ ] |
| D5 | Submenu width | Fixed 44-col frame (30–46 law); per-line <= 46 | [ ] |
| D6 | Mobile input | tty.setcbreak + MobileInputBuffer; canonical redraw-pause fallback | [ ] |
| D7 | Anti-typeahead | TCIFLUSH + 350 ms arming + y <sha256(fresh request_id)[:3]>; n declines | [ ] |
| D8 | Version sync | HUD reads constants.PROJECT_VERSION; repo-wide sync PR 4 per full ledger | [ ] |
| D9 | Naming & offset | test_hud_01..06; verify 580–599 AND 760–779 free in Libraries_105 errors.bejson | [ ] |
| D10 | Cognitive visibility | slot.mfdb_logs surfaces cognitive gate, TaskQueue, MFDB 1.40 + 1.31, redacted logs | [ ] |
| D11 | Instrumentation | Wrappers-only with router wrapper-context injection + kill-switch guard (I5); H11 swap re-wrap; CognitiveWrapper config=None, **ignored | [ ] |
| D12 | SIGINT ownership | Chaining TerminalGuard; double Ctrl+C 1.5 s IDLE exit; atexit/finally backstop | [ ] |
| D13 | Session resume | PR 2 in-process + TURNS hydration; PR 4 non-duplicating resume_session + guard | [ ] |
| D14 | Replay storage | Registered hud_replay entity (shard/event/HUDREPLAY/event_row_sha256_digest); shard-kind safety verified | [ ] |
| D15 | Telemetry strip | 2+8/8/6/6/6/6/7/5=54 authoritative; fixture law — rules 57/44 zero-lead, measured fixtures | [ ] |

13.2 dev/tools/patch_hud_config_104a.py (Rev 4 — C1/C3c/M3b closed)
#!/usr/bin/env python3
"""patch_hud_config_104a.py | Rev 4 idempotent additive BEJSON 104a patcher for Tier 7 HUD.
Native JSON types only (gate_enabled is `val is True`). All 9 slot rows, 3 renderer .fallbacks
arrays, 4 core .wrappers rows (merge-append, never silent-skip). verify() checks native types
for every boolean and expected values under --strict-defaults (C1). Writes via the repository
atomic writer. Never touches non-HUD rows. Never run generate_component_config.py. | 10109
"""
from __future__ import annotations
import argparse
import importlib
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))
sys.dont_write_bytecode = True

from agent_core.primitives.lib_bejson_modern_agent_atomic_writer import write_document_atomically  # noqa: E402
from agent_core.primitives.lib_bejson_modern_agent_config import ModularConfig  # noqa: E402

DEFAULT_CONFIG = PROJECT_ROOT / "config" / "config.json"
CATALOG_PATH = PROJECT_ROOT / "config" / "engine_catalog.104a.bejson"
SLOTS_PATH = PROJECT_ROOT / "config" / "hud_slots.104a.bejson"

H = "agent_core.engines.hud."
BUS = H + "lib_bejson_modern_agent_engine_hud_bus_async.AsyncRingTelemetryBusEngine"
HEADLESS = H + "lib_bejson_modern_agent_engine_hud_headless_cli.HeadlessCliHudEngine"
MOBILE = H + "lib_bejson_modern_agent_engine_hud_mobile_tuipref.MobileTuiPrefHudEngine"
DESKTOP = H + "lib_bejson_modern_agent_engine_hud_desktop_decstbm.DesktopDecstbmHudEngine"
TEXTUAL = H + "lib_bejson_modern_agent_engine_hud_desktop_textual.DesktopTextualHudEngine"
PLACEHOLDER = H + "slots.lib_bejson_modern_agent_engine_hud_slot_placeholder.PlaceholderSlotEngine"
WRAP = H + "wrappers.lib_bejson_modern_agent_engine_hud_wrap_"
SLOT = H + "slots.lib_bejson_modern_agent_engine_hud_slot_"

SLOT_COMPONENTS = (
    "slot_conversation", "slot_sessions", "slot_engine_router", "slot_gatekeeper",
    "slot_context_bubble", "slot_job_runner", "slot_subagents", "slot_mfdb_logs",
    "slot_config_gates",
)
# PR 2 promotions (count stays 38; only values flip):
ACTIVE_SLOT_PROMOTIONS = {
    "component.hud.slot_conversation.implementation": SLOT + "conversation.ConversationSlotEngine",
    "component.hud.slot_sessions.implementation": SLOT + "sessions.SessionsSlotEngine",
    "component.hud.slot_engine_router.implementation": SLOT + "engine_router.EngineRouterSlotEngine",
    "component.hud.slot_gatekeeper.implementation": SLOT + "gatekeeper.GatekeeperSlotEngine",
    "component.hud.slot_config_gates.implementation": SLOT + "config_gates.ConfigGatesSlotEngine",
}

# (key, NATIVE value, discriminator, description) — 46 rows:
# 21 infra/execution + 18 slot (9x2) + 3 fallbacks + 4 wrappers
HUD_CONFIG_ROWS = [
    ("subsystem.hud.enabled", True, "SUBSYSTEM", "Master enable gate for Tier 7 HUD."),
    ("component.hud.telemetry_bus.enabled", True, "COMPONENT", "Enable Tier 7 telemetry bus."),
    ("component.hud.telemetry_bus.implementation", BUS, "COMPONENT", "TelemetryBusInterface engine."),
    ("component.hud.renderer_headless.enabled", True, "COMPONENT", "Enable headless HUD."),
    ("component.hud.renderer_headless.implementation", HEADLESS, "COMPONENT", "Headless CLI HUD renderer."),
    ("component.hud.renderer_mobile.enabled", True, "COMPONENT", "Enable Mobile TUI-PREF HUD."),
    ("component.hud.renderer_mobile.implementation", MOBILE, "COMPONENT", "Mobile TUI-PREF HUD renderer."),
    ("component.hud.renderer_desktop.enabled", True, "COMPONENT", "Enable DECSTBM Desktop HUD."),
    ("component.hud.renderer_desktop.implementation", DESKTOP, "COMPONENT", "Stdlib DECSTBM Desktop HUD renderer."),
    ("component.hud.renderer_desktop_textual.enabled", True, "COMPONENT", "Enable optional Textual HUD."),
    ("component.hud.renderer_desktop_textual.implementation", TEXTUAL, "COMPONENT", "Optional Textual Desktop HUD renderer."),
    ("component.hud.slot_placeholder.enabled", True, "COMPONENT", "Enable placeholder slot engine."),
    ("component.hud.slot_placeholder.implementation", PLACEHOLDER, "COMPONENT", "PlaceholderSlotEngine for STGD/unbuilt slots."),
    ("hud.viewport.mode", "auto", "EXECUTION", "Viewport: auto|mobile|desktop|desktop-textual|headless."),
    ("hud.alt_screen_mode", "default", "EXECUTION", "Alt-screen policy: default|always|never."),
    ("hud.color.policy_8_1_accent", "#DE2626", "EXECUTION", "Policy 8.1 red accent hex."),
    ("hud.color.force_16_color", False, "EXECUTION", "Force 16-color ANSI fallback."),
    ("hud.osc_title_enabled", True, "EXECUTION", "Emit OSC 0 window titles in Desktop modes."),
    ("hud.replay_log_enabled", True, "EXECUTION", "Write redacted HudEvents to registered hud_replay ledger."),
    ("hud.refresh_hz", 10, "EXECUTION", "RenderScheduler Hz; clamped to HUD_MAX_REFRESH_HZ."),
    ("hud.strict_tuipref_width_guard", False, "EXECUTION", "Raise E581 on overflow (tests)."),
]
for _slot in SLOT_COMPONENTS:  # all 9 exist from PR 1; staged/unbuilt -> placeholder
    HUD_CONFIG_ROWS.append((f"component.hud.{_slot}.enabled", True, "COMPONENT", f"Enable {_slot}."))
    HUD_CONFIG_ROWS.append((f"component.hud.{_slot}.implementation", PLACEHOLDER, "COMPONENT",
                            f"{_slot} engine (placeholder until promoted)."))
HUD_CONFIG_ROWS += [
    ("component.hud.renderer_mobile.fallbacks", [HEADLESS], "COMPONENT", "Mobile renderer fallback chain."),
    ("component.hud.renderer_desktop.fallbacks", [MOBILE, HEADLESS], "COMPONENT", "Desktop renderer fallback chain."),
    ("component.hud.renderer_desktop_textual.fallbacks", [DESKTOP, MOBILE, HEADLESS], "COMPONENT",
     "Textual renderer fallback chain."),
    ("component.session.session_manager.wrappers", [WRAP + "session.SessionTelemetryWrapper"], "COMPONENT",
     "HUD telemetry wrapper (D11 wrappers-only)."),
    ("component.provider.provider_transport.wrappers", [WRAP + "provider.ProviderTelemetryWrapper"], "COMPONENT",
     "HUD telemetry wrapper (D11)."),
    ("component.action.tool_executor.wrappers", [WRAP + "tool.ToolTelemetryWrapper"], "COMPONENT",
     "HUD telemetry wrapper (D11)."),
    ("component.event_loop.orchestrator.wrappers", [WRAP + "orchestrator.OrchestratorTelemetryWrapper"], "COMPONENT",
     "HUD telemetry wrapper (D11)."),
]

HUD_KEY_PREFIXES = ("subsystem.hud.", "component.hud.", "hud.")
EXPECTED_BOOLEANS = {k: v for k, v, *_ in HUD_CONFIG_ROWS if isinstance(v, bool)}
INTEGER_KEYS = {k for k, v, *_ in HUD_CONFIG_ROWS if isinstance(v, int) and not isinstance(v, bool)}
LIST_KEYS = {k for k, v, *_ in HUD_CONFIG_ROWS if isinstance(v, list)}
HUD_OWNED_KEYS = {k for k, *_ in HUD_CONFIG_ROWS}


def _load(path: Path) -> dict:
    doc = json.loads(path.read_text(encoding="utf-8"))
    if doc.get("Format") != "BEJSON" or doc.get("Format_Version") != "104a":
        raise SystemExit(f"Not a BEJSON 104a file: {path}")
    return doc


def _cols(doc: dict) -> dict:
    return {f["name"]: i for i, f in enumerate(doc["Fields"])}


def apply_rows(doc: dict, repair: bool) -> tuple:
    idx = _cols(doc)
    existing = {row[idx["setting_name"]]: row for row in doc["Values"]}
    added, merged, repaired = [], [], []
    for key, value, disc, desc in HUD_CONFIG_ROWS:
        if key not in existing:
            row = ["" for _ in idx]
            row[idx["setting_name"]] = key
            row[idx["setting_value"]] = value                    # NATIVE bool/int/list/str
            row[idx["description"]] = desc
            row[idx["discriminator"]] = disc
            doc["Values"].append(row)
            added.append(key)
            continue
        row = existing[key]
        cell = row[idx["setting_value"]]
        if key in LIST_KEYS:                                     # C3c: merge-append, never silent-skip
            current = list(cell) if isinstance(cell, list) else []
            missing = [item for item in value if item not in current]
            if missing:
                row[idx["setting_value"]] = current + missing    # dedupe, order-preserving
                merged.append(key)
        elif repair and key in HUD_OWNED_KEYS:                   # heal stringified HUD scalars
            if key in EXPECTED_BOOLEANS and isinstance(cell, str) and cell.strip().lower() in ("true", "false"):
                row[idx["setting_value"]] = cell.strip().lower() == "true"
                repaired.append(key)
            elif key in INTEGER_KEYS and isinstance(cell, str) and cell.strip().isdigit():
                row[idx["setting_value"]] = int(cell.strip())
                repaired.append(key)
    return added, merged, repaired


def verify(path: Path, strict_defaults: bool = False) -> None:
    config = ModularConfig.from_file(path)
    assert config.subsystem_enabled("hud") is True, "subsystem.hud.enabled must be native True"
    for key, expected in EXPECTED_BOOLEANS.items():              # C1: type check for ALL booleans
        actual = config.get(key)
        assert type(actual) is bool, f"{key} must be native bool, got {type(actual).__name__}"
        if strict_defaults:
            assert actual is expected, f"{key} expected {expected}, got {actual}"
    for key in INTEGER_KEYS:
        actual = config.get(key)
        assert isinstance(actual, int) and not isinstance(actual, bool), f"{key} must be native int"
    for comp in ("renderer_mobile", "renderer_desktop", "renderer_desktop_textual"):
        assert config.component_fallbacks("hud", comp), f"{comp} missing .fallbacks"
    impl_count = len([k for k in config._settings if k.endswith(".implementation")])
    assert impl_count == 38, f"expected 38 implementation keys (23 core + 15 HUD), found {impl_count}"


def apply_catalog() -> int:
    doc = _load(CATALOG_PATH)
    idx = _cols(doc)
    existing_ids = {row[idx["engine_id"]] for row in doc["Values"]}
    added = []
    for engine_id, subsystem, component, cls_path, role, status, description in HUD_CATALOG_ROWS:
        if engine_id in existing_ids:
            continue
        values = {
            "engine_id": engine_id, "subsystem": subsystem, "component": component,
            "class_path": cls_path, "implementation": cls_path, "role": role,
            "platforms": "linux,termux,macos", "status": status, "description": description,
        }
        row = ["" for _ in idx]
        for col_name, col_idx in idx.items():
            if col_name in values:
                row[col_idx] = values[col_name]
        doc["Values"].append(row)
        added.append(engine_id)
    if added:
        write_document_atomically(CATALOG_PATH, doc)
    print(f"Catalog added: {len(added)} (total expected 46)")
    return 0


def apply_slots_manifest() -> int:
    if SLOTS_PATH.exists():
        doc = _load(SLOTS_PATH)
        slot_ids = {row[0] for row in doc["Values"]}
        missing = {f"slot.{name.removeprefix('slot_')}" for name in SLOT_COMPONENTS} - slot_ids
        if missing:
            raise SystemExit(f"hud_slots manifest missing slot_ids: {sorted(missing)}")
        print("hud_slots manifest present and complete.")
        return 0
    write_document_atomically(SLOTS_PATH, HUD_SLOTS_MANIFEST)    # §8.1 document, verbatim
    print(f"Wrote {SLOTS_PATH}")
    return 0


def promote_slots(doc: dict) -> list:
    idx = _cols(doc)
    flipped = []
    for row in doc["Values"]:
        key = row[idx["setting_name"]]
        if key in ACTIVE_SLOT_PROMOTIONS:
            target = ACTIVE_SLOT_PROMOTIONS[key]
            module, _, cls = target.rpartition(".")
            getattr(importlib.import_module(module), cls)        # fail closed if not importable
            if row[idx["setting_value"]] != target:
                row[idx["setting_value"]] = target
                flipped.append(key)
    return flipped


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Rev 4 additive HUD config patcher (native types).")
    ap.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--repair", action="store_true", help="heal stringified HUD booleans/ints")
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--strict-defaults", action="store_true", help="verify expected default values too")
    ap.add_argument("--catalog", action="store_true", help="append 19 HUD catalog rows idempotently")
    ap.add_argument("--slots", action="store_true", help="write/verify config/hud_slots.104a.bejson")
    ap.add_argument("--promote-active-slots", action="store_true", help="PR 2: flip 5 slot implementations")
    args = ap.parse_args(argv)

    if args.catalog:
        return apply_catalog()
    if args.slots:
        return apply_slots_manifest()
    if args.verify:
        verify(args.config, strict_defaults=args.strict_defaults)
        print(f"VERIFY OK: {args.config}")
        return 0

    doc = _load(args.config)
    added, merged, repaired = apply_rows(doc, repair=args.repair)
    flipped = promote_slots(doc) if args.promote_active_slots else []
    print(f"Adding: {len(added)} | Merge-appended: {len(merged)} | Repaired: {len(repaired)} | Promoted: {len(flipped)}")
    if args.apply and (added or merged or repaired or flipped):
        write_document_atomically(args.config, doc)              # repo atomic writer: fsync + dir fsync + mode
        verify(args.config, strict_defaults=args.strict_defaults) # post-apply: respect --strict-defaults
        print(f"Patched atomically + verified: {args.config}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

HUD_CATALOG_ROWS and HUD_SLOTS_MANIFEST are the §8.4 table and §8.1 document embedded verbatim as module constants (mechanical data; omitted here for brevity but mandatory in the shipped file).
13.3 config/profiles/hud_interactive.104a.bejson
{
  "Format": "BEJSON", "Format_Version": "104a", "Format_Creator": "Elton Boehnen",
  "Records_Type": ["Runtime_Profile_Overlay"],
  "Fields": [
    {"name": "setting_name", "type": "string"},
    {"name": "setting_value", "type": "string"},
    {"name": "description", "type": "string"}
  ],
  "Values": [
    ["gatekeeper_auto_approve_up_to", "MEDIUM",
     "Interactive HUD: HIGH-risk actions surface in the confirmation bridge; CRITICAL stays hard-denied. Loaded only for interactive TTY viewports (D2)."]
  ]
}

§14. Post-HUD Feature Ingestion Playbook (Zero Renderer Edits)
Worked example (lib/Job):
 * Emit: bus.emit_nowait(HudEvent(0.0, "", 0, sid, "T6", HUD_EVENT_SLOT_UPDATED, payload={"slot_id": "slot.job_runner", "badge": "2/5", "summary_lines": [...]})) — bus stamps ts/seq, redacts, wraps payload.
 * Reduce: project the new immutable slice in reduce_hud_state().
 * Implement: agent_core/engines/hud/slots/lib_bejson_modern_agent_engine_hud_slot_job_runner.py (HudPanelSlotInterface); catalog it via --catalog extension row.
 * Flip: point component.hud.slot_job_runner.implementation at the new engine (native types; extend ACTIVE_SLOT_PROMOTIONS), update the enumerated HUD set in the parity test intentionally, re-run test_hud_03 + parity.
§15. Verification Status Register
| Category | Items |
|---|---|
| Closed (evidence on disk/PyPI) | atomic writer symbols · engine_switcher.py filename · ModularConfig.__init__ signature · hud_replay shard-kind consumer safety · textual 8.2.8 pin + run_async(inline=False) |
| Open (PR 0 execution-only) | lib/ contents + VENDOR_MANIFEST 90-file parity · Libraries_105 errors.bejson freedom of 580–599 and 760–779 · identity of Audit #1's sandbox failure (D1) · live Termux behavior incl. optional pip install textual==8.2.8 on-device |
| Conceded & baked in | C1 verify/False defaults · C2 bus injection · C3 kill switch + baseline guarantee + merge-append · M1 cancellation/pendings/degrade · M2 measured fixtures · M3b literal paths + implemented modes · M3c overlay coercion |
Sign-off: Rev 4 consolidated plan complete and internally lockstep — counts (38/46), errors (580–586/587-reserved, 520–599), strip geometry (54 within 57), fixture law (rules 57/44 zero-lead), D1–D15, I1–I14, and the three-file intentional test-edit list are consistent across every section. PR 0 starts with §13 artifacts + the D1–D15 gate; nothing lands in agent_core/ before sign-off.



auditor footnote:


Modern_Agent_Design — Tier 7 HUD Full-Spectrum Integration Plan (Consolidated Rev 4)
Document:        Modern_Agent_HUD_Integration_Plan_Rev4_Consolidated.md
Role:            Single-document plan — Architecture, Decisions, Roadmap (Part 1) +
                 Engineering Spec, Schemas, Drop-In Artifacts (Part 2)
Revision:        4 (supersedes Rev 2 & Rev 3 parts in full)
Closes:          Audit V2 (B1–B6, H1–H11, M1–M12) · Audit V3 (C1–C3, M1–M4) · textual external check
Target Codebase: Modern_Agent_Design — bejson_project.json: V10109-PKG114
                 run_agent.py: PROJECT_VERSION="10109" / PACKAGE_VERSION="113" (docstring stale 10102 — PR 4 sync)
Baseline Suite:  python3 -m unittest discover -s dev/tests -p "test_*.py"
                 Recorded ground truth: 182/182 green (PKG114 change-log + project file).
                 Audit #1's "1 failure" was a sandbox run — reconciled per D1, never assumed.
Target Runtime:  Linux (POSIX) & Android Termux ARM64, Python >= 3.10
                 (stdlib-only baseline; optional textual==8.2.8 — PyPI-verified June 2026, py >=3.9)
Audit Status:    CLOSED against PKG114 disk state. Build against this document only.

§1. Architectural Vision — Tier 7 Presentation Microkernel
Tier 7 (subsystem.hud) is a config-routed, event-driven presentation microkernel above run_agent.py and Tiers 1–6. Concrete Tier 1–6 classes stay byte-untouched. All observation flows through router-registered decorator wrappers (D11) that receive the bus via router-owned wrapper context (Rev 4 · C2) and are kill-switch-gated (Rev 4 · C3).
Tiers 1–6 (concrete engines UNCHANGED)
    |  observed via component.<s>.<c>.wrappers             ^  async decision_callback
    |  wrappers receive bus via router wrapper context      |  (HudConfirmationBridge)
    v                                                       |
 +----------------------------------------------------------+-------------------+
 | Tier 7: HUD Microkernel (agent_core/hud/ + compose_hud_stack)                |
 |  |- TelemetryBusEngine (bounded ring; thread-safe emit; HudRedactor;         |
 |  |    drop-accounted hud_replay .105a ledger)                                |
 |  |- Telemetry Wrappers (engines/hud/wrappers/ — session, provider,           |
 |  |    tool_executor, orchestrator; failure-proof; context-injected)          |
 |  |- Pure State Reducer (clock-free, immutable, tail-capped)                  |
 |  |- RenderScheduler (<= 10 Hz; injectable clock for replay)                  |
 |  |- Capability & Viewport Detector (TTY, cols, rows >= 12, Termux, DECSTBM)  |
 |  |- HudConfirmationBridge (per-request pending dict; cancel-propagating;     |
 |  |    sha256 nonce; set_interactive_enabled degrade hook)                    |
 |  |- HudLoggingBridgeHandler (thread-marshaled stderr capture)                |
 |  |- Panel Slot Registry (9 router-resolved slots; placeholder-first)         |
 |  |- TerminalGuard (chaining SIGINT/SIGTERM/SIGHUP; atexit backstop)          |
 |  `- Hot-Swappable HudEngineInterface renderers:                              |
 |       renderer_headless        (49-col CLI / NDJSON — PR 1 vertical slice)   |
 |       renderer_mobile          (<= 57 col, 7 Laws, cbreak buffer, stdlib)    |
 |       renderer_desktop         (>= 80 col, rows >= 12, DECSTBM, stdlib)      |
 |       renderer_desktop_textual (>= 100 col, optional textual==8.2.8)         |
 +-------------------------------------------------------------------------------+

Wrapper context flow (C2/C3 closure): run_agent.py step 2 resolves hud.telemetry_bus → router.set_wrapper_context(telemetry_bus=bus) → every subsequent resolve() and every EngineSwitchCoordinator.swap() re-wrap injects the bus. _apply_wrappers() skips any agent_core.engines.hud.* wrapper path unless subsystem.hud.enabled is true and a telemetry_bus context is attached. Consequences, all test-enforced:
 * subsystem.hud.enabled=False is a true master kill switch — core engines resolve 100% unwrapped.
 * All 182 baseline tests (which never attach context) see concrete engines unchanged — test_phase7 isinstance assertions stay green without modification (C3b).
 * Post-swap engines automatically re-receive the active bus (H11).
Lockstep counts (used throughout): implementation keys 23 core + 15 HUD (6 infra + 9 slots) = 38 · catalog 27 + 19 = 46 · .wrappers rows = 4 (not implementation keys).
§2. Ground-Truth PKG114 Briefing
2.1 Verified disk state
| Area | Disk state | Consequence |
|---|---|---|
| Test baseline | change-log + project file: 182/182 pass; Audit #1 failure sandbox-specific pending D1 | PR 0 never assumes a failure |
| Engine catalog | 27 entries; opt-in IDs break dotted-strategy pattern (provider.provider_transport.aicore_interactions, action.tool_executor.cognitive_wrapper) | HUD rows canonical; legacy IDs normalized PR 4 |
| SPI reality | complete() only; hydrate_messages/compact_session are NotImplementedError defaults; no stream_complete (PKG112 change-log overstatement — PR 4 doc fix) | provider.stream_delta capability-gated seam only |
| Session APIs | create_session(existing_uuid) appends duplicate record_uuid → E93; no resume path | D13 staged resume |
| Router | wrappers invoked wrapper_class(inner=…, config=…); swap() bypassed wrapper loop (H11); no sink injection existed (C2) | _apply_wrappers() extraction + wrapper context + kill-switch guard |
| Config | gate_enabled() is val is True; GENERAL discriminator rows coexist; no overlay loader exists | Native JSON everywhere; overlay loader added PR 1 |
| Context Bubble | 7-allotment registry = config/context_bubble.105a.bejson (pct 115, Normalize_Baselines: true); data/context/Context_Bubble.104a.bejson = 3-row chunk container | slot.context_bubble reads config registry + bubble_state.json |
| MFDB | db/104a.mfdb.bejson = 1.40; data/cognitive/104a.mfdb.bejson = 1.31 | slot.mfdb_logs labels both distinctly |
| Digest law | trailing *_row_sha256_digest; <prefix>_<suffix> columns | hud_replay, prefix event, event_row_sha256_digest |
| Launcher | real argparse: --version --register --config --list-engines --reset --yes --pull-free-models --prompt; README CLI is phantom | compat baseline = real flags; README rewrite PR 4 |
2.2 Items closed with disk/external evidence (no PR 0 check needed)
| Item | Evidence |
|---|---|
| Atomic writer symbol (M3a) | Disk defines both atomic_replace_file_content(Path, bytes) and write_document_atomically(Path, dict) — patcher call correct as written |
| Switcher module name (M3d) | agent_core/registry/lib_bejson_modern_agent_engine_switcher.py confirmed |
| ModularConfig signature (M3c) | __init__(settings, discriminators=None) confirmed |
| hud_replay shard-kind safety (M4) | Reconciliation iterates db/shards/ dirs with hardcoded ("TURNS","AUDIT","PROCESS"); MFDB validator is manifest-scoped; test_tc_core_105_04 passes headerless shard docs. kind="log" would force Format 105 — breaks the 105a requirement. Keep shard |
| Textual pin | PyPI latest 8.2.8 (June 2026); Requires-Python >=3.9,<4.0; App.run_async(headless=…, inline=…) matches plan call |
2.3 Still open (execution-only, PR 0)
lib/ contents + VENDOR_MANIFEST 90-file parity · Libraries_105 errors.bejson freedom of 580–599 and 760–779 · identity of Audit #1's sandbox failure · live Termux behavior (incl. optional pip install textual==8.2.8 on-device).
§3. Non-Negotiable Architectural Invariants (I1–I14, Rev 4)
I1 — Zero Core UI Pollution. Tiers 1–6 never print(), emit ANSI, or import agent_core.hud / agent_core.engines.hud / the HUD SPI. Wrappers-only (D11). No telemetry_bus kwargs on any Tier 1–6 constructor or composer.
I2 — Zero print() in agent_core/**.py. test_tc_arch_01 regex-scans everything including engines/hud/. All HUD output via sys.stdout.write() / os.write() + flush. Restated in every PR gate.
I3 — Router-Native Component Model. All HUD engines/bus/wrappers/slots under agent_core/engines/hud/ (wrappers under wrappers/, slots under slots/), cataloged, resolved via ComponentRouter under the agent_core.engines. allow-list. Zero static engine imports in hud/, registry/, spi/.
I4 — Real Engine Lifecycle. Synchronous EngineLifecycleMixin (health_check() -> EngineHealthReport, capabilities(), close()) + async hud_start/hud_stop/hud_eject driven by HudController. DECSTBM health requires cols ≥ 80 and rows ≥ 12 (M12).
I5 — Wrapper Contract, Context & Kill Switch (C2/C3/H11).
 * ComponentRouter gains _wrapper_context: dict + set_wrapper_context(**kwargs); _apply_wrappers() (shared by resolve() and swap()) constructs wrapper_class(inner=instance, config=self.config, **self._wrapper_context).
 * Guard: wrapper paths starting agent_core.engines.hud. are skipped unless config.subsystem_enabled("hud") and "telemetry_bus" in _wrapper_context. Non-HUD wrappers unaffected.
 * Wrapper contract: __init__(self, inner, config=None, telemetry_bus=None, **ignored); implements the wrapped interface; delegates close()/health_check()/capabilities() to inner; emission try/except-wrapped — never raises, never blocks, never alters return values; no-ops safely when telemetry_bus is None.
 * CognitiveToolExecutorWrapper.__init__ gains config=None, **ignored.
 * Patcher merge-appends list-valued rows (.wrappers, .fallbacks) — never silently skips an existing list (C3c).
 * Mandatory tests: post-swap re-wrap with live bus; kill-switch unwraps; no-context unwraps (baseline guarantee); merge-append idempotence.
I6 — Acyclic Composition Order. Config (+overlay) → router → bus → set_wrapper_context → bridge → Tiers 1–4 → Tier 5 (decision_callback) → Tier 6 → Tier 7. Identical in run_agent.py and §10.
I7 — Pure Reducer / Scheduler Split. reduce_hud_state 100% pure, zero I/O, zero time.*, dataclasses.replace() only, tails 500/64/200. ≤10 Hz lives only in RenderScheduler with injectable clock (virtual time/unthrottled for replay, M10). hud.refresh_hz clamped to HUD_MAX_REFRESH_HZ.
I8 — Provider Streaming Reality. No stream_complete citation anywhere; provider.stream_delta capability-gated only.
I9 — Request-Bound Fail-Closed Approvals (M1 closed).
 * Exact tokens "APPROVED"/"DECLINED"/"TIMEOUT"; PolicyConfirmationDispatcher is single timeout owner; bridge guard = timeout + HUD_CONFIRM_GUARD_MARGIN_SEC.
 * request_id = secrets.token_hex(8) fresh per request; nonce = sha256(request_id)[:3]; TCIFLUSH + 350 ms arming; y <nonce>/yes <nonce> approves, n/no declines, everything else ignored with lowercase [X] feedback.
 * _pending is a dict keyed by request_id (concurrent-session safe); operator input routes to the active session's pending entry; snapshot.pending_confirmation projects that entry.
 * TimeoutError → emit CONFIRM_RESOLVED(TIMEOUT), return "TIMEOUT". CancelledError → emit CONFIRM_RESOLVED(CANCELLED), clear entry, re-raise — cancellation must reach the orchestrator so the turn ends CANCELLED with a CANCELLED audit row, never FAILED/E565.
 * bridge.set_interactive_enabled(bool) called by HudController on viewport swap/degrade; flipping to False resolves all pending entries DECLINED immediately.
 * Headless auto-DECLINE applies only when the interactive overlay is active; default headless policy untouched (HIGH auto-approves upstream).
 * TCIFLUSH discards the operator's draft prompt — documented tradeoff.
I10 — Safe Config Authoring (C1/M3 closed). Rev 4 patcher only; generate_component_config.py deprecated (destructive: 3-column schema, legacy shim paths, non-atomic write).
 * Native JSON types everywhere; verify() asserts type(actual) is bool for every boolean key and actual is expected per key under --strict-defaults (plain --verify type-checks + structural invariants, so operator-customized gates don't false-fail). C1 regression test mandatory.
 * All 9 slot rows from PR 1; 3 renderer .fallbacks arrays; 4 .wrappers rows via merge-append; literal wrapper paths (no string hacks); --catalog/--slots/--promote-active-slots fully implemented; writes via write_document_atomically.
 * with_overlay_file() coerces overlay strings to the existing key's native type (bool/int/float/list) or raises a typed config error — overlays can never reintroduce stringified booleans.
 * Discriminators reused (D3); KNOWN_DISCRIMINATORS untouched.
I11 — Error-Range & Sync Governance. AGENT_ERROR_RANGE_MAXIMUM = 599 (+docstring "codes 520-599"); test_phase10 hardcoded bound → 520–599 (intentional edit); sync window 521..599, synced range rewrite 700/779, PR 0 dry-run diff; 587 permanently reserved-unused (documented so it is never silently assigned); never modify lib/.
I12 — Baseline Profile Immutability. baseline_v1.104a.bejson byte-stable (23 rows test-enforced). Parity test intentionally updated: 23 core + 15 HUD = 38, enumerated. The intentional existing-test edit list is exactly three files (parity, phase10, import-boundaries) — the I5 guard keeps every other baseline test green unmodified.
I13 — Clean Test Namespacing. test_hud_01..06; phase14/15 untouched.
I14 — Thread-Safe, Drop-Accounted Telemetry. call_soon_threadsafe marshaling for off-loop emitters; MappingProxyType payloads; dropped_event_count in snapshot; ledger gap-marker rows; replay permits seq gaps only where a marker precedes. Silent loss is never valid.
§4. Error Codes, Constants & Range Governance
4.1 Errors 580–599 (append to agent_core/lib_bejson_modern_agent_errors.py)
AGENT_ERROR_RANGE_MAXIMUM = 599          # was 579 — REQUIRED (test_tc_err_01 bounds by this constant)
# module docstring: "codes 520-599"

# HUD (Tier 7) — 587 permanently reserved-unused (native "TIMEOUT" token)
E_AGENT_HUD_DISABLED = 580               # subsystem/component off → legacy stdin/stdout loop
E_AGENT_HUD_RENDER_OVERFLOW = 581        # strict guard: main >57 / submenu >46 visible cols
E_AGENT_HUD_SLOT_COLLISION = 582         # duplicate slot_id/hotkey or unknown router_component_name
E_AGENT_HUD_ENGINE_UNAVAILABLE = 583     # renderer + all .fallbacks unhealthy
E_AGENT_HUD_SWAP_FAILED = 584            # live viewport swap failed during hud_start()
E_AGENT_HUD_REPLAY_CORRUPT = 585         # replay schema/digest/gap-marker validation failure
E_AGENT_HUD_CAPABILITY_UNSUPPORTED = 586 # forced viewport conflicts with environment

Companion edits (enumerated in PR 1 manifest):
 * dev/tests/test_phase10_integration_invariants.py — self.assertTrue(520 <= code <= 599, ...) (was 579). FOREIGN_RANGES unchanged (no foreign family owns 580–599).
 * dev/tools/sync_to_libraries_105.py:
if 521 <= code <= 599:                      # was 579
    ln = f"{m.group(1)}{code + 180}{m.group(3)}\n"
...
new_lines.append("AGENT_ERROR_RANGE_MINIMUM = int(700)\n")
new_lines.append("AGENT_ERROR_RANGE_MAXIMUM = int(779)\n")   # was 759

PR 0 gate: --dry-run diff shows HUD codes → 760–766, range → 700/779.
4.2 Exit mapping (PR 4, run_agent.exit_code_for(error, strict_hud=False))
| Code | Exit |
|---|---|
| E585 | 20 |
| E583 / E586 | 20 only under --strict-hud; otherwise degrade via .fallbacks |
| E581 / E582 / E584 | 1 (typed message) |
| E580 | no error exit — legacy loop |
show_engines() label becomes a dynamic count (no hardcoded "23 SPI slots").
4.3 Constants block (agent_core/lib_bejson_modern_agent_constants.py, additive)
# === Tier 7 HUD (Rev 4) ===
PROJECT_VERSION = "10109"                  # single source for HUD version tag; repo sync PR 4 (D8)

HUD_MOBILE_MAX_COLS = 57
HUD_SUBMENU_FRAME_COLS = 44                # D5: fixed outer frame within 30–46 law
HUD_SUBMENU_MIN_FRAME_COLS = 30
HUD_SUBMENU_MAX_COLS = 46
HUD_CLI_MAX_COLS = 49

HUD_DESKTOP_MIN_COLS = 80
HUD_DESKTOP_WIDE_COLS = 120
HUD_DESKTOP_TEXTUAL_MIN_COLS = 100
HUD_DESKTOP_MIN_ROWS = 12                  # M12: DECSTBM health_check requires rows >= 12
HUD_TEXTUAL_MIN_VERSION = "8.0.0"          # floor; recommended pin textual==8.2.8 (PyPI-verified June 2026; run_async(inline=False))

HUD_MAX_REFRESH_HZ = 10                    # clamp: min(int(config), HUD_MAX_REFRESH_HZ)
HUD_MIN_FRAME_INTERVAL_SEC = 1.0 / HUD_MAX_REFRESH_HZ
HUD_EVENT_QUEUE_MAXSIZE = 1024
HUD_TRANSCRIPT_RING_MAX_ITEMS = 500
HUD_TOOL_TIMELINE_MAX_ITEMS = 64
HUD_LOG_RING_MAX_ITEMS = 200
HUD_CONTEXT_BAR_SEGMENTS = 15
HUD_REPLAY_PAYLOAD_MAX_BYTES = 8192

HUD_CONFIRM_RESULT_APPROVED = "APPROVED"   # exact PolicyConfirmationDispatcher tokens
HUD_CONFIRM_RESULT_DECLINED = "DECLINED"
HUD_CONFIRM_RESULT_TIMEOUT = "TIMEOUT"
HUD_CONFIRM_ARMING_DELAY_SEC = 0.350
HUD_CONFIRM_NONCE_HEX_LEN = 3
HUD_CONFIRM_GUARD_MARGIN_SEC = 0.5         # bridge guard = dispatcher timeout + margin (H6)

HUD_ESC_SEQUENCE_WINDOW_SEC = 0.050        # M9: bare Esc vs Alt+M disambiguation
HUD_DOUBLE_INTERRUPT_WINDOW_SEC = 1.5      # D12: double Ctrl+C while IDLE exits

HUD_ACCENT_HEX = "#DE2626"
HUD_ACCENT_RGB = (222, 38, 38)

HUD_VIEWPORT_AUTO = "auto"
HUD_VIEWPORT_MOBILE = "mobile"
HUD_VIEWPORT_DESKTOP = "desktop"
HUD_VIEWPORT_DESKTOP_TEXTUAL = "desktop-textual"
HUD_VIEWPORT_HEADLESS = "headless"
HUD_ALTSCREEN_DEFAULT = "default"
HUD_ALTSCREEN_ALWAYS = "always"
HUD_ALTSCREEN_NEVER = "never"

# Non-rebindable safety actions (M9: extended; cbreak delivers \x04 for Ctrl+D, not EOF)
HUD_PROTECTED_KEYBIND_IDS = frozenset({
    "cli.exit", "cli.escape", "cli.enter", "cli.eof",
    "cli.interrupt", "cli.tool_timeline", "cli.viewport_mobile",
})

# state -> (mobile_badge, desktop_badge, osc_prefix) — all 15 AGENT_STATE_*
HUD_STATE_DISPLAY_MAP = {
    "UNINITIALIZED": ("INIT", "initializing", "INIT"),
    "IDLE": ("IDLE", "idle", "READY"),
    "USER_PROMPT_INGESTED": ("INGEST", "ingesting", "BUSY"),
    "DISPATCHING_PROVIDER": ("SEND", "dispatching", "THINK"),
    "STREAMING_RESPONSE": ("STREAM", "streaming", "THINK"),
    "ANALYZING_ACTION": ("PARSE", "analyzing", "WORK"),
    "AWAITING_CONFIRMATION": ("GATE!", "CONFIRM REQ", "ACTION"),
    "RECORDING_INTENT": ("AUDIT", "audit-intent", "WORK"),
    "EXECUTING_SUBPROCESS": ("TOOL", "tool-exec", "TOOL"),
    "OUTCOME_RECORDED": ("RECORD", "recorded", "WORK"),
    "COMMITTING_TURN_TRANSACTION": ("COMMIT", "committing", "WORK"),
    "CANCELLING": ("CANCEL", "cancelling", "STOP"),
    "RECOVERING_ERROR": ("ERROR", "recovering", "ERR"),
    "TERMINATING": ("STOPNG", "terminating", "STOP"),
    "TERMINATED": ("EXIT", "terminated", "EXIT"),
}

§5. PR 0 Owner Decisions Gate — D1–D15
Recorded in dev/hud_decisions.md (drop-in §13.1). Status PENDING_SIGN_OFF until PR 0.
| ID | Decision | Locked Default (Rev 4) |
|---|---|---|
| D1 | Baseline reconciliation | Recorded 182/182 green; PR 0 re-runs the suite; name Audit #1's sandbox failure if it reproduces, else record sandbox-specific. No assumed failure |
| D2 | Interactive gatekeeper threshold | hud_interactive overlay: gatekeeper_auto_approve_up_to="MEDIUM"; interactive TTY only; headless/CI untouched |
| D3 | Discriminators | Reuse SUBSYSTEM/COMPONENT/EXECUTION/SECURITY; test_known_discriminators untouched |
| D4 | Config authoring | Rev 4 patcher only; legacy generator deprecated |
| D5 | Submenu width | Fixed 44-col outer frame; per-line ≤46 visible cols |
| D6 | Mobile input protection | tty.setcbreak + MobileInputBuffer re-rendered every \033[2J\033[H frame; canonical-mode redraw-pause fallback without termios |
| D7 | Anti-typeahead | TCIFLUSH + 350 ms arming + y <sha256(fresh request_id)[:3]>; n declines immediately |
| D8 | Version sync | HUD reads constants.PROJECT_VERSION; repo-wide sync PR 4 per §12 ledger |
| D9 | Naming & offset | test_hud_01..06; verify 580–599 and 760–779 free in the real Libraries_105 errors.bejson ledger |
| D10 | Cognitive visibility | slot.mfdb_logs (STGD) surfaces cognitive gate config, TaskQueue, MFDB 1.40 + 1.31 manifests, redacted logs |
| D11 | Instrumentation | Wrappers-only (engines/hud/wrappers/) with router wrapper-context injection + kill-switch guard (I5). Zero Tier 1–6 edits; H11 swap re-wrap; CognitiveWrapper config=None, **ignored |
| D12 | SIGINT ownership | Chaining TerminalGuard: restore terminal → delegate to prior handler / orchestrator cancel_turn. Double Ctrl+C within 1.5 s while IDLE exits. atexit/try-finally/chained sys.excepthook as backstop. Orchestrator's own handlers remain gated by gate.execution.signal_handlers_enabled (default false) |
| D13 | Session resume | PR 2: in-process switching + read-only TURNS hydration. PR 4: non-duplicating resume_session() + open_session existence guard + duplicate-UUID regression test. compact_session feature-detected against NotImplementedError |
| D14 | Replay storage | Registered hud_replay entity: kind shard, prefix event, shard_kind HUDREPLAY, digest event_row_sha256_digest. Shard-kind consumer safety verified closed (§2.2/M4) |
| D15 | Telemetry strip | Geometry authoritative: 2 lead + 8/8/6/6/6/6/7/5 = 54 ≤ 57, named HudSnapshot fields; telemetry_col_header metadata only. Fixture law (M2): rule lines exactly 57 (main) / 44 (submenu), zero leading space; content lines keep indents within the ceiling; test_hud_03 fixtures generated from measured constants, never hand-typed |
§6. Component, Slot & Viewport Architecture
6.1 Router-registered components (subsystem="hud")
6 infra components (bus, 4 renderers, placeholder) + 9 slot components — all 9 slot config rows exist from PR 1 (B6): staged/unbuilt point at PlaceholderSlotEngine; PR 2 flips 5 values via --promote-active-slots. No registry substitution special-case; E582 fails closed on unknown names. Renderer fallbacks: textual → desktop → mobile → headless; desktop → mobile → headless; mobile → headless; headless terminal.
4 telemetry wrappers register via core .wrappers rows (merge-appended), activated only under the I5 guard.
6.2 Slots & badges
Nine slots, hotkeys 1–9. Badge precedence: GATED (parent subsystem gate off) > STGD ("staged" in engine.capabilities()) > live badge (≤6 chars). slot.context_bubble reads config/context_bubble.105a.bejson + bubble_state.json; slot.mfdb_logs labels MFDB 1.40/1.31 distinctly; slot.sessions feature-detects compact_session.
6.3 Telemetry strip (D15 — single authority)
cols:  1–2   3–10    11–18   19–24  25–30  31–36  37–42  43–49   50–54
       lead  STATE   ENG     CTX    LOOP   JOBS   SUB    GATE    SHARD
       (2)   (8)     (8)     (6)    (6)    (6)    (6)    (7)     (5)   = 54

Fields fed by named snapshot values: agent_state badge, provider engine short name, context_metrics.used_percentage, tool_iteration_current/max, job/subagent slot badges, gatekeeper_status, active_shard_index zero-padded 4. SESS/CFG have no strip column; LOOP has no owning slot — documented, not a layout driver. The no-Key: Value | linter rule is scoped to the two strip rows only; the title line (MODE:MOBILE | SESS:7f3a) is exempt by design.
6.4 Mode resolution, hot-swap & kill switch
Precedence: CLI --hud > hud.viewport.mode > auto. Auto: non-TTY or --prompt → headless; cols<80 or (Termux ∧ cols≤70) → mobile; else textual-if-healthy → desktop → mobile → headless via .fallbacks.
Viewport swap (safe mid-turn): pause scheduler → hud_stop() + hud_eject() → terminal reset \033[r\033[?1049l\033[2J\033[H\033[?25h → router.reset("hud", old) → resolve + start target → paint current snapshot; atomic rollback on failure (E584), headless last resort. Zero dropped events (assert via event_seq).
Core swaps: EngineSwitchCoordinator.swap() only at AGENT_STATE_IDLE (E558), with context-preserving re-wrap (§11.1) and ComponentInitArgsFactory kwargs (§11.5). Runtime swaps mutate router.config._settings in memory only; restart reverts — stated in the swap UI.
subsystem.hud.enabled=False unwraps all core engines at next resolve/swap and routes the launcher to the legacy loop (E580).
6.5 Input & commands
Mobile globals S/A/B/M/R/X/Q; desktop slash commands /hud /engines /sessions /slots /config /thinking /clear /exit (/thinking → toggle_thinking, /clear → clear_transcript). Protected: Ctrl+C (D12 chaining), Ctrl+D (cli.eof, cbreak \x04 mapping), Ctrl+O, Esc, Alt+M (/hud mobile universal fallback). HudCommand includes resume_session (PR 4). Esc vs Alt+M: 50 ms sequencing window.
§7. Authoritative SPI, Reducer & Scheduler
7.1 agent_core/spi/lib_bejson_modern_agent_hud_interfaces.py (full)
"""Tier 7 HUD SPI | Rev 4 | imports base SPI only — zero engine/registry imports."""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Mapping, Optional, Tuple

from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    AGENT_STATE_IDLE, EngineLifecycleMixin,
)

HUD_EVENT_SESSION_CREATED = "session.created"
HUD_EVENT_SESSION_SELECTED = "session.selected"
HUD_EVENT_STATE_CHANGED = "session.state_changed"
HUD_EVENT_TURN_STARTED = "turn.started"
HUD_EVENT_STREAM_DELTA = "provider.stream_delta"      # optional seam; capability-gated only
HUD_EVENT_TOKEN_METRICS = "provider.token_metrics"
HUD_EVENT_TURN_COMPLETED = "turn.completed"
HUD_EVENT_TOOL_STARTED = "action.tool_started"
HUD_EVENT_TOOL_OUTPUT = "action.tool_output"
HUD_EVENT_TOOL_COMPLETED = "action.tool_completed"
HUD_EVENT_CONFIRM_REQUESTED = "action.confirm_requested"
HUD_EVENT_CONFIRM_RESOLVED = "action.confirm_resolved"
HUD_EVENT_ENGINE_SWAPPED = "router.engine_swapped"
HUD_EVENT_GATE_CHANGED = "router.gate_changed"
HUD_EVENT_LOG_RECORD = "runtime.log_record"
HUD_EVENT_VIEWPORT_RESIZED = "hud.viewport_resized"
HUD_EVENT_FEEDBACK_SET = "hud.feedback_set"
HUD_EVENT_SLOT_UPDATED = "hud.slot_updated"
HUD_EVENT_BUS_DROPPED = "hud.bus_dropped"             # gap marker (I14)
HUD_EVENT_THINKING_TOGGLED = "hud.thinking_toggled"
HUD_EVENT_TRANSCRIPT_CLEARED = "hud.transcript_cleared"

FEEDBACK_KIND_SUCCESS = "SUCCESS"   # Law 3: [✓] Bold White ALL CAPS
FEEDBACK_KIND_ERROR = "ERROR"       # Law 3: [X] Bold Red lowercase
FEEDBACK_KIND_INFO = "INFO"         # Law 3: [*] Neutral White mixed case

@dataclass(frozen=True)
class TerminalCapabilities:
    is_tty: bool
    cols: int
    rows: int
    color_depth: int                 # 0 | 16 | 256 | 16777216
    supports_decstbm: bool
    supports_alt_screen: bool
    supports_sync_output: bool       # DEC mode 2026
    is_termux: bool
    is_tmux_or_screen: bool

@dataclass(frozen=True)
class HudEvent:
    ts_monotonic: float              # bus stamps if 0.0
    ts_utc: str                      # bus stamps if ""
    event_seq: int                   # bus assigns monotonic seq at emit; emitters pass 0
    session_uuid: str
    tier_origin: str                 # "T1".."T7"
    event_type: str
    status: str = "OK"               # OK | RUNNING | WARN | ERROR
    confidence: str = "official"     # official | high | medium | estimated
    payload: Mapping[str, Any] = field(default_factory=dict)
    # bus wraps payload in MappingProxyType post-redaction (I14)

@dataclass(frozen=True)
class HudFeedbackBanner:
    kind: str
    raw_message: str
    ts_monotonic: float = 0.0

@dataclass(frozen=True)
class HudToolActivityItem:
    call_id: str
    tool_name: str
    target_summary: str
    status: str                      # RUNNING | OK | DECLINED | ERROR
    started_monotonic: float
    duration_ms: int = 0
    risk_level: str = "LOW"

@dataclass(frozen=True)
class HudPendingConfirmation:
    request_id: str                  # secrets.token_hex(8), fresh per request
    confirm_nonce: str               # sha256(request_id)[:3]
    session_uuid: str
    tool_name: str
    risk_level: str
    reason: str
    sanitized_args_preview: str
    arm_after_monotonic: float
    deadline_monotonic: float

@dataclass(frozen=True)
class HudContextMetrics:
    used_tokens: int = 0
    max_tokens: int = 128000
    used_percentage: float = 0.0
    confidence: str = "estimated"
    active_shard_index: int = 1

@dataclass(frozen=True)
class HudSlotViewModel:
    slot_id: str
    router_component_name: str
    mobile_hotkey: str
    mobile_label: str
    desktop_title: str
    telemetry_col_header: str        # metadata only (D15)
    telemetry_badge: str             # <= 6 chars; GATED > STGD > live
    is_staged: bool
    parent_subsystem_gate: str
    summary_lines: Tuple[str, ...] = ()

@dataclass(frozen=True)
class HudSnapshot:
    version_tag: str                 # constants.PROJECT_VERSION
    viewport_mode: str
    capabilities: TerminalCapabilities
    active_session_uuid: str
    known_session_uuids: Tuple[str, ...]
    agent_state: str = AGENT_STATE_IDLE
    active_model_name: str = "Gemini_3_6_Flash"
    active_provider_engine: str = "aicore"
    tool_iteration_current: int = 0
    tool_iteration_max: int = 16
    gatekeeper_status: str = "ARMED"
    context_metrics: HudContextMetrics = field(default_factory=HudContextMetrics)
    feedback: HudFeedbackBanner = field(
        default_factory=lambda: HudFeedbackBanner(FEEDBACK_KIND_INFO, "Ready."))
    transcript: Tuple[Tuple[str, str, str], ...] = ()   # (role, ts_hhmmss from event.ts_utc, text)
    tool_timeline: Tuple[HudToolActivityItem, ...] = ()
    pending_confirmation: Optional[HudPendingConfirmation] = None
    active_slot_id: str = "slot.conversation"
    slots: Tuple[HudSlotViewModel, ...] = ()
    recent_logs: Tuple[str, ...] = ()
    engine_inventory: Tuple[Tuple[str, str, str, str], ...] = ()
    thinking_visible: bool = False
    dropped_event_count: int = 0     # H7 drop accounting surfaced in snapshot
    last_event_seq: int = 0

@dataclass(frozen=True)
class HudCommand:
    command_type: str
    # "prompt" | "switch_viewport" | "swap_engine" | "select_session" | "new_session"
    # | "resume_session" (PR 4) | "confirm_decision" | "cancel_turn" | "select_slot"
    # | "refresh" | "quit" | "toggle_thinking" | "clear_transcript"
    payload: Mapping[str, Any] = field(default_factory=dict)

class TelemetryBusInterface(EngineLifecycleMixin, ABC):
    @abstractmethod
    def emit_nowait(self, event: HudEvent) -> bool: ...
    @abstractmethod
    def subscribe(self, callback: Callable[[HudEvent], None]) -> str: ...
    @abstractmethod
    def unsubscribe(self, subscription_id: str) -> None: ...
    @abstractmethod
    def dropped_event_count(self) -> int: ...
    @abstractmethod
    async def drain(self) -> None: ...

class HudPanelSlotInterface(EngineLifecycleMixin, ABC):
    @abstractmethod
    def slot_id(self) -> str: ...
    @abstractmethod
    def telemetry_badge(self, snapshot: HudSnapshot) -> str: ...
    @abstractmethod
    def render_mobile_submenu_lines(self, snapshot: HudSnapshot, max_width: int) -> Tuple[str, ...]: ...
    @abstractmethod
    def render_desktop_pane_lines(self, snapshot: HudSnapshot, width: int, height: int) -> Tuple[str, ...]: ...
    @abstractmethod
    def handle_slot_input(self, raw_input: str, snapshot: HudSnapshot) -> Optional[HudCommand]: ...

class HudEngineInterface(EngineLifecycleMixin, ABC):
    @abstractmethod
    def engine_mode_id(self) -> str: ...
    @abstractmethod
    async def hud_start(self, initial_snapshot: HudSnapshot,
                        command_sink: Callable[[HudCommand], Awaitable[None]]) -> None: ...
    @abstractmethod
    def render_snapshot(self, snapshot: HudSnapshot) -> None: ...
    @abstractmethod
    async def hud_stop(self) -> None: ...
    @abstractmethod
    async def hud_eject(self) -> None: ...

7.2 Reducer & scheduler rules
 * Reducer: pure; ts_hhmmss derived from event.ts_utc (bus-stamped) — never a clock call. hud.bus_dropped updates dropped_event_count; hud.thinking_toggled flips thinking_visible; hud.transcript_cleared empties transcript.
 * HudRedactor runs inside emit_nowait() before enqueue/persistence: AIza[0-9A-Za-z\-_]{35}, sk-[A-Za-z0-9]{20,}, x-goog-api-key, Authorization: Bearer …, plus secrets registered from CredentialResolverInterface and SECRET_MARKERS.
 * RenderScheduler (in HudController): owns coalescing; flushes immediately on CONFIRM_REQUESTED, CONFIRM_RESOLVED, VIEWPORT_RESIZED, [R]. Effective Hz = min(int(config.get("hud.refresh_hz", 10)), HUD_MAX_REFRESH_HZ). Clock/sleep injectable for replay.
§8. BEJSON Schemas
8.1 config/hud_slots.104a.bejson (created PR 1)
{
  "Format": "BEJSON", "Format_Version": "104a", "Format_Creator": "Elton Boehnen",
  "Records_Type": ["hud_slot_descriptor"],
  "Schema_Name": "ModernAgentHudSlots", "Schema_Version": "4.0.0",
  "Fields": [
    {"name": "slot_id", "type": "string"},
    {"name": "router_component_name", "type": "string"},
    {"name": "parent_subsystem_gate", "type": "string"},
    {"name": "mobile_hotkey", "type": "string"},
    {"name": "mobile_label", "type": "string"},
    {"name": "desktop_title", "type": "string"},
    {"name": "telemetry_col_header", "type": "string"},
    {"name": "placeholder_badge", "type": "string"},
    {"name": "default_order", "type": "integer"},
    {"name": "description", "type": "string"}
  ],
  "Values": [
    ["slot.conversation",   "slot_conversation",   "subsystem.event_loop.enabled", "1", "Prompt/Chat",  "Conversation",      "STATE", "ACTV", 1, "Turn prompts, completed responses, tool timeline."],
    ["slot.sessions",       "slot_sessions",       "subsystem.session.enabled",    "2", "Sessions",     "Session Manager",   "SESS",  "ACTV", 2, "In-process switching; read-only TURNS hydration; compact feature-detected."],
    ["slot.engine_router",  "slot_engine_router",  "subsystem.hud.enabled",        "3", "Engine Swap",  "Engine Router",     "ENG",   "ACTV", 3, "Catalog health matrix; IDLE-only core swaps with wrapper re-application."],
    ["slot.gatekeeper",     "slot_gatekeeper",     "subsystem.action.enabled",     "4", "Gate/Approve", "Gatekeeper Queue",  "GATE",  "ACTV", 4, "Request-bound y <nonce> approvals for HIGH-risk actions."],
    ["slot.context_bubble", "slot_context_bubble", "subsystem.provider.enabled",   "5", "Ctx Bubble*",  "Context Bubble",    "CTX",   "STGD", 5, "Staged: config/context_bubble.105a.bejson (7 allotments) + bubble_state.json."],
    ["slot.job_runner",     "slot_job_runner",     "subsystem.hud.enabled",        "6", "Jobs/Ext*",    "Jobs & Extensions", "JOBS",  "STGD", 6, "Staged: lib/Job sequential runner + lib/AI_Extensions toggles."],
    ["slot.subagents",      "slot_subagents",      "subsystem.hud.enabled",        "7", "Subagents*",   "Subagent Board",    "SUB",   "STGD", 7, "Staged: subagent workers + delegated capability token badges."],
    ["slot.mfdb_logs",      "slot_mfdb_logs",      "subsystem.storage.enabled",    "8", "MFDB/Logs*",   "Shards & Logs",     "SHARD", "STGD", 8, "Staged: MFDB 1.40 (db) + 1.31 (cognitive), gate status, redacted logs."],
    ["slot.config_gates",   "slot_config_gates",   "subsystem.hud.enabled",        "9", "Config Gates", "Config Gates",      "CFG",   "ACTV", 9, "Read-only gate inspector; secrets redacted via SECRET_MARKERS + HudRedactor."]
  ]
}

8.2 config/profiles/hud_interactive.104a.bejson (PR 0)
Exact Runtime_Profile_Overlay schema of baseline_v1 (3 string columns). Loaded only when --hud resolves to an interactive TTY engine, via the type-coercing overlay loader (§11.4). baseline_v1.104a.bejson is byte-stable (I12). Full artifact in §13.3.
8.3 Replay ledger — registered entity (D14, H9 closed)
data/logs/hud_replay_<session_uuid>.105a.bejson, Format 105a, written through entity_documents.append_row + verify_document + repo atomic writer. Never bespoke digests.
Append to generate_schema_registry.py ENTITY_DEFINITIONS (the only place raw field literals live) and regenerate/patch config/schema_registry.104a.bejson in the same PR:
("hud_replay", "shard", "event", "HUDREPLAY", "HudReplayLedger", [
    ("ts_utc", "string", "", ""),
    ("seq", "integer", "", ""),
    ("session_uuid", "string", "", ""),
    ("tier_origin", "string", "", ""),
    ("type", "string", "", ""),
    ("agent_state", "string", "", ""),
    ("status_enum", "string", "", ""),
    ("confidence_enum", "string", "", ""),
    ("payload_json", "string", "", ""),
]),

Resulting columns: event_ts_utc, event_seq, event_session_uuid, event_tier_origin, event_type, event_agent_state, event_status_enum, event_confidence_enum, event_payload_json, event_row_sha256_digest — satisfies both the <prefix>_<suffix> law and DIGEST_FIELD_SUFFIX. Document headers: Session_Identifier, Shard_Kind="HUDREPLAY", Shard_Sequence_Index=1, Shard_Previous_SHA256="", Shard_Sealed=False. Written directly (not via ShardWriter/shard_index); test_tc_core_105_04 iterates entities dynamically — registration is test-safe.
Gap semantics (H7/I14): queue overflow → bus increments dropped_event_count, emits best-effort hud.bus_dropped marker (payload={"dropped_count": n, "seq_gap": [first, last]}); ledger persists marker rows. Replay validates per-row digests always; seq gaps legal only where a preceding marker covers them → else E585.
8.4 Engine catalog additions (19 rows → 46 total)
Appended idempotently by patch_hud_config_104a.py --catalog (§13.2). IDs follow <subsystem>.<component>.<strategy>:
| engine_id | component | class (under agent_core.engines.hud.) | role / status |
|---|---|---|---|
| hud.bus.async_ring | telemetry_bus | …engine_hud_bus_async.AsyncRingTelemetryBusEngine | engine / active_baseline |
| hud.renderer.headless_cli | renderer_headless | …engine_hud_headless_cli.HeadlessCliHudEngine | engine / active_baseline |
| hud.renderer.mobile_tuipref | renderer_mobile | …engine_hud_mobile_tuipref.MobileTuiPrefHudEngine | engine / active_baseline |
| hud.renderer.desktop_decstbm | renderer_desktop | …engine_hud_desktop_decstbm.DesktopDecstbmHudEngine | engine / active_baseline |
| hud.renderer.desktop_textual | renderer_desktop_textual | …engine_hud_desktop_textual.DesktopTextualHudEngine | engine / opt_in_available |
| hud.slot.placeholder | slot_placeholder | slots.…slot_placeholder.PlaceholderSlotEngine | engine / active_baseline |
| hud.slot.conversation … hud.slot.config_gates (9) | slot_* | slots.…slot_<name>.<Name>SlotEngine (placeholder until promoted) | engine / active_baseline |
| hud.wrap.session | session.session_manager | wrappers.…engine_hud_wrap_session.SessionTelemetryWrapper | wrapper / opt_in_available |
| hud.wrap.provider | provider.provider_transport | wrappers.…engine_hud_wrap_provider.ProviderTelemetryWrapper | wrapper / opt_in_available |
| hud.wrap.tool | action.tool_executor | wrappers.…engine_hud_wrap_tool.ToolTelemetryWrapper | wrapper / opt_in_available |
| hud.wrap.orchestrator | event_loop.orchestrator | wrappers.…engine_hud_wrap_orchestrator.OrchestratorTelemetryWrapper | wrapper / opt_in_available |
§9. Terminal Rendering — Formatting Utility & Measured Wireframes
9.1 Zero-drift width utility (M1 fixed) — agent_core/hud/lib_bejson_modern_agent_hud_formatting.py
Two Rev 2 defects closed: Mn/Me zero-width categories (VS16, Indic marks) counted as width 1; clip dropped combining marks instead of preserving them.
import re
import unicodedata

ANSI_ESCAPE_RE = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[78])")
_ZERO_WIDTH_CATEGORIES = frozenset({"Mn", "Me", "Cc", "Cf"})

def strip_ansi(text: str) -> str:
    return ANSI_ESCAPE_RE.sub("", text)

def _char_width(ch: str) -> int:
    if unicodedata.category(ch) in _ZERO_WIDTH_CATEGORIES:
        return 0
    return 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1

def visible_width(text: str) -> int:
    return sum(_char_width(ch) for ch in strip_ansi(text))

def clip_visible(text: str, max_cols: int, ellipsis: str = "..") -> str:
    plain = strip_ansi(text).replace("\r", " ").replace("\n", " ")
    if visible_width(plain) <= max_cols:
        return plain
    ell_w = visible_width(ellipsis)
    target = max(0, max_cols - ell_w)
    out, acc = [], 0
    for ch in plain:
        w = _char_width(ch)
        if w == 0:
            if out:                      # preserve accents/marks attached to kept base chars
                out.append(ch)
            continue
        if acc + w > target:
            break
        out.append(ch)
        acc += w
    return "".join(out) + (ellipsis if max_cols >= ell_w else "")

def pad_visible(text: str, width: int, align: str = "left") -> str:
    clipped = clip_visible(text, width)
    pad = max(0, width - visible_width(clipped))
    if align == "right":
        return (" " * pad) + clipped
    if align == "center":
        left = pad // 2
        return (" " * left) + clipped + (" " * (pad - left))
    return clipped + (" " * pad)

Known limitation (documented, tested): ZWJ emoji sequences count per-component. Law 6: clip/pad plain text before ANSI wrapping — these helpers strip ANSI by design. Unit tests: "✓\ufe0f", Devanagari, CJK, ZWJ family, pad_visible alignment at exact widths.
9.2 Machine-measured wireframes (M2 closed — D15 fixture law)
Measured, not hand-typed: 17/17 main lines ≤57; rules exactly 57, zero lead; strip rows 54; submenu frame exactly 44; all submenu lines ≤46. test_hud_03 fixtures are generated from these constants.
Palette: RED_TRUECOLOR="\033[38;2;222;38;38m" (#DE2626), RED_FALLBACK="\033[1;31m", BOLD_WHITE="\033[1;37m", DIM_GRAY="\033[90m", RESET="\033[0m".
Main mobile dashboard (max 57):
=========================================================
  MODERN AGENT HUD [105a]         MODE:MOBILE | SESS:7f3a
---------------------------------------------------------
    [ Selected: 7f3a | Gemini_3_6_Flash | IDLE ]
 - S) Select  - A) Action  - M) Desktop  - X) Exit
---------------------------------------------------------
  STATE   ENG     CTX   LOOP  JOBS  SUB   GATE   SHARD
  IDLE    aicore  42%   0/16  STGD  STGD  ARMED  0001
---------------------------------------------------------
  [*] Ready. 5 active slots, 4 staged placeholders.
=========================================================
  [1] Prompt/Chat   [2] Sessions      [3] Engine Swap
  [4] Gate/Approve  [5] Ctx Bubble*   [6] Jobs/Ext*
  [7] Subagents*    [8] MFDB/Logs*    [9] Config Gates
  [R] Refresh       [M] Desktop HUD   [Q] Quit Clean
=========================================================
 Action > _

44-col drill-down submenu (per-line ≤46):
============ ENGINE SWAP [44-COL] ==========
 [ Selected: provider.transport ]
- S) Select - A) Apply - B) Back - X) Exit
--------------------------------------------
 ID  ENGINE                       STATUS
 1)  AiCoreGeminiRestTransport    ACTIVE
 2)  StdlibGeminiRestTransport    READY
--------------------------------------------
 [✓] ENGINE HEALTH CHECK PASSED
============================================
Choice > _

Gate prompt (≤57):
  [!] HIGH: bash — rm build/ (workspace-confined)
  Approve? y 4f9 / n   (armed 0.3s | 10s limit)

9.3 Mobile engine mechanics
tty.setcbreak(stdin_fd) (ISIG preserved → Ctrl+C fires SIGINT), loop.add_reader(stdin_fd, …), engine-owned MobileInputBuffer re-rendered at the bottom of every \033[2J\033[H frame. Non-termios streams: pause background redraws while awaiting a line. Prompt transition None → pending: clear buffer + termios.tcflush(stdin_fd, termios.TCIFLUSH).
9.4 Desktop DECSTBM & optional Textual
Sequence: \033[?2026h → \0337 → 3-row header (rows 1–3) + 15-cell context meter (█▓▒░·; RED ≥90%, YELLOW ≥60%, WHITE <60%) → \033[4;{H-3}r → 3-row sticky chrome (H-2 divider/alert, H-1 single-line │ bar at W≥120 or two-line ╭─/╰─ at 80≤W<120, H prompt) → \0338 → \033[?2026l. OSC 0 title when hud.osc_title_enabled=true. health_check() requires cols ≥ 80 AND rows ≥ 12 — short terminals fall back to mobile via .fallbacks.
Textual: health_check() = find_spec("textual") + version ≥ HUD_TEXTUAL_MIN_VERSION (8.0.0; recommended pin 8.2.8) + alt_screen_mode != "never" + cols ≥ 100. Launch inside hud_start() via asyncio.create_task(self._app.run_async(inline=False)) — never App.run(). TCSS: #000000 / #FFFFFF / #DE2626. Fallbacks: desktop → mobile → headless.
9.5 Headless
DIVIDER_49 narrative via sys.stdout.write(...) + flush (I2). --hud-format ndjson: one redacted JSON line per event. Diagnostics → stderr. Confirmations reaching headless while the interactive overlay is active return "DECLINED" immediately; default headless policy untouched.
§10. Acyclic Wiring & Startup Order (run_agent.py, I6)
 * ModularConfig.from_file(); if resolved viewport is interactive TTY → merge hud_interactive overlay via with_overlay_file() (§11.4). Precedence: CLI > overlay > config.
 * ComponentRouter(config) → resolve hud.telemetry_bus → router.set_wrapper_context(telemetry_bus=bus) → construct HudConfirmationBridge(bus, interactive_enabled, timeout_seconds=float(config.get("gatekeeper_confirmation_timeout_seconds", 10.0))).
 * Tiers 1–4: compose_storage_stack, compose_process_stack, compose_session_stack, compose_provider_stack — signatures unchanged; no telemetry_bus kwargs anywhere (I1). Wrapper config rows attach observation at resolve time via the context.
 * Tier 5: compose_action_stack(router, storage_stack, process_stack, decision_callback=confirmation_bridge.decision_callback).
 * Tier 6: compose_event_loop_stack(...) — unchanged.
 * Tier 7: compose_hud_stack(router, config, storage_stack, session_stack, provider_stack, action_stack, orchestrator, bridge) → constructs HudReplayLedger(storage_stack) and bus.subscribe(ledger.append_event) (bus resolved at step 2 performs no I/O; pre-attach events flush from the ring on attach), HudSlotRegistry, RenderScheduler, HudController; starts the active renderer.
PR 1 wires minimal --hud {headless,auto} (auto→headless until PR 2/3) + bridge callback. PR 4 adds the full flag surface (--hud {auto,mobile,desktop,desktop-textual,headless}, --hud-format, --alt-screen, --hud-replay, --strict-hud) preserving the real existing argparse set. No flag → exact legacy loop (E580 path).
§11. Mechanics — Wrappers, Bridge, Bus, Guard, Sessions
11.1 Router & switcher diffs (C2/C3/H11 — exact)
lib_bejson_modern_agent_component_router.py:
# __init__ addition:
self._wrapper_context: Dict[str, Any] = {}

def set_wrapper_context(self, **context) -> None:
    self._wrapper_context.update(context)

def _wrappers_active_for_hud(self) -> bool:
    return (self.config.subsystem_enabled("hud")
            and "telemetry_bus" in self._wrapper_context)

def _apply_wrappers(self, instance, subsystem_name, component_name, interface):
    for wrapper_path in self.config.component_wrappers(subsystem_name, component_name):
        if wrapper_path.startswith("agent_core.engines.hud.") and not self._wrappers_active_for_hud():
            continue                                            # kill switch / no-context guard
        wrapper_class = self._load_validated_class(wrapper_path, interface)
        instance = wrapper_class(inner=instance, config=self.config, **self._wrapper_context)
    return instance

resolve() replaces its inline wrapper loop with instance = self._apply_wrappers(instance, subsystem_name, component_name, interface).
lib_bejson_modern_agent_engine_switcher.py — after the candidate health check passes:
wrapped_instance = self.router._apply_wrappers(
    candidate_instance, subsystem_name, component_name, interface)
...
self.router.reset(subsystem_name, component_name)
self.router._instances[cache_key] = wrapped_instance
# teardown: previous_instance is the WRAPPED instance; wrapper.close() delegates to inner.close()
...
return wrapped_instance

With no wrappers configured (all existing tests), _apply_wrappers returns the candidate unchanged — test_taxonomy_migration_parity type-name assertions stay green.
CognitiveToolExecutorWrapper: def __init__(self, inner, gatekeeper=None, config_dir=None, base_dir=None, config_manager=None, config=None, **ignored) — behavior otherwise identical; Phase 14 tests unaffected.
Wrapper emission points:
| Wrapper | Wraps | Emits |
|---|---|---|
| SessionTelemetryWrapper | transition_state, create_session | session.state_changed, session.created |
| ProviderTelemetryWrapper | complete | turn.started (dispatch), provider.token_metrics |
| ToolTelemetryWrapper | execute | action.tool_started/output/completed |
| OrchestratorTelemetryWrapper | run_turn | turn.started/completed |
Confirmation events come from the bridge — no gatekeeper wrapper needed.
class _HudTelemetryWrapperBase:                    # shared base in engines/hud/wrappers/
    def __init__(self, inner, config=None, telemetry_bus=None, **ignored):
        self._inner = inner
        self._bus = telemetry_bus
    def _emit(self, event_type: str, payload: Mapping[str, Any], session_uuid: str, tier: str) -> None:
        if self._bus is None:
            return
        try:
            self._bus.emit_nowait(HudEvent(0.0, "", 0, session_uuid, tier, event_type, payload=payload))
        except Exception:
            pass                                   # failure-proof: never raises / blocks / alters returns
    def health_check(self):  return self._inner.health_check()
    def capabilities(self):  return self._inner.capabilities()
    def close(self):         return self._inner.close()

11.2 Confirmation bridge (M1 closed — pseudocode)
class HudConfirmationBridge:
    def __init__(self, bus, interactive_enabled: bool, timeout_seconds: float):
        self._bus = bus
        self._interactive_enabled = interactive_enabled
        self.timeout_seconds = timeout_seconds
        self._pending: Dict[str, _PendingEntry] = {}      # request_id -> entry (M1: not scalar)
        self._active_session_uuid = ""

    def set_active_session(self, session_uuid: str) -> None:
        self._active_session_uuid = session_uuid          # called by HudController on session.selected/created

    async def decision_callback(self, action_request, assessment) -> str:
        if not self._interactive_enabled:
            return HUD_CONFIRM_RESULT_DECLINED            # fail-closed headless fallback
        request_id = secrets.token_hex(8)                 # fresh — never call_identifier
        nonce = hashlib.sha256(request_id.encode("utf-8")).hexdigest()[:HUD_CONFIRM_NONCE_HEX_LEN]
        now = time.monotonic()
        future = asyncio.get_running_loop().create_future()
        entry = _PendingEntry(request_id, action_request.session_uuid, future, nonce,
                              tool_name=action_request.tool_name,
                              risk_level=str(assessment.risk_level),
                              reason=str(assessment.reason),
                              sanitized_args_preview=self._redactor.redact_text(str(action_request.arguments))[:240],
                              arm_after=now + HUD_CONFIRM_ARMING_DELAY_SEC,
                              deadline=now + self.timeout_seconds)
        self._pending[request_id] = entry
        self._emit(HUD_EVENT_CONFIRM_REQUESTED, {         # immediate-flush event
            "request_id": request_id, "confirm_nonce": nonce,
            "session_uuid": entry.session_uuid, "tool_name": entry.tool_name,
            "risk_level": entry.risk_level, "reason": entry.reason,
            "sanitized_args_preview": entry.sanitized_args_preview,
            "arm_after_monotonic": entry.arm_after, "deadline_monotonic": entry.deadline,
        })
        try:
            return await asyncio.wait_for(future,
                                          self.timeout_seconds + HUD_CONFIRM_GUARD_MARGIN_SEC)
        except asyncio.TimeoutError:
            self._resolve(request_id, HUD_CONFIRM_RESULT_TIMEOUT, status="TIMEOUT")
            return HUD_CONFIRM_RESULT_TIMEOUT
        except asyncio.CancelledError:
            self._resolve(request_id, None, status="CANCELLED")
            raise                                         # M1: cancellation MUST propagate

    def set_interactive_enabled(self, enabled: bool) -> None:
        self._interactive_enabled = enabled
        if not enabled:                                   # degrade hook: fail closed fast
            for request_id in list(self._pending):
                self._resolve(request_id, HUD_CONFIRM_RESULT_DECLINED, status="DECLINED")

    def submit_operator_input(self, raw_input: str) -> Optional[str]:
        entry = self._focused_pending()                   # active session's newest pending, else newest overall
        if entry is None:
            return None
        text = raw_input.strip().lower()
        if text in ("n", "no"):
            self._resolve(entry.request_id, HUD_CONFIRM_RESULT_DECLINED, status="DECLINED")
            return HUD_CONFIRM_RESULT_DECLINED
        if text in (f"y {entry.nonce}", f"yes {entry.nonce}"):
            if time.monotonic() < entry.arm_after:
                self._feedback_error("too early — prompt is still arming")
                return None
            self._resolve(entry.request_id, HUD_CONFIRM_RESULT_APPROVED, status="APPROVED")
            return HUD_CONFIRM_RESULT_APPROVED
        self._feedback_error(f"ignored; approve with: y {entry.nonce}")
        return None

    def _resolve(self, request_id: str, result: Optional[str], status: str) -> None:
        entry = self._pending.pop(request_id, None)       # clears pending_confirmation always
        if entry is None:
            return
        if result is not None and not entry.future.done():
            entry.future.set_result(result)
        self._emit(HUD_EVENT_CONFIRM_RESOLVED,
                   {"request_id": request_id, "status": status})

Dispatcher interaction: PolicyConfirmationDispatcher wraps the callback in its own wait_for(timeout) (single timeout owner). On dispatcher timeout or orchestrator.cancel_turn, cancellation reaches the bridge → CancelledError branch emits CANCELLED, clears pending, re-raises → the turn ends CANCELLED with a CANCELLED audit row, never FAILED/E565.
11.3 Bus mechanics (H7/I14)
 * emit_nowait: redact → wrap payload MappingProxyType → bus stamps ts/seq (bus-owned monotonic counter) → enqueue. Off-loop callers (REST asyncio.to_thread workers, logging threads) marshal via loop.call_soon_threadsafe; RuntimeError (loop closed) → return False. Never blocks.
 * Queue full: increment dropped_event_count, record gap range, best-effort hud.bus_dropped marker when space frees. drain() delivers events and markers to subscribers in seq order; reducer + ledger both consume.
 * 10k-burst test asserts: no block, bounded memory, drop accounting exact, ledger gaps always marker-covered.
11.4 Overlay loader (M3c — additive on ModularConfig)
def with_overlay_file(self, overlay_path: Path) -> "ModularConfig":
    document = core_load_file(str(overlay_path))
    field_map = core_get_field_map(document)
    merged = dict(self._settings)
    for row in document["Values"]:
        key = str(row[field_map["setting_name"]])
        merged[key] = self._coerce_overlay_value(key, merged.get(key), row[field_map["setting_value"]])
    return ModularConfig(merged, discriminators=self._discriminators)

@staticmethod
def _coerce_overlay_value(key: str, existing: Any, value: Any) -> Any:
    if isinstance(existing, bool):
        if isinstance(value, bool):
            return value
        if isinstance(value, str) and value.strip().lower() in ("true", "false"):
            return value.strip().lower() == "true"
        raise AgentError(f"overlay value for {key!r} cannot coerce to bool", E_AGENT_HUD_CAPABILITY_UNSUPPORTED)
    if isinstance(existing, int) and not isinstance(existing, bool):
        try:
            return int(str(value))
        except ValueError as exc:
            raise AgentError(f"overlay value for {key!r} cannot coerce to int", E_AGENT_HUD_CAPABILITY_UNSUPPORTED) from exc
    if isinstance(existing, float):
        try:
            return float(str(value))
        except ValueError as exc:
            raise AgentError(f"overlay value for {key!r} cannot coerce to float", E_AGENT_HUD_CAPABILITY_UNSUPPORTED) from exc
    if isinstance(existing, list) and isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError as exc:
            raise AgentError(f"overlay value for {key!r} cannot coerce to list", E_AGENT_HUD_CAPABILITY_UNSUPPORTED) from exc
    return value

hud_interactive sets only gatekeeper_auto_approve_up_to="MEDIUM" (string→string, passthrough). Coercion exists so no future overlay can reintroduce B1.
11.5 ComponentInitArgsFactory (H10)
Lives in agent_core/hud/ (SPI + config imports only; live stacks injected). Mirrors composer kwarg construction so slot [3] can call EngineSwitchCoordinator.swap(..., **factory.kwargs_for(subsystem, component)):
| Component | kwarg source |
|---|---|
| provider.provider_transport | credential_resolver=provider_stack.credential_resolver + config caps (same keys as compose_provider_stack) |
| session.session_manager | registry/shard_store/audit/state_machine/inspector from storage+session stacks |
| action.tool_executor | gatekeeper/containment from action stack, supervisor from process stack, atomic_writer from storage |
| process.process_recorder | shard_store/registry from storage |
| event_loop.orchestrator | all stack refs + data_root |
11.6 TerminalGuard & SIGINT chaining (D12)
 * Capture termios.tcgetattr once; idempotent restore() emits \033[r\033[?1049l\033[?25h\033[0m\n + termios restore. Hooked to atexit, try/finally, chained sys.excepthook. Never couples to /proc.
 * Signals via signal.signal(sig, chained), capturing signal.getsignal(sig) before installation (does not clobber orchestrator loop handlers). Chained handler: restore terminal → SIGINT: double-press within HUD_DOUBLE_INTERRUPT_WINDOW_SEC while IDLE → quit; else controller on_interrupt (cancel active turn); other signals → delegate to prior handler if callable.
 * Coroutine scheduling from the handler via loop.call_soon_threadsafe.
11.7 Sessions (D13/H2)
 * PR 2: switching restricted to in-process sessions. Transcript hydration read-only via shard_store.load_shards(sid, "TURNS") (role map USER/MODEL/TOOL; blob spill read from data/sessions/<uuid>/blobs/<sha>). compact_session feature-detected: try/except NotImplementedError → "unsupported by active engine" badge.
 * PR 4: non-duplicating resume + guard:
async def open_session(self, session_uuid=None, environment=None):
    if session_uuid and self._session_exists_on_disk(session_uuid):
        raise AgentError(f"session {session_uuid} exists; use resume_session",
                         E_AGENT_SESSION_ISOLATION_BREACH)
    ...  # existing create path unchanged

async def resume_session(self, session_uuid: str) -> SessionStateContext:
    ctx = self.session_manager.get_session(session_uuid)         # hydrates from registry
    self._session_workspaces[session_uuid] = self.workspace_for_session(session_uuid)
    self._session_messages[session_uuid] = self._hydrate_messages_from_turns(session_uuid)
    return ctx

Regression test: open_session(existing_uuid) raises the typed error; registry record_uuid set stays duplicate-free (E93 never reachable via HUD).
11.8 Logging bridge
HudLoggingBridgeHandler(logging.Handler): on interactive start detach StreamHandlers bound to stdout/stderr from root; route redacted single-line records through the bus (thread-safe per §11.3); restore originals on hud_stop()/crash. run_agent.main() keeps logging.basicConfig(stream=sys.stderr) for the legacy path.
11.9 Replay
--hud-replay: load ledger → verify_document (Core integrity + per-row digests) → seq continuity with marker-covered gaps only → drive reduce_hud_state with recorded ts → RenderScheduler in virtual-clock/unthrottled mode → render via target engine. Tamper or unmarked gap → E585, exit 20.
§12. File-by-File Build Matrix & Test Acceptance (PR 0–PR 4)
Gates run python3 -m unittest discover -s dev/tests -p "test_*.py". I2 applies to every new file in every PR.
| PR | Create / Update | Acceptance Gate |
|---|---|---|
| 0 | dev/hud_decisions.md (D1–D15), dev/tools/patch_hud_config_104a.py (§13.2), config/profiles/hud_interactive.104a.bejson | D1 reconciled; patcher self-test passes on its own False defaults (C1 regression); --verify/--repair heals stringified booleans; native-type assertion subsystem_enabled("hud") is True; overlay type-coercion test (M3c); 580–599 + 760–779 verified free in real Libraries_105 ledger; sync window/range update + dry-run diff; .fallbacks wire encoding confirmed; D1–D15 signed. (Textual, atomic-writer, switcher-filename, ModularConfig-signature, shard-kind checks: already closed — §2.2) |
| 1 | Create: HUD SPI; agent_core/hud/{capabilities,redactor,reducer,confirmation_bridge,slot_registry,terminal_guard,logging_bridge}.py; engines/hud/{bus_async,headless_cli}.py; engines/hud/wrappers/ (4); engines/hud/slots/placeholder.py; registry/…hud_composer.py; config/hud_slots.104a.bejson; test_hud_01_constants_and_gates.py, test_hud_02_bus_reducer_confirm.py. Update (enumerated): errors (MAXIMUM=599, docstring); constants (§4.3); config via patcher (46 rows); catalog (+19→46); test_taxonomy_migration_parity.py (38 enumerated; baseline_v1 stays 23 byte-stable); test_phase10 (520–599); test_engine_import_boundaries.py (+"hud", recursive over engines/hud/ incl. wrappers/slots); router (_wrapper_context, set_wrapper_context, _apply_wrappers + guard); switcher (re-wrap); CognitiveWrapper (config=None, **ignored); ModularConfig.with_overlay_file; run_agent.py (minimal `--hud headless | auto`, bus context attach, bridge callback) |
| 2 | Create: hud_formatting.py (§9.1); engine_hud_mobile_tuipref.py; 5 active slot engines; test_hud_03_mobile_tuipref_compliance.py. Update: --promote-active-slots (5 impl flips; count stays 38); in-process switching + TURNS hydration; compact feature-detect | \033[2J\033[H prefix; machine-measured fixtures: rules exactly 57 zero-lead, all main lines ≤57, strip rows 54 (D15 fixture law — M2); submenu ≤46 on 44 frame; strip-scoped no-Key: Value | linter; Law 3 casing; MobileInputBuffer survives 20 background redraws; TerminalGuard.restore(); Mn/Me/VS16/ZWJ width tests; GATED>STGD>live badge precedence |
| 3 | Create: engine_hud_desktop_decstbm.py, engine_hud_desktop_textual.py (pin textual==8.2.8), test_hud_04_desktop_hud_engines.py | DECSTBM margins + \0337/\0338; 15-cell meter at 0/59/60/89/90/100%; W=100 vs W=130; rows<12 → mobile fallback; textual-absent fallback; <16 ms p95 render; 50 ms ESC/Alt disambiguation test |
| 4 | Create: hud_controller.py, hud_replay.py, test_hud_05_hotswap_and_logging.py, test_hud_06_replay_and_placeholders.py. Update: full CLI surface preserving real flags; exit_code_for + dynamic show_engines; resume_session + open_session guard + duplicate-UUID regression test; schema_registry + generate_schema_registry.py (hud_replay); ComponentInitArgsFactory; doc-sync ledger below; D8 version sync | Mid-turn viewport swap zero drops; core swap E558 mid-turn and re-wraps at IDLE; logging capture/restore; ≤10 Hz; replay determinism via virtual clock + E585 tamper + marker-covered gaps; staged slots [5]–[8] safe; manual Linux/tmux/Termux pass (DECSTBM scrollback, Alt+M, SIGWINCH, ✓ alignment, cbreak) |
PR 4 doc-sync & version ledger: bejson_project.json · run_agent.py (constants + 10102 docstring) · dev/CHECKLIST.md (10101 header; close stale items: MFDB built, rename done, LICENSE done) · dev/change-log.md (correct PKG112 stream_complete overstatement) · dev/security-notes.md (248/257→568/577; Termux nuance — Rev 3 records a full Termux run on 3.14.8, 138/138; the 3.12-specific fix remains unverified on-device) · README.md (phantom CLI removal, real flags, 182-test reality, bubble table vs disk) · FEATURE_MAP.md · docs/technical_overview.md · diagram JSON/HTML (add Tier 7) · RestProviderTransport.DEFAULT_MODEL_NAME 3_8→3_6 · GATE_REGISTRY "14-state"→15 · bubble 115% normalization note · opt-in catalog ID normalization.
§13. Ready-to-Drop-In PR 0 Artifacts
13.1 dev/hud_decisions.md
# Tier 7 HUD — PR 0 Owner Decisions & Baseline Gate (Rev 4)
Status: PENDING_SIGN_OFF | Target: Modern_Agent_Design V10109-PKG114

| ID | Decision | Locked Default | Sign-Off |
|---|---|---|---|
| D1 | Baseline reconciliation | Recorded 182/182 green. Re-run; name Audit #1's sandbox failure if it reproduces, else record sandbox-specific. No assumed failure. | [ ] |
| D2 | Interactive gatekeeper | hud_interactive overlay: gatekeeper_auto_approve_up_to="MEDIUM"; interactive TTY only; headless/CI untouched | [ ] |
| D3 | Discriminators | Reuse SUBSYSTEM/COMPONENT/EXECUTION/SECURITY; test_known_discriminators untouched | [ ] |
| D4 | Config authoring | Rev 4 patcher only; generate_component_config.py deprecated (destructive) | [ ] |
| D5 | Submenu width | Fixed 44-col frame (30–46 law); per-line <= 46 | [ ] |
| D6 | Mobile input | tty.setcbreak + MobileInputBuffer; canonical redraw-pause fallback | [ ] |
| D7 | Anti-typeahead | TCIFLUSH + 350 ms arming + y <sha256(fresh request_id)[:3]>; n declines | [ ] |
| D8 | Version sync | HUD reads constants.PROJECT_VERSION; repo-wide sync PR 4 per full ledger | [ ] |
| D9 | Naming & offset | test_hud_01..06; verify 580–599 AND 760–779 free in Libraries_105 errors.bejson | [ ] |
| D10 | Cognitive visibility | slot.mfdb_logs surfaces cognitive gate, TaskQueue, MFDB 1.40 + 1.31, redacted logs | [ ] |
| D11 | Instrumentation | Wrappers-only with router wrapper-context injection + kill-switch guard (I5); H11 swap re-wrap; CognitiveWrapper config=None, **ignored | [ ] |
| D12 | SIGINT ownership | Chaining TerminalGuard; double Ctrl+C 1.5 s IDLE exit; atexit/finally backstop | [ ] |
| D13 | Session resume | PR 2 in-process + TURNS hydration; PR 4 non-duplicating resume_session + guard | [ ] |
| D14 | Replay storage | Registered hud_replay entity (shard/event/HUDREPLAY/event_row_sha256_digest); shard-kind safety verified | [ ] |
| D15 | Telemetry strip | 2+8/8/6/6/6/6/7/5=54 authoritative; fixture law — rules 57/44 zero-lead, measured fixtures | [ ] |

13.2 dev/tools/patch_hud_config_104a.py (Rev 4 — C1/C3c/M3b closed)
#!/usr/bin/env python3
"""patch_hud_config_104a.py | Rev 4 idempotent additive BEJSON 104a patcher for Tier 7 HUD.
Native JSON types only (gate_enabled is `val is True`). All 9 slot rows, 3 renderer .fallbacks
arrays, 4 core .wrappers rows (merge-append, never silent-skip). verify() checks native types
for every boolean and expected values under --strict-defaults (C1). Writes via the repository
atomic writer. Never touches non-HUD rows. Never run generate_component_config.py. | 10109
"""
from __future__ import annotations
import argparse
import importlib
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))
sys.dont_write_bytecode = True

from agent_core.primitives.lib_bejson_modern_agent_atomic_writer import write_document_atomically  # noqa: E402
from agent_core.primitives.lib_bejson_modern_agent_config import ModularConfig  # noqa: E402

DEFAULT_CONFIG = PROJECT_ROOT / "config" / "config.json"
CATALOG_PATH = PROJECT_ROOT / "config" / "engine_catalog.104a.bejson"
SLOTS_PATH = PROJECT_ROOT / "config" / "hud_slots.104a.bejson"

H = "agent_core.engines.hud."
BUS = H + "lib_bejson_modern_agent_engine_hud_bus_async.AsyncRingTelemetryBusEngine"
HEADLESS = H + "lib_bejson_modern_agent_engine_hud_headless_cli.HeadlessCliHudEngine"
MOBILE = H + "lib_bejson_modern_agent_engine_hud_mobile_tuipref.MobileTuiPrefHudEngine"
DESKTOP = H + "lib_bejson_modern_agent_engine_hud_desktop_decstbm.DesktopDecstbmHudEngine"
TEXTUAL = H + "lib_bejson_modern_agent_engine_hud_desktop_textual.DesktopTextualHudEngine"
PLACEHOLDER = H + "slots.lib_bejson_modern_agent_engine_hud_slot_placeholder.PlaceholderSlotEngine"
WRAP = H + "wrappers.lib_bejson_modern_agent_engine_hud_wrap_"
SLOT = H + "slots.lib_bejson_modern_agent_engine_hud_slot_"

SLOT_COMPONENTS = (
    "slot_conversation", "slot_sessions", "slot_engine_router", "slot_gatekeeper",
    "slot_context_bubble", "slot_job_runner", "slot_subagents", "slot_mfdb_logs",
    "slot_config_gates",
)
# PR 2 promotions (count stays 38; only values flip):
ACTIVE_SLOT_PROMOTIONS = {
    "component.hud.slot_conversation.implementation": SLOT + "conversation.ConversationSlotEngine",
    "component.hud.slot_sessions.implementation": SLOT + "sessions.SessionsSlotEngine",
    "component.hud.slot_engine_router.implementation": SLOT + "engine_router.EngineRouterSlotEngine",
    "component.hud.slot_gatekeeper.implementation": SLOT + "gatekeeper.GatekeeperSlotEngine",
    "component.hud.slot_config_gates.implementation": SLOT + "config_gates.ConfigGatesSlotEngine",
}

# (key, NATIVE value, discriminator, description) — 46 rows:
# 21 infra/execution + 18 slot (9x2) + 3 fallbacks + 4 wrappers
HUD_CONFIG_ROWS = [
    ("subsystem.hud.enabled", True, "SUBSYSTEM", "Master enable gate for Tier 7 HUD."),
    ("component.hud.telemetry_bus.enabled", True, "COMPONENT", "Enable Tier 7 telemetry bus."),
    ("component.hud.telemetry_bus.implementation", BUS, "COMPONENT", "TelemetryBusInterface engine."),
    ("component.hud.renderer_headless.enabled", True, "COMPONENT", "Enable headless HUD."),
    ("component.hud.renderer_headless.implementation", HEADLESS, "COMPONENT", "Headless CLI HUD renderer."),
    ("component.hud.renderer_mobile.enabled", True, "COMPONENT", "Enable Mobile TUI-PREF HUD."),
    ("component.hud.renderer_mobile.implementation", MOBILE, "COMPONENT", "Mobile TUI-PREF HUD renderer."),
    ("component.hud.renderer_desktop.enabled", True, "COMPONENT", "Enable DECSTBM Desktop HUD."),
    ("component.hud.renderer_desktop.implementation", DESKTOP, "COMPONENT", "Stdlib DECSTBM Desktop HUD renderer."),
    ("component.hud.renderer_desktop_textual.enabled", True, "COMPONENT", "Enable optional Textual HUD."),
    ("component.hud.renderer_desktop_textual.implementation", TEXTUAL, "COMPONENT", "Optional Textual Desktop HUD renderer."),
    ("component.hud.slot_placeholder.enabled", True, "COMPONENT", "Enable placeholder slot engine."),
    ("component.hud.slot_placeholder.implementation", PLACEHOLDER, "COMPONENT", "PlaceholderSlotEngine for STGD/unbuilt slots."),
    ("hud.viewport.mode", "auto", "EXECUTION", "Viewport: auto|mobile|desktop|desktop-textual|headless."),
    ("hud.alt_screen_mode", "default", "EXECUTION", "Alt-screen policy: default|always|never."),
    ("hud.color.policy_8_1_accent", "#DE2626", "EXECUTION", "Policy 8.1 red accent hex."),
    ("hud.color.force_16_color", False, "EXECUTION", "Force 16-color ANSI fallback."),
    ("hud.osc_title_enabled", True, "EXECUTION", "Emit OSC 0 window titles in Desktop modes."),
    ("hud.replay_log_enabled", True, "EXECUTION", "Write redacted HudEvents to registered hud_replay ledger."),
    ("hud.refresh_hz", 10, "EXECUTION", "RenderScheduler Hz; clamped to HUD_MAX_REFRESH_HZ."),
    ("hud.strict_tuipref_width_guard", False, "EXECUTION", "Raise E581 on overflow (tests)."),
]
for _slot in SLOT_COMPONENTS:  # all 9 exist from PR 1; staged/unbuilt -> placeholder
    HUD_CONFIG_ROWS.append((f"component.hud.{_slot}.enabled", True, "COMPONENT", f"Enable {_slot}."))
    HUD_CONFIG_ROWS.append((f"component.hud.{_slot}.implementation", PLACEHOLDER, "COMPONENT",
                            f"{_slot} engine (placeholder until promoted)."))
HUD_CONFIG_ROWS += [
    ("component.hud.renderer_mobile.fallbacks", [HEADLESS], "COMPONENT", "Mobile renderer fallback chain."),
    ("component.hud.renderer_desktop.fallbacks", [MOBILE, HEADLESS], "COMPONENT", "Desktop renderer fallback chain."),
    ("component.hud.renderer_desktop_textual.fallbacks", [DESKTOP, MOBILE, HEADLESS], "COMPONENT",
     "Textual renderer fallback chain."),
    ("component.session.session_manager.wrappers", [WRAP + "session.SessionTelemetryWrapper"], "COMPONENT",
     "HUD telemetry wrapper (D11 wrappers-only)."),
    ("component.provider.provider_transport.wrappers", [WRAP + "provider.ProviderTelemetryWrapper"], "COMPONENT",
     "HUD telemetry wrapper (D11)."),
    ("component.action.tool_executor.wrappers", [WRAP + "tool.ToolTelemetryWrapper"], "COMPONENT",
     "HUD telemetry wrapper (D11)."),
    ("component.event_loop.orchestrator.wrappers", [WRAP + "orchestrator.OrchestratorTelemetryWrapper"], "COMPONENT",
     "HUD telemetry wrapper (D11)."),
]

HUD_KEY_PREFIXES = ("subsystem.hud.", "component.hud.", "hud.")
EXPECTED_BOOLEANS = {k: v for k, v, *_ in HUD_CONFIG_ROWS if isinstance(v, bool)}
INTEGER_KEYS = {k for k, v, *_ in HUD_CONFIG_ROWS if isinstance(v, int) and not isinstance(v, bool)}
LIST_KEYS = {k for k, v, *_ in HUD_CONFIG_ROWS if isinstance(v, list)}
HUD_OWNED_KEYS = {k for k, *_ in HUD_CONFIG_ROWS}


def _load(path: Path) -> dict:
    doc = json.loads(path.read_text(encoding="utf-8"))
    if doc.get("Format") != "BEJSON" or doc.get("Format_Version") != "104a":
        raise SystemExit(f"Not a BEJSON 104a file: {path}")
    return doc


def _cols(doc: dict) -> dict:
    return {f["name"]: i for i, f in enumerate(doc["Fields"])}


def apply_rows(doc: dict, repair: bool) -> tuple:
    idx = _cols(doc)
    existing = {row[idx["setting_name"]]: row for row in doc["Values"]}
    added, merged, repaired = [], [], []
    for key, value, disc, desc in HUD_CONFIG_ROWS:
        if key not in existing:
            row = ["" for _ in idx]
            row[idx["setting_name"]] = key
            row[idx["setting_value"]] = value                    # NATIVE bool/int/list/str
            row[idx["description"]] = desc
            row[idx["discriminator"]] = disc
            doc["Values"].append(row)
            added.append(key)
            continue
        row = existing[key]
        cell = row[idx["setting_value"]]
        if key in LIST_KEYS:                                     # C3c: merge-append, never silent-skip
            current = list(cell) if isinstance(cell, list) else []
            missing = [item for item in value if item not in current]
            if missing:
                row[idx["setting_value"]] = current + missing    # dedupe, order-preserving
                merged.append(key)
        elif repair and key in HUD_OWNED_KEYS:                   # heal stringified HUD scalars
            if key in EXPECTED_BOOLEANS and isinstance(cell, str) and cell.strip().lower() in ("true", "false"):
                row[idx["setting_value"]] = cell.strip().lower() == "true"
                repaired.append(key)
            elif key in INTEGER_KEYS and isinstance(cell, str) and cell.strip().isdigit():
                row[idx["setting_value"]] = int(cell.strip())
                repaired.append(key)
    return added, merged, repaired


def verify(path: Path, strict_defaults: bool = False) -> None:
    config = ModularConfig.from_file(path)
    assert config.subsystem_enabled("hud") is True, "subsystem.hud.enabled must be native True"
    for key, expected in EXPECTED_BOOLEANS.items():              # C1: type check for ALL booleans
        actual = config.get(key)
        assert type(actual) is bool, f"{key} must be native bool, got {type(actual).__name__}"
        if strict_defaults:
            assert actual is expected, f"{key} expected {expected}, got {actual}"
    for key in INTEGER_KEYS:
        actual = config.get(key)
        assert isinstance(actual, int) and not isinstance(actual, bool), f"{key} must be native int"
    for comp in ("renderer_mobile", "renderer_desktop", "renderer_desktop_textual"):
        assert config.component_fallbacks("hud", comp), f"{comp} missing .fallbacks"
    impl_count = len([k for k in config._settings if k.endswith(".implementation")])
    assert impl_count == 38, f"expected 38 implementation keys (23 core + 15 HUD), found {impl_count}"


def apply_catalog() -> int:
    doc = _load(CATALOG_PATH)
    idx = _cols(doc)
    existing_ids = {row[idx["engine_id"]] for row in doc["Values"]}
    added = []
    for engine_id, subsystem, component, cls_path, role, status, description in HUD_CATALOG_ROWS:
        if engine_id in existing_ids:
            continue
        values = {
            "engine_id": engine_id, "subsystem": subsystem, "component": component,
            "class_path": cls_path, "implementation": cls_path, "role": role,
            "platforms": "linux,termux,macos", "status": status, "description": description,
        }
        row = ["" for _ in idx]
        for col_name, col_idx in idx.items():
            if col_name in values:
                row[col_idx] = values[col_name]
        doc["Values"].append(row)
        added.append(engine_id)
    if added:
        write_document_atomically(CATALOG_PATH, doc)
    print(f"Catalog added: {len(added)} (total expected 46)")
    return 0


def apply_slots_manifest() -> int:
    if SLOTS_PATH.exists():
        doc = _load(SLOTS_PATH)
        slot_ids = {row[0] for row in doc["Values"]}
        missing = {f"slot.{name.removeprefix('slot_')}" for name in SLOT_COMPONENTS} - slot_ids
        if missing:
            raise SystemExit(f"hud_slots manifest missing slot_ids: {sorted(missing)}")
        print("hud_slots manifest present and complete.")
        return 0
    write_document_atomically(SLOTS_PATH, HUD_SLOTS_MANIFEST)    # §8.1 document, verbatim
    print(f"Wrote {SLOTS_PATH}")
    return 0


def promote_slots(doc: dict) -> list:
    idx = _cols(doc)
    flipped = []
    for row in doc["Values"]:
        key = row[idx["setting_name"]]
        if key in ACTIVE_SLOT_PROMOTIONS:
            target = ACTIVE_SLOT_PROMOTIONS[key]
            module, _, cls = target.rpartition(".")
            getattr(importlib.import_module(module), cls)        # fail closed if not importable
            if row[idx["setting_value"]] != target:
                row[idx["setting_value"]] = target
                flipped.append(key)
    return flipped


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Rev 4 additive HUD config patcher (native types).")
    ap.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--repair", action="store_true", help="heal stringified HUD booleans/ints")
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--strict-defaults", action="store_true", help="verify expected default values too")
    ap.add_argument("--catalog", action="store_true", help="append 19 HUD catalog rows idempotently")
    ap.add_argument("--slots", action="store_true", help="write/verify config/hud_slots.104a.bejson")
    ap.add_argument("--promote-active-slots", action="store_true", help="PR 2: flip 5 slot implementations")
    args = ap.parse_args(argv)

    if args.catalog:
        return apply_catalog()
    if args.slots:
        return apply_slots_manifest()
    if args.verify:
        verify(args.config, strict_defaults=args.strict_defaults)
        print(f"VERIFY OK: {args.config}")
        return 0

    doc = _load(args.config)
    added, merged, repaired = apply_rows(doc, repair=args.repair)
    flipped = promote_slots(doc) if args.promote_active_slots else []
    print(f"Adding: {len(added)} | Merge-appended: {len(merged)} | Repaired: {len(repaired)} | Promoted: {len(flipped)}")
    if args.apply and (added or merged or repaired or flipped):
        write_document_atomically(args.config, doc)              # repo atomic writer: fsync + dir fsync + mode
        verify(args.config, strict_defaults=args.strict_defaults) # post-apply: respect --strict-defaults
        print(f"Patched atomically + verified: {args.config}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

HUD_CATALOG_ROWS and HUD_SLOTS_MANIFEST are the §8.4 table and §8.1 document embedded verbatim as module constants (mechanical data; omitted here for brevity but mandatory in the shipped file).
13.3 config/profiles/hud_interactive.104a.bejson
{
  "Format": "BEJSON", "Format_Version": "104a", "Format_Creator": "Elton Boehnen",
  "Records_Type": ["Runtime_Profile_Overlay"],
  "Fields": [
    {"name": "setting_name", "type": "string"},
    {"name": "setting_value", "type": "string"},
    {"name": "description", "type": "string"}
  ],
  "Values": [
    ["gatekeeper_auto_approve_up_to", "MEDIUM",
     "Interactive HUD: HIGH-risk actions surface in the confirmation bridge; CRITICAL stays hard-denied. Loaded only for interactive TTY viewports (D2)."]
  ]
}

§14. Post-HUD Feature Ingestion Playbook (Zero Renderer Edits)
Worked example (lib/Job):
 * Emit: bus.emit_nowait(HudEvent(0.0, "", 0, sid, "T6", HUD_EVENT_SLOT_UPDATED, payload={"slot_id": "slot.job_runner", "badge": "2/5", "summary_lines": [...]})) — bus stamps ts/seq, redacts, wraps payload.
 * Reduce: project the new immutable slice in reduce_hud_state().
 * Implement: agent_core/engines/hud/slots/lib_bejson_modern_agent_engine_hud_slot_job_runner.py (HudPanelSlotInterface); catalog it via --catalog extension row.
 * Flip: point component.hud.slot_job_runner.implementation at the new engine (native types; extend ACTIVE_SLOT_PROMOTIONS), update the enumerated HUD set in the parity test intentionally, re-run test_hud_03 + parity.
§15. Verification Status Register
| Category | Items |
|---|---|
| Closed (evidence on disk/PyPI) | atomic writer symbols · engine_switcher.py filename · ModularConfig.__init__ signature · hud_replay shard-kind consumer safety · textual 8.2.8 pin + run_async(inline=False) |
| Open (PR 0 execution-only) | lib/ contents + VENDOR_MANIFEST 90-file parity · Libraries_105 errors.bejson freedom of 580–599 and 760–779 · identity of Audit #1's sandbox failure (D1) · live Termux behavior incl. optional pip install textual==8.2.8 on-device |
| Conceded & baked in | C1 verify/False defaults · C2 bus injection · C3 kill switch + baseline guarantee + merge-append · M1 cancellation/pendings/degrade · M2 measured fixtures · M3b literal paths + implemented modes · M3c overlay coercion |
Sign-off: Rev 4 consolidated plan complete and internally lockstep — counts (38/46), errors (580–586/587-reserved, 520–599), strip geometry (54 within 57), fixture law (rules 57/44 zero-lead), D1–D15, I1–I14, and the three-file intentional test-edit list are consistent across every section. PR 0 starts with §13 artifacts + the D1–D15 gate; nothing lands in agent_core/ before sign-off.

