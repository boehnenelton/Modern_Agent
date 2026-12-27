# UI Preferences — Modern_Agent_Design (Policy §10.7)
- **Domains**: `[global, document, python, data_bejson, libraries_105]`

- **Color Palette (Policy 8.1)**: Pure black background `#000000`, crisp white primary text `#FFFFFF`, accent red `#DE2626` (`RGB(222, 38, 38)`) for headers, active borders, hotkeys, and critical alerts; 16-color ANSI fallback (`\033[1;31m`) via `hud.color.force_16_color`.
- **Mobile TUI-PREF (Portrait / Termux)**: Maximum 57 visible columns; 7 Laws compliance; 2-row authoritative telemetry strip (54 cols: `STATE/ENG/CTX/LOOP/JOBS/SUB/GATE/SHARD`); 3-column decoupled action grid (`1–9`, `R/M/Q`); fixed 44-column drill-down submenu frame (<=46 visible cols per line); `tty.setcbreak` + `MobileInputBuffer` preserved across full-screen redraws.
- **Desktop DECSTBM**: Requires `cols >= 80` and `rows >= 12`; synchronized output (`\033[?2026h`/`l`), 3-row header with 15-cell context meter (`█▓▒░·`; RED >=90%, YELLOW >=60%, WHITE <60%), DECSTBM scroll region (`4..H-3`), single-line `│` bar at `W >= 120` or 2-line `╭─`/`╰─` chrome at `80 <= W < 120`, optional OSC 0 window title.
- **Desktop Textual (Optional)**: Requires `cols >= 100`, `textual >= 8.0.0` (recommended pin `textual==8.2.8`), `alt_screen_mode != "never"`, Policy 8.1 TCSS (`#000000` / `#FFFFFF` / `#DE2626`).
- **Headless CLI**: 49-column divider narrative or `--hud-format ndjson` (one redacted JSON line per event); zero `print()` inside `agent_core/**.py`.

## 2026-12-26 - Mobile HUD Direct Chat (V10110-PKG167)
- Main HUD frame must not show dead `S) Select - A) Action` or `Selected:` labels; show `Session:` and `- Type to chat | 1-9) Slot | M) Desk | X) Exit`.
- Opening chat must show `Direct Chat` (not `Selected: slot.conversation`), `- Type to chat - B) Back - X) Exit`, and `Chat > `, without hijacking `1-9`, `R`, or `M`.
- Active submenu lines must refresh live on incoming `HudEvent`s so chat turns appear immediately.

## 2026-12-27 - Mobile Direct Chat CWD & Word-Wrapping (V10110-PKG168)
- `Direct Chat` (`slot.conversation`) must display the active session `CWD:` at the top and support `/cd` and `/slash` commands directly.
- Mobile chat replies must word-wrap cleanly across lines rather than clipping to a single 44-col line with `..`.

## [2026-12-27] Direct Chat Expand/Collapse Toggle & Exec Command Row (PKG169)
- Provide single-letter `E` command in `Direct Chat` (`E)Fold` / `E)Full`) to toggle between collapsed single-line and expanded word-wrapped responses.
- Dedicate an `Exec:` row in `Direct Chat` for executable commands being run (`Exec: <cmd> [RUN|OK|ERR]` / `Exec: (idle)`).
- Keep all new HUD and execution features config-gated via `config/config.json` and `GATE_REGISTRY`.

## [2026-12-27] 57-Col Unified Frame, No Column-Width Fluff, Red Labels & Dividers (PKG171)
- Mobile HUD main frame and submenus use unified 57-column width (never display `[44-COL]` or column-width fluff in headers).
- Render all TUI dividers (`===` and `---`) and all labels (headers, hotkeys, field prefixes like `CWD:`/`Exec:`/`Tool:`, transcript speaker/time prefixes, and input prompts) in ANSI Red (`#DE2626`).
