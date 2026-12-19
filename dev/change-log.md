## [V10109-PKG131] - 2026-12-18
- Added full BEJSON 105a CRUD tools (`bejson_create`, `bejson_add_field`, `bejson_delete_row` at `RISK_LEVEL_HIGH`) with overwrite protection, primitive-only type enforcement, automatic row null-padding, pre-snapshot validation, symlink guards, dry-run simulation, and `.modern_agent_backups/` denial.
- Added pure-stdlib `fuzzy_find` ranked path matcher (`BUILTIN_TOOL_DECLARATIONS` now 34 tools).
- Added `list_checkpoints()` helper and `/checkpoints [limit]`, `/tools [filter]`, and `/syntax [path]` operator `/slash` commands.
- Added 3 comprehensive unit + security test suites covering every new tool and slash command (`243/243` PASS).

## [V10109-PKG130] - 2026-12-18
- Conducted red-team security audit of PKG129 (`58/100 FAIL`, 6 findings) and remediated all 6 findings (`100/100 PASS`):
  1. Uniform symlink target write guards across `write_file`, `edit_file`, `bejson_set_value`, and `bejson_add_row` plus payload/file size caps on `write_file`, `append_file`, and `edit_file`.
  2. Bounded `read_tail` seek window (`2 MB`) and `64 KB` output cap preventing memory/output amplification.
  3. Hardened `lib_bejson_modern_agent_bejson_tools.py` with `5 MB` file cap, strict JSON `NaN`/`Infinity` rejection, `105SF` validation support and mutation guard, and post-append `core_validate` across all formats.
  4. Switched `count_matches` to O(1)-memory `re.finditer` with a `1000`-file directory scan cap.
  5. Hardened `verify_python_syntax` to catch `ValueError`/`RecursionError` and reject oversized single files instead of returning a false-positive `OK: 0`.
  6. Wrapped `move_file` and `file_info` filesystem operations in safe `OSError` handlers.
- Verified `240/240` unit tests, HUD config strict verification, and `Modern_Agent_Design-V10109-PKG130.zip`.

## [V10109-PKG129] - 2026-12-18
- Added 10 high-impact, stdlib + vendored-BEJSON_Core tools to `BUILTIN_TOOL_DECLARATIONS` (20 -> 30 total): `append_file`, `copy_file`, `move_file`, `file_info`, `count_matches`, `read_tail`, `bejson_validate`, `bejson_add_row`, `list_backups`, and `verify_python_syntax`.
- Hardened `DefaultGatekeeper` with `DUAL_PATH_FS_TOOLS` (`copy_file` MEDIUM, `move_file` HIGH) enforcing confinement and `.modern_agent_backups/` denial on both `source` and `destination`, plus symlink guards, size/regex caps, dry-run simulation, and pre-snapshot validation across all new mutating tools.
- Added `/backups [limit]` and `/validate <path>` operator `/slash` commands.
- Verified `239/239` unit tests, HUD config strict verification, and `Modern_Agent_Design-V10109-PKG129.zip`.

## PKG128 (2026-12-18) - Red-Team Audit Remediations & Security Hardening
- Denied all direct mutating tool access to `.modern_agent_backups/` in `DefaultGatekeeper.assess()`, enforced strict non-symlink filename confinement inside `.modern_agent_backups/`, and added SHA-256 integrity verification on `diff_file` and `restore_backup_or_checkpoint` (`lib_bejson_modern_agent_workspace_backup.py`).
- Promoted `delete_file` and `restore_file` from `RISK_LEVEL_MEDIUM` to `RISK_LEVEL_HIGH` in `DefaultGatekeeper` and added symlink-target deletion rejection in `DefaultToolExecutor`.
- Enforced `2 MB` per-file caps on `read_file` (with streaming line-range slicing) and `search_text`, `256`-char max regex length, `5 MB` max backup file size, `200`-snapshot retention cap, and fail-closed backup cleanup on ledger validation failure.
- Hardened `lib_bejson_modern_agent_bejson_tools.py` to block mutations of immutable `record_uuid` / `row_digest` columns, reject `NaN`/`Infinity` floats, validate `isinstance(doc, dict)` on fallback JSON loads, and pre-validate cell updates before snapshotting to prevent orphan backups.
- Added `_parse_int_arg()` and `_parse_bool_arg()` in `DefaultToolExecutor` (fixing `bool("false") == True` and unhandled `ValueError` crashes on malformed arguments) and dynamic workspace-root lookup in `ContextBubbleSlotEngine`.
- Added 5 red-team regression tests in `dev/tests/test_phase16_integrated_tools_slash_hud.py` and bumped `Package_Version` to `128` (`238/238` tests passing).

