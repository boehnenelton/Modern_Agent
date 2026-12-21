# Domains: [global, python, data_bejson, libraries_105]
"""
lib_bejson_modern_agent_engine_hud_slot_gatekeeper.py | Active Slot 4: Request-bound confirmation queue inspector | 10109 | 2026-12-02 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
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


class GatekeeperSlotEngine(HudPanelSlotInterface):
    def __init__(self, slot_descriptor: Any = None, config: Any = None, confirmation_bridge: Any = None, **ignored: Any):
        self._desc = slot_descriptor
        self._config = config
        self._bridge = confirmation_bridge

    def slot_id(self) -> str:
        return "slot.gatekeeper"

    def health_check(self) -> EngineHealthReport:
        return EngineHealthReport(healthy=True, engine_name=type(self).__name__, capabilities=self.capabilities())

    def capabilities(self) -> Tuple[str, ...]:
        return ("active", "gatekeeper")

    def telemetry_badge(self, snapshot: HudSnapshot) -> str:
        return "WAIT!" if snapshot.pending_confirmation is not None else snapshot.gatekeeper_status[:6]

    def render_mobile_submenu_lines(self, snapshot: HudSnapshot, max_width: int) -> Tuple[str, ...]:
        p = snapshot.pending_confirmation
        if p is None:
            return (clip_visible(f"Gatekeeper: {snapshot.gatekeeper_status} (no pending)", max_width),)
        lines: List[str] = [
            clip_visible(f"[!] {p.risk_level}: {p.tool_name}", max_width),
            clip_visible(f"Args: {p.sanitized_args_preview}", max_width),
            clip_visible(f"Approve: y {p.confirm_nonce} | Decline: n", max_width),
        ]
        return tuple(lines)

    def render_desktop_pane_lines(self, snapshot: HudSnapshot, width: int, height: int) -> Tuple[str, ...]:
        return self.render_mobile_submenu_lines(snapshot, width)[: max(1, height)]

    def handle_slot_input(self, raw_input: str, snapshot: HudSnapshot) -> Optional[HudCommand]:
        if snapshot.pending_confirmation is None:
            return None
        text = raw_input.strip()
        if not text:
            return None
        return HudCommand("confirm_decision", {"raw_input": text})
