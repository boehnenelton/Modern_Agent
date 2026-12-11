## PKG120 (2026-12-03) - Mobile HUD 53-Column Termux Calibration
- Reduced `HUD_MOBILE_MAX_COLS` from `57` to `53` (`57 - 4` wrapped divider characters observed on Termux) so every divider, title, telemetry strip row, and 3-column action grid row fits cleanly without wrapping.
- Rebalanced `STRIP_COLUMNS` to `2 + 7+8+5+6+6+6+7+5 = 52 <= 53` and 3-column action grid cells to `17` chars (`1 + 51 = 52 <= 53`).
- Updated `test_hud_03_mobile_tuipref_compliance.py` and synced `agent_core/` to `revendor/libraries_105/Lib_PY/Modern_Agent/`.

## PKG119 (2026-12-03) - Legacy Launcher Hotfix
- Fixed `NameError: name 'bus' is not defined` in `run_agent.py:run_conversation()` by moving `bus.register_secret` / `bridge._redactor.register_secret` into `run_hud_conversation()` where `bus` and `bridge` are instantiated.
- Added regression test `test_run_conversation_legacy_loop_has_no_hud_bus_reference` in `dev/tests/test_hud_06_replay_and_placeholders.py`.

## PKG118 (2026-12-03) - Rev 4 Plan Audit Remediation
- Fixed `AsyncRingTelemetryBusEngine.subscribe(replay_pre_attach=True)` double-delivery of queued pre-attach events that caused duplicate `event_seq` rows in `HudReplayLedger` (`E585`).
- Added coalesced event-loop auto-drain (`_scheduled_drain`) on `AsyncRingTelemetryBusEngine` so live turns deliver `HUD_EVENT_CONFIRM_REQUESTED` and state transitions immediately while awaiting operator approval.
- Forwarded `strict_hud=strict_hud` from `compose_hud_stack()` to `resolve_hud_renderer()` so `--strict-hud` enforces `E586` (exit 20) end-to-end.
- Registered resolved `CredentialResolverInterface` secrets on the telemetry bus and confirmation bridge `HudRedactor` in `run_agent.py` (§7.2).
- Synced `bridge.set_interactive_enabled()`, logging capture, and terminal guard in `run_agent.py` against the post-degradation effective renderer mode, and extended E580 fallback to cover `component.hud.telemetry_bus.enabled=False`.
- Resolved canonical SPI interfaces in `HudController.handle_command("swap_engine")` when omitted by Slot 3 (`EngineRouterSlotEngine`), and hydrated session transcript on `resume_session`.
- Wired `replay_hud_ledger()` through `RenderScheduler(unthrottled=True, clock_fn=...)` (§11.9) and replaced raw string slicing in `PlaceholderSlotEngine` with `clip_visible()` (§9.1).
- Updated `bejson_project.json` (`Package_Version` 118, `Archive_Filename`, `Versioned_UUID`, `Last_Modified`), `run_agent.py` (`PACKAGE_VERSION = "118"`), synced `agent_core/` to `revendor/libraries_105/Lib_PY/Modern_Agent/`, and added 5 regression tests in `test_hud_06_replay_and_placeholders.py`.

# Change Log

## V10109-PKG114 (2026-12-02)
- Refreshed vendored libs from libraries_105 PKG139 (re-pinned plugins, regenerated freeze manifest); regenerated VENDOR_MANIFEST (90 files); 182/182 tests pass.

## V10109-PKG113 (2026-11-30) — Rev 4.1 Phases 0, 4, 5 & 6 Execution
- Synced all 17+13 Release 310 `lib/Core` files and updated `lib/AI_Extensions` cognitive suite; regenerated `VENDOR_MANIFEST.104a.bejson`.
- Staged 11/11 verified `Agentic_Cognitive_Core` tables at `data/cognitive/` (`strict_fk=True` PASS) and shipped `config/cognitive_core_gate.105a.bejson`.
- Added `CognitiveToolExecutorWrapper` (real Gatekeeper-wrapped Format 105 writes/reads) and `AiCoreInteractionsTransportEngine` (session-store chain persistence, `tool_loop_enabled=False`) with Phase 14 & 15 tests (181/181 passing).
- Added `dev/tools/sync_to_libraries_105.py` (`--dry-run`/`--apply`, Option B `+180` offset) and synced all 91 `agent_core` modules to `Libraries_105/Lib_PY/Modern_Agent`.

