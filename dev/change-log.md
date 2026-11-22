# Change Log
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
