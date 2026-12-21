# Domains: [global, python, data_bejson, libraries_105]
"""
lib_bejson_modern_agent_hud_capabilities.py | Terminal capability & viewport mode detector (TTY, cols, rows>=12, Termux, DECSTBM) | 10109 | 2026-12-02 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from __future__ import annotations

import os
import shutil
import sys
from typing import Any, Mapping, Optional

from agent_core.lib_bejson_modern_agent_constants import (
    HUD_DESKTOP_MIN_COLS,
    HUD_DESKTOP_MIN_ROWS,
    HUD_DESKTOP_TEXTUAL_MIN_COLS,
    HUD_VIEWPORT_AUTO,
    HUD_VIEWPORT_DESKTOP,
    HUD_VIEWPORT_DESKTOP_TEXTUAL,
    HUD_VIEWPORT_HEADLESS,
    HUD_VIEWPORT_MOBILE,
)
from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import TerminalCapabilities

VERSION = 10109

VALID_VIEWPORT_MODES = frozenset({
    HUD_VIEWPORT_AUTO,
    HUD_VIEWPORT_MOBILE,
    HUD_VIEWPORT_DESKTOP,
    HUD_VIEWPORT_DESKTOP_TEXTUAL,
    HUD_VIEWPORT_HEADLESS,
})


TERMUX_MOBILE_MAX_COLS = 70


def detect_terminal_capabilities(
    env: Optional[Mapping[str, str]] = None,
    stream: Any = None,
    fallback_cols: int = 80,
    fallback_rows: int = 24,
) -> TerminalCapabilities:
    env_map = env if env is not None else os.environ
    target_stream = stream if stream is not None else sys.stdout
    try:
        is_tty = bool(target_stream.isatty())
    except Exception:
        is_tty = False

    size = shutil.get_terminal_size(fallback=(fallback_cols, fallback_rows))
    cols = int(env_map.get("COLUMNS", size.columns) or size.columns)
    rows = int(env_map.get("LINES", size.lines) or size.lines)

    term = str(env_map.get("TERM", "")).lower()
    colorterm = str(env_map.get("COLORTERM", "")).lower()
    no_color = bool(env_map.get("NO_COLOR", ""))

    if not is_tty or no_color or term == "dumb":
        color_depth = 0
    elif "truecolor" in colorterm or "24bit" in colorterm:
        color_depth = 16777216
    elif "256color" in term:
        color_depth = 256
    else:
        color_depth = 16

    is_termux = bool(
        env_map.get("TERMUX_VERSION")
        or env_map.get("PREFIX", "").startswith("/data/data/com.termux")
    )
    is_tmux_or_screen = bool(
        env_map.get("TMUX")
        or env_map.get("STY")
        or term.startswith(("tmux", "screen"))
    )

    supports_decstbm = bool(is_tty and term not in ("", "dumb") and cols >= HUD_DESKTOP_MIN_COLS and rows >= HUD_DESKTOP_MIN_ROWS)
    supports_alt_screen = bool(is_tty and term not in ("", "dumb"))
    supports_sync_output = bool(is_tty and term not in ("", "dumb"))

    return TerminalCapabilities(
        is_tty=is_tty,
        cols=cols,
        rows=rows,
        color_depth=color_depth,
        supports_decstbm=supports_decstbm,
        supports_alt_screen=supports_alt_screen,
        supports_sync_output=supports_sync_output,
        is_termux=is_termux,
        is_tmux_or_screen=is_tmux_or_screen,
    )


def resolve_viewport_mode(
    cli_mode: Optional[str],
    config_mode: str,
    caps: TerminalCapabilities,
    *,
    has_prompt: bool = False,
    textual_available: bool = False,
) -> str:
    """Resolve effective viewport mode. Precedence: CLI --hud > hud.viewport.mode > auto."""
    requested = (cli_mode or config_mode or HUD_VIEWPORT_AUTO).strip().lower()
    if requested not in VALID_VIEWPORT_MODES:
        requested = HUD_VIEWPORT_AUTO
    if requested != HUD_VIEWPORT_AUTO:
        return requested
    if not caps.is_tty or has_prompt:
        return HUD_VIEWPORT_HEADLESS
    if caps.cols < HUD_DESKTOP_MIN_COLS or (caps.is_termux and caps.cols <= TERMUX_MOBILE_MAX_COLS) or caps.rows < HUD_DESKTOP_MIN_ROWS:
        return HUD_VIEWPORT_MOBILE
    if textual_available and caps.cols >= HUD_DESKTOP_TEXTUAL_MIN_COLS:
        return HUD_VIEWPORT_DESKTOP_TEXTUAL
    return HUD_VIEWPORT_DESKTOP


def viewport_to_component_name(viewport_mode: str) -> str:
    mapping = {
        HUD_VIEWPORT_HEADLESS: "renderer_headless",
        HUD_VIEWPORT_MOBILE: "renderer_mobile",
        HUD_VIEWPORT_DESKTOP: "renderer_desktop",
        HUD_VIEWPORT_DESKTOP_TEXTUAL: "renderer_desktop_textual",
    }
    return mapping.get(viewport_mode, "renderer_headless")
