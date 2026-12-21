# Domains: [global, python, data_bejson, libraries_105]
"""
lib_bejson_modern_agent_engine_hud_slot_engine_router.py | Active Slot 3: Catalog health matrix & IDLE-only core swaps (runtime swaps revert on restart) | 10109 | 2026-12-02 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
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


class EngineRouterSlotEngine(HudPanelSlotInterface):
    def __init__(self, slot_descriptor: Any = None, config: Any = None, router: Any = None, **ignored: Any):
        self._desc = slot_descriptor
        self._config = config
        self._router = router

    def slot_id(self) -> str:
        return "slot.engine_router"

    def health_check(self) -> EngineHealthReport:
        return EngineHealthReport(healthy=True, engine_name=type(self).__name__, capabilities=self.capabilities())

    def capabilities(self) -> Tuple[str, ...]:
        return ("active", "engine_router")

    def telemetry_badge(self, snapshot: HudSnapshot) -> str:
        return snapshot.active_provider_engine[:6]

    def render_mobile_submenu_lines(self, snapshot: HudSnapshot, max_width: int) -> Tuple[str, ...]:
        lines: List[str] = ["ID  ENGINE                  STATUS"]
        items = snapshot.engine_inventory[:6]
        if not items:
            lines.append(clip_visible(f"1)  {snapshot.active_provider_engine:<22}  ACTIVE", max_width))
        else:
            for idx, (subsys, comp, cls_name, status) in enumerate(items, 1):
                lines.append(clip_visible(f"{idx})  {cls_name[:22]:<22}  {status[:6]}", max_width))
        lines.append(clip_visible("Note: runtime swaps revert on restart.", max_width))
        return tuple(lines)

    def render_desktop_pane_lines(self, snapshot: HudSnapshot, width: int, height: int) -> Tuple[str, ...]:
        return self.render_mobile_submenu_lines(snapshot, width)[: max(1, height)]

    def handle_slot_input(self, raw_input: str, snapshot: HudSnapshot) -> Optional[HudCommand]:
        parts = raw_input.strip().split()
        if len(parts) == 3:
            return HudCommand("swap_engine", {
                "subsystem": parts[0],
                "component": parts[1],
                "class_path": parts[2],
            })
        return None
