# Domains: [global, python, data_bejson, libraries_105]
"""
lib_bejson_modern_agent_engine_hud_slot_conversation.py | Active Slot 1: Conversation prompt/transcript and tool timeline | 10109 | 2026-12-02 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from __future__ import annotations

from typing import Any, List, Optional, Tuple

from agent_core.hud.lib_bejson_modern_agent_hud_formatting import clip_visible
from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import (
    HudCommand,
    HudPanelSlotInterface,
    HudSnapshot,
)
from agent_core.spi.lib_bejson_modern_agent_interfaces import EngineHealthReport

VERSION = 10109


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

    def render_mobile_submenu_lines(self, snapshot: HudSnapshot, max_width: int) -> Tuple[str, ...]:
        lines: List[str] = []
        if not snapshot.transcript:
            lines.append("No turns yet. Enter prompt text.")
        else:
            for role, ts, text in snapshot.transcript[-8:]:
                lines.append(clip_visible(f"{role[:1]} {ts[:5]} {text}", max_width))
        if snapshot.tool_timeline:
            last = snapshot.tool_timeline[-1]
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
