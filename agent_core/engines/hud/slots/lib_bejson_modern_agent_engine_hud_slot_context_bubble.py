# Domains: [global, python, data_bejson, libraries_105]
"""
lib_bejson_modern_agent_engine_hud_slot_context_bubble.py | Active ContextBubbleSlotEngine inspecting config/context_bubble.105a.bejson allotments, bubble_state.json, and active session checklist | 10109 | 2026-12-17 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 9f3e7b12-4c8a-4d61-b205-7e1a9c3d8f44
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, List, Optional, Tuple

from agent_core.action.lib_bejson_modern_agent_session_checklist import checklist_items
from agent_core.hud.lib_bejson_modern_agent_hud_formatting import clip_visible
from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import (
    PROJECT_ROOT_PATH,
    core_get_field_map,
    core_load_file,
)
from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import (
    HudCommand,
    HudPanelSlotInterface,
    HudSnapshot,
)
from agent_core.spi.lib_bejson_modern_agent_interfaces import EngineHealthReport

VERSION = 10109


class ContextBubbleSlotEngine(HudPanelSlotInterface):
    """Live read-only HUD panel for Context Bubble allotments, state, and active session checklist."""

    def __init__(self, slot_descriptor: Any = None, config: Any = None, **ignored: Any):
        self._desc = slot_descriptor
        self._config = config
        self._slot_id = str(getattr(slot_descriptor, "slot_id", "slot.context_bubble"))

    def slot_id(self) -> str:
        return self._slot_id

    def health_check(self) -> EngineHealthReport:
        return EngineHealthReport(
            healthy=True,
            engine_name=type(self).__name__,
            capabilities=self.capabilities(),
        )

    def capabilities(self) -> Tuple[str, ...]:
        return ("active", "context_bubble", "read_only")

    def telemetry_badge(self, snapshot: HudSnapshot) -> str:
        reg_path = PROJECT_ROOT_PATH / "config" / "context_bubble.105a.bejson"
        doc = core_load_file(str(reg_path)) if reg_path.is_file() else None
        count = len(doc.get("Values", [])) if doc else 0
        return f"B:{count}"

    def _build_lines(self, snapshot: HudSnapshot) -> List[str]:
        lines: List[str] = []
        reg_path = PROJECT_ROOT_PATH / "config" / "context_bubble.105a.bejson"
        if reg_path.is_file():
            doc = core_load_file(str(reg_path))
            if doc is not None:
                fmap = core_get_field_map(doc)
                rows = doc.get("Values", [])
                norm = doc.get("Normalize_Baselines", False)
                lines.append(f"Registry: {len(rows)} allotments (norm={norm})")
                for r in rows[:8]:
                    name = r[fmap["allotment_name"]] if "allotment_name" in fmap else r[1]
                    rank = r[fmap["rank"]] if "rank" in fmap else "?"
                    pct = r[fmap["baseline_percent"]] if "baseline_percent" in fmap else "?"
                    lines.append(f"  R{rank} {name}: {pct}%")
            else:
                lines.append("Registry: unreadable")
        else:
            lines.append("Registry: not present")

        state_path = PROJECT_ROOT_PATH / "data" / "context" / "bubble_state.json"
        if state_path.is_file():
            try:
                st = json.loads(state_path.read_text(encoding="utf-8"))
                lines.append(f"State: present ({len(st)} keys)")
            except Exception:
                lines.append("State: unreadable")
        else:
            lines.append("State: none")

        ws_root = PROJECT_ROOT_PATH
        if self._config is not None and hasattr(self._config, "get"):
            cfg_ws = self._config.get("workspace.root_path", None) or self._config.get("workspace_root", None)
            if cfg_ws:
                cand = Path(str(cfg_ws))
                if cand.is_dir():
                    ws_root = cand
        title, items = checklist_items(ws_root)
        if items:
            done = sum(1 for it in items if it["done"])
            lines.append(f"Checklist: {title} ({done}/{len(items)})")
        return lines

    def render_mobile_submenu_lines(self, snapshot: HudSnapshot, max_width: int) -> Tuple[str, ...]:
        return tuple(clip_visible(line, max_width) for line in self._build_lines(snapshot))

    def render_desktop_pane_lines(self, snapshot: HudSnapshot, width: int, height: int) -> Tuple[str, ...]:
        return tuple(clip_visible(line, width) for line in self._build_lines(snapshot)[: max(1, height)])

    def handle_slot_input(self, raw_input: str, snapshot: HudSnapshot) -> Optional[HudCommand]:
        return None
