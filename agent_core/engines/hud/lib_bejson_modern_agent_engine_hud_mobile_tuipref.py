# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_engine_hud_mobile_tuipref.py | 57-col Mobile TUI-PREF 7-Laws HUD renderer with cbreak MobileInputBuffer and 44-col submenus | 10109 | 2026-12-03 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 6d07a05a-bca8-4ded-8dd8-41a0b09d55b9
"""
from __future__ import annotations
import logging
_AST_AUDIT_LOG = logging.getLogger(__name__)

import asyncio
import os
import re
import sys
from typing import Awaitable, Callable, List, Optional, Sequence, Tuple

try:
    import termios
    import tty
except ImportError:  # pragma: no cover
    termios = None  # type: ignore
    tty = None  # type: ignore

from agent_core.hud.lib_bejson_modern_agent_hud_formatting import (
    BOLD_WHITE,
    RESET,
    accent_ansi,
    clip_visible,
    format_feedback_ansi,
    pad_visible,
    visible_width,
)
from agent_core.lib_bejson_modern_agent_constants import (
    HUD_MOBILE_MAX_COLS,
    HUD_STATE_DISPLAY_MAP,
    HUD_SUBMENU_FRAME_COLS,
    HUD_SUBMENU_MAX_COLS,
    HUD_VIEWPORT_DESKTOP,
    HUD_VIEWPORT_MOBILE,
)
from agent_core.lib_bejson_modern_agent_errors import E_AGENT_HUD_RENDER_OVERFLOW, AgentError
from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import (
    HudCommand,
    HudEngineInterface,
    HudSnapshot,
)
from agent_core.spi.lib_bejson_modern_agent_interfaces import EngineHealthReport

VERSION = 10109

_HOTKEY_TOK_RE = re.compile(r"\b(1-9|[A-Z])\)")
_BODY_LABEL_RE = re.compile(r"^([A-Za-z][A-Za-z0-9_/-]{0,14}:|[UM] \d\d:\d\d)(.*)$")


def _style_hotkeys(text: str, red: str, rst: str) -> str:
    if not red:
        return text
    return _HOTKEY_TOK_RE.sub(lambda m: f"{red}{m.group(0)}{rst}", text)


def _style_body_label(text: str, red: str, rst: str) -> str:
    if not red:
        return text
    m = _BODY_LABEL_RE.match(text)
    if m:
        return f"{red}{m.group(1)}{rst}{m.group(2)}"
    return text


MAIN_EQ_RULE = "=" * HUD_MOBILE_MAX_COLS
MAIN_DASH_RULE = "-" * HUD_MOBILE_MAX_COLS
SUB_EQ_RULE = "=" * HUD_SUBMENU_FRAME_COLS
SUB_DASH_RULE = "-" * HUD_SUBMENU_FRAME_COLS

# D15 telemetry strip column widths calibrated for 53-col Termux viewport: 2 + 7+8+5+6+6+6+7+5 = 52 <= 53
STRIP_COLUMNS: Tuple[Tuple[str, int], ...] = (
    ("STATE", 7),
    ("ENG", 8),
    ("CTX", 5),
    ("LOOP", 6),
    ("JOBS", 6),
    ("SUB", 6),
    ("GATE", 7),
    ("SHARD", 5),
)


class MobileInputBuffer:
    """Engine-owned input buffer preserved across full-screen redraws (D6)."""

    def __init__(self) -> None:
        self._chars: List[str] = []

    def feed_char(self, ch: str) -> Optional[str]:
        if ch in ("\r", "\n"):
            line = "".join(self._chars)
            self._chars.clear()
            return line
        if ch in ("\x7f", "\b"):
            if self._chars:
                self._chars.pop()
            return None
        if ch == "\x15":  # Ctrl+U clear line
            self._chars.clear()
            return None
        if ch == "\x04":  # Ctrl+D in cbreak -> EOF command token
            self._chars.clear()
            return "__EOF__"
        if ch >= " ":
            self._chars.append(ch)
        return None

    def set_text(self, text: str) -> None:
        self._chars = list(text)

    def clear(self) -> None:
        self._chars.clear()

    def text(self) -> str:
        return "".join(self._chars)


class MobileTuiPrefHudEngine(HudEngineInterface):
    """57-column Mobile TUI-PREF renderer adhering to the 7 Laws and D15 geometry."""

    def __init__(
        self,
        capabilities=None,
        config=None,
        stdout_stream=None,
        stdin_stream=None,
        **ignored,
    ):
        self._capabilities = capabilities
        self._config = config
        self._stdout = stdout_stream if stdout_stream is not None else sys.stdout
        self._stdin = stdin_stream if stdin_stream is not None else sys.stdin
        self._input_buffer = MobileInputBuffer()
        self._started = False
        self._command_sink: Optional[Callable[[HudCommand], Awaitable[None]]] = None
        self._had_pending_confirm = False
        self._saved_termios = None
        self._stdin_fd: Optional[int] = None
        self._awaiting_canonical_line = False
        self._command_tasks: set = set()
        self._active_submenu_title: Optional[str] = None
        self._active_submenu_lines: Tuple[str, ...] = ()
        self._last_snapshot: Optional[HudSnapshot] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._reader_fd: Optional[int] = None

    def engine_mode_id(self) -> str:
        return HUD_VIEWPORT_MOBILE

    def health_check(self) -> EngineHealthReport:
        return EngineHealthReport(
            healthy=True,
            engine_name=type(self).__name__,
            capabilities=self.capabilities(),
        )

    def capabilities(self) -> Tuple[str, ...]:
        return ("mobile", "tuipref_57", "cbreak_buffer", "submenu_44")

    @property
    def input_buffer(self) -> MobileInputBuffer:
        return self._input_buffer

    def _strict_guard_enabled(self) -> bool:
        if self._config is None:
            return False
        return bool(self._config.get("hud.strict_tuipref_width_guard", False))

    def _color_params(self, snapshot: HudSnapshot) -> Tuple[int, bool]:
        force_16 = bool(self._config.get("hud.color.force_16_color", False)) if self._config else False
        return snapshot.capabilities.color_depth, force_16

    def _slot_badge(self, snapshot: HudSnapshot, slot_id: str, default: str = "STGD") -> str:
        for slot in snapshot.slots:
            if slot.slot_id == slot_id:
                return slot.telemetry_badge[:6]
        return default

    def build_telemetry_strip_rows(self, snapshot: HudSnapshot) -> Tuple[str, str]:
        """Build the 2 authoritative D15 telemetry strip rows (total width 54 <= 57)."""
        state_badge = HUD_STATE_DISPLAY_MAP.get(snapshot.agent_state, ("IDLE", "idle", "READY"))[0]
        eng_badge = snapshot.active_provider_engine[:7]
        ctx_badge = f"{int(round(snapshot.context_metrics.used_percentage))}%"
        loop_badge = f"{snapshot.tool_iteration_current}/{snapshot.tool_iteration_max}"
        jobs_badge = self._slot_badge(snapshot, "slot.job_runner", "STGD")
        sub_badge = self._slot_badge(snapshot, "slot.subagents", "STGD")
        gate_badge = "WAIT!" if snapshot.pending_confirmation is not None else snapshot.gatekeeper_status[:6]
        shard_badge = f"{snapshot.context_metrics.active_shard_index:04d}"

        values = (state_badge, eng_badge, ctx_badge, loop_badge, jobs_badge, sub_badge, gate_badge, shard_badge)
        hdr = "  " + "".join(pad_visible(name, width) for name, width in STRIP_COLUMNS)
        val = "  " + "".join(pad_visible(v, width) for v, (_, width) in zip(values, STRIP_COLUMNS))
        return hdr, val

    def build_main_frame_lines(self, snapshot: HudSnapshot) -> List[str]:
        color_depth, force_16 = self._color_params(snapshot)
        red = accent_ansi(color_depth, force_16)
        rst = RESET if color_depth > 0 else ""
        bw = BOLD_WHITE if color_depth > 0 else ""

        sess_short = (snapshot.active_session_uuid or "none")[:4]
        state_badge = HUD_STATE_DISPLAY_MAP.get(snapshot.agent_state, ("IDLE", "idle", "READY"))[0]
        title_left = " MODERN AGENT HUD [105a]"
        title_right = f"MODE:MOBILE | SESS:{sess_short}"
        gap = max(1, HUD_MOBILE_MAX_COLS - visible_width(title_left) - visible_width(title_right))
        title_line = f"{red}{title_left}{rst}" + (" " * gap) + f"{bw}{title_right}{rst}"

        selected_plain = clip_visible(
            f"  [ Session: {sess_short} | {snapshot.active_model_name} | {state_badge} ]",
            HUD_MOBILE_MAX_COLS,
        )
        selected_styled = f"{red}{selected_plain}{rst}" if color_depth > 0 else selected_plain
        ctrl_plain = clip_visible(" - Type to chat | 1-9) Slot | M) Desk | X) Exit", HUD_MOBILE_MAX_COLS)
        ctrl_styled = _style_hotkeys(ctrl_plain, red if color_depth > 0 else "", rst)
        strip_hdr, strip_val = self.build_telemetry_strip_rows(snapshot)
        strip_hdr_ansi = f"{red}{strip_hdr}{rst}"
        fb_line = "  " + format_feedback_ansi(snapshot.feedback, HUD_MOBILE_MAX_COLS - 2, color_depth, force_16)

        # 3-column decoupled action grid (each cell 17 chars; 1 lead + 51 = 52 <= 53)
        slot_labels = {s.mobile_hotkey: s.mobile_label for s in snapshot.slots}
        grid_items = [
            (f"[{k}]", slot_labels.get(str(k), f"Slot {k}")) for k in range(1, 10)
        ] + [("[R]", "Refresh"), ("[M]", "Desktop HUD"), ("[Q]", "Quit Clean")]

        grid_lines: List[str] = []
        for idx in range(0, len(grid_items), 3):
            row_cells = []
            for key_tok, lbl in grid_items[idx : idx + 3]:
                cell_plain = pad_visible(f"{key_tok} {lbl}", 17)
                if color_depth > 0:
                    cell_ansi = f"{red}{key_tok}{rst}{cell_plain[len(key_tok):]}"
                else:
                    cell_ansi = cell_plain
                row_cells.append(cell_ansi)
            grid_lines.append(" " + "".join(row_cells).rstrip())

        main_dash_ansi = f"{red}{MAIN_DASH_RULE}{rst}"
        lines: List[str] = [
            f"{red}{MAIN_EQ_RULE}{rst}",
            title_line,
            main_dash_ansi,
            selected_styled,
            ctrl_styled,
            main_dash_ansi,
            strip_hdr_ansi,
            strip_val,
            main_dash_ansi,
            fb_line,
        ]
        if snapshot.pending_confirmation is not None:
            p = snapshot.pending_confirmation
            lines.append(clip_visible(f"  [!] {p.risk_level}: {p.tool_name} - {p.sanitized_args_preview}", HUD_MOBILE_MAX_COLS))
            lines.append(clip_visible(f"  Approve? y {p.confirm_nonce} / n", HUD_MOBILE_MAX_COLS))

        lines.append(f"{red}{MAIN_EQ_RULE}{rst}")
        lines.extend(grid_lines)
        lines.append(f"{red}{MAIN_EQ_RULE}{rst}")
        prompt_plain = clip_visible(f" Action > {self._input_buffer.text()}", HUD_MOBILE_MAX_COLS)
        prompt_line = (
            f" {red}Action >{rst}{prompt_plain[len(' Action >'):]}"
            if color_depth > 0 and prompt_plain.startswith(" Action >")
            else prompt_plain
        )
        lines.append(prompt_line)

        if self._strict_guard_enabled():
            for ln in lines:
                w = visible_width(ln)
                if w > HUD_MOBILE_MAX_COLS:
                    raise AgentError(
                        f"mobile HUD line overflow: {w} > {HUD_MOBILE_MAX_COLS}",
                        E_AGENT_HUD_RENDER_OVERFLOW,
                    )
        return lines

    def build_submenu_frame_lines(
        self,
        title: str,
        selected_label: str,
        body_lines: Sequence[str],
        snapshot: HudSnapshot,
    ) -> List[str]:
        """Build a 44-col fixed-frame submenu (all lines <= 46 visible cols, rules exactly 44 zero-lead)."""
        color_depth, force_16 = self._color_params(snapshot)
        red = accent_ansi(color_depth, force_16)
        rst = RESET if color_depth > 0 else ""

        hdr_text = f" {title.upper()} "
        pad_total = max(0, HUD_SUBMENU_FRAME_COLS - visible_width(hdr_text))
        left_eq = "=" * (pad_total // 2)
        right_eq = "=" * (pad_total - len(left_eq))
        top_rule = clip_visible(f"{left_eq}{hdr_text}{right_eq}", HUD_SUBMENU_FRAME_COLS)
        if visible_width(top_rule) < HUD_SUBMENU_FRAME_COLS:
            top_rule = top_rule + ("=" * (HUD_SUBMENU_FRAME_COLS - visible_width(top_rule)))

        is_chat = title.strip().lower() == "conversation"
        expand_gated_on = (
            True
            if self._config is None
            else bool(self._config.gate_enabled("gate.hud.chat_expand_toggle_enabled", default=True))
        )
        if is_chat and expand_gated_on:
            e_lbl = "E)Fold" if snapshot.responses_expanded else "E)Full"
            sub_ctrl = f"- Type to chat - {e_lbl} - B)Back - X)Exit"
        elif is_chat:
            sub_ctrl = "- Type to chat - B) Back - X) Exit"
        else:
            sub_ctrl = "- Type input - B) Back - X) Exit"
        prompt_label = "Chat" if is_chat else "Choice"
        sub_dash_ansi = f"{red}{SUB_DASH_RULE}{rst}"
        sel_plain = clip_visible(f" [ {selected_label} ]", HUD_SUBMENU_MAX_COLS)
        sel_styled = f"{red}{sel_plain}{rst}" if color_depth > 0 else sel_plain
        ctrl_clipped = clip_visible(sub_ctrl, HUD_SUBMENU_MAX_COLS)
        ctrl_styled = _style_hotkeys(ctrl_clipped, red if color_depth > 0 else "", rst)
        lines: List[str] = [
            f"{red}{top_rule}{rst}",
            sel_styled,
            ctrl_styled,
            sub_dash_ansi,
        ]
        body_red = red if color_depth > 0 else ""
        for b in body_lines:
            clipped_body = clip_visible(str(b), HUD_SUBMENU_MAX_COLS - 1)
            lines.append(" " + _style_body_label(clipped_body, body_red, rst))
        lines.append(sub_dash_ansi)
        lines.append(" " + format_feedback_ansi(snapshot.feedback, HUD_SUBMENU_MAX_COLS - 1, color_depth, force_16))
        lines.append(f"{red}{SUB_EQ_RULE}{rst}")
        sub_prompt_prefix = f"{prompt_label} >"
        sub_prompt_plain = clip_visible(f"{sub_prompt_prefix} {self._input_buffer.text()}", HUD_SUBMENU_MAX_COLS)
        sub_prompt_styled = (
            f"{red}{sub_prompt_prefix}{rst}{sub_prompt_plain[len(sub_prompt_prefix):]}"
            if color_depth > 0 and sub_prompt_plain.startswith(sub_prompt_prefix)
            else sub_prompt_plain
        )
        lines.append(sub_prompt_styled)

        if self._strict_guard_enabled():
            for ln in lines:
                w = visible_width(ln)
                if w > HUD_SUBMENU_MAX_COLS:
                    raise AgentError(
                        f"submenu line overflow: {w} > {HUD_SUBMENU_MAX_COLS}",
                        E_AGENT_HUD_RENDER_OVERFLOW,
                    )
        return lines

    def _flush_tcflush_on_confirm_transition(self, snapshot: HudSnapshot) -> None:
        has_pending = snapshot.pending_confirmation is not None
        if has_pending and not self._had_pending_confirm:
            self._input_buffer.clear()
            if termios is not None and self._stdin_fd is not None:
                try:
                    termios.tcflush(self._stdin_fd, termios.TCIFLUSH)
                except Exception as _exc:
                    _AST_AUDIT_LOG.debug("suppressed error in %s:%d: %s", __name__, 299, _exc)
        self._had_pending_confirm = has_pending

    def render_frame_string(self, snapshot: HudSnapshot) -> str:
        self._flush_tcflush_on_confirm_transition(snapshot)
        if self._active_submenu_title is not None:
            is_chat = self._active_submenu_title.strip().lower() == "conversation"
            if is_chat:
                mode_tag = "FULL" if snapshot.responses_expanded else "FOLD"
                header_label = f"Direct Chat [{mode_tag}]"
            else:
                header_label = snapshot.active_slot_id
            lines = self.build_submenu_frame_lines(
                self._active_submenu_title,
                header_label,
                self._active_submenu_lines,
                snapshot,
            )
        else:
            lines = self.build_main_frame_lines(snapshot)
        return "\033[2J\033[H" + "\n".join(lines) + "\n"

    def open_submenu(self, title: str, lines: Sequence[str]) -> None:
        self._active_submenu_title = str(title)
        self._active_submenu_lines = tuple(str(x) for x in lines)

    def has_active_input_reader(self) -> bool:
        return self._reader_fd is not None

    def _on_stdin_readable(self) -> None:
        if self._reader_fd is None or self._last_snapshot is None:
            return
        try:
            raw = os.read(self._reader_fd, 64)
        except OSError:
            return
        if not raw:
            return
        text_chunk = raw.decode('utf-8', errors='ignore')
        for ch in text_chunk:
            submitted = self._input_buffer.feed_char(ch)
            if submitted is not None:
                cmd = self.parse_mobile_command(submitted, self._last_snapshot)
                if cmd is not None and self._command_sink is not None and self._loop is not None and not self._loop.is_closed():
                    task = self._loop.create_task(self._command_sink(cmd))
                    self._command_tasks.add(task)
                    task.add_done_callback(self._command_tasks.discard)
        self.render_snapshot(self._last_snapshot)

    def render_snapshot(self, snapshot: HudSnapshot) -> None:
        self._last_snapshot = snapshot
        if self._awaiting_canonical_line:
            return
        frame = self.render_frame_string(snapshot)
        self._stdout.write(frame)
        self._stdout.flush()

    def parse_mobile_command(self, raw_line: str, snapshot: HudSnapshot) -> Optional[HudCommand]:
        text = raw_line.strip()
        if not text:
            return None
        if text == "__EOF__" or text.upper() in ("Q", "X"):
            return HudCommand("quit", {})
        if snapshot.pending_confirmation is not None:
            return HudCommand("confirm_decision", {"raw_input": text})
        up = text.upper()
        if up == "B":
            self._active_submenu_title = None
            self._active_submenu_lines = ()
            return HudCommand("refresh", {})
        in_chat = (self._active_submenu_title or "").strip().lower() == "conversation"
        if in_chat and up == "E":
            if self._config is None or self._config.gate_enabled("gate.hud.chat_expand_toggle_enabled", default=True):
                return HudCommand("toggle_chat_expand", {})
        if not in_chat:
            if up == "R":
                return HudCommand("refresh", {})
            if up == "M":
                return HudCommand("switch_viewport", {"target": HUD_VIEWPORT_DESKTOP})
            if text.isdigit() and len(text) == 1 and "1" <= text <= "9":
                return HudCommand("select_slot", {"hotkey": text})
        if text.startswith("/"):
            from agent_core.hud.lib_bejson_modern_agent_slash_commands import parse_operator_slash_command
            return parse_operator_slash_command(text, snapshot)
        return HudCommand("prompt", {"text": text, "session_uuid": snapshot.active_session_uuid})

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
        except RuntimeError:
            self._loop = None
        if termios is not None and tty is not None:
            try:
                if self._stdin.isatty():
                    fd = self._stdin.fileno()
                    self._saved_termios = termios.tcgetattr(fd)
                    self._stdin_fd = fd
                    tty.setcbreak(fd)
                    if self._loop is not None:
                        self._loop.add_reader(fd, self._on_stdin_readable)
                        self._reader_fd = fd
            except Exception:
                self._saved_termios = None
                self._stdin_fd = None
                self._reader_fd = None
        self.render_snapshot(initial_snapshot)

    async def hud_stop(self) -> None:
        self._started = False
        if self._loop is not None and self._reader_fd is not None:
            try:
                self._loop.remove_reader(self._reader_fd)
            except Exception as _exc:
                _AST_AUDIT_LOG.debug("suppressed error in %s:%d: %s", __name__, 406, _exc)
            self._reader_fd = None
        pending = [t for t in list(self._command_tasks) if not t.done()]
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        self._command_tasks.clear()
        if termios is not None and self._saved_termios is not None and self._stdin_fd is not None:
            try:
                termios.tcsetattr(self._stdin_fd, termios.TCSADRAIN, self._saved_termios)
            except Exception as _exc:
                _AST_AUDIT_LOG.debug("suppressed error in %s:%d: %s", __name__, 418, _exc)
            self._saved_termios = None

    async def hud_eject(self) -> None:
        await self.hud_stop()
        self._command_sink = None