## V10108-PKG112 (2026-11-29) — Pre-Multi-Engine Taxonomy Refactor
- Added `StateMachineInterface`, `AuditTrailInterface`, `EngineHealthReport`, `EngineLifecycleMixin`, and additive SPI defaults (`hydrate_messages`, `compact_session`, `steer_turn`; note `complete()` only — no `stream_complete`).
- Created subsystem-partitioned `agent_core/engines/<subsystem>/` tree with 25 canonical strategy-named engines and converted legacy `*_components.py` modules into 1-release compatibility shims.
- Extracted shared pure Tier 5 helpers (`confinement_helpers.py`, `env_scrub.py`) and removed concrete session imports from `session_composer.py`.
- Upgraded `ComponentRouter` with health-checked `fallbacks` (`E574`) and decorator `wrappers`; added `EngineSwitchCoordinator` (`E573`/`E558`) and `ModularConfig.get_engine_setting()` legacy alias support.
- Added `dev/tools/migrate_engine_taxonomy.py`, migrated all 23 active `config/config.json` slots, generated `config/engine_catalog.104a.bejson` and `config/profiles/baseline_v1.104a.bejson`, added `--list-engines` to `run_agent.py`, and added AST boundary + taxonomy parity tests (171 tests passing).

10106 | 2026-11-21
- New: free OpenRouter model puller (provider/lib_bejson_modern_agent_free_models), `run_agent.py --pull-free-models` writes data/free_models/openrouter_free_models.104a.bejson.
- New: errors 578 (fetch failed), 579 (bad response). 11 new tests.

10104 | 2026-11-20
- Changed: vendored libraries resynced to libraries_105 V5.9.14 PKG126: AI_Core `profiles` 2.0.2 and AI_Extensions `profile_compiler` 1.0.1 (version bump only, same behavior as the 2.0.1 / 1.0.0 already vendored), AI_Core `AGENTS.md` and AI_Extensions `README.md` refreshed. No agent code changed.
- Changed: lib/VENDOR_MANIFEST.104a.bejson regenerated (the phase 10 drift guard flagged the resync before regeneration).
- Docs NOT yet corrected (unchanged from 10103): README (still says V10102-PKG102), technical_overview, Design doc.
10103 | 2026-11-19
- Changed: error codes renumbered 201-257 -> 521-577 (reserved Agent Core range 520-579; old range collided with AI 200-249 and Standards 250-269).
- Changed: REST transport now imports lib_bejson_AI_Core_models; pre-rename lib/AI removed.
- Changed: vendored AI_Core 2.1.1 (single default model gemini-3.8-flash, env_vault fallback roots); AI_Extensions and Job vendored (staged, not wired).
- New: lib/VENDOR_MANIFEST.104a.bejson + dev/tools/make_vendor_manifest.py + test_phase10 drift guards.
- Fixed: LICENSE is the canonical PolyForm Noncommercial 1.0.0 text.
- Docs NOT yet corrected: README, technical_overview, Design doc still describe old codes/layout.
10102 | 2026-11-17
- Fix: process supervisor no longer treats a finished command as timed out when a background job inherits its pipes (asyncio Process.wait blocked on Python 3.12). Polls the return code instead.
- New: AICoreProviderTransport (engines), config-selected; vendored AI_Core 2.1.0 / Release 301 in lib/AI_Core.
- New: strict action-tag parser (provider/), opt-in XML channel, default off.
- New: errors 256 (provider capability missing) and 257 (action parse failed).
- New: config rows provider_ai_core_*, provider_tool_channel, provider_action_tags_*; composer passes them; REST transport ignores adapter-only options.
- New: run_agent.py, LICENSE, README, bejson_project.json (Project_GUID left as GUID_PLACEHOLDER).
- Tests: phase 7, 8, 9 (62 new). Total 133.
10101 | 2026-11-17 | Baseline (71 tests).

