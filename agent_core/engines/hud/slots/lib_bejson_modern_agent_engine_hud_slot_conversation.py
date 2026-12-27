# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_engine_hud_slot_conversation.py | Active Slot 1: Conversation prompt/transcript, CWD display, collapsible/expanded replies, and Exec command row | 10110 | 2026-12-27 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from __future__ import annotations

import textwrap
from typing import Any, List, Optional, Tuple

from agent_core.hud.lib_bejson_modern_agent_hud_formatting import clip_visible
from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import (
    HudCommand,
    HudPanelSlotInterface,
    HudSnapshot,
    HudToolActivityItem,
)
from agent_core.spi.lib_bejson_modern_agent_interfaces import EngineHealthReport

VERSION = 10110
_EXEC_TOOL_NAMES = frozenset({"bash", "shell", "exec", "run_command", "run_shell", "terminal"})


def _shorten_cwd(path_str: str, max_len: int) -> str:
    text = (path_str or "").strip()
    if not text:
        return "(session workspace)"
    if len(text) <= max_len:
        return text
    if max_len <= 5:
        return text[-max_len:]
    return "..." + text[-(max_len - 3):]


def _pick_exec_activity(timeline: Tuple[HudToolActivityItem, ...]) -> Optional[HudToolActivityItem]:
    if not timeline:
        return None
    for item in reversed(timeline):
        if item.status == "RUNNING" and (item.command_text or item.tool_name.lower() in _EXEC_TOOL_NAMES):
            return item
    for item in reversed(timeline):
        if item.command_text or item.tool_name.lower() in _EXEC_TOOL_NAMES:
            return item
    return None


def _format_exec_row(item: Optional[HudToolActivityItem], max_width: int) -> str:
    if item is None:
        return clip_visible("Exec: (idle)", max_width)
    status_tag = "RUN" if item.status == "RUNNING" else ("ERR" if item.status == "ERROR" else item.status[:4])
    cmd = (item.command_text or item.target_summary or item.tool_name).strip()
    cmd = " ".join(cmd.splitlines())
    suffix = f" [{status_tag}]"
    prefix = "Exec: "
    budget = max(4, max_width - len(prefix) - len(suffix))
    if len(cmd) > budget:
        cmd = (cmd[: max(1, budget - 2)] + "..") if budget > 2 else cmd[:budget]
    return clip_visible(f"{prefix}{cmd}{suffix}", max_width)


class ConversationSlotEngine(HudPanelSlotInterface):
    def __init__(self, slot_descriptor: Any = None, config: Any = None, **ignored: Any):
        self._desc = slot_descriptor
        self._config = config

    def slot_id(self) -> str:
        return "slot.conversation"

    def health_check(self) -> EngineHealthReport:
        return EngineHealthReport(healthy=True, engine_name=type(self).__name__, capabilities=self.capabilities())

    def capabilities(self) -> Tuple[str, ...]:
        return ("active", "conversation")

    def telemetry_badge(self, snapshot: HudSnapshot) -> str:
        return f"{len(snapshot.transcript)}T"[:6]

    def _exec_row_enabled(self) -> bool:
        if self._config is None:
            return True
        if hasattr(self._config, "gate_enabled"):
            return bool(self._config.gate_enabled("gate.hud.chat_exec_cmd_row_enabled", default=True))
        return True

    def render_mobile_submenu_lines(self, snapshot: HudSnapshot, max_width: int) -> Tuple[str, ...]:
        lines: List[str] = []
        cwd_prefix = "CWD: "
        cwd_short = _shorten_cwd(snapshot.working_directory, max(8, max_width - len(cwd_prefix)))
        lines.append(clip_visible(f"{cwd_prefix}{cwd_short}", max_width))

        if not snapshot.transcript:
            lines.append("No turns yet. Type a message or /cd.")
        elif snapshot.responses_expanded:
            wrapped_transcript: List[str] = []
            wrap_w = max(12, max_width - 1)
            for role, ts, text in snapshot.transcript[-8:]:
                header = f"{role[:1]} {ts[:5]} "
                body = " ".join(str(text or "").splitlines()).strip()
                chunks = textwrap.wrap(
                    body,
                    width=wrap_w,
                    initial_indent=header,
                    subsequent_indent="  ",
                    break_long_words=True,
                    break_on_hyphens=False,
                ) or [header.rstrip()]
                for ch in chunks:
                    wrapped_transcript.append(clip_visible(ch, max_width))
            lines.extend(wrapped_transcript[-16:])
        else:
            for role, ts, text in snapshot.transcript[-8:]:
                body = " ".join(str(text or "").splitlines()).strip()
                lines.append(clip_visible(f"{role[:1]} {ts[:5]} {body}", max_width))

        exec_item: Optional[HudToolActivityItem] = None
        if self._exec_row_enabled():
            exec_item = _pick_exec_activity(snapshot.tool_timeline)
            lines.append(_format_exec_row(exec_item, max_width))

        if snapshot.tool_timeline:
            last = snapshot.tool_timeline[-1]
            if exec_item is None or last.call_id != exec_item.call_id:
                lines.append(clip_visible(f"Tool: {last.tool_name} [{last.status}]", max_width))
        return tuple(lines)

    def render_desktop_pane_lines(self, snapshot: HudSnapshot, width: int, height: int) -> Tuple[str, ...]:
        lines: List[str] = []
        for role, ts, text in snapshot.transcript[-max(1, height):]:
            lines.append(clip_visible(f"[{ts}] {role}: {text}", width))
        return tuple(lines[: max(1, height)])

    def handle_slot_input(self, raw_input: str, snapshot: HudSnapshot) -> Optional[HudCommand]:
        text = raw_input.strip()
        if not text:
            return None
        return HudCommand("prompt", {"text": text, "session_uuid": snapshot.active_session_uuid})
