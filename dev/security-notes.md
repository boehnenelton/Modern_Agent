# Security Notes
- **Domains**: `[global, document, python, data_bejson, libraries_105]`
- AI_Core's internal tool loop would execute a tool returned by geminirest once Release 301 lets geminirest return calls (verified with a negative control). The adapter always passes tool_loop_enabled=False and refuses a dispatcher without that switch.
- Unknown tool names from a model abort the turn (568); nothing is silently dropped. Unsupported action tags (delete_file, make_dir, search_text, exec_bg, request_continue, bejson_*) are rejected (577).
- Turns that end for any reason other than STOP are never acted on.
- The XML parser narrows attack surface but is not a security boundary; the Gatekeeper is.
- Keys travel only in x-goog-api-key (AI_Core). AI_Core error text is redacted; adapter messages carry only the AI_Core code. Tier 7 HUD events pass through `HudRedactor` before enqueue/persistence.
- Termux verification nuance: Rev 3 recorded a full Termux run on Python 3.14.8 (138/138 passing); the Python 3.12-specific process-reaping fix remains unverified on-device.
