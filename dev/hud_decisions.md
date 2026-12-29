# Tier 7 HUD Decisions (Locked)
- Domains: `[global, document, hud]`

- D1: Re-vendored `lib/` from `libraries_105` (Release 320).
- D2: Interactive TTY auto-approves up to `MEDIUM`; headless/CI stays strict.
- D3: Reuse `SUBSYSTEM`/`COMPONENT`/`EXECUTION`/`SECURITY` discriminators.
- D4: Config authoring via `patch_hud_config_105a.py` only.
- D5-D15: 9 router-backed HUD slots, `HudRedactor` before bus/replay, 57-col mobile TUI-PREF, ANSI Red `#DE2626` dividers/labels.
