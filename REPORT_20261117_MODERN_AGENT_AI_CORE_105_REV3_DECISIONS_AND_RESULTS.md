Modern Agent Design × AI_Core 105: Revision 3 — Decisions Recorded and Execution Results
Supersedes: Revision 2 (same title). Date: 2026-11-17 (Rev 2 was filed under 20261118; this corrects C9). Location policy: ADMIN_REPORTS or agy_home/reports.
Author: Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
Status: Phases 0-4 and the Phase 6 package executed. Phase 5 (OpenRouter/Groq) is a separate project and not started.

1. Decisions recorded (Phase 0 gate)
- Native path: Option C, accepted. Release 301 change to AI_Core's geminirest translator, dispatcher and postprocessor.
- Parsing: adapter-owned (recommended option). Not registered on AI_Core's global ExtensionParserRegistry.
- OpenRouter/Groq: deferred to Phase 5.
- Adapter location: Modern_Agent_Design only (agent_core/engines). AI_Core carries only the generic translator/dispatcher/postprocessor changes.
- Default transport stays the REST transport so existing behavior and the 71 baseline tests are unchanged. Selecting AI_Core is a one-line config change (README).

2. Phase 0 result: the process-reaping failure is a real defect, not sandbox timing
test_group_reaped_when_command_leaves_background_job failed because asyncio's Process.wait() on Python 3.12 does not return while a background job still holds the inherited stdout/stderr pipes, so a finished command looked like a timeout. Reproduced in isolation. Fix: the supervisor polls the root's return code (wait_for_root_exit). 71/71 pass on Python 3.12 here. The target (Termux) still has to confirm; the uploaded bytecode shows Python 3.14 was used there, and I could not test 3.14.

3. Findings the report missed
F1. AIPostprocessor rejected any response with empty text, so a normal tool-call-only turn failed (error 214). Fixed: empty text is allowed when tool_calls exist.
F2. Once geminirest can return tool calls, AI_Core's internal tool loop would execute them if a tooling system is active. Verified with a negative control (the handler ran). Fixed with a per-call tool_loop_enabled=False switch in dispatch/dispatch_async, enforced by the adapter and checked at startup. This is stronger than the report's "tooling disabled, roundtrips 0" plan, which depended on global config another app could change.
F3. Parallel tool results must share one user content on Gemini; the existing REST transport emits one content per result. The new geminirest translator merges them.
F4. AI_Core error codes (200-248) overlap Modern Agent's (200-259) numerically. The adapter maps by AI_Core's constants into Modern codes and prints the AI_Core code as a label only.
F5. The existing REST transport's build_gemini_payload is unchanged; the F3 merge is not applied there.

4. Delivered
AI_Core 2.1.0 / Release 301: translator (tool_declarations, tool_calls, wire_parts, functionResponse), dispatcher (tool_loop_enabled), postprocessor (tool-only turns). 16 new tests; 98/98.
Modern_Agent_Design V10102-PKG102: AICoreProviderTransport, action-tag parser (opt-in), errors 256/257, config rows, run_agent.py, README, LICENSE, bejson_project.json. 133/133.
Section 5 rule coverage: every grammar, inert-region and fail-closed rule has a test (test_phase8), plus a 4000-input fuzz run and a truncate-at-every-offset check with no crash and no partial execution.
Phase 4 end to end (test_phase9): multi-turn native calls through Gatekeeper, Supervisor, probe and hash-chained shards; INTENT rows equal COMPLETED rows; thought signature echoed verbatim; tool-loop ceiling; unknown tool; cancellation leaves no orphan process; XML channel; malformed tag executes nothing, including the valid tag before it.

5. Deviations and open items
- Beyond Section 5: inline backtick code is also inert, a turn that did not end with STOP is never acted on, and tags on the deliberately unmapped list are rejected rather than treated as narrative.
- Interactions remains unsupported by the adapter (startup refusal) until the server-side-state reconciliation is written.
- LICENSE uses the repo-prepper template text, which is shorter than the official PolyForm Noncommercial 1.0.0 text. Replace with the official text before publishing.
- Not run: policy-bejson-auditor, anti-fluff-auditor, secrets-leak auditor (not available here); no live Gemini call; Termux run.
- Project_GUID left as GUID_PLACEHOLDER; registration not run.

6. Update 2026-11-19 (post-Rev 3 open items)
- Termux run: confirmed. Full suite on Python 3.14.8 (Termux target): 138 passed in 49.15s (dev/tests). Rev 3 recorded 133/133 on Python 3.12; the suite has 5 more tests.
- LICENSE: replaced with the official PolyForm Noncommercial 1.0.0 text from the polyform-licenses 1.0.0 tag (4565 bytes). Previous shortened text kept at backups/LICENSE.rev3.bak.
- Still open: policy-bejson-auditor, anti-fluff-auditor and secrets-leak auditor not run; no live Gemini call; Project_GUID remains GUID_PLACEHOLDER; registration not run; Phase 5 not started.
