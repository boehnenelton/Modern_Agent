# Tier 7 HUD — PR 0 Owner Decisions & Baseline Gate (Rev 4)
- **Domains**: `[global, document, python, data_bejson, libraries_105]`
Status: SIGNED_OFF (Rev 4 Build Execution) | Target: Modern_Agent_Design V10109-PKG114

| ID | Decision | Locked Default | Sign-Off |
|---|---|---|---|
| D1 | Baseline reconciliation | Re-vendored `lib/` from `libraries_105` (V5.9.25-PKG139) and regenerated `lib/VENDOR_MANIFEST.104a.bejson`. Full suite 214/214 green. | [x] |
| D2 | Interactive gatekeeper | `hud_interactive` overlay: `gatekeeper_auto_approve_up_to="MEDIUM"`; interactive TTY only; headless/CI untouched | [x] |
| D3 | Discriminators | Reuse `SUBSYSTEM`/`COMPONENT`/`EXECUTION`/`SECURITY`; `test_known_discriminators` untouched | [x] |
| D4 | Config authoring | Rev 4 patcher only (`dev/tools/patch_hud_config_104a.py`); `generate_component_config.py` deprecated (destructive) | [x] |
| D5 | Submenu width | Fixed 44-col frame (30-46 law); per-line <= 46 | [x] |
| D6 | Mobile input | `tty.setcbreak` + `MobileInputBuffer`; canonical redraw-pause fallback | [x] |
| D7 | Anti-typeahead | `TCIFLUSH` + 350 ms arming + `y <sha256(fresh request_id)[:3]>`; `n` declines | [x] |
| D8 | Version sync | HUD reads `constants.PROJECT_VERSION`; repo-wide sync PR 4 per full ledger | [x] |
| D9 | Naming & offset | `test_hud_01..06`; audited `libraries_105/BEJSON/data/errors.bejson`: 760-764 owned by `AI_Extensions`, 770-774 by `Standardized_Entities`. Mapped HUD 580-599 -> +210 -> 790-809 (registered 790-796 in `errors.bejson`, 797 reserved-unused). | [x] |
| D10 | Cognitive visibility | `slot.mfdb_logs` surfaces cognitive gate, TaskQueue, MFDB 1.40 + 1.31, redacted logs | [x] |
| D11 | Instrumentation | Wrappers-only with router wrapper-context injection + kill-switch guard (I5); H11 swap re-wrap; `CognitiveToolExecutorWrapper` accepts `config=None, **ignored` | [x] |
| D12 | SIGINT ownership | Chaining `TerminalGuard`; double Ctrl+C 1.5 s IDLE exit; `atexit`/finally backstop | [x] |
| D13 | Session resume | PR 2 in-process + TURNS hydration; PR 4 non-duplicating `resume_session` + `open_session` guard | [x] |
| D14 | Replay storage | Registered `hud_replay` entity (`shard`/`event`/`HUDREPLAY`/`event_row_sha256_digest`); shard-kind safety verified | [x] |
| D15 | Telemetry strip | 2+8/8/6/6/6/6/7/5=54 authoritative; fixture law - rules 57/44 zero-lead, measured fixtures | [x] |
