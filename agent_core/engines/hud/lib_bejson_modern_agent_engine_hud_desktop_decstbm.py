# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_engine_hud_desktop_decstbm.py | Stdlib DECSTBM Desktop HUD renderer (>=80 cols, rows>=12, 15-cell context meter, slash commands, 50ms ESC/Alt disambiguation) | 10109 | 2026-12-17 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 21dc76b5-045e-4f41-b359-00ac0b733021
"""
from __future__ import annotations
import logging
_AST_AUDIT_LOG = logging.getLogger(__name__)

import asyncio
import os
import sys
from typing import Awaitable, Callable, Optional, Tuple

from agent_core.hud.lib_bejson_modern_agent_hud_formatting import (
    BOLD_WHITE,
    DIM_GRAY,
    RESET,
    YELLOW,
    accent_ansi,
    clip_visible,
    format_feedback_plain,
    pad_visible,
)
from agent_core.lib_bejson_modern_agent_constants import (
    HUD_CONTEXT_BAR_SEGMENTS,
    HUD_DESKTOP_MIN_COLS,
    HUD_DESKTOP_MIN_ROWS,
    HUD_DESKTOP_WIDE_COLS,
    HUD_ESC_SEQUENCE_WINDOW_SEC,
    HUD_STATE_DISPLAY_MAP,
    HUD_VIEWPORT_DESKTOP,
    HUD_VIEWPORT_MOBILE,
)
from agent_core.hud.lib_bejson_modern_agent_slash_commands import parse_operator_slash_command
from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import (
    HudCommand,
    HudEngineInterface,
    HudSnapshot,
    TerminalCapabilities,
)
from agent_core.spi.lib_bejson_modern_agent_interfaces import EngineHealthReport

VERSION = 10109

METER_BLOCKS = ("█", "▓", "▒", "░", "·")


CONTEXT_METER_CRITICAL_PCT = 90.0
CONTEXT_METER_WARNING_PCT = 60.0


def build_context_meter(used_percentage: float, segments: int = HUD_CONTEXT_BAR_SEGMENTS, color_depth: int = 16777216, force_16: bool = False) -> str:
    """Build 15-cell context meter (█▓▒░·; RED >=90%, YELLOW >=60%, WHITE <60%)."""
    pct = min(100.0, max(0.0, float(used_percentage)))
    filled_float = (pct / 100.0) * segments
    full = int(filled_float)
    frac = filled_float - full
    chars = []
    for i in range(segments):
        if i < full:
            chars.append("█")
        elif i == full and pct > 0.0 and full < segments:
            if frac >= 0.75:
                chars.append("▓")
            elif frac >= 0.40:
                chars.append("▒")
            elif frac >= 0.15:
                chars.append("░")
            else:
                chars.append("·")
        else:
            chars.append("·")
    bar = "".join(chars)
    if color_depth <= 0:
        return f"[{bar}] {int(round(pct)):3d}%"
    if pct >= CONTEXT_METER_CRITICAL_PCT:
        color = accent_ansi(color_depth, force_16)
    elif pct >= CONTEXT_METER_WARNING_PCT:
        color = YELLOW
    else:
        color = BOLD_WHITE
    return f"{color}[{bar}] {int(round(pct)):3d}%{RESET}"


def disambiguate_escape_sequence(first_byte: bytes, next_byte: Optional[bytes], elapsed_sec: float) -> str:
    """50ms sequencing window disambiguating bare Esc vs Alt+M (M9)."""
    if first_byte != b"\x1b":
        return "other"
    if next_byte is not None and elapsed_sec <= HUD_ESC_SEQUENCE_WINDOW_SEC:
        if next_byte in (b"m", b"M"):
            return "alt_m"
        return "escape_seq"
    return "bare_esc"


class DesktopDecstbmHudEngine(HudEngineInterface):
    """Stdlib DECSTBM Desktop HUD renderer requiring cols >= 80 and rows >= 12 (M12)."""

    def __init__(
        self,
        capabilities: Optional[TerminalCapabilities] = None,
        config=None,
        stdout_stream=None,
        stdin_stream=None,
        **ignored,
    ):
        self._capabilities = capabilities
        self._config = config
        self._stdout = stdout_stream if stdout_stream is not None else sys.stdout
        self._stdin = stdin_stream if stdin_stream is not None else sys.stdin
        self._started = False
        self._command_sink: Optional[Callable[[HudCommand], Awaitable[None]]] = None
        self._last_snapshot: Optional[HudSnapshot] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._reader_fd: Optional[int] = None
        self._line_buf: str = ""
        self._max_line_buf_chars: int = 65536
        self._command_tasks: set = set()

    def _spawn_command_task(self, cmd: HudCommand) -> None:
        if self._command_sink is None or self._loop is None or self._loop.is_closed():
            return
        task = self._loop.create_task(self._command_sink(cmd))
        self._command_tasks.add(task)
        task.add_done_callback(self._command_tasks.discard)

    def engine_mode_id(self) -> str:
        return HUD_VIEWPORT_DESKTOP

    def health_check(self) -> EngineHealthReport:
        caps = self._capabilities
        if caps is not None:
            if caps.cols < HUD_DESKTOP_MIN_COLS or caps.rows < HUD_DESKTOP_MIN_ROWS:
                return EngineHealthReport(
                    healthy=False,
                    engine_name=type(self).__name__,
                    reason_text=f"terminal too small ({caps.cols}x{caps.rows}); requires >= {HUD_DESKTOP_MIN_COLS}x{HUD_DESKTOP_MIN_ROWS}",
                    capabilities=self.capabilities(),
                )
        return EngineHealthReport(
            healthy=True,
            engine_name=type(self).__name__,
            capabilities=self.capabilities(),
        )

    def capabilities(self) -> Tuple[str, ...]:
        return ("desktop", "decstbm", "sync_output_2026", "osc_title")

    def render_frame_string(self, snapshot: HudSnapshot) -> str:
        w = max(HUD_DESKTOP_MIN_COLS, snapshot.capabilities.cols)
        h = max(HUD_DESKTOP_MIN_ROWS, snapshot.capabilities.rows)
        cd = snapshot.capabilities.color_depth
        force_16 = bool(self._config.get("hud.color.force_16_color", False)) if self._config else False
        osc_enabled = bool(self._config.get("hud.osc_title_enabled", True)) if self._config else True
        red = accent_ansi(cd, force_16)
        rst = RESET if cd > 0 else ""

        state_info = HUD_STATE_DISPLAY_MAP.get(snapshot.agent_state, ("IDLE", "idle", "READY"))
        meter = build_context_meter(snapshot.context_metrics.used_percentage, HUD_CONTEXT_BAR_SEGMENTS, cd, force_16)
        sess_short = (snapshot.active_session_uuid or "none")[:8]

        row1 = pad_visible(
            f" MODERN AGENT HUD [{snapshot.version_tag}] | {state_info[1].upper()} | SESS:{sess_short} | {snapshot.active_model_name}",
            w,
        )
        row2 = f" CTX {meter} | ENG:{snapshot.active_provider_engine} | LOOP:{snapshot.tool_iteration_current}/{snapshot.tool_iteration_max} | GATE:{snapshot.gatekeeper_status}"
        row3 = "=" * w

        scroll_bottom = h - 3
        decstbm = f"\033[4;{scroll_bottom}r"

        if snapshot.pending_confirmation is not None:
            p = snapshot.pending_confirmation
            h_minus_2 = clip_visible(f"[!] CONFIRM {p.risk_level} {p.tool_name}: y {p.confirm_nonce} / n", w)
        else:
            h_minus_2 = clip_visible(format_feedback_plain(snapshot.feedback, w), w)

        if w >= HUD_DESKTOP_WIDE_COLS:
            # Single-line │ bar at W >= 120
            status_bar = clip_visible(
                f" /hud │ /engines │ /sessions │ /slots │ /config │ /thinking │ /clear │ /exit │ SHARD:{snapshot.context_metrics.active_shard_index:04d}",
                w,
            )
            chrome = (
                f"\033[{h - 2};1H{red}{'-' * w}{rst}"
                f"\033[{h - 1};1H{status_bar}"
                f"\033[{h};1H> {h_minus_2}"
            )
        else:
            # Two-line ╭─ / ╰─ chrome at 80 <= W < 120
            top_box = "╭─" + ("─" * max(0, w - 3)) + "╮"
            bot_box = "╰─" + clip_visible(f" /hud /engines /sessions /slots /exit | {h_minus_2} ", max(0, w - 3))
            chrome = (
                f"\033[{h - 2};1H{top_box}"
                f"\033[{h - 1};1H{bot_box}"
                f"\033[{h};1H> "
            )

        osc = f"\033]0;[{state_info[2]}] Modern Agent HUD ({sess_short})\007" if osc_enabled else ""
        return (
            f"{osc}\033[?2026h\0337"
            f"\033[1;1H{red}{row1}{rst}"
            f"\033[2;1H{row2}"
            f"\033[3;1H{DIM_GRAY if cd > 0 else ''}{row3}{rst}"
            f"{decstbm}"
            f"{chrome}"
            f"\0338\033[?2026l"
        )

    def has_active_input_reader(self) -> bool:
        return self._reader_fd is not None

    def _on_stdin_readable(self) -> None:
        if self._reader_fd is None or self._last_snapshot is None:
            return
        try:
            chunk = os.read(self._reader_fd, 256)
        except OSError:
            return
        if not chunk:
            return
        if chunk.startswith(b'\x1b') and len(chunk) >= 2:
            kind = disambiguate_escape_sequence(chunk[:1], chunk[1:2], 0.0)
            if kind == 'alt_m':
                self._spawn_command_task(HudCommand('switch_viewport', {'target': HUD_VIEWPORT_MOBILE}))
                return
        self._line_buf += chunk.decode('utf-8', errors='ignore')
        if len(self._line_buf) > self._max_line_buf_chars:
            self._line_buf = self._line_buf[-self._max_line_buf_chars:]
        while '\n' in self._line_buf:
            line, self._line_buf = self._line_buf.split('\n', 1)
            cmd = self.parse_slash_command(line, self._last_snapshot)
            if cmd is not None:
                self._spawn_command_task(cmd)

    def render_snapshot(self, snapshot: HudSnapshot) -> None:
        self._last_snapshot = snapshot
        self._stdout.write(self.render_frame_string(snapshot))
        self._stdout.flush()

    def parse_slash_command(self, raw_line: str, snapshot: HudSnapshot) -> Optional[HudCommand]:
        text = raw_line.strip()
        if not text:
            return None
        if snapshot.pending_confirmation is not None and not text.startswith("/"):
            return HudCommand("confirm_decision", {"raw_input": text})
        if not text.startswith("/"):
            return HudCommand("prompt", {"text": text, "session_uuid": snapshot.active_session_uuid})
        return parse_operator_slash_command(text, snapshot)

    async def hud_start(
        self,
        initial_snapshot: HudSnapshot,
        command_sink: Callable[[HudCommand], Awaitable[None]],
    ) -> None:
        self._started = True
        self._command_sink = command_sink
        self._last_snapshot = initial_snapshot
        try:
            self._loop = asyncio.get_running_loop()
            if self._stdin.isatty():
                fd = self._stdin.fileno()
                self._loop.add_reader(fd, self._on_stdin_readable)
                self._reader_fd = fd
        except Exception:
            self._reader_fd = None
        self.render_snapshot(initial_snapshot)

    async def hud_stop(self) -> None:
        self._started = False
        if self._loop is not None and self._reader_fd is not None:
            try:
                self._loop.remove_reader(self._reader_fd)
            except Exception as _exc:
                _AST_AUDIT_LOG.debug("suppressed error in %s:%d: %s", __name__, 272, _exc)
            self._reader_fd = None
        pending = [t for t in list(self._command_tasks) if not t.done()]
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        self._command_tasks.clear()
        self._line_buf = ""
        self._stdout.write("\033[r\033[?25h\033[0m")
        self._stdout.flush()

    async def hud_eject(self) -> None:
        await self.hud_stop()
        self._command_sink = None
