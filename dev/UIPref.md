# UI Preferences — Modern_Agent_Design (Policy §10.7)
- **Domains**: `[global, document, python, data_bejson, libraries_105]`

- **Color Palette (Policy 8.1)**: Pure black background `#000000`, crisp white primary text `#FFFFFF`, accent red `#DE2626` (`RGB(222, 38, 38)`) for headers, active borders, hotkeys, and critical alerts; 16-color ANSI fallback (`\033[1;31m`) via `hud.color.force_16_color`.
- **Mobile TUI-PREF (Portrait / Termux)**: Maximum 57 visible columns; 7 Laws compliance; 2-row authoritative telemetry strip (54 cols: `STATE/ENG/CTX/LOOP/JOBS/SUB/GATE/SHARD`); 3-column decoupled action grid (`1–9`, `R/M/Q`); fixed 44-column drill-down submenu frame (<=46 visible cols per line); `tty.setcbreak` + `MobileInputBuffer` preserved across full-screen redraws.
- **Desktop DECSTBM**: Requires `cols >= 80` and `rows >= 12`; synchronized output (`\033[?2026h`/`l`), 3-row header with 15-cell context meter (`█▓▒░·`; RED >=90%, YELLOW >=60%, WHITE <60%), DECSTBM scroll region (`4..H-3`), single-line `│` bar at `W >= 120` or 2-line `╭─`/`╰─` chrome at `80 <= W < 120`, optional OSC 0 window title.
- **Desktop Textual (Optional)**: Requires `cols >= 100`, `textual >= 8.0.0` (recommended pin `textual==8.2.8`), `alt_screen_mode != "never"`, Policy 8.1 TCSS (`#000000` / `#FFFFFF` / `#DE2626`).
- **Headless CLI**: 49-column divider narrative or `--hud-format ndjson` (one redacted JSON line per event); zero `print()` inside `agent_core/**.py`.