## PKG127 (2026-12-17) - Integrated Built-In Tools, Operator /slash Commands, Backups/Rollback, AI_Extensions Pipeline, and Promoted HUD Slots
- Expanded `DefaultToolExecutor` (`BUILTIN_TOOL_DECLARATIONS` now 20 tools) and `DefaultGatekeeper` with confined `read_file` line ranges (`start_line`/`end_line`), surgical `edit_file`, `tree_view`, `find_files`, `search_text`, `make_dir`, `delete_file`, `diff_file`, `checkpoint`, `restore_file`, native BEJSON 105/105a/105SF tools (`bejson_fields`, `bejson_columns`, `bejson_set_value`), and persistent BEJSON 105a session checklist tools (`checklist_create`, `checklist_add`, `checklist_check`, `checklist_view`).
- Added automatic pre-write backups and named checkpoints/rollback under `<workspace_root>/.modern_agent_backups/` (`lib_bejson_modern_agent_workspace_backup.py`) plus Gatekeeper `dry_run_mode` simulation.
- Added unified operator `/slash` command engine (`lib_bejson_modern_agent_slash_commands.py`) covering `/help`, `/status`, `/cd`, `/model`, `/engine`, `/dryrun`, `/gate`, `/diff`, `/rollback`, and `/checklist` across Desktop DECSTBM HUD, Desktop Textual HUD, `HudController`, and Headless CLI (`run_agent.py`).
- Wired vendored `lib/AI_Extensions` plugins (`WhitespaceNormalizer`, `ThinkStripper`, `PlainTextRenderer`) via `VendoredExtensionsPipeline` into `AiCoreGeminiRestTransportEngine`.
- Promoted 3 staged HUD slots to active live engines (`ContextBubbleSlotEngine`, `MfdbLogsSlotEngine`, `JobRunnerSlotEngine`), updated `patch_hud_config_104a.py` and `config/config.json` (`--verify --strict-defaults` PASS), and added 8 integration tests in `dev/tests/test_phase16_integrated_tools_slash_hud.py`.
- Bumped `Package_Version` to `127` (`Modern_Agent_Design V10109-PKG127`); verified `233/233` tests passing.

## PKG126 (2026-12-17) - Re-Vendor Libraries from libraries_105 V5.9.25 PKG165 (Release 320)
- Re-vendored all four library families from `libraries_105` V5.9.25 PKG165 (Release 320) into `lib/`: `Core` (36 files), `AI_Core` (65 files), `AI_Extensions` (38 files), and `Job` (7 files).
- Removed stale legacy `lib/VENDOR_MANIFEST.104a.bejson`, obsolete `lib/Core/` files (`lib_bejson_Core_bejson_104db_parser.py`, `lib_bejson_Core_bejson_core_nesting.py`, `lib_bejson_Core_bejson_upgrade.py`, `cli/`), and untracked legacy `db/104a.mfdb.bejson` and `data/cognitive/104a.mfdb.bejson`.
- Regenerated `lib/VENDOR_MANIFEST.105a.bejson` (100 tracked files, 100% SHA-256 verified).
- Synced `run_agent.py` `PACKAGE_VERSION` to `126` and updated `bejson_project.json` (`Package_Version` 126, fresh `Versioned_UUID`).
- Verified `225/225` unit tests (`dev/tests/test_*.py`), `patch_hud_config_104a.py --verify --strict-defaults`, and `AI_Core` freeze manifest.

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