## V10109-PKG115 (2026-12-02) - Tier 7 HUD Full-Spectrum Integration (Rev 4 Consolidated)
- Implemented PR 0-PR 4 Tier 7 HUD microkernel: HUD SPI, TelemetryBusEngine, 4 failure-proof wrappers with router wrapper-context injection & kill-switch guard, pure HudSnapshot reducer, RenderScheduler, HudConfirmationBridge, TerminalGuard, HudLoggingBridgeHandler, 9 router-resolved panel slots (5 active promoted + 4 staged), Mobile TUI-PREF 57-col renderer, Desktop DECSTBM renderer, optional Textual renderer, HudController, and registered BEJSON 105a hud_replay ledger.
- Added non-duplicating orchestrator.resume_session() and open_session() duplicate-UUID guard (D13).
- Updated run_agent.py CLI with --hud, --hud-format, --alt-screen, --hud-replay, --strict-hud, exit_code_for(), and dynamic show_engines() count (38 implementation keys, 46 catalog entries).
- Note: PKG112 change-log reference to stream_complete is corrected; ProviderTransportInterface implements complete() only (provider.stream_delta is a capability-gated seam).

## V10109-PKG116 (2026-12-03) - Re-Vendor & Libraries_105 Error Ledger Sync
- Re-vendored `lib/` (`Core`, `AI_Core`, `AI_Extensions`, `Job`) from `libraries_105` and regenerated `lib/VENDOR_MANIFEST.104a.bejson`.
- Resolved `libraries_105/BEJSON/data/errors.bejson` collision on 760-764 (`AI_Extensions`) and 770-774 (`Standardized_Entities`) by mapping HUD codes 580-599 (+210) to 790-809 and registering 790-796 in `errors.bejson`.
- Synced `agent_core` -> `libraries_105/Lib_PY/Modern_Agent` via `dev/tools/sync_to_libraries_105.py --apply`.

## V10109-PKG117 (2026-12-03) - Hostile Audit Remediation & PR 4 Completion
- Fixed `AsyncRingTelemetryBusEngine` sequence ordering on overflow recovery so `hud.bus_dropped` markers always precede subsequent events in strictly monotonic `event_seq` order (eliminating replay `E585`).
- Wired `--strict-hud` end-to-end (`run_agent.py` -> `compose_hud_stack` -> `resolve_hud_renderer` -> `E586` / exit 20) and target viewport support in `--hud-replay`.
- Replaced blocking `sys.stdin.readline()` in `run_agent.py` with non-blocking async input dispatch (`loop.add_reader` in Mobile/Desktop engines, `asyncio.to_thread` fallback, `HudController.wait_until_quit()`).
- Implemented real `compose()` widgets and `apply_snapshot()`/`on_input_submitted()` in `DesktopTextualHudEngine`.
- Wired `HudController` `TerminalGuard` SIGINT/double-Ctrl+C callbacks, `select_slot`/`new_session`/`swap_engine` handlers, `replay_pre_attach=True`, and `TaskQueue` visibility in `slot.mfdb_logs`.
- Completed PR 4 doc-sync ledger (`bejson_project.json` Change_Log, `dev/UIPref.md`, `dev/CHECKLIST.md`, `dev/security-notes.md`, `README.md`, `FEATURE_MAP.md`, `docs/technical_overview.md`, diagrams, opt-in catalog ID normalization, `generate_component_config.py` deprecation).
- Synced `agent_core` -> `libraries_105/Lib_PY/Modern_Agent` and updated `test_modern_agent.py` (52 error codes `701-759`/`790-796`, `sys.modules` registration for `@dataclass`).
