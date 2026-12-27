# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_engine_hud_slot_config_gates.py | Active Slot 9: Read-only gate inspector with secret redaction | 10109 | 2026-12-02 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from __future__ import annotations

from typing import Any, List, Optional, Tuple

from agent_core.hud.lib_bejson_modern_agent_hud_formatting import clip_visible
from agent_core.hud.lib_bejson_modern_agent_hud_redactor import HudRedactor
from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import (
    HudCommand,
    HudPanelSlotInterface,
    HudSnapshot,
)
from agent_core.spi.lib_bejson_modern_agent_interfaces import EngineHealthReport

VERSION = 10109


class ConfigGatesSlotEngine(HudPanelSlotInterface):
    def __init__(self, slot_descriptor: Any = None, config: Any = None, **ignored: Any):
        self._desc = slot_descriptor
        self._config = config
        self._redactor = HudRedactor()

    def slot_id(self) -> str:
        return "slot.config_gates"

    def health_check(self) -> EngineHealthReport:
        return EngineHealthReport(healthy=True, engine_name=type(self).__name__, capabilities=self.capabilities())

    def capabilities(self) -> Tuple[str, ...]:
        return ("active", "config_gates")

    def telemetry_badge(self, snapshot: HudSnapshot) -> str:
        return "READ"

    def render_mobile_submenu_lines(self, snapshot: HudSnapshot, max_width: int) -> Tuple[str, ...]:
        if self._config is None:
            return ("Config unavailable.",)
        lines: List[str] = []
        settings = getattr(self._config, "_settings", {})
        for key in sorted(settings):
            if key.startswith(("subsystem.", "hud.", "gatekeeper_", "gate.")):
                safe_val = self._redactor.redact_value(settings[key], key_hint=key)
                lines.append(clip_visible(f"{key}={safe_val}", max_width))
        return tuple(lines[:12])

    def render_desktop_pane_lines(self, snapshot: HudSnapshot, width: int, height: int) -> Tuple[str, ...]:
        return self.render_mobile_submenu_lines(snapshot, width)[: max(1, height)]

    def handle_slot_input(self, raw_input: str, snapshot: HudSnapshot) -> Optional[HudCommand]:
        return None
