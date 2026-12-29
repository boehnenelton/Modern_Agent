# Security Invariants
- Domains: `[global, docs, security]`

- AI_Core always called with `tool_loop_enabled=False`; execution stays in Gatekeeper -> ToolExecutor.
- Unknown tools abort turn (`568`); unsupported action tags rejected (`577`); non-STOP turns ignored.
- Keys travel only via `x-goog-api-key`; `HudRedactor` scrubs logs/bus; `env_scrub` strips secrets/exec vars.
- Confinement enforces intermediate symlink walks (`path_has_symlink_component`) and `O_NOFOLLOW`.