## V10110-PKG132 | 2026-12-18
- **Full Drift Merger & Whole-Number Version Bump:** Merged `Modern_Agent_Couter_Drift` (`V10104-PKG105`) into `V10109-PKG131` with zero feature loss and bumped `Project_Version` `"10109"` -> `"10110"` and `Package_Version` `131` -> `132` (`Versioned_UUID`: `7e55d304-12e0-4113-ae5a-fe3e2949ee2d`, `Project_GUID` untouched as `"GUID_PLACEHOLDER"`).
- **Strict BEJSON 105a Everywhere (Zero Legacy 104a Compatibility):** Migrated `config/config.json` (148 rows with `setting_value_type` + `discriminator`), `config/schema_registry.105a.bejson` (85 rows including `hud_replay`), `config/engine_catalog.105a.bejson` (46 rows), `config/hud_slots.105a.bejson` (9 slots), `config/profiles/baseline_v1.105a.bejson`, `config/profiles/hud_interactive.105a.bejson`, `data/context/Context_Bubble.105a.bejson` + 3 allotments, and `data/free_models/openrouter_free_models.105a.bejson` to strict BEJSON `105a`, deleting all superseded `.104a.bejson` files.
- **Fail-Closed Runtime & Tooling:** Enforced strict `Format_Version == "105a"` in `ModularConfig.from_file()` and `with_overlay_file()`, replaced `patch_hud_config_104a.py` with `dev/tools/patch_hud_config_105a.py`, updated `HudSlotRegistry` to use `core_get_field_map()`, updated default model alias to `Gemini_3_8_Flash`, and added `core_create_105` + `core_validate_file` to `core_bootstrap.py`.
- **Docs & Invariant Tests:** Merged `docs/MODERN_AGENT_DOCUMENTATION.md` updated for `V10110-PKG132`, added `test_all_project_bejson_schemas_are_105_except_tracker` plus 4 strict-105a/no-legacy-compatibility/version-sync tests in `dev/tests/test_phase10_integration_invariants.py`.

## V10110-PKG133 | 2026-12-18
- **Hostile Schema & Code-Interaction Audit Remediation:** Conducted a full schema-by-schema (95 BEJSON files) and code-interaction audit of `V10110-PKG132` (`Versioned_UUID`: `9f13cf4b-c494-41af-bb36-546d61f4c2a4`, `Project_GUID` untouched as `"GUID_PLACEHOLDER"`).
- **Fixed `dev/tools/migrate_engine_taxonomy.py`:** Replaced raw `row[0]`/`row[1]` indexing with `core_get_field_map()` on strict `105a` `config/config.json`, and updated `build_engine_catalog()` and `build_baseline_profile()` to emit validated strict `105a` via `core_create_105a` + `core_serialize`.
- **Eliminated Legacy `registry_104a` Naming:** Renamed `agent_core/engines/storage/lib_bejson_modern_agent_engine_storage_registry_104a.py` -> `lib_bejson_modern_agent_engine_storage_registry_105a.py` (`Bejson105aSchemaRegistryEngine`, catalog ID `storage.registry.105a`) across `config/config.json`, `config/engine_catalog.105a.bejson`, `config/profiles/baseline_v1.105a.bejson`, `lib_bejson_modern_agent_storage_components.py`, and `migrate_engine_taxonomy.py`.
- **Enforced Strict `105`/`105a` Mutations in `bejson_tools.py`:** `add_bejson_field`, `append_bejson_row`, `set_bejson_cell_value`, and `delete_bejson_row` now fail closed on legacy `104`/`104a` files. Added regression test `test_hostile_audit_migrate_taxonomy_and_strict_bejson_tools` (`249/249` PASS).

## V10110-PKG134 | 2026-12-18
- **Cleanup, Optimization & Hardening Pass:** Eliminated the `subprocess.Popen` stdout `ResourceWarning` leak in `dev/tests/test_phase0_phase1.py` (`0` warnings under `-W error::ResourceWarning`), removed deprecated/destructive `dev/tools/generate_component_config.py`, pruned dead `104a` fallback branches in `agent_core/action/lib_bejson_modern_agent_bejson_tools.py`, pruned unused imports across `agent_core/`, hardened `HudSlotRegistry` to strictly enforce `Format_Version == "105a"` fail-closed, and cleaned stale docstring in `dev/tests/test_db_mfdb_105_integrity.py` (`Versioned_UUID`: `d72d36e9-499d-4dd6-bc3b-3e7d77f1a18e`, `Project_GUID` untouched as `"GUID_PLACEHOLDER"`, `249/249` tests PASS).

## 2026-12-18 - V10110-PKG135 (Architecture, Cohesion & Taxonomy Remediation)
- **Versioned_UUID:** `533e2fc7-348b-443c-b601-6e98524a4c2b`
- **Decomposed `DefaultToolExecutor` (`1,325` LOC -> `72` LOC):** Split `agent_core/action/lib_bejson_modern_agent_tool_executor.py` into `lib_bejson_modern_agent_tool_schemas.py` (`BUILTIN_TOOL_DECLARATIONS`, 34 tools), `lib_bejson_modern_agent_tool_handlers.py` (`ToolExecutionContext`, 34 `_handle_*` functions, `TOOL_HANDLERS` dict), and a thin 72-LOC Gatekeeper-enforcing dispatcher.
- **Deduplicated UTC Timestamp Helper:** Added `utc_now_iso()` to `agent_core/primitives/lib_bejson_modern_agent_core_bootstrap.py` and removed duplicate `_utc_now()` helpers from `session_checklist.py` and `workspace_backup.py`.
- **Retired Legacy Shims & Enforced Boundary Isolation:** Deleted all 6 legacy `agent_core/engines/lib_bejson_modern_agent_*_components.py` shim modules; relocated `lib_bejson_modern_agent_ai_core_transport.py` to `agent_core/provider/`; cleaned dead legacy paths from `dev/tools/migrate_engine_taxonomy.py`; renamed `LEGACY_KEY_ALIASES` -> `ENGINE_SETTING_KEY_MAP` in `lib_bejson_modern_agent_config.py`.
- **100% Engine & Slot Naming Symmetry:** Renamed `engine_loop_serial.py` -> `engine_event_loop_serial.py`, `engine_action_tools_core4.py` (`Core4ToolExecutorEngine`, `action.tools.core4`) -> `engine_action_tools_builtin.py` (`BuiltinToolExecutorEngine`, `action.tools.builtin`), and all 9 `engines/hud/slots/lib_bejson_modern_agent_slot_*.py` -> `lib_bejson_modern_agent_engine_hud_slot_*.py` across code, config, catalog, baseline profile, and tools.
- **Active HUD Slot Badge Sync:** Updated `config/hud_slots.105a.bejson` and `dev/tools/patch_hud_config_105a.py` so `slot.context_bubble`, `slot.job_runner`, and `slot.mfdb_logs` carry `"ACTV"` badges (only `slot.subagents` remains `"STGD"`).
- **Root & `dev/` Hygiene:** Moved `FEATURE_MAP.md`, `NewAgent_Command_Usage_and_XML_Reference_2026-12-08.md`, and `REPORT_20261117_...md` into `docs/`; renamed `agents.md` -> `AGENTS.md`; moved `dev/test_live_multiturn.py` -> `dev/tools/test_live_multiturn.py`; removed obsolete dated checklist snapshots.
- **Regression Tests:** Added `test_pkg135_architecture_cohesion_and_taxonomy_invariants` to `dev/tests/test_phase10_integration_invariants.py`.

## V10110-PKG136 (2026-12-19)
- V10110-PKG136 (2026-12-19): Hostile red-team hardening of the 3 weakest points: (1) Gatekeeper shell tokenizer + subshell/wrapper/env-prefix/newline/cd/redirection confinement and SHA-256 argument+workspace binding with TTL/size cap on pending decisions; (2) ComponentRouter strict module-boundary prefix allow-list, dunder/regex rejection, typed E_AGENT_ENGINE_PATH_REJECTED error wrapping, and exception-safe health_check/init fallback cascade; (3) Bash finite/clamped timeout_seconds validation, DANGEROUS_EXECUTION_ENV_VARS scrubbing on both pre-spawn and post-probe captured environments (with 256-var/8192-byte caps), and PosixProcessSupervisor CancelledError task cleanup. Added 18 red-team regression tests (268/268 passing).

## V10110-PKG137 (2026-12-19)
- V10110-PKG137 (2026-12-19): Added 4 operator slash commands (Features 1, 5, 8, 9): (1) /checkpoint <label> to create named rollback checkpoints via WorkspaceBackupManager; (5) /export [md|bejson] [filename] to atomically export active session transcripts into exports/ as Markdown or strict BEJSON 105a; (8) /compact [keep_turns] to compact older session messages into a summary with before/after telemetry; (9) /grep [-F] <pattern> [path] for zero-token workspace-confined search sharing search_workspace_text(). Added unit tests in dev/tests/test_pkg137_slash_features.py (272/272 passing).

## V10110-PKG138 (2026-12-19)
- V10110-PKG138 (2026-12-19): Android Termux / Python 3.14 compatibility hardening: (1) unset LD_PRELOAD/LD_LIBRARY_PATH/DYLD_* inside NullByteProbeChannel EXIT trap before pwd/tr/env so Bionic linker aborts cannot blind post-command probes; (2) exact-case os.listdir() check for AGENTS.md vs agents.md on case-insensitive FUSE/sdcardfs; (3) Python 3.12+/3.14 ast.parse null-byte SyntaxError compatibility in test_phase16 (272/272 passing).
